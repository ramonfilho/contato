"""MUDANÇAS 5 a 12. A régua da Decisão 382, sem IA. Cada função recebe e devolve (docs, perguntas) e anota o que mudou.

5 fora_do_pedido  coisa que o pedido não pede: o destino do item ("o servidor novo") escrito como se fosse a compra
6 fabricante      o motivo do fabricante precisa cobrir todos os itens que o indicam. O item sem motivo vira pergunta
7 nao_bate        dois números do mesmo assunto no pedido, sem explicação no texto e sem pergunta
8 objeto          objeto genérico: a frase do objeto não diz o que se compra
9 pequenas        a alteração pequena que o programa sabe corrigir: norma federal revogada, instrução interna e ponto solto
10 nao_exigido    o lugar aberto sem pergunta para coisa que nem a lei nem o formulário da prefeitura exige sai do texto
11 custo_de_alugar  o estudo que compara comprar com alugar ou assinar, e não traz o custo da outra opção
12 gestor         o nome do gestor é campo fixo da tela: não gasta uma das 5 perguntas, e o lugar aberto diz isso
As perguntas são dicionários {'n', 'assunto', 'texto'}. A pergunta nova só tira o lugar de uma que muda menos a compra.
"""
import collections
import re

import textos as tx
import lista_386
import lista_curta
import motivo
import origem
import ultima_compra

# pergunta que dá lugar, da que menos muda a compra para a que mais muda
DA_LUGAR = [r'propost[ao].{0,30}(?:deve )?valer|validade (?:mínima )?da proposta', r'revenda autorizada|carta de solidariedade', r'atestado', r'cessão de crédito',
            r'gestor e o fiscal', r'estudo técnico', r'verba da União', r'\blinha \d+|\bplano\b']
PROTEGIDA = r'já se gastou|já gastou|gasto de \d{4}|dotaç|classificação|Informe também'


# ---------- a lista ----------

def abre_lista(lista, assuntos):
    return [{'n': p[0], 'assunto': a, 'texto': p[2]} for p, a in zip(lista_curta.le(lista), assuntos)]


def fecha_lista(docs, pergs):
    docs, texto, info = lista_curta.fecha(docs, ''.join(f"{p['n']}. [{p['assunto']}] {p['texto']}\n" for p in pergs))
    return docs, texto, info['assuntos']


def nova(pergs, assunto, texto):
    """Põe a pergunta. Devolve (número ou None, pergunta que saiu)."""
    saiu = None
    if len(pergs) >= lista_curta.MAXIMO:
        for padrao in DA_LUGAR:
            alvo = next((p for p in pergs if re.search(padrao, p['texto'], re.I) and not re.search(PROTEGIDA, p['texto'], re.I)), None)
            if alvo:
                pergs.remove(alvo)
                saiu = alvo['texto']
                break
        else:
            return None, None
    n = max([p['n'] for p in pergs] + [100]) + 1
    pergs.append({'n': n, 'assunto': assunto, 'texto': texto})
    return n, saiu


def junta(pergs, padrao, assunto, frase):
    """Acrescenta a frase a uma pergunta do mesmo assunto. Devolve o número dela ou None."""
    p = next((p for p in pergs if p['assunto'] == assunto and re.search(padrao, p['texto'], re.I)), None)
    if not p:
        return None
    p['texto'] += ('' if p['texto'][-1] in '.?!' else '.') + ' ' + frase
    return p['n']


def enumera(itens):
    itens = [str(i) for i in itens]
    return itens[0] if len(itens) == 1 else ', '.join(itens[:-1]) + ' e ' + itens[-1]


def milhar(n):
    return f'{n:,}'.replace(',', '.')


# ---------- 5: coisa que o pedido não pede ----------

COMPRADOR = r'(?:prefeitura|município|secretaria|autarquia|fundação|órgão|transcon|funec|parc|guarda civil)'
PRECISA = re.compile(r'((?:A|O|Esta|Este) ' + COMPRADOR + r'[^.,]{0,60}? )(precisa|necessita) de (um|uma|uns|umas) ([a-zà-ú]{4,})([^.,;]*)([^.]*)\.', re.I)


def _destino(nome, fontes):
    """O nome aparece no pedido só como destino ("para o servidor", "sistema desse servidor"), e nunca como o item?"""
    nome = tx.limpo(nome)
    for i in fontes.entrada['pedido']['itens']:
        if re.match(rf'(?:\w+ )?{nome}', tx.limpo(str(i['texto']))):
            return False
    vezes = [m.start() for m in re.finditer(rf'\b{nome}\b', tx.limpo(str(fontes.entrada['pedido']['motivo'])))]
    motivo = tx.limpo(str(fontes.entrada['pedido']['motivo']))
    antes = r'\b(?:para o|para a|para os|para as|desse|dessa|deste|desta|do|da|dos|das|no|na)(?: [a-z]+)? $'
    return bool(vezes) and any(re.search(r'\bpara (?:o|a|os|as)(?: [a-z]+)? $', motivo[:v]) for v in vezes) \
        and all(re.search(antes, motivo[max(0, v - 30):v]) for v in vezes)


def acha_fora(docs, fontes):
    return [(d, m) for d, t in docs.items() for m in PRECISA.finditer(t) if _destino(m.group(4), fontes)]


def fora_do_pedido(docs, pergs, fontes):
    feitos = []
    for d, m in reversed(acha_fora(docs, fontes)):
        artigo = {'um': 'o', 'uma': 'a', 'uns': 'os', 'umas': 'as'}[m.group(3).lower()]
        troca = f'{m.group(1)}{m.group(2)} dos itens desta compra para {artigo} {m.group(4)}{m.group(5)}.'
        docs[d] = docs[d][:m.start()] + troca + docs[d][m.end():]
        feitos.append({'documento': d, 'antes': m.group(), 'depois': troca})
    return docs, pergs, feitos


# ---------- 6: o motivo do fabricante cobre todos os itens ----------

MARCA = r'\b(?:Microsoft|Oracle|Autodesk|Adobe|Cisco|Dell|Lenovo)\b'
NOME = re.compile(r'\([A-ZÀ-Ú][a-zà-ú]+\)|\b[A-Z]{2,}-\d{2,}\w*|código \w+-\d+|' + MARCA)


def com_fabricante(fontes):
    return [i['numero'] for i in fontes.entrada['pedido']['itens'] if NOME.search(str(i['texto']))]


def sem_motivo(docs, fontes):
    """{documento: (fim do parágrafo do motivo, [itens que ele não cobre])}. Só vale quando o pedido explica item por item."""
    itens, ditos = com_fabricante(fontes), {}
    for frase in re.split(r'(?<=\.) ', str(fontes.entrada['pedido']['motivo'])):
        for parte in re.split(r', e (?=o item)', frase):
            if m := re.match(r'[Oo] item (\d+)\b', parte):
                ditos[int(m.group(1))] = parte
    if not itens or len(ditos) < 2:
        return {}
    saida = {}
    for d, t in docs.items():
        if re.search(r'\[ABERTO[^\]]*motivo d[aoe]s? (?:fabricante|itens)', t):      # o texto já deixou o motivo aberto
            continue
        for m in re.finditer(r'(?m)^.*(?:[Ii]ndica-se|[Ii]ndicação d[oe]|[Ee]scolha d[oe]) (?:o )?fabricante.*$', t):
            # o parágrafo vai até o próximo número de item, com as letras e as linhas dele
            resto = re.match(r'(?:\n(?!\s*\d+\.)[^\n]+)*', t[m.end():]).group()
            texto = m.group() + resto
            if not re.search(r'41, I|compatib|padroniza', texto):
                continue
            falta = []
            for i in itens:
                outros = set().union(*(tx.raizes(x) for k, x in ditos.items() if k != i))
                so_dele = tx.raizes(ditos.get(i, '')) - outros
                citado = re.search(r'\bitens? [\d, e]*\b' + str(i) + r'\b', texto) or re.search(r'todos os itens|(?:dois|três|quatro|cinco|sete) itens', texto)
                if not citado and not so_dele.intersection(tx.raizes(texto)):
                    falta.append(i)
            if falta:
                saida[d] = (m.end() + len(resto), falta)
            break
    return saida


def fabricante(docs, pergs, fontes):
    achados, feitos = sem_motivo(docs, fontes), []
    if not achados:
        return docs, pergs, feitos
    falta = sorted({i for _, f in achados.values() for i in f})
    um = len(falta) == 1
    marca = re.search(MARCA, str(fontes.entrada['pedido']['itens']))
    frase = f"Por que {'o item' if um else 'os itens'} {enumera(falta)} {'precisa' if um else 'precisam'} ser {'do fabricante ' + marca.group() if marca else 'desse fabricante'}? " \
            '(a) para funcionar com o que a prefeitura já usa, informando o quê (b) há padronização aprovada, informando o processo (c) não precisa, e aceita-se produto equivalente'
    n, saiu = nova(pergs, 'objeto', frase)
    for d, (fim, itens) in achados.items():
        rotulo = f"motivo do fabricante, {'item' if len(itens) == 1 else 'itens'} {enumera(itens)}"
        lugar = f'[ABERTO {n}: {rotulo}]' if n else f'[ABERTO: {rotulo}]'
        docs[d] = docs[d][:fim] + f" {'No item' if len(itens) == 1 else 'Nos itens'} {enumera(itens)}, o motivo é: {lugar}." + docs[d][fim:]
        feitos.append({'documento': d, 'itens_sem_motivo': itens, 'pergunta': frase if n else None, 'saiu': saiu})
    return docs, pergs, feitos


# ---------- 7: dois números do mesmo assunto ----------

NAO_CONTA = set('corridos uteis horas meses centavos minutos anos reais watts gramas litros paginas metros graus volts nucleos processos dias'.split())
DATA = r'\b(?:19|20)\d\d\b|\b(?:janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)\b'


def _numeros(t):
    return [(int(m.group(1)), m.group(2)) for m in re.finditer(r'(?<![\d,./-])(\d+) ([a-z]{4,}s)\b', t) if m.group(2) not in NAO_CONTA]


def soltos(docs, pergs, fontes):
    """[(palavra, número solto, [outros números do pedido que o texto usa])]. Solto: fora de conta, longe do outro número, sem data e sem pergunta."""
    no_pedido = collections.defaultdict(set)
    for n, w in _numeros(fontes.pedido):
        no_pedido[w].add(n)
    lista, saida = tx.limpo(' '.join(p['texto'] for p in pergs)), {}
    for w, vs in no_pedido.items():
        aqui = collections.defaultdict(list)
        for t in docs.values():
            for linha in t.split('\n'):
                x = tx.limpo(linha)
                for n, y in _numeros(x):
                    if y == w and n in vs:
                        aqui[n].append(x)
        if len(aqui) < 2:
            continue
        # 11 pacientes ao todo e 2 num item não são o mesmo assunto: só conta quando um número é menos que o dobro do outro
        if max(aqui) >= 2 * min(aqui):
            continue
        for n, onde in aqui.items():
            explicado = any(re.search(r'\d [x+-] \d|=', x) or re.search(DATA, x) or len({k for k, y in _numeros(x) if y == w}) > 1 for x in onde)
            if not explicado and not re.search(rf'(?<!\d){n}(?!\d)', lista):
                saida.setdefault(w, (w, n, sorted(set(aqui) - {n})))     # dois soltos da mesma palavra contam uma vez
    return list(saida.values())


def nao_bate(docs, pergs, fontes):
    feitos = []
    for w, n, outros in soltos(docs, pergs, fontes):
        palavra = next((m.group(1) for t in docs.values() for m in re.finditer(re.escape(milhar(n)) + r' ([^\W\d_]+)', t) if tx.limpo(m.group(1)) == w), w)
        opcoes = [n] + outros
        frase = f"O pedido traz {enumera(map(milhar, opcoes))} {palavra}. Quantas entram nesta compra?"
        k, saiu = junta(pergs, r'conta|quantidade|volume|quant[oa]s|número', 'quantidade', frase), None
        if not k:
            letras = ' '.join(f"({'abcdef'[i]}) {milhar(x)}" for i, x in enumerate(sorted(opcoes)))
            k, saiu = nova(pergs, 'quantidade', f"{frase} {letras} ({'abcdef'[len(opcoes)]}) outro número")
        lugar = f'[ABERTO {k}: {palavra} que entram na compra]' if k else f'[ABERTO: {palavra} que entram na compra]'
        for d, t in docs.items():
            for a in re.finditer(r'(?m)^(?!.*\|).*?' + re.escape(milhar(outros[0])) + rf' {palavra}[^.\n|]*(?:\.\d{{3}}[^.\n|]*)*\.(?=\s|$)', t):
                docs[d] = t[:a.end()] + f' O pedido também fala em {milhar(n)} {palavra}. O número que vale é: {lugar}.' + t[a.end():]
                break
        feitos.append({'palavra': palavra, 'numeros': opcoes, 'pergunta': frase, 'saiu': saiu, 'tem_pergunta': bool(k)})
    return docs, pergs, feitos


# ---------- 8: objeto genérico ----------

VAZIAS = '''aquisicao compra contratacao fornecimento registro precos futura eventual especializada servico servicos material materiais insumo insumos produto
produtos itens tabela abaixo secretaria municipal saude contagem unidade unidades demanda meses entrega atender atendimento pacientes bens equipamento equipamentos
usuarios precisa prefeitura quantidade uso usada'''.split()


def frase_do_objeto(termo):
    """A primeira frase do objeto no termo: a do item 1.1, ou a linha seguinte quando ele só traz o título."""
    m = re.search(r'(?m)^1\.1\.? (.*)$', termo)
    if not m:
        return None
    t = m.group(1).strip()
    if len(t) < 25 and (m := re.compile(r'\S.{25,}').search(termo, m.end())):
        t = m.group()
    return t


def objeto_generico(docs, fontes):
    """A frase do objeto quando ela não traz nenhuma palavra que identifique os itens ou o serviço. None quando está certa."""
    if 'termo' not in docs or not (frase := frase_do_objeto(docs['termo'])):
        return None
    vazias = {re.sub(r'(?:s|es)$', '', w)[:6] for w in VAZIAS}
    dos_itens = set().union(*(tx.raizes(str(i['texto'])) for i in fontes.entrada['pedido']['itens'])) - vazias
    motivo = tx.raizes(str(fontes.entrada['pedido']['motivo'])) - vazias
    return None if (dos_itens | motivo).intersection(tx.raizes(frase) - vazias) else frase


def objeto(docs, pergs, fontes):
    feitos = []
    if frase := objeto_generico(docs, fontes):
        nomes = list(dict.fromkeys(re.split(r'[,(]| com | de \d|\d| [A-Z]{2,}', str(i['texto']))[0].strip() for i in fontes.entrada['pedido']['itens']))
        cauda = f" Os itens são: {', '.join(n[:1].lower() + n[1:] for n in nomes if n)}."
        docs['termo'] = docs['termo'].replace(frase, frase.rstrip('.') + '.' + cauda, 1)
        feitos.append({'documento': 'termo', 'antes': frase, 'acrescentou': cauda.strip()})
    return docs, pergs, feitos


# ---------- 9: as alterações pequenas ----------

# norma federal do assunto da compra, revogada, e a que vale. Fonte: ficha do Decreto 6.296/2007 na Câmara dos Deputados (vigência desde 08/07/2024)
REVOGADAS = {('6.296', '2007'): ('12.031', '2024')}
INTERNA = re.compile(r'(?m)^\s*\d[\d.]*\.? [^\n]*\b(?:[Ee]m edital publicado em \d{4}|vale para edital publicado em)[^\n]*\n+')
PONTUA = [(re.compile(r'(?m)(?<=[\w)\]]) +([.,;])(?=\s|$)'), r'\1'), (re.compile(r'(?<!\.)\.\.(?!\.)'), '.'), (re.compile(r'(?<=\S)  +(?=\S)'), ' ')]


def _revogadas(t):
    feitos = []
    for (n, a), (nn, na) in REVOGADAS.items():
        # quem lê só precisa da norma que vale
        t, k = re.subn(rf'(Decreto (?:nº )?{re.escape(nn)}/{na}), que revogou o Decreto (?:nº )?{re.escape(n)}/{a}', r'\1', t)
        feitos += ['a norma revogada saiu do texto'] * k
        for m in reversed(list(re.finditer(rf'(Decreto (?:Federal )?(?:nº )?){re.escape(n)}(/|, de ){a}', t))):
            linha = t[t.rfind('\n', 0, m.start()) + 1:].split('\n')[0]
            if 'revog' not in linha:
                t = t[:m.start()] + f'{m.group(1)}{nn}{m.group(2)}{na}' + t[m.end():]
                feitos.append(f'Decreto {n}/{a} por {nn}/{na}')
    return t, feitos


def _renumera(t, linha):
    """O item saiu: os irmãos seguintes descem um número. Se outro lugar cita um deles, ninguém muda."""
    pai, n = re.match(r'\s*((?:\d+\.)+)(\d+)\.? ', linha).groups()
    irmaos = [m for m in re.finditer(rf'(?m)^(\s*){re.escape(pai)}(\d+)(?=[. ])', t) if int(m.group(2)) > int(n)]
    citados = {int(x) for x in re.findall(rf'(?<!\n)(?<![\d.]){re.escape(pai)}(\d+)(?!\d)', t)}
    if citados.intersection(int(m.group(2)) for m in irmaos):
        return t
    for m in reversed(irmaos):
        t = t[:m.start()] + f'{m.group(1)}{pai}{int(m.group(2)) - 1}' + t[m.end():]
    return t


def _lista_das_infracoes(t):
    """A lista do art. 155 mistura "der causa" com "dar causa". Passa tudo para o infinitivo, e a frase de cima combina com ele."""
    if not re.search(r'(?m)^\s*(?:[a-z]\)|[\d.]+) [Dd]ar causa', t):
        return t, 0
    t, k = re.subn(r'(?m)^(\s*(?:[a-z]\)|[\d.]+) [Dd])er causa', r'\1ar causa', t)
    t, n = re.subn(r'(?m)^([^\n]*[Cc]omete infração[^\n]*?) que( \([^)\n]*\))?:$', r'\1 que praticar uma destas condutas\2:', t)
    return t, int(bool(k + n))


def pequenas(docs, pergs, fontes):
    feitos = []
    for d, t in docs.items():
        t, f = _revogadas(t)
        f += ['instrução interna: ' + m.group().strip()[:200] for m in INTERNA.finditer(t)]
        for m in reversed(list(INTERNA.finditer(t))):
            t = _renumera(t[:m.start()] + t[m.end():], m.group())
        for padrao, novo in PONTUA:
            for m in reversed(list(padrao.finditer(t))):
                linha = t[t.rfind('\n', 0, m.start()) + 1:].split('\n')[0]
                if '|' not in linha:
                    t = t[:m.start()] + m.expand(novo) + t[m.end():]
                    f.append('pontuação: ' + linha.strip()[:80])
        t, k = re.subn(r'(?m)^(\s*[a-z]\)) [a-z]\) ', r'\1 ', t)      # a letra que o texto fixo já trazia
        f += ['letra repetida'] * k
        t = re.sub(r'(?m)^Soma \|', 'Total |', t)
        # item numerado começa com maiúscula
        t = re.sub(r'(?m)^(\s*\d+(?:\.\d+)+\. )([a-zà-ú])(?=[^|\n]*$)', lambda m: m.group(1) + m.group(2).upper(), t)
        t, k = _lista_das_infracoes(t)
        f += ['concordância na lista das infrações'] * k
        docs[d] = t
        feitos += [{'documento': d, 'o_que': x} for x in f]
    return docs, pergs, feitos


# ---------- 10: o lugar aberto que ninguém exige ----------

# nem a lei nem o formulário da prefeitura pedem. Vale só para o lugar aberto sem pergunta: o texto que já responde fica
NAO_EXIGIDO = re.compile(r'^(?:se|quando|caso) (?!.*(?:linha|plano))|sigma|valor e (?:a )?data da linha|(?:validade|dias) (?:mínima )?d[ae] (?:validade da )?proposta|cessão|revenda|amostra', re.I)
CESSAO_OU_PROPOSTA = re.compile(r'cessão de crédito|validade (?:mínima )?da proposta|revenda autorizada|amostra', re.I)


def nao_exigidos(docs):
    """[(documento, início, fim, rótulo)] dos lugares sem pergunta que ninguém exige."""
    saida = []
    for d, t in docs.items():
        for m in re.finditer(r'\[ABERTO: ?([^\]]*)\]', t):
            linha = t[t.rfind('\n', 0, m.start()) + 1:].split('\n')[0]
            generico = re.search(r'admitid|vedad|admissão|admite|número de dias|dias de validade', m.group(1)) and CESSAO_OU_PROPOSTA.search(linha)
            if NAO_EXIGIDO.search(m.group(1)) or generico:
                saida.append((d, m.start(), m.end(), m.group(1).strip()))
    return saida


def _tira_coluna(t, inicio):
    """Tira da tabela a coluna em que todas as linhas têm o lugar aberto. Devolve o texto, ou None quando a coluna tem dado."""
    linhas, n = t.split('\n'), t.count('\n', 0, inicio)
    a = b = n
    while a > 0 and '|' in linhas[a - 1]:
        a -= 1
    while b + 1 < len(linhas) and '|' in linhas[b + 1]:
        b += 1
    coluna = linhas[n][:inicio - (t.rfind('\n', 0, inicio) + 1)].count('|')
    grade = [x.split('|') for x in linhas[a:b + 1]]
    com_ela = [g for g in grade[1:] if len(g) == len(grade[0])]
    if a == n or not com_ela or not all('[ABERTO:' in g[coluna] for g in com_ela):
        return None
    for i, g in enumerate(grade):
        if len(g) == len(grade[0]):
            linhas[a + i] = '|'.join(g[:coluna] + g[coluna + 1:]).strip()
    return '\n'.join(linhas)


def _tira_frase(t, inicio, fim):
    """Tira a frase do lugar aberto. Se era a linha inteira, tira a linha e acerta a numeração. O título que ficou vazio sai também."""
    ini = t.rfind('\n', 0, inicio) + 1
    final = t.find('\n', fim) if '\n' in t[fim:] else len(t)
    linha = t[ini:final]
    comeco = re.match(r'\s*(?:\d+(?:\.\d+)*\.?\s+|[a-z]\)\s+)?', linha).end()
    cortes = [comeco] + [m.end() for m in re.finditer(r'(?<=[\w)\]])(?<!\bart)(?<!\barts)(?<!\binc)[.;]\s+(?=[A-ZÀ-Ú])', linha) if m.end() > comeco] + [len(linha)]
    a, b = next((x, y) for x, y in zip(cortes, cortes[1:]) if x <= inicio - ini < y)
    resto = (linha[comeco:a] + linha[b:]).strip()
    # sobra só um título curto, como "Cessão de crédito."
    if resto and not (len(resto) < 60 and CESSAO_OU_PROPOSTA.search(resto)):
        return t[:ini] + linha[:a].rstrip() + (' ' + linha[b:] if linha[b:] else '') + t[final:]
    corpo = t[:ini] + re.sub(r'^\n+', '\n' if t[:ini].endswith('\n\n') else '', t[final:]).lstrip('\n' if t[:ini].endswith('\n\n') else '')
    if letra := re.match(r'\s*([a-z])\) ', linha):
        return _desce_letras(corpo, ini, letra.group(1))
    if not re.match(r'\s*\d+\.\d+', linha):
        return corpo
    corpo = _renumera(corpo, linha)
    acima = corpo[:ini].rstrip().split('\n')[-1]
    if re.match(r'\d+\.\d+\. [^.]{3,60}$', acima) and CESSAO_OU_PROPOSTA.search(acima) and not re.match(r'\s*' + re.escape(re.match(r'[\d.]+', acima).group()) + r'\d', corpo[ini:]):
        k = corpo[:ini].rstrip().rfind('\n') + 1
        corpo = _renumera(corpo[:k] + corpo[ini:].lstrip('\n'), acima)
    return corpo


def _desce_letras(t, pos, letra):
    linhas, n = t.split('\n'), t.count('\n', 0, pos)
    for i in range(n, len(linhas)):
        if not linhas[i].strip():
            continue
        m = re.match(r'(\s*)([a-z])(\) .*)', linhas[i])
        if not m or ord(m.group(2)) != ord(letra) + 1:
            break
        linhas[i], letra = f'{m.group(1)}{letra}{m.group(3)}', m.group(2)
    return '\n'.join(linhas)


def tira_nao_exigido(docs, pergs, fontes):
    feitos, pula = [], set()
    while achados := [x for x in nao_exigidos(docs) if (x[0], x[3], docs[x[0]][:x[1]].count('\n')) not in pula]:
        d, a, b, rotulo = achados[0]
        t = docs[d]
        linha = t[t.rfind('\n', 0, a) + 1:].split('\n')[0]
        novo = _tira_coluna(t, a) if '|' in linha else _tira_frase(t, a, b)
        if novo is None or novo == t:
            pula.add((d, rotulo, t[:a].count('\n')))
            continue
        docs[d] = novo
        feitos.append({'documento': d, 'saiu': linha.strip()[:200]})
    return docs, pergs, feitos


# ---------- 11: a comparação entre comprar e alugar sem o custo (Lei 14.133, art. 44) ----------

COMPARA = re.compile(r'(?m)^.*[Cc]omparação entre comprar e (?:alugar|assinar).*$')
NAO_CABE = r'(?:[Nn]ão (?:há|cabe|se aplica|se faz|é possível)|não podem? ser alugad)'


def sem_custo(docs):
    """Onde pôr o custo que falta no estudo, com o nome dele. None quando o custo está lá, quando está aberto ou quando a comparação não cabe."""
    t = docs.get('estudo', '')
    m = COMPARA.search(t)
    if not m or re.search(NAO_CABE, m.group()):
        return None
    # dois valores em reais na mesma parte: os custos estão lá
    parte = re.split(r'\n\d+\. +[A-ZÀ-Ú]{3}', t[m.start():])[0]
    if parte.count('R$') >= 2:
        return None
    # falta o custo da opção que o estudo deixou de lado
    escolhida = re.search(r'([^.\n|]*)vantajos', t[m.start():])
    if escolhida and not re.search(r'\b(?:compra|comprar|aquisição)\b', escolhida.group(1)):
        nome = 'da compra'
        if re.search(r'\[ABERTO[^\]]*compra', t) or re.search(r'(?:custo|preço|valor) (?:de|da) (?:compra|aquisição)[^.\n|]{0,80}R\$', t):
            return None
    else:
        nome = 'da assinatura' if re.search(r'assinatura|assinar', m.group()) else 'do aluguel'
    if nome != 'da compra' and (re.search(rf'\[ABERTO[^\]]*(?:custo|preço|valor)[^\]]*(?:{nome.split()[1]}|loca)', t) or re.search(rf'(?:{nome.split()[1]}|loca[çc])[^.\n|]{{0,80}}R\$', t)):
        return None
    # o parágrafo que diz qual das duas é melhor, no mesmo item da comparação
    pai = re.match(r'\s*(\d+\.\d+)', m.group())
    fim = m.end()
    if not m.group().rstrip().endswith('.') and (x := re.search(r'(?m)^[^|\n]{40,}$', t[m.end():])):     # a linha é só o título
        fim = m.end() + x.end()
    if pai:
        for x in re.finditer(r'(?m)^.*$', t[m.end():]):
            n = re.match(r'\s*(\d+\.\d+)', x.group())
            if (n and n.group(1) != pai.group(1)) or re.match(r'\s*\d+\.\s+[A-ZÀ-Ú]{3}', x.group()):
                break
            if 'vantajos' in x.group() and '|' not in x.group():
                fim = m.end() + x.end()
    return fim, nome


def custo_de_alugar(docs, pergs, fontes):
    if not (achado := sem_custo(docs)):
        return docs, pergs, []
    fim, nome = achado
    k, saiu = junta(pergs, r'preço|pesquisa|cotaç|valor', 'preço', f'Informe também o custo {nome} pelo mesmo período.'), None
    if not k:
        k, saiu = nova(pergs, 'preço', f'Qual é o custo {nome} pelo mesmo período, para comparar as duas opções? (a) informo agora (b) será feita pesquisa')
    lugar = f'[ABERTO {k}: custo {nome}]' if k else f'[ABERTO: custo {nome}]'
    docs['estudo'] = docs['estudo'][:fim] + f' O custo {nome} pelo mesmo período é: {lugar}.' + docs['estudo'][fim:]
    return docs, pergs, [{'documento': 'estudo', 'custo': nome, 'tem_pergunta': bool(k), 'saiu': saiu}]


# ---------- 12: o gestor é campo fixo da tela, e não gasta pergunta ----------

LUGAR_DE_PESSOA = re.compile(r'\[ABERTO(?: \d+)?: ?([^\]]*)\]')


def _do_gestor(linha, m):
    if re.search(r'gestor', m.group(1), re.I):
        return True
    antes = re.findall(r'gestor|fiscal|ordenador|elabora', linha[:m.start()], re.I)
    return bool(antes and antes[-1].lower() == 'gestor' and re.search(r'nome|cargo|matr[íi]cula', m.group(1), re.I))


def _rotulo_do_gestor(r):
    return r.strip() if re.search('gestor', r, re.I) else r.strip() + ' do gestor'


def _pergunta_do_gestor(p):
    return re.search(r'gestor', p['texto'], re.I) and re.search(r'quem ser|nome|matr[íi]cula', p['texto'], re.I)


def gestor_fora_da_lista(docs):
    # o cabeçalho "Gestor do contrato" pode estar na linha de cima do lugar aberto
    return [(d, i) for d, t in docs.items() for i, linha in enumerate(t.split('\n')) for m in LUGAR_DE_PESSOA.finditer(linha)
            if _do_gestor(linha, m) and 'campo fixo' not in m.group(1)]


def gestor_campo_fixo(docs, pergs, fontes):
    feitos = [{'saiu_da_lista': p['texto']} for p in pergs if _pergunta_do_gestor(p)]
    pergs = [p for p in pergs if not _pergunta_do_gestor(p)]
    for d, t in docs.items():
        linhas = t.split('\n')
        for i, linha in enumerate(linhas):
            nova_linha = LUGAR_DE_PESSOA.sub(lambda m: f'[ABERTO: {_rotulo_do_gestor(m.group(1))}, campo fixo]' if _do_gestor(linha, m) and 'campo fixo' not in m.group(1) else m.group(), linha)
            if nova_linha != linha:
                feitos.append({'documento': d, 'lugar': nova_linha.strip()[:160]})
                linhas[i] = nova_linha
        docs[d] = '\n'.join(linhas)
    return docs, pergs, feitos


# ---------- 13 a 17: a régua das Decisões 385 e 386 ----------

def horario_da_ultima(docs, pergs, fontes):
    return ultima_compra.preenche(docs, pergs, fontes.caso)


def ordem_das_perguntas(docs, pergs, fontes):
    antes = [p['texto'] for p in pergs]
    docs, texto, info = lista_curta.fecha(docs, ''.join(f"{p['n']}. [{p['assunto']}] {p['texto']}\n" for p in pergs))
    pergs = abre_lista(texto, info['assuntos'])
    return docs, pergs, [{'ordem': [p['texto'][:60] for p in pergs]}] if [p['texto'] for p in pergs] != antes else []


def exigido(docs, pergs, fontes):
    return lista_386.exigido(docs, pergs)


def escondido(docs, pergs, fontes):
    return lista_386.escondidos(docs, pergs)


def motivo_da_compra(docs, pergs, fontes):
    return motivo.conserta(docs, pergs, fontes.caso)


SEM_VERBA = re.compile(r'(?:[^.|\n]*?)(?:[Ff]onte|[Dd]otação|[Vv]erba)[^.|\n]*?\[ABERTO(?: \d+)?: ?(?![^\]]*(?:preço|pesquisa))[^\]]*(?:dotação|fonte|verba|natureza)[^\]]*\][^.|\n]*\.')
NA_CONTRATACAO = ' No registro de preços, a dotação é indicada na hora de contratar (Decreto municipal 846/2023, art. 18).'


JUDICIAL = re.compile(r'(?:[Dd]ecis\w+ judicia\w+|processos judiciais)[^.]*\b(?:mandam|manda|obrigam|obriga)\b')
POR_ORDEM = 'decisão judicial manda o Município fornecer este produto (Lei 14.133/2021, art. 41, I, "c")'


def motivo_que_o_pedido_traz(docs, fontes):
    """O pedido diz que a decisão judicial manda dar os produtos, sem separar item: esse é o motivo escrito de todos (385)."""
    motivo_dito = str(fontes.entrada['pedido']['motivo'])
    if not JUDICIAL.search(motivo_dito) or not com_fabricante(fontes) or re.search(r'[Oo] item \d+ é', motivo_dito):
        return []
    feitos = []
    for d, t in docs.items():
        docs[d], k = re.subn(r'\[ABERTO(?: \d+)?: ?motivo do fabricante[^\]]*\]', POR_ORDEM, t)
        feitos += [{'documento': d, 'motivo': POR_ORDEM, 'lugares': k}] if k else []
    return feitos


def dois_totais(pergs, fontes):
    """O pedido traz dois totais, e a pergunta do preço não mostra nenhum: ganha os dois."""
    totais = list(dict.fromkeys(re.findall(r'R\$ ?[\d.]+,\d\d', str((fontes.entrada.get('precos') or {}).get('total_da_compra', '')))))
    textos = ' '.join(p['texto'] for p in pergs)
    p = next((p for p in pergs if p['assunto'] == 'preço'), None)
    if len(totais) < 2 or not p or any(x.replace('R$ ', '') in textos for x in totais):
        return []
    p['texto'] += ('' if p['texto'][-1] in '.?!' else '.') + f' Os totais são {enumera(totais)}.'
    return [{'pergunta': p['texto']}]


def lugar_com_nome(docs, pergs, fontes):
    """O lugar do motivo do fabricante diz o nome inteiro (385), e o registro de preços não deixa a verba aberta, porque ela não é exigida ali."""
    feitos = []
    for d, t in docs.items():
        linhas, titulo = t.split('\n'), ''
        for i, linha in enumerate(linhas):
            if re.match(r'\s*\d+(?:\.\d+)*\.? ', linha):
                titulo = linha
            if 'abricante' in linha + titulo:
                nova_linha = re.sub(r'\[ABERTO( \d+)?: ?((?:motivo|justificativa)(?! d[aoe] fabricante)[^\]]*)\]',
                                    lambda m: f"[ABERTO{m.group(1) or ''}: motivo do fabricante, {re.sub(r'^(?:motivo|justificativa)(?: d[aeo]s?)? ?', '', m.group(2)) or 'por item'}]", linha)
                if nova_linha != linha:
                    linhas[i] = nova_linha
                    feitos.append({'documento': d, 'lugar': nova_linha.strip()[-160:]})
        t = '\n'.join(linhas)
        if re.search(r'registro de preços', str(fontes.entrada['forma_da_compra'])):
            t, k = SEM_VERBA.subn(NA_CONTRATACAO, t)
            t = re.sub(r'(' + re.escape(NA_CONTRATACAO) + r')(?:' + re.escape(NA_CONTRATACAO) + r')+', r'\1', t)
            feitos += [{'documento': d, 'verba': 'na contratação'}] * k
        docs[d] = t
    return docs, pergs, feitos + motivo_que_o_pedido_traz(docs, fontes) + dois_totais(pergs, fontes)


PASSOS = {'5_fora_do_pedido': fora_do_pedido, '6_fabricante': fabricante, '7_nao_bate': nao_bate, '8_objeto': objeto, '9_pequenas': pequenas,
          '10_nao_exigido': tira_nao_exigido, '11_custo_de_alugar': custo_de_alugar,
          '12_gestor': gestor_campo_fixo,
          '18_escondido': escondido, '13_ultima_compra': horario_da_ultima, '14_lugar_com_nome': lugar_com_nome, '15_motivo': motivo_da_compra, '16_ordem': ordem_das_perguntas, '17_exigido': exigido}


def conserta(docs, caso, lista, assuntos, passos=None):
    """Devolve (docs, lista, assuntos, registro)."""
    docs, fontes, pergs, registro = dict(docs), origem.Fontes(caso), abre_lista(lista, assuntos), {}
    for nome in passos or PASSOS:
        docs, pergs, registro[nome] = PASSOS[nome](docs, pergs, fontes)
    docs, lista, assuntos = fecha_lista(docs, pergs)
    return docs, lista, assuntos, registro


def fora_de_ordem(docs, pergs):
    o = [lista_386.ordem((p['n'], p['assunto'], p['texto']), docs) for p in pergs]
    return o != sorted(o)


def mede(docs, caso, lista, assuntos=None):
    """O que ainda está fora da régua, por passo."""
    fontes, pergs = origem.Fontes(caso), [{'n': p[0], 'assunto': a, 'texto': p[2]} for p, a in zip(lista_curta.le(lista), assuntos or [p[1] for p in lista_curta.le(lista)])]
    sem = [d for d in sem_motivo(docs, fontes) if not re.search(r'\[ABERTO \d+: motivo do fabricante', docs[d])]
    return {'5_fora_do_pedido': len(acha_fora(docs, fontes)), '6_fabricante': len(sem), '7_nao_bate': len(soltos(docs, pergs, fontes)),
            '8_objeto': int(bool(objeto_generico(docs, fontes))), '9_pequenas': len(pequenas(dict(docs), pergs, fontes)[2]),
            '10_nao_exigido': len(nao_exigidos(docs)), '11_custo_de_alugar': int(bool(sem_custo(docs))),
            '12_gestor': sum(bool(_pergunta_do_gestor(p)) for p in pergs),
            '18_dado_escondido': len(lista_386.escondidos(dict(docs), pergs)[2]),
            '13_horario_aberto_com_ultima_compra': len(ultima_compra.preenche(dict(docs), list(pergs), caso)[2]),
            '14_fabricante_sem_motivo_e_sem_nome': len(lugar_com_nome(dict(docs), pergs, fontes)[2]),
            '15_motivo_com_coisa_de_fora': sum(x['sai'] for x in motivo.acha(docs, caso)),
            '16_lista_fora_de_ordem': int(fora_de_ordem(docs, pergs)), '17_exigido_sem_pergunta': len(lista_386.faltam(docs, [p['texto'] for p in pergs]))}
