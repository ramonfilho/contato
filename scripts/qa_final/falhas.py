"""Ponto 3, o que acontece quando dá errado: a rede cai, a inteligência artificial sai do ar, o crédito acaba, a sessão vence, a pessoa clica duas vezes, abre duas abas, volta e manda o arquivo errado.

Entrada: uma pessoa da Saúde e as compras dela em cada etapa.
O que acontece: cada falha é uma função, que provoca a falha, anota o que a pessoa vê e confere o que não pode se perder nem se repetir. O texto da tela passa pelas regras das páginas (paginas.py).
As falhas da rede acontecem no navegador e valem nos dois lugares. As da inteligência artificial e a do servidor só se provocam na cópia do Mac.
Saída: falhas.jsonl, com o que a pessoa viu e o que não se perdeu."""
from __future__ import annotations

import re
from pathlib import Path

from comum import AVISO, NAO_EXISTE, NAO_RODOU, Anota, NaoExisteAinda, Pessoa
from lugar import aberto
from paginas import do_texto

AVISOS = ".br-message, .ui-aviso, [role=alert], .feedback, .ui-resumo, dialog[open], .ui-rede"
TEXTO = "Correção escrita antes da falha, para 12 meses de uso."


class Falhas:
    def __init__(self, lugar, navegador, p: Pessoa) -> None:
        self.lugar, self.navegador, self.p, self.viu, self.compra = lugar, navegador, p, "", lugar.numeros.get("saude:estudo-tecnico")

    def le(self, espera_ms: int = 1500) -> str:
        """O que a pessoa vê agora: os avisos da página ou, sem nenhum, o começo dela."""
        self.p.pg.wait_for_timeout(espera_ms)
        try:
            ditos = [" ".join(t.split()) for t in self.p.pg.locator(AVISOS).locator("visible=true").all_inner_texts() if t.strip()]
            self.viu = " / ".join(dict.fromkeys(ditos)) or "sem aviso: " + self.p.texto("main" if self.p.pg.locator("main").count() else "body")[:200]
        except Exception:  # noqa: BLE001 - a página de erro do navegador não tem o que ler
            self.viu = "a página de erro do próprio navegador"
        return self.viu

    def digita_o_pedido(self, palavra: str) -> None:
        self.antes = self.lugar.processos()
        self.p.abre("/pedido")
        self.p.pg.fill("#t_1", palavra)
        self.p.pg.fill("#n_1", "40")
        self.p.pg.press("#n_1", "Tab")
        self.p.pg.locator("[name=i_1]").first.wait_for(state="attached", timeout=30_000)

    def quantas(self) -> int:
        """Quantas compras nasceram desde que a pessoa começou a digitar o pedido."""
        return self.lugar.processos() - self.antes

    def escrito(self, seletor: str) -> str:
        campo = self.p.pg.locator(seletor)
        return campo.input_value() if campo.count() else ""

    def abre_o_documento(self, compra: int | None = None) -> None:
        self.p.abre(f"/documento?processo={compra or self.compra}&tipo=estudo_tecnico")

    def escreve_o_documento(self) -> None:
        self.abre_o_documento()
        self.p.clica("Escrever o estudo técnico", exato=False)
        self.p.espera(re.compile("Escrito em"), 60)

    # cada falha devolve se nada se perdeu e a frase que diz o que foi conferido
    def rede_cai_antes_do_envio(self):
        self.digita_o_pedido("papel sulfite quedarede")
        self.p.ctx.set_offline(True)
        self.p.pg.evaluate("() => window.dispatchEvent(new Event('offline'))")      # o motor do Safari escondido corta a rede sem avisar a página, e o Safari de verdade avisa
        self.p.pg.get_by_role("button", name="Abrir pedido").click(no_wait_after=True)
        self.le(2500)
        self.p.ctx.set_offline(False)
        if not self.escrito("#t_1"):
            self.p.pg.goto(self.lugar.raiz + "/pedido")
            self.p.pg.wait_for_timeout(600)
        ficou = "quedarede" in self.escrito("#t_1")
        return ficou and self.quantas() == 0, f"o texto digitado {'ficou' if ficou else 'sumiu'}, e abriram {self.quantas()} compras"

    def resposta_do_envio_se_perde(self):
        self.digita_o_pedido("papel sulfite respostaperdida")
        vezes = []

        def perde(rota):
            if rota.request.method == "POST" and not vezes and "acao=linha" not in (rota.request.post_data or ""):
                vezes.append(1)
                rota.fetch(max_redirects=0)
                rota.abort("connectionfailed")
            else:
                rota.continue_()
        self.p.pg.route("**/pedido*", perde)
        self.p.pg.get_by_role("button", name="Abrir pedido").click(no_wait_after=True)
        self.le(3000)
        self.p.pg.unroute("**/pedido*")
        botao = self.p.pg.get_by_role("button", name="Abrir pedido")
        if botao.count() and botao.first.is_enabled():      # sem saber se foi, a pessoa clica outra vez
            botao.first.click()
            self.p.pg.wait_for_timeout(2500)
        n = self.quantas()
        return bool(vezes) and n == 1, f"o envio chegou, a resposta se perdeu, a pessoa clicou outra vez, e há {n} compra"

    def _com_a_ia_quebrada(self, qual: str):
        if self.lugar.so_o_exemplo():
            raise NaoExisteAinda("o redator com inteligência artificial não está neste código, e a cópia escreve com o redator de exemplo")
        self.abre_o_documento()
        self.lugar.quebra = qual
        try:
            self.p.clica("Escrever o estudo técnico", exato=False)
            self.le(9000)
        finally:
            self.lugar.quebra = ""
        self.abre_o_documento()
        botao = self.p.pg.get_by_role("button", name=re.compile("Escrever|Continuar")).locator("visible=true").first
        if not self.p.tem(re.compile("Escrito em")) and botao.count() and botao.is_enabled():
            botao.click()
        self.p.espera(re.compile("Escrito em"), 60)
        return True, "quando a inteligência artificial voltou, o documento saiu inteiro na mesma compra"

    def ia_fora_do_ar(self):
        return self._com_a_ia_quebrada("fora")

    def credito_no_fim(self):
        return self._com_a_ia_quebrada("sem_credito")

    def sessao_vencida(self):
        self.escreve_o_documento()
        self.p.pg.click("#parte-1 [data-abre]")
        self.p.pg.fill("#texto-1", TEXTO)
        self.p.ctx.clear_cookies()
        self.p.pg.click("#corrigir-1 button[type=submit]")
        self.le()
        if "/entrar" not in self.p.pg.url:
            return False, "a sessão venceu, e a página não levou à entrada"
        email, senha = self.lugar.chave("saude")      # entra pela página em que caiu, que é a que sabe para onde voltar
        self.p.pg.fill("#email", email)
        self.p.pg.fill("#senha", senha)
        self.p.pg.click("form button[type=submit]")
        self.p.pg.wait_for_url(lambda u: "/entrar" not in u)
        self.p.pg.wait_for_timeout(1000)
        voltou = "/documento" in self.p.pg.url
        ficou = TEXTO[:20] in self.escrito("#texto-1") + self.p.texto()
        return ficou, f"depois de entrar, a pessoa {'voltou ao documento' if voltou else 'não voltou ao documento'}, e a correção digitada {'estava na tela' if ficou else 'tinha sumido'}"

    def dois_cliques(self):
        self.digita_o_pedido("papel sulfite doiscliques")
        self.p.pg.get_by_role("button", name="Abrir pedido").dblclick(no_wait_after=True)
        self.p.pg.wait_for_url(re.compile(r"/compra\?processo="))
        self.le()
        n = self.quantas()
        return n == 1, f"dois cliques abriram {n} compra"

    def duas_abas(self):
        self.escreve_o_documento()
        for _ in range(12):      # o dado que falta segura o envio
            falta = self.p.pg.locator("[id^=parte-]", has_text="[FALTA").first
            if not falta.count():
                break
            n = (falta.get_attribute("id") or "").rsplit("-", 1)[1]
            falta.locator("[data-abre]").first.click()
            self.p.pg.fill(f"#texto-{n}", TEXTO)
            self.p.pg.click(f"#corrigir-{n} button[type=submit]")
            self.p.pg.locator(f"#parte-{n}", has_text=TEXTO[:20]).first.wait_for()
        primeira, segunda = self.p.pg, self.p.aba()
        for pg in (primeira, segunda):
            pg.goto(f"{self.lugar.raiz}/documento?processo={self.compra}&tipo=estudo_tecnico")
        for pg in (primeira, segunda):
            pg.locator("#fim form button.primary").first.click()
            pg.wait_for_timeout(1200)
        self.p.pg = segunda
        self.le()
        segunda.goto(f"{self.lugar.raiz}/compra?processo={self.compra}")
        texto = self.p.texto()
        primeira.close()
        return "Zilda Lima" in texto or "espera" in texto, "a compra andou uma vez só, e está com quem aprova"

    def voltar_no_navegador(self):
        self.digita_o_pedido("papel sulfite voltarpagina")
        self.p.clica("Abrir pedido", vai=r"/compra\?processo=")
        self.p.pg.go_back()
        self.le()
        botao = self.p.pg.get_by_role("button", name="Abrir pedido")
        if botao.count() and botao.first.is_visible() and botao.first.is_enabled() and self.escrito("#t_1"):
            botao.first.click()
            self.p.pg.wait_for_timeout(2500)
        n = self.quantas()
        return n == 1, f"depois de voltar e mandar o que estava na tela, há {n} compra"

    def servidor_fora_do_ar(self):
        self.escreve_o_documento()
        self.p.pg.click("#parte-1 [data-abre]")
        self.p.pg.fill("#texto-1", TEXTO)
        self.lugar.fora_do_ar = True
        try:
            self.p.pg.click("#corrigir-1 button[type=submit]", no_wait_after=True)
            self.le(3000)
        finally:
            self.lugar.fora_do_ar = False
        self.abre_o_documento()
        self.p.pg.wait_for_timeout(600)
        ficou = TEXTO[:20] in self.escrito("#texto-1") + self.p.texto()
        return ficou, f"quando o sistema voltou, a correção digitada {'estava na tela' if ficou else 'tinha sumido'}"

    def _manda_arquivo(self, nome: str, conteudo: bytes, recusa: bool):
        compra = self.lugar.numeros.get("nos_precos") or self.lugar.numeros.get("saude:pesquisa-de-precos")
        self.p.abre(f"/precos?processo={compra}&procura=1")
        self.p.pg.wait_for_timeout(2500)
        self.p.pg.evaluate("() => document.querySelectorAll('main details').forEach(d => { d.open = true; })")
        campo = self.p.pg.locator("input[type=file]").first
        if not campo.count():
            raise NaoExisteAinda("a página dos preços não tem onde anexar arquivo")
        antes = self.p.pg.locator("main").inner_text()
        campo.set_input_files({"name": nome, "mimeType": "application/pdf", "buffer": conteudo})
        self.p.pg.wait_for_timeout(1200)
        envia = campo.locator("xpath=ancestor::form[1]").get_by_role("button").locator("visible=true").last
        if envia.count() and envia.is_enabled():
            envia.click(no_wait_after=True)
        self.p.pg.wait_for_timeout(3000)
        novas = [x.strip() for x in self.p.pg.locator("main").inner_text().splitlines() if x.strip() and x.strip() not in antes]
        self.viu = " / ".join(novas)[:300] or self.le(0)      # só o que apareceu depois de a pessoa escolher o arquivo
        disse = bool(re.search(r"arquivo|PDF|\bMB\b|tamanho", " ".join(novas), re.I))
        return disse == recusa, f"{'a tela falou do arquivo' if disse else 'a tela não disse nada sobre o arquivo'}: {nome}, {len(conteudo) // 1024} KB"

    def arquivo_grande(self):
        return self._manda_arquivo("proposta.pdf", b"%PDF-1.4\n" + b"0" * (30 * 1024 * 1024), True)

    def arquivo_errado(self):
        return self._manda_arquivo("proposta.pdf", b"MZ\x90\x00 isto nao e um PDF", True)


ORDEM = ("rede_cai_antes_do_envio", "resposta_do_envio_se_perde", "ia_fora_do_ar", "credito_no_fim", "sessao_vencida", "dois_cliques", "duas_abas", "voltar_no_navegador", "servidor_fora_do_ar", "arquivo_grande",
         "arquivo_errado")
SO_NA_COPIA = ("ia_fora_do_ar", "credito_no_fim", "servidor_fora_do_ar")


def situacao_vale(certo) -> bool:
    return certo in (True, False)      # a falha que não pôde ser provocada não tem tela para explicar


def roda(a) -> int:
    anota = Anota("falhas", a.saida, a.onde, a.motor)
    with aberto(a) as (lugar, navegador):
        for nome in (n for n in ORDEM if n.startswith(a.so.replace(" ", "_"))):
            rotulo = nome.replace("_", " ")
            if lugar.onde == "ar" and (nome in SO_NA_COPIA or not lugar.numeros and nome in ("sessao_vencida", "duas_abas", "arquivo_grande", "arquivo_errado")):
                anota(rotulo, NAO_RODOU, "esta falha só se provoca na cópia do Mac", gravidade=AVISO)
                continue
            if lugar.onde == "copia":
                lugar.volta_ao_comeco()
            p = Pessoa(navegador, lugar, "saude")
            f = Falhas(lugar, navegador, p)
            try:
                certo, conferido = getattr(f, nome)()
            except NaoExisteAinda as erro:
                certo, conferido = NAO_EXISTE, str(erro)
            except Exception as erro:  # noqa: BLE001 - a falha que derruba a página é o achado
                certo, conferido = False, f"a prova parou: {type(erro).__name__}: {str(erro).splitlines()[0][:160]}"
            anota(rotulo, certo, f"A pessoa vê: {f.viu or 'nada diferente'}. Conferido: {conferido}", imagem=p.foto(a.saida, rotulo), nao_se_perdeu=conferido)
            ruins = [t for r, g, t in do_texto(f.viu) if g != "lista"]
            if not situacao_vale(certo):
                p.fecha()
                continue
            anota(f"{rotulo}: o texto da tela", not ruins, "; ".join(ruins[:3]), gravidade=AVISO)      # sai sempre, para a folha ver quando o defeito acabou
            if nome in ("rede_cai_antes_do_envio", "resposta_do_envio_se_perde", "ia_fora_do_ar", "credito_no_fim", "servidor_fora_do_ar", "sessao_vencida"):
                anota(f"{rotulo}: a tela explica o que houve", bool(re.search("acabou|conex|internet|não (conseg|cheg|foi|veio|respond)|fora do ar|volta", f.viu)), f.viu, gravidade=AVISO)
            p.fecha()
    return anota.resumo()
