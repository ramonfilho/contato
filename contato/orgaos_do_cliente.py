"""A lista de órgãos do cliente do piloto de compras e a rotina que acha o órgão que faltava (18/12/2026).

Critério do Ramon, 18/12/2026, que substitui o "23- ok." e a frase sobre o IMA: "se existe alguma relação do setor de compras com o
órgão, seja qual for, ou seja, se o dinheiro sai da prefeitura para um órgão e existe qualquer arquivo, processo ou contrato que
mencione isso, deve estar no sistema. Sem falta." E sobre a lista: "Tem que ter mecanismo que atualiza a lista automaticamente."

Entrada: a conexão do banco do piloto e, na leitura do portal, as compras do município inteiro (a consulta por código IBGE) que
não são de um órgão da lista. A leitura das compras (contato/compras_leitor.py) manda essas compras junto com cada página.
O que acontece:
1- registrar_compras_de_fora: guarda, uma linha por compra, o órgão, a esfera e o poder que o portal declarou, a unidade e o
   texto da compra (cortado em 600 caracteres). Repetir a página não muda nada.
2- classificar: no fim da leitura, olha cada CNPJ de fora da lista que tem compra guardada. Desde 19/12/2026 a rotina não inclui
   ninguém sozinha. A pergunta foi "órgão municipal novo entra sozinho ou espera uma pessoa?", e a resposta do Ramon, de 19/12/2026,
   foi: "órgão novo fica em dúvida e o vetor fica pra depois". Todo órgão novo, de qualquer esfera e poder, entra em 'duvida', com
   nome, esfera, poder, quantidade de compras e o texto delas. Quando o banco já tem uma pista de dinheiro da prefeitura para o
   órgão, ela fica escrita na coluna prova para a pessoa ler: um contrato da cópia do cliente que tem o órgão como fornecedor, ou uma
   compra dele cujo texto cita a prefeitura da cidade. A pista não decide nada. Só uma pessoa, pelo decidir (origem 'pessoa'), leva
   um órgão de 'duvida' para 'incluido' ou 'excecao', e a rotina não muda a situação de nenhum órgão que já está na tabela. Cada
   rodada deixa uma linha em rodada_de_orgaos, com a lista dos órgãos que só existem no arquivo do Tribunal de Contas (contratos sem
   CNPJ), que a cópia dos contratos já lê pela cidade, com a fonte escrita em cada contrato.
3- listar: os CNPJs com situação 'incluido'. A leitura das compras, a dos planos e a cópia noturna dos contratos pedem esta lista
   no começo de cada rodada, e por isso o órgão incluído de noite já tem compras e contratos lidos na rodada seguinte.
4- decidir: a pessoa muda a situação de um órgão com o motivo e, se tiver, a prova, e ele passa a valer na rodada seguinte.
5- pendentes_de_confirmacao: só lê. Desde 20/12/2026 (migração 0033) a coluna confirmacao_pendente marca a classificação que espera a
   confirmação do setor no dia da implantação. Decisão 29 do Ramon, de 20/12/2026: "Mantém eles fora, categorizados assim, mas com a
   confirmação pendente no dia da implantação, assim como os que ficamos em dúvida." Estão marcados os 7 cadastros do Estado e da
   União (Decisão 29), a TransCon e a FUNEC (Decisão 24) e todo órgão em dúvida (Decisão 27). A dúvida que a rotina abre já nasce
   marcada. A função devolve a lista inteira, que vai para o checklist de implantação do teste (item 2.6.1: "A confirmação de que órgão
   entra e que órgão sai precisa estar no checklist de implantação do teste."). Decidir não tira a marca: a confirmação é do setor.
Saída: contagens e listas em dicionário. Nada é apagado, e nenhum nome de cidade ou de órgão mora no código: a lista é dado do banco.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from contato import compras_do_orgao, db
from contato.corte_na_gravacao import corta_para_gravar
from contato.porta_do_cpf import corta_sem_cpf, ponta_do_corte, texto_sem_cpf

SITUACOES = ("incluido", "excecao", "duvida")
TAMANHO_DO_TEXTO = 600
PODER_EXECUTIVO = "E"
# O critério de 18/12/2026 do Ramon não cita o consórcio de municípios, e o portal pode escrever o consórcio como municipal: o motivo
# da dúvida diz isso em palavras, para a pessoa que decide.
NOMES_QUE_FICAM_EM_DUVIDA = ("consorcio",)
# A resposta do Ramon de 19/12/2026 à pergunta "órgão municipal novo entra sozinho ou espera uma pessoa?", escrita no motivo de toda
# dúvida que a rotina abre.
FRASE_DA_DUVIDA = ("órgão novo fica em dúvida até uma pessoa decidir (Ramon, 19/12/2026: \"órgão novo fica em dúvida e o vetor fica "
                   "pra depois\")")
# A marca que toda dúvida recebe (Decisão 27, e a Decisão 29 do Ramon de 20/12/2026: "assim como os que ficamos em dúvida."). É o mesmo
# texto que a migração 0033 escreveu nas dúvidas que já estavam na tabela.
CONFIRMACAO_DA_DUVIDA = ("Decisão 27 e Decisão 29 do Ramon, 20/12/2026 (\"assim como os que ficamos em dúvida.\"): o órgão em dúvida "
                         "espera a confirmação do setor no dia da implantação.")
LIMITE_DE_TEXTOS_POR_ORGAO = 3
LIMITE_DA_LISTA_DE_DUVIDAS = 200


class OrgaoInvalido(ValueError):
    """O pedido não é válido (CNPJ, situação ou motivo)."""


def _texto(valor: Any) -> str | None:
    if valor is None:
        return None
    texto = re.sub(r"\s+", " ", str(valor)).strip()
    return texto or None


def _semacento(texto: str) -> str:
    return (texto.lower().replace("ç", "c").replace("ã", "a").replace("â", "a").replace("á", "a").replace("à", "a")
            .replace("é", "e").replace("ê", "e").replace("í", "i").replace("ó", "o").replace("ô", "o").replace("õ", "o")
            .replace("ú", "u"))


def compra_de_fora(item: Mapping[str, Any]) -> dict | None:
    """A linha de uma compra do portal, do jeito que o banco guarda a de órgão fora da lista, ou None quando a compra não
    traz número de controle nem CNPJ de órgão (nada a guardar). Os campos vêm do mesmo item que a leitura já recebeu."""
    orgao = item.get("orgaoEntidade") or {}
    unidade = item.get("unidadeOrgao") or {}
    chave = _texto(item.get("numeroControlePNCP"))
    cnpj = _texto(orgao.get("cnpj"))
    if not chave or not cnpj:
        return None
    objeto = _texto(item.get("objetoCompra"))
    return {"chave_origem": chave, "cnpj_orgao": cnpj, "orgao": _texto(orgao.get("razaoSocial")), "esfera": _texto(orgao.get("esferaId")),
            "poder": _texto(orgao.get("poderId")), "unidade": _texto(unidade.get("nomeUnidade")),
            "objeto": corta_para_gravar(objeto, TAMANHO_DO_TEXTO) if objeto else None, "modalidade_nome": _texto(item.get("modalidadeNome")),
            "publicada_em": _texto(item.get("dataPublicacaoPncp")), "link_do_portal": compras_do_orgao.link_da_compra(chave)}


CAMPOS_DA_COMPRA_DE_FORA = ("chave_origem", "cnpj_orgao", "orgao", "esfera", "poder", "unidade", "objeto", "modalidade_nome",
                            "publicada_em", "link_do_portal")


def registrar_compras_de_fora(con: db.Conexao, compras: Sequence[Mapping[str, Any]], dia: str) -> int:
    """Guarda as compras de órgão de fora da lista. Devolve quantas linhas mudaram (a mesma página de novo devolve 0)."""
    mudadas = 0
    colunas = (*CAMPOS_DA_COMPRA_DE_FORA, "visto_em")
    atualiza = ", ".join(f"{c} = EXCLUDED.{c}" for c in colunas[1:])
    mudou = " OR ".join(f"compra_de_orgao_fora_da_lista.{c} IS DISTINCT FROM EXCLUDED.{c}" for c in CAMPOS_DA_COMPRA_DE_FORA[1:])
    with db.escrever(con):
        for compra in compras:
            cursor = con.execute(
                f"INSERT INTO compra_de_orgao_fora_da_lista ({', '.join(colunas)}) VALUES ({', '.join(['%s'] * len(colunas))}) "
                f"ON CONFLICT (chave_origem) DO UPDATE SET {atualiza} WHERE {mudou}",
                (*(compra[c] for c in CAMPOS_DA_COMPRA_DE_FORA), dia))
            mudadas += cursor.rowcount
    return mudadas


def listar(con: db.Conexao) -> dict:
    """Os CNPJs que a leitura e a cópia usam, e quantos estão fora ou em dúvida."""
    linhas = con.execute("SELECT cnpj, situacao FROM orgao_do_cliente ORDER BY cnpj").fetchall()
    return {"cnpjs": [l["cnpj"] for l in linhas if l["situacao"] == "incluido"],
            "excecoes": sum(1 for l in linhas if l["situacao"] == "excecao"),
            "em_duvida": sum(1 for l in linhas if l["situacao"] == "duvida")}


def _hoje(dia: str) -> str:
    try:
        return dt.date.fromisoformat(dia).isoformat()
    except (TypeError, ValueError):
        raise OrgaoInvalido("o dia tem de ser AAAA-MM-DD") from None


def _por_que_fica_em_duvida(esfera: str | None, poder: str | None, nome: str | None, compras: int, pista: str | None) -> str:
    """O motivo de um órgão novo ficar em dúvida: a frase do Ramon e o que o portal e o banco já dizem dele, em palavras."""
    esferas = {"M": "municipal", "E": "estadual", "F": "federal", "D": "distrital"}
    poderes = {"E": "Poder Executivo", "L": "Poder Legislativo", "J": "Poder Judiciário", "N": "poder não se aplica"}
    if nome and any(p in _semacento(nome) for p in NOMES_QUE_FICAM_EM_DUVIDA):
        sobre = f"o nome ({nome}) parece consórcio de municípios, que o critério do Ramon de 18/12/2026 não citou"
    else:
        sobre = (f"o portal classifica como {esferas.get(esfera or '', 'esfera não informada')} e "
                 f"{poderes.get(poder or '', 'poder não informado')}, com {compras} compra(s) no município")
    achou = ("a pista de dinheiro da prefeitura que o banco achou está na coluna prova" if pista
             else "o banco ainda não achou contrato, processo ou arquivo que mostre dinheiro da prefeitura indo para ele")
    return f"{FRASE_DA_DUVIDA}. {sobre}, e {achou}: uma pessoa lê o texto da compra e decide"


def _como_padrao(texto: str) -> str:
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _prova_de_dinheiro(con: db.Conexao, cnpj: str, cidade: str | None) -> str | None:
    """A pista de que o dinheiro da prefeitura vai para o órgão, procurada nas bases do próprio piloto, ou None. Só informa a pessoa
    que decide: desde 19/12/2026 ela não inclui ninguém.
    1- um contrato da cópia do cliente que tem o órgão como fornecedor. 2- uma compra do órgão cujo texto cita a prefeitura."""
    contrato = con.execute(
        "SELECT fonte, chave_origem, orgao, objeto FROM contrato_do_cliente WHERE fornecedor_cnpj = %s "
        "ORDER BY fonte, chave_origem LIMIT 1", (cnpj,)).fetchone()
    if contrato is not None:
        quantos = int(con.execute("SELECT count(*) AS n FROM contrato_do_cliente WHERE fornecedor_cnpj = %s", (cnpj,)).fetchone()["n"])
        return (f"{quantos} contrato(s) do cliente têm este órgão como fornecedor, por exemplo {contrato['fonte']}:"
                f"{contrato['chave_origem']} ({contrato['orgao'] or 'órgão sem nome'}): {corta_sem_cpf(contrato['objeto'] or 'sem objeto', 160)}")
    if cidade:
        alvo = _como_padrao(cidade)
        compra = con.execute(
            "SELECT chave_origem, link_do_portal, objeto FROM compra_de_orgao_fora_da_lista WHERE cnpj_orgao = %s "
            "AND (objeto ILIKE %s OR unidade ILIKE %s OR objeto ILIKE %s OR unidade ILIKE %s) ORDER BY chave_origem LIMIT 1",
            (cnpj, f"%prefeitura%{alvo}%", f"%prefeitura%{alvo}%", f"%município de {alvo}%", f"%município de {alvo}%")).fetchone()
        if compra is not None:
            return f"a compra {compra['chave_origem']} do órgão cita a prefeitura: {corta_sem_cpf(compra['objeto'] or '', 160)} ({compra['link_do_portal'] or 'sem link'})"
    return None


def _so_do_tribunal(con: db.Conexao) -> list[dict]:
    """Os órgãos que só existem nos contratos sem CNPJ (o arquivo do Tribunal de Contas), com a fonte e a quantidade."""
    linhas = con.execute(
        "SELECT orgao, fonte, count(*) AS contratos FROM contrato_do_cliente WHERE cnpj_orgao IS NULL "
        "GROUP BY orgao, fonte ORDER BY contratos DESC, orgao, fonte").fetchall()
    return [{"orgao": l["orgao"], "fonte": l["fonte"], "contratos": int(l["contratos"])} for l in linhas]


def classificar(con: db.Conexao, ciclo: str, agora: str | None = None, cidade: str | None = None) -> dict:
    """Põe em dúvida cada CNPJ novo de fora da lista que tem compra guardada, com a pista de dinheiro da prefeitura quando o banco
    tem uma. Não inclui ninguém (Ramon, 19/12/2026: "órgão novo fica em dúvida e o vetor fica pra depois"), e não muda a situação
    de nenhum órgão que já está na tabela: só completa nome, esfera e poder que faltavam e anota quando foi visto."""
    dia = _hoje(ciclo)
    agora = agora or db.agora_iso()
    vistos = con.execute(
        "SELECT DISTINCT ON (cnpj_orgao) cnpj_orgao, orgao, esfera, poder, count(*) OVER (PARTITION BY cnpj_orgao) AS compras "
        "FROM compra_de_orgao_fora_da_lista ORDER BY cnpj_orgao, visto_em DESC, chave_origem").fetchall()
    novas_duvidas: list[dict] = []
    with db.escrever(con):
        for v in vistos:
            cnpj, nome, esfera, poder, compras = v["cnpj_orgao"], v["orgao"], v["esfera"], v["poder"], int(v["compras"])
            atual = con.execute("SELECT situacao FROM orgao_do_cliente WHERE cnpj = %s", (cnpj,)).fetchone()
            if atual is None:
                pista = _prova_de_dinheiro(con, cnpj, cidade)
                con.execute(
                    "INSERT INTO orgao_do_cliente (cnpj, nome, situacao, motivo, prova, origem, esfera, poder, decidido_em, visto_em, "
                    "compras_no_municipio, confirmacao_pendente) VALUES (%s, %s, 'duvida', %s, %s, 'rotina', %s, %s, %s, %s, %s, %s)",
                    (cnpj, nome, _por_que_fica_em_duvida(esfera, poder, nome, compras, pista), pista, esfera, poder, dia, dia, compras,
                     CONFIRMACAO_DA_DUVIDA))
                novas_duvidas.append({"cnpj": cnpj, "nome": nome, "esfera": esfera, "poder": poder, "compras": compras, "pista": pista})
            elif atual["situacao"] == "duvida":
                # A dúvida espera a pessoa: a linha só ganha o que faltava (a ligação dos pagamentos abre dúvida sem esfera nem poder).
                con.execute("UPDATE orgao_do_cliente SET nome = COALESCE(nome, %s), esfera = COALESCE(esfera, %s), "
                            "poder = COALESCE(poder, %s), visto_em = %s, compras_no_municipio = %s WHERE cnpj = %s",
                            (nome, esfera, poder, dia, compras, cnpj))
            else:
                con.execute("UPDATE orgao_do_cliente SET nome = COALESCE(%s, nome), esfera = COALESCE(%s, esfera), "
                            "poder = COALESCE(%s, poder), visto_em = %s, compras_no_municipio = %s WHERE cnpj = %s",
                            (nome, esfera, poder, dia, compras, cnpj))
        total_duvidas = int(con.execute("SELECT count(*) AS n FROM orgao_do_cliente WHERE situacao = 'duvida'").fetchone()["n"])
        so_do_tribunal = _so_do_tribunal(con)
        r = {"ciclo": dia, "orgaos_vistos": len(vistos), "novas_duvidas": novas_duvidas, "em_duvida": total_duvidas,
             "so_do_tribunal": so_do_tribunal}
        # A coluna incluidos fica 0 desde 19/12/2026: as rodadas antigas guardam quantos a rotina incluía.
        con.execute("INSERT INTO rodada_de_orgaos (ciclo, feita_em, orgaos_vistos, incluidos, em_duvida, detalhe) "
                    "VALUES (%s, %s, %s, 0, %s, %s)",
                    (dia, agora, len(vistos), total_duvidas,
                     json.dumps({"novas_duvidas": novas_duvidas, "so_do_tribunal": so_do_tribunal}, ensure_ascii=False)))
    return r


def _prova_sem_ponta(prova: str | None) -> str | None:
    """A prova gravada até 24/12/2026 traz o objeto cortado em 160 letras antes da regra do CPF, no fim da frase ou logo antes do endereço."""
    if prova is None:
        return None
    frase, endereco = re.fullmatch(r"(.*?)( \((?:https?://\S+|sem link)\))?", prova, re.DOTALL).groups()
    return ponta_do_corte(texto_sem_cpf(frase)) + (endereco or "")


def duvidas(con: db.Conexao, limite: int = LIMITE_DA_LISTA_DE_DUVIDAS) -> dict:
    """Só lê. A lista que a Bring Data lê: cada órgão em dúvida com nome, esfera, poder, quantidade de compras e o texto de até
    três compras (as mais recentes), com o endereço da compra no portal."""
    orgaos = con.execute(
        "SELECT cnpj, nome, esfera, poder, motivo, prova, decidido_em, compras_no_municipio FROM orgao_do_cliente "
        "WHERE situacao = 'duvida' ORDER BY compras_no_municipio DESC, cnpj LIMIT %s", (limite,)).fetchall()
    saida = []
    for o in orgaos:
        textos = con.execute(
            "SELECT chave_origem, unidade, objeto, modalidade_nome, publicada_em, link_do_portal FROM compra_de_orgao_fora_da_lista "
            "WHERE cnpj_orgao = %s ORDER BY publicada_em DESC NULLS LAST, chave_origem LIMIT %s",
            (o["cnpj"], LIMITE_DE_TEXTOS_POR_ORGAO)).fetchall()
        saida.append({**{c: o[c] for c in ("cnpj", "nome", "esfera", "poder", "motivo", "decidido_em")}, "prova": _prova_sem_ponta(o["prova"]),
                      "compras": int(o["compras_no_municipio"]), "textos": [dict(t) for t in textos]})
    return {"duvidas": saida}


def decidir(con: db.Conexao, cnpj: str, situacao: str, motivo: str, dia: str, nome: str | None = None,
            prova: str | None = None) -> dict:
    """Uma pessoa (a Bring Data) muda a situação de um órgão, com o motivo escrito. É o único caminho de 'duvida' para 'incluido' ou
    'excecao' (Ramon, 19/12/2026: "órgão novo fica em dúvida e o vetor fica pra depois"). Órgão novo (nunca visto) também entra por
    aqui. A rotina da noite não desfaz uma decisão dessas. A marca de confirmação pendente (migração 0033) fica como estava: quem
    confirma é o setor, no dia da implantação."""
    if not isinstance(cnpj, str) or not re.fullmatch(r"[0-9]{14}", cnpj):
        raise OrgaoInvalido("cnpj tem de ter 14 dígitos")
    if situacao not in ("incluido", "excecao"):
        raise OrgaoInvalido("a pessoa decide so incluido ou excecao (a duvida e da rotina)")
    motivo = _texto(motivo)
    if not motivo or len(motivo) < 10:
        raise OrgaoInvalido("o motivo tem de dizer a frase ou o registro da decisao (10 caracteres, no minimo)")
    dia = _hoje(dia)
    with db.escrever(con):
        antes = con.execute("SELECT situacao FROM orgao_do_cliente WHERE cnpj = %s", (cnpj,)).fetchone()
        if antes is None:
            con.execute("INSERT INTO orgao_do_cliente (cnpj, nome, situacao, motivo, prova, origem, decidido_em) "
                        "VALUES (%s, %s, %s, %s, %s, 'pessoa', %s)", (cnpj, _texto(nome), situacao, motivo, _texto(prova), dia))
        else:
            con.execute("UPDATE orgao_do_cliente SET situacao = %s, motivo = %s, origem = 'pessoa', decidido_em = %s, "
                        "nome = COALESCE(%s, nome), prova = COALESCE(%s, prova) WHERE cnpj = %s",
                        (situacao, motivo, dia, _texto(nome), _texto(prova), cnpj))
    return {"cnpj": cnpj, "antes": antes["situacao"] if antes else None, "depois": situacao, "decidido_em": dia}


def pendentes_de_confirmacao(con: db.Conexao) -> dict:
    """Só lê. A lista pendente inteira para o dia da implantação: cada órgão cuja classificação espera a confirmação do setor, com o
    CNPJ, o nome, a situação de hoje, a esfera, o poder, o motivo, a prova, o texto da pendência e quantas compras o banco guarda dele.
    compras_da_lista conta as compras de Contagem guardadas enquanto o órgão estava na lista (compra_publicada_do_orgao, origem
    'contagem'), compras_de_fora conta as guardadas como compra de órgão fora da lista, e compras conta as duas sem repetir a mesma
    compra. A ordem é a situação e depois o nome."""
    linhas = con.execute(
        "SELECT o.cnpj, o.nome, o.situacao, o.esfera, o.poder, o.motivo, o.prova, o.confirmacao_pendente, o.decidido_em, "
        "(SELECT count(*) FROM compra_publicada_do_orgao c WHERE c.cnpj_orgao = o.cnpj AND c.origem = 'contagem') AS compras_da_lista, "
        "(SELECT count(*) FROM compra_de_orgao_fora_da_lista f WHERE f.cnpj_orgao = o.cnpj) AS compras_de_fora, "
        "(SELECT count(*) FROM (SELECT c.chave_origem FROM compra_publicada_do_orgao c WHERE c.cnpj_orgao = o.cnpj AND c.origem = 'contagem' "
        " UNION SELECT f.chave_origem FROM compra_de_orgao_fora_da_lista f WHERE f.cnpj_orgao = o.cnpj) u) AS compras "
        "FROM orgao_do_cliente o WHERE o.confirmacao_pendente IS NOT NULL ORDER BY o.situacao, o.nome NULLS LAST, o.cnpj").fetchall()
    orgaos = [{**{c: l[c] for c in ("cnpj", "nome", "situacao", "esfera", "poder", "motivo", "prova", "confirmacao_pendente", "decidido_em")},
               "prova": _prova_sem_ponta(l["prova"]), **{c: int(l[c]) for c in ("compras", "compras_da_lista", "compras_de_fora")}} for l in linhas]
    por_situacao: dict[str, int] = {}
    for o in orgaos:
        por_situacao[o["situacao"]] = por_situacao.get(o["situacao"], 0) + 1
    return {"total": len(orgaos), "por_situacao": por_situacao, "orgaos": orgaos}
