"""O lugar da lei no banco: guarda cada parágrafo e inciso com o texto literal, abre os artigos de um assunto e confere um trecho (Decisão 335, 27/12/2026).

Para que serve: quem escreve ou confere um documento da compra abre a lei pelo fato da compra e só cita o que está escrito nela.
Entrada: a norma lida por contato/leis_fontes.py e a conexão do banco do piloto com a migração 0069.
O que acontece:
- gravar compara a impressão digital de cada dispositivo com a guardada, numa transação só. O igual fica como está. O que mudou entra como linha nova, e a
  antiga continua com em_vigor falso e o dia em que saiu. Página que chega pela metade é recusada inteira.
- abrir_assunto devolve o artigo inteiro, com o título e o capítulo dele. Primeiro vem o assunto da lista contato/dados/leis/assuntos.json, e o assunto que
  não está nela é procurado pelas palavras no texto da lei.
- conferir_trecho diz se o trecho está na norma, palavra por palavra. Só o espaço e a quebra de linha podem mudar.
Saída: dicionários simples, que passam pela função do banco como JSON.
"""
from __future__ import annotations

import json
import re
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from contato import db, leis_citadas, leis_corte
from contato.leis_corte import Dispositivo, so_espacos
from contato.normas_por_artigo import ACENTOS, SEM_ACENTOS

ASSUNTOS = Path(__file__).parent / "dados" / "leis" / "assuntos.json"
CAMPOS_DA_LEI = ("chave", "tipo", "numero", "ano", "esfera", "vale_em", "nome", "ementa", "fonte", "endereco", "em_vigor")
CAMPOS_DO_DISPOSITIVO = ("artigo", "dispositivo", "rotulo", "texto", "parte", "nota", "endereco", "situacao", "saiu_em")
SOME_NO_MAXIMO = 0.2              # da leitura anterior: acima disso a página veio pela metade
LIMITE_DE_ARTIGOS = 12
LIMITE_DE_FRASES = 40


class LeiForaDoSistema(ValueError):
    """A norma pedida não está guardada, ou o nome serve para mais de uma."""


class PedidoInvalido(ValueError):
    """O trecho, o assunto ou a norma vieram vazios ou fora do formato."""


class LeituraPelaMetade(ValueError):
    """A fonte trouxe muito menos texto que a leitura anterior. Nada foi gravado."""


# ---------- gravar ----------

_GUARDA_A_LEI = (
    "INSERT INTO lei_guardada AS l (chave, tipo, numero, ano, esfera, vale_em, nome, ementa, fonte, endereco, em_vigor, artigos, dispositivos, impressao, "
    "lida_em, conferida_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (chave) DO UPDATE SET nome = EXCLUDED.nome, "
    "ementa = EXCLUDED.ementa, fonte = EXCLUDED.fonte, endereco = EXCLUDED.endereco, em_vigor = EXCLUDED.em_vigor, artigos = EXCLUDED.artigos, "
    "dispositivos = EXCLUDED.dispositivos, lida_em = CASE WHEN l.impressao = EXCLUDED.impressao THEN l.lida_em ELSE EXCLUDED.lida_em END, "
    "impressao = EXCLUDED.impressao, conferida_em = EXCLUDED.conferida_em")
_TIRA_DE_VIGOR = (
    "UPDATE dispositivo_da_lei d SET em_vigor = FALSE, situacao = x.situacao, saiu_em = %s "
    "FROM jsonb_to_recordset(%s::jsonb) AS x (artigo TEXT, dispositivo TEXT, situacao TEXT) "
    "WHERE d.lei = %s AND d.em_vigor AND d.artigo = x.artigo AND d.dispositivo = x.dispositivo")
_MUDAM = ("ordem", "rotulo", "parte", "nota", "endereco", "em_vigor", "situacao", "saiu_em")
_GUARDA_OS_DISPOSITIVOS = (
    "INSERT INTO dispositivo_da_lei AS d (lei, lida_em, artigo, dispositivo, ordem, rotulo, texto, parte, nota, endereco, em_vigor, situacao, saiu_em, impressao) "
    "SELECT %s, %s, x.artigo, x.dispositivo, x.ordem, x.rotulo, x.texto, x.parte, x.nota, x.endereco, x.em_vigor, x.situacao, x.saiu_em, x.impressao "
    "FROM jsonb_to_recordset(%s::jsonb) AS x (artigo TEXT, dispositivo TEXT, ordem INTEGER, rotulo TEXT, texto TEXT, parte TEXT, nota TEXT, endereco TEXT, "
    "em_vigor BOOLEAN, situacao TEXT, saiu_em TEXT, impressao TEXT) ON CONFLICT ON CONSTRAINT dispositivo_da_lei_redacao DO UPDATE SET "
    + ", ".join(f"{c} = EXCLUDED.{c}" for c in _MUDAM)
    + f" WHERE ({', '.join(f'd.{c}' for c in _MUDAM)}) IS DISTINCT FROM ({', '.join(f'EXCLUDED.{c}' for c in _MUDAM)}) RETURNING (xmax = 0) AS nova")


def _dispositivos(brutos: Any) -> list[Dispositivo]:
    if not isinstance(brutos, list) or not brutos:
        raise PedidoInvalido("a norma veio sem dispositivos")
    saida = []
    for x in brutos:
        if not isinstance(x, dict) or not set(x) <= set(CAMPOS_DO_DISPOSITIVO) or not all(isinstance(x.get(c), str) and x[c].strip() for c in ("artigo", "dispositivo", "texto")):
            raise PedidoInvalido(f"dispositivo fora do formato: {str(x)[:120]}")
        saida.append(Dispositivo(**{"rotulo": "", **x}))
    return saida


def gravar(con: db.Conexao, lei: dict, dispositivos: list, dia: str) -> dict:
    """Guarda a norma como a fonte a mostra em `dia` (AAAA-MM-DD). Devolve o que entrou, o que mudou (antes e depois) e o que saiu."""
    if not isinstance(lei, dict) or set(lei) != set(CAMPOS_DA_LEI) or not re.fullmatch(r"\d{4}-\d\d-\d\d", str(dia)):
        raise PedidoInvalido(f"a norma tem de trazer {', '.join(CAMPOS_DA_LEI)}, e o dia no formato AAAA-MM-DD")
    todos = _dispositivos(dispositivos)
    chave = lei["chave"]
    guardados = {(x["artigo"], x["dispositivo"]): x for x in con.execute(
        "SELECT artigo, dispositivo, impressao, texto FROM dispositivo_da_lei WHERE lei = %s AND em_vigor", (chave,)).fetchall()}
    linhas: dict[tuple[str, str, str], dict] = {}
    hoje: dict[tuple[str, str], dict] = {}
    outras = {(d.artigo, d.dispositivo): d.situacao for d in todos if d.situacao in ("revogado", "vetado")}
    for ordem, d in enumerate(todos, 1):
        linha = {**{c: getattr(d, c) for c in CAMPOS_DO_DISPOSITIVO}, "endereco": d.endereco or lei["endereco"], "ordem": ordem, "em_vigor": d.em_vigor,
                 "impressao": leis_corte.impressao(d.texto)}
        if d.em_vigor:
            if (d.artigo, d.dispositivo) in hoje:
                raise PedidoInvalido(f"o art. {d.artigo}, {d.dispositivo}, veio duas vezes em vigor")
            hoje[(d.artigo, d.dispositivo)] = linha
        guardada = linhas.get((d.artigo, d.dispositivo, linha["impressao"]))
        if guardada is None or d.em_vigor:      # o texto que saiu e voltou fica com a linha de hoje
            linhas[(d.artigo, d.dispositivo, linha["impressao"])] = linha
    sairam = [k for k in guardados if k not in hoje]
    if lei["em_vigor"] and len(sairam) > max(10, SOME_NO_MAXIMO * len(guardados)):
        raise LeituraPelaMetade(f"{lei['nome']}: a leitura de hoje não traz {len(sairam)} dos {len(guardados)} dispositivos guardados")
    mudaram = [k for k, x in guardados.items() if k in hoje and hoje[k]["impressao"] != x["impressao"]]
    entraram = [k for k in hoje if k not in guardados]
    fora = [{"artigo": a, "dispositivo": d, "situacao": "alterado" if (a, d) in hoje else outras.get((a, d), "saiu_da_fonte")} for a, d in mudaram + sairam]
    with db.escrever(con):
        con.execute(_GUARDA_A_LEI, (*(lei[c] for c in CAMPOS_DA_LEI), len({a for a, _ in hoje}), len(hoje), leis_corte.impressao_da_lei(todos), dia, dia))
        if fora:
            con.execute(_TIRA_DE_VIGOR, (dia, json.dumps(fora), chave))
        gravadas = con.execute(_GUARDA_OS_DISPOSITIVOS, (chave, dia, json.dumps(list(linhas.values()), ensure_ascii=False))).fetchall()
    primeira = not guardados
    mudou = [] if primeira else (
        [{"artigo": a, "dispositivo": d, "antes": guardados[(a, d)]["texto"], "depois": hoje[(a, d)]["texto"]} for a, d in mudaram]
        + [{"artigo": a, "dispositivo": d, "antes": guardados[(a, d)]["texto"], "depois": None} for a, d in sairam]
        + [{"artigo": a, "dispositivo": d, "antes": None, "depois": hoje[(a, d)]["texto"]} for a, d in entraram])
    return {"chave": chave, "primeira_vez": primeira, "dispositivos": len(hoje), "linhas_novas": sum(1 for x in gravadas if x["nova"]),
            "linhas_arrumadas": sum(1 for x in gravadas if not x["nova"]), "mudou": mudou,
            "exigencias": exigencias_que_dependem(con, lei, mudou) if mudou else []}


def estado(con: db.Conexao) -> list[dict]:
    """As normas guardadas, com a impressão digital e o dia da última conferência."""
    return [dict(x) for x in con.execute("SELECT chave, nome, vale_em, fonte, endereco, em_vigor, artigos, dispositivos, impressao, lida_em, conferida_em "
                                         "FROM lei_guardada ORDER BY chave").fetchall()]


def exigencias_que_dependem(con: db.Conexao, lei: dict, mudou: Sequence[dict]) -> list[dict]:
    """As exigências que o redator recebe com o artigo que as obriga (tabela exigencia_do_documento_da_compra) e que citam o que mudou."""
    if lei["tipo"] not in ("lei", "decreto") or (lei["tipo"] == "decreto") != (lei["esfera"] == "municipal"):
        return []                       # a lista de exigências só tem a lei federal e o decreto do município
    achadas = con.execute("SELECT documento, exigencia, artigo, dispositivo FROM exigencia_do_documento_da_compra WHERE retirada_em IS NULL AND norma = %s "
                          "AND numero = %s AND ano = %s AND artigo = ANY(%s) ORDER BY chave",
                          (lei["tipo"], lei["numero"], lei["ano"], sorted({m["artigo"] for m in mudou}))).fetchall()
    return [dict(x) for x in achadas if any(m["artigo"] == x["artigo"] and leis_citadas.depende(x["dispositivo"], m["dispositivo"]) for m in mudou)][:LIMITE_DE_FRASES]


# ---------- achar a norma pelo nome ----------

def achar_lei(con: db.Conexao, nome: str, onde: Sequence[str] = ()) -> dict:
    """'Lei 14.133/2021', 'LC 123', 'NR-6', 'RDC 682/2022', 'CLT' ou a chave. O decreto do município pede o município em `onde`."""
    if not isinstance(nome, str) or not nome.strip():
        raise PedidoInvalido("diga a norma, como em 'Lei 14.133/2021'")
    por_chave = con.execute("SELECT * FROM lei_guardada WHERE chave = %s", (nome.strip().lower(),)).fetchone()
    if por_chave:
        return dict(por_chave)
    lida = leis_citadas.norma_do_nome(nome)
    if lida is None:
        raise LeiForaDoSistema(f"não entendi a norma '{nome[:80]}'")
    tipo, numero, ano = lida
    achadas = con.execute("SELECT * FROM lei_guardada WHERE tipo = %s AND numero = %s AND (%s::int IS NULL OR ano = %s) AND (vale_em = 'Brasil' OR vale_em = ANY(%s))",
                          (tipo, numero, ano, ano, list(onde))).fetchall()
    if len(achadas) != 1:
        raise LeiForaDoSistema(f"a norma '{nome[:80]}' " + ("não está guardada" if not achadas else f"serve para {', '.join(x['nome'] for x in achadas)}"))
    return dict(achadas[0])


# ---------- abrir os artigos de um assunto ----------

@lru_cache(maxsize=1)
def assuntos() -> dict[str, list[dict]]:
    """A lista de assuntos: o nome, sem acento, e os artigos dele."""
    lista = json.loads(ASSUNTOS.read_text(encoding="utf-8"))["assuntos"]
    return {_simples(nome): x["artigos"] for x in lista for nome in (x["assunto"], *x.get("outros_nomes", []))}


def _simples(texto: str) -> str:
    return so_espacos(texto).lower().translate(str.maketrans(ACENTOS, SEM_ACENTOS))


_PROCURA = f"""
WITH pedidas AS (SELECT DISTINCT unnest(tsvector_to_array(to_tsvector('portuguese'::regconfig, translate(lower(%s), '{ACENTOS}', '{SEM_ACENTOS}')))) AS palavra),
casam AS (
    SELECT d.lei, d.artigo, d.dispositivo, p.palavra FROM pedidas p
    JOIN dispositivo_da_lei d ON d.em_vigor AND d.busca @@ quote_literal(p.palavra)::tsquery
    JOIN lei_guardada l ON l.chave = d.lei AND l.em_vigor AND (l.vale_em = 'Brasil' OR l.vale_em = ANY(%s)) AND (%s::text[] IS NULL OR l.chave = ANY(%s))),
por_dispositivo AS (SELECT lei, artigo, dispositivo, count(*) AS juntas FROM casam GROUP BY lei, artigo, dispositivo),
por_artigo AS (SELECT lei, artigo, count(DISTINCT palavra) AS palavras, count(*) AS vezes FROM casam GROUP BY lei, artigo)
SELECT a.lei, a.artigo FROM por_artigo a JOIN (SELECT lei, artigo, max(juntas) AS juntas FROM por_dispositivo GROUP BY lei, artigo) j USING (lei, artigo)
WHERE a.palavras = (SELECT count(*) FROM pedidas) ORDER BY j.juntas DESC, a.vezes DESC, a.lei, a.artigo LIMIT %s"""


def abrir_assunto(con: db.Conexao, assunto: str, *, onde: Sequence[str] = (), leis: Sequence[str] | None = None, limite: int = LIMITE_DE_ARTIGOS) -> list[dict]:
    """Os artigos em vigor de um assunto, inteiros. `onde` diz o estado e o município da compra, porque o decreto de um município não vale em outro."""
    if not isinstance(assunto, str) or not re.search(r"\w", assunto):
        raise PedidoInvalido("diga o assunto, como em 'banheiro químico'")
    chaves = [achar_lei(con, x, onde)["chave"] for x in leis] if leis else None
    da_lista = [(x["lei"], x["artigo"]) for x in assuntos().get(_simples(assunto), []) if chaves is None or x["lei"] in chaves]
    pares = da_lista or [(x["lei"], x["artigo"]) for x in con.execute(_PROCURA, (assunto, list(onde), chaves, chaves, limite)).fetchall()]
    return abrir_artigos(con, pares[:max(1, limite)], onde=onde)


def abrir_artigos(con: db.Conexao, pares: Sequence[tuple[str, str]], *, onde: Sequence[str] = ()) -> list[dict]:
    """Cada artigo pedido (chave da norma, artigo) com todos os dispositivos em vigor, na ordem pedida. O que não está guardado ou não vale ali não vem."""
    if not pares:
        return []
    linhas = con.execute(
        "SELECT p.vez, l.nome, l.vale_em, l.fonte, l.conferida_em, d.lei, d.artigo, d.dispositivo, d.rotulo, d.texto, d.parte, d.nota, d.endereco, d.lida_em, d.impressao "
        "FROM unnest(%s::text[], %s::text[]) WITH ORDINALITY AS p (lei, artigo, vez) JOIN lei_guardada l ON l.chave = p.lei AND (l.vale_em = 'Brasil' OR l.vale_em = ANY(%s)) "
        "JOIN dispositivo_da_lei d ON d.lei = p.lei AND d.artigo = p.artigo AND d.em_vigor ORDER BY p.vez, d.ordem",
        ([a for a, _ in pares], [b for _, b in pares], list(onde))).fetchall()
    saida: dict[int, dict] = {}
    for x in linhas:
        artigo = saida.setdefault(x["vez"], {c: x[c] for c in ("lei", "nome", "vale_em", "artigo", "parte", "fonte", "endereco", "conferida_em")} | {"em_vigor": True, "dispositivos": []})
        artigo["dispositivos"].append({c: x[c] for c in ("dispositivo", "rotulo", "texto", "nota", "endereco", "lida_em", "impressao")})
    for artigo in saida.values():
        artigo["texto"] = "\n".join(f"{d['rotulo']} {d['texto']}".strip() for d in artigo["dispositivos"])
    return list(saida.values())


def artigos_da_lei(con: db.Conexao, chave: str, artigos: Sequence[str]) -> list[dict]:
    """Alguns artigos de uma norma, pela chave dela, para quem lê a lei. Vale também para a norma de um estado ou de um município."""
    lei = con.execute("SELECT nome, vale_em, ementa, endereco FROM lei_guardada WHERE chave = %s", (chave,)).fetchone()
    if lei is None or not isinstance(artigos, list) or not artigos:
        raise PedidoInvalido("diga a chave da norma guardada e os artigos")
    achados = abrir_artigos(con, [(chave, a) for a in artigos], onde=[lei["vale_em"]])
    return [{"artigo": x["artigo"], "parte": x["parte"], "texto": x["texto"], "nome": lei["nome"], "vale_em": lei["vale_em"], "ementa": lei["ementa"], "endereco": lei["endereco"]} for x in achados]


# ---------- conferir um trecho ----------

def _acha(trecho: str, texto: str) -> int:
    """Onde o trecho está no texto, começando e acabando em palavra inteira, ou -1."""
    antes, depois = trecho[:1].isalnum(), trecho[-1:].isalnum()
    i = texto.find(trecho)
    while i >= 0:
        fim = i + len(trecho)
        if not (antes and i and texto[i - 1].isalnum()) and not (depois and texto[fim:fim + 1].isalnum()):
            return i
        i = texto.find(trecho, i + 1)
    return -1


def conferir_trecho(con: db.Conexao, lei: str, trecho: str, *, artigo: str | None = None, onde: Sequence[str] = ()) -> dict:
    """Diz se o trecho está no texto em vigor da norma, e em que dispositivos. O trecho que só existe numa redação antiga volta com existe falso e saiu_em."""
    if not isinstance(trecho, str) or not re.search(r"\w", trecho):
        raise PedidoInvalido("o trecho está vazio")
    norma = achar_lei(con, lei, onde)
    procurado = so_espacos(trecho)
    linhas = con.execute("SELECT artigo, dispositivo, rotulo, texto, endereco, lida_em, em_vigor, situacao, saiu_em FROM dispositivo_da_lei "
                         "WHERE lei = %s AND (%s::text IS NULL OR artigo = %s) ORDER BY em_vigor DESC, ordem, id", (norma["chave"], artigo, artigo)).fetchall()
    texto, comecos = "", []
    for x in (x for x in linhas if x["em_vigor"]):
        comecos.append((len(texto), x))
        texto += so_espacos(f"{x['rotulo']} {x['texto']}") + " "
    i = _acha(procurado, texto)
    resposta = {"existe": i >= 0, "lei": norma["nome"], "chave": norma["chave"], "artigo": None, "dispositivos": [], "endereco": norma["endereco"], "lida_em": None, "saiu_em": None}
    if i >= 0:
        fim = i + len(procurado)
        dentro = [x for k, (comeco, x) in enumerate(comecos) if comeco < fim and (k + 1 == len(comecos) or comecos[k + 1][0] > i)]
        return resposta | {"artigo": dentro[0]["artigo"], "dispositivos": [f"art. {x['artigo']}, {x['dispositivo']}" for x in dentro], "endereco": dentro[0]["endereco"], "lida_em": dentro[0]["lida_em"]}
    for x in linhas:
        if not x["em_vigor"] and _acha(procurado, so_espacos(f"{x['rotulo']} {x['texto']}")) >= 0:
            return resposta | {"artigo": x["artigo"], "dispositivos": [f"art. {x['artigo']}, {x['dispositivo']}"], "endereco": x["endereco"], "saiu_em": x["saiu_em"] or x["situacao"]}
    return resposta
