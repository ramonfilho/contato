"""A demanda (DFD) e o item do plano anual: a pergunta "está no plano?" chega respondida, e a pessoa confirma (31/12/2026, Decisão 390).

Para que serve: o DFD é o papel em que a secretaria pede para a compra entrar no plano anual, e o número dele está ao lado de cada item no PDF que a prefeitura publica.
Entrada: o número que a pessoa digita, o mapa da demanda para o item (contato/dados/demandas_do_plano.json, feito por scripts/mapa_das_demandas.py a partir do PDF) e as linhas da secretaria no banco.
O que acontece:
1- `da_secretaria` junta o mapa às linhas que o banco tem hoje. Só entra a linha da própria secretaria e com o mesmo valor do PDF: o plano renumerado não aponta para o item errado.
2- `achar` lê o número como a pessoa o escreve (630/2026, 630/26, 630 de 2026, 1.541/2026 ou 630). O ano escrito nunca se perde, e dois números no campo não acham nada. Nada disto usa modelo.
3- quem não tem o número pede ao modelo, que lê só as linhas da secretaria (`pergunta`). `do_modelo` confere a linha, o trecho e o formato. Na dúvida, devolve nada, e a pergunta fica em branco.
Saída: o valor gravado em complemento_do_pedido (assunto plano), com o item e o trecho, e as frases da tela e dos documentos. Este arquivo não abre banco.
Quem usa: contato/complemento_do_pedido.py e contato/tela_do_complemento.py. Como se prova: tests/test_demanda_no_plano.py.
"""
from __future__ import annotations

import functools
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from contato.plano_pdf import normalizar
from contato.regras_do_edital import reais

ARQUIVO = Path(__file__).parent / "dados" / "demandas_do_plano.json"
# Um número só, com o ano depois de barra, traço, ponto, espaço ou "de". A página usa a mesma regra (achaADemanda, em tela_estatica/compra.js).
NUMERO = re.compile(r"[^0-9]*0*([0-9]{1,5})(?:(?:\s*(?:[/\\.\-\u2013]|de)\s*|\s+)([0-9]{4}|[0-9]{2}))?[^0-9]*", re.I)
MILHAR = re.compile(r"(?<![0-9])([0-9]{1,2})\.([0-9]{3})(?![0-9])")
CAMPOS = ("ano", "numero", "classe", "valor")
LETRAS_DO_TRECHO = 4                    # trecho menor do que isto não prova que o modelo leu a linha
NO_PLANO = "Esta compra está no plano anual de contratações."
PELO_MODELO = "O sistema leu os itens desta secretaria no plano anual e achou este."
EM_DUVIDA = "O sistema leu os itens desta secretaria no plano anual e não teve certeza. Responda você."

# A pergunta medida em 31/12/2026, com 111 compras publicadas.
SISTEMA = """Você trabalha no planejamento da Prefeitura de Contagem. Recebe um pedido de compra e todas as linhas que a secretaria que compra tem no plano anual de contratações do ano. Diga se a compra está no plano e em qual linha.

Como o plano funciona:
- Cada linha é uma classe de material ou de serviço, e não o nome da coisa. A classe costuma ser mais larga que o pedido, e às vezes o nome dela é antigo ou estranho.
- A linha serve quando a classe dela cobre a coisa ou o serviço que o pedido compra. Assunto só vizinho não serve: consertar não é comprar, alugar não é comprar, e o lugar onde a coisa será usada não conta.
- O valor da linha é uma previsão feita meses antes. Diferença de valor não tira a compra da linha. Serve para escolher entre duas linhas de mesma classe.
- Quando nenhuma linha tem a classe própria da coisa, mas existe uma linha genérica (itens diversos, outros serviços), a resposta é duvida, com o número da linha genérica.

Responda com:
- "esta": uma linha cobre o pedido. Dê o número dela. Se outras linhas da lista também cobrem, ponha os números em "outras".
- "nao_esta": nenhuma linha da lista cobre o pedido, nem de forma genérica.
- "duvida": você não consegue dizer. Dê a linha mais próxima, se houver.
O trecho é copiado letra por letra do nome da linha escolhida. O motivo tem até 15 palavras.
Responda só com JSON: {"resposta":"esta","linha":12,"trecho":"...","outras":[],"motivo":"..."}"""


@functools.lru_cache(maxsize=1)
def mapa() -> dict[str, dict[str, list[list[Any]]]]:
    """{o plano (idPcaPncp): {"630/2026": [[o número do item, o valor previsto], ...]}}."""
    return json.loads(ARQUIVO.read_text(encoding="utf-8"))["planos"]


def _limpa(texto: Any) -> str:
    return " ".join(str(texto or "").split())


def da_secretaria(linhas: Iterable[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """{"630/2026": as linhas desta demanda} só com as linhas recebidas, que são as da secretaria no banco."""
    por_item = {(l["id_pca"], l["numero"]): l for l in linhas}
    saem: dict[str, list[dict[str, Any]]] = {}
    for plano in sorted({p for p, _ in por_item}):
        for demanda, itens in mapa().get(plano, {}).items():
            dela = [l for numero, valor in itens if (l := por_item.get((plano, numero))) and l["valor"] is not None and abs(l["valor"] - valor) < 0.01]
            if dela:
                saem[demanda] = [{"ano": l["ano"], "numero": l["numero"], "classe": _limpa(l["classe"]), "valor": l["valor"]} for l in dela]
    return saem


def achar(escrito: Any, demandas: Mapping[str, Any], ano: int) -> str | None:
    """A demanda que a pessoa escreveu, como ela está em `demandas`. Sem o ano, vale a do ano da compra e, depois dela, a do plano mais novo."""
    lido = NUMERO.fullmatch(MILHAR.sub(r"\1\2", str(escrito or "")))
    if lido is None:
        return None
    if lido[2]:
        chave = f"{lido[1]}/{lido[2] if len(lido[2]) == 4 else '20' + lido[2]}"
        return chave if chave in demandas else None
    iguais = [d for d in demandas if d.startswith(f"{lido[1]}/")]
    return max(iguais, key=lambda d: (d.endswith(f"/{ano}"), d), default=None)


def valor_de(linhas: Sequence[Mapping[str, Any]], demanda: str | None = None) -> dict[str, Any]:
    """O que o campo guarda quando a compra está no plano. Sem linha, só o sim."""
    return {"no_plano": True, **({"linhas": [{c: l[c] for c in CAMPOS} for l in linhas]} if linhas else {}), **({"demanda": demanda} if linhas and demanda else {})}


def _juntos(ditos: Sequence[str]) -> str:
    return " e ".join(x for x in (", ".join(ditos[:-1]), *ditos[-1:]) if x)


def _onde(linhas: Sequence[Mapping[str, Any]]) -> str:
    return f"de {linhas[0]['ano']}, {'no item' if len(linhas) == 1 else 'nos itens'} {_juntos([str(l['numero']) for l in linhas])}"


def pergunta_da_tela(linhas: Sequence[Mapping[str, Any]]) -> str:
    return f"Está no plano anual {_onde(linhas)}?" if linhas else "A compra está no plano anual de contratações?"


def trecho(linhas: Sequence[Mapping[str, Any]]) -> list[str]:
    """O texto do plano e o valor previsto, um por item."""
    return [f"“{_limpa(l['classe'])}”. Valor previsto: {reais(float(l['valor'])) if l.get('valor') is not None else 'o plano não diz'}." for l in linhas]


def frase(valor: Mapping[str, Any]) -> str:
    """A frase dos documentos. A linha gravada antes de 31/12/2026, sem "linhas", diz só que a compra está no plano."""
    linhas = valor.get("linhas") or []
    if not linhas:
        return NO_PLANO
    ditas = _juntos([f"“{_limpa(l['classe'])}”" + (f", com valor previsto de {reais(float(l['valor']))}" if l.get("valor") is not None else "") for l in linhas])
    demanda = f" (demanda {valor['demanda']})" if valor.get("demanda") else ""
    return f"Esta compra está no plano anual de contratações {_onde(linhas)}{demanda}: {ditas}."


# ---- quem não tem o número: o modelo lê só as linhas da secretaria

def _na_pergunta(l: Mapping[str, Any]) -> str:
    """número | classe (grupo) [descrição] | valor | mês. O grupo e a descrição só entram quando dizem outra coisa."""
    classe = _limpa(l["classe"])
    mais = "".join(f" {abre}{dito}{fecha}" for campo, abre, fecha in (("grupo", "(", ")"), ("descricao", "[", "]")) if (dito := _limpa(l.get(campo))) and normalizar(dito)[:20] != normalizar(classe)[:20])
    return f"{l['numero']} | {classe}{mais} | {reais(float(l['valor'])) if l.get('valor') else 'não informado'} | {str(l.get('data') or '')[:7]}"


def pergunta(itens: Sequence[Mapping[str, Any]], linhas: Sequence[Mapping[str, Any]], secretaria: str) -> dict[str, str] | None:
    """{"sistema", "texto"}, ou nada quando a secretaria não tem linha no plano. `linhas` são as de um ano só."""
    if not linhas or not itens:
        return None
    ditos = "\n".join(f"- {_limpa(i['texto'])[:300]}, quantidade {i['quantidade']}" + (f". No Catálogo Federal: {_limpa(i['descricao'])[:120]}" if i.get("descricao") else "")
                      + (f". Classe: {_limpa(i['classe_nome'])}" if i.get("classe_nome") else "") + (f". Grupo: {_limpa(i['grupo_nome'])}" if i.get("grupo_nome") else "") for i in itens[:20])
    return {"sistema": SISTEMA, "texto": f"AS LINHAS DA SECRETARIA NO PLANO DE {linhas[0]['ano']} (número | classe | valor | mês)\n" + "\n".join(map(_na_pergunta, linhas))
                                         + f"\n\nO PEDIDO\nSecretaria que compra: {secretaria}\nItens:\n{ditos}"}


def do_modelo(resposta: str, linhas: Sequence[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    """A linha que o modelo apontou, quando ele diz que a compra está no plano e o programa confere: a linha é desta secretaria e o trecho está nela. Todo o resto é dúvida."""
    achado = re.search(r"\{.*\}", resposta or "", re.S)
    try:
        dito = json.loads(achado[0]) if achado else {}
    except ValueError:
        return None
    if not isinstance(dito, dict) or dito.get("resposta") != "esta":
        return None
    linha = next((l for l in linhas if str(l["numero"]) == str(dito.get("linha"))), None)
    lido = normalizar(str(dito.get("trecho") or ""))
    return linha if linha and len(lido) >= LETRAS_DO_TRECHO and lido in normalizar(" ".join(_limpa(linha.get(c)) for c in ("classe", "grupo", "descricao"))) else None
