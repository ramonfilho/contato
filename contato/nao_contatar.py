"""Quem pediu para não ser contatado (desenho de 21/10, seção 9 e 12, e 13.6 de 19/10).

A tabela nao_contatar guarda só o hash, nunca o endereço nem o nome. Há dois tipos de chave:

- endereco: sha256 do endereço normalizado. E-mail e perfil em minúsculas, sem espaço nas pontas e sem @
  na frente. Telefone e WhatsApp só com os dígitos, com DDD, sem o 55 do país e com o nono dígito do
  celular: +55 (31) 9999-0000, 31 99999-0000 e 5531999990000 dão todos 31999990000, e o mesmo número
  bloqueia os dois canais. Um valor sem letra e sem @, com 8 dígitos ou mais, é tratado como número mesmo
  sem o canal. No terminal a mesma chave sai com: printf '%s' 'ana@exemplo.mg.gov.br' | shasum -a 256
- pessoa: sha256 do nome sem acento, em minúsculas e com um espaço só entre as palavras, mais o código
  IBGE da cidade, separados pelo caractere 0x1F. É a chave do partido, que segura a pessoa mesmo quando
  uma carga nova do TSE a traz de volta sem endereço.

Uma porta está barrada quando o endereço dela, o endereço de qualquer outra porta da mesma pessoa ou a
chave da pessoa estão na tabela: o "sair" pedido por e-mail barra também o WhatsApp e o Instagram dela.
O envio confere ao registrar e de novo ao marcar enviando e enviada (contato/envio.py), nos dois bancos.
Gravar um bloqueio cancela na mesma transação as mensagens dela que estavam na fila. O aquecimento do
Instagram confere o perfil e a pessoa dona dele antes de seguir, curtir ou comentar (contato/instagram.py).
apagar_pessoa grava os hashes e apaga a pessoa numa transação só.

Quem pediu para sair, consultado pelo Ramon sem código (o SQLite não calcula sha256, e este comando
calcula e procura, abrindo o banco só para leitura):

    python -m contato.nao_contatar venda listar
    python -m contato.nao_contatar venda procurar fulano@exemplo.com.br
    python -m contato.nao_contatar venda procurar "+55 31 99999-0000" --canal whatsapp
    python -m contato.nao_contatar partido pessoa "José da Silva" 3106200
    python -m contato.nao_contatar venda conferir

Atenção ao código de saída, porque ele segue o grep: 0 quer dizer ACHOU, ou seja BLOQUEADO, não envie.
1 quer dizer que não está na tabela, e 2 é uso errado. Um script que testa só o $? para no 0. O conferir
sai com 1 quando algum "sair" ficou sem hash e com 0 quando está tudo certo.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

from contato import db

SEPARADOR = "\x1f"
CANAIS_DE_NUMERO = ("telefone", "whatsapp")
MOTIVOS = ("pediu_sair", "pediu_apagar", "sem_resposta_90d")


CANAIS = ("email", "telefone", "whatsapp", "instagram", "facebook", "linkedin", "formulario")
PARECE_NUMERO = re.compile(r"^[\d\s()+.\-\u00a0]+$")


def normalizar_numero(texto: str) -> str:
    """Só os dígitos, sem o 55 do país, e com o nono dígito quando o número de 10 dígitos é de celular."""
    digitos = re.sub(r"\D", "", str(texto))
    if len(digitos) in (12, 13) and digitos.startswith("55"):
        digitos = digitos[2:]
    if len(digitos) == 10 and digitos[2] in "6789":
        digitos = digitos[:2] + "9" + digitos[2:]
    return digitos


def normalizar_endereco(endereco: str, canal: str | None = None) -> str:
    """A forma única do endereço: é como a porta grava (o CHECK de porta) e como o hash é calculado."""
    texto = str(endereco).strip()
    if canal in CANAIS_DE_NUMERO or (
        canal is None and PARECE_NUMERO.match(texto) and len(re.sub(r"\D", "", texto)) >= 8
    ):
        return normalizar_numero(texto)
    return texto.lower().lstrip("@").strip()


def normalizar_nome(nome: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", str(nome)).encode("ascii", "ignore").decode("ascii")
    return " ".join(sem_acento.lower().split())


def _sha256(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def chave_endereco(endereco: str, canal: str | None = None) -> str:
    valor = normalizar_endereco(endereco, canal)
    if not valor:
        raise ValueError("endereco vazio na chave de nao_contatar")
    return _sha256(valor)


def chave_pessoa(nome: str, ibge: str) -> str:
    valor = normalizar_nome(nome)
    if not valor or not str(ibge).strip():
        raise ValueError("nome ou ibge vazio na chave de nao_contatar")
    return _sha256(SEPARADOR.join([valor, str(ibge).strip()]))


def gravar(
    con: sqlite3.Connection,
    chave_hash: str,
    tipo: str,
    motivo: str,
    *,
    canal: str | None = None,
    origem: str | None = None,
) -> None:
    """Grava a chave uma vez e cancela, na mesma transação, as mensagens na fila que ela barra.

    Gravar de novo a mesma chave não muda nada. A mensagem cancelada fica em falhou, com classe_erro
    permanente e o erro 'nao_contatar', e não volta para a fila. Roda também dentro de um db.escrever."""
    with db.escrever(con):
        con.execute(
            "INSERT INTO nao_contatar (chave_hash, tipo, canal, motivo, origem, em) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(chave_hash) DO NOTHING",
            (chave_hash, tipo, canal, motivo, origem, db.agora_iso()),
        )
        cancelar_fila_barrada(con)


def cancelar_fila_barrada(con: sqlite3.Connection) -> int:
    """Passa para falhou toda mensagem em fila ou enviando cuja porta está barrada. Devolve quantas."""
    pendentes = con.execute("SELECT id, porta_id FROM mensagem WHERE estado IN ('fila', 'enviando')").fetchall()
    canceladas = 0
    for linha in pendentes:
        if barrada(con, int(linha["porta_id"])):
            con.execute(
                "UPDATE mensagem SET estado = 'falhou', classe_erro = 'permanente', erro = 'nao_contatar' WHERE id = ?",
                (linha["id"],),
            )
            canceladas += 1
    return canceladas


def chaves_da_porta(con: sqlite3.Connection, porta_id: int) -> list[str]:
    """As chaves que, se estiverem em nao_contatar, barram o envio por esta porta: o endereço dela, o de
    todas as outras portas da mesma pessoa e a chave da pessoa (nome sem acento mais IBGE)."""
    linha = con.execute(
        "SELECT canal, endereco, pessoa_id, pessoa_nome, ibge FROM destino WHERE porta_id = ?", (porta_id,)
    ).fetchone()
    if linha is None:
        raise LookupError(f"porta {porta_id} nao existe")
    chaves = [chave_endereco(linha["endereco"], linha["canal"])]
    if linha["pessoa_id"] is not None:
        for outra in con.execute("SELECT canal, endereco FROM porta WHERE pessoa_id = ? AND id <> ?", (linha["pessoa_id"], porta_id)):
            chaves.append(chave_endereco(outra["endereco"], outra["canal"]))
        if linha["ibge"] is not None:
            chaves.append(chave_pessoa(linha["pessoa_nome"], linha["ibge"]))
    return chaves


def barrada(con: sqlite3.Connection, porta_id: int) -> bool:
    chaves = chaves_da_porta(con, porta_id)
    marcas = ", ".join("?" for _ in chaves)
    achou = con.execute(f"SELECT 1 FROM nao_contatar WHERE chave_hash IN ({marcas}) LIMIT 1", chaves).fetchone()
    return achou is not None


def chaves_da_pessoa(con: sqlite3.Connection, pessoa_id: int) -> list[tuple[str, str, str | None]]:
    """(chave, tipo, canal) de cada endereço da pessoa e da própria pessoa."""
    pessoa = con.execute(
        "SELECT p.nome, COALESCE(o.ibge, p.ibge) AS ibge FROM pessoa p LEFT JOIN orgao o ON o.cnpj = p.cnpj_orgao WHERE p.id = ?",
        (pessoa_id,),
    ).fetchone()
    if pessoa is None:
        raise LookupError(f"pessoa {pessoa_id} nao existe")
    chaves = [
        (chave_endereco(porta["endereco"], porta["canal"]), "endereco", porta["canal"])
        for porta in con.execute("SELECT canal, endereco FROM porta WHERE pessoa_id = ?", (pessoa_id,))
    ]
    if pessoa["ibge"] is not None:
        chaves.append((chave_pessoa(pessoa["nome"], pessoa["ibge"]), "pessoa", None))
    return chaves


def apagar_pessoa(
    con: sqlite3.Connection, pessoa_id: int, motivo: str | None = "pediu_apagar", origem: str | None = None
) -> dict[str, int]:
    """Apaga a pessoa e todo o rastro dela numa transação só, e devolve o que saiu.

    Com motivo (pediu_apagar, pediu_sair, sem_resposta_90d), grava antes o hash de cada endereço e da
    pessoa: é o registro de que ela saiu, e impede uma carga nova de trazê-la de volta. Sem motivo (o prazo
    de guarda do partido, pessoa.eliminar_em), apaga sem gravar hash. A cascata leva portas, mensagens e
    respostas casadas, e o gatilho porta_apaga_resposta_solta leva a resposta solta e o aquecimento do
    Instagram com o perfil dela. O "sair" solto ainda não tratado também sai aqui, porque o hash já ficou."""
    if motivo is not None and motivo not in MOTIVOS:
        raise ValueError(f"motivo desconhecido: {motivo!r}")
    with db.escrever(con):
        chaves = chaves_da_pessoa(con, pessoa_id)
        enderecos = [
            normalizar_endereco(porta["endereco"], porta["canal"]).lower()
            for porta in con.execute("SELECT canal, endereco FROM porta WHERE pessoa_id = ?", (pessoa_id,))
        ]
        if motivo is not None:
            for chave, tipo, canal in chaves:
                con.execute(
                    "INSERT INTO nao_contatar (chave_hash, tipo, canal, motivo, origem, em) VALUES (?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(chave_hash) DO NOTHING",
                    (chave, tipo, canal, motivo, origem, db.agora_iso()),
                )
        soltas = 0
        for endereco in enderecos:
            soltas += con.execute(
                "DELETE FROM resposta WHERE porta_id IS NULL AND mensagem_id IS NULL AND remetente = ?", (endereco,)
            ).rowcount
        con.execute("DELETE FROM pessoa WHERE id = ?", (pessoa_id,))
    return {"hashes": len(chaves) if motivo is not None else 0, "portas": len(enderecos), "respostas_soltas": soltas}


def sair_sem_hash(con: sqlite3.Connection) -> list[int]:
    """Os ids das respostas 'sair' (tratadas ou não) cuja porta ainda não está barrada em nao_contatar.

    O SQLite não calcula sha256, e por isso a segunda consulta 9 do documento só vê o 'sair' não tratado.
    Esta conferência vê também o 'sair' tratado sem hash. A resposta solta confere pelo remetente."""
    faltam = []
    linhas = con.execute(
        "SELECT r.id, COALESCE(r.porta_id, m.porta_id) AS porta_id, r.remetente FROM resposta r "
        "LEFT JOIN mensagem m ON m.id = r.mensagem_id WHERE r.classe = 'sair'"
    ).fetchall()
    for linha in linhas:
        if linha["porta_id"] is not None:
            if not barrada(con, int(linha["porta_id"])):
                faltam.append(int(linha["id"]))
        elif linha["remetente"]:
            chave = chave_endereco(linha["remetente"])
            if con.execute("SELECT 1 FROM nao_contatar WHERE chave_hash = ?", (chave,)).fetchone() is None:
                faltam.append(int(linha["id"]))
    return faltam


def _abrir_leitura(instancia: str, banco: str | None) -> sqlite3.Connection:
    from contato import config

    caminho = Path(banco).expanduser() if banco else config.carregar(instancia).banco
    if not caminho.exists():
        raise FileNotFoundError(f"banco nao existe: {caminho}")
    con = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m contato.nao_contatar", description="quem pediu para sair")
    parser.add_argument("instancia", choices=("venda", "partido"))
    parser.add_argument("comando", choices=("listar", "procurar", "pessoa", "conferir"))
    parser.add_argument("valor", nargs="*", help="o endereco (procurar), ou o nome e o ibge (pessoa)")
    parser.add_argument("--canal", default=None, choices=CANAIS, help="o canal do endereco (o numero e reconhecido sozinho)")
    parser.add_argument("--banco", default=None, help="outro caminho de banco, para teste")
    try:
        args = parser.parse_args(argv)
    except SystemExit as saida:
        return 2 if saida.code else 0
    try:
        con = _abrir_leitura(args.instancia, args.banco)
    except (FileNotFoundError, ValueError) as erro:
        print(f"erro: {erro}", file=sys.stderr)
        return 2
    try:
        if args.comando == "listar":
            for linha in con.execute("SELECT tipo, canal, motivo, origem, em FROM nao_contatar ORDER BY em DESC"):
                print(f"{linha['em']}  {linha['tipo']:<8} {linha['canal'] or '-':<10} {linha['motivo']:<17} {linha['origem'] or '-'}")
            return 0
        if args.comando == "conferir":
            faltam = sair_sem_hash(con)
            for resposta_id in faltam:
                print(f"FALTA HASH: resposta {resposta_id} pediu para sair e a porta nao esta em nao_contatar")
            if not faltam:
                print("todo sair tem hash em nao_contatar")
            return 1 if faltam else 0
        if args.comando == "procurar" and len(args.valor) == 1:
            chave = chave_endereco(args.valor[0], args.canal)
        elif args.comando == "pessoa" and len(args.valor) == 2:
            chave = chave_pessoa(args.valor[0], args.valor[1])
        else:
            print("uso: procurar <endereco> [--canal whatsapp], ou pessoa <nome> <ibge>", file=sys.stderr)
            return 2
        linha = con.execute("SELECT tipo, canal, motivo, origem, em FROM nao_contatar WHERE chave_hash = ?", (chave,)).fetchone()
        if linha is None:
            print(f"nao esta em nao_contatar (chave {chave})")
            return 1
        print(f"BLOQUEADO desde {linha['em']}: {linha['motivo']}, origem {linha['origem'] or '-'} (chave {chave})")
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    raise SystemExit(main())
