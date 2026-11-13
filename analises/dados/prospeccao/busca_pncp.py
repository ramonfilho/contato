"""Mede a busca do PNCP por termo, com nova tentativa quando a conexão cai.

Uso: python3 -I busca_pncp.py SAIDA.json termo1 [termo2 ...]
Para cada termo e tipo (edital, contrato, ata) grava o total e, para edital e contrato,
pagina até 20 páginas de 50 e conta municípios distintos (esfera municipal) e o núcleo
(termo no título ou na descrição).
"""
import json
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

S = "https://pncp.gov.br/api/search/"


def get(url, tentativas=5):
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (pesquisa)"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r), r.status
        except Exception as e:  # noqa: BLE001
            err = str(e)
            time.sleep(4 + 3 * i)
    return None, err


def sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn").lower()


def mede(termo, tipo, max_pag=20):
    q = urllib.parse.quote(termo)
    base = f"{S}?q={q}&tipos_documento={tipo}&ordenacao=-data&tam_pagina=50&status=todos"
    d, st = get(base + "&pagina=1")
    if d is None:
        return {"termo": termo, "tipo": tipo, "erro": st}
    total = d.get("total")
    itens = list(d.get("items", []))
    pag = 2
    while tipo != "ata" and len(itens) < total and pag <= max_pag:
        time.sleep(2.5)
        dd, st = get(base + f"&pagina={pag}")
        if dd is None:
            break
        itens += dd.get("items", [])
        pag += 1
    nucleo_termo = sem_acento(termo.strip('"'))
    mun_todos, mun_nucleo, ufs = set(), set(), {}
    nucleo = 0
    for it in itens:
        texto = sem_acento((it.get("title") or "") + " " + (it.get("description") or ""))
        e_mun = (it.get("esfera_nome") or "").lower().startswith("municipal")
        ibge = it.get("codigo_ibge") or it.get("municipio_nome")
        if e_mun and ibge:
            mun_todos.add(ibge)
        if nucleo_termo in texto:
            nucleo += 1
            if e_mun and ibge:
                mun_nucleo.add(ibge)
                ufs[it.get("uf")] = ufs.get(it.get("uf"), 0) + 1
    return {
        "termo": termo, "tipo": tipo, "total": total, "lidos": len(itens),
        "nucleo_lidos": nucleo, "municipios_lidos": len(mun_todos),
        "municipios_nucleo": len(mun_nucleo), "ufs_nucleo": dict(sorted(ufs.items(), key=lambda x: -x[1])[:10]),
        "exemplo": {k: itens[0].get(k) for k in ("title", "description", "orgao_nome", "municipio_nome", "uf", "valor_global", "modalidade_licitacao_nome", "usuario_nome", "data_publicacao_pncp")} if itens else None,
    }


def main():
    saida = sys.argv[1]
    res = []
    for termo in sys.argv[2:]:
        for tipo in ("edital", "contrato", "ata"):
            r = mede(termo, tipo)
            print(json.dumps({k: r.get(k) for k in ("termo", "tipo", "total", "lidos", "nucleo_lidos", "municipios_nucleo", "erro")}, ensure_ascii=False), flush=True)
            res.append(r)
            time.sleep(3)
    json.dump(res, open(saida, "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
