"""O texto que se repete em cada formato (pasta formatos/), com os erros do original corrigidos.

Correções feitas: "14.1333" virou 14.133, "14.133/ 2021" virou 14.133/2021, o ponto e vírgula virou ponto, e a
frase que só serve a outra compra saiu. Onde o original tinha um pedaço que muda, entrou a palavra que serve a todas.
"""

SAUDE_PROPOSTA = [
    'A proposta comercial deverá conter minimamente as seguintes informações:',
    ('lista', ['Descrição completa do objeto e de cada item.',
               'Valor unitário dos itens e valor total para todo o período, incluídas as despesas tais como impostos, fretes, seguros, encargos sociais e fiscais e quaisquer outras que incidirem sobre o objeto.',
               'Validade da proposta, conforme o edital ou o aviso.']),
    'Todos os preços ofertados deverão ser apresentados em moeda corrente nacional.',
    'Caso a proposta e os documentos que a acompanham sejam assinados por mandatário, deverão ser encaminhadas também a procuração e a cópia da carteira de identidade do mandatário subscritor.',
    'Serão desclassificadas, de acordo com o artigo 59 da Lei Federal nº 14.133/2021, as propostas que:',
    ('lista', ['Não obedecerem às especificações técnicas pormenorizadas no instrumento convocatório.',
               'Apresentarem preços inexequíveis ou permanecerem acima do orçamento estimado para a contratação.',
               'Não tiverem sua exequibilidade demonstrada, quando exigido pela Administração.',
               'Apresentarem desconformidade com quaisquer outras exigências do instrumento convocatório, desde que insanável.'])]
SAUDE_FICHA = 'Os fornecedores deverão enviar, junto com a proposta comercial, ficha técnica, folder ou prospecto que identifique o produto ofertado e as suas características, tais como modelo, tipo, fabricante e procedência, sob pena de não aceitação da proposta.'

SAUDE_GESTAO = [
    'O contrato deverá ser executado fielmente pelas partes, de acordo com as cláusulas avençadas e com as especificações deste Termo de Referência, e cada parte responderá pelas consequências de sua inexecução total ou parcial, conforme o artigo 115 da Lei Federal nº 14.133/2021.',
    'A execução do contrato deverá ser acompanhada e fiscalizada pelo gestor e pelo fiscal do contrato, devendo a atuação deles estar pautada no Decreto Municipal nº 847/2023, em especial nos artigos 20 a 23.',
    'Em caso de eventual irregularidade, inexecução ou desconformidade na execução do contrato, o fiscal do contrato dará ciência ao contratado, por escrito, para adoção das providências necessárias para sanar as falhas apontadas, determinando prazo para a correção.',
    'O fiscal do contrato anotará em registro próprio todas as ocorrências relacionadas à execução do contrato, determinando o que for necessário para a regularização das faltas ou dos defeitos observados, de acordo com o art. 117, § 1º, da Lei Federal nº 14.133/2021.',
    'Caberão ao gestor do contrato os controles administrativos e financeiros necessários ao pleno cumprimento do contrato.',
    'O fiscal do contrato informará a seus superiores e ao gestor do contrato, em tempo hábil para a adoção das medidas convenientes, a situação que demandar decisão ou providência que ultrapasse sua competência, conforme o art. 117, § 2º, da Lei Federal nº 14.133/2021.',
    'A fiscalização de que trata esta cláusula não exclui nem reduz a responsabilidade do contratado por quaisquer irregularidades, inexecuções ou desconformidades havidas na execução do objeto, aí incluídas imperfeições de natureza técnica ou aquelas provenientes de vício redibitório, como tal definido pela lei civil.',
    'O contratante reserva-se o direito de rejeitar, no todo ou em parte, o objeto da contratação, caso ele se afaste das especificações deste termo de referência, do instrumento convocatório e de seus anexos e da proposta comercial do contratado.',
    'Constatado o descumprimento total ou parcial do contrato, deverão ser observadas as disposições dos artigos 155 a 163 da Lei Federal nº 14.133/2021, a fim de apurar a responsabilidade do contratado e eventualmente aplicar sanções.',
    'As comunicações entre o órgão e o contratado devem ser realizadas por escrito sempre que o ato exigir tal formalidade, admitindo-se o uso de mensagem eletrônica para esse fim.']

SAUDE_PAGAMENTO = [
    'O pagamento será efetuado em até 30 (trinta) dias corridos após a apresentação dos documentos fiscais devidos, condicionado à conferência e ao atesto por servidores responsáveis, por crédito em conta bancária, a ser indicada pela contratada no documento fiscal ({{sug:pagamento}}).',
    'A nota fiscal será analisada e conferida. Caso haja alguma pendência ou irregularidade, como cobrança indevida, ela será contestada, e será solicitado à contratada o saneamento da pendência ou irregularidade.',
    'Nesta hipótese, o prazo para pagamento iniciar-se-á após a regularização da situação, não acarretando qualquer ônus para o contratante.',
    'Deverá constar na nota fiscal o número do contrato ou da nota de empenho, o nome e o número do banco e o número da agência e da conta corrente da contratada.',
    'A contratada deverá destacar na nota fiscal as retenções tributárias, conforme a legislação pertinente, e a contratante, quando a legislação assim exigir, efetuará o recolhimento de tributos, contribuições sociais e fiscais.',
    'Para efeito de recebimento da nota fiscal, a contratada deverá apresentar certidão negativa de débito dos órgãos competentes, relativas ao INSS, ao FGTS e à Justiça do Trabalho.',
    'Não haverá, em nenhuma hipótese, pagamento antecipado.',
    'No caso de eventual atraso de pagamento, desde que o contratado não tenha concorrido, de alguma forma, para tanto, incidirá correção monetária segundo o índice oficial utilizado pelo Município de Contagem/MG, entre a data do adimplemento das obrigações e a do efetivo pagamento.']

SAUDE_VEDACOES = ['São expressamente vedadas à contratada:',
                  ('lista', ['A contratação de servidor pertencente ao quadro de pessoal do contratante, durante a vigência do contrato.',
                             'A subcontratação total ou parcial do objeto a que se refere este termo de referência.',
                             'A veiculação de publicidade acerca do objeto deste Termo de Referência, salvo se houver prévia autorização do contratante.'])]

SAUDE_CONTRATANTE = [
    'Efetuar o pagamento após conferência, aceitação e aprovação da nota fiscal pelo fiscal e pelo gestor do contrato, nas condições estabelecidas neste Termo de Referência.',
    'Exercer a fiscalização do contrato à luz do disposto no Decreto Municipal nº 847/2023, artigos 20 a 23.',
    'Exigir da contratada a execução do objeto deste Termo de Referência nas idênticas condições assumidas quando da celebração do contrato.',
    'Notificar a contratada, por escrito, da ocorrência de imperfeições, falhas ou irregularidades constatadas na execução do objeto, fixando prazo para correção, sob pena de lhe serem aplicadas as sanções previstas.',
    'Permitir o acesso de empregados e preposto da contratada ao local, desde que devidamente uniformizados e identificados.',
    'Prestar informações e esclarecimentos, quando solicitado pela contratada.',
    'Rejeitar, no todo ou em parte, o objeto entregue em desacordo com as condições contratuais, exigindo imediatas providências corretivas.']

SAUDE_CONTRATADA = [
    'Arcar com todos os custos e encargos fiscais e comerciais que incidam ou venham a incidir, direta e indiretamente, sobre o objeto deste Termo de Referência.',
    'Assumir inteira responsabilidade técnica e administrativa sobre o objeto, não podendo transferir a terceiros a responsabilidade por problemas de execução.',
    'Atender, prontamente, quaisquer solicitações e exigências do contratante, inerentes à execução do objeto.',
    'Comparecer, sempre que convocada, no prazo de 48h (quarenta e oito horas), para tratar de assuntos relativos à execução do objeto.',
    'Comunicar, por escrito, toda e qualquer irregularidade, dano ou circunstância que dificulte ou prejudique a execução do objeto, prestando os esclarecimentos necessários.',
    'Cumprir o disposto no artigo 7º, inciso XXXIII, da Constituição da República, que proíbe o trabalho noturno, perigoso ou insalubre a menores de 18 (dezoito) anos e qualquer trabalho a menores de 16 (dezesseis) anos, salvo na condição de aprendiz, a partir de 14 (quatorze) anos.',
    'Emitir nota fiscal do objeto efetivamente entregue, na forma prevista na legislação vigente, apresentando-a ao contratante para conferência, atesto e programação de pagamento.',
    'Eximir o contratante de eventuais responsabilidades, solidárias ou subsidiárias, pelas obrigações ou encargos trabalhistas devidos pela contratada.',
    'Fornecer, quando solicitado e no prazo máximo de 5 (cinco) dias úteis, informações e documentos pertinentes à execução do objeto e ao pagamento dos encargos dela.',
    'Manter, durante a execução do objeto, todas as condições de habilitação e qualificação exigidas neste Termo de Referência.',
    'Manter sigilo, sob pena de responsabilidade civil, penal e administrativa, sobre todo e qualquer assunto de interesse do contratante ou de terceiros de que tomar conhecimento em razão da execução do objeto.',
    'Reparar, corrigir ou substituir, às suas expensas, no todo ou em parte, no prazo máximo de até 5 (cinco) dias úteis, o objeto em que se verificarem vícios, defeitos ou incorreções, ou que não atenda à descrição deste Termo de Referência.',
    'Responsabilizar-se pelos danos causados diretamente ao contratante ou a terceiros, decorrentes de culpa ou dolo, na execução do objeto.',
    'Zelar para que não haja qualquer distinção por motivo de crença, etnia, sexo, cor, trabalho ou convicção política durante a execução do objeto.']

SAUDE_SANCOES = [
    'O contratado que cometer qualquer das infrações previstas no artigo 155 da Lei Federal nº 14.133/2021 ficará sujeito, sem prejuízo da responsabilidade civil e criminal, às sanções dispostas no seu artigo 156, observado ainda, quando couber, o disposto nos artigos 157 a 163 da mesma Lei.',
    'A aplicação das penalidades previstas no art. 156, incisos III e IV, da Lei Federal nº 14.133/2021 realizar-se-á em processo administrativo que assegurará o contraditório e a ampla defesa ao contratado.',
    'A autoridade competente, na aplicação das sanções, levará em consideração a natureza e a gravidade da conduta do infrator, as peculiaridades do caso concreto, as circunstâncias agravantes ou atenuantes, bem como o dano causado à Administração, observado o princípio da proporcionalidade.',
    'A aplicação de sanções administrativas não reduz nem isenta a obrigação do contratado de indenizar integralmente eventuais danos causados à Administração ou a terceiros.']

TRANSCON_PROPOSTA = [
    'A proposta comercial deverá ser inserida no sistema eletrônico, em campo próprio, e conter minimamente as seguintes informações:',
    ('lista', ['Descrição completa e detalhada do objeto e dos seus itens individualizados.',
               'Valor unitário dos itens e valor total para todo o período, incluídas as despesas tais como impostos, fretes, seguros, encargos sociais e fiscais e quaisquer outras que incidirem sobre o objeto.',
               'Validade da proposta de 60 (sessenta) dias contados da data de abertura da sessão pública estabelecida no preâmbulo do instrumento convocatório.']),
    'Todos os preços ofertados deverão ser apresentados em moeda corrente nacional, em algarismos com duas casas decimais após a vírgula.',
    'Serão desclassificadas, de acordo com o art. 59 da Lei nº 14.133/2021, as propostas que:'] + SAUDE_PROPOSTA[-1:]
TRANSCON_GESTAO = [
    SAUDE_GESTAO[0].replace('com as especificações deste Termo de Referência', 'as normas da Lei nº 14.133/2021').replace('o artigo 115 da Lei Federal nº 14.133/2021', 'o art. 115 da Lei nº 14.133/2021'),
    'A execução do contrato deverá ser acompanhada e fiscalizada por 1 (um) ou mais gestores e fiscais do contrato, representantes da Administração especialmente designados, ou pelos respectivos substitutos, conforme o art. 117 da Lei nº 14.133/2021 e o Decreto Municipal nº 847/2023.'] + SAUDE_GESTAO[2:]
TRANSCON_PAGAMENTO = [
    'O setor competente deverá verificar se a nota fiscal apresentada expressa os elementos necessários e essenciais do documento, tais como os dados do contrato e do órgão contratante, o período de execução, o valor a pagar e as retenções tributárias.',
    'Havendo erro na apresentação da nota fiscal, ou circunstância que impeça a liquidação da despesa, esta ficará sobrestada até que o Contratado providencie as medidas saneadoras, reiniciando-se o prazo após a comprovação da regularização da situação, sem ônus ao Contratante.',
    'A nota fiscal deverá ser acompanhada da comprovação da regularidade fiscal disposta no art. 68 da Lei nº 14.133/2021.',
    'O pagamento será efetuado através do sistema da TransCon, por meio de ordem bancária, no prazo de até 30 (trinta) dias corridos, contados da data final do período de adimplemento a que se referir, com base nos documentos fiscais devidamente conferidos e aprovados pelo Contratante ({{sug:pagamento}}).',
    'No caso de atraso pelo Contratante, por culpa exclusiva da Administração, os valores devidos ao Contratado serão atualizados monetariamente entre o termo final do prazo de pagamento e a data de sua efetiva realização.',
    'Quando do pagamento, será efetuada a retenção tributária prevista na legislação aplicável.',
    'O Contratado regularmente optante pelo Simples Nacional, nos termos da Lei Complementar nº 123/2006, não sofrerá a retenção tributária quanto aos impostos e contribuições abrangidos por aquele regime, desde que comprove essa condição por documento oficial.']
TRANSCON_CONTRATANTE = [
    'Exigir o cumprimento de todas as obrigações assumidas pelo Contratado, de acordo com o contrato e seus anexos.',
    'Notificar o Contratado, por escrito, sobre vícios, defeitos ou incorreções verificados no objeto, para que seja por ele substituído, reparado ou corrigido, no total ou em parte, às suas expensas.',
    'Acompanhar e fiscalizar a execução do contrato e atestar nas notas fiscais a efetiva execução do objeto.',
    'Rejeitar, no todo ou em parte, o que for entregue em desacordo com este Termo de Referência ou com a proposta comercial do Contratado.',
    'Comunicar o Contratado para emissão de nota fiscal pertinente à parcela incontroversa da execução do objeto, quando houver controvérsia, conforme o art. 143 da Lei nº 14.133/2021.',
    'Efetuar o pagamento ao Contratado no prazo, na forma e nas condições estabelecidos no presente instrumento.',
    'Prestar as informações e os esclarecimentos que venham a ser solicitados pelo Contratado.',
    'Aplicar ao Contratado as sanções legais e regulamentares.']
TRANSCON_CONTRATADO = [
    'Indicar preposto para representá-lo durante toda a execução do contrato.',
    'Executar o objeto em perfeitas condições, conforme especificações, prazo e local constantes deste Termo de Referência, acompanhado da respectiva nota fiscal.',
    'Comunicar ao Contratante, no prazo máximo de 24 (vinte e quatro) horas antes da data da entrega ou do serviço, os motivos que impossibilitem o cumprimento do prazo previsto, com a devida comprovação.',
    'Atender às determinações regulares emitidas pelo fiscal ou gestor do contrato ou autoridade superior e prestar todo esclarecimento ou informação por eles solicitados.',
    'Substituir, reparar ou corrigir, às suas expensas, no prazo fixado neste Termo de Referência, o objeto com avarias ou defeitos.',
    'Responsabilizar-se pelos vícios e danos decorrentes da execução do objeto, bem como por todo e qualquer dano causado à Administração ou a terceiros.',
    'Manter, durante toda a execução do objeto, todas as condições de habilitação e qualificação exigidas na contratação.',
    'Responsabilizar-se pelo cumprimento de todas as obrigações trabalhistas, previdenciárias, fiscais e comerciais, cuja inadimplência não transfere a responsabilidade ao Contratante.',
    'Paralisar, por determinação do Contratante, qualquer atividade que não esteja sendo executada de acordo com a boa técnica ou que coloque em risco a segurança de pessoas ou bens de terceiros.',
    'Cumprir, durante todo o período de execução do contrato, a reserva de cargos prevista em lei para pessoa com deficiência, para reabilitado da Previdência Social ou para aprendiz, conforme o art. 116 da Lei nº 14.133/2021.',
    'Guardar sigilo sobre todas as informações obtidas em decorrência do cumprimento do contrato.',
    'Não permitir a utilização de qualquer trabalho do menor de dezesseis anos, exceto na condição de aprendiz para os maiores de quatorze anos, nem do menor de dezoito anos em trabalho noturno, perigoso ou insalubre.']
TRANSCON_SANCOES = [
    'Comete infração administrativa o fornecedor que cometer quaisquer das infrações previstas no art. 155 da Lei nº 14.133/2021, quais sejam:',
    ('lista', ['Dar causa à inexecução parcial do contrato.',
               'Dar causa à inexecução parcial do contrato que cause grave dano à Administração, ao funcionamento dos serviços públicos ou ao interesse coletivo.',
               'Dar causa à inexecução total do contrato.', 'Deixar de entregar a documentação exigida para o certame.',
               'Não manter a proposta, salvo em decorrência de fato superveniente devidamente justificado.',
               'Não celebrar o contrato ou não entregar a documentação exigida para a contratação, quando convocado dentro do prazo de validade de sua proposta.',
               'Ensejar o retardamento da execução ou da entrega do objeto sem motivo justificado.',
               'Apresentar declaração ou documentação falsa.', 'Fraudar a contratação ou praticar ato fraudulento na execução do contrato.',
               'Comportar-se de modo inidôneo ou cometer fraude de qualquer natureza.', 'Praticar atos ilícitos com vistas a frustrar os objetivos do certame.',
               'Praticar ato lesivo previsto no art. 5º da Lei nº 12.846/2013.']),
    'O fornecedor que cometer qualquer das infrações ficará sujeito, sem prejuízo da responsabilidade civil e criminal, às sanções do art. 156 da Lei nº 14.133/2021: advertência, multa, impedimento de licitar e contratar, pelo prazo máximo de 3 (três) anos, e declaração de inidoneidade, pelo prazo mínimo de 3 (três) anos e máximo de 6 (seis) anos.',
    'Na aplicação das sanções serão considerados a natureza e a gravidade da infração cometida, as peculiaridades do caso concreto, as circunstâncias agravantes ou atenuantes, os danos que dela provierem para a Administração Pública e a implantação ou o aperfeiçoamento de programa de integridade.',
    'A penalidade de multa pode ser aplicada cumulativamente com as demais sanções.',
    'A aplicação de qualquer das penalidades previstas realizar-se-á em processo administrativo que assegurará o contraditório e a ampla defesa ao fornecedor.']
TRANSCON_VEDACOES = [
    'É vedado ao Contratado:',
    ('lista', ['Caucionar ou utilizar o termo de contrato para qualquer operação financeira.',
               'Promover por qualquer meio a cessão de direitos creditórios decorrentes desta contratação, sem prévia anuência do Contratante.',
               'Interromper a execução contratual sob alegação de inadimplemento por parte do Contratante, salvo nos casos previstos em lei.']),
    'A cessão de crédito dependerá de comprovação da regularidade fiscal e trabalhista da cessionária, bem como da certificação de que ela não se encontra impedida de licitar e contratar com o Poder Público.']

OBRAS_HABILITACAO = [
    'Documentação relativa à habilitação jurídica e à regularidade fiscal e trabalhista, discriminada no edital.',
    'Declaração da licitante, através do seu representante legal, de que tem pleno conhecimento do trabalho a ser realizado, das especificações e do grau de complexidade dos serviços.',
    'Não serão aceitos atestados de capacidade técnica emitidos pelo próprio licitante.']
OBRAS_ECONOMICA = [
    'Balanço patrimonial e demonstrações contábeis dos 2 (dois) últimos exercícios sociais (Lei nº 14.133/2021, art. 69, I).',
    'Certidão negativa de falência da sede da pessoa jurídica (Lei nº 14.133/2021, art. 69, II).']
OBRAS_PROPOSTA = [
    'A Proposta de Preço deverá ser legível, sem emendas ou rasuras, em papel timbrado da empresa, com o CNPJ, datada e assinada pelo representante legal da licitante.',
    'Os preços propostos deverão incluir materiais, equipamentos, transporte, seguros em geral, mão de obra, encargos de legislação social, trabalhista e previdenciária, administração, lucro e quaisquer outras despesas incidentes sobre o contrato.',
    'A apresentação da proposta de preços na licitação implica a aceitação de todas as condições estabelecidas e será considerada como evidência de que a proponente examinou completamente este termo de referência e os demais documentos.',
    'As propostas comerciais terão validade de 90 (noventa) dias, a contar da data de abertura das propostas.']
OBRAS_PAGAMENTO = [
    'Serviços não aceitos pela supervisão não serão objeto de medição.',
    'Em nenhuma hipótese poderá haver medições de serviços sem a cobertura de contrato.',
    'As medições serão pagas em prazo não superior a 30 (trinta) dias, contados da data final do período do adimplemento de cada parcela ({{sug:pagamento}}).',
    'Ocorrendo inadimplência do Município de Contagem no cumprimento da obrigação, os valores expressos nas medições serão corrigidos monetariamente até o efetivo pagamento, pela variação diária do IPCA ou por outro índice oficial que vier a substituí-lo.',
    'O pagamento somente será liberado mediante a apresentação, pela contratada, das certidões negativas atualizadas (União, FGTS, Trabalhista, Estadual e Municipal).']
OBRAS_REAJUSTE = [
    'Os reajustes subsequentes somente poderão incidir depois de decorridos novos 12 (doze) meses da data em que a anterior correção produziu seus efeitos.',
    'A empresa interessada deverá requerer, formal e justificadamente, o reajustamento dos preços contratados.']
OBRAS_CONTRATADA = [
    'Cumprir, dentro do prazo contratual, as obrigações assumidas.',
    'Reparar, corrigir, refazer ou substituir, às suas expensas, no total ou em parte, os serviços em que se verificarem vícios, defeitos ou incorreções.',
    'Permitir e facilitar à fiscalização do Município de Contagem a inspeção dos serviços em qualquer dia e horário, devendo prestar todos os esclarecimentos solicitados.',
    'Participar à fiscalização do Município de Contagem a ocorrência de qualquer fato ou condição que possa atrasar ou impedir a conclusão dos serviços, no todo ou em parte, indicando as medidas para corrigir tal situação.',
    'Executar, conforme a melhor técnica, os serviços contratados.',
    'Manter à frente dos trabalhos a equipe técnica indicada em sua proposta ou a que venha a ser aprovada pela Administração.',
    'Cumprir o disposto no art. 7º, inciso XXXIII, da Constituição da República, quanto ao trabalho de menores.',
    'Guardar sigilo sobre os dados e documentos a que tiver acesso.']
OBRAS_CONTRATANTE = [
    'Acompanhar e fiscalizar a execução contratual, recebendo seu objeto, conforme especificações constantes no edital.',
    'Registrar todas as ocorrências relacionadas com a execução do contrato, determinando o que for necessário à regularização das faltas ou defeitos observados.',
    'Pagar a contratada no prazo e nas condições deste termo.',
    'Entregar à contratada os documentos e as informações de que o serviço depende.']
OBRAS_GARANTIA = [
    'A contratada deve apresentar, em uma das modalidades previstas no art. 96, § 1º, da Lei nº 14.133/2021, garantia à execução de 5% (cinco por cento) do valor contratado, com vigência 180 (cento e oitenta) dias superior ao prazo do contrato ({{sug:garantia_de_obras}}).',
    'A garantia deverá acompanhar as modificações do contrato, sempre que ocorrer prorrogação de prazo.']
OBRAS_ALTERACOES = ['O contrato poderá ser alterado na ocorrência de quaisquer das condições previstas no artigo 124 da Lei nº 14.133/2021, desde que justificadamente.']
OBRAS_PENALIDADES = [
    'O atraso injustificado e a inexecução do contrato sujeitam a contratada às sanções do art. 156 da Lei nº 14.133/2021, depois de processo com direito de defesa.',
    'As penalidades são advertência, multa, impedimento de licitar e contratar por prazo não superior a 3 (três) anos e declaração de inidoneidade pelo prazo mínimo de 3 (três) anos e máximo de 6 (seis) anos.',
    'A multa vai de 0,5% (cinco décimos por cento) a 30% (trinta por cento) do valor do contrato (Lei nº 14.133/2021, art. 156, § 3º). O contrato fixa o percentual de cada caso.',
    'As penalidades são independentes entre si, podendo ser aplicadas em conjunto ou separadamente, após a análise do caso, e não eximem a contratada da plena execução do objeto.']
OBRAS_AMBIENTE = [
    'A contratada deverá cumprir os procedimentos de proteção ambiental e observar as normas relativas ao patrimônio artístico e histórico, responsabilizando-se pelos danos causados ao meio ambiente e aos bens tombados, nos termos da legislação pertinente.',
    'A contratada responderá pelos crimes ambientais que praticar nos termos da legislação vigente.']


# ------------------------------------------------------------------ mudança 5: a frase fixa que não cabe no objeto
def saude_contratante(c):
    from mudancas import M
    distancia = 'distância' in ' '.join(i.texto for i in c.e.itens) + c.e.endereco.texto
    return [x for x in SAUDE_CONTRATANTE if not (M >= 5 and distancia and 'uniformizados' in x)]


def saude_contratada(c):
    from mudancas import M
    return [x.replace('no prazo máximo de até 5 (cinco) dias úteis, o objeto', 'no prazo fixado neste Termo de Referência, o objeto') if M >= 5 and c.tipo != 'bem' else x for x in SAUDE_CONTRATADA]
