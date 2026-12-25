"""O lado do banco da segunda leitura só dos números da página escaneada (Decisão 190 do Ramon, 23/12/2026, migração 0046).

Entrada: a conexão do banco do piloto. Quem grava a conferência junto do texto é documentos_da_compra.gravar_texto, com o que a leitura de
imagem mandou. Aqui ficam:
1- conferir_o_formato, que recusa a conferência fora do formato ou com posição que não aponta o número no texto.
2- numeros_em_duvida, que devolve a conferência como está guardada, e com_trecho, que põe em cada número o pedaço de texto em volta dele, na hora de ler: o da primeira leitura sai do texto guardado, pela
   posição que a conferência já tem, e o que só a segunda achou já vem com o dela. A busca da tela (contato/busca_do_piloto.py) e a base de
   leitura do redator (contato/base_de_leitura.py) usam a mesma função. fora_dos_trechos leva à base os números das páginas que não viram
   trecho (parte duvidosa, de outro tipo, repetida ou além do limite), com o tipo e a separação da parte.
3- A retomada: pendentes diz os arquivos com página que ficou sem a segunda leitura, paginas_pendentes devolve o texto delas, e completar
   junta o resultado à conferência guardada. A página de antes da migração tem a coluna nula e nunca entra (Decisão 186, "Não reler"). O
   arquivo que o portal recusou vem por último, e o que está na lista dos recusados espera como na fila da leitura (25/12/2026).
Nada aqui escolhe uma das leituras, e a forma de mostrar a divergência ao servidor ainda não foi decidida.
"""
from __future__ import annotations

import re
from typing import Any

from psycopg.types.json import Jsonb

from contato import db
from contato import fila_da_leitura_de_imagem as fila
from contato.cpf_no_texto import OCULTO, cpf_mal_lido_com_bolinhas, ponta_com_bolinhas, sem_cpf, tem_a_palavra_cpf

MAXIMO_DE_NUMEROS = 3000   # o mesmo de contato/conferencia_dos_numeros.py (o teste confere), que não entra aqui por causa do numpy
MAXIMO_DO_NUMERO = 200
MAXIMO_DO_TRECHO = 400
TRECHO = 40                # caracteres de cada lado do número, o mesmo de contato/conferencia_dos_numeros.py (o teste confere)
MAXIMO_FORA_DOS_TRECHOS = 3000   # números fora dos trechos numa resposta, para ela caber na função do banco. O total sai sempre
MAXIMO_DE_TENTATIVAS = 3   # a segunda leitura que falha três vezes não é mais tentada. O tempo que acaba não conta como tentativa
MAXIMO_DE_DOCUMENTOS = 500
_CAMPOS = {"arquivo_sha256", "paginas_conferidas", "paginas_pendentes", "paginas_sem_conferencia", "numeros"}
_CAMPOS_DO_NUMERO = {"pagina", "primeira", "segunda", "inicio", "fim", "trecho"}
_CAMPOS_DA_PENDENTE = {"pagina", "no_pdf", "giro", "dentro", "tentativas"}
_TEM_PENDENTE = "jsonb_array_length(t.conferencia_dos_numeros -> 'paginas_pendentes') > 0"


class ForaDoFormato(ValueError):
    """A conferência não segue o formato da migração 0046."""


def _inteiro(valor: Any, minimo: int = 0) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool) and valor >= minimo


def conferir_o_formato(conferencia: Any, texto: str) -> None:
    """A conferência no formato da migração 0046, com cada página uma vez só e cada posição apontando no texto o número que ela diz."""
    erro = ForaDoFormato("conferencia_dos_numeros fora do formato: " + ", ".join(sorted(_CAMPOS)))
    if not isinstance(conferencia, dict) or set(conferencia) != _CAMPOS:
        raise erro
    sha, listas = conferencia["arquivo_sha256"], [conferencia[c] for c in _CAMPOS - {"arquivo_sha256"}]
    if not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{64}", sha) or not all(isinstance(v, list) for v in listas) \
            or len(conferencia["numeros"]) > MAXIMO_DE_NUMEROS:
        raise erro
    for p in conferencia["paginas_conferidas"]:
        if not isinstance(p, dict) or set(p) != {"pagina", "inicio", "fim"} or not _inteiro(p["pagina"], 1) \
                or not _inteiro(p["inicio"]) or not _inteiro(p["fim"], p["inicio"]) or p["fim"] > len(texto):
            raise erro
    for p in conferencia["paginas_pendentes"]:
        if not isinstance(p, dict) or set(p) != _CAMPOS_DA_PENDENTE or not _inteiro(p["pagina"], 1) or not _inteiro(p["no_pdf"], 1) \
                or p["giro"] not in (0, 90, 180, 270) or not _inteiro(p["tentativas"]) \
                or not isinstance(p["dentro"], list) or not all(isinstance(n, str) for n in p["dentro"]):
            raise erro
    if not all(_inteiro(p, 1) for p in conferencia["paginas_sem_conferencia"]):
        raise erro
    paginas = [p["pagina"] for c in ("paginas_conferidas", "paginas_pendentes") for p in conferencia[c]] + conferencia["paginas_sem_conferencia"]
    if len(set(paginas)) != len(paginas):
        raise erro
    for n in conferencia["numeros"]:
        if not isinstance(n, dict) or set(n) != _CAMPOS_DO_NUMERO or not _inteiro(n["pagina"], 1) \
                or (n["primeira"] is None and n["segunda"] is None) \
                or any(n[c] is not None and (not isinstance(n[c], str) or len(n[c]) > teto)
                       for c, teto in (("primeira", MAXIMO_DO_NUMERO), ("segunda", MAXIMO_DO_NUMERO), ("trecho", MAXIMO_DO_TRECHO))):
            raise erro
        if n["primeira"] is None:
            if n["inicio"] is not None or n["fim"] is not None:
                raise erro
        elif not _inteiro(n["inicio"]) or not _inteiro(n["fim"]) or texto[n["inicio"]:n["fim"]] != n["primeira"]:
            raise erro


def numeros_em_duvida(con: db.Conexao, documentos: list[tuple[str, int]]) -> dict[tuple[str, int], dict]:
    """Só lê: a conferência dos números de cada arquivo pedido (migração 0046), pela compra e pelo sequencial. O arquivo que ninguém
    conferiu (texto digital ou de antes de 23/12/2026) não vem na resposta."""
    if not documentos:
        return {}
    linhas = con.execute(
        "SELECT t.chave_compra, t.sequencial_documento, t.conferencia_dos_numeros AS conferencia FROM texto_do_documento_da_compra t "
        "JOIN unnest(%s::text[], %s::int[]) AS x(chave, seq) ON t.chave_compra = x.chave AND t.sequencial_documento = x.seq "
        "WHERE t.conferencia_dos_numeros IS NOT NULL", ([c for c, _ in documentos], [s for _, s in documentos])).fetchall()
    return {(l["chave_compra"], int(l["sequencial_documento"])): l["conferencia"] for l in linhas}


_PEDACO_DE_CPF = r"[\d\s.,:;/'’%*\-\u2010-\u2015]*"   # algarismos e os separadores que a leitura de imagem põe entre eles
_RESTO_DE_PALAVRA = re.compile(r"[^\W\d_]{0,2}(?![^\W\d_])")   # o que o corte deixou de uma palavra: "o nº 123" ou "º 123"
_ONZE = re.compile(r"(?<!\d)\d{11}(?!\d)")   # sozinho num sinal, o número de 11 algarismos é CPF mal lido até prova em contrário
_NOVE = re.compile(r"\d{3}\.\d{3}\.\d{3}")
VOLTA = 45   # caracteres de cada lado do número onde se procura a palavra CPF e o resto do número


def _e_cpf(numero: str | None) -> bool:
    return numero is not None and (sem_cpf(numero) != numero or cpf_mal_lido_com_bolinhas(numero) != numero or bool(_ONZE.fullmatch(numero)))


def _segunda_e_cpf(numero: str | None) -> bool:
    """A segunda leitura parte em dois o CPF com espaço ou travessão antes dos 2 finais, e eles se calculam a partir dos 9 primeiros."""
    return _e_cpf(numero) or numero is not None and bool(_NOVE.fullmatch(numero))


def _bolinhas(texto: str) -> str:
    return re.sub(r"\d", "•", texto)


def _trecho_guardado_sem_cpf(trecho: str, numero: str, pagina_com_cpf: bool = False) -> tuple[str, bool]:
    """O trecho que a segunda leitura guardou, sem CPF, e se o próprio número é CPF ou parte de um. O trecho foi cortado antes de ir ao banco, e
    o CPF partido pelo corte não é reconhecido: os algarismos encostados no começo ou no fim viram bolinhas, salvo o número em dúvida. Na página que
    tem a palavra CPF somem também os que vêm depois de letras na ponta ("IDA 45 67"), porque o corte pode ter levado a palavra."""
    o_numero = re.compile(rf"(?<!\d){re.escape(numero)}(?!\d)")
    falta = {"P": "C", "F": "CP"}.get(trecho[:1].upper(), "") if re.match(r"P?F\b", trecho, re.IGNORECASE) else ""   # a palavra CPF cortada
    limpo = _ONZE.sub("•" * 11, cpf_mal_lido_com_bolinhas(falta + trecho)[len(falta):])
    if _segunda_e_cpf(numero) or len(o_numero.findall(limpo)) != len(o_numero.findall(trecho)):
        return _bolinhas(limpo), True
    comeco, fim = re.match(_PEDACO_DE_CPF, limpo).end(), re.search(_PEDACO_DE_CPF + "$", limpo).start()
    a, b = min((m.span() for m in o_numero.finditer(limpo)), key=lambda l: abs(l[0] + l[1] - len(limpo)), default=(0, 0))
    # o corte pode ter levado a palavra CPF: o começo do trecho é lido como se ela viesse logo antes
    resto = _RESTO_DE_PALAVRA.match(trecho)
    pulo = resto.end() if resto else len(trecho)
    como_cpf = trecho[:pulo] + cpf_mal_lido_com_bolinhas("CPF " + trecho[pulo:], sem_rotulo=True)[4:]
    ponta = ponta_com_bolinhas(trecho[:a]) + trecho[a:] if pagina_com_cpf else trecho
    # a faixa da ponta some inteira, menos o número: na borda da página, o igual a ele que está no meio pode ser um pedaço do CPF
    return "".join("•" if ch.isdigit() and (k < comeco or k >= fim or "•" in (como_cpf[k], ponta[k])) and not a <= k < b else ch
                   for k, ch in enumerate(limpo)), False


def _cpf_com_a_segunda(texto: str, n: dict) -> list[tuple[int, int]]:
    """Os pedaços do texto que formam um CPF quando a segunda leitura entra no lugar da primeira ("111.222.33 - 96" com a segunda
    "111.222.333"), para o CPF não ser deduzido das duas. Lista vazia quando não formam."""
    antes, depois = texto[max(0, n["inicio"] - VOLTA):n["inicio"]], texto[n["fim"]:n["fim"] + VOLTA]
    junto = cpf_mal_lido_com_bolinhas(antes + n["segunda"] + depois)
    if junto[len(antes):len(antes) + len(n["segunda"])] == n["segunda"]:
        return []
    cauda = len(antes) + len(n["segunda"])
    return [(n["inicio"], n["fim"]), *((n["inicio"] - len(antes) + k, n["inicio"] - len(antes) + k + 1) for k, ch in enumerate(antes) if junto[k] != ch),
            *((n["fim"] + k, n["fim"] + k + 1) for k, ch in enumerate(depois) if junto[cauda + k] != ch)]


def com_trecho(conferencia: dict, texto: str) -> list[dict]:
    """Os números da conferência, cada um com o trecho em volta dele. O número que está no texto guardado leva o pedaço do texto, sem passar
    da página dele. O que só a segunda leitura achou fica com o trecho dela, que já está guardado.

    O CPF não sai, nem na base do redator nem na busca da tela: ele vira bolinhas no texto antes do corte. Quando uma das duas leituras é um
    CPF, ou o número é parte de um, as duas somem e o lugar dele no trecho também vira bolinhas."""
    limites = {p["pagina"]: (p["inicio"], p["fim"]) for p in conferencia["paginas_conferidas"]}
    limpo = cpf_mal_lido_com_bolinhas(texto)   # as bolinhas guardam o tamanho do texto, e as posições continuam valendo
    lugares = []
    for n in conferencia["numeros"]:
        if n["inicio"] is not None:
            if _e_cpf(n["primeira"]) or _segunda_e_cpf(n["segunda"]):
                lugares.append((n["inicio"], n["fim"]))
            if n["segunda"] is not None:
                lugares += _cpf_com_a_segunda(texto, n)
    pedacos, ate = [], 0   # numa passada só: o texto pode ter mais de um milhão de caracteres
    for inicio, fim in sorted(lugares):
        if fim > ate:
            inicio = max(inicio, ate)
            pedacos += [limpo[ate:inicio], _bolinhas(limpo[inicio:fim])]
            ate = fim
    limpo = "".join([*pedacos, limpo[ate:]])
    escondidos = {i for i, n in enumerate(conferencia["numeros"]) if n["inicio"] is not None and limpo[n["inicio"]:n["fim"]] != n["primeira"]}
    com_cpf = {n["pagina"] for n in conferencia["numeros"] if n["trecho"] and tem_a_palavra_cpf(n["trecho"])}
    com_cpf |= {pagina for pagina, (comeco, fim) in limites.items() if tem_a_palavra_cpf(texto[comeco:fim])}
    saida = []
    for i, n in enumerate(conferencia["numeros"]):
        trecho, esconde = n["trecho"], i in escondidos
        if n["inicio"] is not None:
            comeco, fim = limites.get(n["pagina"], (0, len(texto)))
            trecho = " ".join(limpo[max(comeco, n["inicio"] - TRECHO):min(fim, n["fim"] + TRECHO)].split())
        elif trecho is not None:
            trecho, esconde = _trecho_guardado_sem_cpf(trecho, n["segunda"], n["pagina"] in com_cpf)
        else:
            esconde = _segunda_e_cpf(n["segunda"])
        saida.append({**n, **({c: n[c] and OCULTO for c in ("primeira", "segunda")} if esconde else {}), "trecho": trecho})
    return saida


def conferencias_com_trecho(con: db.Conexao, chaves: list[str]) -> dict[tuple[str, int], dict]:
    """Só lê: a conferência de cada arquivo conferido das compras pedidas, já com o trecho em volta de cada número."""
    if not chaves:
        return {}
    linhas = con.execute(
        "SELECT chave_compra, sequencial_documento, texto, conferencia_dos_numeros AS conferencia FROM texto_do_documento_da_compra "
        "WHERE chave_compra = ANY(%s) AND conferencia_dos_numeros IS NOT NULL ORDER BY chave_compra, sequencial_documento", (chaves,)).fetchall()
    return {(l["chave_compra"], int(l["sequencial_documento"])): {**l["conferencia"], "numeros": com_trecho(l["conferencia"], l["texto"])}
            for l in linhas}


def numeros_da_pagina(conferencia: dict | None, pagina: int) -> list[dict] | None:
    """Os números em dúvida de uma página, com as duas leituras e o trecho. Lista vazia quando as duas concordam em tudo, e None quando a
    página não foi conferida, porque página sem conferência não é página sem erro."""
    if conferencia is None or all(p["pagina"] != pagina for p in conferencia["paginas_conferidas"]):
        return None
    return [{"primeira": n["primeira"], "segunda": n["segunda"], "trecho": n["trecho"]} for n in conferencia["numeros"] if n["pagina"] == pagina]


def fora_dos_trechos(con: db.Conexao, conferidos: dict[tuple[str, int], dict], nos_trechos: set[tuple[str, int, int]]) -> dict:
    """Só lê: os números em dúvida das páginas que não estão em `nos_trechos` (compra, documento, página), por página, com o tipo e a separação
    de cada parte vigente que tem a página. Só o número e o trecho dele saem daqui, e nunca o texto da parte que a base deixa de fora.
    `total` conta todos, também quando a lista para em MAXIMO_FORA_DOS_TRECHOS."""
    por_pagina: dict[tuple[str, int, int], list[dict]] = {}
    for (chave, sequencial), conferencia in conferidos.items():
        for n in conferencia["numeros"]:
            if (chave, sequencial, n["pagina"]) not in nos_trechos:
                por_pagina.setdefault((chave, sequencial, n["pagina"]), []).append({c: n[c] for c in ("primeira", "segunda", "trecho")})
    if not por_pagina:
        return {"total": 0, "paginas": []}
    partes: dict[tuple[str, int], list[dict]] = {}
    for l in con.execute(
            "SELECT chave_compra, sequencial_documento, ordem, tipo, separacao, pagina_inicial, pagina_final FROM parte_do_documento_da_compra "
            "WHERE vigente AND chave_compra = ANY(%s) ORDER BY chave_compra, sequencial_documento, ordem",
            (sorted({chave for chave, _, _ in por_pagina}),)).fetchall():
        partes.setdefault((l["chave_compra"], int(l["sequencial_documento"])), []).append(l)
    paginas, cabem = [], MAXIMO_FORA_DOS_TRECHOS
    for (chave, sequencial, pagina), numeros in sorted(por_pagina.items()):
        if cabem <= 0:
            break
        paginas.append({"chave_compra": chave, "sequencial_documento": sequencial, "pagina": pagina,
                        "partes": [{"ordem": p["ordem"], "tipo": p["tipo"], "separacao": p["separacao"]}
                                   for p in partes.get((chave, sequencial), []) if p["pagina_inicial"] <= pagina <= p["pagina_final"]],
                        "numeros": numeros[:cabem]})
        cabem -= len(numeros)
    return {"total": sum(map(len, por_pagina.values())), "paginas": paginas}


# ---------- a retomada das páginas que ficaram sem a segunda leitura

def pendentes(con: db.Conexao) -> dict:
    """Só lê: os arquivos com página pendente, do texto mais antigo para o mais novo, e por último os que o portal já recusou. A coluna nula (a
    página antiga) não passa no filtro."""
    linhas = con.execute(
        "SELECT t.chave_compra, t.sequencial_documento, jsonb_array_length(t.conferencia_dos_numeros -> 'paginas_pendentes') AS paginas "
        "FROM texto_do_documento_da_compra t LEFT JOIN leitura_de_imagem_do_documento f ON f.chave_compra = t.chave_compra "
        f"AND f.sequencial_documento = t.sequencial_documento WHERE {_TEM_PENDENTE} AND NOT COALESCE({fila.NA_ESPERA_DA_RECUSA}, FALSE) "
        f"ORDER BY {fila.RECUSADO}, t.gravado_em, t.chave_compra, t.sequencial_documento LIMIT %s",
        (fila.corte_dos_recusados(), MAXIMO_DE_DOCUMENTOS)).fetchall()
    return {"documentos": [{"chave_compra": l["chave_compra"], "sequencial_documento": int(l["sequencial_documento"]),
                            "paginas": int(l["paginas"])} for l in linhas]}


def _linha(con: db.Conexao, chave_compra: Any, sequencial_documento: Any, trava: str = "") -> dict:
    if not isinstance(chave_compra, str) or not _inteiro(sequencial_documento):
        raise ForaDoFormato("chave_compra tem de ser um texto e sequencial_documento um inteiro")
    linha = con.execute(
        "SELECT texto, md5(texto) AS md5, conferencia_dos_numeros AS conferencia FROM texto_do_documento_da_compra WHERE chave_compra = %s "
        "AND sequencial_documento = %s AND conferencia_dos_numeros IS NOT NULL" + trava, (chave_compra, sequencial_documento)).fetchone()
    if linha is None:
        raise ForaDoFormato("o arquivo nao tem conferencia dos numeros")
    return linha


def paginas_pendentes(con: db.Conexao, *, chave_compra: str, sequencial_documento: int) -> dict:
    """Só lê: as páginas pendentes de um arquivo, com o texto da primeira leitura, onde ele começa e onde está a imagem de cada uma."""
    linha = _linha(con, chave_compra, sequencial_documento)
    paginas, inicio, inicios = linha["texto"].split("\f"), 0, []
    for p in paginas:
        inicios.append(inicio)
        inicio += len(p) + 1
    return {"md5_do_texto": linha["md5"], "arquivo_sha256": linha["conferencia"]["arquivo_sha256"], "paginas": [
        {**p, "inicio": inicios[p["pagina"] - 1], "texto": paginas[p["pagina"] - 1]}
        for p in linha["conferencia"]["paginas_pendentes"] if p["pagina"] <= len(paginas)]}


def completar(con: db.Conexao, *, chave_compra: str, sequencial_documento: int, md5_do_texto: str, paginas_conferidas: list,
              paginas_sem_conferencia: list, paginas_que_falharam: list, numeros: list) -> dict:
    """Junta à conferência guardada o resultado das páginas retomadas. Só entra página que está pendente, e só se o texto ainda é o mesmo.

    A que falhou conta uma tentativa e continua pendente até MAXIMO_DE_TENTATIVAS. Depois vai para paginas_sem_conferencia."""
    if not all(isinstance(v, list) for v in (paginas_conferidas, paginas_sem_conferencia, paginas_que_falharam, numeros)) \
            or not all(isinstance(p, dict) and "pagina" in p for p in (*paginas_conferidas, *numeros)):
        raise ForaDoFormato("as paginas e os numeros tem de vir em listas")
    with db.escrever(con):
        linha = _linha(con, chave_compra, sequencial_documento, " FOR UPDATE")
        guardada = linha["conferencia"]
        fila.esquecer_recusa(con, chave_compra, sequencial_documento)
        if linha["md5"] != md5_do_texto:   # outra leitura trocou o texto: a conferência dela é outra
            return {"gravado": False, "paginas_pendentes": len(guardada["paginas_pendentes"])}
        esperadas = {p["pagina"] for p in guardada["paginas_pendentes"]}
        conferidas = [p["pagina"] for p in paginas_conferidas]
        if not set(conferidas) | set(paginas_sem_conferencia) | set(paginas_que_falharam) <= esperadas \
                or not {n["pagina"] for n in numeros} <= set(conferidas):
            raise ForaDoFormato("so entra pagina que esta pendente, e numero de pagina conferida agora")
        sem = list(paginas_sem_conferencia)
        if len(guardada["numeros"]) + len(numeros) > MAXIMO_DE_NUMEROS:
            sem, paginas_conferidas, conferidas, numeros = sem + conferidas, [], [], []
        ficam = []
        for p in guardada["paginas_pendentes"]:
            if p["pagina"] in conferidas or p["pagina"] in sem:
                continue
            p = {**p, "tentativas": p["tentativas"] + (p["pagina"] in paginas_que_falharam)}
            if p["tentativas"] >= MAXIMO_DE_TENTATIVAS:
                sem.append(p["pagina"])
            else:
                ficam.append(p)
        nova = {**guardada, "paginas_pendentes": ficam,
                "paginas_conferidas": sorted(guardada["paginas_conferidas"] + paginas_conferidas, key=lambda p: p["pagina"]),
                "paginas_sem_conferencia": sorted(guardada["paginas_sem_conferencia"] + sem),
                "numeros": sorted(guardada["numeros"] + numeros, key=lambda n: n["pagina"])}
        conferir_o_formato(nova, linha["texto"])
        con.execute("UPDATE texto_do_documento_da_compra SET conferencia_dos_numeros = %s WHERE chave_compra = %s AND sequencial_documento = %s",
                    (Jsonb(nova), chave_compra, sequencial_documento))
    return {"gravado": True, "paginas_pendentes": len(ficam)}
