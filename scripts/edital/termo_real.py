"""O termo de referência publicado por Contagem, lido do PDF, repartido nas mesmas partes e chaves do termo que o sistema escreve."""
from __future__ import annotations

import json
import re

from contato import modelo_de_documento
from contato.redator_conferencia import simples
from scripts.edital.paragrafos import MARCA, paragrafos

_TITULO = re.compile(r"^\s*(\d{1,2})\s*[.)–-]*\s*(?=[A-ZÀ-Ý])")
ALEM = (("obrigacoes_da_contratada", r"obrigac\w+ (?:d[ao] )?(?:contratad|fornecedor|empresa)"), ("obrigacoes_do_contratante", r"obrigac\w+ (?:d[ao] )?(?:contratante|municipio)"), ("obrigacoes", r"obrigac"),
        ("garantia_da_contratacao", r"garantia (?:a execucao|da contratacao|contratual|de execucao)"), ("sancoes", r"sanc|penalidad|infrac"), ("medicao_e_pagamento", r"pagamento|medicao"),
        ("gestao_e_fiscalizacao", r"gest(?:ao|or)|fiscaliz"), ("execucao", r"execucao|entrega|fornecimento"), ("selecao_do_fornecedor", r"selecao|criterios? de julg|habilita"), ("requisitos", r"requisitos"),
        ("subcontratacao", r"subcontrat"), ("orcamento", r"orcament|dotac"), ("objeto", r"objeto"), ("prazo", r"prazo|vigencia"))


def _chaves() -> dict[str, str]:
    dados = modelo_de_documento.carregar()
    sai: dict[str, str] = {}
    for m in dados["modelos"]:
        if m["tipo"] == "termo_de_referencia":
            for s in m["secoes"]:
                for t in [s["titulo"], *(x[0] if isinstance(x, list) else x.get("titulo", "") if isinstance(x, dict) else x for x in s["titulos_vistos"])]:
                    sai.setdefault(re.sub(r"[^a-z ]", "", simples(str(t))).strip(), s["chave"])
    return sai


def partes_do_termo(texto: str) -> list[dict]:
    vistos, partes, atual, ultimo = _chaves(), [], None, 0
    for p in paragrafos(texto):
        m = _TITULO.match(p)
        titulo = p[m.end():].strip() if m else ""
        numero = int(m.group(1)) if m else 0
        if m and titulo and len(titulo) < 170 and sum(c.isupper() for c in titulo) > 0.6 * sum(c.isalpha() for c in titulo) and ultimo < numero <= ultimo + 3:
            limpo = re.sub(r"[^a-z ]", "", simples(titulo)).strip()
            chave = vistos.get(limpo) or next((k for k, r in ALEM if re.search(r, limpo)), None) or "outra"
            atual = {"chave": chave, "titulo": titulo.capitalize(), "linhas": []}
            partes.append(atual)
            ultimo = numero
        elif atual is not None:
            atual["linhas"].append(p if not re.fullmatch(r"[\d.,\s%R$-]*", p) else "")
    return [{"ordem": n, "chave": p["chave"], "titulo": p["titulo"], "texto": "\n\n".join(x for x in p["linhas"] if x), "quadros": []} for n, p in enumerate(partes, 1)]


if __name__ == "__main__":
    import sys
    print(json.dumps([(p["chave"], p["titulo"][:50], len(p["texto"])) for p in partes_do_termo(open(sys.argv[1], encoding="utf-8").read())], ensure_ascii=False))
    assert MARCA
