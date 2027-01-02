"""MUDANÇA 13. O lugar e o horário que se repetem na mesma secretaria saem da última compra dela, sem gastar pergunta. Sem IA.

ultimas_compras.json traz, para cada linha, a compra, a data dela no portal nacional, o endereço, o horário e o trecho literal.
A linha só serve quando a compra é da mesma secretaria e foi publicada antes da data desta compra. A mais nova vale.
O programa faz três coisas:
  bloco       o texto que a IA recebe, com a origem pronta para copiar
  confere     a sugestão que cita uma última compra: a compra está na tabela, é desta secretaria, e as horas são as do trecho
  preenche    o lugar de horário que ficou aberto na entrega de produto, e tira a pergunta que só tratava dele
"""
import datetime as dt
import functools
import json
import os
import re

import textos as tx
import separa_entrada

ORIGEM_ULTIMA = re.compile(r'última compra')
# horário que é do próprio serviço, e não de recebimento
DO_SERVICO = r'limite|coleta|acesso|im[óo]vel|presta[çc]|execu[çc]|retirada|reuni[ãa]o|agendas|envio|atendimento'


@functools.lru_cache(maxsize=None)
def tabela():
    with open(os.path.join(tx.AQUI, 'ultimas_compras.json'), encoding='utf-8') as f:
        return tuple(json.load(f))


@functools.lru_cache(maxsize=None)
def dados(caso):
    e = separa_entrada.entrada(caso)['entrada']
    d, m, a = re.search(r'(\d\d)/(\d\d)/(\d{4})', str(e['data_da_compra'])).groups()
    return str(e['pedido']['secretaria']), str(e['pedido']['endereco']), dt.date(int(a), int(m), int(d)).isoformat(), 'art. 40, § 1º' in ' '.join(map(str, e['lei']['normas_na_data_da_compra']))


def linhas(caso):
    """[(linha, é o endereço desta compra?)], uma por endereço, sempre da compra mais nova. O endereço desta compra vem primeiro."""
    secretaria, lugar, data, produto = dados(caso)
    por_lugar = {}
    for x in tabela():
        if x['publicada'] < data and re.search(x['secretaria'], secretaria, re.I):
            aqui = bool(re.search(x['endereco'], lugar, re.I))
            if x['endereco'] not in por_lugar or x['publicada'] > por_lugar[x['endereco']][0]['publicada']:
                por_lugar[x['endereco']] = (x, aqui)
    todos = sorted(por_lugar.values(), key=lambda p: p[0]['publicada'], reverse=True)
    daqui = [p for p in todos if p[1]]
    # sem o endereço desta compra, vale a última da secretaria: a de entrega, para produto, e a de atendimento, quando o pedido não diz onde entregar
    return daqui or [p for p in todos if produto and p[0]['para'] != 'atendimento na secretaria' or 'VAZIO' in lugar and p[0]['para'] == 'atendimento na secretaria'][:1]


def origem(x, aqui):
    if x['para'] == 'atendimento na secretaria':
        aqui = True      # o pedido não diz onde entregar, e a origem vale para o lugar também
    a, m, d = x['publicada'].split('-')
    return f"última compra {x['nome']}, {x['compra']}, de {d}/{m}/{a}" + ('' if aqui else ', para outro endereço dela')


def horario(x):
    return (x['dias'] + ', ' if x['dias'] else '') + x['horas']


def bloco(caso):
    """O texto da mensagem, ou vazio quando não há compra anterior da secretaria."""
    achadas = linhas(caso)
    if not achadas:
        return ''
    saida = ['Use como sugestão, sem gastar pergunta. Copie a origem como está, dentro de "(sugestão: ...)".']
    for x, aqui in achadas:
        que = {'entrega': 'horário de entrega', 'agendamento da entrega': 'a entrega é agendada com o fiscal', 'atendimento na secretaria': 'horário de atendimento na secretaria'}[x['para']]
        aviso = '' if aqui else '(o pedido não diz onde entregar) ' if x['para'] == 'atendimento na secretaria' else '(o endereço desta compra é outro) '
        saida.append(f"- {aviso}{x['onde']}: {que}, {horario(x)}. Origem: {origem(x, aqui)}")
    return '\n'.join(saida)


def horas(t):
    """{(hora, minuto)} escritas no texto, em qualquer formato."""
    return {(int(a), int(b or 0)) for a, b in re.findall(r'\b(\d{1,2}) ?(?:h|:)(?: ?(\d{2}))?', t)}


def confere(s, caso):
    """('confirmada' | 'sem apoio', motivo) da sugestão que cita uma última compra."""
    _, _, data, _ = dados(caso)
    dela = [x for x in tabela() if x['compra'].lower() in s['origem'].lower()]
    if not dela:
        return 'sem apoio', 'a compra citada não está na tabela das últimas compras'
    dela = [x for x in dela if any(x is y for y, _ in linhas(caso))]
    if not dela:
        return 'sem apoio', 'a compra citada não é a última desta secretaria antes desta compra'
    ditas = horas(s['trecho'])
    for x in dela:
        if ditas and ditas.issubset(horas(x['trecho'])) or not ditas and re.search(x['endereco'], s['trecho'], re.I):
            return 'confirmada', 'última compra'
    return 'sem apoio', 'a última compra não traz esse horário'


ABERTO = re.compile(r'\[ABERTO(?: (\d+))?: ?([^\]]*)\]')


def preenche(docs, pergs, caso):
    """Devolve (docs, perguntas, registro)."""
    achadas, feitos = [p for p in linhas(caso) if p[0]['para'] != 'atendimento na secretaria'], []
    for d, t in docs.items():       # recado da mensagem que a IA copiou junto com a origem
        t = re.sub(r'(última compra [^()]*?)\. O (?:endereço desta compra é outro|pedido não diz onde entregar)\)', r'\1)', t)
        t = re.sub(r'Horário(?: de \w+)?: a entrega é agendada com o fiscal neste horário', 'A entrega é agendada com o fiscal', t)
        docs[d] = t.replace('agendada com o fiscal neste horário', 'agendada com o fiscal')
    if not achadas or not dados(caso)[3]:
        return docs, pergs, feitos
    x, aqui = achadas[0]
    varios = len(achadas) > 1
    valor = '; '.join(f"{y['onde']}, {horario(y)} (sugestão: {origem(y, a)})" for y, a in achadas) if varios else f'{horario(x)} (sugestão: {origem(x, aqui)})'
    numeros = set()
    for d, t in docs.items():
        ja = False
        for m in reversed(list(ABERTO.finditer(t))):
            rotulo = m.group(2)
            if not re.search(r'hor[áa]rio', rotulo, re.I) or re.search(DO_SERVICO, rotulo, re.I):
                continue
            t = t[:m.start()] + valor + t[m.end():]
            ja = True
            if m.group(1):
                numeros.add(int(m.group(1)))
            feitos.append({'documento': d, 'lugar': rotulo, 'agora': valor})
        if ja:
            docs[d] = t
    sobram = {int(n) for t in docs.values() for n, _ in ABERTO.findall(t) if n}
    for p in list(pergs):
        if p['n'] in numeros and p['n'] not in sobram and re.search(r'hor[áa]rio', p['texto'], re.I):
            pergs.remove(p)
            feitos.append({'saiu_da_lista': p['texto']})
    return docs, pergs, feitos
