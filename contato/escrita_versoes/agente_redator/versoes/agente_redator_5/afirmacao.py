"""MUDANÇA 4. Afirmação sem origem em frase sem número, sem IA.

Três casos, e o que o programa faz em cada um:
1) O texto diz como a quantidade foi feita ("resulta da soma do que cada secretaria precisa"), e o pedido não diz.
   A frase sai. Se nenhuma pergunta trata da base, o lugar fica aberto e a pergunta entra em primeiro.
2) A quantidade é um consumo por mês vezes os meses, e nem o pedido nem o documento dizem de onde vem o consumo.
   O lugar da base fica aberto, e a pergunta entra em primeiro.
3) O texto cria uma regra que tira dinheiro da empresa (desconto, glosa, período que não se paga), e o pedido não a traz.
   Se a compra parecida traz a mesma regra, a frase ganha a origem. Se não traz, a regra sai e o lugar fica aberto.
Frase que cita a lei ou que já tem a origem ao lado não entra na conta.
"""
import re

import textos as tx
import lista_curta
import origem

JEITO = re.compile(r'\b(?:quantidades?|quantitativos?|dimensionamento|distribuic\w+|consumo|media|demanda)\b[^.]{0,60}?'
                   r'\b(result\w+|vem d\w+|veio d\w+|vieram d\w+|decorre\w*|baseia\w*|considerou|foi (?:feit|calculad|definid|dimensionad|informad|estimad|obtid)\w*'
                   r'|foram (?:feit|calculad|definid|dimensionad|informad|estimad|obtid)\w*|e a soma|reflete\w*|(?<!fazem )(?<!faz )parte d\w+) (.+)')
# palavra que diz o método. Ela precisa estar no pedido
METODO = r'\b(soma|levantamento|historico|media|pesquisa|contagem|registros?|estudo|consumo anterior|projecao|estatistica)\b'
TIRA = re.compile(r'nao ser(?:a|ao) pag|descontad|\bdesconto\b|\bglosa')
FORA = re.compile(r'\bmulta|cessionaria|\bdano|saldo|desconto (?:minimo|de \d[\d,]*%|obtido|sobre|da proposta|vencedor|ofertado)|percentual de desconto|maior desconto|por item|intervalo|disputa|acompanhar|conferir')
# o que faz do desconto um corte: a falta da empresa
CASTIGO = r'\batras|\bfalta\b|descumpr|inexecu|irregular|\bsem (?:o|a|os|as) |\bquando\b|incomplet|a favor d'
REGRA_LA = r'retencao ou glosa|glosa (?:no pagamento|proporcional)|nao ser(?:a|ao) pag|sera descontad[oa] (?!da garantia)'
FALTA = r'nao (?:for |seja )?(?:executad|realizad|prestad|atendid)|nao estiver disponivel|indisponivel|em desacordo|em parte'
BASE_PERGUNTADA = r'base|origem|demanda|levantamento|pacientes|senhas|quantidade|litros|numero de|nucleos|impressoras|pilhas|1\.500, 2\.000'


def frases(texto):
    """(início, fim, frase) de cada frase fora de tabela e de título."""
    p = 0
    for linha in texto.split('\n'):
        if '|' not in linha and not re.match(r'\s*\d+\.\s+[A-ZÀ-Ú ]+$', linha):
            a = re.match(r'\s*(?:\d+(?:\.\d+)*\.?\s+|[a-z]\)\s+)?', linha).end()
            cortes = [a] + [m.end() for m in re.finditer(r'(?<=[A-Za-zà-ú)\]0-9])[.;]\s+(?=[A-ZÀ-Ú])', linha) if m.end() > a] + [len(linha)]
            for i, f in zip(cortes, cortes[1:]):
                if linha[i:f].strip():
                    yield p + i, p + f, linha[i:f]
        p += len(linha) + 1


def _mesma_regra(frase, fontes):
    """A compra parecida desconta do pagamento o serviço não executado? Tarefa de fiscal que só cita a palavra glosa não conta."""
    return bool(re.search(FALTA, tx.limpo(frase)) and re.search(REGRA_LA, fontes.parecida))


def _aberta(frase):
    """A regra sem origem vira lugar aberto, com o caso que ela trata."""
    f = frase.strip().rstrip('.')
    for padrao in (r'^(?:Os?|As?)?\s*(.+?) não ser(?:á|ão) pag', r'^Serão descontad\w+, na proporção, (?:os?|as?) (.+)$', r'^Não serão pag\w+ (.+)$',
                   r'^Quando (?:os?|as?) (.+?), haverá (?:retenção ou )?glosa'):
        if m := re.search(padrao, f):
            quem = m.group(1).strip()
            return f'{quem[0].upper() + quem[1:]}: [ABERTO: se é pago ou descontado]. '
    return ''


def _desconto_da_disputa(t, fontes):
    """Na compra por maior desconto, "com o desconto" é o preço da proposta, e não um corte no pagamento. A frase precisa falar do desconto da proposta."""
    if 'desconto' not in tx.limpo(str(fontes.entrada['forma_da_compra'])) or re.search(r'nao ser(?:a|ao) pag|descontad|\bglosa|' + CASTIGO, t):
        return False
    return bool(re.search(r'desconto (?:\w+ ){0,3}(?:ofertad|oferecid|vencedor|propost|obtid|contratad|registrad|aplicad|licitante)|\b(?:com|considera\w*) o desconto\b(?! d[aeo] )', t))


def _do_texto_padrao(frase, fontes):
    """A frase é uma obrigação copiada do texto padrão ou da compra parecida, e não uma afirmação sobre esta quantidade?"""
    alvo = tx.raizes(frase)
    return len(alvo) >= 6 and max((len(alvo.intersection(r)) for r in [tx.raizes(x) for x in fontes.formato] + fontes.janelas), default=0) >= .7 * len(alvo)


def _solta(frase):
    return not re.search(r'\(sugestão|\bart(?:s|igos?)?\b\.?|\bLei\b|Decreto|\[ABERTO', frase)


def acha(docs, fontes):
    """[{'documento', 'inicio', 'fim', 'frase', 'caso', 'conserto'}] das afirmações sem apoio no pedido."""
    saida = []
    ditos = fontes.pedido
    pedido4 = {x[:4] for x in tx.raizes(ditos)}
    for doc, texto in docs.items():
        for a, b, frase in frases(texto):
            t = tx.limpo(frase)
            # a origem vai uma vez: a frase que continua a regra já explicada na mesma linha não conta
            linha = texto[texto.rfind('\n', 0, a) + 1:a]
            if not _solta(frase) or '(sugestão' in linha:
                continue
            m = JEITO.search(t)
            if m and not re.search(r'\d', t) and not re.search(r'valor|preco|pagamento|fila|multiplica|dividid|cotac', t):
                predicado = m.group(2)
                metodo = [x for x in re.findall(METODO, m.group(1) + ' ' + predicado) if not re.search(rf'\b{x}', ditos)]
                # a soma vale quando o motivo traz os números de cada item
                if len(re.findall(r'\d+', str(fontes.entrada['pedido']['motivo']))) > len(fontes.entrada['pedido']['itens']):
                    metodo = [x for x in metodo if x != 'soma']
                palavras = {x[:4] for x in tx.raizes(predicado)}
                apoio = len(palavras & pedido4) / max(1, len(palavras))
                if (metodo or apoio < .5) and not _do_texto_padrao(frase, fontes):
                    saida.append({'documento': doc, 'inicio': a, 'fim': b, 'frase': frase.strip(), 'caso': 'como a quantidade foi feita', 'conserto': 'sai'})
            elif TIRA.search(t) and not FORA.search(t) and not _desconto_da_disputa(t, fontes) and len(t.split()) > 3 and not re.search(REGRA_LA, ditos):
                la = _mesma_regra(frase, fontes)
                saida.append({'documento': doc, 'inicio': a, 'fim': b, 'frase': frase.strip(), 'caso': 'regra que tira pagamento',
                              'conserto': 'ganha a origem' if la else 'fica aberta'})
    return saida


def consumo_sem_base(docs, fontes):
    """(texto do consumo, unidade) quando consumo por mês x meses é a quantidade e ninguém diz de onde ele vem."""
    if re.search(r'consumo medio|levantamento|historico|media de .{0,40}periodo|de \d\d/\d\d/\d{4} a \d\d/\d\d/\d{4}', fontes.pedido):
        return None
    quantidades = {float(str(i.get('quantidade')).replace(',', '.')) for i in fontes.entrada['pedido']['itens'] if re.fullmatch(r'[\d.,]+', str(i.get('quantidade')))}
    m = re.search(r'(\d+) ([a-z]+) (?:em media )?por mes', fontes.pedido)
    if not m or not any(float(m.group(1)) * n in quantidades for n in (3, 6, 12, 24, 36)):
        return None
    rotulos = [tx.limpo(r) for t in docs.values() for r in re.findall(r'\[ABERTO(?: \d+)?: ?([^\]]*)\]', t)]
    if any(re.search(BASE_PERGUNTADA, r) and not re.search(r'preco|valor|dotac', r) for r in rotulos):
        return None
    return m.group(1), m.group(2)


def nome_da_parecida(docs, fontes):
    nome = str((fontes.entrada.get('compra_parecida') or {}).get('compra', '')).split(',')[0]
    numero = re.search(r'\d+', nome)
    for t in docs.values():
        for s in tx.sugestoes(t):
            if origem.tipo(s['origem']) == 'compra parecida' and numero and re.search(rf'\b{numero.group()}\b', s['origem']):
                return s['origem'].split(', ')[0]
    return nome


def _poe_na_frente(pergs, texto):
    """A pergunta da base entra em primeiro. Com a lista cheia, sai a última."""
    return ([(0, 'quantidade', texto)] + pergs)[:lista_curta.MAXIMO]


def conserta(docs, caso, lista, assuntos):
    """Devolve (docs, lista, assuntos, registro)."""
    docs, fontes = dict(docs), origem.Fontes(caso)
    registro = {'afirmacoes': [], 'consumo_sem_base': []}
    achados = acha(docs, fontes)
    pergs = [(p[0], a, p[2]) for p, a in zip(lista_curta.le(lista), assuntos)]
    pela_base = any(a == 'quantidade' for _, a, _ in pergs)
    nova = None
    for x in sorted(achados, key=lambda x: (x['documento'], -x['inicio'])):
        t = docs[x['documento']]
        antes, depois = t[:x['inicio']], t[x['fim']:]
        if x['caso'] == 'como a quantidade foi feita':
            troca = '' if pela_base else 'A quantidade foi definida assim: [ABERTO 0: base da quantidade]. '
            if not pela_base:
                nova = 'Como se chegou à quantidade de cada item? (a) levantamento de cada unidade (b) consumo de meses anteriores (c) outra base. Informe os números.'
        elif x['conserto'] == 'ganha a origem':
            f = x['frase'].rstrip()
            troca = f"{f.rstrip('.')} (sugestão: {nome_da_parecida(docs, fontes)}). "
        else:
            troca = _aberta(x['frase'])
        if not depois.strip() or depois.startswith('\n'):
            troca = troca.rstrip()
        docs[x['documento']] = antes + troca + depois
        registro['afirmacoes'].append({k: x[k] for k in ('documento', 'frase', 'caso', 'conserto')} | {'linha': antes.count('\n') + 1})
    if registro['afirmacoes']:
        docs = {d: re.sub(r'(?<=\S) +(?=\n|\Z)', '', t) for d, t in docs.items()}
    if falta := consumo_sem_base(docs, fontes):
        n, u = falta
        escrito = f'{int(n):,}'.replace(',', '.')
        for d, t in docs.items():
            for a, b, frase in frases(t):
                if re.search(rf'\b{n} {u} por mes', tx.limpo(frase)) and not re.search(r'[x=]', tx.limpo(frase).replace('maximo', '')):
                    corte = frase.rstrip()
                    docs[d] = t[:a] + corte + ('' if corte.endswith('.') else '.') + ' A base desse consumo é: [ABERTO 0: base do consumo mensal].' + (' ' if t[b:b + 1] not in ('\n', '') else '') + t[b:]
                    registro['consumo_sem_base'].append({'documento': d, 'linha': t.count('\n', 0, a) + 1, 'frase': corte})
                    break
        if registro['consumo_sem_base']:
            unidade = {'mes': 'mês'}.get(u, u)
            nova = f'De onde vem o consumo de {escrito} {unidade} por mês? (a) registros do contrato anterior (b) levantamento de cada unidade (c) outra base, informando qual'
    if nova:
        pergs = _poe_na_frente(pergs, nova)
    marcada = ''.join(f'{n}. [{a}] {t}\n' for n, a, t in pergs)
    docs, texto, info = lista_curta.fecha(docs, marcada)
    return docs, texto, info['assuntos'], registro
