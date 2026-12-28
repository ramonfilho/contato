"""O registro de acesso (migração 0060): cada pedido deixa uma linha com nome fixo, sem senha e sem texto digitado, e só quem administra os acessos lê."""
import datetime as dt
import inspect
import json
import re
import time
import uuid
from urllib.parse import urlencode

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import db, nuvem
from contato import registro_de_acesso as registro
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco

CHAVE, SEGREDO, BASE = "chave-de-teste-longa", "s" * 40, "/prefeituras/compras"
PESSOAS = {"central": ("central", None, False), "ana": ("secretaria", "saude", True), "comum": ("secretaria", "saude", False), "educacao": ("secretaria", "educacao", False)}
ENDERECO = "203.0.113.7"


@pytest.fixture
def con(banco_url):
    conexao = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    for nome, (papel, secretaria, poder) in PESSOAS.items():
        n = acesso.criar_usuario(conexao, prefeitura=acesso.carregar_cadastro()["prefeitura"]["slug"], email=f"{nome}@teste.invalid", nome=nome, papel=papel, senha_clara=CHAVE, secretaria=secretaria)
        conexao.execute("UPDATE usuario SET cria_acessos = %s WHERE id = %s", (poder, n))
    yield conexao
    conexao.close()


def _id(con, nome):
    return con.execute("SELECT id FROM usuario WHERE email = %s", (f"{nome}@teste.invalid",)).fetchone()["id"]


def _pede(con, rota, quem=None, metodo="GET", campos=None, consulta="", endereco=ENDERECO, fonte=None):
    evento = {"requestContext": {"http": {"method": metodo}}, "rawPath": BASE + rota, "rawQueryString": consulta, "headers": {"x-visitante-bring": endereco, "sec-fetch-site": "same-origin"}}
    if quem is not None:
        sessao = tela.abrir_sessao(SEGREDO, _id(con, quem))
        evento["cookies"] = [f"{tela.COOKIE}={sessao}"]
        if campos is not None:
            campos = {"token": tela.token_do_formulario(SEGREDO, sessao), **campos}
    if campos is not None:
        evento["body"] = urlencode(campos)
    return tela.tratar(evento, fonte or tela.fonte_direta(con), SEGREDO, BASE)


def _linhas(con):
    return [dict(l) for l in con.execute("SELECT o_que, pagina, detalhe, usuario_id, prefeitura_id, secretaria_id, host(endereco) AS endereco, processo_id, resposta FROM registro_de_acesso ORDER BY id").fetchall()]


def test_entrar_abrir_mudar_e_sair_deixam_uma_linha_cada_com_quem_quando_e_de_onde(con):
    assert _pede(con, "/entrar", metodo="POST", campos={"email": "central@teste.invalid", "senha": CHAVE})["statusCode"] == 303
    assert "registro" not in _pede(con, "/compras", "central")
    r = _pede(con, "/usuarios", "central", "POST", {"acao": "mudar", "muda": "bloquear", "alvo": str(_id(con, "educacao"))})
    assert r["statusCode"] == 303 and "registro" not in r
    _pede(con, "/sair", "central", "POST", {})
    linhas = _linhas(con)
    assert [(l["o_que"], l["pagina"]) for l in linhas] == [("entrou", "entrada"), ("abriu", "compras"), ("mudou", "usuarios"), ("saiu", "saida")]
    assert linhas[2]["detalhe"] == f"bloquear-{_id(con, 'educacao')}"
    assert {(l["usuario_id"], l["endereco"], l["prefeitura_id"]) for l in linhas} == {(_id(con, "central"), ENDERECO, 1)}
    assert abs(con.execute("SELECT extract(epoch FROM now() - max(quando)) AS s FROM registro_de_acesso").fetchone()["s"]) < 60


def test_a_senha_errada_aparece_na_conta_certa_e_nada_do_que_foi_digitado_fica_no_banco(con):
    for _ in range(6):
        _pede(con, "/entrar", metodo="POST", campos={"email": "comum@teste.invalid", "senha": "uma-senha-secreta"})
    _pede(con, "/entrar", metodo="POST", campos={"email": "ninguem@fora.invalid", "senha": "outra-senha-secreta"})
    linhas = _linhas(con)
    assert {l["o_que"] for l in linhas} == {"nao-entrou"} and [l["detalhe"] for l in linhas].count("senha-errada-cinco-vezes") >= 1
    assert linhas[0]["usuario_id"] == _id(con, "comum") and linhas[-1]["usuario_id"] is None and linhas[-1]["prefeitura_id"] == 1
    tudo = json.dumps([dict(l) for l in con.execute("SELECT to_jsonb(r) AS r FROM registro_de_acesso r").fetchall()])
    assert "-secreta" not in tudo and "ninguem" not in tudo and "invalid" not in tudo


def test_o_que_a_pessoa_digita_no_endereco_nao_entra_e_a_compra_que_ela_nao_ve_fica_como_recusada(con):
    _pede(con, "/maria-da-silva", "comum")
    _pede(con, "/busca", "comum", consulta="q=remedio+para+joao")
    _pede(con, "/compra", "comum", consulta="processo=999")
    linhas = _linhas(con)
    assert [(l["o_que"], l["pagina"], l["processo_id"]) for l in linhas] == [("recusado", "outra", None), ("abriu", "busca", None), ("recusado", "compra", 999)]


@pytest.mark.parametrize("campo, valor", [("pagina", "Maria da Silva"), ("detalhe", "texto digitado"), ("o_que", "espiou")])
def test_o_proprio_banco_recusa_texto_digitado(con, campo, valor):
    linha = {"pagina": "compras", "detalhe": "edital", "o_que": "abriu", campo: valor}
    with pytest.raises(psycopg.errors.CheckViolation):
        con.execute("INSERT INTO registro_de_acesso (pedido, quando, o_que, pagina, detalhe, resposta) VALUES (gen_random_uuid(), now(), %(o_que)s, %(pagina)s, %(detalhe)s, 200)", linha)


def test_quem_nao_entrou_e_o_pedaco_da_pagina_nao_deixam_linha(con):
    _pede(con, "/compras")
    _pede(con, "/entrar")
    _pede(con, "/static/tela.css", "comum")
    assert _linhas(con) == []
    base = {"metodo": "GET", "rota": "/documento", "campos": {}, "dito": None, "usuario_id": 1, "endereco": "", "quando": time.time()}
    assert registro.do_pedido(**base, consulta={"pedaco": "1"}, resposta={"statusCode": 200, "headers": {}}) is None
    assert registro.do_pedido(**base, consulta={}, resposta={"statusCode": 200, "headers": {"content-type": "application/json; charset=utf-8"}}) is None


@pytest.mark.parametrize("acao, codigo, o_que", [("modelo", 200, None), ("medidas", 202, None), ("linha", 202, None), ("modelo", 503, "falhou"),
                                                 ("confirmar", 303, "mudou"), ("confirmar", 400, "recusado")])
def test_no_complete_o_pedido_so_o_que_a_pessoa_faz_deixa_linha(acao, codigo, o_que):
    """A página aberta pergunta sozinha, de 3 em 3 segundos, o que ainda não chegou. Cada pergunta virava "Abriu: Complete o pedido"."""
    linha = registro.do_pedido(metodo="POST", rota="/completar", campos={"processo": "7", "acao": acao}, consulta={}, dito=None, usuario_id=1, endereco="", quando=time.time(),
                               resposta={"statusCode": codigo, "headers": {}})
    assert (linha and (linha["o_que"], linha["pagina"], linha["processo_id"])) == (o_que and (o_que, "completar", 7))


@pytest.mark.parametrize("campos, resposta, esperado", [
    ({"acao": "aprovou", "tipo": "edital", "processo": "7"}, {"statusCode": 303, "headers": {}}, ("aprovou", "edital", 7)),
    ({"acao": "devolveu", "etapa": "estudo-tecnico", "processo": "7"}, {"statusCode": 303, "headers": {}}, ("devolveu", "estudo-tecnico", 7)),
    ({"acao": "aprovou", "etapa": "Maria", "processo": "x"}, {"statusCode": 400, "headers": {}}, ("recusado", None, None)),
    ({"acao": "anotar"}, {"statusCode": 303, "headers": {"location": "/compras-parecidas?processo=12"}}, ("mudou", None, 12)),
    ({}, {"statusCode": 200, "headers": {"content-disposition": "attachment; filename=x.csv"}}, ("baixou", None, None)),
    ({}, {"statusCode": 503, "headers": {}}, ("falhou", None, None))])
def test_o_que_aconteceu_sai_da_resposta(campos, resposta, esperado):
    linha = registro.do_pedido(metodo="POST", rota="/documento", consulta={}, campos=campos, resposta=resposta, dito=None, usuario_id=3, endereco="nada", quando=1.0)
    assert (linha["o_que"], linha.get("detalhe"), linha.get("processo_id")) == esperado and "endereco" not in linha


def _grava(con, **mais):
    return compras_banco.executar(con, "registro_de_acesso.gravar", {"pedido": str(uuid.uuid4()), "quando": time.time(), "o_que": "abriu", "pagina": "compras", "resposta": 200, **mais})


def test_a_mesma_linha_mandada_duas_vezes_entra_uma_vez_e_a_hora_longe_e_recusada(con):
    pedido = str(uuid.uuid4())
    assert [_grava(con, pedido=pedido, usuario_id=_id(con, "comum"))["gravou"] for _ in range(2)] == [True, False]
    for errado in ({"quando": time.time() + 3600}, {"pagina": "Maria"}, {"senha": "x"}):
        with pytest.raises(compras_banco.EventoInvalido):
            _grava(con, **errado)


def _le(con, quem, **filtros):
    return compras_banco.executar(con, "registro_de_acesso.ler", {"usuario_id": _id(con, quem), **filtros})


def test_o_central_ve_a_prefeitura_quem_cria_acessos_ve_a_secretaria_e_o_comum_nao_ve_nada(con):
    for nome in PESSOAS:
        _grava(con, usuario_id=_id(con, nome), endereco=ENDERECO)
    con.execute("INSERT INTO prefeitura (slug, nome) VALUES ('outra', 'Outra')")
    con.execute("INSERT INTO registro_de_acesso (pedido, quando, prefeitura_id, o_que, pagina, resposta) SELECT gen_random_uuid(), now(), id, 'abriu', 'compras', 200 FROM prefeitura WHERE slug = 'outra'")
    assert {l["nome"] for l in _le(con, "central")["linhas"]} == set(PESSOAS)
    assert {l["nome"] for l in _le(con, "ana")["linhas"]} == {"ana", "comum"}
    assert _le(con, "comum") == {"leu": False, "motivo": "negado"}
    with acesso.visao_do_usuario(con, _id(con, "comum")) as v:
        assert v.execute("SELECT count(*) AS n FROM registro_de_acesso").fetchone()["n"] == 0
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with acesso.acao_do_usuario(con, _id(con, "central")) as a:
            a.execute("DELETE FROM registro_de_acesso")


def test_os_filtros_a_pagina_de_50_e_a_limpeza_dos_6_meses(con):
    for _ in range(60):
        _grava(con, usuario_id=_id(con, "comum"))
    _grava(con, usuario_id=_id(con, "educacao"), o_que="baixou", pagina="plano-anual")
    r = _le(con, "central")
    assert (r["total"], r["paginas"], len(r["linhas"])) == (61, 2, 50) and len(_le(con, "central", pagina=2)["linhas"]) == 11
    assert [l["nome"] for l in _le(con, "central", o_que="baixou")["linhas"]] == ["educacao"]
    assert _le(con, "central", pessoa=_id(con, "educacao"))["total"] == 1 and len(_le(con, "central", tudo=True)["linhas"]) == 61
    hoje = dt.datetime.now(tela.FUSO_DO_BRASIL).date()
    assert _le(con, "central", de=hoje.isoformat(), ate=hoje.isoformat())["total"] == 61
    assert _le(con, "central", ate=(hoje - dt.timedelta(days=1)).isoformat())["total"] == 0 and _le(con, "central", compra="DFD")["total"] == 0
    con.execute("UPDATE registro_de_acesso SET quando = now() - interval '6 months 1 day' WHERE o_que = 'baixou'")
    assert registro.limpar(con) == 1 and _le(con, "central")["total"] == 60


def test_a_falha_ao_gravar_nao_derruba_a_pagina_e_sobe_na_funcao_do_banco(con, monkeypatch, capsys):
    direta = tela.fonte_direta(con)

    def cai(op, argumentos):
        raise nuvem.NuvemErro("fora do ar")
    fonte = tela.Fonte(direta._chamar, disparar=cai)
    assert _pede(con, "/compras", "comum", fonte=fonte)["statusCode"] == 200 and "registro de acesso" in capsys.readouterr().err
    monkeypatch.setattr(compras_banco, "instancia_do_ambiente", lambda: compras_banco.INSTANCIA)
    monkeypatch.setattr(compras_banco, "_abrir", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("banco fora")))
    with pytest.raises(RuntimeError):
        compras_banco.handler({"op": "registro_de_acesso.gravar", "pedido": "x"})
    assert compras_banco.handler({"op": "ping"})["ok"] is False


# ---------------------------------------------------------------------------------------------------------------- a página Registro de acesso

def test_a_pagina_mostra_filtra_e_baixa_para_quem_administra_e_nao_existe_para_o_usuario_comum(con):
    _pede(con, "/usuarios", "central", "POST", {"acao": "mudar", "muda": "bloquear", "alvo": str(_id(con, "educacao"))})
    _pede(con, "/entrar", metodo="POST", campos={"email": "comum@teste.invalid", "senha": "errada"}, endereco="<script>")
    r = _pede(con, "/acessos", "central")
    assert r["statusCode"] == 200 and "Bloqueou o acesso de educacao" in r["body"] and ENDERECO in r["body"] and "não informado" in r["body"]
    assert "Tentou entrar e não conseguiu: senha ou e-mail errado" in r["body"] and ">Registro de acesso</span>" in r["body"]
    so_ela = _pede(con, "/acessos", "central", consulta=f"o_que=nao-entrou&pessoa={_id(con, 'comum')}&de=01%2F01%2F2026")
    assert "Bloqueou o acesso" not in so_ela["body"] and "1 a 1 de 1" in so_ela["body"]
    arquivo = _pede(con, "/acessos", "ana", consulta=f"baixar=1&mes={dt.datetime.now(db.FUSO):%Y-%m}")
    assert "attachment" in arquivo["headers"]["content-disposition"] and "comum" in arquivo["body"] and "educacao" not in arquivo["body"]
    assert _linhas(con)[-1]["o_que"] == "baixou" and _linhas(con)[-1]["pagina"] == "acessos"
    for quem in ("comum",):
        assert _pede(con, "/acessos", quem)["statusCode"] == 404 and "Registro de acesso" not in _pede(con, "/compras", quem)["body"]


def test_a_pagina_vazia_e_o_filtro_errado_nao_quebram(con):
    r = _pede(con, "/acessos", "central", consulta="o_que=espiou&de=ontem&ate=2026-02-31&pagina=x&pessoa=1%20or%201&compra=%25")
    assert r["statusCode"] == 200 and "Nada encontrado com esses filtros." in r["body"]
    assert _pede(con, "/acessos", "central", "POST", {})["statusCode"] == 404


@pytest.mark.parametrize("metodo", ["GET", "POST"])
def test_o_endereco_inventado_nao_entra_em_nenhuma_resposta(con, metodo):
    """O envio (405), a página que não existe (404), a sessão fechada (303) e o banco fora (503) gravavam o próprio endereço quando ele tinha jeito de nome de página."""
    _pede(con, "/mariadasilva", "central", metodo, {} if metodo == "POST" else None)
    _pede(con, "/mariadasilva/22999", "central", metodo, {} if metodo == "POST" else None)
    caiu = tela.fonte_direta(con)
    boa, caiu._chamar = caiu._chamar, lambda op, a, **mais: (_ for _ in ()).throw(tela.FonteIndisponivel("banco fora"))
    if metodo == "GET":
        with pytest.raises(tela.FonteIndisponivel):
            _pede(con, "/mariadasilva", "central", metodo, fonte=caiu)
    con.execute("UPDATE usuario SET acesso_bloqueado_em = 'x' WHERE id = %s", (_id(con, "central"),))
    _pede(con, "/mariadasilva", "central", metodo, {} if metodo == "POST" else None)
    linhas = _linhas(con)
    assert len(linhas) == (4 if metodo == "GET" else 3) and {l["pagina"] for l in linhas} == {"outra"} and "abriu" not in {l["o_que"] for l in linhas}


def test_toda_pagina_do_sistema_tem_nome_no_registro():
    """Página sem nome aqui viraria "Endereço que não existe" quando falha. A lista das rotas sai do próprio código da tela."""
    fonte = inspect.getsource(tela._tratar)
    rotas = {r for r in re.findall(r'"(/[a-z][a-z-]*)"', fonte)} | set(tela.PAGINAS_DA_COMPRA) - {"/no-ar", "/renovar"}
    sem_nome = {r for r in rotas - {"/no-ar", "/renovar"} if registro.ENDERECOS.get(r, r[1:]) not in registro.PAGINAS}
    assert len(rotas) > 10 and sem_nome == set()


@pytest.mark.parametrize("email, conta", [("comum@teste.invalid", "comum"), (" COMUM@teste.invalid ", "comum"), ("a-minha-senha-no-lugar-errado", None)])
def test_o_que_foi_digitado_na_entrada_nao_passa_pela_fila_da_nuvem(con, email, conta):
    """A gravação do registro vai sem espera, e a nuvem guarda o pedido numa fila. Nele vai só o número da conta, que a função do banco achou na própria entrada."""
    fila, direta = [], tela.fonte_direta(con)
    r = _pede(con, "/entrar", metodo="POST", campos={"email": email, "senha": "senha-errada-1"}, fonte=tela.Fonte(direta._chamar, disparar=lambda op, a: fila.append(a)))
    assert r["statusCode"] == 401 and len(fila) == 1 and "email" not in fila[0]
    assert email.strip().lower() not in json.dumps(fila).lower() and "senha-errada-1" not in json.dumps(fila)
    assert fila[0].get("usuario_id") == (_id(con, conta) if conta else None)
    registro.gravar(con, fila[0])
    assert (_linhas(con)[0]["usuario_id"], _linhas(con)[0]["detalhe"]) == (_id(con, conta) if conta else None, "senha-ou-email-errado")


def test_a_planilha_sai_por_mes_e_o_mes_grande_em_partes(con, monkeypatch):
    """Com um arquivo só, 20 mil linhas chegavam perto dos 6 MB que a nuvem devolve."""
    con.execute("DELETE FROM registro_de_acesso")
    quem = _id(con, "comum")
    for dia, quantas in (("2026-11-30 12:00-03", 2), ("2026-12-01 00:00-03", 5)):
        con.execute("INSERT INTO registro_de_acesso (pedido, quando, prefeitura_id, secretaria_id, usuario_id, o_que, pagina, resposta) SELECT gen_random_uuid(), %s::timestamptz + n * INTERVAL '1 second', "
                    "u.prefeitura_id, u.secretaria_id, u.id, 'abriu', 'compras', 200 FROM usuario u, generate_series(1, %s) n WHERE u.id = %s", (dia, quantas, quem))
    monkeypatch.setattr(registro, "LINHAS_POR_ARQUIVO", 2)
    meses = _pede(con, "/acessos", "central", consulta=f"baixar=meses&pessoa={quem}")["body"]      # a própria visita do central também entra no registro
    assert "Dezembro de 2026, 5 linhas" in meses and "Baixar dezembro de 2026, parte 3 de 3" in meses and "Novembro de 2026, 2 linhas" in meses and "novembro de 2026, parte" not in meses
    partes = [_pede(con, "/acessos", "central", consulta=f"baixar=1&mes=2026-12&parte={n}&pessoa={quem}") for n in (1, 2, 3)]
    assert [p["body"].count("comum") for p in partes] == [2, 2, 1] and "registro-de-acesso-2026-12-parte-3.csv" in partes[2]["headers"]["content-disposition"]
    assert not any("30/11/2026" in p["body"] for p in partes)
    assert _pede(con, "/acessos", "central", consulta="baixar=1&mes=2026-11")["body"].count("30/11/2026") == 2
    assert "Baixar o registro de acesso" in _pede(con, "/acessos", "central", consulta="baixar=1")["body"]      # sem o mês, a página dos meses
    com_filtro = _pede(con, "/acessos", "central", consulta="baixar=meses&de=2026-12-01")["body"]
    sem_linha = _pede(con, "/acessos", "central", consulta="baixar=meses&o_que=saiu")["body"]      # os filtros não acham nada, e a página mostra sozinha o registro inteiro
    assert "Novembro de 2026" not in com_filtro and "não há nenhuma linha. Estas são as planilhas do registro inteiro." in sem_linha
    assert "Novembro de 2026" in sem_linha and "o_que=saiu" not in sem_linha
    assert _pede(con, "/acessos", "comum", consulta="baixar=meses")["statusCode"] == 404


def test_o_arquivo_cheio_cabe_na_resposta_da_nuvem(con):
    """O mês com o arquivo cheio e nomes compridos: a resposta da função do banco e a da tela ficam abaixo de 6 MB."""
    quem = _id(con, "comum")
    con.execute("UPDATE usuario SET nome = %s WHERE id = %s", ("Maria Aparecida da Conceição Vasconcelos de Albuquerque", quem))
    con.execute("UPDATE secretaria SET nome = %s WHERE id = (SELECT secretaria_id FROM usuario WHERE id = %s)", ("Secretaria Municipal de Desenvolvimento Urbano, Habitação e Obras Públicas", quem))
    con.execute("INSERT INTO registro_de_acesso (pedido, quando, prefeitura_id, secretaria_id, usuario_id, endereco, o_que, pagina, detalhe, resposta) SELECT gen_random_uuid(), now() - n * INTERVAL '1 microsecond', "
                "u.prefeitura_id, u.secretaria_id, u.id, '2804:14c:5b72:8a5b:ffff:ffff:ffff:ffff', 'abriu', 'compras-para-escolher', 'termo-de-referencia', 200 FROM usuario u, generate_series(1, %s) n WHERE u.id = %s",
                (registro.LINHAS_POR_ARQUIVO + 5, quem))
    do_banco = compras_banco.executar(con, "registro_de_acesso.ler", {"usuario_id": _id(con, "central"), "tudo": True})
    da_tela = _pede(con, "/acessos", "central", consulta=f"baixar=1&mes={dt.datetime.now(db.FUSO):%Y-%m}")
    assert len(do_banco["linhas"]) == registro.LINHAS_POR_ARQUIVO and da_tela["body"].count("Maria Aparecida") == registro.LINHAS_POR_ARQUIVO
    assert max(len(json.dumps(r)) for r in (do_banco, da_tela)) < 5_500_000
