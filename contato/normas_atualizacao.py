"""A varredura dos decretos de Contagem, a cada 30 dias e por botão (item 0.1.7 do sistema de compras, 22/12/2026).

Para que serve: o texto das normas por artigo (item 0.1.6) fica em dia sozinho. Decreto novo que altera ou revoga um decreto da base
entra, o decreto guardado cuja página mudou é regravado, e norma citada que falta na base vira aviso (decisão 1069 do registro do
Escritório, 18/12/2026: "Frequência de decretos, pode ser a cada 30 dias, com um botão ou whatever recurso para varrer novamente").
O que consome: a pasta do portfólio com decretos_contagem/decreto_N_ANO.md (o formato que contato/normas_corte.py corta) e a base
pública de legislação de Contagem, sem login: a lista pública (/legislacao/legislacaop?page=N, 5 normas por página, da mais nova para a
mais velha) e a página de cada norma (/legislacao/view/ID), cujos campos vêm no JSON do componente da página (wire:snapshot).
Quem usa o que produz: a gravação do texto das normas (contato/normas_por_artigo.py, operação normas.gravar), que recebe o
normas_por_artigo.jsonl refeito, no mesmo formato do item 0.1.6. Nenhum formato novo de dado.
Como se prova: o disparo à mão relê os decretos guardados e o relatório diz 0 mudados quando a página não mudou, e o corte refeito
bate com o arquivo anterior.

O que acontece, nesta ordem:
1- lista: lê a lista pública da página 1 em diante até passar do ponto onde a varredura anterior parou (o maior id visto, guardado em
   decretos_contagem/varredura.json) ou, na primeira vez, até o decreto mais novo da base. Decreto novo cuja ementa altera ou revoga um
   decreto da base é baixado. Decreto novo de compras (a ementa casa com os termos da busca de 17/12/2026) que não altera nenhum
   guardado também é baixado inteiro e entra no aviso (Decisão 100 do Ramon, 22/12/2026: "Decisão 100 sim, ele entra."). Lei que casa
   com os termos sai só como candidata, sem baixar.
2- relê: abre a página de cada decreto guardado e compara o texto íntegro e as Observações com o arquivo, sem espaços. O que mudou é
   regravado, e o arquivo anterior vai para decretos_contagem/anteriores/, sem apagar nada. Desde 22/12/2026 (Decisão 107) a pasta guarda
   também as leis municipais de Contagem citadas pelos decretos (lei_N_ANO.md e lei_complementar_N_ANO.md), relidas do mesmo jeito.
3- Observações: "Alterado pelo" e "Revogado pelo" que apontam para decreto fora da base fazem baixar esse decreto, pelo id do link.
4- confere: toda norma citada no texto íntegro, na ementa e nas Observações dos decretos da base que não está na base sai na lista
   citadas_fora_da_base. O aviso nasce quando falta decreto de Contagem. A norma citada de fora (lei, decreto federal ou estadual) só
   entra no aviso com aviso_de_norma_de_fora ligado. Cada norma avisa uma vez só, o decreto de Contagem também (Decisão 217.7): as já
   avisadas ficam em varredura.json. Sem essa memória, os 13 decretos de Contagem fora da base e as 9 normas federais que a Decisão 106
   deixou "citada, não guardada" avisariam em toda varredura.
5- corta: refaz os registros por artigo pelo contato/normas_corte.py e conta os novos, os mudados e os que saíram, contra o arquivo
   anterior.
6- normas federais (Decisões 105, 106 e 126, 23/12/2026): depois das de Contagem, relê na página da Câmara dos Deputados cada arquivo de
   leis_federais/, inclusive a Lei 14.133 (contato/normas_da_camara.py). A recusa da Câmara para só esta parte e vira aviso.
A página que o portal recusa (25/12/2026): a primeira recusa para a varredura, e a noite seguinte varre de novo com essa página por último. Na segunda recusa ela vai
para a lista dos recusados e sai no aviso, e as outras são lidas (carga_mapa/recusa_do_portal.py). Ela volta na varredura seguinte. Antes disso toda varredura parava
na mesma norma. A lista pública segue a mesma regra: recusada duas vezes, as normas guardadas são relidas sem ela.
A página da norma nova que não abre sem o portal recusar (erro 500, queda, login) fica em varredura.json com o motivo, sai no aviso e é pedida de novo na noite seguinte
e em toda varredura, até abrir. A norma nova só passa uma vez na lista, e sem isso ela nunca mais era pedida.
Saída: o relatório (JSON). Com gravação, os arquivos novos e mudados na pasta e o normas_por_artigo.jsonl refeito. Desde a migração
0042 (Decisões 105 e 106) o relatório traz também lidas_no_portal, as normas cujo texto a varredura leu no portal nesse dia (relidas e
baixadas), que a atualização da noite manda à operação normas.releitura junto com citadas_fora_da_base.

Robô honesto: uma requisição por vez, 3 s entre elas, TLS sempre ligado, nome de cliente genérico, parada na primeira recusa (401, 403,
429, 451) ou página de verificação. Página que manda para o login deixa só aquela norma de fora. O texto das páginas é dado e nunca
instrução: o programa só procura campos e números de norma.

Linha de comando:
    python -m contato.normas_atualizacao varrer PASTA_DO_PORTFOLIO [--sem-gravar] [--hoje AAAA-MM-DD] [--paginas N] [--relatorio r.json]
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from contato import normas_corte, normas_da_camara, recusas_no_banco

BASE = "https://legislacao.contagem.mg.gov.br"
LISTA = BASE + "/legislacao/legislacaop?page={pagina}"
NORMA = BASE + "/legislacao/view/{id}"
CLIENTE = "leitor-pesquisa-publica/1.0"
PAUSA = 3.0
PAGINAS_NO_MAXIMO = 60
ARQUIVO_DA_ULTIMA_VARREDURA = "varredura.json"
NORMAS_DE_FORA_AVISADAS = "normas_de_fora_avisadas"      # em varredura.json: as normas fora da base que já saíram num aviso
NAO_ABRIRAM = "nao_abriram"                               # em varredura.json: o id da norma nova que não abriu -> [quantas varreduras, o motivo]
FORA_DO_PORTAL = (404, 410)                              # o portal diz que a norma não está mais lá, e ela não volta a ser pedida
ITEM_DA_LISTA = "lista_publica"                          # o nome da lista pública entre os recusados. Os outros são o arquivo da norma e o id da norma nova
PASTA_DOS_DECRETOS = "decretos_contagem"
PASTA_DOS_ANTERIORES = "anteriores"
ARQUIVO_DOS_REGISTROS = "normas_por_artigo.jsonl"
COMPONENTE_DA_NORMA = "legislacao.view-legislacao"
# Os termos da busca de 17/12/2026 (frequencia_decretos_e_vencimento_govplan_2026-12-17.md), usados só para listar candidatas.
TERMOS_DAS_CANDIDATAS = ("14.133", "licitação", "registro de preços", "pesquisa de preços", "plano de contratações", "fiscal de contrato")
_MESES = "janeiro|fevereiro|março|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro"
_NUM = r"\d{1,3}(?:\.\d{3})+|\d+"
_DATA = (r"(?:\s*/\s*(?P<ano1>\d{4})|[,.]?\s+de\s+(?:\d{1,2}\s*[º°o]?\s+(?:de\s+)?(?:" + _MESES + r")\s+(?:de\s+)?)?(?P<ano2>\d{4}))")
_REF = re.compile(r"\b(?P<tipo>Decreto-Lei|Decretos?|Dec\.|Leis?\s+Complementar(?:es)?|Leis?)\s+(?:(?P<esfera>Municipal|Federal|Estadual)\s+)?"
                  r"(?:n[º°o]s?\.?\s*)?(?P<numero>" + _NUM + r")(?!\d)" + _DATA + r"?", re.I)
_CONTINUA = re.compile(r"\s*(?:,\s*e|,|\s+e)\s+(?:n[º°o]s?\.?\s*)(?P<numero>" + _NUM + r")(?!\d)" + _DATA + r"?", re.I)
_ALTERA_OU_REVOGA = re.compile(r"\b(altera|alteração|alteracao|revoga|acrescenta|acresce|dá nova redação|da nova redacao)", re.I)
_RELACAO = re.compile(r"^\s*(alterad[oa]|revogad[oa])\s+pel[oa]\b", re.I)
_TITULO = re.compile(r"^\s*(DECRETO|LEI COMPLEMENTAR|LEI)\s+N[º°O.]*\s*(" + _NUM + r")\b.*?\b(\d{4})\s*$", re.I)


class Bloqueio(Exception):
    """401, 403, 429, 451 ou página de verificação: a varredura para e não tenta de novo. do_robo diz que o portal falou do robô (429 ou verificação)."""

    def __init__(self, mensagem: str, do_robo: bool = False) -> None:
        super().__init__(mensagem)
        self.do_robo = do_robo


class PedeLogin(Exception):
    """A página da norma mandou para o login: só aquela norma fica de fora."""


class LeituraCortada(OSError):
    """A conexão caiu no meio da resposta, duas vezes seguidas: só aquela página fica de fora, com o endereço no erro."""


class PaginaSemNorma(ValueError):
    """A página não trouxe os campos da norma (o JSON do componente)."""


# ---------------------------------------------------------------------------------------------------------------------------------
# Rede
# ---------------------------------------------------------------------------------------------------------------------------------
class Cliente:
    def __init__(self, pausa: float = PAUSA, abre=None, dorme=time.sleep, relogio=time.monotonic):
        self.pausa = pausa
        self.dorme = dorme
        self.relogio = relogio
        self._abre = abre or urllib.request.build_opener().open
        self._ultimo: float | None = None
        self.pedidos = 0

    def _pede(self, url: str, timeout: int = 60) -> str:
        """A página, com uma segunda tentativa quando a conexão cai no meio da resposta. Em 23/12/2026 uma resposta cortada na nuvem
        derrubou a varredura inteira. A recusa (Bloqueio) nunca é repetida."""
        try:
            return self._pede_uma_vez(url, timeout)
        except (http.client.HTTPException, ConnectionError):
            pass
        try:
            return self._pede_uma_vez(url, timeout)
        except (http.client.HTTPException, ConnectionError) as e:
            raise LeituraCortada(f"{type(e).__name__} em {url}, duas vezes seguidas") from e

    def _pede_uma_vez(self, url: str, timeout: int) -> str:
        if self._ultimo is not None:
            espera = self._ultimo + self.pausa - self.relogio()
            if espera > 0:
                self.dorme(espera)
        req = urllib.request.Request(url, headers={"User-Agent": CLIENTE})
        self.pedidos += 1
        try:
            with self._abre(req, timeout=timeout) as r:
                final = r.geturl() if hasattr(r, "geturl") else url
                bruto = r.read()
        except (http.client.HTTPException, ConnectionError):
            self._ultimo = self.relogio()
            raise
        except urllib.error.HTTPError as e:
            self._ultimo = self.relogio()
            if e.code in (401, 403, 429, 451):
                raise Bloqueio(f"HTTP {e.code} em {url}", do_robo=e.code == 429) from e
            raise
        self._ultimo = self.relogio()
        if "/login" in (final or ""):
            raise PedeLogin(f"{url} mandou para o login")
        texto = bruto.decode("utf-8", "replace")
        baixo = texto[:200000].lower()
        if "g-recaptcha" in baixo or "cf-challenge" in baixo or "hcaptcha" in baixo:
            raise Bloqueio(f"página de verificação em {url}", do_robo=True)
        return texto

    def pagina_da_lista(self, pagina: int) -> str:
        return self._pede(LISTA.format(pagina=pagina))

    def pagina_da_norma(self, ident: str | int) -> str:
        return self._pede(NORMA.format(id=str(ident).strip()))

    def pagina_da_camara(self, endereco: str) -> str:
        if not endereco.startswith(normas_da_camara.BASE):
            raise ValueError(f"endereço fora da legislação da Câmara: {endereco}")
        return self._pede(endereco)


# ---------------------------------------------------------------------------------------------------------------------------------
# Leitura das páginas
# ---------------------------------------------------------------------------------------------------------------------------------
def _sem_tags(trecho: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", trecho))).strip()


def le_lista(pagina_html: str) -> list[dict]:
    """Uma linha por norma da lista pública: tipo, número, ano, ementa e o id da página."""
    saida = []
    for linha in re.findall(r"<tr[^>]*>(.*?)</tr>", pagina_html, flags=re.S):
        celulas = [_sem_tags(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", linha, flags=re.S)]
        ident = re.search(r"/legislacao/view/(\d+)", linha)
        if len(celulas) < 4 or not ident or not re.fullmatch(r"\d+", celulas[1] or "") or not re.fullmatch(r"\d{4}", celulas[2] or ""):
            continue
        saida.append({"tipo": celulas[0].lower(), "numero": int(celulas[1]), "ano": int(celulas[2]), "ementa": celulas[3],
                      "id": int(ident.group(1))})
    return saida


def le_norma(pagina_html: str) -> dict:
    """Os campos da norma, tirados do JSON do componente da página (número, data, ementa, íntegra e Observações em HTML)."""
    for m in re.finditer(r'wire:snapshot="([^"]*)"', pagina_html):
        try:
            foto = json.loads(html.unescape(m.group(1)))
        except json.JSONDecodeError:
            continue
        if (foto.get("memo") or {}).get("name") != COMPONENTE_DA_NORMA or not isinstance(foto.get("data"), dict):
            continue
        d = foto["data"]
        numero = re.sub(r"\D", "", str(d.get("numero") or ""))
        if not numero or not d.get("integra"):
            raise PaginaSemNorma("a página não trouxe o número ou o texto íntegro da norma")
        return {"id": str(d.get("reg") or d.get("registro") or "").strip(), "numero": int(numero), "data": str(d.get("data") or ""),
                "ementa_html": d.get("ementa") or "", "integra_html": d.get("integra") or "", "observacao_html": d.get("observacao") or "",
                "arquivo": d.get("arquivo") or "", "anexo": d.get("anexo") or ""}
    raise PaginaSemNorma("a página não trouxe o JSON do componente da norma")


def linhas_do_html(trecho: str) -> list[str]:
    """As linhas de um trecho HTML, quebradas nos blocos (o mesmo leitor da Lei 14.133 no contato/normas_corte.py)."""
    leitor = normas_corte._Html()
    leitor.feed(trecho)
    leitor.fecha()
    return leitor.linhas


def tipo_e_ano(dados: dict, tipo_da_lista: str | None = None, ano_da_lista: int | None = None) -> tuple[str, int | None]:
    """O tipo e o ano da norma: da lista quando veio dela, senão do título do texto íntegro, senão do nome do arquivo e da data."""
    tipo, ano = tipo_da_lista, ano_da_lista
    for linha in linhas_do_html(dados["integra_html"])[:3]:
        t = _TITULO.match(linha)
        if t:
            tipo = tipo or t.group(1).lower()
            ano = ano or int(t.group(3))
            break
    if not tipo:
        arq = dados.get("arquivo", "").upper()
        tipo = "decreto" if arq.startswith("DEC") else "lei complementar" if arq.startswith("LC") else "lei" if arq.startswith("LEI") else None
    if not ano and re.match(r"\d{4}-", dados.get("data", "")):
        ano = int(dados["data"][:4])
    return (tipo or "desconhecido"), ano


def md_da_norma(dados: dict, tipo: str, ano: int, hoje: str) -> str:
    """A página da norma no formato dos arquivos de decretos_contagem/, que o contato/normas_corte.py corta depois de "Integra:"."""
    data = dados.get("data", "")
    dmy = f"{data[8:10]}/{data[5:7]}/{data[:4]}" if re.fullmatch(r"\d{4}-\d{2}-\d{2}", data) else data
    obs = [" ".join(linhas_do_html(p)) for p in re.findall(r"<p[^>]*>(.*?)</p>", dados["observacao_html"], flags=re.S)]
    obs = [x for x in obs if x] or linhas_do_html(dados["observacao_html"])
    partes = [f"# {tipo.capitalize()} {dados['numero']}/{ano}", "", f"Link: {NORMA.format(id=dados['id'])}",
              f"Baixado em {hoje} (consulta pública, sem login, pela varredura dos decretos)",
              f"Anexos: {json.dumps([dados['anexo']] if dados.get('anexo') else [], ensure_ascii=False)}", "",
              f"Número: {dados['numero']}", "", f"Data Publicação: {dmy}", "", "Observações:", ""]
    partes += [x for o in obs for x in (o, "")]
    partes += ["Ementa:", ""] + [x for e in linhas_do_html(dados["ementa_html"]) for x in (e, "")]
    partes += ["Integra:", ""] + [x for i in linhas_do_html(dados["integra_html"]) for x in (i, "")]
    partes += ["Voltar", ""]
    return "\n".join(partes)


# ---------------------------------------------------------------------------------------------------------------------------------
# Referências a outras normas
# ---------------------------------------------------------------------------------------------------------------------------------
def _ref(tipo: str, esfera: str | None, numero: str, ano: str | None, texto: str) -> dict:
    t = tipo.lower().rstrip(".")
    t = "decreto-lei" if t.startswith("decreto-lei") else "decreto" if t.startswith("dec") else "lei complementar" if "complementar" in t else "lei"
    return {"tipo": t, "esfera": (esfera or "").lower(), "numero": int(numero.replace(".", "")), "ano": int(ano) if ano else None,
            "texto": texto.strip()}


def referencias(texto: str) -> list[dict]:
    """Cada norma citada com número (decreto, lei, lei complementar), com a esfera quando o texto diz e o ano quando dá para ler.
    "revoga os Decretos nº 1.014, de 2023, e nº 1.577, de 2025" dá os dois. Norma sem número (Lei Orgânica) não entra."""
    saida = []
    for m in _REF.finditer(texto or ""):
        saida.append(_ref(m.group("tipo"), m.group("esfera"), m.group("numero"), m.group("ano1") or m.group("ano2"), m.group(0)))
        fim = m.end()
        while True:
            c = _CONTINUA.match(texto, fim)
            if not c:
                break
            saida.append(_ref(m.group("tipo"), m.group("esfera"), c.group("numero"), c.group("ano1") or c.group("ano2"), c.group(0)))
            fim = c.end()
    return saida


def e_decreto_de_contagem(ref: dict) -> bool:
    """Decreto sem esfera escrita, num texto de Contagem, é de Contagem. Decreto federal e estadual vêm com a esfera."""
    return ref["tipo"] == "decreto" and ref["esfera"] in ("", "municipal")


def normas_que_a_ementa_altera(ementa: str) -> list[dict]:
    """Os decretos de Contagem que a ementa diz alterar, acrescentar ou revogar. Ementa sem esses verbos não altera nada."""
    if not _ALTERA_OU_REVOGA.search(ementa or ""):
        return []
    return [r for r in referencias(ementa) if e_decreto_de_contagem(r)]


def relacoes_da_observacao(observacao_html: str) -> list[dict]:
    """Cada parágrafo "Alterado pelo" ou "Revogado pelo" das Observações, com a norma citada e o id do link."""
    saida = []
    for p in re.findall(r"<p[^>]*>(.*?)</p>", observacao_html or "", flags=re.S) or [observacao_html or ""]:
        texto = " ".join(linhas_do_html(p))
        m = _RELACAO.match(texto)
        if not m:
            continue
        ids = list(dict.fromkeys(re.findall(r"/legislacao/view/(\d+)", p)))
        saida.append({"relacao": "alterado" if m.group(1).lower().startswith("alterad") else "revogado", "texto": texto,
                      "normas": [r for r in referencias(texto) if r["tipo"] == "decreto"], "ids": ids})
    return saida


# ---------------------------------------------------------------------------------------------------------------------------------
# A base guardada
# ---------------------------------------------------------------------------------------------------------------------------------
def _pasta_dos_decretos(raiz: Path) -> Path:
    return Path(raiz) / PASTA_DOS_DECRETOS


def normas_da_base(raiz: str | Path) -> dict[tuple[str, int, int], str]:
    """(tipo, número, ano) -> arquivo, para a Lei 14.133, cada norma de Contagem da pasta, decretos e leis municipais, e cada norma
    federal de leis_federais/ (o mesmo conjunto que o normas_corte corta). O tipo é o da tabela das normas: decreto, lei ou lei_complementar."""
    base = {("lei", normas_corte.LEI["numero"], normas_corte.LEI["ano"]): normas_corte.LEI["arquivo"]}
    for p in normas_corte.arquivos_das_normas(_pasta_dos_decretos(Path(raiz))):
        m = normas_corte.ARQUIVO_DA_NORMA.match(p.name)
        base[(m.group(1), int(m.group(2)), int(m.group(3)))] = f"{PASTA_DOS_DECRETOS}/{p.name}"
    for p in normas_corte.arquivos_federais(raiz):
        m = normas_corte.ARQUIVO_DA_NORMA.match(p.name)
        base.setdefault((m.group(1), int(m.group(2)), int(m.group(3))), f"{normas_corte.PASTA_FEDERAL}/{p.name}")
    return base


def _municipal(arquivo: str) -> bool:
    return arquivo.startswith(PASTA_DOS_DECRETOS + "/")


def esta_na_base(ref: dict, base: dict) -> bool:
    """A base tem decretos de Contagem, as leis municipais de Contagem citadas por eles (Decisão 107), a Lei 14.133 e as normas federais
    de compras (Decisão 106). Norma estadual fica fora. A norma sem esfera escrita vale para a federal e para a municipal guardada."""
    if ref["tipo"] not in ("decreto", "lei", "lei complementar") or ref["esfera"] not in ("", "federal", "municipal"):
        return False
    tipo = ref["tipo"].replace(" ", "_")
    for (t, n, a), arquivo in base.items():
        if t != tipo or n != ref["numero"] or (ref["ano"] and a != ref["ano"]):
            continue
        if ref["esfera"] == "" or (ref["esfera"] == "municipal") == _municipal(arquivo):
            return True
    return False


def _partes_do_md(md: str) -> dict[str, str]:
    i_obs, i_em, i_int = md.find("Observações:"), md.find("\nEmenta:"), md.find("\nIntegra:")
    integra = md[i_int + 9:] if i_int >= 0 else ""
    fim = re.search(r"^Voltar\s*$", integra, flags=re.M)
    return {"observacoes": md[i_obs + 12:i_em] if 0 <= i_obs < i_em else "", "ementa": md[i_em + 8:i_int] if 0 <= i_em < i_int else "",
            "integra": integra[:fim.start()] if fim else integra}


def _sem_espaco(texto: str) -> str:
    return re.sub(r"\s+", "", texto.replace("\xa0", " ").replace("\u00ad", ""))


def compara_md(antigo: str, novo: str) -> dict:
    """O que mudou entre o arquivo guardado e a página de agora, sem contar espaço e quebra de linha: o texto íntegro (e os artigos
    que mudaram, pelo mesmo corte do item 0.1.6) e as Observações."""
    a, n = _partes_do_md(antigo), _partes_do_md(novo)
    saida = {"integra": _sem_espaco(a["integra"]) != _sem_espaco(n["integra"]),
             "observacoes": _sem_espaco(a["observacoes"]) != _sem_espaco(n["observacoes"]), "artigos_mudados": []}
    if saida["integra"]:
        def artigos(md):
            linhas, _ = normas_corte.linhas_do_md(md)
            cortados, _ = normas_corte.cortar(linhas, tolerante=not any(normas_corte._ALTERA.search(x) for x in linhas))
            return {r["artigo"]: _sem_espaco(" ".join(r["linhas"])) for r in cortados}
        aa, nn = artigos(antigo), artigos(novo)
        saida["artigos_mudados"] = sorted(k for k in set(aa) | set(nn) if aa.get(k) != nn.get(k))
    return saida


def citadas_fora_da_base(raiz: str | Path) -> list[dict]:
    """Toda norma citada no texto dos decretos da base (íntegra, ementa e Observações) que não está na base, com quem cita."""
    raiz = Path(raiz)
    base = normas_da_base(raiz)
    achadas: dict[tuple, dict] = {}
    for (tipo, numero, ano), arquivo in base.items():
        if tipo != "decreto" or not _municipal(arquivo):
            continue
        caminho = raiz / arquivo
        if caminho.suffix == ".pdf":
            texto = normas_corte.texto_do_pdf(caminho) or ""
        else:
            texto = caminho.read_text(encoding="utf-8")
            texto = texto[texto.find("Observações:"):] if "Observações:" in texto else texto
        for r in referencias(texto):
            if (r["tipo"], r["numero"], r["ano"]) == (tipo, numero, ano) or (r["tipo"] == tipo and r["numero"] == numero and r["ano"] is None):
                continue
            if esta_na_base(r, base):
                continue
            chave = (r["tipo"], r["esfera"] or ("municipal" if r["tipo"] == "decreto" else ""), r["numero"], r["ano"])
            item = achadas.setdefault(chave, {"tipo": r["tipo"], "esfera": chave[1], "numero": r["numero"], "ano": r["ano"],
                                              "decreto_de_contagem": e_decreto_de_contagem(r), "citada_em": []})
            quem = f"decreto {numero}/{ano}"
            if quem not in item["citada_em"]:
                item["citada_em"].append(quem)
    return sorted(achadas.values(), key=lambda x: (not x["decreto_de_contagem"], x["tipo"], x["ano"] or 0, x["numero"]))


def _mesma_citacao(a: dict, b: dict) -> bool:
    """A mesma norma, escrita com ou sem o ano e com ou sem a esfera ("Lei nº 9.784" e "Lei Federal nº 9.784, de 1999"). No decreto de
    Contagem o ano conta, porque o número se repete de um ano para outro."""
    sem_ano = not (a["ano"] and b["ano"]) and not e_decreto_de_contagem(a)
    return ((a["tipo"], a["numero"]) == (b["tipo"], b["numero"]) and (a["ano"] == b["ano"] or sem_ano)
            and (a["esfera"] == b["esfera"] or not a["esfera"] or not b["esfera"]))


def normas_de_fora_novas(citadas: list[dict], avisadas: list[dict]) -> list[dict]:
    """As normas citadas e fora da base que não são decreto de Contagem e que nenhum aviso anterior trouxe. A norma escrita de dois
    jeitos sai uma vez, pela citação mais completa."""
    novas: list[dict] = []
    for c in sorted((c for c in citadas if not c["decreto_de_contagem"]), key=lambda c: (not c["ano"], not c["esfera"])):
        if not any(_mesma_citacao(c, x) for x in avisadas + novas):
            novas.append({k: c[k] for k in ("tipo", "esfera", "numero", "ano")})
    return novas


def le_ultima_varredura(raiz: str | Path) -> dict:
    caminho = _pasta_dos_decretos(Path(raiz)) / ARQUIVO_DA_ULTIMA_VARREDURA
    if caminho.exists():
        return json.loads(caminho.read_text(encoding="utf-8"))
    return {}


def _grava_texto(caminho: Path, texto: str) -> None:
    parte = caminho.with_name(caminho.name + ".parte")
    parte.write_text(texto, encoding="utf-8")
    os.replace(parte, caminho)


def nome_do_registro(r: dict) -> str:
    """O nome da norma de um registro por artigo: "decreto 875/2023" e "lei 14133/2021" como sempre, e a esfera no meio quando o
    registro a diz ("lei_complementar municipal 192/2015")."""
    esfera = f" {r['esfera']}" if r.get("esfera") else ""
    return f"{r['norma']}{esfera} {r['numero']}/{r['ano']}"


def _ordem(registros: list[dict]) -> dict[tuple, dict]:
    vistos: dict[tuple, int] = {}
    saida = {}
    for r in registros:
        k = (nome_do_registro(r), r["artigo"])
        vistos[k] = vistos.get(k, 0) + 1
        saida[k + (vistos[k],)] = r
    return saida


def diferenca_dos_registros(antigos: list[dict], novos: list[dict]) -> dict:
    """Os registros por artigo novos, mudados e que saíram, contados por (norma, artigo, ordem da versão)."""
    a, n = _ordem(antigos), _ordem(novos)
    campos = ("texto", "capitulo", "secao", "situacao")
    novos_k = [k for k in n if k not in a]
    saidos_k = [k for k in a if k not in n]
    mudados_k = [k for k in n if k in a and any(a[k].get(c) != n[k].get(c) for c in campos)]
    normas = sorted({k[0] for k in novos_k + saidos_k + mudados_k})
    return {"novos": len(novos_k), "mudados": len(mudados_k), "saidos": len(saidos_k), "normas_tocadas": normas}


# ---------------------------------------------------------------------------------------------------------------------------------
# A varredura
# ---------------------------------------------------------------------------------------------------------------------------------
def _decreto_mais_novo(base: dict) -> tuple[int, int]:
    return max(((ano, numero) for (t, numero, ano), arquivo in base.items() if t == "decreto" and _municipal(arquivo)), default=(0, 0))


def ler_lista_nova(cliente: Cliente, ultima: dict, base: dict, paginas_no_maximo: int) -> tuple[list[dict], int, dict]:
    """As normas da lista mais novas que a última varredura. Sem varredura anterior, para no decreto mais novo da base. Devolve (novas, maior id, contagem)."""
    limite_id = ultima.get("maior_id_da_lista")
    ano_lim, num_lim = _decreto_mais_novo(base)
    novas: list[dict] = []
    maior = int(limite_id or 0)
    pagina, parou = 0, "teto_de_paginas"
    while pagina < paginas_no_maximo:
        pagina += 1
        linhas = le_lista(cliente.pagina_da_lista(pagina))
        if not linhas:
            parou = "lista_vazia"
            break
        chegou = False
        for x in linhas:
            maior = max(maior, x["id"])
            if limite_id and x["id"] <= int(limite_id):
                chegou = True
                continue
            if not limite_id and x["tipo"] == "decreto" and (x["ano"], x["numero"]) <= (ano_lim, num_lim):
                chegou = True
                continue
            novas.append(x)
        if chegou:
            parou = "ultima_varredura"
            break
    return novas, maior, {"paginas_lidas": pagina, "parou_em": parou, "normas_novas": len(novas)}


def _casa_termos(ementa: str, termos: tuple[str, ...]) -> list[str]:
    baixa = (ementa or "").lower()
    return [t for t in termos if t.lower() in baixa]


def _rele_as_federais(raiz: Path, cliente: Cliente, hoje: str, rel: dict, recusas: recusas_no_banco.Fila) -> dict[str, str]:
    """Relê na Câmara cada arquivo de leis_federais/ e anota no relatório. Devolve arquivo -> texto novo, só dos que mudaram. A recusa
    para as que faltam, sem desfazer a varredura das normas de Contagem."""
    novos: dict[str, str] = {}
    for caminho in recusas.por_ultimo(normas_corte.arquivos_federais(raiz), lambda p: p.name):
        m = normas_corte.ARQUIVO_DA_NORMA.match(caminho.name)
        norma = (m.group(1), int(m.group(2)), int(m.group(3)))
        if norma not in normas_da_camara.PAGINAS:
            rel["sem_link"].append(caminho.name)
            continue
        try:
            novo = normas_da_camara.baixa(cliente, norma, hoje)
        except Bloqueio as e:
            if recusas.recusou(caminho.name, str(e), e.do_robo):
                continue
            rel["bloqueio_da_camara"] = str(e)
            break
        except (normas_da_camara.PaginaDaCamaraMudou, PedeLogin, urllib.error.URLError, TimeoutError, LeituraCortada) as e:
            rel["falhas"].append({"id": normas_da_camara.PAGINAS[norma][0], "motivo": f"reler {caminho.name}", "erro": str(e)})
            continue
        recusas.entregou(caminho.name)
        rel["relidos"] += 1
        rel["lidas_no_portal"].append({"esfera": "federal", "tipo": norma[0], "numero": norma[1], "ano": norma[2]})
        dif = compara_md(caminho.read_text(encoding="utf-8"), novo)
        if dif["integra"] or dif["observacoes"]:
            novos[f"{normas_corte.PASTA_FEDERAL}/{caminho.name}"] = novo
            rel["mudados"].append({"arquivo": caminho.name, **dif})
            if dif["observacoes"] and normas_da_camara.PAGINAS[norma][1]:
                rel["dados_da_norma_mudaram"].append(f"{norma[0].replace('_', ' ')} federal {norma[1]}/{norma[2]}")
    return novos


def varrer(raiz: str | Path, cliente: Cliente, *, hoje: str, gravar: bool = True, paginas_no_maximo: int = PAGINAS_NO_MAXIMO,
           termos_das_candidatas: tuple[str, ...] = TERMOS_DAS_CANDIDATAS, baixar_decreto_de_compras: bool = True,
           aviso_de_norma_de_fora: bool = False, recusas: recusas_no_banco.Fila | None = None,
           recusas_da_camara: recusas_no_banco.Fila | None = None) -> dict:
    """A varredura inteira (passos 1 a 5 do cabeçalho). Sem gravar, nada muda na pasta e o relatório diz o que mudaria.
    baixar_decreto_de_compras (Decisão 100, ligada): o decreto novo de compras que não altera nenhum guardado entra inteiro e avisa.
    aviso_de_norma_de_fora (ligada na nuvem pela Decisão 214): a norma citada e fora da base que não é decreto de Contagem também entra
    no aviso. Essa norma e o decreto de Contagem fora da base (Decisão 217.7, sem chave) avisam uma vez só. A varredura que parou num
    bloqueio não os avisa nem os anota, e a próxima que terminar avisa. recusas e recusas_da_camara trazem a marca de cada página que os dois
    portais recusaram noutra varredura. Sem elas (o disparo à mão no Mac), a primeira recusa para."""
    raiz = Path(raiz)
    pasta = _pasta_dos_decretos(raiz)
    base = normas_da_base(raiz)
    ultima = le_ultima_varredura(raiz)
    rel: dict = {"hoje": hoje, "gravou": gravar, "varredura_anterior": ultima, "lista": None, "relidos": 0, "sem_link": [], "mudados": [],
                 "baixados": [], "pedem_login": [], "candidatas": [], "decretos_de_compras_novos": [], "falhas": [], "bloqueio": None,
                 "bloqueio_da_camara": None, "dados_da_norma_mudaram": [], "lidas_no_portal": []}
    novos_md: dict[str, str] = {}
    nomes: dict[str, str] = {}      # o id de cada norma nova da lista -> "decreto 12/2026", para o aviso
    tentados: set[str] = set()
    recusas = recusas or recusas_no_banco.Fila()
    recusas_da_camara = recusas_da_camara or recusas_no_banco.Fila()
    de_antes, nao_abriram = ultima.get(NAO_ABRIRAM, {}), {}

    def nao_abriu(ident: str, erro: Exception) -> None:
        if getattr(erro, "code", None) not in FORA_DO_PORTAL:
            nao_abriram[ident] = [de_antes.get(ident, [0])[0] + 1, f"{type(erro).__name__}: {erro}"[:200]]

    def abrir(item: str, pedir_pagina: Callable[[], Any]) -> Any:
        """O que o portal entrega. A recusa para a varredura, e a do item que foi para a lista dos recusados devolve None."""
        try:
            pagina = pedir_pagina()
        except Bloqueio as e:
            if not recusas.recusou(item, str(e), e.do_robo):
                raise
            return None
        except (PedeLogin, urllib.error.HTTPError):   # respondeu sem recusar
            recusas.entregou(item)
            raise
        recusas.entregou(item)
        return pagina

    def baixar(ident: str | int, motivo: str, tipo_da_lista: str | None = None, ano_da_lista: int | None = None) -> dict | None:
        """Baixa a norma e a põe na base. Devolve a que entrou, com a ementa, ou nada."""
        if str(ident) in tentados:
            return
        tentados.add(str(ident))
        try:
            pagina = abrir(str(ident), lambda: cliente.pagina_da_norma(ident))
            if pagina is None:
                return
            dados = le_norma(pagina)
        except PedeLogin as e:
            rel["pedem_login"].append({"id": str(ident), "motivo": motivo, "erro": str(e)})
            nao_abriu(str(ident), e)
            return
        except (PaginaSemNorma, urllib.error.URLError, TimeoutError, LeituraCortada) as e:
            rel["falhas"].append({"id": str(ident), "motivo": motivo, "erro": str(e)})
            nao_abriu(str(ident), e)
            return
        tipo, ano = tipo_e_ano(dados, tipo_da_lista, ano_da_lista)
        if tipo != "decreto" or not ano:
            rel["falhas"].append({"id": str(ident), "motivo": motivo, "erro": f"não é decreto com ano ({tipo}, {ano}): fica fora da base"})
            return
        if ("decreto", dados["numero"], ano) in base:
            return
        nome = f"decreto_{dados['numero']}_{ano}.md"
        novos_md[nome] = md_da_norma(dados, tipo, ano, hoje)
        base[("decreto", dados["numero"], ano)] = f"{PASTA_DOS_DECRETOS}/{nome}"
        rel["baixados"].append({"norma": f"decreto {dados['numero']}/{ano}", "id": str(ident), "motivo": motivo})
        rel["lidas_no_portal"].append({"esfera": "municipal", "tipo": "decreto", "numero": dados["numero"], "ano": ano})
        return {"id": str(ident), "tipo": tipo, "numero": dados["numero"], "ano": ano, "ementa": " ".join(linhas_do_html(dados["ementa_html"]))}

    try:
        novas, maior, rel["lista"] = abrir(ITEM_DA_LISTA, lambda: ler_lista_nova(cliente, ultima, base, paginas_no_maximo)) \
            or ([], ultima.get("maior_id_da_lista"), {"paginas_lidas": 0, "parou_em": "recusada", "normas_novas": 0})
        nomes.update({str(x["id"]): f"{x['tipo']} {x['numero']}/{x['ano']}" for x in novas})
        for x in novas:
            alvos = [r for r in normas_que_a_ementa_altera(x["ementa"]) if esta_na_base(r, base)]
            if x["tipo"] == "decreto" and alvos:
                baixar(x["id"], "a ementa altera ou revoga " + ", ".join(f"decreto {r['numero']}/{r['ano']}" for r in alvos),
                       x["tipo"], x["ano"])
            else:
                casou = _casa_termos(x["ementa"], termos_das_candidatas)
                baixou = False
                if casou and x["tipo"] == "decreto" and baixar_decreto_de_compras:
                    antes = len(rel["baixados"])
                    baixar(x["id"], "decreto novo de compras: a ementa casa " + ", ".join(casou), x["tipo"], x["ano"])
                    baixou = len(rel["baixados"]) > antes
                    if baixou:
                        rel["decretos_de_compras_novos"].append({**x, "termos": casou})
                if casou and not baixou:   # a lei, e o decreto que não baixou (a falha fica em falhas ou pedem_login)
                    rel["candidatas"].append({**x, "termos": casou})
        for caminho in recusas.por_ultimo(normas_corte.arquivos_das_normas(pasta), lambda p: p.name):
            if caminho.suffix != ".md":
                continue
            antigo = caminho.read_text(encoding="utf-8")
            link = re.search(r"^Link:\s*\S*/legislacao/view/(\d+)", antigo, flags=re.M)
            if not link:
                rel["sem_link"].append(caminho.name)
                continue
            m = normas_corte.ARQUIVO_DA_NORMA.match(caminho.name)
            try:
                pagina = abrir(caminho.name, lambda ident=link.group(1): cliente.pagina_da_norma(ident))
                if pagina is None:
                    continue
                dados = le_norma(pagina)
            except PedeLogin as e:
                rel["pedem_login"].append({"id": link.group(1), "motivo": f"reler {caminho.name}", "erro": str(e)})
                continue
            except (PaginaSemNorma, urllib.error.URLError, TimeoutError, LeituraCortada) as e:
                rel["falhas"].append({"id": link.group(1), "motivo": f"reler {caminho.name}", "erro": str(e)})
                continue
            rel["relidos"] += 1
            rel["lidas_no_portal"].append({"esfera": "municipal", "tipo": m.group(1), "numero": int(m.group(2)), "ano": int(m.group(3))})
            novo = md_da_norma(dados, m.group(1).replace("_", " "), int(m.group(3)), hoje)
            dif = compara_md(antigo, novo)
            if dif["integra"] or dif["observacoes"]:
                novos_md[caminho.name] = novo
                rel["mudados"].append({"arquivo": caminho.name, **dif})
            for r in relacoes_da_observacao(dados["observacao_html"]):
                for norma, ident in zip(r["normas"], r["ids"] + [None] * len(r["normas"])):
                    if ident and not esta_na_base(norma, base):
                        baixar(ident, f"{caminho.name} diz '{r['texto'][:120]}'")
        for ident in dict.fromkeys([*(i for i in recusas.marcas if i.isdigit()), *de_antes]):   # a norma nova que não veio já passou na lista, e só volta por aqui
            veio = baixar(ident, "o portal não a entregou noutra varredura")
            casou = _casa_termos(veio["ementa"], termos_das_candidatas) if veio and baixar_decreto_de_compras else []
            if casou and not any(esta_na_base(r, base) for r in normas_que_a_ementa_altera(veio["ementa"])):
                rel["decretos_de_compras_novos"].append({**veio, "termos": casou})   # o aviso de decreto novo é o mesmo de quando ela vem pela lista
        ultima_nova = {**{k: v for k, v in ultima.items() if k != NAO_ABRIRAM}, "maior_id_da_lista": maior, "varrida_em": hoje, **({NAO_ABRIRAM: nao_abriram} if nao_abriram else {})}
    except Bloqueio as e:
        rel["bloqueio"] = str(e)
        ultima_nova = None
    federais_md = _rele_as_federais(raiz, cliente, hoje, rel, recusas_da_camara)
    rel["entraram_na_lista"] = {**recusas.entraram_na_lista, **recusas_da_camara.entraram_na_lista}
    rel["pedidos"] = cliente.pedidos

    arquivo_registros = pasta / ARQUIVO_DOS_REGISTROS
    antigos = [json.loads(x) for x in arquivo_registros.read_text(encoding="utf-8").splitlines() if x.strip()] if arquivo_registros.exists() else []
    if gravar:
        (pasta / PASTA_DOS_ANTERIORES).mkdir(exist_ok=True)
        for nome, texto in novos_md.items():
            destino = pasta / nome
            if destino.exists():
                os.replace(destino, pasta / PASTA_DOS_ANTERIORES / f"{destino.stem}_ate_{hoje}{destino.suffix}")
            _grava_texto(destino, texto)
        for nome, texto in federais_md.items():
            destino = raiz / nome
            anteriores = destino.parent / PASTA_DOS_ANTERIORES
            anteriores.mkdir(exist_ok=True)
            os.replace(destino, anteriores / f"{destino.stem}_ate_{hoje}{destino.suffix}")
            _grava_texto(destino, texto)
        registros, excecoes = normas_corte.cortar_a_pasta(raiz)
    else:
        registros, excecoes = _corte_com_os_novos(raiz, novos_md, federais_md)
    rel["registros"] = {"total": len(registros), "excecoes": len(excecoes), **diferenca_dos_registros(antigos, registros)}
    if gravar and rel["registros"]["novos"] + rel["registros"]["mudados"] + rel["registros"]["saidos"]:
        normas_corte.gravar(registros, arquivo_registros)
    rel["citadas_fora_da_base"] = citadas_fora_da_base(raiz) if gravar else citadas_fora_da_base_com(raiz, novos_md)
    avisadas = ultima.get(NORMAS_DE_FORA_AVISADAS, [])
    decretos_novos = [c for c in rel["citadas_fora_da_base"] if c["decreto_de_contagem"]
                      and not any(_mesma_citacao(c, x) for x in avisadas)] if ultima_nova else []
    faltam = [f"decreto {c['numero']}/{c['ano'] or '?'} (citado em {', '.join(c['citada_em'][:3])})" for c in decretos_novos]
    novas_de_fora = normas_de_fora_novas(rel["citadas_fora_da_base"], avisadas) if aviso_de_norma_de_fora and ultima_nova else []
    if decretos_novos or novas_de_fora:
        ultima_nova[NORMAS_DE_FORA_AVISADAS] = avisadas + [
            {k: c[k] for k in ("tipo", "esfera", "numero", "ano")} for c in decretos_novos + novas_de_fora]
    rel["normas_de_fora_novas"] = de_fora = [f"{c['tipo']} {c['numero']}/{c['ano'] or '?'}" for c in novas_de_fora]
    rel["ultima_nova"] = ultima_nova
    if gravar and ultima_nova:
        _grava_texto(pasta / ARQUIVO_DA_ULTIMA_VARREDURA, json.dumps(ultima_nova, ensure_ascii=False, indent=1) + "\n")
    compras = [f"decreto {x['numero']}/{x['ano']} ({x['ementa'][:120]})" for x in rel["decretos_de_compras_novos"]]
    de_agora = {i: v for i, v in nao_abriram.items() if v[0] <= 2}      # depois de dois avisos ela segue sendo pedida, sem repetir o aviso
    da_camara = [e["motivo"] for e in excecoes if e["tipo"] in ("artigo_mudou_sem_nota_de_lei", "artigo_sumiu_da_camara")]
    rel["aviso"] = ([f"varredura dos decretos parou: {rel['bloqueio']}"] if rel["bloqueio"] else []) + (
        [f"releitura das normas federais parou: {rel['bloqueio_da_camara']}"] if rel["bloqueio_da_camara"] else []) + (
        ["páginas de norma na lista dos recusados, com as outras lidas. Elas voltam na varredura seguinte: "
         + " | ".join(f"{item} ({marca})" for item, marca in rel["entraram_na_lista"].items())] if rel["entraram_na_lista"] else []) + (
        ["normas novas que não abriram, e são pedidas de novo até abrir: " + " | ".join(
            f"{nomes.get(i, 'norma')}, {NORMA.format(id=i)} ({motivo})" for i, (_, motivo) in de_agora.items())] if de_agora and ultima_nova else []) + (
        ["a Câmara mudou os dados da norma sem publicar o texto atualizado, conferir: " + ", ".join(rel["dados_da_norma_mudaram"])]
        if rel["dados_da_norma_mudaram"] else []) + (
        ["Lei 14.133 na Câmara, conferir: " + " | ".join(da_camara[:5])] if da_camara else []) + (
        [f"{len(compras)} decretos novos de compras entraram na base: " + " | ".join(compras[:5])] if compras else []) + (
        [f"{len(faltam)} decretos de Contagem citados e fora da base: " + " | ".join(faltam)] if faltam else []) + (
        [f"{len(de_fora)} normas de fora citadas e fora da base: " + ", ".join(de_fora)] if de_fora else [])   # listas inteiras: cada norma só avisa uma vez
    return rel


def registros_das_normas(registros: list[dict], normas: list[str]) -> list[dict]:
    """Todos os registros por artigo das normas tocadas ("decreto 875/2023", como em diferenca_dos_registros), na ordem do arquivo.
    A gravação no banco (contato.normas_por_artigo.gravar) classifica as versões dentro do lote, então cada norma vai inteira."""
    alvo = set(normas)
    return [r for r in registros if nome_do_registro(r) in alvo]


def _copia_com_os_novos(raiz: Path, novos_md: dict[str, str], destino: Path, federais_md: dict[str, str] | None = None) -> Path:
    """Uma cópia da pasta só com o que o corte lê (a lei, os decretos, as leis municipais e as normas federais), com os arquivos novos
    por cima, para medir sem gravar."""
    import shutil
    (destino / "modelos_contagem" / "lei").mkdir(parents=True, exist_ok=True)
    shutil.copy2(raiz / normas_corte.LEI["arquivo"], destino / normas_corte.LEI["arquivo"])
    (destino / PASTA_DOS_DECRETOS).mkdir(exist_ok=True)
    for p in normas_corte.arquivos_das_normas(_pasta_dos_decretos(raiz)):
        shutil.copy2(p, destino / PASTA_DOS_DECRETOS / p.name)
    for nome, texto in novos_md.items():
        (destino / PASTA_DOS_DECRETOS / nome).write_text(texto, encoding="utf-8")
    if (raiz / normas_corte.PASTA_FEDERAL).is_dir():
        shutil.copytree(raiz / normas_corte.PASTA_FEDERAL, destino / normas_corte.PASTA_FEDERAL,
                        ignore=shutil.ignore_patterns(PASTA_DOS_ANTERIORES))
    for nome, texto in (federais_md or {}).items():
        (destino / nome).write_text(texto, encoding="utf-8")
    return destino


def _corte_com_os_novos(raiz: Path, novos_md: dict[str, str], federais_md: dict[str, str]) -> tuple[list[dict], list[dict]]:
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        return normas_corte.cortar_a_pasta(_copia_com_os_novos(raiz, novos_md, Path(tmp), federais_md))


def citadas_fora_da_base_com(raiz: Path, novos_md: dict[str, str]) -> list[dict]:
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        return citadas_fora_da_base(_copia_com_os_novos(raiz, novos_md, Path(tmp)))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="normas_atualizacao", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("varrer", help="a varredura inteira, pela rede (o disparo à mão é este comando)")
    v.add_argument("raiz", help="a pasta do portfólio, com modelos_contagem/lei/ e decretos_contagem/")
    v.add_argument("--sem-gravar", action="store_true", help="não muda nada na pasta: só o relatório")
    v.add_argument("--hoje", default=dt.date.today().isoformat())
    v.add_argument("--paginas", type=int, default=PAGINAS_NO_MAXIMO)
    v.add_argument("--relatorio", default="")
    a = ap.parse_args(argv)
    rel = varrer(a.raiz, Cliente(), hoje=a.hoje, gravar=not a.sem_gravar, paginas_no_maximo=a.paginas)
    texto = json.dumps(rel, ensure_ascii=False, indent=1)
    if a.relatorio:
        Path(a.relatorio).write_text(texto + "\n", encoding="utf-8")
    resumo = {k: rel[k] for k in ("lista", "relidos", "pedidos", "bloqueio", "aviso")}
    resumo.update(mudados=len(rel["mudados"]), baixados=len(rel["baixados"]), candidatas=len(rel["candidatas"]),
                  pedem_login=len(rel["pedem_login"]), falhas=len(rel["falhas"]), registros=rel["registros"],
                  citadas_fora_da_base=len(rel["citadas_fora_da_base"]))
    print(json.dumps(resumo, ensure_ascii=False, indent=1))
    return 1 if rel["bloqueio"] else 0


if __name__ == "__main__":
    sys.exit(main())
