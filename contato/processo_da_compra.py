"""O processo de cada compra, do pedido da secretaria até a assinatura (item 0.5 do fluxo da compra, 19/12/2026).

Entrada: o usuário que age (o id que o login devolveu), o processo e o que ele faz com ele.
Processamento: o processo nasce na etapa do pedido e anda por movimentos. O avanço leva a uma etapa posterior, que quem
chama diz qual é, porque a compra direta não passa por todas. A devolução leva a uma etapa anterior e só existe com motivo. A
assinatura fecha a última etapa, e depois dela o processo não anda mais. Nenhum movimento é apagado nem corrigido. O setor
central liga ao processo a compra que saiu no portal (compra_publicada_do_orgao).
Saída: o processo com a etapa em que está, o histórico com a data de cada movimento e o motivo de cada devolução, e as compras
publicadas que saíram dele.

Toda leitura e toda escrita acontecem em nome do usuário, com a regra de acesso por linha do banco (acesso_do_piloto.py): o
processo de outra secretaria responde igual ao processo que não existe. As tabelas são da migração 0014 do banco do piloto, e as
operações processo.* ficam na função do banco (contato/lambdas/compras_banco.py). Qual papel pode mover em cada etapa ainda não
está decidido (passos 6.2 e 9.1.1): hoje quem vê o processo pode mover, e o movimento guarda quem foi.
"""
from __future__ import annotations

from typing import Any

import psycopg

from contato import acesso_do_piloto, db

TAMANHO_DA_REFERENCIA = 80
TAMANHO_DO_TITULO = 300
TAMANHO_DO_MOTIVO = 2000
FORA_DO_ALCANCE = "processo fora do alcance do usuario"  # a mesma frase para o de outra secretaria e o que não existe
COLUNAS_DA_COMPRA = ("chave_origem", "unidade", "ano_da_compra", "numero_da_compra", "processo", "modalidade_nome", "objeto",
                     "valor_estimado", "valor_final", "situacao", "cancelada", "publicada_em", "link_do_portal")


class ProcessoInvalido(ValueError):
    """Pedido que a regra do processo recusa: etapa fora da ordem, devolução sem motivo, processo fora do alcance."""


def _campo(nome: str, valor: Any, maximo: int) -> str:
    if not isinstance(valor, str) or not 1 <= len(valor.strip()) <= maximo:
        raise ProcessoInvalido(f"{nome} tem de ser um texto de 1 a {maximo} caracteres")
    return valor.strip()


def abrir(con: db.Conexao, usuario_id: int, *, sistema: str, secretaria: str, referencia: str, titulo: str) -> dict[str, Any]:
    """Abre o processo de uma secretaria, na etapa do pedido. A secretaria abre o dela, e o setor central abre por qualquer uma."""
    referencia = _campo("referencia", referencia, TAMANHO_DA_REFERENCIA)
    titulo = _campo("titulo", titulo, TAMANHO_DO_TITULO)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        onde = a.execute("SELECT si.id AS sistema_id, se.id AS secretaria_id FROM sistema si, secretaria se "
                         "WHERE si.slug = %s AND se.slug = %s", (sistema, secretaria)).fetchone()
        if onde is None:
            raise ProcessoInvalido("sistema ou secretaria fora do alcance do usuario")
        novo = a.execute(
            "INSERT INTO processo (sistema_id, secretaria_id, referencia, titulo, criado_em) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (sistema_id, secretaria_id, referencia) DO NOTHING RETURNING id",
            (onde["sistema_id"], onde["secretaria_id"], referencia, titulo, db.agora_iso())).fetchone()
        if novo is None:
            raise ProcessoInvalido("a secretaria ja tem um processo com essa referencia")
    return {"id": novo["id"], "etapa": acesso_do_piloto.ETAPA_INICIAL}


def _mover(con: db.Conexao, usuario_id: int, processo_id: int, tipo: str, para_etapa: str | None, motivo: str | None) -> dict[str, Any]:
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        atual = a.execute(f"SELECT m.tipo, e.slug, e.passo FROM {acesso_do_piloto.TABELAS_DO_PROCESSO} WHERE p.id = %s",
                          (processo_id,)).fetchone()
        if atual is None:
            raise ProcessoInvalido(FORA_DO_ALCANCE)
        if atual["tipo"] == "assinatura":
            raise ProcessoInvalido("o processo ja foi assinado e nao anda mais")
        passos = {l["slug"]: l["passo"] for l in a.execute("SELECT slug, passo FROM etapa_do_processo").fetchall()}
        if tipo == "assinatura":
            para_etapa = atual["slug"]
            if atual["passo"] != max(passos.values()):
                raise ProcessoInvalido("so a ultima etapa recebe a assinatura")
        elif para_etapa not in passos:
            raise ProcessoInvalido(f"etapa fora da lista: {sorted(passos, key=passos.__getitem__)}")
        elif tipo == "avanco" and passos[para_etapa] <= atual["passo"]:
            raise ProcessoInvalido(f"o processo esta em {atual['slug']}, e o avanco so leva a uma etapa posterior")
        elif tipo == "devolucao" and passos[para_etapa] >= atual["passo"]:
            raise ProcessoInvalido(f"o processo esta em {atual['slug']}, e a devolucao so leva a uma etapa anterior")
        feito_em = db.agora_iso()
        a.execute("INSERT INTO movimento_do_processo (processo_id, tipo, de_etapa, para_etapa, motivo, usuario_id, feito_em) "
                  "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                  (processo_id, tipo, atual["slug"], para_etapa, motivo, usuario_id, feito_em))
    return {"id": processo_id, "etapa": para_etapa, "feito_em": feito_em}


def avancar(con: db.Conexao, usuario_id: int, processo_id: int, para_etapa: str) -> dict[str, Any]:
    return _mover(con, usuario_id, processo_id, "avanco", para_etapa, None)


def devolver(con: db.Conexao, usuario_id: int, processo_id: int, para_etapa: str, motivo: str) -> dict[str, Any]:
    return _mover(con, usuario_id, processo_id, "devolucao", para_etapa, _campo("motivo", motivo, TAMANHO_DO_MOTIVO))


def assinar(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any]:
    return _mover(con, usuario_id, processo_id, "assinatura", None, None)


def ligar_compra(con: db.Conexao, usuario_id: int, processo_id: int, chave_compra: str) -> dict[str, Any]:
    """Liga ao processo a compra que saiu no portal, pela chave dela. Só o setor central liga. Repetir a ligação não muda nada."""
    try:
        with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
            if a.execute("SELECT 1 FROM processo WHERE id = %s", (processo_id,)).fetchone() is None:
                raise ProcessoInvalido(FORA_DO_ALCANCE)
            entrou = a.execute(
                "INSERT INTO compra_publicada_do_processo (processo_id, chave_compra, usuario_id, ligada_em) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT (processo_id, chave_compra) DO NOTHING RETURNING processo_id",
                (processo_id, chave_compra, usuario_id, db.agora_iso())).fetchone()
    except psycopg.errors.InsufficientPrivilege:
        raise ProcessoInvalido("so o setor central liga a compra publicada ao processo") from None
    except psycopg.errors.ForeignKeyViolation:
        raise ProcessoInvalido("compra publicada fora do banco") from None
    return {"id": processo_id, "chave_compra": chave_compra, "nova": entrou is not None}


def ler(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any] | None:
    """O processo que o usuário pode ver, com a etapa, o histórico e as compras publicadas. Fora do alcance dele devolve None.
    As compras são lidas depois, pelas chaves que a regra de acesso deixou passar, como na busca do piloto."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        processo = v.execute(
            f"SELECT {acesso_do_piloto.COLUNAS_DO_PROCESSO}, si.slug AS sistema FROM {acesso_do_piloto.TABELAS_DO_PROCESSO} "
            "JOIN sistema si ON si.id = p.sistema_id WHERE p.id = %s", (processo_id,)).fetchone()
        if processo is None:
            return None
        historico = [dict(l) for l in v.execute(
            "SELECT tipo, de_etapa, para_etapa, motivo, feito_em FROM movimento_do_processo WHERE processo_id = %s ORDER BY id",
            (processo_id,)).fetchall()]
        ligadas = {l["chave_compra"]: l["ligada_em"] for l in v.execute(
            "SELECT chave_compra, ligada_em FROM compra_publicada_do_processo WHERE processo_id = %s", (processo_id,)).fetchall()}
    compras = con.execute(f"SELECT {', '.join(COLUNAS_DA_COMPRA)} FROM compra_publicada_do_orgao WHERE chave_origem = ANY(%s) "
                          "ORDER BY publicada_em, chave_origem", (list(ligadas),)).fetchall()
    return {"processo": dict(processo), "historico": historico,
            "compras_publicadas": [{**dict(c), "ligada_em": ligadas[c["chave_origem"]]} for c in compras]}
