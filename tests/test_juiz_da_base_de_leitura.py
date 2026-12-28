"""O juiz da base de leitura do redator (contato/juiz_da_base_de_leitura.py, Decisão 110 de 22/12/2026) e o conserto da cópia noturna
que para no primeiro HTTP 429 do Titan V2.

O que se prova aqui, sem rede (a Anthropic e o Titan são sempre falsos):
- o pedido ao modelo é o da prova de 22/12/2026 (a versão que pede uma frase de motivo), com o Haiku 5.5 e sem pensamento, e a chave
  nunca aparece em erro;
- a escolha sai da última linha: o número de uma candidata, ou nenhuma;
- a função do banco devolve as 10 candidatas (pelas palavras sem vetor, pelo sentido com vetor) e obedece à escolha do juiz no sinal e
  na ordem da leitura;
- a tela chama o banco uma vez quando o juiz concorda com as palavras, duas quando discorda, e cai nas palavras quando o juiz falha;
- a tela para de pedir o vetor por 10 minutos depois de um HTTP 429;
- a cópia noturna para na primeira recusa pelo limite e grava o que já tinha calculado;
- o Terraform dá à tela só a leitura do parâmetro da chave, e passa só o nome dele.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import itertools
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
import urllib.error
from pathlib import Path

import pytest

from contato import base_de_leitura, juiz_da_base_de_leitura as juiz, nuvem, tela_do_piloto, vetor_de_sentido as vs
from contato.lambdas import EventoInvalido, compras_banco
from tests.test_base_de_leitura import TR, base, con, usuario  # noqa: F401
from tests.test_tela_velocidade import _Resposta, _com_resposta, na_lambda  # noqa: F401
from tests.test_vetor_de_sentido import _grava_vetores, _Modelo, _unitario

TF = Path(__file__).resolve().parent.parent / "carga_mapa" / "terraform"
CHAVE_FALSA = "chave-falsa-de-teste-123"
CANDIDATAS = [{"numero": 1, "chave_compra": "a", "objeto": "Aquisição de café   torrado"},
              {"numero": 2, "chave_compra": "b", "objeto": "Locação de ambulância"},
              {"numero": 3, "chave_compra": "c", "objeto": "Aquisição de açúcar"}]


def _resposta_do_modelo(texto: str, parada: str = "end_turn", entrada: int = 2750, saida: int = 50) -> dict:
    return {"model": juiz.MODELO, "stop_reason": parada, "content": [{"type": "text", "text": texto}],
            "usage": {"input_tokens": entrada, "output_tokens": saida, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}


# --------------------------------------------------------------------------------------------------------------- o pedido ao modelo

def test_o_pedido_e_o_da_prova_com_o_haiku_e_sem_pensamento():
    c = juiz.corpo("  frigobar   para a sala ", CANDIDATAS)
    assert c["model"] == "claude-haiku-5-5" and c["thinking"] == {"type": "disabled"} and c["max_tokens"] == juiz.MAX_TOKENS
    assert "temperature" not in c and "output_config" not in c
    assert c["system"].startswith("Você compara o pedido de compra") and "uma frase curta com o motivo" in c["system"]
    assert "só a palavra nenhuma" in c["system"]
    assert c["messages"] == [{"role": "user", "content": "Pedido: frigobar para a sala\n\nCandidatas:\n1. Aquisição de café torrado\n"
                                                        "2. Locação de ambulância\n3. Aquisição de açúcar\n\nResposta:"}]


@pytest.mark.parametrize(("texto", "numero"), [
    ("O pedido é de café, como a candidata 1.\n1", 1),
    ("A ambulância é o mesmo serviço.\n\n2  \n", 2),
    ("Nenhuma compra é de frigobar.\nnenhuma", None),
    ("A candidata 3 parece, mas não é.\nNenhuma", None),
    ("Motivo.\n7", None),                  # fora das candidatas
    ("Motivo sem número na última linha", None),
    ("", None),
])
def test_a_escolha_sai_da_ultima_linha(texto, numero):
    achada = juiz.escolha(texto, CANDIDATAS)
    assert (achada["numero"] if achada else None) == numero


def test_julgar_devolve_a_chave_a_frase_os_tokens_e_o_custo():
    pedidos = []
    r = juiz.julgar("café", CANDIDATAS, CHAVE_FALSA, chamada=lambda chave, corpo: pedidos.append((chave, corpo)) or
                    _resposta_do_modelo("É café.\n1"))
    assert r["escolha"] == "a" and r["numero"] == 1 and r["resposta"] == "É café.\n1" and r["modelo"] == juiz.MODELO
    assert r["tokens_de_entrada"] == 2750 and r["tokens_de_saida"] == 50
    assert r["custo_usd"] == pytest.approx((2750 * 0.10 + 50 * 0.50) / 1e6)  # uns US$ 0,0003, como na prova
    assert pedidos[0][0] == CHAVE_FALSA and r["ms"] >= 0
    assert juiz.julgar("x", CANDIDATAS, CHAVE_FALSA, chamada=lambda c, b: _resposta_do_modelo("Nada.\nnenhuma"))["escolha"] is None


@pytest.mark.parametrize("resposta", [_resposta_do_modelo("1", parada="max_tokens"), _resposta_do_modelo("", parada="refusal"),
                                      _resposta_do_modelo("   ")])
def test_resposta_cortada_recusada_ou_vazia_vira_erro(resposta):
    with pytest.raises(juiz.ErroDoJuiz):
        juiz.julgar("café", CANDIDATAS, CHAVE_FALSA, chamada=lambda c, b: resposta)
    with pytest.raises(juiz.ErroDoJuiz, match="sem candidatas"):
        juiz.julgar("café", [], CHAVE_FALSA, chamada=lambda c, b: pytest.fail("sem candidatas o modelo não é chamado"))


def test_o_limite_da_resposta_cabe_a_mais_longa_medida_com_folga():
    """Em 23/12/2026 o limite era de 300 tokens, e em 164 respostas a mais longa teve 407: o modelo nem sempre fica numa frase curta. A resposta
    cortada virava falha. Com o dobro da maior ela cabe, e a chamada ainda acaba dentro do tempo (407 tokens levaram 2,1 s, e o tempo é de 8 s)."""
    assert 2 * 407 <= juiz.MAX_TOKENS <= 1200
    longa = _resposta_do_modelo("Parágrafo longo. " * 60 + "\n\n2", saida=407)
    assert juiz.julgar("remoção de pacientes", CANDIDATAS, CHAVE_FALSA, chamada=lambda c, b: longa)["numero"] == 2


def _vota(*textos):
    """Uma chamada falsa: cada pedido leva a próxima resposta da lista, e uma exceção da lista é levantada."""
    fila = list(textos)

    def chamada(chave, corpo):
        proxima = fila.pop(0)
        if isinstance(proxima, Exception):
            raise proxima
        return _resposta_do_modelo(proxima)
    return chamada


def _ficha(voto):
    """As cinco linhas que o modelo preenche: "igual 1", "parecida 3" ou "diferente 2"."""
    resultado, numero = voto.split()
    return f"PEDIDO: café\nMAIS PRÓXIMA: {numero}\nELA COMPRA: algo\nDIFERENÇA: nada\nRESULTADO: {resultado}"


@pytest.mark.parametrize(("texto", "qual", "numero"), [
    (_ficha("igual 1"), "igual", 1), (_ficha("Parecida 3"), "parecida", 3), (_ficha("diferente 2"), "nenhuma", None),
    ("**PEDIDO:** 5 cafés\n\n**MAIS PRÓXIMA:** 2\n\n**RESULTADO:** **parecida**", "parecida", 2),
    ("MAIS PRÓXIMA: nenhuma\nRESULTADO: diferente", "nenhuma", None)])
def test_o_veredito_sai_das_linhas_que_o_modelo_preenche(texto, qual, numero):
    achado, compra = juiz.veredito(texto, CANDIDATAS)
    assert achado == qual and (compra["numero"] if compra else None) == numero


@pytest.mark.parametrize("texto", ["nenhuma", "É café.\n1", "MAIS PRÓXIMA: 9\nRESULTADO: igual", "MAIS PRÓXIMA: 1\nDIFERENÇA: é parecida",
                                   "O pedido não veio. Mande de novo."])
def test_a_resposta_fora_do_formato_nao_conta_como_nenhuma(texto):
    with pytest.raises(juiz.ErroDoJuiz, match="formato"):
        juiz.veredito(texto, CANDIDATAS)


def test_so_a_pagina_das_3_faz_a_pergunta_de_tres_respostas():
    pedidos = []
    chamada = lambda chave, corpo: pedidos.append(corpo["system"]) or _resposta_do_modelo(_ficha("parecida 3"))  # noqa: E731
    r = juiz.julgar("mel", CANDIDATAS, CHAVE_FALSA, chamada=chamada, com_parecida=True)
    assert (r["veredito"], r["escolha"], r["parecida"]) == ("parecida", None, "c") and "RESULTADO: igual, parecida ou diferente" in pedidos[0]
    # a comparação vem antes do resultado, porque o pensamento está desligado
    assert pedidos[0].index("ELA COMPRA") < pedidos[0].index("DIFERENÇA") < pedidos[0].index("RESULTADO")
    juiz.julgar("mel", CANDIDATAS, CHAVE_FALSA, chamada=chamada)
    assert pedidos[1] == juiz.SISTEMA and "parecida" not in juiz.SISTEMA      # o redator segue como estava


FORA = juiz.ErroDoJuiz("fora")


@pytest.mark.parametrize(("votos", "qual", "compra"), [
    (("igual 1", "diferente 1", "igual 1"), "igual", "a"), (("diferente 1", "igual 1", "igual 1"), "igual", "a"), (("igual 1", FORA, "igual 1"), "igual", "a"),
    (("igual 1", FORA, FORA), "igual", "a"), (("parecida 3", "diferente 3", "parecida 3"), "parecida", "c"),
    (("igual 1", "parecida 1", "diferente 1"), "parecida", "a"), (("igual 1", "igual 2", "diferente 1"), "parecida", "a"),
    (("diferente 1", "igual 2", "diferente 1"), "nenhuma", None), (("parecida 1", "diferente 1", "diferente 1"), "nenhuma", None)])
def test_por_maioria_vale_o_que_duas_das_tres_sustentam(votos, qual, compra, monkeypatch):
    """O pedido 25 da prova de 23/12/2026: com a mesma lista, o modelo disse "nenhuma" uma vez e escolheu a certa na outra."""
    monkeypatch.setattr(juiz, "as_completed", lambda tarefas, timeout=None: tarefas)      # as respostas chegam na ordem da lista
    r = juiz.julgar_por_maioria("café", CANDIDATAS, CHAVE_FALSA, chamada=_vota(*[v if isinstance(v, Exception) else _ficha(v) for v in votos]))
    assert r["veredito"] == qual and (r["escolha"], r["parecida"]) == (compra if qual == "igual" else None, compra if qual == "parecida" else None)
    assert r["custo_usd"] == pytest.approx(3 * (2750 * 0.10 + 50 * 0.50) / 1e6)      # as 3 são cobradas, mesmo a que não foi esperada


@pytest.mark.parametrize(("votos", "compra"), [
    (("parecida 3", "igual 2", "parecida 1"), "b"),        # o voto de igual vem antes dos de parecida
    (("igual 3", "parecida 1", "igual 2"), "b"),           # dois votos de igual em compras diferentes: a primeira da lista
    (("parecida 3", "parecida 2", "parecida 1"), "a"),     # nenhum igual: a primeira da lista
    (("igual 1", "parecida 3", "parecida 3"), "c"),        # a mais citada continua valendo
])
def test_no_empate_vale_o_igual_e_depois_a_ordem_da_busca(votos, compra, monkeypatch):
    """A ordem de chegada das respostas não decide mais nada."""
    monkeypatch.setattr(juiz, "as_completed", lambda tarefas, timeout=None: tarefas)
    for ordem in (votos, votos[::-1]):
        r = juiz.julgar_por_maioria("café", CANDIDATAS, CHAVE_FALSA, chamada=_vota(*map(_ficha, ordem)))
        assert (r["veredito"], r["parecida"]) == ("parecida", compra)


@pytest.fixture
def em_ordem(monkeypatch):
    """As respostas chegam uma de cada vez, na ordem em que o teste as escreveu."""
    monkeypatch.setattr(juiz, "as_completed", lambda tarefas, timeout=None: tarefas)
    monkeypatch.setattr(juiz, "ThreadPoolExecutor", lambda quantas: ThreadPoolExecutor(1))


def test_a_pergunta_de_contagem_e_a_que_foi_medida():
    """25/12/2026: uma linha a mais nesta pergunta tirou a compra certa do primeiro cartão em 4 de 101 pedidos. Mudar uma letra pede medida nova, e aí esta
    impressão muda junto."""
    import hashlib
    assert hashlib.sha256((juiz.SISTEMA + juiz.SISTEMA_COM_PARECIDA).encode()).hexdigest()[:16] == "e905a602ac9f8407"


# ------------------------------------------------------------------------------------------------------ a pergunta dos outros órgãos

@pytest.mark.parametrize(("texto", "nomes"), [
    ("EDITAL: Aquisição de quimioterápicos.\nPOPULAR: **remédio de câncer**\nOUTRO: antineoplásicos", ["aquisição de quimioterápicos", "remédio de câncer", "antineoplásicos"]),
    ("Claro:\nedital: café\nPOPULAR: Café\nOUTRO: -\nCOMUM: chá", ["café"]), ("EDITAL: 12\nPOPULAR:\nOUTRO: ar-condicionado 12.000 BTU", ["ar-condicionado 12 000 btu"]),
    ("EDITAL: " + "x" * 300, ["x" * juiz.TAMANHO_DO_NOME]), ("Não sei.", [])])
def test_os_nomes_da_coisa_saem_limpos_e_sem_repetir(texto, nomes):
    pedidos = []
    r = juiz.nomes_da_coisa("café para o 529.982." + "247-25", CHAVE_FALSA, chamada=lambda c, b: pedidos.append(b) or _resposta_do_modelo(texto))
    assert r["nomes"] == nomes and r["custo_usd"] > 0 and "529" not in json.dumps(pedidos) and pedidos[0]["system"] == juiz.SISTEMA_DOS_NOMES
    assert pedidos[0]["thinking"] == {"type": "disabled"} and r["comum"] == ("chá" if "COMUM" in texto else None)


def test_os_nomes_que_mais_respostas_deram_ficam(monkeypatch):
    """25/12/2026: com uma resposta só, o nome mudava de uma vez para a outra, e as compras certas podiam nem entrar na lista que o modelo lê."""
    monkeypatch.setattr(juiz, "VOTOS_DOS_NOMES", 3)
    um = lambda edital, popular, outro, comum: f"EDITAL: {edital}\nPOPULAR: {popular}\nOUTRO: {outro}\nCOMUM: {comum}"  # noqa: E731
    r = juiz.nomes_por_maioria("robô", CHAVE_FALSA, chamada=_vota(um("robô de limpeza", "robô", "limpador", "limpeza de fachadas"), um("robô limpador", "robô", "limpador", "faxina"),
                                                                  um("robô de limpeza", "aspirador", "robô", "limpeza de fachadas")))
    assert r["nomes"] == ["robô", "robô de limpeza", "limpador"] and r["comum"] == "limpeza de fachadas"      # três vezes, depois duas, e no empate a que veio mais na frente
    assert r["custo_usd"] == pytest.approx(3 * (2750 * 0.10 + 50 * 0.50) / 1e6)
    assert juiz.nomes_por_maioria("robô", CHAVE_FALSA, chamada=_vota(FORA, "EDITAL: robô", FORA))["nomes"] == ["robô"]      # a que falha não conta
    with pytest.raises(juiz.ErroDoJuiz, match="fora"):
        juiz.nomes_por_maioria("robô", CHAVE_FALSA, chamada=_vota(FORA, FORA, FORA))


def test_a_busca_que_espera_os_nomes_segue_com_as_tres_primeiras_respostas():
    """São 5 perguntas ao mesmo tempo. As duas que não voltam não seguram a busca, e o custo conta todas."""
    vez, solta = itertools.count(), threading.Event()

    def chamada(chave, corpo):
        if next(vez) in (1, 3):
            solta.wait(5)
        return _resposta_do_modelo("EDITAL: robô")
    try:
        r = juiz.nomes_por_maioria("robô", CHAVE_FALSA, chamada=chamada)
        assert not solta.is_set() and r["nomes"] == ["robô"] and r["custo_usd"] == pytest.approx(5 * (2750 * 0.10 + 50 * 0.50) / 1e6)
    finally:
        solta.set()


def test_a_pergunta_dos_nomes_tem_prazo_curto_e_a_falha_dela_e_erro_do_juiz(monkeypatch):
    vistos = []
    monkeypatch.setattr(juiz, "chamar", lambda chave, pedido, tempo: vistos.append(tempo) or _resposta_do_modelo("cortada", parada="max_tokens"))
    with pytest.raises(juiz.ErroDoJuiz, match="max_tokens"):
        juiz.nomes_da_coisa("café", CHAVE_FALSA)
    assert vistos == [juiz.TEMPO_DOS_NOMES_S] and juiz.TEMPO_DOS_NOMES_S <= 4


def test_a_pergunta_de_fora_separa_o_servico_do_material():
    """25/12/2026: num pedido de serviço, as compras só do material tomaram as 3 da tela."""
    assert juiz.SISTEMA_DE_FORA.index("O PEDIDO QUER: serviço, aluguel ou material") < juiz.SISTEMA_DE_FORA.index("IGUAIS: ")
    assert "a compra só do material não é igual ao pedido do serviço, nem o contrário" in juiz.SISTEMA_DE_FORA


def _fora(iguais="nenhuma", parecidas="nenhuma"):
    return f"O PEDIDO QUER: material, 3 cafés e a palavra nenhuma\nIGUAIS: {iguais}\nPARECIDAS: {parecidas}"


@pytest.mark.parametrize(("texto", "iguais", "parecidas"), [
    (_fora("3, 1", "2"), [3, 1], [2]), (_fora("1", "1, 3"), [1], [3]), (_fora("nenhuma", "2"), [], [2]), (_fora(), [], []),
    (_fora("9, 2, 2", "0, 40"), [2], []), ("**IGUAIS:** 1 e 2.\n\n**PARECIDAS:** nenhuma", [1, 2], []), ("IGUAIS: 2", [2], []),
    (_fora("Nenhuma. Nenhuma candidata trata só disso", "2"), [], [2])])
def test_a_pergunta_de_fora_traz_todas_as_iguais_e_as_parecidas(texto, iguais, parecidas):
    assert juiz.escolhas(texto, CANDIDATAS) == (iguais, parecidas)


@pytest.mark.parametrize("texto", ["nenhuma", "É café.\n1", "PARECIDAS: 1", "O pedido não veio.", "IGUAIS:\nPARECIDAS: 1",
                                   _fora("os números de todas as candidatas que compram a mesma coisa do pedido, na ordem da lista, ou nenhuma", "2")])      # 11 de 3.892 (25/12/2026)
def test_a_resposta_de_fora_sem_a_linha_das_iguais_nao_conta_como_nenhuma(texto):
    with pytest.raises(juiz.ErroDoJuiz, match="formato"):
        juiz.escolhas(texto, CANDIDATAS)


@pytest.mark.parametrize(("votos", "iguais", "parecidas", "duvidosas"), [
    # a mais votada vem antes: a igual vale 2 e a parecida 1, e no empate vale a ordem das candidatas
    ((("3, 1", "2"), ("3", "1"), ("3, 1", "nenhuma")), [3, 1], [], [2]), ((("1, 3", "nenhuma"),) * 3, [1, 3], [], []),
    ((("1", "2"), ("2", "1"), ("1", "2")), [1], [2], []), ((("1", "2"), ("2", "1"), ("nenhuma", "1, 2")), [], [1, 2], []),
    ((("nenhuma", "3"),) * 3, [], [3], []), ((("nenhuma", "3"), ("nenhuma", "nenhuma"), ("nenhuma", "nenhuma")), [], [], [3]),
    # a que falha não vota, e a seguinte entra no lugar dela. Com menos de 3 respostas, decide a maioria das que vieram
    ((("2", "nenhuma"), FORA, ("2", "nenhuma"), ("1", "nenhuma"), ("1", "nenhuma")), [2], [], [1]), ((("2, 1", "3"), FORA, FORA, FORA, FORA), [1, 2], [3], [])])
def test_de_fora_decidem_as_tres_primeiras_que_chegam(votos, iguais, parecidas, duvidosas, em_ordem):
    """Decisão 218 (23/12/2026), com a pergunta que traz todas as iguais, para a tela ter 3 e a reserva. São 5 perguntas desde 25/12/2026."""
    votos = [*votos, *[("nenhuma", "1, 2, 3")] * (juiz.VOTOS_DE_FORA - len(votos))]      # as que chegam depois das 3 não mudam nada
    pedidos, respostas = [], _vota(*[v if isinstance(v, Exception) else _fora(*v) for v in votos])
    r = juiz.julgar_todas_as_iguais("café", CANDIDATAS, CHAVE_FALSA, chamada=lambda c, b: pedidos.append(b["system"]) or respostas(c, b))
    assert (r["iguais"], r["parecidas"], r["duvidosas"]) == (iguais, parecidas, duvidosas) and r["escolha"] == (CANDIDATAS[iguais[0] - 1]["chave_compra"] if iguais else None)
    assert set(pedidos) == {juiz.SISTEMA_DE_FORA} and r["custo_usd"] == pytest.approx(5 * (2750 * 0.10 + 50 * 0.50) / 1e6)      # as 5 são cobradas


def test_a_resposta_cortada_nao_derruba_as_outras(monkeypatch):
    """No ar, em 23/12/2026, uma resposta cortada em 123 fez a página perder a escolha do modelo."""
    monkeypatch.setattr(juiz, "as_completed", lambda tarefas, timeout=None: tarefas)
    fila = iter([_resposta_do_modelo("Parágrafo sem fim", parada="max_tokens"), *[_resposta_do_modelo(_fora("1"))] * 4])
    r = juiz.julgar_todas_as_iguais("café", CANDIDATAS, CHAVE_FALSA, chamada=lambda c, b: next(fila))
    assert r["iguais"] == [1] and "max_tokens" in r["falhas"]


@pytest.mark.parametrize(("vota", "texto"), [(juiz.julgar_por_maioria, _ficha("igual 2")), (juiz.julgar_todas_as_iguais, _fora("2"))])
def test_com_prazo_a_resposta_que_nao_chegou_nao_vota(vota, texto):
    solta, vez = threading.Event(), iter(range(12))

    def chamada(chave, corpo):
        if next(vez) != 0:
            solta.wait(5)
        return _resposta_do_modelo(texto)
    try:
        r = vota("café", CANDIDATAS, CHAVE_FALSA, chamada=chamada, prazo_s=0.2)
        assert r["escolha"] == "b" and len(r["votos"]) == 1
        with pytest.raises(juiz.ErroDoJuiz, match="prazo"):
            vota("café", CANDIDATAS, CHAVE_FALSA, chamada=chamada, prazo_s=0.1)
        assert not solta.is_set()
    finally:
        solta.set()


def test_por_maioria_sem_nenhuma_resposta_vira_erro():
    with pytest.raises(juiz.ErroDoJuiz, match="fora"):
        juiz.julgar_por_maioria("x", CANDIDATAS, CHAVE_FALSA, chamada=_vota(FORA, FORA, FORA))


def test_por_maioria_pergunta_ao_mesmo_tempo_e_nao_espera_a_que_falta():
    juntas, solta, vez = threading.Barrier(3, timeout=5), threading.Event(), iter(range(3))

    def chamada(chave, corpo):
        n = next(vez)
        juntas.wait()                       # só passa quando as 3 estão no ar ao mesmo tempo
        if n == 2:
            solta.wait(5)
        return _resposta_do_modelo(_ficha("igual 1"))
    try:
        assert juiz.julgar_por_maioria("café", CANDIDATAS, CHAVE_FALSA, chamada=chamada)["votos"] == ["igual a", "igual a"]
        assert not solta.is_set()
    finally:
        solta.set()


def test_a_chamada_manda_a_chave_no_cabecalho_e_nunca_no_erro():
    vistos = []

    class Aberta(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def abre(requisicao, timeout):
        vistos.append((requisicao, timeout))
        return Aberta(json.dumps(_resposta_do_modelo("1")).encode())

    assert juiz.chamar(CHAVE_FALSA, {"x": 1}, abre=abre)["stop_reason"] == "end_turn"
    requisicao, tempo = vistos[0]
    assert requisicao.full_url == "https://api.anthropic.com/v1/messages" and tempo == juiz.TEMPO_DA_CHAMADA_S
    assert requisicao.get_header("X-api-key") == CHAVE_FALSA and requisicao.get_header("Anthropic-version") == "2023-06-01"

    def recusa(requisicao, timeout):
        corpo = json.dumps({"error": {"type": "authentication_error", "message": f"chave {CHAVE_FALSA} invalida"}}).encode()
        raise urllib.error.HTTPError(juiz.URL, 401, "x", {}, io.BytesIO(corpo))

    with pytest.raises(juiz.ErroDoJuiz) as erro:
        juiz.chamar(CHAVE_FALSA, {}, abre=recusa)
    assert "HTTP 401" in str(erro.value) and CHAVE_FALSA not in str(erro.value) and "[oculto]" in str(erro.value)
    with pytest.raises(juiz.ErroDoJuiz, match="TimeoutError"):
        juiz.chamar(CHAVE_FALSA, {}, abre=lambda r, timeout: (_ for _ in ()).throw(TimeoutError("lento")))
    with pytest.raises(juiz.ErroDoJuiz, match="vazia"):
        juiz.chamar("", {})


def test_a_chave_e_lida_cifrada_uma_vez_por_container(monkeypatch):
    monkeypatch.setattr(juiz, "_chave", {})
    lidas = []
    ler = lambda nome, decifrar: lidas.append((nome, decifrar)) or CHAVE_FALSA  # noqa: E731
    assert juiz.chave_do_parametro("/contato/venda/x", ler) == CHAVE_FALSA
    assert juiz.chave_do_parametro("/contato/venda/x", ler) == CHAVE_FALSA and lidas == [("/contato/venda/x", True)]

    def falha(nome, decifrar):
        raise nuvem.NuvemErro("parametro /contato/venda/y nao lido: AccessDenied")

    with pytest.raises(juiz.ErroDoJuiz, match="AccessDenied"):
        juiz.chave_do_parametro("/contato/venda/y", falha)


# ------------------------------------------------------------------------------------------------------------ a função do banco

def test_as_candidatas_sao_as_compras_de_contagem_pelas_palavras(con, usuario, base, monkeypatch):
    monkeypatch.setattr(base_de_leitura, "CANDIDATAS_DO_JUIZ", 2)
    r = compras_banco.executar(con, "base_de_leitura.buscar", {"usuario_id": usuario, "tipo": TR, "objeto": "café torrado e moído",
                                                               "candidatas_do_juiz": True})
    candidatas = r["juiz"]["candidatas"]
    assert [c["numero"] for c in candidatas] == [1, 2] and candidatas[0]["chave_compra"] == base["cafe"]
    assert candidatas[0]["objeto"] == "Aquisição de café torrado e moído para as secretarias" and candidatas[0]["sentido"] is None
    assert r["juiz"]["primeira_parecida_sem_juiz"] == base["cafe"] and r["sinal"]["escolha_do_juiz"] is None
    sem = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído")
    assert "juiz" not in sem and sem["compras_parecidas"] == r["compras_parecidas"]  # pedir as candidatas não muda a busca
    longe = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="frigobar para a sala", candidatas_do_juiz=True)
    assert longe["juiz"]["primeira_parecida_sem_juiz"] is None and len(longe["juiz"]["candidatas"]) == 2


def test_com_vetor_as_candidatas_vem_tambem_pelo_sentido(con, usuario, base, monkeypatch):
    monkeypatch.setattr(base_de_leitura, "CANDIDATAS_DO_JUIZ", 2)
    monkeypatch.setattr(base_de_leitura, "PELAS_PALAVRAS_DO_JUIZ", 1)
    _grava_vetores(con, {base["acucar"]: _unitario((1, 1.0)), base["ambulancia"]: _unitario((2, 1.0))})
    pedido = vs.para_base64(_unitario((2, 1.0), (1, 0.2)))
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído", vetor_do_pedido=pedido, candidatas_do_juiz=True)
    # a primeira pelas palavras (café, sem vetor) e a mais perto no sentido (ambulância), listadas pelo sentido: a sem vetor por último
    assert [c["chave_compra"] for c in r["juiz"]["candidatas"]] == [base["ambulancia"], base["cafe"]]
    assert r["juiz"]["candidatas"][0]["sentido"] == pytest.approx(0.98, abs=0.01) and r["juiz"]["candidatas"][1]["sentido"] is None


def _linha(chave, semelhanca, numero, processo, objeto, sentido=None, cnpj="18715508000131"):
    return {"chave_compra": chave, "semelhanca": semelhanca, "sentido": sentido, "nota": sentido, "cnpj_orgao": cnpj, "ano_da_compra": 2026,
            "numero_da_compra": numero, "processo": processo, "objeto": objeto}


MOTOBOY = "CONTRATAÇÃO DE PESSOA JURÍDICA  ESPECIALIZADA NA PRESTAÇÃO DE SERVIÇOS DE MOTOBOY"
REPUBLICADA = [  # as três linhas da compra 8 da Saúde no portal (22/12/2026), e duas compras que só parecem a mesma
    _linha("x-000037", 1.0, "8", "40", f"[Portal de Compras Públicas] - {MOTOBOY}"),
    _linha("x-000105", 1.0, "008-Republicação", "40 -Republicação", f"[Portal de Compras Públicas] - {MOTOBOY}"),
    _linha("x-000159", 0.96, "8", "40/2026", MOTOBOY),
    _linha("x-000200", 0.95, "9", "40/2026", MOTOBOY),                 # outro número: outra compra
    _linha("x-000201", 0.94, "8", "40", MOTOBOY, cnpj="11111111000111"),  # outro órgão: outra compra
    _linha("x-000300", 0.10, "1", "1/2026", "Aquisição de café"),
]


@pytest.mark.parametrize(("texto", "fica"), [
    ("[Portal de Compras Públicas] - A Prefeitura torna pública a abertura do Processo número 7/2024. O objeto da presente licitação é: Aquisição de cadeiras para as escolas",
     "Aquisição de cadeiras para as escolas"),
    ("CONCORRÊNCIA ELETRÔNICA N. 008/2026 PROCESSO N. 054/2026 OBJETO IMPLANTAÇÃO DA PISTA DE CAMINHADA", "IMPLANTAÇÃO DA PISTA DE CAMINHADA"),
    ("Objeto: Aquisição de aparelho de audiometria", "Aquisição de aparelho de audiometria"),
    # sem preâmbulo antes do marcador, com pouco texto depois ou sem marcador, nada sai
    ("Contratação de curso para os auditores fiscais. O objeto consiste na realização de turmas", None),
    ("ATA DO PE Nº. 067/2024 REFERENTE AO ITEM 03 - VEÍCULO COM ACESSIBILIDADE, CUJO OBJETO CONSISTE NA AQUISIÇÃO DE VEÍCULOS", None),
    ("Torna público o processo n. 5/2024. OBJETO: café", None), ("Aquisição de café torrado", None), ("", None)])
def test_o_preambulo_do_edital_sai_antes_do_corte(texto, fica):
    assert base_de_leitura.sem_preambulo(texto) == (texto if fica is None else fica)


def test_o_juiz_le_o_que_a_compra_comprou_e_nao_o_preambulo():
    preambulo = "A Prefeitura torna pública a abertura do Processo número 7/2024, " + "regido pela Lei Federal, " * 20
    [c] = base_de_leitura._candidatas_do_juiz(base_de_leitura._distintas([_linha("x-1", 1.0, "1", "7/2024", f"{preambulo}. OBJETO: Aquisição de cadeiras escolares, CPF 111.444." + "777-35")]), com_vetor=False)
    assert c["objeto"] == "Aquisição de cadeiras escolares, CPF [CPF oculto]"


def test_as_linhas_da_mesma_compra_viram_uma_candidata(monkeypatch):
    monkeypatch.setattr(base_de_leitura, "CANDIDATAS_DO_JUIZ", 3)
    c = base_de_leitura._candidatas_do_juiz(base_de_leitura._distintas([dict(x) for x in REPUBLICADA]), com_vetor=False)
    assert [x["chave_compra"] for x in c] == ["x-000037", "x-000200", "x-000201"] and [x["numero"] for x in c] == [1, 2, 3]
    assert c[0]["linhas_da_mesma_compra"] == ["x-000037", "x-000105", "x-000159"]
    assert c[1]["linhas_da_mesma_compra"] == ["x-000200"] and c[2]["linhas_da_mesma_compra"] == ["x-000201"]
    assert base_de_leitura._numero_sem_enfeite("008-Republicação") == "8" and base_de_leitura._numero_sem_enfeite("063/2026") == "63"
    assert base_de_leitura._numero_sem_enfeite(None) == "" and base_de_leitura._numero_sem_enfeite(" PE  12 ") == "pe 12"


def test_com_vetor_as_linhas_da_mesma_compra_tambem_viram_uma(monkeypatch):
    monkeypatch.setattr(base_de_leitura, "CANDIDATAS_DO_JUIZ", 3)
    monkeypatch.setattr(base_de_leitura, "PELAS_PALAVRAS_DO_JUIZ", 1)
    linhas = [dict(x, sentido=s, nota=s) for x, s in zip(REPUBLICADA, (0.5, 0.5, 0.9, 0.4, None, 0.8), strict=True)]
    c = base_de_leitura._candidatas_do_juiz(base_de_leitura._distintas(linhas), com_vetor=True)
    # a primeira pelas palavras (000037, que leva as três linhas) e as duas mais perto no sentido, sem repetir a mesma compra. A nota da
    # compra 000037 é a melhor das três linhas dela (0,9, da 000159), e por isso ela vem antes da 000300 (0,8)
    assert [x["chave_compra"] for x in c] == ["x-000037", "x-000300", "x-000200"]
    assert c[0]["linhas_da_mesma_compra"] == ["x-000037", "x-000105", "x-000159"] and c[0]["sentido"] == 0.9


def test_a_compra_entra_pela_melhor_nota_de_sentido_entre_as_linhas_dela(monkeypatch):
    monkeypatch.setattr(base_de_leitura, "CANDIDATAS_DO_JUIZ", 2)
    monkeypatch.setattr(base_de_leitura, "PELAS_PALAVRAS_DO_JUIZ", 1)
    cafe, outra = _linha("x-000001", 1.0, "1", "1", "Aquisição de café", 0.1), _linha("x-000002", 0.5, "2", "2", "Aquisição de chá", 0.6)
    primeira, segunda = _linha("x-000037", 0.3, "8", "40", MOTOBOY, None), _linha("x-000105", 0.2, "8", "40", MOTOBOY, 0.7)
    linhas = [cafe, outra, primeira, segunda]
    c = base_de_leitura._candidatas_do_juiz(base_de_leitura._distintas(linhas), com_vetor=True)
    # a compra das duas linhas entra com a chave da primeira pelas palavras, mesmo com a nota de sentido vindo da outra linha
    assert [(x["chave_compra"], x["sentido"]) for x in c] == [("x-000037", 0.7), ("x-000001", 0.1)]
    assert primeira["sentido"] is None and segunda["sentido"] == 0.7  # as linhas da busca ficam como estavam


def test_a_tela_devolve_as_linhas_da_compra_escolhida(sem_pausa):
    candidatas = [{**CANDIDATAS[0], "linhas_da_mesma_compra": ["a", "a2"]}, *CANDIDATAS[1:]]

    class _BancoComLinhas(_Banco):
        def __call__(self, funcao, evento):
            r = super().__call__(funcao, evento)
            if evento.get("candidatas_do_juiz"):
                r["resultado"]["juiz"]["candidatas"] = candidatas
            return r

    r = tela_do_piloto.buscar_com_sentido(EVENTO, "f", invocar_banco=_BancoComLinhas("a"), invocar_modelo=_Modelo({}), julgar=_decisao("a"))
    assert r["resultado"]["juiz"]["linhas_da_escolha"] == ["a", "a2"]
    r = tela_do_piloto.buscar_com_sentido(EVENTO, "f", invocar_banco=_BancoComLinhas("a"), invocar_modelo=_Modelo({}), julgar=_decisao("b"))
    assert r["resultado"]["juiz"]["linhas_da_escolha"] == ["b"]  # candidata sem a lista (formato antigo): a própria chave
    r = tela_do_piloto.buscar_com_sentido(EVENTO, "f", invocar_banco=_BancoComLinhas("a"), invocar_modelo=_Modelo({}), julgar=_decisao(None))
    assert r["resultado"]["juiz"]["linhas_da_escolha"] == []


def test_nenhuma_tira_a_compra_parecida(con, usuario, base):
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído", escolha_do_juiz=base_de_leitura.NENHUMA)
    assert r["sinal"]["contagem_tem_compra_parecida"] is False and r["compras_parecidas"] == [] and r["trechos"] == []
    assert r["sinal"]["escolha_do_juiz"] == "nenhuma" and r["sinal"]["compra_mais_parecida"]["chave_compra"] == base["cafe"]
    assert juiz.NENHUMA == base_de_leitura.NENHUMA


def test_a_chave_escolhida_vira_a_mais_parecida_e_a_primeira_da_leitura(con, usuario, base):
    # "adoçante" não tem palavra de nenhum objeto: pelas palavras Contagem não teria compra parecida
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="adoçante refinado em pacotes", escolha_do_juiz=base["acucar"])
    assert r["sinal"]["contagem_tem_compra_parecida"] is True and r["sinal"]["compra_mais_parecida"]["chave_compra"] == base["acucar"]
    assert [c["chave_compra"] for c in r["compras_parecidas"]] == [base["acucar"]] and r["trechos"][0]["chave_compra"] == base["acucar"]
    # com o café passando pelas palavras, a escolhida vem antes e o café continua depois dela
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído", escolha_do_juiz=base["acucar"])
    assert [c["chave_compra"] for c in r["compras_parecidas"]] == [base["acucar"], base["cafe"]]
    assert r["trechos"][0]["chave_compra"] == base["acucar"] and r["sinal"]["semelhanca_da_mais_parecida"] == 0


@pytest.mark.parametrize("argumentos", [{"escolha_do_juiz": "nao-existe"}, {"escolha_do_juiz": 3}, {"candidatas_do_juiz": "sim"}])
def test_escolha_ou_pedido_fora_do_formato_e_recusado(con, usuario, base, argumentos):
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "base_de_leitura.buscar", {"usuario_id": usuario, "tipo": TR, "objeto": "café", **argumentos})


# ------------------------------------------------------------------------------------------------------------------- a tela

class _Banco:
    """A função do banco falsa: devolve a primeira parecida dada e guarda os pedidos."""
    def __init__(self, primeira: str | None, falha_na_segunda: bool = False):
        self.primeira, self.falha_na_segunda, self.pedidos = primeira, falha_na_segunda, []

    def __call__(self, funcao, evento):
        self.pedidos.append(evento)
        if "escolha_do_juiz" in evento:
            if self.falha_na_segunda:
                raise nuvem.NuvemErro("tempo esgotado")
            tem = evento["escolha_do_juiz"] != "nenhuma"
            return {"ok": True, "op": evento["op"], "resultado": {"sinal": {"contagem_tem_compra_parecida": tem,
                                                                            "escolha_do_juiz": evento["escolha_do_juiz"]}}}
        resultado = {"sinal": {"contagem_tem_compra_parecida": self.primeira is not None, "escolha_do_juiz": None}}
        if evento.get("candidatas_do_juiz"):
            resultado["juiz"] = {"candidatas": CANDIDATAS, "primeira_parecida_sem_juiz": self.primeira}
        return {"ok": True, "op": evento["op"], "resultado": resultado}


def _decisao(chave):
    return lambda objeto, candidatas: {"escolha": chave, "numero": None, "resposta": "motivo", "tokens_de_entrada": 1,
                                       "tokens_de_saida": 1, "custo_usd": 0.0, "ms": 1.0}


EVENTO = {"op": "base_de_leitura.buscar", "usuario_id": 1, "tipo": TR, "objeto": "frigobar"}


@pytest.fixture
def sem_pausa(monkeypatch):
    monkeypatch.setattr(tela_do_piloto, "_sentido_parado_ate", 0.0)


def test_quando_o_juiz_concorda_a_tela_chama_o_banco_uma_vez(sem_pausa):
    banco = _Banco("a")
    r = tela_do_piloto.buscar_com_sentido(EVENTO, "f", invocar_banco=banco, invocar_modelo=_Modelo({}), julgar=_decisao("a"))
    assert len(banco.pedidos) == 1 and banco.pedidos[0]["candidatas_do_juiz"] is True
    j = r["resultado"]["juiz"]
    assert j["decidiu"] is True and j["segunda_chamada"] is False and j["escolha"] == "a" and j["candidatas"] == CANDIDATAS
    assert r["resultado"]["sinal"]["escolha_do_juiz"] == "a" and j["ms_total_da_tela"] >= 0
    banco = _Banco(None)
    r = tela_do_piloto.buscar_com_sentido(EVENTO, "f", invocar_banco=banco, invocar_modelo=_Modelo({}), julgar=_decisao(None))
    assert len(banco.pedidos) == 1 and r["resultado"]["sinal"]["escolha_do_juiz"] == "nenhuma"


@pytest.mark.parametrize(("primeira", "escolha", "mandada"), [("a", None, "nenhuma"), (None, "c", "c"), ("a", "b", "b")])
def test_quando_o_juiz_discorda_a_tela_chama_o_banco_de_novo_com_a_escolha(sem_pausa, primeira, escolha, mandada):
    banco = _Banco(primeira)
    r = tela_do_piloto.buscar_com_sentido(EVENTO, "f", invocar_banco=banco, invocar_modelo=_Modelo({"frigobar": _unitario((0, 1.0))}),
                                          julgar=_decisao(escolha))
    assert len(banco.pedidos) == 2 and banco.pedidos[1]["escolha_do_juiz"] == mandada and "candidatas_do_juiz" not in banco.pedidos[1]
    assert banco.pedidos[1]["vetor_do_pedido"] == banco.pedidos[0]["vetor_do_pedido"]  # o vetor não é calculado duas vezes
    assert r["resultado"]["sinal"]["escolha_do_juiz"] == mandada and r["resultado"]["sinal"]["contagem_tem_compra_parecida"] is (escolha is not None)
    j = r["resultado"]["juiz"]
    assert j["decidiu"] is True and j["segunda_chamada"] is True and j["sem_juiz"]["primeira_parecida"] == primeira
    assert r["resultado"]["sentido_do_pedido"]["ms_do_modelo"] == 50.0


def test_se_o_juiz_ou_a_segunda_chamada_falha_a_resposta_e_a_das_palavras(sem_pausa):
    def quebra(objeto, candidatas):
        raise juiz.ErroDoJuiz("HTTP 529 overloaded_error: x")

    r = tela_do_piloto.buscar_com_sentido(EVENTO, "f", invocar_banco=_Banco("a"), invocar_modelo=_Modelo({}), julgar=quebra)
    assert r["resultado"]["juiz"]["decidiu"] is False and "overloaded" in r["resultado"]["juiz"]["erro"]
    assert r["resultado"]["sinal"]["contagem_tem_compra_parecida"] is True
    banco = _Banco("a", falha_na_segunda=True)
    r = tela_do_piloto.buscar_com_sentido(EVENTO, "f", invocar_banco=banco, invocar_modelo=_Modelo({}), julgar=_decisao(None))
    assert len(banco.pedidos) == 2 and r["resultado"]["juiz"]["decidiu"] is False and "segunda chamada" in r["resultado"]["juiz"]["erro"]
    assert r["resultado"]["sinal"]["contagem_tem_compra_parecida"] is True


def test_juiz_false_no_evento_ou_sem_parametro_a_busca_sai_sem_juiz(sem_pausa, monkeypatch):
    banco = _Banco("a")
    r = tela_do_piloto.buscar_com_sentido({**EVENTO, "juiz": False}, "f", invocar_banco=banco, invocar_modelo=_Modelo({}),
                                          julgar=lambda o, c: pytest.fail("o juiz não pode ser chamado"))
    assert len(banco.pedidos) == 1 and "candidatas_do_juiz" not in banco.pedidos[0] and "juiz" not in banco.pedidos[0]
    assert "juiz" not in r["resultado"]
    monkeypatch.delenv(juiz.VARIAVEL_DO_PARAMETRO, raising=False)
    banco = _Banco("a")
    tela_do_piloto.buscar_com_sentido(EVENTO, "f", invocar_banco=banco, invocar_modelo=_Modelo({}))
    assert "candidatas_do_juiz" not in banco.pedidos[0]


def test_com_o_parametro_no_ambiente_a_tela_le_a_chave_e_chama_o_juiz(sem_pausa, monkeypatch):
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/contato/venda/anthropic_leitura_do_modelo")
    monkeypatch.setattr(juiz, "_chave", {})
    monkeypatch.setattr(nuvem, "ler_parametro", lambda nome, decifrar=False: CHAVE_FALSA if decifrar else pytest.fail("sem decifrar"))
    vistos = []
    monkeypatch.setattr(juiz, "chamar", lambda chave, corpo: vistos.append(chave) or _resposta_do_modelo("É café.\n1"))
    r = tela_do_piloto.buscar_com_sentido(EVENTO, "f", invocar_banco=_Banco("a"), invocar_modelo=_Modelo({}))
    assert vistos == [CHAVE_FALSA] and r["resultado"]["juiz"]["escolha"] == "a" and r["resultado"]["juiz"]["decidiu"] is True
    assert CHAVE_FALSA not in json.dumps(r)


def test_depois_de_um_429_a_tela_para_de_pedir_o_vetor_por_10_minutos(sem_pausa):
    class Limitado:
        chamadas = 0

        def __call__(self, modelo, pedido):
            self.chamadas += 1
            raise nuvem.LimiteDoModelo("modelo x falhou: HTTP 429: Too many requests")

    titan, agora = Limitado(), [1000.0]
    for _ in range(3):
        r = tela_do_piloto.buscar_com_sentido(EVENTO, "f", invocar_banco=_Banco(None), invocar_modelo=titan, relogio=lambda: agora[0])
    assert titan.chamadas == 1 and "em pausa" in r["resultado"]["sentido_do_pedido"]["erro"]
    agora[0] += tela_do_piloto.PAUSA_DO_SENTIDO_DEPOIS_DO_LIMITE_S + 1
    tela_do_piloto.buscar_com_sentido(EVENTO, "f", invocar_banco=_Banco(None), invocar_modelo=titan, relogio=lambda: agora[0])
    assert titan.chamadas == 2


# --------------------------------------------------------------------------------------------------- o limite do Titan (429)

def test_o_429_da_chamada_leve_e_do_boto3_vira_limite_do_modelo(na_lambda, monkeypatch):
    monkeypatch.setattr(nuvem, "_modelo_leve_desligado", False)
    _com_resposta(monkeypatch, _Resposta(429, b'{"message": "Too many requests"}'))
    with pytest.raises(nuvem.LimiteDoModelo, match="HTTP 429"):
        nuvem.invocar_modelo("amazon.titan-embed-text-v2:0", {"inputText": "x"})

    class Estrangulado(Exception):
        response = {"Error": {"Code": "ThrottlingException"}}

    class Runtime:
        def invoke_model(self, **k):
            raise Estrangulado("Too many requests")

    with pytest.raises(nuvem.LimiteDoModelo):
        nuvem.invocar_modelo("amazon.titan-embed-text-v2:0", {"inputText": "x"}, api=Runtime())
    assert issubclass(nuvem.LimiteDoModelo, nuvem.NuvemErro)


def test_a_copia_noturna_para_no_primeiro_429_e_grava_o_que_ja_calculou(monkeypatch):
    monkeypatch.setattr(vs, "COMPRAS_POR_PAGINA", 3)
    compras = [{"chave_compra": f"c{i}", "texto": f"objeto {i}", "hash_do_texto": f"h{i}"} for i in range(6)]
    gravados, paginas = [], []

    def pedir(op, argumentos):
        if op == vs.OP_PENDENTES:
            paginas.append(argumentos)
            resto = [c for c in compras if c["chave_compra"] > argumentos.get("depois_de", "") and c["chave_compra"] not in gravados]
            return {"compras": resto[:argumentos["limite"]], "faltam": len(compras) - len(gravados)}
        gravados.extend(v["chave_compra"] for v in argumentos["vetores"])
        return {"gravados": len(argumentos["vetores"])}

    monkeypatch.setattr(vs, "TEXTOS_POR_LOTE_DO_PREENCHIMENTO", 1)
    modelo = _Modelo({}, limite_na=3)
    r = vs.preencher(pedir, invocar=modelo)
    assert len(modelo.pedidos) == 3 and gravados == ["c0", "c1"] and len(paginas) == 1  # nenhuma chamada depois da recusa
    assert r["parou_pelo_limite"] is True and "c2" in r["limite_recusou"] and "HTTP 429" in r["limite_recusou"]
    assert r["gravados"] == 2 and r["falhas"] == 0 and r["faltam"] == 4 and r["parou_pelo_tempo"] is False


# ------------------------------------------------------------------------------------------------------------------ a nuvem

def test_a_tela_so_le_o_parametro_da_chave_e_recebe_so_o_nome():
    tela = (TF / "compras_tela.tf").read_text(encoding="utf-8")
    bloco = re.search(r'sid\s*=\s*"LeAChaveDaAnthropicDoJuiz"(.*?)\n\s*\}', tela, re.DOTALL).group(1)
    assert re.search(r'actions\s*=\s*\["ssm:GetParameter"\]', bloco)
    assert "parameter${var.leitura_do_modelo_parametro_da_chave}" in bloco and "*" not in bloco
    assert re.search(rf"{juiz.VARIAVEL_DO_PARAMETRO}\s*=\s*var\.leitura_do_modelo_parametro_da_chave\n", tela)
    credito = re.search(r'sid\s*=\s*"LeOCreditoDaChave"(.*?)\n\s*\}', tela, re.DOTALL).group(1)       # a tela Custo de IA: a versão da chave e o parâmetro sem segredo do crédito
    assert re.search(r'actions\s*=\s*\["ssm:GetParameter"\]', credito) and "local.chave_e_credito" in credito and "*" not in credito
    assert tela.count('"ssm:') == 2


def _uma_a_uma(respostas):
    """O modelo que responde pela compra que vem na pergunta. `respostas` são as dela, na ordem, e a None é a que falha. Devolve a chamada e as perguntas feitas."""
    perguntas = []

    def chamada(chave, corpo):
        texto = corpo["messages"][0]["content"]
        qual = next(k for k in respostas if f"\n1. {k}" in texto)
        perguntas.append((qual, corpo))
        dita = respostas[qual][sum(q == qual for q, _ in perguntas) - 1]
        if dita is None:
            raise juiz.ErroDoJuiz("tempo")
        return {"stop_reason": "end_turn", "usage": {"input_tokens": 500, "output_tokens": 200}, "content": [
            {"type": "text", "text": f"PEDIDO: x\nMAIS PRÓXIMA: 1\nELA COMPRA: x\nDIFERENÇA: x\nRESULTADO: {dita}"}]}
    return chamada, perguntas


@pytest.mark.parametrize(("respostas", "relacao"), [
    (["parecida", "parecida"], "parecida"), (["diferente", "diferente"], "nenhuma"), (["igual", "igual"], "igual"), (["diferente", "parecida"], "parecida"), (["igual", "parecida"], "parecida"),
    (["igual", "diferente"], "parecida"), ([None, "diferente", "diferente"], "nenhuma"), ([None, "parecida", "parecida"], "parecida"), ([None, None, None, None], None)])
def test_a_relacao_da_compra_de_contagem_na_duvida_e_parecida(respostas, relacao):
    """26/12/2026: o erro que importa é esconder uma que serve. "Sem relação" pede duas respostas iguais, e a que ficou com uma só não ganha etiqueta. As duas saem
    juntas (27/12/2026), porque a página espera por elas antes de mostrar a lista, e a que falha é pedida de novo uma vez."""
    chamada, perguntas = _uma_a_uma({"café": respostas, "chá": ["parecida", "parecida"]})
    r = juiz.relacoes("café em pó", [{"chave": "a", "objeto": "café"}, {"chave": "b", "objeto": "chá"}], CHAVE_FALSA, chamada=chamada, prazo_s=5)
    assert r["relacao"] == {**({"a": relacao} if relacao else {}), "b": "parecida"} and len(perguntas) == len(respostas) + 2
    assert r["custo_usd"] == pytest.approx(0.00015 * (sum(x is not None for x in respostas) + 2))


def test_cada_compra_de_contagem_vai_sozinha_na_pergunta_que_escolhe_as_3():
    """Com duas na mesma pergunta, a resposta seguia o lugar da compra na lista: 40 de 62 etiquetas mudavam quando a ordem trocava."""
    compridas = {n: f"{n} {'x' * 400}" for n in ("café", "chá", "obra")}
    chamada, perguntas = _uma_a_uma({n: ["parecida", "parecida"] for n in compridas})
    juiz.relacoes("café " + "y" * 600, [{"chave": n, "objeto": texto} for n, texto in compridas.items()], CHAVE_FALSA, chamada=chamada, prazo_s=5)
    assert sorted(q for q, _ in perguntas) == ["café", "café", "chá", "chá", "obra", "obra"]
    for qual, corpo in perguntas:
        assert corpo == juiz.corpo(("café " + "y" * 600)[:juiz.LETRAS_DO_PEDIDO_NA_RELACAO], [{"numero": 1, "chave_compra": qual, "objeto": compridas[qual][:juiz.LETRAS_DA_COMPRA_NA_RELACAO]}], juiz.SISTEMA_COM_PARECIDA)
    with pytest.raises(juiz.ErroDoJuiz):
        juiz.relacoes("café", [{"chave": "a", "objeto": "café"}], CHAVE_FALSA, chamada=_uma_a_uma({"café": [None] * 4})[0], prazo_s=5)
    with pytest.raises(juiz.ErroDoJuiz):      # passado o prazo, nenhuma pergunta sai
        juiz.relacoes("café", [{"chave": "a", "objeto": "café"}], CHAVE_FALSA, chamada=lambda *a: pytest.fail("perguntou"), prazo_s=-1)
    # palavra por palavra a de antes: a etiqueta não muda a escolha
    assert hashlib.sha256(juiz.SISTEMA_COM_PARECIDA.encode()).hexdigest()[:16] == "858c428be279e217"


def test_o_texto_do_pedido_so_e_processado_nos_estados_unidos_e_o_custo_conta_isso():
    vistos = []
    assert juiz.corpo("caneta azul", [])["inference_geo"] == "us"
    with contextlib.suppress(juiz.ErroDoJuiz):
        juiz.nomes_da_coisa("caneta azul", "chave-de-mentira", lambda chave, pedido: vistos.append(pedido) or {})
    assert [p["inference_geo"] for p in vistos] == ["us"]
    uso = {"input_tokens": 1000, "output_tokens": 100}
    assert juiz.custo_em_dolar({**uso, "inference_geo": "us"}) == pytest.approx(juiz.custo_em_dolar(uso) * 1.1)
