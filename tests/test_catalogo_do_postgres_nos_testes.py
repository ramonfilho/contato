"""Nenhum teste lê o catálogo do Postgres sem dizer de que esquema (24/12/2026).

Para que serve: os testes rodam juntos no mesmo banco, cada um num esquema. A consulta que não diz o esquema lê o do teste vizinho, e falha quando ele o apaga
no mesmo instante. Foi o que deixou o GitHub vermelho no pacote 403.
Entrada: o texto de cada consulta escrita em tests/. O que acontece: acha a que lê o catálogo e confere se ela diz o esquema ou a tabela.
Saída: a lista das que esqueceram, que tem de ser vazia."""
from __future__ import annotations

import ast
import re
from pathlib import Path

LE = re.compile(r"\b(?:FROM|JOIN)\s+(?:pg_catalog\.)?(?:pg_(?:indexes|index|views|tables|policies|policy|sequences|proc|trigger|constraint|class|attribute|type)"
                r"|information_schema\.\w+)\b", re.IGNORECASE)
DIZ = re.compile(r"current_schema\(\)|::regclass|to_regclass\(")
# filtrar pelo texto da definição faz o banco montar a definição de todos os esquemas, mesmo com o esquema escrito
FILTRA = re.compile(r"\b(?:indexdef|definition|pg_get_\w+\([^)]*\))\s*(?:NOT\s+)?(?:I?LIKE|~|=|IN\b)", re.IGNORECASE)


def esquecidas(codigo):
    partes = {id(p) for no in ast.walk(ast.parse(codigo)) if isinstance(no, ast.JoinedStr) for p in no.values}
    achadas = []
    for no in ast.walk(ast.parse(codigo)):
        if isinstance(no, ast.JoinedStr):
            texto = "".join(p.value if isinstance(p, ast.Constant) else "{}" for p in no.values)
        elif isinstance(no, ast.Constant) and isinstance(no.value, str) and id(no) not in partes:
            texto = no.value
        else:
            continue
        if LE.search(texto) and (not DIZ.search(texto) or FILTRA.search(texto)):
            achadas.append((no.lineno, texto[:120]))
    return achadas


def test_toda_consulta_ao_catalogo_nos_testes_diz_o_esquema():
    pasta = Path(__file__).parent
    assert {a.name: e for a in sorted(pasta.glob("*.py")) if a != Path(__file__) and (e := esquecidas(a.read_text(encoding="utf-8")))} == {}


def test_a_conferencia_acha_a_que_esquece_e_deixa_a_que_diz():
    diz = "SELECT indexdef FROM pg_indexes WHERE schemaname = current_schema()"
    for ruim in ("SELECT 1 FROM pg_indexes WHERE tablename = 'x'", "SELECT column_name FROM information_schema.columns WHERE table_name = 'x'",
                 diz + " AND indexdef LIKE '%UNIQUE%'"):
        assert esquecidas(f"con.execute({ruim!r})") and esquecidas(f"con.execute(f{ruim!r})"), ruim
    for bom in (diz, "SELECT 1 FROM pg_index WHERE indrelid = 'x'::regclass"):
        assert esquecidas(f"con.execute({bom!r})") == []
