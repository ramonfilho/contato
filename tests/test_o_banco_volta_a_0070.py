"""O banco do piloto volta da 0072 para a 0070 sem perder o que alguém escreveu (28/12/2026, lote 37).

Para que serve: scripts/desfaz_o_banco_ate_a_0070.sql é a volta do banco do lote 37. Aqui se prova que o banco fica igual ao da 0070, que o rascunho de Complete o pedido e o envio guardado são
copiados antes de as tabelas saírem, que a cópia volta pelas linhas escritas no próprio roteiro, e que ele para sem mudar nada quando o banco está em outra versão ou em uso."""
import shutil
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg
import pytest
from psycopg.types.json import Jsonb

from contato import acesso_do_piloto, db
from contato.lambdas import compras_banco, compras_migracao
from tests.test_banco_na_frente import _retrato

DESFAZ = (Path(__file__).resolve().parents[1] / "scripts" / "desfaz_o_banco_ate_a_0070.sql").read_text(encoding="utf-8")
RASCUNHO = "INSERT INTO rascunho_do_complemento (processo_id, usuario_id, campos, chegou, gravado_em) VALUES (%s, %s, %s, %s, '2026-12-28T06:00:00+00:00')"
RASCUNHOS = "SELECT processo_id, usuario_id, campos, chegou, gravado_em FROM {}rascunho_do_complemento ORDER BY chegou"
ENVIOS = "SELECT chave, resposta, feito_em FROM {}envio_da_tela ORDER BY chave"


@pytest.fixture
def na_0070(novo_banco_url, tmp_path):
    """A conexão com um banco na 0070, as pastas que vão até a 0070, a 0071 e a 0072, a URL e o esquema da cópia."""
    pastas = {}
    for teto in (70, 71, 72):
        pastas[teto] = tmp_path / str(teto)
        pastas[teto].mkdir()
        for arquivo in compras_banco.PASTA.glob("*.sql"):
            if int(arquivo.name[:4]) <= teto:
                shutil.copy(arquivo, pastas[teto] / arquivo.name)
    url = novo_banco_url()
    con = db.conectar("compras", url, pasta_migracoes=pastas[70])
    copia = con.execute("SELECT current_schema() AS e").fetchone()["e"] + "_copia_da_0072"
    papel = f"compras_app_{uuid.uuid4().hex[:10]}"
    compras_migracao.conceder(con, "senha-so-do-teste", papel)
    yield con, pastas, url, copia, papel
    con.execute("RESET ROLE")
    con.execute(f'DROP SCHEMA IF EXISTS "{copia}" CASCADE')
    con.execute(f'DROP OWNED BY "{papel}"')
    con.execute(f'DROP ROLE "{papel}"')
    con.close()


def _duas_compras_e_duas_pessoas(con) -> tuple[list[int], list[int]]:
    um = lambda sql, *valores: con.execute(sql, valores).fetchone()["id"]  # noqa: E731
    acesso_do_piloto.semear_cadastro(con, acesso_do_piloto.carregar_cadastro())
    secretaria, sistema = um("SELECT min(id) AS id FROM secretaria"), um("SELECT min(id) AS id FROM sistema")
    pessoas = [um("INSERT INTO usuario (prefeitura_id, email, nome, senha_hash, papel, secretaria_id) SELECT prefeitura_id, %s, 'Prova', 'x', 'secretaria', id FROM secretaria WHERE id = %s RETURNING id",
                  f"prova{n}@teste.invalid", secretaria) for n in (1, 2)]
    compras = [um("INSERT INTO processo (sistema_id, secretaria_id, referencia, titulo, criado_em, aberto_por) VALUES (%s, %s, %s, 'Prova', 'x', %s) RETURNING id",
                  sistema, secretaria, f"P-{n}", pessoas[0]) for n in (1, 2)]
    return compras, pessoas


def _lidos(con, sql: str, copia: str = "") -> list[tuple]:
    return [tuple(linha) for linha in con.execute(sql.format(f'"{copia}".' if copia else "")).fetchall()]


def _devolve(con, copia: str) -> None:
    """As linhas do próprio roteiro, entre PARA DEVOLVER e FIM DA DEVOLUÇÃO, com o nome do esquema deste teste."""
    linhas = DESFAZ.split("-- PARA DEVOLVER")[1].split("-- FIM DA DEVOLUÇÃO")[0].splitlines()[1:]
    con.execute("\n".join(linha.removeprefix("--") for linha in linhas).replace("public_copia_da_0072", f'"{copia}"'))


def test_o_banco_fica_igual_ao_da_0070_e_sobe_de_novo(na_0070):
    con, pastas, _, _, papel = na_0070
    antes = _retrato(con)
    assert db.migrar(con, pastas[72]) == [71, 72]
    compras_migracao.conceder(con, "senha-so-do-teste", papel)
    depois = _retrato(con)
    assert antes < depois                                              # as duas só acrescentam
    con.execute(DESFAZ)
    assert db.versao_atual(con) == 70 and _retrato(con) == antes
    assert db.migrar(con, pastas[72]) == [71, 72]
    compras_migracao.conceder(con, "senha-so-do-teste", papel)
    assert _retrato(con) == depois


def test_o_que_a_pessoa_escreveu_e_copiado_e_volta(na_0070):
    con, pastas, _, copia, papel = na_0070
    db.migrar(con, pastas[72])
    (compra, some), (ana, bia) = _duas_compras_e_duas_pessoas(con)
    for n, (qual, quem) in enumerate([(compra, ana), (compra, bia), (some, ana), (some, bia)], 1):
        con.execute(RASCUNHO, (qual, quem, Jsonb({"motivo": f"Texto {n} com acento é aspas ' e \""}), n))
    con.execute("INSERT INTO envio_da_tela (chave, resposta) VALUES (%s, %s), (%s, NULL)", ("a" * 64, Jsonb({"ok": True}), "b" * 64))
    rascunhos, envios, avisos = _lidos(con, RASCUNHOS), _lidos(con, ENVIOS), []
    con.add_notice_handler(lambda aviso: avisos.append(aviso.message_primary))
    con.execute(DESFAZ)
    assert _lidos(con, RASCUNHOS, copia) == rascunhos and _lidos(con, ENVIOS, copia) == envios
    assert avisos[-1] == f"o banco voltou para a 0070. Copiados para o esquema {copia}: 4 rascunhos e 2 envios guardados"
    compras_migracao.conceder(con, "senha-so-do-teste", papel)         # a publicação seguinte dá as permissões outra vez, e a cópia continua fechada
    for quem in (papel, "compras_acesso"):
        con.execute(f'SET ROLE "{quem}"')
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            _lidos(con, RASCUNHOS, copia)
        con.execute("RESET ROLE")

    db.migrar(con, pastas[72])
    con.execute(RASCUNHO, (compra, bia, Jsonb({"motivo": "o que ela escreveu depois"}), 9))
    con.execute("DELETE FROM processo WHERE id = %s", (some,))
    _devolve(con, copia)
    assert _lidos(con, RASCUNHOS) == [rascunhos[0], (compra, bia, {"motivo": "o que ela escreveu depois"}, 9, "2026-12-28T06:00:00+00:00")] and _lidos(con, ENVIOS) == envios
    assert con.execute("SELECT to_regnamespace(%s) IS NULL AS saiu", (copia,)).fetchone()["saiu"]


def test_a_segunda_volta_junta_as_copias_e_a_conta_apagada_fica_de_fora(na_0070):
    con, pastas, _, copia, _ = na_0070
    db.migrar(con, pastas[72])
    (compra, _), (ana, bia) = _duas_compras_e_duas_pessoas(con)
    con.execute(RASCUNHO, (compra, bia, Jsonb({"motivo": "de quem saiu"}), 1))
    con.execute(RASCUNHO, (compra, ana, Jsonb({"motivo": "primeiro"}), 2))
    con.execute(DESFAZ)
    db.migrar(con, pastas[72])
    con.execute(RASCUNHO, (compra, ana, Jsonb({"motivo": "segundo"}), 3))
    con.execute(DESFAZ)
    assert [linha[2]["motivo"] for linha in _lidos(con, RASCUNHOS, copia)] == ["de quem saiu", "primeiro", "segundo"]
    db.migrar(con, pastas[72])
    con.execute("UPDATE usuario SET acesso_bloqueado_em = 'x', senha_hash = 'conta-apagada', apagada_em = 'x' WHERE id = %s", (bia,))
    _devolve(con, copia)
    assert [(linha[1], linha[2]["motivo"]) for linha in _lidos(con, RASCUNHOS)] == [(ana, "segundo")]


@pytest.mark.parametrize("versao", [70, 71, 73])
def test_so_aceita_o_banco_na_0072(na_0070, versao):
    con, pastas, _, copia, _ = na_0070
    db.migrar(con, pastas[min(versao, 72)])
    if versao == 73:
        con.execute("INSERT INTO schema_version (versao, nome, aplicada_em, pacote) VALUES (73, 'a seguinte', 'x', 'x')")
    antes = _retrato(con)
    with pytest.raises(psycopg.errors.RaiseException, match="nao esta na 0072"):
        con.execute(DESFAZ)
    assert db.versao_atual(con) == versao and _retrato(con) == antes
    assert con.execute("SELECT to_regnamespace(%s) IS NULL AS nada", (copia,)).fetchone()["nada"]


def test_desiste_em_5_segundos_se_alguem_estiver_usando(na_0070):
    con, pastas, url, copia, _ = na_0070
    db.migrar(con, pastas[72])
    antes = _retrato(con)
    with psycopg.connect(url) as outra:
        outra.execute("SELECT count(*) FROM processo")                 # uma consulta aberta na lista das compras já segura a volta
        comeco = time.monotonic()
        with pytest.raises(psycopg.errors.LockNotAvailable):
            con.execute(DESFAZ)
        assert 4 < time.monotonic() - comeco < 15
        outra.rollback()
    assert db.versao_atual(con) == 72 and _retrato(con) == antes
    assert con.execute("SELECT to_regnamespace(%s) IS NULL AS nada", (copia,)).fetchone()["nada"]


def test_o_rascunho_gravado_na_ultima_hora_entra_na_copia(na_0070):
    """A volta começa com a gravação de alguém ainda aberta. Ela espera, e copia o que essa pessoa gravou, em vez de copiar antes e apagar depois."""
    con, pastas, url, copia, _ = na_0070
    db.migrar(con, pastas[72])
    (compra, _), (ana, _) = _duas_compras_e_duas_pessoas(con)
    with psycopg.connect(url) as outra, psycopg.connect(url, autocommit=True) as olho, ThreadPoolExecutor(1) as fora:
        outra.execute(RASCUNHO, (compra, ana, Jsonb({"motivo": "na última hora"}), 1))
        volta = fora.submit(con.execute, DESFAZ)
        fim = time.monotonic() + 4
        while not olho.execute("SELECT 1 FROM pg_locks WHERE pid = %s AND NOT granted", (con.info.backend_pid,)).fetchone():
            assert time.monotonic() < fim, "a volta nao esperou a gravacao aberta"
            time.sleep(0.05)
        outra.commit()
        volta.result(timeout=20)
    assert db.versao_atual(con) == 70 and [linha[2] for linha in _lidos(con, RASCUNHOS, copia)] == [{"motivo": "na última hora"}]
