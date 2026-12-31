"""A compra que segue sem um estudo técnico novo, e a justificativa que fica no lugar dele (31/12/2026).

Para que serve: o Decreto Municipal 832/2023 (artigo 4º) deixa a compra seguir sem estudo novo em dois casos que o sistema reconhece. No primeiro, o estudo de uma compra anterior atende integralmente à
necessidade (§ 1º, III). No segundo, a compra não tem licitação (§ 1º, I, e § 2º, IV), o que a forma dela diz (contato/forma_da_compra.py). O sistema escreve a justificativa sozinho, e quem aprova o
termo de referência aprova as duas coisas no mesmo clique.
Entrada: a compra completa, com o modelo, a forma e o que está em campo_da_compra.
Processamento: na hora em que o modelo é escolhido, contato/compras_para_escolher.py vê se ele é a mesma coisa que o pedido, em Contagem, e se tem o estudo na base. Se tem, guarda a chave dele em
campo_da_compra, na etapa do estudo, e a compra vai direto para os preços. `justificativa` escreve o texto a partir daí. O texto aprovado fica gravado no andamento, e é ele que vale depois.
Saída: o texto que sai na página do estudo, na do termo, na requisição e no PDF, e o endereço do estudo de antes no portal nacional.
Este arquivo não abre banco, porque a tela, que não tem acesso a ele, também o usa."""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from contato import forma_da_compra

ETAPA, CAMPO = "estudo-tecnico", "estudo_de_antes"
TITULO = "Esta compra segue com o estudo técnico de uma compra anterior."
SEM_NENHUM = "Esta compra segue sem estudo técnico."
SEM_DISPUTA = "Esta compra segue sem licitação."
APROVA_JUNTO = "Quem aprova o termo de referência aprova também esta justificativa."
MUDOU_O_MODELO = "A compra que serve de modelo mudou, e o estudo técnico passa a ser escrito."
CHAVE = re.compile(r"(\d{14})-1-0*(\d+)/(\d{4})")
ATE_O_ESTUDO = ("pedido", "estudo-tecnico")                                           # as etapas do banco
ATE_O_TERMO = (*ATE_O_ESTUDO, "pesquisa-de-precos", "termo-de-referencia", "conferencia")


def chave(compra: Mapping[str, Any]) -> str:
    """A compra de que o estudo é aproveitado, ou vazio na compra que escreve o dela."""
    return str((compra.get("campos") or {}).get(ETAPA, {}).get(CAMPO) or "")


def aprovado(compra: Mapping[str, Any]) -> bool:
    """O estudo desta compra foi aprovado, mesmo que ela tenha voltado depois."""
    return next((a["acao"] for a in reversed(compra.get("andamentos") or []) if a["etapa"] == ETAPA), None) == "aprovou"


def sem_estudo_novo(compra: Mapping[str, Any]) -> bool:
    """A compra passou da etapa do estudo sem escrever um: aproveita o de antes, ou a forma dela não pede."""
    return bool(chave(compra)) or (compra["processo"].get("etapa", "pedido") not in ATE_O_ESTUDO and not aprovado(compra) and forma_da_compra.pula_o_estudo(forma_da_compra.gravada(compra)))


def do_banco(v: Any, processo_id: int) -> str:
    """A mesma chave, lida na conexão que quem chama já abriu, antes de a compra estar completa."""
    l = v.execute("SELECT valor FROM campo_da_compra WHERE processo_id = %s AND etapa = %s AND campo = %s ORDER BY id DESC LIMIT 1", (processo_id, ETAPA, CAMPO)).fetchone()
    return (l and l["valor"]) or ""


def do_banco_sem_estudo(v: Any, processo_id: int) -> bool:
    """sem_estudo_novo, para quem só tem a conexão: a compra aproveita o estudo de antes, ou a forma dela não pede estudo e nenhum foi aprovado."""
    if do_banco(v, processo_id):
        return True
    ditas = {l["campo"]: l["valor"] for l in v.execute("SELECT DISTINCT ON (campo) campo, valor FROM campo_da_compra WHERE processo_id = %s AND etapa = %s AND campo = ANY(%s) ORDER BY campo, id DESC",
                                                       (processo_id, forma_da_compra.ETAPA, [forma_da_compra.ESCOLHIDA, forma_da_compra.DO_SISTEMA])).fetchall()}
    ultimo = v.execute("SELECT acao FROM andamento_da_compra WHERE processo_id = %s AND etapa = %s ORDER BY id DESC LIMIT 1", (processo_id, ETAPA)).fetchone()
    return forma_da_compra.pula_o_estudo(ditas.get(forma_da_compra.ESCOLHIDA) or ditas.get(forma_da_compra.DO_SISTEMA) or "") and (ultimo is None or ultimo["acao"] != "aprovou")


def titulo(compra: Mapping[str, Any]) -> str:
    return TITULO if chave(compra) else SEM_NENHUM if sem_estudo_novo(compra) else SEM_DISPUTA


def no_portal(compra: Mapping[str, Any]) -> str:
    partes = CHAVE.fullmatch(chave(compra))
    return f"https://pncp.gov.br/app/editais/{partes[1]}/{partes[3]}/{partes[2]}" if partes else ""


def _do_de_antes(compra: Mapping[str, Any]) -> str:
    de_antes, m = chave(compra), compra.get("modelo") or {}
    qual = f'“{m["objeto"]}”, ' if m.get("chave_compra") == de_antes and m.get("objeto") else ""
    return (f"Esta compra aproveita o estudo técnico preliminar da compra {qual}publicada no portal nacional com o número {de_antes}, que pede a mesma coisa. A solução daquele estudo atende integralmente à "
            "necessidade deste pedido, e as quantidades são as do pedido de agora. Por isso não foi escrito um estudo novo (Decreto Municipal 832/2023, artigo 4º, § 1º, III).")


def justificativa(compra: Mapping[str, Any]) -> str:
    """O que se aprova junto com o termo: por que não há estudo novo, e por que não há licitação. Vazio na licitação com o estudo dela. Depois da aprovação, vale o texto que foi aprovado."""
    if compra["processo"].get("etapa", "pedido") not in ATE_O_TERMO:
        ultimo = next((a for a in reversed(compra.get("andamentos") or []) if a["etapa"] == "termo-de-referencia" and a["acao"] == "aprovou"), None)
        if ultimo and ultimo.get("justificativa"):
            return str(ultimo["justificativa"])
    if chave(compra):
        return f"{_do_de_antes(compra)} {forma_da_compra.razao(compra)}".strip()
    if sem_estudo_novo(compra):
        return forma_da_compra.justificativa(compra)
    return forma_da_compra.razao(compra)
