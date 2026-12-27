"""Monta contato/redator_praxe.json: os prazos e as condições que Contagem mais escreve nos seus termos de referência.

Para que serve: o redator precisa de um prazo de troca, de recebimento ou de pagamento, e o pedido não traz. Em vez de abrir um campo a preencher, ele escreve o valor
que a prefeitura mais usa, e avisa que veio daí.
Entrada: os termos de referência de Contagem no banco (parte_do_documento_da_compra), só leitura.
O que acontece: para cada assunto, o programa procura no texto o prazo ou o percentual dito junto das palavras do assunto, conta um voto por compra, separado em
material e serviço, e guarda o mais votado quando ele aparece em pelo menos 10 compras e em 25% das que dizem o assunto.
Saída: contato/redator_praxe.json, com o valor, quantas compras o usam e quantas dizem o assunto.
Uso: python -m scripts.redator.monta_praxe postgresql://127.0.0.1:5499/<cópia da base>
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import psycopg

from contato.redator_conferencia import simples

SAIDA = Path(__file__).resolve().parents[2] / "contato" / "redator_praxe.json"
_TEMPO = r"(\d{1,3})\s*(?:\([^)]{2,40}\)\s*)?(dias? uteis|dias? corridos|dias?|horas|meses|anos?)"
_LONGE = r"[^.;]{0,90}?"
ASSUNTOS = {     # chave: (o que o valor é, padrão no texto sem acento e em minúscula)
    "troca": ("prazo para a contratada trocar o item recusado ou com defeito", r"(?:substitu\w+|troca\w*|reposicao|repor)" + _LONGE + r"(?:prazo|em ate|no maximo)" + _LONGE + _TEMPO),
    "correcao": ("prazo para a contratada corrigir o serviço recusado", r"(?:corri\w+|refaz\w+|reexecu\w+|refeit\w+|reparar)" + _LONGE + r"(?:prazo|em ate|no maximo)" + _LONGE + _TEMPO),
    "entrega": ("prazo de entrega, contado da ordem de fornecimento", r"(?:prazo (?:maximo )?(?:de|para)(?: a)? entrega|entreg\w+" + _LONGE + r"(?:prazo|em ate))" + _LONGE + _TEMPO + r"[^.;]{0,60}ordem de (?:fornecimento|compra)"),
    "inicio": ("prazo para começar o serviço, contado da ordem de serviço", r"(?:inici\w+)" + _LONGE + r"(?:prazo|em ate|no maximo)" + _LONGE + _TEMPO + r"[^.;]{0,60}ordem de (?:servico|inicio)"),
    "provisorio": ("prazo do recebimento provisório", r"(?:recebid\w+ provisoriamente|recebimento provisorio)" + _LONGE + r"(?:prazo|em ate|no maximo)" + _LONGE + _TEMPO),
    "definitivo": ("prazo do recebimento definitivo", r"(?:recebid\w+ definitivamente|recebimento definitivo)" + _LONGE + r"(?:prazo|em ate|no maximo)" + _LONGE + _TEMPO),
    "pagamento": ("prazo de pagamento", r"pagamento" + _LONGE + r"(?:prazo|em ate|no maximo|ate)" + _LONGE + _TEMPO),
    "garantia": ("garantia mínima do produto", r"garantia" + r"[^.;]{0,60}?(?:minim\w+|de|por)\s+" + _TEMPO),
    "validade": ("validade mínima do produto na entrega", r"validade" + r"[^.;]{0,60}?(?:minim\w+|inferior a|de)\s+" + _TEMPO + r"[^.;]{0,60}(?:entrega|recebimento)"),
    "validade_restante": ("parte do prazo de validade que o produto ainda tem no dia da entrega", r"validade[^.;]{0,90}?\b(\d{1,3})\s*(%)|\b(\d{1,3})\s*(%)[^.;]{0,60}validade"),
    "amostra": ("prazo para a primeira colocada entregar a amostra", r"(?:(?:apresent\w+|entreg\w+|encaminh\w+|envi\w+)[^.;]{0,80}amostra|amostra(?:(?!devol|retira|recolh)[^.;]){0,60}(?:apresentad\w+|entregue\w*|encaminhad\w+|enviad\w+))(?:(?!devol|retira|recolh)[^.;]){0,120}?" + _TEMPO),       # e não o prazo para buscar a amostra de volta
    "vigencia": ("vigência do contrato", r"(?:vigencia do contrato|contrato (?:tera|vigorara)[^.;]{0,30}vigencia|prazo de vigencia)" + _LONGE + _TEMPO),
    "chamado": ("prazo para atender a um chamado", r"(?:chamad\w+|atendimento)" + _LONGE + r"(?:prazo|em ate|no maximo)" + _LONGE + _TEMPO),
    "reajuste": ("índice do reajuste, depois de um ano", r"reajust\w+" + r"[^;]{0,200}?\b(ipca-?e?|inpc|igp-?m|incc)\b"),
    "horario": ("horário da entrega", r"(?:entreg\w+|horario)" + r"[^.;]{0,80}?\b(?:das?|de)\s+0?(\d{1,2})(?:h|:|:00)[^.;]{0,12}?(?:as|a)\s+(\d{1,2})(?:h|:|:00)"),
}
DOS_DOIS = ("amostra",)          # poucos termos dizem, e o prazo não muda com o tipo da compra
_SERVICO = re.compile(r"prestacao de servico|contratacao de (?:empresa|servico)|servicos? de|manutencao|locacao")


def valor(chave: str, m: re.Match) -> str:
    if chave == "reajuste":
        return m.group(1).upper().replace("IGPM", "IGP-M")
    if chave == "validade_restante":
        return f"no mínimo {m.group(1) or m.group(3)}% do prazo de validade"
    if chave == "horario":
        return f"das {int(m.group(1))} às {int(m.group(2))} horas"
    unidade = {"dias uteis": "dias úteis", "dia util": "dia útil"}.get(m.group(2), m.group(2))
    return f"{int(m.group(1))} {unidade}"


def montar(termos: dict[str, str]) -> dict[str, dict[str, dict]]:
    votos: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for texto in termos.values():
        corrido = simples(texto)
        forma = "servico" if len(_SERVICO.findall(corrido[:4000])) >= 2 else "material"
        for chave, (_, padrao) in ASSUNTOS.items():
            vistos = Counter(valor(chave, m) for m in re.finditer(padrao, corrido))
            if vistos:
                for f in ("material", "servico") if chave in DOS_DOIS else (forma,):
                    votos[f, chave][vistos.most_common(1)[0][0]] += 1
    praxe: dict[str, dict[str, dict]] = {"material": {}, "servico": {}}
    for (forma, chave), contagem in sorted(votos.items()):
        (mais, quantas), dizem = contagem.most_common(1)[0], sum(contagem.values())
        if quantas >= 10 and quantas >= 0.25 * dizem:
            praxe[forma][chave] = {"o_que": ASSUNTOS[chave][0], "valor": mais, "compras": quantas, "de": dizem}
    return praxe


def main() -> None:
    with psycopg.connect(sys.argv[1], options="-c default_transaction_read_only=on") as con:
        termos: dict[str, str] = defaultdict(str)
        for chave, texto in con.execute("SELECT chave_compra, texto FROM parte_do_documento_da_compra WHERE vigente AND tipo = 'termo_de_referencia' ORDER BY chave_compra, sequencial_documento, ordem"):
            termos[chave] += texto + "\n"
    praxe, antes = montar(termos), json.loads(SAIDA.read_text(encoding="utf-8")) if SAIDA.exists() else {}
    novo = {"de": "termos de referência das compras de Contagem no Portal Nacional", "termos": len(termos), "praxe": praxe, "multas": antes.get("multas") or {}}       # as multas vêm dos editais
    SAIDA.write_text(json.dumps(novo, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for forma, assuntos in praxe.items():
        for chave, a in assuntos.items():
            print(f"{forma:9}{chave:11}{a['valor']:24}{a['compras']} de {a['de']}")


if __name__ == "__main__":
    main()
