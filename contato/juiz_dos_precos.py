"""A conferência dos preços achados: um modelo pequeno lê o item e cada compra que a busca trouxe, e diz se o preço dela serve de comparação (27/12/2026).

Para que serve: a busca acha a compra pelas palavras, e as palavras não separam o condicionador de 12.000 BTUs do de 18.000, a resma da folha, nem o serviço do material dele.
O que acontece, em duas perguntas:
1- `do_item`: o que se recebe por uma unidade do item, com que outros nomes um edital chama a mesma coisa, e se é um serviço feito para um contrato só. Nesse caso o preço depende
   do tamanho do trabalho, não há preço comparável, e a compra vai direto ao pedido de preço a três empresas. São 3 respostas ao mesmo tempo, e vale a maioria.
2- `conferir`: de cada compra, se é o mesmo item na mesma unidade, o mesmo em outra unidade (com os dois tamanhos, e a conta quem faz é este arquivo) ou outro item, com o motivo.
O modelo não vê o preço de nenhuma compra: ele escolhe pelo que a coisa é, e o valor não pode puxar a escolha.
Quem usa: contato/preparo_dos_precos.py, que roda antes de a pessoa abrir a página dos preços. É o mesmo modelo, a mesma chave e a mesma chamada do juiz das compras parecidas
(contato/juiz_da_base_de_leitura.py).
Como se prova: tests/test_juiz_dos_precos.py, sem rede, e a medida contra compras reais de Contagem.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from contato import juiz_da_base_de_leitura as juiz

VOTOS_DO_ITEM = 3
BLOCO = 20                  # quantas compras vão em cada pergunta. Os blocos de um item vão ao mesmo tempo
TAMANHO_DO_ITEM, TAMANHO_DA_COMPRA = 600, 260
MAX_TOKENS = 1500
MESMO, OUTRA_UNIDADE, OUTRO = "mesmo", "outra_unidade", "outro"
SISTEMA_DO_ITEM = (
    "Você ajuda na pesquisa de preços de uma prefeitura. Vem um item que ela quer comprar, com a unidade e a quantidade. Diga se o texto do item basta para comparar o preço de uma unidade "
    "com o que outros órgãos pagaram. Responda só com estas quatro linhas, curtas:\n"
    "UMA UNIDADE É: o que a prefeitura recebe quando paga uma unidade\n"
    "O TAMANHO DEPENDE DE: o que é só deste contrato e muda o tamanho do trabalho, em até 12 palavras, ou nada\n"
    "TIPO: comum ou só deste contrato\n"
    "NOMES: até 3 nomes curtos com que um edital chama a mesma coisa, com a medida que o item diz, separados por vírgula. Nunca um nome mais geral, nem o de uma parte dela\n"
    "Comum: todo produto, mesmo com pouca descrição ou com entrega e instalação junto. E o serviço ou aluguel vendido por uma medida que é igual em qualquer lugar: por mês, hora, quilômetro, "
    "diária, metro quadrado, refeição, pessoa, exame, lavagem, ponto de internet ou veículo.\n"
    "Só deste contrato: o serviço, a obra, o evento, o convênio, o rateio ou o aluguel de imóvel em que uma unidade é o trabalho inteiro ou a parcela dele, e o tamanho do trabalho é só deste "
    "contrato: quantos alunos, prédios, equipamentos, candidatos, postos de trabalho, consumo ou área ele atende.\n"
    "A quantidade ajuda: um serviço com milhares de unidades é contado por pessoa ou por vez, e com 1 ou 12 costuma ser o contrato inteiro ou o mês dele. Na dúvida, é comum.")
SISTEMA_DAS_COMPRAS = (
    "Você confere preços para a pesquisa de preços de uma prefeitura. Vem o item que ela quer comprar e uma lista numerada de compras que outros órgãos públicos já fizeram. "
    "Para cada compra da lista, diga se o preço dela serve de comparação para o item. Escreva uma linha por compra, na ordem da lista, sem mais nada, em uma destas três formas:\n"
    "1: MESMO\n"
    "2: OUTRA UNIDADE item 1 folha, compra 500 folhas\n"
    "3: OUTRO o que é diferente, em até 8 palavras\n"
    "MESMO: é a mesma coisa, para o mesmo uso, e uma unidade da compra é uma unidade do item. Marca, cor, quantidade comprada, órgão e jeito de escrever não mudam a coisa.\n"
    "OUTRA UNIDADE: é a mesma coisa, mas uma unidade da compra traz mais ou menos do que uma unidade do item. Escreva quanto vem em uma unidade do item e quanto vem em uma unidade da compra, "
    "na mesma medida: item em caixa de 5.000 folhas e compra em pacote de 500 é \"item 5000 folhas, compra 500 folhas\", e item por mês e compra pelo ano é \"item 1 mês, compra 12 meses\". "
    "Só use quando os textos dizem os dois tamanhos. Se a embalagem é outra e falta o tamanho, é OUTRO.\n"
    "OUTRO: é outro produto, outro uso, ou uma medida que muda o preço é outra (tamanho, capacidade, potência, folhas, gramatura, material, profissional ou doméstico). "
    "Também é OUTRO quando um é o serviço e o outro é o material, um é o aluguel e o outro é a compra, um é a peça e o outro é o aparelho, ou um é o conjunto e o outro é uma parte dele. "
    "Quando a compra não diz uma medida que o item diz, e o resto é igual, ela é MESMO. Quando a compra diz a medida e ela é outra, é OUTRO.")
_LINHA = re.compile(r"^\W*(\d+)\W+(MESMO|OUTRA UNIDADE|OUTRO)\b[\s:,.]*(.*)$", re.IGNORECASE)
_NUMERO = r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)"
_TAMANHOS = re.compile(rf"item\D{{0,12}}?{_NUMERO}\s*([^,;]*?)[,;]?\s*(?:e\s+)?compra\D{{0,12}}?{_NUMERO}\s*([^,;.]*)", re.IGNORECASE)
# o que não precisa estar escrito em nenhum dos dois textos: 1, os meses do ano, os dias do mês e do ano, as horas, os minutos, a dúzia e o milheiro
_SABIDOS = {1.0, 12.0, 30.0, 365.0, 24.0, 60.0, 1000.0}


juiz.TAREFAS.update({SISTEMA_DO_ITEM: "tipo_do_item", SISTEMA_DAS_COMPRAS: "mesmo_item_do_preco"})      # o nome de cada pergunta na tela Custo de IA


def _limpo(texto: Any, tamanho: int) -> str:
    return " ".join(str(texto or "").split())[:tamanho]


def _pergunta_do_item(item: Mapping[str, Any]) -> str:
    return f"Item: {_limpo(item['texto'], TAMANHO_DO_ITEM)}\nUnidade: {(item['unidade'] or 'unidade').lower()}\nQuantidade: {float(item['quantidade'] or 1):g}"


def _pergunta_das_compras(item: Mapping[str, Any], compras: Sequence[Mapping[str, Any]]) -> str:
    linhas = [f"{k}. [{(c['unidade'] or 'sem unidade').lower()}] {_limpo(c['descricao'], TAMANHO_DA_COMPRA)}" for k, c in enumerate(compras, 1)]
    return (f"Item: {_limpo(item['texto'], TAMANHO_DO_ITEM)}\nUnidade do item: {(item['unidade'] or 'unidade').lower()}\nQuantidade: {float(item['quantidade'] or 1):g}\n\n"
            "Compras:\n" + "\n".join(linhas))


def _perguntar(sistema: str, texto: str, chave: str, chamada: Callable[[str, dict], dict] | None) -> tuple[str, float]:
    dado = (chamada or juiz.chamar)(chave, {"model": juiz.MODELO, "max_tokens": MAX_TOKENS, "system": sistema, "thinking": {"type": "disabled"},
                                            "messages": [{"role": "user", "content": texto}]})
    return juiz._texto_da_resposta(dado), juiz.custo_em_dolar(dado.get("usage") or {})


def _campo(resposta: str, nome: str) -> str:
    achado = re.search(rf"^\W*{nome}\s*:\s*(.+)$", resposta, re.IGNORECASE | re.MULTILINE)
    return achado[1].strip(" *.") if achado else ""


def do_item(item: Mapping[str, Any], chave: str, chamada: Callable[[str, dict], dict] | None = None) -> dict[str, Any]:
    """{"so_deste_contrato", "depende_de", "nomes", "custo_usd"} pela maioria de 3 respostas. Levanta ErroDoJuiz quando menos de 2 chegam."""
    def uma(_: int) -> tuple[str, float] | None:
        try:
            return _perguntar(SISTEMA_DO_ITEM, _pergunta_do_item(item), chave, chamada)
        except juiz.ErroDoJuiz:
            return None
    with ThreadPoolExecutor(VOTOS_DO_ITEM) as grupo:
        votos = [v for v in grupo.map(uma, range(VOTOS_DO_ITEM)) if v and _campo(v[0], "TIPO")]
    if len(votos) * 2 <= VOTOS_DO_ITEM:
        raise juiz.ErroDoJuiz("o modelo nao disse que tipo de item e")
    so = [v for v, _ in votos if _campo(v, "TIPO").lower().startswith(("só", "so "))]
    nomes = Counter(n.strip(" .").lower() for v, _ in votos for n in _campo(v, "NOMES").split(",") if 2 < len(n.strip()) <= 80)
    motivo = next((m for m in (_campo(v, "O TAMANHO DEPENDE DE") for v in so) if m and not m.lower().startswith("nada")), "")
    return {"so_deste_contrato": len(so) * 2 > len(votos), "depende_de": motivo, "nomes": [n for n, _ in nomes.most_common(3)], "custo_usd": sum(c for _, c in votos)}


def _valor(numero: str) -> float:
    if "," in numero:
        numero = numero.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", numero):
        numero = numero.replace(".", "")
    return float(numero)


def _numeros(texto: str) -> set[float]:
    # o Tribunal tira a pontuação, e "5.000 folhas" chega como "5 000 FOLHAS"
    com_espaco = {float(n.replace(" ", "")) for n in re.findall(r"\b\d{1,3}(?: \d{3})+\b", texto)}
    return {_valor(n) for n in re.findall(_NUMERO, texto)} | {float(n) for n in re.findall(r"\d+", texto)} | com_espaco


def _cabem(dito: str, item: Mapping[str, Any], compra: Mapping[str, Any]) -> tuple[float, str] | None:
    """Quantas unidades do item vêm em uma da compra, e a conta por extenso. O tamanho que o modelo escreveu precisa estar no texto do item ou no da compra, senão a conversão não vale."""
    achado = _TAMANHOS.search(dito)
    if not achado:
        return None
    do_item_, da_compra = _valor(achado[1]), _valor(achado[3])
    escritos = _numeros(f"{item['texto']} {item['unidade'] or ''} {compra['descricao']} {compra['unidade'] or ''}") | _SABIDOS
    if min(do_item_, da_compra) <= 0 or not {do_item_, da_compra} <= escritos:
        return None
    return da_compra / do_item_, f"uma unidade do item tem {achado[1]} {achado[2].strip()}, e uma da compra tem {achado[3]} {achado[4].strip()}".strip()


def ler_resposta(resposta: str, item: Mapping[str, Any], compras: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Uma resposta por compra, na ordem delas. A compra que o modelo pulou, e a conversão sem os dois tamanhos escritos, ficam como outro item: preço sem prova de ser o mesmo não entra."""
    ditas = {int(m[1]): (m[2].upper(), m[3].strip(" .*")) for m in map(_LINHA.match, resposta.splitlines()) if m}
    saida = []
    for k, compra in enumerate(compras, 1):
        tipo, dito = ditas.get(k, ("OUTRO", "a conferência não respondeu sobre esta compra"))
        veredito, cabem, porque = MESMO if tipo == "MESMO" else OUTRO, None, "" if tipo == "MESMO" else dito[:160]
        if tipo == "OUTRA UNIDADE":
            if conta := _cabem(dito, item, compra):
                veredito, (cabem, porque) = (MESMO if conta[0] == 1 else OUTRA_UNIDADE), conta
            else:
                porque = "a embalagem é outra, e o texto não diz quanto vem nela"
        saida.append({"id": compra["id"], "veredito": veredito, "cabem": cabem, "porque": porque})
    return saida


def conferir(item: Mapping[str, Any], compras: Sequence[Mapping[str, Any]], chave: str, chamada: Callable[[str, dict], dict] | None = None) -> dict[str, Any]:
    """{"respostas": [{id, veredito, cabem, porque}], "custo_usd"}. O bloco que falha é pedido mais uma vez, e se falhar de novo a conferência inteira levanta ErroDoJuiz."""
    blocos = [compras[k:k + BLOCO] for k in range(0, len(compras), BLOCO)]

    def um(bloco: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], float]:
        for vez in (1, 2):
            try:
                resposta, custo = _perguntar(SISTEMA_DAS_COMPRAS, _pergunta_das_compras(item, bloco), chave, chamada)
                return ler_resposta(resposta, item, bloco), custo
            except juiz.ErroDoJuiz:
                if vez == 2:
                    raise
        raise AssertionError("sem saida")
    if not blocos:
        return {"respostas": [], "custo_usd": 0.0}
    with ThreadPoolExecutor(len(blocos)) as grupo:
        partes = list(grupo.map(um, blocos))
    return {"respostas": [r for lista, _ in partes for r in lista], "custo_usd": sum(c for _, c in partes)}
