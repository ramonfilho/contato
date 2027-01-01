"""MUDANÇA 16. O motivo da compra só diz o que o pedido disse, sem IA.

O motivo é a primeira parte do estudo e a parte da justificativa no termo. O programa lê frase por frase, com a régua do conferidor (confere/regua.py):
  número, data ou mês que o pedido não traz        a frase sai
  público ou lugar que o pedido não traz           a frase sai
  frase quase toda de palavra que o pedido não traz  a frase sai
  uma ou outra palavra de uso que ele não traz     a frase fica, porque o uso óbvio também não está no pedido
Frase com a lei, com a origem ao lado ou com lugar aberto não entra. Tabela, conta da quantidade e motivo do fabricante também não.
"""
import re

import textos as tx
import afirmacao
import regua
import separa_entrada

TITULO = re.compile(r'(?m)^(\d+)\. +([^\n|]*)$')
DO_MOTIVO = r'NECESSIDADE|JUSTIFICATIVA|FUNDAMENTA|MOTIV'
FORA = r'\(sugestão|\bart(?:s|igos?)?\b\.?|\bLei\b|Decreto|\[ABERTO|RDC|Portaria|[x=] ?\d|\d ?[x=]|[Ee]studo|[Mm]emória de cálculo|fabricante|plano|dispensa|pregão|licitação|inexigib'
# o que toda justificativa diz sem afirmar fato novo
OUTRO_NOME = {'bebê': 'recém-nascid', 'bebês': 'recém-nascid', 'família': 'casa', 'usuários': 'pacient', 'pacientes': 'usuári', 'morador': 'população', 'moradores': 'população'}
SOLUCAO = r'[Ss]olução|ciclo de vida|[Mm]emória|quantidade|[Oo] serviço é|[Aa] contratada|escolhid|pagamento|descarte|[Oo] ciclo'
FECHO = r'interesse público|problema a resolver|necessidade'
DE_FORMA = r'^(?:população|cidad[ãa]os?|público|pessoas?|unidades?|secretarias?|setor(?:es)?|sede|prédios?|municipal|servidor(?:es)?)$'


def parte(doc, texto):
    """(início, fim) da parte do motivo, ou None."""
    titulos = list(TITULO.finditer(texto))
    for i, m in enumerate(titulos):
        if re.search(DO_MOTIVO, m.group(2).upper()):
            return m.end(), titulos[i + 1].start() if i + 1 < len(titulos) else len(texto)
    return None


def do_pedido(caso):
    d = separa_entrada.entrada(caso)
    e = d['entrada']
    itens = [(str(i.get('texto', '')), i.get('quantidade')) for i in e['pedido']['itens'] if isinstance(i.get('quantidade'), (int, float))]

    def junta(x):
        return ' '.join(junta(v) for v in (x.values() if isinstance(x, dict) else x)) if isinstance(x, (dict, list)) else str(x)
    return junta(e) + ' ' + d['texto_do_anexo'], itens


def _e_conta(chave, pedido):
    """O número é a soma ou a diferença de dois números do pedido?"""
    m = re.search(r'número ([\d.,]+)', chave)
    if not m:
        return False
    v, ditos = regua.num(m.group(1)), {x for x, _, _ in regua.numeros_do_motivo(pedido)}
    return any(abs(a - v) in ditos or a + v in ditos for a in ditos)


def acha(docs, caso):
    """[{'documento', 'inicio', 'fim', 'frase', 'por_que', 'sai'}]"""
    pedido, itens = do_pedido(caso)
    saida = []
    for d, t in docs.items():
        if not (onde := parte(d, t)):
            continue
        fim = onde[1]
        if d == 'termo':        # no termo, a mesma parte segue com a solução e a conta, que não são o motivo
            fim = next((a for a, b, f in afirmacao.frases(t) if a > onde[0] and re.search(SOLUCAO, f)), fim)
        for a, b, frase in afirmacao.frases(t):
            if a < onde[0] or a >= fim or re.search(FORA, frase) or len(frase.split()) < 4:
                continue
            achados = []
            regua.confere_motivo(frase, pedido, itens, lambda regra, gravidade, trecho, explicacao, chave: achados.append((gravidade, explicacao, chave)))
            # número que sai de uma conta entre dois do pedido não é de fora
            grave = [x[1] for x in achados if x[0] == 'reprova' and 'não está no pedido' in x[1] and not _e_conta(x[2], pedido)]
            for _, explicacao, chave in achados:
                if m := re.match(r'motivo (público|lugar): (.+)', chave):
                    if [p for p in m.group(2).split(', ') if not re.match(DE_FORMA, p, re.I) and not (p.lower() in OUTRO_NOME and OUTRO_NOME[p.lower()] in pedido.lower())
                            and not re.search(r'\b(?:a|sob a) ' + p + r' d', frase)]:
                        grave.append(explicacao)
            uso = [x[1] for x in achados if x[2].startswith('motivo uso')]
            if uso and not re.search(FECHO, frase):
                novas, todas = len(uso[0].split(': ')[1].split(',')), len({w[:5] for w in re.findall(r'[a-zà-ú]{4,}', frase.lower())})
                if novas >= 4 and novas >= .7 * todas:
                    grave.append(uso[0])
            if grave or uso:
                saida.append({'documento': d, 'inicio': a, 'fim': b, 'frase': frase.strip(), 'por_que': (grave or uso)[0], 'sai': bool(grave)})
    return saida


def conserta(docs, pergs, caso):
    feitos = []
    for x in sorted((x for x in acha(docs, caso) if x['sai']), key=lambda x: (x['documento'], -x['inicio'])):
        t = docs[x['documento']]
        ini = t.rfind('\n', 0, x['inicio']) + 1
        fim = t.find('\n', x['fim']) if '\n' in t[x['fim']:] else len(t)
        sobra = (t[ini:x['inicio']] + t[x['fim']:fim]).strip()
        # era a única frase do item: sai o item, e os seguintes descem um número. O último item da parte fica
        if re.fullmatch(r'(?:\d+(?:\.\d+)*\.?|[a-z]\))?', sobra):
            import quatro_regras
            onde = parte(x['documento'], t)
            if len(re.findall(r'(?m)^\s*\d+\.\d+', t[onde[0]:onde[1]])) < 2 or not re.match(r'\s*\d+\.\d+', sobra):
                continue
            docs[x['documento']] = quatro_regras._renumera(t[:ini] + t[fim:].lstrip('\n'), t[ini:fim])
            feitos.append({k: x[k] for k in ('documento', 'frase', 'por_que')})
            continue
        docs[x['documento']] = t[:x['inicio']].rstrip(' ') + (' ' if t[x['fim']:fim].strip() else '') + t[x['fim']:].lstrip(' ')
        feitos.append({k: x[k] for k in ('documento', 'frase', 'por_que')})
    return docs, pergs, feitos


__all__ = ['acha', 'conserta', 'parte', 'tx']
