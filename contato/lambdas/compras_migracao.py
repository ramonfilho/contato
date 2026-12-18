"""A Lambda carga-mapa-compras-migracao: aplica as migrações do banco do piloto de compras (passo 2, 18/12/2026).

Entrada: o evento {"op": "estado"} ou {"op": "migrar"}. A URL do usuário dono (compras_admin) vem da variável
CONTATO_COMPRAS_BANCO_URL desta função, e a senha do usuário restrito vem de CONTATO_COMPRAS_APP_SENHA. As duas são
montadas pelo Terraform (carga_mapa/terraform/compras_funcoes.tf) com senhas sorteadas, e nenhuma entra no repositório.
O que acontece:
  estado  abre o banco só para leitura e devolve a versão do esquema, as migrações que o pacote traz e quantas linhas
          cada tabela tem. Não muda nada.
  migrar  abre o banco com o dono, aplica uma a uma as migrações de contato/migracoes_compras/ acima da versão do banco
          (contato.db.migrar, cada uma na própria transação) e dá ao usuário restrito compras_app o que a função do
          banco precisa: criar o usuário (ou trocar a senha dele pela da variável), SELECT, INSERT e UPDATE nas tabelas
          do esquema e nas que o dono criar daqui em diante, uso das sequências e teto de 10 conexões. Nada de apagar
          linha nem de criar tabela. Por fim grava o cadastro do piloto (a prefeitura, o setor, os sistemas e as
          secretarias de contato/dados/cadastro_do_piloto_de_compras.json), só com INSERT e UPDATE. Rodar de novo não
          muda nada, fora a senha, que volta ao valor da variável.
Saída: {"ok": true, "op": ..., "resultado": {...}} ou {"ok": false, "op": ..., "erro": "..."}, sem senha e sem o
endereço do banco.
"""
from __future__ import annotations

import sys
from pathlib import Path

from psycopg import sql

from contato import acesso_do_piloto, config, db
from contato.lambdas import EventoInvalido, falha, instancia_do_ambiente, ok, operacao

INSTANCIA = "compras"
OPERACOES = ("estado", "migrar")
PASTA = db.PASTA_MIGRACOES.parent / "migracoes_compras"
PAPEL_RESTRITO = "compras_app"
PAPEL_DE_LEITURA = acesso_do_piloto.PAPEL_DE_LEITURA  # compras_acesso, criado pela migracao 0004
TETO_DE_CONEXOES = 10


def _url_do_dono(instancia: str) -> str:
    return db.url_da_config(config.carregar(instancia))


def _usuario(con: db.Conexao) -> str:
    return str(con.execute("SELECT current_user").fetchone()[0])


def _linhas(con: db.Conexao) -> dict[str, int]:
    contagem: dict[str, int] = {}
    for tabela in db.tabelas(con):
        consulta = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(tabela))
        contagem[tabela] = int(con.execute(consulta).fetchone()[0])
    return contagem


def estado(instancia: str) -> dict:
    pacote = [arquivo.stem for _, _, arquivo in db.listar_migracoes(PASTA)]
    con = db.conectar_leitura(instancia, _url_do_dono(instancia))
    try:
        return {"versao": db.versao_atual(con), "pacote": pacote, "usuario": _usuario(con), "linhas": _linhas(con)}
    finally:
        con.close()


def conceder(con: db.Conexao, senha: str, papel: str = PAPEL_RESTRITO) -> list[str]:
    """Cria o usuário restrito (ou renova a senha) e dá a ele o que a função do banco usa. Só o dono chama."""
    esquema = str(con.execute("SELECT current_schema()").fetchone()[0])
    nome, schema = sql.Identifier(papel), sql.Identifier(esquema)
    existe = con.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (papel,)).fetchone()
    verbo = "ALTER" if existe else "CREATE"
    con.execute(sql.SQL("{} ROLE {} LOGIN PASSWORD {} CONNECTION LIMIT {}").format(
        sql.SQL(verbo), nome, sql.Literal(senha), sql.Literal(TETO_DE_CONEXOES)))
    con.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema, nome))
    con.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA {} TO {}").format(schema, nome))
    con.execute(sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {} TO {}").format(schema, nome))
    con.execute(sql.SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA {} GRANT SELECT, INSERT, UPDATE ON TABLES TO {}")
                .format(schema, nome))
    con.execute(sql.SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA {} GRANT USAGE, SELECT ON SEQUENCES TO {}")
                .format(schema, nome))
    leitura = con.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (PAPEL_DE_LEITURA,)).fetchone()
    if leitura:  # o papel nasce na migracao 0004, e o usuario restrito troca para ele em cada leitura em nome de um usuario
        con.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(PAPEL_DE_LEITURA), nome))
    return [
        f"usuario {papel} com senha da variavel e teto de {TETO_DE_CONEXOES} conexoes",
        f"USAGE no esquema {esquema}",
        f"SELECT, INSERT, UPDATE nas tabelas de {esquema}, as de hoje e as que o dono criar",
        f"USAGE e SELECT nas sequencias de {esquema}",
        *([f"membro do papel de leitura {PAPEL_DE_LEITURA}"] if leitura else []),
    ]


def carregar_cadastro(con: db.Conexao, caminho: Path = acesso_do_piloto.CADASTRO_PADRAO) -> dict:
    """Grava o cadastro do piloto que a publicação leva no pacote. Só INSERT e UPDATE (ON CONFLICT), sem apagar nada, então rodar
    de novo deixa o banco igual. Não cria usuário nem senha: o cadastro não tem nenhum."""
    cadastro = acesso_do_piloto.carregar_cadastro(caminho)
    contagens = acesso_do_piloto.semear_cadastro(con, cadastro)
    return {"prefeitura": cadastro["prefeitura"]["slug"], **contagens}


def migrar(instancia: str) -> dict:
    cfg = config.carregar(instancia)
    senha = config.segredo(cfg, "app_senha")
    pacote = [arquivo.stem for _, _, arquivo in db.listar_migracoes(PASTA)]
    con = db.conectar(cfg, migrar_ao_abrir=False, pasta_migracoes=PASTA)
    try:
        antes = db.versao_atual(con)
        aplicadas = db.migrar(con, PASTA)
        concedido = conceder(con, senha, PAPEL_RESTRITO)
        cadastro = carregar_cadastro(con)
        return {
            "versao_antes": antes,
            "versao": db.versao_atual(con),
            "aplicadas": aplicadas,
            "pacote": pacote,
            "usuario": _usuario(con),
            "papel": PAPEL_RESTRITO,
            "permissoes": concedido,
            "cadastro": cadastro,
            "tabelas": db.tabelas(con),
        }
    finally:
        con.close()


def handler(evento: object, contexto: object = None) -> dict:
    op = evento.get("op") if isinstance(evento, dict) else None
    try:
        instancia = instancia_do_ambiente()
        if instancia != INSTANCIA:
            raise EventoInvalido(f"esta funcao e so da instancia {INSTANCIA}, e o ambiente diz {instancia!r}")
        op, argumentos = operacao(evento, OPERACOES)
        if argumentos:
            raise EventoInvalido(f"a operacao {op} nao aceita {sorted(argumentos)}")
        if op == "estado":
            return ok(op, estado(instancia))
        resultado = migrar(instancia)
        print(f"[compras-migracao] versao {resultado['versao_antes']} -> {resultado['versao']}, "
              f"aplicadas {resultado['aplicadas']}, cadastro {resultado['cadastro']}", flush=True)
        return ok(op, resultado)
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem senha
        resposta = falha(op, erro)
        print(f"[compras-migracao] {resposta['op']}: {resposta['erro']}", file=sys.stderr, flush=True)
        return resposta
