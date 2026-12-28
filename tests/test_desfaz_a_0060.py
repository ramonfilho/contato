"""Desfazer a migração 0060 (scripts/desfaz_a_migracao_0060.sql) avisa, guarda a lista das contas apagadas e não traz nenhuma de volta (27/12/2026)."""
from pathlib import Path

import psycopg
import pytest

from contato import acesso_do_piloto as acesso

from tests.test_apagar_conta import NOME, _apaga, _outra_conta, compra, pessoa  # noqa: F401 - a compra com o nome da pessoa em todo lugar
from tests.test_registro_de_acesso import _id, _pede, con  # noqa: F401 - a mesma prefeitura de teste

RAIZ = Path(__file__).resolve().parents[1]
DESFAZ = (RAIZ / "scripts/desfaz_a_migracao_0060.sql").read_text(encoding="utf-8")
MIGRACAO = next((RAIZ / "contato/migracoes_compras").glob("0060_*.sql")).read_text(encoding="utf-8")


def _estado(con):  # noqa: F811
    return [dict(l) for t in ("usuario", "fim_do_teste", "registro_de_acesso", "parte_do_documento") for l in con.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall()]      # noqa: S608


def test_desfazer_avisa_guarda_a_lista_e_a_conta_continua_apagada(con, pessoa, compra):  # noqa: F811
    _outra_conta(con, NOME, "outro@teste.invalid")
    _apaga(con, pessoa)
    con.execute("INSERT INTO fim_do_teste (prefeitura_id, terminou_em) SELECT prefeitura_id, current_date FROM usuario WHERE id = %s", (pessoa,))
    antes, avisos = _estado(con), []
    con.add_notice_handler(lambda a: avisos.append(a.message_primary))
    con.execute(DESFAZ)
    assert any(f"usuario {pessoa}." in a for a in avisos) and _estado(con) == antes      # a lista, o registro e o fim do teste ficam
    with pytest.raises(psycopg.errors.CheckViolation):      # a tela de antes tenta desbloquear
        con.execute("UPDATE usuario SET acesso_bloqueado_em = NULL WHERE id = %s", (pessoa,))
    con.execute(MIGRACAO)
    assert _estado(con) == antes and acesso.usuario_por_id(con, pessoa) is None
    assert [n["conta"] for n in acesso.nomes_que_ficaram(con, _id(con, "central"))] == [pessoa]


def test_quem_tirou_as_colunas_na_mao_tambem_nao_traz_a_conta_de_volta(con, pessoa, compra):  # noqa: F811
    _apaga(con, pessoa)
    con.execute(DESFAZ)
    con.execute("ALTER TABLE usuario DROP COLUMN apagada_em, DROP COLUMN homonimo_saiu, DROP COLUMN nome_que_ficou")
    con.execute("UPDATE usuario SET acesso_bloqueado_em = NULL, senha_hash = 'reaberta' WHERE id = %s", (pessoa,))
    con.execute(MIGRACAO)
    volta = con.execute("SELECT apagada_em, acesso_bloqueado_em, senha_hash FROM usuario WHERE id = %s", (pessoa,)).fetchone()
    assert volta["apagada_em"] and volta["acesso_bloqueado_em"] and volta["senha_hash"] == "conta-apagada" and acesso.usuario_por_id(con, pessoa) is None
    assert con.execute("SELECT count(*) AS n FROM usuario WHERE apagada_em IS NOT NULL").fetchone()["n"] == 1      # e só ela
