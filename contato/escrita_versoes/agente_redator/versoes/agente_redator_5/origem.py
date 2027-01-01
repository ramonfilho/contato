"""MUDANÇA 1. Depois da resposta da IA, confere a origem de cada sugestão, sem IA.

Para cada "(sugestão: origem)", o programa abre a origem escrita e procura nela o assunto e o valor:
  compra parecida     o texto da compra citada
  prazo mais comum    a tabela do usos.py, a mesma que a IA recebeu
  texto padrão        o formato da secretaria, o mesmo que a IA recebeu
  lei                 o texto do artigo citado, na base de normas que o confere/ usa
  pedido              a entrada da compra
Achou: fica como está. Não achou: a sugestão sai e o lugar fica aberto.
Também conta como achado (versão 5): a porcentagem que fecha com os números da frase ou do pedido e não passa do "até" do artigo, a origem
que cita a lei e uma compra, o artigo que fala do capítulo inteiro, o prazo cujo assunto está no que vem antes, e a frase que só diz "segue o texto padrão".
Achar não basta: barreira.py procura o que desmente a sugestão (condição do artigo, conta, motivo, "não" trocado) e pode recusar.
Mais dois consertos: a origem vaga ("texto padrão do formato") ganha o nome do documento, e o valor copiado do texto
padrão sem aviso ganha a origem. Valor que o pedido já traz conta como confirmado, porque não veio da compra citada.
"""
import functools
import math
import re

import textos as tx
import barreira
import leis
import redige
import separa_entrada
import ultima_compra
import usos

NOME_DO_FORMATO = {'saude_principal_15_partes.txt': 'texto padrão da Saúde',
                   'transcon.txt': 'texto padrão da TransCon',
                   'obras_licitacao.txt': 'texto padrão da Secretaria de Obras',
                   'formato_da_lei.txt': 'texto padrão dos termos no formato da lei'}
VAGA = re.compile(r'^texto padrão(?: d[oe] formato| dos? termos? de Contagem| do termo)?$', re.I)
USO_DO_TEMA = {'vigência': 'vigência do contrato ou da ata', 'pagamento': 'pagamento, depois da nota fiscal',
               'entrega': 'entrega ou início, depois da ordem', 'troca': 'troca do que veio errado',
               'recebimento definitivo': 'recebimento definitivo', 'garantia': 'garantia do produto'}


def tipo(origem):
    if 'última compra' in origem:
        return 'última compra'
    if 'mais comu' in origem:
        return 'prazo mais comum'
    if 'texto padrão' in origem:
        return 'texto padrão'
    if re.match(r'(?:regra geral d[ae] )?(?:arts?\.|Lei|Decreto|§|Constituição)', origem):
        return 'lei'
    if re.search(r'\bart\. \d', origem) and not re.search(r'Pregão|Dispensa|Inexigib|Concorrência|Credenciamento', origem):
        return 'lei'
    if 'pedido' in origem:
        return 'pedido'
    return 'compra parecida'


def _janelas(t):
    """Janelas de três frases, e o peso de cada palavra: quanto mais rara na compra citada, mais ela pesa."""
    frases = [x for x in re.split(r'(?<=[.;:]) ', t) if x]
    juntas = [' '.join(frases[i:i + 3])[:1000] for i in range(len(frases))]
    conjuntos = [tx.raizes(x) for x in juntas]
    conta = {}
    for s in conjuntos:
        for x in s:
            conta[x] = conta.get(x, 0) + 1
    return conjuntos, lambda x: math.log((1 + len(conjuntos)) / (1 + conta.get(x, 0))) + .1


class Fontes:
    """Tudo o que uma sugestão deste caso pode citar."""

    def __init__(self, caso):
        self.caso = caso
        d = separa_entrada.entrada(caso)
        self.entrada = d['entrada']
        self.pedido = tx.limpo(redige.yaml.safe_dump(self.entrada, allow_unicode=True, width=100000) + ' ' + d['texto_do_anexo'])
        self.valores_do_pedido = [v[:2] for v in tx.valores(self.pedido)]
        self.raizes_do_pedido = tx.raizes(self.pedido)
        self.parecida = tx.limpo(d['texto_da_parecida'])
        self.formato = [tx.limpo(x) for x in redige.formato(self.entrada).split('\n') if x.strip()]
        self.nome_do_formato = NOME_DO_FORMATO[redige.qual_formato(self.entrada)]
        self.usos = {}
        for nome, n, u in re.findall(r'^- ([^:]+): (\d+) (dias úteis|dias corridos|horas|meses), em', usos.tabela(self.entrada), re.M):
            self.usos[nome] = tx.valores(tx.limpo(f'{n} {u}'))[0][:2]
        self.janelas, self.peso = _janelas(self.parecida)
        self.raizes_da_parecida = set().union(*self.janelas)
        self.pedacos_da_parecida = barreira.pedacos(self.parecida)
        self.negadas_na_parecida = barreira.negadas(self.parecida)
        self.pedacos_do_formato = [p for x in self.formato for p in barreira.pedacos(x)]

    def cobre(self, palavras):
        """Quanto do assunto aparece junto, na melhor janela da compra citada. Vai de 0 a 1."""
        if not palavras:
            return 0
        total = sum(map(self.peso, palavras))
        return max((sum(self.peso(x) for x in palavras & r) for r in self.janelas), default=0) / total

    def do_pedido(self, valor, frase):
        """O valor já está no pedido, no mesmo assunto. O período em meses vale sem a palavra ao lado: o pedido o traz na unidade do item."""
        if valor[1] == 'mes' and (tx.tem_valor(valor, self.valores_do_pedido) or re.search(rf"quantidade: {valor[0]:.0f} unidade: '?mes\b", self.pedido)):
            return True
        return _junto(self.pedido, valor, frase)


@functools.lru_cache(maxsize=None)
def artigo(norma, numero):
    t = leis.git('show', f'origin/main:{leis.BASE}/{leis.FEDERAIS[norma]}')
    m = re.search(r'(?ms)^\W*Art\.?\s*' + numero + r'(?!\d|-).*?(?=^\W*Art\.?\s*\d|\Z)', t)
    return tx.limpo(m.group()) if m else ''


@functools.lru_cache(maxsize=None)
def capitulo(norma, numero):
    """O texto do capítulo em que o artigo está. Serve para o artigo que remete a ele ("a documentação referida neste Capítulo")."""
    t = leis.git('show', f'origin/main:{leis.BASE}/{leis.FEDERAIS[norma]}')
    m = re.search(r'(?m)^\W*Art\.?\s*' + numero + r'(?!\d|-)', t)
    if not m:
        return ''
    titulos = [x.start() for x in re.finditer(r'(?m)^\W*CAP[ÍI]TULO\b', t)]
    return tx.limpo(t[max([x for x in titulos if x < m.start()] or [m.start()]):min([x for x in titulos if x > m.start()] or [len(t)])])


def _junto(texto, valor, frase, antes=230, depois=130):
    """O valor aparece no texto, com o assunto da frase por perto?"""
    assunto = tx.temas(frase)
    # o prazo de receber só vale com a palavra de receber por perto. Nos outros, basta um dos assuntos da frase
    if assunto[:1] in (['recebimento definitivo'], ['recebimento provisório']):
        assunto = assunto[:1]
    padrao = '|'.join(dict(tx.TEMAS)[x] for x in assunto)
    return any(tx.mesmo_valor(valor, v) and re.search(padrao, texto[max(0, v[2] - antes):v[3] + depois]) for v in tx.valores(texto))


COMPRA = re.compile(r',?(?: e)? (?:n?[oa] )?(?:Pregão|Dispensa|Inexigibilidade|Concorrência|Credenciamento|Chamamento)\b.*')


def _e_a_parecida(compra, fontes):
    numero = re.search(r'\d+', compra)
    nome = str((fontes.entrada.get('compra_parecida') or {}).get('compra', ''))
    return bool(numero and re.search(rf'(?<!\d)0*{int(numero.group())}(?!\d)', nome))


def _singular(t):
    return re.sub(r'\b([a-z]+)ens\b', r'\1em', tx.limpo(t))


def _o_artigo_fala(s, corpo, norma, numeros):
    o = s['origem']
    if tx.raizes(s['trecho'] + ' ' + o).intersection(tx.raizes(corpo)) or any(re.search(dict(tx.TEMAS)[x], corpo) for x in tx.temas(s['trecho'])):
        return 'artigo'
    if tx.raizes(_singular(s['frase'])).intersection(tx.raizes(_singular(corpo))):
        return 'artigo'
    # "Não se exige qualificação técnica", com o artigo que dispensa "a documentação referida neste Capítulo"
    if 'neste capitulo' in corpo and re.search(r'\bnao\b|dispensad', tx.limpo(s['frase'])) and 'dispensad' in corpo:
        todo = ' '.join(capitulo(norma, a) for a in numeros)
        if len(tx.raizes(s['frase']).intersection(tx.raizes(todo))) >= 2:
            return 'capítulo do artigo'
    return None


def _pela_lei(s, vals, fontes):
    compra = COMPRA.search(s['origem'])
    o = COMPRA.sub('', s['origem'])
    norma = 'LC123' if 'Complementar' in o else '14133' if '14.133' in o else None
    so_artigos = re.sub(r'14\.133(?:/|, de )\d{4}|123/\d{4}|§§?\s*\d+º?(?: e \d+º?)?|nº', ' ', o.split(', que ')[0])
    numeros = re.findall(r'\b\d{1,3}\b', so_artigos)
    corpo = ' '.join(artigo(norma, a) for a in numeros) if norma else ''
    if not corpo.strip():
        return 'não conferida', 'a base de normas não traz esse artigo'
    frase = tx.limpo(s['frase'])
    if recusa := barreira.condicao_do_artigo(s['origem'], norma, numeros, fontes) or barreira.pela_lei_sozinha(frase, numeros) or barreira.limite_da_lei(tx.valores(frase), corpo):
        return 'sem apoio', recusa
    if e_cota := norma == 'LC123' and '48' in numeros and re.search(r'\bcota|\breserva', frase):
        if recusa := barreira.cota(frase, fontes):
            return 'sem apoio', recusa
        vals = [v for v in vals if v[1] != '%']      # a conta fechou com a quantidade do pedido
    elif recusa := barreira.numero_solto(frase, [fontes.pedido, corpo] + [fontes.parecida] * bool(compra), fontes):
        return 'sem apoio', recusa
    teto = [v for v in tx.valores(tx.limpo(o)) if v[1] == '%' and re.search(r'ate \d', tx.limpo(o)) and tx.tem_valor(v, tx.valores(corpo))]
    vals = [v for v in vals if not any(v[1] == '%' and v[0] <= x[0] for x in teto)]
    faltam = [v for v in vals if not tx.tem_valor(v, tx.valores(corpo))]
    if faltam and compra and _e_a_parecida(compra.group(), fontes):      # "no piso, a lei, e no teto, a compra": cada número na sua fonte
        faltam = [v for v in faltam if not _junto(fontes.parecida, v, s['assunto'])]
    if faltam:
        return 'sem apoio', 'o artigo não traz esse número'
    if not e_cota and (recusa := barreira.diz_o_contrario(frase, barreira.pedacos(corpo)) or barreira.perdeu_o_nao(frase, barreira.negadas(corpo))):
        return 'sem apoio', recusa
    if barreira.qual_criterio(frase) and norma == '14133' and {'40', '47'}.intersection(numeros) and '33' not in numeros:
        return 'confirmada', FALTA_O_33
    if como := _o_artigo_fala(s, corpo, norma, numeros):
        return 'confirmada', como
    return 'sem apoio', 'o artigo não fala do assunto'


# palavra que fala do próprio texto, e não da compra
META = tx.raizes('segue seguem constam consta nome demais valores descrito descritos listado listados')
NORMA_COM_NUMERO = re.compile(r'\b(resolucao|portaria|rdc|instrucao normativa|nbr)\b[^.;,\d]{0,40}(\d+)(/\d{2,4})?')
SEM_SUJEITO = re.compile(r'nao (?:se (?:exige|admite|aplica|permite)|sera|havera|ha|e) ?(?:exigid[oa]|admitid[oa])?(?:,|$)')
SEM_O_ANO = 'norma citada, sem o ano'
FALTA_O_33 = 'critério do pedido, sem o art. 33 na origem'


def _pelo_assunto(s, frase, fontes):
    """A frase sem número, conferida por ela mesma, e não junto com a frase de antes. Devolve como achou, ou None."""
    normas = list(NORMA_COM_NUMERO.finditer(frase))
    la = {(m.group(1), m.group(2)): m.group(3) for m in NORMA_COM_NUMERO.finditer(fontes.parecida)}
    if normas and all((m.group(1), m.group(2)) in la for m in normas):
        if any(m.group(3) and m.group(3) != la[m.group(1), m.group(2)] for m in normas):
            return SEM_O_ANO
        return 'norma citada'
    if SEM_SUJEITO.match(frase):      # "Não se exige, porque...": o assunto é o título de cima
        titulo = tx.limpo(s.get('titulo', ''))
        for m in re.finditer(re.escape(titulo), fontes.parecida) if titulo else ():
            a = max(fontes.parecida.rfind(x, 0, m.start()) for x in ('. ', '; '))
            ponto = re.search(r'[.] (?=[a-z]|\d+\.\d)', fontes.parecida[m.end():])
            if re.search(tx.NEGA, fontes.parecida[a + 1:m.end() + (ponto.start() if ponto else 300)]):
                return 'título de cima'
        return None
    palavras = tx.raizes(frase) - META
    if len(palavras) >= 2 and not normas and fontes.cobre(palavras) >= .6:      # o dobro da nota de sempre, porque a frase é curta
        return 'assunto da frase'
    return None


def _pela_compra(s, frase, vals, fontes):
    celula = frase.split('|')[-1].strip()
    if re.fullmatch(r'\d[\d.,/-]*', celula):          # código sozinho, numa célula de tabela
        achou = re.search(rf'(?<![\d.]){re.escape(celula)}(?![\d.]*\d)', fontes.parecida)
        return ('confirmada', 'código') if achou else ('sem apoio', 'a compra citada não traz esse código')
    todos = tx.valores(frase)
    if todos and all(_junto(fontes.parecida, v, s['assunto']) for v in todos):
        return 'confirmada', 'valor e assunto'
    for v in vals:
        if not _junto(fontes.parecida, v, s['assunto']):
            return 'sem apoio', 'a compra citada não traz esse valor para esse assunto'
    for nome, padrao in tx.SIM_OU_NAO.items():
        if re.search(padrao, frase):
            if not re.search(padrao, fontes.parecida):
                return 'sem apoio', f'a compra citada não fala de {nome}'
            aqui, la = tx.respostas(frase, nome), tx.respostas(fontes.parecida, nome)
            if aqui and 2 * la.count(aqui[0]) < max(1, la.count(not aqui[0])) and (la or aqui[0]):
                return 'sem apoio', f'a compra citada diz o contrário sobre {nome}'
            return 'confirmada', nome
    if vals:
        return 'confirmada', 'valor e assunto'
    palavras = {x for x in tx.raizes(s['trecho']) if x not in fontes.raizes_do_pedido or fontes.cobre({x}) > 0}
    nota = fontes.cobre(palavras)
    if nota >= .3:
        return 'confirmada', f'assunto {nota:.2f}'
    # a origem que explica o que tirou da compra ("quanto à logística e aos custos") é conferida pela explicação
    explica = re.search(r'\d{4}(?: de Contagem)?,\s*(.+)$', s['origem'])
    if explica:
        curtas = {x[:4] for x in tx.raizes(explica.group(1))}
        if curtas and max((len(curtas.intersection(x[:4] for x in r)) for r in fontes.janelas), default=0) / len(curtas) >= .6:
            return 'confirmada', 'explicação da origem'
    if como := _pelo_assunto(s, frase, fontes):
        return 'confirmada', como
    return 'sem apoio', f'a compra citada não trata do assunto ({nota:.2f})'


def assunto_de(s):
    """A frase que diz o assunto. "O prazo é de 30 dias" não diz, e então vale também o que vem antes na mesma linha."""
    return s['frase'] if tx.temas(s['frase']) else s['trecho']


MARCO = re.compile(r'\b(?:contad[oa]s?(?: a partir)?|a partir|depois|apos) (?:d[aeo]s? |[ao]s? )?[^.;,]*')
COBRANCA = r'nota fiscal|documentos? (?:fisca(?:l|is)|de cobranca)|fatura|boleto'


def temas_do_prazo(s):
    """De que é o prazo. "Contados do recebimento provisório" diz quando ele começa, e não de que ele é."""
    frase = tx.limpo(s['frase'])
    sem_marco = MARCO.sub(' ', frase)
    achados = tx.temas(sem_marco)
    if re.search(r'(?:prazo|duracao) da contratac\w+\b(?! d[aeo]s? (?!servico|objeto|obra))', sem_marco) and 'vigência' not in achados:
        achados.append('vigência')
    # "30 dias depois da nota fiscal" é o pagamento, e "guarda o material por 30 dias da nota fiscal" não é
    if not achados and not tx.raizes(re.sub(r'dias?|horas|meses|uteis|util|corridos|maximo', ' ', sem_marco)) and re.search(COBRANCA, ' '.join(MARCO.findall(frase))):
        achados = ['pagamento']
    if not achados:      # "O prazo é de 5 dias úteis": vale o assunto da frase de antes
        antes = s['trecho'][:len(s['trecho']) - len(s['frase'])].strip()
        achados = tx.temas(MARCO.sub(' ', tx.limpo(re.split(tx.FIM_DE_FRASE, antes)[-1])))[:1]
    return achados


def confere(s, fontes):
    """('confirmada' | 'sem apoio' | 'não conferida', motivo). Primeiro acha a sugestão na fonte, e depois procura o que a desmente."""
    situacao, motivo = _acha(s, fontes)
    if situacao == 'confirmada' and (recusa := _desmente(s, fontes, motivo)):
        return 'sem apoio', recusa
    return situacao, motivo


def _desmente(s, fontes, achado):
    t, frase = tipo(s['origem']), tx.limpo(s['frase'])
    if s.get('titulo') and len(tx.raizes(frase)) < 2:      # "Não é exigida": o assunto é o título de cima
        frase = tx.limpo(s['titulo']) + ': ' + frase
    if t in ('última compra', 'pedido'):
        return None
    if t == 'texto padrão':
        return barreira.de_quem_e_o_texto(frase, s['origem'], fontes) or barreira.diz_o_contrario(frase, fontes.pedacos_do_formato)
    if t == 'prazo mais comum' and re.search(r'\bnao (?:e|sera|sao|serao|deve|ha|havera)\b', frase):
        return 'a frase nega o prazo que a tabela traz'
    recusa = barreira.criterio(frase, fontes) or barreira.itens_da_compra(frase, fontes)
    if recusa or t != 'compra parecida':
        return recusa
    celula = frase.split('|')[-1].strip()
    if re.fullmatch(r'\d[\d.,/-]*', celula):      # código sozinho, já achado
        return None
    recusa = barreira.numero_solto(celula, [fontes.parecida, fontes.pedido], fontes) or barreira.parte_sem_fonte(s['frase'], frase, fontes)
    if recusa or achado in tx.SIM_OU_NAO and tx.respostas(frase, achado):      # o sim ou o não já foi comparado
        return recusa
    return barreira.diz_o_contrario(frase, fontes.pedacos_da_parecida, fontes.peso) or barreira.perdeu_o_nao(frase, fontes.negadas_na_parecida)


def _acha(s, fontes):
    s = dict(s, assunto=assunto_de(s))
    frase = tx.limpo(s['frase'])
    todos = tx.valores(frase)
    vals = [v for v in todos if not fontes.do_pedido(v, s['assunto'])]
    t = tipo(s['origem'])
    if t == 'última compra':
        return ultima_compra.confere(s, fontes.caso)
    if t == 'prazo mais comum':
        for tema in dict.fromkeys(tx.temas(s['assunto']) + temas_do_prazo(s)):
            uso = fontes.usos.get(USO_DO_TEMA.get(tema))
            if uso and todos and tx.mesmo_valor(uso, todos[-1]):
                return 'confirmada', tema
        return 'sem apoio', 'a tabela dos prazos mais comuns não traz esse prazo para esse assunto'
    if t == 'pedido':
        nums = re.findall(r'\d+', frase)
        if nums and all(re.search(rf'\b{n}\b', fontes.pedido) for n in nums):
            return 'confirmada', 'pedido'
        ditas = tx.raizes(re.sub(r'\bpedido\b', '', s['origem']))
        if not nums and ditas and len(ditas.intersection(fontes.raizes_do_pedido)) >= .5 * len(ditas):      # a origem conta o que o pedido diz, sem número
            return 'confirmada', 'pedido'
        return 'sem apoio', 'o pedido não traz o número'
    if t == 'texto padrão':
        alvo = tx.raizes(s['frase'] + ' ' + s.get('depois', ''))      # o aviso pode vir no meio da frase copiada
        if re.search(r'\bseguem? o texto padrao', frase):      # a frase só anuncia o texto: vale o assunto dela
            alvo = tx.raizes(re.sub(r'\bseguem? o texto padrao.*', '', frase)) or alvo
        nota = max((len(alvo & tx.raizes(x)) / max(1, len(alvo)) for x in fontes.formato if all(_junto(x, v, s['assunto'], 999, 999) for v in vals)), default=0)
        precisa = 1 if 'segue' in frase and alvo != tx.raizes(s['frase'] + ' ' + s.get('depois', '')) else .3      # a frase que só anuncia tem um assunto só, e ele está lá inteiro
        return ('confirmada', 'formato') if nota >= precisa else ('sem apoio', 'o texto padrão não traz esse valor para esse assunto')
    if t == 'lei':
        return _pela_lei(s, vals, fontes)
    return _pela_compra(s, frase, vals, fontes)


# ---------- o conserto ----------

PRAZO = r'(\d+(?:,\d+)?\s*[º°]?\s*(?:\([^)]*\)\s*)?(?:dias? úte(?:is|l)|dia útil|dias? corridos|dias?|horas?|h\b|meses|m[eê]s|anos?|%))'
ROTULO = {'recebimento definitivo': 'prazo do recebimento definitivo', 'recebimento provisório': 'prazo do recebimento provisório',
          'multa': 'percentual da multa', 'entrega': 'prazo de entrega', 'liquidação': 'prazo de liquidação', 'vigência': 'prazo do contrato'}
# prazo que já tem a sua pergunta em perguntas.py ou em lista_386.py. Os outros entram com "definir", que também tem
COM_PERGUNTA = ('entrega', 'troca', 'garantia', 'regularização', 'pagamento', 'vigência', 'liquidação', 'recebimento definitivo', 'recebimento provisório')


def titulo_acima(texto, pos):
    """O título mais perto, acima da linha: linha curta, sem ponto no fim. Sem o número do item."""
    for linha in reversed(texto[:texto.rfind('\n', 0, pos) + 1].split('\n')):
        t = re.sub(r'^\s*\d[\d.]*\s*', '', linha).strip()
        t = t.capitalize() if t.isupper() else t
        if 3 < len(t) < 70 and not re.search(r'[.;:|]$|\||\[ABERTO', t):
            return t
    return ''


def _nucleo(frase, titulo):
    """(nome do ponto, rótulo do lugar) da frase que sai inteira. O rótulo é uma expressão que se entende sozinha."""
    frase = frase.strip().rstrip('.:')
    nega = re.match(r'Não (?:se |será |serão |é |são |há |haverá )?(?:(?:exig|admit|aceit|permit|cab|aplic)\w*|necess\w+)?\s*([^,;:.]*)', frase)
    if nega:
        nome = re.split(r' (?:porque|pois|por|para|quando|se) ', ' ' + nega.group(1) + ' ')[0].strip() or titulo
        return (nome, f'definir se cabe {nome.lower()}') if nome else ('', 'definir este ponto')
    if m := re.match(r'([^:|]{3,60}):\s', frase + ' '):
        return m.group(1), f'definir {m.group(1).lower()}'
    if m := re.match(r'((?:O|A|Os|As) )([^,;:|]{3,80}?) (?:é|são|será|serão|fica|ficam|ficará|ficarão)\b', frase):
        return m.group(2), f'definir {m.group(1).lower()}{m.group(2)}'
    if m := re.match(r'((?:O|A|Os|As) )([^,;:|]{3,80}?) (?:deve|pode|poderá|tem|têm|terá|terão|segue|atende|cumpre|vale|inclui|cobre|começa|termina|ocorre|depende|precisa|exige'
                     r'|recebe|paga|entrega|presta|faz|consiste)\w{0,3}\b', frase):
        return m.group(2), f'definir a regra sobre {m.group(1).lower()}{m.group(2)}'
    return (titulo, f'definir {titulo.lower()}') if titulo else ('', 'definir este ponto')


def _abre(texto, s):
    """Tira a sugestão sem apoio e deixa o lugar aberto. Devolve (texto novo, rótulo)."""
    frase = texto[s['f']:s['inicio']]
    limpa = tx.limpo(frase)
    vals = tx.valores(limpa)
    if 'parcela unica' in limpa:
        rotulo = 'uma ou mais parcelas'
        novo = re.sub(r'parcela única', f'[ABERTO: {rotulo}]', frase, flags=re.I)
    elif not vals and (nome := next((n for n, p in tx.SIM_OU_NAO.items() if re.search(p, limpa)), None)):
        rotulo = nome
        novo = f'{nome[0].upper() + nome[1:]}: [ABERTO: {nome}]'
    elif vals and (achados := list(re.finditer(r'(até o |em até |até )?' + PRAZO, frase))):
        m, todos = achados[-1], temas_do_prazo(s) or tx.temas(assunto_de(s))
        tema = todos[0] if todos else ''
        titulo = titulo_acima(texto, s['f']).lower()
        rotulo = ROTULO.get(tema, 'prazo de ' + tema) if tema else f'prazo de {titulo}' if titulo else 'prazo'
        if vals[-1][1] == '%':
            quem = re.search(r'(?:^|, )([aoAO]s?) ([^,;]{3,60}?) (?:é|são|será|serão|fica|corresponde)\b', frase)
            rotulo = ROTULO['multa'] if 'multa' in todos else 'definir o percentual' + (f' d{quem.group(1).lower()} {quem.group(2)}' if quem else f', em {titulo}' if titulo else '')
        elif tema not in COM_PERGUNTA:
            rotulo = 'definir o ' + rotulo
        novo = frase[:m.start()] + ('em até ' if m.group(1) else '') + f'[ABERTO: {rotulo}]' + frase[m.end():]
    elif s['f'] > s['a']:
        rotulo, novo = 'a frase saiu', ''
        depois = re.match(r'[.;]?[ ]*', texto[s['fim']:]).end()
        return (texto[:s['f']].rstrip(' ') + ' ' + texto[s['fim'] + depois:]).replace(' \n', '\n'), rotulo
    else:
        nome, rotulo = _nucleo(frase, titulo_acima(texto, s['f']))
        novo = f'{nome[0].upper() + nome[1:]}: [ABERTO: {rotulo}]' if nome else f'[ABERTO: {rotulo}]'
    fim = s['fim']
    if novo.endswith(']') and texto[fim:fim + 1] == ':':      # a frase anunciava uma lista, e o lugar aberto não anuncia
        novo, fim = novo + '.', fim + 1
    return texto[:s['f']] + novo.rstrip() + texto[fim:], rotulo


def _origem_que_falta(texto, fontes, ja):
    """Prazo ou percentual copiado do texto padrão, sem origem ao lado: ganha a origem. ja traz os pares (valor, assunto) já explicados."""
    feitos, linhas, acima = [], texto.split('\n'), ''
    da_lei = [v[:2] for x in linhas if re.search(r'\barts?\b|\bLei\b', x) for v in tx.valores(tx.limpo(x)) if v[1] == '%']
    for i, linha in enumerate(linhas):
        letra = re.match(r'\s*[a-z]\)', linha)
        if linha.strip() and not letra:
            acima = linha
        # a lista a), b) já tem a origem quando a linha de cima a traz
        if '|' in linha or letra and '(sugestão' in acima:
            continue
        for m in reversed(list(re.finditer(r'(?<![\d,.])\d{1,3}(?:,\d+)?\s*(?:h\s*)?(?:\([^)]*\)\s*)?(?:dias úteis|dias corridos|dias|horas|%(?:\s*\([^)]*\))?)', linha))):
            a = max([x.end() for x in re.finditer(tx.FIM_DE_FRASE, linha[:m.start()])] or [0])
            f = re.search(r'\.(?: |$)', linha[m.end():])
            frase = linha[a:m.end() + (f.start() if f else len(linha))]
            v = tx.valores(tx.limpo(m.group()))[0][:2]
            assunto = (tx.temas(frase) or [''])[0]
            # frase que cita a lei já tem a origem
            if '(sugestão' in frase or re.search(r'\barts?\b|\bLei\b|Decreto', frase) or tx.tem_valor(v, fontes.valores_do_pedido + da_lei):
                continue
            if any(assunto == x and tx.mesmo_valor(v, y) for y, x in ja):
                continue
            alvo = tx.raizes(frase)
            nota = max((len(alvo & tx.raizes(x)) / max(1, len(alvo)) for x in fontes.formato if _junto(x, v, frase, 999, 999)), default=0)
            uso = fontes.usos.get(USO_DO_TEMA.get(assunto))
            de_onde = fontes.nome_do_formato if nota >= .5 else 'prazo mais comum de Contagem' if uso and tx.mesmo_valor(uso, v) else None
            if de_onde:
                linha = linha[:m.end()] + f' (sugestão: {de_onde})' + linha[m.end():]
                ja.append((v, assunto))
                feitos.append({'linha': i + 1, 'valor': m.group().strip(), 'trecho': frase.strip()[:160]})
        linhas[i] = linha
    return '\n'.join(linhas), feitos


def confere_documento(texto, fontes):
    saida = []
    for s in tx.sugestoes(texto):
        s['tipo'], s['titulo'] = tipo(s['origem']), titulo_acima(texto, s['inicio'])
        s['situacao'], s['motivo'] = confere(s, fontes)
        saida.append(s)
    return saida


def conserta(docs, caso, lista=''):
    """docs: {'estudo': texto, 'termo': texto}. Devolve (docs, lista, registro). A lista de perguntas não muda aqui."""
    fontes, ja, saida = Fontes(caso), [], {}
    registro = {'saiu': [], 'nome_da_origem': [], 'origem_que_faltava': []}
    for doc, texto in docs.items():
        for s in reversed(confere_documento(texto, fontes)):
            if s['situacao'] == 'sem apoio':
                texto, rotulo = _abre(texto, s)
                registro['saiu'].append({'documento': doc, 'linha': s['linha'], 'trecho': s['trecho'][-220:], 'origem': s['origem'],
                                         'motivo': s['motivo'], 'lugar_aberto': rotulo})
            elif re.match(r'o pedido\b', s['origem']) and s['situacao'] == 'confirmada' and not re.search(r'\d', s['trecho'][-60:]):
                texto = texto[:s['inicio']].rstrip() + texto[s['fim']:]
            elif re.search(r'seguem? a sugestão$', s['frase']):      # "seguem a sugestão (sugestão: Pregão 059)"
                texto = texto[:s['inicio']].rstrip()[:-len('sugestão')] + 'compra parecida ' + texto[s['inicio']:]
            elif s['motivo'] == SEM_O_ANO:      # a compra citada traz a norma sem o ano, e o ano que a IA pôs sai
                trecho = re.sub(r'((?:[Rr]esolução|[Pp]ortaria|RDC|[Ii]nstrução [Nn]ormativa|NBR)[^.;,\d]{0,40}\d+)/\d{2,4}', r'\1', texto[s['f']:s['inicio']])
                texto = texto[:s['f']] + trecho + texto[s['inicio']:]
            elif s['motivo'] == FALTA_O_33:      # o critério é do art. 33, e os outros artigos tratam da divisão em itens
                inciso = barreira.CRITERIOS[barreira.qual_criterio(tx.limpo(s['frase']))]
                nova = re.sub(r'\barts?\. (?=\d)', f'arts. 33, {inciso}, e ', s['origem'], count=1)
                texto = texto[:s['inicio']] + f'(sugestão: {nova})' + texto[s['fim']:]
                registro['nome_da_origem'].append({'documento': doc, 'linha': s['linha'], 'trecho': s['trecho'][-120:], 'antes': s['origem'], 'depois': nova})
            elif VAGA.match(s['origem']):
                texto = texto[:s['inicio']] + f'(sugestão: {fontes.nome_do_formato})' + texto[s['fim']:]
                registro['nome_da_origem'].append({'documento': doc, 'linha': s['linha'], 'trecho': s['trecho'][-120:], 'antes': s['origem'],
                                                   'depois': fontes.nome_do_formato})
        for s in tx.sugestoes(texto):
            ja += [(v[:2], (tx.temas(s['frase']) or [''])[0]) for v in tx.valores(tx.limpo(s['frase']))]
        texto, feitos = _origem_que_falta(texto, fontes, ja)
        registro['origem_que_faltava'] += [dict(f, documento=doc) for f in feitos]
        saida[doc] = texto
    return saida, lista, registro
