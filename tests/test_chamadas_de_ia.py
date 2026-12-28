"""O registro de cada chamada de IA do piloto (contato/chamadas_de_ia.py), com a API simulada: nenhum teste gasta token."""
import dataclasses

import psycopg
import pytest

from contato import chamadas_de_ia, config, db, limite, modelo
from contato.lambdas import compras_banco
from contato.modelo import FABLE, HAIKU, OPUS, SONNET, Uso
from contato.registro import PedidoInvalido
from tests.test_modelo import CAMINHO_MENSAGENS, ApiFalsa, mensagem

TAREFAS_DO_PILOTO = {
    "ler_plano": {"modelo": HAIKU, "max_tokens": 1024, "esforco": "low", "tipo": "leitura"},
    "redigir": {"modelo": OPUS, "max_tokens": 4096, "esforco": "medium", "tipo": "redacao"},
    "conferir": {"modelo": FABLE, "max_tokens": 2048, "esforco": "low", "tipo": "conferencia"},
}


@pytest.fixture
def api():
    falsa = ApiFalsa()
    yield falsa
    falsa.fechar()


@pytest.fixture(autouse=True)
def limite_livre(monkeypatch):
    monkeypatch.setattr(limite, "pode_chamar_modelo", lambda origem="job": (True, ""))


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    yield conexao
    conexao.close()


@pytest.fixture
def cfg():
    base = config.carregar("venda")
    return dataclasses.replace(base, dados={**base.dados, "modelo": {"tarefas": TAREFAS_DO_PILOTO}})


def registro(con, cfg, documento="plano_2027.pdf", passo="ler_plano"):
    return chamadas_de_ia.RegistroDoPiloto(con, passo=passo, documento=documento, tipos=modelo.tipos_das_tarefas(cfg))


def test_a_configuracao_da_instancia_acrescenta_tarefas_e_troca_o_modelo(cfg):
    tarefas = modelo.tarefas_da_instancia(cfg)
    assert tarefas["redigir"].modelo == OPUS and tarefas["conferir"].modelo == FABLE
    assert tarefas["classificar"].modelo == HAIKU  # a do codigo continua
    trocada = dataclasses.replace(cfg, dados={"modelo": {"tarefas": {"escrever_resposta": {"modelo": OPUS}}}})
    nova = modelo.tarefas_da_instancia(trocada)["escrever_resposta"]
    assert nova.modelo == OPUS and nova.max_tokens == modelo.TAREFAS["escrever_resposta"].max_tokens
    assert modelo.TAREFAS["escrever_resposta"].modelo == SONNET


@pytest.mark.parametrize(
    "tarefa",
    [{"modelo": "claude-inexistente", "max_tokens": 10, "esforco": "low", "tipo": "leitura"},
     {"modelo": HAIKU, "max_tokens": 10, "esforco": "low", "tipo": "outro"},
     {"modelo": HAIKU, "max_tokens": 10, "esforco": "low"},
     {"modelo": HAIKU, "max_tokens": 10, "esforco": "low", "tipo": "leitura", "sobra": 1}],
)
def test_tarefa_mal_escrita_na_configuracao_e_recusada(cfg, tarefa):
    ruim = dataclasses.replace(cfg, dados={"modelo": {"tarefas": {"nova": tarefa}}})
    with pytest.raises(modelo.ModeloErro):
        modelo.tarefas_da_instancia(ruim)


def test_os_precos_do_opus_e_do_fable_batem_com_a_pagina_de_precos():
    precos = modelo.carregar_precos()
    uso = Uso(entrada=1_000_000, saida=1_000_000)
    assert modelo.custo_usd(OPUS, uso) == pytest.approx(4.0 + 20.0)
    assert modelo.custo_usd(FABLE, uso) == pytest.approx(8.0 + 40.0)
    assert modelo.custo_usd(OPUS, uso, lote=True) == pytest.approx(12.0)
    assert modelo.custo_usd(FABLE, Uso(cache_lidos=1_000_000)) == pytest.approx(0.2)
    assert (precos["modelos"][OPUS]["conferido_em"], precos["modelos"][FABLE]["conferido_em"]) == ("2026-12-27", "2026-12-18")          # a redação passou para o Opus 5.6 em 27/12


def test_a_chamada_grava_passo_documento_tipo_modelo_tamanho_e_custo(api, con, cfg):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem("texto escrito", nome=OPUS, entrada=2000, saida=500))
    r = modelo.chamar(cfg, "redigir", "escreva", registro=registro(con, cfg, "compra_17", "redator"), cliente=api.cliente())
    linha = chamadas_de_ia.ler(con, r.run_id)
    assert (linha["passo"], linha["documento"], linha["tipo"], linha["tarefa"], linha["modelo"]) == (
        "redator", "compra_17", "redacao", "redigir", OPUS)
    assert (linha["tokens_entrada"], linha["tokens_saida"], linha["estado"]) == (2000, 500, "ok")
    esperado = 2000 * 4 / 1e6 + 500 * 20 / 1e6
    assert linha["custo_usd"] == pytest.approx(esperado) == pytest.approx(r.custo_usd)
    assert api.pedidos[0]["corpo"]["model"] == OPUS  # o modelo veio da configuracao


def test_chamada_que_falha_na_api_fica_gravada_com_custo_zero(api, con, cfg):
    import anthropic

    api.responder("POST", CAMINHO_MENSAGENS, {"type": "error", "error": {"type": "api_error", "message": "x"}}, codigo=500)
    with pytest.raises(anthropic.APIError):
        modelo.chamar(cfg, "ler_plano", "texto", registro=registro(con, cfg), cliente=api.cliente())
    rel = chamadas_de_ia.relatorio(con)
    assert rel["total"]["chamadas"] == 1 and rel["total"]["falharam"] == 1 and rel["total"]["custo_usd"] == 0


def test_o_relatorio_separa_leitura_redacao_e_conferencia(api, con, cfg):
    for tarefa, nome, passo in (("ler_plano", HAIKU, "ler_plano"), ("redigir", OPUS, "redator"), ("redigir", OPUS, "redator"),
                                ("conferir", FABLE, "conferencia")):
        api.responder("POST", CAMINHO_MENSAGENS, mensagem(nome=nome, entrada=1000, saida=100))
        modelo.chamar(cfg, tarefa, "x", registro=registro(con, cfg, "doc", passo), cliente=api.cliente())
    rel = chamadas_de_ia.relatorio(con)
    por_tipo = {l["tipo"]: l for l in rel["por_tipo"]}
    assert {t: l["chamadas"] for t, l in por_tipo.items()} == {"leitura": 1, "redacao": 2, "conferencia": 1}
    assert por_tipo["redacao"]["custo_usd"] == pytest.approx(2 * (1000 * 4 + 100 * 20) / 1e6)
    assert {l["modelo"] for l in rel["por_modelo"]} == {HAIKU, OPUS, FABLE}
    assert {l["passo"]: l["chamadas"] for l in rel["por_passo"]} == {"ler_plano": 1, "redator": 2, "conferencia": 1}
    assert rel["total"]["custo_usd"] == pytest.approx(sum(l["custo_usd"] for l in rel["por_tipo"]))
    custos = [l["custo_usd"] for l in rel["por_tipo"]]
    assert custos == sorted(custos, reverse=True)  # da mais cara para a mais barata
    assert chamadas_de_ia.relatorio(con, "2000-01-01", "2000-01-02")["total"]["chamadas"] == 0
    with pytest.raises(PedidoInvalido):
        chamadas_de_ia.relatorio(con, "18/12/2026")


def test_o_teto_diario_le_o_gasto_da_tabela_do_piloto(api, con, cfg):
    api.responder("POST", CAMINHO_MENSAGENS, mensagem(nome=OPUS, entrada=1_000_000, saida=0))
    modelo.chamar(cfg, "redigir", "x", registro=registro(con, cfg), cliente=api.cliente())  # US$ 4
    assert chamadas_de_ia.gasto_hoje(con) == pytest.approx(4.0)
    com_teto = dataclasses.replace(cfg, dados={**cfg.dados, "modelo": {**cfg.dados["modelo"], "teto_diario_usd": 3.0}})
    with pytest.raises(modelo.TetoEstourado):
        modelo.chamar(com_teto, "redigir", "x", registro=registro(con, cfg), cliente=api.cliente())
    assert len(api.pedidos) == 1  # a segunda nao saiu


def test_tarefa_sem_tipo_e_recusada_antes_de_gravar(con, cfg):
    reg = registro(con, cfg)
    campos = dict(tarefa="classificar", modelo=HAIKU, uso={"entrada": 1, "saida": 1, "cache_lidos": 0, "cache_escritos": 0},
                  custo=0.0, lote=False, itens=1, inicio=db.agora_iso())
    with pytest.raises(PedidoInvalido, match="nao tem tipo"):
        reg.gravar(**campos)


@pytest.mark.parametrize(
    "mudanca",
    [{"passo": "Passo Ruim"}, {"tipo": "outro"}, {"documento": ""}, {"run_id": "a" * 32}, {"custo": -1}, {"uso": {"entrada": 1}}],
)
def test_a_gravacao_com_campo_fora_da_regra_e_recusada(con, mudanca):
    campos = dict(tarefa="ler_plano", modelo=HAIKU, uso={"entrada": 1, "saida": 1, "cache_lidos": 0, "cache_escritos": 0},
                  custo=0.0, lote=False, itens=1, inicio=db.agora_iso(), passo="ler_plano", documento="d", tipo="leitura")
    with pytest.raises(PedidoInvalido):
        chamadas_de_ia.gravar(con, {**campos, **mudanca})


def test_repetir_a_gravacao_com_o_mesmo_run_id_nao_duplica_o_custo(con):
    campos = dict(tarefa="ler_plano", modelo=HAIKU, uso={"entrada": 1, "saida": 1, "cache_lidos": 0, "cache_escritos": 0},
                  custo=0.5, lote=False, itens=1, inicio=db.agora_iso(), passo="ler_plano", documento=None, tipo="leitura",
                  novo_run_id="b" * 32)
    chamadas_de_ia.gravar(con, campos)
    chamadas_de_ia.gravar(con, campos)
    assert chamadas_de_ia.gasto_hoje(con) == pytest.approx(0.5)


def test_o_banco_recusa_tipo_fora_da_lista_mesmo_gravando_a_mao(con):
    with pytest.raises(psycopg.errors.CheckViolation):
        with db.escrever(con):
            con.execute(
                "INSERT INTO chamada_de_ia (run_id, inicio, fim, passo, tipo, tarefa, modelo, lote, itens, tokens_entrada, tokens_saida, "
                "tokens_cache_lidos, tokens_cache_escritos, custo_usd, estado) VALUES (%s, %s, %s, 'p1', 'invalido', 'tarefa', 'm', 0, 0, 0, 0, 0, 0, 0, 'ok')",
                ("c" * 32, db.agora_iso(), db.agora_iso()),
            )


def test_a_lambda_do_banco_do_piloto_executa_as_quatro_operacoes(con):
    for op in ("chamadas_de_ia.gravar", "chamadas_de_ia.gasto_hoje", "chamadas_de_ia.ler", "chamadas_de_ia.relatorio"):
        assert op in compras_banco.OPERACOES
    campos = dict(tarefa="redigir", modelo=OPUS, uso={"entrada": 10, "saida": 5, "cache_lidos": 0, "cache_escritos": 0},
                  custo=0.25, lote=False, itens=1, inicio=db.agora_iso(), passo="redator", documento="d1", tipo="redacao")
    run_id = compras_banco.executar(con, "chamadas_de_ia.gravar", campos)
    assert compras_banco.executar(con, "chamadas_de_ia.gasto_hoje", {}) == pytest.approx(0.25)
    assert compras_banco.executar(con, "chamadas_de_ia.ler", {"run_id": run_id})["tipo"] == "redacao"
    assert compras_banco.executar(con, "chamadas_de_ia.relatorio", {})["total"]["chamadas"] == 1
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "chamadas_de_ia.relatorio", {"sql": "x"})


def test_o_registro_pela_lambda_manda_o_contexto_e_o_tipo(monkeypatch):
    enviados = []

    def invocar(funcao, evento, api=None):
        enviados.append((funcao, evento))
        return {"ok": True, "resultado": "d" * 32}

    monkeypatch.setattr(chamadas_de_ia.nuvem, "invocar", invocar)
    reg = chamadas_de_ia.RegistroDoPilotoPelaLambda("funcao-do-piloto", passo="redator", documento="d9", tipos={"redigir": "redacao"})
    run_id = reg.gravar(tarefa="redigir", modelo=OPUS, uso={"entrada": 1, "saida": 1, "cache_lidos": 0, "cache_escritos": 0},
                        custo=0.1, lote=False, itens=1, inicio=db.agora_iso())
    assert run_id == "d" * 32
    funcao, evento = enviados[0]
    assert funcao == "funcao-do-piloto" and evento["op"] == "chamadas_de_ia.gravar"
    assert (evento["passo"], evento["documento"], evento["tipo"]) == ("redator", "d9", "redacao")
    with pytest.raises(PedidoInvalido):
        reg.gravar(tarefa="classificar", modelo=HAIKU, uso={"entrada": 1, "saida": 1, "cache_lidos": 0, "cache_escritos": 0},
                   custo=0.1, lote=False, itens=1, inicio=db.agora_iso())
    assert len(enviados) == 1


def _campos_de_prova(passo: str, custo: float) -> dict:
    return dict(tarefa="ler_plano", modelo=HAIKU, uso={"entrada": 10, "saida": 5, "cache_lidos": 0, "cache_escritos": 0},
                custo=custo, lote=False, itens=1, inicio=db.agora_iso(), passo=passo, documento="prova", tipo="leitura")


def test_linha_de_simulacao_nao_entra_no_relatorio_nem_no_gasto_do_dia_e_volta_inteira_no_ler(con):
    real = chamadas_de_ia.gravar(con, _campos_de_prova("ler_plano", 0.25))
    simulada = chamadas_de_ia.gravar(con, _campos_de_prova("simulacao_de_prova", 9.0))
    assert chamadas_de_ia.gasto_hoje(con) == pytest.approx(0.25)
    rel = chamadas_de_ia.relatorio(con)
    assert rel["total"]["chamadas"] == 1 and rel["total"]["custo_usd"] == pytest.approx(0.25)
    assert [l["passo"] for l in rel["por_passo"]] == ["ler_plano"]
    linha = chamadas_de_ia.ler(con, simulada)
    assert linha["passo"] == "simulacao_de_prova" and linha["custo_usd"] == pytest.approx(9.0) and linha["documento"] == "prova"
    assert chamadas_de_ia.ler(con, real)["passo"] == "ler_plano"
    # as mesmas contas pela função do banco do piloto
    assert compras_banco.executar(con, "chamadas_de_ia.gasto_hoje", {}) == pytest.approx(0.25)
    assert compras_banco.executar(con, "chamadas_de_ia.relatorio", {})["total"]["chamadas"] == 1
    assert compras_banco.executar(con, "chamadas_de_ia.ler", {"run_id": simulada})["custo_usd"] == pytest.approx(9.0)


def test_passo_que_so_parece_simulacao_continua_contando(con):
    chamadas_de_ia.gravar(con, _campos_de_prova("simulacao", 1.0))
    chamadas_de_ia.gravar(con, _campos_de_prova("de_simulacao_", 2.0))
    assert chamadas_de_ia.gasto_hoje(con) == pytest.approx(3.0)
