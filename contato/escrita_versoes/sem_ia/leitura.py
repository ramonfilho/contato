"""Lê a entrada do caso e devolve dados limpos, com o que falta e o que não bate separado do texto."""
import re

from numeros import DINHEIRO, NUM, brl, data_br, dinheiros, num

ABREVIA = re.compile(r'(?:\b(?:Av|art|arts|Art|n|nº|N|Dr|Dra|Sr|Sra|inc|p|pág|tel|R)\.)$')
VAZIO = re.compile(r'\bVAZI[OA]S?\b')
META = re.compile(r'^(?:mas\s+)?(?:[OA]s?\s+)?(?:DFD|estudo|termo|entrada|pedido|aviso|edital|minuta|contrato|portal|norma|aprovação|ligação|quadro|texto)\b'
                  r'(?!\s+(?:é de|foi feito|precisa))[^.]*\b(?:diz|dizem|traz|trazem|fala|falam|cita|citam|aponta|não está|não consta|não dá|previa|está em branco|não vieram|está escrita)\b', re.I)


def frases(s):
    """Separa em frases sem quebrar em 'Av.', 'art.' nem em número."""
    partes, atual = [], ''
    for pedaco in re.split(r'(?<=\.)\s+', ' '.join(str(s).split())):
        atual = f'{atual} {pedaco}'.strip()
        if ABREVIA.search(atual) and not atual.endswith('n.º.'):
            continue
        if atual:
            partes.append(atual)
        atual = ''
    if atual:
        partes.append(atual)
    return partes


def sem_fonte(s):
    s = re.sub(r'\s*\[[^\]]*\]', '', str(s))
    return re.sub(r'\s+([.,:])', r'\1', ' '.join(s.split())).strip()


def ponto(s):
    s = s.strip().rstrip(',')
    return s if not s or s[-1] in '.!?:' else s + '.'


def maiuscula(s):
    return s[:1].upper() + s[1:]


def minuscula(s):
    p = s.split()[0] if s.split() else ''
    return s if len(p) > 1 and p[1:2].isupper() else s[:1].lower() + s[1:]


class Campo:
    """texto: o que se pode escrever. falta: não há dado. notas: frases sobre a entrada, que só servem à pergunta."""

    def __init__(self, bruto):
        self.bruto = '' if bruto is None else str(bruto).strip()
        limpo, self.notas, self.lacunas = [], [], []
        for f in frases(sem_fonte(self.bruto)):
            if VAZIO.search(f):
                resto = re.sub(r'^VAZIO[.:,]?\s*', '', f)
                if resto and not VAZIO.search(resto):
                    self.notas.append(ponto(resto))
                elif resto and not re.fullmatch(r'(?:.*:\s*)?VAZI[OA]S?\.?', resto):
                    self.lacunas.append(ponto(resto))
                elif ':' in resto or resto:
                    self.lacunas.append(ponto(resto))
            elif META.search(f):
                self.notas.append(ponto(f))
            else:
                limpo.append(f)
        self.texto = ' '.join(limpo).strip()
        self.nao_se_aplica = bool(re.match(r'n[ãa]o se aplica', self.texto, re.I))
        # "VAZIO. O DFD diz ..." não deixa texto para o documento
        if self.bruto.startswith('VAZIO'):
            self.notas = [ponto(x) for x in frases(sem_fonte(self.bruto))[1:]]
            self.texto, self.lacunas = '', []
        self.falta = not self.texto and not self.nao_se_aplica
        self.nota = ' '.join(self.notas)


def pergunta_da_lacuna(f):
    """'O número da linha é VAZIO.' vira 'Qual é o número da linha?'."""
    f = f.rstrip('.')
    m = re.match(r'(Quem .+?)\s+(?:é|está)\s+VAZI', f)
    if m:
        return m.group(1) + '?'
    m = re.match(r'([OA]s?|Uma?)\s+(.+?)\s+(é|está|estão|são|fica|ficam)\s+VAZI', f)
    if m:
        varios = m.group(3) in ('estão', 'são', 'ficam')
        return f'{"Quais são" if varios else "Qual é"} {m.group(1).lower()} {m.group(2)}?'
    m = re.match(r'(Datas?|Lista)\s+VAZI', f, re.I)
    if m:
        return f'Quais são as {m.group(1).lower()}?' if m.group(1).lower().endswith('s') else f'Qual é a {m.group(1).lower()}?'
    f = re.sub(r'[:,]?\s*(?:e\s+)?VAZI[OA]S?', '', f).strip()
    return f'Falta este dado: {minuscula(f)}. Qual é?' if f else ''


def rotulo_da_lacuna(f):
    """'O número de parcelas está VAZIO.' vira 'número de parcelas'."""
    m = re.match(r'(?:[OA]s?|Uma?)\s+(.+?)\s+(?:é|está|estão|são|fica|ficam)\s+VAZI', f)
    return m.group(1) if m else 'dado que falta'


class Valor:
    """Um valor em dinheiro, ou dois que não batem, cada um com a origem."""

    def __init__(self, bruto):
        self.bruto = str(bruto or '')
        self.alternativas = []      # [(valor, origem)]
        pedacos = re.findall(r'([^\[\]]+)(?:\[([^\]]*)\])?', self.bruto)
        for texto, origem in pedacos:
            partes = re.split(r'\s+e\s+(?=R\$)', texto) if not origem else [texto]
            for p in partes:
                vs = dinheiros(p)
                if vs and vs[0] not in [v for v, _ in self.alternativas]:
                    self.alternativas.append((vs[0], origem or ''))
        self.diverge = len(self.alternativas) > 1
        self.valor = self.alternativas[0][0] if len(self.alternativas) == 1 else None
        # "por litro", "por mês, o grupo todo"
        resto = DINHEIRO.sub('', sem_fonte(self.bruto), count=1).strip(' ,.')
        self.nota = '' if self.diverge else resto

    def ou(self):
        return ' ou '.join(brl(v) for v, _ in self.alternativas)

    def ou_com_origem(self):
        return ' ou '.join(brl(v) + (f' ({o})' if o else '') for v, o in self.alternativas)


class Item:
    def __init__(self, d, anterior=None):
        self.numero = d.get('numero')
        texto = sem_fonte(d.get('texto', ''))
        m = re.match(r'[OA] mesm[oa] [^,]+,\s*(.+)$', texto)
        if m and anterior:          # "O mesmo capacete, tamanho 58" repete o item de cima e troca o fim
            texto = anterior.texto.rsplit(',', 1)[0] + ', ' + m.group(1)
        self.texto = texto.rstrip('.')
        self.unidade = sem_fonte(d.get('unidade', 'unidade'))
        q = d.get('quantidade')
        self.nota_da_quantidade = ''
        if isinstance(q, (int, float)):
            self.quantidade = q
        else:
            self.nota_da_quantidade = sem_fonte(q or '')
            self.quantidade = None
            m = re.fullmatch(NUM, self.nota_da_quantidade)
            if m:
                self.quantidade, self.nota_da_quantidade = num(m.group()), ''
        cod = [v for k, v in d.items() if k.startswith('codigo')]
        self.codigo = '' if not cod or 'VAZIO' in str(cod[0]) else str(cod[0])
        self.unitario = self.total = None
        self.quantos_precos = None


def plural(unidade, q):
    if q == 1:
        return unidade
    p = unidade.split(' ')

    def um(w):
        if w in ('m³', 'm²', 'kg', 'm', 'g', 'km', 'ml'):
            return w
        if w.endswith('ção'):
            return w[:-2] + 'ões'
        if w == 'mês':
            return 'meses'
        if w.endswith(('r', 'z')):
            return w + 'es'
        if w.endswith('m'):
            return w[:-1] + 'ns'
        return w if w.endswith('s') else w + 's'

    p[0] = um(p[0])
    if len(p) > 1 and p[1] in ('quadrado', 'cúbico'):
        p[1] = um(p[1])
    return ' '.join(p)


class Anexo:
    def __init__(self, d):
        self.nome = sem_fonte(d.get('nome', 'anexo'))
        self.tipo = sem_fonte(d.get('tipo', ''))
        fatos = d.get('fatos') or d.get('fatos_que_so_ele_traz') or []
        fatos = fatos if isinstance(fatos, list) else frases(sem_fonte(fatos))
        self.fatos = [ponto(maiuscula(sem_fonte(f))) for f in fatos if f]
        self.nao_publicado = bool(re.search(r'não (?:publicad|achad)', self.tipo))


class Entrada:
    def __init__(self, d, texto_do_anexo='', texto_da_parecida=''):
        self.na_lista = None        # as perguntas que couberam, na segunda passada
        p = d.get('pedido') or {}
        self.data = data_br(d.get('data_da_compra'))
        self.quer_estudo = 'estudo' in str(d.get('documento_pedido', '')).lower()
        self.forma = sem_fonte(d.get('forma_da_compra', '')).lower()
        self.base_bruta = str(d.get('base_legal', ''))
        self.base = sem_fonte(self.base_bruta)
        self.secretaria = Campo(p.get('secretaria'))
        self.itens = []
        for i in p.get('itens') or []:
            self.itens.append(Item(i, self.itens[-1] if self.itens else None))
        for nome in ('motivo', 'data_em_que_precisa', 'prioridade', 'depende_de_outro_pedido', 'endereco',
                     'numero_de_entregas', 'intervalo_entre_entregas', 'prazo_de_entrega_ou_inicio', 'tamanhos',
                     'medidas_que_mudam_o_preco'):
            setattr(self, nome.replace('_de_entrega_ou_inicio', '').replace('numero_de_', ''), Campo(p.get(nome)))
        self.dotacao_bruta = str(p.get('dotacao') or '')
        self.dotacao = Campo(self.dotacao_bruta)
        an = d.get('arquivos_anexados')
        self.anexos = [Anexo(a) for a in an if isinstance(a, dict)] if isinstance(an, list) else []
        self.nota_dos_anexos = '' if isinstance(an, list) else Campo(an).nota
        self.texto_da_parecida = texto_da_parecida
        self.texto_do_anexo = ' '.join(texto_do_anexo.split())
        self.parecida = {k: Campo(v) for k, v in (d.get('compra_parecida') or {}).items()}
        pr = d.get('precos') or {}
        porn = {x.get('numero'): x for x in pr.get('por_item') or []}
        for i in self.itens:
            x = porn.get(i.numero, {})
            i.unitario, i.total = Valor(x.get('valor_de_um')), Valor(x.get('total'))
            n = str(x.get('quantos_precos', x.get('quantos_precos_valem', '')))
            i.quantos_precos = int(n) if n.isdigit() else None
        self.total = Valor(pr.get('total_da_compra'))
        self.sem_custo = 'sem custo' in str(pr.get('total_da_compra', '')).lower()
        self.fontes = Campo(pr.get('fontes'))
        self.menos_de_3 = Campo(pr.get('justificativa_com_menos_de_3'))
        self.sigilo = Campo(pr.get('sigilo')) if pr.get('sigilo') else None
        self.compra_do_bem = Campo(pr.get('compra_direta_do_bem')) if pr.get('compra_direta_do_bem') else None
        pl = d.get('plano_anual') or {}
        self.plano, self.plano_valor = Campo(pl.get('linha')), Campo(pl.get('valor_e_data_da_linha'))
        lei = d.get('lei') or {}
        self.normas = [sem_fonte(x) for x in lei.get('normas_na_data_da_compra') or []]
        self.regulado = Campo(lei.get('objeto_regulado'))
        al = dict(d.get('alem_das_seis') or {})
        self.estudo_bruto = sem_fonte(al.pop('estudo_da_mesma_compra', ''))
        self.elabora = Campo(al.pop('quem_elabora', ''))
        al.pop('usos_mais_comuns_de_contagem', None)
        self.extras = {k: str(v) for k, v in al.items()}

    def cabe(self, chave):
        return self.na_lista is None or chave in self.na_lista

    def norma(self, padrao):
        return next((n for n in self.normas if re.search(padrao, n)), '')
