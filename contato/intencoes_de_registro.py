"""Quem está abrindo registro de preços do mesmo item, e se a secretaria entra junto (Decreto municipal 846/2023, artigo 12. Decisão 424, 02/01/2027).

Para que serve: a intenção de registro de preços é o aviso de um órgão de que vai comprar, para outros entrarem na mesma compra. O decreto manda consultar as intenções antes de cada compra e decidir se
entra. Antes a pessoa abria o site do governo e procurava. Agora o sistema procura na cópia que ele faz todo dia útil, e a pessoa só responde quando alguém compra o mesmo item.
Entrada: a lista e os itens que contato/copia_das_intencoes.py lê dos dados abertos do Compras.gov.br, e os itens da compra, com o código do Catálogo Federal.
O que acontece:
1- a cópia (`estado`, `conferir`, `gravar`) guarda uma linha por intenção no prazo e relê os itens de todas uma vez por dia útil. Os itens guardados só saem quando os novos chegam inteiros. A que não pôde
   ser lida fica com os de antes e com a data deles (lida_em), e é tentada de novo no dia seguinte. A hora da cópia anda quando todas foram tentadas no dia;
2- a procura (`ler`) é pelo código do item, sem IA. Com intenção sem leitura, a página diz quantas são, e não diz que ninguém compra;
3- a resposta (`responder`) guarda o que a compra viu, com Entrar ou Não entrar. Com a entrega só em outro estado, a página sugere Não entrar. No mesmo estado ela não sugere nada;
4- enquanto o estudo está com a secretaria, `ler` compara o guardado com a cópia de agora. O que mudou vai em `mudou`, e a resposta é pedida de novo. Depois do envio vale o guardado;
5- o estudo técnico leva um quadro, e a justificativa de seguir sem ele, um parágrafo (contato/frases_das_intencoes.py).
Saída: compra["intencoes"]. Antes das migrações 0081 e 0082, compra["intencoes"] é None, e a página diz que a consulta ainda não foi feita.
Nada é enviado a outro órgão: quem entra faz o pedido dela no Compras.gov.br.
Como se prova: tests/test_intencoes_de_registro.py.
"""
from __future__ import annotations

import datetime as dt
import functools
import re
from collections.abc import Mapping, Sequence
from typing import Any

from psycopg.types.json import Jsonb

from contato import acesso_do_piloto, config, db, etapas_da_compra
from contato.frases_das_intencoes import ENTRAR, NAO, a_escolhida, dia, numero, o_prazo_terminou, pode_entrar, venceu, vista

CHAVE_DA_COPIA, FORA_DO_FORMATO = "intencoes_de_registro_copiadas_em", "intencoes_de_registro_fora_do_formato"
A_COPIA_JA_RODOU = 8          # as duas primeiras chamadas do dia são às 5 e às 7 horas (contato/lambdas/compras_leitor.py)
FORA_DO_PRAZO = "Essa compra não aceita mais pedido para entrar. A página mostra as de agora."
A_LISTA_MUDOU = "A lista de compras de outros órgãos mudou depois que você abriu a página. Veja a de agora e responda de novo."
NAO_MUDA_MAIS = "A resposta não muda mais aqui: o estudo técnico já foi enviado, ou esta parte é de outro setor."


class EntradaInvalida(ValueError):
    """A cópia mandou uma lista que não pode ser gravada."""


def _agora() -> dt.datetime:
    return dt.datetime.now(db.FUSO)


# ---------- a cópia ----------

def no_banco(con: Any) -> bool:
    """A coluna é da migração 0082, a última que este arquivo usa."""
    return con.execute("SELECT EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass('consulta_as_intencoes') AND attname = 'sem_leitura' AND NOT attisdropped) AS tem").fetchone()["tem"]


def _anotado(con: db.Conexao, chave: str) -> str | None:
    linha = con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s", (chave,)).fetchone()
    return linha["valor"] if linha else None


def _anotar(con: db.Conexao, chave: str, valor: str) -> None:
    con.execute("INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s) ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor", (chave, valor))


def estado(con: db.Conexao) -> dict[str, Any]:
    """A hora da última cópia inteira. Antes da migração não há onde guardar, e o relógio não pede nada ao governo."""
    return {"copiada_em": _anotado(con, CHAVE_DA_COPIA)} if no_banco(con) else {"copiada_em": None, "sem_a_tabela": True}


def _fechar(con: db.Conexao, hoje: str) -> list[dict[str, Any]]:
    """As que ninguém tentou ler hoje, em ordem sorteada. Quando não sobra nenhuma a cópia está inteira, e a hora que vale é a da leitura da lista, e não a do último item."""
    faltam = [dict(l) for l in con.execute("SELECT unidade, ano, sequencial FROM intencao_de_registro_de_precos WHERE vale AND (tentada_em IS NULL OR tentada_em < %s) ORDER BY random()", (hoje,)).fetchall()]
    if not faltam and (vista_em := con.execute("SELECT max(vista_em) AS em FROM intencao_de_registro_de_precos WHERE vale").fetchone()["em"]):
        _anotar(con, CHAVE_DA_COPIA, vista_em.astimezone(db.FUSO).isoformat(timespec="seconds"))
    return faltam


def conferir(con: db.Conexao, lista: Sequence[Mapping[str, Any]], fora_do_formato: Sequence[Mapping[str, Any]], hoje: str) -> dict[str, Any]:
    """Guarda a lista inteira das intenções no prazo e volta as que falta ler hoje. A que saiu dela deixa de valer. A linha fora do formato não derruba as outras: a intenção que já estava na cópia continua
    nela, e a que não estava conta como sem leitura."""
    if not lista:          # o governo nunca ficou sem nenhuma: lista vazia é falha da leitura, e gravada ela diria que ninguém está comprando
        raise EntradaInvalida("a lista das intencoes veio vazia, e nada foi gravado")
    with db.escrever(con):
        agora = con.execute("SELECT now() AS em").fetchone()["em"]
        con.execute(
            "INSERT INTO intencao_de_registro_de_precos (unidade, ano, sequencial, orgao, aberta_em, fim_em, vista_em) "
            "SELECT unidade, ano, sequencial, orgao, aberta_em, fim_em, %s FROM jsonb_to_recordset(%s) AS x (unidade text, ano int, sequencial int, orgao text, aberta_em date, fim_em date) "
            "ON CONFLICT (unidade, ano, sequencial) DO UPDATE SET orgao = excluded.orgao, aberta_em = excluded.aberta_em, fim_em = excluded.fim_em, vale = true, vista_em = excluded.vista_em",
            (agora, Jsonb([dict(x) for x in lista])))
        ficam = con.execute("UPDATE intencao_de_registro_de_precos t SET vista_em = %s FROM jsonb_to_recordset(%s) AS x (unidade text, ano int, sequencial int) "
                            "WHERE t.vale AND (t.unidade, t.ano, t.sequencial) = (x.unidade, x.ano, x.sequencial)", (agora, Jsonb([dict(x) for x in fora_do_formato]))).rowcount
        _anotar(con, FORA_DO_FORMATO, str(len(fora_do_formato) - ficam))
        sairam = con.execute("UPDATE intencao_de_registro_de_precos SET vale = false WHERE vale AND vista_em < %s", (agora,)).rowcount
        # a que o governo tirou antes do prazo guarda os itens, porque ela pode voltar à lista
        con.execute("UPDATE intencao_de_registro_de_precos SET itens = NULL, codigos = '{}' WHERE NOT vale AND itens IS NOT NULL AND fim_em < %s", (hoje,))
        return {"na_lista": len(lista), "sairam": sairam, "faltam": _fechar(con, hoje)}


def gravar(con: db.Conexao, unidade: str, ano: int, sequencial: int, itens: Sequence[Mapping[str, Any]], hoje: str) -> dict[str, Any]:
    """Os itens de uma intenção, todos de uma vez. Sem nenhum item ela não foi lida: fica o que havia, e ela só é tentada de novo no dia seguinte. Repetir dá no mesmo."""
    qual = (unidade, ano, sequencial)
    with db.escrever(con):
        if itens:
            mudou = con.execute("UPDATE intencao_de_registro_de_precos SET itens = %s, codigos = %s, lida_em = %s, tentada_em = %s WHERE unidade = %s AND ano = %s AND sequencial = %s AND vale",
                                (Jsonb([dict(i) for i in itens]), sorted({i["codigo"] for i in itens if i.get("codigo")}), hoje, hoje, *qual)).rowcount
        else:
            mudou = con.execute("UPDATE intencao_de_registro_de_precos SET tentada_em = %s WHERE unidade = %s AND ano = %s AND sequencial = %s AND vale", (hoje, *qual)).rowcount
        return {"gravada": bool(mudou), "faltam": len(_fechar(con, hoje))}


# ---------- a procura ----------

def codigo_do_item(tipo: str, codigo: Any) -> str | None:
    """'material 407218'. O número do material e o do serviço se repetem, e por isso o tipo vai junto."""
    return f"{tipo} {int(codigo)}" if codigo is not None else None


@functools.cache
def _estado_da_prefeitura() -> str:
    return str(config.carregar("compras").dados["uf"])


def em_dia(copiada_em: str | None, agora: dt.datetime) -> bool:
    """A cópia roda de segunda a sexta, de manhã cedo. Ela está em dia quando a última que deu certo é a do dia útil em que a mais nova já devia ter rodado."""
    if copiada_em is None:
        return False
    dia = agora.date() if agora.hour >= A_COPIA_JA_RODOU else agora.date() - dt.timedelta(days=1)
    while dia.weekday() > 4:
        dia -= dt.timedelta(days=1)
    return dt.datetime.fromisoformat(copiada_em).date() >= dia


_SEM_LEITURA = "(lida_em IS NULL OR lida_em < tentada_em)"          # nunca chegou, ou a última tentativa falhou


def _achadas(con: db.Conexao, codigos: list[str], hoje: dt.date) -> list[dict[str, Any]]:
    """As intenções no prazo com um destes códigos, as de entrega no mesmo estado primeiro e, dentro de cada grupo, a que acaba antes. A que a última cópia não conseguiu ler leva a data dos itens."""
    if not codigos:
        return []
    saem, daqui = [], _estado_da_prefeitura()
    for l in con.execute(f"SELECT unidade, ano, sequencial, orgao, fim_em, itens, lida_em, {_SEM_LEITURA} AS velha FROM intencao_de_registro_de_precos "
                         "WHERE vale AND fim_em >= %s AND codigos && %s ORDER BY fim_em, unidade, ano, sequencial", (hoje, codigos)).fetchall():
        itens = [{**i, "lugares": sorted(i["lugares"], key=lambda x: x.get("uf") != daqui)} for i in l["itens"] if i.get("codigo") in codigos]
        estados = {x["uf"] for i in itens for x in i["lugares"] if x.get("uf")}
        saem.append({"qual": f'{l["unidade"]}-{l["ano"]}-{l["sequencial"]}', "unidade": l["unidade"], "numero": f'{l["sequencial"]}/{l["ano"]}', "orgao": l["orgao"],
                     "fim_em": l["fim_em"].isoformat(), "no_estado": daqui in estados if estados else None, "itens": itens, **({"lida_em": l["lida_em"].isoformat()} if l["velha"] and l["lida_em"] else {})})
    return sorted(saem, key=lambda a: a["no_estado"] is not True)


def _sem_leitura(con: db.Conexao, hoje: dt.date, achadas: Sequence[Mapping[str, Any]]) -> int:
    """Quantas intenções no prazo a cópia não conseguiu ler, fora as que a página já mostra com a data."""
    quantas = con.execute(f"SELECT count(*) AS n FROM intencao_de_registro_de_precos WHERE vale AND fim_em >= %s AND {_SEM_LEITURA}", (hoje,)).fetchone()["n"]
    return quantas + int(_anotado(con, FORA_DO_FORMATO) or 0) - sum("lida_em" in a for a in achadas)


def sugestao(achadas: Sequence[Mapping[str, Any]]) -> str | None:
    """Não entrar, quando todas entregam só em outro estado. A que entrega aqui, e a que não diz onde entrega, deixam a pessoa escolher."""
    return NAO if achadas and all(a["no_estado"] is False for a in achadas) else None


def _vazio(itens: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {"codigos": sorted({c for i in itens if (c := codigo_do_item(i["tipo"], i["codigo"]))}), "sem_codigo": [i["texto"] for i in itens if i["codigo"] is None], "achadas": [], "sem_leitura": 0,
            "resposta": None, "qual": None, "usuario_id": None, "gravada_em": None, "copiada_em": None, "em_dia": False, "gravada": False, "sugestao": None, "mudou": [], "antes": None, "respostas": []}


def _dita(linha: Mapping[str, Any]) -> dict[str, Any]:
    """Uma resposta que alguém deu, para o histórico e para a frase da resposta de antes."""
    return {**{k: linha[k] for k in ("resposta", "qual", "usuario_id", "gravada_em")}, **{k: (a_escolhida(linha) or {}).get(k) for k in ("orgao", "numero")}}


def a_gravada(v: db.Conexao, processo_id: int, itens: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """O que a compra já viu, com a resposta, lido em nome da pessoa. gravada é falso quando ela ainda não consultou, ou quando os itens mudaram depois. None antes da migração.
    `respostas` tem todas as que foram dadas, para o histórico, e `antes` é a última dada a estes itens, quando a consulta mais nova ficou sem resposta."""
    if not no_banco(v):
        return None
    n = _vazio(itens)
    linhas = v.execute("SELECT codigos, copiada_em, achadas, sem_leitura, resposta, qual, usuario_id, gravada_em FROM consulta_as_intencoes WHERE processo_id = %s ORDER BY id DESC", (processo_id,)).fetchall()
    n["respostas"] = [_dita(l) for l in linhas if l["resposta"]]
    if not linhas or linhas[0]["codigos"] != n["codigos"]:
        return n
    ultima = linhas[0]
    copiada = ultima["copiada_em"].astimezone(db.FUSO).isoformat(timespec="seconds")
    return {**n, **ultima, "copiada_em": copiada, "em_dia": em_dia(copiada, dt.datetime.fromisoformat(ultima["gravada_em"])), "gravada": True,
            "antes": None if ultima["resposta"] else next((_dita(l) for l in linhas if l["resposta"] and l["codigos"] == n["codigos"]), None)}


def _quantidades(a: Mapping[str, Any]) -> dict[str, float]:
    soma: dict[str, float] = {}
    for i in a["itens"]:
        soma[i["codigo"]] = soma.get(i["codigo"], 0) + float(i["quantidade"])
    return soma


def _lugares(a: Mapping[str, Any]) -> set[tuple[str, str]]:
    return {(x.get("municipio") or "", x.get("uf") or "") for i in a["itens"] for x in i["lugares"]}


def o_que_mudou(con: db.Conexao, vistas: Sequence[Mapping[str, Any]], agora: Sequence[Mapping[str, Any]], hoje: dt.date) -> list[str]:
    """O que a cópia de agora tem de diferente do que a compra viu, uma frase por mudança. O prazo que terminou no dia previsto não é mudança: a página já diz que ele terminou."""
    saem, de_agora = [], {a["qual"]: a for a in agora}
    for a in vistas:
        nova, quem = de_agora.pop(a["qual"], None), f'{a["orgao"]}, intenção {a["numero"]}'
        unidade, ano, sequencial = a["qual"].split("-")
        linha = con.execute("SELECT fim_em, vale FROM intencao_de_registro_de_precos WHERE unidade = %s AND ano = %s AND sequencial = %s", (unidade, int(ano), int(sequencial))).fetchone()
        fim = linha["fim_em"].isoformat() if linha else a["fim_em"]
        if fim != a["fim_em"]:
            saem.append(f'{quem}: o prazo para entrar passou de {dia(a["fim_em"])} para {dia(fim)}.')
        if nova is None:
            if fim >= hoje.isoformat():
                saem.append(f"{quem}: não compra mais este item." if linha and linha["vale"] else f"{quem}: saiu da lista do Compras.gov.br.")
            continue
        era, ficou, nomes = _quantidades(a), _quantidades(nova), {i["codigo"]: i["nome"] for i in (*nova["itens"], *a["itens"])}
        saem += [f"{quem}: a quantidade de {nomes[c]} passou de {numero(era.get(c, 0))} para {numero(ficou.get(c, 0))}." for c in sorted({*era, *ficou}) if era.get(c) != ficou.get(c)]
        if _lugares(a) != _lugares(nova):
            saem.append(f"{quem}: o lugar da entrega mudou.")
    return saem + [f'{a["orgao"]}, intenção {a["numero"]}: também compra este item.' for a in de_agora.values()]


def com_a_secretaria(compra: Mapping[str, Any]) -> bool:
    """Até o envio do estudo, e de novo quando ele volta para corrigir."""
    s, estudo = etapas_da_compra.situar(compra), etapas_da_compra.ORDEM["estudo-tecnico"]
    return s["vez"] == etapas_da_compra.SECRETARIA and etapas_da_compra.ORDEM[s["etapa"]] <= estudo


def ler(con: db.Conexao, compra: Mapping[str, Any], agora: dt.datetime | None = None) -> dict[str, Any] | None:
    """O que a página mostra. Com o estudo na secretaria, é o que há agora na cópia, ou a resposta guardada, se nada mudou depois dela. Fora disso é o guardado, porque o que alguém lê para aprovar não muda.
    A cópia é pública, e o papel de quem só vê a compra não a lê."""
    n = compra["intencoes"]
    if n is None or not com_a_secretaria(compra) or (copiada := _anotado(con, CHAVE_DA_COPIA)) is None:
        return n
    agora = agora or _agora()
    hoje = agora.date()
    achadas = _achadas(con, n["codigos"], hoje)
    mudou = o_que_mudou(con, n["achadas"], achadas, hoje) if n["gravada"] else []
    if n["resposta"] and not mudou:
        return n
    sugerida, fica = sugestao(achadas), a_escolhida(n)
    if fica and venceu(fica, hoje) and not any(a["qual"] == fica["qual"] for a in achadas):          # ela já entrou nessa, e o prazo acabou no dia previsto: a resposta pode ser mantida
        achadas.append(fica)
    return {**_vazio(()), **{k: n[k] for k in ("codigos", "sem_codigo", "respostas")}, "achadas": achadas, "sem_leitura": _sem_leitura(con, hoje, achadas) if n["codigos"] else 0, "copiada_em": copiada,
            "em_dia": em_dia(copiada, agora), "sugestao": sugerida, "mudou": mudou, "antes": _dita(n) if n["resposta"] else n["antes"]}


# ---------- a resposta ----------

def dia_do_estudo(compra: Mapping[str, Any]) -> dt.date:
    """O dia em que o quadro do estudo confere o prazo: hoje, enquanto o estudo está com a secretaria, e o dia do envio depois dele, porque o que alguém lê para aprovar não muda."""
    envios = [a["feito_em"] for a in compra["andamentos"] if (a["etapa"], a["acao"]) == ("estudo-tecnico", "enviou")]
    return _agora().date() if not envios or com_a_secretaria(compra) else dt.datetime.fromisoformat(envios[-1]).astimezone(db.FUSO).date()


def _por_que_nao_entra(con: db.Conexao, visto: Mapping[str, Any], qual: str) -> str:
    """O prazo que terminou com a página aberta é dito com a data. A intenção que o governo tirou da lista antes do prazo fica com a outra frase."""
    a = next((a for a in visto["achadas"] if a["qual"] == qual), None)
    if a is None and (m := re.fullmatch(r"(\d{6})-(\d{4})-(\d{1,9})", qual)):
        linha = con.execute("SELECT fim_em FROM intencao_de_registro_de_precos WHERE unidade = %s AND ano = %s AND sequencial = %s", (m[1], int(m[2]), int(m[3]))).fetchone()
        a = {"fim_em": linha["fim_em"].isoformat()} if linha else None
    return o_prazo_terminou(a) if a and venceu(a, _agora().date()) else FORA_DO_PRAZO


def responder(con: db.Conexao, usuario_id: int, processo_id: int, *, resposta: str | None = None, qual: str | None = None, lista_vista: str | None = None) -> dict[str, Any]:
    """Guarda o que a compra viu e a resposta. Sem ninguém comprando o item, guarda só a consulta. A resposta é uma só para todas, e em Entrar ela diz em qual.
    `lista_vista` é a marca da lista que estava na página (frases_das_intencoes.vista): ninguém responde por um órgão que não viu."""
    from contato import compra_em_andamento  # ela lê este arquivo
    if resposta not in (None, ENTRAR, NAO) or (resposta == ENTRAR) != (qual is not None):
        raise compra_em_andamento.CompraInvalida("Escolha se a secretaria entra na compra do outro órgão.")
    usuario, compra = acesso_do_piloto.usuario_por_id(con, usuario_id), compra_em_andamento.ler(con, usuario_id, processo_id)
    if usuario is None or compra is None:
        raise compra_em_andamento.CompraInvalida(compra_em_andamento.FORA_DO_ALCANCE)
    visto = compra["intencoes"]
    if visto is None or visto["copiada_em"] is None or visto["achadas"] and resposta is None:          # sem a tabela, sem nenhuma cópia ainda, ou com a pergunta por responder, não há o que guardar
        return {"feito": False}
    if visto["gravada"] and (visto["resposta"], visto["qual"]) == (resposta, qual):
        return {"feito": True}
    if qual and not any(a["qual"] == qual and pode_entrar(a, visto, _agora().date()) for a in visto["achadas"]):
        raise compra_em_andamento.CompraInvalida(_por_que_nao_entra(con, visto, qual))
    if resposta and not visto["achadas"]:
        raise compra_em_andamento.CompraInvalida(FORA_DO_PRAZO)
    if resposta and lista_vista != vista(visto):
        raise compra_em_andamento.CompraInvalida(A_LISTA_MUDOU)
    cadastro = compra_em_andamento.do_cadastro(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        if not etapas_da_compra.pode_responder_as_intencoes({"id": usuario.id, "papel": usuario.papel}, compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)):
            raise compra_em_andamento.CompraInvalida(NAO_MUDA_MAIS)
        guardar(a, usuario_id, processo_id, visto, resposta, qual)
    return {"feito": True}


def por_guardar(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any] | None:
    """A consulta que o envio do estudo, ou da justificativa de seguir sem ele, guarda: a que não achou ninguém, e a que ficou sem resposta, que o documento diz. Só lê: quem envia a guarda na mesma
    transação, porque a marca do envio repetido (contato/envio_unico.py) vale para a primeira transação da operação."""
    from contato import compra_em_andamento  # ela lê este arquivo
    visto = (compra_em_andamento.ler(con, usuario_id, processo_id) or {}).get("intencoes")
    return visto if visto and visto["copiada_em"] and not visto["gravada"] else None


def guardar(a: db.Conexao, usuario_id: int, processo_id: int, visto: Mapping[str, Any] | None, resposta: str | None = None, qual: str | None = None) -> None:
    if visto is not None:
        a.execute("INSERT INTO consulta_as_intencoes (processo_id, codigos, copiada_em, achadas, sem_leitura, resposta, qual, usuario_id, gravada_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                  (processo_id, visto["codigos"], visto["copiada_em"], Jsonb(visto["achadas"]), visto["sem_leitura"], resposta, qual, usuario_id, _agora().isoformat(timespec="seconds")))
