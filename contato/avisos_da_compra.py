"""Os avisos de prazo dentro do sistema: há quantos dias a compra está com a pessoa, o que passou do prazo e o que voltou para corrigir (27/12/2026).

Entrada: a compra (ou a linha dela na lista) com a situação, desde quando está com quem está e o prazo que a pessoa anotou para a etapa de agora.
Processamento: conta os dias no calendário de Brasília. O aviso do prazo sai no primeiro dia útil depois dele, e o prazo que cai em dia sem expediente vale até o dia útil seguinte
(Lei 14.133/2021, art. 183, § 2º). O aviso chama só quem está com a vez: quem só acompanha a compra lê com quem ela está e desde quando, sem alarme (28/12/2026). Nada é mandado por e-mail e nada fica gravado: o aviso é refeito a cada vez que a página abre, e some quando a compra anda. Cada compra aparece uma vez só.
Saída: as frases e o bloco do alto da lista Compras, que é a primeira página depois de entrar. Quem lê o banco é contato/compra_em_andamento.py.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from contato import feriados_de_contagem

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


def dia_util(dia: date) -> date:
    """O próprio dia, ou o primeiro dia útil depois dele. O dia que só o decreto do ano decide (contato/feriados_de_contagem.py) não conta como útil, e o aviso nunca sai com a prefeitura fechada."""
    while dia.weekday() > 4 or any(dia in sem for sem in feriados_de_contagem.sem_expediente(dia.year)):
        dia += timedelta(days=1)
    return dia


def dia_do_aviso(prazo: str) -> date:
    return dia_util(dia_util(date.fromisoformat(prazo)) + timedelta(days=1))


def atraso(prazo: str | None) -> int:
    """Quantos dias passaram do prazo que a pessoa anotou. Zero quando não há prazo, e até a véspera do dia do aviso."""
    return (hoje() - date.fromisoformat(prazo)).days if prazo and hoje() >= dia_do_aviso(prazo) else 0


def com_ponto(texto: str) -> str:
    """O motivo é escrito por uma pessoa, muitas vezes sem o ponto do fim, e outra frase vem depois dele."""
    texto = texto.strip()
    return texto if texto[-1:] in ".!?" else f"{texto}."


def do_prazo(prazo: str | None, nome_da_etapa: str) -> str:
    if not (passou := atraso(prazo)):
        return ""
    return f'O prazo da etapa {nome_da_etapa} era {date.fromisoformat(prazo or "").strftime("%d/%m/%Y")} e passou {ha(passou)}.'


def da_lista(compras: list[dict[str, Any]]) -> dict[str, Any]:
    """{avisos: as que voltaram para a pessoa corrigir e as que passaram do prazo na vez dela, espera: {quantas, outras, mais_antiga}}. `compras` são todas as que ela vê, e não só as da
    página. A que está com outra pessoa nunca entra aqui, e o que vier a chamar alguém (um número no alto, um e-mail) sai desta mesma lista.
    A que já tem o aviso dela não entra na espera, e a mesma compra não é avisada duas vezes. `outras` diz que há aviso de alguma que espera por ela."""
    com_ela = [c for c in compras if c["grupo"] == "minhas"]
    voltou = lambda c: c["situacao"]["momento"] == "corrigir"
    avisos = sorted((c for c in com_ela if voltou(c) or atraso(c["prazo"])), key=lambda c: (not voltou(c), -atraso(c["prazo"]), c["vez_desde"]))
    avisadas = {c["id"] for c in avisos}
    minhas = sorted((c for c in com_ela if c["id"] not in avisadas), key=lambda c: c["vez_desde"])
    return {"avisos": avisos, "espera": {"quantas": len(minhas), "outras": bool(avisadas), "mais_antiga": minhas[0]} if minhas else None}


def bloco(avisos: list[dict[str, Any]], espera: dict[str, Any] | None, *, abre: Any, etiqueta: Any, e: Any) -> str:
    """O HTML do alto da lista. `abre` dá o endereço da compra, `etiqueta` desenha o selo e `e` protege o texto."""
    def linha(c: dict[str, Any]) -> str:
        s, voltou = c["situacao"], c["situacao"]["momento"] == "corrigir"
        selo = etiqueta("erro", "back", "Devolvido") if voltou else etiqueta("erro", "clock", "Passou do prazo")
        frases = [s["falta"] if voltou else "", f'Está com você {ha(dias(c["vez_desde"]))}.', f'Motivo: {com_ponto(s["motivo"])}' if voltou and s["motivo"] else "", do_prazo(c["prazo"], s["nome"])]
        return (f'<li><div><p class="de-que">{selo} <strong>{e(c["titulo"])}</strong></p><p>{e(" ".join(f for f in frases if f))}</p></div>'
                f'<a class="br-button secondary small" href="{abre(c["id"])}" aria-label="Abrir a compra {e(c["titulo"])}">Abrir</a></li>')
    antiga = ""
    if espera and (n := dias(espera["mais_antiga"]["vez_desde"])):
        uma, varias = ("Outra", "Outras ") if espera["outras"] else ("Uma", "")
        quantas = f"{uma} compra espera por você" if espera["quantas"] == 1 else f'{varias}{espera["quantas"]} compras esperam por você. A mais antiga é {espera["mais_antiga"]["titulo"]}, que está com você'
        antiga = f'<p class="espera">{e(quantas)} {ha(n)}.</p>'
    if not avisos and not antiga:
        return ""
    resto = f'<details><summary>Mais {len(avisos) - CABEM}</summary><ul>{"".join(map(linha, avisos[CABEM:]))}</ul></details>' if len(avisos) > CABEM else ""
    lista = f'<ul>{"".join(map(linha, avisos[:CABEM]))}</ul>{resto}' if avisos else ""
    return f'<section class="bloco avisos-de-prazo" aria-labelledby="h-avisos"><h2 id="h-avisos">Avisos</h2>{antiga}{lista}</section>'
