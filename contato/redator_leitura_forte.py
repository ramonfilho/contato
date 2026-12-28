"""A leitura forte do documento pronto: o modelo maior lê o documento inteiro com a lei e a ficha ao lado, e um programa troca só os trechos errados. Fica no lugar da releitura barata do fim.

Nasce DESLIGADA, porque custa dinheiro por compra: só roda com CONTATO_REDATOR_LEITURA_FORTE em "1" (contato/lambdas/redator.py), e uma vez por versão do documento.
Entrada: a Redacao (contato/redator.py) com todas as partes prontas. O estudo é lido sozinho, antes de ir para aprovação. O termo é lido com o estudo aprovado ao lado, e só o termo muda.
Processamento:
1. a parte fixa da pergunta (redator_instrucoes/leitura_forte.md e a lei que toda compra abre, leitura_forte_lei.md) vai primeiro, igual em toda compra, para o serviço guardá-la;
2. o modelo devolve cada erro com o trecho exato, o porquê e o texto novo (ler_resposta). O que só a prefeitura sabe vira campo em aberto com a pergunta, e a sugestão só fica com fonte;
3. o programa troca o trecho que aparece uma vez só (recusa diz por que não troca). A troca que apaga uma citação de lei, traz número sem origem ou mexe no texto fixo não entra.
   Cada problema entra em todos os lugares dele ou em nenhum (_fechar). O quadro de requisitos técnicos sai da ficha: a troca numa célula dele muda o requisito na ficha, e o termo já nasce com ele;
4. a parte que a pessoa corrigiu, ou corrigiu enquanto o modelo lia, não é trocada: o apontamento vira aviso para ela (documentos_do_processo.gravar_parte, `lido`);
5. a segunda leitura vê só os trechos trocados e o que eles tocam, e aponta só o que a troca criou. O trecho que ninguém achou tem nela uma chance de ser citado certo. São no máximo VOLTAS.
   O problema que ela aponta e não se conserta desfaz a troca que o criou.
Saída: as partes trocadas, e o que entra no resumo. O que falhar levanta erro, e quem chama (redator_fim.conferir) faz a conferência de hoje.
Como se prova: tests/test_leitura_forte.py. A medida está em docs/mudancas/leitor-forte-2026-12-28.md."""
from __future__ import annotations

import ast
import hashlib
import json
import operator
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from contato import redator_conferencia as conferencia
from contato import redator_leitura, redator_trechos
from contato.redator_ficha import CORRIGIDO, DA_LEITURA
from contato.redator_palavras import FALTA

TAREFA, VOLTAS = "redacao_leitura_forte", 2
SEGUNDOS_DA_LEITURA, SEGUNDOS_DA_VOLTA, RESERVA = 200, 120, 240          # a reserva é o tempo da conferência de hoje, se a leitura falhar, e de fechar a rodada
PERGUNTA, NO_MAXIMO_POR_VOLTA = "Pergunta à secretaria:", 60
INSTRUCOES = Path(__file__).with_name("redator_instrucoes")
_NUMERO = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?")
_UNIDADES = "dia mes hora ano semana minuto parcela entrega unidade quilograma litro metro caixa pacote saco".split()
_ARTIGO = re.compile(r"\barts?\. ?\d+[ºo]?(?:, ?§ ?\d+º?|, ?[IVX]+\b)*")
_LEI = re.compile(r"(Lei Complementar|Decreto-Lei|Lei|Decreto)( municipal)?\b[^\d;]{0,40}?(\d[\d.]*)\s*/\s*(\d{4})")
_FONTE = re.compile(r"(?i)\bart(?:igos?|s)?\.?\s*\d|\b(?:lei|decreto)\b[^.;]{0,40}\d{2}|\bcompra\b[^.;]{0,40}\d+\s*/\s*\d{4}|\bprocesso\b[^.;]{0,30}\d|\bservidor|\brespond|\bpedido\b")
_OP = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
SEGUNDA = ("Esta é a segunda e última volta. Um programa trocou os trechos abaixo. Leia só eles e o que eles tocam. Aponte só o que uma destas trocas criou: contradição com outra cláusula, conta ou prazo que "
           "deixou de fechar, frase que não encaixa mais. Em \"n\" ponha o número da troca que criou o problema, e em \"l\" todos os lugares dele: o que não se conserta por inteiro desfaz a troca. "
           "Não procure outros problemas. Se nada foi criado, devolva a lista vazia, no mesmo JSON.")
AINDA = "Estes lugares ainda dizem o valor que a troca tirou. Se falam do mesmo fato, conserte cada um, com o número da troca em \"n\". Se falam de outro fato, deixe como estão."
SEM_LUGAR = ("O programa não achou estes trechos no documento, ou achou mais de um igual. Cite de novo cada um que ainda vale, copiado letra por letra dos parágrafos abaixo, com o número dele em \"n\" e com tudo o que o problema tinha.")
REQUISITOS, CAMPOS_DO_REQUISITO = "Requisitos técnicos", ("exigencia", "medida", "confere", "origem")          # as colunas do quadro que redator._tabelas monta com a ficha
LETRAS_DO_ARTIGO = 6_000
IGUAL, OUTRO_LUGAR, DESFEITA = "o texto novo é igual ao trecho", "outro lugar do mesmo problema não pode ser trocado", "a troca criava uma contradição que o programa não conserta"
GRAVIDADES = {3: "alta", 2: "média", 1: "baixa"}
_MEDIDA = re.compile(r"\d[\d.,]*(?:\s+(?:a|e|até)\s+\d[\d.,]*)?\s*(?:%|(?:(?:mg|g)/kg|kg|mg|g|km|cm|mm|m|ml|quilogramas?|metros?|litros?|minutos?|horas?|dias?|semanas?|m[eê]s(?:es)?|anos?|unidades?|parcelas?|entregas?|vezes)\b(?:\s+(?:úteis|corridos))?)", re.IGNORECASE)
_GRAVIDADE = re.compile(r" Gravidade: (alta|média|baixa)\.$")


class LeituraIlegivel(ValueError):
    """O modelo respondeu fora do JSON combinado."""


@dataclass
class Achado:
    trecho: str
    novo: str
    porque: str
    classe: str = ""
    pergunta: str = ""
    sugere: str = ""
    fonte: str = ""
    contas: list[Any] = field(default_factory=list)
    exige: str = ""
    citacao_errada: bool = False
    recusa: str = ""
    trocado: bool = False
    parte: Any = None
    grupo: int = 0                         # o problema a que este lugar pertence
    de: int = 0                            # na segunda leitura, o problema cuja troca criou este
    perguntas: list[str] = field(default_factory=list)          # uma para cada campo que o conserto abre, na ordem
    gravidade: int = 2
    no_estudo: list[str] = field(default_factory=list)          # os trechos do estudo aprovado com o mesmo erro
    linha: str = ""                        # a linha do quadro, quando o modelo a copiou inteira
    refaz: int = 0                         # o problema da primeira leitura cujo trecho não foi achado, e que este cita de novo


@lru_cache(maxsize=1)
def lei_de_toda_compra() -> str:
    return INSTRUCOES.joinpath("leitura_forte_lei.md").read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def sistema() -> str:
    """A parte fixa, igual letra por letra em toda compra e nos dois documentos: é ela que o serviço guarda e cobra a um décimo do preço."""
    return INSTRUCOES.joinpath("leitura_forte.md").read_text(encoding="utf-8") + "\n<lei_que_toda_compra_abre>\n" + lei_de_toda_compra() + "\n</lei_que_toda_compra_abre>"


def _bloco(nome: str, texto: str) -> str:
    return f"<{nome}>\n{texto}\n</{nome}>\n"


def _json(x: Any) -> str:
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), default=str)


def em_texto(partes: Sequence[Any]) -> str:
    saem = []
    for p in partes:
        tabelas = ["Tabela: " + q["titulo"] + "\n" + "\n".join(" | ".join(str(c) for c in l) for l in [q["cabeca"], *q["linhas"]]) for q in p.quadros]
        saem.append("\n".join([f"PARTE {p.ordem}. {p.titulo}", p.texto, *tabelas]))
    return "\n\n".join(saem)


def chave_da_lei(tipo: str, municipal: str, numero: str, ano: str) -> str:
    return "-".join([tipo.lower().replace(" ", "-"), *(["contagem"] if municipal else []), numero.replace(".", ""), ano])


def citados(texto: str) -> dict[str, list[str]]:
    """{norma: os artigos} que o texto cita, menos os que a parte fixa já traz."""
    comum, saem = lei_de_toda_compra(), {}
    for frase in re.split(r"(?<=[.;:])\s+(?=[A-ZÀ-Ú])|\n", texto):
        leis = [(m.start(), chave_da_lei(m[1], m[2] or "", m[3], m[4])) for m in _LEI.finditer(frase)]
        for a in re.finditer(r"\barts?\. ?(\d+)", frase):
            lei = next((l for onde, l in leis if onde > a.start()), leis[-1][1] if leis else "lei-14133-2021")
            if not (lei == "lei-14133-2021" and re.search(rf"(?m)^Art\. {a[1]}\b", comum)) and a[1] not in saem.setdefault(lei, []):
                saem[lei].append(a[1])
    return {l: a[:20] for l, a in saem.items() if a}


def artigo_inteiro(texto: str) -> str:
    """O artigo inteiro. O que passa de LETRAS_DO_ARTIGO sai cortado no fim de uma frase, e diz que foi cortado."""
    corrido = re.sub(r"\s+", " ", texto).strip()
    if len(corrido) <= LETRAS_DO_ARTIGO:
        return corrido
    fim = max(corrido.rfind(x, 0, LETRAS_DO_ARTIGO) for x in ("; ", ". ", ": ")) + 1 or LETRAS_DO_ARTIGO
    return f"{corrido[:fim]} [o sistema cortou o artigo aqui: ele tem {len(corrido)} letras, e o resto dele não está nesta leitura]"


def lei_da_compra(r: Any, texto: str) -> str:
    """O texto dos artigos que o documento cita. A norma que o banco não tem sai dita como tal, para o leitor não supor."""
    saem = []
    for lei, artigos in citados(texto).items():
        try:
            for x in (r.abrir_lei(lei, artigos) if r.abrir_lei else []) or []:
                saem.append(f"{x['nome']}, art. {x['artigo']}: {artigo_inteiro(x['texto'])}")
        except Exception:          # sem o texto da norma a leitura segue, e o artigo que não veio não é erro por isso
            saem.append(f"{lei}: o sistema não tem o texto desta norma.")
    return "\n".join(saem)


def estudo_aprovado(r: Any) -> str:
    """O estudo com as tabelas. Quem escreve o termo continua com o texto corrido (r.estudo)."""
    return getattr(r, "estudo_com_tabelas", None) or r.estudo or ""


def entrada(r: Any, partes: Sequence[Any], lei: str) -> str:
    """O que muda de uma compra para a outra, sempre depois da parte fixa."""
    termo = r.tipo == "termo_de_referencia"
    pedido = {k: v for k, v in r.compra.items() if k not in ("precos", "preliminar", "documentos", "equipe_guardada")}
    ficha = {"regras": r.ficha.get("regras"), "decisoes": r.ficha.get("decide"), "precos": r.compra.get("precos"), "pesquisa_preliminar": r.compra.get("preliminar")}
    return "".join([_bloco("lei_que_esta_compra_abre", lei), _bloco("pedido_e_respostas_do_servidor", _json(pedido)), _bloco("ficha_da_compra", "\n".join(f"{k}: {_json(v)}" for k, v in ficha.items())),
                    *([_bloco("estudo_aprovado", estudo_aprovado(r))] if termo else []), _bloco("termo" if termo else "estudo", em_texto(partes)),
                    "Leia o termo inteiro, com o estudo aprovado ao lado, e responda com o JSON." if termo else "Leia o estudo inteiro e responda com o JSON."])


def _em_celulas(trecho: str, novo: str) -> list[tuple[str, str, str]]:
    """A linha do quadro copiada com as barras vira uma troca por célula que mudou: (trecho, texto novo, a linha)."""
    a, b = [c.strip() for c in trecho.split(" | ")], [c.strip() for c in novo.split(" | ")]
    return [(x, y, trecho) for x, y in zip(a, b, strict=True) if x != y] if len(a) == len(b) > 1 and a != b else [(trecho, novo, "")]


def ler_resposta(texto: str) -> list[Achado]:
    try:
        dito = json.JSONDecoder(strict=False).decode(texto[texto.index("{"):texto.rindex("}") + 1])["p"]
        saem: list[Achado] = []
        for n, p in enumerate(dito, 1):
            if len(saem) >= NO_MAXIMO_POR_VOLTA:          # o problema entra com todos os lugares dele ou não entra
                break
            perguntas = [str(x).strip() for x in (p["g"] if isinstance(p.get("g"), list) else [p.get("g")]) if x and str(x).strip()]
            lugares = []
            for l in p.get("l") or []:
                l = [str(x) for x in l if x is not None]
                l = l[1:] if len(l) > 2 and l[0] in ("E", "T") else l
                if l and l[0].strip():
                    lugares += _em_celulas(l[0], l[1] if len(l) > 1 else "")
            de_cada = dict(zip(dict.fromkeys(c for _, novo, _ in lugares for c in FALTA.findall(novo)), perguntas))          # a primeira pergunta é do primeiro campo que o conserto abre, e assim por diante
            passada, grave = (int(x) if str(x).strip().isdigit() else 0 for x in (p.get("n"), p.get("s")))
            for trecho, novo, linha in lugares:          # o lugar que só acompanha o campo aberto noutro não leva a pergunta
                dele = [de_cada.get(c, "") for c in dict.fromkeys(FALTA.findall(novo))] if perguntas and "[FALTA:" in novo else [] if de_cada else perguntas
                saem.append(Achado(trecho, novo, str(p.get("q") or ""), str(p.get("c") or ""), " ".join(dele).strip() or (perguntas[0] if dele else ""), str(p.get("r") or ""), str(p.get("f") or ""), list(p.get("k") or []), str(p.get("a") or ""), bool(p.get("z")),
                                   grupo=n, de=passada, perguntas=dele, gravidade=min(max(grave or 2, 1), 3), no_estudo=[str(x) for x in p.get("e") or [] if str(x).strip()], linha=linha))
    except (ValueError, KeyError, TypeError, AttributeError) as erro:
        raise LeituraIlegivel(f"a leitura forte devolveu fora do formato: {type(erro).__name__}") from None
    return saem


def _valor(x: str) -> str:
    milhar = "," in x or re.fullmatch(r"\d{1,3}(?:\.\d{3})+", x)
    return f"{float(x.replace('.', '').replace(',', '.') if milhar else x):.4f}"


def numeros(texto: str) -> set[tuple[str, str]]:
    """Cada número com a unidade que vem logo depois, para 5 dias não passar por 5%."""
    saem = set()
    for m in _NUMERO.finditer(texto):
        d = re.match(r"\s*(?:\([^)]*\)\s*)?(%|[a-zà-ú]+)", texto[m.end():m.end() + 60], re.I)
        u = "" if not d else d[1] if d[1] == "%" else re.sub(r"(es|s)$", "", d[1].lower().replace("ê", "e"))
        saem.add((_valor(m[0]), u if u == "%" or u in _UNIDADES else ""))
    return saem


def acha(texto: str, trecho: str) -> list[tuple[int, int]]:
    """O trecho igual, e só se não houver, o mesmo com espaço, quebra de linha ou aspas diferentes."""
    trecho = trecho.strip()
    if iguais := [(m.start(), m.end()) for m in re.finditer(re.escape(trecho), texto)]:
        return iguais
    padrao = r"\s+".join(re.sub(r"[\"“”']", "[\"“”']", re.escape(w)) for w in trecho.split())
    return [(m.start(), m.end()) for m in re.finditer(padrao, texto)] if padrao else []


def _campos(partes: Sequence[Any]) -> list[tuple[Any, tuple[int, ...], str]]:
    """Todo lugar que tem texto: o corpo de cada parte (onde vazio) e cada célula das tabelas (quadro, linha, coluna)."""
    return [c for p in partes for c in [(p, (), p.texto), *((p, (q, l, n), str(v)) for q, x in enumerate(p.quadros) for l, linha in enumerate(x["linhas"]) for n, v in enumerate(linha))]]


def _conta(expressao: str) -> float:
    def f(n: ast.AST) -> float:
        if isinstance(n, ast.Expression):
            return f(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.BinOp) and type(n.op) in _OP:
            return _OP[type(n.op)](f(n.left), f(n.right))
        raise ValueError(expressao)
    return f(ast.parse(expressao.replace(" ", "").replace("x", "*").replace("×", "*"), mode="eval"))


def _citacoes(texto: str) -> set[str]:
    return {re.sub(r"\s+", " ", x.lower()) for x in _ARTIGO.findall(texto)}


@dataclass
class Fontes:
    """O que um texto novo pode dizer."""
    numeros: set[tuple[str, str]]
    da_lei: set[tuple[str, str]]
    fatos: Any
    so_dela: Any
    da_pessoa: set[int]                    # as partes que a pessoa corrigiu: nada nelas é trocado
    decide: dict[str, Any] = field(default_factory=dict)          # a ficha, que muda junto com o quadro que sai dela
    regras: dict[str, Any] = field(default_factory=dict)
    estudo: str = ""


def _onde(partes: Sequence[Any], x: Achado) -> list[tuple[Any, tuple[int, ...], str, int, int]]:
    """Cada lugar em que o trecho está. Com a linha do quadro citada, só valem as células dela."""
    saem = [(p, lugar, texto, a, b) for p, lugar, texto in _campos(partes) for a, b in acha(texto, x.trecho)]
    return [z for z in saem if z[1] and acha(" | ".join(str(c) for c in z[0].quadros[z[1][0]]["linhas"][z[1][1]]), x.linha)] if x.linha else saem


def _requisito(decide: Mapping[str, Any], p: Any, lugar: tuple[int, ...]) -> dict[str, Any] | None:
    """O requisito da ficha de onde sai esta linha do quadro. O que a pessoa corrigiu não muda."""
    if not lugar or not p.quadros[lugar[0]]["titulo"].startswith(REQUISITOS) or lugar[2] >= len(CAMPOS_DO_REQUISITO):
        return None
    nome = conferencia.simples(str(p.quadros[lugar[0]]["linhas"][lugar[1]][0]))
    r = next((r for r in decide.get("requisitos") or [] if conferencia.simples(r["exigencia"]) == nome), None)
    return None if r is None or str(r.get("origem") or "").startswith(CORRIGIDO) else r


def _regra(regras: Mapping[str, Any], velho: str, novo: str, assunto: str) -> tuple[str, str, str] | None:
    """A regra da ficha cujo valor a troca muda: (a chave, o valor de antes, o de agora). O assunto é o da frase, porque 24 horas pode ser o prazo de duas coisas."""
    dele, saem = redator_trechos.raizes(assunto), []
    for k, r in regras.items():
        valor, campos = str(r.get("valor") or ""), FALTA.findall(novo)
        if not valor or velho.count(valor) != 1 or valor in novo or str(r.get("origem") or "").startswith(CORRIGIDO):
            continue
        antes, depois = velho.split(valor)
        agora = campos[0] if len(campos) == 1 else novo[len(antes):len(novo) - len(depois)] if novo.startswith(antes) and novo.endswith(depois) else ""
        juntas = len(dele.intersection(redator_trechos.raizes(r.get("texto") or "")))
        if agora.strip() and juntas >= 3:
            saem.append((juntas, k, valor, agora.strip()))
    return max(saem)[1:] if saem else None


def _frase_fixa(p: Any, lugar: tuple[int, ...], velho: str) -> str:
    """A frase da prefeitura em que o trecho está, ou vazio."""
    return "" if lugar else next((fr.texto for fr in redator_leitura.frases([p]) if fr.fixa and fr.paragrafo and (velho in fr.texto or fr.texto in velho)), "")


def recusa(x: Achado, partes: Sequence[Any], f: Fontes) -> str:
    """Por que este conserto não entra, ou vazio quando pode entrar. Guarda em x.parte onde o trecho está."""
    onde = _onde(partes, x)
    if len(onde) != 1:
        return f"o trecho aparece {len(onde)} vezes no documento"
    p, lugar, texto, a, b = onde[0]
    x.parte, velho, nova = p, texto[a:b], x.novo.strip()
    if p.ordem in f.da_pessoa:
        return "a pessoa corrigiu esta parte"
    if nova == velho.strip():
        return IGUAL
    fixa = _frase_fixa(p, lugar, velho)
    if (lugar and p.quadros[lugar[0]]["titulo"].startswith(redator_leitura.DO_PROGRAMA) and _requisito(f.decide, p, lugar) is None) or (fixa and not _regra(f.regras, velho, nova, fixa)):
        return "é texto que o programa monta ou que a prefeitura fixou"
    if dele := [e for e in x.no_estudo if acha(f.estudo, e)]:
        return f"o estudo aprovado diz o mesmo, e ele não muda: {dele[0][:80]}"
    if x.pergunta and "[FALTA:" not in nova:
        return "pergunta sem o campo em aberto no texto"
    if len(FALTA.findall(nova)) > len(FALTA.findall(velho)) and not x.pergunta:
        return "campo em aberto sem a pergunta"
    if not nova and x.exige.strip():
        return "tira um trecho que a lei exige"
    if falta := [c for c in re.findall(r"(?m)^\s*(\d+(?:\.\d+)+)\.?\s", velho) if c not in re.findall(r"(?m)^\s*(\d+(?:\.\d+)+)\.?\s", nova)]:
        return f"some o número da cláusula {falta[0]}"
    if not x.citacao_errada:
        resto = "\n".join(texto[:a] + nova + texto[b:] if (q, l) == (p, lugar) else t for q, l, t in _campos(partes))
        if some := sorted(_citacoes(velho) - _citacoes(resto)):
            return f"some do documento a citação {some[0]}"
    certos = set()
    for c in x.contas:
        try:
            feito, dito = _conta(str(c[0])), float(_valor(re.sub(r"[^\d.,]", "", str(c[1]))))
        except (ValueError, IndexError, SyntaxError, ZeroDivisionError, TypeError):
            continue
        if abs(feito - dito) > max(0.011, abs(feito) * 0.0006):
            return f"a conta não fecha: {c[0]} dá {feito:.2f}, e o texto diz {c[1]}"
        certos.add(f"{dito:.4f}")
    cita = re.search(r"(?i)\bart|lei|decreto", x.fonte + nova)
    if fora := sorted(n for n in numeros(FALTA.sub(" ", nova)) if n not in f.numeros and n[0] not in certos and not (n in f.da_lei and cita)):
        return "número sem origem no texto novo: " + ", ".join(f"{float(v):g} {u}".strip() for v, u in fora)
    antes = {q.trecho for q in conferencia.problemas(velho, f.fatos, f.so_dela)}
    if ruins := [q for q in conferencia.problemas(nova, f.fatos, f.so_dela) if q.trecho not in antes and q.trecho not in x.fonte and not (q.tipo == "numero" and re.search(r"\d", q.trecho))]:          # o número já passou pela regra de cima
        return f"{ruins[0].porque}: {ruins[0].trecho}"
    return ""


def sugestao(x: Achado, f: Fontes) -> str:
    """A resposta sugerida, só com fonte dita e com número que está nela. Sem fonte, a pergunta sai sozinha: na prova de 28/12/2026, aceitar sugestão sem fonte levou os erros de 15 para 29."""
    boa = x.sugere.strip() and _FONTE.search(x.fonte) and not any(n not in f.numeros and n not in f.da_lei for n in numeros(x.sugere))
    return f" Sugestão do sistema: {x.sugere.strip(' .')}. Fonte: {x.fonte.strip(' .')}." if boa else ""


def sobras(partes: Sequence[Any], trocas: Sequence[Achado]) -> list[tuple[int, str]]:
    """Onde o quadro de requisitos e o texto passaram a dizer diferente: (o problema, a linha ou a frase que ainda diz a medida que a troca tirou). Só conta quem fala do mesmo requisito."""
    saem, raizes = [], redator_trechos.raizes
    linhas = [l for p in partes for q in p.quadros if q["titulo"].startswith(REQUISITOS) for l in q["linhas"]]
    for g in dict.fromkeys(x.grupo for x in trocas):
        dele = [x for x in trocas if x.grupo == g]
        saiu = {m[0].strip() for x in dele for m in _MEDIDA.finditer(x.trecho) if not acha(x.novo, m[0].strip())}
        fala = raizes(" ".join(f"{x.linha} {x.trecho} {x.novo} {x.porque}" for x in dele))
        for l in linhas if saiu else ():
            nome = raizes(str(l[0]))
            if not nome or len(nome.intersection(fala)) * 2 < len(nome):
                continue
            ditas = [" | ".join(str(c) for c in l), *(t for p in partes for t in re.split(r"(?<=[.;])\s+|\n", p.texto) if nome <= raizes(t))]
            saem += [(g, t) for t in ditas if any(acha(t, v) for v in saiu) and (g, t) not in saem]
    return saem


def _muda_a_ficha(f: Fontes, r: dict[str, Any], linha: list[Any], coluna: int, texto: str) -> None:
    """O fato muda no requisito da ficha, e a linha do quadro sai dele. A medida nova não fica com a origem da antiga."""
    era, campo = str(r.get("medida") or ""), CAMPOS_DO_REQUISITO[coluna]
    assunto = f"{r['exigencia']} {era}"
    r[campo] = linha[coluna] = texto
    if campo == "medida":
        if conferencia.simples(era) not in conferencia.simples(texto):
            r["origem"] = "resposta da secretaria" if FALTA.search(texto) else "condição fixada neste estudo" if len(linha) == len(CAMPOS_DO_REQUISITO) else "condição fixada no termo de referência"
            linha[3:4] = [r["origem"]] if len(linha) == len(CAMPOS_DO_REQUISITO) else []
        _muda_a_regra(f, era, texto, assunto)


def _muda_a_regra(f: Fontes, velho: str, novo: str, assunto: str) -> None:
    """O mesmo prazo também mora na regra de onde sai a frase da prefeitura."""
    if tem := _regra(f.regras, velho, novo, assunto):
        k, valor, agora = tem
        f.regras[k] = {**f.regras[k], "valor": agora, "texto": f.regras[k]["texto"].replace(valor, agora, 1), "origem": DA_LEITURA}


def regras_da_leitura(ficha: Mapping[str, Any]) -> dict[str, Any]:
    """As regras que a leitura forte mudou. Elas valem por cima das que o programa monta de novo com o pedido."""
    return {k: r for k, r in (ficha.get("regras") or {}).items() if r.get("origem") == DA_LEITURA}


def _aplicar(partes: Sequence[Any], achados: Sequence[Achado], f: Fontes) -> list[Achado]:
    """Na memória: cada problema muda em todos os lugares dele, no texto, no quadro e na ficha de onde o quadro sai, ou não muda em nenhum."""
    grupos: dict[int, list[Achado]] = {}
    por_campo: dict[tuple[int, tuple[int, ...]], list[tuple[int, int, str, Achado]]] = {}
    for x in achados:
        x.trocado, x.recusa = False, recusa(x, partes, f)
        grupos.setdefault(x.grupo, []).append(x)
    regras_mudam: list[tuple[str, str, str]] = []
    for g in grupos.values():
        vale, marcas, fixas = [x for x in g if x.recusa != IGUAL], [], []
        for x in (x for x in vale if not x.recusa):
            p, lugar, texto, a, b = _onde(partes, x)[0]
            novo = x.novo.strip()
            if fixa := _frase_fixa(p, lugar, texto[a:b]):          # na frase da prefeitura só o valor muda
                _, valor, agora = _regra(f.regras, texto[a:b], novo, fixa) or ("", "", "")
                novo = texto[a:b].replace(valor, agora)
                fixas.append((texto[a:b], novo, fixa))
            campo = (p.ordem, lugar)
            if any(a < d and c < b for c, d, *_ in [*por_campo.get(campo, []), *(m for onde, m in marcas if onde == campo)]):
                x.recusa = "o trecho já foi trocado por outro conserto"
            marcas.append((campo, (a, b, novo, x)))
        if any(x.recusa for x in vale):
            for x in vale:
                x.recusa = x.recusa or OUTRO_LUGAR
            continue
        regras_mudam += fixas
        for campo, marca in marcas:
            por_campo.setdefault(campo, []).append(marca)
    donos = {(p.ordem, lugar): _requisito(f.decide, p, lugar) for p in partes for ordem, lugar in por_campo if ordem == p.ordem and lugar}
    for p in partes:
        quadros, novos = json.loads(json.dumps(p.quadros)), []
        for campo, fila in por_campo.items():
            lugar = campo[1]
            if campo[0] != p.ordem:
                continue
            texto = p.texto if not lugar else str(quadros[lugar[0]]["linhas"][lugar[1]][lugar[2]])
            for a, b, novo, x in sorted(fila, key=lambda z: -z[0]):
                texto, x.novo, x.trocado = texto[:a] + novo + texto[b:], novo, True
                novos += [y for y in _aviso_da_troca(x, f) if y not in [*p.avisos, *novos]]
            if not lugar:
                p.texto = re.sub(r"\n{3,}", "\n\n", texto).strip()
            elif dono := donos[campo]:
                _muda_a_ficha(f, dono, quadros[lugar[0]]["linhas"][lugar[1]], lugar[2], texto)
            else:
                quadros[lugar[0]]["linhas"][lugar[1]][lugar[2]] = texto
        p.quadros, p.avisos = quadros, [*p.avisos, *novos]
    for velho, novo, fixa in regras_mudam:
        _muda_a_regra(f, velho, novo, fixa)
    return [x for x in achados if x.trocado]


def _levar(r: Any, partes: Sequence[Any], f: Fontes, foto: dict[str, Any], trocas: Sequence[Achado]) -> bool:
    """Leva ao banco a ficha e depois cada parte que mudou. A parte que a pessoa mudou enquanto o modelo lia volta como ela deixou, com o apontamento ao lado, e aí volta False."""
    ficha = json.dumps([f.decide, f.regras], ensure_ascii=False, default=str)
    if ficha != foto["ficha_gravada"]:
        nova = {"regras": f.regras, "decide": f.decide}
        if guardar := getattr(r, "guardar_ficha", None):
            guardar(json.loads(json.dumps(nova, default=str)))
        r.ficha, foto["ficha_gravada"] = {**r.ficha, **nova}, ficha
    for p in partes:
        agora = json.dumps([p.texto, p.quadros], ensure_ascii=False)
        if agora == foto["gravadas"][p.ordem] or p.ordem in f.da_pessoa:
            continue
        volta = r.trocar_no_banco(p, [_aviso_do_que_ficou(x) for x in trocas if x.parte is p]) if r.trocar_no_banco else r.gravar(p, p.exigencias) or {"gravada": True}
        if volta.get("gravada"):
            foto["gravadas"][p.ordem] = agora
            continue
        if volta.get("mudou"):
            foto["partes"][p.ordem] = (volta["texto"], json.dumps(volta["quadros"]), volta["avisos"])          # o que a pessoa escreveu fica
        f.da_pessoa.add(p.ordem)
        return False
    return True


def _foto(partes: Sequence[Any], f: Fontes) -> dict[str, Any]:
    """Como tudo estava antes da primeira troca."""
    ficha = json.dumps([f.decide, f.regras], ensure_ascii=False, default=str)
    return {"partes": {p.ordem: (p.texto, json.dumps(p.quadros), list(p.avisos)) for p in partes}, "ficha": ficha, "ficha_gravada": ficha, "gravadas": {p.ordem: json.dumps([p.texto, p.quadros], ensure_ascii=False) for p in partes}}


def _volta(partes: Sequence[Any], f: Fontes, foto: Mapping[str, Any]) -> None:
    f.decide, f.regras = json.loads(foto["ficha"])
    for p in partes:
        p.texto, quadros, avisos = foto["partes"][p.ordem]
        p.quadros, p.avisos = json.loads(quadros), list(avisos)


def _fechar(r: Any, partes: Sequence[Any], leituras: Sequence[Sequence[Achado]], f: Fontes, foto: dict[str, Any]) -> list[Achado]:
    """Refaz as trocas desde o começo até nenhum problema ficar pela metade, e só então leva ao banco. Sai inteira a troca que criou o que não se conserta, a que deixa o quadro e o texto
    dizendo diferente, e a que tocava uma parte que a pessoa mudou no meio. Cada volta tira pelo menos um problema, e por isso acaba."""
    desfeitas: set[int] = set()
    while True:
        _volta(partes, f, foto)
        trocas: list[Achado] = []
        for leitura in leituras:
            trocas += _aplicar(partes, [x for x in leitura if x.grupo not in desfeitas and x.de not in desfeitas], f)
        saem = {x.de for l in leituras for x in l if x.de and x.recusa and x.recusa != IGUAL} | {g for g, _ in sobras(partes, trocas)}
        if saem - desfeitas:
            desfeitas |= saem
            for x in (x for l in leituras for x in l if x.grupo in desfeitas or x.de in desfeitas):
                x.trocado, x.recusa = False, x.recusa or DESFEITA
            continue
        try:
            if _levar(r, partes, f, foto, trocas):
                break
        except BaseException:          # nada na memória fica diferente do que quem chama conhecia
            _volta(partes, f, foto)
            raise
    r.campos_da_leitura.update(c for x in trocas for c in FALTA.findall(x.novo))
    if r.trocar_no_banco:          # o apontamento na parte que ela já tinha corrigido também aparece para ela
        for p in partes:
            if dela := [_aviso_do_que_ficou(x) for l in leituras for x in l if x.parte is p and x.recusa == "a pessoa corrigiu esta parte"]:
                volta = r.trocar_no_banco(p, dela)
                p.avisos = volta.get("avisos", p.avisos)
    return trocas


def _por(r: Any, partes: Sequence[Any], achados: Sequence[Achado], f: Fontes) -> list[Achado]:
    """Uma leitura só: troca o que pode ser trocado por inteiro e leva ao banco."""
    return _fechar(r, partes, [achados], f, _foto(partes, f))


def _aviso_da_troca(x: Achado, f: Fontes) -> list[dict[str, str]]:
    """Cada campo que o conserto abre leva a pergunta dele."""
    if campos := list(dict.fromkeys(FALTA.findall(x.novo))) if x.pergunta else []:
        ditas = [*x.perguntas, *[""] * len(campos)]
        return [{"trecho": c[:300], "porque": f"{PERGUNTA} {ditas[n] or 'Informe: ' + c.strip('[]').removeprefix('FALTA:').strip(' .') + '.'}{sugestao(x, f) if n == 0 else ''}"} for n, c in enumerate(campos)]
    return [{"trecho": (x.novo.strip() or x.trecho)[:300], "porque": f"O sistema {'reescreveu' if x.novo.strip() else 'tirou'} este trecho na última leitura: {x.porque.strip(' .')}."}]


def _aviso_do_que_ficou(x: Achado) -> dict[str, str]:
    return {"trecho": x.trecho[:300], "porque": f"Confira: {x.porque.strip(' .')}. Gravidade: {GRAVIDADES[x.gravidade]}."}


def gravidade_do_aviso(aviso: Mapping[str, Any]) -> int:
    """A gravidade do que a leitura forte achou e não trocou, ou zero para os outros avisos."""
    m = _GRAVIDADE.search(aviso["porque"])
    return next(n for n, nome in GRAVIDADES.items() if nome == m[1]) if m else 0


def _tocados(partes: Sequence[Any], trocas: Sequence[Achado], estudo: str) -> str:
    """Os parágrafos que falam do mesmo assunto dos trechos trocados, no documento e no estudo aprovado."""
    raizes = [redator_trechos.raizes(x.trecho + " " + x.novo) for x in trocas]
    toca = lambda t: any(len(s & redator_trechos.raizes(t)) >= max(3, len(s) // 4) for s in raizes)          # noqa: E731
    donas = {x.parte.ordem for x in trocas}
    saem = [f"PARTE {p.ordem}. {p.titulo}\n{t}" for p in partes for t in em_texto([p]).split("\n")[1:] if t.strip() and (toca(t) or (p.ordem in donas and any(x.novo.strip()[:60] in t for x in trocas)))]
    saem += [f"ESTUDO APROVADO\n{t}" for t in re.split(r"\n+", estudo) if toca(t)] if estudo else []
    return "\n".join(saem)[:30_000]


def _parecidos(partes: Sequence[Any], achados: Sequence[Achado]) -> str:
    """Os parágrafos e as linhas de quadro mais perto de cada trecho que ninguém achou, para o modelo copiar o certo."""
    linhas, saem = [t for p in partes for t in em_texto([p]).split("\n")[1:] if t.strip()], []
    for x in achados:
        dele = redator_trechos.raizes(x.trecho)
        saem += sorted(linhas, key=lambda t: -len(dele.intersection(redator_trechos.raizes(t))))[:3]
    return "\n".join(dict.fromkeys(saem))[:12_000]


def _perguntar(r: Any, texto: str) -> str:
    """Uma chamada só, sem insistir: quem chama tem outro caminho. A resposta já paga desta mesma pergunta volta sem pagar de novo (contato/leis_obrigacoes.py, PERGUNTAS)."""
    chave = hashlib.sha256("\n".join([*r.modelo_da(TAREFA), sistema(), texto]).encode()).hexdigest()
    if r.leitura_guardada and (tem := r.leitura_guardada(chave)):
        return tem
    if r.so_a_guardada:
        raise r.fora_do_ar("a leitura forte já não terminou uma vez neste documento")
    resposta = r.perguntar_uma_vez(texto, TAREFA, sistema())
    if r.guardar_leitura:
        r.guardar_leitura(chave, resposta)
    return resposta


def conferir(r: Any, partes: Sequence[Any]) -> dict[str, Any]:
    """Lê, troca e lê de novo só o que mudou. Devolve o que entra no resumo, com o que não foi trocado em `ficaram`."""
    comeco = time.monotonic()
    if r.resta() < SEGUNDOS_DA_LEITURA + RESERVA:
        raise r.fora_do_ar("falta tempo para a leitura forte")
    lei = lei_da_compra(r, em_texto(partes) + "\n" + (r.estudo or ""))
    pergunta = entrada(r, partes, lei)
    tudo_da_lei = numeros(lei_de_toda_compra() + lei)
    sabidos, estudo = numeros(pergunta), estudo_aprovado(r)
    decide, regras = json.loads(_json([r.ficha.get("decide") or {}, r.ficha.get("regras") or {}]))
    f = Fontes(sabidos, tudo_da_lei, conferencia.Fatos([*r.fatos.textos, lei_de_toda_compra(), lei, r.estudo or ""], r.ano), r.so_dela, set(r.da_pessoa), decide, regras, estudo)
    achados, segunda, porque, voltas, foto = ler_resposta(_perguntar(r, pergunta)), [], "", 1, _foto(partes, f)
    for x in achados:
        x.de = 0          # na primeira leitura o número é o da passada
    trocas = _aplicar(partes, achados, f)
    perdidos = [[x for x in achados if x.grupo == g] for g in dict.fromkeys(x.grupo for x in achados if x.parte is None or "vezes no documento" in x.recusa)]
    if (trocas or perdidos) and VOLTAS > 1 and r.resta() > SEGUNDOS_DA_VOLTA + 60:
        feitas = [f"{n}. ANTES: {x.trecho}\n   DEPOIS: {x.novo.strip() or '(saiu)'}\n   POR QUÊ: {x.porque}" for n, x in enumerate(trocas, 1)]
        ainda = [f"{next(n for n, x in enumerate(trocas, 1) if x.grupo == g)}. {t}" for g, t in sobras(partes, trocas)]
        soltos = [f"{n}. {g[0].porque}\n" + "\n".join(f"   TRECHO: {x.trecho}\n   TEXTO NOVO: {x.novo}" for x in g) + "".join(f"\n   PERGUNTA: {q}" for q in g[0].perguntas) for n, g in enumerate(perdidos, len(trocas) + 1)]
        texto = "".join([pergunta.split("<estudo_aprovado>")[0].split("<termo>")[0].split("<estudo>")[0], _bloco("trocas_feitas", "\n".join(feitas)), _bloco("o_que_elas_tocam", _tocados(partes, trocas, estudo)),
                         *([_bloco("ainda_dizem_o_valor_antigo", AINDA + "\n" + "\n".join(ainda))] if ainda else []),
                         *([_bloco("trechos_nao_achados", SEM_LUGAR + "\n" + "\n".join(soltos) + "\nPARÁGRAFOS\n" + _parecidos(partes, [x for g in perdidos for x in g]))] if soltos else []), SEGUNDA])
        try:
            segunda, voltas = ler_resposta(_perguntar(r, texto)), 2
        except (r.fora_do_ar, LeituraIlegivel) as erro:          # a primeira leitura já valeu, e o documento sai com ela
            porque = str(erro)
        for x in segunda:
            solto = perdidos[x.de - len(trocas) - 1] if len(trocas) < x.de <= len(trocas) + len(perdidos) else []
            x.grupo, x.de, x.refaz = x.grupo + 1000, trocas[x.de - 1].grupo if 0 < x.de <= len(trocas) else 0, solto[0].grupo if solto else 0
    elif trocas:
        porque = "faltou tempo para a segunda leitura"
    trocas = _fechar(r, partes, [achados, segunda], f, foto)
    refeitos, todos = {x.refaz for x in trocas}, [*achados, *segunda]
    ficaram = [x for x in todos if not x.trocado and x.recusa != IGUAL and x.grupo not in refeitos]
    return {"rodou": True, "porque": porque, "voltas": voltas, "achados": len(todos), "trocados": len(trocas), "perguntas": sum(bool(x.pergunta) for x in trocas), "segundos": round(time.monotonic() - comeco, 1),
            "problemas": len({x.grupo for x in todos} - refeitos), "inteiros": len({x.grupo for x in trocas}), "desfeitos": len({x.grupo for x in todos if x.recusa == DESFEITA}), "sobras": len(sobras(partes, trocas)),
            "nao_achados": [{"trecho": g[0].trecho[:120], "problema": g[0].porque[:160]} for g in perdidos if g[0].grupo not in refeitos],
            "ficaram": [{"trecho": x.trecho, "problema": x.porque, "recusa": x.recusa, "ordem": x.parte.ordem if x.parte else None, "grupo": x.grupo, "gravidade": x.gravidade} for x in ficaram],
            "primeira": [{"trecho": x.trecho, "problema": x.porque, "certo": x.novo, "trocado": x.trocado, "recusa": x.recusa, "grupo": x.grupo, "de": x.de, "gravidade": x.gravidade} for x in todos if x.grupo not in refeitos]}


def avisar_o_que_ficou(r: Any, partes: Sequence[Any], resumo: Mapping[str, Any]) -> None:
    """O problema que o programa não consertou vira um aviso, no primeiro lugar em que ele aparece, menos o que já está na parte da pessoa, onde o banco pôs o aviso."""
    por_ordem, ditos = {p.ordem: p for p in partes}, set()
    for x in resumo["ficaram"]:
        p = por_ordem.get(x["ordem"])
        if p is None or x["grupo"] in ditos or x["trecho"] not in "\n".join(t for _, _, t in _campos([p])):
            continue
        ditos.add(x["grupo"])
        if not ("a pessoa corrigiu" in x["recusa"] and r.trocar_no_banco):
            p.avisos.append(_aviso_do_que_ficou(Achado(x["trecho"], "", x["problema"], gravidade=x["gravidade"])))
