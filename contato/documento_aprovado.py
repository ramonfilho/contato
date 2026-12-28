"""O documento aprovado, guardado como saiu (migração 0073, 28/12/2026). Ele não muda quando a conta de quem o fez é apagada, nem quando o modelo do documento muda.

Entrada: a compra que acabou de ser aprovada, ou o documento aprovado que alguém baixa.
Processamento: o gatilho do banco já gravou, junto da aprovação, quem pediu, quem assina e quem aprovou. Aqui o PDF é escrito uma vez, pelo mesmo programa do botão de baixar
(contato/baixar_documentos.py), e entra nessa linha com a impressão digital (sha256). Se ele falhar na aprovação, ela vale do mesmo jeito, e o primeiro download o guarda.
Saída: os bytes guardados, sempre os mesmos. Sem linha guardada (o rascunho, ou a compra depois da saída dos dados do teste), volta None, e a tela escreve o PDF na hora.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
from typing import Any

from contato import acesso_do_piloto, db

REGISTRO = logging.getLogger(__name__)
TAMANHO_MAXIMO = 4_000_000          # bytes. O mesmo teto do arquivo da liberação, porque a resposta da nuvem para em 6 MB
_A_ULTIMA_DE_CADA = ("SELECT DISTINCT ON (d.tipo) d.id, d.tipo, d.aprovacao_id, d.pediu, d.pediu_em, d.assina, d.aprovou, d.aprovou_em, d.arquivo IS NOT NULL AS guardado "
                     "FROM documento_aprovado d JOIN andamento_da_compra a ON a.id = d.envio_id WHERE a.processo_id = %s ORDER BY d.tipo, d.id DESC")


def _linhas(con: db.Conexao, usuario_id: int, processo_id: int) -> list[dict[str, Any]]:
    """A linha mais nova de cada documento da compra que a pessoa vê."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        return v.execute(_A_ULTIMA_DE_CADA, (processo_id,)).fetchall()


def assinaturas(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, dict[str, Any]]:
    """{tipo: quem pediu, quem assina e quem aprovou} do que já não segue o cadastro: o aprovado, e o enviado por uma conta que foi apagada antes da resposta."""
    linhas = _linhas(con, usuario_id, processo_id)
    contas = [l["assina"]["conta"] for l in linhas if l["assina"].get("conta")]
    apagadas = {l["id"] for l in con.execute("SELECT id FROM usuario WHERE apagada_em IS NOT NULL AND id = ANY(%s)", (contas,)).fetchall()}
    return {l["tipo"]: {k: l[k] for k in ("pediu", "pediu_em", "assina", "aprovou", "aprovou_em")} for l in linhas
            if l["aprovacao_id"] is not None or l["assina"].get("conta") in apagadas}


def _como_na_tela(valor: Any) -> Any:
    """O valor como a tela o recebe: a nuvem manda a resposta em JSON, com o número decimal como número comum."""
    return json.loads(json.dumps(valor, default=float))


class _DoBanco:
    """O que o botão de baixar pede à tela, lido direto do banco."""

    def __init__(self, con: db.Conexao) -> None:
        self.con = con

    def aprovado(self, *_: Any) -> None:
        return None          # é daqui que sai o arquivo que ainda não existe

    def precos(self, usuario_id: int, processo_id: int) -> Any:
        from contato import empresas_consultadas
        return _como_na_tela(empresas_consultadas.pesquisa(self.con, usuario_id, processo_id, procura=False))

    def documento(self, usuario_id: int, processo_id: int, tipo: str) -> Any:
        from contato import documentos_do_processo
        return _como_na_tela(documentos_do_processo.ler(self.con, usuario_id, processo_id, tipo=tipo))


def guardar(con: db.Conexao, usuario_id: int, processo_id: int) -> int:
    """Escreve o PDF de cada documento aprovado que ainda não tem arquivo, e diz quantos guardou. Um erro aqui fica no registro da função e não desfaz a aprovação."""
    faltam = [l for l in _linhas(con, usuario_id, processo_id) if l["aprovacao_id"] is not None and not l["guardado"]]
    if not faltam:
        return 0
    from contato import baixar_documentos, compra_em_andamento
    from contato import documento_em_pdf as papel
    guardados = 0
    try:
        compra = _como_na_tela(compra_em_andamento.ler(con, usuario_id, processo_id))
        cascata = _como_na_tela(acesso_do_piloto.cascata(con, usuario_id))
    except Exception:
        REGISTRO.exception("o documento aprovado da compra %s fica para o primeiro download", processo_id)
        return 0
    for linha in faltam:
        try:
            if compra is None or not papel.e_aprovado(compra, linha["tipo"]):
                continue
            pdf = baixar_documentos._um(_DoBanco(con), usuario_id, compra, cascata, linha["tipo"])
            if pdf and len(pdf) <= TAMANHO_MAXIMO:      # quem chegou antes guardou o dele, e o de agora não entra
                guardados += con.execute("UPDATE documento_aprovado SET arquivo = %s, impressao_digital = %s, guardado_em = now() WHERE id = %s AND arquivo IS NULL",
                                         (pdf, hashlib.sha256(pdf).hexdigest(), linha["id"])).rowcount
        except Exception:
            REGISTRO.exception("o documento %s aprovado da compra %s fica para o primeiro download", linha["tipo"], processo_id)
    return guardados


def aprovado(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str) -> dict[str, Any] | None:
    """{"arquivo" em base64, "impressao_digital"} do documento aprovado que a pessoa vê, ou None. O que ainda não tem arquivo é guardado agora."""
    for tentar in (True, False):
        with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
            linha = v.execute("SELECT d.arquivo, d.impressao_digital FROM documento_aprovado d JOIN andamento_da_compra a ON a.id = d.envio_id "
                              "WHERE a.processo_id = %s AND d.tipo = %s AND d.aprovacao_id IS NOT NULL ORDER BY d.id DESC LIMIT 1", (processo_id, tipo)).fetchone()
        if linha is None or linha["arquivo"] is not None or not tentar:
            break
        guardar(con, usuario_id, processo_id)
    return {"arquivo": base64.b64encode(linha["arquivo"]).decode("ascii"), "impressao_digital": linha["impressao_digital"]} if linha and linha["arquivo"] is not None else None
