"""O estudo, o termo e o edital da mesma compra dizem o mesmo valor, a mesma quantidade, o mesmo prazo, o mesmo local e o mesmo de quem disputa. Os casos são os das leituras de 27/12/2026."""
import copy
from datetime import date

import pytest

from contato import edital, regras_do_edital, regras_por_tipo
from contato import entre_documentos as e
from contato.redator import Parte

FRALDAS = {"secretaria": "Secretaria Municipal de Saúde", "titulo": "Fraldas geriátricas", "data_do_documento": "2027-01-04",
           "itens": [{"texto": "fralda G", "quantidade": "60000", "unidade": "unidade", "tipo": "material"}, {"texto": "fralda EG", "quantidade": "36000", "unidade": "unidade", "tipo": "material"}],
           "entrega": {"local": "Almoxarifado Central da Saúde", "prazo": "15 dias corridos depois da ordem de fornecimento"},
           "preliminar": {"feita_em": "2026-12-27", "total": 114720.0, "itens": [{"unitario": 1.24, "total": 74400.0, "precos": 11, "menor": 0.95, "maior": 1.74, "de": "2026-03-19", "ate": "2026-11-19"},
                                                                                {"unitario": 1.12, "total": 40320.0, "precos": 4, "menor": 1.05, "maior": 1.20, "de": "2026-03-19", "ate": "2026-11-19"}]}}
DIGITADO = {"total": 251400.0, "itens": [{"unitario": 2.45, "total": 147000.0}, {"unitario": 2.9, "total": 104400.0}]}


def da_pesquisa(**mais):
    p = copy.deepcopy(FRALDAS["preliminar"])
    p["itens"][0].update(mais)
    return {**p, "total": round(sum(i["total"] for i in p["itens"]), 2)}


def partes(texto="As fraldas são entregues no Almoxarifado Central da Saúde."):
    return [Parte(1, "local_e_condicoes_de_entrega", "Entrega", texto=texto), Parte(2, "valor_estimado", "Valor", texto="O valor sai da pesquisa.")]


def olhar(texto, compra=FRALDAS, tipo="estudo_tecnico"):
    return e.conferir(tipo, compra, partes(texto), "material", regras_por_tipo.participacao(compra, "material"))


def test_o_termo_com_o_mesmo_valor_do_estudo_nao_explica_nada():
    assert e.frase_do_valor({**FRALDAS, "precos": da_pesquisa()}) == "" and e.conferir("termo_de_referencia", {**FRALDAS, "precos": da_pesquisa()}, partes(), "material") == []


def test_o_valor_que_muda_sai_com_a_diferenca_e_a_origem_dos_dois():
    f = e.frase_do_valor({**FRALDAS, "precos": da_pesquisa(unitario=1.30, total=78000.0, precos=12)})
    for dito in ("R$ 114.720,00", "R$ 118.320,00", "3% a mais", "No item 1", "R$ 1,24", "11 preços", "R$ 1,30", "12 preços", "19/03/2026"):
        assert dito in f, dito
    assert "item 2" not in f


def test_o_preco_digitado_sem_origem_e_acima_da_pesquisa_segura_o_termo():
    p = partes()
    achadas = e.conferir("termo_de_referencia", {**FRALDAS, "precos": DIGITADO}, p, "material")
    assert {d.assunto for d in achadas} == {"valor"} and any("R$ 1,74" in d.porque for d in achadas)
    sobra = e.consertar(p, achadas)
    e.segurar(p, sobra)
    assert len(sobra) == 4 and "[FALTA: acertar valor" in p[1].texto and p[1].avisos


@pytest.mark.parametrize("errada,certa", [
    ("O valor estimado da contratação é de R$ 251.400,00, em duas parcelas.", "R$ 114.720,00"),
    ("Os produtos serão entregues em até 30 (trinta) dias corridos, contados da ordem de fornecimento.", "em até 15 dias corridos"),
    ("A participação é ampla, sem reserva de cota, porque o item é único e não se divide.", "são só para microempresa"),
])
def test_a_frase_que_diverge_e_trocada_na_hora(errada, certa):
    p = partes("As fraldas vão para o Almoxarifado Central da Saúde. " + errada)
    achadas = e.conferir("estudo_tecnico", FRALDAS, p, "material", regras_por_tipo.participacao(FRALDAS, "material"))
    assert len(achadas) == 1 and e.consertar(p, achadas) == [] and certa in p[0].texto and errada not in p[0].texto and p[0].avisos


def test_o_local_que_o_documento_nao_diz_entra_e_o_prazo_da_troca_nao_e_o_da_entrega():
    assert [d.assunto for d in olhar("As fraldas são entregues no endereço que a ordem indicar.")] == ["local"]
    assert olhar("Entrega no Almoxarifado Central da Saúde. O item recusado é trocado em 5 dias úteis, e a entrega da amostra sai em 7 dias úteis da ordem de fornecimento.") == []


def test_o_estudo_ja_diz_quem_disputa_pelo_valor_preliminar():
    assert "só para microempresa" in regras_por_tipo.participacao(FRALDAS, "material") and e.regimes(FRALDAS, "material") == {"1": "exclusivo", "2": "exclusivo"}
    assert e.regimes({**FRALDAS, "precos": DIGITADO}, "material") == {"1": "cota", "2": "exclusivo"}


def test_o_edital_nao_aceita_preco_acima_do_maior_da_pesquisa():
    compra = {**FRALDAS, "precos": DIGITADO}
    assert [i["unitario"] for i in edital.itens_com_valor(compra)] == [2.45, 2.9]
    baixou = edital.itens_com_valor(e.com_o_teto(compra))
    assert [i["unitario"] for i in baixou] == [1.74, 1.20] and [i["total"] for i in baixou] == [104400.0, 43200.0] and e.com_o_teto(compra)["precos"]["total"] == 147600.0
    assert "R$ 1,74" in e.no_edital(e.acima_da_pesquisa(compra), [], [])[0]["pedido"]


def test_o_edital_acha_a_cota_num_item_que_o_termo_deixa_so_para_microempresa():
    conta = regras_do_edital.participacao([{"total": 147000.0, "quantidade": 60000}, {"total": 104400.0, "quantidade": 36000}], "material", date(2026, 12, 29))
    termo = [{"texto": regras_por_tipo.participacao({**FRALDAS, "precos": DIGITADO}, "material")}]
    assert [d["o_que"] for d in e.no_edital([], conta, termo)] == ["quem disputa o item 2"]
    assert e.no_edital([], regras_do_edital.participacao([{"total": 147000.0, "quantidade": 60000}, {"total": 104400.0, "quantidade": 36000}], "material", date(2027, 1, 5)), termo) == []
