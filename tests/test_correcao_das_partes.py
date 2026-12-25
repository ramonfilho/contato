"""A separação de um documento da compra com a correção conferida a olho (contato/correcao_das_partes.py), e a própria lista de correções.

Nenhum teste abre a internet ou o banco. A lista de verdade é conferida pela forma: as páginas fecham do começo ao fim e a versão da regra acompanha a lista. Se ela acerta os
documentos de verdade, quem diz é scripts/gabarito_da_separacao.py, que precisa da base."""
from __future__ import annotations

import hashlib
import re

import pytest

from contato import correcao_das_partes as c
from contato import depois_do_texto_novo, partes_no_banco
from contato import partes_do_documento_da_compra as p
from tests import documentos_de_mentira as d

CHAVE = "11222333000181-1-000001/2026"
# O orçamento de um fornecedor grudado no fim do estudo, sem título, e o termo quase no pé da página dele: a regra deixa o orçamento com o termo.
ORCAMENTO = f"{d.CAB}\nItem 1, caneca de louça, a quatro reais\n{d.enche(9)}"
ARQUIVO = d.arquivo(d.edital(), d.estudo(fim=f"{d.ASSINADO}\n{d.termo(None)[0].removeprefix(d.CAB).strip()}"), d.termo(None)[1:], [ORCAMENTO])
SEPARADO = [{"tipo": p.EDITAL, "de": 1, "ate": 3, "titulo": "PREGÃO ELETRÔNICO NÚMERO 008/2026"}, {"tipo": p.ESTUDO_TECNICO, "de": 4, "ate": 8, "titulo": "ESTUDO TÉCNICO PRELIMINAR"},
            {"tipo": p.TERMO_DE_REFERENCIA, "de": 8, "ate": 11, "titulo": "1. OBJETO", "comeca_em": "1. OBJETO O objeto deste Termo"},
            {"tipo": p.NAO_IDENTIFICADA, "de": 12, "ate": 12, "titulo": None, "duvida": "é o orçamento de um fornecedor"}]
# A lista vale para o arquivo que foi conferido, e o banco só separa de novo quando o número da regra sobe. Lista mudada depois de publicada: suba VERSAO_DA_REGRA e ponha o md5 aqui.
MD5_DA_LISTA_EM_CADA_VERSAO = {"4": "38c5467f8b6f599389a7eb7ce879e408"}


def _resumo(partes):
    return [(x.tipo, x.pagina_inicial, x.pagina_final) for x in partes]


@pytest.fixture
def lista(monkeypatch):
    def pondo(partes, texto=ARQUIVO):
        monkeypatch.setattr(c, "_lista", lambda: {(CHAVE, 1): {"compra": CHAVE, "documento": 1, "impressao": c.impressao_do_texto(texto), "motivo": "caso inventado", "partes": partes}})
    return pondo


def test_o_documento_da_lista_sai_com_as_paginas_conferidas_e_a_pagina_dividida_no_lugar_certo(lista):
    assert _resumo(p.separar_em_partes(ARQUIVO))[-1] == (p.TERMO_DE_REFERENCIA, 8, 12)   # sem a correção o termo leva o orçamento
    lista(SEPARADO)
    partes = c.separar_documento(CHAVE, 1, ARQUIVO)
    assert _resumo(partes) == [(x["tipo"], x["de"], x["ate"]) for x in SEPARADO] and [x.titulo for x in partes] == [x["titulo"] for x in SEPARADO]
    assert [(x.separacao, x.motivo) for x in partes] == [(p.SEGURA, None)] * 3 + [(p.DUVIDOSA, "é o orçamento de um fornecedor")]
    estudo, termo = (p.texto_da_parte(ARQUIVO, x) for x in partes[1:3])
    assert estudo.rstrip().endswith("Matrícula 1234") and termo.startswith("1. OBJETO\nO objeto deste Termo")   # a frase acha o lugar com a linha quebrada no meio dela
    assert "\f".join([p.texto_da_parte(ARQUIVO, partes[0]), estudo + termo, p.texto_da_parte(ARQUIVO, partes[3])]) == ARQUIVO   # nenhuma letra some nem se repete


def test_outro_documento_outra_compra_e_texto_cortado_seguem_a_regra(lista):
    lista(SEPARADO)
    pela_regra = p.separar_em_partes(ARQUIVO)
    assert c.separar_documento(CHAVE, 2, ARQUIVO) == c.separar_documento("11222333000181-1-000002/2026", 1, ARQUIVO) == pela_regra
    assert c.separar_documento(CHAVE, 1, ARQUIVO, cortado=True) == p.separar_em_partes(ARQUIVO, cortado=True)
    assert c.separar_documento(CHAVE, 1, "") == []


@pytest.mark.parametrize("mudado", [
    ARQUIVO + "\f" + d.declaracao()[0], ARQUIVO.replace("caneca de louça, a quatro reais", "copo de vidro, a dois reais"), ARQUIVO.replace("prateleiras", "estantes")],
    ids=["uma página a mais", "outro orçamento", "uma palavra trocada"])
def test_o_arquivo_que_mudou_depois_da_conferencia_segue_a_regra(lista, mudado):
    lista(SEPARADO)
    assert c.separar_documento(CHAVE, 1, mudado) == p.separar_em_partes(mudado)


def test_a_impressao_e_a_mesma_no_banco_e_na_copia_com_o_cpf_coberto(lista):
    com_cpf, coberto = ARQUIVO.replace("Matrícula 1234", "CPF " + "-".join(("123.456.789", "09"))), ARQUIVO.replace("Matrícula 1234", "CPF ••••••••••••••")
    assert c.impressao_do_texto(com_cpf) == c.impressao_do_texto(coberto) != c.impressao_do_texto(ARQUIVO)
    lista(SEPARADO, coberto)
    assert [_resumo(c.separar_documento(CHAVE, 1, texto)) for texto in (com_cpf, coberto)] == [[(x["tipo"], x["de"], x["ate"]) for x in SEPARADO]] * 2


def test_a_correcao_que_nao_cabe_no_arquivo_nao_vale(lista):
    for partes in ([*SEPARADO[:3], {**SEPARADO[3], "de": 13, "ate": 13}], [*SEPARADO[:2], {**SEPARADO[2], "comeca_em": "frase que não existe"}, SEPARADO[3]],
                   [*SEPARADO[:2], {**SEPARADO[2], "comeca_em": "o quadro mostra"}, SEPARADO[3]]):      # página de fora, sem a frase, e a frase mais de uma vez
        lista(partes)
        assert c.separar_documento(CHAVE, 1, ARQUIVO) == p.separar_em_partes(ARQUIVO)


def test_o_arquivo_de_outra_compra_nao_tem_parte_segura():
    texto = d.arquivo(d.edital(), d.termo())
    assert c.separar_documento(CHAVE, 1, texto, objeto=d.OBJETO) == c.separar_documento(CHAVE, 1, texto) == p.separar_em_partes(texto)
    partes = c.separar_documento(CHAVE, 1, texto, objeto="Serviços de dedetização e desratização das unidades de saúde")
    assert _resumo(partes) == _resumo(p.separar_em_partes(texto)) and {x.separacao for x in partes} == {p.DUVIDOSA}


def test_a_leitura_diaria_manda_ao_banco_a_separacao_corrigida(lista):
    lista(SEPARADO)
    pedidos = []
    depois_do_texto_novo.separar_em_partes(lambda op, corpo: pedidos.append((op, corpo)), CHAVE, 1, ARQUIVO)
    (op, corpo), = pedidos
    documento, = corpo["documentos"]
    assert op == depois_do_texto_novo.OP_GRAVAR_PARTES and documento["versao_da_regra"] == p.VERSAO_DA_REGRA
    assert [(x["tipo"], x["pagina_inicial"], x["pagina_final"]) for x in documento["partes"]] == [(x["tipo"], x["de"], x["ate"]) for x in SEPARADO]
    assert documento["partes"][2]["texto"].startswith("1. OBJETO\nO objeto deste Termo")


def test_a_lista_de_verdade_fecha_as_paginas_do_comeco_ao_fim_de_cada_documento():
    lista = c._lista()
    assert lista
    for (compra, documento), doc in lista.items():
        onde = f"{compra} documento {documento}"
        assert re.fullmatch(r"\d{14}-1-\d{6}/\d{4}", compra) and documento >= 1 and 0 < len(doc["motivo"]) <= partes_no_banco.MAXIMO_DO_MOTIVO, onde
        assert set(doc) == {"compra", "documento", "impressao", "motivo", "partes"} and re.fullmatch(r"[0-9a-f]{32}", doc["impressao"]), onde
        anterior = 0
        for x in doc["partes"]:
            assert {"tipo", "de", "ate", "titulo"} <= set(x) <= {"tipo", "de", "ate", "titulo", "comeca_em", "duvida"} and x["tipo"] in p.TIPOS, onde
            assert x["de"] <= x["ate"] and x["de"] == (anterior if "comeca_em" in x else anterior + 1), f"{onde}: {x}"   # sem página de fora nem em duas partes
            assert len(x.get("duvida", "x")) <= partes_no_banco.MAXIMO_DO_MOTIVO and len(x["titulo"] or "") <= partes_no_banco.MAXIMO_DO_TITULO, onde
            assert (x["tipo"] == p.NAO_IDENTIFICADA) <= ("duvida" in x), onde
            anterior = x["ate"]


def test_a_compra_de_outro_orgao_manda_a_fracao_dela():
    texto, objeto = d.arquivo(d.edital(), d.termo()), d.OBJETO_QUASE_DE_OUTRA_COMPRA
    assert {x.separacao for x in c.separar_documento(CHAVE, 1, texto, objeto=objeto)} == {p.DUVIDOSA}
    assert {x.separacao for x in c.separar_documento(CHAVE, 1, texto, objeto=objeto, fracao=p.FRACAO_DO_OBJETO_DE_FORA)} == {p.SEGURA}


def test_a_lista_mudada_pede_versao_nova_da_regra():
    assert hashlib.md5(c.ARQUIVO.read_bytes()).hexdigest() == MD5_DA_LISTA_EM_CADA_VERSAO.get(p.VERSAO_DA_REGRA), \
        "a lista de correções mudou: suba VERSAO_DA_REGRA, para o banco separar de novo os documentos dela, e ponha o md5 novo em MD5_DA_LISTA_EM_CADA_VERSAO"
