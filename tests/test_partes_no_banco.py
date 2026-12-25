"""As partes do documento da compra guardadas no banco do piloto (contato/partes_no_banco.py, migração 0022), num esquema vazio
do Postgres de teste: gravar em lote, rodar de novo sem duplicar, regra nova substituindo a antiga, a parte duvidosa com a situação
escrita e a recusa do usuário fora do cadastro. Desde a migração 0028, os três casos da leitura diária (documento sem partes,
texto trocado e texto igual) e a separação antiga guardada nas substituídas. Desde 24/12/2026, a operação `refazer`, que leva a regra
nova ao que já estava separado."""
from __future__ import annotations

import hashlib

import pytest

from contato import acesso_do_piloto as acesso
from contato import correcao_das_partes, db, documentos_da_compra, partes_no_banco
from contato import partes_do_documento_da_compra as regra
from contato.lambdas import EventoInvalido, compras_banco
from tests import documentos_de_mentira as d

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
    assert r == {"chave_compra": CHAVE, "documentos": 2, "partes": 3, "intactos": [], "refeitos": []}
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


# ---------------------------------------------------------------------------------------------------------
# A leitura diária (19/12/2026, migração 0028): o pedido traz o md5 do texto gravado de que as partes saíram, e o banco grava,
# refaz ou deixa intacto. A carga do Mac, sem o md5, continua substituindo a separação como antes.

HORA_DA_CARGA = "2026-12-19T10:00:00-03:00"
HORA_DA_LEITURA = "2026-12-20T06:40:00-03:00"


def _com_texto(con, sequencial, texto):
    """Grava (ou troca) o texto do documento e devolve o md5 dele, o mesmo que o Postgres calcula."""
    con.execute("INSERT INTO texto_do_documento_da_compra (chave_compra, sequencial_documento, texto, caracteres, gravado_em) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (chave_compra, sequencial_documento) DO UPDATE SET texto = EXCLUDED.texto, "
                "caracteres = EXCLUDED.caracteres", (CHAVE, sequencial, texto, len(texto), AGORA))
    return hashlib.md5(texto.encode("utf-8")).hexdigest()


def _linhas(con, sequencial):
    return [dict(l) for l in con.execute("SELECT * FROM parte_do_documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s "
                                         "ORDER BY ordem", (CHAVE, sequencial)).fetchall()]


def _substituidas(con):
    return [dict(l) for l in con.execute("SELECT * FROM parte_do_documento_da_compra_substituida ORDER BY id").fetchall()]


def _na_hora(monkeypatch, hora):
    monkeypatch.setattr(db, "agora_iso", lambda: hora)


def test_a_carga_do_mac_guarda_o_md5_do_texto_gravado_e_nulo_sem_texto_e_nao_copia_nada(con):
    md5 = _com_texto(con, 1, "EDITAL N 1\fpagina dois")
    assert con.execute("SELECT md5(texto) AS m FROM texto_do_documento_da_compra").fetchone()["m"] == md5
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1), _doc(2)])
    assert {l["md5_do_texto"] for l in _linhas(con, 1)} == {md5}
    assert {l["md5_do_texto"] for l in _linhas(con, 2)} == {None}
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1, "2", [_parte("anexo", 1, 4)])])
    assert _substituidas(con) == []


def test_caso_1_o_documento_sem_partes_ganha_as_partes_do_texto_novo(con, monkeypatch):
    md5 = _com_texto(con, 1, "texto da pdfminer")
    _na_hora(monkeypatch, HORA_DA_LEITURA)
    r = partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[{**_doc(1, "3"), "md5_do_texto": md5}])
    assert r == {"chave_compra": CHAVE, "documentos": 1, "partes": 2, "intactos": [], "refeitos": []}
    assert [(l["ordem"], l["tipo"], l["versao_da_regra"], l["vigente"], l["gravado_em"], l["md5_do_texto"]) for l in _linhas(con, 1)] == [
        (1, "edital", "3", True, HORA_DA_LEITURA, md5), (2, "termo_de_referencia", "3", True, HORA_DA_LEITURA, md5)]
    assert _substituidas(con) == []


def test_caso_2_o_texto_trocado_refaz_as_partes_e_a_separacao_antiga_fica_inteira_nas_substituidas(con, monkeypatch, usuario):
    md5_velho = _com_texto(con, 1, "texto da pdfminer, de fonte quebrada")
    _na_hora(monkeypatch, HORA_DA_CARGA)
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1, "3", [_parte(), _parte("anexo", 3, 3, titulo="ANEXO I"),
                                                                               _parte("anexo", 4, 4, titulo="ANEXO II")])])
    antes = _linhas(con, 1)
    md5_novo = _com_texto(con, 1, "texto melhor, da leitura de imagem")
    _na_hora(monkeypatch, HORA_DA_LEITURA)
    r = partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[
        {**_doc(1, "3", [_parte("termo_de_referencia", 1, 4, titulo="TERMO DE REFERENCIA")]), "md5_do_texto": md5_novo}])
    assert r == {"chave_compra": CHAVE, "documentos": 1, "partes": 1, "intactos": [], "refeitos": [1]}
    assert [(l["ordem"], l["tipo"], l["vigente"], l["gravado_em"], l["md5_do_texto"]) for l in _linhas(con, 1)] == [
        (1, "termo_de_referencia", True, HORA_DA_LEITURA, md5_novo),
        (2, "anexo", False, HORA_DA_CARGA, md5_velho), (3, "anexo", False, HORA_DA_CARGA, md5_velho)]
    substituidas = _substituidas(con)
    assert [{k: v for k, v in s.items() if k not in ("id", "substituida_em", "md5_do_texto_novo")} for s in substituidas] == antes
    assert {(s["substituida_em"], s["md5_do_texto_novo"]) for s in substituidas} == {(HORA_DA_LEITURA, md5_novo)}
    assert [p["tipo"] for p in partes_no_banco.buscar(con, usuario, chave_compra=CHAVE)["partes"]] == ["termo_de_referencia"]


def test_caso_3_o_mesmo_texto_deixa_as_mesmas_linhas_com_a_mesma_versao_a_mesma_hora_e_o_mesmo_md5(con, monkeypatch):
    md5 = _com_texto(con, 1, "texto que nao muda")
    _na_hora(monkeypatch, HORA_DA_CARGA)
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1, "3")])   # a carga do Mac, como a dos 376 documentos
    antes = _linhas(con, 1)
    _na_hora(monkeypatch, HORA_DA_LEITURA)
    for versao in ("3", "4"):   # nem a mesma regra nem uma regra nova mexem no documento cujo texto não mudou
        r = partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[
            {**_doc(1, versao, [_parte("anexo", 1, 4, titulo="ANEXO")]), "md5_do_texto": md5}])
        assert r == {"chave_compra": CHAVE, "documentos": 0, "partes": 0, "intactos": [1], "refeitos": []}
    depois = _linhas(con, 1)
    assert depois == antes
    assert [(l["ordem"], l["versao_da_regra"], l["gravado_em"], l["md5_do_texto"]) for l in depois] == [
        (1, "3", HORA_DA_CARGA, md5), (2, "3", HORA_DA_CARGA, md5)]
    assert _substituidas(con) == []


def test_partes_de_um_texto_que_nao_e_o_gravado_sao_recusadas_sem_mexer_em_nada(con):
    _com_texto(con, 1, "texto gravado")
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1)])
    antes = _linhas(con, 1)
    outro = hashlib.md5("outro texto".encode("utf-8")).hexdigest()
    with pytest.raises(partes_no_banco.EntradaInvalida, match="md5 nao confere"):
        partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[{**_doc(1, "4", [_parte("anexo", 1, 4)]), "md5_do_texto": outro}])
    with pytest.raises(partes_no_banco.EntradaInvalida, match="md5 nao confere"):   # o documento 2 nem tem texto gravado
        partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[{**_doc(2), "md5_do_texto": outro}])
    assert _linhas(con, 1) == antes and _linhas(con, 2) == [] and _substituidas(con) == []


def test_a_copia_para_as_substituidas_e_a_troca_ficam_na_mesma_transacao(con):
    _com_texto(con, 1, "texto velho")
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1)])
    antes = _linhas(con, 1)
    md5_novo = _com_texto(con, 1, "texto novo")
    with pytest.raises(partes_no_banco.EntradaInvalida):   # o documento 9 não existe, e o lote inteiro volta, a cópia junto
        partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[
            {**_doc(1, "4", [_parte("anexo", 1, 4)]), "md5_do_texto": md5_novo}, _doc(9)])
    assert _linhas(con, 1) == antes and _substituidas(con) == []


@pytest.mark.parametrize("argumentos", [
    {"chave_compra": CHAVE, "documentos": [_doc(1)], "so_sem_partes": True},             # a chave da primeira versão desta PR saiu
    {"chave_compra": CHAVE, "documentos": [_doc(1)], "outro": True},
    {"chave_compra": CHAVE, "documentos": [{**_doc(1), "md5_do_texto": "abc"}]},
    {"chave_compra": CHAVE, "documentos": [{**_doc(1), "md5_do_texto": 123}]},
    {"chave_compra": CHAVE, "documentos": [{**_doc(1), "md5_do_texto": "G" * 32}]},
    {"chave_compra": CHAVE, "documentos": [{**_doc(1), "md5_do_texto": "A" * 32}]},
    {"chave_compra": CHAVE, "documentos": [{**_doc(1), "outro": "x"}]},
])
def test_a_operacao_de_gravar_recusa_o_md5_e_os_campos_fora_do_formato(con, argumentos):
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "partes_do_documento_da_compra.gravar", argumentos)
    assert _vigentes(con) == []


# ---------------------------------------------------------------------------------------------------------
# A regra nova no que já estava separado (24/12/2026): a leitura diária não mexe no documento cujo texto não mudou, então quem leva a regra
# nova a ele é a operação refazer, a partir do texto guardado.

COM_CAPA = d.arquivo(d.edital("EDITAL 1/2026"), d.capa("ANEXO I", "TERMO DE REFERÊNCIA", "(em arquivo separado)"), d.proposta())
COM_TERMO = d.arquivo(d.edital("EDITAL 2/2026"), d.termo())


def _pela_regra(texto, versao, **troca):
    """As partes que a regra de hoje dá ao texto, com a versão pedida. `troca` muda a parte de um tipo, como a regra velha a dava."""
    partes = [{**x.como_dicionario(), "texto": regra.texto_da_parte(texto, x)} for x in regra.separar_em_partes(texto)]
    return {"sequencial_documento": 1, "versao_da_regra": versao, "partes": [{**x, **troca.get(x["tipo"], {})} for x in partes]}


def _como_a_regra_3(con, monkeypatch, *documentos):
    """Os documentos dados (sequencial, texto) como a regra 3 os deixou: a folha de rosto do termo saía segura."""
    _na_hora(monkeypatch, HORA_DA_CARGA)
    for sequencial, texto in documentos:
        _com_texto(con, sequencial, texto)
        partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[
            {**_pela_regra(texto, "3", termo_de_referencia={"separacao": "segura", "motivo": None}), "sequencial_documento": sequencial}])
    _na_hora(monkeypatch, HORA_DA_LEITURA)


def test_refazer_tira_a_folha_de_rosto_do_termo_que_a_regra_velha_dava_como_segura(con, usuario, monkeypatch):
    _como_a_regra_3(con, monkeypatch, (1, COM_CAPA))
    antes = _linhas(con, 1)
    assert [(l["tipo"], l["separacao"]) for l in antes] == [("edital", "segura"), ("termo_de_referencia", "segura"), ("anexo", "segura")]
    r = compras_banco.executar(con, "partes_do_documento_da_compra.refazer", {})
    assert r == {"documentos": 1, "mudaram": 1, "iguais": 0, "recusados": 0, "marcados_como_cortados": 0, "letras": len(COM_CAPA), "faltam": 0}
    depois = partes_no_banco.buscar(con, usuario, chave_compra=CHAVE)["partes"]
    assert [(p["tipo"], p["separacao"], p["versao_da_regra"]) for p in depois] == [
        ("edital", "segura", regra.VERSAO_DA_REGRA), ("termo_de_referencia", "duvidosa", regra.VERSAO_DA_REGRA), ("anexo", "segura", regra.VERSAO_DA_REGRA)]
    assert "folha de rosto" in depois[1]["motivo"]
    # a separação antiga fica inteira nas substituídas, com a hora da troca, e a segunda chamada não acha mais nada
    substituidas = _substituidas(con)
    assert [{k: v for k, v in s.items() if k not in ("id", "substituida_em", "md5_do_texto_novo")} for s in substituidas] == antes
    assert {s["substituida_em"] for s in substituidas} == {HORA_DA_LEITURA}
    assert compras_banco.executar(con, "partes_do_documento_da_compra.refazer", {})["documentos"] == 0 and _substituidas(con) == substituidas


def test_refazer_so_troca_a_versao_do_documento_em_que_a_regra_nova_da_as_mesmas_partes(con, monkeypatch):
    _como_a_regra_3(con, monkeypatch, (1, COM_TERMO))
    antes = _linhas(con, 1)
    r = partes_no_banco.refazer(con)
    assert (r["documentos"], r["mudaram"], r["iguais"], r["faltam"]) == (1, 0, 1, 0)
    assert _linhas(con, 1) == [{**l, "versao_da_regra": regra.VERSAO_DA_REGRA} for l in antes] and _substituidas(con) == []


def test_refazer_deixa_o_contrato_de_fora_a_regra_de_hoje_a_mais_nova_e_o_documento_sem_texto(con, monkeypatch):
    _na_hora(monkeypatch, HORA_DA_CARGA)
    _com_texto(con, 1, COM_CAPA)
    for documento in (_doc(1, "3", [_parte("contrato", 1, 3, titulo="CONTRATO 5/2026")]), _doc(1, regra.VERSAO_DA_REGRA), _doc(1, "99"), _doc(2, "3")):
        partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[documento])   # o 2 não tem texto guardado
        antes = (_linhas(con, 1), _linhas(con, 2))
        assert partes_no_banco.refazer(con) == {"documentos": 0, "mudaram": 0, "iguais": 0, "recusados": 0, "marcados_como_cortados": 0, "letras": 0, "faltam": 0}
        assert (_linhas(con, 1), _linhas(con, 2)) == antes


def test_refazer_anda_por_lote_e_o_documento_maior_que_o_lote_vai_sozinho(con, monkeypatch):
    _como_a_regra_3(con, monkeypatch, (1, COM_CAPA), (2, COM_CAPA + "x"))
    r = partes_no_banco.refazer(con, letras_por_chamada=10)
    assert (r["documentos"], r["letras"], r["faltam"]) == (1, len(COM_CAPA), 1)
    assert [{l["versao_da_regra"] for l in _linhas(con, n)} for n in (1, 2)] == [{regra.VERSAO_DA_REGRA}, {"3"}]
    r = partes_no_banco.refazer(con, letras_por_chamada=10)
    assert (r["documentos"], r["faltam"]) == (1, 0)
    # com os dois cabendo no lote, uma chamada basta
    _como_a_regra_3(con, monkeypatch, (1, COM_CAPA), (2, COM_CAPA + "x"))
    assert partes_no_banco.refazer(con)["documentos"] == 2


def test_refazer_marca_como_cortado_o_texto_que_parou_no_teto_e_deixa_a_ultima_parte_duvidosa(con, monkeypatch):
    # 24/12/2026: um edital federal parou no teto do banco antes de a marca existir, e a última parte dele saía segura
    _como_a_regra_3(con, monkeypatch, (1, COM_TERMO), (2, COM_TERMO[:-regra.FOLGA_DO_TETO]))
    monkeypatch.setattr(partes_no_banco, "MAXIMO_DO_TEXTO", len(COM_TERMO))
    r = partes_no_banco.refazer(con)
    assert (r["mudaram"], r["iguais"], r["marcados_como_cortados"]) == (1, 1, 1)
    assert [(l["separacao"], "cortado" in (l["motivo"] or "")) for l in _linhas(con, 1)] == [("segura", False), ("duvidosa", True)]
    assert [l["separacao"] for l in _linhas(con, 2)] == ["segura", "segura"]
    marcas = con.execute("SELECT sequencial_documento, truncado FROM texto_do_documento_da_compra ORDER BY 1").fetchall()
    assert [tuple(m) for m in marcas] == [(1, True), (2, False)]


def test_refazer_nao_mexe_no_documento_com_partes_demais_nem_no_que_mudou_de_texto_no_meio(con, monkeypatch):
    _como_a_regra_3(con, monkeypatch, (1, COM_CAPA), (2, COM_TERMO))
    antes = (_linhas(con, 1), _linhas(con, 2))
    with monkeypatch.context() as m:
        m.setattr(partes_no_banco, "MAXIMO_DE_PARTES_POR_DOCUMENTO", 1)
        r = partes_no_banco.refazer(con)
        assert (r["documentos"], r["recusados"], r["faltam"]) == (0, 2, 2)
    separa = correcao_das_partes.separar_em_partes

    def separa_e_o_texto_muda(texto, **mais):   # outra leitura troca o texto do documento 1 entre a conta e a gravação
        if texto == COM_CAPA:
            _com_texto(con, 1, COM_CAPA + "\nnova leitura")
        return separa(texto, **mais)

    with monkeypatch.context() as m:
        m.setattr(correcao_das_partes, "separar_em_partes", separa_e_o_texto_muda)
        r = partes_no_banco.refazer(con)
    assert (r["documentos"], r["recusados"], r["faltam"]) == (1, 1, 1) and _linhas(con, 1) == antes[0]
    r = partes_no_banco.refazer(con)            # a chamada seguinte separa o texto novo
    assert (r["documentos"], r["mudaram"], r["faltam"]) == (1, 1, 0)


@pytest.mark.parametrize("argumentos", [{"letras_por_chamada": 1}, {"chave_compra": CHAVE}])
def test_a_operacao_de_refazer_nao_recebe_campo(con, argumentos):
    assert "partes_do_documento_da_compra.refazer" in compras_banco.OPERACOES
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "partes_do_documento_da_compra.refazer", argumentos)


def test_refazer_segue_quando_um_documento_da_erro_na_separacao(con, monkeypatch, capsys):
    _como_a_regra_3(con, monkeypatch, (1, COM_CAPA), (2, COM_CAPA + "x"))
    antes, separa = _linhas(con, 1), correcao_das_partes.separar_documento

    def o_1_quebra(chave, sequencial, texto, **mais):
        if sequencial == 1:
            raise RecursionError("texto estranho")
        return separa(chave, sequencial, texto, **mais)

    with monkeypatch.context() as m:
        m.setattr(correcao_das_partes, "separar_documento", o_1_quebra)
        r = partes_no_banco.refazer(con, letras_por_chamada=10)   # o 1 não ocupa o lugar do 2 no lote
        assert (r["documentos"], r["mudaram"], r["recusados"], r["faltam"]) == (1, 1, 1, 1)
        assert partes_no_banco.refazer(con)["documentos"] == 0    # quem chama para aqui, em vez de repetir a noite inteira
    assert _linhas(con, 1) == antes and f"{CHAVE}/1 ficou com a separacao antiga: RecursionError" in capsys.readouterr().err
    assert partes_no_banco.refazer(con)["faltam"] == 0


def test_refazer_leva_a_correcao_conferida_a_olho_ao_documento_da_lista(con, usuario, monkeypatch):
    _como_a_regra_3(con, monkeypatch, (1, COM_TERMO), (2, COM_TERMO))
    monkeypatch.setattr(correcao_das_partes, "_lista", lambda: {(CHAVE, 1): {"impressao": correcao_das_partes.impressao_do_texto(COM_TERMO), "motivo": "caso inventado", "partes": [
        {"tipo": "edital", "de": 1, "ate": 6, "titulo": "EDITAL 2/2026"}, {"tipo": "anexo", "de": 7, "ate": 7, "titulo": None, "duvida": "é outro papel"}]}})
    assert partes_no_banco.refazer(con)["mudaram"] == 1
    assert [(p["sequencial_documento"], p["tipo"], p["pagina_final"], p["situacao"]) for p in partes_no_banco.buscar(con, usuario, chave_compra=CHAVE)["partes"]] == [
        (1, "edital", 6, "separacao segura"), (1, "anexo", 7, "separacao duvidosa: é outro papel"), (2, "edital", 3, "separacao segura"),
        (2, "termo_de_referencia", 7, "separacao segura")]


# ---------------------------------------------------------------------------------------------------------
# O arquivo que o órgão publicou na compra errada (25/12/2026): quem separa na nuvem não sabe o objeto da compra, e o banco sabe.

def _com_objeto(con, objeto):
    con.execute("UPDATE compra_publicada_do_orgao SET objeto = %s WHERE chave_origem = %s", (objeto, CHAVE))


@pytest.mark.parametrize("objeto, da_compra", [(d.OBJETO, True), ("Serviços de dedetização e desratização das unidades de saúde", False), ("Contratação de empresa especializada", True), (None, True)])
def test_o_arquivo_que_nao_fala_do_objeto_da_compra_fica_duvidoso_na_leitura_diaria_e_no_refazer(con, monkeypatch, objeto, da_compra):
    _com_objeto(con, objeto)
    _com_texto(con, 1, COM_TERMO)
    documento = {**_pela_regra(COM_TERMO, regra.VERSAO_DA_REGRA), "md5_do_texto": hashlib.md5(COM_TERMO.encode()).hexdigest()}
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[documento])
    esperado = {("segura", None)} if da_compra else {("duvidosa", "o arquivo parece ser de outra compra: traz 0 das 2 palavras próprias do objeto desta")}
    assert {(l["separacao"], l["motivo"]) for l in _linhas(con, 1)} == esperado
    # a regra velha não conferia o objeto, e o refazer confere
    _com_objeto(con, None)
    _como_a_regra_3(con, monkeypatch, (1, COM_TERMO))
    assert {l["separacao"] for l in _linhas(con, 1)} == {"segura"}
    _com_objeto(con, objeto)
    partes_no_banco.refazer(con)
    assert {(l["separacao"], l["motivo"]) for l in _linhas(con, 1)} == esperado


@pytest.mark.parametrize("origem, separacao", [("contagem", "duvidosa"), ("busca_fora", "segura")])
def test_da_compra_de_outro_orgao_se_exige_menos_do_objeto(con, monkeypatch, origem, separacao):
    """O arquivo traz 3 das 10 palavras próprias do objeto. Em Contagem é pouco, porque se exige mais de um terço, e na compra que veio da busca em outros órgãos basta mais de um quarto."""
    con.execute("UPDATE compra_publicada_do_orgao SET origem = %s, esfera = 'municipal', uf = 'MG' WHERE chave_origem = %s", (origem, CHAVE))
    _com_objeto(con, d.OBJETO_QUASE_DE_OUTRA_COMPRA)
    _com_texto(con, 1, COM_TERMO)
    documento = {**_pela_regra(COM_TERMO, regra.VERSAO_DA_REGRA), "md5_do_texto": hashlib.md5(COM_TERMO.encode()).hexdigest()}
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[documento])
    assert {l["separacao"] for l in _linhas(con, 1)} == {separacao}
    _com_objeto(con, None)
    _como_a_regra_3(con, monkeypatch, (1, COM_TERMO))
    _com_objeto(con, d.OBJETO_QUASE_DE_OUTRA_COMPRA)
    partes_no_banco.refazer(con)
    assert {l["separacao"] for l in _linhas(con, 1)} == {separacao}


def test_o_contrato_de_fora_nao_e_comparado_com_o_objeto(con):
    _com_objeto(con, "Serviços de dedetização e desratização das unidades de saúde")
    _com_texto(con, 1, COM_TERMO)
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[_doc(1, partes=[_parte("contrato", 1, 7, titulo="CONTRATO 5/2026")])])
    assert [l["separacao"] for l in _linhas(con, 1)] == ["segura"]


# ---------------------------------------------------------------------------------------------------------
# A compra com o mesmo documento publicado mais de uma vez (24/12/2026): 17 compras da base têm mais de um termo seguro.

INTEIRO = d.arquivo(d.termo())
SO_UM_PEDACO = f"{d.CAB}\nTERMO DE REFERÊNCIA\n9. HABILITAÇÃO\nLeia-se: o prazo passa a ser de dez dias.\n{d.enche()}"


@pytest.mark.parametrize("primeiro, segundo, vale", [(INTEIRO, INTEIRO, 2), (INTEIRO, SO_UM_PEDACO, 1), (SO_UM_PEDACO, INTEIRO, 2), (SO_UM_PEDACO, SO_UM_PEDACO, 2)])
def test_do_documento_publicado_mais_de_uma_vez_vale_o_ultimo_que_esta_inteiro(con, usuario, primeiro, segundo, vale):
    duvidosa = _parte("termo_de_referencia", 5, 6, "duvidosa", "folha de rosto", INTEIRO)
    partes_no_banco.gravar(con, chave_compra=CHAVE, documentos=[
        _doc(1, partes=[_parte(), _parte("termo_de_referencia", 3, 4, texto=primeiro), _parte("anexo", 5, 5)]),
        _doc(2, partes=[_parte("termo_de_referencia", 1, 4, texto=segundo), duvidosa])])
    achadas = partes_no_banco.buscar(con, usuario, chave_compra=CHAVE)["partes"]
    assert {(p["sequencial_documento"], p["ordem"]) for p in achadas if p["vale"]} == {(1, 1), (1, 3), (vale, 2 if vale == 1 else 1)}
    # a pergunta por um arquivo só, ou sem o texto, não muda qual vale
    for filtro in ({"sequencial_documento": 1}, {"tipo": "termo_de_referencia"}, {"com_texto": False}):
        for p in partes_no_banco.buscar(con, usuario, chave_compra=CHAVE, **filtro)["partes"]:
            assert p["vale"] is next(x["vale"] for x in achadas if (x["sequencial_documento"], x["ordem"]) == (p["sequencial_documento"], p["ordem"]))
