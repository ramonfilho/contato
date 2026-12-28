"""Carrega as normas no banco e confere o texto delas toda semana, dentro da rotina da noite que já roda (Decisão 335, 27/12/2026).

Para que serve: a lei guardada continua sendo a lei de hoje. Quando um artigo muda, a equipe recebe o que mudou e as frases do redator que dependem dele.
Entrada: a lista contato/dados/leis/leis.json, o Leitor dos portais (contato/leis_fontes.py), a pasta dos decretos que a varredura do mês mantém e `pedir`, que leva cada
operação à função do banco.
O que acontece:
1- pergunta ao banco quando cada norma foi conferida (leis.estado) e lê no portal só as que têm 7 dias ou mais, a começar pela que nunca entrou e pela mais antiga.
2- manda a norma ao banco (leis.gravar), que só grava o que mudou.
3- os decretos e as leis do município não são lidos de novo no portal: o texto vem da pasta, e a linha só vai ao banco quando a varredura do mês mudou algo.
4- o que mudou vira aviso, com o texto de antes, o de agora e as frases que citam o artigo (contato/leis_citadas.py e a lista de exigências).
A página que mudou de forma vai para a nota, e a norma volta na noite seguinte. Com 21 dias sem conferência, vira aviso.
A norma que o portal recusa segue a regra comum (carga_mapa/recusa_do_portal.py): na noite seguinte ela é a última, e na segunda recusa vai para a lista dos recusados e as outras do
portal são lidas. Sem isso, a mesma norma seria a primeira toda noite e as outras do portal nunca seriam conferidas.
Saída: o relatório da rodada. O tempo acabou, a norma que faltou é a primeira da próxima noite.

Linha de comando:
    python -m contato.leis_conferencia carregar --banco URL [--pasta contato/dados/base_dos_decretos] [--so CHAVE ...] [--todas]
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import re
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from carga_mapa import recusa_do_portal
from contato import leis_citadas, leis_corte, leis_fontes, leis_guardadas, normas_por_artigo, recusas_no_banco
from contato.leis_fontes import LeiLida, Leitor, Norma

LISTA = Path(__file__).parent / "dados" / "leis" / "leis.json"
TEXTOS = LISTA.with_name("textos.jsonl.gz")
DIAS = 7
DIAS_SEM_CONFERIR = 21
TEMPO_S = 420.0                   # as 118 normas não cabem numa noite, com 3 segundos entre dois pedidos do mesmo portal, e as que faltam entram na seguinte
FRASES_NO_AVISO = 8
MUDANCAS_NO_AVISO = 6
MUNICIPIO_DA_PASTA = "Contagem"

Pedir = Callable[[str, dict], Any]


def normas_da_lista(caminho: Path = LISTA) -> list[Norma]:
    return [Norma(**{c: v for c, v in x.items() if c != "porque"}) for x in json.loads(caminho.read_text(encoding="utf-8"))["leis"]]


def da_vez(estado: Sequence[dict], normas: Sequence[Norma], hoje: dt.date, dias: int = DIAS) -> list[Norma]:
    """As normas que nunca entraram e as que têm `dias` ou mais sem conferência, a mais antiga primeiro."""
    conferida = {x["chave"]: x["conferida_em"] for x in estado}
    limite = (hoje - dt.timedelta(days=dias)).isoformat()
    return sorted((n for n in normas if conferida.get(n.chave, "") <= limite), key=lambda n: conferida.get(n.chave, ""))


def para_o_banco(lida: LeiLida, dia: str) -> dict:
    n = lida.norma
    lei = {"chave": n.chave, "tipo": n.tipo, "numero": n.numero, "ano": n.ano, "esfera": n.esfera, "vale_em": n.vale_em, "nome": n.nome, "ementa": lida.ementa or None,
           "fonte": lida.fonte, "endereco": lida.endereco, "em_vigor": lida.em_vigor}
    return {"lei": lei, "dispositivos": [{c: v for c, v in asdict(d).items() if v is not None} for d in lida.dispositivos], "dia": dia}


# ---------- os decretos e as leis do município, que a varredura do mês já mantém ----------

def da_pasta(raiz: Path) -> list[tuple[LeiLida, str]]:
    """Cada norma municipal da pasta (decretos_contagem/), com o dia em que a página dela foi lida. O corte por artigo é o que a varredura já fez."""
    pasta = raiz / "decretos_contagem"
    registros = [json.loads(x) for x in (pasta / "normas_por_artigo.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    grupos: dict[tuple, list[dict]] = {}
    for x in normas_por_artigo.classificar(registros):
        if x["esfera"] == "municipal":
            grupos.setdefault((x["norma"], x["numero"], x["ano"]), []).append(x)
    saida = []
    for (tipo, numero, ano), artigos in sorted(grupos.items()):
        arquivo = next(iter(sorted(pasta.glob(f"{tipo}_{numero}_{ano}*.md"))), None)
        cabeca = arquivo.read_text(encoding="utf-8")[:6000] if arquivo else ""
        link = re.search(r"^Link:\s*(https?://\S+)", cabeca, re.MULTILINE)
        dia = re.search(r"^Baixado em (\d{4}-\d\d-\d\d)", cabeca, re.MULTILINE)
        ementa = re.search(r"^Ementa:\s*(.+?)\n\s*\n", cabeca, re.MULTILINE | re.DOTALL)
        if not link:
            continue                     # sem o endereço oficial a norma não entra
        dispositivos = []
        for a in artigos:
            situacao = {"vigente": "em_vigor", "substituida": "alterado", "revogada": "revogado", "vetada": "vetado"}.get(a["decisao"].situacao)
            if situacao is None:
                continue                 # a redação "a conferir" não é texto em vigor
            parte = " / ".join(x for x in (a["capitulo"], a["secao"]) if x) or None
            for d in leis_corte.dispositivos_do_artigo(a["artigo"], a["texto"].split("\n"), parte):
                dispositivos.append(d if situacao == "em_vigor" else leis_corte.replace(d, situacao=situacao))
        dispositivos = leis_corte.fecha(dispositivos)
        norma = Norma(tipo, numero, ano, "municipal", MUNICIPIO_DA_PASTA, "pasta")
        if dispositivos:
            saida.append((LeiLida(norma, leis_corte.so_espacos(ementa.group(1))[:1500] if ementa else "", "Portal da legislação do município", link.group(1),
                                  any(d.em_vigor for d in dispositivos), dispositivos), dia.group(1) if dia else ""))
    return saida


# ---------- as normas que vão com o texto dentro do pacote ----------

def do_pacote(caminho: Path = TEXTOS) -> Iterator[dict]:
    """{lei, dispositivos, dia} de cada norma, no formato de leis.gravar. São as normas de portal que o leitor da noite não abre (conselhos, ministérios, Inmetro, Copam),
    e as de portal conhecido, para a base não levar semanas para encher. O texto foi baixado do endereço oficial que está na norma."""
    with gzip.open(caminho, "rt", encoding="utf-8") as linhas:
        yield from map(json.loads, linhas)


# ---------- a rodada ----------

def _curto(texto: str | None, letras: int = 220) -> str:
    texto = leis_corte.so_espacos(texto or "")
    return texto if len(texto) <= letras else texto[:letras].rsplit(" ", 1)[0] + "..."


def texto_da_mudanca(nome: str, endereco: str, mudou: Sequence[dict], exigencias: Sequence[dict], frases: Sequence[leis_citadas.Frase]) -> str:
    """O aviso da equipe: o que mudou, o endereço oficial e as frases do redator que dependem dos artigos mudados."""
    partes = [f"{nome} mudou em {len(mudou)} {'ponto' if len(mudou) == 1 else 'pontos'}. Confira em {endereco}."]
    for m in mudou[:MUDANCAS_NO_AVISO]:
        onde = f"Art. {m['artigo']}, {m['dispositivo']}" if m["artigo"][:1].isdigit() else f"{m['artigo']}, {m['dispositivo']}"
        antes, agora = _curto(m["antes"]), _curto(m["depois"])
        partes.append(f"{onde}. Antes: \"{antes}\" Agora: \"{agora}\"" if antes and agora else f"{onde}. Entrou: \"{agora}\"" if agora else f"{onde}. Saiu: \"{antes}\"")
    if len(mudou) > MUDANCAS_NO_AVISO:
        partes.append(f"Os outros {len(mudou) - MUDANCAS_NO_AVISO} pontos estão no banco.")
    dependem = [f"{f.arquivo}, linha {f.linha}: \"{_curto(f.texto)}\"" for f in frases]
    dependem += [f"exigência de {e['documento'].replace('_', ' ')}: \"{_curto(e['exigencia'])}\"" for e in exigencias]
    if not dependem:
        return " ".join([*partes, "Nenhuma frase do redator cita esse texto."])
    partes.append(f"Frases do redator que dependem dele ({len(dependem)}): " + " | ".join(dependem[:FRASES_NO_AVISO]))
    return " ".join(partes) + (f" | e mais {len(dependem) - FRASES_NO_AVISO}." if len(dependem) > FRASES_NO_AVISO else "")


def _frases(norma: Norma, mudou: Sequence[dict]) -> list[leis_citadas.Frase]:
    return leis_citadas.que_dependem((norma.tipo, norma.numero, norma.ano), mudou, leis_citadas.frases_do_redator())


def conferir(pedir: Pedir, hoje: dt.date, *, leitor: Leitor, pasta: Path | None = None, textos: Path | None = None, normas: Sequence[Norma] | None = None, dias: int = DIAS,
             tempo_s: float = TEMPO_S, relogio: Callable[[], float] = time.monotonic, recusas: recusas_no_banco.Fila | None = None) -> dict:
    inicio = relogio()
    normas = normas_da_lista() if normas is None else normas
    estado = {x["chave"]: x for x in pedir("leis.estado", {})}
    r: dict[str, Any] = {"conferidas": 0, "entraram": [], "mudaram": [], "falhas": [], "faltaram": 0, "linhas_novas": 0, "aviso": [], "nota": []}

    def guarda(lida: LeiLida, dia: str) -> None:
        feito = pedir("leis.gravar", para_o_banco(lida, dia))
        r["conferidas"] += 1
        r["linhas_novas"] += feito["linhas_novas"]
        if feito["primeira_vez"]:
            r["entraram"].append(lida.norma.nome)
        elif feito["mudou"]:
            r["mudaram"].append(lida.norma.nome)
            r["aviso"].append(texto_da_mudanca(lida.norma.nome, lida.endereco, feito["mudou"], feito["exigencias"], _frases(lida.norma, feito["mudou"])))
    for x in do_pacote(textos) if textos else ():
        chave, nome = x["lei"]["chave"], x["lei"]["nome"]
        if estado.get(chave, {}).get("conferida_em", "") >= x["dia"]:
            continue                         # o banco já tem este texto, ou um mais novo que veio do portal
        if relogio() - inicio > tempo_s:
            r["faltaram"] += 1
            continue
        try:
            feito = pedir("leis.gravar", x)
            r["linhas_novas"] += feito["linhas_novas"]
            r["conferidas"] += 1
            if feito["primeira_vez"]:
                r["entraram"].append(nome)
            estado[chave] = {"chave": chave, "conferida_em": x["dia"], "impressao": ""}
        except Exception as erro:  # noqa: BLE001 - a norma que falha não segura as outras, e volta na noite seguinte
            r["falhas"].append(nome)
            r["nota"].append(f"{nome} não foi gravada: {type(erro).__name__}: {str(erro)[:300]}")
    recusas = recusas or recusas_no_banco.NoBanco(pedir, recusas_no_banco.LEIS)
    fila = recusas.na_ordem(da_vez(list(estado.values()), normas, hoje, dias), lambda n: n.chave)
    for k, norma in enumerate(fila):
        if relogio() - inicio > tempo_s:
            r["faltaram"] += len(fila) - k
            r["nota"].append(f"o tempo da conferência das leis acabou, e {r['faltaram']} ficaram para a próxima noite")
            break
        try:
            guarda(leis_fontes.ler(norma, leitor), hoje.isoformat())
            recusas.entregou(norma.chave)
        except leis_fontes.PortalFechado:
            r["faltaram"] += 1               # o portal recusou outra página nesta rodada, e esta nem foi pedida
        except Exception as erro:  # noqa: BLE001 - a norma que falha não segura as outras, e volta na noite seguinte
            if isinstance(erro, leis_fontes.PortalRecusou) and erro.portal and recusas.recusou(norma.chave, str(erro), erro.do_robo):
                leitor.reabre(erro.portal)
            r["falhas"].append(norma.nome)
            motivo = f"{norma.nome} não foi conferida: {type(erro).__name__}: {str(erro)[:300]}"
            ultima = estado.get(norma.chave, {}).get("conferida_em")
            passados = (hoje - dt.date.fromisoformat(ultima)).days if ultima else 0
            (r["aviso"] if passados >= DIAS_SEM_CONFERIR and passados % DIAS == 0 else r["nota"]).append(motivo + (f" (a última conferência tem {passados} dias)" if ultima else ""))
    if recusas.entraram_na_lista:
        r["aviso"].append("Na conferência das leis, " + recusa_do_portal.aviso(recusas.entraram_na_lista))
    for lida, dia in da_pasta(pasta) if pasta else []:
        guardada = estado.get(lida.norma.chave)
        if guardada and guardada["conferida_em"] >= dia and guardada["impressao"] == leis_corte.impressao_da_lei(lida.dispositivos):
            continue
        try:
            guarda(lida, dia or hoje.isoformat())
        except Exception as erro:  # noqa: BLE001
            r["falhas"].append(lida.norma.nome)
            r["nota"].append(f"{lida.norma.nome} não foi gravada: {type(erro).__name__}: {str(erro)[:300]}")
    r["segundos"] = round(relogio() - inicio, 1)
    return r


def main(argv: list[str] | None = None) -> int:
    pai = argparse.ArgumentParser(prog="python -m contato.leis_conferencia")
    c = pai.add_subparsers(dest="comando", required=True).add_parser("carregar", help="lê nos portais as normas da lista e grava o que mudou")
    c.add_argument("--banco", required=True, help="a URL do banco do piloto, com a migração 0069 aplicada")
    c.add_argument("--pasta", help="a pasta dos decretos do município (contato/dados/base_dos_decretos)")
    c.add_argument("--so", nargs="*", default=[], help="só as normas com estas chaves")
    c.add_argument("--todas", action="store_true", help="confere todas, sem esperar os 7 dias")
    c.add_argument("--hoje", help="AAAA-MM-DD")
    args = pai.parse_args(argv)
    from contato import db
    from contato.lambdas import compras_banco
    con = db.conectar("compras", args.banco, migrar_ao_abrir=False, pasta_migracoes=compras_banco.PASTA)
    try:
        normas = [n for n in normas_da_lista() if not args.so or n.chave in args.so]
        r = conferir(lambda op, dados: compras_banco.executar(con, op, dados), dt.date.fromisoformat(args.hoje) if args.hoje else dt.date.today(), leitor=Leitor(),
                     pasta=Path(args.pasta) if args.pasta else None, normas=normas, dias=0 if args.todas else DIAS, tempo_s=3600)
        resumo = leis_guardadas.estado(con)
    finally:
        con.close()
    print(json.dumps({**r, "guardadas": len(resumo), "dispositivos": sum(x["dispositivos"] for x in resumo)}, ensure_ascii=False, indent=1))
    return 1 if r["falhas"] else 0


if __name__ == "__main__":
    sys.exit(main())
