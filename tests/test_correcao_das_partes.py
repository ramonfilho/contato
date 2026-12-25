"""A separação de um documento da compra com a correção conferida a olho (contato/correcao_das_partes.py), e a própria lista de correções.

Nenhum teste abre a internet ou o banco. A lista de verdade é conferida pela forma: as páginas fecham do começo ao fim e a versão da regra acompanha a lista."""
from __future__ import annotations

import hashlib
import re

import pytest

from contato import correcao_das_partes as c
from contato import depois_do_texto_novo, partes_no_banco
from contato import partes_do_documento_da_compra as p
from tests.test_partes_do_documento_da_compra import (
    CAB,
    DO_ESTUDO,
    DO_TERMO,
    _edital,
    _enche,
    _pagina,
    _resumo,
    _texto,
)

CHAVE = "11222333000181-1-000001/2026"
# O termo sem título depois do estudo, com o orçamento de um fornecedor no fim: a regra deixa tudo dentro do estudo.
ARQUIVO = _texto(_edital("EDITAL 1/2026"), _pagina("ANEXO I – ESTUDO TÉCNICO PRELIMINAR", DO_ESTUDO), f"{CAB}\n{_enche()}\nData: 10/10/2026\n{DO_TERMO}\n{_enche()}", _pagina("ORÇAMENTO DE VENDA"))
SEPARADO = [{"tipo": p.EDITAL, "de": 1, "ate": 1, "titulo": "EDITAL 1/2026"}, {"tipo": p.ESTUDO_TECNICO, "de": 2, "ate": 3, "titulo": "ANEXO I – ESTUDO TÉCNICO PRELIMINAR"},
            {"tipo": p.TERMO_DE_REFERENCIA, "de": 3, "ate": 3, "titulo": "1. OBJETO", "comeca_em": "1. OBJETO Aquisição de canecas"},
            {"tipo": p.NAO_IDENTIFICADA, "de": 4, "ate": 4, "titulo": None, "duvida": "é o orçamento de um fornecedor"}]
# A lista vale para o arquivo que foi conferido, e o banco só separa de novo quando o número da regra sobe. Lista mudada: suba VERSAO_DA_REGRA e ponha o md5 aqui.
MD5_DA_LISTA_EM_CADA_VERSAO = {"4": "cd60836a922ee6186a78c7066c3d083e"}


@pytest.fixture
def lista(monkeypatch):
    def pondo(**campos):
        monkeypatch.setattr(c, "_lista", lambda: {(CHAVE, 1): {"compra": CHAVE, "documento": 1, "paginas": 4, "motivo": "caso inventado", **campos}})
    return pondo


def test_o_documento_da_lista_sai_com_as_paginas_conferidas_e_a_pagina_dividida_no_lugar_certo(lista):
    assert p.TERMO_DE_REFERENCIA not in [x.tipo for x in p.separar_em_partes(ARQUIVO)]   # sem a correção o termo não aparece
    lista(partes=SEPARADO)
    partes = c.separar_documento(CHAVE, 1, ARQUIVO)
    assert _resumo(partes) == [(x["tipo"], x["de"], x["ate"]) for x in SEPARADO] and [x.titulo for x in partes] == [x["titulo"] for x in SEPARADO]
    assert [(x.separacao, x.motivo) for x in partes] == [(p.SEGURA, None)] * 3 + [(p.DUVIDOSA, "é o orçamento de um fornecedor")]
    estudo, termo = (p.texto_da_parte(ARQUIVO, x) for x in partes[1:3])
    assert estudo.rstrip().endswith("Data: 10/10/2026") and termo.startswith("1. OBJETO\nAquisição de canecas")   # a frase acha o lugar com a linha quebrada no meio dela
    assert "\f".join([p.texto_da_parte(ARQUIVO, partes[0]), estudo + termo, p.texto_da_parte(ARQUIVO, partes[3])]) == ARQUIVO   # nenhuma letra some nem se repete


def test_outro_documento_outra_compra_e_texto_cortado_seguem_a_regra(lista):
    lista(partes=SEPARADO)
    pela_regra = p.separar_em_partes(ARQUIVO)
    assert c.separar_documento(CHAVE, 2, ARQUIVO) == c.separar_documento("11222333000181-1-000002/2026", 1, ARQUIVO) == pela_regra
    assert c.separar_documento(CHAVE, 1, ARQUIVO, cortado=True) == p.separar_em_partes(ARQUIVO, cortado=True)
    assert c.separar_documento(CHAVE, 1, "") == []


@pytest.mark.parametrize("mudado", [
    ARQUIVO + "\f" + _pagina("UMA PÁGINA A MAIS"), ARQUIVO.replace("Aquisição de canecas", "Aquisição de copos"),
    ARQUIVO.replace("\n1. OBJETO", "\n1. OBJETO\nAquisição de canecas\n1. OBJETO")], ids=["outro número de páginas", "sem a frase", "a frase duas vezes"])
def test_o_arquivo_que_mudou_depois_da_conferencia_segue_a_regra(lista, mudado):
    lista(partes=SEPARADO)
    assert c.separar_documento(CHAVE, 1, mudado) == p.separar_em_partes(mudado)


def test_o_arquivo_de_outra_compra_nao_tem_parte_segura(lista):
    certo = _texto(_edital("EDITAL 1/2026"), _pagina("ANEXO I – TERMO DE REFERÊNCIA", DO_TERMO), _pagina("10. ENTREGA"), _pagina("ANEXO II – MODELO DE PROPOSTA COMERCIAL"))
    lista(outro_objeto="Aquisição de canecas", motivo="o texto é de outro objeto")
    partes = c.separar_documento(CHAVE, 1, certo)
    assert _resumo(partes) == _resumo(p.separar_em_partes(certo)) and {(x.separacao, x.motivo) for x in partes} == {(p.DUVIDOSA, "o texto é de outro objeto")}
    trocado = certo.replace("canecas", "copos")   # o órgão pôs o arquivo certo no lugar
    assert {x.separacao for x in c.separar_documento(CHAVE, 1, trocado)} == {p.SEGURA}


def test_a_leitura_diaria_manda_ao_banco_a_separacao_corrigida(lista):
    lista(partes=SEPARADO)
    pedidos = []
    depois_do_texto_novo.separar_em_partes(lambda op, corpo: pedidos.append((op, corpo)), CHAVE, 1, ARQUIVO)
    (op, corpo), = pedidos
    documento, = corpo["documentos"]
    assert op == depois_do_texto_novo.OP_GRAVAR_PARTES and documento["versao_da_regra"] == p.VERSAO_DA_REGRA
    assert [(x["tipo"], x["pagina_inicial"], x["pagina_final"]) for x in documento["partes"]] == [(x["tipo"], x["de"], x["ate"]) for x in SEPARADO]
    assert documento["partes"][2]["texto"].startswith("1. OBJETO\nAquisição de canecas")


def test_a_lista_de_verdade_fecha_as_paginas_do_comeco_ao_fim_de_cada_documento():
    lista = c._lista()
    assert len(lista) >= 25
    for (compra, documento), d in lista.items():
        onde = f"{compra} documento {documento}"
        assert re.fullmatch(r"\d{14}-1-\d{6}/\d{4}", compra) and documento >= 1 and 0 < len(d["motivo"]) <= partes_no_banco.MAXIMO_DO_MOTIVO, onde
        assert set(d) - {"partes", "outro_objeto"} == {"compra", "documento", "paginas", "motivo"} and ("partes" in d) != ("outro_objeto" in d), onde
        if "outro_objeto" in d:
            continue
        anterior = 0
        for x in d["partes"]:
            assert {"tipo", "de", "ate", "titulo"} <= set(x) <= {"tipo", "de", "ate", "titulo", "comeca_em", "duvida"} and x["tipo"] in p.TIPOS, onde
            assert x["de"] <= x["ate"] and x["de"] == (anterior if "comeca_em" in x else anterior + 1), f"{onde}: {x}"   # sem página de fora nem em duas partes
            assert len(x.get("duvida", "x")) <= partes_no_banco.MAXIMO_DO_MOTIVO and len(x["titulo"] or "") <= partes_no_banco.MAXIMO_DO_TITULO, onde
            assert (x["tipo"] == p.NAO_IDENTIFICADA) <= ("duvida" in x), onde
            anterior = x["ate"]
        assert anterior == d["paginas"], onde


def test_a_lista_mudada_pede_versao_nova_da_regra():
    assert hashlib.md5(c.ARQUIVO.read_bytes()).hexdigest() == MD5_DA_LISTA_EM_CADA_VERSAO.get(p.VERSAO_DA_REGRA), \
        "a lista de correções mudou: suba VERSAO_DA_REGRA, para o banco separar de novo os documentos dela, e ponha o md5 novo em MD5_DA_LISTA_EM_CADA_VERSAO"
