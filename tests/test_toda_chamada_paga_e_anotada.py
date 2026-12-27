"""Toda chamada paga na chave da Anthropic passa por rodada.anotar_gasto_da_chave (27/12/2026). O teste lê o código: chamada nova, em arquivo novo ou num que já chama, reprova.

O caso: a classificação das decisões pagava pela chave e não anotava nada, e o aviso do crédito somaria menos do que a conta gastou."""
from __future__ import annotations

import re
from pathlib import Path

RAIZ = Path(__file__).parent.parent
CHAMA = re.compile(r"\.messages\.(?:create|stream|parse|batches)\b|[\"']x-api-key[\"']|\bchama_anthropic\(")
ANOTA = "rodada.anotar_gasto_da_chave("
# {arquivo: quantas chamadas ele tem}. A chamada nova muda a conta: confira se ela anota o gasto e só então acerte o número aqui
ANOTADAS = {"contato/juiz_da_base_de_leitura.py": 1, "contato/classificador_das_decisoes.py": 1, "contato/lambdas/redator.py": 2, "carga_mapa/leitura_do_modelo.py": 1}
SEM_ANOTAR = {   # {arquivo: (quantas, por que não anota)}
    "carga_mapa/rota_do_modelo.py": (2, "a porta da leitura dos contratos: quem anota é carga_mapa/leitura_do_modelo.py, que a chama"),
    "carga_mapa/ensaio_em_lote.py": (1, "ensaio que roda no Mac: a métrica só existe na nuvem, e o gasto dele entra em ja_gasto_usd"),
    "contato/modelo.py": (4, "outra chave, a do sistema de venda (/contato/venda/anthropic)"),
    "contato/fontes/pncp_assinatura.py": (1, "outra chave, a do sistema de venda"),
    "contato/fontes/portal_prefeitura.py": (1, "outra chave, a do sistema de venda"),
}


def test_toda_chamada_paga_e_anotada():
    achadas = {}
    for pasta in ("contato", "carga_mapa"):
        for arquivo in (RAIZ / pasta).rglob("*.py"):
            linhas = [l for l in arquivo.read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("#")]
            quantas = sum(len(CHAMA.findall(l)) for l in linhas)
            if quantas:
                achadas[str(arquivo.relative_to(RAIZ))] = quantas
    assert achadas == {**ANOTADAS, **{a: n for a, (n, _) in SEM_ANOTAR.items()}}
    for arquivo, quantas in ANOTADAS.items():
        assert (RAIZ / arquivo).read_text(encoding="utf-8").count(ANOTA) == quantas, arquivo
