# Exigencias novas (19/12/2026, "11- Sim"): requisicao, aviso de dispensa, as duas atas e o que a norma exige do fornecedor.
ED = "edital"
RQ, AV, ARP, AS = "requisicao", "aviso_de_dispensa", "ata_de_registro_de_precos", "ata_da_sessao"
N = []
def novo(numero, ano):
    def x(art, disp, doc, frase, quando="sempre", cond=None, conf="texto", cmd=None, compl=None):
        N.append(dict(numero=numero, ano=ano, artigo=art, dispositivo=disp, documento=doc, exigencia=frase,
                      quando_se_aplica=quando, condicao=cond, conferencia=conf, _cmd=cmd, _compl=compl))
    return x

# ======== requisicao
x = novo(361, 2021)
for c, f in (("mapa", "Segue junto com o mapa de apuração da pesquisa de preços."),
             ("termo", "Segue junto com o termo de referência simplificado ou completo, ou com o projeto básico."),
             ("previsao", "Segue junto com a previsão de recursos para um exercício ou para mais de um."),
             ("checklist", "Segue junto com o checklist.")):
    x("2", "caput", RQ, f, compl=c)
x("2", "parágrafo único", RQ, "Vai à CCOAF preenchida por completo e assinada.")
x("3", "caput", RQ, "Segue uma lei de licitações só, sem misturar a Lei 14.133 com a Lei 8.666.")
x("1", "§ 2º", RQ, "É gerada e emitida no Sigma.", "situacao", "o órgão não tem software próprio de requisição (art. 1º, § 3º)", conf="pessoa")
x = novo(973, 2023)
x("12", "VII", RQ, "Traz a previsão dos recursos orçamentários, com as rubricas, pela declaração de disponibilidade orçamentária e financeira.",
  "situacao", "concorrência ou pregão eletrônico fora do registro de preços, com a requisição no papel da Solicitação de Compras", cmd="caput")
x = novo(2056, 2026)
PA = "passagens aéreas"
x("2", "I", RQ, "Segue o modelo do Formulário de Requisição do Anexo I do decreto.", "objeto", PA, cmd="caput")
x("2", "II", RQ, "Traz a assinatura da autoridade máxima do órgão que pede.", "objeto", PA, cmd="caput")
x("2", "§ 2º", RQ, "Traz a assinatura do Chefe do Poder Executivo.", "objeto", "passagens aéreas internacionais")
x("2", "§ 3º", RQ, "É enviada com pelo menos 20 dias de antecedência, ou traz a justificativa e a autorização da exceção.", "objeto", PA)

# ======== aviso de dispensa
x = novo(875, 2023)
DV = dict(quando="valor", cond="dispensa em razão do valor (art. 75, I e II, da Lei 14.133)")
for i, f in (("I", "Especifica o objeto."),
             ("II", "Traz as quantidades e o preço estimado de cada item, na unidade de fornecimento."),
             ("III", "Diz o local e o prazo de entrega do bem, de prestação do serviço ou de realização da obra."),
             ("IV", "Diz o intervalo mínimo entre os lances, que vale para os lances intermediários e para o que cobre a melhor oferta."),
             ("V", "Diz como se aplicam a Lei Complementar 123 e a Lei Complementar Municipal 192."),
             ("VI", "Traz as condições da contratação e as sanções pela inexecução total ou parcial."),
             ("VII", "Diz a data, o horário e o endereço eletrônico do procedimento.")):
    x("5", i, AV, f, cmd="caput", **DV)
x("6", "I, a", AV, "Especifica o objeto pretendido.", cmd="I", compl="objeto", **DV)
x("6", "I, a", AV, "Manifesta o interesse da Administração em receber propostas adicionais.", cmd="I", compl="propostas-adicionais", **DV)
x("6", "I, a", AV, "Fica publicado no site oficial da Prefeitura por pelo menos 3 dias úteis.", cmd="I", compl="prazo", conf="pessoa", **DV)
x("6", "II", AV, "Marca o envio das propostas em dias úteis, das 8 às 16 horas, no horário de Brasília.", cmd="caput", **DV)
x("9", "caput", AV, "Pede do interessado a declaração de que não há fato que o impeça de licitar ou contratar com a Administração.",
  compl="fornecedor-impeditivo", **DV)
x("9", "caput", AV, "Pede do interessado a declaração de que conhece e aceita o decreto, as normas complementares e as condições gerais da contratação.",
  compl="fornecedor-aceitacao", **DV)
x = novo(846, 2023)
RD = dict(quando="situacao", cond="registro de preços por contratação direta")
x("20", "caput", AV, "Define o prazo e as condições para o fornecedor assinar a ata de registro de preços.", **RD)
x("36", "caput", AV, "Define a vigência dos contratos que saem da ata.", **RD)

# ======== ata de registro de precos
for numero, ano, art, disp in ((14133, 2021, "6", "XLVI"), (846, 2023, "3", "II")):
    x = novo(numero, ano)
    for c, f in (("objeto", "Registra o objeto."), ("precos", "Registra os preços."), ("fornecedores", "Registra os fornecedores."),
                 ("orgaos", "Registra os órgãos participantes."), ("condicoes", "Registra as condições a serem praticadas.")):
        x(art, disp, ARP, f, compl=c)
CR = dict(quando="situacao", cond="há licitante que aceitou cotar o preço do vencedor ou que manteve a proposta original")
x = novo(14133, 2021)
x("82", "§ 5º, VI", ARP, "Inclui quem aceitou cotar o preço do vencedor, na ordem de classificação, e quem manteve a proposta original.", cmd="§ 5º", **CR)
x("84", "caput", ARP, "Traz a vigência de 1 ano, prorrogável por igual período se o preço continuar vantajoso.")
x = novo(846, 2023)
x("19", "I", ARP, "Registra os preços e as quantidades do adjudicatário.", cmd="caput")
x("19", "II", ARP, "Traz em anexo o cadastro de reserva, com quem aceitou cotar o preço do vencedor e quem manteve a proposta original.", cmd="caput", **CR)
x("20", "§ 2º", ARP, "É assinada pela plataforma gov.br.")
x("23", "caput", ARP, "Traz a vigência de 1 ano a partir do primeiro dia útil depois da divulgação no PNCP e no Diário Oficial de Contagem, prorrogável se o preço continuar vantajoso.")

# ======== ata da sessao
x = novo(973, 2023)
EL = "concorrência ou pregão eletrônico por menor preço ou maior desconto"
for i, f, cond in (("a", "Registra os licitantes participantes.", None), ("b", "Registra as propostas apresentadas.", None),
                   ("c", "Registra os avisos, os esclarecimentos e as impugnações.", None),
                   ("d", "Registra os lances, na ordem de classificação.", None),
                   ("e", "Registra a suspensão e o reinício da sessão.", "a sessão foi suspensa"),
                   ("f", "Registra a aceitabilidade da proposta de preço.", None), ("g", "Registra a habilitação.", None),
                   ("h", "Registra a decisão sobre o saneamento de erros ou falhas na proposta ou nos documentos.", "houve saneamento de erro ou falha"),
                   ("i", "Registra os recursos, as análises e as decisões.", "houve recurso"),
                   ("j", "Registra o resultado da licitação.", None)):
    x("11", f"VII, {i}", AS, f, *(("modalidade", EL) if cond is None else ("situacao", f"{EL}, quando {cond}")), cmd="VII")
x("31", "§ 3º", AS, "Registra o resultado da negociação com o primeiro colocado.", "situacao", f"{EL}, quando houve negociação")
x("46", "caput", AS, "Registra a decisão fundamentada que sanou erro ou falha nos documentos de habilitação.", "situacao",
  f"{EL}, quando a comissão sanou erro ou falha nos documentos de habilitação")
x("47", "caput", AS, "Registra a suspensão da sessão para diligência.", "situacao", f"{EL}, quando a sessão foi suspensa para diligência")
x = novo(14133, 2021)
x("17", "§ 2º", AS, "Registra a sessão pública da licitação presencial.", "modalidade", "licitação na forma presencial")
x = novo(1365, 2024)
x("18", "§ 2º", AS, "Registra o resultado da negociação com o primeiro colocado.", "situacao", "leilão eletrônico de bens móveis inservíveis, quando houve negociação")

# ======== o que a norma exige do fornecedor sem dizer que vai no edital (guardado como exigencia do edital)
F = "fornecedor"
x = novo(14133, 2021)
x("63", "IV", ED, "Exige do licitante a declaração de que cumpre a reserva de cargos para pessoa com deficiência e para reabilitado da Previdência Social.",
  cmd="caput", compl=F)
for i, f, k in (("I", "Pede a inscrição no CPF ou no CNPJ.", {}),
                ("II", "Pede a inscrição no cadastro de contribuintes estadual ou municipal do domicílio ou da sede, compatível com o objeto.",
                 dict(quando="situacao", cond="há cadastro de contribuintes estadual ou municipal no domicílio ou na sede do licitante")),
                ("III", "Pede a prova de regularidade com a Fazenda federal, estadual ou municipal do domicílio ou da sede.", {}),
                ("IV", "Pede a prova de regularidade com a Seguridade Social e com o FGTS.", {}),
                ("V", "Pede a prova de regularidade perante a Justiça do Trabalho.", {}),
                ("VI", "Pede a prova de que o licitante cumpre o inciso XXXIII do art. 7º da Constituição, sobre o trabalho de menores.", {})):
    x("68", i, ED, f, cmd="caput", compl=F, **k)
OI = "obras e serviços de engenharia em contratação integrada ou semi-integrada"
x("23", "§ 6º", ED, "Exige que o orçamento da proposta tenha pelo menos o detalhamento do orçamento sintético da Administração.", "objeto", OI, compl=F)
x("59", "§ 5º", ED, "Exige garantia adicional do vencedor cuja proposta fique abaixo de 85% do valor orçado, igual à diferença entre os dois.",
  "objeto", "obras e serviços de engenharia", compl=F)
x("56", "§ 5º", ED, "Exige que o vencedor reapresente, por meio eletrônico, as planilhas de quantidades, custos unitários, BDI e encargos ajustadas ao valor final.",
  "objeto", "obras e serviços de engenharia", compl=F)
CS = dict(quando="situacao", cond="a licitação admite consórcio")
x("15", "I", ED, "Pede do consórcio o compromisso de constituição, assinado pelos consorciados.", cmd="caput", compl=F, **CS)
x("15", "II", ED, "Pede a indicação da empresa líder do consórcio.", cmd="caput", compl=F, **CS)
x("15", "§ 3º", ED, "Obriga o vencedor em consórcio a constituir e registrar o consórcio antes de assinar o contrato.", compl=F, **CS)
x("16", "II", ED, "Pede da cooperativa o demonstrativo de atuação em regime cooperado, com a divisão de receitas e despesas entre os cooperados.",
  "situacao", "cooperativa participa da licitação", cmd="caput", compl=F)
RE = dict(quando="modalidade", cond="julgamento por maior retorno econômico")
x("39", "§ 1º, I, a", ED, "Pede na proposta de trabalho as obras, os serviços ou os bens, com os prazos de cada um.", cmd="§ 1º, I", compl=F, **RE)
x("39", "§ 1º, I, b", ED, "Pede na proposta de trabalho a economia estimada, em unidade de medida e em dinheiro.", cmd="§ 1º, I", compl=F, **RE)
x("39", "§ 1º, II", ED, "Pede a proposta de preço como percentual da economia estimada para o período, em dinheiro.", cmd="§ 1º", compl=F, **RE)
x("67", "§ 7º", ED, "Pede da empresa estrangeira, na assinatura do contrato, o pedido de registro na entidade profissional no Brasil.",
  "situacao", "empresa estrangeira e exigência de registro na entidade profissional", compl=F)
x("67", "§ 11", ED, "Pede a cópia do instrumento de constituição do consórcio junto do atestado que não traz o percentual do consorciado.",
  "situacao", "atestado emitido para consórcio sem a atividade de cada consorciado", compl=F)
x("70", "parágrafo único", ED, "Pede da empresa estrangeira que não funciona no País documentos equivalentes aos de habilitação.",
  "situacao", "empresa estrangeira que não funciona no País", compl=F)
x = novo(973, 2023)
x("19", "§ 2º", ED, "Exige do licitante a declaração de que cumpre os requisitos de habilitação.", "modalidade", EL, compl=F + "-habilitacao")
x("19", "§ 2º", ED, "Exige do licitante a declaração de que a proposta atende às exigências do edital.", "modalidade", EL, compl=F + "-proposta")
x("32", "caput", ED, "Exige que a planilha de quantidades, custos unitários, BDI e encargos venha pelo sistema, ajustada à proposta vencedora.",
  "situacao", f"{EL}, quando o procedimento exige essa planilha", compl=F)
ES = dict(quando="situacao", cond=f"{EL}, com empresa estrangeira que não funciona no País")
x("38", "caput", ED, "Pede da empresa estrangeira documentos equivalentes aos de habilitação, apresentados primeiro em tradução livre.", compl=F, **ES)
x("38", "parágrafo único", ED, "Exige da estrangeira vencedora, para assinar o contrato ou a ata, a tradução juramentada e o apostilamento ou a consularização.",
  compl=F, **ES)
x = novo(902, 2023)
x("10", "parágrafo único", ED, "Exige que o orçamento da proposta tenha pelo menos o detalhamento do orçamento sintético da Administração.", "objeto", OI, compl=F)
x = novo(855, 2023)
MF = dict(quando="modalidade", cond="credenciamento em mercados fluidos")
for c, f in (("pedido", "Exige o pedido de credenciamento junto da documentação de habilitação."),
             ("ficha", "Pede a ficha cadastral junto da documentação de habilitação."),
             ("menor", "Pede a declaração de que o interessado não contrata menor de idade, salvo como aprendiz.")):
    x("41", "caput", ED, f, compl=f"{F}-{c}", **MF)
x = novo(1365, 2024)
LE = dict(quando="modalidade", cond="leilão eletrônico de bens móveis inservíveis")
for i, f in (("I", "Pede do licitante a declaração de que não há fato que o impeça de licitar ou contratar com a Administração."),
             ("II", "Pede do licitante a declaração de que conhece e aceita as regras e as condições gerais do edital."),
             ("III", "Pede do licitante a declaração de que responde pelas transações feitas no sistema.")):
    x("8", f"§ 1º, {i}", ED, f, cmd="§ 1º", compl=F, **LE)
x("24", "parágrafo único", ED, "Exige do arrematante pessoa jurídica, antes do contrato, a prova de regularidade com a seguridade social no sistema.", compl=F, **LE)
NOVAS = N
