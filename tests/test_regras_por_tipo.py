"""As regras por tipo de compra: cada tipo com o seu recebimento, a multa do Decreto 1.998/2026, a vigência que cobre a execução e o que ninguém confirmou só como indicado."""
from __future__ import annotations

import re

import pytest

from contato import redator
from contato import regras_por_tipo as rt

PEDIDOS = {rt.MATERIAL: ("Ração para o centro de zoonoses", "ração de cão adulto", "material"), rt.SERVICO: ("Manutenção das cadeiras odontológicas", "manutenção de cadeira odontológica", "servico"),
           rt.MAO_DE_OBRA: ("Serviço de portaria nos parques", "posto de porteiro diurno", "servico"), rt.LOCACAO: ("Locação de freezers para a vacinação", "freezer horizontal", "material")}


def compra(tipo: str, **mais) -> dict:
    titulo, texto, de = PEDIDOS[tipo]
    return {"secretaria": "Secretaria Municipal de Meio Ambiente", "titulo": titulo, "itens": [{"texto": texto, "tipo": de, "quantidade": "10", "unidade": "unidade"}],
            "entrega": {"local": "Sede"}, "data_do_documento": "2027-01-04", **mais}


def ficha(c: dict) -> dict:
    return {"regras": redator.regras_da_compra(c), "decide": {}}


@pytest.mark.parametrize("tipo", rt.TIPOS)
def test_cada_tipo_tem_o_seu_texto_e_nenhuma_lacuna(tipo):
    c = compra(tipo)
    n = redator.natureza(c)
    assert rt.tipo_da_compra(c, n) == tipo
    f = ficha(c)
    corrido = " ".join(rt.parte_pronta("termo_de_referencia", k, c, n, f)["texto"] for k in rt.DO_PROGRAMA["termo_de_referencia"] if k != "orcamento") + " ".join(rt.clausulas("recebimento", c, n, f))
    assert "{" not in corrido and "FALTA" not in corrido and "14.1333" not in corrido
    assert ("sumária" in corrido) == (tipo == rt.MATERIAL)
    assert ("repactuação" in corrido) == (tipo == rt.MAO_DE_OBRA) and ("vistoria" in corrido) == (tipo == rt.LOCACAO)


def test_a_multa_e_a_do_decreto_com_o_piso():
    c = compra(rt.SERVICO)
    p = rt.parte_pronta("termo_de_referencia", "sancoes", c, "servico", ficha(c))
    assert "0,33" not in str(p) and "1.998/2026" in p["texto"] and "0,5% do valor do contrato" in p["texto"]
    assert [l[1] for l in p["quadros"][0]["linhas"]] == ["0,5% por dia, até 30% do valor do contrato", "5%", "3%", "30%"]


def test_a_execucao_cabe_na_vigencia():
    assert redator.regras_da_compra(compra(rt.SERVICO))["vigencia"]["valor"] == "14 meses"
    assert redator.regras_da_compra(compra(rt.SERVICO, entrega={"local": "Sede", "prazo": "10 meses, contados da ordem de serviço"}))["vigencia"]["valor"] == "12 meses"


def test_a_garantia_termina_na_validade():
    d = rt.acertar_a_garantia({"garantia": {"medida": "12 meses", "origem": "x"}, "requisitos": [{"exigencia": "Validade na entrega", "medida": "no mínimo 70% do prazo de validade"}]}, rt.MATERIAL)
    assert "12 meses" not in rt.frase_da_garantia(d["garantia"])


@pytest.mark.parametrize("dia, total, regime", [("2026-12-28", 132_000, "cota"), ("2026-12-28", 79_000, "exclusivo"), ("2027-01-04", 130_000, "exclusivo"), ("2027-01-04", 900_000, "cota")])
def test_a_micro_empresa_segue_o_limite_da_data_do_documento(dia, total, regime):
    c = compra(rt.MATERIAL, data_do_documento=dia, precos={"total": total, "itens": [{"unitario": total / 10, "total": total}]})
    assert redator.regras_da_compra(c)["participacao"]["valor"] == regime


def test_o_que_ninguem_confirmou_sai_como_indicado_e_o_que_nao_serve_fica_de_fora():
    d = {"codigo": "1211.18.542.0001.2134.33903000", "origem": "A compra 215/2026 usou.", "confirmado": False, "texto": "x"}
    frase, aviso = rt.dotacao(compra(rt.MATERIAL, pedido={"dotacao": d}), "material")
    assert "indicada" in frase and "confirmada" not in frase and aviso["trecho"] in frase
    assert rt.dotacao(compra(rt.MATERIAL, pedido={"dotacao": {**d, "codigo": "1211.18.542.0001.2134.33903900"}}), "material") == ("", None)
    linha = {"numero": 483, "ano": 2027, "classe": "RAÇÃO ANIMAL", "secretaria": "Secretaria Municipal de Habitação", "valor": 9e6, "confirmado": False}
    assert "não consta" in rt.plano(compra(rt.MATERIAL, pedido={"linha_do_plano": linha}))[0]
    assert "indicada" in rt.plano(compra(rt.MATERIAL, pedido={"linha_do_plano": {**linha, "secretaria": "Secretaria Municipal de Meio Ambiente"}}))[0]


def test_todo_termo_tem_lugar_de_assinar_e_o_mapa_tem_o_dono_certo():
    chaves = [p.chave for p in redator.planejar("termo_de_referencia", compra(rt.MATERIAL))]
    assert chaves[-2:] == ["responsavel_pela_elaboracao", "aprovacao_do_ordenador"]
    assert rt.quem_responde("Acompanhar o prazo de 15 dias e aplicar multa por atraso") == "Contratante"
    assert rt.quem_responde("Entregar com embalagem lacrada") == "Contratada"
    assert rt.frase_do_tipo("Serão desclassificadas, de acordo com a Lei Federal n° 14.1333/2021, as propostas", rt.SERVICO).count("14.133/2021") == 1
    assert not re.search("reconhecida", rt.frase_do_tipo("instrumento particular, com firma reconhecida em cartório ou por meio de assinatura digital", rt.SERVICO))


def test_a_corrida_dura_um_dia_e_nao_doze_meses():
    c = compra(rt.SERVICO, titulo="Organização de uma corrida de rua", itens=[{"texto": "organização de corrida de rua", "tipo": "servico", "quantidade": "1", "unidade": "evento"}],
               entrega={"local": "Avenida João César", "prazo": "30 de agosto de 2027"})
    r = ficha(c)["regras"]
    assert r["prazo"]["texto"] == "Data da execução: 30 de agosto de 2027." and not r["prazo"].get("valor")
    assert "depois da execução" in r["medicao"]["texto"] and "contínuo" not in r["prorrogacao"]["texto"] and r["vigencia"]["valor"] == "12 meses"
    sem_data = ficha({**c, "entrega": {"local": "Avenida João César"}})["regras"]
    assert "12 meses" not in sem_data["prazo"]["texto"] and "contínuo" not in sem_data["prorrogacao"]["texto"]
    assert rt.dia_marcado("30/08/2027") == rt.dia_marcado("no dia 30 de agosto de 2027") and rt.dia_marcado("30 dias corridos") is None and rt.dia_marcado("31 de fevereiro de 2027") is None
    # dez meses pedidos pela secretaria são serviço com fim certo, e doze que ninguém informou são contínuos
    assert "contínuo" not in ficha(compra(rt.SERVICO, entrega={"local": "Escolas", "prazo": "10 meses"}))["regras"]["prorrogacao"]["texto"]
    assert "contínuo" in ficha(compra(rt.SERVICO))["regras"]["prorrogacao"]["texto"]


def test_o_aluguel_por_dia_nao_fala_em_mes():
    c = compra(rt.LOCACAO, itens=[{"texto": "locação de tenda", "tipo": "servico", "quantidade": "120", "unidade": "diária"}])
    f = ficha(c)
    texto = " ".join([f["regras"]["medicao"]["texto"], *(x for parte in ("medicao", "pagamento") for x in rt.clausulas(parte, c, "servico", f))])
    assert "diárias" in texto and "mensal" not in texto and "1/30" not in texto and "mês do aluguel" not in texto
    assert "mensal" in " ".join(rt.clausulas("medicao", compra(rt.LOCACAO), "servico", ficha(compra(rt.LOCACAO))))


def test_a_amostra_diz_onde_quem_e_quantas_e_a_verba_e_da_mesma_etapa_do_ensino():
    c = compra(rt.MATERIAL, pedido={"entrega": {"endereco": "Rua das Flores, 10"}})
    a = ficha(c)["regras"]["amostra"]["texto"]
    assert "uma unidade de cada item" in a and "Sede, Rua das Flores, 10" in a and "servidor da área técnica" in a and "parecer" in a
    eja = compra(rt.SERVICO, entrega={"local": "escolas municipais de ensino fundamental"}, pedido={"dotacao": {"codigo": "1123.12.366.0011.2086.33903900", "origem": "a lei do orçamento"}})
    assert rt.dotacao(eja, "servico") == ("", None)
    eja["pedido"]["dotacao"]["codigo"] = "1123.12.361.0011.2086.33903900"
    assert "361" in rt.dotacao(eja, "servico")[0]


def test_o_que_ninguem_confirmou_nunca_sai_como_certo():
    c = compra(rt.MATERIAL, dotacao="06.122.0011.2045.3.3.90.30.00, fonte 1500", linha_do_plano="linha 214 do plano de 2027, alimentos para animais")
    for frase, aviso in (rt.dotacao(c, "material"), rt.plano(c)):
        assert "indicada" in frase and "corre pela" not in frase and "está no plano" not in frase and aviso["trecho"] in frase and "Ninguém confirmou" in aviso["porque"]
    fatos = " ".join(redator.fatos_da_compra(c))
    assert "2045" not in fatos and "214" not in fatos          # o modelo não recebe a sugestão, e não tem o que afirmar
    certa = {**c, "pedido": {"dotacao": {"codigo": "1211.18.542.0031.1022.33903000", "confirmado": True}}}
    assert "A despesa corre pela dotação 1211.18.542.0031.1022.33903000." in redator.fatos_da_compra(certa)
    # o plano de outro ano não prova que a compra está fora do plano deste
    de_antes = compra(rt.MATERIAL, pedido={"linha_do_plano": {"numero": "10", "ano": 2026, "secretaria": "Secretaria Municipal de Meio Ambiente", "classe": "Ração", "valor": 1000.0}})
    assert "é indicada na requisição" in rt.plano(de_antes)[0] and "não consta do" not in rt.plano(de_antes)[0] and "FALTA" not in rt.plano(de_antes)[0]


def test_o_termo_diz_de_onde_veio_o_valor():
    def frase(*itens):
        return rt._de_onde_veio_o_valor({"itens": [dict(zip(("publicos", "empresas"), i)) for i in itens]})
    assert frase((0, 3)) == "O valor é o do meio (mediana) entre os preços que a pesquisa usou: 3 orçamentos de empresas. "
    assert frase((5, 1)).endswith("usou: 5 preços públicos e 1 orçamento de empresa. ") and frase((1, 0)).endswith("usou: 1 preço público. ")
    assert frase((4, 0), (0, 3)) == "O valor de cada item é o do meio (mediana) entre os preços que a pesquisa usou: 4 preços públicos e 3 orçamentos de empresas. "
    assert frase((None, None)) == frase() == rt._de_onde_veio_o_valor({}) == ""       # o resumo sem a conta não ganha origem inventada
