"""Versão 5. A segunda conferência da sugestão que origem.py aceitou, sem IA.

origem.py acha o assunto e o valor na fonte. Este arquivo procura o que a desmente, e cada regra serve para qualquer compra:
  de_quem_e_o_texto      o texto padrão citado é o desta secretaria
  condicao_do_artigo     o artigo que só vale com uma condição: o pedido a cumpre?
  cota, numero_solto     os números da frase estão no pedido ou na fonte, e a conta fecha com a quantidade do item
  limite_da_lei          o número não fura o mínimo nem o máximo do artigo
  criterio               o critério de julgamento é o do pedido
  parte_sem_fonte        o motivo depois do "porque", a sigla e a segunda afirmação da frase também têm fonte
  diz_o_contrario        o "não" da frase é o "não" da fonte
Cada uma devolve o motivo da recusa, ou None.
"""
import re

import textos as tx
import leis

# ---------- texto padrão ----------

ORGAOS = (r'\bobras\b', r'\bsaude\b', r'\btranscon\b')


def de_quem_e_o_texto(frase, origem, fontes):
    """O nome do órgão, na frase ou na origem, é o do texto padrão desta compra?"""
    daqui = tx.limpo(fontes.nome_do_formato)
    for t in re.findall(r'texto padrao[^.;,]{0,60}', frase) + [tx.limpo(origem)]:
        if any(re.search(p, t) and not re.search(p, daqui) for p in ORGAOS):
            return 'o texto padrão citado é de outro órgão'
    return None


# ---------- o que o pedido diz ----------

DE_SERVICO = r'(?:aluguel|locacao|limpeza|manutencao|gravacao|curso|projeto|auditoria|transporte|servico|exame|parecer|pericia|lavagem|poda|hora|mes\b|diaria|vaga)'


def _pedido(fontes):
    return fontes.entrada['pedido']


def _itens(fontes):
    """{número do item: quantidade}, só dos itens com quantidade em número."""
    return {int(i['numero']): float(i['quantidade']) for i in _pedido(fontes)['itens'] if re.fullmatch(r'\d+(?:\.\d+)?', str(i.get('quantidade', '')))}


def e_servico(fontes):
    """A natureza da despesa diz: 33, 35, 36, 37 e 39 são serviço. Sem ela, o nome e a unidade do item dizem."""
    natureza = re.search(r'\b[34]\.?[34]\.?(?:90|91)\.?(\d\d)', str(_pedido(fontes).get('dotacao', '')))
    if natureza:
        return natureza.group(1) in ('33', '35', '36', '37', '39')
    return any(re.match(DE_SERVICO, tx.limpo(str(i[x]))) for i in _pedido(fontes)['itens'] for x in ('texto', 'unidade'))


def _reais(t):
    return [float(x.replace('.', '').replace(',', '.')) for x in re.findall(r'R\$ ?(\d[\d.]*,\d\d)', str(t))]


def uma_entrega(fontes):
    """True, False ou None, quando o pedido não diz."""
    n = str(_pedido(fontes).get('numero_de_entregas', ''))
    return None if n.startswith('VAZIO') else bool(re.match(r'1(?: \[|$|,)', n))


def entrega_imediata(fontes):
    """Entrega de uma vez, em até 30 dias da ordem (Lei 14.133, art. 6º, X)."""
    prazo = tx.valores(tx.limpo(str(_pedido(fontes).get('prazo_de_entrega_ou_inicio', ''))))
    vezes = {'dia util': 1.45, 'h': 1 / 24, 'mes': 30}
    dias = [v[0] * vezes.get(v[1], 1) for v in prazo if v[1] != '%']
    return bool(not e_servico(fontes) and uma_entrega(fontes) and dias and max(dias) <= 30)


def _forma(fontes):
    return tx.limpo(str(fontes.entrada['forma_da_compra']) + ' ' + str(fontes.entrada.get('base_legal', '')))


def valor_abaixo_de_um_quarto(fontes):
    ano = re.search(r'\d\d/\d\d/(\d{4})', str(fontes.entrada.get('data_da_compra', '')))
    limite = leis.DISPENSA.get(int(ano.group(1))) if ano else None
    precos = fontes.entrada['precos']
    total = _reais(precos.get('total_da_compra')) or [x for i in precos.get('por_item') or [] for x in _reais(i.get('total'))]
    return bool(limite and total and max(total) < limite[1] / 4)


def itens_ate_80_mil(fontes):
    totais = [_reais(i.get('total')) for i in fontes.entrada['precos'].get('por_item') or []]
    return bool(totais and all(t and max(t) <= 80000 for t in totais))


# (lei, artigo, inciso na origem, condição, o que falta). O inciso vazio vale para o artigo todo
CONDICOES = (
    ('14133', '70', r'\biii\b', lambda f: entrega_imediata(f) or valor_abaixo_de_um_quarto(f), 'o pedido não mostra entrega imediata nem valor baixo, e o inciso só vale assim'),
    ('14133', '95', r'\bi\b', lambda f: re.search(r'art\. 75, ii?\b', _forma(f)), 'a compra não é dispensa por valor'),
    ('14133', '95', r'\bii\b', entrega_imediata, 'o pedido não mostra entrega imediata e integral'),
    ('14133', '79', '', lambda f: 'credenciamento' in _forma(f), 'a compra não é credenciamento'),
    ('14133', '74', '', lambda f: re.search(r'inexigib|credenciamento', _forma(f)), 'a compra não é inexigibilidade'),
    ('14133', '75', '', lambda f: 'dispensa' in _forma(f), 'a compra não é dispensa'),
    ('14133', '107', '', lambda f: not uma_entrega(f), 'a compra tem uma entrega só, e o artigo é dos contratos contínuos'),
    ('LC123', '48', r'\bi\b', itens_ate_80_mil, 'o pedido não mostra que cada item fica em até R$ 80.000,00'),
    ('LC123', '48', r'\biii\b', lambda f: not e_servico(f), 'a cota é só para compra de bens, e esta é de serviço'),
)


def condicao_do_artigo(origem, norma, numeros, fontes):
    o = re.sub(r', (?:que|porque) .*', '', tx.limpo(origem))
    for lei, artigo, inciso, cumpre, falta in CONDICOES:
        if lei == norma and artigo in numeros:
            # do número do artigo até o artigo seguinte
            dele = re.split(r'\bart', re.split(rf'(?<!\d){artigo}(?!\d)', o, maxsplit=1)[-1])[0]
            if re.search(inciso, dele) and not cumpre(fontes):
                return falta
    return None


# ---------- números ----------

SEM_NORMA = re.compile(r'\b(?:arts?|artigos?|lei(?: complementar| federal)?|decreto(?: municipal| federal)?|resolucao|portaria|rdc|nbr|instrucao normativa|incisos?'
                       r'|itens?|subitens?|anexo|pregao|dispensa|processo|no?)\b\.?(?: [a-z]+){0,2} ?(?:no?\.? ?)?\d[\d./,-]*(?:(?:,| e|,? a) \d[\d./-]*)*'
                       r'|§§? ?\d+|,? de (?:19|20)\d\d\b|r\$ ?[\d.,]+|\d+[:/]\d+\S*|\d+ ?x ?\d+')


def _soltos(frase):
    """Os números da frase que não são prazo, porcentagem, dinheiro, norma nem número de item."""
    t = SEM_NORMA.sub(' ', frase)
    usados = [v[2:4] for v in tx.valores(t)]
    return [m.group() for m in re.finditer(r'(?<![\d.,/§-])\d+(?![\d/]|[.,-]\d|h\b)', t) if not any(a <= m.start() < b for a, b in usados)]


def cota(frase, fontes):
    """A cota se mede sobre a quantidade do item no pedido, e não sobre outro número da frase. Passa de 25%, não vale."""
    itens = _itens(fontes)
    item = re.search(r'\bitem (\d+)', frase)
    if item and int(item.group(1)) not in itens:
        return 'o pedido não tem esse item'
    totais = [itens[int(item.group(1))]] if item else list(itens.values())
    de = re.search(r'(?<![\d,.])\d+ d[aeo]s? (\d+)(?![\d,.]*\d)(?! ?%)', frase)
    if de and float(de.group(1)) not in totais:
        return 'a cota não foi feita sobre a quantidade do pedido'
    partes = [float(n) for n in _soltos(frase)]
    reservas = [n for n in partes if any(0 < n <= .25 * t for t in totais)]
    if any(n not in totais and n not in reservas and not any(n + r in totais for r in reservas) for n in partes):
        return 'o número da cota não fecha com a quantidade do pedido'
    for m in re.finditer(r'(?<![\d,.])(\d+(?:,(\d+))?) ?%', frase):
        v, casas = float(m.group(1).replace(',', '.')), len(m.group(2) or '')
        if v > 25:
            return 'a cota passa de 25%'
        if v < 25 and not any(abs(100 * r / t - v) < 10 ** -casas for r in reservas for t in totais):
            return 'a porcentagem da cota não fecha com a quantidade do pedido'
    return None


def numero_solto(frase, textos, fontes):
    """Número sem unidade de prazo: uma das fontes precisa trazê-lo ao lado de uma palavra da frase."""
    palavras = tx.raizes(frase)
    # "16 vans, que são 50% de 32": um número é a quantidade do pedido, e o outro é a conta dela
    contas = {y for p in re.findall(r'(\d+(?:,\d+)?)%', frase) for q in _itens(fontes).values() for y in (q, q * float(p.replace(',', '.')) / 100)}
    for n in _soltos(frase):
        if float(n) in contas:
            continue
        if not any(palavras.intersection(tx.raizes(t[max(0, m.start() - 70):m.end() + 70]))
                   for t in textos for m in re.finditer(rf'(?<![\d.,/]){n}(?![\d/]|[.,]\d)', t)):
            return f'a fonte não traz o número {n} para esse assunto'
    return None


def itens_da_compra(frase, fontes):
    """"Dividida em quatro itens": o pedido tem quatro?"""
    m = re.search(r'(?:dividid|separad|dividi|composta)\w* (?:em|por|de) (\w+) itens', frase)
    n = tx.NUMEROS.get(m.group(1)) or m.group(1).isdigit() and int(m.group(1)) if m else None
    return 'o pedido não tem esse número de itens' if n and n != len(_pedido(fontes)['itens']) else None


def limite_da_lei(vals, corpo):
    """O número da compra citada não pode furar o "não inferior a" nem o "nem superior a" do artigo citado ao lado."""
    minimo = [float(x.replace(',', '.')) for x in re.findall(r'nao (?:podera )?(?:ser )?inferior a (\d+(?:,\d+)?) ?%', corpo)]
    maximo = [float(x.replace(',', '.')) for x in re.findall(r'(?:nem|nao(?: podera)?(?: ser)?) superior a (\d+(?:,\d+)?) ?%', corpo)]
    for v in vals:
        if v[1] == '%' and (minimo and v[0] < min(minimo) or maximo and v[0] > max(maximo)):
            return 'o número fura o limite do artigo'
    return None


# ---------- critério de julgamento ----------

# critério e inciso do art. 33 da Lei 14.133
CRITERIOS = {'menor preco': 'I', 'maior desconto': 'II', 'melhor tecnica': 'III', 'tecnica e preco': 'IV', 'maior lance': 'V', 'maior retorno': 'VI'}


def qual_criterio(frase):
    return next((c for c in CRITERIOS if re.search(r'criterio|julgament|julgad', frase) and c in frase), None)


def criterio(frase, fontes):
    """O critério é o do pedido. Se o pedido não diz, só vale o menor preço, que é o comum. No credenciamento e na inexigibilidade não há disputa."""
    c = qual_criterio(frase)
    if 'sorteio' in frase and re.search(r'vencedor|criterio|julgament', frase) and 'credenciamento' not in _forma(fontes):
        return 'sorteio não é critério de julgamento'
    if not c:
        return None
    if re.search(r'credenciamento|inexigib', _forma(fontes)):
        return 'nesta forma de compra não há disputa de preço'
    ditos = [x for x in CRITERIOS if x in _forma(fontes)] or ['menor preco']
    return None if c in ditos else 'o critério de julgamento não é o do pedido'


# ---------- a frase inteira ----------

PORQUE = re.compile(r'\b(?:porque|pois|ja que|uma vez que|visto que)\b (.+)')
CORTE = re.compile(r'[.;|]|, (?:e|mas) |,? (?:porque|pois|quando|desde que|salvo|exceto|ja que|uma vez que|para que)\b|: (?=[^:]{40})')
CONHECIDAS = set('CEP CNPJ CPF IPCA INPC SICAF CND FGTS INSS ICMS ISS EPP PDF CRF CNDT SRP SUS ABNT NBR CNAE DANFE BDI'.split())


def _trazem(fontes, palavras):
    return sum(1 for x in palavras if x in fontes.raizes_do_pedido or x in fontes.raizes_da_parecida) / len(palavras)


def parte_sem_fonte(original, frase, fontes):
    """Uma parte da frase tem fonte, e a outra não? Olha as siglas, o motivo depois do "porque" e cada afirmação da frase."""
    for sigla in re.findall(r'\b[A-Z]{3,}\b', original):
        if sigla not in CONHECIDAS and not re.fullmatch(r'[IVXLC]+', sigla) and not original.isupper() and not re.search(rf'\b{re.escape(tx.limpo(sigla))}\b', fontes.pedido + ' ' + fontes.parecida):
            return f'nem o pedido nem a compra citada falam de {sigla}'
    motivo = PORQUE.search(frase)
    palavras = tx.raizes(motivo.group(1)) if motivo else ()
    if palavras and _trazem(fontes, palavras) < .6:
        return 'o motivo da frase não está no pedido nem na compra citada'
    partes = [p for p in map(tx.raizes, CORTE.split(frase)) if len(p) >= 3]
    if any(_trazem(fontes, p) < .5 for p in partes):
        return 'uma parte da frase não está no pedido nem na compra citada'
    return None


# ---------- o "não" ----------

# o que a lei responde sozinha, quando o pedido não diz. A outra resposta é decisão da prefeitura, e precisa de outra fonte
RESPOSTA_DA_LEI = {'96': ('garantia da contratação', False), '122': ('subcontratação', False), '15': ('participação de consórcio', True)}
NAO = re.compile(r'\bnao\b(?! (?:podera )?(?:ser )?(?:inferior|superior))|\bnem\b|\bvedad|\bvedac|\binadmi|\bproibid|\bproibir|\bnunca\b')
NAO_NAO = re.compile(r'\bnao (?:ha|havera|existe|e|sera) (?:vedac\w+|vedad\w+|impediment\w+|objec\w+|proibid\w+)')
DE_JEITO_NENHUM = re.compile(r',? ?\b(?:em|sob) (?:nenhuma hipotese|hipotese (?:alguma|nenhuma)),?')
# sem uma destas palavras, o pedaço só dá nome a um assunto ("da garantia da contratação") e não responde nada
RESPONDE = re.compile(r'\b(?:sera|serao|deve\w*|pode\w*|e|sao|ha|haja|havera|fica\w*|cabe\w*|vai|vao)\b|(?:exig|admit|permit|aceit|autoriz|obrig)')
SIM = re.compile(r'\b(?:sera|serao|devera|e|sao|ha|havera|fica|podera|pode)\b.{0,40}(?:exigid|admitid|permitid|aceit|autorizad|obrigatori)|\b(?:exige|admite|permite|aceita|autoriza)(?:-se|m)?\b')
QUASE_IGUAL, LONGE = .8, .4
PEDACO = re.compile(r'(?:\.(?!\d)|;|:|\||,(?!\d)|\b(?:porque|pois|quando|desde que|salvo|exceto|mas|caso|para|(?<!nao )(?<!-)se(?! (?:admit|exig|aceit|permit|aplic|autoriz)))\b)')
# palavra de ligação entre o "não" e o que ele nega: "não será aceito", "não poderá haver antecipação"
# a palavra que só diz sim ou não não conta como assunto do pedaço
MODO = {x[:6] for x in 'admite admitir permite permitir exige exigir aceita aceite aceito aceitar autoriza autorizado obriga obrigatorio sempre qualquer'.split()}
LIGA = r'(?:(?:se|sendo|deve|devera|sera|serao|ser|e|sao|ha|haja|havera|haver|pode|podera|poderao|for|forem|foi|estiver) ){0,2}'


def pedacos(texto):
    """[(raízes, resposta)] de cada pedaço do texto limpo. A resposta é 'não', 'sim', 'diz' (afirma sem dizer sim) ou None."""
    texto = DE_JEITO_NENHUM.sub(' nao ', NAO_NAO.sub(' ', texto))
    saida, inicio, sem_objeto, lista = [], 0, False, False
    for m in [*PEDACO.finditer(texto), None]:
        p = texto[inicio:m.start() if m else len(texto)]
        r = tx.raizes(NAO.sub(' ', re.sub(r'\b(?:vedad|vedac|inadmi|proibi)\w*', 'nao', p))) - MODO
        diz = 'não' if NAO.search(p) else 'sim' if SIM.search(p) else 'diz' if RESPONDE.search(p) else None
        # "é vedado: a) ...; b) ..." nega a lista inteira, e "não será aceito, na entrega, produto usado" nega o que vem depois da vírgula
        # "Antecipação de pagamento: não se admite" é um pedaço só
        if m and m.group() == ':' and diz is None and len(r) <= 3 and not lista:
            continue
        nega = diz == 'não'
        if diz is None and (lista or sem_objeto):
            diz = 'não'
        if r:
            saida.append((r, diz))
        if m:
            inicio, corte = m.end(), m.group()
            lista = corte != '.' and (lista or corte == ':' and nega)
            sem_objeto = corte == ',' and (sem_objeto or nega and not r)
    return saida


def negadas(texto):
    """(texto, {palavra: onde ela vem com "não" na frente}), como em "não excludente" e "não inferior"."""
    texto, onde = DE_JEITO_NENHUM.sub(' nao ', NAO_NAO.sub(' ', texto)), {}
    for m in re.finditer(rf'\bnao {LIGA}([a-z]{{5,}})', texto):
        # "caso não regularize" é uma condição, e não uma resposta
        if m.group(1)[:6] not in MODO and not re.match(r'(?:dev|hav|pod|est[aei]|sera|sej|for[ae])', m.group(1)) and not re.search(r'\b(?:caso|se|quando|que|quem)\b[^.;]{0,30}$', texto[:m.start()][-50:]):
            onde.setdefault(m.group(1)[:6], set()).add(m.start(1))
    return texto, onde


def diz_o_contrario(frase, da_fonte, peso=lambda x: 1):
    """O pedaço da fonte que mais se parece com o da frase responde o oposto? Se algum tão parecido diz o mesmo, não há briga."""
    for daqui, resposta in pedacos(frase):
        if len(daqui) < 2 or resposta is None:
            continue
        total = sum(map(peso, daqui))
        notas = [(sum(map(peso, daqui.intersection(r))) / total, len(r), len(daqui.intersection(r)), n) for r, n in da_fonte if n and len(daqui.intersection(r)) >= 2]
        nota = lambda *quais: max((x[0] for x in notas if x[3] in quais), default=0)     # noqa: E731
        if resposta == 'não':
            # a fonte pode negar com outras palavras. Por isso o "não" da frase só cai quando nenhum "não" da fonte chega perto do assunto
            if nota('sim') >= .6 and nota('não') < nota('sim') - .1 or len(daqui) >= 3 and nota('diz', 'sim') >= QUASE_IGUAL and nota('não') < LONGE:
                return 'a fonte afirma, e a frase nega'
            continue
        # o "não" de um pedaço comprido pode ser de outra coisa: ele só pesa quando mais da metade dele está na frase
        notas = [x for x in notas if x[3] != 'não' or x[1] <= 4 or 2 * x[2] > x[1]]
        melhor = max((x[0] for x in notas), default=0)
        if melhor >= .6 and all(x[3] == 'não' for x in notas if x[0] >= max(.6, melhor - .1)):
            return 'a fonte diz o contrário'
    return None


def perdeu_o_nao(frase, negadas_la):
    """Perto do mesmo assunto, a fonte só traz a palavra com "não" na frente, e a frase a traz sem ele."""
    texto, onde = negadas_la
    for x in re.finditer(r'\b[a-z]{5,}\b', frase):
        raiz = x.group()[:6]
        if raiz not in onde or re.search(NAO.pattern + r'|\bsem\b', frase[:x.start()]):
            continue
        outras = tx.raizes(frase) - {raiz} - MODO
        la = [m.start() for m in re.finditer(rf'\b{raiz}', texto)
              if len(outras.intersection(tx.raizes(texto[max(0, m.start() - 70):m.start() + 70]))) >= min(2, len(outras))]
        if la and onde[raiz].issuperset(la):
            return f'a fonte só diz "não" para "{x.group()}"'
    return None


def pela_lei_sozinha(frase, numeros):
    for artigo in numeros:
        if artigo in RESPOSTA_DA_LEI:
            assunto, certa = RESPOSTA_DA_LEI[artigo]
            ditas = tx.respostas(NAO_NAO.sub('admitida a', frase), assunto)
            if ditas and ditas[0] != certa:
                return f'a lei deixa a escolha sobre {assunto} para a prefeitura, e a origem não mostra a escolha'
    return None
