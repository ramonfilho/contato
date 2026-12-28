"""Os números de migração do piloto de compras reservados para pacotes que ainda não entraram na main (20/12/2026).

Para que serve: quando um pacote leva número provisório e a fila ainda não renumerou, contato.db.listar_migracoes recusa numeração com salto. No código de produção essa recusa fica como está, e é ela que
segura a publicação até a fila renumerar. Nos testes, o número reservado que falta vira uma migração vazia, numa pasta temporária,
para a suíte aplicar o pacote. Desde 26/12/2026 a 0054 e a 0055 estão reservadas para a PR 431. Quando o arquivo de verdade chega, o número dele deixa de ser completado. Número que falta e não está
reservado continua recusado. Quando a fila renumerar a migração para o número seguinte da main, este arquivo sai."""
import atexit
import functools
import shutil
import tempfile
from pathlib import Path

import pytest

from contato import db

PASTA_DO_PILOTO = db.PASTA_MIGRACOES.parent / "migracoes_compras"
RESERVADAS: tuple[int, ...] = (54, 55, 58, 59, 60, 61, 63, *range(71, 78))  # de 28/12/2026: 0071 a 0077 são dos pacotes que entram antes da 0078, a procura nas obrigações da lei. de 27/12/2026: 0058 preços, 0059 vez do redator, 0060 segurança, 0061 empresas consultadas e 0063 liberações
_DE_PRODUCAO = db.listar_migracoes  # guardada antes de qualquer troca, para o teste da recusa usar a de verdade


def listar_de_producao(pasta: Path) -> list:
    """A listagem do código de produção, sem completar número reservado."""
    return _DE_PRODUCAO(pasta)


def faltam() -> list[int]:
    presentes = {int(arquivo.name[:4]) for arquivo in PASTA_DO_PILOTO.glob("*.sql")}
    return [numero for numero in RESERVADAS if numero not in presentes]


def completar(pasta: Path) -> None:
    """Põe a migração vazia de cada número reservado que falta numa cópia da pasta do piloto."""
    for numero in faltam():
        (pasta / f"{numero:04d}_reservada_so_no_teste.sql").write_text("SELECT 1;\n", encoding="utf-8")


def completar_nos_testes() -> None:
    """Troca db.listar_migracoes por uma que completa os números reservados da pasta do piloto. As outras pastas não mudam."""
    ausentes = faltam()
    if not ausentes:
        return
    original = db.listar_migracoes
    completa = Path(tempfile.mkdtemp(prefix="migracoes_compras_"))
    atexit.register(shutil.rmtree, completa, ignore_errors=True)
    for arquivo in PASTA_DO_PILOTO.glob("*.sql"):
        shutil.copy(arquivo, completa / arquivo.name)
    completar(completa)

    @functools.wraps(original)
    def listar(pasta: Path = db.PASTA_MIGRACOES):
        return original(completa if Path(pasta) == PASTA_DO_PILOTO else pasta)

    db.listar_migracoes = listar


# O teste que roda o código de produção noutro processo não passa pela troca de cima, e a numeração com salto o para, como para a publicação. Ele volta sozinho
# quando o pacote do número reservado entra.
espera_as_reservadas = pytest.mark.skipif(bool(faltam()), reason="o código de produção recusa a numeração com salto até o pacote do número reservado entrar")
