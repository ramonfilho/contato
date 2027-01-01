"""Conta os prazos mais usados nas compras parecidas de Contagem, por tipo de compra, e tira da compra parecida o prazo que falta.

A tabela USO sai desta contagem. Rode python3 usos.py para refazer, e o teste compara as duas.
"""
import collections
import glob
import os
import re

from numeros import extenso

PASTA = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'casos', 'parecidas')
PRAZOS = {
    'vigencia': r'vig[êe]ncia[^.;]{0,120}?(\d+)\s*(?:\([^)]*\)\s*)?(meses|anos?)',
    'pagamento': r'pagamento[^.;]{0,140}?(?:prazo de|até)\s*(\d+)\s*(?:\([^)]*\)\s*)?(dias? (?:úteis|corridos))',
    'troca': r'(?:substitu\w+|troca\w*|corrigi\w+)[^.;]{0,160}?(?:prazo[^.;]{0,30}?|em até |de até )(\d+)\s*(?:\([^)]*\)\s*)?(dias? (?:úteis|corridos))',
    'definitivo': r'definitiv\w+[^.;]{0,140}?(?:prazo de|até)\s*(\d+)\s*(?:\([^)]*\)\s*)?(dias? (?:úteis|corridos))',
    'garantia': r'garantia[^.;]{0,100}?(?:de|mínim\w+)\s*(\d+)\s*(?:\([^)]*\)\s*)?(meses|anos?)',
}
NOMES = {'bem': 'de produto', 'servico': 'de serviço', 'locacao': 'de aluguel'}
# {tipo: {prazo: (número, em quantas compras aparece, quantas trazem esse prazo)}}. Refeito por python3 usos.py
USO = {'bem': {'vigencia': (12, 8, 8), 'pagamento': (30, 6, 9), 'troca': (5, 4, 8), 'definitivo': (5, 4, 8), 'garantia': (12, 3, 3)},
       'todas': {'vigencia': (12, 15, 18), 'pagamento': (30, 11, 17), 'troca': (5, 5, 11), 'definitivo': (5, 4, 10), 'garantia': (12, 3, 3)},
       'servico': {'vigencia': (12, 6, 8), 'pagamento': (30, 3, 6)},
       'locacao': {'pagamento': (30, 2, 2)}}


def tipo_da_parecida(texto):
    """bem, servico, locacao ou imovel. O começo do arquivo diz o objeto, e o resto desempata."""
    comeco = texto[:260].lower()
    if re.search(r'\bloca[çc][ãa]o\b', comeco):
        return 'imovel' if re.search(r'andar|im[óo]vel|terreno|pr[ée]dio', comeco) else 'locacao'
    t = texto[:6000].lower()
    pontos = {'bem': len(re.findall(r'\baquisi[çc]|\bfornecimento\b|\bcompra de\b|\bprodutos?\b|\bmateria(?:l|is)\b', t)),
              'servico': len(re.findall(r'\bservi[çc]os?\b|\bcredenciamento de\b', t))}
    return max(pontos, key=pontos.get)


def conta():
    """{tipo ou 'todas': {prazo: Counter}}, sem contar duas vezes a compra parecida que serve a dois casos."""
    saida, lidos = collections.defaultdict(lambda: {k: collections.Counter() for k in PRAZOS}), {}
    for f in sorted(glob.glob(os.path.join(PASTA, '*.txt'))):
        with open(f, encoding='utf-8') as g:
            t = ' '.join(g.read().split())
        corpo = t[-20000:]      # o começo cita o caso, e muda mesmo quando a compra é a mesma
        if corpo in lidos:
            continue
        lidos[corpo] = tipo = tipo_da_parecida(t)
        for nome, padrao in PRAZOS.items():
            c = collections.Counter()
            for n, u in re.findall(padrao, t, re.I):
                n = int(n) * (12 if u.lower().startswith('ano') else 1)
                c[f'{n} {"meses" if u.lower()[0] in "ma" else u.lower()}'] += 1
            if c:
                for grupo in (tipo, 'todas'):
                    saida[grupo][nome][c.most_common(1)[0][0]] += 1
    return lidos, saida


def tabela():
    """O prazo mais comum de cada tipo. Só entra o que aparece em duas compras ou mais e não empata."""
    saida = {}
    for grupo, prazos in conta()[1].items():
        for nome, c in prazos.items():
            top = c.most_common(2)
            if top and top[0][1] > 1 and (len(top) == 1 or top[1][1] < top[0][1]):
                saida.setdefault(grupo, {})[nome] = (int(top[0][0].split()[0]), top[0][1], sum(c.values()))
    return saida


def origem(tipo, prazo):
    """(número, frase que diz de onde ele veio)."""
    grupo = tipo if prazo in USO.get(tipo, {}) else 'todas'
    n, x, y = USO[grupo][prazo]
    onde = f'compras {NOMES[grupo]} de Contagem' if grupo != 'todas' else 'compras de Contagem'
    return n, f'sugestão: é o prazo mais comum em {onde}, em {x} de {y} compras lidas'


# ------------------------------------------------------------------ o prazo que a compra parecida traz
def _bate(n, por_extenso):
    return ' '.join(por_extenso.split()).lower() == extenso(int(n))


def validade_da_parecida(texto):
    """A validade mínima na entrega. O número e o extenso têm de bater, para não copiar erro."""
    t = ' '.join(texto.split())
    for m in re.finditer(r'(?:prazo mínimo de|no mínimo(?: de)?) (\d+) ?% \((\w+) por cento\) (?:de validade|do seu prazo de validade)', t, re.I):
        if _bate(m.group(1), m.group(2)):
            return f'{m.group(1)}% ({m.group(2).lower()} por cento) da validade dada pelo fabricante'
    for m in re.finditer(r'validade(?: na data da entrega)? (?:mínima de|não poderá ser inferior a) (\d+)(?: \((\w+)\))? meses(, ou a dois terços do prazo total recomendado pelo fabricante)?', t, re.I):
        if not m.group(2) or _bate(m.group(1), m.group(2)):
            return f'{m.group(1)} ({extenso(int(m.group(1)))}) meses' + (', ou dois terços do prazo total recomendado pelo fabricante' if m.group(3) else '')
    return ''


def reposicao_da_parecida(texto):
    """(número, unidade) do prazo para trocar o bem alugado que parou, ou None."""
    t = ' '.join(texto.split())
    for m in re.finditer(r'substitui\w*[^.;]{0,120}?prazo máximo de (?:até )?(\d+) \(([\w ]+)\) (horas|dias úteis|dias corridos)', t, re.I):
        if _bate(m.group(1), m.group(2)):
            return int(m.group(1)), m.group(3).lower()
    return None


if __name__ == '__main__':
    lidos, c = conta()
    print(f'{len(lidos)} compras parecidas lidas', collections.Counter(lidos.values()))
    for grupo in c:
        for k, v in c[grupo].items():
            print(f'{grupo}, {k}: ' + ', '.join(f'{a} em {b}' for a, b in v.most_common(4)))
    print('USO =', tabela())
