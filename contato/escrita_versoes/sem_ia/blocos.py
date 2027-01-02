"""Os textos de cada parte da lei. Cada função devolve parágrafos, e o formato decide a ordem e o título."""
import re

import frase_da_solucao as frase
from compra import USO
from leitura import maiuscula, minuscula, plural, ponto
from mudancas import ATE, M
from numeros import brl, dias, extenso

LEI = 'Lei nº 14.133/2021'


def sub(t):
    return ('sub', t)


def lista(itens):
    return ('lista', [ponto(maiuscula(i)) for i in itens])


def tabela(c, com_preco=True):
    linhas = c.linhas_de_preco() if not c.sem_custo else [(str(i.numero), i.texto, i.unidade, i.q_texto, '', '') for i in c.e.itens]
    if c.sigilo or c.sem_custo or not com_preco:
        corpo = [x[:4] for x in linhas]
        return ('tabela', ['Item', 'Descrição', 'Unidade', 'Quantidade'], corpo, '')
    mes = all(getattr(i, 'mes', False) and 'grupo' in i.unitario.nota for i in c.e.itens)
    cab = ['Item', 'Descrição', 'Unidade', 'Quantidade', 'Valor por mês' if mes else 'Valor de um', 'Valor total']
    # com dois valores em jogo, o total fica só na frase de cima, com a pergunta
    return ('tabela', cab, linhas, '' if c.preco_diverge else f'TOTAL | {c.total_texto.split(" (")[0]}')


# ------------------------------------------------------------------ objeto
def objeto_natureza(c, com_tabela=True):
    o = [f'Este termo trata {c.do_objeto}, {c.para}.']
    if com_tabela:
        o += ['As quantidades e as características de cada item estão na tabela.', tabela(c, com_preco=False)]
    if c.tipo == 'bem' and c.inexigibilidade:
        n = 'O objeto é um bem de fornecedor único.' + (' A entrega é única.' if c.unica and not c.e.entregas.texto.startswith('1 ') else ' O fornecimento é parcelado.')
    elif c.tipo == 'bem':
        n = 'O objeto é um bem comum, porque a qualidade dele se descreve por especificações usuais de mercado (Lei nº 14.133/2021, art. 6º, XIII).'
        n += ' O fornecimento é contínuo.' if c.continuo else ' A entrega é única.' if c.unica else ' O fornecimento é parcelado.'
    elif c.tipo == 'imovel':
        n = 'O objeto é o aluguel de um imóvel urbano.'
    elif c.tipo == 'locacao':
        n = 'O objeto é o aluguel de bens comuns, sem compra. ' + ('O aluguel dura só o período do evento.' if c.periodo else 'O aluguel é contínuo, porque a necessidade se repete todo mês.')
    elif c.inexigibilidade:
        n = 'O objeto é um serviço técnico especializado, feito uma vez só.' if c.escopo else 'O objeto é um serviço.'
    else:
        n = 'O objeto é um serviço comum, porque a qualidade dele se descreve por especificações usuais de mercado (Lei nº 14.133/2021, art. 6º, XIII).'
        if c.credenciamento:
            n = 'O objeto é um serviço prestado por vários credenciados, em condições iguais.'
        n += ' Ele é de uma vez só, e acaba com a entrega do que foi pedido.' if c.escopo else ' Ele é contínuo, porque a necessidade se repete.' if c.continuo or c.e.norma('106 e 107') else ' Ele é feito conforme a necessidade.'
    o.append(n)
    return o


def vigencia(c):
    return [c.vigencia]


def plano(c, no_termo=True):
    return [x for x in [c.plano_no_termo if no_termo else c.plano] if x]


def reajuste(c):
    if c.sem_custo:
        return ['Não há reajuste, porque a contratação não tem preço.']
    if c.emergencia or c.sem_contrato:
        return ['O preço não muda, porque o prazo é menor que 1 (um) ano.']
    return ['O preço fica fixo no primeiro ano, contado da data do orçamento estimado. Depois de 12 (doze) meses, o reajuste usa o IPCA (Lei nº 14.133/2021, art. 25, § 7º, e Decreto Municipal nº 299/2006, com a redação do Decreto nº 1.936/2020).']


# ------------------------------------------------------------------ motivo e solução
def necessidade(c):
    fs = c.frases_do_motivo()
    o = [' '.join(fs)] if fs else ['O motivo da compra é este: ' + c.q.aberto('motivo', 'motivo', 'Por que a secretaria precisa desta compra?') + '.']
    return o


def fundamentacao(c):
    # o aviso que não coube na lista do que conferir fica aqui
    return necessidade(c) + [c.estudo + ''.join('{{aviso:' + k + '}}' for k in c.q.todas if k in ('norma', 'regulado', 'ti', 'luxo', 'exclusividade') or k.startswith('anexo_'))]


def memoria(c):
    """De onde saiu a quantidade: a conta refeita, ou o lugar aberto para os números dela."""
    itens = [x for x in c.conta if re.match(r'Item \d+: ', x)]
    if len(itens) < 2:
        return c.conta
    return ['A conta da quantidade de cada item é esta:', lista(itens)] + [x for x in c.conta if x not in itens]


def solucao(c, no_termo=True):
    d = c.dados
    verbo = {'bem': 'comprar o produto pronto', 'servico': 'contratar empresa que faça o serviço com pessoal, material e equipamento dela',
             'locacao': 'alugar o bem, sem comprar', 'imovel': 'alugar o imóvel'}[c.tipo]
    if c.credenciamento:
        verbo = 'credenciar todas as empresas que cumprem as exigências e dividir a demanda entre elas'
    o = [f'A solução é {verbo}. Ela atende a necessidade descrita {"na fundamentação" if no_termo else "na parte 2"}.'] if ATE < 2 else frase.solucao(c, no_termo)
    # o que acompanha o objeto, quando o motivo diz
    for f in c.frases_do_motivo():
        if m := re.search(r', com ([^.]*?), sem ([^.]*)\.', f):
            o.append(f'O preço inclui {m.group(1)}. Não inclui {m.group(2).replace(" e sem ", " nem ")}.')
    o.append('Ciclo de vida do objeto. ' + (d['ciclo'] if ATE < 2 else frase.ciclo(c)))
    return o


def fabricante(c):
    if getattr(c, 'motivo_fabricante', ''):
        return [c.motivo_fabricante]
    return ['A especificação não indica fabricante nem modelo. Vale qualquer produto que cumpra o que está escrito.']


# ------------------------------------------------------------------ requisitos
def requisitos_do_objeto(c):
    o = []
    if c.tipo == 'bem':
        o.append('A licença é original, fica em nome da prefeitura e cumpre a especificação da tabela de itens.' if c.familia == 'software' else
                 'O produto cumpre a especificação da tabela de itens e chega dentro da validade.' if ATE >= 2 and c.dados.get('validade') else
                 'O produto é novo, de primeiro uso, e cumpre a especificação da tabela de itens.')
    itens = []
    for r in c.regulado:
        if M >= 5 and '[' not in r and not re.search(r'\d|registro|alvará|licença|certificad|norma|etiqueta|inspeção|seguro|fabricante', r):
            continue        # só repete o objeto, e não exige nada
        itens.append(f'Exigência própria deste objeto: {r.replace(": ", ", conforme ")}' if '[' not in r else r)
    medidas = c.e.medidas_que_mudam_o_preco
    if medidas.texto and not medidas.nao_se_aplica:
        for par in re.split(r'\.\s+', medidas.texto.rstrip('.')):
            if '|' in par:
                a, b = [x.strip() for x in par.split('|', 1)]
                itens.append(f'{maiuscula(a)}: {b}')
    itens += c.fatos['requisito']
    t = c.e.tamanhos
    if t.texto and not t.nao_se_aplica:
        itens.append('Tamanhos. ' + maiuscula(t.texto.rstrip('.')))
    itens += c.lista_do_objeto      # mudança 1: o que a lista por tipo de objeto pede
    if itens:
        o += (['O serviço cumpre estas exigências:' if c.tipo == 'servico' else 'O bem cumpre estas exigências:'] if c.tipo != 'bem' else []) + [lista(itens)]
    if M < 3 and (c.dados.get('intelectual') or c.tipo == 'servico'):
        o.append('A empresa usa pessoal treinado para o serviço e fornece o material e o equipamento necessários.')
    return o


def sustentabilidade(c):
    return ['Cuidado com o ambiente. ' + ' '.join(c.dados['impacto']) + (frase.eletronico(c) if ATE >= 2 else '')]


def subcontratacao(c):
    if c.tipo == 'imovel':
        return []
    if c.credenciamento:
        return ['O credenciado faz o serviço ele mesmo. Ele não pode passar o serviço a outra empresa.']
    return ['A empresa não pode passar o objeto a outra, no todo ou em parte ({{sug:subcontratacao}}).']


def consorcio(c):
    return ['Empresas em consórcio podem participar, nas regras do art. 15 da Lei nº 14.133/2021.'] if c.licitacao else []


def garantia_do_contrato(c):
    if c.sem_contrato or c.credenciamento or c.tipo == 'imovel':
        return ['Não se pede garantia do contrato (Lei nº 14.133/2021, art. 96).']
    return ['Não se pede garantia do contrato, porque o pagamento só sai depois do objeto aceito ({{sug:garantia_do_contrato}}).']


def garantia_do_objeto(c):
    o = []
    if c.tipo == 'bem':
        if c.dados.get('garantia'):
            o.append('O produto tem garantia de 12 (doze) meses, contados do recebimento definitivo ({{sug:garantia}}). Nesse prazo a empresa conserta ou troca o que der defeito, sem custo para a prefeitura, e paga o transporte.')
        elif c.dados.get('validade'):
            o.append(f'A validade do produto na entrega é de {c.validade}. O lote e a validade aparecem na embalagem.' if c.validade else 'O produto chega dentro da validade. O lote e a validade aparecem na embalagem.')
        elif c.familia == 'software':
            o.append('A garantia é o direito às atualizações pelo período contratado. O suporte segue as regras do fabricante.')
        else:
            o.append('Vale a garantia legal contra defeito. A empresa troca o produto com defeito sem custo para a prefeitura (Lei nº 8.078/1990).')
    elif c.tipo == 'locacao':
        o.append(f'A empresa mantém o bem funcionando durante todo o aluguel. Ela conserta ou troca o que parar {c.reposicao and "em até " + c.reposicao or "no prazo que o fiscal der no aviso (Lei nº 14.133/2021, art. 117, § 1º)"}, sem custo para a prefeitura.')
    elif c.tipo == 'servico':
        o.append('A empresa refaz, sem custo, o serviço que sair com defeito ou fora do combinado.')
    return o


# ------------------------------------------------------------------ execução
TROCA = f'em até {dias(USO["troca"], "dias úteis")}'
DEFINITIVO = f'em até {dias(USO["definitivo"], "dias úteis")}'


def execucao_prazo(c):
    o = [c.prazo, c.cronograma]
    if c.tipo != 'bem' and c.tipo != 'imovel' and not c.credenciamento:
        o.insert(0, f'{"O aluguel" if c.tipo == "locacao" else "O trabalho"} começa com a ordem de serviço, emitida pelo gestor do contrato.')
    if c.credenciamento:
        o.insert(0, 'O credenciado começa a atender depois de assinar o contrato e receber o encaminhamento da prefeitura.')
    return o


def frete(c):
    """Mudança 3: o frete segue o pedido. Quando ele só fala em frete em parte dos itens, o resto é pergunta, porque muda o preço."""
    com = [i.numero for i in c.e.itens if re.search(r'com frete|frete inclu', i.texto, re.I)]
    sem = [i.numero for i in c.e.itens if i.numero not in com]
    hora = c.horario if M >= 7 else ['A entrega é feita em dia útil, no horário combinado com a unidade.']
    if com and sem:
        def nos(ns):
            return f'no item {ns[0]}' if len(ns) == 1 else 'nos itens ' + (f'{ns[0]} a {ns[-1]}' if len(ns) > 2 and ns[-1] - ns[0] == len(ns) - 1 else ', '.join(map(str, ns[:-1])) + f' e {ns[-1]}')
        aberto = c.q.aberto('incluído ou não', 'frete', f'O preço inclui o frete {nos(sem)}? O pedido só fala em frete {nos(com)}.', ['Sim', 'Não'], 'nao_bate')
        return hora + [f'O preço inclui o frete {nos(com)}. O frete {nos(sem)}: {aberto}.']
    if com:
        return hora + ['O preço inclui o frete.']
    return hora + ['O frete até o lugar da entrega fica por conta da empresa (Código Civil, art. 490, e Lei nº 14.133/2021, art. 89).']


def execucao_local(c):
    rotulo = {'bem': 'Local da entrega', 'servico': 'Local do serviço', 'locacao': 'Local', 'imovel': 'Endereço do imóvel'}[c.tipo]
    o = [f'{rotulo}: {c.local}.'] + c.fatos['local']
    if c.tipo == 'bem' and c.familia != 'software':
        o += ['A entrega é feita em dia útil, no horário combinado com a unidade. O frete, o seguro e a descarga ficam por conta da empresa.'] if M < 3 else frete(c)
        o.append('O produto chega em embalagem que o protege, com a nota fiscal.')
    elif M >= 7:
        o += c.horario
    return o


def execucao_rotina(c):
    if c.tipo == 'locacao':
        return ['Na entrega e na devolução, a empresa e o fiscal fazem uma vistoria e anotam o estado do bem.', 'Ao fim do aluguel, a empresa retira o bem sem custo a mais.']
    if c.tipo == 'imovel':
        return ['O proprietário entrega o imóvel livre e em condição de uso, com vistoria anotada pelas duas partes.',
                'Durante o aluguel, a prefeitura conserva o imóvel. Conserto de estrutura fica com o proprietário.',
                'No fim, a prefeitura devolve o imóvel com nova vistoria.']
    if c.credenciamento:
        return ['A cada demanda, a prefeitura chama o credenciado pela regra de divisão deste termo e registra o encaminhamento.',
                'O credenciado que recusar a demanda sem motivo pode perder o credenciamento, depois de ouvido.']
    if c.tipo == 'servico' and c.escopo:
        return ['A cada etapa, a empresa entrega o que foi feito, e o fiscal confere antes de liberar a etapa seguinte.', 'O serviço acaba com a entrega final aceita.']
    if c.tipo == 'servico':
        return ['A empresa registra cada serviço feito, com data, lugar e quantidade. O registro vai para o fiscal junto com a nota fiscal.',
                'O encerramento do contrato acontece com o último serviço aceito e com a entrega de todos os registros.']
    return []


def recebimento(c):
    o_que = {'bem': 'o produto', 'servico': 'o serviço', 'locacao': 'o bem', 'imovel': 'o imóvel'}[c.tipo]
    ini = 'na entrega' if c.tipo in ('bem', 'locacao', 'imovel') else 'quando a empresa avisa que terminou o serviço ou a etapa'
    alinea = 'II' if c.tipo in ('bem', 'locacao') else 'I'
    cita = f'{LEI}, art. 140, {alinea}' if c.tipo != 'imovel' else f'{LEI}, art. 140'
    confere = {'bem': 'a quantidade e o estado aparente', 'locacao': 'a quantidade e o estado aparente', 'servico': 'se ele foi feito como pedido', 'imovel': 'o estado dele'}[c.tipo]
    correcao = {'bem': [f'Se algo vier errado ou com defeito, a empresa troca {TROCA}, contados do aviso, sem custo para a prefeitura ({{{{sug:troca}}}}).'],
                'servico': [f'Se algo sair errado, a empresa corrige {TROCA}, contados do aviso, sem custo para a prefeitura ({{{{sug:troca}}}}).' if M < 5 else
                            'Se algo sair errado, a empresa corrige no prazo que o fiscal der no aviso, conforme o serviço, sem custo para a prefeitura (Lei nº 14.133/2021, arts. 117, § 1º, e 119).'],
                'locacao': ['O bem que chegar errado ou com defeito é recusado e trocado ' + ('no prazo de reposição deste termo.' if c.reposicao else 'no prazo que o fiscal der no aviso (Lei nº 14.133/2021, art. 117, § 1º).')],
                'imovel': ['Se a vistoria achar defeito que impeça o uso, o proprietário corrige antes do aceite.']}[c.tipo]
    return [f'Recebimento provisório: o fiscal recebe {o_que} {ini} e confere {confere} ({cita}, e Decreto Municipal nº 847/2023, art. 24).',
            f'Recebimento definitivo: o gestor do contrato ou a comissão designada confere se tudo está como neste termo e aceita {DEFINITIVO}, contados do recebimento provisório ({{{{sug:definitivo}}}}).'] + correcao


# ------------------------------------------------------------------ gestão
PESSOAS = ('Gestor: [PREENCHER, {{gestor}}: nome, cargo e matrícula]. Fiscal: [PREENCHER, {{gestor}}: nome, cargo e matrícula].' if M < 4 else
           f'Gestor: [PREENCHER{", {{gestor}}" if M < 6 else ""}: nome, cargo e matrícula]. A autoridade designa o fiscal antes do contrato (Decreto Municipal nº 847/2023, art. 8º).')


def gestao(c):
    return ['O contrato é cumprido fielmente pelas partes. Cada parte responde pelo que deixar de cumprir, no todo ou em parte (Lei nº 14.133/2021, art. 115).',
            PESSOAS,
            'O gestor coordena o acompanhamento, confere se as condições de habilitação continuam em dia, dá o recebimento definitivo e faz o relatório final (Decreto Municipal nº 847/2023, art. 20).',
            'O fiscal acompanha a execução no dia a dia' + (', confere as notas fiscais' if M < 5 or not c.sem_custo else '') + ' e dá o recebimento provisório (Decreto Municipal nº 847/2023, arts. 21 e 22).',
            'O fiscal anota em registro próprio tudo o que acontecer na execução e manda corrigir a falha, com prazo (Lei nº 14.133/2021, art. 117, § 1º).',
            'O que passar da competência do fiscal vai logo ao gestor e aos superiores (Lei nº 14.133/2021, art. 117, § 2º).',
            f'As comunicações entre a prefeitura e {"o proprietário" if c.tipo == "imovel" else "a empresa"} são por escrito. Vale a mensagem eletrônica.']


# ------------------------------------------------------------------ medição e pagamento
def medicao(c):
    if c.sem_custo:
        return ['A medição é pelo serviço feito: o fiscal confere a retirada em cada área e registra com data e foto.',
                'Não há pagamento. A prefeitura não paga nem recebe por esta contratação.']
    us = list(dict.fromkeys(i.unidade for i in c.e.itens))
    if c.tipo == 'bem':
        m = 'A medição é por unidade entregue e aceita, pelo preço de cada item.'
    elif us == ['mês']:
        m = 'A medição é por mês. Paga-se o valor mensal depois do mês cumprido e aceito.'
    elif c.tipo == 'locacao' and c.periodo:
        m = 'A medição é por bem alugado no período inteiro. Paga-se depois da retirada e do aceite.'
    elif c.tipo == 'locacao' or 'veículo' in us:
        m = 'A medição é mensal, pelo número de veículos que ficaram à disposição no mês. O dia em que o veículo ficou parado por culpa da empresa é descontado.'
    elif c.escopo and us == ['serviço']:
        if c.fatos['pagamento']:
            m = f'A medição é por etapa entregue e aceita. O pagamento segue o cronograma: {minuscula(c.fatos["pagamento"][0].rstrip("."))}.'
        elif 'etapa' in c.e.entregas.texto:
            m = 'A medição é por etapa entregue e aceita. A parte do preço paga em cada etapa é ' + c.q.aberto('percentual de cada etapa', 'etapas', 'Quanto do preço se paga em cada etapa? A soma tem de dar 100%.') + '.'
        else:
            m = 'A medição é pelo serviço inteiro, depois de entregue e aceito.'
    elif us == ['vaga']:
        m = 'A medição é por vaga usada, com a inscrição confirmada pelo fiscal, pelo preço de cada curso.'
    else:
        if len(us) == 1:
            m = f'A medição é por {us[0]}, pela quantidade feita e aceita, e não pela quantidade prevista.'
        else:
            m = f'A medição é pela unidade de cada item ({", ".join(us[:-1])} e {us[-1]}), pela quantidade feita e aceita, e não pela prevista.'
    return [m]


def pagamento(c):
    if c.sem_custo:
        return []
    if c.tipo == 'imovel':
        return [f'O aluguel é pago todo mês, em até {dias(USO["pagamento"], "dias corridos")}, contados do fim do mês cumprido e do recibo aceito pelo fiscal ({{{{sug:pagamento}}}}).',
                'O pagamento é por ordem bancária, na conta indicada pelo proprietário. A prefeitura retém os tributos que a lei manda reter.',
                'Não há pagamento antecipado.', 'Se a prefeitura atrasar sem culpa do proprietário, o valor é corrigido até o dia do pagamento, pelo índice oficial do município.']
    return [f'O pagamento sai em até {dias(USO["pagamento"], "dias corridos")}, contados da nota fiscal aceita pelo fiscal e pelo gestor ({{{{sug:pagamento}}}}).',
            'A nota fiscal com erro volta para a empresa. O prazo recomeça quando ela chegar certa, sem custo para a prefeitura.',
            'A empresa apresenta, com a nota, a prova de regularidade fiscal, social e trabalhista (Lei nº 14.133/2021, art. 68).',
            'O pagamento é por ordem bancária, na conta indicada pela empresa. A prefeitura retém os tributos que a lei manda reter.',
            'Não há pagamento antecipado.',
            'Se a prefeitura atrasar sem culpa da empresa, o valor é corrigido até o dia do pagamento, pelo índice oficial do município.']


# ------------------------------------------------------------------ escolha
def selecao(c):
    return list(c.forma_textos)


def habilitacao(c):
    o = ['A empresa apresenta os documentos de existência jurídica e de autorização para a atividade (Lei nº 14.133/2021, art. 66).',
         'Ela apresenta também a inscrição no CNPJ e a prova de regularidade com a Fazenda federal, estadual e municipal, com o FGTS e com a Justiça do Trabalho (Lei nº 14.133/2021, art. 68).']
    if c.tipo == 'imovel':
        return ['O proprietário apresenta a matrícula atualizada do imóvel, o documento de identificação e a prova de regularidade fiscal.']
    return o + habilitacao_tecnica(c) + habilitacao_economica(c)


def habilitacao_tecnica(c):
    o = []
    if c.fatos['qualificacao']:
        o.append('Qualificação técnica: ' + minuscula(c.fatos['qualificacao'][0].rstrip('.')) + ', de serviço ou fornecimento parecido, dado por órgão público ou empresa (Lei nº 14.133/2021, art. 67, II).')
    elif c.licitacao or c.credenciamento and not c.sem_custo:
        nome = 'fornecimento' if c.tipo == 'bem' else 'aluguel' if c.tipo == 'locacao' else 'serviço'
        o.append(f'Qualificação técnica: pelo menos um atestado de {nome} parecido, dado por órgão público ou empresa ' + ('(Lei nº 14.133/2021, art. 67, II).' if M < 3 else '(sugestão: a lei deixa pedir, no art. 67, II, da Lei nº 14.133/2021).'))
    regulado = [p for r in c.regulado for p in (re.split(r', (?=[a-zà-ú]+)| e (?=(?:alvará|licença|registro|certificado|produto)\b)', r) if M >= 5 and '[' not in r else [r])]
    reg = [r.replace(': ', ', conforme ') for r in regulado if '[' not in r and re.search(r'conselho|alvará|licença|registro d[ao]|registrad', r)]
    if reg:
        o.append('Prova de que a empresa cumpre a exigência própria do objeto: ' + ('. ' if M < 5 else ', e ').join(reg) + ' (Lei nº 14.133/2021, art. 67, IV e V).')
    elif any('[' in r for r in c.regulado):
        o.append('Prova do registro ou da licença que o objeto pedir (Lei nº 14.133/2021, art. 67, IV): [PREENCHER, {{regulado}}: qual, ou "nenhuma"].')
    if not o:
        o.append('Não se pede atestado de capacidade técnica, porque o objeto é simples e a conferência na entrega basta.' if not c.inexigibilidade else
                 'A capacidade técnica se prova pelos documentos que justificam a escolha da empresa.')
    return o


def habilitacao_economica(c):
    if c.licitacao:
        return ['Qualificação econômica: certidão negativa de falência, dada pelo distribuidor da sede da empresa (Lei nº 14.133/2021, art. 69, II).']
    return []


def proposta(c):
    return ['A proposta traz a descrição do que é oferecido, o preço de cada item e o total, em reais, ' + ('com todos os custos incluídos: imposto, frete, seguro e encargo.' if M < 3 else 'com os custos que este termo põe por conta da empresa.' if M >= 5 and 'frete' in (c.e.na_lista or ()) else 'com todos os custos incluídos.'),
            'A proposta que não cumprir a especificação, que ficar acima do valor estimado ou que tiver preço que não se sustenta é desclassificada (Lei nº 14.133/2021, art. 59).']


# ------------------------------------------------------------------ valor
def estimativa(c):
    if c.sem_custo:
        return ['A contratação não tem custo para a prefeitura. Não há preço a estimar.']
    if c.sigilo:
        return ['O orçamento fica em sigilo até o julgamento (Lei nº 14.133/2021, art. 24, e Decreto Municipal nº 973/2023, art. 13). ' + f'A justificativa é esta: {minuscula(ponto(c.e.sigilo.texto))}' + (' Conferir na {{sigilo}}.' if M < 4 else ''),
                'As quantidades continuam abertas a todos, na tabela de itens. O sigilo não vale para os órgãos de controle.',
                'Os preços de cada item, a conta do total e as fontes ficam em documento separado, no processo.'] + fontes(c)
    o = [f'O valor estimado da contratação é {c.total_texto}.', tabela(c)]
    if M >= 4 and c.preco_diverge and len(c.e.itens) > 1 and c.soma is not None and not any(i.unitario.diverge for i in c.e.itens):
        o.append(f'Os preços da tabela somam {brl(c.soma)}. Se o outro total valer, os preços de cada item mudam com ele.')
    if any(i.unitario.diverge for i in c.e.itens):
        o.append('Os preços entre colchetes são os dois que a entrada traz. O certo sai da {{preco}}.')
    if any(getattr(i, 'mes', False) and 'grupo' in i.unitario.nota for i in c.e.itens):
        o.append('O valor por mês é o do grupo inteiro de cada item.')
    elif all('mês' == i.unidade for i in c.e.itens):
        o.append('A conta é o valor de um mês vezes o número de meses.')
    else:
        o.append('A conta de cada item é a quantidade vezes o valor de um. O total é a soma dos itens.')
    if m := re.search(r'que são (R\$ [\d.,]+\d) por mês', c.e.itens[0].unitario.nota):
        o.append(f'O valor de um corresponde a {m.group(1)} por mês.')
    o += fontes(c)
    if c.srp:
        o.append('No registro de preços a prefeitura não é obrigada a comprar a quantidade toda. O total é o máximo.')
    return o


def fontes(c):
    o = []
    if c.fontes:
        rot = 'Origem dos preços' if not c.preco_diverge else 'Origem dos preços que a entrada informa'
        o.append(f'{rot}: {minuscula(c.fontes)}' + '{{aviso:velho}}')
    if c.fatos['preco'] and not c.preco_diverge and not c.fontes:
        o += c.fatos['preco']
    if c.fontes_incompletas:
        o.append('Lista das fontes, com a data de cada preço: [PREENCHER, {{fontes}}: fontes e datas].')
    if c.poucos:
        o.append('A estimativa tem menos de três preços. A justificativa precisa de aprovação (Decreto Municipal nº 826/2023, art. 6º, § 6º). Conferir na {{menos3}}.')
    return o


def verba(c):
    return [c.dotacao + ('' if c.repasse else '{{aviso:uniao}}')] + ([] if not c.repasse else [c.texto_do_repasse] if M >= 3 else ['A compra usa dinheiro de repasse. Ela segue também as regras do repasse e as normas federais dele (Decreto Municipal nº 832/2023, art. 1º, § 2º). Conferir na {{uniao}}.'] if c.repasse else [])


# ------------------------------------------------------------------ partes que vêm depois
def sancoes(c):
    if c.tipo == 'imovel':
        return ['O proprietário que cometer infração do art. 155 da Lei nº 14.133/2021 fica sujeito às sanções do art. 156 da mesma lei, sem prejuízo da responsabilidade civil e criminal.',
                'Antes de qualquer sanção, ele é ouvido em processo próprio, com direito de defesa.']
    return ['A empresa que cometer infração do art. 155 da Lei nº 14.133/2021 fica sujeita às sanções do art. 156 da mesma lei, sem prejuízo da responsabilidade civil e criminal.',
            'As sanções são advertência, multa, impedimento de licitar e contratar e declaração de inidoneidade.',
            *(['A multa vai de 0,5% (cinco décimos por cento) a 30% (trinta por cento) do valor do contrato (Lei nº 14.133/2021, art. 156, § 3º). O contrato fixa o percentual de cada caso.'] if M < 5 or not c.sem_custo else
              ['Como o contrato não tem valor, a multa por percentual não se aplica. Quem deixar de cumprir pode perder o credenciamento.']),
            'Na aplicação contam a natureza e a gravidade da infração, as peculiaridades do caso, as circunstâncias que agravam ou atenuam, o dano causado e o programa de integridade da empresa.',
            'Antes de qualquer sanção, a empresa é ouvida em processo próprio, com direito de defesa. A sanção não dispensa a empresa de reparar o dano.']


def obrigacoes_da_prefeitura(c):
    if c.tipo == 'imovel':
        return lista(['pagar o aluguel no prazo', 'usar o imóvel só para o fim deste termo', 'conservar o imóvel e devolver no estado em que recebeu, salvo o desgaste do uso normal'])
    return lista((['pagar no prazo, depois do objeto aceito'] if not c.sem_custo else []) + ['acompanhar e fiscalizar o contrato', 'avisar a empresa por escrito de cada falha, com prazo para corrigir',
                  'recusar o que vier em desacordo com este termo', 'dar as informações que a empresa pedir para cumprir o contrato', 'aplicar as sanções previstas em lei, quando couber'])


def obrigacoes_da_empresa(c):
    if c.tipo == 'imovel':
        return lista(['entregar o imóvel livre, com os documentos em dia', 'garantir o uso tranquilo do imóvel durante o aluguel', 'responder pelos defeitos anteriores ao aluguel', 'manter a regularidade fiscal'])
    o = ['cumprir o objeto na quantidade, na qualidade e no prazo deste termo', 'pagar os impostos, os encargos e os custos do contrato', 'manter as condições de habilitação durante todo o contrato',
         'corrigir ou trocar, por conta dela, o que tiver defeito', 'responder pelos danos que causar à prefeitura ou a outras pessoas', 'avisar o fiscal, por escrito, de tudo o que possa atrasar ou impedir o cumprimento',
         'não usar trabalho de menor fora do que a Constituição permite', 'guardar sigilo do que souber por causa do contrato']
    if c.tipo == 'servico':
        o.insert(1, 'usar pessoal identificado e com equipamento de proteção, quando o serviço pedir')
    if re.search(r'paciente|pessoa atendida|usuários|servidor', c.e.motivo.texto + c.e.endereco.texto) and c.tipo == 'servico':
        o.append('proteger os dados pessoais a que tiver acesso (Lei nº 13.709/2018)')
    return lista(o)


def ata(c):
    o = ['A ata registra o preço, a quantidade máxima e a empresa. Ela não obriga a prefeitura a comprar (Lei nº 14.133/2021, arts. 82 a 86).']
    if c.gerencia:
        o.append('Órgão que gerencia a ata: [PREENCHER, {{orgao0}}: nome do órgão].')
    o.append('O preço registrado pode ser revisto ou cancelado nas regras do Decreto Municipal nº 846/2023.')
    return o


def assinatura(c, quem='Elaborado por'):
    cargo = c.e.elabora.texto.rstrip('.') if c.e.elabora.texto else ''
    return [f'{quem}: ' + (f'{cargo}. ' if cargo else '') + '[PREENCHER, {{assina}}: nome, cargo e matrícula].', 'Contagem, ____ de ______________ de ______.']


def aprovacao(texto='Aprovado por'):
    return [f'{texto}: [PREENCHER, {{{{assina}}}}: nome, cargo e matrícula].', 'Contagem, ____ de ______________ de ______.']
