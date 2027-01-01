"""Corrige a lei citada com número errado, sem IA, antes de entregar o documento.

O que é certo vem da ../../lista_da_lei.txt: o ano de cada norma, a norma nova no lugar da revogada, o inciso de cada
assunto do estudo e do termo. Para saber se um artigo tem mesmo aquele parágrafo ou inciso, lê a base de normas que a
lista usa (parte 10 dela), pelo leitor do confere/.
Só troca quando existe um único conserto possível. O que parece errado e tem mais de um conserto fica anotado para uma pessoa.

corrige(texto, data) devolve (texto novo, correções, avisos).
"""
import datetime as dt
import functools
import os
import re
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(os.path.dirname(AQUI))
sys.path.insert(0, os.path.join(BASE, 'confere'))
import leis  # noqa: E402

HISTORIA = re.compile(r'revogad|revogou|antiga lei|substitu[ií]|deixou de valer|j[áa] n[ãa]o vale', re.I)


# ---------- o que a lista diz ----------

@functools.lru_cache(maxsize=None)
def lista():
    with open(os.path.join(BASE, 'lista_da_lei.txt'), encoding='utf-8') as f:
        return f.read()


@functools.lru_cache(maxsize=None)
def anos():
    """{('decreto' ou 'lei', número): ano}, só para o número que a lista cita com um ano só."""
    junta = {}
    for m in re.finditer(r'(?<![\d/,.])(\d{1,2}\.\d{3}|\d{2,4})/(\d{4})\b', lista()):
        tipo = re.findall(r'\b(Decreto|Lei Complementar|Lei|Leis|Decretos|Portaria|Dispensa|Preg[ãa]o)\b', lista()[max(0, m.start() - 70):m.start()])
        if tipo and tipo[-1].rstrip('s') in ('Decreto', 'Lei'):
            junta.setdefault((tipo[-1].rstrip('s').lower(), m.group(1).replace('.', '')), set()).add(m.group(2))
    for n, ano in re.findall(r'(\d[\d.]*) em \d\d/\d\d/(\d{4})', re.search(r'\n6\.5 .*?\n\n', lista(), re.S).group()):
        junta.setdefault(('decreto', n.replace('.', '')), set()).add(ano)
    junta[('lei', '14133')] = {'2021'}
    return {k: next(iter(v)) for k, v in junta.items() if len(v) == 1}


@functools.lru_cache(maxsize=None)
def trocas():
    """{(número, ano) revogado: ((número, ano) novo, desde quando)}, das linhas da parte 6.3."""
    saida = {}
    parte = re.search(r'\n6\.3 .*?\n\n', lista(), re.S).group()
    par = r'(\d[\d.]*)/(\d{4})'
    for linha in parte.replace('EM DÚVIDA: ', '').split('\n'):
        velhos = re.findall(par, re.split(r':|\. ', linha)[0])
        novo = re.search(r'(?:revogados? pelo Decreto |quando o Decreto )' + par, linha)
        if velhos and novo:
            for n, a in velhos:
                desde = leis.MUNICIPAIS_REVOGADOS.get((n.replace('.', ''), a)) or dt.date(2026, 1, 1)
                saida[n.replace('.', ''), a] = (novo.groups(), desde)
        atuais = re.search(r'Os atuais são o ' + par + ' e o ' + par, linha)
        if atuais and len(velhos) == 2:
            g = atuais.groups()
            saida[velhos[0]], saida[velhos[1]] = (g[:2], dt.date(2023, 12, 30)), (g[2:], dt.date(2023, 12, 30))
    return saida


# o assunto de cada inciso do art. 18, § 1º. O inciso é lido na parte 4 da lista, e o assunto é a palavra do título dela.
PALAVRA = {'Necessidade': r'necessidade da contrata', 'Previsão no plano': r'plano (?:de contrata\w+ )?anual',
           'Requisitos': r'requisitos', 'Quantidades': r'quantidades?|quantitativ', 'Levantamento': r'levantamento de mercado',
           'Estimativa do valor': r'estimativa d[oe] (?:valor|pre[çc]o)', 'Descrição da solução': r'solu[çc][ãa]o como um todo',
           'Dividir': r'parcelamento|parcelar', 'Resultados': r'resultados pretendidos', 'Providências': r'provid[êe]ncias',
           'Contratações ligadas': r'correlatas|interdependentes', 'Impactos': r'impactos? ambienta', 'Conclusão': r'posicionamento conclusivo|conclus[ãa]o'}


@functools.lru_cache(maxsize=None)
def incisos_do_estudo():
    saida = {}
    for titulo, inciso in re.findall(r'\nE\d+\. ([^\n]+)\n.*?\nNorma, ([IVX]+): ', lista(), re.S):
        for comeco, palavra in PALAVRA.items():
            if titulo.startswith(comeco):
                saida[inciso] = palavra
    return saida


# ---------- o que a base de normas diz ----------

@functools.lru_cache(maxsize=None)
def virou_paragrafo_primeiro():
    """{artigo: data} dos artigos da Lei 14.133 em que o parágrafo único passou a ser o § 1º."""
    saida, art = {}, None
    for x in leis.git('show', f"origin/main:{leis.BASE}/{leis.FEDERAIS['14133']}").split('\n'):
        if m := re.match(r'\W*Art\.?\s*(\d+)', x):
            art = m.group(1)
        if m := re.search(r'Parágrafo único transformado em § 1º.*?(\d\d)/(\d\d)/(\d{4})', x):
            saida[art] = dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    return saida


def norma_da(linha, m):
    """A norma da citação: a que vem depois ('art. 5º da Lei 14.133') ou a que vem colada antes ('Lei 14.133, de 2021, art. 5º')."""
    n = leis.norma_depois(linha, m.end())
    if n:
        return n
    antes = [x for x in leis.normas(linha[:m.start()])]
    if not antes:
        return None
    x, tipo, _, numero, ano = antes[-1]
    if not re.fullmatch(r'\s*(?:\([^)]{0,30}\))?\s*[,(]?\s*', linha[x.end():m.start()]):
        return None
    d = numero.replace('.', '')
    if tipo == 'lei' and d == '14133':
        return '14133'
    if tipo == 'lc' and d == '123':
        return 'LC123'
    return (d, ano) if tipo == 'decreto' and ano and (d, ano) in leis.decretos_municipais() else None


# ---------- o conserto ----------

def _normas(linha, data, troca, avisa):
    for m, tipo, esfera, n, ano in leis.normas(linha):
        d, frase = n.replace('.', ''), leis.frase_de(linha, m.start(), m.end())
        ini, fim = m.start(3), m.end(3)
        if tipo == 'lei' and esfera != 'municipal' and leis.quase_14133(n) and (not ano or ano[:4] in ('2021', '21')):
            troca(ini, fim, '14.133', 'número da lei de licitações')
            d = '14133'
        certo = anos().get((tipo, d))
        if ano and certo and ano not in (certo, certo[2:]) and not (tipo == 'decreto' and esfera == 'federal' and len(d) < 5):
            existe = tipo == 'decreto' and (d, ano) in leis.decretos_municipais() | set(trocas())
            if not existe:
                troca(m.start(5), m.end(5), certo, 'ano da norma')
                ano = certo
        if HISTORIA.search(frase):
            continue
        com_artigo = re.search(r'\bart', linha[max(0, m.start() - 60):m.end() + 25], re.I)
        velha = trocas().get((d, ano)) if tipo == 'decreto' else None
        if velha and data >= velha[1]:
            if com_artigo:
                avisa(m, f'Norma revogada, com artigo ao lado. A atual é o Decreto {velha[0][0]}/{velha[0][1]}, e o artigo muda.')
            else:
                troca(ini, fim, velha[0][0], 'norma revogada')
                troca(m.start(5), m.end(5), velha[0][1], 'norma revogada')
        if tipo == 'lei' and d in ('8666', '10520'):
            if com_artigo or '14.133' in frase:
                avisa(m, 'Lei revogada em 30/12/2023. A atual é a Lei 14.133/2021, e o artigo muda.')
            else:
                troca(ini, fim, '14.133', 'norma revogada')
                if ano:
                    troca(m.start(5), m.end(5), '2021', 'norma revogada')
        if tipo == 'decreto' and (d, ano) == ('826', '2023') and re.search(r'\bluxo\b', frase, re.I) \
                and not re.search(r'pre[çc]o', frase, re.I):
            troca(ini, fim, '827', 'o de bem comum e de luxo é o 827')
        if tipo == 'decreto' and esfera == 'municipal' and ano and len(ano) == 4 and (d, ano) not in leis.decretos_municipais():
            avisa(m, 'Decreto municipal que não está na base de normas.')


def _artigos(linha, data, troca, avisa):
    for m in leis.ARTIGO.finditer(linha):
        norma, art, resto = norma_da(linha, m), m.group(2), m.group(3) or ''
        par, inc, ali = leis.partes_do_artigo((m.group(1) or '') + ' ' + resto)
        if norma == '14133' and art == '6' and inc == 'XXXIII' and ali:
            i = linha.index('XXXIII', m.start())
            troca(i, i + 6, 'XXIII', 'o inciso do termo é o XXIII')
            continue
        # o inciso do art. 18, § 1º, é o do assunto da frase, quando a frase só tem um assunto e uma citação
        if norma in (None, '14133') and art == '18' and inc and (par == '1' or not par):
            frase = leis.frase_de(linha, m.start(), m.end())
            temas = [i for i, p in incisos_do_estudo().items() if re.search(p, frase, re.I)]
            uma_so = len(re.findall(r'\bart\w*\.?\s*18\b', frase)) == 1 and len(re.findall(r'(?<![\w/])[IVX]+(?![\w/])', resto)) == 1
            depois = re.match(r'\s*(?:,|e|a|ao)\s+[IVX]+\b', linha[m.end():])
            if len(temas) == 1 and uma_so and not depois and m.start(3) >= 0:
                j = re.search(r'(?<![\w/])[IVX]+(?![\w/])', resto)
                if par == '1' and temas[0] != inc:
                    troca(m.start(3) + j.start(), m.start(3) + j.end(), temas[0], 'inciso do assunto no art. 18, § 1º')
                    continue
                if not par and temas[0] == inc:
                    troca(m.start(3) + j.start(), m.start(3) + j.start(), '§ 1º, ', 'faltava o § 1º do art. 18')
                    continue
        if norma is None:
            continue
        a = leis.estrutura(leis.caminho_da(norma)).get(art, {})
        if par == '1' and '1' not in a and 'u' in a and (p := re.search(r'§\s*1\s*[º°o]?', resto)):
            troca(m.start(3) + p.start(), m.start(3) + p.end(), 'parágrafo único', 'o artigo só tem parágrafo único')
            continue
        falta = leis.existe(norma, art, par, inc, ali)
        if not falta:
            continue
        if par == 'u' and '1' in a:
            virou = virou_paragrafo_primeiro().get(art) if norma == '14133' else None
            p = re.search(r'par[áa]grafo\s+[úu]nico', resto, re.I)
            if virou and data < virou:
                continue        # na data da compra o nome ainda era parágrafo único
            if p and len(a) == 2 or p and virou:
                troca(m.start(3) + p.start(), m.start(3) + p.end(), '§ 1º', 'o parágrafo único virou § 1º')
                continue
        if inc and not par and inc not in a.get('0', {}):
            onde = [k for k, v in a.items() if inc in v]
            j = re.search(r'(?<![\w/])' + inc + r'(?![\w/])', resto)
            if len(onde) == 1 and j:
                nome = 'parágrafo único, ' if onde[0] == 'u' else f'§ {onde[0]}º, '
                troca(m.start(3) + j.start(), m.start(3) + j.start(), nome, 'o inciso fica no parágrafo')
                continue
        avisa(m, f'Na {leis.nome_da(norma)}, {falta}. Há mais de um conserto possível.')


def corrige(texto, data):
    linhas, feitas, avisos = [], [], []
    for linha in texto.split('\n'):
        # a segunda volta pega o artigo que só se lê depois de a norma ficar certa
        for passo in (_normas, _artigos):
            trechos = []

            def troca(i, f, novo, motivo):
                if linha[i:f] != novo and not any(i < t[1] and t[0] < f for t in trechos):
                    trechos.append((i, f, novo, motivo))

            def avisa(m, motivo):
                avisos.append({'trecho': leis.trecho(linha, m.start(), m.end(), 60), 'motivo': motivo})

            passo(linha, data, troca, avisa)
            for i, f, novo, motivo in sorted(trechos, reverse=True):
                nova = linha[:i] + novo + linha[f:]
                feitas.append({'antes': leis.trecho(linha, i, f, 45), 'depois': leis.trecho(nova, i, i + len(novo), 45), 'motivo': motivo})
                linha = nova
        linhas.append(linha)
    return '\n'.join(linhas), feitas, avisos


def data_da_compra(entrada):
    d, m, a = re.search(r'(\d\d)/(\d\d)/(\d{4})', str(entrada['data_da_compra'])).groups()
    return dt.date(int(a), int(m), int(d))
