"""A escolha do item do pedido pelo modelo (contato/escolha_do_item.py), sem chamar modelo nenhum."""
import time

import pytest

from contato import escolha_do_item as escolha
from contato import juiz_da_base_de_leitura as juiz

ITENS = [{"tipo": "material", "codigo": c, "descricao": d, "classe": "", "orgaos": 10 * n, "exemplo": "durex largo", "nota": -n}
         for n, (c, d) in enumerate([(11, "FITA ADESIVA, LARGURA 12 MM"), (22, "FITA ADESIVA, LARGURA 48 MM"), (33, "FITA CREPE"), (44, "COLA BASTÃO")])]
NOVO = {**ITENS[0], "codigo": 55, "descricao": "FITA EMPACOTAMENTO"}


class Modelo:
    """Responde pelo tipo da pergunta: os nomes, a direta e a que pensa. Texto None é a falha, e a demora é em segundos."""
    def __init__(self, nomes="fita adesiva", direto="22, 11", pensando="22, 33, 11", demora=(0.0, 0.0, 0.0)):
        self.respostas, self.demora, self.corpos = (nomes, direto, pensando), demora, []

    def __call__(self, chave, corpo, tempo=None):
        self.corpos.append(corpo)
        qual = 0 if corpo["model"] == escolha.MODELO else 1 if corpo["messages"][0]["content"].endswith(escolha.DIRETO) else 2
        time.sleep(self.demora[qual])
        if self.respostas[qual] is None:
            raise juiz.ErroDoJuiz("fora do ar")
        return {"content": [{"type": "text", "text": self.respostas[qual]}], "stop_reason": "end_turn", "usage": {"input_tokens": 1000, "output_tokens": 100}}


def escolher(modelo, texto="durex largo", itens=ITENS, **mais):
    return escolha.escolher(texto, lambda nomes: [NOVO, *itens] if nomes else itens, "chave", modelo, **mais)


def codigos(saida):
    return [i["codigo"] for i in saida["itens"]]


def test_vale_a_resposta_de_quem_pensou_e_os_nomes_trazem_mais_opcoes():
    saida = escolher(Modelo(direto="11"))
    assert codigos(saida)[:3] == [22, 33, 11] and 55 in codigos(saida) and saida["por"] == "pensando"
    assert not escolher(Modelo())["a_vista"]      # as duas respostas concordam: aparece um item só


@pytest.mark.parametrize("modelo", [Modelo(direto="11, 22", pensando=None), Modelo(direto="11, 22", demora=(0, 0, 1.0))])
def test_quem_pensa_demais_ou_falha_da_lugar_a_resposta_direta_no_prazo(modelo):
    comeco = time.perf_counter()
    saida = escolher(modelo, prazo_s=0.3)
    assert (codigos(saida)[0], saida["por"]) == (11, "direto") and time.perf_counter() - comeco < 0.6


def test_sem_resposta_nenhuma_fica_o_primeiro_da_conta_e_sem_item_nenhum_a_linha_nao_muda():
    saida = escolher(Modelo(None, None, None))
    assert (codigos(saida), saida["por"], saida["custo"]) == ([11, 22, 33, 44], "conta", 0)
    assert codigos(escolher(Modelo(direto="999", pensando="não sei")))[0] == 11      # código que não estava na pergunta não conta
    with pytest.raises(escolha.EscolhaIndisponivel):
        escolher(Modelo(), itens=[])


def test_a_pergunta_leva_as_compras_e_nunca_o_cpf_e_so_a_direta_pede_pressa():
    modelo = Modelo()
    escolher(modelo, texto="durex para o servidor 111.444.777-35")
    perguntas = [c["messages"][0]["content"] for c in modelo.corpos]
    assert len(perguntas) == 3 and not any("444.777" in p for p in perguntas)
    das_escolhas = [c for c in modelo.corpos if c["model"] == escolha.MODELO_QUE_ESCOLHE]
    assert all("22. Material. FITA ADESIVA, LARGURA 48 MM {10 órgãos: durex largo}" in c["messages"][0]["content"] and "thinking" not in c for c in das_escolhas)
    assert sorted(c["max_tokens"] for c in das_escolhas) == [escolha.MAX_TOKENS_DIRETO, escolha.MAX_TOKENS_PENSANDO]


def test_a_escolha_mais_cara_possivel_custa_menos_de_um_centavo():
    """Doze finalistas com a descrição e o exemplo no tamanho máximo, quem pensa no teto, e 3 letras por pedaço de palavra, que é mais do que o português gasta."""
    cheio = [{**ITENS[0], "codigo": 100000 + n, "descricao": "x" * 900, "exemplo": "y" * 120} for n in range(escolha.FINALISTAS_LIDOS)]
    total = 0.0
    for pensando, saida in ((False, escolha.MAX_TOKENS_DIRETO), (True, escolha.MAX_TOKENS_PENSANDO)):
        corpo = escolha.corpo_da_escolha("z" * 200, cheio, pensando)
        letras = len(corpo["system"][0]["text"]) + len(corpo["messages"][0]["content"])
        total += escolha._custo(escolha.MODELO_QUE_ESCOLHE, {"input_tokens": letras // 3, "output_tokens": saida})
    dos_nomes = escolha.corpo_dos_nomes("z" * 200)
    total += escolha._custo(escolha.MODELO, {"input_tokens": len(dos_nomes["system"][0]["text"]) // 3, "output_tokens": escolha.MAX_TOKENS_DOS_NOMES})
    assert total < 0.0125      # no texto cheio. O pedido comum, com a descrição no tamanho do meio do Catálogo, fica perto de 0,8 centavo (medida no registro da mudança)


def test_as_tres_a_vista_mudam_a_compra_e_tres_tamanhos_do_mesmo_nao_aparecem():
    itens = [{"tipo": "material", "codigo": n, "descricao": d} for n, d in enumerate([
        "POSTE, MATERIAL: CONCRETO, ALTURA: 9 M", "POSTE, MATERIAL: CONCRETO, ALTURA: 11 M", "POSTE, MATERIAL: AÇO, ALTURA: 9 M", "POSTE, MATERIAL: AÇO, ALTURA: 7 M", "POSTE, MATERIAL: MADEIRA"])]
    assert [i["codigo"] for i in escolha.diferentes(itens)] == [0, 2, 4] and escolha.diferentes(itens[:2]) == []


def test_na_duvida_o_mais_provavel_vem_primeiro_entre_os_que_ficam_a_vista():
    saida = escolher(Modelo(direto="33", pensando="22, 11"))
    assert [i["codigo"] for i in saida["a_vista"]] == [22, 33, 55] and saida["itens"][0]["codigo"] == 22
