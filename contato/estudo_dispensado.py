"""A compra repetida, que aproveita o estudo técnico da compra de antes, e a justificativa que fica no lugar do estudo novo (31/12/2026).

Para que serve: o Decreto Municipal 832/2023 (artigo 4º, § 1º, III) deixa facultativo o estudo quando o de um procedimento anterior atende integralmente à necessidade, com justificativa aprovada pela
autoridade competente. O sistema escreve a justificativa sozinho, e quem aprova o termo de referência aprova as duas coisas no mesmo clique.
Entrada: a compra completa, com o modelo e o que está em campo_da_compra.
Processamento: na hora em que o modelo é escolhido, contato/compras_para_escolher.py vê se ele é a mesma coisa que o pedido, em Contagem, e se tem o estudo na base. Se tem, guarda a chave dele em
campo_da_compra, na etapa do estudo, e a compra vai direto para os preços. `justificativa` escreve o texto a partir daí.
Saída: o texto que sai na página do estudo, na do termo e na requisição, e o endereço do estudo de antes no portal nacional.
Este arquivo não abre banco, porque a tela, que não tem acesso a ele, também o usa."""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

ETAPA, CAMPO = "estudo-tecnico", "estudo_de_antes"
TITULO = "Esta compra segue com o estudo técnico de uma compra anterior."
APROVA_JUNTO = "Quem aprova o termo de referência aprova também esta justificativa."
MUDOU_O_MODELO = "A compra que serve de modelo mudou, e o estudo técnico passa a ser escrito."
CHAVE = re.compile(r"(\d{14})-1-0*(\d+)/(\d{4})")


def chave(compra: Mapping[str, Any]) -> str:
    """A compra de que o estudo é aproveitado, ou vazio na compra que escreve o dela."""
    return str((compra.get("campos") or {}).get(ETAPA, {}).get(CAMPO) or "")


def do_banco(v: Any, processo_id: int) -> str:
    """A mesma chave, lida na conexão que quem chama já abriu, antes de a compra estar completa."""
    l = v.execute("SELECT valor FROM campo_da_compra WHERE processo_id = %s AND etapa = %s AND campo = %s ORDER BY id DESC LIMIT 1", (processo_id, ETAPA, CAMPO)).fetchone()
    return (l and l["valor"]) or ""


def no_portal(compra: Mapping[str, Any]) -> str:
    partes = CHAVE.fullmatch(chave(compra))
    return f"https://pncp.gov.br/app/editais/{partes[1]}/{partes[3]}/{partes[2]}" if partes else ""


def justificativa(compra: Mapping[str, Any]) -> str:
    """O texto inteiro, ou vazio quando a compra tem estudo dela."""
    if not (de_antes := chave(compra)):
        return ""
    m = compra.get("modelo") or {}
    qual = f'“{m["objeto"]}”, ' if m.get("chave_compra") == de_antes and m.get("objeto") else ""
    return (f"Esta compra aproveita o estudo técnico preliminar da compra {qual}publicada no portal nacional com o número {de_antes}, que pede a mesma coisa. A solução daquele estudo atende integralmente à "
            "necessidade deste pedido, e as quantidades são as do pedido de agora. Por isso não foi escrito um estudo novo (Decreto Municipal 832/2023, artigo 4º, § 1º, III).")
