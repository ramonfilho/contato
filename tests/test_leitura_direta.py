"""O modo direto da leitura diária pelo modelo (carga_mapa/leitura_do_modelo.py) e as duas rotas dele
(carga_mapa/rota_do_modelo.py), de 13/12/2026.

Os testes rodam sem a nuvem e sem modelo nenhum: o S3, a função do banco, a função do lote, o cliente do modelo, o
relógio e a rede são falsos. Eles conferem que o modo direto nasce desligado, que ele lê um par por chamada sem esperar
juntar 100, com o mesmo texto e a mesma gravação do lote, que o teto em dólares do código vale para as duas rotas com o
preço de cada uma, que a pausa e o limite por minuto seguram o ritmo, que a rodada para antes de a função acabar e que
o valor da chave nunca aparece em erro.
"""
import io
import json
import re
import urllib.error
from datetime import datetime
from pathlib import Path

import pytest

from carga_mapa import leitura_do_modelo as leitura
from carga_mapa import lote_modelo, rota_do_modelo
from contato import criterio_da_classificacao as criterio
from tests.test_leitura_do_modelo import AGORA, BancoFalso, LoteFalso, S3Falso, cfg, par

RAIZ = Path(__file__).resolve().parents[1]
TERRAFORM = (RAIZ / "carga_mapa" / "terraform" / "leitura_do_modelo.tf").read_text(encoding="utf-8")
VARIAVEIS = (RAIZ / "carga_mapa" / "terraform" / "variables.tf").read_text(encoding="utf-8")
CHAVE_FALSA = "chave-falsa-" + "de-teste"
LICENCA = '{"categoria": "licenca", "duvida": false, "motivo": "licença de uso do sistema"}'
AMAZON = rota_do_modelo.rota("amazon", leitura.MAX_TOKENS)
ANTHROPIC = rota_do_modelo.rota("anthropic", leitura.MAX_TOKENS)


class RelogioFalso:
    """O tempo da rodada: o relógio só anda quando alguém dorme ou quando o modelo demora."""

    def __init__(self, resta: float = 100_000.0):
        self.agora, self.sonos, self._resta = 0.0, [], resta

    def dorme(self, segundos: float) -> None:
        self.sonos.append(round(segundos, 6))
        self.agora += segundos

    def ritmo(self) -> leitura.Ritmo:
        return leitura.Ritmo(resta=lambda: self._resta - self.agora, relogio=lambda: self.agora, dorme=self.dorme)


class ModeloFalso:
    """O cliente do modelo: guarda cada pedido e devolve a resposta no formato das duas rotas, com o pensamento antes."""

    def __init__(self, relogio: RelogioFalso | None = None, demora: float = 0.0):
        self.pedidos: list[tuple[rota_do_modelo.Rota, dict]] = []
        self.falhas: dict[int, Exception] = {}
        self.textos: dict[int, str] = {}
        self.relogio, self.demora = relogio, demora

    def __call__(self, da_rota: rota_do_modelo.Rota, pedido: dict) -> dict:
        self.pedidos.append((da_rota, pedido))
        numero = len(self.pedidos)
        if self.relogio is not None:
            self.relogio.agora += self.demora
        if numero in self.falhas:
            raise self.falhas[numero]
        return {"content": [{"type": "thinking", "thinking": "o objeto fala de licença"},
                            {"type": "text", "text": self.textos.get(numero, LICENCA)}],
                "usage": {"input_tokens": 1500, "output_tokens": 40}, "stop_reason": "end_turn"}


def roda(ev: dict, config: leitura.Config, pares: int = 30, s3: S3Falso | None = None, modelo: ModeloFalso | None = None,
         relogio: RelogioFalso | None = None, agora: datetime = AGORA):
    s3, relogio = s3 or S3Falso(), relogio or RelogioFalso()
    modelo = modelo or ModeloFalso(relogio)
    banco, lote = BancoFalso([par(i) for i in range(pares)]), LoteFalso()
    resposta = leitura.roda(ev, config, s3, banco, lote, agora, modelo, relogio.ritmo())
    return resposta, s3, banco, lote, modelo, relogio


def gravadas(banco: BancoFalso) -> list[dict]:
    return [r for pedido in banco.pedidos if pedido["op"] == "classificacoes.gravar_do_modelo"
            for r in pedido["respostas"]]


# ---------- nasce desligado ----------

def test_o_modo_padrao_e_o_lote_a_rota_padrao_e_a_amazon_e_a_rodada_desligada_nao_chama_o_modelo():
    padrao = leitura.config_do_ambiente({})
    assert (padrao.modo, padrao.rota, padrao.ligada) == ("lote", "amazon", False)
    assert (padrao.pausa_em_segundos, padrao.chamadas_por_minuto) == (0.5, 30)
    assert padrao.parametro_da_chave == "/contato/venda/anthropic_leitura_do_modelo"
    lido = leitura.config_do_ambiente({
        "CARGA_LEITURA_MODO": "Direto", "CARGA_LEITURA_ROTA": "anthropic", "CARGA_LEITURA_PAUSA_EM_SEGUNDOS": "1.5",
        "CARGA_LEITURA_CHAMADAS_POR_MINUTO": "12", "CARGA_PARAMETRO_DA_CHAVE_ANTHROPIC": "/contato/venda/outra"})
    assert (lido.modo, lido.rota, lido.pausa_em_segundos, lido.chamadas_por_minuto) == ("direto", "anthropic", 1.5, 12)
    assert lido.parametro_da_chave == "/contato/venda/outra"
    torto = leitura.config_do_ambiente({"CARGA_LEITURA_PAUSA_EM_SEGUNDOS": "x", "CARGA_LEITURA_CHAMADAS_POR_MINUTO": "0"})
    assert (torto.pausa_em_segundos, torto.chamadas_por_minuto) == (0.5, 1)
    resposta, s3, banco, lote, modelo, _ = roda({"op": "roda"}, cfg(ligada=False, modo="direto"))
    assert resposta == {"ok": True, "teste": False, "leitura": "desligada"}
    assert not s3.arquivos and not banco.pedidos and not lote.pedidos and not modelo.pedidos


def test_o_modo_lote_continua_esperando_juntar_100_e_nao_chama_o_modelo():
    resposta, _, _, lote, modelo, _ = roda({"op": "roda"}, cfg())
    assert resposta["leitura"] == "espera_juntar" and not lote.pedidos and not modelo.pedidos


# ---------- um par por chamada, sem esperar juntar 100 ----------

def test_o_modo_direto_le_30_pares_sem_esperar_juntar_100_e_grava_como_o_lote(capsys):
    resposta, s3, banco, lote, modelo, _ = roda({"op": "roda"}, cfg(modo="direto"))
    assert resposta["leitura"] == "leu" and resposta["modo"] == "direto" and resposta["rota"] == "amazon"
    assert (resposta["chamadas"], resposta["pares_lidos"], resposta["gravadas"]) == (30, 30, 30)
    assert len(modelo.pedidos) == 30 and not lote.pedidos
    # O custo vai para o log antes de qualquer chamada, com o preço da rota.
    conta = json.loads(capsys.readouterr().out.splitlines()[0])
    assert conta["leitura"] == "custo" and conta["pares_da_rodada"] == 30
    assert (conta["preco_entrada_por_milhao"], conta["preco_saida_por_milhao"]) == (1.10, 5.50)
    # A gravação é a mesma do lote: a mesma operação, a versão do critério e a chave do par, em pedidos pequenos.
    assert banco.ops() == ["classificacoes.sem_resposta"] + ["classificacoes.gravar_do_modelo"] * 2
    assert [len(p["respostas"]) for p in banco.pedidos[1:]] == [leitura.GRAVA_A_CADA, 5]
    assert all(p["versao_do_criterio"] == criterio.VERSAO for p in banco.pedidos[1:])
    primeira = gravadas(banco)[0]
    assert primeira == {"fonte": "pncp", "chave_origem": par(0)["chave_origem"], "produto": "ouvidoria",
                        "termo": "ouvidoria digital", "categoria": "licenca", "duvida": False,
                        "motivo": "licença de uso do sistema"}
    # O gasto do dia fica no estado, e o pedido do dia do lote não é tocado.
    do_dia = s3.estado()["direto_no_dia"]
    assert (do_dia["dia"], do_dia["chamadas"], do_dia["rota"]) == ("2026-12-14", 30, "amazon")
    assert "pedido_no_dia" not in s3.estado() and "trabalho" not in s3.estado()
    assert resposta["custo_medido_em_dolares"] == round(30 * (1500 * 1.10 + 40 * 5.50) / 1e6, 6)


def test_o_pedido_de_cada_rota_leva_o_mesmo_criterio_e_o_mesmo_texto_do_par_do_lote():
    do_lote = leitura.registro(1, par(0), criterio.TEXTO)["modelInput"]
    _, _, _, _, modelo, _ = roda({"op": "roda"}, cfg(modo="direto"), pares=2)
    da_rota, pedido = modelo.pedidos[0]
    assert da_rota.modelo == "us.anthropic.claude-haiku-4-5-20251001-v1:0" and pedido == do_lote
    _, _, _, _, modelo, _ = roda({"op": "roda"}, cfg(modo="direto", rota="anthropic"), pares=2)
    da_rota, pedido = modelo.pedidos[0]
    assert da_rota.modelo == "claude-haiku-5-5"
    assert pedido == {"model": "claude-haiku-5-5", "max_tokens": 1024, "output_config": {"effort": "low"},
                      "system": criterio.TEXTO, "messages": do_lote["messages"]}
    assert "temperature" not in pedido and "anthropic_version" not in pedido


def test_a_resposta_fora_do_formato_vira_duvida_e_a_duvida_do_modelo_guarda_o_palpite():
    modelo = ModeloFalso()
    modelo.textos = {1: "não sei dizer", 2: '{"categoria": "modulo", "duvida": true, "motivo": "pode ser módulo"}',
                     3: '{"categoria": "licenca"}'}
    resposta, _, banco, _, _, _ = roda({"op": "roda"}, cfg(modo="direto"), pares=4, modelo=modelo)
    linhas = gravadas(banco)
    assert (linhas[0]["categoria"], linhas[0]["duvida"]) == (None, True)
    assert linhas[0]["motivo"].startswith("resposta fora do formato")
    assert (linhas[1]["categoria"], linhas[1]["duvida"]) == ("modulo", True)
    assert (linhas[2]["categoria"], linhas[2]["duvida"]) == ("licenca", True)
    assert (linhas[3]["categoria"], linhas[3]["duvida"]) == ("licenca", False)
    assert resposta["o_modelo_nao_decidiu"] == 1 and resposta["em_duvida"] == 3


# ---------- o teto em dólares, com o preço de cada rota ----------

def test_o_teto_do_codigo_vale_para_as_duas_rotas_com_o_preco_de_cada_uma():
    custo = {}
    for da_rota in (AMAZON, ANTHROPIC):
        custo[da_rota.nome] = rota_do_modelo.custo_maximo(da_rota, leitura.corpo_direto(da_rota, par(0), criterio.TEXTO))
    assert (AMAZON.preco_entrada_por_milhao, AMAZON.preco_saida_por_milhao) == (1.10, 5.50)
    assert (ANTHROPIC.preco_entrada_por_milhao, ANTHROPIC.preco_saida_por_milhao) == (0.10, 0.50)
    assert 0.0030 < custo["amazon"] < 0.0036 and 0.0007 < custo["anthropic"] < 0.0010
    lidos = {}
    for nome in ("amazon", "anthropic"):
        s3 = S3Falso()  # o dia já gastou US$ 1,90 do teto de US$ 2,00 do código
        leitura.grava_estado(s3, cfg(), {"direto_no_dia": {"dia": "2026-12-14", "custo_maximo_em_dolares": 1.90,
                                                           "chamadas": 500}})
        resposta, s3, banco, _, modelo, _ = roda({"op": "roda"}, cfg(modo="direto", rota=nome), pares=700, s3=s3)
        assert resposta["leitura"] == "parou_no_teto" and resposta["teto_em_dolares"] == lote_modelo.TETO_EM_DOLARES
        assert resposta["origem_do_teto"] == "codigo" and resposta["ja_gasto_no_dia_em_dolares"] == 1.90
        # A rodada direta lê só a primeira página da fila, e o log diz o tamanho da fila inteira.
        assert banco.ops().count("classificacoes.sem_resposta") == 1
        assert (resposta["pares_sem_resposta_no_banco"], resposta["pares_da_rodada"]) == (700, 500)
        lidos[nome] = resposta["pares_lidos"]
        assert len(modelo.pedidos) == lidos[nome] == len(gravadas(banco))
        assert 1.90 + lidos[nome] * custo[nome] <= 2.0 + 1e-9 and 2.0 < 1.90 + (lidos[nome] + 1) * custo[nome] + 1e-9
        assert s3.estado()["direto_no_dia"]["chamadas"] == 500 + lidos[nome]
    assert 25 <= lidos["amazon"] <= 33 and 100 <= lidos["anthropic"] <= 140


def test_as_rodadas_do_mesmo_dia_somam_no_teto_e_o_dia_seguinte_comeca_do_zero():
    config = cfg(modo="direto", pares_por_rodada=10)
    custo = rota_do_modelo.custo_maximo(AMAZON, leitura.corpo_direto(AMAZON, par(0), criterio.TEXTO))
    _, s3, _, _, _, _ = roda({"op": "roda"}, config)
    assert s3.estado()["direto_no_dia"]["chamadas"] == 10
    _, s3, _, _, _, _ = roda({"op": "roda"}, config, s3=s3, agora=datetime(2026, 12, 14, 7, 0, 0))
    do_dia = s3.estado()["direto_no_dia"]
    assert do_dia["chamadas"] == 20 and do_dia["custo_maximo_em_dolares"] == pytest.approx(20 * custo, abs=1e-5)
    _, s3, _, _, _, _ = roda({"op": "roda"}, config, s3=s3, agora=datetime(2026, 12, 15, 6, 0, 0))
    do_dia = s3.estado()["direto_no_dia"]
    assert (do_dia["dia"], do_dia["chamadas"]) == ("2026-12-15", 10)


def test_o_teto_proprio_da_chamada_a_mao_vale_no_modo_direto_e_nao_soma_no_gasto_do_dia():
    custo = rota_do_modelo.custo_maximo(AMAZON, leitura.corpo_direto(AMAZON, par(0), criterio.TEXTO))
    ev = {"op": "roda", leitura.CAMPO_DO_TETO: 0.05, "modo": "direto"}
    resposta, s3, banco, lote, modelo, _ = roda(ev, cfg(ligada=False), pares=60)
    assert resposta["leitura"] == "parou_no_teto" and resposta["origem_do_teto"] == "chamada_a_mao"
    assert resposta["pares_lidos"] == int(0.05 // custo) == len(modelo.pedidos) == len(gravadas(banco))
    assert "direto_no_dia" not in s3.estado() and "pedindo_desde" not in s3.estado() and not lote.pedidos
    acima = {"op": "roda", leitura.CAMPO_DO_TETO: lote_modelo.LIMITE_DURO_EM_DOLARES + 0.01, "modo": "direto"}
    resposta, s3, banco, _, modelo, _ = roda(acima, cfg(ligada=False))
    assert resposta["leitura"] == "teto_recusado" and not s3.arquivos and not banco.pedidos and not modelo.pedidos


def test_o_teste_troca_o_modo_e_a_rota_so_para_aquela_chamada_e_para_em_100_contratos():
    ev = {"op": "roda", "teste": True, "modo": "direto", "rota": "anthropic"}
    resposta, s3, _, lote, modelo, _ = roda(ev, cfg(ligada=False), pares=150)
    assert resposta["leitura"] == "leu" and resposta["rota"] == "anthropic" and resposta["teste"] is True
    assert resposta["pares_lidos"] == leitura.CONTRATOS_DO_TESTE == len(modelo.pedidos)
    assert {da_rota.nome for da_rota, _ in modelo.pedidos} == {"anthropic"}
    assert "direto_no_dia" not in s3.estado() and not lote.pedidos


@pytest.mark.parametrize("ev", [
    {"op": "roda", "modo": "direto"},  # sem teste e sem teto próprio, a troca não vale
    {"op": "roda", "rota": "anthropic"},
    {"op": "roda", "teste": True, "modo": "avulso"},
    {"op": "roda", "teste": True, "modo": "direto", "rota": "outra"},
])
def test_a_troca_de_modo_ou_de_rota_fora_da_regra_e_recusada_antes_de_qualquer_leitura(ev):
    resposta, s3, banco, lote, modelo, _ = roda(ev, cfg())
    assert resposta["ok"] is False and resposta["leitura"] == "modo_recusado"
    assert not s3.arquivos and not banco.pedidos and not lote.pedidos and not modelo.pedidos


def test_a_rota_que_nao_existe_no_ambiente_e_recusada_e_o_modo_direto_sem_cliente_para():
    resposta, _, banco, _, modelo, _ = roda({"op": "roda"}, cfg(modo="direto", rota="outra"))
    assert resposta["leitura"] == "modo_recusado" and not banco.pedidos and not modelo.pedidos
    with pytest.raises(leitura.LeituraParada, match="cliente do modelo"):
        leitura.roda({"op": "roda"}, cfg(modo="direto"), S3Falso(), BancoFalso([par(0)]), LoteFalso(), AGORA)


# ---------- o ritmo e o tempo ----------

def test_o_limite_por_minuto_e_a_pausa_seguram_o_ritmo_e_vale_a_espera_maior():
    relogio = RelogioFalso()
    modelo = ModeloFalso(relogio, demora=0.4)
    roda({"op": "roda"}, cfg(modo="direto", chamadas_por_minuto=30, pausa_em_segundos=0.5), pares=5, modelo=modelo,
         relogio=relogio)
    # 30 por minuto: o começo de uma chamada fica a 2 s do começo da anterior, que durou 0,4 s.
    assert relogio.sonos == [1.6] * 4
    relogio = RelogioFalso()
    modelo = ModeloFalso(relogio, demora=0.4)
    roda({"op": "roda"}, cfg(modo="direto", chamadas_por_minuto=600, pausa_em_segundos=5), pares=5, modelo=modelo,
         relogio=relogio)
    assert relogio.sonos == [5.0] * 4  # a pausa conta do fim da chamada


def test_a_rodada_para_de_chamar_antes_de_a_funcao_acabar_e_grava_o_que_leu():
    relogio = RelogioFalso(resta=100.0)
    modelo = ModeloFalso(relogio, demora=10.0)
    config = cfg(modo="direto", chamadas_por_minuto=6000, pausa_em_segundos=0)
    resposta, s3, banco, _, _, _ = roda({"op": "roda"}, config, modelo=modelo, relogio=relogio)
    # Restam 100, 90, 80, 70, 60 e 50 s no começo das seis chamadas. Com 40 s a rodada para (reserva de 45 s).
    assert resposta["leitura"] == "parou_no_tempo" and resposta["pares_lidos"] == 6 == len(gravadas(banco))
    assert resposta["pares_que_ficaram_na_rodada"] == 24 and s3.estado()["direto_no_dia"]["chamadas"] == 6


# ---------- o erro do modelo ----------

def test_a_chamada_que_falha_uma_vez_deixa_o_par_sem_resposta_e_a_rodada_segue():
    modelo = ModeloFalso()
    modelo.falhas = {2: rota_do_modelo.ErroDaRota("Bedrock: ThrottlingException")}
    resposta, _, banco, _, _, _ = roda({"op": "roda"}, cfg(modo="direto"), pares=5, modelo=modelo)
    assert resposta["leitura"] == "leu" and (resposta["chamadas"], resposta["pares_lidos"]) == (5, 4)
    assert resposta["erros_do_modelo"] == 1 and par(1)["chave_origem"] not in {r["chave_origem"] for r in gravadas(banco)}


def test_tres_falhas_seguidas_param_a_rodada_com_erro_depois_de_gravar_o_que_leu(capsys):
    modelo = ModeloFalso()
    modelo.falhas = {n: rota_do_modelo.ErroDaRota("Bedrock: ThrottlingException: cota zerada") for n in (3, 4, 5)}
    s3, banco = S3Falso(), BancoFalso([par(i) for i in range(10)])
    with pytest.raises(leitura.LeituraParada, match="rota amazon: Bedrock: ThrottlingException"):
        leitura.roda({"op": "roda"}, cfg(modo="direto"), s3, banco, LoteFalso(), AGORA, modelo, RelogioFalso().ritmo())
    assert len(modelo.pedidos) == 5 and len(gravadas(banco)) == 2
    assert s3.estado()["direto_no_dia"]["chamadas"] == 5  # a chamada que falhou também soma no teto do dia
    resumo = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert resumo["leitura"] == "parou_no_erro_do_modelo" and resumo["erros_do_modelo"] == 3


def test_o_erro_que_repetir_nao_resolve_para_a_rodada_na_primeira_chamada():
    modelo = ModeloFalso()
    modelo.falhas = {1: rota_do_modelo.ErroDaRota("Anthropic: HTTP 401 authentication_error", definitivo=True)}
    banco = BancoFalso([par(i) for i in range(10)])
    with pytest.raises(leitura.LeituraParada, match="HTTP 401"):
        leitura.roda({"op": "roda"}, cfg(modo="direto", rota="anthropic"), S3Falso(), banco, LoteFalso(), AGORA,
                     modelo, RelogioFalso().ritmo())
    assert len(modelo.pedidos) == 1 and not gravadas(banco)


# ---------- as duas rotas, com o cliente simulado ----------

class ErroDaAws(Exception):
    def __init__(self, codigo: str):
        super().__init__(f"An error occurred ({codigo})")
        self.response = {"Error": {"Code": codigo}}


class BedrockRuntimeFalso:
    def __init__(self, erro: Exception | None = None):
        self.pedidos, self.erro = [], erro

    def invoke_model(self, **pedido):
        self.pedidos.append(pedido)
        if self.erro:
            raise self.erro
        return {"body": io.BytesIO(json.dumps({"content": [{"type": "text", "text": LICENCA}],
                                               "usage": {"input_tokens": 1400, "output_tokens": 30}}).encode())}


def test_a_rota_amazon_chama_o_invoke_model_com_o_perfil_do_haiku_4_5():
    pedido = leitura.corpo_direto(AMAZON, par(0), criterio.TEXTO)
    bedrock = BedrockRuntimeFalso()
    resposta = rota_do_modelo.chama_amazon(bedrock, AMAZON, pedido)
    assert resposta["usage"] == {"input_tokens": 1400, "output_tokens": 30}
    enviado = bedrock.pedidos[0]
    assert enviado["modelId"] == "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    assert enviado["contentType"] == "application/json" and json.loads(enviado["body"]) == pedido
    assert pedido["anthropic_version"] == "bedrock-2023-05-31" and pedido["max_tokens"] == leitura.MAX_TOKENS
    with pytest.raises(rota_do_modelo.ErroDaRota, match="ThrottlingException") as passageiro:
        rota_do_modelo.chama_amazon(BedrockRuntimeFalso(ErroDaAws("ThrottlingException")), AMAZON, pedido)
    assert passageiro.value.definitivo is False
    with pytest.raises(rota_do_modelo.ErroDaRota, match="AccessDeniedException") as sem_permissao:
        rota_do_modelo.chama_amazon(BedrockRuntimeFalso(ErroDaAws("AccessDeniedException")), AMAZON, pedido)
    assert sem_permissao.value.definitivo is True


class RedeFalsa:
    """O urlopen falso: guarda a requisição e devolve a resposta ou levanta o erro HTTP pedido."""

    def __init__(self, status: int = 200, corpo: dict | None = None):
        self.requisicoes, self.status = [], status
        self.corpo = corpo or {"content": [{"type": "text", "text": LICENCA}],
                               "usage": {"input_tokens": 1900, "output_tokens": 150}}

    def __call__(self, requisicao, timeout):
        self.requisicoes.append((requisicao, timeout))
        dado = io.BytesIO(json.dumps(self.corpo).encode())
        if self.status != 200:
            raise urllib.error.HTTPError(requisicao.full_url, self.status, "erro", None, dado)
        return dado  # o BytesIO serve de gerenciador de contexto e tem read()


def test_a_rota_anthropic_chama_a_messages_api_no_endereco_oficial_com_a_chave_no_cabecalho():
    pedido = leitura.corpo_direto(ANTHROPIC, par(0), criterio.TEXTO)
    rede = RedeFalsa()
    resposta = rota_do_modelo.chama_anthropic(CHAVE_FALSA, pedido, abre=rede)
    assert resposta["usage"]["output_tokens"] == 150
    requisicao, tempo = rede.requisicoes[0]
    assert requisicao.full_url == "https://api.anthropic.com/v1/messages" and requisicao.get_method() == "POST"
    assert requisicao.get_header("X-api-key") == CHAVE_FALSA and tempo == rota_do_modelo.TEMPO_DA_CHAMADA_EM_SEGUNDOS
    assert requisicao.get_header("Anthropic-version") == "2023-06-01"
    assert json.loads(requisicao.data) == pedido and pedido["model"] == "claude-haiku-5-5"


@pytest.mark.parametrize("status,definitivo", [(401, True), (400, True), (403, True), (429, False), (529, False)])
def test_o_erro_da_anthropic_diz_o_status_e_nunca_a_chave(status, definitivo):
    rede = RedeFalsa(status, {"type": "error", "error": {"type": "algum_erro",
                                                          "message": f"recusado para {CHAVE_FALSA}"}})
    with pytest.raises(rota_do_modelo.ErroDaRota) as erro:
        rota_do_modelo.chama_anthropic(CHAVE_FALSA, {"max_tokens": 10}, abre=rede)
    assert f"HTTP {status} algum_erro" in str(erro.value) and CHAVE_FALSA not in str(erro.value)
    assert erro.value.definitivo is definitivo


def test_a_chave_vazia_e_a_rede_que_cai_viram_erro_da_rota_sem_chamar_duas_vezes():
    with pytest.raises(rota_do_modelo.ErroDaRota, match="vazia") as vazia:
        rota_do_modelo.chama_anthropic("", {"max_tokens": 10}, abre=RedeFalsa())
    assert vazia.value.definitivo is True

    def cai(requisicao, timeout):
        raise TimeoutError(f"tempo esgotado com {CHAVE_FALSA}")

    with pytest.raises(rota_do_modelo.ErroDaRota) as caiu:
        rota_do_modelo.chama_anthropic(CHAVE_FALSA, {"max_tokens": 10}, abre=cai)
    assert str(caiu.value) == "Anthropic: TimeoutError" and caiu.value.definitivo is False


# ---------- o segredo ----------

class SsmFalso:
    def __init__(self, erro: Exception | None = None):
        self.pedidos, self.erro = [], erro

    def get_parameter(self, Name, WithDecryption):
        self.pedidos.append((Name, WithDecryption))
        if self.erro:
            raise self.erro
        return {"Parameter": {"Value": f" {CHAVE_FALSA}\n"}}


def test_a_chave_e_lida_do_parametro_cifrado_uma_vez_e_so_na_rota_anthropic(monkeypatch):
    ssm, bedrock, criados, usadas = SsmFalso(), BedrockRuntimeFalso(), [], []

    def clientes(servico: str):
        criados.append(servico)
        return {"ssm": ssm, "bedrock-runtime": bedrock}[servico]

    monkeypatch.setattr(rota_do_modelo, "chama_anthropic", lambda chave, pedido: usadas.append(chave) or {"content": []})
    chamar = leitura._chama(clientes, cfg(modo="direto"))
    chamar(AMAZON, leitura.corpo_direto(AMAZON, par(0), criterio.TEXTO))
    chamar(AMAZON, leitura.corpo_direto(AMAZON, par(1), criterio.TEXTO))
    assert criados == ["bedrock-runtime"] and not ssm.pedidos  # a rota da Amazon nunca lê a chave
    chamar(ANTHROPIC, {"max_tokens": 10})
    chamar(ANTHROPIC, {"max_tokens": 10})
    assert ssm.pedidos == [("/contato/venda/anthropic_leitura_do_modelo", True)]
    assert usadas == [CHAVE_FALSA, CHAVE_FALSA] and criados == ["bedrock-runtime", "ssm"]


def test_o_parametro_que_nao_abre_para_a_rodada_sem_mostrar_valor_nenhum():
    ssm = SsmFalso(ErroDaAws("AccessDeniedException"))
    chamar = leitura._chama(lambda servico: ssm, cfg(modo="direto"))
    with pytest.raises(rota_do_modelo.ErroDaRota) as erro:
        chamar(ANTHROPIC, {"max_tokens": 10})
    assert str(erro.value) == "o parâmetro /contato/venda/anthropic_leitura_do_modelo não foi lido: ErroDaAws"
    assert erro.value.definitivo is True


# ---------- o Terraform e a imagem ----------

def test_o_terraform_nasce_no_modo_direto_e_na_rota_anthropic_sem_permissao_nova_e_a_imagem_leva_as_rotas():
    assert re.search(r'variable "leitura_do_modelo_modo" \{[^}]*default\s*=\s*"direto"', VARIAVEIS, re.DOTALL)
    assert re.search(r'variable "leitura_do_modelo_rota" \{[^}]*default\s*=\s*"anthropic"', VARIAVEIS, re.DOTALL)
    assert re.search(r'variable "leitura_do_modelo_ligada" \{[^}]*default\s*=\s*false', VARIAVEIS, re.DOTALL)
    padrao = re.search(r'variable "leitura_do_modelo_parametro_da_chave" \{[^}]*default\s*=\s*"([^"]+)"', VARIAVEIS,
                       re.DOTALL)
    assert padrao.group(1) == rota_do_modelo.PARAMETRO_DA_CHAVE
    modelo = re.search(r'variable "leitura_do_modelo_modelo_anthropic" \{[^}]*default\s*=\s*"([^"]+)"', VARIAVEIS,
                       re.DOTALL)
    assert modelo.group(1) == rota_do_modelo.MODELO_ANTHROPIC
    for variavel in ("CARGA_LEITURA_MODO", "CARGA_LEITURA_ROTA", "CARGA_LEITURA_PAUSA_EM_SEGUNDOS",
                     "CARGA_LEITURA_CHAMADAS_POR_MINUTO", "CARGA_PERFIL_DIRETO", "CARGA_MODELO_ANTHROPIC",
                     "CARGA_PARAMETRO_DA_CHAVE_ANTHROPIC"):
        assert variavel in TERRAFORM
    assert "}, local.ambiente_do_modo_direto)" in TERRAFORM
    # O papel da função ganhou uma regra só, em 13/12/2026, com a decisão do Ramon de ler as dúvidas com o modelo forte
    # pela rota da Anthropic: ler o parâmetro da chave, e só ele. A regra do Bedrock continua fora (O_QUE_EXISTE.md).
    assert "bedrock:" not in TERRAFORM and "kms:" not in TERRAFORM
    assert TERRAFORM.count('"ssm:') == 1 and 'actions   = ["ssm:GetParameter"]' in TERRAFORM
    assert ('resources = ["arn:aws:ssm:${var.regiao}:${local.conta}:parameter${var.leitura_do_modelo_parametro_da_chave}"]'
            in TERRAFORM)
    docker = (RAIZ / "carga_mapa" / "Dockerfile").read_text(encoding="utf-8")
    assert "lote_modelo.py rota_do_modelo.py pncp.py" in docker.split("AS fontes")[0]
    # A imagem do laço só tem a biblioteca padrão e o boto3 da base: a rota não pode pedir o SDK da Anthropic.
    fonte = (RAIZ / "carga_mapa" / "rota_do_modelo.py").read_text(encoding="utf-8")
    assert "import anthropic" not in fonte and "import boto3" not in fonte
    assert rota_do_modelo.URL_ANTHROPIC == "https://api.anthropic.com/v1/messages"
