"""Fecha a lista do que conferir, sem IA: ordem de importância, no máximo 5 perguntas e o mesmo número nos dois documentos."""
import re

MAXIMO = 5
ORDEM = ['quantidade', 'preço', 'prazo', 'objeto', 'verba', 'aviso']
ABERTO = re.compile(r'\[ABERTO (\d+): ?')


def le(lista):
    """[(número, assunto, texto)] na ordem em que a IA escreveu."""
    saida = []
    for linha in lista.split('\n'):
        m = re.match(r'\s*(\d+)\.\s*(?:\[([^\]]+)\])?\s*(.+)', linha)
        if m:
            assunto = (m.group(2) or 'aviso').strip().lower()
            saida.append([int(m.group(1)), assunto if assunto in ORDEM else 'aviso', m.group(3).strip()])
        elif linha.strip() and saida:
            saida[-1][2] += ' ' + linha.strip()
    return saida


def fecha(documentos, lista):
    """documentos: {nome: texto}. Devolve (documentos, lista final, o que o programa mudou)."""
    perguntas, vistos = [], set()
    for p in le(lista):
        if p[0] not in vistos:
            vistos.add(p[0])
            perguntas.append(p)
    perguntas.sort(key=lambda p: ORDEM.index(p[1]))
    ficam, saem = perguntas[:MAXIMO], perguntas[MAXIMO:]
    novo = {p[0]: i for i, p in enumerate(ficam, 1)}
    sem_pergunta = set()

    def troca(m):
        n = int(m.group(1))
        if n in novo:
            return f'[ABERTO {novo[n]}: '
        if n not in vistos:
            sem_pergunta.add(n)
        return '[ABERTO: '

    documentos = {k: ABERTO.sub(troca, t) for k, t in documentos.items()}
    texto = ''.join(f'{i}. {p[2]}\n' for i, p in enumerate(ficam, 1))
    return documentos, texto, {'perguntas_da_ia': len(perguntas), 'cortadas_pelo_programa': [p[1] + ': ' + p[2] for p in saem],
                               'assuntos': [p[1] for p in ficam], 'abertos_que_perderam_o_numero': sorted(sem_pergunta)}
