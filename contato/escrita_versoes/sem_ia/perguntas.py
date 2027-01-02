"""A lista do que conferir, com no máximo 5 perguntas por compra (Decisão 374), as mais importantes primeiro.

Quem não cabe na lista não some: o lugar sem origem fica aberto, e o aviso vai escrito na parte do documento que trata do assunto.
"""
import re

from mudancas import M

MAXIMO = 5
# a ordem dos assuntos: quantidade, preço, prazo, objeto e verba. Depois vêm os avisos, que só entram se sobrar lugar
ASSUNTOS = [
    ('quantidade', r'media|quantidade\d+|conta|conta_area|volume|memoria'),
    ('preço', r'preco|frete|sigilo|fontes|menos3|velho|prova_preco|limite|etapas'),
    ('prazo', r'vigencia|prazo|prazo_falta\d+|entregas\d+|cronograma|intervalo|validade|reposicao'),
    ('objeto', r'objeto|motivo|local\d*|regulado|credenciamento|distribui|fabricante'),
    ('verba', r'dotacao|repasse'),
    ('caminho da compra', r'ramo|imovel|exclusividade|emergencia'),
    ('comprar ou alugar', r'aluguel'),
    ('estudo', r'estudo'),
    ('plano anual', r'plano'),
    ('verba da União', r'uniao'),
    ('papel do processo', r'norma|orgao\d+|anexo_.*|ti|luxo'),
    ('compra ligada', r'correlatas'),
    ('pessoas', r'gestor|assina'),
]
if M >= 4:
    # Decisão 382: primeiro o que muda quantidade e preço. Depois o que a lei ou o formulário pedem no documento. O papel do processo fica por último
    ASSUNTOS = [
        ('quantidade', r'media|quantidade\d+|conta|conta_area|volume|memoria|unidade'),
        ('preço', r'preco|frete|fabricante|limite|etapas|aluguel|fontes'),
        ('prazo', r'vigencia|prazo|prazo_falta\d+|entregas\d+|cronograma|intervalo|validade|reposicao'),
        ('objeto', r'objeto|motivo|local\d*|credenciamento|distribui'),
        ('verba', r'dotacao|repasse'),
        ('pedido pela lei ou pelo formulário', r'estudo|plano|gestor|orgao\d+'),
        ('papel do processo', r'ramo|menos3|velho|prova_preco|imovel|exclusividade|emergencia|regulado|uniao|norma|anexo_.*|ti|luxo|correlatas|sigilo'),
        ('assinatura', r'assina'),
    ]
if M >= 6:
    # Decisão 386: primeiro o que muda quantidade e preço, depois o que a lei, o decreto ou o formulário exigem, e por último o resto
    ASSUNTOS = [
        ('muda quantidade e preço', r'media|quantidade\d+|conta|conta_area|volume|memoria|unidade|preco|frete|limite|etapas'),
        ('exigido', r'fabricante|objeto|horario|local\d*|vigencia|prazo|prazo_falta\d+|entregas\d+|cronograma|intervalo|dotacao|aluguel|fontes|plano|motivo|credenciamento|distribui'),
        ('resto', r'regulado|validade|reposicao|repasse|estudo|ramo|orgao\d+'),
        ('papel do processo', r'menos3|velho|prova_preco|imovel|exclusividade|emergencia|uniao|norma|anexo_.*|ti|luxo|correlatas|sigilo'),
        ('assinatura', r'assina|gestor')]
ORDEM_386 = 'media quantidade0 conta memoria volume unidade conta_area preco frete limite etapas fabricante objeto local local0 horario cronograma entregas0 entregas9 prazo prazo_falta0 vigencia intervalo dotacao aluguel fontes plano motivo'.split()
NA_ORDEM = 'media quantidade0 conta memoria volume unidade conta_area preco frete fabricante limite aluguel etapas fontes objeto estudo plano gestor'.split()
GRUPOS = ['nao_bate', 'falta', 'lei', 'assinatura']


class Perguntas:
    def __init__(self):
        self.todas, self.avisos, self.sugestoes = {}, {}, {}
        self.do_resto = set()       # assunto que nesta compra ninguém exige
        self.fortes, self.fracas = set(), set()     # a que sobe para o objeto, e a que é só papel do processo

    def faz(self, chave, texto, opcoes=None, grupo='falta', aviso=''):
        """Guarda a pergunta e devolve o sinal que vira 'pergunta N' no documento. O aviso só aparece se a pergunta não couber."""
        if chave not in self.todas:
            self.todas[chave] = (texto, opcoes, grupo)
            self.avisos[chave] = aviso
        return '{{' + chave + '}}'

    def aberto(self, rotulo, chave, texto, opcoes=None, grupo='falta', aviso=''):
        return f'[PREENCHER, {self.faz(chave, texto, opcoes, grupo, aviso)}: {rotulo}]'

    def escolher(self, rotulo, chave, texto, opcoes=None):
        return f'[ESCOLHER, {self.faz(chave, texto, opcoes, "nao_bate")}: {rotulo}]'

    def assunto(self, chave):
        if M >= 6 and chave in self.fracas | self.do_resto:
            return 2 if chave in self.do_resto else 3
        if 4 <= M < 6 and chave in self.fortes | self.fracas:
            return 3 if chave in self.fortes else 6
        return next(i for i, (_, p) in enumerate(ASSUNTOS) if re.fullmatch(p, chave))

    def por_importancia(self):
        if M >= 6:       # dentro do exigido, o que falta vem antes do que só não bate, porque o que falta reprova
            return sorted(self.todas, key=lambda c: (self.assunto(c), self.assunto(c) == 1 and self.todas[c][2] == 'nao_bate', ORDEM_386.index(c) if c in ORDEM_386 else 99, GRUPOS.index(self.todas[c][2])))
        if M >= 4:
            return sorted(self.todas, key=lambda c: (self.assunto(c), NA_ORDEM.index(c) if c in NA_ORDEM else 99, GRUPOS.index(self.todas[c][2])))
        return sorted(self.todas, key=lambda c: (c != 'media', self.assunto(c), c != 'objeto', GRUPOS.index(self.todas[c][2])))

    def em_ordem(self):
        # papel do processo não gasta o clique do servidor, fora o limite da dispensa e a licença do objeto
        if M >= 6:
            P = [c for c in self.por_importancia() if self.assunto(c) < 3]
        else:
            P = [c for c in self.por_importancia() if M < 4 or self.assunto(c) < 6 or c in ('ramo', 'regulado')]
        return P[:MAXIMO]

    def de_fora(self):
        dentro = self.em_ordem()
        return [c for c in self.por_importancia() if c not in dentro]

    def numera(self, texto):
        """Troca cada sinal pelo número da pergunta. A que ficou de fora perde o sinal, e deixa o aviso no lugar."""
        texto = re.sub(r'\{\{sug:(\w+)\}\}', lambda m: self.sugestoes[m.group(1)], texto)
        n = {c: i for i, c in enumerate(self.em_ordem(), 1)}
        if M >= 5:      # o lugar que espera resposta se escreve como os outros, e não como recado
            texto = re.sub(r'Conferir na (\{\{\w+\}\})(\.|$)', r'Situação: [PREENCHER, \1: resposta].', texto, flags=re.M)
        for c in self.todas:
            aviso = '' if c in n or M >= 5 else self.avisos[c]      # o recado para quem monta o processo não entra no documento
            texto = texto.replace('{{aviso:' + c + '}}', aviso)
            if c in n:
                texto = texto.replace('{{' + c + '}}', f'pergunta {n[c]}')
                continue
            sinal = re.escape('{{' + c + '}}')
            if c in self.sugestoes:         # o par que não bate sai com o primeiro valor, e a origem dos dois
                texto = re.sub(r'\[ESCOLHER, ' + sinal + r'[^\]]*\]', lambda m: self.sugestoes[c], texto)
            texto = re.sub(r' ?Situação: \[PREENCHER, ' + sinal + r': resposta\]\.', '', texto)
            texto = re.sub(r'(\[(?:PREENCHER|ESCOLHER)), ' + sinal, r'\1', texto)
            texto = re.sub(r' ?(?:Conferir na|O certo sai da) ' + sinal + r'\.', '', texto)
            texto = re.sub(r' ?\(' + sinal + r'\)', '', texto)
        return re.sub(r'\{\{aviso:[^}]+\}\}', '', texto)

    def avisos_do_processo(self):
        """O que ficou de fora das 5 e não é parte do documento: fica num arquivo à parte, para quem monta o processo."""
        fora = [c for c in self.de_fora() if self.assunto(c) == (6 if M < 6 else 3)]
        return '\n'.join('- ' + self.todas[c][0] for c in fora) + ('\n' if fora else '')

    def lista(self, documentos):
        """documentos: {'termo': texto já numerado}. Diz onde cada resposta entra."""
        linhas = []
        for i, c in enumerate(self.em_ordem(), 1):
            texto, opcoes, _ = self.todas[c]
            if opcoes:
                texto += ' ' + ' '.join(f'( ) {o}' for o in opcoes)
            onde = []
            for nome, t in documentos.items():
                parte, partes = '', []
                for linha in t.split('\n'):
                    m = re.match(r'(\d+)\. [A-ZÀ-Ú]', linha)
                    parte = m.group(1) if m else parte
                    if re.search(rf'pergunta {i}\b', linha) and parte and parte not in partes:
                        partes.append(parte)
                if partes:
                    onde.append(f'{nome}, {"parte" if len(partes) == 1 else "partes"} {", ".join(partes)}')
            linhas.append(f'{i}. {texto}' + (f' (Onde: {" e ".join(onde)}.)' if onde else ''))
        return '\n'.join(linhas)
