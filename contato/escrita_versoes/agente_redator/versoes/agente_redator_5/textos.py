"""O que as três mudanças usam em comum: ler número com unidade, comparar assunto e achar as sugestões no documento."""
import functools
import os
import re
import sys
import unicodedata

AQUI = os.path.dirname(os.path.abspath(__file__))
VERSOES = os.path.dirname(AQUI)
BASE = os.path.dirname(VERSOES)
PRIMEIRA = os.path.join(VERSOES, 'agente_redator')          # só leitura
for p in (VERSOES, PRIMEIRA, os.path.join(BASE, 'confere')):
    if p not in sys.path:
        sys.path.insert(0, p)

NUMEROS = {'um': 1, 'uma': 1, 'dois': 2, 'duas': 2, 'tres': 3, 'quatro': 4, 'cinco': 5, 'seis': 6, 'sete': 7, 'oito': 8, 'dez': 10,
           'doze': 12, 'quinze': 15, 'vinte': 20, 'trinta': 30}
COMUNS = set('''para como pela pelo pelos pelas sera serao deve devem devera deverao esta este essa esse quando depois antes entre sobre todo
toda cada caso sem com que nao dos das uma uns por mais menos ate prazo contado contada contados contadas conforme feito feita feitos feitas
sugestao tambem outra outro pode podera poderao seja sejam partir quanto prestacao objeto empresa contratada contratado contratante municipio
prefeitura lei federal termo referencia numero minimo maximo exigir exigida exigido exigencia admitida admitido havera uso conta'''.split())


@functools.lru_cache(maxsize=4096)
def limpo(t):
    """Minúsculas, sem acento, sem o número por extenso entre parênteses, 05 vira 5 e 2.875 vira 2875."""
    t = t.lower().replace('º', ' ').replace('°', ' ').replace('ª', ' ')
    t = ''.join(c for c in unicodedata.normalize('NFD', t) if unicodedata.category(c) != 'Mn')
    t = re.sub(r'\s+', ' ', t)
    t = re.sub(r'(?<=\d)h(?=\d\d\b)', ':', t)
    t = re.sub(r'\b0?(\d{1,2}):00(?: ?(?:horas|hs?))?\b', r'\1h', t)
    t = re.sub(r'(\d) ?h\b', r'\1h', t)
    t = re.sub(r'(?<=\d)\.(?=\d{3}\b)', '', t)
    t = re.sub(r'\b0+(?=\d)', '', t)
    t = re.sub(r'(\d+(?:,\d+)?h?) ?(%?) ?\((?:[a-z ,-]+)\)', r'\1\2', t)
    t = re.sub(r'\b(' + '|'.join(NUMEROS) + r') (?=(?:\([^)]*\) )?(?:dias?|horas|meses|anos?|kits|balancas|por cento))',
               lambda m: f'{NUMEROS[m.group(1)]} ', t)
    return t.replace('decenal', '10 anos').replace('semestral', 'a cada 6 meses')


UNIDADE = r'(dias? uteis|dias? util|dias? corridos|dias?|horas?|h\b|meses|mes|anos?|%|por cento|kg|kits|balancas)'
VALOR = re.compile(r'(?<![\d,/.])(\d+(?:,\d+)?) ?' + UNIDADE)


def unidade(u):
    if u.startswith('dia'):
        return 'dia util' if 'ut' in u else 'dia corrido' if 'corrido' in u else 'dia'
    return {'hora': 'h', 'horas': 'h', 'por cento': '%', 'meses': 'mes', 'anos': 'ano'}.get(u, u)


def valores(t):
    """[(número, unidade, início, fim)] no texto já limpo. Um ano e 12 meses são o mesmo valor."""
    saida = []
    for m in VALOR.finditer(t):
        n, u = float(m.group(1).replace(',', '.')), unidade(m.group(2))
        if u == 'ano':
            n, u = n * 12, 'mes'
        saida.append((n, u, m.start(), m.end()))
    for m in re.finditer(r'parcela unica|unica parcela', t):
        saida.append((1, 'parcela unica', m.start(), m.end()))
    return saida


def mesmo_valor(a, b):
    """30 dias e 30 dias corridos são o mesmo prazo. 5 dias úteis e 5 dias corridos, não."""
    return a[0] == b[0] and (a[1] == b[1] or {a[1], b[1]} == {'dia', 'dia corrido'})


def tem_valor(v, lista):
    return any(mesmo_valor(v, x) for x in lista)


def raizes(t):
    return {re.sub(r'(?:s|es)$', '', w)[:6] for w in re.findall(r'[a-z]{4,}', limpo(t)) if w not in COMUNS}


ORIGEM = r'\(sugestão: ([^()]*(?:\([^()]*\)[^()]*)*)\)'
FIM_DE_FRASE = r'(?<=[a-zà-ú)\]0-9]{2})[.;]\s+(?=[A-ZÀ-Ú])'


def sugestoes(texto):
    """[{'inicio', 'fim', 'a', 'f', 'linha', 'trecho', 'frase', 'origem'}].
    O trecho vai do começo da linha, ou da sugestão anterior, até o aviso. A frase é a última do trecho."""
    saida = []
    for m in re.finditer(ORIGEM, texto):
        ini = texto.rfind('\n', 0, m.start()) + 1
        antes = [x.end() for x in re.finditer(ORIGEM, texto[ini:m.start()])]
        a = ini + (antes[-1] if antes else 0)
        pula = r'[\s.,;]*' if antes else r'\s*(?:\d+(?:\.\d+)*\.?\s+(?!\|)|[a-z]\)\s+)?'
        a += re.match(pula, texto[a:m.start()]).end()
        corte = [x.end() for x in re.finditer(FIM_DE_FRASE, texto[a:m.start()])]
        f = a + (corte[-1] if corte else 0)
        resto = re.match(r'(?:(?!' + FIM_DE_FRASE + r')[^\n])*', texto[m.end():]).group()
        saida.append({'inicio': m.start(), 'fim': m.end(), 'a': a, 'f': f, 'linha': texto.count('\n', 0, m.start()) + 1, 'depois': resto.strip(),
                      'trecho': texto[a:m.start()].strip(), 'frase': texto[f:m.start()].strip(), 'origem': m.group(1).strip()})
    return saida


# assunto de um prazo: a palavra que precisa estar perto do número, no documento e na origem
TEMAS = [
    ('recebimento definitivo', r'definitiv'), ('recebimento provisório', r'provisori'), ('regularização', r'regulariz|defesa'),
    ('troca', r'troca|substitu|corrig|corre[cs]|refaz|refeit|repara[rdc]|rejeit|lavad|defeito'), ('liquidação', r'liquida'),
    ('pagamento', r'\bpag(?:o|os|a|amento|ar)\b|contratual'), ('assinatura do contrato', r'assina'), ('validade', r'\bvalidade'),
    ('garantia', r'garanti'), ('vigência', r'vigencia|\bvale\b|\bcobre\b|contrato'), ('entrega', r'entreg|inicio|retirada|recolhi'),
    ('multa', r'multa'), ('atendimento a convocação', r'comparec|convoca'), ('documentos', r'document|informac'),
    ('aviso', r'comunic|avisar|motivo')]


def temas(frase):
    t = limpo(frase)
    return [n for n, p in TEMAS if re.search(p, t)]


# regra de sim ou não: o assunto precisa existir na origem, com a mesma resposta
SIM_OU_NAO = {
    'exigência de amostra': r'amostra', 'participação de consórcio': r'consorcio', 'subcontratação': r'subcontrat',
    'garantia da contratação': r'garantia (?:da contratac|de contratac|de execuc|contratual|a execuc|prevista n)|necessidade de garantia',
    'entrega em partes': r'entrega (?:e |sera )?(?:em partes|parcelada|fracionada)|fracionamento da entrega|entregues?[^.;]{0,80}parcialmente',
    'carta de solidariedade': r'carta de solidariedade', 'vistoria prévia': r'vistoria', 'cessão de crédito': r'cessao'}
NEGA = r'\bnao (?:sera|serao|havera|ha\b|se\b|e\b|haver|poder|pode)|vedad|\bvedac|dispensad|dispensa da garant|restringir|nao se aplica' \
       r'|\binadmi(?:t|ss)|nao (?:ficou|ficaram|foi|esta|restou) (?:demonstrad|comprovad|justificad)|\bnao (?:autoriz|admit|permit|exig|aceit)|\bproibi'


def respostas(t, assunto):
    """O que o texto limpo responde sobre o assunto: lista de sim (True) e não (False), uma por citação que dá resposta.
    A citação que só fala da participação, ou do que se poderá fazer, vale quando nenhuma outra responde."""
    votos, fracos = [], []
    for m in re.finditer(SIM_OU_NAO[assunto], t):
        antes = t[:m.start()]
        a = max(antes.rfind('. '), antes.rfind('; '), m.start() - 160) + 1
        d = re.search(r'[.;] ', t[m.end():m.end() + 160])
        f = re.sub(r'nao havera (?:objecao|impedimento|vedacao)', '', t[a:m.end() + (d.start() if d else 160)])
        if re.search(r'jurisprud|tribunal|acordao|em regra|decisao sobre|possibilidade ou nao|somente sera', f):      # a fonte comenta a regra geral, e não responde
            continue
        if re.search(NEGA, f):
            votos.append(False)
        elif re.search(r'exigid|admitid|permitid|\b(?:exige|admite|permite|autoriza)m?\b|devera', f):
            votos.append(True)
        elif re.search(r'poder|direito de solicitar|participacao|\bhavera\b|\bha\b', f):
            fracos.append(True)
    return votos or fracos
