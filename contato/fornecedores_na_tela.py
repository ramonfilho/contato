"""A página da aba de fornecedores da tela do piloto (item 4.3 do cartão "Pesquisa de preços", 20/12/2026).

Entrada: a string de consulta do pedido (q, ordem, pagina) e a resposta da operação fornecedores.listar da função do banco
(contato/fornecedores_do_piloto.py).
Processamento: limpa os três parâmetros e monta o HTML com a casca da tela (contato/tela_visual.py). Esta peça não abre o banco e
não importa o psycopg, porque a partida a frio da tela não paga esse custo. Todo usuário logado recebe a mesma página (decisão 1088).
Os contratos da empresa em outros órgãos (parte 2, Decisão 205, 23/12/2026): quando a pessoa abre uma empresa, o tela.js pede
/fornecedores?empresa=<CNPJ>&pedaco=1 e põe a resposta dentro dela. Sem JavaScript, o botão leva à página da empresa, com a mesma lista. O
pedido vai à operação contratos_de_fora.da_empresa da função carga-mapa-compras-edital-de-fora, que a tela já pode chamar.
Saída: a página em /fornecedores, com os totais, quantos contratos ficaram fora por falta de CNPJ, a busca por nome ou CNPJ (formulário GET, que não grava nada),
a lista de empresas e, dentro de cada uma, os contratos. Não há rota que grave: POST em /fornecedores recebe 405 da própria tela.
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

from contato import nuvem
from contato import tela_visual as visual
from contato.porta_do_cpf import para_o_log

ROTA = "fornecedores"
ORDENS = {"nome": "Nome da empresa", "valor": "Maior valor contratado", "contratos": "Mais contratos"}
POR_PAGINA = 25
VARIAVEL_FUNCAO_DE_FORA = "CONTATO_TELA_FUNCAO_EDITAL_DE_FORA"   # a mesma das compras parecidas. Vazia, a aba mostra só os contratos daqui
OP_DE_FORA = "contratos_de_fora.da_empresa"
TEMPO_DE_FORA_S = 10.0            # o banco corta a leitura aos 5 s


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


def buscar_em_outros_orgaos(funcao: str, emp: dict, invocar: Callable[..., Any] | None = None) -> dict:
    """Os contratos da empresa em outros órgãos. Qualquer falha levanta NuvemErro."""
    r = (invocar or nuvem.invocar)(funcao, {"op": OP_DE_FORA, **{c: emp[c] for c in ("cnpj", "orgaos", "ibge")}}, leitura_s=TEMPO_DE_FORA_S)
    if not isinstance(r, dict) or r.get("ok") is not True or not isinstance(r.get("resultado"), dict):
        raise nuvem.NuvemErro(para_o_log(r.get("erro") if isinstance(r, dict) else type(r).__name__)[:200])
    return r["resultado"]


def _guardados(g: dict) -> str:
    """Desde que dia os contratos estão guardados, e o período que a cópia do portal ainda não trouxe."""
    if not g.get("desde"):
        return ""
    falta = (f' Os publicados de {_dia(g["faltam_de"])} a {_dia(g["faltam_ate"])} ainda estão sendo copiados e podem faltar aqui.'
             if g.get("faltam_de") else "")
    return f'<p class="ajuda">Guardamos os contratos publicados no portal nacional desde {_dia(g["desde"])}.{falta}</p>'


def _contrato_de_fora(c: dict) -> str:
    e = visual._e
    link = c.get("link") if str(c.get("link") or "").startswith(("https://", "http://")) else None
    objeto = (f'<a href="{e(link)}" rel="noopener" target="_blank">{e(c["objeto"])}{visual.icone("external", "ic mini")}</a>' if link else e(c["objeto"]))
    onde = " - ".join(str(c[k]) for k in ("municipio", "uf") if c.get(k))
    return (f'<tr><td>{e(c["orgao"] or "Órgão não informado")}<br><span class="ajuda">{e(onde)}</span></td><td>{objeto}</td>'
            f'<td class="num">{e(_reais(c["valor_final"]))}</td><td>{e(_dia(c["assinada_em"]))}</td><td>{e(_dia(c["fim"]))}</td>'
            f'<td>{e(_situacao(c))}</td></tr>')


def outros_orgaos(emp: dict, dados: dict) -> str:
    """O pedaço com os contratos em outros órgãos, igual dentro da aba e na página da empresa."""
    e, contratos = visual._e, dados["contratos"]
    n, orgaos = len(contratos), len({(c["orgao"], c["municipio"], c["uf"]) for c in contratos})
    if not n:
        corpo = "<p>Não há contrato desta empresa com outro órgão entre os que temos guardados.</p>"
    else:
        quantos = (f"Os {visual.numero_br(n)} contratos mais recentes" if dados["ha_mais"] else
                   f'{visual.numero_br(n)} contrato{"" if n == 1 else "s"}')
        cabeca = "".join(f'<th scope="col"{classe}>{t}</th>' for t, classe in (
            ("Órgão", ""), ("Objeto", ""), ("Valor", ' class="num"'), ("Assinado em", ""), ("Vigência até", ""), ("Situação", "")))
        corpo = (f'<p>{quantos}, em {visual.numero_br(orgaos)} órgão{"" if orgaos == 1 else "s"}.</p>'
                 '<div class="br-table tabela-plano"><div class="responsive" tabindex="0" role="region" '
                 f'aria-label="Contratos de {e(emp["nome"])} em outros órgãos"><table><thead><tr>{cabeca}</tr></thead><tbody>'
                 + "".join(_contrato_de_fora(c) for c in contratos) + "</tbody></table></div></div>")
    return f'<div class="outros-orgaos"><h3 class="h-mini">Em outros órgãos</h3>{visual.com_rotulos(corpo)}{_guardados(dados["guardados"])}</div>'


def _lugar_dos_outros(emp: dict, base: str) -> str:
    alvo = visual._e(f'{base}/{ROTA}?empresa={emp["cnpj"]}')
    return (f'<div class="outros-orgaos" data-outros="{alvo}"><p class="espera" role="status" hidden>{visual.icone("refresh")}'
            '<span>Buscando os contratos em outros órgãos.</span></p>'
            f'<a class="br-button secondary" href="{alvo}">Ver os contratos em outros órgãos</a></div>')


def pagina_da_empresa(*, base: str, cascata: dict, emp: dict, dados: dict) -> str:
    e = visual._e
    corpo = (f'<div class="titulo-pagina"><h1>{e(emp["nome"])}</h1></div>\n<p class="sub">CNPJ {e(_cnpj(emp["cnpj"]))}</p>\n'
             f'{outros_orgaos(emp, dados)}\n<p><a class="br-button secondary" href="{e(base)}/{ROTA}?q={e(emp["cnpj"])}">Voltar para a empresa</a></p>')
    return visual.pagina_com_casca(emp["nome"], corpo, base=base, cascata=cascata, ativo=ROTA,
                                   migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Fornecedores", f"{base}/{ROTA}"), (emp["nome"], None)])


def _empresa(emp: dict, base: str, de_fora: bool) -> str:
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
            f'<details><summary>Ver {"o contrato" if n == 1 else f"os {visual.numero_br(n)} contratos"}</summary>{contratos}{_lugar_dos_outros(emp, base) if de_fora else ""}</details></li>')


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


def pagina(*, base: str, cascata: dict, p: dict, dados: dict, de_fora: bool = False) -> str:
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
        lista = "".join(_empresa(emp, base, de_fora) for emp in dados["empresas"])
        area = f'<ul class="resultados">{lista}</ul>{_paginacao(dados, p, base)}'
    corpo = (f'<div class="titulo-pagina"><h1>Fornecedores</h1></div>\n'
             f'<p class="sub">As empresas que já venderam para a prefeitura, com os contratos de cada uma.</p>\n'
             f'{_atualizado(dados.get("atualizado_em"))}'
             f'{resumos}\n{fora}{filtros}\n<section class="area-tabela" aria-labelledby="h-f"><div class="barra-tabela">'
             f'<h2 id="h-f">Empresas ({visual.numero_br(dados["total"])})</h2></div>{area}</section>')
    return visual.pagina_com_casca("Fornecedores", corpo, base=base, cascata=cascata, ativo=ROTA,
                                   migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Fornecedores", None)])
