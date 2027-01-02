"""As migrações 0077 e 0078 sobem antes do código que as usa, e o roteiro scripts/desfaz_o_banco_ate_a_0076.sql as desfaz (02/01/2027)."""
import shutil
from pathlib import Path

import psycopg
import pytest

from contato import db
from contato.lambdas import compras_banco
from tests.test_banco_na_frente import _retrato

DESFAZ = (Path(__file__).resolve().parents[1] / "scripts" / "desfaz_o_banco_ate_a_0076.sql").read_text(encoding="utf-8")


def test_o_banco_fica_igual_ao_da_0076_e_sobe_de_novo(novo_banco_url, tmp_path):
    pastas = {}
    for teto in (76, 78):
        pastas[teto] = tmp_path / str(teto)
        pastas[teto].mkdir()
        for arquivo in compras_banco.PASTA.glob("*.sql"):
            if int(arquivo.name[:4]) <= teto:
                shutil.copy(arquivo, pastas[teto] / arquivo.name)
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=pastas[76])
    try:
        antes = _retrato(con)
        with pytest.raises(psycopg.errors.RaiseException, match="nao esta na 0078"):
            con.execute(DESFAZ)
        assert db.migrar(con, pastas[78]) == [77, 78]
        depois = _retrato(con)
        con.execute(DESFAZ)
        assert db.versao_atual(con) == 76 and _retrato(con) == antes
        assert db.migrar(con, pastas[78]) == [77, 78] and _retrato(con) == depois
    finally:
        con.execute("DO $c$ BEGIN EXECUTE format('DROP SCHEMA IF EXISTS %I CASCADE', current_schema() || '_copia_da_0077'); END $c$")
        con.close()
