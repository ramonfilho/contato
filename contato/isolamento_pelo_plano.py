"""A prova, no banco do ar, de que a compra ligada a uma linha do plano anual aparece só para a secretaria dona da linha (item 0.4, 24/12/2026).

A regra já existe: busca_do_piloto.buscar e compras_contratos.compras_por_secretaria mostram à secretaria a compra ligada, com situação
certa, a uma linha do plano dela. Nenhuma compra do ar tem essa ligação, porque ligar o plano às compras saiu do sistema de Contagem
(registro de decisões, 1114). Esta peça não liga compra real nenhuma e não oferece operação para isso. Ela só exercita a regra.
Entrada: um usuário central, a secretaria dona da linha e outra secretaria (dois slugs).
O que acontece: numa transação só, que termina em ROLLBACK em todo caminho, ela cria um usuário de cada secretaria, uma compra inventada de
unidade que o cadastro não conhece e a ligação dela a uma linha viva do plano da primeira, e lê pelas duas funções que a tela usa.
Saída: cada passo com o esperado, o visto e se bateu. Depois do ROLLBACK, uma leitura nova confere que nada ficou."""
from __future__ import annotations

import contextlib
import secrets
from collections.abc import Iterator
from typing import Any

from contato import acesso_do_piloto, busca_do_piloto, compras_contratos, dado_de_teste, db
from contato import ligacao_do_plano as lig

ORIGEM = "contagem"  # a busca e a contagem por secretaria só olham esta origem


class ProvaInvalida(ValueError):
    pass


@contextlib.contextmanager
def _visao_na_transacao(con: db.Conexao, usuario_id: int) -> Iterator[db.Conexao]:
    """O mesmo que acesso_do_piloto.visao_do_usuario, dentro da transação da prova: o SAVEPOINT desfeito devolve o papel de antes."""
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if usuario is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    con.execute("SAVEPOINT visao_da_prova")
    try:
        acesso_do_piloto.dizer_ao_banco_quem_e(con, usuario)
        yield con
    finally:
        con.execute("ROLLBACK TO SAVEPOINT visao_da_prova")
        con.execute("RELEASE SAVEPOINT visao_da_prova")


def prova(con: db.Conexao, usuario_id: int, *, secretaria: str, outra: str) -> dict[str, Any]:
    if con.in_transaction:
        raise RuntimeError("a prova abre a propria transacao")
    if secretaria == outra:
        raise ProvaInvalida("a prova precisa de duas secretarias diferentes")
    marca = secrets.token_hex(6)
    chave = f"{dado_de_teste.PREFIXO}PLANO-{marca}"
    passos: list[dict[str, Any]] = []
    emails: list[str] = []

    def anotar(passo: str, esperado: Any, visto: Any) -> None:
        passos.append({"passo": passo, "esperado": esperado, "visto": visto, "certo": esperado == visto})

    def acha(quem: int) -> int:
        grupos = busca_do_piloto.buscar(con, quem, chave, visao=_visao_na_transacao)["grupos"]
        return next(g["total"] for g in grupos if g["tipo"] == "compra")

    def conta(quem: int) -> dict:
        return compras_contratos.compras_por_secretaria(con, quem, ORIGEM, visao=_visao_na_transacao)

    con.execute("BEGIN")
    try:
        con.execute(db.SQL_TRAVA)
        central = acesso_do_piloto.usuario_por_id(con, usuario_id)
        if central is None:
            raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
        if central.papel != "central":
            raise ProvaInvalida("a prova roda com um usuario central")
        with _visao_na_transacao(con, usuario_id) as v:
            ids = {l["slug"]: l["id"] for l in v.execute("SELECT id, slug FROM secretaria WHERE slug = ANY(%s)", ([secretaria, outra],)).fetchall()}
        for slug in (secretaria, outra):
            if slug not in ids:
                raise ProvaInvalida(f"secretaria {slug!r} fora do alcance do usuario")
        linha = con.execute(
            "SELECT i.id_pca, i.numero_item, i.cnpj_orgao FROM item_do_plano_anual i JOIN secretaria_do_item_do_plano s "
            "ON s.id_pca = i.id_pca AND s.numero_item = i.numero_item WHERE s.secretaria_id = %s AND i.retirado_em IS NULL "
            "ORDER BY i.ano DESC, i.id_pca, i.numero_item LIMIT 1", (ids[secretaria],)).fetchone()
        if linha is None:
            raise ProvaInvalida(f"o plano anual guardado nao tem linha viva de {secretaria!r}")

        usuarios = {}
        for slug in (secretaria, outra):
            emails.append(f"plano-{marca}-{slug}@teste.invalid")
            usuarios[slug] = con.execute(
                "INSERT INTO usuario (prefeitura_id, email, nome, senha_hash, papel, secretaria_id) "
                "VALUES (%s, %s, 'Prova do plano', %s, 'secretaria', %s) RETURNING id",
                (central.prefeitura_id, emails[-1], acesso_do_piloto.hash_da_senha(secrets.token_urlsafe(24)), ids[slug])).fetchone()["id"]
        agora = db.agora_iso()
        con.execute(
            "INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, unidade, objeto, lido_em, atualizado_em, origem) "
            "VALUES (%s, %s, %s, 'Compra inventada da prova', %s, %s, %s)", (chave, linha["cnpj_orgao"], f"Unidade {marca}", agora, agora, ORIGEM))
        antes = {slug: conta(u) for slug, u in usuarios.items()}

        anotar("central acha a compra sem ligacao", 1, acha(usuario_id))
        for slug, u in usuarios.items():
            anotar(f"{slug} acha a compra sem ligacao", 0, acha(u))

        lig.inserir(con, lig.Ligacao(linha["id_pca"], linha["numero_item"], "compra", chave, "pncp", "duvida", "comparacao", 0,
                                     {"prova": marca}), agora)
        for slug, u in usuarios.items():
            anotar(f"{slug} acha a compra com ligacao em duvida", 0, acha(u))

        con.execute("UPDATE ligacao_do_plano_anual SET situacao = 'certa' WHERE tipo_alvo = 'compra' AND chave_alvo = %s", (chave,))
        for slug, u in usuarios.items():
            ganha = 1 if slug == secretaria else 0
            depois = conta(u)
            anotar(f"{slug} acha a compra com ligacao certa", ganha, acha(u))
            anotar(f"{slug} ve a mais na contagem de compras", ganha, depois["o_usuario_ve"] - antes[slug]["o_usuario_ve"])
            anotar(f"compras de {slug} a mais pelo plano", ganha, depois["pelo_plano"].get(slug, 0) - antes[slug]["pelo_plano"].get(slug, 0))
        anotar("central acha a compra com ligacao certa", 1, acha(usuario_id))
    finally:
        con.execute("ROLLBACK")

    for nome, sql, valor in (
            ("compras", "SELECT count(*) AS n FROM compra_publicada_do_orgao WHERE chave_origem = %s", chave),
            ("ligacoes", "SELECT count(*) AS n FROM ligacao_do_plano_anual WHERE chave_alvo = %s", chave),
            ("usuarios", "SELECT count(*) AS n FROM usuario WHERE email = ANY(%s)", emails)):
        anotar(f"depois do ROLLBACK, {nome} da prova que ficaram no banco", 0, con.execute(sql, (valor,)).fetchone()["n"])
    return {"ok": all(p["certo"] for p in passos), "desfeita": True,
            "linha_do_plano": {"id_pca": linha["id_pca"], "numero_item": linha["numero_item"]}, "passos": passos}
