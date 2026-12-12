"""As cidades que compõem cada consórcio (passo 4 do desenho de 11/12/2026): a gravação e as leituras da tabela
cidades_que_compoem_cada_consorcio, pelas operações consorcios.* da função do banco.

Entrada: os pares consórcio e cidade que o leitor dos contratos do TCE-MG produz no Mac
(contato/fontes/tce_mg_consorcios.py), cada um com de onde veio e a data do contrato mais recente entre os dois.

Processamento: gravar() confere cada par, deixa de fora o consórcio que não está no cadastro (orgao), o CNPJ que está
no cadastro com outro tipo e a cidade que não está no mapa (municipio), grava o par novo e, no par que já existe, só
troca a fonte por uma mais forte (o contrato de rateio vale mais do que outro contrato) e a data por uma mais recente.
Nenhuma linha sai, e orgao, municipio e publicacao não são tocadas.

Saída: cidades_de_um_consorcio() lista as cidades de um consórcio, consorcios_de_uma_cidade() lista os consórcios que
uma cidade compõe, e contar() diz quantos consórcios do cadastro têm cidade conhecida, quantos não têm e quantos são de
Minas.
"""
from __future__ import annotations

import re
from typing import Any

from contato import db
from contato.publicacao import PedidoInvalido

TABELA = "cidades_que_compoem_cada_consorcio"
RATEIO = "contrato_de_rateio_no_tce_mg"
OUTRO_CONTRATO = "outro_contrato_no_tce_mg"
FONTES = (RATEIO, OUTRO_CONTRATO)   # da mais forte para a mais fraca, os mesmos valores do CHECK da migração 0016
LIMITE_DE_LINHAS = 5000
TETO_DA_LEITURA_MS = 20_000
MINAS = "31"                        # os dois primeiros dígitos do IBGE de toda cidade de Minas Gerais
QUANTOS_CNPJS_VOLTAM = 50

_CNPJ = re.compile(r"^\d{14}$")
_IBGE = re.compile(r"^\d{7}$")
_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_OBRIGATORIOS = ("cnpj_do_consorcio", "ibge_da_cidade", "de_onde_veio")
_CAMPOS = _OBRIGATORIOS + ("contrato_mais_recente_em",)

# A fonte só muda para o rateio, e a data só muda para uma mais recente. O WHERE deixa a linha igual quando nada disso
# acontece, e aí nada volta no RETURNING. xmax = 0 é a linha que acabou de nascer.
_GRAVA = f"""
INSERT INTO {TABELA} (cnpj_do_consorcio, ibge_da_cidade, de_onde_veio, contrato_mais_recente_em, lido_em)
VALUES (%(cnpj_do_consorcio)s, %(ibge_da_cidade)s, %(de_onde_veio)s, %(contrato_mais_recente_em)s, %(agora)s)
ON CONFLICT (cnpj_do_consorcio, ibge_da_cidade) DO UPDATE SET
  de_onde_veio = CASE WHEN EXCLUDED.de_onde_veio = %(rateio)s THEN EXCLUDED.de_onde_veio ELSE {TABELA}.de_onde_veio END,
  contrato_mais_recente_em = GREATEST({TABELA}.contrato_mais_recente_em, EXCLUDED.contrato_mais_recente_em),
  lido_em = EXCLUDED.lido_em
WHERE {TABELA}.de_onde_veio IS DISTINCT FROM
        CASE WHEN EXCLUDED.de_onde_veio = %(rateio)s THEN EXCLUDED.de_onde_veio ELSE {TABELA}.de_onde_veio END
   OR {TABELA}.contrato_mais_recente_em IS DISTINCT FROM
        GREATEST({TABELA}.contrato_mais_recente_em, EXCLUDED.contrato_mais_recente_em)
RETURNING (xmax = 0) AS nova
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
                gravada = con.execute(_GRAVA, {**par, "agora": agora, "rateio": RATEIO}).fetchone()
                if gravada is None:
                    resultado["ja_estavam_iguais"] += 1
                elif gravada["nova"]:
                    resultado["gravadas"] += 1
                else:
                    resultado["atualizadas"] += 1
    resultado["consorcios_fora_do_cadastro"] = sorted(fora_do_cadastro)[:QUANTOS_CNPJS_VOLTAM]
    return resultado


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
