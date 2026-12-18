"""Sobe a tela do piloto com o banco local de teste cheio de dados gravados e tira as imagens com o Chromium sem janela.

Uso: ~/.venvs/contato/bin/python scripts/imagens_do_painel.py <pasta de saída> [ligado]   (de dentro da pasta do repositório)
Sem o segundo argumento vale a chave de Contagem (avisa_atraso_do_plano desligada em instancias/compras.toml): nenhuma palavra de atraso na tela nem na
planilha, e o script confere 580 linhas e R$ 1.643.502.889,79. Com "ligado", a chave é ligada só no processo do ensaio e as telas de atraso saem como antes.
Entrada: o Postgres de teste (scripts/postgres_teste.sh iniciar) e as respostas gravadas do portal em tests/fixtures/portal_orgao
(as 580 linhas do plano de 2026 de Contagem, 50 compras e 100 contratos).
Processamento: cria um esquema novo, grava os dados, roda a ligação pela prova (a regra do item 9) e acrescenta, SÓ PARA O ENSAIO, uma
secretaria para cada linha (repartida em rodízio, com uma de cada dez sem secretaria, porque o PDF que dá a secretaria não está no
repositório) e algumas ligações de regra "comparacao", para as telas mostrarem compra, contrato e atraso (mais um candidato em dúvida, que a tela não mostra). Nada disso vai
para o banco real. Os dois usuários abaixo são fictícios (domínio .invalid).
Saída: as imagens e a planilha exportada na pasta dada, o esquema é apagado no fim. Não abre janela e não toca o navegador de ninguém.
"""
from __future__ import annotations

import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from contato import acesso_do_piloto as acesso  # noqa: E402
from contato import banco_do_piloto as banco  # noqa: E402
from contato import chamadas_de_ia, db  # noqa: E402
from contato import tela_do_piloto as tela  # noqa: E402
from contato.lambdas import compras_banco  # noqa: E402
from tests.conftest import url_admin_teste, url_com_esquema  # noqa: E402
from tests.test_ligacao_do_plano import AGORA, CNPJ, HOJE, compras_gravadas, gravado, planos_gravados  # noqa: E402
from tests.test_ligacao_pela_prova import (CAFE, CONTRATO_DO_PAPEL, CREDENCIAMENTO, FRASE_CAFE, PAPEL, PLANO_2026,  # noqa: E402
                                           _citar, _compra_de_teste, _contrato)

BASE = tela.BASE_PADRAO
SEGREDO = "ensaio-local-" + "x" * 32
PORTA = 8767
RAIZ = f"http://127.0.0.1:{PORTA}{BASE}"
USUARIOS = {"central@exemplo.invalid": "senha-de-ensaio-central", "saude@exemplo.invalid": "senha-de-ensaio-saude"}


def montar(con) -> dict:
    """Grava os dados e liga. Devolve as contagens para o relatório."""
    def pedir(op, argumentos):
        return compras_banco.executar(con, op, argumentos)

    acesso.semear_cadastro(con, acesso.carregar_cadastro())
    acesso.criar_usuario(con, prefeitura="contagem", email="central@exemplo.invalid", nome="Marina Duarte (teste)", papel="central",
                         senha_clara=USUARIOS["central@exemplo.invalid"])
    acesso.criar_usuario(con, prefeitura="contagem", email="saude@exemplo.invalid", nome="Paulo Neves (teste)", papel="secretaria",
                         secretaria="saude", senha_clara=USUARIOS["saude@exemplo.invalid"])
    for plano in planos_gravados():
        banco.gravar_plano(con, plano, AGORA)
    banco.gravar_compras(con, CNPJ, __import__("datetime").date(2026, 1, 1), HOJE, [compras_gravadas()], AGORA)
    for chave in (CAFE, CREDENCIAMENTO):
        _compra_de_teste(con, chave)
    _citar(pedir, CAFE, 1, [{"id_pca": PLANO_2026, "ano_do_plano": 2026, "itens": [208], "classe_codigo": "2992734560", "linha": FRASE_CAFE}])
    _citar(pedir, PAPEL, 1, [{"id_pca": PLANO_2026, "ano_do_plano": 2026, "itens": [125], "classe_codigo": "1315408635",
                              "linha": "ID PCA no PNCP: 18715508000131-0-000001/2026 | ID do item no PCA: 125 | Classe/Grupo: 1315408635"}])
    _citar(pedir, CREDENCIAMENTO, 1, [{"id_pca": PLANO_2026, "ano_do_plano": 2026, "itens": [549], "grupo_codigo": "160-2026",
                                       "linha": "ID PCA no PNCP: 18715508000131-0-000001/2026 | ID do item no PCA: 549 | Classe/Grupo: 160-2026"}])
    for pagina in ("contratos_portal_pagina1", "contratos_portal_pagina2"):
        for c in gravado(pagina)["data"]:
            _contrato(con, "pncp", c["numeroControlePNCP"], c.get("numeroControlePncpCompra"))
    _contrato(con, "pncp", CONTRATO_DO_PAPEL, PAPEL)
    ligou = pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    secretarias = [l["id"] for l in con.execute("SELECT id FROM secretaria ORDER BY id").fetchall()]
    itens = [(l["id_pca"], l["numero_item"]) for l in con.execute("SELECT id_pca, numero_item FROM item_do_plano_anual ORDER BY 1, 2").fetchall()]
    compras = [l["chave_origem"] for l in con.execute("SELECT chave_origem FROM compra_publicada_do_orgao WHERE cancelada = 0 ORDER BY 1").fetchall()]
    with db.escrever(con):
        for n, (id_pca, item) in enumerate(itens):
            sec = None if n % 10 == 9 else secretarias[n % len(secretarias)]
            con.execute("INSERT INTO secretaria_do_item_do_plano (id_pca, numero_item, secretaria_id, nome_lido, origem, como, calculada_em) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                        (id_pca, item, sec, "Nome de ensaio" if sec else None, "pdf" if sec else "nenhuma", "pdf_unico" if sec else "nao_casou", AGORA))
            if n % 9 == 0 and n % 50:
                con.execute("INSERT INTO ligacao_do_plano_anual (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo, situacao, como, pontos, "
                            "motivo, calculada_em) VALUES (%s, %s, 'compra', %s, 'pncp', %s, 'comparacao', 3, '{}', %s) ON CONFLICT DO NOTHING",
                            (id_pca, item, compras[n % len(compras)], "duvida" if n % 23 == 0 else "certa", AGORA))
    with db.escrever(con):
        for passo, doc, tipo, modelo, custo in (("ler_plano", "plano-2026.pdf", "leitura", "claude-sonnet-5-5", 0.4231),
                                                ("ligar_plano", "edital-018-2026.pdf", "leitura", "claude-haiku-5-5", 0.0187),
                                                ("redigir_edital", "minuta-12.docx", "redacao", "claude-sonnet-5-5", 1.2044)):
            chamadas_de_ia.gravar(con, dict(tarefa=passo, modelo=modelo, uso={"entrada": 1000, "saida": 100, "cache_lidos": 0, "cache_escritos": 0},
                                            custo=custo, lote=False, itens=1, inicio=db.agora_iso(), passo=passo, documento=doc, tipo=tipo))
    return {"ligadas_pela_prova": ligou["ligacoes"], "linhas": len(itens)}


def uid(con, email: str) -> int:
    return con.execute("SELECT id FROM usuario WHERE email = %s", (email,)).fetchone()["id"]


def servidor(con) -> HTTPServer:
    fonte = tela.fonte_direta(con)

    class Manipulador(BaseHTTPRequestHandler):
        def _tratar(self, metodo: str) -> None:
            partes = urlsplit(self.path)
            corpo = self.rfile.read(int(self.headers.get("content-length") or 0)).decode() if metodo == "POST" else ""
            evento = {"rawPath": partes.path, "rawQueryString": partes.query, "body": corpo, "requestContext": {"http": {"method": metodo}},
                      "cookies": [c.strip() for c in (self.headers.get("cookie") or "").split(";") if c.strip()]}
            r = tela.tratar(evento, fonte, SEGREDO, BASE)
            dados = __import__("base64").b64decode(r["body"]) if r.get("isBase64Encoded") else r["body"].encode()
            self.send_response(r["statusCode"])
            for k, v in r["headers"].items():
                self.send_header(k, v)
            for c in r.get("cookies", []):
                self.send_header("set-cookie", c.replace("; Secure", ""))
            self.send_header("content-length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

        def do_GET(self):
            self._tratar("GET")

        def do_POST(self):
            self._tratar("POST")

        def log_message(self, *a):
            pass

    return HTTPServer(("127.0.0.1", PORTA), Manipulador)


def entrar(pagina, email: str) -> None:
    pagina.goto(f"{RAIZ}/entrar")
    pagina.fill("#email", email)
    pagina.fill("#senha", USUARIOS[email])
    pagina.click("button[type=submit]")
    pagina.wait_for_url(f"{RAIZ}/")


def main(saida: Path, ligado: bool = False) -> None:
    saida.mkdir(parents=True, exist_ok=True)
    if ligado:
        compras_banco._avisa_atraso = lambda: True   # só neste processo: o arquivo instancias/compras.toml não muda
    admin = psycopg.connect(url_admin_teste(), autocommit=True)
    esquema = f"ensaio_{uuid.uuid4().hex[:8]}"
    admin.execute(f"CREATE SCHEMA {esquema}")
    con = db.conectar("compras", url_com_esquema(url_admin_teste(), esquema), pasta_migracoes=compras_banco.PASTA)
    achados: dict = {}
    try:
        achados["dados"] = montar(con)
        total = con.execute("SELECT count(*) AS n, sum(valor_total) AS v FROM item_do_plano_anual WHERE ano = 2026 AND retirado_em IS NULL").fetchone()
        achados["banco_2026_linhas_e_valor"] = (int(total["n"]), str(total["v"]))
        achados["totais_conferem_580_e_1643502889.79"] = int(total["n"]) == 580 and round(float(total["v"]), 2) == 1643502889.79
        achados["chave_avisa_atraso_do_plano"] = compras_banco._avisa_atraso()
        http = servidor(con)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        # o detalhe do café (item 208), o do papel (item 125, compra e contrato) e uma linha sem ligação
        chave = lambda n: __import__("contato.busca_do_piloto", fromlist=["x"]).chave_do_item(PLANO_2026, n)  # noqa: E731
        with sync_playwright() as p:
            navegador = p.chromium.launch(headless=True)

            def nova(largura, altura):
                ctx = navegador.new_context(viewport={"width": largura, "height": altura}, locale="pt-BR", reduced_motion="reduce")
                pg = ctx.new_page()
                erros: list[str] = []
                pg.on("console", lambda m: erros.append(m.text) if m.type == "error" else None)
                pg.on("pageerror", lambda e: erros.append(str(e)))
                return ctx, pg, erros

            def foto(pg, nome, cheia=False):
                pg.wait_for_timeout(500)
                pg.screenshot(path=str(saida / nome), full_page=cheia)

            def sem_rolagem(pg, rotulo):
                achados[f"sem_rolagem_lateral:{rotulo}"] = pg.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
                if not achados[f"sem_rolagem_lateral:{rotulo}"]:   # diz quem passa da borda
                    achados[f"passa_da_borda:{rotulo}"] = pg.evaluate(
                        "[...document.querySelectorAll('body *')].filter(e => e.getBoundingClientRect().right > document.documentElement.clientWidth + 1)"
                        ".slice(0, 6).map(e => e.tagName + '.' + e.className + ' ' + Math.round(e.getBoundingClientRect().right))")

            for rotulo, (largura, altura), email in (("pc", (1440, 900), "central@exemplo.invalid"), ("celular", (390, 844), "central@exemplo.invalid"),
                                                     ("celular320", (320, 640), "central@exemplo.invalid")):
                ctx, pg, erros = nova(largura, altura)
                entrar(pg, email)
                paginas = [("painel", "/plano-anual?ano=2026")] + (
                    [("painel_atrasadas", "/plano-anual?ano=2026&situacao=atrasada&ordem=valor&dir=desc")] if ligado else []) + [
                           ("detalhe_cafe", f"/plano-anual/{chave(208)}"), ("detalhe_papel", f"/plano-anual/{chave(125)}"),
                           ("detalhe_sem_ligacao", f"/plano-anual/{chave(2)}"), ("busca", "/busca?q=papel"), ("custo", "/custo-ia")]
                if rotulo != "celular320":
                    for nome, rota in paginas:
                        pg.goto(f"{RAIZ}{rota}")
                        foto(pg, f"{rotulo}_{nome}.png", cheia=(rotulo == "celular" or nome in ("painel", "detalhe_papel")))
                        sem_rolagem(pg, f"{rotulo}:{nome}")
                        if not ligado:
                            achados[f"sem_palavra_de_atraso:{rotulo}:{nome}"] = "atras" not in pg.content().lower()
                else:
                    for nome, rota in paginas:
                        pg.goto(f"{RAIZ}{rota}")
                        sem_rolagem(pg, f"{rotulo}:{nome}")
                achados[f"erros_de_console:{rotulo}"] = erros
                if rotulo == "pc" and ligado:
                    pg.goto(f"{RAIZ}/plano-anual?ano=2026&situacao=atrasada")
                    with pg.expect_download() as d:
                        pg.click("a.exportar")
                    (saida / "planilha_atrasadas.csv").write_bytes(Path(d.value.path()).read_bytes())
                    achados["linhas_da_planilha_atrasadas"] = len((saida / "planilha_atrasadas.csv").read_text(encoding="utf-8-sig").split("\n\n")[0].splitlines()) - 1
                    with pg.expect_download() as d:
                        pg.click("a.exportar >> nth=1")
                    (saida / "planilha_atrasadas.xlsx").write_bytes(Path(d.value.path()).read_bytes())
                    achados["itens_na_tela_atrasadas"] = pg.inner_text(".contagem").strip()
                if rotulo == "pc":
                    pg.goto(f"{RAIZ}/plano-anual?ano=2026")
                    achados["tela_contagem_e_valor_total"] = (pg.inner_text(".contagem").strip(), pg.inner_text(".resumo .grande.valor").strip())
                    with pg.expect_download() as d:
                        pg.click("a.exportar")
                    csv_2026 = Path(d.value.path()).read_text(encoding="utf-8-sig")
                    (saida / "planilha_2026.csv").write_text(csv_2026, encoding="utf-8-sig")
                    achados["csv_2026_linhas"] = len(csv_2026.split("\n\n")[0].splitlines()) - 1
                    achados["csv_2026_cabecalho"] = csv_2026.splitlines()[0]
                    with pg.expect_download() as d:
                        pg.click("a.exportar >> nth=1")
                    (saida / "planilha_2026.xlsx").write_bytes(Path(d.value.path()).read_bytes())
                    if not ligado:
                        pacote = __import__("zipfile").ZipFile(saida / "planilha_2026.xlsx")
                        achados["xlsx_sem_palavra_de_atraso"] = not any("atras" in pacote.read(n).decode("utf-8", "replace").lower() for n in pacote.namelist())
                ctx.close()
            ctx, pg, erros = nova(1440, 900)
            entrar(pg, "saude@exemplo.invalid")
            pg.goto(f"{RAIZ}/plano-anual?ano=2026"); foto(pg, "pc_painel_saude.png")
            with pg.expect_download() as d:
                pg.click("a.exportar")
            texto = Path(d.value.path()).read_text(encoding="utf-8-sig")
            with pg.expect_download() as d:
                pg.click("a.exportar >> nth=1")
            (saida / "planilha_saude.xlsx").write_bytes(Path(d.value.path()).read_bytes())
            achados["planilha_da_saude_sem_coluna_secretaria"] = texto.splitlines()[0].startswith("Objeto;Valor")
            ctx.close()
            ctx, pg, erros = nova(390, 844)
            entrar(pg, "saude@exemplo.invalid")
            pg.goto(f"{RAIZ}/plano-anual?ano=2026"); foto(pg, "celular_painel_saude.png")
            ctx.close()
            navegador.close()
        http.shutdown()
    finally:
        con.close()
        admin.execute(f"DROP SCHEMA IF EXISTS {esquema} CASCADE")
        admin.close()
    for k, v in achados.items():
        print(k, v)


if __name__ == "__main__":
    main(Path(sys.argv[1]), ligado=len(sys.argv) > 2 and sys.argv[2] == "ligado")
