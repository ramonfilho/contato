#!/usr/bin/env python3
"""Baixa da minhareceita.org (espelho publico do cadastro CNPJ da Receita) todos os CNPJs de uma UF
por natureza juridica de orgao municipal, e grava um JSON enxuto (sem quadro societario).

Uso: python3 -I mr_natureza.py MG saida.json
Escrito em 22/10/2026 para a conta de lucro com todos os orgaos de cada cidade (ponto 3.2.1).
"""
import urllib.request, urllib.parse, json, time, sys, collections

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
# Codigos da tabela de natureza juridica da Receita (Naturezas.zip do cadastro CNPJ). O nome que a API
# devolve em cada linha confirma o codigo, e o script imprime o nome visto.
NATUREZAS = ["1031", "1066", "1120", "1155", "1180", "1210", "1228", "1244", "1279", "1309", "1333"]
CAMPOS = ["cnpj", "razao_social", "nome_fantasia", "natureza_juridica", "codigo_natureza_juridica",
          "cnae_fiscal", "cnae_fiscal_descricao", "situacao_cadastral", "descricao_situacao_cadastral",
          "codigo_municipio_ibge", "municipio", "uf", "identificador_matriz_filial",
          "descricao_identificador_matriz_filial", "email", "ddd_telefone_1", "data_inicio_atividade", "porte"]


def pagina(params, tentativas=4):
    url = "https://minhareceita.org/?" + urllib.parse.urlencode(params)
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            corpo = e.read().decode()[:200]
            print("  http", e.code, corpo, "tentativa", i + 1, flush=True)
            time.sleep(65 if e.code == 429 else 5)
        except Exception as e:
            print("  erro", repr(e)[:200], "tentativa", i + 1, flush=True)
            time.sleep(5)
    return None


def main():
    uf, saida = sys.argv[1], sys.argv[2]
    naturezas = sys.argv[3].split(",") if len(sys.argv) > 3 else NATUREZAS
    todas = []
    t0 = time.time()
    for nat in naturezas:
        cur = None
        linhas = []
        nomes = collections.Counter()
        while True:
            p = {"natureza_juridica": nat, "limit": "1000"}
            if uf != "BR":
                p["uf"] = uf
            if cur:
                p["cursor"] = cur
            d = pagina(p)
            if d is None:
                print("natureza", nat, "FALHOU na pagina", len(linhas) // 1000 + 1, flush=True)
                break
            for r in d.get("data", []):
                linhas.append({k: r.get(k) for k in CAMPOS})
                nomes[r.get("natureza_juridica")] += 1
            cur = d.get("cursor")
            if not cur or not d.get("data"):
                break
            time.sleep(1.0)
        ativas = sum(1 for r in linhas if r["situacao_cadastral"] == 2)
        print(f"natureza {nat}: {len(linhas)} linhas, {ativas} ativas, nomes vistos {dict(nomes)}, {time.time() - t0:.0f}s", flush=True)
        todas += linhas
        time.sleep(1.5)
    json.dump({"uf": uf, "lido_em": time.strftime("%Y-%m-%d %H:%M"), "fonte": "https://minhareceita.org/?natureza_juridica=<cod>&uf=" + uf,
               "linhas": todas}, open(saida, "w"), ensure_ascii=False)
    print("total", len(todas), "gravado em", saida, f"{time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
