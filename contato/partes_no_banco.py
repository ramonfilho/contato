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
recusa o usuário que não está no cadastro. O arquivo que não fala do objeto da compra é de outra compra, e as partes dele são guardadas como duvidosas: quem separa na nuvem
não sabe o objeto, e o banco sabe (25/12/2026).
A leitura diária não mexe no documento cujo texto não mudou, nem quando a regra muda. Quem leva a regra nova ao que já estava separado é
`refazer` (24/12/2026): ela separa de novo, a partir do texto que o banco guarda, os documentos cujas partes vieram de uma versão mais velha,
um lote por chamada, sem ir ao portal nem repetir a leitura de imagem.
Saída: na gravação, quantos documentos e partes entraram e quais documentos ficaram intactos ou foram refeitos. Na busca, as
partes vigentes em ordem de página, cada uma com a `situacao` escrita ("separacao segura" ou "separacao duvidosa: <motivo>"),
para a parte duvidosa nunca ir sem o aviso, e com `vale`, que diz qual usar quando a compra tem o mesmo documento mais de uma vez.
No `refazer`, quantos documentos a chamada conferiu e quantos ainda faltam.
A tabela é da migração 0022 do banco do piloto (o md5 e a tabela das substituídas são da 0028), e as operações ficam na função do
banco (contato/lambdas/compras_banco.py).
"""
from __future__ import annotations

import re
import sys
from typing import Any

from contato import acesso_do_piloto, correcao_das_partes, db, parte_que_vale
from contato import partes_do_documento_da_compra as regra
from contato.documentos_da_compra import MAXIMO_DO_TEXTO
from contato.partes_do_documento_da_compra import DUVIDOSA, SEGURA, TIPOS
from contato.porta_do_cpf import para_o_log

MAXIMO_DE_DOCUMENTOS_POR_LOTE = 50
MAXIMO_DE_PARTES_POR_DOCUMENTO = 300
MAXIMO_DO_TEXTO_DA_PARTE = 1_500_000
MAXIMO_DO_TITULO = 300
MAXIMO_DO_MOTIVO = 300
MAXIMO_DA_VERSAO = 40
CAMPOS_DA_PARTE = {"tipo", "pagina_inicial", "pagina_final", "titulo", "separacao", "motivo", "texto"}
CAMPOS_DO_DOCUMENTO = {"sequencial_documento", "versao_da_regra", "partes"}
MD5 = re.compile(r"^[0-9a-f]{32}$")
# 2 milhões de letras por chamada de `refazer`. No ensaio inteiro no Mac (25/12/2026: 871 textos, 140 milhões de letras) foram 76 chamadas em 62 s, e a
# mais demorada levou 0,94 s. Mesmo com a função do banco 20 vezes mais lenta que o Mac, ela acaba em 19 s, dentro dos 30 s da função.
LETRAS_POR_CHAMADA = 2_000_000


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
    return limpo[:maximo] or None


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
    texto = p["texto"].replace("\x00", "")[:MAXIMO_DO_TEXTO_DA_PARTE]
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
    objeto, fracao = _objeto_da_compra(con, chave_compra)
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
                _guardar_a_antiga(con, chave_do_documento, agora, md5_gravado)
            gravados += 1
            total += _por_no_lugar(con, chave_do_documento, _conferidas_com_o_objeto(con, chave_do_documento, d["partes"], objeto, fracao), d["versao"], agora, md5_gravado)
    return {"chave_compra": chave_compra, "documentos": gravados, "partes": total, "intactos": intactos, "refeitos": refeitos}


def _objeto_da_compra(con: db.Conexao, chave_compra: str) -> tuple[str | None, float]:
    """O objeto da compra e quanto dele o arquivo tem de trazer: menos na compra que veio da busca em outros órgãos."""
    linha = con.execute("SELECT objeto, origem FROM compra_publicada_do_orgao WHERE chave_origem = %s", (chave_compra,)).fetchone()
    if linha is None:
        return None, regra.FRACAO_DO_OBJETO
    return linha["objeto"], regra.FRACAO_DO_OBJETO_DE_FORA if linha["origem"] == "busca_fora" else regra.FRACAO_DO_OBJETO


def _conferidas_com_o_objeto(con: db.Conexao, documento: tuple[str, int], partes: list[dict[str, Any]], objeto: str | None, fracao: float) -> list[dict[str, Any]]:
    """As partes seguras de um arquivo que não fala do objeto da compra passam a duvidosas. O contrato assinado de fora (a busca em outros órgãos) fica como veio."""
    if not objeto or not any(p["separacao"] == SEGURA and p["tipo"] != regra.CONTRATO for p in partes):
        return partes
    linha = con.execute("SELECT texto FROM texto_do_documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s", documento).fetchone()
    motivo = regra.de_outra_compra(objeto, linha["texto"], fracao) if linha and linha["texto"] else None
    return partes if motivo is None else [{**p, "separacao": DUVIDOSA, "motivo": motivo} if p["separacao"] == SEGURA and p["tipo"] != regra.CONTRATO else p for p in partes]


def _guardar_a_antiga(con: db.Conexao, documento: tuple[str, int], agora: str, md5_novo: str | None) -> None:
    """As linhas que o documento já tinha, vigentes ou não, vão inteiras para as substituídas, com a hora da troca."""
    con.execute(
        "INSERT INTO parte_do_documento_da_compra_substituida (chave_compra, sequencial_documento, ordem, tipo, pagina_inicial, "
        "pagina_final, titulo, separacao, motivo, texto, versao_da_regra, vigente, gravado_em, md5_do_texto, substituida_em, "
        "md5_do_texto_novo) SELECT chave_compra, sequencial_documento, ordem, tipo, pagina_inicial, pagina_final, titulo, "
        "separacao, motivo, texto, versao_da_regra, vigente, gravado_em, md5_do_texto, %s, %s FROM parte_do_documento_da_compra "
        "WHERE chave_compra = %s AND sequencial_documento = %s ORDER BY ordem", (agora, md5_novo, *documento))


def _por_no_lugar(con: db.Conexao, documento: tuple[str, int], partes: list[dict[str, Any]], versao: str, agora: str, md5_do_texto: str | None) -> int:
    """As partes novas passam a ser as vigentes do documento. Devolve quantas são."""
    con.execute("UPDATE parte_do_documento_da_compra SET vigente = FALSE WHERE chave_compra = %s AND sequencial_documento = %s", documento)
    for ordem, p in enumerate(partes, 1):
        con.execute(
            "INSERT INTO parte_do_documento_da_compra (chave_compra, sequencial_documento, ordem, tipo, pagina_inicial, pagina_final, "
            "titulo, separacao, motivo, texto, versao_da_regra, vigente, gravado_em, md5_do_texto) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, %s) "
            "ON CONFLICT (chave_compra, sequencial_documento, ordem) DO UPDATE SET tipo = EXCLUDED.tipo, "
            "pagina_inicial = EXCLUDED.pagina_inicial, pagina_final = EXCLUDED.pagina_final, titulo = EXCLUDED.titulo, "
            "separacao = EXCLUDED.separacao, motivo = EXCLUDED.motivo, texto = EXCLUDED.texto, "
            "versao_da_regra = EXCLUDED.versao_da_regra, vigente = TRUE, gravado_em = EXCLUDED.gravado_em, "
            "md5_do_texto = EXCLUDED.md5_do_texto",
            (*documento, ordem, p["tipo"], p["pagina_inicial"], p["pagina_final"], p["titulo"], p["separacao"], p["motivo"], p["texto"],
             versao, agora, md5_do_texto))
    return len(partes)


# O documento com texto guardado cujas partes vieram de uma regra mais velha. O contrato de fora é uma parte só, que a separação não faz, e fica.
_DE_REGRA_VELHA = (
    "FROM texto_do_documento_da_compra t WHERE EXISTS (SELECT 1 FROM parte_do_documento_da_compra p WHERE p.chave_compra = t.chave_compra "
    "AND p.sequencial_documento = t.sequencial_documento AND p.vigente AND p.versao_da_regra ~ '^[0-9]{1,6}$' AND p.versao_da_regra::integer < %s) "
    "AND NOT EXISTS (SELECT 1 FROM parte_do_documento_da_compra p WHERE p.chave_compra = t.chave_compra "
    "AND p.sequencial_documento = t.sequencial_documento AND p.vigente AND p.tipo = 'contrato')")
_CAMPOS_COMPARADOS = ("tipo", "pagina_inicial", "pagina_final", "titulo", "separacao", "motivo", "texto")


def refazer(con: db.Conexao, letras_por_chamada: int = LETRAS_POR_CHAMADA) -> dict[str, Any]:
    """Separa de novo, pela regra de hoje e a partir do texto guardado, os documentos separados por uma regra mais velha. Um lote por chamada, em
    ordem de chave, até `letras_por_chamada`, e sempre pelo menos um documento.

    O documento em que a regra nova dá as mesmas partes só tem a versão atualizada, sem regravar texto. No que muda, a separação antiga vai
    inteira para as substituídas, como em `gravar`. A conta é feita fora da transação, que é uma por documento: a chamada que cai no meio não
    perde os prontos, e a seguinte continua. Fica com a separação que tinha, e conta em recusados, o documento cujo texto mudou entre a leitura e a
    gravação, o que passa de MAXIMO_DE_PARTES_POR_DOCUMENTO e o que dá erro na separação, que não para os outros. O texto que parou no teto e não
    estava marcado como cortado ganha a marca aqui.
    Saída: documentos (postos na regra de hoje por esta chamada), mudaram, iguais, recusados, marcados_como_cortados, letras e faltam."""
    versao = regra.VERSAO_DA_REGRA
    numero = int(versao)
    r = {"documentos": 0, "mudaram": 0, "iguais": 0, "recusados": 0, "marcados_como_cortados": 0, "letras": 0}
    for k in con.execute(f"SELECT t.chave_compra, t.sequencial_documento, t.caracteres AS letras {_DE_REGRA_VELHA} ORDER BY 1, 2", (numero,)).fetchall():
        if r["documentos"] and r["letras"] + int(k["letras"]) > letras_por_chamada:
            break
        chave = (k["chave_compra"], int(k["sequencial_documento"]))
        linha = con.execute("SELECT texto, md5(texto) AS md5 FROM texto_do_documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s",
                            chave).fetchone()
        cortado = regra.parou_no_teto(linha["texto"], MAXIMO_DO_TEXTO)
        objeto, fracao = _objeto_da_compra(con, chave[0])
        r["letras"] += int(k["letras"])
        try:
            novas = [_parte({**p.como_dicionario(), "texto": regra.texto_da_parte(linha["texto"], p)})
                     for p in correcao_das_partes.separar_documento(*chave, linha["texto"], cortado=cortado, objeto=objeto, fracao=fracao)]
        except Exception as erro:  # noqa: BLE001 - um documento que falha não para os outros, e o nome dele vai para o log
            print(para_o_log(f"[partes] {chave[0]}/{chave[1]} ficou com a separacao antiga: {type(erro).__name__}"), file=sys.stderr, flush=True)
            novas = None
        if novas is None or len(novas) > MAXIMO_DE_PARTES_POR_DOCUMENTO:
            r["recusados"] += 1   # fica com a separação que tinha
            continue
        velhas = [{c: l[c] for c in _CAMPOS_COMPARADOS} for l in con.execute(
            f"SELECT {', '.join(_CAMPOS_COMPARADOS)} FROM parte_do_documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s AND vigente "
            "ORDER BY ordem", chave).fetchall()]
        with db.escrever(con):
            agora_mesmo = con.execute("SELECT md5(texto) AS md5 FROM texto_do_documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s",
                                      chave).fetchone()["md5"]
            if agora_mesmo != linha["md5"]:
                r["recusados"] += 1
                continue
            if cortado:
                r["marcados_como_cortados"] += con.execute(
                    "UPDATE texto_do_documento_da_compra SET truncado = TRUE WHERE chave_compra = %s AND sequencial_documento = %s AND NOT truncado", chave).rowcount
            if novas == velhas:
                con.execute("UPDATE parte_do_documento_da_compra SET versao_da_regra = %s WHERE chave_compra = %s AND sequencial_documento = %s AND vigente",
                            (versao, *chave))
                r["iguais"] += 1
            else:
                agora = db.agora_iso()
                _guardar_a_antiga(con, chave, agora, linha["md5"])
                _por_no_lugar(con, chave, novas, versao, agora, linha["md5"])
                r["mudaram"] += 1
        r["documentos"] += 1   # só o que ficou na regra de hoje conta: quem chama para quando uma chamada não avança
    return {**r, "faltam": int(con.execute(f"SELECT count(*) AS n {_DE_REGRA_VELHA}", (numero,)).fetchone()["n"])}


def situacao_escrita(separacao: str, motivo: str | None) -> str:
    """A frase que acompanha a parte: a duvidosa nunca sai sem dizer que é duvidosa e por quê."""
    if separacao == SEGURA:
        return "separacao segura"
    return f"separacao duvidosa: {motivo or 'motivo nao registrado'}"


def buscar(con: db.Conexao, usuario_id: int, *, chave_compra: str, tipo: str | None = None,
           sequencial_documento: int | None = None, com_texto: bool = True) -> dict[str, Any]:
    """As partes vigentes de uma compra, em ordem de documento e de página. `tipo` e `sequencial_documento` filtram.
    Usuário fora do cadastro é recusado. Com com_texto falso a lista vem sem o texto, para escolher a parte antes de lê-la.
    `vale` diz qual parte usar: nos três documentos principais só uma da compra inteira vale (contato/parte_que_vale.py), e nos outros tipos toda parte segura vale."""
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
    valem = parte_que_vale.as_que_valem(con, chave_compra)
    return {"chave_compra": chave_compra, "partes": [{
        **dict(l), "situacao": situacao_escrita(l["separacao"], l["motivo"]),
        "vale": (l["sequencial_documento"], l["ordem"]) in valem if l["tipo"] in regra.PRINCIPAIS else l["separacao"] == SEGURA} for l in linhas]}
