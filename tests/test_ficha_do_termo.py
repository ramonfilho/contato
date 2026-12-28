"""A ficha tirada do termo aprovado, a cota que o termo decide, a multa em lista, a tabela desmontada e a conferência do termo, do edital e da minuta."""
from __future__ import annotations

from datetime import date

import pytest

from contato import edital, edital_conferencia, ficha_do_termo, leitura_do_termo, quebras_do_texto, redator_ficha, regras_do_edital
from contato import texto_do_edital as te

ITEM = {"id": 1, "texto": "colete balístico feminino nível III-A", "quantidade": "60", "unidade": "unidade", "tipo": "material"}
COMPRA = {"titulo": "Coletes balísticos femininos", "secretaria_nome": "Secretaria Municipal de Defesa Social", "itens": [ITEM], "precos": {"total": 132000.0, "itens": [{"item_id": 1, "unitario": 2200.0, "total": 132000.0}]},
          "dotacao": "06.122.0011.2045"}


def termo(**troca: str) -> list[dict]:
    partes = {"objeto": "O objeto deste termo de referência é a aquisição de 60 unidades de colete balístico feminino.\n\nA vigência do contrato será de 12 meses, contados da assinatura.",
              "requisitos": "É vedada a subcontratação do fornecimento, porque o registro é do fabricante indicado na proposta.", "execucao": "A entrega será feita em até 60 dias corridos depois da ordem de fornecimento.",
              "gestao_e_fiscalizacao": "A Gestora da contratação será a servidora Teste Um da Silva, matrícula nº 12345-6.\n\nO Fiscal da contratação será o servidor Teste Dois da Silva, matrícula nº 65432-1.",
              "medicao_e_pagamento": "O pagamento será efetuado em até 30 dias corridos, contados da apresentação da nota fiscal.",
              "selecao_do_fornecedor": "O critério de julgamento será o menor preço por item.\n\nA reserva de cota não se aplica, porque os coletes devem vir de um fabricante só.\n\nA proposta deverá vir acompanhada dos seguintes documentos:\n\n"
              "a) certificado de conformidade do modelo;\n\nb) registro do produto no Exército.\n\nA primeira colocada entregará a amostra em até 5 dias úteis depois da convocação, na Secretaria Municipal de Defesa Social.",
              "sancoes": "A multa será aplicada nos seguintes percentuais:\n\na) por atraso na entrega: 0,33% por dia sobre o valor da parte em atraso;\n\nb) por dar causa à extinção do contrato: 10% sobre o valor total do contrato."}
    return [{"ordem": n, "chave": k, "titulo": k.replace("_", " ").capitalize(), "texto": t, "quadros": []} for n, (k, t) in enumerate({**partes, **troca}.items(), 1)]


def rodar(partes: list[dict], compra: dict = COMPRA) -> tuple[dict, dict, dict, dict]:
    docs, resumos = {}, {}
    for tipo in (edital.EDITAL, edital.MINUTA):
        r = edital.RedacaoDoEdital(tipo, compra, None, lambda p, e: None, termo=partes, hoje=date(2026, 12, 28), outro=[p.dados() | {"quadros": p.quadros} for p in docs.get(edital.EDITAL, [])])
        resumos[tipo], docs[tipo] = r.escrever(), r.partes
    return {k: "\n".join(p.texto + str(p.quadros) for p in v) for k, v in docs.items()}, resumos, docs, r.ficha


def test_o_termo_manda_e_os_tres_textos_dizem_o_mesmo():
    textos, resumos, _, ficha = rodar(termo())
    assert ficha["regras"].keys() <= {*redator_ficha.regras(COMPRA, "material", {}, {}), "multa_1", "multa_2", "gestor", "fiscal", "participacao", "subcontratacao", "prorrogacao", "instrumento", "regime", "garantia_da_contratacao"}
    assert not resumos[edital.EDITAL]["reprovado"] and not resumos[edital.MINUTA]["reprovado"]
    e = textos[edital.EDITAL]
    assert "a participação é ampla" in e and "reservadas" not in e and "certificado de conformidade do modelo" in e and "em até 5 dias úteis depois da convocação, na Secretaria Municipal de Defesa Social" in e
    assert all("0,33% por dia" in t and "10% sobre o valor total do contrato" in t for t in textos.values()) and "Teste Um da Silva, matrícula 12345-6" in textos[edital.MINUTA]


@pytest.mark.parametrize("campo, de, para", [("multa", "0,33% por dia", "0,5% por dia"), ("critério de julgamento", "menor preço por item", "menor preço global"), ("participação da micro empresa", "a participação é ampla", "somente poderão participar microempresas"),
                                             ("documentos da proposta", "certificado de conformidade do modelo", "certificado"), ("o prazo do pagamento", "em até 30 dias corridos", "em até 45 dias corridos")])
def test_a_conferencia_reprova_o_edital_que_diz_outra_coisa(campo, de, para):
    _, _, docs, ficha = rodar(termo())
    partes = [p.dados() | {"quadros": p.quadros} for p in docs[edital.EDITAL]]
    mexido = [{**p, "texto": p["texto"].replace(de, para), "quadros": []} for p in partes]
    leitura = leitura_do_termo.pelo_programa(termo(), COMPRA)
    achadas = edital_conferencia.comparar_os_tres(ficha, edital.EDITAL, mexido, [], [], termo(), leitura)
    assert campo in {d["o_que"] for d in achadas}


def test_a_quantidade_que_o_termo_nao_traz_segura_a_publicacao_na_capa():
    compra = {**COMPRA, "itens": [{**ITEM, "quantidade": 1}]}
    textos, resumos, docs, _ = rodar(termo(), compra)
    assert resumos[edital.EDITAL]["reprovado"] and "[FALTA: acertar a quantidade do item 1" in docs[edital.EDITAL][0].texto


def test_a_garantia_do_produto_nao_vira_garantia_da_contratacao():
    textos, resumos, _, ficha = rodar(termo(garantia_do_objeto="Será exigida garantia de 6 anos do colete, contada do recebimento definitivo."))
    assert "garantia_da_contratacao" not in ficha["regras"] and not resumos[edital.EDITAL]["reprovado"] and "Não será exigida garantia da contratação" in textos[edital.EDITAL]


def test_a_cota_do_termo_vence_a_conta_e_a_nota_de_empenho_tira_o_contrato():
    com_cota = termo(selecao_do_fornecedor="O julgamento será pelo menor preço por item.\n\nSerá realizada a reserva de cota de 20% do objeto para microempresas.")
    textos, _, docs, _ = rodar(com_cota)
    assert "20% (vinte por cento)" in textos[edital.EDITAL] and "cota reservada" in textos[edital.EDITAL]
    sem = termo(objeto="Registro de preços para a aquisição de 60 unidades de colete balístico feminino.\n\nNão será formalizado instrumento de contrato, substituído pela nota de empenho.")
    _, _, docs, _ = rodar(sem)
    assert docs[edital.MINUTA][0].chave == "ata_partes" and "minuta da ata de registro de preços" in next(p.texto for p in docs[edital.EDITAL] if p.chave == edital.TERMO)


def test_a_frase_corrigida_mostra_o_que_era_e_a_razao():
    _, _, docs, _ = rodar(termo())
    avisos = [a for p in docs[edital.EDITAL] for a in p.avisos]
    assert any("não gera obrigação de indenizar" in a["trecho"] and "art. 149" in a["porque"] for a in avisos) and all(set(a) == {"trecho", "porque"} for a in avisos)
    for nome in ("pregao_licitacao", "pregao_saude"):
        assert not [x.texto for s in te.familia(nome) for x in s.linhas if "não gera obrigação de indenizar" in x.texto or "SUCAF" in x.texto or "“11." in x.texto]


def test_tabela_desmontada_dois_prazos_e_artigo_sem_norma():
    rotas = ["RUA PORTUGAL, 50 UBS GLORIA ELDORADO CEP: 32.340-010", "DISTRITO QUANTIDADE UNIDADES Km Total: 33,8 1 0 101,4", "Duas rotas diárias por distrito.", "AVENIDA B, 1012 UBS CAMPO ALTO CEP: 32.070-380"]
    assert quebras_do_texto.desmontada(["O serviço será diário.", *rotas]) == {2, 3, 4, 5} and quebras_do_texto.desmontada(["DA ENTREGA", "O item será entregue."]) == set()
    assert quebras_do_texto.achar(["1.1. Conforme o disposto no inciso VIII do caput do art. 20."]) == [(1, "cita o artigo sem dizer de que norma")]
    ps = leitura_do_termo.paragrafos(termo(medicao_e_pagamento="O item recusado será substituído no prazo de 5 dias úteis.\n\nO item com defeito será substituído no prazo máximo de 2 dias úteis."))
    assert ficha_do_termo.contradicoes(ps)[0][:2] == ("a troca do item recusado", ["5 dias uteis", "2 dias uteis"])
    assert regras_do_edital.intervalo_entre_lances([{"total": 1_760_416.80}], "item") == "R$ 500,00"
