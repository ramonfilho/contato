"""A escolha do item do pedido pelo modelo (contato/escolha_do_item.py), sem chamar modelo nenhum."""
import time

import pytest

from contato import escolha_do_item as escolha
from contato import juiz_da_base_de_leitura as juiz

ITENS = [{"tipo": "material", "codigo": c, "descricao": d, "classe": "", "orgaos": 10 * n, "exemplo": "durex largo", "nota": -n}
         for n, (c, d) in enumerate([(11, "FITA ADESIVA, LARGURA 12 MM"), (22, "FITA ADESIVA, LARGURA 48 MM"), (33, "FITA CREPE"), (44, "COLA BASTÃO")])]
NOVO = {**ITENS[0], "codigo": 55, "descricao": "FITA EMPACOTAMENTO"}


class Modelo:
    """Responde pelo tipo da pergunta: os nomes, a escolha do maior e a segunda leitura, do médio. Texto None é a falha, e a demora é em segundos."""
    def __init__(self, nomes="fita adesiva", maior="2, 3, 1, certo", segunda="3, 4, certo", demora=(0.0, 0.0, 0.0)):
        self.respostas, self.demora, self.corpos = (nomes, maior, segunda), demora, []

    def __call__(self, chave, corpo, tempo=None):
        self.corpos.append(corpo)
        qual = (escolha.MODELO, escolha.MODELO_NA_HORA, escolha.MODELO_QUE_ESCOLHE).index(corpo["model"])
        time.sleep(self.demora[qual])
        if self.respostas[qual] is None:
            raise juiz.ErroDoJuiz("fora do ar")
        return {"content": [{"type": "text", "text": self.respostas[qual]}], "stop_reason": "end_turn", "usage": {"input_tokens": 1000, "output_tokens": 14}}


def escolher(modelo, texto="durex largo", itens=ITENS, **mais):
    """Os dois pedidos da página: a primeira escolha, na lista sem os nomes, e a segunda leitura, na lista com eles."""
    def busca(nomes):
        return [NOVO, *itens] if nomes else itens
    primeira = escolha.escolher(texto, busca, "chave", modelo, **mais)
    segunda = escolha.conferir(texto, escolha.primeira_lida(primeira["primeira"]), busca, "chave", modelo, **mais)
    return {**segunda, "custo": primeira["custo"] + segunda["custo"], "antes": primeira}


def codigos(saida):
    return [i["codigo"] for i in saida["itens"]]


def test_vale_a_escolha_do_maior_e_a_segunda_leitura_que_diz_o_mesmo_nao_muda_a_linha():
    saida = escolher(Modelo())      # na lista dos nomes o 55 é o primeiro, e o 22 é o terceiro. Na lista sem nomes o 22 é o segundo
    assert codigos(saida["antes"])[:3] == [22, 33, 11] and not saida["mudou"]
    assert codigos(saida)[:3] == [22, 33, 11] and 55 in codigos(saida) and (saida["por"], saida["duvidou"], saida["a_vista"]) == ("escolha", False, [])


@pytest.mark.parametrize("maior,segunda", [("2, 3, 1, dúvida", "3, 4, certo"), ("2, 3, 1, certo", "4, certo")])
def test_a_duvida_vem_da_palavra_do_maior_ou_da_segunda_leitura_que_disse_outro_item(maior, segunda):
    saida = escolher(Modelo(maior=maior, segunda=segunda))
    assert saida["duvidou"] and [i["codigo"] for i in saida["a_vista"]] == [22, 33] and codigos(saida)[0] == 22      # o 11 é a mesma fita com outra largura


@pytest.mark.parametrize("demora,maior", [((0, 0, 0), None), ((0, 1.0, 0), "3")])
def test_o_maior_que_falha_ou_demora_da_lugar_a_segunda_leitura_no_prazo(demora, maior):
    comeco = time.perf_counter()
    saida = escolher(Modelo(maior=maior, demora=demora), prazo_s=0.3)
    assert (codigos(saida)[0], saida["por"], saida["duvidou"], saida["mudou"]) == (22, "segunda", True, True) and time.perf_counter() - comeco < 0.6
    assert saida["antes"]["por"] == "conta" and codigos(saida["antes"])[0] == 11      # até a segunda leitura chegar, a linha fica com o primeiro da conta


def test_o_que_a_pagina_devolve_da_primeira_escolha_e_conferido():
    certa = {"lidos": ["material:22"], "duvidou": False, "nomes": ["fita adesiva", "x" * 90]}
    assert escolha.primeira_lida(certa) == {**certa, "nomes": ["fita adesiva"]}
    assert all(escolha.primeira_lida(d) is None for d in (None, [], {}, {**certa, "lidos": ["22"]}, {**certa, "lidos": ["material:1"] * 4}, {**certa, "duvidou": "não"}, {**certa, "nomes": [1]}))


def test_sem_os_nomes_o_maior_le_a_lista_que_ja_saiu():
    assert codigos(escolher(Modelo(nomes=None, maior="4, certo", segunda="4, certo")))[0] == 44


def test_sem_resposta_nenhuma_fica_o_primeiro_da_conta_e_sem_item_nenhum_a_linha_nao_muda():
    saida = escolher(Modelo(None, None, None))
    assert (codigos(saida), saida["por"]) == ([11, 22, 33, 44], "conta") and 0 < saida["custo"] < 0.01      # a pergunta que não voltou também se paga
    assert escolher(Modelo(maior="99, certo", segunda="não sei"))["por"] == "conta"      # número que não estava na pergunta não conta
    with pytest.raises(escolha.EscolhaIndisponivel):
        escolher(Modelo(), itens=[])


def test_a_pergunta_leva_as_compras_e_nunca_o_cpf():
    modelo = Modelo()
    escolher(modelo, texto="durex para o servidor 111.444.777" + "-35")
    perguntas = [c["messages"][0]["content"] for c in modelo.corpos]
    assert len(perguntas) in (3, 4) and not any("444.777" in p for p in perguntas)
    assert "2. Material. fita adesiva, largura 48 mm {10}" in next(c for c in modelo.corpos if c["model"] == escolha.MODELO_NA_HORA)["messages"][0]["content"]
    assert not any("thinking" in c for c in modelo.corpos if c["model"] != escolha.MODELO)      # os dois maiores não aceitam desligar o pensamento


def test_os_nomes_que_ja_sairam_servem_mesmo_quando_a_resposta_para_no_teto():
    dado = {"content": [{"type": "text", "text": "Pedido: durex\n- fita adesiva\n2. fita de empacotamento\nEsse pedido é um material, então a resposta começa pelo nome dele"}], "stop_reason": "max_tokens"}
    assert escolha.nomes(escolha._escrito(dado)) == ["fita adesiva", "fita de empacotamento"]


def test_a_escolha_mais_cara_possivel_custa_menos_de_um_centavo():
    """As duas leituras no tamanho máximo, cada uma no teto dela, e os nomes, com o texto que mais rende pedaço de palavra nos 160 pedidos medidos."""
    cheio = [{**ITENS[0], "codigo": 100000 + n, "descricao": "x" * 900} for n in range(20)]
    total = escolha._custo(escolha.MODELO, {"input_tokens": int((len(escolha.NOMES) + 510) / 2.3), "output_tokens": escolha.MAX_TOKENS_DOS_NOMES})
    for modelo, (_, _, maximo, teto) in escolha.LEITURAS.items():
        corpo = escolha.corpo_na_hora("z" * 500, cheio, modelo)
        letras = len(corpo["system"][0]["text"]) + len(corpo["messages"][0]["content"])
        assert letras <= maximo
        total += escolha._custo(modelo, {"input_tokens": int(letras / escolha.LETRAS_POR_PEDACO_NA_HORA), "output_tokens": teto})
    assert total < 0.0101, total      # a régua do Ramon de 27/12/2026: "Uma consulta de servidor não pode custar mais do que 1 centavo de dólar para ser feito com qualidade."


def test_as_tres_a_vista_mudam_a_compra_e_tres_tamanhos_do_mesmo_nao_aparecem():
    itens = [{"tipo": "material", "codigo": n, "descricao": d} for n, d in enumerate([
        "POSTE, MATERIAL: CONCRETO, ALTURA: 9 M", "POSTE, MATERIAL: CONCRETO, ALTURA: 11 M", "POSTE, MATERIAL: AÇO, ALTURA: 9 M", "POSTE, MATERIAL: AÇO, ALTURA: 7 M", "POSTE, MATERIAL: MADEIRA"])]
    assert [i["codigo"] for i in escolha.diferentes(itens, "poste de 9 metros")] == [0, 2, 4] and escolha.diferentes(itens[:2]) == []
    assert escolha.diferentes(itens, "poste de concreto de 9 metros") == []      # o pedido já diz qual


@pytest.mark.parametrize("um,outro,tipos,sao_diferentes", [
    ("LEGUME EM CONSERVA, TIPO: AZEITONA VERDE", "LEGUME EM CONSERVA, TIPO: AZEITONA PRETA", "mm", True),
    ("MARRETA, MATERIAL: AÇO FORJADO E TEMPERADO", "MARRETA, MATERIAL: AÇO FORJADO SAE 1045", "mm", False),
    ("LUMINÁRIA, TIPO: PÚBLICA", "LUMINÁRIA ILUMINAÇÃO PÚBLICA, LÂMPADA: LED", "mm", False),
    ("LICENCIAMENTO DE DIREITOS PERMANENTES DE USO PARA SERVIDOR", "LICENCIAMENTO DE DIREITOS PERMANENTES DE USO PARA ESTAÇÃO", "ss", False),
    ("INSTALACAO / MANUTENCAO - CERCA / ALAMBRADO", "OBRAS CIVIS PUBLICAS ( CONSTRUCAO )", "ss", True),
    ("PELICULA FILTRO SOLAR", "INSTALACAO DE PELICULA FILTRO SOLAR", "ms", True)])
def test_so_e_opcao_o_que_muda_o_que_chega_na_prefeitura(um, outro, tipos, sao_diferentes):
    itens = [{"tipo": {"m": "material", "s": "servico"}[t], "codigo": n, "descricao": d} for n, (t, d) in enumerate(zip(tipos, (um, outro), strict=True))]
    assert escolha.diferentes(itens, "um pedido qualquer") == (itens if sao_diferentes else [])


def _no_mac(primeira, segunda, terceira=""):
    """Responde às leituras sem prazo na ordem em que elas saem, e guarda as perguntas."""
    fila, corpos = iter(["fita empacotamento", primeira, segunda, terceira]), []
    return corpos, lambda corpo: corpos.append(corpo) or next(fila)


def test_sem_prazo_duas_leituras_iguais_nao_tem_duvida_e_a_segunda_le_os_itens_dos_nomes():
    corpos, perguntar = _no_mac("22, 11", "22, 55")
    saida = escolha.pensar_ate_o_fim("durex", lambda nomes: [NOVO, *ITENS] if nomes else ITENS, perguntar)
    assert (codigos(saida)[:3], saida["a_vista"], saida["duvida"]) == ([22, 55, 11], [], False)
    assert [(c.get("output_config") or {}).get("effort") for c in corpos] == [None, "low", "medium"] and {c["max_tokens"] for c in corpos[1:]} == {escolha.MAX_TOKENS_SEM_PRAZO}
    assert "55." not in corpos[1]["messages"][0]["content"] and "55." in corpos[2]["messages"][0]["content"]


def test_sem_prazo_vale_a_segunda_leitura_quando_ela_escolhe_o_item_que_so_ela_leu():
    """A terceira lê a mesma lista da primeira. Ela votava sempre contra o item que só os nomes trouxeram, como o livro de ponto e a consultoria contábil dos 100 pedidos."""
    corpos, perguntar = _no_mac("33", "55", "33")
    saida = escolha.pensar_ate_o_fim("durex", lambda nomes: [NOVO, *ITENS] if nomes else ITENS, perguntar)
    assert (codigos(saida)[:2], saida["duvida"], len(corpos)) == ([55, 33], True, 3) and [i["codigo"] for i in saida["a_vista"]] == [55, 33]


def test_sem_prazo_as_leituras_que_discordam_so_no_tamanho_nao_perguntam_nada():
    saida = escolha.pensar_ate_o_fim("durex", lambda nomes: ITENS, _no_mac("11", "22", "22")[1])
    assert (codigos(saida)[:2], saida["duvida"], saida["a_vista"]) == ([22, 11], True, [])


def test_a_conferencia_de_comprador_nasce_desligada_e_ligada_poe_na_frente_a_primeira_que_serve():
    def pensar(conferida, **mais):
        corpos, perguntar = _no_mac("22, 11", "22, 55", conferida)
        return corpos, codigos(escolha.pensar_ate_o_fim("durex 111.444.777" + "-35", lambda nomes: [NOVO, *ITENS] if nomes else ITENS, perguntar, **mais))
    corpos, desligada = pensar("22: ajuste\n55: sim")
    assert desligada[0] == 22 and len(corpos) == 3
    corpos, ligada = pensar("22: fixa a largura / ajuste\n55: nada, sim / sim\n11: nada / sim", conferir=True)
    assert ligada[:3] == [55, 22, 11] and corpos[-1]["model"] == escolha.MODELO_QUE_CONFERE != escolha.MODELO_QUE_ESCOLHE and "444.777" not in str(corpos[-1])
    assert pensar("22: fixa a largura, sim / ajuste\n55: é outra coisa / não", conferir=True)[1] == desligada      # nenhuma serve sem mexer: fica a ordem de quem escolheu


def test_sem_prazo_as_leituras_que_discordam_mostram_as_tres_e_a_terceira_desempata():
    saida = escolha.pensar_ate_o_fim("durex", lambda nomes: [NOVO, *ITENS] if nomes else ITENS, _no_mac("33", "44", "33, 11")[1])
    assert codigos(saida)[:2] == [33, 44] and saida["duvida"] and [i["codigo"] for i in saida["a_vista"]][:2] == [33, 44]
    with pytest.raises(escolha.EscolhaIndisponivel):
        escolha.pensar_ate_o_fim("durex", lambda nomes: [], _no_mac("1", "1")[1])
