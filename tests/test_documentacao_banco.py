"""A documentação do banco (docs/banco_de_dados.md) acompanha o esquema.

Entra a migração aplicada num banco novo. O teste confere que cada tabela e cada visão têm a sua
seção ### `nome` no documento, e que cada coluna aparece na tabela de colunas daquela seção. Depois
roda, na ordem do documento, cada bloco sql dele no mesmo banco: os exemplos de linha e as consultas
precisam funcionar de verdade.
"""
import re
from pathlib import Path

import pytest

from contato import db

DOC = Path(__file__).resolve().parents[1] / "docs" / "banco_de_dados.md"


def _secoes(texto):
    partes = re.split(r"^### `([a-z_]+)`\s*$", texto, flags=re.MULTILINE)
    return {partes[i]: partes[i + 1] for i in range(1, len(partes), 2)}


@pytest.fixture
def banco(novo_banco_url, tmp_path):
    con = db.conectar("venda", novo_banco_url())
    yield con
    con.close()


def test_toda_tabela_visao_e_coluna_esta_documentada(banco):
    secoes = _secoes(DOC.read_text(encoding="utf-8"))
    objetos = db.tabelas(banco) + db.visoes(banco)
    faltam = []
    for nome in objetos:
        if nome not in secoes:
            faltam.append(nome)
            continue
        for coluna in db.colunas(banco, nome):
            if f"| `{coluna}` |" not in secoes[nome]:
                faltam.append(f"{nome}.{coluna}")
    assert faltam == []
    assert set(secoes) == set(objetos)


def test_todo_bloco_sql_do_documento_roda(banco):
    blocos = re.findall(r"```sql\n(.*?)```", DOC.read_text(encoding="utf-8"), flags=re.DOTALL)
    assert len(blocos) >= 30
    for numero, bloco in enumerate(blocos, start=1):
        try:
            banco.executescript(bloco)
            for comando in db.declaracoes(bloco):
                if comando.lstrip().upper().startswith("SELECT"):
                    banco.execute(comando).fetchall()
        except Exception as erro:  # noqa: BLE001
            pytest.fail(f"bloco sql {numero} do documento falhou: {erro}\n{bloco}")
    assert banco.execute("SELECT COUNT(*) FROM destino").fetchone()[0] == 3
    cal = banco.execute("SELECT fim_janela, liberado_partido_em FROM calendario_cidade WHERE onda = 1").fetchone()
    assert tuple(cal) == ("2027-01-29", "2027-04-29")


def _linhas_de_coluna(secao):
    return {
        partes[1].strip("` "): partes
        for partes in (linha.split("|") for linha in secao.splitlines() if re.match(r"^\| `[a-z_0-9]+` \|", linha))
    }


SQL_CHAVES_ESTRANGEIRAS = """
SELECT tc.table_name AS tabela, kcu.column_name AS coluna, ccu.table_name AS alvo
FROM information_schema.table_constraints tc
JOIN information_schema.key_column_usage kcu
  ON kcu.constraint_name = tc.constraint_name AND kcu.constraint_schema = tc.constraint_schema
JOIN information_schema.constraint_column_usage ccu
  ON ccu.constraint_name = tc.constraint_name AND ccu.constraint_schema = tc.constraint_schema
WHERE tc.constraint_type = 'FOREIGN KEY' AND tc.table_schema = current_schema()
ORDER BY 1, 2
"""


def test_toda_chave_estrangeira_aparece_na_ficha(banco):
    secoes = _secoes(DOC.read_text(encoding="utf-8"))
    faltam = []
    chaves = banco.execute(SQL_CHAVES_ESTRANGEIRAS).fetchall()
    assert len(chaves) >= 15
    for chave in chaves:
        nome, coluna, alvo = chave["tabela"], chave["coluna"], chave["alvo"]
        cabeca = secoes[nome].split("| Coluna |")[0]
        if f"`{coluna}`" not in cabeca or alvo not in cabeca:
            faltam.append(f"{nome}.{coluna} -> {alvo}")
    assert faltam == []


def test_toda_coluna_tem_explicacao_e_exemplo(banco):
    secoes = _secoes(DOC.read_text(encoding="utf-8"))
    vazias = []
    for nome, secao in secoes.items():
        for coluna, partes in _linhas_de_coluna(secao).items():
            if len(partes) < 6 or not partes[3].strip() or not partes[4].strip():
                vazias.append(f"{nome}.{coluna}")
    assert vazias == []


def test_as_consultas_do_documento_dao_o_resultado_escrito(banco):
    texto = DOC.read_text(encoding="utf-8")
    for bloco in re.findall(r"```sql\n(.*?)```", texto, flags=re.DOTALL):
        banco.executescript(bloco)
    taxa = re.search(r"\*\*8\. .*?```sql\n(.*?)```", texto, flags=re.DOTALL).group(1)
    linhas = {(linha["canal"], linha["passo"]): linha["pct"] for linha in banco.execute(taxa)}
    assert linhas[("email", "primeira")] == 100.0
    assert tuple(banco.execute("SELECT semana, oportunidades_quentes FROM gargalo").fetchone()) == ("2026-11-30", 1)
    assert banco.execute("SELECT falhas_seguidas FROM heartbeat WHERE job = 'vazio'").fetchone()[0] == 0
    assert banco.execute("SELECT COUNT(*) FROM nao_contatar").fetchone()[0] == 2
