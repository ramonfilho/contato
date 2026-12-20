"""Prova da tela que busca compra parecida nos dois bancos (item 0.1.13, 20/12/2026): o tempo da página no Mac, com o banco do piloto e o
banco da captação de teste, pela mesma rota que a função da tela atende (contato/tela_do_piloto.py, GET /compras-parecidas).

O que é medido e o que é montado:
- MEDIDO: o tempo de tela_do_piloto.tratar inteiro (as duas consultas juntas, a pergunta ao piloto sobre o arquivo lido, o disparo da baixa,
  a fila da noite e o HTML), e dentro dele o tempo de cada consulta (tempos_ms da busca), em três rodadas: 20 pedidos com a captação no
  tempo dela, 20 pedidos com a captação atrasada em --atraso segundos (o caso das palavras comuns, 3,1 s no ar em 20/12/2026) e 10 pedidos de
  compra que Contagem não tem, em que a página tem de sair com o aviso da baixa.
- MONTADO: os dois bancos, em dois esquemas novos do Postgres local de teste (scripts/postgres_teste.sh iniciar), que somem no fim. O piloto
  leva o cadastro, um usuário e 10 compras de Contagem com o termo de referência cortado em partes. A captação leva --linhas linhas sintéticas
  na tabela publicacao (padrão 300.000, contra 3,39 milhões no ar) e o índice da migração 0028, montado depois da carga, como no ar.
- NÃO MEDIDO: a ida e volta à API da Lambda (a tela chama as duas funções do banco pela rede, de 20 a 80 ms cada no ar) e a baixa no portal,
  que não é chamado. Cada operação do piloto roda numa conexão da própria linha de execução, como cada chamada à função do banco no ar.
Uso: ~/.venvs/contato/bin/python scripts/prova_da_tela_com_os_dois_bancos.py [--linhas N] [--atraso 3.1] [--manter]
"""
from __future__ import annotations

import argparse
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
                        "disparou": bool(b["baixando"] and b["baixando"]["disparou"]), "fila": b["fila_da_noite"]})
    pagina = [m["ms"] for m in medidas]
    dentro = [m["dentro_ms"] for m in medidas if m["dentro_ms"] is not None]
    fora = [m["fora_ms"] for m in medidas if m["fora_ms"] is not None]
    print(f"{nome}: {len(medidas)} pedidos, página mediana {statistics.median(pagina):.0f} ms, p95 {p95(pagina):.0f} ms, pior {max(pagina):.0f} ms. "
          f"Contagem mediana {statistics.median(dentro):.0f} ms. De fora mediana {statistics.median(fora):.0f} ms" if fora else
          f"{nome}: {len(medidas)} pedidos, página mediana {statistics.median(pagina):.0f} ms, p95 {p95(pagina):.0f} ms, pior {max(pagina):.0f} ms. "
          f"Contagem mediana {statistics.median(dentro):.0f} ms. De fora: não chegou antes da página em nenhum", flush=True)
    print(f"  abaixo de 2 s: {sum(m['ms'] < 2000 for m in medidas)} de {len(medidas)}. Abaixo de 1 s: {sum(m['ms'] < 1000 for m in medidas)}. "
          f"De fora ainda vindo na página: {sum(m['fora_vindo'] for m in medidas)}. Aviso da baixa: {sum(m['aviso'] for m in medidas)}, "
          f"baixa disparada: {sum(m['disparou'] for m in medidas)}. Fila da noite: {sum(m['fila'] for m in medidas)}", flush=True)
    return medidas


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--linhas", type=int, default=300_000)
    ap.add_argument("--atraso", type=float, default=3.1)
    ap.add_argument("--manter", action="store_true")
    a = ap.parse_args()
    marca = int(time.time())
    nomes = (f"medida_piloto_{marca}", f"medida_captacao_{marca}")
    url_piloto, url_captacao = esquema_novo(nomes[0]), esquema_novo(nomes[1])
    try:
        usuario = montar_o_piloto(url_piloto)
        montar_a_captacao(url_captacao, a.linhas)
        piloto = chamar_por_linha("compras", url_piloto, compras_banco.executar)
        fonte = tela.Fonte(piloto, guardar_cascata_segundos=600)   # a cascata guardada, como no container depois do login
        fonte.cascata(usuario)
        sessao = tela.abrir_sessao(SEGREDO, usuario)
        disparos: list[dict] = []
        ultimo: dict = {}
        buscar = dois.buscar

        def buscar_e_guardar(*args, **kwargs):
            ultimo["resultado"] = buscar(*args, **kwargs)
            return ultimo["resultado"]

        dois.buscar = buscar_e_guardar
        no_tempo = dois.Bancos(piloto, chamar_por_linha("venda", url_captacao, banco.executar), disparos.append)
        pedidos = [q for _, q in COM_CONTAGEM] + [q for _, q in SEM_CONTAGEM]
        rodada("aquecimento", pedidos[:3], fonte, no_tempo, sessao, ultimo)
        rodada("20 pedidos, captação no tempo dela", pedidos, fonte, no_tempo, sessao, ultimo)
        atrasada = dois.Bancos(piloto, chamar_por_linha("venda", url_captacao, banco.executar, a.atraso), disparos.append)
        rodada(f"20 pedidos, captação atrasada em {a.atraso:.1f} s", pedidos, fonte, atrasada, sessao, ultimo)
        inicio = time.perf_counter()
        parte = dois.de_fora(atrasada, usuario_id=usuario, tipo=TR, objeto=pedidos[-1], dentro_vazio=True)
        print(f"  a rota de fora, depois da página atrasada: veio {parte['fora']['veio']} em {(time.perf_counter() - inicio) * 1000:.0f} ms "
              f"(a consulta da página continuou e foi reaproveitada)", flush=True)
        com_aviso = rodada("10 pedidos de compra que Contagem não tem", [q for _, q in SEM_CONTAGEM], fonte, no_tempo, sessao, ultimo)
        print(f"  eventos de baixa disparados nas rodadas: {len(disparos)}. Exemplo de aviso: "
              f"{ultimo['resultado']['baixando']['aviso'] if ultimo['resultado']['baixando'] else '-'}", flush=True)
        if not all(m["aviso"] for m in com_aviso):
            print("  ATENÇÃO: nem todo pedido sem compra de Contagem mostrou o aviso", flush=True)
    finally:
        if not a.manter:
            with psycopg.connect(URL_TESTE, autocommit=True) as c:
                for nome in nomes:
                    c.execute(f"DROP SCHEMA IF EXISTS {nome} CASCADE")
        else:
            print("esquemas mantidos:", ", ".join(nomes))


if __name__ == "__main__":
    main()
