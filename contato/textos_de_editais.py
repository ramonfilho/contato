"""A entrada de editais já lidos em texto (pelo OCR ou por outra pessoa) no banco do piloto, sem baixar nada (item 9 do sistema 1, 18/12/2026).

Para que serve: dos 270 editais de Contagem, cerca de 159 ainda não foram lidos. Quando o texto de cada um chega (um arquivo .txt por edital), esta
peça acha as citações da linha do plano (contato/referencia_ao_plano.py), grava só a citação e as frases dela, e a ligação pela prova refaz as ligações.
Entra: o texto de um arquivo de uma compra. Acontece: acha as citações, grava o arquivo em documento_da_compra pela impressão digital do texto e troca
só as citações DESSE arquivo (as dos outros arquivos da compra ficam). Sai: o arquivo gravado, ou "igual" quando o mesmo texto já estava gravado, e por
isso repetir o comando com a mesma pasta muda 0 linhas. Do texto nada fica: nem assinatura, nem nome de servidor, nem o PDF."""
from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from pathlib import Path

from contato import db
from contato.referencia_ao_plano import achar_referencias

NOME_DO_ARQUIVO = re.compile(r"^(?P<cnpj>\d{14})-1-(?P<seq>\d{6})_(?P<ano>\d{4})__(?P<doc>\d+)\.txt$")
TIPO = "texto lido por OCR"


def chave_do_nome(nome: str) -> tuple[str, int] | None:
    """18715508000131-1-000019_2026__1.txt vira ("18715508000131-1-000019/2026", 1)."""
    m = NOME_DO_ARQUIVO.match(nome)
    return (f"{m['cnpj']}-1-{m['seq']}/{m['ano']}", int(m["doc"])) if m else None


def ler_pasta(pasta: Path) -> list[tuple[str, int, str]]:
    achados = []
    for arquivo in sorted(pasta.glob("*.txt")):
        chave = chave_do_nome(arquivo.name)
        if chave:
            achados.append((chave[0], chave[1], arquivo.read_text(encoding="utf-8", errors="replace")))
    return achados


def gravar_texto(con: db.Conexao, chave_compra: str, sequencial: int, texto: str) -> str:
    """Devolve "igual", "gravado" ou "sem_compra"."""
    digital = hashlib.sha256(texto.encode("utf-8")).hexdigest()
    referencias = achar_referencias(texto)
    agora = db.agora_iso()
    with db.escrever(con):
        if con.execute("SELECT 1 FROM compra_publicada_do_orgao WHERE chave_origem = %s", (chave_compra,)).fetchone() is None:
            return "sem_compra"
        antes = con.execute("SELECT impressao_digital FROM documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s",
                            (chave_compra, sequencial)).fetchone()
        if antes is not None and next(iter(antes)) == digital:
            return "igual"
        con.execute("INSERT INTO leitura_de_documentos_da_compra (chave_compra, atualizada_no_portal_em, arquivos_na_lista, lista_lida_em, situacao) "
                    "VALUES (%s, NULL, 1, %s, 'pendente') ON CONFLICT (chave_compra) DO NOTHING", (chave_compra, agora))
        situacao = "citou" if referencias else "nao_citou"
        con.execute(
            "INSERT INTO documento_da_compra (chave_compra, sequencial_documento, tipo_nome, titulo, impressao_digital, situacao, lido_em) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (chave_compra, sequencial_documento) DO UPDATE SET tipo_nome = EXCLUDED.tipo_nome, "
            "impressao_digital = EXCLUDED.impressao_digital, situacao = EXCLUDED.situacao, lido_em = EXCLUDED.lido_em",
            (chave_compra, sequencial, TIPO, f"texto do arquivo {sequencial}", digital, situacao, agora))
        con.execute("UPDATE referencia_ao_plano_na_compra SET vigente = FALSE WHERE chave_compra = %s AND sequencial_documento = %s",
                    (chave_compra, sequencial))
        for ordem, r in enumerate(referencias, 1):
            con.execute(
                "INSERT INTO referencia_ao_plano_na_compra (chave_compra, sequencial_documento, ordem, id_pca, ano_do_plano, itens, grupo_codigo, "
                "classe_codigo, linha, lida_em, vigente) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE) ON CONFLICT (chave_compra, "
                "sequencial_documento, ordem) DO UPDATE SET id_pca = EXCLUDED.id_pca, ano_do_plano = EXCLUDED.ano_do_plano, itens = EXCLUDED.itens, "
                "grupo_codigo = EXCLUDED.grupo_codigo, classe_codigo = EXCLUDED.classe_codigo, linha = EXCLUDED.linha, lida_em = EXCLUDED.lida_em, "
                "vigente = TRUE",
                (chave_compra, sequencial, ordem, r.id_pca, r.ano_do_plano, list(r.itens), r.grupo_codigo, r.classe_codigo, r.linha[:400], agora))
        situacoes = [next(iter(l)) for l in con.execute("SELECT situacao FROM documento_da_compra WHERE chave_compra = %s", (chave_compra,)).fetchall()]
        con.execute("UPDATE leitura_de_documentos_da_compra SET situacao = %s WHERE chave_compra = %s",
                    ("citou" if "citou" in situacoes else "nao_citou" if "nao_citou" in situacoes else "pendente", chave_compra))
    return "gravado"


def gravar_textos(con: db.Conexao, textos: Iterable[tuple[str, int, str]]) -> dict:
    contagem = {"gravado": 0, "igual": 0, "sem_compra": 0}
    for chave, seq, texto in textos:
        contagem[gravar_texto(con, chave, seq, texto)] += 1
    return contagem
