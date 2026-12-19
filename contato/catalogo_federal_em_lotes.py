"""A carga do catálogo federal em lotes, a porta da Lambda semanal (19/12/2026, migração 0017).

Critério do Ramon, 19/12/2026 ("15- sim"): o catálogo se recarrega sozinho toda semana na nuvem. A única porta do carregador era a linha de
comando com --banco, e o banco do piloto fica em rede privada: a ponte é a função carga-mapa-compras-banco (30 s por chamada, pedidos de até
uns 5 MB). O arquivo de materiais tem 347.425 itens (uns 113 MB), e por isso a carga vira uma sequência de chamadas.
Entrada: as quatro operações da função do banco, catalogo.abrir, catalogo.gravar, catalogo.fechar e catalogo.estado.
O que acontece:
1- abrir: recebe tipo, arquivo, dia e a versão da fonte (ETag e Last-Modified). Se a última carga fechada já é dessa versão, devolve
   ja_carregada e nada mais acontece. Se há uma carga aberta da mesma versão, devolve ela e os lotes que já tem (retomada). Uma carga aberta de
   outra versão é marcada abandonada e nasce uma nova. Uma carga fechada sem ETag (a feita pela linha de comando) nunca é igual.
2- gravar: recebe carga_id, lote (1, 2, 3...) e os itens, e faz o mesmo que a carga inteira: insere o item novo, atualiza o que mudou e
   deixa como está o que não mudou (nenhuma linha regravada). Chamar de novo o mesmo lote devolve o resultado guardado e não grava nada, então
   a chamada que caiu por tempo pode ser repetida sem duplicar nem contar duas vezes. O lote guarda os códigos que trouxe.
3- fechar: recebe carga_id, quantos lotes, quantas linhas o arquivo tinha e a impressão sha256. Confere que os lotes de 1 a N estão todos
   lá, que a soma bate com as linhas, que nenhum código veio em dois lotes e que a fonte não encolheu de repente (menos de 90% dos itens que já
   estavam no arquivo, a não ser que aceita_queda seja verdadeiro). Só então marca fora_do_arquivo_em nos itens que nenhum lote trouxe, soma as
   contagens, apaga os códigos guardados dos lotes e fecha a carga. Fechar de novo uma carga fechada devolve o mesmo resultado.
Saída: dicionários com as contagens (novos, alterados, sem_mudanca, fora_do_arquivo). Erro de formato vira EntradaInvalida.
"""
from __future__ import annotations

import datetime as dt

from contato import db
from contato.catalogo_federal import SITUACOES, TIPOS

LIMITE_DE_ITENS_POR_LOTE = 20000
PISO_DA_QUEDA = 0.9
CAMPOS_DO_ITEM = ("codigo", "descricao", "grupo_codigo", "grupo_nome", "classe_codigo", "classe_nome", "pdm_codigo", "pdm_nome", "situacao")
_COLUNAS = ("tipo", *CAMPOS_DO_ITEM)
_INTEIROS = {"codigo", "grupo_codigo", "classe_codigo", "pdm_codigo"}
_PODE_FALTAR = {"classe_codigo", "classe_nome", "pdm_codigo", "pdm_nome"}
_LIMITE_INTEIRO = 2**31


class EntradaInvalida(ValueError):
    """A chamada não está no formato esperado ou a carga não está no estado que ela pede."""


def _tipo(tipo: object) -> str:
    if tipo not in TIPOS:
        raise EntradaInvalida(f"tipo tem de ser um de {list(TIPOS)}")
    return str(tipo)


def _dia(dia: object) -> str:
    try:
        return dt.date.fromisoformat(str(dia)).isoformat()
    except ValueError:
        raise EntradaInvalida("dia tem de ser AAAA-MM-DD") from None


def _carga(con: db.Conexao, carga_id: object) -> dict:
    if isinstance(carga_id, bool) or not isinstance(carga_id, int) or carga_id < 1:
        raise EntradaInvalida("carga_id tem de ser um inteiro a partir de 1")
    linha = con.execute("SELECT id, tipo, estado, fonte_etag, arquivo, feita_em FROM carga_do_catalogo_federal WHERE id = %s", (carga_id,)).fetchone()
    if linha is None:
        raise EntradaInvalida(f"carga {carga_id} nao existe")
    return dict(linha)


def abrir(con: db.Conexao, tipo: str, arquivo: str, dia: str, fonte_etag: str | None = None, fonte_modificada_em: str | None = None) -> dict:
    tipo, dia = _tipo(tipo), _dia(dia)
    if not isinstance(arquivo, str) or not arquivo.strip() or len(arquivo) > 200:
        raise EntradaInvalida("arquivo tem de ser um nome de 1 a 200 caracteres")
    for nome, valor in (("fonte_etag", fonte_etag), ("fonte_modificada_em", fonte_modificada_em)):
        if valor is not None and (not isinstance(valor, str) or not valor or len(valor) > 200):
            raise EntradaInvalida(f"{nome} tem de ser um texto de 1 a 200 caracteres")
    with db.escrever(con):
        if fonte_etag is not None:
            igual = con.execute(
                "SELECT id FROM carga_do_catalogo_federal WHERE tipo = %s AND estado = 'fechada' AND fonte_etag = %s "
                "ORDER BY id DESC LIMIT 1", (tipo, fonte_etag)).fetchone()
            if igual is not None:
                return {"ja_carregada": True, "carga_id": int(igual["id"]), "lotes_gravados": []}
        aberta = con.execute("SELECT id, fonte_etag FROM carga_do_catalogo_federal WHERE tipo = %s AND estado = 'aberta'", (tipo,)).fetchone()
        if aberta is not None:
            if fonte_etag is not None and aberta["fonte_etag"] == fonte_etag:
                lotes = con.execute("SELECT lote FROM lote_da_carga_do_catalogo_federal WHERE carga_id = %s ORDER BY lote", (aberta["id"],)).fetchall()
                return {"ja_carregada": False, "carga_id": int(aberta["id"]), "lotes_gravados": [int(x["lote"]) for x in lotes]}
            con.execute("UPDATE carga_do_catalogo_federal SET estado = 'abandonada' WHERE id = %s", (aberta["id"],))
        nova = con.execute(
            "INSERT INTO carga_do_catalogo_federal (tipo, arquivo, estado, fonte_etag, fonte_modificada_em, feita_em) "
            "VALUES (%s, %s, 'aberta', %s, %s, %s) RETURNING id", (tipo, arquivo.strip(), fonte_etag, fonte_modificada_em, dia)).fetchone()
    return {"ja_carregada": False, "carga_id": int(nova["id"]), "lotes_gravados": []}


def conferir_itens(itens: object) -> list[tuple]:
    """Os itens do lote, cada um uma lista na ordem de CAMPOS_DO_ITEM, conferidos um a um."""
    if not isinstance(itens, list) or not 1 <= len(itens) <= LIMITE_DE_ITENS_POR_LOTE:
        raise EntradaInvalida(f"itens tem de ser uma lista de 1 a {LIMITE_DE_ITENS_POR_LOTE} itens")
    conferidos: list[tuple] = []
    vistos: set[int] = set()
    for numero, item in enumerate(itens, start=1):
        if not isinstance(item, (list, tuple)) or len(item) != len(CAMPOS_DO_ITEM):
            raise EntradaInvalida(f"item {numero}: tem de ser uma lista de {len(CAMPOS_DO_ITEM)} campos ({', '.join(CAMPOS_DO_ITEM)})")
        linha = dict(zip(CAMPOS_DO_ITEM, item))
        for campo, valor in linha.items():
            if valor is None and campo in _PODE_FALTAR:
                continue
            if campo in _INTEIROS:
                if isinstance(valor, bool) or not isinstance(valor, int) or not 0 <= valor < _LIMITE_INTEIRO:
                    raise EntradaInvalida(f"item {numero}: {campo} tem de ser um inteiro")
            elif not isinstance(valor, str) or not valor.strip():
                raise EntradaInvalida(f"item {numero}: {campo} tem de ser um texto")
        if linha["situacao"] not in SITUACOES:
            raise EntradaInvalida(f"item {numero}: situacao tem de ser ativo ou inativo")
        if linha["codigo"] in vistos:
            raise EntradaInvalida(f"item {numero}: codigo {linha['codigo']} repetido no lote")
        vistos.add(linha["codigo"])
        conferidos.append(tuple(linha[c] for c in CAMPOS_DO_ITEM))
    return conferidos


def gravar_lote(con: db.Conexao, carga_id: int, lote: int, itens: object) -> dict:
    if isinstance(lote, bool) or not isinstance(lote, int) or lote < 1:
        raise EntradaInvalida("lote tem de ser um inteiro a partir de 1")
    conferidos = conferir_itens(itens)
    with db.escrever(con):
        carga = _carga(con, carga_id)
        hoje = carga["feita_em"]
        if carga["estado"] != "aberta":
            raise EntradaInvalida(f"a carga {carga_id} esta {carga['estado']}, e so carga aberta recebe lote")
        feito = con.execute("SELECT linhas, novos, alterados, sem_mudanca FROM lote_da_carga_do_catalogo_federal "
                            "WHERE carga_id = %s AND lote = %s", (carga_id, lote)).fetchone()
        if feito is not None:
            return {"lote": lote, "repetido": True, **{k: int(feito[k]) for k in ("linhas", "novos", "alterados", "sem_mudanca")}}
        tipo = carga["tipo"]
        con.execute("CREATE TEMP TABLE lote_do_catalogo (codigo INTEGER, descricao TEXT, grupo_codigo INTEGER, grupo_nome TEXT, "
                    "classe_codigo INTEGER, classe_nome TEXT, pdm_codigo INTEGER, pdm_nome TEXT, situacao TEXT) ON COMMIT DROP")
        with con.cursor() as cur:
            with cur.copy(f"COPY lote_do_catalogo ({', '.join(CAMPOS_DO_ITEM)}) FROM STDIN") as copia:
                for linha in conferidos:
                    copia.write_row(linha)
        colunas = ", ".join(_COLUNAS)
        conteudo = CAMPOS_DO_ITEM[1:]
        trocadas = ", ".join(f"{c} = EXCLUDED.{c}" for c in conteudo)
        antes = ", ".join(f"item_do_catalogo_federal.{c}" for c in conteudo)
        depois = ", ".join(f"EXCLUDED.{c}" for c in conteudo)
        gravados = con.execute(
            f"INSERT INTO item_do_catalogo_federal ({colunas}, incluido_em) SELECT %s, {', '.join(CAMPOS_DO_ITEM)}, %s FROM lote_do_catalogo "
            f"ON CONFLICT (tipo, codigo) DO UPDATE SET {trocadas}, fora_do_arquivo_em = NULL "
            f"WHERE ({antes}, item_do_catalogo_federal.fora_do_arquivo_em) IS DISTINCT FROM ({depois}, NULL) RETURNING (xmax = 0)",
            (tipo, hoje)).fetchall()
        novos = sum(1 for (nova,) in gravados if nova)
        alterados = len(gravados) - novos
        con.execute(
            "INSERT INTO lote_da_carga_do_catalogo_federal (carga_id, lote, linhas, novos, alterados, sem_mudanca, codigos, gravado_em) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (carga_id, lote, len(conferidos), novos, alterados, len(conferidos) - len(gravados), [c[0] for c in conferidos], db.agora_iso()))
    return {"lote": lote, "repetido": False, "linhas": len(conferidos), "novos": novos, "alterados": alterados,
            "sem_mudanca": len(conferidos) - len(gravados)}


def _resultado(linha) -> dict:
    return {"carga_id": int(linha["id"]), "tipo": linha["tipo"], "linhas_no_arquivo": int(linha["linhas_no_arquivo"]),
            "novos": int(linha["novos"]), "alterados": int(linha["alterados"]), "sem_mudanca": int(linha["sem_mudanca"]),
            "fora_do_arquivo": int(linha["fora_do_arquivo"]), "ja_fechada": False}


def fechar(con: db.Conexao, carga_id: int, lotes: int, linhas_no_arquivo: int, sha256: str, aceita_queda: bool = False) -> dict:
    for nome, valor, minimo in (("lotes", lotes, 1), ("linhas_no_arquivo", linhas_no_arquivo, 1)):
        if isinstance(valor, bool) or not isinstance(valor, int) or valor < minimo:
            raise EntradaInvalida(f"{nome} tem de ser um inteiro a partir de {minimo}")
    if not isinstance(sha256, str) or len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256):
        raise EntradaInvalida("sha256 tem de ser 64 caracteres hexadecimais em minusculas")
    if not isinstance(aceita_queda, bool):
        raise EntradaInvalida("aceita_queda tem de ser verdadeiro ou falso")
    with db.escrever(con):
        carga = _carga(con, carga_id)
        if carga["estado"] == "fechada":
            linha = con.execute("SELECT * FROM carga_do_catalogo_federal WHERE id = %s", (carga_id,)).fetchone()
            return {**_resultado(linha), "ja_fechada": True}
        if carga["estado"] != "aberta":
            raise EntradaInvalida(f"a carga {carga_id} esta {carga['estado']} e nao pode ser fechada")
        gravados = con.execute("SELECT lote, linhas, novos, alterados, sem_mudanca FROM lote_da_carga_do_catalogo_federal "
                               "WHERE carga_id = %s ORDER BY lote", (carga_id,)).fetchall()
        numeros = [int(x["lote"]) for x in gravados]
        if numeros != list(range(1, lotes + 1)):
            faltam = sorted(set(range(1, lotes + 1)) - set(numeros))
            raise EntradaInvalida(f"a carga {carga_id} nao tem os lotes de 1 a {lotes}: faltam {faltam[:20]}, sobram {sorted(set(numeros) - set(range(1, lotes + 1)))[:20]}")
        soma = sum(int(x["linhas"]) for x in gravados)
        if soma != linhas_no_arquivo:
            raise EntradaInvalida(f"os lotes somam {soma} itens e o arquivo tinha {linhas_no_arquivo}")
        distintos = con.execute("SELECT count(DISTINCT c) AS n FROM lote_da_carga_do_catalogo_federal l, unnest(l.codigos) AS c "
                                "WHERE l.carga_id = %s", (carga_id,)).fetchone()["n"]
        if int(distintos) != soma:
            raise EntradaInvalida(f"{soma - int(distintos)} codigos vieram em mais de um lote: o arquivo tem codigo repetido")
        tipo = carga["tipo"]
        antes = int(con.execute("SELECT count(*) AS n FROM item_do_catalogo_federal WHERE tipo = %s AND fora_do_arquivo_em IS NULL",
                                (tipo,)).fetchone()["n"])
        # Os itens que estavam no arquivo e este lote não trouxe: se forem muitos, o arquivo veio cortado ou trocado, e nada é marcado.
        if antes and linhas_no_arquivo < antes * PISO_DA_QUEDA and not aceita_queda:
            raise EntradaInvalida(f"o arquivo traz {linhas_no_arquivo} itens e o banco tinha {antes} no arquivo: queda de mais de "
                                  f"{round((1 - PISO_DA_QUEDA) * 100)}%, nada foi marcado (use aceita_queda se a fonte realmente encolheu)")
        con.execute("CREATE TEMP TABLE codigos_do_arquivo (codigo INTEGER PRIMARY KEY) ON COMMIT DROP")
        con.execute("INSERT INTO codigos_do_arquivo SELECT c FROM lote_da_carga_do_catalogo_federal l, unnest(l.codigos) AS c WHERE l.carga_id = %s",
                    (carga_id,))
        fora = con.execute(
            "UPDATE item_do_catalogo_federal SET fora_do_arquivo_em = %s WHERE tipo = %s AND fora_do_arquivo_em IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM codigos_do_arquivo a WHERE a.codigo = item_do_catalogo_federal.codigo)",
            (carga["feita_em"], tipo)).rowcount
        con.execute("UPDATE lote_da_carga_do_catalogo_federal SET codigos = NULL WHERE carga_id = %s", (carga_id,))
        linha = con.execute(
            "UPDATE carga_do_catalogo_federal SET estado = 'fechada', fechada_em = %s, sha256 = %s, linhas_no_arquivo = %s, novos = %s, "
            "alterados = %s, sem_mudanca = %s, fora_do_arquivo = %s WHERE id = %s RETURNING *",
            (db.agora_iso(), sha256, linhas_no_arquivo, sum(int(x["novos"]) for x in gravados), sum(int(x["alterados"]) for x in gravados),
             sum(int(x["sem_mudanca"]) for x in gravados), fora, carga_id)).fetchone()
    return _resultado(linha)


ORIGENS = ("relogio", "manual")
SITUACOES_DA_CONFERENCIA = ("carregada", "ja_carregada", "parcial", "falhou")


def registrar_conferencia(con: db.Conexao, tipo: object, origem: object, situacao: object, agora: dt.datetime | None = None) -> dict:
    """Uma linha por conferência do catálogo (migração 0021): quando, de onde veio o disparo e como terminou."""
    tipo = _tipo(tipo)
    if origem not in ORIGENS:
        raise EntradaInvalida(f"origem tem de ser uma de {list(ORIGENS)}")
    if situacao not in SITUACOES_DA_CONFERENCIA:
        raise EntradaInvalida(f"situacao tem de ser uma de {list(SITUACOES_DA_CONFERENCIA)}")
    quando = (agora or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    con.execute("INSERT INTO conferencia_do_catalogo_federal (tipo, conferida_em, origem, situacao) VALUES (%s, %s, %s, %s)", (tipo, quando, origem, situacao))
    return {"tipo": tipo, "conferida_em": quando, "origem": origem, "situacao": situacao}


def _ultima_conferencia(con: db.Conexao, tipo: str) -> dict | None:
    linha = con.execute("SELECT conferida_em, origem, situacao FROM conferencia_do_catalogo_federal WHERE tipo = %s ORDER BY id DESC LIMIT 1",
                        (tipo,)).fetchone()
    if linha is None:
        return None
    utc = dt.datetime.strptime(linha["conferida_em"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc)
    brasilia = utc.astimezone(dt.timezone(dt.timedelta(hours=-3)))
    return {"conferida_em_utc": linha["conferida_em"], "conferida_em_brasilia": brasilia.strftime("%Y-%m-%d %H:%M:%S"),
            "dia_da_semana": ("segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo")[brasilia.weekday()],
            "origem": linha["origem"], "situacao": linha["situacao"]}


def estado(con: db.Conexao) -> dict:
    """Só leitura: a última conferência (hora, relógio ou mão), a última carga fechada de cada tipo, a carga aberta (se houver) e os itens que o banco tem."""
    resposta: dict = {}
    for tipo in TIPOS:
        fechada = con.execute("SELECT id, arquivo, feita_em, fechada_em, linhas_no_arquivo, novos, alterados, sem_mudanca, fora_do_arquivo, fonte_etag, "
                              "fonte_modificada_em FROM carga_do_catalogo_federal WHERE tipo = %s AND estado = 'fechada' ORDER BY id DESC LIMIT 1",
                              (tipo,)).fetchone()
        aberta = con.execute("SELECT c.id, c.fonte_etag, count(l.lote) AS lotes FROM carga_do_catalogo_federal c "
                             "LEFT JOIN lote_da_carga_do_catalogo_federal l ON l.carga_id = c.id WHERE c.tipo = %s AND c.estado = 'aberta' "
                             "GROUP BY c.id", (tipo,)).fetchone()
        itens = con.execute("SELECT count(*) AS total, count(*) FILTER (WHERE fora_do_arquivo_em IS NULL) AS no_arquivo "
                            "FROM item_do_catalogo_federal WHERE tipo = %s", (tipo,)).fetchone()
        resposta[tipo] = {"ultima_conferencia": _ultima_conferencia(con, tipo), "ultima_carga_fechada": None if fechada is None else dict(fechada),
                          "carga_aberta": None if aberta is None else {"carga_id": int(aberta["id"]), "fonte_etag": aberta["fonte_etag"],
                                                                      "lotes_gravados": int(aberta["lotes"])},
                          "itens": int(itens["total"]), "itens_no_arquivo": int(itens["no_arquivo"])}
    return resposta
