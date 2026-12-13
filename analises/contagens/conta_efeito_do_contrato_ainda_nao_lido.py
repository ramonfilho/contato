"""Conta, só lendo o banco da nuvem, quantos órgãos saem de "tem" quando o contrato ainda não lido passa a valer como
dúvida (13/12/2026).

Entrada: o banco da nuvem, lido pela operação consulta.ler da função contato-venda-banco com o perfil agentes. A
operação só lê, com 10 segundos e 500 linhas por pedido. O programa faz um pedido só.

O que acontece: a consulta monta as mesmas publicações que contato/situacao.py usa (o contrato e a compra achados por
termo, do órgão que assinou e da prefeitura quando quem assina é fundo ou secretaria) e calcula, para cada órgão e
produto, a situação por duas regras. A regra de antes é a do termo sozinho: o contrato de termo específico define a
situação, e o de pacote, sem IA ou serviço de gente não define. A regra de depois é a do contrato ainda não lido: todo
contrato sem linha em classificacao_do_contrato_potencial vale como dúvida, conta como "vence" e "contrato_vencido"
pelos filtros de data e não conta como "tem". A regra de depois supõe a tabela da classificação vazia, e a coluna
contratos_lidos da resposta mostra quantos contratos já tinham leitura (0 confirma a suposição).

Saída: na tela, em JSON, quantas linhas de órgão e produto e quantos órgãos estão em cada par de situação (antes e
depois), o total por situação de antes e o total geral. Nenhum nome de órgão sai do banco e nada é gravado.

    ~/.venvs/contato/bin/python analises/contagens/conta_efeito_do_contrato_ainda_nao_lido.py
"""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from contato import situacao  # noqa: E402

FUNCAO, PERFIL, REGIAO = "contato-venda-banco", "agentes", "us-east-1"
NIVEL = {0: "antes_e_depois", 1: "antes", 3: "total"}

_COLUNAS = f"""{{dono}}.cnpj AS cnpj_do_orgao, m.produto, p.etapa, {situacao._ORDEM_DO_DOCUMENTO} AS doc,
    (m.evidencia IN ({situacao._entre_aspas(situacao.EVIDENCIAS_DE_PRIORIDADE_BAIXA)})) AS baixa_pelo_termo,
    (c.em_duvida IS NULL) AS sem_leitura"""
_ORDENS_DA_DUVIDA = ", ".join(str(ordem) for ordem, nome in situacao._COM_EVIDENCIA.items()
                              if nome in situacao.SITUACOES_QUE_O_CONTRATO_EM_DUVIDA_DEFINE)
_SQL = f"""WITH par (produto, tipo_de_orgao) AS (SELECT * FROM unnest(%(produtos)s::text[], %(tipos)s::text[])),
evidencia AS (
  SELECT {_COLUNAS.format(dono="a")} {situacao._MARCADA}
    JOIN par ON par.produto = m.produto AND par.tipo_de_orgao = a.tipo
    WHERE p.etapa IN ('contrato', 'compra')
  UNION ALL
  SELECT {_COLUNAS.format(dono="prefeitura")} {situacao._MARCADA}
    JOIN orgao prefeitura ON prefeitura.ibge = a.ibge AND prefeitura.tipo = 'prefeitura' AND prefeitura.cnpj <> a.cnpj
    JOIN par ON par.produto = m.produto AND par.tipo_de_orgao = 'prefeitura'
    WHERE p.etapa IN ('contrato', 'compra') AND {situacao._CONTA_PARA_A_PREFEITURA}),
linha AS (
  SELECT cnpj_do_orgao, produto,
         MIN(CASE WHEN etapa = 'compra' OR NOT baixa_pelo_termo THEN doc END) AS antes,
         MIN(CASE WHEN etapa = 'compra' OR doc IN ({_ORDENS_DA_DUVIDA}) THEN doc END) AS depois,
         COUNT(*) FILTER (WHERE etapa = 'contrato' AND NOT sem_leitura) AS lidos,
         COUNT(*) FILTER (WHERE etapa = 'contrato') AS contratos
  FROM evidencia GROUP BY 1, 2)
SELECT GROUPING(antes, depois) AS nivel, antes, depois, COUNT(*) AS linhas, COUNT(DISTINCT cnpj_do_orgao) AS orgaos,
       SUM(lidos) AS contratos_lidos, SUM(contratos) AS contratos
FROM linha GROUP BY GROUPING SETS ((antes, depois), (antes), ()) ORDER BY 1, 2, 3"""


def _lista(valores: list[str]) -> str:
    return "ARRAY[" + ", ".join(f"'{valor}'" for valor in valores) + "]"


def consulta(agora: dt.datetime) -> str:
    """A consulta com os valores escritos nela, porque a consulta.ler recebe o texto e não recebe parâmetros."""
    hoje = agora.date()
    pares = situacao.pares_vendidos()
    return _SQL % {"hoje": f"'{hoje.isoformat()}'", "agora": f"'{agora.isoformat(timespec='seconds')}'",
                   "vence_ate": f"'{(hoje + dt.timedelta(days=situacao.DIAS_PARA_VENCER)).isoformat()}'",
                   "produtos": _lista([produto for produto, _ in pares]), "tipos": _lista([tipo for _, tipo in pares])}


def main() -> None:
    agora = dt.datetime.now(ZoneInfo("America/Sao_Paulo"))
    inicio = time.monotonic()
    with tempfile.TemporaryDirectory() as pasta:
        resposta = Path(pasta) / "resposta.json"
        subprocess.run(["aws", "lambda", "invoke", "--profile", PERFIL, "--region", REGIAO, "--function-name", FUNCAO,
                        "--cli-binary-format", "raw-in-base64-out", "--cli-read-timeout", "40",
                        "--payload", json.dumps({"op": "consulta.ler", "sql": consulta(agora)}), str(resposta)],
                       check=True, capture_output=True, text=True, timeout=45)
        corpo = json.loads(resposta.read_text(encoding="utf-8"))
    if not corpo.get("ok"):
        raise SystemExit(f"consulta.ler falhou: {json.dumps(corpo, ensure_ascii=False)[:600]}")
    nome = {None: None, **situacao._COM_EVIDENCIA}
    resultado = corpo["resultado"]  # a consulta.ler devolve os nomes das colunas numa lista e cada linha em outra
    lidas = [dict(zip(resultado["colunas"], valores)) for valores in resultado["linhas"]]
    linhas = [{"nivel": NIVEL[int(linha["nivel"])], "antes": nome[linha["antes"]], "depois": nome[linha["depois"]],
               "linhas_de_orgao_e_produto": int(linha["linhas"]), "orgaos": int(linha["orgaos"]),
               "contratos": int(linha["contratos"]), "contratos_lidos": int(linha["contratos_lidos"])}
              for linha in lidas]
    print(json.dumps({"hoje": agora.date().isoformat(), "segundos": round(time.monotonic() - inicio, 1),
                      "resultado": linhas}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
