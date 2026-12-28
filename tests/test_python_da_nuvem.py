"""O código roda na versão do Python da nuvem, e os testes também (25/12/2026).

Caso de origem: a releitura das 6h às 11h (carga_mapa/laco.py, ler_passada) subiu às 02:02 de 25/12/2026 e morreu em toda chamada com
NameError. A nuvem roda Python 3.13, e os testes rodavam no 3.11. Do 3.12 em diante a compreensão de lista, conjunto e dicionário roda
dentro da função que a contém. Quando a variável dela tem o nome de uma variável de fora que a função usa, a de fora se perde.

Entrada: todo arquivo .py do repositório, o Terraform, os Dockerfiles e a CI.
O que acontece: cada arquivo é lido pela gramática do Python (ast), e não por busca de texto. Em cada função, o nome que ela pega de uma
função de fora não pode ser variável de uma compreensão dela. E a versão da nuvem é a mesma em todo lugar, e a CI roda nela.
Saída: os arquivos e as linhas com o padrão, e o lugar que ficou em outra versão."""
from __future__ import annotations

import ast
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FORA = {".git", ".terraform", "node_modules", ".venv", "venv"}
FUNCOES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
LISTAS = (ast.ListComp, ast.SetComp, ast.DictComp)


def _proprio(no):
    """Os nós do escopo, sem descer em outra função."""
    for filho in ast.iter_child_nodes(no):
        yield filho
        if not isinstance(filho, FUNCOES + (ast.ClassDef,)):
            yield from _proprio(filho)


def _nomes(no):
    """Os nomes que aparecem em qualquer lugar de um nó."""
    return {n.id for n in ast.walk(no) if isinstance(n, ast.Name)}


def _liga(funcao):
    """Os nomes que a própria função cria: os argumentos e o que ela atribui, sem as variáveis das compreensões."""
    a = funcao.args
    args = {x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg] if x}
    de_compreensao = {id(n) for c in _proprio(funcao) if isinstance(c, LISTAS + (ast.GeneratorExp,)) for g in c.generators for n in ast.walk(g.target)}
    return args | {n.id for n in _proprio(funcao) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and id(n) not in de_compreensao}


def variaveis_que_se_perdem(texto: str) -> list[tuple[int, str]]:
    """(linha, variável) de cada compreensão que usa o nome de uma variável que a função pega de uma função de fora. A conta é feita aqui, e
    não pela tabela de símbolos do Python, porque do 3.12 em diante ela já junta a compreensão à função."""
    achados = []

    def anda(no, de_cima):
        for filho in ast.iter_child_nodes(no):
            if not isinstance(filho, FUNCOES):
                anda(filho, de_cima)
                continue
            minhas = _liga(filho)
            for c in [n for n in _proprio(filho) if isinstance(n, LISTAS)]:
                alvos = set().union(*(_nomes(g.target) for g in c.generators))
                ignora = {id(n) for o in ast.walk(filho) if isinstance(o, LISTAS + (ast.GeneratorExp,))
                          for n in ast.walk(o) if isinstance(n, ast.Name) and n.id in set().union(*(_nomes(g.target) for g in o.generators))}
                usados = {n.id for n in ast.walk(filho) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and id(n) not in ignora}
                achados.extend((c.lineno, v) for v in alvos.intersection(usados, de_cima).difference(minhas))
            anda(filho, de_cima | minhas)

    anda(ast.parse(texto), set())
    return sorted(set(achados))


def _arquivos() -> list[Path]:
    return sorted(p for p in RAIZ.rglob("*.py") if not FORA.intersection(p.relative_to(RAIZ).parts))


def test_nenhuma_compreensao_apaga_a_variavel_de_fora():
    achados = [f"{p.relative_to(RAIZ)}:{linha} ({variavel})" for p in _arquivos()
               for linha, variavel in variaveis_que_se_perdem(p.read_text(encoding="utf-8"))]
    assert achados == [], "do Python 3.12 em diante estas compreensões apagam a variável de fora da função. Troque o nome da variável delas"


def test_o_leitor_do_padrao_acha_o_caso_da_releitura_e_deixa_os_vizinhos():
    ruim = ("def passada(rota):\n    campo = rota\n    def junta(itens):\n        vistas = set(marca(i, campo) for i in itens)\n"
            "        return vistas, {campo: 1 for campo in itens}\n    return junta\n")
    assert variaveis_que_se_perdem(ruim) == [(5, "campo")]
    assert variaveis_que_se_perdem(ruim.replace("{campo: 1 for campo in itens}", "{nome: 1 for nome in itens}")) == []
    sem_fora = "def soma(itens):\n    campo = 1\n    return campo, [campo for campo in itens]\n"  # a variável é da própria função
    assert variaveis_que_se_perdem(sem_fora) == []


def test_a_nuvem_inteira_e_a_ci_rodam_a_mesma_versao_do_python():
    versoes = {f"{p.relative_to(RAIZ)}": set(re.findall(r'runtime\s*=\s*"python(3\.\d+)"', p.read_text(encoding="utf-8")))
               for p in RAIZ.rglob("*.tf") if not FORA.intersection(p.relative_to(RAIZ).parts)}
    versoes.update({f"{p.relative_to(RAIZ)}": set(re.findall(r"^FROM\s+\S*python:(3\.\d+)", p.read_text(encoding="utf-8"), re.M))
                    for p in RAIZ.rglob("Dockerfile*") if p.is_file() and not FORA.intersection(p.relative_to(RAIZ).parts)})
    da_nuvem = set().union(*versoes.values())
    assert len(da_nuvem) == 1, {onde: v for onde, v in versoes.items() if v}
    ci = (RAIZ / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    # a suíte inteira roda no Python do Mac e no da nuvem, e só o rascunho roda apenas no da nuvem
    da = da_nuvem.pop()
    assert f"""fromJSON(github.event.pull_request.draft && '["{da}"]' || '["3.11", "{da}"]')""" in ci
    assert "continue-on-error" not in ci
    assert "types: [opened, synchronize, reopened, ready_for_review]" in ci  # ficar pronto dispara a rodada inteira
    # a proteção da linha principal exige este nome, o rascunho não o usa, e fora dele o verde pede a suíte e o navegador
    ultimo = ci[ci.index("\n  as-duas-versoes:"):]
    assert "|| 'pytest (Python 3.11, cobertura mínima 60%)' }}" in ultimo and "needs: [test, navegador]\n    if: always()" in ultimo
    assert 'test "$SUITE" = success\n' in ultimo and 'then test "$NAVEGADOR" = success; fi' in ultimo
