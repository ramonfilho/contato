"""A forma da compra: dispensa por valor, licitação, fornecedor único, emergência ou compra por ata (31/12/2026).

Para que serve: o sistema sugere a forma e diz por quê, e o servidor muda na página da compra quando quiser. A forma decide se a compra passa pelo estudo técnico e que documento fecha a compra.
Entrada: a compra como compra_em_andamento.py a lê, com o que está em campo_da_compra (a forma que a pessoa escolheu, o motivo dela, e a que o sistema seguiu) e o resumo da pesquisa de preços.
Processamento: `sugestao` compara o valor da pesquisa com o limite do art. 75 da Lei 14.133. `da_compra` junta a escolha e a sugestão. `justificativa` escreve por que não há estudo, com os dados desta compra.
Saída: {forma, escolha, motivo, sugestao, porque, aviso} para a tela, e o texto da justificativa para o termo, a requisição e o PDF. Quem grava e move a compra é contato/compra_em_andamento.py.
Este arquivo não abre banco, porque a tela, que não tem acesso a ele, também o usa. Como se prova: tests/test_forma_da_compra.py."""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from contato import regras_do_edital

DISPENSA, LICITACAO, UNICO, EMERGENCIA, ATA = "dispensa_por_valor", "licitacao", "fornecedor_unico", "emergencia", "compra_por_ata"
# forma: (o nome, o que ela é, numa linha)
FORMAS: dict[str, tuple[str, str]] = {
    DISPENSA: ("Dispensa por valor", "O valor fica abaixo do limite da lei, e não há disputa."),
    LICITACAO: ("Licitação", "As empresas disputam, e a compra passa pelo estudo técnico."),
    UNICO: ("Fornecedor único", "Só uma empresa pode vender o que se pede."),
    EMERGENCIA: ("Emergência", "Esperar pela licitação causa prejuízo ou risco às pessoas."),
    ATA: ("Compra por ata", "O item já está numa ata de registro de preços. A compra passa pelo estudo técnico.")}
PEDEM_MOTIVO = {UNICO: "Escreva por que só uma empresa pode vender.", EMERGENCIA: "Escreva qual é a emergência."}
ETAPA, ESCOLHIDA, MOTIVO, DO_SISTEMA = "pedido", "forma_da_compra", "motivo_da_forma", "forma_do_sistema"       # onde e com que nome a forma mora em campo_da_compra
CAMPOS = (ESCOLHIDA, MOTIVO, DO_SISTEMA)
TAMANHO_DO_MOTIVO = 600
PRECO_PRESTA = (None, "justificativa")        # o item com um ou dois preços já tem valor, e só falta a justificativa
MONTADO = "Montado pelo sistema, sem disputa"       # o nome de quem escreveu, nos dois documentos do fim da compra que não tem edital
FUSO = timezone(timedelta(hours=-3))
O_QUE_FECHA = {DISPENSA: ("o aviso da dispensa", "o contrato da dispensa"), UNICO: ("a justificativa da inexigibilidade", "o contrato da inexigibilidade"),
               EMERGENCIA: ("a justificativa da dispensa por emergência", "o contrato da emergência"), ATA: ("o pedido de compra pela ata", "o contrato da compra por ata")}


ANTES_DE_FECHAR = ("pedido", "estudo-tecnico", "pesquisa-de-precos")        # as etapas do banco em que o valor ainda não fechou


def valor_fechado(compra: Mapping[str, Any]) -> bool:
    """O setor de compras já fechou o valor, mesmo que a compra tenha voltado ao estudo depois."""
    ultimo = next((a["acao"] for a in reversed(compra.get("andamentos") or []) if a["etapa"] == "pesquisa-de-precos"), None)
    return compra["processo"].get("etapa", "pedido") not in ANTES_DE_FECHAR or ultimo == "aprovou"


def montado(forma: str) -> str:
    """O nome de quem escreveu os dois documentos do fim, na compra sem disputa. Ele diz para que forma os dois foram montados."""
    return f"{MONTADO}: {FORMAS[forma][0].lower()}"


def pula_o_estudo(forma: str) -> bool:
    """A dispensa e a inexigibilidade (Decreto Municipal 832/2023, artigo 4º, § 1º, I, e § 2º, IV). A compra por ata não está nas exceções do decreto, e passa pelo estudo como a licitação."""
    return forma in (DISPENSA, UNICO, EMERGENCIA)


def sem_disputa(forma: str) -> bool:
    """A compra que não tem edital, pregão nem dia da disputa."""
    return forma in FORMAS and forma != LICITACAO


def limite(ano: int | None = None) -> tuple[Decimal, str]:
    """(o valor, o ato que o fixou). Vale para tudo o menor dos dois limites do art. 75: a obra e o conserto de veículo têm um maior, e quem conhece a compra pode mudar a forma."""
    valor, ato, _ = regras_do_edital.valor_do_art_75_ii(ano or datetime.now(FUSO).year)
    return Decimal(str(valor)), ato


def total_firme(precos: Mapping[str, Any] | None) -> Decimal | None:
    """O valor da compra, ou None enquanto algum item está sem preço ou com preço provisório. A soma ignora o item sem preço, e por isso ela sozinha não serve."""
    itens = (precos or {}).get("itens") or []
    if not itens or any(i["total"] is None or i.get("provisorio") or i.get("falta") not in PRECO_PRESTA for i in itens):
        return None
    return Decimal(str((precos or {})["total"]))


def sugestao(precos: Mapping[str, Any] | None, ano: int | None = None) -> tuple[str, str] | None:
    """(a forma, por quê), ou None enquanto o valor não está firme. O valor igual ao limite já não cabe na dispensa: a lei diz "valores inferiores"."""
    if (total := total_firme(precos)) is None:
        return None
    teto, reais = limite(ano)[0], regras_do_edital.reais
    if total < teto:
        return DISPENSA, f"O valor estimado é {reais(float(total))}, abaixo do limite de {reais(float(teto))}."
    return LICITACAO, f"O valor estimado é {reais(float(total))}, e a dispensa só vai até menos de {reais(float(teto))}."


SEM_VALOR = "O valor ainda não está pronto. Se ele ficar abaixo do limite da dispensa, o sistema muda para dispensa sozinho."


def da_compra(compra: Mapping[str, Any], ano: int | None = None) -> dict[str, Any]:
    """A forma que vale agora. Vale a que a pessoa escolheu. Sem escolha, até o valor fechar, vale a sugestão de agora, e depois a que o sistema gravou no fechamento.
    A compra de antes desta mudança, que já passou dos preços, continua como licitação até alguém dizer outra coisa."""
    dita, dela = compra.get("forma") or {}, sugestao(compra.get("precos"), ano)
    escolha, seguiu, fechou = dita.get("escolha"), dita.get("do_sistema"), valor_fechado(compra)
    forma = escolha["valor"] if escolha else (seguiu or LICITACAO) if fechou or dela is None else dela[0]
    aviso = ""
    if dela and dela[0] == LICITACAO and forma == DISPENSA:
        aviso = f"O valor passou do limite. {dela[1]} A sugestão do sistema é licitação."
    elif dela and dela[0] == LICITACAO and seguiu == DISPENSA and not escolha and not fechou:
        aviso = "O valor passou do limite da dispensa. Quando o setor de compras fechar os preços, a compra passa pelo estudo técnico."
    return {"forma": forma, "escolha": escolha, "motivo": dita.get("motivo") or "" if escolha and forma in (*PEDEM_MOTIVO, ATA) else "", "sugestao": dela[0] if dela else LICITACAO,
            "porque": dela[1] if dela else SEM_VALOR, "aviso": aviso}


def gravada(compra: Mapping[str, Any]) -> str:
    """A forma que está no banco, da pessoa ou do sistema. Vazio quando ninguém a decidiu ainda."""
    dita = compra.get("forma") or {}
    return (dita.get("escolha") or {}).get("valor") or dita.get("do_sistema") or ""


def _itens(itens: Sequence[Mapping[str, Any]]) -> str:
    def quantos(valor: Any) -> str:
        inteiro, _, resto = f"{Decimal(str(valor)).normalize():f}".partition(".")
        return f"{int(inteiro):,}".replace(",", ".") + (f",{resto}" if resto else "")
    ditos = [f'{quantos(i["quantidade"])} {i["unidade"] or "unidade"} de {i["texto"]}' for i in itens[:3]]
    return "; ".join(ditos) + (f" e mais {len(itens) - 3} itens" if len(itens) > 4 else " e mais 1 item" if len(itens) == 4 else "")


def _motivo_do_pedido(compra: Mapping[str, Any]) -> str:
    return str(((compra.get("pedido") or {}).get("motivo") or {}).get("motivo") or "").strip().rstrip(".")


def _valor(compra: Mapping[str, Any]) -> str:
    precos = compra.get("precos") or {}
    if (total := total_firme(precos)) is None:
        return "O valor estimado sai da pesquisa de preços desta compra."
    quantos = [i.get("precos") or 0 for i in precos["itens"]]
    return f"O valor estimado é {regras_do_edital.reais(float(total))}, pela pesquisa que comparou {sum(quantos)} {'preço' if sum(quantos) == 1 else 'preços'}."


def razao(compra: Mapping[str, Any], ano: int | None = None) -> str:
    """Por que a compra vai sem licitação, com o que a pessoa escreveu. Vazio na licitação."""
    vale = da_compra(compra, ano)
    forma, motivo = vale["forma"], str(vale["motivo"]).strip().rstrip(".")
    if forma == DISPENSA:
        teto, ato = limite(ano)
        cabe = (total := total_firme(compra.get("precos"))) is None or total < teto
        return (f"A compra é por dispensa de licitação em razão do valor (Lei 14.133/2021, artigo 75, II). {_valor(compra)} O limite é {regras_do_edital.reais(float(teto))}{f' ({ato})' if ato else ''}. "
                + ("" if cabe else "O valor não fica abaixo dele, e a forma foi escolhida pelo servidor. ")
                + "Quem aprova certifica que a compra não foi dividida, e que a soma do ano da unidade com objetos da mesma natureza cabe no limite (Decreto Municipal 875/2023, artigo 3º).")
    if forma == UNICO:
        return f"A compra é por inexigibilidade, porque só um fornecedor pode atender (Lei 14.133/2021, artigo 74). O motivo: {motivo}. {_valor(compra)}"
    if forma == EMERGENCIA:
        return f"A compra é por dispensa em razão de emergência (Lei 14.133/2021, artigo 75, VIII). A emergência: {motivo}. {_valor(compra)}"
    if forma == ATA:
        return f"A compra usa uma ata de registro de preços (Decreto Municipal 846/2023). A ata: {motivo or '[FALTA: o número da ata e o órgão dela]'}. {_valor(compra)}"
    return ""


SEM_ESTUDO = {
    DISPENSA: "O estudo é facultativo na dispensa, com justificativa aprovada (Decreto Municipal 832/2023, artigo 4º, § 1º, I).",
    UNICO: "O estudo é facultativo na inexigibilidade, com justificativa aprovada (Decreto Municipal 832/2023, artigo 4º, § 1º, I).",
    EMERGENCIA: "O estudo é dispensável na emergência (Decreto Municipal 832/2023, artigo 4º, § 2º, IV)."}


def justificativa(compra: Mapping[str, Any], ano: int | None = None) -> str:
    """Por que esta compra segue sem estudo técnico, com os dados dela. Vazio na licitação e na compra por ata."""
    forma = da_compra(compra, ano)["forma"]
    if not pula_o_estudo(forma):
        return ""
    motivo, itens = _motivo_do_pedido(compra), _itens(compra.get("itens") or [])
    pede = f"Esta compra pede {itens}. " if itens else ""
    return f"{pede}{f'O motivo do pedido: {motivo}. ' if motivo else ''}{razao(compra, ano)} {SEM_ESTUDO[forma]}"


def vista(compra: Mapping[str, Any]) -> str:
    """O que a pessoa tinha na tela quando aprovou o termo: se a forma ou o motivo mudou depois, a aprovação não vale para o texto novo."""
    dita = compra.get("forma") or {}
    escolha = dita.get("escolha") or {}
    return f'{gravada(compra)}:{escolha.get("id") or 0}'


def do_fim(forma: str, minuta: bool) -> str:
    """O texto dos dois documentos do fim, na compra sem disputa: o sistema ainda não os escreve, e a pessoa cola o do modelo da prefeitura."""
    aviso, contrato = O_QUE_FECHA[forma]
    return (f"O sistema preparou o termo de referência, a pesquisa de preços e a requisição desta compra. Ele ainda não escreve {aviso} nem {contrato}, que continuam no modelo da prefeitura.\n\n"
            f"[FALTA: {contrato if minuta else aviso}, no modelo da prefeitura]")


def motivo_limpo(texto: Any) -> str:
    return re.sub(r"\s+", " ", str(texto or "")).strip()


