"""A volta da troca do item (scripts/desfaz_o_banco_ate_a_0076.sql), no Postgres de teste.

Para que serve: sem a tabela da troca, ninguém sabe o que era do item de antes. Aqui se prova que o banco fica igual ao da 0076, que o estudo, o modelo e os dados do item de antes não reaparecem para quem lê sem
conhecer a troca, que o que foi feito depois dela fica, e que todo texto de gente que saiu está na cópia."""
import shutil
from pathlib import Path

import psycopg
import pytest

from contato import db
from contato.lambdas import compras_banco
from tests.test_banco_na_frente import _retrato
from tests.test_compra_em_andamento import (  # noqa: F401
    abrir,
    banco,
    certo,
    escolher,
    escrever,
    piloto,
    ponto,
    quem,
)
from tests.test_forma_da_compra import PORQUE, _banco_do_teste  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401
from tests.test_troca_do_item import cancelar, completar, ler, na_justificativa, rascunhar, trocar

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


def test_o_estudo_e_os_dados_do_item_de_antes_nao_reaparecem_e_os_textos_ficam_na_copia(quem, site, banco):  # noqa: F811
    eu, copia = quem["saude"], banco.execute("SELECT current_schema() AS e").fetchone()["e"] + "_copia_da_0077"
    # a primeira compra parou logo depois da troca. A segunda já tem o estudo do item novo. A terceira é a sem estudo, a quarta não teve troca, e a quinta foi cancelada
    parada, seguiu, sem_estudo, intacta, cancelada = abrir(eu), abrir(eu), na_justificativa(eu), abrir(eu), abrir(eu)
    for compra in (parada, seguiu, intacta):
        completar(eu, compra)
        escolher(eu, compra)
        escrever(eu, compra, "estudo_tecnico", "O estudo da cadeira.")
    parte = certo("documento.ler", usuario_id=eu, processo_id=parada, tipo="estudo_tecnico")["partes"][0]
    certo("documento.corrigir_parte", usuario_id=eu, processo_id=parada, tipo="estudo_tecnico", ordem=1, texto="O que ela corrigiu.", sobre=parte["id"])
    rascunhar(eu, parada, motivo="O que ela não confirmou.")
    for compra in (parada, seguiu, sem_estudo):
        trocar(eu, compra, texto="maca hospitalar")
    completar(eu, seguiu, "A maca atende o posto novo.")
    escolher(eu, seguiu)
    novo = escrever(eu, seguiu, "estudo_tecnico", "O estudo da maca.")
    cancelar(eu, cancelada)
    igual = ler(eu, intacta)
    banco.execute("DELETE FROM schema_version WHERE versao > 78")          # a migração que vier depois não muda esta prova
    try:
        banco.execute(DESFAZ)
        for compra in (parada, sem_estudo):          # quem lê agora não acha troca nenhuma, como o código de antes
            c = ler(eu, compra)
            assert c["trocas"] == [] and c["modelo"] is None and c["documentos"] == {} and c["andamentos"] == [] and ponto(eu, compra)["momento"] == "escolher"
            assert [i["texto"] for i in c["itens"]] == ["maca hospitalar"] and not c["campos"].get("estudo-tecnico") and c["forma"].get("do_sistema") is None
            pedido = certo("complemento.ler", usuario_id=eu, processo_id=compra)["pedido"]
            assert "cadeira" not in str(pedido) and "não confirmou" not in str(pedido) and not pedido["motivo"]["confirmado"]
            assert "maca hospitalar" in site.pagina("saude", "/compra", f"processo={compra}")
        c = ler(eu, seguiu)
        assert c["documentos"]["estudo_tecnico"]["id"] == novo and c["modelo"] and c["pedido"]["motivo"]["motivo"] == "A maca atende o posto novo." and ponto(eu, seguiu)["momento"] == "conferir"
        depois = ler(eu, intacta)
        assert {k: depois[k] for k in ("documentos", "modelo", "pedido", "itens", "campos", "andamentos")} == {k: igual[k] for k in ("documentos", "modelo", "pedido", "itens", "campos", "andamentos")}
        assert not ler(eu, cancelada)["cancelada"]
        na_copia = lambda sql: [l[0] for l in banco.execute(sql.format(f'"{copia}"')).fetchall()]  # noqa: E731
        assert "O que ela corrigiu." in na_copia("SELECT texto FROM {}.parte_do_documento WHERE por = 'pessoa'")
        assert na_copia("SELECT campos ->> 'motivo' FROM {}.rascunho_do_complemento WHERE campos <> '{{}}'") == ["O que ela não confirmou."]
        assert PORQUE in na_copia("SELECT valor FROM {}.campo_da_compra") and len(na_copia("SELECT id FROM {}.troca_do_item")) == 3
        assert any("cadeira" in str(v) for v in na_copia("SELECT valor FROM {}.complemento_do_pedido WHERE confirmado AND assunto = 'motivo'"))
    finally:
        banco.execute(f'DROP SCHEMA IF EXISTS "{copia}" CASCADE')
