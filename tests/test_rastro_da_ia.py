"""O que a IA recebeu e respondeu em cada chamada (carga_mapa/rodada.py e contato/chamadas_de_ia.py, 02/01/2027). O serviço do modelo é trocado na rede, e nada é pago.

O que acontece: a tela pergunta, a falha e a resposta vão ao banco no mesmo pedido do custo, com e sem a migração 0080, e o texto não sai por nenhuma operação.
Saída: o CPF guardado, o modelo trocado, a linha do custo perdida por causa do rastro ou o pedido grande demais reprova."""
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from carga_mapa import rodada
from contato import chamadas_de_ia, classificador_das_decisoes as classificador, escolha_do_item, juiz_da_base_de_leitura as juiz, nuvem, tela_do_piloto as tela
from tests.test_busca_e_custo_do_piloto import con, fonte  # noqa: F401 - o banco de compras do teste
from tests.test_custo_de_tudo_no_banco import _servico, ao_banco  # noqa: F401

CPF = "529982247" + "25"
COLUNAS = tuple(chamadas_de_ia.COLUNAS_DO_RASTRO.values())
LINHA = {"passo": "novo_pedido", "documento": None, "tipo": "leitura", "tarefa": "escolha_da_compra", "modelo": "m", "custo": 0.001, "lote": False, "itens": 1,
         "uso": {"entrada": 1, "saida": 1, "cache_lidos": 0, "cache_escritos": 0}, "inicio": "2027-01-02T10:00:00-03:00"}


@pytest.fixture(autouse=True)
def do_zero(monkeypatch):
    monkeypatch.setattr(chamadas_de_ia, "_rastro_pronto", False)
    monkeypatch.setattr(rodada, "_de_quem", None)
    rodada._chamadas.clear()
    yield
    rodada._chamadas.clear()


def _tira_as_colunas(con):  # noqa: F811
    for coluna in COLUNAS:
        con.execute(f"ALTER TABLE chamada_de_ia DROP COLUMN IF EXISTS {coluna}")


@pytest.fixture
def com_as_colunas(con):  # noqa: F811
    """As da migração 0080, que sobe num pacote só de banco."""
    for coluna in COLUNAS:
        con.execute(f"ALTER TABLE chamada_de_ia ADD COLUMN IF NOT EXISTS {coluna} TEXT")
    return con


def _linhas(con):  # noqa: F811
    return [dict(l) for l in con.execute("SELECT * FROM chamada_de_ia ORDER BY id").fetchall()]


def _perguntar(monkeypatch, *servicos, objeto="cadeira giratória"):
    corpo = juiz.corpo(objeto, [{"numero": 1, "chave_compra": "a", "objeto": "cadeira de escritório"}, {"numero": 2, "chave_compra": "b", "objeto": "mesa"}])

    def atender(evento):
        for servico in servicos:
            try:
                juiz.chamar("k", corpo, servico)
            except juiz.ErroDoJuiz:
                pass
    monkeypatch.setattr(tela, "_atender", atender)
    tela.handler({"rawPath": tela.BASE_PADRAO + "/compras-parecidas", "rawQueryString": "processo=12"})


def _caiu(requisicao, timeout):
    raise TimeoutError


def test_a_pergunta_a_lista_a_resposta_e_a_versao_da_instrucao_entram_sem_cpf(com_as_colunas, ao_banco, monkeypatch):  # noqa: F811
    _perguntar(monkeypatch, _servico("A primeira é igual.\n1"), _servico("Nenhuma.\nnenhuma"), _caiu, objeto=f"cadeira giratória, pedida por {CPF}")
    boa, outra, falhou = _linhas(com_as_colunas)
    recebeu = boa["o_que_a_ia_recebeu"]
    assert "cadeira giratória" in recebeu and "cadeira de escritório" in recebeu and "mesa" in recebeu and juiz.SISTEMA not in recebeu
    assert boa["o_que_a_ia_respondeu"] == "A primeira é igual.\n1" and outra["o_que_a_ia_respondeu"] == "Nenhuma.\nnenhuma"
    assert falhou["estado"] == "falhou" and falhou["o_que_a_ia_respondeu"] is None
    assert len({l["resumo_do_que_a_ia_recebeu"] for l in (boa, outra, falhou)}) == 1 and outra["o_que_a_ia_recebeu"] is None     # a mesma pergunta guarda o texto uma vez
    assert {l["versao_da_instrucao"] for l in (boa, outra, falhou)} == {rodada._resumo(juiz.SISTEMA)}
    assert len(ao_banco) == 1 and CPF not in json.dumps(ao_banco) and CPF not in str(_linhas(com_as_colunas))


def test_o_cpf_que_chegasse_ao_banco_tambem_sairia_na_gravacao(com_as_colunas, ao_banco):  # noqa: F811
    chamadas_de_ia.gravar(com_as_colunas, {**LINHA, "rastro": {"recebeu": f"cadeira para {CPF}", "respondeu": f"é de {CPF}"}})
    assert CPF not in str(_linhas(com_as_colunas)) and "cadeira para" in _linhas(com_as_colunas)[0]["o_que_a_ia_recebeu"]


def test_as_perguntas_feitas_ao_mesmo_tempo_nao_trocam_de_rastro(com_as_colunas, ao_banco, monkeypatch):  # noqa: F811
    def uma(n):
        juiz.chamar("k", {"model": f"modelo-{n}", "system": "s", "messages": [{"role": "user", "content": f"pergunta {n}"}]}, _servico(f"resposta {n}"))
    with ThreadPoolExecutor(8) as fila:
        list(fila.map(uma, range(40)))
    rodada.gravar_chamadas(lambda evento: nuvem.disparar("banco-de-compras", evento), "novo_pedido")
    vistas = {(l["modelo"], l["o_que_a_ia_recebeu"], l["o_que_a_ia_respondeu"]) for l in _linhas(com_as_colunas)}
    assert vistas == {(f"modelo-{n}", f"pergunta {n}", f"resposta {n}") for n in range(40)}


def test_a_pergunta_que_termina_depois_da_pagina_fica_com_o_nome_e_a_compra_de_quem_perguntou(com_as_colunas, ao_banco, monkeypatch):  # noqa: F811
    """O defeito da conferência do 545, em 02/01/2027: a falha do Novo pedido ia ao banco com o pedido seguinte e levava o nome dele."""
    comecou, pode_cair, fila = threading.Event(), threading.Event(), ThreadPoolExecutor(1)

    def demora(requisicao, timeout):
        comecou.set()
        pode_cair.wait(5)
        raise TimeoutError

    def atender(evento):
        pedida.append(fila.submit(juiz.chamar, "k", {"system": "s", "messages": [{"role": "user", "content": "cadeira"}]}, demora))
        comecou.wait(5)
    pedida = []
    monkeypatch.setattr(tela, "_atender", atender)
    tela.handler({"rawPath": tela.BASE_PADRAO + "/pedido"})
    monkeypatch.setattr(tela, "_atender", lambda evento: pode_cair.set() or pedida[0].exception(5))
    tela.handler({"rawPath": tela.BASE_PADRAO + "/completar", "rawQueryString": "processo=9"})
    [linha] = _linhas(com_as_colunas)
    assert (linha["passo"], linha["documento"], linha["estado"]) == ("novo_pedido", None, "falhou")


def test_a_leitura_das_decisoes_tambem_grava_o_rastro(com_as_colunas, ao_banco):  # noqa: F811
    classificador.chama("k", classificador.pedido(f"decisão de {CPF}", classificador.PAR[0]), _servico("lida"))
    rodada.gravar_chamadas(lambda evento: nuvem.disparar("banco-de-compras", evento), "leitura_da_noite")
    [linha] = _linhas(com_as_colunas)
    assert "decisão de" in linha["o_que_a_ia_recebeu"] and CPF not in str(linha) and linha["o_que_a_ia_respondeu"] == "lida" and linha["modelo"] == classificador.PAR[0]


def test_sem_a_migracao_a_linha_do_custo_entra_como_antes(con, ao_banco, monkeypatch):  # noqa: F811
    _tira_as_colunas(con)
    _perguntar(monkeypatch, _servico(), _caiu)
    assert [(l["estado"], l["tokens_entrada"]) for l in _linhas(con)] == [("ok", 1000), ("falhou", 0)]


def test_a_copia_que_nasceu_antes_da_migracao_passa_a_gravar_sozinha(con, ao_banco, monkeypatch):  # noqa: F811
    _tira_as_colunas(con)
    _perguntar(monkeypatch, _servico())
    for coluna in COLUNAS:
        con.execute(f"ALTER TABLE chamada_de_ia ADD COLUMN {coluna} TEXT")
    _perguntar(monkeypatch, _servico())
    assert [bool(l["o_que_a_ia_recebeu"]) for l in _linhas(con)] == [False, True]
    _tira_as_colunas(con)          # e o roteiro que desfaz não perde linha nenhuma
    _perguntar(monkeypatch, _servico())
    assert len(_linhas(con)) == 3


def test_o_modelo_gravado_e_o_que_respondeu(con, ao_banco, monkeypatch):  # noqa: F811
    corpo = escolha_do_item.corpo_na_hora("cadeira giratória", [{"tipo": "material", "codigo": 1, "descricao": "Cadeira escritório", "orgaos": 3}])
    monkeypatch.setattr(tela, "_atender", lambda evento: juiz.chamar("k", corpo, _servico("1 90")))
    tela.handler({"rawPath": tela.BASE_PADRAO + "/pedido"})
    assert [l["modelo"] for l in _linhas(con)] == [escolha_do_item.MODELO_NA_HORA]


@pytest.mark.parametrize("veio", ["texto", {"recebeu": 5}, {"recebeu": "a\x00b\ud800", "instrucao": "0" * 16}, {"instrucao": "não é resumo"}, None])
def test_o_rastro_estranho_nao_derruba_a_linha_do_custo(com_as_colunas, veio):
    com_as_colunas.execute("DELETE FROM chamada_de_ia")
    com_as_colunas.execute("ALTER TABLE chamada_de_ia ADD CONSTRAINT so_resumo CHECK (versao_da_instrucao ~ '^[0-9a-f]{16}$')")
    linhas = [{**LINHA, "novo_run_id": "a" * 32, "rastro": veio}, {**LINHA, "novo_run_id": "b" * 32}]
    assert chamadas_de_ia.gravar_varias(com_as_colunas, linhas) == {"gravadas": 2, "recusadas": 0}
    assert len(_linhas(com_as_colunas)) == 2


def test_montar_o_rastro_nunca_derruba_a_chamada(monkeypatch):
    for errado in (None, {"messages": 5}, {"messages": [3]}):
        rodada.rastro_do_que_recebeu(errado)
        rodada.rastro_do_que_respondeu(None)
    monkeypatch.setattr(rodada, "_resumo", lambda texto: 1 / 0)
    assert juiz.chamar("k", {"system": juiz.SISTEMA, "messages": [{"role": "user", "content": "x"}]}, _servico("1"))["stop_reason"] == "end_turn"
    assert rodada._chamadas[-1]["modelo"] == juiz.MODELO


def _anota(pergunta):
    rodada.rastro_do_que_recebeu({"system": "s", "messages": [{"role": "user", "content": pergunta}]})
    rodada.anotar_gasto_da_chave(0.0, "teste", {k: v for k, v in LINHA.items() if k not in ("custo", "passo", "documento")})


def test_o_pedido_ao_banco_cabe_no_limite_da_nuvem_e_o_que_nao_foi_volta_para_a_espera():
    for n in range(30):
        _anota(f"{n} " + "ação " * 7000)
    idas, tamanhos, caiu = [], [], []

    def enviar(evento):
        if len(idas) == 2 and not caiu:
            caiu.append(True)
            raise nuvem.NuvemErro("fora do ar")
        tamanhos.append(len(json.dumps(evento)))
        idas.append([l["novo_run_id"] for l in evento["linhas"]])
    primeira = rodada.gravar_chamadas(enviar, "novo_pedido")
    assert 0 < primeira < 30 and primeira + rodada.gravar_chamadas(enviar, "novo_pedido") == 30
    assert len({r for ida in idas for r in ida}) == 30 and max(tamanhos) < 256_000


def test_quem_nunca_grava_nao_enche_a_memoria():
    for _ in range(rodada.TEXTOS_NA_ESPERA + 5):
        _anota("x")
    assert sum("recebeu" in l["rastro"] for l in rodada._chamadas) == rodada.TEXTOS_NA_ESPERA and all(l["rastro"]["pergunta"] for l in rodada._chamadas)


def test_nenhuma_operacao_devolve_o_texto_e_quem_le_pela_pessoa_nao_alcanca_a_tabela(com_as_colunas, ao_banco, monkeypatch):  # noqa: F811
    from contato.lambdas import compras_banco
    _perguntar(monkeypatch, _servico("resposta que ninguém vê"), objeto="objeto só da secretaria da saúde")
    linha = _linhas(com_as_colunas)[0]
    assert linha["o_que_a_ia_respondeu"] == "resposta que ninguém vê" and "objeto só da secretaria da saúde" in linha["o_que_a_ia_recebeu"]
    saiu = json.dumps([compras_banco.executar(com_as_colunas, "chamadas_de_ia.relatorio", {}), compras_banco.executar(com_as_colunas, "chamadas_de_ia.ler", {"run_id": linha["run_id"]})],
                      default=str, ensure_ascii=False)
    assert "objeto só da secretaria da saúde" not in saiu and "ninguém vê" not in saiu
    assert not com_as_colunas.execute("SELECT has_any_column_privilege('compras_acesso', 'chamada_de_ia', 'SELECT') AS pode").fetchone()["pode"]
