"""As 5 leis municipais de Contagem citadas pelos decretos da base entram na base das normas (Decisão 107, 22/12/2026).

Entrada: a semente de verdade (contato/dados/base_dos_decretos), linhas de norma escritas no teste e, para a parte da noite, a semente
pequena e o S3, o banco e o portal de mentira dos testes da atualização das fontes. O que acontece: os testes conferem que as 5 leis
estão na semente com a contagem de artigos do corte e a esfera municipal, que os 977 registros de antes ficam iguais e na mesma ordem,
que o Capítulo IV reeditado da Lei Complementar 192/2015 sai em duas versões com a situação lida na Lei Complementar 318/2022, que a
Lei Complementar 247/2017 fica revogada pela 380/2025, que a lista de citadas fora da base perde as 5, e que uma lei que entra na
semente depois da primeira noite chega ao estado do S3 e ao banco com a esfera municipal. Nenhum teste abre a internet nem a AWS."""
from __future__ import annotations

import datetime as dt
import json
from collections import Counter

import pytest

from contato import atualizacao_da_noite as an
from contato import db
from contato import normas_atualizacao as na
from contato import normas_corte
from contato import normas_por_artigo as npa
from contato.lambdas import compras_banco
from tests.test_atualizacao_da_noite import AMBIENTE, HOJE, Banco, CsvFalso, S3Falso, diario, semente  # noqa: F401
from tests.test_normas_atualizacao import cliente, pagina_da_norma, paginas_do_portal

# As 5 leis baixadas em 22/12/2026, com o número de registros por artigo que o corte deu.
LEIS = {("lei", 4747, 2015): 12, ("lei", 4972, 2018): 6, ("lei_complementar", 8, 2005): 42, ("lei_complementar", 192, 2015): 55,
        ("lei_complementar", 247, 2017): 82}
CAPITULO_IV = ("18", "19", "20", "21", "22", "23", "25")


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


def _registros_da_semente() -> list[dict]:
    arquivo = an.SEMENTE_DOS_DECRETOS / na.PASTA_DOS_DECRETOS / na.ARQUIVO_DOS_REGISTROS
    return [json.loads(x) for x in arquivo.read_text(encoding="utf-8").splitlines() if x.strip()]


def _classificadas(tipo: str, numero: int, ano: int) -> list[dict]:
    linhas = [npa.conferir_linha(r, "linha") for r in _registros_da_semente() if (r["norma"], r["numero"], r["ano"]) == (tipo, numero, ano)]
    return npa.classificar(linhas)


def test_as_5_leis_estao_na_semente_com_a_contagem_de_artigos_e_a_esfera_municipal():
    pasta = an.SEMENTE_DOS_DECRETOS / na.PASTA_DOS_DECRETOS
    for tipo, numero, ano in LEIS:
        md = (pasta / f"{tipo}_{numero}_{ano}.md").read_text(encoding="utf-8")
        assert "/legislacao/view/" in md.split("\n")[2]   # o link que a varredura relê
    registros = _registros_da_semente()
    leis = [r for r in registros if r["arquivo_origem"].startswith("decretos_contagem/lei")]
    registros = [r for r in registros if not r["arquivo_origem"].startswith("leis_federais/")]   # as federais têm teste próprio
    assert Counter((r["norma"], r["numero"], r["ano"]) for r in leis) == LEIS and len(leis) == 197
    assert {r.get("esfera") for r in leis} == {"municipal"}
    # os registros de antes não ganham esfera e vêm primeiro, na mesma ordem: a lei federal e os decretos
    assert len(registros) == 1209 and all("esfera" not in r for r in registros[:1012]) and registros[1012:] == leis


def test_o_corte_da_semente_bate_com_o_arquivo_e_a_lei_cortada_e_trecho_do_original():
    registros, _ = normas_corte.cortar_a_pasta(an.SEMENTE_DOS_DECRETOS)
    leis = [r for r in registros if r.get("esfera") == "municipal"]
    assert Counter((r["norma"], r["numero"], r["ano"]) for r in leis) == LEIS
    assert not normas_corte.conferir_contra_original([r for r in leis if r["numero"] in (192, 4747, 4972)], an.SEMENTE_DOS_DECRETOS)


def test_capitulo_reeditado_vira_segunda_versao_dos_artigos_dele():
    linhas = ["CAPÍTULO I", "DAS DISPOSIÇÕES GERAIS", "Art. 1º Um.", "Art. 2º Dois.", "CAPÍTULO II", "DAS COMPRAS", "Art. 3º Três.",
              "Art. 4º Quatro.", "Art. 5º Cinco. (Revogados pela Lei Complementar nº 9/2022)", "CAPÍTULO II", "DAS COMPRAS",
              "Art. 3. Três novo.", "Art. 4. Quatro novo.", "Art. 5. Cinco novo.", "Art. 5-A. Cinco A.", "CAPÍTULO III", "DO FIM",
              "Art. 6º Seis."]
    cortados, excecoes = normas_corte.cortar(linhas)
    assert [r["artigo"] for r in cortados] == ["1", "2", "3", "4", "5", "3", "4", "5", "5-A", "6"]
    assert [r["capitulo"] for r in cortados][5] == "CAPÍTULO II - DAS COMPRAS"
    assert [e["tipo"] for e in excecoes] == ["capitulo_reeditado"]


def test_o_mesmo_capitulo_em_outro_titulo_nao_e_reedicao():
    linhas = ["TÍTULO I", "Art. 1º Um.", "CAPÍTULO I", "Art. 2º Dois.", "TÍTULO II", "CAPÍTULO I", "Art. 2º Citado de novo.", "Art. 3º Três."]
    cortados, excecoes = normas_corte.cortar(linhas)
    assert [r["artigo"] for r in cortados] == ["1", "2", "2", "3"]
    assert [e["tipo"] for e in excecoes] == ["artigo_repetido"]


def test_o_capitulo_iv_da_lc_192_fica_substituido_pela_lc_318_e_o_art_24_revogado():
    por_artigo: dict[str, list] = {}
    for x in _classificadas("lei_complementar", 192, 2015):
        por_artigo.setdefault(x["artigo"], []).append((x["ordem"], x["decisao"].situacao, x["decisao"].por_norma))
    for artigo in CAPITULO_IV:
        assert por_artigo[artigo] == [(1, "substituida", "Lei Complementar 318/2022, art. 1º"), (2, "vigente", None)]
    assert por_artigo["24"] == [(1, "revogada", "Lei Complementar 318/2022, art. 2º")]
    assert por_artigo["25-A"] == por_artigo["25-B"] == por_artigo["17-A"] == [(1, "vigente", None)]
    outras = {s for a, v in por_artigo.items() if a not in (*CAPITULO_IV, "24") for _, s, _ in v}
    assert outras == {"vigente"}


def test_a_lc_247_fica_revogada_inteira_pela_lc_380_e_as_outras_leis_nao():
    assert {(x["decisao"].situacao, x["decisao"].por_norma) for x in _classificadas("lei_complementar", 247, 2017)} == {
        ("revogada", "Lei Complementar 380/2025, art. 76")}   # inclusive os artigos repetidos
    assert {x["decisao"].situacao for x in _classificadas("lei", 4747, 2015)} == {"vigente"}
    assert {x["decisao"].situacao for x in _classificadas("lei", 4972, 2018)} == {"vigente"}
    # "Art. 35 A" sem hífen não é sufixo para o corte: os arts. 35-A, 35-B e 35-C da LC 8/2005 viram versões do 35 e ficam a conferir
    oito = _classificadas("lei_complementar", 8, 2005)
    assert {x["artigo"] for x in oito if x["decisao"].situacao == "a_conferir"} == {"35"}
    assert sum(1 for x in oito if x["decisao"].situacao == "vigente") == 38


def test_a_tabela_das_leis_municipais_nao_vale_para_a_lei_de_outra_esfera():
    linha = {"norma": "lei_complementar", "numero": 192, "ano": 2015, "artigo": "24", "texto": "Art. 24 Não se aplica o disposto no "
             "artigo 23 desta Lei Complementar quando:", "capitulo": None, "secao": None, "situacao": None, "arquivo_origem": None}
    assert npa.decidir({**linha, "esfera": "municipal"}, 1, 1).situacao == "revogada"
    assert npa.decidir({**linha, "esfera": "estadual"}, 1, 1).situacao == "vigente"


def test_a_lei_municipal_citada_conta_como_guardada_e_a_federal_de_mesmo_numero_nao():
    base = na.normas_da_base(an.SEMENTE_DOS_DECRETOS)
    assert base[("lei_complementar", 192, 2015)] == "decretos_contagem/lei_complementar_192_2015.md"

    def guardada(texto: str) -> bool:
        return all(na.esta_na_base(r, base) for r in na.referencias(texto))

    assert guardada("Lei Complementar nº 192, de 9 de janeiro de 2015")
    assert guardada("Lei Municipal nº 4.747, de 2015") and guardada("Lei nº 4.972/2018") and guardada("Lei nº 14.133, de 2021")
    assert guardada("Lei Complementar Federal nº 123, de 14 de dezembro de 2006")   # guardada desde a Decisão 106
    assert not guardada("Lei Complementar Municipal nº 123, de 2006")
    assert not guardada("Lei Federal nº 4.747, de 2015") and not guardada("Lei Municipal nº 14.133, de 2021")


def test_a_lista_de_citadas_fora_da_base_perde_as_5_leis():
    fora = {(c["tipo"], c["numero"], c["ano"]) for c in na.citadas_fora_da_base(an.SEMENTE_DOS_DECRETOS)}
    assert not fora & {("lei", 4747, 2015), ("lei", 4972, 2018), ("lei complementar", 8, 2005), ("lei complementar", 192, 2015),
                       ("lei complementar", 247, 2017)}


def test_os_nomes_dos_registros_separam_a_lei_municipal_da_federal():
    antigos = [{"norma": "lei", "numero": 1, "ano": 2020, "artigo": "1", "texto": "a", "capitulo": None, "secao": None, "situacao": None}]
    novos = antigos + [{**antigos[0], "esfera": "municipal", "texto": "b"}]
    assert na.diferenca_dos_registros(antigos, novos) == {"novos": 1, "mudados": 0, "saidos": 0, "normas_tocadas": ["lei municipal 1/2020"]}
    assert na.registros_das_normas(novos, ["lei municipal 1/2020"]) == novos[1:]
    assert [len(x) for x in an.lotes_por_artigo(novos, tamanho=1)] == [1, 1]   # o mesmo artigo, de esferas diferentes, não é versão


def test_lei_que_entra_na_semente_depois_da_primeira_noite_chega_ao_s3_e_ao_banco_com_a_esfera(semente):
    banco, s3 = Banco(), S3Falso()
    paginas = paginas_do_portal()
    an.rodar(banco, AMBIENTE, hoje=HOJE, s3=s3, cliente_dos_decretos=cliente(paginas), cliente_do_diario=diario(), abre_csv=CsvFalso())
    lotes = len(banco.normas)
    integra = "<p>LEI COMPLEMENTAR Nº 30, DE 3 DE MARÇO DE 2010</p><p>Art. 1º Trata as empresas pequenas.</p><p>Art. 2º Entra em vigor.</p>"
    pagina = pagina_da_norma(30, 301, integra, data="2010-03-03")
    novo = na.md_da_norma(na.le_norma(pagina), "lei complementar", 2010, "2026-12-22")
    (an.SEMENTE_DOS_DECRETOS / na.PASTA_DOS_DECRETOS / "lei_complementar_30_2010.md").write_text(novo, encoding="utf-8")
    paginas[na.NORMA.format(id=301)] = pagina
    botao = {**AMBIENTE, an.CHAVE_DECRETOS_AGORA: "1"}
    segunda = an.rodar(banco, botao, hoje=HOJE + dt.timedelta(days=1), s3=s3, cliente_dos_decretos=cliente(paginas),
                       cliente_do_diario=diario(), abre_csv=CsvFalso())
    assert segunda["semente_nova"] == ["lei_complementar_30_2010.md"]
    d = segunda["decretos"]
    assert d["mudados"] == [] and d["relidos"] == 3 and d["registros"]["normas_tocadas"] == ["lei_complementar municipal 30/2010"]
    assert len(banco.normas) == lotes + 1 and {(x["norma"], x["esfera"], x["numero"], x["artigo"]) for x in banco.normas[-1]} == {
        ("lei_complementar", "municipal", 30, "1"), ("lei_complementar", "municipal", 30, "2")}
    assert "decretos/decretos_contagem/lei_complementar_30_2010.md" in s3.nomes()
    terceira = an.rodar(banco, botao, hoje=HOJE + dt.timedelta(days=2), s3=s3, cliente_dos_decretos=cliente(paginas),
                        cliente_do_diario=diario(), abre_csv=CsvFalso())
    assert terceira["decretos"]["mudados"] == [] and terceira["decretos"]["gravacao"] is None and len(banco.normas) == lotes + 1


def test_a_busca_acha_a_lei_complementar_municipal_pelo_nome_que_o_redator_escreve(con):
    linhas = [npa.conferir_linha(r, "base") for r in _registros_da_semente() if r.get("esfera") == "municipal"]
    resultado = npa.gravar(con, linhas)
    assert resultado.novas == 197 and npa.gravar(con, linhas).iguais == 197
    achados = npa.buscar(con, norma="lei complementar 192/2015", artigo="18")
    assert [(x["norma"], x["situacao"]) for x in achados] == [("Lei Complementar Municipal 192/2015", "vigente")]
    assert "microempreendedores individuais" in achados[0]["texto"]
    antigas = npa.buscar(con, norma="lei complementar municipal 192/2015", artigo="18", incluir_antigas=True)
    assert [(x["situacao"], x["por_norma"]) for x in antigas] == [("substituida", "Lei Complementar 318/2022, art. 1º"), ("vigente", None)]
    assert npa.buscar(con, norma="lei 4747/2015", artigo="1")[0]["norma"] == "Lei Municipal 4.747/2015"
