"""Prova da tela que busca compra parecida nos dois bancos (item 0.1.13, 20/12/2026, e Decisão 66, 21/12/2026): o tempo da página no Mac, com
o banco do piloto e o banco da captação de teste, pela mesma rota que a função da tela atende (contato/tela_do_piloto.py, GET
/compras-parecidas), e, com --navegador, o tempo até o texto do PDF aparecer na tela de um Chromium sem janela.

O que é medido e o que é montado:
- MEDIDO: o tempo de tela_do_piloto.tratar inteiro (as duas consultas juntas, a pergunta ao piloto sobre o arquivo lido, os alvos que o
  navegador baixa, a fila da noite e o HTML), e dentro dele o tempo de cada consulta (tempos_ms da busca), em três rodadas: 20 pedidos com a
  captação no tempo dela, 20 pedidos com a captação atrasada em --atraso segundos (o caso das palavras comuns, 3,1 s no ar em 20/12/2026) e
  10 pedidos de compra que Contagem não tem, em que a página tem de sair com o aviso da baixa.
- MEDIDO, com --navegador CHAVE[,CHAVE...]: a tela servida por HTTP no Mac (127.0.0.1) e aberta num Chromium sem janela (Playwright, perfil
  novo e descartado, nada vai para a frente da tela). O script da página baixa do portal federal de verdade a lista de arquivos e o PDF das
  compras dadas, tira o texto com o pdf.js e manda ao banco do piloto. O tempo sai das marcas que o script deixa (inicio, lista, arquivo,
  texto, envio). Entre dois pedidos ao portal a prova segura 3 s (regra de quem usa o portal a partir do Mac, que o servidor não tem), e
  essa espera sai da conta. A prova para no primeiro 429. Depois a mesma busca, pelo mesmo servidor numa janela nova, mostra o texto
  guardado sem pedir nada ao portal, e a mesma busca por outro servidor não recebe esse texto (o texto do navegador só volta a quem o
  mandou, conferência de 21/12/2026): a página dele traz os alvos da baixa, e com o portal fora do ar (pedido abortado pela prova) a tela
  diz o motivo e mostra o botão de tentar de novo.
- MONTADO: os dois bancos, em dois esquemas novos do Postgres local de teste (scripts/postgres_teste.sh iniciar), que somem no fim. O piloto
  leva o cadastro, um usuário e 10 compras de Contagem com o termo de referência cortado em partes. A captação leva --linhas linhas sintéticas
  na tabela publicacao (padrão 300.000, contra 3,39 milhões no ar) e o índice da migração 0028, montado depois da carga, como no ar.
- NÃO MEDIDO: a ida e volta à API da Lambda (a tela chama as duas funções do banco pela rede, de 20 a 80 ms cada no ar). Nas rodadas o
  portal não é chamado. Cada operação do piloto roda numa conexão da própria linha de execução, como cada chamada à função do banco no ar.
Uso: ~/.venvs/contato/bin/python scripts/prova_da_tela_com_os_dois_bancos.py [--linhas N] [--atraso 3.1] [--manter]
     ~/.venvs/contato/bin/python scripts/prova_da_tela_com_os_dois_bancos.py --navegador 18671271000134-1-000260/2026
"""
from __future__ import annotations

import argparse
import base64
import http.server
import json
import math
import random
import shutil
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import psycopg  # noqa: E402

from contato import acesso_do_piloto as acesso  # noqa: E402
from contato import busca_nos_dois_bancos as dois  # noqa: E402
from contato import db  # noqa: E402
from contato import tela_do_piloto as tela  # noqa: E402
from contato.lambdas import banco, compras_banco  # noqa: E402
from tests.test_base_de_leitura import MUNICIPIO, TR, _compra_com_partes, _parte  # noqa: E402

URL_TESTE = "postgresql://127.0.0.1:5499/contato_teste"
HORA = "2026-12-20T10:00:00-03:00"
SEGREDO = "m" * 40
BASE = "/prefeituras/compras"
# (o objeto da compra de Contagem, o pedido que o servidor escreve na tela)
COM_CONTAGEM = [
    ("Aquisição de café torrado e moído para as secretarias", "café torrado e moído"),
    ("Contratação de empresa para limpeza e manutenção de piscina", "limpeza de piscina"),
    ("Aquisição de gêneros alimentícios para a merenda escolar", "gêneros alimentícios merenda escolar"),
    ("Locação de veículos para o transporte de pacientes", "locação de veículos transporte de pacientes"),
    ("Aquisição de material de expediente para as escolas municipais", "material de expediente escolas"),
    ("Serviço de manutenção preventiva e corretiva de ar condicionado", "manutenção de ar condicionado"),
    ("Aquisição de medicamentos para a farmácia básica", "medicamentos farmácia básica"),
    ("Contratação de empresa para coleta de resíduos sólidos urbanos", "coleta de resíduos sólidos"),
    ("Aquisição de uniformes escolares para a rede municipal", "uniformes escolares"),
    ("Fornecimento de combustível para a frota municipal", "combustível para a frota"),
]
SEM_CONTAGEM = [
    ("Aquisição de brinquedos pedagógicos para a educação infantil", "brinquedos pedagógicos educação infantil"),
    ("Contratação de show artístico para a festa da cidade", "show artístico festa da cidade"),
    ("Aquisição de drone para fiscalização ambiental", "drone fiscalização ambiental"),
    ("Serviço de poda e supressão de árvores em vias públicas", "poda e supressão de árvores"),
    ("Aquisição de instrumentos musicais para a banda municipal", "instrumentos musicais banda"),
    ("Locação de palco, som e iluminação para eventos", "palco som e iluminação"),
    ("Aquisição de cadeiras de rodas e muletas", "cadeiras de rodas e muletas"),
    ("Contratação de empresa para dedetização e desratização de prédios públicos", "dedetização e desratização"),
    ("Aquisição de tablets para os professores da rede municipal", "tablets para professores"),
    ("Serviço de chaveiro e confecção de cópias de chaves", "chaveiro cópias de chaves"),
]
COMECOS = ("Aquisição de", "Contratação de empresa para", "Serviço de", "Locação de", "Fornecimento de", "Registro de preços para")
LUGARES = (("MG", "M", "Belo Horizonte"), ("MG", "M", "Uberlândia"), ("MG", "M", "Juiz de Fora"), ("SP", "M", "Campinas"),
           ("RJ", "M", "Niterói"), ("BA", "M", "Salvador"), ("PR", "M", "Londrina"), ("DF", "F", "Brasília"), ("RS", "E", "Porto Alegre"))


def esquema_novo(nome: str) -> str:
    with psycopg.connect(URL_TESTE, autocommit=True) as c:
        c.execute(f"CREATE SCHEMA {nome}")
    return f"{URL_TESTE}?options=-c%20search_path%3D{nome}"


def montar_o_piloto(url: str) -> int:
    con = db.conectar("compras", url, pasta_migracoes=compras_banco.PASTA)
    try:
        acesso.semear_cadastro(con, acesso.carregar_cadastro())
        usuario = acesso.criar_usuario(con, prefeitura="contagem", email="medida@teste.invalid", nome="Medida", papel="central",
                                       senha_clara="m" * 20)
        for numero, (objeto, _) in enumerate(COM_CONTAGEM, start=1):
            paginas = [f"TERMO DE REFERÊNCIA\n1. DO OBJETO\n{objeto}, conforme as especificações deste termo.",
                       f"2. DA JUSTIFICATIVA\nA {objeto.lower()} atende à necessidade das secretarias, com prazo de 12 meses."]
            _compra_com_partes(con, MUNICIPIO, numero, objeto, _parte(TR, 1, paginas))
        return usuario
    finally:
        con.close()


def montar_a_captacao(url: str, linhas: int) -> None:
    antes = Path(tempfile.mkdtemp())
    ultima = max(int(p.name[:4]) for p in db.PASTA_MIGRACOES.glob("*.sql"))
    for p in db.PASTA_MIGRACOES.glob("*.sql"):
        if int(p.name[:4]) < ultima:
            shutil.copy(p, antes / p.name)
    con = db.conectar("venda", url, pasta_migracoes=antes)
    sorteio = random.Random(20261220)
    palavras = sorted({w for objeto, _ in COM_CONTAGEM + SEM_CONTAGEM for w in objeto.lower().replace(",", "").split() if len(w) > 3})
    vocabulario = palavras + [f"item{n}" for n in range(4000)]
    try:
        with con.cursor() as cur, cur.copy(
                "COPY publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, esfera, uf, municipio, objeto, valor_estimado, publicada_em, "
                "chave_compra, situacao, lido_em, atualizado_em) FROM STDIN") as copia:
            g = 0
            for objeto, _ in COM_CONTAGEM + SEM_CONTAGEM:       # as compras parecidas de outras cidades: 30 de cada assunto
                for _ in range(30):
                    g += 1
                    uf, esfera, municipio = sorteio.choice(LUGARES)
                    cnpj = f"{10_000_000 + g:08d}000100"
                    chave = f"{cnpj}-1-{g:06d}/2026"
                    copia.write_row(("pncp", chave, "compra", cnpj, f"ORGAO {g}", esfera, uf, municipio,
                                     f"{objeto} {' '.join(sorteio.sample(vocabulario, 3))}", 1000.0 + g, "2026-05-01T10:00:00-03:00", chave,
                                     "Divulgada", HORA, HORA))
            while g < linhas:                                    # o resto da tabela: objetos de outros assuntos, com as palavras comuns
                g += 1
                uf, esfera, municipio = sorteio.choice(LUGARES)
                cnpj = f"{10_000_000 + g:08d}000100"
                chave = f"{cnpj}-1-{g:06d}/{sorteio.choice((2023, 2024, 2025, 2026))}"
                objeto = f"{sorteio.choice(COMECOS)} {' '.join(sorteio.choices(vocabulario, k=sorteio.randint(4, 16)))}"
                copia.write_row(("pncp", chave, "compra", cnpj, f"ORGAO {g}", esfera, uf, municipio, objeto, 500.0 + g % 10_000,
                                 f"{chave[-4:]}-03-01T10:00:00-03:00", chave, "Divulgada", HORA, HORA))
        t = time.time()
        db.migrar(con, db.PASTA_MIGRACOES)
        con.execute("ANALYZE publicacao")
        n = con.execute("SELECT count(*) AS n FROM publicacao").fetchone()["n"]
        print(f"captação: {n} linhas na publicacao, índice da 0028 montado em {time.time() - t:.0f} s", flush=True)
    finally:
        con.close()
        shutil.rmtree(antes, ignore_errors=True)


def chamar_por_linha(instancia: str, url: str, executar, atraso_s: float = 0.0):
    """Cada linha de execução com a conexão dela, como cada chamada à função do banco no ar."""
    local = threading.local()

    def chamar(op: str, argumentos: dict):
        if not hasattr(local, "con"):
            pasta = compras_banco.PASTA if instancia == "compras" else db.PASTA_MIGRACOES
            local.con = db.conectar(instancia, url, migrar_ao_abrir=False, pasta_migracoes=pasta)
        if atraso_s:
            time.sleep(atraso_s)
        return executar(local.con, op, argumentos)
    return chamar


def p95(valores: list[float]) -> float:
    ordem = sorted(valores)
    return ordem[math.ceil(0.95 * len(ordem)) - 1]


def rodada(nome: str, pedidos: list[str], fonte: tela.Fonte, bancos: dois.Bancos, sessao: str, ultimo: dict) -> list[dict]:
    medidas = []
    for q in pedidos:
        dois._em_voo.clear()   # cada pedido consulta a captação de novo, sem a reserva em voo
        evento = {"rawPath": BASE + "/compras-parecidas", "rawQueryString": f"q={q.replace(' ', '+')}&tipo={TR}",
                  "requestContext": {"http": {"method": "GET"}}, "cookies": [f"{tela.COOKIE}={sessao}"]}
        inicio = time.perf_counter()
        r = tela.tratar(evento, fonte, SEGREDO, BASE, bancos=bancos)
        ms = (time.perf_counter() - inicio) * 1000
        b = ultimo["resultado"]
        medidas.append({"q": q, "ms": ms, "status": r["statusCode"], "dentro_ms": b["tempos_ms"]["dentro"], "fora_ms": b["tempos_ms"]["fora"],
                        "fora_vindo": b["fora"].get("vindo", False), "aviso": 'class="baixando"' in r["body"],
                        "alvos": len(b["baixando"]["alvos"]) if b["baixando"] else 0, "fila": b["fila_da_noite"]})
    pagina = [m["ms"] for m in medidas]
    dentro = [m["dentro_ms"] for m in medidas if m["dentro_ms"] is not None]
    fora = [m["fora_ms"] for m in medidas if m["fora_ms"] is not None]
    print(f"{nome}: {len(medidas)} pedidos, página mediana {statistics.median(pagina):.0f} ms, p95 {p95(pagina):.0f} ms, pior {max(pagina):.0f} ms. "
          f"Contagem mediana {statistics.median(dentro):.0f} ms. De fora mediana {statistics.median(fora):.0f} ms" if fora else
          f"{nome}: {len(medidas)} pedidos, página mediana {statistics.median(pagina):.0f} ms, p95 {p95(pagina):.0f} ms, pior {max(pagina):.0f} ms. "
          f"Contagem mediana {statistics.median(dentro):.0f} ms. De fora: não chegou antes da página em nenhum", flush=True)
    print(f"  abaixo de 2 s: {sum(m['ms'] < 2000 for m in medidas)} de {len(medidas)}. Abaixo de 1 s: {sum(m['ms'] < 1000 for m in medidas)}. "
          f"De fora ainda vindo na página: {sum(m['fora_vindo'] for m in medidas)}. Aviso da baixa: {sum(m['aviso'] for m in medidas)}, "
          f"compras que o navegador baixaria: {sum(m['alvos'] for m in medidas)}. Fila da noite: {sum(m['fila'] for m in medidas)}", flush=True)
    return medidas


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--linhas", type=int, default=300_000)
    ap.add_argument("--atraso", type=float, default=3.1)
    ap.add_argument("--manter", action="store_true")
    ap.add_argument("--navegador", default="", help="chaves de compras reais do portal, separadas por vírgula: mede só a baixa no navegador")
    a = ap.parse_args()
    marca = int(time.time())
    nomes = (f"medida_piloto_{marca}", f"medida_captacao_{marca}")
    url_piloto, url_captacao = esquema_novo(nomes[0]), esquema_novo(nomes[1])
    try:
        usuario = montar_o_piloto(url_piloto)
        if a.navegador:
            medir_no_navegador(url_piloto, usuario, [c.strip() for c in a.navegador.split(",") if c.strip()])
            return
        montar_a_captacao(url_captacao, a.linhas)
        piloto = chamar_por_linha("compras", url_piloto, compras_banco.executar)
        fonte = tela.Fonte(piloto, guardar_cascata_segundos=600)   # a cascata guardada, como no container depois do login
        fonte.cascata(usuario)
        sessao = tela.abrir_sessao(SEGREDO, usuario)
        ultimo: dict = {}
        buscar = dois.buscar

        def buscar_e_guardar(*args, **kwargs):
            ultimo["resultado"] = buscar(*args, **kwargs)
            return ultimo["resultado"]

        dois.buscar = buscar_e_guardar
        no_tempo = dois.Bancos(piloto, chamar_por_linha("venda", url_captacao, banco.executar))
        pedidos = [q for _, q in COM_CONTAGEM] + [q for _, q in SEM_CONTAGEM]
        rodada("aquecimento", pedidos[:3], fonte, no_tempo, sessao, ultimo)
        rodada("20 pedidos, captação no tempo dela", pedidos, fonte, no_tempo, sessao, ultimo)
        atrasada = dois.Bancos(piloto, chamar_por_linha("venda", url_captacao, banco.executar, a.atraso))
        rodada(f"20 pedidos, captação atrasada em {a.atraso:.1f} s", pedidos, fonte, atrasada, sessao, ultimo)
        inicio = time.perf_counter()
        parte = dois.de_fora(atrasada, usuario_id=usuario, tipo=TR, objeto=pedidos[-1], dentro_vazio=True)
        print(f"  a rota de fora, depois da página atrasada: veio {parte['fora']['veio']} em {(time.perf_counter() - inicio) * 1000:.0f} ms "
              f"(a consulta da página continuou e foi reaproveitada)", flush=True)
        com_aviso = rodada("10 pedidos de compra que Contagem não tem", [q for _, q in SEM_CONTAGEM], fonte, no_tempo, sessao, ultimo)
        print("  Exemplo de aviso: " + (ultimo['resultado']['baixando']['aviso'] if ultimo['resultado']['baixando'] else '-'), flush=True)
        if not all(m["aviso"] for m in com_aviso):
            print("  ATENÇÃO: nem todo pedido sem compra de Contagem mostrou o aviso", flush=True)
    finally:
        if not a.manter:
            with psycopg.connect(URL_TESTE, autocommit=True) as c:
                for nome in nomes:
                    c.execute(f"DROP SCHEMA IF EXISTS {nome} CASCADE")
        else:
            print("esquemas mantidos:", ", ".join(nomes))


# ------------------------------------------------------------------------------------------------ a baixa no navegador, medida num Chromium sem janela

PAUSA_NO_PORTAL_S = 3.0


def compra_real(chave: str, objeto: str) -> dict:
    """A compra como a operação compras_parecidas.buscar devolve, para uma chave real do portal."""
    cnpj, _, resto = chave.split("-", 2)
    sequencial, ano = resto.split("/")
    return {"grupo": "minas", "semelhanca": 0.8, "fonte": "pncp", "etapa": "compra", "chave_origem": chave, "objeto": objeto,
            "orgao": f"ORGAO {cnpj}", "cnpj_orgao": cnpj, "municipio": "Cidade de teste", "uf": "MG", "esfera": "M", "valor": 1000.0,
            "data": "2026-11-16", "situacao": "Divulgada", "contratos_da_compra": 0,
            "baixar": {"compra": {"chave": chave, "cnpj": cnpj, "ano": int(ano), "sequencial": int(sequencial)}, "contrato": None}}


def servir_a_tela(fonte: tela.Fonte, bancos: dois.Bancos, registro: list) -> http.server.ThreadingHTTPServer:
    """A tela por HTTP em 127.0.0.1, com o mesmo evento que a URL da função entrega à Lambda (rawPath, cookies, headers, body)."""

    class Pedido(http.server.BaseHTTPRequestHandler):
        def _tratar(self, metodo: str) -> None:
            caminho, _, consulta = self.path.partition("?")
            tamanho = int(self.headers.get("content-length") or 0)
            corpo = self.rfile.read(tamanho).decode("utf-8") if tamanho else ""
            cookies = [c.strip() for c in (self.headers.get("cookie") or "").split(";") if c.strip()]
            evento = {"rawPath": caminho, "rawQueryString": consulta, "requestContext": {"http": {"method": metodo}}, "cookies": cookies,
                      "headers": {k.lower(): v for k, v in self.headers.items()}, "body": corpo, "isBase64Encoded": False}
            r = tela.tratar(evento, fonte, SEGREDO, BASE, bancos=bancos)
            if caminho.endswith("/compras-parecidas/texto"):
                registro.append(json.loads(r["body"]))
            dados = base64.b64decode(r["body"]) if r.get("isBase64Encoded") else r["body"].encode("utf-8")
            self.send_response(r["statusCode"])
            for k, v in r["headers"].items():
                self.send_header(k, v)
            for c in r.get("cookies") or []:
                self.send_header("set-cookie", c)
            self.send_header("content-length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

        def do_GET(self) -> None:  # noqa: N802 - o nome vem do http.server
            self._tratar("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._tratar("POST")

        def log_message(self, *args) -> None:
            pass

    servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pedido)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return servidor


def medir_no_navegador(url_piloto: str, usuario: int, chaves: list[str]) -> None:
    from playwright.sync_api import sync_playwright

    piloto = chamar_por_linha("compras", url_piloto, compras_banco.executar)
    fonte = tela.Fonte(piloto, guardar_cascata_segundos=600)
    compras = [compra_real(c, f"Compra parecida {i + 1} do portal federal") for i, c in enumerate(chaves)]
    bancos = dois.Bancos(piloto, lambda op, argumentos: {"compras": [dict(c) for c in compras], "tempos_ms": {"total": 1.0}})
    recebidos: list = []
    servidor = servir_a_tela(fonte, bancos, recebidos)
    origem = f"http://127.0.0.1:{servidor.server_address[1]}"
    endereco = f"{origem}{BASE}/compras-parecidas?q=servi%C3%A7os+de+manuten%C3%A7%C3%A3o&tipo={TR}"
    con = db.conectar("compras", url_piloto, migrar_ao_abrir=False, pasta_migracoes=compras_banco.PASTA)
    try:
        segundo = acesso.criar_usuario(con, prefeitura="contagem", email="segundo@teste.invalid", nome="Segundo", papel="central",
                                       senha_clara="s" * 20)
    finally:
        con.close()
    portal = {"pedidos": [], "espera_s": 0.0, "ultimo": 0.0, "parou": None}

    def um_por_vez(rota) -> None:
        # a regra do portal na prova: um pedido por vez, 3 s entre dois pedidos, e nada depois do primeiro 429
        if portal["parou"]:
            rota.abort()
            return
        espera = portal["ultimo"] + PAUSA_NO_PORTAL_S - time.monotonic()
        if portal["ultimo"] and espera > 0:
            time.sleep(espera)
            portal["espera_s"] += espera
        resposta = rota.fetch()
        portal["ultimo"] = time.monotonic()
        portal["pedidos"].append((rota.request.url.split("/orgaos/")[-1], resposta.status, len(resposta.body())))
        if resposta.status == 429:
            portal["parou"] = "429"
        rota.fulfill(response=resposta)

    def marcas(pagina) -> dict:
        return {m["name"].split(":")[-1]: m["startTime"] for m in pagina.evaluate(
            "performance.getEntriesByType('mark').map(m => ({name: m.name, startTime: m.startTime}))")}

    def espera_a_marca(pagina, nome: str, prazo_s: float) -> None:
        # o wait_for_function do Playwright monta a função com eval dentro da página, e a CSP da tela (sem unsafe-eval) o recusa. O evaluate
        # vai pelo protocolo do navegador, fora da CSP. O tempo medido sai das marcas da página, então a volta de 20 ms não entra na conta.
        fim = time.monotonic() + prazo_s
        while nome not in marcas(pagina):
            if time.monotonic() > fim:
                raise TimeoutError(f"a marca {nome} não apareceu em {prazo_s:.0f} s")
            time.sleep(0.02)

    with sync_playwright() as p:
        chromium = p.chromium.launch(headless=True)
        try:
            # 1- o primeiro servidor: a página sai, o navegador baixa do portal e o texto aparece
            contexto = chromium.new_context()
            contexto.add_cookies([{"name": tela.COOKIE, "value": tela.abrir_sessao(SEGREDO, usuario), "url": origem}])
            pagina = contexto.new_page()
            pagina.route("https://www.pncp.gov.br/**", um_por_vez)
            pagina.route("https://pncp.gov.br/**", um_por_vez)
            inicio = time.perf_counter()
            pagina.goto(endereco)
            pagina.wait_for_selector("section.texto-de-fora:not([hidden]) h3, .baixando.sem-texto", timeout=90_000)
            parede_s = time.perf_counter() - inicio
            veio = pagina.locator("section.texto-de-fora:not([hidden]) h3").count() == 1
            if veio:
                espera_a_marca(pagina, "envio", 60)
            m = marcas(pagina)
            carga = pagina.evaluate("performance.getEntriesByType('navigation')[0].domContentLoadedEventEnd")
            print(f"navegador: {len(portal['pedidos'])} pedidos ao portal {portal['pedidos']}, espera da prova entre eles "
                  f"{portal['espera_s']:.1f} s (sai da conta)", flush=True)
            if veio:
                ate_o_texto = m["texto"] - m["inicio"] - portal["espera_s"] * 1000
                trecho = pagina.locator("section.texto-de-fora p.trecho").inner_text()
                print(f"  o texto apareceu {m['texto'] - portal['espera_s'] * 1000:.0f} ms depois de o servidor abrir a página, sem a espera da "
                      "prova.", flush=True)
                print(f"  página pronta em {carga:.0f} ms, lista em {m['lista'] - m['inicio']:.0f} ms, PDF em "
                      f"{m['arquivo'] - m['inicio'] - portal['espera_s'] * 1000:.0f} ms e texto na tela em {ate_o_texto:.0f} ms depois do "
                      f"início da baixa, sem a espera da prova. Na parede, com a espera, {parede_s:.1f} s. Envio ao banco em "
                      f"{m['envio'] - m['texto']:.0f} ms depois do texto na tela. Resposta do envio: {recebidos}", flush=True)
                print(f"  começo do texto: {trecho[:160]!r}", flush=True)
            else:
                print(f"  o texto não veio: {pagina.locator('.texto-do-aviso').inner_text()}", flush=True)
            pagina.unroute_all(behavior="ignoreErrors")
            contexto.close()

            # 2- o mesmo servidor, numa janela nova e na mesma busca: o texto que ele mandou sai na página, sem pedido ao portal
            antes = len(portal["pedidos"])
            dois._em_voo.clear()
            contexto = chromium.new_context()
            contexto.add_cookies([{"name": tela.COOKIE, "value": tela.abrir_sessao(SEGREDO, usuario), "url": origem}])
            pagina = contexto.new_page()
            pagina.route("https://www.pncp.gov.br/**", um_por_vez)
            inicio = time.perf_counter()
            pagina.goto(endereco)
            pagina.wait_for_load_state("load")
            guardado = pagina.locator("section.texto-de-fora[aria-label='Texto guardado']").count() == 1
            print(f"  mesmo servidor de novo: texto guardado na página {guardado}, em {(time.perf_counter() - inicio) * 1000:.0f} ms na parede, com "
                  f"{len(portal['pedidos']) - antes} pedidos ao portal", flush=True)
            pagina.unroute_all(behavior="ignoreErrors")
            contexto.close()

            # 3- o outro servidor, com o portal fora do ar (a prova aborta o pedido): o texto do primeiro não chega a ele, a página traz os
            # alvos da baixa, e a tela diz o motivo e mostra o botão, sem pausa
            dois._em_voo.clear()
            contexto = chromium.new_context()
            contexto.add_cookies([{"name": tela.COOKIE, "value": tela.abrir_sessao(SEGREDO, segundo), "url": origem}])
            pagina = contexto.new_page()
            pagina.route("https://www.pncp.gov.br/**", lambda rota: rota.abort("connectionrefused"))
            pagina.goto(endereco)
            pagina.wait_for_selector(".baixando.sem-texto .tentar-de-novo:not([hidden])", timeout=30_000)
            m = marcas(pagina)
            aviso = pagina.locator(".texto-do-aviso").inner_text()
            alheio = pagina.locator("section.texto-de-fora[aria-label='Texto guardado']").count() == 1
            print(f"  outro servidor: texto do primeiro na página {alheio}, alvos da baixa na página "
                  f"{pagina.locator('[data-alvos]').count() == 1}", flush=True)
            falha_ms = pagina.evaluate("performance.now()") - m["inicio"]
            print(f"  portal fora do ar: o aviso mudou em até {falha_ms:.0f} ms depois do início da baixa: {aviso!r}", flush=True)
            pagina.unroute_all(behavior="ignoreErrors")
            contexto.close()
        finally:
            chromium.close()
            servidor.shutdown()


if __name__ == "__main__":
    main()
