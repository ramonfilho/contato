"""Dados de exemplo do plano anual de contratações, filtro, ordem e resumo (tela do piloto, passo 5).

Entrada: a lista de secretarias que o usuário enxerga (a cascata já a devolve filtrada pela regra de acesso).
Processamento: 580 itens fictícios, gerados sempre iguais (semente fixa), repartidos entre as seis secretarias do cadastro.
Saída: os itens das secretarias pedidas, na forma de contato/painel_do_plano.py. A tela de verdade lê o banco, e esta fonte (`Plano`)
só entra no ensaio sem banco (scripts/ensaio_da_tela.py) e em alguns testes, com a faixa "Dados de exemplo".
Nada aqui é dado real: os objetos, valores e datas são inventados e o link de fonte aponta para a página inicial do portal.
"""
from __future__ import annotations

import random
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

from contato import painel_do_plano as pp
from contato.painel_do_plano import Item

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


def _todos(nomes: dict[str, str]) -> list[Item]:
    sorteio = random.Random(18122026)
    hoje = date(2026, 12, 18)
    itens: list[Item] = []
    for slug, total in TOTAL_POR_SECRETARIA.items():
        for n in range(total):
            valor = Decimal(int(sorteio.lognormvariate(11.2, 1.7) * 100)).quantize(Decimal(1)) / 100
            valor = min(max(valor, Decimal("3500.00")), Decimal("48000000.00"))
            prevista = date(2026, 1, 5) + timedelta(days=sorteio.randrange(0, 360))
            tipo = sorteio.choices(("contrato", "compra", "nada"), weights=(10, 25, 65))[0]
            compra = ({"chave": f"EX-{slug}-{n}", "numero": f"{n + 1:03d}/2026", "link": FONTE_URL, "ligacao": "certa"},)
            compras = compra if tipo != "nada" else ()
            contratos = ({"chave": f"CT-{slug}-{n}", "numero": f"CT-{n + 1:03d}/2026", "link": None, "ligacao": "certa"},) if tipo == "contrato" else ()
            situacao, atrasada = pp.situacao_da_linha([{"tipo_alvo": "compra", "situacao": c["ligacao"]} for c in compras] +
                                                      [{"tipo_alvo": "contrato", "situacao": "certa"} for _ in contratos], prevista, hoje)
            base = OBJETOS[slug][n % len(OBJETOS[slug])]
            leitura = date(2026, 12, 14) - timedelta(days=sorteio.randrange(0, 6))
            historico = tuple((leitura - timedelta(days=sorteio.randrange(1, 90) * (k + 1)), HISTORICO[k % len(HISTORICO)])
                              for k in range(sorteio.randrange(2, 5)))
            itens.append(pp.Item("", f"{base}, lote {n // len(OBJETOS[slug]) + 1}", slug, nomes.get(slug, slug), valor, situacao, atrasada,
                                 prevista, 2026, leitura, compras, contratos, (), tuple(sorted(historico, reverse=True)), "EXEMPLO/2026", n + 1))
    sorteio.shuffle(itens)
    return [replace(x, id=str(i + 1)) for i, x in enumerate(itens)]


_CACHE: list[Item] | None = None


def itens_de_exemplo(secretarias: Iterable[dict]) -> list[Item]:
    """Os itens das secretarias pedidas (`slug` e `nome` de cada uma). Os números dos itens não mudam com o filtro."""
    global _CACHE
    visiveis = {s["slug"]: s["nome"] for s in secretarias}
    if _CACHE is None:
        _CACHE = _todos({})
    return [replace(i, secretaria=visiveis[i.secretaria_slug]) for i in _CACHE if i.secretaria_slug in visiveis]


class Plano:
    """A fonte de ensaio da tela, sem banco: a tela só mostra a faixa "Dados de exemplo" quando a fonte diz `exemplo`."""
    exemplo = True
    avisa_atraso = False   # o mesmo padrão da chave de Contagem; scripts/imagens_do_painel.py liga para mostrar a funcionalidade

    @staticmethod
    def itens(secretarias: Iterable[dict]) -> list[Item]:
        return itens_de_exemplo(secretarias)
