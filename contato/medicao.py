"""Duas medições da base de contratos, só de leitura (10/12/2026).

As duas leem a tabela publicacao, que tem perto de 1,6 milhão de linhas, e uma passada inteira leva uns 11 s, contra o
limite de 15 s da função do banco. Por isso cada uma lê uma fatia por pedido, e quem chama soma as fatias
(scripts/mede_base.py). Nenhuma das duas chama db.escrever: elas não pegam a trava de escrita e não seguram ninguém. O
statement_timeout de 12 s corta a leitura que passar do tempo, e o pedido volta com erro em vez de morrer no limite.

1- atraso_de_publicacao: nos contratos, quantos dias passam entre a assinatura (assinada_em) e a publicação na fonte
   (publicada_em). A fatia é um intervalo de publicada_em, que o índice idx_publicacao_fonte_dia atende. A saída é o
   histograma de dias (que soma entre fatias), os contratos sem data de assinatura, e exemplos de atraso grande.
2- orgaos_municipais_por_tipo: os órgãos da esfera municipal, agrupados por poder e tipo. A fatia é um intervalo de
   CNPJ, que o índice idx_publicacao_orgao atende, e cada órgão cai numa fatia só. A tabela publicacao não tem campo
   de natureza do órgão: tem esfera, poder, o nome do órgão e a unidade. O tipo vem do mapa de órgãos (tabela orgao,
   coluna tipo) quando o CNPJ está lá com tipo diferente de outro, e do nome do órgão nos demais (classificar).
"""
from __future__ import annotations

import math
import unicodedata
from typing import Any

from contato import db
from contato.publicacao import PedidoInvalido

TETO_DA_LEITURA_MS = 12_000
EXEMPLOS = 5
EXEMPLO_DE_DIAS = 91    # o exemplo de atraso grande tem mais de 90 dias
EXEMPLO_ATE_DIAS = 1825  # e no máximo 5 anos, para a data digitada errada não virar exemplo
NOMES_SEM_TIPO = 3
CAMPOS_DO_ORGAO_NA_PUBLICACAO = ("cnpj_orgao", "orgao", "unidade", "esfera", "poder")

_DIAS = "(substr(publicada_em, 1, 10)::date - substr(assinada_em, 1, 10)::date)"

# A ordem importa: o primeiro que casa com o nome sem acento vale. Consórcio e fundação vêm antes de fundo e de
# município, porque o nome deles costuma citar os dois ("consorcio intermunicipal de saude").
TIPOS_PELO_NOME = (
    ("consorcio", ("consorcio",)),
    ("fundacao", ("fundacao",)),
    ("camara", ("camara municipal", "camara de vereadores", "poder legislativo")),
    ("rpps", ("previdencia", "aposentadoria", "pensoes")),
    ("fundo_saude", ("fundo municipal de saude", "fundo de saude")),
    ("fundo_assistencia", ("fundo municipal de assistencia", "fundo de assistencia")),
    ("fundo_outro", ("fundo ",)),
    ("saae", ("agua e esgoto", "aguas e esgotos", "saae", "samae", "saneamento")),
    ("empresa_publica", ("empresa ", "companhia ", " s.a", " s/a", " ltda")),
    ("autarquia", ("autarquia", "departamento", "agencia ", "superintendencia", "instituto", "servico autonomo")),
    ("prefeitura", ("municipio", "prefeitura")),
)
METODO = ("tipo do mapa de orgaos (tabela orgao) quando o CNPJ esta la com tipo diferente de outro, e palavra do nome "
          "do orgao nos demais. A tabela publicacao nao tem campo de natureza do orgao: tem "
          + ", ".join(CAMPOS_DO_ORGAO_NA_PUBLICACAO))


def _ler(con: db.Conexao, sql: str, parametros: dict) -> list:
    """Uma leitura com teto de tempo. O teto volta ao padrão da sessão mesmo quando a leitura é cortada."""
    con.execute(f"SET statement_timeout = {TETO_DA_LEITURA_MS}")
    try:
        return con.execute(sql, parametros).fetchall()
    finally:
        con.execute("RESET statement_timeout")


def _limite_da_fatia(nome: str, valor: Any) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str) or not valor or len(valor) > 32:
        raise PedidoInvalido(f"{nome} tem de ser um texto de ate 32 letras")
    return valor


def _sem_acento(texto: str) -> str:
    return "".join(letra for letra in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(letra) != "Mn")


def classificar(tipo_no_mapa: str | None, nome: str | None) -> tuple[str, str]:
    """O tipo do órgão e o método que o deu: mapa (a tabela orgao) ou nome (palavra do nome do órgão)."""
    if tipo_no_mapa and tipo_no_mapa != "outro":
        return tipo_no_mapa, "mapa"
    limpo = _sem_acento(nome or "") + " "
    for tipo, palavras in TIPOS_PELO_NOME:
        if any(palavra in limpo for palavra in palavras):
            return tipo, "nome"
    return "outro", "nome"


def resumir_atraso(histograma: dict) -> dict:
    """Do histograma {dias: contratos}, a conta do atraso. O atraso negativo (publicado antes de assinar) fica fora da
    conta e é contado à parte. O percentil é o menor número de dias que cobre aquela fração dos contratos."""
    pares = sorted((int(dias), int(quantos)) for dias, quantos in histograma.items())
    validos = [(dias, quantos) for dias, quantos in pares if dias >= 0]
    total = sum(quantos for _, quantos in validos)
    resumo: dict = {"contratos_na_conta": total,
                    "com_atraso_negativo": sum(quantos for dias, quantos in pares if dias < 0)}
    if not total:
        return resumo

    def percentil(fracao: float) -> int:
        alvo, acumulado = math.ceil(fracao * total), 0
        for dias, quantos in validos:
            acumulado += quantos
            if acumulado >= alvo:
                return dias
        return validos[-1][0]

    resumo.update({"mediana": percentil(0.50), "p75": percentil(0.75), "p90": percentil(0.90),
                   "p95": percentil(0.95), "p99": percentil(0.99), "maior_atraso": validos[-1][0]})
    for corte in (60, 90):
        acima = sum(quantos for dias, quantos in validos if dias > corte)
        resumo[f"acima_de_{corte}_dias"] = acima
        resumo[f"fracao_acima_de_{corte}_dias"] = round(acima / total, 4)
    return resumo


def atraso_de_publicacao(con: db.Conexao, fonte: Any = "pncp", publicada_de: Any = None,
                         publicada_ate: Any = None) -> dict:
    """Os dias entre a assinatura e a publicação dos contratos de uma fatia de publicada_em. Só lê."""
    if not isinstance(fonte, str) or not fonte:
        raise PedidoInvalido("fonte tem de ser um texto")
    de, ate = _limite_da_fatia("publicada_de", publicada_de), _limite_da_fatia("publicada_ate", publicada_ate)
    condicoes = ["fonte = %(fonte)s", "etapa = 'contrato'", "publicada_em IS NOT NULL"]
    if de is not None:
        condicoes.append("publicada_em >= %(de)s")
    if ate is not None:
        condicoes.append("publicada_em < %(ate)s")
    onde = " AND ".join(condicoes)
    parametros = {"fonte": fonte, "de": de, "ate": ate, "dias_de": EXEMPLO_DE_DIAS, "dias_ate": EXEMPLO_ATE_DIAS}
    linhas = _ler(con, f"SELECT {_DIAS} AS dias, COUNT(*) AS quantos FROM publicacao WHERE {onde} GROUP BY 1", parametros)
    histograma = {str(linha[0]): linha[1] for linha in linhas if linha[0] is not None}
    exemplos = _ler(con, f"""
        SELECT orgao, municipio, uf, assinada_em, substr(publicada_em, 1, 10), {_DIAS}, md5(chave_origem)
          FROM publicacao
         WHERE {onde} AND assinada_em IS NOT NULL AND {_DIAS} BETWEEN %(dias_de)s AND %(dias_ate)s
         ORDER BY md5(chave_origem) LIMIT {EXEMPLOS}""", parametros)
    sem_publicacao = _ler(con, "SELECT COUNT(*) FROM publicacao WHERE fonte = %(fonte)s AND etapa = 'contrato' "
                               "AND publicada_em IS NULL", parametros)[0][0]
    return {
        "fatia": {"fonte": fonte, "publicada_de": de, "publicada_ate": ate},
        "histograma": histograma,
        "sem_data_de_assinatura": sum(linha[1] for linha in linhas if linha[0] is None),
        "sem_data_de_publicacao_na_base_inteira": sem_publicacao,
        # sorteio é o md5 da chave: quem junta as fatias fica com os menores, e o exemplo sai ao acaso entre os
        # contratos com atraso de EXEMPLO_DE_DIAS a EXEMPLO_ATE_DIAS dias, em vez de sair sempre o maior
        "exemplos": [{"orgao": linha[0], "municipio": linha[1], "uf": linha[2], "assinada_em": linha[3],
                      "publicada_em": linha[4], "dias": linha[5], "sorteio": linha[6]} for linha in exemplos],
        "faixa_dos_exemplos_em_dias": [EXEMPLO_DE_DIAS, EXEMPLO_ATE_DIAS],
        "resumo": resumir_atraso(histograma),
    }


def orgaos_municipais_por_tipo(con: db.Conexao, cnpj_de: Any = None, cnpj_ate: Any = None) -> dict:
    """Os órgãos municipais de uma fatia de CNPJ, por poder e tipo: órgãos, contratos e contratos com marca. Só lê."""
    de, ate = _limite_da_fatia("cnpj_de", cnpj_de), _limite_da_fatia("cnpj_ate", cnpj_ate)
    condicoes = ["p.esfera = 'M'", "p.cnpj_orgao IS NOT NULL"]
    if de is not None:
        condicoes.append("p.cnpj_orgao >= %(de)s")
    if ate is not None:
        condicoes.append("p.cnpj_orgao < %(ate)s")
    onde = " AND ".join(condicoes)
    parametros = {"de": de, "ate": ate}
    orgaos = _ler(con, f"""
        SELECT p.cnpj_orgao, MAX(p.orgao), MAX(p.poder), MAX(o.tipo),
               COUNT(*) FILTER (WHERE p.etapa = 'contrato'), COUNT(*)
          FROM publicacao p LEFT JOIN orgao o ON o.cnpj = p.cnpj_orgao
         WHERE {onde}
         GROUP BY p.cnpj_orgao""", parametros)
    marcas = _ler(con, f"""
        SELECT p.cnpj_orgao, m.produto, COUNT(*)
          FROM contrato_potencial m JOIN publicacao p ON p.fonte = m.fonte AND p.chave_origem = m.chave_origem
         WHERE {onde} AND p.etapa = 'contrato'
         GROUP BY p.cnpj_orgao, m.produto""", parametros)
    marcados: dict[str, dict[str, int]] = {}
    for cnpj, produto, quantos in marcas:
        marcados.setdefault(cnpj, {})[produto] = quantos
    grupos: dict[tuple, dict] = {}
    sem_tipo: list[str] = []
    for cnpj, nome, poder, tipo_no_mapa, contratos, publicacoes in orgaos:
        tipo, metodo = classificar(tipo_no_mapa, nome)
        if tipo == "outro" and len(sem_tipo) < NOMES_SEM_TIPO and nome:
            sem_tipo.append(nome)
        grupo = grupos.setdefault((poder or "", tipo, metodo), {
            "poder": poder, "tipo": tipo, "metodo": metodo, "orgaos": 0, "orgaos_com_contrato": 0,
            "orgaos_com_contrato_marcado": 0, "contratos": 0, "publicacoes": 0, "contratos_marcados_por_produto": {}})
        grupo["orgaos"] += 1
        grupo["orgaos_com_contrato"] += 1 if contratos else 0
        grupo["orgaos_com_contrato_marcado"] += 1 if cnpj in marcados else 0
        grupo["contratos"] += contratos
        grupo["publicacoes"] += publicacoes
        for produto, quantos in marcados.get(cnpj, {}).items():
            por_produto = grupo["contratos_marcados_por_produto"]
            por_produto[produto] = por_produto.get(produto, 0) + quantos
    return {"fatia": {"cnpj_de": de, "cnpj_ate": ate}, "grupos": [grupos[chave] for chave in sorted(grupos)],
            "nomes_sem_tipo": sem_tipo, "metodo": METODO, "campos_do_orgao_na_publicacao": list(CAMPOS_DO_ORGAO_NA_PUBLICACAO)}
