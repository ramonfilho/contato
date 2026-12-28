"""De que lado cada documento está em cada assunto que o estudo e o termo têm de dizer igual, e o lado certo pela ficha da compra.

Entrada: a ficha (contato/redator_ficha.py), a natureza da compra e, no termo, o estudo já escrito. Processamento: decidir() fecha um lado por assunto (atestado, amostra, sigilo do preço,
peça, subcontratação, descarga, forma de contratar, quem recebe e quando se paga), nesta ordem: o que a ficha decidiu, o que o estudo já disse e a regra da lei. ditas() lê o lado de cada
frase, e contradiz() devolve o certo quando os dois divergem. Saída: as linhas que a redação recebe (em_linhas) e as divergências entre dois textos (entre).
Quem usa: contato/redator.py, na redação e na conferência do fim, e contato/redator_vicios.py. Como se prova: tests/test_redator_posicoes.py."""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from contato.redator_conferencia import FALTA, simples

_NAO = r"(?:nao (?:se |sera |serao |ha |e |sao |cabe |havera )?(?:\w+ )?(?:exig\w+|pede\w*|solicit\w+|necessari\w+|requer\w*|previst\w+|preve\w*)|\bdispens\w+|sem (?:a )?exig\w+|desnecessari\w+|deixa de exigir)"
_PEDE = r"(?:exig\w+|apresent\w+|comprov\w+|entreg\w+|solicit\w+|devera\w*|convoc\w+)"
_ATESTADO = r"(?:atestados?|(?:capacidade|qualificacao|aptidao) tecnica|experiencia anterior|qualificacao tecnico-operacional|qualificacao economico-financeira ou tecnica)"
_DA_DISPUTA = r"(?:primeir[ao]s? (?:colocad|classificad)\w+|licitantes?|vencedor\w*|pregoeir\w+|propostas?|antes da (?:adjudicacao|habilitacao|homologacao|contratacao))"


@dataclass(frozen=True)
class Assunto:
    chave: str
    nome: str
    lados: Mapping[str, str]          # lado: como a frase, sem acento, diz isso. O primeiro que casa vale, e por isso a negação vem antes
    certo: Mapping[str, str]          # lado: a frase que a redação copia
    nas_partes: tuple[str, ...] = ()  # vazia: em qualquer parte


ASSUNTOS: tuple[Assunto, ...] = (
    Assunto("atestado", "atestado de experiência", {
        "dispensa": rf"{_NAO}[^.;]{{0,90}}\b{_ATESTADO}|\b{_ATESTADO}[^.;]{{0,90}}{_NAO}",
        "exige": rf"\b{_PEDE}\b[^.;]{{0,90}}\batestados?\b|\batestados?\b[^.;]{{0,90}}\b{_PEDE}\b"},
        {"exige": "A empresa apresenta atestado de que já fez objeto parecido (Lei 14.133/2021, art. 67, II), pedido no estudo e no termo.",
         "dispensa": "Não se exige atestado de experiência (Lei 14.133/2021, art. 70, III), nem no estudo nem no termo."}),
    Assunto("amostra", "amostra", {
        "dispensa": rf"\bnenhuma amostra\b|\bdo que (?:uma |a )?amostra|{_NAO}[^.;]{{0,60}}\bamostras?\b|\bamostras?\b[^.;]{{0,60}}{_NAO}",
        "exige": rf"\b{_DA_DISPUTA}\b[^.;]{{0,90}}\b(?:apresent\w+|entreg\w+|envi\w+)\b[^.;]{{0,40}}\bamostras?\b|\bamostras?\b[^.;]{{0,60}}\b(?:exigida|{_DA_DISPUTA})\b|\bexig\w+ (?:a |de |uma )?amostras?\b(?![^.;]*(?:imporia|afastaria|oneraria|restringiria|encareceria|poderia))"},
        {"exige": "A primeira colocada entrega amostra, com o teste da ficha.", "dispensa": "Não se exige amostra."}),
    Assunto("sigilo", "sigilo do preço", {
        "publico": r"(?:orcamento|preco|valor|pesquisa)[^.;]{0,60}(?:nao (?:e|sera|tem carater) sigilos\w+|e public\w+)|\bcada (?:unidade|item)\b[^.;]{0,30} custa r\$",
        "sigiloso": r"(?:orcamento|preco|valor|pesquisa|estimativa|mapa)\w*[^.;]{0,90}\bsigilos\w+|\bsigilos\w+[^.;]{0,60}(?:orcamento|preco|valor|pesquisa)|\bsob sigilo\b"},
        {"publico": "O valor estimado é público e está neste documento, item por item. Não há sigilo do orçamento (Lei 14.133/2021, arts. 13 e 24).",
         "sigiloso": "O orçamento estimado é sigiloso até a fase de lances (Lei 14.133/2021, art. 24), e nenhum preço aparece neste documento."}),
    Assunto("peca", "quem paga a peça", {
        "inclusa": r"\b(?:preco|valor|remuneracao)\b[^.;]{0,80}\binclu\w+[^.;]{0,80}\bpecas\b|\bpecas\b[^.;]{0,80}\b(?:inclu(?:s|id)\w+ no (?:preco|valor)|sem (?:custo|cobranca) (?:adicional|a parte))",
        "a_parte": r"\bpaga\w*[^.;]{0,60}\bpecas\b[^.;]{0,40}\b(?:necessarias|trocadas|usadas|aplicadas)|\borcamento\b[^.;]{0,80}\b(?:pecas?|troca)\b|\bpecas?\b[^.;]{0,80}\b(?:orcamento (?:previo|aprovado)|pag[ao]s? a parte|ressarci\w+)"},
        {"inclusa": "O preço já inclui as peças. Não há orçamento nem pagamento à parte por peça trocada.",
         "a_parte": "A peça é paga à parte, só a que for trocada, com orçamento aprovado antes pelo fiscal. O preço do serviço não a inclui."}),
    Assunto("subcontratacao", "subcontratação", {
        "permite_parte": r"subcontrat\w+ (?:total|integral)(?! ou parcial)|(?:total|integral)\w*[^.;]{0,20}subcontrat\w+",
        "veda": r"(?:nao (?:e |sera )?(?:admit\w+|permit\w+|autoriz\w+|cabe\w*)|ved\w+|proib\w+)[^.;]{0,50}\bsubcontrat\w+|\bsubcontrat\w+[^.;]{0,50}(?:nao (?:e |sera )?(?:admit\w+|permit\w+|autoriz\w+)|vedad\w+|proibid\w+)",
        "permite": r"(?:admit\w+|permit\w+|autoriz\w+|pode\w*)[^.;]{0,50}\bsubcontrat\w+|\bsubcontrat\w+[^.;]{0,50}(?:admitid\w+|permitid\w+|autorizad\w+)"},
        {"veda": "Não se admite subcontratação do objeto.", "permite_parte": "A subcontratação de parte do objeto é admitida, com autorização do gestor. A total é vedada.", "permite": "A subcontratação de parte do objeto é admitida, com autorização do gestor."}),
    Assunto("descarga", "quem descarrega", {
        "contratada": r"\b(?:contratada|fornecedor\w*|empresa|transportador\w*)\b[^.;]{0,90}\b(?:descarreg\w+|descarga)\b|\b(?:descarreg\w+|descarga)\b[^.;]{0,90}\b(?:pela contratada|por conta da|da contratada|do fornecedor)",
        "municipio": r"\b(?:pessoal|equipe|servidores)(?: \w+){0,3} para (?:a descarga|descarregar)|\b(?:municipio|unidade|secretaria|centro) (?:descarrega\w*|faz a descarga|fara a descarga|providencia\w* a descarga)\b"},
        {"contratada": "A contratada descarrega o produto no lugar da entrega, sem custo à parte. O Município só confere.", "municipio": "O Município descarrega o produto com pessoal próprio."}),
    Assunto("forma", "nome da forma de contratar", {
        "direta": r"\bcompra direta\b(?![^.;]{0,40}(?:nao cabe|afastad|descartad))",
        "pregao": r"\bpregao\b"},
        {"pregao": 'A forma de contratar é o pregão eletrônico. A solução se chama "compra do produto" ou "contratação do serviço", nunca "compra direta", que para o jurídico é compra sem licitação.',
         "direta": "A contratação é direta, sem licitação, com o artigo da lei que a permite."}),
    Assunto("recebe_provisorio", "quem recebe primeiro", {
        "gestor": r"(?:recebimento provisorio|provisoriamente)(?:(?!definitiv|\bfisca)[^.;]){0,60}\b(?:pel[oa]|d[oa]) gestor|gestor (?:do contrato )?(?:recebe|recebera)[^.;]{0,30}provisoriamente",
        "fiscal": r"(?:recebimento provisorio|provisoriamente)(?:(?!definitiv|\bgestor)[^.;]){0,60}\b(?:pel[oa]|d[oa]) fisca|fiscal (?:do contrato )?(?:recebe|recebera)[^.;]{0,30}provisoriamente"},
        {"fiscal": "O fiscal faz o recebimento provisório.", "gestor": "O gestor faz o recebimento provisório."}),
    Assunto("paga_quando", "quando se paga", {
        "por_mes": r"\bpagamento\b[^.;]{0,50}\b(?:mensal|por mes|a cada mes)\b|\bpag\w+ (?:mensalmente|por mes)\b",
        "por_etapa": r"\bpagamento\b[^.;]{0,50}\bpor etapas?\b|\bpago por etapa",
        "uma_vez": r"\bpagamento\b[^.;]{0,50}\b(?:em parcela unica|unico|de uma (?:so )?vez)\b"},
        {"por_mes": "O pagamento é mensal, pelo que foi medido no mês.", "por_etapa": "O pagamento é por etapa recebida.", "uma_vez": "O pagamento é em parcela única, depois do recebimento definitivo."}),
)
POR_CHAVE = {a.chave: a for a in ASSUNTOS}


def lado(assunto: Assunto, frase: str) -> str | None:
    """O lado que a frase toma, ou None quando ela não fala do assunto."""
    s = simples(FALTA.sub(" ", frase))
    return next((l for l, padrao in assunto.lados.items() if re.search(padrao, s)), None)


def _briga(a: str, b: str) -> bool:
    """Vedar só a subcontratação total não contradiz permitir a de uma parte."""
    return a != b and {a, b} != {"permite", "permite_parte"}


_HIPOTESE = re.compile(r"^(?:sem (?:essa|esta|ela|ele|isso|o|a)\b|com isso\b)|\b(?:poderia\w*|haveria|ficaria\w*|exigiria\w*|deixaria\w*|nao precisa\w*)\b|\bnao ha orcamento nem\b")


def ditas(frases: Iterable[str]) -> dict[str, dict[str, list[str]]]:
    """assunto: {lado: as frases que o tomam}."""
    saem: dict[str, dict[str, list[str]]] = {}
    for f in frases:
        if _HIPOTESE.search(simples(f)):          # "sem essa regra, a descarga exigiria equipe do Município" explica a regra, e não a contraria
            continue
        for a in ASSUNTOS:
            if (l := lado(a, f)) is not None:
                saem.setdefault(a.chave, {}).setdefault(l, []).append(f)
    return saem


def _da_ficha(ficha: Mapping[str, Any]) -> dict[str, tuple[str, str]]:
    """O que a ficha já decidiu, em {assunto: (lado, origem)}. Uma chave nova em ficha["decide"]["posicoes"] ({assunto: {"lado", "origem"}}) vale sem mudar este arquivo."""
    d, saem = ficha.get("decide") or {}, {"recebe_provisorio": ("fiscal", "art. 140 da Lei 14.133/2021")}
    if isinstance(d.get("amostra"), Mapping) and "exige" in d["amostra"]:
        saem["amostra"] = ("exige" if d["amostra"]["exige"] else "dispensa", "ficha da compra")
    if isinstance(d.get("atestado"), Mapping) and "exige" in d["atestado"]:
        saem["atestado"] = ("exige" if d["atestado"]["exige"] else "dispensa", "ficha da compra")
    saem.update({k: (str(v["lado"]), str(v.get("origem") or "ficha da compra")) for k, v in (d.get("posicoes") or {}).items() if k in POR_CHAVE and v.get("lado") in POR_CHAVE[k].certo})
    return saem


def decidir(ficha: Mapping[str, Any], natureza: str, estudo: Sequence[str] = ()) -> dict[str, dict[str, str]]:
    """{assunto: {"lado", "certo", "origem"}}. O que a ficha não decidiu segue o estudo, quando ele tomou um lado só, e senão a regra da lei."""
    da_ficha, do_estudo = _da_ficha(ficha), ditas(estudo)
    da_lei = {"atestado": ("exige", "Lei 14.133/2021, art. 67, II") if natureza == "servico" else ("dispensa", "Lei 14.133/2021, art. 70, III"),
              "sigilo": ("publico", "Lei 14.133/2021, arts. 13 e 24"), "forma": ("pregao", "Lei 14.133/2021, art. 29"),
              **({"descarga": ("contratada", "o preço posto no lugar da entrega")} if natureza == "material" else {})}
    da_lei_antes = ("sigilo", "forma", "descarga")       # nestes o estudo não decide sozinho: a regra vale para os dois documentos
    saem = {}
    for a in ASSUNTOS:
        lados = do_estudo.get(a.chave) or {}
        escolha = da_ficha.get(a.chave) or ((next(iter(lados)), "estudo técnico desta compra") if len(lados) == 1 and a.chave not in da_lei_antes else da_lei.get(a.chave))
        if escolha is None and len(lados) > 1:      # o estudo diz os dois: vale o que ele mais repete
            escolha = (max(lados, key=lambda l: len(lados[l])), "estudo técnico desta compra")
        if escolha:
            saem[a.chave] = {"lado": escolha[0], "certo": a.certo[escolha[0]], "origem": escolha[1]}
    return saem


def em_linhas(posicoes: Mapping[str, Mapping[str, str]]) -> list[str]:
    """O que a redação copia, uma linha por assunto."""
    return [f"{POR_CHAVE[k].nome[:1].upper() + POR_CHAVE[k].nome[1:]}: {p['certo']}" for k, p in posicoes.items() if k != "recebe_provisorio"]


def contradiz(frase: str, posicoes: Mapping[str, Mapping[str, str]]) -> list[str]:
    """O certo de cada assunto em que a frase toma outro lado."""
    return [p["certo"] for k, p in posicoes.items() if (l := lado(POR_CHAVE[k], frase)) is not None and _briga(l, p["lado"])]


def entre(aqui: Sequence[str], la: Sequence[str], posicoes: Mapping[str, Mapping[str, str]]) -> list[dict[str, str]]:
    """As frases de `aqui` que dizem o contrário de `la` ou de outra frase daqui mesmo, com o certo. Com a posição decidida, a frase errada é a que foge dela."""
    dessas, outras, saem = ditas(aqui), ditas(la), []
    for a in ASSUNTOS:
        tomados, certo = dessas.get(a.chave) or {}, posicoes.get(a.chave)
        todos = set(tomados) | set(outras.get(a.chave) or {})
        if len(todos) < 2 and not (certo and a.chave in ("sigilo", "forma")) or todos <= {"permite", "permite_parte"}:
            continue
        errados = [l for l in tomados if certo and _briga(l, certo["lado"])] or ([] if certo else sorted(tomados, key=lambda l: len(tomados[l]))[:1])
        for l in errados:
            contra = next((x[0] for o, x in {**(outras.get(a.chave) or {}), **tomados}.items() if o != l), "")
            saem += [{"assunto": a.chave, "nome": a.nome, "trecho": f, "contra": contra, "certo": certo["certo"] if certo else ""} for f in tomados[l]]
    return saem
