"""O caminho que apaga só dado gravado como teste no banco do piloto (migrações 0037 e 0051, Decisão 84 de 22/12/2026).
Tudo passa pela função do banco com o usuário restrito, como na nuvem, e o dado real tem de ficar igual."""
from __future__ import annotations

import threading
import time

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import dado_de_teste, db, documentos_da_compra
from contato.lambdas import compras_banco, compras_migracao
from tests.test_compras_piloto import _ao_app, _url_do_app, piloto  # noqa: F401
from tests.test_pedido_pelo_catalogo import semear_catalogo
from tests.test_processo_da_compra import gravar_compra

SENHA = "senha-de-teste-123"
SISTEMA = "edital-com-ia"
TABELAS = ("usuario", "processo", "movimento_do_processo", "compra_publicada_do_processo", "item_do_pedido",
           "compra_publicada_do_orgao", "leitura_de_documentos_da_compra", "documento_da_compra")

@pytest.fixture(autouse=True)
def sem_a_trava_das_etapas(monkeypatch):
    """Aqui se testa o movimento em si. Que ele só vale depois do edital pronto está em tests/test_compra_em_andamento.py."""
    from contato import processo_da_compra as p
    monkeypatch.setattr(p, "PRIMEIRA_ETAPA_FORA_DA_PAGINA", "pedido")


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


COMPRA_REAL = "18715508000131-1-000001/2026"
PENDEM = ("movimento_do_processo", "compra_publicada_do_processo", "item_do_pedido", "escolha_da_compra_parecida")


def mexer(quem, processo, tabela):
    """O usuário deixa uma linha dele na tabela que pende do processo."""
    if tabela == "movimento_do_processo":
        certo("processo.avancar", usuario_id=quem, processo_id=processo, para_etapa="conferencia")
    elif tabela == "compra_publicada_do_processo":
        certo("processo.ligar_compra", usuario_id=quem, processo_id=processo, chave_compra=COMPRA_REAL)
    else:
        certo("compras_para_escolher.escolher", usuario_id=quem, processo_id=processo, tipo="edital", origem="sem_modelo", mostradas=[], texto_buscado="papel")


def pedir(con, quem, texto="papel"):
    """Um pedido de verdade, pela operação da tela: a referência sai PED-, e ele nasce com dois itens."""
    if con.execute("SELECT count(*) FROM item_do_catalogo_federal").fetchone()[0] == 0:
        semear_catalogo(con)
    return certo("pedido.abrir", usuario_id=quem, secretaria="saude", itens=[
        {"tipo": "material", "codigo": 1001, "quantidade": n, "texto": f"{texto} {n}", "escolha": {"por": "pessoa", "para": f"{texto} {n}"}} for n in (1, 2)])


def tudo(con):
    """Cada linha das tabelas que a limpeza alcança."""
    return {t: sorted(repr(tuple(l)) for l in con.execute(f"SELECT * FROM {t}").fetchall()) for t in ("usuario", "processo", *PENDEM, "compra_publicada_do_orgao")}


def test_o_pedido_aberto_por_usuario_de_teste_sai_com_tudo_e_o_de_verdade_fica(banco):
    con, _, _ = banco
    real, teste = entrar("central@prefeitura.example"), entrar("central@teste.invalid")
    fica = pedir(con, real)
    for t in ("movimento_do_processo", "compra_publicada_do_processo", "escolha_da_compra_parecida"):
        mexer(real, fica["id"], t)
    antes = {t: [l for l in linhas if "@teste.invalid" not in l and "TESTE-" not in l] for t, linhas in tudo(con).items()}
    sai = pedir(con, teste)
    assert sai["referencia"].startswith("PED-")
    for t in ("movimento_do_processo", "compra_publicada_do_processo", "escolha_da_compra_parecida"):
        mexer(teste, sai["id"], t)
    apagou = certo("dado_de_teste.apagar")
    assert (apagou["processo"], apagou["item_do_pedido"], apagou["usuario"]) == (1, 2, 2) and all(apagou[t] == 1 for t in PENDEM if t != "item_do_pedido")
    assert tudo(con) == antes


@pytest.mark.parametrize("tabela", [t for t in PENDEM if t != "item_do_pedido"])
def test_usuario_de_teste_em_processo_de_verdade_para_a_limpeza_e_ela_diz_qual_e(banco, tabela):
    con, _, _ = banco
    real, teste = entrar("central@prefeitura.example"), entrar("central@teste.invalid")
    de_verdade, de_teste = pedir(con, real), pedir(con, teste, "caneta")
    mexer(teste, de_verdade["id"], tabela)
    antes = tudo(con)
    r = chamar("dado_de_teste.apagar")
    assert r["ok"] is False and "nada foi apagado" in r["erro"] and f"{de_verdade['referencia']} ({tabela})" in r["erro"], r
    assert de_teste["referencia"] not in r["erro"] and tudo(con) == antes


@pytest.mark.parametrize("tabela", [t for t in PENDEM if t != "item_do_pedido"])
def test_usuario_de_verdade_em_processo_aberto_por_teste_para_a_limpeza_e_ela_diz_quem_e(banco, tabela):
    """O pedido de teste aparece na lista de quem é de verdade, e nada na tela diz que é de teste. O que ele gravou ali é trabalho dele, e fica."""
    con, _, _ = banco
    real, teste = entrar("central@prefeitura.example"), entrar("central@teste.invalid")
    misto, so_de_teste = pedir(con, teste), pedir(con, teste, "caneta")
    mexer(real, misto["id"], tabela)
    antes = tudo(con)
    r = chamar("dado_de_teste.apagar")
    assert r["ok"] is False and f"{misto['referencia']} ({tabela}): o usuario {real}, de verdade" in r["erro"] and "nada foi apagado" in r["erro"], r
    assert so_de_teste["referencia"] not in r["erro"] and "@" not in r["erro"] and tudo(con) == antes


@pytest.mark.parametrize("de_quem", ["real", "teste"])
def test_o_que_a_pessoa_grava_no_meio_da_limpeza_nao_some(banco, de_quem):
    """A gravação começa antes da limpeza e termina durante ela. Sem a trava, a conferência não vê a escolha, e o apagamento, que vem depois, a leva."""
    con, dono, _ = banco
    real, teste = entrar("central@prefeitura.example"), entrar("central@teste.invalid")
    processo = pedir(con, teste)["id"]
    mexer(teste, processo, "movimento_do_processo")
    outra = db.conectar("compras", dono, pasta_migracoes=compras_banco.PASTA)
    respostas = []
    limpeza = threading.Thread(target=lambda: respostas.append(chamar("dado_de_teste.apagar")))
    try:
        with db.escrever(outra):
            outra.execute("SELECT 1 FROM movimento_do_processo WHERE processo_id = %s FOR UPDATE", (processo,))    # segura o primeiro DELETE
            limpeza.start()
            for _ in range(200):                                                       # até a limpeza estar parada, na trava ou no DELETE
                if con.execute("SELECT count(*) AS n FROM pg_locks l WHERE NOT l.granted AND %s = ANY (pg_blocking_pids(l.pid))",
                               (outra.execute("SELECT pg_backend_pid() AS p").fetchone()["p"],)).fetchone()["n"]:
                    break
                time.sleep(0.02)
            else:
                raise AssertionError("a limpeza não chegou a esperar")
            outra.execute("INSERT INTO escolha_da_compra_parecida (processo_id, usuario_id, tipo, vale_para, origem, texto_buscado, escolhida_em) "
                          "VALUES (%s, %s, 'edital', 'compra', 'sem_modelo', 'papel', '2026-12-24T23:00:00')", (processo, real if de_quem == "real" else teste))
    finally:
        limpeza.join(20)
        outra.close()
    ficaram = con.execute("SELECT count(*) AS n FROM escolha_da_compra_parecida").fetchone()["n"]
    if de_quem == "real":
        assert respostas[0]["ok"] is False and f"o usuario {real}, de verdade" in respostas[0]["erro"] and ficaram == 1, respostas
    else:
        assert respostas[0]["ok"] is True and ficaram == 0, respostas


def test_o_email_parecido_com_o_de_teste_e_de_gente_de_verdade(banco):
    con, _, _ = banco
    parecidos = ["x@teste.invalid.br", "x@sub.teste.invalid", "x@outroteste.invalid", "teste.invalid@contagem.mg.gov.br", "x.teste.invalid@contagem.mg.gov.br"]
    abertos = []
    for email in parecidos:
        acesso.criar_usuario(con, prefeitura="contagem", email=email, nome="V", papel="central", senha_clara=SENHA)
        abertos.append(pedir(con, entrar(email))["id"])
        abertos.append(certo("processo.abrir", usuario_id=entrar(email), sistema=SISTEMA, secretaria="saude", referencia=f"TESTE-{len(abertos)}", titulo="t")["id"])
    assert certo("dado_de_teste.apagar")["usuario"] == 2
    assert [l["id"] for l in con.execute("SELECT id FROM processo ORDER BY id").fetchall()] == abertos and all(entrar(e) for e in parecidos)


def test_a_compra_de_teste_ligada_a_processo_de_verdade_para_a_limpeza(banco):
    con, _, _ = banco
    p = pedir(con, entrar("central@prefeitura.example"))
    certo("processo.ligar_compra", usuario_id=entrar("central@prefeitura.example"), processo_id=p["id"], chave_compra="TESTE-COMPRA-1")
    antes = tudo(con)
    r = chamar("dado_de_teste.apagar")
    assert r["ok"] is False and f"{p['referencia']} (compra de teste" in r["erro"] and tudo(con) == antes, r


def test_o_processo_de_quem_e_de_verdade_fica_mesmo_com_referencia_de_teste(banco):
    con, _, _ = banco
    real, teste = entrar("central@prefeitura.example"), entrar("central@teste.invalid")
    p = certo("processo.abrir", usuario_id=real, sistema=SISTEMA, secretaria="saude", referencia="TESTE-MATERIAL", titulo="material de teste escolar")["id"]
    assert certo("dado_de_teste.apagar")["processo"] == 0 and con.execute("SELECT count(*) FROM processo").fetchone()[0] == 1
    acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="T", papel="central", senha_clara=SENHA)
    assert entrar("central@teste.invalid") != teste
    mexer(entrar("central@teste.invalid"), p, "movimento_do_processo")
    assert "TESTE-MATERIAL (movimento_do_processo)" in chamar("dado_de_teste.apagar")["erro"]


def test_o_processo_de_antes_da_0051_so_sai_com_a_referencia_de_teste(banco):
    con, _, _ = banco
    teste = entrar("central@teste.invalid")
    velho, antigo = pedir(con, teste), certo("processo.abrir", usuario_id=teste, sistema=SISTEMA, secretaria="saude", referencia="TESTE-2", titulo="t")["id"]
    con.execute("UPDATE processo SET aberto_por = NULL")                               # como os que já estavam no banco
    apagou = certo("dado_de_teste.apagar")
    assert apagou["processo"] == 1 and [l["id"] for l in con.execute("SELECT id FROM processo").fetchall()] == [velho["id"]] and antigo != velho["id"]


def test_o_banco_grava_quem_abriu_e_ninguem_diz_que_foi_outro(banco):
    con, _, _ = banco
    real, teste = entrar("central@prefeitura.example"), entrar("central@teste.invalid")
    pedir(con, real), pedir(con, teste, "caneta")
    certo("processo.abrir", usuario_id=real, sistema=SISTEMA, secretaria="saude", referencia="2026/9", titulo="t")
    assert [l["aberto_por"] for l in con.execute("SELECT aberto_por FROM processo ORDER BY id").fetchall()] == [real, teste, real]
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with acesso.acao_do_usuario(con, teste) as a:
            a.execute("INSERT INTO processo (sistema_id, secretaria_id, referencia, titulo, criado_em, aberto_por) "
                      "SELECT sistema_id, secretaria_id, 'X', 'X', criado_em, %s FROM processo LIMIT 1", (real,))


def test_tabela_nova_que_aponta_para_processo_ja_nasce_na_limpeza(banco):
    con, _, _ = banco
    real, teste = entrar("central@prefeitura.example"), entrar("central@teste.invalid")
    con.execute("CREATE TABLE anexo_novo (processo_id INTEGER NOT NULL REFERENCES processo (id), quem INTEGER NOT NULL REFERENCES usuario (id))")
    p_real, p_teste = pedir(con, real), pedir(con, teste, "caneta")
    con.execute("INSERT INTO anexo_novo VALUES (%s, %s), (%s, %s)", (p_teste["id"], teste, p_real["id"], teste))
    assert f"{p_real['referencia']} (anexo_novo)" in chamar("dado_de_teste.apagar")["erro"]
    con.execute("UPDATE anexo_novo SET quem = %s WHERE processo_id = %s", (real, p_real["id"]))
    assert certo("dado_de_teste.apagar")["anexo_novo"] == 1 and con.execute("SELECT processo_id FROM anexo_novo").fetchone()[0] == p_real["id"]


def _com_os_exemplos(con):
    """A conta dos exemplos com seis compras, mexidas por ela em todas as tabelas, e outras duas contas de teste com uma compra cada uma."""
    acesso.criar_usuario(con, prefeitura="contagem", email=dado_de_teste.DOS_EXEMPLOS, nome="Conta de exemplo", papel="central", senha_clara=SENHA)
    dela, uma, outra = (entrar(e) for e in (dado_de_teste.DOS_EXEMPLOS, "central@teste.invalid", "saude@teste.invalid"))
    seis = [pedir(con, dela, f"papel {n}")["id"] for n in range(6)]
    for t in ("movimento_do_processo", "compra_publicada_do_processo", "escolha_da_compra_parecida"):
        mexer(dela, seis[0], t)
    return dela, uma, outra, seis, pedir(con, uma)["id"], pedir(con, outra)["id"]


def _das(con, processos):
    return {t: sorted(repr(tuple(l)) for l in con.execute(f"SELECT * FROM {t} WHERE {'id' if t == 'processo' else 'processo_id'} = ANY(%s)", (processos,)).fetchall()) for t in ("processo", *PENDEM)}


def test_a_limpeza_geral_deixa_a_conta_dos_exemplos_e_as_seis_compras_e_apaga_o_resto(banco):
    con, _, _ = banco
    dela, uma, outra, seis, _, _ = _com_os_exemplos(con)
    antes = _das(con, seis)
    apagou = certo("dado_de_teste.apagar")
    assert (apagou["processo"], apagou["usuario"], apagou["compra_publicada_do_orgao"]) == (2, 2, 1) and _das(con, seis) == antes
    assert sorted(l[0] for l in con.execute("SELECT id FROM usuario WHERE email LIKE '%@teste.invalid'").fetchall()) == [dela] and entrar(dado_de_teste.DOS_EXEMPLOS) == dela
    assert certo("dado_de_teste.apagar")["usuario"] == 0


def test_cada_prova_apaga_so_as_contas_dela(banco):
    con, _, _ = banco
    dela, uma, outra, seis, da_uma, da_outra = _com_os_exemplos(con)
    real = pedir(con, entrar("saude@prefeitura.example"))["id"]
    antes = _das(con, [*seis, da_outra, real])
    assert (lambda a: (a["processo"], a["usuario"], a["compra_publicada_do_orgao"]))(certo("dado_de_teste.apagar", contas=[uma])) == (1, 1, 0)
    assert _das(con, [*seis, da_outra, real]) == antes and not con.execute("SELECT 1 FROM processo WHERE id = %s", (da_uma,)).fetchone()
    for contas in ([entrar("saude@prefeitura.example")], [outra, entrar("central@prefeitura.example")], [999999], [dela], [dela, outra], [], ["1"], [True]):
        assert chamar("dado_de_teste.apagar", contas=contas)["ok"] is False, contas
    assert _das(con, [*seis, da_outra, real]) == antes
    saiu = certo("dado_de_teste.apagar", contas=[dela], palavra="a frase do Ramon")
    assert (saiu["processo"], saiu["usuario"]) == (6, 1) and _das(con, seis)["processo"] == []


def test_outra_conta_de_teste_que_mexeu_num_exemplo_para_a_limpeza_inteira(banco):
    con, _, _ = banco
    dela, uma, _, seis, _, _ = _com_os_exemplos(con)
    mexer(uma, seis[1], "escolha_da_compra_parecida")
    antes = tudo(con)
    r = chamar("dado_de_teste.apagar")
    assert r["ok"] is False and "nada foi apagado" in str(r) and tudo(con) == antes


def test_sem_a_0079_a_limpeza_geral_recusa_enquanto_os_exemplos_existirem(banco):
    """O código sobe antes da migração, e nesse meio tempo a função de antes levaria as seis."""
    con, _, _ = banco
    with db.escrever(con):
        con.execute("DROP FUNCTION apagar_contas_de_teste(INTEGER[], BOOLEAN)")
    _com_os_exemplos(con)
    antes = tudo(con)
    for campos in ({}, {"contas": [entrar("central@teste.invalid")]}):
        r = chamar("dado_de_teste.apagar", **campos)
        assert r["ok"] is False and "0079" in str(r)
    assert tudo(con) == antes
