"""Tira as imagens da tela do piloto com o Chromium sem janela do Playwright, sobre o ensaio local (dados de exemplo).

Uso: ~/.venvs/contato/bin/python scripts/imagens_da_tela.py <pasta de saída> [--axe <caminho do axe.min.js>]
Sobe o servidor do ensaio numa linha de execução, entra com os usuários fictícios, e salva uma imagem por tela.
Não abre janela e não toca o navegador de ninguém.
"""
from __future__ import annotations

import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
import ensaio_da_tela as ens

PORTA = 8766
RAIZ = f"http://127.0.0.1:{PORTA}{ens.BASE}"


def entrar(pagina, email: str) -> None:
    pagina.goto(f"{RAIZ}/entrar")
    pagina.fill("#email", email)
    pagina.fill("#senha", next(u[1] for e, u in ens.USUARIOS.items() if e == email))
    pagina.click("button[type=submit]")
    pagina.wait_for_url(f"{RAIZ}/")


def main(saida: Path, axe: str | None) -> None:
    saida.mkdir(parents=True, exist_ok=True)
    servidor = ThreadingHTTPServer(("127.0.0.1", PORTA), ens.Manipulador)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    achados = {}
    with sync_playwright() as p:
        navegador = p.chromium.launch(headless=True)
        def nova(largura=1440, altura=900, reduzido="no-preference"):
            ctx = navegador.new_context(viewport={"width": largura, "height": altura}, locale="pt-BR", reduced_motion=reduzido, bypass_csp=bool(axe))
            return ctx, ctx.new_page()
        def foto(pagina, nome, cheia=False):
            pagina.wait_for_timeout(1300)  # a contagem do resumo e a entrada das linhas terminam
            pagina.screenshot(path=str(saida / nome), full_page=cheia)
        def varre(pagina, rotulo):
            if not axe:
                return
            pagina.add_script_tag(path=axe)
            r = pagina.evaluate("axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa']}).then(r=>r.violations.map(v=>v.id+':'+v.nodes.length))")
            achados[rotulo] = r
        ctx, pg = nova()
        pg.goto(f"{RAIZ}/entrar"); foto(pg, "01_login.png"); varre(pg, "login")
        pg.fill("#email", "central@exemplo.invalid"); pg.fill("#senha", "errada"); pg.click("button[type=submit]")
        foto(pg, "02_login_erro.png"); varre(pg, "login_erro")
        entrar(pg, "central@exemplo.invalid")
        foto(pg, "03_cascata_inicio.png"); varre(pg, "inicio")
        pg.goto(f"{RAIZ}/plano-anual"); foto(pg, "04_painel_central.png"); varre(pg, "painel_central")
        pg.goto(f"{RAIZ}/plano-anual?ordem=valor&dir=desc&pagina=2&situacao=atrasada"); foto(pg, "05_painel_filtrado_ordenado.png"); varre(pg, "painel_filtrado")
        pg.goto(f"{RAIZ}/plano-anual?q=zzzz"); foto(pg, "06_painel_vazio_por_filtro.png"); varre(pg, "vazio_filtro")
        pg.goto(f"{RAIZ}/plano-anual?ano=2027"); foto(pg, "07_painel_vazio_sem_dados.png"); varre(pg, "vazio_ano")
        pg.goto(f"{RAIZ}/plano-anual")
        pg.evaluate("document.getElementById('area').setAttribute('aria-busy','true')"); pg.wait_for_timeout(300)
        pg.screenshot(path=str(saida / "08_painel_carregando.png"))
        pg.goto(f"{RAIZ}/plano-anual/7"); foto(pg, "09_detalhe.png"); varre(pg, "detalhe")
        pg.goto(f"{RAIZ}/busca?q=medicamentos"); foto(pg, "10_busca.png"); varre(pg, "busca")
        pg.goto(f"{RAIZ}/custo-ia"); foto(pg, "10b_custo_ia.png"); varre(pg, "custo_ia")
        pg.goto(f"{RAIZ}/plano-anual"); pg.wait_for_timeout(1200)
        with pg.expect_download() as d:
            pg.click("a.exportar")
        pg.wait_for_selector(".aviso"); pg.wait_for_timeout(400)
        pg.screenshot(path=str(saida / "11_exportacao_aviso.png"))
        (saida / "exemplo_exportado.csv").write_bytes(Path(d.value.path()).read_bytes())
        ctx.close()
        ctx, pg = nova()
        entrar(pg, "saude@exemplo.invalid"); pg.goto(f"{RAIZ}/plano-anual"); foto(pg, "12_painel_secretaria_travada.png"); varre(pg, "painel_secretaria")
        ctx.close()
        ctx, pg = nova(390, 844)
        pg.goto(f"{RAIZ}/entrar"); foto(pg, "13_celular_login.png")
        entrar(pg, "central@exemplo.invalid"); pg.goto(f"{RAIZ}/plano-anual"); foto(pg, "14_celular_painel.png"); foto(pg, "15_celular_painel_inteiro.png", True)
        pg.click(".menu-botao"); pg.wait_for_timeout(500); pg.screenshot(path=str(saida / "16_celular_menu.png"))
        achados["celular_sem_rolagem_lateral"] = pg.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        ctx.close()
        ctx, pg = nova(768, 1024)
        entrar(pg, "central@exemplo.invalid"); pg.goto(f"{RAIZ}/plano-anual"); foto(pg, "17_tablet_painel.png")
        ctx.close()
        ctx, pg = nova(320, 640)
        entrar(pg, "central@exemplo.invalid"); pg.goto(f"{RAIZ}/plano-anual")
        achados["320px_sem_rolagem_lateral"] = pg.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        ctx.close()
        ctx, pg = nova(1440, 900, "reduce")
        entrar(pg, "central@exemplo.invalid"); pg.goto(f"{RAIZ}/plano-anual"); pg.wait_for_timeout(200)
        achados["movimento_reduzido_numero_pronto"] = pg.inner_text("[data-count]") == "580"
        achados["movimento_reduzido_sem_animacao_nas_linhas"] = pg.evaluate("getComputedStyle(document.querySelector('tbody tr')).animationName") == "none"
        ctx.close()
        navegador.close()
    servidor.shutdown()
    for k, v in achados.items():
        print(k, v)


if __name__ == "__main__":
    args = sys.argv[1:]
    axe = args[args.index("--axe") + 1] if "--axe" in args else None
    main(Path(args[0]), axe)
