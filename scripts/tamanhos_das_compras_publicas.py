"""Tira das compras públicas de verdade quantos de cada tamanho ou de cada cor elas levaram, e grava contato/dados/tamanhos_de_compras_publicas.json (27/12/2026).

Entrada: o endereço de um banco com preco_de_compra_concluida e orgao_do_preco (migração 0058), que guardam os itens das compras do Portal Nacional e do Tribunal de Contas de Minas.
Processamento: junta, em cada compra, o mesmo item em pelo menos 3 tamanhos ou cores. A compra com a mesma quantidade em todos não conta, porque é teto de ata, e não lista de gente.
Cada compra vale uma vez, pelo item com mais peças, e a que usa letra não se mistura com a que usa número. Os contratos da Prefeitura de Contagem são somados, e valem no lugar da média. Na média entra só o tamanho que ao menos um terço
das compras usou, e só o tipo com 10 compras ou mais. A compra que também tem roupa de aluno não serve de base para a de adulto.
Uso: python scripts/tamanhos_das_compras_publicas.py postgresql://localhost:5499/<banco> [--confere]      (--confere só mostra, sem gravar)
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime

import psycopg

from contato import tamanhos_de_compras as t

MINIMO_DE_COMPRAS, MINIMO_DE_PARTES = 10, 3
CONSULTA = r"""SELECT o.nome, o.cidade, o.uf, p.compra, p.dia, p.quantidade, left(p.descricao, 400) FROM preco_de_compra_concluida p JOIN orgao_do_preco o ON o.id = p.orgao_id
WHERE p.quantidade >= 1 AND (p.descricao ~* '\m(tam|tamanho|n|n[º°o]|numero|número|numera[cç][aã]o)\M[.:º° ]*\s*[("''“]*(pp|p|m|g|gg|xg|xxg|xgg|eg|egg|exg|g1|g2|g3|[2-6][0-9])\M'
  AND p.descricao ~* '\m(camis|cal[cç]|colete|jaqueta|uniforme|blus|bermuda|jaleco|agasalho|molet|macac|fard|short|bota|botina|galocha|sapato|t[eê]nis|coturno|luva|fralda)'
  OR p.descricao ~* '\m(pret[ao]|azul|vermelh[ao]|verde|amarel[ao]|rosa|laranja|rox[ao])\M' AND p.descricao ~* '^\W*(caneta|pincel|marcador|marca)')"""


def ler(endereco: str) -> tuple[dict, set]:
    grupos: dict[tuple, Counter] = defaultdict(Counter)
    de_aluno: set[tuple] = set()
    with psycopg.connect(endereco, options="-c default_transaction_read_only=on -c statement_timeout=110000") as con:
        for orgao, cidade, uf, compra, dia, quantidade, descricao in con.execute(CONSULTA):
            texto, onde = t.simples(descricao), (orgao, cidade, uf, compra)
            tipo = t.tipo_do_item(texto)
            if tipo is None or quantidade != int(quantidade):
                continue
            if tipo[0] == "roupa_de_aluno" or re.search(r"\bshorts?[ -]saias?\b", texto):
                de_aluno.add(onde)
                continue
            parte = t.parte_do_texto(texto, tipo[0], tipo[1])
            if parte:
                igual = re.sub(r"\W+", " ", (t.COR if tipo[1] == "cor" else t.TAMANHO).sub(" ", texto))[:60]
                dele = grupos[(tipo[0], onde, igual, dia.year)]
                dele[parte] = max(dele[parte], int(quantidade))      # a mesma linha publicada duas vezes conta uma
    return grupos, de_aluno


def do_jeito_mais_usado(compras: dict) -> dict:
    """A calça é comprada por letra ou por número, e as duas divisões não se misturam. Fica a que mais compras usaram."""
    por_numero = {o: c for o, c in compras.items() if sum(q for p, q in c[0].items() if p.isdigit()) * 2 > c[0].total()}
    return max(por_numero, {o: c for o, c in compras.items() if o not in por_numero}, key=len)


def contar(grupos: dict, de_aluno: set) -> dict[str, dict]:
    por_tipo: dict[str, dict[tuple, tuple[Counter, int]]] = defaultdict(dict)
    de_contagem: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for (chave, onde, _, ano), partes in grupos.items():
        if len(partes) < MINIMO_DE_PARTES or len(set(partes.values())) == 1 or onde in de_aluno:
            continue
        if onde[1].lower() == "contagem" and onde[0].upper().startswith("PREFEITURA"):
            de_contagem[chave][onde[3].removeprefix("contrato ")] += partes
        if onde not in por_tipo[chave] or partes.total() > por_tipo[chave][onde][0].total():
            por_tipo[chave][onde] = (partes, ano)
    saida = {}
    for chave, *_ in t.TIPOS:
        if contratos := de_contagem.get(chave):
            soma = sum(contratos.values(), Counter())
            saida[chave] = {"partes": dict(soma), "contratos": sorted(contratos, key=lambda c: (c.split("/")[-1], int(c.split("/")[0]))), "pecas": soma.total()}
        elif len(compras := do_jeito_mais_usado(por_tipo.get(chave, {}))) >= MINIMO_DE_COMPRAS:
            medias = {p: sum(q[p] / q.total() for q, _ in compras.values()) / len(compras) for p in {p for q, _ in compras.values() for p in q}
                      if sum(1 for q, _ in compras.values() if p in q) * 3 >= len(compras)}
            anos = [ano for _, ano in compras.values()]
            saida[chave] = {"partes": {p: round(100 * m / sum(medias.values()), 1) for p, m in medias.items()}, "contratos": [], "compras": len(compras),
                            "orgaos": len({o[:3] for o in compras}), "de": min(anos), "ate": max(anos),
                            "exemplos": [f"{o[0]}, {o[1]}/{o[2]}, {o[3]}" for o in sorted(compras, key=lambda o: -compras[o][0].total())[:3]]}
        if chave in saida:
            ordem = ["RN", "PP", "P", "M", "G", "GG", "XG", "XXG"]
            saida[chave]["partes"] = dict(sorted(saida[chave]["partes"].items(), key=lambda p: (ordem.index(p[0]) if p[0] in ordem else 99, p[0] if p[0].isdigit() else "", -p[1])))
    return saida


if __name__ == "__main__":
    tipos = contar(*ler(sys.argv[1]))
    for chave, um in tipos.items():
        print(chave, um["partes"], um["contratos"] or f"{um['compras']} compras de {um['orgaos']} órgãos, {um['de']} a {um['ate']}")
    if "--confere" not in sys.argv:
        t.ARQUIVO.write_text(json.dumps({"feito_em": datetime.now(tz=UTC).date().isoformat(), "fontes": "Portal Nacional de Contratações Públicas e Tribunal de Contas de Minas Gerais", "tipos": tipos},
                                        ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
