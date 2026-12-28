"""Monta contato/textos_do_edital/: o texto padrão vigente de cada tipo de edital de Contagem, tirado do edital mais novo de cada secretaria.

Entrada: o banco com as partes lidas dos PDFs (só leitura) e o roteiro de cada família (scripts/edital/roteiros.py), que diz de qual edital sai cada seção e o que muda
de uma compra para outra. O que acontece: cada parágrafo do edital âncora perde o número e ganha o nível, o parágrafo que só vale para aquela compra é trocado pelo campo
ou pela seção do termo, e "item 9.2.1" vira uma referência que o programa numera de novo. Saída: um arquivo de texto por família, que se lê e se corrige à mão.
Uso: python -m scripts.edital.monta_textos --banco postgresql://localhost:5499/bancada_2026_12_25_0935 [--so pregao_licitacao]
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import psycopg

from contato import texto_do_edital as te
from scripts.edital import roteiros
from scripts.edital.paragrafos import LETRA, MARCA, junta, pedacos

_REF = re.compile(r"(?i)\b(sub)?ite(ns|m)\s+((?:n[º°.]\s*)?[“\"]?\d{1,2}(?:\s*\.\s*\d{1,3})*[”\"]?(?:\s*(?:,|e|a|ou|ao)\s*[“\"]?\d{1,2}(?:\s*\.\s*\d{1,3})+[”\"]?)*)")
_GLUE = re.compile(r"[;,]\s+(?:e\s+)?(?=[a-l]\.\s+[A-Za-zÀ-ÿ])")


def do_banco(con: psycopg.Connection, chave: str, sequencial: int, ordem: int) -> list[str]:
    linha = con.execute("SELECT texto FROM parte_do_documento_da_compra WHERE vigente AND chave_compra = %s AND sequencial_documento = %s AND ordem = %s",
                        (chave, sequencial, ordem)).fetchone()
    if linha is None:
        raise SystemExit(f"não achei a parte {chave} {sequencial} {ordem}")
    return junta(pedacos(linha[0]))              # o pedaço que voltou para o parágrafo de cima fica vazio, e o endereço dos outros não anda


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


def _limpo(t: str) -> str:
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
        s = te.Secao(chave, titulo, cond, [te.ler_linha(x) for x in r.get("antes", {}).get(chave, ())])
        for i in range(ini, fim):
            if (doc, i) in r["trocas"]:
                novo = r["trocas"][doc, i]
                s.linhas += [te.ler_linha(x) for x in ([novo] if isinstance(novo, str) else novo or [])]
                nivel, numero, _ = _nivel(docs[doc][i])
                if numero and s.linhas:
                    antigos.setdefault((doc, numero), s.linhas[-1])
                continue
            for pedaco in _GLUE.split(docs[doc][i]) if LETRA.match(docs[doc][i]) else [docs[doc][i]] if docs[doc][i] else []:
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


_REGRA = re.compile(r"\b(?:arts?\. ?\d[^;.]*?(?:Lei nº [\d./]+|Lei Complementar nº [\d./]+|Decreto Municipal nº [\d./]+|decreto)|Decreto Municipal nº [\d./]+|Lei nº [\d./]+)")


def frases_do_sistema() -> list[tuple[str, str, str, list[str]]]:
    """(texto padrão, seção, frase, artigos que ela cita) de cada frase que não é da prefeitura: as que a lei pede, e as que só entram quando o termo não diz."""
    sai = []
    for nome, r in roteiros.FAMILIAS.items():
        for chave, linhas in r.get("acrescimos", {}).items():
            dono: list[str] = []
            for bruta in linhas:
                x = te.ler_linha(bruta)
                cita = [m.group(0) for m in _REGRA.finditer(x.texto)]
                dono = cita if x.texto.endswith(":") else dono if x.nivel != "1" else []
                sai.append((nome, chave, x.texto, cita or dono))
        for troca in r["trocas"].values():
            for bruta in [troca] if isinstance(troca, str) else troca or []:
                x = te.ler_linha(bruta)
                if "!tem." in x.cond or "!tr_" in x.cond:
                    sai.append((nome, "quando o termo não diz", x.texto, [m.group(0) for m in _REGRA.finditer(x.texto)]))
    return sai


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--banco", required=True)
    p.add_argument("--so")
    p.add_argument("--frases", type=Path, help="grava a lista das frases que o sistema acrescentou, cada uma com o artigo, e não mexe nos textos")
    a = p.parse_args()
    if a.frases:
        vistas: dict[str, tuple[set[str], str, list[str]]] = {}
        for nome, secao, frase, artigos in frases_do_sistema():
            vistas.setdefault(frase, (set(), secao, artigos))[0].add(nome)
        a.frases.write_text("\n".join(f"{n}. [{', '.join(sorted(nomes))}, {secao}] {frase}\n   Regra: {'; '.join(artigos) or 'manda ler o termo de referência, e não cria regra'}" for n, (frase, (nomes, secao, artigos)) in enumerate(vistas.items(), 1)) + "\n", encoding="utf-8")
        print(len(vistas), "frases")
        return
    with psycopg.connect(a.banco, options="-c default_transaction_read_only=on") as con:
        for nome, r in roteiros.FAMILIAS.items():
            if a.so and a.so not in nome:
                continue
            secoes = familia(con, nome, r)
            (te.PASTA / f"{nome}.txt").write_text(te.escrever_arquivo(r["fonte"], secoes), encoding="utf-8")
            print(nome, len(secoes), "seções", sum(len(s.linhas) for s in secoes), "parágrafos", sum(len(x.texto) for s in secoes for x in s.linhas), "letras")


if __name__ == "__main__":
    main()
