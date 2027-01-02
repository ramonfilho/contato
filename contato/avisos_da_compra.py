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
NADA = "Nenhum aviso agora."
CABEM = 5                       # os avisos à vista. Os outros ficam no botão fechado


def hoje() -> date:
    return datetime.now(FUSO).date()


def instante(escrito: Any) -> datetime | None:
    """A data e a hora que estão gravadas, no relógio de Brasília. None quando faltam ou o que está gravado não é uma data: a página abre do mesmo jeito, e nenhum tempo nem prazo é
    inventado (28/12/2026)."""
    try:
        lido = datetime.fromisoformat(escrito)
        return lido.astimezone(FUSO) if lido.tzinfo else lido.replace(tzinfo=FUSO)
    except (TypeError, ValueError, OverflowError):
        return None


def dia(escrito: Any) -> date | None:
    lido = instante(escrito)
    return lido.date() if lido else None


def vez_desde(compra: dict[str, Any]) -> str | None:
    """Quando a compra chegou a quem está com ela agora: o último envio, aprovação ou devolução. O sistema escrever um documento não muda isso, nem a escolha do modelo.
    None quando falta a data de um deles, porque o que está sem data pode ser o último."""
    datas = [compra["processo"]["criado_em"], *(m["feito_em"] for m in compra["movimentos"]), *(a["feito_em"] for a in compra["andamentos"])]
    return max(datas) if all(map(dia, datas)) else None


def dias(desde: Any) -> int | None:
    """Há quantos dias, ou None quando a data falta."""
    chegou = dia(desde)
    return max(0, (hoje() - chegou).days) if chegou else None


def ha(n: int) -> str:
    return "desde hoje" if n == 0 else "há 1 dia" if n == 1 else f"há {n} dias"


def tempo(desde: Any) -> str:
    """O tempo no fim da frase, com o espaço da frente ("Está com você" + " há 3 dias"). Sem a data, a frase segue sem ele."""
    n = dias(desde)
    return "" if n is None else f" {ha(n)}"


def dia_util(dia: date) -> date:
    """O próprio dia, ou o primeiro dia útil depois dele. O dia que só o decreto do ano decide (contato/feriados_de_contagem.py) não conta como útil, e o aviso nunca sai com a prefeitura fechada."""
    while dia.weekday() > 4 or any(dia in sem for sem in feriados_de_contagem.sem_expediente(dia.year)):
        dia += timedelta(days=1)
    return dia


def dia_do_aviso(prazo: date) -> date:
    return dia_util(dia_util(prazo) + timedelta(days=1))


def atraso(prazo: Any) -> int:
    """Quantos dias passaram do prazo que a pessoa anotou. Zero quando não há prazo ou o que está anotado não é um dia, e até a véspera do dia do aviso."""
    era = dia(prazo)
    return (hoje() - era).days if era and era < hoje() and hoje() >= dia_do_aviso(era) else 0


def com_ponto(texto: str) -> str:
    """O motivo é escrito por uma pessoa, muitas vezes sem o ponto do fim, e outra frase vem depois dele."""
    texto = texto.strip()
    return texto if texto[-1:] in ".!?" else f"{texto}."


def do_prazo(prazo: Any, nome_da_etapa: str) -> str:
    if not (passou := atraso(prazo)):
        return ""
    return f"O prazo da etapa {nome_da_etapa} era {dia(prazo):%d/%m/%Y} e passou {ha(passou)}."


def _a_mais_antiga_na_frente(c: dict[str, Any]) -> tuple[bool, str]:
    """A compra que está sem a data vai para o fim."""
    return dia(c["vez_desde"]) is None, c["vez_desde"] or ""


def _voltou(s: dict[str, Any]) -> bool:
    """A compra voltou para a pessoa: o documento, os preços, a justificativa de seguir sem estudo, ou a dispensa em que o valor não cabe."""
    return s["momento"] in ("corrigir", "trocar_a_forma") or s["momento"] == "justificar" and bool(s["motivo"])


def da_lista(compras: list[dict[str, Any]]) -> dict[str, Any]:
    """{avisos: as que voltaram para a pessoa corrigir e as que passaram do prazo na vez dela, espera: {quantas, outras, mais_antiga}}. `compras` são todas as que ela vê, e não só as da
    página. A que está com outra pessoa nunca entra aqui, e o que vier a chamar alguém (um número no alto, um e-mail) sai desta mesma lista.
    A que já tem o aviso dela não entra na espera, e a mesma compra não é avisada duas vezes. `outras` diz que há aviso de alguma que espera por ela."""
    com_ela = [c for c in compras if c["grupo"] == "minhas"]
    voltou = lambda c: _voltou(c["situacao"])  # noqa: E731
    avisos = sorted((c for c in com_ela if voltou(c) or atraso(c["prazo"])), key=lambda c: (not voltou(c), -atraso(c["prazo"]), _a_mais_antiga_na_frente(c)))
    avisadas = {c["id"] for c in avisos}
    minhas = sorted((c for c in com_ela if c["id"] not in avisadas), key=_a_mais_antiga_na_frente)
    return {"avisos": avisos, "espera": {"quantas": len(minhas), "outras": bool(avisadas), "mais_antiga": minhas[0]} if minhas else None}


def linha(c: dict[str, Any], *, abre: Any, etiqueta: Any, e: Any) -> str:
    """O aviso de uma compra. Tem id porque o painel da lista o troca quando a pessoa muda o prazo (compra.js)."""
    s, voltou = c["situacao"], _voltou(c["situacao"])
    selo = etiqueta("erro", "back", "Devolvido") if voltou else etiqueta("erro", "clock", "Passou do prazo")
    frases = [s["falta"] if voltou else "", f'Está com você{tempo(c["vez_desde"])}.', f'Motivo: {com_ponto(s["motivo"])}' if voltou and s["motivo"] else "", do_prazo(c["prazo"], s["nome"])]
    return (f'<li id="aviso-{c["id"]}"><div><p class="de-que">{selo} <strong>{e(c["titulo"])}</strong></p><p>{e(" ".join(f for f in frases if f))}</p></div>'
            f'<a class="br-button secondary small" href="{abre(c)}" aria-label="Continuar a compra {e(c["titulo"])}">Continuar a compra</a></li>')


def da_espera(espera: dict[str, Any], *, abre: Any, e: Any) -> str:
    """Quantas esperam pela pessoa, qual é a mais antiga, e o botão que a abre. A que chegou hoje também espera, e a que está sem a data sai sem o tempo."""
    c, (uma, varias) = espera["mais_antiga"], ("Outra", "Outras ") if espera["outras"] else ("Uma", "")
    ha_quanto = tempo(c["vez_desde"])
    frase = (f'{uma} compra espera por você{ha_quanto}: {c["titulo"]}.' if espera["quantas"] == 1 else
             f'{varias}{espera["quantas"]} compras esperam por você. {"A mais antiga" if ha_quanto else "Uma delas"} é {c["titulo"]}{f", que está com você{ha_quanto}" if ha_quanto else ""}.')
    return f'<div class="espera"><p>{e(frase)}</p><a class="br-button secondary small" href="{abre(c)}" aria-label="Continuar a compra {e(c["titulo"])}">Continuar a compra</a></div>'


def bloco(avisos: list[dict[str, Any]], espera: dict[str, Any] | None, *, abre: Any, etiqueta: Any, e: Any) -> str:
    """O HTML do alto da lista. `abre` dá o endereço da etapa em que a compra parou, `etiqueta` desenha o selo e `e` protege o texto."""
    um_aviso = lambda c: linha(c, abre=abre, etiqueta=etiqueta, e=e)  # noqa: E731
    antiga = da_espera(espera, abre=abre, e=e) if espera else ""
    nada = "" if avisos or antiga else f"<p>{NADA}</p>"
    resto = f'<details><summary>Mais {len(avisos) - CABEM}</summary><ul>{"".join(map(um_aviso, avisos[CABEM:]))}</ul></details>' if len(avisos) > CABEM else ""
    lista = f'<ul>{"".join(map(um_aviso, avisos[:CABEM]))}</ul>{resto}' if avisos else ""
    return f'<section class="bloco avisos-de-prazo" data-nada="{NADA}" aria-labelledby="h-avisos"><h2 id="h-avisos">Avisos</h2>{nada}{antiga}{lista}</section>'
