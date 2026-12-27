"""A leitura por IA das linhas sem ligação certa (passo 13, 18/12/2026). Nenhum teste chama modelo: a resposta é simulada."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from contato import leitura_da_ligacao as le
from contato import ligacao_do_plano as lig
from tests.test_ligacao_do_plano import (
    alvo,
    compras_gravadas,
    contratos_do_portal,
    contratos_gravados,
    linha,
    linhas_de_2026,
)


def resposta(veredito="certo", candidato=1, motivo="mesmo objeto e valor compatível"):
    return json.dumps({"veredito": veredito, "candidato": candidato, "motivo": motivo}, ensure_ascii=False)


def modelo_simulado(texto):
    """Uma `chamar` que anota o que recebeu e devolve sempre `texto`."""
    vistos = []

    def chamar(documento, entrada, bloco_fixo):
        vistos.append((documento, entrada, bloco_fixo))
        return SimpleNamespace(texto=texto)
    chamar.vistos = vistos
    return chamar


def cenario():
    l = linha()
    compra = alvo(chave="C-1", valor=400_000.0)
    contrato = alvo("contrato", chave="K-1", objeto="OUTRO TEXTO SEM PALAVRA EM COMUM", valor=399_000.0, chave_da_compra="C-1")
    return l, compra, contrato


def test_candidatos_ficam_em_cinco_no_mesmo_ano_sem_secretaria_contraria():
    l = linha()
    alvos = [alvo(chave=f"C-{n}", valor=100_000.0 + n) for n in range(8)]
    alvos += [alvo(chave="outra", unidade="SECRETARIA DE OBRAS"), alvo(chave="ano", data="2025-03-01"),
              alvo(chave="caro", valor=2_000_000.0)]
    escolhidos = le.candidatos_para_leitura(l, alvos)
    assert len(escolhidos) == 5
    assert not {"outra", "ano", "caro"} & {a.chave for a in escolhidos}


def test_o_pedido_leva_a_linha_e_os_candidatos_numerados():
    l, compra, _ = cenario()
    pedido = json.loads(le.montar_pedido(l, [compra]))
    assert pedido["linha_do_plano"]["valor"] == 1_000_000.0
    assert [c["numero"] for c in pedido["candidatos"]] == [1] and pedido["candidatos"][0]["tipo"] == "compra"


@pytest.mark.parametrize("texto", ["", "certo", "[]", resposta(candidato=9), resposta(candidato=None), resposta("talvez"),
                                   resposta("nenhum", 1), resposta(motivo=" "), '{"veredito":"certo"}',
                                   resposta(candidato=True)])
def test_resposta_fora_do_formato_e_rejeitada(texto):
    with pytest.raises(le.RespostaInvalida):
        le.ler_resposta(texto, 3)


def test_resposta_nenhum_e_valida_sem_candidato():
    assert le.ler_resposta(resposta("nenhum", None, "nada serve"), 3).veredito == "nenhum"


def test_certo_vira_ligacao_certa_como_modelo_e_leva_o_contrato_da_compra():
    l, compra, contrato = cenario()
    base = lig.ligar([l], [], [])
    chamar = modelo_simulado(resposta("certo", 1))
    r, rel = le.ler_as_linhas([l], base, [compra], [contrato], chamar, modelo="claude-haiku-5-5")
    por_tipo = {x.tipo_alvo: x for x in r.ligacoes}
    assert por_tipo["compra"].como == "modelo" and por_tipo["compra"].situacao == "certa"
    assert por_tipo["compra"].motivo["modelo"] == "claude-haiku-5-5" and por_tipo["compra"].motivo["motivo"]
    assert por_tipo["contrato"].como == "identificador" and por_tipo["contrato"].situacao == "certa"
    assert r.contar()["compra_modelo_certa"] == 1 and r.estado_por_linha[(l["id_pca"], 1)] == "contrato"
    assert chamar.vistos[0][0] == "P/2026#1" and (rel.lidas, rel.certo) == (1, 1)


def test_duvida_vira_duvida_e_nenhum_nao_grava_nada():
    l, compra, contrato = cenario()
    base = lig.ligar([l], [], [])
    r, rel = le.ler_as_linhas([l], base, [compra], [contrato], modelo_simulado(resposta("duvida", 1, "falta o valor")))
    assert {x.situacao for x in r.ligacoes} == {"duvida"} and r.estado_por_linha[("P/2026", 1)] == "em_duvida"
    r, rel = le.ler_as_linhas([l], base, [compra], [contrato], modelo_simulado(resposta("nenhum", None)))
    assert r.ligacoes == [] and rel.nenhum == 1


def test_linha_ja_certa_ou_ja_lida_nao_chama_o_modelo_e_resposta_invalida_deixa_a_linha_como_estava():
    l, compra, contrato = cenario()
    ja_certa = lig.ligar([l], [alvo(valor=1_000_000.0)], [])
    chamar = modelo_simulado(resposta())
    _, rel = le.ler_as_linhas([l], ja_certa, [compra], [contrato], chamar)
    assert chamar.vistos == [] and rel.puladas_ja_certas == 1
    base = lig.ligar([l], [], [])
    _, rel = le.ler_as_linhas([l], base, [compra], [contrato], chamar, ja_lidas=[("P/2026", 1)])
    assert chamar.vistos == []
    r, rel = le.ler_as_linhas([l], base, [compra], [contrato], modelo_simulado("não sei"))
    assert r.ligacoes == [] and rel.respostas_invalidas == 1


def test_a_primeira_falha_da_chamada_para_a_leitura_e_guarda_o_que_ja_foi_lido():
    linhas = [linha(numero_item=n) for n in (1, 2, 3)]
    compra = alvo(chave="C-1")
    base = lig.ligar(linhas, [], [])
    contagem = []

    def chamar(documento, entrada, bloco_fixo):
        contagem.append(documento)
        if len(contagem) == 2:
            raise RuntimeError("teto de gasto")
        return SimpleNamespace(texto=resposta("duvida", 1))
    r, rel = le.ler_as_linhas(linhas, base, [compra], [], chamar)
    assert rel.lidas == 1 and rel.parou_por == "P/2026#2: RuntimeError" and len(r.ligacoes) == 1


def test_a_porta_do_gateway_usa_a_tarefa_da_instancia_e_o_registro_da_linha():
    chamadas = []
    gateway = SimpleNamespace(chamar=lambda cfg, tarefa, entrada, **kw: chamadas.append((cfg, tarefa, entrada, kw)) or "ok")
    registros = []
    chamar = le.chamada_pelo_gateway("CFG", lambda doc: registros.append(doc) or f"registro-{doc}", gateway)
    assert chamar("P/2026#1", "pedido", "bloco") == "ok"
    cfg, tarefa, entrada, kw = chamadas[0]
    assert (cfg, tarefa, entrada) == ("CFG", "ligar_plano", "pedido")
    assert kw == {"bloco_fixo": "bloco", "registro": "registro-P/2026#1"} and registros == ["P/2026#1"]


PRECOS = {"modelos": {"claude-haiku-5-5": {"faixas": [
    {"ate_tokens_prompt": 100000, "entrada": 0.1, "saida": 0.5, "lote_entrada": 0.05, "lote_saida": 0.25},
    {"ate_tokens_prompt": None, "entrada": 0.2, "saida": 1.0, "lote_entrada": 0.1, "lote_saida": 0.5}]}}}


def test_custo_com_numeros_conferidos_a_mao_e_modelo_fora_da_tabela_e_dito():
    # 1 chamada: bloco de 300 letras e pedido de 600 letras = (100 + 200) tokens a 3 letras por token.
    custo = le.estimar_custo(["x" * 600], "claude-haiku-5-5", PRECOS, bloco_fixo="y" * 300, tokens_da_resposta=100)
    assert custo["tokens_de_entrada"] == 300
    assert custo["custo_normal_usd"] == round((300 * 0.1 + 100 * 0.5) / 1e6, 4)
    assert custo["custo_em_lote_usd"] == round((300 * 0.05 + 100 * 0.25) / 1e6, 4)
    assert le.estimar_custo(["x"], "modelo-novo", PRECOS) == {"modelo": "modelo-novo", "na_tabela": False, "chamadas": 1}


def test_as_580_linhas_de_contagem_viram_pedidos_e_o_custo_do_volume_inteiro_cabe_em_centavos():
    linhas = linhas_de_2026()
    alvos = [*[lig.alvo_da_compra(c) for c in compras_gravadas()], *contratos_gravados(), *contratos_do_portal()]
    pedidos = []
    com_candidato = 0
    for l in linhas:
        candidatos = le.candidatos_para_leitura(l, alvos)
        com_candidato += bool(candidatos)
        pedidos.append(le.montar_pedido(l, candidatos))
    assert len(pedidos) == 580 and 350 <= com_candidato <= 450  # medido: 403 linhas têm ao menos um candidato
    custo = le.estimar_custo(pedidos, "claude-haiku-5-5", PRECOS)
    assert custo["chamadas"] == 580 and 400_000 < custo["tokens_de_entrada"] < 520_000  # medido: 461.741 a 3 letras por token
    assert custo["custo_em_lote_usd"] < custo["custo_normal_usd"] < 1.0
