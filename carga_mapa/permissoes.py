"""As permissões que a carga do mapa pede ao usuário restrito do banco, dadas pelo dono do banco.

    python -m carga_mapa.permissoes [papel]      no Mac, com a URL do dono no Keychain (item venda.banco_url)

Entrada: a URL do dono (contato_admin), lida do Keychain pelo contato.segredos, e o nome do usuário restrito (o padrão é
contato_lambda, o da URL do Parameter Store /contato/venda/banco_url, que o contêiner da varredura recebe).
O que acontece: leitura, inserção e atualização nas tabelas que a carga das fontes grava (municipio, orgao, pessoa,
forma_de_contato e identidade_do_banco_e_ponto_de_parada_de_cada_fonte), na publicacao, na progresso_da_leitura_por_data_e_fonte e na contrato_potencial, que o laço do PNCP grava pela
Lambda banco com o mesmo usuário, na cidades_que_compoem_cada_consorcio, que as operações consorcios.* da mesma Lambda
gravam, a leitura da palavras_da_publicacao, que a busca de compra parecida da mesma Lambda lê, e o esquema derivado, onde
o dbt cria as visões, com USAGE e CREATE para o mesmo usuário. Nas tabelas do índice próprio da busca (INDICE_DA_BUSCA) ele
também apaga e esvazia, porque a rodada refaz o lado parado. Nas outras, nada de apagar linha, e nada de criar tabela no
esquema public. Rodar de novo não muda nada.
Saída: a lista do que foi concedido, sem a URL.

O papel da consulta livre (aplicar_consulta, de 11/12/2026): o papel contato_consulta, sem login e sem senha, só com
SELECT nas tabelas e nas visões do esquema, fora a visão destino (pessoa e forma_de_contato entraram na leitura em 11/12/2026). O
usuário restrito vira membro dele, e a operação consulta.ler da função do banco troca para ele dentro da transação
(contato/consulta_livre.py). Quem roda é o dono do banco, pela operação papel_de_consulta da função da migração.
Rodar de novo refaz as concessões do zero, então a tabela nova entra e a que passou a ser bloqueada sai.

O teto de conexões (13/12/2026): a mesma função aplicar põe no usuário restrito o teto de 10 conexões
(TETO_DE_CONEXOES, com ALTER ROLE ... CONNECTION LIMIT). Quem roda é o dono, pela operação migrar da função da
migração, a cada publicação. Rodar de novo deixa o mesmo número.
"""
from __future__ import annotations

import sys

from psycopg import sql

from contato.consulta_livre import PAPEL_CONSULTA, RELACOES_BLOQUEADAS

# A tabela compra saiu da lista em 10/12/2026, com a migração 0011, que a apaga. publicacao e progresso_da_leitura_por_data_e_fonte: a tabela única e o registro de leitura da
# migração 0006, de 08/12/2026, que o mesmo laço grava. A 0006 precisa estar aplicada antes de este programa rodar.
# contrato_potencial: a marca de produto da migração 0008, que a Lambda banco grava junto com a publicação.
# A conferência de prorrogação mora em 5 colunas da publicacao desde a migração 0013, de 11/12/2026.
# cidades_que_compoem_cada_consorcio: a tabela da migração 0016, que as operações consorcios.gravar_cidades e
# consorcios.gravar_cidades_pelo_portal da Lambda banco gravam, e que o job carga_cidades_dos_consorcios da carga
# mensal grava com o mesmo usuário (12/12/2026).
# contrato_do_tribunal_de_contas_de_minas: os contratos do arquivo do Tribunal (migração 0019, 12/12/2026), que a
# operação contratos_do_tribunal.gravar da Lambda banco grava e a comparação com o Portal atualiza.
# comparacao_do_contrato_com_outra_fonte: o resultado de comparar o contrato de uma fonte com os de outra (migração
# 0023, 15/12/2026), que a gravação e a comparação do leitor de tribunal escrevem pela Lambda banco.
# termo_do_contrato: o aditivo e a rescisão de contrato de qualquer fonte (migração 0024, 15/12/2026), que o leitor
# de cada fonte grava pela Lambda banco.
# classificacao_do_contrato_potencial: o que a leitura do objeto achou em cada contrato potencial (migração 0021,
# 12/12/2026), que a operação classificacoes.gravar da Lambda banco grava e regrava, sem apagar linha.
ESCRITA = ("municipio", "orgao", "pessoa", "forma_de_contato", "identidade_do_banco_e_ponto_de_parada_de_cada_fonte",
           "publicacao", "progresso_da_leitura_por_data_e_fonte", "contrato_potencial",
           "cidades_que_compoem_cada_consorcio", "contrato_do_tribunal_de_contas_de_minas",
           "comparacao_do_contrato_com_outra_fonte", "termo_do_contrato", "classificacao_do_contrato_potencial")
# palavras_da_publicacao: as palavras do objeto de cada publicação, guardadas para a busca de compra parecida (migração 0029, 20/12/2026).
# Os gatilhos da publicacao gravam nela com os direitos do dono, então o usuário restrito só precisa ler: a operação
# compras_parecidas.buscar da Lambda banco lê as candidatas dali. A leitura vem aqui, na mesma rodada da migração, antes de o zip novo
# entrar na função do banco.
LEITURA = ("palavras_da_publicacao",)
# As tabelas do índice próprio da busca de compra parecida (migração 0033, 23/12/2026). Só o que está nelas pode ser apagado, e tudo
# se monta de novo a partir da publicacao. Quem monta é o job contato/jobs/indice_da_busca.py, no contêiner da carga diária.
INDICE_DA_BUSCA = ("indice_da_busca_controle", "indice_da_busca_fila",
                   *(f"indice_da_busca_{t}_{lado}" for t in ("palavra", "posicao", "bloco", "compra", "raridade") for lado in (1, 2, 3, 4)),
                   *(f"indice_da_busca_trocada_{lado}" for lado in (3, 4)))
ESQUEMA_DERIVADO = "derivado"
# O teto de conexões do usuário restrito, no próprio banco (13/12/2026). O usuário é o da função do banco, do contêiner
# das cargas e do dbt. De 29/11 a 13/12/2026 a rotina agendada usou até 4 conexões (3 do contêiner do fluxo diário
# das 06:00 e 1 da função), e a conta chega a 7 se todos os relógios se cruzarem nesse horário. Em 12/12/2026 a carga
# feita à mão em oito cadeias abriu 16, e o banco de 1 GB reiniciou com 58 MB livres. A nona conexão do usuário é
# recusada pelo Postgres ("too many connections for role"), e a chamada que a pediu volta com erro, sem empilhar no
# banco. O dono fica sem teto, para a migração e o conserto entrarem com o banco cheio.
TETO_DE_CONEXOES = 10


def aplicar(con, papel: str, esquema: str = "public", derivado: str = ESQUEMA_DERIVADO) -> list[str]:
    """Concede ao papel a escrita da carga no esquema e o esquema das visões do dbt, e põe nele o teto de conexões.
    Devolve o que foi feito."""
    feitos: list[str] = []
    for tabela in ESCRITA:
        con.execute(
            sql.SQL("GRANT SELECT, INSERT, UPDATE ON {}.{} TO {}").format(
                sql.Identifier(esquema), sql.Identifier(tabela), sql.Identifier(papel)
            )
        )
        feitos.append(f"SELECT, INSERT, UPDATE em {esquema}.{tabela}")
    for tabela in LEITURA:
        con.execute(sql.SQL("GRANT SELECT ON {}.{} TO {}").format(sql.Identifier(esquema), sql.Identifier(tabela), sql.Identifier(papel)))
        feitos.append(f"SELECT em {esquema}.{tabela}")
    for tabela in INDICE_DA_BUSCA:
        con.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON {}.{} TO {}").format(
            sql.Identifier(esquema), sql.Identifier(tabela), sql.Identifier(papel)))
        feitos.append(f"SELECT, INSERT, UPDATE, DELETE, TRUNCATE em {esquema}.{tabela}")
    con.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(derivado)))
    con.execute(sql.SQL("GRANT USAGE, CREATE ON SCHEMA {} TO {}").format(sql.Identifier(derivado), sql.Identifier(papel)))
    feitos.append(f"USAGE, CREATE no esquema {derivado}")
    con.execute(
        sql.SQL("ALTER ROLE {} CONNECTION LIMIT {}").format(sql.Identifier(papel), sql.Literal(TETO_DE_CONEXOES))
    )
    feitos.append(f"teto de {TETO_DE_CONEXOES} conexoes para {papel}")
    return feitos


def _visoes_que_leem(con, esquema: str, bloqueadas: set[str]) -> set[str]:
    """As visões do esquema que leem uma relação bloqueada, direto ou por outra visão."""
    usos = con.execute(
        "SELECT view_name, table_name FROM information_schema.view_table_usage "
        "WHERE view_schema = %s AND table_schema = %s", (esquema, esquema)).fetchall()
    fora: set[str] = set()
    mudou = True
    while mudou:
        mudou = False
        for visao, lida in usos:
            if visao not in fora and (lida in bloqueadas or lida in fora):
                fora.add(visao)
                mudou = True
    return fora


def aplicar_consulta(con, membro: str, papel: str = PAPEL_CONSULTA, esquema: str = "public",
                     bloqueadas: tuple[str, ...] = RELACOES_BLOQUEADAS) -> dict:
    """Cria (se faltar) o papel só de leitura da consulta livre, refaz as concessões dele e põe o membro dentro.

    Devolve {"papel", "criado", "membro", "leitura": [...], "fora": [...]}: o que o papel lê e o que ficou fora."""
    criado = con.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (papel,)).fetchone() is None
    nome, onde = sql.Identifier(papel), sql.Identifier(esquema)
    if criado:
        con.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(nome))
    con.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM {}").format(onde, nome))
    con.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(onde, nome))
    relacoes = [str(linha[0]) for linha in con.execute(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = %s AND c.relkind IN ('r', 'p', 'v', 'm') ORDER BY c.relname", (esquema,)).fetchall()]
    fora = set(bloqueadas) | _visoes_que_leem(con, esquema, set(bloqueadas))
    leitura = [relacao for relacao in relacoes if relacao not in fora]
    for relacao in leitura:
        con.execute(sql.SQL("GRANT SELECT ON {}.{} TO {}").format(onde, sql.Identifier(relacao), nome))
    con.execute(sql.SQL("GRANT {} TO {}").format(nome, sql.Identifier(membro)))
    return {"papel": papel, "criado": criado, "membro": membro, "leitura": leitura,
            "fora": sorted(relacao for relacao in relacoes if relacao in fora)}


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
