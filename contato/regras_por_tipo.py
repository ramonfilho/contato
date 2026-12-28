"""O que não depende de criatividade no estudo e no termo: a regra e o texto certo de cada tipo de compra (27/12/2026).

Para que serve: material, serviço, serviço com mão de obra e locação têm recebimento, medição, pagamento, garantia, vigência, reajuste e fiscalização diferentes. O programa
escreve essas partes sozinho, e o modelo só escreve o que é próprio do objeto.
Entrada: a compra (com o que o Novo pedido trouxe), a natureza e a ficha de contato/redator_ficha.py.
O que acontece: 1- `tipo_da_compra` diz qual dos quatro é; 2- `regras` troca as linhas da ficha pelas do tipo, com a multa do Decreto 1.998/2026, a vigência que cobre a execução e a
participação da micro empresa pela data do documento (contato/regras_do_edital.py); 3- `parte_pronta` escreve a parte inteira com as cláusulas de
contato/dados/texto_por_tipo_de_compra.json, que guarda de que termo real cada uma saiu e o que foi corrigido pela lei; 4- a dotação e a linha do plano que ninguém confirmou
saem como indicadas, com o aviso, e a que é de outra secretaria, de outra classe ou de outro tipo de gasto fica de fora.
Saída: as linhas da ficha, o texto, os quadros e os avisos. Quem usa: contato/redator.py e contato/redator_ficha.py. Como se prova: tests/test_regras_por_tipo.py.
Obra fica como estava: nenhuma função daqui muda o documento dela.
"""
from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from contato import jornada_de_trabalho, multas_do_decreto, regras_do_edital
from contato.redator_conferencia import simples

MATERIAL, SERVICO, MAO_DE_OBRA, LOCACAO, OBRA = "material", "servico", "mao_de_obra", "locacao", "obra"
TIPOS = (MATERIAL, SERVICO, MAO_DE_OBRA, LOCACAO)
DADOS = Path(__file__).parent / "dados" / "texto_por_tipo_de_compra.json"
DO_PROGRAMA = {"estudo_tecnico": ("alinhamento_ao_plano_anual", "orcamento", "gestao_e_fiscalizacao"),
               "termo_de_referencia": ("garantia_do_objeto", "gestao_e_fiscalizacao", "medicao_e_pagamento", "condicoes_gerais", "sancoes", "valor_estimado", "orcamento")}
DECRETO_DAS_MULTAS = "Decreto municipal 1.998/2026"
_LOCACAO = re.compile(r"\b(?:locacao|aluguel|alugar)\b(?! de mao de obra)")
_MAO_DE_OBRA = re.compile(r"dedicacao exclusiva|terceirizad|locacao de mao de obra|postos? de (?:servico|trabalho|vigilancia)|\b(?:porteir\w+|portaria|vigias?|vigilantes?|vigilancia (?:armada|desarmada|patrimonial)|"
                          r"recepcionistas?|zelador\w*|copeir\w+|auxiliar(?:es)? de limpeza|limpeza (?:predial|e conservacao)|conservacao e limpeza|brigadistas?)\b")
_HORA_MARCADA = re.compile(r"\b(?:plantao|plantoes|plantonist\w+|eventos?|corridas?|shows?|arbitragem|transporte escolar|motoristas?)\b")
_TEMPO = re.compile(r"(\d{1,3})\s*(?:\([^)]{2,40}\)\s*)?(dias? uteis|dias?|horas?|meses|mes|anos?)")
_DIA = re.compile(r"\b(\d{1,2})o? de (janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro) de (20\d\d)\b|\b(\d{1,2})/(\d{1,2})/(20\d\d)\b")
_MESES = ("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
_CODIGO = re.compile(r"\d[\d.]*\d(?=\D|$)")
_CONDUTAS = {MATERIAL: "não manter as condições de habilitação", SERVICO: "não manter as condições de habilitação ou subcontratar além do permitido", LOCACAO: "não manter as condições de habilitação ou não fazer a manutenção",
             MAO_DE_OBRA: "atrasar salário ou benefício, manter empregado sem qualificação ou não substituir quem o gestor pedir"}


@lru_cache(maxsize=1)
def _dados() -> dict[str, Any]:
    return json.loads(DADOS.read_text(encoding="utf-8"))


def _texto(compra: Mapping[str, Any]) -> str:
    return simples(f"{compra.get('titulo') or ''} " + " ".join(f"{i.get('texto') or ''} {i.get('descricao') or ''}" for i in compra["itens"]))


def tipo_da_compra(compra: Mapping[str, Any], natureza: str) -> str:
    """Um dos quatro TIPOS, ou obra. A natureza vem do catálogo e das palavras do pedido (redator.natureza)."""
    if natureza == OBRA:
        return OBRA
    texto = _texto(compra)
    if _LOCACAO.search(texto):
        return LOCACAO
    return MATERIAL if natureza == MATERIAL else MAO_DE_OBRA if _MAO_DE_OBRA.search(texto) else SERVICO


def natureza_certa(compra: Mapping[str, Any], natureza: str) -> str:
    """O bem alugado está no catálogo como material, e a compra é de serviço."""
    return SERVICO if natureza == MATERIAL and _LOCACAO.search(_texto(compra)) else natureza


def dias(prazo: str) -> int:
    """Quantos dias corridos há num prazo escrito. 0 quando ele não diz número."""
    m = _TEMPO.search(simples(prazo))
    if not m:
        return 0
    n, u = int(m.group(1)), m.group(2)
    return math.ceil(n * (1.4 if "uteis" in u else 30.4 if u.startswith("mes") else 365 if u.startswith("ano") else 1 / 24 if u.startswith("hora") else 1))


def dia_marcado(prazo: str) -> date | None:
    """O dia do calendário que o prazo diz, quando ele é uma data, e não uma conta de dias."""
    m = _DIA.search(simples(prazo).replace("º", "o"))
    try:
        return None if not m else date(int(m.group(3)), _MESES.index(m.group(2)) + 1, int(m.group(1))) if m.group(2) else date(int(m.group(6)), int(m.group(5)), int(m.group(4)))
    except ValueError:
        return None


def evento(compra: Mapping[str, Any]) -> bool:
    """O serviço de um dia só, como uma corrida de rua: um evento, ou a execução com o dia marcado no pedido. Ele não dura 12 meses nem é serviço contínuo."""
    um = len(compra["itens"]) == 1 and simples(str(compra["itens"][0].get("unidade") or "")) == "evento" and float(compra["itens"][0]["quantidade"]) == 1
    return um or dia_marcado(str((compra.get("entrega") or {}).get("prazo") or "")) is not None


def por_diaria(compra: Mapping[str, Any]) -> bool:
    """O aluguel contado por dia de uso, como a tenda da feira: não há mês para medir nem 1/30 para descontar."""
    return all(simples(str(i.get("unidade") or "")).startswith(("diaria", "dia", "evento", "hora")) for i in compra["itens"])


def _na_diaria(texto: str) -> str:
    """A cláusula do aluguel mensal, dita para o aluguel por dia de uso."""
    for de, para in (("A medição é mensal, pelos bens que ficaram à disposição do Município.", "A medição é feita depois de cada uso, pelas diárias dos bens que a vistoria aceitou."),
                     ("é descontado, a 1/30 do valor mensal dele por dia.", "não é pago."), ("o mês do aluguel", "os dias do aluguel"),
                     ("mensal, pelos bens à disposição, com desconto do dia parado.", "depois de cada uso, pelas diárias dos bens aceitos, sem pagar o dia parado.")):
        texto = texto.replace(de, para)
    return texto


def _execucao(compra: Mapping[str, Any], prazo: str, tipo: str) -> int:
    """Da ordem até a última entrega, ou até o fim do serviço. O prazo que é um dia do calendário se conta da data do documento."""
    if dia := dia_marcado(prazo):
        return max(1, (dia - data_do_documento(compra)).days)
    e = (compra.get("pedido") or {}).get("entrega") or {}
    espacadas = (int(e.get("partes") or 1) - 1) * int(e.get("cada_dias") or 0)
    return (dias(prazo) or (0 if tipo == MATERIAL else 365)) + espacadas


def data_do_documento(compra: Mapping[str, Any]) -> date:
    d = compra.get("data_do_documento")
    return d if isinstance(d, date) else date.fromisoformat(str(d)[:10]) if d else date.today()


# --- as linhas da ficha -------------------------------------------------------------------------------------------------------------------------------

def _participacao(compra: Mapping[str, Any], tipo: str) -> dict[str, Any]:
    """Uma frase só: exclusiva, com cota ou aberta, com o motivo, pelo limite que vale na data do documento."""
    # enquanto a pesquisa não existe, vale o valor preliminar do estudo: assim o estudo e o termo dizem a mesma coisa de quem pode disputar
    quando, itens, precos = data_do_documento(compra), compra["itens"], (compra.get("precos") or compra.get("preliminar") or {}).get("itens") or []
    limite, fonte, _ = regras_do_edital.limite_da_micro_empresa(quando)
    if len(precos) != len(itens):
        precos = [{}] * len(itens)
    conta = regras_do_edital.participacao([{"total": p.get("total"), "quantidade": i["quantidade"]} for i, p in zip(itens, precos, strict=True)], MATERIAL if tipo == MATERIAL else SERVICO, quando)
    quem, valor, linhas = "microempresa, empresa de pequeno porte e microempreendedor individual", regras_do_edital.reais(limite), []

    def item(k: str) -> tuple[str, bool]:
        n = [p.numero for p in conta if p.regime == k]
        return ("O item " if len(n) == 1 else "Os itens ") + (n[0] if len(n) == 1 else ", ".join(n[:-1]) + " e " + n[-1]), len(n) == 1
    regimes = {p.regime for p in conta}
    if "exclusivo" in regimes:
        nome, um = item("exclusivo")
        linhas.append(f"{nome} {'é' if um else 'são'} só para {quem}, porque o valor {'dele' if um else 'de cada um'} não passa de {valor}, o limite do {fonte}.")
    for p in (p for p in conta if p.regime == "cota"):
        linhas.append(f"No item {p.numero}, 25% da quantidade ({p.reservada:g} de {p.quantidade:g}) ficam reservados a {quem}, porque o valor dele passa de {valor} e o bem se divide (art. 48, inciso III, da Lei "
                      "Complementar nº 123/2006). O restante é de ampla participação.")
    if "ampla" in regimes:
        nome, um = item("ampla")
        porque = "a quantidade não se divide em cotas" if tipo == MATERIAL else "a cota de 25% é só para a compra de bens"
        linhas.append(f"{nome} {'é' if um else 'são'} de ampla participação, porque o valor {'dele' if um else 'de cada um'} passa de {valor} e {porque} (art. 48, incisos I e III, da Lei Complementar nº 123/2006).")
    if "sem_valor" in regimes:
        cota = ", com 25% da quantidade reservados a elas quando o bem se divide" if tipo == MATERIAL else ""
        linhas.append(f"A participação sai do valor de cada item na pesquisa de preços. Até {valor}, o item é só para {quem} ({fonte}). Acima disso, a participação é ampla{cota}.")
    linhas.append("Em todos os casos valem o desempate e o prazo para regularizar documento fiscal dos arts. 42 a 45 da Lei Complementar nº 123/2006.")
    regime = next((r for r in ("exclusivo", "cota", "ampla") if r in regimes), "")
    return {"texto": " ".join(linhas), "origem": f"{fonte}, na data do documento ({quando:%d/%m/%Y})", "da_lei": True, **({"valor": regime, "parte": regras_do_edital.COTA, "o_que": "participação da micro empresa"} if regime else {})}


def participacao(compra: Mapping[str, Any], natureza: str) -> str:
    """A frase de quem pode disputar cada item, pelo valor que a compra tem agora."""
    return str(_participacao(compra, tipo_da_compra(compra, natureza))["texto"])


def regras(base: Mapping[str, Mapping[str, Any]], compra: Mapping[str, Any], natureza: str) -> dict[str, dict[str, Any]]:
    """As linhas da ficha (redator_ficha.regras) com o que é do tipo da compra no lugar da regra única de produto."""
    tipo, saem = tipo_da_compra(compra, natureza), {k: dict(v) for k, v in base.items()}
    if tipo == OBRA:
        return saem

    def por(chave: str, texto: str, origem: str, valor: str = "", o_que: str = "", da_lei: bool = False) -> None:
        saem[chave] = {"texto": texto, "origem": origem, **({"valor": valor, "o_que": o_que or chave} if valor else {}), **({"da_lei": True} if da_lei else {})}
    fontes, bem, hora = _dados()["fontes"], tipo == MATERIAL, tipo == SERVICO and bool(_HORA_MARCADA.search(_texto(compra)))
    prazo = saem["prazo"]["texto"]
    if tipo == SERVICO and evento(compra):
        dita = str((compra.get("entrega") or {}).get("prazo") or "").rstrip(".")
        por("prazo", f"Data da execução: {dita}." if dita else "Data da execução: a secretaria ainda não informou. Escreva sem data: no dia que a ordem de serviço marcar.",
            saem["prazo"]["origem"] if dita else "o pedido, que não diz a data")
        prazo = saem["prazo"]["texto"]
    elif not bem and saem["prazo"].get("valor"):          # ninguém informou: um ano de serviço, contado da ordem, e não da assinatura
        por("prazo", "Prazo da execução: 12 meses, contados do dia que a ordem de serviço marcar.", saem["prazo"]["origem"], "12 meses", "prazo da execução")
        prazo = saem["prazo"]["texto"]
    execucao = _execucao(compra, prazo, tipo)
    if not bem:
        por("provisorio", {SERVICO: "Recebimento provisório: pelo fiscal do contrato, em até 5 dias úteis depois do fim de cada medição, por termo detalhado.",
                           MAO_DE_OBRA: "Recebimento provisório: todo mês, pelo fiscal técnico e pelo fiscal administrativo, em até 5 dias úteis, por termo detalhado.",
                           LOCACAO: "Recebimento provisório: pelo fiscal do contrato, na entrega de cada bem, por termo de vistoria."}[tipo],
            "art. 140, I, da Lei 14.133/2021 e Decreto municipal 847/2023", *(("5 dias úteis", "prazo do recebimento provisório") if tipo != LOCACAO else ()))
    else:
        saem["provisorio"]["texto"] = "Recebimento provisório: pelo fiscal do contrato, no ato da entrega, de forma sumária."
    # quem espera 120 dias por um barco não troca o barco em 5, e plantão descoberto não espera 5 dias
    if bem and execucao > 30 and dias(prazo) > 30:
        n = max(7, dias(prazo) // 2)
        por("troca", f"O item recusado ou com defeito é trocado pela contratada em até {n} dias corridos, contados da notificação, sem custo para o Município.", "metade do prazo da entrega, que passa de 30 dias",
            f"{n} dias corridos", "prazo para trocar o item recusado")
    elif not bem and (hora or tipo != SERVICO):
        valor, texto, de = {SERVICO: ("2 horas", "O horário que ficar descoberto é reposto pela contratada em até 2 horas do aviso", "o prazo de substituição da compra 222/2025 da Saúde"),
                            MAO_DE_OBRA: ("1 hora", "O posto sem o profissional é coberto por substituto em até 1 hora do aviso", fontes["mao_de_obra"]),
                            LOCACAO: ("24 horas", "O bem que parar é consertado ou trocado por outro igual ou melhor em até 24 horas do chamado", fontes["locacao"])}[tipo]
        por("troca", texto + ", sem custo para o Município.", de, valor, "prazo da substituição")
    folga = (0 if bem else 10) + sum(dias(str(saem[k].get("valor") or "")) for k in ("provisorio", "definitivo", "pagamento", *(["troca"] if bem else [])))
    meses = max(12, math.ceil((execucao + folga) / 30.5))
    por("vigencia", f"Vigência do contrato: {meses} meses, contados da assinatura. Ela cobre a execução inteira e a folga para a ordem, o recebimento e o pagamento da última parcela.",
        "o que Contagem mais usa nos termos de referência" if meses == 12 else "o prazo da execução mais a folga do recebimento e do pagamento", f"{meses} meses", "vigência do contrato")
    if tipo in (MAO_DE_OBRA, LOCACAO) or (tipo == SERVICO and execucao >= 360 and not evento(compra)):          # o serviço de 10 meses com fim certo não é contínuo
        por("prorrogacao", "O contrato é de serviço contínuo e pode ser prorrogado até o limite de 10 anos, quando a prorrogação for vantajosa e houver orçamento.", "arts. 106 e 107 da Lei 14.133/2021")
    else:
        por("prorrogacao", "O contrato termina com o recebimento e o pagamento do objeto. Ele só é prorrogado quando a execução atrasa sem culpa da contratada.", "arts. 111 e 115, § 5º, da Lei 14.133/2021")
    por("medicao", "Medição: " + {MATERIAL: "por entrega aceita, pela quantidade de cada item.", SERVICO: ("depois da execução" if evento(compra) else f"no fim de cada {_periodo(compra, execucao)}") + ", só pelo que foi executado e atestado.",
                                  MAO_DE_OBRA: "mensal, pelos postos ocupados, com desconto da falta sem substituto.", LOCACAO: "mensal, pelos bens à disposição, com desconto do dia parado."}[tipo], fontes[tipo])
    por("correcao", "Se o Município atrasar o pagamento, o valor é corrigido pelo IPCA, da data em que a contratada cumpriu a obrigação até a do pagamento.", "art. 92, V, da Lei 14.133/2021")
    if tipo == MAO_DE_OBRA:
        por("jornada", "Jornada: até 42 horas por semana para cada empregado, e até 40 a partir de 16/12/2027.", jornada_de_trabalho.NORMA)
        por("repactuacao", "Repactuação: o preço da mão de obra muda pelo acordo, pela convenção ou pelo dissídio coletivo, depois de um ano, a pedido da contratada e com a planilha de custos.", "art. 135 da Lei 14.133/2021")
        por("garantia_da_contratacao", "Garantia da contratação: 5% do valor anual do contrato, com cobertura das verbas trabalhistas, numa das formas do art. 96 da Lei 14.133/2021.", fontes["mao_de_obra"], "5%", "garantia da contratação")
    # a empresa que não acha onde entregar a amostra é desclassificada: o endereço, quem avalia e quantas são saem prontos
    e = {**(compra.get("entrega") or {}), **{k: v for k, v in (((compra.get("pedido") or {}).get("entrega")) or {}).items() if k == "endereco" and v}}
    onde = ", ".join(str(e[k]).rstrip(".") for k in ("local", "endereco") if e.get(k))
    por("amostra", f"A amostra, quando exigida, é de uma unidade de cada item, entregue em até {_valor(saem, 'amostra', '5 dias úteis')} depois da convocação, {'neste endereço: ' + onde if onde else 'no local da entrega'}. "
        "Quem avalia é um servidor da área técnica da secretaria que pede, designado no processo, que registra num parecer o teste, o resultado e o motivo da recusa.",
        str((saem.get("amostra") or {}).get("origem") or "art. 42, § 2º, da Lei 14.133/2021"), _valor(saem, "amostra", "5 dias úteis"), "prazo da amostra")
    if tipo == LOCACAO and por_diaria(compra):
        saem["medicao"]["texto"] = _na_diaria(saem["medicao"]["texto"])
    d = DECRETO_DAS_MULTAS
    piso, teto = map(multas_do_decreto.curto, multas_do_decreto.limites())
    por("multa_atraso", f"Multa por atraso: 0,5% por dia sobre o valor da parcela em atraso, até {teto} do valor do contrato.", f"{d}, art. 8º", "0,5%", "multa por atraso", True)
    por("multa_fora_da_especificacao", "Multa por entregar ou executar fora da especificação: 5% sobre o valor da parcela inadimplida.", f"{d}, art. 11", "5%", "multa pela especificação", True)
    por("multa_outra_obrigacao", "Multa por descumprir outra obrigação do contrato: 3% sobre o valor do contrato.", f"{d}, art. 10", "3%", "multa por outra obrigação", True)
    por("multa_extincao", f"Multa pela inexecução total do contrato: {teto} sobre o valor do contrato.", f"{d}, art. 7º, § 1º, o mesmo percentual do edital e da minuta", teto, "multa pela inexecução total", True)
    por("multa_piso", f"Nenhuma multa é menor que {piso} nem maior que {teto} do valor do contrato.", f"art. 156, § 3º, da Lei 14.133/2021 e {d}, art. 7º, § 1º")
    saem["participacao"] = _participacao(compra, tipo)
    return saem


def _periodo(compra: Mapping[str, Any], execucao: int) -> str:
    return "mês" if execucao >= 60 and not evento(compra) and not int(((compra.get("pedido") or {}).get("entrega") or {}).get("cada_dias") or 0) else "etapa"


# --- a garantia, que não passa da validade ------------------------------------------------------------------------------------------------------------

def acertar_a_garantia(decide: Mapping[str, Any], tipo: str) -> dict[str, Any]:
    """Produto com validade curta, ou dita em parte do prazo, é garantido até a data impressa nele. A de quem dura mais fica como está."""
    d, g = dict(decide), decide.get("garantia") or {}
    validade = next((str(r.get("medida") or "") for r in d.get("requisitos") or [] if "validade" in simples(str(r.get("exigencia") or ""))), "")
    if tipo == MATERIAL and validade and ("%" in validade or not dias(validade) or dias(validade) <= max(dias(str(g.get("medida") or "")), 365)):
        d["garantia"] = {"medida": "até a data de validade impressa no produto", "origem": g.get("origem") or "o prazo de validade do produto", "vence": True}
    elif tipo in (MAO_DE_OBRA, LOCACAO):
        d["garantia"] = None          # a regra do tipo diz a substituição e a manutenção
    return d


def frase_da_garantia(garantia: Mapping[str, Any]) -> str:
    return f"Garantia: {garantia['medida']}." if garantia.get("vence") else f"Garantia: {garantia['medida']}, contada do recebimento definitivo, e nunca depois da validade impressa no produto."


# --- a dotação e a linha do plano ---------------------------------------------------------------------------------------------------------------------

_ENSINO = {"361": r"fundamental", "365": r"infantil|creche|pre.?escola", "366": r"jovens e adultos|\beja\b", "367": r"educacao especial|atendimento especializado"}


def _outra_finalidade(codigo: str, compra: Mapping[str, Any]) -> bool:
    """A verba de uma etapa do ensino não paga a compra de outra: 361 é o fundamental, 365 o infantil, 366 o de jovens e adultos e 367 a educação especial (Portaria 42/1999)."""
    texto = _texto(compra) + " " + simples(str((compra.get("entrega") or {}).get("local") or ""))
    da_verba = next((s for s in _ENSINO if re.search(rf"\b12\.?{s}\b", codigo)), "")
    ditas = {s for s, padrao in _ENSINO.items() if re.search(padrao, texto)}
    return bool(da_verba and ditas and da_verba not in ditas)


def _elemento(codigo: str) -> str:
    """Os dois números do elemento de despesa: 30 é material de consumo, 52 é equipamento, 39 é serviço de empresa."""
    m = re.search(r"[34]\.?[1-6]\.?9\d\.?(\d\d)", codigo)
    return m.group(1) if m else ""


def dotacao(compra: Mapping[str, Any], natureza: str) -> tuple[str, dict[str, str] | None]:
    """(a frase, o aviso da tela). A sugerida de outro tipo de gasto não entra. Frase vazia: não há dotação, e a parte abre o campo."""
    d = (compra.get("pedido") or {}).get("dotacao") or {}
    if d.get("registro_de_precos"):
        return "No registro de preços a dotação é indicada em cada contratação, antes da ordem (Lei nº 14.133/2021, art. 82, e Decreto Municipal nº 973/2023).", None
    dita = str(d.get("texto") or compra.get("dotacao") or "")
    codigo = str(d.get("codigo") or max(_CODIGO.findall(dita), key=len, default=""))
    if not codigo:
        return "", None
    elemento, serve = _elemento(codigo) or _elemento(str(d.get("natureza") or "")), {MATERIAL: ("30", "32", "52")}.get(natureza, ("33", "34", "35", "36", "37", "39", "40"))
    acao = f" ({d['nome_da_acao']})" if d.get("nome_da_acao") else ""
    if d.get("confirmado"):
        return f"A despesa corre pela dotação {codigo}{acao}.", None
    if (elemento and elemento not in serve) or _outra_finalidade(codigo, compra):
        return "", None
    return (f"A dotação indicada para a despesa é a {codigo}{acao}. Ela depende da análise da Câmara de Coordenação Orçamentária e Administração Financeira (CCOAF) e da reserva do valor, "
            "que vêm depois das assinaturas (Decreto Municipal nº 361/2021, art. 2º)."), {"trecho": codigo, "porque": f"Ninguém confirmou esta dotação. De onde veio: {d.get('origem') or ('sugestão do sistema' if d else 'o pedido')}"}


def _do_plano(compra: Mapping[str, Any]) -> tuple[dict[str, Any], bool, set[str], set[str]]:
    """(a linha do plano, se a sugerida serve, as palavras da secretaria que pede e as da linha)."""
    p = (compra.get("pedido") or {}).get("linha_do_plano") or {}
    quer = {x for x in re.findall(r"[a-z]{4,}", simples(str(compra.get("secretaria_nome") or compra.get("secretaria") or ""))) if x not in ("secretaria", "municipal")}
    tem = set(re.findall(r"[a-z]{4,}", simples(str(p.get("secretaria") or ""))))
    classe = {x[:5] for x in re.findall(r"[a-z]{4,}", simples(str(p.get("classe") or "")))} - {"mater", "equip", "servi", "diver", "outro", "geral", "gerai"}
    total = float((compra.get("precos") or {}).get("total") or 0)
    # a classe do bem diz o nome da coisa. A do serviço é larga ("serviços de saúde humana"), e não acha palavra igual no pedido de médicos
    do_objeto = bool(classe & {x[:5] for x in _texto(compra).split()}) or str(p.get("classe") or "").upper().startswith(("SERVI", "OUTROS SERVI", "OUTROS ESPORTES E SERVI"))
    serve = p.get("numero") and quer & tem and p.get("ano") == data_do_documento(compra).year and do_objeto and total <= float(p.get("valor") or 0)
    return p, bool(serve), quer, tem


def previsto_no_plano(compra: Mapping[str, Any]) -> dict[str, Any] | None:
    """A linha do plano anual que dá o valor previsto da compra sem preço público: a que alguém confirmou, ou a sugerida que serve. None sem linha, ou com a linha sem valor."""
    p, serve, _, _ = _do_plano(compra)
    return p if (serve or (p.get("confirmado") and p.get("numero"))) and float(p.get("valor") or 0) > 0 else None


def plano(compra: Mapping[str, Any]) -> tuple[str, dict[str, str] | None]:
    """(a frase, o aviso). Linha sugerida só entra quando é da mesma secretaria, do ano da assinatura, da mesma classe e cobre o valor."""
    p = (compra.get("pedido") or {}).get("linha_do_plano") or {}
    if p.get("confirmado") and p.get("numero"):
        return f"A contratação está na linha {p['numero']} do plano de contratações anual de {p['ano']}, {str(p.get('classe') or '').capitalize()}, da {p.get('secretaria') or 'prefeitura'}.", None
    if not p and compra.get("linha_do_plano"):
        l = compra["linha_do_plano"]
        dita = (l if isinstance(l, str) else ", ".join(f"{k} {v}" for k, v in l.items() if v)).rstrip(".")
        return f"A linha indicada do plano de contratações anual é esta: {dita}.", {"trecho": dita, "porque": "Ninguém confirmou esta linha do plano. De onde veio: o pedido"}
    _, serve, quer, tem = _do_plano(compra)
    if serve:
        return (f"A linha indicada do plano de contratações anual de {p['ano']} é a {p['numero']}, {str(p['classe']).capitalize()}, da {p['secretaria']}.",
                {"trecho": f"a {p['numero']}, {str(p['classe']).capitalize()}", "porque": f"Ninguém confirmou esta linha do plano. De onde veio: {p.get('origem') or 'sugestão do sistema'}"})
    ano = data_do_documento(compra).year
    if p.get("numero") and quer & tem and p.get("ano") != ano:          # só se conhece o plano de outro ano: dizer que a compra não está no deste seria inventar
        return (f"A linha desta contratação no plano de contratações anual de {ano} é indicada na requisição. Se ela não constar do plano, a requisição segue com a aprovação do Secretário Municipal de "
                "Planejamento e Gestão, como pede o art. 14, parágrafo único, do Decreto Municipal nº 1.316/2024."), {
                    "trecho": "é indicada na requisição", "porque": f"O plano de {ano} ainda não foi lido. No de {p['ano']}, a linha mais parecida é a {p['numero']}."}
    return ("Esta contratação não consta do plano de contratações anual. Ela segue com a justificativa deste estudo, a revisão do plano e a aprovação do Secretário Municipal de Planejamento e Gestão, como pede o "
            "art. 14, parágrafo único, do Decreto Municipal nº 1.316/2024."), {"trecho": "não consta do plano de contratações anual", "porque": "Nenhuma linha do plano desta secretaria serve para o objeto, o ano e o valor da compra. Se houver uma, confirme no pedido."}


# --- as partes que o programa escreve -----------------------------------------------------------------------------------------------------------------

def _valor(regras_da_ficha: Mapping[str, Mapping[str, Any]], chave: str, senao: str) -> str:
    return str((regras_da_ficha.get(chave) or {}).get("valor") or senao)


def clausulas(parte: str, compra: Mapping[str, Any], natureza: str, ficha: Mapping[str, Any]) -> list[str]:
    """O texto padrão da parte para o tipo da compra, com os prazos da ficha."""
    tipo, r, g = tipo_da_compra(compra, natureza), ficha["regras"], (ficha.get("decide") or {}).get("garantia") or {}
    qual = "vence" if g.get("vence") else "dura" if g.get("medida") else "sem"
    execucao = _execucao(compra, r["prazo"]["texto"], tipo)
    na_nota = {MATERIAL: "a ordem de fornecimento", SERVICO: "o período da execução", MAO_DE_OBRA: "o mês da execução", LOCACAO: "o mês do aluguel"}[tipo]
    com = {"provisorio": _valor(r, "provisorio", "5 dias úteis"), "definitivo": _valor(r, "definitivo", "10 dias úteis"), "troca": _valor(r, "troca", "5 dias úteis"), "pagamento": _valor(r, "pagamento", "30 dias corridos"),
           "indice": _valor(r, "reajuste", "IPCA"), "periodo": _periodo(compra, execucao), "na_nota": na_nota, "garantia": g.get("medida") or ""}
    ajusta = _na_diaria if tipo == LOCACAO and por_diaria(compra) else str
    return [ajusta(c["texto"].format(**com)) for c in _dados()["clausulas"] if c["parte"] == parte and tipo in c["tipos"] and c.get("quando", qual) == qual]


def _quem_cuida(r: Mapping[str, Mapping[str, Any]]) -> str:
    nomes = [r[p]["texto"] for p in ("gestor", "fiscal") if p in r]
    falta = [p for p in ("gestor", "fiscal") if p not in r]
    if falta:
        nomes.append(f"O {' e o '.join(falta)} do contrato {'são designados' if falta[1:] else 'é designado'} pela autoridade máxima da secretaria antes da assinatura do contrato (Decreto Municipal nº 847/2023, art. 8º).")
    return " ".join(nomes)


def _sancoes(tipo: str, r: Mapping[str, Mapping[str, Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    v = {k: _valor(r, f"multa_{k}", s) for k, s in (("atraso", "0,5%"), ("fora_da_especificacao", "5%"), ("outra_obrigacao", "3%"), ("extincao", "10%"))}
    quadro = {"titulo": "Multas", "cabeca": ["Falta", "Multa", "Sobre que valor", "Artigo do decreto"], "linhas": [
        ["Atraso sem justificativa na entrega ou na execução", f"{v['atraso']} por dia, até 30% do valor do contrato", "A parcela em atraso", "8º"],
        ["Entrega ou execução fora da especificação, ou com defeito oculto", v["fora_da_especificacao"], "A parcela inadimplida", "11"],
        [f"Descumprimento de outra obrigação, como {_CONDUTAS[tipo]}", v["outra_obrigacao"], "O contrato", "10"],
        ["Inexecução total do contrato", v["extincao"], "O contrato", "7º, § 1º"]]}
    return ["A empresa que cometer uma das infrações do art. 155 da Lei nº 14.133/2021, na licitação ou no contrato, responde às sanções do art. 156 da mesma lei, aplicadas na forma do Decreto Municipal nº 1.998/2026.",
            "As sanções são a advertência, para a inexecução parcial que não justifique pena mais grave, a multa, o impedimento de licitar e contratar com o Município de Contagem por até 3 anos e a declaração de "
            "inidoneidade, de 3 a 6 anos, para licitar ou contratar com qualquer ente público. A multa pode ser somada a qualquer uma das outras (arts. 4º, 6º, 16 e 19 do decreto).",
            "O quadro desta parte traz as multas. Nenhuma delas é menor que 0,5% nem maior que 30% do valor do contrato: quando a conta der menos que 0,5%, a multa é de 0,5% do valor do contrato (art. 156, § 3º, da Lei "
            "nº 14.133/2021 e art. 7º, § 1º, do decreto).",
            "O atraso que continua pode ser tratado como inexecução, com a extinção do contrato e a troca da multa de atraso pela de inexecução (art. 8º, parágrafo único, do decreto).",
            "A apuração é da Comissão Permanente de Processos Administrativos Sancionatórios (CPAS), da Secretaria-Geral, com 15 dias úteis para a defesa (arts. 20 e 31 do decreto e arts. 157 e 158 da Lei nº 14.133/2021). "
            "A sanção considera a gravidade da falta, o dano, os antecedentes e o porte da empresa (art. 5º do decreto).",
            "A multa é descontada do pagamento devido ou da garantia da contratação, quando houver, ou paga ao erário (art. 56 do decreto). Nenhuma sanção dispensa a reparação integral do dano."], [quadro]


def _de_onde_veio_o_valor(precos: Mapping[str, Any]) -> str:
    """A origem do valor do termo: quantos preços públicos e quantos orçamentos de empresa a pesquisa usou. Sem essa conta no resumo, a frase não sai."""
    itens = precos.get("itens") or []
    publicos, empresas = (sum(i.get(k) or 0 for i in itens) for k in ("publicos", "empresas"))
    usados = [f"{n} {um if n == 1 else varios}" for n, um, varios in ((publicos, "preço público", "preços públicos"), (empresas, "orçamento de empresa", "orçamentos de empresas")) if n]
    if not usados:
        return ""
    return f"O valor {'é' if len(itens) == 1 else 'de cada item é'} o do meio (mediana) entre os preços que a pesquisa usou: {' e '.join(usados)}. "


def parte_pronta(documento: str, chave: str, compra: Mapping[str, Any], natureza: str, ficha: Mapping[str, Any]) -> dict[str, Any] | None:
    """{"texto", "quadros", "avisos"} da parte que não precisa do modelo, ou None quando ela é do modelo."""
    tipo = tipo_da_compra(compra, natureza)
    if tipo == OBRA or chave not in DO_PROGRAMA.get(documento, ()):
        return None
    r, quadros, avisos = ficha["regras"], [], []

    def da(parte: str) -> list[str]:
        return clausulas(parte, compra, natureza, ficha)
    if chave == "orcamento":
        frase, aviso = dotacao(compra, natureza)
        na_requisicao = "é indicada na requisição desta compra, que acompanha o processo"
        textos = [frase or f"A dotação orçamentária {na_requisicao}. Ela depende da análise da Câmara de Coordenação Orçamentária e Administração Financeira (CCOAF) e da reserva do valor, que vêm depois das "
                  "assinaturas (Decreto Municipal nº 361/2021, art. 2º)."]
        avisos = [aviso] if aviso else [] if frase else [{"trecho": na_requisicao, "porque": "Nenhuma dotação deste tipo de gasto foi achada para a secretaria. Se você souber qual é, escreva no pedido."}]
    elif chave == "alinhamento_ao_plano_anual":
        frase, aviso = plano(compra)
        textos, avisos = [frase], [aviso] if aviso else []
    elif chave == "gestao_e_fiscalizacao":
        textos = [_quem_cuida(r), *da("fiscalizacao")]
    elif chave == "garantia_do_objeto":
        textos = da("garantia")
    elif chave == "medicao_e_pagamento":
        textos = [*da("medicao"), *da("pagamento"), *da("reajuste")]
    elif chave == "sancoes":
        textos, quadros = _sancoes(tipo, r)
    elif chave == "valor_estimado":
        total = (compra.get("precos") or {}).get("total")
        textos = [(f"O valor estimado da contratação é de {regras_do_edital.reais(float(total))}, " if total else "O valor estimado da contratação é ") + "formado pela pesquisa de preços do art. 23 da Lei nº 14.133/2021. "
                  + _de_onde_veio_o_valor(compra.get("precos") or {}) +
                  "Os preços unitários, a memória de cálculo, os parâmetros e os documentos que dão suporte ao valor estão na pesquisa, que acompanha este termo."]
    else:           # as condições gerais do modelo da Saúde, que não tem parte de pagamento
        textos = ["DO PRAZO DE VIGÊNCIA", f"{r['vigencia']['texto']} {r['prorrogacao']['texto']}", "DA MEDIÇÃO E DO PAGAMENTO", *da("medicao"), *da("pagamento"), *da("reajuste"), "DAS VEDAÇÕES",
                  "É vedado à contratada contratar servidor do quadro do contratante durante a vigência do contrato e divulgar o objeto deste termo sem autorização do contratante."]
    return {"texto": "\n\n".join(t for t in textos if t), "quadros": quadros, "avisos": avisos}


def frases(documento: str, chave: str, compra: Mapping[str, Any], natureza: str, regras_da_ficha: Mapping[str, Mapping[str, Any]], fixas: list[str]) -> list[str]:
    """As frases fixas da parte que o modelo escreve em volta: as da prefeitura que servem ao tipo, mais as do recebimento e as da micro empresa."""
    tipo = tipo_da_compra(compra, natureza)
    if tipo == OBRA:
        return fixas
    if chave in DO_PROGRAMA.get(documento, ()):
        return []
    saem = [x for f in fixas if (x := frase_do_tipo(f, tipo))]
    if documento == "termo_de_referencia" and chave in ("execucao", "local_e_condicoes_de_entrega"):
        saem += clausulas("recebimento", compra, natureza, {"regras": regras_da_ficha})
    if documento == "termo_de_referencia" and chave == "selecao_do_fornecedor":
        saem.append(regras_da_ficha["participacao"]["texto"])
    return saem


def frase_do_tipo(frase: str, tipo: str) -> str | None:
    """A frase fixa da prefeitura sem os erros de sempre, ou None quando ela é de outro tipo de compra."""
    frase = frase.replace("14.1333", "14.133")
    frase = re.sub(r"instrumento particular, com firma reconhecida em cartório ou por meio de", "instrumento particular assinado, ou por", frase)
    frase = re.sub(r"(inciso VIII do caput do art\. 20)(?! do Decreto)", r"\1 do Decreto Municipal nº 847/2023", frase)
    if tipo != MATERIAL:
        s = simples(frase)
        if re.search(r"fabricante e procedencia|identifique o produto|o produto ofertado pelo fornecedor|modelo ofertado", s):
            return None
        frase = re.sub(r"nota fiscal dos produtos do objeto", "nota fiscal do objeto", frase)
        frase = re.sub(r"\bo produto do objeto\b", "a parte do objeto", re.sub(r"efetivamente entregues", "efetivamente executado", frase))
        frase = frase.replace("quaisquer outras que incidirem sobre o fornecimento", "quaisquer outras que incidirem sobre o serviço").replace("local de entrega", "local da execução")
    return frase


# --- quem assina e quem responde ----------------------------------------------------------------------------------------------------------------------

def fecho(chaves: list[str]) -> list[tuple[str, str]]:
    """As partes de assinatura que faltam no termo. O formulário do Decreto 361/2021 termina com quem elaborou e o de acordo do ordenador de despesa."""
    return [(c, t) for c, t in (("responsavel_pela_elaboracao", "RESPONSÁVEL PELA ELABORAÇÃO"), ("aprovacao_do_ordenador", "DE ACORDO DO ORDENADOR DE DESPESA")) if c not in chaves]


def lugar_de_assinar(quem: str = "") -> str:
    """As linhas de quem assina. A pessoa da conta já vem com o nome, e o resto se preenche no dia."""
    return "\n\n".join([quem or "Nome: ____________________\nCargo: ____________________\nMatrícula: ____________________", "Assinatura: ____________________", "Contagem/MG, ____/____/________"])


_DO_CONTRATANTE = re.compile(r"\b(?:acompanh|confer|fiscaliz|mult|aplic|recus|rejeit|pes[ae]|notific|exig|design|pesquis|planej|public|capacit|prev|reserv|revis|vistori|med|glos|descont|pag|verific|test|guard|armazen|cobr|inspecion|"
                             r"dimension|consult|registr|avali|defin|estabelec|fix|incluir|solicit|orient|monitor|control)\w*")
_DA_CONTRATADA = re.compile(r"\b(?:entreg|substitu|troc|rep[oô]|transport|embal|mant|trein|instal|consert|repar|apresent|fornec|garant|refaz|refa[cz]|assegur|disponibiliz|execut|contratar seguro|recolh|higieniz|calibr)\w*")


def quem_responde(medida: str) -> str:
    """O dono da medida é quem faz a primeira ação dela. Conferir, recusar, pesar e multar são sempre do Município."""
    s = simples(medida)
    dele, dela = _DO_CONTRATANTE.search(s), _DA_CONTRATADA.search(s)
    if dele and (not dela or dele.start() <= dela.start()):
        return "Contratante"
    return "Contratada" if dela else "Contratante"


def acertar_o_mapa(quadros: list[dict[str, Any]]) -> None:
    """Troca a coluna Quem responde do mapa de riscos pelo dono da medida."""
    for q in quadros:
        nomes = [simples(str(c)) for c in q.get("cabeca") or []]
        if "medida" in nomes and "quem responde" in nomes:
            m, d = nomes.index("medida"), nomes.index("quem responde")
            for linha in q["linhas"]:
                if len(linha) > max(m, d) and str(linha[m]).strip():
                    linha[d] = quem_responde(str(linha[m]))
