"""O prazo e o cronograma escritos em frase inteira, com sujeito e verbo (mudança 5 da Decisão 382).

Cada regra lê um jeito de escrever que a tela do pedido aceita. O que nenhuma regra conhece sai como estava.
"""
import re

from leitura import maiuscula, minuscula, ponto

VERBO = {'começar': 'começa', 'terminar': 'termina', 'entregar': 'entrega', 'executar': 'executa', 'retirar': 'retira', 'instalar': 'instala', 'iniciar': 'inicia'}


def cronograma(t, intervalo, tipo, padrao):
    """t: o que o pedido diz das entregas. padrao: a frase que o programa já fazia."""
    t = t.rstrip('.')
    i = intervalo.rstrip('.')
    if m := re.match(r'(\d+) no ano para (.+?), e por demanda para (.+)$', t):
        frase = f'São {m.group(1)} serviços no ano para {m.group(2)}. Para {m.group(3)}, o serviço é por demanda.'
        return frase + (' ' + ponto(i) if ' ' in i and not re.match(r'\d', i) else '')
    if m := re.match(r'1 entrega para (os itens [\d, e]+)\.\s*(.+)$', t):
        resto = re.sub(r'^Parcelada para (.+?) \((\d[\d e,]*)\)', r'É parcelada para \1 (itens \2)', m.group(2))
        return f'A entrega é única para {m.group(1)}. {ponto(resto)}'
    if m := re.match(r'([\wÀ-ú ]+?) em 1 entrega\. ([\wÀ-ú ]+?) por demanda(?:, com (.+))?$', t):
        # "todo mês, só para as bobinas": o intervalo que vale para um item só entra na frase dele
        quando = re.sub(r',? só para .*$', '', i) if re.search(r'só para', i) else i
        return (f'{maiuscula(m.group(1))}: entrega única. {maiuscula(m.group(2))}: entrega por demanda' + (f', {quando}' if quando else '') + (f', com {m.group(3)}' if m.group(3) else '') + '.')
    if m := re.match(r'\d+ (?!dias|meses)[\wÀ-ú]+s\b', t):
        base = f'São {t}.'
        return base + (f' O intervalo é de {i}.' if re.match(r'\d+ dias$', i) else '')
    if m := re.match(r'Por (.+?)\. Depois d([aoe][^,]+), a cada ([^.]+)$', t):
        return f'O serviço é feito por {m.group(1)}. Depois d{m.group(2)}, ele se repete a cada {m.group(3)}.'
    return padrao


def prazo(t, padrao):
    """"Começar em até 2 dias corridos e terminar em até 5 dias úteis" ganha sujeito."""
    t = t.strip()
    if re.match(r'(' + '|'.join(maiuscula(v) for v in VERBO) + r')\b', t):
        t = re.sub(r'\b(' + '|'.join(VERBO) + r')\b', lambda m: VERBO[m.group(1).lower()], t, flags=re.I)
        return ponto('A empresa ' + minuscula(t))
    if re.match(r'Até \d', t) and re.search(r'para (?:começar|executar|rodar|entregar)', t):
        return ponto('A empresa tem ' + minuscula(t))
    if m := re.match(r'Entrega em (\d{2}/\d{2}/\d{4}) e retirada em (\d{2}/\d{2}/\d{4})(.*)$', t):
        return ponto(f'A entrega é em {m.group(1)}, e a retirada é em {m.group(2)}{m.group(3)}')
    return padrao


def com_sujeito(f, o_que='A compra'):
    """"Avisar a população de campanha" vira "A compra serve para avisar a população de campanha"."""
    return f'{o_que} serve para {minuscula(f)}' if re.match(r'(?!Qualquer|Mulher|Lugar)[A-ZÀ-Ú][a-zà-ú]+(?:ar|er|ir)\b', f) else f
