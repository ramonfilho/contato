"""Documentos de compra inventados, com o desenho dos de verdade: as seções, os assuntos que a Lei 14.133 manda cada um trazer e o tamanho.

Para que serve: a separação do PDF em partes (contato/partes_do_documento_da_compra.py) reconhece o documento pelos assuntos, então o texto de mentira tem de tratar deles.
Quem usa: tests/test_partes_do_documento_da_compra.py, tests/test_correcao_das_partes.py e tests/test_partes_no_banco.py.
Nenhum texto daqui veio de um documento de verdade. Cada função devolve a lista de páginas do documento, e `arquivo` as junta como o leitor guarda, separadas por \\f."""
from __future__ import annotations

import itertools

CAB = "PREFEITURA MUNICIPAL DE EXEMPLO\nSECRETARIA DE TESTE"
OBJETO = "Aquisição de canecas de louça esmaltada para as cantinas das escolas do município"
OBJETO_QUASE_DE_OUTRA_COMPRA = "Canecas, louça e cantinas, mais bebedouro, geladeira, liquidificador, espremedor, batedeira, fogareiro e panificadora"   # o termo daqui traz 3 das 10 palavras
PALAVRAS = ["caderno", "mesa", "cadeira", "ponte", "praça", "escola", "lanterna", "janela", "parede", "telhado", "canteiro", "jardim", "martelo", "tinta",
            "pincel", "corda", "balde", "escada", "carrinho", "lona", "cimento", "areia", "brita", "tijolo", "porta", "fechadura", "lâmpada", "tomada", "fio"]
ASSINADO = "Exemplo, 10 de outubro de 2026.\nMaria Aparecida Souza\nSecretária Municipal de Educação\nMatrícula 1234"
_VEZ = itertools.count()


def enche(linhas: int = 5) -> str:
    """Linhas de corpo que não se repetem entre as páginas: a linha que se repete vira cabeçalho. O z do fim impede a linha de acabar em "de" ou "da", que deixaria a frase aberta
    e tiraria o valor de título da linha de baixo."""
    return "\n".join("o quadro mostra " + " e ".join(PALAVRAS[(n * k + k) % len(PALAVRAS)] for k in (1, 7, 11, 13, 17, 19, 23)) + f" na ordem z{chr(97 + n % 26)}{chr(97 + n // 26 % 26)}"
                     for n in itertools.islice(_VEZ, linhas))


DO_EDITAL = ["1. DO OBJETO\nO Município torna público o certame deste Edital, que trata da aquisição de canecas de louça esmaltada para as cantinas das escolas.",
             "2. DA PARTICIPAÇÃO\nPoderão participar os interessados do ramo, cadastrados no sistema eletrônico com chave e senha.",
             "3. DA IMPUGNAÇÃO\nCabe impugnação ao Edital, e os pedidos de esclarecimento vão pelo portal.",
             "4. DA SESSÃO PÚBLICA\nNa sessão pública vem a fase de lances, e os lances intermediários são aceitos.",
             "5. DO EMPATE\nEm caso de empate vale a Lei Complementar nº 123 de 2006.",
             "6. DO JULGAMENTO\nSerá desclassificada a proposta sem preço, e o primeiro colocado manda os documentos.",
             "7. DA HABILITAÇÃO\nO pregoeiro confere os documentos do licitante classificado em primeiro lugar.",
             "8. DOS RECURSOS\nA intenção de recorrer é registrada na hora, e o prazo para recurso é de três dias.",
             "9. DA ADJUDICAÇÃO\nO objeto é adjudicado ao vencedor, e a autoridade homologa o resultado."]
DO_TERMO = ["1. OBJETO\nO objeto deste Termo de Referência é a aquisição de canecas de louça esmaltada para as cantinas das escolas.",
            "2. JUSTIFICATIVA DA CONTRATAÇÃO\nAs canecas que existem estão quebradas, e as cantinas usam copo descartável.",
            "3. REQUISITOS DA CONTRATAÇÃO\nA caneca tem trezentos mililitros e alça, e a louça vai ao forno.",
            "4. MODELO DE EXECUÇÃO DO OBJETO\nA entrega é no almoxarifado, em até dez dias depois do pedido.",
            "5. MODELO DE GESTÃO DO CONTRATO\nO gestor e o fiscal acompanham cada entrega e anotam o que faltou.",
            "6. OBRIGAÇÕES DA CONTRATADA\nTrocar a caneca que chegar trincada, sem custo para o município.",
            "7. RECEBIMENTO\nO recebimento provisório é na entrega, e o definitivo sai em cinco dias.",
            "8. CRITÉRIOS DE MEDIÇÃO E PAGAMENTO\nO pagamento sai trinta dias depois da nota.",
            "9. FORMA E CRITÉRIOS DE SELEÇÃO DO FORNECEDOR\nVale o menor preço por item.",
            "10. ESTIMATIVA DO VALOR\nO valor estimado é o da pesquisa de preços.",
            "11. ADEQUAÇÃO ORÇAMENTÁRIA\nA despesa corre por conta da dotação orçamentária da merenda."]
DO_ESTUDO = ["1. INTRODUÇÃO\nO presente Estudo Técnico Preliminar trata da falta de canecas nas cantinas das escolas.",
             "2. DESCRIÇÃO DA NECESSIDADE\nAs canecas de louça esmaltada quebraram, e as cantinas gastam com copo descartável.",
             "3. REQUISITOS\nA caneca vai ao forno e tem alça.",
             "4. LEVANTAMENTO DE MERCADO\nHá caneca de louça, de vidro e de plástico, e o preço de cada uma está no quadro.",
             "5. DESCRIÇÃO DA SOLUÇÃO COMO UM TODO\nA solução escolhida é a caneca de louça.",
             "6. ESTIMATIVA DAS QUANTIDADES\nSão quatro canecas por aluno.",
             "7. JUSTIFICATIVAS PARA O PARCELAMENTO\nO parcelamento do objeto não encarece a compra.",
             "8. CONTRATAÇÕES CORRELATAS\nNão há contratações correlatas nem interdependentes.",
             "9. ALINHAMENTO COM O PLANEJAMENTO\nA compra está no plano de contratações anual.",
             "10. RESULTADOS PRETENDIDOS\nMenos lixo e menos gasto com descartável.",
             "11. PROVIDÊNCIAS A SEREM ADOTADAS\nArrumar as prateleiras das cantinas.",
             "12. IMPACTOS AMBIENTAIS\nO lixo de plástico cai pela metade.",
             "13. VIABILIDADE DA CONTRATAÇÃO\nA compra é viável e necessária."]
DA_MINUTA = ["CONTRATO ADMINISTRATIVO Nº ____/2026, que entre si celebram o Município e a empresa, neste ato representada por seu sócio, doravante denominada CONTRATADA.",
             "CLÁUSULA PRIMEIRA - DO OBJETO\nO presente contrato trata da compra de canecas, com vinculação ao edital.",
             "CLÁUSULA SEGUNDA - DO PRAZO\nO prazo é de doze meses, e cabem termos aditivos.",
             "CLÁUSULA DÉCIMA - DA EXTINÇÃO\nA extinção do contrato segue a legislação aplicável aos casos omissos.",
             "CLÁUSULA DÉCIMA PRIMEIRA - DO FORO\nFica eleito o foro da comarca, e assinam as testemunhas."]
DA_ATA = ["Pela presente Ata, o órgão gerenciador registra os preços do fornecedor registrado.",
          "1. DOS PREÇOS REGISTRADOS\nOs preços registrados valem para as canecas da tabela, e há cadastro de reserva.",
          "2. DA ADESÃO\nOs órgãos não participantes podem pedir adesão à ata.",
          "3. DA VALIDADE\nA validade da ata é de um ano.",
          "4. DO CANCELAMENTO\nO cancelamento do registro cabe quando o fornecedor não entrega."]


def documento(secoes: list[str], por_pagina: int = 3, *, titulo: str | None = None, cab: str = CAB, fim: str = ASSINADO) -> list[str]:
    """As páginas de um documento: o timbre em todas, o título na primeira, as seções em ordem e as assinaturas no fim."""
    blocos = [f"{secao}\n{enche()}" for secao in secoes]
    paginas = ["\n".join(blocos[i:i + por_pagina]) for i in range(0, len(blocos), por_pagina)]
    if titulo:
        paginas[0] = f"{titulo}\n{paginas[0]}"
    if fim:
        paginas[-1] = f"{paginas[-1]}\n{fim}"
    return [f"{cab}\n{pagina}" if cab else pagina for pagina in paginas]


def edital(titulo: str | None = "PREGÃO ELETRÔNICO NÚMERO 008/2026", **mais) -> list[str]:
    return documento(DO_EDITAL, titulo=titulo, **mais)


def termo(titulo: str | None = "ANEXO I – TERMO DE REFERÊNCIA", **mais) -> list[str]:
    return documento(DO_TERMO, titulo=titulo, **mais)


def estudo(titulo: str | None = "ESTUDO TÉCNICO PRELIMINAR", **mais) -> list[str]:
    return documento(DO_ESTUDO, titulo=titulo, **mais)


def minuta(titulo: str | None = "ANEXO III – MINUTA DE CONTRATO", **mais) -> list[str]:
    return documento(DA_MINUTA, titulo=titulo, **mais)


def ata(titulo: str | None = "ANEXO IV – MINUTA DA ATA DE REGISTRO DE PREÇOS", **mais) -> list[str]:
    return documento(DA_ATA, titulo=titulo, **mais)


def proposta(titulo: str = "ANEXO II – MODELO DE PROPOSTA COMERCIAL") -> list[str]:
    return [f"{CAB}\n{titulo}\nÀ Prefeitura Municipal de Exemplo\nRazão social da empresa, banco, agência e conta corrente.\nA validade da proposta é de sessenta dias.\n{enche()}\n"
            "Assinatura do representante legal, com carimbo"]


def declaracao(titulo: str = "ANEXO V – DECLARAÇÃO DE PORTE") -> list[str]:
    return [f"{CAB}\n{titulo}\nA empresa declara, sob as penas da lei, que é microempresa.\n{enche(3)}\nAssinatura do representante legal, com carimbo"]


def capa(titulo: str, *linhas: str) -> list[str]:
    """A folha de rosto de um anexo que o órgão publicou em outro arquivo."""
    return ["\n".join([CAB, titulo, *linhas])]


def arquivo(*documentos: list[str]) -> str:
    return "\f".join(pagina for paginas in documentos for pagina in paginas)
