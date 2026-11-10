"""O portão de modelo dentro e fora da Lambda (contato/limite.py) e o pouco de AWS do pacote (contato/nuvem.py).

Nenhum teste fala com a AWS: o Parameter Store e a Lambda são objetos falsos com a mesma cara do cliente do boto3."""
import io
import json
import sys

import pytest

from contato import limite, nuvem

NA_LAMBDA = {"AWS_LAMBDA_FUNCTION_NAME": "contato-venda-porta", "CONTATO_INSTANCIA": "venda"}
PARAMETRO = "/contato/venda/portao_modelo"


def leitor_de(valores):
    lidos = []

    def ler(nome):
        lidos.append(nome)
        if nome not in valores:
            raise nuvem.NuvemErro(f"parametro {nome} nao lido: ParameterNotFound")
        return valores[nome]

    ler.lidos = lidos
    return ler


def gestor_que_responde(tmp_path, situacao):
    caminho = tmp_path / "limite.py"
    caminho.write_text(f"import json\nprint(json.dumps({{'situacao': '{situacao}', 'motivo': 'teste'}}))\n", encoding="utf-8")
    return caminho


def test_no_mac_o_portao_continua_sendo_o_gestor(tmp_path, monkeypatch):
    monkeypatch.setattr(limite, "PYTHON_DO_SISTEMA", sys.executable)
    leitor = leitor_de({PARAMETRO: "liberado"})
    assert limite.pode_chamar_modelo("t", gestor_que_responde(tmp_path, "ok"), ambiente={}, leitor=leitor) == (True, "")
    pode, motivo = limite.pode_chamar_modelo("t", gestor_que_responde(tmp_path, "acima"), ambiente={}, leitor=leitor)
    assert pode is False and "teste" in motivo
    assert leitor.lidos == []  # fora da Lambda o parâmetro nem é lido


def test_servidor_desconhecido_sem_gestor_e_sem_lambda_fecha(tmp_path):
    pode, motivo = limite.pode_chamar_modelo("t", tmp_path / "nao_existe.py", ambiente={})
    assert pode is False
    assert "nao encontrado" in motivo


def test_na_lambda_o_parametro_liberado_deixa_passar_sem_procurar_o_gestor(tmp_path):
    leitor = leitor_de({PARAMETRO: "liberado\n"})
    pode = limite.pode_chamar_modelo("modelo.classificar", tmp_path / "nao_existe.py", ambiente=NA_LAMBDA, leitor=leitor)
    assert pode == (True, "")
    assert leitor.lidos == [PARAMETRO]


@pytest.mark.parametrize("valor", ["parado", "", "Liberado", "liberado sim", "1"])
def test_na_lambda_qualquer_outro_valor_fecha(valor):
    pode, motivo = limite.pode_chamar_modelo("modelo.classificar", ambiente=NA_LAMBDA, leitor=leitor_de({PARAMETRO: valor}))
    assert pode is False
    assert "portao_modelo" in motivo and "modelo.classificar" in motivo


def test_na_lambda_parametro_ausente_fecha():
    pode, motivo = limite.pode_chamar_modelo("t", ambiente=NA_LAMBDA, leitor=leitor_de({}))
    assert pode is False
    assert "nao lido" in motivo


def test_na_lambda_falha_qualquer_de_leitura_fecha():
    def explode(nome):
        raise TimeoutError("sem rede")

    assert limite.pode_chamar_modelo("t", ambiente=NA_LAMBDA, leitor=explode)[0] is False


@pytest.mark.parametrize("instancia", [None, "", "outra"])
def test_na_lambda_sem_instancia_conhecida_fecha_sem_ler_nada(instancia):
    ambiente = {"AWS_LAMBDA_FUNCTION_NAME": "contato-venda-porta"}
    if instancia is not None:
        ambiente["CONTATO_INSTANCIA"] = instancia
    leitor = leitor_de({PARAMETRO: "liberado"})
    assert limite.pode_chamar_modelo("t", ambiente=ambiente, leitor=leitor)[0] is False
    assert leitor.lidos == []


def test_o_partido_le_o_proprio_parametro():
    leitor = leitor_de({"/contato/partido/portao_modelo": "liberado"})
    ambiente = {"AWS_LAMBDA_FUNCTION_NAME": "x", "CONTATO_INSTANCIA": "partido"}
    assert limite.pode_chamar_modelo("t", ambiente=ambiente, leitor=leitor) == (True, "")
    assert leitor.lidos == ["/contato/partido/portao_modelo"]


def test_o_portao_usa_o_leitor_do_parameter_store_por_padrao(monkeypatch):
    monkeypatch.setattr(nuvem, "ler_parametro", leitor_de({PARAMETRO: "liberado"}))
    assert limite.pode_chamar_modelo("t", ambiente=NA_LAMBDA) == (True, "")


# ---------------------------------------------------------------------------------------------------------
# contato/nuvem.py


class SsmFalso:
    def __init__(self, valores):
        self.valores = valores
        self.pedidos = []

    def get_parameter(self, Name, WithDecryption):
        self.pedidos.append((Name, WithDecryption))
        if Name not in self.valores:
            raise LookupError("ParameterNotFound com o valor-secreto-que-nao-pode-vazar")
        return {"Parameter": {"Name": Name, "Value": self.valores[Name]}}


class LambdaFalsa:
    def __init__(self, resposta, *, erro_da_funcao=None):
        self.resposta = resposta
        self.erro_da_funcao = erro_da_funcao
        self.pedidos = []

    def invoke(self, FunctionName, InvocationType, Payload):
        self.pedidos.append({"funcao": FunctionName, "tipo": InvocationType, "evento": json.loads(Payload)})
        corpo = self.resposta if isinstance(self.resposta, bytes) else json.dumps(self.resposta).encode()
        saida = {"StatusCode": 200, "Payload": io.BytesIO(corpo)}
        if self.erro_da_funcao:
            saida["FunctionError"] = self.erro_da_funcao
        return saida


def test_na_lambda_olha_a_variavel_da_propria_lambda():
    assert nuvem.na_lambda({"AWS_LAMBDA_FUNCTION_NAME": "contato-venda-porta"}) is True
    assert nuvem.na_lambda({}) is False
    assert nuvem.nome_parametro("venda", "anthropic") == "/contato/venda/anthropic"


def test_ler_parametro_pede_a_decifragem_so_quando_mandam():
    ssm = SsmFalso({"/a": "1", "/b": "2"})
    assert nuvem.ler_parametro("/a", ssm=ssm) == "1"
    assert nuvem.ler_parametro("/b", decifrar=True, ssm=ssm) == "2"
    assert ssm.pedidos == [("/a", False), ("/b", True)]


def test_falha_do_parameter_store_nao_carrega_a_mensagem_de_la():
    with pytest.raises(nuvem.NuvemErro) as erro:
        nuvem.ler_parametro("/nao", ssm=SsmFalso({}))
    assert "valor-secreto" not in str(erro.value)
    assert "LookupError" in str(erro.value)


def test_sem_boto3_o_cliente_vira_nuvem_erro(monkeypatch):
    monkeypatch.setitem(sys.modules, "boto3", None)
    with pytest.raises(nuvem.NuvemErro, match="boto3"):
        nuvem.cliente("ssm")


def test_invocar_e_sincrono_e_devolve_o_json():
    api = LambdaFalsa({"ok": True, "resultado": "pong"})
    assert nuvem.invocar("contato-venda-banco", {"op": "ping"}, api=api) == {"ok": True, "resultado": "pong"}
    assert api.pedidos == [{"funcao": "contato-venda-banco", "tipo": "RequestResponse", "evento": {"op": "ping"}}]


def test_erro_da_funcao_vira_nuvem_erro_com_o_tipo():
    api = LambdaFalsa({"errorType": "Runtime.ImportModuleError", "errorMessage": "sem psycopg"}, erro_da_funcao="Unhandled")
    with pytest.raises(nuvem.NuvemErro, match="ImportModuleError"):
        nuvem.invocar("f", {"op": "ping"}, api=api)


def test_resposta_que_nao_e_json_vira_nuvem_erro():
    with pytest.raises(nuvem.NuvemErro, match="JSON"):
        nuvem.invocar("f", {"op": "ping"}, api=LambdaFalsa(b"<html>"))


def test_falha_na_invocacao_vira_nuvem_erro():
    class Quebrada:
        def invoke(self, **kwargs):
            raise ConnectionError("sem rede")

    with pytest.raises(nuvem.NuvemErro, match="ConnectionError"):
        nuvem.invocar("f", {"op": "ping"}, api=Quebrada())
