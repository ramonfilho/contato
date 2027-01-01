"""O aviso de que o crédito da chave da Anthropic está acabando, e a troca dela só no cofre (27/12/2026)."""
from __future__ import annotations

import datetime as dt
import io
import json
import urllib.error
from types import SimpleNamespace

import pytest

from carga_mapa import leitura_do_modelo, rodada, rota_do_modelo
from contato import classificador_das_decisoes, gasto_da_chave, nuvem
from contato import juiz_da_base_de_leitura as juiz
from contato.lambdas import confere_agendados, redator

AGORA = dt.datetime(2027, 1, 3, 12, 0, tzinfo=dt.timezone.utc)
ANTES, DEPOIS = dt.datetime(2026, 12, 22, tzinfo=dt.timezone.utc), dt.datetime(2027, 1, 2, 9, 30, tzinfo=dt.timezone.utc)
GRUPO = "/aws/lambda/redator"


class ParameterNotFound(Exception):
    pass


class ResourceAlreadyExistsException(Exception):
    pass


class Aws:
    """O cofre, a métrica, o registro e o e-mail de mentira."""

    def __init__(self, gastos=(), trocada=ANTES, versao=1, credito=None, sem_email=False):
        self.gastos, self.trocada, self.versao, self.credito, self.sem_email = list(gastos), trocada, versao, credito, sem_email
        self.emails, self.nomes, self.desde, self.periodo = [], set(), None, None

    def __call__(self, servico, tentativas=3):
        return self

    def get_parameter(self, Name, WithDecryption):
        assert WithDecryption is False
        if Name == "/o/nome_credito":
            if self.credito is None:
                raise ParameterNotFound(Name)
            return {"Parameter": {"Value": json.dumps(self.credito)}}
        assert Name == "/o/nome"
        return {"Parameter": {"Value": "cifrado", "Version": self.versao, "LastModifiedDate": self.trocada}}

    def get_metric_data(self, StartTime, EndTime, MetricDataQueries, NextToken=None):          # duas páginas, como quando a lista é longa
        self.desde, self.periodo = StartTime, MetricDataQueries[0]["MetricStat"]["Period"]
        r = {"MetricDataResults": [{"Id": "gasto", "Values": self.gastos[1:] if NextToken else self.gastos[:1]}]}
        return r if NextToken else {**r, "NextToken": "2"}

    def create_log_stream(self, logGroupName, logStreamName):
        assert logGroupName == GRUPO and ":" not in logStreamName and "*" not in logStreamName          # a AWS não aceita os dois no nome
        if logStreamName in self.nomes:
            raise ResourceAlreadyExistsException(logStreamName)
        self.nomes.add(logStreamName)

    def publish(self, TopicArn, Subject, Message):
        if self.sem_email:
            raise ConnectionError
        assert Subject.isascii() and len(Subject) <= 100
        self.emails.append((Subject, Message))


def conferir(aws):
    return gasto_da_chave.conferir(aws, "topico", "/o/nome", GRUPO, AGORA)["avisou"]


def test_avisa_com_100_com_150_e_quando_sobram_40_cada_um_uma_vez():
    aws, saiu = Aws(), []
    for total in (0, 99.9, 100, 120, 149.9, 150.3, 158, 158.1, 190):
        aws.gastos = [total / 2, total / 2]
        saiu += [total] * conferir(aws)
        assert conferir(aws) is False                                                              # o segundo documento que termina no mesmo segundo não repete
    assert saiu == [100, 150.3, 158.1]
    assert [a for a, _ in aws.emails] == ["Credito da IA: gastos US$ 100,00, sobram US$ 98,10", "Credito da IA: gastos US$ 150,30, sobram US$ 47,80",
                                          "Credito da IA: gastos US$ 158,10, sobram US$ 40,00"]
    assert all(gasto_da_chave.COMANDO in t and "de US$" not in t and "dos US$ 198,10 de crédito" in t and "cifrado" not in t for _, t in aws.emails)
    assert aws.desde == dt.datetime.fromisoformat(gasto_da_chave.PADRAO["desde"]) and aws.periodo == 60


def test_a_soma_comeca_do_que_foi_gasto_antes_da_publicacao_e_fora_da_nuvem():
    aws = Aws([20, 5], credito={"credito_usd": 198.10, "ja_gasto_usd": 76.0, "desde": "2026-12-30T20:00:00-03:00", "versao_da_chave": 1})
    assert conferir(aws) is True and aws.emails[0][0] == "Credito da IA: gastos US$ 101,00, sobram US$ 97,10" and "já com US$ 76,00 gastos antes disso" in aws.emails[0][1]


def test_a_troca_recomeca_a_conta_com_o_credito_da_conta_nova_e_a_feita_a_mao_tambem():
    nova = {"credito_usd": 200, "ja_gasto_usd": 0, "desde": DEPOIS.isoformat(), "versao_da_chave": 2}
    aws = Aws([100, 60], trocada=DEPOIS, versao=2, credito=nova)
    assert conferir(aws) is True and aws.desde == DEPOIS and aws.emails[0][0] == "Credito da IA: gastos US$ 160,00, sobram US$ 40,00"
    a_mao = Aws([100, 1], trocada=DEPOIS, versao=2, credito={**nova, "ja_gasto_usd": 90, "desde": ANTES.isoformat(), "versao_da_chave": 1})
    assert conferir(a_mao) is True and a_mao.desde == DEPOIS and "gastos US$ 101,00" in a_mao.emails[0][0]          # os 90 eram da conta antiga


def test_o_credito_acabou_avisa_uma_vez_por_dia_e_o_email_que_nao_sai_vira_erro(capsys):
    aws = Aws()
    avisar = lambda agora=AGORA: gasto_da_chave.avisar_sem_credito(aws, "topico", "/o/nome", GRUPO, agora, "o crédito acabou")        # noqa: E731
    assert [avisar(), avisar(), avisar(AGORA + dt.timedelta(days=1))] == [True, False, True] and len(aws.emails) == 2
    assert "porque o crédito acabou" in aws.emails[0][1] and "03/01/2027, às 09:00" in aws.emails[0][1] and gasto_da_chave.COMANDO in aws.emails[0][1]
    aws = Aws(sem_email=True)
    with pytest.raises(gasto_da_chave.AvisoNaoSaiu):
        avisar()
    assert "aviso_que_nao_saiu" in capsys.readouterr().out


@pytest.mark.parametrize("status, erro, motivo", [
    (400, {"type": "error", "error": {"type": "invalid_request_error", "message": "Your credit balance is too low to access the Anthropic API."}}, "o crédito acabou"),
    (400, {"error": {"message": "You have reached your specified API usage limits. You will regain access on 2027-02-01 at 00:00 UTC."}}, "o crédito acabou"),
    (402, None, "o crédito acabou"), (429, {"error": {"type": "rate_limit_error", "details": {"error_code": "enforced_spend_limit_reached"}}}, "o crédito acabou"),
    (401, {"type": "authentication_error", "message": "invalid x-api-key"}, "a chave foi recusada"), (403, {}, "a chave foi recusada"),
    (429, {"error": {"type": "rate_limit_error", "message": "slow down"}}, ""), (400, {"error": {"message": "max_tokens: too large"}}, ""), (529, "texto", ""), (None, None, "")])
def test_o_motivo_da_chave(status, erro, motivo):
    assert gasto_da_chave.motivo_da_chave(status, erro) == motivo


def _ambiente(monkeypatch, aws):
    monkeypatch.setattr(nuvem, "cliente", aws)
    for nome, valor in {redator.LIGADO: "1", redator.FUNCAO_BANCO: "banco", redator.PARAMETRO_DA_CHAVE: "/o/nome", redator.TOPICO_DO_ALERTA: "topico", "AWS_LAMBDA_FUNCTION_NAME": "redator",
                        gasto_da_chave.VARIAVEL_DO_PARAMETRO: "/o/nome", gasto_da_chave.VARIAVEL_DO_GRUPO: GRUPO}.items():
        monkeypatch.setenv(nome, valor)


def test_o_redator_soma_no_fim_de_cada_documento_e_a_conferencia_uma_vez_por_dia(monkeypatch, capsys):
    """O redator não chama a função da conferência: o alarme "não rodou" dela conta as chamadas, e ficaria calado num dia sem conferência."""
    aws = Aws([151.0])
    _ambiente(monkeypatch, aws)
    monkeypatch.setattr(redator, "_rodada", lambda *a: {"situacao": "pronto"})
    assert redator.handler({"op": "redator.escrever"})["situacao"] == "pronto" and len(aws.emails) == 1
    monkeypatch.setattr(nuvem, "cliente", lambda servico: 1 / 0)                       # a conta caiu: o documento continua pronto
    assert redator.handler({"op": "redator.escrever"})["situacao"] == "pronto" and "gasto_sem_conferir" in capsys.readouterr().out
    monkeypatch.setattr(confere_agendados, "_cliente", aws)
    aws.nomes.clear()
    assert confere_agendados._conferir_o_gasto()["avisou"] is True and len(aws.emails) == 2


def test_sem_credito_o_email_sai_na_hora_e_a_troca_chama_de_novo_todo_documento_parado(monkeypatch):
    aws, chamadas = Aws(), []
    _ambiente(monkeypatch, aws)
    monkeypatch.setattr(redator, "_rodada", lambda *a: {"situacao": "sem_credito", "motivo": "o crédito acabou"})
    assert [redator.handler({"op": "redator.escrever"})["avisou"], redator.handler({"op": "redator.sem_credito", "motivo": "o crédito acabou"})["avisou"]] == [True, False]
    parados = [{"usuario_id": 3, "processo_id": 7, "documento_id": n, "tipo": "estudo_tecnico"} for n in (1, 2)]
    monkeypatch.setattr(redator.Banco, "op", lambda self, op: {"documento.parados": parados}[op])
    monkeypatch.setattr(nuvem, "disparar", lambda funcao, evento: chamadas.append((funcao, evento)))
    assert redator.handler({"op": "redator.continuar"})["documentos"] == 2 and chamadas == [("redator", {"op": "redator.escrever", **d}) for d in parados]


def test_a_escolha_das_compras_sem_credito_rele_o_cofre_e_avisa_o_redator(monkeypatch):
    chamadas, corpo = [], json.dumps({"error": {"type": "billing_error", "message": "x"}}).encode()
    monkeypatch.setenv("CONTATO_TELA_FUNCAO_REDATOR", "redator")
    monkeypatch.setattr(nuvem, "disparar", lambda funcao, evento: chamadas.append((funcao, evento)))
    monkeypatch.setattr(juiz, "_chave", {})
    monkeypatch.setattr(juiz, "_lida_em", {})
    assert juiz.chave_do_parametro("/o/nome", lambda *a, **k: "velha") == "velha"

    def recusa(requisicao, timeout):
        raise urllib.error.HTTPError(juiz.URL, 402, "x", {}, io.BytesIO(corpo))
    with pytest.raises(juiz.ErroDoJuiz):
        juiz.chamar("velha", {}, abre=recusa)
    assert chamadas == [("redator", {"op": "redator.sem_credito", "motivo": "o crédito acabou"})] and juiz.chave_do_parametro("/o/nome", lambda *a, **k: "nova") == "nova"


def test_toda_porta_que_paga_deixa_o_gasto_na_metrica_e_so_na_nuvem(monkeypatch, capsys):
    resposta = {"content": [], "usage": {"input_tokens": 1_000_000, "output_tokens": 1000}}
    monkeypatch.setattr(rota_do_modelo, "chama_anthropic", lambda chave, pedido: resposta)
    ssm = SimpleNamespace(get_parameter=lambda **_: {"Parameter": {"Value": "chave"}})
    ler_contratos = leitura_do_modelo._chama(lambda servico: ssm, SimpleNamespace(parametro_da_chave="/o/nome"))

    def chamar():
        juiz.chamar("chave", {}, abre=lambda *a, **k: io.BytesIO(json.dumps(resposta).encode()))
        ler_contratos(rota_do_modelo.rota_forte(), {})
        classificador_das_decisoes.chama("chave", {"model": classificador_das_decisoes.MODELO_MEDIO}, abre=lambda *a, **k: io.BytesIO(json.dumps(resposta).encode()))
    monkeypatch.delenv("AWS_EXECUTION_ENV", raising=False)
    chamar()
    assert capsys.readouterr().out == ""
    monkeypatch.setenv("AWS_EXECUTION_ENV", "AWS_Lambda_python3.13")
    chamar()
    linhas = [json.loads(l) for l in capsys.readouterr().out.splitlines() if "pergunta-a-ia" not in l]      # a linha da espera (contato/espera_da_ia.py) não é gasto
    assert [l["quem"] for l in linhas] == ["escolha das compras", "leitura dos contratos", "classificação das decisões"] and all(l[rodada.GASTO] > 0 and l["chave"] == rodada.CHAVE_DO_GASTO for l in linhas)
    assert linhas[0]["_aws"]["CloudWatchMetrics"] == [{"Namespace": "carga-mapa", "Dimensions": [["chave"]], "Metrics": [{"Name": rodada.GASTO, "Unit": "None"}]}]


def test_trocar_o_valor_no_cofre_basta_para_a_copia_que_ja_estava_de_pe(monkeypatch):
    monkeypatch.setattr(juiz, "_chave", {})
    monkeypatch.setattr(juiz, "_lida_em", {})
    assert juiz.chave_do_parametro("/o/nome", lambda *a, **k: "velha") == "velha"
    assert juiz.chave_do_parametro("/o/nome", lambda *a, **k: "nova") == "velha"                    # ainda vale a que está na memória
    assert juiz.chave_do_parametro("/o/nome", lambda *a, **k: 1 / 0, vale_por_s=-1) == "velha"      # o cofre não respondeu: segue com a que tem
    assert juiz.chave_do_parametro("/o/nome", lambda *a, **k: "nova", vale_por_s=-1) == "nova"
