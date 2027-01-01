"""Os dados tirados de compras já publicadas que as duas versões do programa que escreve consultam (01/01/2027).

Para que serve: o horário e o endereço da última compra de cada secretaria, e o nome do termo de onde saiu cada sugestão. Eles não vão para o repositório, que é público, e por isso moram no banco.
Entrada: o arquivo que scripts/copia_a_escrita.py grava fora do repositório, pela operação escrita.guardar_tabelas. Saída: o mesmo conteúdo, por escrita.ler_tabelas.
Sem as tabelas as versões escrevem do mesmo jeito: o horário vira pergunta, e a sugestão sem origem não entra.
Onde fica: a chave escrita_da_compra.tabelas de identidade_do_banco_e_ponto_de_parada_de_cada_fonte, que já guarda uma marca por fonte. Não há tabela nova.
Quem usa: contato/escrita_pelas_versoes.py. Como se prova: tests/test_escrita_das_versoes.py.
"""
from __future__ import annotations

import json
from typing import Any

from contato import acesso_do_piloto, db
from contato.porta_do_cpf import texto_sem_cpf

CHAVE, TAMANHO = "escrita_da_compra.tabelas", 300_000
# {versão: {nome da tabela: o tipo dela}}
TABELAS: dict[str, dict[str, type]] = {"sem_ia": {"horario": list, "vizinho": list, "endereco_de_obras": str, "fontes": dict}, "agente_redator": {"ultimas_compras": list}}


class TabelaInvalida(ValueError):
    """As tabelas não têm o formato que as versões leem, ou trazem CPF."""


def guardar(con: db.Conexao, tabelas: Any) -> dict[str, int]:
    """Troca as tabelas inteiras. Volta quantas linhas cada uma tem."""
    if not isinstance(tabelas, dict) or set(tabelas) != set(TABELAS) or any(
            not isinstance(tabelas[v], dict) or set(tabelas[v]) != set(t) or any(not isinstance(tabelas[v][n], tipo) for n, tipo in t.items()) for v, t in TABELAS.items()):
        raise TabelaInvalida(f"as tabelas tem de ser {TABELAS}")
    valor = json.dumps(tabelas, ensure_ascii=False, sort_keys=True)
    if len(valor) > TAMANHO or texto_sem_cpf(valor) != valor:
        raise TabelaInvalida(f"as tabelas vao ate {TAMANHO} letras e nao trazem CPF")
    with db.escrever(con):
        con.execute("INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s) ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor", (CHAVE, valor))
    return {f"{v}.{n}": len(x) for v, t in tabelas.items() for n, x in t.items()}


def ler(con: db.Conexao) -> dict[str, Any]:
    linha = con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s", (CHAVE,)).fetchone()
    return json.loads(linha["valor"]) if linha else {}


def medidas(con: db.Conexao, usuario_id: int, *, desde: str = "", ate: str = "") -> dict[str, Any]:
    """A conta das escritas que este usuário alcança, uma por versão e por documento: quantas foram, o tempo, os tokens e o custo. Cada documento escrito conta uma vez, e o escrito de novo é outro.
    O número sai da ficha da compra, em que quem escreve deixa a medida (contato/escrita_pelas_versoes.py). O que a IA cobrou e não entrou em documento nenhum está só em chamada_de_ia."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        linhas = v.execute(
            "SELECT tipo, m ->> 'versao' AS versao, count(*) AS escritas, round(avg((m ->> 'segundos')::numeric), 1)::float AS segundos_em_media, max((m ->> 'segundos')::numeric)::float AS segundos_no_pior, "
            "sum((m ->> 'tokens_entrada')::bigint)::bigint AS tokens_entrada, sum((m ->> 'lidos_da_memoria')::bigint)::bigint AS lidos_da_memoria, sum((m ->> 'tokens_saida')::bigint)::bigint AS tokens_saida, "
            "round(sum((m ->> 'custo_usd')::numeric), 5)::float AS custo_usd FROM (SELECT DISTINCT ON (e.value -> 'medida' ->> 'documento_id') e.key AS tipo, e.value -> 'medida' AS m "
            "FROM ficha_da_compra f, jsonb_each(CASE jsonb_typeof(f.ficha -> 'escrita') WHEN 'object' THEN f.ficha -> 'escrita' ELSE '{}' END) e WHERE e.value ? 'medida' "
            "ORDER BY e.value -> 'medida' ->> 'documento_id', f.id DESC) x WHERE (%s = '' OR substr(m ->> 'em', 1, 10) >= %s) AND (%s = '' OR substr(m ->> 'em', 1, 10) <= %s) GROUP BY 1, 2 ORDER BY 2, 1",
            (desde, desde, ate, ate)).fetchall()
    return {"escritas": [dict(l) for l in linhas], "custo_usd": round(sum(l["custo_usd"] for l in linhas), 5)}
