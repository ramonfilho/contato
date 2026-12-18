"""Guarda de instância (desenho, seção 4): código igual, dado separado, e nenhum job toca o banco da outra.

A guarda roda na primeira linha de todo job, antes de o banco abrir, e recusa três coisas:
1- a URL do banco que cita a outra instância (a venda abrindo postgresql://.../partido);
2- uma variável CONTATO_* do ambiente que cite a outra instância, no nome ou no valor
   (CONTATO_BANCO=postgresql://.../venda com --instancia partido);
3- um banco cuja tabela identidade_do_banco_e_ponto_de_parada_de_cada_fonte diz que a dona é a outra instância.

O motivo é lei federal (Lei 9.504, art. 57-E, e Res. TSE 23.610, art. 31): o contato que a Bring Data
juntou nunca chega ao partido, e a lista do partido nunca serve à venda.

O destino do banco é a URL de conexão do Postgres (ou a conninfo chave=valor do libpq). A senha que vai dentro dela
nunca entra em mensagem de erro, log ou saída: sem_senha() a troca por *** antes de qualquer texto. As pastas do
disco da instância (o perfil do navegador, os logs) passam por conferir_pasta, que recusa o caminho que cita a outra.

Linha de comando (sai 0 quando passa, 3 quando recusa):
    python -m contato.guarda venda postgresql://usuario@endereco:5432/venda
"""
from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path

import psycopg

from contato.config import INSTANCIAS, PAR_ISOLADO

PREFIXO_AMBIENTE = "CONTATO_"
_SENHA_NA_URL = re.compile(r"(://[^:/@\s]+:)[^@\s]+@")
_SENHA_EM_CHAVE = re.compile(r"(password\s*=\s*)\S+")


class BancoErrado(RuntimeError):
    """O banco, o destino ou o ambiente pertencem a outra instância."""


def sem_senha(destino: str) -> str:
    """A URL (ou a conninfo chave=valor) com a senha trocada por ***."""
    texto = str(destino)
    texto = _SENHA_NA_URL.sub(r"\1***@", texto)
    return _SENHA_EM_CHAVE.sub(r"\1***", texto)


def outras(instancia: str) -> list[str]:
    """As instâncias que não são a pedida. Instância desconhecida é recusada aqui mesmo."""
    if instancia not in INSTANCIAS:
        raise BancoErrado(f"instancia desconhecida: {instancia!r} (conhecidas: {', '.join(INSTANCIAS)})")
    # A venda e o partido recusam só um ao outro, como sempre foi. O piloto de compras recusa os dois. O nome "compras"
    # não entra na lista da venda nem do partido, porque os textos deles citam compra à toa (compras_abertas, por exemplo).
    return [outra for outra in (PAR_ISOLADO if instancia in PAR_ISOLADO else INSTANCIAS) if outra != instancia]


def e_destino(texto: str) -> bool:
    """Se o texto é uma URL postgresql:// ou uma conninfo chave=valor. Caminho de arquivo não é."""
    return "://" in texto or texto.lstrip().startswith(("host=", "dbname=", "user=", "port="))


def conferir_destino(instancia: str, destino: str) -> str:
    """Recusa um destino que não é URL do Postgres, ou que cita outra instância. Devolve o destino como texto."""
    texto = str(destino)
    if not e_destino(texto):
        raise BancoErrado(f"o banco e Postgres: passe uma URL postgresql://..., nao um caminho ({texto})")
    minusculo = texto.lower()
    for outra in outras(instancia):
        if outra in minusculo:
            raise BancoErrado(f"a instancia {instancia} nao abre um destino que cita {outra}: {sem_senha(texto)}")
    return texto


def conferir_pasta(instancia: str, caminho: Path | str) -> Path:
    """Recusa uma pasta do disco (perfil do navegador, logs) que cita outra instância. Devolve o Path com o ~ expandido."""
    pasta = Path(str(caminho)).expanduser()
    minusculo = str(pasta).lower()
    for outra in outras(instancia):
        if outra in minusculo:
            raise BancoErrado(f"a instancia {instancia} nao usa uma pasta que cita {outra}: {pasta}")
    return pasta


def conferir_ambiente(instancia: str, ambiente: Mapping[str, str] | None = None) -> None:
    """Recusa rodar quando uma variável CONTATO_* cita outra instância, no nome ou no valor."""
    ambiente = os.environ if ambiente is None else ambiente
    for nome, valor in ambiente.items():
        if not nome.startswith(PREFIXO_AMBIENTE):
            continue
        for outra in outras(instancia):
            if outra in nome.lower() or outra in str(valor).lower():
                raise BancoErrado(f"a instancia {instancia} nao roda com {nome} no ambiente, que cita {outra}")


def destino_de(con: psycopg.Connection) -> str:
    """O endereço do banco de uma conexão, sem senha (o que vai em log e em erro).

    A db.Conexao guarda o destino já sem senha ao abrir. Numa conexão crua do psycopg o endereço é montado da
    própria conexão: postgresql://usuario@host:porta/banco."""
    destino = getattr(con, "destino", None)
    if destino:
        return str(destino)
    info = con.info
    usuario = f"{info.user}@" if info.user else ""
    return f"postgresql://{usuario}{info.host}:{info.port}/{info.dbname}"


TABELA_DA_IDENTIDADE = "identidade_do_banco_e_ponto_de_parada_de_cada_fonte"
NOME_ANTIGO_DA_IDENTIDADE = "meta"  # o nome que a tabela teve até a migração 0014 (11/12/2026)


def tabela_da_identidade(con: psycopg.Connection) -> str | None:
    """O nome que a tabela da identidade tem neste banco, ou None no banco vazio.

    A dona do banco é lida antes de qualquer migração, então a leitura tem de servir ao banco que ainda está na versão
    13 (a tabela se chama meta) e ao banco já migrado (o nome novo). O nome novo é procurado primeiro, porque depois da
    0014 o nome antigo continua existindo como visão."""
    for nome in (TABELA_DA_IDENTIDADE, NOME_ANTIGO_DA_IDENTIDADE):
        if con.execute("SELECT to_regclass(%s::text)", (nome,)).fetchone()[0] is not None:
            return nome
    return None


def dona_do_banco(con: psycopg.Connection) -> str | None:
    """A instância gravada na tabela da identidade, ou None num banco que ninguém reivindicou ainda (ou sem a tabela)."""
    tabela = tabela_da_identidade(con)
    if tabela is None:
        return None
    linha = con.execute(f"SELECT valor FROM {tabela} WHERE chave = 'instancia'").fetchone()
    return None if linha is None else str(linha[0])


def conferir_banco(con: psycopg.Connection, instancia: str) -> str | None:
    """Recusa um banco já reivindicado por outra instância. Devolve a dona atual (None quando vazio)."""
    dona = dona_do_banco(con)
    if dona is not None and dona != instancia:
        raise BancoErrado(f"o banco {destino_de(con)} pertence a {dona}, e foi aberto em nome de {instancia}")
    return dona


def conferir(instancia: str, destino: str, ambiente: Mapping[str, str] | None = None) -> str:
    """As três conferências de uma vez, sem escrever no banco. Devolve o destino conferido."""
    conferir_ambiente(instancia, ambiente)
    destino = conferir_destino(instancia, destino)
    try:
        con = psycopg.connect(destino, autocommit=True)
    except psycopg.Error as erro:
        raise BancoErrado(f"nao deu para abrir {sem_senha(destino)}: {erro}") from None
    try:
        conferir_banco(con, instancia)
    finally:
        con.close()
    return destino


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 2:
        print("uso: python -m contato.guarda <venda|partido> <URL do banco>", file=sys.stderr)
        return 2
    instancia, destino = args
    try:
        destino = conferir(instancia, destino)
    except BancoErrado as erro:
        print(f"RECUSADO: {erro}", file=sys.stderr)
        return 3
    print(f"ok: a instancia {instancia} pode abrir {sem_senha(destino)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
