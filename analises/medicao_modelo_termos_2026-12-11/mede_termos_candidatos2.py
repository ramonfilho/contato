"""Mede 20 termos candidatos (CRM, repositório, redação legislativa) e 3 pares de termo existente (plural contra
singular) nos 12 meses de contratos da tabela publicacao, só leitura, em fatias pelo índice de data.
Normalização na medição: minúsculas e sem acento (translate), igual à regra de busca atual, mais variantes de plural
escritas à mão. Casamento por trecho (LIKE), um pouco mais largo que a palavra inteira da busca atual.
Uso: python3 mede_termos2.py <pasta de saída> [teste]"""
import json
import subprocess
import sys
import time
from datetime import date

S = sys.argv[1] if len(sys.argv) > 1 else "."
TESTE = len(sys.argv) > 2
TERMOS = {
    "crm: gestão de relacionamento com o cidadão": ["gestao de relacionamento com o cidadao", "gestao de relacionamento com cidadaos"],
    "crm: relacionamento com o eleitor": ["relacionamento com o eleitor", "relacionamento com eleitores", "relacionamento com os eleitores"],
    "crm: crm parlamentar": ["crm parlamentar"],
    "crm: crm legislativo": ["crm legislativo"],
    "crm: relacionamento com o munícipe": ["relacionamento com o municipe", "relacionamento com municipes", "relacionamento com os municipes"],
    "crm: gestão de demandas parlamentares": ["gestao de demandas parlamentares", "gestao de demanda parlamentar"],
    "repositorio: repositório de proposições": ["repositorio de proposicoes", "repositorio de proposicao"],
    "repositorio: banco de proposições": ["banco de proposicoes"],
    "repositorio: repositório legislativo": ["repositorio legislativo"],
    "repositorio: banco de leis": ["banco de leis"],
    "repositorio: acervo legislativo digital": ["acervo legislativo digital"],
    "redacao: redação de proposições": ["redacao de proposicoes", "redacao de proposicao"],
    "redacao: elaboração de minutas legislativas": ["elaboracao de minutas legislativas", "elaboracao de minuta legislativa"],
    "redacao: redação legislativa": ["redacao legislativa"],
    "redacao: técnica legislativa": ["tecnica legislativa"],
    "redacao: redação de projetos de lei": ["redacao de projetos de lei", "redacao de projeto de lei"],
    "redacao: elaboração de projetos de lei": ["elaboracao de projetos de lei", "elaboracao de projeto de lei"],
    "redacao: minutas de projetos de lei": ["minutas de projetos de lei", "minuta de projeto de lei"],
    "redacao: assessoria legislativa": ["assessoria legislativa"],
    "redacao: elaboração de proposições": ["elaboracao de proposicoes", "elaboracao de proposicao"],
    # pares de termo existente: a forma do cadastro e a forma que o plural simples acrescentaria
    "existente: digitalização de documentos (cadastro)": ["digitalizacao de documentos"],
    "existente: digitalização de documento (singular)": ["digitalizacao de documento"],
    "existente: gestão eletrônica de documentos (cadastro)": ["gestao eletronica de documentos"],
    "existente: gestão eletrônica de documento (singular)": ["gestao eletronica de documento"],
    "existente: assistente virtual (cadastro)": ["assistente virtual"],
    "existente: assistentes virtuais (plural)": ["assistentes virtuais"],
}
ACENTOS = ("áàâãäéèêëíìîïóòôõöúùûüç", "aaaaaeeeeiiiiooooouuuuc")
# fatias de 7 dias: meio mês com 26 trechos estourou os 10 s, e uma semana levou de 5 a 8 s
from datetime import timedelta
CORTES = []
_d = date(2025, 12, 10)
while _d < date(2026, 12, 10):
    CORTES.append(_d.isoformat())
    _d += timedelta(days=7)
CORTES.append("2026-12-10")
chamadas = 0


def consulta(sql):
    global chamadas
    chamadas += 1
    saida = f"{S}/t2_{chamadas}.json"
    subprocess.run(["aws", "lambda", "invoke", "--profile", "agentes", "--region", "us-east-1", "--function-name",
                    "contato-venda-banco", "--cli-binary-format", "raw-in-base64-out", "--payload",
                    json.dumps({"op": "consulta.ler", "sql": sql}), saida], capture_output=True, text=True, timeout=60)
    with open(saida, encoding="utf-8") as f:
        return json.load(f)


def sql_fatia(de, ate):
    casos = " ".join(f"WHEN o LIKE '%{f}%' THEN '{nome}'" for nome, formas in TERMOS.items() for f in formas)
    # um contrato pode casar com mais de um termo, por isso um SELECT por termo, sobre o texto normalizado uma vez
    partes = []
    for nome, formas in TERMOS.items():
        cond = " OR ".join(f"o LIKE '%{f}%'" for f in formas)
        partes.append(f"SELECT '{nome}' AS termo, cnpj_orgao, orgao, uf, left(objeto, 300) AS objeto FROM t WHERE {cond}")
    return (f"WITH t AS MATERIALIZED (SELECT cnpj_orgao, orgao, uf, regexp_replace(objeto, '\\s+', ' ', 'g') AS objeto, "
            f"translate(lower(objeto), '{ACENTOS[0]}', '{ACENTOS[1]}') AS o FROM publicacao WHERE fonte='pncp' "
            f"AND etapa='contrato' AND publicada_em >= '{de}' AND publicada_em < '{ate}') " + " UNION ALL ".join(partes))


def meio(de, ate):
    a, b = date.fromisoformat(de), date.fromisoformat(ate)
    return (a + (b - a) / 2).isoformat()


def dias(de, ate):
    return (date.fromisoformat(ate) - date.fromisoformat(de)).days


def fatia(de, ate, linhas, log):
    t0 = time.time()
    r = consulta(sql_fatia(de, ate))
    if r.get("ok") and not r["resultado"]["cortada"]:
        linhas += r["resultado"]["linhas"]
        log.append(f"{de}..{ate}: ok, {r['resultado']['total']} linhas, {time.time() - t0:.1f}s")
        return
    if dias(de, ate) > 2:
        log.append(f"{de}..{ate}: {r.get('erro', 'cortada')}, dividindo")
        m = meio(de, ate)
        fatia(de, m, linhas, log)
        fatia(m, ate, linhas, log)
    else:
        log.append(f"{de}..{ate}: FALHOU {r.get('erro', 'cortada')}")


def main():
    inicio = time.time()
    linhas, log = [], []
    cortes = CORTES[-3:-1] if TESTE else CORTES
    for i in range(len(cortes) - 1):
        fatia(cortes[i], cortes[i + 1], linhas, log)
    resumo, amostras = {}, {}
    for termo, cnpj, orgao, uf, objeto in linhas:
        r = resumo.setdefault(termo, {"contratos": 0, "orgaos": set()})
        r["contratos"] += 1
        r["orgaos"].add(cnpj)
        a = amostras.setdefault(termo, {})
        if orgao not in a and len(a) < 12:
            a[orgao] = (uf, objeto)
    resumo = {t: {"contratos": v["contratos"], "orgaos": len(v["orgaos"])} for t, v in resumo.items()}
    with open(f"{S}/termos2_resultado.json", "w", encoding="utf-8") as f:
        json.dump({"resumo": resumo, "amostras": amostras, "log": log, "chamadas": chamadas,
                   "segundos": round(time.time() - inicio), "linhas": linhas}, f, ensure_ascii=False, indent=1)
    print("\n".join(log))
    print("chamadas:", chamadas, "segundos:", round(time.time() - inicio))
    for nome in TERMOS:
        v = resumo.get(nome, {"contratos": 0, "orgaos": 0})
        print(f"{nome}: {v['contratos']} contratos, {v['orgaos']} órgãos")
    if not TESTE:
        for nome in TERMOS:
            if nome.startswith("existente"):
                continue
            a = amostras.get(nome, {})
            print(f"\n### {nome} ({len(a)} órgãos na amostra)")
            for k, (orgao, (uf, objeto)) in enumerate(a.items(), 1):
                print(f"{k}. [{uf}] {orgao}: {objeto}")


if __name__ == "__main__":
    main()
