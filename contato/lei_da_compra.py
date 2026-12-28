"""A lei da compra dentro do redator: a consulta que fica guardada, o que cada parte do documento recebe e a conferência de que nenhuma obrigação certa se perdeu (Decisão 335, 27/12/2026).

Para que serve: nas leituras de 28/12/2026, 7 de 9 erros de norma aconteceram com a norma já na base. Ela se perdia no caminho até o documento. Aqui o programa leva cada uma até o texto.
Nasce DESLIGADA: só roda com CONTATO_REDATOR_LEI_DA_COMPRA em "1" (contato/lambdas/redator.py).
Entrada: a compra confirmada em Complete o pedido, e a peça da lei (contato/leis_obrigacoes.py), que leva de 52 a 79 segundos e custa uns US$ 0,17 por compra.
Processamento:
1. consultar roda numa chamada só dela, logo depois da confirmação, e guarda a lista em resposta_guardada_do_modelo pela chave da compra. Um fato que muda, muda a chave, e a consulta roda de novo;
2. do_bloco entrega a cada parte só as obrigações do assunto dela, com o artigo e o trecho. Quem escreve pode deixar uma de fora, se escrever o motivo na marca FORA;
3. no_documento confere, por programa, se cada obrigação certa está no estudo ou no termo com o artigo citado. A que ficou sem lugar entra no termo por uma frase fixa, com o trecho literal;
4. a que depende de um fato que o pedido não diz, e a que a peça mandou conferir, não entram no texto: viram uma lista curta para a pessoa, com o artigo.
Saída: as partes com a lei citada, a lista da pessoa, e o destino de cada obrigação no resumo do documento, que vai para o registro.
O que falhar aqui deixa o documento sair como sairia sem a peça, e ninguém espera por ela.
Como se prova: tests/test_lei_da_compra.py."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from functools import lru_cache
from typing import Any

from contato import leis_obrigacoes, medidas_do_preco
from contato import redator_ficha as ficha_da_compra

LIGA = "CONTATO_REDATOR_LEI_DA_COMPRA"
ASSUNTO, VERSAO = "lei_da_compra", 1                # a versão muda quando a lista muda de forma, e a consulta de cada compra roda de novo
TAREFAS = {leis_obrigacoes.MODELO: "lei_da_compra", leis_obrigacoes.MODELO_DO_FILTRO: "lei_da_compra_filtro"}
DAS_TAREFAS = {tarefa: (modelo, leis_obrigacoes.ESFORCO[modelo]) for modelo, tarefa in TAREFAS.items()}          # o mesmo modelo e o mesmo esforço em que a peça foi medida
NA_LISTA_DA_PESSOA = 12                            # o teto da própria peça (leis_obrigacoes.NO_CONFIRA)
CONFIRA, FICOU_DE_FORA, NA_SUA_PARTE = "Confira se vale para esta compra: ", "O sistema deixou esta regra fora do texto: ", "A lei pede isto na parte que você corrigiu: "
DA_PESSOA = (CONFIRA, FICOU_DE_FORA, NA_SUA_PARTE)
CAMPOS = ("id", "lei", "nome", "artigo", "trecho", "obriga", "frase", "quem", "endereco", "motivo")
# em que parte cada assunto entra. Vale a primeira que o documento tem: o termo da Saúde e o das outras secretarias não têm as mesmas partes
PARTES = {
    "termo_de_referencia": {"especificacao": ("especificacoes", "requisitos", "objeto"), "habilitacao": ("documentos_de_habilitacao", "selecao_do_fornecedor", "requisitos"),
                            "execucao": ("execucao", "obrigacoes", "requisitos"), "recebimento": ("recebimento", "execucao", "gestao_e_fiscalizacao"),
                            "pagamento": ("medicao_e_pagamento", "condicoes_gerais", "gestao_e_fiscalizacao")},
    "estudo_tecnico": {"especificacao": ("requisitos",), "habilitacao": ("requisitos",), "execucao": ("requisitos",), "recebimento": ("gestao_e_fiscalizacao", "requisitos"),
                       "pagamento": ("gestao_e_fiscalizacao", "requisitos")}}
DO_MUNICIPIO = {"termo_de_referencia": ("obrigacoes", "gestao_e_fiscalizacao"), "estudo_tecnico": ("providencias",)}       # o dever que é da prefeitura, na execução
NOMES = {"especificacao": "especificação", "habilitacao": "habilitação", "execucao": "execução", "recebimento": "recebimento", "pagamento": "pagamento"}
_PAGA = re.compile(r"\b(pagament\w*|pagar|nota fiscal|fatura|liquidacao|ret(?:er|em|encao|encoes|id[ao]s?)\b.{0,60}\b(?:imposto|contribuicao|nota|inss|iss|tribut\w+)|reajust\w*|repactua\w*|imposto|issqn|inss)\b")
_RECEBE = re.compile(r"\b(receb(?:er|imento|e|a)\b|no ato da entrega|na entrega\b|recus\w+|aceite|amostrag\w+|inspecao de recebimento)")
_HABILITA = re.compile(r"\b(alvara|licenca|autorizacao de funcionamento|afe\b|atestado|habilita(?:cao|da|do)|credenciad\w+|registr(?:o|ada|ado)\b.{0,50}\b(?:conselho|crea|cau|crm|crmv|crq|crf|coren|cft|anvisa|"
                       r"ibama|mapa|ministerio|policia|exercito|antt|anp|renasem|junta)|inscri(?:cao|ta|to)\b|responsavel tecnico|cadastro (?:tecnico )?(?:federal|nacional)|(?:ter|possuir|apresentar|comprovar|manter)\b.{0,30}\b(?:autorizacao|registro|licenca|certidao|outorga)\b)")
_LISTA_DE_ARTIGOS = re.compile(r"\bart(?:igo)?s?\b\.?\s*((?:\d+(?:\.\d{3})?(?:-[a-z]\b)?o?|§+|[ivxlcdm]+\b|caput|incisos?|alineas?|paragrafos?(?: unico)?|[a-z]\b|[\s,\"'“”()])+)")
_FORA = re.compile(r"[ \t]*\[\s*FORA\s+L?\s*(\d+)\s*:\s*([^\]]{4,400})\]")


def _simples(texto: str) -> str:
    return re.sub(r"\s+", " ", "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)).lower())


# --- a consulta ---------------------------------------------------------------------------------------------------------------------------------------

def o_que_a_lei_le(compra: Mapping[str, Any]) -> dict[str, str]:
    """A secretaria, o objeto e os itens que a peça recebe, com o que a pessoa respondeu em Complete o pedido. O gestor, o fiscal e o endereço não vão, porque não mudam a lei."""
    entrega = ficha_da_compra.do_pedido(compra)["entrega"]
    objeto = [str(compra.get("titulo") or "")]
    objeto += [f"{nome}: {entrega[campo]}" for campo, nome in (("motivo", "Motivo"), ("local", "Local"), ("entregas", "Entregas"), ("prazo", "Prazo")) if entrega.get(campo)]
    itens = [f"{i['texto']}" + (f" ({i['descricao']})" if i.get("codigo") and i.get("descricao") else "") for i in compra.get("itens") or []]
    itens += [f"{m['nome']}: {m['vale']}" for m in medidas_do_preco.valendo(compra.get("objeto"))]
    return {"secretaria": str(compra.get("secretaria_nome") or compra.get("secretaria") or ""), "objeto": ". ".join(x.strip().rstrip(".") for x in objeto if x.strip()),
            "itens": "; ".join(x.strip().rstrip(".") for x in itens if x.strip())}


def chave(compra: Mapping[str, Any]) -> str:
    """A chave da lista guardada: a compra, o que a peça leu e as perguntas de hoje. A lista de uma compra nunca responde por outra, e um fato que muda pede outra consulta."""
    return leis_obrigacoes._chave(ASSUNTO, VERSAO, compra.get("id"), o_que_a_lei_le(compra), leis_obrigacoes.instrucao_dos_fatos(), leis_obrigacoes.INSTRUCAO_DA_ESCOLHA, *TAREFAS)


def _enxuta(r: Mapping[str, Any]) -> dict[str, Any]:
    """O que fica guardado. Certa é a que a norma alcança como a compra está descrita. A que depende de um fato que o pedido não diz vai para a pessoa, junto das que a peça mandou conferir."""
    certas = [{c: x.get(c) for c in CAMPOS} for x in r["obrigacoes"] if x["certeza"] == "vale"]
    duvidas = [*(x for x in r["obrigacoes"] if x["certeza"] != "vale"), *r["confira"]]
    de_fora = [{**dict.fromkeys(CAMPOS, ""), "nome": x["nome"], "obriga": x["motivo"], "motivo": "Quem pede é " + " e ".join(list(x["orgaos"])[:2])} for x in r["fora_da_base"]]
    juntas = [{c: x.get(c) for c in CAMPOS} for x in duvidas]
    return {"certas": certas, "confira": [*juntas[:NA_LISTA_DA_PESSOA - len(de_fora[:3])], *de_fora[:3]], "aviso": r["aviso"]}


def guardada(pedir: Callable[[str, dict], Any], usuario_id: int, compra: Mapping[str, Any]) -> dict[str, Any] | None:
    """A lista desta compra, com os fatos de agora. None quando ela não rodou, ainda corre, falhou, ou um fato mudou."""
    a_chave = chave(compra)
    return ((pedir("leis.guardadas", {"usuario_id": usuario_id, "chaves": [a_chave]}) or {}).get(a_chave) or {}).get("lista")


def consultar(compra: Mapping[str, Any], *, usuario_id: int, pedir: Callable[[str, dict], Any], perguntar: leis_obrigacoes.Perguntar,
              vetores: Callable[[list[str]], Sequence[Sequence[float]]] | None = None, editais: Callable[[], Sequence[dict]] = tuple) -> dict[str, Any]:
    """Roda a peça da lei uma vez para esta compra e guarda a lista. A que já está guardada volta sem pagar, e os editais só são abertos quando a consulta vai mesmo rodar."""
    if tem := guardada(pedir, usuario_id, compra):
        return tem
    r = leis_obrigacoes.obrigacoes_da_compra(pedir, perguntar, usuario_id, **o_que_a_lei_le(compra), vetores=vetores, editais=editais())
    lista = _enxuta(r)
    pedir("leis.guardar", {"usuario_id": usuario_id, "chave": chave(compra), "resposta": {"assunto": ASSUNTO, "lista": lista}})
    return lista


# --- o lugar de cada uma ------------------------------------------------------------------------------------------------------------------------------

def assunto(o: Mapping[str, Any]) -> str:
    """especificacao, habilitacao, execucao, recebimento ou pagamento. Sai de quem cumpre a obrigação e do que ela manda fazer."""
    diz = _simples(f"{o.get('obriga') or ''} {o.get('frase') or ''}")
    if o.get("quem") != "produto" and _PAGA.search(diz):
        return "pagamento"
    if o.get("quem") == "produto":
        return "especificacao"
    if (o.get("quem") == "empresa" and _HABILITA.search(diz)) or re.search(r"\bna habilitacao\b", diz):          # o dever da prefeitura de exigir na habilitação também é de lá
        return "habilitacao"
    return "recebimento" if o.get("quem") == "municipio" and _RECEBE.search(diz) else "execucao"


def parte_de(o: Mapping[str, Any], tipo: str, partes: Sequence[Any]) -> Any:
    """A parte deste documento em que a obrigação entra."""
    qual = assunto(o)
    procura = [*(DO_MUNICIPIO[tipo] if qual == "execucao" and o.get("quem") == "municipio" else ()), *PARTES[tipo][qual]]
    por_chave = {p.chave: p for p in partes}
    return next((por_chave[c] for c in procura if c in por_chave), partes[0])


def citacao(o: Mapping[str, Any]) -> str:
    """A norma e o artigo, como saem no documento: "Lei 10.711/2003, art. 8º", "NR-6 (Equipamento de Proteção Individual), item 6.4.1"."""
    artigo = str(o.get("artigo") or "")
    if m := re.fullmatch(r"(\d+)(-[A-Z])?", artigo):
        artigo = f"art. {m[1]}{'º' if int(m[1]) < 10 and not m[2] else ''}{m[2] or ''}"
    elif re.match(r"\d+\.\d", artigo):
        artigo = f"item {artigo}"
    return ", ".join(x for x in (str(o["nome"]), artigo) if x)


def frase_fixa(o: Mapping[str, Any]) -> str:
    """A frase que o programa põe no documento quando ninguém escreveu a obrigação. O trecho é o da lei, letra por letra."""
    frase = str(o["frase"]).strip().rstrip(".")
    fonte = "O texto da regra diz" if _cita(frase, o) else f"A regra está em {citacao(o)}"          # a frase que já cita o artigo não o repete
    return f"{frase}. {fonte}: “{str(o['trecho']).strip()}”"


def em_linhas(certas: Sequence[Mapping[str, Any]]) -> list[str]:
    """As obrigações certas como fatos da compra, para a conferência aceitar a norma, o artigo e os números delas."""
    return [f"{citacao(o)}: {o['obriga']} {o['frase']} A lei diz: “{o['trecho']}”" for o in certas]


def do_bloco(r: Any, bloco: Sequence[Any]) -> list[str]:
    """O que a lei desta compra manda em cada parte do bloco. A parte sem obrigação não recebe nada."""
    if not getattr(r, "lei", None):
        return []
    linhas = []
    for p in bloco:
        dela = [(n, o) for n, o in enumerate(r.lei["certas"], 1) if parte_de(o, r.tipo, r.partes) is p]
        if dela:
            linhas += [f"PARTE {p.ordem}: {p.titulo}", *(f"- L{n}: {o['frase']} Fundamento: {citacao(o)}. A lei diz: “{o['trecho']}”" for n, o in dela)]
    if not linhas:
        return []
    return [("A LEI DESTA COMPRA. Cada linha vale para esta compra e tem de estar na parte indicada, escrita para este objeto, com a norma e o artigo citados no mesmo parágrafo, como estão no fundamento. "
            "Não escreva o código L da linha. A que não couber nesta compra não entra no texto, e então ponha no fim da parte, sozinha na linha, a marca [FORA L3: o motivo], com o número dela."), *linhas, ""]


def tirar_os_motivos(r: Any, parte: Any) -> None:
    """Lê e apaga as marcas FORA que quem escreveu deixou no fim da parte. A marca nunca chega ao documento, nem quando o número dela não existe."""
    lei = getattr(r, "lei", None)
    for m in _FORA.finditer(parte.texto) if lei else ():
        if 1 <= int(m[1]) <= len(lei["certas"]):
            r.fora_da_lei[lei["certas"][int(m[1]) - 1]["id"]] = m[2].strip()
    if _FORA.search(parte.texto):
        parte.texto = re.sub(r"\n{3,}", "\n\n", _FORA.sub("", parte.texto)).strip()


# --- a conferência depois da escrita ------------------------------------------------------------------------------------------------------------------

@lru_cache(maxsize=512)
def _norma(lei: str, nome: str) -> re.Pattern[str]:
    """Os jeitos de escrever esta norma: pelo número com o ano, pelo nome inteiro e pela sigla."""
    limpo = _simples(nome)
    jeitos = [re.escape(limpo.split(" (")[0].strip())]
    if m := re.fullmatch(r"norma-regulamentadora-(\d+)-\d{4}", lei) or re.match(r"nr-?(\d+)\b", limpo):
        jeitos = [rf"nr\s*-?\s*0?{m[1]}\b(?!\.\d)", rf"norma regulamentadora (?:n\S* ?)?0?{m[1]}\b"]
    elif m := re.search(r"-(\d+)-(\d{4})$", lei):
        if m[1] != m[2]:
            com_ponto = f"{int(m[1]):,}".replace(",", r"\.?")
            jeitos.append(rf"\b{com_ponto}\s*(?:/\s*(?:{m[2]}|{m[2][2:]})\b|,? de (?:\d+o? de \w+ de )?{m[2]}\b)")
    return re.compile("|".join(f"(?:{j})" for j in jeitos if j))


def _cita(paragrafo: str, o: Mapping[str, Any]) -> bool:
    """O parágrafo cita o artigo desta norma. O artigo de número igual em outra norma não conta."""
    norma, artigo, texto = _norma(str(o["lei"]), str(o["nome"])), _simples(str(o["artigo"])), _simples(paragrafo)
    if not norma.search(texto):
        return False
    anexo, _, numero = artigo.rpartition(", ")
    if anexo and not re.search(rf"\b{re.escape(anexo)}\b", texto):
        return False
    numero = numero.removeprefix("art. ")
    if not re.fullmatch(r"\d+(-[a-z])?", numero):
        return bool(re.search(rf"(?<![\d.]){re.escape(numero)}(?!\d|\.\d)(?![a-z])", texto))
    for m in _LISTA_DE_ARTIGOS.finditer(texto):
        if not re.search(rf"(?<![\d.§-])(?<!§ )(?<!paragrafo ){re.escape(numero)}o?(?![\d-]|\.\d)", m[1]):
            continue
        depois, antes = re.split(r"\bart(?:igo)?s?\b", texto[m.end():m.end() + 200])[0], re.split(r"\bart(?:igo)?s?\b", texto[max(0, m.start() - 200):m.start()])[-1]
        segue = re.match(r"\s*d[aeo]s?\s", " " + depois)          # "art. 8º da Lei X" aponta para a frente, e "Lei X, art. 8º" aponta para trás
        if norma.search(depois if segue else antes):
            return True
    return False


def onde_esta(texto: str, o: Mapping[str, Any]) -> int:
    """O número do primeiro parágrafo que cita o artigo da obrigação, ou 0."""
    return next((n for n, p in enumerate((x for x in re.split(r"\n\s*\n", texto) if x.strip()), 1) if _cita(p, o)), 0)


def _na_parte(parte: Any, o: Mapping[str, Any]) -> str:
    if n := onde_esta(parte.texto, o):
        return f"parágrafo {n}"
    return "tabela" if any(_cita(" ".join(map(str, l)), o) for q in parte.quadros for l in q["linhas"]) else ""


def _avisar(parte: Any, trecho: str, porque: str) -> None:
    aviso = {"trecho": trecho[:300], "porque": porque}
    if aviso not in parte.avisos:
        parte.avisos.append(aviso)


def _entrar(r: Any, o: Mapping[str, Any]) -> dict[str, Any]:
    """Põe a frase fixa no fim da parte certa do termo. A parte que a pessoa corrigiu não muda: ela recebe o apontamento."""
    parte = parte_de(o, r.tipo, r.partes)
    if parte.ordem in set(r.da_pessoa):
        _avisar(parte, citacao(o), f"{NA_SUA_PARTE}{o['obriga']}")
        return {"destino": "aviso à pessoa", "parte": parte.ordem, "motivo": "a pessoa corrigiu esta parte, e o texto dela fica"}
    parte.texto = f"{parte.texto.rstrip()}\n\n{frase_fixa(o)}".strip()
    return {"destino": "frase fixa", "parte": parte.ordem, "onde": _na_parte(parte, o)}


def _lugar(r: Any, o: Mapping[str, Any]) -> dict[str, Any]:
    """O destino de uma obrigação certa: a parte que a cita, o estudo aprovado, o motivo escrito, o termo que ainda vem, ou a frase fixa."""
    certa = parte_de(o, r.tipo, r.partes)
    for p in sorted(r.partes, key=lambda p: p is not certa):
        if onde := _na_parte(p, o):
            return {"destino": "frase fixa" if frase_fixa(o) in p.texto else "texto", "parte": p.ordem, "onde": onde}
    if o["id"] in r.fora_da_lei:
        _avisar(certa, citacao(o), f"{FICOU_DE_FORA}{o['obriga']} O motivo: {r.fora_da_lei[o['id']]}")
        return {"destino": "fora", "motivo": r.fora_da_lei[o["id"]]}
    if r.tipo == "estudo_tecnico":
        return {"destino": "termo", "motivo": f"entra no termo de referência, na {NOMES[assunto(o)]}"}
    if r.estudo and onde_esta(r.estudo, o):
        return {"destino": "estudo", "motivo": "o estudo aprovado já traz esta obrigação com o artigo"}
    return _entrar(r, o)


def no_documento(r: Any) -> dict[str, Any]:
    """Dá um destino a cada obrigação certa, põe as da pessoa na lista dela e grava só a parte que mudou. Rodar de novo não repete nada."""
    antes = {p.ordem: (p.texto, list(p.avisos), list(p.exigencias)) for p in r.partes}
    destinos = []
    for o in r.lei["certas"]:
        destino = _lugar(r, o)
        destinos.append({"id": o["id"], "fonte": citacao(o), **destino})
        if destino.get("onde"):
            parte = next(p for p in r.partes if p.ordem == destino["parte"])
            if frase_fixa(o) in parte.texto and frase_fixa(o) not in parte.frases:
                parte.frases.append(frase_fixa(o))                 # texto fixo: nem a leitura nem o corte do fim mexem nele
            parte.exigencias = [*(e for e in parte.exigencias if e["id"] != f"lei-{o['id']}"), {"id": f"lei-{o['id']}", "texto": o["obriga"], "fonte": f"{citacao(o)} ({destino['onde']})"}]
    for o in r.lei["confira"]:
        parte = parte_de(o, r.tipo, r.partes)
        _avisar(parte, citacao(o), f"{CONFIRA}{str(o['obriga']).strip().rstrip('.')}." + (f" {str(o['motivo']).strip().rstrip('.')}." if o.get("motivo") else ""))
    for p in r.partes:
        if antes[p.ordem] != (p.texto, p.avisos, p.exigencias):
            r.gravar(p, p.exigencias)
    return {"certas": len(destinos), "confira": len(r.lei["confira"]), "destinos": destinos}


def para_o_leitor(lei: Mapping[str, Any]) -> str:
    """A mesma lista, para a leitura forte, no lugar do texto grande da lei (contato/redator_leitura_forte.py)."""
    return "\n".join([*(f"VALE NESTA COMPRA. {x}" for x in em_linhas(lei["certas"])),
                      *(f"A PESSOA AINDA CONFERE SE VALE, e por isso não está no documento. {citacao(o)}: {o['obriga']}" for o in lei["confira"])])


def no_registro(da_lei: Mapping[str, Any]) -> dict[str, Any]:
    """O resumo que vai para o registro: quantas certas, quantas em cada destino e o motivo da que ficou de fora."""
    destinos = da_lei.get("destinos") or []
    conta = {d: sum(x["destino"] == d for x in destinos) for d in dict.fromkeys(x["destino"] for x in destinos)}
    return {**{k: v for k, v in da_lei.items() if k != "destinos"}, "destinos": conta, "fora": [f"{x['fonte']}: {x['motivo']}"[:300] for x in destinos if x["destino"] == "fora"]}
