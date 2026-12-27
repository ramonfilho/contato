from contato.gerador_das_exigencias.spec_lei import CT, ED, ETP, PP, TR

D = []
def novo(numero, ano):
    def x(art, disp, doc, frase, quando="sempre", cond=None, conf="texto", cmd=None, compl=None):
        D.append(dict(numero=numero, ano=ano, artigo=art, dispositivo=disp, documento=doc, exigencia=frase,
                      quando_se_aplica=quando, condicao=cond, conferencia=conf, _cmd=cmd, _compl=compl))
    return x

# ---- 826/2023, pesquisa de precos (nao vale para obras, art. 1o, par. 1o)
x = novo(826, 2023)
BS = "bens e serviços em geral, menos obras e serviços de engenharia (art. 1º, § 1º)"
B = dict(quando="objeto", cond=BS)
def a3(i, f, **k): x("3", i, PP, f, cmd="caput", **{**B, **k})
a3("I", "Descreve o objeto a ser contratado.")
a3("II", "Identifica os agentes responsáveis pela pesquisa ou a equipe de planejamento.")
a3("III", "Caracteriza as fontes consultadas.")
a3("IV", "Traz a série de preços coletados.")
a3("V", "Diz o método estatístico usado para definir o valor estimado.")
a3("VI", "Justifica a metodologia, em especial o descarte de valores inconsistentes, inexequíveis ou altos demais.", quando="situacao", cond=f"{BS}, se aplicável")
a3("VII", "Traz a memória de cálculo do valor estimado e os documentos que dão suporte.")
a3("VIII", "Justifica a escolha dos fornecedores.", quando="situacao", cond=f"{BS}, quando há pesquisa direta com fornecedores")
x("5", "caput", PP, "Define o preço estimado por uma ou mais das cinco fontes do decreto.", **B)
def a5(i, f, usa): x("5", i, PP, f, "situacao", f"{BS}, quando a pesquisa usa {usa}", cmd="caput")
a5("I", "Usa custo unitário menor ou igual à mediana do item nos sistemas oficiais de governo, com o índice de atualização de preços.", "painel de preços ou banco de preços em saúde")
a5("II", "Usa contratações similares em execução ou concluídas até um ano antes da pesquisa, com o índice de atualização de preços.", "contratações similares de órgãos públicos")
a5("III", "Usa dados de até seis meses antes da divulgação do edital, com a data e a hora de acesso.", "mídia especializada ou site")
a5("IV", "Traz a cotação formal, por ofício ou e-mail, de pelo menos três fornecedores, a justificativa da escolha e orçamentos de até seis meses antes do edital.", "pesquisa direta com fornecedores")
a5("V", "Usa notas fiscais de até um ano antes da divulgação do edital.", "a base nacional de notas fiscais eletrônicas")
x("5", "§ 1º", PP, "Justifica por que não usou os sistemas oficiais de governo nem as contratações similares.", "situacao", f"{BS}, quando a pesquisa não usa as fontes dos incisos I e II")
FN = dict(quando="situacao", cond=f"{BS}, quando há pesquisa direta com fornecedores")
def prop(a, f): x("5", f"§ 2º, II, {a}", PP, f, cmd="§ 2º, II", **FN)
prop("a", "Cada proposta de fornecedor traz a descrição do objeto, o valor unitário e o valor total.")
prop("b", "Cada proposta de fornecedor traz o CPF ou o CNPJ.")
prop("c", "Cada proposta de fornecedor traz os endereços físico e eletrônico e o telefone.")
prop("d", "Cada proposta de fornecedor traz a data de emissão.")
prop("e", "Cada proposta de fornecedor traz o nome completo e a identificação do responsável.")
x("5", "§ 2º, IV", PP, "Relaciona os fornecedores consultados que não responderam.", cmd="§ 2º", **FN)
x("5", "§ 3º", PP, "Justifica o orçamento fora do prazo e aplica o índice de atualização de preços.", "situacao", f"{BS}, quando usa contratação similar com mais de um ano")
x("6", "caput", PP, "Calcula a média, a mediana ou o menor valor sobre três ou mais preços, sem os inexequíveis, inconsistentes e altos demais.", **B)
x("6", "§ 1º", PP, "Justifica o uso de outro critério ou método e mostra a aprovação da autoridade competente.", "situacao", f"{BS}, quando usa método diferente de média, mediana ou menor valor")
x("6", "§ 3º", PP, "Descreve e fundamenta os critérios usados para descartar preços.", "situacao", f"{BS}, quando há preço descartado")
x("6", "§ 6º", PP, "Justifica a estimativa com menos de três preços e mostra a aprovação da autoridade competente.", "situacao", f"{BS}, quando há menos de três preços")
x("6", "§ 7º", PP, "O valor estimado não passa da mediana do item nos sistemas consultados.", "situacao", f"{BS}, quando a única fonte é a do inciso I do art. 5º")
x("7", "§ 1º", PP, "Justifica o preço com notas fiscais da futura contratada para outros clientes, de até um ano antes, ou por outro meio idôneo.", "modalidade", "inexigibilidade ou dispensa em que não dá para estimar o valor na forma do art. 5º, menos obras e serviços de engenharia")
x("7", "§ 2º", PP, "Traz as especificações técnicas que mostram a semelhança entre o objeto vendido antes e o pretendido.", "modalidade", "inexigibilidade ou dispensa em que a futura contratada nunca vendeu o mesmo objeto, menos obras e serviços de engenharia")
x("8", "caput", PP, "Usa o preço do Catálogo de Soluções de TIC, salvo se a pesquisa achar valor menor.", "objeto", "itens dos Catálogos de Soluções de TIC com Condições Padronizadas", conf="pessoa")
x("9", "caput", ED, "Divulga o detalhamento das quantidades e as demais informações necessárias para montar a proposta, mesmo com o orçamento em sigilo.", "situacao", "o orçamento estimado é sigiloso. Não vale para julgamento por maior desconto nem para obras e serviços de engenharia")

# ---- 832/2023, estudo tecnico
x = novo(832, 2023)
def a6(i, f, **k): x("6", i, ETP, f, cmd="caput", **k)
x("6", "caput", ETP, "Busca a melhor solução entre as possíveis e permite avaliar se a contratação é viável na técnica e no custo.", conf="pessoa")
a6("I", "Descreve a necessidade da contratação a partir do problema a resolver e do interesse público.")
a6("II", "Mostra que a contratação está prevista no plano de contratações anual, sempre que ele existir, ou justifica por que não mostra.")
a6("III", "Descreve os requisitos necessários e suficientes para escolher a solução, ou justifica por que não descreve.")
a6("IV", "Estima as quantidades, com as memórias de cálculo e os documentos que dão suporte, e considera outras contratações ligadas a ela.")
a6("V", "Traz o levantamento de mercado com as alternativas possíveis e justifica na técnica e no custo a solução escolhida.")
a6("VI", "Estima o valor da contratação, com os preços unitários, as memórias de cálculo e os documentos que dão suporte.")
a6("VII", "Descreve a solução como um todo, com a manutenção e a assistência técnica quando for o caso.")
a6("VIII", "Justifica por que a solução foi dividida em partes ou por que não foi, pela viabilidade técnica e econômica.")
a6("IX", "Mostra os resultados pretendidos em economia e em uso de pessoal, material e dinheiro, ou justifica por que não mostra.")
a6("X", "Lista o que o órgão precisa providenciar antes de assinar o contrato, inclusive capacitar quem vai fiscalizar, ou justifica por que não lista.")
a6("XI", "Considera as contratações correlatas ou interdependentes, ou justifica por que não considera.")
a6("XII", "Descreve os impactos ambientais possíveis e as medidas para reduzir cada um, quando aplicável, ou justifica por que não descreve.")
a6("XIII", "Conclui se a contratação é adequada para atender à necessidade.")
x("6", "§ 1º", ETP, "Justifica a ausência de cada elemento dos incisos II, III, IX, X, XI e XII que não aparecer no estudo.", "situacao", "o estudo não traz todos os elementos do art. 6º")
x("6", "§ 2º", ETP, "Compara as soluções encontradas para justificar a escolhida.")
x("6", "§ 3º", ETP, "Compara os custos e os benefícios de comprar e de alugar e aponta a opção mais vantajosa.", "objeto", "bens que podem ser comprados ou locados")
x("10", "caput", ETP, "Apresenta cada justificativa com fundamentação coerente, suficiente e clara.", conf="pessoa")
J = dict(cmd="parágrafo único", conf="pessoa")
x("10", "parágrafo único, I", ETP, "Nenhuma justificativa só cita ou repete a norma sem explicar a relação com o caso.", **J)
x("10", "parágrafo único, II", ETP, "Nenhuma justificativa usa conceito jurídico vago sem explicar o motivo concreto.", **J)
x("10", "parágrafo único, III", ETP, "Nenhuma justificativa serviria para qualquer outra decisão.", **J)

# ---- 847/2023, fiscalizacao
x = novo(847, 2023)
x("8", "§ 3º", ETP, "Demonstra a necessidade de capacitar agentes públicos para fiscalizar e gerir o contrato.", "situacao", "os agentes precisam de capacitação para fiscalizar e gerir o contrato")

# ---- 846/2023, registro de precos
x = novo(846, 2023)
SRP = "licitação para registro de preços"
x("9", "parágrafo único", ED, "Indica o valor máximo da despesa.", "modalidade", "registro de preços sem indicação do total a ser comprado (art. 9º)")
x("10", "caput", ED, "Indica o critério de aceitabilidade dos preços unitários máximos.", "modalidade", "registro de preços com julgamento por grupo de itens")
def a16(i, f, cond=SRP): x("16", i, ED, f, "modalidade", cond, cmd="caput")
a16("I", "Diz as especificidades da licitação e a quantidade máxima de cada item que pode ser comprada.")
a16("II", "Diz a quantidade mínima de unidades que o licitante pode cotar.")
a16("III", "Trata da possibilidade de preços diferentes por local, acondicionamento, tamanho do lote ou outro motivo justificado.")
a16("IV", "Diz se o licitante pode propor quantidade menor que a máxima do edital.")
a16("V", "Traz o critério de julgamento.")
a16("VI", "Traz as condições para alterar ou atualizar os preços registrados.")
a16("VII", "Trata do registro de mais de um fornecedor pelo preço do vencedor, na ordem de classificação.")
a16("VIII", "Proíbe o órgão de participar de mais de uma ata com o mesmo objeto durante a validade da primeira, salvo a exceção do decreto.")
a16("IX", "Traz as hipóteses de cancelar o registro do fornecedor e dos preços e as consequências.")
a16("X", "Diz o prazo de vigência da ata, de 1 ano, e a possibilidade de prorrogar por igual período com preço vantajoso.")
a16("XI", "Traz as penalidades por descumprir a ata e as obrigações do contrato.")
a16("XII", "Traz a estimativa das quantidades para órgãos que não participam da ata.", "registro de preços em que o órgão gerenciador admite adesões")
a16("XIII", "Prevê o cadastro de reserva, com quem aceita o preço do vencedor e quem mantém a proposta original.")
a16("XIV", "Proíbe o mesmo órgão de contratar mais de uma empresa para o mesmo serviço na mesma localidade, salvo o art. 49 da Lei 14.133.", "registro de preços de serviços")
x("20", "caput", ED, "Define o prazo e as condições para assinar a ata de registro de preços.", "modalidade", SRP)
x("36", "caput", ED, "Define a vigência dos contratos que saem da ata.", "modalidade", SRP)

# ---- 855/2023, credenciamento
x = novo(855, 2023)
CR = dict(quando="modalidade", cond="credenciamento")
for c, f in (("habilitacao", "Traz as exigências de habilitação."), ("qualificacao-tecnica", "Traz as exigências de qualificação técnica."),
             ("regras", "Traz as regras da contratação."), ("valores", "Traz os valores da remuneração por categoria de atuação."),
             ("minuta", "Traz a minuta do contrato ou do instrumento equivalente."), ("declaracoes", "Traz os modelos de declarações.")):
    x("10", "caput", ED, f, compl=c, **CR)
x("24", "caput", ED, "Traz como anexo a minuta do contrato ou da ordem de serviço.", **CR)
x("25", "caput", ED, "Define o prazo para o credenciado assinar ou retirar o contrato.", **CR)
x("31", "parágrafo único", ED, "Traz a tabela de preços, os critérios de reajuste, os prazos de pagamento e a proibição de cobrar sobretaxa.", "modalidade", "credenciamento, quando couber")
x("32", "caput", ED, "Prevê os critérios objetivos para distribuir a demanda entre os credenciados.", "modalidade", "credenciamento paralelo e não excludente em que nem todos são convocados ao mesmo tempo")
x("33", "parágrafo único", ED, "Define o preço do bem ou do serviço.", "modalidade", "credenciamento com seleção a critério de terceiros")

# ---- 902/2023, orcamento de obras
x = novo(902, 2023)
OB = "obras e serviços de engenharia"
O = dict(quando="objeto", cond=OB)
x("3", "caput", PP, "Usa custos unitários menores ou iguais à mediana do Sinapi.", "objeto", f"{OB}, menos os de infraestrutura de transporte")
x("4", "caput", PP, "Usa custos unitários menores ou iguais à mediana do Sicro.", "objeto", "obras e serviços de infraestrutura de transportes")
x("5", "caput", PP, "Traz a justificativa técnica para usar outro sistema oficial de custos e a aprovação do ordenador de despesas.", "situacao", f"{OB}, quando usa outro sistema oficial de custos no lugar do Sinapi ou do Sicro")
x("6", "caput", PP, "Usa custos unitários menores ou iguais à mediana do Sicro ou do Sinapi.", "objeto", f"{OB} com recursos da União")
x("7", "caput", PP, "Traz o relatório técnico de profissional habilitado que mostra a razão dos ajustes nos custos unitários.", "situacao", f"{OB}, quando o orçamento adota especificidades locais ou de projeto")
def a8(i, f, usa, conf="texto", cmd="caput"): x("8", i, PP, f, "situacao", f"{OB} sem custo definido em sistema referencial, {usa}", conf=conf, cmd=cmd)
a8("I", "Traz a data e a hora de acesso de cada mídia especializada, tabela de referência ou site consultado.", "quando usa mídia especializada, tabela de referência ou site")
a8("II", "Usa contratações similares em execução ou concluídas até 1 ano antes da pesquisa, com o índice de atualização de preços.", "quando usa contratações similares de órgãos públicos")
a8("III", "Usa a base nacional de notas fiscais eletrônicas na forma do regulamento.", "quando usa notas fiscais eletrônicas")
a8("§ 1º", "Demonstra por que a fonte anterior não serviu e traz a concordância do ordenador de despesa.", "quando passa para a fonte seguinte", cmd=None)
a8("§ 3º", "Usa a mediana dos 3 orçamentos da fonte escolhida, sem os inexequíveis, inconsistentes e excessivos.", "quando usa três orçamentos", cmd=None)
a8("§ 4º", "Demonstra por que não conseguiu 3 orçamentos e traz a aprovação do ordenador de despesa.", "quando há menos de três orçamentos", cmd=None)
x("8", "§ 9º", PP, "Traz a composição dos custos unitários assinada por profissional habilitado, anexada à planilha sintética.", "situacao", f"{OB}, para serviço que não está nas tabelas de referência")
x("9", "caput", PP, "Traz notas fiscais do contratado para outros clientes, de até 1 ano antes, ou outro meio idôneo que comprove o preço praticado.", "modalidade", f"inexigibilidade ou dispensa de {OB} em que não dá para estimar o valor em sistema de referência")
x("10", "caput", PP, "Calcula o valor pelas regras do decreto e baseia a estimativa em orçamento sintético quando for necessário e o anteprojeto permitir.", "modalidade", f"{OB} em contratação integrada ou semi-integrada", conf="pessoa")
x("11", "caput", TR, "Traz o orçamento estimativo feito por profissional habilitado, como parte do projeto básico ou do termo de referência.", **O)
for i, f in (("I", "Traz a folha de fechamento."), ("II", "Traz a folha resumo."), ("III", "Traz a planilha orçamentária."),
             ("IV", "Traz o cronograma físico-financeiro."), ("V", "Traz as composições complementares."),
             ("VI", "Traz as cotações ou propostas dos serviços terceirizados."), ("VII", "Traz a composição do BDI (benefícios e despesas indiretas)."),
             ("VIII", "Traz a ART ou o RRT quitado (registro do responsável técnico)."), ("IX", "Traz a memória de cálculo."), ("X", "Traz o relatório fotográfico."),
             ("XI", "Traz os projetos ou croquis."), ("XII", "Traz o termo de responsabilidade pelo uso correto dos modelos e das tabelas de referência."),
             ("XIII", "Traz a declaração de liberação do direito autoral patrimonial.")):
    x("11", f"§ 1º, {i}", PP, f, "objeto", f"{OB}, quando couber" if i in ("II", "V", "VI") else OB, cmd="§ 1º")
x("11", "§ 2º", PP, "O termo de responsabilidade declara que quantidades e custos batem com o projeto e com o sistema de preços, com a assinatura do profissional.", **O)
for i, f in (("I", "Mostra no BDI a taxa de rateio da administração central."), ("II", "Mostra no BDI os percentuais de tributos sobre o preço do serviço."),
             ("III", "Mostra no BDI a taxa de risco, seguro e garantia."), ("IV", "Mostra no BDI a taxa de lucro.")):
    x("12", i, PP, f, cmd="caput", **O)
x("12", "§ 3º", PP, "Traz na planilha, como custo direto, a administração local, a mobilização, a desmobilização e o canteiro.", **O)
x("12", "§ 4º", PP, "Aplica BDI reduzido aos materiais e equipamentos que empresas especializadas poderiam fornecer e que pesam no preço da obra.", "situacao", f"{OB}, quando o parcelamento foi comprovado inviável", conf="pessoa")
x("12", "§ 5º", ED, "Exige a composição do BDI e dos encargos sociais, ou a declaração de que o licitante aceita a do edital, ou avisa que a do edital vale para quem não apresentar.", **O)
x("15", "caput", ED, "Traz os critérios de aceitabilidade de preços.", **O)
x("15", "§ 1º", ED, "Define a aceitabilidade pelo preço global e pelo preço de cada etapa do cronograma físico-financeiro.", "modalidade", f"{OB} em empreitada integral ou por preço global")
x("15", "§ 2º", ED, "Define a aceitabilidade pelo preço global e por cada custo unitário da planilha.", "modalidade", f"{OB} em empreitada por preços unitários ou por tarefa")
x("15", "§ 4º", ED, "Prevê que o desconto do licitante incide de forma linear sobre os preços de todos os itens do orçamento, salvo justificativa nos autos (§ 5º).", **O)
x("18", "caput", PP, "Identifica o profissional responsável pelo orçamento e traz a assinatura dele na planilha e no mapa de preços.", **O)
x("18", "parágrafo único", PP, "Traz na planilha e no mapa de preços a concordância do subsecretário, do ordenador de despesas e da autoridade que assina o contrato.", **O)
x("19", "caput", ED, "O projeto que integra o edital traz a ART ou o RRT das planilhas orçamentárias.", **O)

# ---- 973/2023, licitacao eletronica
x = novo(973, 2023)
EL = "concorrência ou pregão eletrônico por menor preço ou maior desconto"
E = dict(quando="modalidade", cond=EL)
x("8", "caput", ED, "Indica o sistema eletrônico em que a licitação acontece.", **E)
x("9", "§ 1º", ED, "Prevê de forma expressa que a habilitação vem antes das propostas e do julgamento.", "situacao", f"{EL}, quando a habilitação antecede as propostas e o julgamento")
x("10", "caput", ED, "Define os parâmetros mínimos de qualidade que a proposta precisa atender.", **E)
x("10", "§ 2º", ED, "Fixa o preço global ou a tabela de preços de mercado que serve de referência para o desconto.", "modalidade", "concorrência ou pregão eletrônico por maior desconto")
x("12", "II", TR, "Traz os elementos mínimos do inciso XXIII do art. 6º da Lei 14.133.", cmd="caput", **E)
for c, f in (("julgamento", "Estabelece os critérios de julgamento e de aceitação das propostas."), ("modo-de-disputa", "Estabelece o modo de disputa.")):
    x("12", "V", ED, f, cmd="caput", compl=c, **E)
x("13", "caput", ED, "Divulga o detalhamento das quantidades e as demais informações necessárias para montar a proposta, mesmo com o orçamento em sigilo.", "situacao", f"{EL}, com orçamento estimado sigiloso")
x("13", "§ 3º", ED, "Traz o valor estimado ou o valor de referência para aplicar o desconto.", "modalidade", "concorrência ou pregão eletrônico por maior desconto")
x("17", "caput", ED, "Diz como enviar por meio eletrônico a impugnação ou o pedido de esclarecimento.", **E)
x("23", "caput", ED, "Define o modo de disputa: aberto, aberto e fechado, ou fechado e aberto.", **E)
x("23", "§ 1º", ED, "Prevê o intervalo mínimo entre os lances, em valor ou em percentual.", **E)
x("30", "§ 1º", ED, "Prevê a análise da proposta por amostra, exame de conformidade ou prova de conceito.", "situacao", f"{EL}, quando o órgão vai pedir amostra, exame de conformidade ou prova de conceito")
x("30", "§ 2º", ED, "Dá pelo menos 2 horas, prorrogáveis por igual período, para enviar a proposta ajustada ao último lance.", **E)
x("37", "§ 1º", ED, "Prevê que o registro cadastral ou o SICAF pode substituir os documentos de habilitação.", "situacao", f"{EL}, quando o órgão aceita o registro cadastral ou o SICAF no lugar dos documentos")
x("40", "§ 5º", ED, "Define o prazo, de pelo menos 2 horas, para enviar pelo sistema os documentos de habilitação.", **E)
x("41", "caput", ED, "Define o prazo e a forma para apresentar os documentos de habilitação.", **E)
x("44", "§ 1º", ED, "Diz a forma de apresentar as razões do recurso.", **E)
x("49", "caput", ED, "Define o prazo para assinar o contrato ou a ata, ou para retirar o instrumento equivalente.", **E)

# ---- 1365/2024, leilao de bens moveis
x = novo(1365, 2024)
LE = "leilão eletrônico de bens móveis inservíveis"
Lz = dict(quando="modalidade", cond=LE)
x("3", "§ 1º, III", ED, "Traz a comissão do leiloeiro oficial.", "modalidade", f"{LE} feito por leiloeiro oficial", cmd="§ 1º")
x("5", "caput", ED, "Traz o maior lance como critério de julgamento.", **Lz)
for i, f in (("I", "Descreve o bem com as características dele."),
             ("II", "Diz o valor da avaliação, o preço mínimo, as condições de pagamento e, se for o caso, a comissão, a caução e a armazenagem."),
             ("III", "Diz onde estão os bens e a data e o horário para os interessados conferirem o estado deles."),
             ("IV", "Diz o site e o período do leilão."), ("V", "Especifica os ônus, gravames ou pendências dos bens."),
             ("VI", "Traz o critério de julgamento pelo maior lance."), ("VII", "Traz o intervalo mínimo entre os lances."),
             ("VIII", "Diz a data, o horário comercial e o endereço eletrônico do leilão.")):
    x("6", i, ED, f, "modalidade", f"{LE}, quando necessário" if i == "VII" else LE, cmd="caput")
x("6", "§ 2º", ED, "Traz o prazo para abrir o leilão e enviar lances, de pelo menos quinze dias úteis da divulgação.", **Lz)
x("22", "parágrafo único", ED, "Indica o formato para o arrematante comprovar o pagamento.", **Lz)
x("24", "caput", CT, "Traz as cláusulas do art. 92 da Lei 14.133.", **Lz)

# ---- 1998/2026, sancoes
x = novo(1998, 2026)
x("7", "§ 1º", CT, "Diz como a multa é calculada, entre 0,5% e 30% do valor do contrato, se o edital não disser.")
for doc in (ED, CT):
    x("7", "§ 3º", doc, "Fixa um valor de referência, com o motivo, para calcular as multas.", "valor", "contrato de valor irrisório ou que não gera custo para a Administração")

# ---- 299/2006, reajuste (redacao do Decreto 1936/2020)
x = novo(299, 2006)
RJ = "contratos que comportam reajuste"
x("1", "caput", CT, "Usa o IPCA como índice de reajuste.", "situacao", RJ)
x("1", "parágrafo único", CT, "Aplica o índice só depois de 12 meses de vigência ou do último ajuste.", "situacao", RJ)
x("2", "caput", CT, "Diz, na cláusula de reajuste, que o IPCA pode ser trocado na renovação por índice mais vantajoso para o Município.", "situacao", RJ)
DECRETOS = D
