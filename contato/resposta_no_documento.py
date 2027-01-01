"""A resposta da pessoa entra no texto do termo ou do estudo na hora, sem chamar a IA, no texto e nas tabelas (Decisão 378, 31/12/2026).

Para que serve: quem pede a compra responde uma pergunta, preenche um lugar aberto ou muda uma sugestão, e o documento já sai com o valor em todo lugar que o usa.
Entrada: o que a página do documento mandou, a ficha da compra (as perguntas, as sugestões e as respostas) e as partes gravadas.
O que acontece: a parte se monta sempre de novo, do texto que o sistema escreveu mais todas as respostas de agora (contato/escrita_da_compra.py, com_respostas). Por isso mudar a resposta troca o
valor certo, e o total que depende dela é calculado outra vez. ficha["escrita"][tipo]["sem"] guarda como cada parte era sem as respostas, aqui ou na escrita (na_ficha), o texto de um lado e as
tabelas do outro. Quando a pessoa corrige o texto, é ele que passa a ser o texto sem respostas, e o número da tabela continua mudando pelo campo dele.
A resposta que chega enquanto o sistema escreve de novo fica em ficha["esperam"][tipo] e entra no fim da escrita (por_as_que_esperam). A que não tem mais lugar no texto novo fica em
ficha["ficaram_fora"][tipo], com o que a pessoa escreveu, e a página mostra.
Saída: uma linha nova em parte_do_documento por parte que mudou, e uma em ficha_da_compra, com o nome de quem respondeu. A parte continua do sistema, e a corrigida à mão continua da pessoa.
Quem usa: contato/documentos_do_processo.py (ler e terminar) e a operação documento.responder, da página do documento. Sem a chave CONTATO_ESCRITA_DA_COMPRA, nada daqui roda.
Como se prova: tests/test_resposta_no_documento.py e tests/test_perguntas_no_navegador.py.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import re
import sys
from collections.abc import Mapping, Sequence
from typing import Any

from contato import (
    acesso_do_piloto,
    compra_em_andamento,
    db,
    dotacao_da_compra,
    escrita_da_compra,
    etapas_da_compra,
    troca_do_dado,
    verba_da_compra,
)
from contato.compra_em_andamento import CompraInvalida
from contato.escrita_da_compra import com_respostas, id_da_sugestao, id_do_lugar
from contato.porta_do_cpf import para_o_log
from contato.redator_palavras import FALTA, simples

TAMANHO_DA_RESPOSTA = 4_000
RESPOSTAS_POR_ENVIO = 300          # sem JavaScript, a página manda todas as dela juntas
_DE_DINHEIRO = re.compile(r"(?:preco|valor|custo|total)\b")
_SO_NUMERO = re.compile(r"(?:R\$ ?)?((?:\d{1,3}(?:\.\d{3})+|\d+))(?:,(\d+))?")


def marca(resposta: Mapping[str, Any] | None) -> str:
    """O que estava na tela para aquela resposta. Vazia quando ninguém respondeu ainda."""
    return hashlib.sha256(json.dumps(resposta, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12] if resposta else ""


def escrito(nome: str, texto: str) -> str:
    """O valor como ele entra no papel: o preço digitado só com o número ganha o R$ e os dois centavos."""
    texto = " ".join(texto.split())
    m = _SO_NUMERO.fullmatch(texto) if _DE_DINHEIRO.match(simples(nome)) else None
    return f"R$ {m[1]},{(m[2] or '').ljust(2, '0')}" if m else texto


def _escrita(ficha: Mapping[str, Any], tipo: str, partes: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """As partes sem as respostas, as perguntas e as sugestões, no formato de contato/escrita_da_compra.py."""
    sem = ((ficha.get("escrita") or {}).get(tipo) or {}).get("sem") or {}
    return {"partes": [escrita_da_compra.sem_resposta(p, sem) for p in partes], **escrita_da_compra.da_ficha(ficha, tipo)}


def _a_resposta(x: Mapping[str, Any], escrita: Mapping[str, Any], era: Mapping[str, Any] | None) -> tuple[list[str], dict[str, Any] | None]:
    """(os lugares em que ela entra, a resposta como fica guardada). Sem lugar nenhum, ela não responde nada deste documento. Vazia é a que a pessoa apagou: o lugar volta a ficar aberto, e a
    sugestão volta a ser a do sistema. Não confere se o lugar ainda está no texto."""
    qual, ditos = x["qual"], x["valores"]
    if qual.startswith("p-"):
        p = next((p for p in escrita["perguntas"] if p["id"] == qual), None)
        n = escrita_da_compra.opcao_da(p, x["opcao"], x.get("lida", "")) if p else None
        if p is None or not p["lugares"] or (n is None and x["opcao"] is not None):
            return [], None
        o = p["opcoes"][n] if n is not None else {"entra": {}, "pede": [] if p["opcoes"] else p["lugares"]}
        valores = {nome: escrito(nome, ditos[id_do_lugar(nome)]) for nome in o["pede"] if ditos.get(id_do_lugar(nome), "").strip()}
        da_opcao = {"rotulo": p["opcoes"][n]["rotulo"]} if n is not None else {}
        return [*o["entra"], *valores] or p["lugares"], {"opcao": n, **da_opcao, "valores": valores} if valores or n is not None else None
    if qual.startswith("l-"):
        nome = next((nome for nome in escrita_da_compra.lugares(escrita["partes"]) if id_do_lugar(nome) == qual), None)
        dito = escrito(nome, ditos.get("texto", "")) if nome else ""
        return [nome] if nome else [], {"opcao": None, "valores": {nome: dito}} if dito else None
    s = next((s for s in escrita["sugestoes"] if id_da_sugestao(s) == qual), None)
    if s is None:
        return [], None
    dito, de_antes = " ".join(ditos.get("texto", "").split()), (era or {}).get("sugestao") or s
    if not set(FALTA.findall(dito)) <= set(FALTA.findall(s["valor"])):
        raise CompraInvalida("a resposta não pode ter colchetes")
    return [s["trecho"]], {"opcao": None, "valores": {}, "sugestao": {"trecho": de_antes["trecho"], "valor": de_antes["valor"], "agora": dito}} if dito and dito != de_antes["valor"] else None


def _sugestoes_no_texto(escrita: Mapping[str, Any], pronta: Mapping[str, Any]) -> list[tuple[Mapping[str, Any], Mapping[str, Any]]]:
    """[(como o sistema escreveu, como está agora)]. A frase que a pessoa corrigiu à mão não é mais uma sugestão."""
    texto_de = {p["ordem"]: "\n".join(escrita_da_compra.escritos(p)) for p in pronta["partes"]}
    return [(s, agora) for s, agora in zip(escrita["sugestoes"], pronta["sugestoes"], strict=True) if agora["trecho"] in texto_de.get(s["ordem"], "")]


def _com_esta(escrita: Mapping[str, Any], respostas: Mapping[str, Any], x: Mapping[str, Any]) -> tuple[str, Mapping[str, Any]]:
    """(o que houve com ela, as respostas como ficam). "entrou", ou "outra" quando a resposta que estava na tela não é mais a de agora, ou "saiu" quando o documento não tem mais onde a pôr."""
    era = respostas.get(x["qual"])
    onde, resposta = _a_resposta(x, escrita, era)
    if x["qual"].startswith("s-"):
        esta_la = bool(onde) and any(id_da_sugestao(s) == x["qual"] for s, _ in _sugestoes_no_texto(escrita, com_respostas(escrita, respostas)))
    else:
        esta_la = not escrita_da_compra.lugares(escrita["partes"]).keys().isdisjoint(onde)
    if not esta_la:
        return "saiu", respostas
    if resposta == era:
        return "entrou", respostas
    if x["visto"] != marca(era):
        return "outra", respostas
    return "entrou", {**{k: r for k, r in respostas.items() if k != x["qual"]}, **({x["qual"]: resposta} if resposta else {})}


def _confere(respostas: Any) -> list[dict[str, Any]]:
    if not isinstance(respostas, list) or not 1 <= len(respostas) <= RESPOSTAS_POR_ENVIO:
        raise CompraInvalida("falta a resposta")
    for x in respostas:
        if (not isinstance(x, dict) or set(x) - {"lida"} != {"qual", "opcao", "valores", "visto"} or not isinstance(x.get("lida", ""), str) or not re.fullmatch(r"[pls]-[0-9a-f]{10}", str(x["qual"])) or not isinstance(x["valores"], dict)
                or not (x["opcao"] is None or (isinstance(x["opcao"], int) and not isinstance(x["opcao"], bool))) or not all(isinstance(v, str) for v in (x["visto"], *x["valores"].values()))):
            raise CompraInvalida("a resposta traz qual, opcao, valores e visto")
        if any(len(v) > TAMANHO_DA_RESPOSTA for v in x["valores"].values()):
            raise CompraInvalida(f"cada resposta vai até {TAMANHO_DA_RESPOSTA} letras")
        if not x["qual"].startswith("s-") and any(c in v for v in x["valores"].values() for c in "[]"):
            raise CompraInvalida("a resposta não pode ter colchetes")
    return respostas


def responder(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str, respostas: Any, sobre: int | None = None) -> dict[str, Any]:
    """Grava as respostas e monta as partes de novo, na mesma transação. `respostas` é [{qual, opcao, lida, valores: {id do lugar, ou "texto": o que a pessoa escreveu}, visto}]. `lida` é a marca do
    texto da opção escolhida (escrita_da_compra.opcao_da). `visto` é a marca da resposta que estava na tela: se outra pessoa respondeu no meio, nada se grava, e volta mudou=True. O segundo clique com
    o mesmo conteúdo vale como o primeiro. Enquanto o sistema escreve, a resposta fica guardada e entra no fim: espera=True. `sairam` é o que não tem mais lugar no texto: [{nome, dito}].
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
        ficha, _ = troca_do_dado.ler_ficha(a, processo_id)
        if dotacao_da_compra.valores_para_guardar(a, processo_id) and any(verba_da_compra.os_codigos(v) for x in pedidas for v in x["valores"].values()):
            raise CompraInvalida(dotacao_da_compra.NO_CAMPO)          # a página mostraria a verba do campo no lugar do que a pessoa escreveu
        if documento["estado"] != "pronto":          # o sistema está escrevendo de novo, e a página mostra a escrita
            return _guardar_para_o_fim(a, usuario_id, processo_id, documento, ficha, pedidas)
        partes, eram = troca_do_dado.partes_de_agora(a, documento["id"]), ficha.get("respostas") or {}
        escrita, novas = _escrita(ficha, tipo, partes), dict(eram)
        de_novo = {"tambem_mudou": "o texto todo"} if sobre is not None and all(p["id"] > sobre for p in partes) else {}
        aconteceu = {}
        for x in pedidas:
            aconteceu[x["qual"]], novas = _com_esta(escrita, novas, x)
        if nao_entraram := [x for x in pedidas if aconteceu[x["qual"]] != "entrou"]:
            ditas = _em_palavras(a, processo_id, tipo, nao_entraram, ficha)
            if de_novo and ditas:          # a página abre outra vez com o texto novo: o que entra, entra, e o resto ela mostra, com o que a pessoa escreveu
                fora = [{**ditas[x["qual"]], "houve": aconteceu[x["qual"]], "usuario_id": usuario_id} for x in nao_entraram if x["qual"] in ditas]
                _gravar(a, usuario_id, processo_id, documento["id"], tipo, ficha, _com_as_de_fora(ficha, tipo, documento["id"], fora), partes, escrita, novas)
            sairam = [ditas[x["qual"]] for x in nao_entraram if aconteceu[x["qual"]] == "saiu" and x["qual"] in ditas]
            return {"gravada": False, "mudou": True, **de_novo, **({"sairam": sairam} if sairam and not de_novo else {})}
        # a resposta que já estava gravada pode ser a dela mesma, mandada de novo porque a volta não chegou: ali só conta o que outra pessoa mudou
        nao_lidas = [p for p in partes if sobre is not None and p["id"] > sobre and (novas != eram or p["usuario_id"] != usuario_id)]
        volta = {"gravada": True, **({"tambem_mudou": "uma parte"} if nao_lidas else {}), **de_novo}
        _gravar(a, usuario_id, processo_id, documento["id"], tipo, ficha, ficha, partes, escrita, novas)
    return volta


def _gravar(a: db.Conexao, usuario_id: int, processo_id: int, documento_id: int, tipo: str, no_banco: Mapping[str, Any], ficha: Mapping[str, Any], partes: Sequence[Mapping[str, Any]],
            escrita: Mapping[str, Any], novas: Mapping[str, Any]) -> None:
    """Monta as partes com estas respostas, e grava só o que mudou. `ficha` é como ela fica, e `no_banco` como ela está. A mesma resposta também passa por
    aqui: o outro documento pode tê-la mudado, e este ainda estar com a de antes."""
    dela, montadas = (ficha.get("escrita") or {}).get(tipo), com_respostas(escrita, novas)["partes"]
    mudaram = [(atual, nova) for atual, nova in zip(partes, montadas, strict=True) if (nova["texto"], nova["quadros"]) != (atual["texto"] or "", atual["quadros"])]
    for atual, nova in mudaram:
        troca_do_dado.inserir_parte(a, processo_id, documento_id, usuario_id, atual["por"], {**atual, "texto": nova["texto"], "quadros": nova["quadros"]})
    nova_ficha = {**ficha, "respostas": novas} if novas or "respostas" in ficha else dict(ficha)
    if dela is not None and (mudaram or novas != (ficha.get("respostas") or {})):
        nova_ficha["escrita"] = {**ficha["escrita"], tipo: {**dela, "sem": escrita_da_compra.sem_as_respostas(escrita["partes"], montadas), "com": novas}}
    if nova_ficha != no_banco:
        troca_do_dado.inserir_ficha(a, processo_id, documento_id, usuario_id, "pessoa", nova_ficha, _trocadas(escrita, ficha.get("respostas") or {}, novas))


# --- a resposta que chega enquanto o sistema escreve ----------------------------------------------------------------------------------------------------

VERSOES_LIDAS = 3          # até onde se procura, nas escritas de antes, o nome do que estava na tela


def _em_palavras(a: db.Conexao, processo_id: int, tipo: str, quais: Sequence[Mapping[str, Any]], ficha: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    """{qual: {nome, dito}} do que a pessoa respondeu, para a página mostrar. A pergunta pode já ter saído da ficha: vale a última em que ela estava. O que nunca esteve numa tela fica de fora."""
    faltam, saem = {x["qual"]: x for x in quais}, {}
    fichas = (l["dela"] for l in a.execute("SELECT DISTINCT ON (documento) dela FROM (SELECT f.id, f.ficha -> 'escrita' -> %s::text AS dela, (SELECT max(d.id) FROM documento_do_processo d WHERE d.processo_id "
                                           "= f.processo_id AND d.tipo = %s AND d.id <= f.documento_id) AS documento FROM ficha_da_compra f WHERE f.processo_id = %s) f WHERE dela IS NOT NULL "
                                           "ORDER BY documento DESC NULLS LAST, id DESC LIMIT %s", (tipo, tipo, processo_id, VERSOES_LIDAS)).fetchall())
    for dela in itertools.chain([escrita_da_compra.da_ficha(ficha, tipo)], fichas):
        for p in dela["perguntas"]:
            if x := faltam.get(p["id"]):
                n = escrita_da_compra.opcao_da(p, x["opcao"], x.get("lida", ""))
                if n is None and x["opcao"] is not None:
                    continue
                ditos = [*([p["opcoes"][n]["rotulo"]] if n is not None else []), *(v for v in x["valores"].values() if v.strip())]
                saem[p["id"]] = {"nome": p["texto"], "dito": ": ".join([ditos[0], ", ".join(ditos[1:])]) if n is not None and ditos[1:] else ", ".join(ditos)}
        for s in dela["sugestoes"]:
            if x := faltam.get(id_da_sugestao(s)):
                saem[x["qual"]] = {"nome": f"a sugestão “{s['valor']}”", "dito": x["valores"].get("texto", "")}
        faltam = {k: x for k, x in faltam.items() if k not in saem}
        if not any(k[0] in "ps" for k in faltam):
            break
    if lugares := {k for k in faltam if k.startswith("l-")}:
        linhas = a.execute("SELECT p.texto, p.quadros FROM parte_do_documento p WHERE p.documento_id IN (SELECT id FROM documento_do_processo WHERE processo_id = %s AND tipo = %s ORDER BY versao DESC LIMIT %s) "
                           "AND (strpos(p.texto, '[FALTA:') > 0 OR strpos(p.quadros::text, '[FALTA:') > 0) ORDER BY p.id DESC", (processo_id, tipo, VERSOES_LIDAS)).fetchall()
        nomes = escrita_da_compra.lugares([{"ordem": 0, **dict(l)} for l in linhas]) | {nome: [] for r in (ficha.get("respostas") or {}).values() for nome in r.get("valores") or {}}
        saem |= {k: {"nome": nome, "dito": faltam[k]["valores"].get("texto", "")} for nome in nomes if (k := id_do_lugar(nome)) in lugares}
    return saem


def _guardar_para_o_fim(a: db.Conexao, usuario_id: int, processo_id: int, documento: Mapping[str, Any], ficha: Mapping[str, Any], pedidas: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """A resposta fica na ficha até a escrita acabar, com quem a deu. A mesma pessoa troca a dela, e a de outra pessoa não apaga a primeira: no fim, cada uma sabe o que houve com a sua."""
    tipo = documento["tipo"]
    palavras = _em_palavras(a, processo_id, tipo, pedidas, ficha)
    # sem JavaScript a página manda todos os campos dela, e o que ficou em branco não é resposta. Em branco no lugar de uma resposta é a que a pessoa apagou
    novas = [{**x, **palavras[x["qual"]], "usuario_id": usuario_id} for x in pedidas if x["qual"] in palavras and (palavras[x["qual"]]["dito"] or x["qual"] in (ficha.get("respostas") or {}))]
    if not palavras:
        return {"gravada": False, "mudou": True}
    de_antes = (ficha.get("esperam") or {}).get(tipo) or []
    trocadas = {(x["qual"], usuario_id) for x in novas}
    agora = [*(x for x in de_antes if (x["qual"], x["usuario_id"]) not in trocadas), *novas]
    if agora != de_antes:
        troca_do_dado.inserir_ficha(a, processo_id, documento["id"], usuario_id, "pessoa", {"regras": {}, "decide": {}, **ficha, "esperam": {**(ficha.get("esperam") or {}), tipo: agora}}, [])
    return {"gravada": False, "espera": True}


def _com_as_de_fora(ficha: Mapping[str, Any], tipo: str, documento_id: int, fora: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """A ficha com as respostas que não entraram nesta versão do documento, uma vez cada uma."""
    tinha = (ficha.get("ficaram_fora") or {}).get(tipo) or {}
    quais = list(tinha["quais"]) if tinha.get("documento_id") == documento_id else []
    return {**ficha, "ficaram_fora": {**(ficha.get("ficaram_fora") or {}), tipo: {"documento_id": documento_id, "quais": quais + [x for x in fora if x not in quais]}}}


def por_as_que_esperam(a: db.Conexao, usuario_id: int, processo_id: int, documento_id: int, tipo: str) -> None:
    """No fim da escrita, cada resposta que chegou no meio dela entra no texto novo, na ordem em que chegou. A que não cabe fica em ficha["ficaram_fora"], com o porquê, e a página mostra o que a
    pessoa tinha escrito. A falha numa resposta não segura as outras nem o documento."""
    ficha, _ = troca_do_dado.ler_ficha(a, processo_id)
    esperam = (ficha.get("esperam") or {}).get(tipo) or []
    if not esperam:
        return
    partes, fora = troca_do_dado.partes_de_agora(a, documento_id), []
    escrita, novas = _escrita(ficha, tipo, partes), ficha.get("respostas") or {}
    for x in esperam:
        try:
            houve, com_ela = _com_esta(escrita, novas, x)
            com_respostas(escrita, com_ela)
            novas = com_ela
        except Exception as erro:  # noqa: BLE001 - o documento acaba, e a pessoa vê o que tinha escrito
            houve = "saiu"
            print(para_o_log(f"[resposta-no-documento] compra {processo_id}: {type(erro).__name__}"), file=sys.stderr, flush=True)
        if houve != "entrou":
            fora.append({"nome": x["nome"], "dito": x["dito"], "houve": houve, "usuario_id": x["usuario_id"]})
    sem_elas = {**_com_as_de_fora(ficha, tipo, documento_id, fora), "esperam": {k: v for k, v in ficha["esperam"].items() if k != tipo}}
    _gravar(a, usuario_id, processo_id, documento_id, tipo, ficha, sem_elas, partes, escrita, novas)


ULTIMAS_COMPRAS = 30          # até onde se procura o gestor da secretaria


def por_o_gestor(a: db.Conexao, usuario_id: int, processo_id: int, documento_id: int, tipo: str) -> None:
    """O gestor do contrato é campo fixo da página. No fim da escrita o sistema o preenche com o último que a secretaria usou noutra compra, e a pessoa muda se quiser. Sem compra anterior, o
    campo fica vazio, e isso não é pergunta nem dado que falta."""
    ficha, _ = troca_do_dado.ler_ficha(a, processo_id)
    partes, eram = troca_do_dado.partes_de_agora(a, documento_id), ficha.get("respostas") or {}
    escrita = _escrita(ficha, tipo, partes)
    abertos = [n for n in escrita_da_compra.lugares(escrita["partes"]) if escrita_da_compra.e_do_gestor(n) and id_do_lugar(n) not in eram]
    if not abertos or not (ultimo := _ultimo_gestor(a, processo_id, eram)):
        return
    _gravar(a, usuario_id, processo_id, documento_id, tipo, ficha, ficha, partes, escrita, {**eram, **{id_do_lugar(n): {"opcao": None, "valores": {n: ultimo}} for n in abertos}})


def _ultimo_gestor(a: db.Conexao, processo_id: int, desta: Mapping[str, Any]) -> str:
    """O nome que está nesta compra ou, sem ele, o da última compra da mesma secretaria."""
    dela = a.execute("SELECT ficha -> 'respostas' AS r FROM (SELECT DISTINCT ON (f.processo_id) f.id, f.ficha FROM ficha_da_compra f JOIN processo p ON p.id = f.processo_id WHERE p.id <> %s "
                     "AND p.secretaria_id = (SELECT secretaria_id FROM processo WHERE id = %s) ORDER BY f.processo_id DESC, f.id DESC LIMIT %s) f ORDER BY f.id DESC", (processo_id, processo_id, ULTIMAS_COMPRAS)).fetchall()
    for respostas in (desta, *(l["r"] or {} for l in dela)):
        for r in respostas.values():
            for nome, dito in (r.get("valores") or {}).items():
                if dito and escrita_da_compra.e_do_gestor(nome):
                    return dito
    return ""


def das_que_esperam(ficha: Mapping[str, Any], tipo: str, documento_id: int, pronto: bool) -> dict[str, list[dict[str, Any]]]:
    """O que a página diz das respostas dadas durante a escrita: {"esperam": [{nome, dito, usuario_id}]} enquanto ela roda, e {"ficaram_fora": [{nome, dito, houve, usuario_id}]} depois."""
    if not escrita_da_compra.versao():
        return {}
    fora, quais = (ficha.get("ficaram_fora") or {}).get(tipo) or {}, (ficha.get("esperam") or {}).get(tipo) or []
    if pronto:          # a que ainda espera num documento pronto é a que o fim da escrita não conseguiu pôr
        dele = (ficha.get("escrita") or {}).get(tipo) or {}
        perdidas = (dele.get("sairam") or []) if (dele.get("feito") or {}).get("documento_id") == documento_id else []          # contato/escrita_pelas_versoes.py, sairam
        quais = [*(fora["quais"] if fora.get("documento_id") == documento_id else []), *({**x, "houve": "saiu"} for x in quais), *({**x, "houve": "saiu", "usuario_id": None} for x in perdidas)]
    return {"ficaram_fora" if pronto else "esperam": [{k: x[k] for k in ("nome", "dito", "houve", "usuario_id") if k in x} for x in quais]} if quais else {}


def diferente_do_estudo(ficha: Mapping[str, Any], partes: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """[{nome, no_estudo, agora}] do que foi respondido no estudo e mudou depois no termo. `partes` são as do estudo aprovado, que não muda sozinho. Só conta o que o estudo ainda diz."""
    dele = (ficha.get("escrita") or {}).get(escrita_da_compra.ESTUDO) or {}
    if "com" not in dele or not escrita_da_compra.versao():
        return []
    escrita, respostas = _escrita(ficha, escrita_da_compra.ESTUDO, partes), ficha.get("respostas") or {}
    antes, agora = (escrita_da_compra.valores_das_respostas(escrita, r) for r in (dele["com"], respostas))
    nomes = dict.fromkeys([*(n for p in escrita["perguntas"] for n in p["lugares"]), *escrita_da_compra.lugares(escrita["partes"])])
    saem = [(nome[:1].upper() + nome[1:], antes[nome], agora.get(nome, "")) for nome in nomes if antes.get(nome)]
    for s in escrita["sugestoes"]:
        era, e = (((r.get(id_da_sugestao(s)) or {}).get("sugestao") or {}).get("agora") or s["valor"] for r in (dele["com"], respostas))
        saem.append((f"Parte {s['ordem']} do estudo", era, e))
    diz = "\n".join(t for p in partes for t in escrita_da_compra.escritos(p))
    return [{"nome": nome, "no_estudo": era, "agora": e} for nome, era, e in saem if era != e and re.search(rf"(?<!\w){re.escape(era)}(?!\w)", diz)]


def com_a_verba(da_pagina: dict[str, Any] | None, um: Mapping[str, Any] | None, partes: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """O que para_a_pagina devolve, com o código da verba no lugar da marca. A verba que ninguém escolheu ou confirmou ainda conta como um dado que falta. `partes` são as gravadas."""
    if da_pagina is None:
        return None
    marcados = [t for p in partes for t in escrita_da_compra.escritos(p) if verba_da_compra.COMECO in t]
    falta = any(len(FALTA.findall(verba_da_compra.mostrar(t, um))) > len(FALTA.findall(t)) for t in marcados)
    return {**da_pagina, "faltam": da_pagina["faltam"] + falta, "partes": {n: {k: x for k, x in verba_da_compra.parte_na_tela(p, um).items() if k in ("texto", "quadros")} for n, p in da_pagina["partes"].items()}}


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
      gestor     {nome do lugar: o campo fixo do gestor do contrato, como os de `lugares`}    ele não conta em `faltam`
      trava      as partes em que o motivo do fabricante ainda não está escrito. Com uma, o documento não é enviado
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
        perguntas.append({"id": p["id"], "texto": p["texto"], "opcao": escrita_da_compra.opcao_da_resposta(p, r), "respondida": p["id"] not in faltam, "visto": marca(r),
                          "opcoes": [{"rotulo": o["rotulo"], "pede": [id_do_lugar(n) for n in o["pede"] if n in pede]} for o in p["opcoes"]],
                          "campos": [{"id": id_do_lugar(n), "nome": n, "valor": ditos.get(n, "")} for n in pede if not p["opcoes"] or any(n in o["pede"] for o in p["opcoes"])]})
    livres = {}
    for nome in onde:
        r = respostas.get(id_do_lugar(nome))
        if nome not in de_pergunta and (r or (nome in abertos and nome not in da_conta)):
            livres[nome] = {"id": id_do_lugar(nome), "ordem": onde[nome][0], "valor": r["valores"][nome] if r else "", "visto": marca(r)}
    gestor = {nome: livres.pop(nome) for nome in list(livres) if escrita_da_compra.e_do_gestor(nome)}          # ele tem lugar fixo no alto, e no texto só se lê
    escritos = {nome for nome, x in livres.items() if x["valor"]}
    na_tela, _ = escrita_da_compra.montar(escrita, respostas, {k: x for k, x in valores.items() if k not in escritos})
    com_campo = {n for nome in escritos for n in onde[nome]}
    sugestoes = []
    for s, agora in _sugestoes_no_texto(escrita, pronta):
        r = respostas.get(id_da_sugestao(s))
        sugestoes.append({"id": id_da_sugestao(s), **{k: agora[k] for k in ("ordem", "trecho", "valor", "origem")}, "era": r["sugestao"]["valor"] if r else "", "visto": marca(r)})
    return {"perguntas": perguntas, "avisos": [p["texto"] for p in escrita["perguntas"] if not p["lugares"] and not p["ja_feita"] and p["id"] not in respostas], "sugestoes": sugestoes, "lugares": livres,
            "gestor": gestor, "trava": escrita_da_compra.sem_o_motivo_do_fabricante(pronta["partes"]),
            "partes": {str(p["ordem"]): {"texto": p["texto"], "quadros": p["quadros"]} for p in na_tela if p["ordem"] in com_campo}, "faltam": sum(not escrita_da_compra.e_do_gestor(n) for n in abertos)}
