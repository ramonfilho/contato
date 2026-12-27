"""O sorteio dos leitores do Portal Nacional, com a rodada cortada em qualquer momento (25/12/2026).

Para que serve: seis conferências seguidas acharam, cada uma, mais um jeito de um leitor dar um dia por lido com compra sem ler, sem
aviso. Cada conferente escreveu o seu sorteio. Este junta os quatro, com semente fixa, para o próximo erro dessa classe cair aqui.

Entrada: os leitores de verdade e um Portal de mentira, com páginas de 10 compras para andar rápido.
O que acontece: em cada cenário a lista do dia sobe, desce ou faz as duas coisas enquanto é lida. As primeiras chamadas são cortadas num
momento sorteado, ou logo depois da resposta que mostrou uma mudança: o tempo acaba, o Portal cai, o banco recusa a gravação ou a nuvem
mata a função. Páginas vazias e quedas soltas vêm no meio. Depois nada mais muda nem é cortado, e o leitor roda até dar o dia por lido.
Saída: os cenários em que o dia foi dado por lido com compra sem ler, e os que nunca fecharam. As duas listas têm de ser vazias.

A lista muda no máximo uma vez entre duas respostas, e sempre antes de uma resposta com item. Fora disso o Portal não mostra a mudança a
ninguém: uma compra que entra e outra que sai entre os mesmos dois pedidos deixam o total igual, e esse limite está declarado no pacote."""
from __future__ import annotations

import json
import random
import sys
import urllib.parse
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from carga_mapa import armazem as arm  # noqa: E402
from carga_mapa import evento, laco, leitor_lento, pncp, publicacao  # noqa: E402

PAGINA = 10
CHAMADAS_CORTADAS = 4  # as primeiras, em que a lista ainda muda
MAXIMO_DE_CHAMADAS = 60
CFG = laco.Config(grava_publicacao=True, grava_contratos=True, paginas_releitura=60, paginas_max=250)


class Morte(BaseException):
    """A nuvem matou a função: nada mais dela acontece, nem o que roda no fim."""


def _item(numero: int, quando: str) -> dict:
    """Uma compra que serve também de contrato, com o que os leitores e a tabela publicacao pedem."""
    chave = f"{numero:014d}-1-{numero:06d}/2026"
    return {"numeroControlePNCP": chave, "numeroControlePncpCompra": chave, "dataPublicacaoPncp": quando, "dataAtualizacaoGlobal": quando,
            "dataEncerramentoProposta": None, "objetoCompra": f"objeto {numero}", "objetoContrato": f"objeto {numero}", "modalidadeId": 8,
            "valorGlobal": 10.0, "dataAssinatura": quando[:10], "niFornecedor": "00000000000191", "tipoContrato": {"id": 1, "nome": "Contrato"},
            "orgaoEntidade": {"cnpj": f"{numero:014d}", "razaoSocial": f"Prefeitura {numero}", "esferaId": "M", "poderId": "E"},
            "unidadeOrgao": {"ufSigla": "MG", "codigoIbge": "3101607", "municipioNome": "Alfenas"}}


class Mundo:
    """O Portal, o armazém e o banco de um cenário, com o corte da chamada de agora."""

    def __init__(self, r: random.Random, dia: str, seguinte: str) -> None:
        self.r, self.dia = r, dia
        self.lista = [_item(n, f"{dia}T08:{n // 60:02d}:{n % 60:02d}") for n in range(r.choice([37, 80, 140, 200]))]
        self.depois = _item(999_999, f"{seguinte}T08:00:00")  # a compra do dia seguinte, que prova que um dia vazio é vazio
        self.sentido, self.chance = r.choice(["sobe", "desce", "ambos", "ambos"]), r.choice([0.03, 0.12, 0.35, 0.8])
        self.subiu, self.corta_na_mudanca = r.random() < 0.5, r.random() < 0.5
        self.vazias, self.quedas = r.choice([0, 0, 0.03]), r.choice([0, 0, 0.03])
        self.muda, self.corte, self.pedidos, self.tempos, self.morto = True, ("nada", 0), 0, 0, False
        self.arquivos: dict[str, bytes] = {}
        self.banco = publicacao.BancoMemoria()
        grava = self.banco.gravar_publicacoes

        def gravar(lista: list[dict]) -> int:
            if self.corte[0] == "banco" and self.pedidos >= self.corte[1]:
                raise publicacao.PublicacaoNaoGravada("o banco recusou")
            return grava(lista)

        self.banco.gravar_publicacoes = gravar

    def comeca_chamada(self, corte: tuple[str, int]) -> None:
        self.corte, self.pedidos, self.tempos, self.morto = corte, 0, 0, False
        if self.corta_na_mudanca:
            self.corte = (corte[0], 10_000)  # até a lista mudar

    def tem_tempo(self) -> bool:
        self.tempos += 1
        return not (self.corte[0] == "tempo" and self.tempos >= self.corte[1])

    def ler(self, nome: str) -> bytes | None:
        return self.arquivos.get(nome)

    def gravar(self, nome: str, corpo: bytes) -> None:
        if not self.morto:
            self.arquivos[nome] = corpo

    def _mudar(self, pagina: int) -> None:
        sobe = self.sentido == "sobe" or self.sentido == "ambos" and self.subiu == (self.r.random() < 0.2)  # quase sempre, uma de cada vez
        quantas = len(self.lista) + (1 if sobe else -1)
        if quantas <= (pagina - 1) * PAGINA or quantas < 1:
            return  # a resposta viria vazia, e a mudança ficaria escondida
        onde = self.r.randrange(len(self.lista))
        if sobe:
            self.lista.insert(onde, _item(self.r.randrange(10_000, 10_000_000), self.lista[onde]["dataPublicacaoPncp"]))
        else:
            self.lista.pop(onde)
        self.subiu = sobe
        if self.corta_na_mudanca:
            self.corte = (self.corte[0], {"tempo": self.tempos + 1, "banco": self.pedidos}.get(self.corte[0], self.pedidos + 1))

    def buscar(self, url: str) -> tuple[int, bytes]:
        self.pedidos += 1
        if self.corte[0] == "morte" and self.pedidos >= self.corte[1]:
            self.morto = True
            raise Morte
        if self.corte[0] == "queda" and self.pedidos >= self.corte[1] or self.muda and self.r.random() < self.quedas:
            return 500, b""
        if self.muda and self.r.random() < self.vazias:
            return 204, b""
        pedido = {nome: valor[0] for nome, valor in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
        pagina, de, ate = int(pedido["pagina"]), pedido["dataInicial"], pedido["dataFinal"]
        if self.muda and de == ate == self.dia.replace("-", "") and self.r.random() < self.chance:
            self._mudar(pagina)
        todas = [i for i in [*self.lista, self.depois] if de <= i["dataPublicacaoPncp"][:10].replace("-", "") <= ate]
        fatia = todas[(pagina - 1) * PAGINA:pagina * PAGINA]
        if not fatia:
            return 204, b""
        return 200, json.dumps({"data": fatia, "totalRegistros": len(todas), "totalPaginas": -(-len(todas) // PAGINA)}).encode()

    def cliente(self) -> pncp.Cliente:
        return pncp.Cliente(buscar=self.buscar, dormir=lambda s: None, relogio=lambda: 0.0)

    def sem_ler(self) -> set[str]:
        return {i["numeroControlePNCP"] for i in self.lista} - {chave for _, chave in self.banco.publicacoes}


# Cada leitor entra com o dia dele, uma chamada na hora dada e a pergunta "este dia foi dado por lido?", feita depois da chamada.

class SoALeitura:
    """laco.ler_novos em lotes, com o ponto passado de uma chamada para a outra. É a leitura que conta, sem ninguém que grave o ponto."""

    dia, seguinte, passo, comeco = "2026-11-13", "2026-11-14", timedelta(minutes=15), datetime(2026, 11, 20, 10, 0)

    def __init__(self, mundo: Mundo) -> None:
        self.mundo, self.ponto, self.lido = mundo, None, False

    def chamada(self, agora: datetime) -> None:
        for _ in range(self.mundo.r.choice([1, 3, 30])):
            lido = laco.ler_novos(self.mundo.cliente(), "publicacao", self.dia.replace("-", ""), 8, self.ponto, parcial=True,
                                  paginas_max=self.mundo.r.choice([2, 3, 10]), tem_tempo=self.mundo.tem_tempo, fecha=agora.date())
            self.mundo.banco.gravar_publicacoes(publicacao.linhas(lido["novos"], "dataPublicacaoPncp"))
            self.ponto = None if lido["fim"] else lido["cursor"]
            self.lido = lido["fim"] and not lido["faltam"] and lido["vazia"] != "sem prova"
            if lido["fim"] or lido["erro"]:
                return

    def fechou(self) -> bool:
        return self.lido


class DiasFechados:
    """laco.reler_incompletos, a releitura que os leitores de 15 minutos e de hora em hora fazem dos dias já fechados."""

    dia, seguinte, passo, comeco = "2026-12-04", "2026-12-05", timedelta(minutes=15), datetime(2026, 12, 8, 12, 30)
    com_sobra = False

    def __init__(self, mundo: Mundo) -> None:
        self.mundo, self.lista = mundo, replace(laco.lista_de_compras(CFG, 8), parcial=mundo.r.random() < 0.5)
        for data in {*laco.dias_fechados(self.comeco), *laco.dias_fechados(self.comeco + timedelta(days=20))}:
            if data.isoformat() != self.dia:
                mundo.banco.gravar_leituras([publicacao.leitura(f"{data:%Y%m%d}", 8, 0)])
        if self.com_sobra:
            ja = mundo.r.sample(mundo.lista, int(len(mundo.lista) * mundo.r.choice([0.5, 0.8, 0.95])))
            fora = [_item(5_000 + n, f"{self.dia}T07:00:00") for n in range(mundo.r.randrange(1, 30))]
            mundo.banco.gravar_publicacoes(publicacao.linhas(ja + fora, "dataPublicacaoPncp"))

    def chamada(self, agora: datetime) -> None:
        laco.reler_incompletos(CFG, 8, self.mundo.cliente(), self.mundo, evento.PublicadorMemoria(), agora, self.mundo.tem_tempo,
                               self.mundo.banco, self.lista)

    def fechou(self) -> bool:
        """A chamada inteira, 25 horas depois da anterior, não pediu mais nada deste dia ao Portal."""
        return not self.mundo.muda and self.mundo.pedidos == 0


class DiasFechadosComSobra(DiasFechados):
    """O mesmo, com o banco já com parte do dia e com compras que saíram da lista, porque ele nunca apaga nenhuma."""

    com_sobra = True


class ReleituraDas6As11:
    """laco.reconciliar, a conferência das 6h às 11h."""

    dia, seguinte, passo, comeco = "2026-11-13", "2026-11-14", timedelta(minutes=20), datetime(2026, 11, 14, 6, 0)

    def __init__(self, mundo: Mundo) -> None:
        self.mundo = mundo

    def chamada(self, agora: datetime) -> None:
        laco.reconciliar(CFG, self.mundo.cliente(), self.mundo, evento.PublicadorMemoria(), agora, tem_tempo=self.mundo.tem_tempo,
                         registrar=lambda s: None, banco=self.mundo.banco)

    def fechou(self) -> bool:
        estado = arm.ler_json(self.mundo, arm.chave_reserva(laco.ROTA_RESERVA, 8)) or {}
        return self.dia in (estado.get("fechados") or {})


class ContratosAntigos:
    """leitor_lento.rodar, o leitor dos contratos antigos. O dia que ele relê e a conta continua sem bater sai em 'abaixo', com aviso."""

    dia, seguinte, passo, comeco = "2022-01-01", "2022-01-02", timedelta(hours=1), datetime(2026, 12, 14, 14, 0)

    def __init__(self, mundo: Mundo) -> None:
        self.mundo, self.paginas = mundo, mundo.r.choice([2, 3, 6, 12, 20])
        arm.gravar_json(mundo, leitor_lento.CHAVE_DO_ESTADO, {**leitor_lento.estado_inicial(self.comeco), "ate": self.dia})

    def chamada(self, agora: datetime) -> None:
        lento = leitor_lento.ClienteLento(buscar=self.mundo.buscar, dormir=lambda s: None, relogio=lambda: 0.0, tem_tempo=self.mundo.tem_tempo)
        leitor_lento.rodar(CFG, leitor_lento.Opcoes(ligado=True, paginas=self.paginas, horas_paradas=None), lento, self.mundo, self.mundo.banco,
                           lambda: agora, self.mundo.tem_tempo, registrar=lambda s: None)

    def fechou(self) -> bool:
        return bool(arm.ler_json(self.mundo, leitor_lento.CHAVE_DO_ESTADO)["terminou_em"])

    def avisou(self) -> bool:
        return bool(arm.ler_json(self.mundo, leitor_lento.CHAVE_DO_ESTADO)["abaixo"])


def cenario(leitor: type, semente: int) -> str | None:
    """Um dia inteiro. Devolve o que deu errado, ou None."""
    r = random.Random(semente)
    mundo = Mundo(r, leitor.dia, leitor.seguinte)
    lendo, agora = leitor(mundo), leitor.comeco
    for numero in range(MAXIMO_DE_CHAMADAS):
        mundo.muda = numero < CHAMADAS_CORTADAS
        corta = mundo.muda and r.random() < 0.7
        mundo.comeca_chamada((r.choice(["tempo", "queda", "banco", "morte"]), r.randrange(1, 40)) if corta else ("nada", 0))
        try:
            lendo.chamada(agora)
        except (Morte, publicacao.PublicacaoNaoGravada, pncp.FonteFora):
            pass
        if lendo.fechou():
            faltam = mundo.sem_ler()
            return f"semente {semente}: {len(faltam)} sem ler" if faltam and not getattr(lendo, "avisou", bool)() else None
        agora += timedelta(hours=25) if isinstance(lendo, DiasFechados) and numero >= CHAMADAS_CORTADAS - 1 else leitor.passo
    return f"semente {semente}: nunca fechou"


CENARIOS = 400


# As sementes de cada leitor começam onde os defeitos já achados aparecem nas versões antigas dele (de 347f773 a fc2f7dc).
@pytest.mark.parametrize("leitor, primeira", [
    (SoALeitura, 1800), (DiasFechados, 300), (DiasFechadosComSobra, 0), (ReleituraDas6As11, 1400), (ContratosAntigos, 700)])
def test_nenhum_leitor_da_um_dia_por_lido_com_compra_sem_ler(leitor, primeira, monkeypatch):
    monkeypatch.setattr(pncp, "TAMANHO_PAGINA", PAGINA)
    monkeypatch.setattr(pncp, "TAMANHO_PAGINA_CONTRATOS", PAGINA)
    erros = [erro for semente in range(primeira, primeira + CENARIOS) if (erro := cenario(leitor, semente))]
    assert erros == [], f"{len(erros)} de {CENARIOS} cenários. Para repetir um: cenario({leitor.__name__}, semente)"
