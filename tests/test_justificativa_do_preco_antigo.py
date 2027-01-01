"""A justificativa sai da mesma conta que escolheu os preços (28/12/2026). Em "coluna para deionizador de água" valeram três compras do último ano e uma antiga, e o texto dizia que não havia três."""
import pytest

from contato import pesquisa_de_precos as p
from contato import tabela_dos_precos, tela_dos_precos


def _precos(novos, antigos):
    return [{"id": -n, "antigo": n > novos, "usa": True, "motivo": "", "fonte": p.PORTAL, "uf": "MG"} for n in range(1, novos + antigos + 1)]


@pytest.mark.parametrize("novos", range(6))
@pytest.mark.parametrize("antigos", range(1, 4))
def test_o_texto_conta_as_compras_que_valeram(novos, antigos):
    texto = p._explica(_precos(novos, antigos), 0 if novos + antigos >= 3 else 3)
    assert ("O último ano não tem três compras do mesmo produto que valham na conta." in texto) == (novos < 3) and "na base" not in texto and "art. 5º, § 3º" in texto
    if novos >= 3:
        assert f"{novos} do último ano e {antigos} mais antiga{'s' if antigos > 1 else ''}" in texto and f"{novos + antigos} preços de compras públicas" in texto


def test_o_preco_antigo_avisa_que_esta_fora_do_prazo():
    """As palavras da Decisão 52."""
    novo, antigo = _precos(1, 1)
    assert "Fora do prazo, só com justificativa" in tela_dos_precos._na_conta(antigo) and "Fora do prazo" not in tela_dos_precos._na_conta(novo)
    assert tabela_dos_precos.FORA_DO_PRAZO == "Fora do prazo, só com justificativa"
