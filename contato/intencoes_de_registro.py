"""Quem está abrindo registro de preços do mesmo item, e se a secretaria entra junto (Decreto municipal 846/2023, artigo 12. Decisão 424, 02/01/2027).

Para que serve: a intenção de registro de preços é o aviso de um órgão de que vai comprar, para outros entrarem na mesma compra. O decreto manda consultar as intenções antes de cada compra e decidir se
entra. Antes a pessoa abria o site do governo e procurava. Agora o sistema procura na cópia que ele faz todo dia útil, e a pessoa só responde quando alguém compra o mesmo item.
Entrada: a lista e os itens que contato/copia_das_intencoes.py lê dos dados abertos do Compras.gov.br, e os itens da compra, com o código do Catálogo Federal.
O que acontece:
1- a cópia (`estado`, `conferir`, `gravar`) guarda uma linha por intenção no prazo. Só depois que todas têm os itens a hora da cópia anda, e é ela que a página mostra;
2- a procura (`ler`) é pelo código do item, sem IA. Sem o mesmo código, a página diz que não há ninguém, e não mostra item parecido;
3- a resposta (`responder`) guarda o que a compra viu no dia, com Entrar ou Não entrar. Com a entrega só em outro estado, a página sugere Não entrar. No mesmo estado ela não sugere nada;
4- o estudo técnico leva um quadro, e a justificativa de seguir sem ele, um parágrafo (contato/frases_das_intencoes.py). Os dois saem da última resposta a cada leitura, e por isso mudam junto com ela.
Saída: compra["intencoes"]. Antes da migração 0081, compra["intencoes"] é None, e a página diz que a consulta ainda não foi feita.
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
from contato.frases_das_intencoes import ENTRAR, NAO, o_prazo_terminou, venceu

CHAVE_DA_COPIA = "intencoes_de_registro_copiadas_em"
A_COPIA_JA_RODOU = 8          # as duas primeiras chamadas do dia são às 5 e às 7 horas (contato/lambdas/compras_leitor.py)
FORA_DO_PRAZO = "Essa compra não aceita mais pedido para entrar. A página mostra as de agora."
NAO_MUDA_MAIS = "A resposta não muda mais aqui: o estudo técnico já foi enviado, ou esta parte é de outro setor."


class EntradaInvalida(ValueError):
    """A cópia mandou uma lista que não pode ser gravada."""


def _agora() -> dt.datetime:
    return dt.datetime.now(db.FUSO)


# ---------- a cópia ----------

def no_banco(con: Any) -> bool:
    return con.execute("SELECT to_regclass('consulta_as_intencoes') IS NOT NULL AS tem").fetchone()["tem"]


def _copiada_em(con: db.Conexao) -> str | None:
    linha = con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s", (CHAVE_DA_COPIA,)).fetchone()
    return linha["valor"] if linha else None


_FALTAM = "SELECT unidade, ano, sequencial FROM intencao_de_registro_de_precos WHERE vale AND itens IS NULL ORDER BY random()"          # no sorteio, a que o governo recusa ou não devolve não trava as de trás toda vez


def estado(con: db.Conexao) -> dict[str, Any]:
    """A hora da última cópia inteira e as intenções que ainda estão sem os itens. Antes da migração 0081 não há onde guardar, e o relógio não pede nada ao governo."""
    if not no_banco(con):
        return {"copiada_em": None, "faltam": [], "sem_a_tabela": True}
    return {"copiada_em": _copiada_em(con), "faltam": [dict(l) for l in con.execute(_FALTAM).fetchall()]}


def _fechar(con: db.Conexao) -> list[dict[str, Any]]:
    """Com todas as intenções copiadas, a hora que vale é a da leitura da lista, e não a do último item."""
    faltam = [dict(l) for l in con.execute(_FALTAM).fetchall()]
    vista = con.execute("SELECT max(vista_em) AS em FROM intencao_de_registro_de_precos WHERE vale").fetchone()["em"]
    if not faltam and vista is not None:
        con.execute("INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s) ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor",
                    (CHAVE_DA_COPIA, vista.astimezone(db.FUSO).isoformat(timespec="seconds")))
    return faltam


def conferir(con: db.Conexao, lista: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Guarda a lista inteira das intenções no prazo. A que saiu dela deixa de valer, e a que mudou de nome ou de valor tem os itens relidos. Volta as que esperam os itens."""
    if not lista:          # o governo nunca ficou sem nenhuma: lista vazia é falha da leitura, e gravada ela diria que ninguém está comprando
        raise EntradaInvalida("a lista das intencoes veio vazia, e nada foi gravado")
    with db.escrever(con):
        agora = con.execute("SELECT now() AS em").fetchone()["em"]
        con.execute(
            "INSERT INTO intencao_de_registro_de_precos AS t (unidade, ano, sequencial, orgao, titulo, aberta_em, fim_em, valor, vista_em) "
            "SELECT unidade, ano, sequencial, orgao, titulo, aberta_em, fim_em, valor, %s FROM jsonb_to_recordset(%s) "
            "AS x (unidade text, ano int, sequencial int, orgao text, titulo text, aberta_em date, fim_em date, valor numeric) "
            "ON CONFLICT (unidade, ano, sequencial) DO UPDATE SET orgao = excluded.orgao, titulo = excluded.titulo, aberta_em = excluded.aberta_em, fim_em = excluded.fim_em, valor = excluded.valor, "
            "vale = true, vista_em = excluded.vista_em, "
            "itens = CASE WHEN ROW(t.titulo, t.valor) IS NOT DISTINCT FROM ROW(excluded.titulo, excluded.valor) THEN t.itens END, "
            "codigos = CASE WHEN ROW(t.titulo, t.valor) IS NOT DISTINCT FROM ROW(excluded.titulo, excluded.valor) THEN t.codigos ELSE '{}' END",
            (agora, Jsonb([dict(x) for x in lista])))
        sairam = con.execute("UPDATE intencao_de_registro_de_precos SET vale = false, itens = NULL, codigos = '{}' WHERE vale AND vista_em < %s", (agora,)).rowcount
        return {"na_lista": len(lista), "sairam": sairam, "faltam": _fechar(con)}


def gravar(con: db.Conexao, unidade: str, ano: int, sequencial: int, itens: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Os itens de uma intenção, todos de uma vez. Repetir dá no mesmo."""
    codigos = sorted({i["codigo"] for i in itens if i.get("codigo")})
    with db.escrever(con):
        mudou = con.execute("UPDATE intencao_de_registro_de_precos SET itens = %s, codigos = %s WHERE unidade = %s AND ano = %s AND sequencial = %s AND vale",
                            (Jsonb([dict(i) for i in itens]), codigos, unidade, ano, sequencial)).rowcount
        return {"gravada": bool(mudou), "faltam": len(_fechar(con))}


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


def _achadas(con: db.Conexao, codigos: list[str], hoje: dt.date) -> list[dict[str, Any]]:
    """As intenções no prazo com um destes códigos, as de entrega no mesmo estado primeiro e, dentro de cada grupo, a que acaba antes."""
    if not codigos:
        return []
    saem = []
    for l in con.execute("SELECT unidade, ano, sequencial, orgao, titulo, fim_em, itens FROM intencao_de_registro_de_precos WHERE vale AND fim_em >= %s AND codigos && %s ORDER BY fim_em, unidade, ano, sequencial",
                         (hoje, codigos)).fetchall():
        daqui = _estado_da_prefeitura()
        itens = [{**i, "lugares": sorted(i["lugares"], key=lambda x: x.get("uf") != daqui)} for i in l["itens"] if i.get("codigo") in codigos]
        estados = {x["uf"] for i in itens for x in i["lugares"] if x.get("uf")}
        saem.append({"qual": f'{l["unidade"]}-{l["ano"]}-{l["sequencial"]}', "unidade": l["unidade"], "numero": f'{l["sequencial"]}/{l["ano"]}', "orgao": l["orgao"], "titulo": l["titulo"],
                     "fim_em": l["fim_em"].isoformat(), "no_estado": daqui in estados if estados else None, "itens": itens})
    return sorted(saem, key=lambda a: a["no_estado"] is not True)


def sugestao(achadas: Sequence[Mapping[str, Any]]) -> str | None:
    """Não entrar, quando todas entregam só em outro estado. A que entrega aqui, e a que não diz onde entrega, deixam a pessoa escolher."""
    return NAO if achadas and all(a["no_estado"] is False for a in achadas) else None


def _vazio(itens: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {"codigos": sorted({c for i in itens if (c := codigo_do_item(i["tipo"], i["codigo"]))}), "sem_codigo": [i["texto"] for i in itens if i["codigo"] is None], "achadas": [], "resposta": None,
            "qual": None, "usuario_id": None, "gravada_em": None, "copiada_em": None, "em_dia": False, "gravada": False, "sugestao": None}


def a_gravada(v: db.Conexao, processo_id: int, itens: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """O que a compra já viu, com a resposta, lido em nome da pessoa. gravada é falso quando ela ainda não consultou, ou quando os itens mudaram depois. None antes da migração 0081."""
    if not no_banco(v):
        return None
    n = _vazio(itens)
    linha = v.execute("SELECT codigos, copiada_em, achadas, resposta, qual, usuario_id, gravada_em FROM consulta_as_intencoes WHERE processo_id = %s ORDER BY id DESC LIMIT 1", (processo_id,)).fetchone()
    if linha is None or linha["codigos"] != n["codigos"]:
        return n
    return {**n, **linha, "copiada_em": linha["copiada_em"].astimezone(db.FUSO).isoformat(timespec="seconds"), "em_dia": True, "gravada": True}


def ler(con: db.Conexao, n: dict[str, Any] | None, agora: dt.datetime | None = None) -> dict[str, Any] | None:
    """O que `a_gravada` trouxe, se a compra já consultou, ou o que há agora na cópia. A cópia é pública, e o papel de quem só vê a compra não a lê."""
    if n is None or n["gravada"]:
        return n
    agora, copiada = agora or _agora(), _copiada_em(con)
    achadas = _achadas(con, n["codigos"], agora.date()) if copiada else []
    return {**n, "achadas": achadas, "copiada_em": copiada, "em_dia": em_dia(copiada, agora), "sugestao": sugestao(achadas)}


# ---------- a resposta ----------

def dia_do_estudo(compra: Mapping[str, Any]) -> dt.date:
    """O dia em que o quadro do estudo confere o prazo: hoje, enquanto o estudo está com a secretaria, e o dia do envio depois dele, porque o que alguém lê para aprovar não muda."""
    s = etapas_da_compra.situar(compra)
    envios = [a["feito_em"] for a in compra["andamentos"] if (a["etapa"], a["acao"]) == ("estudo-tecnico", "enviou")]
    if not envios or (s["etapa"], s["vez"]) == ("estudo-tecnico", etapas_da_compra.SECRETARIA):
        return _agora().date()
    return dt.datetime.fromisoformat(envios[-1]).astimezone(db.FUSO).date()


def _por_que_nao_entra(con: db.Conexao, visto: Mapping[str, Any], qual: str) -> str:
    """O prazo que terminou com a página aberta é dito com a data. A intenção que o governo tirou da lista antes do prazo fica com a outra frase."""
    a = next((a for a in visto["achadas"] if a["qual"] == qual), None)
    if a is None and (m := re.fullmatch(r"(\d{6})-(\d{4})-(\d{1,9})", qual)):
        linha = con.execute("SELECT fim_em FROM intencao_de_registro_de_precos WHERE unidade = %s AND ano = %s AND sequencial = %s", (m[1], int(m[2]), int(m[3]))).fetchone()
        a = {"fim_em": linha["fim_em"].isoformat()} if linha else None
    return o_prazo_terminou(a) if a and venceu(a, _agora().date()) else FORA_DO_PRAZO


def responder(con: db.Conexao, usuario_id: int, processo_id: int, *, resposta: str | None = None, qual: str | None = None) -> dict[str, Any]:
    """Guarda o que a compra viu e a resposta. Sem ninguém comprando o item, guarda só a consulta. A resposta é uma só para todas, e em Entrar ela diz em qual."""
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
    if qual and not any(a["qual"] == qual and not venceu(a, _agora().date()) for a in visto["achadas"]):
        raise compra_em_andamento.CompraInvalida(_por_que_nao_entra(con, visto, qual))
    if resposta and not visto["achadas"]:
        raise compra_em_andamento.CompraInvalida(FORA_DO_PRAZO)
    cadastro = compra_em_andamento.do_cadastro(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        if not etapas_da_compra.pode_responder_as_intencoes({"id": usuario.id, "papel": usuario.papel}, compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)):
            raise compra_em_andamento.CompraInvalida(NAO_MUDA_MAIS)
        guardar(a, usuario_id, processo_id, visto, resposta, qual)
    return {"feito": True}


def sem_ninguem(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any] | None:
    """A consulta que não achou ninguém e ainda não foi guardada. Só lê: o estudo, ou a justificativa de seguir sem ele, que vai para quem aprova a guarda na mesma transação do envio, porque a marca do
    envio repetido (contato/envio_unico.py) vale para a primeira transação da operação."""
    from contato import compra_em_andamento  # ela lê este arquivo
    visto = (compra_em_andamento.ler(con, usuario_id, processo_id) or {}).get("intencoes")
    return visto if visto and visto["copiada_em"] and not visto["gravada"] and not visto["achadas"] else None


def guardar(a: db.Conexao, usuario_id: int, processo_id: int, visto: Mapping[str, Any] | None, resposta: str | None = None, qual: str | None = None) -> None:
    if visto is not None:
        a.execute("INSERT INTO consulta_as_intencoes (processo_id, codigos, copiada_em, achadas, resposta, qual, usuario_id, gravada_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                  (processo_id, visto["codigos"], visto["copiada_em"], Jsonb(visto["achadas"]), resposta, qual, usuario_id, _agora().isoformat(timespec="seconds")))
