"""Conta os prazos mais comuns de Contagem nas compras parecidas, por tipo de compra (produto ou serviço).

Uso: python3 usos.py     (mostra a tabela dos dois tipos)
O agente redator recebe a tabela do tipo da compra, e pode usar o prazo como sugestão, dizendo de onde veio.
Lê só casos/parecidas/ e a entrada dos casos. Não lê o resultado esperado.
"""
import collections
import functools
import os
import re
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
import separa_entrada  # noqa: E402

DIAS = r'(\d+)\s*(?:\([^)]*\)\s*)?(dias? (?:úteis|corridos)|horas)'
MESES = r'(\d+)\s*(?:\([^)]*\)\s*)?(meses|anos?)\b'
PRAZOS = {
    'vigência do contrato ou da ata': r'(?:prazo de vig[êe]ncia|vig[êe]ncia d[oa] (?:contrat\w+|ata))[^.;]{0,120}?' + MESES,
    'pagamento, depois da nota fiscal': r'pagamento[^.;]{0,140}?(?:prazo de|até)\s*' + DIAS,
    'entrega ou início, depois da ordem': r'(?:prazo (?:de|para)(?: a)? entrega|entrega(?:r|dos?)?|in[íi]cio (?:da execu\w+|dos? servi\w+))[^.;]{0,100}?(?:prazo de|até|é de|será de)\s*' + DIAS,
    'troca do que veio errado': r'(?:substitu\w+|troca\w*|corrigi\w+)[^.;]{0,160}?(?:prazo[^.;]{0,30}?|em até |de até )' + DIAS,
    'recebimento definitivo': r'definitiv\w+[^.;]{0,140}?(?:prazo de|até)\s*' + DIAS,
    'garantia do produto': r'garantia[^.;]{0,100}?(?:de|mínim\w+)\s*' + MESES,
}


def e_produto(entrada):
    return 'art. 40, § 1º' in ' '.join(map(str, entrada['lei']['normas_na_data_da_compra']))


@functools.lru_cache(maxsize=None)
def conta():
    saida = {b: {k: collections.Counter() for k in PRAZOS} for b in (True, False)}
    lidos, quantas = {True: set(), False: set()}, collections.Counter()
    for caso in separa_entrada.lista():
        d = separa_entrada.entrada(caso)
        t, b = ' '.join(d['texto_da_parecida'].split()), e_produto(d['entrada'])
        if not t or t in lidos[b]:          # a mesma compra parecida serve a dois casos
            continue
        lidos[b].add(t)
        quantas[b] += 1
        for nome, padrao in PRAZOS.items():
            c = collections.Counter()
            for n, u in re.findall(padrao, t, re.I):
                n, u = int(n), u.lower()
                if u.startswith('ano'):
                    n, u = n * 12, 'meses'
                c[f'{n} {u}'] += 1
            if c:
                saida[b][nome][c.most_common(1)[0][0]] += 1
    return quantas, saida


def tabela(entrada):
    """Só entra o prazo que aparece em 3 compras ou mais, e mais vezes do que qualquer outro."""
    b = e_produto(entrada)
    quantas, saida = conta()
    linhas = [f"Contagem de {quantas[b]} compras de {'produto' if b else 'serviço ou locação'} da prefeitura, de tipo parecido com esta."]
    for nome, c in saida[b].items():
        top = c.most_common(2)
        if top and top[0][1] >= 3 and (len(top) == 1 or top[0][1] > top[1][1]):
            linhas.append(f'- {nome}: {top[0][0]}, em {top[0][1]} das {sum(c.values())} compras em que o programa achou esse prazo')
    return '\n'.join(linhas)


if __name__ == '__main__':
    q, s = conta()
    for b in (True, False):
        print('PRODUTO' if b else 'SERVIÇO OU LOCAÇÃO', q[b])
        for nome, c in s[b].items():
            print('  ', nome, dict(c.most_common(5)))
