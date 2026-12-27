"""Divide a suíte em Python em pedaços de tempo parecido (ci.yml, trabalho test) e confere a soma deles no trabalho final.

Cada arquivo de teste vai inteiro para um pedaço, porque os testes de um arquivo rodam no mesmo trabalhador. Os testes com a
marca em_serie não se dividem: rodam inteiros no pedaço 1. Cada pedaço grava em pedaco_da_suite.json quantos testes a suíte tem,
quantos ele rodou e os segundos de cada arquivo. O trabalho final reprova quando falta pedaço ou a soma não é a suíte inteira.
No pytest: -p scripts.pedacos_da_suite --pedaco-da-suite 2/4. No trabalho final: python scripts/pedacos_da_suite.py <pasta> 3.11 3.13
"""
import collections
import json
import pathlib
import sys

PEDACOS = 4
# segundos de cada arquivo demorado no GitHub (o trabalho final escreve a lista de novo a cada rodada). Os outros contam por teste
SEGUNDOS = {"tests/test_campos_limpos.py": 115, "tests/test_ligacao_do_plano.py": 110}
POR_TESTE = 0.3
EM_SERIE = 160   # os testes em série levam perto de 40 segundos no pedaço 1, com os 4 trabalhadores parados
rodou = collections.Counter()   # segundos por arquivo, no processo que comanda os trabalhadores
conta = {"todos": 0, "rodados": 0}


def divide(testes_por_arquivo, partes=PEDACOS):
    """O pedaço de cada arquivo. Do mais demorado ao mais rápido, cada um vai para o pedaço mais leve até ali."""
    peso = {a: SEGUNDOS.get(a, n * POR_TESTE) for a, n in testes_por_arquivo.items()}
    soma, onde = [EM_SERIE] + [0] * (partes - 1), {}
    for a in sorted(peso, key=lambda a: (-peso[a], a)):
        onde[a] = soma.index(min(soma))
        soma[onde[a]] += peso[a]
    return onde


def confere(pasta, versoes):
    """Por que a soma dos pedaços não é a suíte inteira. Lista vazia quando é."""
    erros = []
    for v in versoes:
        partes = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(pathlib.Path(pasta).glob(f"suite-{v}-*.json"))]
        todos, soma = {p["todos"] for p in partes}, sum(p["rodados"] for p in partes)
        if len(partes) != PEDACOS or todos != {soma}:
            erros.append(f"Python {v}: {len(partes)} pedaços de {PEDACOS}, {soma} testes rodados, e a suíte tem {sorted(todos)}")
        for n, p in enumerate(partes, 1):
            print(f"Python {v}, pedaço {n}: {p['rodados']} testes, {sum(p['segundos'].values()):.0f} segundos somados")
        print({a: round(s) for p in partes for a, s in p["segundos"].items() if s >= 20})
    return erros


def pytest_addoption(parser):
    parser.addoption("--pedaco-da-suite", default="1/1")


def pytest_collection_modifyitems(config, items):
    qual, de = map(int, config.getoption("--pedaco-da-suite").split("/"))
    arquivo = {i: i.nodeid.split("::")[0] for i in items if not i.get_closest_marker("em_serie")}
    testes = collections.Counter(arquivo.values())
    onde = divide(testes, de)
    config.hook.pytest_deselected(items=[i for i in items if i not in arquivo or onde[arquivo[i]] != qual - 1])
    items[:] = [i for i in items if i in arquivo and onde[arquivo[i]] == qual - 1]
    items.sort(key=lambda i: -SEGUNDOS.get(arquivo[i], 0))   # o arquivo demorado começa antes, para não acabar sozinho
    if hasattr(config, "workeroutput"):
        config.workeroutput["todos"] = len(arquivo)


pytest_collection_modifyitems.pytest_impl = {"tryfirst": True}   # antes do -m do pytest e do conftest.py


def pytest_testnodedown(node, error):
    conta["todos"] = max(conta["todos"], getattr(node, "workeroutput", {}).get("todos", 0))


def pytest_runtest_logreport(report):
    rodou[report.nodeid.split("::")[0]] += report.duration
    conta["rodados"] += report.when == "setup"   # todo teste passa pelo preparo, também o pulado


def pytest_sessionfinish(session):
    if not hasattr(session.config, "workerinput"):
        pathlib.Path("pedaco_da_suite.json").write_text(json.dumps({**conta, "segundos": rodou}), encoding="utf-8")


if __name__ == "__main__":
    erros = confere(sys.argv[1], sys.argv[2:])
    print("\n".join(erros) or "a soma dos pedaços é a suíte inteira")
    sys.exit(bool(erros))
