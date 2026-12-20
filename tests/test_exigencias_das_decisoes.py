"""As exigências que vêm das decisões dos tribunais de contas (item 0.1.5, 19/12/2026): o arquivo gerado, as contagens por
tribunal e por causa, o trecho de cada uma, a carga ao lado da lista da lei e dos decretos e o CHECK da origem no banco."""
from __future__ import annotations

import json
from collections import Counter

import psycopg
import pytest

from contato import db, exigencias_das_decisoes as gerador, exigencias_da_compra as lista
from contato.frases_das_decisoes import CLASSE_DOCUMENTO
from contato.lambdas import compras_banco

DECISOES = gerador.ler_decisoes()
EXIGENCIAS = lista.carregar_decisoes()
POR_TRIBUNAL = {"TCE-MG": 165, "TCU": 42}
POR_CAUSA = {
    "julgamento_habilitacao_desclassificacao": 27, "contrato_alteracao_execucao": 24, "planejamento_termo_de_referencia": 21,
    "restricao_de_competitividade_generica": 20, "qualificacao_tecnica": 17, "contratacao_direta_sem_requisito": 15,
    "pesquisa_de_precos_e_orcamento": 13, "registro_de_precos_inadequado": 10, "parcelamento_do_objeto": 9,
    "modalidade_ou_criterio_de_julgamento": 8, "publicidade_e_prazos": 8, "direcionamento_ou_fraude": 7,
    "documentos_de_habilitacao": 7, "pagamento_ordem_cronologica": 6, "marca_amostra_exigencia": 5,
    "descumprimento_de_determinacao": 5, "qualificacao_economica": 3, "fracionamento_de_despesa": 1, "restricao_geografica": 1,
}


def test_o_gerador_reproduz_o_arquivo_do_repositorio_byte_a_byte():
    assert gerador.em_jsonl(gerador.montar(DECISOES)) == lista.DECISOES_PADRAO.read_text(encoding="utf-8")


def test_207_exigencias_165_do_tce_mg_e_42_do_tcu():
    assert len(EXIGENCIAS) == 207
    assert dict(Counter(e["tribunal"] for e in EXIGENCIAS)) == POR_TRIBUNAL
    assert dict(Counter(d["tribunal"] for d in DECISOES)) == POR_TRIBUNAL


def test_a_contagem_por_causa_bate_com_a_do_levantamento():
    assert sum(POR_CAUSA.values()) == 207
    assert dict(Counter(d["causa_id"] for d in DECISOES)) == POR_CAUSA
    assert set(CLASSE_DOCUMENTO) == set(POR_CAUSA)


def test_cada_decisao_da_entrada_foi_lida_por_pessoa_e_nenhuma_veio_de_regra():
    # a entrada só tem decisão com como_causa = leitura: o arquivo é o que a tabela devolve com so_lidas_por_pessoa
    assert all(d["causa"].strip() and d["causa_id"] for d in DECISOES)
    assert len({(d["tribunal"], d["numero"], d["chave"]) for d in DECISOES}) == 207
    assert all(e["conferencia"] == "pessoa" for e in EXIGENCIAS)


def test_nenhuma_exigencia_fica_sem_trecho_nem_sem_link():
    assert all(e["trecho"].strip() and e["link"].startswith("https://") for e in EXIGENCIAS)
    assert {e["trecho"] for e in EXIGENCIAS} == {d["trecho"] for d in DECISOES}


def test_o_artigo_so_entra_quando_a_decisao_cita_e_a_lei_antiga_fica_marcada():
    citam = {d["chave"]: d["artigo"] for d in DECISOES if d["artigo"]}
    assert len(citam) == 46
    for e, d in zip(EXIGENCIAS, DECISOES, strict=True):
        if d["artigo"]:
            assert e["artigo"].startswith(d["artigo"].strip())
            assert ("lei antiga" in e["artigo"]) == ("8.666" in d["artigo"])
        else:
            assert e["artigo"] == "não citado"
    assert sum("lei antiga" in e["artigo"] for e in EXIGENCIAS) == 10


def test_quando_se_aplica_sempre_so_sem_condicao():
    assert {e["quando_se_aplica"] for e in EXIGENCIAS} <= set(lista.QUANDO)
    assert all((e["quando_se_aplica"] == "sempre") == (e["condicao"] is None) for e in EXIGENCIAS)


def test_a_lista_da_lei_e_dos_decretos_continua_com_444_e_nao_aceita_decisao():
    assert len(lista.carregar()) == 444
    with pytest.raises(lista.ListaInvalida):
        lista._ler(lista.DECISOES_PADRAO, lista.CAMPOS, lista.NORMAS)


def test_o_tribunal_tem_de_ser_o_da_norma(tmp_path):
    ruim = {**EXIGENCIAS[0], "tribunal": "TCU"}
    arquivo = tmp_path / "x.jsonl"
    arquivo.write_text(json.dumps(ruim, ensure_ascii=False) + "\n", encoding="utf-8")
    with pytest.raises(lista.ListaInvalida):
        lista.carregar_decisoes(arquivo)


# ---------- a carga no banco ----------

@pytest.fixture
def con(banco_url):
    conexao = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield conexao
    conexao.close()


def _gravar_as_duas(con):
    da_lei = lista.gravar(con, lista.carregar())
    das_decisoes = lista.gravar(con, EXIGENCIAS, lista.CAMPOS_DECISAO, lista.NORMAS_DAS_DECISOES)
    return da_lei, das_decisoes


def test_as_duas_listas_juntas_ficam_com_444_mais_207_e_uma_nao_retira_a_outra(con):
    da_lei, das_decisoes = _gravar_as_duas(con)
    assert da_lei == {"exigencias": 444, "novas": 444, "mudadas": 0, "retiradas": 0}
    assert das_decisoes == {"exigencias": 207, "novas": 207, "mudadas": 0, "retiradas": 0}
    ativas = con.execute("SELECT norma, count(*) AS n FROM exigencia_do_documento_da_compra WHERE retirada_em IS NULL "
                         "GROUP BY norma").fetchall()
    assert {a["norma"]: a["n"] for a in ativas}["decisao_tce_mg"] == 165
    assert {a["norma"]: a["n"] for a in ativas}["decisao_tcu"] == 42
    assert sum(a["n"] for a in ativas if a["norma"] in ("lei", "decreto")) == 444
    # carregar de novo, em qualquer ordem, não muda nem retira nada
    assert lista.gravar(con, EXIGENCIAS, lista.CAMPOS_DECISAO, lista.NORMAS_DAS_DECISOES)["retiradas"] == 0
    assert lista.gravar(con, lista.carregar()) == {"exigencias": 444, "novas": 0, "mudadas": 0, "retiradas": 0}


def test_decisao_que_sai_do_arquivo_e_retirada_sem_tocar_na_lei(con):
    _gravar_as_duas(con)
    resultado = lista.gravar(con, EXIGENCIAS[:-1], lista.CAMPOS_DECISAO, lista.NORMAS_DAS_DECISOES)
    assert resultado["retiradas"] == 1
    assert con.execute("SELECT count(*) AS n FROM exigencia_do_documento_da_compra WHERE retirada_em IS NULL "
                       "AND norma IN ('lei', 'decreto')").fetchone()["n"] == 444


@pytest.mark.parametrize("mudanca", [
    pytest.param({"tribunal": None}, id="decisao sem tribunal"),
    pytest.param({"link": None}, id="decisao sem link"),
    pytest.param({"tribunal": "TCU"}, id="tribunal de outra norma"),
    pytest.param({"norma": "lei"}, id="lei com tribunal e link"),
])
def test_o_banco_recusa_a_origem_fora_da_regra(con, mudanca):
    base = {**EXIGENCIAS[0], **mudanca}
    colunas = ", ".join(lista.CAMPOS_DECISAO)
    marcas = ", ".join(["%s"] * (len(lista.CAMPOS_DECISAO) + 2))
    with pytest.raises(psycopg.errors.CheckViolation):
        con.execute(f"INSERT INTO exigencia_do_documento_da_compra ({colunas}, gravada_em, atualizada_em) VALUES ({marcas})",
                    (*(base[c] for c in lista.CAMPOS_DECISAO), "2026-12-19", "2026-12-19"))
        con.commit()
