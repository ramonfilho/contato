"""O texto da Lei 14.133 e dos decretos de Contagem por artigo (item 0.1.6, 19/12/2026).

A amostra de tests/fixtures/normas_por_artigo_amostra.jsonl.txt tem 37 linhas copiadas do normas_por_artigo.jsonl real: as 13
famílias de artigo com mais de uma versão, os vetados, os revogados e alguns artigos comuns. Os testes que precisam do arquivo
inteiro (708 linhas) e dos originais (l14133.htm e os decretos em .md) pulam quando eles não estão no Mac. Banco: o Postgres de teste.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

import pytest

from contato import db
from contato import normas_por_artigo as npa
from contato.lambdas import compras_banco

AMOSTRA = Path(__file__).parent / "fixtures" / "normas_por_artigo_amostra.jsonl.txt"
PASTA_REAL = Path("/Users/ramonmoreira/Desktop/empregabilidade/estrategia/escritorio_2026-10/portfolio/prefeituras_2026-12-03")
REAL = PASTA_REAL / "decretos_contagem" / "normas_por_artigo.jsonl"
LEI_HTM = PASTA_REAL / "modelos_contagem" / "lei" / "l14133.htm"
DECRETOS = PASTA_REAL / "decretos_contagem"
precisa_do_real = pytest.mark.skipif(not (REAL.exists() and LEI_HTM.exists()), reason="o arquivo real e os originais só existem no Mac")

# (norma, numero, ano, artigo): a ordem que vale, pelo que a tabela de decisões leu no original.
FAMILIAS = {
    ("lei", 14133, 2021, "87"): 2, ("lei", 14133, 2021, "191"): 3, ("decreto", 1014, 2023, "3"): None, ("decreto", 299, 2006, "1"): 2,
    ("decreto", 299, 2006, "2"): 2, ("decreto", 846, 2023, "7"): 2, ("decreto", 855, 2023, "1"): 2, ("decreto", 855, 2023, "3"): 2,
    ("decreto", 855, 2023, "7"): 2, ("decreto", 855, 2023, "36"): 2, ("decreto", 855, 2023, "41"): 2, ("decreto", 861, 2023, "1"): 2,
    ("decreto", 861, 2023, "6"): 2,
}


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


def _contar(con) -> int:
    return con.execute("SELECT count(*) AS n FROM norma_artigo").fetchone()["n"]


def _linhas(caminho) -> list[dict]:
    return [json.loads(x) for x in Path(caminho).read_text(encoding="utf-8").splitlines() if x.strip()]


# ---------- a carga ----------

def test_a_carga_grava_uma_linha_por_linha_do_arquivo_e_a_segunda_nao_duplica(con):
    primeira = npa.carregar(con, AMOSTRA)
    assert (primeira.lidas, primeira.novas, primeira.mudadas, primeira.iguais) == (37, 37, 0, 0)
    assert _contar(con) == 37
    segunda = npa.carregar(con, AMOSTRA)
    assert (segunda.novas, segunda.mudadas, segunda.iguais) == (0, 0, 37)
    assert _contar(con) == 37


def test_a_carga_repetida_com_texto_corrigido_atualiza_a_linha_em_vez_de_duplicar(con, tmp_path):
    npa.carregar(con, AMOSTRA)
    linhas = _linhas(AMOSTRA)
    linhas[0]["texto"] += " Corrigido."
    novo = tmp_path / "corrigido.jsonl"
    novo.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in linhas), encoding="utf-8")
    r = npa.carregar(con, novo)
    assert (r.novas, r.mudadas, r.iguais) == (0, 1, 36)
    assert _contar(con) == 37


@precisa_do_real
def test_o_arquivo_real_entra_inteiro_e_a_segunda_carga_nao_duplica(con):
    arquivo = _linhas(REAL)
    assert len(arquivo) == 708
    primeira = npa.carregar(con, REAL)
    assert primeira.lidas == primeira.novas == 708
    assert _contar(con) == 708
    assert con.execute("SELECT count(*) AS n FROM norma_artigo WHERE tipo = 'lei'").fetchone()["n"] == 199
    assert con.execute("SELECT count(*) AS n FROM norma_artigo WHERE tipo = 'decreto'").fetchone()["n"] == 509
    assert con.execute("SELECT count(DISTINCT numero) AS n FROM norma_artigo WHERE tipo = 'decreto'").fetchone()["n"] == 35
    segunda = npa.carregar(con, REAL)
    assert (segunda.novas, segunda.mudadas, segunda.iguais) == (0, 0, 708)
    assert _contar(con) == 708
    # cada artigo com mais de uma versão tem no máximo uma vigente, e nenhuma versão ficou sem situação
    assert con.execute("SELECT count(*) AS n FROM (SELECT 1 FROM norma_artigo WHERE situacao = 'vigente' "
                       "GROUP BY tipo, numero, ano, artigo HAVING count(*) > 1) x").fetchone()["n"] == 0
    assert con.execute("SELECT count(*) AS n FROM norma_artigo WHERE como_soube = ''").fetchone()["n"] == 0


@pytest.mark.parametrize("conteudo,erro", [
    ("", "nenhuma|nenhum|vazio|não tem linha"),
    ("isto não é json\n", "não é JSON"),
    ('{"norma": "lei"}\n', "faltam campos"),
])
def test_arquivo_fora_do_formato_recusa_a_carga_inteira(con, tmp_path, conteudo, erro):
    arquivo = tmp_path / "ruim.jsonl"
    arquivo.write_text(conteudo, encoding="utf-8")
    with pytest.raises(npa.ArquivoInvalido, match=erro):
        npa.carregar(con, arquivo)
    assert _contar(con) == 0


def test_norma_que_nao_e_lei_nem_decreto_recusa(con, tmp_path):
    linha = {**_linhas(AMOSTRA)[0], "norma": "portaria"}
    arquivo = tmp_path / "x.jsonl"
    arquivo.write_text(json.dumps(linha), encoding="utf-8")
    with pytest.raises(npa.ArquivoInvalido, match="nem decreto"):
        npa.carregar(con, arquivo)


# ---------- a situação de cada versão ----------

def test_toda_decisao_da_tabela_bate_com_o_texto_da_amostra():
    por_chave: dict[tuple, int] = {}
    achadas = 0
    for x in _linhas(AMOSTRA):
        chave = (x["norma"], x["numero"], x["ano"], x["artigo"])
        por_chave[chave] = por_chave.get(chave, 0) + 1
        decisao = npa.DECISOES.get((*chave, por_chave[chave]))
        if decisao is not None:
            achadas += 1
            assert decisao.marca in x["texto"], chave
            assert not decisao.sem or decisao.sem not in x["texto"], chave
    assert achadas == len(npa.DECISOES)


@pytest.mark.parametrize("familia,vale", list(FAMILIAS.items()))
def test_cada_artigo_repetido_tem_so_uma_versao_vigente_e_a_outra_substituida(con, familia, vale):
    npa.carregar(con, AMOSTRA)
    tipo, numero, ano, artigo = familia
    linhas = con.execute("SELECT ordem, situacao, por_norma, como_soube FROM norma_artigo WHERE tipo = %s AND numero = %s AND ano = %s "
                         "AND artigo = %s ORDER BY ordem", (tipo, numero, ano, artigo)).fetchall()
    assert len(linhas) >= 2
    situacoes = {x["ordem"]: x["situacao"] for x in linhas}
    if vale is None:  # decreto 1.014, art. 3: o decreto inteiro foi revogado, e a versão do 1.577 era a última antes disso
        assert situacoes == {1: "substituida", 2: "revogada"}
    else:
        assert [o for o, s in situacoes.items() if s == "vigente"] == [vale]
        assert all(s in ("substituida", "vigente") for s in situacoes.values())
    assert all(x["como_soube"] for x in linhas)
    assert all(x["por_norma"] for x in linhas if x["situacao"] != "vigente")


def test_o_decreto_861_arts_2_e_3_ficam_a_conferir_porque_o_texto_guardado_e_o_anterior_ao_1091(con):
    npa.carregar(con, AMOSTRA)
    linhas = con.execute("SELECT artigo, situacao, por_norma FROM norma_artigo WHERE tipo = 'decreto' AND numero = 861 "
                         "AND artigo IN ('2', '3') ORDER BY artigo").fetchall()
    assert [(x["artigo"], x["situacao"], x["por_norma"]) for x in linhas] == [
        ("2", "a_conferir", "Decreto 1.091/2023, art. 1º"), ("3", "a_conferir", "Decreto 1.091/2023, art. 1º")]


def test_decretos_revogados_inteiros_e_artigo_vetado_ganham_a_situacao_e_a_norma(con):
    npa.carregar(con, AMOSTRA)
    por = {(x["numero"], x["artigo"]): x for x in con.execute(
        "SELECT numero, artigo, situacao, por_norma FROM norma_artigo WHERE (tipo, numero) IN (('decreto', 844), ('decreto', 1577), "
        "('decreto', 1014), ('lei', 14133)) AND situacao IN ('revogada', 'vetada')").fetchall()}
    assert por[(844, "1")]["por_norma"] == "Decreto 861/2023, art. 7º"
    assert por[(1577, "1")]["por_norma"] == por[(1014, "3")]["por_norma"] == "Decreto 2.056/2026, art. 7º"
    assert por[(14133, "172")]["situacao"] == "vetada"


def test_texto_que_mudou_e_nao_bate_com_a_marca_da_decisao_fica_a_conferir_e_nunca_vigente(con, tmp_path):
    linhas = _linhas(AMOSTRA)
    for x in linhas:
        if x["norma"] == "lei" and x["artigo"] == "87" and "Incluído pela Lei nº 15.266" in x["texto"]:
            x["texto"] = x["texto"].replace("Incluído pela Lei nº 15.266", "Texto de outra lei")
    arquivo = tmp_path / "mudou.jsonl"
    arquivo.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in linhas), encoding="utf-8")
    npa.carregar(con, arquivo)
    situacoes = [x["situacao"] for x in con.execute(
        "SELECT situacao FROM norma_artigo WHERE tipo = 'lei' AND artigo = '87' ORDER BY ordem").fetchall()]
    assert situacoes == ["substituida", "a_conferir"]


def test_artigo_repetido_sem_decisao_fica_a_conferir_em_todas_as_versoes(con, tmp_path):
    base = _linhas(AMOSTRA)[0]
    linhas = [{**base, "norma": "decreto", "numero": 7, "ano": 2030, "artigo": "1", "texto": f"Art. 1º Versão {i}.", "situacao": None}
              for i in (1, 2)]
    arquivo = tmp_path / "sem_decisao.jsonl"
    arquivo.write_text("\n".join(json.dumps(x) for x in linhas), encoding="utf-8")
    npa.carregar(con, arquivo)
    assert [x["situacao"] for x in con.execute("SELECT situacao FROM norma_artigo ORDER BY ordem").fetchall()] == ["a_conferir"] * 2


# ---------- a busca ----------

def test_a_busca_padrao_devolve_so_a_redacao_vigente_e_a_antiga_vem_quando_pedida(con):
    npa.carregar(con, AMOSTRA)
    padrao = npa.buscar(con, norma="lei 14133", artigo="87")
    assert [(x["ordem"], x["situacao"]) for x in padrao] == [(2, "vigente")]
    assert "Incluído pela Lei nº 15.266" in padrao[0]["texto"]
    todas = npa.buscar(con, norma="lei 14133", artigo="87", incluir_antigas=True)
    assert [(x["ordem"], x["situacao"]) for x in todas] == [(1, "substituida"), (2, "vigente")]
    assert [x["ordem"] for x in npa.buscar(con, norma="14.133/2021", artigo="art. 191")] == [3]


@pytest.mark.parametrize("norma,artigo,situacao", [
    ("decreto 844/2023", "1", "revogada"),          # decreto revogado inteiro
    ("decreto 1014", "3", "revogada"),               # versão do 1.577, dentro do decreto revogado
    ("lei 14133", "172", "vetada"),                  # artigo vetado
    ("decreto 861", "2", "a_conferir"),              # texto anterior ao 1.091
])
def test_artigo_revogado_vetado_ou_a_conferir_nao_sai_na_busca_padrao(con, norma, artigo, situacao):
    npa.carregar(con, AMOSTRA)
    assert npa.buscar(con, norma=norma, artigo=artigo) == []
    achados = npa.buscar(con, norma=norma, artigo=artigo, incluir_antigas=True)
    assert achados and situacao in {x["situacao"] for x in achados}


def test_artigo_substituido_nao_sai_na_busca_por_palavras_mas_sai_quando_a_antiga_e_pedida(con):
    npa.carregar(con, AMOSTRA)
    assert npa.buscar(con, palavras="Índice Geral de Preços de Mercado IGP-M") == []
    antigas = npa.buscar(con, palavras="Índice Geral de Preços de Mercado IGP-M", incluir_antigas=True)
    assert {(x["numero"], x["artigo"], x["situacao"]) for x in antigas} == {(299, "1", "substituida"), (299, "2", "substituida")}
    vigentes = npa.buscar(con, palavras="IPCA", norma="decreto 299")
    assert {(x["artigo"], x["situacao"]) for x in vigentes} == {("1", "vigente"), ("2", "vigente")}


def test_a_busca_por_palavras_ignora_acento_e_caixa_e_usa_a_raiz(con):
    npa.carregar(con, AMOSTRA)
    achados = npa.buscar(con, palavras="comissao de contratacao designada", norma="decreto 855")
    assert {x["artigo"] for x in achados} == {"3", "7", "41"}
    assert {x["artigo"] for x in npa.buscar(con, palavras="DESCONTOS MINIMOS")} == {"36"}
    assert npa.buscar(con, palavras="palavra que nenhum artigo tem") == []


def test_a_busca_combina_filtros_e_respeita_o_limite(con):
    npa.carregar(con, AMOSTRA)
    assert [x["artigo"] for x in npa.buscar(con, norma="decreto 855/2023", artigo="4-A")] == ["4-A"]
    assert [x["artigo"] for x in npa.buscar(con, norma="decreto 855", artigo="art. 4º-A")] == ["4-A"]
    assert len(npa.buscar(con, norma="decreto 855", limite=2)) == 2
    assert npa.buscar(con, norma="decreto 855/2020") == []
    primeiro = npa.buscar(con, norma="14133", artigo="1")[0]
    assert primeiro["norma"] == "Lei 14.133/2021" and primeiro["texto"].startswith("Art. 1º")


@pytest.mark.parametrize("pedido,erro", [
    ({}, "pelo menos"),
    ({"norma": "portaria x"}, "não entendi a norma"),
    ({"artigo": "dois"}, "não entendi o artigo"),
    ({"palavras": "  -- "}, "vazias"),
    ({"palavras": "x", "limite": 0}, "limite"),
    ({"palavras": "x", "limite": 101}, "limite"),
])
def test_busca_mal_feita_recusa_com_o_motivo(con, pedido, erro):
    with pytest.raises(npa.BuscaInvalida, match=erro):
        npa.buscar(con, **pedido)


@pytest.mark.parametrize("texto,esperado", [
    ("lei 14133", ("lei", 14133, None)), ("Lei 14.133/2021", ("lei", 14133, 2021)), ("decreto nº 855, de 2023", ("decreto", 855, 2023)),
    ("855", (None, 855, None)), ("Decreto 1.014/2023", ("decreto", 1014, 2023)),
])
def test_le_a_norma_como_a_pessoa_escreve(texto, esperado):
    assert npa.ler_norma(texto) == esperado


@pytest.mark.parametrize("texto,esperado", [("87", "87"), ("art. 87", "87"), ("Art 4º-A", "4-A"), ("4-a", "4-A"), ("Artigo 10-A.", "10-A")])
def test_le_o_artigo_como_a_pessoa_escreve(texto, esperado):
    assert npa.ler_artigo(texto) == esperado


def test_a_linha_de_comando_carrega_e_busca(con, banco_url, capsys):  # con aplica as migrações, a linha de comando não
    assert npa.main(["carregar", "--banco", banco_url, str(AMOSTRA)]) == 0
    assert "37 linhas lidas, 37 novas" in capsys.readouterr().out
    assert npa.main(["buscar", "--banco", banco_url, "--norma", "lei 14133", "--artigo", "87"]) == 0
    saida = capsys.readouterr().out
    assert "Lei 14.133/2021 art. 87 [vigente]" in saida and "Incluído pela Lei nº 15.266" in saida
    assert npa.main(["buscar", "--banco", banco_url]) == 2
    assert "pelo menos" in capsys.readouterr().err


# ---------- 10 artigos comparados palavra por palavra com o original ----------

def _palavras(texto: str) -> list[str]:
    return re.findall(r"\S+", texto.replace("\xa0", " "))


def _palavras_do_htm() -> list[str]:
    bruto = LEI_HTM.read_bytes().decode("cp1252", errors="replace")
    bruto = re.sub(r"</?(?:p|br|div|tr|td|th|table|li|ul|ol|h\d|body|html|head|title|style)\b[^>]*>", " ", bruto, flags=re.IGNORECASE)
    bruto = re.sub(r"<style.*?</style>", " ", bruto, flags=re.IGNORECASE | re.DOTALL)
    bruto = re.sub(r"<[^>]+>", "", bruto)
    return _palavras(html.unescape(bruto))


def _contem(sequencia: list[str], trecho: list[str]) -> bool:
    n = len(trecho)
    primeira = trecho[0]
    return any(sequencia[i] == primeira and sequencia[i:i + n] == trecho for i in range(len(sequencia) - n + 1))


ORIGINAIS = [("lei", 14133, 2021, a) for a in ("1", "75", "87", "191")] + [
    ("decreto", 855, 2023, "36"), ("decreto", 299, 2006, "1"), ("decreto", 1014, 2023, "3"), ("decreto", 861, 2023, "6"),
    ("decreto", 846, 2023, "7"), ("decreto", 973, 2023, "9"), ("decreto", 1727, 2025, "5")]


@precisa_do_real
def test_dez_artigos_ou_mais_conferem_palavra_por_palavra_com_o_original(con):
    npa.carregar(con, REAL)
    htm = _palavras_do_htm()
    comparados = 0
    for tipo, numero, ano, artigo in ORIGINAIS:
        versoes = con.execute("SELECT ordem, texto FROM norma_artigo WHERE tipo = %s AND numero = %s AND ano = %s AND artigo = %s "
                              "ORDER BY ordem", (tipo, numero, ano, artigo)).fetchall()
        assert versoes, (tipo, numero, artigo)
        if tipo == "lei":
            original = htm
        else:
            original = _palavras((DECRETOS / f"decreto_{numero}_{ano}.md").read_text(encoding="utf-8"))
        for v in versoes:
            # cada linha do texto guardado tem de aparecer no original, nas mesmas palavras e na mesma ordem
            for linha in v["texto"].split("\n"):
                trecho = _palavras(linha)
                assert _contem(original, trecho), f"{tipo} {numero}/{ano} art. {artigo} ordem {v['ordem']}: {linha[:80]}"
            comparados += 1
    assert comparados >= 10
