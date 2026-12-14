"""A imagem das funções Lambda da carga (alvo laco do carga_mapa/Dockerfile) leva todo módulo que elas importam.

O caso de 14/12/2026: a PR 121 criou o carga_mapa/ensaio_em_lote.py e a entrada da função da leitura pelo modelo passou
a importá-lo, mas o arquivo ficou fora da linha COPY do alvo laco. A suíte passou, porque no Mac a pasta inteira existe,
e na nuvem o primeiro pedido do ensaio caiu com "cannot import name 'ensaio_em_lote' from 'carga_mapa'". Nenhum lote
foi criado.

Entrada: as funções que o Terraform aponta para a imagem (command = ["carga_mapa.<módulo>.<função>"]) e a linha COPY do
alvo laco. O que acontece: o teste lê o código de cada módulo de entrada sem rodar nada, segue os imports de carga_mapa
de módulo em módulo (também o import escrito dentro de uma função, como o do ensaio) e confere cada arquivo achado
contra a lista da imagem. Saída: a lista dos arquivos que a imagem não leva, que tem de ser vazia. Sem rede e sem Docker.
"""
import ast
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PASTA = RAIZ / "carga_mapa"
_ENTRADA = re.compile(r'command\s*=\s*\["carga_mapa\.(\w+)\.\w+"\]')


def copiados_na_imagem() -> set[str]:
    """Os arquivos .py que a linha COPY do alvo laco põe na imagem."""
    do_laco = (PASTA / "Dockerfile").read_text(encoding="utf-8").split("AS fontes")[0]
    copias = [linha for linha in do_laco.splitlines() if linha.startswith("COPY") and "LAMBDA_TASK_ROOT" in linha]
    assert len(copias) == 1, "o alvo laco tem uma linha COPY só, e o teste lê essa linha"
    return {palavra for palavra in copias[0].split() if palavra.endswith(".py")}


def modulos_de_entrada() -> set[str]:
    """Os módulos de carga_mapa que o Terraform põe como entrada de uma função Lambda."""
    achados: set[str] = set()
    for arquivo in sorted((PASTA / "terraform").glob("*.tf")):
        achados.update(_ENTRADA.findall(arquivo.read_text(encoding="utf-8")))
    return achados


def importados_de_carga_mapa(modulo: str) -> set[str]:
    """Os módulos de carga_mapa que um módulo importa, em qualquer ponto do arquivo, inclusive dentro de função."""
    nomes: set[str] = set()
    for no in ast.walk(ast.parse((PASTA / f"{modulo}.py").read_text(encoding="utf-8"))):
        if isinstance(no, ast.Import):
            for nome in no.names:
                partes = nome.name.split(".")
                if partes[0] == "carga_mapa" and len(partes) > 1:
                    nomes.add(partes[1])
        elif isinstance(no, ast.ImportFrom):
            de_onde = no.module or ""
            if (no.level == 0 and de_onde == "carga_mapa") or (no.level == 1 and not de_onde):
                nomes.update(nome.name for nome in no.names)  # from carga_mapa import x, e from . import x
            elif no.level == 0 and de_onde.startswith("carga_mapa."):
                nomes.add(de_onde.split(".")[1])  # from carga_mapa.x import y
            elif no.level == 1:
                nomes.add(de_onde.split(".")[0])  # from .x import y
    # O nome importado que não é arquivo da pasta é função ou constante do pacote, e não entra na conta.
    return {nome for nome in nomes if (PASTA / f"{nome}.py").is_file()}


def alcancados(entradas: set[str]) -> set[str]:
    """Todo módulo de carga_mapa que as entradas importam, direto ou por outro módulo."""
    vistos: set[str] = set()
    fila = sorted(entradas)
    while fila:
        modulo = fila.pop()
        if modulo not in vistos:
            vistos.add(modulo)
            fila.extend(sorted(importados_de_carga_mapa(modulo) - vistos))
    return vistos


def faltam_na_imagem(entradas: set[str], copiados: set[str]) -> set[str]:
    return {f"{modulo}.py" for modulo in alcancados(entradas)} - copiados


def test_a_imagem_leva_todo_modulo_que_as_funcoes_importam():
    entradas = modulos_de_entrada()
    assert {"laco", "leitura_do_modelo", "lote_modelo", "prorrogacao"} <= entradas
    copiados = copiados_na_imagem()
    assert "__init__.py" in copiados  # sem ele a pasta não é o pacote carga_mapa na imagem
    assert faltam_na_imagem(entradas, copiados) == set()


def test_o_modulo_importado_dentro_de_funcao_e_fora_da_lista_e_apontado():
    # O import do ensaio fica dentro da entrada da função, e é por ele que o arquivo tem de estar na imagem.
    assert "ensaio_em_lote" in importados_de_carga_mapa("leitura_do_modelo")
    assert {"leitura_do_modelo", "ensaio_em_lote", "lote_modelo", "rota_do_modelo", "compra", "evento"} <= alcancados(
        {"leitura_do_modelo"})
    # A lista de 14/12/2026, sem o arquivo do ensaio: o teste aponta o arquivo que faltou na nuvem.
    sem_o_ensaio = copiados_na_imagem() - {"ensaio_em_lote.py"}
    assert faltam_na_imagem({"leitura_do_modelo"}, sem_o_ensaio) == {"ensaio_em_lote.py"}
    assert faltam_na_imagem(modulos_de_entrada(), sem_o_ensaio) == {"ensaio_em_lote.py"}


def test_todo_arquivo_da_lista_da_imagem_existe_na_pasta():
    # O arquivo listado que não existe derruba a montagem da imagem na publicação.
    assert {nome for nome in copiados_na_imagem() if not (PASTA / nome).is_file()} == set()
