"""A multa é uma só no termo, no edital e na minuta, e é a do Decreto municipal 1.998/2026, que o sistema guarda por artigo."""
import json
import re
from pathlib import Path

import pytest

from contato import multas_do_decreto, regras_por_tipo as rt
from tests.test_regras_por_tipo import compra, ficha

PASTA = Path(rt.__file__).parent
ARTIGOS = {d["artigo"]: d["texto"] for d in map(json.loads, (PASTA / "dados/base_dos_decretos/decretos_contagem/normas_por_artigo.jsonl").read_text(encoding="utf-8").splitlines()) if (d["numero"], d["ano"]) == (1998, 2026)}


def test_cada_percentual_do_termo_esta_no_artigo_do_decreto():
    assert multas_do_decreto.limites() == ("0,5% (cinco décimos por cento)", "30% (trinta por cento)")
    c = compra(rt.SERVICO)
    regras = ficha(c)["regras"]
    for chave, artigo in (("multa_atraso", "8"), ("multa_fora_da_especificacao", "11"), ("multa_outra_obrigacao", "10"), ("multa_extincao", "7"), ("multa_piso", "7")):
        ditos = re.findall(r"\d+(?:,\d+)?%", regras[chave]["texto"])
        assert ditos and set(ditos) <= set(re.findall(r"\d+(?:,\d+)?%", ARTIGOS[artigo])), chave
    assert regras["multa_extincao"]["valor"] == "30%"


@pytest.mark.parametrize("nome", ["minuta_pregao", "pregao_licitacao", "pregao_saude"])
def test_o_edital_e_a_minuta_leem_a_multa_total_do_mesmo_lugar_que_o_termo(nome):
    linhas = [l for l in (PASTA / f"textos_do_edital/{nome}.txt").read_text(encoding="utf-8").splitlines() if "na inexecução total" in l]
    assert len(linhas) == 1 and "de {multa_total} sobre" in linhas[0] and "%" not in linhas[0]
