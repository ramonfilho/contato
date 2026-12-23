"""A página da aba de fornecedores da tela do piloto (item 4.3 do cartão "Pesquisa de preços", 20/12/2026).

Entrada: a string de consulta do pedido (q, ordem, pagina) e a resposta da operação fornecedores.listar da função do banco
(contato/fornecedores_do_piloto.py).
Processamento: limpa os três parâmetros e monta o HTML com a casca da tela (contato/tela_visual.py). Esta peça não abre o banco e
não importa o psycopg, porque a partida a frio da tela não paga esse custo. Todo usuário logado recebe a mesma página (decisão 1088).
Saída: a página em /fornecedores, com os totais, quantos contratos ficaram fora por falta de CNPJ, a busca por nome ou CNPJ (formulário GET, que não grava nada),
a lista de empresas e, dentro de cada uma, os contratos. Não há rota que grave: POST em /fornecedores recebe 405 da própria tela.
"""
from __future__ import annotations

from decimal import Decimal
from urllib.parse import urlencode

from contato import tela_visual as visual

ROTA = "fornecedores"
ORDENS = {"nome": "Nome da empresa", "valor": "Maior valor contratado", "contratos": "Mais contratos"}
POR_PAGINA = 25


def parametros(consulta: dict[str, str]) -> dict:
    """q, ordem e página da URL, já limpos. O que não é uma ordem conhecida volta ao nome, e a página inválida volta à primeira."""
    ordem = consulta.get("ordem", "")
    pagina = consulta.get("pagina", "")
    return {"q": " ".join(consulta.get("q", "").split())[:80], "ordem": ordem if ordem in ORDENS else "nome",
            "pagina": int(pagina) if pagina.isdigit() and 1 <= int(pagina) <= 100_000 else 1}


def _consulta(p: dict, **troca) -> str:
    mistura = {**p, **troca}
    pares = [(k, str(mistura[k])) for k in ("q", "ordem", "pagina") if mistura.get(k) not in (None, "") and
             not (k == "ordem" and mistura[k] == "nome") and not (k == "pagina" and mistura[k] == 1)]
    return "?" + urlencode(pares) if pares else ""


def _cnpj(texto: str) -> str:
    return f"{texto[:2]}.{texto[2:5]}.{texto[5:8]}/{texto[8:12]}-{texto[12:]}" if len(texto) == 14 and texto.isdigit() else texto


def _dia(texto: str | None) -> str:
    """O dia no formato brasileiro, de um texto AAAA-MM-DD (com ou sem hora). Texto que não é data volta como veio."""
    t = (texto or "")[:10]
    return f"{t[8:10]}/{t[5:7]}/{t[0:4]}" if len(t) == 10 and t[4] == "-" and t[7] == "-" else (texto or "")


def _atualizado(texto: str | None) -> str:
    """A linha com o dia e a hora da última cópia boa dos contratos. Sem a marca no banco, a página não diz nada."""
    if not texto or len(texto) < 16:
        return ""
    return f'<p class="sub">Última atualização dos contratos: {visual._e(_dia(texto))}, às {visual._e(texto[11:16])}.</p>\n'


def _reais(valor) -> str:
    return visual.reais(Decimal(str(valor))) if valor is not None else "sem valor"


def _situacao(c: dict) -> str:
    rotulos = [c["situacao"]] if c.get("situacao") else []
    if c.get("rescindido"):
        rotulos.append("rescindido")
    if c.get("cancelada"):
        rotulos.append("cancelado")
    if c.get("aditivos"):
        rotulos.append(f"{c['aditivos']} aditivo(s)")
    return ", ".join(rotulos) or "sem situação"


def _contrato(c: dict) -> str:
    e = visual._e
    objeto = (f'<a href="{e(c["link"])}" rel="noopener" target="_blank">{e(c["objeto"])}{visual.icone("external", "ic mini")}</a>'
              if c.get("link") else e(c["objeto"]))
    return (f'<tr><td>{objeto}<br><span class="ajuda">Contrato {e(c["numero"])}</span></td>'
            f'<td>{e(c["secretaria"] or "Sem secretaria identificada")}</td>'
            f'<td class="num">{e(_reais(c["valor"]))}</td><td>{e(_dia(c["assinado_em"]))}</td><td>{e(_dia(c["vigencia_fim"]))}</td>'
            f'<td>{e(_situacao(c))}</td></tr>')


def _empresa(emp: dict) -> str:
    e = visual._e
    cabeca = ('<th scope="col">Objeto</th><th scope="col">Secretaria</th>'
              '<th scope="col" class="num">Valor</th><th scope="col">Assinado em</th><th scope="col">Vigência até</th><th scope="col">Situação</th>')
    contratos = ('<div class="br-table tabela-plano"><div class="responsive" tabindex="0" role="region" '
                 f'aria-label="Contratos de {e(emp["nome"])}"><table><thead><tr>{cabeca}</tr></thead><tbody>'
                 + "".join(_contrato(c) for c in emp["itens"]) + '</tbody></table></div></div>')
    n = emp["contratos"]
    return (f'<li class="br-card resultado"><span class="titulo">{e(emp["nome"])}</span>'
            f'<p>CNPJ {e(_cnpj(emp["cnpj"]))} · {visual.numero_br(n)} contrato{"" if n == 1 else "s"} · {e(_reais(emp["valor"]))} · '
            f'último contrato em {e(_dia(emp["ultimo"]) or "data não informada")}</p>'
            f'<details><summary>Ver {"o contrato" if n == 1 else f"os {visual.numero_br(n)} contratos"}</summary>{contratos}</details></li>')


def _paginacao(dados: dict, p: dict, base: str) -> str:
    total, pagina, paginas = dados["total"], dados["pagina"], dados["paginas"]
    e, ic = visual._e, visual.icone
    de, ate = (pagina - 1) * POR_PAGINA + 1, min(total, pagina * POR_PAGINA)

    def alvo(n: int) -> str:
        return f'{e(base)}/{ROTA}{e(_consulta(p, pagina=n))}'

    ant = (f'<li><a class="br-button circle" href="{alvo(pagina - 1)}" aria-label="Página anterior">{ic("back")}</a></li>' if pagina > 1 else
           f'<li><button type="button" class="br-button circle desligado" disabled aria-label="Página anterior">{ic("back")}</button></li>')
    prox = (f'<li><a class="br-button circle" href="{alvo(pagina + 1)}" aria-label="Próxima página">{ic("chevron")}</a></li>' if pagina < paginas else
            f'<li><button type="button" class="br-button circle desligado" disabled aria-label="Próxima página">{ic("chevron")}</button></li>')
    return (f'<div class="rodape-tabela"><p class="contagem" aria-live="polite">{visual.numero_br(de)} a {visual.numero_br(ate)} de '
            f'{visual.numero_br(total)} empresas</p><nav class="br-pagination" aria-label="Paginação"><ul>{ant}'
            f'<li><span class="page active" aria-current="page">{pagina}</span></li>{prox}</ul></nav></div>')


def pagina(*, base: str, cascata: dict, p: dict, dados: dict) -> str:
    e = visual._e
    r = dados["resumo"]
    um = r["fora"] == 1
    fora = (f'<p class="sub">{visual.numero_br(r["fora"])} contrato{"" if um else "s"} {"ficou" if um else "ficaram"} fora desta lista, '
            f'porque o registro {"dele" if um else "deles"} não traz o CNPJ da empresa.</p>\n' if r["fora"] else "")
    resumos = (f'<section class="resumos" aria-label="Totais">'
               f'<div class="resumo"><p class="rotulo">Empresas</p><p class="grande">{visual.numero_br(r["empresas"])}</p></div>'
               f'<div class="resumo"><p class="rotulo">Contratos</p><p class="grande">{visual.numero_br(r["contratos"])}</p></div>'
               f'<div class="resumo"><p class="rotulo">Valor contratado</p><p class="grande valor">{e(_reais(r["valor"]))}</p></div></section>')
    filtros = (f'<form class="filtros" method="get" action="{e(base)}/{ROTA}" aria-label="Buscar empresa">'
               f'<div class="br-input"><label for="f-q">Nome ou CNPJ</label>'
               f'<input id="f-q" name="q" type="search" maxlength="80" value="{e(p["q"])}" autocomplete="off"></div>'
               + visual._campo_select("f-ordem", "ordem", "Ordem", list(ORDENS.items()), p["ordem"]) +
               f'<div class="acoes"><button class="br-button primary" type="submit">Buscar</button>'
               f'<a class="br-button secondary" href="{e(base)}/{ROTA}">Limpar</a></div></form>')
    if not dados["empresas"]:
        area = (visual.estado_vazio("Nenhuma empresa encontrada.", f"Nenhum fornecedor bate com “{p['q']}”.",
                                    f'<a class="br-button secondary" href="{e(base)}/{ROTA}">Limpar a busca</a>') if p["q"] else
                visual.estado_vazio("Ainda não há contratos de fornecedores.", "Quando a cópia noturna trouxer os contratos, as empresas aparecem aqui."))
    else:
        lista = "".join(_empresa(emp) for emp in dados["empresas"])
        area = f'<ul class="resultados">{lista}</ul>{_paginacao(dados, p, base)}'
    corpo = (f'<div class="titulo-pagina"><h1>Fornecedores</h1></div>\n'
             f'<p class="sub">As empresas que já venderam para a prefeitura, com os contratos de cada uma.</p>\n'
             f'{_atualizado(dados.get("atualizado_em"))}'
             f'{resumos}\n{fora}{filtros}\n<section class="area-tabela" aria-labelledby="h-f"><div class="barra-tabela">'
             f'<h2 id="h-f">Empresas ({visual.numero_br(dados["total"])})</h2></div>{area}</section>')
    return visual.pagina_com_casca("Fornecedores", corpo, base=base, cascata=cascata, ativo=ROTA,
                                   migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Fornecedores", None)])
