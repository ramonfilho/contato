"""A Lambda da migração do banco, dentro da rede privada da nuvem (decisão de 08/12/2026: a mudança de estrutura do
banco deixa de rodar do Mac e passa a rodar numa função dentro da VPC, chamada pela publicação do GitHub).

Entrada: o evento {"op": "estado"} ou {"op": "migrar"}, mandado pelo workflow de publicação
(.github/workflows/publica.yml) depois do terraform apply. A URL do usuário dono do banco vem da variável
CONTATO_<INSTANCIA>_BANCO_URL da própria função. Quem grava essa variável é um administrador, uma vez, com
scripts/aws/segredo_migracao.sh. Ela não entra no repositório. O Terraform não a escreve, mas lê a função a cada
plano, então o valor fica também no estado dele, no bucket privado e criptografado.
O que acontece:
  estado  abre o banco só para leitura e devolve a versão do esquema, as migrações que o pacote traz e quantas linhas
          cada tabela tem. Não muda nada.
  migrar  confere o portão (o pacote não pode trazer migração da lista RECUSADAS), abre o banco com o dono, aplica uma
          a uma as migrações acima da versão do banco (contato.db.migrar, cada uma na própria transação) e concede ao
          usuário restrito as permissões da carga (carga_mapa.permissoes.aplicar). Rodar de novo não muda nada.
Saída: {"ok": true, "op": ..., "resultado": {...}} ou {"ok": false, "op": ..., "erro": "..."}, sempre sem senha e sem o
endereço do banco. Falha nenhuma vira exceção da função: quem chama confere o campo ok.

O que depende de migração nova nasce atrás de chave desligada, porque o terraform apply troca a imagem do leitor
alguns segundos antes de esta função rodar. A chave liga numa PR seguinte, com a migração já aplicada.
"""
from __future__ import annotations

import os
import re
import sys

from psycopg import sql

from contato import config, db
from contato.lambdas import EventoInvalido, falha, instancia_do_ambiente, ok, operacao

OPERACOES = ("estado", "migrar")
PASTA = db.PASTA_MIGRACOES
PAPEL_RESTRITO = "contato_lambda"
SCRIPT_DO_SEGREDO = "scripts/aws/segredo_migracao.sh"

# Migração que nunca entra no banco da nuvem: a proposta de 02/12/2026 do ramo pausado captura/publicacao-contratos,
# que usa o mesmo número da 0006_publicacao da linha principal. O pacote que a trouxer é recusado antes de abrir o banco.
RECUSADAS = ("0006_contrato_publicado",)

_PADRAO_NOME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def migracoes_do_pacote() -> list[str]:
    """Os nomes dos arquivos de migração que este pacote traz, na ordem. Recusa o pacote com migração de RECUSADAS."""
    nomes = [arquivo.stem for _, _, arquivo in db.listar_migracoes(PASTA)]
    recusadas = sorted(set(nomes) & set(RECUSADAS))
    if recusadas:
        raise db.MigracaoInvalida(f"o pacote traz migracao que nunca entra no banco da nuvem: {recusadas}")
    return nomes


def _url_do_dono(instancia: str) -> str:
    variavel = f"CONTATO_{instancia.upper()}_BANCO_URL"
    if not os.environ.get(variavel):
        raise EventoInvalido(
            f"a funcao ainda nao tem a URL do usuario dono ({variavel}): um administrador roda {SCRIPT_DO_SEGREDO}"
        )
    return db.url_da_config(config.carregar(instancia))


def _usuario(con: db.Conexao) -> str:
    return str(con.execute("SELECT current_user").fetchone()[0])


def _linhas(con: db.Conexao) -> dict[str, int]:
    """Quantas linhas cada tabela do esquema tem. Só o número sai daqui, nunca o conteúdo."""
    contagem: dict[str, int] = {}
    for tabela in db.tabelas(con):
        consulta = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(tabela))
        contagem[tabela] = int(con.execute(consulta).fetchone()[0])
    return contagem


def estado(instancia: str) -> dict:
    pacote = migracoes_do_pacote()
    con = db.conectar_leitura(instancia, _url_do_dono(instancia))
    try:
        return {"versao": db.versao_atual(con), "pacote": pacote, "usuario": _usuario(con), "linhas": _linhas(con)}
    finally:
        con.close()


def migrar(instancia: str, papel: str, derivado: str | None) -> dict:
    # O carga_mapa.permissoes entra no zip pelo scripts/aws/montar_pacote_lambda.sh. O import fica aqui dentro para o
    # resto do pacote contato continuar sem depender do carga_mapa.
    from carga_mapa import permissoes

    pacote = migracoes_do_pacote()
    con = db.conectar(instancia, _url_do_dono(instancia), migrar_ao_abrir=False, pasta_migracoes=PASTA)
    try:
        antes = db.versao_atual(con)
        aplicadas = db.migrar(con, PASTA)
        esquema = str(con.execute("SELECT current_schema()").fetchone()[0])
        concedido = permissoes.aplicar(con, papel, esquema, derivado or permissoes.ESQUEMA_DERIVADO)
        return {
            "versao_antes": antes,
            "versao": db.versao_atual(con),
            "aplicadas": aplicadas,
            "pacote": pacote,
            "usuario": _usuario(con),
            "papel": papel,
            "permissoes": concedido,
            "tabelas": db.tabelas(con),
        }
    finally:
        con.close()


def _so_estes(op: str, argumentos: dict, permitidos: tuple[str, ...]) -> None:
    a_mais = sorted(set(argumentos) - set(permitidos))
    if a_mais:
        raise EventoInvalido(f"a operacao {op} nao aceita {a_mais}")


def _nome(argumentos: dict, chave: str, padrao: str | None) -> str | None:
    valor = argumentos.get(chave, padrao)
    if valor is None:
        return None
    if not isinstance(valor, str) or not _PADRAO_NOME.match(valor):
        raise EventoInvalido(f"{chave} tem de ser um nome simples do Postgres, em minusculas")
    return valor


def handler(evento: object, contexto: object = None) -> dict:
    op = evento.get("op") if isinstance(evento, dict) else None
    try:
        instancia = instancia_do_ambiente()
        op, argumentos = operacao(evento, OPERACOES)
        if op == "estado":
            _so_estes(op, argumentos, ())
            return ok(op, estado(instancia))
        _so_estes(op, argumentos, ("papel", "derivado"))
        papel = _nome(argumentos, "papel", PAPEL_RESTRITO)
        resultado = migrar(instancia, str(papel), _nome(argumentos, "derivado", None))
        print(
            f"[contato-migracao] versao {resultado['versao_antes']} -> {resultado['versao']}, "
            f"aplicadas {resultado['aplicadas']}, permissoes para {papel}",
            flush=True,
        )
        return ok(op, resultado)
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem senha
        resposta = falha(op, erro)
        print(f"[contato-migracao] {resposta['op']}: {resposta['erro']}", file=sys.stderr, flush=True)
        return resposta
