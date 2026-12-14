"""A segunda leitura do relógio pelo lote da Anthropic (carga_mapa/segunda_em_lote.py), de 14/12/2026.

Palavras do Ramon, 14/12/2026: "Eu precisaria que cada dúvida custasse no máximo 5 centavos.", "manter a parte fixa da
pergunta em cache também é uma ótima opção" e "fable em lote com cache, pode escrever". Os testes rodam sem a nuvem,
sem rede e sem modelo nenhum: a API dos lotes é a AnthropicFalso, e a guarda executor_falso troca o pedido de verdade
por uma falha do teste. Eles conferem o envio, a colheita, o lote pendente, o pedido expirado, o lote que não se deixa
colher, o envio sem resposta e o teto de US$ 2,00 por dia contado no custo reservado.

O lote mínimo (14/12/2026, perto de 12:20, palavras dele: "Cinco, pode segurar a dúvida para se juntar às outras."):
com menos de lote.LOTE_MINIMO dúvidas na fila nada é enviado, e com LOTE_MINIMO o lote sai.

O lote de prova (14/12/2026), chamado à mão com {"op": "prova_do_lote"}: envia pelo caminho de todo dia dúvidas que o
modelo forte já leu, e a colheita dele, na rodada seguinte do relógio, não chama a função do banco.
"""
import inspect
import json
import urllib.request
from datetime import timedelta
from pathlib import Path

import pytest

from carga_mapa import ensaio_em_lote as ensaio
from carga_mapa import leitura_do_modelo as leitura
from carga_mapa import rota_do_modelo
from carga_mapa import segunda_em_lote as lote
from contato import criterio_da_classificacao as criterio
from tests.test_leitura_direta import ModeloFalso, RelogioFalso
from tests.test_leitura_do_modelo import AGORA, LoteFalso, S3Falso, cfg, par
from tests.test_segunda_leitura import DUVIDA, SEGUNDA, BancoDasDuvidas, le

RAIZ = Path(__file__).resolve().parents[1]
RESOLVE = '{"categoria": "licenca", "duvida": false, "motivo": "o objeto diz licença de uso do sistema"}'
# O uso médio por dúvida do ensaio de 14/12/2026 (100 pares): 328 tokens fora do cache, 1.649 lidos do cache, 212 de saída.
USO = {"input_tokens": 328, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 1649, "output_tokens": 212}
PRIMEIRO = "msgbatch_0001"
N = lote.LOTE_MINIMO  # 5 dúvidas


@pytest.fixture(autouse=True)
def executor_falso(monkeypatch):
    """A guarda dos testes: o pedido de verdade à Anthropic, pela API dos lotes ou pela chamada direta, falha o teste
    na hora, sem abrir conexão."""
    def proibido(*argumentos, **nomeados):
        pytest.fail("o teste faria um pedido de verdade à Anthropic")

    padroes = ensaio.pede_a_anthropic.__defaults__
    assert padroes[1] is ensaio._ABRE
    monkeypatch.setattr(ensaio.pede_a_anthropic, "__defaults__", (padroes[0], proibido, padroes[2]))
    padroes = rota_do_modelo.chama_anthropic.__defaults__
    assert padroes[0] is urllib.request.urlopen
    monkeypatch.setattr(rota_do_modelo.chama_anthropic, "__defaults__", (proibido, padroes[1]))


class AnthropicFalso:
    """A API dos lotes de mentira: guarda cada pedido, cria o lote e só entrega o resultado depois de termina()."""

    def __init__(self):
        self.pedidos: list[tuple[str, str]] = []
        self.lotes: dict[str, dict] = {}
        self.textos: dict[str, str] = {}  # o texto da resposta de um custom_id, e os outros resolvem
        self.tipos: dict[str, str] = {}  # o resultado de um custom_id: errored, expired ou canceled
        self.falha: dict[str, Exception] = {}  # "POST", "consulta" ou "lista"
        self.perde_a_resposta = False  # o lote é criado e a resposta do POST não chega
        self.criado_em = "2026-12-14T09:00:05Z"  # 06:00:05 em Brasília, 5 segundos depois de AGORA

    def __call__(self, metodo: str, url: str, corpo: dict | None = None, tempo: float | None = None) -> bytes:
        self.pedidos.append((metodo, url))
        assert url.startswith(ensaio.URL_DOS_LOTES) and tempo and tempo <= 40
        resto = url[len(ensaio.URL_DOS_LOTES):]
        if metodo == "POST":
            assert resto == "" and corpo and corpo["requests"]
            if "POST" in self.falha:
                raise self.falha["POST"]
            ident = f"msgbatch_{len(self.lotes) + 1:04d}"
            self.lotes[ident] = {"requests": corpo["requests"], "situacao": "in_progress", "criado_em": self.criado_em}
            if self.perde_a_resposta:
                raise rota_do_modelo.ErroDaRota("Anthropic: TimeoutError")
            return json.dumps(self._lote(ident)).encode("utf-8")
        assert metodo == "GET" and corpo is None
        if resto.startswith("?limit="):
            if "lista" in self.falha:
                raise self.falha["lista"]
            return json.dumps({"data": [self._lote(ident) for ident in reversed(self.lotes)],
                               "has_more": False}).encode("utf-8")
        ident = resto.strip("/").split("/")[0]
        if resto.endswith("/results"):
            assert self.lotes[ident]["situacao"] == "ended"
            return "\n".join(json.dumps(self._linha(pedido), ensure_ascii=False)
                             for pedido in self.lotes[ident]["requests"]).encode("utf-8")
        if "consulta" in self.falha:
            raise self.falha["consulta"]
        return json.dumps(self._lote(ident)).encode("utf-8")

    def _lote(self, ident: str) -> dict:
        do_lote = self.lotes[ident]
        pedidos, acabou = len(do_lote["requests"]), do_lote["situacao"] == "ended"
        return {"id": ident, "type": "message_batch", "processing_status": do_lote["situacao"],
                "created_at": do_lote["criado_em"], "expires_at": "2026-12-15T09:00:05Z",
                "request_counts": {"processing": 0 if acabou else pedidos, "succeeded": pedidos if acabou else 0,
                                   "errored": 0, "canceled": 0, "expired": 0}}

    def _linha(self, pedido: dict) -> dict:
        do_par = pedido["custom_id"]
        tipo = self.tipos.get(do_par, "succeeded")
        if tipo != "succeeded":
            return {"custom_id": do_par, "result": {"type": tipo}}
        return {"custom_id": do_par, "result": {"type": "succeeded", "message": {
            "content": [{"type": "thinking", "thinking": "pensa antes de responder"},
                        {"type": "text", "text": self.textos.get(do_par, RESOLVE)}],
            "stop_reason": "end_turn", "usage": dict(USO)}}}

    def termina(self, ident: str) -> None:
        self.lotes[ident]["situacao"] = "ended"

    def enviados(self) -> int:
        return sum(1 for metodo, _ in self.pedidos if metodo == "POST")


def roda(do_banco, s3, anthropic, agora=AGORA, resta: float = 100_000.0) -> dict:
    """A segunda leitura da rodada do relógio, com o tempo de função que o teste disser."""
    return lote.roda_do_relogio(cfg(), s3, do_banco, anthropic, agora, RelogioFalso(resta).ritmo())


def mais_tarde(horas: int):
    return AGORA + timedelta(hours=horas)


def duvidas(de: int, ate: int) -> list[dict]:
    return BancoDasDuvidas(ate).fila[de:]


def _estado(s3: S3Falso) -> dict:
    return json.loads(s3.arquivos.get(lote.CHAVE_DO_ESTADO, b"{}"))


def _contador(s3: S3Falso) -> dict:
    return json.loads(s3.arquivos[leitura.CHAVE_DA_SEGUNDA_LEITURA])


def _lotes(resumo: dict) -> tuple[int, int, int]:
    return resumo["lotes_enviados"], resumo["lotes_colhidos"], resumo["lotes_pendentes"]


def test_a_guarda_dos_testes_troca_o_pedido_de_verdade_a_anthropic():
    with pytest.raises(pytest.fail.Exception, match="pedido de verdade"):
        ensaio.pede_a_anthropic("chave-de-teste", "GET", ensaio.URL_DOS_LOTES)
    with pytest.raises(pytest.fail.Exception, match="pedido de verdade"):
        rota_do_modelo.chama_anthropic("chave-de-teste", {"model": "claude-fable-5-2", "max_tokens": 1})


def test_o_pedido_de_cada_duvida_e_o_da_leitura_direta_com_o_criterio_num_bloco_com_cache():
    direto = leitura.corpo_direto(rota_do_modelo.rota_forte(), par(1), criterio.TEXTO)
    pedido = lote.pedido_do_par(par(1), criterio.TEXTO)
    assert pedido["system"] == [{"type": "text", "text": criterio.TEXTO, "cache_control": {"type": "ephemeral"}}]
    assert {**pedido, "system": criterio.TEXTO} == direto
    assert (pedido["model"], pedido["max_tokens"], pedido["output_config"]) == ("claude-fable-5-2", 1024,
                                                                                {"effort": "low"})
    assert leitura.AVISO_DE_DADO in json.dumps(pedido, ensure_ascii=False)


def test_a_conta_usa_o_preco_do_fable_no_lote_com_a_gravacao_e_a_leitura_do_cache():
    forte = rota_do_modelo.rota_forte()
    pedido = lote.pedido_do_par(par(1), criterio.TEXTO)
    caracteres = len(json.dumps(pedido, ensure_ascii=False))
    # O pior caso: a entrada inteira como gravação de cache (US$ 5,00 por milhão) e a saída no teto (US$ 20,00).
    assert lote.custo_maximo(pedido) == pytest.approx((caracteres / 1.5 * 5.0 + 1024 * 20.0) / 1e6)
    direto = leitura.corpo_direto(forte, par(1), criterio.TEXTO)
    assert lote.custo_maximo(pedido) < 0.63 * rota_do_modelo.custo_maximo(forte, direto)
    # Os tokens do ensaio de 14/12/2026 (100 pares) ao preço do Fable no lote: 32.803 x 4,00 + 1.666 x 5,00 +
    # 164.934 x 0,10 + 21.225 x 20,00 = 580.535,4, e dividido por 1.000.000 dá US$ 0,580535.
    do_ensaio = {"input_tokens": 32803, "cache_creation_input_tokens": 1666, "cache_read_input_tokens": 164934,
                 "output_tokens": 21225}
    assert lote.custo_medido(do_ensaio) == 0.580535
    assert lote.custo_medido(USO) == pytest.approx((328 * 4.0 + 1649 * 0.10 + 212 * 20.0) / 1e6, abs=1e-6)


def test_o_relogio_envia_o_lote_numa_rodada_espera_e_colhe_na_rodada_em_que_ele_acabou():
    do_banco, s3, anthropic = BancoDasDuvidas(5), S3Falso(), AnthropicFalso()
    fila = list(do_banco.fila)
    primeira = roda(do_banco, s3, anthropic)
    assert primeira["ok"] and (primeira["modo"], primeira["modelo"]) == ("lote", "claude-fable-5-2")
    assert _lotes(primeira) == (1, 0, 1)
    enviado = primeira["enviado"]
    assert (enviado["envio"], enviado["lote"], enviado["pares_do_lote"]) == ("enviado", PRIMEIRO, 5)
    assert (enviado["teto_em_dolares"], enviado["contador_do_dia"]) == (2.0, "relogio_no_dia")
    assert enviado["duvidas_que_esperavam_o_modelo_forte"] == 5
    # O envio só leu a fila do banco e fez um POST, com um pedido por dúvida, na ordem da fila.
    assert do_banco.ops() == ["classificacoes.duvidas_para_o_modelo_forte"] and not do_banco.gravadas
    assert anthropic.pedidos == [("POST", ensaio.URL_DOS_LOTES)]
    pedidos = anthropic.lotes[PRIMEIRO]["requests"]
    assert [pedido["custom_id"] for pedido in pedidos] == [f"par-{numero:04d}" for numero in range(5)]
    assert all(pedido["params"] == lote.pedido_do_par(duvida, criterio.TEXTO)
               for pedido, duvida in zip(pedidos, fila, strict=True))
    # O lote fica no estado dele, e o custo reservado entra no contador do relógio, o mesmo de antes.
    estado = _estado(s3)
    assert estado["lote"]["id"] == PRIMEIRO and len(estado["lote"]["pares"]) == 5 and "enviando" not in estado
    assert estado["lote"]["versao_do_criterio"] == criterio.VERSAO
    do_dia = _contador(s3)["relogio_no_dia"]
    assert set(do_dia) == {"dia", "custo_maximo_em_dolares", "chamadas", "rota"}
    assert (do_dia["dia"], do_dia["chamadas"], do_dia["rota"]) == ("2026-12-14", 5, "anthropic")
    assert do_dia["custo_maximo_em_dolares"] == pytest.approx(enviado["custo_maximo_do_lote_em_dolares"])
    assert leitura.CHAVE_DO_ESTADO not in s3.arquivos  # o estado da leitura diária não é tocado

    # Na rodada seguinte o lote ainda não acabou: um pendente, nenhum envio e nenhum pedido ao banco.
    segunda = roda(do_banco, s3, anthropic, agora=mais_tarde(1))
    assert _lotes(segunda) == (0, 0, 1) and "enviado" not in segunda
    assert (segunda["pendente"]["lote"], segunda["pendente"]["situacao"]) == (PRIMEIRO, "in_progress")
    assert len(do_banco.pedidos) == 1 and anthropic.enviados() == 1

    # O lote acabou: a rodada grava as respostas pelo pedido do modelo forte e acha a fila vazia.
    anthropic.textos = {"par-0002": DUVIDA}
    anthropic.termina(PRIMEIRO)
    terceira = roda(do_banco, s3, anthropic, agora=mais_tarde(2))
    assert _lotes(terceira) == (0, 1, 0)
    colhido = terceira["colhido"]
    assert (colhido["respostas_lidas"], colhido["voltaram_para_a_fila"], colhido["gravadas"]) == (5, 0, 5)
    assert (colhido["resolvidas_pelo_modelo_forte"], colhido["continuam_em_duvida"]) == (4, 1)
    assert (colhido["pares_que_leram_do_cache"], colhido["pararam_no_max_tokens"]) == (5, 0)
    assert colhido["custo_medido_em_dolares"] == lote.custo_medido({campo: 5 * valor for campo, valor in USO.items()})
    assert colhido["custo_medido_por_duvida_em_dolares"] == pytest.approx(colhido["custo_medido_em_dolares"] / 5,
                                                                          abs=1e-6)
    gravacoes = [pedido for pedido in do_banco.pedidos if pedido["op"] == "classificacoes.gravar_do_modelo_forte"]
    assert len(gravacoes) == 1 and gravacoes[0]["versao_do_criterio"] == criterio.VERSAO
    assert [gravada["chave_origem"] for gravada in do_banco.gravadas] == [duvida["chave_origem"] for duvida in fila]
    assert do_banco.gravadas[0]["categoria"] == "licenca" and do_banco.gravadas[0]["duvida"] is False
    assert do_banco.gravadas[2]["duvida"] is True
    assert terceira["enviado"]["envio"] == "fila_vazia" and anthropic.enviados() == 1
    estado = _estado(s3)
    assert "lote" not in estado and estado["ultimo_colhido"]["lote"] == PRIMEIRO
    # O custo medido não devolve nada ao teto: o contador continua com o custo reservado.
    assert _contador(s3)["relogio_no_dia"]["custo_maximo_em_dolares"] == do_dia["custo_maximo_em_dolares"]


def test_o_pedido_expirado_ou_com_erro_volta_para_a_fila_sem_contar_como_lido():
    do_banco, s3, anthropic = BancoDasDuvidas(N + 1), S3Falso(), AnthropicFalso()
    roda(do_banco, s3, anthropic)
    anthropic.tipos = {"par-0001": "expired", "par-0003": "errored"}
    anthropic.termina(PRIMEIRO)
    resposta = roda(do_banco, s3, anthropic, agora=mais_tarde(1))
    colhido = resposta["colhido"]
    assert (colhido["respostas_lidas"], colhido["voltaram_para_a_fila"]) == (N - 1, 2)
    assert colhido["resultados_do_lote"] == {"succeeded": N - 1, "expired": 1, "errored": 1}
    assert len(do_banco.gravadas) == N - 1
    assert {duvida["chave_origem"] for duvida in do_banco.fila} == {par(1)["chave_origem"], par(3)["chave_origem"]}
    # As duas que voltaram são menos que o lote mínimo: ficam na fila, e a mesma rodada não envia outro lote.
    assert _lotes(resposta) == (0, 1, 0) and resposta["enviado"]["envio"] == "espera_juntar"
    assert resposta["duvidas_esperando_juntar"] == 2 and anthropic.enviados() == 1
    # Chegam dúvidas novas até o lote mínimo, e as duas saem no lote seguinte junto com elas.
    do_banco.fila = do_banco.fila + duvidas(N + 1, 2 * N - 1)
    resposta = roda(do_banco, s3, anthropic, agora=mais_tarde(2))
    assert _lotes(resposta) == (1, 0, 1) and resposta["enviado"]["pares_do_lote"] == N
    no_lote = {do_par["chave_origem"] for do_par in _estado(s3)["lote"]["pares"].values()}
    assert {par(1)["chave_origem"], par(3)["chave_origem"]} < no_lote and len(no_lote) == N
    # O lote que a Anthropic expira inteiro não grava nada, e as dúvidas voltam de novo.
    anthropic.tipos = {f"par-{numero:04d}": "expired" for numero in range(N)}
    anthropic.termina("msgbatch_0002")
    gravacoes = len(do_banco.pedidos)
    resposta = roda(do_banco, s3, anthropic, agora=mais_tarde(3))
    assert resposta["colhido"]["respostas_lidas"] == 0 and resposta["colhido"]["voltaram_para_a_fila"] == N
    assert resposta["colhido"]["custo_medido_por_duvida_em_dolares"] is None
    assert [pedido["op"] for pedido in do_banco.pedidos[gravacoes:]] == ["classificacoes.duvidas_para_o_modelo_forte"]
    assert len(do_banco.gravadas) == N - 1 and len(do_banco.fila) == N and _lotes(resposta) == (1, 1, 1)


def test_o_lote_que_nao_se_deixa_colher_sobe_o_erro_e_depois_de_30_horas_as_duvidas_voltam_para_a_fila():
    do_banco, s3, anthropic = BancoDasDuvidas(N), S3Falso(), AnthropicFalso()
    roda(do_banco, s3, anthropic)
    anthropic.falha["consulta"] = rota_do_modelo.ErroDaRota("Anthropic: HTTP 500 api_error: caiu")
    with pytest.raises(leitura.LeituraParada, match=f"o lote {PRIMEIRO} não foi colhido"):
        roda(do_banco, s3, anthropic, agora=mais_tarde(1))
    # O lote continua pendente, e nada foi gravado nem enviado de novo.
    assert _estado(s3)["lote"]["id"] == PRIMEIRO and anthropic.enviados() == 1 and not do_banco.gravadas
    with pytest.raises(leitura.LeituraParada, match="não foi colhido em 30 horas e foi deixado"):
        roda(do_banco, s3, anthropic, agora=mais_tarde(31))
    estado = _estado(s3)
    assert estado["ultimo_abandonado"]["lote"] == PRIMEIRO and not do_banco.gravadas
    # As dúvidas continuavam na fila e saíram num lote novo, na mesma rodada em que o erro subiu.
    assert estado["lote"]["id"] == "msgbatch_0002" and len(estado["lote"]["pares"]) == N
    # O lote que não acaba em 30 horas tem o mesmo fim.
    del anthropic.falha["consulta"]
    with pytest.raises(leitura.LeituraParada, match="msgbatch_0002"):
        roda(do_banco, s3, anthropic, agora=mais_tarde(62))
    assert _estado(s3)["ultimo_abandonado"]["lote"] == "msgbatch_0002"


def test_o_banco_que_recusa_a_gravacao_deixa_o_lote_pendente_para_a_rodada_seguinte():
    do_banco, s3, anthropic = BancoDasDuvidas(N), S3Falso(), AnthropicFalso()
    roda(do_banco, s3, anthropic)
    anthropic.termina(PRIMEIRO)

    def recusa(pedido: dict) -> dict:
        if pedido["op"] == "classificacoes.gravar_do_modelo_forte":
            raise leitura.LeituraParada("a função do banco recusou classificacoes.gravar_do_modelo_forte: tempo")
        return do_banco(pedido)

    with pytest.raises(leitura.LeituraParada, match="a função do banco recusou"):
        roda(recusa, s3, anthropic, agora=mais_tarde(1))
    assert _estado(s3)["lote"]["id"] == PRIMEIRO and anthropic.enviados() == 1
    depois = roda(do_banco, s3, anthropic, agora=mais_tarde(2))
    assert depois["colhido"]["gravadas"] == N and not do_banco.fila


def test_o_lote_minimo_e_o_menor_numero_de_duvidas_em_que_cada_uma_custa_ate_5_centavos(monkeypatch):
    # 5 centavos de real a R$ 5,40 por dólar: 0,05 / 5,40 = US$ 0,009259.
    assert (lote.TETO_POR_DUVIDA_EM_CENTAVOS_DE_REAL, lote.REAIS_POR_DOLAR) == (5.0, 5.40)
    teto = lote.teto_por_duvida_em_dolares()
    assert teto == pytest.approx(0.05 / 5.40) and round(teto, 6) == 0.009259
    # Com 5 dúvidas: (5 x 328,03 x 4,00 + 1.666 x 5,00 + 4 x 1.666 x 0,10 + 5 x 297 x 20,00) / 5 / 1.000.000.
    assert lote.custo_esperado_por_duvida(5) == pytest.approx((6560.6 + 8330.0 + 666.4 + 29700.0) / 5 / 1e6)
    assert round(lote.custo_esperado_por_duvida(5), 6) == 0.009051  # 4,89 centavos
    assert round(lote.custo_esperado_por_duvida(4), 6) == 0.009460  # 5,11 centavos
    assert round(lote.custo_esperado_por_duvida(1), 6) == 0.015582  # a dúvida sozinha, 8,41 centavos
    assert lote.LOTE_MINIMO == lote.lote_minimo() == 5
    assert lote.custo_esperado_por_duvida(N) <= teto < lote.custo_esperado_por_duvida(N - 1)
    # O custo desce com o tamanho do lote, até o piso de US$ 0,007419 (4,01 centavos).
    custos = [lote.custo_esperado_por_duvida(duvidas) for duvidas in range(1, 501)]
    assert custos == sorted(custos, reverse=True) and custos[-1] > 0.007419
    # A conta do lote com n dúvidas bate com a do custo medido, com um pedido gravando o cache e os outros lendo.
    uso = {"input_tokens": 3280.3, "cache_creation_input_tokens": 1666, "cache_read_input_tokens": 9 * 1666,
           "output_tokens": 2970}
    assert lote.custo_esperado_por_duvida(10) == pytest.approx(lote.custo_medido(uso) / 10, abs=1e-7)
    # Com a saída do Opus no ensaio (212,25 tokens por dúvida) o lote mínimo seria de 3 dúvidas.
    monkeypatch.setattr(lote, "TOKENS_DE_SAIDA_POR_DUVIDA", 212.25)
    assert lote.lote_minimo() == 3 and round(lote.custo_esperado_por_duvida(3), 6) == 0.008445
    # O teto abaixo do piso da conta não tem lote que caiba, e a conta sobe o erro.
    monkeypatch.setattr(lote, "TOKENS_DE_SAIDA_POR_DUVIDA", 297.0)
    monkeypatch.setattr(lote, "TETO_POR_DUVIDA_EM_CENTAVOS_DE_REAL", 4.0)
    with pytest.raises(ValueError, match="nenhum lote de até 500 dúvidas"):
        lote.lote_minimo()


def test_com_menos_duvidas_que_o_lote_minimo_nada_e_enviado_e_elas_esperam_na_fila_sem_prazo():
    do_banco, s3, anthropic = BancoDasDuvidas(N - 1), S3Falso(), AnthropicFalso()
    # A mesma fila, na primeira hora, no dia seguinte e um mês depois: nada sai, e nenhum erro sobe.
    for agora in (AGORA, mais_tarde(1), AGORA + timedelta(days=1), AGORA + timedelta(days=30)):
        resposta = roda(do_banco, s3, anthropic, agora=agora)
        assert resposta["ok"] and _lotes(resposta) == (0, 0, 0)
        assert (resposta["lote_minimo"], resposta["duvidas_esperando_juntar"]) == (N, N - 1)
        enviado = resposta["enviado"]
        assert (enviado["envio"], enviado["pares_do_lote"], enviado["pares_da_fila_lida"]) == ("espera_juntar", 0,
                                                                                                N - 1)
        assert enviado["custo_maximo_do_lote_em_dolares"] == 0 and enviado["custo_esperado_por_duvida_em_dolares"] is None
    # Nenhum pedido à Anthropic, nenhum gasto no dia, nenhum estado de lote, e a fila como estava.
    assert not anthropic.pedidos and not do_banco.gravadas and len(do_banco.fila) == N - 1
    assert leitura.CHAVE_DA_SEGUNDA_LEITURA not in s3.arquivos and lote.CHAVE_DO_ESTADO not in s3.arquivos
    assert lote.chaves_no_lote(s3, cfg()) == set()


def test_com_o_lote_minimo_de_duvidas_o_lote_sai_com_todas_as_que_esperavam():
    do_banco, s3, anthropic = BancoDasDuvidas(N - 1), S3Falso(), AnthropicFalso()
    assert roda(do_banco, s3, anthropic)["enviado"]["envio"] == "espera_juntar"
    do_banco.fila = do_banco.fila + duvidas(N - 1, N)  # chega a dúvida que faltava
    resposta = roda(do_banco, s3, anthropic, agora=mais_tarde(1))
    assert _lotes(resposta) == (1, 0, 1) and resposta["duvidas_esperando_juntar"] == 0
    enviado = resposta["enviado"]
    assert (enviado["envio"], enviado["pares_do_lote"], enviado["lote_minimo"]) == ("enviado", N, N)
    assert enviado["custo_esperado_por_duvida_em_dolares"] == round(lote.custo_esperado_por_duvida(N), 6)
    assert enviado["custo_esperado_por_duvida_em_dolares"] <= enviado["teto_por_duvida_em_dolares"] == 0.009259
    assert len(anthropic.lotes[PRIMEIRO]["requests"]) == N and _contador(s3)["relogio_no_dia"]["chamadas"] == N
    # A colheita continua igual, e a dúvida que chega depois dela espera juntar de novo.
    anthropic.termina(PRIMEIRO)
    do_banco.fila = do_banco.fila + duvidas(N, N + 1)
    colhida = roda(do_banco, s3, anthropic, agora=mais_tarde(2))
    assert _lotes(colhida) == (0, 1, 0) and colhida["colhido"]["gravadas"] == N
    assert (colhida["enviado"]["envio"], colhida["duvidas_esperando_juntar"]) == ("espera_juntar", 1)


def test_a_chamada_a_mao_le_as_duvidas_que_esperam_juntar_como_antes():
    do_banco, s3, anthropic = BancoDasDuvidas(N - 1), S3Falso(), AnthropicFalso()
    assert roda(do_banco, s3, anthropic)["duvidas_esperando_juntar"] == N - 1
    a_mao, _, modelo = le(SEGUNDA, do_banco, s3=s3)
    assert a_mao["leitura"] == "leu" and a_mao["pares_lidos"] == N - 1 and len(modelo.pedidos) == N - 1
    assert not do_banco.fila and not anthropic.pedidos
    assert roda(do_banco, s3, anthropic, agora=mais_tarde(1))["enviado"]["envio"] == "fila_vazia"


def test_o_resto_do_teto_do_dia_que_paga_menos_que_o_lote_minimo_nao_envia_nada():
    do_banco, s3, anthropic = BancoDasDuvidas(N + 3), S3Falso(), AnthropicFalso()
    por_par = max(lote.custo_maximo(lote.pedido_do_par(duvida, criterio.TEXTO)) for duvida in do_banco.fila)
    # O relógio já reservou quase tudo no dia: sobra o custo de N - 1 dúvidas e meia.
    gasto = round(2.0 - (N - 0.5) * por_par, 6)
    do_dia = {"dia": f"{AGORA:%Y-%m-%d}", "custo_maximo_em_dolares": gasto, "chamadas": 40, "rota": "anthropic"}
    s3.put_object(cfg().balde, leitura.CHAVE_DA_SEGUNDA_LEITURA, json.dumps({"relogio_no_dia": do_dia}).encode("utf-8"))
    resposta = roda(do_banco, s3, anthropic)
    enviado = resposta["enviado"]
    assert (enviado["envio"], enviado["pares_do_lote"]) == ("parou_no_teto", 0) and _lotes(resposta) == (0, 0, 0)
    assert resposta["duvidas_esperando_juntar"] == 0 and enviado["ja_gasto_no_dia_em_dolares"] == gasto
    assert not anthropic.pedidos and _contador(s3)["relogio_no_dia"] == do_dia and lote.CHAVE_DO_ESTADO not in s3.arquivos
    # No dia seguinte o teto recomeça e o lote sai com a fila inteira.
    amanha = roda(do_banco, s3, anthropic, agora=AGORA + timedelta(days=1))
    assert _lotes(amanha) == (1, 0, 1) and amanha["enviado"]["pares_do_lote"] == N + 3


def test_o_teto_de_2_dolares_por_dia_conta_o_custo_reservado_no_contador_do_relogio():
    do_banco, s3, anthropic = BancoDasDuvidas(120), S3Falso(), AnthropicFalso()
    primeira = roda(do_banco, s3, anthropic)
    enviado = primeira["enviado"]
    por_par, cabem = enviado["custo_maximo_por_par_em_dolares"], enviado["pares_do_lote"]
    assert 0 < cabem < 120 and enviado["custo_maximo_do_lote_em_dolares"] <= 2.0 < (cabem + 1) * por_par + 1e-3
    # No lote cabem mais dúvidas por dia que na chamada direta, que reservava o preço cheio.
    forte = rota_do_modelo.rota_forte()
    assert cabem > int(2.0 / rota_do_modelo.custo_maximo(forte, leitura.corpo_direto(forte, par(1), criterio.TEXTO)))
    # Na hora seguinte o lote é colhido, e o que sobrou do dia não paga outro pedido: nada é enviado.
    anthropic.termina(PRIMEIRO)
    segunda = roda(do_banco, s3, anthropic, agora=mais_tarde(1))
    assert _lotes(segunda) == (0, 1, 0) and segunda["enviado"]["envio"] == "parou_no_teto"
    assert segunda["enviado"]["ja_gasto_no_dia_em_dolares"] == pytest.approx(cabem * por_par, abs=1e-3)
    assert anthropic.enviados() == 1 and len(do_banco.fila) == 120 - cabem
    # No dia seguinte o contador recomeça do zero.
    amanha = AGORA + timedelta(days=1)
    terceira = roda(do_banco, s3, anthropic, agora=amanha)
    assert _lotes(terceira) == (1, 0, 1) and terceira["enviado"]["ja_gasto_no_dia_em_dolares"] == 0
    do_dia = _contador(s3)["relogio_no_dia"]
    assert (do_dia["dia"], do_dia["chamadas"]) == (f"{amanha:%Y-%m-%d}", terceira["enviado"]["pares_do_lote"])


def test_a_passada_a_mao_nao_gasta_o_dia_do_relogio_e_nao_le_o_par_que_esta_no_lote():
    do_banco, s3, anthropic = BancoDasDuvidas(40), S3Falso(), AnthropicFalso()
    a_mao, _, modelo = le({**SEGUNDA, leitura.CAMPO_DO_TETO: 45}, do_banco, s3=s3)
    assert a_mao["leitura"] == "leu" and len(modelo.pedidos) == 40 and set(_contador(s3)) == {"direto_no_dia"}
    gasto_a_mao = _contador(s3)["direto_no_dia"]["custo_maximo_em_dolares"]
    assert gasto_a_mao > 2.0
    # No mesmo dia o lote do relógio sai com os US$ 2,00 dele inteiros, e o gasto da passada à mão fica como estava.
    do_banco.fila = duvidas(40, 45)
    do_relogio = roda(do_banco, s3, anthropic)
    assert _lotes(do_relogio) == (1, 0, 1) and do_relogio["enviado"]["ja_gasto_no_dia_em_dolares"] == 0
    contador = _contador(s3)
    assert contador["direto_no_dia"]["custo_maximo_em_dolares"] == gasto_a_mao
    assert contador["relogio_no_dia"]["custo_maximo_em_dolares"] == pytest.approx(
        do_relogio["enviado"]["custo_maximo_do_lote_em_dolares"])
    # Com o lote pendente chegam duas dúvidas novas. A passada à mão lê só as duas: as cinco do lote já foram.
    do_banco.fila = do_banco.fila + duvidas(45, 47)
    a_mao, _, modelo = le({**SEGUNDA, leitura.CAMPO_DO_TETO: 45}, do_banco, s3=s3)
    assert a_mao["pares_lidos"] == 2 and len(modelo.pedidos) == 2 and len(do_banco.fila) == 5
    assert {gravada["chave_origem"] for gravada in do_banco.gravadas[-2:]} == {par(45)["chave_origem"],
                                                                              par(46)["chave_origem"]}
    assert _contador(s3)["relogio_no_dia"] == contador["relogio_no_dia"]
    # A colheita grava as cinco, e cada dúvida foi uma vez só ao modelo forte.
    anthropic.termina(PRIMEIRO)
    colhida = roda(do_banco, s3, anthropic, agora=mais_tarde(1))
    assert colhida["colhido"]["gravadas"] == 5 and not do_banco.fila
    chaves = [gravada["chave_origem"] for gravada in do_banco.gravadas]
    assert len(chaves) == len(set(chaves)) == 47
    assert len(modelo.pedidos) + sum(len(criado["requests"]) for criado in anthropic.lotes.values()) == 7


def test_o_envio_sem_resposta_nao_paga_um_segundo_lote_pelos_mesmos_pares():
    do_banco, s3, anthropic = BancoDasDuvidas(N), S3Falso(), AnthropicFalso()
    anthropic.perde_a_resposta = True
    with pytest.raises(leitura.LeituraParada, match="o envio do lote parou com erro"):
        roda(do_banco, s3, anthropic)
    estado = _estado(s3)
    assert "lote" not in estado and len(estado["enviando"]["pares"]) == N
    reservado = _contador(s3)["relogio_no_dia"]["custo_maximo_em_dolares"]
    assert reservado > 0
    # Os pares do envio sem resposta não vão ao modelo pela chamada à mão.
    a_mao, _, modelo = le(SEGUNDA, do_banco, s3=s3)
    assert a_mao["pares_lidos"] == 0 and not modelo.pedidos
    # A rodada seguinte acha o lote na lista da Anthropic, adota e não envia outro.
    anthropic.perde_a_resposta = False
    seguinte = roda(do_banco, s3, anthropic, agora=mais_tarde(1))
    assert seguinte["envio_recuperado"] == PRIMEIRO and _lotes(seguinte) == (0, 0, 1)
    assert anthropic.enviados() == 1 and _estado(s3)["lote"]["achado_na_lista"] is True
    assert _contador(s3)["relogio_no_dia"]["custo_maximo_em_dolares"] == reservado
    anthropic.termina(PRIMEIRO)
    colhida = roda(do_banco, s3, anthropic, agora=mais_tarde(2))
    assert colhida["colhido"]["gravadas"] == N and len(anthropic.lotes) == 1 and not do_banco.fila


def test_o_envio_recusado_pela_anthropic_volta_para_a_fila_e_o_custo_reservado_continua_contado():
    do_banco, s3, anthropic = BancoDasDuvidas(N), S3Falso(), AnthropicFalso()
    anthropic.falha["POST"] = rota_do_modelo.ErroDaRota("Anthropic: HTTP 529 overloaded_error: cheio")
    with pytest.raises(leitura.LeituraParada, match="HTTP 529"):
        roda(do_banco, s3, anthropic)
    assert not anthropic.lotes and len(_estado(s3)["enviando"]["pares"]) == N
    # A lista da Anthropic não tem lote daquele envio: os pares voltam, e a mesma rodada envia de novo.
    del anthropic.falha["POST"]
    seguinte = roda(do_banco, s3, anthropic, agora=mais_tarde(1))
    assert seguinte["envio_sem_lote"] == AGORA.isoformat(timespec="seconds") and _lotes(seguinte) == (1, 0, 1)
    assert len(anthropic.lotes) == 1 and "enviando" not in _estado(s3)
    assert _contador(s3)["relogio_no_dia"]["chamadas"] == 2 * N  # as duas tentativas ficam reservadas no dia
    # O lote de outro envio (outro número de pedidos, ou criado fora da janela) não é adotado.
    enviando = {"desde": AGORA.isoformat(timespec="seconds"),
                "pares": {f"par-{numero:04d}": {} for numero in range(N - 1)}}
    assert lote.acha_o_lote_do_envio(anthropic, enviando, set()) is None
    enviando["pares"]["par-9999"] = {}
    assert lote.acha_o_lote_do_envio(anthropic, enviando, set()) == PRIMEIRO
    assert lote.acha_o_lote_do_envio(anthropic, enviando, {PRIMEIRO}) is None
    antigo = {**enviando, "desde": (AGORA - timedelta(hours=1)).isoformat(timespec="seconds")}
    assert lote.acha_o_lote_do_envio(anthropic, antigo, set()) is None


def test_sem_tempo_de_funcao_a_rodada_nao_pergunta_nem_envia():
    do_banco, s3, anthropic = BancoDasDuvidas(N), S3Falso(), AnthropicFalso()
    curto = lote.TEMPO_MINIMO_EM_SEGUNDOS - 1
    resposta = roda(do_banco, s3, anthropic, resta=curto)
    assert resposta["parou_no_tempo"] is True and _lotes(resposta) == (0, 0, 0)
    assert not anthropic.pedidos and not do_banco.pedidos
    roda(do_banco, s3, anthropic)
    anthropic.termina(PRIMEIRO)
    resposta = roda(do_banco, s3, anthropic, agora=mais_tarde(1), resta=curto)
    assert resposta["parou_no_tempo"] is True and _lotes(resposta) == (0, 0, 1)
    assert len(anthropic.pedidos) == 1 and not do_banco.gravadas


def test_com_a_chamada_a_mao_lendo_a_fila_o_relogio_nao_envia():
    do_banco, s3, anthropic = BancoDasDuvidas(3), S3Falso(), AnthropicFalso()
    lendo = AGORA.isoformat(timespec="seconds")
    s3.put_object(cfg().balde, leitura.CHAVE_DA_SEGUNDA_LEITURA, json.dumps({"lendo_desde": lendo}).encode("utf-8"))
    assert roda(do_banco, s3, anthropic) == {"ok": True, "leitura": "outra_chamada_em_curso", "lendo_desde": lendo}
    assert not anthropic.pedidos and not do_banco.pedidos


def test_a_rodada_do_relogio_faz_a_leitura_diaria_e_depois_o_lote_e_a_chamada_a_mao_nao(monkeypatch):
    chamadas = []

    def diaria(ev, *resto):
        chamadas.append(ev)
        return {"ok": True, "teste": False, "leitura": "leu"}

    monkeypatch.setattr(leitura, "roda", diaria)
    do_banco, relogio, anthropic = BancoDasDuvidas(N), RelogioFalso(), AnthropicFalso()
    modelo = ModeloFalso(relogio)
    argumentos = (S3Falso(), do_banco, LoteFalso(), AGORA, modelo, relogio.ritmo())
    resposta = leitura.roda_as_duas({"op": "roda"}, cfg(), *argumentos, anthropic)
    assert resposta["leitura"] == "leu" and _lotes(resposta["segunda_leitura"]) == (1, 0, 1)
    assert not modelo.pedidos  # na rodada do relógio o modelo forte não é chamado direto
    # Com a leitura desligada, na chamada à mão e sem o pedido HTTP dos lotes, só a rodada pedida acontece.
    antes, pedidos = len(do_banco.pedidos), len(anthropic.pedidos)
    for ev, config in (({"op": "roda"}, cfg(ligada=False)), ({"teste": True}, cfg()), ({"op": "ensaio"}, cfg()),
                       ({leitura.CAMPO_DO_TETO: 3}, cfg()), (SEGUNDA, cfg())):
        assert "segunda_leitura" not in leitura.roda_as_duas(ev, config, *argumentos, anthropic)
    assert "segunda_leitura" not in leitura.roda_as_duas({"op": "roda"}, cfg(), *argumentos)
    assert len(do_banco.pedidos) == antes and len(anthropic.pedidos) == pedidos and len(chamadas) == 7


def test_a_leitura_diaria_que_para_com_erro_nao_impede_o_lote_e_o_erro_sobe_no_fim(monkeypatch):
    def cai(*argumentos):
        raise leitura.LeituraParada("trabalho_nao_acabou: o trabalho do lote terminou em Failed")

    monkeypatch.setattr(leitura, "roda", cai)
    do_banco, relogio, anthropic = BancoDasDuvidas(N), RelogioFalso(), AnthropicFalso()
    with pytest.raises(leitura.LeituraParada, match="trabalho_nao_acabou"):
        leitura.roda_as_duas({"op": "roda"}, cfg(), S3Falso(), do_banco, LoteFalso(), AGORA, ModeloFalso(relogio),
                             relogio.ritmo(), anthropic)
    assert len(anthropic.lotes) == 1  # o lote da segunda leitura saiu antes de o erro subir
    # Os dois erros sobem juntos quando o lote também para.
    anthropic.falha["consulta"] = rota_do_modelo.ErroDaRota("Anthropic: HTTP 500 api_error: caiu")
    s3 = S3Falso()
    roda(do_banco, s3, anthropic)
    with pytest.raises(leitura.LeituraParada, match="trabalho_nao_acabou.*segunda leitura: .*não foi colhido"):
        leitura.roda_as_duas({"op": "roda"}, cfg(), s3, do_banco, LoteFalso(), mais_tarde(1), ModeloFalso(relogio),
                             relogio.ritmo(), anthropic)


def test_o_pedido_dos_lotes_leva_o_tempo_de_cada_passo_e_o_do_ensaio_continua_o_mesmo(monkeypatch):
    vistos = []

    def pede(chave, metodo, url, corpo=None, **nomeados):
        vistos.append((chave, metodo, nomeados))
        return b"{}"

    class Parametros:
        def get_parameter(self, Name, WithDecryption):
            return {"Parameter": {"Value": " chave-de-teste "}}

    monkeypatch.setattr(ensaio, "pede_a_anthropic", pede)
    pedir = ensaio.cliente_da_anthropic(lambda servico: Parametros(), cfg())
    pedir("GET", ensaio.URL_DOS_LOTES, tempo=lote.TEMPO_DA_CONSULTA_EM_SEGUNDOS)
    pedir("GET", ensaio.URL_DOS_LOTES)
    assert vistos == [("chave-de-teste", "GET", {"tempo": 20}), ("chave-de-teste", "GET", {})]


def test_o_modulo_vai_na_imagem_e_a_entrada_da_funcao_passa_o_pedido_dos_lotes_ao_relogio():
    docker = (RAIZ / "carga_mapa" / "Dockerfile").read_text(encoding="utf-8")
    copia = next(linha for linha in docker.splitlines()
                 if linha.startswith("COPY") and "leitura_do_modelo.py" in linha)
    assert "segunda_em_lote.py" in copia.split() and "ensaio_em_lote.py" in copia.split()
    entrada = inspect.getsource(leitura.handler)
    assert "dos_lotes = ensaio_em_lote.cliente_da_anthropic(" in entrada and "dos_lotes)" in entrada
    do_relogio = inspect.getsource(leitura.roda_as_duas)
    assert "segunda_em_lote.roda_do_relogio(" in do_relogio and "segunda_leitura(" not in do_relogio
    # Os estados não se misturam: o do lote do relógio fica num arquivo só dele.
    assert lote.CHAVE_DO_ESTADO not in (leitura.CHAVE_DO_ESTADO, leitura.CHAVE_DA_SEGUNDA_LEITURA,
                                        leitura.CHAVE_DO_ENSAIO, ensaio.CHAVE_DO_ESTADO)
    assert leitura.TETO_DA_SEGUNDA_LEITURA_EM_DOLARES == 2.0


# ---------- o lote de prova ----------

class BancoComLidas(BancoDasDuvidas):
    """A função do banco com a fila das dúvidas e a amostra das que o modelo forte já leu (só leitura)."""

    def __init__(self, duvidas: int = 0, lidas: int = 8):
        super().__init__(duvidas)
        self.lidas = [{**par(100 + numero), "no_banco": {"classificacao": "fora", "em_duvida": numero % 2 == 0,
                                                         "origem": "modelo_forte",
                                                         "classificada_por": "claude-fable-5-2"}}
                      for numero in range(lidas)]

    def __call__(self, pedido: dict) -> dict:
        if pedido["op"] != ensaio.OPERACAO_DA_AMOSTRA:
            return super().__call__(pedido)
        self.pedidos.append(pedido)
        return {"versao_do_criterio": criterio.VERSAO, "criterio": criterio.TEXTO, "lidas_pelo_modelo_forte": 697,
                "resolvidas": 418, "em_duvida": 279, "pares": self.lidas[:pedido["limite"]], "regua_por_produto": {}}


PROVA = {"op": "prova_do_lote"}


def prova(do_banco, s3, anthropic, ev=None, agora=AGORA, config=None, resta: float = 100_000.0) -> dict:
    return lote.prova(ev or PROVA, config or cfg(), s3, do_banco, anthropic, agora, RelogioFalso(resta).ritmo())


def _resultado(s3: S3Falso, ident: str) -> dict:
    return json.loads(s3.arquivos[f"{lote.PASTA_DA_PROVA}/resultado_{ident}.json"])


def test_o_lote_de_prova_envia_pelo_caminho_de_todo_dia_as_duvidas_que_o_modelo_forte_ja_leu():
    do_banco, s3, anthropic = BancoComLidas(), S3Falso(), AnthropicFalso()
    resposta = prova(do_banco, s3, anthropic)
    assert resposta["ok"] and resposta["prova"] is True and resposta["leitura"] == "prova_do_lote"
    assert (resposta["envio"], resposta["lotes_enviados"]) == ("enviado", 1)
    assert resposta["resultado"] == f"{lote.PASTA_DA_PROVA}/resultado_{PRIMEIRO}.json"
    enviado = resposta["enviado"]
    assert (enviado["prova"], enviado["lote"], enviado["pares_do_lote"]) == (True, PRIMEIRO, N)
    assert enviado["lidas_pelo_modelo_forte_no_banco"] == 697 and "duvidas_que_esperavam_o_modelo_forte" not in enviado
    # O único pedido à função do banco é a amostra, que só lê. A fila das dúvidas não é lida.
    assert do_banco.pedidos == [{"op": "classificacoes.lidas_pelo_modelo_forte", "limite": N}]
    # O pedido de cada par é o de todo dia: o Fable, o critério em cache e o mesmo max_tokens.
    assert anthropic.pedidos == [("POST", ensaio.URL_DOS_LOTES)]
    pedidos = anthropic.lotes[PRIMEIRO]["requests"]
    assert [pedido["params"] for pedido in pedidos] == [lote.pedido_do_par(lida, criterio.TEXTO)
                                                        for lida in do_banco.lidas[:N]]
    assert all(pedido["params"]["system"][0]["cache_control"] == {"type": "ephemeral"} for pedido in pedidos)
    # A mesma reserva de custo, no mesmo contador do relógio e contra o mesmo teto.
    do_dia = _contador(s3)["relogio_no_dia"]
    reservado = sum(lote.custo_maximo(pedido["params"]) for pedido in pedidos)
    assert (do_dia["chamadas"], enviado["teto_em_dolares"], enviado["contador_do_dia"]) == (N, 2.0, "relogio_no_dia")
    assert do_dia["custo_maximo_em_dolares"] == pytest.approx(reservado, abs=1e-6)
    # O lote fica no mesmo estado, com o aviso de prova e a resposta que está no banco ao lado de cada par.
    do_estado = _estado(s3)["lote"]
    assert (do_estado["id"], do_estado["prova"], len(do_estado["pares"])) == (PRIMEIRO, True, N)
    assert do_estado["pares"]["par-0000"]["no_banco"] == do_banco.lidas[0]["no_banco"]


def test_a_rodada_do_relogio_colhe_o_lote_de_prova_sem_gravar_nada_no_banco():
    do_banco, s3, anthropic = BancoComLidas(), S3Falso(), AnthropicFalso()
    prova(do_banco, s3, anthropic)
    do_banco.fila = duvidas(0, N)  # dúvidas de verdade chegam à fila enquanto o lote de prova está pendente
    pendente = roda(do_banco, s3, anthropic, agora=mais_tarde(1))
    assert _lotes(pendente) == (0, 0, 1) and pendente["pendente"]["lote"] == PRIMEIRO and len(do_banco.pedidos) == 1
    anthropic.textos = {"par-0001": DUVIDA}
    anthropic.termina(PRIMEIRO)
    colhida = roda(do_banco, s3, anthropic, agora=mais_tarde(2))
    colhido = colhida["colhido"]
    assert (colhido["prova"], colhido["gravou_no_banco"], colhido["lote"]) == (True, False, PRIMEIRO)
    assert (colhido["respostas_lidas"], colhido["voltaram_para_a_fila"], colhido["gravadas"]) == (N, 0, 0)
    assert (colhido["respostas_sem_duvida"], colhido["respostas_em_duvida"]) == (N - 1, 1)
    assert colhido["pares_que_leram_do_cache"] == N and colhido["custo_medido_por_duvida_em_dolares"] > 0
    assert "linhas_da_prova" not in colhido
    # A função do banco não recebeu nenhuma gravação: a classificação que vale não muda.
    assert "classificacoes.gravar_do_modelo_forte" not in do_banco.ops() and not do_banco.gravadas
    # O resultado da prova fica num arquivo do bucket, com uma linha por par.
    arquivo = _resultado(s3, PRIMEIRO)
    assert colhido["resultado"] == f"{lote.PASTA_DA_PROVA}/resultado_{PRIMEIRO}.json"
    assert arquivo["prova"] is True and arquivo["gravou_no_banco"] is False and len(arquivo["linhas"]) == N
    assert [linha["chave_origem"] for linha in arquivo["linhas"]] == [lida["chave_origem"]
                                                                     for lida in do_banco.lidas[:N]]
    assert arquivo["linhas"][0]["no_banco"] == do_banco.lidas[0]["no_banco"]
    assert (arquivo["linhas"][0]["categoria"], arquivo["linhas"][1]["duvida"]) == ("licenca", True)
    estado = _estado(s3)
    assert estado["ultimo_colhido"]["lote"] == PRIMEIRO and estado["ultimo_colhido"]["prova"] is True
    # Na mesma rodada as dúvidas de verdade saem no lote seguinte, que não é de prova e é gravado como sempre.
    assert _lotes(colhida) == (1, 1, 1) and "prova" not in colhida["enviado"] and "prova" not in estado["lote"]
    assert len(do_banco.fila) == N
    anthropic.textos = {}
    anthropic.termina("msgbatch_0002")
    seguinte = roda(do_banco, s3, anthropic, agora=mais_tarde(3))
    assert "prova" not in seguinte["colhido"] and seguinte["colhido"]["gravadas"] == N and not do_banco.fila
    assert {gravada["chave_origem"] for gravada in do_banco.gravadas} == {par(numero)["chave_origem"]
                                                                          for numero in range(N)}
    assert f"{lote.PASTA_DA_PROVA}/resultado_msgbatch_0002.json" not in s3.arquivos
    assert "prova" not in _estado(s3)["ultimo_colhido"]


def test_o_envio_de_prova_que_fica_sem_resposta_e_recuperado_e_continua_sendo_de_prova():
    do_banco, s3, anthropic = BancoComLidas(), S3Falso(), AnthropicFalso()
    anthropic.perde_a_resposta = True
    with pytest.raises(leitura.LeituraParada, match="prova do lote: o envio parou com erro"):
        prova(do_banco, s3, anthropic)
    assert _estado(s3)["enviando"]["prova"] is True
    anthropic.perde_a_resposta = False
    recuperada = roda(do_banco, s3, anthropic, agora=mais_tarde(1))
    assert recuperada["envio_recuperado"] == PRIMEIRO and _estado(s3)["lote"]["prova"] is True
    anthropic.termina(PRIMEIRO)
    colhida = roda(do_banco, s3, anthropic, agora=mais_tarde(2))
    assert colhida["colhido"]["prova"] is True and not do_banco.gravadas and anthropic.enviados() == 1
    assert len(_resultado(s3, PRIMEIRO)["linhas"]) == N


def test_a_prova_nao_envia_com_lote_pendente_leitura_desligada_campo_a_mais_teto_gasto_ou_amostra_curta():
    # Com um lote de verdade pendente, e com um lote de prova pendente: é um lote por vez.
    do_banco, s3, anthropic = BancoComLidas(duvidas=N), S3Falso(), AnthropicFalso()
    roda(do_banco, s3, anthropic)
    resposta = prova(do_banco, s3, anthropic, agora=mais_tarde(1))
    assert (resposta["envio"], resposta["lote"], resposta["pendente_e_prova"]) == ("lote_pendente", PRIMEIRO, False)
    assert resposta["lotes_enviados"] == 0 and anthropic.enviados() == 1
    assert ensaio.OPERACAO_DA_AMOSTRA not in do_banco.ops()
    do_banco, s3, anthropic = BancoComLidas(), S3Falso(), AnthropicFalso()
    prova(do_banco, s3, anthropic)
    repetida = prova(do_banco, s3, anthropic, agora=mais_tarde(1))
    assert (repetida["envio"], repetida["pendente_e_prova"]) == ("lote_pendente", True) and anthropic.enviados() == 1
    # Campo a mais no evento e leitura desligada: recusada antes de qualquer pedido.
    for ev, config in (({**PROVA, "pares": 50}, cfg()), (PROVA, cfg(ligada=False))):
        do_banco, s3, anthropic = BancoComLidas(), S3Falso(), AnthropicFalso()
        recusada = prova(do_banco, s3, anthropic, ev=ev, config=config)
        assert (recusada["ok"], recusada["envio"], recusada["prova"]) == (False, "prova_recusada", True)
        assert not do_banco.pedidos and not anthropic.pedidos and not s3.arquivos
    # O teto do dia sem espaço para o lote mínimo, a chamada à mão em curso, a amostra curta e o tempo curto.
    do_banco, s3, anthropic = BancoComLidas(), S3Falso(), AnthropicFalso()
    do_dia = {"dia": f"{AGORA:%Y-%m-%d}", "custo_maximo_em_dolares": 1.99, "chamadas": 52, "rota": "anthropic"}
    s3.put_object(cfg().balde, leitura.CHAVE_DA_SEGUNDA_LEITURA, json.dumps({"relogio_no_dia": do_dia}).encode("utf-8"))
    assert prova(do_banco, s3, anthropic)["envio"] == "parou_no_teto" and _contador(s3)["relogio_no_dia"] == do_dia
    s3 = S3Falso()
    lendo = AGORA.isoformat(timespec="seconds")
    s3.put_object(cfg().balde, leitura.CHAVE_DA_SEGUNDA_LEITURA, json.dumps({"lendo_desde": lendo}).encode("utf-8"))
    assert prova(do_banco, s3, anthropic)["envio"] == "outra_chamada_em_curso"
    assert prova(BancoComLidas(lidas=N - 1), S3Falso(), anthropic)["envio"] == "sem_amostra"
    assert prova(do_banco, S3Falso(), anthropic, resta=lote.TEMPO_MINIMO_EM_SEGUNDOS - 1)["envio"] == "parou_no_tempo"
    assert not anthropic.pedidos


def test_a_entrada_da_funcao_manda_o_evento_de_prova_para_a_prova_do_lote():
    assert leitura.OP_DA_PROVA_DO_LOTE == "prova_do_lote" == PROVA["op"]
    entrada = inspect.getsource(leitura.handler)
    assert 'elif ev.get("op") == OP_DA_PROVA_DO_LOTE:' in entrada and "segunda_em_lote.prova(ev, cfg," in entrada
    # A colheita do lote de prova não tem caminho para a função do banco.
    colheita = inspect.getsource(lote.colhe)
    assert "range(0, 0 if prova else len(itens)" in colheita
    assert lote.PASTA_DA_PROVA.startswith("modelo/entrada/leitura-diaria/") and lote.PASTA_DA_PROVA != ensaio.PASTA
