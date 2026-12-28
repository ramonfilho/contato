"""O que o termo aprovado decide e a ficha da compra ainda não guarda: a habilitação, o que vai com a proposta, se o contrato é contínuo e como se entrega (27/12/2026).

Para que serve: o edital só escreve a regra que alguém decidiu. Antes o programa procurava palavras soltas, e "não será exigido atestado" virava uma exigência.
Entrada: os parágrafos do termo (leitura_do_termo.Paragrafo) e quem faz a chamada do modelo.
O que acontece: 1- o modelo lê o termo inteiro e responde cada pergunta com o número do parágrafo e as palavras copiadas dele; 2- o programa confere que as palavras estão no parágrafo e
que a frase não nega o que ele respondeu. O que não passa não vale; 3- o programa procura, por conta própria, os documentos técnicos que o termo pede. Quando ele acha um que o modelo não
listou, ou quando a resposta veio pela metade, um modelo mais forte lê de novo, uma vez.
Saída: as regras, cada uma com o parágrafo de onde saiu. O que o termo não diz fica de fora, e o edital não escreve nada sobre aquilo.
Quem usa: contato/edital.py. Como se prova: tests/test_regras_do_termo.py.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from typing import Any

from contato.redator_conferencia import simples

LISTAS = {"tecnica": "cada documento de qualificação técnica que a empresa apresenta para se habilitar (atestado, registro da empresa em conselho, responsável técnico, alvará, licença, autorização)",
          "proposta": "cada documento que a empresa manda junto com a proposta (laudo, ficha técnica, certificado, catálogo, registro do produto, planilha de custos)"}
RESPOSTAS = {"tecnica_dispensada": "a frase em que o termo diz que não exige documento de qualificação técnica nem atestado",
             "economica_dispensada": "a frase em que o termo diz que não exige qualificação econômico-financeira",
             "continuo": "a frase que diz que o serviço ou o fornecimento tem natureza contínua ou continuada. Não vale a que diz que ele não é contínuo",
             "nao_continuo": "a frase que diz que o objeto não é contínuo, ou que a entrega é única",
             "parcelada": "a frase que diz que o objeto é entregue em parcelas, por mês ou por ordem de fornecimento ao longo do contrato. Não vale a que nega entrega parcial",
             "planilha": "a frase que manda a empresa apresentar planilha de composição de custos",
             "motivo_do_art_49": "a frase que dá o motivo para não haver cota nem exclusividade de pequena empresa: faltam três fornecedores, traz prejuízo ou não é vantajoso (art. 49). Não vale o motivo do valor",
             "quem_avalia_a_amostra": "a frase que diz quem analisa a amostra", "onde_entrega_a_amostra": "a frase com o endereço em que a amostra é entregue, com rua e número"}
INSTRUCOES = f"""Você lê um termo de referência aprovado do Município de Contagem e responde o que ele decide. Você nunca escreve texto seu.
O termo vem em parágrafos numerados. Responda só com um JSON, com estas chaves:
{chr(10).join(f'- "{k}": [{{"p": numero, "documento": "o nome do documento, com as palavras copiadas do parágrafo"}}], com {v}. Lista vazia quando não há nenhum' for k, v in LISTAS.items())}
{chr(10).join(f'- "{k}": {{"p": numero, "trecho": "as palavras copiadas do parágrafo"}}, com {v}' for k, v in RESPOSTAS.items())}
Copie sem mudar nenhuma letra. O nome do documento é curto e completo: "registro da empresa no Conselho Regional de Medicina de Minas Gerais", e não "registro" nem a frase inteira.
Documento que se entrega depois do contrato, na entrega ou na fiscalização não é da habilitação nem da proposta. O que o termo não diz fica de fora do JSON."""
_NEGA = re.compile(r"\b(?:nao|nem|sem|dispensa\w*|vedad\w+|desnecessari\w+)\b[^.;:]{0,90}$")
_TECNICO = re.compile(r"registro (?:da (?:empresa|licitante|pessoa juridica)|no (?:conselho regional|crm|crea|cau|coren|crmv))|responsavel tecnico|atestados? de capacidade|(?:alvara|licenca) sanitari|autorizacao de funcionamento")
_DA_HABILITACAO = re.compile(r"habilita|qualificac|selec|licitante")
FORA_DA_HABILITACAO = ("execucao", "gestao_e_fiscalizacao", "medicao_e_pagamento", "obrigacoes", "obrigacoes_da_contratada", "sancoes", "justificativa", "objeto")
PRECISA = {"tecnica_dispensada": r"\bnao\b|dispens|sem ", "economica_dispensada": r"\bnao\b|dispens|sem ", "continuo": r"continu", "nao_continuo": r"nao[^.;]{0,60}continu|unica|uma (?:so )?vez", "parcelada": r"parcel|mensa|seman|ordem|ordens|demanda|conforme a necessidade",
           "planilha": r"planilha|composicao", "motivo_do_art_49": r"tres|\b3\b|prejuizo|vantaj|art\.? ?49", "quem_avalia_a_amostra": r"amostra|analis|avali|test", "onde_entrega_a_amostra": r"\brua\b|avenida|\bav\.|\bpraca\b|rodovia|alameda"}
NEGADA_NAO_VALE = ("continuo", "parcelada", "planilha")


def pedido(ps: Sequence[Any]) -> str:
    return "TERMO\n" + "\n".join(f"{p.n}: [{p.titulo[:40]}] {p.texto[:900]}" for p in ps)


def ler(ps: Sequence[Any], resposta: str) -> dict[str, Any] | None:
    """As regras que passaram na conferência, ou nada quando a resposta não é um JSON com as listas."""
    m = re.search(r"\{.*\}", resposta, re.DOTALL)
    try:
        lido = json.loads(m.group(0)) if m else None
    except ValueError:
        return None
    if not isinstance(lido, dict) or not all(isinstance(lido.get(k), list) for k in LISTAS):
        return None
    por, sai = {p.n: p for p in ps}, {}
    for k in LISTAS:
        achados: dict[str, dict[str, Any]] = {}
        for x in lido[k]:
            nome, p = re.sub(r"\s+", " ", str((x or {}).get("documento") or "")).strip(" .;:,"), por.get((x or {}).get("p"))
            onde = simples(p.texto).find(simples(nome)) if p and len(nome) > 4 else -1
            if onde >= 0 and not _NEGA.search(simples(p.texto)[:onde]):
                achados.setdefault(simples(nome), {"documento": nome, "p": p.n})
        sai[k] = list(achados.values())
    for k in RESPOSTAS:
        x = lido.get(k)
        p, trecho = (por.get(x.get("p")), re.sub(r"\s+", " ", str(x.get("trecho") or "")).strip()) if isinstance(x, dict) else (None, "")
        s = simples(trecho)
        if p and len(s) > 8 and s.strip(" .") in simples(p.texto) and re.search(PRECISA[k], s) and not (k in NEGADA_NAO_VALE and re.search(r"\b(?:nao|nem|sem|vedad\w+)\b", s)):
            sai[k] = {"trecho": trecho, "p": p.n}
    if sai["tecnica"]:
        sai.pop("tecnica_dispensada", None)          # o termo que pede um documento e diz que não pede atestado pede o documento
    if re.search(r"\bnao\b", simples(sai.get("nao_continuo", {}).get("trecho", ""))):
        sai.pop("continuo", None)          # "a execução é contínua por 10 meses" não faz contínuo o serviço que o termo diz que não é
    for tipo, p, nome in da_proposta(ps):          # o papel que o termo manda com a proposta e o modelo não listou entra com as palavras do termo
        if not any(tipo in simples(d["documento"]) for d in sai["proposta"]):
            sai["proposta"].append({"documento": nome, "p": p})
    return sai


def da_proposta(ps: Sequence[Any]) -> list[tuple[str, int, str]]:
    """(o tipo do papel, o parágrafo, as palavras dele) de cada documento que uma frase do termo manda junto com a proposta."""
    sai = {}
    for p in ps:
        for f in re.split(r"(?<=[.;])\s+(?=[A-ZÀ-Ý])", p.texto):
            s = simples(f)
            if len(s) == len(f) and re.search(r"(?:entreg|apresent|envi|acompanh|junt|anex)\w*[^.;]{0,70}(?:com|a|da) (?:a )?proposta", s) and not re.search(r"\bnao\b[^.;]{0,30}(?:exig|apresent|envi)|modelo de proposta", s):
                for m in re.finditer(r"laudo|ficha tecnica|certificado|catalogo|planilha|manual|prospecto|bula", s):
                    fim = re.search(r"[,.;(]| (?:e|ou|entregue|apresentad|que|quando|junt|do lote|com a)\b", s[m.end():])
                    sai.setdefault(m.group(0), (m.group(0), p.n, f[m.start():m.end() + (fim.start() if fim else 0)].strip()))
    return list(sai.values())


def pelas_palavras(ps: Sequence[Any]) -> list[int]:
    """Os parágrafos em que o termo pede documento técnico à empresa, sem negação. Só confere o que o modelo leu."""
    sai = []
    for p in ps:
        s = simples(p.texto)
        if p.chave not in FORA_DA_HABILITACAO and (_DA_HABILITACAO.search(p.chave) or _DA_HABILITACAO.search(s)) and any(not _NEGA.search(s[:m.start()]) and not re.match(r"[^.;]{0,60}\bnao\b", s[m.end():]) for m in _TECNICO.finditer(s)):
            sai.append(p.n)
    return sai


def duvida(ps: Sequence[Any], lidas: dict[str, Any] | None) -> str:
    """Por que a leitura precisa de uma segunda, ou nada."""
    if lidas is None:
        return "a resposta não veio no formato"
    if not lidas["tecnica"] and (ns := pelas_palavras(ps)):
        return f"o parágrafo {ns[0]} fala de documento técnico, e a lista veio vazia"
    return "a lista de documentos técnicos veio vazia, e o termo não diz que dispensa" if not lidas["tecnica"] and "tecnica_dispensada" not in lidas and any(_DA_HABILITACAO.search(p.chave) for p in ps) else ""


def perguntar(ps: Sequence[Any], chama: Callable[[str, str, str], str], das_tabelas: Sequence[Any] = ()) -> dict[str, Any]:
    """As regras do termo. `chama(entrada, tarefa, sistema)` devolve o texto do modelo. `das_tabelas` são as linhas dos quadros, no formato do parágrafo."""
    lidas = ler(ps, chama(pedido(ps), "edital_regras", INSTRUCOES))
    if motivo := duvida(ps, lidas):
        outra = ler(ps, chama(pedido(ps) + f"\n\nATENÇÃO: numa leitura anterior, {motivo}. Confira esse ponto.", "edital_regras_de_novo", INSTRUCOES))
        lidas = outra if outra is not None else lidas
    if lidas is None:
        return {k: [] for k in LISTAS} | {"sem_leitura": True}
    lidas["proposta"] += [{"documento": nome, "p": p} for tipo, p, nome in da_proposta(das_tabelas) if not any(tipo in simples(d["documento"]) for d in lidas["proposta"])]
    return lidas
