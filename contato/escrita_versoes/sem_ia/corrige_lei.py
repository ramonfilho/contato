"""Corrige a lei citada com número errado antes de entregar, e registra o que corrigiu. Não usa IA.

Tudo o que é norma certa, revogada ou trocada sai da lista_da_lei.txt, lida na hora. O que a lista não resolve sozinha
fica como está e entra no registro como citação a conferir. Uso avulso: python3 corrige_lei.py DOCUMENTO.txt DD/MM/AAAA
"""
import datetime as dt
import functools
import os
import re
import sys

from mudancas import M

LISTA = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'lista_da_lei.txt')
NUMERO = r'(\d{1,3}(?:\.\d{1,4})+|\d{2,5})'
# revogadas que a lista_da_lei.txt não traz. Só entra norma conferida: a do Ministério da Agricultura foi apontada pelo juiz na medida 1
OUTRAS_REVOGADAS = {('6296', '2007'): ('12.031', '2024', dt.date(2024, 5, 28))}
NORMA = re.compile(r'\b(Lei Complementar|LC|Lei|Decreto)((?: Federal| Municipal| federal| municipal)?)( n[º°.o]{1,2})? ?' + NUMERO + r'(?:/(\d{2,5})\b)?')
# a frase conta o passado, e a norma antiga está certa nela
HISTORIA = re.compile(r'revogad|revogou|antig[ao]|anterior|na época|assinado|celebrado', re.I)
ART = r'arts?\. ?[\dº°]+(?:, (?:§ ?\d+º?|[IVXL]+\b|inciso [IVXL]+\b|parágrafo único|"[a-z]"|[a-z]\b))*'


def tipo_de(nome):
    return {'lei complementar': 'lc', 'lc': 'lc', 'lei': 'lei'}.get(nome.lower(), 'decreto')


def limpo(n):
    return n.replace('.', '')


@functools.lru_cache(maxsize=None)
def lista():
    """{'certas': {(tipo, número): (número escrito, ano)}, 'trocas': {(número, ano): (número, ano, desde)}, 'linhas': {...}}"""
    with open(LISTA, encoding='utf-8') as f:
        t = f.read()
    velhas, trocas = set(), {}
    parte = t.split('6.3 Normas que não podem ser a base')[1].split('6.4 Erros')[0]
    for linha in parte.split('\n'):
        antigas = re.findall(r'(\d[\d.]*)/(\d{4})', linha.split(':')[0])
        nova = re.search(r'(?:revogados? pelo|quando o) Decreto (\d[\d.]*)/(\d{4})', linha)
        velhas |= {(limpo(n), a) for n, a in antigas}
        if not nova or linha.startswith('EM DÚVIDA'):
            continue
        dia = re.search(r'(?:em|até) (\d{2})/(\d{2})/(\d{4})', linha)
        so_ate = re.search(r'Vale só para compra de (\d{4})', linha)
        desde = dt.date(int(dia.group(3)), int(dia.group(2)), int(dia.group(1))) if dia else dt.date(int(so_ate.group(1)) + 1, 1, 1) if so_ate else dt.date(int(nova.group(2)), 12, 31)
        for n, a in antigas:
            trocas[(limpo(n), a)] = (nova.group(1), nova.group(2), desde)
    certas = {}
    for m in NORMA.finditer(re.sub(r'(?i)decretos (municipais|federais)', 'Decreto', t)):
        n, a = limpo(m.group(4)), m.group(5)
        if a and len(a) == 4 and (n, a) not in velhas:
            certas.setdefault((tipo_de(m.group(1)), n), (m.group(4), a))
    for n, a in re.findall(r'(?<![\d/.])(\d[\d.]{2,})/(20\d\d)', t):      # "pelo Decreto 361/2021" e as listas de números
        if (limpo(n), a) not in velhas and ('lei', limpo(n)) not in certas and ('lc', limpo(n)) not in certas:
            certas.setdefault(('decreto', limpo(n)), (n, a))
    desde_quando = t.split('Decretos municipais: ', 1)[1].split('\n')[0]        # parte 6.5: "826 e 827 em 17/02/2023"
    for ns, a in re.findall(r'([\d. e]+) em \d\d/\d\d/(\d{4})', desde_quando):
        for n in re.findall(r'\d[\d.]*', ns):
            certas.setdefault(('decreto', limpo(n)), (n, a))
    certas[('lei', '14133')] = ('14.133', '2021')
    certas[('lc', '123')] = ('123', '2006')
    luxo = re.search(r'cita o Decreto (\d+) para bem comum e de luxo\. O certo é o Decreto (\d+)/(\d{4})', t)
    inciso = re.search(r'"art\. 6º, (X+I+), j" da Lei 14\.133\. O certo é o inciso (X+I+)', t)
    return {'certas': certas, 'trocas': trocas, 'velhas': velhas, 'luxo': luxo.groups() if luxo else None, 'inciso': inciso.groups() if inciso else None}


# assunto da frase, norma, começo do artigo certo, artigo escrito por inteiro, onde está na lista
ARTIGOS = [
    (r'(?:não fazer|não foi feito|dispensa\w*|faculta\w*|sem)[^.]{0,40}\bestudo', '832', r'4º', '4º, § 1º', 'parte 2.5'),
    (r'\bata\b[^.]{0,60}\b(?:vale|vig[êe]ncia|prazo)', '14133', r'8[2-6]', '84', 'parte 6.2'),
    (r'emergência[^.]{0,80}(?:dispensa|contrata)|dispensa[^.]{0,60}emergência', '14133', r'(?:75|72|23|24|6º)', '75, VIII', 'parte 6.2'),
    (r'exclusiv\w+ para (?:micro|pequena)', '123', r'4[4789]', '48, I', 'parte 6.1'),
]


def parece_14133(n):
    """Um algarismo a mais, a menos, trocado de lugar ou errado."""
    d, certo = limpo(n), '14133'
    if d == certo or not d.startswith('14') and sorted(d) != sorted(certo):
        return False
    if sorted(d) == sorted(certo):
        return True
    if len(d) == 5:
        return sum(a != b for a, b in zip(d, certo)) == 1
    longo, curto = (d, certo) if len(d) > 5 else (certo, d)
    return len(longo) - len(curto) == 1 and any(longo[:i] + longo[i + 1:] == curto for i in range(len(longo)))


def frase_em(t, ini, fim):
    a = max((m.end() for m in re.finditer(r'[.!?] (?=[A-ZÀ-Ú])|\n', t[:ini])), default=0)
    b = re.search(r'\. (?=[A-ZÀ-Ú])|\n|$', t[fim:]).start() + fim
    return t[a:b]


def corrige(texto, data):
    """(texto corrigido, [correções], [a conferir], número de citações). Cada correção é (de, para, motivo, frase)."""
    L, feitas, conferir, total = lista(), [], [], 0
    saida, pos = [], 0
    for m in NORMA.finditer(texto):
        total += 1
        nome, esfera, sinal, n, ano = m.group(1), m.group(2), m.group(3) or '', m.group(4), m.group(5)
        tipo, d, frase = tipo_de(nome), limpo(n), frase_em(texto, m.start(), m.end())
        novo_n, novo_ano, motivo, nome2 = n, ano, '', nome
        if tipo == 'lei' and parece_14133(n) and ano in (None, '2021', '21', '2020', '2022', '2023'):
            novo_n, novo_ano, motivo = '14.133', ano and '2021', 'A lei de licitações é a 14.133/2021 (lista, parte 3).'
        elif (tipo, d) in L['certas'] and ano and (d, ano) not in L['velhas'] and ano not in (L['certas'][(tipo, d)][1], L['certas'][(tipo, d)][1][2:]):
            certo = L['certas'][(tipo, d)][1]
            perto = len(ano) == 4 and sum(a != b for a, b in zip(ano, certo)) == 1 or len(ano) > 4
            if tipo != 'decreto' or perto:
                novo_ano, motivo = certo, f'A norma {n} é de {certo} (lista, partes 1 a 6).'
            else:           # pode ser outro decreto, com o mesmo número em outro ano
                conferir.append((m.group(), 'A lista traz esse número em outro ano, e pode ser outro decreto.', frase))
        elif ano and (d, ano) in L['trocas'] and not HISTORIA.search(frase):
            a, b, desde = L['trocas'][(d, ano)]
            if data >= desde:
                novo_n, novo_ano, motivo = a, b, f'O {n}/{ano} foi revogado pelo {a}/{b} (lista, parte 6.3).'
        elif d in {x for x, _ in L['velhas'] if x in ('8666', '10520')} and not HISTORIA.search(frase):
            vizinho = texto[max(0, m.start() - 45):m.end() + 25]
            if re.search(r'\bart', vizinho):
                conferir.append((m.group(), 'Lei revogada em 30/12/2023, citada com artigo. O artigo da lei nova é outro (lista, parte 6.3).', frase))
            else:
                novo_n, novo_ano, motivo = '14.133', '2021', f'A Lei {n} foi revogada em 30/12/2023 (lista, parte 6.3).'
        elif tipo == 'decreto' and L['luxo'] and d == L['luxo'][0] and re.search(r'de luxo', frase):
            novo_n, novo_ano, motivo = L['luxo'][1], ano and L['luxo'][2], 'O decreto do bem de luxo é o 827/2023 (lista, parte 6.4).'
        elif M >= 5 and (d, ano) in OUTRAS_REVOGADAS and data >= OUTRAS_REVOGADAS[(d, ano)][2]:
            novo_n, novo_ano, _ = OUTRAS_REVOGADAS[(d, ano)]
            motivo = f'O Decreto {n}/{ano} foi revogado pelo Decreto {novo_n}/{novo_ano}.'
        elif (tipo, d) not in L['certas'] and (d, ano) not in L['velhas']:
            conferir.append((m.group(), 'A norma não está na lista.', frase))
        novo = m.group()
        if motivo:
            novo = nome2 + esfera + sinal + ' ' + novo_n + (f'/{novo_ano}' if novo_ano else '')
            feitas.append((m.group(), novo, motivo, frase))
        saida += [texto[pos:m.start()], novo]
        pos = m.end()
    texto = ''.join(saida) + texto[pos:]
    texto, mais = _artigos(texto, L)
    return texto, feitas + mais, conferir, total


def _artigos(texto, L):
    feitas = []
    if L['inciso']:
        errado, certo = L['inciso']

        def troca(m):
            feitas.append((m.group(), m.group().replace(errado, certo), f'O inciso do termo de referência é o {certo} (lista, parte 6.4).', frase_em(texto, m.start(), m.end())))
            return m.group().replace(errado, certo)
        texto = re.sub(r'art\. 6º, (?:inciso )?' + errado + r'\b', troca, texto)
    for assunto, num, ok, certo, onde in ARTIGOS:
        norma = r'(?:Lei Complementar|LC|Lei|Decreto)(?: Municipal| Federal)?(?: nº)? ?' + (r'14\.133' if num == '14133' else num) + r'/\d{4}'

        def troca(m):
            art = m.group('a') or m.group('b')
            frase = frase_em(texto, m.start(), m.end())
            antes = frase[:frase.find(m.group())]
            numero = re.search(r'\d+º?', art).group()
            if re.fullmatch(ok, numero) or not re.search(assunto, antes, re.I):
                return m.group()
            novo = m.group().replace(art, 'art. ' + certo)
            feitas.append((m.group(), novo, f'O artigo que trata disso é o {certo} (lista, {onde}).', frase))
            return novo
        texto = re.sub(rf'(?:{norma}, (?P<a>{ART})|(?P<b>{ART}),? d[oa] {norma})', troca, texto)
    return texto, feitas


def registro(por_documento):
    """O texto do arquivo leis_corrigidas.txt. por_documento: {'termo': (correções, a conferir, total)}."""
    linhas = ['LEI CITADA COM NÚMERO ERRADO: O QUE O PROGRAMA CORRIGIU', 'A conferência usa a lista_da_lei.txt. Ela não usa IA.', '']
    for nome, (feitas, conferir, total) in por_documento.items():
        linhas.append(f'{nome}: {total} citações lidas, {len(feitas)} corrigidas, {len({c[0] for c in conferir})} fora do que a lista confere.')
        for de, para, motivo, frase in feitas:
            linhas += [f'  CORRIGIDO: "{de}" virou "{para}". {motivo}', f'    Frase: {frase[:220]}']
        vistos = set()
        for de, motivo, _ in conferir:
            if de not in vistos:
                vistos.add(de)
                linhas.append(f'  NÃO CORRIGIDO: "{de}". {motivo}')
        linhas.append('')
    return '\n'.join(linhas)


if __name__ == '__main__':
    d, m_, a_ = map(int, sys.argv[2].split('/'))
    with open(sys.argv[1], encoding='utf-8') as f:
        novo, feitas, conferir, total = corrige(f.read(), dt.date(a_, m_, d))
    print(registro({os.path.basename(sys.argv[1]): (feitas, conferir, total)}))
