"""O Pronto para publicar: grava os números que só agora são obrigatórios e refaz a data da disputa (27/12/2026).

Entrada: o usuário do setor de compras, a compra com as três liberações dadas, e o que ele digitou: os números do edital, do processo e do pregão, o do processo no SEI e o que mais o edital
pedir. Processamento: contato/regras_da_publicacao.py põe cada valor no lugar dele, no edital e na minuta, e conta a data de novo. Tudo entra na mesma transação, ou nada entra.
Saída: a compra pronta para publicar. Quem muda um número depois passa pelo mesmo caminho, e o texto de antes continua guardado.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from contato import (
    acesso_do_piloto,
    compra_em_andamento,
    db,
    documentos_do_processo,
    etapas_da_compra,
    regras_da_publicacao,
    regras_do_edital,
)
from contato.compra_em_andamento import CAMPOS_DO_FIM, TAMANHO_DOS_CAMPOS, CompraInvalida
from contato.liberacoes_da_compra import hoje

ETAPA_NO_BANCO = etapas_da_compra.PARA_O_BANCO["pronto"]
TAMANHOS = {**CAMPOS_DO_FIM, "processo_no_sei": TAMANHO_DOS_CAMPOS["processo_no_sei"]}
MAXIMO_DE_FALTAS = 30


def _conferir(campos: Any, faltas: Any) -> tuple[dict[str, str], dict[str, str]]:
    if not isinstance(campos, dict) or set(campos) - set(TAMANHOS) or not all(isinstance(v, str) for v in campos.values()):
        raise CompraInvalida(f"os campos do fim da compra são {sorted(TAMANHOS)}")
    faltas = {} if faltas is None else faltas
    if not isinstance(faltas, dict) or len(faltas) > MAXIMO_DE_FALTAS or not all(isinstance(k, str) and isinstance(v, str) and len(v) <= 300 for k, v in faltas.items()):
        raise CompraInvalida("cada dado que falta no edital vai até 300 caracteres")
    limpos = {k: v.strip() for k, v in campos.items() if v.strip()}
    for campo, valor in limpos.items():
        if len(valor) > TAMANHOS[campo] or "[" in valor:
            raise CompraInvalida(f"{regras_da_publicacao.CAMPOS[campo][1] if campo in regras_da_publicacao.CAMPOS else 'o dia da disputa'} vai até {TAMANHOS[campo]} caracteres")
    if vazios := [regras_da_publicacao.CAMPOS[c][1] for c in regras_da_publicacao.OBRIGATORIOS if c not in limpos]:
        raise CompraInvalida(f"falta preencher {', '.join(vazios)}")
    return limpos, {k: v.strip() for k, v in faltas.items() if v.strip() and "[" not in v}


def _dia_escolhido(texto: str | None, minimo: regras_do_edital.Calendario) -> date | None:
    """A disputa pode abrir depois do primeiro dia que o decreto deixa, e nunca antes. Sem escolha, vale o primeiro."""
    if not texto:
        return None
    try:
        dia = date.fromisoformat(texto)
    except ValueError:
        raise CompraInvalida("escreva o dia da disputa como 31/12/2026") from None
    if dia < minimo.disputa:
        raise CompraInvalida(f"a disputa não pode abrir antes de {regras_do_edital.por_extenso(minimo.disputa)}, porque o decreto 973/2023 manda esperar {minimo.dias_uteis} dias úteis")
    if not regras_do_edital.e_dia_util(dia):
        raise CompraInvalida(f"{regras_do_edital.por_extenso(dia)} não é dia útil na prefeitura")
    return dia


def deixar_pronta(con: db.Conexao, usuario_id: int, processo_id: int, *, campos: Any, faltas: Any = None) -> dict[str, Any]:
    """Volta feito=False quando nada mudou desde a última gravação. O dia da disputa é contado do dia em que a pessoa grava, porque o edital não sai antes disso."""
    valores, outros = _conferir(campos, faltas)
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if usuario is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    if usuario.papel != "central":
        raise CompraInvalida(compra_em_andamento.SO_O_CENTRAL)
    cadastro = compra_em_andamento.do_cadastro(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = compra_em_andamento.completar(a, compra_em_andamento.ler_para_gravar(a, processo_id, cadastro))
        if etapas_da_compra.situar(compra)["etapa"] != "pronto":
            raise CompraInvalida("as três liberações ainda não saíram")
        partes = [{**p, "documento_id": d["id"]} for t in etapas_da_compra.DOCUMENTOS["edital"] if (d := compra["documentos"].get(t))
                  for p in a.execute(documentos_do_processo.PARTES_DE_AGORA, (d["id"],)).fetchall()]
        antes = {**compra["campos"].get("pronto", {}), **{k: v for k, v in compra["campos"].get("pedido", {}).items() if k == "processo_no_sei"}}
        minimo = regras_da_publicacao.calendario(compra["itens"], partes, hoje())
        c = regras_da_publicacao.calendario(compra["itens"], partes, hoje(), _dia_escolhido(valores.pop("dia_da_disputa", None), minimo))
        novas = [regras_da_publicacao.preencher(p, valores, antes, outros, c) for p in partes]
        if faltam := regras_da_publicacao.faltas(novas):
            raise CompraInvalida(f"o edital ainda espera {', '.join(faltam[:6])}")
        mudou = False
        for velha, nova in zip(partes, novas, strict=True):
            if (velha["texto"] or None, velha["quadros"]) != (nova["texto"], nova["quadros"]):
                documentos_do_processo._inserir(a, processo_id, nova["documento_id"], usuario_id, nova["por"], nova)
                mudou = True
        for campo, valor in {**valores, "dia_da_disputa": c.disputa.isoformat()}.items():
            if antes.get(campo) != valor:
                a.execute("INSERT INTO campo_da_compra (processo_id, etapa, campo, valor, usuario_id, gravado_em) VALUES (%s, %s, %s, %s, %s, %s)",
                          (processo_id, "pedido" if campo == "processo_no_sei" else "pronto", campo, valor, usuario_id, db.agora_iso()))
                mudou = True
        if mudou or not etapas_da_compra.numeros_gravados(compra):
            a.execute("INSERT INTO andamento_da_compra (processo_id, etapa, acao, por, depois_do_movimento, usuario_id, feito_em) VALUES (%s, %s, 'aprovou', 'compras', %s, %s, %s)",
                      (processo_id, ETAPA_NO_BANCO, compra["ultimo_movimento"], usuario_id, db.agora_iso()))
            mudou = True
        depois = etapas_da_compra.situar(compra_em_andamento.ler_para_gravar(a, processo_id, cadastro))
    return {"feito": mudou, "situacao": depois, "dia_da_disputa": c.disputa.isoformat()}
