"""O código roda na versão do Python da nuvem, e os testes também (25/12/2026).

Caso de origem: a releitura das 6h às 11h (carga_mapa/laco.py, ler_passada) subiu às 02:02 de 25/12/2026 e morreu em toda chamada com
NameError. A nuvem roda Python 3.13, e os testes rodavam no 3.11. Do 3.12 em diante a compreensão de lista, conjunto e dicionário roda
dentro da função que a contém. Quando a variável dela tem o nome de uma variável de fora que a função usa, a de fora se perde.

Entrada: todo arquivo .py do repositório, o Terraform, os Dockerfiles e a CI.
O que acontece: cada arquivo é lido pela gramática do Python (ast e symtable), e não por busca de texto. Em cada função, os nomes que vêm de
fora dela não podem ser variável de uma compreensão dela. E a versão da nuvem é a mesma em todo lugar, com a suíte inteira nela na CI.
Saída: os arquivos e as linhas com o padrão, e o lugar que ficou em outra versão."""
from __future__ import annotations

import ast
import re
import symtable
from collections.abc import Iterator
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FORA = {".git", ".terraform", "node_modules", ".venv", "venv"}


def _tabelas(tabela: symtable.SymbolTable) -> Iterator[symtable.SymbolTable]:
    for filha in tabela.get_children():
        if filha.get_type() == "function":
            yield filha
        yield from _tabelas(filha)


def _nomes_de_fora(texto: str, nome: str) -> dict[tuple[str, int], set[str]]:
    """{(função, linha): os nomes que ela usa e que vêm da função de fora}. O def, o lambda e a compreensão entram, cada um com a linha dele."""
    achados: dict[tuple[str, int], set[str]] = {}
    for tabela in _tabelas(symtable.symtable(texto, nome, "exec")):
        livres = {simbolo.get_name() for simbolo in tabela.get_symbols() if simbolo.is_free()}
        achados.setdefault((tabela.get_name(), tabela.get_lineno()), set()).update(livres)
    return achados


def _compreensoes_da_funcao(funcao: ast.AST) -> Iterator[ast.expr]:
    """As compreensões que rodam dentro da função, sem as das funções, dos lambdas e dos geradores que ela contém."""
    pilha = list(ast.iter_child_nodes(funcao))
    while pilha:
        no = pilha.pop()
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.GeneratorExp)):
            continue
        if isinstance(no, (ast.ListComp, ast.SetComp, ast.DictComp)):
            yield no
        pilha.extend(ast.iter_child_nodes(no))


def variaveis_que_se_perdem(texto: str, nome: str = "<texto>") -> list[tuple[int, str]]:
    """(linha, variável) de cada compreensão que usa o nome de uma variável de fora da função."""
    de_fora, achados = _nomes_de_fora(texto, nome), []
    for funcao in ast.walk(ast.parse(texto)):
        if not isinstance(funcao, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        chama = "lambda" if isinstance(funcao, ast.Lambda) else funcao.name
        linhas = {funcao.lineno, *(d.lineno for d in getattr(funcao, "decorator_list", []))}  # a tabela guarda a linha do primeiro decorador
        livres = set().union(*(de_fora.get((chama, linha), set()) for linha in linhas))
        for compreensao in _compreensoes_da_funcao(funcao):
            alvos = {n.id for gerador in compreensao.generators for n in ast.walk(gerador.target) if isinstance(n, ast.Name)}
            achados += [(compreensao.lineno, alvo) for alvo in sorted(alvos.intersection(livres))]
    return sorted(set(achados))


def _arquivos() -> list[Path]:
    return sorted(p for p in RAIZ.rglob("*.py") if not FORA.intersection(p.relative_to(RAIZ).parts))


def test_nenhuma_compreensao_apaga_a_variavel_de_fora():
    achados = [f"{p.relative_to(RAIZ)}:{linha} ({variavel})" for p in _arquivos()
               for linha, variavel in variaveis_que_se_perdem(p.read_text(encoding="utf-8"), str(p))]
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
    assert f'python: ["3.11", "{da_nuvem.pop()}"]' in ci  # a suíte inteira roda no Python do Mac e no da nuvem
