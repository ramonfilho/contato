"""As exigências que vêm das decisões dos tribunais de contas (item 0.1.5, 19/12/2026): o arquivo gerado, as contagens por
tribunal e por causa, o trecho de cada uma, a carga ao lado da lista da lei e dos decretos e o CHECK da origem no banco."""
from __future__ import annotations

import json
import re
from collections import Counter

import psycopg
import pytest

from contato import db
from contato import exigencias_da_compra as lista
from contato import exigencias_das_decisoes as gerador
from contato.frases_das_decisoes import CLASSE_DOCUMENTO
from contato.lambdas import compras_banco
from scripts import compara_exigencias_com_o_banco as comparador

DECISOES = gerador.ler_decisoes()
EXIGENCIAS = lista.carregar_decisoes()
POR_TRIBUNAL = {"TCE-MG": 130, "TCU": 46}
POR_CAUSA = {
    "julgamento_habilitacao_desclassificacao": 28, "contrato_alteracao_execucao": 19, "planejamento_termo_de_referencia": 20,
    "restricao_de_competitividade_generica": 12, "qualificacao_tecnica": 14, "registro_de_precos_inadequado": 13,
    "pesquisa_de_precos_e_orcamento": 12, "contratacao_direta_sem_requisito": 10, "documentos_de_habilitacao": 6,
    "parcelamento_do_objeto": 9, "publicidade_e_prazos": 7, "direcionamento_ou_fraude": 6, "marca_amostra_exigencia": 5,
    "pagamento_ordem_cronologica": 4, "modalidade_ou_criterio_de_julgamento": 5, "qualificacao_economica": 2,
    "restricao_geografica": 1, "fracionamento_de_despesa": 1, "plataforma_eletronica": 1, "tratamento_me_epp": 1,
}
FORA = gerador.ler_decisoes(gerador.FORA)
MOTIVOS_DA_SAIDA = {
    "vaga sem trecho melhor", "processual", "cópia", "errada sem conserto",
    "revisão: a ementa não traz o ponto", "revisão: ponto improcedente", "revisão: desfecho incerto na ementa",
    "revisão: a ementa não dá o conteúdo específico",
    "releitura: ponto improcedente", "não se aplica à prefeitura",
}
SEPARADOR = " (...) "
TERMOS_DE_MODALIDADE = ("pregão eletrônico", "pregão presencial", "tomada de preços", "registro de preço", "credenciamento",
                        "dispensa", "inexigibilidade", "técnica e preço", "concorrência")


def test_o_gerador_reproduz_o_arquivo_do_repositorio_byte_a_byte():
    assert gerador.em_jsonl(gerador.montar(DECISOES)) == lista.DECISOES_PADRAO.read_text(encoding="utf-8")


def test_uma_exigencia_por_decisao_da_entrada_e_a_contagem_por_tribunal_bate():
    assert len(EXIGENCIAS) == len(DECISOES) == sum(POR_TRIBUNAL.values())
    assert dict(Counter(e["tribunal"] for e in EXIGENCIAS)) == POR_TRIBUNAL
    assert dict(Counter(d["tribunal"] for d in DECISOES)) == POR_TRIBUNAL


def test_a_contagem_por_causa_bate_com_a_da_entrada():
    assert sum(POR_CAUSA.values()) == len(EXIGENCIAS)
    assert dict(Counter(d["causa_id"] for d in DECISOES)) == POR_CAUSA
    assert set(POR_CAUSA) <= set(CLASSE_DOCUMENTO)


def test_as_decisoes_que_sairam_ficam_registradas_com_o_motivo_e_nao_viram_exigencia():
    saidas = {(f["tribunal"], f["numero"], f["chave"]) for f in FORA}
    entradas = {(d["tribunal"], d["numero"], d["chave"]) for d in DECISOES}
    assert len(FORA) == len(saidas) > 0 and {f["motivo"] for f in FORA} <= MOTIVOS_DA_SAIDA
    assert not saidas.intersection(entradas)
    assert {f["causa_id"] for f in FORA if f["motivo"] == "processual"} == {"descumprimento_de_determinacao"}
    assert "descumprimento_de_determinacao" not in {d["causa_id"] for d in DECISOES}


def test_a_lista_segue_o_texto_da_decisao_como_na_decisao_165():
    """23/12/2026: saem os 3 pontos que o tribunal julgou improcedentes, ficam os 4 que ele confirmou, e 6 mudam de documento.
    Os 2 de defeito corrigido pela prefeitura ficam (Decisão 168)."""
    da_releitura = [f for f in FORA if f["motivo"].startswith("releitura:")]
    assert {f["numero"] for f in da_releitura} == {"Denúncia 1156671", "Denúncia 1157142", "Acórdão 1153/2024 Plenário"}
    assert all(f["detalhe"].strip() for f in da_releitura)
    documento = {(e["tribunal"], e["numero"], e["ano"]) if e["tribunal"] == "TCU" else e["numero"]: e["documento"] for e in EXIGENCIAS}
    assert (documento[1153907], documento[1114666]) == ("edital", "processo")
    assert (documento["TCU", 2666, 2025], documento["TCU", 3332, 2024]) == ("termo_de_referencia", "contrato")
    assert {n: documento[n] for n in (1160275, 1161109, 1167029, 1101701, 1119850, 1120000)} == {
        1160275: "edital", 1161109: "termo_de_referencia", 1167029: "termo_de_referencia", 1101701: "termo_de_referencia",
        1119850: "contrato", 1120000: "pesquisa_de_precos"}
    assert (documento[1144902], documento[1199776]) == ("edital", "processo")
    # a classe da entrada só escolhe o documento: ela pode diferir da que o banco guarda na decisão, e não vai para a lista
    assert not [e for e in EXIGENCIAS if "causa_id" in e]


# As 18 que entraram em 23/12/2026 (Decisão 192 do Ramon), conferidas uma a uma no texto completo da decisão, e o documento de cada uma
ENTRARAM_PELO_TEXTO_COMPLETO = {
    ("TCE-MG", "Denúncia 1092356"): "termo_de_referencia",
    ("TCE-MG", "Denúncia 1102212"): "ata_da_sessao",
    ("TCE-MG", "Denúncia 1112543"): "edital",
    ("TCE-MG", "Denúncia 1127512"): "edital",
    ("TCE-MG", "Denúncia 1144911"): "edital",
    ("TCE-MG", "Denúncia 1164114"): "termo_de_referencia",
    ("TCE-MG", "Denúncia 1177447"): "ata_de_registro_de_precos",
    ("TCE-MG", "Denúncia 1182189"): "edital",
    ("TCE-MG", "Denúncia 1204068"): "estudo_tecnico",
    ("TCE-MG", "Representação 1141567"): "pesquisa_de_precos",
    ("TCE-MG", "Representação 1181377"): "ata_de_registro_de_precos",
    ("TCE-MG", "Denúncia 1127995"): "edital",
    ("TCE-MG", "Denúncia 1157157"): "contrato",
    ("TCU", "Acórdão 1589/2024 Plenário"): "edital",
    ("TCU", "Acórdão 799/2026 Plenário"): "ata_da_sessao",
    ("TCU", "Acórdão 818/2025 Segunda Câmara"): "edital",
    ("TCU", "Acórdão 2009/2025 Plenário"): "ata_da_sessao",
    ("TCU", "Acórdão 2695/2025 Plenário"): "edital",
}


def test_as_18_conferidas_no_texto_completo_entram_com_a_prova_e_a_observacao_guardadas_na_entrada():
    novas = {(d["tribunal"], d["numero"]): d for d in DECISOES if "trecho_do_texto_completo" in d}
    assert set(novas) == set(ENTRARAM_PELO_TEXTO_COMPLETO)
    assert all(d["trecho_do_texto_completo"].strip() and d["detalhe"].strip() for d in novas.values())
    na_lista = {d["chave"]: e for d, e in zip(DECISOES, EXIGENCIAS, strict=True)}
    assert {c: na_lista[d["chave"]]["documento"] for c, d in novas.items()} == ENTRARAM_PELO_TEXTO_COMPLETO
    # a prova e a observação ficam na entrada: a lista e o banco não ganham campo
    assert all(set(e) == set(lista.CAMPOS_DECISAO) for e in EXIGENCIAS)


def test_as_que_nao_passaram_ficam_fora_da_lista():
    # 1107547: o tribunal só viu indício. 1112554: a classe descumprimento_de_determinacao é proibida na lista.
    # 1093/2026: o tribunal julgou regular o que o edital fazia, e a Decisão 165 deixa fora o ponto que o tribunal não confirmou.
    # 1733/2025: só vale em licitação federal (Decisão 194), e está em decisoes_fora_da_lista.jsonl.
    assert {d["numero"] for d in DECISOES}.isdisjoint({"Representação 1107547", "Representação 1112554", "Acórdão 1093/2026 Plenário",
                                                       "Acórdão 1733/2025 Plenário"})
    assert [f["numero"] for f in FORA if f["motivo"] == "não se aplica à prefeitura"] == ["Acórdão 1733/2025 Plenário"]


def test_cada_passagem_do_trecho_do_tce_mg_e_copia_literal_da_ementa():
    for d in DECISOES:
        if d["tribunal"] == "TCE-MG":
            partes = d["trecho"].split(SEPARADOR)
            assert 1 <= len(partes) <= 3 and all(p and p in d["ementa"] for p in partes), d["numero"]


def test_nenhuma_frase_termina_dizendo_so_que_o_tribunal_apontou():
    assert not [e["chave"] for e in EXIGENCIAS if re.search(r"tribunal (apontou|apontado)", e["exigencia"])]


def test_a_modalidade_da_condicao_aparece_no_trecho_da_decisao():
    sem = [e["chave"] for e in EXIGENCIAS if e["condicao"] and e["tribunal"] == "TCE-MG"
           for termo in TERMOS_DE_MODALIDADE if termo in e["condicao"].lower() and termo not in e["trecho"].lower()]
    assert sem == []


def test_cada_decisao_da_entrada_foi_rotulada_por_modelo_e_nenhuma_veio_de_regra():
    # a entrada só tem decisão com como_causa = leitura: o arquivo é o que a tabela devolve com so_rotuladas_por_modelo
    assert all(d["causa"].strip() and d["causa_id"] for d in DECISOES)
    assert len({(d["tribunal"], d["numero"], d["chave"]) for d in DECISOES}) == len(DECISOES)
    assert all(e["conferencia"] == "pessoa" for e in EXIGENCIAS)


def test_nenhuma_exigencia_fica_sem_trecho_nem_sem_link():
    assert all(e["trecho"].strip() and e["link"].startswith("https://") for e in EXIGENCIAS)
    assert {e["trecho"] for e in EXIGENCIAS} == {d["trecho"] for d in DECISOES}


def test_o_artigo_so_entra_quando_a_decisao_cita_e_a_lei_antiga_fica_marcada():
    citam = {d["chave"]: d["artigo"] for d in DECISOES if d["artigo"]}
    assert len(citam) == sum(bool(d["artigo"]) for d in DECISOES)
    for e, d in zip(EXIGENCIAS, DECISOES, strict=True):
        if d["artigo"]:
            assert e["artigo"].startswith(d["artigo"].strip())
            assert ("lei antiga" in e["artigo"]) == ("8.666" in d["artigo"])
        else:
            assert e["artigo"] == "não citado"
    assert sum("lei antiga" in e["artigo"] for e in EXIGENCIAS) == sum("8.666" in d["artigo"] for d in DECISOES)


def test_quando_se_aplica_sempre_so_sem_condicao():
    assert {e["quando_se_aplica"] for e in EXIGENCIAS} <= set(lista.QUANDO)
    assert all((e["quando_se_aplica"] == "sempre") == (e["condicao"] is None) for e in EXIGENCIAS)


def test_a_lista_da_lei_e_dos_decretos_continua_com_444_e_nao_aceita_decisao():
    assert len(lista.carregar()) == 444
    with pytest.raises(lista.ListaInvalida):
        lista._ler(lista.DECISOES_PADRAO, lista.CAMPOS, lista.NORMAS)


def test_o_tribunal_tem_de_ser_o_da_norma(tmp_path):
    ruim = {**EXIGENCIAS[0], "tribunal": "TCU"}
    arquivo = tmp_path / "x.jsonl"
    arquivo.write_text(json.dumps(ruim, ensure_ascii=False) + "\n", encoding="utf-8")
    with pytest.raises(lista.ListaInvalida):
        lista.carregar_decisoes(arquivo)


# ---------- a carga no banco ----------

@pytest.fixture
def con(banco_url):
    conexao = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield conexao
    conexao.close()


def _gravar_as_duas(con):
    da_lei = lista.gravar(con, lista.carregar())
    das_decisoes = lista.gravar(con, EXIGENCIAS, lista.CAMPOS_DECISAO, lista.NORMAS_DAS_DECISOES)
    return da_lei, das_decisoes


def test_as_duas_listas_juntas_ficam_com_444_mais_as_das_decisoes_e_uma_nao_retira_a_outra(con):
    da_lei, das_decisoes = _gravar_as_duas(con)
    assert da_lei == {"exigencias": 444, "novas": 444, "mudadas": 0, "retiradas": 0}
    assert das_decisoes == {"exigencias": len(EXIGENCIAS), "novas": len(EXIGENCIAS), "mudadas": 0, "retiradas": 0}
    ativas = con.execute("SELECT norma, count(*) AS n FROM exigencia_do_documento_da_compra WHERE retirada_em IS NULL "
                         "GROUP BY norma").fetchall()
    assert {a["norma"]: a["n"] for a in ativas}["decisao_tce_mg"] == POR_TRIBUNAL["TCE-MG"]
    assert {a["norma"]: a["n"] for a in ativas}["decisao_tcu"] == POR_TRIBUNAL["TCU"]
    assert sum(a["n"] for a in ativas if a["norma"] in ("lei", "decreto")) == 444
    # carregar de novo, em qualquer ordem, não muda nem retira nada
    assert lista.gravar(con, EXIGENCIAS, lista.CAMPOS_DECISAO, lista.NORMAS_DAS_DECISOES)["retiradas"] == 0
    assert lista.gravar(con, lista.carregar()) == {"exigencias": 444, "novas": 0, "mudadas": 0, "retiradas": 0}


def test_decisao_que_sai_do_arquivo_e_retirada_sem_tocar_na_lei(con):
    _gravar_as_duas(con)
    resultado = lista.gravar(con, EXIGENCIAS[:-1], lista.CAMPOS_DECISAO, lista.NORMAS_DAS_DECISOES)
    assert resultado["retiradas"] == 1
    assert con.execute("SELECT count(*) AS n FROM exigencia_do_documento_da_compra WHERE retirada_em IS NULL "
                       "AND norma IN ('lei', 'decreto')").fetchone()["n"] == 444


@pytest.mark.parametrize("mudanca", [
    pytest.param({"tribunal": None}, id="decisao sem tribunal"),
    pytest.param({"link": None}, id="decisao sem link"),
    pytest.param({"tribunal": "TCU"}, id="tribunal de outra norma"),
    pytest.param({"norma": "lei"}, id="lei com tribunal e link"),
])
def test_o_banco_recusa_a_origem_fora_da_regra(con, mudanca):
    base = {**EXIGENCIAS[0], **mudanca}
    colunas = ", ".join(lista.CAMPOS_DECISAO)
    marcas = ", ".join(["%s"] * (len(lista.CAMPOS_DECISAO) + 2))
    with pytest.raises(psycopg.errors.CheckViolation):
        con.execute(f"INSERT INTO exigencia_do_documento_da_compra ({colunas}, gravada_em, atualizada_em) VALUES ({marcas})",
                    (*(base[c] for c in lista.CAMPOS_DECISAO), "2026-12-19", "2026-12-19"))
        con.commit()


def test_cada_saida_da_revisao_traz_o_detalhe_e_nenhuma_virou_exigencia():
    da_revisao = [f for f in FORA if f["motivo"].startswith("revisão:")]
    assert len(da_revisao) == 29 and all(f["detalhe"].strip() for f in da_revisao)


def test_o_artigo_do_tce_mg_aparece_na_ementa_como_a_decisao_cita():
    espaco = lambda t: re.sub(r"\s+", " ", t).lower()
    for d in DECISOES:
        if d["tribunal"] == "TCE-MG" and d["artigo"] and " e Lei n. " not in d["artigo"]:
            assert espaco(d["artigo"]) in espaco(d["ementa"]), d["artigo"]


def test_o_trecho_do_tcu_e_a_frase_inteira_do_enunciado_sem_corte_no_meio():
    for d in DECISOES:
        if d["tribunal"] == "TCU":
            assert d["trecho"].rstrip().endswith((".", ")", "ano", "2021", "lei", "da")) or len(d["trecho"]) > 150
            assert not d["trecho"].endswith((" da", " o", " de", " e", " em", " sob"))


def test_o_trecho_do_tcu_esta_inteiro_no_texto_gravado_da_decisao():
    """Um trecho de duas passagens (acórdão 2271/2026) só confere se a decisão grava o enunciado inteiro."""
    from contato import decisoes_tcu as t
    i = {"key": "K", "acordao": "1/2026", "colegiado": "Plenário", "informativo": "1", "ano_do_acordao": 2026, "natureza": "Representação",
         "enunciado": "Primeira frase longa. Segunda frase com o artigo (art. 1º da Lei 1/2000).", "texto_do_item": "x"}
    linha = t.linha_do_item(i, {"grupo": "sem_causa_escrita", "causa": "", "causa_id": "", "documento": ""})
    assert linha["decisao"].endswith(i["enunciado"]) and linha["trecho"] in linha["decisao"]


# ---------- a leitura exigencias.contar, que o conferente chama no ar ----------

def test_exigencias_contar_fecha_a_soma_por_tribunal_com_o_total(con):
    assert "exigencias.contar" in compras_banco.OPERACOES
    assert compras_banco.executar(con, "exigencias.contar", {}) == {
        "total": 0, "retiradas": 0, "por_tribunal": {}, "por_documento": {}, "por_norma": {}}
    _gravar_as_duas(con)
    r = compras_banco.executar(con, "exigencias.contar", {})
    assert r["total"] == 444 + len(EXIGENCIAS) and r["retiradas"] == 0
    assert r["por_tribunal"] == {**POR_TRIBUNAL, "sem_tribunal": 444}
    assert sum(r["por_tribunal"].values()) == r["total"] == sum(r["por_documento"].values()) == sum(r["por_norma"].values())
    assert r["por_norma"]["decisao_tce_mg"] == POR_TRIBUNAL["TCE-MG"] and r["por_norma"]["decisao_tcu"] == POR_TRIBUNAL["TCU"]
    assert r["por_norma"]["lei"] + r["por_norma"]["decreto"] == 444
    # só números e nomes de grupo: nenhum texto de exigência, trecho ou link
    texto = json.dumps(r, ensure_ascii=False)
    assert not any(e["exigencia"] in texto or e["link"] in texto for e in EXIGENCIAS)


def test_exigencias_contar_nao_conta_a_retirada_e_nao_escreve_nada(con):
    _gravar_as_duas(con)
    lista.gravar(con, EXIGENCIAS[:-1], lista.CAMPOS_DECISAO, lista.NORMAS_DAS_DECISOES)
    antes = con.execute("SELECT count(*) AS n, max(atualizada_em) AS m FROM exigencia_do_documento_da_compra").fetchone()
    r = compras_banco.executar(con, "exigencias.contar", {})
    assert r["total"] == 444 + len(EXIGENCIAS) - 1 and r["retiradas"] == 1
    assert con.execute("SELECT count(*) AS n, max(atualizada_em) AS m FROM exigencia_do_documento_da_compra").fetchone() == antes
    with compras_banco.leitura_do_piloto.transacao_so_leitura(con):
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            con.execute("UPDATE exigencia_do_documento_da_compra SET exigencia = exigencia")


@pytest.mark.parametrize("argumentos", [{"tribunal": "TCU"}, {"tribunal": "TCU'; DROP TABLE exigencia_do_documento_da_compra; --"},
                                        {"limite": 1}, {"sql": "SELECT 1"}, {"usuario_id": 1}])
def test_exigencias_contar_nao_aceita_parametro_que_vire_sql(con, argumentos):
    _gravar_as_duas(con)
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "exigencias.contar", argumentos)
    assert compras_banco.executar(con, "exigencias.contar", {})["total"] == 444 + len(EXIGENCIAS)


# ---------- a leitura exigencias.textos, que a prova no ar compara com os arquivos ----------

def _do_arquivo() -> dict[str, dict]:
    das_leis = [{**e, "link": None, "tribunal": None} for e in lista.carregar()]
    return {e["chave"]: e for e in das_leis + EXIGENCIAS}


def test_exigencias_textos_devolve_cada_campo_de_cada_linha_igual_ao_arquivo(con):
    assert "exigencias.textos" in compras_banco.OPERACOES
    assert compras_banco.executar(con, "exigencias.textos", {}) == {"total": 0, "exigencias": []}
    _gravar_as_duas(con)
    r = compras_banco.executar(con, "exigencias.textos", {})
    assert r["total"] == len(r["exigencias"]) == 444 + len(EXIGENCIAS) == 620
    assert {e["chave"]: e for e in r["exigencias"]} == _do_arquivo()
    assert len(json.dumps(r).encode()) < 3_000_000  # a resposta da função da nuvem tem teto de 6 MB


def test_exigencias_textos_nao_traz_a_retirada_nao_recebe_campo_e_nao_escreve(con):
    _gravar_as_duas(con)
    lista.gravar(con, EXIGENCIAS[:-1], lista.CAMPOS_DECISAO, lista.NORMAS_DAS_DECISOES)
    foto = "SELECT * FROM exigencia_do_documento_da_compra ORDER BY chave"
    antes = con.execute(foto).fetchall()
    r = compras_banco.executar(con, "exigencias.textos", {})
    assert r["total"] == 619 and EXIGENCIAS[-1]["chave"] not in {e["chave"] for e in r["exigencias"]}
    assert con.execute(foto).fetchall() == antes
    for argumentos in ({"limite": 1}, {"chave": "x"}, {"usuario_id": 1}):
        with pytest.raises(compras_banco.EventoInvalido):
            compras_banco.executar(con, "exigencias.textos", argumentos)


def test_a_comparacao_com_o_arquivo_aponta_a_que_falta_a_que_sobra_e_o_campo_diferente(con, tmp_path, capsys):
    _gravar_as_duas(con)
    resposta = {"ok": True, "op": "exigencias.textos", "resultado": compras_banco.executar(con, "exigencias.textos", {})}
    arquivo = tmp_path / "resposta.json"
    arquivo.write_text(json.dumps(resposta), encoding="utf-8")
    assert comparador.main([str(arquivo)]) == 0
    assert "620 no banco, 620 nos arquivos, 620 iguais" in capsys.readouterr().out
    linhas = resposta["resultado"]["exigencias"]
    sumiu, mudou = linhas.pop(0), linhas[0]
    mudou["trecho"] += " "
    linhas.append({**sumiu, "chave": "sobra"})
    arquivo.write_text(json.dumps(resposta), encoding="utf-8")
    assert comparador.main([str(arquivo)]) == 1
    saida = capsys.readouterr().out
    assert "620 no banco, 620 nos arquivos, 618 iguais" in saida
    assert f"falta no banco: {sumiu['chave']}" in saida and "sobra no banco: sobra" in saida
    assert f"diferente: {mudou['chave']} (trecho)" in saida
    arquivo.write_text(json.dumps({"ok": False, "op": "exigencias.textos", "erro": "x"}), encoding="utf-8")
    assert comparador.main([str(arquivo)]) == 2
