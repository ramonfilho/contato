"""A conferência dos preços achados: um modelo pequeno lê o item e cada compra que a busca trouxe, e diz se o preço dela serve de comparação (27/12/2026).

Para que serve: a busca acha a compra pelas palavras, e as palavras não separam o condicionador de 12.000 BTUs do de 18.000, a resma da folha, nem o serviço do material dele.
O que acontece, em duas perguntas, e uma terceira quando faltam preços:
1- `do_item`: o que se recebe por uma unidade do item, com que outros nomes um edital chama a mesma coisa, e se é um serviço feito para um contrato só. Nesse caso o preço depende
   do tamanho do trabalho, não há preço comparável, e a compra vai direto ao pedido de preço a três empresas. São 3 respostas ao mesmo tempo, e vale a maioria.
2- `conferir`: de cada compra, se é o mesmo item na mesma unidade, o mesmo em outra unidade (com os dois tamanhos, e a conta quem faz é este arquivo) ou outro item, com o motivo.
   O modelo responde sem pensar, em 2 a 4 segundos.
3- `pensar_de_novo`: as compras recusadas voltam ao modelo, que desta vez pensa antes de responder. Ele acerta mais e leva de 5 a 15 segundos, e por isso só o item com menos de três preços passa aqui.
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
from contato.mesmas_palavras import para_o_modelo
from contato.respostas_guardadas import chave_da_pergunta, versao_da_pergunta

VOTOS_DO_ITEM = 3
FAIXAS_DA_QUANTIDADE = ((1, "1"), (12, "2 a 12"), (999, "13 a 999"))      # e "1.000 ou mais"
BLOCO = 20                  # quantas compras vão em cada pergunta. Os blocos de um item vão ao mesmo tempo
TAMANHO_DO_ITEM, TAMANHO_DA_COMPRA = 600, 260
MAX_TOKENS = 2500           # a resposta de 20 compras tem uns 500, e a cortada no meio não vale
MAX_TOKENS_PENSANDO = 4000  # o pensamento conta neste teto, e com ele o item mais caro fica em até 1 centavo de dólar: 3 blocos na primeira vez e 3 na segunda
MESMO, OUTRA_UNIDADE, OUTRO = "mesmo", "outra_unidade", "outro"
DO_PAR = ("par_de_precos", "par_de_precos_pensando")      # o assunto da porta única (contato/respostas_guardadas.py) na primeira vez e na segunda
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
    "Para cada compra da lista, diga se o preço dela serve de comparação para o item.\n"
    "Na primeira linha escreva ITEM e só o que o texto do item diz que muda o preço: a coisa, o uso e as medidas. Depois escreva uma linha por compra, na ordem da lista e sem pular nenhuma: o "
    "número, o que nela contraria a linha ITEM, em até 8 palavras, e a resposta depois do sinal de igual. Nada mais. Assim:\n"
    "ITEM: condicionador de ar split, 12.000 BTUs\n"
    "1: nada = MESMO\n"
    "2: 18.000 BTUs = OUTRO\n"
    "3: só a instalação = OUTRO\n"
    "4: item 1 unidade, compra 10 unidades = OUTRA UNIDADE\n"
    "O QUE CONTRARIA: só o que os dois textos dizem e não combina. O que a compra diz a mais, e o item não diz, é nada: para o item \"liquidificador industrial 6 litros\", a compra "
    "\"liquidificador industrial 6 litros, copo de inox, 840 W\" é nada. A medida que o item diz e a compra não diz também é nada. Marca, cor, quantidade comprada, órgão, prazo e jeito de "
    "escrever são nada.\n"
    "MESMO: é a mesma coisa, para o mesmo uso, nada contraria, e uma unidade da compra é uma unidade do item.\n"
    "OUTRA UNIDADE: é a mesma coisa, mas uma unidade da compra traz mais ou menos do que uma unidade do item. Escreva quanto vem em cada uma, na mesma medida: item em caixa de 5.000 folhas e "
    "compra em pacote de 500 é \"item 5000 folhas, compra 500 folhas\", e item por mês e compra pelo ano é \"item 1 mês, compra 12 meses\". Só use quando os textos dizem os dois tamanhos. "
    "Se a embalagem é outra e falta o tamanho, é OUTRO.\n"
    "OUTRO: é outro produto, outro uso, ou uma medida que muda o preço contraria a do item (tamanho, capacidade, potência, folhas, gramatura, material, profissional ou doméstico). "
    "Também é OUTRO quando um é o serviço e o outro é o material, um é o aluguel e o outro é a compra, um é a peça e o outro é o aparelho, ou um é o conjunto e o outro é uma parte dele.")
_LINHA = re.compile(r"^\W*(\d+)\s*[:.)-]\W*(.*?)[\s=:]*\b(MESMO|OUTRA UNIDADE|OUTRO)\W*$", re.IGNORECASE)
_NUMERO = r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)"
_TAMANHOS = re.compile(rf"item\D{{0,12}}?{_NUMERO}\s*([^,;]*?)[,;]?\s*(?:e\s+)?compra\D{{0,12}}?{_NUMERO}\s*([^,;.]*)", re.IGNORECASE)
# o que não precisa estar escrito em nenhum dos dois textos: 1, os meses do ano, os dias do mês e do ano, as horas, os minutos, a dúzia e o milheiro
_SABIDOS = {1.0, 12.0, 30.0, 365.0, 24.0, 60.0, 1000.0}


juiz.TAREFAS.update({SISTEMA_DO_ITEM: "tipo_do_item", SISTEMA_DAS_COMPRAS: "mesmo_item_do_preco"})      # o nome de cada pergunta na tela Custo de IA


def _limpo(texto: Any, tamanho: int) -> str:
    return " ".join(str(texto or "").split())[:tamanho]


def faixa_da_quantidade(quantidade: Any) -> str:
    """A pergunta e o nome da resposta levam a faixa em vez do número: 10 e 11 unidades do mesmo item são a mesma pergunta. O preço de uma unidade não depende dela, e a conta do total é do banco."""
    return next((nome for ate, nome in FAIXAS_DA_QUANTIDADE if float(quantidade or 1) <= ate), "1.000 ou mais")


def _pergunta_do_item(item: Mapping[str, Any]) -> str:
    return f"Item: {_limpo(item['texto'], TAMANHO_DO_ITEM)}\nUnidade: {(item['unidade'] or 'unidade').lower()}\nQuantidade: {faixa_da_quantidade(item['quantidade'])}"


def _pergunta_das_compras(item: Mapping[str, Any], compras: Sequence[Mapping[str, Any]]) -> str:
    linhas = [f"{k}. [{(c['unidade'] or 'sem unidade').lower()}] {_limpo(c['descricao'], TAMANHO_DA_COMPRA)}" for k, c in enumerate(compras, 1)]
    return (f"Item: {_limpo(item['texto'], TAMANHO_DO_ITEM)}\nUnidade do item: {(item['unidade'] or 'unidade').lower()}\nQuantidade: {faixa_da_quantidade(item['quantidade'])}\n\n"
            "Compras:\n" + "\n".join(linhas))


def _do_item_na_chave(item: Mapping[str, Any]) -> list[str]:
    return [para_o_modelo(item["unidade"] or "unidade"), faixa_da_quantidade(item["quantidade"])]


def chave_do_item(item: Mapping[str, Any]) -> str:
    """O nome da resposta de `do_item`: muda com o modelo, a instrução, os votos, e com o texto, a unidade e a faixa da quantidade do item. A prefeitura entra na porta, pelo cadastro."""
    return chave_da_pergunta("tipo_do_item", _limpo(item["texto"], TAMANHO_DO_ITEM), _do_item_na_chave(item), versao=versao_da_pergunta(SISTEMA_DO_ITEM, juiz.MODELO, VOTOS_DO_ITEM))


def chave_da_compra(item: Mapping[str, Any], compra: Mapping[str, Any], pensando: bool = False) -> str:
    """O nome da resposta sobre uma compra para um item. Cada compra tem a sua: a que entra na base é a única perguntada, e a resposta das outras não muda por causa dela.
    Vale para todas as secretarias da mesma prefeitura, que a porta põe na chave, porque o motivo pode repetir o que a pessoa digitou, e não vence: muda só com o texto, a unidade ou a faixa da quantidade do item, a
    compra comparada, a instrução ou o modelo. Só caixa, espaço e o acento que falta se juntam (mesmas_palavras.para_o_modelo): baia e baía são dois itens."""
    return chave_da_pergunta(DO_PAR[pensando], _limpo(item["texto"], TAMANHO_DO_ITEM), [*_do_item_na_chave(item), para_o_modelo(_limpo(compra["descricao"], TAMANHO_DA_COMPRA)),
                                                                                        para_o_modelo(compra["unidade"] or "")], versao=versao_da_pergunta(SISTEMA_DAS_COMPRAS, juiz.MODELO, pensando))


def _perguntar(sistema: str, texto: str, chave: str, chamada: Callable[[str, dict], dict] | None, pensar: bool = False, tempo: float | None = None) -> tuple[str, float]:
    jeito = {"thinking": {"type": "adaptive"}, "output_config": {"effort": "low"}, "max_tokens": MAX_TOKENS_PENSANDO} if pensar else {"thinking": {"type": "disabled"}, "max_tokens": MAX_TOKENS}
    corpo = {"model": juiz.MODELO, **jeito, "system": sistema, "messages": [{"role": "user", "content": texto}]}
    dado = chamada(chave, corpo) if chamada else juiz.chamar(chave, corpo, tempo=tempo or juiz.TEMPO_DA_CHAMADA_S)
    return juiz._texto_da_resposta(dado), juiz.custo_em_dolar(dado.get("usage") or {})


def _campo(resposta: str, nome: str) -> str:
    achado = re.search(rf"^\W*{nome}\s*:\s*(.+)$", resposta, re.IGNORECASE | re.MULTILINE)
    return achado[1].strip(" *.") if achado else ""


def do_item(item: Mapping[str, Any], chave: str, chamada: Callable[[str, dict], dict] | None = None) -> dict[str, Any]:
    """{"so_deste_contrato", "depende_de", "nomes", "inteira", "custo_usd"} pela maioria de 3 respostas. Levanta ErroDoJuiz quando menos de 2 chegam, e `inteira` diz se as 3 chegaram: só assim ela
    fica guardada para as próximas vezes."""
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
    return {"so_deste_contrato": len(so) * 2 > len(votos), "depende_de": motivo, "nomes": [n for n, _ in nomes.most_common(3)], "inteira": len(votos) == VOTOS_DO_ITEM, "custo_usd": sum(c for _, c in votos)}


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


def ler_resposta(resposta: str, item: Mapping[str, Any], compras: Sequence[Mapping[str, Any]]) -> list[dict[str, Any] | None]:
    """Uma resposta por compra, na ordem delas, e None na que o modelo pulou. A conversão sem os dois tamanhos escritos fica como outro item: preço sem prova de ser o mesmo não entra."""
    ditas = {int(m[1]): (m[3].upper(), m[2].strip(" .*=")) for m in map(_LINHA.match, resposta.splitlines()) if m}
    saida: list[dict[str, Any] | None] = []
    for k, compra in enumerate(compras, 1):
        if k not in ditas:
            saida.append(None)
            continue
        tipo, dito = ditas[k]
        veredito, cabem, porque = MESMO if tipo == "MESMO" else OUTRO, None, "" if tipo == "MESMO" else dito[:160]
        if tipo == "OUTRA UNIDADE":
            if conta := _cabem(dito, item, compra):
                veredito, (cabem, porque) = (MESMO if conta[0] == 1 else OUTRA_UNIDADE), conta
            else:
                porque = "a embalagem é outra, e o texto não diz quanto vem nela"
        saida.append({"id": compra["id"], "veredito": veredito, "cabem": cabem, "porque": porque})
    return saida


def conferir(item: Mapping[str, Any], compras: Sequence[Mapping[str, Any]], chave: str, chamada: Callable[[str, dict], dict] | None = None) -> dict[str, Any]:
    """{"respostas": [{id, veredito, cabem, porque}], "custo_usd"}. A resposta que o modelo não deu leva `sem_resposta`, e não se guarda. O bloco que falha, e a compra que o modelo pulou, são perguntados mais uma vez. Se o bloco cair de novo,
    `falhou` vem com as respostas dos outros, que já foram pagas. ErroDoJuiz é só quando nenhum respondeu."""
    blocos = [compras[k:k + BLOCO] for k in range(0, len(compras), BLOCO)]

    def um(bloco: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]] | None, float]:
        faltam, ditas, gasto = list(bloco), {}, 0.0
        for vez in (1, 2):
            try:
                resposta, custo = _perguntar(SISTEMA_DAS_COMPRAS, _pergunta_das_compras(item, faltam), chave, chamada)
            except juiz.ErroDoJuiz:
                if vez == 2 and not ditas:
                    return None, gasto
                continue
            gasto += custo
            ditas.update({r["id"]: r for r in ler_resposta(resposta, item, faltam) if r})
            faltam = [c for c in faltam if c["id"] not in ditas]
            if not faltam:
                break
        return [ditas.get(c["id"]) or {"id": c["id"], "veredito": OUTRO, "cabem": None, "porque": "a conferência não respondeu sobre esta compra", "sem_resposta": True} for c in bloco], gasto
    if not blocos:
        return {"respostas": [], "custo_usd": 0.0}
    with ThreadPoolExecutor(len(blocos)) as grupo:
        partes = list(grupo.map(um, blocos))
    if all(lista is None for lista, _ in partes):
        raise juiz.ErroDoJuiz("o modelo nao respondeu sobre nenhuma compra")
    return {**({"falhou": True} if any(lista is None for lista, _ in partes) else {}), "respostas": [r for lista, _ in partes for r in lista or ()], "custo_usd": sum(c for _, c in partes)}


def pensar_de_novo(item: Mapping[str, Any], compras: Sequence[Mapping[str, Any]], primeira: Mapping[str, Any], chave: str, chamada: Callable[[str, dict], dict] | None = None,
                   tempo: float | None = None) -> dict[str, Any]:
    """A `primeira` conferência com as compras recusadas julgadas de novo, agora com o modelo pensando. O que ela aceitou continua aceito, e o bloco que falha fica como estava.
    `tempo` é o teto de cada chamada, em segundos. Mesmo formato de `conferir`, com o custo das duas, e `pensadas` diz de quais compras a resposta é nova."""
    recusadas = {r["id"] for r in primeira["respostas"] if r["veredito"] == OUTRO}
    de_novo = [c for c in compras if c["id"] in recusadas]

    def um(bloco: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]] | None, float]:
        try:
            resposta, custo = _perguntar(SISTEMA_DAS_COMPRAS, _pergunta_das_compras(item, bloco), chave, chamada, True, tempo)
        except juiz.ErroDoJuiz:
            return None, 0.0
        return [r for r in ler_resposta(resposta, item, bloco) if r], custo
    if not de_novo:
        return {"pensadas": set(), "respostas": list(primeira["respostas"]), "custo_usd": primeira["custo_usd"]}
    blocos = [de_novo[k:k + BLOCO] for k in range(0, len(de_novo), BLOCO)]
    with ThreadPoolExecutor(len(blocos)) as grupo:
        partes = list(grupo.map(um, blocos))
    novas = {r["id"]: r for lista, _ in partes for r in lista or ()}
    return {**({"falhou": True} if any(lista is None for lista, _ in partes) else {}), "pensadas": set(novas),
            "respostas": [novas.get(r["id"], r) for r in primeira["respostas"]], "custo_usd": primeira["custo_usd"] + sum(c for _, c in partes)}
