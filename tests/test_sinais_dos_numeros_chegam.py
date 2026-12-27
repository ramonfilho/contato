"""Todo número em dúvida guardado chega à base de leitura do redator e à busca da tela, com o pedaço de texto em volta (Decisão 190).

A prova no ar de 23/12/2026 mediu 261 de 841 na base (o resto estava em parte duvidosa ou de outro tipo) e nenhum trecho na busca da tela."""
from __future__ import annotations

import json
import re

import pytest
from psycopg.types.json import Jsonb

from contato import base_de_leitura, busca_do_piloto, conferencia_dos_numeros, db, numeros_em_duvida
from contato.cpf_no_texto import OCULTO
from tests.test_base_de_leitura import (  # noqa: F401
    EDITAL,
    ETP,
    MJ,
    MUNICIPIO,
    TR,
    _compra_com_partes,
    _parte,
    _texto,
    con,
    usuario,
)
from tests.test_cpf_no_texto import FORMAS

MINUTA, SEM_TIPO = "minuta_de_contrato", "nao_identificada"


def conferir(con, chave: str) -> int:  # noqa: F811
    """Grava em cada página do documento dois sinais: um número do texto e um que só a segunda leitura achou. Devolve quantos gravou."""
    texto = con.execute("SELECT texto FROM texto_do_documento_da_compra WHERE chave_compra = %s", (chave,)).fetchone()["texto"]
    paginas, numeros, inicio = [], [], 0
    for n, pagina in enumerate(texto.split("\f"), 1):
        paginas.append({"pagina": n, "inicio": inicio, "fim": inicio + len(pagina)})
        i = inicio + pagina.index("codigo ") + len("codigo ")
        primeira = texto[i:i + 8]
        numeros += [{"pagina": n, "primeira": primeira, "segunda": "44905207", "inicio": i, "fim": i + 8, "trecho": None},
                    {"pagina": n, "primeira": None, "segunda": f"{n}/2026", "inicio": None, "fim": None, "trecho": f"FURLAN {n}/2026"}]
        inicio += len(pagina) + 1
    conferencia = {"arquivo_sha256": "a" * 64, "paginas_conferidas": paginas, "paginas_pendentes": [], "paginas_sem_conferencia": [],
                   "numeros": numeros}
    numeros_em_duvida.conferir_o_formato(conferencia, texto)
    with db.escrever(con):
        con.execute("UPDATE texto_do_documento_da_compra SET conferencia_dos_numeros = %s WHERE chave_compra = %s", (Jsonb(conferencia), chave))
    return len(numeros)


def pagina(n: int) -> str:
    return _texto(n, com=f"cafe torrado despesa codigo 2490520{n} do elemento")


def sinais(r: dict) -> list[tuple]:
    """(compra, página, primeira, segunda, trecho) de tudo o que uma lista da base devolve."""
    nos_trechos = [(t["chave_compra"], t["pagina"], n) for t in r["trechos"] for n in t["numeros_em_duvida"] or []]
    fora = [(p["chave_compra"], p["pagina"], n) for p in r["numeros_em_duvida_fora_dos_trechos"]["paginas"] for n in p["numeros"]]
    return sorted((c, p, n["primeira"] or "", n["segunda"], n["trecho"]) for c, p, n in nos_trechos + fora)


def test_todo_sinal_da_compra_chega_a_base_seja_qual_for_a_parte(con, usuario):  # noqa: F811
    cafe = _compra_com_partes(con, MUNICIPIO, 10, "Aquisição de café torrado e moído",
                              _parte(TR, 1, [pagina(1), pagina(2)]), _parte(SEM_TIPO, 3, [pagina(3)], separacao="duvidosa"),
                              _parte(MINUTA, 4, [pagina(4)]), _parte(TR, 5, [pagina(5)], separacao="duvidosa"))
    gravados = conferir(con, cafe)
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído")
    achados = sinais(r)
    assert len(achados) == gravados == 10 and len(set(achados)) == 10
    assert all((p or s) in trecho for _, _, p, s, trecho in achados)
    fora = r["numeros_em_duvida_fora_dos_trechos"]
    assert fora["total"] == 6 and [(p["pagina"], p["partes"][0]["tipo"], p["partes"][0]["separacao"]) for p in fora["paginas"]] == [
        (3, SEM_TIPO, "duvidosa"), (4, MINUTA, "segura"), (5, TR, "duvidosa")]
    assert sorted(t["pagina"] for t in r["trechos"]) == [1, 2]                 # o texto da parte duvidosa continua fora da base
    # com um trecho só, a página que não coube no limite manda os números pela outra lista, e o tipo que a compra não tem também
    assert sinais(base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído", limite=1)) == achados
    sem_o_tipo = base_de_leitura.buscar(con, usuario, tipo=ETP, objeto="café torrado e moído")
    assert sem_o_tipo["trechos"] == [] and sinais(sem_o_tipo) == achados


def test_o_sinal_da_compra_repetida_e_o_da_outra_esfera_tambem_chegam(con, usuario):  # noqa: F811
    texto = [pagina(1), pagina(2)]
    uma = _compra_com_partes(con, MUNICIPIO, 10, "Aquisição de café torrado e moído", _parte(EDITAL, 1, texto))
    outra = _compra_com_partes(con, MUNICIPIO, 11, "Aquisição de café torrado e moído", _parte(EDITAL, 1, texto))
    de_fora = _compra_com_partes(con, MJ, 12, "Aquisição de café torrado e moído", _parte(EDITAL, 1, [pagina(6)]), _parte(MINUTA, 2, [pagina(7)]))
    con.execute("UPDATE documento_da_compra SET esfera = 'federal' WHERE chave_compra = %s", (de_fora,))
    total = conferir(con, uma) + conferir(con, outra)
    de_fora_total = conferir(con, de_fora)
    r = base_de_leitura.buscar(con, usuario, tipo=EDITAL, objeto="café torrado e moído")
    assert len(sinais(r)) == total == 8 and {s[0] for s in sinais(r)} == {uma, outra}
    assert len(sinais(r["outra_esfera"])) == de_fora_total == 4 and {s[0] for s in sinais(r["outra_esfera"])} == {de_fora}


def test_o_teto_da_lista_diz_o_total(con, usuario, monkeypatch):  # noqa: F811
    cafe = _compra_com_partes(con, MUNICIPIO, 10, "Aquisição de café torrado e moído", _parte(SEM_TIPO, 1, [pagina(1), pagina(2)], separacao="duvidosa"))
    conferir(con, cafe)
    monkeypatch.setattr(numeros_em_duvida, "MAXIMO_FORA_DOS_TRECHOS", 3)
    fora = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído")["numeros_em_duvida_fora_dos_trechos"]
    assert fora["total"] == 4 and [len(p["numeros"]) for p in fora["paginas"]] == [2, 1]


def test_a_busca_da_tela_devolve_todos_os_sinais_do_documento_com_o_trecho(con, usuario):  # noqa: F811
    cafe = _compra_com_partes(con, MUNICIPIO, 10, "Aquisição de café torrado e moído", _parte(SEM_TIPO, 1, [pagina(1), pagina(2), pagina(3)], separacao="duvidosa"))
    gravados = conferir(con, cafe)
    [item] = next(g for g in busca_do_piloto.buscar(con, usuario, "torrado")["grupos"] if g["tipo"] == "documento")["itens"]
    perto, longe = item["numeros_em_duvida"], item["numeros_em_duvida_fora_do_trecho"]
    assert {n["pagina"] for n in perto} == {1} and {n["pagina"] for n in longe} == {2, 3} and len(perto) + len(longe) == gravados == 6
    assert all((n["primeira"] or n["segunda"]) in n["trecho"] for n in perto + longe)
    assert "cafe torrado despesa codigo 24905201 do elemento" in perto[0]["trecho"]


# ---------- o CPF (sempre inventado) não sai em nenhuma das duas saídas

def _conferencia(texto: str, numeros: list[dict]) -> dict:
    return {"arquivo_sha256": "a" * 64, "paginas_conferidas": [{"pagina": 1, "inicio": 0, "fim": len(texto)}], "paginas_pendentes": [],
            "paginas_sem_conferencia": [], "numeros": [{"pagina": 1, **n} for n in numeros]}


def _digitos(valor) -> str:
    return re.sub(r"\D", "", valor or "")


@pytest.mark.parametrize("cpf", FORMAS)
def test_o_cpf_partido_pelo_corte_do_trecho_da_segunda_leitura_nao_sai(cpf):
    for longe in range(60):
        for segunda in (f"CPF {cpf}" + " " * (longe > 0) + "x" * longe + " termo 132/2026 fim", "termo 132/2026 " + "x" * longe + f" {cpf} fim"):
            [achado] = [n for n in conferencia_dos_numeros.divergencias("nada", segunda) if n["segunda"] == "132/2026"]
            [n] = numeros_em_duvida.com_trecho(_conferencia("nada", [achado]), "nada")
            assert n["segunda"] == "132/2026" and "132/2026" in n["trecho"], (longe, n)
            assert _digitos(n["trecho"]) == "1322026", (longe, n)


def test_o_numero_encostado_no_do_corte_continua_no_trecho():
    ler = lambda trecho: numeros_em_duvida._trecho_guardado_sem_cpf(trecho, "2")
    assert ler("45 2 pacotes de cafe 7") == ("•• 2 pacotes de cafe •", False) and ler("2") == ("2", False)
    assert ler("item 14 com 2 pacotes") == ("item 14 com 2 pacotes", False)


@pytest.mark.parametrize("cpf", FORMAS)
@pytest.mark.parametrize("numero", ["9", "09", "123", "456", "789", "3", "1"])
def test_o_numero_igual_a_um_pedaco_do_cpf_na_borda_da_pagina_nao_o_mostra(cpf, numero):
    for longe in range(60):
        for segunda in (f"Joana CPF {cpf} " + "x" * longe + f" {numero}", f"{numero} " + "x" * longe + f" CPF {cpf} Joana"):
            for achado in conferencia_dos_numeros.divergencias("nada", segunda):
                [n] = numeros_em_duvida.com_trecho(_conferencia("nada", [achado]), "nada")
                if n["segunda"] == numero:      # à vista só o próprio número, no lugar dele ou no pedaço igual a ele
                    assert set(re.findall(r"\d+", n["trecho"])) <= {numero}, (longe, n)


@pytest.mark.parametrize("primeira, resto, segunda", [("123.456.78", " - 09", "123.456.789"), ("23.456.789", "-09", "123.456.789"),
                                                      ("123.456.78", " 09", "123.456.789"), ("456.780", " 09", "456.789")])
def test_o_cpf_que_se_deduz_das_duas_leituras_nao_sai(primeira, resto, segunda):
    texto = "Joana, CPF " + ("123." if segunda == "456.789" else "") + primeira + resto + ", assina"
    i, j = texto.index(primeira), texto.index("09")
    lidos = numeros_em_duvida.com_trecho(_conferencia(texto, [
        {"primeira": primeira, "segunda": segunda, "inicio": i, "fim": i + len(primeira), "trecho": None},
        {"primeira": "09", "segunda": None, "inicio": j, "fim": j + 2, "trecho": None}]), texto)
    assert [(n["primeira"], n["segunda"]) for n in lidos] == [(OCULTO, OCULTO), (OCULTO, None)]
    assert all(_digitos(n["trecho"]) == "" and "Joana" in n["trecho"] for n in lidos)


def test_o_valor_em_reais_lido_diferente_continua_a_vista():
    texto = "valor de R$ 529.982.24 em 25 parcelas"
    [n] = numeros_em_duvida.com_trecho(_conferencia(texto, [
        {"primeira": "529.982.24", "segunda": "529.982,24", "inicio": 12, "fim": 22, "trecho": None}]), texto)
    assert (n["primeira"], n["segunda"], n["trecho"]) == ("529.982.24", "529.982,24", texto)


@pytest.mark.parametrize("cpf", FORMAS)
def test_as_leituras_que_sao_cpf_ou_parte_dele_somem(cpf):
    so_digitos = _digitos(cpf)
    errado = so_digitos[:4] + str((int(so_digitos[4]) + 1) % 10) + so_digitos[5:]      # a outra leitura errou um algarismo
    for texto, primeira, segunda in ((f"Joana, CPF {cpf}, assina", re.search(r"\d[\d.\-/]*", cpf).group(), "7"),
                                     (f"Joana, CPF {errado}, assina", errado, cpf)):
        i = texto.index(primeira)
        [n] = numeros_em_duvida.com_trecho(_conferencia(texto, [
            {"primeira": primeira, "segunda": segunda, "inicio": i, "fim": i + len(primeira), "trecho": None}]), texto)
        assert (n["primeira"], n["segunda"]) == (OCULTO, OCULTO) and _digitos(n["trecho"]) == "" and "Joana" in n["trecho"]
    for so_da_segunda in conferencia_dos_numeros.divergencias("nada", f"Joana, CPF {cpf}, assina"):
        [n] = numeros_em_duvida.com_trecho(_conferencia("nada", [so_da_segunda]), "nada")
        assert n["primeira"] is None and n["segunda"] == OCULTO and _digitos(n["trecho"]) == ""


@pytest.mark.parametrize("cpf", FORMAS)
def test_a_base_do_redator_e_a_busca_da_tela_nao_devolvem_o_cpf(con, usuario, cpf):  # noqa: F811
    texto = _texto(1, com=f"compra de cafe torrado e moido para as escolas codigo 24905201 de Joana CPF {cpf} que assina o termo da compra de cafe")
    chave = _compra_com_partes(con, MUNICIPIO, 10, "Aquisição de café torrado e moído", _parte(SEM_TIPO, 1, [texto], separacao="duvidosa"))
    i = texto.index("24905201")
    conferencia = _conferencia(texto, [{"primeira": "24905201", "segunda": "44905201", "inicio": i, "fim": i + 8, "trecho": None},
                                       *conferencia_dos_numeros.divergencias("nada", f"termo 132/2026 CPF {cpf} fim")])
    numeros_em_duvida.conferir_o_formato(conferencia, texto)
    with db.escrever(con):
        con.execute("UPDATE texto_do_documento_da_compra SET conferencia_dos_numeros = %s WHERE chave_compra = %s", (Jsonb(conferencia), chave))
    base = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído")["numeros_em_duvida_fora_dos_trechos"]
    [item] = next(g for g in busca_do_piloto.buscar(con, usuario, "torrado")["grupos"] if g["tipo"] == "documento")["itens"]
    assert base["total"] == len(conferencia["numeros"]) == len(item["numeros_em_duvida"])
    for saida in (base["paginas"][0]["numeros"], item["numeros_em_duvida"]):
        assert "••" in json.dumps(saida, ensure_ascii=False) and {"44905201", "132/2026"} <= {n["segunda"] for n in saida}
        for n in saida:
            for valor in (n["primeira"], n["segunda"], n["trecho"]):
                assert _digitos(valor) in ("", "24905201", "44905201", "1322026"), n
