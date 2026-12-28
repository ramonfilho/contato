"""A última conferência do documento, depois de escrito e antes de a pessoa ver. Tudo o que o programa percebeu tem um destino: ele conserta, ou mostra à pessoa numa frase, com o lugar.

Entrada: a Redacao de contato/redator.py, com as partes prontas, a ficha e o pedido. Processamento:
1. contato/redator_vicios.py procura os 22 problemas repetidos, e o conserto que é troca de palavra sai na hora, sem modelo (trocar);
2. uma leitura inteira, com o olhar da procuradoria e da empresa que disputa, recebe o que já foi aceito na compra e devolve no máximo cinco problemas (TAREFA);
3. as frases dos dois vão juntas numa correção só, com o certo ao lado, e só as partes que mudaram são lidas de novo, uma vez. A afirmação sobre o mercado, a necessidade ou o passado que
   continuou sem fonte sai do texto (tirar_sem_fonte);
4. o que sobrou vira aviso na parte, um por problema, e cada alerta da ficha sai com o destino dele (dos_alertas).
Saída: o que entra no resumo da redação (vicios, leitura_final e alertas). Se o modelo cai ou falta tempo, o documento sai com a parte do programa feita, e o resumo diz que a leitura não rodou.
Como se prova: tests/test_redator_fim.py. A medida nos 24 documentos está em docs/mudancas/redator-conferencia-2026-12-27.md."""
from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from contato import (
    entre_documentos,
    redator_conferencia,
    redator_corte,
    redator_fala,
    redator_leitura,
    redator_leitura_forte,
    redator_posicoes,
    redator_trechos,
    redator_vicios,
    regras_por_tipo,
)
from contato.redator_conferencia import FALTA, simples

TAREFA = "redacao_le_o_fim"
NO_MAXIMO = 5
SEGUNDOS = 150          # com menos do que isto para a função acabar, a leitura não começa
ORIGEM = "De onde vem a medida"
SISTEMA = """Você é a última leitura de um documento de contratação do Município de Contagem, com dois olhares: o da procuradora que assina o parecer e o da empresa que vai disputar.
Procure o que faz a procuradora devolver ou a empresa não conseguir cotar, entregar ou receber: lei, órgão ou licença do objeto errados ou que faltam, exigência que ninguém cumpre, medida que forma o preço e não está escrita, partes que se contradizem, prazo impossível, afirmação que os fatos não sustentam, conta que não fecha.
Não aponte: estilo, repetição, o que está em JÁ ACEITO, o campo [FALTA: ...], nem o que falta porque só a secretaria sabe.
Devolva no máximo cinco, do mais grave ao menos grave, um por linha, nesta forma, com o número da frase:
12 | o problema, numa frase curta | como a frase fica certa, só com os FATOS e a lei. Se não dá para consertar com eles, escreva: a pessoa confere
Se nada impede de assinar, responda só: nada"""
_TROCAS = {
    3: ((r"\b(?:já )?confirmad[ao]s? pela CCOAF\b", "a confirmar pela CCOAF"), (r",? (?:que|e) a CCOAF confirma\b", ", a confirmar pela CCOAF"),
        (r"\bA CCOAF confirma (?:essa|esta|a) dotação\b", "A CCOAF ainda vai confirmar a dotação"), (r"\bconforme confirmação da CCOAF\b", "a confirmar pela CCOAF")),
    14: ((r"\bcom a conferência sumária\b", "por termo detalhado"), (r"\bna categoria material\b", "na categoria serviço"), (r"\bnota fiscal dos produtos\b", "nota fiscal dos serviços")),
    16: ((r"^O nome, o cargo e a matrícula de quem assina por .*entram aqui no dia da assinatura\.$", "Nome:\n\nCargo:\n\nMatrícula:\n\nData e assinatura:"),),
    17: ((r" e designada neste processo\b", ""), (r"\bdesignada neste processo\b", "a designar neste processo")),
    19: ((r"14\.1333/2021", "14.133/2021"), (r",? com firma reconhecida(?: em cartório)?", ""), (r"(inciso VIII do caput do art\. 20)\b(?!\s+do Decreto)", r"\1 do Decreto municipal 847/2023"),
         (r"([;,])\s*[.;,]", r"\1"), (r"\.;|;\.", ".")),
}
_DO_ASSUNTO = ((r"\bplano\b|\blinha \d|\bpca\b", ("alinhamento_ao_plano_anual", "orcamento")), (r"\bdotacao\b|\belemento\b|\bccoaf\b|\borcamentari", ("orcamento", "valor_estimado")),
               (r"\blista\b|\betapas?\b|\bquant", ("quantidades", "requisitos", "especificacoes", "execucao")), (r"\bgarantia\b", ("garantia_do_objeto", "requisitos")))


_RECADO = re.compile(r"(?i)^(?:retir|tir[ae]|remov|troc|substitu|escrev|exclu|acrescent|inclu[ai]|corrij|diga|cite|defin[ai]|informe|apag|junt[ae]|mov[ae])\w*\b|\bfrases? \d")


def pronta(certo: str, frase: str) -> bool:
    """O que a leitura propôs já é a frase nova, e não um recado sobre ela: aí ela entra direto, sem outra chamada ao modelo."""
    return bool(certo) and certo.endswith((".", ";", ":")) and not _RECADO.search(certo) and len(certo.split()) >= 5 and frase.endswith(":") == certo.endswith(":")


def trocar(numero: int, texto: str) -> str:
    """O conserto que é só troca de palavra: o mesmo sempre, de graça, e vale também na frase fixa da prefeitura."""
    if numero == 20:
        return redator_fala.em_portugues(texto)
    for padrao, novo in _TROCAS.get(numero, ()):
        texto = re.sub(padrao, novo, texto)
    return texto


def uma_frase(alerta: str) -> str:
    """O pedaço do alerta que diz o que fazer, ou o primeiro, numa frase só."""
    ditas = [f.strip() for f in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý])", str(alerta).strip()) if f.strip()]
    return next((f for f in ditas if re.search(r"(?i)\b(?:confirm\w+|precisa\w*|deve\w*|é preciso|defin\w+|inform\w+)\b", f)), ditas[0] if ditas else "")


def _parte_do(alerta: str, partes: Sequence[Any]) -> Any:
    """A parte em que o alerta aparece ao lado do texto: a do assunto dele, ou a que mais fala as palavras dele."""
    s = simples(alerta)
    for padrao, chaves in _DO_ASSUNTO:
        if re.search(padrao, s) and (p := next((p for c in chaves for p in partes if p.chave == c), None)):
            return p
    palavras = redator_trechos.raizes(alerta)
    return max(partes, key=lambda p: len(palavras & redator_trechos.raizes(p.titulo + " " + p.texto)))


def _documento(partes: Sequence[Any]) -> list[dict[str, Any]]:
    return [{"chave": p.chave, "titulo": p.titulo, "texto": p.texto, "quadros": p.quadros, "avisos": p.avisos} for p in partes]


def _vicios(r: Any, partes: Sequence[Any]) -> list[redator_vicios.Vicio]:
    """Os problemas repetidos que o documento tem agora. O documento que a secretaria junta fica fora, porque quem avisa dele é dos_alertas, no fim."""
    ficha = {**r.ficha, "decide": {**(r.ficha.get("decide") or {}), "alertas": [], "junta": ""}}
    return redator_vicios.ler(_documento(partes), tipo=r.tipo, natureza=r.natureza, ficha=ficha, compra=r.compra, outro=redator_vicios.partes_do_texto(r.estudo or ""))


def com_conserto(r: Any, partes: Sequence[Any]) -> dict[str, list[str]]:
    """{a frase, sem acento: os motivos com o certo ao lado}, dos problemas repetidos que a correção sabe resolver. A troca de palavra sai antes, de graça."""
    de_graca(partes, _vicios(r, partes))
    saem: dict[str, list[str]] = {}
    for v in _vicios(r, partes):
        if v.certo and v.trecho:
            saem.setdefault(simples(v.trecho), []).append(f"{v.porque}. O certo: {v.certo}")
    return saem


def de_graca(partes: Sequence[Any], achados: Sequence[redator_vicios.Vicio]) -> int:
    """Troca as palavras que o programa sabe trocar, no texto e nas tabelas, e passa para a tela a coluna que não é do documento. Devolve quantas trocas fez."""
    n = 0
    for p in partes:
        for v in (v for v in achados if v.parte == p.titulo and v.trecho in p.texto):
            novo = trocar(v.numero, v.trecho)
            if novo != v.trecho:
                p.texto, n = p.texto.replace(v.trecho, novo), n + 1
        for q in p.quadros:
            if ORIGEM in q["cabeca"]:
                c = q["cabeca"].index(ORIGEM)
                p.avisos += [{"trecho": str(l[1])[:300], "porque": f"De onde vem esta medida ({l[0]}): {l[c]}."} for l in q["linhas"] if len(l) > c and l[c] != "pedido da secretaria"]
                q["cabeca"] = [x for i, x in enumerate(q["cabeca"]) if i != c]
                q["linhas"], n = [[x for i, x in enumerate(l) if i != c] for l in q["linhas"]], n + 1
            for l in q["linhas"]:
                for i, celula in enumerate(l):
                    l[i] = redator_fala.em_portugues(str(celula)) if redator_fala.achar(str(celula)) else celula
    return n


def aceito(r: Any) -> list[str]:
    """O que já foi decidido nesta compra, e que a leitura não discute: as regras da ficha, o lado de cada assunto e o que só a pessoa preenche."""
    regras = [x["texto"] for x in (r.ficha.get("regras") or {}).values()]
    return [*regras, *redator_posicoes.em_linhas(r.posicoes), *(f"Fica em aberto, e a pessoa preenche: {c}" for p in r.partes for c in FALTA.findall(p.texto))]


def pedir(r: Any, partes: Sequence[Any], de_novo: Sequence[str] = ()) -> list[tuple[redator_leitura.Frase, str, str]]:
    """Uma leitura: (a frase, o problema, como fica), no máximo cinco. A frase fixa da prefeitura não vai, porque quem a muda é o jurídico."""
    numeradas = redator_leitura.frases(partes)
    confirmada = ((r.compra.get("pedido") or {}).get("dotacao") or {}).get("confirmado")
    fatos = [x if confirmada else trocar(3, x) for x in r.linhas if not x.startswith("Estudo técnico preliminar desta mesma compra:")]
    sistema = "\n".join([SISTEMA, "", "FATOS", *(f"- {f}" for f in fatos), "", "JÁ ACEITO", *(f"- {a}" for a in aceito(r))])
    entrada = redator_leitura.entrada(partes, [f for f in numeradas if not f.fixa])
    if de_novo:
        entrada = ("Estas partes foram consertadas agora. Aponte só o problema de antes que continua e o que o conserto criou. Não procure outros. Se está tudo resolvido, responda só: nada. "
                   "Os de antes eram:\n" + "\n".join(f"- {x}" for x in de_novo) + "\n\n" + entrada)
    por_numero, saem = {f.n: f for f in numeradas}, []
    for m in re.finditer(r"(?m)^\W*(\d+)\s*\|\s*([^|\n]{8,}?)\s*\|\s*(\S[^\n]*)$", r.perguntar(entrada, TAREFA, sistema)):
        f = por_numero.get(int(m.group(1)))
        if f is not None and all(f.n != x[0].n for x in saem):
            saem.append((f, m.group(2).strip(" ."), "" if "a pessoa confere" in simples(m.group(3)) else m.group(3).strip()))
    return saem[:NO_MAXIMO]


def _consertar(r: Any, partes: Sequence[Any], achados: Sequence[redator_vicios.Vicio], lidos: Sequence[tuple[Any, str, str]]) -> set[int]:
    """Uma correção só, com o certo de cada frase ao lado. Devolve a ordem das partes que mudaram."""
    numeradas = redator_leitura.frases(partes)
    do_modelo = {f.n: f"{problema}. O certo: {certo}" for f, problema, certo in lidos if certo}
    com_certo: dict[str, list[str]] = {}
    for v in achados:       # o que a correção da escrita já recusou uma vez não volta para ela: vira aviso
        if v.certo and v.trecho and not r.ja_corrigiu:
            com_certo.setdefault(simples(v.trecho), []).append(f"{v.porque}. O certo: {v.certo}")
    motivos: dict[int, str] = {}
    for f in (f for f in numeradas if not f.fixa and f.paragrafo):
        dela = list(com_certo.get(simples(f.texto), []))
        dela += [do_modelo[f.n]] if f.n in do_modelo else []
        if dela:
            motivos[f.n] = "; ".join(dict.fromkeys(dela))
    if not motivos:
        return set()
    # o conserto não pode trazer dado novo: se trouxe, vale a frase de antes, e o que sobrou vira aviso
    prontas = {f.n: certo for f, _, certo in lidos if pronta(certo, f.texto) and motivos.get(f.n) == do_modelo.get(f.n)}
    ao_modelo = {n: m for n, m in motivos.items() if n not in prontas}
    trocas = {n: t for n, t in {**(r._corrigir(partes, numeradas, ao_modelo) if ao_modelo else {}), **prontas}.items() if not (t and redator_conferencia.problemas(t, r.fatos, r.so_dela))}
    por_n, por_ordem = {f.n: f for f in numeradas}, {p.ordem: p for p in partes}
    for n, nova in trocas.items():
        por_que = motivos[n].partition(". O certo:")[0]
        por_ordem[por_n[n].ordem].avisos.append({"trecho": por_n[n].texto, "porque": f"O sistema {'reescreveu' if nova else 'tirou'} esta frase na última conferência: {por_que}."})
    redator_leitura.trocar(partes, trocas, numeradas)
    return {por_n[n].ordem for n in trocas}


def tirar_sem_fonte(r: Any, partes: Sequence[Any], achados: Sequence[redator_vicios.Vicio]) -> int:
    """A afirmação que depois da correção continua sem dizer de onde veio sai, e fica registrada inteira. Ela só fica, com aviso, quando é a única do parágrafo, quando responde à lei ou quando a
    frase seguinte depende dela."""
    numeradas = redator_leitura.frases(partes)
    sem_fonte = {simples(v.trecho) for v in achados if v.numero == 22}
    responde = {f.texto for _, f in getattr(r, "respostas_da_lei", {}).values()}
    vizinhas: dict[tuple[int, int], int] = {}
    for f in numeradas:
        vizinhas[f.ordem, f.paragrafo] = vizinhas.get((f.ordem, f.paragrafo), 0) + 1
    por_ordem, saem = {p.ordem: p for p in partes}, {}
    for f, depois in zip(numeradas, [*numeradas[1:], None], strict=True):
        if f.fixa or not f.paragrafo or simples(f.texto) not in sem_fonte or f.texto in responde or vizinhas[f.ordem, f.paragrafo] < 2:
            continue
        junto = depois is not None and (depois.ordem, depois.paragrafo) == (f.ordem, f.paragrafo)
        if junto and redator_corte.depende(depois.texto):
            continue
        saem[f.n], vizinhas[f.ordem, f.paragrafo] = "", vizinhas[f.ordem, f.paragrafo] - 1
        c = redator_corte.Corte(por_ordem[f.ordem].titulo, f.texto, "", "afirma sobre o mercado, a necessidade ou o passado e não diz de onde")
        r.cortes.append(c)
        por_ordem[f.ordem].avisos.append({"trecho": c.frase, "porque": f"O sistema tirou esta frase, porque ela {c.porque}."})
    redator_leitura.trocar(partes, saem, numeradas)
    return len(saem)


def avisar(partes: Sequence[Any], sobrou: Sequence[redator_vicios.Vicio]) -> None:
    """O que o programa não consertou, um aviso por problema, na primeira parte em que ele aparece."""
    por_titulo = {p.titulo: p for p in reversed(partes)}
    for numero in dict.fromkeys(v.numero for v in sobrou):
        deles = [v for v in sobrou if v.numero == numero]
        outras = [x for x in dict.fromkeys(v.parte for v in deles[1:]) if x and x != deles[0].parte]
        porque = f"Confira: {deles[0].porque}." + (f" Também em: {', '.join(outras[:4])}." if outras else "")
        por_titulo.get(deles[0].parte, partes[-1]).avisos.append({"trecho": deles[0].trecho[:300], "porque": porque})


def dos_alertas(decide: Mapping[str, Any], partes: Sequence[Any]) -> list[dict[str, str]]:
    """O destino do que a ficha anotou. O dado recusado sai do texto, e só vira aviso quando continua lá. O documento que só a secretaria tem vira um aviso, na parte que fala dele."""
    corrido, saem = "\n".join(f.texto for f in redator_vicios.frases(_documento(partes))), []
    for x in decide.get("recusados") or []:
        a = f"{x['dado'].rstrip('.')}: {x['porque']}"
        parte = _parte_do(a, partes)
        if not redator_vicios.usa_o_dado(x["dado"], corrido):
            saem.append({"alerta": a, "destino": "consertado", "onde": parte.titulo, "frase": f"O texto não usa este dado: {x['dado']}."})
            continue
        parte.avisos.append({"trecho": x["dado"], "porque": f"Confira: {x['porque']}"})
        saem.append({"alerta": a, "destino": "aviso", "onde": parte.titulo, "frase": uma_frase(x["porque"])})
    if perguntar := decide.get("perguntar"):          # um aviso só, com as sugestões: o número sem fonte não entra no texto
        ditas = "; ".join(x["exigencia"] + (f" (estimativa do sistema: {x['sugestao']})" if x.get("sugestao") else "") for x in perguntar)
        parte = _parte_do(f"requisitos {ditas}", partes)
        parte.avisos.append({"trecho": perguntar[0]["exigencia"], "porque": f"Confira: junte a medida que forma o preço: {ditas}."})
        saem.append({"alerta": ditas, "destino": "aviso", "onde": parte.titulo, "frase": f"Falta a medida que forma o preço: {ditas}."})
    if junta := decide.get("junta"):
        parte = _parte_do(junta, partes)
        frase = f"Junte ao processo {junta}. A empresa precisa disso para cotar."
        parte.avisos.append({"trecho": junta, "porque": f"Confira: {frase[:1].lower()}{frase[1:]}"})
        saem.append({"alerta": junta, "destino": "aviso", "onde": parte.titulo, "frase": frase})
    return saem


class _JaLeu(Exception):
    """A leitura forte já conferiu o documento, e a de hoje não roda."""


def _a_leitura_forte(r: Any, partes: Sequence[Any], grava: Callable[[], None]) -> dict[str, Any]:
    """A leitura forte. O que der errado nela, até um defeito do programa, deixa o documento sair pela conferência de hoje, com o motivo no resumo."""
    try:
        grava()
        return redator_leitura_forte.conferir(r, partes)
    except r.passa:
        raise
    except Exception as erro:
        return {"rodou": False, "porque": f"{type(erro).__name__}: {str(erro)[:200]}"}


def conferir(r: Any, fora_do_ar: type[Exception], sem_tempo: type[Exception] | None = None) -> dict[str, Any]:
    """Confere o documento inteiro, conserta e dá destino a tudo. Devolve o que entra no resumo. `fora_do_ar` é o erro do modelo que não atende."""
    comeco, partes = time.monotonic(), [p for p in r.partes if p.estado == "pronta"]
    guardadas = {p.ordem: json.dumps([p.texto, p.quadros, p.avisos], ensure_ascii=False) for p in partes}
    antes = _vicios(r, partes)
    trocadas = de_graca(partes, antes)
    achados, final = _vicios(r, partes), {"rodou": True, "porque": "", "primeira": [], "segunda": []}
    lidos: list[tuple[Any, str, str]] = []

    def grava() -> None:          # cada conserto vai na hora ao banco: a etapa seguinte lê o texto já consertado
        for p in partes:
            agora = json.dumps([p.texto, p.quadros, p.avisos], ensure_ascii=False)
            if agora != guardadas[p.ordem]:
                r.gravar(p, p.exigencias)
                guardadas[p.ordem] = agora
    forte = _a_leitura_forte(r, partes, grava) if getattr(r, "leitura_forte", False) else {}
    if forte:
        final["forte"] = forte
    if forte.get("rodou"):
        guardadas.update({p.ordem: json.dumps([p.texto, p.quadros, p.avisos], ensure_ascii=False) for p in partes})
    try:
        if forte.get("rodou"):
            raise _JaLeu
        if r.resta() < SEGUNDOS and sem_tempo and getattr(r, "tem_outra_etapa", False):
            grava()
            raise sem_tempo("faltou tempo para a leitura do fim")
        if r.resta() < SEGUNDOS:
            raise fora_do_ar("faltou tempo para a leitura do fim")
        lidos = pedir(r, partes)
        final["primeira"] = [{"trecho": f.texto, "problema": p, "certo": c} for f, p, c in lidos]
        mudaram = _consertar(r, partes, achados, lidos)
        grava()
        if mudaram and lidos and r.resta() > SEGUNDOS / 2:
            lidos = pedir(r, [p for p in partes if p.ordem in mudaram], [p for _, p, _ in lidos])
            final["segunda"] = [{"trecho": f.texto, "problema": p, "certo": c} for f, p, c in lidos]
    except _JaLeu:          # a leitura forte já leu e trocou
        final["primeira"] = forte["primeira"]
    except fora_do_ar as erro:          # o documento já está escrito: ele sai com a conferência do programa, e o resumo diz que a leitura não rodou
        final.update(rodou=False, porque=str(erro))
    tiradas = tirar_sem_fonte(r, partes, _vicios(r, partes))
    depois, por_ordem = _vicios(r, partes), {p.ordem: p for p in partes}
    avisar(partes, depois)
    for f, problema, _ in lidos:
        if simples(f.texto) in simples(" ".join(x.texto for x in redator_leitura.frases([por_ordem[f.ordem]]))):          # a frase continua lá, com o problema
            por_ordem[f.ordem].avisos.append({"trecho": f.texto[:300], "porque": f"Confira: {problema}."})
    if forte.get("rodou"):
        redator_leitura_forte.avisar_o_que_ficou(r, partes, forte)
    alertas = dos_alertas(r.ficha.get("decide") or {}, partes)
    grava()       # a parte que a conferência não tocou não é gravada de novo
    return {"vicios": [{"numero": v.numero, "nome": v.nome, "onde": v.parte, "trecho": v.trecho, "porque": v.porque} for v in depois], "vicios_antes": len(antes), "trocadas_de_graca": trocadas, "tiradas_sem_fonte": tiradas,
            "leitura_final": {**final, "segundos": round(time.monotonic() - comeco, 1)}, "alertas": alertas}


def sem_campo(r: Any) -> int:
    """Nenhum documento sai com campo em aberto. O que o modelo abriu mesmo assim sai da frase, o texto diz que a secretaria junta aquele dado ao processo, e a pessoa vê o aviso."""
    quantos, abertos = 0, getattr(r, "campos_da_leitura", set())          # o campo da leitura forte fica, com a pergunta ao lado
    tem = lambda t: any(c not in abertos for c in FALTA.findall(t))          # noqa: E731
    for p in (p for p in r.partes if p.estado == "pronta"):
        campos = [c for c in dict.fromkeys(FALTA.findall(p.texto)) if c not in abertos]
        if campos:
            ditos = [re.split(r"(?i)\.?\s*sugest[ãa]o:", c.strip("[]").removeprefix("FALTA:"))[0].strip(" .") for c in campos]
            ficam = []
            for paragrafo in p.texto.split("\n\n"):
                boas = [f for f in re.split(r"(?<=[.;:])\s+(?=[A-ZÀ-Ý\[-])", paragrafo) if not tem(f)] if tem(paragrafo) else [paragrafo]
                if boas:
                    ficam.append(" ".join(boas))
            p.texto = "\n\n".join([*ficam, *(f"A secretaria junta ao processo {d}." for d in ditos)])
            p.avisos += [{"trecho": d, "porque": f"Confira: junte ao processo {d}."} for d in ditos]
        for q in p.quadros:
            q["linhas"] = [[FALTA.sub(lambda m: m[0] if m[0] in abertos else "a indicar pela secretaria", str(c)) for c in l] for l in q["linhas"]]
        if campos:
            quantos += len(campos)
            r.gravar(p, p.exigencias)
    return quantos


def entre_os_documentos(r: Any) -> list[str]:
    """O estudo e o termo da mesma compra dizem o mesmo valor, quantidade, prazo, local, quem disputa e subcontratação. O que tem um certo só entra na hora, e o resto segura o documento."""
    prontas = [p for p in r.partes if p.estado == "pronta"]
    if not prontas or not r.ficha or r.natureza == "obra":
        return []
    guardadas = {p.ordem: p.texto for p in prontas}
    regra = regras_por_tipo.participacao(r.compra, r.natureza)
    achadas = entre_documentos.conferir(r.tipo, r.compra, prontas, r.natureza, regra)
    achadas += [entre_documentos.Divergencia("subcontratação", v.parte, v.trecho, v.porque, v.certo) for v in _vicios(r, prontas) if v.numero == 10 and v.certo and v.porque.startswith("subcontrata")]
    sobra = entre_documentos.consertar(prontas, achadas)
    entre_documentos.segurar(prontas, sobra)
    for p in (p for p in prontas if p.texto != guardadas[p.ordem]):
        r.gravar(p, p.exigencias)
    return [d.porque for d in sobra]


NO_MAXIMO_POR_DOCUMENTO = 2
_DA_PESSOA = ("Confira: junte", "Ninguém confirmou", "Nenhuma dotação", "Nenhuma linha", "O plano de", "Confira:")          # na ordem de quem fica quando passam de dois


def so_o_que_e_da_pessoa(r: Any) -> list[dict[str, str]]:
    """No máximo dois avisos no documento, e só do que depende da pessoa. O que o sistema fez, e de onde veio cada valor, fica marcado (do_sistema), e a tela o mostra num bloco fechado.
    O critério é do Ramon, de 27/12/2026: "O SERVIDOR N TEM QUE FICAR LENDO NEM ESCOLHENDO NADA."."""
    prontas = [p for p in r.partes if p.estado == "pronta"]
    peso = lambda a: next((n for n, x in enumerate(_DA_PESSOA) if a["porque"].startswith(x)), None)          # noqa: E731
    grave = redator_leitura_forte.gravidade_do_aviso          # o que a leitura forte achou e não trocou vem primeiro, do mais grave ao menos
    dela = sorted(((-grave(a), peso(a), p.ordem, n) for p in prontas for n, a in enumerate(p.avisos) if peso(a) is not None and not a.get("do_sistema")))[:NO_MAXIMO_POR_DOCUMENTO]
    ficam, saem = {(o, n) for *_, o, n in dela}, []
    for p in prontas:
        fora = [a for n, a in enumerate(p.avisos) if (p.ordem, n) not in ficam and not a.get("do_sistema") and not a["porque"].startswith(redator_leitura_forte.PERGUNTA)]
        if fora:
            saem += [{"onde": p.titulo, **a} for a in fora]
            p.avisos = [a if (p.ordem, n) in ficam or a["porque"].startswith(redator_leitura_forte.PERGUNTA) else {**a, "do_sistema": True} for n, a in enumerate(p.avisos)]
            r.gravar(p, p.exigencias)
    return saem
