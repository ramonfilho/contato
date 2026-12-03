"""Contagem por cargo no banco de contatos (instância venda), só com leitura. Nasceu em 03/12/2026.

Pergunta do Ramon, 03/12/2026 às 13:59:58: "Lista também quem pode levar ao prefeito (vice, secretários, etc.) tanto
para o nosso projeto quanto para parceiro de reurbanização."

Entrada: o banco Postgres contato-venda (us-east-1). A URL vem do parâmetro cifrado /contato/venda/banco_url pela CLI
da AWS (perfil agentes), fica só na memória e nunca é impressa. A conexão abre por db.conectar_leitura, que liga
default_transaction_read_only, e o script ainda recusa qualquer consulta com palavra de escrita ou DDL.
Saída: JSON só com contagens (nenhum nome, telefone ou e-mail), no stdout.

Uso, com o Python do venv do contato:
    python analises/contagens/cargos_quem_leva_ao_prefeito.py explora
    python analises/contagens/cargos_quem_leva_ao_prefeito.py regua
    python analises/contagens/cargos_quem_leva_ao_prefeito.py conta
"""
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from contato import db  # noqa: E402
from contato.guarda import sem_senha  # noqa: E402

ESCRITA = re.compile(r"\b(insert|update|delete|alter|create|drop|truncate|grant|revoke|copy|vacuum|merge|call|do)\b",
                     re.I)

EXPLORA = {
    "quem_sou": "SELECT now()::text AS agora, current_user AS usuario, "
                "current_setting('default_transaction_read_only') AS so_leitura",
    "papel_fonte_lugar": """
        SELECT papel_publico, fonte, count(*) AS n,
               count(*) FILTER (WHERE cnpj_orgao IS NOT NULL) AS com_orgao,
               count(*) FILTER (WHERE cnpj_orgao IS NULL AND ibge IS NOT NULL) AS so_cidade,
               count(*) FILTER (WHERE cnpj_orgao IS NULL AND ibge IS NULL AND uf IS NOT NULL) AS so_uf,
               count(*) FILTER (WHERE cargo_ate IS NOT NULL) AS saiu_do_cargo
        FROM pessoa GROUP BY 1, 2 ORDER BY 1, 3 DESC""",
    "presidente_no_texto": """
        SELECT papel_publico, fonte, count(*) AS n FROM pessoa
        WHERE cargo ILIKE '%presid%' OR cargo ILIKE '%mesa%' GROUP BY 1, 2 ORDER BY 3 DESC""",
    "porta_dono": """
        SELECT (pessoa_id IS NOT NULL) AS de_pessoa, (cnpj_orgao IS NOT NULL) AS com_orgao, canal, count(*) AS n
        FROM porta GROUP BY 1, 2, 3 ORDER BY 1, 2, 3""",
    "tipo_orgao_por_papel": """
        SELECT p.papel_publico, o.tipo, count(*) AS n FROM pessoa p JOIN orgao o ON o.cnpj = p.cnpj_orgao
        GROUP BY 1, 2 ORDER BY 1, 3 DESC""",
    "pessoa_cnpj_sem_orgao": """
        SELECT count(*) AS n FROM pessoa p
        WHERE p.cnpj_orgao IS NOT NULL AND NOT EXISTS (SELECT 1 FROM orgao o WHERE o.cnpj = p.cnpj_orgao)""",
    "sem_orgao_com_orgao_na_cidade": """
        SELECT p.papel_publico, p.fonte, count(*) AS n,
               count(*) FILTER (WHERE EXISTS (SELECT 1 FROM orgao o WHERE o.ibge = p.ibge AND o.tipo = 'camara'))
                 AS cidade_tem_camara,
               count(*) FILTER (WHERE EXISTS (SELECT 1 FROM orgao o WHERE o.ibge = p.ibge AND o.tipo = 'prefeitura'))
                 AS cidade_tem_prefeitura
        FROM pessoa p WHERE p.cnpj_orgao IS NULL AND p.ibge IS NOT NULL GROUP BY 1, 2 ORDER BY 3 DESC""",
}

# Definições (as da contagem de 03/12/2026 às 12:09, scratchpad contagem.json e contagem2.json, e da resposta ao Ramon
# das 12:18: "8.961 pessoas têm e-mail e 7.561 têm telefone ou WhatsApp [...] Para prefeito e vice o canal é o da
# prefeitura"). A unidade é a linha de pessoa (77.407 em 03/12).
# - próprio: a pessoa tem porta dela (porta.pessoa_id) de e-mail, telefone ou WhatsApp. Instagram, Facebook e LinkedIn
#   não contam, como na contagem anterior.
# - só institucional: sem porta própria, e o órgão ligado à pessoa (pessoa.cnpj_orgao) tem porta de equipe
#   (porta.cnpj_orgao, sem pessoa_id) de e-mail, telefone ou WhatsApp, de qualquer setor.
# - sem nenhum: o resto. As colunas extras dizem quantos desses só têm rede social e quantos ficam numa cidade cujo
#   órgão do cargo (a câmara para vereador, a prefeitura para os outros) tem porta de equipe, sem a ligação por CNPJ.
BASE = """
WITH base AS (
  SELECT p.id, p.papel_publico, p.fonte, p.cargo_ate,
         COALESCE(mu.uf, p.uf) AS uf_efetiva,
         lower(translate(COALESCE(p.pasta, '') || ' ' || COALESCE(p.cargo, ''),
               'áàâãäéèêëíìîïóòôõöúùûüçÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇ',
               'aaaaaeeeeiiiiooooouuuucAAAAAEEEEIIIIOOOOOUUUUC')) AS texto,
         EXISTS (SELECT 1 FROM porta t WHERE t.pessoa_id = p.id
                 AND t.canal IN ('email', 'telefone', 'whatsapp')) AS proprio,
         (p.cnpj_orgao IS NOT NULL AND EXISTS (SELECT 1 FROM porta t WHERE t.cnpj_orgao = p.cnpj_orgao
                 AND t.pessoa_id IS NULL AND t.canal IN ('email', 'telefone', 'whatsapp'))) AS institucional,
         EXISTS (SELECT 1 FROM porta t WHERE t.pessoa_id = p.id
                 AND t.canal IN ('instagram', 'facebook', 'linkedin')) AS rede_social,
         (p.cnpj_orgao IS NULL AND p.ibge IS NOT NULL AND EXISTS (
              SELECT 1 FROM orgao c JOIN porta t ON t.cnpj_orgao = c.cnpj AND t.pessoa_id IS NULL
                                   AND t.canal IN ('email', 'telefone', 'whatsapp')
              WHERE c.ibge = p.ibge
                AND c.tipo = CASE WHEN p.papel_publico = 'vereador' THEN 'camara' ELSE 'prefeitura' END))
           AS orgao_da_cidade
  FROM pessoa p
  LEFT JOIN orgao o ON o.cnpj = p.cnpj_orgao
  LEFT JOIN municipio mu ON mu.ibge = COALESCE(o.ibge, p.ibge)
), por_escopo AS (
  SELECT 'Brasil (banco inteiro)' AS escopo, b.* FROM base b
  UNION ALL
  SELECT 'Minas Gerais' AS escopo, b.* FROM base b WHERE b.uf_efetiva = 'MG'
), pastas AS (
  -- exclui: trechos apagados do texto antes de testar o inclui (agricultura não é cultura, serviços urbanos não é
  -- urbanismo, comunicação social não é assistência social). \\m é começo de palavra no regex do Postgres.
  -- socia(l|is) pega também o plural (políticas sociais), e infra-?estru pega infraestrutura escrita com erro
  -- de digitação no cargo (conserto de 03/12/2026: os 4 secretários iam para a linha da pasta não lida).
  SELECT * FROM (VALUES
    (1, 'saúde', 'saude', NULL),
    (2, 'educação', 'educa', NULL),
    (3, 'administração', 'administra', NULL),
    (4, 'governo', 'governo', NULL),
    (5, 'fazenda e finanças', 'fazenda|financ|tesour|tribut|arrecad|orcament|contab', NULL),
    (6, 'planejamento', 'planejamento', NULL),
    (7, 'obras e infraestrutura', '\\mobras|infra-?estru|servicos urbanos|servicos publicos', NULL),
    (8, 'urbanismo, habitação e regularização fundiária', '\\murban|habita|fundiari',
        'servicos urbanos|mobilidade urbana|limpeza urbana|transporte urbano|transito urbano|infraestrutura urbana|infra-estrutura urbana'),
    (9, 'meio ambiente', 'ambiente|ambiental|sustentab', NULL),
    (10, 'assistência e desenvolvimento social', 'assistencia|socia(l|is)|cidadania',
        'defesa socia(l|is)|comunicacao socia(l|is)|previdencia socia(l|is)'),
    (11, 'agricultura e desenvolvimento rural', 'agricult|agropecu|pecuaria|rural|abastecimento', NULL),
    (12, 'cultura e turismo', '\\mcultura|turismo', NULL),
    (13, 'esporte e lazer', 'esporte|desporto|lazer|juventude', NULL),
    (14, 'transporte e trânsito', 'transporte|transito|mobilidade', NULL),
    (15, 'desenvolvimento econômico', 'desenvolvimento economico|industria|comercio|emprego|empreend', NULL),
    (16, 'segurança e defesa civil', 'seguranca|defesa', 'defesa do consumidor|seguranca alimentar'),
    (17, 'gestão de pessoas', 'recursos humanos|gestao de pessoas|pessoal', NULL),
    (18, 'comunicação', 'comunica', NULL),
    (19, 'tecnologia e inovação', 'tecnologia|inovacao|ciencia|informatica', NULL),
    (20, 'gabinete', 'gabinete', NULL)
  ) AS v(ordem, pasta, inclui, exclui)
)
"""

CONTAS = """count(*) AS total,
  count(*) FILTER (WHERE proprio) AS com_proprio,
  count(*) FILTER (WHERE NOT proprio AND institucional) AS so_institucional,
  count(*) FILTER (WHERE NOT proprio AND NOT institucional) AS sem_nenhum,
  count(*) FILTER (WHERE NOT proprio AND NOT institucional AND rede_social) AS sem_nenhum_so_rede_social,
  count(*) FILTER (WHERE NOT proprio AND NOT institucional AND orgao_da_cidade) AS sem_nenhum_orgao_da_cidade_tem,
  count(*) FILTER (WHERE cargo_ate IS NOT NULL) AS ja_saiu_do_cargo"""

CASA_PASTA = ("CASE WHEN v.exclui IS NULL THEN e.texto "
              "ELSE regexp_replace(e.texto, v.exclui, '', 'g') END ~ v.inclui")

CONTA = {
    "quem_sou": EXPLORA["quem_sou"],
    "por_cargo": BASE + f"SELECT escopo, papel_publico, {CONTAS} FROM por_escopo GROUP BY 1, 2 ORDER BY 1, 3 DESC",
    "por_cargo_e_fonte": BASE + f"SELECT escopo, papel_publico, fonte, {CONTAS} FROM por_escopo "
                                "GROUP BY 1, 2, 3 ORDER BY 1, 2, 4 DESC",
    "secretario_por_pasta": BASE + f"""
        SELECT e.escopo, v.ordem, v.pasta, e.fonte, {CONTAS}
        FROM por_escopo e JOIN pastas v ON {CASA_PASTA}
        WHERE e.papel_publico = 'secretario' GROUP BY 1, 2, 3, 4
        UNION ALL
        SELECT e.escopo, 99, 'pasta não lida no texto', e.fonte, {CONTAS}
        FROM por_escopo e
        WHERE e.papel_publico = 'secretario' AND NOT EXISTS (SELECT 1 FROM pastas v WHERE {CASA_PASTA})
        GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 4""",
    "conferencia_contagem_anterior": """
        SELECT count(*) AS pessoas,
          count(*) FILTER (WHERE EXISTS (SELECT 1 FROM porta t WHERE t.pessoa_id = p.id AND t.canal = 'email'))
            AS com_email,
          count(*) FILTER (WHERE EXISTS (SELECT 1 FROM porta t WHERE t.pessoa_id = p.id
                                         AND t.canal IN ('telefone', 'whatsapp'))) AS com_tel_ou_whats,
          count(*) FILTER (WHERE EXISTS (SELECT 1 FROM porta t WHERE t.pessoa_id = p.id
                                         AND t.canal IN ('email', 'telefone', 'whatsapp'))) AS com_email_ou_tel
        FROM pessoa p""",
}

# Régua da leitura de pasta: quantos secretários caem em cada termo, só com booleanos e contagens (nenhum texto sai).
REGUA = {
    "urbano": BASE + """
        SELECT (texto ~ 'urbanis|urbaniz') AS urbanismo, (texto ~ 'habita') AS habitacao,
               (texto ~ 'fundiari') AS fundiaria, (texto ~ 'regulariza') AS regularizacao,
               (texto ~ 'desenvolvimento urbano|planejamento urbano|politica urbana|politicas urbanas') AS politica_urbana,
               (texto ~ 'servicos urbanos') AS servicos_urbanos,
               (texto ~ 'mobilidade urbana|transporte urbano|transito urbano') AS mobilidade_urbana,
               (texto ~ 'limpeza urbana') AS limpeza_urbana,
               (texto ~ 'infraestrutura urbana|infra-estrutura urbana') AS infraestrutura_urbana,
               (texto ~ 'urban') AS qualquer_urban, count(*) AS n
        FROM base WHERE papel_publico = 'secretario' AND texto ~ 'urban|habita|fundiari|regulariza'
        GROUP BY 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 ORDER BY n DESC""",
    "cultura": BASE + """
        SELECT (texto ~ '\\mcultura') AS cultura_palavra, (texto ~ 'agricultura') AS agricultura,
               (texto ~ 'turismo') AS turismo, count(*) AS n
        FROM base WHERE papel_publico = 'secretario' AND texto ~ 'cultura|turismo'
        GROUP BY 1, 2, 3 ORDER BY n DESC""",
    "social": BASE + """
        SELECT (texto ~ 'assistencia') AS assistencia, (texto ~ 'cidadania') AS cidadania,
               (texto ~ 'comunicacao social') AS comunicacao_social, (texto ~ 'previdencia social') AS previdencia_social,
               (texto ~ 'defesa social') AS defesa_social,
               (regexp_replace(texto, 'defesa social|comunicacao social|previdencia social', '', 'g') ~ 'social') AS social_resto,
               count(*) AS n
        FROM base WHERE papel_publico = 'secretario' AND texto ~ 'assistencia|social|cidadania'
        GROUP BY 1, 2, 3, 4, 5, 6 ORDER BY n DESC""",
    "seguranca": BASE + """
        SELECT (texto ~ 'seguranca alimentar') AS seguranca_alimentar, (texto ~ 'defesa do consumidor') AS consumidor,
               (texto ~ 'defesa civil') AS defesa_civil, (texto ~ 'defesa social') AS defesa_social,
               (texto ~ 'seguranca publica|seguranca e') AS seguranca_publica, count(*) AS n
        FROM base WHERE papel_publico = 'secretario' AND texto ~ 'seguranca|defesa'
        GROUP BY 1, 2, 3, 4, 5 ORDER BY n DESC""",
}

FASES = {"explora": EXPLORA, "regua": REGUA, "conta": CONTA}


def sem_literais(sql: str) -> str:
    return re.sub(r"'[^']*'", "''", re.sub(r"--[^\n]*", "", sql))


def main() -> None:
    consultas = FASES[sys.argv[1] if len(sys.argv) > 1 else "conta"]
    for nome, sql in consultas.items():
        if ESCRITA.search(sem_literais(sql)):
            sys.exit(f"consulta {nome} tem palavra de escrita, recusada")
    r = subprocess.run(["aws", "ssm", "get-parameter", "--profile", "agentes", "--region", "us-east-1",
                        "--name", "/contato/venda/banco_url", "--with-decryption",
                        "--query", "Parameter.Value", "--output", "text"],
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0 or not r.stdout.strip():
        sys.exit("SSM falhou: " + r.stderr.strip()[:300])
    try:
        con = db.conectar_leitura("venda", r.stdout.strip())
    except Exception as e:  # noqa: BLE001
        sys.exit("conexao falhou: " + type(e).__name__ + " " + sem_senha(str(e))[:400])
    saida = {}
    try:
        if con.execute("SELECT current_setting('default_transaction_read_only')").fetchone()[0] != "on":
            sys.exit("a conexao nao ficou so de leitura")
        con.execute("SET statement_timeout = '180s'")
        for nome, sql in consultas.items():
            try:
                linhas = con.execute(sql).fetchall()
                saida[nome] = [{k: (v if isinstance(v, (int, float, bool, type(None))) else str(v))
                                for k, v in dict(linha).items()} for linha in linhas]
            except Exception as e:  # noqa: BLE001
                saida[nome] = "ERRO " + type(e).__name__ + ": " + sem_senha(str(e))[:300]
                try:
                    con.rollback()
                except Exception:  # noqa: BLE001
                    pass
    finally:
        con.close()
    print(json.dumps(saida, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
