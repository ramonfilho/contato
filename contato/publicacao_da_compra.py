"""O Pronto para publicar: grava os números que só agora são obrigatórios e refaz a data da disputa (27/12/2026).

Entrada: o usuário do setor de compras, a compra com as três liberações dadas, e o que ele digitou: os números do edital, do processo e do pregão, o do processo no SEI e o que mais o edital
pedir. Processamento: contato/regras_da_publicacao.py põe cada valor no lugar dele, no edital e na minuta, e conta a data de novo. Tudo entra na mesma transação, ou nada entra.
Saída: a compra pronta para publicar. Quem muda um número depois passa pelo mesmo caminho, que preenche de novo o texto aprovado, e não o texto já preenchido. Na primeira vez fica gravado
até que linha de parte_do_documento vai o texto aprovado (o campo ultima_parte_aprovada). Depois disso ninguém mais corrige os documentos, e o que vem adiante é só preenchimento.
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
    troca_do_dado,
)
from contato.compra_em_andamento import CAMPOS_DO_FIM, TAMANHO_DOS_CAMPOS, CompraInvalida
from contato.liberacoes_da_compra import hoje

ETAPA_NO_BANCO = etapas_da_compra.PARA_O_BANCO["pronto"]
TAMANHOS = {**CAMPOS_DO_FIM, "processo_no_sei": TAMANHO_DOS_CAMPOS["processo_no_sei"]}
MAXIMO_DE_FALTAS = 30
APROVADA = "ultima_parte_aprovada"
# quem promove as próprias licitações (Decreto 973/2023, artigo 3º, II), pelo slug da secretaria. As das outras são do setor de compras, e uma compra de uma delas serve de exemplo para todas
LICITAM_AS_PROPRIAS = (("saude",), ("obras", "servicos-urbanos"), ("meio-ambiente-e-desenvolvimento-sustentavel",), ("fundacao-de-ensino-de-contagem",), ("transcon",))


def pregoeiro_de_antes(v: db.Conexao, processo_id: int, secretaria: str) -> str:
    """O nome gravado na última compra de quem licita, e não de quem pede: é uma sugestão, e a pessoa troca. O Decreto 973/2023, artigo 11, I, pede a designação no processo, e não uma nova por
    compra. `secretaria` é o slug da que pede."""
    da_casa = next((c for c in LICITAM_AS_PROPRIAS if secretaria in c), None)
    onde, valor = ("s.slug = ANY(%s)", list(da_casa)) if da_casa else ("s.slug <> ALL(%s)", [x for c in LICITAM_AS_PROPRIAS for x in c])
    linha = v.execute("SELECT c.valor FROM campo_da_compra c JOIN processo p ON p.id = c.processo_id JOIN secretaria s ON s.id = p.secretaria_id WHERE c.etapa = 'pronto' AND c.campo = 'pregoeiro' "
                      f"AND strpos(c.valor, '[') = 0 AND {onde} AND p.id <> %s ORDER BY c.id DESC LIMIT 1", (valor, processo_id)).fetchone()
    return linha["valor"] if linha else ""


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
    return limpos, {k: v.strip() for k, v in faltas.items() if v.strip() and "[" not in v}


def _partes(a: db.Conexao, compra: dict[str, Any], ate: int | None = None) -> list[dict[str, Any]]:
    """As partes do edital e da minuta, as de agora ou como eram até a linha `ate`."""
    return [{**p, "documento_id": d["id"]} for t in etapas_da_compra.DOCUMENTOS["edital"] if (d := compra["documentos"].get(t)) for p in a.execute(
        *((documentos_do_processo.PARTES_DE_AGORA, (d["id"],)) if ate is None else (documentos_do_processo.PARTES_ATE, (d["id"], ate)))).fetchall()]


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
        if vazios := [regras_da_publicacao.CAMPOS[c][1] for c in regras_da_publicacao.obrigatorios(compra) if c not in valores]:
            raise CompraInvalida(f"falta preencher {', '.join(vazios)}")
        com_disputa = regras_da_publicacao.obrigatorios(compra) == regras_da_publicacao.OBRIGATORIOS
        antes = {**compra["campos"].get("pronto", {}), **{k: v for k, v in compra["campos"].get("pedido", {}).items() if k == "processo_no_sei"}}
        partes = _partes(a, compra)
        aprovadas = _partes(a, compra, int(antes[APROVADA])) if APROVADA in antes else [regras_da_publicacao.com_os_outros(p, outros) for p in partes]
        minimo = regras_da_publicacao.calendario(compra["itens"], aprovadas, hoje())
        c = regras_da_publicacao.calendario(compra["itens"], aprovadas, hoje(), _dia_escolhido(valores.pop("dia_da_disputa", None), minimo))
        novas = [regras_da_publicacao.preencher(p, {**antes, **valores}, c) for p in aprovadas]
        if faltam := regras_da_publicacao.faltas(novas):
            raise CompraInvalida(f"o edital ainda espera {', '.join(faltam[:6])}")

        def gravar(de: list[dict[str, Any]], para: list[dict[str, Any]]) -> list[int]:
            """O número da linha em que cada parte ficou. A que não mudou continua na dela."""
            return [d["id"] if (d["texto"] or None, d["quadros"]) == (p["texto"], p["quadros"]) else troca_do_dado.inserir_parte(a, processo_id, p["documento_id"], usuario_id, p["por"], p)
                    for d, p in zip(de, para, strict=True)]

        if APROVADA not in antes:
            valores[APROVADA] = str(max(gravar(partes, aprovadas), default=0))
            partes = aprovadas
        mudou = gravar(partes, novas) != [p["id"] for p in partes]
        for campo, valor in {**valores, **({"dia_da_disputa": c.disputa.isoformat()} if com_disputa else {})}.items():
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
