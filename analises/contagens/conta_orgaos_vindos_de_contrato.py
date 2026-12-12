"""Conta, só lendo o banco da nuvem, quantos órgãos a inclusão vinda de contrato poria no cadastro e quantos órgãos do
cadastro estão sem publicação no período lido (12/12/2026).

Entrada: o banco da nuvem, lido pela operação consulta.ler da função contato-venda-banco com o perfil agentes. A
operação só lê, com 10 segundos e 500 linhas por pedido, e por isso a leitura anda em páginas pelo CNPJ.

O que acontece: o programa repete, em leitura, as duas fases de contato/orgao_vindo_do_contrato.py. Na primeira ele
lista os CNPJs com publicação que faltam no cadastro e classifica cada nome com a mesma função tipo_pelo_nome. Na
segunda ele busca a publicação mais recente com cidade de cada órgão classificado. Depois conta os órgãos do cadastro
sem publicação nos últimos 365 dias, por tipo, que é a conta de contato/orgao_sem_publicacao.py.

Saída: as contagens na tela, em JSON. Nenhum nome de órgão é gravado em arquivo e nada é gravado no banco.

    ~/.venvs/contato/bin/python analises/contagens/conta_orgaos_vindos_de_contrato.py
"""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from contato import orgao_vindo_do_contrato as vindo  # noqa: E402
from contato import situacao  # noqa: E402

FUNCAO, PERFIL, REGIAO = "contato-venda-banco", "agentes", "us-east-1"
PAGINA = 500
LOTE = 200

_CANDIDATOS = """
WITH RECURSIVE salto AS (
  (SELECT p.cnpj_orgao FROM publicacao p WHERE p.cnpj_orgao > '{depois}' ORDER BY p.cnpj_orgao LIMIT 1)
  UNION ALL
  SELECT (SELECT p.cnpj_orgao FROM publicacao p WHERE p.cnpj_orgao > s.cnpj_orgao ORDER BY p.cnpj_orgao LIMIT 1)
    FROM salto s WHERE s.cnpj_orgao IS NOT NULL)
SELECT s.cnpj_orgao AS cnpj, x.orgao AS nome, x.esfera
  FROM salto s
  CROSS JOIN LATERAL (SELECT p.orgao, p.esfera FROM publicacao p WHERE p.cnpj_orgao = s.cnpj_orgao LIMIT 1) x
 WHERE s.cnpj_orgao IS NOT NULL AND NOT EXISTS (SELECT 1 FROM orgao o WHERE o.cnpj = s.cnpj_orgao)
 LIMIT {pagina}"""

_MAIS_RECENTE = """
SELECT DISTINCT ON (p.cnpj_orgao) p.cnpj_orgao AS cnpj, p.orgao AS nome, p.esfera, p.ibge, m.uf,
       (m.ibge IS NOT NULL) AS cidade_no_mapa
  FROM publicacao p LEFT JOIN municipio m ON m.ibge = p.ibge
 WHERE p.cnpj_orgao IN ({cnpjs}) AND p.ibge IS NOT NULL AND p.orgao IS NOT NULL
 ORDER BY p.cnpj_orgao, p.publicada_em DESC NULLS LAST, p.fonte, p.chave_origem DESC"""

_SEM_PUBLICACAO = """
SELECT o.tipo, count(*) AS orgaos, count(*) FILTER (WHERE mu.uf = 'MG') AS de_minas,
       count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM publicacao p WHERE p.cnpj_orgao = o.cnpj)) AS sem_nenhuma_na_base
  FROM orgao o JOIN municipio mu ON mu.ibge = o.ibge
 WHERE NOT EXISTS (SELECT 1 FROM publicacao p WHERE p.cnpj_orgao = o.cnpj
                    AND (p.publicada_em IS NULL OR p.publicada_em >= '{primeiro}'))
 GROUP BY o.tipo ORDER BY o.tipo"""

_DIAS_LIDOS = """
SELECT count(DISTINCT dia) AS inteiros FROM progresso_da_leitura_por_data_e_fonte
 WHERE fonte = 'pncp' AND lista = '{lista}' AND dia BETWEEN '{primeiro}' AND '{ultimo}'
   AND (total_fonte IS NULL OR total_gravado * 100 >= total_fonte * {minimo})"""


def documentos_json(texto: str) -> list:
    """Os documentos JSON de um texto, na ordem: o aws lambda invoke escreve a resposta e o resumo na mesma saída."""
    leitor, achados, i = json.JSONDecoder(), [], 0
    while i < len(texto or ""):
        if texto[i] not in "{[":
            i += 1
            continue
        try:
            documento, fim = leitor.raw_decode(texto, i)
        except ValueError:
            i += 1
            continue
        achados.append(documento)
        i = fim
    return achados


def le(sql: str) -> list[dict]:
    """As linhas de uma consulta de leitura, cada uma como dicionário. Para o programa quando a função recusa."""
    r = subprocess.run(["aws", "lambda", "invoke", "--profile", PERFIL, "--region", REGIAO, "--function-name", FUNCAO,
                        "--cli-binary-format", "raw-in-base64-out", "--cli-read-timeout", "30",
                        "--payload", json.dumps({"op": "consulta.ler", "sql": " ".join(sql.split())}), "/dev/stdout"],
                       capture_output=True, text=True, check=False)
    resposta = next((d for d in documentos_json(r.stdout) if isinstance(d, dict) and "ok" in d), None)
    if not resposta or resposta.get("ok") is not True:
        raise SystemExit(f"a leitura falhou: {(resposta or {}).get('erro') or r.stderr[:300]}")
    resultado = resposta["resultado"]
    if resultado["cortada"]:
        raise SystemExit("a leitura veio cortada em 500 linhas, e a conta ficaria errada")
    return [dict(zip(resultado["colunas"], linha)) for linha in resultado["linhas"]]


def main() -> None:
    inicio = time.monotonic()
    candidatos: list[dict] = []
    depois = ""
    while True:
        pagina = le(_CANDIDATOS.format(depois=depois, pagina=PAGINA - 1))
        candidatos += pagina
        if len(pagina) < PAGINA - 1:
            break
        depois = max(linha["cnpj"] for linha in pagina)
    assert len({linha["cnpj"] for linha in candidatos}) == len(candidatos), "CNPJ repetido entre as paginas"

    pelo_nome = {linha["cnpj"]: vindo.tipo_pelo_nome(linha["nome"], linha["esfera"]) for linha in candidatos}
    pelo_nome = {cnpj: tipo for cnpj, tipo in pelo_nome.items() if tipo}
    limpos = [vindo._limpo(linha["nome"]) for linha in candidatos]
    # Desde 12/12/2026 a agência reguladora com "consórcio" no nome é consórcio e a associação de municípios é tipo
    # próprio (associacao_de_municipios). As duas contagens abaixo dizem quantos nomes de cada caso estão na lista.
    agencia_no_consorcio = sum(1 for n in limpos if "consorcio" in n and "agencia regulad" in n)
    associacao_com_consorcio = sum(1 for n in limpos if "consorcio" in n and vindo._ASSOCIACAO.search(n))

    entram: Counter = Counter()
    de_minas: Counter = Counter()
    fora: Counter = Counter()
    achados: set[str] = set()
    cnpjs = sorted(pelo_nome)
    for i in range(0, len(cnpjs), LOTE):
        lote = cnpjs[i:i + LOTE]
        assert all(vindo._PADRAO_CNPJ.match(cnpj) for cnpj in lote), "CNPJ fora do formato"
        for linha in le(_MAIS_RECENTE.format(cnpjs=", ".join(f"'{cnpj}'" for cnpj in lote))):
            achados.add(linha["cnpj"])
            tipo = vindo.tipo_pelo_nome(linha["nome"], linha["esfera"])
            if tipo is None:
                fora["nome_mais_recente_de_outro_tipo"] += 1
            elif not linha["cidade_no_mapa"]:
                fora["cidade_fora_do_mapa"] += 1
            else:
                entram[tipo] += 1
                de_minas[tipo] += linha["uf"] == "MG"
    fora["sem_cidade_na_publicacao"] = len(set(cnpjs) - achados)

    hoje = dt.date.today()
    primeiro = (hoje - dt.timedelta(days=situacao.DIAS_DO_PERIODO)).isoformat()
    ultimo = (hoje - dt.timedelta(days=situacao.DIAS_ABERTOS_NA_FONTE + 1)).isoformat()
    antes = time.monotonic()
    sem_publicacao = le(_SEM_PUBLICACAO.format(primeiro=primeiro))
    segundos_da_conta = round(time.monotonic() - antes, 1)
    inteiros = le(_DIAS_LIDOS.format(lista=situacao.LISTA_DOS_CONTRATOS, primeiro=primeiro, ultimo=ultimo,
                                     minimo=situacao.MINIMO_GRAVADO_PCT))[0]["inteiros"]
    esperados = situacao.DIAS_DO_PERIODO - situacao.DIAS_ABERTOS_NA_FONTE

    print(json.dumps({
        "contado_em": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "passo_1": {
            "cnpjs_com_publicacao_fora_do_cadastro": len(candidatos),
            "dos_quatro_tipos_pelo_nome": dict(Counter(pelo_nome.values())),
            "entrariam_no_cadastro": dict(entram), "entrariam_total": sum(entram.values()),
            "entrariam_de_minas": dict(de_minas), "entrariam_de_minas_total": sum(de_minas.values()),
            "ficam_de_fora": dict(fora),
            "agencia_reguladora_com_consorcio_no_nome_contada_como_consorcio": agencia_no_consorcio,
            "associacao_de_municipios_com_consorcio_no_nome_contada_como_consorcio": associacao_com_consorcio,
        },
        "passo_2": {
            "primeiro_dia_do_periodo": primeiro,
            "dias_lidos_inteiros_da_lista_de_contratos": inteiros, "dias_do_periodo": esperados,
            "periodo_lido_inteiro": inteiros >= esperados,
            "orgaos_do_cadastro_sem_publicacao_no_periodo": sem_publicacao,
            "total": sum(linha["orgaos"] for linha in sem_publicacao),
            "segundos_da_conta_por_tipo": segundos_da_conta,
        },
        "segundos": round(time.monotonic() - inicio, 1),
    }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
