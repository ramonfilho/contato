"""O que os outros órgãos escreveram de cada medida, tirado do que o sistema já tem guardado, sem ir ao portal.

Para que serve: a sugestão das três perguntas do preço (Decisão 318) ficar pronta em segundos. A busca do portal levou de 71 a 87 segundos em 27/12/2026 e derrubou a conexão.
Entrada: o texto do pedido e as medidas que o modelo disse (contato/medidas_do_preco.py).
O que acontece: quatro fontes viram linhas curtas, cada uma com o órgão que a escreveu:
1- o índice diário das compras de outros órgãos (contato/indice_de_fora.py), pela frase que descreve a compra;
2- a descrição do item no banco dos preços pagos (contato/busca_de_precos.py), que traz teor, embalagem e capacidade;
3- os termos de Contagem que já estão lidos;
4- o que uma leitura anterior do portal guardou do mesmo objeto (contato/pesquisa_do_objeto.py, `completar`).
Saída: `da_medida` devolve as linhas que têm a medida, uma por órgão, com o pedaço em volta do número.
Quem usa: contato/pesquisa_do_objeto.py.
"""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from contato import redator_trechos as trechos
from contato.redator_conferencia import sem_pessoas, simples

POR_GRUPO = 20                # o teto da busca no índice, para Minas, para o resto do país e para os federais
POR_MEDIDA = 14               # linhas de cada medida que o modelo lê
EM_VOLTA = 90                 # letras de cada lado do número
DOIS_ANOS = dt.timedelta(days=730)
_O_MESMO = {"%": ["%", "por cento", "per"], "por cento": ["%", "por cento", "per"], "horas": ["horas?", "hs?"], "hora": ["horas?", "hs?"], "minutos": ["minutos?", "min"], "minuto": ["minutos?", "min"],
            "kg": ["kg", "quilos?", "quilogramas?"], "quilos": ["kg", "quilos?", "quilogramas?"], "litros": ["litros?", "l", "lts?"], "l": ["litros?", "l", "lts?"], "g": ["g", "gramas?", "gr"], "gramas": ["g", "gramas?", "gr"],
            "km": ["km", "quilometros?"], "metros": ["metros?", "m"], "mbps": ["mbps", "mb/s", "mega(?:s|bits)?", "mb"], "gbps": ["gbps", "gb", "giga(?:s|bits)?"], "vezes": ["vezes", "x"], "visitas": ["visitas?", "vezes"]}


@dataclass(frozen=True)
class Linha:
    orgao: str
    texto: str
    contagem: bool = False


_PREFEITURA = re.compile(r"^(?:o )?(?:municipio|prefeitura(?: municipal| do municipio)?) d[eoa]s? ")


def mesmo_orgao(nome: str, contagem: bool = False) -> str:
    """O nome de um órgão, só para contar. O portal escreve a mesma prefeitura de mais de um jeito (Município de Contagem, Prefeitura Municipal de Contagem), e ela é um órgão só."""
    limpo = " ".join(simples(nome).split())
    return "municipio contagem" if contagem else _PREFEITURA.sub("municipio ", limpo)


def do_indice(buscar: Callable[[str], Iterable[Mapping[str, Any]]], textos: Sequence[str]) -> list[Linha]:
    """O objeto escrito por cada órgão de fora. `buscar(texto)` é a busca do índice do dia, e devolve as compras com orgao e objeto."""
    vistas = {c.get("chave_origem") or c.get("chave") or c["objeto"]: c for texto in textos for c in buscar(texto)}
    return [Linha(str(c.get("orgao") or ""), " ".join(str(c["objeto"]).split())) for c in vistas.values() if simples(str(c.get("municipio") or "")) != "contagem"]


def dos_precos(con: Any, textos: Sequence[str], hoje: dt.date) -> list[Linha]:
    """A descrição do item nas compras concluídas, com o órgão. `con` é o banco das compras, com dict_row."""
    from contato import busca_de_precos as busca  # só aqui: quem lê só o índice não abre o banco dos preços
    vistas: dict[tuple[str, str], Linha] = {}
    for texto in textos:
        for x in busca.candidatos(con, busca.palavras(con, texto), hoje - DOIS_ANOS, hoje, texto).values():
            vistas.setdefault((str(x["orgao_id"]), x["descricao"][:200]), Linha(f"órgão {x['orgao_id']}", " ".join(x["descricao"].split())))
    return list(vistas.values())


def dos_termos(termos: Iterable[Any]) -> list[Linha]:
    """As linhas de um termo de referência inteiro, as que têm número ou opção."""
    return [Linha(t.orgao, x[:600], t.contagem) for t in termos for x in (" ".join(p.split()) for p in re.split(r"\n|(?<=[.;])\s+(?=[A-ZÀ-Ý])", sem_pessoas(t.texto))) if len(x) > 15]


def _padrao(m: Mapping[str, Any]) -> re.Pattern[str] | None:
    """Como a medida aparece escrita: o número com a unidade, ou uma das opções."""
    ditas = [simples(str(x)).strip() for x in m.get("opcoes") or [] if len(str(x).strip()) > 2]
    if ditas:
        return re.compile(r"\b(?:" + "|".join(re.escape(x) for x in ditas) + r")\b")
    unidades = [y for x in m.get("unidade") or [] for y in _O_MESMO.get(simples(str(x)).strip(), [re.escape(simples(str(x)).strip())]) if y]
    return re.compile(r"\b\d[\d.,]*\s*(?:\([^)]{2,40}\)\s*)?(?:" + "|".join(f"{u}" if u == "%" else f"{u}\\b" for u in dict.fromkeys(unidades)) + ")") if unidades else None


def da_medida(m: Mapping[str, Any], linhas: Sequence[Linha], objeto: set[str]) -> list[Linha]:
    """As linhas que têm a medida `m`, primeiro as que falam dela e do objeto e as que repetem o valor mais comum. Cada órgão entra uma vez com cada valor."""
    padrao, perto = _padrao(m), trechos.raizes(str(m.get("procura") or m["nome"]))
    if padrao is None:
        return []
    achadas: dict[tuple[str, str], tuple[int, Linha]] = {}
    for x in linhas:
        s = simples(x.texto)
        melhor: tuple[int, str, str] | None = None
        do_objeto = len(objeto.intersection(trechos.raizes(x.texto)))
        for a in padrao.finditer(s):
            pedaco = x.texto[max(0, a.start() - EM_VOLTA):a.end() + EM_VOLTA] if len(s) == len(x.texto) else s[max(0, a.start() - EM_VOLTA):a.end() + EM_VOLTA]
            nota = 3 * len(perto.intersection(trechos.raizes(pedaco))) + min(2, do_objeto)
            if melhor is None or nota > melhor[0]:
                melhor = (nota, a.group(0), pedaco)
        if melhor and melhor[0]:
            achadas.setdefault((mesmo_orgao(x.orgao, x.contagem), re.sub(r"\s+", "", melhor[1])), (melhor[0], Linha(x.orgao, melhor[2].strip(), x.contagem)))
    comuns = Counter(valor for _, valor in achadas)
    ordem = sorted(achadas.items(), key=lambda a: (not a[1][1].contagem, -min(a[1][0], 5), -comuns[a[0][1]]))
    saem, por_orgao = [], Counter[str]()
    for (orgao, _valor), (_nota, linha) in ordem:
        if por_orgao[orgao] < 2 and len(saem) < POR_MEDIDA:
            por_orgao[orgao] += 1
            saem.append(linha)
    return saem
