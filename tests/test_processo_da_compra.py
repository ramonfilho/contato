"""O processo de cada compra, do pedido até a assinatura (contato/processo_da_compra.py, migração 0014), num esquema vazio do
Postgres de teste. O isolamento entre secretarias tem o arquivo próprio, tests/test_login_por_secretaria.py."""
from __future__ import annotations

import datetime as dt
import json

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import db
from contato.lambdas import EventoInvalido, compras_banco

ETAPAS = ["pedido", "estudo-tecnico", "pesquisa-de-precos", "termo-de-referencia", "conferencia", "requisicao", "edital",
          "aprovacoes", "publicacao-e-disputa", "vencedor", "contrato"]
AGORA = "2026-12-19T10:00:00-03:00"
CNPJ_DO_CLIENTE = "18715508000131"  # um órgão que a migração 0011 põe na lista orgao_do_cliente, como incluído

@pytest.fixture(autouse=True)
def sem_a_trava_das_etapas(monkeypatch):
    """Aqui se testa o movimento em si. Que ele só vale depois do edital pronto está em tests/test_compra_em_andamento.py."""
    from contato import processo_da_compra as p
    monkeypatch.setattr(p, "PRIMEIRA_ETAPA_FORA_DA_PAGINA", "pedido")


def gravar_compra(con, chave, objeto="Compra de teste", cnpj=CNPJ_DO_CLIENTE):
    con.execute(
        "INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, unidade, ano_da_compra, numero_da_compra, objeto, situacao, "
        "publicada_em, link_do_portal, lido_em, atualizado_em) VALUES (%s, %s, 'Unidade de teste', 2026, '10', %s, "
        "'Divulgada', '2026-12-01', %s, %s, %s)", (chave, cnpj, objeto, f"https://portal.invalid/{chave}", AGORA, AGORA))


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    yield conexao
    conexao.close()


@pytest.fixture
def central(con):
    return acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central",
                                senha_clara="c" * 20)


@pytest.fixture
def saude(con):
    return acesso.criar_usuario(con, prefeitura="contagem", email="saude@teste.invalid", nome="Saude", papel="secretaria",
                                secretaria="saude", senha_clara="s" * 20)


@pytest.fixture
def faz(con):
    """faz("devolver", usuario, ...) chama a operação processo.devolver da função do banco."""
    return lambda op, usuario_id, **campos: compras_banco.executar(con, f"processo.{op}", {"usuario_id": usuario_id, **campos})


@pytest.fixture
def processo(faz, saude):
    return faz("abrir", saude, sistema="edital-com-ia", secretaria="saude", referencia="2026/1", titulo="Luvas")["id"]


def test_as_etapas_sao_as_do_fluxo_da_compra_na_ordem(con):
    linhas = con.execute("SELECT slug, passo FROM etapa_do_processo ORDER BY passo").fetchall()
    assert [l["slug"] for l in linhas] == ETAPAS
    assert [l["passo"] for l in linhas] == list(range(2, 13))


def test_do_pedido_a_assinatura_com_uma_devolucao_no_caminho(faz, saude, central, processo):
    lido = faz("ler", saude, processo_id=processo)
    assert lido["processo"]["etapa"] == "pedido" and lido["processo"]["etapa_nome"] == "Pedido"
    assert lido["processo"]["situacao"] == "aberto" and lido["historico"] == [] and lido["compras_publicadas"] == []
    for etapa in ETAPAS[1:5]:
        faz("avancar", saude, processo_id=processo, para_etapa=etapa)
    faz("devolver", central, processo_id=processo, para_etapa="pesquisa-de-precos", motivo="  A cotação passou de 6 meses.  ")
    lido = faz("ler", saude, processo_id=processo)
    assert lido["processo"]["etapa"] == "pesquisa-de-precos"
    devolucoes = [m for m in lido["historico"] if m["tipo"] == "devolucao"]
    assert [(m["de_etapa"], m["para_etapa"], m["motivo"]) for m in devolucoes] == [
        ("conferencia", "pesquisa-de-precos", "A cotação passou de 6 meses.")]
    assert abs(dt.datetime.fromisoformat(devolucoes[0]["feito_em"]) - dt.datetime.now(db.FUSO)) < dt.timedelta(minutes=5)
    for etapa in ETAPAS[3:]:
        faz("avancar", saude, processo_id=processo, para_etapa=etapa)
    faz("assinar", central, processo_id=processo)
    lido = faz("ler", saude, processo_id=processo)
    assert (lido["processo"]["etapa"], lido["processo"]["situacao"]) == ("contrato", "assinado")
    assert [m["tipo"] for m in lido["historico"]] == ["avanco"] * 4 + ["devolucao"] + ["avanco"] * 8 + ["assinatura"]
    assert all(m["motivo"] is None for m in lido["historico"] if m["tipo"] != "devolucao")
    json.dumps(lido)


def test_a_lista_de_processos_traz_a_etapa_de_cada_um(con, faz, saude, processo):
    faz("abrir", saude, sistema="edital-com-ia", secretaria="saude", referencia="2026/2", titulo="Seringas")
    faz("avancar", saude, processo_id=processo, para_etapa="estudo-tecnico")
    faz("avancar", saude, processo_id=processo, para_etapa="edital")  # a compra que pula etapa: o avanço diz aonde chega
    lista = compras_banco.executar(con, "acesso.processos", {"usuario_id": saude, "sistema": "edital-com-ia"})["processos"]
    assert {p["referencia"]: (p["etapa"], p["etapa_nome"]) for p in lista} == {
        "2026/1": ("edital", "Edital"), "2026/2": ("pedido", "Pedido")}
    assert next(p["id"] for p in lista if p["referencia"] == "2026/1") == processo


def test_o_movimento_guarda_quem_fez(con, faz, saude, central, processo):
    faz("avancar", saude, processo_id=processo, para_etapa="conferencia")
    faz("devolver", central, processo_id=processo, para_etapa="pedido", motivo="Falta a quantidade.")
    assert [l["usuario_id"] for l in con.execute("SELECT usuario_id FROM movimento_do_processo ORDER BY id").fetchall()] == [saude, central]


@pytest.mark.parametrize("op, campos, recusa", [
    ("devolver", {"para_etapa": "pedido", "motivo": "   "}, "motivo"),
    ("devolver", {"para_etapa": "pedido", "motivo": "x" * 2001}, "motivo"),
    ("devolver", {"para_etapa": "edital", "motivo": "Volta."}, "etapa anterior"),
    ("devolver", {"para_etapa": "conferencia", "motivo": "Volta."}, "etapa anterior"),
    ("avancar", {"para_etapa": "conferencia"}, "etapa posterior"),
    ("avancar", {"para_etapa": "pedido"}, "etapa posterior"),
    ("avancar", {"para_etapa": "nao-existe"}, "fora da lista"),
    ("assinar", {}, "ultima etapa"),
])
def test_movimento_fora_da_regra_e_recusado_e_nao_deixa_rastro(faz, saude, processo, op, campos, recusa):
    faz("avancar", saude, processo_id=processo, para_etapa="conferencia")
    antes = faz("ler", saude, processo_id=processo)
    with pytest.raises(EventoInvalido, match=recusa):
        faz(op, saude, processo_id=processo, **campos)
    assert faz("ler", saude, processo_id=processo) == antes


def test_depois_da_assinatura_o_processo_nao_anda(faz, saude, processo):
    faz("avancar", saude, processo_id=processo, para_etapa="contrato")
    faz("assinar", saude, processo_id=processo)
    for op, campos in (("devolver", {"para_etapa": "pedido", "motivo": "Volta."}), ("assinar", {})):
        with pytest.raises(EventoInvalido, match="ja foi assinado"):
            faz(op, saude, processo_id=processo, **campos)


def test_o_banco_recusa_devolucao_sem_motivo_mesmo_fora_do_programa(con, saude, processo):
    for tipo, motivo in (("devolucao", None), ("devolucao", "  "), ("avanco", "motivo que nao cabe aqui")):
        with pytest.raises(psycopg.errors.CheckViolation):
            con.execute("INSERT INTO movimento_do_processo (processo_id, tipo, de_etapa, para_etapa, motivo, usuario_id, feito_em) "
                        "VALUES (%s, %s, 'conferencia', 'pedido', %s, %s, %s)", (processo, tipo, motivo, saude, AGORA))


def test_referencia_repetida_na_mesma_secretaria_e_recusada_sem_mudar_o_processo(faz, saude, processo):
    with pytest.raises(EventoInvalido, match="ja tem um processo"):
        faz("abrir", saude, sistema="edital-com-ia", secretaria="saude", referencia="2026/1", titulo="Outro título")
    assert faz("ler", saude, processo_id=processo)["processo"]["titulo"] == "Luvas"


def test_a_compra_publicada_fica_ligada_ao_processo(con, faz, saude, central, processo):
    for chave in ("COMPRA-1", "COMPRA-2"):
        gravar_compra(con, chave, f"Luvas {chave}")
    assert faz("ligar_compra", central, processo_id=processo, chave_compra="COMPRA-1")["nova"] is True
    assert faz("ligar_compra", central, processo_id=processo, chave_compra="COMPRA-1")["nova"] is False
    assert faz("ligar_compra", central, processo_id=processo, chave_compra="COMPRA-2")["nova"] is True  # a licitação repetida
    compras = faz("ler", saude, processo_id=processo)["compras_publicadas"]
    assert [(c["chave_origem"], c["objeto"], c["publicada_em"]) for c in compras] == [
        ("COMPRA-1", "Luvas COMPRA-1", "2026-12-01"), ("COMPRA-2", "Luvas COMPRA-2", "2026-12-01")]
    with pytest.raises(EventoInvalido, match="fora das compras da prefeitura"):
        faz("ligar_compra", central, processo_id=processo, chave_compra="COMPRA-9")  # a compra que não existe


def retrato(con):
    """Tudo o que existe nas três tabelas do processo, lido pelo dono do banco, que a regra de acesso não filtra."""
    return {t: [tuple(l) for l in con.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()]
            for t in ("processo", "movimento_do_processo", "compra_publicada_do_processo")}


@pytest.fixture
def outra_prefeitura(con):
    """Uma segunda prefeitura no mesmo banco, sem a marca de dona da lista de órgãos, com o central dela."""
    outra = {**acesso.carregar_cadastro(), "prefeitura": {"slug": "outra-cidade", "nome": "Prefeitura de Teste"},
             "secretarias": [{"slug": "sec-da-outra", "nome": "Secretaria de Obras", "administracao": "direta"}]}
    acesso.semear_cadastro(con, outra)
    return acesso.criar_usuario(con, prefeitura="outra-cidade", email="central@outra.invalid", nome="Central da outra",
                                papel="central", senha_clara="o" * 20)


def test_so_a_prefeitura_do_cadastro_e_dona_da_lista_de_orgaos_e_o_banco_aceita_uma_so(con, outra_prefeitura):
    donas = con.execute("SELECT slug FROM prefeitura WHERE dona_da_lista_de_orgaos").fetchall()
    assert [l["slug"] for l in donas] == ["contagem"]
    with pytest.raises(psycopg.errors.UniqueViolation):
        con.execute("UPDATE prefeitura SET dona_da_lista_de_orgaos = true WHERE slug = 'outra-cidade'")
    with pytest.raises(acesso.CadastroInvalido):
        acesso.semear_cadastro(con, {**acesso.carregar_cadastro(), "prefeitura": {"slug": "x-y", "nome": "X", "dona_da_lista_de_orgaos": "sim"}})


def test_a_outra_prefeitura_nao_liga_compra_da_primeira_nem_pelo_programa_nem_pelo_banco(con, faz, central, outra_prefeitura, processo):
    gravar_compra(con, "COMPRA-1")
    do_outro = faz("abrir", outra_prefeitura, sistema="edital-com-ia", secretaria="sec-da-outra", referencia="o-1", titulo="Obra")["id"]
    antes = retrato(con)
    with pytest.raises(EventoInvalido, match="fora das compras da prefeitura"):
        faz("ligar_compra", outra_prefeitura, processo_id=do_outro, chave_compra="COMPRA-1")
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
        with acesso.acao_do_usuario(con, outra_prefeitura) as a:
            a.execute("INSERT INTO compra_publicada_do_processo (processo_id, chave_compra, usuario_id, ligada_em) "
                      "VALUES (%s, 'COMPRA-1', %s, %s)", (do_outro, outra_prefeitura, AGORA))
    assert retrato(con) == antes and faz("ler", outra_prefeitura, processo_id=do_outro)["compras_publicadas"] == []
    assert faz("ligar_compra", central, processo_id=processo, chave_compra="COMPRA-1")["nova"] is True  # a dona continua ligando


@pytest.mark.parametrize("cnpj, situacao", [("11111111000111", None), (CNPJ_DO_CLIENTE, "duvida"), (CNPJ_DO_CLIENTE, "excecao")])
def test_compra_de_orgao_fora_da_lista_ou_nao_incluido_nao_se_liga(con, faz, central, processo, cnpj, situacao):
    gravar_compra(con, "COMPRA-1", cnpj=cnpj)
    if situacao:
        con.execute("UPDATE orgao_do_cliente SET situacao = %s WHERE cnpj = %s", (situacao, cnpj))
    with pytest.raises(EventoInvalido, match="fora das compras da prefeitura"):
        faz("ligar_compra", central, processo_id=processo, chave_compra="COMPRA-1")


def test_a_prova_grava_le_tenta_o_acesso_cruzado_e_nao_deixa_linha(con, central, processo):
    gravar_compra(con, "COMPRA-1")
    antes = retrato(con)
    r = compras_banco.executar(con, "prova.processo", {"usuario_id": central, "sistema": "edital-com-ia", "secretaria": "saude",
                                                        "outra": "educacao"})
    json.dumps(r)
    assert r["ok"] is True, [p for p in r["passos"] if not p["certo"]]
    assert r["compra_usada"] == "COMPRA-1" and len(r["passos"]) == 17
    vistos = {p["passo"]: p["visto"] for p in r["passos"]}
    assert vistos["educacao avanca pelo programa"] == "o programa recusou: processo fora do alcance do usuario"
    assert vistos["central le a etapa"] == "pesquisa-de-precos"
    assert retrato(con) == antes and not con.in_transaction
    assert con.execute("SELECT current_user AS u").fetchone()["u"] != acesso.PAPEL_DE_LEITURA


def test_a_prova_sem_compra_no_banco_tambem_fecha_e_nao_deixa_linha(con, central):
    antes = retrato(con)
    r = compras_banco.executar(con, "prova.processo", {"usuario_id": central, "sistema": "edital-com-ia", "secretaria": "saude",
                                                        "outra": "educacao"})
    assert r["ok"] is True and r["compra_usada"] is None
    assert retrato(con) == antes


@pytest.mark.parametrize("onde", ["_mover_em", "_ligar_em", "_ler_em", "_tentar"])
def test_erro_no_meio_da_prova_desfaz_tudo(con, central, processo, monkeypatch, onde):
    from contato import processo_da_compra
    gravar_compra(con, "COMPRA-1")
    antes = retrato(con)
    original = getattr(processo_da_compra, onde)
    chamadas = []

    def quebra_na_segunda(*args, **kwargs):
        chamadas.append(1)
        if len(chamadas) == 2:
            raise RuntimeError("queda no meio da prova")
        return original(*args, **kwargs)

    monkeypatch.setattr(processo_da_compra, onde, quebra_na_segunda)
    with pytest.raises(RuntimeError, match="queda no meio"):
        processo_da_compra.prova(con, central, sistema="edital-com-ia", secretaria="saude", outra="educacao")
    assert retrato(con) == antes and not con.in_transaction
    assert con.execute("SELECT current_user AS u").fetchone()["u"] != acesso.PAPEL_DE_LEITURA


@pytest.mark.parametrize("campos, recusa", [
    ({"secretaria": "saude", "outra": "saude"}, "duas secretarias"),
    ({"secretaria": "saude", "outra": "nao-existe"}, "fora do alcance"),
    ({"secretaria": "nao-existe", "outra": "educacao"}, "fora do alcance"),
])
def test_a_prova_recusa_pedido_errado_sem_deixar_linha(con, central, campos, recusa):
    antes = retrato(con)
    with pytest.raises(EventoInvalido, match=recusa):
        compras_banco.executar(con, "prova.processo", {"usuario_id": central, "sistema": "edital-com-ia", **campos})
    assert retrato(con) == antes


def test_a_prova_so_roda_com_usuario_central(con, saude):
    with pytest.raises(EventoInvalido, match="central"):
        compras_banco.executar(con, "prova.processo", {"usuario_id": saude, "sistema": "edital-com-ia", "secretaria": "saude",
                                                        "outra": "educacao"})


def test_processo_gravado_antes_da_0014_aparece_no_pedido(con, faz, saude):
    antigo = acesso.registrar_processo(con, sistema="plano-anual", secretaria="saude", referencia="antigo", titulo="De carga")
    assert faz("ler", saude, processo_id=antigo)["processo"]["etapa"] == "pedido"


@pytest.mark.parametrize("op, argumentos", [
    ("processo.ler", {"usuario_id": 1}), ("processo.ler", {"usuario_id": 1, "processo_id": "1"}),
    ("processo.ler", {"usuario_id": True, "processo_id": 1}), ("processo.ler", {"usuario_id": 1, "processo_id": 1, "a_mais": 1}),
    ("processo.avancar", {"usuario_id": 1, "processo_id": 1, "para_etapa": 3}),
    ("processo.devolver", {"usuario_id": 1, "processo_id": 1, "para_etapa": "pedido"}),
    ("processo.abrir", {"usuario_id": 1, "sistema": "edital-com-ia", "secretaria": "saude", "referencia": "", "titulo": "x"}),
])
def test_campo_errado_e_recusado_antes_de_tocar_no_banco(op, argumentos):
    with pytest.raises(EventoInvalido):
        compras_banco.executar(None, op, argumentos)


@pytest.mark.parametrize("cnpj", ["08435854000102", "16694465000120", "18561209000190"])
def test_compra_da_transcon_da_funec_e_da_camara_nao_se_liga_a_processo_depois_que_sairam_da_lista(con, faz, central, processo, cnpj):
    gravar_compra(con, "COMPRA-1", cnpj=cnpj)  # migração 0026: as três estão em excecao, com processo de compra próprio
    with pytest.raises(EventoInvalido, match="fora das compras da prefeitura"):
        faz("ligar_compra", central, processo_id=processo, chave_compra="COMPRA-1")
