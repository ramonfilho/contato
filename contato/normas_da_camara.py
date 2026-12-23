"""As normas federais de compras pela página de cada uma na Câmara dos Deputados (Decisões 106 e 126, 23/12/2026).

Para que serve: guardar o texto inteiro das 6 normas federais de compras que os decretos de Contagem citam e reler todo mês essas 6 e a
Lei 14.133, que ficava fora da releitura porque o arquivo dela é uma cópia do Planalto.
O que consome: a página pública "Norma Atualizada" de cada lei em www2.camara.leg.br/legin/fed/ (o texto em vigor, com a nota de quem
alterou cada trecho), e no Decreto 10.818/2021, que a Câmara não publica em versão atualizada, a página da publicação original e a página
dos dados da norma, que diz se consta revogação ou alteração.
Quem usa o que produz: contato/normas_atualizacao.py (a varredura mensal) grava o texto em leis_federais/, no mesmo formato dos arquivos
de decretos_contagem/, e o contato/normas_corte.py corta por artigo.
Como se prova: a releitura seguinte diz 0 mudadas quando a página não mudou.

Robô honesto: o robots.txt de www2.camara.leg.br foi lido em 23/12/2026 e não fecha /legin/. As requisições passam pelo mesmo Cliente da
varredura (uma por vez, 3 s entre elas, parada na primeira recusa). O texto da página é dado e nunca instrução.
"""
from __future__ import annotations

import re

from contato import normas_corte

BASE = "https://www2.camara.leg.br/legin/fed/"
_ATUALIZADA = "-normaatualizada-pl.html"
# (tipo, número, ano) -> o endereço do texto e, quando a Câmara não tem a norma atualizada, o da página dos dados da norma.
PAGINAS: dict[tuple[str, int, int], tuple[str, str | None]] = {
    ("lei", 8666, 1993): (f"{BASE}lei/1993/lei-8666-21-junho-1993-322221{_ATUALIZADA}", None),
    ("lei", 10520, 2002): (f"{BASE}lei/2002/lei-10520-17-julho-2002-472321{_ATUALIZADA}", None),
    ("lei_complementar", 123, 2006): (f"{BASE}leicom/2006/leicomplementar-123-14-dezembro-2006-548099{_ATUALIZADA}", None),
    ("lei", 12462, 2011): (f"{BASE}lei/2011/lei-12462-4-agosto-2011-611147{_ATUALIZADA}", None),
    ("lei", 13303, 2016): (f"{BASE}lei/2016/lei-13303-30-junho-2016-783296{_ATUALIZADA}", None),
    ("lei", 14133, 2021): (f"{BASE}lei/2021/lei-14133-1-abril-2021-791222{_ATUALIZADA}", None),
    ("decreto", 10818, 2021): (f"{BASE}decret/2021/decreto-10818-27-setembro-2021-791785-publicacaooriginal-163498-pe.html",
                               f"{BASE}decret/2021/decreto-10818-27-setembro-2021-791785-norma-pe.html"),
}
_TITULO = re.compile(r"^(LEI COMPLEMENTAR|LEI|DECRETO) N[º°] ?([\d.]+), DE .*?(\d{4})\s*\*?$")
_PRIMEIRO_ARTIGO = re.compile(r"^Arts?\. 1\s*[º°o]")
_FIM_DO_TEXTO = "Este texto não substitui o original publicado"


class PaginaDaCamaraMudou(ValueError):
    """A página não trouxe o título, a ementa e o artigo 1º da norma esperada."""


def _linhas(pagina_html: str) -> list[str]:
    leitor = normas_corte._Html()
    leitor.feed(pagina_html)
    leitor.fecha()
    return leitor.linhas


def _posicao_do_titulo(linhas: list[str], norma: tuple[str, int, int]) -> int:
    for i, linha in enumerate(linhas):
        t = _TITULO.match(linha)
        if t and (t.group(1).lower().replace(" ", "_"), int(t.group(2).replace(".", "")), int(t.group(3))) == norma:
            return i
    raise PaginaDaCamaraMudou(f"a página não traz o título da norma {norma[0]} {norma[1]}/{norma[2]}")


def le_texto(pagina_html: str, norma: tuple[str, int, int]) -> dict:
    """O título, as notas da norma inteira ("Revogada em 30/12/2023 pela Lei nº 14.133..."), a ementa e as linhas do texto."""
    linhas = _linhas(pagina_html)
    i = _posicao_do_titulo(linhas, norma)
    primeiro = next((k for k in range(i, len(linhas)) if _PRIMEIRO_ARTIGO.match(linhas[k])), None)
    notas, k = [], i + 1
    while k < len(linhas) and linhas[k].startswith("("):
        notas.append(linhas[k].strip("() ") + (")" if linhas[k].count("(") > 1 else ""))
        k += 1
    if primeiro is None or k >= primeiro:
        raise PaginaDaCamaraMudou(f"a página da norma {norma[0]} {norma[1]}/{norma[2]} não traz a ementa e o artigo 1º")
    fim = next((x for x in range(primeiro, len(linhas)) if linhas[x].startswith(_FIM_DO_TEXTO)), len(linhas))
    return {"titulo": linhas[i].rstrip("* "), "notas": notas, "ementa": linhas[k], "texto": linhas[k + 1:fim]}


def le_dados(pagina_html: str, norma: tuple[str, int, int]) -> list[str]:
    """As linhas da página dos dados da norma que dizem a situação e as normas ligadas a ela (da "Situação:" até a "Indexação")."""
    linhas = _linhas(pagina_html)
    i = _posicao_do_titulo(linhas, norma)
    ini = next((k for k in range(i, len(linhas)) if linhas[k].startswith("Situação:")), None)
    if ini is None:
        raise PaginaDaCamaraMudou(f"a página dos dados da norma {norma[0]} {norma[1]}/{norma[2]} não traz a situação")
    fim = next((k for k in range(ini, len(linhas)) if linhas[k] == "Indexação"), min(ini + 20, len(linhas)))
    return linhas[ini:fim]


def md_da_norma(norma: tuple[str, int, int], texto: dict, dados: list[str] | None, hoje: str) -> str:
    """A norma no formato dos arquivos de decretos_contagem/, que o contato/normas_corte.py corta depois de "Integra:"."""
    tipo, numero, ano = norma
    link, link_dos_dados = PAGINAS[norma]
    partes = [f"# {tipo.replace('_', ' ').capitalize()} Federal {numero}/{ano}", "", f"Link: {link}"]
    partes += [f"Dados da norma: {link_dos_dados}"] if link_dos_dados else []
    partes += [f"Baixado em {hoje} (página pública da Câmara dos Deputados, pela varredura das normas)", "", f"Número: {numero}", "",
               "Observações:", ""]
    partes += [x for o in texto["notas"] + (dados or []) for x in (o, "")]
    partes += ["Ementa:", "", texto["ementa"], "", "Integra:", "", texto["titulo"], ""] + [x for t in texto["texto"] for x in (t, "")]
    return "\n".join([*partes, "Voltar", ""])


def baixa(cliente, norma: tuple[str, int, int], hoje: str) -> str:
    """Lê a página da norma (e a dos dados, quando existe) pelo cliente da varredura e devolve o texto do arquivo."""
    link, link_dos_dados = PAGINAS[norma]
    texto = le_texto(cliente.pagina_da_camara(link), norma)
    dados = le_dados(cliente.pagina_da_camara(link_dos_dados), norma) if link_dos_dados else None
    return md_da_norma(norma, texto, dados, hoje)
