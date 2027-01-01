"""As perguntas no alto do termo e do estudo, a sugestão ao lado da frase dela e o campo no lugar que falta (Decisão 378, 31/12/2026).

Para que serve: a secretaria termina o documento na própria página dele. Cada resposta grava no clique, ou quando a pessoa sai do campo, e entra no texto na hora.
Entrada: documento["escrita"], que contato/resposta_no_documento.py monta, e as partes. Sem ela (chave desligada, ou documento de antes), a página do documento é a de sempre.
Saída: o HTML das perguntas e do texto, e as respostas lidas do formulário. O compra.js manda só o campo que mudou e troca só o que mudou. Sem JavaScript, um botão manda tudo junto.
Os nomes dos campos: `<pergunta>` é a opção, `<pergunta>_<lugar>` é o que ela pede para escrever, e `<lugar>` e `<sugestão>` são os do texto. `vistos` leva a marca de cada resposta da tela.
Quem usa: contato/tela_do_documento.py. Como se prova: tests/test_perguntas_no_navegador.py.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from html import unescape
from typing import Any

from contato import escrita_da_compra
from contato import tela_da_compra as tc
from contato.documento_em_pdf import FALTA
from contato.tela_visual import _e

FORMULARIO = "respostas"
MUDOU = "Outra pessoa mudou este documento enquanto você respondia. A página já mostra o que vale agora."
MUDOU_TAMBEM = "A sua resposta está guardada. Outra pessoa também mudou este documento, e a página já mostra o texto de agora."
GUARDADO = "Guardado no texto."
ESCREVENDO = "O documento ainda não foi enviado, porque o sistema está escrevendo o texto de novo. O que você respondeu está guardado. Envie quando o texto novo aparecer."
_CAMPO = re.compile(r"([pls]-[0-9a-f]{10})(?:_(l-[0-9a-f]{10}))?")
# as marcas da sugestão no texto cru, antes de ele virar HTML: o começo do valor, o fim dele e o fim da frase
_ABRE, _FECHA, _FIM = "\ue000", "\ue001", "\ue002"
_NO_FIM = re.compile(f"{_FIM}(\\d+){_FIM}")


def _maiuscula(texto: str) -> str:
    return texto[:1].upper() + texto[1:]


def _pergunta(p: Mapping[str, Any]) -> str:
    """Uma pergunta: as opções, os campos que a opção escolhida pede e o estado dela."""
    qual, escolhida = p["id"], p["opcao"]
    pedidos = set(p["opcoes"][escolhida]["pede"]) if escolhida is not None and escolhida < len(p["opcoes"]) else set() if p["opcoes"] else {c["id"] for c in p["campos"]}
    opcoes = "".join(f'<div class="br-radio"><input id="{qual}-{n}" type="radio" name="{qual}" value="{n}-{escrita_da_compra.marca_da_opcao(o["rotulo"])}" form="{FORMULARIO}" data-pede="{" ".join(o["pede"])}"{" checked" if n == escolhida else ""}>'
                     f'<label for="{qual}-{n}">{_e(_maiuscula(o["rotulo"]))}</label></div>' for n, o in enumerate(p["opcoes"]))
    campos = "".join(f'<div class="br-input" data-campo="{c["id"]}"{"" if c["id"] in pedidos else " hidden"}><label for="{qual}_{c["id"]}">{_e(_maiuscula(c["nome"]))}</label>'
                     f'<input id="{qual}_{c["id"]}" name="{qual}_{c["id"]}" form="{FORMULARIO}" type="text" maxlength="4000" autocomplete="off" value="{_e(c["valor"])}"></div>' for c in p["campos"])
    return (f'<fieldset class="pergunta{" respondida" if p["respondida"] else ""}" id="{qual}" data-da-resposta="{qual}"><legend>{_e(p["texto"])}</legend>{opcoes}{campos}'
            f'<p class="guardado"{"" if p["respondida"] else " hidden"}>{GUARDADO}</p></fieldset>')


def _do_gestor(escrita: Mapping[str, Any]) -> str:
    """O campo fixo do gestor do contrato, que já vem com o último da secretaria. Não é pergunta, e vazio não segura nada."""
    dele = escrita.get("gestor", {})
    return "".join(f'<div class="br-input campo-fixo"><label for="{x["id"]}">Gestor do contrato{"" if len(dele) == 1 else ": " + _e(nome)}</label><input id="{x["id"]}" name="{x["id"]}" data-da-resposta="{x["id"]}" form="{FORMULARIO}" type="text" maxlength="4000" '
                   f'autocomplete="off" value="{_e(x["valor"])}" placeholder="{"Nome, cargo e matrícula" if len(dele) == 1 else ""}"></div>' for nome, x in dele.items())


def quantas_faltam(escrita: Mapping[str, Any]) -> str:
    """O título do bloco, que o compra.js troca a cada resposta."""
    n = sum(not p["respondida"] for p in escrita["perguntas"])
    return "Falta responder 1 pergunta" if n == 1 else f"Falta responder {n} perguntas" if n else "Todas as perguntas estão respondidas" if escrita["perguntas"] else "Nenhuma pergunta para responder"


def vistos(escrita: Mapping[str, Any]) -> str:
    """A marca de cada resposta que está na tela. A que ninguém deu ainda não precisa ir."""
    return ",".join(f'{x["id"]}:{x["visto"]}' for x in (*escrita["perguntas"], *escrita["sugestoes"], *escrita["lugares"].values(), *escrita.get("gestor", {}).values()) if x["visto"])


def bloco(base: str, cascata: dict, compra: dict, tipo: str, de: str, escrita: Mapping[str, Any], ultima: int) -> str:
    """As perguntas que faltam, em cima. As respondidas ficam fechadas embaixo, para quem quiser mudar uma. A pergunta sem lugar no texto é só um aviso, e não pede clique.
    `ultima` é a linha mais nova das partes que estão na tela."""
    faltam, feitas = ([p for p in escrita["perguntas"] if p["respondida"] is r] for r in (False, True))
    mudar = (f'<details class="respondidas"><summary>{"Mudar a resposta que já foi dada" if len(feitas) == 1 else f"Mudar uma das {len(feitas)} respostas que já foram dadas"}</summary>{"".join(map(_pergunta, feitas))}</details>') if feitas else ""
    confira = f'<div class="confira"><h3>Confira também</h3><ul>{"".join(f"<li>{_e(a)}</li>" for a in escrita["avisos"])}</ul></div>' if escrita["avisos"] else ""
    formulario = (f'<form id="{FORMULARIO}" data-ultima="{ultima}" method="post" action="{_e(base)}{tc.DOCUMENTO}">{tc.escondidos(cascata, compra, de, acao="responder", tipo=tipo)}<input type="hidden" name="vistos" value="{vistos(escrita)}">'
                  f'{"".join(map(_pergunta, faltam))}{mudar}<noscript><button class="br-button primary" type="submit">Guardar o que escrevi</button></noscript></form>')
    gestor = _do_gestor(escrita)
    vazio = not (escrita["perguntas"] or confira or gestor)          # o formulário continua na página, porque os campos do texto são dele
    dica = "A resposta entra no texto na hora." if faltam else ""
    return (f'<section class="bloco perguntas" id="perguntas" aria-labelledby="h-perguntas"{" hidden" if vazio else ""}><h2 id="h-perguntas" data-quantas>{quantas_faltam(escrita)}</h2>'
            f'<p class="quieto" role="status" data-estado-da-resposta>{dica}</p>{formulario}{gestor}{confira}</section>')


def sairam(quais: list[Mapping[str, str]]) -> str:
    """O recado, sem HTML, de quem respondeu o que já não está no texto. Ele traz o que a pessoa escreveu."""
    return " ".join(f"O texto não tem mais o lugar desta resposta, e ela não entrou: “{x['nome']}”." + (f" Você tinha respondido “{x['dito']}”." if x["dito"] else "") for x in quais)


def _lista(itens: list[str]) -> str:
    return f'<ul class="relatorio">{"".join(f"<li>{i}</li>" for i in itens)}</ul>'


def guardadas(documento: Mapping[str, Any]) -> str:
    """Enquanto o sistema escreve: o que já foi respondido e entra no fim. Ninguém precisa fazer nada."""
    if not (quais := documento.get("esperam")):
        return ""
    itens = [f"<strong>{_e(_maiuscula(x['nome']))}</strong> {_e(x['dito']) or 'A resposta foi apagada.'}" + (f" ({_e(x['quem'])})" if x["quem"] else "") for x in quais]
    titulo = "A sua resposta está guardada." if len(quais) == 1 and not quais[0]["quem"] else "As respostas estão guardadas."
    return tc.recado("info", titulo, "O sistema põe no texto novo assim que terminar de escrever.", _lista(itens))


def ficaram_fora(documento: Mapping[str, Any]) -> str:
    """Depois da escrita: a resposta que não tem mais lugar no texto novo, com o que a pessoa tinha escrito."""
    if not (quais := documento.get("ficaram_fora")):
        return ""
    itens = []
    for x in quais:
        porque = f"“{_e(_maiuscula(x['nome']))}” já tinha outra resposta, e vale ela." if x["houve"] == "outra" else f"O texto novo não tem mais o lugar desta resposta: “{_e(x['nome'])}”."
        dela = f"tinha respondido “{_e(x['dito'])}”" if x["dito"] else "tinha apagado a resposta"
        itens.append(f"{porque} A resposta que estava nele era “{_e(x['dito'])}”." if x["quem"] is None else f"{porque} {_e(x['quem']) or 'Você'} {dela}.")
    return tc.recado("warning", "Uma resposta não entrou no texto novo." if len(quais) == 1 else f"{len(quais)} respostas não entraram no texto novo.", "", _lista(itens))


def diferente_do_estudo(documento: Mapping[str, Any]) -> str:
    """Uma frase: o que a pessoa respondeu no termo não é mais o que o estudo aprovado diz."""
    if not (quais := documento.get("diferente_do_estudo")):
        return ""
    ditos = [f"{x['nome']} é “{x['no_estudo']}” no estudo e " + (f"“{x['agora']}” no termo" if x["agora"] else "falta no termo") for x in quais[:3]]
    mais = len(quais) - 3
    return tc.recado("warning", "O termo ficou diferente do estudo técnico aprovado: " + ", ".join(ditos) + (f", e mais {mais}" if mais > 0 else "") + ".")


class Texto:
    """O texto de uma parte na tela: cada pedaço passa por `linha`, no parágrafo e na célula. Um por parte, porque o campo de um lugar aparece uma vez só."""

    def __init__(self, ordem: int, escrita: Mapping[str, Any], pode: bool, com_origem: bool, mudando: str = ""):
        self.pode, self.com_origem, self.mudando = pode, com_origem, mudando
        self.sugestoes = [s for s in escrita["sugestoes"] if s["ordem"] == ordem] if com_origem else []
        self.lugares = {nome: x for nome, x in escrita["lugares"].items() if x["ordem"] == ordem} if pode else {}

    def linha(self, texto: str) -> str:
        """Um pedaço do texto cru em HTML, com os campos e as sugestões. Na célula que é só o lugar, o campo diz o nome curto: a linha e a coluna dizem o resto."""
        sozinho = FALTA.fullmatch(texto.strip()) is not None
        poe: list[tuple[int, str]] = []
        achadas: list[Mapping[str, Any]] = []
        for s in list(self.sugestoes):
            onde = texto.find(s["trecho"])
            if onde >= 0:
                self.sugestoes.remove(s)
                valor = onde + s["trecho"].index(s["valor"])
                poe += [(valor, _ABRE), (valor + len(s["valor"]), _FECHA), (onde + len(s["trecho"]), f"{_FIM}{len(achadas)}{_FIM}")]
                achadas.append(s)
        for onde, marca in reversed(sorted(poe, key=lambda x: x[0])):          # do fim para o começo, para um não mudar o lugar do outro
            texto = texto[:onde] + marca + texto[onde:]
        saida = FALTA.sub(lambda m: self._lugar(m[1].strip(), sozinho), _e(texto))
        return _NO_FIM.sub(lambda m: self._origem(achadas[int(m[1])]), saida.replace(_ABRE, '<mark class="sugerido">').replace(_FECHA, "</mark>"))

    def _lugar(self, escapado: str, curto: bool) -> str:
        nome = next((n for n in self.lugares if _e(n) == escapado), None)
        if nome is None and escrita_da_compra.e_do_gestor(unescape(escapado)):
            return '<span class="quieto">(o gestor do contrato)</span>'
        if nome is None:
            return f'<mark class="falta-dado">Falta {escapado}</mark>'
        x = self.lugares.pop(nome)
        tamanho = max(10, min(38, len(x["valor"] or nome) + 1))
        return (f'<input class="lugar-que-falta{" escrito" if x["valor"] else ""}" id="{x["id"]}" name="{x["id"]}" data-da-resposta="{x["id"]}" form="{FORMULARIO}" type="text" maxlength="4000" autocomplete="off" size="{tamanho}" '
                f'value="{_e(x["valor"])}" placeholder="{_e(re.split(r" [(]|, ", nome)[0] or nome) if curto else escapado}" title="{escapado}" aria-label="{_e(_maiuscula(nome))}">')

    def _origem(self, s: Mapping[str, Any]) -> str:
        """De onde veio a sugestão, com o "Mudar". Aceitar é não fazer nada."""
        qual, abre = s["id"], self.pode and self.mudando == s["id"]
        dito = f'Mudado. O sistema tinha sugerido “{_e(s["era"])}”.' if s["era"] else f'Sugestão: {_e(s["origem"].rstrip("."))}.'
        if not self.pode:
            return f' <span class="sugestao">{dito}</span>'
        comum = f'id="{qual}" name="{qual}" data-da-resposta="{qual}" form="{FORMULARIO}" maxlength="4000" aria-label="O que entra no lugar de {_e(s["valor"][:80])}"{"" if abre else " hidden"}'
        campo = f'<textarea {comum} rows="{2 + len(s["valor"]) // 70}">{_e(s["valor"])}</textarea>' if len(s["valor"]) > 45 else f'<input {comum} type="text" autocomplete="off" size="{max(12, len(s["valor"]) + 4)}" value="{_e(s["valor"])}">'
        return (f' <span class="sugestao">{dito} <a class="abre" href="?mudar={qual}#{qual}" data-muda="{qual}" aria-label="Mudar {_e(s["valor"][:80])}"{" hidden" if abre else ""}>Mudar</a>{campo}</span>')


def do_formulario(campos: Mapping[str, str]) -> list[dict[str, Any]]:
    """As respostas que o envio trouxe, no formato de documento.responder."""
    marcas = dict(re.findall(r"([pls]-[0-9a-f]{10}):([0-9a-f]{12})", campos.get("vistos", "")))
    saem: dict[str, dict[str, Any]] = {}
    for nome, valor in campos.items():
        if not (m := _CAMPO.fullmatch(nome)):
            continue
        r = saem.setdefault(m[1], {"qual": m[1], "opcao": None, "valores": {}, "visto": marcas.get(m[1], "")})
        if m[2]:
            r["valores"][m[2]] = valor
        elif m[1].startswith("p-"):
            if escolhida := re.fullmatch(r"(\d{1,2})(?:-([0-9a-f]{8}))?", valor):          # o número da opção e a marca do texto que a pessoa leu
                r.update(opcao=int(escolhida[1]), **({"lida": escolhida[2]} if escolhida[2] else {}))
        else:
            r["valores"]["texto"] = valor
    return list(saem.values())


def com_o_endereco(html: str, endereco: Callable[[str], str]) -> str:
    """O "Mudar" de quem está sem JavaScript abre a mesma página, com o campo aberto."""
    return re.sub(r'href="\?mudar=([^"#]+)#', lambda m: f'href="{endereco(m[1])}#', html)
