"""A solução escrita com os dados da compra: os itens, a quantidade, o lugar e o motivo (mudança 2).

Nada aqui é frase pronta sobre a necessidade. O motivo entra com a frase do pedido, sem resumo, porque programa não resume com segurança.
"""
import re

from leitura import frases, maiuscula, minuscula, plural, ponto
from mudancas import M
from numeros import inteiro

PRECISA = (r'quebrad|não tem|não têm|falta|zerad|não há|não dá conta|não deu|sem (?:suporte|contrato|material|o serviço|roupa)|acab(?:ou|ando)|no fim\b|ruim|velh|atrasa|risco|'
           r'obriga|mandam|precisa|depende|acumula|exige|pede a|cai|para\.$')


def nomes(itens):
    """O nome de cada item. O número do fim só sai quando há irmãos: "Sensor 3" e "Sensor 4" viram um nome, e "Brita 0" fica."""
    curtos = [nome_curto(i.texto) for i in itens]
    return [c if curtos.count(c) > 1 or M < 1 else nome_curto(i.texto, True) for c, i in zip(curtos, itens)]


def nome_curto(texto, com_numero=False):
    """O nome do item sem código, sem tamanho e sem a especificação."""
    t = re.sub(r'^Lote \d+\.\s*', '', texto)
    t = re.sub(r'^(?:aluguel|loca[çc][ãa]o) (?:de|do|da) ', '', t, flags=re.I)
    marca = re.search(r',\s*(com (?:o |a |os |as )?(?:letreiro|logo|bras|estampa|arte)[^,]*)', t)
    t = re.split(r'\.\s|:|,(?!\d)', t)[0].strip()
    t = re.sub(r'\s+(?:MMT-\S+|[A-Z]{2,}-\d\S*)', '', t)
    t = re.sub(r'\s+(?:número|tamanho|N\.?)\s*\S+$', '', t)
    t = t if com_numero else re.sub(r'\s+\d+$', '', t)
    marca_propria = re.match(r'[\wÀ-ú.]+(?: [\wÀ-ú.]+){0,2} \(', t)       # "Ketocal (Danone)" é nome próprio
    return (t if marca_propria else minuscula(t)) + (', ' + marca.group(1) if marca else '')


def grupos(c):
    """[(nome, quantidade ou None, unidade)], com os itens de mesmo nome somados."""
    G = {}
    for n, i in zip(nomes(c.e.itens), c.e.itens):
        q, u = G.get(n, (0, i.unidade))
        G[n] = (None if q is None or i.quantidade is None else q + i.quantidade, u)
    return [(n, q, u) for n, (q, u) in G.items()]


def junta(xs):
    return xs[0] if len(xs) == 1 else ', '.join(xs[:-1]) + ' e ' + xs[-1]


def itens_da_compra(c, curto=False):
    """Os itens com a quantidade de cada um. Com muitos nomes diferentes, o total e os primeiros nomes."""
    e, G = c.e, grupos(c)
    if len(e.itens) == 1 and c.tipo != 'bem':       # serviço de um item só: o texto inteiro dele
        n = re.sub(r'^(?:aluguel|loca[çc][ãa]o) (?:de|do|da) ', '', re.split(r'\.\s', e.itens[0].texto)[0], flags=re.I)
        G = [(minuscula(n), G[0][1], G[0][2])]
    if len(G) > 4 and M >= 1 and curto:
        return f'os {len(e.itens)} itens da tabela'
    if len(G) > 4 and M < 1:
        us = {u for _, _, u in G}
        nomes = junta([n for n, _, _ in G[:3]])
        if len(us) == 1 and c.soma_q:
            return f'{inteiro(c.soma_q)} {plural(us.pop(), c.soma_q)}, nos {len(e.itens)} itens da tabela, entre eles {nomes}'
        return f'os {len(e.itens)} itens da tabela, nas quantidades dela, entre eles {nomes}'
    us = {u for _, _, u in G}
    if M >= 5 and len(G) > 1 and len(us) == 1 and (m := re.match(r'(veículo|equipamento|unidade) (por \d+ meses)', next(iter(us)))) and all(q for _, q, _ in G):
        return junta([f'{n} ({inteiro(q)})' for n, q, _ in G]) + f', todos {m.group(2)}'
    saida = []
    for n, q, u in G:
        if q is None:
            saida.append(n + ', na quantidade que a tabela deixa aberta')
        elif u in ('serviço', 'projeto') and q == 1:
            saida.append(f'{n} (1 {u})')
        elif q == 1 and u == 'unidade':
            saida.append(f'1 {n}')
        elif n.split()[0] == u.split()[0] and u != 'vaga':        # "2 licenças sem prazo", e não "2 licenças de licença sem prazo"
            saida.append(f'{inteiro(q)} {plural(u, q)} ' + n.split(' ', 1)[-1] if c.tipo == 'bem' else f'{n} ({inteiro(q)})')
        elif re.match(r'veículo por \d+ meses', u):
            saida.append(f'{inteiro(q)} {n}' if q == 1 else f'{n} ({inteiro(q)} {plural(u, q)})')
        elif u == 'mês':
            saida.append(f'{n}, por {inteiro(q)} {plural(u, q)}')
        elif c.tipo == 'bem' or c.tipo == 'locacao' or u == 'vaga':
            saida.append(f'{inteiro(q)} {plural(u, q)} de {n}')
        else:
            saida.append(f'{n} ({inteiro(q)} {plural(u, q)})')
    return junta(saida)


def necessidade(c, quantas=2):
    """A primeira frase do motivo, que diz para que serve, e a que mostra a falta. São as palavras do pedido."""
    fs = [f for f in (c.frases_do_motivo() if M >= 5 else frases(c.e.motivo.texto)) if not re.search(r'\bA conta\b|A quantidade é|Consumo do ano|O pedido é de|Vagas de|A média|[Ii]tem \d+,|São \d', f)]
    if not fs:
        return ''
    notas = [(len(re.findall(PRECISA, f, re.I)), -k, f) for k, f in enumerate(fs) if k] or [(0, 0, '')]
    uso = [f for f in fs if re.search(r'\b[Oo] item \d+ (?:é|serve|vai)', f)]        # diz para que serve cada item
    falta = max(notas)[2] if max(notas)[0] else ''
    escolhidas = [fs[0]] + [f for f in [falta] + uso if f and f != fs[0]]
    return ' '.join(ponto(f) for f in fs if f in escolhidas[:quantas + len(uso)])


def lugar(c):
    t = c.lugar_dito
    if M >= 5 and re.match(r'(?:Pela|Pelo|A distância|Na|No|Em|Um|Uma)\b', t):
        t = minuscula(t)
    if not t:
        return ''
    nome, varios = {'bem': ('Lugar da entrega', 'A entrega é'), 'servico': ('Lugar do serviço', 'O serviço é feito'), 'locacao': ('Lugar do bem', 'O bem fica'), 'imovel': ('Endereço do imóvel', 'O imóvel fica')}[c.tipo]
    partes = frases(t.split(':', 1)[-1])
    if len(partes) > 2:
        return f'{varios} em {len([p for p in partes if re.search(r"[0-9]", p)]) or len(partes)} endereços, listados na execução.'
    return f'{nome}: {t}.'


def verbo(c):
    if c.credenciamento:
        return 'credenciar todas as empresas que cumprem as exigências e dividir entre elas esta demanda:'
    return {'bem': 'comprar', 'servico': 'contratar', 'locacao': 'alugar', 'imovel': 'alugar'}[c.tipo]


def solucao(c, no_termo=True):
    o = f'A solução é {verbo(c)} {itens_da_compra(c)}.'
    m = re.search(r'por (\d+) \([^)]*\) meses', c.vigencia)
    dura = f' O contrato é de {m.group(1)} meses.' if m and 'mais comum' not in c.vigencia and m.group(1) + ' meses' not in o + c.cronograma else ''
    onde = lugar(c)
    # no estudo, o cronograma e o prazo vêm logo abaixo, na mesma parte
    P = [o + (' ' + onde if onde else '') + (' ' + c.cronograma.split(' O intervalo: ')[0] + dura if no_termo else '')]
    n = necessidade(c)
    if n:
        P.append(f'Ela atende a esta necessidade: {minuscula(n)}')
    produto = next((f for f in c.fatos['requisito'] if re.search(r'relatório|memorial|laudo', f)), '')
    if c.dados.get('intelectual') and produto:
        P.append(f'O trabalho segue o documento anexado ao pedido: {minuscula(ponto(produto))}')
    return P


def ciclo(c):
    """O ciclo da família, com o que os itens desta compra mudam nele."""
    t, itens = c.dados['ciclo'], ' '.join(i.texto for i in c.e.itens)
    if c.familia == 'limpeza':
        passo = 'limpeza e desinfecção' if re.search(r'higieniza', itens, re.I) else 'limpeza'
        t = f'O ciclo se repete a cada serviço: aviso ao lugar, {passo}, retirada da sobra, conferência e entrega do comprovante.'
    if c.familia == 'roupa' and re.search(r'(?:aluguel|loca[çc][ãa]o) de enxoval', itens, re.I):
        t = 'O ciclo começa na coleta da roupa suja, passa pela lavagem e pela secagem e termina na entrega da roupa limpa. O enxoval é alugado, e volta para a empresa no fim do contrato.'
    return t + eletronico(c)


def eletronico(c):
    """Aparelho no meio de insumo não vai para o resíduo de saúde."""
    m = re.search(r'\b(transmissor|medidor|monitor|bateria|pilha)', ' '.join(i.texto for i in c.e.itens), re.I)
    return f' O item "{m.group(1).lower()}" é eletrônico, e vai para a coleta de lixo eletrônico.' if m and c.familia == 'insumo_saude' else ''


# ------------------------------------------------------------------ no estudo
def lado_economico(c):
    if c.sem_custo or c.credenciamento:
        return ''
    q = itens_da_compra(c, curto=True)
    if c.sigilo:
        base = f'No lado econômico, o valor estimado para {q} fica em sigilo até o julgamento.'
    elif c.preco_diverge or not c.totais:
        base = f'No lado econômico, o valor estimado para {q} é {c.total_texto}.'
    else:
        base = f'No lado econômico, a estimativa é de {c.total_texto.split(" (")[0]} para {q}.'
    return base + (' A ata não obriga a comprar tudo, e a prefeitura só paga o que pedir.' if c.srp else ' O pagamento só sai depois da entrega aceita.')


def resultado(c):
    n = necessidade(c)
    return f'O resultado principal é resolver esta necessidade: {minuscula(n)}' if n else ''


def como_se_mede(c):
    q = itens_da_compra(c, curto=True)
    return 'Como se mede: ' + {'bem': f'entrega no prazo e especificação aceita pelo fiscal, para {q}', 'servico': f'cada serviço feito no prazo, registrado e aceito pelo fiscal, até esta quantidade: {q}',
                               'locacao': f'{q}, à disposição durante todo o aluguel, com troca do que parar', 'imovel': f'{q}, em uso durante o aluguel'}[c.tipo]
