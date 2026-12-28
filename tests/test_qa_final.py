"""A bateria final acha o que ela diz que acha: cada regra recebe um texto ou uma página com o defeito, e a permissão recebe alguém que pode, que tem de aparecer como vazamento."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "scripts" / p) for p in ("qa_final", "prova_das_telas")]
paginas, quem_ve = pytest.importorskip("paginas"), pytest.importorskip("quem_ve")


@pytest.mark.parametrize("texto,regra", [
    ("O arquivo não veio. Tente de novo daqui a pouco.", "frase proibida"), ("Tente Novamente", "frase proibida"), ("Pode tentar outra vez", "frase proibida"), ("Faça login no sistema", "palavra de sistema"),
    ("O valor é None", "palavra de sistema"), ("Falta estudo_tecnico", "pedaço de código na tela"), ("Olá, {nome}", "pedaço de código na tela"), ("Compra \u2014 Saúde", "travessão"), ("Aberta em 2026-12-27", "data fora do formato do Brasil"),
    ("Prazo 27/12/26", "data fora do formato do Brasil"), ("Prazo 12/27/2026", "data fora do formato do Brasil"), ("Dec 27, 2026", "data fora do formato do Brasil")])
def test_cada_regra_acha_o_seu_defeito(texto, regra):
    assert regra in [r for r, _, _ in paginas.do_texto(texto)]


@pytest.mark.parametrize("texto", ["Aberta em 27/12/2026", "Decreto 826/2023, art. 3º", "Lei 14.133/2021", "Pregão 90012/2026", "18715409000150-1-000001/2026", "Fonte: https://pncp.gov.br/api/login", "O pedido volta para você em 2 dias"])
def test_o_texto_certo_nao_vira_defeito(texto):
    assert [a for a in paginas.do_texto(texto) if a[1] != "lista"] == []


def test_a_pagina_com_defeito_e_lida():
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as p:
        try:
            navegador = p.webkit.launch()
        except Exception:  # noqa: BLE001 - máquina sem o navegador da prova
            pytest.skip("sem o motor do Safari nesta máquina")
        pg = navegador.new_page(viewport={"width": 390, "height": 800})
        pg.set_content("""<main><button><svg width=20 height=20></svg></button><button aria-label="Fechar">x</button><input id=solto placeholder="Nome"><label for=certo>E-mail</label><input id=certo>
          <p style="width:80px;overflow:hidden;white-space:nowrap">Aquisição de papel sulfite para as escolas</p><p hidden>Tente de novo</p></main>""")
        lido = pg.evaluate(paginas.LE)
        navegador.close()
    assert len(lido["semNome"]) == 1 and len(lido["semRotulo"]) == 1 and "solto" in lido["semRotulo"][0] and lido["cortado"] == ["Aquisição de papel sulfite para as escolas"] and "Tente de novo" in lido["textos"]


def test_quem_pode_ver_aparece_como_vazamento(monkeypatch, tmp_path):
    """A contraprova da permissão: posta no lugar de quem é de fora, a pessoa da própria secretaria abre a compra e muda o banco, e o programa tem de dizer que falhou."""
    monkeypatch.setattr(quem_ve, "DE_FORA", {"saude": ("aprova",)})
    monkeypatch.setattr(quem_ve, "DE_DENTRO", {"saude": ("saude", "central")})
    monkeypatch.setattr(quem_ve, "PARADAS", ("estudo-tecnico",))
    monkeypatch.setenv("CONTATO_TESTE_BANCO_URL", "postgresql://127.0.0.1:5499/contato_teste")
    from comum import Anota
    from lugar import aberto
    with aberto(SimpleNamespace(onde="copia", motor="webkit", base="")) as (lugar, navegador):
        gente, anota = {q: quem_ve.Pedidos(navegador, lugar, q) for q in ("saude", "aprova", "central")}, Anota("quem_ve", tmp_path, "copia")
        quem_ve.enderecos(lugar, gente, anota)
        quem_ve.envios(lugar, gente, anota, so="compra anotar")
    assert {x["situacao"] for x in anota.linhas if "pelo endereço" in x["nome"]} == {"falhou"}
    assert "falhou" in {x["situacao"] for x in anota.linhas if "aprova manda direto" in x["nome"]}
