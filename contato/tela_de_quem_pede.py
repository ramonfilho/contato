"""O campo "Quem pede" da página do pedido (Ramon, 02/01/2027, às 08:33): a lista das pessoas da secretaria e de quem abriu o pedido, a linha que leva ao cadastro, para quem pode cadastrar, ou um responsável não cadastrado.

Entrada: a compra, o que complemento_do_pedido.ler traz em "quem_pede" (as pessoas da secretaria, com o nome e o cargo, e se quem abriu a página pode cadastrar) e o que a pessoa já tinha escrito.
Processamento: o compra.js mostra só os campos que a escolha pede: os três para quem não tem cadastro, e o cargo ou a matrícula que falta para quem tem. A linha Cadastrar uma pessoa guarda o que foi escrito e abre a tela Usuários, que volta a esta compra com a pessoa nova já escolhida (`com_a_cadastrada`). O servidor confere tudo de novo (contato/responsavel_do_pedido.py).
Saída: o miolo do campo, que contato/tela_do_complemento.py põe na página, e `do_envio`, com o que a pessoa enviou.
"""
from __future__ import annotations

from typing import Any

from contato import falta_no_pedido
from contato import tela_visual as visual
from contato.falta_no_pedido import QUEM_PEDE, QUEM_PEDE_FORA
from contato.tela_visual import _e

CAMPOS = (("nome", "Nome", 120), ("cargo", "Cargo", 120), ("matricula", "Matrícula", 30))
DO_ENVIO = (QUEM_PEDE, *(f"{QUEM_PEDE}_{c}" for c, _, _ in CAMPOS))
CADASTRAR, CADASTRAR_UMA_PESSOA, CADASTRADA = "cadastrar", "Cadastrar uma pessoa", "cadastrada"          # a linha que leva à tela Usuários, e o nome que a volta põe no endereço
SEM_CADASTRO = "Seguir com um responsável não cadastrado"
SO_NESTA = "Vale só para esta compra."
VAI_PARA_O_CADASTRO = "Falta no cadastro desta pessoa. O que você escrever fica gravado nele."
SO_NA_COMPRA = "Falta no cadastro desta pessoa. O que você escrever vale só para esta compra."


def do_envio(campos: dict[str, str]) -> dict[str, Any]:
    """O que a pessoa enviou, no formato de responsavel_do_pedido.conferir. A página que não mostrou o campo não manda nada, e quem pede continua o mesmo."""
    return {QUEM_PEDE: {"quem": campos[QUEM_PEDE], **{c: campos.get(f"{QUEM_PEDE}_{c}", "") for c, _, _ in CAMPOS}}} if QUEM_PEDE in campos else {}


def com_a_cadastrada(c: dict, numero: str) -> dict:
    """A volta da tela Usuários: a pessoa nova já vem escolhida, por cima do que estava no campo. Só vale quem está na lista da secretaria que pede."""
    if numero and any(str(p["id"]) == numero for p in (c.get("quem_pede") or {}).get("pessoas", ())):
        c["enviado"] = {**{k: v for k, v in (c.get("enviado") or {}).items() if k not in DO_ENVIO}, QUEM_PEDE: numero}
        c["mexeu"] = f'{c.get("mexeu", "")} quem-pede'.strip()
    return c


def miolo(base: str, compra: dict, da_secretaria: dict, enviado: dict[str, str]) -> str:
    agora = falta_no_pedido.responsavel(compra)
    gravada = QUEM_PEDE_FORA if agora.get("cadastrada") is False else "" if agora.get("do_setor") or not agora.get("id") else str(agora["id"])
    marcada = enviado.get(QUEM_PEDE, gravada)
    marcada = gravada if marcada == CADASTRAR else marcada
    pessoas = list(da_secretaria["pessoas"])
    if gravada.isdigit() and all(str(p["id"]) != gravada for p in pessoas):          # quem já não entra no sistema continua neste pedido, até alguém trocar
        pessoas.append({"id": gravada, "nome": agora.get("nome") or "", "cargo": agora.get("cargo") or "", "faltam": []})
    opcoes = "" if marcada else '<option value="" selected>Escolha quem pede</option>'
    for p in pessoas:
        opcoes += f'<option value="{_e(p["id"])}" data-faltam="{" ".join(p["faltam"])}"{" selected" if str(p["id"]) == marcada else ""}>{_e(", ".join(x for x in (p["nome"], p["cargo"]) if x))}</option>'
    if da_secretaria["pode_cadastrar"]:
        opcoes += f'<option value="{CADASTRAR}" data-ui-sempre data-leva="{_e(base)}/{visual.USUARIOS}?compra={int(compra["processo"]["id"])}">{CADASTRAR_UMA_PESSOA}</option>'
    opcoes += f'<option value="{QUEM_PEDE_FORA}" data-faltam="nome cargo matricula"{" selected" if marcada == QUEM_PEDE_FORA else ""}>{SEM_CADASTRO}</option>'
    abertos = ["nome", "cargo", "matricula"] if marcada == QUEM_PEDE_FORA else next((p["faltam"] for p in pessoas if str(p["id"]) == marcada), [])
    escrito = {c: enviado.get(f"{QUEM_PEDE}_{c}", (agora.get(c) or "") if marcada == gravada and c in abertos else "") for c, _, _ in CAMPOS}
    campos = "".join(f'<div class="br-input" data-de-quem-pede="{c}"{"" if c in abertos else " hidden"}><label for="{QUEM_PEDE}_{c}">{rotulo}</label>'
                     f'<input id="{QUEM_PEDE}_{c}" name="{QUEM_PEDE}_{c}" type="text" maxlength="{maximo}" value="{_e(escrito[c])}" autocomplete="off"></div>' for c, rotulo, maximo in CAMPOS)
    do_cadastro = VAI_PARA_O_CADASTRO if da_secretaria["pode_cadastrar"] else SO_NA_COMPRA
    dito = SO_NESTA if marcada == QUEM_PEDE_FORA else do_cadastro
    no_papel = ", ".join(x for x in (agora.get("cargo"), f'matrícula {agora["matricula"]}' if agora.get("matricula") else "", agora.get("portaria")) if x) if gravada.isdigit() else ""
    return (f'<div class="br-input campo-select"><label for="{QUEM_PEDE}">Responsável pelo pedido</label><select id="{QUEM_PEDE}" name="{QUEM_PEDE}" data-ui-escolha>{opcoes}</select></div>'
            f'<p class="ajuda" data-no-papel-de="{_e(gravada)}"{"" if no_papel and marcada == gravada else " hidden"}>{_e(no_papel)}</p>'
            f'{campos}<p class="ajuda" data-vale-para data-fora="{SO_NESTA}" data-do-cadastro="{do_cadastro}"{"" if abertos else " hidden"}>{dito}</p>')
