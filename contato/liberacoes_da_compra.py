"""As três liberações que vêm de fora da compra: se há dinheiro, o parecer do jurídico e a autorização da autoridade (27/12/2026).

Para que serve: os documentos já foram aprovados, cada um na sua etapa, e a compra só segue com o sim de quem está fora do setor de compras. No teste é o setor de compras quem
registra as três, em nome de cada um, com o dia e o número do papel que chegou.
Quando o parecer pede correções, entram mais duas no lugar do segundo parecer: a conferência das correções e o atestado do ordenador de despesas (migração 0077).
Entrada: de quem é a resposta, o que ela diz, o dia, o número, o texto e o arquivo. Processamento: `conferir` recusa o que falta e lê o tipo do arquivo pelos primeiros bytes, e não
pelo nome. Saída: os campos que compra_em_andamento.andar grava junto com o andamento, na mesma transação, e o arquivo de volta para quem vê a compra (`arquivo`).
As colunas e a tabela são da migração 0063.
"""
from __future__ import annotations

import base64
import binascii
from datetime import date
from typing import Any

from contato import acesso_do_piloto, db
from contato.processo_da_compra import ProcessoInvalido

# de quem é: {a resposta: a ação que ela é no andamento da compra}. A primeira é o sim
RESPOSTAS = {"orcamento": {"ha_dinheiro": "aprovou", "nao_ha_dinheiro": "devolveu"},
             "juridico": {"favoravel": "aprovou", "com_correcoes": "devolveu", "contrario": "devolveu"},
             "ressalvas": {"atendidas": "aprovou", "pendentes": "devolveu"}, "ordenador": {"atestado": "aprovou", "nao_atestado": "devolveu"},
             "autoridade": {"autorizada": "aprovou", "nao_autorizada": "devolveu"}}
CAMPOS = {"resposta", "dia", "numero", "texto", "arquivo"}
TAMANHO_DO_NUMERO, TAMANHO_DO_TEXTO, TAMANHO_DO_NOME, TAMANHO_DO_ARQUIVO = 60, 60_000, 160, 4_000_000
COMECO_DO_ARQUIVO = ((b"%PDF-", "application/pdf"), (b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"))


class LiberacaoInvalida(ProcessoInvalido):
    """Resposta de fora que veio sem o que precisa, ou com o que não cabe."""


def hoje() -> date:
    return date.fromisoformat(db.agora_iso()[:10])


def _curto(nome: str, valor: Any, maximo: int) -> str | None:
    if valor is not None and (not isinstance(valor, str) or len(valor.strip()) > maximo):
        raise LiberacaoInvalida(f"{nome} tem de ser um texto de até {maximo} caracteres")
    return (valor or "").strip() or None


def ler_arquivo(arquivo: Any) -> dict[str, Any] | None:
    """{nome, tipo, arquivo} do que a pessoa anexou. O tipo sai do conteúdo: um programa com nome de PDF é recusado."""
    if arquivo is None:
        return None
    if not isinstance(arquivo, dict) or set(arquivo) != {"nome", "base64"}:
        raise LiberacaoInvalida("o arquivo tem nome e conteúdo")
    nome = _curto("o nome do arquivo", arquivo["nome"], TAMANHO_DO_NOME)
    try:
        conteudo = base64.b64decode(arquivo["base64"], validate=True)
    except (binascii.Error, TypeError, ValueError):
        raise LiberacaoInvalida("o arquivo não chegou inteiro. Anexe de novo") from None
    tipo = next((t for comeco, t in COMECO_DO_ARQUIVO if conteudo.startswith(comeco)), None)
    if tipo is None or not nome:
        raise LiberacaoInvalida("o arquivo tem de ser um PDF ou uma foto em PNG ou JPG")
    if len(conteudo) > TAMANHO_DO_ARQUIVO:
        raise LiberacaoInvalida("o arquivo passa de 4 MB. Anexe um menor")
    return {"nome": nome, "tipo": tipo, "arquivo": conteudo}


def conferir(por: str, acao: str, liberacao: Any, motivo: str | None) -> dict[str, Any]:
    """{resposta, dia, numero, texto, arquivo} de uma liberação, já conferidos. Sem o que veio no papel não há registro, nem do sim nem do não: a regra
    mora aqui, e não na página, porque o envio direto não passa pela página."""
    vazia = {"resposta": None, "dia": None, "numero": None, "texto": None, "arquivo": None}
    if por not in RESPOSTAS or acao not in ("aprovou", "devolveu"):
        if liberacao is not None:
            raise LiberacaoInvalida("só a CCOAF, o jurídico, o ordenador de despesas e a autoridade dão liberação")
        return vazia
    if liberacao is None:
        raise LiberacaoInvalida("a resposta da CCOAF, do jurídico e da autoridade entra na página das três liberações, com o dia e o que veio no papel")
    if not isinstance(liberacao, dict) or set(liberacao) - CAMPOS:
        raise LiberacaoInvalida(f"a liberação leva só {sorted(CAMPOS)}")
    resposta = liberacao.get("resposta")
    if RESPOSTAS[por].get(resposta) != acao:
        raise LiberacaoInvalida("a resposta não é uma das que esta liberação tem")
    try:
        dia = date.fromisoformat(liberacao.get("dia") or "")
    except (TypeError, ValueError):
        raise LiberacaoInvalida("escreva o dia da resposta, como 31/12/2026") from None
    if dia > hoje():
        raise LiberacaoInvalida("o dia da resposta ainda não chegou")
    numero = _curto("o número", liberacao.get("numero"), TAMANHO_DO_NUMERO)
    texto, arquivo = _curto("o texto", liberacao.get("texto"), TAMANHO_DO_TEXTO), ler_arquivo(liberacao.get("arquivo"))
    if por == "orcamento" and acao == "aprovou" and not numero:
        raise LiberacaoInvalida("escreva o número da resposta da CCOAF")
    if resposta == "favoravel" and not (texto or arquivo):
        raise LiberacaoInvalida("anexe o parecer ou cole o texto dele")
    if resposta == "atestado" and not (texto or arquivo):
        raise LiberacaoInvalida("anexe o atestado ou escreva o nome e o cargo de quem assinou")
    if texto and motivo and texto == motivo.strip():
        texto = None                                    # o motivo já guarda o mesmo texto
    return {"resposta": resposta, "dia": dia.isoformat(), "numero": numero, "texto": texto, "arquivo": arquivo}


def guardar_arquivo(a: db.Conexao, andamento_id: int, processo_id: int, arquivo: dict[str, Any] | None) -> None:
    if arquivo:
        a.execute("INSERT INTO arquivo_da_liberacao (andamento_id, processo_id, nome, tipo, arquivo) VALUES (%s, %s, %s, %s, %s)",
                  (andamento_id, processo_id, arquivo["nome"], arquivo["tipo"], arquivo["arquivo"]))


def papeis(v: db.Conexao, processo_id: int) -> dict[str, dict[str, Any]]:
    """{número do andamento: {texto, arquivo}} do que veio junto com cada resposta. O conteúdo do arquivo só sai por `arquivo`."""
    return {str(l["id"]): {"texto": l["texto"], "arquivo": l["nome"]} for l in v.execute(
        "SELECT a.id, a.texto, f.nome FROM andamento_da_compra a LEFT JOIN arquivo_da_liberacao f ON f.andamento_id = a.id "
        "WHERE a.processo_id = %s AND (a.texto IS NOT NULL OR f.nome IS NOT NULL) ORDER BY a.id", (processo_id,)).fetchall()}


def arquivo(con: db.Conexao, usuario_id: int, processo_id: int, andamento_id: int) -> dict[str, str] | None:
    """O arquivo de uma liberação: {nome, tipo, base64}. None quando ele não existe ou é de uma compra que a pessoa não vê."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        l = v.execute("SELECT nome, tipo, arquivo FROM arquivo_da_liberacao WHERE andamento_id = %s AND processo_id = %s", (andamento_id, processo_id)).fetchone()
    return {"nome": l["nome"], "tipo": l["tipo"], "base64": base64.b64encode(bytes(l["arquivo"])).decode("ascii")} if l else None
