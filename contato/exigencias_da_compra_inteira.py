"""As exigências que valem para a compra inteira, e não para um documento só, num botão da página da compra (Decisão 270, 24/12/2026).

Entrada: os documentos da compra, como documento.ler devolve cada um ({documento, partes}).
Processamento: cada exigência diz em que partes ela aparece escrita. Ela só conta como aplicada quando todas essas partes estão no documento, com texto e sem nenhum dado faltando.
Saída: só as aplicadas, com a norma e o lugar onde estão. O que ainda não está escrito não aparece, porque é trabalho do sistema e não do servidor (frase do Ramon na entrada 1292).
O texto e a norma são os da base (contato/dados/exigencias_*.jsonl), e tests/test_exigencias_da_compra_inteira.py confere os dois.
"""
from __future__ import annotations

import json
import re
from typing import Any

from contato import etapas_da_compra as etapas

ESTUDO, TERMO, EDITAL = "estudo_tecnico", "termo_de_referencia", "edital"
SELECAO = r"sele[çc][ãa]o do fornecedor|forma de fornecimento"
# (a chave na base, a exigência, a norma, as provas). Cada prova é (o documento, o que o título da parte diz, o que o texto dela diz)
LISTA: tuple[tuple[str, str, str, tuple[tuple[str, str, str], ...]], ...] = (
    ("lei-14133-2021-art-18-caput-processo", "A compra está de acordo com o plano de contratações anual, sempre que ele existir, e com as leis orçamentárias.", "Lei 14.133/2021, art. 18",
     ((ESTUDO, r"plano anual", ""), (ESTUDO, r"or[çc]ament[áa]ria", ""))),
    ("lei-14133-2021-art-18-iii-processo", "Define as condições de execução e de pagamento, as garantias exigidas e ofertadas e as condições de recebimento.", "Lei 14.133/2021, art. 18, III",
     ((TERMO, r"execu[çc][ãa]o", ""), (TERMO, r"pagamento", ""), (TERMO, r"garantia", ""))),
    ("lei-14133-2021-art-18-v-processo", "O edital de licitação está elaborado.", "Lei 14.133/2021, art. 18, V", ((EDITAL, r"objeto", ""), (EDITAL, r"habilita[çc][ãa]o", ""))),
    ("lei-14133-2021-art-18-vii-processo", "Define o regime de fornecimento, de prestação do serviço ou de execução da obra, observada a economia de escala.", "Lei 14.133/2021, art. 18, VII",
     ((TERMO, SELECAO, ""), (ESTUDO, r"parcelamento", ""))),
    ("lei-14133-2021-art-18-viii-processo", "Define a modalidade, o critério de julgamento e o modo de disputa, e mostra que a combinação leva à proposta mais vantajosa.", "Lei 14.133/2021, art. 18, VIII",
     ((TERMO, SELECAO, r"vantajos"), (EDITAL, r"", r"modo de disputa"))),
    ("lei-14133-2021-art-18-ix-processo", "Justifica as condições do edital, como as exigências de qualificação técnica e econômico-financeira, os critérios de pontuação técnica e as regras de consórcio.",
     "Lei 14.133/2021, art. 18, IX", ((TERMO, SELECAO, r"qualifica[çc][ãa]o (t[ée]cnica|econ[ôo]mic)[\s\S]{0,600}(porque|competi[çc]|participantes|disputa)"),)),
    ("lei-14133-2021-art-18-x-processo", "Traz a análise dos riscos que podem comprometer a licitação e a execução do contrato.", "Lei 14.133/2021, art. 18, X", ((ESTUDO, r"riscos?\b", ""),)),
    ("lei-14133-2021-art-18-xi-processo", "Explica o momento escolhido para divulgar o orçamento da licitação.", "Lei 14.133/2021, art. 18, XI",
     ((TERMO, r"", r"(or[çc]amento|valor) estimado[^.]{0,160}(divulgad|p[úu]blico|sigilos)[^.]{0,200}(porque|para que)"),)),
    ("decisao-tce-mg-1144626-27825-8cafafc6", "Disponibiliza os documentos licitatórios no sítio eletrônico oficial, na rede mundial de computadores.", "Tribunal de Contas de Minas, processo 1144626",
     ((EDITAL, r"", r"edital[^.]{0,80}na [íi]ntegra[^.]{0,80}endere[çc]o eletr[ôo]nico"),)),
    ("decisao-tcu-6389-2025-INFORMATIVO-LC-16065-2", "Entrega a condução do pregão a agentes distintos dos que elaboraram os documentos da fase interna (demanda, estudo técnico preliminar e termo de referência).",
     "Tribunal de Contas da União, acórdão 6389/2025", ((EDITAL, r"", r"(distint|diferente|n[ãa]o participou)[^.]{0,160}(elabor|escrev)"),)))
QUAIS = (ESTUDO, TERMO, EDITAL)


def _achada(partes: list[dict[str, Any]], titulo: str, texto: str) -> dict[str, Any] | None:
    for p in partes:
        escrito = f'{p["texto"] or ""}\n{json.dumps(p["quadros"], ensure_ascii=False)}'
        if re.search(titulo, p["titulo"], re.IGNORECASE) and (p["texto"] or p["quadros"]) and "[FALTA:" not in escrito and re.search(texto, escrito, re.IGNORECASE):
            return p
    return None


def aplicadas(documentos: dict[str, dict[str, Any] | None]) -> list[dict[str, str]]:
    """[{texto, norma, onde}], na ordem da lista. `documentos` é {tipo: o que documento.ler devolve}. O documento que o sistema ainda está escrevendo não conta."""
    prontos = {t: l["partes"] for t, l in documentos.items() if l and l["documento"] and l["documento"]["estado"] == "pronto"}
    saida = []
    for _, exigencia, norma, provas in LISTA:
        partes = [(tipo, _achada(prontos.get(tipo, []), titulo, texto)) for tipo, titulo, texto in provas]
        if all(p for _, p in partes):
            lugares = dict.fromkeys(f'{etapas.NOMES_DOS_DOCUMENTOS[tipo][0]}, parte {p["ordem"]}' for tipo, p in partes if p)
            saida.append({"texto": exigencia, "norma": norma, "onde": " e ".join([", ".join(list(lugares)[:-1]), list(lugares)[-1]]) if len(lugares) > 1 else next(iter(lugares))})
    return saida
