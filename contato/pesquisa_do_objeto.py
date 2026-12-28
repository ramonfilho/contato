"""A pesquisa do objeto, antes de escrever: o que os outros órgãos pedem quando compram a mesma coisa.

Para que serve: o sistema saber o que aquele objeto exige e que medidas formam o preço dele, mesmo quando Contagem nunca comprou.
Entrada: a compra e o que o sistema já tem guardado do mesmo objeto (contato/valores_do_objeto.py). O portal nacional não entra no caminho da página.
O que acontece:
1- `pesquisar` começa quando o pedido abre. Uma chamada ao modelo pequeno diz que medidas formam o preço, enquanto o programa junta as linhas do índice do dia, do banco de preços e dos termos
   de Contagem. A segunda chamada diz o valor que mais órgãos usam (contato/medidas_do_preco.py);
2- quando uma pergunta fica sem sugestão, `completar` abre no portal o termo de até LIMITE compras do mesmo objeto, um órgão de cada, com pausa e fora da tela, e guarda o que tirou em
   "guardadas". A próxima compra do mesmo objeto lê dali (`do_mesmo_objeto`) e não volta ao portal;
3- dos termos saem as normas técnicas e os documentos que eles pedem, e conta quem pede é o órgão, e não o documento. O que só um órgão pede não entra;
4- a norma da lei e da agência só entra pela tabela conferida em fonte oficial (contato/objeto_regulado.py). Daqui saem só as normas técnicas (ABNT, ISO, NR).
Saída: um JSON só, que se guarda com o pedido e que o redator lê em compra["objeto"]. A página só lê.
Quem usa: a função da nuvem que prepara o pedido, contato/redator.py e scripts/redator/mede_objeto.py.
"""
from __future__ import annotations

import datetime as dt
import re
import time
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from contato import medidas_do_preco, objeto_regulado, perguntas_da_compra
from contato import redator_trechos as trechos
from contato import valores_do_objeto as valores
from contato.redator_conferencia import simples

LIMITE = 5                    # termos que se abrem no portal, um por órgão
PAUSA_S = 3                   # entre dois pedidos ao portal
LETRAS_GUARDADAS = 6_000      # de cada termo lido, só as linhas com medida
MINIMO = 2                    # órgãos que pedem a mesma coisa
PARECIDO = 0.6                # quanto das palavras do item o objeto da compra de fora precisa ter
MESMO = 0.5                   # quanto das palavras dos dois itens é igual, para uma compra usar o que a outra leu no portal
_GERAIS = frozenset(["servico", "servicos", "aquisicao", "compra", "fornecimento", "contratacao", "empresa", "especializada", "para", "com", "por", "dos", "das", "uma", "sem", "nas", "nos", "aos", "pelo", "pela", "municipal", "municipais", "unidade", "unidades", "tipo", "material"])
_TECNICA = re.compile(r"\b(?:abnt )?(nbr(?: (?:iso|iec|nm))*|iso(?:/iec)?|iec|nr)[ -]*(?:n[o.]* ?)?(\d{1,6}(?:[.-]\d{1,3})?)(?::(\d{4}))?")
_DOCUMENTOS = {"certificado do Inmetro": r"inmetro", "laudo de ensaio de laboratório": r"laudos? (?:tecnicos? )?(?:de|do|emitid\w+ por) (?:ensaio|laborator|analise)", "ficha com dados de segurança (FDS)": r"\bfispq\b|\bfds\b|ficha (?:de informac\w+|com dados) de seguranca",
               "ficha técnica do fabricante": r"ficha tecnica", "licença ambiental": r"licenca (?:ambiental|de operacao)", "treinamento de quem vai usar": r"treinamento", "assistência técnica": r"assistencia tecnica"}


@dataclass(frozen=True)
class Termo:
    orgao: str
    texto: str
    contagem: bool = False
    endereco: str = ""
    pede: tuple[tuple[str, str], ...] = ()       # o que uma leitura guardada já disse que ele pede


def palavras(compra: Mapping[str, Any]) -> list[str]:
    """As palavras do primeiro item que dizem o que ele é, na ordem em que a pessoa escreveu."""
    ditas = re.findall(r"[a-z0-9-]{3,}", simples(str(compra["itens"][0].get("texto") or compra.get("titulo") or "")))
    return list(dict.fromkeys(p for p in ditas if p not in _GERAIS))[:5]


def _raizes(texto: str) -> set[str]:
    """As raízes das palavras, com o plural e o singular iguais."""
    return trechos.raizes(re.sub(r"s\b", "", simples(texto)))


def _semelhanca(raizes: set[str], objeto: str) -> float:
    return len(raizes.intersection(_raizes(objeto))) / max(1, len(raizes))


def do_banco(con: Any, compra: Mapping[str, Any], limite: int = 4) -> list[Termo]:
    """Os termos de Contagem do mesmo objeto, que já estão lidos no banco das compras."""
    raizes = _raizes(" ".join(palavras(compra)[:3]))
    todas = con.execute("SELECT chave_origem, orgao, objeto, publicada_em FROM compra_publicada_do_orgao WHERE origem = 'contagem' AND objeto IS NOT NULL").fetchall()
    if not any(_semelhanca(raizes, c[2]) >= PARECIDO for c in todas):       # o objeto de Contagem costuma dizer o grupo, e não o item
        raizes = _raizes(" ".join([p for p in re.findall(r"[a-z]{4,}", simples(str(compra.get("titulo") or ""))) if p not in _GERAIS][:2]))
    boas = sorted((c for c in todas if _semelhanca(raizes, c[2]) >= PARECIDO), key=lambda c: str(c[3]), reverse=True)[:limite * 3]
    saem: list[Termo] = []
    for chave, orgao, _objeto, _quando in boas:
        texto = "\n".join(l[0] for l in con.execute("SELECT texto FROM parte_do_documento_da_compra WHERE chave_compra = %s AND tipo = 'termo_de_referencia' AND vigente ORDER BY sequencial_documento, ordem", (chave,)).fetchall())
        if len(texto) > 3_000 and len(saem) < limite:
            saem.append(Termo(str(orgao), texto, contagem=True))
    return saem


def textos_da_busca(compra: Mapping[str, Any]) -> list[str]:
    """Com que palavras se procura o mesmo objeto: o texto de cada um dos três primeiros itens."""
    return list(dict.fromkeys(" ".join(str(i["texto"]).split())[:160] for i in compra["itens"][:3]))


def pede(t: Termo) -> set[tuple[str, str]]:
    """As normas técnicas e os documentos que um termo pede."""
    s = simples(t.texto)
    tecnicas = {("norma técnica", f"{m.group(1).upper()} {m.group(2)}") for m in _TECNICA.finditer(s)}
    return tecnicas.union(t.pede, (("documento", nome) for nome, padrao in _DOCUMENTOS.items() if re.search(padrao, s)))


def que_se_repetem(termos: Sequence[Termo], minimo: int = MINIMO) -> list[dict[str, Any]]:
    """As normas técnicas e os documentos que pelo menos `minimo` órgãos pedem."""
    quem: dict[tuple[str, str], set[str]] = defaultdict(set)
    for t in termos:
        for x in pede(t):
            quem[x].add(valores.mesmo_orgao(t.orgao, t.contagem))
    return [{"tipo": tipo, "o_que": o_que, "orgaos": len(o), "de": len({valores.mesmo_orgao(t.orgao, t.contagem) for t in termos})} for (tipo, o_que), o in sorted(quem.items(), key=lambda x: (-len(x[1]), x[0])) if len(o) >= minimo]


def _sem_documento(m: Mapping[str, Any]) -> bool:
    """A medida que nenhum documento respondeu: está vazia ou só tem a estimativa do sistema. A conta e as entregas são da secretaria."""
    return not m["resposta"] and (not m["sugestao"] or m.get("fonte") == "estimativa") and m["chave"] not in perguntas_da_compra.FORA_DO_QUADRO


def _com_a_lista(pesquisa: Mapping[str, Any], compra: Mapping[str, Any], hoje: dt.date) -> dict[str, Any]:
    return {**pesquisa, "lista": perguntas_da_compra.para_guardar(pesquisa, compra, medidas_do_preco.VERSAO, hoje)}


def _sugerir(lida: Mapping[str, Any], compra: Mapping[str, Any], achadas: Sequence[valores.Linha], perguntar: Callable[[str, str], str]) -> dict[str, Any]:
    """As medidas que ainda não têm sugestão nem resposta, com o valor que mais órgãos usam."""
    objeto = trechos.raizes(" ".join(palavras(compra)))
    faltam = [(m, valores.da_medida(m, [x for x in achadas if x.contagem or not m.get("so_dela")], objeto)) for m in lida["medidas"] if _sem_documento(m)]
    faltam = [(m, dela) for m, dela in faltam if dela]
    if not faltam or lida.get("simples"):
        return dict(lida)
    ditos = medidas_do_preco.com_valores(perguntar(*medidas_do_preco.chamada_dos_valores(compra, faltam)), faltam)
    return {**lida, "medidas": [{**m, **ditos.get(m["chave"], {})} for m in lida["medidas"]]}


def pesquisar(compra: Mapping[str, Any], *, de_contagem: Sequence[Termo], do_que_temos: Callable[[Sequence[str]], Sequence[valores.Linha]], perguntar: Callable[[str, str], str],
              guardadas: Sequence[Mapping[str, Any]] = (), lista: Mapping[str, Any] | None = None, hoje: dt.date | None = None) -> dict[str, Any]:
    """A pesquisa que a página espera: duas chamadas curtas ao modelo e nenhum pedido ao portal. Com a `lista` de uma compra do mesmo tipo, nenhuma chamada. A fonte ou o modelo fora do ar deixam a parte deles vazia, e o pedido segue."""
    termos, faltou = [*de_contagem, *_como_termos(guardadas)], []

    def do_guardado(textos: Sequence[str]) -> list[valores.Linha]:
        try:
            return list(do_que_temos(textos)) if textos else []
        except Exception as erro:                # noqa: BLE001  a pesquisa ajuda o pedido, e não o segura
            faltou.append(f"o que já está guardado não respondeu ({type(erro).__name__})")
            return []
    lida: dict[str, Any] = {"simples": False, "medidas": []}
    achadas: list[valores.Linha] = []
    dia = hoje or dt.date.today()          # noqa: DTZ011
    if pronta := perguntas_da_compra.reaproveitar(lista, compra, medidas_do_preco.VERSAO, dia):
        return {"versao": 3, "origem": "a lista de uma compra anterior do mesmo tipo", "faltou": [], "termos": [{"orgao": t.orgao, "endereco": t.endereco, "contagem": t.contagem} for t in termos],
                "repetidos": que_se_repetem(termos), "guardadas": [dict(g) for g in guardadas], **pronta, "medidas": perguntas_da_compra.preencher(perguntas_da_compra.do_programa(pronta, compra), compra), "lista": dict(lista or {})}
    with ThreadPoolExecutor(1) as fila:
        primeiras = fila.submit(do_guardado, textos_da_busca(compra))
        try:
            lida = medidas_do_preco.ler(perguntar(*medidas_do_preco.chamada(compra)), compra)
            achadas = [*primeiras.result(), *do_guardado([] if lida["simples"] else [m["procura"] for m in lida["medidas"] if not m["so_dela"]]), *valores.dos_termos(termos)]
            lida = _sugerir(lida, compra, achadas, perguntar)
        except Exception as erro:                # noqa: BLE001
            faltou.append(f"o modelo não respondeu ({type(erro).__name__})")
    n = len({valores.mesmo_orgao(x.orgao, x.contagem) for x in achadas})
    lida = {**lida, "medidas": perguntas_da_compra.preencher(perguntas_da_compra.do_programa(lida, compra), compra)}
    return _com_a_lista({"versao": 3, "origem": f"o que {n} {'órgão escreveu' if n == 1 else 'órgãos escreveram'} em compras parecidas" if n else "nenhuma compra parecida foi achada", "faltou": faltou,
            "termos": [{"orgao": t.orgao, "endereco": t.endereco, "contagem": t.contagem} for t in termos], "repetidos": que_se_repetem(termos), "guardadas": [dict(g) for g in guardadas], **lida}, compra, dia)


def falta_sugestao(pesquisa: Mapping[str, Any]) -> bool:
    """Se vale abrir o portal: há pergunta sem sugestão, que outro órgão pode responder, e este objeto ainda não foi lido lá."""
    return not pesquisa.get("simples") and not pesquisa.get("guardadas") and any(m["peso"] >= medidas_do_preco.MEXE and _sem_documento(m) and not m.get("so_dela") for m in pesquisa.get("medidas") or [])


def a_abrir(compra: Mapping[str, Any], compras: Sequence[Mapping[str, Any]], limite: int = LIMITE) -> list[dict[str, Any]]:
    """As compras do índice do dia que são do mesmo objeto, uma por órgão. A de objeto mais curto vem antes, porque compra só aquilo."""
    raizes = _raizes(" ".join(palavras(compra)[:3]))
    saem: dict[Any, dict[str, Any]] = {}
    boas = [c for c in compras if c.get("chave") and simples(str(c.get("municipio") or "")) != "contagem" and _semelhanca(raizes, c["objeto"]) >= PARECIDO]
    for c in sorted(boas, key=lambda c: (-round(_semelhanca(raizes, c["objeto"]), 1), len(c["objeto"]))):
        saem.setdefault(valores.mesmo_orgao(str(c.get("orgao") or "")), dict(c))
    return list(saem.values())[:limite]


def completar(pesquisa: Mapping[str, Any], compra: Mapping[str, Any], *, compras: Sequence[Mapping[str, Any]], texto: Callable[[str, str], str | None], perguntar: Callable[[str, str], str],
              do_que_temos: Callable[[Sequence[str]], Sequence[valores.Linha]] = lambda _: [], dormir: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """Fora da tela: abre o termo de até LIMITE compras do mesmo objeto, uma vez, e completa as perguntas sem sugestão. `texto(chave, objeto)` traz o termo ou None, e levanta erro quando
    o portal recusa: aí a leitura para, sem insistir."""
    if not falta_sugestao(pesquisa):
        return dict(pesquisa)
    guardadas: list[dict[str, Any]] = []
    for n, c in enumerate(a_abrir(compra, compras)):
        if n:
            dormir(PAUSA_S)
        try:
            inteiro = texto(c["chave"], c["objeto"])
        except Exception:                        # noqa: BLE001  o portal recusou
            break
        if inteiro:
            guardadas.append({"orgao": f"{c['orgao']} ({c['uf']})", "endereco": endereco(c["chave"]), "texto": medidas_do_preco.com_medida(inteiro, trechos.raizes(" ".join(palavras(compra))), LETRAS_GUARDADAS),
                              "pede": sorted(list(x) for x in pede(Termo("", inteiro)))})
    if not guardadas:
        return dict(pesquisa)
    termos = _como_termos(guardadas)
    faltam = [m["procura"] for m in pesquisa["medidas"] if _sem_documento(m) and not m.get("so_dela")]
    nova = _sugerir(pesquisa, compra, [*valores.dos_termos(termos), *do_que_temos([*textos_da_busca(compra), *faltam])], perguntar)
    return {**_com_a_lista(nova, compra, dt.date.today()), "guardadas": guardadas, "repetidos": que_se_repetem(termos) or list(pesquisa.get("repetidos") or []),
            "termos": [*(pesquisa.get("termos") or []), *({"orgao": t.orgao, "endereco": t.endereco, "contagem": False} for t in termos)]}


def _como_termos(guardadas: Sequence[Mapping[str, Any]]) -> list[Termo]:
    return [Termo(g["orgao"], g["texto"], endereco=g["endereco"], pede=tuple((a, b) for a, b in g["pede"])) for g in guardadas]


def endereco(chave: str) -> str:
    """A página da compra no portal nacional, a partir da chave CNPJ-1-SEQUENCIAL/ANO."""
    m = re.fullmatch(r"(\d{14})-1-(\d+)/(\d{4})", chave)
    return f"https://pncp.gov.br/app/editais/{m[1]}/{m[3]}/{int(m[2])}" if m else ""


def do_mesmo_objeto(compra: Mapping[str, Any], outras: Sequence[tuple[Mapping[str, Any], Mapping[str, Any]]]) -> list[dict[str, Any]]:
    """O que uma compra anterior do mesmo objeto já tirou do portal. `outras` são os pares (compra, pesquisa), da mais nova para a mais velha."""
    minhas = _raizes(" ".join(palavras(compra)[:3]))
    for outra, pesquisa in outras:
        dela = _raizes(" ".join(palavras(outra)[:3]))
        if pesquisa.get("guardadas") and minhas and dela and len(minhas.intersection(dela)) / max(len(minhas), len(dela)) >= MESMO:
            return [dict(g) for g in pesquisa["guardadas"]]
    return []


def juntar(nova: Mapping[str, Any], no_banco: Mapping[str, Any] | None) -> dict[str, Any]:
    """A pesquisa que volta depois não apaga o que a pessoa já respondeu, nem troca a sugestão que ela já leu."""
    ditas = {m["chave"]: m for m in (no_banco or {}).get("medidas") or []}

    def dela(m: Mapping[str, Any]) -> dict[str, Any]:
        velha = ditas.get(m["chave"])
        return {**m, "resposta": velha["resposta"], **({k: velha[k] for k in ("sugestao", "origem", "fonte") if k in velha} if velha["sugestao"] and (velha["resposta"] or velha.get("fonte") != "estimativa") else {})} if velha else dict(m)
    return {**nova, "medidas": [dela(m) for m in nova["medidas"]]}


def linhas(pesquisa: Mapping[str, Any] | None) -> list[str]:
    """O que a pesquisa achou, para a chamada que decide a ficha."""
    p = pesquisa or {}
    return [f"{x['o_que']}: {x['orgaos']} de {x['de']} órgãos pedem" for x in p.get("repetidos") or []] + [f"{m['nome']}: {m['vale']} ({m['origem']})" for m in medidas_do_preco.valendo(p)]


def fechar(decide: Mapping[str, Any], compra: Mapping[str, Any]) -> dict[str, Any]:
    """A decisão do modelo com o que a norma pede e com as medidas que formam o preço. É a única linha que o redator chama depois de decidir."""
    d = objeto_regulado.fechar(decide, compra)
    novas = [{"exigencia": m["nome"][:1].upper() + m["nome"][1:], "medida": m["vale"], "confere": "conferência do fiscal na execução", "origem": m["origem"]} for m in medidas_do_preco.valendo(compra.get("objeto") or {}) if m["chave"] not in perguntas_da_compra.FORA_DO_QUADRO]
    da_norma = len([x for x in objeto_regulado.exigencias(compra) if x["de"] != "municipio"])
    juntos = [*d["requisitos"][:da_norma], *novas, *d["requisitos"][da_norma:]]
    unicos = {simples(x["exigencia"]): x for x in reversed(juntos)}          # a mesma exigência uma vez só, e vale a primeira, que é a da norma
    d["requisitos"] = [x for x in juntos if unicos[simples(x["exigencia"])] is x][:objeto_regulado.REQUISITOS + len(novas)]
    return d
