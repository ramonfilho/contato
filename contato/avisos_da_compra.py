"""Os avisos de prazo dentro do sistema: há quantos dias a compra está com a pessoa, o que passou do prazo e o que voltou para corrigir (27/12/2026).

Entrada: a compra (ou a linha dela na lista) com a situação, desde quando está com quem está e o prazo que a pessoa anotou para a etapa de agora.
Processamento: conta os dias no calendário de Brasília. Nada é mandado por e-mail e nada fica gravado: o aviso é refeito a cada vez que a página abre, e some quando a compra anda.
Saída: as frases e o bloco do alto da lista Compras, que é a primeira página depois de entrar. Quem lê o banco é contato/compra_em_andamento.py.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

FUSO = timezone(timedelta(hours=-3))
CABEM = 5                       # os avisos à vista. Os outros ficam no botão fechado


def hoje() -> date:
    return datetime.now(FUSO).date()


def vez_desde(compra: dict[str, Any]) -> str:
    """Quando a compra chegou a quem está com ela agora: o último envio, aprovação ou devolução. O sistema escrever um documento não muda isso, nem a escolha do modelo."""
    return max([compra["processo"]["criado_em"], *(m["feito_em"] for m in compra["movimentos"]), *(a["feito_em"] for a in compra["andamentos"])])


def dias(desde: str) -> int:
    return max(0, (hoje() - datetime.fromisoformat(desde).astimezone(FUSO).date()).days)


def ha(n: int) -> str:
    return "desde hoje" if n == 0 else "há 1 dia" if n == 1 else f"há {n} dias"


def atraso(prazo: str | None) -> int:
    """Quantos dias passaram do prazo. Zero quando não há prazo, ou quando ele ainda não chegou."""
    return max(0, (hoje() - date.fromisoformat(prazo)).days) if prazo else 0


def com_ponto(texto: str) -> str:
    """O motivo é escrito por uma pessoa, muitas vezes sem o ponto do fim, e outra frase vem depois dele."""
    texto = texto.strip()
    return texto if texto[-1:] in ".!?" else f"{texto}."


def do_prazo(prazo: str | None, nome_da_etapa: str) -> str:
    if not (passou := atraso(prazo)):
        return ""
    return f'O prazo da etapa {nome_da_etapa} era {date.fromisoformat(prazo or "").strftime("%d/%m/%Y")} e passou {ha(passou)}.'


def da_lista(compras: list[dict[str, Any]]) -> dict[str, Any]:
    """{avisos: as que voltaram para a pessoa corrigir e as que passaram do prazo, espera: {quantas, mais_antiga}}. `compras` são todas as que ela vê, e não só as da página."""
    abertas = [c for c in compras if c["grupo"] != "prontas"]
    voltou = lambda c: c["grupo"] == "minhas" and c["situacao"]["momento"] == "corrigir"
    avisos = sorted((c for c in abertas if voltou(c) or atraso(c["prazo"])), key=lambda c: (not voltou(c), c["grupo"] != "minhas", -atraso(c["prazo"]), c["vez_desde"]))
    minhas = sorted((c for c in abertas if c["grupo"] == "minhas"), key=lambda c: c["vez_desde"])
    return {"avisos": avisos, "espera": {"quantas": len(minhas), "mais_antiga": minhas[0]} if minhas else None}


def bloco(avisos: list[dict[str, Any]], espera: dict[str, Any] | None, *, abre: Any, com: Any, etiqueta: Any, e: Any) -> str:
    """O HTML do alto da lista. `abre` dá o endereço da compra, `com` diz com quem ela está, `etiqueta` desenha o selo e `e` protege o texto."""
    def linha(c: dict[str, Any]) -> str:
        s, frases, selo = c["situacao"], [], etiqueta("erro", "back", "Devolvido")
        if c["grupo"] == "minhas" and s["momento"] == "corrigir":
            frases = [f'{s["falta"]} Está com você {ha(dias(c["vez_desde"]))}.', f'Motivo: {com_ponto(s["motivo"])}' if s["motivo"] else ""]
        else:
            selo = etiqueta("erro", "clock", "Passou do prazo")
            frases = [f'{com(c)} {ha(dias(c["vez_desde"]))}.']
        frases.append(do_prazo(c["prazo"], s["nome"]))
        return (f'<li><div><p class="de-que">{selo} <strong>{e(c["titulo"])}</strong></p><p>{e(" ".join(f for f in frases if f))}</p></div>'
                f'<a class="br-button secondary small" href="{abre(c["id"])}" aria-label="Abrir a compra {e(c["titulo"])}">Abrir</a></li>')
    antiga = ""
    if espera and (n := dias(espera["mais_antiga"]["vez_desde"])):
        quantas = "Uma compra espera por você" if espera["quantas"] == 1 else f'{espera["quantas"]} compras esperam por você. A mais antiga é {espera["mais_antiga"]["titulo"]}, que está com você'
        antiga = f'<p class="espera">{e(quantas)} {ha(n)}.</p>'
    if not avisos and not antiga:
        return ""
    resto = f'<details><summary>Mais {len(avisos) - CABEM}</summary><ul>{"".join(map(linha, avisos[CABEM:]))}</ul></details>' if len(avisos) > CABEM else ""
    lista = f'<ul>{"".join(map(linha, avisos[:CABEM]))}</ul>{resto}' if avisos else ""
    return f'<section class="bloco avisos-de-prazo" aria-labelledby="h-avisos"><h2 id="h-avisos">Avisos</h2>{antiga}{lista}</section>'
