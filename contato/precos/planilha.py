"""A planilha de preço das Câmaras, como entrada do cálculo do lance.

Entrada: `planilha_camara.json`, ao lado deste arquivo, com os valores das células de entrada da planilha
modelo_camara_voz_2026-11-13.xlsx (a versão com a voz, de 5 postos): a aba "Por Câmara" (mínimo e máximo de
mercado de cada sistema, teto, lucro mínimo, comissão do piso e as entradas da voz) e a aba "Cenários" (imposto e
hospedagem). Quando a planilha mudar, `python -m contato.precos.planilha importar <arquivo.xlsx>` lê as mesmas
células e grava o json de novo. A leitura do xlsx usa só a biblioteca padrão.

Processamento, com as fórmulas da própria planilha:
  piso = (12 × lucro mínimo por mês + hospedagem por ano) ÷ (1 − comissão do piso − imposto), célula B24;
  menor valor vendável = o maior entre o piso e o mínimo de mercado, coluna D;
  valor por dispensa = o menor entre o teto da dispensa e o máximo de mercado, coluna E.
O piso sobe para o centavo de cima, porque o centavo de baixo deixaria o lucro um pouco abaixo do mínimo.

Saída: a classe Planilha, que o lance.py usa.
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

CAMINHO_PADRAO = Path(__file__).with_name("planilha_camara.json")
CENTAVO = Decimal("0.01")

# Ramon, 13/11/2026: "Cada sistema tem que deixar, no mínimo do mínimo 2 mil reais de lucro no caixa da empresa (já
# descontado tudo)." O piso nunca usa menos do que isso, nem quando a célula da planilha estiver menor.
LUCRO_MINIMO_MES = Decimal("2000")

SISTEMAS = ("whatsapp", "voz", "ouvidoria", "ata", "redacao", "assistente")
NOMES = {
    "whatsapp": "WhatsApp (chat)",
    "voz": "Voz (recepcionista por telefone)",
    "ouvidoria": "Ouvidoria e e-SIC",
    "ata": "Ata da sessão",
    "redacao": "Redação legislativa",
    "assistente": "Assistente do servidor",
}
# A linha de cada sistema na aba "Por Câmara". A voz não tem mínimo e máximo próprios (são fórmulas das linhas 27
# a 31), então ela fica fora daqui.
LINHA_MERCADO = {"whatsapp": 13, "ouvidoria": 15, "ata": 16, "redacao": 17, "assistente": 18}
# campo: (aba, célula do valor, rótulo que a coluna A da mesma linha precisa ter)
ENTRADAS = {
    "teto_dispensa": ("Por Câmara", "B21", "Teto da dispensa em 2026, por ramo"),
    "lucro_minimo_mes": ("Por Câmara", "B22", "Lucro mínimo por sistema, por mês"),
    "comissao_piso": ("Por Câmara", "B23", "Comissão usada no piso"),
    "voz_posto_min": ("Por Câmara", "B27", "Preço mínimo de um posto, por ano"),
    "voz_posto_max": ("Por Câmara", "B28", "Preço máximo de um posto, por ano"),
    "voz_postos_min": ("Por Câmara", "B29", "Menor número de postos de uma Câmara"),
    "voz_postos_max": ("Por Câmara", "B30", "Maior número de postos de uma Câmara (o n)"),
    "voz_postos_dispensa": ("Por Câmara", "B31", "Postos de voz numa dispensa"),
    "imposto": ("Cenários", "B6", "Imposto"),
    "hospedagem_ano": ("Cenários", "B8", "Hospedagem por sistema, por ano"),
}
INTEIROS = {"voz_postos_min", "voz_postos_max", "voz_postos_dispensa"}

_M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


class PlanilhaInvalida(ValueError):
    """A planilha ou o json não têm o formato esperado (rótulo trocado, célula vazia, divisor do piso zerado)."""


def centavos_para_cima(valor: Decimal) -> Decimal:
    return valor.quantize(CENTAVO, rounding=ROUND_CEILING)


def _decimal(texto) -> Decimal:
    try:
        return Decimal(str(texto))
    except Exception as erro:  # noqa: BLE001 - qualquer texto que não é número vira o mesmo erro
        raise PlanilhaInvalida(f"valor que não é número: {texto!r}") from erro


def _texto_numero(texto) -> str:
    """O número da célula como texto exato, sem o resto de ponto flutuante que o Excel às vezes grava."""
    valor = _decimal(texto).quantize(Decimal("0.000001")).normalize()
    return format(valor, "f")


@dataclass(frozen=True)
class Planilha:
    teto_dispensa: Decimal
    lucro_minimo_mes: Decimal
    comissao_piso: Decimal
    imposto: Decimal
    hospedagem_ano: Decimal
    voz_posto_min: Decimal
    voz_posto_max: Decimal
    voz_postos_min: int
    voz_postos_max: int
    voz_postos_dispensa: int
    mercado: dict[str, tuple[Decimal, Decimal]] = field(default_factory=dict)
    origem: str = ""
    lida_em: str = ""

    @classmethod
    def de_dict(cls, dados: dict) -> Planilha:
        try:
            entradas = dados["entradas"]
            valores = {
                campo: (int(_decimal(entradas[campo])) if campo in INTEIROS else _decimal(entradas[campo]))
                for campo in ENTRADAS
            }
            mercado = {
                s: (_decimal(dados["mercado"][s]["minimo"]), _decimal(dados["mercado"][s]["maximo"]))
                for s in LINHA_MERCADO
            }
        except KeyError as erro:
            raise PlanilhaInvalida(f"falta o campo {erro} no json da planilha") from erro
        return cls(**valores, mercado=mercado, origem=dados.get("origem", ""), lida_em=dados.get("lida_em", ""))

    def piso(self) -> Decimal:
        """O menor preço por ano que deixa o lucro mínimo por mês depois de imposto, comissão e hospedagem."""
        lucro = max(self.lucro_minimo_mes, LUCRO_MINIMO_MES)
        divisor = 1 - self.comissao_piso - self.imposto
        if divisor <= 0:
            raise PlanilhaInvalida("comissão mais imposto chegam a 100% da receita, e o piso não existe")
        return centavos_para_cima((12 * lucro + self.hospedagem_ano) / divisor)

    def mercado_de(self, sistema: str, postos: int | None = None) -> tuple[Decimal, Decimal]:
        """Mínimo e máximo de mercado por ano. A voz é preço de um posto vezes o número de postos: sem o número, vale
        a faixa da planilha (o menor número de postos no mínimo e o maior no máximo)."""
        if sistema == "voz":
            minimo = self.voz_posto_min * (postos or self.voz_postos_min)
            maximo = self.voz_posto_max * (postos or self.voz_postos_max)
            return minimo, maximo
        if sistema not in self.mercado:
            raise ValueError(f"sistema desconhecido: {sistema!r}. Os seis são: {', '.join(SISTEMAS)}")
        return self.mercado[sistema]

    def menor_vendavel(self, sistema: str, postos: int | None = None) -> Decimal:
        """Coluna D: o maior entre o piso e o mínimo de mercado."""
        return max(self.piso(), self.mercado_de(sistema, postos)[0])

    def valor_dispensa(self, sistema: str) -> Decimal:
        """Coluna E: o menor entre o teto e o máximo de mercado. Na dispensa a voz vende o número de postos da célula
        B31 (Ramon, 13/11/2026: "um posto só")."""
        if sistema == "voz":
            return min(self.teto_dispensa, self.voz_posto_max * self.voz_postos_dispensa)
        return min(self.teto_dispensa, self.mercado_de(sistema)[1])


def carregar(caminho: str | Path | None = None) -> Planilha:
    caminho = Path(caminho) if caminho else CAMINHO_PADRAO
    with open(caminho, encoding="utf-8") as arquivo:
        return Planilha.de_dict(json.load(arquivo))


def ler_xlsx(caminho: str | Path) -> dict[str, dict[str, str]]:
    """Os valores gravados de cada célula, por aba: {aba: {"B13": "11070.54", "A13": "WhatsApp (chat)"}}.

    Lê o valor que o Excel guardou (nas fórmulas, o último resultado calculado). Só as células de entrada importam
    aqui, e elas são números digitados."""
    with zipfile.ZipFile(caminho) as pacote:
        nomes = set(pacote.namelist())
        compartilhados: list[str] = []
        if "xl/sharedStrings.xml" in nomes:
            for item in ET.fromstring(pacote.read("xl/sharedStrings.xml")).findall(f"{_M}si"):
                compartilhados.append("".join(t.text or "" for t in item.iter(f"{_M}t")))
        livro = ET.fromstring(pacote.read("xl/workbook.xml"))
        relacoes = ET.fromstring(pacote.read("xl/_rels/workbook.xml.rels"))
        alvo = {r.get("Id"): r.get("Target") for r in relacoes}
        abas: dict[str, dict[str, str]] = {}
        for aba in livro.find(f"{_M}sheets"):
            destino = alvo[aba.get(_REL_ID)].lstrip("/")
            if not destino.startswith("xl/"):
                destino = "xl/" + destino
            celulas: dict[str, str] = {}
            for celula in ET.fromstring(pacote.read(destino)).iter(f"{_M}c"):
                tipo = celula.get("t")
                valor = celula.find(f"{_M}v")
                if tipo == "inlineStr":
                    celulas[celula.get("r")] = "".join(t.text or "" for t in celula.iter(f"{_M}t"))
                elif valor is None or valor.text is None:
                    continue
                elif tipo == "s":
                    celulas[celula.get("r")] = compartilhados[int(valor.text)]
                else:
                    celulas[celula.get("r")] = valor.text
            abas[aba.get("name")] = celulas
    return abas


def _celula(abas: dict, aba: str, ref: str, rotulo: str) -> str:
    if aba not in abas:
        raise PlanilhaInvalida(f"a planilha não tem a aba {aba!r}")
    linha = "".join(c for c in ref if c.isdigit())
    achado = abas[aba].get(f"A{linha}", "")
    if achado.strip() != rotulo:
        raise PlanilhaInvalida(f"{aba}!A{linha} diz {achado!r}, e o esperado era {rotulo!r}. A linha mudou de lugar?")
    if ref not in abas[aba]:
        raise PlanilhaInvalida(f"{aba}!{ref} está vazia")
    return abas[aba][ref]


def importar(caminho_xlsx: str | Path, destino: str | Path | None = None, *, lida_em: str | None = None) -> Planilha:
    """Lê as células de entrada da planilha, confere o rótulo de cada linha e grava o json que o lance usa."""
    abas = ler_xlsx(caminho_xlsx)
    entradas = {campo: _texto_numero(_celula(abas, aba, ref, rotulo)) for campo, (aba, ref, rotulo) in ENTRADAS.items()}
    mercado = {}
    for sistema, linha in LINHA_MERCADO.items():
        rotulo = NOMES[sistema]
        mercado[sistema] = {
            "minimo": _texto_numero(_celula(abas, "Por Câmara", f"B{linha}", rotulo)),
            "maximo": _texto_numero(_celula(abas, "Por Câmara", f"C{linha}", rotulo)),
        }
    dados = {
        "origem": Path(caminho_xlsx).name,
        "lida_em": lida_em or datetime.now().strftime("%Y-%m-%d %H:%M"),
        "nota": "Valores das células de entrada da planilha (aba Por Câmara, linhas 13 a 31, e aba Cenários, B6 e "
                "B8), em reais por ano, com a implantação dentro. Gerado por python -m contato.precos.planilha "
                "importar.",
        "entradas": entradas,
        "mercado": mercado,
    }
    planilha = Planilha.de_dict(dados)
    destino = Path(destino) if destino else CAMINHO_PADRAO
    destino.write_text(json.dumps(dados, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return planilha


def resumo(planilha: Planilha) -> list[dict]:
    """Uma linha por sistema, com as colunas B a E da aba "Por Câmara"."""
    linhas = []
    for sistema in SISTEMAS:
        minimo, maximo = planilha.mercado_de(sistema)
        linhas.append({
            "sistema": sistema,
            "nome": NOMES[sistema],
            "minimo_mercado": minimo,
            "maximo_mercado": maximo,
            "menor_vendavel": planilha.menor_vendavel(sistema),
            "valor_dispensa": planilha.valor_dispensa(sistema),
        })
    return linhas


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m contato.precos.planilha", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="comando", required=True)
    imp = sub.add_parser("importar", help="lê a planilha .xlsx e grava o json de entrada do lance")
    imp.add_argument("xlsx")
    imp.add_argument("--saida", default=None, help="caminho do json (padrão: o do pacote)")
    sub.add_parser("mostrar", help="mostra o piso e as colunas B a E de cada sistema")
    args = parser.parse_args(argv)
    if args.comando == "importar":
        planilha = importar(args.xlsx, args.saida)
        print(f"planilha importada de {planilha.origem}, piso de R$ {planilha.piso()} por ano")
        return 0
    planilha = carregar()
    print(f"Planilha {planilha.origem} (lida em {planilha.lida_em}). Piso por sistema: R$ {planilha.piso()} por ano.")
    for linha in resumo(planilha):
        print(f"{linha['nome']}: mercado de R$ {linha['minimo_mercado']} a R$ {linha['maximo_mercado']}, menor "
              f"vendável R$ {linha['menor_vendavel']}, por dispensa R$ {linha['valor_dispensa']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
