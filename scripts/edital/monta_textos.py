"""Monta contato/textos_do_edital/: o texto padrão vigente de cada tipo de edital de Contagem, tirado do edital mais novo de cada secretaria.

Entrada: o banco com as partes lidas dos PDFs (só leitura) e o roteiro de cada família (scripts/edital/roteiros.py), que diz de qual edital sai cada seção e o que muda
de uma compra para outra. O que acontece: cada parágrafo do edital âncora perde o número e ganha o nível, o parágrafo que só vale para aquela compra é trocado pelo campo
ou pela seção do termo, e "item 9.2.1" vira uma referência que o programa numera de novo. Saída: um arquivo de texto por família, que se lê e se corrige à mão.
Uso: python -m scripts.edital.monta_textos --banco postgresql://localhost:5499/bancada_2026_12_25_0935 [--so pregao_licitacao]
"""
from __future__ import annotations

import argparse
import re

import psycopg

from contato import texto_do_edital as te
from scripts.edital import roteiros
from scripts.edital.paragrafos import LETRA, MARCA, paragrafos

_REF = re.compile(r"(?i)\b(sub)?ite(ns|m)\s+((?:n[º°.]\s*)?[“\"]?\d{1,2}(?:\s*\.\s*\d{1,3})*[”\"]?(?:\s*(?:,|e|a|ou|ao)\s*[“\"]?\d{1,2}(?:\s*\.\s*\d{1,3})+[”\"]?)*)")
_GLUE = re.compile(r"[;,]\s+(?:e\s+)?(?=[a-l]\.\s+[A-Za-zÀ-ÿ])")


def do_banco(con: psycopg.Connection, chave: str, sequencial: int, ordem: int) -> list[str]:
    linha = con.execute("SELECT texto FROM parte_do_documento_da_compra WHERE vigente AND chave_compra = %s AND sequencial_documento = %s AND ordem = %s",
                        (chave, sequencial, ordem)).fetchone()
    if linha is None:
        raise SystemExit(f"não achei a parte {chave} {sequencial} {ordem}")
    return paragrafos(linha[0])


def _nivel(p: str) -> tuple[str, str | None, str]:
    """(nível, número antigo, texto). O número com um ponto só é o nível 1, e a letra é "a"."""
    m = MARCA.match(p)
    letra = LETRA.match(p)
    if letra:
        return "a", None, p[letra.end():]
    if not m:
        return ".", None, p
    resto = p[m.end():].strip()
    if m.group(1):
        numero = re.sub(r"\s", "", m.group(1))
        return str(min(4, numero.count("."))), numero, resto
    if m.group(2):
        return "1", m.group(2), resto
    return "a", None, resto


_CARIMBO = re.compile(r"(?i)assinado (?:digitalmente )?por \d+ pessoas?:.*?(?:informe o c[oó]digo\s+[0-9A-F-]{8,}|$)|para verificar a validade das assinaturas,? acesse\s+\S+(?:\s+e informe o c[oó]digo\s+[0-9A-F-]{8,})?")


def _limpo(t: str) -> str:
    t = _CARIMBO.sub(" ", t)
    t = re.sub(r"\b([Nn])este\s+((?i:termo de refer[eê]ncia))", r"\1o \2", t)
    t = re.sub(r"\b([Dd])este\s+((?i:termo de refer[eê]ncia))", r"\1o \2", t)
    t = re.sub(r"(\w)- (\w)", r"\1\2" if re.search(r"[a-zà-ÿ]- [a-zà-ÿ]", t) else r"\1- \2", t)
    return re.sub(r"\s+", " ", t).replace(" ,", ",").strip()


def familia(con: psycopg.Connection, nome: str, r: dict) -> list[te.Secao]:
    docs = {a: do_banco(con, *onde) for a, onde in r["docs"].items()}
    antigos: dict[tuple[str, str], te.Linha] = {}
    das_secoes = {(doc, m.group(1)): chave for doc, ini, _, chave, _, _ in r["secoes"] for i in (ini, ini - 1) if (m := re.match(r"\s*(\d{1,2})\s*[.)–-]*\s+[A-ZÀ-Ý]", docs[doc][i]))
                  and docs[doc][i][:25].upper() == docs[doc][i][:25]}
    secoes: list[te.Secao] = []
    for doc, ini, fim, chave, titulo, cond in r["secoes"]:
        s = te.Secao(chave, titulo, cond, [])
        for i in range(ini, fim):
            if (doc, i) in r["trocas"]:
                novo = r["trocas"][doc, i]
                s.linhas += [te.ler_linha(x) for x in ([novo] if isinstance(novo, str) else novo or [])]
                nivel, numero, _ = _nivel(docs[doc][i])
                if numero and s.linhas:
                    antigos.setdefault((doc, numero), s.linhas[-1])
                continue
            for pedaco in _GLUE.split(docs[doc][i]) if LETRA.match(docs[doc][i]) else [docs[doc][i]]:
                nivel, numero, texto = _nivel(pedaco)
                if nivel == "." and s.linhas and s.linhas[-1].nivel != ">" and not re.search(r"[.;:!?]$", s.linhas[-1].texto):
                    s.linhas[-1].texto = _limpo(s.linhas[-1].texto + " " + texto)
                    continue
                linha = te.Linha(nivel, _limpo(texto), "", None)
                linha.doc = doc
                s.linhas.append(linha)
                if numero:
                    antigos.setdefault((doc, numero), linha)
        s.linhas += [te.ler_linha(x) for x in r.get("acrescimos", {}).get(chave, ())]
        secoes.append(s)
    for s in secoes:                         # o que sobrou da compra âncora dentro de um parágrafo que é padrão no resto
        for linha in s.linhas:
            for de, para in r.get("consertos", ()):
                linha.texto = re.sub(de, para, linha.texto)
        s.linhas = [x for x in s.linhas if x.texto]
    for s in secoes:                         # "item 9.2.1" aponta para a linha, e o número sai na hora de escrever
        for linha in s.linhas:
            doc = getattr(linha, "doc", None)
            if doc is None:
                continue

            def aponta(m: re.Match) -> str:
                depois = linha.texto[m.end():m.end() + 45].lower()
                if "termo de refer" in depois or "projeto básico" in depois:
                    return m.group(0)

                def um(n: re.Match) -> str:
                    numero = re.sub(r"\s", "", n.group(0))
                    if (doc, numero) in das_secoes:
                        return "{secao:" + das_secoes[doc, numero] + "}"
                    alvo = antigos.get((doc, numero))
                    if alvo is None:
                        print(f"   [{nome}] {s.chave}: não achei o item {n.group(0)} citado em: {linha.texto[:90]}")
                        return n.group(0)
                    alvo.id = alvo.id or f"{nome[:3]}{n.group(0).replace(' ', '').replace('.', '_')}"
                    return "{item:" + alvo.id + "}"
                return m.group(0)[:m.start(3) - m.start(0)] + re.sub(r"[“\"]?(\d{1,2}(?:\s*\.\s*\d{1,3})*)[”\"]?", lambda n: um(re.match(r"\d.*", n.group(1))), m.group(3))
            linha.texto = _REF.sub(aponta, linha.texto)
    return secoes


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--banco", required=True)
    p.add_argument("--so")
    a = p.parse_args()
    with psycopg.connect(a.banco, options="-c default_transaction_read_only=on") as con:
        for nome, r in roteiros.FAMILIAS.items():
            if a.so and a.so not in nome:
                continue
            secoes = familia(con, nome, r)
            (te.PASTA / f"{nome}.txt").write_text(te.escrever_arquivo(r["fonte"], secoes), encoding="utf-8")
            print(nome, len(secoes), "seções", sum(len(s.linhas) for s in secoes), "parágrafos", sum(len(x.texto) for s in secoes for x in s.linhas), "letras")


if __name__ == "__main__":
    main()
