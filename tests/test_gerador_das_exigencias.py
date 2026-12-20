"""O gerador da lista de exigências (item 0.1.5) reproduz, byte a byte, a lista e o arquivo de artigos citados que estão no repositório."""
from __future__ import annotations

import json

from contato.gerador_das_exigencias import gera


def test_o_gerador_reproduz_a_lista_de_444_exigencias_byte_a_byte():
    lista, _ = gera.montar()
    assert len(lista) == 444
    assert gera.em_jsonl(lista).encode("utf-8") == gera.LISTA.read_bytes()


def test_o_gerador_reproduz_os_artigos_citados_byte_a_byte():
    _, citados = gera.montar()
    assert len(citados) == 127
    assert gera.em_jsonl(citados).encode("utf-8") == gera.ARTIGOS_CITADOS.read_bytes()


def test_as_chaves_sao_unicas_e_a_entrada_e_so_lei_e_decreto():
    lista, _ = gera.montar()
    assert len({x["chave"] for x in lista}) == 444
    normas = [json.loads(l) for l in gera.NORMAS.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert {n["norma"] for n in normas} <= {"lei", "decreto"}


def test_a_linha_de_comando_grava_os_dois_arquivos(tmp_path):
    assert gera.main(["--lista", str(tmp_path / "l.jsonl"), "--artigos", str(tmp_path / "a.jsonl")]) == 0
    assert (tmp_path / "l.jsonl").read_bytes() == gera.LISTA.read_bytes()
    assert (tmp_path / "a.jsonl").read_bytes() == gera.ARTIGOS_CITADOS.read_bytes()
