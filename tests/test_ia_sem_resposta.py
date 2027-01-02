"""O aviso de quando a IA não responde na escolha do item (contato/ia_sem_resposta.py, Decisão 1409), sem chamar modelo nenhum."""
import html
import io
import re
import urllib.error

import pytest

from contato import escolha_do_item, ia_sem_resposta
from contato import juiz_da_base_de_leitura as juiz
from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from tests.test_escolha_do_item import ITENS

CHEIA, FORA = "muitas pessoas usaram o sistema no mesmo minuto", "o serviço de IA está fora do ar"


def da_api(codigo, **cabecalhos):
    """O erro como a API o devolve, lido pelo caminho de verdade."""
    def abre(requisicao, timeout):
        raise urllib.error.HTTPError(requisicao.full_url, codigo, "x", cabecalhos, io.BytesIO(b'{"error": {"type": "t", "message": "m"}}'))
    with pytest.raises(juiz.ErroDoJuiz) as erro:
        juiz._responder("chave", {}, abre, 1)
    return erro.value


@pytest.mark.parametrize("erro,porque,quando", [
    (lambda: da_api(429, **{"retry-after": "12"}), CHEIA, "em 12 segundos"), (lambda: da_api(429), CHEIA, "em 30 segundos"), (lambda: da_api(429, **{"retry-after": "amanhã"}), CHEIA, "em 30 segundos"),
    (lambda: da_api(429, **{"retry-after": "600"}), CHEIA, "em 10 minutos"), (lambda: da_api(529), FORA, "em 30 segundos"), (lambda: da_api(400), FORA, "em 30 segundos"),
    (lambda: juiz.ErroDoJuiz("TimeoutError"), "a IA passou de 2,8 segundos sem responder", "em 30 segundos"), (TimeoutError, "a IA passou de 2,8 segundos sem responder", "em 30 segundos"),
    (lambda: ValueError("x"), FORA, "em 30 segundos")])
def test_cada_falha_diz_o_motivo_e_em_quanto_tempo_tentar_de_novo(erro, porque, quando):
    sem_ia = ia_sem_resposta.falha(erro(), escolha_do_item.PRAZO_S)
    aviso = html.unescape(re.sub(r"<[^>]+>", "", visual.aviso_sem_ia(sem_ia)))
    assert aviso == (f"A IA não respondeu agora. Motivo: {porque}.O programa escolheu o item que já está selecionado. Confira se é ele e siga, ou tente de novo {quando}.Tentar de novo")
    assert sem_ia["motivo"] in ia_sem_resposta.MOTIVOS


def test_o_tempo_escrito_nunca_e_menor_que_o_pedido():
    assert [ia_sem_resposta.em_quanto(s) for s in (0, 1, 30, 120, 121, 3600)] == ["agora", "em 1 segundo", "em 30 segundos", "em 120 segundos", "em 3 minutos", "em 60 minutos"]


def _escolher(chamada, prazo=0.3):
    return escolha_do_item.escolher("durex largo", lambda nomes: ITENS, "chave", chamada, prazo_s=prazo)


def test_a_escolha_sem_a_ia_diz_por_que_e_a_com_ela_nao():
    def cheia(*_, **__):
        raise da_api(429, **{"retry-after": "7"})
    assert _escolher(cheia)["sem_ia"] == {"motivo": "cheia", "volte_em": 7, "passou_de": escolha_do_item.PRAZO_S}
    boa = lambda *_, **__: {"content": [{"type": "text", "text": "2, 3, 1, 95"}], "stop_reason": "end_turn", "usage": {}}  # noqa: E731
    assert _escolher(boa)["sem_ia"] is None


def test_a_linha_sem_a_ia_vem_com_o_primeiro_item_marcado_e_sem_selo_do_sistema():
    """Sem o selo, quem abre o pedido com ele é a pessoa (tela.js), e não a IA que não respondeu."""
    linha = tela._sem_a_ia({"texto": "durex largo", "aplicada": "durex largo", "encaixe": {"opcoes": ITENS, "escolhido": ""}, "a_vista": [ITENS[1], ITENS[2]], "medida": None, "marca": "x"},
                           ia_sem_resposta.falha(da_api(429)))
    saida = visual.item_da_linha(1, {"n": 1, **linha})
    assert re.findall(r'value="([^"]+)" checked', saida) == ["material:22"] and re.findall(r'<option value="([^"]+)" selected', saida) == ["material:22"]
    assert 'name="c_1" value=""' in saida and 'name="f_1" value="cheia"' in saida and saida.index("A IA não respondeu agora.") < saida.index("fieldset")
    assert tela._sem_a_ia({"texto": "zzz", "encaixe": {"opcoes": [], "escolhido": ""}, "a_vista": []}, ia_sem_resposta.falha(None)) is None
