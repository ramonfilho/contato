"""O CPF que a leitura de imagem errou não sai no texto da página nem nos números em dúvida. Todo CPF daqui é inventado."""
from __future__ import annotations

import re

import pytest

from contato import base_de_leitura, conferencia_dos_numeros, numeros_em_duvida
from contato.cpf_no_texto import OCULTO, cpf_mal_lido_com_bolinhas
from tests.test_base_de_leitura import MUNICIPIO, TR, _compra_com_partes, _parte, _texto, con, usuario  # noqa: F401
from tests.test_cpf_no_texto import FORMAS
from tests.test_sinais_dos_numeros_chegam import _conferencia

# o mesmo CPF inventado de tests/test_cpf_no_texto.py, e o que a leitura de imagem faz com ele
MAL_LIDOS = ["CPF: 12345678901", "CPF nº 12345678911", "CPF n.º 12.456.789-09", "CPF/MF n.º 123.4a6.789-09", "CPF: 123 456789 - 0%", "CPF: ' aa. 123. 4/5 -a", "CPF sob o nº. 1 2 3 . 4 5 6 . 7 8 9 - 0 9",
             "CPF: 123.456.7", "CPF/MF nº 123.456.78-09", "CPF: 123.4S6.789-09", "C.P.F. 123,456,789-0", "CPE: 12345678901", "cpf 1234567",
             "TESTE:12345678901", "TESTE:1234567890", "portadora do 123.456.789-0S", "portadora do 123.456.78-09", "CPF\n123.456.789-0",
             "CPF/CNPJ: 123.456.789-1", *(f"CPF {f}" for f in FORMAS)]
FICAM = ["CPF/CNPJ: 12.345.678/0001-95", "CPF/CNPJ 12345678000195", "copia do CPF em 10 dias", "CPF e RG. Lei 14.133/2021", "CPF 14.133/2021",
         "CPF, 24/12/2026", "CPF ate 2 vias", "despesa 33.90.39-56", "valor 123.456.789,09", "elevador 12345678900", "CEP 32.115-240",
         "CPF\n\n2. OBJETO", "processo 038/2025", "R$ 1.030.200,10", "10.302.0012.1131", "CPF dos responsaveis 150 unidades",
         "CPF nº 12/2025", "CPF 123/2025", "Telefone:3133330000", "Tel:31999990000", "Processo:12345678911", "Joana: 3133330000"]


@pytest.mark.parametrize("escrito", MAL_LIDOS)
def test_o_cpf_mal_lido_vira_bolinhas_sem_mudar_o_tamanho(escrito):
    texto = f"Joana de Teste, {escrito}, assina. Item 77 do edital"
    limpo = cpf_mal_lido_com_bolinhas(texto)
    assert len(limpo) == len(texto) and re.findall(r"\d+", limpo) == ["77"] and limpo.startswith("Joana de Teste, ")


@pytest.mark.parametrize("cpf", [*FORMAS, "123.456.789-\n09", "123.456.789\n09", "123 456 789\n09", "12345678909"])
@pytest.mark.parametrize("antes", ["CPF ", "CPF: ", "CPF/RG: 12.345.678 ", "RG e CPF 12345678 ", "CPF e RG nº 1.234.567 - ", "CPF nº 12/2025 ", "CPF 123 ",
                                   "RG MG-12.345.678 CPF ", "JOANA:", "CPF: 123.456.7 ", ""])
def test_o_cpf_escrito_certo_nao_e_quebrado_pela_regra_do_mal_lido(cpf, antes):
    texto = f"Joana, {antes}{cpf}, assina"
    limpo = cpf_mal_lido_com_bolinhas(texto)
    assert len(limpo) == len(texto) and limpo.endswith(re.sub(r"\d", "•", cpf) + ", assina")


@pytest.mark.parametrize("escrito", FICAM)
def test_o_que_nao_e_cpf_fica(escrito):
    texto = f"Consta {escrito} no edital"
    assert cpf_mal_lido_com_bolinhas(texto) == texto


@pytest.mark.parametrize("escrito", MAL_LIDOS)
def test_o_cpf_mal_lido_some_do_trecho_e_das_duas_leituras(escrito):
    texto = f"Joana, {escrito}, assina"
    da_primeira = [{"primeira": a["segunda"], "segunda": "7", "inicio": m.inicio, "fim": m.fim, "trecho": None}
                   for m in conferencia_dos_numeros.numeros(texto) for a in [{"segunda": m.texto}]]
    lidos = numeros_em_duvida.com_trecho(_conferencia(texto, da_primeira), texto)
    lidos += numeros_em_duvida.com_trecho(_conferencia("nada", conferencia_dos_numeros.divergencias("nada", texto)), "nada")
    assert len(lidos) == 2 * len(da_primeira) > 0
    for n in lidos:
        assert {n["primeira"], n["segunda"]} <= {OCULTO, None} and not re.search(r"\d", n["trecho"]), n


@pytest.mark.parametrize("escrito", MAL_LIDOS)
def test_o_trecho_cortado_em_qualquer_ponto_do_cpf_mal_lido_nao_o_mostra(escrito):
    for longe in range(0, 50):
        for segunda in (f"Joana {escrito} " + "x" * longe + " termo 132/2026 fim", "termo 132/2026 " + "x" * longe + f" {escrito} fim"):
            achado = next(n for n in conferencia_dos_numeros.divergencias("nada", segunda) if n["segunda"] == "132/2026")
            [n] = numeros_em_duvida.com_trecho(_conferencia("nada", [achado]), "nada")
            assert n["segunda"] == "132/2026" and "".join(re.findall(r"\d", n["trecho"])) == "1322026", (longe, n)


def test_a_base_entrega_a_pagina_sem_cpf_e_o_texto_guardado_fica(con, usuario):  # noqa: F811
    pagina = _texto(1, com="cafe torrado " + " fim ".join(MAL_LIDOS) + " CNPJ 12.345.678/0001-95")
    chave = _compra_com_partes(con, MUNICIPIO, 10, "Aquisição de café torrado e moído", _parte(TR, 1, [pagina]))
    [trecho] = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído")["trechos"]
    miolo = trecho["texto"][trecho["texto"].index("cafe torrado"):trecho["texto"].index(" CNPJ 12")]
    assert "•" in miolo and not re.search(r"\d", miolo) and "CNPJ 12.345.678/0001-95" in trecho["texto"]
    assert con.execute("SELECT texto FROM parte_do_documento_da_compra WHERE chave_compra = %s", (chave,)).fetchone()["texto"] == pagina
