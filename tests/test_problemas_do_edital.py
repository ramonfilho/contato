"""Cada um dos 27 problemas da terceira leitura, com a frase errada, que o programa acha, e a certa, que ele deixa passar."""
import pytest

from contato import problemas_do_edital as os_27

CAPA = "1. CAPA E RESUMO DA LICITAÇÃO\n\nObjeto: a aquisição de ração.\n\nabertura, no dia 18/01/2027, às 09h30min\n\n"
SERVICO = CAPA.replace("a aquisição de ração", "a prestação de serviço de plantão")
MULTA = "\n\nMulta de 0,5% (cinco décimos por cento) por dia de atraso, do Decreto Municipal nº 1.998/2026."
TERMO, FIM = "\n\n26. ANEXO I, ITEM 1: CONDIÇÕES GERAIS\n\n", "\n\n39. ANEXO II: MODELO DE PROPOSTA COMERCIAL\n\n"


def numeros(corpo="", termo="", minuta="", capa=CAPA, compra=None):
    return {a.numero for a in os_27.procurar(os_27.do_texto(capa + corpo + MULTA + TERMO + termo + FIM, minuta, compra))}


ENTREGA = "A entrega é feita em até 15 dias corridos depois da ordem de fornecimento, das 8 às 16 horas."
CASOS = [          # (o número, o que está errado, o que está certo)
    (1, {"corpo": "O prazo é de 16 horas, contado como diz esse item.", "termo": ENTREGA}, {"corpo": "O prazo é de 15 dias corridos, contado como diz esse item.", "termo": ENTREGA}),
    (1, {"corpo": "O prazo é de 30 dias.", "compra": {"entrega": {"prazo": "15 dias corridos"}}}, {"corpo": "O prazo é de 15 dias corridos.", "compra": {"entrega": {"prazo": "15 dias corridos"}}}),
    (2, {"corpo": "Não será exigida documentação de qualificação técnica.", "termo": "A empresa apresenta o registro da empresa no CRM."}, {"corpo": "Não será exigida documentação de qualificação técnica.", "termo": "Não se exige atestado."}),
    (2, {"corpo": "Os documentos de qualificação técnica são os do item 9.", "termo": "Não se exige documento de qualificação técnica."}, {"corpo": "Os documentos de qualificação técnica são os do item 9.", "termo": "A empresa apresenta o registro da empresa no CRM."}),
    (3, {"corpo": "Somente poderão participar microempresas (ME).", "termo": "A participação não será exclusiva para esses fornecedores."}, {"corpo": "Somente poderão participar microempresas (ME)."}),
    (3, {"corpo": "Para o item 1, de valor até o limite da lei, vale."}, {"corpo": "Para o item 1, de valor até R$ 137.638,20, vale."}),
    (4, {"minuta": "O contrato poderá ser prorrogado sucessivamente.", "termo": "O serviço não tem natureza contínua."}, {"minuta": "O contrato poderá ser prorrogado sucessivamente.", "termo": "O serviço tem natureza contínua."}),
    (4, {"corpo": "É por elas que a entrega é parcelada.", "termo": "Não serão aceitas entregas parciais."}, {"corpo": "É por elas que a entrega é parcelada.", "termo": "As entregas são mensais."}),
    (5, {"termo": "Conforme a Portaria nº 18 - DLOG."}, {"termo": "Conforme a Portaria COLOG nº 289/2026."}),
    (6, {"termo": "O peso que a ficha técnica do fabricante declara."}, {"termo": "O peso é de no máximo 3 kg."}),
    (7, {"termo": "Situado em [FALTA: o endereço da entrega]."}, {"termo": "Situado na Rua A, 10."}),
    (8, {"corpo": "EDITAL DE LICITAÇÃO Nº [FALTA: o número do edital]"}, {"corpo": "EDITAL DE LICITAÇÃO Nº 1/2027"}),
    (9, {"termo": "A despesa sai da dotação 1211.18.542.0031.1022.44903900."}, {"termo": "A despesa sai da dotação 1211.18.542.0031.1022.44905200."}),
    (10, {"termo": "O laudo é entregue com a proposta."}, {"corpo": "Com a proposta vai o laudo.", "termo": "O laudo é entregue com a proposta."}),
    (11, {"termo": "Se houver, a quantidade será reduzida."}, {"termo": "São 40 garis e 40 unidades."}),
    (12, {"termo": "Está na linha 278 do plano de contratações anual de 2026."}, {"termo": "Está na linha 278 do plano de contratações anual de 2027."}),
    (13, {"termo": "O nome entra aqui no dia da assinatura."}, {"termo": "Maria, matrícula 1."}),
    (14, {"minuta": "Multa de 0,33% por dia de atraso, até 9,9%."}, {"minuta": "Multa de 0,5% por dia de atraso, até 30%."}),
    (15, {"corpo": "Multa de 5% sobre o valor da parcela descumprida."}, {"corpo": "Multa de 5% sobre o valor da parcela descumprida, nunca inferior a 0,5% do valor do contrato."}),
    (16, {"termo": "O recebimento provisório é feito com a conferência sumária.", "capa": SERVICO}, {"termo": "O recebimento provisório é feito com a conferência sumária."}),
    (17, {"minuta": "Quando entender que o contrato não mais lhe oferece vantagem."}, {"minuta": "Quando entender que o contrato não mais lhe oferece vantagem.", "termo": "O serviço tem natureza contínua."}),
    (18, {"corpo": "Encaminhar, em conjunto com a apresentação da proposta, a respectiva documentação atualizada."}, {"corpo": "O vencedor encaminha a habilitação em 4 horas."}),
    (19, {"corpo": "Certidão emitida há no máximo 6 (seis) meses da abertura."}, {"corpo": "A certidão que não traz prazo de validade vale por 90 (noventa) dias da emissão. O atestado não vence."}),
    (20, {"corpo": "Havendo restrição na regularidade fiscal, o prazo de 05 (cinco) dias úteis, mediante requerimento."}, {"corpo": "Havendo restrição na regularidade fiscal e trabalhista, o prazo de 05 (cinco) dias úteis."}),
    (21, {"corpo": "Será exigida amostra."}, {"corpo": "Será exigida amostra.", "termo": "A amostra é entregue na Rua A, 10. A amostra é analisada pelo fiscal do contrato."}),
    (22, {"corpo": "Com o detalhamento das bonificações e despesas indiretas (BDI)."}, {"corpo": "Com a composição do custo do posto."}),
    (23, {"termo": "Procuração com firma reconhecida em cartório."}, {"corpo": "Não se exige reconhecimento de firma.", "termo": "Procuração com firma reconhecida em cartório."}),
    (24, {"corpo": "Consulta em https://contas.tcu.gov.br/ords/f?p=1660:3:0."}, {"corpo": "Consulta em https://certidoes-apf.apps.tcu.gov.br/."}),
    (25, {"corpo": "Assinar o contrato ou a ata de registro de preços."}, {"corpo": "Assinar o contrato."}),
    (26, {"corpo": "R$ 10,00", "termo": "O orçamento será classificado como sigiloso."}, {"corpo": "R$ 10,00", "termo": "O orçamento é público."}),
    (27, {"corpo": "2.400 quilograma de ração"}, {"corpo": "2.400 quilogramas de ração"}),
    (27, {"minuta": "Tem por objeto aquisição de ração."}, {"minuta": "Tem por objeto a aquisição de ração."})]


@pytest.mark.parametrize("numero, errado, certo", CASOS, ids=[f"{n}-{i}" for i, (n, _, _) in enumerate(CASOS)])
def test_acha_a_frase_errada_e_deixa_passar_a_certa(numero, errado, certo):
    assert numero in numeros(**errado)
    assert numero not in numeros(**certo)


def test_ha_uma_pergunta_para_cada_um_dos_27():
    assert sorted(os_27.PERGUNTAS) == list(range(1, 28)) == sorted(os_27.NOMES)


def test_as_partes_gravadas_dao_o_mesmo_que_o_texto():
    partes = [{"chave": "capa", "titulo": "Capa", "texto": "EDITAL Nº [FALTA: o número do edital]", "quadros": [{"cabeca": ["Item"], "linhas": [["2.400 quilograma"]]}]},
              {"chave": "anexo_i_1", "titulo": "Anexo I, item 1", "texto": "O nome entra aqui no dia da assinatura."}]
    achados = os_27.procurar(os_27.das_partes(partes))
    assert {(8, "edital"), (13, "termo"), (27, "edital")} <= {(a.numero, a.onde) for a in achados}
