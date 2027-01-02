"""As migrações 0081 e 0082 (a cópia das intenções de registro de preços, e a data da leitura de cada uma) sobem antes do código que as usa, e cada uma tem o roteiro que a desfaz (02/01/2027)."""
import shutil
from pathlib import Path

import psycopg
import pytest

from contato import db
from contato.lambdas import compras_banco
from tests.test_banco_na_frente import _retrato

DESFAZ = {n: (Path(__file__).resolve().parents[1] / "scripts" / f"desfaz_o_banco_ate_a_{n:04d}.sql").read_text(encoding="utf-8") for n in (80, 81)}
POE = ("INSERT INTO intencao_de_registro_de_precos (unidade, ano, sequencial, orgao, fim_em, itens, codigos, vista_em{mais}) "
       "VALUES (%s, 2026, 32, 'Um órgão', '2027-01-15', %s, %s, now(){valor})")
SEM_MAIS = POE.format(mais="", valor="")


@pytest.mark.parametrize("fica, mais", [(80, {"mais": ", titulo", "valor": ", 'Material'"}), (81, {"mais": ", lida_em", "valor": ", '2027-01-02'"})])
def test_sobe_desfaz_e_sobe_de_novo(novo_banco_url, tmp_path, fica, mais):
    pastas = {}
    for teto in (fica, fica + 1):
        pastas[teto] = tmp_path / str(teto)
        pastas[teto].mkdir()
        for arquivo in compras_banco.PASTA.glob("*.sql"):
            if int(arquivo.name[:4]) <= teto:
                shutil.copy(arquivo, pastas[teto] / arquivo.name)
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=pastas[fica])
    try:
        antes = _retrato(con)
        with pytest.raises(psycopg.errors.RaiseException, match=f"nao esta na {fica + 1:04d}"):
            con.execute(DESFAZ[fica])
        assert db.migrar(con, pastas[fica + 1]) == [fica + 1]
        con.execute(POE.format(**mais), ("925040", "[]", []))
        depois = _retrato(con)
        con.execute(DESFAZ[fica])
        assert db.versao_atual(con) == fica and _retrato(con) == antes
        assert db.migrar(con, pastas[fica + 1]) == [fica + 1] and _retrato(con) == depois
    finally:
        con.close()


def test_a_tabela_recusa_o_que_nao_fecha_e_quem_le_em_nome_da_pessoa_nao_a_alcanca(novo_banco_url):
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    try:
        for unidade, itens, codigos in (("92504", "[]", []), ("925040", None, ["material 1"])):
            with pytest.raises(psycopg.errors.CheckViolation):
                con.execute(SEM_MAIS, (unidade, itens, codigos))
        assert not con.execute("SELECT has_any_column_privilege('compras_acesso', 'intencao_de_registro_de_precos', 'SELECT') AS pode").fetchone()["pode"]
    finally:
        con.close()


def test_a_resposta_so_fecha_com_o_que_foi_visto(novo_banco_url):
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    try:
        for achadas, resposta, qual in (("[]", "nao", None), ('[{"qual": "x"}]', "entrar", None), ('[{"qual": "x"}]', "nao", "x"), ('[{"qual": "x"}]', None, "x"), ("{}", None, None)):
            with pytest.raises(psycopg.errors.CheckViolation):
                con.execute("INSERT INTO consulta_as_intencoes (processo_id, codigos, copiada_em, achadas, resposta, qual, usuario_id, gravada_em) VALUES (1, '{}', now(), %s, %s, %s, 1, 'x')",
                            (achadas, resposta, qual))
    finally:
        con.close()
