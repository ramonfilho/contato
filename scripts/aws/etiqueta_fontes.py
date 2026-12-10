#!/usr/bin/env python3
"""A etiqueta da imagem das fontes (carga-mapa-fontes): o resumo dos arquivos de que a imagem depende.

Entrada: a pasta do repositório (o padrão é a deste arquivo, dois níveis acima).
O que acontece: o git lista os arquivos versionados dos caminhos de ENTRADAS, cada um com o modo e o resumo do
conteúdo (git ls-files -s), e a lista inteira vira um SHA-256. ENTRADAS é tudo o que o alvo fontes do
carga_mapa/Dockerfile copia para dentro da imagem, mais o próprio Dockerfile: o pacote contato (com as migrações, que
a carga confere ao abrir o banco), as instâncias, os requisitos, os programas da pasta carga_mapa e o projeto do dbt.
Saída: "entradas-" mais os 16 primeiros caracteres do resumo, como entradas-3f2a9c1b7d4e5a60.

Por que existe (10/12/2026): a etiqueta da imagem das fontes era a do commit, então toda publicação montava a imagem
de novo, com emulação de arm64, e levava uns 6 minutos a mais. Com a etiqueta saindo do conteúdo, a publicação que não
mexe em nenhum desses arquivos acha a etiqueta no ECR, não monta nada, e a definição de tarefa continua na mesma
imagem. A publicação que mexe em algum deles ganha etiqueta nova e monta a imagem.

Uso:  python3 scripts/aws/etiqueta_fontes.py [pasta do repositório]
"""
import hashlib
import subprocess
import sys
from pathlib import Path

# O (glob) faz o asterisco parar na barra: só os programas soltos na pasta carga_mapa, sem a pasta terraform.
ENTRADAS = ("carga_mapa/Dockerfile", ":(glob)carga_mapa/*.py", "carga_mapa/dbt", "contato", "instancias",
            "scripts/aws/requisitos_lambda.txt")
PREFIXO = "entradas-"


def _git(raiz, *argumentos):
    r = subprocess.run(["git", "-C", str(raiz), *argumentos], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"o git não listou os arquivos da imagem das fontes: {r.stderr.strip()[:300]}")
    return r.stdout


def arquivos(raiz):
    """Os arquivos versionados de que a imagem depende, em ordem."""
    return sorted(linha for linha in _git(raiz, "ls-files", "--", *ENTRADAS).splitlines() if linha)


def etiqueta(raiz):
    """A etiqueta da imagem para o conteúdo versionado de agora. Sem nenhum arquivo, levanta erro."""
    lista = _git(raiz, "ls-files", "-s", "--", *ENTRADAS)
    if not lista.strip():
        raise RuntimeError("nenhum arquivo versionado nos caminhos de que a imagem das fontes depende")
    linhas = sorted(linha for linha in lista.splitlines() if linha)
    resumo = hashlib.sha256("\n".join(linhas).encode("utf-8")).hexdigest()
    return PREFIXO + resumo[:16]


def main(argv=None):
    argumentos = sys.argv[1:] if argv is None else argv
    raiz = Path(argumentos[0]) if argumentos else Path(__file__).resolve().parent.parent.parent
    try:
        print(etiqueta(raiz))
    except RuntimeError as erro:
        print(str(erro), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
