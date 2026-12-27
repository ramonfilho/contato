"""Cada problema repetido da segunda leitura (27/12/2026) é achado num documento pequeno, e o documento certo passa limpo (contato/redator_vicios.py)."""
import pytest

from contato import redator_vicios as vicios

CASOS = [
    (1, "estudo_tecnico", "servico", "O produto terá registro em vigor no órgão que regula a alimentação animal."),
    (1, "termo_de_referencia", "material", "O colete segue a Portaria 18 do D Log, de 2006."),
    (1, "estudo_tecnico", "servico", "A corrida gratuita não pede chancela de federação."),
    (2, "termo_de_referencia", "material", "O teor de cloro ativo é o que o rótulo e a ficha técnica do fabricante declaram."),
    (2, "termo_de_referencia", "servico", "Cabe à licitante dimensionar a duração adequada ao público."),
    (3, "estudo_tecnico", "material", "A despesa sai do elemento de material de consumo, confirmada pela CCOAF."),
    (4, "estudo_tecnico", "material", "A contratação está prevista na linha 483 do plano anual de contratações de 2026."),
    (6, "estudo_tecnico", "servico", "A compra anterior deste serviço foi feita por credenciamento."),
    (7, "estudo_tecnico", "material", "Fará o mesmo com o princípio ativo do algicida."),
    (8, "estudo_tecnico", "material", "[FALTA: a conta das quantidades, com o número médio de cães]"),
    (14, "termo_de_referencia", "servico", "O recebimento provisório é do fiscal, com a conferência sumária."),
    (15, "termo_de_referencia", "material", "O valor ultrapassa o limite de R$ 80.000,00 da Lei Complementar 123/2006."),
    (16, "termo_de_referencia", "material", "O nome, o cargo e a matrícula de quem assina por a superintendência entram aqui no dia da assinatura."),
    (18, "termo_de_referencia", "material", "A entrega é no endereço [FALTA: o endereço da entrega]."),
    (19, "termo_de_referencia", "material", "Conforme a Lei Federal n° 14.1333/2021."),
    (20, "estudo_tecnico", "servico", "A ficha veda a subcontratação."),
    (22, "estudo_tecnico", "material", "Este estudo avalia que há poucos fornecedores capazes de atender ao objeto."),
    (22, "estudo_tecnico", "servico", "A demanda crescente dos últimos meses pede reforço."),
]


def _parte(texto, titulo="PARTE", **mais):
    return {"chave": "", "titulo": titulo, "texto": texto, "quadros": [], "avisos": [], **mais}


@pytest.mark.parametrize(("numero", "tipo", "natureza", "frase"), CASOS)
def test_cada_problema_e_achado_com_o_trecho(numero, tipo, natureza, frase):
    achados = [v for v in vicios.ler([_parte(frase)], tipo=tipo, natureza=natureza, compra={"data_do_documento": "2027-01-04"}) if v.numero == numero]
    assert achados and achados[0].trecho in frase and achados[0].porque


def test_o_documento_certo_passa_limpo():
    estudo = ("O colete segue a Portaria COLOG 289/2026, do Exército.\n\nO teor de cloro ativo é de no mínimo 65%.\n\nO valor estimado é de R$ 36.300,00.\n\n"
              "A dotação é a indicada pela secretaria, a confirmar pela CCOAF antes da reserva.\n\nHá 41 compras de 34 órgãos deste item no portal nacional, e 12 fabricantes diferentes.")
    assert vicios.ler([_parte(estudo)], tipo="estudo_tecnico", natureza="material") == []


def test_o_que_a_pessoa_confirmou_nao_e_problema():
    frase = "A contratação está prevista na linha 214 do plano anual de contratações de 2027."
    for compra in ({"pedido": {"linha_do_plano": {"confirmado": True}}}, {"linha_do_plano": "linha 214 do plano de 2027"}):
        assert not [v for v in vicios.ler([_parte(frase)], tipo="estudo_tecnico", compra=compra) if v.numero == 4]


def test_o_risco_que_e_do_municipio():
    quadro = {"titulo": "Mapa de riscos", "cabeca": [], "linhas": [["Atraso", "Acompanhar o prazo e aplicar multa", "Contratada"], ["Atraso", "Entregar no prazo", "Contratada"]]}
    assert [v.trecho for v in vicios.ler([_parte("", "MAPA DE RISCOS", quadros=[quadro])], tipo="estudo_tecnico") if v.numero == 21] == ["Atraso | Acompanhar o prazo e aplicar multa | Contratada"]


def test_estudo_e_termo_que_se_contradizem_trazem_o_certo():
    estudo, termo = [_parte("A empresa deverá apresentar atestado de corrida parecida.")], [_parte("Não se exige atestado de capacidade técnica.", "HABILITAÇÃO")]
    achado = next(v for v in vicios.ler(termo, tipo="termo_de_referencia", natureza="servico", outro=estudo) if v.numero == 10)
    assert "atestado" in achado.certo


def test_o_que_a_ficha_anotou_tem_destino():
    recusado, junta = {"dado": "linha 278 do plano", "porque": "é de outra secretaria"}, "a lista das 95 cadeiras, com marca e modelo"
    def quais(texto, decide, avisos=()):
        return [v.porque for v in vicios.ler([{**_parte(texto), "avisos": list(avisos)}], tipo="termo_de_referencia", natureza="servico", ficha={"decide": decide}) if v.numero == 5]
    assert quais("A compra não consta do plano.", {"recusados": [recusado]}) == [] and "outra secretaria" in quais("A compra está na linha 278.", {"recusados": [recusado]})[0]
    assert quais("São 95 cadeiras.", {"recusados": [], "junta": junta}) and not quais("São 95 cadeiras.", {"recusados": [], "junta": junta}, [{"trecho": junta, "porque": "Confira: junte."}])


@pytest.mark.parametrize("frase", ["A ração vem em sacos de 15 a 25 kg de peso líquido declarado no rótulo.", "A participação será definida pelo valor de cada item na pesquisa de preços.",
                                   "A execução seguirá a demanda de cada feira, definida na ordem de serviço, até as 120 diárias de tenda.", "A compra em escala de atacado reduz o frete, e a troca sai em até 5 dias úteis."])
def test_a_frase_certa_nao_e_problema(frase):
    assert not [v for v in vicios.ler([_parte(frase)], tipo="estudo_tecnico", natureza="material") if v.numero in (2, 10)]


def test_o_limite_da_microempresa_e_o_do_ano_do_documento():
    frase = "O item é só para microempresa, porque o valor dele não passa de R$ 80.000,00."
    assert [v.numero for v in vicios.ler([_parte(frase)], tipo="estudo_tecnico", natureza="material", compra={"data_do_documento": "2027-01-04"})] == [15]
    assert vicios.ler([_parte(frase)], tipo="estudo_tecnico", natureza="material", compra={"data_do_documento": "2026-12-27"}) == []


def test_le_um_texto_corrido_com_titulos_e_tabela():
    partes = vicios.partes_do_texto("1. DO OBJETO\n\nCompra de ração.\n\nItens\nItem | Unidade\n1 | quilo\n\n[Ao lado do texto, na tela: x]\n  5%.\n\n2. DO PREÇO\n\nO valor é R$ 10,00.\n")
    assert [p["titulo"] for p in partes] == ["DO OBJETO", "DO PREÇO"] and partes[0]["quadros"][0]["linhas"] == [["1", "quilo"]] and "5%" not in partes[0]["texto"]
