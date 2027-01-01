"""De qual edital sai cada seção do texto padrão, e o que o programa troca nele. O número é o do parágrafo no edital âncora (scripts/edital/paragrafos.py).

A troca pode ser None (o parágrafo era só daquela compra e sai), uma linha no formato de contato/texto_do_edital.py, ou uma lista delas.
Quando a prefeitura publicar um texto padrão novo, a âncora muda aqui e o arquivo é montado de novo: scripts/edital/confere_o_texto.py diz o que mudou.
"""
from __future__ import annotations

from contato.redator_ficha import TRIBUTOS_NO_PRECO

PREFEITURA = "18715508000131-1-"
RESPONSAVEIS = "2|Os responsáveis técnicos pela elaboração do Estudo Técnico Preliminar e do Termo de Referência são os servidores que assinam esses documentos."
PRECOS = "1|Os responsáveis pela cotação e pelo mapa analítico de preços são os servidores que assinam a pesquisa de preços do processo."
PREGOEIRO = ("1|Os trabalhos serão conduzidos pelo(a) Pregoeiro(a) indicado(a) na capa deste Edital e por sua Equipe de Apoio, designados(as) por Portaria da {quem_licita}, "
             "mediante a inserção e o monitoramento de dados gerados ou transferidos para o aplicativo da plataforma {plataforma}.")
VALOR = "O orçamento estimado da presente contratação não será de caráter sigiloso, com valor total de {valor_total}."
DIVISAO = ["1?por_item|A licitação será dividida em itens, conforme a tabela constante do Termo de Referência, facultando-se ao licitante a participação em quantos itens forem de seu interesse.",
           "1?por_lote|A licitação será dividida em lotes, conforme a tabela constante do Termo de Referência, facultando-se ao licitante a participação em quantos lotes forem de seu interesse.",
           "1?global|A licitação será realizada em grupo único, pelo valor global, e o licitante deve oferecer proposta para todos os itens da tabela constante do Termo de Referência."]
CRITERIO = ("1|O critério de julgamento adotado será o {criterio}, considerado o menor dispêndio para a Administração, nos termos do art. 34 da Lei nº 14.133/2021, e observadas as "
            "exigências contidas neste Edital e em seus Anexos quanto às especificações do objeto.")
ESPECIFICACOES = "2|As especificações do objeto encontram-se no Termo de Referência, Anexo I deste Edital."
CONSORCIO = ["2?!consorcio|Pessoa jurídica em consórcio, pelas razões do Termo de Referência, Anexo I deste Edital."]
DOTACAO = "1|A contratação será atendida pela seguinte dotação orçamentária, consignada na Lei Orçamentária Anual vigente: {dotacao}."
CONTINUA = "2?!tem.{0}|{1}"
QUALIFICACAO = [">|qualificacao_tecnica", "2?!tem.qualificacao_tecnica|Não será exigida documentação de qualificação técnica, porque o Termo de Referência, Anexo I deste Edital, não a pede."]
OBRIGACOES = [".|Obrigações do contratante", ">|obrigacoes_do_contratante", "2?!tem.obrigacoes_do_contratante|São obrigações do contratante as previstas no Termo de Referência, Anexo I deste Edital.",
              ".|Obrigações do contratado", ">|obrigacoes_do_contratado", "2?!tem.obrigacoes_do_contratado|São obrigações do contratado as previstas no Termo de Referência, Anexo I deste Edital.",
              "2?!tr_habilitacao|O contratado manterá, durante toda a execução do contrato, as condições de habilitação e de qualificação exigidas na licitação, nos termos do art. 92, inciso XVI, da Lei nº 14.133/2021."]
PAGAMENTO = [">|pagamento", "1?!tem.pagamento|O recebimento, a liquidação e o pagamento seguem as condições do Termo de Referência, Anexo I deste Edital.",
             "1?!tr_atraso|No atraso de pagamento imputável exclusivamente à Administração, o valor devido será corrigido pelo IPCA entre a data final do prazo e a data do pagamento (art. 92, inciso V, da Lei nº 14.133/2021)."]
EXECUCAO = [">|execucao", "1?!tem.execucao|O prazo, o local e as condições de entrega ou de execução são os do Termo de Referência, Anexo I deste Edital."]
MULTAS = [">|multas", "3?!tem.multas|Multa moratória de 0,5% (cinco décimos por cento) por dia de atraso injustificado, sobre o valor da parcela inadimplida, até o limite de 30% (trinta por cento) do valor do contrato (art. 8º do Decreto Municipal nº 1.998/2026).",
          "3?!tem.multas|Multa compensatória de 10% (dez por cento) sobre o valor da parcela inadimplida, na inexecução parcial do contrato (art. 7º do Decreto Municipal nº 1.998/2026).",
          "3?!tem.multas|Multa compensatória de 20% (vinte por cento) sobre o valor da parcela inadimplida, na inexecução parcial que cause grave dano à Administração, ao funcionamento dos serviços públicos ou ao interesse coletivo (art. 7º do Decreto Municipal nº 1.998/2026).",
          "3?!tem.multas|Multa compensatória de 30% (trinta por cento) sobre o valor total atualizado do contrato, na inexecução total (art. 7º do Decreto Municipal nº 1.998/2026).",
          "3?!multa_propria|As multas podem ser somadas até o limite de 30% (trinta por cento) do valor do contrato, e podem ser descontadas dos pagamentos devidos ou cobradas administrativa ou judicialmente."]
REAJUSTE = [("2|Dentro do prazo de vigência do contrato e mediante solicitação do contratado, os preços poderão ser reajustados depois de um ano, contado da data-base do orçamento estimado, "
            "que é {data_base}, pelo Índice Nacional de Preços ao Consumidor Amplo (IPCA), conforme o Decreto Municipal nº 299/2006, com a redação do Decreto Municipal nº 1.936/2020."),
            ("2|O índice poderá ser modificado, na renovação do contrato, por outro mais vantajoso para a Administração Pública do Município, em obediência ao princípio da supremacia do interesse público, "
            "conforme o art. 2º do Decreto Municipal nº 299/2006."),
            ("2?dedicacao|Nos custos de mão de obra com dedicação exclusiva não se aplica o reajuste por índice: os preços serão repactuados, com demonstração analítica da variação dos custos, depois de um ano "
            "contado da data do acordo, da convenção ou do dissídio coletivo a que a proposta estiver vinculada, nos termos do art. 135 da Lei nº 14.133/2021, e o pedido será respondido em até 30 (trinta) dias.")]
SUBCONTRATACAO = [">|subcontratacao", "2?!tem.subcontratacao|Não será admitida a subcontratação do objeto (art. 122, § 2º, da Lei nº 14.133/2021)."]
GARANTIA = [">|garantia", "1?!tem.garantia+garantia_exigida|Será exigida a garantia da contratação de que tratam os arts. 96 e seguintes da Lei nº 14.133/2021, no percentual e nas condições do Termo de Referência.", "1?!tem.garantia+!garantia_exigida|Não será exigida garantia da contratação, nos termos dos arts. 96 e seguintes da Lei nº 14.133/2021."]
PARENTE = ("2|É vedada a subcontratação de pessoa física ou jurídica que mantenha, ou cujos dirigentes mantenham, vínculo de natureza técnica, comercial, econômica, financeira, trabalhista ou civil com dirigente "
           "do órgão contratante ou com agente público que desempenhe função na licitação ou atue na fiscalização ou na gestão do contrato, ou que deles seja cônjuge, companheiro ou parente em linha reta, "
           "colateral ou por afinidade, até o terceiro grau (art. 122, § 3º, da Lei nº 14.133/2021).")
ANEXOS = [".|Anexo I: Termo de Referência;", ".|Anexo II: modelo de proposta comercial;", ".|Anexo III: declaração unificada;", ".|Anexo IV: declaração do porte da empresa;",
          ".?!rp|Anexo V: minuta do contrato.", ".?rp|Anexo V: minuta do contrato e da ata de registro de preços."]
GESTAO = [">|gestao", "1?!tem.gestao|A gestão e a fiscalização do contrato seguem o Decreto Municipal nº 847/2023 e o Termo de Referência, Anexo I deste Edital."]

LICITACAO = {
    "fonte": "Texto padrão do edital de pregão da Secretaria de Licitação e Contratos.\nÂncora: pregão eletrônico 028/2026, publicado em 21/12/2026. As seções do registro de preços são do pregão 018/2026, de 16/12/2026.",
    "docs": {"A": (PREFEITURA + "000215/2026", 1, 1), "R": (PREFEITURA + "000208/2026", 1, 1), "G": (PREFEITURA + "000081/2026", 1, 1)},
    "secoes": [("A", 20, 23, "disposicoes_preliminares", "Disposições preliminares", ""), ("A", 24, 30, "objeto", "Objeto", ""), ("A", 31, 49, "conducao_do_certame", "Condução do certame", ""),
               ("A", 50, 62, "impugnacao_e_esclarecimentos", "Esclarecimentos e impugnação ao edital", ""), ("A", 63, 94, "condicoes_de_participacao", "Condições de participação", ""),
               ("A", 95, 101, "credenciamento_na_plataforma", "Credenciamento na plataforma Licitar Digital", ""), ("R", 96, 139, "registro_de_precos", "Registro de preços", "rp"),
               ("A", 102, 106, "recursos_orcamentarios", "Recursos orçamentários e orçamento estimado", ""), ("A", 107, 155, "apresentacao_da_proposta", "Apresentação da proposta e dos documentos de habilitação", ""),
               ("A", 156, 209, "abertura_da_sessao_e_lances", "Abertura da sessão, classificação das propostas e lances", ""), ("A", 210, 241, "aceitabilidade_da_proposta_vencedora", "Aceitabilidade da proposta vencedora", ""),
               ("A", 242, 320, "habilitacao", "Habilitação", ""), ("A", 321, 334, "recursos_e_contrarrazoes", "Recursos e contrarrazões", ""), ("A", 336, 341, "reabertura_da_sessao_publica", "Reabertura da sessão pública", ""),
               ("A", 342, 344, "adjudicacao_e_homologacao", "Adjudicação e homologação", ""), ("A", 345, 380, "responsabilidade_das_partes", "Responsabilidade das partes", ""),
               ("A", 380, 405, "medicao_e_pagamento", "Recebimento e pagamento", ""), ("A", 405, 446, "execucao", "Fornecimento ou execução, local, prazo e garantia do objeto", ""),
               ("A", 447, 535, "sancoes", "Sanções administrativas", ""), ("R", 595, 596, "ata_de_registro_de_precos", "Ata de registro de preços", "rp"), ("A", 536, 565, "termo_de_contrato", "Termo de contrato ou instrumento equivalente", ""),
               ("A", 565, 566, "garantia_de_execucao", "Garantia da contratação", ""), ("G", 573, 602, "garantia_modalidades", "Modalidades e regras da garantia", "garantia_exigida"), ("A", 570, 605, "gestao_e_fiscalizacao", "Gestão e fiscalização", ""), ("A", 606, 639, "disposicoes_gerais", "Disposições gerais", "")],
    "trocas": {("A", 21): PREGOEIRO, ("A", 24): "1|O objeto da presente licitação é a escolha da proposta mais vantajosa para {objeto}, conforme as condições, as quantidades e as exigências estabelecidas neste Edital e em seus anexos.",
               ("A", 25): None, ("A", 26): DIVISAO, ("A", 27): CRITERIO, ("A", 29): ESPECIFICACOES, ("A", 45): RESPONSAVEIS, ("A", 46): None, ("A", 48): PRECOS, ("A", 64): ">|participacao", ("A", 67): None,
               ("A", 79): CONSORCIO, ("A", 102): "1|As despesas decorrentes da contratação correrão à conta das dotações do orçamento do Município de Contagem, conforme a Lei Orçamentária Anual.",
               ("A", 103): ["1?!rp|" + DOTACAO[2:], "1?rp|No registro de preços, a dotação orçamentária é indicada antes de cada contratação."], ("A", 104): "2|" + VALOR,
               ("A", 115): "1|O arquivo da Proposta Comercial Inicial, conforme o modelo do Anexo II deste Edital, com o {preco_da_proposta}, poderá ser anexado no campo próprio do sistema eletrônico, até a data e o horário marcados para a abertura das propostas.",
               ("A", 170): "1|O intervalo mínimo de diferença entre os lances, que incidirá tanto em relação aos lances intermediários quanto em relação à proposta que cobrir a melhor oferta, será de {intervalo}.",
               ("A", 233): "1|" + VALOR, ("A", 236): "1?cota|Não havendo vencedor para a cota reservada, esta poderá ser adjudicada ao vencedor da cota principal ou, diante de sua recusa, aos licitantes remanescentes, desde que pratiquem o preço unitário do vencedor da cota principal.",
               ("A", 246): "2|Cadastro Municipal de Impedidos de Licitar e Contratar com a Administração Pública - CADIMP, no endereço https://cadimp.contagem.mg.gov.br/cadimp/cadimpp;",
               **{("A", i): None for i in (247, 248, 249)}, ("A", 294): QUALIFICACAO, ("A", 295): None, ("A", 296): None, **{("A", i): None for i in range(352, 380)}, ("A", 352): OBRIGACOES,
               **{("A", i): None for i in range(380, 446)}, ("A", 380): PAGAMENTO, ("A", 405): EXECUCAO, **{("A", i): None for i in range(465, 486)}, ("A", 465): MULTAS, ("A", 467): None,
               ("A", 551): REAJUSTE, ("A", 562): [*SUBCONTRATACAO, PARENTE], ("A", 628): ANEXOS, **{("A", i): None for i in range(629, 633)}, ("A", 563): None, ("A", 564): None, **{("A", i): None for i in range(565, 605)}, ("A", 565): GARANTIA, ("A", 570): GESTAO},
}
SAUDE = {
    "fonte": "Texto padrão do edital de pregão da Secretaria Municipal de Saúde.\nÂncora: pregão eletrônico 026/2026, publicado em 03/11/2026. As seções do registro de preços são do pregão 027/2026, de 22/10/2026.",
    "docs": {"A": (PREFEITURA + "000176/2026", 1, 1), "R": (PREFEITURA + "000172/2026", 1, 1)},
    "secoes": [("A", 22, 26, "disposicoes_preliminares", "Disposições preliminares", ""), ("A", 27, 31, "objeto", "Objeto", ""), ("A", 32, 49, "conducao_do_certame", "Condução do certame", ""),
               ("A", 50, 62, "impugnacao_e_esclarecimentos", "Esclarecimento e impugnação", ""), ("A", 63, 86, "condicoes_de_participacao", "Condições de participação", ""),
               ("A", 87, 93, "credenciamento_na_plataforma", "Credenciamento no Portal de Compras Públicas", ""), ("A", 94, 96, "recursos_orcamentarios", "Fontes de recurso", ""),
               ("A", 97, 143, "apresentacao_da_proposta", "Apresentação da proposta e dos documentos de habilitação", ""), ("A", 144, 196, "abertura_da_sessao_e_lances", "Abertura da sessão, classificação das propostas e lances", ""),
               ("A", 197, 225, "aceitabilidade_da_proposta_vencedora", "Aceitabilidade da proposta vencedora", ""), ("A", 226, 293, "habilitacao", "Habilitação", ""), ("A", 294, 307, "recursos_e_contrarrazoes", "Recursos e contrarrazões", ""),
               ("A", 308, 313, "reabertura_da_sessao_publica", "Reabertura da sessão pública", ""), ("A", 314, 315, "adjudicacao_e_homologacao", "Adjudicação e homologação", ""),
               ("A", 316, 322, "responsabilidade_das_partes", "Responsabilidade das partes", ""), ("A", 323, 334, "medicao_e_pagamento", "Pagamento", ""), ("A", 341, 345, "execucao", "Execução, local e condições de entrega", ""),
               ("R", 343, 349, "ata_de_registro_de_precos", "Ata de registro de preços", "rp"), ("R", 350, 353, "aquisicao_e_da_contratacao", "Aquisição e contratação", "rp"), ("R", 354, 361, "contrato_e_dos_precos", "Contrato e preços", "rp"),
               ("R", 362, 367, "adesao_a_ata_de_registro_de_precos", "Adesão à ata de registro de preços", "rp"), ("R", 368, 372, "revalidacao_de_precos", "Revalidação de preços", "rp"),
               ("A", 346, 349, "aquisicao_e_da_contratacao", "Aquisição e contratação", "!rp"), ("A", 350, 419, "sancoes", "Sanções administrativas e crimes em licitações e contratos", ""),
               ("A", 420, 436, "termo_de_contrato", "Termo de contrato ou instrumento equivalente", ""), ("A", 436, 437, "garantia_de_execucao", "Garantia da contratação", ""),
               ("A", 438, 450, "gestao_e_fiscalizacao", "Gestão e fiscalização", ""), ("A", 451, 490, "disposicoes_gerais", "Disposições gerais", "")],
    "trocas": {("A", 23): PREGOEIRO, ("A", 27): "1|O objeto do presente edital é {objeto}, conforme as especificações do Termo de Referência, Anexo I deste Edital.", ("A", 28): [*DIVISAO, CRITERIO], ("A", 46): RESPONSAVEIS, ("A", 48): PRECOS,
               ("A", 94): "1|" + DOTACAO[2:], ("A", 95): "1|" + VALOR,
               ("A", 105): "1|O arquivo da Proposta Comercial Inicial, conforme o modelo do Anexo II deste Edital, com o {preco_da_proposta}, deverá ser anexado no campo próprio do sistema eletrônico, até a data e o horário marcados para a abertura das propostas.",
               ("A", 269): QUALIFICACAO, **{("A", i): None for i in range(270, 275)}, ("A", 320): OBRIGACOES, ("A", 321): None, **{("A", i): None for i in range(341, 345)}, ("A", 341): EXECUCAO, ("A", 436): GARANTIA,
               ("A", 428): ["1?vigencia|O prazo de vigência do contrato será de {vigencia}, contado da data de assinatura de cada instrumento contratual, na forma do Termo de Referência, Anexo I deste Edital.",
                              "1?!vigencia|O prazo de vigência da contratação é o estabelecido no Termo de Referência, Anexo I deste Edital."],
               ("A", 434): ["1|O valor do contrato é fixo e irreajustável no prazo de um ano contado da data do orçamento estimado, que é {data_base}. Após esse período, poderá ser reajustado pelo índice IPCA.", "1" + REAJUSTE[2][1:]],
               ("A", 435): ["1|Da subcontratação", ">|subcontratacao", "2?!tem.subcontratacao|O contrato não poderá ser objeto de cessão, subcontratação ou transferência.", PARENTE],
               ("A", 474): ANEXOS, **{("A", i): None for i in range(475, 483)}},
}
OBRAS = {
    "fonte": "Texto padrão do edital de concorrência da Secretaria Municipal de Obras e Serviços Urbanos.\nÂncora: concorrência eletrônica 023/2026, publicada em 30/09/2026. As seções do registro de preços são da concorrência 020/2026, de 05/11/2026.",
    "docs": {"A": (PREFEITURA + "000160/2026", 1, 1), "R": (PREFEITURA + "000177/2026", 1, 1)},
    "secoes": [("A", 46, 47, "objeto", "Objeto", ""), ("A", 48, 79, "credenciamento_e_condicoes_de_participacao", "Credenciamento e condições de participação", ""), ("A", 80, 101, "apresentacao_da_proposta", "Apresentação das propostas", ""),
               ("A", 102, 134, "abertura_da_sessao_e_lances", "Abertura da sessão, classificação das propostas e lances", ""), ("A", 135, 181, "envio_da_proposta_ajustada_e_seu_julgamento", "Envio da proposta ajustada e julgamento", ""),
               ("A", 182, 270, "documentos_de_habilitacao_e_seu_julgamento", "Documentos de habilitação e julgamento", ""), ("A", 271, 274, "preco_de_referencia", "Preço de referência, valor estimado e fonte orçamentária", ""),
               ("A", 275, 291, "recursos_administrativos", "Recursos administrativos", ""), ("A", 292, 308, "encerramento_homologacao_e_contratacao", "Encerramento, homologação e contratação", ""), ("R", 326, 343, "registro_de_precos", "Registro de preços", "rp"),
               ("A", 309, 310, "pecas_integrantes_do_contrato", "Peças integrantes do contrato", ""), ("A", 311, 314, "prazos", "Prazo de execução e de vigência do contrato", "!rp"), ("R", 346, 349, "prazos", "Prazos de vigência da ata e do contrato", "rp"),
               ("A", 315, 383, "obrigacoes", "Obrigações", ""), ("A", 384, 401, "garantia_de_execucao", "Garantia da execução", ""), ("A", 402, 427, "medicao_e_pagamento", "Medição e pagamento", ""), ("A", 428, 435, "reajustamento", "Reajustamento", ""),
               ("A", 436, 438, "alteracoes_do_contrato", "Alterações do contrato", ""), ("A", 439, 442, "subcontratacao_do_contrato", "Subcontratação", ""), ("A", 443, 453, "sancoes", "Penalidades", ""), ("A", 454, 455, "extincao", "Extinção", ""),
               ("A", 456, 459, "recebimento", "Recebimento provisório e definitivo dos serviços", ""), ("A", 460, 461, "responsabilidade_civil", "Responsabilidade civil", ""), ("A", 462, 463, "tributos", "Tributos, obrigações trabalhistas e previdenciárias", ""),
               ("A", 464, 470, "normas_ambientais", "Normas ambientais e patrimônio artístico, histórico, cultural e paisagístico", ""), ("A", 471, 487, "disposicoes_gerais", "Disposições gerais", "")],
    "trocas": {("A", 46): ["1|O objeto da licitação é {objeto}, conforme o Projeto Básico, Anexo I deste Edital.", CRITERIO],
               ("A", 142): "3|" + TRIBUTOS_NO_PRECO, ("A", 212): "4|Comprovação, por Atestado(s) de Capacidade Técnica fornecido(s) por pessoa jurídica de direito público ou privado e registrado(s) na entidade profissional competente, de que o profissional do quadro da licitante executou os serviços de maior relevância do objeto: {servicos_relevantes}.",
               ("A", 213): None, ("A", 214): None, ("A", 221): "4|Comprovação da capacidade operacional da licitante, por atestado(s) fornecido(s) por pessoa jurídica de direito público ou privado, de que ela executou diretamente os serviços de maior relevância, nas quantidades mínimas: {servicos_relevantes_com_quantidade}.",
               ("A", 222): None, ("A", 223): None, ("A", 271): "1|Valor de referência total: {valor_total}, com data-base em {data_base}, conforme a planilha e os demais anexos.", ("A", 272): "1|Fonte orçamentária: {dotacao}.", ("A", 273): None,
               ("A", 311): "1|O prazo de execução dos serviços é de {prazo_de_execucao}, contado da data de emissão da primeira ordem de serviço que autorizar o início das atividades.", ("A", 312): "1|O prazo de vigência do contrato é de {vigencia}, contado da data de assinatura do contrato.",
               ("A", 431): "1|O reajustamento será calculado pelo índice {indice_de_obra}.", ("A", 432): "1|O primeiro reajustamento apenas poderá ocorrer após o decurso do prazo de 12 (doze) meses contados da data-base do orçamento, que é {data_base}."},
}
_MC = {("A", i): None for i in (*range(10, 25), 26, 27, *range(35, 80), *range(86, 124), *range(137, 163), *range(165, 169), *range(174, 231), 236, 252, 253, 254, 272)}
MINUTA = {
    "fonte": "Texto padrão da minuta de contrato dos pregões de Contagem.\nÂncora: Anexo V do pregão eletrônico 028/2026 da Secretaria de Licitação e Contratos, publicado em 21/12/2026.",
    "docs": {"A": (PREFEITURA + "000215/2026", 1, 6)},
    "secoes": [("A", 3, 8, "partes", "Partes", ""), ("A", 9, 30, "objeto", "Objeto", ""), ("A", 31, 34, "vigencia", "Vigência e prorrogação", ""), ("A", 35, 80, "execucao", "Modelo de execução do objeto", ""), ("A", 81, 82, "subcontratacao", "Subcontratação", ""),
               ("A", 83, 85, "preco", "Preço", ""), ("A", 86, 127, "medicao_e_pagamento", "Medição e pagamento", ""), ("A", 128, 136, "reajuste", "Reajuste", ""), ("A", 137, 149, "obrigacoes_do_contratante", "Obrigações do contratante", ""),
               ("A", 150, 163, "obrigacoes_do_contratado", "Obrigações do contratado", ""), ("A", 164, 170, "gestao_e_fiscalizacao", "Gestão e fiscalização do contrato", ""), ("A", 171, 172, "garantia", "Garantia da contratação", ""),
               ("A", 173, 231, "sancoes", "Sanções administrativas", ""), ("A", 232, 250, "extincao", "Extinção", ""), ("A", 251, 256, "dotacao", "Dotação orçamentária", ""), ("A", 257, 258, "casos_omissos", "Casos omissos", ""), ("A", 259, 263, "alteracoes", "Alterações", ""),
               ("A", 264, 266, "assinatura_digital", "Assinatura digital", ""), ("A", 267, 268, "publicidade", "Publicidade", ""), ("A", 269, 273, "foro", "Foro", "")],
    "trocas": {**_MC, ("A", 3): ".|CONTRATO ADMINISTRATIVO Nº ____/____, que fazem entre si o Município de Contagem, por intermédio da {secretaria}, e a empresa vencedora da licitação.",
               ("A", 4): ".|CONTRATANTE: o MUNICÍPIO DE CONTAGEM, com sede na Praça Presidente Tancredo Neves, nº 200, Bairro Camilo Alves, Contagem/MG, CEP 32.017-900, inscrito no CNPJ sob o nº 18.715.508/0001-31, por intermédio da {secretaria}, neste ato representada por seu titular, ________________, doravante denominado CONTRATANTE.",
               ("A", 5): ".|CONTRATADA: ________________, estabelecida em ________________, inscrita no CNPJ sob o nº ________________, neste ato representada por ________________, doravante denominada CONTRATADA.",
               ("A", 6): ".|As partes firmam este contrato em decorrência do Processo Licitatório nº ____/____, homologado e autorizado pelo ato de ____/____/________, e se sujeitam à Lei nº 14.133/2021 e às cláusulas seguintes.",
               ("A", 9): ["1|A presente contratação tem por objeto {objeto}, nas condições do Termo de Referência e do Edital, com a finalidade ali descrita.", "1|Os itens, as quantidades e os preços são os da tabela desta cláusula.",
                           "1?material|A forma de fornecimento é a do Termo de Referência, conforme as ordens de fornecimento emitidas pela Administração.",
                           "1?!material|O regime de execução é o de empreitada por preço unitário, porque o serviço é contratado por preço certo de unidades determinadas (art. 6º, inciso XXVIII, da Lei nº 14.133/2021), salvo se o Termo de Referência fixar outro.",
                           "1|O prazo de garantia mínima do objeto e as condições de manutenção e de assistência técnica são os do Termo de Referência, respeitada a garantia legal da Lei nº 8.078/1990."],
               ("A", 29): "2|Termo de Referência e demais elementos do processo da licitação.",
               ("A", 31): "1|O contrato terá vigência de {vigencia}, contada da data de sua assinatura ou da última assinatura digital, produzindo efeitos após a divulgação no Portal Nacional de Contratações Públicas (PNCP), nos termos da Lei nº 14.133/2021.",
               ("A", 32): "1?continuado|Por ser o objeto de natureza contínua, a vigência poderá ser prorrogada, desde que demonstradas a vantajosidade para a Administração, a disponibilidade orçamentária e o atendimento dos requisitos do art. 107 da Lei nº 14.133/2021.",
               ("A", 35): [">|execucao", "1?!tem.execucao|O prazo, o local e as condições de entrega ou de execução são os do Termo de Referência."], ("A", 81): [x.replace("2", "1", 1) if x[0] == "2" else x for x in SUBCONTRATACAO],
               ("A", 83): "1|O valor total da contratação é de R$ ________________, conforme a proposta vencedora e os preços unitários da tabela da cláusula do objeto, limitado ao valor estimado no Edital, de {valor_total}.",
               ("A", 86): [">|pagamento", "1?!tem.pagamento|O recebimento, a liquidação e o pagamento seguem as condições do Termo de Referência.", PAGAMENTO[2]],
               ("A", 124): "2?!pagamento_antecipado|Não haverá antecipação de pagamento.",
               ("A", 128): "1|Os valores deste contrato poderão ser reajustados depois do interregno mínimo de um ano, contado da data-base do orçamento estimado, que é {data_base}, conforme o art. 92, § 3º, da Lei nº 14.133/2021.",
               ("A", 129): "1|O reajuste será feito pelo Índice Nacional de Preços ao Consumidor Amplo (IPCA), que poderá ser modificado, na renovação, por outro índice mais vantajoso para a Administração Pública do Município, em obediência ao princípio da supremacia do interesse público, conforme o Decreto Municipal nº 299/2006, com a redação do Decreto Municipal nº 1.936/2020.",
               ("A", 135): ["1|O reajuste será realizado por apostilamento.", "1?dedicacao|" + REAJUSTE[2].split("|", 1)[1], "1|O pedido de restabelecimento do equilíbrio econômico-financeiro será respondido em até 90 (noventa) dias."],
               ("A", 137): [">|obrigacoes_do_contratante", "1?!tem.obrigacoes_do_contratante|São obrigações do contratante as previstas no Termo de Referência e no Edital."],
               ("A", 150): [">|obrigacoes_do_contratado", "1?!tem.obrigacoes_do_contratado|São obrigações do contratado as previstas no Termo de Referência e no Edital.",
                            "1?!tr_habilitacao|O contratado manterá, durante toda a execução do contrato, as condições de habilitação e de qualificação exigidas na licitação (art. 92, inciso XVI, da Lei nº 14.133/2021).",
                            "1?!tr_reserva|O contratado cumprirá, durante toda a execução do contrato, a reserva de cargos prevista em lei para pessoa com deficiência, para reabilitado da Previdência Social e para aprendiz (art. 92, inciso XVII, da Lei nº 14.133/2021)."],
               ("A", 165): "2|Gestor do contrato: {gestor}.", ("A", 167): "2|Fiscal do contrato: {fiscal}.", ("A", 171): GARANTIA,
               ("A", 174): ["1|As infrações, as sanções e o procedimento de apuração são os da seção “Sanções administrativas” do Edital, dos arts. 155 a 163 da Lei nº 14.133/2021 e do Decreto Municipal nº 1.998/2026.", "1|As multas são as seguintes:", *[x.replace("3", "2", 1) if x[0] == "3" else x for x in MULTAS]],
               ("A", 235): ["a|ficará ele constituído em mora, sendo-lhe aplicáveis as respectivas sanções administrativas; e", "a|poderá a Administração optar pela extinção do contrato e, nesse caso, adotará as medidas admitidas em lei para a continuidade da execução contratual."],
               ("A", 251): "1|As despesas decorrentes desta contratação estão programadas em dotação orçamentária própria, prevista no orçamento do Município: {dotacao}.",
               ("A", 271): [".|Contagem, ____ de ________________ de ________.", ".|CONTRATANTE: ________________", ".|CONTRATADA: ________________"]},
}
# O que a lei pede e o texto da prefeitura não tem. São frases do sistema, e cada uma cita a regra de onde vem.
ESTRANGEIRA = "2|A empresa estrangeira que não funcione no País apresentará documentos equivalentes, inicialmente em tradução livre. Se for a vencedora, apresentará a tradução juramentada e o apostilamento ou a consularização para assinar o contrato ou a ata de registro de preços e, quando o Termo de Referência pedir registro em entidade profissional, a solicitação desse registro no Brasil (arts. 67, § 7º, e 70, parágrafo único, da Lei nº 14.133/2021 e art. 38 do Decreto Municipal nº 973/2023)."
COOPERATIVA = "2|A sociedade cooperativa apresentará demonstrativo de atuação em regime cooperado, com repartição de receitas e despesas entre os cooperados (art. 16, inciso II, da Lei nº 14.133/2021)."
SEM_INDICES = "2|Não serão exigidos coeficientes nem índices econômicos na habilitação econômico-financeira, salvo os que o Termo de Referência pedir com a justificativa (art. 69 da Lei nº 14.133/2021)."
DO_REGISTRO = ["1|A quantidade máxima de cada item que poderá ser contratada é a da tabela da capa deste Edital e do Termo de Referência, e ela não obriga a Administração a contratar (arts. 82, inciso I, e 83 da Lei nº 14.133/2021 e art. 16, inciso I, do Decreto Municipal nº 846/2023).",
               "1|A quantidade mínima a ser cotada é a quantidade total de cada item, e o licitante não poderá oferecer proposta em quantitativo inferior ao máximo previsto neste Edital (art. 82, incisos II e IV, da Lei nº 14.133/2021).",
               "1|Não serão admitidos preços diferentes para o mesmo item em razão do local, da forma de acondicionamento, do tamanho do lote ou de outro motivo (art. 82, inciso III, da Lei nº 14.133/2021).",
               "1|O registro do fornecedor será cancelado quando ele descumprir as condições da ata, não retirar a nota de empenho ou o instrumento equivalente no prazo, sem justificativa aceita, não aceitar reduzir o preço que ficar acima do praticado no mercado ou sofrer sanção que impeça a contratação (arts. 29 e 30 do Decreto Municipal nº 846/2023).",
               "1|O descumprimento da ata de registro de preços sujeita o fornecedor às sanções da seção {secao:sancoes} deste Edital (art. 16, inciso XI, do Decreto Municipal nº 846/2023).",
               "1|Para os órgãos e as entidades não participantes que aderirem à ata, as quantidades respeitam os limites da minuta: até cinquenta por cento dos quantitativos de cada item por órgão e, na totalidade, até o dobro do quantitativo de cada item registrado (art. 86, §§ 4º e 5º, da Lei nº 14.133/2021 e art. 16, inciso XII, do Decreto Municipal nº 846/2023)."]
DO_REGISTRO_NA_SAUDE = ["1|Será permitido o registro de mais de um fornecedor, desde que aceitem cotar o objeto em preço igual ao do licitante vencedor, assegurada a preferência de contratação na ordem de classificação (art. 82, inciso VII, da Lei nº 14.133/2021).",
                        "1|É vedado ao órgão ou à entidade participar de mais de uma ata de registro de preços com o mesmo objeto, no prazo de validade daquela de que já participa, salvo quando a ata tiver registrado quantitativo inferior ao máximo previsto no edital e na exceção do Decreto Municipal nº 846/2023 (art. 82, inciso VIII, da Lei nº 14.133/2021 e art. 16, inciso VIII, do decreto).",
                        "1|Será formado cadastro de reserva com os licitantes que aceitarem cotar o objeto com preço igual ao do vencedor, na ordem de classificação, e com os que mantiverem a proposta original (art. 16, inciso XIII, do Decreto Municipal nº 846/2023)."]
# Cláusulas que só entram quando o termo ou a compra pede (o fato está em contato/leitura_do_termo.py e em edital.py). A lei manda o edital prever cada uma.
AMOSTRA = ("1?amostra|O licitante provisoriamente vencedor apresentará a amostra, ou se submeterá ao exame de conformidade ou à prova de conceito, no prazo, nas condições e pelos critérios objetivos do Termo de Referência, "
           "Anexo I deste Edital, que diz quem fará a análise. A reprovação ou a falta da amostra desclassifica a proposta, e o seguinte na ordem de classificação é convocado (arts. 17, § 3º, 41, inciso II, e 42, § 3º, "
           "da Lei nº 14.133/2021 e art. 30, § 1º, do Decreto Municipal nº 973/2023).")
PLANILHA = ("1?planilha|A planilha com os quantitativos e os custos unitários, e com o detalhamento das bonificações e despesas indiretas (BDI) e dos encargos sociais, será enviada pelo sistema com os valores readequados à "
            "proposta vencedora (art. 32 do Decreto Municipal nº 973/2023).")
EM_CONSORCIO = ["1?consorcio|Será admitida a participação de empresas em consórcio, observadas as seguintes regras do art. 15 da Lei nº 14.133/2021:",
                "2?consorcio|O consórcio apresentará o compromisso público ou particular de constituição, com a assinatura de todas as consorciadas, com a indicação da empresa líder, que o representará perante a Administração.",
                "2?consorcio|Na habilitação técnica, vale a soma dos quantitativos de cada consorciada. Na econômico-financeira, vale a soma dos valores de cada consorciada.",
                "2?consorcio|Quando o Termo de Referência exigir valor mínimo na habilitação econômico-financeira, o consórcio comprovará esse valor com acréscimo de 10% (dez por cento), salvo o consórcio formado só por microempresas e empresas de pequeno porte.",
                "2?consorcio|A empresa consorciada não poderá participar da mesma licitação em outro consórcio nem de forma isolada.",
                "2?consorcio|As consorciadas respondem solidariamente pelos atos praticados em consórcio, na licitação e na execução do contrato.",
                "2?consorcio|O consórcio vencedor promoverá a sua constituição e o seu registro antes da celebração do contrato, nos termos do compromisso apresentado."]
VISTORIA = ("2?vistoria|A vistoria do local, quando o Termo de Referência a pedir, poderá ser substituída por declaração formal, assinada pelo responsável técnico do licitante, de que ele tem conhecimento pleno das condições e das "
            "peculiaridades da contratação (art. 63, §§ 2º e 3º, da Lei nº 14.133/2021).")
ATESTADO_DE_CONSORCIO = ("2?tem.qualificacao_tecnica|O atestado emitido em favor de consórcio que não disser o percentual de participação do licitante virá com a cópia do instrumento de constituição do consórcio "
                         "(art. 67, § 11, da Lei nº 14.133/2021).")
VARIAVEL = ("1?remuneracao_variavel|A remuneração varia com o desempenho do contratado, conforme as metas, os padrões de qualidade, os critérios de sustentabilidade e os prazos definidos no Termo de Referência "
            "(art. 144 da Lei nº 14.133/2021).")
ANTECIPADO = "1?pagamento_antecipado|Haverá pagamento antecipado, nas condições e com as garantias do Termo de Referência, onde ele está justificado (art. 145, § 1º, da Lei nº 14.133/2021)."
RISCOS = ("1?matriz|A alocação dos riscos entre o contratante e o contratado é a da matriz de riscos do Termo de Referência, que diz as hipóteses de alteração do contrato para restabelecer o equilíbrio econômico-financeiro, "
          "as de extinção e os seguros obrigatórios, e integra o contrato (arts. 22 e 92, inciso IX, da Lei nº 14.133/2021).")
CONTINUO = ("1?continuado|Por ser o objeto de natureza contínua, o contrato poderá ser prorrogado sucessivamente, respeitada a vigência máxima de 10 (dez) anos, desde que a autoridade competente ateste que as condições e os "
            "preços permanecem vantajosos para a Administração (art. 107 da Lei nº 14.133/2021).")
DO_SUS = "1?equipamento_sus|A capacidade instalada para a operação do equipamento, ou o plano de atendimento aos requisitos da operação dele, é a seguinte (art. 44-A, § 1º, da Lei nº 14.133/2021): {capacidade_instalada}."
SEGURO = "1?garantia_exigida|O contratado que optar pelo seguro-garantia terá o prazo de 1 (um) mês, contado da data de homologação da licitação e anterior à assinatura do contrato, para apresentar a apólice (art. 96, § 3º, da Lei nº 14.133/2021)."
POR_GRUPO = ("1?!por_item|No julgamento por grupo de itens, o preço unitário de cada item não poderá passar do preço unitário estimado para ele na capa deste Edital, e este é o critério de aceitabilidade dos preços unitários "
             "(art. 82, § 1º, da Lei nº 14.133/2021 e art. 10 do Decreto Municipal nº 846/2023).")
UMA_SO = "1?servico|É vedada a contratação de mais de uma empresa para a execução do mesmo serviço na mesma localidade, no âmbito do mesmo órgão ou entidade (art. 16, inciso XIV, do Decreto Municipal nº 846/2023)."
SEM_PARENTE = ("1|Durante a vigência do contrato ou documento equivalente, é vedado ao contratado contratar cônjuge, companheiro ou parente em linha reta, colateral ou por afinidade, até o terceiro grau, de dirigente do órgão ou entidade "
               "contratante ou de agente público que desempenhe função na licitação ou atue na fiscalização ou na gestão do contrato (art. 48, parágrafo único, da Lei nº 14.133/2021).")
DOS_DOIS = {"condicoes_de_participacao": EM_CONSORCIO, "aceitabilidade_da_proposta_vencedora": [AMOSTRA, PLANILHA], "termo_de_contrato": [CONTINUO, RISCOS], "garantia_de_execucao": [SEGURO], "objeto": [DO_SUS]}
INTERVALO = "1|O intervalo mínimo de diferença entre os lances, que incidirá tanto em relação aos lances intermediários quanto em relação à proposta que cobrir a melhor oferta, será de {intervalo} (art. 57 da Lei nº 14.133/2021)."
OBRAS["acrescimos"] = {"documentos_de_habilitacao_e_seu_julgamento": [ESTRANGEIRA, COOPERATIVA], "apresentacao_da_proposta": ["1|As planilhas orçamentárias do Projeto Básico têm Anotação ou Registro de Responsabilidade Técnica (ART ou RRT) do autor (art. 19 do Decreto Municipal nº 902/2023)."],
                       "registro_de_precos": [*DO_REGISTRO, *DO_REGISTRO_NA_SAUDE,
                                              "1|É vedada a contratação de mais de uma empresa para a execução do mesmo serviço na mesma localidade, no âmbito do mesmo órgão ou entidade (art. 16, inciso XIV, do Decreto Municipal nº 846/2023).",
                                              "1|O licitante mais bem classificado será convocado para assinar a ata de registro de preços no prazo de 5 (cinco) dias úteis, prorrogável uma vez, por igual período, quando a justificativa for aceita (art. 20 do Decreto Municipal nº 846/2023)."],
                       "subcontratacao_do_contrato": ["1|É vedada a subcontratação de pessoa física ou jurídica que mantenha vínculo de natureza técnica, comercial, econômica, financeira, trabalhista ou civil com dirigente do órgão contratante ou com agente público que atue na licitação, na fiscalização ou na gestão do contrato, ou que deles seja cônjuge, companheiro ou parente até o terceiro grau (art. 122, § 3º, da Lei nº 14.133/2021)."]}
# O art. 24 do Decreto 847/2023 diz quem recebe e manda o contrato fixar o prazo e o método. O prazo de 10 dias úteis e o recebimento sumário são os do edital 028/2026, item 16.1.
RECEBIMENTO = ["1?!tr_recebimento|O objeto será recebido provisoriamente pelo fiscal do contrato, de forma sumária, no ato da entrega ou no fim da execução, para a verificação posterior da conformidade com o Termo de Referência e com a proposta (art. 140 da Lei nº 14.133/2021 e art. 24 do Decreto Municipal nº 847/2023).",
               "1?!tr_recebimento|O recebimento definitivo será feito pelo gestor do contrato, em até 10 (dez) dias úteis do recebimento provisório, depois de verificadas a qualidade, a quantidade e a conformidade do objeto, por termo detalhado (art. 140, § 3º, da Lei nº 14.133/2021)."]
MINUTA["acrescimos"] = {"medicao_e_pagamento": [*RECEBIMENTO, VARIAVEL, ANTECIPADO], "alteracoes": [RISCOS]}
LICITACAO["acrescimos"] = {**DOS_DOIS, "recursos_orcamentarios": ["1?!rp|A dotação relativa aos exercícios financeiros subsequentes será indicada após a aprovação da Lei Orçamentária respectiva e a liberação dos créditos correspondentes, mediante apostilamento (arts. 105 e 136, inciso IV, da Lei nº 14.133/2021)."],
                           "medicao_e_pagamento": [*RECEBIMENTO, VARIAVEL, ANTECIPADO], "habilitacao": [SEM_INDICES, ESTRANGEIRA, COOPERATIVA, VISTORIA, ATESTADO_DE_CONSORCIO], "registro_de_precos": [*DO_REGISTRO, POR_GRUPO]}
SAUDE["acrescimos"] = {**DOS_DOIS, "medicao_e_pagamento": [VARIAVEL, ANTECIPADO], "responsabilidade_das_partes": [SEM_PARENTE],
                       "habilitacao": [SEM_INDICES, ESTRANGEIRA, COOPERATIVA, VISTORIA, ATESTADO_DE_CONSORCIO], "ata_de_registro_de_precos": [*DO_REGISTRO, *DO_REGISTRO_NA_SAUDE, POR_GRUPO, UMA_SO], "abertura_da_sessao_e_lances": [INTERVALO]}
LICITACAO["antes"] = {"reabertura_da_sessao_publica": ["1|A sessão pública poderá ser reaberta:"]}      # no PDF, esta linha sai acima do título da seção
LICITACAO["consertos"] = [(r"^(?:Se A Mesma Empresa|Havendo Vencedores Distintos) .*", lambda m: m.group(0).capitalize()), (r"sem prejuízo são demais sanções", "sem prejuízo das demais sanções"), (r"A contratação será atendida pela seguinte Natureza da Despesa:.*", "A dotação orçamentária é indicada antes de cada contratação."), (r"qual seja, \d\d/\d\d/\d{4}", "que é {data_base}"),
                          (r"Constituição Federal de 1998", "Constituição Federal de 1988"), (r"devassálo", "devassá-lo"), (r"(?:deste )?Decreto do Decreto Municipal", "Decreto Municipal"),
                          (r"do disposto no art\. 35 Decreto", "do disposto no art. 35 do Decreto"), (r" do Título 8,", ","), (r"conforme Anexo IV deste Edital", "conforme o Anexo III deste Edital"),
                          (r"\(Anexo IV deste edital\)", "(Anexo III deste Edital)"), (r"próprias em 2026 e", "próprias do exercício em que cada contratação for feita, e")]
SAUDE["consertos"] = [(r"conforme Anexo IV deste edital", "conforme o Anexo III deste Edital"), (r"nos termos do Anexo X deste Edital", "nos termos do Anexo V deste Edital"),
                      (r"nos termos do Decreto 18\.242/2023", "nos termos do art. 84 da Lei nº 14.133/2021 e do Decreto Municipal nº 846/2023"),       # o 18.242 é de Belo Horizonte
                      (r"do disposto no item 1$", "do disposto no item 15.3."), (r"encontram-se no item 1 do termo de referência, anexo a este Edital", "encontram-se no Termo de Referência, Anexo I deste Edital"),
                      (r"^os documentos comprobatórios da regularidade fiscal, será assegurado", "Havendo restrição nos documentos comprobatórios da regularidade fiscal, será assegurado"), (r"\s+\)", ")")]
OBRAS["consertos"] = [(r"assumidos\., nos termos do § 3º, art\. 90 da Lei Federal 14\.133/2021$", "assumidos, nos termos do art. 90, § 3º, da Lei Federal nº 14.133/2021."),
                      (r"^ILC = _Ativo Circulante_ Passivo Circulante$", "ILC = Ativo Circulante / Passivo Circulante."),
                      (r"^IE = Passivo Circulante \+ Passivo NÃO Circulante Ativo Total Observações:$", "IE = (Passivo Circulante + Passivo Não Circulante) / Ativo Total. Observações:"),
                      (r"referentes ao subitem 6\.6\.4\.1 e 6\.6\.4\.3 deverão", "referentes ao subitem 6.6.4.1 deverão"), (r"(item [\d.]*\d)\.,", r"\1,"), (r"\(\s+", "("), (r"\s+\)", ")")]
MINUTA["consertos"] = [(r"DOC\., por extrato", "DOC, por extrato")]
ATA = {
    "fonte": "Texto padrão da minuta da ata de registro de preços dos pregões de Contagem.\nÂncora: Anexo V do pregão eletrônico 018/2026 da Secretaria de Licitação e Contratos, publicado em 16/12/2026.",
    "docs": {"A": (PREFEITURA + "000208/2026", 1, 7)},
    "secoes": [("A", 3, 12, "ata_partes", "Ata: partes, objeto e preços registrados", ""), ("A", 13, 26, "ata_adesao", "Ata: adesão", ""), ("A", 27, 50, "ata_validade", "Ata: validade, formalização e cadastro de reserva", ""), ("A", 51, 58, "ata_alteracao_dos_precos", "Ata: alteração ou atualização dos preços registrados", ""),
               ("A", 59, 72, "ata_negociacao_dos_precos", "Ata: negociação dos preços registrados", ""), ("A", 73, 83, "ata_remanejamento", "Ata: remanejamento das quantidades registradas", ""),
               ("A", 84, 97, "ata_cancelamento", "Ata: cancelamento do registro", ""), ("A", 98, 102, "ata_penalidades", "Ata: penalidades", ""), ("A", 103, 108, "ata_condicoes_gerais", "Ata: condições gerais", "")],
    "trocas": {("A", 3): ".|ATA DE REGISTRO DE PREÇOS Nº ____/____. No dia ____ de ________________ de ________, o Município de Contagem, por meio da {quem_licita}, órgão gerenciador deste registro de preços, com sede na Praça Presidente Tancredo Neves, nº 200, Bairro Camilo Alves, Contagem/MG, inscrito no CNPJ sob o nº 18.715.508/0001-31, registra os preços da empresa vencedora da licitação, ________________, inscrita no CNPJ sob o nº ________________.",
               ("A", 4): "1|A presente ata tem por objeto o registro de preços para {objeto}, conforme o Edital e o Termo de Referência, que a integram.", ("A", 5): None,
               ("A", 6): "1|O preço registrado, as especificações do objeto, as quantidades de cada item, os fornecedores e as demais condições das propostas são os da tabela desta ata.", ("A", 7): None, ("A", 8): None,
               ("A", 9): "1|A listagem do cadastro de reserva referente ao presente registro de preços consta como anexo desta ata.", ("A", 10): None,
               ("A", 11): "1|O órgão gerenciador é a {quem_licita}, e o órgão participante é a {secretaria}."},
}
ATA["consertos"] = [(r"\s*Para firmeza e validade do pactuado.*", ""), (r"^GRIJALVA .*", ""), (r"\s+(?:Dos limites para as adesões|4 Vedação a acréscimo de quantitativos)$", "")]      # os dois são títulos
FAMILIAS = {"ata_pregao": ATA, "pregao_licitacao": LICITACAO, "pregao_saude": SAUDE, "concorrencia_obras": OBRAS, "minuta_pregao": MINUTA}
