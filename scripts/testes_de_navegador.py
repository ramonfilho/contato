"""Escolhe os testes de navegador de um envio e os divide em pedaços de tempo parecido (ci.yml, trabalhos escolhe e navegador).

Rascunho: os testes das telas que o ramo mudou em relação à main, mais o caminho principal da compra (FIXO).
Ramo de lote e pedido pronto: todos. Arquivo de tela que não está em TELAS é de todas, e pede todos os testes.
Uso no GitHub: python scripts/testes_de_navegador.py rascunho|tudo. Como plugin do pytest: -p scripts.testes_de_navegador --pedaco 1/3
"""
import json
import pathlib
import re
import subprocess
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
T = "tests/test_{}_no_navegador.py".format
FIXO = T("compra") + "::test_a_compra_inteira_pelos_botoes_da_pagina[saude-material-1280]"
GERAIS = [T("telas_sem_corte"), "tests/test_prova_das_telas.py"]   # passam por todas as telas
# o que é só de uma tela, e os testes que a provam
TELAS = {
    r"contato/(tela_da_compra|tela_do_documento|tela_das_respostas|tela_dos_precos|etapas_da_compra)\.py|contato/tela_estatica/compra\.(js|css)":
        [T("compra"), T("espera"), T("perguntas"), T("quadros_em_uso"), *GERAIS],
    r"contato/(tela_compras_parecidas|compras_para_escolher|parecidas_na_busca)\.py": [T("espera"), T("compra"), *GERAIS],
    r"contato/tela_estatica/interface(-ajustes)?\.(js|css)": [T("pacote"), T("pedido"), *GERAIS],
}
PESO = {T("compra"): 45}   # segundos por teste, medidos em 27/12/2026. Os outros levam perto de 3
PEDACOS = 3


def todos():
    return sorted(str(p.relative_to(RAIZ)) for p in RAIZ.glob("tests/test_*_no_navegador.py")) + ["tests/test_prova_das_telas.py"]


def e_de_tela(arquivo):
    if arquivo.startswith("contato/tela_estatica/") or re.match(r"contato/.*tela.*\.py$", arquivo):
        return True
    p = RAIZ / arquivo
    return arquivo.startswith("contato/") and arquivo.endswith(".py") and p.exists() and bool(
        re.search(r"<(div|button|form|section|span|p)\b", p.read_text(encoding="utf-8")))


def escolhe(mudados):
    quer = {FIXO}
    for a in mudados:
        if a in ("tests/conftest.py", "tests/site_da_compra_apoio.py", "requirements.txt"):
            return todos()
        if a in todos() and (RAIZ / a).exists():
            quer.add(a)
        elif e_de_tela(a):
            donos = [t for padrao, t in TELAS.items() if re.fullmatch(padrao, a)]
            if not donos:
                return todos()
            quer.update(x for t in donos for x in t)
    return sorted(quer - {FIXO} if T("compra") in quer else quer)


def divide(nomes, partes):
    """Cada teste vai para a parte mais leve, do mais demorado ao mais rápido. Nenhum fica fora e nenhum repete."""
    soma, onde = [0] * partes, {}
    for n in sorted(nomes, key=lambda n: (-PESO.get(n.split("::")[0], 3), n)):
        i = soma.index(min(soma))
        soma[i] += PESO.get(n.split("::")[0], 3)
        onde[n] = i
    return onde


def pytest_addoption(parser):
    parser.addoption("--pedaco", default="1/1")


def pytest_collection_modifyitems(config, items):
    import pytest
    qual, de = map(int, config.getoption("--pedaco").split("/"))
    onde = divide([i.nodeid for i in items], 2 * de)   # dois trabalhadores por máquina
    fora = [i for i in items if onde[i.nodeid] // 2 != qual - 1]
    items[:] = [i for i in items if onde[i.nodeid] // 2 == qual - 1]
    for i in items:
        i.add_marker(pytest.mark.xdist_group(f"parte{onde[i.nodeid]}"))
    config.hook.pytest_deselected(items=fora)


pytest_collection_modifyitems.pytest_impl = {"tryfirst": True}   # antes do xdist, que lê o grupo na mesma hora

if __name__ == "__main__":
    mudados = subprocess.run(["git", "diff", "--name-only", "origin/main...HEAD"], cwd=RAIZ, check=True, capture_output=True, text=True).stdout.split("\n")
    testes = todos() if sys.argv[1] == "tudo" else escolhe([m for m in mudados if m])
    n = PEDACOS if testes == todos() else 1
    print("testes=" + " ".join(f"'{t}'" for t in testes))
    print("pedacos=" + json.dumps([f"{i}/{n}" for i in range(1, n + 1)]))
