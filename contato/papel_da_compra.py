"""O que vai no PDF de cada documento da compra, sem passar por página nenhuma (28/12/2026).

Entrada: a compra como compra.ler a devolve, os acessos de quem pede, o tipo do documento e a fonte, que lê os preços e as partes.
Processamento: monta as partes do documento do pedido e a tabela da pesquisa de preços, e contato/documento_em_pdf.py escreve o PDF.
Saída: os bytes do PDF, ou None quando o documento ainda não existe.

Quem usa: o botão de baixar (contato/baixar_documentos.py), na função da tela, e a guarda do documento aprovado (contato/documento_aprovado.py), na função do banco. É o mesmo programa
nos dois lugares, e por isso o arquivo guardado é o que o botão entregaria. Este arquivo não importa tela, nem quem importa: a função do banco não carrega as páginas
(tests/test_caminho_do_leitor.py).
"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from contato import avisos_da_compra, tabela_dos_precos
from contato import documento_em_pdf as papel
from contato import etapas_da_compra as etapas
from contato.como_se_escreve import quantidade_falada
from contato.regras_do_edital import reais


def prefeitura_no_papel(cascata: dict) -> str:
    nome = cascata.get("prefeitura", {}).get("nome") or "Contagem"
    return f'Prefeitura Municipal de {re.sub(r"^(prefeitura (municipal )?(de|do|da) )", "", nome, flags=re.IGNORECASE)}'


def nome_da_prefeitura(cascata: dict) -> str:
    nome = cascata["prefeitura"]["nome"]
    return nome if nome.lower().startswith("prefeitura") else f"Prefeitura de {nome}"


def quem_pesquisou(cascata: dict, compra: dict) -> str:
    """Quem enviou a pesquisa por último. Enquanto ninguém enviou, é quem está com ela aberta."""
    enviou = [a for a in compra["andamentos"] if a["etapa"] == "pesquisa-de-precos" and a["acao"] == "enviou"]
    return (etapas.quem_fez(compra, enviou[-1]["usuario_id"], True) if enviou else "") or cascata["usuario"]["nome"]


def tabela_do_processo(cascata: dict, compra: dict, pesquisa: dict) -> dict:
    return tabela_dos_precos.documento(compra, pesquisa, quem_pesquisou(cascata, compra), nome_da_prefeitura(cascata))


def do_pedido(compra: dict) -> list[dict[str, Any]]:
    """O documento de formalização da demanda, o primeiro papel do processo (Decisão 252). Traz o que pede o artigo 7 do Decreto Municipal 1.316/2024, e sai do que já está gravado.
    Ninguém escreve nem envia: ele fica pronto quando o pedido é aberto, e o que falta confirmar aparece marcado."""
    from contato import complemento_do_pedido as cp
    pedido = {**cp.no_formato([], []), **(compra.get("pedido") or {})}
    motivo, linha = pedido["motivo"], pedido["linha_do_plano"] or {}
    falta = "" if motivo and motivo["confirmado"] else f" [FALTA: {cp.CONFIRMAR['motivo']}]"
    valor = (f"O plano anual de {linha['ano']} prevê {reais(Decimal(str(linha['valor'])))} para a linha {linha['numero']}, em que esta compra está. O valor da compra sai da pesquisa de preços."
             if linha.get("valor") and linha["confirmado"] else "O valor da compra sai da pesquisa de preços.")
    resto = [t["texto"] for t in cp.para_o_documento({**pedido, "motivo": None})]
    p, m = compra["processo"], compra["modelo"]
    linhas = [[i["texto"], quantidade_falada(i["quantidade"]), i["unidade"] or "", f'{i["codigo"]}: {i["descricao"]}' if i["codigo"] else "Sem item no Catálogo Federal"]
              for i in compra["itens"]]
    modelo = "O modelo ainda não foi escolhido." if m is None else "A compra segue sem modelo." if m["origem"] == "sem_modelo" else f'{m["objeto"]}\n{m["orgao"]}'
    comum = {"estado": "pronta", "avisos": [], "exigencias": [], "por": "sistema", "quem": "", "gravada_em": p["criado_em"], "id": 0}
    aberto = avisos_da_compra.dia(p["criado_em"])
    quando = f'{aberto.strftime("%d/%m/%Y")}, às {p["criado_em"][11:16]}' if aberto else "[FALTA: a data em que o pedido foi aberto]"
    return [{**comum, "ordem": 1, "titulo": "Quem pede", "texto": "Documento de formalização da demanda, com o que pede o artigo 7 do Decreto Municipal 1.316/2024.\n\n"
             f'{p["secretaria"]}\n\nResponsável: {cp.texto_da_pessoa({**(compra["pessoas"].get(str(p["aberto_por"])) or {}), **compra.get("assinaram", {}).get("pedido", {}).get("pediu", {})})}\n\nPedido {p["referencia"]}, aberto em {quando}, por {etapas.quem_fez(compra, p["aberto_por"], True)}.', "quadros": []},
            {**comum, "ordem": 2, "titulo": "Por que a secretaria precisa", "texto": (motivo["motivo"] if motivo else "") + falta, "quadros": []},
            {**comum, "ordem": 3, "titulo": "O que foi pedido", "texto": "", "quadros": [{"titulo": "Itens do pedido", "cabeca": ["Item", "Quantidade", "Unidade", "Catálogo Federal"], "linhas": linhas}]},
            {**comum, "ordem": 4, "titulo": "Quanto deve custar", "texto": valor, "quadros": []},
            {**comum, "ordem": 5, "titulo": "Até quando e com que prioridade", "texto": cp.prazo_do_motivo(motivo) + falta if motivo else falta.strip(), "quadros": []},
            {**comum, "ordem": 6, "titulo": "Ligação com outro pedido", "texto": cp.vinculo_do_motivo(motivo) + falta if motivo else falta.strip(), "quadros": []},
            {**comum, "ordem": 7, "titulo": "Entrega, plano anual e dotação", "texto": "\n\n".join(resto) or "[FALTA: completar o pedido]", "quadros": []},
            {**comum, "ordem": 8, "titulo": "Modelo dos documentos", "texto": modelo, "quadros": []}]


def escrever(fonte: Any, usuario_id: int, compra: dict, cascata: dict, tipo: str) -> bytes | None:
    """O PDF com o texto de agora, ou None quando o documento ainda não existe. A `fonte` lê os preços e as partes."""
    numero, prefeitura = compra["processo"]["id"], prefeitura_no_papel(cascata)
    if tipo == papel.MAPA:
        pesquisa = fonte.precos(usuario_id, numero) if compra["precos"] else None
        return papel.mapa(compra, tabela_do_processo(cascata, compra, pesquisa), prefeitura=prefeitura) if pesquisa else None
    if tipo == "pedido":
        return papel.pdf({"compra": compra, "partes": do_pedido(compra)}, tipo, prefeitura=prefeitura)
    lido = fonte.documento(usuario_id, numero, tipo)
    if lido is None or lido["documento"] is None or lido["documento"]["estado"] != "pronto":
        return None
    return papel.pdf(lido, tipo, prefeitura=prefeitura)
