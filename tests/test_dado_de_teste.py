"""O caminho que apaga só dado gravado como teste no banco do piloto (migração 0037, Decisão 84 de 22/12/2026).
Tudo passa pela função do banco com o usuário restrito, como na nuvem, e o dado real tem de ficar igual."""
from __future__ import annotations

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import db, documentos_da_compra
from contato.lambdas import compras_banco, compras_migracao
from tests.test_compras_piloto import _ao_app, _url_do_app, piloto  # noqa: F401
from tests.test_processo_da_compra import gravar_compra

SENHA = "senha-de-teste-123"
SISTEMA = "edital-com-ia"
TABELAS = ("usuario", "processo", "movimento_do_processo", "compra_publicada_do_processo", "item_do_pedido",
           "compra_publicada_do_orgao", "leitura_de_documentos_da_compra", "documento_da_compra")


def chamar(op, **campos):
    return compras_banco.handler({"op": op, **campos})


def certo(op, **campos):
    r = chamar(op, **campos)
    assert r["ok"] is True, r
    return r["resultado"]


def entrar(email):
    return certo("acesso.entrar", email=email, chave=SENHA)["usuario"]["id"]


def retrato(dono, so_real):
    """O que existe nas tabelas, sem a senha, filtrado pelo marcador de real quando pedido."""
    cortes = {"usuario": "email NOT LIKE '%@teste.invalid'", "processo": "referencia NOT LIKE 'TESTE-%'",
              "compra_publicada_do_orgao": "chave_origem NOT LIKE 'TESTE-%'"}
    saida = {}
    for t in ("usuario", "processo", "compra_publicada_do_orgao"):
        colunas = "id" if t != "compra_publicada_do_orgao" else "chave_origem"
        onde = f" WHERE {cortes[t]}" if so_real else ""
        saida[t] = [tuple(l) for l in dono.execute(f"SELECT {colunas} FROM {t}{onde} ORDER BY 1").fetchall()]
    for t in ("movimento_do_processo", "compra_publicada_do_processo"):
        juncao = "processo_id IN (SELECT id FROM processo WHERE referencia NOT LIKE 'TESTE-%')" if so_real else "true"
        saida[t] = [tuple(l) for l in dono.execute(f"SELECT processo_id, usuario_id FROM {t} WHERE {juncao} ORDER BY 1, 2").fetchall()]
    return saida


@pytest.fixture
def banco(piloto, monkeypatch):  # noqa: F811
    dono, papel = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    con = db.conectar("compras", dono, pasta_migracoes=compras_banco.PASTA)
    acesso.criar_usuario(con, prefeitura="contagem", email="central@prefeitura.example", nome="Central real", papel="central", senha_clara=SENHA)
    acesso.criar_usuario(con, prefeitura="contagem", email="saude@prefeitura.example", nome="Saude real", papel="secretaria", secretaria="saude", senha_clara=SENHA)
    acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="Central de teste", papel="central", senha_clara=SENHA)
    acesso.criar_usuario(con, prefeitura="contagem", email="saude@teste.invalid", nome="Saude de teste", papel="secretaria", secretaria="saude", senha_clara=SENHA)
    gravar_compra(con, "18715508000131-1-000001/2026")
    gravar_compra(con, "TESTE-COMPRA-1")
    documentos_da_compra.gravar(con, chave_compra="TESTE-COMPRA-1", atualizada_no_portal_em=None, arquivos_na_lista=1, completa=True, arquivos=[
        {"sequencial_documento": 1, "tipo_id": 2, "tipo_nome": "Edital", "titulo": "doc", "situacao": "nao_citou"}])
    _ao_app(monkeypatch, dono, papel)
    yield con, dono, papel
    con.close()


def abrir_processos(con):
    """Um processo real da secretaria de saúde, aberto pelo usuário real, e um de teste, aberto pelo de teste."""
    real = entrar("saude@prefeitura.example")
    teste = entrar("saude@teste.invalid")
    p_real = certo("processo.abrir", usuario_id=real, sistema=SISTEMA, secretaria="saude", referencia="2026/1", titulo="real")["id"]
    p_teste = certo("processo.abrir", usuario_id=teste, sistema=SISTEMA, secretaria="saude", referencia="TESTE-1", titulo="teste")["id"]
    certo("processo.avancar", usuario_id=real, processo_id=p_real, para_etapa="conferencia")
    certo("processo.avancar", usuario_id=teste, processo_id=p_teste, para_etapa="conferencia")
    return real, teste, p_real, p_teste


def test_apaga_so_o_que_traz_o_marcador_de_teste_e_conta(banco):
    con, dono, _ = banco
    real, teste, p_real, p_teste = abrir_processos(con)
    antes_real = retrato(con, so_real=True)
    assert retrato(con, so_real=False) != antes_real
    apagou = certo("dado_de_teste.apagar")
    assert apagou["usuario"] == 2 and apagou["processo"] == 1 and apagou["movimento_do_processo"] == 1
    assert apagou["compra_publicada_do_orgao"] == 1 and apagou["leitura_de_documentos_da_compra"] == 1
    assert retrato(con, so_real=False) == antes_real, "sobrou dado de teste ou sumiu dado real"
    assert con.execute("SELECT count(*) FROM documento_da_compra WHERE chave_compra LIKE 'TESTE-%'").fetchone()[0] == 0
    assert certo("processo.ler", usuario_id=real, processo_id=p_real)["processo"]["referencia"] == "2026/1"
    assert certo("dado_de_teste.apagar")["usuario"] == 0  # repetir não apaga nada


def test_a_tabela_continua_sem_permissao_de_apagar_para_o_usuario_restrito(banco):
    con, dono, papel = banco
    abrir_processos(con)
    app = psycopg.connect(_url_do_app(dono, papel), autocommit=True)
    try:
        for t in ("processo", "movimento_do_processo", "usuario", "compra_publicada_do_orgao"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                app.execute(f"DELETE FROM {t}")
    finally:
        app.close()


def test_teste_ligado_a_processo_real_recusa_e_nao_apaga_nada(banco):
    con, _, _ = banco
    real, teste, p_real, p_teste = abrir_processos(con)
    central_teste = entrar("central@teste.invalid")
    certo("processo.avancar", usuario_id=central_teste, processo_id=p_real, para_etapa="edital")  # usuário de teste mexeu em processo real
    antes = retrato(con, so_real=False)
    r = chamar("dado_de_teste.apagar")
    assert r["ok"] is False and "ligado a dado real" in r["erro"], r
    assert retrato(con, so_real=False) == antes


def test_a_gravacao_da_compra_de_teste_so_aceita_chave_de_teste_e_o_apagar_a_leva(banco):
    con, _, _ = banco
    for ruim in ("18715508000131-1-000009/2026", "TESTE", "TESTE-a b", "teste-1-minusculo"):
        r = chamar("dado_de_teste.gravar_compra", chave_origem=ruim)
        assert r["ok"] is False, ruim
    assert certo("dado_de_teste.gravar_compra", chave_origem="TESTE-PROVA-9")["gravada"] is True
    assert certo("dado_de_teste.gravar_compra", chave_origem="TESTE-PROVA-9")["gravada"] is False
    certo("documentos_da_compra.gravar", chave_compra="TESTE-PROVA-9", atualizada_no_portal_em=None, arquivos_na_lista=1, completa=True,
          arquivos=[{"sequencial_documento": 1, "tipo_id": 2, "tipo_nome": "Edital", "titulo": "doc", "situacao": "nao_citou"}])
    texto = ("a contratacao de servico de limpeza para a prefeitura conforme o edital. " * 25_000)[:1_600_000]
    g = certo("documentos_da_compra.gravar_texto", chave_compra="TESTE-PROVA-9", sequencial_documento=1, texto=texto, metodo="pdftotext")
    assert g["gravado"] is True and g["truncado"] is True and g["caracteres"] == 1_500_000
    linha = con.execute("SELECT caracteres, truncado, length(texto) AS guardado FROM texto_do_documento_da_compra WHERE chave_compra = 'TESTE-PROVA-9'").fetchone()
    assert (linha["caracteres"], linha["truncado"], linha["guardado"]) == (1_600_000, True, 1_500_000)
    apagou = certo("dado_de_teste.apagar")
    assert apagou["compra_publicada_do_orgao"] >= 1
    assert con.execute("SELECT count(*) FROM texto_do_documento_da_compra WHERE chave_compra LIKE 'TESTE-%'").fetchone()[0] == 0
