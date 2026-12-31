"""O que o edital e a minuta do contrato tiram do termo de referência aprovado: os blocos que são copiados e os valores que são preenchidos.

Para que serve: os dois textos saem do mesmo termo, palavra por palavra. Entrada: as partes do termo ({chave, titulo, texto, quadros}) e a compra.
O que acontece: 1- o termo vira uma lista de parágrafos numerados; 2- o programa acha cada bloco pela seção e pelas palavras, e cada valor por um padrão estrito; 3- só o que o
programa não achou vai ao modelo, que responde com o número do parágrafo e o trecho literal, e nunca com texto dele. O trecho que não está no parágrafo não vale.
Saída: Leitura, com os blocos, os valores e os fatos, cada um com o parágrafo de onde saiu. Como se prova: tests/test_edital.py.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from contato import codigo_da_dotacao, ficha_do_termo
from contato import quebras_do_texto as quebras
from contato.redator_palavras import simples

BLOCOS = {"execucao": "como, onde e em que prazo o objeto é entregue ou executado", "pagamento": "recebimento, medição, liquidação e pagamento",
          "obrigacoes_do_contratante": "as obrigações do contratante", "obrigacoes_do_contratado": "as obrigações do contratado",
          "multas": "o percentual e a base de cálculo de cada multa", "qualificacao_tecnica": "os documentos de qualificação técnica pedidos ao licitante, como atestado, registro e licença",
          "documentos_da_proposta": "os documentos que o licitante manda junto com a proposta, como certificado, laudo, ficha técnica e planilha", "subcontratacao": "se a subcontratação é aceita", "garantia": "a garantia da contratação (arts. 96 a 102 da Lei 14.133), e não a garantia do produto", "gestao": "a gestão e a fiscalização do contrato"}
DAS_SECOES = {"execucao": ("execucao", "local_e_condicoes_de_entrega", "cronograma", "prazo", "prazos_de_execucao_e_vigencia_do_contrato", "garantia_do_objeto"),
              "pagamento": ("medicao_e_pagamento", "recebimento"), "obrigacoes_do_contratante": ("obrigacoes_do_contratante",), "obrigacoes_do_contratado": ("obrigacoes_da_contratada",),
              "qualificacao_tecnica": ("qualificacao_tecnica",), "subcontratacao": ("subcontratacao",), "garantia": ("garantia_da_contratacao",), "gestao": ("gestao_e_fiscalizacao",)}
VALORES = {"objeto": "o objeto da contratação, como o termo escreve, sem as quantidades", "vigencia": "o prazo de vigência do contrato", "prazo_de_entrega": "o prazo de entrega ou de início da execução",
           "criterio": "o critério de julgamento"}
_N = r"(\d{1,3}\s*(?:\([^)]{2,60}\)\s*)?(?:dias?(?:\s+(?:[uú]teis|corridos))?|horas?|meses|m[eê]s|anos?))"
_VIGENCIA = re.compile(rf"(?i)vig[eê]ncia(?:\s+d[aeo]\s+(?:contrato|contrata[cç][aã]o|presente\s+\w+|instrumento\s+\w+))?[^.;:]{{0,140}}?{_N}")
_ENTREGA = re.compile(rf"(?i)(?:entreg\w+|fornecimento|in[ií]cio|execu[cç][aã]o|instala[cç][aã]o)[^.;]{{0,220}}?(?:prazo|at[eé]|em)[^.;]{{0,90}}?{_N}")
_CRITERIO = re.compile(r"(?i)(menor\s+pre[cç]o|maior\s+desconto)[^.;]{0,60}?\b(global|item|itens|lote|lotes|grupo|unit[aá]rio)\b")
_OBJETO = re.compile(r"(?i)(?:objeto\b[^.:]{0,90}?(?:(?<![\wÀ-ÿ])é(?![\wÀ-ÿ])|consiste\s+(?:em|na|no)|a\s+escolha\s+d\w+\s+[^.]{0,40}?para)|tem\s+(?:por|como)\s+objeto|constitui\s+(?:o\s+)?objeto[^.:]{0,60}?)\s*(?:[ao]s?\s+)?(.{12,600}?)(?:\.\s|\.$|;|,\s*conforme|,\s*nos termos|,\s*de acordo com|,\s*nas condi[cç][oõ]es|$)")
_ABRE_O_OBJETO = re.compile(r"(?i)(?:registro\s+de\s+pre[cç]os?|contrata[cç][aã]o|aquisi[cç][aã]o|presta[cç][aã]o|fornecimento|loca[cç][aã]o|credenciamento)\b(?=.{25})")
_DOTACAO = re.compile(r"\b\d{1,4}(?:\.\d{1,4}){3,8}(?:[.\s-]+\d{4,10}){0,3}\b")
_TITULO = re.compile(r"^[^.;:]{3,90}:?$")
_MARCA = re.compile(r"^\s*(?:(\d{1,2}(?:\.\d{1,3})*)\s*\.?\s+(?=\S)|([a-z])\s*[).]\s+|([IVXL]{1,6})\s*[-–.)]\s+|([-•●▪])\s*)")
_ABRE = re.compile(r"\b(?:sao|e|sera|serao|deve\w*|pode\w*|compete\w*|cabe\w*|obriga|veda\w*|constitu\w*|compreend\w*|inclu\w*|segue\w*|seguintes?)\b")          # a frase que abre lista tem verbo, e o título não
_REF = re.compile(r"(?i)\b((?:sub)?ite(?:m|ns)\s+\d{1,2}(?:\.\d{1,3})*(?:(?:\s*,\s*|\s+e\s+)\d{1,2}(?:\.\d{1,3})+)*)(?!\s*(?:d[aeo]s?|dest[ae]|dess[ae])\s)")


@dataclass
class Paragrafo:
    n: int
    chave: str
    titulo: str
    nivel: int                # 1 é o mais alto. A alínea é 9
    texto: str
    com_numero: bool = False


@dataclass
class Leitura:
    paragrafos: list[Paragrafo]
    blocos: dict[str, list[int]] = field(default_factory=dict)
    valores: dict[str, tuple[str, int]] = field(default_factory=dict)
    fatos: dict[str, bool] = field(default_factory=dict)
    quadros: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    pelo_modelo: list[str] = field(default_factory=list)

    def faltam(self) -> list[str]:
        return [b for b in ("execucao", "pagamento", "obrigacoes_do_contratante", "obrigacoes_do_contratado", "gestao") if not self.blocos.get(b)] + [v for v in VALORES if v not in self.valores]


def paragrafos(partes: Sequence[Mapping[str, Any]]) -> list[Paragrafo]:
    sai: list[Paragrafo] = []
    for p in partes:
        antes = ""
        for bruto in re.split(r"\n\s*\n|\n(?=\s*[-•]\s)", p.get("texto") or ""):
            t = re.sub(r"\s+", " ", bruto).strip()
            if not t:
                continue
            if antes and quebras.continua(antes, t):          # o termo lido de PDF também corta em "da Lei nº" e "14.133, de 2021"
                antes, sai[-1].texto = antes + " " + t, sai[-1].texto + " " + t
                continue
            antes, m = t, _MARCA.match(t)
            if m and m.group(1) and quebras.marca(t)[0] is None:
                m = None                                      # "10 (dez) dias" e "14.133/2021" abrem a frase, e não numeram a cláusula
            nivel, numero = 1, False
            if m:
                nivel, numero = (max(1, m.group(1).count(".")), True) if m.group(1) else (9, False)
                t = t[m.end():].strip() or t
            sai.append(Paragrafo(len(sai) + 1, p["chave"], p.get("titulo") or "", nivel, t, numero))
    return sai


def _marcados(ps: Sequence[Paragrafo], padrao: str, chaves: Sequence[str] = (), fora: str = "") -> list[int]:
    return [p.n for p in ps if (not chaves or p.chave in chaves) and re.search(padrao, simples(p.texto)) and not (fora and re.search(fora, simples(p.texto)))]


def _abertura(ps: Sequence[Paragrafo], n: int) -> int | None:
    """O parágrafo que abre a lista de que o parágrafo n é um item: "É vedado à contratada:". Sem ele, o item sozinho perde o sentido."""
    for p in reversed(ps[max(0, n - 16):n - 1]):
        if p.chave != ps[n - 1].chave:
            return None
        if p.texto.rstrip().endswith(":"):
            return p.n if ps[n - 1].nivel >= p.nivel else None
        if not re.search(r"[;,](?:\s*(?:e|ou),?)?$", p.texto.rstrip()):
            return None
    return None


def _com_a_lista(ps: Sequence[Paragrafo], ns: Sequence[int]) -> list[int]:
    """Os parágrafos achados e, quando um deles termina em dois pontos, os itens da lista que ele abre. O que é item de uma lista traz a frase que a abre."""
    sai = [*ns, *(a for n in ns if (a := _abertura(ps, n)) is not None)]
    for n in ns:
        if ps[n - 1].texto.rstrip().endswith(":"):
            dono = ps[n - 1]
            for p in ps[n:n + 15]:
                if p.chave != dono.chave or p.nivel <= dono.nivel and not (p.nivel == dono.nivel and re.search(r"(?:;|; ?(?:e|ou))$", ps[p.n - 2].texto) and ps[p.n - 2].n != dono.n) \
                        and not (p.n == n + 1 and p.texto.rstrip().endswith((";", "; e", "; ou"))):
                    break
                sai.append(p.n)
    return sorted(set(sai))


def _obrigacoes(ps: Sequence[Paragrafo]) -> dict[str, list[int]]:
    """A seção única das obrigações, repartida pelo subtítulo de cada lado."""
    sai: dict[str, list[int]] = {"obrigacoes_do_contratante": [], "obrigacoes_do_contratado": []}
    lado = None
    for p in ps:
        if p.chave != "obrigacoes":
            continue
        t = simples(p.texto)
        if len(t) < 160 and (m := re.search(r"(obrigacoes|deveres|responsabilidades|cabe|compete|constituem)[^.]{0,60}\b(contratante|municipio|administracao|contratad[ao]|fornecedor|empresa)\b", t)):
            lado = "obrigacoes_do_contratante" if m.group(2) in ("contratante", "municipio", "administracao") else "obrigacoes_do_contratado"
            continue
        if lado:
            sai[lado].append(p.n)
    return {k: v for k, v in sai.items() if v}


def _palavras(texto: str) -> set[str]:
    return {p[:6] for p in re.findall(r"[a-z]{4,}", simples(texto)) if p not in ("para", "contratacao", "aquisicao", "servico", "servicos", "municipio", "municipal", "contagem", "secretaria", "prefeitura")}


_NEGA = re.compile(r"\b(?:nao|nem|sem|dispensa\w*|substitui\w*|vedad\w+|desnecessari\w+)\b[^.;:]{0,70}$")
_PROVA = r"(?:amostras?\b(?! (?:biolog|clinic|laborator|de (?:sangue|material|agua|solo)))|prova de conceito|exame de conformidade)"
PEDE_NO_TERMO = {          # o fato que faz entrar no edital a cláusula que a lei manda ele prever (as cláusulas estão em scripts/edital/roteiros.py)
    "amostra": rf"exigid[ao]s? (?:a |as |da |de )?{_PROVA}|(?:entreg|apresent|envi|submet)\w+ (?:a |as |uma |sua |de |da |a uma )?{_PROVA}|prova de conceito",
    "vistoria": r"(?:licitante|proponente|interessad\w+)[^.]{0,90}vistoria|vistoria[^.]{0,90}(?:licitante|proponente|interessad)|vistoria previa|visita tecnica",
    "remuneracao_variavel": r"remuneracao variavel|instrumento de medicao de resultados?|\bimr\b",
    "pagamento_antecipado": r"pagamento antecipado|antecipacao (?:de|do|parcial do) pagamento",
    "matriz": r"matriz de (?:alocacao de |alocacao dos )?riscos?",
    "planilha": r"(?:proposta|licitante|proponente)[^.]{0,120}planilhas? de (?:custos?|composicao|formacao)|planilhas? de (?:custos?|composicao|formacao)[^.]{0,120}(?:proposta|licitante|proponente|encargos sociais)",
    "engenharia": r"servicos? (?:comum |comuns )?de engenharia"}


def pede(ps: Sequence[Paragrafo], padrao: str) -> bool:
    """O termo pede aquilo em algum parágrafo. "Não será exigida amostra" não é pedir."""
    return any(not _NEGA.search(t[:m.start()]) for t in (simples(p.texto) for p in ps if not quebras.titulo(p.texto)) for m in re.finditer(padrao, t))


def pelo_programa(partes: Sequence[Mapping[str, Any]], compra: Mapping[str, Any]) -> Leitura:
    ps = paragrafos(partes)
    l = Leitura(ps)
    for bloco, chaves in DAS_SECOES.items():
        achados = [p.n for p in ps if p.chave in chaves]
        if achados:
            l.blocos[bloco] = achados
        l.quadros[bloco] = [q for p in partes if p["chave"] in chaves for q in p.get("quadros") or []]
    for k, v in _obrigacoes(ps).items():
        l.blocos.setdefault(k, v)
    if multas := ficha_do_termo.multas(ps):
        l.blocos["multas"] = multas
    if da_proposta := ficha_do_termo.documentos_da_proposta(ps, _com_a_lista):
        l.blocos["documentos_da_proposta"] = da_proposta
    if "qualificacao_tecnica" not in l.blocos and (q := _marcados(ps, r"atestado|qualificacao tecnica|licenca sanitaria|alvara|autorizacao de funcionamento|registro (?:do produto|na anvisa|no conselho|no crea|no mapa)",
                                                                  ("selecao_do_fornecedor", "documentos_de_habilitacao", "requisitos"))):
        l.blocos["qualificacao_tecnica"] = _com_a_lista(ps, q)
    if (resposta := ficha_do_termo.subcontratacao(ps)) is not None:
        l.blocos["subcontratacao"] = resposta[1]
    if "garantia" not in l.blocos and (q := _marcados(ps, r"garantia (?:da|de|do) (?:contratacao|contrato|execucao)|garantia contratual|arts?\.? 96", fora=r"garantia (?:do produto|dos produtos|do objeto)")):
        l.blocos["garantia"] = _com_a_lista(ps, q[:6])
    tudo = simples(" ".join(p.texto for p in ps))
    for nome, padrao, grupo in (("vigencia", _VIGENCIA, 1), ("prazo_de_entrega", _ENTREGA, 1)):
        for p in ps:
            t = p.texto
            if nome == "vigencia" and "ata de registro" in simples(t) and "contrato" not in simples(t):
                continue
            if nome == "prazo_de_entrega" and p.chave not in DAS_SECOES["execucao"]:
                continue
            # "das 8 às 16 horas" é o horário, e não um prazo
            if m := next((m for m in padrao.finditer(t) if not re.search(r"(?i)(?:\bdas|[àa]s)\s+$", t[:m.start(grupo)])), None):
                l.valores[nome] = (re.sub(r"\s+", " ", m.group(grupo)).strip(), p.n)
                break
    if m := next((m for p in ps if (m := _CRITERIO.search(p.texto))), None):
        n = next(p.n for p in ps if _CRITERIO.search(p.texto))
        l.valores["criterio"] = (re.sub(r"\s+", " ", m.group(0)), n)
    da_compra = _palavras(" ".join([str(compra.get("titulo") or ""), *(str(i.get("texto") or i.get("descricao") or "") for i in compra.get("itens") or [])]))
    for p in ps:
        if p.chave == "objeto" and (m := _OBJETO.search(p.texto)) and (not da_compra or _palavras(m.group(1)).intersection(da_compra)):       # a frase que não fala da compra não é o objeto dela
            l.valores["objeto"] = (re.sub(r"\s+", " ", m.group(1)).strip(" ."), p.n)
            break
    if "objeto" not in l.valores and (p := next((p for p in ps[:12] if p.chave == "objeto" and _ABRE_O_OBJETO.match(p.texto)), None)):
        frase = re.split(r"(?<=[a-zà-ÿ)”\"])\s*[.;](?=\s+[A-ZÀ-Ý]|\s*$)", p.texto)[0]           # o termo da prefeitura escreve o objeto direto: "Registro de Preços para futura e eventual aquisição de ..."
        l.valores["objeto"] = (re.sub(r"\s+", " ", frase).strip(" .;"), p.n)
    for p in ps:
        if "dotac" in simples(p.texto) and (lida := next(iter(codigo_da_dotacao.codigos(p.texto)), "") or (m.group(0) if (m := _DOTACAO.search(p.texto)) else "")):
            l.valores["dotacao"] = (lida, p.n)
            break
    inicio = simples(" ".join([str(compra.get("titulo") or ""), *(p.texto for p in ps if p.chave == "objeto"), *(p.titulo for p in ps[:1])]))
    consorcio = [p for p in ps if "consorcio" in simples(p.texto)]
    vedado = [p for p in consorcio if re.search(r"vedad|nao (?:sera |se )?(?:admit|permit|aceit)|nao poder", simples(p.texto))]
    l.fatos = {"rp": bool(re.search(r"registro de precos? para|sistema de registro de precos|ata de registro de precos", inicio)),
               "dedicacao": bool(re.search(r"(?<!sem )(?<!nao ha )dedicacao exclusiva de mao de obra", tudo)) and not re.search(r"(?:sem|nao (?:ha|havera|exige|envolve|se trata)[^.]{0,40}) dedicacao exclusiva", tudo),
               "continuado": bool(re.search(r"(?:natureza|servicos?|fornecimento|carater) (?:continu|de forma continua)", tudo)) and not re.search(r"nao (?:e|possui|tem|se trata)[^.]{0,40}continu", tudo),
               "consorcio": not vedado,
               "tr_habilitacao": bool(re.search(r"manter[^.]{0,140}(?:condicoes de )?(?:habilitacao|qualificacao)", tudo)), "tr_reserva": bool(re.search(r"reserva[s]? de cargos", tudo)),
               "garantia_exigida": any("%" in x and re.search(r"garantia", x) and re.search(r"art\.? ?96|modalidades? de garantia", x) and re.search(r"\bdevera (?:apresentar|prestar)|sera exigida", x) for x in (simples(p.texto) for p in ps))
               or bool(re.search(r"(?<!nao )(?:sera|e) exigida (?:a )?(?:prestacao de )?garantia(?= (?:da contratacao|contratual|de execucao|do contrato|a execucao))|prestara garantia(?! (?:d[eo] |minima|tecnica))|garantia (?:da contratacao|contratual|de execucao)[^.]{0,120}\d+\s*%", tudo))
               and not re.search(r"nao (?:sera|havera|ha|se)[^.]{0,30}(?:exig|exigencia)[^.]{0,30}garantia (?:da|de|contratual)|nao havera exigencia (?:da|de) garantia", tudo),
               "tr_recebimento": bool(re.search(r"recebimento (?:provisorio|definitivo)|recebid[oa]s? (?:provisoria|definitiva)", tudo)),
               "tr_atraso": bool(re.search(r"atraso[^.]{0,160}(?:atualiza|corrigid|corre[cç]ao)", tudo)), **{fato: pede(ps, padrao) for fato, padrao in PEDE_NO_TERMO.items()}}
    l.fatos["manutencao"] = bool(re.search(r"manutencao|assistencia tecnica", simples(" ".join([str(compra.get("titulo") or ""), l.valores.get("objeto", ("",))[0]]))))
    if p := next((p for p in ps if re.search(r"capacidade instalada|plano de atendimento|requisitos (?:necessarios )?(?:a|de|para a) operacao", simples(p.texto))), None):
        l.valores["capacidade_instalada"] = (p.texto.rstrip(" .;"), p.n)
    return l


INSTRUCOES = """Você lê um termo de referência aprovado do Município de Contagem e aponta onde está cada coisa. Você nunca escreve texto seu.
O termo vem em parágrafos numerados. Responda só com um JSON:
{"blocos": {"nome": [[primeiro, ultimo], ...]}, "valores": {"nome": {"p": numero, "trecho": "palavras copiadas do parágrafo"}}}
Em "blocos", dê os intervalos dos parágrafos que tratam daquele assunto. Em "valores", copie do parágrafo só as palavras do valor, sem mudar nenhuma letra.
O que o termo não diz fica de fora do JSON."""


def pedido(l: Leitura, faltam: Sequence[str]) -> str:
    nomes = {**{b: BLOCOS[b] for b in faltam if b in BLOCOS}, **{v: VALORES[v] for v in faltam if v in VALORES}}
    lista = "\n".join(f'- {"bloco" if k in BLOCOS else "valor"} "{k}": {v}' for k, v in nomes.items())
    return "TERMO\n" + "\n".join(f"{p.n}: [{p.titulo[:40]}] {p.texto[:700]}" for p in l.paragrafos) + "\n\nACHE\n" + lista


def completar(l: Leitura, resposta: str, faltam: Sequence[str]) -> Leitura:
    """Põe na leitura o que o modelo apontou, depois de conferir que o parágrafo existe e que o trecho está nele."""
    m = re.search(r"\{.*\}", resposta, re.DOTALL)
    try:
        lido = json.loads(m.group(0)) if m else {}
    except ValueError:
        lido = {}
    por = {p.n: p for p in l.paragrafos}
    for nome, intervalos in (lido.get("blocos") or {}).items():
        if nome in faltam and nome in BLOCOS and isinstance(intervalos, list):
            ns = sorted({n for i in intervalos if isinstance(i, list) and len(i) == 2 and all(isinstance(x, int) for x in i) for n in range(i[0], i[1] + 1) if n in por})
            if ns:
                l.blocos[nome] = ns
                l.pelo_modelo.append(nome)
    for nome, v in (lido.get("valores") or {}).items():
        if nome in faltam and nome in VALORES and isinstance(v, dict) and v.get("p") in por:
            trecho = re.sub(r"\s+", " ", str(v.get("trecho") or "")).strip(" .")
            if nome in ("vigencia", "prazo_de_entrega"):              # o campo entra depois de "será de", e só cabe a duração
                trecho = m.group(1) if (m := re.search(rf"(?i){_N}", trecho)) else ""
            if trecho and simples(trecho) in simples(por[v["p"]].texto):
                l.valores[nome] = (trecho, v["p"])
                l.pelo_modelo.append(nome)
    return l


def ler(partes: Sequence[Mapping[str, Any]], compra: Mapping[str, Any], perguntar: Callable[[str, str, str], str] | None) -> Leitura:
    l = pelo_programa(partes, compra)
    faltam = l.faltam()
    if faltam and perguntar and l.paragrafos:
        completar(l, perguntar(pedido(l, faltam), "edital_le", INSTRUCOES), faltam)
    return l


def linhas_do_bloco(l: Leitura, bloco: str, base: int) -> list[tuple[str, str]]:
    """O bloco pronto para entrar no edital: o nível mais alto dele vira `base`, e a citação de item do termo diz que é do termo."""
    ns = set(l.blocos.get(bloco) or [])
    ps = [p for p in l.paragrafos if p.n in ns]
    if not ps:
        return []
    menor = min((p.nivel for p in ps if p.nivel != 9), default=1)
    sai: list[tuple[str, str]] = []
    lista = ultimo = False                                    # dentro da lista que uma frase terminada em dois pontos abriu, e se o próximo é o último item dela
    for p in ps:
        t = re.sub(r"(?i)\bnest[ea] (termo de refer[eê]ncia|termo|instrumento)\b", "no Termo de Referência", p.texto)
        t = re.sub(r"(?i)\bdest[ea] (termo de refer[eê]ncia|termo|instrumento)\b", "do Termo de Referência", t)
        t = re.sub(r"\.\s*;", ";", t)
        if p is ps[0] and len(ps) > 1 and re.sub(r"^(?:d[aeo]s?) ", "", simples(t)).strip(" .:") in (bloco.replace("_", " "), "garantia da contratacao", "sancoes administrativas"):
            continue                                          # o título do assunto já é o da seção onde o bloco entra
        if p.com_numero or any(x.com_numero for x in ps):
            t = _REF.sub(r"\1 do Termo de Referência", t)
        na_lista = lista and re.search(r"[;,](?:\s*(?:e|ou),?)?$", t) is not None
        if p.nivel == 9 or na_lista or (ultimo and len(t) < 160):
            sai.append(("a", t))
            lista, ultimo = p.nivel == 9 or na_lista, na_lista and re.search(r"(?:e|ou),?$", t) is not None
            continue
        lista, ultimo = t.endswith(":"), False
        if _TITULO.match(t) and not t.endswith(".") and not quebras.corta(t.rstrip(": ")) and not (t.endswith(":") and _ABRE.search(simples(t))):       # "A contratada se obriga a:" abre a lista, e não é título
            sai.append((".", t.rstrip(":")))
        else:
            sai.append((str(min(4, base + p.nivel - menor)), t[:1].upper() + t[1:]))
    if sai and (m := re.search(r"\s*[;,](?:\s*(?:e|ou),?)?$", sai[-1][1])):       # o último item da lista fecha com ponto, porque o que vem depois dele é outra cláusula
        sai[-1] = (sai[-1][0], sai[-1][1][:m.start()] + ".")
    return sai
