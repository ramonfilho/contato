"""Só leitura: quantas pessoas do banco da captação têm contato próprio, quantas só o institucional e quantas nenhum.

Entrada: o banco da instância venda (RDS contato-venda, us-east-1). A URL vem do parâmetro cifrado
/contato/venda/banco_url pela CLI da AWS (perfil agentes), fica só na memória e nunca é impressa. A conexão abre por
db.conectar_leitura, em que toda transação nasce read only, então o Postgres recusa qualquer escrita.

Processamento, com as definições da contagem de 03/12/2026 (unidade: a linha da tabela pessoa):
1- contato próprio: a pessoa é dona de uma porta (porta.pessoa_id) de e-mail, telefone ou WhatsApp. Instagram,
   Facebook, LinkedIn e formulário não contam, porque não dão para contatar direto.
2- contato institucional: o órgão em que a pessoa está (pessoa.cnpj_orgao, a prefeitura para prefeito e vice, a
   câmara para vereador) é dono de uma porta (porta.cnpj_orgao) de e-mail, telefone ou WhatsApp.
3- cada pessoa cai numa das três caixas: com próprio, sem próprio e com institucional, sem nenhum.
4- "pessoas diferentes": o vereador do SAPL com o mesmo nome normalizado de um vereador do TSE 2024 na mesma cidade
   conta uma vez, e o prefeito do PNCP com o mesmo nome do prefeito do TSE 2024 na mesma prefeitura também.
5- os órgãos fora da prefeitura e da câmara (fundos, autarquias, SAAE, consórcios, RPPS e o resto) contados por tipo,
   por fonte da linha, por origem da porta e por padrão no nome.

Saída: um JSON só com contagens, sem nome, telefone nem e-mail de ninguém, no stdout.

    ~/.venvs/contato/bin/python analises/pesquisas/contato_proprio_institucional_2026-12-03.py > contagem.json
"""
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from contato import db  # noqa: E402
from contato.guarda import sem_senha  # noqa: E402

CANAIS = "('email', 'telefone', 'whatsapp')"
NORM = ("upper(translate({c}, 'áàâãäéèêëíìîïóòôõöúùûüçÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇ', "
        "'aaaaaeeeeiiiiooooouuuucAAAAAEEEEIIIIOOOOOUUUUC'))")

# Uma linha por pessoa, com as marcas de canal. Todas as consultas de pessoa partem daqui.
BASE = f"""
base AS (
  SELECT p.id, p.papel_publico, p.fonte, p.cnpj_orgao, o.tipo AS tipo_orgao,
         COALESCE(o.ibge, p.ibge) AS cidade, COALESCE(mu.uf, p.uf) AS uf_lugar,
         {NORM.format(c='p.nome')} AS nome_n,
         EXISTS (SELECT 1 FROM porta t WHERE t.pessoa_id = p.id AND t.canal IN {CANAIS}) AS proprio,
         EXISTS (SELECT 1 FROM porta t WHERE t.pessoa_id = p.id AND t.canal = 'email') AS proprio_email,
         (p.cnpj_orgao IS NOT NULL AND EXISTS (SELECT 1 FROM porta t WHERE t.cnpj_orgao = p.cnpj_orgao
                                               AND t.canal IN {CANAIS})) AS inst,
         (p.cnpj_orgao IS NOT NULL AND EXISTS (SELECT 1 FROM porta t WHERE t.cnpj_orgao = p.cnpj_orgao
                                               AND t.canal = 'email')) AS inst_email,
         EXISTS (SELECT 1 FROM porta t WHERE t.pessoa_id = p.id
                 AND t.canal IN ('instagram', 'facebook', 'linkedin')) AS rede
  FROM pessoa p
  LEFT JOIN orgao o ON o.cnpj = p.cnpj_orgao
  LEFT JOIN municipio mu ON mu.ibge = COALESCE(o.ibge, p.ibge)
)"""

# As três caixas e a variante só com e-mail, para qualquer conjunto com as colunas proprio, inst, rede.
CAIXAS = """count(*) AS total,
  count(*) FILTER (WHERE proprio) AS com_proprio,
  count(*) FILTER (WHERE NOT proprio AND inst) AS so_institucional,
  count(*) FILTER (WHERE NOT proprio AND NOT inst) AS sem_nenhum,
  count(*) FILTER (WHERE NOT proprio AND NOT inst AND rede) AS sem_nenhum_mas_com_rede_social,
  count(*) FILTER (WHERE proprio_email) AS email_proprio,
  count(*) FILTER (WHERE NOT proprio_email AND inst_email) AS so_email_institucional,
  count(*) FILTER (WHERE NOT proprio_email AND NOT inst_email) AS sem_email"""

GRUPO = "CASE WHEN papel_publico IN ('vereador', 'prefeito', 'vice') THEN papel_publico ELSE 'outros_papeis' END"
ONDE = "COALESCE(tipo_orgao, CASE WHEN cidade IS NOT NULL THEN 'so_cidade' ELSE 'so_estado' END)"

# Vereador do SAPL que tem gêmeo no TSE 2024 (mesmo nome normalizado, mesma cidade) e prefeito de outra fonte que tem
# gêmeo no TSE 2024 (mesmo nome, mesma prefeitura) passam a ter a chave do gêmeo.
CHAVES = f"""{BASE},
gemeo AS NOT MATERIALIZED (
  SELECT p.id, p.papel_publico, p.fonte, p.cnpj_orgao, COALESCE(o.ibge, p.ibge) AS cidade, {NORM.format(c='p.nome')} AS nome_n
  FROM pessoa p LEFT JOIN orgao o ON o.cnpj = p.cnpj_orgao WHERE p.papel_publico IN ('vereador', 'prefeito')),
par_vereador AS (
  SELECT s.id AS outro_id, min(t.id) AS tse_id FROM gemeo s JOIN gemeo t
    ON t.cidade = s.cidade AND t.nome_n = s.nome_n
  WHERE s.papel_publico = 'vereador' AND t.papel_publico = 'vereador' AND s.fonte = 'sapl' AND t.fonte = 'tse_2024'
  GROUP BY s.id),
par_prefeito AS (
  SELECT s.id AS outro_id, min(t.id) AS tse_id FROM gemeo s JOIN gemeo t
    ON t.cnpj_orgao = s.cnpj_orgao AND t.nome_n = s.nome_n
  WHERE s.papel_publico = 'prefeito' AND t.papel_publico = 'prefeito' AND s.fonte <> 'tse_2024' AND t.fonte = 'tse_2024'
  GROUP BY s.id),
par AS (SELECT * FROM par_vereador UNION ALL SELECT * FROM par_prefeito),
chave AS (
  SELECT COALESCE(par.tse_id, b.id) AS chave, b.*
  FROM base b LEFT JOIN par ON par.outro_id = b.id),
pessoa_dif AS (
  SELECT chave, min({GRUPO}) AS grupo, min(uf_lugar) AS uf_lugar,
         bool_or(proprio) AS proprio, bool_or(inst) AS inst, bool_or(rede) AS rede,
         bool_or(proprio_email) AS proprio_email, bool_or(inst_email) AS inst_email
  FROM chave GROUP BY chave)"""

COM_CANAL = f"EXISTS (SELECT 1 FROM porta t WHERE t.cnpj_orgao = o.cnpj AND t.canal IN {CANAIS})"
MG = "(uf_lugar = 'MG')"

# A tabela orgao só tem índice no CNPJ, e pessoa não tem índice em cnpj_orgao: toda ligação por cidade, por raiz de CNPJ
# ou de órgão para pessoa sai por junção de conjuntos, e nunca por subconsulta linha a linha (a primeira versão, com
# EXISTS por cidade, passou de 5 minutos).
CONSULTAS = {
    "agora_no_banco": "SELECT now()::text AS agora, current_setting('default_transaction_read_only') AS so_leitura",
    # a) e b), linha por linha: o banco inteiro, por papel, por lugar, por papel e fonte, e por papel em MG e fora
    "pessoas_linhas": f"""WITH {BASE}
        SELECT CASE WHEN GROUPING(g) = 0 AND GROUPING(mg) = 0 THEN 'papel ' || g || CASE WHEN mg THEN ', MG' ELSE ', fora de MG' END
                    WHEN GROUPING(g) = 0 THEN 'papel ' || g
                    WHEN GROUPING(onde) = 0 THEN 'lugar ' || onde
                    WHEN GROUPING(papel_publico) = 0 THEN 'papel e fonte ' || papel_publico || ' / ' || fonte
                    ELSE 'todas' END AS escopo, {CAIXAS}
        FROM (SELECT *, {GRUPO} AS g, {ONDE} AS onde, COALESCE({MG}, false) AS mg FROM base) b
        GROUP BY GROUPING SETS ((), (g), (onde), (papel_publico, fonte), (g, mg)) ORDER BY escopo""",
    # a) e b), pessoas diferentes
    "pessoas_diferentes": f"""WITH {CHAVES}
        SELECT CASE WHEN GROUPING(grupo) = 0 AND GROUPING(mg) = 0 THEN 'papel ' || grupo || CASE WHEN mg THEN ', MG' ELSE ', fora de MG' END
                    WHEN GROUPING(grupo) = 0 THEN 'papel ' || grupo ELSE 'todas' END AS escopo, {CAIXAS}
        FROM (SELECT *, COALESCE({MG}, false) AS mg FROM pessoa_dif) x
        GROUP BY GROUPING SETS ((), (grupo), (grupo, mg)) ORDER BY escopo""",
    # vereador só com cidade: a câmara da mesma cidade tem canal? (leitura alternativa, fora das três caixas)
    "vereador_so_cidade_camara_da_cidade": f"""WITH {BASE},
        cam AS (SELECT c.ibge, bool_or(EXISTS (SELECT 1 FROM porta t WHERE t.cnpj_orgao = c.cnpj AND t.canal IN {CANAIS}))
                       AS com_canal
                FROM orgao c WHERE c.tipo = 'camara' GROUP BY c.ibge)
        SELECT count(*) AS vereadores_so_com_cidade,
          count(*) FILTER (WHERE b.fonte = 'sapl') AS do_sapl, count(*) FILTER (WHERE b.fonte = 'tse_2024') AS do_tse_2024,
          count(*) FILTER (WHERE NOT b.proprio) AS sem_proprio,
          count(*) FILTER (WHERE NOT b.proprio AND cam.com_canal) AS sem_proprio_e_camara_da_cidade_com_canal,
          count(*) FILTER (WHERE cam.ibge IS NULL) AS cidade_sem_camara_no_banco
        FROM base b LEFT JOIN cam ON cam.ibge = b.cidade
        WHERE b.papel_publico = 'vereador' AND b.cnpj_orgao IS NULL AND b.cidade IS NOT NULL""",
    "prefeitos_outra_fonte_contra_tse": f"""WITH pf AS (
          SELECT id, fonte, cnpj_orgao, {NORM.format(c='nome')} AS nome_n FROM pessoa WHERE papel_publico = 'prefeito')
        SELECT count(*) FILTER (WHERE fonte <> 'tse_2024') AS prefeitos_de_outra_fonte,
          count(*) FILTER (WHERE fonte <> 'tse_2024' AND EXISTS (SELECT 1 FROM pf t WHERE t.fonte = 'tse_2024'
                                         AND t.cnpj_orgao = s.cnpj_orgao)) AS na_prefeitura_que_tem_prefeito_do_tse,
          count(*) FILTER (WHERE fonte <> 'tse_2024' AND EXISTS (SELECT 1 FROM pf t WHERE t.fonte = 'tse_2024'
                                         AND t.cnpj_orgao = s.cnpj_orgao AND t.nome_n = s.nome_n)) AS mesmo_nome_do_tse,
          count(DISTINCT cnpj_orgao) AS prefeituras_com_prefeito,
          count(DISTINCT cnpj_orgao) FILTER (WHERE fonte = 'tse_2024') AS prefeituras_com_prefeito_do_tse
        FROM pf s""",
    # por prefeitura (uma por cidade): unidade diferente, só para leitura
    "prefeitos_por_prefeitura": f"""WITH {BASE}, pp AS (
          SELECT cnpj_orgao, min(uf_lugar) AS uf_lugar, bool_or(proprio) AS proprio, bool_or(inst) AS inst,
                 bool_or(rede) AS rede, bool_or(proprio_email) AS proprio_email, bool_or(inst_email) AS inst_email
          FROM base WHERE papel_publico = 'prefeito' GROUP BY cnpj_orgao)
        SELECT CASE WHEN GROUPING(mg) = 1 THEN 'Brasil' WHEN mg THEN 'MG' ELSE 'fora de MG' END AS escopo, {CAIXAS}
        FROM (SELECT *, COALESCE({MG}, false) AS mg FROM pp) x GROUP BY GROUPING SETS ((), (mg)) ORDER BY escopo""",
    "prefeituras_sem_prefeito_no_banco": """SELECT count(*) AS prefeituras, count(*) FILTER (WHERE q.cnpj_orgao IS NULL) AS sem_prefeito
        FROM orgao o LEFT JOIN (SELECT DISTINCT cnpj_orgao FROM pessoa WHERE papel_publico = 'prefeito') q
          ON q.cnpj_orgao = o.cnpj
        WHERE o.tipo = 'prefeitura'""",
    # c) órgãos fora da prefeitura e da câmara
    "orgaos_por_tipo_e_fonte": f"""SELECT o.tipo, COALESCE(o.fonte, '(vazio)') AS fonte, count(*) AS orgaos,
          count(DISTINCT o.ibge) AS cidades,
          count(*) FILTER (WHERE {COM_CANAL}) AS com_email_tel_ou_whats,
          count(*) FILTER (WHERE EXISTS (SELECT 1 FROM porta t WHERE t.cnpj_orgao = o.cnpj AND t.canal = 'email'))
            AS com_email,
          count(*) FILTER (WHERE EXISTS (SELECT 1 FROM porta t WHERE t.cnpj_orgao = o.cnpj
                                         AND t.canal IN ('telefone', 'whatsapp'))) AS com_tel_ou_whats
        FROM orgao o GROUP BY 1, 2 ORDER BY 1, 3 DESC""",
    "portas_de_orgao_por_tipo_e_origem": f"""SELECT o.tipo, t.origem, count(*) AS portas,
          count(DISTINCT o.cnpj) AS orgaos
        FROM porta t JOIN orgao o ON o.cnpj = t.cnpj_orgao WHERE t.canal IN {CANAIS}
        GROUP BY 1, 2 ORDER BY 1, 3 DESC""",
    "orgaos_outro_pelo_nome": f"""WITH o2 AS (SELECT o.*, {NORM.format(c='o.razao')} AS r, {COM_CANAL} AS com_canal
                                    FROM orgao o WHERE o.tipo = 'outro')
        SELECT CASE
            WHEN r ~ '^(MUNICIPIO|PREFEITURA)' THEN 'nome de municipio ou prefeitura'
            WHEN strpos(r, 'SECRETARIA') > 0 AND strpos(r, 'ESTADO') > 0 THEN 'secretaria de estado'
            WHEN strpos(r, 'SECRETARIA') > 0 THEN 'secretaria sem estado no nome'
            WHEN r ~ '^ESTADO D' OR strpos(r, 'GOVERNO DO ESTADO') > 0 THEN 'estado'
            WHEN strpos(r, 'FUNDO') > 0 THEN 'fundo de outro tipo'
            WHEN strpos(r, 'CAMARA') > 0 THEN 'camara (nome)'
            WHEN strpos(r, 'INSTITUTO') > 0 THEN 'instituto'
            WHEN strpos(r, 'DEPARTAMENTO') > 0 THEN 'departamento'
            WHEN strpos(r, 'SERVICO') > 0 THEN 'servico'
            ELSE 'outro nome' END AS grupo,
          count(*) AS orgaos, count(*) FILTER (WHERE com_canal) AS com_email_tel_ou_whats,
          count(*) FILTER (WHERE substr(cnpj, 9, 4) <> '0001') AS filiais
        FROM o2 GROUP BY 1 ORDER BY 2 DESC""",
    "orgaos_por_padrao_no_nome": f"""WITH o2 AS (SELECT o.*, {NORM.format(c='o.razao')} AS r, {COM_CANAL} AS com_canal
                                       FROM orgao o)
        SELECT padrao, count(*) AS orgaos, count(*) FILTER (WHERE com_canal) AS com_email_tel_ou_whats,
               count(DISTINCT ibge) AS cidades, string_agg(DISTINCT tipo, ',') AS tipos
        FROM (
          SELECT 'secretaria municipal' AS padrao, * FROM o2 WHERE strpos(r, 'SECRETARIA MUNICIPAL') > 0
          UNION ALL SELECT 'secretaria (qualquer)', * FROM o2 WHERE strpos(r, 'SECRETARIA') > 0
          UNION ALL SELECT 'cras ou centro de referencia', * FROM o2
                    WHERE r ~ '\\mCRAS\\M' OR strpos(r, 'CENTRO DE REFERENCIA') > 0
          UNION ALL SELECT 'demae ou departamento de agua', * FROM o2
                    WHERE r ~ '\\mDEMAE\\M' OR r ~ 'DEPARTAMENTO (MUNICIPAL )?DE AGUA'
          UNION ALL SELECT 'saae, semae, daae, dae, agua e esgoto ou saneamento', * FROM o2
                    WHERE r ~ '\\m(SAAE|SEMAE|DAAE|DAE|SAE|SAAEB)\\M' OR r ~ 'AGUAS? E ESGOTO' OR strpos(r, 'SANEAMENTO') > 0
          UNION ALL SELECT 'fundo municipal', * FROM o2 WHERE strpos(r, 'FUNDO MUNICIPAL') > 0
          UNION ALL SELECT 'fundo (qualquer)', * FROM o2 WHERE strpos(r, 'FUNDO') > 0
        ) x GROUP BY padrao ORDER BY orgaos DESC""",
    "orgaos_filial_da_prefeitura": f"""WITH pb AS (SELECT DISTINCT left(cnpj, 8) AS raiz FROM orgao WHERE tipo = 'prefeitura')
        SELECT o.tipo, count(*) AS orgaos, count(*) FILTER (WHERE {COM_CANAL}) AS com_email_tel_ou_whats
        FROM orgao o JOIN pb ON pb.raiz = left(o.cnpj, 8) WHERE o.tipo <> 'prefeitura'
        GROUP BY 1 ORDER BY 2 DESC""",
    "portas_por_origem_setor_e_dono": f"""SELECT origem, COALESCE(setor, '(vazio)') AS setor, (pessoa_id IS NOT NULL) AS de_pessoa,
          count(*) AS portas FROM porta WHERE canal IN {CANAIS} GROUP BY 1, 2, 3 ORDER BY 4 DESC""",
}

SEM_LACO = {"pessoas_diferentes"}


def main() -> int:
    r = subprocess.run(["aws", "ssm", "get-parameter", "--profile", "agentes", "--region", "us-east-1",
                        "--name", "/contato/venda/banco_url", "--with-decryption",
                        "--query", "Parameter.Value", "--output", "text"],
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0 or not r.stdout.strip():
        print("SSM falhou:", r.stderr.strip()[:300], file=sys.stderr)
        return 1
    try:
        con = db.conectar_leitura("venda", r.stdout.strip())
    except Exception as e:  # noqa: BLE001
        print("conexao falhou:", type(e).__name__, sem_senha(str(e))[:400], file=sys.stderr)
        return 1
    saida = {}
    con.execute("SET statement_timeout = '60s'")  # consulta lenta vira ERRO na saída, em vez de prender o banco
    for nome, consulta in CONSULTAS.items():
        inicio = time.monotonic()
        if nome in SEM_LACO:
            con.execute("SET enable_nestloop = off")  # o planejador subestima as CTEs e faria laço de 77 mil por 77 mil
        try:
            linhas = con.execute(consulta).fetchall()
            saida[nome] = [{k: (l[k] if isinstance(l[k], (int, float, bool, type(None))) else str(l[k]))
                            for k in l.keys()} for l in linhas]
        except Exception as e:  # noqa: BLE001
            saida[nome] = f"ERRO {type(e).__name__}: {sem_senha(str(e))[:300]}"
        if nome in SEM_LACO:
            con.execute("RESET enable_nestloop")
        print(f"{nome}: {time.monotonic() - inicio:.1f} s", file=sys.stderr)
    con.close()
    print(json.dumps(saida, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
