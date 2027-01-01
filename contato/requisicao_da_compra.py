"""A requisição de compra, montada por regra com o que a compra já tem, sem modelo de linguagem (27/12/2026).

Para que serve: a requisição é o pedido formal da secretaria ao setor de compras. Quando o termo de referência é aprovado, ela já nasce pronta, e a pessoa só confere, copia no Sigma
(o sistema da prefeitura) e envia.
Entrada: o processo, os itens, os preços fechados, o responsável e o prazo, o estudo técnico e o termo de referência aprovados.
Processamento: `partes` escreve cada parte por regra. O motivo é copiado do estudo técnico, ou do pedido quando a compra aproveita o estudo de antes, e a dotação sai do pedido ou do termo de referência. O que ninguém informou fica marcado no
texto como [FALTA: o que é], e não segura o envio.
Saída: as partes prontas, que contato/requisicao_no_banco.py grava. `texto_corrido` é o que o botão de copiar leva.
Este arquivo não abre banco, porque a tela, que não tem acesso a ele, também o usa.
Regras: decreto municipal 361/2021 (o que vai junto e a ida à CCOAF) e decreto municipal 973/2023, artigo 12, VII. As exigências vêm de contato/dados, pela chave.
"""
from __future__ import annotations

import functools
import json
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from contato import estudo_dispensado, etapas_da_compra, forma_da_compra, obra, previsao_de_recursos, regras_do_edital

NOME = "Montada pelo sistema"
ORDEM_DOS_CAMPOS = ("requisicao", "pedido", *(e for e, _ in etapas_da_compra.ETAPAS if e not in ("requisicao", "pedido")))      # de quem é o nome e o dia que valem primeiro
TAMANHO_DO_MOTIVO = 1500                 # letras copiadas do estudo técnico, sempre em parágrafos inteiros
# o código de uma dotação tem pelo menos seis números separados por ponto: unidade, função, subfunção, programa, projeto ou atividade, elemento e fonte
DOTACAO = re.compile(r"\b\d{1,4}(?:\.\d{1,8}){5,}(?:\s*[-–/]\s*(?:fonte\s*:?\s*)?\d[\d.]*\d)*", re.IGNORECASE)
DE_PASSAGEM = re.compile(r"passage(?:m|ns)\s+aerea")
EXIGENCIAS = {                           # a parte: as chaves das exigências que ela cumpre (contato/dados/exigencias_da_lei_e_dos_decretos.jsonl)
    "pedido": ("decreto-361-2021-art-3-caput-requisicao", "decreto-361-2021-art-1-par2-requisicao"),
    "dinheiro": ("decreto-973-2023-art-12-vii-requisicao",),
    "previsao": ("decreto-361-2021-art-2-caput-previsao-requisicao",),
    "junto": ("decreto-361-2021-art-2-caput-mapa-requisicao", "decreto-361-2021-art-2-caput-termo-requisicao",
              "decreto-361-2021-art-2-caput-checklist-requisicao", "decreto-361-2021-art-2-paru-requisicao"),
    "passagens": ("decreto-2056-2026-art-2-i-requisicao", "decreto-2056-2026-art-2-ii-requisicao", "decreto-2056-2026-art-2-par2-requisicao", "decreto-2056-2026-art-2-par3-requisicao")}


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


@functools.cache
def _exigencias(grupo: str) -> tuple[dict[str, str], ...]:
    linhas = (Path(__file__).parent / "dados" / "exigencias_da_lei_e_dos_decretos.jsonl").read_text(encoding="utf-8").splitlines()
    todas = {e["chave"]: e for e in map(json.loads, filter(str.strip, linhas)) if e["chave"] in EXIGENCIAS[grupo]}
    return tuple({"id": c, "texto": todas[c]["exigencia"], "fonte": f'Decreto {todas[c]["numero"]}/{todas[c]["ano"]}, artigo {todas[c]["artigo"]}'} for c in EXIGENCIAS[grupo])


def _quantidade(valor: Any) -> str:
    inteiro, _, resto = f"{Decimal(str(valor)).normalize():f}".partition(".")
    return f"{int(inteiro):,}".replace(",", ".") + (f",{resto}" if resto else "")


def _dito(valor: Any) -> str:
    """Um dado do pedido que pode vir como texto, como lista ou com o nome de cada pedaço."""
    if isinstance(valor, Mapping):
        return ", ".join(x for x in map(_dito, valor.values()) if x)
    if isinstance(valor, Sequence) and not isinstance(valor, str):
        return "\n".join(x for x in map(_dito, valor) if x)
    return str(valor).strip() if valor not in (None, "") else ""


def _do_pedido(compra: Mapping[str, Any], campo: str) -> str:
    """O texto de um dado que o Novo pedido sugeriu, com o aviso quando ninguém confirmou ainda."""
    valor = (compra.get("pedido") or {}).get(campo)
    if not isinstance(valor, Mapping) or not valor.get("texto"):
        return _dito(valor)
    confirmar = {"entrega": "confirmar a entrega", "linha_do_plano": "confirmar a linha do plano anual", "dotacao": "confirmar a dotação"}[campo]
    return str(valor["texto"]).strip() + ("" if valor.get("confirmado") else f" [FALTA: {confirmar}]")


def _codigos_da_dotacao(partes_: Sequence[Mapping[str, Any]]) -> list[str]:
    return list(dict.fromkeys(m.group(0).strip() for p in partes_ for m in DOTACAO.finditer(p["texto"] or "")))


def _responsavel(compra: Mapping[str, Any]) -> str:
    """O nome que uma pessoa escreveu na página da compra ou, sem ele, quem abriu a compra pela secretaria. O nome que a aprovação de outro documento gravou não conta: ele é de quem
    enviou aquele documento, e na compra aberta pelo setor de compras esconderia que falta o responsável da secretaria."""
    campos, pela_aprovacao = compra["campos"], compra.get("nome_pela_aprovacao", ())
    nome = next((campos[e]["responsavel"] for e in ORDEM_DOS_CAMPOS if e not in pela_aprovacao and campos.get(e, {}).get("responsavel")), "")
    return nome or ("" if compra["processo"]["aberta_pelo_central"] else compra["processo"].get("aberta_por") or "")


def _o_motivo(estudo: Sequence[Mapping[str, Any]]) -> str:
    """Os primeiros parágrafos da parte do estudo técnico que diz por que comprar."""
    escritas = [p for p in estudo if (p["texto"] or "").strip()]
    nomes = {p["ordem"]: _sem_acento(f'{p["chave"]} {p["titulo"]}') for p in escritas}
    parte = next((p for palavra in ("necessidade", "justificativa", "por que comprar", "motivo") for p in escritas if palavra in nomes[p["ordem"]]), escritas[0] if escritas else None)
    if parte is None:
        return "[FALTA: o motivo da compra]"
    paragrafos, cabem, tamanho = re.split(r"\n\s*\n", parte["texto"].strip()), [], 0
    for p in paragrafos:
        if cabem and tamanho + len(p) > TAMANHO_DO_MOTIVO:
            break
        cabem.append(p)
        tamanho += len(p)
    resto = f'O texto inteiro está na parte {parte["ordem"]} do estudo técnico.' if len(cabem) < len(paragrafos) else f'Este texto é da parte {parte["ordem"]} do estudo técnico.'
    return "\n\n".join([*cabem, resto])


DO_ESTUDO, DO_TERMO = " A justificativa foi aprovada antes do termo de referência.", " Este motivo foi aprovado junto com o termo de referência."          # o fim de cada parágrafo que diz a forma


def _da_forma(compra: Mapping[str, Any]) -> list[str]:
    """Os parágrafos que dizem por que não há um estudo novo e por que não há licitação."""
    aprovada = "" if estudo_dispensado.dispensavel(compra) else DO_ESTUDO          # na emergência ninguém aprova: o decreto não pede
    sem_estudo = f"{estudo_dispensado.na_requisicao(compra)}{aprovada}" if estudo_dispensado.sem_estudo_novo(compra) else ""
    sem_licitacao = estudo_dispensado.sem_licitacao(compra)
    return [p for p in (*sem_estudo.split("\n\n"), f"{sem_licitacao}{DO_TERMO}" if sem_licitacao else "") if p]


def com_a_forma_de_agora(compra: Mapping[str, Any], da_pessoa: str) -> str | None:
    """O motivo que a pessoa corrigiu, com o que ele diz da forma da compra trocado pelo de agora. O resto fica como ela escreveu. None quando a forma é a do termo aprovado antes, e nada muda."""
    aprovados = [str(a.get("justificativa") or "") for a in compra["andamentos"] if a["etapa"] == "termo-de-referencia" and a["acao"] == "aprovou"]
    if len(aprovados) < 2 or aprovados[-1] == aprovados[-2]:
        return None
    agora = _da_forma(compra)
    velhos = {p + fim for a in compra["andamentos"] if a["etapa"] in ("estudo-tecnico", "termo-de-referencia") for p in str(a.get("justificativa") or "").split("\n\n") if p for fim in ("", DO_ESTUDO, DO_TERMO)}
    velhos |= set(estudo_dispensado.da_emergencia(compra))          # o texto da emergência não fica em nenhuma aprovação, porque ninguém o aprova
    ficam = [p for p in re.split(r"\n\s*\n", da_pessoa.strip()) if p in agora or p not in velhos]
    return "\n\n".join([*ficam, *(p for p in agora if p not in ficam)])


def _por_que_comprar(compra: Mapping[str, Any], estudo: Sequence[Mapping[str, Any]]) -> str:
    """Sem estudo novo, o motivo é o que a secretaria confirmou no pedido, e a justificativa aprovada na etapa do estudo vai junto. Sem licitação, vai o motivo aprovado com o termo de referência."""
    if not estudo_dispensado.sem_estudo_novo(compra):
        dito = _o_motivo(estudo)
    else:
        motivo = (compra.get("pedido") or {}).get("motivo") or {}
        dito = (str(motivo.get("motivo") or "").strip() + ("" if motivo.get("confirmado") else " [FALTA: confirmar o motivo da compra]")).strip()
    return "\n\n".join([dito, *_da_forma(compra)])


def _a_dotacao(compra: Mapping[str, Any], termo: Sequence[Mapping[str, Any]], estudo: Sequence[Mapping[str, Any]]) -> str:
    """A sugestão, e de onde ela saiu. Quem confirma é a CCOAF."""
    antes_de = "a compra seguir" if forma_da_compra.sem_disputa(forma_da_compra.gravada(compra)) else "o edital começar"
    confirma = f"A CCOAF, {etapas_da_compra.QUEM_E_A_CCOAF}, confirma a dotação antes de {antes_de}."
    if do_pedido := _do_pedido(compra, "dotacao"):
        return f"Dotação sugerida, que está no pedido:\n\n{do_pedido}\n\n{confirma}"
    for nome, partes_ in (("termo de referência", termo), ("estudo técnico", estudo)):
        achadas = _codigos_da_dotacao(partes_)
        if achadas:
            varias = len(achadas) > 1
            return f'{"Dotações sugeridas, que estão" if varias else "Dotação sugerida, que está"} no {nome}:\n\n' + "\n".join(f"- {d}" for d in achadas[:10]) + f"\n\n{confirma}"
    return f"Dotação: [FALTA: a dotação orçamentária].\n\n{confirma}"


def _responsavel_e_prazo(compra: Mapping[str, Any]) -> str:
    """O nome e o dia que estão na página da compra: primeiro os da requisição, depois os do pedido e os das outras etapas."""
    campos, nome = compra["campos"], _responsavel(compra)
    prazo = next((campos[e]["prazo"] for e in ORDEM_DOS_CAMPOS if campos.get(e, {}).get("prazo")), "")
    dia = "/".join(reversed(prazo.split("-"))) if prazo else "[FALTA: o prazo da compra]"
    entrega = _do_pedido(compra, "entrega")
    return f'Responsável: {nome or "[FALTA: o responsável na secretaria]"}.\n\nPrazo: {dia}.' + (f"\n\nEntrega: {entrega}" if entrega else "")


def partes(compra: Mapping[str, Any], estudo: Sequence[Mapping[str, Any]], termo: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """As partes da requisição, na ordem. Entra a compra completa (compra_em_andamento.completar) e as partes dos dois documentos aprovados."""
    p, itens, precos = compra["processo"], compra["itens"], compra["precos"] or {}
    por_item, dinheiro = {i["item_id"]: i for i in precos.get("itens", [])}, lambda v: regras_do_edital.reais(float(v))
    linhas, sem_preco = [], []
    for n, i in enumerate(itens, 1):
        preco = por_item.get(i["id"]) or {}
        tem = preco.get("unitario") is not None and preco.get("total") is not None
        if not tem:
            sem_preco.append(n)
        linhas.append([str(n), i["texto"], str(i["codigo"] or "Sem código"), _quantidade(i["quantidade"]), i["unidade"] or "", dinheiro(preco["unitario"]) if tem else "", dinheiro(preco["total"]) if tem else ""])
    total, da_planilha = obra.total(compra), obra.valor(compra) if obra.e_de_engenharia(compra) else None
    valor = f"Valor total estimado: {regras_do_edital.reais_por_extenso(float(total)) if total is not None else '[FALTA: o valor estimado da compra, que vem da pesquisa de preços]'}."
    if da_planilha is not None:          # a planilha traz um valor só, e a pesquisa de preços não vale para a obra
        valor += " Ele vem da planilha da engenharia."
        linhas = [l[:5] for l in linhas]
    elif total is not None:
        valor += " Ele vem da pesquisa de preços desta compra."
        if sem_preco:
            valor += f' {"O item" if len(sem_preco) == 1 else "Os itens"} {", ".join(map(str, sem_preco))} ainda {"está" if len(sem_preco) == 1 else "estão"} sem preço: [FALTA: o preço que falta].'
    sei, linha_do_plano = compra["campos"].get("pedido", {}).get("processo_no_sei"), _do_pedido(compra, "linha_do_plano")
    pedido = [f'Quem pede: {p["secretaria"]}.', f'O que se pede: {re.sub(r"^Pedido de ", "", p["titulo"])}.', f'Pedido {p["referencia"]}, aberto em {"/".join(reversed(p["criado_em"][:10].split("-")))}.']
    pedido += [f"Processo no SEI: {sei}."] if sei else []
    pedido += [f"Linha do plano anual: {linha_do_plano}"] if linha_do_plano else []
    pedido += ["Esta compra segue a Lei 14.133/2021, do começo ao fim. A requisição é emitida no Sigma, com este texto."]
    dos_precos = "o mapa de preços, que sai da pesquisa de preços" if da_planilha is None else "a planilha orçamentária da engenharia"
    junto = (f"Vão junto com esta requisição:\n\n- {dos_precos}\n- o termo de referência aprovado\n- a previsão de recursos, que está pronta na parte 7, para assinar\n"
             "- o checklist da Secretaria de Administração\n\nDepois de aprovada pelo setor de compras, a requisição vai à CCOAF, preenchida por completo e assinada.")
    exigencias = {g: list(_exigencias(g)) for g in ("pedido", "dinheiro", "junto", "previsao")}
    if DE_PASSAGEM.search(_sem_acento(" ".join([p["titulo"], *(i["texto"] for i in itens)]))):
        junto += ("\n\nPor ser compra de passagens aéreas, a requisição segue o formulário do Anexo I do decreto 2.056/2026, leva a assinatura da autoridade máxima do órgão, e também a do "
                  "Prefeito quando a viagem é para fora do país. Ela é enviada com pelo menos 20 dias de antecedência.")
        exigencias["junto"] += _exigencias("passagens")
    dotacao = (compra.get("pedido") or {}).get("dotacao") or next(iter([*_codigos_da_dotacao(termo), *_codigos_da_dotacao(estudo)]), "")
    previsao, quadros_da_previsao = previsao_de_recursos.montar(compra, termo, dotacao, _responsavel(compra))
    quadro = {"titulo": "Itens da requisição", "cabeca": ["Número", "Item", "Código", "Quantidade", "Unidade", *(["Valor unitário", "Valor total"] if da_planilha is None else [])], "linhas": linhas}
    textos = (("pedido", "O pedido", "\n\n".join(pedido), []), ("motivo", "Por que comprar", _por_que_comprar(compra, estudo), []), ("itens", "Itens, quantidades e valores", valor, [quadro]),
              ("dinheiro", "De onde sai o dinheiro", _a_dotacao(compra, termo, estudo), []), ("responsavel", "Responsável e prazo", _responsavel_e_prazo(compra), []),
              ("junto", "O que vai junto", junto, []), ("previsao", previsao_de_recursos.TITULO, previsao, quadros_da_previsao))
    return [{"ordem": n, "chave": chave, "titulo": titulo, "texto": texto, "quadros": quadros, "avisos": [], "exigencias": exigencias.get(chave, [])}
            for n, (chave, titulo, texto, quadros) in enumerate(textos, 1)]


def _corrido(titulo: str, prontas: Sequence[Mapping[str, Any]], com_o_nome: bool) -> str:
    saida = [titulo]
    for p in prontas:
        blocos = [f'{p["ordem"]}. {p["titulo"].upper()}'] if com_o_nome else []
        blocos += [re.sub(r"\[FALTA:\s*([^\]]+)\]", r"(falta \1)", p["texto"] or "").strip()]
        blocos += ["\n".join(" | ".join(str(c) for c in linha if c not in (None, "")) for linha in [*([] if com_o_nome else [q["cabeca"]]), *q["linhas"]]) for q in p["quadros"]]
        saida.append("\n".join(b for b in blocos if b))
    return "\n\n".join(saida)


def texto_corrido(prontas: Sequence[Mapping[str, Any]]) -> str:
    """A requisição num texto só, sem tabela, para colar no Sigma. A previsão de recursos é outro papel, que se assina no SEI."""
    return _corrido("REQUISIÇÃO DE COMPRA", [p for p in prontas if p["titulo"] != previsao_de_recursos.TITULO], True)


def previsao_corrida(prontas: Sequence[Mapping[str, Any]]) -> str:
    """O formulário da previsão de recursos num texto só, para colar no SEI. Vazio na requisição montada antes de ele existir."""
    dela = [p for p in prontas if p["titulo"] == previsao_de_recursos.TITULO]
    return _corrido("PREVISÃO DE RECURSOS ORÇAMENTÁRIOS", dela, False) if dela else ""


def escrever(evento: Mapping[str, Any], chamar: Callable[..., Any]) -> None:
    """O encaixe da página do documento (tela_do_documento.MONTADOS_POR_REGRA): uma chamada só, e a requisição volta pronta."""
    chamar("documento.montar", {"usuario_id": evento["usuario_id"], "documento_id": evento["documento_id"]})
