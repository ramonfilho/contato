"""A rodada em paralelo começa pelos arquivos de teste mais demorados (ARQUIVOS_LENTOS, em tests/conftest.py)."""
from pathlib import Path
from types import SimpleNamespace

from tests.conftest import ARQUIVOS_LENTOS, lentos_primeiro

PASTA = Path(__file__).resolve().parent


def item(arquivo, teste):
    return SimpleNamespace(path=PASTA / arquivo, nome=f"{arquivo}::{teste}")


def test_os_lentos_vao_para_o_comeco_na_ordem_da_lista_e_o_resto_fica_como_estava():
    itens = [item("test_a.py", "um"), item(ARQUIVOS_LENTOS[1], "x"), item("test_b.py", "dois"),
             item(ARQUIVOS_LENTOS[0], "y"), item(ARQUIVOS_LENTOS[1], "z"), item("test_a.py", "tres")]
    lentos_primeiro(itens)
    assert [i.nome for i in itens] == [f"{ARQUIVOS_LENTOS[0]}::y", f"{ARQUIVOS_LENTOS[1]}::x", f"{ARQUIVOS_LENTOS[1]}::z",
                                       "test_a.py::um", "test_b.py::dois", "test_a.py::tres"]


def test_todo_arquivo_da_lista_existe():
    # O arquivo renomeado ou apagado sai da lista, para ela continuar dizendo quais são os lentos.
    assert [nome for nome in ARQUIVOS_LENTOS if not (PASTA / nome).is_file()] == []
