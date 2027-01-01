"""A resposta da pessoa entra no texto do termo ou do estudo na hora, sem chamar a IA, no texto e nas tabelas (Decisão 378, 31/12/2026).

Para que serve: quem pede a compra responde uma pergunta, preenche um lugar aberto ou muda uma sugestão, e o documento já sai com o valor em todo lugar que o usa.
Entrada: o que a página do documento mandou, a ficha da compra (as perguntas, as sugestões e as respostas) e as partes gravadas.
O que acontece: a parte se monta sempre de novo, do texto que o sistema escreveu mais todas as respostas de agora (contato/escrita_da_compra.py, com_respostas). Por isso mudar a resposta troca o
valor certo, e o total que depende dela é calculado outra vez. ficha["escrita"][tipo]["sem"] guarda o texto sem respostas de cada parte em que alguma entrou, aqui ou na escrita (na_ficha). Quando o
texto de agora é outro (a pessoa corrigiu a parte, ou o sistema a escreveu de novo), é ele que passa a ser o texto sem respostas.
Saída: uma linha nova em parte_do_documento por parte que mudou, e uma em ficha_da_compra, com o nome de quem respondeu. A parte continua do sistema, e a corrigida à mão continua da pessoa.
Quem usa: contato/documentos_do_processo.py (ler) e a operação documento.responder, da página do documento. Sem a chave CONTATO_ESCRITA_DA_COMPRA, nada daqui roda.
Como se prova: tests/test_resposta_no_documento.py e tests/test_perguntas_no_navegador.py.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from contato import (
    acesso_do_piloto,
    compra_em_andamento,
    db,
    escrita_da_compra,
    etapas_da_compra,
    troca_do_dado,
)
from contato.compra_em_andamento import CompraInvalida
from contato.escrita_da_compra import com_respostas, id_da_sugestao, id_do_lugar
from contato.redator_palavras import FALTA, simples

TAMANHO_DA_RESPOSTA = 4_000
RESPOSTAS_POR_ENVIO = 300          # sem JavaScript, a página manda todas as dela juntas
_DE_DINHEIRO = re.compile(r"(?:preco|valor|custo|total)\b")
_SO_NUMERO = re.compile(r"(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?")


def marca(resposta: Mapping[str, Any] | None) -> str:
    """O que estava na tela para aquela resposta. Vazia quando ninguém respondeu ainda."""
    return hashlib.sha256(json.dumps(resposta, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12] if resposta else ""


def escrito(nome: str, texto: str) -> str:
    """O valor como ele entra no papel: o preço digitado só com o número ganha o R$ e os centavos."""
    texto = " ".join(texto.split())
    if _DE_DINHEIRO.match(simples(nome)) and _SO_NUMERO.fullmatch(texto):
        return f"R$ {texto}" if "," in texto else f"R$ {texto},00"
    return texto


def _escrita(ficha: Mapping[str, Any], tipo: str, partes: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """As partes sem as respostas, as perguntas e as sugestões, no formato de contato/escrita_da_compra.py."""
    sem = ((ficha.get("escrita") or {}).get(tipo) or {}).get("sem") or {}
    return {"partes": [escrita_da_compra.sem_resposta(p, sem) for p in partes], **escrita_da_compra.da_ficha(ficha, tipo)}


def _a_resposta(x: Mapping[str, Any], escrita: Mapping[str, Any], era: Mapping[str, Any] | None) -> tuple[bool, dict[str, Any] | None]:
    """(o que ela responde ainda está no documento, a resposta como fica guardada). Vazia é a que a pessoa apagou: o lugar volta a ficar aberto, e a sugestão volta a ser a do sistema."""
    qual, ditos = x["qual"], x["valores"]
    if qual.startswith("p-"):
        p = next((p for p in escrita["perguntas"] if p["id"] == qual), None)
        n = x["opcao"]
        if p is None or not p["lugares"] or (n is not None and not 0 <= n < len(p["opcoes"])):
            return False, None
        pede = p["opcoes"][n]["pede"] if n is not None else [] if p["opcoes"] else p["lugares"]
        valores = {nome: escrito(nome, ditos[id_do_lugar(nome)]) for nome in pede if ditos.get(id_do_lugar(nome), "").strip()}
        return True, {"opcao": n, "valores": valores} if valores or n is not None else None
    if qual.startswith("l-"):
        nome = next((nome for nome in escrita_da_compra.lugares(escrita["partes"]) if id_do_lugar(nome) == qual), None)
        dito = escrito(nome, ditos.get("texto", "")) if nome else ""
        return nome is not None, {"opcao": None, "valores": {nome: dito}} if dito else None
    s = next((s for s in escrita["sugestoes"] if id_da_sugestao(s) == qual), None)
    if s is None:
        return False, None
    dito, de_antes = " ".join(ditos.get("texto", "").split()), (era or {}).get("sugestao") or s
    if not set(FALTA.findall(dito)) <= set(FALTA.findall(s["valor"])):
        raise CompraInvalida("a resposta não pode ter colchetes")
    return True, {"opcao": None, "valores": {}, "sugestao": {"trecho": de_antes["trecho"], "valor": de_antes["valor"], "agora": dito}} if dito and dito != de_antes["valor"] else None


def _confere(respostas: Any) -> list[dict[str, Any]]:
    if not isinstance(respostas, list) or not 1 <= len(respostas) <= RESPOSTAS_POR_ENVIO:
        raise CompraInvalida("falta a resposta")
    for x in respostas:
        if (not isinstance(x, dict) or set(x) != {"qual", "opcao", "valores", "visto"} or not re.fullmatch(r"[pls]-[0-9a-f]{10}", str(x["qual"])) or not isinstance(x["valores"], dict)
                or not (x["opcao"] is None or (isinstance(x["opcao"], int) and not isinstance(x["opcao"], bool))) or not all(isinstance(v, str) for v in (x["visto"], *x["valores"].values()))):
            raise CompraInvalida("a resposta traz qual, opcao, valores e visto")
        if any(len(v) > TAMANHO_DA_RESPOSTA for v in x["valores"].values()):
            raise CompraInvalida(f"cada resposta vai até {TAMANHO_DA_RESPOSTA} letras")
        if not x["qual"].startswith("s-") and any(c in v for v in x["valores"].values() for c in "[]"):
            raise CompraInvalida("a resposta não pode ter colchetes")
    return respostas


def responder(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str, respostas: Any, sobre: int | None = None) -> dict[str, Any]:
    """Grava as respostas e monta as partes de novo, na mesma transação. `respostas` é [{qual, opcao, valores: {id do lugar, ou "texto": o que a pessoa escreveu}, visto}]. `visto` é a marca da
    resposta que estava na tela: se outra pessoa respondeu no meio, nada se grava, e volta mudou=True. O segundo clique com o mesmo conteúdo vale como o primeiro.
    `sobre` é a linha mais nova das partes que estavam na tela. `tambem_mudou` diz o que mudou além da resposta e ela ainda não leu: "uma parte", ou "o texto todo", que o sistema escreveu de novo."""
    if tipo not in escrita_da_compra.NA_ORDEM or not escrita_da_compra.versao():
        raise CompraInvalida("este documento não tem perguntas para responder")
    pedidas, usuario = _confere(respostas), acesso_do_piloto.usuario_por_id(con, usuario_id)
    if usuario is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    cadastro = compra_em_andamento.do_cadastro(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)
        documento = compra["documentos"].get(tipo)
        if not documento or not etapas_da_compra.pode_mexer_no_texto({"id": usuario.id, "papel": usuario.papel}, compra, tipo):
            raise CompraInvalida("este documento não muda agora")
        if documento["estado"] != "pronto":          # o sistema está escrevendo de novo, e a página mostra a escrita
            return {"gravada": False, "mudou": True}
        ficha, _ = troca_do_dado.ler_ficha(a, processo_id)
        partes, eram = troca_do_dado.partes_de_agora(a, documento["id"]), ficha.get("respostas") or {}
        escrita, novas = _escrita(ficha, tipo, partes), dict(eram)
        de_novo = {"tambem_mudou": "o texto todo"} if sobre is not None and all(p["id"] > sobre for p in partes) else {}
        for x in pedidas:
            era = eram.get(x["qual"])
            esta_la, resposta = _a_resposta(x, escrita, era)
            if esta_la and resposta == era:
                continue
            if not esta_la or x["visto"] != marca(era):
                return {"gravada": False, "mudou": True, **de_novo}
            novas = {**{k: r for k, r in novas.items() if k != x["qual"]}, **({x["qual"]: resposta} if resposta else {})}
        # a resposta que já estava gravada pode ser a dela mesma, mandada de novo porque a volta não chegou: ali só conta o que outra pessoa mudou
        nao_lidas = [p for p in partes if sobre is not None and p["id"] > sobre and (novas != eram or p["usuario_id"] != usuario_id)]
        volta = {"gravada": True, **({"tambem_mudou": "uma parte"} if nao_lidas else {}), **de_novo}
        if novas == eram:
            return volta
        montadas = com_respostas(escrita, novas)["partes"]
        for atual, nova in zip(partes, montadas, strict=True):
            if (nova["texto"], nova["quadros"]) != (atual["texto"] or "", atual["quadros"]):
                troca_do_dado.inserir_parte(a, processo_id, documento["id"], usuario_id, atual["por"], {**atual, "texto": nova["texto"], "quadros": nova["quadros"]})
        dela = {**ficha["escrita"][tipo], "sem": escrita_da_compra.sem_as_respostas(escrita["partes"], montadas)}
        troca_do_dado.inserir_ficha(a, processo_id, documento["id"], usuario_id, "pessoa", {**ficha, "respostas": novas, "escrita": {**ficha["escrita"], tipo: dela}}, _trocadas(escrita, eram, novas))
    return volta


def _trocadas(escrita: Mapping[str, Any], eram: Mapping[str, Any], novas: Mapping[str, Any]) -> list[dict[str, str]]:
    """As respostas trocadas por outra, para a página achar a parte corrigida à mão que ainda diz a de antes (contato/troca_do_dado.py). A primeira resposta não trocou nada."""
    antes, agora = (escrita_da_compra.com_a_conta(dict(escrita), r) for r in (eram, novas))
    saem = [(nome, nome, antes[nome], v) for nome, v in agora.items() if antes.get(nome) and antes[nome] != v]
    for s in escrita["sugestoes"]:
        era, e = (((r.get(id_da_sugestao(s)) or {}).get("sugestao") or {}).get("agora") or s["valor"] for r in (eram, novas))
        saem += [(id_da_sugestao(s), "sugestão do sistema", era, e)] if era != e else []
    return [{"chave": f"{troca_do_dado.DA_RESPOSTA}{chave}", "nome": nome[:1].upper() + nome[1:], "antes": a, "agora": b} for chave, nome, a, b in saem]


def para_a_pagina(tipo: str, ficha: Mapping[str, Any], partes: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """O que a página mostra além do texto. None com a chave desligada, e no documento que a escrita nova não escreveu.
      perguntas  [{id, texto, opcoes: [{rotulo, pede: [id do lugar]}], campos: [{id, nome, valor}], opcao, respondida, visto}]
      avisos     [o texto de cada pergunta que não tem lugar no documento]
      sugestoes  [{id, ordem, trecho, valor, origem, era, visto}]    `era` é o que o sistema tinha sugerido, quando a pessoa mudou
      lugares    {nome: {id, ordem, valor, visto}}    os lugares sem pergunta, que a pessoa preenche no próprio texto. `ordem` é a primeira parte em que ele está
      partes     {ordem: {texto, quadros}}    as partes com o lugar que a pessoa preencheu ainda marcado, para a tela mostrar o campo com o que ela escreveu
      faltam     quantos dados ainda estão abertos, contando as tabelas"""
    if not escrita_da_compra.versao() or not (ficha.get("escrita") or {}).get(tipo):
        return None
    escrita, respostas = _escrita(ficha, tipo, partes), ficha.get("respostas") or {}
    pronta, valores = com_respostas(escrita, respostas), escrita_da_compra.com_a_conta(escrita, respostas)
    onde, abertos = escrita_da_compra.lugares(escrita["partes"]), escrita_da_compra.lugares(pronta["partes"])
    da_conta = escrita_da_compra.esperam_a_conta(escrita["partes"]) - (set(abertos) - escrita_da_compra.esperam_a_conta(pronta["partes"]))
    faltam, perguntas, de_pergunta = {p["id"] for p in pronta["perguntas"]}, [], set()
    for p in escrita["perguntas"]:
        r, estao = respostas.get(p["id"]) or {}, [n for n in p["lugares"] if n in onde]
        if not estao:
            continue
        de_pergunta |= set(estao)
        ditos = r.get("valores") or {}
        pede = [n for n in estao if n not in da_conta or n in ditos]          # o total que o sistema calcula só é pedido quando a conta não fechou
        perguntas.append({"id": p["id"], "texto": p["texto"], "opcao": r.get("opcao"), "respondida": p["id"] not in faltam, "visto": marca(r),
                          "opcoes": [{"rotulo": o["rotulo"], "pede": [id_do_lugar(n) for n in o["pede"] if n in pede]} for o in p["opcoes"]],
                          "campos": [{"id": id_do_lugar(n), "nome": n, "valor": ditos.get(n, "")} for n in pede if not p["opcoes"] or any(n in o["pede"] for o in p["opcoes"])]})
    livres = {}
    for nome in onde:
        r = respostas.get(id_do_lugar(nome))
        if nome not in de_pergunta and (r or (nome in abertos and nome not in da_conta)):
            livres[nome] = {"id": id_do_lugar(nome), "ordem": onde[nome][0], "valor": r["valores"][nome] if r else "", "visto": marca(r)}
    escritos = {nome for nome, x in livres.items() if x["valor"]}
    na_tela, _ = escrita_da_compra.montar(escrita, respostas, {k: x for k, x in valores.items() if k not in escritos})
    com_campo = {n for nome in escritos for n in onde[nome]}
    texto_de, sugestoes = {p["ordem"]: "\n".join(escrita_da_compra._escritos(p)) for p in pronta["partes"]}, []
    for s, agora in zip(escrita["sugestoes"], pronta["sugestoes"], strict=True):
        r = respostas.get(id_da_sugestao(s))
        if agora["trecho"] in texto_de.get(s["ordem"], ""):          # a frase que a pessoa corrigiu à mão não é mais uma sugestão
            sugestoes.append({"id": id_da_sugestao(s), **{k: agora[k] for k in ("ordem", "trecho", "valor", "origem")}, "era": r["sugestao"]["valor"] if r else "", "visto": marca(r)})
    return {"perguntas": perguntas, "avisos": [p["texto"] for p in escrita["perguntas"] if not p["lugares"] and not p["ja_feita"] and p["id"] not in respostas], "sugestoes": sugestoes, "lugares": livres,
            "partes": {str(p["ordem"]): {"texto": p["texto"], "quadros": p["quadros"]} for p in na_tela if p["ordem"] in com_campo}, "faltam": len(abertos)}
