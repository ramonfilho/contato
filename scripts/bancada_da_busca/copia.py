"""A cópia da base do piloto no Postgres do Mac, num banco só dela, com a data no nome, e a conferência que diz se ela serve.

Para que serve: medir uma versão contra a base do dia sem tocar na do ar. Em 24/12/2026 uma cópia feita à mão tinha o texto de outra compra em 461 das 704, e
os números saíram errados. Esta confere a si mesma, e a bancada só mede numa cópia conferida.
O que consome: a função do banco do piloto, com o perfil agentes, uma chamada por vez, e só as operações de SO_LEITURA.
Como se prova: tests/test_bancada_da_busca.py, com um banco de mentira no lugar do ar, e com o texto trocado de propósito.

Entrada, em JSON pela entrada padrão: "codigo" (a pasta do commit que está no ar, de onde vêm as migrações e o cadastro), "banco" (o endereço da cópia),
"commit" e "segundos" (quanto pode rodar agora).
O que acontece:
1- Lê as compras, as leituras e os documentos, em páginas, e a lista de órgãos da prefeitura.
2- Lê as partes de cada compra que tem documento, pela chave dela. A resposta tem de vir com a mesma chave, e o resumo (md5) de cada parte é anotado na
   chegada. O texto inteiro do documento não sai do ar por nenhuma operação: ele é refeito das páginas das partes, que cobrem o documento todo. A página
   dividida entre duas partes chega em dois pedaços, um em cada uma, e os dois são emendados. A página em branco do fim do arquivo não vem em parte nenhuma, e
   fica fora. O texto que o ar
   guarda sem partes entra vazio, para a contagem de documentos, que decide o peso das palavras, ser a mesma. O CPF já vem coberto.
3- Calcula os vetores das compras com o modelo da nuvem (vetores.py), e tira os das compras que no ar ainda não têm vetor.
4- Limpa as tabelas, como o Postgres do ar já fez com as dele (arrumar), para o tempo não depender de há quanto tempo a cópia foi feita.
5- Junta as publicações que são a mesma compra (juntar_publicacoes), pela regra da página do commit que está no ar, e guarda a junção na cópia. Ela é a base de
   toda conta de acerto feita aqui, para nenhuma versão medida dizer ela mesma o que é a mesma compra.
6- Confere (conferir): o tamanho de cada documento contra a soma dos pedaços das partes, o tamanho e a soma de conferência de cada documento contra o
   banco do ar (documentos_da_compra.somas_dos_textos, e, enquanto o ar não tiver essa operação, só os documentos que leitura_de_imagem.saidas mostra), a contagem de cada tabela contra o ar, as linhas das compras lidas de novo no fim, o resumo de todas as partes contra o anotado na
   chegada, uma amostra dos textos lida de novo do ar, se o documento cita o número da própria compra, e se a lista de compras parecidas sai igual à da função
   do ar.
O que já foi copiado fica, e chamar de novo continua de onde parou.
Saída: uma linha de JSON com cada conferência. Só com todas certas a ficha da cópia ganha "conferida".
"""
from __future__ import annotations

import hashlib
import itertools
import json
import random
import re
import sys
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

FUNCAO, PERFIL, REGIAO = "carga-mapa-compras-banco", "agentes", "us-east-1"
SO_LEITURA = frozenset((
    "leitura.pagina", "orgaos_do_cliente.listar", "partes_do_documento_da_compra.buscar", "documentos_da_compra.contar", "documentos_da_compra.textos_sem_partes",
    "vetor_de_sentido.pendentes", "compras_para_escolher.candidatas",
    "documentos_da_compra.somas_dos_textos", "leitura_de_imagem.saidas"))
TABELAS = {"compras": "compra_publicada_do_orgao", "leituras_de_documentos": "leitura_de_documentos_da_compra", "documentos": "documento_da_compra"}
FORMATO = 2                             # a cópia de formato antigo não serve: o 1, de 24/12/2026 às 17:10, não tinha a junção das publicações
USUARIO_DO_AR = 1                       # o usuário central do cadastro. As operações que o pedem só conferem que ele existe
USUARIO_DA_COPIA = "central@bancada.invalid"
GRAVADORES = 3
AMOSTRA = 40
CONFERENCIA_S = 60                      # quanto a conferência leva. Ela não começa quando falta menos que isso para o fim da chamada
PEDIDOS_CONTRA_O_AR = 6
FOLGA_DA_NOTA = 0.0005                  # o vetor do Mac e o da nuvem diferem na sexta casa, e duas compras com a mesma nota podem trocar de lugar
CITA_O_PROPRIO = 0.70                   # em 19/12/2026, 86% das compras tinham documento com o número delas, e 10% com o número de outra sorteada
_TABELAS_DA_BANCADA = """
CREATE TABLE IF NOT EXISTS bancada_ficha (chave TEXT PRIMARY KEY, valor JSONB NOT NULL);
CREATE TABLE IF NOT EXISTS bancada_compra_lida (chave_compra TEXT PRIMARY KEY, partes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS bancada_mesma_compra (chave_compra TEXT PRIMARY KEY, compra TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bancada_parte_recebida (chave_compra TEXT NOT NULL, sequencial_documento INTEGER NOT NULL, ordem INTEGER NOT NULL, md5 TEXT NOT NULL,
  PRIMARY KEY (chave_compra, sequencial_documento, ordem));
"""


class CopiaErrada(RuntimeError):
    """A cópia não foi feita, ou não confere com o ar. A mensagem não traz texto de documento."""


# ------------------------------------------------------------------------------------------------------------------------ a leitura do ar

def pela_aws() -> Callable[[dict[str, Any]], dict[str, Any]]:
    import boto3
    from botocore.config import Config
    cliente = boto3.Session(profile_name=PERFIL, region_name=REGIAO).client(
        "lambda", config=Config(connect_timeout=10, read_timeout=90, retries={"max_attempts": 3, "mode": "standard"}))

    def invocar(evento: dict[str, Any]) -> dict[str, Any]:
        r = cliente.invoke(FunctionName=FUNCAO, Payload=json.dumps(evento).encode())
        dado = json.loads(r["Payload"].read())
        return {"ok": False, "erro": str((dado or {}).get("errorType"))} if r.get("FunctionError") else dado
    return invocar


class Ar:
    """A base do ar. Operação fora de SO_LEITURA nem sai daqui."""

    def __init__(self, invocar: Callable[[dict[str, Any]], dict[str, Any]]):
        self._invocar, self.chamadas = invocar, 0

    def __call__(self, op: str, **campos: Any) -> Any:
        if op not in SO_LEITURA:
            raise CopiaErrada(f"{op} não está na lista das operações que só leem")
        self.chamadas += 1
        r = self._invocar({"op": op, **campos})
        if not isinstance(r, dict) or r.get("ok") is not True:
            raise CopiaErrada(f"o ar recusou {op}: {str((r or {}).get('erro'))[:200]}")
        return r["resultado"]

    def paginas(self, conjunto: str) -> Iterator[list[dict[str, Any]]]:
        depois = None
        while True:
            r = self("leitura.pagina", conjunto=conjunto, limite=500, **({"depois_de": depois} if depois else {}))
            yield r["linhas"]
            depois = r["proxima"]
            if depois is None:
                return

    def partes(self, chave: str) -> list[dict[str, Any]]:
        """As partes de uma compra. A que passa do tamanho de uma resposta da função é lida documento por documento."""
        try:
            respostas = [self("partes_do_documento_da_compra.buscar", usuario_id=USUARIO_DO_AR, chave_compra=chave)]
        except CopiaErrada as erro:
            if "ResponseSizeTooLarge" not in str(erro):
                raise
            sem_texto = self("partes_do_documento_da_compra.buscar", usuario_id=USUARIO_DO_AR, chave_compra=chave, com_texto=False)["partes"]
            respostas = [self("partes_do_documento_da_compra.buscar", usuario_id=USUARIO_DO_AR, chave_compra=chave, sequencial_documento=s)
                         for s in sorted({p["sequencial_documento"] for p in sem_texto})]
        if any(r["chave_compra"] != chave for r in respostas):
            raise CopiaErrada("o ar respondeu com as partes de outra compra")
        return [p for r in respostas for p in r["partes"]]


# ------------------------------------------------------------------------------------------------------------------------------- a cópia

def texto_do_documento(partes: list[dict[str, Any]]) -> tuple[str, bool]:
    """(o texto inteiro do documento, se todas as páginas vieram). As partes vêm na ordem. A página dividida entre duas traz em cada uma só o pedaço dela
    (partes_do_documento_da_compra.texto_da_parte), e os pedaços são emendados."""
    paginas: dict[int, str] = {}
    inteiro = True
    for p in partes:
        pedacos = p["texto"].split("\f")
        inteiro &= len(pedacos) == p["pagina_final"] - p["pagina_inicial"] + 1
        for i, pagina in enumerate(pedacos):
            numero = p["pagina_inicial"] + i
            paginas[numero] = paginas.get(numero, "") + pagina
    ultima = max(paginas, default=0)
    return "\f".join(paginas.get(n, "") for n in range(1, ultima + 1)), inteiro and len(paginas) == ultima


def _inserir(con: Any, tabela: str, linhas: list[dict[str, Any]]) -> None:
    if linhas:
        colunas = list(linhas[0])
        with con.cursor() as c:
            c.executemany(f"INSERT INTO {tabela} ({', '.join(colunas)}) VALUES ({', '.join(['%s'] * len(colunas))}) ON CONFLICT DO NOTHING", [[linha[k] for k in colunas] for linha in linhas])


def anotar(con: Any, chave: str, valor: Any) -> None:
    con.execute("INSERT INTO bancada_ficha (chave, valor) VALUES (%s, %s::jsonb) ON CONFLICT (chave) DO UPDATE SET valor = EXCLUDED.valor", (chave, json.dumps(valor)))


def ficha(con: Any) -> dict[str, Any]:
    return {linha[0]: linha[1] for linha in con.execute("SELECT chave, valor FROM bancada_ficha").fetchall()}


def impressao(con: Any) -> str:
    """O resumo de tudo o que a busca lê da cópia. Ele é guardado na conferência, e cada medida o refaz: cópia mexida depois não serve."""
    return con.execute(
        "SELECT md5(string_agg(x, ',' ORDER BY x)) FROM ("
        "SELECT 'c' || chave_origem || md5(concat_ws('|', objeto, cnpj_orgao, unidade, numero_da_compra, ano_da_compra, processo, modalidade_nome, registro_preco)) AS x FROM compra_publicada_do_orgao "
        "UNION ALL SELECT 'd' || chave_compra || ':' || sequencial_documento || coalesce(esfera, '') FROM documento_da_compra "
        "UNION ALL SELECT 'p' || chave_compra || ':' || sequencial_documento || ':' || ordem || tipo || separacao || vigente || md5(texto) FROM parte_do_documento_da_compra "
        "UNION ALL SELECT 't' || chave_compra || ':' || sequencial_documento || md5(texto) FROM texto_do_documento_da_compra "
        "UNION ALL SELECT 'v' || chave_compra || modelo || dimensoes || hash_do_texto || md5(vetor) FROM vetor_de_sentido_da_compra "
        "UNION ALL SELECT 'm' || chave_compra || compra FROM bancada_mesma_compra "
        "UNION ALL SELECT 'o' || cnpj || situacao || coalesce(esfera, '') FROM orgao_do_cliente) y").fetchone()[0]


def resumo_das_linhas(linhas: list[dict[str, Any]]) -> str:
    return hashlib.md5("\n".join(sorted(json.dumps(linha, sort_keys=True, ensure_ascii=False) for linha in linhas)).encode(), usedforsecurity=False).hexdigest()


def juntar_publicacoes(con: Any) -> int:
    """Grava, para cada publicação, a compra dela, pela regra que a página do ar usa para juntar a republicação. Devolve quantas compras são. A regra compara as
    publicações duas a duas, e quem se liga a uma terceira é da mesma compra também."""
    from contato import base_de_leitura, compras_para_escolher
    try:
        identidade, mesma_compra = base_de_leitura._mesma_compra, compras_para_escolher.mesma_compra
    except AttributeError as erro:
        raise CopiaErrada(f"a página do ar não tem mais a regra que junta as publicações ({erro.name}): ajuste juntar_publicacoes") from None
    por_orgao: dict[str, list[dict[str, Any]]] = {}
    for linha in con.execute("SELECT * FROM compra_publicada_do_orgao ORDER BY chave_origem").fetchall():
        por_orgao.setdefault(linha["cnpj_orgao"], []).append(dict(linha))
    compra_de: dict[str, str] = {}

    def primeira(chave: str) -> str:
        while compra_de[chave] != chave:
            chave = compra_de[chave]
        return chave
    for compras in por_orgao.values():
        for i, compra in enumerate(compras):
            compra_de[compra["chave_origem"]] = compra["chave_origem"]
            for outra in compras[:i]:
                if identidade(compra) == identidade(outra) or mesma_compra(compra, outra):
                    a, b = sorted((primeira(compra["chave_origem"]), primeira(outra["chave_origem"])))
                    compra_de[b] = a
    con.execute("DELETE FROM bancada_mesma_compra")
    _inserir(con, "bancada_mesma_compra", [{"chave_compra": chave, "compra": primeira(chave)} for chave in sorted(compra_de)])
    return len({primeira(chave) for chave in compra_de})


_TABELAS_DA_COPIA = "FROM pg_class c JOIN pg_stat_user_tables s ON s.relid = c.oid WHERE c.relkind = 'r' AND s.schemaname = current_schema()"


def arrumar(con: Any) -> None:
    """Limpa as tabelas e refaz as estatísticas. Depois de uma carga grande, o índice das palavras fica com as linhas novas numa fila, e toda busca percorre a
    fila. Em 24/12/2026 o preparo do lote 17 levou 60 ms na cópia recém-feita e 15 ms na mesma cópia depois da limpeza."""
    tabelas = con.execute(f"SELECT quote_ident(c.relname) {_TABELAS_DA_COPIA} ORDER BY 1").fetchall()
    con.execute(f"VACUUM (ANALYZE) {', '.join(linha[0] for linha in tabelas)}")


def juncao(con: Any) -> dict[str, str]:
    """{publicação: a compra dela}, da base do dia."""
    return {linha[0]: linha[1] for linha in con.execute("SELECT chave_compra, compra FROM bancada_mesma_compra").fetchall()}


def com_documento(con: Any) -> set[str]:
    """As publicações da prefeitura com documento lido. São as que a busca pode mostrar."""
    return {linha[0] for linha in con.execute(
        "SELECT c.chave_origem FROM compra_publicada_do_orgao c JOIN orgao_do_cliente o ON o.cnpj = c.cnpj_orgao AND o.situacao = 'incluido' "
        "JOIN bancada_compra_lida l ON l.chave_compra = c.chave_origem AND l.partes > 0").fetchall()}


def _orgaos_do_ar(con: Any, do_ar: set[str], dia: str) -> None:
    """A lista de órgãos nasce das migrações. Aqui ela fica com os mesmos órgãos incluídos que o ar tem hoje."""
    daqui = {linha[0] for linha in con.execute("SELECT cnpj FROM orgao_do_cliente WHERE situacao = 'incluido'").fetchall()}
    con.execute("UPDATE orgao_do_cliente SET situacao = 'excecao' WHERE cnpj = ANY(%s)", (sorted(daqui - do_ar),))
    for cnpj in sorted(do_ar - daqui):
        con.execute("INSERT INTO orgao_do_cliente (cnpj, situacao, motivo, origem, esfera, decidido_em) VALUES (%s, 'incluido', 'incluido no ar', 'pessoa', 'M', %s) "
                    "ON CONFLICT (cnpj) DO UPDATE SET situacao = 'incluido', esfera = coalesce(orgao_do_cliente.esfera, 'M')", (cnpj, dia))


def _guardar_a_compra(con: Any, chave: str, partes: list[dict[str, Any]], agora: str) -> None:
    with con.transaction():
        _inserir(con, "bancada_parte_recebida", [{"chave_compra": chave, "sequencial_documento": p["sequencial_documento"], "ordem": p["ordem"],
                                                  "md5": hashlib.md5(p["texto"].encode(), usedforsecurity=False).hexdigest()} for p in partes])
        for sequencial, grupo in itertools.groupby(sorted(partes, key=lambda p: (p["sequencial_documento"], p["ordem"])), key=lambda p: p["sequencial_documento"]):
            do_documento = list(grupo)
            texto, inteiro = texto_do_documento(do_documento)
            _inserir(con, "texto_do_documento_da_compra", [{"chave_compra": chave, "sequencial_documento": sequencial, "texto": texto, "caracteres": len(texto),
                                                            "truncado": not inteiro, "gravado_em": agora}])
            _inserir(con, "parte_do_documento_da_compra", [{
                "chave_compra": chave, "sequencial_documento": sequencial, **{k: p[k] for k in (
                    "ordem", "tipo", "pagina_inicial", "pagina_final", "titulo", "separacao", "motivo", "texto", "versao_da_regra")}, "gravado_em": agora} for p in do_documento])
        con.execute("INSERT INTO bancada_compra_lida (chave_compra, partes) VALUES (%s, %s)", (chave, len(partes)))


def montar(con: Any, ar: Ar, abrir_outra: Callable[[], Any], ate: float, diz: Callable[[str], None] = lambda _: None) -> bool:
    """Copia o que falta. Devolve se acabou: falso quando o tempo desta chamada terminou antes."""
    from contato import acesso_do_piloto, db
    con.execute(_TABELAS_DA_BANCADA)
    agora, feito = db.agora_iso(), ficha(con)
    if "tabelas" not in feito:
        anotar(con, "contagem_antes", ar("documentos_da_compra.contar"))
        acesso_do_piloto.semear_cadastro(con, acesso_do_piloto.carregar_cadastro())
        acesso_do_piloto.criar_usuario(con, prefeitura="contagem", email=USUARIO_DA_COPIA, nome="Bancada", papel="central", senha_clara=hashlib.sha256(agora.encode()).hexdigest())
        _orgaos_do_ar(con, set(ar("orgaos_do_cliente.listar")["cnpjs"]), agora[:10])
        lidas, resumos = {}, {}
        for conjunto, tabela in TABELAS.items():
            chegaram = [linha for linhas in ar.paginas(conjunto) for linha in linhas]
            for i in range(0, len(chegaram), 500):
                _inserir(con, tabela, chegaram[i:i + 500])
            lidas[conjunto], resumos[conjunto] = len(chegaram), resumo_das_linhas(chegaram)
        con.execute("UPDATE documento_da_compra d SET esfera = esfera_por_extenso(o.esfera) FROM compra_publicada_do_orgao c JOIN orgao_do_cliente o ON o.cnpj = c.cnpj_orgao "
                    "WHERE c.chave_origem = d.chave_compra")
        anotar(con, "resumos", resumos)
        anotar(con, "tabelas", lidas)
        diz(f"compras, leituras e documentos: {lidas}")
    faltam = [linha[0] for linha in con.execute(
        "SELECT DISTINCT chave_compra FROM documento_da_compra WHERE chave_compra NOT IN (SELECT chave_compra FROM bancada_compra_lida) ORDER BY 1").fetchall()]
    da_linha, na_fila, falhas = threading.local(), threading.BoundedSemaphore(4 * GRAVADORES), []

    def gravar(chave: str, partes: list[dict[str, Any]]) -> None:
        try:
            if not hasattr(da_linha, "con"):
                da_linha.con = abrir_outra()
            _guardar_a_compra(da_linha.con, chave, partes, agora)
        except Exception as erro:  # noqa: BLE001 - o erro de gravação sai depois, sem o texto
            falhas.append(f"{chave}: {type(erro).__name__}")
        finally:
            na_fila.release()
    with ThreadPoolExecutor(GRAVADORES) as fila:
        for i, chave in enumerate(faltam, 1):
            if time.time() > ate or falhas:
                break
            partes = ar.partes(chave)
            na_fila.acquire()
            fila.submit(gravar, chave, partes)
            if i % 100 == 0:
                diz(f"{i} de {len(faltam)} compras com documento lidas")
    if falhas:
        raise CopiaErrada(f"{len(falhas)} compras não foram gravadas: {', '.join(falhas[:3])}")
    if con.execute("SELECT count(*) FROM bancada_compra_lida").fetchone()[0] < con.execute("SELECT count(DISTINCT chave_compra) FROM documento_da_compra").fetchone()[0]:
        return False
    if "sem_partes" not in ficha(con):
        sem = ar("documentos_da_compra.textos_sem_partes")
        if sem["total"] != sem["devolvidos"]:
            raise CopiaErrada(f"o ar tem {sem['total']} textos sem partes e listou {sem['devolvidos']}")
        _inserir(con, "texto_do_documento_da_compra", [{"chave_compra": t["chave_compra"], "sequencial_documento": t["sequencial_documento"], "texto": "", "caracteres": t["caracteres"],
                                                        "gravado_em": agora} for t in sem["textos"]])
        anotar(con, "sem_partes", sem["total"])
    return True


def pendentes_no_ar(ar: Ar) -> list[str]:
    """As compras que no ar ainda não têm o vetor de hoje. A busca de lá as acha só pelas palavras."""
    chaves: list[str] = []
    while True:
        r = ar("vetor_de_sentido.pendentes", limite=100, **({"depois_de": chaves[-1]} if chaves else {}))
        if not r["compras"]:
            return chaves
        chaves += [c["chave_compra"] for c in r["compras"]]


# -------------------------------------------------------------------------------------------------------------------------- a conferência

def numeros_da_compra(compra: dict[str, Any]) -> list[tuple[str, str]]:
    """O número do processo e o da compra, com o ano, sem zero à esquerda: "061/2024" e "44" de 2026 dão [("61", "2024"), ("44", "2026")]."""
    saida = []
    for campo in ("processo", "numero_da_compra"):
        achado = re.match(r"\D*0*(\d+)(?:\s*[/.\-]\s*(\d{4}))?", str(compra[campo] or ""))
        if achado:
            saida.append((achado[1], achado[2] or str(compra["ano_da_compra"])))
    return saida


def cita(texto: str, numeros: list[tuple[str, str]]) -> bool:
    return any(re.search(rf"(?<!\d)0*{n}\s*/\s*(?:{ano}|{ano[2:]})(?!\d)", texto) for n, ano in numeros)


def soma(texto: str) -> str:
    """A soma de conferência que a função do ar também faz (documentos_da_compra.soma_do_texto): o algarismo e a bolinha do CPF coberto contam igual,
    porque o texto chega à cópia já coberto."""
    return hashlib.md5(re.sub(r"[\d•]", "#", texto).encode(), usedforsecurity=False).hexdigest()


def documentos_diferentes(con: Any, ar: Ar) -> tuple[int, int, int]:
    """(documentos com partes na cópia, quantos foram conferidos contra o banco, quantos diferem dele no tamanho ou na soma).

    O ar que tem documentos_da_compra.somas_dos_textos confere todos. O que ainda não tem só mostra o tamanho e o md5 do texto cru dos arquivos que passaram
    pela leitura de imagem: neles o md5 vale quando não há CPF coberto, e a página em branco do fim (um \f a mais no banco) não conta como diferença."""
    daqui = {(linha[0], linha[1]): linha[2] for linha in con.execute(
        "SELECT t.chave_compra, t.sequencial_documento, t.texto FROM texto_do_documento_da_compra t WHERE EXISTS (SELECT 1 FROM parte_do_documento_da_compra p "
        "WHERE p.chave_compra = t.chave_compra AND p.sequencial_documento = t.sequencial_documento AND p.vigente)").fetchall()}
    la: dict[tuple[str, int], tuple[int, str]] = {}
    try:
        depois = None
        while True:
            r = ar("documentos_da_compra.somas_dos_textos", **({"depois_de": depois} if depois else {}))
            la.update({(t["chave_compra"], t["sequencial_documento"]): (t["caracteres"], t["md5"]) for t in r["textos"]})
            depois = r["proxima"]
            if depois is None:
                break
    except CopiaErrada as erro:
        if "somas_dos_textos' fora de" not in str(erro):
            raise
    else:
        diferem = sum(k not in daqui or (len(daqui[k]), soma(daqui[k])) != la.get(k) for k in daqui.keys() | la.keys())
        return len(daqui), len(daqui.keys() | la.keys()), diferem
    conferidos = diferem = 0
    for d in ar("leitura_de_imagem.saidas", limite=500)["documentos"]:
        chave, do_ar = (d["chave_compra"], d["sequencial_documento"]), d["texto"]
        if do_ar is None or chave not in daqui:
            continue
        texto, conferidos = daqui[chave], conferidos + 1
        com_o_fim = texto + "\f" * (do_ar["caracteres"] - len(texto))
        diferem += do_ar["caracteres"] - len(texto) not in (0, 1) or ("•" not in texto and hashlib.md5(com_o_fim.encode(), usedforsecurity=False).hexdigest() != do_ar["md5"])
    return len(daqui), conferidos, diferem


def conferir(con: Any, ar: Ar, pendentes: list[str], listas: list[tuple[list, list]] | None = None) -> list[dict[str, Any]]:
    """Cada conferência com o que o ar diz, o que a cópia tem e se bate. `listas` são as compras parecidas dos mesmos pedidos, no ar e na cópia."""
    itens: list[dict[str, Any]] = []
    um = lambda sql, *p: con.execute(sql, p).fetchone()[0]

    def item(o_que: str, no_ar: Any, na_copia: Any, bate: bool | None = None) -> None:
        itens.append({"o_que": o_que, "no_ar": no_ar, "na_copia": na_copia, "bate": no_ar == na_copia if bate is None else bate})
    feito, agora = ficha(con), ar("documentos_da_compra.contar")
    item("a base do ar não mudou durante a cópia", {k: agora[k] for k in ("compras", "textos", "partes_vigentes")}, {k: feito["contagem_antes"][k] for k in ("compras", "textos", "partes_vigentes")},
         agora == feito["contagem_antes"])
    for conjunto, tabela in TABELAS.items():
        item(f"linhas de {tabela}", feito["tabelas"][conjunto], um(f"SELECT count(*) FROM {tabela}"))
    # o objeto que muda no ar durante a cópia não muda contagem nenhuma
    iguais = [resumo_das_linhas([linha for linhas in ar.paginas(conjunto) for linha in linhas]) == feito["resumos"][conjunto] for conjunto in TABELAS]
    item("tabelas lidas de novo no fim, com as mesmas linhas da chegada", len(TABELAS), sum(iguais))
    item("publicações com a compra delas na junção", um("SELECT count(*) FROM compra_publicada_do_orgao"), um("SELECT count(*) FROM bancada_mesma_compra"))
    item("tabelas limpas depois da carga, como as do ar", um(f"SELECT count(*) {_TABELAS_DA_COPIA}"), um(f"SELECT count(*) {_TABELAS_DA_COPIA} AND s.last_vacuum IS NOT NULL"))
    item("linhas de parte_do_documento_da_compra", agora["partes_vigentes"], um("SELECT count(*) FROM parte_do_documento_da_compra WHERE vigente"))
    item("documentos com partes", agora["documentos_com_partes"], um("SELECT count(*) FROM (SELECT DISTINCT chave_compra, sequencial_documento FROM parte_do_documento_da_compra WHERE vigente) x"))
    item("linhas de texto_do_documento_da_compra", agora["textos"], um("SELECT count(*) FROM texto_do_documento_da_compra"))
    item("órgãos da prefeitura", len(ar("orgaos_do_cliente.listar")["cnpjs"]), um("SELECT count(*) FROM orgao_do_cliente WHERE situacao = 'incluido'"))
    com_parte = um("SELECT count(*) FROM compra_publicada_do_orgao c WHERE btrim(coalesce(c.objeto, '')) <> '' AND EXISTS (SELECT 1 FROM parte_do_documento_da_compra p "
                   "WHERE p.chave_compra = c.chave_origem AND p.vigente)")
    item("linhas de vetor_de_sentido_da_compra", com_parte - len(pendentes), um("SELECT count(*) FROM vetor_de_sentido_da_compra"))
    # o texto de cada parte é o que chegou para aquela compra: todas as partes, pelo resumo anotado na chegada
    item("partes com o texto que chegou para aquela compra", um("SELECT count(*) FROM bancada_parte_recebida"), um(
        "SELECT count(*) FROM bancada_parte_recebida r JOIN parte_do_documento_da_compra p USING (chave_compra, sequencial_documento, ordem) WHERE md5(p.texto) = r.md5"))
    # nenhum pedaço de parte ficou de fora do documento, nem entrou duas vezes: a conta é feita no banco, sem usar texto_do_documento
    inteiros = um("SELECT count(*) FROM texto_do_documento_da_compra t JOIN (SELECT chave_compra, sequencial_documento, "
                  "sum(length(texto)) + count(*) FILTER (WHERE pagina_inicial > anterior) AS caracteres FROM (SELECT *, lag(pagina_final) OVER "
                  "(PARTITION BY chave_compra, sequencial_documento ORDER BY ordem) AS anterior FROM parte_do_documento_da_compra WHERE vigente) x "
                  "GROUP BY 1, 2) p USING (chave_compra, sequencial_documento) WHERE length(t.texto) = p.caracteres")
    total, conferidos, diferem = documentos_diferentes(con, ar)
    item("documentos com o texto inteiro das partes", total, inteiros)
    item(f"documentos com o mesmo tamanho e a mesma soma que o banco (conferidos {conferidos} de {total}, diferem {diferem})", conferidos, conferidos - diferem)
    # uma amostra, lida de novo do ar pela chave da compra
    chaves = [linha[0] for linha in con.execute("SELECT chave_compra FROM bancada_compra_lida WHERE partes > 0 ORDER BY 1").fetchall()]
    amostra = random.Random(len(chaves)).sample(chaves, min(AMOSTRA, len(chaves)))
    iguais = 0
    for chave in amostra:
        la = [(p["sequencial_documento"], p["ordem"], hashlib.md5(p["texto"].encode(), usedforsecurity=False).hexdigest()) for p in ar.partes(chave)]
        ca = [tuple(linha) for linha in con.execute("SELECT sequencial_documento, ordem, md5(texto) FROM parte_do_documento_da_compra WHERE chave_compra = %s AND vigente ORDER BY 1, 2", (chave,)).fetchall()]
        iguais += sorted(la) == ca
    item("amostra lida de novo do ar, com o mesmo texto", len(amostra), iguais)
    # o documento cita o número da própria compra. Não depende de como o texto foi lido
    compras = [dict(linha) for linha in con.execute(
        "SELECT c.chave_origem, c.processo, c.numero_da_compra, c.ano_da_compra FROM compra_publicada_do_orgao c WHERE c.chave_origem = ANY(%s) ORDER BY 1", (chaves,)).fetchall()]
    de_outra = compras[:]
    random.Random(len(compras)).shuffle(de_outra)
    proprio = outro = 0
    for compra, outra in zip(compras, de_outra, strict=True):
        texto = "\f".join(linha[0] for linha in con.execute("SELECT texto FROM texto_do_documento_da_compra WHERE chave_compra = %s", (compra["chave_origem"],)).fetchall())
        proprio += cita(texto, numeros_da_compra(compra))
        outro += compra is not outra and cita(texto, numeros_da_compra(outra))
    item("compras com documento que cita o número delas (e o de outra, sorteada)", f"pelo menos {CITA_O_PROPRIO:.0%}", f"{proprio} de {len(compras)} (e {outro})",
         proprio >= CITA_O_PROPRIO * len(compras) and proprio >= 3 * outro)
    if listas is not None:
        iguais, pior = 0, 0.0
        for la, ca in listas:
            iguais += mesma_lista(la, ca)
            pior = max([pior, *(abs(a[1] - b[1]) for a, b in zip(la, ca) if a[0] == b[0] and a[1] is not None and b[1] is not None)])
        item("listas de compras parecidas iguais às do ar, na mesma ordem e com os mesmos documentos", len(listas), iguais)
        itens[-1]["maior_diferenca_da_nota"] = round(pior, 4)
    return itens


def mesma_lista(la: list[tuple], ca: list[tuple]) -> bool:
    """As mesmas compras, com as mesmas publicações e os mesmos documentos, na mesma ordem. Só troca de lugar quem tem a mesma nota."""
    notas = {c[0]: c[1] for c in la}
    if {c[0]: c[2:] for c in la} != {c[0]: c[2:] for c in ca}:
        return False
    return all(a[0] == b[0] or (notas[a[0]] is not None and notas[b[0]] is not None and abs(notas[a[0]] - notas[b[0]]) <= FOLGA_DA_NOTA) for a, b in zip(la, ca, strict=True))


def _pedidos_contra_o_ar(con: Any) -> list[dict[str, Any]]:
    """Objetos de compras da própria base, sorteados. Não vêm de nenhum conjunto de medida."""
    linhas = con.execute("SELECT c.objeto FROM compra_publicada_do_orgao c JOIN orgao_do_cliente o ON o.cnpj = c.cnpj_orgao AND o.situacao = 'incluido' "
                         "WHERE length(c.objeto) BETWEEN 60 AND 400 AND EXISTS (SELECT 1 FROM bancada_compra_lida l WHERE l.chave_compra = c.chave_origem AND l.partes > 0) "
                         "ORDER BY md5(c.chave_origem) LIMIT %s", (PEDIDOS_CONTRA_O_AR,)).fetchall()
    tipos = itertools.cycle(("termo_de_referencia", "edital", "estudo_tecnico"))
    return [{"tipo": tipo, "objeto": linha[0]} for linha, tipo in zip(linhas, tipos)]


# --------------------------------------------------------------------------------------------------------------------------- o programa

def _lista(resposta: dict[str, Any]) -> list[tuple]:
    """O que tem de ser igual em cada candidata: a compra, a nota (com folga), as publicações, os documentos e o começo do texto dela."""
    resumo = lambda t: hashlib.md5((t or "").encode(), usedforsecurity=False).hexdigest()
    return [(c["chave_compra"], c.get("nota", c.get("sentido")), c["linhas_da_mesma_compra"], c["documentos"], resumo(c["comeco"])) for c in resposta["candidatas"]]


def _nao_acabou(con: Any) -> int:
    """O que já foi copiado e calculado fica no banco, e a próxima chamada continua daqui."""
    contas = {nome: con.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0] for nome, tabela in (("lidas", "bancada_compra_lida"), ("vetores", "vetor_de_sentido_da_compra"))}
    print(json.dumps({"acabou": False, **contas, "de": con.execute("SELECT count(DISTINCT chave_compra) FROM documento_da_compra").fetchone()[0]}))
    return 0


def main() -> int:
    tarefa = json.load(sys.stdin)
    sys.path.insert(0, tarefa["codigo"])
    sys.path.append(str(Path(__file__).resolve().parents[2]))
    from contato import db
    from contato.lambdas import compras_banco
    from scripts.bancada_da_busca import versoes
    diz = lambda frase: print(f"{time.strftime('%H:%M:%S')} {frase}", file=sys.stderr, flush=True)
    con = db.conectar("compras", tarefa["banco"], pasta_migracoes=compras_banco.PASTA)
    ar, ate, codigo = Ar(pela_aws()), time.time() + tarefa["segundos"], Path(tarefa["codigo"])
    inicio = time.time()
    try:
        if not montar(con, ar, lambda: db.conectar("compras", tarefa["banco"], migrar_ao_abrir=False), ate, diz):
            return _nao_acabou(con)
        diz(f"textos copiados ({ar.chamadas} chamadas ao ar nesta vez)")
        if "vetores" not in ficha(con):
            if ate - time.time() < 20:
                return _nao_acabou(con)
            feitos = versoes.vetores_de(codigo, {"compras": tarefa["banco"], "segundos": ate - time.time() - 10})[0]
            if feitos["faltam"] > feitos["falhas"]:           # a compra cujo vetor falhou não segura a cópia: a contagem da conferência é que a acusa
                return _nao_acabou(con)
            anotar(con, "vetores", feitos["gravados"])
            diz("vetores das compras calculados. Agora a conferência")
        if ate - time.time() < CONFERENCIA_S and time.time() - inicio > 20:
            return _nao_acabou(con)
        diz(f"{juntar_publicacoes(con)} compras, com as publicações repetidas juntas pela regra do ar")
        pendentes = pendentes_no_ar(ar)
        con.execute("DELETE FROM vetor_de_sentido_da_compra WHERE chave_compra = ANY(%s)", (pendentes,))
        arrumar(con)
        central = con.execute("SELECT id FROM usuario WHERE email = %s", (USUARIO_DA_COPIA,)).fetchone()[0]

        pedidos = _pedidos_contra_o_ar(con)
        vetores = versoes.vetores_de(codigo, {"eventos": {str(i): {"op": "vetores", "tipo": "query", "textos": [p["objeto"]]} for i, p in enumerate(pedidos)}})
        listas = []
        for pedido, vetor in zip(pedidos, vetores, strict=True):
            campos = {**pedido, "vetor_do_pedido": vetor["resposta"]["vetores"][0]}
            na_copia = compras_banco.executar(con, "compras_para_escolher.candidatas", {"usuario_id": central, **campos})
            listas.append((_lista(ar("compras_para_escolher.candidatas", usuario_id=USUARIO_DO_AR, **campos)), _lista(json.loads(json.dumps(na_copia)))))
        itens = conferir(con, ar, pendentes, listas)
    except CopiaErrada as erro:
        print(f"PAREI: {erro}", file=sys.stderr)
        return 3
    if all(i["bate"] for i in itens):
        anotar(con, "conferida", {"formato": FORMATO, "quando": time.strftime("%d/%m/%Y %H:%M:%S"), "impressao": impressao(con), "commit_do_ar": tarefa["commit"], "itens": itens, "usuario_id": central,
                                  "sem_vetor_no_ar": pendentes,
                                  "compras_da_prefeitura": len(com_documento(con))})
    print(json.dumps({"acabou": True, "itens": itens, "chamadas": ar.chamadas, "segundos": round(time.time() - inicio)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
