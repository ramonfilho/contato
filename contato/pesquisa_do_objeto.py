"""A pesquisa do objeto, antes de escrever: o que os outros órgãos pedem quando compram a mesma coisa.

Para que serve: o sistema saber o que aquele objeto exige e que medidas formam o preço dele, mesmo quando Contagem nunca comprou.
Entrada: a compra, os termos de referência de Contagem que já estão lidos e os que o portal nacional tem do mesmo objeto (`do_portal`).
O que acontece:
1- o programa procura no portal pelas palavras do item, da mais longa combinação para a mais curta, e abre o termo de até LIMITE órgãos diferentes, um pedido por vez;
2- de cada termo saem as normas técnicas e os documentos que ele pede, e conta quem pede é o órgão, e não o documento. O que só um órgão pede não entra;
3- a norma da lei e da agência só entra pela tabela conferida em fonte oficial (contato/objeto_regulado.py). Daqui saem só as normas técnicas (ABNT, ISO, NR);
4- uma chamada ao modelo pequeno diz que medidas formam o preço e o que cada termo escreveu sobre elas (contato/medidas_do_preco.py).
Saída: um JSON só, que se guarda com o pedido e que o redator lê em compra["objeto"]. Ele começa quando o pedido abre, e a página só lê.
Quem usa: a função da nuvem que prepara o pedido, contato/redator.py e scripts/redator/mede_objeto.py.
"""
from __future__ import annotations

import json
import re
import time
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from contato import busca_fora_de_contagem as fora
from contato import medidas_do_preco, objeto_regulado, regras_por_tipo
from contato import redator_trechos as trechos
from contato.redator_conferencia import simples

LIMITE = 5                    # órgãos de fora
MINIMO = 2                    # órgãos que pedem a mesma coisa
PARECIDO = 0.6                # quanto das palavras do item o objeto da compra de fora precisa ter
_GERAIS = frozenset("servico servicos aquisicao compra fornecimento contratacao empresa especializada para com por dos das uma sem nas nos aos pelo pela municipal municipais unidade unidades tipo material".split())
_TECNICA = re.compile(r"\b(?:abnt )?(nbr(?: (?:iso|iec|nm))*|iso(?:/iec)?|iec|nr)[ -]*(?:n[o.]* ?)?(\d{1,6}(?:[.-]\d{1,3})?)(?::(\d{4}))?")
_DOCUMENTOS = {"certificado do Inmetro": r"inmetro", "laudo de ensaio de laboratório": r"laudos? (?:tecnicos? )?(?:de|do|emitid\w+ por) (?:ensaio|laborator|analise)", "ficha com dados de segurança (FDS)": r"\bfispq\b|\bfds\b|ficha (?:de informac\w+|com dados) de seguranca",
               "ficha técnica do fabricante": r"ficha tecnica", "licença ambiental": r"licenca (?:ambiental|de operacao)", "treinamento de quem vai usar": r"treinamento", "assistência técnica": r"assistencia tecnica"}


@dataclass(frozen=True)
class Termo:
    orgao: str
    texto: str
    contagem: bool = False
    endereco: str = ""


def palavras(compra: Mapping[str, Any]) -> list[str]:
    """As palavras do primeiro item que dizem o que ele é, na ordem em que a pessoa escreveu."""
    ditas = re.findall(r"[a-z0-9-]{3,}", simples(str(compra["itens"][0].get("texto") or compra.get("titulo") or "")))
    return list(dict.fromkeys(p for p in ditas if p not in _GERAIS))[:5]


def _semelhanca(raizes: set[str], objeto: str) -> float:
    return len(raizes.intersection(trechos.raizes(objeto))) / max(1, len(raizes))


def do_banco(con: Any, compra: Mapping[str, Any], limite: int = 4) -> list[Termo]:
    """Os termos de Contagem do mesmo objeto, que já estão lidos no banco das compras."""
    raizes = trechos.raizes(" ".join(palavras(compra)[:3]))
    todas = con.execute("SELECT chave_origem, orgao, objeto, publicada_em FROM compra_publicada_do_orgao WHERE origem = 'contagem' AND objeto IS NOT NULL").fetchall()
    if not any(_semelhanca(raizes, c[2]) >= PARECIDO for c in todas):       # o objeto de Contagem costuma dizer o grupo, e não o item
        raizes = trechos.raizes(" ".join([p for p in re.findall(r"[a-z]{4,}", simples(str(compra.get("titulo") or ""))) if p not in _GERAIS][:2]))
    boas = sorted((c for c in todas if _semelhanca(raizes, c[2]) >= PARECIDO), key=lambda c: str(c[3]), reverse=True)[:limite * 3]
    saem: list[Termo] = []
    for chave, orgao, _objeto, _quando in boas:
        texto = "\n".join(l[0] for l in con.execute("SELECT texto FROM parte_do_documento_da_compra WHERE chave_compra = %s AND tipo = 'termo_de_referencia' AND vigente ORDER BY sequencial_documento, ordem", (chave,)).fetchall())
        if len(texto) > 3_000 and len(saem) < limite:
            saem.append(Termo(str(orgao), texto, contagem=True))
    return saem


def do_portal(compra: Mapping[str, Any], *, baixar: Callable[[str], bytes], texto: Callable[[str, str], str | None], relogio: Callable[[], float] = time.monotonic, ate: float = 60, limite: int = LIMITE,
              dormir: Callable[[float], None] = time.sleep) -> list[Termo]:
    """Os termos do mesmo objeto no portal nacional, um por órgão. `baixar` abre a busca, e `texto(chave, objeto)` traz o termo da compra (contato/entrega_do_edital_de_fora.py)."""
    inicio, ditas = relogio(), palavras(compra)
    achadas: dict[str, dict[str, Any]] = {}
    for quantas in dict.fromkeys((min(3, len(ditas)), min(2, len(ditas)), 1)):
        raizes = trechos.raizes(" ".join(ditas[:max(2, quantas)]))
        for item in json.loads(baixar(fora.url_da_busca(ditas[:quantas], {}, 1))).get("items") or []:
            c = fora.compra_do_item(item)
            if c and not c["cancelada"] and simples(str(c["municipio"])) != "contagem" and _semelhanca(raizes, c["objeto"]) >= PARECIDO:
                velha = achadas.get(c["cnpj_orgao"])
                if not velha or str(c["publicada_em"]) > str(velha["publicada_em"]):
                    achadas[c["cnpj_orgao"]] = c
        dormir(3)
        if len(achadas) >= limite:
            break
    raizes, saem = trechos.raizes(" ".join(ditas)), []
    for c in sorted(achadas.values(), key=lambda c: (-round(_semelhanca(raizes, c["objeto"]), 1), len(c["objeto"])))[:limite * 2]:
        if len(saem) == limite or relogio() - inicio > ate:
            break
        if t := texto(c["chave_origem"], c["objeto"]):
            saem.append(Termo(f"{c['orgao']} ({c['uf']})", t, endereco=c["link_do_portal"]))
    return saem


def que_se_repetem(termos: Sequence[Termo], minimo: int = MINIMO) -> list[dict[str, Any]]:
    """As normas técnicas e os documentos que pelo menos `minimo` órgãos pedem."""
    quem: dict[tuple[str, str], set[str]] = defaultdict(set)
    for t in termos:
        s = simples(t.texto)
        for m in _TECNICA.finditer(s):
            quem["norma técnica", f"{m.group(1).upper()} {m.group(2)}"].add(t.orgao)
        for nome, padrao in _DOCUMENTOS.items():
            if re.search(padrao, s):
                quem["documento", nome].add(t.orgao)
    return [{"tipo": tipo, "o_que": o_que, "orgaos": len(o), "de": len({t.orgao for t in termos})} for (tipo, o_que), o in sorted(quem.items(), key=lambda x: (-len(x[1]), x[0])) if len(o) >= minimo]


def pesquisar(compra: Mapping[str, Any], *, de_contagem: Sequence[Termo], de_fora: Callable[[], Sequence[Termo]], perguntar: Callable[[str, str], str]) -> dict[str, Any]:
    """A pesquisa inteira. O portal ou o modelo fora do ar deixam a parte deles vazia, e o pedido segue."""
    termos, faltou = list(de_contagem), []
    try:
        termos += de_fora()
    except Exception as erro:                    # noqa: BLE001  a pesquisa ajuda o pedido, e não o segura
        faltou.append(f"o portal nacional não respondeu ({type(erro).__name__})")
    try:
        lida = medidas_do_preco.ler(perguntar(*medidas_do_preco.chamada(compra, termos)), termos, compra)
    except Exception as erro:                    # noqa: BLE001
        lida, faltou = {"simples": False, "medidas": []}, [*faltou, f"o modelo não respondeu ({type(erro).__name__})"]
    n = len({t.orgao for t in termos})
    return {"versao": 1, "origem": f"termos de referência de {n} {'órgão' if n == 1 else 'órgãos'} que compraram o mesmo objeto" if n else "nenhuma compra parecida foi achada", "faltou": faltou,
            "termos": [{"orgao": t.orgao, "endereco": t.endereco, "contagem": t.contagem} for t in termos], "repetidos": que_se_repetem(termos), **lida}


def linhas(pesquisa: Mapping[str, Any] | None) -> list[str]:
    """O que a pesquisa achou, para a chamada que decide a ficha."""
    p = pesquisa or {}
    return [f"{x['o_que']}: {x['orgaos']} de {x['de']} órgãos pedem" for x in p.get("repetidos") or []] + [f"{m['nome']}: {m['vale']} ({m['origem']})" for m in medidas_do_preco.valendo(p)]


def fechar(decide: Mapping[str, Any], compra: Mapping[str, Any]) -> dict[str, Any]:
    """A decisão do modelo com o que a norma pede e com as medidas que formam o preço. É a única linha que o redator chama depois de decidir."""
    d = objeto_regulado.fechar(decide, compra)
    # a medalha, o segurança e a ambulância da prova de outro município são do tamanho dela. Aqui quem diz quantos é a ficha, pelo tamanho desta prova
    de_outra_prova = regras_por_tipo.evento(compra)
    novas = [{"exigencia": m["nome"][:1].upper() + m["nome"][1:], "medida": m["vale"], "confere": "conferência do fiscal na execução", "origem": m["origem"]} for m in medidas_do_preco.valendo(compra.get("objeto") or {}) if m.get("resposta") or not de_outra_prova]
    da_norma = len([x for x in objeto_regulado.exigencias(compra) if x["de"] != "municipio"])
    juntos = [*d["requisitos"][:da_norma], *novas, *d["requisitos"][da_norma:]]
    unicos = {simples(x["exigencia"]): x for x in reversed(juntos)}          # a mesma exigência uma vez só, e vale a primeira, que é a da norma
    d["requisitos"] = [x for x in juntos if unicos[simples(x["exigencia"])] is x][:objeto_regulado.REQUISITOS + len(novas)]
    return d
