"""MUDANÇA 2. Compara os lugares abertos sem pergunta com a lista do que conferir, sem IA.

A ordem é a do guia (parte 4, letra e) e da especificação (itens 18 e 22): quantidade, preço, prazo, objeto e verba. Depois vêm
os avisos dos itens 23 a 27, 59 e 60, depois o horário, e por último o resto (validade da proposta, horário, cessão de crédito).
Passo a passo:
  1) o lugar que a resposta de uma pergunta já feita resolve entra nela ("Informe também a data do orçamento"), uma vez por pergunta
  2) se há menos de 5 perguntas, a lista é completada nessa ordem
  3) com 5 perguntas, um lugar dos quatro primeiros assuntos troca de lugar com um aviso ou com uma pergunta do resto
A pergunta sobre o gasto do ano não sai, porque ela protege o caminho da compra, que é o erro 5 do guia.
"""
import re

import lista_curta
import origem
import textos as tx

MAXIMO = lista_curta.MAXIMO
LIVRE = re.compile(r'\[ABERTO: ?([^\]]*)\]')

# nome, rótulo do lugar aberto, assunto na lista, posição na ordem, junta com a pergunta que fala de, pergunta nova
REGRAS = [
    ('ponto sem origem', r'^definir ', 'objeto', 5.5, None, None),      # o que origem.py abriu por não achar a origem
    ('quantidade mínima', r'quantidade mínima', 'quantidade', 0, None,
     'Qual é a quantidade mínima de cada pedido? (a) não há mínimo (b) há, e informo a quantidade'),
    ('pesquisa de preços', r'orçamento|pesquisas? de preços|da pesquisa|pesquisa de mercado|mapa de preços|menos de três preços|escolha dos fornecedores|preço da assinatura',
     'preço', 1, r'preço|cotaç|orçamento|estimativa|média|valor', None),
    ('validade na entrega', r'validade mínima na entrega', 'prazo', 2, None, None),
    ('início do atendimento', r'início do atendimento', 'prazo', 2, None,
     'Em quanto tempo, depois da assinatura, o atendimento começa? (a) no mesmo dia (b) em até 10 dias úteis (c) outro prazo'),
    ('entrega de cada etapa', r'produtos de cada etapa', 'objeto', 3, None,
     'O que a empresa entrega em cada etapa para receber o pagamento? (a) um relatório por etapa (b) outro produto, informando qual'),
    ('contagem das horas', r'contagem das horas', 'objeto', 3, None,
     'Como se conta a hora do serviço? (a) só o tempo com o som ligado (b) da saída à volta do veículo (c) outra regra'),
    ('regras do serviço', r'coberturas|cobertura do seguro|frequência da lavagem|rastreador|quilometragem|número de turmas|norma sanitária|tipo gourmet',
     'objeto', 3, None, None),
    ('base da quantidade', r'^base d[ao]', 'quantidade', 0, r'como se chegou|de onde vem', None),
    ('desconto', r'se é pago ou descontado', 'prazo', 3.2, None,
     'O que a prefeitura faz quando parte do serviço não é executada? (a) não paga essa parte, na proporção (b) paga e aplica multa (c) outra regra'),
    ('forma de pagamento', r'uma ou mais parcelas', 'prazo', 3.5, None,
     'Como será o pagamento? (a) em parcela única, no fim do serviço (b) em mais de uma parcela, informando quando (c) outro'),
    ('recebimento', r'prazo do recebimento', 'prazo', 3.5, None,
     'Em quanto tempo a prefeitura confere e recebe o serviço? (a) provisório em até 5 dias úteis e definitivo em até 10 dias úteis (b) outros prazos, informando quais'),
    ('liquidação', r'prazo de liquidação', 'prazo', 3.5, None,
     'Em quanto tempo sai a liquidação, depois da nota fiscal? (a) 10 dias úteis (b) 30 dias corridos (c) outro prazo'),
    ('dotação', r'dotação', 'verba', 4, r'dotaç|verba da União|classificação|fonte do recurso', 'Qual é a dotação desta compra, com a natureza da despesa e a fonte?'),
    ('prazo de entrega', r'prazo (?:de|da|do|para)(?: a| o)? (?:entrega|início|execução|conclusão)|primeira entrega', 'prazo', 2, None,
     'Em quanto tempo a empresa entrega ou começa, depois da ordem da prefeitura? (a) informo o prazo em dias úteis (b) informo a data (c) outro'),
    ('prazo de troca', r'prazo de (?:troca|garantia|regularização)', 'prazo', 5.9, None, 'Em quanto tempo a empresa troca o que vier com defeito? (a) 5 dias úteis (b) 10 dias corridos (c) outro prazo'),
    ('gasto do ano', r'gasto d[oe] (?:ano|\d{4})|já gasto', 'aviso', 4.5, None, 'Quanto já se gastou neste ano, por dispensa, com compras do mesmo ramo? (a) nada (b) outro valor'),
    ('laudo', r'laudo', 'aviso', 5, r'avaliação', None),
    ('plano anual', r'linha', 'aviso', 5, r'\bplano\b', None),
    ('estudo', r'estudo técnico|(?:justificativa|aprovação) do estudo|do estudo$', 'aviso', 5, r'\bestudo\b', 'Qual é o número do estudo técnico desta compra? (a) informo o número (b) não há estudo, e há justificativa aprovada (c) outro'),
    ('horário', r'horário', 'aviso', 6, r'horário', 'Em que dias e horário a prefeitura recebe a entrega ou o serviço? Informe os dias e as horas.'),
]
# o que o_que_e_exigido.txt marca como "não"
NAO_PEDE = r'data do or[çc]amento|valor e (?:a )?data da linha|multa|campo fixo'
# pergunta que pode dar lugar a outra, com a posição dela na ordem
CEDE = [(7, r'propost[ao].{0,30}(?:deve )?valer|validade (?:mínima )?da proposta|atestado'),
        # entre os avisos vale a ordem da especificação: plano (item 24), verba da União (25) e estudo (59 e 60)
        (5.1, r'verba da União'), (5, r'\bplano\b|\blinha \d+'), (5.2, r'estudo técnico|\bestudo\b')]
NAO_CEDE = r'já se gastou|já gastou|gasto de \d{4}|dotaç|classificação'
ARTIGO = {'mapa': 'o', 'prazo': 'o', 'valor': 'o', 'número': 'o', 'preço': 'o', 'valores': 'os', 'datas': 'as', 'fontes': 'as', 'coberturas': 'as', 'funções': 'as'}


def _com_artigo(rotulo):
    p = rotulo.split()[0].lower()
    return f"{ARTIGO.get(p, 'a')} {re.sub(r' e (datas?)', lambda m: f' e a{m.group(1)[4:]} {m.group(1)}', rotulo)}"


def _junta(itens):
    return itens[0] if len(itens) == 1 else ', '.join(itens[:-1]) + ' e ' + itens[-1]


def _validade(fontes):
    """As opções da validade mínima: a regra da compra parecida, quando ela tem uma, e outro prazo."""
    t = fontes.parecida
    if re.search(r'validade[^.;]{0,160}dois tercos do prazo', t):
        m = ' (a) dois terços do prazo dado pelo fabricante, como no '
    elif m := re.search(r'(\d{2}) ?% [^.;]{0,60}validade|validade[^.;]{0,120}?(\d{2}) ?%', t):
        m = f' (a) {m.group(1) or m.group(2)}% do prazo dado pelo fabricante, como no '
    nome = str((fontes.entrada.get('compra_parecida') or {}).get('compra', '')).split(',')[0]
    comeco = 'Qual é a validade mínima do produto na data da entrega?'
    return comeco + (f'{m}{nome} (b) outro prazo' if m else ' (a) 70% do prazo dado pelo fabricante (b) 60% desse prazo (c) outro prazo')


def _pergunta(regra, rotulos, fontes):
    nome, fixa = regra[0], regra[5]
    if nome == 'validade na entrega':
        return _validade(fontes)
    if nome == 'plano anual':
        so_valor = all(r.startswith('valor') for r in rotulos)
        return 'Quais são o valor e a data da linha desta compra no plano anual?' if so_valor else \
            'Qual é a linha desta compra no plano anual, com o valor e a data? (a) informo a linha (b) a compra não está no plano, e será pedida a aprovação do Secretário de Planejamento'
    if fixa:
        return fixa
    if nome == 'ponto sem origem' and all(r.startswith('definir se cabe ') for r in rotulos):
        return f"Nesta compra cabe {_junta([r[16:] for r in rotulos])}? (a) sim (b) não"
    if nome == 'ponto sem origem':
        return f"Falta {_junta(rotulos)}. O que vale nesta compra? (a) informo agora (b) não se aplica"
    lugares = _junta([_com_artigo(r) for r in rotulos])
    verbo = 'Quais são' if len(rotulos) > 1 or lugares.startswith(('os ', 'as ')) else 'Qual é'
    return f"{verbo} {lugares}? (a) informo agora (b) {'será feita nova pesquisa' if nome == 'pesquisa de preços' else 'não se exige'} (c) outro"


def _regra(rotulo):
    return next((r for r in REGRAS if re.search(r[1], rotulo, re.I)), None)


def livres(docs):
    """{rótulo: [documentos]} dos lugares abertos sem pergunta."""
    saida = {}
    for doc, t in docs.items():
        for m in LIVRE.finditer(t):
            saida.setdefault(m.group(1).strip(), []).append(doc)
    return saida


def _numera(docs, rotulos, n):
    for doc in docs:
        for r in rotulos:
            docs[doc] = re.sub(r'\[ABERTO: ?' + re.escape(r) + r'\]', f'[ABERTO {n}: {r}]', docs[doc])


def conserta(docs, caso, lista, assuntos):
    """lista: texto do o_que_conferir.txt. assuntos: o assunto que a IA deu a cada pergunta, na ordem. Devolve (docs, lista, registro)."""
    docs, fontes = dict(docs), origem.Fontes(caso)
    pergs = [{'n': p[0], 'assunto': a, 'texto': p[2], 'juntou': False} for p, a in zip(lista_curta.le(lista), assuntos)]
    registro = {'entrou_na_pergunta': [], 'pergunta_nova': [], 'trocou': [], 'ficou_sem_pergunta': []}
    grupos = {}
    for r in livres(docs):
        # nem a lei nem o formulário pedem no documento: não gasta pergunta (o_que_e_exigido.txt)
        if re.search(NAO_PEDE, r, re.I) or (not any(r in t for d, t in docs.items() if d == 'estudo') and re.search(r'linha', r)):
            continue
        if regra := _regra(r):
            grupos.setdefault(regra[0], (regra, []))[1].append(r)
    grupos = sorted(grupos.values(), key=lambda g: g[0][3])

    # 1) entra numa pergunta que já existe
    sobram = []
    for regra, rotulos in grupos:
        alvo = [p for p in pergs if regra[4] and not p['juntou'] and re.search(regra[4], p['texto'], re.I) and (regra[2] != 'preço' or p['assunto'] == 'preço')]
        if not alvo:
            sobram.append((regra, rotulos))
            continue
        p = max(alvo, key=lambda p: len(tx.raizes(' '.join(rotulos)) & tx.raizes(p['texto'])))
        fim = '' if p['texto'][-1] in '.?!' else '.'
        p['texto'] += f'{fim} Informe também {_junta([_com_artigo(r) for r in rotulos])}.'
        p['juntou'] = True
        _numera(docs, rotulos, p['n'])
        registro['entrou_na_pergunta'].append({'lugares': rotulos, 'pergunta': p['texto']})

    def entra(regra, rotulos):
        n = max([p['n'] for p in pergs] + [100]) + 1
        pergs.append({'n': n, 'assunto': regra[2], 'texto': _pergunta(regra, rotulos, fontes), 'juntou': True, 'pos': regra[3]})
        _numera(docs, rotulos, n)
        return pergs[-1]['texto']

    # 2) completa até 5
    resta = []
    for regra, rotulos in sobram:
        if len(pergs) < MAXIMO:
            registro['pergunta_nova'].append({'lugares': rotulos, 'pergunta': entra(regra, rotulos)})
        else:
            resta.append((regra, rotulos))
    # 3) troca o assunto menor pelo maior
    def cede(p):
        if p.get('pos') is not None or re.search(NAO_CEDE, p['texto'], re.I) or p['texto'].find('Informe também') > 0:
            return None
        return next((pos for pos, padrao in CEDE if re.search(padrao, p['texto'], re.I)), None)

    for regra, rotulos in resta:
        saem = [(cede(p), i) for i, p in enumerate(pergs) if cede(p) is not None and cede(p) > regra[3]]
        troca = saem and (regra[3] < 5 or max(saem)[0] >= 6)
        if not troca and regra[0] == 'ponto sem origem' and pergs:      # com as 5 ocupadas, entra na última
            p = pergs[-1]
            p['texto'] += ('' if p['texto'][-1] in '.?!' else '.') + f' Falta também {_junta(rotulos)}.'
            _numera(docs, rotulos, p['n'])
            registro['entrou_na_pergunta'].append({'lugares': rotulos, 'pergunta': p['texto']})
            continue
        if not troca:
            registro['ficou_sem_pergunta'] += rotulos
            continue
        velha = pergs.pop(max(saem)[1])
        nova = entra(regra, rotulos)
        registro['trocou'].append({'saiu': velha['texto'], 'entrou': nova, 'lugares': rotulos})

    final = ''.join(f"{p['n']}. [{p['assunto']}] {p['texto']}\n" for p in pergs)
    docs, texto, info = lista_curta.fecha(docs, final)
    com_regra = [r for g in grupos for r in g[1]]
    registro['ficou_sem_pergunta'] += [r for r in livres(docs) if r not in com_regra and not e_de_pessoa(r)]
    registro['assuntos'] = info['assuntos']
    return docs, texto, registro


def e_de_pessoa(rotulo):
    """Nome, cargo, matrícula, assinatura e a data dela. A data de um preço ou de uma linha do plano não é de pessoa."""
    if _regra(rotulo):
        return False
    return bool(re.search(r'nome|cargo|matr[íi]cula|assinatura e data|^assinatura|data d[ae] assin|^data$|identificação e data|CPF', rotulo, re.I))
