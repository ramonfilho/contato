"""Os decretos de Contagem citados pelos decretos da base e que estavam fora dela (Decisão 108, 22/12/2026).

Entrada: a semente de verdade (contato/dados/base_dos_decretos) e, para a parte da noite, a semente pequena e o S3, o banco e o portal
de mentira dos testes da atualização das fontes. O que acontece: os testes conferem que os 12 decretos baixados estão na semente com a
contagem de artigos do corte, que os 4 revogados ficam revogados com a norma que revoga, que a lista de citados fora da base perde os 12,
e que um decreto que entra na semente depois da primeira noite chega ao estado do S3 e ao banco na varredura seguinte, uma vez só.
Nenhum teste abre a internet nem a AWS."""
from __future__ import annotations

import datetime as dt
import json
from collections import Counter

from contato import atualizacao_da_noite as an
from contato import normas_atualizacao as na
from contato import normas_por_artigo
from tests.test_atualizacao_da_noite import AMBIENTE, HOJE, Banco, CsvFalso, S3Falso, diario, semente  # noqa: F401
from tests.test_normas_atualizacao import cliente, pagina_da_norma, paginas_do_portal

# Os 12 decretos baixados em 22/12/2026, com o número de registros por artigo que o corte do item 0.1.6 deu.
CITADOS = {"424/2014": 21, "11172/2003": 16, "1478/2010": 7, "1573/2011": 5, "1838/2012": 26, "1870/2012": 30, "200/2013": 29,
           "730/2018": 7, "1060/2019": 59, "1160/2019": 6, "1519/2025": 34, "1817/2026": 29}
REVOGADOS = {"11172/2003": "Decreto 527/2022, art. 23", "1478/2010": "Decreto 361/2021, art. 5º", "1573/2011": "Decreto 361/2021, art. 5º",
             "1160/2019": "Decreto 1.379/2024, art. 3º"}


def _registros_da_semente() -> list[dict]:
    arquivo = an.SEMENTE_DOS_DECRETOS / na.PASTA_DOS_DECRETOS / na.ARQUIVO_DOS_REGISTROS
    return [json.loads(x) for x in arquivo.read_text(encoding="utf-8").splitlines() if x.strip()]


def test_os_12_decretos_citados_estao_na_semente_com_a_contagem_de_artigos():
    pasta = an.SEMENTE_DOS_DECRETOS / na.PASTA_DOS_DECRETOS
    for norma in CITADOS:
        numero, ano = norma.split("/")
        md = (pasta / f"decreto_{numero}_{ano}.md").read_text(encoding="utf-8")
        assert md.startswith(f"# Decreto {numero}/{ano}\n") and "/legislacao/view/" in md.split("\n")[2]   # o link que a varredura relê
    por_decreto = Counter(f"{r['numero']}/{r['ano']}" for r in _registros_da_semente() if r["norma"] == "decreto")
    assert {n: por_decreto[n] for n in CITADOS} == CITADOS and sum(CITADOS.values()) == 269


def test_os_4_revogados_ficam_revogados_com_a_norma_que_revoga_e_os_outros_nao():
    linhas = [normas_por_artigo.conferir_linha(r, "linha") for r in _registros_da_semente()
              if r["norma"] == "decreto" and f"{r['numero']}/{r['ano']}" in CITADOS]
    por_norma: dict[str, set] = {}
    for x in normas_por_artigo.classificar(linhas):
        por_norma.setdefault(f"{x['numero']}/{x['ano']}", set()).add((x["decisao"].situacao, x["decisao"].por_norma))
    for norma, quem in REVOGADOS.items():
        assert por_norma[norma] == {("revogada", quem)}   # inclusive o art. 2º repetido do 1.478/2010
    assert all("revogada" not in {s for s, _ in v} for n, v in por_norma.items() if n not in REVOGADOS)


def test_a_lista_de_citados_fora_da_base_perde_os_12_e_guarda_o_1719_que_o_portal_nao_abre():
    fora = {f"{c['numero']}/{c['ano']}" for c in na.citadas_fora_da_base(an.SEMENTE_DOS_DECRETOS) if c["decreto_de_contagem"]}
    assert not fora & set(CITADOS)
    assert "1719/2020" in fora   # a página dele no portal (id 21100) respondeu HTTP 500 três vezes em 22/12/2026


def test_semente_nova_nao_sobrescreve_o_que_o_estado_ja_tem(semente, tmp_path):
    estado = tmp_path / "estado"
    an.semeia(estado)
    guardado = estado / an.PASTA_DOS_DECRETOS / na.PASTA_DOS_DECRETOS / "decreto_10_2026.md"
    guardado.write_text("a versão que a varredura manteve", encoding="utf-8")
    assert an.semeia_o_que_falta(estado) == []
    assert guardado.read_text(encoding="utf-8") == "a versão que a varredura manteve"
    assert an.semeia_o_que_falta(tmp_path / "sem_estado") == []


def test_decreto_que_entra_na_semente_depois_da_primeira_noite_chega_ao_s3_e_ao_banco_uma_vez(semente):
    banco, s3 = Banco(), S3Falso()
    paginas = paginas_do_portal()
    primeira = an.rodar(banco, AMBIENTE, hoje=HOJE, s3=s3, cliente_dos_decretos=cliente(paginas), cliente_do_diario=diario(),
                        abre_csv=CsvFalso())
    assert primeira["semente_nova"] == [] and primeira["estado"] == "da semente (primeira noite)"
    lotes = len(banco.normas)
    # o decreto 20/2010 entra na semente, com a página que a varredura relê (a base já tem o 10 e o 11, baixado na primeira noite)
    integra = "<p>DECRETO Nº 20, DE 3 DE MARÇO DE 2010</p><p>Art. 1º Regula a compra direta.</p><p>Art. 2º Entra em vigor.</p>"
    pagina = pagina_da_norma(20, 300, integra, data="2010-03-03")
    novo = na.md_da_norma(na.le_norma(pagina), "decreto", 2010, "2026-12-22")
    (an.SEMENTE_DOS_DECRETOS / na.PASTA_DOS_DECRETOS / "decreto_20_2010.md").write_text(novo, encoding="utf-8")
    paginas[na.NORMA.format(id=300)] = pagina
    botao = {**AMBIENTE, an.CHAVE_DECRETOS_AGORA: "1"}
    segunda = an.rodar(banco, botao, hoje=HOJE + dt.timedelta(days=1), s3=s3, cliente_dos_decretos=cliente(paginas),
                       cliente_do_diario=diario(), abre_csv=CsvFalso())
    assert segunda["estado"] == "do S3" and segunda["semente_nova"] == ["decreto_20_2010.md"]
    d = segunda["decretos"]
    assert d["mudados"] == [] and d["relidos"] == 3 and d["registros"]["normas_tocadas"] == ["decreto 20/2010"]
    assert len(banco.normas) == lotes + 1 and {(x["norma"], x["numero"], x["ano"], x["artigo"]) for x in banco.normas[-1]} == {
        ("decreto", 20, 2010, "1"), ("decreto", 20, 2010, "2")}
    assert "decretos/decretos_contagem/decreto_20_2010.md" in s3.nomes()
    terceira = an.rodar(banco, botao, hoje=HOJE + dt.timedelta(days=2), s3=s3, cliente_dos_decretos=cliente(paginas),
                        cliente_do_diario=diario(), abre_csv=CsvFalso())
    assert terceira["semente_nova"] == [] and terceira["decretos"]["gravacao"] is None and len(banco.normas) == lotes + 1
