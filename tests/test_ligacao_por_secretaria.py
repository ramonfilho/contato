"""A leitura que liga a linha do plano às compras e aos contratos da mesma secretaria (item 9, 18/12/2026).

A resposta de quem lê é simulada: nenhum teste chama modelo, abre a internet ou espera relógio. Os dados são pequenos e inventados na regra, e
os gravados do portal (tests/fixtures/portal_orgao) na parte do banco."""
from __future__ import annotations

import json
import urllib.request

import pytest

from contato import db, ligacao_por_secretaria as sec, plano_pdf
from contato.lambdas import EventoInvalido, compras_banco
from contato.leitura_da_ligacao import RespostaInvalida, chamada_pelo_gateway
from contato.ligacao_por_secretaria import Contratado
from tests.test_ligacao_do_plano import CNPJ
from tests.test_ligacao_pela_prova import com_dados, con, pedir  # noqa: F401 - fixtures

ANO = 2026


@pytest.fixture(autouse=True)
def sem_internet(monkeypatch):
    def proibido(*a, **k):
        raise AssertionError("o teste tentou abrir a internet")
    monkeypatch.setattr(urllib.request, "urlopen", proibido)


def linha(item=1, unidade="Secretaria Municipal de Saúde", valor=100_000.0, tipo="nova", plano="P/2026", ano=ANO):
    return {"id_pca": plano, "numero_item": item, "ano": ano, "unidade_requisitante": unidade, "descricao": "LIMPEZA", "classe_nome": "LIMPEZA",
            "grupo_contratacao": "LIMPEZA", "quantidade": 1.0, "valor_total": valor, "data_desejada": "2026-03-15", "tipo_de_contratacao": tipo}


def contrato(chave="C1", unidade="FMS FUNDO MUNICIPAL DE SAUDE", valor=100_000.0, inicio="2026-02-01", fim="2027-02-01", **campos):
    return Contratado("contrato", chave, "tce_mg", unidade, "LIMPEZA DE POSTOS", valor, inicio, fim, **campos)


def compra(chave="K1", unidade="Secretaria Municipal de Saúde", data="2026-03-01", valor=50_000.0):
    return Contratado("compra", chave, "pncp", unidade, "LIMPEZA", valor, data)


def resposta(*ligacoes):
    return json.dumps({"ligacoes": [dict(zip(("item", "alvos", "grau", "motivo"), l)) for l in ligacoes]}, ensure_ascii=False)


# ---------- os alvos do ano ----------

def test_o_contrato_de_ano_anterior_que_ainda_valia_no_ano_do_plano_entra_e_o_vencido_sai():
    alvos = [contrato("vale", inicio="2022-05-01", fim="2026-01-10"), contrato("venceu", inicio="2022-05-01", fim="2025-12-31"),
             contrato("depois", inicio="2027-01-02", fim="2028-01-01"), contrato("sem-fim-antigo", inicio="2024-01-01", fim=None),
             contrato("sem-fim-do-ano", inicio="2026-01-05", fim=None),
             contrato("rescindido", inicio="2024-01-01", fim="2027-01-01", rescindido_em="2025-06-01"),
             contrato("rescindido-no-ano", inicio="2024-01-01", fim="2027-01-01", rescindido_em="2026-06-01")]
    assert {a.chave for a in sec.alvos_do_ano(alvos, ANO)} == {"vale", "sem-fim-do-ano", "rescindido-no-ano"}


def test_a_compra_entra_desde_novembro_do_ano_anterior():
    alvos = [compra("out", data="2025-10-31"), compra("nov", data="2025-11-01"), compra("dez", data="2026-12-31"), compra("jan", data="2027-01-01")]
    assert {a.chave for a in sec.alvos_do_ano(alvos, ANO)} == {"nov", "dez"}


def test_o_valor_do_contrato_de_varios_anos_e_dividido_pelos_anos():
    assert sec.valor_por_ano(contrato(valor=400_000.0, inicio="2022-01-25", fim="2026-01-25")) == 100_000.0
    assert sec.valor_por_ano(contrato(valor=400_000.0, inicio="2026-01-01", fim="2027-02-01")) == 400_000.0
    assert sec.valor_por_ano(contrato(valor=400_000.0, fim=None)) == 400_000.0
    assert sec.valor_por_ano(contrato(valor=None)) is None


# ---------- os pedidos ----------

def test_cada_secretaria_tem_um_pedido_com_todas_as_linhas_e_so_os_alvos_dela():
    linhas = [linha(1), linha(2), linha(3, "Secretaria Municipal de Educação")]
    alvos = [contrato("saude"), contrato("escola", "FME FUNDO MUNICIPAL DE EDUCACAO")]
    educacao, saude = sec.montar_lotes(linhas, alvos, ANO)
    assert ([l["numero_item"] for l in saude.linhas], [a.chave for a in saude.alvos]) == ([1, 2], ["saude"])
    assert ([l["numero_item"] for l in educacao.linhas], [a.chave for a in educacao.alvos]) == ([3], ["escola"])
    corpo = json.loads(saude.texto)
    assert corpo["linhas"][0]["tipo_de_contratacao"] == "nova" and corpo["alvos"][0]["n"] == 1


def test_o_alvo_sem_secretaria_ou_de_unidade_fora_do_plano_vai_num_pedido_a_parte_com_todas_as_linhas():
    linhas = [linha(1), linha(2, "Secretaria Geral")]
    alvos = [contrato("solto", "Unidade Única"), contrato("vazio", None), contrato("idoso", "FUNDO MUNICIPAL DO IDOSO"), contrato("saude")]
    lotes = {l.secretaria: l for l in sec.montar_lotes(linhas, alvos, ANO)}
    assert set(lotes) == {"Secretaria Municipal de Saúde", sec.SEM_SECRETARIA}   # a Secretaria Geral não puxa os alvos sem nome
    parte = lotes[sec.SEM_SECRETARIA]
    assert {a.chave for a in parte.alvos} == {"solto", "vazio", "idoso"} and {l["numero_item"] for l in parte.linhas} == {1, 2}
    assert {l["secretaria"] for l in json.loads(parte.texto)["linhas"]} == {"Secretaria Municipal de Saúde", "Secretaria Geral"}


def test_o_nome_generico_igual_ao_da_linha_fica_na_secretaria_dela():
    (lote,) = sec.montar_lotes([linha(1, "Secretaria Geral")], [contrato("g", "SECRETARIA GERAL")], ANO)
    assert lote.secretaria == "Secretaria Geral"


def test_a_linha_sem_secretaria_e_comparada_com_todos_os_alvos():
    lotes = sec.montar_lotes([linha(1), linha(2, None)], [contrato("saude"), contrato("escola", "FME FUNDO MUNICIPAL DE EDUCACAO")], ANO)
    da_linha = [l for l in lotes if any(x["numero_item"] == 2 for x in l.linhas)]
    assert {a.chave for l in da_linha for a in l.alvos} == {"saude", "escola"} and len({l.documento for l in lotes}) == len(lotes)


def test_pedido_grande_e_dividido_sem_perder_par_de_linha_e_alvo():
    linhas, alvos = [linha(n) for n in range(1, 31)], [contrato(f"C{n:02d}") for n in range(30)]
    lotes = sec.montar_lotes(linhas, alvos, ANO, limite=1500)
    pares = {(l["numero_item"], a.chave) for x in lotes for l in x.linhas for a in x.alvos}
    assert len(lotes) > 1 and len(pares) == 900 and len({x.documento for x in lotes}) == len(lotes)


def test_a_impressao_e_a_mesma_com_os_mesmos_dados_e_muda_quando_um_contrato_muda():
    a = sec.montar_lotes([linha(1), linha(2)], [contrato("A"), contrato("B")], ANO)[0]
    b = sec.montar_lotes([linha(2), linha(1)], [contrato("B"), contrato("A")], ANO)[0]
    c = sec.montar_lotes([linha(1), linha(2)], [contrato("A"), contrato("Z")], ANO)[0]
    assert a.impressao == b.impressao != c.impressao


# ---------- a resposta ----------

def um_lote():
    return sec.montar_lotes([linha(1), linha(2)], [contrato("A"), contrato("B", valor=400_000.0, inicio="2022-01-01", fim="2026-01-01")], ANO)[0]


def test_a_resposta_certa_vira_ligacao_com_varios_alvos_e_aceita_cerca_de_codigo():
    r = sec.ler_resposta("```json\n" + resposta((1, [1, 2, 1], "alto", "valor igual")) + "\n```", um_lote())
    (l,) = r.ligadas
    assert (l.numero_item, l.alvos, l.grau, r.recusadas) == (1, (1, 2), "alto", [])


@pytest.mark.parametrize("ruim", [
    (9, [1], "alto", "x"), (1, [3], "alto", "x"), (1, [0], "alto", "x"), (1, [], "alto", "x"), (1, [True], "alto", "x"),
    (1, [1], "certo", "x"), (1, [1], ["alto"], "x"), (1, [1], "alto", " "), ("1", [1], "alto", "x")])
def test_a_ligacao_que_nao_confere_com_o_pedido_e_recusada_e_as_outras_ficam(ruim):
    r = sec.ler_resposta(resposta(ruim, (2, [1], "provavel", "cabe na classe")), um_lote())
    assert [l.numero_item for l in r.ligadas] == [2] and len(r.recusadas) == 1


def test_item_repetido_so_vale_na_primeira_vez():
    r = sec.ler_resposta(resposta((1, [1], "alto", "x"), (1, [2], "alto", "y")), um_lote())
    assert [l.alvos for l in r.ligadas] == [(1,)] and r.recusadas == ["item 1: apareceu duas vezes"]


@pytest.mark.parametrize("texto", ["", "não sei", "[]", '{"ligacoes": 1}', '{"ligacoes": [], "extra": 1}', None])
def test_resposta_fora_do_formato_e_invalida(texto):
    with pytest.raises(RespostaInvalida):
        sec.ler_resposta(texto, um_lote())


def test_sem_secretaria_no_dado_o_grau_nunca_passa_de_provavel():
    (lote,) = sec.montar_lotes([linha(1)], [contrato("solto", "Unidade Única")], ANO)
    assert sec.ler_resposta(resposta((1, [1], "alto", "x")), lote).ligadas[0].grau == "provavel"


def test_o_motivo_leva_a_conta_de_valor_do_programa_e_diz_que_nao_ha_prova_escrita():
    lote = um_lote()
    (l,) = sec.ler_resposta(resposta((1, [1, 2], "alto", "soma")), lote).ligadas
    m = sec.motivo_da_ligacao(lote, l, lote.alvos[1], "simulado")
    assert (m["valor_por_ano_do_alvo"], m["valor_por_ano_dos_alvos"], m["razao_do_valor"]) == (100_000.0, 200_000.0, 2.0)
    assert m["prova_escrita"] is False and m["fim_da_vigencia"] == "2026-01-01" and m["pedido"] == lote.impressao


# ---------- o tipo de contratação, lido do PDF ----------

def test_o_tipo_de_contratacao_e_a_prioridade_saem_do_fim_da_linha_do_pdf():
    ler = plano_pdf.tipo_e_prioridade
    assert ler("  131/2026 SOFTWARE  1  R$ 8.000,00  R$ 8.000,00 Prorrogação Média") == ("prorrogacao", "media")
    assert ler("  1/2026 X  1  R$ 8,00  R$ 8,00 Renovação   Alta ") == ("renovacao", "alta")
    assert ler("  1/2026 X  1  R$ 8,00  R$ 8,00 Nula Baixa") == ("nula", "baixa")
    assert ler("  1/2026 X  1  R$ 8,00  R$ 8,00") == (None, None)


def test_dois_itens_de_mesmo_valor_e_secretaria_ficam_cada_um_com_o_seu_tipo():
    def do_pdf(numero, tipo):
        return plano_pdf.LinhaDoPdf(numero, f"{numero}/2026", "Controladoria", "X", 1.0, 8.0, 8.0, numero, tipo, "media")
    itens = [{"numero_item": n, "descricao": "X", "quantidade": 1.0, "valor_unitario": 8.0, "valor_total": 8.0, "unidade_requisitante": u}
             for n, u in ((164, None), (187, "Controladoria"))]
    r = plano_pdf.casar(itens, [do_pdf(164, "prorrogacao"), do_pdf(187, "nova")])
    assert {c.numero_item: c.tipo_de_contratacao for c in r.casamentos} == {164: "prorrogacao", 187: "nova"}
    assert r.por_tipo() == {"prorrogacao": 1, "nova": 1}


# ---------- o banco ----------

def fotos(con, como="modelo"):
    return {tuple(r) for r in con.execute("SELECT numero_item, tipo_alvo, chave_alvo, situacao, pontos, vigente FROM ligacao_do_plano_anual "
                                          "WHERE como = %s", (como,)).fetchall()}


def prova_gravada(con):
    return {tuple(r) for r in con.execute("SELECT numero_item, chave_alvo, como, situacao, prova, vigente FROM ligacao_do_plano_anual").fetchall()}


def com_contratos(con):
    """Dois contratos da Saúde que o banco gravado não tem."""
    with db.escrever(con):
        for chave, fim in (("T-1", "2026-09-01"), ("T-2", "2027-01-01")):
            con.execute("INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, secretaria, objeto, valor, assinada_em, vigencia_fim, "
                        "copiado_em, atualizado_em) VALUES ('tce_mg', %s, %s, 'FMS FUNDO MUNICIPAL DE SAUDE', 'LIMPEZA', 1000, '2024-09-01', %s, "
                        "'2026-12-18T14:00:00-03:00', '2026-12-18T14:00:00-03:00')", (chave, CNPJ, fim))


def da_saude(con):
    return next(l for l in sec.lotes_do_banco(con, CNPJ, ANO) if l.secretaria != sec.SEM_SECRETARIA and any(a.chave == "T-1" for a in l.alvos))


def numero_do(lote, chave):
    return next(n for n, a in enumerate(lote.alvos, start=1) if a.chave == chave)


def test_o_pedido_lido_e_gravado_como_duvida_e_nao_volta_enquanto_nada_muda(com_dados, pedir):  # noqa: F811
    com_contratos(com_dados)
    lote = da_saude(com_dados)
    item = lote.linhas[0]["numero_item"]
    lista = pedir("ligacao_por_secretaria.pedidos", {"cnpj": CNPJ, "ano": ANO})
    assert not any(p["lido"] for p in lista["pedidos"]) and lista["tokens"] == lista["tokens_por_ler"]
    inteiro = pedir("ligacao_por_secretaria.pedido", {"cnpj": CNPJ, "ano": ANO, "impressao": lote.impressao})
    assert inteiro["pedido"] == lote.texto and inteiro["bloco_fixo"] == sec.BLOCO_FIXO
    evento = {"cnpj": CNPJ, "ano": ANO, "impressao": lote.impressao, "leitor": "sessao",
              "resposta": resposta((item, [numero_do(lote, "T-1"), numero_do(lote, "T-2")], "alto", "cabe e o valor bate"))}
    r = pedir("ligacao_por_secretaria.gravar", evento)
    assert (r["linhas_ligadas"], r["pares_gravados"], r["aposentadas"], r["recusadas"]) == (1, 2, 0, [])
    assert fotos(com_dados) == {(item, "contrato", "T-1", "duvida", 3, True), (item, "contrato", "T-2", "duvida", 3, True)}
    depois = pedir("ligacao_por_secretaria.pedidos", {"cnpj": CNPJ, "ano": ANO})
    assert [p["impressao"] for p in depois["pedidos"] if p["lido"]] == [lote.impressao]
    vista = pedir("ligacao_por_secretaria.da_linha", {"id_pca": lote.linhas[0]["id_pca"], "numero_item": item})
    assert {l["chave_alvo"] for l in vista["ligacoes"]} == {"T-1", "T-2"} and vista["ligacoes"][0]["motivo"]["leitor"] == "sessao"
    conta = pedir("ligacao_pela_prova.contar", {"cnpj": CNPJ})
    assert conta["linhas_por_ano"]["2026"]["com_leitura"] == 1 and conta["ligacoes_por_regra"]["contrato_modelo_duvida"] == 2


def test_a_leitura_nova_aposenta_o_que_nao_trouxe_e_o_contrato_que_saiu_sem_apagar(com_dados):  # noqa: F811
    com_contratos(com_dados)
    lote = da_saude(com_dados)
    item = lote.linhas[0]["numero_item"]
    dois = sec.ler_resposta(resposta((item, [numero_do(lote, "T-1"), numero_do(lote, "T-2")], "alto", "x")), lote)
    sec.gravar(com_dados, CNPJ, ANO, lote, dois, "simulado")
    with db.escrever(com_dados):
        com_dados.execute("UPDATE contrato_do_cliente SET cancelada = 1 WHERE chave_origem = 'T-2'")
    novo = da_saude(com_dados)
    assert novo.impressao != lote.impressao
    um = sec.ler_resposta(resposta((item, [numero_do(novo, "T-1")], "provavel", "x")), novo)
    r = sec.gravar(com_dados, CNPJ, ANO, novo, um, "simulado", sec.lotes_do_banco(com_dados, CNPJ, ANO))
    assert r["aposentadas"] == 1
    assert fotos(com_dados) == {(item, "contrato", "T-1", "duvida", 1, True), (item, "contrato", "T-2", "duvida", 3, False)}


def test_a_leitura_de_um_pedido_nao_aposenta_o_que_outro_pedido_ligou_na_mesma_linha(com_dados):  # noqa: F811
    com_contratos(com_dados)
    with db.escrever(com_dados):
        com_dados.execute("UPDATE contrato_do_cliente SET secretaria = 'Unidade Única' WHERE chave_origem = 'T-2'")
    lotes = sec.lotes_do_banco(com_dados, CNPJ, ANO)
    saude = da_saude(com_dados)
    item = saude.linhas[0]["numero_item"]
    solto = next(l for l in lotes if l.secretaria == sec.SEM_SECRETARIA and any(a.chave == "T-2" for a in l.alvos)
                 and any(x["numero_item"] == item for x in l.linhas))
    for lote, chave in ((saude, "T-1"), (solto, "T-2"), (saude, "T-1")):
        r = sec.ler_resposta(resposta((item, [numero_do(lote, chave)], "provavel", "x")), lote)
        assert sec.gravar(com_dados, CNPJ, ANO, lote, r, "simulado", lotes)["aposentadas"] == 0
    assert {f[2] for f in fotos(com_dados) if f[5]} == {"T-1", "T-2"}


def test_a_linha_com_prova_escrita_sai_do_pedido_e_a_prova_nunca_e_tocada(com_dados, pedir):  # noqa: F811
    pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    prova = prova_gravada(com_dados)
    itens = {l["numero_item"] for lote in sec.lotes_do_banco(com_dados, CNPJ, ANO) for l in lote.linhas}
    assert len(itens) == 577 and itens.isdisjoint({208, 125, 549})
    plano, item, chave = tuple(com_dados.execute(
        "SELECT id_pca, numero_item, chave_alvo FROM ligacao_do_plano_anual WHERE tipo_alvo = 'compra' ORDER BY numero_item").fetchone())
    forjado = sec._montar("x", "s", [linha(item, plano=plano)], [compra(chave)], False)
    sec.gravar(com_dados, CNPJ, ANO, forjado, sec.ler_resposta(resposta((item, [1], "alto", "x")), forjado), "simulado")
    assert prova and prova_gravada(com_dados) == prova


def test_a_comparacao_por_palavras_nao_volta_a_propor_o_par_que_a_leitura_julgou(com_dados, pedir):  # noqa: F811
    pedir("ligacao_por_candidato.ligar", {"cnpj": CNPJ})
    item, tipo, chave = min(fotos(com_dados, "comparacao"))[:3]
    with db.escrever(com_dados):
        com_dados.execute("UPDATE ligacao_do_plano_anual SET como = 'modelo', vigente = FALSE WHERE numero_item = %s AND tipo_alvo = %s "
                          "AND chave_alvo = %s", (item, tipo, chave))
    pedir("ligacao_por_candidato.ligar", {"cnpj": CNPJ})
    assert pedir("ligacao_por_candidato.ligar", {"cnpj": CNPJ})["mudadas"] == 0
    assert (item, tipo, chave) in {f[:3] for f in fotos(com_dados) if not f[5]}


def test_a_rodada_para_na_primeira_falha_e_a_seguinte_so_le_o_que_faltou(com_dados):  # noqa: F811
    com_contratos(com_dados)
    total = len(sec.lotes_do_banco(com_dados, CNPJ, ANO))
    chamadas = []

    def falha_na_terceira(documento, texto, bloco):
        assert bloco == sec.BLOCO_FIXO and json.loads(texto)["linhas"]
        chamadas.append(documento)
        if len(chamadas) == 3:
            raise RuntimeError("teto do dia")
        return "isto não é JSON" if len(chamadas) == 2 else resposta()

    r = sec.ler_e_gravar(com_dados, CNPJ, ANO, falha_na_terceira, "simulado")
    assert total > 3 and (r.pedidos, r.lidos, r.respostas_invalidas) == (total, 2, 1) and r.parou_por == f"{chamadas[2]}: RuntimeError"
    r = sec.ler_e_gravar(com_dados, CNPJ, ANO, lambda *a: resposta(), "simulado")
    assert (r.ja_lidos, r.lidos, r.parou_por) == (1, total - 1, None)
    assert sec.ler_e_gravar(com_dados, CNPJ, ANO, falha_na_terceira, "simulado").ja_lidos == total


def test_a_porta_do_modelo_recebe_a_tarefa_da_leitura_por_secretaria():
    visto = []

    class Porta:
        @staticmethod
        def chamar(cfg, tarefa, entrada, *, bloco_fixo, registro):
            visto.append((tarefa, entrada, registro))
            return resposta()

    chamar = chamada_pelo_gateway("CFG", lambda documento: f"registro {documento}", Porta, tarefa=sec.TAREFA)
    assert chamar("2026#saude#1", "pedido", "fixo") == resposta() and visto == [("ligar_por_secretaria", "pedido", "registro 2026#saude#1")]


def test_as_operacoes_recusam_campo_estranho_pedido_velho_e_resposta_ruim(com_dados, pedir):  # noqa: F811
    assert {f"ligacao_por_secretaria.{o}" for o in ("pedidos", "pedido", "gravar", "da_linha")} <= set(compras_banco.OPERACOES)
    boa = sec.lotes_do_banco(com_dados, CNPJ, ANO)[0].impressao
    base = {"cnpj": CNPJ, "ano": ANO, "impressao": boa, "leitor": "sessao", "resposta": resposta()}
    for op, evento in (("pedidos", {"cnpj": CNPJ}), ("pedido", {"cnpj": CNPJ, "ano": ANO, "impressao": "0" * 64}),
                       ("gravar", {**base, "impressao": "0" * 64}), ("gravar", {**base, "resposta": "oi"}), ("gravar", {**base, "leitor": "Fulano de Tal"}),
                       ("gravar", {**base, "extra": 1}), ("da_linha", {"id_pca": "P"})):
        with pytest.raises(EventoInvalido):
            pedir(f"ligacao_por_secretaria.{op}", evento)
    assert com_dados.execute("SELECT COUNT(*) FROM leitura_da_ligacao_por_secretaria").fetchone()[0] == 0
