"""O número de cada coisa cai na linha dele na capa do edital, pelo caminho inteiro: a pessoa corrige a capa, as liberações saem, a página sugere os números e o envio grava."""
import re

import pytest

from tests.test_compra_em_andamento import andar, banco, certo, quem  # noqa: F401
from tests.test_compras_piloto import piloto  # noqa: F401
from tests.test_requisicao_e_liberacoes import CAPA, NUMEROS, ate_a_ccoaf, com_precos, documento, escrever_o_edital, liberar  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401

DO_EDITAL, DO_PROCESSO, DO_PREGAO, DO_PREGOEIRO = CAPA.split("\n")[:4]
PREAMBULO = CAPA[CAPA.index("\n\nO Município"):]
# (o alto da capa que a pessoa deixou, o que a página devia sugerir para o processo, o alto que devia sair)
CASOS = {
    "os-dois-numeros-escritos": (f"EDITAL DE LICITAÇÃO Nº 15/2027\nPROCESSO ADMINISTRATIVO Nº 1234/2026\nPROCESSO LICITATÓRIO Nº 88/2026\n{DO_PREGAO}\n{DO_PREGOEIRO}", "88/2026",
                                 "EDITAL DE LICITAÇÃO Nº 15/2027\nPROCESSO ADMINISTRATIVO Nº 1234/2026\nPROCESSO LICITATÓRIO Nº 201/2027\nPREGÃO ELETRÔNICO Nº 9/2027"),
    "so-o-administrativo-acrescentado": (f"{DO_EDITAL}\nPROCESSO ADMINISTRATIVO Nº 1234/2026\n{DO_PROCESSO}\n{DO_PREGAO}\n{DO_PREGOEIRO}", "",
                                         "EDITAL DE LICITAÇÃO Nº 15/2027\nPROCESSO ADMINISTRATIVO Nº 1234/2026\nPROCESSO LICITATÓRIO Nº 201/2027\nPREGÃO ELETRÔNICO Nº 9/2027"),
    "dois-nomes-e-um-numero-so": (f"EDITAL - PREGÃO ELETRÔNICO Nº 90.010/2027\n{DO_PROCESSO}\n{DO_PREGOEIRO}", "",
                                  "EDITAL - PREGÃO ELETRÔNICO Nº 9/2027\nPROCESSO LICITATÓRIO Nº 201/2027\nPregoeiro(a): Pregoeira de Teste"),
    "capa-real-com-o-processo-do-sei": ("Processo nº 1.00.000123/2026-0\nPROCESSO LICITATÓRIO NÚMERO 157/2026\nPREGÃO ELETRÔNICO NÚMERO 029/2026\nEDITAL Nº 066/2026", "157/2026",
                                        "Processo nº 1.00.000123/2026-0\nPROCESSO LICITATÓRIO NÚMERO 201/2027\nPREGÃO ELETRÔNICO NÚMERO 9/2027\nEDITAL Nº 15/2027"),
    "espaco-no-comeco-da-linha": (f"   EDITAL DE LICITAÇÃO Nº 10/2027\n   PROCESSO LICITATÓRIO Nº 88/2026\n   PREGÃO ELETRÔNICO Nº 3/2027\n{DO_PREGOEIRO}", "88/2026",
                                  "EDITAL DE LICITAÇÃO Nº 15/2027\n   PROCESSO LICITATÓRIO Nº 201/2027\n   PREGÃO ELETRÔNICO Nº 9/2027"),
    "a-lei-na-linha-de-cima": (f"EDITAL – LEI Nº 14.133/2021\n{DO_EDITAL}\n{DO_PROCESSO}\n{DO_PREGAO}\n{DO_PREGOEIRO}", "",
                               "EDITAL – LEI Nº 14.133/2021\nEDITAL DE LICITAÇÃO Nº 15/2027\nPROCESSO LICITATÓRIO Nº 201/2027\nPREGÃO ELETRÔNICO Nº 9/2027"),
}


@pytest.mark.parametrize("caso", CASOS)
def test_o_numero_cai_na_linha_dele(com_precos, quem, site, banco, caso):  # noqa: F811
    alto, sugestao, devia = CASOS[caso]
    central, compra = quem["central"], ate_a_ccoaf(quem)
    assert liberar(quem, compra, "orcamento", "ha_dinheiro", numero="77/2026")["feito"] is True
    escrever_o_edital(quem, compra)
    antes = documento(central, compra, "edital")[1]["capa"]
    assert certo("documento.corrigir_parte", usuario_id=central, processo_id=compra, tipo="edital", ordem=1, texto=alto + PREAMBULO, sobre=antes["id"])["gravada"] is True
    assert andar(central, compra, "edital", "enviou", "compras")["feito"] is True
    assert liberar(quem, compra, "juridico", "favoravel", texto="Pela legalidade.")["feito"] and liberar(quem, compra, "autoridade", "autorizada", numero="31/2026")["feito"]
    pagina = site.pagina("central", "/publicar", f"processo={compra}")
    sugeridos = dict(re.findall(r'<input id="p-(\w+)" name="\w+"[^>]*? value="([^"]*)"', pagina))
    r = site.abre("central", "/publicar", campos={"processo": str(compra), "de": "compra", **NUMEROS})
    depois = documento(central, compra, "edital")[1]["capa"]["texto"]
    pronta = site.pagina("central", "/publicar", f"processo={compra}&feito=pronta")
    assert r["statusCode"] == 303 and "O edital está pronto para publicar." in pronta
    assert "\n".join(l.strip() for l in depois.split("\n")).startswith("\n".join(l.strip() for l in devia.split("\n"))), "o número caiu na linha errada"
    assert sugeridos["numero_do_processo"] == sugestao, "a página sugeriu o número de outra linha"
