"""A gravação da secretaria de cada linha do plano anual no banco do piloto (passo 12 do sistema 1), 18/12/2026.

Desde 31/12/2026 a rotina usa gravar_do_portal, que só anota a secretaria que o portal nacional traz e não apaga a que o banco já tem. gravar, descrita
abaixo, fica para o arquivo que a prefeitura entregar: nenhum programa baixa mais o PDF, porque o robots.txt do portal dela proíbe a pasta.

Entrada: uma conexão no banco do piloto com a migração 0008 aplicada, o slug da prefeitura do cadastro, o idPcaPncp do plano
e as linhas de DFD que contato/plano_pdf.py leu do PDF (nome da unidade, descrição, quantidade, valores e o Nº PNCP do bloco).
O que acontece:
1- lê as linhas do plano que o leitor do portal gravou (item_do_plano_anual, sem as retiradas) e o cadastro de secretarias da
   prefeitura (nome e apelidos);
2- casa cada linha do plano com a do PDF (plano_pdf.casar) e cada nome com o cadastro (plano_pdf.no_cadastro);
3- grava uma linha por item em secretaria_do_item_do_plano. A linha igual à que já está no banco não é regravada (a segunda
   rodada devolve 0 novas e 0 alteradas, e não mexe em calculada_em). Nome que o cadastro não tem grava o nome lido e deixa
   secretaria_id vazio, com o motivo escrito, e entra na lista de faltantes do resultado.
Saída: um dicionário com as contagens, de onde veio cada secretaria, e a lista de nomes fora do cadastro.
Nada aqui chama rede ou modelo, e nada conhece a cidade.
"""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

from contato import db, plano_pdf

CAMPOS_DA_LINHA = ("dfd", "unidade", "descricao", "quantidade", "valor_unitario", "valor_total", "numero_pdf")
LIMITE_DE_LINHAS = 5000


class EntradaInvalida(ValueError):
    """A prefeitura não está no cadastro, o plano não existe no banco ou as linhas do PDF vieram fora do formato."""


def linhas_de_dicionarios(dados: Sequence[Mapping]) -> list[plano_pdf.LinhaDoPdf]:
    if not isinstance(dados, list) or not 1 <= len(dados) <= LIMITE_DE_LINHAS:
        raise EntradaInvalida(f"linhas tem de ser uma lista de 1 a {LIMITE_DE_LINHAS} linhas do PDF")
    saida = []
    for l in dados:
        if not isinstance(l, dict) or not set(CAMPOS_DA_LINHA) <= set(l):
            raise EntradaInvalida("toda linha do PDF tem de trazer " + ", ".join(CAMPOS_DA_LINHA))
        if not isinstance(l["unidade"], str) or not isinstance(l["dfd"], str):
            raise EntradaInvalida("unidade e dfd sao texto")
        for campo in ("valor_unitario", "valor_total"):
            if isinstance(l[campo], bool) or not isinstance(l[campo], (int, float)):
                raise EntradaInvalida(f"{campo} e numero")
        for campo in ("quantidade",):
            if l[campo] is not None and (isinstance(l[campo], bool) or not isinstance(l[campo], (int, float))):
                raise EntradaInvalida(f"{campo} e numero ou nulo")
        if l["numero_pdf"] is not None and (isinstance(l["numero_pdf"], bool) or not isinstance(l["numero_pdf"], int)):
            raise EntradaInvalida("numero_pdf e inteiro ou nulo")
        saida.append(plano_pdf.LinhaDoPdf(
            posicao=0, dfd=l["dfd"], unidade=l["unidade"], descricao=str(l["descricao"] or ""), quantidade=l["quantidade"],
            valor_unitario=float(l["valor_unitario"]), valor_total=float(l["valor_total"]), numero_pdf=l["numero_pdf"]))
    return saida


def linhas_como_dicionarios(linhas: Sequence[plano_pdf.LinhaDoPdf]) -> list[dict]:
    """As linhas do PDF no formato que viaja pela função do banco do piloto."""
    return [{c: getattr(l, c) for c in CAMPOS_DA_LINHA} for l in linhas]


def cadastro_da_prefeitura(con: db.Conexao, prefeitura: str) -> list[dict]:
    """As secretarias do cadastro (id, nome, apelidos). Dentro da transação, diz à regra de acesso por linha que quem lê é a carga."""
    con.execute("SELECT set_config('app.papel', 'carga', true)")
    linha = con.execute("SELECT id FROM prefeitura WHERE slug = %s", (prefeitura,)).fetchone()
    if linha is None:
        raise EntradaInvalida(f"prefeitura {prefeitura!r} fora do cadastro")
    return [{"id": int(s["id"]), "slug": s["slug"], "nome": s["nome"], "apelidos": json.loads(s["apelidos"])}
            for s in con.execute("SELECT id, slug, nome, apelidos FROM secretaria WHERE prefeitura_id = %s ORDER BY id",
                                 (linha["id"],)).fetchall()]


O_PORTAL_NAO_DIZ = "o portal nacional nao diz a secretaria desta linha"


def _itens_do_plano(con: db.Conexao, id_pca: str) -> list[dict]:
    itens = [dict(i) for i in con.execute(
        "SELECT numero_item, descricao, quantidade, valor_unitario, valor_total, unidade_requisitante "
        "FROM item_do_plano_anual WHERE id_pca = %s AND retirado_em IS NULL ORDER BY numero_item", (id_pca,)).fetchall()]
    if not itens:
        raise EntradaInvalida(f"o plano {id_pca!r} nao tem itens no banco: o leitor do portal tem de gravar o plano antes")
    return itens


def gravar_do_portal(con: db.Conexao, *, prefeitura: str, id_pca: str, agora: str | None = None) -> dict:
    """Anota a secretaria que o portal nacional traz em cada linha viva do plano. A linha que ele manda sem secretaria ganha o motivo quando o banco nada sabia dela,
    e fica como está quando já sabia. O nome que o cadastro não tem também não apaga uma secretaria já ligada.
    `mudaram_de_classe` são as linhas cuja secretaria veio do PDF e que o órgão revisou depois, com outra classe: a secretaria delas é a da linha antiga, e uma pessoa confere."""
    agora = agora or db.agora_iso()
    with db.escrever(con):
        cadastro = cadastro_da_prefeitura(con, prefeitura)
        itens = _itens_do_plano(con, id_pca)
        novas = alteradas = 0
        for item in itens:
            nome = (item["unidade_requisitante"] or "").strip() or None
            sec = plano_pdf.no_cadastro(nome, cadastro)
            motivo = O_PORTAL_NAO_DIZ if nome is None else "o nome lido nao esta no cadastro de secretarias" if sec is None else None
            linha = con.execute(
                "INSERT INTO secretaria_do_item_do_plano AS t (id_pca, numero_item, secretaria_id, nome_lido, origem, como, motivo, calculada_em) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (id_pca, numero_item) DO UPDATE SET "
                "secretaria_id = EXCLUDED.secretaria_id, nome_lido = EXCLUDED.nome_lido, origem = EXCLUDED.origem, "
                "como = EXCLUDED.como, motivo = EXCLUDED.motivo, calculada_em = EXCLUDED.calculada_em "
                "WHERE (t.secretaria_id, t.nome_lido, t.origem, t.como, t.motivo) IS DISTINCT FROM "
                "(EXCLUDED.secretaria_id, EXCLUDED.nome_lido, EXCLUDED.origem, EXCLUDED.como, EXCLUDED.motivo) "
                "AND (EXCLUDED.secretaria_id IS NOT NULL OR (EXCLUDED.nome_lido IS NOT NULL AND t.secretaria_id IS NULL)) "
                "RETURNING (xmax = 0) AS nova",
                (id_pca, item["numero_item"], None if sec is None else sec["id"], nome, "portal" if nome else "nenhuma",
                 "portal" if nome else "nao_casou", motivo, agora)).fetchone()
            if linha is not None:
                novas += bool(linha["nova"])
                alteradas += not linha["nova"]
        com = con.execute("SELECT count(*) AS n FROM secretaria_do_item_do_plano s JOIN item_do_plano_anual i USING (id_pca, numero_item) "
                          "WHERE id_pca = %s AND i.retirado_em IS NULL AND s.secretaria_id IS NOT NULL", (id_pca,)).fetchone()["n"]
        mudaram = [l["numero_item"] for l in con.execute(
            "SELECT DISTINCT numero_item FROM secretaria_do_item_do_plano s JOIN mudanca_do_plano_anual m USING (id_pca, numero_item) "
            "WHERE id_pca = %s AND s.origem = 'pdf' AND m.tipo = 'alterado' AND m.registrada_em > s.calculada_em "
            "AND (m.antes::json ->> 'classe_codigo') IS DISTINCT FROM (m.depois::json ->> 'classe_codigo') ORDER BY numero_item", (id_pca,)).fetchall()]
    return {"id_pca": id_pca, "itens": len(itens), "do_portal": sum(1 for i in itens if (i["unidade_requisitante"] or "").strip()), "no_cadastro": com,
            "sem_secretaria": len(itens) - com, "novas": novas, "alteradas": alteradas, "iguais": len(itens) - novas - alteradas, "mudaram_de_classe": mudaram}


def gravar(con: db.Conexao, *, prefeitura: str, id_pca: str, linhas: Sequence[plano_pdf.LinhaDoPdf],
           agora: str | None = None) -> dict:
    agora = agora or db.agora_iso()
    with db.escrever(con):
        cadastro = cadastro_da_prefeitura(con, prefeitura)
        itens = _itens_do_plano(con, id_pca)
        resultado = plano_pdf.casar(itens, list(linhas))
        novas = alteradas = 0
        for c in resultado.casamentos:
            sec = plano_pdf.no_cadastro(c.secretaria, cadastro)
            motivo = c.motivo
            if c.secretaria and sec is None:
                motivo = "o nome lido nao esta no cadastro de secretarias"
            linha = con.execute(
                "INSERT INTO secretaria_do_item_do_plano AS t (id_pca, numero_item, secretaria_id, nome_lido, origem, como, motivo, calculada_em) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (id_pca, numero_item) DO UPDATE SET "
                "secretaria_id = EXCLUDED.secretaria_id, nome_lido = EXCLUDED.nome_lido, origem = EXCLUDED.origem, "
                "como = EXCLUDED.como, motivo = EXCLUDED.motivo, calculada_em = EXCLUDED.calculada_em "
                "WHERE (t.secretaria_id, t.nome_lido, t.origem, t.como, t.motivo) IS DISTINCT FROM "
                "(EXCLUDED.secretaria_id, EXCLUDED.nome_lido, EXCLUDED.origem, EXCLUDED.como, EXCLUDED.motivo) "
                "RETURNING (xmax = 0) AS nova",
                (id_pca, c.numero_item, None if sec is None else sec["id"], None if c.secretaria is None else c.secretaria.strip(),
                 c.origem, c.como, motivo, agora)).fetchone()
            if linha is not None:
                novas += bool(linha["nova"])
                alteradas += not linha["nova"]
    faltantes = plano_pdf.faltantes(resultado, cadastro)
    return {
        "id_pca": id_pca, "itens": len(itens), "linhas_do_pdf": resultado.linhas_do_pdf,
        "com_secretaria": resultado.com_secretaria(), "sem_secretaria": len(itens) - resultado.com_secretaria(),
        "no_cadastro": sum(1 for c in resultado.casamentos if plano_pdf.no_cadastro(c.secretaria, cadastro)),
        "por_como": resultado.por_como(), "novas": novas, "alteradas": alteradas, "iguais": len(itens) - novas - alteradas,
        "fora_do_cadastro": faltantes, "conflitos_com_o_portal": resultado.conflitos_com_o_portal,
        "sem_casar": [{"numero_item": c.numero_item, "motivo": c.motivo} for c in resultado.casamentos if c.como == "nao_casou"],
    }
