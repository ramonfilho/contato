"""A esfera e os tipos novos do texto das normas por artigo (migração 0040, Decisão 104, 22/12/2026).

O primeiro dos três pacotes do catálogo das normas com versões por data. A tabela norma_artigo ganha a esfera (municipal, estadual
ou federal) e os tipos lei complementar e decreto-lei, e a chave da linha passa a incluir a esfera. As linhas que já existem ficam
iguais: decreto vira municipal, lei vira federal, e a busca que a redação e a conferência fazem devolve o mesmo texto e o mesmo nome.
Banco: o Postgres de teste.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from contato import db
from contato import normas_por_artigo as npa
from contato.lambdas import compras_banco

BASE = Path(__file__).resolve().parents[1] / "contato" / "dados" / "base_dos_decretos" / "decretos_contagem" / "normas_por_artigo.jsonl"
MIGRACAO = "0040_esfera_e_tipos_das_normas.sql"


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


def _linha(norma="decreto", numero=9001, ano=2023, artigo="1", texto="Art. 1º Texto de teste.", situacao=None, **extra) -> dict:
    return {"norma": norma, "numero": numero, "ano": ano, "artigo": artigo, "texto": texto, "capitulo": None, "secao": None,
            "situacao": situacao, "arquivo_origem": "teste.md", **extra}


def _gravar(con, *linhas):
    return npa.gravar(con, [npa.conferir_linha(x, f"linha {i}") for i, x in enumerate(linhas, 1)])


def test_a_migracao_preenche_a_esfera_das_linhas_que_ja_estavam_no_banco(banco_url, tmp_path):
    antes = tmp_path / "migracoes"
    antes.mkdir()
    for arquivo in sorted(compras_banco.PASTA.glob("*.sql")):
        if arquivo.name < MIGRACAO:  # as migrações de antes da 0040, sem salto na numeração
            shutil.copy(arquivo, antes / arquivo.name)
    velho = db.conectar("compras", banco_url, pasta_migracoes=antes)
    with db.escrever(velho):
        for tipo, numero in (("decreto", 855), ("lei", 14133)):
            velho.execute("INSERT INTO norma_artigo (tipo, numero, ano, artigo, ordem, texto, situacao, como_soube, arquivo_origem, "
                          "carregado_em) VALUES (%s, %s, 2023, '1', 1, 'Art. 1º', 'vigente', 'teste', 'teste.md', '2026-12-22')",
                          (tipo, numero))
    velho.close()
    novo = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    linhas = novo.execute("SELECT tipo, esfera FROM norma_artigo ORDER BY tipo").fetchall()
    assert [(x["tipo"], x["esfera"]) for x in linhas] == [("decreto", "municipal"), ("lei", "federal")]
    with pytest.raises(Exception, match="norma_artigo_esfera_check"), db.escrever(novo):
        novo.execute("UPDATE norma_artigo SET esfera = 'distrital'")
    novo.close()


def test_regravar_a_base_inteira_nao_muda_nada_e_a_busca_devolve_o_mesmo_texto_e_o_mesmo_nome(con):
    base = [json.loads(x) for x in BASE.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert len(base) == 1671   # 1012 da lei e dos decretos, 197 das 5 leis municipais (Decisão 107) e 462 das 6 normas federais (Decisão 106)
    primeira = npa.gravar(con, [npa.conferir_linha(x, "base") for x in base])
    assert primeira.novas == 1673  # as 1671 do arquivo e os 2 acréscimos do 861/2023
    segunda = npa.gravar(con, [npa.conferir_linha(x, "base") for x in base])
    assert (segunda.novas, segunda.mudadas, segunda.iguais) == (0, 0, 1673)
    esferas = con.execute("SELECT tipo, esfera, count(*) AS n FROM norma_artigo GROUP BY tipo, esfera ORDER BY tipo, esfera").fetchall()
    assert [(x["tipo"], x["esfera"], x["n"]) for x in esferas] == [
        ("decreto", "federal", 8), ("decreto", "municipal", 815), ("lei", "federal", 513), ("lei", "municipal", 18),
        ("lei_complementar", "federal", 140), ("lei_complementar", "municipal", 179)]

    decreto = npa.buscar(con, norma="decreto 855/2023", artigo="3")
    assert [x["norma"] for x in decreto] == ["Decreto 855/2023"]
    assert decreto[0]["esfera"] == "municipal" and decreto[0]["situacao"] == "vigente"
    lei = npa.buscar(con, norma="lei 14133", artigo="75")
    assert [x["norma"] for x in lei] == ["Lei 14.133/2021"]
    assert lei[0]["esfera"] == "federal" and lei[0]["texto"].startswith("Art. 75.")


def test_o_mesmo_numero_e_ano_em_duas_esferas_ficam_em_linhas_separadas(con):
    _gravar(con, _linha(), _linha(esfera="estadual", texto="Art. 1º Texto do decreto estadual."))
    assert con.execute("SELECT count(*) AS n FROM norma_artigo WHERE situacao = 'vigente'").fetchone()["n"] == 2
    estadual = npa.buscar(con, norma="decreto estadual 9001/2023")
    assert [(x["norma"], x["esfera"]) for x in estadual] == [("Decreto Estadual 9.001/2023", "estadual")]
    assert estadual[0]["texto"] == "Art. 1º Texto do decreto estadual."
    municipal = npa.buscar(con, norma="decreto municipal 9001/2023")
    assert [x["norma"] for x in municipal] == ["Decreto 9.001/2023"]
    assert len(npa.buscar(con, norma="decreto 9001/2023")) == 2


def test_lei_complementar_tem_de_dizer_a_esfera_e_o_decreto_lei_e_federal(con):
    with pytest.raises(npa.ArquivoInvalido, match="esfera"):
        npa.conferir_linha(_linha(norma="lei_complementar", numero=101, ano=2000), "linha 1")
    with pytest.raises(npa.ArquivoInvalido, match="esfera 'distrital'"):
        npa.conferir_linha(_linha(esfera="distrital"), "linha 1")
    _gravar(con, _linha(norma="lei_complementar", numero=101, ano=2000, esfera="federal"), _linha(norma="decreto_lei", numero=200, ano=1967))
    assert [x["norma"] for x in npa.buscar(con, norma="lei complementar 101/2000")] == ["Lei Complementar Federal 101/2000"]
    decreto_lei = npa.buscar(con, norma="decreto-lei 200")
    assert [(x["norma"], x["esfera"]) for x in decreto_lei] == [("Decreto-Lei 200/1967", "federal")]


def test_a_decisao_dos_decretos_de_contagem_nao_vale_para_decreto_estadual_de_mesmo_numero(con):
    numero = next(iter(npa.REVOGADOS_INTEIROS))
    _gravar(con, _linha(numero=numero, ano=2010, situacao="revogado"),
            _linha(numero=numero, ano=2010, situacao="revogado", esfera="estadual", texto="Art. 1º Estadual."))
    linhas = con.execute("SELECT esfera, situacao, por_norma FROM norma_artigo ORDER BY esfera").fetchall()
    assert [(x["esfera"], x["situacao"]) for x in linhas] == [("estadual", "a_conferir"), ("municipal", "revogada")]
    assert linhas[0]["por_norma"] is None and linhas[1]["por_norma"] == npa.REVOGADOS_INTEIROS[numero][0]


@pytest.mark.parametrize("texto, esperado", [
    ("decreto estadual 48779/2024", ("estadual", "decreto", 48779, 2024)),
    ("Lei Federal 8.666", ("federal", "lei", 8666, None)),
    ("lei complementar municipal 192/2015", ("municipal", "lei_complementar", 192, 2015)),
    ("Decreto-Lei 200, de 1967", (None, "decreto_lei", 200, 1967)),
    ("decreto lei 4657", (None, "decreto_lei", 4657, None)),
    ("decreto 855/2023", (None, "decreto", 855, 2023)),
    ("855", (None, None, 855, None)),
])
def test_le_a_norma_com_a_esfera_como_a_pessoa_escreve(texto, esperado):
    assert npa.ler_norma_com_esfera(texto) == esperado
    assert npa.ler_norma(texto) == esperado[1:]
