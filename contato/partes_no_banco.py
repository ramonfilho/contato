"""Guarda no banco do piloto as partes de cada documento da compra e as devolve a quem busca (item 0.1.3, 19/12/2026).

Entrada: na gravação, a compra e, para cada documento dela, as partes que contato/partes_do_documento_da_compra.py separou (tipo,
páginas, título, segura ou duvidosa, motivo, o texto da parte) e a versão da regra que separou. Na busca, o usuário que o login
devolveu e a compra, com tipo e documento opcionais.
Processamento: a gravação é por lote e atômica (uma transação por chamada). A chave de cada parte é (compra, documento, ordem),
então gravar de novo o mesmo documento atualiza as mesmas linhas. O papel da função do banco não apaga linha: a gravação marca
todas as partes do documento como não vigentes e as que a separação nova traz voltam a valer, de modo que regra nova substitui a
separação antiga e a busca só vê a vigente. Cada linha guarda o md5 do texto gravado de que ela vale (migração 0028). Na leitura
diária (contato/depois_do_texto_novo.py) o pedido traz o md5 do texto novo: o documento sem partes ganha as partes, o documento
cujas partes vieram de outro texto tem as partes refeitas e o documento cujas partes já vieram deste texto fica intacto. A
separação que sai do lugar vai antes, inteira, para parte_do_documento_da_compra_substituida, na mesma transação. A busca
recusa o usuário que não está no cadastro.
Saída: na gravação, quantos documentos e partes entraram e quais documentos ficaram intactos ou foram refeitos. Na busca, as
partes vigentes em ordem de página, cada uma com a `situacao` escrita ("separacao segura" ou "separacao duvidosa: <motivo>"),
para a parte duvidosa nunca ir sem o aviso.
A tabela é da migração 0022 do banco do piloto (o md5 e a tabela das substituídas são da 0028), e as operações ficam na função do
banco (contato/lambdas/compras_banco.py).
"""
from __future__ import annotations

import re
from typing import Any

from contato import acesso_do_piloto, db
from contato.corte_na_gravacao import corta_para_gravar
from contato.partes_do_documento_da_compra import DUVIDOSA, SEGURA, TIPOS
from contato.porta_do_cpf import ponta_do_corte

MAXIMO_DE_DOCUMENTOS_POR_LOTE = 50
MAXIMO_DE_PARTES_POR_DOCUMENTO = 300
MAXIMO_DO_TEXTO_DA_PARTE = 1_500_000
MAXIMO_DO_TITULO = 300
MAXIMO_DO_MOTIVO = 300
MAXIMO_DA_VERSAO = 40
_TITULO_NO_MOTIVO = re.compile(r"cara de título dentro da parte, na página \d+: .{60}\Z", re.DOTALL)
CAMPOS_DA_PARTE = {"tipo", "pagina_inicial", "pagina_final", "titulo", "separacao", "motivo", "texto"}
CAMPOS_DO_DOCUMENTO = {"sequencial_documento", "versao_da_regra", "partes"}
MD5 = re.compile(r"^[0-9a-f]{32}$")


class EntradaInvalida(ValueError):
    """O pedido não segue o formato combinado, ou o usuário não está no cadastro."""


def _inteiro(valor: Any, nome: str, minimo: int) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < minimo:
        raise EntradaInvalida(f"{nome} tem de ser um inteiro a partir de {minimo}")
    return valor


def _texto_ou_nulo(valor: Any, nome: str, maximo: int) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise EntradaInvalida(f"{nome} tem de ser um texto")
    limpo = valor.replace("\x00", "").strip()
    return corta_para_gravar(limpo, maximo) or None


def _parte(p: Any) -> dict[str, Any]:
    if not isinstance(p, dict) or not {"tipo", "pagina_inicial", "pagina_final", "separacao", "texto"} <= set(p) or set(p) - CAMPOS_DA_PARTE:
        raise EntradaInvalida(f"toda parte traz so {sorted(CAMPOS_DA_PARTE)} (titulo e motivo podem faltar)")
    if p["tipo"] not in TIPOS:
        raise EntradaInvalida(f"tipo fora da lista: {list(TIPOS)}")
    if p["separacao"] not in (SEGURA, DUVIDOSA):
        raise EntradaInvalida("separacao tem de ser segura ou duvidosa")
    inicial = _inteiro(p["pagina_inicial"], "pagina_inicial", 1)
    final = _inteiro(p["pagina_final"], "pagina_final", inicial)
    motivo = _texto_ou_nulo(p.get("motivo"), "motivo", MAXIMO_DO_MOTIVO)
    if p["separacao"] == DUVIDOSA and motivo is None:
        raise EntradaInvalida("parte duvidosa tem de dizer o motivo da duvida")
    if not isinstance(p["texto"], str):
        raise EntradaInvalida("texto tem de ser um texto")
    texto = corta_para_gravar(p["texto"].replace("\x00", ""), MAXIMO_DO_TEXTO_DA_PARTE)
    return {"tipo": p["tipo"], "pagina_inicial": inicial, "pagina_final": final, "titulo": _texto_ou_nulo(p.get("titulo"), "titulo", MAXIMO_DO_TITULO),
            "separacao": p["separacao"], "motivo": motivo if p["separacao"] == DUVIDOSA else None, "texto": texto}


def gravar(con: db.Conexao, *, chave_compra: str, documentos: list[dict[str, Any]]) -> dict[str, Any]:
    """Guarda em lote as partes dos documentos de uma compra. Cada documento traz sequencial_documento, versao_da_regra e partes.
    Documento que não está em documento_da_compra recusa o lote inteiro, sem gravar nada. Cada linha guarda em md5_do_texto o md5
    do texto gravado do documento naquela hora (nulo quando o documento ainda não tem texto).

    md5_do_texto (opcional em cada documento, 19/12/2026, a separação na leitura diária): o md5 do texto de que as partes saíram. Ele
    tem de ser o do texto gravado do documento, senão o lote inteiro é recusado. Com ele, dentro da mesma transação:
    1- o documento sem parte vigente ganha as partes.
    2- o documento cujas partes vigentes vieram de outro texto (md5_do_texto diferente ou nulo) tem as partes refeitas e volta em
       `refeitos`.
    3- o documento cujas partes vigentes já vieram deste texto fica intacto, sem nenhuma linha mudada, e volta em `intactos`.
    Nos casos 1 e 2, as linhas que o documento já tinha (vigentes ou não) vão antes, inteiras, para
    parte_do_documento_da_compra_substituida, com a hora da troca e o md5 do texto novo. Sem md5_do_texto (a carga do Mac) a
    gravação substitui a separação do documento, como antes."""
    if not isinstance(chave_compra, str) or not chave_compra:
        raise EntradaInvalida("chave_compra tem de ser um texto")
    if not isinstance(documentos, list) or not 1 <= len(documentos) <= MAXIMO_DE_DOCUMENTOS_POR_LOTE:
        raise EntradaInvalida(f"documentos tem de ser uma lista de 1 a {MAXIMO_DE_DOCUMENTOS_POR_LOTE}")
    limpos = []
    for d in documentos:
        if not isinstance(d, dict) or not CAMPOS_DO_DOCUMENTO <= set(d) <= CAMPOS_DO_DOCUMENTO | {"md5_do_texto"}:
            raise EntradaInvalida("todo documento traz sequencial_documento, versao_da_regra e partes e, se quiser, md5_do_texto")
        versao = _texto_ou_nulo(d["versao_da_regra"], "versao_da_regra", MAXIMO_DA_VERSAO)
        if versao is None:
            raise EntradaInvalida("versao_da_regra tem de ser um texto")
        if not isinstance(d["partes"], list) or len(d["partes"]) > MAXIMO_DE_PARTES_POR_DOCUMENTO:
            raise EntradaInvalida(f"partes tem de ser uma lista de ate {MAXIMO_DE_PARTES_POR_DOCUMENTO}")
        md5 = d.get("md5_do_texto")
        if md5 is not None and (not isinstance(md5, str) or not MD5.fullmatch(md5)):
            raise EntradaInvalida("md5_do_texto tem de ter 32 caracteres de 0 a 9 e de a a f")
        limpos.append({"sequencial": _inteiro(d["sequencial_documento"], "sequencial_documento", 0), "versao": versao, "md5": md5,
                       "partes": [_parte(p) for p in d["partes"]]})
    if len({d["sequencial"] for d in limpos}) != len(limpos):
        raise EntradaInvalida("o mesmo documento aparece duas vezes no lote")
    agora = db.agora_iso()
    total, gravados, intactos, refeitos = 0, 0, [], []
    with db.escrever(con):
        for d in limpos:
            chave_do_documento = (chave_compra, d["sequencial"])
            if con.execute("SELECT 1 FROM documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s",
                           chave_do_documento).fetchone() is None:
                raise EntradaInvalida(f"o documento {d['sequencial']} nao esta em documento_da_compra: grave a compra antes das partes")
            texto = con.execute("SELECT md5(texto) AS md5 FROM texto_do_documento_da_compra WHERE chave_compra = %s "
                                "AND sequencial_documento = %s", chave_do_documento).fetchone()
            md5_gravado = texto["md5"] if texto else None
            if d["md5"] is not None:
                if d["md5"] != md5_gravado:
                    raise EntradaInvalida(f"o documento {d['sequencial']}: as partes nao vem do texto gravado (o md5 nao confere)")
                de_quais_textos = {l["md5_do_texto"] for l in con.execute(
                    "SELECT DISTINCT md5_do_texto FROM parte_do_documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s "
                    "AND vigente", chave_do_documento).fetchall()}
                if de_quais_textos == {md5_gravado}:
                    intactos.append(d["sequencial"])
                    continue
                if de_quais_textos:
                    refeitos.append(d["sequencial"])
                con.execute(
                    "INSERT INTO parte_do_documento_da_compra_substituida (chave_compra, sequencial_documento, ordem, tipo, pagina_inicial, "
                    "pagina_final, titulo, separacao, motivo, texto, versao_da_regra, vigente, gravado_em, md5_do_texto, substituida_em, "
                    "md5_do_texto_novo) SELECT chave_compra, sequencial_documento, ordem, tipo, pagina_inicial, pagina_final, titulo, "
                    "separacao, motivo, texto, versao_da_regra, vigente, gravado_em, md5_do_texto, %s, %s FROM parte_do_documento_da_compra "
                    "WHERE chave_compra = %s AND sequencial_documento = %s ORDER BY ordem", (agora, md5_gravado, *chave_do_documento))
            gravados += 1
            con.execute("UPDATE parte_do_documento_da_compra SET vigente = FALSE WHERE chave_compra = %s AND sequencial_documento = %s",
                        chave_do_documento)
            for ordem, p in enumerate(d["partes"], 1):
                con.execute(
                    "INSERT INTO parte_do_documento_da_compra (chave_compra, sequencial_documento, ordem, tipo, pagina_inicial, pagina_final, "
                    "titulo, separacao, motivo, texto, versao_da_regra, vigente, gravado_em, md5_do_texto) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, %s) "
                    "ON CONFLICT (chave_compra, sequencial_documento, ordem) DO UPDATE SET tipo = EXCLUDED.tipo, "
                    "pagina_inicial = EXCLUDED.pagina_inicial, pagina_final = EXCLUDED.pagina_final, titulo = EXCLUDED.titulo, "
                    "separacao = EXCLUDED.separacao, motivo = EXCLUDED.motivo, texto = EXCLUDED.texto, "
                    "versao_da_regra = EXCLUDED.versao_da_regra, vigente = TRUE, gravado_em = EXCLUDED.gravado_em, "
                    "md5_do_texto = EXCLUDED.md5_do_texto",
                    (chave_compra, d["sequencial"], ordem, p["tipo"], p["pagina_inicial"], p["pagina_final"], p["titulo"],
                     p["separacao"], p["motivo"], p["texto"], d["versao"], agora, md5_gravado))
                total += 1
    return {"chave_compra": chave_compra, "documentos": gravados, "partes": total, "intactos": intactos, "refeitos": refeitos}


def situacao_escrita(separacao: str, motivo: str | None) -> str:
    """A frase que acompanha a parte: a duvidosa nunca sai sem dizer que é duvidosa e por quê."""
    if separacao == SEGURA:
        return "separacao segura"
    return f"separacao duvidosa: {motivo or 'motivo nao registrado'}"


def _motivo_sem_ponta(motivo: str | None) -> str | None:
    """O motivo gravado até 24/12/2026 pode acabar num título cortado em 60 letras antes da regra do CPF."""
    achou = _TITULO_NO_MOTIVO.search(motivo or "")
    return ponta_do_corte(motivo) if achou else motivo


def buscar(con: db.Conexao, usuario_id: int, *, chave_compra: str, tipo: str | None = None,
           sequencial_documento: int | None = None, com_texto: bool = True) -> dict[str, Any]:
    """As partes vigentes de uma compra, em ordem de documento e de página. `tipo` e `sequencial_documento` filtram.
    Usuário fora do cadastro é recusado. Com com_texto falso a lista vem sem o texto, para escolher a parte antes de lê-la."""
    if acesso_do_piloto.usuario_por_id(con, usuario_id) is None:
        raise EntradaInvalida("usuario fora do cadastro")
    if not isinstance(chave_compra, str) or not chave_compra:
        raise EntradaInvalida("chave_compra tem de ser um texto")
    if tipo is not None and tipo not in TIPOS:
        raise EntradaInvalida(f"tipo fora da lista: {list(TIPOS)}")
    if sequencial_documento is not None:
        _inteiro(sequencial_documento, "sequencial_documento", 0)
    linhas = con.execute(
        "SELECT sequencial_documento, ordem, tipo, pagina_inicial, pagina_final, titulo, separacao, motivo, versao_da_regra, "
        "CASE WHEN %s THEN texto END AS texto FROM parte_do_documento_da_compra WHERE chave_compra = %s AND vigente "
        "AND (%s::text IS NULL OR tipo = %s) AND (%s::integer IS NULL OR sequencial_documento = %s) "
        "ORDER BY sequencial_documento, ordem", (com_texto, chave_compra, tipo, tipo, sequencial_documento, sequencial_documento)).fetchall()
    return {"chave_compra": chave_compra, "partes": [{**dict(l), "motivo": _motivo_sem_ponta(l["motivo"]), "situacao": situacao_escrita(l["separacao"], _motivo_sem_ponta(l["motivo"]))} for l in linhas]}
