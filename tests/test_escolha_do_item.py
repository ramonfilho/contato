"""A escolha do item do pedido pelo modelo (contato/escolha_do_item.py), sem chamar modelo nenhum."""
import time

import pytest

from contato import escolha_do_item as escolha
from contato import juiz_da_base_de_leitura as juiz

ITENS = [{"tipo": "material", "codigo": c, "descricao": d, "classe": "", "orgaos": 10 * n, "exemplo": "durex largo", "nota": -n}
         for n, (c, d) in enumerate([(11, "FITA ADESIVA, LARGURA 12 MM"), (22, "FITA ADESIVA, LARGURA 48 MM"), (33, "FITA CREPE"), (44, "COLA BASTÃO")])]
NOVO = {**ITENS[0], "codigo": 55, "descricao": "FITA EMPACOTAMENTO"}


class Modelo:
    """O modelo maior, que lê a lista numerada e responde na hora. Texto None é a falha, e a demora é em segundos."""
    def __init__(self, maior="2, 3, 1, 95", demora=0.0):
        self.maior, self.demora, self.corpos = maior, demora, []

    def __call__(self, chave, corpo, tempo=None):
        self.corpos.append(corpo)
        time.sleep(self.demora)
        if self.maior is None:
            raise juiz.ErroDoJuiz("fora do ar")
        return {"content": [{"type": "text", "text": self.maior}], "stop_reason": "end_turn", "usage": {"input_tokens": 1000, "output_tokens": 14}}


def escolher(modelo, texto="durex largo", itens=ITENS, **mais):
    return escolha.escolher(texto, lambda nomes: itens, "chave", modelo, **mais)


def codigos(saida):
    return [i["codigo"] for i in saida["itens"]]


def a_vista(saida):
    return [i["codigo"] for i in saida["a_vista"]]


@pytest.mark.parametrize("maior,duvidou", [("2, 3, 1, 95", False), ("2, 3, 1, 70", False), ("2, 3, 1, 69", True)])
def test_vale_a_escolha_do_modelo_numa_pergunta_so_e_as_tres_ficam_sempre_a_vista(maior, duvidou):
    """Ramon, 31/12/2026: "Se o item certo aparece nas três escolhas recomendadas, beleza. Se não reprovado total"."""
    modelo = Modelo(maior)
    saida = escolher(modelo)
    assert (codigos(saida), saida["por"], saida["duvidou"], a_vista(saida), len(modelo.corpos)) == ([22, 33, 11, 44], "escolha", duvidou, [22, 33, 11], 1)


VENTILADORES = [{**ITENS[0], "codigo": c, "descricao": d} for c, d in ((1, "VENTILADOR, TIPO: COLUNA, TIPO HÉLICE: 03 PÁS, DIÂMETRO: 40 CM"), (2, "VENTILADOR, TIPO: COLUNA, DIÂMETRO: 45 CM"),
                                                                    (3, "VENTILADOR, TIPO: COLUNA, DIÂMETRO: 40 CM"), (4, "VENTILADOR, TIPO: COLUNA, COR: PRETA"), (5, "VENTILADOR, TIPO: COLUNA"))]


@pytest.mark.parametrize("maior,por,tres", [("1, 2, 3, 95", "escolha", [3, 1, 2]), (None, "conta", [3, 4, 1])])
def test_o_que_contraria_o_pedido_perde_a_frente_e_as_tres_do_modelo_ficam(maior, por, tres):
    """O de 6 pás não existe: o de 40 cm que não diz as pás vai para a frente do de 3 pás. Com o modelo, nenhum item de fora entra."""
    saida = escolher(Modelo(maior), texto="ventilador de coluna 6 pás 40 cm", itens=VENTILADORES)
    assert (a_vista(saida), saida["por"]) == (tres, por) and sorted(codigos(saida)) == [1, 2, 3, 4, 5]


def test_com_certeza_o_outro_tipo_vai_para_o_fim_das_tres():
    servico = {**ITENS[0], "tipo": "servico", "codigo": 9, "descricao": "LOCAÇÃO DE EQUIPAMENTO"}
    itens = [ITENS[0], servico, *ITENS[1:]]
    assert a_vista(escolher(Modelo("1, 2, 3, 95"), itens=itens)) == [11, 22, 9] and a_vista(escolher(Modelo("1, 2, 3, 40"), itens=itens)) == [11, 9, 22]


@pytest.mark.parametrize("maior", ["1, 2, 3, 96", "1, 2, 3, 40", None])
def test_quem_pede_um_servico_nao_ve_material_nas_opcoes(maior):
    """31/12/2026: "manutenção de impressoras" mostrava dois kits de peças ao lado do serviço certo. Eles continuam na lista."""
    itens = [{**ITENS[0], "tipo": t, "codigo": c, "descricao": d} for c, t, d in ((1, "servico", "SERVICOS DE MANUTENCAO DE IMPRESSORAS"), (2, "material", "CONJUNTO MANUTENÇÃO IMPRESSORA, TIPO: LEXMARK"),
                                                                                  (3, "material", "CONJUNTO MANUTENÇÃO IMPRESSORA, TIPO: XEROX"))]
    saida = escolher(Modelo(maior), texto="manutenção de impressoras", itens=itens)
    assert a_vista(saida) == [1] and sorted(codigos(saida)) == [1, 2, 3]


CAFES = [{**ITENS[0], "tipo": t, "codigo": c, "descricao": d} for c, t, d in ((1, "servico", "FORNECIMENTO DE REFEICOES / LANCHES / SALGADOS / DOCES"), (2, "material", "CAFÉ, APRESENTAÇÃO: TORRADO MOÍDO"),
                                                                              (3, "material", "CAFÉ, APRESENTAÇÃO: SOLÚVEL"), (4, "material", "CAFÉ, APRESENTAÇÃO: GRÃO"))]


@pytest.mark.parametrize("maior", ["1, 2, 3, 96", "1, 2, 3, 40", "1, 40", None])
def test_a_primeira_escolha_do_outro_tipo_continua_nas_opcoes(maior):
    """31/12/2026: em "café preto adoçado" o modelo escolhia o fornecimento de lanches, e a tela mostrava três cafés em pó."""
    assert 1 in a_vista(escolher(Modelo(maior), texto="café preto de boa qualidade adoçado", itens=CAFES))


@pytest.mark.parametrize("leituras", [("1, 2, 3", "1, 2, 3"), ("2, 3", "1, 2, 3", "1, 2")])
def test_sem_prazo_a_primeira_escolha_do_outro_tipo_continua_nas_opcoes(leituras):
    assert 1 in a_vista(escolha.pensar_ate_o_fim("café preto de boa qualidade adoçado", lambda nomes: CAFES, _no_mac(*leituras)[1]))


@pytest.mark.parametrize("maior,demora", [(None, 0.0), ("3, 95", 1.0), ("não sei", 0.0), ("99, 95", 0.0)])
def test_sem_resposta_que_sirva_fica_o_primeiro_da_conta_dentro_do_prazo(maior, demora):
    comeco = time.perf_counter()
    saida = escolher(Modelo(maior, demora), prazo_s=0.3)
    assert (codigos(saida), a_vista(saida), saida["por"]) == ([11, 33, 44, 22], [11, 33, 44], "conta") and time.perf_counter() - comeco < 0.6
    assert demora or 0 < saida["custo"] < 0.01      # a pergunta que não voltou também se paga


def test_sem_o_modelo_as_tres_sao_coisas_diferentes_e_tres_tamanhos_do_mesmo_nao_gastam_as_opcoes():
    itens = [{"tipo": "material", "codigo": n, "descricao": d} for n, d in enumerate([
        "POSTE, MATERIAL: CONCRETO, ALTURA: 9 M", "POSTE, MATERIAL: CONCRETO, ALTURA: 11 M", "POSTE, MATERIAL: AÇO, ALTURA: 9 M", "POSTE, MATERIAL: AÇO, ALTURA: 7 M", "POSTE, MATERIAL: MADEIRA"])]
    assert [i["codigo"] for i in escolha.diferentes(itens, "poste de 9 metros")] == [0, 2, 4] and len(escolha.diferentes(itens[:2])) == 1
    assert len(escolha.diferentes(itens, "poste de concreto de 9 metros")) == 1      # o pedido já diz qual


@pytest.mark.parametrize("um,outro,tipos,sao_diferentes", [
    ("LEGUME EM CONSERVA, TIPO: AZEITONA VERDE", "LEGUME EM CONSERVA, TIPO: AZEITONA PRETA", "mm", True),
    ("MARRETA, MATERIAL: AÇO FORJADO E TEMPERADO", "MARRETA, MATERIAL: AÇO FORJADO SAE 1045", "mm", False),
    ("LUMINÁRIA, TIPO: PÚBLICA", "LUMINÁRIA ILUMINAÇÃO PÚBLICA, LÂMPADA: LED", "mm", False),
    ("LICENCIAMENTO DE DIREITOS PERMANENTES DE USO PARA SERVIDOR", "LICENCIAMENTO DE DIREITOS PERMANENTES DE USO PARA ESTAÇÃO", "ss", False),
    ("INSTALACAO / MANUTENCAO - CERCA / ALAMBRADO", "OBRAS CIVIS PUBLICAS ( CONSTRUCAO )", "ss", True),
    ("PELICULA FILTRO SOLAR", "INSTALACAO DE PELICULA FILTRO SOLAR", "ms", True)])
def test_so_e_outra_coisa_o_que_muda_o_que_chega_na_prefeitura(um, outro, tipos, sao_diferentes):
    itens = [{"tipo": {"m": "material", "s": "servico"}[t], "codigo": n, "descricao": d} for n, (t, d) in enumerate(zip(tipos, (um, outro), strict=True))]
    assert escolha.diferentes(itens, "um pedido qualquer") == (itens if sao_diferentes else itens[:1])


def test_sem_item_nenhum_a_linha_nao_muda():
    with pytest.raises(escolha.EscolhaIndisponivel):
        escolher(Modelo(), itens=[])


def test_a_descricao_vai_sem_os_rotulos_que_nao_dizem_nada():
    assert escolha._enxuta("BOLSA , APLICAÇÃO: RESGATE , QUANTIDADE BOLSOS: 4 UN, CARACTERÍSTICAS ADICIONAIS: ALÇA ") == "bolsa, uso: resgate, qtd bolsos: 4 un, alça"


def _seringas(agulhas, meio="TIPO VEDAÇÃO: ÊMBOLO DE BORRACHA , ADICIONAL: GRADUADA, NUMERADA , "):
    return [{**ITENS[0], "codigo": n, "descricao": f"SERINGA, MATERIAL: POLIPROPILENO , CAPACIDADE: {ml} ML, TIPO BICO: BICO CENTRAL LUER LOCK OU SLIP , {meio}" + (f"TIPO AGULHA: C/ AGULHA {a} , " if a else "")
             + "ESTERILIDADE: ESTÉRIL, DESCARTÁVEL , APRESENTAÇÃO: EMBALAGEM INDIVIDUAL"} for n, (ml, a) in enumerate(agulhas, 1)]


def _lidas(itens):
    return [l.partition(". Material. ")[2] for l in escolha.corpo_na_hora("seringa 5 ml com agulha", itens)["messages"][0]["content"].splitlines()[3:]]


def test_o_que_muda_entre_os_itens_do_mesmo_nome_chega_ao_modelo_mesmo_com_o_corte():
    """Em 31/12/2026 dez seringas chegaram com o texto igual, porque o corte vinha antes da agulha."""
    itens = _seringas([(5, ""), (5, "25 G X 1"), (5, "22 G X 1"), (20, "")] * 5)
    lidas = _lidas(itens)
    assert lidas[1].startswith("seringa, tipo agulha: c/ agulha 25 g x 1, material: polipropileno, capacidade: 5 ml") and "agulha 22 g x 1" in lidas[2] and lidas[3].startswith("seringa, capacidade: 20 ml, material")
    assert lidas[0].startswith("seringa, material: polipropileno, capacidade: 5 ml, tipo bico") and "individual" not in lidas[0]      # o que se perde é o que quase todos dizem
    assert len(set(lidas[:4])) == 4 and itens == _seringas([(5, ""), (5, "25 G X 1"), (5, "22 G X 1"), (20, "")] * 5)      # o item que vai para a tela continua com a descrição do Catálogo


def test_o_texto_que_cabe_inteiro_e_o_nome_de_um_item_so_ficam_na_ordem_do_catalogo():
    assert _lidas(_seringas([(5, ""), (20, "22 G")], meio="")) == [f"seringa, material: polipropileno, capacidade: {ml} ml, tipo bico: bico central luer lock ou slip, {a}esterilidade: estéril, descartável, "
                                                                 "apresentação: embalagem individual {0}" for ml, a in ((5, ""), (20, "tipo agulha: c/ agulha 22 g, "))]
    so_um = {**ITENS[0], "descricao": "MESA, " + ", ".join(f"ROTULO {n}: {'x' * 20}" for n in range(20))}
    assert _lidas([so_um, *ITENS])[0].startswith("mesa, rotulo 0: xxxxxxxxxxxxxxxxxxxx, rotulo 1:")


def test_a_pergunta_leva_as_compras_e_nunca_o_cpf():
    modelo = Modelo()
    escolher(modelo, texto="durex para o servidor 111.444.777" + "-35")
    perguntas = [c["messages"][0]["content"] for c in modelo.corpos]
    assert len(perguntas) == 1 and not any("444.777" in p for p in perguntas)
    assert "2. Material. fita adesiva, largura 48 mm {10}" in next(c for c in modelo.corpos if c["model"] == escolha.MODELO_NA_HORA)["messages"][0]["content"]
    assert not any("thinking" in c for c in modelo.corpos if c["model"] != escolha.MODELO)      # os dois maiores não aceitam desligar o pensamento


def test_os_nomes_que_ja_sairam_servem_mesmo_quando_a_resposta_para_no_teto():
    dado = {"content": [{"type": "text", "text": "Pedido: durex\n- fita adesiva\n2. fita de empacotamento\nEsse pedido é um material, então a resposta começa pelo nome dele"}], "stop_reason": "max_tokens"}
    assert escolha.nomes(escolha._escrito(dado)) == ["fita adesiva", "fita de empacotamento"]


def test_a_escolha_mais_cara_possivel_custa_menos_de_um_centavo():
    """A pergunta no tamanho máximo e a resposta no teto, com o texto que mais rende pedaço de palavra nos 160 pedidos medidos."""
    corpo = escolha.corpo_na_hora("z" * 500, [{**ITENS[0], "codigo": 100000 + n, "descricao": "x" * 900} for n in range(20)])
    letras = len(corpo["system"][0]["text"]) + len(corpo["messages"][0]["content"])
    assert letras <= escolha.LETRAS_NA_HORA
    total = escolha._custo(escolha.MODELO_NA_HORA, {"input_tokens": int(letras / escolha.LETRAS_POR_PEDACO_NA_HORA), "output_tokens": corpo["max_tokens"]})
    assert total < 0.01, total      # a régua do Ramon de 27/12/2026: "Uma consulta de servidor não pode custar mais do que 1 centavo de dólar para ser feito com qualidade."


def _no_mac(primeira, segunda, terceira=""):
    """Responde às leituras sem prazo na ordem em que elas saem, e guarda as perguntas."""
    fila, corpos = iter(["fita empacotamento", primeira, segunda, terceira]), []
    return corpos, lambda corpo: corpos.append(corpo) or next(fila)


def test_sem_prazo_duas_leituras_iguais_nao_tem_duvida_e_a_segunda_le_os_itens_dos_nomes():
    corpos, perguntar = _no_mac("22, 11", "22, 55")
    saida = escolha.pensar_ate_o_fim("durex", lambda nomes: [NOVO, *ITENS] if nomes else ITENS, perguntar)
    assert (codigos(saida)[:3], a_vista(saida), saida["duvida"]) == ([22, 55, 11], [22, 55, 11], False)
    assert [(c.get("output_config") or {}).get("effort") for c in corpos] == [None, "low", "medium"] and {c["max_tokens"] for c in corpos[1:]} == {escolha.MAX_TOKENS_SEM_PRAZO}
    assert "55." not in corpos[1]["messages"][0]["content"] and "55." in corpos[2]["messages"][0]["content"]


def test_sem_prazo_vale_a_segunda_leitura_quando_ela_escolhe_o_item_que_so_ela_leu():
    """A terceira lê a mesma lista da primeira. Ela votava sempre contra o item que só os nomes trouxeram, como o livro de ponto e a consultoria contábil dos 100 pedidos."""
    corpos, perguntar = _no_mac("33", "55", "33")
    saida = escolha.pensar_ate_o_fim("durex", lambda nomes: [NOVO, *ITENS] if nomes else ITENS, perguntar)
    assert (codigos(saida)[:2], saida["duvida"], len(corpos)) == ([55, 33], True, 3) and a_vista(saida)[:2] == [55, 33]


def test_sem_prazo_a_terceira_leitura_desempata_e_as_tres_ficam_a_vista():
    saida = escolha.pensar_ate_o_fim("durex", lambda nomes: ITENS, _no_mac("11", "22", "22")[1])
    assert (codigos(saida)[:2], saida["duvida"], a_vista(saida)[:2]) == ([22, 11], True, [22, 11])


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
    assert codigos(saida)[:2] == [33, 44] and saida["duvida"] and a_vista(saida)[:2] == [33, 44]
    with pytest.raises(escolha.EscolhaIndisponivel):
        escolha.pensar_ate_o_fim("durex", lambda nomes: [], _no_mac("1", "1")[1])
