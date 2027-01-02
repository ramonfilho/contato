"""O lugar e o horário que se repetem na mesma secretaria (mudança 7).

O formulário da prefeitura pede o endereço e o horário (Decreto 361/2021, campo 4). Quando o pedido não traz o horário, o programa procura
a compra mais nova da mesma secretaria, primeiro para o mesmo endereço. Ele escreve como sugestão, com a origem. Sem compra dela, vira pergunta.
Cada linha tem o trecho literal da origem. regra_382.py confere o trecho, o endereço, as horas e a data.
"""
import collections
import datetime as dt
import re

Linha = collections.namedtuple('Linha', 'secretaria nome quando rua dias horas compra data arquivo trecho')
SEG = 'de segunda a sexta-feira'
UTEIS = 'em dia útil, de segunda a sexta-feira'
M_T = 'das 8h às 11h e das 13h às 16h'
TABELA = []
ENDERECO_DE_OBRAS = ''
# o mesmo prédio, de outra secretaria: não vira sugestão. Vai na pergunta, para ajudar quem responde
VIZINHO = []
TRAZ_HORA = r'\d{1,2}h\d{0,2} (?:às|a) \d|\d{1,2}:\d\d|24 horas por dia'


def por_etapa(c):
    return c.tipo == 'servico' and c.escopo and c.e.itens[0].unidade != 'vaga'


def dia(d):
    return d.date() if isinstance(d, dt.datetime) else d


def procura(secretaria, lugar, data, quando, so_endereco=False):
    """(linha, mesmo endereço?) da compra mais nova, e anterior a esta. O mesmo endereço vem primeiro."""
    antes = [x for x in TABELA if x.quando == quando and dt.date(*x.data) < dia(data)]
    aqui = [x for x in antes if x.rua and re.search(x.rua, lugar)]
    dela = [x for x in antes if re.search(x.secretaria, secretaria)] if not so_endereco else []
    x = max(aqui or dela, key=lambda x: x.data, default=None)
    return x, bool(aqui) or bool(x and not x.rua)


def origem(x, aqui):
    if x.quando == 'sede':
        return f'sugestão: é o horário de atendimento da secretaria no edital do {x.compra}, a última compra dela que foi lida'
    a, m, d = x.data
    return f'sugestão: é o horário da última compra {x.nome} que foi lida, o {x.compra}, de {d:02d}/{m:02d}/{a}' + ('' if aqui else ', para outro endereço dela')


def frase(x, aqui, comeco):
    return f'{comeco} {x.dias + ", " if x.dias else ""}{x.horas} ({origem(x, aqui)}).'


def monta(c):
    """Preenche c.horario com as frases da parte de execução. Quando nada serve, c.sem_horario diz que falta perguntar."""
    e = c.e
    lugar = e.endereco.texto
    c.horario, c.sem_horario, secretaria = [], False, re.split(r',|\. ', c.quem)[0]
    if re.search(TRAZ_HORA, ' '.join((e.entregas.texto, e.prazo.texto, lugar))):
        return
    if c.familia == 'software':
        c.horario = ['A entrega é digital, e não depende de horário.']
        return
    if c.tipo in ('bem', 'locacao'):
        lugares = re.findall(r'((?:Rua|Avenida|Av\.|Praça) [^()]+?)\. |((?:Rua|Avenida|Av\.|Praça) [^()]+?) \(([^)]+)\)', lugar.split(':', 1)[-1] + ' ')
        if len(lugares) > 1:
            for a, b, nome in lugares:
                x, aqui = procura(secretaria, a or b, e.data, 'entrega', so_endereco=True)
                onde = f'No lugar "{nome or a}", a entrega é'
                c.horario.append(frase(x, aqui, onde) if x else f'{onde} no horário [PREENCHER, {{{{horario}}}}: horário da entrega].')
                if not x:
                    c.sem_horario = nome or a
            return
        x, aqui = procura(secretaria, lugar, e.data, 'entrega')
        comeco = 'A entrega é'
    elif c.tipo == 'servico' and c.local_falta_o_da_entrega:
        x, aqui = procura(secretaria, lugar, e.data, 'sede')
        comeco = 'A entrega dos documentos é'
    else:
        x, aqui = (procura(secretaria, lugar, e.data, 'servico') if c.tipo == 'servico' and re.search(r'unidades', lugar) else (None, False))
        comeco = 'O serviço é feito'
    if x:
        c.horario = [frase(x, aqui, comeco)]
    else:
        c.sem_horario = True


ROTULO = {'bem': 'horário da entrega', 'locacao': 'horário da entrega', 'servico': 'horário do serviço', 'imovel': 'horário da entrega'}
PERGUNTA = {'bem': 'Em que dias e horários a unidade recebe a entrega?', 'locacao': 'Em que dias e horários a unidade recebe a entrega?',
            'servico': 'Em que dias e horários o serviço é feito?', 'imovel': 'Em que dia e horário o dono entrega o imóvel?'}


def pergunta(c):
    """O texto da pergunta, com o vizinho de prédio quando há."""
    t = 'Em que dias e horários a secretaria recebe o que a empresa entrega em cada etapa?' if por_etapa(c) else PERGUNTA[c.tipo]
    if isinstance(c.sem_horario, str):
        t = f'Em que dias e horários o lugar "{c.sem_horario}" recebe a entrega?'
    return t + ''.join(' ' + frase for rua, quando, frase in VIZINHO if quando < dia(c.e.data) and re.search(rua, c.e.endereco.texto))


def abre(c, chave):
    """Escreve o lugar aberto, ligado à pergunta que ficou com o horário."""
    if not isinstance(c.sem_horario, str):
        comeco = {'bem': 'A entrega é feita em dia útil, neste horário', 'locacao': 'A entrega é feita neste horário', 'servico': 'O serviço é feito nestes dias e horários', 'imovel': 'A entrega do imóvel é neste dia e horário'}[c.tipo]
        rotulo = ROTULO[c.tipo]
        if por_etapa(c):
            comeco, rotulo = 'A entrega de cada etapa é nestes dias e horários', 'horário da entrega'
        c.horario = [f'{comeco}: [PREENCHER, {{{{{chave}}}}}: {rotulo}].']
    else:
        c.horario = [x.replace('{{horario}}', '{{' + chave + '}}') for x in c.horario]
