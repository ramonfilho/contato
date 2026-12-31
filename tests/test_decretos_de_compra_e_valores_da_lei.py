"""Os 4 decretos de compra citados (Decisão 150), os 7 que só o estado da nuvem tinha (Decisão 151) e o aviso semanal do decreto anual
que atualiza os valores da Lei 14.133 (Decisão 152), de 23/12/2026. Nenhum teste abre a internet nem a AWS."""
from __future__ import annotations

import datetime as dt
import json
import shutil

import pytest

from contato import atualizacao_da_noite as an
from contato import db, normas_corte, normas_da_camara
from contato import normas_atualizacao as na
from contato import normas_por_artigo as npa
from contato import valores_da_lei as vl
from contato.lambdas import compras_banco
from tests.test_atualizacao_da_noite import AMBIENTE, Banco, CsvFalso, S3Falso, diario, semente  # noqa: F401
from tests.test_normas_atualizacao import cliente, paginas_do_portal

SEMENTE = an.SEMENTE_DOS_DECRETOS
QUATRO = {(138, 2013): 6, (657, 2016): 2, (956, 2019): 2, (1261, 2019): 2}
SETE = {(175, 2005): 3, (48, 2017): 4, (851, 2019): 2, (1094, 2019): 3, (1122, 2019): 4, (1797, 2025): 3, (1805, 2026): 3}
PAGINA = normas_da_camara.PAGINAS[vl.LEI][0]


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


def _registros() -> list[dict]:
    arquivo = SEMENTE / na.PASTA_DOS_DECRETOS / na.ARQUIVO_DOS_REGISTROS
    return [json.loads(x) for x in arquivo.read_text(encoding="utf-8").splitlines() if x.strip()]


# ---------- Decisões 150 e 151 ----------

def test_os_11_decretos_estao_na_semente_com_o_link_e_a_contagem_de_linhas():
    registros = _registros()
    for (numero, ano), linhas in {**QUATRO, **SETE}.items():
        texto = (SEMENTE / na.PASTA_DOS_DECRETOS / f"decreto_{numero}_{ano}.md").read_text(encoding="utf-8")
        assert "/legislacao/view/" in texto
        assert sum((r["norma"], r["numero"], r["ano"]) == ("decreto", numero, ano) for r in registros) == linhas
    assert sum(QUATRO.values()) == 12 and sum(SETE.values()) == 22


def test_dos_17_citados_sobram_13_sem_guardar():
    fora = {(c["numero"], c["ano"]) for c in na.citadas_fora_da_base(SEMENTE) if c["decreto_de_contagem"]}
    assert len(fora) == 13 and fora.isdisjoint(QUATRO) and fora.isdisjoint(SETE)


def test_o_banco_refeito_so_pelo_repositorio_tem_as_70_normas_e_as_1673_linhas_sem_o_historico(con):
    resultado = npa.carregar(con, SEMENTE / na.PASTA_DOS_DECRETOS / na.ARQUIVO_DOS_REGISTROS)
    assert (resultado.novas, resultado.normas_do_catalogo) == (1673, 70)
    assert con.execute("SELECT count(*) AS n FROM norma_artigo_anterior").fetchone()["n"] == 0   # os textos trocados só moram no banco


# ---------- Decisão 152 ----------

def pagina_da_lei(decreto: str = "12.807, de 29/12/2025", artigos: tuple[str, ...] = ("6", "75")) -> str:
    corpo = "".join(f"<p>Art. {n}. Texto.{f' (Vide Decreto nº {decreto})' if str(n) in artigos else ''}</p>" for n in range(10, 80))
    primeiros = "".join(f"<p>Art. {n}º Texto.{f' (Vide Decreto nº {decreto})' if str(n) in artigos else ''}</p>" for n in range(1, 10))
    return f"<p>LEI Nº 14.133, DE 1º DE ABRIL DE 2021</p><p>Lei de licitações.</p><p>O PRESIDENTE DA REPÚBLICA</p>{primeiros}{corpo}"


@pytest.fixture
def raiz(tmp_path):
    shutil.copytree(SEMENTE / normas_corte.PASTA_FEDERAL, tmp_path / normas_corte.PASTA_FEDERAL)
    return tmp_path


def noites(raiz, de: dt.date, ate: dt.date, pagina_do_dia) -> list[tuple[str, dict]]:
    saida = []
    while de <= ate:
        saida.append((de.isoformat(), vl.confere(raiz, cliente({PAGINA: pagina_do_dia(de)}), de)))
        de += dt.timedelta(days=1)
    return saida


def test_le_5_vezes_na_janela_e_nunca_fora_dela(raiz):
    tudo = noites(raiz, dt.date(2026, 12, 23), dt.date(2027, 3, 1), lambda d: pagina_da_lei())
    assert [d for d, r in tudo if r["rodou"]] == ["2026-12-29", "2027-01-05", "2027-01-12", "2027-01-19", "2027-01-26"]
    assert not [r for _, r in tudo if r["aviso"] or r["nota"]]


def test_o_decreto_do_ano_avisa_uma_vez_para_a_leitura_e_ela_volta_no_ano_seguinte(raiz):
    def pagina(dia):
        return pagina_da_lei("13.900, de 30/12/2026") if dia >= dt.date(2027, 1, 3) else pagina_da_lei()

    tudo = noites(raiz, dt.date(2026, 12, 23), dt.date(2027, 12, 29), pagina)
    assert [d for d, r in tudo if r["rodou"]] == ["2026-12-29", "2027-01-05", "2027-12-29"]
    avisos = [(d, a) for d, r in tudo for a in r["aviso"]]
    assert [d for d, _ in avisos] == ["2027-01-05"]
    assert "Decreto Federal 13.900/2026, nos arts. 6, 75: é o decreto do ano" in avisos[0][1]


@pytest.mark.parametrize("nota, nome", [
    ("(Vide Portaria MGI nº 10.379, de 30/12/2026)", "Portaria MGI nº 10.379/2026"),
    ("(Vide Portaria nº 10.379, de 30/12/2026, do MGI)", "Portaria nº 10.379/2026"),
    ("(Vide Decreto nº 12.807, de 29/12/2025, e Portaria MGI nº 10.379, de 30/12/2026)", "Portaria MGI nº 10.379/2026")])
def test_a_portaria_do_ano_avisa_como_o_decreto(raiz, nota, nome):
    """Os valores de 2027 saíram por portaria. A página da Câmara pode citar só ela, ou ela ao lado do decreto que já estava lá."""
    def pagina(dia):
        return pagina_da_lei().replace("(Vide Decreto nº 12.807, de 29/12/2025)", nota) if dia >= dt.date(2027, 1, 3) else pagina_da_lei()

    tudo = noites(raiz, dt.date(2026, 12, 29), dt.date(2027, 1, 31), pagina)
    assert [d for d, r in tudo if r["rodou"]] == ["2026-12-29", "2027-01-05"]
    avisos = [a for _, r in tudo for a in r["aviso"]]
    assert len(avisos) == 1 and f"cita uma portaria nova, a {nome}, nos arts. 6, 75: é a portaria do ano" in avisos[0]


def test_so_a_nota_de_decreto_ou_de_portaria_conta():
    pagina = pagina_da_lei().replace("(Vide Decreto nº 12.807, de 29/12/2025)", "(Vide ADI nº 6.890/2021) (Vide Decreto-Lei nº 200, de 25/2/1967) pela Portaria MGI nº 1, de 2/1/2027")
    assert vl.decretos_citados(normas_da_camara.le_texto(pagina, vl.LEI)["texto"]) == {}
    guardada = (SEMENTE / normas_corte.LEI_NA_CAMARA_REFERENCIA).read_text(encoding="utf-8")
    assert list(vl.decretos_citados(normas_corte.linhas_do_md(guardada)[0])) == ["12.807/2025"]


def test_decreto_novo_fora_do_artigo_da_dispensa_avisa_e_a_leitura_continua(raiz):
    tudo = noites(raiz, dt.date(2026, 12, 29), dt.date(2027, 1, 12), lambda d: pagina_da_lei("13.901, de 30/12/2026", ("6",)))
    assert [d for d, r in tudo if r["rodou"]] == ["2026-12-29", "2027-01-05", "2027-01-12"]
    assert [d for d, r in tudo if r["aviso"]] == ["2026-12-29"]


def test_a_releitura_mensal_que_troca_a_pagina_guardada_nao_esconde_o_decreto(raiz):
    guardada = raiz / normas_corte.LEI_NA_CAMARA
    guardada.write_text(guardada.read_text(encoding="utf-8").replace("12.807, de 29/12/2025", "13.900, de 30/12/2026"), encoding="utf-8")
    r = vl.confere(raiz, cliente({PAGINA: pagina_da_lei("13.900, de 30/12/2026")}), dt.date(2027, 1, 5))
    assert len(r["aviso"]) == 1


def test_a_leitura_que_cai_tenta_na_noite_seguinte_e_a_terceira_avisa_uma_vez(raiz):
    tudo = noites(raiz, dt.date(2026, 12, 29), dt.date(2027, 1, 2), lambda d: "<p>Página em manutenção</p>")
    assert [bool(r["nota"]) for _, r in tudo] == [True, True, False, True, True]
    assert [bool(r["aviso"]) for _, r in tudo] == [False, False, True, False, False]
    r = vl.confere(raiz, cliente({PAGINA: pagina_da_lei()}), dt.date(2027, 1, 3))
    assert r["rodou"] and not r["aviso"] and json.loads((raiz / vl.ARQUIVO).read_text())["falhas"] == 0


def test_a_noite_inteira_leva_o_aviso_e_guarda_o_estado_no_s3(semente):  # noqa: F811
    shutil.copytree(SEMENTE / normas_corte.PASTA_FEDERAL / "referencia", an.SEMENTE_DOS_DECRETOS / normas_corte.PASTA_FEDERAL / "referencia")
    s3 = S3Falso()
    paginas = {**paginas_do_portal(), PAGINA: pagina_da_lei("13.900, de 30/12/2026")}

    def noite(dia):
        return an.rodar(Banco(), AMBIENTE, hoje=dia, s3=s3, cliente_dos_decretos=cliente(paginas), cliente_do_diario=diario(), abre_csv=CsvFalso())

    primeira, segunda = noite(dt.date(2026, 12, 30)), noite(dt.date(2026, 12, 31))
    assert primeira["valores_da_lei"]["novos"] == ["13.900/2026"] and any("Decreto Federal 13.900/2026" in a for a in primeira["aviso"])
    assert segunda["valores_da_lei"]["rodou"] is False and not any("13.900" in a for a in segunda["aviso"])
