"""O lado do banco da leitura de antemão das compras de outros órgãos (Decisão 66, a metade da noite, 21/12/2026, migração 0036).

Critério do Ramon, literal: (21/12/2026, 09:47:10) "Servidor não pode esperar 90 segundos, muito menos 30 minutos, para conseguir uma
resposta do nosso sistema, em hipótese alguma." e (21/12/2026, 18:41:47) "3, espera de 30 minutos: dependendo do pedido do servidor,
3 segundos é até aceitável. 1 é o máximo ideal".

Para que serve: guardar quais compras de outros órgãos a rodada da noite tem de ler antes de o servidor abrir a tela, em que ordem, e
o que já aconteceu com cada uma. O texto lido não mora aqui: mora em texto_da_compra_de_fora (PR 234, contato/texto_de_fora.py).
O que consome: as tabelas objeto_buscado_de_antemao e compra_de_fora_a_ler (migração 0036), as compras de Contagem
(compra_publicada_do_orgao), as linhas do plano anual (item_do_plano_anual), a lista de órgãos do cliente (orgao_do_cliente), as partes
que a busca fora de Contagem já guardou (parte_do_documento_da_compra) e, quando existe, a fila dos pedidos do dia
(pedido_sem_compra_parecida, que nasce com o PR 234).
Quem usa: o robô da noite (contato/leitura_de_antemao.py), pelas operações leitura_de_antemao.* da função carga-mapa-compras-banco.
Como se prova: tests/test_leitura_de_antemao.py, com o Postgres de teste e a função do banco de verdade.

As operações:
1- objetos_a_buscar: recebe limite e refazer_dias. Junta os textos de objeto que ainda não foram buscados na captação, nesta ordem: os
   pedidos do dia (quando a tabela existe), as compras de órgão incluído na lista do cliente (da mais nova para a mais antiga) e as
   linhas do plano anual. O mesmo texto (sem diferença de maiúscula, acento e espaço) sai uma vez só. O objeto já buscado volta quando a
   busca passou de refazer_dias, quando ela falhou há mais de ESPERA_DEPOIS_DA_FALHA_H horas, ou quando um pedido novo o repete.
   Devolve {"fila_de_pedidos", "total", "objetos": [{"chave", "objeto", "origem"}]}. Só lê.
2- guardar_busca: recebe o objeto buscado e a lista que a captação devolveu, na ordem da tela, cada compra com o CNPJ do órgão e a chave
   do portal (nula quando não há arquivo no portal federal). Tira as de órgão de Contagem, como a tela tira, numera o lugar de cada uma
   (1 é a primeira) e põe na fila as que têm chave. A compra que já está na fila fica com o menor lugar e, se o objeto é de pedido, passa
   a ser de pedido. A que a busca fora de Contagem já leu (tem parte vigente) entra como lida. O pedido do dia que ganhou compra para ler
   é marcado como lido na tabela dele, e o que não ganhou nenhuma continua pendente lá.
3- proximas: recebe limite, primeiras (3) e total (15). Devolve as compras a ler, nesta ordem de faixa: 0 as de pedido, 1 as de lugar até
   `primeiras`, 2 as de lugar até `total`, 3 as que já têm texto mandado por um navegador. Dentro da faixa, do menor lugar para o maior.
   Entra a que espera e a que falhou há mais de ESPERA_DEPOIS_DA_FALHA_H horas, até MAXIMO_DE_TENTATIVAS. Só lê.
4- anotar: recebe a chave e a situação que a leitura deu (lida, sem_arquivo, so_imagem, sem_texto ou falhou) e, se quiser, o motivo e as
   medidas (arquivos, páginas de imagem, bytes, pedidos ao portal e segundos). A tentativa conta mais uma.
5- com_texto_do_navegador: recebe chaves. Marca as que já têm texto mandado pelo navegador de um servidor, para a noite ler por último.
6- contar: só lê. A fila por situação e por faixa, os objetos por situação, e as somas que medem o custo (segundos por compra lida,
   pedidos ao portal, páginas de imagem).
Saída: dicionários simples, que a função do banco devolve como JSON.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
import unicodedata
from typing import Any

from contato import db

ORIGENS = ("pedido", "compra", "linha_do_plano")
SITUACOES_DA_BUSCA = ("buscado", "sem_parecida", "objeto_invalido", "falhou")
SITUACOES_DA_LEITURA = ("lida", "sem_arquivo", "so_imagem", "sem_texto", "falhou")
MEDIDAS = ("arquivos_na_lista", "arquivos_escolhidos", "arquivos_com_texto", "arquivos_de_imagem", "paginas_de_imagem", "bytes_baixados",
           "pedidos_ao_portal", "segundos")
CHAVE_DA_COMPRA = re.compile(r"\d{14}-1-\d{6}/\d{4}")   # a do contrato do texto de fora (compra, sequencial com 6 dígitos)
CNPJ = re.compile(r"\d{14}")
TAMANHO_MINIMO, TAMANHO_MAXIMO = 3, 2000              # os da busca da captação (compras_parecidas.buscar)
MAXIMO_DA_LISTA = 60                                  # 20 por grupo, o teto da busca da captação
LIMITE_PADRAO, LIMITE_MAXIMO = 50, 500
MAXIMO_DE_CHAVES = 200                                # o mesmo de texto_de_fora.quais_tem
MAXIMO_DE_TENTATIVAS = 3
ESPERA_DEPOIS_DA_FALHA_H = 20                         # a que falhou volta na noite seguinte, nunca na mesma
MAXIMO_DO_MOTIVO = 300
REFAZER_PADRAO_DIAS = 30
TABELA_DOS_PEDIDOS = "pedido_sem_compra_parecida"
COLUNAS_DOS_PEDIDOS = {"id", "objeto", "ultimo_pedido_em", "lido_em"}
JA_LIDA_PELA_BUSCA_DE_FORA = "ja lida pela busca fora de Contagem"


class EntradaInvalida(ValueError):
    """O pedido não segue o formato combinado."""


def texto_da_busca(objeto: str) -> str:
    """O objeto com um espaço só entre as palavras e cortado no teto da busca da captação."""
    return " ".join(str(objeto or "").split())[:TAMANHO_MAXIMO].strip()


def chave_do_objeto(objeto: str) -> str:
    """O md5 do objeto sem acento, em minúscula e com um espaço só: "Café  TORRADO" e "cafe torrado" são a mesma busca."""
    texto = texto_da_busca(objeto)
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    return hashlib.md5(" ".join(sem_acento.lower().split()).encode("utf-8")).hexdigest()


def _inteiro(valor: Any, nome: str, minimo: int, maximo: int) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or not minimo <= valor <= maximo:
        raise EntradaInvalida(f"{nome} tem de ser um inteiro de {minimo} a {maximo}")
    return valor


def fila_de_pedidos(con: db.Conexao) -> str:
    """'existe', 'nao_existe' (o PR 234 ainda não entrou) ou 'outro_formato' (a tabela mudou e este código não a lê)."""
    if con.execute("SELECT to_regclass(%s) IS NOT NULL AS tem", (TABELA_DOS_PEDIDOS,)).fetchone()["tem"] is not True:
        return "nao_existe"
    colunas = {l["column_name"] for l in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = %s",
        (TABELA_DOS_PEDIDOS,)).fetchall()}
    return "existe" if COLUNAS_DOS_PEDIDOS <= colunas else "outro_formato"


def _momento(texto: Any) -> dt.datetime | None:
    try:
        momento = dt.datetime.fromisoformat(str(texto))
    except ValueError:
        return None
    return momento if momento.tzinfo else momento.replace(tzinfo=db.FUSO)


def _candidatos(con: db.Conexao, fila: str) -> list[dict[str, Any]]:
    """Os textos de objeto de onde sai a busca, na ordem de prioridade e sem repetição. O pedido leva a hora do último pedido."""
    vistos: dict[str, dict[str, Any]] = {}

    def entra(objeto: Any, origem: str, pedido_em: Any = None) -> None:
        texto = texto_da_busca(objeto)
        if len(texto) < TAMANHO_MINIMO:
            return
        vistos.setdefault(chave_do_objeto(texto), {"chave": chave_do_objeto(texto), "objeto": texto, "origem": origem,
                                                   "pedido_em": _momento(pedido_em) if pedido_em else None})

    if fila == "existe":
        for l in con.execute(f"SELECT objeto, ultimo_pedido_em FROM {TABELA_DOS_PEDIDOS} WHERE lido_em IS NULL "
                             "ORDER BY ultimo_pedido_em DESC, id").fetchall():
            entra(l["objeto"], "pedido", l["ultimo_pedido_em"])
    for l in con.execute(
            "SELECT c.objeto FROM compra_publicada_do_orgao c JOIN orgao_do_cliente o ON o.cnpj = c.cnpj_orgao AND o.situacao = 'incluido' "
            "WHERE c.origem = 'contagem' AND c.objeto IS NOT NULL ORDER BY c.publicada_em DESC NULLS LAST, c.chave_origem").fetchall():
        entra(l["objeto"], "compra")
    for l in con.execute(
            "SELECT i.descricao, min(i.numero_item) AS primeiro FROM item_do_plano_anual i JOIN orgao_do_cliente o ON o.cnpj = i.cnpj_orgao "
            "AND o.situacao = 'incluido' WHERE i.retirado_em IS NULL AND i.descricao IS NOT NULL GROUP BY i.descricao "
            "ORDER BY primeiro, i.descricao").fetchall():
        entra(l["descricao"], "linha_do_plano")
    return list(vistos.values())


def objetos_a_buscar(con: db.Conexao, *, limite: int = LIMITE_PADRAO, refazer_dias: int = REFAZER_PADRAO_DIAS) -> dict[str, Any]:
    limite = _inteiro(limite, "limite", 1, LIMITE_MAXIMO)
    refazer_dias = _inteiro(refazer_dias, "refazer_dias", 1, 3650)
    fila = fila_de_pedidos(con)
    candidatos = _candidatos(con, fila)
    buscados = {l["chave"]: l for l in con.execute(
        "SELECT chave, situacao, buscado_em, buscado_em <= now() - make_interval(days => %s) AS velho, "
        "buscado_em <= now() - make_interval(hours => %s) AS falha_antiga FROM objeto_buscado_de_antemao WHERE chave = ANY(%s)",
        (refazer_dias, ESPERA_DEPOIS_DA_FALHA_H, [c["chave"] for c in candidatos])).fetchall()}
    faltam = []
    for c in candidatos:
        b = buscados.get(c["chave"])
        pedido_novo = b is not None and c["pedido_em"] is not None and c["pedido_em"] > b["buscado_em"]
        if b is None or b["velho"] or pedido_novo or (b["situacao"] == "falhou" and b["falha_antiga"]):
            faltam.append({"chave": c["chave"], "objeto": c["objeto"], "origem": c["origem"]})
    return {"fila_de_pedidos": fila, "total": len(faltam), "candidatos": len(candidatos), "objetos": faltam[:limite]}


def _marcar_pedidos(con: db.Conexao, chave: str) -> int:
    """Marca como lidos os pedidos pendentes deste objeto. A comparação é pela chave deste módulo, calculada do objeto que a pessoa escreveu."""
    if fila_de_pedidos(con) != "existe":
        return 0
    pendentes = con.execute(f"SELECT id, objeto FROM {TABELA_DOS_PEDIDOS} WHERE lido_em IS NULL").fetchall()
    ids = [l["id"] for l in pendentes if chave_do_objeto(l["objeto"]) == chave]
    if not ids:
        return 0
    return con.execute(f"UPDATE {TABELA_DOS_PEDIDOS} SET lido_em = %s WHERE id = ANY(%s) AND lido_em IS NULL",
                       (db.agora_iso(), ids)).rowcount


def guardar_busca(con: db.Conexao, *, chave: str, objeto: str, origem: str, situacao: str, compras: list[dict[str, Any]],
                  motivo: str | None = None) -> dict[str, Any]:
    if not isinstance(objeto, str) or not TAMANHO_MINIMO <= len(objeto) <= TAMANHO_MAXIMO:
        raise EntradaInvalida(f"objeto tem de ser um texto de {TAMANHO_MINIMO} a {TAMANHO_MAXIMO} caracteres")
    if chave != chave_do_objeto(objeto):
        raise EntradaInvalida("chave tem de ser a do objeto (fila_da_leitura_de_antemao.chave_do_objeto)")
    if origem not in ORIGENS:
        raise EntradaInvalida(f"origem tem de ser uma de {list(ORIGENS)}")
    if situacao not in SITUACOES_DA_BUSCA:
        raise EntradaInvalida(f"situacao tem de ser uma de {list(SITUACOES_DA_BUSCA)}")
    if motivo is not None and not isinstance(motivo, str):
        raise EntradaInvalida("motivo tem de ser um texto")
    if not isinstance(compras, list) or len(compras) > MAXIMO_DA_LISTA or not all(
            isinstance(c, dict) and set(c) == {"chave_compra", "cnpj_orgao"}
            and (c["chave_compra"] is None or isinstance(c["chave_compra"], str))
            and (c["cnpj_orgao"] is None or isinstance(c["cnpj_orgao"], str)) for c in compras):
        raise EntradaInvalida(f"compras tem de ser uma lista de ate {MAXIMO_DA_LISTA} objetos com chave_compra e cnpj_orgao (texto ou nulo)")
    if (situacao == "buscado") != bool(compras):
        raise EntradaInvalida("a situacao buscado pede ao menos uma compra, e as outras nao levam compra nenhuma")
    cnpjs = [c["cnpj_orgao"] for c in compras if c["cnpj_orgao"] and CNPJ.fullmatch(c["cnpj_orgao"])]
    r = {"na_lista": 0, "de_contagem": 0, "sem_arquivo_no_portal": 0, "fora_do_formato": 0, "para_ler": 0, "novas": 0, "ja_lidas": 0,
         "pedidos_marcados": 0}
    with db.escrever(con):
        de_contagem = {l["cnpj"] for l in con.execute(
            "SELECT cnpj FROM orgao_do_cliente WHERE situacao = 'incluido' AND cnpj = ANY(%s)", (cnpjs,)).fetchall()}
        mostradas = [c for c in compras if c["cnpj_orgao"] not in de_contagem]
        r["de_contagem"], r["na_lista"] = len(compras) - len(mostradas), len(mostradas)
        lugares: dict[str, int] = {}
        for lugar, c in enumerate(mostradas, 1):
            if c["chave_compra"] is None:
                r["sem_arquivo_no_portal"] += 1
            elif not CHAVE_DA_COMPRA.fullmatch(c["chave_compra"]):
                r["fora_do_formato"] += 1
            else:
                lugares.setdefault(c["chave_compra"], lugar)   # a mesma compra duas vezes na lista (o edital e o contrato dela): vale o menor lugar
        com_parte = {l["chave_compra"] for l in con.execute(
            "SELECT DISTINCT chave_compra FROM parte_do_documento_da_compra WHERE vigente AND chave_compra = ANY(%s)",
            (list(lugares),)).fetchall()}
        for chave_compra, lugar in lugares.items():
            lida = chave_compra in com_parte
            linha = con.execute(
                "INSERT INTO compra_de_fora_a_ler (chave_compra, melhor_posicao, de_pedido, situacao, motivo) VALUES (%s, %s, %s, %s, %s) "
                "ON CONFLICT (chave_compra) DO UPDATE SET melhor_posicao = LEAST(compra_de_fora_a_ler.melhor_posicao, EXCLUDED.melhor_posicao), "
                "de_pedido = compra_de_fora_a_ler.de_pedido OR EXCLUDED.de_pedido RETURNING (xmax = 0) AS nova",
                (chave_compra, lugar, origem == "pedido", "lida" if lida else "esperando",
                 JA_LIDA_PELA_BUSCA_DE_FORA if lida else None)).fetchone()
            r["novas"] += bool(linha["nova"])
            r["ja_lidas"] += bool(linha["nova"] and lida)
        r["para_ler"] = len(lugares)
        if situacao == "buscado" and not mostradas:
            situacao = "sem_parecida"   # só vieram compras de órgão de Contagem: a tela não mostraria nenhuma
        con.execute(
            "INSERT INTO objeto_buscado_de_antemao (chave, objeto, origem, situacao, motivo, compras_na_lista, compras_para_ler) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (chave) DO UPDATE SET objeto = EXCLUDED.objeto, origem = EXCLUDED.origem, "
            "situacao = EXCLUDED.situacao, motivo = EXCLUDED.motivo, compras_na_lista = EXCLUDED.compras_na_lista, "
            "compras_para_ler = EXCLUDED.compras_para_ler, buscas = objeto_buscado_de_antemao.buscas + 1, buscado_em = now()",
            (chave, objeto, origem, situacao, None if motivo is None else motivo[:MAXIMO_DO_MOTIVO], r["na_lista"], r["para_ler"]))
        if origem == "pedido" and r["para_ler"]:
            r["pedidos_marcados"] = _marcar_pedidos(con, chave)
    return {"chave": chave, "situacao": situacao, **r}


_A_LER = ("(f.situacao = 'esperando' OR (f.situacao = 'falhou' AND f.tentativas < %s AND f.tentar_depois_de <= now()))")
_FAIXA = "CASE WHEN f.texto_do_navegador THEN 3 WHEN f.de_pedido THEN 0 WHEN f.melhor_posicao <= %s THEN 1 ELSE 2 END"
NOMES_DAS_FAIXAS = {0: "de_pedido", 1: "primeiras", 2: "restantes", 3: "com_texto_do_navegador"}


def _faixas(primeiras: Any, total: Any) -> tuple[int, int]:
    total = _inteiro(total, "total", 1, MAXIMO_DA_LISTA)
    return _inteiro(primeiras, "primeiras", 1, total), total


def proximas(con: db.Conexao, *, primeiras: int, total: int, limite: int = LIMITE_PADRAO) -> dict[str, Any]:
    limite = _inteiro(limite, "limite", 1, LIMITE_MAXIMO)
    primeiras, total = _faixas(primeiras, total)
    linhas = con.execute(
        f"SELECT f.chave_compra, f.melhor_posicao, f.de_pedido, f.tentativas, {_FAIXA} AS faixa FROM compra_de_fora_a_ler f "
        f"WHERE f.melhor_posicao <= %s AND {_A_LER} ORDER BY faixa, f.melhor_posicao, f.entrou_em, f.chave_compra LIMIT %s",
        (primeiras, total, MAXIMO_DE_TENTATIVAS, limite)).fetchall()
    por_faixa = {NOMES_DAS_FAIXAS[int(l["faixa"])]: int(l["n"]) for l in con.execute(
        f"SELECT {_FAIXA} AS faixa, count(*) AS n FROM compra_de_fora_a_ler f WHERE f.melhor_posicao <= %s AND {_A_LER} GROUP BY 1",
        (primeiras, total, MAXIMO_DE_TENTATIVAS)).fetchall()}
    return {"a_ler": {nome: por_faixa.get(nome, 0) for nome in NOMES_DAS_FAIXAS.values()},
            "compras": [{"chave_compra": l["chave_compra"], "faixa": int(l["faixa"]), "melhor_posicao": int(l["melhor_posicao"]),
                         "de_pedido": bool(l["de_pedido"]), "tentativas": int(l["tentativas"])} for l in linhas]}


def _chaves(chaves: Any) -> list[str]:
    if not isinstance(chaves, list) or not 1 <= len(chaves) <= MAXIMO_DE_CHAVES or not all(
            isinstance(c, str) and CHAVE_DA_COMPRA.fullmatch(c) for c in chaves):
        raise EntradaInvalida(f"chaves tem de ser uma lista de 1 a {MAXIMO_DE_CHAVES} chaves de compra do portal")
    return chaves


def com_texto_do_navegador(con: db.Conexao, *, chaves: list[str]) -> dict[str, Any]:
    with db.escrever(con):
        n = con.execute("UPDATE compra_de_fora_a_ler SET texto_do_navegador = true WHERE chave_compra = ANY(%s) AND NOT texto_do_navegador "
                        "AND situacao <> 'lida'", (_chaves(chaves),)).rowcount
    return {"marcadas": int(n)}


def anotar(con: db.Conexao, *, chave_compra: str, situacao: str, motivo: str | None = None, **medidas: Any) -> dict[str, Any]:
    if not isinstance(chave_compra, str) or not CHAVE_DA_COMPRA.fullmatch(chave_compra):
        raise EntradaInvalida("chave_compra tem de ser a chave de uma compra do portal")
    if situacao not in SITUACOES_DA_LEITURA:
        raise EntradaInvalida(f"situacao tem de ser uma de {list(SITUACOES_DA_LEITURA)}")
    if motivo is not None and not isinstance(motivo, str):
        raise EntradaInvalida("motivo tem de ser um texto")
    if set(medidas) - set(MEDIDAS):
        raise EntradaInvalida(f"medida desconhecida: {sorted(set(medidas) - set(MEDIDAS))}")
    valores = []
    for nome in MEDIDAS:
        valor = medidas.get(nome)
        tipos = (int, float) if nome == "segundos" else (int,)
        if valor is not None and (isinstance(valor, bool) or not isinstance(valor, tipos) or valor < 0):
            raise EntradaInvalida(f"{nome} tem de ser um numero a partir de 0")
        valores.append(valor)
    atribuicoes = ", ".join(f"{nome} = COALESCE(%s, {nome})" for nome in MEDIDAS)
    with db.escrever(con):
        linha = con.execute(
            f"UPDATE compra_de_fora_a_ler SET situacao = %s, motivo = %s, tentativas = tentativas + 1, tentada_em = now(), "
            f"tentar_depois_de = CASE WHEN %s = 'falhou' THEN now() + make_interval(hours => %s) END, "
            f"texto_do_navegador = texto_do_navegador AND %s <> 'lida', {atribuicoes} WHERE chave_compra = %s RETURNING tentativas",
            (situacao, None if motivo is None else motivo[:MAXIMO_DO_MOTIVO], situacao, ESPERA_DEPOIS_DA_FALHA_H, situacao, *valores,
             chave_compra)).fetchone()
        if linha is None:
            raise EntradaInvalida("a compra nao esta na fila da leitura de antemao")
    return {"chave_compra": chave_compra, "situacao": situacao, "tentativas": int(linha["tentativas"])}


def contar(con: db.Conexao, *, primeiras: int = 3, total: int = 15) -> dict[str, Any]:
    primeiras, total = _faixas(primeiras, total)
    por_situacao = {l["situacao"]: int(l["n"]) for l in con.execute(
        "SELECT situacao, count(*) AS n FROM compra_de_fora_a_ler GROUP BY 1 ORDER BY 1").fetchall()}
    por_faixa: dict[str, dict[str, int]] = {nome: {} for nome in NOMES_DAS_FAIXAS.values()}
    for l in con.execute(f"SELECT {_FAIXA} AS faixa, f.situacao, count(*) AS n FROM compra_de_fora_a_ler f WHERE f.melhor_posicao <= %s "
                         "GROUP BY 1, 2", (primeiras, total)).fetchall():
        por_faixa[NOMES_DAS_FAIXAS[int(l["faixa"])]][l["situacao"]] = int(l["n"])
    somas = con.execute(
        "SELECT count(*) FILTER (WHERE situacao = 'lida' AND segundos IS NOT NULL) AS lidas_medidas, "
        "COALESCE(sum(segundos) FILTER (WHERE situacao = 'lida'), 0) AS segundos_das_lidas, COALESCE(sum(segundos), 0) AS segundos, "
        "COALESCE(sum(pedidos_ao_portal), 0) AS pedidos, COALESCE(sum(bytes_baixados), 0) AS bytes, "
        "COALESCE(sum(arquivos_com_texto), 0) AS com_texto, COALESCE(sum(arquivos_de_imagem), 0) AS de_imagem, "
        "COALESCE(sum(paginas_de_imagem), 0) AS paginas_de_imagem, count(*) FILTER (WHERE arquivos_de_imagem > 0) AS compras_com_imagem "
        "FROM compra_de_fora_a_ler").fetchone()
    objetos: dict[str, dict[str, int]] = {}
    for l in con.execute("SELECT origem, situacao, count(*) AS n FROM objeto_buscado_de_antemao GROUP BY 1, 2").fetchall():
        objetos.setdefault(l["origem"], {})[l["situacao"]] = int(l["n"])
    lidas = int(somas["lidas_medidas"])
    return {"compras": sum(por_situacao.values()), "por_situacao": por_situacao, "por_faixa": por_faixa, "objetos_buscados": objetos,
            "fila_de_pedidos": fila_de_pedidos(con),
            "segundos": round(float(somas["segundos"]), 1), "segundos_por_compra_lida": round(float(somas["segundos_das_lidas"]) / lidas, 1) if lidas else None,
            "pedidos_ao_portal": int(somas["pedidos"]), "bytes_baixados": int(somas["bytes"]), "arquivos_com_texto": int(somas["com_texto"]),
            "arquivos_de_imagem": int(somas["de_imagem"]), "paginas_de_imagem": int(somas["paginas_de_imagem"]),
            "compras_com_imagem": int(somas["compras_com_imagem"])}
