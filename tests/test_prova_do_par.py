"""A prova do par de modelos (contato/prova_do_par.py), sem rede: o banco e os dois modelos são de mentira."""
from __future__ import annotations

import json

import pytest
from test_classificador_das_decisoes import IMPROCEDENTE, abre_com

from contato import classificador_das_decisoes as cl
from contato import prova_do_par as pp
from contato import regra_no_texto_completado as completado

TCU = {"tribunal": "TCU", "numero": "Acórdão 1/2026 Plenário", "chave": "INFORMATIVO-LC-1-0", "data": "2026",
       "decisao": "Tese publicada no Informativo 500/2026: É regular exigir X.", "resultado": "tese do Informativo de Licitações e Contratos 500/2026"}
TCE = {"tribunal": "TCE-MG", "numero": "Denúncia 1160157", "chave": "27828-7ce9e02c", "data": "2024-10-17", "decisao": "improcedente, arquivamento",
       "resultado": "improcedente"}
SEM_TEXTO = {**TCE, "numero": "Denúncia 1", "chave": "27000-aaaaaaaa"}
COM_CAUSA = {"grupo": "com_causa", "causa_id": "qualificacao_tecnica", "trecho": "É regular exigir X."}


def roda(capsys, chaves, *respostas):
    pedidos = []

    def pedir(op, argumentos):
        pedidos.append((op, argumentos))
        assert op == "decisoes.chaves", f"a prova chamou {op}"
        return {"decisoes": [TCU, TCE, SEM_TEXTO]}

    abre = abre_com(*respostas)
    codigo = pp.rodar(chaves, pedir, lambda: "segredo-que-nao-pode-sair", modo_da_noite="regra_e_par", abre=abre, dorme=lambda s: None)
    saida = capsys.readouterr().out
    assert "segredo" not in saida
    linhas = [json.loads(x.removeprefix("PROVA_DO_PAR ")) for x in saida.splitlines()]
    return codigo, linhas, pedidos, abre


def test_escreve_as_respostas_o_acordo_o_rotulo_o_custo_e_o_tempo_e_so_le_o_banco(capsys):
    codigo, (abertura, tce, tcu, fecho), pedidos, abre = roda(capsys, [TCE["chave"], TCU["chave"]], IMPROCEDENTE, IMPROCEDENTE, COM_CAUSA, IMPROCEDENTE)
    assert codigo == 0 and pedidos == [("decisoes.chaves", {})] and len(abre.pedidos) == 4
    assert abertura["chave_do_modelo_lida"] is True and abertura["modo_da_noite"] == "regra_e_par"
    assert tce["regra"] == "a_ler" and tce["concordaram"] is True
    assert [r["modelo"] for r in tce["respostas"]] == list(cl.PAR) and all(r["custo_usd"] > 0 and r["segundos"] >= 0 for r in tce["respostas"])
    assert (tce["rotulo_que_sairia"]["grupo"], tce["rotulo_que_sairia"]["resultado"]) == ("improcedente", "improcedente")
    assert tce["rotulo_que_sairia"]["decisao"] == TCE["decisao"]   # o mesmo que está guardado
    assert tcu["concordaram"] is False and tcu["rotulo_que_sairia"]["resultado"].startswith(cl.SEM_CLASSE)
    assert "É regular exigir X." in abre.pedidos[2]["messages"][0]["content"]
    assert (fecho["concordaram"], fecho["discordaram"], fecho["gravadas"]) == (1, 1, 0) and fecho["custo_usd"] > 0


def test_decisao_sem_texto_ou_fora_do_banco_nao_chama_modelo_e_falha_a_prova(capsys):
    codigo, linhas, _, abre = roda(capsys, [SEM_TEXTO["chave"], "nao-existe"])
    assert codigo == 1 and abre.pedidos == []
    assert "sem texto" in linhas[1]["motivo"] and "não está guardada" in linhas[2]["motivo"]


def test_modelo_que_nao_responde_falha_a_prova(capsys):
    codigo, linhas, _, _ = roda(capsys, [TCU["chave"]], IMPROCEDENTE, 401)
    assert codigo == 1 and linhas[1]["concordaram"] is None and len(linhas[1]["respostas"]) == 1 and "401" in linhas[1]["motivo"]


@pytest.mark.parametrize("chaves", [[], ["a", "a"], [str(i) for i in range(11)]])
def test_lista_fora_do_formato_recusa_antes_do_banco(capsys, chaves):
    codigo, linhas, pedidos, abre = roda(capsys, chaves)
    assert codigo == 2 and pedidos == [] and abre.pedidos == [] and linhas[0]["etapa"] == "recusa"


def test_as_18_do_repositorio_viram_linha_a_ler_com_a_ementa_inteira():
    com_ementa = completado.carregar()
    for x in com_ementa:
        linha, regra, _ = pp.linha_da_noite(x["chave"], [{**TCE, "numero": x["numero"], "chave": x["chave"]}], com_ementa)
        assert cl.precisa_do_modelo(linha) and linha["causa_id"] == "" and x["ementa"] in cl.texto_da_decisao(linha) and regra
