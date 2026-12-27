"""A ficha da compra guardada no banco, com a origem de cada dado: o que o estudo decidiu, e que o termo, o edital e a minuta leem (27/12/2026).

Para que serve: o prazo, quem recebe, o pagamento, a garantia, a amostra, a multa, as medidas e a cota de microempresa são decididos uma vez só, e os quatro documentos dizem o mesmo.
Entrada: a ficha que contato/redator_ficha.py monta ({"regras", "decide"}), o texto antes e depois de cada correção da pessoa, e as partes de um documento já escrito.
O que acontece:
1- o redator guarda a ficha assim que a decide (guardar). A rodada que morre no meio continua com a mesma, e nada é decidido duas vezes;
2- a pessoa corrige uma frase: `correcao` compara o texto de antes com o de depois e acha o dado que mudou. Cada valor tem dono: o assunto dito mais perto dele na frase, ou o título da
   parte. O dado novo entra na ficha com a origem "corrigido por uma pessoa", e o de antes fica na lista do que mudou;
3- quem escreve depois recebe a ficha de agora, o pedido com os valores dela (na_compra) e o texto dos outros documentos com o valor velho trocado (levar);
4- o documento que ainda não foi enviado acompanha a correção: `trocar` põe o valor novo nas outras partes dele e diz onde, e a pessoa desfaz com um clique. O enviado e o aprovado não
   mudam. `diferencas` diz o que cada um ainda conta do jeito antigo, e a página mostra isso à pessoa.
Saída: uma linha nova em ficha_da_compra a cada mudança (migração 0059), e vale a mais nova. O pedido que a secretaria muda depois também muda a ficha (do_dia).
Quem usa: contato/documentos_do_processo.py, contato/lambdas/redator.py e contato/edital.py. Como se prova: tests/test_ficha_guardada.py e tests/test_percurso_dos_quatro_documentos.py.
"""
from __future__ import annotations

import copy
import difflib
import re
import unicodedata
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from contato import ficha_do_termo, leitura_do_termo, regras_do_edital
from contato.etapas_da_compra import NOMES_DOS_DADOS as NOMES
from contato.redator_conferencia import _COM_UNIDADE, FALTA, simples
from contato.redator_ficha import CORRIGIDO, PEDIDO_DELA, PRAZOS
from contato.redator_trechos import raizes

REQUISITO = "requisito:"          # a medida de um requisito tem o nome que o estudo deu a ela
_TEMPO = re.compile(r"(?<![àa]s )(?<!\d)(\d{1,3})\s*(?:\([^)]{2,60}\)\s*)?(dias?(?:\s+(?:[uú]teis|corridos))?|horas?|meses|m[eê]s|anos?)\b", re.IGNORECASE)
_POR_CENTO = re.compile(r"(\d{1,3}(?:,\d+)?)\s*(?:\([^)]{2,60}\)\s*)?(%)")
_HORARIO = re.compile(r"\b(das \d{1,2}(?::\d{2}|h\d{0,2})?\s*(?:horas?)?\s*[àa]s \d{1,2}(?::\d{2}|h\d{0,2})?(?:\s*horas?)?)()(?!\w)", re.IGNORECASE)
_INDICE = re.compile(r"\b(IPCA(?:-E)?|INPC|IGP-?M|INCC(?:-DI)?|SINAPI|ICTI|IST)()\b")
# De que assunto é o prazo: a palavra mais perto, antes dele. Depois vêm os assuntos que não são da ficha, e que também tomam para si o prazo que está perto deles.
_DO_TEMPO = {"definitivo": r"definitiv\w+", "provisorio": r"provisori\w+", "troca": r"\b(?:substitu\w+|tro(?:ca|que)\w*|repos\w+|refa[cz]\w*|refeit\w+|recusad\w+|rejeitad\w+|correcao do servico)",
             "pagamento": r"\bpag(?:a|o|ar|amentos?|ara|as|os)\b", "vigencia": r"\bvigencia|\bvigora\w*", "garantia": r"\bgarantia", "amostra": r"\bamostras?\b",
             "prazo": r"\b(?:entreg\w+|forneciment\w+|execuc\w+|executad\w+|prestad\w+|inicio)\b",
             "outro": r"\b(?:defesa|recurs\w+|impugna\w+|esclareciment\w+|propost\w+|comunic\w+|avis[ao]\w*|atras\w+|liquidac\w+|reajust\w+|repactua\w+|extinc\w+|extint\w+|rescis\w+|validade|fabrica\w+|assinar|"
                      r"convoca\w+|habilita\w+|publica\w+|certid\w+|sanc\w+|imped\w+|suspen\w+|mora|design\w+|pesquisa|prorroga\w+|contratual|estoque|consumo|respond\w+|resposta)\b"}
_DA_MULTA = {"multa_atraso": r"\batras\w+|\bmora\b|\bpor dia\b", "multa_fora_da_especificacao": r"\bespecifica\w+|\bdefeit\w+|\bdesacordo", "multa_outra_obrigacao": r"\boutras? obriga\w+|\bdemais obriga\w+|\bobriga\w+",
             "multa_extincao": r"\bextin\w+|\brescis\w+|\binexecucao total", "outro": r"\bcota\w*|\bacrescim\w+|\bsupress\w+|\bdesconto\w*|\bempate\b|\btolerancia\b"}
_DO_HORARIO = {"horario": r"."}
_DO_INDICE = {"reajuste": r"\breajust\w+", "outro": r"\batras\w+|\bcorrig\w+|\bcorrecao"}
# "depois do recebimento definitivo" diz a partir de quando se conta, e não de que assunto é o prazo
_MARCO = re.compile(r"\b(?:apos|depois|a partir|contad[oa]s?(?: a partir)?|antes)\s+(?:d[aeo]s?\s+|[ao]s?\s+)?(?:\w+\s+){0,3}?(?:definitiv\w+|provisori\w+|entreg\w+|pagamento|vigencia|execucao|fornecimento|amostra|recusa\w*)")
_CONTA_DE = re.compile(r"\A(\s*,?\s*(?:contad[oa]s?\s+(?:a\s+partir\s+)?|a\s+partir\s+|ap[oó]s\s+|depois\s+))((?:d[aeo]s?|[ao]s?)\s+[^.;,\[]{3,90})", re.IGNORECASE)
_QUEM = re.compile(r"(?:pel[oa]s?|por)\s+((?:um[a]?\s+)?(?:gestor|fiscal|comiss|almoxari|servidor|chefe|diretor|respons|coordena|equipe)[^,.;]{0,60}?)(?=,|\.|;|$|\s+(?:em|no|na|depois|ap[oó]s|com|mediante|e)\s)", re.IGNORECASE)
_SEM_AMOSTRA = re.compile(r"\b(?:nao|dispens\w+|sem|nenhuma|desnecessari\w+)\b[^.;]{0,60}\bamostras?\b|\bamostras?\b[^.;]{0,60}\b(?:nao|dispensad\w+|desnecessari\w+)\b")
_COM_AMOSTRA = re.compile(r"\b(?:exig\w+|apresent\w+|entreg\w+|envi\w+|solicit\w+|pede\w*|deve\w*)\b[^.;]{0,80}\bamostras?\b|\bamostras?\b[^.;]{0,80}\b(?:exigid\w+|apresentad\w+|entreg\w+|enviad\w+|obrigatori\w+|avaliad\w+|aprova\w+)")
_PRAZO_CLARO = re.compile(r"(?:prazo (?:de|da|do|para a?|maximo de|maximo para a?)\s*(?:entrega|execucao|fornecimento)|entreg\w+[^.;]{0,60}?(?:em ate|no prazo|prazo de))")
_DO_CAMPO = {"prazo": r"\bprazo\b[^\]]*(?:entrega|execucao)", "local": r"\bendereco\b|\blocal d", "dotacao": r"\bdotacao", "plano": r"\bplano\b"}
_TEXTO_DO_CAMPO = {"prazo": "Prazo da entrega: {}.", "local": "Local: {}.", "dotacao": "Dotação orçamentária: {}.", "plano": "Linha do plano anual: {}."}


@dataclass(frozen=True)
class Dito:
    """Um valor que uma frase diz: de que assunto ele é, o que ele vale e onde está escrito."""
    chaves: tuple[str, ...]          # os assuntos possíveis, do mais perto para o mais longe
    norma: tuple[str, str]           # ("10", "dias uteis"), para comparar
    bruto: str
    inicio: int
    fim: int


def _chao(texto: str) -> str:
    """Sem acento e em minúscula, com o mesmo comprimento: a posição de uma palavra é a mesma nos dois textos."""
    return "".join(unicodedata.normalize("NFKD", c)[:1].lower()[:1] or c for c in texto)


def frases(texto: str) -> list[str]:
    return [f for f in re.split(r"(?<=[.;])\s+(?=[A-ZÀ-Ý0-9\[])|\n+", texto or "") if f.strip()]


def _norma(numero: str, unidade: str) -> tuple[str, str]:
    u = " ".join(_chao(unidade).split())
    n = numero.replace(".", "").replace(",", ".")
    n = n.rstrip("0").rstrip(".") if "." in n else n.lstrip("0") or "0"
    if u.startswith("ano"):
        return str(int(n) * 12), "meses"
    return n, "meses" if u in ("mes", "meses") else re.sub(r"\b(dia|hora)\b", r"\1s", u)


def _igual(a: tuple[str, str], b: tuple[str, str]) -> bool:
    """O mesmo valor. "10 dias" e "10 dias úteis" não se contradizem: quem corrige escreve dos dois jeitos."""
    return a[0].upper() == b[0].upper() and (a[1] == b[1] or {a[1], b[1]} in ({"dias", "dias uteis"}, {"dias", "dias corridos"}))


def _donos(chao: str, titulo: str, inicio: int, fim: int, de: Mapping[str, str]) -> tuple[str, ...]:
    """Os assuntos da frase, do mais perto do valor para o mais longe: primeiro os que vêm antes dele, depois os de depois, e por último o título da parte."""
    limpo = _MARCO.sub(lambda m: " " * len(m.group(0)), chao)
    antes = [(m.end(), k) for k, padrao in de.items() for m in re.finditer(padrao, limpo[:inicio])]
    depois = [(m.start(), k) for k, padrao in de.items() for m in re.finditer(padrao, limpo[fim:])]
    no_titulo = [k for k, padrao in de.items() if k != "outro" and re.search(padrao, _chao(titulo))]
    return tuple(dict.fromkeys([*(k for _, k in sorted(antes, reverse=True)), *(k for _, k in sorted(depois)), *no_titulo]))


def ditos(frase: str, titulo: str = "") -> list[Dito]:
    """Os prazos, os percentuais e o índice de uma frase, cada um com o assunto dele."""
    saem, chao = [], _chao(frase)
    for padrao, de in ((_TEMPO, _DO_TEMPO), (_POR_CENTO, _DA_MULTA), (_INDICE, _DO_INDICE), (_HORARIO, _DO_HORARIO)):
        for m in padrao.finditer(frase):
            saem.append(Dito(_donos(chao, titulo, m.start(), m.end(), de), _norma(m.group(1), m.group(2)) if m.group(2) else (m.group(1).upper(), ""), m.group(0), m.start(), m.end()))
    return saem


def _dono(d: Dito, valores: Mapping[str, Sequence[tuple[str, str]]]) -> str | None:
    """O dado da ficha de que este valor fala, entre os que têm (ou já tiveram) esse valor. O assunto que não é da ficha para a procura quando é o mais perto."""
    for k in d.chaves:
        if k == "outro":
            return None
        if any(_igual(d.norma, v) for v in valores.get(k, ())):
            return k
    return None


# --- os dados da ficha, um por um ---------------------------------------------------------------------------------------------------------------------

def _amostra(ficha: Mapping[str, Any]) -> dict[str, Any]:
    return dict((ficha.get("decide") or {}).get("amostra") or {})


def valores(ficha: Mapping[str, Any]) -> dict[str, str]:
    """{chave: o valor de agora, como a tela mostra}. Só entra o dado que a ficha tem."""
    saem, regras, decide = {}, ficha.get("regras") or {}, ficha.get("decide") or {}
    for k, r in regras.items():
        t = r.get("texto") or ""
        if k == "amostra" or k not in NOMES or (k == "prazo" and "ainda não informou" in t):
            continue
        if k == "provisorio":
            saem[k] = _quem(t) or t
        elif k == "prazo":
            saem[k] = re.sub(r"^Prazo d[ao] \w+:\s*", "", t).rstrip(".")
        elif k in ("local", "dotacao", "plano"):
            saem[k] = t.partition(": ")[2].rstrip(".")
        elif k == "definitivo":
            saem[k] = f"{r.get('valor') or ''}, {_quem(t)}".strip(", ")
        elif k == "participacao":
            saem[k] = {"exclusivo": "só microempresa e empresa de pequeno porte", "ampla": "todas as empresas"}.get(r.get("valor") or "", f"cota de {float(r.get('parte') or 0.25) * 100:g}% para microempresa".replace(".", ","))
        else:
            saem[k] = r.get("valor") or t.rstrip(".")
    if (g := decide.get("garantia")) and g.get("medida"):
        saem["garantia"] = g["medida"]
    if "amostra" in decide:
        saem["amostra"] = "exigida" if _amostra(ficha).get("exige") else "não é exigida"
    for r in decide.get("requisitos") or []:
        saem[REQUISITO + r["exigencia"]] = r["medida"]
    return saem


def nome(chave: str) -> str:
    return chave.removeprefix(REQUISITO) if chave.startswith(REQUISITO) else NOMES.get(chave, chave)


def _normas(valor: str) -> list[tuple[str, str]]:
    return [d.norma for d in ditos(valor)]


def _quem(texto: str) -> str:
    m = _QUEM.search(texto)
    return " ".join(m.group(1).split()) if m else ""


def _por(ficha: dict[str, Any], chave: str, texto: str, valor: str, origem: str) -> None:
    ficha["regras"][chave] = {**ficha["regras"].get(chave, {}), "texto": texto, "origem": origem, **({"valor": valor, "o_que": ficha["regras"].get(chave, {}).get("o_que") or nome(chave).lower()} if valor else {})}


def _trocar_valor(texto: str, velho: tuple[str, str], novo: str) -> str:
    for d in ditos(texto):
        if _igual(d.norma, velho):
            return texto[:d.inicio] + novo + texto[d.fim:]
    return texto


# --- a correção da pessoa -----------------------------------------------------------------------------------------------------------------------------

def _pares(antes: str, depois: str) -> tuple[list[tuple[str, str]], list[str]]:
    """(as frases que mudaram, cada uma com a de antes, as frases que são novas de todo)."""
    a, b = frases(antes), frases(depois)
    sa, sb = [simples(f) for f in a], [simples(f) for f in b]
    saiu, entrou = [f for f, s in zip(a, sa) if s not in sb], [f for f, s in zip(b, sb) if s not in sa]
    pares, novas = [], []
    for f in entrou:
        perto = max(saiu, key=lambda v: difflib.SequenceMatcher(None, simples(v), simples(f), autojunk=False).ratio(), default=None)
        if perto is not None and difflib.SequenceMatcher(None, simples(perto), simples(f), autojunk=False).ratio() >= 0.45:
            pares.append((perto, f))
            saiu.remove(perto)
        else:
            novas.append(f)
    return pares, novas


def _trocas(velha: str, nova: str, titulo: str) -> Iterator[tuple[Dito, Dito]]:
    """O valor de antes e o que ficou no lugar dele, na mesma frase."""
    de, para = ditos(velha, titulo), ditos(nova, titulo)
    if len(de) == len(para):
        yield from zip(de, para)
        return
    fica = [d for d in de if any(_igual(d.norma, p.norma) for p in para)]
    for p in (p for p in para if not any(_igual(p.norma, d.norma) for d in de)):
        if d := next((d for d in de if d not in fica and set(d.chaves[:1]) & set(p.chaves[:1])), None):
            fica.append(d)
            yield d, p


def _campos_preenchidos(velha: str, nova: str) -> Iterator[tuple[str, str]]:
    """(o que o campo pedia, o que a pessoa escreveu no lugar)."""
    campos = FALTA.findall(velha)
    if not campos:
        return
    m = re.fullmatch("(.+?)".join(re.escape(p) for p in FALTA.split(velha)), nova, re.DOTALL)
    for campo, dito in zip(campos, m.groups() if m else ()):
        if dito.strip() and not FALTA.search(dito):
            yield campo, " ".join(dito.split()).strip(" .")


def _marco(frase: str, d: Dito) -> tuple[str, str]:
    m = _CONTA_DE.match(frase[d.fim:])
    return (" ".join(m.group(1).split()), " ".join(m.group(2).split())) if m else ("", "")


def _pede_amostra(texto: str) -> bool | None:
    s = [simples(f) for f in frases(texto) if "amostra" in simples(f)]
    if any(_SEM_AMOSTRA.search(f) for f in s):
        return False
    return True if any(_COM_AMOSTRA.search(f) for f in s) else None


def _medida(ficha: dict[str, Any], velha: str, nova: str, origem: str, usados: set[str]) -> set[str]:
    """A medida de um requisito que a pessoa trocou na frase: o número com a unidade, ou a palavra. `usados` são os números que já eram de outro dado da ficha."""
    requisitos, mudou = (ficha.get("decide") or {}).get("requisitos") or [], set()
    a, b = re.findall(r"\d[\d.]*(?:,\d+)?|\w+|[^\w\s]", velha), re.findall(r"\d[\d.]*(?:,\d+)?|\w+|[^\w\s]", nova)
    for acao, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if acao != "replace" or i2 - i1 > 8 or j2 - j1 > 12:
            continue
        saiu, entrou, segue = " ".join(a[i1:i2]), " ".join(b[j1:j2]), a[i2:i2 + 1]
        if (len(saiu) < 4 and not saiu[:1].isdigit()) or a[i1] in usados:
            continue
        # "corridos" que virou "úteis" é do prazo que está escrito ali: a medida tem de trazer o mesmo número
        do_prazo = next((x for x in reversed(a[:i1]) if x[:1].isdigit()), "") if _chao(a[i1]) in ("corridos", "uteis", "dias", "dia", "horas", "meses", "mes", "anos") else ""
        # o número só vale com a palavra que vem depois dele: 10 kg não é 10 dias
        procura = re.compile(r"(?<![\w,.])" + r"\s*".join(re.escape(x) for x in a[i1:i2]) + (r"(?=\s*(?:\([^)]*\)\s*)?" + re.escape(segue[0]) + ")" if segue and saiu[-1:].isdigit() else r"(?![\w])"), re.IGNORECASE)
        da_frase = raizes(" ".join([velha, nova]))
        com = sorted(((len(da_frase & raizes(f"{r['exigencia']} {r['medida']}")), -n, r) for n, r in enumerate(requisitos)
                      if procura.search(r["medida"]) and (not do_prazo or do_prazo in re.findall(r"\d[\d.,]*", r["medida"]))), key=lambda x: x[:2], reverse=True)
        if com and com[0][0] >= 1:
            r = com[0][2]
            r["medida"], r["origem"] = procura.sub(lambda _: re.sub(r"\s+([,.;%)])", r"\1", entrou), r["medida"], count=1), origem
            mudou.add(REQUISITO + r["exigencia"])
    return mudou


def correcao(ficha: Mapping[str, Any], parte: Mapping[str, Any], depois: str, onde: str, ja_teve: Mapping[str, Sequence[str]] | None = None) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """(a ficha com o que a pessoa corrigiu nesta parte, o que mudou nela). `parte` é a de antes ({chave, titulo, texto}), `onde` o nome do documento e `ja_teve` os valores que cada dado
    já teve. Correção que não toca em dado da ficha devolve a mesma ficha e a lista vazia."""
    nova, antes, titulo = copy.deepcopy(dict(ficha)), parte.get("texto") or "", str(parte.get("titulo") or "")
    regras, decide, origem = nova.setdefault("regras", {}), nova.setdefault("decide", {}), f"{CORRIGIDO} no {onde}"
    eram = valores(ficha)
    tem = {k: [*_normas(v), *(n for x in (ja_teve or {}).get(k, ()) for n in _normas(x))] for k, v in eram.items() if not k.startswith(REQUISITO)}
    tem |= {k: [*_normas(r["texto"]), *tem.get(k, [])] for k, r in regras.items() if k.startswith("multa_")}
    if regras.get("amostra") and _amostra(ficha).get("exige"):
        tem["amostra"] = _normas(regras["amostra"]["texto"])
    pares, novas = _pares(antes, depois)

    def gravar(chave: str, d: Dito, frase: str, velho: tuple[str, str] | None) -> None:
        marco = _marco(frase, d)
        if chave == "garantia":
            decide["garantia"] = {"medida": d.bruto, "origem": origem}
            for r in decide.get("requisitos") or []:
                if "garantia" in simples(r["exigencia"]):
                    r["medida"], r["origem"] = _trocar_valor(r["medida"], velho or ("", ""), d.bruto), origem
            return
        texto = (regras.get(chave) or {}).get("texto") or ""
        if chave == "prazo" and "ainda não informou" in texto or not texto:
            texto, velho = _TEXTO_DO_CAMPO["prazo"].format(d.bruto), d.norma
        atual = next((x for x in ditos(texto) if velho and _igual(x.norma, velho)), None) or next(iter(ditos(texto)), None)
        if atual is None:
            return
        resto = texto[atual.fim:]
        if marco[1] and (m := _CONTA_DE.match(resto)) and simples(marco[1]) != simples(m.group(2)):
            resto = f"{',' if marco[0].startswith(',') else ''} {marco[0].lstrip(', ')} {marco[1]}" + resto[m.end():]
        texto = texto[:atual.inicio] + d.bruto + resto
        for r in decide.get("requisitos") or []:                 # o mesmo dado também mora na medida de um requisito ("entrega em até 15 dias corridos")
            if velho and any(_igual(x.norma, velho) and x.chaves[:1] == (chave,) for x in ditos(r["medida"], r["exigencia"])):
                r["medida"], r["origem"] = _trocar_valor(r["medida"], velho, d.bruto), origem
        principal = chave.startswith("multa_") and next((x for x in ditos(texto) if x.norma[1] == "%"), None)          # o valor da multa é o primeiro percentual dela, e o teto vem depois
        _por(nova, chave, texto, principal.bruto if principal else d.bruto, origem)
        irma = {"vigencia": "prazo", "prazo": "vigencia"}.get(chave)          # no serviço, o prazo da execução é a própria vigência
        if irma and velho and "durante a vigência" in (regras.get("prazo") or {}).get("texto", "") and irma in regras:
            _por(nova, irma, _trocar_valor(regras[irma]["texto"], velho, d.bruto), d.bruto, origem)

    for velha, f in pares:
        usados: set[str] = set()
        for era, d in _trocas(velha, f, titulo):
            chave = _dono(era, tem)
            if chave and (not _igual(era.norma, d.norma) or (_marco(velha, era)[1] and _marco(f, d)[1] and simples(_marco(velha, era)[1]) != simples(_marco(f, d)[1])
                                                            and _CONTA_DE.search(" " + (regras.get(chave) or {}).get("texto", "").partition(era.bruto)[2]))):
                gravar(chave, d, f, era.norma)
                usados |= {era.norma[0], *re.findall(r"\w+", era.bruto)}
        for campo, dito in _campos_preenchidos(velha, f):
            if chave := next((k for k, padrao in _DO_CAMPO.items() if re.search(padrao, simples(campo))), None):
                _por(nova, chave, _TEXTO_DO_CAMPO[chave].format(dito), "", origem)
        for chave in ("provisorio", "definitivo"):
            if chave in regras and re.search(_DO_TEMPO[chave], _chao(f)) and _quem(velha) and _quem(f) and simples(_quem(velha)) != simples(_quem(f)) and simples(_quem(velha))[:6] == simples(_quem(regras[chave]["texto"]))[:6]:
                _por(nova, chave, regras[chave]["texto"].replace(_quem(regras[chave]["texto"]), _quem(f), 1), regras[chave].get("valor") or "", origem)
                break
        if not FALTA.search(velha):
            _medida(nova, velha, f, origem, usados)
    for f in [*novas, *(f for velha, f in pares if not ditos(velha, titulo))]:             # frase que a pessoa escreveu inteira: só vale quando diz o assunto com todas as letras
        s = simples(f)
        for d in ditos(f, titulo):
            chave = next(iter(d.chaves), None)
            claro = re.search(PRAZOS[chave], s) if chave in PRAZOS else _PRAZO_CLARO.search(s) if chave == "prazo" else None
            outra = chave == "garantia" and re.search(r"garantia (?:da|de) (?:proposta|execucao|contratacao)|contratual", s)
            if claro and not outra and not any(_igual(d.norma, v) for v in _normas(valores(nova).get(chave, ""))):
                gravar(chave, d, f, None)
    pedia, pede = _pede_amostra(antes), _pede_amostra(depois)
    if pede is not None and pede != pedia and "amostra" in decide and bool(_amostra(nova).get("exige")) != pede:
        dela = next((f for f in frases(depois) if "amostra" in simples(f)), "")
        decide["amostra"] = {**_amostra(nova), "exige": pede, "motivo": " ".join(dela.split()).rstrip("."), "origem": origem,
                             "teste": _amostra(nova).get("teste") if pede and "nao se aplica" not in simples(str(_amostra(nova).get("teste") or "")) else "a amostra cumpre as medidas do quadro de requisitos"}
    como_era, como_e = (ficha_do_termo.participacao(leitura_do_termo.paragrafos([{**parte, "texto": t}])) for t in (antes, depois))
    if como_e and (como_era is None or como_era[:2] != como_e[:2]) and "participacao" not in str(parte.get("chave")):
        _por(nova, "participacao", como_e[2].texto, como_e[0], origem)
        regras["participacao"]["parte"] = str(como_e[1])
    return nova, comparar(ficha, nova)


def comparar(antes: Mapping[str, Any], depois: Mapping[str, Any]) -> list[dict[str, str]]:
    """O que mudou de uma ficha para a outra: [{chave, nome, antes, agora}]. O marco e o texto contam, mesmo com o valor igual."""
    a, b = valores(antes), valores(depois)
    saem = [{"chave": k, "nome": nome(k), "antes": a.get(k, ""), "agora": v} for k, v in b.items() if a.get(k) != v and (k in a or not k.startswith(REQUISITO))]
    ja = {x["chave"] for x in saem}
    for k, r in (depois.get("regras") or {}).items():
        t = ((antes.get("regras") or {}).get(k) or {}).get("texto")
        if k in NOMES and k not in ja and t and simples(t) != simples(r["texto"]):
            saem.append({"chave": k, "nome": nome(k), "antes": t.partition(": ")[2] or t, "agora": r["texto"].partition(": ")[2] or r["texto"]})
    return saem


# --- quem escreve depois ------------------------------------------------------------------------------------------------------------------------------

def velhos(mudancas: Sequence[Mapping[str, Any]], ficha: Mapping[str, Any]) -> dict[str, list[str]]:
    """{chave: os valores que ela já teve e não tem mais}."""
    agora, saem = valores(ficha), {}
    for m in mudancas:
        if m.get("antes") and m["chave"] in agora and m["antes"] != agora[m["chave"]]:
            saem.setdefault(m["chave"], []).append(m["antes"])
    return saem


def _velhos_no_texto(partes: Sequence[Mapping[str, Any]], ficha: Mapping[str, Any], mudancas: Sequence[Mapping[str, Any]]) -> Iterator[tuple[int, str, str, Dito, str]]:
    """(a posição da parte, a frase, a chave, o valor velho, o valor de agora) de cada valor que o texto ainda diz do jeito antigo."""
    agora = valores(ficha)
    tem = {k: [n for v in vs for n in _normas(v)] for k, vs in velhos(mudancas, ficha).items() if not k.startswith(REQUISITO)}
    novas = {k: _normas(agora[k]) for k in tem}
    for i, p in enumerate(partes):
        for f in frases(p.get("texto") or ""):
            for d in ditos(f, str(p.get("titulo") or "")):
                k = _dono(d, {c: [*tem[c], *novas[c]] for c in tem})
                if k and not any(_igual(d.norma, n) for n in novas[k]) and (certo := next((x.bruto for x in ditos(agora[k])), None)):
                    yield i, f, k, d, certo


def _requisitos_velhos(texto: str, ficha: Mapping[str, Any], mudancas: Sequence[Mapping[str, Any]], assunto: str = "") -> Iterator[tuple[str, str, str]]:
    """(a frase, a frase com a medida de agora, a chave do requisito) de cada frase que ainda traz a medida antiga. `assunto` é o nome da linha, quando o texto é a célula de um quadro."""
    agora = valores(ficha)
    for k, vs in velhos(mudancas, ficha).items():
        if k.startswith(REQUISITO):
            for v in vs:
                de, para = _numeros(v), _numeros(agora[k])
                trocas = [(a, b) for a, b in zip(de, para) if a != b] if len(de) == len(para) else []
                for f in frases(texto):
                    if raizes(f"{assunto} {f}") & raizes(nome(k)) and any(a in _numeros(f) for a, _ in trocas):
                        nova = f
                        for a, b in trocas:
                            nova = re.sub(r"(?<![\d.,])" + re.escape(a[0]) + r"(?=\s*(?:\([^)]*\)\s*)?" + re.escape(a[1]) + ")", b[0], nova, flags=re.IGNORECASE)
                        yield f, nova, k


def _numeros(texto: str) -> list[tuple[str, str]]:
    return [(m.group(1), m.group(2)) for m in _COM_UNIDADE.finditer(texto)]


def _celulas(p: Mapping[str, Any]) -> Iterator[tuple[int, int, int, str, str]]:
    """(o quadro, a linha, a coluna, o assunto, o texto) de cada célula dos quadros da parte. O assunto é o começo da linha, com o nome da coluna."""
    for i, q in enumerate(p.get("quadros") or []):
        cabeca = list(q.get("cabeca") or [])
        for j, linha in enumerate(q.get("linhas") or []):
            for c, texto in enumerate(linha):
                if isinstance(texto, str) and texto:
                    yield i, j, c, " ".join(str(x) for x in (linha[0] if c else "", cabeca[c] if c < len(cabeca) else "") if x), texto


def _marcas(texto: str) -> set[str]:
    """Os números e as palavras de um texto. Quem não tem nenhuma marca dos valores antigos não precisa ser lido frase por frase."""
    return set(re.findall(r"\d+|[a-z]{4,}", _chao(texto)))


def _por_quem(quem: str) -> str:
    p = simples(quem).split()
    return f"{'por' if p[:1] in (['um'], ['uma']) else 'pela' if p and (p[0].startswith(('comiss', 'equipe')) or p[0].endswith('a')) else 'pelo'} {quem}"


def _de_agora(texto: str, titulo: str, ficha: Mapping[str, Any], mudancas: Sequence[Mapping[str, Any]], so: str | None = None) -> str:
    """Um texto com o valor de agora no lugar do antigo. `so` é o único dado que pode mudar."""
    agora, antigos = valores(ficha), velhos(mudancas, ficha)
    for campo in dict.fromkeys(FALTA.findall(texto)):         # o que faltava e já foi informado
        if (k := next((k for k, padrao in _DO_CAMPO.items() if re.search(padrao, simples(campo))), None)) and agora.get(k) and so in (None, k):
            texto = texto.replace(campo, agora[k])
    if _marcas(texto).isdisjoint(_marcas(" ".join(v for vs in antigos.values() for v in vs))):
        return texto
    for f, nova, _ in list(_requisitos_velhos(texto, ficha, mudancas, titulo)):
        texto = texto.replace(f, nova)
    for _, f, _, d, certo in list(_velhos_no_texto([{"titulo": titulo, "texto": texto}], ficha, mudancas)):
        texto = texto.replace(f[:d.fim], f[:d.inicio] + certo, 1) if f[:d.fim] in texto else texto
    for k in ("local", "dotacao", "plano"):
        for v in antigos.get(k, ()):
            if len(v) >= 8:                                    # valor curto demais é palavra comum
                for m in reversed(list(re.finditer(r"\s+".join(re.escape(x) for x in _chao(v).split()), _chao(texto)))):
                    texto = texto[:m.start()] + agora[k] + texto[m.end():]
    for k in ("provisorio", "definitivo"):
        for f in frases(texto) if k in antigos else ():
            if (m := _QUEM.search(f)) and re.search(_DO_TEMPO[k], _chao(f)) and any(simples(_quem("pelo " + v.split(", ")[-1])) == simples(_quem(f)) for v in antigos[k]) and simples(_quem(f)) not in simples(agora[k]):
                texto = texto.replace(f, f[:m.start()] + _por_quem(agora[k].split(", ")[-1]) + f[m.end():], 1)
    return texto


def _parte_de_agora(p: Mapping[str, Any], ficha: Mapping[str, Any], mudancas: Sequence[Mapping[str, Any]], so: str | None = None) -> dict[str, Any]:
    """A parte com o valor de agora no texto e nos quadros dela."""
    nova = {**p, "texto": _de_agora(p.get("texto") or "", str(p.get("titulo") or ""), ficha, mudancas, so)}
    for i, j, c, assunto, texto in _celulas(p):
        if (novo := _de_agora(texto, assunto, ficha, mudancas, so)) != texto:
            if nova["quadros"] is p["quadros"]:
                nova["quadros"] = copy.deepcopy(list(p["quadros"]))
            nova["quadros"][i]["linhas"][j][c] = novo
    return nova


def levar(partes: Sequence[Mapping[str, Any]], ficha: Mapping[str, Any] | None, mudancas: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """As partes de um documento já escrito com o valor de agora no lugar do antigo, para quem escreve o documento seguinte. O documento guardado não muda."""
    return [_parte_de_agora(p, ficha, mudancas) if ficha and mudancas else dict(p) for p in partes]


def trocar(partes: Sequence[Mapping[str, Any]], ficha: Mapping[str, Any], mudou: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(as partes com o que acabou de mudar, o que foi trocado: [{chave, nome, antes, agora, partes}], com o número de cada parte). Só o valor de antes desta mudança sai: a troca que a
    pessoa desfez continua desfeita quando ela corrige outro dado."""
    saem, feitas = [dict(p) for p in partes], []
    for m in mudou:
        if m["chave"] not in valores(ficha):
            continue
        novas = [_parte_de_agora(p, ficha, [m], m["chave"]) for p in saem]
        if onde := [n["ordem"] for v, n in zip(saem, novas) if ((v.get("texto") or ""), v.get("quadros")) != (n["texto"], n.get("quadros"))]:
            feitas.append({**{k: m[k] for k in ("chave", "nome", "antes", "agora")}, "partes": onde})
            saem = novas
    return saem, feitas


def diferencas(partes: Sequence[Mapping[str, Any]], ficha: Mapping[str, Any] | None, mudancas: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """O que este documento ainda diz do jeito antigo: [{chave, nome, aqui, agora, partes}], uma vez por dado, com o número de cada parte."""
    if not ficha or not mudancas:
        return []
    agora, saem = valores(ficha), {}
    eram = velhos(mudancas, ficha)

    # a célula de um quadro conta como um pedaço de texto, com o começo da linha no lugar do título
    marcas = _marcas(" ".join(v for vs in eram.values() for v in vs))
    partes = [*partes, *({"ordem": p.get("ordem"), "titulo": assunto, "texto": texto, "celula": True} for p in partes for *_, assunto, texto in _celulas(p) if not marcas.isdisjoint(_marcas(texto)))]

    def por(k: str, aqui: str, p: Mapping[str, Any]) -> None:
        d = saem.setdefault(k, {"chave": k, "nome": nome(k), "aqui": aqui, "agora": agora[k], "partes": []})
        if p.get("ordem") not in d["partes"]:
            d["partes"].append(p.get("ordem"))
    for i, _, k, d, _ in _velhos_no_texto(partes, ficha, mudancas):
        por(k, d.bruto, partes[i])
    for p in partes:
        texto = p.get("texto") or ""
        for f, _, k in _requisitos_velhos(texto, ficha, mudancas, str(p.get("titulo") or "") if p.get("celula") else ""):
            por(k, eram[k][-1], p)
        if p.get("celula"):
            continue
        if "amostra" in eram and (pede := _pede_amostra(texto)) is not None and pede != (agora["amostra"] == "exigida"):
            por("amostra", "exigida" if pede else "não é exigida", p)
        if "participacao" in eram and (q := ficha_do_termo.participacao(leitura_do_termo.paragrafos([p]))) and (dito := valores({"regras": {"participacao": {"valor": q[0], "parte": str(q[1])}}})["participacao"]) != agora["participacao"]:
            por("participacao", dito, p)
        for k in ("provisorio", "definitivo"):
            for f in frases(texto) if k in eram else ():
                if re.search(_DO_TEMPO[k], _chao(f)) and _quem(f) and any(simples(_quem("pelo " + v.split(", ")[-1])) == simples(_quem(f)) for v in eram[k]) and simples(_quem(f)) not in simples(agora[k]):
                    por(k, _quem(f), p)
        for k in ("local", "dotacao", "plano"):
            if k in eram and (v := next((v for v in eram[k] if simples(v) in simples(texto)), None)) and simples(agora[k]) not in simples(texto):
                por(k, v, p)
    return list(saem.values())


def na_compra(compra: Mapping[str, Any], ficha: Mapping[str, Any] | None) -> dict[str, Any]:
    """O pedido com o que a pessoa já corrigiu num documento: quem escreve não recebe dois valores para o mesmo dado."""
    saem, regras = dict(compra), (ficha or {}).get("regras") or {}
    ditos_por_ela = {k: valores({"regras": {k: r}}).get(k) for k, r in regras.items() if str(r.get("origem") or "").startswith(CORRIGIDO)}
    if ditos_por_ela.get("prazo") or ditos_por_ela.get("local"):
        entrega, pedido = dict(saem.get("entrega") or {}), dict(saem.get("pedido") or {})
        nova = dict(pedido.get("entrega") or {})
        if v := ditos_por_ela.get("prazo"):
            entrega["prazo"] = v
            nova = {k: x for k, x in nova.items() if k not in ("prazo_dias", "prazo_uteis", "texto")}
        if v := ditos_por_ela.get("local"):
            entrega["endereco"] = v
            nova = {k: x for k, x in nova.items() if k not in ("endereco", "texto")}
        saem["entrega"] = entrega
        if pedido:
            saem["pedido"] = {**pedido, "entrega": nova}
    for k, campo in (("dotacao", "dotacao"), ("plano", "linha_do_plano")):
        if v := ditos_por_ela.get(k):
            saem[campo] = v
            if (saem.get("pedido") or {}).get(campo):
                saem["pedido"] = {**saem["pedido"], campo: {"texto": v, "confirmado": True}}
    return saem


def _o_termo_diz(leitura: Any, chave: str, norma: tuple[str, str]) -> bool:
    """O texto do termo diz este valor para este dado, com todas as letras."""
    return any(d.chaves[:1] == (chave,) and _igual(d.norma, norma) for p in leitura.paragrafos for f in frases(p.texto) for d in ditos(f, p.titulo))


def no_edital(leitura: Any, compra: Mapping[str, Any], guardada: Mapping[str, Any] | None) -> dict[str, Any]:
    """A ficha que o edital e a minuta usam. O termo aprovado chega já com os valores de agora (levar), e a ficha guardada completa o que a leitura dele não achou e manda no que não é um
    valor dentro de uma frase: a amostra e a cota."""
    ficha = ficha_do_termo.do_termo(leitura, compra) if leitura.fatos else {"regras": {}, "decide": {}}
    if not guardada:
        return ficha
    regras, tem = guardada.get("regras") or {}, valores(guardada)
    if "amostra" in tem and leitura.fatos.get("amostra") != (tem["amostra"] == "exigida"):
        leitura.fatos["amostra"] = tem["amostra"] == "exigida"
        ficha = ficha_do_termo.do_termo(leitura, compra)
    for k, nome_na_leitura in (("vigencia", "vigencia"), ("prazo", "prazo_de_entrega")):
        v = next(iter(ditos(tem[k])), None) if k in tem else None
        if v and (nome_na_leitura not in leitura.valores or _o_termo_diz(leitura, k, v.norma)):          # o que o banco guarda vale mais que a leitura, quando o termo diz o mesmo
            leitura.valores[nome_na_leitura] = (v.bruto, 0)
            ficha["regras"][k] = {"texto": v.bruto, "origem": regras[k]["origem"], "valor": v.bruto}
    paga = next(iter(ditos(tem.get("pagamento", ""))), None)
    lido = paga and next(iter(ditos(ficha["regras"].get("pagamento", {}).get("texto", ""))), None)
    if paga and (lido is None or not _igual(lido.norma, paga.norma) and _o_termo_diz(leitura, "pagamento", paga.norma)) and (v := re.search(r"em até (.+?),? que a contratada|em até (.+?)\.?$", regras["pagamento"]["texto"])):
        dito = (v.group(1) or v.group(2)).strip()
        ficha["regras"]["pagamento"] = {"texto": dito, "origem": regras["pagamento"]["origem"], "valor": dito}
    if "participacao" in tem:
        ficha["regras"]["participacao"] = {"parte": "0.0", **regras["participacao"]}
    return ficha


def da_participacao(itens: Sequence[Mapping[str, Any]], natureza: str, publicacao: Any) -> dict[str, str] | None:
    """A cota de microempresa pelo valor de cada item, que só existe depois da pesquisa de preços. A conta é a mesma do edital (contato/regras_do_edital.py)."""
    conta = [p for p in regras_do_edital.participacao(itens, natureza, publicacao) if p.regime != "sem_valor"]
    if not conta or len(conta) < len(itens):
        return None
    texto = {"exclusivo": "só microempresa e empresa de pequeno porte disputam, porque o valor de cada item fica dentro do limite do art. 48, I, da Lei Complementar 123/2006",
             "cota": "25% da quantidade fica reservada a microempresa e empresa de pequeno porte, pelo art. 48, III, da Lei Complementar 123/2006, e o resto é de ampla participação",
             "ampla": "ampla participação, sem cota reservada, porque o valor passa do limite e o objeto não se divide"}
    regimes = list(dict.fromkeys(p.regime for p in conta))
    por_item = [f"{'item' if len(ns := [p.numero for p in conta if p.regime == r]) == 1 else 'itens'} {', '.join(ns)}: {texto[r]}" for r in regimes]
    vale = next(r for r in ("cota", "exclusivo", "ampla") if r in regimes)
    return {"texto": "Participação de microempresa: " + (texto[vale] if len(regimes) == 1 else ". ".join(x[:1].upper() + x[1:] for x in por_item)) + ".", "valor": vale, "parte": "0.25" if vale == "cota" else "0.0",
            "origem": "Lei Complementar 123/2006, com os valores da pesquisa de preços", "o_que": "a participação de microempresa"}


def do_dia(ficha: Mapping[str, Any], de_agora: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """A ficha com o que mudou no pedido e nos preços depois que ela foi guardada. `de_agora` são as regras montadas com a compra de hoje (redator_ficha.regras, mais a participação).
    O pedido que mudou vale mais que a correção de antes, porque veio depois. O que não mudou no pedido fica como está na ficha, corrigido ou não."""
    nova = copy.deepcopy(dict(ficha))
    era, e = nova.get("do_pedido") or {}, do_pedido(de_agora)
    for k, texto in e.items():
        if texto != era.get(k):
            nova["regras"][k] = dict(de_agora[k])
    nova["do_pedido"] = {**era, **e}
    return nova


def do_pedido(regras: Mapping[str, Mapping[str, Any]]) -> dict[str, str]:
    """O que a ficha tirou do pedido e dos preços, para saber depois se eles mudaram."""
    return {k: r["texto"] for k, r in regras.items() if r.get("origem") == PEDIDO_DELA or k == "participacao"}


def com_as_correcoes(nova: Mapping[str, Any], antiga: Mapping[str, Any] | None) -> dict[str, Any]:
    """A ficha decidida de novo, com o estudo escrito outra vez, sem perder o que a pessoa corrigiu na de antes. O dado que mudou no pedido depois da correção fica como o pedido diz."""
    saem = copy.deepcopy(dict(nova))
    if not antiga:
        return saem
    mudou_no_pedido = {k for k, t in (saem.get("do_pedido") or {}).items() if t != (antiga.get("do_pedido") or {}).get(k)}
    for k, r in (antiga.get("regras") or {}).items():
        if str(r.get("origem") or "").startswith(CORRIGIDO) and k not in mudou_no_pedido:
            saem["regras"][k] = copy.deepcopy(r)
    d, velho = saem.setdefault("decide", {}), antiga.get("decide") or {}
    for k in ("garantia", "amostra"):
        if str((velho.get(k) or {}).get("origem") or "").startswith(CORRIGIDO):
            d[k] = copy.deepcopy(velho[k])
    for r in velho.get("requisitos") or []:
        if str(r.get("origem") or "").startswith(CORRIGIDO):
            nomes = raizes(r["exigencia"])
            n = max(range(len(d.get("requisitos") or [])), key=lambda i: len(nomes & raizes(d["requisitos"][i]["exigencia"])), default=None)
            if n is not None and len(nomes & raizes(d["requisitos"][n]["exigencia"])) * 2 >= max(1, len(nomes)):
                d["requisitos"][n] = dict(r)
            else:
                d.setdefault("requisitos", []).append(dict(r))
    return saem
