"""A compra que segue sem um estudo técnico novo, e a justificativa que fica no lugar dele (31/12/2026).

Para que serve: o Decreto Municipal 832/2023 (artigo 4º) deixa a compra seguir sem estudo novo em três casos que o sistema reconhece.
1- A dispensa por valor e o fornecedor único (§ 1º, I), e a que tem um estudo anterior que atende integralmente à necessidade (§ 1º, III): quem aprova o estudo aprova a justificativa na própria etapa
   do estudo, antes dos preços e do termo de referência. O sistema prepara o texto, e quem afirma é a pessoa que aprova.
2- A emergência (§ 2º, IV): o estudo é dispensável, e o decreto não pede justificativa aprovada (o § 1º, I, tira esse caso). A compra passa direto aos preços, assim que o motivo do pedido está confirmado, e o texto vai na requisição.
O estudo anterior é apontado por programa, sem IA (`mesmo_item`): só o da mesma secretaria e do mesmo item, com a quantidade antiga ao lado da nova. Se ele atende, quem diz é a pessoa que aprova.
Entrada: a compra completa, com o modelo, a forma e o que está em campo_da_compra.
Processamento: `que_caminho` diz se a etapa do estudo espera um estudo, a aprovação da justificativa ou uma frase da secretaria. A justificativa que só repete a norma, ou que serviria para qualquer
compra, não vale (artigo 10): sem um dado desta compra que explique a dispensa do estudo, a secretaria escreve o porquê. O texto aprovado fica gravado no andamento, e é ele que vale depois.
Saída: o caminho, o texto que sai na página do estudo, na requisição e no PDF, e o endereço do estudo de antes no portal nacional.
Este arquivo não abre banco, porque a tela, que não tem acesso a ele, também o usa. Quem grava é contato/compra_em_andamento.py. Como se prova: tests/test_forma_da_compra.py e
tests/test_estudo_da_compra_repetida.py."""
from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from typing import Any

from contato import forma_da_compra, frases_das_intencoes, obra

ETAPA, CAMPO, CAMINHO, POR_QUE = "estudo-tecnico", "estudo_de_antes", "caminho_do_estudo", "porque_sem_estudo"       # onde e com que nome moram em campo_da_compra
CAMPOS = (CAMPO, CAMINHO)
# o caminho da etapa do estudo. APROVAR: a justificativa está com quem aprova. JUSTIFICAR: falta a frase da secretaria. DEVOLVIDA: quem aprova não aceitou. SEGUIR: a emergência, que só passa por esta etapa e espera nela enquanto o motivo do pedido não foi confirmado.
# TROCAR: o total passou do limite da dispensa, e a compra espera a pessoa trocar a forma (Decisão 418)
ESCREVER, APROVAR, JUSTIFICAR, DEVOLVIDA, SEGUIR, TROCAR = "escrever", "aprovar", "justificar", "devolvida", "seguir", "confirmar"
TITULO = "Esta compra segue com o estudo técnico de uma compra anterior."
SEM_NENHUM = "Esta compra segue sem estudo técnico."
TAMANHO_DO_PORQUE = (20, 600)
FALTA_O_PORQUE = "Escreva, em uma frase ou duas, por que esta compra não precisa de um estudo técnico."
FALTA_O_MOTIVO = "A secretaria ainda não confirmou o motivo do pedido. Depois disso a justificativa pode ser aprovada."
CHAVE = re.compile(r"(\d{14})-1-0*(\d+)/(\d{4})")
_QUANTIDADES = re.compile(r"(?im)^[\W\d]*ESTIMATIVAS?\s+D[AE]S?\s+QUANTIDADES?[^\n]*$")          # o título que os estudos de Contagem usam (Decreto 832/2023, artigo 6º, IV, e o guia do anexo)
_OUTRO_TITULO = re.compile(r"(?m)^\s*\d{1,2}\s*[.\-—–]*\s+[A-ZÀ-Ü]{4,}[A-ZÀ-Ü ,/]*$")
CABEM_DA_QUANTIDADE = 500
ATE_O_ESTUDO = ("pedido", "estudo-tecnico")                                           # as etapas do banco
ATE_O_TERMO = (*ATE_O_ESTUDO, "pesquisa-de-precos", "termo-de-referencia", "conferencia")


def chave(compra: Mapping[str, Any]) -> str:
    """A compra de que o estudo é aproveitado, ou vazio na compra que escreve o dela."""
    return str((compra.get("sem_estudo") or {}).get(CAMPO) or "")


def _na_etapa(compra: Mapping[str, Any]) -> bool:
    return compra.get("modelo") is not None and compra["processo"].get("etapa", "pedido") in ATE_O_ESTUDO


def caminho(compra: Mapping[str, Any]) -> str:
    """O que a etapa do estudo espera agora. Fora dela, na compra de antes desta mudança e na obra, que espera a engenharia e não uma justificativa, é ESCREVER."""
    if obra.espera_a_engenharia(compra):
        return ESCREVER
    return str((compra.get("sem_estudo") or {}).get(CAMINHO) or ESCREVER) if _na_etapa(compra) else ESCREVER


def _resposta(compra: Mapping[str, Any]) -> Mapping[str, Any]:
    return next((a for a in reversed(compra.get("andamentos") or []) if a["etapa"] == ETAPA), {})


def aprovado(compra: Mapping[str, Any]) -> bool:
    """Um estudo escrito para esta compra foi aprovado, mesmo que ela tenha voltado depois."""
    return _resposta(compra).get("acao") == "aprovou" and not _resposta(compra).get("justificativa")


def _com_a_aprovacao(compra: Mapping[str, Any]) -> bool:
    return not _na_etapa(compra) and _resposta(compra).get("acao") == "aprovou" and bool(_resposta(compra).get("justificativa"))


def tem_estudo(compra: Mapping[str, Any]) -> bool:
    """Há um estudo que serve a qualquer forma da compra: o dela, ou o anterior que quem aprova confirmou."""
    return aprovado(compra) or bool(chave(compra)) and _com_a_aprovacao(compra)


def dispensavel(compra: Mapping[str, Any]) -> bool:
    """A emergência sem estudo nenhum, já depois da etapa dele: ninguém aprova a justificativa, porque o decreto não pede."""
    return compra.get("modelo") is not None and not _na_etapa(compra) and forma_da_compra.gravada(compra) == forma_da_compra.EMERGENCIA and not tem_estudo(compra)


def sem_estudo_novo(compra: Mapping[str, Any]) -> bool:
    """A compra passou da etapa do estudo com a justificativa no lugar dele, e não com um estudo dela."""
    return _com_a_aprovacao(compra) or dispensavel(compra)


def no_lugar_do_estudo(compra: Mapping[str, Any]) -> bool:
    """A página do estudo mostra a justificativa. O estudo que alguém já tinha escrito fica guardado, e volta se a compra passar a precisar dele."""
    return sem_estudo_novo(compra) or caminho(compra) not in (ESCREVER, *([TROCAR] if aprovado(compra) else []))


def _codigos(compra: Mapping[str, Any]) -> list[str]:
    itens = compra.get("itens") or []
    return [str(i["codigo"]) for i in itens] if itens and all(i.get("codigo") for i in itens) else []


def porque_da_pessoa(compra: Mapping[str, Any]) -> str:
    return str((compra.get("campos") or {}).get(ETAPA, {}).get(POR_QUE) or "").strip()


def da_emergencia(compra: Mapping[str, Any]) -> tuple[str, str]:
    """Os dois parágrafos que dizem por que a emergência não tem estudo."""
    return _por_que(compra, forma_da_compra.EMERGENCIA), forma_da_compra.SEM_ESTUDO[forma_da_compra.EMERGENCIA]


def _por_que(compra: Mapping[str, Any], de: str = "") -> str:
    """Por que esta compra dispensa o estudo, com os dados dela. Vazio quando o sistema não tem um dado que explique, e aí quem explica é a secretaria."""
    forma, dela = de or forma_da_compra.da_compra(compra)["forma"], "" if compra.get("porque_de_antes") else porque_da_pessoa(compra)          # a de antes da troca do item espera ser conferida
    if forma == forma_da_compra.UNICO:
        fatos = ["O estudo serve para comparar soluções, e aqui não há outra para comparar."]
    elif forma == forma_da_compra.EMERGENCIA:
        fatos = ["O estudo levaria um tempo que esta emergência não dá."]
    else:
        codigos, m, fatos = _codigos(compra), compra.get("modelo") or {}, []
        if codigos:
            fatos.append(f"O item já está descrito no Catálogo Federal, com o código {codigos[0]}." if len(codigos) == 1 else f"Os {len(codigos)} itens já estão descritos no Catálogo Federal, cada um com o seu código.")
        if m.get("chave_compra") and m.get("objeto"):
            fatos.append(f'A compra parecida “{m["objeto"].strip().rstrip(".")}”{", de " + m["orgao"] if m.get("orgao") else ""}, já foi publicada e serve de modelo.')
        if fatos:
            fatos.insert(0, "O estudo serve para comparar soluções, e aqui a solução já está definida.")
    return " ".join([*fatos, *([dela if dela[-1] in ".!?" else f"{dela}."] if dela else [])])


def que_caminho(compra: Mapping[str, Any]) -> str:
    if obra.espera_a_engenharia(compra):
        return ESCREVER
    if forma_da_compra.gravada(compra) == forma_da_compra.EMERGENCIA:
        return SEGUIR
    if not (compra.get("forma") or {}).get("escolha"):          # a pessoa confirma a forma antes, e nada vai sozinho para quem aprova (Ramon, 02/01/2027, às 09:01:17)
        return ESCREVER
    if chave(compra):
        return APROVAR
    if not forma_da_compra.pula_o_estudo(forma_da_compra.da_compra(compra)["forma"]):
        return ESCREVER
    return APROVAR if _por_que(compra) and not compra.get("porque_de_antes") else JUSTIFICAR          # a frase de antes da troca do item volta para a pessoa conferir


def titulo(compra: Mapping[str, Any]) -> str:
    return TITULO if chave(compra) and not dispensavel(compra) else SEM_NENHUM


def no_portal(compra: Mapping[str, Any]) -> str:
    partes = None if dispensavel(compra) else CHAVE.fullmatch(chave(compra))
    return f"https://pncp.gov.br/app/editais/{partes[1]}/{partes[3]}/{partes[2]}" if partes else ""


# o que faz de uma compra outra coisa, mesmo com o nome do item no meio: "manutenção de cadeira de rodas" não é a compra da cadeira
_OUTRA_COISA = re.compile(r"\b(manutenc|consert|repar|reform|locac|alug|curs|treinament|capacitac|instalac|peca|acessori|suport|transport|seguro)")
_LIGACAO = frozenset("a o as os de da do das dos e em para com por um uma ao na no nas nos ou tipo cor marca modelo".split())


def _palavras(texto: Any) -> set[str]:
    """As palavras do nome, sem acento e sem o plural. Número e medida contam: a cadeira de 120 kg não é a de 200."""
    ditas = re.findall(r"[a-z]+|\d+(?:[.,]\d+)*", forma_da_compra.simples(texto))
    return {_singular(p) for p in ditas if p not in _LIGACAO}


def _singular(p: str) -> str:
    for fim, um in (("oes", "ao"), ("aes", "ao"), ("ais", "al"), ("eis", "el"), ("ois", "ol"), ("ns", "m"), ("res", "r"), ("zes", "z")):
        if len(p) > len(fim) + 2 and p.endswith(fim):
            return p[:-len(fim)] + um
    return p[:-1] if len(p) > 3 and p.endswith("s") and not p.endswith("ss") else p


def mesmo_item(itens: Sequence[Mapping[str, Any]], objeto: Any) -> bool:
    """Cada item do pedido está, com todas as palavras do nome dele, no objeto da compra anterior. É conta de programa, sem IA. Na dúvida a resposta é não, e a compra escreve o estudo dela."""
    dela, limpo = _palavras(objeto), forma_da_compra.simples(objeto)
    if not itens or not dela:
        return False
    outra = set(_OUTRA_COISA.findall(limpo))
    return all((nome := _palavras(i.get("texto"))) and nome <= dela and outra <= set(_OUTRA_COISA.findall(forma_da_compra.simples(i.get("texto")))) for i in itens)


def quantidades_do_texto(texto: str) -> str:
    """O que o estudo anterior diz da quantidade, em até CABEM_DA_QUANTIDADE letras. Vazio quando a parte não foi achada: a pessoa vê no arquivo."""
    achou = _QUANTIDADES.search(texto or "")
    if not achou:
        return ""
    resto = texto[achou.end():]
    fim = _OUTRO_TITULO.search(resto)
    dito = " ".join((resto[:fim.start()] if fim else resto[:4 * CABEM_DA_QUANTIDADE]).split())
    return dito if len(dito) <= CABEM_DA_QUANTIDADE else dito[:CABEM_DA_QUANTIDADE].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"


def conta_da_quantidade(compra: Mapping[str, Any]) -> str:
    """A quantidade deste pedido ao lado da que está no estudo anterior. O sistema não diz se ela serve."""
    pede, antes = forma_da_compra.itens_ditos(compra.get("itens") or []), (compra.get("estudo_anterior") or {}).get("quantidades")
    return f"Este pedido é de {pede}. " + (f"O estudo anterior diz da quantidade: “{antes}”" if antes else "O sistema não achou a quantidade no estudo anterior, e ela está no arquivo dele.")


def motivo_confirmado(compra: Mapping[str, Any]) -> bool:
    motivo = (compra.get("pedido") or {}).get("motivo") or {}
    return bool(str(motivo.get("motivo") or "").strip() and motivo.get("confirmado"))


def _do_de_antes(compra: Mapping[str, Any]) -> str:
    """O que a pessoa que aprova confirma. Antes do clique dela é só um texto a confirmar."""
    de_antes, m = chave(compra), compra.get("modelo") or {}
    qual = f'“{m["objeto"].strip().rstrip(".")}”, ' if m.get("chave_compra") == de_antes and m.get("objeto") else ""
    motivo = str(((compra.get("pedido") or {}).get("motivo") or {}).get("motivo") or "").strip().rstrip(".")
    consulta = frases_das_intencoes.na_justificativa(compra.get("intencoes"))
    return (f"O estudo técnico preliminar da compra {qual}publicada no portal nacional com o número {de_antes}, atende integralmente à necessidade deste pedido.\n\n"
            f"{f'O motivo do pedido: {motivo}. ' if motivo else ''}{conta_da_quantidade(compra)}\n\n"
            "O estudo é da mesma secretaria e do mesmo item. Quem aprova confirma que ele atende, depois de ver o estudo e a conta da quantidade (Decreto Municipal 832/2023, artigo 4º, § 1º, III)."
            + (f"\n\n{consulta}" if consulta else ""))


def justificativa(compra: Mapping[str, Any]) -> str:
    """Por que a compra segue sem um estudo novo. Vazio quando ela tem ou espera o dela. Depois da aprovação, vale o texto que foi aprovado."""
    da_emergencia = dispensavel(compra)
    if not da_emergencia and sem_estudo_novo(compra):
        return str(_resposta(compra)["justificativa"])
    if not da_emergencia and caminho(compra) == ESCREVER:
        return ""
    if chave(compra) and not da_emergencia:
        return _do_de_antes(compra)
    forma = forma_da_compra.da_compra(compra)["forma"]
    if not forma_da_compra.pula_o_estudo(forma):
        return ""
    return "\n\n".join(x for x in (forma_da_compra.o_que_pede(compra).strip(), _por_que(compra) or "[FALTA: por que esta compra não precisa de estudo técnico]", forma_da_compra.razao(compra, com_valor=False), forma_da_compra.SEM_ESTUDO[forma],
                                   frases_das_intencoes.na_justificativa(compra.get("intencoes"))) if x)


def sem_o_motivo(compra: Mapping[str, Any], texto: str) -> str:
    """O texto sem a frase do motivo do pedido, que a requisição já diz no parágrafo de cima. O motivo que mudou depois da aprovação é outro, e fica."""
    motivo = str(((compra.get("pedido") or {}).get("motivo") or {}).get("motivo") or "").strip().rstrip(".")
    return texto.replace(f"O motivo do pedido: {motivo}.", "") if motivo else texto


def na_requisicao(compra: Mapping[str, Any]) -> str:
    """A justificativa aprovada, sem o motivo do pedido e sem a parte de por que não há licitação: a requisição já diz o motivo, e leva a que foi aprovada depois, com o termo de referência, que já tem o valor fechado."""
    repetida = forma_da_compra.razao(compra, com_valor=False)
    return "\n\n".join(p.strip() for p in sem_o_motivo(compra, justificativa(compra)).split("\n\n") if p.strip() and (not repetida or p != repetida))


def sem_licitacao(compra: Mapping[str, Any]) -> str:
    """Por que a compra vai sem licitação. É aprovado com o termo de referência, e depois disso vale o texto que foi aprovado. Vazio na licitação, diga o que disser um termo aprovado com outra forma."""
    if not (agora := forma_da_compra.razao(compra)):
        return ""
    if compra["processo"].get("etapa", "pedido") not in ATE_O_TERMO:
        ultimo = next((a for a in reversed(compra.get("andamentos") or []) if a["etapa"] == "termo-de-referencia" and a["acao"] == "aprovou"), None)
        if ultimo and ultimo.get("justificativa"):
            return str(ultimo["justificativa"])
    return agora


def vista(compra: Mapping[str, Any]) -> str:
    """O resumo do texto que a pessoa tinha na tela quando aprovou. Se um dado da compra mudou depois, a aprovação não vale para o texto novo."""
    return hashlib.sha256(justificativa(compra).encode("utf-8")).hexdigest()[:20]
