"""A atualização das decisões dos tribunais de contas: o diário do TCE-MG e o informativo do TCU (item 0.1.11 do sistema de compras, 22/12/2026).

Para que serve: as decisões do item 0.1.8 ficam em dia sem carga à mão. A decisão nova do Tribunal de Contas de Minas e a tese nova do
Informativo de Licitações e Contratos do TCU entram no banco classificadas como no item 0.1.8 (decisão 1071 do registro do Escritório,
18/12/2026, e Decisão 14 de 19/12/2026, que troca os acórdãos do TCU pelo informativo).
O que consome:
- TCE-MG: o Diário Oficial de Contas (doc.tce.mg.gov.br) pelo leitor do item 0.1.8 (contato/decisoes_doc_tce_mg.py). São as mesmas quatro
  buscas da carga ("Prefeitura Municipal de Contagem", "Município de Contagem", "Denúncia", "Representação"), só na janela que vai da
  última edição guardada, menos uma folga de 7 dias, até hoje, com a mesma escolha de seções da carga (nas buscas de Contagem, a
  Coordenadoria de Registro e o Ministério Público, e nas do resto de Minas só a Coordenadoria de Registro). O texto de cada edição sai
  pelo pdftotext sem -layout, o mesmo extrator da carga, porque a chave da decisão é o hash da ementa e outro extrator mudaria a chave.
- TCU: o CSV do informativo (contato/decisoes_tcu.LINK_DO_CSV), pedido com o ETag da última cópia e só lido quando mudou.
- O que já está guardado: as linhas do item 0.1.8 (o arquivo jsonl, ou as linhas do banco) e as leituras feitas por modelo.
O que acontece:
1- TCE-MG: separa e classifica as decisões das edições da janela pelo mesmo código da carga (contato.decisoes_tribunais.corrida), com as
   leituras de modelo que tocam essas edições. O item de ata de um processo que já teve decisão com ementa numa edição de antes da
   janela é descartado, como a carga faz com o corpus inteiro (a lista dos processos fica em processos_com_ementa.json, na pasta de
   trabalho, e cresce a cada rodada).
2- compara com o que está guardado. A linha nova tem chave que não existe. A mudada tem a mesma chave e algum campo diferente. A
   republicação tem o mesmo número e a mesma decisão de uma linha guardada com outra chave (a carga também junta as duas numa só). O
   resto é igual.
3- TCU: o item novo com leitura vira linha (contato.decisoes_tcu.linha_do_item). O item novo sem leitura fica fora e sai na lista a_ler,
  como na carga (contato.decisoes_tcu.monta_linhas).
4- na rodada da noite (so_novas, contato/atualizacao_da_noite.py, Decisões 98 e 101 de 22/12/2026) as guardadas chegam só com a chave
  (operação decisoes.chaves), nada já guardado é regravado, o item novo do TCU sem leitura vira linha a ler, e as linhas novas inteiras
  (novas_inteiras, com a ementa) passam pelo classificador das decisões (contato/classificador_das_decisoes.py) antes da gravação.
Quem usa o que produz: a gravação das decisões (contato/decisoes_no_banco.py, operação decisoes.gravar da função do banco do piloto),
que recebe as linhas novas e as mudadas, no formato do item 0.1.8. Nenhum formato novo de dado.
Como se prova: rodada à mão sobre edições que a carga já leu dá 0 novas e 0 mudadas, e as edições depois da carga dão as linhas novas.

Robô honesto: uma requisição por vez, 3 s entre elas, TLS sempre ligado, nome de cliente genérico, parada no primeiro 401, 403, 429 ou
captcha (o leitor do item 0.1.8 já faz). O texto do diário e do CSV é dado e nunca instrução.

Linha de comando:
    python -m contato.decisoes_atualizacao tce-mg --guardadas d.jsonl --leituras l.jsonl --trabalho PASTA [--hoje AAAA-MM-DD] --saida novas.jsonl
    python -m contato.decisoes_atualizacao tcu --guardadas tcu.jsonl --leituras tcu_leituras.jsonl --estado estado.json --saida novas.jsonl
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from contato import decisoes_doc_tce_mg as doc
from contato import decisoes_tcu, recusas_no_banco
from contato import decisoes_tribunais as dtr
from contato.decisoes_no_banco import CAMPOS_DO_ARQUIVO

TERMOS_DE_CONTAGEM = ("Prefeitura Municipal de Contagem", "Município de Contagem")
TERMOS_DO_RESTO_DE_MINAS = ("Denúncia", "Representação")
SECOES_DE_CONTAGEM = ("Coordenadoria de Registro", "Ministério Público")
SECOES_DO_RESTO_DE_MINAS = ("Coordenadoria de Registro",)
FOLGA_DIAS = 7
LIMITE_S = 540.0
ARQUIVO_DOS_PROCESSOS = "processos_com_ementa.json"
_EDICAO = re.compile(r"/ViewDiario/(\d+)")
_PROCESSO = re.compile(r"\b(\d{6,7})\b")
_CAMPOS_COMPARADOS = tuple(c for c in CAMPOS_DO_ARQUIVO if c != "chave")


class SemExtrator(RuntimeError):
    """O pdftotext não existe na máquina: sem ele a chave da decisão mudaria, então nada é lido."""


# ---------------------------------------------------------------------------------------------------------------------------------
# O que já está guardado
# ---------------------------------------------------------------------------------------------------------------------------------
def le_jsonl(caminho: str | Path) -> list[dict]:
    with open(caminho, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def edicao_do_link(link: str) -> int | None:
    m = _EDICAO.search(link or "")
    return int(m.group(1)) if m else None


def janela(guardadas: list[dict], hoje: dt.date, folga_dias: int = FOLGA_DIAS, lido_ate: str = "", desde_a_falta: str = "") -> tuple[str, str]:
    """De (data da linha mais nova do TCE-MG, ou o dia da última rodada sem bloqueio quando é mais novo, menos a folga) até hoje, em
    dd/mm/aaaa, o formato da busca do diário. O dia da última rodada (lido_ate) evita que a janela cresça nas semanas sem decisão nova.
    desde_a_falta é o começo do período da primeira noite em que uma busca não veio, e a janela não começa depois dele até ela voltar."""
    datas = [x["data"] for x in guardadas if x.get("tribunal") == "TCE-MG" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", x.get("data", ""))]
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", lido_ate or ""):
        datas.append(lido_ate)
    desde = (dt.date.fromisoformat(max(datas)) - dt.timedelta(days=folga_dias)) if datas else hoje - dt.timedelta(days=30)
    if desde_a_falta:
        desde = min(desde, dt.date.fromisoformat(desde_a_falta))
    return desde.strftime("%d/%m/%Y"), hoje.strftime("%d/%m/%Y")


def compara(novas: list[dict], guardadas: list[dict], comparar_campos: bool = True) -> dict:
    """Separa as linhas novas, as mudadas, as republicações e as iguais, contra as guardadas. Sem comparar_campos (as guardadas vêm só com
    a chave, como na operação decisoes.chaves), a linha cuja chave já está guardada conta como igual e nunca como mudada."""
    por_chave = {(x["tribunal"], x["numero"], x["chave"]): x for x in guardadas}
    por_decisao = {(x["tribunal"], x["numero"], x.get("decisao", "")): x["chave"] for x in guardadas}
    saida: dict = {"novas": [], "mudadas": [], "republicadas": [], "iguais": 0}
    for x in novas:
        k = (x["tribunal"], x["numero"], x["chave"])
        if k in por_chave:
            antiga = por_chave[k]
            campos = [c for c in _CAMPOS_COMPARADOS if antiga.get(c) != x.get(c)] if comparar_campos else []
            if campos:
                saida["mudadas"].append({**x, "_campos_mudados": campos})
            else:
                saida["iguais"] += 1
        elif (x["tribunal"], x["numero"], x.get("decisao", "")) in por_decisao:
            saida["republicadas"].append({"numero": x["numero"], "chave": x["chave"],
                                          "chave_guardada": por_decisao[(x["tribunal"], x["numero"], x.get("decisao", ""))]})
        else:
            saida["novas"].append(x)
    return saida


def para_gravar(linhas: list[dict]) -> list[dict]:
    """Só os campos que a gravação aceita (contato.decisoes_no_banco.CAMPOS_DO_ARQUIVO), na ordem dela."""
    return [{c: x[c] for c in CAMPOS_DO_ARQUIVO} for x in linhas]


# ---------------------------------------------------------------------------------------------------------------------------------
# TCE-MG
# ---------------------------------------------------------------------------------------------------------------------------------
def item_da_busca(termo: str) -> str:
    """O nome de uma das quatro buscas entre os recusados do diário. As edições usam o número delas."""
    return f"busca {termo}"


def edicoes_da_janela(cliente: doc.Cliente, inicio: str, fim: str, recusas: recusas_no_banco.Fila | None = None) -> tuple[dict[int, str], dict]:
    """Edição -> data (dd/mm/aaaa) das quatro buscas da carga, com a escolha de seções de cada uma. A primeira recusa de uma busca para. Na segunda,
    noutra noite, as outras são feitas sem ela (26/12/2026, carga_mapa/recusa_do_portal.py), e buscas_que_faltaram diz qual não veio. Sem recusas,
    a primeira recusa para."""
    achadas: dict[int, str] = {}
    contagem: dict = {"por_termo": {}, "bloqueio": None, "buscas_que_faltaram": []}
    buscas = [(t, SECOES_DE_CONTAGEM) for t in TERMOS_DE_CONTAGEM] + [(t, SECOES_DO_RESTO_DE_MINAS) for t in TERMOS_DO_RESTO_DE_MINAS]
    recusas = recusas or recusas_no_banco.Fila()
    for termo, secoes in recusas.na_ordem(buscas, lambda b: item_da_busca(b[0])):
        registros = 0
        try:
            for _pagina, _total, _paginas, regs in cliente.busca(termo, inicio, fim):
                for r in regs:
                    registros += 1
                    if r["secao"].startswith(secoes):
                        achadas[r["edicao"]] = r["data"]
        except doc.Bloqueio as e:
            if recusas.recusou(item_da_busca(termo), str(e), e.do_robo):
                continue
            contagem["bloqueio"] = str(e)
            break
        recusas.entregou(item_da_busca(termo))
        contagem["por_termo"][termo] = registros
    contagem["buscas_que_faltaram"] = [t for t, _ in buscas if t not in contagem["por_termo"]]
    return achadas, contagem


def texto_do_pdf(caminho: Path, na_ordem_do_pdf: bool = False) -> str:
    """O texto do PDF pelo pdftotext. Com na_ordem_do_pdf, a leitura -raw, que so serve para completar a ementa cortada na virada de coluna."""
    exe = shutil.which("pdftotext")
    if not exe:
        raise SemExtrator("o pdftotext não existe nesta máquina")
    opcoes = ["-raw"] if na_ordem_do_pdf else []
    return subprocess.run([exe, *opcoes, str(caminho), "-"], capture_output=True, text=True, check=True).stdout


def textos_das_edicoes(cliente: doc.Cliente, edicoes: list[int], pasta: Path, limite_s: float = LIMITE_S,
                       recusas: recusas_no_banco.Fila | None = None) -> dict:
    """Baixa o PDF de cada edição que falta (contato.decisoes_doc_tce_mg.baixa_edicoes) e grava o N.txt ao lado, pelo pdftotext, com o
    N.raw (o mesmo PDF na ordem em que foi escrito, para contato.decisoes_tribunais.completa_ementas). O N.raw nasce antes do N.txt."""
    if not shutil.which("pdftotext"):
        raise SemExtrator("o pdftotext não existe nesta máquina")
    pdfs = pasta / "pdf"
    txts = pasta / "txt"
    txts.mkdir(parents=True, exist_ok=True)
    baixa = doc.baixa_edicoes(cliente, sorted(edicoes), str(pdfs), limite_s, recusas)
    convertidas = 0
    for e in edicoes:
        pdf, txt = pdfs / f"{e}.pdf", txts / f"{e}.txt"
        if pdf.exists() and not txt.exists():
            txt.with_suffix(".raw").write_text(texto_do_pdf(pdf, na_ordem_do_pdf=True), encoding="utf-8")
            parte = txt.with_name(txt.name + ".parte")
            parte.write_text(texto_do_pdf(pdf), encoding="utf-8")
            os.replace(parte, txt)
            convertidas += 1
    return {**baixa, "convertidas": convertidas}


def processo_da_linha(linha: dict) -> str:
    """O número do processo, o último número de 6 ou 7 dígitos do campo numero ("Denúncia 1164216" -> "1164216")."""
    achados = _PROCESSO.findall(linha.get("numero", ""))
    return achados[-1] if achados else ""


def e_item_de_ata(linha: dict) -> bool:
    """Linha que veio de item de ata sem ementa (contato.decisoes_tribunais.linha_da_ata): o resultado sempre diz "sem ementa"."""
    return "sem ementa" in linha.get("resultado", "")


def processos_conhecidos(guardadas: list[dict], leituras: list[dict], pasta_trabalho: Path) -> set[str]:
    """Os processos que já tiveram decisão com ementa antes da janela: os das linhas guardadas que não são de ata, os das leituras de
    modelo (a leitura só existe para decisão com ementa) e os que as rodadas anteriores gravaram em processos_com_ementa.json."""
    saida = {processo_da_linha(x) for x in guardadas if x.get("tribunal") == "TCE-MG" and not e_item_de_ata(x)}
    saida |= {str(x["processo"]) for x in leituras if x.get("processo")}
    estado = pasta_trabalho / ARQUIVO_DOS_PROCESSOS
    if estado.exists():
        saida |= set(json.loads(estado.read_text(encoding="utf-8")))
    saida.discard("")
    return saida


def processos_com_ementa_da_pasta(pasta_txt: Path, datas: dict[int, str]) -> set[str]:
    """Os processos com decisão de ementa nas edições da pasta, pelo mesmo separador da carga (contato.decisoes_tribunais)."""
    saida: set[str] = set()
    for p in sorted(pasta_txt.glob("*.txt")):
        if p.stem.isdigit():
            texto = p.read_text(encoding="utf-8", errors="replace")
            saida |= {d["processo"] for d in dtr.decisoes_da_edicao(texto, int(p.stem), dtr._data_iso(datas.get(int(p.stem), "")))}
    return saida


def separa_atas_de_processo_conhecido(linhas: list[dict], conhecidos: set[str]) -> tuple[list[dict], list[dict]]:
    """A carga do item 0.1.8 descarta o item de ata quando o mesmo processo tem decisão com ementa em qualquer edição lida
    (contato.decisoes_tribunais.corrida). Na janela curta a edição da ementa pode ter ficado para trás, então a mesma regra é aplicada
    com os processos conhecidos de antes. Devolve (linhas que seguem, itens de ata descartados)."""
    seguem, descartados = [], []
    for x in linhas:
        (descartados if e_item_de_ata(x) and processo_da_linha(x) in conhecidos else seguem).append(x)
    return seguem, descartados


def leituras_das_edicoes(leituras: list[dict], edicoes: set[int]) -> list[dict]:
    """Só as leituras de modelo das edições lidas agora: a que aponta outra edição faria a corrida parar (achei 0 decisões)."""
    return [x for x in leituras if int(x["edicao"]) in edicoes]


def linhas_da_pasta(pasta_txt: Path, datas: dict[int, str], leituras: list[dict]) -> tuple[list[dict], dict]:
    """As linhas das edições da pasta, pelo mesmo código da carga, só com as leituras dessas edições."""
    edicoes = {int(p.stem) for p in pasta_txt.glob("*.txt") if p.stem.isdigit()}
    r = dtr.corrida(str(pasta_txt), datas, leituras_das_edicoes(leituras, edicoes))
    return r["linhas"], {k: v for k, v in r.items() if k != "linhas"}


def atualiza_tce_mg(cliente: doc.Cliente, guardadas: list[dict], leituras: list[dict], trabalho: str | Path, hoje: dt.date,
                    folga_dias: int = FOLGA_DIAS, limite_s: float = LIMITE_S, so_novas: bool = False, lido_ate: str = "",
                    que_faltaram: dict[int, str] | None = None, recusas: recusas_no_banco.Fila | None = None, desde_a_falta: str = "") -> dict:
    """A rodada do TCE-MG: janela, buscas, edições, texto, separação e comparação. Devolve o relatório com as linhas a gravar. Com
    so_novas (a rodada da noite), só a linha cuja chave não está guardada vai para a gravação: nada já guardado é regravado. que_faltaram
    (edição -> data) são as edições que noites anteriores não conseguiram ler: elas são pedidas de novo mesmo fora da janela, e sem_leitura,
    no relatório, traz as que continuam faltando. recusas tem a marca de cada busca e de cada edição que o diário recusou, e desde_a_falta segura o começo da
    janela enquanto uma busca não volta."""
    trabalho = Path(trabalho)
    inicio, fim = janela(guardadas, hoje, folga_dias, lido_ate, desde_a_falta)
    edicoes, busca = edicoes_da_janela(cliente, inicio, fim, recusas)
    rel: dict = {"janela": [inicio, fim], "busca": busca, "edicoes_achadas": len(edicoes), "bloqueio": busca["bloqueio"]}
    if busca["bloqueio"]:
        return {**rel, "a_gravar": []}
    edicoes = {**(que_faltaram or {}), **edicoes}
    textos = textos_das_edicoes(cliente, list(edicoes), trabalho, limite_s, recusas)
    rel["textos"] = textos
    rel["sem_leitura"] = {e: data for e, data in sorted(edicoes.items()) if not (trabalho / "txt" / f"{e}.txt").exists()}
    if textos.get("bloqueio"):
        rel["bloqueio"] = textos["bloqueio"]
    conhecidos = processos_conhecidos(guardadas, leituras, trabalho)
    linhas, corrida = linhas_da_pasta(trabalho / "txt", edicoes, leituras)
    linhas, atas_descartadas = separa_atas_de_processo_conhecido(linhas, conhecidos)
    novos_processos = processos_com_ementa_da_pasta(trabalho / "txt", edicoes)
    (trabalho / ARQUIVO_DOS_PROCESSOS).write_text(json.dumps(sorted(conhecidos | novos_processos)) + "\n", encoding="utf-8")
    comp = compara(linhas, guardadas, comparar_campos=not so_novas)
    rel.update(corrida=corrida, linhas_da_janela=len(linhas),
               atas_de_processo_com_ementa_anterior=[processo_da_linha(x) for x in atas_descartadas],
               novas=len(comp["novas"]), mudadas=len(comp["mudadas"]),
               republicadas=len(comp["republicadas"]), iguais=comp["iguais"],
               novas_por_grupo=_conta(comp["novas"], "grupo"), novas_de_contagem=sum(1 for x in comp["novas"] if x["de_contagem"]),
               mudadas_campos=sorted({c for x in comp["mudadas"] for c in x["_campos_mudados"]}),
               a_gravar=para_gravar(comp["novas"] + comp["mudadas"]))
    if so_novas:
        rel["novas_inteiras"] = comp["novas"]   # com natureza e ementa, para o classificador das decisões antes da gravação
    return rel


def _conta(linhas: list[dict], campo: str) -> dict:
    saida: dict = {}
    for x in linhas:
        saida[x[campo]] = saida.get(x[campo], 0) + 1
    return dict(sorted(saida.items()))


# ---------------------------------------------------------------------------------------------------------------------------------
# TCU
# ---------------------------------------------------------------------------------------------------------------------------------
def baixa_csv_se_mudou(estado: dict, abre=None, url: str = decisoes_tcu.LINK_DO_CSV, timeout: int = 120) -> tuple[str | None, dict]:
    """O CSV do informativo só quando mudou desde a última cópia (ETag e Last-Modified). Devolve (texto ou None, estado novo)."""
    abre = abre or urllib.request.build_opener().open
    cabecalhos = {"User-Agent": doc.CLIENTE}
    if estado.get("etag"):
        cabecalhos["If-None-Match"] = estado["etag"]
    if estado.get("last_modified"):
        cabecalhos["If-Modified-Since"] = estado["last_modified"]
    try:
        with abre(urllib.request.Request(url, headers=cabecalhos), timeout=timeout) as r:
            bruto = r.read()
            novo = {"etag": r.headers.get("ETag") or "", "last_modified": r.headers.get("Last-Modified") or ""}
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return None, dict(estado)
        if e.code in (401, 403, 429):
            raise doc.Bloqueio(f"HTTP {e.code} em {url}") from e
        raise
    return bruto.decode("utf-8-sig", "replace"), novo


def linha_sem_leitura(item: dict) -> dict:
    """A linha de um item do informativo que ninguém leu: o formato de contato.decisoes_tcu.linha_do_item, com o grupo a_ler e a causa em
    branco, pronta para o classificador das decisões (contato/classificador_das_decisoes.py)."""
    linha = decisoes_tcu.linha_do_item(item, {"grupo": "sem_causa_escrita"})
    return {**linha, "grupo": "a_ler", "resultado": linha["resultado"], "causa": "", "causa_id": "", "causas": [], "documento": "",
            "como_causa": ""}


def atualiza_tcu(texto_csv: str, guardadas: list[dict], leituras: dict[str, dict], ano_minimo: int = 2024, so_novas: bool = False) -> dict:
    """Os itens do informativo contra o que está guardado: novos com leitura viram linha, novos sem leitura vão para a_ler. Com so_novas
    (a rodada da noite), o item novo sem leitura também vira linha (grupo a_ler, para o classificador), e nada já guardado é regravado."""
    itens = decisoes_tcu.le_itens(texto_csv, ano_minimo)
    linhas, sem_leitura = decisoes_tcu.monta_linhas(itens, leituras)
    guardadas_chaves = {x["chave"] for x in guardadas if x.get("tribunal") == "TCU"}
    a_ler = [k for k in sem_leitura if k not in guardadas_chaves]
    if so_novas:
        linhas += [linha_sem_leitura(i) for i in itens if i["key"] in set(a_ler)]
    comp = compara(linhas, [x for x in guardadas if x.get("tribunal") == "TCU"], comparar_campos=not so_novas)
    rel = {"itens": len(itens), "linhas": len(linhas), "novas": len(comp["novas"]), "mudadas": len(comp["mudadas"]),
           "iguais": comp["iguais"], "a_ler": a_ler, "a_gravar": para_gravar(comp["novas"] + comp["mudadas"])}
    if so_novas:
        rel["novas_inteiras"] = comp["novas"]
    return rel


# ---------------------------------------------------------------------------------------------------------------------------------
# Linha de comando (o disparo à mão)
# ---------------------------------------------------------------------------------------------------------------------------------
def _grava_jsonl(caminho: str, linhas: list[dict]) -> None:
    parte = caminho + ".parte"
    with open(parte, "w", encoding="utf-8") as f:
        for x in linhas:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    os.replace(parte, caminho)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="decisoes_atualizacao", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tce-mg")
    t.add_argument("--guardadas", required=True)
    t.add_argument("--leituras", required=True)
    t.add_argument("--trabalho", required=True)
    t.add_argument("--hoje", default="")
    t.add_argument("--folga", type=int, default=FOLGA_DIAS)
    t.add_argument("--saida", required=True)
    t.add_argument("--relatorio", default="")
    u = sub.add_parser("tcu")
    u.add_argument("--guardadas", required=True)
    u.add_argument("--leituras", required=True)
    u.add_argument("--estado", required=True)
    u.add_argument("--saida", required=True)
    u.add_argument("--relatorio", default="")
    a = ap.parse_args(argv)
    if a.cmd == "tce-mg":
        hoje = dt.date.fromisoformat(a.hoje) if a.hoje else dt.date.today()
        rel = atualiza_tce_mg(doc.Cliente(), le_jsonl(a.guardadas), le_jsonl(a.leituras), a.trabalho, hoje, a.folga)
    else:
        estado = json.loads(Path(a.estado).read_text(encoding="utf-8")) if os.path.exists(a.estado) else {}
        texto, novo = baixa_csv_se_mudou(estado)
        if texto is None:
            rel = {"csv": "sem mudança desde a última cópia", "novas": 0, "mudadas": 0, "a_ler": [], "a_gravar": []}
        else:
            leituras = {x["key"]: x for x in le_jsonl(a.leituras)}
            rel = {"csv": "mudou ou primeira cópia", **atualiza_tcu(texto, le_jsonl(a.guardadas), leituras)}
        Path(a.estado).write_text(json.dumps(novo, ensure_ascii=False) + "\n", encoding="utf-8")
    _grava_jsonl(a.saida, rel["a_gravar"])
    resumo = {k: v for k, v in rel.items() if k != "a_gravar"}
    resumo["a_gravar"] = len(rel["a_gravar"])
    texto_rel = json.dumps(resumo, ensure_ascii=False, indent=1)
    if a.relatorio:
        Path(a.relatorio).write_text(texto_rel + "\n", encoding="utf-8")
    print(texto_rel)
    return 1 if rel.get("bloqueio") else 0


if __name__ == "__main__":
    sys.exit(main())
