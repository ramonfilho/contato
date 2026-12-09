"""O registro em runs (contato/registro.py) e as duas Lambdas (contato/lambdas/), em cima do Postgres de teste.

A Lambda banco roda de verdade contra um esquema do Postgres local, pelo db.conectar_restrito. A invocação entre as
duas Lambdas é um cliente falso que chama o handler da banco no mesmo processo, o Parameter Store é um dicionário e a
Anthropic é o servidor local de tests/test_modelo.py. Nenhum teste fala com a AWS nem com a Anthropic."""
import io
import json
import uuid
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from psycopg import sql

from contato import db, modelo, nuvem, registro
from contato.lambdas import banco, porta
from contato.modelo import HAIKU
from tests.test_modelo import CAMINHO_MENSAGENS, CHAVE_FALSA, ApiFalsa, mensagem

FUNCAO_BANCO = "contato-venda-banco"
PORTAO = "/contato/venda/portao_modelo"
CHAVE = "/contato/venda/anthropic"


def campos(**mudar):
    base = {
        "tarefa": "classificar",
        "modelo": HAIKU,
        "uso": {"entrada": 16, "saida": 9, "cache_lidos": 0, "cache_escritos": 949},
        "custo": 0.000124725,
        "lote": False,
        "itens": 1,
        "inicio": db.agora_iso(),
    }
    base.update(mudar)
    return base


class InvocadorLocal:
    """O cliente lambda do boto3, trocado por uma chamada direta ao handler da banco, com o evento passando por JSON."""

    def __init__(self):
        self.eventos = []

    def invoke(self, FunctionName, InvocationType, Payload):
        assert FunctionName == FUNCAO_BANCO
        assert InvocationType == "RequestResponse"
        evento = json.loads(Payload)
        self.eventos.append(evento)
        resposta = banco.handler(evento, None)
        return {"StatusCode": 200, "Payload": io.BytesIO(json.dumps(resposta).encode())}


@pytest.fixture
def url_dona(novo_banco_url):
    """Um esquema já migrado e reivindicado pela venda, como o RDS depois do contato_admin rodar a 0001."""
    url = novo_banco_url()
    db.conectar("venda", url).close()
    return url


@pytest.fixture
def na_banco(url_dona, monkeypatch):
    """O ambiente da Lambda banco: instância, nome da função e a URL na variável que config.segredo lê."""
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", FUNCAO_BANCO)
    monkeypatch.setenv("CONTATO_INSTANCIA", "venda")
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", url_dona)
    banco._conexao = None
    yield url_dona
    if banco._conexao is not None:
        banco._conexao.close()
    banco._conexao = None


# Os privilégios do contato_lambda no RDS (item 6.5 da execução de 10/11/2026): CONNECT no banco, USAGE no esquema,
# SELECT em meta e schema_version, e SELECT, INSERT e UPDATE em runs. Nada mais.
SO_LEITURA_DO_CONTATO_LAMBDA = ("meta", "schema_version")


def url_com_usuario(url, usuario):
    """A mesma URL (host, porta, banco e esquema) com outro usuário e sem senha, como o Postgres de teste aceita."""
    partes = urlsplit(url)
    netloc = f"{usuario}@{partes.hostname}" + (f":{partes.port}" if partes.port else "")
    return urlunsplit(partes._replace(netloc=netloc))


@pytest.fixture
def url_restrita(url_dona):
    """Um usuário com os mesmos privilégios do contato_lambda no esquema do teste, apagado no fim."""
    admin = psycopg.connect(url_dona, autocommit=True)
    esquema = admin.execute("SELECT current_schema()").fetchone()[0]
    papel = f"t_lambda_{uuid.uuid4().hex[:12]}"
    admin.execute(sql.SQL("CREATE ROLE {} LOGIN").format(sql.Identifier(papel)))
    admin.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(esquema), sql.Identifier(papel)))
    for tabela in SO_LEITURA_DO_CONTATO_LAMBDA:
        admin.execute(
            sql.SQL("GRANT SELECT ON {}.{} TO {}").format(
                sql.Identifier(esquema), sql.Identifier(tabela), sql.Identifier(papel)
            )
        )
    admin.execute(
        sql.SQL("GRANT SELECT, INSERT, UPDATE ON {}.runs TO {}").format(sql.Identifier(esquema), sql.Identifier(papel))
    )
    yield url_com_usuario(url_dona, papel)
    admin.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(papel)))
    admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(papel)))
    admin.close()


@pytest.fixture
def na_banco_restrita(url_restrita, monkeypatch):
    """A Lambda banco com o usuário restrito, como no RDS."""
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", FUNCAO_BANCO)
    monkeypatch.setenv("CONTATO_INSTANCIA", "venda")
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", url_restrita)
    banco._conexao = None
    yield url_restrita
    if banco._conexao is not None:
        banco._conexao.close()
    banco._conexao = None


@pytest.fixture
def con(url_dona):
    conexao = db.conectar("venda", url_dona, migrar_ao_abrir=False)
    yield conexao
    conexao.close()


# ---------------------------------------------------------------------------------------------------------
# registro.py


def test_o_registro_direto_grava_le_e_soma_o_gasto_de_hoje(con):
    reg = registro.RegistroDireto(con)
    reg.ping()
    run_id = reg.gravar(**campos())
    linha = reg.ler(run_id)
    assert (linha["job"], linha["estado"], linha["modelo"], linha["lote"]) == ("modelo.classificar", "ok", HAIKU, 0)
    assert (linha["tokens_entrada"], linha["tokens_saida"], linha["tokens_cache_escritos"]) == (16, 9, 949)
    assert linha["custo_usd"] == pytest.approx(0.000124725)
    assert reg.gasto_hoje() == pytest.approx(0.000124725)
    assert reg.ler("f" * 32) is None


def test_a_mesma_linha_nova_gravada_duas_vezes_nao_duplica_o_custo(con):
    reg = registro.RegistroDireto(con)
    run_id = registro.novo_run_id()
    assert reg.gravar(**campos(novo_run_id=run_id)) == run_id
    assert reg.gravar(**campos(novo_run_id=run_id)) == run_id
    assert con.execute("SELECT COUNT(*) AS n FROM runs").fetchone()["n"] == 1


def test_somar_num_job_que_nao_existe_e_recusado(con):
    with pytest.raises(registro.RegistroErro, match="nao existe"):
        registro.RegistroDireto(con).gravar(**campos(run_id="a" * 32))


@pytest.mark.parametrize(
    "mudanca",
    [
        {"tarefa": "Classificar; DROP TABLE runs"},
        {"custo": -1.0},
        {"custo": float("nan")},
        {"custo": True},
        {"lote": 1},
        {"itens": -1},
        {"uso": {"entrada": 1, "saida": 1, "cache_lidos": 0}},
        {"uso": {"entrada": -1, "saida": 1, "cache_lidos": 0, "cache_escritos": 0}},
        {"estado": "rodando"},
        {"run_id": "nao-e-hex"},
        {"run_id": "a" * 32, "novo_run_id": "b" * 32},
        {"sql": "DELETE FROM runs"},
    ],
)
def test_campo_fora_da_regra_e_recusado_antes_do_sql(con, mudanca):
    with pytest.raises(registro.PedidoInvalido):
        registro.RegistroDireto(con).gravar(**campos(**mudanca))
    assert con.execute("SELECT COUNT(*) AS n FROM runs").fetchone()["n"] == 0


def test_o_erro_longo_e_cortado(con):
    reg = registro.RegistroDireto(con)
    run_id = reg.gravar(**campos(estado="falhou", erro="x" * 10_000))
    assert len(reg.ler(run_id)["erro"]) == registro.TAMANHO_MAXIMO_ERRO


# ---------------------------------------------------------------------------------------------------------
# A Lambda banco


def test_o_catalogo_mostra_as_tabelas_e_visoes_das_migracoes_e_o_endereco(na_banco):
    r = banco.handler({"op": "catalogo"}, None)
    assert r["ok"] is True, r
    assert r["resultado"]["tabelas_das_migracoes"] == "20 de 20"  # a 20ª é a conferencia_de_prorrogacao, da migração 0009
    assert r["resultado"]["visoes_das_migracoes"] == "4 de 4"
    assert r["resultado"]["faltam"] == []
    assert r["resultado"]["versao_esquema"] == len(db.listar_migracoes())
    # O esperado é o endereço que o servidor vê numa conexão do próprio teste: 127.0.0.1 no Postgres local do Mac e o
    # gateway da rede do Docker (172.18.0.1) no serviço postgres da CI.
    teste = db.abrir(na_banco)
    try:
        visto_pelo_servidor = teste.execute("SELECT inet_client_addr() AS cliente").fetchone()["cliente"]
    finally:
        teste.close()
    assert visto_pelo_servidor is not None  # conexão por socket local não tem endereço, e o teste ficaria sem prova
    assert r["resultado"]["endereco_cliente"] == str(visto_pelo_servidor)


def test_o_usuario_restrito_ve_as_16_tabelas_no_catalogo_sem_ler_as_outras(na_banco_restrita):
    """O caso do RDS em 10/11/2026: pelo information_schema o contato_lambda via 1 de 15 tabelas e 0 de 4 visões."""
    restrita = db.abrir(na_banco_restrita)
    try:
        escondidas = restrita.execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_schema = current_schema()"
        ).fetchone()[0]
        assert escondidas == 3  # meta, runs e schema_version: o teste reproduz o usuário do RDS
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            restrita.execute("SELECT count(*) FROM mensagem").fetchone()
    finally:
        restrita.close()
    r = banco.handler({"op": "catalogo"}, None)
    assert r["ok"] is True, r
    assert r["resultado"]["tabelas_das_migracoes"] == "20 de 20"  # a 20ª é a conferencia_de_prorrogacao, da migração 0009
    assert r["resultado"]["visoes_das_migracoes"] == "4 de 4"
    assert r["resultado"]["faltam"] == []


def test_o_batimento_grava_uma_linha_do_job_vazio_que_a_visao_heartbeat_le(na_banco_restrita, url_dona):
    r = banco.handler({"op": "batimento"}, None)
    assert r["ok"] is True, r
    assert r["resultado"]["gravado"] is True and r["resultado"]["job"] == "vazio"
    dona = db.abrir(url_dona)
    try:
        linha = dona.execute(
            "SELECT job, estado, itens, modelo, custo_usd, inicio, fim FROM runs WHERE run_id = %s",
            (r["resultado"]["run_id"],),
        ).fetchone()
        batida = dona.execute("SELECT ultima_ok, falhas_seguidas FROM heartbeat WHERE job = 'vazio'").fetchone()
    finally:
        dona.close()
    assert (linha["job"], linha["estado"], linha["itens"], linha["modelo"], linha["custo_usd"]) == (
        "vazio", "ok", 0, None, 0
    )
    assert linha["inicio"] == linha["fim"] == r["resultado"]["hora"]
    assert batida["ultima_ok"] == r["resultado"]["hora"] and batida["falhas_seguidas"] == 0


def test_com_a_instancia_pausada_o_batimento_nao_grava(na_banco_restrita, url_dona):
    dona = db.abrir(url_dona)
    db.pausar(dona, "teste")
    dona.close()
    r = banco.handler({"op": "batimento"}, None)
    assert r["ok"] is True, r
    assert r["resultado"] == {"gravado": False, "pausado": "teste", "run_id": None}
    assert runs_do_banco(url_dona) == []


def test_as_operacoes_de_runs_pela_lambda_banco(na_banco):
    assert banco.handler({"op": "ping"}, None) == {"ok": True, "op": "ping", "resultado": "pong"}
    gravado = banco.handler({"op": "runs.gravar", **campos()}, None)
    assert gravado["ok"] is True
    lido = banco.handler({"op": "runs.ler", "run_id": gravado["resultado"]}, None)
    assert lido["resultado"]["custo_usd"] == pytest.approx(0.000124725)
    assert banco.handler({"op": "runs.gasto_hoje"}, None)["resultado"] == pytest.approx(0.000124725)


@pytest.mark.parametrize(
    "evento",
    [
        {"op": "sql", "sql": "SELECT 1"},
        {"op": "runs.apagar", "run_id": "a" * 32},
        {"sql": "SELECT 1"},
        {"op": "ping", "sql": "DROP TABLE runs"},
        {"op": "runs.ler", "run_id": "a" * 32, "where": "1=1"},
        {"op": "runs.gravar", **campos(), "sql": "x"},
        {"op": "batimento", "job": "outro"},
        ["op", "ping"],
        "ping",
    ],
)
def test_a_lista_e_fechada_e_nao_existe_sql_livre(na_banco, evento):
    r = banco.handler(evento, None)
    assert r["ok"] is False
    assert runs_do_banco(na_banco) == []


def test_a_banco_nao_abre_banco_sem_dona_nem_migra(novo_banco_url, monkeypatch):
    url = novo_banco_url()
    monkeypatch.setenv("CONTATO_INSTANCIA", "venda")
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", url)
    banco._conexao = None
    r = banco.handler({"op": "ping"}, None)
    assert r["ok"] is False and "dona" in r["erro"]
    vazio = db.abrir(url)
    assert db.tabelas(vazio) == []  # nem bootstrap, nem migração
    vazio.close()


def test_a_banco_recusa_o_banco_do_partido(novo_banco_url, monkeypatch):
    url = novo_banco_url()
    db.conectar("partido", url).close()
    monkeypatch.setenv("CONTATO_INSTANCIA", "venda")
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", url)
    banco._conexao = None
    r = banco.handler({"op": "ping"}, None)
    assert r["ok"] is False and "BancoErrado" in r["erro"]


def test_a_banco_sem_instancia_recusa(monkeypatch):
    monkeypatch.delenv("CONTATO_INSTANCIA", raising=False)
    assert banco.handler({"op": "ping"}, None)["ok"] is False


SENHA_FALSA = "teste-123-nao-vale"


def test_a_resposta_de_erro_nao_traz_a_senha_da_url(monkeypatch):
    monkeypatch.setenv("CONTATO_INSTANCIA", "venda")
    # A URL é montada em pedaços para o grep de segredo da CI não confundir a senha falsa com uma de verdade.
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", "postgresql://contato_lambda:" + SENHA_FALSA + "@127.0.0.1:1/venda")
    banco._conexao = None
    r = banco.handler({"op": "ping"}, None)
    assert r["ok"] is False
    assert SENHA_FALSA not in json.dumps(r)


def test_a_conexao_e_reaproveitada_entre_execucoes(na_banco):
    banco.handler({"op": "ping"}, None)
    primeira = banco._conexao
    banco.handler({"op": "ping"}, None)
    assert banco._conexao is primeira
    primeira.close()
    assert banco.handler({"op": "ping"}, None)["ok"] is True
    assert banco._conexao is not primeira


def test_o_registro_pela_lambda_fala_com_a_banco(na_banco):
    invocador = InvocadorLocal()
    reg = registro.RegistroLambda(FUNCAO_BANCO, api=invocador)
    reg.ping()
    run_id = reg.gravar(**campos())
    assert reg.ler(run_id)["job"] == "modelo.classificar"
    assert reg.gasto_hoje() == pytest.approx(0.000124725)
    assert [e["op"] for e in invocador.eventos] == ["ping", "runs.gravar", "runs.ler", "runs.gasto_hoje"]


def test_o_registro_pela_lambda_recusa_antes_de_invocar(na_banco):
    invocador = InvocadorLocal()
    with pytest.raises(registro.PedidoInvalido):
        registro.RegistroLambda(FUNCAO_BANCO, api=invocador).gravar(**campos(custo=-1))
    assert invocador.eventos == []


def test_resposta_recusada_da_banco_vira_registro_erro():
    class Recusa:
        def invoke(self, **kwargs):
            return {"StatusCode": 200, "Payload": io.BytesIO(b'{"ok": false, "erro": "BancoErrado: x"}')}

    with pytest.raises(registro.RegistroErro, match="BancoErrado"):
        registro.RegistroLambda(FUNCAO_BANCO, api=Recusa()).ping()


# ---------------------------------------------------------------------------------------------------------
# A Lambda porta, de ponta a ponta: porta, portão, Anthropic simulada, registro pela Lambda banco e o Postgres.


@pytest.fixture
def api():
    falsa = ApiFalsa()
    yield falsa
    falsa.fechar()


@pytest.fixture
def na_porta(na_banco, api, monkeypatch):
    """O ambiente da porta: na Lambda, sem acesso ao banco (db.conectar explode), com o Parameter Store num dicionário."""
    parametros = {PORTAO: "liberado", CHAVE: CHAVE_FALSA}
    lidos = []

    def ler(nome, *, decifrar=False, ssm=None):
        lidos.append((nome, decifrar))
        if nome not in parametros:
            raise nuvem.NuvemErro(f"parametro {nome} nao lido: ParameterNotFound")
        return parametros[nome]

    def sem_banco(*args, **kwargs):
        raise AssertionError("a porta fica fora da VPC e nunca abre o banco")

    invocador = InvocadorLocal()
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "contato-venda-porta")
    monkeypatch.setenv("CONTATO_FUNCAO_BANCO", FUNCAO_BANCO)
    monkeypatch.delenv("CONTATO_VENDA_ANTHROPIC", raising=False)
    monkeypatch.setattr(nuvem, "ler_parametro", ler)
    monkeypatch.setattr(porta, "novo_registro", lambda funcao: registro.RegistroLambda(funcao, api=invocador))
    monkeypatch.setattr(modelo, "URL_API", api.url)
    monkeypatch.setattr(db, "conectar", sem_banco)
    return {"parametros": parametros, "lidos": lidos, "invocador": invocador, "url": na_banco}


def runs_do_banco(url):
    con = db.abrir(url)
    try:
        return con.execute("SELECT job, custo_usd FROM runs").fetchall()
    finally:
        con.close()


def test_a_prova_pela_porta_grava_em_runs_pela_banco_e_le_de_volta(na_porta, api):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(entrada=16, saida=9, em5m=949))
    r = porta.handler({"op": "provar"}, None)
    assert r["ok"] is True, r
    relatorio = r["resultado"]
    assert relatorio["texto"] == "pede_orcamento"
    assert relatorio["custo_usd"] == pytest.approx(0.000124725)
    assert relatorio["abaixo_de_1_centavo"] is True
    assert relatorio["linha_em_runs"]["custo_usd"] == pytest.approx(relatorio["custo_usd"])
    assert relatorio["linha_em_runs"]["job"] == "modelo.classificar"
    assert [e["op"] for e in na_porta["invocador"].eventos] == ["ping", "runs.gravar", "runs.ler"]
    assert api.pedidos[0]["cabecalhos"]["authorization"] == f"Bearer {CHAVE_FALSA}"
    assert (CHAVE, True) in na_porta["lidos"] and (PORTAO, False) in na_porta["lidos"]
    assert CHAVE_FALSA not in json.dumps(r)
    assert len(runs_do_banco(na_porta["url"])) == 1


def test_com_o_portao_parado_a_porta_devolve_limite_barrou_e_runs_nao_ganha_linha(na_porta, api):
    na_porta["parametros"][PORTAO] = "parado"
    r = porta.handler({"op": "provar"}, None)
    assert r["ok"] is False
    assert r["erro"].startswith("LimiteBarrou")
    assert api.pedidos == []
    assert runs_do_banco(na_porta["url"]) == []


def test_sem_o_parametro_do_portao_a_porta_fecha(na_porta, api):
    del na_porta["parametros"][PORTAO]
    r = porta.handler({"op": "provar"}, None)
    assert r["erro"].startswith("LimiteBarrou")
    assert api.pedidos == []


def test_com_a_banco_fora_do_ar_a_chamada_nao_sai(na_porta, api, monkeypatch):
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", "postgresql://127.0.0.1:1/venda")
    banco._conexao = None
    r = porta.handler({"op": "provar"}, None)
    assert r["ok"] is False and "RegistroErro" in r["erro"]
    assert api.pedidos == []


def test_se_a_gravacao_cai_depois_da_chamada_os_tokens_saem_no_log(na_porta, api, monkeypatch, capsys):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(entrada=16, saida=9, em5m=949))

    class GravaNada(registro.RegistroLambda):
        def gravar(self, **campos):
            raise registro.RegistroErro("runs.gravar: tempo esgotado")

    monkeypatch.setattr(porta, "novo_registro", lambda funcao: GravaNada(funcao, api=na_porta["invocador"]))
    r = porta.handler({"op": "provar"}, None)
    assert r["ok"] is False and r["erro"].startswith("RegistroFalhou")
    linhas = [linha for linha in capsys.readouterr().err.splitlines() if linha.startswith("REGISTRO_PENDENTE ")]
    pendente = json.loads(linhas[0].removeprefix("REGISTRO_PENDENTE "))
    assert pendente["uso"] == {"entrada": 16, "saida": 9, "cache_lidos": 0, "cache_escritos": 949}
    assert pendente["custo"] == pytest.approx(0.000124725)
    assert len(pendente["novo_run_id"]) == 32
    assert CHAVE_FALSA not in linhas[0]


@pytest.mark.parametrize("evento", [{"op": "classificar"}, {"op": "provar", "texto": "outro"}, {}, None])
def test_a_porta_so_tem_a_operacao_provar(na_porta, api, evento):
    r = porta.handler(evento, None)
    assert r["ok"] is False
    assert api.pedidos == []


def test_a_porta_sem_a_funcao_banco_nao_chama(na_porta, api, monkeypatch):
    monkeypatch.delenv("CONTATO_FUNCAO_BANCO")
    r = porta.handler({"op": "provar"}, None)
    assert r["ok"] is False and "CONTATO_FUNCAO_BANCO" in r["erro"]
    assert api.pedidos == []


# ---------------------------------------------------------------------------------------------------------
# A compra do laço do PNCP (migração 0003, operação compras.gravar)


def compra_do_laco(n, **mudar):
    base = {
        "numero_controle": f"{n:014d}-1-000001/2026",
        "cnpj_orgao": f"{n:014d}",
        "orgao": f"MUNICIPIO {n}",
        "uf": "MG",
        "ibge": "3106200",
        "municipio": "Exemplópolis",
        "modalidade": 8,
        "modo_disputa": "Dispensa Com Disputa",
        "objeto": f"objeto {n}",
        "valor_estimado": 48000.0,
        "publicada_em": "2026-11-16T10:12:31-03:00",
        "abre_em": None,
        "encerra_em": "2026-11-20T08:00:00-03:00",
        "link_origem": None,
    }
    base.update(mudar)
    return base


def compras_do_banco(url):
    con = db.abrir(url)
    try:
        return con.execute("SELECT * FROM compra ORDER BY numero_controle").fetchall()
    finally:
        con.close()


def test_compras_gravar_grava_e_a_segunda_leitura_so_atualiza(na_banco):
    r = banco.handler({"op": "compras.gravar", "compras": [compra_do_laco(1), compra_do_laco(2)]}, None)
    assert r == {"ok": True, "op": "compras.gravar", "resultado": {"gravadas": 2}}
    antes = {linha["numero_controle"]: linha for linha in compras_do_banco(na_banco)}
    assert antes[compra_do_laco(1)["numero_controle"]]["encerra_em"] == "2026-11-20T08:00:00-03:00"
    r = banco.handler({"op": "compras.gravar", "compras": [compra_do_laco(1, objeto="objeto alterado")]}, None)
    assert r["ok"] is True and r["resultado"] == {"gravadas": 1}
    depois = {linha["numero_controle"]: linha for linha in compras_do_banco(na_banco)}
    assert len(depois) == 2
    uma = depois[compra_do_laco(1)["numero_controle"]]
    assert uma["objeto"] == "objeto alterado"
    assert uma["lido_em"] == antes[compra_do_laco(1)["numero_controle"]]["lido_em"]  # a primeira leitura fica


@pytest.mark.parametrize("compras", [
    [compra_do_laco(1), {**compra_do_laco(2), "sql": "DROP TABLE compra"}],
    [compra_do_laco(1), compra_do_laco(2, numero_controle="")],
    [compra_do_laco(1), compra_do_laco(2, modalidade="8")],
    [compra_do_laco(1), compra_do_laco(2, publicada_em="2026-11-16T10:12:31")],  # hora sem fuso: o CHECK recusa
    "não é lista",
])
def test_compras_gravar_recusa_a_lista_inteira_com_uma_compra_fora_da_regra(na_banco, compras):
    r = banco.handler({"op": "compras.gravar", "compras": compras}, None)
    assert r["ok"] is False and r["op"] == "compras.gravar"
    assert compras_do_banco(na_banco) == []


def test_compras_gravar_recusa_campo_a_mais_no_evento(na_banco):
    r = banco.handler({"op": "compras.gravar", "compras": [], "outro": 1}, None)
    assert r["ok"] is False and "so o campo compras" in r["erro"]


def test_o_usuario_restrito_grava_compra_com_as_permissoes_da_carga(na_banco_restrita, url_dona):
    from carga_mapa import permissoes

    papel = urlsplit(na_banco_restrita).username
    admin = psycopg.connect(url_dona, autocommit=True)
    esquema = admin.execute("SELECT current_schema()").fetchone()[0]
    derivado = f"{esquema}_derivado"
    try:
        assert "SELECT, INSERT, UPDATE em " + esquema + ".compra" in permissoes.aplicar(admin, papel, esquema, derivado)
        r = banco.handler({"op": "compras.gravar", "compras": [compra_do_laco(7)]}, None)
        assert r["ok"] is True, r
    finally:
        admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(derivado)))
        admin.close()
    assert [linha["numero_controle"] for linha in compras_do_banco(url_dona)] == [compra_do_laco(7)["numero_controle"]]


def test_o_laco_grava_pela_lambda_banco_em_lotes_de_100(na_banco):
    """O caminho inteiro do laço até o banco: carga_mapa.compra.GravadorLambda chama o handler da banco pelo
    InvocadorLocal, com o pedido passando por JSON, como o boto3 faz na nuvem."""
    from carga_mapa import compra as compra_laco

    itens = [
        {
            "numeroControlePNCP": f"{n:014d}-1-000001/2026",
            "dataPublicacaoPncp": "2026-11-16T10:12:31",
            "dataEncerramentoProposta": "2026-11-20T08:00:00" if n % 2 else None,
            "objetoCompra": f"objeto {n}",
            "modalidadeId": 8,
            "valorTotalEstimado": 1000 + n,
            "orgaoEntidade": {"cnpj": f"{n:014d}", "razaoSocial": f"MUNICIPIO {n}"},
            "unidadeOrgao": {"ufSigla": "MG", "codigoIbge": "3106200", "municipioNome": "Exemplópolis"},
        }
        for n in range(150)
    ]
    invocador = InvocadorLocal()
    gravadas = compra_laco.GravadorLambda(invocador, FUNCAO_BANCO).gravar(
        compra_laco.linhas(itens, "dataPublicacaoPncp")
    )
    assert gravadas == 150
    assert [len(e["compras"]) for e in invocador.eventos] == [100, 50]
    linhas = compras_do_banco(na_banco)
    assert len(linhas) == 150
    assert linhas[1]["publicada_em"] == "2026-11-16T10:12:31-03:00"
    assert linhas[1]["encerra_em"] == "2026-11-20T08:00:00-03:00" and linhas[0]["encerra_em"] is None
    assert linhas[1]["valor_estimado"] == 1001


def test_o_laco_para_quando_a_lambda_banco_nao_grava(na_banco):
    from carga_mapa import compra as compra_laco

    with pytest.raises(compra_laco.CompraNaoGravada, match="campos desconhecidos"):
        compra_laco.GravadorLambda(InvocadorLocal(), FUNCAO_BANCO).gravar([{**compra_do_laco(1), "x": 1}])
