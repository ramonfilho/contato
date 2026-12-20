"""As partes do documento da compra guardadas no banco do piloto (contato/partes_no_banco.py, migração 0022), num esquema vazio
do Postgres de teste: gravar em lote, rodar de novo sem duplicar, regra nova substituindo a antiga, a parte duvidosa com a situação
escrita e a recusa do usuário fora do cadastro."""
from __future__ import annotations

import pytest

from contato import acesso_do_piloto as acesso
from contato import db, documentos_da_compra, partes_no_banco
from contato import partes_do_documento_da_compra as regra
from contato.lambdas import EventoInvalido, compras_banco

AGORA = "2026-12-19T10:00:00-03:00"
CHAVE = "00000000000191-1-000010/2026"
TEXTO = "EDITAL N 1\fpagina dois do edital\fANEXO I TERMO DE REFERENCIA\fpagina do termo"


def _parte(tipo="edital", ini=1, fim=2, separacao="segura", motivo=None, texto="texto da parte", titulo="EDITAL N 1"):
    return {"tipo": tipo, "pagina_inicial": ini, "pagina_final": fim, "titulo": titulo, "separacao": separacao, "motivo": motivo, "texto": texto}


def _doc(sequencial=1, versao="1", partes=None):
    return {"sequencial_documento": sequencial, "versao_da_regra": versao,
            "partes": [_parte(), _parte("termo_de_referencia", 3, 4, titulo="ANEXO I TERMO DE REFERENCIA")] if partes is None else partes}


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    conexao.execute(
        "INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, unidade, ano_da_compra, numero_da_compra, objeto, situacao, "
        "publicada_em, link_do_portal, lido_em, atualizado_em) VALUES (%s, '00000000000191', 'Unidade', 2026, '10', 'Objeto', "
        "'Divulgada', '2026-12-01', 'https://portal.invalid/x', %s, %s)", (CHAVE, AGORA, AGORA))
    documentos_da_compra.gravar(conexao, chave_compra=CHAVE, atualizada_no_portal_em=None, arquivos_na_lista=2, completa=True, arquivos=[
        {"sequencial_documento": n, "tipo_id": 2, "tipo_nome": "Edital", "titulo": f"doc {n}", "situacao": "nao_citou"} for n in (1, 2)])
    yield conexao
    conexao.close()


@pytest.fixture
def usuario(con):
    return acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central", senha_clara="c" * 20)


def _vigentes(con):
    return con.execute("SELECT sequencial_documento, ordem, tipo FROM parte_do_documento_da_compra WHERE vigente "
                       "ORDER BY 1, 2").fetchall()


def test_grava_em_lote_e_a_busca_devolve_em_ordem(con, usuario):
    r = partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1), _doc(2, partes=[_parte("estudo_tecnico", 1, 3)])])
    assert r == {"chave_compra": CHAVE, "documentos": 2, "partes": 3, "intactos": []}
    achadas = partes_no_banco.buscar(con, usuario, chave_compra=CHAVE)["partes"]
    assert [(p["sequencial_documento"], p["tipo"], p["pagina_inicial"], p["pagina_final"]) for p in achadas] == [
        (1, "edital", 1, 2), (1, "termo_de_referencia", 3, 4), (2, "estudo_tecnico", 1, 3)]
    assert achadas[0]["texto"] == "texto da parte" and achadas[0]["versao_da_regra"] == "1"


def test_rodar_de_novo_nao_duplica(con):
    for _ in range(3):
        partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1)])
    assert len(_vigentes(con)) == 2
    assert con.execute("SELECT count(*) AS n FROM parte_do_documento_da_compra").fetchone()["n"] == 2


def test_regra_nova_substitui_a_separacao_antiga(con, usuario):
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1, "1"), _doc(2, "1")])
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1, "2", [_parte("anexo", 1, 4, titulo="ANEXO I")])])
    vistas = partes_no_banco.buscar(con, usuario, chave_compra=CHAVE, sequencial_documento=1)["partes"]
    assert [(p["tipo"], p["versao_da_regra"]) for p in vistas] == [("anexo", "2")]
    assert len(partes_no_banco.buscar(con, usuario, chave_compra=CHAVE, sequencial_documento=2)["partes"]) == 2   # o outro documento não mudou
    assert con.execute("SELECT count(*) AS n FROM parte_do_documento_da_compra WHERE NOT vigente").fetchone()["n"] == 1


def test_documento_sem_parte_na_regra_nova_some_da_busca(con, usuario):
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1)])
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1, "2", [])])
    assert partes_no_banco.buscar(con, usuario, chave_compra=CHAVE)["partes"] == []


def test_a_parte_duvidosa_vem_com_a_situacao_escrita(con, usuario):
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1, partes=[
        _parte(), _parte("anexo", 3, 4, "duvidosa", "titulo abaixo da linha 3")])])
    segura, duvidosa = partes_no_banco.buscar(con, usuario, chave_compra=CHAVE, com_texto=False)["partes"]
    assert segura["situacao"] == "separacao segura"
    assert duvidosa["situacao"] == "separacao duvidosa: titulo abaixo da linha 3"
    assert "texto" in duvidosa and duvidosa["texto"] is None


def test_a_ata_de_registro_de_precos_e_um_tipo_da_tabela(con, usuario):
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1, partes=[_parte("ata_de_registro_de_precos", 1, 3)])])
    assert [p["tipo"] for p in partes_no_banco.buscar(con, usuario, chave_compra=CHAVE, tipo="ata_de_registro_de_precos")["partes"]] == ["ata_de_registro_de_precos"]


def test_filtro_por_tipo(con, usuario):
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1)])
    assert [p["tipo"] for p in partes_no_banco.buscar(con, usuario, chave_compra=CHAVE, tipo="termo_de_referencia")["partes"]] == ["termo_de_referencia"]


def test_usuario_fora_do_cadastro_e_recusado(con):
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1)])
    with pytest.raises(partes_no_banco.EntradaInvalida, match="fora do cadastro"):
        partes_no_banco.buscar(con, 999999, chave_compra=CHAVE)
    resposta = compras_banco.executar(con, "partes_do_documento_da_compra.gravar", {"chave_compra": CHAVE, "documentos": [_doc(1)]})
    assert resposta["partes"] == 2
    with pytest.raises(EventoInvalido, match="fora do cadastro"):
        compras_banco.executar(con, "partes_do_documento_da_compra.buscar", {"usuario_id": 999999, "chave_compra": CHAVE})


@pytest.mark.parametrize("documentos", [
    [_doc(9)],                                                                                  # documento que não está no banco
    [_doc(1, partes=[_parte(tipo="banana")])],                                                  # tipo fora da lista
    [_doc(1, partes=[_parte(ini=5, fim=2)])],                                                   # página final antes da inicial
    [_doc(1, partes=[_parte(separacao="duvidosa")])],                                           # duvidosa sem motivo
    [_doc(1, partes=[_parte(separacao="talvez")])],
    [_doc(1), _doc(1)],                                                                         # o mesmo documento duas vezes
    [],
])
def test_lote_fora_da_regra_e_recusado_inteiro_sem_rastro(con, documentos):
    with pytest.raises(partes_no_banco.EntradaInvalida):
        partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=documentos)
    assert con.execute("SELECT count(*) AS n FROM parte_do_documento_da_compra").fetchone()["n"] == 0


def test_documento_inexistente_no_meio_do_lote_nao_grava_os_outros(con):
    with pytest.raises(partes_no_banco.EntradaInvalida):
        partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1), _doc(9)])
    assert con.execute("SELECT count(*) AS n FROM parte_do_documento_da_compra").fetchone()["n"] == 0


def test_o_banco_recusa_duvidosa_sem_motivo_mesmo_fora_do_programa(con):
    import psycopg
    with pytest.raises(psycopg.errors.CheckViolation):
        con.execute("INSERT INTO parte_do_documento_da_compra (chave_compra, sequencial_documento, ordem, tipo, pagina_inicial, "
                    "pagina_final, separacao, texto, versao_da_regra, gravado_em) VALUES (%s, 1, 1, 'anexo', 1, 1, 'duvidosa', 'x', '1', %s)",
                    (CHAVE, AGORA))


def test_da_separacao_do_modulo_ao_banco_e_de_volta(con, usuario):
    partes = regra.separar_em_partes(TEXTO)
    corpo = [{**{k: v for k, v in p.como_dicionario().items() if k in {"tipo", "pagina_inicial", "pagina_final", "titulo", "separacao", "motivo"}},
              "texto": regra.texto_da_parte(TEXTO, p)} for p in partes]
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[{"sequencial_documento": 1, "versao_da_regra": regra.VERSAO_DA_REGRA, "partes": corpo}])
    volta = partes_no_banco.buscar(con, usuario, chave_compra=CHAVE)["partes"]
    assert [p["tipo"] for p in volta] == [p.tipo for p in partes]
    assert volta[0]["texto"] == regra.texto_da_parte(TEXTO, partes[0])


@pytest.mark.parametrize("op, argumentos", [
    ("partes_do_documento_da_compra.gravar", {"chave_compra": CHAVE}),
    ("partes_do_documento_da_compra.gravar", {"chave_compra": CHAVE, "documentos": [], "extra": 1}),
    ("partes_do_documento_da_compra.buscar", {"chave_compra": CHAVE}),
    ("partes_do_documento_da_compra.buscar", {"usuario_id": 1, "chave_compra": CHAVE, "com_texto": "sim"}),
])
def test_campo_errado_e_recusado(con, op, argumentos):
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, op, argumentos)


def test_so_sem_partes_deixa_intacto_o_documento_que_ja_tem_partes_e_grava_o_novo(con):
    # 19/12/2026: a leitura diária separa o texto novo e nunca refaz a separação que a carga do PR 190 já deixou no banco
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1)])
    def linhas(seq):
        return [dict(l) for l in con.execute("SELECT * FROM parte_do_documento_da_compra WHERE sequencial_documento = %s ORDER BY ordem",
                                             (seq,)).fetchall()]
    antes = linhas(1)
    r = partes_no_banco.gravar(con, chave_compra=CHAVE, so_sem_partes=True, documentos=[
        _doc(1, versao="3", partes=[_parte("anexo", 1, 4)]), _doc(2, versao="3", partes=[_parte("estudo_tecnico", 1, 3)])])
    assert r == {"chave_compra": CHAVE, "documentos": 1, "partes": 1, "intactos": [1]}
    assert linhas(1) == antes
    assert [(l["sequencial_documento"], l["tipo"], l["versao_da_regra"]) for l in linhas(1) + linhas(2)] == [
        (1, "edital", "1"), (1, "termo_de_referencia", "1"), (2, "estudo_tecnico", "3")]
    # sem a chave, a regra nova continua substituindo a separação antiga, como antes
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1, versao="3", partes=[_parte("anexo", 1, 4)])])
    assert [(l["sequencial_documento"], l["tipo"]) for l in _vigentes(con)] == [(1, "anexo"), (2, "estudo_tecnico")]


@pytest.mark.parametrize("extra", [{"so_sem_partes": "sim"}, {"so_sem_partes": 1}, {"outro": True}])
def test_a_operacao_de_gravar_recusa_so_sem_partes_fora_do_formato(con, extra):
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "partes_do_documento_da_compra.gravar", {"chave_compra": CHAVE, "documentos": [_doc(1)], **extra})
    assert _vigentes(con) == []
