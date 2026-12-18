"""Dados de exemplo do plano anual de contratações, filtro, ordem e resumo (tela do piloto, passo 5).

Entrada: a lista de secretarias que o usuário enxerga (a cascata já a devolve filtrada pela regra de acesso).
Processamento: 580 itens fictícios, gerados sempre iguais (semente fixa), repartidos entre as seis secretarias do cadastro.
Saída: os itens das secretarias pedidas, mais as funções que filtram, ordenam e resumem. O banco do piloto ainda não guarda o
plano anual: quando guardar, outra fonte com a mesma forma (`itens(secretarias)`) entra no lugar desta, sem mexer na tela.
Nada aqui é dado real: os objetos, valores e datas são inventados e o link de fonte aponta para a página inicial do portal.
"""
from __future__ import annotations

import random
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

# Situação: código, palavra na etiqueta, classe de cor e nome do ícone. A cor mora aqui e na folha tela.css, nunca na lógica.
SITUACOES = {
    "concluida": ("Concluída", "ok", "check"),
    "andamento": ("Em andamento", "info", "clock"),
    "atencao": ("Atenção", "warn", "alert"),
    "atrasada": ("Atrasada", "err", "x"),
    "planejada": ("Planejada", "mute", "calendar"),
}
ANO_INICIAL = 2026
ANOS = (2025, 2026, 2027)
FONTE_NOME = "Portal Nacional de Contratações Públicas"
FONTE_URL = "https://pncp.gov.br/"
TOTAL_POR_SECRETARIA = {"administracao": 90, "licitacao-e-contratos": 60, "tecnologia-da-informacao": 80, "educacao": 150,
                        "saude": 160, "transcon": 40}
OBJETOS = {
    "administracao": ["Material de expediente", "Serviço de limpeza predial", "Locação de veículos leves", "Combustível da frota",
                      "Mobiliário de escritório", "Serviço de vigilância patrimonial"],
    "licitacao-e-contratos": ["Assinatura de diário oficial", "Treinamento de pregoeiros", "Serviço de digitalização de processos",
                              "Sistema de registro de preços", "Serviço de cópias e impressões"],
    "tecnologia-da-informacao": ["Licenças de software de escritório", "Computadores de mesa", "Link de internet das unidades",
                                 "Serviço de nuvem para sistemas", "Switches e roteadores", "Suporte técnico de redes"],
    "educacao": ["Merenda escolar, gêneros perecíveis", "Uniformes escolares", "Livros didáticos", "Transporte escolar",
                 "Material pedagógico", "Reforma de quadras esportivas", "Mobiliário escolar"],
    "saude": ["Medicamentos da atenção básica", "Material médico-hospitalar", "Insumos de laboratório", "Exames de imagem",
              "Manutenção de equipamentos médicos", "Oxigênio medicinal", "Material odontológico"],
    "transcon": ["Sinalização viária horizontal", "Semáforos e controladores", "Placas de trânsito", "Serviço de guincho",
                 "Radares e fiscalização eletrônica"],
}
HISTORICO = ["Item incluído no plano anual", "Valor estimado atualizado", "Data prevista alterada", "Situação atualizada",
             "Conferido com a fonte"]


@dataclass(frozen=True)
class Item:
    id: int
    objeto: str
    secretaria_slug: str
    secretaria: str
    valor: Decimal
    situacao: str
    data_prevista: date
    fonte_nome: str
    fonte_url: str
    ultima_leitura: date
    historico: tuple = field(default_factory=tuple)

    @property
    def situacao_rotulo(self) -> str:
        return SITUACOES[self.situacao][0]


def _todos(nomes: dict[str, str]) -> list[Item]:
    sorteio = random.Random(18122026)
    itens: list[Item] = []
    for slug, total in TOTAL_POR_SECRETARIA.items():
        for n in range(total):
            valor = Decimal(int(sorteio.lognormvariate(11.2, 1.7) * 100)).quantize(Decimal(1)) / 100
            valor = min(max(valor, Decimal("3500.00")), Decimal("48000000.00"))
            situacao = sorteio.choices(list(SITUACOES), weights=(22, 30, 12, 9, 27))[0]
            prevista = date(ANO_INICIAL, 1, 5) + timedelta(days=sorteio.randrange(0, 360))
            base = OBJETOS[slug][n % len(OBJETOS[slug])]
            leitura = date(2026, 12, 14) - timedelta(days=sorteio.randrange(0, 6))
            historico = tuple((leitura - timedelta(days=sorteio.randrange(1, 90) * (k + 1)), HISTORICO[k % len(HISTORICO)])
                              for k in range(sorteio.randrange(2, 5)))
            itens.append(Item(0, f"{base}, lote {n // len(OBJETOS[slug]) + 1}", slug, nomes.get(slug, slug), valor, situacao,
                              prevista, FONTE_NOME, FONTE_URL, leitura, tuple(sorted(historico, reverse=True))))
    sorteio.shuffle(itens)
    return [Item(i + 1, *(getattr(x, c) for c in ("objeto", "secretaria_slug", "secretaria", "valor", "situacao",
                                                   "data_prevista", "fonte_nome", "fonte_url", "ultima_leitura", "historico")))
            for i, x in enumerate(itens)]


_CACHE: list[Item] | None = None


def itens_de_exemplo(secretarias: Iterable[dict]) -> list[Item]:
    """Os itens das secretarias pedidas (`slug` e `nome` de cada uma). Os números dos itens não mudam com o filtro."""
    global _CACHE
    visiveis = {s["slug"]: s["nome"] for s in secretarias}
    if _CACHE is None:
        _CACHE = _todos({})
    return [Item(**{**i.__dict__, "secretaria": visiveis[i.secretaria_slug]}) for i in _CACHE if i.secretaria_slug in visiveis]


# ---------------------------------------------------------------------------------------------------------
# Filtro, ordem e resumo.

COLUNAS_DE_ORDEM = {"objeto": lambda i: i.objeto.lower(), "secretaria": lambda i: i.secretaria.lower(), "valor": lambda i: i.valor,
                    "situacao": lambda i: i.situacao_rotulo.lower(), "data": lambda i: i.data_prevista}
POR_PAGINA = 25


def filtrar(itens: list[Item], *, ano: int, secretaria: str = "", situacao: str = "", vmin: Decimal | None = None,
            vmax: Decimal | None = None, texto: str = "") -> list[Item]:
    achados = [i for i in itens if i.data_prevista.year == ano]
    if secretaria:
        achados = [i for i in achados if i.secretaria_slug == secretaria]
    if situacao:
        achados = [i for i in achados if i.situacao == situacao]
    if vmin is not None:
        achados = [i for i in achados if i.valor >= vmin]
    if vmax is not None:
        achados = [i for i in achados if i.valor <= vmax]
    if texto:
        t = texto.lower()
        achados = [i for i in achados if t in i.objeto.lower()]
    return achados


def ordenar(itens: list[Item], ordem: str, decrescente: bool) -> list[Item]:
    chave = COLUNAS_DE_ORDEM.get(ordem, COLUNAS_DE_ORDEM["data"])
    return sorted(itens, key=lambda i: (chave(i), i.id), reverse=decrescente)


def resumo(itens: list[Item]) -> dict:
    por_situacao = {s: 0 for s in SITUACOES}
    for i in itens:
        por_situacao[i.situacao] += 1
    return {"itens": len(itens), "valor": sum((i.valor for i in itens), Decimal(0)), "por_situacao": por_situacao,
            "secretarias": len({i.secretaria_slug for i in itens})}


# ---------------------------------------------------------------------------------------------------------
# Custo de IA (exemplo): chamadas inventadas, só para o perfil central.

CUSTO_PASSOS = ("Leitura da carga", "Classificação dos contratos", "Redação de documento", "Conferência de edital")
CUSTO_TIPOS = ("leitura", "redação")
CUSTO_MODELOS = ("Modelo A (exemplo)", "Modelo B (exemplo)")
DOLAR_DE_EXEMPLO = Decimal("5.50")


@dataclass(frozen=True)
class Chamada:
    data: date
    passo: str
    tipo: str
    modelo: str
    usd: Decimal

    @property
    def brl(self) -> Decimal:
        return (self.usd * DOLAR_DE_EXEMPLO).quantize(Decimal("0.01"))


def chamadas_de_exemplo() -> list[Chamada]:
    sorteio = random.Random(20261218)
    saida = []
    for n in range(120):
        passo = sorteio.choice(CUSTO_PASSOS)
        tipo = "redação" if "Redação" in passo else "leitura"
        saida.append(Chamada(date(2026, 12, 1) + timedelta(days=sorteio.randrange(0, 18)), passo, tipo, sorteio.choice(CUSTO_MODELOS),
                             (Decimal(sorteio.randrange(5, 900)) / 100).quantize(Decimal("0.01"))))
    return sorted(saida, key=lambda c: (c.data, c.passo), reverse=True)


def filtrar_chamadas(chamadas: list[Chamada], *, de: date | None, ate: date | None, passo: str, tipo: str, modelo: str) -> list[Chamada]:
    return [c for c in chamadas if (de is None or c.data >= de) and (ate is None or c.data <= ate) and (not passo or c.passo == passo)
            and (not tipo or c.tipo == tipo) and (not modelo or c.modelo == modelo)]


def total_das_chamadas(chamadas: list[Chamada]) -> dict:
    """O total é a soma das linhas, e o de R$ é a soma dos R$ de cada linha (a conta fecha com o que está na tabela)."""
    return {"usd": sum((c.usd for c in chamadas), Decimal(0)), "brl": sum((c.brl for c in chamadas), Decimal(0))}
