"""As compras parecidas dentro da busca do alto (27/12/2026).

Para que serve: o mesmo texto dá as mesmas compras na busca do alto e no pedido. Ramon, 27/12/2026: "quando digitei POSTED de concreto no buscar, não saíram as mesmas compras
que saíram quando eu fui testar o pedido."
O que consome: a mesma procura do pedido, em Contagem (fonte.tres_compras, de contato/tela_do_piloto.py) e em outros órgãos (tela_compras_parecidas.buscar_de_fora).
Quem usa: a página da busca (contato/busca_na_tela.py), que abre sem esperar por ela, e a rota /compras-parecidas com acao=na_busca. Como se prova: tests/test_parecidas_na_busca.py.

Entrada: o texto da busca e a parte, contagem ou fora. O que acontece: a página já chega com o lugar de cada parte e a frase da espera, e o tela.js pede as duas ao mesmo tempo.
O documento é o do pedido que acabou de nascer, porque a resposta guardada dos outros órgãos vale por documento. Assim o que já foi procurado num lugar serve no outro, sem
nova pergunta ao modelo (contato/respostas_guardadas.py e entrega_do_edital_de_fora.sugerir_ou_repetir).
Saída: a lista da parte pedida, só para ver. A escolha do modelo continua na página do pedido.
"""
from __future__ import annotations

import json
import os
import re
import sys
from typing import Any, Callable

from contato import palavra_inteira, palavra_pela_metade
from contato import tela_compras_parecidas as parecidas
from contato import tela_visual as visual
from contato.chamadas_de_ia import para_o_log
from contato.compras_para_escolher import ESTUDO_TECNICO

DOCUMENTO = ESTUDO_TECNICO
PARTES = {"contagem": ("Em Contagem", parecidas.FRASES_DA_ESPERA), "fora": ("Em outros órgãos", parecidas.FRASES_DA_ESPERA_DE_FORA)}
AINDA_NAO = "As compras parecidas ainda não chegaram."
SO_PROXIMAS = "Nenhuma é a mesma coisa nem parecida. Estas são as mais próximas."
NENHUMA = {"contagem": "Nenhuma compra parecida em Contagem.", "fora": "Nenhuma compra parecida em outros órgãos."}
GASTOU = re.compile(r"0\.\d{6} 0\.\d{6}")      # o que a primeira parte gastou no modelo, em dólar, que o tela.js devolve no pedido do resto: a busca inteira cabe em 1 centavo
DA_RELACAO = {"igual": ("ok", "check", "Mesma coisa que você procura"), "parecida": ("info", "info", "Parecida com o que você procura")}


def _funcao_de_fora() -> str:
    return os.environ.get(parecidas.VARIAVEL_FUNCAO_DE_FORA, "")


def _lugar(base: str, q: str, token: str, parte: str) -> str:
    """O lugar de uma parte, com a espera. O botão só aparece sem JavaScript, ou quando a lista não chega."""
    e, (titulo, frases) = visual._e, PARTES[parte]
    return (f'<form class="parecidas-da-busca" method="post" action="{e(base)}{parecidas.ROTA}" data-parecidas data-frases="{e(json.dumps(frases, ensure_ascii=False))}">'
            f'<h3>{titulo}</h3><input type="hidden" name="token" value="{e(token)}"><input type="hidden" name="acao" value="na_busca"><input type="hidden" name="parte" value="{parte}">'
            f'<input type="hidden" name="texto" value="{e(q)}"><p class="espera" role="status" hidden>{visual.icone("refresh")}<span>{e(frases[0][1])}</span></p>'
            f'<p class="ainda-nao" hidden>{AINDA_NAO}</p><button class="br-button secondary small" type="submit">Procurar de novo</button></form>')


def secao(base: str, q: str, cascata: dict) -> str:
    """A parte Compras parecidas da página da busca, ainda por chegar. O texto sem palavra (o número de uma compra ou o código de um pedido) não tem compra parecida."""
    if not re.search(r"[^\W\d_]{3,}", q) or palavra_inteira.codigo(q):
        return ""
    lugares = "".join(_lugar(base, q, cascata.get("token", ""), parte) for parte in PARTES if parte != "fora" or _funcao_de_fora())
    return (f'<section aria-labelledby="g-parecidas"><h2 id="g-parecidas">Compras parecidas</h2><p class="sub">As mesmas compras que aparecem num pedido de “{visual._e(q)}”.</p>'
            f'{lugares}</section>')


def _cartao(c: dict[str, Any], relacao: str | None) -> str:
    e, link = visual._e, str(c.get("link_do_portal") or "")
    nome = f'<span class="duas-linhas">{e(parecidas._objeto(c))}</span>'
    titulo = (f'<a class="titulo" href="{e(link)}" rel="noopener" target="_blank">{nome}{visual.icone("external", "ic mini")}</a>' if re.match(r"https?://", link)
              else f'<span class="titulo">{nome}</span>')
    numero = f'{c["numero_da_compra"]}/{c["ano_da_compra"]}' if c.get("numero_da_compra") else str(c["ano_da_compra"])
    de_quem = " - ".join(x for x in (c.get("orgao"), c.get("onde")) if x) if c.get("orgao") else c.get("secretaria") or ""
    partes = [x for x in (de_quem, parecidas._valor(c), f"Compra {numero}", parecidas._forma(c)) if x]
    etiqueta = parecidas._etiqueta(*DA_RELACAO[relacao]) if relacao in DA_RELACAO else ""
    da_lista = f' data-chave="{e(c["chave_compra"])}"' + (f' data-relacao="{relacao}"' if relacao in DA_RELACAO else "")
    return f'<li class="br-card resultado"{da_lista}>{titulo}<p>{e(" · ".join(partes))}</p>{f"<p>{etiqueta}</p>" if etiqueta else ""}</li>'


def _lista(parte: str, compras: list[dict[str, Any]], relacoes: dict[str, str], so_proximas: bool, atributo: str = "", no_fim: str = "", no_alto: str = "") -> str:
    aviso = "" if "data-completar" in atributo else NENHUMA[parte] if not compras else SO_PROXIMAS if so_proximas else ""      # com o resto por vir, ainda não se sabe que não há nenhuma
    cartoes = "".join(_cartao(c, relacoes.get(c["chave_compra"])) for c in compras)
    return (f'<div class="parecidas-da-busca"{atributo}><h3>{PARTES[parte][0]}</h3>{no_alto}{f"<p>{aviso}</p>" if aviso else ""}'
            + (f'<ul class="resultados">{cartoes}</ul>' if cartoes else "") + f'{no_fim}</div>')


def _de_contagem(fonte: Any, usuario_id: int, texto: str, secretaria: str | None, em_partes: bool = False, na_tela: list[str] | None = None, tem_igual: bool = False, no_alto: str = "", ja_passou_s: float = 0.0,
                 gastou: str = "") -> str:
    """Com `em_partes`, as compras com a palavra procurada voltam na hora, e o data-completar diz ao tela.js para pedir as que têm outro nome da coisa, como no pedido. Esse pedido
    traz em `na_tela` as que já estão nela. Quando nenhuma voltou ainda, a frase diz que a procura continua, e a lista do segundo pedido entra inteira no lugar."""
    lista = fonte.tres_compras(usuario_id, DOCUMENTO, texto, secretaria, **({"em_partes": True} if em_partes else {}), **({"na_tela": na_tela} if na_tela else {}), **({"ja_passou_s": ja_passou_s} if ja_passou_s else {}),
                               **(dict(zip(("ja_gastou_usd", "ja_perdeu_usd"), map(float, gastou.split()))) if GASTOU.fullmatch(gastou) else {}))
    print(para_o_log(f"[tela-do-piloto] compras parecidas na busca: {json.dumps(lista['medida'])}"), flush=True)
    if lista.get("falta_completar"):
        frase, se_nao_vier = (parecidas.COMPLETANDO, "") if lista["compras"] else (parecidas.PROCURANDO_OUTRO_NOME, f'<p class="ainda-nao" hidden>{AINDA_NAO}</p>')
        return _lista("contagem", lista["compras"], lista["relacoes"], False, f' data-completar="{lista.get("gastou_usd", 0.0):.6f} {lista.get("perdeu_usd", 0.0):.6f}"',
                      f'<p class="espera" role="status">{visual.icone("search")}<span>{visual._e(frase)}</span></p>{se_nao_vier}', no_alto)
    if na_tela:
        tem_igual = tem_igual or "igual" in lista["relacoes"].values()
        return _lista("contagem", lista["compras"], lista["relacoes"], False, " data-sem-fora" if tem_igual and len(lista["compras"]) == parecidas.QUANTAS else "")
    completa = len(lista["compras"]) == parecidas.QUANTAS and lista["modelo_disse"] not in ("parecida", "nenhuma")
    return _lista("contagem", lista["compras"], parecidas._ja_ditas(lista), lista["modelo_disse"] == "nenhuma", " data-sem-fora" if completa else "", no_alto=no_alto)


def _de_fora(tela: Any, guarda: Any, prefeitura: str, texto: str) -> str | None:
    """Os nomes da coisa ficam guardados, e a função dos outros órgãos olha primeiro o que já respondeu a estas palavras para esta prefeitura: a segunda vez não pergunta nada ao modelo."""
    chegaram = tela.adiantar_os_nomes(texto, guarda)
    ditos = (chegaram(espera=True) if chegaram else None) or {}
    achadas = parecidas.buscar_de_fora(texto, _funcao_de_fora(), DOCUMENTO, None, nomes={"nomes": ditos["nomes"], "comum": ditos["comum"], "nomes_do_modelo": True} if ditos else None,
                                       prefeitura=prefeitura, guarda=guarda)
    if achadas["situacao"] == "falhou":
        return None
    return _lista("fora", achadas["compras"], {c["chave_compra"]: c["relacao"] for c in achadas["compras"]}, achadas["so_proximas"])


def atender(tela: Any, campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Callable[[], dict], base: str) -> dict:
    """Uma parte da lista. O tela.js pede só ela. Sem JavaScript, ela vem numa página, com o caminho de volta para a busca."""
    texto, parte = " ".join(campos.get("texto", "").split())[:parecidas.TAMANHO_DO_TEXTO], campos.get("parte", "")
    cascata = ler_cascata()
    if parte not in PARTES or len(texto) < 3 or (parte == "fora" and not _funcao_de_fora()):
        return tela._resposta(404, visual.pagina_de_erro("Página não encontrada", "O endereço não leva a nenhuma página.", base, cascata))
    escrito = parecidas._para_fora(texto, texto)
    na_tela = [k for k in campos.get("na_tela", "").split() if parecidas.CHAVE_DA_COMPRA.match(k)][:parecidas.QUANTAS]
    suas = cascata["secretarias"] if cascata["usuario"]["papel"] != "central" else []
    sua = suas[0]["slug"] if len(suas) == 1 else None
    metade = fonte.pela_metade(usuario_id, DOCUMENTO, escrito, sua) if palavra_pela_metade.pode_ser(escrito) and not na_tela else {"palavras": [], "candidatas": []}
    if metade["candidatas"]:          # a palavra pela metade é da regra, e nenhuma IA é perguntada sobre ela
        completa = len(metade["candidatas"]) == parecidas.QUANTAS
        if parte == "contagem" or completa:
            lista = _lista(parte, metade["candidatas"] if parte == "contagem" else [], {}, False, " data-sem-fora" if completa and parte == "contagem" else "")
            return _saida(tela, campos, lista, texto, cascata, base, parte)
        escrito = metade["palavras"][0]
    limpo = parecidas.texto_certo(fonte, usuario_id, escrito)
    try:
        lista = _de_fora(tela, fonte.respostas_guardadas(usuario_id), cascata["prefeitura"].get("slug", ""), limpo) if parte == "fora" else _de_contagem(
            fonte, usuario_id, limpo, sua, campos.get("pedaco") == "1" and campos.get("resto") != "1" and not na_tela, na_tela, campos.get("tem_igual") == "1",
            parecidas.procurando_por(limpo, escrito), parecidas.quanto_passou(campos, parecidas.PRAZO_DAS_DUAS_S) if na_tela or campos.get("resto") == "1" else 0.0,
            campos.get("gastou", ""))
    except tela.FonteIndisponivel as erro:
        print(para_o_log(f"[tela-do-piloto] compras parecidas na busca: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
        lista = _lista(parte, [], {}, False) if "palavra que a busca entenda" in str(erro) else None
    return _saida(tela, campos, lista, texto, cascata, base, parte)


def _saida(tela: Any, campos: dict[str, str], lista: str | None, texto: str, cascata: dict, base: str, parte: str) -> dict:
    """O pedaço que o tela.js pediu ou, sem JavaScript, a página inteira."""
    if campos.get("pedaco") == "1":
        return tela._resposta(200, lista) if lista is not None else tela._resposta(503, "")
    return tela._resposta(200, visual.pagina_com_casca("Compras parecidas", f"<h1>Compras parecidas</h1>\n{lista or _lugar(base, texto, cascata.get('token', ''), parte)}", base=base,
                                                       cascata=cascata, busca=texto, migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Busca", f"{base}/busca?q={visual.quote(texto)}"),
                                                                                              ("Compras parecidas", None)]))
