"""O que os programas do QA final dividem: a pessoa com a sessão dela no navegador escondido, e a anotação de cada resultado.

Entrada: o lugar da prova (copia.py ou ar.py), o motor (webkit é o do Safari, chromium é o do Chrome) e a pasta da saída.
O que acontece: cada conferência vira uma linha em <pasta>/<ponto>.jsonl, com o nome, a situação, o que apareceu na tela, a imagem, a gravidade e a hora.
Saída: as linhas, que a folha (folha.py) lê. As situações são quatro: passou, falhou, não existe ainda (a parte não subiu) e não rodou (uma etapa antes dela parou)."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path

PASSOU, FALHOU, NAO_EXISTE, NAO_RODOU = "passou", "falhou", "não existe ainda", "não rodou"
IMPEDE, AVISO, LISTA = "impede", "aviso", "lista"          # a gravidade da parte 5 do plano
REGUA_S = 3.0                                              # segundos por tela, a régua do Ramon
# o que a tela diz quando a parte ainda não foi ligada (contato/tela_do_documento.py, SEM_REDATOR) e o que os pacotes novos usam no mesmo caso
AINDA_NAO = re.compile(r"ainda não (foi|está|estão) (ligad|pront|no ar|disponíve)|não foi ligado neste sistema|página não encontrada", re.I)


class NaoExisteAinda(Exception):
    """A parte do sistema que a prova procurou ainda não subiu."""


class Anota:
    def __init__(self, ponto: str, pasta: Path, onde: str, motor: str = "") -> None:
        self.ponto, self.pasta, self.onde, self.motor, self.linhas = ponto, pasta, onde, motor, []
        (pasta / "imagens").mkdir(parents=True, exist_ok=True)
        self.arquivo = pasta / f"{ponto}.jsonl"

    def __call__(self, nome: str, situacao: str | bool, viu: str = "", *, gravidade: str = IMPEDE, etapa: str = "", imagem: str = "", **mais) -> bool:
        situacao = {True: PASSOU, False: FALHOU}.get(situacao, situacao)
        linha = {"hora": datetime.now().strftime("%d/%m/%Y %H:%M:%S"), "ponto": self.ponto, "onde": self.onde, "motor": self.motor, "etapa": etapa, "nome": nome, "situacao": situacao,
                 "viu": " ".join(viu.split())[:600], "gravidade": gravidade, "imagem": imagem, **mais}
        self.linhas.append(linha)
        with self.arquivo.open("a", encoding="utf-8") as f:
            f.write(json.dumps(linha, ensure_ascii=False) + "\n")
        print(f"{situacao.upper():17s} {nome}" + (f" | {linha['viu'][:150]}" if situacao != PASSOU and viu else ""), flush=True)
        return situacao == PASSOU

    def resumo(self) -> int:
        conta = {s: sum(x["situacao"] == s for x in self.linhas) for s in (PASSOU, FALHOU, NAO_EXISTE, NAO_RODOU)}
        print(f"{self.ponto}: " + ", ".join(f"{n} {s}" for s, n in conta.items() if n) + f". Linhas em {self.arquivo}", flush=True)
        return 1 if conta[FALHOU] else 0


class Pessoa:
    """Uma pessoa com a sessão dela. `chave` é o e-mail e a senha, que ficam só na memória."""

    def __init__(self, navegador, lugar, quem: str, *, largura: int = 1280, altura: int = 800, celular: bool = False) -> None:
        self.lugar, self.quem, self.erros, self.recusas, self.tempos = lugar, quem, [], [], []
        self.ctx = navegador.new_context(viewport={"width": largura, "height": altura}, locale="pt-BR", timezone_id="America/Sao_Paulo", accept_downloads=True)
        self.ctx.set_default_timeout(20_000)
        self.pg = self.aba()
        if quem != "ninguem":
            self.entra()

    def aba(self):
        pg = self.ctx.new_page()
        pg.on("pageerror", lambda e: self.erros.append(str(e)[:200]))
        pg.on("dialog", lambda d: d.accept())
        pg.on("response", lambda x: self.recusas.append((x.status, x.request.method, x.url)) if x.status >= 400 and x.url.startswith(self.lugar.raiz) else None)
        return pg

    def entra(self, pg=None) -> None:
        pg = pg or self.pg
        email, senha = self.lugar.chave(self.quem)
        pg.goto(self.lugar.raiz + "/entrar")
        pg.fill("#email", email)
        pg.fill("#senha", senha)
        pg.click("form button[type=submit]")
        pg.wait_for_url(lambda u: "/entrar" not in u)

    def abre(self, rota: str) -> int:
        """Abre a página, anota os segundos e devolve o código da resposta."""
        antes = time.monotonic()
        r = self.pg.goto(self.lugar.raiz + rota)
        self.tempos.append((rota.split("?")[0], round(time.monotonic() - antes, 2)))
        return r.status if r else 0

    def texto(self, onde: str = "body") -> str:
        return " ".join(self.pg.locator(onde).first.inner_text().split())

    def tem(self, texto: str | re.Pattern, onde: str = "body") -> bool:
        return self.pg.locator(onde).first.get_by_text(texto).count() > 0

    def espera(self, texto: str | re.Pattern, segundos: float = 20) -> "Pessoa":
        self.pg.get_by_text(texto).first.wait_for(timeout=segundos * 1000)
        return self

    def clica(self, nome: str, *, dentro: str = "body", vai: str = "", exato: bool = True) -> float:
        """Clica no botão ou no link com este nome, conta os segundos até a página nova, e diz que a parte não existe quando a tela mesma diz isso."""
        alvo = self.pg.locator(dentro).get_by_role("button", name=nome, exact=exato).or_(self.pg.locator(dentro).get_by_role("link", name=nome, exact=exato)).locator("visible=true").first
        try:
            alvo.wait_for(timeout=8_000)
        except Exception:  # noqa: BLE001 - sem o botão, a tela diz se a parte ainda não existe
            if AINDA_NAO.search(self.texto()):
                raise NaoExisteAinda(f"sem o botão {nome}: {AINDA_NAO.search(self.texto())[0]}") from None
            raise
        if alvo.is_disabled():
            motivo = self.texto(dentro if dentro != "body" else "main")
            raise NaoExisteAinda(f"{nome} está apagado: {AINDA_NAO.search(motivo)[0]}") if AINDA_NAO.search(motivo) else AssertionError(f"o botão {nome} está apagado, e a tela não diz por quê")
        antes = time.monotonic()
        alvo.click()
        if vai:
            self.pg.wait_for_url(re.compile(vai))
            self.pg.wait_for_load_state()
        segundos = round(time.monotonic() - antes, 2)
        self.tempos.append((f"{nome} ({vai or 'na mesma página'})", segundos))
        return segundos

    def foto(self, pasta: Path, nome: str) -> str:
        arquivo = pasta / "imagens" / (re.sub(r"[^a-z0-9]+", "_", nome.lower().translate(str.maketrans("áàâãéêíóôõúç", "aaaaeeiooouc"))).strip("_")[:90] + ".png")
        try:
            self.pg.screenshot(path=str(arquivo), full_page=True, animations="disabled")
        except Exception:  # noqa: BLE001 - a página trocou no meio da foto, e a prova segue sem ela
            return ""
        return str(arquivo)

    def fecha(self) -> None:
        self.ctx.close()


def lentas(pessoas: list[Pessoa]) -> list[str]:
    """As telas que passaram da régua de 3 segundos, com o tempo de cada uma."""
    return [f"{rota} em {s} s" for p in pessoas for rota, s in p.tempos if s > REGUA_S]
