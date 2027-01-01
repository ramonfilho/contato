"""O dado que a pessoa corrige numa parte: o resto do documento só muda com o clique dela, frase ou quadro, e o termo aprovado só muda quando volta (27/12/2026).

Para que serve: ninguém procura o mesmo prazo em cinco partes. A página diz em uma linha o que foi trocado e onde, com um clique para desfazer.
Entrada: a ficha da compra com o que acabou de mudar (contato/ficha_guardada.py) e as partes gravadas dos documentos.
O que acontece:
1- a correção de uma parte não muda nenhuma outra. A página mostra cada frase e cada célula de quadro que ainda diz o valor de antes, a pessoa escolhe e um clique troca (`no_clique`).
   O edital e a minuta vão no mesmo envio, e por isso saem na mesma lista. O que ela não escolheu, ou disse que está certo assim, fica gravado com o nome dela;
2- cada parte trocada é uma linha nova em parte_do_documento, e a coluna `trocas` da ficha guarda a linha de antes e a de depois, e as frases que ficaram (`certas`). Desfazer põe a parte
   de antes de volta, só onde ninguém mexeu depois, e o aviso volta junto;
3- o Anexo I do edital é o termo aprovado, letra por letra. Ninguém corrige o anexo. Quando um dado muda depois da aprovação, `o_termo_diz_outra_coisa` diz qual, e o edital não segue
   assim. Quem está com a vez lê as frases dele e resolve com um clique: devolve o termo à secretaria, que escolhe o que muda, ou diz que está certo assim (fica gravado o nome);
4- o termo aprovado de novo vai para o Anexo I na mesma gravação, e a compra volta para o edital quando a requisição não fala do que mudou.
Saída: as partes gravadas e as trocas feitas. Quem usa: contato/documentos_do_processo.py e contato/compra_em_andamento.py.
Como se prova: tests/test_troca_do_dado.py e tests/test_percurso_dos_quatro_documentos.py.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from psycopg.types.json import Jsonb

from contato import anexo_do_termo, db, etapas_da_compra, ficha_guardada, verba_da_compra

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

def juntos(quem: Mapping[str, Any], compra: Mapping[str, Any], tipo: str) -> list[str]:
    """O documento da página e o que segue no mesmo envio (o edital e a minuta), se a pessoa pode mudar o texto deles agora."""
    todos = etapas_da_compra.DOCUMENTOS[etapas_da_compra.ETAPA_DO_DOCUMENTO[tipo]]
    return [t for t in sorted(todos, key=lambda t: t != tipo) if compra["documentos"].get(t) and etapas_da_compra.pode_mexer_no_texto(quem, compra, t)]


def cliques(v: db.Conexao, processo_id: int) -> list[dict[str, Any]]:
    """Cada troca, cada "está certo assim" e cada desfazer da compra, do mais antigo para o mais novo. O que foi desfeito sai com desfeito=True."""
    linhas = [dict(l) for l in v.execute("SELECT id, trocas, usuario_id, gravada_em FROM ficha_da_compra WHERE processo_id = %s AND trocas <> '[]' ORDER BY id", (processo_id,)).fetchall()]
    fora = {t["desfez"] for l in linhas for t in l["trocas"] if "desfez" in t}
    return [{**l, "desfeito": l["id"] in fora} for l in linhas]


def certas(linhas: Sequence[Mapping[str, Any]], documento_id: int) -> set[tuple[str, int, str]]:
    """As frases deste documento que alguém já disse que estão certas assim."""
    return {(t["chave"], x["ordem"], x["frase"]) for l in linhas if not l["desfeito"] for t in l["trocas"] if t.get("documento_id") == documento_id for x in t.get("certas", ())}


def para_escolher(v: db.Conexao, compra: Mapping[str, Any], tipos: Sequence[str], ficha: Mapping[str, Any], mudancas: Sequence[Mapping[str, Any]], linhas: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """As frases que a página mostra, na ordem dela: ficha_guardada.a_trocar, com o documento de cada uma."""
    saem = []
    for tipo in tipos if ficha and mudancas else ():
        d = compra["documentos"][tipo]["id"]
        prontas = [p for p in partes_de_agora(v, d) if p["estado"] == "pronta" and not anexo_do_termo.e_do_anexo(p["chave"])]
        ja_certas = certas(linhas, d)
        saem += [{**x, "tipo": tipo, "documento_id": d} for x in (*ficha_guardada.a_trocar(prontas, ficha, mudancas, ja_certas), *a_mao_com_a_resposta_velha(prontas, mudancas, ja_certas))]
    return saem


DA_RESPOSTA = "resposta:"          # a chave de uma resposta que mudou, com o nome do lugar dela (contato/resposta_no_documento.py)


def a_mao_com_a_resposta_velha(partes: Sequence[Mapping[str, Any]], mudancas: Sequence[Mapping[str, Any]], ja_certas: Collection[tuple[str, int, str]] = ()) -> list[dict[str, Any]]:
    """A resposta que mudou não troca a parte que a pessoa corrigiu à mão. Cada frase dela que ainda diz a resposta de antes sai aqui, no formato de ficha_guardada.a_trocar."""
    agora = {m["chave"]: m for m in mudancas if m["chave"].startswith(DA_RESPOSTA)}
    velhas = sorted({(m["chave"], m["antes"]) for m in mudancas if m["chave"] in agora and m["antes"] and m["antes"] != agora[m["chave"]]["agora"]})
    saem = []
    for p in partes if velhas else ():
        if p["por"] != "pessoa":
            continue
        textos = [(None, "", p.get("texto") or ""), *(([i, j, c], assunto, t) for i, j, c, assunto, t in ficha_guardada._celulas(p))]
        for chave, antes in velhas:
            d = agora[chave]
            for quadro, assunto, t in textos:
                for m in re.finditer(rf"(?<!\w){re.escape(antes)}(?!\w)", t):
                    de, ate = t.rfind("\n", 0, m.start()) + 1, (t + "\n").find("\n", m.end())
                    if (chave, p["ordem"], t[de:ate]) not in ja_certas:
                        saem.append({"chave": chave, "nome": d["nome"], "agora": d["agora"], "ordem": p["ordem"], "tabela": assunto, "antes": t[max(de, m.start() - 220):m.start()], "valor": m[0],
                                     "depois": t[m.end():min(ate, m.end() + 220)], "novo": d["agora"], "certo": True, "lugar": [quadro, m.start(), m.end()], "frase": t[de:ate]})
    return saem


def visto(itens: Sequence[Mapping[str, Any]]) -> str:
    """A marca do que estava na tela. Se alguém mudou uma destas frases ou o dado depois, a marca é outra, e o clique não troca nada."""
    return hashlib.sha256(json.dumps([[x[k] for k in ("documento_id", "ordem", "chave", "novo", "lugar", "frase")] for x in itens], ensure_ascii=False).encode()).hexdigest()[:32]


def no_clique(a: db.Conexao, processo_id: int, usuario_id: int, ficha: Mapping[str, Any], itens: Sequence[Mapping[str, Any]], escolhidas: Collection[int]) -> None:
    """As frases escolhidas passam a dizer o valor de agora, e as outras ficam gravadas como certas, com quem clicou. Sem nenhuma escolhida, a pessoa disse que está certo assim."""
    marca, saem = visto(itens), {}
    for d in dict.fromkeys(x["documento_id"] for x in itens):
        # a faixa conta a troca como ela ficou na frase: o valor que saiu e o que entrou na primeira escolhida, e não o texto inteiro do dado
        dita = {x["chave"]: x for _, x in sorted(((n, x) for n, x in enumerate(itens) if x["documento_id"] == d), key=lambda nx: (nx[0] in escolhidas, -nx[0]))}
        for p in partes_de_agora(a, d):
            dela = [(n, x) for n, x in enumerate(itens) if x["documento_id"] == d and x["ordem"] == p["ordem"]]
            troca = [x for n, x in dela if n in escolhidas and x["lugar"]]
            nova = ficha_guardada.nos_lugares(p, troca)
            para = inserir_parte(a, processo_id, d, usuario_id, p["por"], nova) if troca else None
            chaves = {x["chave"] for _, x in dela}
            ficam = [x for x in ficha_guardada.a_trocar([nova], ficha, [{"chave": x["chave"], "antes": x["valor"], "agora": x["agora"]} for _, x in dela]) if x["chave"] in chaves] if troca else [x for _, x in dela]
            for k in chaves:
                t = saem.setdefault((d, k), {"chave": k, "nome": dita[k]["nome"], "antes": dita[k]["valor"], "agora": dita[k]["novo"], "documento_id": d, "visto": marca, "partes": [], "certas": []})
                if any(y["chave"] == k for y in troca):
                    t["partes"].append({"ordem": p["ordem"], "de": p["id"], "para": para})
                t["certas"] += [{"ordem": p["ordem"], "frase": y["frase"]} for y in ficam if y["chave"] == k and (y["lugar"] or not escolhidas)]
    inserir_ficha(a, processo_id, itens[0]["documento_id"], usuario_id, "pessoa", ficha, [], list(saem.values()))


def feitas(compra: Mapping[str, Any], tipo: str, partes: Sequence[Mapping[str, Any]], linhas: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """O que mudou neste documento desde o último envio dele e continua valendo: [{troca, quando, usuario_id, dados: [{chave, nome, antes, agora, partes, certas}]}], com o número das partes."""
    documento, atuais = compra["documentos"][tipo], {p["id"] for p in partes}
    envio = max((x["feito_em"] for x in compra["andamentos"] if x["etapa"] == etapas_da_compra.ETAPA_DO_DOCUMENTO[tipo] and x["acao"] == "enviou"), default="")
    saem = []
    for l in linhas:
        dados = [{**{k: t[k] for k in ("chave", "nome", "antes", "agora")}, "partes": ns, "certas": cs} for t in l["trocas"] if not l["desfeito"] and l["gravada_em"] >= envio and t.get("documento_id") == documento["id"]
                 and any([ns := [x["ordem"] for x in t["partes"] if x["para"] in atuais], cs := sorted({x["ordem"] for x in t.get("certas", ())})])]
        if dados:
            saem.append(dict(troca=l["id"], quando=l["gravada_em"], usuario_id=l["usuario_id"], dados=dados))          # noqa: C408  # sem aspas: o teste do leitor lê o nome entre aspas como a pasta de dados
    return saem


def desfazer(a: db.Conexao, processo_id: int, documentos: Collection[int], usuario_id: int, troca: int) -> list[int] | None:
    """O texto de antes volta em cada parte daquela troca, e o aviso volta junto. A parte que alguém mudou depois fica como está. Volta o número das que voltaram, e None quando já foi desfeita."""
    linha = next((l for l in cliques(a, processo_id) if l["id"] == troca and not l["desfeito"]), None)
    dela, voltaram = [t for t in (linha or {"trocas": []})["trocas"] if t.get("documento_id") in documentos], []
    for d in {t["documento_id"] for t in dela}:
        atuais = {p["id"] for p in partes_de_agora(a, d)}
        for x in {x["ordem"]: x for t in dela if t["documento_id"] == d for x in t["partes"]}.values():
            antes = x["para"] in atuais and a.execute(f"SELECT {COLUNAS_DA_PARTE} FROM parte_do_documento WHERE id = %s AND documento_id = %s", (x["de"], d)).fetchone()
            if antes:
                inserir_parte(a, processo_id, d, usuario_id, antes["por"], dict(antes))
                voltaram.append(x["ordem"])
    if not voltaram and not any(t.get("certas") for t in dela):
        return None
    inserir_ficha(a, processo_id, dela[0]["documento_id"], usuario_id, "pessoa", ler_ficha(a, processo_id)[0], [], [{"desfez": troca}])
    return voltaram


# --- o termo aprovado, que é o Anexo I do edital ------------------------------------------------------------------------------------------------------

def mudou_depois_da_aprovacao(compra: Mapping[str, Any], mudancas: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """As mudanças da ficha de quando o termo já estava aprovado. A hora vai até o segundo, e a do mesmo segundo conta: entre corrigir e aprovar há um envio e outra pessoa.
    A verba não é um dado da ficha: quem diz se ela mudou é contato/dotacao_da_compra.py."""
    aprovado = next((x["feito_em"] for x in reversed(compra["andamentos"]) if x["etapa"] == DO_TERMO and x["acao"] == "aprovou"), None)
    return [m for m in mudancas if aprovado and m["quando"] >= aprovado]


def no_termo_aprovado(v: db.Conexao, compra: Mapping[str, Any], ficha: Mapping[str, Any], mudancas: Sequence[Mapping[str, Any]], linhas: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """As frases do termo aprovado que ainda dizem o valor de antes de um dado que mudou depois da aprovação. Só as que falam dele com certeza e que ninguém disse que estão certas,
    porque elas seguram o edital. Vazio enquanto o termo não está aprovado."""
    depois = mudou_depois_da_aprovacao(compra, mudancas)
    if not compra["documentos"].get(TERMO) or not depois or etapas_da_compra.estado_do_documento(compra, TERMO) != "aprovado":
        return []
    return [x for x in para_escolher(v, compra, [TERMO], ficha, depois, linhas) if x["certo"] or x["lugar"] is None]


def o_termo_diz_outra_coisa(v: db.Conexao, compra: Mapping[str, Any], ficha: Mapping[str, Any], mudancas: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """O que segura o edital, uma vez por dado, no formato de ficha_guardada.por_dado."""
    return ficha_guardada.por_dado(no_termo_aprovado(v, compra, ficha, mudancas, cliques(v, compra["processo"]["id"])))


def a_verba_do_termo(v: db.Conexao, compra: Mapping[str, Any]) -> dict[str, Any] | None:
    """O que mudou na verba da compra depois de o termo ser aprovado, ou nada."""
    from contato import dotacao_da_compra  # só aqui: ele lê o complemento do pedido, e o resto deste arquivo não precisa dele
    termo = compra["documentos"].get(TERMO)
    return dotacao_da_compra.no_termo_aprovado(v, compra, partes_de_agora(v, termo["id"])) if termo else None


def motivo_de_devolver(diferente: Sequence[Mapping[str, Any]], verba: Mapping[str, Any] | None = None) -> str:
    """O motivo sai pronto, porque o sistema sabe o que mudou."""
    ditos = [f"Dotação orçamentária: o termo foi aprovado com {verba['antes'] or 'a verba em branco'}, e agora vale {verba['agora']}. O texto já diz a nova. Confira e envie de novo."] if verba else []
    ditos += [f"{d['nome']}: o termo diz “{d['aqui']}”, e agora vale “{d['agora']}”." for d in diferente]
    return ("O termo aprovado precisa dizer o mesmo que o resto da compra. " + " ".join(ditos))[:2000]


def _sem_a_verba(parte: Mapping[str, Any]) -> tuple[str, str, Any]:
    """O que se compara de uma parte. O termo escrito antes de a marca existir ainda traz o código no texto, e a cópia dele no edital já não traz."""
    nova = verba_da_compra.parte_para_guardar(parte, [])
    return parte["titulo"], nova["texto"] or "", nova["quadros"]


def _anexo_velho(a: db.Conexao, compra: Mapping[str, Any]) -> list[tuple[dict[str, Any] | None, dict[str, Any]]]:
    """(a parte do edital, como ela tem de ser) de cada seção do Anexo I que não é o termo aprovado. A parte vem vazia quando o edital não tem a seção."""
    edital, termo = compra["documentos"].get("edital"), compra["documentos"].get(TERMO)
    tem = {p["chave"]: p for p in partes_de_agora(a, edital["id"]) if anexo_do_termo.e_do_anexo(p["chave"])} if edital and termo else {}
    certas = {chave: {"titulo": titulo, "texto": texto, "quadros": quadros} for chave, titulo, texto, quadros in anexo_do_termo.partes(partes_de_agora(a, termo["id"]))} if tem else {}
    errado = [(tem.get(k), certa) for k, certa in certas.items() if k not in tem or _sem_a_verba(tem[k]) != _sem_a_verba(certa)]
    return errado + [(None, tem[k]) for k in tem if k not in certas]


def o_que_impede_o_edital(a: db.Conexao, compra: Mapping[str, Any]) -> str | None:
    """Por que o edital ainda não segue: um dado mudou depois da aprovação do termo, ou o Anexo I não é o termo aprovado."""
    if a_verba_do_termo(a, compra):
        return "o termo foi aprovado com outra dotação. Devolva o termo à secretaria, que confere e envia de novo"
    ficha, mudancas = ler_ficha(a, compra["processo"]["id"])
    if diferente := o_termo_diz_outra_coisa(a, compra, ficha, mudancas):
        return f"o termo aprovado ainda diz de outro jeito: {', '.join(d['nome'].lower() for d in diferente)}. Devolva o termo, ou diga na página do edital que está certo assim"
    return "o Anexo I não é o termo aprovado. Escreva o edital de novo" if _anexo_velho(a, compra) else None


def o_termo_foi_aprovado(a: db.Conexao, usuario_id: int, compra: Mapping[str, Any]) -> str | None:
    """O termo que tinha voltado do edital foi aprovado de novo: o Anexo I passa a ser o texto de agora. O que o edital e a minuta ainda dizem de outro jeito aparece na página do edital.
    Volta a etapa seguinte quando ela não é a de sempre: o edital, se a requisição não fala de nada do que mudou, nem da forma da compra."""
    processo_id = compra["processo"]["id"]
    for p, certa in _anexo_velho(a, compra):
        if p:
            inserir_parte(a, processo_id, compra["documentos"]["edital"]["id"], usuario_id, "sistema", {**p, **certa})
    if not etapas_da_compra.a_requisicao_ainda_serve(compra):
        return None
    ficha, mudancas = ler_ficha(a, processo_id)
    requisicao = compra["documentos"].get("requisicao")
    if not requisicao or ficha_guardada.diferencas(partes_de_agora(a, requisicao["id"]), ficha, mudancas, certas(cliques(a, processo_id), requisicao["id"])):
        return None
    from contato import dotacao_da_compra  # só aqui: ele lê o complemento do pedido, e o resto deste arquivo não precisa dele
    return None if dotacao_da_compra.depois_do_sim(a, compra) else "edital"
