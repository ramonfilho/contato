#!/usr/bin/env python3
"""Baixa da minhareceita.org (espelho publico do cadastro CNPJ da Receita) os CNPJs de uma UF por
natureza juridica, para os compradores FORA da administracao municipal (estado, Uniao, estatais,
Sistema S, hospitais sem fins lucrativos). Copia adaptada de dados/sistemas/cnpj/mr_natureza.py
(22/10/2026), com o campo ente_federativo_responsavel e um filtro opcional de CNAE principal.

Uso: python3 -I mr_natureza_fora.py MG saida.json 1023,1058 [cnae1,cnae2]
Escrito em 24/10/2026 (pergunta: de onde tiramos 5 orgaos por cidade).
"""
import urllib.request, urllib.parse, json, time, sys, collections

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
CAMPOS = ["cnpj", "razao_social", "nome_fantasia", "natureza_juridica", "codigo_natureza_juridica",
          "cnae_fiscal", "cnae_fiscal_descricao", "situacao_cadastral", "descricao_situacao_cadastral",
          "codigo_municipio_ibge", "municipio", "uf", "identificador_matriz_filial",
          "ente_federativo_responsavel", "data_inicio_atividade", "porte"]


def pagina(params, tentativas=5):
    url = "https://minhareceita.org/?" + urllib.parse.urlencode(params)
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            print("  http", e.code, "tentativa", i + 1, flush=True)
            time.sleep(65 if e.code == 429 else 5)
        except Exception as e:
            print("  erro", repr(e)[:200], "tentativa", i + 1, flush=True)
            time.sleep(5)
    return None


def main():
    uf, saida, nats = sys.argv[1], sys.argv[2], sys.argv[3].split(",")
    cnaes = sys.argv[4].split(",") if len(sys.argv) > 4 else [None]
    todas, t0, falhas = [], time.time(), []
    for nat in nats:
        for cnae in cnaes:
            cur, linhas, nomes = None, [], collections.Counter()
            while True:
                p = {"natureza_juridica": nat, "limit": "1000"}
                if uf != "BR":
                    p["uf"] = uf
                if cnae:
                    p["cnae_fiscal"] = cnae
                if cur:
                    p["cursor"] = cur
                d = pagina(p)
                if d is None:
                    falhas.append((nat, cnae, len(linhas)))
                    print("natureza", nat, cnae, "FALHOU", flush=True)
                    break
                for r in d.get("data", []):
                    linhas.append({k: r.get(k) for k in CAMPOS})
                    nomes[r.get("natureza_juridica")] += 1
                cur = d.get("cursor")
                if not cur or not d.get("data"):
                    break
                time.sleep(1.0)
            ativas = sum(1 for r in linhas if r["situacao_cadastral"] == 2)
            print(f"natureza {nat} cnae {cnae}: {len(linhas)} linhas, {ativas} ativas, {dict(nomes)}, {time.time() - t0:.0f}s", flush=True)
            todas += linhas
            time.sleep(1.2)
    json.dump({"uf": uf, "lido_em": time.strftime("%Y-%m-%d %H:%M"), "naturezas": nats, "cnaes": cnaes, "falhas": falhas,
               "fonte": "https://minhareceita.org/?natureza_juridica=<cod>&uf=" + uf, "linhas": todas},
              open(saida, "w"), ensure_ascii=False)
    print("total", len(todas), "gravado em", saida, f"{time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
