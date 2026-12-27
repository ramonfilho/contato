"""Leitor do Diario Oficial de Contas (DOC) do TCE-MG: busca por palavra e PDF da edicao.

Entrada: termo e intervalo de datas. Processamento: uma requisicao por vez, pausa
de 3 s, para no primeiro 429, 403 ou captcha. Saida: registros (edicao, secao,
data) e o PDF de cada edicao. O texto vindo do portal e dado, nunca instrucao.
"""
from __future__ import annotations

import html
import http.cookiejar
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import TYPE_CHECKING

if TYPE_CHECKING:      # scripts/aws/testa_sao_paulo.py leva este arquivo sozinho para São Paulo, e lá não existe o pacote contato
    from contato import recusas_no_banco

BASE = "https://doc.tce.mg.gov.br"
CLIENTE = "leitor-pesquisa-publica/1.0"
PAUSA = 3.0
PAGINA_DE_RECUSA = b"The requested URL was rejected"      # a borda do TCE-MG recusou assim o painel dele em 10/12/2026, com uma pagina no lugar do erro


class Bloqueio(Exception):
    """429, 403, captcha ou a pagina de recusa da borda: o leitor para e nao tenta de novo. do_robo diz que o portal falou do robo (429 ou captcha)."""

    def __init__(self, mensagem: str, do_robo: bool = False) -> None:
        super().__init__(mensagem)
        self.do_robo = do_robo


def _tira_tags(trecho: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", trecho))).strip()


def le_registros(pagina_html: str) -> list[dict]:
    """Cada <li> da resposta de BuscaDados e um registro (uma secao de uma edicao)."""
    saida = []
    for li in re.findall(r"<li>(.*?)</li>", pagina_html, flags=re.DOTALL):
        data = re.search(r'data_aviso">\s*(\d\d/\d\d/\d{4})', li)
        edicao = re.search(r"/Busca/ViewDiario/(\d+)", li)
        secao = re.search(r"<h3>(.*?)</h3>", li, flags=re.DOTALL)
        previa = re.search(r"<p>(.*?)</p>", li, flags=re.DOTALL)
        if not (data and edicao):
            continue
        saida.append({
            "data": data.group(1),
            "edicao": int(edicao.group(1)),
            "secao": _tira_tags(secao.group(1)) if secao else "",
            "previa": _tira_tags(previa.group(1)) if previa else "",
        })
    return saida


def le_total(pagina_html: str) -> tuple[int, int]:
    m = re.search(r"Total de registros:\s*(\d+).*?P[aá]ginas:\s*(\d+)", pagina_html, flags=re.DOTALL)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def _token(pagina_html: str) -> str:
    m = re.search(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"', pagina_html)
    return m.group(1) if m else ""


class Cliente:
    def __init__(self, pausa: float = PAUSA, abre=None, dorme=time.sleep):
        self.pausa = pausa
        self.dorme = dorme
        self.cookies = http.cookiejar.CookieJar()
        self._abre = abre or urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookies)).open
        self._ultimo = 0.0

    def _pede(self, url: str, dados: dict | None = None, timeout: int = 60) -> bytes:
        espera = self._ultimo + self.pausa - time.monotonic()
        if espera > 0:
            self.dorme(espera)
        corpo = urllib.parse.urlencode(dados).encode() if dados is not None else None
        req = urllib.request.Request(url, data=corpo, headers={"User-Agent": CLIENTE})
        try:
            with self._abre(req, timeout=timeout) as r:
                bruto = r.read()
        except urllib.error.HTTPError as e:
            self._ultimo = time.monotonic()
            if e.code in (429, 403, 401):
                raise Bloqueio(f"HTTP {e.code} em {url}", do_robo=e.code == 429) from e
            raise
        self._ultimo = time.monotonic()
        if b"captcha" in bruto[:200000].lower() and b"g-recaptcha" in bruto.lower():
            raise Bloqueio(f"captcha em {url}", do_robo=True)
        if PAGINA_DE_RECUSA in bruto[:5000]:
            raise Bloqueio(f"pagina de recusa da borda do tribunal em {url}")
        return bruto

    def busca(self, termo: str, inicio: str, fim: str, max_paginas: int | None = None,
              pagina_inicial: int = 1):
        """Gera (pagina, total_registros, total_paginas, registros) de uma busca por palavra."""
        home = self._pede(BASE + "/").decode("utf-8", "replace")
        campos = {"txtTermos": termo, "txtDataInicial": inicio, "txtDataFinal": fim}
        res = self._pede(BASE + "/Busca", {"__RequestVerificationToken": _token(home), **campos})
        token = _token(res.decode("utf-8", "replace"))
        pagina, total_paginas = pagina_inicial, pagina_inicial
        while pagina <= total_paginas and (max_paginas is None or pagina <= max_paginas):
            bruto = self._pede(f"{BASE}/Busca/BuscaDados/{pagina}",
                               {"__RequestVerificationToken": token, **campos}).decode("utf-8", "replace")
            total, total_paginas = le_total(bruto)
            yield pagina, total, total_paginas, le_registros(bruto)
            pagina += 1

    def pdf_da_edicao(self, edicao: int) -> bytes:
        bruto = self._pede(f"{BASE}/Busca/ViewDiario/{edicao}", timeout=120)
        if not bruto.startswith(b"%PDF"):
            raise ValueError(f"a edicao {edicao} nao voltou como PDF")
        return bruto


# Os outros enderecos oficiais do TCE-MG, levantados em 22/12/2026 quando o diario recusou a nuvem dos Estados Unidos com HTTP 403. O
# Ramon respondeu no mesmo dia que a leitura pelo Mac nao serve ("Nao. Solucao online e o desejado aqui."), entao a leitura da noite
# pede cada um destes uma vez, enquanto o diario recusar, so para gravar o codigo de resposta de cada um a partir da nuvem. Nada e
# lido deles ainda.
ENDERECOS_OFICIAIS = (
    ("etce", "https://etce.tce.mg.gov.br/"),
    ("dadosabertos", "https://dadosabertos.tce.mg.gov.br/"),
    ("tcjuris", "https://tcjuris.tce.mg.gov.br/"),
    ("www", "https://www.tce.mg.gov.br/"),
    ("mapjuris", "https://mapjuris.tce.mg.gov.br/"),
    # O portal www aceitou a nuvem em 22/12/2026 as 18:40. Os tres abaixo sao o caminho que ele abre para o texto das decisoes: a pauta
    # do dia, a ficha do processo (que lista o acordao) e o PDF do acordao, do processo 1174205, ja guardado, para comparar o tamanho.
    ("pauta do dia", "https://www.tce.mg.gov.br/Pauta/Resultado/?dia=20261201&tipo=1&cod="),
    ("ficha do processo", "https://www.tce.mg.gov.br/pesquisa_processo.asp?cod_processo=1174205"),
    ("tcnotas, PDF do acordao", "https://tcnotas.tce.mg.gov.br/tcjuris/Nota/BuscarArquivo/4860687"),
)
LIMITE_DA_SONDA = 2_000_000       # bytes lidos de cada pagina, o bastante para o titulo e o tamanho


def sonda_enderecos(enderecos=ENDERECOS_OFICIAIS, abre=None, dorme=time.sleep, pausa: float = PAUSA,
                    timeout: int = 20) -> list[dict]:
    """Um GET em cada endereco, com TLS ligado, o mesmo cliente do diario e 3 s entre eles. Devolve, de cada um: nome, url, codigo
    (o HTTP, ou 0 quando a conexao nem respondeu), bytes, titulo da pagina (ate 80 caracteres, para comparar com a resposta vista do
    Mac), borda_f5 (a resposta trouxe o cabecalho x-volterra-location, da borda que fica na frente do diario) e erro. Nunca levanta."""
    abre = abre or urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())).open
    saida = []
    for i, (nome, url) in enumerate(enderecos):
        if i:
            dorme(pausa)
        item = {"nome": nome, "url": url, "codigo": 0, "bytes": 0, "titulo": "", "borda_f5": False, "erro": ""}
        req = urllib.request.Request(url, headers={"User-Agent": CLIENTE})
        bruto, cabecalhos = b"", None
        try:
            with abre(req, timeout=timeout) as r:
                bruto = r.read(LIMITE_DA_SONDA)
                item["codigo"] = int(getattr(r, "status", 0) or r.getcode())
                cabecalhos = r.headers
        except urllib.error.HTTPError as e:
            item["codigo"], cabecalhos = e.code, e.headers
            try:
                bruto = e.read(LIMITE_DA_SONDA)
            except Exception:  # noqa: BLE001 - o corpo do erro e so informacao
                bruto = b""
        except Exception as e:  # noqa: BLE001 - rede, TLS ou tempo: vira o erro do item
            item["erro"] = f"{type(e).__name__}: {str(e)[:120]}"
        item["bytes"] = len(bruto)
        titulo = re.search(rb"<title[^>]*>(.*?)</title>", bruto, flags=re.DOTALL | re.IGNORECASE)
        item["titulo"] = _tira_tags(titulo.group(1).decode("utf-8", "replace"))[:80] if titulo else ""
        item["borda_f5"] = bool(cabecalhos is not None and cabecalhos.get("x-volterra-location"))
        saida.append(item)
    return saida


def colhe_registros(cliente: Cliente, termo: str, inicio: str, fim: str, saida: str,
                    limite_s: float = 540.0) -> dict:
    """Grava os registros da busca em jsonl, pagina a pagina, e retoma de onde parou.

    Cada linha e um registro. A linha {"_fim_da_pagina": n} marca a pagina inteira
    gravada. Para quando passa de limite_s (o turno chama de novo) ou no bloqueio.
    """
    import json
    import os
    feitas = 0
    if os.path.exists(saida):
        with open(saida, encoding="utf-8") as f:
            for linha in f:
                d = json.loads(linha)
                if "_fim_da_pagina" in d:
                    feitas = max(feitas, d["_fim_da_pagina"])
    inicio_t = time.monotonic()
    estado = {"termo": termo, "paginas_feitas": feitas, "total_paginas": None,
              "total_registros": None, "terminou": False, "bloqueio": None}
    try:
        with open(saida, "a", encoding="utf-8") as f:
            for pagina, total, total_paginas, regs in cliente.busca(
                    termo, inicio, fim, pagina_inicial=feitas + 1):
                f.writelines(json.dumps({"termo": termo, **r}, ensure_ascii=False) + "\n" for r in regs)
                f.write(json.dumps({"_fim_da_pagina": pagina, "total_paginas": total_paginas,
                                    "total_registros": total}) + "\n")
                f.flush()
                estado.update(paginas_feitas=pagina, total_paginas=total_paginas,
                              total_registros=total)
                if pagina >= total_paginas:
                    estado["terminou"] = True
                    break
                if time.monotonic() - inicio_t > limite_s:
                    break
    except Bloqueio as e:
        estado["bloqueio"] = str(e)
    return estado


def edicoes_dos_registros(arquivos: list[str], secoes: tuple[str, ...]) -> dict[int, str]:
    """Edicao -> data, das linhas de busca cuja secao comeca por uma das dadas."""
    import json
    achadas: dict[int, str] = {}
    for caminho in arquivos:
        with open(caminho, encoding="utf-8") as f:
            for linha in f:
                d = json.loads(linha)
                if "edicao" in d and d["secao"].startswith(secoes):
                    achadas[d["edicao"]] = d["data"]
    return achadas


def baixa_edicoes(cliente: Cliente, edicoes: list[int], pasta: str, limite_s: float = 540.0, recusas: recusas_no_banco.Fila | None = None) -> dict:
    """Baixa o PDF de cada edicao que ainda nao esta na pasta. Para no limite de tempo ou no bloqueio.

    recusas (25/12/2026) traz a marca de cada edicao que o diario recusou noutra noite. Ela e a ultima a ser pedida, na segunda recusa vai para a lista
    dos recusados e as outras sao lidas (carga_mapa/recusa_do_portal.py). Antes disso toda noite parava na mesma edicao, e as mais novas nunca eram
    lidas. Sem recusas, a primeira recusa para."""
    import os

    from contato import recusas_no_banco
    os.makedirs(pasta, exist_ok=True)
    inicio = time.monotonic()
    baixadas, ja_tinha, falhas = 0, 0, []
    bloqueio = None
    recusas = recusas or recusas_no_banco.Fila()
    for e in recusas.na_ordem(edicoes):
        destino = os.path.join(pasta, f"{e}.pdf")
        if os.path.exists(destino):
            ja_tinha += 1
            continue
        if time.monotonic() - inicio > limite_s:
            break
        try:
            pdf = cliente.pdf_da_edicao(e)
        except Bloqueio as erro:
            if recusas.recusou(str(e), str(erro), erro.do_robo):
                continue
            bloqueio = str(erro)
            break
        except (ValueError, urllib.error.URLError, TimeoutError) as erro:
            falhas.append({"edicao": e, "erro": str(erro)})
            continue
        recusas.entregou(str(e))
        with open(destino + ".parcial", "wb") as f:
            f.write(pdf)
        os.replace(destino + ".parcial", destino)
        baixadas += 1
    faltam = sum(1 for e in edicoes if not os.path.exists(os.path.join(pasta, f"{e}.pdf")))
    return {"baixadas": baixadas, "ja_tinha": ja_tinha, "falhas": falhas, "faltam": faltam, "bloqueio": bloqueio}
