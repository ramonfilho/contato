"""Contas, dinheiro e número por extenso."""
import datetime as dt
import re

NUM = r'\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?'
DINHEIRO = re.compile(r'R\$\s*(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)(\s*(?:mil\b|milh[õo]es|milh[ãa]o))?')
PALAVRA = {'um': 1, 'uma': 1, 'dois': 2, 'duas': 2, 'três': 3, 'quatro': 4, 'cinco': 5, 'seis': 6, 'sete': 7, 'oito': 8,
           'nove': 9, 'dez': 10}
UNIDADES = ['', 'um', 'dois', 'três', 'quatro', 'cinco', 'seis', 'sete', 'oito', 'nove', 'dez', 'onze', 'doze', 'treze',
            'quatorze', 'quinze', 'dezesseis', 'dezessete', 'dezoito', 'dezenove']
DEZENAS = ['', '', 'vinte', 'trinta', 'quarenta', 'cinquenta', 'sessenta', 'setenta', 'oitenta', 'noventa']
CENTENAS = ['', 'cento', 'duzentos', 'trezentos', 'quatrocentos', 'quinhentos', 'seiscentos', 'setecentos', 'oitocentos',
            'novecentos']


def num(s):
    return round(float(str(s).replace('.', '').replace(',', '.')), 4)


def dinheiros(s):
    saida = []
    for m in DINHEIRO.finditer(str(s)):
        v, escala = num(m.group(1)), (m.group(2) or '').strip()
        saida.append(round(v * (1000 if escala == 'mil' else 1e6 if escala else 1), 4))
    return saida


def brl(v):
    casas = 2 if abs(round(v, 2) - v) < 1e-9 else 3
    return 'R$ ' + f'{v:,.{casas}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def inteiro(v):
    """55780 vira 55.780, e 11747.5 vira 11.747,5."""
    s = f'{v:,.4f}'.rstrip('0').rstrip('.') if v != int(v) else f'{int(v):,}'
    return s.replace(',', 'X').replace('.', ',').replace('X', '.')


def _ate_mil(n):
    if n == 100:
        return 'cem'
    p = []
    if n >= 100:
        p.append(CENTENAS[n // 100])
        n %= 100
    if n >= 20:
        p.append(DEZENAS[n // 10])
        n %= 10
    if n:
        p.append(UNIDADES[n])
    return ' e '.join(p)


def extenso(n):
    n = int(n)
    if n == 0:
        return 'zero'
    grupos, saida = [], []
    while n:
        grupos.append(n % 1000)
        n //= 1000
    nomes = [('', ''), ('mil', 'mil'), ('milhão', 'milhões'), ('bilhão', 'bilhões')]
    for i in range(len(grupos) - 1, -1, -1):
        g = grupos[i]
        if not g:
            continue
        if i == 1 and g == 1:
            saida.append((g, 'mil'))
        else:
            saida.append((g, (_ate_mil(g) + ' ' + nomes[i][g > 1]).strip()))
    texto = saida[0][1]
    for k, (g, t) in enumerate(saida[1:], 1):
        ultimo = k == len(saida) - 1
        texto += (' e ' if ultimo and (g <= 100 or g % 100 == 0) else ' ') + t
    return texto


def feminino(texto):
    texto = re.sub(r'\bum\b(?! (?:milh|bilh))', 'uma', texto)
    texto = re.sub(r'\bdois\b(?! (?:milh|bilh))', 'duas', texto)
    return re.sub(r'(duz|trez|quatroc|quinh|seisc|setec|oitoc|novec)entos', lambda m: m.group(1) + 'entas', texto)


def reais_extenso(v):
    v = round(v, 2)
    reais, cent = int(v), int(round((v - int(v)) * 100))
    p = []
    if reais:
        t = extenso(reais)
        de = ' de' if re.search(r'(milhão|milhões|bilhão|bilhões)$', t) else ''
        p.append(f'{t}{de} {"real" if reais == 1 else "reais"}')
    if cent:
        p.append(f'{extenso(cent)} {"centavo" if cent == 1 else "centavos"}')
    return ' e '.join(p) or 'zero real'


def dias(n, tipo):
    """10, 'dias úteis' vira '10 (dez) dias úteis'."""
    return f'{n} ({extenso(n)}) {tipo}'


def data_br(s):
    m = re.search(r'(\d{2})/(\d{2})/(\d{4})', str(s))
    return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None


def soma_meses(d, n):
    mes = d.month - 1 + n
    ano, mes = d.year + mes // 12, mes % 12 + 1
    for dia in (d.day, 30, 29, 28):
        try:
            return dt.date(ano, mes, dia)
        except ValueError:
            continue
