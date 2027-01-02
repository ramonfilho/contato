"""A lista do que a empresa precisa saber, por tipo de objeto (mudança 1).

Cada linha da lista tem a origem escrita ao lado: um termo publicado de Contagem, com o trecho literal, ou a lei.
O teste tests/test_lista.py procura cada trecho no texto da origem. Nenhuma linha fala de um caso.
Há dois jeitos de linha:
  P (pergunta): o ponto muda de compra para compra. O que o pedido não diz fica aberto, e vira a pergunta de objeto.
  S (sugestão): o termo publicado traz a regra pronta. Ela entra como sugestão, com a origem. O servidor muda se quiser.
A origem de uma sugestão tem de ser mais antiga que a compra. Se não for, a linha não entra.
"""
import collections
import datetime as dt
import re

from leitura import frases, minuscula, ponto, sem_fonte
from mudancas import M

# origem: (nome que vai no documento, data da publicação, onde está o texto)
FONTES = {'lei, produto': ('Lei nº 14.133/2021, art. 40, § 1º, I', (2021, 4, 1), 'lista_da_lei.txt'), 'lei, requisitos': ('Lei nº 14.133/2021, art. 6º, XXIII, "d"', (2021, 4, 1), 'lista_da_lei.txt')}
T_PRODUTO = 'especificação do produto, preferencialmente conforme catálogo eletrônico'
T_REQUISITOS = 'requisitos da contratação'

# rotulo: o nome do lugar aberto. dito: o que mostra que o pedido já trouxe o ponto. se: só vale quando o pedido fala disso
Linha = collections.namedtuple('Linha', 'jeito rotulo texto dito fonte trecho se', defaults=('',))
# mudança 3 da Decisão 382: a regra que está na lei entra no texto com o artigo. A que só está noutro termo entra como sugestão, com a origem
LEI = [
    (r'equipamento de proteção individual', 'A empresa fornece equipamento de proteção individual à equipe, sem custo para ela (CLT, art. 166)'),
    (r'carteira de habilitação', 'O motorista tem carteira de habilitação válida, com o registro de que exerce atividade remunerada (Lei nº 9.503/1997, art. 147, § 5º)'),
    (r'documentação em dia', 'O veículo tem o licenciamento do ano em dia (Lei nº 9.503/1997, art. 130)'),
    (r'registro na Anvisa|registro ou notificação na Anvisa', 'O produto tem registro na Anvisa, ou a dispensa dele (Lei nº 6.360/1976, arts. 12 e 25)'),
    (r'sigilo profissional', 'A empresa guarda o sigilo e protege os dados de saúde de quem é atendido (Lei nº 13.709/2018, arts. 11 e 46)'),
    (r'regularidade fiscal e trabalhista', 'O dono apresenta os documentos de regularidade fiscal e trabalhista (Lei nº 14.133/2021, art. 68)'),
    (r'imóvel é entregue desocupado', 'O dono entrega o imóvel em estado de servir ao uso combinado (Lei nº 8.245/1991, art. 22, I)')]


def da_lei(x):
    return next((t for p, t in LEI if re.search(p, x.texto)), '')


def P(rotulo, pergunta, dito, fonte, trecho, se=''):
    return Linha('pergunta', rotulo, pergunta, dito, fonte, trecho, se)


def S(texto, dito, fonte, trecho, se=''):
    return Linha('sugestao', '', texto, dito, fonte, trecho, se)


EPI = S('A equipe trabalha com uniforme e com equipamento de proteção individual e coletiva', r'proteção individual|\bEPI', 'limpeza de ruas', '')
CNH = S('O motorista tem carteira de habilitação válida na categoria do veículo, com registro de atividade remunerada', r'habilitação|CNH', 'transporte',
        '')
EMBALAGEM = S('A embalagem traz a data de fabricação, a validade, o lote e, no produto estéril, o modo de esterilização', r'embalagem traz', 'perfurocortantes',
              '')
ANVISA = S('O produto tem registro na Anvisa, ou a dispensa dele, e o número vem na proposta', r'anvisa', 'perfurocortantes',
           '')
ARTE = P('desenho da arte, com cores, tamanho e lugar', 'Qual é o desenho da arte ou do letreiro, com as cores, o tamanho e o lugar, e quem entrega o arquivo?',
         r'\barte (?:pronta|anexa|segue)', 'faixas', '', r'letreiro|personaliz|logomarca|logotipo|bras[ãa]o|bordad|estampa|adesivad|gr[áa]fic|impress(?:os|ão)|faixa|banner|carimbo|medalha|trof[ée]u')

BEM, SERVICO, ALUGUEL, IMOVEL = 'bem', 'servico', 'locacao', 'imovel'
# (tipo, em que natureza ele vale, palavras no texto do item, linhas da lista)
TIPOS = [
    ('imóvel alugado', {IMOVEL}, r'im[óo]vel|terreno|galp[ãa]o|\bsalas?\b|andar(?:es)?|pr[ée]dio|loja', [
        P('quem paga água, luz, condomínio e IPTU', 'Quem paga a água, a luz, o condomínio e o IPTU do imóvel?', r'IPTU|condomínio', 'imovel', ''),
        S('O imóvel é entregue desocupado, em condição de uso e sem ônus que impeça o aluguel, depois de vistoria', r'desocupad', 'imovel',
          ''),
        S('O dono apresenta os documentos de regularidade fiscal e trabalhista e de habilitação jurídica', r'regularidade fiscal', 'imovel', '')]),
    ('seguro', {SERVICO, BEM}, r'ap[óo]lice|\bseguro (?:automotivo|de ve|predial|de vida|total)|seguradora', [
        P('lista do que é segurado, com o valor da franquia', 'O que é segurado (lista, com marca, modelo e ano), e qual é a franquia?', r'franquia', 'seguro', ''),
        S('O seguro cobre roubo, furto, incêndio, colisão, dano material e dano causado pela natureza', r'colisão', 'seguro', ''),
        S('O reboque chega em até 3 (três) horas do aviso do acidente', r'reboque|guincho', 'seguro', '')]),
    ('lavanderia', {SERVICO}, r'lavagem de roupa|lavanderia|enxoval', [
        P('peças de enxoval e quantas de cada uma por unidade', 'Quais peças de enxoval a empresa aluga, e quantas de cada uma por unidade?', r'lençol|fronha|camisola', 'lavanderia', '', r'enxoval'),
        P('dias e horários da coleta e da entrega', 'Em que dias e horários é a coleta da roupa suja e a entrega da limpa?', r'segunda|todos os dias|vezes por semana|às \d+h', 'lavanderia',
          ''),
        S('A roupa coletada volta limpa em até 24 (vinte e quatro) horas', r'volta limpa|horas depois da coleta', 'lavanderia', ''),
        S('A peça danificada na lavagem ou perdida pela empresa é trocada em até 7 (sete) dias', r'peça danificada', 'lavanderia', ''),
        S('O veículo passa por limpeza e desinfecção depois de levar roupa suja', r'desinfecção d', 'lavanderia', '')]),
    ('aluguel de veículo', {ALUGUEL}, r've[íi]culo|hatch|\bSUV\b|picape|pick-?up|motocicleta|\bvan\b|[ôo]nibus|caminh|ambul[âa]ncia|veicular|autom[óo]ve', [
        P('ano, motor, câmbio, combustível e número de lugares de cada tipo', 'Quais são o ano, o motor, o câmbio, o combustível e o número de lugares de cada tipo de veículo?', r'câmbio|bicombust|potência', 'locacao de veiculos',
          ''),
        P('adaptação dos veículos, com medidas, material e ventilação', 'Como é a adaptação dos veículos (medidas, material e ventilação da gaiola, da cela ou do compartimento)?', r'ventilação', 'locacao de veiculos',
          '', r'gaiola|cela\b|preso|animal|adaptad|ambul[âa]ncia'),
        S('O seguro é total e cobre acidente, avaria, colisão, incêndio, roubo, fenômeno da natureza e dano a terceiros', r'colisão', 'locacao de veiculos',
          ''),
        S('A quilometragem é livre', r'quilometragem', 'locacao de veiculos', ''),
        S('A empresa lava os veículos toda semana', r'lavagem semanal', 'locacao de veiculos', '', r'lavagem|higieniza'),
        S('O gestor do contrato entrega a arte de identificação do veículo com a ordem de fornecimento', r'plotagem|grafismo', 'locacao de veiculos',
          '', r'guarda|defesa civil|fiscaliza'),
        S('Os veículos são entregues com a documentação em dia', r'documentação', 'locacao de veiculos', '')]),
    ('transporte de pessoas ou de carga', {SERVICO}, r'transporte (?:de (?:servidor|passageir|aluno|pessoa|material|carga)|escolar|adaptado|por aplicativo|sanit)|\bvan\b|[ôo]nibus|motoboy|fretamento|com motorista', [
        P('tipo, número de lugares e idade máxima do veículo', 'Qual é o tipo, o número de lugares e a idade máxima do veículo?', r'anos de (?:uso|fabrica)|idade máxima', 'transporte', ''),
        P('o que o aplicativo precisa ter', 'O que o aplicativo precisa ter (pedido e registro da viagem, acompanhamento do trajeto, relatório)?', r'relatório', 'transporte',
          '', r'aplicativo'),
        S('O preço inclui motorista, combustível, manutenção, limpeza e seguro do veículo', r'o preço inclui', 'transporte', ''),
        CNH,
        S('O veículo que quebrar é trocado na hora por outro igual ou melhor (substituição imediata)', r'veículo que quebrar', 'transporte', '')]),
    ('acompanhamento de notícias', {SERVICO}, r'clipping|recortes? (?:di[áa]rio|de)|monitoramento de (?:m[íi]dia|not)', [
        P('palavras e assuntos que a empresa acompanha', 'Quais palavras e assuntos a empresa acompanha?', r'palavras.chave', 'recortes', ''),
        P('lista das TVs, das rádios, dos jornais e dos sites', 'Quais TVs, rádios, jornais e sites entram na busca?', r'lista d[aeo]s? (?:TV|veículo|jorna)', 'recortes', ''),
        P('formato e horário de cada envio', 'Em que formato e até que hora sai cada envio?', r'formato|até as? \d+h', 'recortes', ''),
        S('A empresa faz relatório periódico do que foi publicado', r'relatório', 'recortes', ''),
        S('A empresa guarda o histórico de tudo o que enviou', r'histórico', 'recortes', '')]),
    ('curso ou palestra', {SERVICO}, r'\bcursos?\b|treinamento|capacita[çc][ãa]o|palestra|congresso|oficina', [
        P('carga horária e conteúdo de cada curso', 'Qual é a carga horária e o conteúdo de cada curso?', r'\d+ ?h(?:oras)?\b', 'palestra', ''),
        S('Quem conclui o curso recebe o certificado', r'recebe[^.]*certificado', 'transporte', '')]),
    ('controle de pragas', {SERVICO}, r'pragas|dedetiza|desinsetiza|desratiza|descupiniza', [
        P('pragas, áreas e número de aplicações', 'Quais pragas, em que áreas e em quantas aplicações?', r'aplicaç(?:ão|ões) (?:por|a cada)', 'lei, requisitos', T_REQUISITOS),
        S('A empresa entrega comprovante de cada serviço feito', r'comprovante', 'pragas', ''),
        S('A empresa tem responsável técnico registrado no conselho dele', r'responsável técnico', 'pragas', ''),
        S('O serviço tem garantia de 90 (noventa) dias depois da última aplicação', r'garantia de', 'pragas', '')]),
    ('manutenção de equipamento', {SERVICO}, r'manuten[çc][ãa]o (?:preventiva|corretiva|predial|e repar|de equip|em equip)|assist[êe]ncia t[ée]cnica|conserto de', [
        P('lista dos equipamentos, com marca, modelo e lugar', 'Quais são os equipamentos, com marca, modelo e lugar de cada um?', r'marca e modelo', 'portas', ''),
        P('quem paga as peças, e até que valor', 'O preço inclui as peças, ou elas são pagas à parte? Até que valor?', r'peças (?:incluídas|por conta|pagas)', 'manutencao', ''),
        S('A empresa atende o chamado em até 24 (vinte e quatro) horas', r'chamado', 'manutencao', ''),
        S('O serviço e as peças têm garantia de pelo menos 90 (noventa) dias', r'garantia de', 'manutencao', ''),
        S('A empresa entrega todo mês o relatório das visitas e dos consertos', r'relatório', 'manutencao', '')]),
    ('posto de trabalho terceirizado', {SERVICO}, r'porteir|vigia|vigil[âa]ncia|recepcionista|dedica[çc][ãa]o exclusiva|m[ãa]o de obra terceirizada|copeir|apoio administrativo', [
        P('número de postos, jornada e escala em cada lugar', 'Quantos postos há em cada lugar, com que jornada e escala?', r'jornada|escala', 'limpeza de parques', ''),
        S('A empresa fornece o uniforme, sem custo para o empregado', r'uniforme', 'limpeza de parques', ''),
        S('A empresa troca na hora o empregado que faltar', r'faltar', 'limpeza de parques', '')]),
    ('coleta e destino de resíduo', {SERVICO}, r'(?:coleta|transporte|destino|destina[çc][ãa]o)[^.]{0,40}(?:lixo|res[íi]duo|lenha|entulho|sucata|materiais)|coleta seletiva|aterro|log[íi]stica reversa', [
        P('lugar de destino do material e comprovante que a empresa entrega', 'Para onde vai o material, e que comprovante do destino a empresa entrega?', r'aterro d|usina', 'limpeza de ruas', ''),
        EPI,
        S('Os veículos da coleta ficam em boas condições de segurança e de limpeza', r'veículo coberto', 'limpeza de ruas', '')]),
    ('jardim e área verde', {SERVICO}, r'jardi[mn]|capina|ro[çc]ada|\bpoda\b|corte de grama|[áa]rea verde|canteiro|paisagis', [
        EPI,
        S('A empresa fornece, opera e conserta as ferramentas do serviço', r'ferramentas do serviço', 'limpeza de ruas', ''),
        S('O entulho e os galhos vão para o lugar que a prefeitura indicar' if M < 3 else 'O resíduo do serviço vai para o lugar que a prefeitura indicar', r'aterro|lugar que a prefeitura', 'limpeza de ruas', '')]),
    ('limpeza e higienização', {SERVICO}, r'limpeza|higieniza[çc][ãa]o|conserva[çc][ãa]o (?:predial|de (?:pr[ée]dio|[áa]rea))|asseio|desinfec', [
        P('o que cada limpeza inclui, na ordem, e o produto usado', 'O que cada limpeza inclui, passo a passo (esvaziar, lavar, desinfetar, encher), e com que produto?', r'esvazi|escova|passo a passo', 'limpeza de parques', ''),
        S('A empresa entrega comprovante de cada serviço feito', r'comprovante|certificado', 'pragas', ''), EPI]),
    ('atendimento e exame de saúde', {SERVICO}, r'per[íi]cia|\bexames?\b|parecer m[ée]dico|consulta m|laborat[óo]rio|an[áa]lises cl[íi]nicas|diagn[óo]stico|fisioterap|cirurg|m[ée]dicos? e hospitalar|reabilita|renal|pr[óo]teses? odonto', [
        P('prazo para entregar o laudo ou o parecer', 'Em quantos dias a empresa entrega o laudo ou o parecer?', r'(?:laudo|parecer)[^.]*\d+ dias', 'exames', ''),
        S('A empresa tem cadastro ativo no Cadastro Nacional de Estabelecimentos de Saúde (CNES)', r'CNES', 'exames', ''),
        S('A empresa guarda o sigilo profissional e protege os dados pessoais de quem é atendido', r'sigilo', 'exames', '')]),
    ('divulgação com som', {SERVICO}, r'carro de som|trio el[ée]trico|sonoriza|som automotivo', [
        P('quem escreve o texto e quem aprova a gravação', 'Quem escreve o texto do anúncio, e quem aprova a gravação antes de ela ir para a rua?', r'texto do anúncio', 'faixas', ''),
        S('O veículo tem a documentação em dia', r'documentação', 'locacao de veiculos', ''), CNH,
        S('A empresa comprova cada serviço com foto, enviada ao gestor do contrato', r'\bfotos?\b', 'faixas', '')]),
    ('impresso ou peça gráfica', {SERVICO, BEM}, r'servi[çc]os? gr[áa]fic|impress(?:os\b|ão de|ões)|carimbo|faixas? (?:informativ|de)|banner|folder|cartaz', [
        ARTE,
        P('papel, tamanho, cores e acabamento de cada peça', 'Qual é o papel, o tamanho, as cores e o acabamento de cada peça?', r'gramatura|\bA[3-6]\b|couch', 'lei, produto', T_PRODUTO),
        S('A impressão sai sem borrão e sem falha, e a peça com defeito é trocada', r'borr', 'faixas', '')]),
    ('serviço técnico e consultoria', {SERVICO}, r'auditoria|consultoria|assessoria|projeto (?:b[áa]sico|executivo)|estudos? t[ée]cnico|plano diretor|gerenciamento (?:de|e) |engenharia consultiva|servi[çc]os t[ée]cnicos (?:especializados|profissionais|de eng)|servi[çc]os? (?:de )?engenharia|controle tecnol[óo]gico|ensaios de|geot[ée]cnic|topogr[áa]fic', [
        P('documentos que a empresa entrega em cada etapa, e em que formato', 'Quais documentos a empresa entrega em cada etapa, e em que formato?', r'relatório|plano de trabalho|pré-projeto|memorial', 'lei, requisitos', T_REQUISITOS),
        S('O responsável técnico só é trocado por outro com a mesma qualificação', r'troca do responsável', 'auditoria', '')]),
    ('evento', {SERVICO}, r'corrida|eventos?\b|apresenta[çc][ãa]o (?:musical|art[íi]stica|gastron)|cantora?\b|festival|\bshow|cenogr[áa]fic|arbitragem|natalin|montagem e desmontagem', [
        P('data, lugar, horário e público do evento', 'Qual é a data, o lugar, o horário e o público esperado do evento?', r'\d{2}/\d{2}/\d{4}[^.]*(?:evento|público)', 'corrida', ''),
        P('estrutura e equipe que a empresa leva', 'Que estrutura e que equipe a empresa leva?', r'palco|tenda', 'corrida', ''),
        S('A empresa entrega as autorizações e os alvarás pelo menos 5 (cinco) dias antes da montagem', r'alvará', 'corrida', '')]),
    ('refeição e lanche', {SERVICO, BEM}, r'lanches?\b|marmit|refei[çc]|coffee|buffet|alimenta[çc][ãa]o (?:escolar|pronta|,)|servi[çc]os? de alimenta', [
        P('o que vem em cada refeição, com o peso', 'O que vem em cada lanche ou refeição, com o peso de cada item?', r'\d+ ?g\b', 'lanches', ''),
        S('Cada refeição vem em embalagem própria para alimento, limpa e fechada', r'embalagem', 'lanches', ''),
        S('A empresa tem alvará sanitário válido', r'alvará', 'lanches', '')]),
    ('programa de computador', {BEM, SERVICO, ALUGUEL}, r'licen[çc]as? (?:sem prazo|d[eo] (?:uso|soft|program)|perp)|software|programas? de computador|\bSaaS\b|sistema (?:inform|de gest|web)|portal web|solu[çc][ãa]o tecnol[óo]gica|em nuvem|suporte t[ée]cnico[^.]{0,80}(?:aplicativo|sistema|programa)|tecnologia da informa[çc][ãa]o', [
        P('número de usuários e funções que o programa precisa ter', 'Quantas pessoas usam o programa, e que funções ele precisa ter?', r'usuários|núcleos', 'lei, produto', T_PRODUTO),
        S('O programa vem na versão mais nova e funciona com o que a prefeitura já usa', r'ou mais nov', 'licencas', ''),
        S('As chaves de ativação são entregues em até 5 (cinco) dias úteis', r'chave|\d+ dias úteis', 'licencas', '')]),
    ('medicamento', {BEM}, r'medicament|rem[ée]dio|anest[ée]sic|\bmg/ml\b|comprimido|ampola', [
        P('princípio ativo, dose e apresentação de cada medicamento', 'Qual é o princípio ativo, a dose e a apresentação (comprimido, ampola, frasco) de cada medicamento?', r'\d+ ?mg|\d+ ?ml', 'lei, produto', T_PRODUTO),
        S('A embalagem traz a quantidade, a procedência, a marca e o fabricante', r'embalagem traz', 'medicamentos', ''),
        S('A empresa tem farmacêutico responsável registrado no conselho dele', r'farmacêutico', 'medicamentos', '')]),
    ('equipamento de saúde', {BEM}, r'equipamentos? (?:m[ée]dic|odonto|hospitalar|de triagem|para (?:o )?(?:servi[çc]o ambul|reabilita))|desfibrilador|eletrocardi[óo]grafo|autoclave|instrumentais|mobili[áa]rios? hospitalar', [
        P('características de cada equipamento e acessórios que vêm com ele', 'Quais são as características de cada equipamento, e que acessórios vêm com ele?', r'acessórios|com cabo', 'lei, produto', T_PRODUTO),
        S('A empresa instala o equipamento e treina quem vai usar, sem custo a mais', r'treina', 'equipamentos medicos', ''), ANVISA]),
    ('insumo de saúde', {BEM}, r'\bsondas?\b|lanceta|seringa|agulha|cateter|c[âa]nula|infus[ãa]o|sensor(?:es)? de glicose|transmissor|insulina|curativo|coberturas/|m[ée]dico.?hospitalar|\bgaze\b|fraldas?|umedecid|fios cir[úu]rgic|luvas?|m[áa]scara|oxigenoterapia|\bgel\b|esteriliza|perfurocortant|reagente|testes? r[áa]pido|tiras|ginecol[óo]gic|\bDIU\b|odontol[óo]gic|radiogr[áa]fic|descart[áa]ve(?:l|is) para|para laborat|laborat[óo]rio|vias? a[ée]reas?|insumos[^.]{0,220}\bSUS\b', [
        EMBALAGEM, ANVISA,
        S('O aparelho tem garantia contra falha, vício e defeito de funcionamento, sem custo para a prefeitura. Isso vale para o transmissor, o medidor e a bomba' if M < 3 else 'O produto tem garantia contra falha, vício e defeito de funcionamento', r'garantia', 'sondas judiciais',
          '', r'transmissor|medidor|\bbomba de|aparelho')]),
    ('produto de limpeza e higiene', {BEM}, r'saneante|domissanit|detergente|desinfetante|material (?:de|do g[êe]nero de) (?:higiene|limpeza|higieniza)|higieniza[çc][ãa]o: papel|papel higi[êe]nico|papel toalha|[áa]lcool|sab[ãa]o|sabonete|copa e cozinha|materiais de higiene|inseticida|raticida|rodenticida|larvicida|lixeira|equipamentos de limpeza', [
        P('volume, composição e rendimento de cada produto', 'Qual é o volume, a composição e o rendimento de cada produto?', r'litros?\b|\bml\b|\bkg\b|\bcm\b', 'lei, produto', T_PRODUTO),
        S('O produto chega na embalagem original, fechada e sem avaria', r'embalagem original', 'saneantes', ''),
        S('O produto tem registro ou notificação na Anvisa, quando a lei pedir', r'anvisa', 'saneantes', '')]),
    ('ração', {BEM}, r'\bra[çc][ãa]o\b|alimento para (?:c[ãa]es|gatos|animais)', [
        P('idade e tipo do animal, e nutrientes mínimos', 'Para que animal e idade é a ração, e quais são os nutrientes mínimos?', r'proteína', 'lei, produto', T_PRODUTO),
        S('A ração vem em embalagem fechada, que evita contaminação, inseto e fungo', r'embalagem fechada', 'racao', '')]),
    ('fórmula alimentar', {BEM}, r'f[óo]rmulas? (?:alimentar|infantil|l[áa]ctea)|dieta enteral|suplemento alimentar|\bp[óo], (?:at[ée] )?\d+ ?g|espessante', [
        S('A lata vem fechada, na embalagem original do fabricante', r'embalagem original', 'formulas', ''),
        S('O número do registro na Anvisa, ou a dispensa dele, vem na proposta', r'anvisa', 'formulas', '')]),
    ('alimento', {BEM}, r'\bcaf[ée]\b|a[çc][úu]car|\bleite\b|alimento|g[êe]neros? aliment|biscoito|\bcarnes?\b|polpa de fruta|cestas? b[áa]sica|[áa]gua mineral|arroz|feij[ãa]o', [
        P('peso, tipo e embalagem de cada alimento', 'Qual é o peso, o tipo e a embalagem de cada alimento?', r'\d+ ?(?:g|kg|ml|l)\b', 'lei, produto', T_PRODUTO),
        S('O rótulo traz o peso líquido, a data de fabricação e a validade', r'rótulo', 'acucar', '')]),
    ('aparelho elétrico ou eletrônico', {BEM, ALUGUEL}, r'frigobar|geladeira|freezer|aquecedor|impressora|computador|notebook|monitor|televis|ventilador|ar.condicionado|micro-?ondas|projetor|eletrodom|eletr[ôo]nic|bebedouro|luminot[ée]cnic|gerador|telemetria|sensores\b', [
        P('voltagem', 'Qual é a voltagem do aparelho?', r'volt', 'eletrodomesticos', ''),
        S('O aparelho vem com o manual', r'manual', 'eletronicos', ''),
        S('O aparelho vem com os acessórios de que precisa para funcionar', r'cabo|acessório|fonte', 'eletronicos', '')]),
    ('móvel', {BEM}, r'mobili[áa]ri|m[óo]veis\b|cadeira|\bmesas?\b|arm[áa]rio|estante|gaveteiro|poltrona|\bcamas?\b|longarina|caixas organizadoras', [
        P('medidas, material e cor de cada móvel', 'Quais são as medidas, o material e a cor de cada móvel?', r'\d+ ?(?:cm|mm)\b', 'lei, produto', T_PRODUTO),
        S('O móvel que precisa de montagem é entregue montado', r'montad', 'moveis', '')]),
    ('veículo comprado', {BEM}, r've[íi]culos?\b|ambul[âa]ncia|autom[óo]ve|motocicleta|bicicleta|caminh[ãa]o|[ôo]nibus|\bvan\b', [
        P('ano, motor, câmbio, combustível e número de lugares', 'Quais são o ano, o motor, o câmbio, o combustível e o número de lugares do veículo?', r'câmbio|bicombust|potência|\bwatts?\b', 'locacao de veiculos',
          '')]),
    ('uniforme e equipamento de proteção', {BEM}, r'capacete|cotoveleira|joelheira|coletes?\b|\bbotas?\b|uniforme|camiseta|\bblusas?\b|fardamento|prote[çc][ãa]o individual|avental|protetor', [
        ARTE,
        P('quantidade de cada tamanho', 'Quantas peças de cada tamanho?', r'tamanho', 'lei, produto', T_PRODUTO)]),
    ('material escolar e de expediente', {BEM}, r'expediente|escolar|did[áa]tic|papelaria|caderno|caneta|\blivros?\b|brinque|quadrinho|premia[çc][ãa]o|lacres?\b|plaquetas?|pilhas? e bateria', [
        P('medidas, material e marca de referência de cada item', 'Quais são as medidas, o material e a marca de referência de cada item?', r'\d+ ?(?:cm|mm|folhas)\b', 'expediente', ''),
        S('A validade do produto que vence conta da entrega', r'validade', 'expediente', '')]),
    ('material de construção', {BEM}, r'\bcimento|\bareia\b|\bbrita\b|\bblocos?\b|\bferro\b|\bcal\b|tijolo|telha|argamassa|p[óo] de pedra|vidro|porta de', []),
]
OUTRO = {
    BEM: [P('características que o produto precisa ter', 'Que características o produto precisa ter (medida, material, desempenho e norma)?', '', 'lei, produto', T_PRODUTO)],
    SERVICO: [P('o que a empresa entrega, com que frequência e com que padrão', 'O que a empresa entrega, com que frequência e com que padrão de qualidade?', '', 'lei, requisitos', T_REQUISITOS)],
}
OUTRO[ALUGUEL] = OUTRO[BEM]
OUTRO[IMOVEL] = []
MAXIMO_NA_PERGUNTA = 3
FINALIDADE = re.compile(r'\b(?:para (?:atender|atendimento|suprir|apoiar)|visando|objetivando|a fim de|com a finalidade|destinad[oa]s? a)\b', re.I)


def natureza_do_texto(t):
    """Só para objeto escrito como no portal, sem os outros campos da entrada: bem, serviço, aluguel de bem ou de imóvel."""
    t = re.sub(r'^.{0,60}?\] ?-? ?', '', t.strip())
    if re.search(r'\b(?:loca[çc][ãa]o|aluguel)\b', t[:260], re.I) and not re.search(r'lavanderia|enxoval', t, re.I):
        return IMOVEL if re.search(r'im[óo]vel|terreno|galp[ãa]o', t, re.I) else ALUGUEL
    m = re.search(r'\b(aquisi[çc][ãa]o|compra de|aquisi[çc][õo]es)|\b(contrata[çc][ãa]o|presta[çc][ãa]o|credenciamento|servi[çc]os?|execu[çc][ãa]o)\b', t, re.I)
    if m and m.group(1):
        return BEM
    if m and re.search(r'fornecimento de|aquisi[çc][ãa]o', t[m.start():m.start() + 140], re.I) and not re.search(r'servi[çc]o', t[m.start():m.start() + 140], re.I):
        return BEM
    return SERVICO if m else BEM


def tipo_da_lista(textos, natureza):
    """O tipo com mais itens."""
    # primeiro o começo do texto, sem o "para atender a tal lugar", que fala de quem usa, e não do que se compra
    curtos = [c if len(c := FINALIDADE.split(t)[0]) >= 12 else t for t in textos]
    for grupo in ([t[:200] for t in curtos], curtos, textos):
        pontos = [(sum(bool(re.search(p, t, re.I)) for t in grupo), -k) for k, (_, nat, p, _) in enumerate(TIPOS) if natureza in nat]
        melhor = max(pontos, default=(0, 0))
        if melhor[0]:       # no empate vale a ordem da tabela, que vai do mais próprio ao mais geral
            nome, _, _, linhas = TIPOS[-melhor[1]]
            return nome, linhas
    return 'sem tipo na lista', OUTRO[natureza]


def o_que_o_pedido_diz(e):
    """Tudo o que a secretaria escreveu, menos o texto cheio do papel anexado."""
    partes = [i.texto + '. ' + i.unidade for i in e.itens] + [e.motivo.texto, e.entregas.texto, e.prazo.texto, e.medidas_que_mudam_o_preco.texto, e.regulado.texto,
                                                            e.tamanhos.texto if not e.tamanhos.nao_se_aplica else ''] + [f for a in e.anexos for f in a.fatos]
    return ' '.join(partes)


def aplica(e, natureza):
    """(tipo, [linhas a perguntar], [linhas a sugerir]). A linha que o pedido já responde sai."""
    nome, linhas = tipo_da_lista([i.texto for i in e.itens], natureza)
    itens, tudo = ' '.join(i.texto for i in e.itens), o_que_o_pedido_diz(e)
    pergunta, sugere = [], []
    for x in linhas:
        if x.se and not re.search(x.se, tudo + ' ' + e.secretaria.texto, re.I):
            continue
        if x.dito and re.search(x.dito, tudo, re.I):
            continue
        if x.jeito == 'pergunta':
            if nome == 'sem tipo na lista' and (len(itens) > 90 * len(e.itens) or re.search(r'\d', itens)):
                continue        # o item já vem descrito
            pergunta.append(x)
        elif dt.date(*FONTES[x.fonte][1]) < (e.data.date() if isinstance(e.data, dt.datetime) else e.data):
            sugere.append(x)
    return nome, pergunta[:MAXIMO_NA_PERGUNTA], sugere


def do_papel(e):
    """O que só o pedido em papel diz do objeto: a descrição do item e a prova do serviço. Sai entre aspas, como está lá."""
    t, saida = e.texto_do_anexo, []
    if not t:
        return saida
    for i in e.itens:
        nome = re.findall(r'[\wÀ-ú]+', i.texto)
        achados = [m.group(1) for m in re.finditer(r'(?<!\w)(' + re.escape(nome[0]) + r'\b[^.;]{60,600})[.;]', t)]
        do_item = {w.lower() for w in nome if len(w) > 3}
        # só entra a descrição limpa: com vírgulas, sem preço, sem código e com as palavras do item
        achados = [a for a in achados if a.count(',') >= 4 and not re.search(r'R\$|\d{3}\.\d{3}|[|_©®]|\b[a-zà-ú]+[A-ZÀ-Ú]', a)
                   and sum(w in a.lower() for w in do_item) >= 0.4 * len(do_item)]
        if achados and not any(achados[0] in s for s in saida):
            saida.append(f'O pedido em papel descreve o item {i.numero} assim: "{max(achados, key=len).strip()}"')
    for f in frases(t):
        if re.search(r'\b(?:deve|deverá)\b[^.]*\b(?:certificado|laudo|relatório|comprovante) de (?:realização|execução|conclusão)', f) and len(f) < 260:
            saida.append(f'O pedido em papel diz: "{ponto(re.sub(r"^[0-9.]+ ", "", sem_fonte(f)))}"'.replace('."', '"'))
    return saida


def do_motivo(e):
    """O sistema que o aparelho vai atender, quando o motivo diz o nome dele."""
    itens = ' '.join(i.texto for i in e.itens)
    m = re.search(r'\bsistema [^.]{0,60}?\(([A-Z]{2,10})\)', e.motivo.texto)
    if m and re.search(r'impressora|computador|notebook|monitor|leitor|scanner|terminal|painel', itens, re.I):
        return [f'O equipamento funciona com o {m.group()}, citado no motivo do pedido (sugestão: a compra é para esse uso)']
    return []


def do_item(e, natureza):
    m = re.search(r'\d[\d.,]* metros quadrados', ' '.join(i.texto for i in e.itens))
    return [f'O imóvel tem {m.group()}, no endereço deste termo'] if natureza == IMOVEL and m else []


def sugestao(x):
    return f'{x.texto} (sugestão: está no termo de Contagem do {FONTES[x.fonte][0]})'.replace('do Dispensa', 'da Dispensa').replace('do Inexig', 'da Inexig').replace('do Concorr', 'da Concorr')


def monta(c):
    """As linhas que entram nos requisitos do termo e do estudo. Cria a pergunta de objeto quando falta algum ponto."""
    e = c.e
    c.tipo_da_lista, faltam, sugere = aplica(e, c.tipo)
    papel = ' '.join(do_papel(e))
    linhas = do_item(e, c.tipo) + do_motivo(e) + do_papel(e)
    if M >= 3:
        lei = [t for x in sugere if (t := da_lei(x))]
        # a regra que só está noutro termo entra como sugestão, com a origem escrita (Decisão 374). regra_382.py confere a origem de cada uma
        outras = [x for x in sugere if not da_lei(x) and not (papel and x.dito and re.search(x.dito, papel, re.I))]
    if M >= 7 and c.sem_horario is True and faltam and c.tipo in (SERVICO, IMOVEL):
        import horario
        if any('horário' in x.rotulo for x in faltam):
            c.horario_vai_em, c.horario = 'objeto', []       # a pergunta de objeto já pede os horários
        elif len(faltam) < MAXIMO_NA_PERGUNTA:
            c.horario_vai_em = 'objeto'
            horario.abre(c, 'objeto')
            faltam = faltam + [P('', horario.pergunta(c), '', faltam[0].fonte, '')]
    if faltam:
        letras = 'abc'
        qs = faltam[0].texto if len(faltam) == 1 else ' '.join(f'{letras[k]}) {x.texto}' for k, x in enumerate(faltam))
        c.q.faz('objeto', ('O pedido não descreve ' + ('este ponto' if len(faltam) == 1 else 'estes pontos') + ' do objeto. ' + qs))
        linhas += [f'{x.rotulo[:1].upper()}{x.rotulo[1:]}: [PREENCHER, {{{{objeto}}}}: resposta]' for x in faltam if x.rotulo]
    if M >= 3:
        return linhas + lei + [sugestao(x) for x in outras]
    return linhas + [sugestao(x) for x in sugere if not (papel and x.dito and re.search(x.dito, papel, re.I))]


def calados(e, texto):
    """Para a medida: os pontos da lista que nem o pedido, nem o texto, nem a pergunta trazem."""
    import objeto
    _, faltam, sugere = aplica(e, objeto.tipo(e))
    return [x.rotulo or x.texto for x in faltam if x.rotulo.split(',')[0].lower() not in texto.lower()] + [x.texto for x in sugere if x.texto not in texto and (da_lei(x) or x.texto) not in texto and not re.search(x.dito or '$^', ' '.join(do_papel(e)), re.I)]
