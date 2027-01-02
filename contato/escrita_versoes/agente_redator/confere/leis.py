"""Lei, artigo e decreto citados: existem, valiam na data e falam daquilo?

A base é contato/dados/base_dos_decretos/ lida pelo origin/main, sem tocar em arquivo do repositório.
As normas revogadas e os valores por ano vêm da lista_da_lei.txt, parte 6.
"""
import datetime as dt
import functools
import os
import re
import subprocess

from texto import frase_de, trecho

REPO = os.environ.get('CONTATO_REPO', '/Users/ramonmoreira/Desktop/bring_data/contato')
BASE = 'contato/dados/base_dos_decretos'


def git(*args):
    return subprocess.run(['git', '-C', REPO, *args], capture_output=True, check=True).stdout.decode('utf-8', 'replace')


@functools.lru_cache(maxsize=None)
def arquivos_da_base():
    return git('ls-tree', '-r', '--name-only', 'origin/main', BASE).split('\n')


@functools.lru_cache(maxsize=None)
def decretos_municipais():
    return {m.groups() for f in arquivos_da_base() if (m := re.search(r'decretos_contagem/decreto_(\d+)_(\d{4})\.md$', f))}


@functools.lru_cache(maxsize=None)
def estrutura(caminho):
    """{artigo: {paragrafo: {inciso: set(alineas)}}}. O parágrafo '0' é o caput."""
    arts, art, par, inc = {}, None, '0', None
    for linha in git('show', f'origin/main:{BASE}/{caminho}').split('\n'):
        linha = linha.strip().lstrip('*').strip()
        if m := re.match(r'Art\.?\s*(\d+)\s*(?:-\s*([A-Z])\b)?', linha):
            art = m.group(1) + (f'-{m.group(2)}' if m.group(2) else '')
            arts.setdefault(art, {'0': {}})
            par, inc = '0', None
        elif art is None:
            continue
        elif m := re.match(r'§\s*(\d+)', linha):
            par, inc = m.group(1), None
            arts[art].setdefault(par, {})
        elif linha.startswith('Parágrafo único'):
            par, inc = 'u', None
            arts[art].setdefault(par, {})
        elif m := re.match(r'([IVXL]+)(?:\s*-\s*[A-Z])?\s*[-–—]\s', linha):
            inc = m.group(1)
            arts[art][par].setdefault(inc, set())
        elif (m := re.match(r'([a-z])\)\s', linha)) and inc:
            arts[art][par][inc].add(m.group(1))
    return arts


FEDERAIS = {'14133': 'leis_federais/lei_14133_2021.md', 'LC123': 'leis_federais/lei_complementar_123_2006.md'}
ANO_DA_LEI = {'14133': '2021', '8666': '1993', '10520': '2002', '8245': '1991', '8078': '1990', '12462': '2011',
              '12527': '2011', '6198': '1974', '123': '2006', '13709': '2018', '4320': '1964'}
REVOGADAS = {'8666': dt.date(2023, 12, 30), '10520': dt.date(2023, 12, 30), '12462': dt.date(2023, 12, 30)}
DECRETOS_FEDERAIS_REVOGADOS = {('12343', '2024'): (dt.date(2026, 1, 1), 'revogado pelo Decreto 12.807/2025'),
                               ('11871', '2023'): (dt.date(2025, 1, 1), 'valores de 2024, trocados pelo Decreto 12.343/2024')}
MUNICIPAIS_REVOGADOS = {('1478', '2010'): dt.date(2021, 10, 26), ('1573', '2011'): dt.date(2021, 10, 26),
                        ('844', '2023'): dt.date(2023, 3, 1), ('1160', '2019'): dt.date(2024, 10, 25),
                        ('1014', '2023'): dt.date(2026, 9, 9), ('1577', '2025'): dt.date(2026, 9, 9)}
DISPENSA = {2025: (125451.15, 62725.59), 2026: (130984.20, 65492.11), 2027: (137634.36, 68817.19)}

NORMA = re.compile(r'\b(Lei\s+Complementar|LC|Decreto[- ]Lei|Lei|Decreto)(\s+Federal|\s+Municipal)?\s*'
                   r'(?:de\s+Licita[çc][õo]es\s*)?(?:n[º°.o]{0,2}\.?\s*)?(\d[\d.]*\d|\d)'
                   r'(?:\s*(/|,\s*de\s+(?:\d{1,2}º?\s+de\s+\w+\s+de\s+)?)\s*(\d{1,6}))?', re.I)


def normas(t):
    for m in NORMA.finditer(t):
        tipo = m.group(1).lower()
        if tipo.startswith(('lei c', 'lc')):
            tipo = 'lc'
        elif tipo.startswith('decreto') and tipo.endswith('lei'):
            tipo = 'decreto-lei'
        yield m, tipo, (m.group(2) or '').strip().lower(), m.group(3), m.group(5)


def quase_14133(n):
    """14.333, 14.1333, 14.13: um dígito a mais, a menos ou trocado."""
    d = n.replace('.', '')
    if d == '14133' or not d.startswith('14') or n.count('.') != 1:
        return False
    if len(d) == 5:
        return sum(a != b for a, b in zip(d, '14133')) == 1
    longo, curto = (d, '14133') if len(d) > 5 else ('14133', d)
    return len(longo) - len(curto) == 1 and any(longo[:i] + longo[i + 1:] == curto for i in range(len(longo)))


HISTORIA = re.compile(r'revogad|revogou|diferentemente|ao contr[áa]rio|antiga lei|suprimiu|substituiu')


def confere_normas(t, data, achar):
    for m, tipo, esfera, n, ano in normas(t):
        d = n.replace('.', '')
        onde = trecho(t, m.start(), m.end())
        frase = frase_de(t, m.start(), m.end()).lower()
        if ano and len(ano) > 4:
            achar('3-lei', 'reprova', onde, f'Ano com dígito a mais na norma {n}/{ano}.', m.group())
        if tipo == 'lei' and esfera != 'municipal':
            if quase_14133(n) and (not ano or ano in ('2021', '21')):
                achar('3-lei', 'reprova', onde, f'Número de lei trocado: {n}. A lei de licitações é a 14.133/2021.', m.group())
                continue
            if d in ANO_DA_LEI and ano and len(ano) <= 4 and ano not in (ANO_DA_LEI[d], ANO_DA_LEI[d][2:]):
                achar('3-lei', 'reprova', onde, f'Ano errado: a Lei {n} é de {ANO_DA_LEI[d]}.', m.group())
            if d in REVOGADAS and data >= REVOGADAS[d] and not HISTORIA.search(frase):
                achar('3-lei', 'reprova', onde, f'Lei {n} revogada em 30/12/2023.', m.group())
        if tipo == 'decreto' and ano:
            ano4 = '20' + ano if len(ano) == 2 else ano
            if esfera != 'municipal' and (d, ano4) in DECRETOS_FEDERAIS_REVOGADOS:
                desde, motivo = DECRETOS_FEDERAIS_REVOGADOS[(d, ano4)]
                if data >= desde:
                    achar('3-lei', 'reprova', onde, f'Decreto {n}/{ano4}: {motivo}.', f'decreto {d}/{ano4}')
            revogado = MUNICIPAIS_REVOGADOS.get((d, ano4))
            if esfera != 'federal' and revogado and data >= revogado and 'revogad' not in frase:
                achar('3-lei', 'reprova', onde, f'Decreto municipal {n}/{ano4} revogado.', m.group())
            elif esfera == 'municipal' and len(ano4) == 4 and (d, ano4) not in decretos_municipais():
                achar('3-lei', 'suspeita', onde, f'Decreto municipal {n}/{ano4} não está na base de normas.', m.group())


ROMANO = r'(?-i:[IVXL]{1,7})'
PARTE = (r'(?:§+\s*\d+\s*[º°o]?|par[áa]grafo\s+(?:[úu]nico|\d+[º°]?)|inciso\s+' + ROMANO + r'|(?<![\w/])' + ROMANO
         + r'(?![\w/])|al[íi]nea\s+["“\'‘]?(?-i:[a-z])\b["”\'’]?|["“](?-i:[a-z])["”]|(?<![\w/])(?-i:[a-df-np-z])(?![\w/.])|caput)')
ARTIGO = re.compile(r'(?:((?:(?:inciso\s+' + ROMANO + r'|§\s*\d+[º°]?|al[íi]nea\s+\S+)\s*,?\s*(?:do|da)\s+)+))?'
                    r'\bart(?:igos?|s)?\b\.?\s*(\d{1,3}(?!\d)(?:-[A-Z]\b)?)\s*[º°]?((?:\s*,?\s*(?:e\s+seu\s+)?' + PARTE + r')*)', re.I)


def partes_do_artigo(s):
    par = inc = ali = None
    if m := re.search(r'(?:§+|par[áa]grafo)\s*(\d+|[úu]nico)', s, re.I):
        par = 'u' if m.group(1)[0] in 'uúUÚ' else m.group(1)
    if m := re.search(r'(?<![\w/])(' + ROMANO + r')(?![\w/])', s):
        inc = m.group(1)
    if m := re.search(r'(?:al[íi]nea\s+["“\'‘]?|["“])([a-z])\b', s):
        ali = m.group(1)
    elif inc and (m := re.search(r',\s*([a-df-np-z])(?![\w/.])', s)):
        ali = m.group(1)
    return par, inc, ali


def norma_depois(t, fim):
    """Que norma a citação aponta. Devolve a chave ('14133', 'LC123', ('832','2023')) ou None."""
    resto = t[fim:fim + 90]
    if re.match(r'\s*,?\s*(?:e\s+\S+\s+)?(?:d[aeo]s?|n[ao]s?)\s+(?:referid|mesm|presente|supracitad|edital|contrato|Constitui)|\s*,?\s*(?:dest|dess)', resto, re.I):
        return None
    m = NORMA.search(resto)
    if not m:
        return None
    meio = resto[:m.start()]
    if re.search(r'\bart(?:igos?|s)?\b|;|\.\s+[A-Z]', meio, re.I) or not re.search(r'\bd[aoe]\s*$|^\s*,?\s*$', meio, re.I):
        return None
    tipo, n, ano = m.group(1).lower(), m.group(3).replace('.', ''), m.group(5)
    if tipo.startswith(('lei c', 'lc')):
        return 'LC123' if n == '123' else None
    if tipo == 'lei':
        return '14133' if n == '14133' or quase_14133(m.group(3)) else None
    if tipo == 'decreto' and ano and (n, ano) in decretos_municipais():
        return (n, ano)
    return None


def caminho_da(norma):
    if isinstance(norma, tuple):
        return f'decretos_contagem/decreto_{norma[0]}_{norma[1]}.md'
    return FEDERAIS[norma]


def nome_da(norma):
    if isinstance(norma, tuple):
        return f'Decreto {norma[0]}/{norma[1]}'
    return {'14133': 'Lei 14.133', 'LC123': 'LC 123'}[norma]


def existe(norma, art, par, inc, ali):
    """None quando existe, ou a frase do que falta."""
    arts = estrutura(caminho_da(norma))
    if len(arts) < 3:
        return None
    if art not in arts:
        return f'o art. {art} não existe'
    a = arts[art]
    p = par or '0'
    if par and par not in a:
        if par == '1' and 'u' in a:
            p = 'u'
        else:
            return f'o art. {art} não tem o § {par}'
    if inc and inc not in a[p]:
        outros = [k for k, v in a.items() if inc in v]
        nota = f', que está no § {outros[0]}' if outros and outros[0] not in ('0', p) else ''
        return f'o art. {art}{" § " + par if par else ""} não tem o inciso {inc}{nota}'
    if inc and ali and a[p][inc] and ali not in a[p][inc]:
        return f'o art. {art}, inciso {inc}, não tem a alínea {ali}'
    return None


# O artigo existe, mas trata de outra coisa. (artigo, §, inciso) -> (assunto que não é dele, assunto dele, motivo)
OUTRO_ASSUNTO_14133 = {
    ('135', None, None): (r'equil[íi]brio|imprevis|fato do pr[íi]ncipe|caso fortuito', r'repactua|m[ãa]o de obra',
                          'o art. 135 é da repactuação de serviço com mão de obra, e o reequilíbrio está no art. 124, II, d'),
    ('46', None, None): (r'parcel|marca|fabricante|padroniza|um [úu]nico lote|adjudica|contrata[çc][ãa]o (?:[úu]nica|integral)', r'engenharia|empreitada|regime de execu',
                         'o art. 46 é do regime de execução de obra e serviço de engenharia'),
    ('23', '1', None): (r'parcelamento|parcelad[oa]|parcelar', r'pre[çc]o|pesquisa', 'o art. 23, § 1º, é da pesquisa de preços'),
    ('18', None, 'X'): (r'gest[ãa]o do contrato|fiscaliza|fiscal ', r'risco', 'o art. 18, X, é da análise de riscos'),
}
ASSUNTO_18_1 = {'I': r'necessidade', 'II': r'plano de contrata', 'III': r'requisito', 'IV': r'quantidade',
                'V': r'levantamento de mercado|alternativas', 'VI': r'estimativa d[oe] (?:valor|pre)', 'VII': r'solu[çc][ãa]o como um todo',
                'VIII': r'parcelamento', 'IX': r'resultados pretendidos', 'X': r'provid[êe]ncias', 'XI': r'correlat|interdependent',
                'XII': r'impactos ambientais', 'XIII': r'conclusiv|posicionamento'}


def diz_outra_coisa(norma, art, par, inc, frase, antes, compra_de_bem, engenharia, registro=False):
    f = frase.lower()
    if art == '46':
        f = (antes + ' ' + f).lower()
    if norma == 'LC123' and art == '49' and inc == 'II' and re.search(r'vantajos', f):
        return 'o art. 49, II, é o de não haver três pequenas empresas, e o de não ser vantajoso é o III'
    if norma != '14133':
        return None
    for (a, p, i), (alheio, proprio, motivo) in OUTRO_ASSUNTO_14133.items():
        if art == a and (p is None or par == p) and (i is None or (inc == i and par is None)) \
                and re.search(alheio, f) and not re.search(proprio, f):
            return motivo
    if art == '47' and compra_de_bem and not re.search(r'servi[çc]o', f):
        return 'o art. 47 é o da compra de serviços, e a compra é de produto (art. 40)'
    if art == '75' and inc == 'I' and not engenharia and not re.search(r'engenharia|ve[íi]culo', f):
        return 'o art. 75, I, é de obra, engenharia e conserto de veículo'
    if art == '111' and (registro or re.search(r'cont[íi]nu|sob demanda|por demanda|registro de pre', f)) and not re.search(r'escopo|conclu', f):
        return 'o art. 111 é do contrato que acaba quando o objeto fica pronto, e o contínuo está nos arts. 106 e 107'
    if art == '18' and par == '1' and inc in ASSUNTO_18_1:
        a = antes.lower()[-90:]   # só o título que vem logo antes da citação
        alheios = [k for k, v in ASSUNTO_18_1.items() if k != inc and re.search(v, a)]
        if alheios and not re.search(ASSUNTO_18_1[inc], a):
            return f'o art. 18, § 1º, {inc}, não é o desse assunto, que é o do inciso {alheios[0]}'
    return None


def confere_artigos(t, compra_de_bem, engenharia, achar):
    registro = len(re.findall(r'registro de pre[çc]os', t, re.I)) >= 5
    for m in ARTIGO.finditer(t):
        norma = norma_depois(t, m.end())
        if norma is None:
            continue
        art = m.group(2)
        par, inc, ali = partes_do_artigo((m.group(1) or '') + ' ' + (m.group(3) or ''))
        onde = trecho(t, m.start(), m.end() + 40)
        falta = existe(norma, art, par, inc, ali)
        # leitura de imagem lê "6º" como "68": tenta sem o 8 final quando o artigo lido não fecha
        em_algum = art in estrutura(caminho_da(norma)) and (inc is None or any(inc in v for v in estrutura(caminho_da(norma))[art].values()))
        if falta and not em_algum and re.fullmatch(r'\d{1,2}8', art) and not re.search(art + r'\s*[º°]', m.group()):
            menor = art[:-1]
            if menor in estrutura(caminho_da(norma)):
                art, falta = menor, existe(norma, menor, par, inc, ali)
        cita = f'art. {art}' + (f' § {par}' if par else '') + (f' {inc}' if inc else '')
        if falta:
            achar('3-lei', 'reprova', onde, f'Na {nome_da(norma)}, {falta}.', cita)
            continue
        motivo = diz_outra_coisa(norma, art, par, inc, frase_de(t, m.start(), m.end()), t[max(0, m.start() - 320):m.start()],
                                 compra_de_bem, engenharia, registro)
        if motivo:
            achar('3-lei', 'reprova', onde, f'O artigo não diz aquilo: {motivo}.', cita)


def confere_regras_fixas(t, achar):
    """Pontos da lei que não dependem de achar a citação."""
    for m in re.finditer(r'\b\d{1,5}/20\d{3}\b', t):
        achar('3-lei', 'reprova', trecho(t, m.start(), m.end()), f'Ano com dígito a mais em {m.group()}.', m.group())
    for m in re.finditer(r'modalidade\s+(?:de\s+licita[çc][ãa]o\s+)?(?:denominada\s+|de\s+|:\s*)?(dispensa|inexigibilidade)', t, re.I):
        achar('3-lei', 'reprova', trecho(t, m.start(), m.end()),
              'Dispensa e inexigibilidade são compra direta, e não modalidade de licitação (art. 28).', 'modalidade ' + m.group(1).lower())
    for m in re.finditer(r'inidoneidade.{0,160}?(?:prazo\s+(?:m[áa]ximo\s+)?de|por(?:\s+at[ée])?)\s+(\d+)\s*(?:\([^)]*\)\s*)?anos?', t, re.I):
        if not 3 <= int(m.group(1)) <= 6:
            achar('3-lei', 'reprova', trecho(t, m.start(), m.end()),
                  'A declaração de inidoneidade vale de 3 a 6 anos (art. 156, § 5º).', 'inidoneidade ' + m.group(1) + ' anos')
    for m in re.finditer(r'\b(IGP-?M|IGP-?DI|INPC|ICTI|INCC)\b', t):
        if re.search(r'reajust|[íi]ndice|corrig|atualiza', frase_de(t, m.start(), m.end()), re.I):
            outro = re.search(r'\bIPCA\b', t[max(0, m.start() - 400):m.end() + 400])   # fórmula com IPCA junto: é dúvida
            achar('3-lei', 'suspeita' if outro else 'reprova', trecho(t, m.start(), m.end()),
                  f'O índice de reajuste de Contagem é o IPCA (Decreto 1.936/2020), e o documento usa {m.group(1)}.', 'índice ' + m.group(1))
    for m in re.finditer(r'suspens[ãa]o\s+(?:tempor[áa]ria|do direito de (?:participar|licitar))', t, re.I):
        achar('3-lei', 'suspeita', trecho(t, m.start(), m.end()),
              'Suspensão de licitar é pena da Lei 8.666. As da Lei 14.133 estão no art. 156.', 'suspensão')


def confere_limite_da_dispensa(t, data, achar):
    """Valor de limite da dispensa de outro ano."""
    ano = min(max(data.year, 2025), 2027)
    valem = set(DISPENSA[ano]) | {80000.0}
    for m in re.finditer(r'(?:R\$\s*|(?<=limite de )|(?<=limite de: ))(\d{1,3}(?:\.\d{3})+(?:,\d{2})?)', t):
        v = float(m.group(1).replace('.', '').replace(',', '.'))
        antes = t[max(0, m.start() - 130):m.start()].lower()
        f = frase_de(t, m.start(), m.end()).lower()
        limite = re.search(r'(?:limite|inferior(?:es)?|n[ãa]o ultrapass\w+|at[ée] o valor)\W{0,40}[^.]{0,60}$', antes)
        if limite and v >= 30000 and v not in valem \
                and re.search(r'art\.?\s*75|dispensa|bens e servi|servi[çc]os e compras|compras e servi|n[ãa]o ultrapasse', f + antes):
            achar('3-lei', 'reprova', trecho(t, m.start(), m.end()),
                  f'Limite de valor que não vale em {data.year}. Da dispensa: {DISPENSA[ano][1]} (compras) e {DISPENSA[ano][0]} (engenharia).',
                  m.group(1))
    for m in re.finditer(r'R\$\s*200\.000\.000,00', t):
        achar('3-lei', 'suspeita', trecho(t, m.start(), m.end()),
              'É o valor de 2021 do contrato de grande vulto, que muda todo ano (art. 182).', '200.000.000,00')
