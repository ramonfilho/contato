"""O aviso de que o crédito da chave da Anthropic está acabando, e a troca dela só no cofre (27/12/2026)."""
from __future__ import annotations

import datetime as dt
import io
import json
from types import SimpleNamespace

import pytest

from carga_mapa import leitura_do_modelo, rodada, rota_do_modelo
from contato import gasto_da_chave, nuvem
from contato import juiz_da_base_de_leitura as juiz
from contato.lambdas import confere_agendados, redator

AGORA = dt.datetime(2027, 1, 3, 12, 0, tzinfo=dt.timezone.utc)
ANTES, DEPOIS = dt.datetime(2026, 12, 22, tzinfo=dt.timezone.utc), dt.datetime(2027, 1, 2, 9, 30, tzinfo=dt.timezone.utc)


class Aws:
    def __init__(self, gastos, avisado=(), trocada=ANTES):
        self.gastos, self.avisado, self.trocada, self.emails, self.desde = gastos, list(avisado), trocada, [], None

    def __call__(self, servico, tentativas=3):
        return self

    def get_parameter(self, Name, WithDecryption):
        assert Name == "/o/nome" and WithDecryption is False
        return {"Parameter": {"Value": "cifrado", "LastModifiedDate": self.trocada}}

    def get_metric_data(self, StartTime, EndTime, MetricDataQueries, NextToken=None):          # duas páginas, como quando a lista é longa
        self.desde = StartTime
        assert [q["MetricStat"]["Stat"] for q in MetricDataQueries] == ["Sum", "Maximum"]
        if NextToken is None:
            return {"MetricDataResults": [{"Id": "gasto", "Values": self.gastos[:1]}, {"Id": "avisado", "Values": []}], "NextToken": "2"}
        return {"MetricDataResults": [{"Id": "gasto", "Values": self.gastos[1:]}, {"Id": "avisado", "Values": self.avisado}]}

    def publish(self, TopicArn, Subject, Message):
        self.emails.append((TopicArn, Subject, Message))


@pytest.mark.parametrize("gastos, avisado, sai", [([100, 49.9], [], False), ([100, 50.2], [], True), ([100, 55], [150.2], False), ([100, 60.3], [150.2], True), ([], [], False)])
def test_o_aviso_sai_com_150_e_de_novo_a_cada_10(gastos, avisado, sai):
    aws = Aws(gastos, avisado)
    r = gasto_da_chave.conferir(aws, "topico", "/o/nome", AGORA)
    assert r["avisou"] is sai and len(aws.emails) == sai and aws.desde == gasto_da_chave.CONTA_DESDE


def test_o_aviso_diz_quanto_falta_e_a_troca_da_chave_recomeca_a_conta():
    aws = Aws([150.2], trocada=DEPOIS)
    gasto_da_chave.conferir(aws, "topico", "/o/nome", AGORA)
    topico, assunto, texto = aws.emails[0]
    assert aws.desde == DEPOIS and topico == "topico" and assunto == "Credito da IA: faltam US$ 47,90 dos US$ 198,10" and assunto.isascii()
    assert "já gastou US$ 150,20" in texto and "desde 02/01/2027" in texto and "/o/nome" in texto and "Não é preciso publicar nada" in texto and "cifrado" not in texto


def test_o_redator_soma_no_fim_de_cada_documento_e_a_conferencia_uma_vez_por_dia(monkeypatch, capsys):
    """O redator não chama a função da conferência: o alarme "não rodou" dela conta as chamadas, e ficaria calado num dia sem conferência."""
    aws = Aws([151.0])
    monkeypatch.setattr(nuvem, "cliente", aws)
    monkeypatch.setattr(redator, "_rodada", lambda *a: {"situacao": "pronto"})
    for nome, valor in {redator.LIGADO: "1", redator.FUNCAO_BANCO: "banco", redator.PARAMETRO_DA_CHAVE: "/o/nome", redator.TOPICO_DO_ALERTA: "topico",
                        gasto_da_chave.VARIAVEL_DO_PARAMETRO: "/o/nome"}.items():
        monkeypatch.setenv(nome, valor)
    assert redator.handler({"op": "redator.escrever"})["situacao"] == "pronto" and len(aws.emails) == 1
    monkeypatch.setattr(nuvem, "cliente", lambda servico: 1 / 0)                       # a conta caiu: o documento continua pronto
    assert redator.handler({"op": "redator.escrever"})["situacao"] == "pronto" and "gasto_sem_conferir" in capsys.readouterr().out
    monkeypatch.setattr(confere_agendados, "_cliente", aws)
    assert confere_agendados._conferir_o_gasto()["avisou"] is True and len(aws.emails) == 2


def test_toda_porta_que_paga_deixa_o_gasto_na_metrica_e_so_na_nuvem(monkeypatch, capsys):
    resposta = {"content": [], "usage": {"input_tokens": 1_000_000, "output_tokens": 1000}}
    monkeypatch.setattr(rota_do_modelo, "chama_anthropic", lambda chave, pedido: resposta)
    ssm = SimpleNamespace(get_parameter=lambda **_: {"Parameter": {"Value": "chave"}})
    ler_contratos = leitura_do_modelo._chama(lambda servico: ssm, SimpleNamespace(parametro_da_chave="/o/nome"))

    def chamar():
        juiz.chamar("chave", {}, abre=lambda *a, **k: io.BytesIO(json.dumps(resposta).encode()))
        ler_contratos(rota_do_modelo.rota_forte(), {})
    monkeypatch.delenv("AWS_EXECUTION_ENV", raising=False)
    chamar()
    assert capsys.readouterr().out == ""
    monkeypatch.setenv("AWS_EXECUTION_ENV", "AWS_Lambda_python3.13")
    chamar()
    linhas = [json.loads(l) for l in capsys.readouterr().out.splitlines()]
    assert [l["quem"] for l in linhas] == ["escolha das compras", "leitura dos contratos"] and all(l[rodada.GASTO] > 0 and l["chave"] == rodada.CHAVE_DO_GASTO for l in linhas)
    assert linhas[0]["_aws"]["CloudWatchMetrics"] == [{"Namespace": "carga-mapa", "Dimensions": [["chave"]], "Metrics": [{"Name": rodada.GASTO, "Unit": "None"}]}]


def test_trocar_o_valor_no_cofre_basta_para_a_copia_que_ja_estava_de_pe(monkeypatch):
    monkeypatch.setattr(juiz, "_chave", {})
    monkeypatch.setattr(juiz, "_lida_em", {})
    assert juiz.chave_do_parametro("/o/nome", lambda *a, **k: "velha") == "velha"
    assert juiz.chave_do_parametro("/o/nome", lambda *a, **k: "nova") == "velha"                    # ainda vale a que está na memória
    assert juiz.chave_do_parametro("/o/nome", lambda *a, **k: 1 / 0, vale_por_s=-1) == "velha"      # o cofre não respondeu: segue com a que tem
    assert juiz.chave_do_parametro("/o/nome", lambda *a, **k: "nova", vale_por_s=-1) == "nova"
