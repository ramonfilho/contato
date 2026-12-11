"""As permissões que a carga do mapa pede ao usuário restrito do banco, dadas pelo dono do banco.

    python -m carga_mapa.permissoes [papel]      no Mac, com a URL do dono no Keychain (item venda.banco_url)

Entrada: a URL do dono (contato_admin), lida do Keychain pelo contato.segredos, e o nome do usuário restrito (o padrão é
contato_lambda, o da URL do Parameter Store /contato/venda/banco_url, que o contêiner da varredura recebe).
O que acontece: leitura, inserção e atualização nas tabelas que a carga das fontes grava (municipio, orgao, pessoa,
porta e meta), na publicacao, na progresso_da_leitura_por_data_e_fonte e na contrato_potencial, que o laço do PNCP grava pela
Lambda banco com o mesmo usuário, e o esquema derivado, onde
o dbt cria as visões, com USAGE e CREATE para o mesmo usuário. Nada de apagar linha nem de criar tabela no esquema
public. Rodar de novo não muda nada.
Saída: a lista do que foi concedido, sem a URL.
"""
from __future__ import annotations

import sys

from psycopg import sql

# A tabela compra saiu da lista em 10/12/2026, com a migração 0011, que a apaga. publicacao e progresso_da_leitura_por_data_e_fonte: a tabela única e o registro de leitura da
# migração 0006, de 08/12/2026, que o mesmo laço grava. A 0006 precisa estar aplicada antes de este programa rodar.
# contrato_potencial: a marca de produto da migração 0008, que a Lambda banco grava junto com a publicação.
# conferencia_de_prorrogacao: a releitura do contrato perto do fim, da migração 0009, gravada pela Lambda banco.
ESCRITA = ("municipio", "orgao", "pessoa", "porta", "meta", "publicacao", "progresso_da_leitura_por_data_e_fonte",
           "contrato_potencial", "conferencia_de_prorrogacao")
ESQUEMA_DERIVADO = "derivado"


def aplicar(con, papel: str, esquema: str = "public", derivado: str = ESQUEMA_DERIVADO) -> list[str]:
    """Concede ao papel a escrita da carga no esquema e o esquema das visões do dbt. Devolve o que foi concedido."""
    feitos: list[str] = []
    for tabela in ESCRITA:
        con.execute(
            sql.SQL("GRANT SELECT, INSERT, UPDATE ON {}.{} TO {}").format(
                sql.Identifier(esquema), sql.Identifier(tabela), sql.Identifier(papel)
            )
        )
        feitos.append(f"SELECT, INSERT, UPDATE em {esquema}.{tabela}")
    con.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(derivado)))
    con.execute(sql.SQL("GRANT USAGE, CREATE ON SCHEMA {} TO {}").format(sql.Identifier(derivado), sql.Identifier(papel)))
    feitos.append(f"USAGE, CREATE no esquema {derivado}")
    return feitos


def main(argv: list[str] | None = None) -> int:
    import psycopg

    from contato import segredos

    args = sys.argv[1:] if argv is None else argv
    papel = args[0] if args else "contato_lambda"
    url = segredos.keychain("venda", "banco_url")
    if not url:
        print("sem a URL do dono no Keychain (item venda.banco_url)", file=sys.stderr)
        return 1
    with psycopg.connect(url, autocommit=True, connect_timeout=15) as con:
        for linha in aplicar(con, papel):
            print(f"{papel}: {linha}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
