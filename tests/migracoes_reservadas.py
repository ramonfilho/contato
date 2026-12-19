"""Os números de migração do piloto de compras reservados para pacotes que ainda não entraram na main (19/12/2026).

Para que serve: a migração 0019 entra numa PR antes da 0015 à 0018, e contato.db.listar_migracoes recusa numeração com salto. No
código de produção essa recusa fica como está, e é ela que segura a publicação até os pacotes reservados entrarem. Nos testes, o
número reservado que falta vira uma migração vazia, numa pasta temporária, para a suíte aplicar a 0019.
Quando o arquivo de verdade chega, o número dele deixa de ser completado. Número que falta e não está reservado continua recusado.
O mesmo arquivo existe na PR da lista de exigências (0018), com a 0014 à 0017: quem entrar depois junta as duas listas."""
import atexit
import functools
import shutil
import tempfile
from pathlib import Path

from contato import db

PASTA_DO_PILOTO = db.PASTA_MIGRACOES.parent / "migracoes_compras"
RESERVADAS = (14, 15, 16, 17, 18)


def faltam() -> list[int]:
    presentes = {int(arquivo.name[:4]) for arquivo in PASTA_DO_PILOTO.glob("*.sql")}
    return [numero for numero in RESERVADAS if numero not in presentes]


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
    for numero in ausentes:
        (completa / f"{numero:04d}_reservada_so_no_teste.sql").write_text("SELECT 1;\n", encoding="utf-8")

    @functools.wraps(original)
    def listar(pasta: Path = db.PASTA_MIGRACOES):
        return original(completa if Path(pasta) == PASTA_DO_PILOTO else pasta)

    db.listar_migracoes = listar
