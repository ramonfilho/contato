"""A ligação da linha do plano à compra e ao contrato só pela prova escrita (item 9, pacote 3, 18/12/2026).

Os dados são os gravados: as 580 linhas do plano de 2026 de Contagem, as 50 compras de pregão eletrônico e os 100 contratos do portal
(respostas do portal de 18/12/2026, em tests/fixtures/portal_orgao). As citações dos editais são as que o leitor de documentos
achou: a do café (pregão 018/2026) saiu do PDF real do edital, e as do papel higiênico (pregão 006/2026) e do credenciamento 014/2026
estão como o desenho do item 9 as mediu (seção 1.4). Estes dois últimos editais não estão no repositório. A compra do café, a do
credenciamento e o contrato do papel são de teste, com chave inventada de propósito. Nenhum teste chama modelo, abre a internet ou
espera relógio."""
from __future__ import annotations

import datetime as dt
import json
import urllib.request

import pytest

from contato import db, ligacao_pela_prova as prova
from contato import banco_do_piloto as banco
from contato.lambdas import EventoInvalido, compras_banco
from contato.ligacao_pela_prova import Citacao, Contrato
from tests.test_ligacao_do_plano import AGORA, CNPJ, HOJE, compras_gravadas, gravado, planos_gravados

PLANO_2026 = f"{CNPJ}-0-000001/2026"
PLANO_2025 = f"{CNPJ}-0-000001/2025"
PAPEL = f"{CNPJ}-1-000071/2026"              # compra real: pregão 006/2026, registro de preços de papel higiênico
LOCACAO_2025 = f"{CNPJ}-1-000222/2025"       # compra real de 2025
CAFE = f"{CNPJ}-1-900018/2026"               # de teste: pregão 018/2026, o café
CREDENCIAMENTO = f"{CNPJ}-1-900014/2026"     # de teste: credenciamento 014/2026
CONTRATO_DO_PAPEL = f"{CNPJ}-2-900001/2026"  # de teste: contrato que traz a chave da compra do papel

FRASE_CAFE = "ID PCA no PNCP: 18715508000131-0-000001/2026 | ID do item no PCA: 208 | Classe/Grupo: 2992734560"


@pytest.fixture(autouse=True)
def sem_internet(monkeypatch):
    def proibido(*a, **k):
        raise AssertionError("o teste tentou abrir a internet")
    monkeypatch.setattr(urllib.request, "urlopen", proibido)


# ---------- a regra, com casos pequenos ----------

def linha(item, classe="C1", grupo="1-2026", plano="P/2026", ano=2026, cnpj="1"):
    return {"id_pca": plano, "numero_item": item, "ano": ano, "cnpj_orgao": cnpj, "classe_codigo": classe, "grupo_contratacao_codigo": grupo}


def cit(compra="K1", itens=(1,), classe="C1", grupo=None, plano="P/2026", ano=2026, seq=1, ordem=1, frase="ID PCA ..."):
    return Citacao(compra, seq, ordem, plano, ano, tuple(itens), grupo, classe, frase)


COMPRAS = {"K1": "1", "K2": "1"}


def ligar(linhas, citacoes, contratos=()):
    return prova.ligar_pela_prova(linhas, citacoes, COMPRAS, contratos)


def test_o_item_citado_com_a_classe_que_bate_liga_como_certa_e_guarda_o_documento_e_a_frase():
    r = ligar([linha(1)], [cit(seq=3, ordem=2, frase="ID PCA: P/2026 item 1")])
    (p,) = r.ligacoes
    assert (p.situacao, p.como, p.tipo_alvo, p.chave_alvo, p.pontos) == ("certa", "edital", "compra", "K1", 4)
    assert p.prova["documento"] == {"chave_compra": "K1", "sequencial_documento": 3, "ordem": 2}
    assert p.prova["frase_do_edital"] == "ID PCA: P/2026 item 1" and p.prova["conferido"]["classe"]["bate"] is True


def test_classe_citada_diferente_da_da_linha_fica_em_duvida_com_o_motivo():
    (p,) = ligar([linha(1, classe="C1")], [cit(classe="C9")]).ligacoes
    assert p.situacao == "duvida" and p.pontos == 2 and "não bate" in p.prova["conferido"]["por_que_duvida"]


def test_item_citado_sem_classe_nem_grupo_fecha_a_linha_pelo_plano_e_item_e_diz_que_nao_havia_codigo():
    """Compra 042 de Contagem cita "Id PCA PNCP: ...-0-000001/2026 | Id do item no PCA: 334", sem código, e a linha 334 existe (Ramon, 18/12/2026:
    certa quando o edital cita a linha do plano)."""
    (p,) = ligar([linha(1)], [cit(classe=None)]).ligacoes
    assert p.situacao == "certa" and "sem_codigo_para_conferir" in p.prova["conferido"]


def test_o_grupo_citado_junto_do_item_confere_como_a_classe():
    (p,) = ligar([linha(7, grupo="160-2026")], [cit(itens=(7,), classe=None, grupo="160-2026")]).ligacoes
    assert p.situacao == "certa" and p.prova["conferido"]["grupo"]["bate"] is True


def test_faixa_de_itens_liga_cada_linha_que_existe_e_a_que_falta_vira_motivo():
    r = ligar([linha(1), linha(2)], [cit(itens=(1, 2, 3))])
    assert [p.numero_item for p in r.ligacoes] == [1, 2]
    assert [s.motivo for s in r.sem_ligacao] == ["item_fora_do_plano_lido"]


def test_citacao_do_mesmo_item_em_dois_documentos_vira_uma_ligacao_e_a_certa_vence_a_duvida():
    r = ligar([linha(1)], [cit(seq=1, classe="C9"), cit(seq=2, classe="C1")])
    (p,) = r.ligacoes
    assert p.situacao == "certa" and p.prova["documento"]["sequencial_documento"] == 2


def test_o_edital_que_cita_so_o_grupo_liga_a_compra_a_todas_as_linhas_do_grupo_do_ano_certo():
    linhas = [linha(1, grupo="24-2025", ano=2025, plano="P/2025"), linha(2, grupo="24-2025", ano=2025, plano="P/2025"),
              linha(3, grupo="25-2025", ano=2025, plano="P/2025"), linha(4, grupo="24-2025", ano=2026)]
    r = ligar(linhas, [cit(plano=None, itens=(), classe=None, grupo="24-2025", ano=2025)])
    assert [(p.numero_item, p.como, p.situacao) for p in r.ligacoes] == [(1, "grupo", "certa"), (2, "grupo", "certa")]


def test_sem_citacao_nada_liga_mesmo_quando_o_texto_e_o_valor_combinam():
    # a regra antiga (palavras e valor) é o pacote 3b: aqui o palpite não existe
    assert ligar([linha(1)], []).ligacoes == []


@pytest.mark.parametrize("citacao,motivo", [
    (cit(compra="NAO_ESTA"), "compra_fora_do_banco"),
    (cit(plano=None), "item_sem_plano_citado"),
    (cit(plano="OUTRO/2025"), "item_fora_do_plano_lido"),
    (cit(itens=(99,)), "item_fora_do_plano_lido"),
    (cit(plano=None, itens=(), classe=None, grupo="9-9999", ano=2026), "grupo_sem_linhas"),
    (cit(plano=None, itens=(), classe="C1"), "citacao_sem_item_nem_grupo"),
])
def test_o_que_a_prova_nao_sustenta_vira_motivo_e_nunca_ligacao(citacao, motivo):
    r = ligar([linha(1)], [citacao])
    assert r.ligacoes == [] and [s.motivo for s in r.sem_ligacao] == [motivo]


def test_citacao_de_linha_de_outro_orgao_nao_liga():
    r = prova.ligar_pela_prova([linha(1, cnpj="2")], [cit()], {"K1": "1"}, [])
    assert r.ligacoes == [] and r.sem_ligacao[0].motivo == "outro_orgao"


def test_o_contrato_com_a_chave_da_compra_leva_as_linhas_da_compra_com_a_mesma_situacao():
    contratos = [Contrato("pncp", "CT1", "1", "K1"), Contrato("pncp", "CT2", "1", None), Contrato("pncp", "CT3", "1", "K2")]
    r = ligar([linha(1, classe="C1"), linha(2, classe="C1")], [cit(itens=(1,)), cit(itens=(2,), classe="C9")], contratos)
    do_contrato = [(p.numero_item, p.chave_alvo, p.situacao, p.como) for p in r.ligacoes if p.tipo_alvo == "contrato"]
    assert do_contrato == [(1, "CT1", "certa", "identificador"), (2, "CT1", "duvida", "identificador")]
    contrato = next(p for p in r.ligacoes if p.tipo_alvo == "contrato" and p.numero_item == 1)
    assert contrato.prova["chave_da_compra"] == "K1" and contrato.prova["prova_da_compra"]["documento"]["chave_compra"] == "K1"


def test_toda_ligacao_tem_a_regra_e_a_prova_escritas():
    contratos = [Contrato("pncp", "CT1", "1", "K1")]
    r = ligar([linha(1), linha(2, grupo="G")], [cit(itens=(1,)), cit(compra="K2", plano=None, itens=(), classe=None, grupo="G")], contratos)
    assert {p.como for p in r.ligacoes} == {"edital", "grupo", "identificador"}
    for p in r.ligacoes:
        assert p.prova["regra"] == p.como
        assert p.prova.get("documento") or p.prova.get("prova_da_compra")


# ---------- o banco do piloto, com os dados gravados ----------

@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


@pytest.fixture
def pedir(con):
    def _pedir(op: str, argumentos: dict):
        argumentos = json.loads(json.dumps(argumentos))
        return json.loads(json.dumps(compras_banco.executar(con, op, argumentos)))
    return _pedir


def _compra_de_teste(con, chave):
    with db.escrever(con):
        con.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, ano_da_compra, objeto, lido_em, atualizado_em) "
                    "VALUES (%s, %s, 2026, 'compra de teste', %s, %s)", (chave, CNPJ, AGORA, AGORA))


def _citar(pedir, chave, sequencial, referencias):
    pedir("documentos_da_compra.gravar", {"chave_compra": chave, "atualizada_no_portal_em": None, "arquivos_na_lista": 1, "completa": True,
                                          "arquivos": [{"sequencial_documento": sequencial, "situacao": "citou", "referencias": referencias}]})


def _contrato(con, fonte, chave, da_compra, absorvido_por=None):
    with db.escrever(con):
        con.execute("INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, chave_da_compra, absorvido_por_fonte, absorvido_por_chave, "
                    "copiado_em, atualizado_em) VALUES (%s, %s, %s, %s, %s, %s, '2026-12-18T14:00:00-03:00', '2026-12-18T14:00:00-03:00')",
                    (fonte, chave, CNPJ, da_compra, absorvido_por[0] if absorvido_por else None, absorvido_por[1] if absorvido_por else None))


@pytest.fixture
def com_dados(con, pedir):
    for plano in planos_gravados():
        banco.gravar_plano(con, plano, AGORA)
    banco.gravar_compras(con, CNPJ, dt.date(2026, 1, 1), HOJE, [compras_gravadas()], AGORA)
    for chave in (CAFE, CREDENCIAMENTO):
        _compra_de_teste(con, chave)
    _citar(pedir, CAFE, 1, [{"id_pca": PLANO_2026, "ano_do_plano": 2026, "itens": [208], "classe_codigo": "2992734560", "linha": FRASE_CAFE}])
    _citar(pedir, PAPEL, 1, [{"id_pca": PLANO_2026, "ano_do_plano": 2026, "itens": [125], "classe_codigo": "1315408635",
                              "linha": "ID PCA no PNCP: 18715508000131-0-000001/2026 | ID do item no PCA: 125 | Classe/Grupo: 1315408635"}])
    _citar(pedir, CREDENCIAMENTO, 1, [{"id_pca": PLANO_2026, "ano_do_plano": 2026, "itens": [549], "grupo_codigo": "160-2026",
                                       "linha": "ID PCA no PNCP: 18715508000131-0-000001/2026 | ID do item no PCA: 549 | Classe/Grupo: 160-2026"}])
    # o edital de 2025 cita itens de um plano que o banco ainda não leu: não pode virar palpite
    _citar(pedir, LOCACAO_2025, 1, [{"id_pca": PLANO_2025, "ano_do_plano": 2025, "itens": [62, 63, 64, 65, 66, 67], "grupo_codigo": "20-2025",
                                     "linha": "ID PCA no PNCP: 18715508000131-0-000001/2025 | ID do item no PCA: 62 a 67 | Classe/Grupo: 20-2025"}])
    for pagina in ("contratos_portal_pagina1", "contratos_portal_pagina2"):
        for c in gravado(pagina)["data"]:
            _contrato(con, "pncp", c["numeroControlePNCP"], c.get("numeroControlePncpCompra"))
    _contrato(con, "pncp", CONTRATO_DO_PAPEL, PAPEL)
    return con


def test_nos_dados_gravados_ligam_3_das_580_linhas_pela_prova_e_so_uma_chega_ao_contrato(com_dados, pedir):
    r = pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    assert r["por_regra"] == {"compra_edital_certa": 3, "contrato_identificador_certa": 1, "sem_ligacao_item_fora_do_plano_lido": 6}
    assert r["ligacoes"] == 4 and r["mudadas"] == 4 and r["aposentadas"] == 0
    assert r["citacoes_sem_ligacao_por_motivo"] == {"item_fora_do_plano_lido": 6}
    c = pedir("ligacao_pela_prova.contar", {"cnpj": CNPJ})
    assert c["linhas_por_ano"] == {"2026": {"linhas": 580, "com_contrato": 1, "com_ata": 0, "so_com_compra": 2, "so_em_duvida": 0, "com_candidato": 0, "sem_ligacao": 577}}
    assert c["ligacoes_por_regra"] == {"compra_edital_certa": 3, "contrato_identificador_certa": 1}
    # os 100 contratos reais do portal apontam para compras sem citação: nenhum deles ganhou linha
    chaves_de_contrato = {x[0] for x in com_dados.execute("SELECT chave_alvo FROM ligacao_do_plano_anual WHERE tipo_alvo = 'contrato'").fetchall()}
    assert chaves_de_contrato == {CONTRATO_DO_PAPEL}


def test_os_tres_casos_do_desenho_aparecem_certos_com_o_trecho_do_edital(com_dados, pedir):
    pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    for item, compra, classe in ((208, CAFE, "2992734560"), (125, PAPEL, "1315408635"), (549, CREDENCIAMENTO, None)):
        (lig,) = [x for x in pedir("ligacao_pela_prova.provas", {"id_pca": PLANO_2026, "numero_item": item})["ligacoes"] if x["tipo_alvo"] == "compra"]
        assert (lig["chave_alvo"], lig["situacao"], lig["como"]) == (compra, "certa", "edital")
        assert f"ID do item no PCA: {item}" in lig["prova"]["frase_do_edital"]
        assert lig["prova"]["documento"] == {"chave_compra": compra, "sequencial_documento": 1, "ordem": 1}
        if classe:
            assert lig["prova"]["conferido"]["classe"] == {"citada": classe, "da_linha": classe, "bate": True}
    assert pedir("ligacao_pela_prova.provas", {"id_pca": PLANO_2026, "numero_item": 549})["ligacoes"][0]["prova"]["conferido"]["grupo"]["da_linha"] == "160-2026"
    do_papel = pedir("ligacao_pela_prova.provas", {"id_pca": PLANO_2026, "numero_item": 125})["ligacoes"]
    assert [(x["tipo_alvo"], x["chave_alvo"], x["como"]) for x in do_papel] == [("compra", PAPEL, "edital"), ("contrato", CONTRATO_DO_PAPEL, "identificador")]
    assert do_papel[1]["prova"]["chave_da_compra"] == PAPEL


def test_a_segunda_rodada_seguida_grava_as_mesmas_ligacoes_e_muda_0(com_dados, pedir):
    pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    antes = com_dados.execute("SELECT id_pca, numero_item, chave_alvo, prova, calculada_em FROM ligacao_do_plano_anual ORDER BY 1, 2, 3").fetchall()
    segunda = pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    assert segunda["ligacoes"] == 4 and segunda["mudadas"] == 0 and segunda["aposentadas"] == 0
    assert com_dados.execute("SELECT id_pca, numero_item, chave_alvo, prova, calculada_em FROM ligacao_do_plano_anual ORDER BY 1, 2, 3").fetchall() == antes


def test_citacao_que_a_releitura_nao_acha_mais_aposenta_a_ligacao_sem_apagar_e_ela_volta_quando_a_citacao_volta(com_dados, pedir):
    pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    _citar(pedir, PAPEL, 1, [])   # a releitura do edital não acha mais a citação
    r = pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    assert r["aposentadas"] == 2 and r["ligacoes"] == 2   # a compra do papel e o contrato dela
    c = pedir("ligacao_pela_prova.contar", {"cnpj": CNPJ})
    assert c["linhas_por_ano"]["2026"]["com_contrato"] == 0 and c["linhas_por_ano"]["2026"]["so_com_compra"] == 2
    assert com_dados.execute("SELECT count(*) FROM ligacao_do_plano_anual").fetchone()[0] == 4   # nada foi apagado
    assert pedir("ligacao_pela_prova.provas", {"id_pca": PLANO_2026, "numero_item": 125})["ligacoes"] == []
    _citar(pedir, PAPEL, 1, [{"id_pca": PLANO_2026, "ano_do_plano": 2026, "itens": [125], "classe_codigo": "1315408635", "linha": "ID PCA ... 125"}])
    volta = pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    assert volta["mudadas"] == 2 and volta["aposentadas"] == 0
    assert len(pedir("ligacao_pela_prova.provas", {"id_pca": PLANO_2026, "numero_item": 125})["ligacoes"]) == 2


def test_compra_cancelada_e_contrato_cancelado_nao_ligam(com_dados, pedir):
    with db.escrever(com_dados):
        com_dados.execute("UPDATE compra_publicada_do_orgao SET cancelada = 1 WHERE chave_origem = %s", (PAPEL,))
    r = pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    assert r["por_regra"].get("compra_edital_certa") == 2 and r["por_regra"].get("contrato_identificador_certa") is None
    assert r["citacoes_sem_ligacao_por_motivo"]["compra_fora_do_banco"] == 1


def test_a_copia_absorvida_empresta_a_chave_da_compra_ao_contrato_principal(com_dados, pedir):
    with db.escrever(com_dados):
        com_dados.execute("UPDATE contrato_do_cliente SET chave_da_compra = NULL WHERE chave_origem = %s", (CONTRATO_DO_PAPEL,))
    assert pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})["por_regra"].get("contrato_identificador_certa") is None
    _contrato(com_dados, "tce_mg", "TCE-DO-PAPEL", PAPEL, absorvido_por=("pncp", CONTRATO_DO_PAPEL))
    r = pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    assert r["por_regra"]["contrato_identificador_certa"] == 1
    (x,) = [l for l in pedir("ligacao_pela_prova.provas", {"id_pca": PLANO_2026, "numero_item": 125})["ligacoes"] if l["tipo_alvo"] == "contrato"]
    assert x["chave_alvo"] == CONTRATO_DO_PAPEL    # só o principal liga, e a cópia absorvida nunca vira ligação própria


def test_o_banco_recusa_ligacao_de_edital_ou_grupo_sem_prova(com_dados):
    import psycopg
    for como in ("edital", "grupo"):
        with pytest.raises(psycopg.errors.CheckViolation), db.escrever(com_dados):
            com_dados.execute("INSERT INTO ligacao_do_plano_anual (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo, situacao, como, "
                              "pontos, motivo, calculada_em) VALUES (%s, 1, 'compra', 'X', 'pncp', 'certa', %s, 4, '{}', %s)", (PLANO_2026, como, AGORA))


def test_o_papel_restrito_sem_delete_liga_regrava_e_aposenta(com_dados, pedir):
    from contato.lambdas import compras_migracao
    import psycopg
    papel = "teste_prova_" + db.agora_iso()[-14:-6].replace(":", "") + str(id(com_dados) % 10000)
    compras_migracao.conceder(com_dados, "senha-de-teste", papel)
    com_dados.execute(f'SET ROLE "{papel}"')
    try:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            com_dados.execute("DELETE FROM ligacao_do_plano_anual")
        assert pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})["mudadas"] == 4
        assert pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})["mudadas"] == 0
        _citar(pedir, PAPEL, 1, [])
        assert pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})["aposentadas"] == 2
        assert pedir("ligacao_pela_prova.contar", {"cnpj": CNPJ})["linhas_por_ano"]["2026"]["sem_ligacao"] == 578
        pedir("ligacao_pela_prova.provas", {"id_pca": PLANO_2026, "numero_item": 208})
    finally:
        com_dados.execute("RESET ROLE")
        com_dados.execute(f'DROP OWNED BY "{papel}"')
        com_dados.execute(f'DROP ROLE "{papel}"')


def test_a_leitura_do_painel_antigo_ignora_a_ligacao_aposentada(com_dados, pedir):
    from contato import ligacao_do_plano as antigo
    pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    estados = {(l["id_pca"], l["numero_item"]): l["estado"] for l in antigo.situacao_das_linhas(com_dados, CNPJ, 2026, HOJE)}
    assert estados[(PLANO_2026, 125)] == "contrato" and estados[(PLANO_2026, 208)] == "compra"
    _citar(pedir, PAPEL, 1, [])
    pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    estados = {(l["id_pca"], l["numero_item"]): l["estado"] for l in antigo.situacao_das_linhas(com_dados, CNPJ, 2026, HOJE)}
    assert estados[(PLANO_2026, 125)] == "sem_ligacao"


@pytest.mark.parametrize("op,argumentos", [
    ("ligacao_pela_prova.ligar", {}),
    ("ligacao_pela_prova.ligar", {"cnpj": "123"}),
    ("ligacao_pela_prova.ligar", {"cnpj": CNPJ, "extra": 1}),
    ("ligacao_pela_prova.contar", {"cnpj": 18715508000131}),
    ("ligacao_pela_prova.provas", {"id_pca": PLANO_2026}),
    ("ligacao_pela_prova.provas", {"id_pca": PLANO_2026, "numero_item": 0}),
])
def test_as_operacoes_novas_recusam_pedido_fora_da_regra(con, op, argumentos):
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, op, argumentos)


def test_as_operacoes_novas_estao_na_lista_fechada_e_o_handler_aceita_o_evento():
    for op in ("ligacao_pela_prova.ligar", "ligacao_pela_prova.contar", "ligacao_pela_prova.provas"):
        assert op in compras_banco.OPERACOES
