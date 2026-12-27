"""O dado que a pessoa corrige numa parte muda sozinho no resto do documento, e o termo aprovado só muda quando volta (27/12/2026).

Para que serve: ninguém procura o mesmo prazo em cinco partes. A página diz em uma linha o que foi trocado e onde, com um clique para desfazer.
Entrada: a ficha da compra com o que acabou de mudar (contato/ficha_guardada.py) e as partes gravadas dos documentos.
O que acontece:
1- a correção de uma parte leva o valor novo às outras partes do documento que ainda não foi enviado. O edital e a minuta vão no mesmo envio, e por isso mudam juntos. A parte que uma
   pessoa escreveu e a frase que pode ser de outro assunto não mudam sozinhas: a página mostra o lugar, e um clique troca (`no_clique`);
2- cada parte trocada é uma linha nova em parte_do_documento, e a coluna `trocas` da ficha guarda a linha de antes e a de depois. Desfazer põe a de antes de volta, e só na parte que
   ninguém mexeu depois;
3- o Anexo I do edital é o termo aprovado, letra por letra. Ninguém corrige o anexo. Quando um dado muda depois da aprovação, `o_termo_diz_outra_coisa` diz qual, e o edital não segue
   assim. Quem está com a vez devolve o termo com um clique (contato/documentos_do_processo.py), e ele volta à secretaria já com o valor novo no lugar;
4- o termo aprovado de novo vai para o Anexo I na mesma gravação, e a compra volta para o edital quando a requisição não fala do que mudou.
Saída: as partes gravadas e as trocas feitas. Quem usa: contato/documentos_do_processo.py e contato/compra_em_andamento.py.
Como se prova: tests/test_troca_do_dado.py e tests/test_percurso_dos_quatro_documentos.py.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from psycopg.types.json import Jsonb

from contato import anexo_do_termo, db, etapas_da_compra, ficha_guardada

COLUNAS_DA_PARTE = "id, ordem, chave, titulo, estado, texto, quadros, avisos, exigencias, por, usuario_id, gravada_em"
# a parte de agora é a linha mais nova de cada ordem
PARTES_DE_AGORA = f"SELECT DISTINCT ON (ordem) {COLUNAS_DA_PARTE} FROM parte_do_documento WHERE documento_id = %s ORDER BY ordem, id DESC"
TERMO, DO_TERMO = "termo_de_referencia", "termo-de-referencia"


def partes_de_agora(a: db.Conexao, documento_id: int) -> list[dict[str, Any]]:
    return [dict(p) for p in a.execute(PARTES_DE_AGORA, (documento_id,)).fetchall()]


def inserir_parte(a: db.Conexao, processo_id: int, documento_id: int, usuario_id: int, por: str, parte: Mapping[str, Any]) -> int:
    return a.execute("INSERT INTO parte_do_documento (processo_id, documento_id, ordem, chave, titulo, estado, texto, quadros, avisos, exigencias, por, usuario_id, gravada_em) "
                     "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                     (processo_id, documento_id, parte["ordem"], parte["chave"], parte["titulo"], parte["estado"], parte["texto"], Jsonb(parte["quadros"]), Jsonb(parte["avisos"]),
                      Jsonb(parte["exigencias"]), por, usuario_id, db.agora_iso())).fetchone()["id"]


def ler_ficha(a: db.Conexao, processo_id: int) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """(a ficha de agora, tudo o que já mudou nela, do mais antigo para o mais novo). Vazia quando nenhum documento a decidiu ainda."""
    ultima = a.execute("SELECT ficha FROM ficha_da_compra WHERE processo_id = %s ORDER BY id DESC LIMIT 1", (processo_id,)).fetchone()
    linhas = a.execute("SELECT f.mudou, f.por, f.usuario_id, f.gravada_em, d.tipo FROM ficha_da_compra f JOIN documento_do_processo d ON d.id = f.documento_id "
                       "WHERE f.processo_id = %s AND f.mudou <> '[]' ORDER BY f.id", (processo_id,)).fetchall() if ultima else []
    return (dict(ultima["ficha"]) if ultima else {}), [{**m, "por": l["por"], "usuario_id": l["usuario_id"], "quando": l["gravada_em"], "onde": l["tipo"]} for l in linhas for m in l["mudou"]]


def inserir_ficha(a: db.Conexao, processo_id: int, documento_id: int, usuario_id: int, por: str, ficha: Mapping[str, Any], mudou: Sequence[Mapping[str, str]],
                  trocas: Sequence[Mapping[str, Any]] = ()) -> None:
    a.execute("INSERT INTO ficha_da_compra (processo_id, documento_id, ficha, mudou, trocas, por, usuario_id, gravada_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
              (processo_id, documento_id, Jsonb(ficha), Jsonb(list(mudou)), Jsonb(list(trocas)), por, usuario_id, db.agora_iso()))


# --- a troca nas outras partes ------------------------------------------------------------------------------------------------------------------------

def no_documento(a: db.Conexao, processo_id: int, documento_id: int, usuario_id: int, ficha: Mapping[str, Any], mudou: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Leva o valor novo às partes prontas do documento: [{chave, nome, antes, agora, documento_id, partes: [{ordem, de, para}]}]. O Anexo I fica de fora: ele é o termo aprovado."""
    prontas = [p for p in partes_de_agora(a, documento_id) if p["estado"] == "pronta" and not anexo_do_termo.e_do_anexo(p["chave"])]
    novas, feitas = ficha_guardada.trocar(prontas, ficha, mudou)
    linhas = {p["ordem"]: {"ordem": p["ordem"], "de": p["id"], "para": inserir_parte(a, processo_id, documento_id, usuario_id, p["por"], n)}
              for p, n in zip(prontas, novas, strict=True) if (p["texto"] or "", p["quadros"]) != (n["texto"] or "", n["quadros"])}
    return [{**t, "documento_id": documento_id, "partes": [linhas[o] for o in t["partes"] if o in linhas]} for t in feitas]


def no_que_vai_junto(a: db.Conexao, quem: Mapping[str, Any], compra: Mapping[str, Any], tipo: str, ficha: Mapping[str, Any], mudou: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """A troca no documento corrigido e no que segue no mesmo envio (o edital e a minuta). O documento já enviado não muda."""
    juntos = [compra["documentos"][t]["id"] for t in etapas_da_compra.DOCUMENTOS[etapas_da_compra.ETAPA_DO_DOCUMENTO[tipo]]
              if compra["documentos"].get(t) and etapas_da_compra.pode_mexer_no_texto(quem, compra, t)]
    return [t for d in juntos for t in no_documento(a, compra["processo"]["id"], d, quem["id"], ficha, mudou)]


def no_clique(a: db.Conexao, processo_id: int, documento_id: int, usuario_id: int, atual: Mapping[str, Any], chave: str, duvida: bool) -> int | None:
    """A pessoa mandou trocar o dado numa parte que o sistema não troca sozinho: a que alguém escreveu à mão, ou a frase que pode ser de outro assunto. Volta a linha nova da parte, e o
    Desfazer vale para ela também. None quando não há mais o que trocar ali."""
    ficha, mudancas = ler_ficha(a, processo_id)
    if not ficha or not (dela := [m for m in mudancas if m["chave"] == chave]):
        return None
    nova = ficha_guardada.trocar_aqui(atual, ficha, mudancas, chave, not duvida)
    if (atual["texto"] or "", atual["quadros"]) == (nova["texto"], nova["quadros"]):
        return None
    para = inserir_parte(a, processo_id, documento_id, usuario_id, atual["por"], nova)
    feita = {"chave": chave, "nome": ficha_guardada.nome(chave), "antes": dela[-1]["antes"], "agora": ficha_guardada.valores(ficha)[chave]}
    inserir_ficha(a, processo_id, documento_id, usuario_id, "pessoa", ficha, [], [{**feita, "documento_id": documento_id, "partes": [{"ordem": atual["ordem"], "de": atual["id"], "para": para}]}])
    return para


def feitas(v: db.Conexao, compra: Mapping[str, Any], tipo: str, partes: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """O que o sistema trocou neste documento desde o último envio dele, e que continua no texto: [{troca, quando, usuario_id, dados: [{chave, nome, antes, agora, partes}]}]."""
    documento, atuais = compra["documentos"][tipo], {p["id"] for p in partes}
    envio = max((x["feito_em"] for x in compra["andamentos"] if x["etapa"] == etapas_da_compra.ETAPA_DO_DOCUMENTO[tipo] and x["acao"] == "enviou"), default="")
    saem = []
    for l in v.execute("SELECT id, trocas, usuario_id, gravada_em FROM ficha_da_compra WHERE processo_id = %s AND trocas <> '[]' AND gravada_em >= %s ORDER BY id", (compra["processo"]["id"], envio)).fetchall():
        dados = [{**{k: t[k] for k in ("chave", "nome", "antes", "agora")}, "partes": ns} for t in l["trocas"]
                 if t["documento_id"] == documento["id"] and (ns := [x["ordem"] for x in t["partes"] if x["para"] in atuais])]
        if dados:
            saem.append(dict(troca=l["id"], quando=l["gravada_em"], usuario_id=l["usuario_id"], dados=dados))          # sem aspas: o teste do leitor lê o nome entre aspas como a pasta de dados
    return saem


def desfazer(a: db.Conexao, processo_id: int, documento_id: int, usuario_id: int, troca: int) -> list[int]:
    """Põe de volta o texto de antes em cada parte daquela troca. A parte que alguém mudou depois fica como está. Volta o número das que voltaram."""
    linha = a.execute("SELECT trocas FROM ficha_da_compra WHERE id = %s AND processo_id = %s", (troca, processo_id)).fetchone()
    atuais, voltaram = {p["id"] for p in partes_de_agora(a, documento_id)}, []
    for x in {x["ordem"]: x for t in (linha["trocas"] if linha else []) if t["documento_id"] == documento_id for x in t["partes"]}.values():
        antes = x["para"] in atuais and a.execute(f"SELECT {COLUNAS_DA_PARTE} FROM parte_do_documento WHERE id = %s AND documento_id = %s", (x["de"], documento_id)).fetchone()
        if antes:
            inserir_parte(a, processo_id, documento_id, usuario_id, antes["por"], dict(antes))
            voltaram.append(x["ordem"])
    return voltaram


# --- o termo aprovado, que é o Anexo I do edital ------------------------------------------------------------------------------------------------------

def mudou_depois_da_aprovacao(compra: Mapping[str, Any], mudancas: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """As mudanças da ficha de quando o termo já estava aprovado. A hora vai até o segundo, e a do mesmo segundo conta: entre corrigir e aprovar há um envio e outra pessoa."""
    aprovado = next((x["feito_em"] for x in reversed(compra["andamentos"]) if x["etapa"] == DO_TERMO and x["acao"] == "aprovou"), None)
    return [m for m in mudancas if aprovado and m["quando"] >= aprovado]


def o_termo_diz_outra_coisa(v: db.Conexao, compra: Mapping[str, Any], ficha: Mapping[str, Any], mudancas: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """O dado que mudou depois da aprovação do termo e que ele ainda diz do jeito antigo, no formato de ficha_guardada.diferencas. Vazio enquanto o termo não está aprovado."""
    termo, depois = compra["documentos"].get(TERMO), mudou_depois_da_aprovacao(compra, mudancas)
    if not termo or not depois or etapas_da_compra.estado_do_documento(compra, TERMO) != "aprovado":
        return []
    return ficha_guardada.diferencas(partes_de_agora(v, termo["id"]), ficha, depois)


def motivo_de_devolver(diferente: Sequence[Mapping[str, Any]]) -> str:
    """O motivo sai pronto, porque o sistema sabe o que mudou."""
    ditos = [f"{d['nome']}: o termo diz “{d['aqui']}”, e agora vale “{d['agora']}”." for d in diferente]
    return ("O termo aprovado precisa dizer o mesmo que o resto da compra. " + " ".join(ditos))[:2000]


def _anexo_velho(a: db.Conexao, compra: Mapping[str, Any]) -> list[tuple[dict[str, Any] | None, dict[str, Any]]]:
    """(a parte do edital, como ela tem de ser) de cada seção do Anexo I que não é o termo aprovado. A parte vem vazia quando o edital não tem a seção."""
    edital, termo = compra["documentos"].get("edital"), compra["documentos"].get(TERMO)
    tem = {p["chave"]: p for p in partes_de_agora(a, edital["id"]) if anexo_do_termo.e_do_anexo(p["chave"])} if edital and termo else {}
    certas = {chave: {"titulo": titulo, "texto": texto, "quadros": quadros} for chave, titulo, texto, quadros in anexo_do_termo.partes(partes_de_agora(a, termo["id"]))} if tem else {}
    errado = [(tem.get(k), certa) for k, certa in certas.items() if k not in tem or (tem[k]["titulo"], tem[k]["texto"] or "", tem[k]["quadros"]) != (certa["titulo"], certa["texto"], certa["quadros"])]
    return errado + [(None, tem[k]) for k in tem if k not in certas]


def o_que_impede_o_edital(a: db.Conexao, compra: Mapping[str, Any]) -> str | None:
    """Por que o edital ainda não segue: um dado mudou depois da aprovação do termo, ou o Anexo I não é o termo aprovado."""
    ficha, mudancas = ler_ficha(a, compra["processo"]["id"])
    if diferente := o_termo_diz_outra_coisa(a, compra, ficha, mudancas):
        return f"o termo aprovado ainda diz de outro jeito: {', '.join(d['nome'].lower() for d in diferente)}. Devolva o termo, ou volte o dado no edital"
    return "o Anexo I não é o termo aprovado. Escreva o edital de novo" if _anexo_velho(a, compra) else None


def o_termo_foi_aprovado(a: db.Conexao, usuario_id: int, compra: Mapping[str, Any]) -> str | None:
    """O termo que tinha voltado do edital foi aprovado de novo: o Anexo I passa a ser o texto de agora, e o edital e a minuta ganham o que a secretaria mudou nele. Volta a etapa
    seguinte quando ela não é a de sempre: o edital, se a requisição não fala de nada do que mudou."""
    processo_id = compra["processo"]["id"]
    for p, certa in _anexo_velho(a, compra):
        if p:
            inserir_parte(a, processo_id, compra["documentos"]["edital"]["id"], usuario_id, "sistema", {**p, **certa})
    volta = compra["movimentos"][-1] if compra["movimentos"] else {}
    if volta.get("tipo") != "devolucao" or volta.get("para_etapa") != DO_TERMO:
        return None
    ficha, mudancas = ler_ficha(a, processo_id)
    novas = [m for m in mudancas if m["quando"] >= volta["feito_em"]]
    trocas = [t for tipo in etapas_da_compra.DOCUMENTOS["edital"] if compra["documentos"].get(tipo) for t in no_documento(a, processo_id, compra["documentos"][tipo]["id"], usuario_id, ficha, novas)] if novas else []
    if trocas:
        inserir_ficha(a, processo_id, compra["documentos"]["edital"]["id"], usuario_id, "sistema", ficha, [], trocas)
    requisicao = compra["documentos"].get("requisicao")
    if volta["de_etapa"] != "edital" or not requisicao or ficha_guardada.diferencas(partes_de_agora(a, requisicao["id"]), ficha, mudancas):
        return None
    return "edital"
