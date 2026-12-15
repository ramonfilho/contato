#!/usr/bin/env python3
"""O histórico de mudanças sem conflito entre PRs (15/12/2026).

Até 15/12/2026 toda PR escrevia a seção dela no topo do CHANGELOG.md, sempre depois da linha 4. Duas PRs abertas ao mesmo
tempo mexiam no mesmo ponto do mesmo arquivo, e a segunda a entrar conflitava sempre. O `CHANGELOG.md merge=union` no
.gitattributes foi testado no GitHub no mesmo dia (PRs 143, 144 e 145, de teste) e o GitHub marcou conflito nas três.

Agora cada PR escreve a seção dela num arquivo próprio, docs/mudancas/<ramo>.md, com o mesmo texto que iria para o
CHANGELOG.md (a linha "## Sem tag, <data> (branch <ramo>)" e os itens). Duas PRs criam dois arquivos, e o git não tem o
que conflitar. Este programa faz as duas passagens entre a pasta e o CHANGELOG.md:

  python scripts/junta_mudancas.py          junta: põe as seções de docs/mudancas/ no topo do CHANGELOG.md, a que
                                            entrou por último na linha principal em cima, e apaga os arquivos. Roda
                                            quando a versão sobe, ou antes, numa PR só dele.
  python scripts/junta_mudancas.py mover    uma vez, na PR aberta antes da mudança: tira do CHANGELOG.md a seção que
                                            o ramo escreveu no topo, grava em docs/mudancas/<ramo>.md e devolve o
                                            CHANGELOG.md ao que ele era quando o ramo saiu da linha principal.

O teste tests/test_mudancas.py reprova o ramo que muda as seções do CHANGELOG.md sem ser pela junção.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
HISTORICO = "CHANGELOG.md"
PASTA = "docs/mudancas"
BASE = "origin/main"
# O trecho que ainda não tem commit é o mais novo de todos.
SEM_COMMIT = 2**62


def _git(raiz: Path, *args: str) -> str | None:
    """A saída do comando do git, ou None quando ele falha (pasta sem git, base que não existe)."""
    try:
        r = subprocess.run(["git", *args], cwd=raiz, capture_output=True, text=True, encoding="utf-8")
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def separar(texto: str) -> tuple[str, str]:
    """O cabeçalho e as seções do histórico. As seções começam na primeira linha que abre com "## "."""
    linhas = texto.splitlines(keepends=True)
    for i, linha in enumerate(linhas):
        if linha.startswith("## "):
            return "".join(linhas[:i]), "".join(linhas[i:])
    return texto, ""


def trechos(raiz: Path = RAIZ) -> list[Path]:
    """Os arquivos de docs/mudancas/, um por PR que ainda não foi juntada."""
    pasta = raiz / PASTA
    return sorted(pasta.glob("*.md")) if pasta.is_dir() else []


def entrou_em(raiz: Path, caminho: Path) -> int:
    """A hora do commit que criou o trecho, em segundos. Na linha principal é a hora em que a PR entrou."""
    saida = _git(raiz, "log", "-1", "--diff-filter=A", "--format=%ct", "--", str(caminho.relative_to(raiz)))
    return int(saida.strip()) if saida and saida.strip() else SEM_COMMIT


def juntar(raiz: Path = RAIZ) -> list[str]:
    """Põe os trechos no topo das seções do CHANGELOG.md, o mais novo em cima, e apaga os arquivos. Devolve os nomes."""
    arquivos = sorted(trechos(raiz), key=lambda caminho: (entrou_em(raiz, caminho), caminho.name), reverse=True)
    if not arquivos:
        return []
    historico = raiz / HISTORICO
    cabecalho, secoes = separar(historico.read_text(encoding="utf-8"))
    novas = "".join(caminho.read_text(encoding="utf-8").strip("\n") + "\n\n" for caminho in arquivos)
    historico.write_text(cabecalho + novas + secoes, encoding="utf-8")
    for caminho in arquivos:
        caminho.unlink()
    return [caminho.name for caminho in arquivos]


def _ponto_de_saida(raiz: Path, base: str) -> str | None:
    saida = _git(raiz, "merge-base", base, "HEAD")
    return saida.strip() if saida else None


def mover(raiz: Path = RAIZ, base: str = BASE) -> str:
    """Tira do CHANGELOG.md a seção que o ramo escreveu no topo e grava em docs/mudancas/<ramo>.md. Devolve o caminho."""
    ponto = _ponto_de_saida(raiz, base)
    antes = _git(raiz, "show", f"{ponto}:{HISTORICO}") if ponto else None
    ramo = (_git(raiz, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    if antes is None or not ramo or ramo == "HEAD":
        raise SystemExit(f"Sem o git, sem a {base} ou sem ramo: nada foi movido.")
    secoes_antes, secoes_agora = separar(antes)[1], separar((raiz / HISTORICO).read_text(encoding="utf-8"))[1]
    if secoes_agora == secoes_antes:
        raise SystemExit(f"O ramo não escreveu seção no {HISTORICO}: nada a mover.")
    if not secoes_agora.endswith(secoes_antes):
        raise SystemExit(f"O ramo mudou o {HISTORICO} fora do topo. Mova a seção à mão para {PASTA}/{ramo}.md e "
                         f"devolva o arquivo com: git checkout {ponto} -- {HISTORICO}")
    destino = raiz / PASTA / (ramo.replace("/", "-") + ".md")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(secoes_agora[: len(secoes_agora) - len(secoes_antes)].strip("\n") + "\n", encoding="utf-8")
    (raiz / HISTORICO).write_text(antes, encoding="utf-8")
    return str(destino.relative_to(raiz))


def fora_da_juncao(raiz: Path = RAIZ, base: str = BASE) -> str | None:
    """O que o ramo fez de errado com o histórico, ou "" quando está em ordem. None sem git ou sem a base.

    Entrada: o CHANGELOG.md de quando o ramo saiu da base e o de agora. O que acontece: se as seções são as mesmas, está
    em ordem (o cabeçalho pode mudar). Se mudaram, só a junção explica: o ramo apagou trecho de docs/mudancas/ e não
    criou nenhum. Saída: o texto que diz o que fazer, para a mensagem do teste."""
    ponto = _ponto_de_saida(raiz, base)
    antes = _git(raiz, "show", f"{ponto}:{HISTORICO}") if ponto else None
    if ponto is None:
        return None
    arquivo = raiz / HISTORICO
    if antes is None or not arquivo.exists() or separar(antes)[1] == separar(arquivo.read_text(encoding="utf-8"))[1]:
        return ""
    estados = [linha.split("\t")[0] for linha in
               (_git(raiz, "diff", "--name-status", "--no-renames", ponto, "--", PASTA) or "").splitlines() if linha]
    if "D" in estados and "A" not in estados:
        return ""
    return (f"O ramo mudou as seções do {HISTORICO}. Desde 15/12/2026 a seção da PR mora em {PASTA}/<ramo>.md. Rode "
            f"`python scripts/junta_mudancas.py mover`, que leva a seção do topo para lá e devolve o {HISTORICO}.")


def main(argumentos: list[str]) -> int:
    if argumentos == ["mover"]:
        print(f"Seção movida para {mover()}. O {HISTORICO} voltou ao que era na saída do ramo.")
        return 0
    if argumentos:
        print("uso: python scripts/junta_mudancas.py [mover]", file=sys.stderr)
        return 2
    juntados = juntar()
    print(f"{len(juntados)} trecho(s) de {PASTA}/ no topo do {HISTORICO}: {', '.join(juntados) or 'nenhum'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
