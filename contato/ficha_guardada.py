"""A ficha da compra guardada no banco, com a origem de cada dado: o que o estudo decidiu, e que o termo, o edital e a minuta leem (27/12/2026).

Para que serve: o prazo, quem recebe, o pagamento, a garantia, a amostra, a multa, as medidas e a cota de microempresa são decididos uma vez só, e os quatro documentos dizem o mesmo.
Entrada: a ficha que contato/redator_ficha.py monta ({"regras", "decide"}), o texto antes e depois de cada correção da pessoa, e as partes de um documento já escrito.
O que acontece:
1- o redator guarda a ficha assim que a decide (guardar). A rodada que morre no meio continua com a mesma, e nada é decidido duas vezes;
2- a pessoa corrige uma frase: `correcao` compara o texto de antes com o de depois e acha o dado que mudou. Cada valor tem dono: o assunto dito mais perto dele na frase, ou o título da
   parte. O dado novo entra na ficha com a origem "corrigido por uma pessoa", e o de antes fica na lista do que mudou;
3- quem escreve depois recebe a ficha de agora, o pedido com os valores dela (na_compra) e os outros documentos como estão gravados;
4- nada do que já foi escrito muda sozinho, nem frase nem célula de quadro. Cada lugar que ainda diz o valor antigo sai em `a_trocar`, e a pessoa escolhe quais mudam (`nos_lugares`).
   Só acompanha a ficha sozinho o que a página imprime dela, fora do texto guardado. O enviado e o aprovado não mudam, e `diferencas` diz o que cada um ainda conta do jeito antigo.
Saída: uma linha nova em ficha_da_compra a cada mudança (migração 0059), e vale a mais nova. O pedido que a secretaria muda depois também muda a ficha (do_dia).
Quem usa: contato/documentos_do_processo.py, contato/lambdas/redator.py e contato/edital.py. Como se prova: tests/test_ficha_guardada.py e tests/test_percurso_dos_quatro_documentos.py.
"""
from __future__ import annotations

import copy
import difflib
import re
import unicodedata
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from contato import ficha_do_termo, leitura_do_termo, regras_do_edital
from contato.etapas_da_compra import NOMES_DOS_DADOS as NOMES
from contato.redator_ficha import CORRIGIDO, PEDIDO_DELA, PRAZOS
from contato.redator_palavras import _COM_UNIDADE, FALTA, simples
from contato.redator_trechos import raizes

REQUISITO = "requisito:"          # a medida de um requisito tem o nome que o estudo deu a ela
_TEMPO = re.compile(r"(?<![àa]s )(?<![\d:h])(\d{1,3})\s*(?:\([^)]{2,60}\)\s*)?(dias?(?:\s+(?:[uú]teis|corridos))?|horas?|meses|m[eê]s|anos?)\b", re.IGNORECASE)
_POR_CENTO = re.compile(r"(\d{1,3}(?:,\d+)?)\s*(?:\([^)]{2,60}\)\s*)?(%)")
_HORARIO = re.compile(r"\b(das \d{1,2}(?::\d{2}|h\d{0,2})?\s*(?:horas?)?\s*[àa]s \d{1,2}(?::\d{2}|h\d{0,2})?(?:\s*horas?)?)()(?!\w)", re.IGNORECASE)
_INDICE = re.compile(r"\b(IPCA(?:-E)?|INPC|IGP-?M|INCC(?:-DI)?|SINAPI|ICTI|IST)()\b")
# De que assunto é o prazo: a palavra mais perto, antes dele. Depois vêm os assuntos que não são da ficha, e que também tomam para si o prazo que está perto deles.
_DO_TEMPO = {"definitivo": r"definitiv\w+", "provisorio": r"provisori\w+", "troca": r"\b(?:substitu\w+|tro(?:ca|que)\w*|repos\w+|refa[cz]\w*|refeit\w+|recusad\w+|rejeitad\w+|correcao do servico)",
             "pagamento": r"\bpag(?:a|o|ar|amentos?|ara|as|os)\b", "vigencia": r"\bvigencia|\bvigora\w*|\bprazo d(?:o|este) (?:presente )?contrato|\bcontrato (?:sera |e )?(?:celebrado|firmado) (?:pelo|por|com) (?:o )?(?:prazo|periodo)", "garantia": r"\bgarantia", "amostra": r"\bamostras?\b",
             "prazo": r"\b(?:entreg\w+|fornec(?:er|id[oa]s?|imentos?)\b|execuc\w+|executad\w+|prestad\w+|inicio)\b",
             "outro": r"\b(?:multas?|atas?|relatori\w+|antecedencia|cronograma|(?:prest\w+|valor) (?:a |da )?garantia contratual|defesa|recurs\w+|impugna\w+|esclareciment\w+|propost\w+|comunic\w+|avis[ao]\w*|atras\w+|liquidac\w+|reajust\w+|repactua\w+|extinc\w+|extint\w+|rescis\w+|validade|fabrica\w+|assinar|"
                      r"convoca\w+|habilita\w+|publica\w+|certid\w+|sanc\w+|imped\w+|suspen\w+|mora|design(?!ad\w+ pel)\w+|pesquisa|prorroga\w+|(?<!vigencia )(?<!execucao )(?<!garantia )contratual|estoque|consumo|respond\w+|resposta)\b"}
_DA_MULTA = {"multa_atraso": r"\batras\w+|\bmora\b|\bpor dia\b", "multa_fora_da_especificacao": r"\bespecifica\w+|\bdefeit\w+|\bdesacordo", "multa_outra_obrigacao": r"\boutras? obriga\w+|\bdemais obriga\w+|\bobriga\w+",
             "multa_extincao": r"\bextin\w+|\brescis\w+|\binexecucao total", "outro": r"\bcota\w*|\bacrescim\w+|\bsupress\w+|\bdesconto\w*|\bempate\b|\btolerancia\b"}
_DO_HORARIO = {"horario": r"."}
_DO_INDICE = {"reajuste": r"\breajust\w+", "outro": r"\batras\w+|\bcorrig\w+|\bcorrecao"}
_FIM_DE_FRASE = re.compile(r"(?<=[.;])\s+(?=[A-ZÀ-Ý0-9\[])|\s*\n\s*")
_ABREVIADO = re.compile(r"(?:^|\W)(?:arts?|incs?|al|par|cf|fls?|pp?|p[aá]g|n[ºo°]?|av|dra?|sra?|obs|ref|proc)\.$", re.IGNORECASE)
# o número de um artigo ou de uma lei nunca é prazo, e "a cada 30 dias" diz de quanto em quanto tempo
_REFERENCIA = re.compile(r"(?:\b(?:arts?|artigos?|incs?|incisos?|paragrafos?|leis?|decretos?|portarias?|sumulas?)\b|§)[\s.ºo°]*$")
_REPETE_ANTES, _REPETE_DEPOIS = re.compile(r"\b(?:a cada|de \d+ em|cada|intervalos? de)\s*$"), re.compile(r"\A\s*(?:por|ao|a cada|cada)\s+(?:dia|semana|mes|ano)\b")
# A certeza de que o valor é deste dado: a frase entra nele como quem diz um prazo ("em até", "no prazo de"), só fala deste assunto e não traz nada da lista de baixo.
_ENTRA = {"curto": re.compile(r"(?:\bprazos?\b[^.;:]{0,70}\b(?:de|ate|em|e|sao|sera|maximo)|\bem|\bate|\bdentro de|\bem no maximo)[\s,:]*$"),
          "longo": re.compile(r"(?:\b(?:de|por|ate|minim[oa]|e|sera)|\bprazo|\bvigencia|\bgarantia)[\s,:]*$")}
_DESDE = re.compile(r"\b(?:contad[oa]s?|a contar|a partir|apos|depois|antes|condicionad[oa]s?|mediante)\b(?:(?!\bpara\b)[^,.;:])*")
_JA_DISSE = re.compile(r"\b(?:sera|serao|sai|saem|ocorre|ocorrera|ocorrerao|(?:deve|devem|devera|deverao) (?:ser|ocorrer)|(?:e|sao) (?:de|feit\w+|efetuad\w+|pag\w+|entreg\w+))\b[^;:]{0,45}$|\bterao? (?:o prazo de |prazo de )?vigencia (?:de|por)\s*$")
_DE_OUTRA_COISA = re.compile(r"\b(?:lei|leis|decretos?|arts?|artigos?|portarias?|norma|resoluc\w+|apresent\w+|document\w+|extraordinari\w+|urgen\w+|emergen\w+|consert\w+|repar\w+|manuten\w+|period\w+|"
                             r"visitas?|vistorias?|trein\w+|chamad\w+|atend\w+|suporte|assistencia|corretiv\w+|preventiv\w+|clinic\w+|pacientes?|tratamento|guarda|inici\w+|instala\w+|cada|demais|"
                             r"minuta|cronograma|etapas?|fases?|parcelas?|parcial|experiencia|consecutiv\w+|superior\w*|inferior\w*|mais de|alem d\w+|exceto|salvo|podendo|podera\w*|"
                             r"correc\w+|corrig\w+|envi\w+|confirma\w+|listage\w+|listas?|prospect\w+|catalog\w+|laudos?|comprovant\w+|certificad\w+|notas? fisca\w+|faturas?|projetos?|relacao)\b")
_DA_ENTREGA = re.compile(r"\b(?:entreg\w+|receb\w+|descarreg\w+|almoxarifado)")
_OUTRO_LOCAL = re.compile(r"\b(?:amostras?|visitas?|vistorias?|sess\w+|protocol\w+|credencia\w+|retirada|impugna\w+|recurs\w+|sede da (?:contratada|empresa))\b")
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


def _frases(texto: str) -> Iterator[tuple[int, str]]:
    """(onde a frase começa, a frase). O ponto de "art. 137" e de "inc. II" não acaba a frase."""
    inicio = 0
    for m in _FIM_DE_FRASE.finditer(texto or ""):
        if "\n" not in m.group(0) and _ABREVIADO.search(texto[:m.start()][-8:]):
            continue
        if texto[inicio:m.start()].strip():
            yield inicio, texto[inicio:m.start()]
        inicio = m.end()
    if (texto or "")[inicio:].strip():
        yield inicio, texto[inicio:]


def frases(texto: str) -> list[str]:
    return [f for _, f in _frases(texto)]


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
            if padrao is _TEMPO and (_REFERENCIA.search(chao[:m.start()]) or _REPETE_ANTES.search(chao[:m.start()]) or _REPETE_DEPOIS.search(chao[m.end():])):
                continue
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


def _de_outra_vigencia(frase: str, titulo: str, d: Dito) -> bool:
    """A ata de registro de preços e o credenciamento têm vigência própria. Quem corrige a deles não corrigiu a do contrato, mesmo quando o número de antes era o mesmo."""
    chao = _chao(frase)
    for t in (re.split(r"[.;]\s", chao[:d.inicio])[-1] + " " + re.split(r"[.;]", chao[d.fim:], maxsplit=1)[0], _chao(titulo)):
        if re.search(r"\bcontrat(?:os?|ua\w+)\b", t):
            return False
        if re.search(r"\b(?:atas?|registro de precos|credenciamento)\b", t):
            return True
    return False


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
        da_frase = raizes(f"{velha} {nova}")
        com = sorted(((len(da_frase & raizes(f"{r['exigencia']} {r['medida']}")), -n, r) for n, r in enumerate(requisitos)
                      if procura.search(r["medida"]) and (not do_prazo or do_prazo in re.findall(r"\d[\d.,]*", r["medida"]))), key=lambda x: x[:2], reverse=True)
        if com and com[0][0] >= 1:
            r = com[0][2]
            limpo = re.sub(r"\s+([,.;%)])", r"\1", entrou)
            r["medida"], r["origem"] = procura.sub(lambda _, novo=limpo: novo, r["medida"], count=1), origem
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
            if chave == "vigencia" and _de_outra_vigencia(velha, titulo, era):
                continue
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
            outra = chave == "garantia" and re.search(r"garantia (?:da|de) (?:proposta|execucao|contratacao)|contratual", s) or chave == "vigencia" and _de_outra_vigencia(f, titulo, d)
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


@dataclass(frozen=True)
class Lugar:
    """Um lugar do documento que ainda diz o valor antigo: de que dado, o que está escrito e o que entra. `certo` diz se a frase vem escolhida na página: ele nunca troca nada."""
    chave: str
    frase: str
    inicio: int
    fim: int
    novo: str
    certo: bool
    quadro: tuple[int, int, int] | None = None          # o quadro, a linha e a coluna, quando o lugar é uma célula


def _entre_aspas(texto: str, onde: int) -> bool:
    """O que está entre aspas é de outro texto (a lei, um decreto, uma norma), e não é o documento falando."""
    antes, depois = texto[:onde], texto[onde:]
    if any(antes.rfind(abre) > antes.rfind(fecha) and fecha in depois for abre, fecha in ("“”", "«»", "‘’")):
        return True
    linha = antes[antes.rfind("\n") + 1:]
    return linha.count('"') % 2 == 1 and '"' in depois.partition("\n")[0]


# "pagamento das diárias" e "vigência das licenças" são de outra coisa: o nome do dado só vale sozinho, ou seguido do que é da própria compra
_NOME_DO_DADO = {"pagamento": r"\bpagamentos?", "vigencia": r"\bvigencia", "prazo": r"\b(?:entrega\w*|fornecimentos?|execucao)", "garantia": r"\bgarantia", "troca": r"\b(?:trocas?|substitu\w+)",
                 "definitivo": r"\bdefinitiv\w+", "provisorio": r"\bprovisori\w+"}
_COMPLEMENTO = re.compile(r"\s+(?:d[aeo]s?|dest[ae]s?|ao?s?|os?)\s+(?:(?:presentes?|referid\w+|mesm\w+)\s+)?([a-z]\w*)")
_DA_COMPRA = re.compile(r"(?:contrat\w+|instrumento|ajuste|objeto|produtos?|itens|item|bens|bem|servicos?|materia\w+|mercadorias?|fornecedor\w*|notas?|faturas?|parcelas?|valor\w*|precos?|fabrica\w*|ordem|pedido|termo|no|partir|ate|contar|ser)$")


def _de_quem_mais(texto: str, k: str, objeto: Collection[str]) -> bool:
    """O nome do dado vem com um complemento que não é da compra: "entrega dos manuais" numa compra de cadeiras."""
    return any((c := _COMPLEMENTO.match(texto, m.end())) and not _DA_COMPRA.match(c[1]) and raizes(c[1]).isdisjoint(objeto) for m in re.finditer(_NOME_DO_DADO.get(k, r"(?!)"), texto))


def _so_deste(chao: str, titulo: str, d: Dito, k: str, de: Mapping[str, str], outros: Sequence[Dito], celula: bool = False, objeto: Collection[str] = ()) -> bool:
    """O pedaço da frase em volta do valor fala do dado `k` e de mais nenhum assunto. `outros` são os valores da frase: cada um fica com o pedaço dele. Na célula, o nome da linha conta."""
    limpo, rotulo = _DESDE.sub(lambda m: " " * len(m.group(0)), chao), _chao(titulo)
    antes = re.split(r"[.;]\s", limpo[max([0, *(o.fim for o in outros if o.fim <= d.inicio)]):d.inicio])[-1]
    depois = re.split(r"[.;]|,?\se\s" if len(outros) > 1 else r"[.;]", limpo[d.fim:min([len(limpo), *(o.inicio for o in outros if o.inicio >= d.fim)])], maxsplit=1)[0]
    if _JA_DISSE.search(antes):                          # "o pagamento será efetuado em até": o que vem depois da vírgula já não muda o assunto
        depois = depois.partition(",")[0]
    if any(_DE_OUTRA_COISA.search(x) or _de_quem_mais(x, k, objeto) for x in (antes, depois, rotulo if celula else "")):
        return False
    assuntos = {c for c, padrao in de.items() if re.search(padrao, antes) or re.search(padrao, depois)}
    longo = k in ("vigencia", "garantia")                # "garantia de 12 meses" diz quanto dura, e "prestar a garantia no prazo de 10 dias" diz até quando
    if de is _DO_TEMPO and antes.strip() and (not _ENTRA["longo" if longo else "curto"].search(antes) or longo and re.search(r"\bno prazo\b", antes)):
        return False
    if celula or not assuntos:
        assuntos |= {c for c, padrao in de.items() if re.search(padrao, rotulo)}
    return assuntos == {k}


def _lugares(texto: str, titulo: str, ficha: Mapping[str, Any], mudancas: Sequence[Mapping[str, Any]], celula: bool = False) -> list[Lugar]:
    """Cada lugar do texto que ainda diz um valor antigo, na ordem em que aparece. O título de uma célula é o começo da linha do quadro."""
    agora, antigos, saem = valores(ficha), velhos(mudancas, ficha), []
    objeto = raizes(str((ficha.get("decide") or {}).get("objeto") or ""))
    for m in FALTA.finditer(texto):                          # o que faltava e já foi informado
        if (k := next((k for k, padrao in _DO_CAMPO.items() if re.search(padrao, simples(m.group(0)))), None)) and agora.get(k):
            saem.append(Lugar(k, m.group(0), m.start(), m.end(), agora[k], True))
    if _marcas(texto).isdisjoint(_marcas(" ".join(v for vs in antigos.values() for v in vs))):
        return saem
    tem = {k: [n for v in vs for n in _normas(v)] for k, vs in antigos.items() if not k.startswith(REQUISITO)}
    novas = {k: _normas(agora[k]) for k in tem}
    for onde, f in _frases(texto):
        chao, na_frase = _chao(f), ditos(f, titulo)

        def achou(k: str, inicio: int, fim: int, novo: str, certo: bool, f: str = f, onde: int = onde) -> None:
            saem.append(Lugar(k, f, onde + inicio, onde + fim, novo, certo and not _entre_aspas(texto, onde + inicio)))
        for d in na_frase:
            k = _dono(d, {c: [*tem[c], *novas[c]] for c in tem})
            if k and not any(_igual(d.norma, n) for n in novas[k]) and (novo := next((x.bruto for x in ditos(agora[k])), None)):
                de = next(x for x in (_DO_TEMPO, _DA_MULTA, _DO_INDICE, _DO_HORARIO) if k in x)
                aviso = d.chaves[0] == k and any(m.start() <= onde + d.inicio < m.end() for m in FALTA.finditer(texto))          # o aviso do que falta é do sistema, e diz o valor a escrever
                achou(k, d.inicio, d.fim, novo, aviso or (bool(_DA_ENTREGA.search(f"{_chao(titulo)} {chao}")) if k == "horario" else _so_deste(chao, titulo, d, k, de, na_frase, celula, objeto)))
        juntas = raizes(f"{titulo if celula else ''} {f}")
        for k in (k for k in antigos if k.startswith(REQUISITO) and not juntas.isdisjoint(raizes(nome(k)))):
            for v in antigos[k]:
                de, para = _numeros(v), _numeros(agora[k])
                trocas = {(a[0], simples(a[1])): b[0] for a, b in zip(de, para) if a != b} if len(de) == len(para) else {}
                for m in _COM_UNIDADE.finditer(f):
                    if novo := trocas.get((m.group(1), simples(m.group(2)))):
                        achou(k, m.start(1), m.end(1), novo, raizes(nome(k)) <= juntas)
        for k in ("provisorio", "definitivo"):
            if k in antigos and re.search(_DO_TEMPO[k], chao) and (m := _QUEM.search(f)) and simples(_quem(f)) not in simples(agora[k]) \
                    and any(simples(_quem("pelo " + v.split(", ")[-1])) == simples(_quem(f)) for v in antigos[k]):
                achou(k, m.start(), m.end(), _por_quem(agora[k].split(", ")[-1]), not all(re.search(_DO_TEMPO[x], chao) for x in ("provisorio", "definitivo")))
    chao = _chao(texto)
    for k in ("local", "dotacao", "plano"):
        for v in antigos.get(k, ()):
            for m in re.finditer(r"\s+".join(re.escape(x) for x in _chao(v).split()), chao) if len(v) >= 8 else ():          # valor curto demais é palavra comum
                f = next(f for i, f in _frases(texto) if i + len(f) > m.start())
                outro = k == "local" and _OUTRO_LOCAL.search(_chao(f"{titulo if celula else ''} {f}"))
                saem.append(Lugar(k, f, m.start(), m.end(), agora[k], not outro and not _entre_aspas(texto, m.start())))
    livres, fim = [], 0
    for l in sorted(saem, key=lambda l: (l.inicio, not l.certo)):          # o mesmo número pode ser o prazo e a medida do requisito: sai uma vez só
        if l.inicio >= fim:
            livres.append(l)
            fim = l.fim
    return livres


def _da_parte(p: Mapping[str, Any], ficha: Mapping[str, Any], mudancas: Sequence[Mapping[str, Any]]) -> list[Lugar]:
    """Os lugares do texto e dos quadros de uma parte."""
    return _lugares(p.get("texto") or "", str(p.get("titulo") or ""), ficha, mudancas) + [
        replace(l, quadro=(i, j, c), frase=f"{assunto}: {texto}") for i, j, c, assunto, texto in _celulas(p) for l in _lugares(texto, assunto, ficha, mudancas, celula=True)]


def _com(p: Mapping[str, Any], lugares: Sequence[Lugar]) -> dict[str, Any]:
    """A parte com o valor de agora em cada um destes lugares. A parte de antes não muda."""
    nova = {**p, "texto": p.get("texto") or ""}
    for l in sorted(lugares, key=lambda l: l.inicio, reverse=True):
        if l.quadro is None:
            nova["texto"] = nova["texto"][:l.inicio] + l.novo + nova["texto"][l.fim:]
            continue
        if nova["quadros"] is p["quadros"]:
            nova["quadros"] = copy.deepcopy(list(p["quadros"]))
        i, j, c = l.quadro
        linha = nova["quadros"][i]["linhas"][j]
        linha[c] = linha[c][:l.inicio] + l.novo + linha[c][l.fim:]
    return nova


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


def a_trocar(partes: Sequence[Mapping[str, Any]], ficha: Mapping[str, Any] | None, mudancas: Sequence[Mapping[str, Any]], certas: Collection[tuple[str, int, str]] = ()) -> list[dict[str, Any]]:
    """Cada lugar que ainda diz o valor antigo, para a pessoa escolher: {chave, nome, agora, ordem, tabela, antes, valor, depois, novo, certo, frase, lugar}. `lugar` é o quadro, o começo
    e o fim. Ele vem vazio na amostra e na cota, que não são um valor dentro de uma frase. `certas` é o que alguém já disse que está certo assim: (chave, ordem, frase)."""
    if not ficha or not mudancas:
        return []
    agora, eram, saem = valores(ficha), velhos(mudancas, ficha), []

    def por(chave: str, p: Mapping[str, Any], frase: str, **mais: Any) -> None:
        if (chave, p["ordem"], frase) not in certas:
            saem.append({"chave": chave, "nome": nome(chave), "agora": agora[chave], "ordem": p["ordem"], "tabela": "", "antes": "", "depois": "", "novo": agora[chave], "certo": False, "lugar": None, "frase": frase, **mais})
    for p in partes:
        texto = p.get("texto") or ""
        for l in _da_parte(p, ficha, mudancas):
            t = texto if l.quadro is None else p["quadros"][l.quadro[0]]["linhas"][l.quadro[1]][l.quadro[2]]
            de, ate = t.rfind("\n", 0, l.inicio) + 1, (t + "\n").find("\n", l.fim)
            por(l.chave, p, l.frase, tabela="" if l.quadro is None else l.frase[:-len(t) - 2], antes=("…" if l.inicio - de > 220 else "") + t[max(de, l.inicio - 220):l.inicio], valor=t[l.inicio:l.fim],
                depois=t[l.fim:min(ate, l.fim + 220)] + ("…" if ate - l.fim > 220 else ""), novo=l.novo, certo=l.certo, lugar=[l.quadro and list(l.quadro), l.inicio, l.fim])
        if "amostra" in eram and (pede := _pede_amostra(texto)) is not None and pede != (agora["amostra"] == "exigida"):
            por("amostra", p, "exigida" if pede else "não é exigida", valor="exigida" if pede else "não é exigida")
        if "participacao" in eram and (q := ficha_do_termo.participacao(leitura_do_termo.paragrafos([p]))) and (dito := valores({"regras": {"participacao": {"valor": q[0], "parte": str(q[1])}}})["participacao"]) != agora["participacao"]:
            por("participacao", p, dito, valor=dito)
    return sorted(saem, key=lambda x: list(eram).index(x["chave"]) if x["chave"] in eram else -1)


def nos_lugares(p: Mapping[str, Any], itens: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """O clique da pessoa: a parte com o valor de agora nos lugares que ela escolheu em `a_trocar`."""
    return _com(p, [Lugar(x["chave"], x["frase"], x["lugar"][1], x["lugar"][2], x["novo"], x["certo"], quadro=x["lugar"][0] and tuple(x["lugar"][0])) for x in itens])


def por_dado(itens: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """As frases de `a_trocar` juntas por dado, sem as que podem ser de outro assunto: [{chave, nome, aqui, agora, partes}], com o número de cada parte."""
    saem: dict[str, dict[str, Any]] = {}
    for x in itens:
        if x["certo"] or x["lugar"] is None:
            d = saem.setdefault(x["chave"], {"chave": x["chave"], "nome": x["nome"], "aqui": x["valor"], "agora": x["agora"], "partes": []})
            if x["ordem"] not in d["partes"]:
                d["partes"].append(x["ordem"])
    return list(saem.values())


def diferencas(partes: Sequence[Mapping[str, Any]], ficha: Mapping[str, Any] | None, mudancas: Sequence[Mapping[str, Any]], certas: Collection[tuple[str, int, str]] = ()) -> list[dict[str, Any]]:
    """O que este documento ainda diz do jeito antigo, uma vez por dado."""
    return por_dado(a_trocar(partes, ficha, mudancas, certas))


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


def _ficou_para_tras(dito: str, eram: Sequence[str]) -> bool:
    """O termo ainda diz um valor que alguém já corrigiu."""
    return any(_igual(n, velha) for n in _normas(dito) for v in eram for velha in _normas(v))


def no_edital(leitura: Any, compra: Mapping[str, Any], guardada: Mapping[str, Any] | None, mudancas: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """A ficha que o edital e a minuta usam. O texto do termo aprovado não muda sozinho, e por isso o dado que alguém corrigiu vem da ficha guardada quando o termo ainda diz o valor de
    antes. Ela também completa o que a leitura do termo não achou, e manda no que não é um valor dentro de uma frase: a amostra e a cota."""
    ficha = ficha_do_termo.do_termo(leitura, compra) if leitura.fatos else {"regras": {}, "decide": {}}
    if not guardada:
        return ficha
    regras, tem, eram = guardada.get("regras") or {}, valores(guardada), velhos(mudancas, guardada)
    if "amostra" in tem and leitura.fatos.get("amostra") != (tem["amostra"] == "exigida"):
        leitura.fatos["amostra"] = tem["amostra"] == "exigida"
        ficha = ficha_do_termo.do_termo(leitura, compra)
    for k, nome_na_leitura in (("vigencia", "vigencia"), ("prazo", "prazo_de_entrega")):
        v = next(iter(ditos(tem[k])), None) if k in tem else None
        # o que o banco guarda vale mais que a leitura quando o termo diz o mesmo, ou quando ainda diz o valor que alguém já corrigiu
        if v and (nome_na_leitura not in leitura.valores or _o_termo_diz(leitura, k, v.norma) or _ficou_para_tras(leitura.valores[nome_na_leitura][0], eram.get(k, ()))):
            leitura.valores[nome_na_leitura] = (v.bruto, 0)
            ficha["regras"][k] = {"texto": v.bruto, "origem": regras[k]["origem"], "valor": v.bruto}
    paga = next(iter(ditos(tem.get("pagamento", ""))), None)
    lido = paga and next(iter(ditos(ficha["regras"].get("pagamento", {}).get("texto", ""))), None)
    de_agora = lido and not _igual(lido.norma, paga.norma) and (_o_termo_diz(leitura, "pagamento", paga.norma) or _ficou_para_tras(lido.bruto, eram.get("pagamento", ())))
    if paga and (lido is None or de_agora) and (v := re.search(r"em até (.+?),? que a contratada|em até (.+?)\.?$", regras["pagamento"]["texto"])):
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
    # a resposta da pessoa (contato/resposta_no_documento.py) pode ter chegado depois de quem escreve ler a ficha: vale a do banco. O outro documento da compra continua com as perguntas dele
    if "respostas" in antiga:
        saem["respostas"] = copy.deepcopy(antiga["respostas"])
    for k in ("esperam", "ficaram_fora"):          # o que a pessoa respondeu durante a escrita também é só do banco
        saem.pop(k, None)
        if k in antiga:
            saem[k] = copy.deepcopy(antiga[k])
    if outras := {k: v for k, v in (antiga.get("escrita") or {}).items() if k not in (saem.get("escrita") or {})}:
        saem["escrita"] = {**copy.deepcopy(outras), **(saem.get("escrita") or {})}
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
