"""O redator de exemplo: um texto inventado, só no ambiente de teste, no lugar do programa que escreve os documentos (27/12/2026).

Para que serve: percorrer a compra inteira na tela antes de o redator chegar, usando as mesmas operações que ele vai usar (contato/documentos_do_processo.py).
Entrada: o mesmo pedido que o redator recebe. Processamento: grava a lista das partes e escreve uma por uma, com uma pausa entre elas. Saída: o documento pronto.
Ele nunca roda na nuvem, e todo texto dele diz que é de exemplo.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import threading
import time
from collections.abc import Callable
from typing import Any

from contato import db

NOME = "Redator de exemplo"
ATENCAO = "Texto de exemplo, escrito só para testar as telas."
# quem abre o site de teste diz aqui como chamar a função do banco, e quanto tempo dura cada parte
LIGACAO: dict[str, Any] = {"chamar": None, "pausa_s": 0.4}
PARTES: dict[str, list[tuple[str, str]]] = {
    "estudo_tecnico": [("Por que comprar", "A secretaria precisa dos itens deste pedido para manter o atendimento.\n\n- O estoque atual não chega ao fim do período.\n- Não há contrato em vigor para estes itens."),
                       ("O que será comprado", "Os itens e as quantidades são os do pedido, no quadro abaixo."),
                       ("As alternativas", "Foram comparadas a compra, o aluguel e a adesão a uma ata de outro órgão. A compra atende melhor, porque o uso é contínuo."),
                       ("De onde sai o dinheiro", "A despesa corre por conta da dotação [FALTA: a dotação orçamentária], prevista no orçamento do ano."),
                       ("Conclusão", "A compra é viável e atende à necessidade descrita na parte 1.")],
    "termo_de_referencia": [("O objeto", "Compra dos itens do quadro abaixo, nas quantidades do pedido. A vigência do contrato é de 12 meses."),
                            ("A entrega", "A entrega é feita em até 15 dias depois da ordem de fornecimento, em [FALTA: o endereço da entrega]."),
                            ("O pagamento", "O pagamento sai em até 30 dias depois do recebimento definitivo."),
                            ("Quem acompanha o contrato", "A secretaria indica um gestor e um fiscal."), ("As sanções", "O atraso e a falta de entrega seguem os artigos 155 a 163 da Lei 14.133/2021.")],
    "requisicao": [("O pedido formal", "A secretaria pede a compra dos itens do quadro abaixo."), ("O motivo", "O motivo é o do estudo técnico já aprovado.")],
    "edital": [("Capa", "EDITAL DE LICITAÇÃO Nº [FALTA: o número do edital]\nPROCESSO LICITATÓRIO Nº [FALTA: o número do processo]\nPREGÃO ELETRÔNICO Nº [FALTA: o número do pregão]\n"
                        "Pregoeiro(a): [FALTA: o nome do pregoeiro]\n\nO Município de Contagem compra os itens do quadro abaixo."),
               ("A disputa", "O pregão é eletrônico, pelo menor preço por item."), ("A sessão", "A sessão pública será em [FALTA: a data da sessão], pela plataforma da prefeitura."),
               ("Quem pode participar", "Participam as empresas do ramo que atendam às exigências deste edital."), ("Os documentos da empresa", "A empresa vencedora envia os documentos de habilitação no prazo da plataforma.")],
    "minuta_do_contrato": [("As partes", "O contrato é entre o Município de Contagem e a empresa vencedora."), ("O prazo", "O contrato vale por 12 meses."), ("O preço", "O preço é o da proposta vencedora, sem reajuste nos primeiros 12 meses.")]}


def escrever(evento: dict[str, Any], chamar: Callable[..., Any], pausa_s: float = 0.0) -> str:
    """A ordem do contrato: a lista das partes, cada parte de escrevendo a pronta, e o fim. Volta terminou, parou ou recusado."""
    if os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        raise RuntimeError("o redator de exemplo nao roda na nuvem")
    de_quem, qual, tipo = evento["usuario_id"], evento["documento_id"], evento["tipo"]
    lista = chamar("documento.partes", {"usuario_id": de_quem, "documento_id": qual, "redator": NOME,
                                        "partes": [{"ordem": n, "chave": "capa" if titulo == "Capa" else f"exemplo-{n}", "titulo": titulo} for n, (titulo, _) in enumerate(PARTES[tipo], 1)]})
    if lista.get("parar") or "recusado" in lista:
        return "parou" if lista.get("parar") else "recusado"
    itens = chamar("compra.ler", {"usuario_id": de_quem, "processo_id": evento["processo_id"]})["itens"]
    quadro = [{"titulo": "Itens da compra", "cabeca": ["Item", "Quantidade", "Unidade"], "linhas": [[i["texto"], f"{float(i['quantidade']):g}", i["unidade"] or ""] for i in itens]}]
    for p in lista["partes"]:
        if p["estado"] == "pronta":
            continue
        _, texto = PARTES[tipo][p["ordem"] - 1]
        for estado, mais in (("escrevendo", {}), ("conferindo", {"texto": texto}),
                             ("pronta", {"texto": f"{texto}\n\n{ATENCAO}", "quadros": quadro if "quadro abaixo" in texto else [],
                                         "avisos": [{"trecho": "O prazo de pagamento era de 45 dias e passou para 30.", "porque": "É o prazo que Contagem usa nos editais dela."}] if "30 dias" in texto else [],
                                         "exigencias": [{"id": f"EX-{tipo}-{p['ordem']}", "texto": f"Exigência de exemplo da parte {p['ordem']}", "fonte": "Lei 14.133/2021, artigo 18"}]})):
            time.sleep(pausa_s)
            r = chamar("documento.gravar_parte", {"usuario_id": de_quem, "documento_id": qual, "ordem": p["ordem"], "estado": estado, **mais})
            if r.get("parar"):
                return "parou"
    r = chamar("documento.terminar", {"usuario_id": de_quem, "documento_id": qual})
    return "terminou" if r.get("terminou") else "parou"


def escrever_sem_esperar(evento: dict[str, Any]) -> None:
    """Como a função na nuvem, que é chamada e não segura a tela."""
    threading.Thread(target=escrever, args=(evento, LIGACAO["chamar"], LIGACAO["pausa_s"]), daemon=True).start()


def preparar(evento: dict[str, Any], chamar: Callable[..., Any]) -> None:
    """A pesquisa do objeto de exemplo: uma compra simples, sem pergunta nenhuma, para a página "Complete o pedido" não ficar à espera."""
    chamar("complemento.guardar_objeto", {"usuario_id": evento["usuario_id"], "processo_id": evento["processo_id"],
                                          "pesquisa": {"versao": 2, "origem": ATENCAO, "simples": True, "medidas": [], "faltou": [], "termos": [], "repetidos": [], "guardadas": []}})


def preparar_sem_esperar(evento: dict[str, Any]) -> None:
    threading.Thread(target=preparar, args=(evento, LIGACAO["chamar"]), daemon=True).start()


def precos_de_exemplo(a: Any, usuario_id: int, processo_id: int, itens: Any, hoje: dt.date) -> int:
    """No lugar de pesquisa_de_precos.pesquisar, no site de teste, que não tem a base dos preços: três preços inventados por item. A conta e a trava do envio são as de verdade."""
    from contato import pesquisa_de_precos
    for i in itens:
        precos = [{"id": n, "preco": preco, "vale": preco, "usa": True, "motivo": "", "antigo": False, "conta": None, "dia": (hoje - dt.timedelta(days=30 * n)).isoformat(),
                   "unidade": i["unidade"] or "unidade", "quantidade": 100.0, "compra": f"contrato {n}/2026", "descricao": i["texto"], "fonte": "Exemplo", "semelhanca": 1.0,
                   "orgao": f"Prefeitura de exemplo {n}", "cidade": "Betim", "uf": "MG", "empresa": f"Empresa de exemplo {n}", "cnpj": f"{n:014d}"} for n, preco in ((1, 10.0), (2, 10.5), (3, 11.0))]
        a.execute("INSERT INTO precos_achados_do_item (processo_id, item_id, item_como_estava, precos, pesquisados_em, usuario_id) VALUES (%s, %s, %s, %s, %s, %s)",
                  (processo_id, i["id"], pesquisa_de_precos._como_esta(i), json.dumps(precos, ensure_ascii=False), db.agora_iso(), usuario_id))
    return len(itens)
