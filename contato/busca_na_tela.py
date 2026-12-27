"""A página da busca geral, a caixa no alto de toda tela (26/12/2026; antes ela morava em contato/tela_visual.py).

Para que serve: mostrar o que bate com o texto, deixar a pessoa escolher o tipo de coisa que quer ver e andar pelas páginas.
O que consome: a operação busca.buscar da função do banco (contato/busca_do_piloto.py), que já devolve só o que a pessoa pode ver.
Quem usa: a rota /busca de contato/tela_do_piloto.py. Como se prova: tests/test_busca_e_custo_do_piloto.py.

Entrada: q, tipo e pagina do endereço. O tipo e a página moram no endereço, e por isso o voltar do navegador e o link copiado abrem a mesma lista.
O que acontece: sem tipo, cada tipo mostra a primeira página dele, e os números embaixo levam às outras. Com o tipo, a lista é só dele. A escolha do tipo traz
quantos há de cada um, e o tela.js abre a lista na hora em que a pessoa escolhe. Sem JavaScript, o botão Ver faz isso.
Saída: o HTML da página.
"""
from __future__ import annotations

from decimal import Decimal
from urllib.parse import urlencode

from contato import situacao_do_contrato
from contato import tela_visual as visual
from contato.nome_da_compra import titulo_limpo

ROTA = "busca"
TIPOS = ("andamento", "plano", "compra", "contrato", "documento")
PAGINA_MAXIMA = 100_000


def parametros(consulta: dict[str, str]) -> dict:
    """q, tipo e página do endereço, já limpos. O que não é um tipo conhecido vira todos, e a página só vale com um tipo."""
    tipo, pagina = consulta.get("tipo", ""), consulta.get("pagina", "")
    tipo = tipo if tipo in TIPOS else ""
    return {"q": consulta.get("q", "")[:80], "tipo": tipo,
            "pagina": int(pagina) if tipo and pagina.isdecimal() and pagina.isascii() and 1 <= int(pagina) <= PAGINA_MAXIMA else 1}


def _situacao(i: dict) -> str | None:
    return situacao_do_contrato.em_palavras(i, i["vigencia_fim"]) if i["tipo"] == "contrato" and "vigencia_fim" in i else i.get("situacao")


def _linha_do_resultado(i: dict, base: str = "") -> str:
    """Um resultado da busca: título (com link para a fonte quando há), e embaixo secretaria, valor, número e fornecedor."""
    nome = i["titulo"] if i["tipo"] in ("andamento", "documento") else titulo_limpo(i["titulo"])
    titulo = (f'<a class="titulo" href="{visual._e(base)}/compra?processo={int(i["processo"])}">{visual._e(nome)}</a>' if i["tipo"] == "andamento" else
              f'<a class="titulo" href="{visual._e(i["link"])}" rel="noopener" target="_blank"><span class="duas-linhas">{visual._e(nome)}</span>{visual.icone("external", "ic mini")}</a>'
              if i.get("link") else f'<span class="titulo duas-linhas">{visual._e(nome)}</span>')
    partes = [i["secretaria"] or "Sem secretaria identificada"]
    if i.get("valor") is not None:
        partes.append(visual.reais(Decimal(str(i["valor"]))))
    if i.get("numero"):
        partes.append(("Pedido " if i["tipo"] == "andamento" else "Compra " if i["tipo"] in ("compra", "documento") else "Contrato " if i["tipo"] == "contrato" else "Plano ") + str(i["numero"]))
    if i.get("fornecedor"):
        partes.append("Fornecedor: " + i["fornecedor"])
    extra = " · ".join(x for x in (i.get("modalidade"), _situacao(i), ("achou em: " + i["campo"]) if i.get("campo") else None,
                                   "parecido com o que você digitou" if i.get("acerto") == "aproximado" else None) if x)
    mais = ""
    if i.get("compra"):   # resultado do texto de um documento: a compra e o trecho, com a palavra em destaque
        mais += f'<p>Compra: {visual._e(titulo_limpo(i["compra"]))}</p>'
    if i.get("trecho"):
        t, d = i["trecho"], i.get("destaque")
        corpo = f'{visual._e(t[:d[0]])}<mark>{visual._e(t[d[0]:d[1]])}</mark>{visual._e(t[d[1]:])}' if d else visual._e(t)
        mais += f'<p class="trecho">{corpo}</p>'
    return (f'<li class="br-card resultado">{titulo}<p>{visual._e(" · ".join(partes))}</p>'
            + (f'<p>{visual._e(extra)}</p>' if extra else "") + mais + '</li>')


def _escolha_do_tipo(base: str, q: str, tipo: str, grupos: list[dict]) -> str:
    total = sum(g["total"] for g in grupos)
    opcoes = [("", "Tudo", total), *((g["tipo"], g["rotulo"], g["total"]) for g in grupos)]
    itens = "".join(f'<option value="{valor}"{" selected" if valor == tipo else ""}{"" if n else " disabled"}>{visual._e(nome)} ({visual.numero_br(n)})</option>'
                    for valor, nome, n in opcoes)
    return (f'<form class="escolha-do-tipo" method="get" action="{visual._e(base)}/{ROTA}" autocomplete="off" aria-label="Tipo de resultado">'
            f'<input type="hidden" name="q" value="{visual._e(q)}"><div class="br-input campo-select"><label for="b-tipo">O que você quer ver</label>'
            f'<select id="b-tipo" name="tipo" data-abre-ao-escolher>{itens}</select></div><noscript><button class="br-button secondary" type="submit">Ver</button></noscript></form>')


def _grupos(resultado: dict) -> list[dict]:
    """As compras em andamento na frente dos outros tipos. A função do banco de antes de 27/12/2026 não manda esse grupo."""
    return [*([resultado["em_andamento"]] if resultado.get("em_andamento") else []), *resultado["grupos"]]


def _compras_parecidas(base: str, q: str, cascata: dict) -> str:
    """O caminho para a mesma procura do pedido, em Contagem e em outros órgãos: a mesma palavra dá as mesmas compras, e a que já foi procurada sai do que está guardado."""
    return (f'<section aria-labelledby="g-parecidas"><h2 id="g-parecidas">Compras parecidas</h2><div class="br-card"><p>Veja as compras mais parecidas com “{visual._e(q)}” em Contagem e em '
            f'outros órgãos, na mesma procura do pedido.</p><form method="post" action="{visual._e(base)}/compras-parecidas"><input type="hidden" name="token" value="{visual._e(cascata.get("token", ""))}">'
            f'<input type="hidden" name="texto" value="{visual._e(q)}"><button class="br-button secondary small" type="submit">Ver as compras parecidas</button></form></div></section>')


def pagina(*, base: str, cascata: dict, p: dict, resultado: dict | None) -> str:
    """A busca geral: o que bate com o texto no plano anual, nas compras, nos contratos e nos documentos das compras, só do que a pessoa pode ver."""
    e, q, tipo = visual._e, p["q"], p["tipo"]
    if resultado is None:
        titulo, onde = ("Digite ao menos 2 letras.", "o texto dos editais.") if q else ("Digite o que procura.", "o texto dos editais de tudo que você pode ver.")
        area = visual.estado_vazio(titulo, f"A busca olha o objeto, a secretaria, o fornecedor, o número da compra e {onde}")
    elif not any(g["total"] for g in _grupos(resultado)):
        area = visual.estado_vazio("Nada encontrado.", f"Nada bate com “{q}” no que você pode ver.") + _compras_parecidas(base, q, cascata)
    else:
        # a função de antes de 26/12/2026 não diz a página nem a data de fim do contrato, e manda até 25 de cada tipo: na publicação a tela troca uns 11 segundos antes dela
        grupos, por, qual_pagina = _grupos(resultado), resultado.get("por_pagina", 25), resultado.get("pagina", 1)
        total = sum(g["total"] for g in grupos)
        area = (f'<p class="sub" aria-live="polite">{visual.numero_br(total)} resultado{"" if total == 1 else "s"} para “{e(q)}”.</p>'
                + _escolha_do_tipo(base, q, tipo, grupos))
        for g in grupos:
            if tipo and g["tipo"] == tipo and not g["total"]:
                area += visual.estado_vazio("Nada encontrado deste tipo.", f"Nada em {g['rotulo']} bate com “{q}”. Escolha outro tipo acima.")
            if not g["total"] or (tipo and g["tipo"] != tipo):
                continue
            endereco = lambda n, qual=g["tipo"]: f"{base}/{ROTA}?" + urlencode({"q": q, "tipo": qual, **({"pagina": n} if n > 1 else {})})  # noqa: E731
            paginas = visual.paginas_numeradas(g["total"], qual_pagina, por, endereco, f"Páginas de {g['rotulo']}") if g["total"] > por else ""
            area += (f'<section aria-labelledby="g-{e(g["tipo"])}"><h2 id="g-{e(g["tipo"])}">{e(g["rotulo"])} ({visual.numero_br(g["total"])})</h2>'
                     f'<ul class="resultados">{"".join(_linha_do_resultado(i, base) for i in g["itens"])}</ul>{paginas}</section>')
        area += "" if tipo else _compras_parecidas(base, q, cascata)
    return visual.pagina_com_casca("Busca", f"<h1>Busca</h1>\n{area}", base=base, cascata=cascata, busca=q,
                                   migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Busca", None)])
