"""Escreve os documentos de uma compra. Recebe só a entrada, e não sabe que existe resultado esperado."""
import re

import corrige_lei
import estudo
import termo
from compra import Compra
from leitura import Entrada
from mudancas import M


def escreve(pacote):
    """pacote: {'caso', 'entrada', 'texto_da_parecida', 'texto_do_anexo'}. Devolve {'termo', 'estudo' ou None, 'perguntas', 'leis'}."""
    c = Compra(Entrada(pacote['entrada'], pacote.get('texto_do_anexo', ''), pacote.get('texto_da_parecida', '')))
    docs = {'termo': termo.monta(c), 'estudo': estudo.monta(c) if c.e.quer_estudo else None}
    if M >= 4:      # segunda passada: o lugar que a lei não pede, e cuja pergunta não coube, não se abre
        e = Entrada(pacote['entrada'], pacote.get('texto_do_anexo', ''), pacote.get('texto_da_parecida', ''))
        e.na_lista = set(c.q.em_ordem())
        c = Compra(e)
        docs = {'termo': termo.monta(c), 'estudo': estudo.monta(c) if c.e.quer_estudo else None}
    docs = {k: v and limpa(c.q.numera(limpa(v))) for k, v in docs.items()}
    lista = c.q.lista({k: v for k, v in docs.items() if v}) + '\n'
    # o último passo antes de entregar: a lei citada com número errado sai certa, e a troca fica registrada
    leis = {}
    for k, v in {**docs, 'perguntas': lista}.items():
        if v:
            docs[k], *leis[k] = corrige_lei.corrige(v, c.e.data)
    return {**docs, 'leis': corrige_lei.registro(leis), 'correcoes': sum(len(x[0]) for x in leis.values()), 'compra': c, 'avisos': c.q.avisos_do_processo() if M >= 4 else ''}


def limpa(t):
    t = re.sub(r'\.\.(?!\.)', '.', t)
    return re.sub(r'[ \t]+(?=\n)', '', re.sub(r' {2,}(?=\S)', lambda m: m.group() if m.start() and t[m.start() - 1] == '\n' else ' ', t))
