"""Mede seis termos candidatos nos contratos de 12 meses da tabela publicacao, só leitura, em fatias mensais.
Saída: contagem de contratos e de órgãos por termo, e 10 objetos de amostra por termo, em JSON no scratchpad."""
import json
import subprocess
import sys
import time

S = sys.argv[1] if len(sys.argv) > 1 else "."  # pasta de saída dos JSON
TERMOS = {
    "crm: gestão de relacionamento com o cidadão": ["gestão de relacionamento com o cidadão", "gestao de relacionamento com o cidadao"],
    "crm: central de atendimento ao cidadão": ["central de atendimento ao cidadão", "central de atendimento ao cidadao"],
    "repositorio: gestão eletrônica de documentos": ["gestão eletrônica de documentos", "gestao eletronica de documentos"],
    "repositorio: repositório digital": ["repositório digital", "repositorio digital"],
    "redacao: redação de proposições": ["redação de proposições", "redacao de proposicoes"],
    "redacao: elaboração de minutas legislativas": ["elaboração de minutas legislativas", "elaboracao de minutas legislativas"],
}
CORTES = ["2025-12-10", "2026-01-01", "2026-02-01", "2026-03-01", "2026-04-01", "2026-05-01", "2026-06-01",
          "2026-07-01", "2026-08-01", "2026-09-01", "2026-10-01", "2026-11-01", "2026-12-01", "2026-12-10"]
chamadas = 0


def consulta(sql):
    global chamadas
    chamadas += 1
    saida = f"{S}/q_{chamadas}.json"
    subprocess.run(["aws", "lambda", "invoke", "--profile", "agentes", "--region", "us-east-1", "--function-name",
                    "contato-venda-banco", "--cli-binary-format", "raw-in-base64-out", "--payload",
                    json.dumps({"op": "consulta.ler", "sql": sql}), saida], capture_output=True, text=True, timeout=60)
    with open(saida, encoding="utf-8") as f:
        return json.load(f)


def cond(formas):
    return "(" + " OR ".join(f"objeto ILIKE '%{f}%'" for f in formas) + ")"


def fatia(de, ate):
    partes = []
    for nome, formas in TERMOS.items():
        partes.append(f"SELECT '{nome}' AS termo, cnpj_orgao, count(*) AS n FROM publicacao WHERE fonte='pncp' AND etapa='contrato' "
                      f"AND publicada_em >= '{de}' AND publicada_em < '{ate}' AND {cond(formas)} GROUP BY cnpj_orgao")
    return " UNION ALL ".join(partes)


def meio(de, ate):
    from datetime import date
    a, b = date.fromisoformat(de), date.fromisoformat(ate)
    return (a + (b - a) / 2).isoformat()


def conta(de, ate, acum, log):
    r = consulta(fatia(de, ate))
    if r.get("ok") and not r["resultado"]["cortada"]:
        for termo, cnpj, n in r["resultado"]["linhas"]:
            acum.setdefault(termo, {"contratos": 0, "orgaos": set()})
            acum[termo]["contratos"] += int(n)
            acum[termo]["orgaos"].add(cnpj)
        log.append(f"{de}..{ate}: ok, {r['resultado']['total']} linhas")
        return
    if (de != ate) and (date_diff(de, ate) > 2):
        log.append(f"{de}..{ate}: {r.get('erro', 'cortada')}, dividindo")
        m = meio(de, ate)
        conta(de, m, acum, log)
        conta(m, ate, acum, log)
    else:
        log.append(f"{de}..{ate}: FALHOU {r.get('erro', 'cortada')}")


def date_diff(de, ate):
    from datetime import date
    return (date.fromisoformat(ate) - date.fromisoformat(de)).days


def amostra(nome, formas, log):
    linhas = []
    for i in range(len(CORTES) - 1, 0, -1):
        de, ate = CORTES[i - 1], CORTES[i]
        sql = (f"SELECT orgao, uf, left(regexp_replace(objeto, '\\s+', ' ', 'g'), 400) AS objeto FROM publicacao WHERE fonte='pncp' "
               f"AND etapa='contrato' AND publicada_em >= '{de}' AND publicada_em < '{ate}' AND {cond(formas)} LIMIT {10 - len(linhas)}")
        r = consulta(sql)
        if not r.get("ok"):
            log.append(f"amostra {nome} {de}..{ate}: {r.get('erro')}")
            continue
        linhas += r["resultado"]["linhas"]
        if len(linhas) >= 10:
            break
    return linhas


def main():
    inicio = time.time()
    acum, log = {}, []
    for i in range(len(CORTES) - 1):
        conta(CORTES[i], CORTES[i + 1], acum, log)
    resumo = {t: {"contratos": v["contratos"], "orgaos": len(v["orgaos"])} for t, v in acum.items()}
    amostras = {nome: amostra(nome, formas, log) for nome, formas in TERMOS.items()}
    with open(f"{S}/termos_resultado.json", "w", encoding="utf-8") as f:
        json.dump({"resumo": resumo, "amostras": amostras, "log": log, "chamadas": chamadas,
                   "segundos": round(time.time() - inicio)}, f, ensure_ascii=False, indent=1)
    print(json.dumps(resumo, ensure_ascii=False, indent=1))
    print("\n".join(log))
    print("chamadas à função:", chamadas, "segundos:", round(time.time() - inicio))
    for nome, linhas in amostras.items():
        print(f"\n### {nome} ({len(linhas)} amostras)")
        for k, (orgao, uf, objeto) in enumerate(linhas, 1):
            print(f"{k}. [{uf}] {orgao}: {objeto}")


if __name__ == "__main__":
    main()
