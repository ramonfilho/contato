"""Que tipo de coisa se compra. A tabela é por família de objeto, e não por caso.

Cada família traz só o que vale para qualquer compra dela: como o objeto vive até o descarte, o que pesa no
ambiente, se dá para alugar e se cabe garantia ou validade. Nada aqui afirma fato sobre a compra.
"""
import re

from mudancas import M

FAMILIAS = [
    # nome, palavras no texto do item, dados
    ('imovel', r'\b(?:im[óo]vel|terreno|galp[ãa]o|sala comercial|andar(?:es)? d|pr[ée]dio)\b', dict(
        rotulo='imóvel',
        ciclo='O ciclo começa na vistoria e na entrega das chaves, passa pelo uso e pela conservação do imóvel e termina na devolução, com nova vistoria.',
        impacto=['O uso do imóvel gera resíduo, ruído e consumo de água e de energia. A secretaria separa o resíduo, dá o destino certo a ele e mantém o lugar limpo.'])),
    ('software', r'\b(?:licen[çc]a|software|programa de computador|sistema inform|SaaS|assinatura de)\b', dict(
        rotulo='licenças de programa de computador', garantia=False,
        ciclo='O ciclo começa na liberação do acesso, passa pela instalação, pelo uso e pelas atualizações do período contratado e termina quando o programa é trocado ou desligado, com cópia dos dados antes.',
        impacto=['A entrega é digital, sem embalagem nem transporte. O consumo de energia é o do computador onde o programa roda.'])),
    ('eletro', r'\b(?:frigobar|geladeira|freezer|aquecedor|impressora|computador|notebook|monitor|televis|ventilador|ar.condicionado|micro-ondas|aparelho|equipamento el[ée]tr)', dict(
        rotulo='equipamento elétrico', duravel=True, garantia=True,
        ciclo='O ciclo começa na entrega e na conferência do aparelho, passa pelo uso, pela limpeza e pelo conserto na garantia e termina na baixa do patrimônio, com descarte como lixo eletrônico.',
        impacto=['O aparelho gasta energia durante o uso. A medida é preferir o de menor consumo entre os que atendem a especificação.',
                 'No fim da vida ele vira lixo eletrônico. A medida é entregar o aparelho velho à coleta de eletrônicos, e nunca ao lixo comum.'])),
    ('veiculo', r'\b(?:ve[íi]culo|hatch|SUV|picape|motocicleta|van\b|[ôo]nibus|caminh[ãa]o|autom[óo]vel)', dict(
        rotulo='veículos', duravel=True, garantia=True,
        ciclo='O ciclo começa na entrega e na vistoria do veículo, passa pelo uso, pela manutenção e pela troca do que quebrar e termina na devolução, com nova vistoria.',
        impacto=['O veículo queima combustível e solta gases. A medida é manter a revisão em dia e planejar as rotas.',
                 'A manutenção gera óleo, pneu e peça usada. A medida é a contratada dar o destino que a lei ambiental pede e guardar o comprovante.'])),
    ('transporte', r'\btransporte (?:de (?:servidor|passageir|aluno|pessoa)|escolar|adaptado|por aplicativo)', dict(
        rotulo='transporte de pessoas',
        ciclo='O ciclo começa no cadastro dos usuários, passa pelas viagens e pela conferência de cada uma e termina na entrega dos registros ao fim do contrato.',
        impacto=['As viagens queimam combustível e soltam gases. A medida é juntar pedidos no mesmo trajeto, quando der, e usar veículo com a manutenção em dia.'])),
    ('roupa', r'\b(?:lavagem de roupa|lavanderia|enxoval)\b', dict(
        rotulo='lavanderia',
        ciclo='O ciclo começa na coleta da roupa suja, passa pela lavagem, pela secagem e pela entrega da roupa limpa e termina na devolução do que for da prefeitura.',
        impacto=['A lavagem gasta água, energia e produto químico. A medida é a contratada tratar a água usada e cumprir a licença ambiental dela.'])),
    ('residuo', r'\b(?:lenha|res[íi]duo|entulho|sucata|coleta de lixo)\b', dict(
        rotulo='coleta e destino de resíduo',
        ciclo='O ciclo começa na separação do material, passa pela coleta e pelo transporte e termina no destino final, com comprovante.',
        impacto=['O transporte e o destino errado do material podem sujar o solo e a rua. A medida é exigir veículo coberto, limpeza do lugar depois da retirada e comprovante do destino.'])),
    ('jardim', r'\b(?:jardim|capina|ro[çc]ada|poda|grama|[áa]rea verde)\b', dict(
        rotulo='manutenção de jardim e área verde',
        ciclo='O ciclo se repete a cada serviço: corte, limpeza, retirada do que foi cortado e destino certo desse material.',
        impacto=['O serviço gera galho, folha e entulho. A medida é a contratada retirar tudo e dar destino certo, com preferência pelo reaproveitamento.',
                 'A máquina faz ruído e gasta combustível. A medida é trabalhar no horário combinado com a fiscalização.',
                 'A poda e a remoção de árvore podem depender de autorização ambiental, que precisa existir antes do serviço.'])),
    ('limpeza', r'\b(?:limpeza|higieniza[çc][ãa]o|conserva[çc][ãa]o)\b', dict(
        rotulo='limpeza e higienização',
        ciclo='O ciclo se repete a cada serviço: preparo do lugar, execução, conferência e entrega do comprovante.',
        impacto=['O serviço gasta água e produto químico. A medida é usar só a água necessária, avisar o lugar antes e aplicar apenas produto permitido para esse uso.'])),
    ('curso', r'\b(?:curso|treinamento|capacita[çc][ãa]o|palestra)\b', dict(
        rotulo='cursos',
        ciclo='O ciclo começa na inscrição, passa pelas aulas e pela avaliação e termina na entrega dos certificados.',
        impacto=['O curso quase não pesa no ambiente. Quando é a distância, evita deslocamento. O material fica em arquivo digital, para não gastar papel.'])),
    ('auditoria', r'\b(?:auditoria|consultoria|assessoria|projeto (?:b[áa]sico|executivo)|estudo t[ée]cnico|plano diretor)\b', dict(
        rotulo='serviço técnico especializado', intelectual=True,
        ciclo='O ciclo começa na reunião de início, passa pelas etapas do trabalho e pela conferência de cada produto e termina na entrega final aceita.',
        impacto=['O trabalho gera documento, e quase não pesa no ambiente. A medida é entregar em arquivo digital e imprimir só o que a lei pedir.'])),
    ('exame', r'\b(?:per[íi]cia m[ée]dica|exame|parecer m[ée]dico|consulta m[ée]dica)\b', dict(
        rotulo='pareceres, perícias e exames médicos',
        ciclo='O ciclo se repete a cada atendimento: encaminhamento, consulta, laudo e guarda do documento em sigilo.',
        impacto=['O atendimento pode gerar resíduo de serviço de saúde. A medida é a clínica separar e descartar esse resíduo como a vigilância sanitária manda.'])),
    ('som', r'\b(?:carro de som|trio el[ée]trico|sonoriza[çc][ãa]o|palco)\b', dict(
        rotulo='divulgação com som',
        ciclo='O ciclo se repete a cada ordem de serviço: gravação ou preparo, execução no roteiro e comprovação.',
        impacto=['O som alto incomoda. A medida é respeitar o limite de ruído e o horário permitido e baixar o volume perto de hospital, escola e templo.',
                 'O veículo gasta combustível. A medida é planejar o roteiro para não repetir rua.'])),
    ('imprensa', r'\b(?:clipping|not[íi]cia|jornal[íi]stic|publicidade|divulga[çc][ãa]o)\b', dict(
        rotulo='acompanhamento de notícias',
        ciclo='O ciclo se repete todo dia: busca, seleção, envio e arquivo do que foi enviado, até a entrega do arquivo completo no fim do contrato.',
        impacto=['O serviço é digital, sem papel e sem transporte. Por isso não há impacto ambiental que peça medida própria.'])),
    ('construcao', r'\b(?:cimento|areia|brita|bloco|ferro|cal hidratada|tijolo|telha|argamassa|p[óo] de pedra)\b', dict(
        rotulo='material de construção',
        ciclo='O ciclo começa na entrega e na guarda em lugar seco, passa pelo uso na obra pequena ou no conserto e termina no descarte da sobra e da embalagem como entulho.',
        impacto=['A sobra e a embalagem viram entulho. A medida é pedir só o necessário a cada entrega, guardar bem e levar o entulho a ponto autorizado.'])),
    ('epi', r'\b(?:capacete|cotoveleira|joelheira|colete|bota|luva de|uniforme|camiseta|fardamento|prote[çc][ãa]o individual)', dict(
        rotulo='equipamento de proteção', duravel=True, garantia=True,
        ciclo='O ciclo começa na entrega e na prova dos tamanhos, passa pelo uso e pela limpeza e termina na troca quando o equipamento perde a proteção, com descarte que impeça o reúso.',
        impacto=['O equipamento velho vira resíduo de plástico, espuma e tecido. A medida é inutilizar o que perdeu a proteção e mandar para reciclagem o que der.'])),
    ('insumo_saude', r'\b(?:sonda|lanceta|seringa|agulha|cateter|infus[ãa]o|sensor de glicose|transmissor|reservat[óo]rio de insulina|curativo|m[ée]dico.hospitalar|gaze)\b', dict(
        rotulo='insumos de saúde', validade=True,
        ciclo='O ciclo começa na entrega e na conferência do lote e da validade, passa pela guarda como o fabricante manda e pelo uso no paciente e termina no descarte como resíduo de serviço de saúde.',
        impacto=['O material usado é resíduo de serviço de saúde e pode contaminar. A medida é separar e descartar como a vigilância sanitária manda. O que fura ou corta vai em caixa rígida.',
                 'A embalagem gera lixo comum. A medida é separar papel e plástico limpos para reciclagem.'])),
    ('formula', r'\bp[óo], (?:at[ée] )?\d+ ?g|f[óo]rmula (?:alimentar|infantil)|dieta enteral', dict(
        rotulo='fórmulas alimentares', validade=True,
        ciclo='O ciclo começa na entrega e na conferência do lote e da validade, passa pela guarda em lugar seco e pela entrega mensal ao paciente e termina no descarte da embalagem.',
        impacto=['A embalagem vira lixo. A medida é separar a lata para reciclagem.',
                 'Produto vencido é desperdício. A medida é pedir a quantidade de cada entrega pelo consumo dos pacientes.'])),
    ('alimento', r'\b(?:caf[ée]|ra[çc][ãa]o|a[çc][úu]car|leite|f[óo]rmula|alimento|g[êe]nero|p[óo], (?:at[ée] )?\d+ ?g|biscoito|carne)\b', dict(
        rotulo='alimentos', validade=True,
        ciclo='O ciclo começa na entrega e na conferência do lote e da validade, passa pela guarda em lugar seco e pelo consumo, com o mais antigo saindo primeiro, e termina no descarte da embalagem.',
        impacto=['A embalagem vira lixo. A medida é separar para reciclagem o que puder ser reciclado.',
                 'Produto vencido é desperdício. A medida é pedir a quantidade de cada entrega pelo consumo e pelo espaço de guarda.'])),
]
OUTRO = dict(rotulo='objeto', ciclo='O ciclo começa na entrega e na conferência, passa pelo uso e termina no descarte certo.',
             impacto=['O uso gera embalagem e sobra. A medida é separar para reciclagem o que puder ser reciclado.'])


def familia(textos):
    """A família com mais itens. No empate vale a ordem da tabela."""
    pontos = [(sum(bool(re.search(p, t, re.I)) for t in textos), -k, nome, d) for k, (nome, p, d) in enumerate(FAMILIAS)]
    melhor = max(pontos)
    if not melhor[0]:
        return 'outro', dict(OUTRO)
    return melhor[2], dict(melhor[3])


def familia_da_compra(e, tp):
    nome, d = familia([i.texto for i in e.itens])
    if nome == 'veiculo' and tp == 'servico':       # veículo com motorista é transporte, e não aluguel
        nome, d = 'transporte', dict(next(x for n, _, x in FAMILIAS if n == 'transporte'))
    return nome, d


def para_aluguel(d):
    """No aluguel o bem volta para o dono, e o descarte é dele."""
    d['ciclo'] = 'O ciclo começa na entrega e na vistoria do bem, passa pelo uso e pela manutenção feita pela empresa e termina na devolução, com nova vistoria. O descarte no fim da vida é da empresa, que é a dona.'
    d['impacto'] = [i for i in d['impacto'] if not i.startswith('No fim da vida')] + ['O bem volta para a empresa e pode ser usado de novo. Com isso a prefeitura não gera lixo com o fim do aluguel.']


def tipo(e):
    """bem, servico, locacao ou imovel."""
    textos = ' '.join(i.texto for i in e.itens)
    unidades = ' '.join(i.unidade for i in e.itens)
    if e.norma(r'compra de produto'):
        return 'bem'
    if re.search(r'\b(?:aluguel|loca[çc][ãa]o)\b', textos, re.I) and re.search(r'terreno|im[óo]vel|galp[ãa]o|andar', textos, re.I):
        return 'imovel'
    if re.search(r'^(?:aluguel|loca[çc][ãa]o)\b', textos, re.I) or re.search(r'por \d+ meses', unidades):
        return 'locacao'
    if re.search(r'\b(?:4490|3390|449|339)\.?(?:0?30|0?32|0?52)', e.dotacao_bruta.replace('.', '')):
        return 'bem'
    return 'servico'


def pedaco(texto):
    """O começo do texto do item, até a primeira vírgula ou frase. É o nome curto dele."""
    t = re.sub(r'^Lote \d+\.\s*', '', texto)
    t = re.split(r'\.\s|:|,(?!\d)', t)[0].strip()
    return re.sub(r'\s+(?:número|tamanho|N\.?)\s*\S+$', '', t)


def para_que(e):
    """"os insumos da bomba Minimed 780G, da Medtronic": o aparelho ou o lugar a que o produto serve, com as palavras do motivo."""
    m = re.search(r'\b(?:insumos|peças|materiais|acessórios|consumíveis) d([ao]) ((?:[\wÀ-ú.-]+ ?){1,5}(?:, d[ao] [A-ZÀ-Ú][\wÀ-ú]+)?)', e.motivo.texto)
    return f', para {m.group(1)} {m.group(2).strip()}' if m else ''


def descreve_por_nome(e, tp, fam, srp):
    """Mudança 1: o objeto diz o nome de cada item, e nunca só a família e o número de itens."""
    from frase_da_solucao import junta, nomes as nomes_dos_itens
    if tp != 'bem' and len(e.itens) == 1:
        nomes = [re.sub(r'^(?:aluguel|loca[çc][ãa]o) (?:de|do|da) ', '', re.split(r'\.\s', e.itens[0].texto)[0], flags=re.I)]
        nomes = [nomes[0] if len(nomes[0]) > 1 and nomes[0][1].isupper() else nomes[0][:1].lower() + nomes[0][1:]]
    else:
        nomes = list(dict.fromkeys(nomes_dos_itens(e.itens)))
    marca = all(re.match(r'[A-ZÀ-Ú][\wÀ-ú.]*(?: [\wÀ-ú.]+){0,2} \(', n) for n in nomes)
    corpo = (fam['rotulo'] + ': ' if marca else '') + junta(nomes)
    lotes = {m.group(1) for i in e.itens if (m := re.match(r'Lote (\d+)', i.texto))}
    corpo += (f', em {len(lotes)} lotes' if len(lotes) > 1 else '') + para_que(e)
    if tp in ('locacao', 'imovel'):
        return 'Aluguel de ' + corpo
    verbo = 'compra' if tp == 'bem' else 'contratação'
    return f'Registro de preços para {verbo} de {corpo}' if srp else f'{verbo.capitalize()} de {corpo}'


def descreve(e, tp, fam):
    """O objeto em uma linha, com o verbo certo."""
    nomes = []
    for i in e.itens:
        inteiro = tp != 'bem' and len(e.itens) == 1
        p = re.split(r'\.\s', i.texto)[0] if inteiro else pedaco(i.texto)
        if p.lower() not in [n.lower() for n in nomes]:
            nomes.append(p)

    def baixa(s):
        return s if len(s) > 1 and s[1].isupper() else s[:1].lower() + s[1:]

    lotes = {m.group(1) for i in e.itens if (m := re.match(r'Lote (\d+)', i.texto))}
    if len(nomes) > 4:
        corpo = f'{fam["rotulo"]}, nos {len(e.itens)} itens da tabela' + (f', em {len(lotes)} lotes' if len(lotes) > 1 else '')
    else:
        corpo = baixa(nomes[0]) if len(nomes) == 1 else ', '.join(map(baixa, nomes[:-1])) + ' e ' + baixa(nomes[-1])
    if tp == 'bem':
        return 'Compra de ' + corpo
    if tp in ('locacao', 'imovel'):
        corpo = re.sub(r'^(?:aluguel|loca[çc][ãa]o) (?:de|do|da) ', '', corpo, flags=re.I)
        return 'Aluguel de ' + corpo
    return 'Contratação de ' + corpo
