"""O CPF que a leitura de imagem errou não sai no texto da página nem nos números em dúvida. Todo CPF daqui é inventado."""
from __future__ import annotations

import json
import re

import pytest
from psycopg.types.json import Jsonb

from contato import base_de_leitura, busca_do_piloto, conferencia_dos_numeros, db, numeros_em_duvida
from contato.cpf_no_texto import OCULTO, cpf_mal_lido_com_bolinhas
from tests.test_base_de_leitura import MUNICIPIO, TR, _compra_com_partes, _parte, _texto, con, usuario  # noqa: F401
from tests.test_cpf_no_texto import FORMAS
from tests.test_sinais_dos_numeros_chegam import _conferencia

# o mesmo CPF inventado de tests/test_cpf_no_texto.py, e o que a leitura de imagem faz com ele
SOBRAS = ["CPF: 123 IDA 45 67", "CPF: AbcDef GHIJK 8! 901. TH -XO", "CPE: eaTESTEXA 1 CPF: ' DEL. 123. 4/5 -s6", "CPF: 123 IDA 45 67 CPF: AbcDef GHIJK 8! 901",
          "CPF 123 IDA 45 67", "CPF: 123.456.789-\n     09", "(CPF 123.XXX.XXX-09)"]
MAL_LIDOS = ["CPF: 12345678901", "CPF nº 12345678911", "CPF n.º 12.456.789-09", "CPF/MF n.º 123.4a6.789-09", "CPF: 123 456789 - 0%", "CPF: ' aa. 123. 4/5 -a", "CPF sob o nº. 1 2 3 . 4 5 6 . 7 8 9 - 0 9",
             "CPF: 123.456.7", "CPF/MF nº 123.456.78-09", "CPF: 123.4S6.789-09", "C.P.F. 123,456,789-0", "CPE: 12345678901", "cpf 1234567",
             "TESTE:12345678901", "TESTE:1234567890", "portadora do 123.456.789-0S", "portadora do 123.456.78-09", "CPF\n123.456.789-0",
             "CPF/CNPJ: 123.456.789-1", *SOBRAS, "TESTE: 12345678911", "Processo:12345678911", "Telefone:12345678911", *(f"CPF {f}" for f in FORMAS)]
FICAM = ["CPF/CNPJ: 12.345.678/0001-95", "CPF/CNPJ 12345678000195", "copia do CPF em 10 dias", "CPF e RG. Lei 14.133/2021", "CPF 14.133/2021",
         "CPF, 24/12/2026", "CPF ate 2 vias", "despesa 33.90.39-56", "valor 123.456.789,09", "elevador 12345678900", "CEP 32.115-240",
         "CPF\n\n2. OBJETO", "processo 038/2025", "R$ 1.030.200,10", "10.302.0012.1131", "CPF dos responsaveis 150 unidades",
         "CPF nº 12/2025", "CPF 123/2025", "Telefone:3133330000", "Tel:31999990000", "Processo:20250012345", "Protocolo:12345672025",
         "Processo: 12345678911", "Telefone: 31999990000", "NIRE:31201234567", "Joana: 3133330000", "CPF e RG de 3 socios"]
# o que vem depois do CPF que sobrou em pedaços e não é parte dele
VIZINHOS = ["CNPJ 12.345.678/0001-95", "12.345.678/0001-95", "R$ 45,00", "R$ 1.234,56", "1.234,56", "24/12/2026", "Lei 8666", "Lei 14.133/2021", "processo 038/2025",
            "12345.678901/2025-11", "Tel 3133330000", "(31) 98765-4321", "3133-4444", "10 dias", "item 7", "\n\n2. OBJETO"]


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


@pytest.mark.parametrize("vizinho", VIZINHOS)
def test_o_que_vem_depois_do_cpf_em_pedacos_e_nao_e_dele_fica(vizinho):
    assert cpf_mal_lido_com_bolinhas(f"CPF: 123 IDA {vizinho} fim") == f"CPF: ••• IDA {vizinho} fim"
    assert cpf_mal_lido_com_bolinhas("CPF: 123.456.789-0" + f"9 Rua Rosa 150, {vizinho}").endswith(f" Rua Rosa 150, {vizinho}")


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


@pytest.mark.parametrize("escrito", [e for e in MAL_LIDOS if e not in SOBRAS])
def test_o_trecho_cortado_em_qualquer_ponto_do_cpf_mal_lido_nao_o_mostra(escrito):
    for longe in range(0, 50):
        for segunda in (f"Joana {escrito} " + "x" * longe + " termo 132/2026 fim", "termo 132/2026 " + "x" * longe + f" {escrito} fim"):
            achado = next(n for n in conferencia_dos_numeros.divergencias("nada", segunda) if n["segunda"] == "132/2026")
            [n] = numeros_em_duvida.com_trecho(_conferencia("nada", [achado]), "nada")
            assert n["segunda"] == "132/2026" and "".join(re.findall(r"\d", n["trecho"])) == "1322026", (longe, n)


@pytest.mark.parametrize("escrito", SOBRAS)
def test_o_cpf_em_pedacos_some_do_trecho_cortado_enquanto_a_palavra_cpf_esta_nele(escrito):
    """Limite conhecido: quando o corte leva a palavra CPF e o que resta começa por letras, o trecho guardado não diz que o número é de um CPF."""
    for longe in range(0, 50):
        for segunda in (f"Joana {escrito} " + "x" * longe + " termo 132/2026 fim", "termo 132/2026 " + "x" * longe + f" {escrito} fim"):
            achado = next(n for n in conferencia_dos_numeros.divergencias("nada", segunda) if n["segunda"] == "132/2026")
            [n] = numeros_em_duvida.com_trecho(_conferencia("nada", [achado]), "nada")
            assert n["segunda"] == "132/2026" and "132/2026" in n["trecho"]
            for depois in re.split(r"CP[FE]", n["trecho"])[1:]:
                assert not re.search(r"\d", depois.replace("132/2026", "")), (longe, n)


def test_a_base_entrega_a_pagina_sem_cpf_e_o_texto_guardado_fica(con, usuario):  # noqa: F811
    pagina = _texto(1, com="cafe torrado " + " fim ".join(MAL_LIDOS) + " CNPJ 12.345.678/0001-95")
    chave = _compra_com_partes(con, MUNICIPIO, 10, "Aquisição de café torrado e moído", _parte(TR, 1, [pagina]))
    [trecho] = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído")["trechos"]
    miolo = trecho["texto"][trecho["texto"].index("cafe torrado"):trecho["texto"].index(" CNPJ 12")]
    assert "•" in miolo and not re.search(r"\d", miolo) and "CNPJ 12.345.678/0001-95" in trecho["texto"]
    assert con.execute("SELECT texto FROM parte_do_documento_da_compra WHERE chave_compra = %s", (chave,)).fetchone()["texto"] == pagina


def test_o_trecho_da_busca_geral_e_os_titulos_saem_sem_o_cpf_mal_lido(con, usuario):  # noqa: F811
    """O trecho do resultado da busca, mesmo com a palavra CPF antes do corte, e os títulos do documento e da parte, nas duas saídas."""
    pagina = _texto(1, com="cafe torrado e moido")
    chave = _compra_com_partes(con, MUNICIPIO, 10, "Aquisição de café torrado e moído", _parte(TR, 1, [pagina]))
    for n, escrito in enumerate(MAL_LIDOS):
        for longe in (0, 60, 85, 100, 108):
            texto = "y " * 200 + escrito + " " + "x" * longe + " berimbau " + escrito + " fim" * 90
            with db.escrever(con):
                con.execute("UPDATE texto_do_documento_da_compra SET texto = %s WHERE chave_compra = %s", (texto, chave))
                con.execute("UPDATE documento_da_compra SET titulo = %s WHERE chave_compra = %s", (f"Contrato 7/2026 {escrito}", chave))
                con.execute("UPDATE parte_do_documento_da_compra SET titulo = %s WHERE chave_compra = %s", (f"Termo 8/2026 {escrito}", chave))
            [item] = next(g for g in busca_do_piloto.buscar(con, usuario, "berimbau")["grupos"] if g["tipo"] == "documento")["itens"]
            assert not re.search(r"\d", item["trecho"]), (longe, item["trecho"])
            assert item["trecho"][slice(*item["destaque"])] == "berimbau" and re.findall(r"\d+", item["titulo"]) == ["7", "2026"]
        if n % 8 == 0:
            [trecho] = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído")["trechos"]
            assert re.findall(r"\d+", trecho["titulo_do_documento"]) == ["7", "2026"] and re.findall(r"\d+", trecho["titulo_da_parte"]) == ["8", "2026"]
    assert con.execute("SELECT texto FROM texto_do_documento_da_compra WHERE chave_compra = %s", (chave,)).fetchone()["texto"] == texto


def test_os_sinais_da_pagina_com_dois_cpfs_em_pedacos_chegam_todos_e_sem_eles(con, usuario):  # noqa: F811
    """A forma da compra que falhou na prova no ar de 24/12/2026: o CPF das testemunhas lido em pedaços, com letras no meio, nas duas leituras."""
    pagina = _texto(1, com="cafe torrado e moido Matricula: 24905 CPE: eaTESTEXA 1 CPF: ' DEL. 123. 4/5 -s6")
    chave = _compra_com_partes(con, MUNICIPIO, 10, "Aquisição de café torrado e moído", _parte(TR, 1, [pagina]))
    segunda = "Matricula 24906-1 - Teste CPF: 123 IDA 45 67 CPF: AbcDef GHIJK 8! 901. TH -XO"
    i, j = pagina.index("24905"), pagina.index("TEXA 1") + 5
    numeros = [{"primeira": "24905", "segunda": None, "inicio": i, "fim": i + 5, "trecho": None}, {"primeira": "1", "segunda": None, "inicio": j, "fim": j + 1, "trecho": None},
               *conferencia_dos_numeros.divergencias("nada", segunda)]
    conferencia = _conferencia(pagina, numeros)
    numeros_em_duvida.conferir_o_formato(conferencia, pagina)
    with db.escrever(con):
        con.execute("UPDATE texto_do_documento_da_compra SET conferencia_dos_numeros = %s WHERE chave_compra = %s", (Jsonb(conferencia), chave))
    [trecho] = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído")["trechos"]
    [item] = next(g for g in busca_do_piloto.buscar(con, usuario, "torrado")["grupos"] if g["tipo"] == "documento")["itens"]
    for saida in (trecho["numeros_em_duvida"], item["numeros_em_duvida"]):
        assert len(saida) == len(numeros) > 5 and saida[0]["primeira"] == "24905" and "24905" in saida[0]["trecho"]
        for n in saida:
            assert {n["primeira"], n["segunda"]} <= {"24905", "24906-1", OCULTO, None}, n
            assert not any(re.search(r"\d", depois) for depois in re.split(r"CP[FE]", n["trecho"])[1:]), n
    assert "24906-1" in json.dumps(trecho["numeros_em_duvida"])
