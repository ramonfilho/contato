"""A leitura forte do documento pronto: o modelo maior lê o documento inteiro com a lei e a ficha ao lado, e um programa troca só os trechos errados. Fica no lugar da releitura barata do fim.

Nasce DESLIGADA, porque custa dinheiro por compra: só roda com CONTATO_REDATOR_LEITURA_FORTE em "1" (contato/lambdas/redator.py), e uma vez por versão do documento.
Entrada: a Redacao (contato/redator.py) com todas as partes prontas. O estudo é lido sozinho, antes de ir para aprovação. O termo é lido com o estudo aprovado ao lado, e só o termo muda.
Processamento:
1. a parte fixa da pergunta (redator_instrucoes/leitura_forte.md e a lei que toda compra abre, leitura_forte_lei.md) vai primeiro, igual em toda compra, para o serviço guardá-la;
2. o modelo devolve cada erro com o trecho exato, o porquê e o texto novo (ler_resposta). O que só a prefeitura sabe vira campo em aberto com a pergunta, e a sugestão só fica com fonte;
3. o programa troca o trecho que aparece uma vez só (recusa diz por que não troca). A troca que apaga uma citação de lei, traz número sem origem ou mexe no texto fixo não entra;
4. a parte que a pessoa corrigiu, ou corrigiu enquanto o modelo lia, não é trocada: o apontamento vira aviso para ela (documentos_do_processo.gravar_parte, `lido`);
5. a segunda leitura vê só os trechos trocados e o que eles tocam, e aponta só o que a troca criou. São no máximo VOLTAS.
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

from contato import lei_da_compra as a_lei
from contato import redator_conferencia as conferencia
from contato import redator_leitura, redator_trechos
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
           "deixou de fechar, frase que não encaixa mais. Não procure outros problemas. Se nada foi criado, devolva a lista vazia, no mesmo JSON.")


A_LISTA = ("A lei desta compra vem em <lei_que_esta_compra_abre>, uma obrigação por linha, com a norma, o artigo e o trecho literal. Toda linha que começa por VALE NESTA COMPRA tem de estar no documento, "
           "no estudo aprovado ou no termo, com o artigo citado. O artigo que o documento cita e que não está na lista não é erro por isso.")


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


@lru_cache(maxsize=1)
def lei_de_toda_compra() -> str:
    return INSTRUCOES.joinpath("leitura_forte_lei.md").read_text(encoding="utf-8")


@lru_cache(maxsize=2)
def sistema(com_a_lista: bool = False) -> str:
    """A parte fixa, igual letra por letra em toda compra e nos dois documentos: é ela que o serviço guarda e cobra a um décimo do preço. Com a lista da lei desta compra na mão
    (contato/lei_da_compra.py), o texto grande da lei sai daqui, e a lista vai na parte que muda."""
    return INSTRUCOES.joinpath("leitura_forte.md").read_text(encoding="utf-8") + "\n<lei_que_toda_compra_abre>\n" + (A_LISTA if com_a_lista else lei_de_toda_compra()) + "\n</lei_que_toda_compra_abre>"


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


def lei_da_compra(r: Any, texto: str) -> str:
    """O texto dos artigos que o documento cita. A norma que o banco não tem sai dita como tal, para o leitor não supor. Antes dele vem a lista da lei desta compra, quando ela existe."""
    saem = [a_lei.para_o_leitor(r.lei)] if getattr(r, "lei", None) else []
    for lei, artigos in citados(texto).items():
        try:
            for x in (r.abrir_lei(lei, artigos) if r.abrir_lei else []) or []:
                corrido = re.sub(r"\s+", " ", x["texto"])[:1800]
                saem.append(f"{x['nome']}, art. {x['artigo']}: {corrido}")
        except Exception:          # sem o texto da norma a leitura segue, e o artigo que não veio não é erro por isso
            saem.append(f"{lei}: o sistema não tem o texto desta norma.")
    return "\n".join(saem)


def entrada(r: Any, partes: Sequence[Any], lei: str) -> str:
    """O que muda de uma compra para a outra, sempre depois da parte fixa."""
    termo = r.tipo == "termo_de_referencia"
    pedido = {k: v for k, v in r.compra.items() if k not in ("precos", "preliminar", "documentos", "equipe_guardada")}
    ficha = {"regras": r.ficha.get("regras"), "decisoes": r.ficha.get("decide"), "precos": r.compra.get("precos"), "pesquisa_preliminar": r.compra.get("preliminar")}
    return "".join([_bloco("lei_que_esta_compra_abre", lei), _bloco("pedido_e_respostas_do_servidor", _json(pedido)), _bloco("ficha_da_compra", "\n".join(f"{k}: {_json(v)}" for k, v in ficha.items())),
                    *([_bloco("estudo_aprovado", r.estudo or "")] if termo else []), _bloco("termo" if termo else "estudo", em_texto(partes)),
                    "Leia o termo inteiro, com o estudo aprovado ao lado, e responda com o JSON." if termo else "Leia o estudo inteiro e responda com o JSON."])


def ler_resposta(texto: str) -> list[Achado]:
    try:
        dito = json.JSONDecoder(strict=False).decode(texto[texto.index("{"):texto.rindex("}") + 1])["p"]
        saem = []
        for p in dito:
            for l in p.get("l") or []:
                l = [str(x) for x in l if x is not None]
                l = l[1:] if len(l) > 2 and l[0] in ("E", "T") else l
                if l and l[0].strip():
                    saem.append(Achado(l[0], l[1] if len(l) > 1 else "", str(p.get("q") or ""), str(p.get("c") or ""), str(p.get("g") or ""), str(p.get("r") or ""), str(p.get("f") or ""),
                                       list(p.get("k") or []), str(p.get("a") or ""), bool(p.get("z"))))
    except (ValueError, KeyError, TypeError, AttributeError) as erro:
        raise LeituraIlegivel(f"a leitura forte devolveu fora do formato: {type(erro).__name__}") from None
    return saem[:NO_MAXIMO_POR_VOLTA]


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


def recusa(x: Achado, partes: Sequence[Any], f: Fontes) -> str:
    """Por que este conserto não entra, ou vazio quando pode entrar. Guarda em x.parte onde o trecho está."""
    onde = [(p, lugar, texto, a, b) for p, lugar, texto in _campos(partes) for a, b in acha(texto, x.trecho)]
    if len(onde) != 1:
        return f"o trecho aparece {len(onde)} vezes no documento"
    p, lugar, texto, a, b = onde[0]
    x.parte, velho, nova = p, texto[a:b], x.novo.strip()
    if p.ordem in f.da_pessoa:
        return "a pessoa corrigiu esta parte"
    if nova == velho.strip():
        return "o texto novo é igual ao trecho"
    if (lugar and p.quadros[lugar[0]]["titulo"].startswith(redator_leitura.DO_PROGRAMA)) or any(fr.fixa and fr.paragrafo and (velho in fr.texto or fr.texto in velho) for fr in redator_leitura.frases([p])):
        return "é texto que o programa monta ou que a prefeitura fixou"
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
    if ruins := [q for q in conferencia.problemas(nova, f.fatos, f.so_dela) if q.trecho not in antes and q.trecho not in x.fonte]:
        return f"{ruins[0].porque}: {ruins[0].trecho}"
    return ""


def sugestao(x: Achado, f: Fontes) -> str:
    """A resposta sugerida, só com fonte dita e com número que está nela. Sem fonte, a pergunta sai sozinha: na prova de 28/12/2026, aceitar sugestão sem fonte levou os erros de 15 para 29."""
    boa = x.sugere.strip() and _FONTE.search(x.fonte) and not any(n not in f.numeros and n not in f.da_lei for n in numeros(x.sugere))
    return f" Sugestão do sistema: {x.sugere.strip(' .')}. Fonte: {x.fonte.strip(' .')}." if boa else ""


def _por(r: Any, partes: Sequence[Any], achados: Sequence[Achado], f: Fontes) -> list[Achado]:
    """Troca os trechos aceitos. A parte que mudou no banco enquanto o modelo lia fica como está, e o apontamento vira aviso para quem mudou."""
    por_campo: dict[tuple[int, tuple[int, ...]], list[tuple[int, int, Achado]]] = {}
    for x in achados:
        x.recusa = recusa(x, partes, f)
        if x.recusa:
            continue
        texto, lugar = next((t, l) for p, l, t in _campos([x.parte]) if len(acha(t, x.trecho)) == 1)
        a, b = acha(texto, x.trecho)[0]
        fila = por_campo.setdefault((x.parte.ordem, lugar), [])
        if any(a < d and c < b for c, d, _ in fila):
            x.recusa = "o trecho já foi trocado por outro conserto"
            continue
        fila.append((a, b, x))
    for p in partes:
        dela = {lugar: fila for (ordem, lugar), fila in por_campo.items() if ordem == p.ordem}
        if not dela:
            continue
        antes, quadros = (p.texto, p.quadros, p.avisos), json.loads(json.dumps(p.quadros))
        for lugar, fila in dela.items():
            texto = p.texto if not lugar else str(quadros[lugar[0]]["linhas"][lugar[1]][lugar[2]])
            for a, b, x in sorted(fila, key=lambda z: -z[0]):
                texto = texto[:a] + x.novo.strip() + texto[b:]
            if lugar:
                quadros[lugar[0]]["linhas"][lugar[1]][lugar[2]] = texto
            else:
                p.texto = re.sub(r"\n{3,}", "\n\n", texto).strip()
        trocas = [x for fila in dela.values() for *_, x in fila]
        p.quadros, p.avisos = quadros, [*p.avisos, *(_aviso_da_troca(x, f) for x in trocas)]
        volta = r.trocar_no_banco(p, [_aviso_do_que_ficou(x) for x in trocas]) if r.trocar_no_banco else r.gravar(p, p.exigencias) or {"gravada": True}
        if volta.get("gravada"):
            for x in trocas:
                x.trocado = True
                r.campos_da_leitura.update(FALTA.findall(x.novo))
            continue
        p.texto, p.quadros, p.avisos = (volta["texto"], volta["quadros"], volta["avisos"]) if volta.get("mudou") else antes          # o que a pessoa escreveu fica
        f.da_pessoa.add(p.ordem)
        for x in trocas:
            x.recusa = "a pessoa mudou esta parte enquanto a leitura corria"
    if r.trocar_no_banco:          # o apontamento na parte que ela já tinha corrigido também aparece para ela
        for p in partes:
            if dela := [_aviso_do_que_ficou(x) for x in achados if x.parte is p and x.recusa == "a pessoa corrigiu esta parte"]:
                volta = r.trocar_no_banco(p, dela)
                p.avisos = volta.get("avisos", p.avisos)
    return [x for x in achados if x.trocado]


def _aviso_da_troca(x: Achado, f: Fontes) -> dict[str, str]:
    if x.pergunta:
        return {"trecho": (FALTA.findall(x.novo) or [x.novo])[0][:300], "porque": f"{PERGUNTA} {x.pergunta.strip()}{sugestao(x, f)}"}
    return {"trecho": (x.novo.strip() or x.trecho)[:300], "porque": f"O sistema {'reescreveu' if x.novo.strip() else 'tirou'} este trecho na última leitura: {x.porque.strip(' .')}."}


def _aviso_do_que_ficou(x: Achado) -> dict[str, str]:
    return {"trecho": x.trecho[:300], "porque": f"Confira: {x.porque.strip(' .')}."}


def _tocados(partes: Sequence[Any], trocas: Sequence[Achado], estudo: str) -> str:
    """Os parágrafos que falam do mesmo assunto dos trechos trocados, no documento e no estudo aprovado."""
    raizes = [redator_trechos.raizes(x.trecho + " " + x.novo) for x in trocas]
    toca = lambda t: any(len(s & redator_trechos.raizes(t)) >= max(3, len(s) // 4) for s in raizes)          # noqa: E731
    donas = {x.parte.ordem for x in trocas}
    saem = [f"PARTE {p.ordem}. {p.titulo}\n{t}" for p in partes for t in em_texto([p]).split("\n")[1:] if t.strip() and (toca(t) or (p.ordem in donas and any(x.novo.strip()[:60] in t for x in trocas)))]
    saem += [f"ESTUDO APROVADO\n{t}" for t in estudo.split("\n\n") if toca(t)] if estudo else []
    return "\n".join(saem)[:30_000]


def _perguntar(r: Any, texto: str) -> str:
    """Uma chamada só, sem insistir: quem chama tem outro caminho. A resposta já paga desta mesma pergunta volta sem pagar de novo (contato/leis_obrigacoes.py, PERGUNTAS)."""
    fixa = sistema(bool(getattr(r, "lei", None)))
    chave = hashlib.sha256("\n".join([*r.modelo_da(TAREFA), fixa, texto]).encode()).hexdigest()
    if r.leitura_guardada and (tem := r.leitura_guardada(chave)):
        return tem
    if r.so_a_guardada:
        raise r.fora_do_ar("a leitura forte já não terminou uma vez neste documento")
    resposta = r.perguntar_uma_vez(texto, TAREFA, fixa)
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
    sabidos = numeros(pergunta)
    f = Fontes(sabidos, tudo_da_lei, conferencia.Fatos([*r.fatos.textos, lei_de_toda_compra(), lei, r.estudo or ""], r.ano), r.so_dela, set(r.da_pessoa))
    achados = ler_resposta(_perguntar(r, pergunta))
    trocas, voltas = _por(r, partes, achados, f), 1
    if trocas and VOLTAS > 1 and r.resta() > SEGUNDOS_DA_VOLTA + 60:
        lista = "\n".join(f"{n}. ANTES: {x.trecho}\n   DEPOIS: {x.novo.strip() or '(saiu)'}\n   POR QUÊ: {x.porque}" for n, x in enumerate(trocas, 1))
        texto = pergunta.split("<estudo_aprovado>")[0].split("<termo>")[0].split("<estudo>")[0] + _bloco("trocas_feitas", lista) + _bloco("o_que_elas_tocam", _tocados(partes, trocas, r.estudo or "")) + SEGUNDA
        try:
            segunda = ler_resposta(_perguntar(r, texto))
        except (r.fora_do_ar, LeituraIlegivel) as erro:          # a primeira leitura já valeu, e o documento sai com ela
            segunda, porque = [], str(erro)
        else:
            porque = ""
        trocas += _por(r, partes, segunda, f)
        achados, voltas = [*achados, *segunda], 2
    else:
        porque = "" if not trocas else "faltou tempo para a segunda leitura"
    ficaram = [x for x in achados if not x.trocado]
    return {"rodou": True, "porque": porque, "voltas": voltas, "achados": len(achados), "trocados": len(trocas), "perguntas": sum(bool(x.pergunta) for x in trocas), "segundos": round(time.monotonic() - comeco, 1),
            "ficaram": [{"trecho": x.trecho, "problema": x.porque, "recusa": x.recusa, "ordem": x.parte.ordem if x.parte else None} for x in ficaram],
            "primeira": [{"trecho": x.trecho, "problema": x.porque, "certo": x.novo, "trocado": x.trocado, "recusa": x.recusa} for x in achados]}


def avisar_o_que_ficou(r: Any, partes: Sequence[Any], resumo: Mapping[str, Any]) -> None:
    """O conserto que o programa recusou vira aviso na parte dele, menos o que já está na parte da pessoa, onde o banco pôs o aviso."""
    por_ordem = {p.ordem: p for p in partes}
    for x in resumo["ficaram"]:
        p = por_ordem.get(x["ordem"])
        if p is not None and not ("pessoa" in x["recusa"] and r.trocar_no_banco) and x["trecho"] in "\n".join(t for _, _, t in _campos([p])):
            p.avisos.append({"trecho": x["trecho"][:300], "porque": f"Confira: {x['problema'].strip(' .')}."})

