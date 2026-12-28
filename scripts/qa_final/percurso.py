"""Ponto 1, o percurso inteiro: três compras andam pelas 9 etapas, do pedido ao Pronto para publicar, clicando nos botões da página como as pessoas clicam.

Entrada: as três compras de COMPRAS e as pessoas de verdade: a secretaria, o setor de compras e quem dá o parecer no estudo e no termo. Quem autoriza a despesa hoje não entra no sistema:
o setor de compras registra a autorização dele, com o parecer do jurídico e o orçamento, e a prova anota isso na etapa 8.
O que acontece: cada etapa é uma função. A etapa que a tela diz que ainda não foi ligada sai como "não existe ainda", e as de depois dela saem como "não rodou". Só o resto é falha.
Saída: percurso.jsonl, uma linha por etapa de cada compra, com a imagem, os segundos da tela mais lenta e o que apareceu. No ar, a compra é aberta pela conta de teste e apagada no fim."""
from __future__ import annotations

import re
import time

from comum import AVISO, NAO_EXISTE, NAO_RODOU, REGUA_S, Anota, NaoExisteAinda, Pessoa
from lugar import aberto

ETAPAS = ("Pedido", "Modelo", "Estudo técnico", "Preços", "Termo de referência", "Requisição", "Edital e minuta", "Aprovações", "Pronto para publicar")
COMPRAS = ({"nome": "material simples", "quem": "saude", "itens": [("papel sulfite a4 branco", "1.000"), ("papel toalha", "40")], "modelo": True},
           {"nome": "serviço mensal", "quem": "saude", "itens": [("serviço de limpeza e conservação predial", "12")], "modelo": True},
           {"nome": "o que ninguém comprou antes", "quem": "educacao", "itens": [("drone submarino para inspecionar galerias de água de chuva", "2")], "modelo": False})
PARA_ESCREVER_S = 300      # cada documento sai em até 5 minutos (frente 1 do plano)
COMPRA = r"/compra\?processo="


class Percurso:
    def __init__(self, compra: dict, dela: Pessoa, parecer: Pessoa, central: Pessoa, anota: Anota) -> None:
        self.compra, self.dela, self.parecer, self.central, self.anota, self.numero, self.nota = compra, dela, parecer, central, anota, 0, ""

    def abre(self, quem: Pessoa) -> Pessoa:
        quem.abre(f"/compra?processo={self.numero}")
        return quem

    def escreve(self, quem: Pessoa, botao: str) -> None:
        quem.clica(botao, vai="/documento")
        antes = time.monotonic()
        quem.clica(botao, exato=False)
        quem.espera(re.compile("Escrito em"), PARA_ESCREVER_S)
        self.nota = f"escrito em {time.monotonic() - antes:.0f} s"

    def completa(self, quem: Pessoa) -> None:
        """O dado que só a prefeitura sabe segura o envio. A pessoa corrige cada parte que tem um."""
        for _ in range(12):
            falta = quem.pg.locator("[id^=parte-]", has_text="[FALTA").first
            if not falta.count():
                return
            n = (falta.get_attribute("id") or "").rsplit("-", 1)[1]
            falta.locator("[data-abre]").first.click()
            campo = quem.pg.locator(f"#texto-{n}")
            campo.fill(re.sub(r"\[FALTA:[^\]]*\]", "20/01/2027, conforme a prefeitura informou", campo.input_value()))
            quem.pg.click(f"#corrigir-{n} button[type=submit]")
            quem.pg.locator(f"#parte-{n}", has_text="20/01/2027").first.wait_for()
            self.nota += ", com dado que faltava escrito à mão"

    def envia(self, quem: Pessoa) -> None:
        quem.pg.locator("#fim form button.primary").first.click()
        quem.pg.wait_for_url(re.compile(COMPRA))

    def aprova(self, quem: Pessoa) -> None:
        self.abre(quem).clica("Aprovar")
        quem.pg.wait_for_url(re.compile(COMPRA))
        quem.pg.wait_for_load_state()

    # as nove etapas, na ordem
    def pedido(self) -> None:
        p = self.dela
        p.abre("/pedido")
        for n, (texto, quantidade) in enumerate(self.compra["itens"], 1):
            p.pg.fill(f"#t_{n}", texto)
            p.pg.fill(f"#n_{n}", quantidade)
        p.pg.press(f"#n_{len(self.compra['itens'])}", "Tab")
        for n in range(1, len(self.compra["itens"]) + 1):
            p.pg.locator(f"[name=i_{n}]").first.wait_for(state="attached", timeout=30_000)
        p.clica("Abrir pedido", vai=COMPRA)
        self.numero = int(re.search(r"processo=(\d+)", p.pg.url)[1])
        if hasattr(p.lugar, "aberta"):
            p.lugar.aberta(self.numero)      # no ar, a limpeza precisa conhecer a compra
        p.abre(f"/documento?processo={self.numero}&tipo=pedido")
        for _, quantidade in self.compra["itens"]:
            inteiro = quantidade.replace(".", "")
            assert re.search(rf"(?<!\d)({re.escape(quantidade)}|{inteiro})(?!\d)", p.texto()), f"a quantidade {quantidade} não está no documento do pedido"

    def modelo(self) -> None:
        p = self.abre(self.dela)
        p.clica("Escolher o modelo", vai="/compras-parecidas")
        p.pg.locator(".compras-parecidas .compra, .rodape-da-escolha").first.wait_for(timeout=60_000)
        tem = p.pg.get_by_role("button", name="Continuar com esta").first
        self.nota = "seguiu com uma compra parecida" if self.compra["modelo"] and tem.count() else "seguiu sem modelo"
        p.clica("Continuar com esta" if self.compra["modelo"] and tem.count() else "Escrever sem modelo", vai=COMPRA)
        p.espera("O próximo passo é o estudo técnico.")

    def estudo(self) -> None:
        self.documento(self.dela, "Escrever o estudo técnico", self.parecer)

    def documento(self, quem: Pessoa, botao: str, responde: Pessoa) -> None:
        self.escreve(self.abre(quem), botao)
        self.completa(quem)
        self.envia(quem)
        self.aprova(responde)

    def precos(self) -> None:
        self.abre(self.dela).clica("Conferir os preços", vai="/precos")
        self.dela.espera("Valor da compra: R$", 60)
        valor = re.search(r"Valor da compra: (R\$ ?[\d.,]+)", self.dela.texto())[1]
        self.dela.clica("Enviar ao setor de compras", vai=COMPRA)
        self.abre(self.central).clica("Conferir e fechar o valor", vai="/precos")
        self.central.espera("Valor da compra: R$", 60)
        assert valor in self.central.texto(), f"a secretaria viu {valor}, e o setor de compras vê outro valor"
        self.central.clica("Fechar o valor", vai=COMPRA)
        self.nota = f"valor fechado em {valor}"

    def termo(self) -> None:
        self.documento(self.dela, "Escrever o termo de referência", self.parecer)

    def requisicao(self) -> None:
        self.documento(self.dela, "Escrever a requisição", self.central)
        self.central.espera("Falta registrar a aprovação do orçamento").clica("Registrar: há dinheiro")
        self.central.espera("O próximo passo é o edital e a minuta.")

    def edital(self) -> None:
        self.escreve(self.abre(self.central), "Escrever o edital e a minuta")
        self.completa(self.central)
        self.central.clica("Minuta do contrato", dentro=".abas-do-edital", vai="tipo=minuta_do_contrato")
        self.central.espera(re.compile("Escrito em"), PARA_ESCREVER_S)
        self.completa(self.central)
        self.central.clica("Mandar para as aprovações", dentro="#fim", vai=COMPRA)

    def aprovacoes(self) -> None:
        self.abre(self.central).espera("Falta registrar a aprovação do jurídico").clica("Registrar: parecer favorável")
        self.central.espera("Falta registrar a aprovação da autoridade").clica("Registrar: autorizada")
        self.nota = "quem registrou o parecer do jurídico e a autorização da despesa foi o setor de compras, porque os dois respondem fora do sistema"

    def pronto(self) -> None:
        for quem in (self.central, self.dela):
            self.abre(quem).espera("O edital está pronto para publicar.")

    def anda(self) -> None:
        parou = ""
        for n, (etapa, faz) in enumerate(zip(ETAPAS, (self.pedido, self.modelo, self.estudo, self.precos, self.termo, self.requisicao, self.edital, self.aprovacoes, self.pronto), strict=True), 1):
            nome, rotulo = f"{self.compra['nome']}, etapa {n}, {etapa}", {"etapa": etapa, "compra": self.compra["nome"], "numero_da_etapa": n}
            if parou:
                self.anota(nome, NAO_RODOU, f"esperava a etapa {parou}", **rotulo)
                continue
            gente = list({id(p): p for p in (self.dela, self.parecer, self.central)}.values())
            for p in gente:
                p.tempos, p.erros = [], []
            self.nota = ""
            try:
                faz()
                erros = [f"erro no código da página de {p.quem}: {p.erros[0]}" for p in gente if p.erros]
                situacao, viu = not erros, "; ".join(erros) or self.nota
            except NaoExisteAinda as erro:
                situacao, viu, parou = NAO_EXISTE, str(erro), etapa
            except Exception as erro:  # noqa: BLE001 - a etapa que quebra é o resultado, com a imagem de cada pessoa
                situacao, viu, parou = False, f"{type(erro).__name__}: {str(erro).splitlines()[0][:220]}. {self.nota}", etapa
            imagens = [p.foto(self.anota.pasta, f"{nome}_{p.quem}") for p in gente]
            tempos = sorted(((s, rota) for p in gente for rota, s in p.tempos), reverse=True)
            self.anota(nome, situacao, viu, imagem=" ".join(filter(None, imagens)), segundos_da_mais_lenta=tempos[0][0] if tempos else None, **rotulo)
            if tempos and situacao is True:
                self.anota(f"{nome}: telas em até 3 segundos", tempos[0][0] <= REGUA_S, f"{tempos[0][1]} levou {tempos[0][0]} s", gravidade=AVISO, etapa=etapa, compra=self.compra["nome"])


def roda(a) -> int:
    anota = Anota("percurso", a.saida, a.onde, a.motor)
    with aberto(a) as (lugar, navegador):
        gente: dict[str, Pessoa] = {}
        for compra in (c for c in COMPRAS if c["nome"].startswith(a.so)):
            parecer = "aprova" if compra["quem"] == "saude" else "aprova_educacao"
            for quem in (compra["quem"], parecer, "central"):
                gente[quem] = gente.get(quem) or Pessoa(navegador, lugar, quem, largura=a.largura or 1280)
            Percurso(compra, gente[compra["quem"]], gente[parecer], gente["central"], anota).anda()
    return anota.resumo()
