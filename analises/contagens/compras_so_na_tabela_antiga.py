"""Retrato das compras que só existem na tabela antiga compra (instância venda), só com leitura. Nasceu em 09/12/2026.

Pergunta que o retrato responde, antes da migração 0010: o que são as compras do Portal Nacional que estão na tabela
compra e não estão na tabela publicacao (de quando são, de que modalidade, o que falta nelas), e por que a releitura
não as trouxe. A decisão de copiar é do Ramon, de 09/12/2026 às 12:11: "5- copia".

Entrada: o banco Postgres contato-venda (us-east-1). A URL vem do parâmetro cifrado /contato/venda/banco_url pela CLI
da AWS (perfil agentes), fica só na memória e nunca é impressa. Antes de abrir, o script confere o nome do usuário da
URL e só segue quando é o usuário restrito (contato_lambda), porque o usuário dono não abre o banco a partir do Mac.
A conexão abre por db.conectar_leitura, que liga default_transaction_read_only, e o script ainda recusa qualquer
consulta com palavra de escrita ou DDL. Com o argumento "portal", o script pergunta ao Portal Nacional se quatro
dessas compras ainda existem lá (duas das mais velhas e duas das mais novas), e confere o endereço da pergunta com uma
compra que está nas duas tabelas.
Saída: JSON só com contagens, datas e número de modalidade, no stdout.

Uso, com o Python do venv do contato:
    python analises/contagens/compras_so_na_tabela_antiga.py
    python analises/contagens/compras_so_na_tabela_antiga.py portal
"""
import json
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from contato import db  # noqa: E402
from contato.guarda import sem_senha  # noqa: E402

USUARIO_RESTRITO = "contato_lambda"
ESCRITA = re.compile(r"\b(insert|update|delete|alter|create|drop|truncate|grant|revoke|copy|vacuum|merge|call|do)\b",
                     re.I)
NA_NOVA = "p.fonte = 'pncp' AND p.chave_origem = c.numero_controle AND p.etapa = 'compra'"
SO = "WITH so AS (SELECT c.* FROM compra c WHERE NOT EXISTS (SELECT 1 FROM publicacao p WHERE " + NA_NOVA + ")) "
COLUNAS = ("cnpj_orgao", "orgao", "uf", "ibge", "municipio", "modalidade", "modo_disputa", "objeto", "valor_estimado",
           "publicada_em", "abre_em", "encerra_em", "link_origem")

CONSULTAS = {
    "quem_sou": "SELECT now()::text AS agora, (current_user = 'contato_lambda') AS usuario_restrito, "
                "current_setting('default_transaction_read_only') AS so_leitura",
    "totais": SO + "SELECT (SELECT count(*) FROM compra) AS na_compra, "
              "(SELECT count(*) FROM publicacao WHERE fonte = 'pncp' AND etapa = 'compra') AS na_publicacao, "
              "(SELECT count(*) FROM publicacao) AS publicacao_inteira, (SELECT count(*) FROM so) AS so_na_compra",
    "por_mes_de_publicacao": "SELECT substr(c.publicada_em, 1, 7) AS mes, count(*) AS na_compra, "
                             "count(*) FILTER (WHERE p.chave_origem IS NULL) AS so_na_compra "
                             "FROM compra c LEFT JOIN publicacao p ON " + NA_NOVA + " GROUP BY 1 ORDER BY 1",
    "por_dia_de_leitura": SO + "SELECT substr(lido_em, 1, 10) AS dia_lido, count(*) AS n FROM so "
                               "GROUP BY 1 ORDER BY 2 DESC LIMIT 12",
    "faixas": SO + "SELECT count(DISTINCT substr(lido_em, 1, 10)) AS dias_de_leitura, "
                   "count(DISTINCT substr(publicada_em, 1, 10)) AS dias_de_publicacao, "
                   "min(lido_em) AS primeira_leitura, max(lido_em) AS ultima_leitura, "
                   "max(atualizado_em) AS ultima_atualizacao, min(publicada_em) AS publicada_mais_velha, "
                   "max(publicada_em) AS publicada_mais_nova, max(encerra_em) AS encerra_mais_tarde, "
                   "count(*) FILTER (WHERE encerra_em::timestamptz > now()) AS ainda_abertas, "
                   "count(*) FILTER (WHERE atualizado_em <> lido_em) AS atualizadas_depois FROM so",
    "por_modalidade": SO + "SELECT modalidade, count(*) AS n FROM so GROUP BY 1 ORDER BY 2 DESC",
    "por_uf": SO + "SELECT uf, count(*) AS n FROM so GROUP BY 1 ORDER BY 2 DESC LIMIT 8",
    "o_que_falta": SO + "SELECT " + ", ".join(f"count(*) FILTER (WHERE {c} IS NULL) AS sem_{c}" for c in COLUNAS)
                   + ", count(*) FILTER (WHERE valor_estimado < 0) AS valor_negativo, "
                     "count(*) FILTER (WHERE numero_controle !~ '^[0-9A-Z]{12}[0-9]{2}-1-[0-9]{6}/[0-9]{4}$') "
                     "AS numero_fora_do_padrao FROM so",
    "na_publicacao_com_outra_etapa": SO + "SELECT count(*) AS n FROM so WHERE EXISTS "
                                          "(SELECT 1 FROM publicacao p WHERE p.chave_origem = so.numero_controle)",
    "comeco_da_publicacao": "SELECT min(lido_em) AS primeira_leitura, min(publicada_em) AS publicada_mais_velha, "
                            "max(publicada_em) AS publicada_mais_nova FROM publicacao "
                            "WHERE fonte = 'pncp' AND etapa = 'compra'",
    "registro_dos_dias": SO + ", dias AS (SELECT substr(publicada_em, 1, 10) AS dia, count(*) AS so_na_compra FROM so "
                              "GROUP BY 1 ORDER BY 2 DESC LIMIT 8) SELECT d.dia, d.so_na_compra, "
                              "(SELECT count(*) FROM compra c WHERE substr(c.publicada_em, 1, 10) = d.dia) AS na_compra, "
                              "(SELECT sum(l.total_fonte) FROM leitura_fonte l WHERE l.fonte = 'pncp' "
                              "AND l.etapa = 'compra' AND l.dia = d.dia) AS total_do_portal, "
                              "(SELECT sum(l.total_gravado) FROM leitura_fonte l WHERE l.fonte = 'pncp' "
                              "AND l.etapa = 'compra' AND l.dia = d.dia) AS total_gravado, "
                              "(SELECT max(l.lido_em) FROM leitura_fonte l WHERE l.fonte = 'pncp' "
                              "AND l.etapa = 'compra' AND l.dia = d.dia) AS registro_lido_em "
                              "FROM dias d ORDER BY d.so_na_compra DESC",
}
AMOSTRA = SO + ("(SELECT 'so_na_compra' AS grupo, numero_controle, publicada_em FROM so "
                "ORDER BY publicada_em ASC NULLS LAST LIMIT 2) UNION ALL "
                "(SELECT 'so_na_compra', numero_controle, publicada_em FROM so "
                "ORDER BY publicada_em DESC NULLS LAST LIMIT 2) UNION ALL "
                "(SELECT 'nas_duas', c.numero_controle, c.publicada_em FROM compra c JOIN publicacao p ON " + NA_NOVA
                + " ORDER BY c.publicada_em DESC NULLS LAST LIMIT 1)")
PORTAL = "https://pncp.gov.br/api/consulta/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}"


def sem_literais(sql: str) -> str:
    return re.sub(r"'[^']*'", "''", re.sub(r"--[^\n]*", "", sql))


def no_portal(numero: str) -> dict:
    """Pergunta ao Portal Nacional pela compra do número de controle e devolve só o que a resposta diz dela."""
    partes = re.fullmatch(r"([0-9A-Z]{14})-1-([0-9]{6})/([0-9]{4})", numero or "")
    if not partes:
        return {"resposta": "numero fora do padrao"}
    endereco = PORTAL.format(cnpj=partes.group(1), ano=partes.group(3), sequencial=int(partes.group(2)))
    pedido = urllib.request.Request(endereco, headers={"Accept": "application/json", "User-Agent": "python-urllib"})
    try:
        with urllib.request.urlopen(pedido, timeout=15) as resposta:
            item = json.loads(resposta.read().decode("utf-8"))
            return {"resposta": resposta.status, "situacao": item.get("situacaoCompraNome"),
                    "atualizada_no_portal": str(item.get("dataAtualizacao"))[:10]}
    except urllib.error.HTTPError as erro:
        return {"resposta": erro.code}
    except Exception as erro:  # noqa: BLE001
        return {"resposta": type(erro).__name__}


def main() -> None:
    for nome, sql in {**CONSULTAS, "amostra": AMOSTRA}.items():
        if ESCRITA.search(sem_literais(sql)):
            sys.exit(f"consulta {nome} tem palavra de escrita, recusada")
    r = subprocess.run(["aws", "ssm", "get-parameter", "--profile", "agentes", "--region", "us-east-1",
                        "--name", "/contato/venda/banco_url", "--with-decryption",
                        "--query", "Parameter.Value", "--output", "text"],
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0 or not r.stdout.strip():
        sys.exit("SSM falhou: " + sem_senha(r.stderr.strip())[:300])
    url = r.stdout.strip()
    if urllib.parse.urlsplit(url).username != USUARIO_RESTRITO:
        sys.exit("a URL do parametro nao e do usuario restrito, e o banco nao foi aberto")
    try:
        con = db.conectar_leitura("venda", url)
    except Exception as e:  # noqa: BLE001
        sys.exit("conexao falhou: " + type(e).__name__ + " " + sem_senha(str(e))[:400])
    saida = {}
    try:
        if con.execute("SELECT current_setting('default_transaction_read_only')").fetchone()[0] != "on":
            sys.exit("a conexao nao ficou so de leitura")
        con.execute("SET statement_timeout = '60s'")
        for nome, sql in CONSULTAS.items():
            try:
                linhas = con.execute(sql).fetchall()
                saida[nome] = [{k: (v if isinstance(v, (int, float, bool, type(None))) else str(v))
                                for k, v in dict(linha).items()} for linha in linhas]
            except Exception as e:  # noqa: BLE001
                saida[nome] = "ERRO " + type(e).__name__ + ": " + sem_senha(str(e))[:300]
                con.rollback()
        if sys.argv[1:] == ["portal"]:
            amostra = [dict(linha) for linha in con.execute(AMOSTRA).fetchall()]
            saida["no_portal"] = [{"grupo": a["grupo"], "mes_de_publicacao": str(a["publicada_em"])[:7],
                                   **no_portal(a["numero_controle"])} for a in amostra]
    finally:
        con.close()
    print(json.dumps(saida, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
