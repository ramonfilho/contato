"""O programa que monta, uma vez por dia e antes do expediente, o arquivo de índice da busca de compras de outros órgãos (item 0.1.9, 23/12/2026).

Para que serve: contato/indice_de_fora.py responde à busca lendo este arquivo, sem ir ao banco. O formato está na docstring de lá.
Entrada: a tabela publicacao do banco da captação, só leitura (CONTATO_VENDA_BANCO_URL).
O que acontece:
1- Uma transação de leitura só (REPEATABLE READ, a foto do banco na hora em que começou) lê a tabela inteira na ordem do disco, em pedaços
   de 5 MB. Entre dois pedaços o programa espera, para a média não passar de RITMO_MB_S. O disco do banco de 1 GB sustenta 10,88 MB por segundo
   sem gastar o crédito dele (página da AWS, lida em 23/12/2026), e o ritmo daqui fica abaixo da metade disso. Pedaço que demora mais que
   o normal alonga a espera sozinho: o programa nunca usa o disco mais que metade do tempo.
2- De cada publicação saem as palavras, como o Postgres as separa (contato/palavras_como_no_postgres.py). A contagem de cada palavra é
   sobre a tabela inteira, como na busca do banco. Vão ao índice só as que a busca pode devolver: não canceladas, de município, federais ou
   do Tribunal de Contas de Minas, de PRIMEIRO_ANO em diante. Elas esperam em arquivos por mês, no disco do contêiner, e não na memória.
3- Os meses são postos em ordem, do mais novo para o mais velho, e viram textos.bin e indice.bin.
4- Os dois sobem ao depósito numa pasta nova. O ponteiro atual.json é trocado por último, depois de o índice novo abrir e responder a uma
   busca. Se qualquer passo falha, o ponteiro não muda e a busca segue com o índice da noite anterior. As pastas velhas saem, menos GUARDA.
Saída: os três arquivos e um resumo em JSON com o que leu, o tempo e os tamanhos.
Quem roda: uma tarefa do fluxo diário das 06:00 (carga_mapa/fluxos/carga_diaria.yaml.tftpl), no mesmo contêiner das outras tarefas, que já tem o
acesso ao banco. Não há relógio novo. À mão: python -m contato.montagem_do_indice_de_fora [--saida pasta].
Como se prova: tests/test_indice_de_fora.py.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import marshal
import os
import shutil
import sys
import tempfile
import time
import zlib
from array import array
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from contato import compra_parecida_na_captacao as busca
from contato import indice_de_fora as ind
from contato import palavras_como_no_postgres as separador

VARIAVEL_DO_BANCO = "CONTATO_VENDA_BANCO_URL"
VARIAVEL_DO_BALDE = "CARGA_BALDE"
PAGINA = 8192
PAGINAS_POR_PEDACO = 640                 # 5 MB
RITMO_MB_S = 5.0
GUARDA = 2                               # versões anteriores que ficam no depósito, para a função que ainda as lê
MINIMO_DA_ANTERIOR = 0.9                 # índice com menos de 90% das publicações do anterior não entra no ar
PEDIDO_DE_TESTE = "contratação de empresa para manutenção predial"
COLUNAS = ("cancelada", *ind.CAMPOS)


class MontagemRecusada(RuntimeError):
    """O índice novo não passou na conferência, e o anterior continua no ar."""


# ---------- 1. a leitura do banco ----------

def ler_a_tabela(con: Any, *, ritmo_mb_s: float = RITMO_MB_S, dormir: Callable[[float], None] = time.sleep,
                 relogio: Callable[[], float] = time.perf_counter, medida: dict[str, Any] | None = None) -> Any:
    """Os pedaços da publicacao, cada um uma lista de linhas na ordem de COLUNAS. O que é feito com o pedaço conta como espera."""
    medida = {} if medida is None else medida
    paginas = con.execute("SELECT pg_relation_size('publicacao') / current_setting('block_size')::int").fetchone()[0]
    medida.update(paginas=int(paginas), mb=round(paginas * PAGINA / 1e6, 1), pedacos=0, banco_s=0.0, espera_s=0.0, pedaco_mais_lento_s=0.0)
    for a in range(0, paginas, PAGINAS_POR_PEDACO):
        t = relogio()
        linhas = con.execute(f"SELECT {', '.join(COLUNAS)} FROM publicacao WHERE ctid >= '({a},0)'::tid "
                             f"AND ctid < '({a + PAGINAS_POR_PEDACO},0)'::tid").fetchall()
        levou = relogio() - t
        medida["pedacos"] += 1
        medida["banco_s"] += levou
        medida["pedaco_mais_lento_s"] = max(medida["pedaco_mais_lento_s"], levou)
        yield linhas
        falta = max(PAGINAS_POR_PEDACO * PAGINA / 1e6 / ritmo_mb_s, 2 * levou) - (relogio() - t)
        if falta > 0 and a + PAGINAS_POR_PEDACO < paginas:
            medida["espera_s"] += falta
            dormir(falta)


def as_palavras_comuns(con: Any) -> tuple[int, dict[str, float]]:
    """(linhas, a fração de cada palavra comum), lidos onde a busca do banco lê, para o peso das palavras ser o mesmo nas duas."""
    n = int(con.execute("SELECT coalesce(c.reltuples, -1)::bigint FROM pg_class c WHERE c.oid = 'publicacao'::regclass").fetchone()[0])
    linha = con.execute("SELECT palavras, fracoes FROM palavras_comuns_do_objeto()").fetchone()
    comuns = dict(zip(linha[0], linha[1])) if linha and linha[0] and linha[1] else {}
    return n, {p: float(f) for p, f in comuns.items() if separador._conta(p)}


# ---------- 2. as palavras, em arquivos por mês ----------

class _Vocabulario(dict):
    """palavra -> número, na ordem de chegada."""

    def __missing__(self, palavra: str) -> int:
        self[palavra] = n = len(self)
        return n


class Separa:
    """Recebe as linhas do banco e deixa no disco um arquivo por mês com o que vai ao índice."""

    def __init__(self, pasta: Path, primeiro_ano: int, ate: str) -> None:
        self.pasta, self.de, self.ate = pasta, f"{primeiro_ano}-01-01", ate
        self.formas, self.radicais = _Vocabulario(), _Vocabulario()
        self.vezes = array("Q")
        self.linhas = self.no_indice = 0
        self._meses: dict[str, Any] = {}
        self._radical_da_forma: dict[str, str | None] = {}

    def _radicais_das_formas(self, formas: frozenset[str]) -> set[str]:
        saida = set()
        for f in formas:
            r = self._radical_da_forma.get(f, 0)
            if r == 0:
                r = separador.radical(f)
                r = self._radical_da_forma[f] = r if r and separador._conta(r) else None
            if r is not None:
                saida.add(r)
        return saida

    def recebe(self, linhas: list[Any]) -> None:
        objetos = [linha[1 + ind.CAMPOS.index("objeto")] or "" for linha in linhas]
        for linha, objeto, formas in zip(linhas, objetos, busca._formas_de_varios(objetos)):
            self.linhas += 1
            palavras = separador.palavras(objeto)
            numeros = [self.radicais[p] for p in palavras]
            if len(self.vezes) < len(self.radicais):
                self.vezes.extend([0] * (len(self.radicais) - len(self.vezes)))
            for n in numeros:
                self.vezes[n] += 1
            cancelada, campos = linha[0], tuple(linha[1:])
            c = dict(zip(ind.CAMPOS, campos))
            data = c["publicada_em"] or c["assinada_em"]
            if cancelada != 0 or not (c["esfera"] in ("M", "F") or c["fonte"] == "tce_mg") or not data or not self.de <= data < self.ate:
                continue
            self.no_indice += 1
            das_formas = self._radicais_das_formas(formas)
            registro = (data, c["chave_origem"], campos, array("I", [self.formas[f] for f in formas]).tobytes(),
                        tuple(das_formas - palavras), tuple(palavras - das_formas))
            mes = data[:7]
            if mes not in self._meses:
                self._meses[mes] = open(self.pasta / f"{mes}.mes", "wb")
            marshal.dump(registro, self._meses[mes])

    def meses(self) -> Any:
        """Os registros de cada mês, do mais novo para o mais velho, já em ordem: a data maior antes, e no empate a chave menor."""
        for f in self._meses.values():
            f.close()
        for mes in sorted(self._meses, reverse=True):
            caminho, registros = self.pasta / f"{mes}.mes", []
            with open(caminho, "rb") as f:
                while True:
                    try:
                        registros.append(marshal.load(f))
                    except EOFError:
                        break
            caminho.unlink()
            registros.sort(key=lambda r: r[1])
            registros.sort(key=lambda r: r[0], reverse=True)
            yield registros


# ---------- 3. os dois arquivos ----------

def _por_palavra(palavras: array, publicacoes: array, quantas: int) -> tuple[np.ndarray, np.ndarray]:
    """(onde começa cada palavra, as publicações de cada uma em ordem crescente)."""
    w, d = np.frombuffer(palavras, np.uint32), np.frombuffer(publicacoes, np.uint32)
    ini = np.concatenate(([0], np.cumsum(np.bincount(w, minlength=quantas)))) if len(w) else np.zeros(quantas + 1, np.int64)
    return ini, d[np.argsort(w, kind="stable")]


def _numero_da_compra(c: dict[str, Any]) -> int:
    """A identidade da compra (a mesma de busca.buscar), em 64 bits."""
    chave = c["chave_compra"] if c["etapa"] == "contrato" else c["chave_origem"]
    return int.from_bytes(hashlib.blake2b(f"{c['fonte']}|{chave or c['chave_origem']}".encode(), digest_size=8).digest(), "little")


def gravar(separa: Separa, destino: Path, *, n: int, comuns: dict[str, float], versao: str, lido_em: str, primeiro_ano: int) -> dict[str, Any]:
    pasta = destino / versao
    pasta.mkdir(parents=True, exist_ok=True)
    grupo, compra, vez, textos_ini = bytearray(), array("Q"), array("H"), array("Q", [0])
    pares_w, pares_d, menos_w, menos_d, mais_w, mais_d = (array("I") for _ in range(6))
    dias: list[list[int]] = []
    doc = 0
    juntos: list[Any] = []
    with open(pasta / ind.TEXTOS, "wb") as textos:
        def fecha_o_grupo() -> None:
            textos.write(zlib.compress(json.dumps(juntos, ensure_ascii=False, separators=(",", ":")).encode(), 6))
            textos_ini.append(textos.tell())
            juntos.clear()

        for registros in separa.meses():
            do_dia: dict[str, list[int]] = {}
            chaves = [r[1] for r in registros]
            for i, (data, _chave, campos, formas, menos, mais) in enumerate(registros):
                c = dict(zip(ind.CAMPOS, campos))
                g = busca._grupo(c)
                grupo.append((busca.GRUPOS.index(g) + 1 if g else 0) + (ind.E_CONTRATO if c["etapa"] == "contrato" else 0)
                             + (ind.E_COMPRA if c["etapa"] == "compra" else 0))
                compra.append(_numero_da_compra(c))
                if data[:10] not in do_dia:
                    do_dia[data[:10]] = []
                    dias.append([int(data[:10].replace("-", "")), doc])
                do_dia[data[:10]].append(i)
                f = array("I")
                f.frombytes(formas)
                pares_w.extend(f)
                pares_d.extend([doc] * len(f))
                for lista, w, d in ((menos, menos_w, menos_d), (mais, mais_w, mais_d)):
                    for p in lista:
                        w.append(separa.radicais[p])
                        d.append(doc)
                juntos.append(campos)
                doc += 1
                if len(juntos) == ind.TEXTOS_POR_GRUPO:
                    fecha_o_grupo()
            # O desempate da resposta é pelo dia e depois pela chave, e a ordem do arquivo é pela hora: a vez da chave dentro do dia vai à parte.
            no_mes = [0] * len(registros)
            for posicoes in do_dia.values():
                for v, i in enumerate(sorted(posicoes, key=chaves.__getitem__)):
                    no_mes[i] = v
            vez.extend(no_mes)
        if juntos:
            fecha_o_grupo()
    blocos = doc // ind.BLOCO + 1

    # As fichas, na ordem alfabética das palavras, cada uma com as formas que dão nela.
    formas, radicais = list(separa.formas), list(separa.radicais)
    for f in formas:   # a forma cujo radical o Postgres nunca guardou como palavra também precisa de ficha
        r = separa._radical_da_forma.get(f)
        if r and r not in separa.radicais:
            radicais.append(r)
            separa.radicais[r]
    separa.vezes.extend([0] * (len(radicais) - len(separa.vezes)))
    f_ini, f_doc = _por_palavra(pares_w, pares_d, len(formas))
    menos_ini, menos_doc = _por_palavra(menos_w, menos_d, len(radicais))
    mais_ini, mais_doc = _por_palavra(mais_w, mais_d, len(radicais))
    del pares_w, pares_d
    do_radical: dict[str, list[int]] = {}
    for i, f in enumerate(formas):
        r = separa._radical_da_forma.get(f)
        if r:
            do_radical.setdefault(r, []).append(i)
    ordem = sorted(range(len(radicais)), key=lambda i: radicais[i].encode())
    fichas_ini = np.zeros(len(ordem) + 1, np.uint64)
    provisorio = pasta / "fichas"
    with open(provisorio, "wb") as saida:
        for k, i in enumerate(ordem):
            listas = [(formas[j], f_doc[f_ini[j]:f_ini[j + 1]]) for j in do_radical.get(radicais[i], ())]
            for nome, ini, docs in ((ind.SEM_A_PALAVRA, menos_ini, menos_doc), (ind.SO_A_PALAVRA, mais_ini, mais_doc)):
                if ini[i + 1] > ini[i]:
                    listas.append((nome, docs[ini[i]:ini[i + 1]]))
            if listas:
                saida.write(ind.ficha_em_bytes(listas, blocos))
            fichas_ini[k + 1] = saida.tell()
    em_bytes = [radicais[i].encode() for i in ordem]
    colunas = {
        "palavras": np.frombuffer(b"".join(em_bytes), np.uint8), "palavras_ini": np.cumsum([0, *map(len, em_bytes)]),
        "fichas_ini": fichas_ini, "frequencia": np.frombuffer(separa.vezes, np.uint64)[ordem], "grupo": np.frombuffer(bytes(grupo), np.uint8),
        "compra": np.unique(np.frombuffer(compra, np.uint64), return_inverse=True)[1].reshape(-1), "vez_no_dia": np.frombuffer(vez, np.uint16),
        "textos_ini": np.frombuffer(textos_ini, np.uint64)}
    secoes, p = {}, 0
    for nome, tipo in ind.SECOES:
        p += -p % 8
        secoes[nome] = [p, len(colunas[nome])]
        p += len(colunas[nome]) * np.dtype(tipo).itemsize
    fixa = p + -p % 8
    colunas["fichas_ini"] = fichas_ini + np.uint64(fixa)
    with open(pasta / ind.INDICE, "wb") as saida:
        for nome, tipo in ind.SECOES:
            saida.write(b"\0" * (secoes[nome][0] - saida.tell()) + colunas[nome].astype(tipo).tobytes())
        saida.write(b"\0" * (fixa - saida.tell()))
        with open(provisorio, "rb") as f:
            shutil.copyfileobj(f, saida, 1 << 20)
    provisorio.unlink()
    ponteiro = {"formato": ind.FORMATO, "versao": versao, "lido_em": lido_em, "primeiro_ano": primeiro_ano,
                "linhas": n if n >= busca.TABELA_PEQUENA else separa.linhas, "publicacoes": doc, "fixa": fixa, "secoes": secoes, "dias": dias,
                "comuns": comuns if n > 0 else {}, "bytes": {a: (pasta / a).stat().st_size for a in (ind.INDICE, ind.TEXTOS)}}
    (destino / ind.PONTEIRO).write_text(json.dumps(ponteiro, separators=(",", ":")), encoding="utf-8")
    return ponteiro


# ---------- a noite inteira ----------

def montar(con: Any, destino: Path, *, ritmo_mb_s: float = RITMO_MB_S, dormir: Callable[[float], None] = time.sleep,
           primeiro_ano: int = busca.PRIMEIRO_ANO) -> dict[str, Any]:
    """Lê o banco pela conexão psycopg dada (linhas em tupla, em autocommit) e grava os três arquivos em destino."""
    t0 = time.perf_counter()
    agora = dt.datetime.now(dt.timezone.utc)
    medida: dict[str, Any] = {}
    destino.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destino) as meses:
        separa = Separa(Path(meses), primeiro_ano, f"{agora.year + 1}-01-01")
        con.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        try:
            n, comuns = as_palavras_comuns(con)
            for linhas in ler_a_tabela(con, ritmo_mb_s=ritmo_mb_s, dormir=dormir, medida=medida):
                separa.recebe(linhas)
        finally:
            con.execute("ROLLBACK")
        t1 = time.perf_counter()
        ponteiro = gravar(separa, destino, n=n, comuns=comuns, versao=agora.strftime("%Y%m%dT%H%M%SZ"),
                          lido_em=agora.isoformat(timespec="seconds"), primeiro_ano=primeiro_ano)
    return {"versao": ponteiro["versao"], "linhas_lidas": separa.linhas, "publicacoes": ponteiro["publicacoes"], "palavras": len(separa.radicais),
            "leitura": {k: round(v, 2) if isinstance(v, float) else v for k, v in medida.items()}, "leitura_s": round(t1 - t0, 1),
            "gravacao_s": round(time.perf_counter() - t1, 1), "bytes": ponteiro["bytes"], "parte_fixa_bytes": ponteiro["fixa"]}


def conferir(destino: Path, anterior: dict[str, Any] | None) -> None:
    """O índice novo abre, responde a uma busca e não encolheu."""
    ix = ind.Indice(ind.FonteEmPasta(destino))
    if anterior and ix.publicacoes < MINIMO_DA_ANTERIOR * anterior["publicacoes"]:
        raise MontagemRecusada(f"o indice novo tem {ix.publicacoes} publicacoes, e o anterior tem {anterior['publicacoes']}")
    if not ix.publicacoes or not ind.buscar(ix, objeto=PEDIDO_DE_TESTE)["compras"]:
        raise MontagemRecusada("o indice novo nao achou nada no pedido de teste")


def publicar(s3: Any, balde: str, destino: Path, pasta: str = ind.PASTA_NO_BALDE) -> dict[str, Any]:
    """Sobe a versão nova, troca o ponteiro e apaga as versões velhas. s3 é o cliente do boto3."""
    def lista() -> list[str]:
        r = s3.list_objects_v2(Bucket=balde, Prefix=f"{pasta}/", MaxKeys=1000)
        return [o["Key"] for o in r.get("Contents", [])]

    ponteiro = json.loads((destino / ind.PONTEIRO).read_text(encoding="utf-8"))
    anterior = json.loads(s3.get_object(Bucket=balde, Key=f"{pasta}/{ind.PONTEIRO}")["Body"].read()) if f"{pasta}/{ind.PONTEIRO}" in lista() else None
    conferir(destino, anterior)
    for arquivo in (ind.INDICE, ind.TEXTOS):
        s3.upload_file(str(destino / ponteiro["versao"] / arquivo), balde, f"{pasta}/{ponteiro['versao']}/{arquivo}")
    s3.put_object(Bucket=balde, Key=f"{pasta}/{ind.PONTEIRO}", Body=(destino / ind.PONTEIRO).read_bytes(), ContentType="application/json")
    versoes = sorted({k.split("/")[1] for k in lista() if k.count("/") == 2}, reverse=True)
    velhas = [v for v in versoes if v < ponteiro["versao"]][GUARDA:]
    for v in velhas:
        for arquivo in (ind.INDICE, ind.TEXTOS):
            s3.delete_object(Bucket=balde, Key=f"{pasta}/{v}/{arquivo}")
    return {"no_ar": ponteiro["versao"], "anterior": anterior and anterior["versao"], "apagadas": velhas}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="monta o indice da busca de compras de outros orgaos")
    parser.add_argument("--saida", help="grava nesta pasta e nao sobe nada (sem ela, sobe ao deposito de CARGA_BALDE)")
    parser.add_argument("--ritmo", type=float, default=RITMO_MB_S, help="MB por segundo lidos do banco, no maximo")
    args = parser.parse_args(argv)
    url, balde = os.environ.get(VARIAVEL_DO_BANCO, ""), os.environ.get(VARIAVEL_DO_BALDE, "")
    if not url or not (args.saida or balde):
        print(json.dumps({"indice_de_fora": "nao_rodou", "motivo": f"falta {VARIAVEL_DO_BANCO}, ou {VARIAVEL_DO_BALDE} sem --saida"}), flush=True)
        return 2
    import psycopg
    with tempfile.TemporaryDirectory() as provisoria:
        destino = Path(args.saida or provisoria)
        with psycopg.connect(url, autocommit=True, connect_timeout=10, application_name="indice-de-fora",
                             options="-c default_transaction_read_only=on -c statement_timeout=120000") as con:
            resumo = montar(con, destino, ritmo_mb_s=args.ritmo)
        if not args.saida:
            import boto3
            resumo["deposito"] = publicar(boto3.client("s3"), balde, destino)
    print(json.dumps({"indice_de_fora": resumo}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
