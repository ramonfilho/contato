"""As tabelas dos documentos da compra no navegador: nenhuma palavra quebra no meio, e nenhuma coluna some na borda (27/12/2026).

Para que serve: em 390 a tabela de itens da requisição saía com "cad / eira" e a coluna Quantidade cortada, e o ano da tabela de impacto virava "202 / 7".
Entrada: as duas tabelas da requisição, montadas pela página do documento, com a folha de estilo do ar. Processamento: o navegador conta em quantas linhas cada palavra ficou, e se a tabela
passa da moldura. Saída: passa quando a lista de defeitos volta vazia. Sem o Playwright ou sem o navegador, o arquivo é pulado. O motor é o de CONTATO_TESTE_NAVEGADOR.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from contato import tela_do_documento
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do navegador

ESTILO = "".join((Path(tela_do_documento.__file__).parent / "tela_estatica" / nome).read_text(encoding="utf-8") for nome in ("tela.css", "compra.css"))
ITENS = {"titulo": "Itens", "cabeca": ["Item", "Descrição", "Código", "Quantidade", "Unidade", "Valor unitário", "Valor total"], "linhas": [
    ["1", "Cadeira giratória operacional, com apoio de braço regulável e revestimento impermeável", "CATMAT 150137", "1.200", "unidade", "R$ 1.049,90", "R$ 1.259.880,00"],
    ["2", "Longarina", "Sem código", "4", "conjunto", "R$ 890,00", "R$ 3.560,00"]]}
IMPACTO = {"titulo": "Impacto no orçamento", "cabeca": ["Exercício", "Ano", "Valor"], "linhas": [["Exercício corrente", "2027", "R$ 1.158.032,85"], ["1º exercício seguinte", "2028", "R$ 105.407,15"]]}
DEFEITOS = """() => { const ruins = [];
  for (const q of document.querySelectorAll('.quadro')) if (q.scrollWidth > q.clientWidth + 1) ruins.push(q.getAttribute('aria-label') + ' passa da borda');
  for (const c of document.querySelectorAll('.quadro th, .quadro td')) { const no = c.firstChild; if (!no || !c.offsetParent) continue;
    for (const m of no.data.matchAll(/[^\\s]+/g)) { const r = document.createRange(); r.setStart(no, m.index); r.setEnd(no, m.index + m[0].length);
      if (new Set([...r.getClientRects()].map(x => Math.round(x.top))).size > 1) ruins.push(m[0] + ' quebrou no meio'); } }
  return ruins; }"""


def abre(navegador, largura):  # noqa: F811
    pg = navegador.new_page(viewport={"width": largura, "height": 900})
    pg.set_content(f'<!doctype html><html lang="pt-BR"><style>{ESTILO}</style><body><main style="max-width:760px;margin:auto;padding:16px">{"".join(map(tela_do_documento._quadro, (ITENS, IMPACTO)))}</main>')
    return pg


@pytest.mark.parametrize("largura", [360, 390, 700, 1280])
def test_a_tabela_do_documento_cabe_e_nao_quebra_palavra(navegador, largura):  # noqa: F811
    pg = abre(navegador, largura)
    defeitos = pg.evaluate(DEFEITOS)
    nomes = pg.evaluate("() => [...document.querySelectorAll('td')].slice(3, 4).map(e => getComputedStyle(e, '::before').content)")
    pg.close()
    assert defeitos == []
    assert nomes == ['"Quantidade"' if largura <= 700 else "none"]          # com menos de 680 de moldura, cada dado leva o nome da coluna dele
