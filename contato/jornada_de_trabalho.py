"""O limite da jornada semanal nos documentos da compra (28/12/2026).

Para que serve: o posto de 44 horas deixou de existir, e nenhum documento pode pedir um. A Emenda Constitucional 141, publicada em 16/10/2026, diz no artigo 6º que dois meses depois "a duração do
trabalho normal não excederá a 42 (quarenta e duas) horas semanais", e que um ano depois disso o limite cai para 40. O texto foi lido no portal do Congresso em 27/12/2026.
Entrada: cada parte que vai ao banco, e o pedido, só para dizer o que ele pedia. O que acontece (Decisão 328, de 27/12/2026: dado no texto troca com um clique da pessoa, nunca sozinho):
1- no texto que a pessoa escreveu ou corrigiu, e no pedido dela, nenhum número muda. A página mostra a frase com a norma, e um clique troca (`a_trocar`, por contato/troca_do_dado.py);
2- no texto que o sistema escreve, a frase que é do posto de trabalho com certeza sai já no limite, com o aviso. O posto dito pelo mês muda junto (44 horas por semana são 220 por mês, e 42 são 210).
   A frase que não diz de quem fala fica como está, e a página pergunta. Locação, máquina, curso, plantão, consultoria e a escala 12 por 36 não são jornada semanal, e ninguém pergunta;
3- na linha com valor em reais o número fica, porque a conta foi feita com ele, e a linha ganha o aviso de refazer a conta;
4- a semana e o mês da mesma parte mudam juntos, ou nenhum dos dois muda.
Quem usa: contato/lambdas/redator.py e contato/troca_do_dado.py. Como se prova: tests/test_jornada_de_trabalho.py."""
from __future__ import annotations

import copy
import re
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

LIMITES = ((date(2026, 12, 16), 42, "quarenta e duas"), (date(2027, 12, 16), 40, "quarenta"))
NORMA = "Emenda Constitucional 141/2026, art. 6º"
_EXTENSO = {"quarenta e uma": 41, "quarenta e duas": 42, "quarenta e três": 43, "quarenta e tres": 43, "quarenta e quatro": 44}
_NUMERO = r"(?P<n>4[1-4]|quarenta e (?:uma|duas|tr[eê]s|quatro))(?P<entre>\s*\([^)]{2,30}\))?"
_HORAS = r"(?P<horas>\s*h(?:oras?|s)?\b(?:\s+de\s+trabalho)?)"
_SEMANAL = re.compile(rf"(?<![\d,.])(?:(?P<antes>\bjornadas?\b[^.;\n]{{0,40}}?\s|\bcarga hor[aá]ria semanal\b[^.;\n]{{0,20}}?\s){_NUMERO}{_HORAS}(?!\s*(?:mensais|por m[eê]s|/\s*m[eê]s))|"
                      rf"{_NUMERO.replace('?P<n>', '?P<n2>').replace('?P<entre>', '?P<entre2>')}{_HORAS.replace('?P<horas>', '?P<horas2>')}(?P<depois>\s*(?:semanais|semanal|por semana|na semana|/\s*sem\w*)))", re.IGNORECASE)

# o posto dito pelo mês. O mês de 30 dias tem 5 semanas de 6 dias de trabalho, e por isso 44 horas por semana são 220 por mês, 42 são 210 e 40 são 200
SEMANAS_DO_MES, _EXTENSO_DO_MES = 5, {42: "duzentas e dez", 40: "duzentas"}
_HORAS_DO_MES = r"(?P<{0}>2[12]0|duzentas e (?:vinte|dez))(?P<{0}entre>\s*\([^)]{{2,30}}\))?(?P<{0}horas>\s*h(?:oras?|s)?\b(?:\s+de\s+trabalho)?)"
_MENSAL = re.compile(rf"(?<![\d,.])(?:(?P<antes>\b(?:jornada|carga hor[aá]ria)\s+mensal\b[^.;\n]{{0,20}}?\s){_HORAS_DO_MES.format('a')}|"
                     rf"{_HORAS_DO_MES.format('b')}(?P<depois>\s*(?:mensais|mensal|(?:por|ao|no) m[eê]s|/\s*m[eê]s)))", re.IGNORECASE)
# de quem a frase fala. O posto de trabalho é dito pela jornada, pelo empregado ou pelo ofício dele. A máquina, o curso, o plantão e a consultoria têm horas que não são jornada de ninguém
_COISA = r"(?:m[aá]quinas?|equipamentos?|ve[ií]culos?|tratore?s?|\w*(?:escavadeira|carregadeira|niveladora)s?|caminh(?:[aã]o|[oõ]es)|[oô]nibus|vans?|sistemas?)"
_ESCALA = re.compile(r"\b12\s*(?:x|×|/|por|horas? por)\s*36\b|\bdoze por trinta e seis\b", re.IGNORECASE)
_OUTRA_COISA = re.compile(rf"\b(?:{_COISA}|andaimes?|geradore?s?|guindastes?|loca[cç](?:[aã]o|[oõ]es)|alugue?(?:l|is)|cursos?|capacita[cç](?:[aã]o|[oõ]es)|treinamentos?|aulas?|oficinas?|plant(?:[aã]o|[oõ]es)|"
                          r"plantonistas?|sobreavisos?|bancos? de horas|consultorias?|assessorias?|suporte|atend(?:e|em|imentos?)|software|servidor(?:es)? de|licen[cç]as?|franquias?|dispon[ií]ve(?:l|is)|disponibilidade|"
                          r"abert[oa]s?|abrem?|funcionamento|funcionam?|opera(?:m|r|r[aá]|r[aã]o)?)\b", re.IGNORECASE)
_QUEM_CUIDA_DELA = re.compile(rf"\b\w+(?:or|ora|ores|oras|istas?|eir[oa]s?|nic[oa]s?)\s+(?:de|do|da|dos|das)\s+{_COISA}(?:\s+(?:e|ou)\s+{_COISA})?\b", re.IGNORECASE)      # o operador de máquina e o motorista de caminhão são postos
_POSTO = re.compile(r"\b(?:jornadas?|(?:cada|por) posto(?! de (?:sa[uú]de|combust|gasolina|atendimento))|postos? de (?!sa[uú]de|combust|gasolina|atendimento|abastecimento|vacina)|empregad[oa]s?|trabalhador(?:a|es|as)?|funcion[aá]ri[oa]s?|m[aã]o de obra)\b", re.IGNORECASE)
_CARGA, _AULA = re.compile(r"\bcarga hor[aá]ria\b", re.IGNORECASE), re.compile(r"\b(?:cursos?|capacita[cç][aã]o|treinamentos?|aulas?|oficinas?|disciplinas?|turmas?)\b", re.IGNORECASE)
_OFICIO = re.compile(r"\b(?:serventes?|vigilantes?|vigias?|porteir[oa]s?|zelador(?:a|es|as)?|faxineir[oa]s?|limpador(?:a|es|as)?|auxiliar(?:es)?|ajudantes?|assistentes?|recepcionistas?|telefonistas?|copeir[oa]s?|cozinheir[oa]s?|"
                     r"merendeir[oa]s?|gar[cç](?:om|ons|onetes?)|jardineir[oa]s?|motoristas?|operador(?:a|es|as)?|encarregad[oa]s?|supervisor(?:a|es|as)?|l[ií]der(?:es)?|enfermeir[oa]s?|cuidador(?:a|es|as)?|pedreir[oa]s?|"
                     r"pintor(?:a|es|as)?|eletricistas?|encanador(?:a|es|as)?|bombeir[oa]s?|brigadistas?|almoxarifes?|digitador(?:a|es|as)?|mensageir[oa]s?|cont[ií]nu[oa]s?|garis?|coletor(?:a|es|as)?|lavador(?:a|es|as)?|"
                     r"lavadeir[oa]s?|passadeir[oa]s?|carpinteir[oa]s?|coveir[oa]s?|mec[aâ]nicos?|soldador(?:a|es|as)?|coordenador(?:a|es|as)?|chefes? de equipe|motoboys?|motociclistas?|lubrificador(?:a|es|as)?|art[ií]fices?|"
                     r"fot[oó]graf[oa]s?|oficia(?:l|is) de manuten[cç][aã]o|servi[cç]os gerais|vigil[aâ]ncia|seguran[cç]a (?:armada|desarmada|patrimonial)|portaria (?:diurna|noturna)|t[eé]cnic[oa]s? (?:de|em) (?:enfermagem|seguran[cç]a|inform[aá]tica|manuten[cç][aã]o|edifica[cç][oõ]es|radiologia))\b", re.IGNORECASE)
_PROFISSIONAL = re.compile(r"\bprofissiona(?:l|is)\b", re.IGNORECASE)          # sozinho diz o posto, mas o profissional da consultoria não é um
# a conta que foi feita com as horas de antes: o valor em reais, ou a soma das horas
_CONTA = re.compile(r"R\$|\breais\b|(?<![\d.,])\d{1,3}(?:\.\d{3})*,\d{2}(?!\d|\s*(?:%|m[²2³3]|kg|km|l\b|litros?|metros?|h\b|horas?))|\btotal\b[^.;\n]{0,40}\bhoras\b|\bhoras\b[^.;\n]{0,20}\btotal\b", re.IGNORECASE)
_COLUNA_DE_VALOR = re.compile(r"R\$|\b(?:valor|pre[cç]o|custo)", re.IGNORECASE)
_FIM_DA_FRASE = re.compile(r"(?<!\bart)(?<!\barts)(?<!\binc)(?<!\bn)[.;](?=\s|$)|\n", re.IGNORECASE)
CHAVE, NOME = "jornada_semanal", "Jornada de trabalho"


@dataclass(frozen=True)
class Achado:
    """Um lugar que diz uma jornada acima do limite. `posto` é True na frase do posto de trabalho e None na que não diz de quem fala. A frase de outra coisa nem sai daqui."""
    inicio: int
    fim: int
    semana: bool
    eram: int
    novo: str
    posto: bool | None
    conta: bool          # há valor em reais na mesma linha, feito com as horas de antes
    frase: str
    linha: str
    quadro: tuple[int, int, int] | None = None          # o quadro, a linha e a coluna, quando o lugar é uma célula


def limite(dia: date) -> tuple[int, str] | None:
    return next(((n, extenso) for de, n, extenso in reversed(LIMITES) if dia >= de), None)


def _fala_do_posto(*textos: str) -> bool | None:
    """Primeiro a frase, e depois a linha do quadro em volta dela: True é o posto de trabalho com certeza, False é outra coisa, e None é a que mistura os dois ou não diz."""
    for t in textos:
        posto = _POSTO.search(t) or _OFICIO.search(t) or (_CARGA.search(t) and not _AULA.search(t))
        outra = _OUTRA_COISA.search(_QUEM_CUIDA_DELA.sub(" ", t))
        if posto or outra or _PROFISSIONAL.search(t):
            return None if posto and outra else not outra
    return None


def _achados(texto: str, dia: date, em_volta: str = "", conta: bool = False) -> list[Achado]:
    """Cada jornada acima do limite que o texto diz, na ordem em que aparece. `em_volta` é a linha do quadro, quando o texto é uma célula."""
    vale, saem = limite(dia), []
    if vale is None or not texto:
        return []
    for m in sorted([*_SEMANAL.finditer(texto), *_MENSAL.finditer(texto)], key=lambda m: m.start()):
        semana = m.re is _SEMANAL
        qual = next(k for k in (("n", "n2") if semana else ("a", "b")) if m[k])
        n, entre = m[qual], m[{"n": "entre", "n2": "entre2"}.get(qual, qual + "entre")] or ""
        eram = (int(n) if n.isdigit() else _EXTENSO[n.lower()]) if semana else (int(n) if n.isdigit() else 220 if n.lower().endswith("vinte") else 210) // SEMANAS_DO_MES
        certo, extenso = (vale[0], vale[1]) if semana else (vale[0] * SEMANAS_DO_MES, _EXTENSO_DO_MES[vale[0]])
        de = max((x.end() for x in _FIM_DA_FRASE.finditer(texto, 0, m.start())), default=0)
        ate = next((x.start() for x in _FIM_DA_FRASE.finditer(texto, m.end())), len(texto))
        frase, linha = texto[de:ate].strip(), em_volta or texto[texto.rfind("\n", 0, m.start()) + 1:(texto + "\n").find("\n", m.end())].strip()
        posto = _fala_do_posto(frase, *([em_volta] if em_volta else []))
        escala = _ESCALA.search(frase)
        if eram <= vale[0] or posto is False or (escala and not semana):
            continue
        if posto and escala or posto and re.search(rf"(?<![\d,.]){vale[0]}\s*(?:\([^)]*\)\s*)?h(?:oras?|s)?\b", frase) and semana:          # a frase que já diz o limite fala dele, e não de um posto só
            posto = None
        dentro = f" ({extenso if not entre.strip(' ()').isdigit() else certo})" if entre else ""
        saem.append(Achado(m.start(qual), m.end(), semana, eram, f"{certo if n.isdigit() else extenso}{dentro}{texto[m.end(qual) + len(entre):m.end()]}", posto, conta or bool(_CONTA.search(linha)), frase, linha))
    # "Jornada de 44 horas semanais. São 220 horas por mês.": a frase que não diz de quem fala segue a do lado, quando ela diz as horas do outro jeito
    return [replace(x, posto=True) if x.posto is None and any(y.posto and y.linha == x.linha and y.semana != x.semana for y in saem) and not _POSTO.search(x.frase) else x for x in saem]


def _na_parte(parte: Mapping[str, Any], dia: date) -> list[Achado]:
    """O mesmo, no texto e em cada célula dos quadros da parte."""
    saem = _achados(parte.get("texto") or "", dia)
    for i, q in enumerate(parte.get("quadros") or []):
        cabeca = [str(x) for x in q.get("cabeca") or []]
        for j, linha in enumerate(q.get("linhas") or []):
            dita = " | ".join(str(x) for x in linha)
            conta = any(_COLUNA_DE_VALOR.search(cabeca[c]) and re.search(r"\d", str(x)) for c, x in enumerate(linha) if c < len(cabeca))
            for c, x in enumerate(linha):
                if isinstance(x, str):
                    saem += [replace(a, quadro=(i, j, c)) for a in _achados(x, dia, f"{cabeca[c] if c < len(cabeca) else ''} | {dita}".strip(" |"), conta)]
    return saem


def _certos(achados: Sequence[Achado]) -> list[Achado]:
    """Os que o sistema pode trocar no texto que ele mesmo escreveu: o posto com certeza e sem conta em reais. A semana e o mês mudam juntos, ou nenhum dos dois muda."""
    saem = [a for a in achados if a.posto and not a.conta]
    return saem if len(saem) == len(achados) or len({a.semana for a in achados}) < 2 else []


def _com(texto: str, achados: Sequence[Achado]) -> str:
    for a in sorted(achados, key=lambda a: a.inicio, reverse=True):
        texto = texto[:a.inicio] + a.novo + texto[a.fim:]
    return texto


def trocar(texto: str, dia: date) -> tuple[str, int]:
    """(o texto do sistema com a jornada no limite, a maior jornada que ele dizia). Sem nada a trocar, o texto volta igual, e a jornada é zero."""
    certos = _certos(_achados(texto, dia))
    return _com(texto, certos), max((a.eram for a in certos), default=0)


def _o_limite(dia: date) -> str:
    vale = limite(dia)
    assert vale is not None
    adiante = [f", e a {n} a partir de {de:%d/%m/%Y}" for de, n, _ in LIMITES if de > dia]
    return f"até {vale[0]} horas desde {next(de for de, n, _ in LIMITES if n == vale[0]):%d/%m/%Y}{''.join(adiante)} ({NORMA})"


def aviso(dizia: int, dia: date, quem: str = "O pedido") -> dict[str, str]:
    vale = limite(dia)
    assert vale is not None
    return {"trecho": f"{vale[0]} horas", "porque": f"{quem} dizia {dizia} horas por semana. A jornada vai {_o_limite(dia)}."}


_REFAZER = "Confira: refaça a conta desta linha"


def _da_conta(a: Achado, dia: date) -> dict[str, str]:
    """O aviso próprio da linha com valor em reais: o número dela fica, porque a conta foi feita com ele."""
    usa = f"{a.eram} horas por semana" if a.semana else f"{a.eram * SEMANAS_DO_MES} horas por mês, que são {a.eram} por semana"
    return {"trecho": a.linha[:300], "porque": f"{_REFAZER}{'' if a.posto else ', se ela fala da jornada de um empregado'}. Ela usa {usa}, e a jornada vai {_o_limite(dia)}. O número ficou como estava."}


def na_compra(compra: Mapping[str, Any], dia: date) -> tuple[dict[str, Any], int]:
    """(a compra como a pessoa escreveu, a maior jornada de posto de trabalho acima do limite que o pedido diz). O pedido é dela, e o sistema nunca o muda, nem na leitura do redator."""
    def textos(valor: Any) -> Iterator[str]:
        if isinstance(valor, str):
            yield valor
        elif isinstance(valor, (Mapping, list)):
            for v in valor.values() if isinstance(valor, Mapping) else valor:
                yield from textos(v)
    return dict(compra), max((a.eram for campo in ("titulo", "itens", "pedido", "objeto") for t in textos(compra.get(campo)) for a in _achados(t, dia) if a.posto), default=0)


def na_parte(parte: Mapping[str, Any], dia: date, dizia: int = 0, da_pessoa: bool = False) -> dict[str, Any]:
    """A parte como ela vai ao banco. No texto do sistema, o posto com certeza sai no limite. No texto da pessoa (`da_pessoa`) nenhum número muda: a página pergunta (`a_trocar`).
    `dizia` é a jornada que o pedido dizia: a parte que fala da jornada leva o aviso, mesmo que o texto dela já tenha nascido certo."""
    vale, achados = limite(dia), _na_parte(parte, dia)
    if vale is None:
        return dict(parte)
    certos, quadros = [] if da_pessoa else _certos(achados), parte.get("quadros") or []
    texto = _com(parte.get("texto") or "", [a for a in certos if a.quadro is None])
    if celulas := {a.quadro for a in certos if a.quadro}:
        quadros = copy.deepcopy(list(quadros))
        for i, j, c in celulas:
            quadros[i]["linhas"][j][c] = _com(quadros[i]["linhas"][j][c], [a for a in certos if a.quadro == (i, j, c)])
    junto, no_mes = f"{texto} {quadros}", f"{vale[0] * SEMANAS_DO_MES} horas"
    diz_o_limite = re.search(rf"(?<![\d,.])(?:{vale[0]}|{vale[0] * SEMANAS_DO_MES})\s*(?:\([^)]*\)\s*)?h(?:oras?|s)?\b", junto)
    # os avisos da jornada que já não valem para este texto saem, e os da conta se escrevem de novo
    avisos = [a for a in parte.get("avisos") or [] if NORMA not in str(a.get("porque")) or (diz_o_limite and _REFAZER not in str(a.get("porque")))]
    eram = max((a.eram for a in certos), default=0)
    if (eram or (dizia and not da_pessoa and diz_o_limite)) and not any(NORMA in str(a.get("porque")) for a in avisos):
        dito = aviso(dizia or eram, dia, "O pedido" if dizia else "O texto")
        avisos.append({**dito, "trecho": no_mes} if dito["trecho"] not in junto and no_mes in junto else dito)          # o trecho é o que está escrito na parte
    avisos += {a.linha: _da_conta(a, dia) for a in achados if a.conta}.values()
    return {**parte, "texto": texto if parte.get("texto") else parte.get("texto"), "quadros": quadros, "avisos": avisos}


def a_trocar(partes: Sequence[Mapping[str, Any]], dia: date, certas: Collection[tuple[str, int, str]] = ()) -> list[dict[str, Any]]:
    """O que a página pergunta, no formato de ficha_guardada.a_trocar: cada jornada acima do limite que ficou no texto, com a norma. A do posto com certeza vem escolhida, a que não diz de quem
    fala vem sem escolha, e a linha com valor em reais não vem, porque ali é preciso refazer a conta. A semana e o mês da mesma linha são uma escolha só. `certas` é o que alguém já disse que está certo."""
    vale, saem = limite(dia), []
    for p in partes if vale else ():
        juntos: dict[Any, list[Achado]] = {}
        for a in _na_parte(p, dia):
            if not a.conta and (CHAVE, p["ordem"], a.linha) not in certas:
                juntos.setdefault((a.quadro, a.linha), []).append(a)
        for (quadro, linha), todos in juntos.items():
            for grupo in [todos] if len({a.semana for a in todos}) == 2 else [[a] for a in todos]:
                t = (p.get("texto") or "") if quadro is None else p["quadros"][quadro[0]]["linhas"][quadro[1]][quadro[2]]
                inicio, fim = min(a.inicio for a in grupo), max(a.fim for a in grupo)
                de, ate = t.rfind("\n", 0, inicio) + 1, (t + "\n").find("\n", fim)
                no_mes = f", ou {vale[0] * SEMANAS_DO_MES} por mês" if any(not a.semana for a in grupo) else ""
                saem.append({"chave": CHAVE, "nome": NOME, "agora": f"{vale[0]} horas por semana{no_mes}", "ordem": p["ordem"], "tabela": "" if quadro is None else linha, "valor": t[inicio:fim],
                             "antes": ("…" if inicio - de > 220 else "") + t[max(de, inicio - 220):inicio], "depois": t[fim:min(ate, fim + 220)] + ("…" if ate - fim > 220 else ""),
                             "novo": _com(t[inicio:fim], [replace(a, inicio=a.inicio - inicio, fim=a.fim - inicio) for a in grupo]), "certo": all(a.posto for a in grupo), "frase": linha,
                             "lugar": [quadro and list(quadro), inicio, fim], "porque": f"porque a jornada de cada empregado vai {_o_limite(dia)}"})
    return saem
