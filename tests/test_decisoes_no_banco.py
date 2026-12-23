"""As decisões dos tribunais de contas no banco do piloto (item 0.1.8, 19/12/2026). Banco: o Postgres de teste."""
from __future__ import annotations

import json

import pytest

from contato import acesso_do_piloto as acesso
from contato import db
from contato import decisoes_no_banco as dnb
from contato.lambdas import compras_banco


def linha(**mudar) -> dict:
    base = {"tribunal": "TCE-MG", "numero": "Denúncia 1156932", "chave": "28483", "data": "2026-03-10",
            "link": "https://doc.tce.mg.gov.br/Busca/ViewDiario/28483", "orgao": "Prefeitura Municipal de Contagem", "municipio": "Contagem",
            "de_contagem": True, "natureza": "Denúncia", "grupo": "com_causa", "resultado": "procedente",
            "decisao": "Denúncia procedente, com multa ao pregoeiro.", "causa": "O edital exigiu qualificação técnica sem pertinência com o objeto.",
            "causa_id": "qualificacao_tecnica", "causas": ["qualificacao_tecnica"], "documento": "edital", "artigo": "art. 67 da Lei 14.133/2021",
            "trecho": "EXIGÊNCIA DE QUALIFICAÇÃO TÉCNICA SEM PERTINÊNCIA", "como_causa": "regra"}
    base.update(mudar)
    return base


def varias() -> list[dict]:
    return [
        linha(),
        linha(numero="Representação 1200001", chave="28600", tribunal="TCE-MG", orgao="Prefeitura de Uberaba", municipio="Uberaba",
              de_contagem=False, causa="Exigiu usina de asfalto a até 50 km da sede.", causa_id="restricao_geografica",
              causas=["restricao_geografica", "restricao_de_competitividade_generica"], documento="edital", artigo="art. 9º da Lei 14.133/2021",
              trecho="EXIGÊNCIA DE USINA DE ASFALTO A DISTÂNCIA MÁXIMA"),
        linha(numero="Denúncia 1196067", chave="28555", grupo="sem_causa_escrita", resultado="extinto sem mérito", causa="", causa_id="",
              causas=[], documento="", artigo="", trecho="", como_causa="", decisao="Processo extinto por perda de objeto."),
        linha(tribunal="TCU", numero="Acórdão 100/2025-Plenário", chave="info-123-2", data="2025-02-05", link="https://pesquisa.apps.tcu.gov.br/x",
              orgao="Ministério X", municipio="", de_contagem=False, causa="Pesquisa de preços com um só fornecedor.",
              causa_id="pesquisa_de_precos_e_orcamento", causas=["pesquisa_de_precos_e_orcamento"], documento="orçamento estimativo",
              artigo="art. 23 da Lei 14.133/2021", trecho="pesquisa de preços restrita a uma cotação", como_causa="leitura"),
    ]


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


def _contar(con) -> int:
    return con.execute("SELECT count(*) AS n FROM decisao_do_tribunal").fetchone()["n"]


def _arquivo(tmp_path, linhas) -> str:
    caminho = tmp_path / "decisoes.jsonl"
    caminho.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in linhas), encoding="utf-8")
    return str(caminho)


def _usuario(con) -> int:
    acesso.semear_cadastro(con, acesso.carregar_cadastro())
    acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="Central de teste", papel="central",
                         senha_clara="chave-de-teste-12345")
    return con.execute("SELECT id FROM usuario WHERE email = 'central@teste.invalid'").fetchone()["id"]


def test_a_carga_grava_uma_linha_por_decisao_e_a_segunda_nao_duplica(con, tmp_path):
    arq = _arquivo(tmp_path, varias())
    primeira = dnb.carregar(con, arq)
    assert (primeira.lidas, primeira.novas, primeira.mudadas, primeira.iguais) == (4, 4, 0, 0)
    assert primeira.por_grupo == {"com_causa": 3, "sem_causa_escrita": 1}
    segunda = dnb.carregar(con, arq)
    assert (segunda.novas, segunda.mudadas, segunda.iguais) == (0, 0, 4)
    assert _contar(con) == 4


def test_decisao_que_mudou_e_atualizada_sem_criar_linha_nova(con, tmp_path):
    dnb.carregar(con, _arquivo(tmp_path, varias()))
    lote = varias()
    lote[2] = {**lote[2], "grupo": "com_causa", "causa": "Licitação sem publicação do edital.", "causa_id": "publicidade_e_prazos",
               "causas": ["publicidade_e_prazos"], "trecho": "AUSÊNCIA DE PUBLICAÇÃO DO EDITAL", "como_causa": "leitura"}
    r = dnb.carregar(con, _arquivo(tmp_path, lote))
    assert (r.novas, r.mudadas, r.iguais) == (0, 1, 3)
    assert _contar(con) == 4


def test_o_arquivo_fora_do_formato_recusa_a_carga_inteira(con, tmp_path):
    for ruim in (linha(tribunal="TCM"), linha(grupo="outro"), linha(como_causa="chute"), linha(data="10/03/2026"), linha(de_contagem="sim"),
                 linha(trecho=""), linha(link=""), linha(causas="x"), {"numero": "x"}):
        with pytest.raises(dnb.ArquivoInvalido):
            dnb.carregar(con, _arquivo(tmp_path, [linha(), ruim]))
    (tmp_path / "vazio.jsonl").write_text("\n", encoding="utf-8")
    with pytest.raises(dnb.ArquivoInvalido):
        dnb.carregar(con, tmp_path / "vazio.jsonl")
    assert _contar(con) == 0


def test_buscar_por_causa_municipio_documento_artigo_e_palavras(con, tmp_path):
    dnb.carregar(con, _arquivo(tmp_path, varias()))
    assert [d["numero"] for d in dnb.buscar(con, causa="restricao_geografica")] == ["Representação 1200001"]
    assert [d["numero"] for d in dnb.buscar(con, causa="restricao_de_competitividade_generica")] == ["Representação 1200001"]
    assert [d["numero"] for d in dnb.buscar(con, so_contagem=True)] == ["Denúncia 1156932", "Denúncia 1196067"]
    assert [d["numero"] for d in dnb.buscar(con, tribunal="TCU")] == ["Acórdão 100/2025-Plenário"]
    assert len(dnb.buscar(con, municipio="uberaba")) == 1
    assert len(dnb.buscar(con, documento="ORÇAMENTO")) == 1
    assert len(dnb.buscar(con, artigo="art. 9º")) == 1
    achadas = dnb.buscar(con, palavras="usina de asfalto")
    assert [d["numero"] for d in achadas] == ["Representação 1200001"]
    assert achadas[0]["trecho"] == "EXIGÊNCIA DE USINA DE ASFALTO A DISTÂNCIA MÁXIMA" and achadas[0]["link"].startswith("https://")
    assert len(dnb.buscar(con, palavras="qualificacao tecnica pertinencia")) == 1


def test_buscar_recusa_pedido_sem_filtro_limite_ruim_e_tribunal_desconhecido(con):
    for ruim in ({}, {"palavras": "..."}, {"causa": "x", "limite": 0}, {"causa": "x", "limite": 101}, {"tribunal": "TCM"}):
        with pytest.raises(dnb.BuscaInvalida):
            dnb.buscar(con, **ruim)


def test_a_consulta_com_caractere_de_busca_nao_vira_comando(con, tmp_path):
    dnb.carregar(con, _arquivo(tmp_path, varias()))
    assert dnb.buscar(con, municipio="x'; DROP TABLE decisao_do_tribunal; --") == []
    with pytest.raises(dnb.BuscaInvalida):
        dnb.buscar(con, municipio="%")
    assert _contar(con) == 4


def test_operacoes_da_funcao_do_banco(con):
    assert "decisoes.gravar" in compras_banco.OPERACOES and "decisoes.buscar" in compras_banco.OPERACOES
    uid = _usuario(con)
    lote = varias()
    primeira = compras_banco.executar(con, "decisoes.gravar", {"linhas": lote})
    assert (primeira["linhas"], primeira["novas"]) == (4, 4)
    assert compras_banco.executar(con, "decisoes.gravar", {"linhas": lote})["iguais"] == 4
    achadas = compras_banco.executar(con, "decisoes.buscar", {"usuario_id": uid, "causa": "qualificacao_tecnica", "so_contagem": True})["decisoes"]
    assert [d["numero"] for d in achadas] == ["Denúncia 1156932"]
    assert compras_banco.executar(con, "decisoes.buscar", {"usuario_id": uid, "tribunal": "TCE-MG", "limite": 2})["decisoes"].__len__() == 2


def test_operacoes_recusam_lote_ruim_usuario_desconhecido_e_campo_a_mais(con):
    uid = _usuario(con)
    boa = linha()
    for ruim in ({}, {"linhas": []}, {"linhas": "x"}, {"linhas": [boa], "extra": 1}, {"linhas": [boa, {"tribunal": "TCU"}]},
                 {"linhas": [boa, {**boa, "grupo": "x"}]}, {"linhas": [boa] * 201}):
        with pytest.raises(compras_banco.EventoInvalido):
            compras_banco.executar(con, "decisoes.gravar", ruim)
    assert _contar(con) == 0
    compras_banco.executar(con, "decisoes.gravar", {"linhas": [boa]})
    with pytest.raises(acesso.AcessoNegado):
        compras_banco.executar(con, "decisoes.buscar", {"usuario_id": 99999, "causa": "x"})
    for ruim in ({}, {"causa": "x"}, {"usuario_id": uid}, {"usuario_id": uid, "causa": "x", "sql": "x"}, {"usuario_id": uid, "causa": 3},
                 {"usuario_id": uid, "causa": "x", "so_contagem": "sim"}, {"usuario_id": uid, "causa": "x", "limite": 0},
                 {"usuario_id": uid, "tribunal": "TCM"}):
        with pytest.raises((compras_banco.EventoInvalido, acesso.AcessoNegado)):
            compras_banco.executar(con, "decisoes.buscar", ruim)


def test_buscar_so_as_decisoes_com_a_causa_dada_por_modelo(con, tmp_path):
    dnb.carregar(con, _arquivo(tmp_path, varias()))
    lidas = dnb.buscar(con, tribunal="TCU", so_rotuladas_por_modelo=True)
    assert [d["numero"] for d in lidas] == ["Acórdão 100/2025-Plenário"] and lidas[0]["como_causa"] == "leitura"
    assert dnb.buscar(con, tribunal="TCE-MG", so_rotuladas_por_modelo=True) == []
    assert len(dnb.buscar(con, tribunal="TCE-MG")) == 3
    assert {d["como_causa"] for d in dnb.buscar(con, tribunal="TCE-MG", limite=10)} == {"regra", ""}
    assert len(dnb.buscar(con, so_rotuladas_por_modelo=True)) == 1


def test_operacao_buscar_aceita_so_rotuladas_por_modelo_e_recusa_valor_que_nao_e_booleano(con):
    uid = _usuario(con)
    compras_banco.executar(con, "decisoes.gravar", {"linhas": varias()})
    achadas = compras_banco.executar(con, "decisoes.buscar", {"usuario_id": uid, "so_rotuladas_por_modelo": True})["decisoes"]
    assert [d["tribunal"] for d in achadas] == ["TCU"] and achadas[0]["como_causa"] == "leitura"
    sem = compras_banco.executar(con, "decisoes.buscar", {"usuario_id": uid, "tribunal": "TCE-MG"})["decisoes"]
    assert any(d["como_causa"] == "regra" for d in sem)
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "decisoes.buscar", {"usuario_id": uid, "causa": "x", "so_rotuladas_por_modelo": "sim"})


def test_estado_conta_por_tribunal_grupo_origem_e_contagem(con):
    uid = _usuario(con)
    vazio = compras_banco.executar(con, "decisoes.estado", {"usuario_id": uid})
    assert vazio == {"total": 0, "ultima_gravacao": "", "por_tribunal": {}}
    compras_banco.executar(con, "decisoes.gravar", {"linhas": varias()})
    e = compras_banco.executar(con, "decisoes.estado", {"usuario_id": uid})
    assert e["total"] == 4 and e["ultima_gravacao"] == db.agora_iso()[:10]
    mg, tcu = e["por_tribunal"]["TCE-MG"], e["por_tribunal"]["TCU"]
    assert mg["total"] == 3 and mg["por_grupo"] == {"com_causa": 2, "sem_causa_escrita": 1}
    assert (mg["com_causa_por_modelo"], mg["com_causa_por_regra"]) == (0, 2)
    assert mg["de_contagem"] == {"total": 2, "por_grupo": {"com_causa": 1, "sem_causa_escrita": 1}}
    assert tcu["total"] == 1 and (tcu["com_causa_por_modelo"], tcu["com_causa_por_regra"]) == (1, 0) and tcu["de_contagem"]["total"] == 0
    antes = _contar(con)
    assert compras_banco.executar(con, "decisoes.estado", {"usuario_id": uid}) == e and _contar(con) == antes


def test_estado_recusa_usuario_fora_do_cadastro_e_argumento_a_mais(con):
    uid = _usuario(con)
    assert "decisoes.estado" in compras_banco.OPERACOES
    with pytest.raises(acesso.AcessoNegado):
        compras_banco.executar(con, "decisoes.estado", {"usuario_id": 99999})
    for ruim in ({}, {"usuario_id": uid, "limite": 1}, {"usuario_id": "1"}, {"usuario_id": 0}):
        with pytest.raises((compras_banco.EventoInvalido, acesso.AcessoNegado)):
            compras_banco.executar(con, "decisoes.estado", ruim)


def test_chaves_devolve_so_o_que_a_atualizacao_da_noite_precisa(con):
    """decisoes.chaves (22/12/2026): só leitura, sem argumento, com a chave, a data, a decisão e o resultado de cada linha."""
    assert "decisoes.chaves" in compras_banco.OPERACOES
    assert compras_banco.executar(con, "decisoes.chaves", {}) == {"decisoes": []}
    compras_banco.executar(con, "decisoes.gravar", {"linhas": varias()})
    antes = _contar(con)
    r = compras_banco.executar(con, "decisoes.chaves", {})["decisoes"]
    assert len(r) == 4 and all(set(x) == {"tribunal", "numero", "chave", "data", "decisao", "resultado"} for x in r)
    assert ("TCU", "Acórdão 100/2025-Plenário", "info-123-2") in {(x["tribunal"], x["numero"], x["chave"]) for x in r}
    assert _contar(con) == antes
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "decisoes.chaves", {"limite": 1})


def test_causa_do_modelo_e_linha_aguardando_classificacao_entram(con):
    """A migração 0039 aceita como_causa "modelo", e a linha aguardando classificação entra como a_ler, sem causa."""
    modelo = linha(numero="Denúncia 1300000", chave="29000", como_causa="modelo")
    espera = linha(numero="Denúncia 1300001", chave="29001", grupo="a_ler", resultado="aguardando classificação (procedente)", causa="",
                   causa_id="", causas=[], documento="", artigo="", trecho="", como_causa="")
    r = compras_banco.executar(con, "decisoes.gravar", {"linhas": [modelo, espera]})
    assert r["novas"] == 2 and r["por_grupo"] == {"com_causa": 1, "a_ler": 1}
    achadas = {x["numero"]: x for x in con.execute("SELECT numero, grupo, como_causa, resultado FROM decisao_do_tribunal").fetchall()}
    assert achadas["Denúncia 1300000"]["como_causa"] == "modelo"
    assert achadas["Denúncia 1300001"]["grupo"] == "a_ler" and achadas["Denúncia 1300001"]["resultado"].startswith("aguardando classificação")
    discorda = linha(numero="Denúncia 1300002", chave="29002", grupo="a_ler", resultado="sem classe: os dois modelos discordam (procedente)",
                     causa="", causa_id="", causas=[], documento="", artigo="", trecho="", como_causa="")
    compras_banco.executar(con, "decisoes.gravar", {"linhas": [discorda]})
    mg = dnb.estado(con)["por_tribunal"]["TCE-MG"]
    assert (mg["com_causa_por_modelo"], mg["sem_classe"], mg["aguardando"]) == (1, 1, 1)
    assert [x["numero"] for x in dnb.buscar(con, so_rotuladas_por_modelo=True)] == ["Denúncia 1300000"]
    with pytest.raises(Exception):
        con.execute("UPDATE decisao_do_tribunal SET como_causa = 'chute' WHERE numero = 'Denúncia 1300000'")
