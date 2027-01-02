"""Quem lê uma lista do Portal Nacional (PNCP) página por página, e como cada um sabe que leu tudo (24/12/2026).

A lista do Portal anda enquanto é lida, e uma página pode vir vazia por engano. Quem só soma páginas perde item sem erro nenhum.
Seis leitores tinham esse defeito, e cada um foi achado numa conferência diferente. Este teste lista todo arquivo do código que
pagina o Portal e diz de que jeito ele fecha a leitura. O arquivo novo que não está aqui falha, e quem o escreve escolhe:
CONTA, quando a lista precisa vir inteira (a leitura passa por laco.ler_novos com fecha, ou por laco.ler_passada), ou AMOSTRA,
quando o programa pega só as primeiras páginas e nunca diz que leu tudo."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
PASTAS = ("carga_mapa", "contato", "scripts")
# O que denuncia a leitura por página: os campos de total da resposta do Portal, no nome dele ou no de pncp.Pagina, e o tamanho
# da página no endereço.
SINAL = re.compile(r"totalPaginas|totalRegistros|paginasRestantes|tamanhoPagina|tam_pagina|\.total_paginas|\.total_registros")
CHAMA_A_CONTA = re.compile(r"\bler_novos\(|\bler_passada\(")

O_CLIENTE = "o cliente do Portal: monta o endereço e devolve uma página por vez, sem ler lista"
CONTA = "a lista inteira, pela conta de laco.ler_novos ou laco.ler_passada"
OUTRO_PORTAL = "a lista inteira dos dados abertos do Compras.gov.br, que não é o Portal Nacional: o total que o governo diz tem de ser o que chegou, e a lista que não fecha levanta erro"
AMOSTRA = "só as primeiras páginas, e o programa nunca diz que leu tudo"

QUEM_PAGINA = {
    "carga_mapa/pncp.py": O_CLIENTE,
    "carga_mapa/laco.py": CONTA,
    "carga_mapa/leitor_lento.py": CONTA,
    "contato/fontes/pncp_assinatura.py": CONTA,
    "contato/plano_anual.py": CONTA,
    "contato/copia_das_intencoes.py": OUTRO_PORTAL,
    "contato/busca_fora_de_contagem.py": AMOSTRA,
    "contato/precos/praticados.py": AMOSTRA,
}


def _codigo() -> dict[str, str]:
    return {arquivo.relative_to(RAIZ).as_posix(): arquivo.read_text(encoding="utf-8")
            for pasta in PASTAS for arquivo in sorted((RAIZ / pasta).rglob("*.py"))}


def test_todo_arquivo_que_pagina_o_portal_diz_como_sabe_que_leu_tudo():
    achados = {nome for nome, texto in _codigo().items() if SINAL.search(texto)}
    novos, sumiram = sorted(achados - set(QUEM_PAGINA)), sorted(set(QUEM_PAGINA) - achados)
    assert novos == [], (f"{novos} lê lista do Portal por página e não está em QUEM_PAGINA. Se a lista precisa vir inteira, leia por "
                         "laco.ler_novos(..., fecha=hoje), que conta os itens, e não some páginas na mão")
    assert sumiram == [], f"{sumiram} não pagina mais o Portal: tire de QUEM_PAGINA"


def test_quem_precisa_da_lista_inteira_passa_pela_conta():
    codigo = _codigo()
    for nome, jeito in QUEM_PAGINA.items():
        assert (CHAMA_A_CONTA.search(codigo[nome]) is not None) is (jeito == CONTA), f"{nome}: {jeito}"


def test_a_lista_do_compras_gov_que_nao_fecha_o_total_levanta_erro():
    from contato import copia_das_intencoes as copia
    corpo = b'{"resultado": [{"n": 1}], "totalPaginas": 1, "totalRegistros": 2}'
    with pytest.raises(copia.GovernoFora, match="disse 2 linhas, e chegaram 1"):
        copia.Portal(lambda _endereco: (200, corpo), lambda _s: None).tudo(copia.LISTA, {})


def _conferir_o_que_vai_junto(leva: set[str], onde: str) -> None:
    assert "laco" in leva, f"{onde} não leva o laco.py"
    for nome in sorted(leva):
        texto = (RAIZ / "carga_mapa" / f"{nome}.py").read_text(encoding="utf-8")
        for linha in re.findall(r"^from carga_mapa import (.+)$", texto, re.M):
            pede = {parte.split(" as ")[0].strip() for parte in linha.split("#")[0].split(",")}
            assert pede <= leva, f"{onde}: {nome}.py importa {sorted(pede - leva)}, que não vai junto"


def test_o_pacote_do_piloto_e_a_imagem_das_fontes_levam_o_laco_e_tudo_o_que_ele_importa():
    # O plano anual roda no pacote do piloto, e o leitor das assinaturas na imagem das fontes.
    script = (RAIZ / "scripts" / "aws" / "montar_pacote_lambda.sh").read_text(encoding="utf-8")
    do_piloto = set(re.findall(r'"(\w+)\.py"', re.search(r"leitores = \((.+?)\) if instancia", script).group(1)))
    de_todos = set(re.findall(r'"(\w+)\.py"', re.search(r"for nome in \((.+?), \*leitores\)", script).group(1)))
    _conferir_o_que_vai_junto(do_piloto | de_todos, "o pacote do piloto")
    receita = (RAIZ / "carga_mapa" / "Dockerfile").read_text(encoding="utf-8")
    das_fontes = set(re.findall(r"(\w+)\.py", re.search(r"^COPY (.+) /app/carga_mapa/$", receita, re.M).group(1)))
    _conferir_o_que_vai_junto(das_fontes - {"__init__"}, "a imagem das fontes")
