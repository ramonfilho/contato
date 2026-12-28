"""Liga cada exigência da lei ao trecho do texto padrão que responde por ela, e grava contato/dados/exigencias_no_edital.json.

Roda uma vez, quando a lista de exigências ou o texto padrão muda. O modelo lê o texto padrão numerado e a lista, e responde com o parágrafo e as palavras literais. O programa só
aceita as palavras que estão mesmo no parágrafo. O que já está ligado e continua no texto não é perguntado de novo.
Uso: python -m scripts.edital.liga_exigencias pregao_licitacao --guardar PASTA [--segundos 150] [--mostrar]
"""
from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

from contato import edital_conferencia as confere
from contato import modelo
from contato import texto_do_edital as te
from contato.redator_conferencia import simples
from scripts.redator.pela_assinatura import PelaAssinatura

SISTEMA = """Você confere o texto padrão de um documento de licitação do Município de Contagem contra a lista de exigências da lei.
O texto vem em parágrafos numerados. Para cada exigência, responda uma linha:
E<numero>|<paragrafo>|<de 6 a 14 palavras copiadas do parágrafo, seguidas, sem mudar nenhuma letra, sem campo entre chaves>
Escolha as palavras que respondem mesmo pela exigência, e não uma frase vizinha.
Se a exigência só vale em situação que não é a deste documento (outra modalidade, regime ou tipo de objeto), responda E<numero>|FORA|<a situação, em até 8 palavras>.
Se ela vale para este documento e nenhum parágrafo responde, responda E<numero>|FALTA|<o que falta, em até 15 palavras>.
Uma linha por exigência, todas elas, e nada além disso."""

# A resposta que o programa escreve, ou que vem do termo com outras palavras: um padrão, procurado só nas partes citadas.
DO_PROGRAMA = {
    "lei-14133-2021-art-18-vi-edital": [{"t": "Anexo V: minuta do contrato", "se": "!obra"}, {"t": "Anexo IV: minuta do contrato", "se": "obra"}],
    "lei-14133-2021-art-25-caput-fiscalizacao-e-gestao-edital": [{"re": r"fiscal|gestor|gestao", "em": ["gestao_e_fiscalizacao"], "se": "!obra"}],
    "lei-14133-2021-art-25-caput-pagamento-edital": [{"re": r"pagamento", "em": ["medicao_e_pagamento"], "se": ""}],
    "lei-14133-2021-art-25-caput-entrega-edital": [{"re": r"entreg|execu|seccao|secao", "em": ["execucao"], "se": "!obra"}],
    "lei-14133-2021-art-25-par7-edital": [{"re": r"reajust.{0,400}data-base|data-base.{0,400}(?:reajust|ipca)", "em": [], "se": ""}],
    "lei-14133-2021-art-92-vi-contrato": [{"re": r"liquidacao|pagamento.{0,200}dias|dias.{0,200}pagamento", "em": ["medicao_e_pagamento"], "se": ""}],
    "lei-14133-2021-art-92-vii-contrato": [{"re": r"prazo|entreg", "em": ["execucao", "medicao_e_pagamento"], "se": ""}],
    "lei-14133-2021-art-92-xiv-contrato": [{"re": r"multa.{0,200}%", "em": ["sancoes"], "se": ""}],
    "lei-14133-2021-art-140-par3-contrato": [{"re": r"recebimento (?:provisorio|definitivo)|recebid[oa]s? (?:provisoria|definitiva)|definitivamente", "em": [], "se": ""}],
    "lei-14133-2021-art-162-caput-contrato": [{"re": r"(?:multa (?:de mora|morat)|atraso).{0,200}%|%.{0,200}atraso", "em": ["sancoes"], "se": ""}],
    "lei-14133-2021-art-156-par3-contrato": [{"re": r"multa.{0,200}%", "em": ["sancoes"], "se": ""}],
    "decreto-1998-2026-art-7-par1-contrato": [{"re": r"multa.{0,200}%", "em": ["sancoes"], "se": ""}],
    "decreto-1998-2026-art-7-par1-edital": [{"re": r"multa.{0,200}%", "em": ["sancoes"], "se": ""}],
}


def gravar(tabela: dict) -> None:
    for chave, palavras in DO_PROGRAMA.items():
        entrada = tabela.setdefault(chave, {"palavras": []})
        entrada["palavras"] = [q for q in entrada["palavras"] if "re" not in q and q not in palavras] + palavras
    confere.LIGACOES.write_text(json.dumps(dict(sorted(tabela.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("familia")
    p.add_argument("--guardar", required=True, type=Path)
    p.add_argument("--segundos", type=int, default=150)
    p.add_argument("--mostrar", action="store_true")
    a = p.parse_args()
    documento = "contrato" if a.familia == "minuta_pregao" else "edital"
    nomes = [a.familia] + (["anexos_pregao"] if a.familia.startswith("pregao") else ["ata_pregao"] if a.familia == "minuta_pregao" else [])
    com_cond = [(x.texto, "+".join(c for c in (s.cond, x.cond) if c)) for n in nomes for s in te.familia(n) for x in s.linhas if x.nivel != ">"]
    linhas = [t for t, _ in com_cond]
    tabela = confere.ligacoes().copy()
    todas = {e["chave"]: e for e in confere.exigencias(documento)}
    grupo = confere.grupo_da(a.familia)
    abertas = [e for k, e in todas.items() if not (grupo in tabela.get(k, {}).get("fora", {}) or any("re" in q or simples(q["t"]) in simples(t) for q in tabela.get(k, {}).get("palavras", []) for t in linhas))]
    print(a.familia, "exigências", len(todas), "por ligar", len(abertas))
    if not abertas:
        return gravar(tabela)
    pedido = "TEXTO PADRÃO\n" + "\n".join(f"{n}: {t}" for n, t in enumerate(linhas, 1)) + "\n\nEXIGÊNCIAS\n" + "\n".join(
        f"E{n}: {e['exigencia']}" + (f" (só quando: {e['condicao']})" if e.get("condicao") else "") for n, e in enumerate(abertas, 1))
    r = PelaAssinatura(time.monotonic() + a.segundos, a.guardar, trocado=(modelo.OPUS, "low")).escrever(SISTEMA, pedido, tarefa="liga")
    conta = {"ligada": 0, "fora": 0, "falta": [], "não estava no parágrafo": 0}
    for m in re.finditer(r"(?m)^E(\d+)\|([^|]+)\|(.*)$", r.texto):
        n, onde, resto = int(m.group(1)), m.group(2).strip(), m.group(3).strip()
        if not 1 <= n <= len(abertas):
            continue
        e = abertas[n - 1]
        if onde == "FORA":
            tabela.setdefault(e["chave"], {"palavras": []}).setdefault("fora", {})[grupo] = resto
            conta["fora"] += 1
        elif onde == "FALTA":
            conta["falta"].append(f"{e['chave']}: {resto}")
        elif onde.isdigit() and 1 <= int(onde) <= len(linhas) and simples(resto) in simples(linhas[int(onde) - 1]) and "{" not in resto and len(resto) > 15:
            tabela.setdefault(e["chave"], {"palavras": []})["palavras"].append({"t": resto, "se": com_cond[int(onde) - 1][1]})
            conta["ligada"] += 1
        else:
            conta["não estava no parágrafo"] += 1
    gravar(tabela)
    print({k: v if isinstance(v, int) else len(v) for k, v in conta.items()}, "segundos", r.segundos, "uso", vars(r.uso) if hasattr(r.uso, "__dict__") else r.uso)
    if a.mostrar:
        print("\n".join(conta["falta"]))


if __name__ == "__main__":
    main()
