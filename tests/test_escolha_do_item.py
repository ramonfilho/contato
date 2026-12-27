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
        qual = 1 if corpo["messages"][0]["content"].endswith(escolha.DIRETO) else 0 if corpo["model"] == escolha.MODELO else 2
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
    assert not escolher(Modelo())["a_vista"]      # o modelo barato concorda com quem pensou: aparece um item só
    assert not escolher(Modelo(direto="44", pensando="11"))["a_vista"]      # e a conta do banco também vale como voto


@pytest.mark.parametrize("demora,pensando", [((0, 0, 0), None), ((0, 0, 1.0), "33")])
@pytest.mark.parametrize("direto,primeiro,por", [("11, 22", 11, "maioria"), ("22, 11", 22, "direto")])
def test_quem_pensa_demais_ou_falha_da_lugar_aos_que_responderam_sem_pensar_no_prazo(demora, pensando, direto, primeiro, por):
    comeco = time.perf_counter()
    saida = escolher(Modelo(direto=direto, pensando=pensando, demora=demora), prazo_s=0.3)
    assert (codigos(saida)[0], saida["por"]) == (primeiro, por) and time.perf_counter() - comeco < 0.6
    assert saida["a_vista"] == []      # o pensamento cortado não é dúvida para a pessoa resolver: o Mac pensa no texto até o fim


def test_quando_os_nomes_e_a_conta_dizem_o_mesmo_item_ele_ganha_do_modelo_barato():
    igual = escolha.escolher("durex", lambda nomes: ITENS, "chave", Modelo(direto="33", pensando=None))
    assert (codigos(igual)[:2], igual["por"]) == ([11, 33], "maioria")


def test_sem_resposta_nenhuma_fica_o_primeiro_da_conta_e_sem_item_nenhum_a_linha_nao_muda():
    saida = escolher(Modelo(None, None, None))
    assert (codigos(saida), saida["por"]) == ([11, 22, 33, 44], "conta") and 0 < saida["custo"] < 0.01      # a pergunta que não voltou também se paga
    assert codigos(escolher(Modelo(direto="999", pensando="não sei")))[0] == 11      # código que não estava na pergunta não conta
    with pytest.raises(escolha.EscolhaIndisponivel):
        escolher(Modelo(), itens=[])


def test_a_pergunta_leva_as_compras_e_nunca_o_cpf_e_so_a_direta_pede_pressa():
    modelo = Modelo()
    escolher(modelo, texto="durex para o servidor 111.444.777" + "-35")
    perguntas = [c["messages"][0]["content"] for c in modelo.corpos]
    assert len(perguntas) == 3 and not any("444.777" in p for p in perguntas)
    pensa, direta = (next(c for c in modelo.corpos if ("Finalistas" in c["messages"][0]["content"]) and c["max_tokens"] == teto) for teto in (escolha.MAX_TOKENS_PENSANDO, escolha.MAX_TOKENS_DIRETO))
    assert all("22. Material. FITA ADESIVA, LARGURA 48 MM {10 órgãos: durex largo}" in c["messages"][0]["content"] for c in (pensa, direta))
    assert (pensa["model"], "thinking" in pensa) == (escolha.MODELO_QUE_ESCOLHE, False)
    assert (direta["model"], direta["thinking"]) == (escolha.MODELO, {"type": "disabled"}) and direta["messages"][0]["content"].endswith(escolha.DIRETO)


def test_a_escolha_mais_cara_possivel_custa_menos_de_um_centavo():
    """Doze finalistas com a descrição e o exemplo no tamanho máximo, quem pensa no teto, os nomes fora do cache e o texto mais caro que apareceu nos 100 pedidos medidos."""
    cheio = [{**ITENS[0], "codigo": 100000 + n, "descricao": "x" * 900, "exemplo": "y" * 120} for n in range(escolha.FINALISTAS_LIDOS)]
    total = 0.0
    for pensando, saida in ((False, escolha.MAX_TOKENS_DIRETO), (True, escolha.MAX_TOKENS_PENSANDO)):
        corpo = escolha.corpo_da_escolha("z" * 500, cheio, pensando)
        letras = len(corpo["system"][0]["text"]) + len(corpo["messages"][0]["content"])
        assert letras <= escolha.LETRAS_DA_PERGUNTA + len(escolha.DIRETO)
        total += escolha._custo(corpo["model"], {"input_tokens": int(letras / escolha.LETRAS_POR_PEDACO), "output_tokens": saida})
    dos_nomes = escolha.corpo_dos_nomes("z" * 500)
    total += escolha._custo(escolha.MODELO, {"cache_creation_input_tokens": int(len(dos_nomes["system"][0]["text"]) / 2.3), "output_tokens": escolha.MAX_TOKENS_DOS_NOMES})
    assert total < 0.01, total      # a régua do Ramon de 27/12/2026: "Uma consulta de servidor não pode custar mais do que 1 centavo de dólar para ser feito com qualidade."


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


def test_na_duvida_so_ficam_a_vista_as_coisas_diferentes_que_o_modelo_separou():
    saida = escolher(Modelo(direto="33", pensando="22, 33, 11"))
    assert [i["codigo"] for i in saida["a_vista"]] == [22, 33] and saida["itens"][0]["codigo"] == 22      # 11 é a mesma fita com outra largura, e 55 veio só da busca
    assert not escolher(Modelo(direto="33", pensando="22, 11"))["a_vista"]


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
