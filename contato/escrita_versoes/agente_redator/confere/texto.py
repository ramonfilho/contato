"""Preparo do texto do documento e leitura de números escritos no jeito brasileiro."""
import re
from collections import Counter


def sem_cabecalho(texto):
    """Tira cabeçalho e rodapé repetidos. Só olha as 7 primeiras e as 7 últimas linhas de cada página."""
    paginas = [p.split('\n') for p in texto.split('\f')]

    def molde(linha):
        return re.sub(r'\d+', '#', ' '.join(linha.split()))

    conta = Counter()
    for p in paginas:
        cheias = [x for x in p if x.strip()]
        conta.update({molde(x) for x in cheias[:7] + cheias[-7:]})
    repetidas = {m for m, n in conta.items() if len(paginas) >= 3 and n >= max(3, 0.4 * len(paginas))}
    linhas = []
    for p in paginas:
        cheias = [i for i, x in enumerate(p) if x.strip()]
        borda = set(cheias[:7] + cheias[-7:])
        for i, x in enumerate(p):
            if i in borda and (molde(x) in repetidas or re.match(r'^\s*(Página|Pág\.?|Folha)\s*:?\s*\d+', x)):
                continue
            if re.match(r'^\s*_{20,}\s*$', x):
                continue
            linhas.append(x.rstrip())
    return linhas


def fluxo(linhas):
    t = re.sub(r'\s+', ' ', ' '.join(linhas)).strip()
    # leitura de imagem troca o algarismo romano I por | ou l
    return re.sub(r'(inciso\s+)([|l]{1,3})(?![\wÀ-ú|])', lambda m: m.group(1) + 'I' * len(m.group(2)), t)


def trecho(t, ini, fim, folga=90):
    a, b = max(0, ini - folga), min(len(t), fim + folga)
    return ('...' if a else '') + t[a:b].strip() + ('...' if b < len(t) else '')


FIM_DE_FRASE = re.compile(r'(?<=[.;:!?])(?<!\bart\.)(?<!\barts\.)(?<!\bArt\.)(?<!\bn\.)(?<!\binc\.)\s+(?=[A-ZÀ-Ú0-9"“(•●-])')


def frase_de(t, ini, fim, antes=260, depois=200):
    """A frase em volta do achado, limitada em tamanho."""
    a, b = max(0, ini - antes), min(len(t), fim + depois)
    ant = [m.end() for m in FIM_DE_FRASE.finditer(t, a, ini)]
    seg = FIM_DE_FRASE.search(t, fim, b)
    return t[ant[-1] if ant else a: seg.start() if seg else b]


NUMERO = r'\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?'


def num(s):
    return round(float(s.replace('.', '').replace(',', '.')), 4)


DINHEIRO = re.compile(r'R\$\s*(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)(\s*(?:mil\b|milh[ãa]o|milh[õo]es|bilh[ãa]o|bilh[õo]es))?')
MULT = {'mil': 1e3, 'milh': 1e6, 'bilh': 1e9}


def valor(m):
    v = num(m.group(1))
    s = (m.group(2) or '').strip()
    for k, f in MULT.items():
        if s.startswith(k):
            return round(v * f, 2)
    return v


UNIDADES = {'zero': 0, 'um': 1, 'uma': 1, 'dois': 2, 'duas': 2, 'três': 3, 'tres': 3, 'quatro': 4, 'cinco': 5, 'seis': 6,
            'sete': 7, 'oito': 8, 'nove': 9, 'dez': 10, 'onze': 11, 'doze': 12, 'treze': 13, 'quatorze': 14, 'catorze': 14,
            'quinze': 15, 'dezesseis': 16, 'dezessete': 17, 'dezoito': 18, 'dezenove': 19, 'vinte': 20, 'trinta': 30,
            'quarenta': 40, 'cinquenta': 50, 'cinqüenta': 50, 'sessenta': 60, 'setenta': 70, 'oitenta': 80, 'noventa': 90,
            'cem': 100, 'cento': 100, 'duzentos': 200, 'duzentas': 200, 'trezentos': 300, 'trezentas': 300,
            'quatrocentos': 400, 'quatrocentas': 400, 'quinhentos': 500, 'quinhentas': 500, 'seiscentos': 600,
            'seiscentas': 600, 'setecentos': 700, 'setecentas': 700, 'oitocentos': 800, 'oitocentas': 800,
            'novecentos': 900, 'novecentas': 900}
ESCALAS = {'mil': 1000, 'milhão': 10**6, 'milhao': 10**6, 'milhões': 10**6, 'milhoes': 10**6, 'bilhão': 10**9, 'bilhões': 10**9}


def _inteiro(palavras):
    total = parte = 0
    for p in palavras:
        if p in UNIDADES:
            parte += UNIDADES[p]
        elif p in ESCALAS:
            total += (parte or 1) * ESCALAS[p]
            parte = 0
        elif p not in ('e', 'de'):
            return None
    return total + parte


def extenso(s):
    """Lê um número por extenso. Devolve None quando há palavra que não é número."""
    p = re.findall(r'[a-zà-ú]+', s.lower())
    if not p or not any(x in UNIDADES or x in ESCALAS for x in p):
        return None
    if p[-2:] == ['por', 'cento']:
        return _inteiro(p[:-2])
    centavos = 0
    if p[-1] in ('centavo', 'centavos'):
        p = p[:-1]
        cortes = [i for i, x in enumerate(p) if x in ('reais', 'real')]
        if cortes:
            centavos, p = _inteiro(p[cortes[-1] + 1:]), p[:cortes[-1] + 1]
        else:
            centavos, p = _inteiro(p), []
    if p and p[-1] in ('reais', 'real'):
        p = p[:-1]
    inteiro = _inteiro(p) if p else 0
    if inteiro is None or centavos is None:
        return None
    return round(inteiro + centavos / 100, 2)


LEI = re.compile(r'(?i)\b(?:arts?\.|artigos?|§+|incisos?|lei(?: complementar)?|decretos?|portaria|rdc|preg[ãa]o|processo|dispensa|inexigibilidade|concorr[êe]ncia|contrato'
                 r'|item|linha|parecer|anexo|parte|p[áa]ginas?)\s*(?:municipal |federal |n[º°.]* ?)*\d[\d./-]*[º°]?(?:\s*(?:,|e|a)\s*\d[\d./-]*[º°]?)*'
                 r'|\b\d{1,2}/\d{1,2}/\d{2,4}\b|https?://\S+')


def sem_lei(t):
    """O texto sem os números de lei, artigo, processo, item e data."""
    return LEI.sub(' ', t)
