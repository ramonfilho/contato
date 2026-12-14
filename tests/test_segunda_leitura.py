"""A segunda leitura (carga_mapa/leitura_do_modelo.py, segunda_leitura, e as operações
classificacoes.duvidas_para_o_modelo_forte e classificacoes.gravar_do_modelo_forte da função do banco), de 13/12/2026.

Palavras do Ramon, 13/12/2026: "Hoje, e depois todo dia. Pode ir de fable direto." Os testes rodam sem a nuvem e sem
modelo nenhum. Eles conferem que cada dúvida passa uma vez pelo modelo forte, pela rota da Anthropic, que o teto do dia
é somado antes de cada chamada, que só a chamada à mão aceita o teto de até US$ 45, que o ensaio não grava e que só a
dúvida que o modelo forte também não decide chega à pessoa.
"""
import json

import pytest

from carga_mapa import leitura_do_modelo as leitura
from carga_mapa import rota_do_modelo
from contato import classificacao_do_contrato as classificacao
from contato import criterio_da_classificacao as criterio
from contato.publicacao import PedidoInvalido
from tests.test_duvidas_da_classificacao import CHAVES, HORA, _linha, con, linha_do_modelo, pedir_ao_banco  # noqa: F401
from tests.test_leitura_direta import ModeloFalso, RelogioFalso
from tests.test_leitura_do_modelo import AGORA, LoteFalso, S3Falso, cfg, par

SEGUNDA = {"op": "segunda_leitura"}
DUVIDA = '{"categoria": "modulo", "duvida": true, "motivo": "o objeto não diz se é o sistema inteiro"}'
REGUA = {categoria: criterio.classificacao_da_categoria("ouvidoria", categoria) for categoria in criterio.CATEGORIAS}


class BancoDasDuvidas:
    """A função do banco: serve a fila das dúvidas que o modelo forte ainda não leu e tira dela o que ele gravou."""

    def __init__(self, duvidas: int = 5):
        self.fila = [{**par(i), "no_banco": {"classificacao": "fora", "em_duvida": True, "origem": "modelo_da_nuvem",
                                             "classificada_por": "modelo-da-nuvem-haiku-4-5"}} for i in range(duvidas)]
        self.pedidos: list[dict] = []
        self.gravadas: list[dict] = []

    def __call__(self, pedido: dict) -> dict:
        self.pedidos.append(pedido)
        if pedido["op"] == "classificacoes.duvidas_para_o_modelo_forte":
            return {"versao_do_criterio": criterio.VERSAO, "criterio": criterio.TEXTO,
                    "duvidas_sem_segunda_leitura": len(self.fila), "pares": self.fila[:pedido["limite"]],
                    "regua_por_produto": {"ouvidoria": REGUA}}
        assert pedido["op"] == "classificacoes.gravar_do_modelo_forte", pedido["op"]
        self.gravadas.extend(pedido["respostas"])
        lidas = {resposta["chave_origem"] for resposta in pedido["respostas"]}
        self.fila = [duvida for duvida in self.fila if duvida["chave_origem"] not in lidas]
        em_duvida = sum(1 for resposta in pedido["respostas"] if resposta["duvida"] or resposta["categoria"] is None)
        return {"gravadas": len(pedido["respostas"]), "em_duvida": em_duvida, "ja_tinham_resposta": 0,
                "sem_publicacao": 0}

    def ops(self) -> list[str]:
        return [pedido["op"] for pedido in self.pedidos]


def le(ev: dict, do_banco: BancoDasDuvidas, s3: S3Falso | None = None, modelo: ModeloFalso | None = None, agora=AGORA,
       config: leitura.Config | None = None):
    s3, relogio = s3 or S3Falso(), RelogioFalso()
    modelo = modelo or ModeloFalso(relogio)
    resposta = leitura.roda(ev, config or cfg(ligada=False), s3, do_banco, LoteFalso(), agora, modelo, relogio.ritmo())
    return resposta, s3, modelo


def _estado(s3: S3Falso) -> dict:
    return json.loads(s3.arquivos[leitura.CHAVE_DA_SEGUNDA_LEITURA])


def test_o_modelo_forte_e_o_fable_5_2_pela_rota_da_anthropic_com_o_preco_da_pagina_de_precos():
    forte = rota_do_modelo.rota_forte()
    assert (forte.nome, forte.modelo) == ("anthropic", "claude-fable-5-2") == ("anthropic", rota_do_modelo.MODELO_FORTE)
    assert (forte.preco_entrada_por_milhao, forte.preco_saida_por_milhao, forte.max_tokens) == (8.0, 40.0, 1024)
    # A conta do arquivo de custo de 13/12/2026: 3.216 tokens de entrada e 1.024 de saída dão US$ 0,066688 por par.
    assert rota_do_modelo.custo_medido(forte, 3216, 1024) == 0.066688
    assert classificacao.QUEM_E_O_MODELO_FORTE == rota_do_modelo.MODELO_FORTE
    assert (leitura.TETO_DA_SEGUNDA_LEITURA_EM_DOLARES, leitura.LIMITE_DA_SEGUNDA_LEITURA_EM_DOLARES) == (2.0, 45.0)


def test_a_segunda_leitura_le_cada_duvida_uma_vez_com_o_modelo_forte_e_grava_pelo_pedido_dele():
    do_banco, modelo = BancoDasDuvidas(5), ModeloFalso()
    modelo.textos = {2: DUVIDA}
    resposta, s3, modelo = le(SEGUNDA, do_banco, modelo=modelo)
    assert resposta["ok"] and resposta["leitura"] == "leu" and resposta["modelo"] == "claude-fable-5-2"
    assert (resposta["duvidas_que_esperavam_o_modelo_forte"], resposta["pares_lidos"]) == (5, 5)
    assert (resposta["resolvidas_pelo_modelo_forte"], resposta["continuam_em_duvida"]) == (4, 1)
    assert (resposta["teto_em_dolares"], resposta["origem_do_teto"]) == (2.0, "codigo")
    # Um par por chamada, pela rota da Anthropic, com o mesmo critério e o texto do contrato tratado como dado.
    assert len(modelo.pedidos) == 5
    assert all((rota.nome, rota.modelo) == ("anthropic", "claude-fable-5-2") for rota, _ in modelo.pedidos)
    pedido = modelo.pedidos[0][1]
    assert pedido["model"] == "claude-fable-5-2" and pedido["system"] == criterio.TEXTO
    assert leitura.AVISO_DE_DADO in json.dumps(pedido, ensure_ascii=False)
    # A função do banco só recebeu a fila das dúvidas e a gravação do modelo forte.
    assert do_banco.ops() == ["classificacoes.duvidas_para_o_modelo_forte", "classificacoes.gravar_do_modelo_forte"]
    assert len(do_banco.gravadas) == 5 and do_banco.gravadas[1]["duvida"] is True
    # O estado dela fica no arquivo dela, sem a trava, e o estado da leitura diária não é tocado.
    assert leitura.CHAVE_DO_ESTADO not in s3.arquivos
    do_dia = _estado(s3)["relogio_no_dia"]
    assert set(_estado(s3)) == {"relogio_no_dia"} and (do_dia["dia"], do_dia["chamadas"]) == ("2026-12-14", 5)
    assert resposta["contador_do_dia"] == "relogio_no_dia" == leitura.CAMPO_DO_DIA_DO_RELOGIO
    # A segunda chamada acha a fila vazia e não chama o modelo.
    de_novo, _, outro = le(SEGUNDA, do_banco, s3=s3)
    assert de_novo["pares_lidos"] == 0 and not outro.pedidos


def test_o_teto_de_2_dolares_por_dia_e_somado_antes_de_cada_chamada_e_so_a_chamada_a_mao_aceita_ate_45():
    do_banco = BancoDasDuvidas(60)
    resposta, s3, modelo = le(SEGUNDA, do_banco)
    por_par = resposta["custo_maximo_por_par_em_dolares"]
    cabem = int(2.0 / por_par)
    assert resposta["leitura"] == "parou_no_teto" and 0 < cabem < 60
    assert len(modelo.pedidos) == cabem and resposta["custo_maximo_das_chamadas_em_dolares"] <= 2.0
    # A segunda chamada do mesmo dia soma no mesmo gasto: nada cabe, e nenhuma chamada sai.
    resposta, _, modelo = le(SEGUNDA, do_banco, s3=s3)
    assert resposta["leitura"] == "parou_no_teto" and not modelo.pedidos
    assert resposta["ja_gasto_no_dia_em_dolares"] == pytest.approx(cabem * por_par, abs=1e-3)
    # O teto próprio acima do limite, o que não é número e o campo que não existe são recusados antes de tudo.
    antes = len(do_banco.pedidos)
    for errado in ({**SEGUNDA, leitura.CAMPO_DO_TETO: 45.01}, {**SEGUNDA, leitura.CAMPO_DO_TETO: True},
                   {**SEGUNDA, leitura.CAMPO_DO_TETO: 0}, {**SEGUNDA, "teste": True}, {**SEGUNDA, "modo": "lote"}):
        recusada, _, modelo = le(errado, do_banco, s3=s3)
        assert recusada["ok"] is False and not modelo.pedidos and len(do_banco.pedidos) == antes
        assert recusada["leitura"] in ("teto_recusado", "segunda_leitura_recusada")
    # A chamada à mão com o teto de US$ 45 lê o resto, somando no gasto do dia dela, que começa do zero.
    resposta, _, modelo = le({**SEGUNDA, leitura.CAMPO_DO_TETO: 45}, do_banco, s3=s3)
    assert resposta["leitura"] == "leu" and len(modelo.pedidos) == 60 - cabem and not do_banco.fila
    assert (resposta["teto_em_dolares"], resposta["origem_do_teto"]) == (45.0, "chamada_a_mao")
    assert (resposta["ja_gasto_no_dia_em_dolares"], resposta["contador_do_dia"]) == (0, "direto_no_dia")
    estado = _estado(s3)
    assert estado["direto_no_dia"]["custo_maximo_em_dolares"] == pytest.approx((60 - cabem) * por_par, abs=1e-3)
    assert estado["relogio_no_dia"]["custo_maximo_em_dolares"] == pytest.approx(cabem * por_par, abs=1e-3)
    assert 60 * por_par < 45
    # No dia seguinte o gasto do dia recomeça do zero.
    do_banco.fila = BancoDasDuvidas(1).fila
    resposta, _, modelo = le(SEGUNDA, do_banco, s3=s3, agora=AGORA.replace(day=AGORA.day + 1))
    assert resposta["ja_gasto_no_dia_em_dolares"] == 0 and len(modelo.pedidos) == 1


def _relogio(do_banco: BancoDasDuvidas, s3: S3Falso, agora=AGORA) -> tuple[dict, ModeloFalso]:
    """A rodada do relógio como a agenda chama: evento {"op": "roda"}, pela entrada roda_as_duas, com a leitura ligada
    e a leitura diária sem nenhum par para ler."""
    relogio = RelogioFalso()
    modelo = ModeloFalso(relogio)

    def banco(pedido: dict) -> dict:
        if pedido["op"] == "classificacoes.sem_resposta":
            return {"versao_do_criterio": criterio.VERSAO, "criterio": criterio.TEXTO, "pares": [], "proxima": None,
                    "le_a_compra_em_andamento": True, "sem_resposta": {"pares": 0, "publicacoes": 0}}
        return do_banco(pedido)

    resposta = leitura.roda_as_duas({"op": "roda"}, cfg(modo="direto", rota="anthropic"), s3, banco, LoteFalso(),
                                    agora, modelo, relogio.ritmo())
    return resposta["segunda_leitura"], modelo


def test_a_passada_a_mao_com_teto_proprio_nao_gasta_o_dia_do_relogio():
    # O caso de 14/12/2026: a passada à mão com teto de US$ 45 somou US$ 24,07 no gasto do dia, e o relógio das 08:05,
    # com teto de US$ 2,00, leu 0 pares e ficaria parado até a meia-noite.
    do_banco, s3 = BancoDasDuvidas(40), S3Falso()
    a_mao, _, modelo = le({**SEGUNDA, leitura.CAMPO_DO_TETO: 45}, do_banco, s3=s3)
    por_par = a_mao["custo_maximo_por_par_em_dolares"]
    assert a_mao["leitura"] == "leu" and len(modelo.pedidos) == 40 and 40 * por_par > 2.0
    assert set(_estado(s3)) == {"direto_no_dia"}  # a passada à mão continua registrada, no campo que já existia
    assert _estado(s3)["direto_no_dia"]["custo_maximo_em_dolares"] == pytest.approx(40 * por_par, abs=1e-3)
    # No mesmo dia o relógio lê as dúvidas novas com os US$ 2,00 dele inteiros.
    do_banco.fila = BancoDasDuvidas(5).fila
    do_relogio, modelo = _relogio(do_banco, s3)
    assert (do_relogio["leitura"], do_relogio["pares_lidos"], len(modelo.pedidos)) == ("leu", 5, 5)
    assert (do_relogio["ja_gasto_no_dia_em_dolares"], do_relogio["teto_em_dolares"]) == (0, 2.0)
    assert (do_relogio["origem_do_teto"], do_relogio["contador_do_dia"]) == ("codigo", "relogio_no_dia")
    estado = _estado(s3)
    assert estado["relogio_no_dia"]["custo_maximo_em_dolares"] == pytest.approx(5 * por_par, abs=1e-3)
    assert estado["direto_no_dia"]["custo_maximo_em_dolares"] == pytest.approx(40 * por_par, abs=1e-3)
    # A passada à mão seguinte do mesmo dia continua de onde a dela parou, sem somar o que o relógio gastou.
    do_banco.fila = BancoDasDuvidas(3).fila
    a_mao, _, _ = le({**SEGUNDA, leitura.CAMPO_DO_TETO: 45}, do_banco, s3=s3)
    assert a_mao["ja_gasto_no_dia_em_dolares"] == pytest.approx(40 * por_par, abs=1e-3) and a_mao["pares_lidos"] == 3
    assert _estado(s3)["relogio_no_dia"]["custo_maximo_em_dolares"] == pytest.approx(5 * por_par, abs=1e-3)


def test_o_relogio_para_no_teto_de_2_dolares_dele_e_a_passada_a_mao_para_no_teto_dela():
    do_banco, s3 = BancoDasDuvidas(60), S3Falso()
    primeira, modelo = _relogio(do_banco, s3)
    por_par = primeira["custo_maximo_por_par_em_dolares"]
    cabem = int(2.0 / por_par)
    assert primeira["leitura"] == "parou_no_teto" and len(modelo.pedidos) == cabem and 0 < cabem < 60
    assert _estado(s3)["relogio_no_dia"]["custo_maximo_em_dolares"] <= 2.0
    # A rodada da hora seguinte soma no mesmo gasto, e nenhuma chamada sai.
    segunda, modelo = _relogio(do_banco, s3, agora=AGORA.replace(hour=AGORA.hour + 1))
    assert segunda["leitura"] == "parou_no_teto" and not modelo.pedidos
    assert segunda["ja_gasto_no_dia_em_dolares"] == pytest.approx(cabem * por_par, abs=1e-3)
    # A passada à mão não ganha o que o relógio deixou de gastar: ela para no teto próprio dela.
    cabem_a_mao = int(1.0 / por_par)
    a_mao, _, modelo = le({**SEGUNDA, leitura.CAMPO_DO_TETO: 1}, do_banco, s3=s3)
    assert a_mao["leitura"] == "parou_no_teto" and len(modelo.pedidos) == cabem_a_mao
    repetida, _, modelo = le({**SEGUNDA, leitura.CAMPO_DO_TETO: 1}, do_banco, s3=s3)
    assert repetida["leitura"] == "parou_no_teto" and not modelo.pedidos
    assert len(do_banco.fila) == 60 - cabem - cabem_a_mao


def test_o_estado_de_antes_sem_o_campo_do_relogio_e_lido_sem_erro_e_o_relogio_comeca_do_zero():
    # O arquivo de estado como estava no bucket em 14/12/2026 às 08:05: só o campo antigo, com US$ 24,07 do dia.
    antigo = {"direto_no_dia": {"dia": "2026-12-14", "custo_maximo_em_dolares": 24.0662, "chamadas": 354,
                                "rota": "anthropic"}}
    do_banco, s3 = BancoDasDuvidas(11), S3Falso()
    s3.put_object(leitura_do_balde(), leitura.CHAVE_DA_SEGUNDA_LEITURA, json.dumps(antigo).encode("utf-8"))
    do_relogio, modelo = _relogio(do_banco, s3)
    assert (do_relogio["leitura"], do_relogio["pares_lidos"], len(modelo.pedidos)) == ("leu", 11, 11)
    assert do_relogio["ja_gasto_no_dia_em_dolares"] == 0 and not do_banco.fila
    estado = _estado(s3)
    assert estado["direto_no_dia"] == antigo["direto_no_dia"]  # o campo antigo não é migrado nem apagado
    assert (estado["relogio_no_dia"]["dia"], estado["relogio_no_dia"]["chamadas"]) == ("2026-12-14", 11)
    # A passada à mão do mesmo dia ainda lê o campo antigo como o gasto dela.
    do_banco.fila = BancoDasDuvidas(1).fila
    a_mao, _, _ = le({**SEGUNDA, leitura.CAMPO_DO_TETO: 45}, do_banco, s3=s3)
    assert a_mao["ja_gasto_no_dia_em_dolares"] == pytest.approx(24.0662, abs=1e-4) and a_mao["pares_lidos"] == 1


def test_a_virada_do_dia_zera_o_contador_do_relogio():
    do_banco, s3 = BancoDasDuvidas(60), S3Falso()
    hoje, _ = _relogio(do_banco, s3)
    lidos_hoje = hoje["pares_lidos"]
    assert hoje["leitura"] == "parou_no_teto" and lidos_hoje > 0
    amanha = AGORA.replace(day=AGORA.day + 1)
    do_dia_seguinte, modelo = _relogio(do_banco, s3, agora=amanha)
    assert do_dia_seguinte["ja_gasto_no_dia_em_dolares"] == 0 and len(modelo.pedidos) == lidos_hoje
    do_dia = _estado(s3)["relogio_no_dia"]
    assert (do_dia["dia"], do_dia["chamadas"]) == (f"{amanha:%Y-%m-%d}", lidos_hoje)


def test_a_chamada_repetida_enquanto_a_outra_le_nao_chama_o_modelo():
    do_banco, s3 = BancoDasDuvidas(3), S3Falso()
    s3.put_object(leitura_do_balde(), leitura.CHAVE_DA_SEGUNDA_LEITURA,
                  json.dumps({"lendo_desde": AGORA.isoformat(timespec="seconds")}).encode("utf-8"))
    resposta, _, modelo = le(SEGUNDA, do_banco, s3=s3)
    assert resposta == {"ok": True, "leitura": "outra_chamada_em_curso",
                        "lendo_desde": AGORA.isoformat(timespec="seconds")}
    assert not modelo.pedidos and not do_banco.pedidos


def leitura_do_balde() -> str:
    return cfg().balde


def test_o_erro_definitivo_do_modelo_forte_para_a_rodada_com_erro_e_solta_a_trava():
    do_banco, modelo = BancoDasDuvidas(3), ModeloFalso()
    modelo.falhas = {1: rota_do_modelo.ErroDaRota("o parâmetro da chave não foi lido: AccessDenied", definitivo=True)}
    s3 = S3Falso()
    with pytest.raises(leitura.LeituraParada, match="o modelo recusou a chamada pela rota anthropic"):
        le(SEGUNDA, do_banco, s3=s3, modelo=modelo)
    assert "lendo_desde" not in _estado(s3) and not do_banco.gravadas


def test_a_rodada_do_relogio_faz_a_leitura_diaria_e_depois_a_segunda_e_a_chamada_a_mao_nao(monkeypatch):
    chamadas = []

    def diaria(ev, *resto):
        chamadas.append(ev)
        return {"ok": True, "teste": False, "leitura": "leu"}

    monkeypatch.setattr(leitura, "roda", diaria)
    do_banco, relogio = BancoDasDuvidas(2), RelogioFalso()
    argumentos = (S3Falso(), do_banco, LoteFalso(), AGORA, ModeloFalso(relogio), relogio.ritmo())
    resposta = leitura.roda_as_duas({"op": "roda"}, cfg(), *argumentos)
    assert resposta["leitura"] == "leu" and resposta["segunda_leitura"]["resolvidas_pelo_modelo_forte"] == 2
    # Com a leitura desligada e na chamada à mão, só a rodada pedida acontece.
    antes = len(do_banco.pedidos)
    do_banco.fila = BancoDasDuvidas(2).fila
    for ev, config in (({"op": "roda"}, cfg(ligada=False)), ({"teste": True}, cfg()), ({"op": "ensaio"}, cfg()),
                       ({leitura.CAMPO_DO_TETO: 3}, cfg()), (SEGUNDA, cfg())):
        assert "segunda_leitura" not in leitura.roda_as_duas(ev, config, *argumentos)
    assert len(do_banco.pedidos) == antes


def test_a_leitura_diaria_que_para_com_erro_nao_impede_a_segunda_e_o_erro_sobe_no_fim(monkeypatch):
    def cai(*argumentos):
        raise leitura.LeituraParada("trabalho_nao_acabou: o trabalho do lote terminou em Failed")

    monkeypatch.setattr(leitura, "roda", cai)
    do_banco, relogio = BancoDasDuvidas(2), RelogioFalso()
    with pytest.raises(leitura.LeituraParada, match="trabalho_nao_acabou"):
        leitura.roda_as_duas({"op": "roda"}, cfg(), S3Falso(), do_banco, LoteFalso(), AGORA, ModeloFalso(relogio),
                             relogio.ritmo())
    assert len(do_banco.gravadas) == 2  # a segunda leitura rodou antes de o erro subir


def test_o_ensaio_da_segunda_leitura_rele_as_duvidas_sem_gravar_e_conta_quantas_o_modelo_forte_resolveria():
    do_banco, modelo = BancoDasDuvidas(12), ModeloFalso()
    modelo.textos = {1: DUVIDA, 2: "não sei dizer"}
    resposta, s3, modelo = le({"op": "ensaio", "leitura": "segunda", "pares": 10}, do_banco, modelo=modelo)
    assert do_banco.pedidos == [{"op": "classificacoes.duvidas_para_o_modelo_forte", "limite": 10}]
    assert resposta["ok"] and resposta["gravou_na_tabela"] is False and not do_banco.gravadas
    assert (resposta["leitura_ensaiada"], resposta["modelo"], resposta["rota"]) == ("segunda", "claude-fable-5-2", "anthropic")
    assert (resposta["pares_comparados"], resposta["duvidas_sem_segunda_leitura_no_banco"]) == (10, 12)
    assert (resposta["o_modelo_forte_resolveria"], resposta["continuariam_em_duvida"]) == (8, 2)
    assert all(rota.modelo == "claude-fable-5-2" for rota, _ in modelo.pedidos)
    # O ensaio não toca no estado da segunda leitura nem no da leitura diária, e o teto dele continua o de hoje.
    assert leitura.CHAVE_DA_SEGUNDA_LEITURA not in s3.arquivos and leitura.CHAVE_DO_ESTADO not in s3.arquivos
    for errado in ({"op": "ensaio", "leitura": "segunda", "rota": "amazon"}, {"op": "ensaio", "leitura": "terceira"}):
        recusado, _, modelo = le(errado, do_banco)
        assert recusado["leitura"] == "ensaio_recusado" and not modelo.pedidos
    acima, _, modelo = le({"op": "ensaio", "leitura": "segunda", leitura.CAMPO_DO_TETO: 45}, do_banco)
    assert acima["leitura"] == "teto_recusado" and not modelo.pedidos


def test_no_banco_o_que_o_modelo_forte_decide_vira_resposta_e_so_o_que_ele_nao_decide_chega_a_pessoa(con):  # noqa: F811
    # Os dois primeiros contratos voltam a ser dúvida do modelo da nuvem, ainda sem a segunda leitura.
    classificacao.gravar(con, [linha_do_modelo(CHAVES[0], origem="modelo_da_nuvem"),
                               linha_do_modelo(CHAVES[1], origem="modelo_da_nuvem")], agora=HORA)
    pedir = pedir_ao_banco(con)
    antes = pedir({"op": "classificacoes.duvidas_abertas"})
    assert (antes["total"], antes["esperam_o_modelo_forte"], antes["duvidas"]) == (0, 2, [])  # nada chega à pessoa ainda
    fila = pedir({"op": "classificacoes.duvidas_para_o_modelo_forte"})
    assert fila["duvidas_sem_segunda_leitura"] == 2 and [p["chave_origem"] for p in fila["pares"]] == list(CHAVES[:2])
    assert fila["pares"][0]["no_banco"]["em_duvida"] is True and "ouvidoria" in fila["regua_por_produto"]

    modelo, relogio = ModeloFalso(), RelogioFalso()
    modelo.textos = {2: DUVIDA}
    resposta = leitura.roda(SEGUNDA, cfg(ligada=False), S3Falso(), pedir, LoteFalso(), AGORA, modelo, relogio.ritmo())
    assert (resposta["resolvidas_pelo_modelo_forte"], resposta["continuam_em_duvida"]) == (1, 1)
    primeira, segunda = _linha(con, CHAVES[0]), _linha(con, CHAVES[1])
    assert (primeira["classificacao"], primeira["em_duvida"]) == ("produto_nosso", 0)
    assert (primeira["classificada_por"], primeira["origem"]) == ("claude-fable-5-2", "modelo_forte")
    assert (segunda["em_duvida"], segunda["classificada_por"], segunda["origem"]) == (1, "claude-fable-5-2", "modelo_forte")
    # Cada par passa pelo modelo forte uma vez só: a fila esvaziou, e a gravação repetida não troca a linha.
    assert pedir({"op": "classificacoes.duvidas_para_o_modelo_forte"})["duvidas_sem_segunda_leitura"] == 0
    repetida = {"fonte": "pncp", "chave_origem": CHAVES[1], "produto": "ouvidoria", "termo": "ouvidoria",
                "categoria": "licenca", "duvida": False, "motivo": "licença"}
    gravado = pedir({"op": "classificacoes.gravar_do_modelo_forte", "versao_do_criterio": criterio.VERSAO,
                     "respostas": [repetida]})
    assert (gravado["gravadas"], gravado["ja_tinham_resposta"]) == (0, 1) and _linha(con, CHAVES[1]) == segunda
    with pytest.raises(PedidoInvalido, match="vigente"):
        classificacao.gravar_do_modelo_forte(con, "2020-01-01", [repetida])
    # Só a dúvida que o modelo forte também não decidiu chega à pessoa.
    depois = pedir({"op": "classificacoes.duvidas_abertas"})
    assert (depois["total"], depois["esperam_o_modelo_forte"]) == (1, 0)
    assert [duvida["id"] for duvida in depois["duvidas"]] == [f"ouvidoria|ouvidoria|{CHAVES[1]}"]
