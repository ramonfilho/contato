"""O estudo e o termo tomam o mesmo lado em cada assunto, e o que foge dele traz o certo (contato/redator_posicoes.py)."""
import pytest

from contato import redator_posicoes as posicoes

LADOS = [
    ("atestado", "exige", "A empresa deverá apresentar atestado de que já organizou corrida de porte parecido."),
    ("atestado", "dispensa", "Não será exigido atestado de capacidade técnica, porque a entrega é imediata."),
    ("amostra", "dispensa", "A amostra não é exigida."), ("amostra", "exige", "A primeira colocada será convocada para apresentar amostra de um colete."),
    ("sigilo", "sigiloso", "A pesquisa de preços tem caráter sigiloso até o fim da fase de lances."),
    ("peca", "inclusa", "O preço do mês já inclui as peças de reposição."), ("peca", "a_parte", "O Município pagará apenas pelas peças necessárias."),
    ("peca", "a_parte", "A contratada só troca depois de o fiscal aprovar o orçamento da peça."),
    ("subcontratacao", "veda", "É vedada a subcontratação do serviço."), ("subcontratacao", "permite", "Admite-se a subcontratação do transporte."),
    ("descarga", "contratada", "A contratada fará a descarga dos sacos no depósito."), ("descarga", "municipio", "Também será preciso pessoal para descarregar as embalagens."),
    ("forma", "direta", "A solução escolhida é a compra direta do produto."), ("recebe_provisorio", "fiscal", "O recebimento provisório será feito pelo fiscal do contrato."),
    ("paga_quando", "por_mes", "O pagamento será mensal."),
]


@pytest.mark.parametrize(("assunto", "lado", "frase"), LADOS)
def test_o_lado_de_cada_frase(assunto, lado, frase):
    assert posicoes.lado(posicoes.POR_CHAVE[assunto], frase) == lado


def test_frase_de_outro_assunto_nao_toma_lado():
    assert posicoes.ditas(["O objeto é a compra de ração.", "A entrega é única, no depósito."]) == {}


def test_a_ficha_manda_depois_o_estudo_e_por_fim_a_lei():
    estudo = ["A empresa deverá apresentar atestado de fornecimento.", "É vedada a subcontratação."]
    p = posicoes.decidir({"decide": {"amostra": {"exige": True}}}, "material", estudo)
    assert (p["amostra"]["lado"], p["atestado"]["lado"], p["sigilo"]["lado"]) == ("exige", "exige", "publico")
    assert p["subcontratacao"]["origem"] == "estudo técnico desta compra"
    assert posicoes.decidir({"decide": {"posicoes": {"atestado": {"lado": "dispensa"}}}}, "material", estudo)["atestado"]["lado"] == "dispensa"


def test_a_frase_que_foge_da_ficha_volta_com_o_certo():
    p = posicoes.decidir({}, "servico", ["O preço do mês já inclui as peças."])
    assert posicoes.contradiz("O Município pagará apenas pelas peças necessárias.", p) == [posicoes.POR_CHAVE["peca"].certo["inclusa"]]
    assert posicoes.contradiz("O preço do mês já inclui as peças.", p) == []


def test_as_divergencias_entre_o_estudo_e_o_termo():
    estudo, termo = ["A empresa deverá apresentar atestado de corrida parecida."], ["Não se exige atestado de capacidade técnica."]
    achadas = posicoes.entre(termo, estudo, posicoes.decidir({}, "servico", estudo))
    assert [(d["assunto"], d["trecho"], d["contra"]) for d in achadas] == [("atestado", termo[0], estudo[0])]
    assert posicoes.entre(estudo, estudo, {}) == []
