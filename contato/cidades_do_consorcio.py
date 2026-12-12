"""As cidades que compõem cada consórcio (passo 4 do desenho de 11/12/2026): a gravação e as leituras da tabela
cidades_que_compoem_cada_consorcio, pelas operações consorcios.* da função do banco.

Entrada, por duas fontes. A primeira são os pares consórcio e cidade que o leitor dos contratos do TCE-MG produz no
Mac (contato/fontes/tce_mg_consorcios.py), cada um com de onde veio e a data do contrato mais recente entre os dois, e
que chegam prontos em gravar(). A segunda é a própria tabela publicacao: o contrato ou empenho do Portal Nacional
(fonte pncp, etapa contrato) que uma cidade (esfera M) publicou com um consórcio como fornecedor
(publicacao.fornecedor_cnpj) diz que a cidade compõe o consórcio, e gravar_pelo_portal() tira os pares daí, numa fatia
de publicada_em, com "rateio" no objeto separando o contrato de rateio do outro contrato. A segunda fonte cobre o
Brasil inteiro, e é ela que dá cidade ao consórcio de fora de Minas.

Processamento: as duas gravações deixam de fora o consórcio que não está no cadastro (orgao), o CNPJ que está no
cadastro com outro tipo e a cidade que não está no mapa (municipio), gravam o par novo e, no par que já existe, só
trocam a fonte por uma mais forte (o contrato de rateio, do TCE-MG ou do Portal, vale mais do que outro contrato) e a
data por uma mais recente. Nenhuma linha sai, e orgao, municipio e publicacao não são tocadas.

Saída: cidades_de_um_consorcio() lista as cidades de um consórcio, consorcios_de_uma_cidade() lista os consórcios que
uma cidade compõe, e contar() diz quantos consórcios do cadastro têm cidade conhecida, quantos não têm e quantos são de
Minas.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from contato import db
from contato.publicacao import PedidoInvalido

TABELA = "cidades_que_compoem_cada_consorcio"
RATEIO = "contrato_de_rateio_no_tce_mg"
OUTRO_CONTRATO = "outro_contrato_no_tce_mg"
RATEIO_NO_PORTAL = "contrato_de_rateio_no_portal"
OUTRO_CONTRATO_NO_PORTAL = "outro_contrato_no_portal"
# Da mais forte para a mais fraca, os mesmos valores do CHECK da tabela (os dois do TCE-MG na migração 0016, os dois do
# Portal na 0018). O rateio das duas fontes tem a mesma
# força, e o outro contrato das duas também: a fonte só muda quando a nova é rateio e a gravada não é.
FONTES = (RATEIO, RATEIO_NO_PORTAL, OUTRO_CONTRATO, OUTRO_CONTRATO_NO_PORTAL)
RATEIOS = (RATEIO, RATEIO_NO_PORTAL)
FONTES_DO_PORTAL = (RATEIO_NO_PORTAL, OUTRO_CONTRATO_NO_PORTAL)
LIMITE_DE_LINHAS = 5000
TETO_DA_LEITURA_MS = 20_000
MINAS = "31"                        # os dois primeiros dígitos do IBGE de toda cidade de Minas Gerais
QUANTOS_CNPJS_VOLTAM = 50
FONTE_DO_PORTAL = "pncp"
ESFERA_MUNICIPAL = "M"
DIAS_POR_FATIA = 15                 # a leitura de 12/12/2026 fechou em fatias de meio mês, abaixo dos 10 s por consulta
MESES_LIDOS = 12                    # a tabela publicacao guarda os contratos dos últimos 12 meses

_CNPJ = re.compile(r"^\d{14}$")
_IBGE = re.compile(r"^\d{7}$")
_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_LIMITE_DE_PUBLICADA_EM = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}([+-]\d{2}:\d{2})?)?$")
_OBRIGATORIOS = ("cnpj_do_consorcio", "ibge_da_cidade", "de_onde_veio")
_CAMPOS = _OBRIGATORIOS + ("contrato_mais_recente_em",)

# A fonte só muda para um rateio quando a gravada não é rateio, e a data só muda para uma mais recente. O WHERE deixa a
# linha igual quando nada disso acontece, e aí nada volta no RETURNING. xmax = 0 é a linha que acabou de nascer.
_FONTE_QUE_FICA = (f"CASE WHEN EXCLUDED.de_onde_veio = ANY(%(rateios)s) AND NOT ({TABELA}.de_onde_veio = ANY(%(rateios)s)) "
                   f"THEN EXCLUDED.de_onde_veio ELSE {TABELA}.de_onde_veio END")
_GRAVA = f"""
INSERT INTO {TABELA} (cnpj_do_consorcio, ibge_da_cidade, de_onde_veio, contrato_mais_recente_em, lido_em)
VALUES (%(cnpj_do_consorcio)s, %(ibge_da_cidade)s, %(de_onde_veio)s, %(contrato_mais_recente_em)s, %(agora)s)
ON CONFLICT (cnpj_do_consorcio, ibge_da_cidade) DO UPDATE SET
  de_onde_veio = {_FONTE_QUE_FICA},
  contrato_mais_recente_em = GREATEST({TABELA}.contrato_mais_recente_em, EXCLUDED.contrato_mais_recente_em),
  lido_em = EXCLUDED.lido_em
WHERE {TABELA}.de_onde_veio IS DISTINCT FROM {_FONTE_QUE_FICA}
   OR {TABELA}.contrato_mais_recente_em IS DISTINCT FROM
        GREATEST({TABELA}.contrato_mais_recente_em, EXCLUDED.contrato_mais_recente_em)
RETURNING (xmax = 0) AS nova
"""

# Os pares do Portal numa fatia de publicada_em: o contrato ou empenho (etapa contrato) que uma cidade (esfera M)
# publicou com um consórcio do cadastro como fornecedor. A fatia é o que deixa a leitura dentro do teto, pelo índice
# idx_publicacao_fonte_dia (fonte, etapa, publicada_em): a tabela inteira passa de 2 milhões de linhas. A data do par é
# a assinatura, ou o dia da publicação quando a fonte não trouxe a assinatura. A cidade fora do mapa sai contada.
_PARES_DO_PORTAL = f"""
SELECT p.fornecedor_cnpj AS cnpj_do_consorcio, p.ibge AS ibge_da_cidade,
       BOOL_OR(p.objeto ILIKE '%%rateio%%') AS rateio,
       MAX(COALESCE(p.assinada_em, substr(p.publicada_em, 1, 10))) AS contrato_mais_recente_em,
       COUNT(*) AS contratos, (m.ibge IS NOT NULL) AS cidade_no_mapa
FROM publicacao p
JOIN orgao o ON o.cnpj = p.fornecedor_cnpj AND o.tipo = 'consorcio'
LEFT JOIN municipio m ON m.ibge = p.ibge
WHERE p.fonte = %(fonte)s AND p.etapa = 'contrato' AND p.esfera = %(esfera)s
  AND p.ibge IS NOT NULL AND p.fornecedor_cnpj IS NOT NULL
  AND (%(de)s::text IS NULL OR p.publicada_em >= %(de)s)
  AND (%(ate)s::text IS NULL OR p.publicada_em < %(ate)s)
GROUP BY p.fornecedor_cnpj, p.ibge, m.ibge
ORDER BY 1, 2
"""

_CONSORCIO = "SELECT cnpj, razao AS nome, ibge AS ibge_da_sede, tipo FROM orgao WHERE cnpj = %(cnpj)s"
_CIDADES = f"""
SELECT c.ibge_da_cidade AS ibge, m.nome AS cidade, m.uf, c.de_onde_veio, c.contrato_mais_recente_em,
       (c.ibge_da_cidade = o.ibge) AS e_a_sede
FROM {TABELA} c
JOIN municipio m ON m.ibge = c.ibge_da_cidade
JOIN orgao o ON o.cnpj = c.cnpj_do_consorcio
WHERE c.cnpj_do_consorcio = %(cnpj)s
ORDER BY m.uf, m.nome, c.ibge_da_cidade
"""

_CIDADE = "SELECT ibge, nome AS cidade, uf FROM municipio WHERE ibge = %(ibge)s"
_CONSORCIOS = f"""
SELECT c.cnpj_do_consorcio AS cnpj, o.razao AS nome, o.ibge AS ibge_da_sede, c.de_onde_veio, c.contrato_mais_recente_em
FROM {TABELA} c
JOIN orgao o ON o.cnpj = c.cnpj_do_consorcio
WHERE c.ibge_da_cidade = %(ibge)s
ORDER BY o.razao, c.cnpj_do_consorcio
"""

_CONTAGEM = f"""
WITH consorcio AS (
  SELECT o.cnpj, substr(o.ibge, 1, 2) = %(minas)s AS de_minas, COUNT(c.ibge_da_cidade) AS cidades,
         COALESCE(BOOL_OR(c.ibge_da_cidade = o.ibge), false) AS sede_entre_as_cidades
  FROM orgao o
  LEFT JOIN {TABELA} c ON c.cnpj_do_consorcio = o.cnpj
  WHERE o.tipo = 'consorcio'
  GROUP BY o.cnpj, o.ibge
)
SELECT COUNT(*) AS no_cadastro,
       COUNT(*) FILTER (WHERE cidades > 0) AS com_cidades_conhecidas,
       COUNT(*) FILTER (WHERE cidades = 0) AS sem_cidades_conhecidas,
       COUNT(*) FILTER (WHERE cidades >= 2) AS com_duas_cidades_ou_mais,
       COUNT(*) FILTER (WHERE sede_entre_as_cidades) AS com_a_sede_entre_as_cidades,
       COUNT(*) FILTER (WHERE de_minas) AS de_minas_no_cadastro,
       COUNT(*) FILTER (WHERE de_minas AND cidades > 0) AS de_minas_com_cidades_conhecidas,
       COUNT(*) FILTER (WHERE de_minas AND cidades = 0) AS de_minas_sem_cidades_conhecidas,
       COALESCE(SUM(cidades), 0) AS pares
FROM consorcio
"""
_PARES_POR_FONTE = f"SELECT de_onde_veio, COUNT(*) AS pares FROM {TABELA} GROUP BY de_onde_veio ORDER BY de_onde_veio"


def _ler(con: db.Conexao, sql: str, parametros: dict) -> list:
    con.execute(f"SET statement_timeout = {TETO_DA_LEITURA_MS}")
    try:
        return con.execute(sql, parametros).fetchall()
    finally:
        con.execute("RESET statement_timeout")


def _um(con: db.Conexao, sql: str, parametros: dict):
    linhas = _ler(con, sql, parametros)
    return linhas[0] if linhas else None


def _conferir_cnpj(valor: Any, nome: str) -> str:
    if not isinstance(valor, str) or not _CNPJ.match(valor):
        raise PedidoInvalido(f"{nome} tem de ter 14 digitos")
    return valor


def _conferir_ibge(valor: Any, nome: str) -> str:
    if not isinstance(valor, str) or not _IBGE.match(valor):
        raise PedidoInvalido(f"{nome} tem de ter 7 digitos")
    return valor


def _conferir_par(linha: Any, posicao: int) -> dict:
    if not isinstance(linha, dict) or not set(_OBRIGATORIOS) <= set(linha) <= set(_CAMPOS):
        raise PedidoInvalido(f"linha {posicao}: os campos sao cnpj_do_consorcio, ibge_da_cidade, de_onde_veio e "
                             "contrato_mais_recente_em (opcional)")
    data = linha.get("contrato_mais_recente_em")
    if data is not None and (not isinstance(data, str) or not _DATA.match(data)):
        raise PedidoInvalido(f"linha {posicao}: contrato_mais_recente_em tem de ser uma data AAAA-MM-DD ou nula")
    if linha["de_onde_veio"] not in FONTES:
        raise PedidoInvalido(f"linha {posicao}: de_onde_veio tem de ser um de {', '.join(FONTES)}")
    return {"cnpj_do_consorcio": _conferir_cnpj(linha["cnpj_do_consorcio"], f"linha {posicao}: cnpj_do_consorcio"),
            "ibge_da_cidade": _conferir_ibge(linha["ibge_da_cidade"], f"linha {posicao}: ibge_da_cidade"),
            "de_onde_veio": linha["de_onde_veio"], "contrato_mais_recente_em": data}


def _gravar_par(con: db.Conexao, par: dict, agora: str, resultado: dict) -> None:
    """Um INSERT ... ON CONFLICT, dentro da transação de quem chama, e a contagem em gravadas, atualizadas ou
    ja_estavam_iguais."""
    gravada = con.execute(_GRAVA, {**par, "agora": agora, "rateios": list(RATEIOS)}).fetchone()
    if gravada is None:
        resultado["ja_estavam_iguais"] += 1
    elif gravada["nova"]:
        resultado["gravadas"] += 1
    else:
        resultado["atualizadas"] += 1


def gravar(con: db.Conexao, linhas: Any) -> dict:
    """Grava os pares consórcio e cidade, numa transação. O par cujo consórcio não está em orgao, cujo CNPJ está em
    orgao com outro tipo, ou cuja cidade não está em municipio fica de fora e é contado, e o pedido inteiro é recusado
    antes de qualquer gravação quando um par vem fora da regra."""
    if not isinstance(linhas, list) or not linhas:
        raise PedidoInvalido("linhas tem de ser uma lista com pelo menos um par")
    if len(linhas) > LIMITE_DE_LINHAS:
        raise PedidoInvalido(f"linhas tem de ter ate {LIMITE_DE_LINHAS} pares por pedido")
    pares = [_conferir_par(linha, posicao) for posicao, linha in enumerate(linhas, start=1)]
    cnpjs = sorted({par["cnpj_do_consorcio"] for par in pares})
    ibges = sorted({par["ibge_da_cidade"] for par in pares})
    resultado = {"gravadas": 0, "atualizadas": 0, "ja_estavam_iguais": 0, "consorcio_fora_do_cadastro": 0,
                 "nao_e_consorcio_no_cadastro": 0, "cidade_fora_do_mapa": 0}
    fora_do_cadastro: set[str] = set()
    agora = db.agora_iso()
    with db.escrever(con):
        tipos = {linha["cnpj"]: linha["tipo"]
                 for linha in con.execute("SELECT cnpj, tipo FROM orgao WHERE cnpj = ANY(%s)", (cnpjs,))}
        no_mapa = {linha["ibge"] for linha in con.execute("SELECT ibge FROM municipio WHERE ibge = ANY(%s)", (ibges,))}
        for par in pares:
            tipo = tipos.get(par["cnpj_do_consorcio"])
            if tipo is None:
                resultado["consorcio_fora_do_cadastro"] += 1
                fora_do_cadastro.add(par["cnpj_do_consorcio"])
            elif tipo != "consorcio":
                resultado["nao_e_consorcio_no_cadastro"] += 1
            elif par["ibge_da_cidade"] not in no_mapa:
                resultado["cidade_fora_do_mapa"] += 1
            else:
                _gravar_par(con, par, agora, resultado)
    resultado["consorcios_fora_do_cadastro"] = sorted(fora_do_cadastro)[:QUANTOS_CNPJS_VOLTAM]
    return resultado


def _limite_de_publicada_em(nome: str, valor: Any) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str) or not _LIMITE_DE_PUBLICADA_EM.match(valor):
        raise PedidoInvalido(f"{nome} tem de ser uma data AAAA-MM-DD (ou data e hora ISO) ou nula")
    return valor


def pares_do_portal(con: db.Conexao, publicada_de: Any = None, publicada_ate: Any = None) -> dict:
    """Só lê: os pares consórcio e cidade que os contratos do Portal Nacional provam numa fatia de publicada_em
    (de inclusive, ate exclusive, as duas opcionais). Só o fornecedor que está em orgao com tipo consorcio entra, e a
    cidade compradora fora do mapa sai contada em vez de virar par."""
    de, ate = _limite_de_publicada_em("publicada_de", publicada_de), _limite_de_publicada_em("publicada_ate", publicada_ate)
    if de is not None and ate is not None and de >= ate:
        raise PedidoInvalido("publicada_de tem de vir antes de publicada_ate")
    lidos = _ler(con, _PARES_DO_PORTAL, {"fonte": FONTE_DO_PORTAL, "esfera": ESFERA_MUNICIPAL, "de": de, "ate": ate})
    pares = [{"cnpj_do_consorcio": linha["cnpj_do_consorcio"], "ibge_da_cidade": linha["ibge_da_cidade"],
              "de_onde_veio": RATEIO_NO_PORTAL if linha["rateio"] else OUTRO_CONTRATO_NO_PORTAL,
              "contrato_mais_recente_em": linha["contrato_mais_recente_em"]}
             for linha in lidos if linha["cidade_no_mapa"]]
    return {"fatia": {"publicada_de": de, "publicada_ate": ate}, "pares": pares,
            "contratos_lidos": sum(int(linha["contratos"]) for linha in lidos),
            "cidade_fora_do_mapa": sum(1 for linha in lidos if not linha["cidade_no_mapa"])}


_CONTAGENS = ("contratos_lidos", "pares", "cidade_fora_do_mapa", "gravadas", "atualizadas", "ja_estavam_iguais")


def _fonte_dos_pares(pares: dict[tuple[str, str], str]) -> dict:
    """Quantos pares cada fonte do Portal prova, a partir do mapa par -> fonte mais forte."""
    por_fonte = {fonte: 0 for fonte in FONTES_DO_PORTAL}
    for fonte in pares.values():
        por_fonte[fonte] += 1
    return por_fonte


def _gravar_pelo_portal(con: db.Conexao, de: Any, ate: Any, so_contar: bool) -> tuple[dict, dict[tuple[str, str], str]]:
    """A leitura de uma fatia e a gravação dela, com o mapa dos pares achados (consórcio e cidade -> fonte) para quem
    soma fatias sem contar duas vezes o par que aparece em mais de uma."""
    achado = pares_do_portal(con, de, ate)
    pares = {(par["cnpj_do_consorcio"], par["ibge_da_cidade"]): par["de_onde_veio"] for par in achado["pares"]}
    consorcios = {cnpj for cnpj, _ in pares}
    resultado = {"fatia": achado["fatia"], "gravou": not so_contar, "contratos_lidos": achado["contratos_lidos"],
                 "pares": len(pares), "consorcios": len(consorcios), "por_fonte": _fonte_dos_pares(pares),
                 "cidade_fora_do_mapa": achado["cidade_fora_do_mapa"], "gravadas": 0, "atualizadas": 0,
                 "ja_estavam_iguais": 0}
    if not so_contar and achado["pares"]:
        agora = db.agora_iso()
        with db.escrever(con):
            for par in achado["pares"]:
                _gravar_par(con, par, agora, resultado)
    return resultado, pares


def gravar_pelo_portal(con: db.Conexao, publicada_de: Any = None, publicada_ate: Any = None,
                       so_contar: Any = False) -> dict:
    """Grava os pares de pares_do_portal numa transação, com a mesma regra de força e de data de gravar(). Com
    so_contar não grava nada e devolve a mesma contagem. orgao, municipio e publicacao não são tocadas."""
    if not isinstance(so_contar, bool):
        raise PedidoInvalido("so_contar tem de ser true ou false")
    return _gravar_pelo_portal(con, publicada_de, publicada_ate, so_contar)[0]


def fatias_de_publicada_em(ate: date, meses: int = MESES_LIDOS, dias: int = DIAS_POR_FATIA) -> list[tuple[str, str]]:
    """As fatias [de, ate) de publicada_em que cobrem os últimos meses até o dia ate (inclusive), da mais antiga para a
    mais nova, cada uma com dias dias. A última termina no dia seguinte a ate, para o próprio ate entrar. O começo é o
    mesmo dia do mês, meses atrás (ou o dia 28, quando o dia não existe naquele mês)."""
    if meses < 1 or dias < 1:
        raise PedidoInvalido("meses e dias tem de ser 1 ou mais")
    fim = ate + timedelta(days=1)
    anos_atras, mes = divmod(fim.month - 1 - meses, 12)
    de = fim.replace(year=fim.year + anos_atras, month=mes + 1, day=min(fim.day, 28))
    fatias: list[tuple[str, str]] = []
    while de < fim:
        proximo = min(de + timedelta(days=dias), fim)
        fatias.append((de.isoformat(), proximo.isoformat()))
        de = proximo
    return fatias


def gravar_pelo_portal_em_fatias(con: db.Conexao, ate: date, meses: int = MESES_LIDOS, dias: int = DIAS_POR_FATIA,
                                 so_contar: bool = False) -> dict:
    """gravar_pelo_portal() fatia por fatia, nos últimos meses até o dia ate, somando as contagens. Cada fatia é uma
    transação: a fatia que falha não desfaz as anteriores, e a falha sobe."""
    fatias = fatias_de_publicada_em(ate, meses, dias)
    soma: dict = {"fatias": len(fatias), "publicada_de": fatias[0][0], "publicada_ate": fatias[-1][1],
                  "gravou": not so_contar, **{campo: 0 for campo in _CONTAGENS}}
    pares: dict[tuple[str, str], str] = {}                 # o par que aparece em duas fatias conta uma vez, pela mais forte
    for de, ate_da_fatia in fatias:
        parcial, achados = _gravar_pelo_portal(con, de, ate_da_fatia, so_contar)
        for par, fonte in achados.items():
            if fonte in RATEIOS or par not in pares:
                pares[par] = fonte
        for campo in _CONTAGENS:
            if campo != "pares":
                soma[campo] += parcial[campo]
    soma["pares"], soma["por_fonte"] = len(pares), _fonte_dos_pares(pares)
    soma["consorcios"] = len({cnpj for cnpj, _ in pares})
    return soma


def cidades_de_um_consorcio(con: db.Conexao, cnpj: Any) -> dict:
    """As cidades que compõem um consórcio, pela ordem de UF e nome, e se a sede dele está entre elas. Só lê."""
    cnpj = _conferir_cnpj(cnpj, "cnpj")
    orgao = _um(con, _CONSORCIO, {"cnpj": cnpj})
    cidades = [dict(linha) for linha in _ler(con, _CIDADES, {"cnpj": cnpj})]
    return {"cnpj_do_consorcio": cnpj, "no_cadastro": orgao is not None,
            "nome": None if orgao is None else orgao["nome"],
            "ibge_da_sede": None if orgao is None else orgao["ibge_da_sede"],
            "tipo_no_cadastro": None if orgao is None else orgao["tipo"],
            "cidades": cidades, "total": len(cidades),
            "a_sede_esta_entre_as_cidades": any(cidade["e_a_sede"] for cidade in cidades)}


def consorcios_de_uma_cidade(con: db.Conexao, ibge: Any) -> dict:
    """Os consórcios que uma cidade compõe, pela ordem do nome. Só lê."""
    ibge = _conferir_ibge(ibge, "ibge")
    cidade = _um(con, _CIDADE, {"ibge": ibge})
    consorcios = [dict(linha) for linha in _ler(con, _CONSORCIOS, {"ibge": ibge})]
    return {"ibge_da_cidade": ibge, "no_mapa": cidade is not None,
            "cidade": None if cidade is None else cidade["cidade"], "uf": None if cidade is None else cidade["uf"],
            "consorcios": consorcios, "total": len(consorcios)}


def contar(con: db.Conexao) -> dict:
    """Quantos consórcios do cadastro têm cidade conhecida, quantos não têm, quantos são de Minas (pela sede), quantos
    têm duas cidades ou mais e quantos têm a sede entre as cidades, mais os pares por fonte. Só lê."""
    conta = _um(con, _CONTAGEM, {"minas": MINAS})
    por_fonte = {linha["de_onde_veio"]: int(linha["pares"]) for linha in _ler(con, _PARES_POR_FONTE, {})}
    return {"consorcios": {campo: int(conta[campo]) for campo in ("no_cadastro", "com_cidades_conhecidas",
                                                                   "sem_cidades_conhecidas", "com_duas_cidades_ou_mais",
                                                                   "com_a_sede_entre_as_cidades")},
            "de_minas": {"no_cadastro": int(conta["de_minas_no_cadastro"]),
                         "com_cidades_conhecidas": int(conta["de_minas_com_cidades_conhecidas"]),
                         "sem_cidades_conhecidas": int(conta["de_minas_sem_cidades_conhecidas"])},
            "pares": int(conta["pares"]),
            "pares_por_fonte": {fonte: por_fonte.get(fonte, 0) for fonte in FONTES}}
