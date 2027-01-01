"""MUDANÇA 3. Regra padrão que não serve para o objeto, sem IA.

1) Produto que vence ou se consome: a garantia de 12 meses sai, e no lugar fica a validade dada pelo fabricante com a troca.
   Só muda a frase que fala do produto em geral. "As impressoras terão garantia" e "os transmissores terão garantia" ficam.
2) Desconto de uma garantia que o próprio documento dispensou: a diferença passa a ser cobrada na justiça.
"""
import re

import textos as tx
import separa_entrada

# o que vence ou se consome. A lista é do programa, e cresce com o tipo de compra
CONSUMO = re.compile(r'\b(?:cimento|cal|argamassa|areia|brita|po de pedra|tinta|cola|racao|cafe|acucar|alimento\w*|leite|formula\w*|dieta\w*|medicamento\w*|vacina\w*'
                     r'|sonda\w*|lanceta\w*|seringa\w*|agulha\w*|cateter\w*|curativo\w*|luva descartavel|reagente\w*|sensor\w*|reservatorio\w*|conjunto de infusao'
                     r'|bobina\w*|papel|combustivel|gasolina|diesel|semente\w*|adubo\w*|descartavel|detergente|sabao|po, (?:ate )?\d+ g)\b')
S = tx.ORIGEM
VALIDADE = 'A garantia do produto é a validade dada pelo fabricante, quando houver, e a troca do que vier vencido, com defeito ou fora da especificação ' \
           '(sugestão: Lei nº 14.133/2021, art. 40, § 1º, III).'
FRASES = [
    (re.compile(r'(?:Os produtos terão garantia|A garantia (?:mínima )?do produto (?:será|é)) (?:mínima )?de (?:no mínimo )?12 (?:\(doze\) )?meses(?: ' + S + r')?'
                r'(?:, contados do recebimento definitivo)?(?: ' + S + r')?(?:, sem [^.]*)?\.'), VALIDADE),
    (re.compile(r' (?:A garantia|Ela) não (?:estende|afasta) o prazo de validade [^.]*\.'), ''),
    (re.compile(r'Durante a garantia, a contratada'), 'A contratada'),
    (re.compile(r'na garantia de 12 meses, (na validade)'), r'\1'),
    (re.compile(r'A garantia do produto continua depois disso, pelo seu prazo\.'), 'A troca do produto com defeito continua possível até o fim da validade.'),
]
DESCONTO = re.compile(r'(a diferença será )descontada da garantia prestada(?:, (?:quando|se) houver)?,? ou (?:será )?(cobrada judicialmente)')
SEM_GARANTIA = re.compile(r'(?:[Nn]ão (?:será|se|há|haverá)[^.\n]{0,25}garantia (?:da contratação|de execução|contratual|dos arts))'
                          r'|(?:[Gg]arantia (?:da contratação|de execução contratual)[.:] ?[Nn]ão)')


def itens_de_consumo(caso):
    itens = separa_entrada.entrada(caso)['entrada']['pedido']['itens']
    return [str(i['texto']) for i in itens if CONSUMO.search(tx.limpo(str(i['texto'])))]


def conserta(docs, caso, lista=''):
    registro, saida = {'validade_no_lugar_da_garantia': [], 'desconto_que_nao_cabe': []}, {}
    consumo = itens_de_consumo(caso)
    for doc, t in docs.items():
        if consumo and FRASES[0][0].search(t):
            for padrao, novo in FRASES:
                for m in list(padrao.finditer(t)):
                    registro['validade_no_lugar_da_garantia'].append({'documento': doc, 'linha': t.count('\n', 0, m.start()) + 1, 'saiu': m.group().strip()[:230]})
                t = padrao.sub(novo, t)
        if SEM_GARANTIA.search(t):
            for m in DESCONTO.finditer(t):
                registro['desconto_que_nao_cabe'].append({'documento': doc, 'linha': t.count('\n', 0, m.start()) + 1, 'saiu': m.group()})
            t = DESCONTO.sub(r'\1\2', t)
        saida[doc] = t
    return saida, lista, registro
