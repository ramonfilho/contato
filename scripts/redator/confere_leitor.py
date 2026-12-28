"""Conta, em cada documento, os defeitos que o leitor independente de 27/12/2026 apontou, para comparar duas versões.

Entrada: PASTA e uma ou mais pastas de versão dentro dela. O que acontece: cada documento pronto passa pelos mesmos padrões. Saída: uma linha por documento e versão.
Uso: python -m scripts.redator.confere_leitor PASTA . com_ficha
"""
import re
import sys
from pathlib import Path

from contato.redator_conferencia import FALTA, simples

DEFEITOS = {
    "vaga": r"\bcom folga\b|com margem|fabricacao recente|peso reduzid|muito abaixo|conforme a especificacao tecnica|(?:norma|laudo|registro|certificad)\w*[^.;,]{0,25} quando houver",
    "definitivo pelo fiscal": r"(?:recebimento definitivo|definitivamente)[^.;]{0,60}pelo (?:servidor )?fiscal|fiscal do contrato[^.;]{0,50}(?:recebimento definitivo|definitivamente)",
    "pagamento conta de outro marco": r"\bpagamento\b[^.;]{0,140}\bdias\b[^.;]{0,40}(?:contad\w+|a partir|apos)[^.;]{0,40}(?:atest|recebimento definitivo|liquidac)",
    "estudo aprovado": r"estudo tecnico preliminar[ ,()a-z]{0,8} (?:ja |devidamente )?aprovad",
    "garantia dos servicos": r"garantia dos servicos",
    "multa sem percentual": r"multa[^.;]{0,120}(?:dentro dos limites|limites previstos)",
    "conta que consta do estudo": r"(?:constam?|demonstrad\w+)[^.;]{0,60}(?:parte \d+ do )?estudo",
}


def main() -> None:
    pasta = Path(sys.argv[1])
    for doc in sorted(p.name for p in pasta.glob("??_*.txt")):
        for versao in sys.argv[2:]:
            if (arquivo := pasta / versao / doc).exists():
                bruto = arquivo.read_text(encoding="utf-8")
                s = re.sub(r"\bnotas? fisca(?:l|is)\b", "nota", simples(FALTA.sub(" ", bruto)))
                conta = {k: n for k, v in DEFEITOS.items() if (n := len(re.findall(v, s)))}
                print(f"{doc[:12]:12s} {versao:10s} {conta} | campos {len(FALTA.findall(bruto))} | percentuais de multa {sorted(set(re.findall(r'multa[^.;]{0,90}?([0-9,]+)%', s)))}")


if __name__ == "__main__":
    main()
