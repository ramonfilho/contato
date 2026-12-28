"""A velocidade da tela do piloto de compras (20/12/2026): a partida sem o psycopg, a chamada à função do banco sem o boto3, a cascata
guardada em memória, o login numa chamada só e os arquivos fixos com cache de um ano.
O que se mediu antes: o login levava de 5 a 7 s na tela (o boto3 importado e iniciado numa função de 256 MB) e cada página chamava
o banco uma vez só para ler a cascata. Os usuários e as senhas são fictícios."""
import datetime as dt
import json
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from contato import acesso_do_piloto as acesso
from contato import nuvem, tela_visual
from contato import tela_do_piloto as tela
from contato.lambdas import EventoInvalido, compras_banco
from tests.test_tela_do_piloto import (  # noqa: F401 - as fixtures (con, fonte) e os ajudantes da suíte da tela
    BASE, CHAVE_CENTRAL, CHAVE_SAUDE, SEGREDO, con, entrar, fonte, pedido, tratar,
)
from tests.vizinhos import TempoDoModulo

RAIZ = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------------------------------------
# A assinatura da chamada leve.

def test_a_assinatura_confere_com_o_exemplo_da_documentacao_da_aws():
    """O exemplo ListUsers do IAM da documentação do Signature V4 (chave de mentira da própria AWS), conferido byte a byte."""
    cab = nuvem._assinar("AKIDEXAMPLE", "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY", None, "us-east-1", "iam.amazonaws.com", "/", b"",
                         dt.datetime(2015, 8, 30, 12, 36, 0, tzinfo=dt.timezone.utc),
                         {"content-type": "application/x-www-form-urlencoded; charset=utf-8"},
                         servico="iam", metodo="GET", consulta="Action=ListUsers&Version=2010-05-08")
    assert cab["authorization"] == (
        "AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/20150830/us-east-1/iam/aws4_request, SignedHeaders=content-type;host;x-amz-date, "
        "Signature=5d672d79c15b13162d9279b0855cfba6789a8edb4c82c400e06b5924a6f2b5d7")
    assert cab["x-amz-date"] == "20150830T123600Z"


def test_o_token_da_sessao_entra_nos_cabecalhos_assinados():
    cab = nuvem._assinar("A", "S", "tok", "us-east-1", "lambda.us-east-1.amazonaws.com", "/x", b"{}",
                         dt.datetime(2026, 12, 20, tzinfo=dt.timezone.utc))
    assert cab["x-amz-security-token"] == "tok" and "x-amz-security-token" in cab["authorization"]


# ---------------------------------------------------------------------------------------------------------
# A chamada leve à API da Lambda.

class _Resposta:
    def __init__(self, status=200, corpo=b"", cabecalhos=None):
        self.status, self._corpo, self._cab = status, corpo, cabecalhos or {}

    def read(self):
        return self._corpo

    def getheader(self, nome, padrao=None):
        return self._cab.get(nome.lower(), padrao)


class _Conexao:
    def __init__(self, resposta):
        self.resposta, self.pedidos, self.esperas = resposta, [], []
        self.sock = self

    def settimeout(self, segundos):
        self.esperas.append(segundos)

    def request(self, metodo, caminho, body=None, headers=None):
        self.pedidos.append((metodo, caminho, body, headers))

    def getresponse(self):
        return self.resposta

    def close(self):
        pass


@pytest.fixture
def na_lambda(monkeypatch):
    for nome, valor in (("AWS_LAMBDA_FUNCTION_NAME", "carga-mapa-compras-tela"), ("AWS_ACCESS_KEY_ID", "AKIATESTE"),
                        ("AWS_SECRET_ACCESS_KEY", "segredo-de-teste"), ("AWS_SESSION_TOKEN", "token-de-teste"), ("AWS_REGION", "us-east-1")):
        monkeypatch.setenv(nome, valor)
    monkeypatch.setattr(nuvem, "_leve_desligado", False)
    monkeypatch.setattr(nuvem, "_conexoes", {})


def _com_resposta(monkeypatch, resposta):
    con_falsa = _Conexao(resposta)
    monkeypatch.setattr(nuvem, "_conexao_viva", lambda host: con_falsa)
    return con_falsa


def test_dentro_da_lambda_a_chamada_vai_pela_api_sem_o_boto3(na_lambda, monkeypatch):
    con_falsa = _com_resposta(monkeypatch, _Resposta(200, json.dumps({"ok": True}).encode()))
    monkeypatch.setattr(nuvem, "cliente", lambda *a, **k: pytest.fail("o boto3 não pode ser iniciado"))
    assert nuvem.invocar("carga-mapa-compras-banco", {"op": "ping"}) == {"ok": True}
    metodo, caminho, corpo, cab = con_falsa.pedidos[0]
    assert (metodo, caminho) == ("POST", "/2015-03-31/functions/carga-mapa-compras-banco/invocations")
    assert json.loads(corpo) == {"op": "ping"}
    assert cab["x-amz-invocation-type"] == "RequestResponse" and cab["x-amz-security-token"] == "token-de-teste"
    assert "segredo-de-teste" not in json.dumps(cab)


def test_cada_chamada_diz_quanto_espera_a_resposta(na_lambda, monkeypatch):
    con = _com_resposta(monkeypatch, _Resposta(200, b'{"ok": true}'))
    nuvem.invocar("f", {}, leitura_s=8)
    nuvem.invocar("f", {})  # a mesma conexão volta à espera de sempre
    assert con.esperas == [8, nuvem.TEMPO_LEITURA_S]


def test_a_chave_do_parametro_e_lida_sem_o_boto3(na_lambda, monkeypatch):
    """A cópia nova da tela lia a chave da Anthropic pelo boto3 antes da primeira pergunta ao modelo."""
    con_falsa = _com_resposta(monkeypatch, _Resposta(200, json.dumps({"Parameter": {"Value": "valor-de-teste"}}).encode()))
    monkeypatch.setattr(nuvem, "cliente", lambda *a, **k: pytest.fail("o boto3 não pode ser iniciado"))
    assert nuvem.ler_parametro("/contato/x/chave", decifrar=True) == "valor-de-teste"
    metodo, caminho, corpo, cab = con_falsa.pedidos[0]
    assert (metodo, caminho, json.loads(corpo)) == ("POST", "/", {"Name": "/contato/x/chave", "WithDecryption": True})
    assert cab["x-amz-target"] == "AmazonSSM.GetParameter" and "/us-east-1/ssm/aws4_request" in cab["authorization"]
    assert cab["content-type"] == "application/x-amz-json-1.1" and "x-amz-target" in cab["authorization"]


@pytest.mark.parametrize("resposta", [_Resposta(400, b'{"__type": "AccessDeniedException"}'), _Resposta(200, b"nao e json"), _Resposta(500, b"")])
def test_a_leitura_leve_que_falha_cai_no_boto3(na_lambda, monkeypatch, resposta):
    _com_resposta(monkeypatch, resposta)

    class Ssm:
        def get_parameter(self, Name, WithDecryption):  # noqa: N803 - os nomes do boto3
            return {"Parameter": {"Value": f"{Name} {WithDecryption}"}}
    monkeypatch.setattr(nuvem, "cliente", lambda servico: Ssm())
    assert nuvem.ler_parametro("/a", decifrar=True) == "/a True"


def test_disparar_pede_a_execucao_e_nao_espera_o_resultado(na_lambda, monkeypatch):
    con_falsa = _com_resposta(monkeypatch, _Resposta(202, b""))
    monkeypatch.setattr(nuvem, "cliente", lambda *a, **k: pytest.fail("o boto3 não pode ser iniciado"))
    assert nuvem.disparar("f", {"op": "x"}) is None
    assert con_falsa.pedidos[0][3]["x-amz-invocation-type"] == "Event" and json.loads(con_falsa.pedidos[0][2]) == {"op": "x"}
    _com_resposta(monkeypatch, _Resposta(500, b"x"))
    with pytest.raises(nuvem.NuvemErro, match="HTTP 500"):
        nuvem.disparar("f", {})


def test_erro_da_funcao_vira_nuvemerro_com_o_tipo_e_a_mensagem(na_lambda, monkeypatch):
    _com_resposta(monkeypatch, _Resposta(200, b'{"errorType": "KeyError", "errorMessage": "faltou"}', {"x-amz-function-error": "Unhandled"}))
    with pytest.raises(nuvem.NuvemErro, match="KeyError: faltou"):
        nuvem.invocar("f", {})


def test_resposta_5xx_vira_nuvemerro_e_nao_cai_no_boto3(na_lambda, monkeypatch):
    _com_resposta(monkeypatch, _Resposta(502, b"x"))
    monkeypatch.setattr(nuvem, "cliente", lambda *a, **k: pytest.fail("repetir pelo boto3 poderia gravar duas vezes"))
    with pytest.raises(nuvem.NuvemErro, match="HTTP 502"):
        nuvem.invocar("f", {})


def test_assinatura_recusada_cai_no_boto3_e_desliga_o_caminho_leve(na_lambda, monkeypatch):
    chamadas = []

    class Api:
        def invoke(self, **k):
            chamadas.append(k)

            class Corpo:
                def read(self):
                    return b'{"ok": true}'
            return {"Payload": Corpo()}

    _com_resposta(monkeypatch, _Resposta(403, b'{"Message": "assinatura"}'))
    monkeypatch.setattr(nuvem, "cliente", lambda *a, **k: Api())
    assert nuvem.invocar("f", {"op": "ping"}) == {"ok": True}
    assert len(chamadas) == 1 and nuvem._leve_desligado is True
    monkeypatch.setattr(nuvem, "_conexao_viva", lambda host: pytest.fail("depois da recusa só o boto3"))
    assert nuvem.invocar("f", {"op": "ping"}) == {"ok": True}


def test_falha_de_rede_vira_nuvemerro(na_lambda, monkeypatch):
    class Quebrada(_Conexao):
        def request(self, *a, **k):
            raise ConnectionResetError("caiu")

    monkeypatch.setattr(nuvem, "_conexao_viva", lambda host: Quebrada(None))
    with pytest.raises(nuvem.NuvemErro, match="ConnectionResetError"):
        nuvem.invocar("f", {})


def test_fora_da_lambda_ou_com_api_o_caminho_continua_o_do_boto3(monkeypatch):
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    monkeypatch.setattr(nuvem, "_conexao_viva", lambda host: pytest.fail("fora da Lambda não há chamada leve"))

    class Api:
        def invoke(self, **k):
            class Corpo:
                def read(self):
                    return b"[1]"
            return {"Payload": Corpo()}

    assert nuvem.invocar("f", {}, api=Api()) == [1]


def test_nome_de_funcao_fora_do_padrao_vai_pelo_boto3(na_lambda, monkeypatch):
    monkeypatch.setattr(nuvem, "_conexao_viva", lambda host: pytest.fail("o nome estranho não vai na URL"))
    assert nuvem._invocar_leve("../outra:funcao", b"{}") is None


class _ConexaoLocal:
    """No lugar da HTTPSConnection: um par de sockets, com a ponta do servidor à mão do teste."""

    def __init__(self, *a, **k):
        self.sock, self.ponta, self.parada_desde = None, None, time.time()

    def connect(self):
        self.sock, self.ponta = socket.socketpair()

    def close(self):
        self.sock = None


@pytest.fixture
def conexoes_locais(monkeypatch):
    monkeypatch.setattr(nuvem.http.client, "HTTPSConnection", _ConexaoLocal)
    monkeypatch.setattr(nuvem, "_contexto_tls", lambda: None)
    monkeypatch.setattr(nuvem, "_conexoes", {})


def test_a_conexao_boa_volta_para_a_reserva_e_a_que_caiu_e_descartada_antes_do_uso(conexoes_locais):
    with nuvem.conexao("h") as primeira:
        pass
    with nuvem.conexao("h") as segunda:
        assert segunda is primeira and nuvem._conexoes["h"] == []      # sem sinal de fechamento, a mesma conexão é reaproveitada
    primeira.ponta.close()                                             # o servidor fechou: o socket fica legível (fim de arquivo) sem pedido nenhum
    with nuvem.conexao("h") as terceira:
        assert terceira is not primeira
    terceira.parada_desde -= nuvem.PARADA_NO_MAXIMO_S + 1              # parada demais: pode ter caído sem aviso enquanto a função estava congelada
    with nuvem.conexao("h") as quarta:
        assert quarta is not terceira


def test_cada_pedido_ao_mesmo_tempo_tem_a_propria_conexao_e_a_que_falhou_nao_volta(conexoes_locais):
    with nuvem.conexao("h") as uma, nuvem.conexao("h") as outra:
        assert uma is not outra
    assert len(nuvem._conexoes["h"]) == 2
    with pytest.raises(TimeoutError), nuvem.conexao("h"):
        raise TimeoutError("a resposta não veio")
    assert len(nuvem._conexoes["h"]) == 1
    with nuvem.conexao("h") as fechada:
        fechada.close()                                                # o servidor mandou fechar
    assert nuvem._conexoes["h"] == []
    nuvem.abrir_antes("h", 3)
    assert len(nuvem._conexoes["h"]) == 3 and len({id(c) for c in nuvem._conexoes["h"]}) == 3
    nuvem.abrir_antes("h", 6)
    assert len(nuvem._conexoes["h"]) == nuvem.PARADAS_POR_HOST


# ---------------------------------------------------------------------------------------------------------
# A partida a frio.

def test_a_tela_nao_importa_o_psycopg_na_partida():
    """Medido: a partida a frio da tela foi de 150 ms para 450 a 650 ms quando ela passou a importar o chamadas_de_ia, que traz o
    psycopg. A tela só abre o banco pela função do banco, e o psycopg não pode voltar para a partida dela."""
    codigo = (f"import sys; sys.path.insert(0, {str(RAIZ)!r}); import contato.tela_do_piloto as t; "
              "sys.exit(1 if any(m.split('.')[0] in ('psycopg', 'boto3', 'botocore') for m in sys.modules) else 0)")
    r = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


# ---------------------------------------------------------------------------------------------------------
# A cascata guardada e o login numa chamada só.

class Contador:
    """A função do banco de teste, contando quantas chamadas cada operação recebeu."""

    def __init__(self, con):
        self.con, self.chamadas = con, []

    def __call__(self, op, argumentos):
        self.chamadas.append(op)
        return compras_banco.executar(self.con, op, argumentos)


def _relogio():
    agora = [1000.0]

    def passar(segundos=0.0):
        agora[0] += segundos
        return agora[0]
    return passar


def test_login_e_pagina_inicial_chamam_o_banco_uma_vez_so(con, monkeypatch):
    monkeypatch.setattr(tela, "time", TempoDoModulo(time=lambda parado=time.time(): parado))      # a página diz os segundos que faltam da sessão, e a comparação do fim é byte a byte
    contador = Contador(con)
    guardada = tela.Fonte(contador, 60)
    r, sessao = entrar(guardada, "central@teste.invalid", CHAVE_CENTRAL)
    assert r["statusCode"] == 303 and contador.chamadas == ["acesso.entrar"]
    inicio = tratar(guardada, "/", sessao=sessao)
    assert inicio["statusCode"] == 200 and contador.chamadas == ["acesso.entrar", "compra.listar"]  # a cascata veio junto do login, e só a lista de processos vai ao banco
    tratar(guardada, "/", sessao=sessao)
    assert contador.chamadas == ["acesso.entrar", "compra.listar", "compra.listar"]  # a lista de processos nunca fica guardada: um processo novo aparece na hora
    sem_guarda = tratar(tela.fonte_direta(con), "/", sessao=sessao)
    sem_relogio = lambda corpo: re.sub(r'sessao="\d+"', "", corpo)  # os segundos que faltam para a sessão acabar mudam entre as duas chamadas
    assert sem_relogio(inicio["body"]) == sem_relogio(sem_guarda["body"])  # a mesma página, byte a byte, do caminho antigo


def test_a_cascata_vale_ate_o_prazo_e_depois_o_banco_e_chamado_de_novo(con):
    contador, agora = Contador(con), _relogio()
    guardada = tela.Fonte(contador, 60, relogio=agora)
    _, sessao = entrar(guardada, "saude@teste.invalid", CHAVE_SAUDE)
    tratar(guardada, "/", sessao=sessao)
    agora(59)
    tratar(guardada, "/", sessao=sessao)
    assert contador.chamadas == ["acesso.entrar", "compra.listar", "compra.listar"]
    agora(2)
    tratar(guardada, "/", sessao=sessao)
    tratar(guardada, "/", sessao=sessao)
    assert contador.chamadas == ["acesso.entrar", "compra.listar", "compra.listar", "acesso.cascata", "compra.listar", "compra.listar"]  # uma busca da cascata, e a seguinte já vem da memória


def test_cada_usuario_tem_a_sua_cascata_guardada(con):
    contador = Contador(con)
    guardada = tela.Fonte(contador, 60)
    _, central = entrar(guardada, "central@teste.invalid", CHAVE_CENTRAL)
    _, saude = entrar(guardada, "saude@teste.invalid", CHAVE_SAUDE)
    assert "Saude de teste" not in tratar(guardada, "/", sessao=central)["body"]
    corpo = tratar(guardada, "/", sessao=saude)["body"]
    assert "Saude de teste" in corpo and contador.chamadas == ["acesso.entrar", "acesso.entrar", "compra.listar", "compra.listar"]


def test_sair_e_esquecer_descartam_a_cascata_guardada(con):
    contador = Contador(con)
    guardada = tela.Fonte(contador, 60)
    _, sessao = entrar(guardada, "central@teste.invalid", CHAVE_CENTRAL)
    tratar(guardada, "/sair", "POST", {"token": tela.token_do_formulario(SEGREDO, sessao)}, sessao=sessao)
    tratar(guardada, "/", sessao=sessao)  # a sessão ainda é válida (o cookie é só assinatura), e a cascata sai do banco de novo
    assert contador.chamadas == ["acesso.entrar", "acesso.cascata", "compra.listar"]
    guardada.esquecer_cascata()
    tratar(guardada, "/", sessao=sessao)
    assert contador.chamadas[-2:] == ["acesso.cascata", "compra.listar"] and len(contador.chamadas) == 5


def test_a_pagina_nao_muda_quando_quem_chama_altera_a_copia(con):
    guardada = tela.Fonte(Contador(con), 60)
    _, sessao = entrar(guardada, "central@teste.invalid", CHAVE_CENTRAL)
    guardada.cascata(1)["secretarias"].clear()
    assert guardada.cascata(1)["secretarias"] != []


def test_login_recusado_nao_guarda_nada(con):
    contador = Contador(con)
    guardada = tela.Fonte(contador, 60)
    r, sessao = entrar(guardada, "central@teste.invalid", "senha-errada-123")
    assert r["statusCode"] == 401 and sessao is None and guardada._cascatas == {}


def test_banco_antigo_que_recusa_com_cascata_leva_o_pedido_sem_ela(con):
    chamadas = []

    def banco_antigo(op, argumentos):
        chamadas.append((op, sorted(argumentos)))
        if op == "acesso.entrar" and set(argumentos) != {"email", "chave"}:
            raise tela.FonteIndisponivel("acesso.entrar recusado: acesso.entrar recebe so email e chave")
        return compras_banco.executar(con, op, argumentos)

    guardada = tela.Fonte(banco_antigo, 60)
    r, sessao = entrar(guardada, "central@teste.invalid", CHAVE_CENTRAL)
    assert r["statusCode"] == 303
    assert chamadas == [("acesso.entrar", ["chave", "com_cascata", "email"]), ("acesso.entrar", ["chave", "email"])]
    assert tratar(guardada, "/", sessao=sessao)["statusCode"] == 200
    assert [c[0] for c in chamadas[-2:]] == ["acesso.cascata", "compra.listar"]


def test_outro_erro_do_banco_no_login_nao_e_engolido(con):
    def quebrada(op, argumentos):
        raise tela.FonteIndisponivel("acesso.entrar recusado: outro motivo")

    with pytest.raises(tela.FonteIndisponivel):
        tela.Fonte(quebrada, 60).entrar("a@b.invalid", "x")


def test_o_handler_reaproveita_a_mesma_fonte_enquanto_o_container_vive(monkeypatch):
    monkeypatch.setattr(tela, "_FONTES", {})
    assert tela._fonte_do_container("f") is tela._fonte_do_container("f")
    assert tela._fonte_do_container("f") is not tela._fonte_do_container("g")


# ---------------------------------------------------------------------------------------------------------
# A operação do banco.

def test_acesso_entrar_com_cascata_devolve_a_mesma_cascata_da_operacao_propria(con):
    dados = compras_banco.executar(con, "acesso.entrar", {"email": "saude@teste.invalid", "chave": CHAVE_SAUDE, "com_cascata": True})
    assert dados["entrou"] is True
    assert dados["cascata"] == compras_banco.executar(con, "acesso.cascata", {"usuario_id": dados["usuario"]["id"]})
    sem = compras_banco.executar(con, "acesso.entrar", {"email": "saude@teste.invalid", "chave": CHAVE_SAUDE})
    assert "cascata" not in sem


@pytest.mark.parametrize("argumentos", [{"email": "a@b.invalid", "chave": "x", "com_cascata": "sim"},
                                        {"email": "a@b.invalid", "chave": "x", "extra": 1},
                                        {"email": "a@b.invalid", "com_cascata": True}, {"com_cascata": True}])
def test_acesso_entrar_recusa_campo_fora_do_formato(con, argumentos):
    with pytest.raises(EventoInvalido, match="acesso.entrar recebe so email e chave"):
        compras_banco.executar(con, "acesso.entrar", argumentos)


def test_acesso_entrar_recusado_com_cascata_nao_devolve_cascata(con):
    dados = compras_banco.executar(con, "acesso.entrar", {"email": "saude@teste.invalid", "chave": "errada-1234", "com_cascata": True})
    assert set(dados) == {"entrou", "motivo", "conta"} and dados["motivo"] == "recusada"      # a conta é só para o registro de acesso


# ---------------------------------------------------------------------------------------------------------
# O cache do navegador.

def _cabecalho(r, nome):
    return {k.lower(): v for k, v in r["headers"].items()}.get(nome)


def test_arquivo_com_versao_no_endereco_fica_um_ano_no_navegador(fonte):
    versionado = tela.tratar({**pedido("/static/tela.css"), "rawQueryString": "v=abc12345"}, fonte, SEGREDO, BASE)
    assert _cabecalho(versionado, "cache-control") == "public, max-age=31536000, immutable"
    sem_versao = tratar(fonte, "/static/tela.css")
    assert _cabecalho(sem_versao, "cache-control") == "public, max-age=3600"


def test_toda_pagina_aponta_os_arquivos_fixos_com_o_resumo_do_arquivo(fonte):
    entrada = tratar(fonte, "/entrar")["body"]
    for nome in ("govbr.css", "tema-bring.css", "tela.css", "tela.js", "sora-400-latin.woff2", "logo-azul-escura-bring.svg"):
        resumo = tela_visual._resumo_do_arquivo(nome)
        assert len(resumo) == 8 and f"/static/{nome}?v={resumo}" in entrada, nome
    _, sessao = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    assert f"logo-branca-bring.svg?v={tela_visual._resumo_do_arquivo('logo-branca-bring.svg')}" in tratar(fonte, "/", sessao=sessao)["body"]


def test_o_resumo_muda_quando_o_arquivo_muda(tmp_path, monkeypatch):
    monkeypatch.setattr(tela_visual, "PASTA_ESTATICA", tmp_path)
    tela_visual._resumo_do_arquivo.cache_clear()
    (tmp_path / "a.css").write_text("um")
    antes = tela_visual._resumo_do_arquivo("a.css")
    tela_visual._resumo_do_arquivo.cache_clear()
    (tmp_path / "a.css").write_text("dois")
    assert tela_visual._resumo_do_arquivo("a.css") != antes
    assert tela_visual._resumo_do_arquivo("nao-existe.css") == tela_visual.VERSAO_ESTATICA
    tela_visual._resumo_do_arquivo.cache_clear()


def test_a_pagina_de_entrada_fica_cinco_minutos_no_navegador_e_a_recusa_nao(fonte):
    assert _cabecalho(tratar(fonte, "/entrar"), "cache-control") == "public, max-age=300"
    recusada, _ = entrar(fonte, "central@teste.invalid", "senha-errada-123")
    assert _cabecalho(recusada, "cache-control") == "no-store"
    assert _cabecalho(tratar(fonte, "/"), "cache-control") == "no-store"


def test_a_pagina_de_processos_busca_so_a_lista_e_a_cascata_guardada_basta(con):
    contador = Contador(con)
    guardada = tela.Fonte(contador, 60)
    _, sessao = entrar(guardada, "central@teste.invalid", CHAVE_CENTRAL)
    assert tratar(guardada, "/processos", sessao=sessao)["statusCode"] == 200
    assert contador.chamadas == ["acesso.entrar", "compra.listar"]


def test_criar_usuario_descarta_a_cascata_guardada_de_quem_criou(con):
    contador = Contador(con)
    guardada = tela.Fonte(contador, 60)
    _, sessao = entrar(guardada, "central@teste.invalid", CHAVE_CENTRAL)
    assert guardada._cascatas != {}
    novo = "Senha-nova-de-teste-9"
    r = tratar(guardada, "/usuarios", "POST", {"nome": "Maria da Educacao", "email": "maria@teste.invalid", "papel": "secretaria",
                                               "secretaria": "educacao", "senha": novo, "senha2": novo,
                                               "token": tela.token_do_formulario(SEGREDO, sessao)}, sessao=sessao)
    assert r["statusCode"] == 303 and guardada._cascatas == {}
    antes = len(contador.chamadas)
    tratar(guardada, "/usuarios", sessao=sessao)
    assert "acesso.cascata" in contador.chamadas[antes:]  # a página seguinte busca a cascata de novo
