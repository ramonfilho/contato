"""O estudo técnico e o termo de referência nascem sozinhos, e são escritos de novo quando o que está neles muda (31/12/2026).

Para que serve: o servidor abre a compra e acha o documento escrito, sem mandar escrever. Quando a forma da compra, o pedido, os preços ou o estudo mudam antes do envio, o texto acompanha.
Entrada: a compra, lida na transação de quem acabou de mexer nela. Processamento: `nascer` é a única conta. Ela roda no fim de cada gravação que move a compra: andar, mudar a forma, mudar o tipo,
terminar os preços, escolher o modelo e confirmar o pedido. A página do documento a chama também, por documento.retomar, para o que não nasceu na hora.
Saída: {documento_id, tipo, porque} do documento que falta escrever, que a operação devolve em "escrever", e a tela manda para o programa que escreve (contato/tela_do_piloto.py, Fonte). Serve às
duas versões dele, porque aqui só se abre o documento. O texto chega pelas operações documento.*, como sempre.
- O estudo nasce quando há modelo e preços prontos, o que vier por último. O termo nasce quando a compra entra na etapa dele. Em obra o sistema não escreve nenhum dos dois.
- A ficha da compra guarda, em ficha["nascimento"][tipo], com que dados o texto foi pedido. Dado igual não abre outra versão, e por isso o segundo clique, ou a segunda pessoa, não escreve de novo.
- O texto que uma pessoa corrigiu vai para a versão nova como ela o deixou (`da_pessoa`, contato/documentos_do_processo.py). As tabelas da parte são do sistema, e vêm da escrita nova. Só o "Escrever tudo de novo", que é ordem dela, começa do zero.
- A falha aqui não desfaz o que a pessoa fez: a compra anda, e o documento nasce quando a página dele abrir.
Nasce desligado, pela chave de contato/escrita_da_compra.py. Desligado, `nascer` volta vazio sem ler o banco. Como se prova: tests/test_nascimento_do_documento.py.
"""
from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from contato import codigo_da_dotacao, compra_em_andamento, db, escrita_da_compra, estudo_dispensado, etapas_da_compra, forma_da_compra, obra, troca_do_dado, verba_da_compra
from contato.porta_do_cpf import para_o_log

TIPO_DA_ETAPA = {"estudo-tecnico": escrita_da_compra.ESTUDO, "termo-de-referencia": escrita_da_compra.TERMO}
COM_A_SECRETARIA = ("escrever", "escrevendo", "conferir", "corrigir")          # os momentos em que o texto ainda não foi enviado
ESPERA_DOS_PRECOS_S = 120                   # depois disso, a página do estudo não espera mais pelos preços: a conferência deles parou, e a pessoa não fica presa
O_QUE_MUDOU = {"forma": "a forma da compra mudou", "pedido": "o pedido mudou", "precos": "os preços mudaram", "estudo": "o estudo técnico mudou"}


def precos_prontos(compra: Mapping[str, Any]) -> bool:
    """O preparo passou por todos os itens. O item que ficou sem preço não segura: quem o resolve é a pessoa, na etapa dos preços."""
    itens = (compra.get("precos") or {}).get("itens") or []
    return bool(itens) and all(i.get("em") and not i.get("provisorio") for i in itens)


def _esperou(compra: Mapping[str, Any]) -> bool:
    return (datetime.fromisoformat(db.agora_iso()) - datetime.fromisoformat(compra["modelo"]["escolhida_em"])).total_seconds() > ESPERA_DOS_PRECOS_S


def _marca(dado: Any) -> str:
    return hashlib.sha256(json.dumps(dado, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:20]


def feito_com(compra: Mapping[str, Any], tipo: str) -> dict[str, str]:
    """A marca de cada dado que entra no texto. No pedido só conta o que a pessoa confirmou, e os preços só contam depois de prontos."""
    vale, pedido = forma_da_compra.da_compra(compra), compra.get("pedido") or {}
    ditos = [[k, pedido[k]["texto"]] for k in ("motivo", "entrega", "linha_do_plano") if (pedido.get(k) or {}).get("confirmado")]
    if (verba := pedido.get("dotacao") or {}).get("confirmado"):          # o código mora no campo, e o texto muda com ele sozinho. Só a natureza da despesa e o registro de preços mudam o que se escreve
        ditos.append(["dotacao", bool(verba.get("registro_de_precos")), sorted({c.natureza for c in map(codigo_da_dotacao.ler, verba_da_compra.codigos(verba)) if c})])
    ditos += [[v["item_id"], v["texto"]] for v in pedido.get("variacoes") or [] if v["confirmado"]]
    marcas = {"forma": _marca([vale["forma"], vale["motivo"]]), "pedido": _marca([ditos, [[i[k] for k in ("texto", "descricao", "quantidade", "unidade")] for i in compra["itens"]]])}
    if precos_prontos(compra):
        marcas["precos"] = _marca([[i["item_id"], i["unitario"], i["total"]] for i in compra["precos"]["itens"]])
    if tipo == escrita_da_compra.TERMO:
        estudo = compra["documentos"].get(escrita_da_compra.ESTUDO)
        marcas["estudo"] = _marca(estudo_dispensado.justificativa(compra) if estudo_dispensado.no_lugar_do_estudo(compra) else [estudo["id"], estudo.get("ultima")] if estudo else None)
    return marcas


def da_ficha(ficha: Mapping[str, Any] | None, tipo: str, documento_id: int) -> dict[str, Any]:
    """Como esta versão do documento nasceu, ou vazio na que é de antes desta peça."""
    dele = ((ficha or {}).get("nascimento") or {}).get(tipo) or {}
    return dict(dele) if dele.get("documento_id") == documento_id else {}


def linhas(v: db.Conexao, ids: list[int]) -> list[dict[str, Any]]:
    """As linhas de parte_do_documento com estes números, na ordem do documento."""
    return [dict(p) for p in v.execute(f"SELECT {troca_do_dado.COLUNAS_DA_PARTE} FROM parte_do_documento WHERE id = ANY(%s) ORDER BY ordem, id", (ids,)).fetchall()] if ids else []


def _corrigidas(a: db.Conexao, antes: Mapping[str, Any], nasceu: Mapping[str, Any]) -> list[int]:
    """As linhas do que as pessoas corrigiram na versão de antes. A que já tinha vindo de outra versão, e ninguém mexeu, continua sendo a primeira, que diz quem a escreveu e quando."""
    vindas = list(nasceu.get("da_pessoa") or [])
    if not antes["partes"]:          # a versão de antes nem chegou a ter partes
        return vindas
    igual = {(p["chave"], p["texto"]): p["id"] for p in linhas(a, vindas)}
    return [igual.get((p["chave"], p["texto"]), p["id"]) for p in troca_do_dado.partes_de_agora(a, antes["id"]) if p["por"] == "pessoa"]


def anotar(a: db.Conexao, usuario_id: int, compra: Mapping[str, Any], tipo: str, documento_id: int, *, porque: str = "", da_pessoa: list[int] | None = None) -> None:
    """Guarda na ficha com que dados a versão que acabou de abrir vai ser escrita."""
    processo_id = compra["processo"]["id"]
    ficha = {"regras": {}, "decide": {}, **troca_do_dado.ler_ficha(a, processo_id)[0]}
    ficha["nascimento"] = {**(ficha.get("nascimento") or {}), tipo: {"documento_id": documento_id, "feito_com": feito_com(compra, tipo), "porque": porque, "da_pessoa": da_pessoa or []}}
    troca_do_dado.inserir_ficha(a, processo_id, documento_id, usuario_id, "sistema", ficha, [])


def nascer_ja(a: db.Conexao, usuario_id: int, processo_id: int, cadastro: dict[str, Any], *, a_forma_mudou: bool = False, pela_pagina: bool = False) -> dict[str, Any] | None:
    """A conta, sem amparo para a falha. `a_forma_mudou` vale para o documento de antes desta peça, que não diz com que forma foi escrito."""
    if not escrita_da_compra.versao():
        return None
    compra = compra_em_andamento.completar(a, compra_em_andamento.ler_para_gravar(a, processo_id, cadastro))
    s = etapas_da_compra.situar(compra)
    tipo = TIPO_DA_ETAPA.get(s["etapa"])
    if tipo is None or s["momento"] not in COM_A_SECRETARIA or not obra.o_sistema_escreve(compra, tipo):
        return None
    antes, porque, da_pessoa = compra["documentos"].get(tipo), "", []
    if antes is None:
        if tipo == escrita_da_compra.ESTUDO and not precos_prontos(compra) and not (pela_pagina and _esperou(compra)):
            return None
    else:
        nasceu = da_ficha(troca_do_dado.ler_ficha(a, processo_id)[0], tipo, antes["id"])
        mudou = [k for k, v in feito_com(compra, tipo).items() if v != nasceu["feito_com"].get(k)] if nasceu else ["forma"] if a_forma_mudou else []
        if not mudou:
            return None
        if "forma" in mudou and estudo_dispensado.no_lugar_do_estudo(compra):          # sem estudo, o que muda no lugar dele é a justificativa, e ela mudou por causa da forma
            mudou = [k for k in mudou if k != "estudo"]
        porque, da_pessoa = " e ".join(O_QUE_MUDOU[k] for k in mudou), _corrigidas(a, antes, nasceu)
    from contato import documentos_do_processo  # ele lê a compra por compra_em_andamento, que chama este arquivo
    novo = documentos_do_processo.abrir_versao(a, usuario_id, processo_id, tipo)
    anotar(a, usuario_id, compra, tipo, novo["documento_id"], porque=porque, da_pessoa=da_pessoa)
    return {"documento_id": novo["documento_id"], "tipo": tipo, "porque": porque}


def nascer(a: db.Conexao, usuario_id: int, processo_id: int, cadastro: dict[str, Any] | None, **como: bool) -> dict[str, Any] | None:
    """O documento que falta escrever nesta etapa, já aberto, ou nada. A falha desfaz só o nascimento, e o que a pessoa gravou nesta transação continua."""
    if not escrita_da_compra.versao() or cadastro is None:
        return None
    try:
        with db.escrever(a):          # dentro da transação de quem chama é um ponto de volta
            return nascer_ja(a, usuario_id, processo_id, cadastro, **como)
    except Exception as erro:  # noqa: BLE001 - o texto espera a página abrir, e a compra não se perde
        print(para_o_log(f"[nascimento-do-documento] compra {processo_id}: {type(erro).__name__}"), file=sys.stderr, flush=True)
        return None


def cadastro_do_pedido(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any] | None:
    """Para quem grava o pedido (contato/complemento_do_pedido.py): o cadastro, lido antes da gravação, ou nada com a escrita nova desligada."""
    return compra_em_andamento.do_cadastro(con, usuario_id, processo_id) if escrita_da_compra.versao() else None


def com_quem_aprova(a: db.Conexao, processo_id: int, cadastro: dict[str, Any] | None) -> bool:
    """O estudo está com quem aprova, e o pedido não muda nesta hora: a pessoa leria um texto e assinaria outro."""
    s = etapas_da_compra.situar(compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)) if cadastro else {}
    return (s.get("etapa"), s.get("momento")) == ("estudo-tecnico", "aprovar")


def na_resposta(resposta: dict[str, Any], novo: dict[str, Any] | None) -> dict[str, Any]:
    """Sem documento novo, a resposta é a de sempre, letra por letra."""
    return {**resposta, "escrever": novo} if novo else resposta
