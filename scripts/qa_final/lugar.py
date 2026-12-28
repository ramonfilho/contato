"""Abre o lugar da prova e o navegador, e fecha os dois no fim, mesmo quando a prova quebra no meio."""
from __future__ import annotations

from contextlib import contextmanager


@contextmanager
def aberto(a):
    """O lugar (a cópia ou o ar) e o navegador escondido, prontos para as pessoas entrarem."""
    from playwright.sync_api import sync_playwright
    if a.onde == "ar":
        from ar import NoAr as Lugar
    else:
        from copia import Copia as Lugar
    with sync_playwright() as p:
        navegador = getattr(p, a.motor).launch()
        lugar = Lugar(navegador) if a.onde == "ar" else Lugar(a.base)
        try:
            yield lugar, navegador
        finally:
            navegador.close()
            lugar.apaga()
