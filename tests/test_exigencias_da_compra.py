"""A lista de exigências da lei e dos decretos (item 0.1.5, 19/12/2026): cada trecho contra o artigo citado, a cobertura dos cinco
artigos centrais da Lei 14.133 e a carga no Postgres de teste. Desde a migração 0019 a lista cobre também a requisição, o aviso de
dispensa, as duas atas e o que a lei exige do fornecedor, guardado como exigência do edital.

tests/fixtures/artigos_citados_na_lista_de_exigencias.jsonl guarda o texto vigente só dos artigos que a lista cita."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from contato import db
from contato import exigencias_da_compra as lista
from contato.lambdas import compras_banco
from tests import migracoes_reservadas
from tests.dispositivos_apoio import dispositivos

FIXTURE = Path(__file__).parent / "fixtures" / "artigos_citados_na_lista_de_exigencias.jsonl"
ARTIGOS = {(a["norma"], a["numero"], a["ano"], a["artigo"]): dispositivos(a["texto"])
           for a in map(json.loads, FIXTURE.read_text(encoding="utf-8").strip().split("\n"))}
EXIGENCIAS = lista.carregar()

# Os dispositivos dos cinco artigos centrais que não geram exigência, cada um com o motivo.
ABRE_A_LISTA = "só abre a lista dos itens que vêm depois, e cada item tem a sua exigência"
SEM_EXIGENCIA = {
    "6": {"XXIII": ABRE_A_LISTA},
    "18": {},
    "23": {"§ 3º": "faculdade: poderá usar outros sistemas de custos"},
    "25": {"§ 1º": "manda adotar minuta padronizada e não diz o que o edital contém",
           "§ 3º": "manda publicar os anexos na mesma data e não diz o que o edital contém",
           "§ 5º": "faculdade: o edital poderá prever",
           "§ 5º, I": "item da faculdade do § 5º",
           "§ 5º, II": "item da faculdade do § 5º",
           "§ 6º": "trata da tramitação do licenciamento ambiental",
           "§ 8º": ABRE_A_LISTA,
           "§ 9º": "faculdade: o edital poderá exigir",
           "§ 9º, I": "item da faculdade do § 9º",
           "§ 9º, II": "item da faculdade do § 9º"},
    "92": {"caput": ABRE_A_LISTA,
           "§ 1º, I": "exceção à cláusula de foro",
           "§ 1º, II": "exceção à cláusula de foro",
           "§ 1º, III": "exceção à cláusula de foro",
           "§ 4º": ABRE_A_LISTA,
           "§ 6º": "prazo preferencial, e não obrigatório",
           "§ 7º": "definição de adimplemento"},
}


def _artigo_citado(exigencia: dict) -> dict[str, str]:
    return ARTIGOS[tuple(exigencia[c] for c in ("norma", "numero", "ano", "artigo"))]


# ---------- o conteúdo da lista ----------

@pytest.mark.parametrize("exigencia", EXIGENCIAS, ids=lambda e: e["chave"])
def test_o_trecho_literal_existe_no_dispositivo_citado(exigencia):
    artigo = _artigo_citado(exigencia)
    assert exigencia["trecho"] in artigo[exigencia["dispositivo"]]
    assert "(VETADO)" not in exigencia["trecho"] and "Revogad" not in exigencia["trecho"]
    if exigencia["trecho_do_comando"] is not None:
        assert any(exigencia["trecho_do_comando"] in texto for texto in artigo.values())


@pytest.mark.parametrize("artigo", sorted(SEM_EXIGENCIA))
def test_cada_dispositivo_dos_artigos_centrais_tem_exigencia_ou_motivo(artigo):
    existentes = {d for d in ARTIGOS[("lei", 14133, 2021, artigo)] if artigo != "6" or d.split(", ")[0] == "XXIII"}
    citados = {e["dispositivo"] for e in EXIGENCIAS if (e["numero"], e["artigo"]) == (14133, artigo)}
    com_exigencia = citados.intersection(existentes)
    assert com_exigencia.isdisjoint(SEM_EXIGENCIA[artigo])
    assert com_exigencia.union(SEM_EXIGENCIA[artigo]) == existentes


def test_os_treze_incisos_do_estudo_tecnico_estao_na_lei_e_no_decreto_do_estudo():
    incisos = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII"]
    for numero, artigo, prefixo in ((14133, "18", "§ 1º, "), (832, "6", "")):
        citados = {e["dispositivo"] for e in EXIGENCIAS
                   if (e["documento"], e["numero"], e["artigo"]) == ("estudo_tecnico", numero, artigo)}
        assert {prefixo + inciso for inciso in incisos} <= citados


def test_so_o_art_18_usa_processo_no_lugar_do_documento():
    assert {e["documento"] for e in EXIGENCIAS} == set(lista.DOCUMENTOS)
    assert {(e["numero"], e["artigo"]) for e in EXIGENCIAS if e["documento"] == "processo"} == {(14133, "18")}


def _citados(documento: str, numero: int, artigo: str) -> set[str]:
    return {e["dispositivo"] for e in EXIGENCIAS if (e["documento"], e["numero"], e["artigo"]) == (documento, numero, artigo)}


def test_o_que_a_lei_exige_do_fornecedor_fica_no_edital():
    do_fornecedor = {(e["artigo"], e["dispositivo"]) for e in EXIGENCIAS
                     if e["documento"] == "edital" and e["numero"] == 14133 and "-fornecedor-" in e["chave"]}
    pedidos = {("63", "IV"), ("23", "§ 6º"), ("59", "§ 5º")} | {("68", inciso) for inciso in ("I", "II", "III", "IV", "V", "VI")}
    assert pedidos <= do_fornecedor


def test_o_aviso_de_dispensa_tem_os_sete_incisos_do_decreto_da_dispensa():
    assert {"I", "II", "III", "IV", "V", "VI", "VII"} <= _citados("aviso_de_dispensa", 875, "5")


def test_a_ata_da_sessao_tem_as_dez_alineas_do_decreto_do_pregao():
    assert {"VII, " + alinea for alinea in "abcdefghij"} <= _citados("ata_da_sessao", 973, "11")


def test_as_duas_atas_ficam_separadas():
    assert _citados("ata_de_registro_de_precos", 14133, "6") == {"XLVI"}
    assert _citados("ata_de_registro_de_precos", 846, "3") == {"II"}
    assert not _citados("ata_da_sessao", 14133, "6") and not _citados("ata_da_sessao", 846, "3")


def test_o_reajuste_usa_a_redacao_que_vale():
    trechos = [e["trecho"] for e in EXIGENCIAS if e["numero"] == 299]
    assert trechos and all("IGP-M" not in trecho for trecho in trechos)


# ---------- o arquivo ----------

def _linha(**mudancas) -> dict:
    return {**EXIGENCIAS[0], **mudancas}


@pytest.mark.parametrize("linhas", [
    pytest.param([], id="vazio"),
    pytest.param([_linha(), _linha()], id="chave repetida"),
    pytest.param([_linha(documento="parecer")], id="documento desconhecido"),
    pytest.param([_linha(trecho=" ")], id="trecho em branco"),
    pytest.param([_linha(numero="14133")], id="numero em texto"),
    pytest.param([_linha(quando_se_aplica="sempre", condicao="compras")], id="sempre com condicao"),
    pytest.param([_linha(quando_se_aplica="valor", condicao=None)], id="valor sem condicao"),
    pytest.param([{"chave": "x"}], id="campos faltando"),
])
def test_o_arquivo_com_linha_fora_da_regra_e_recusado(tmp_path, linhas):
    arquivo = tmp_path / "lista.jsonl"
    arquivo.write_text("\n".join(json.dumps(linha, ensure_ascii=False) for linha in linhas), encoding="utf-8")
    with pytest.raises(lista.ListaInvalida):
        lista.carregar(arquivo)


# ---------- a carga ----------

@pytest.fixture
def con(banco_url):
    conexao = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield conexao
    conexao.close()


def _foto(con) -> list[dict]:
    return [dict(linha) for linha in con.execute("SELECT * FROM exigencia_do_documento_da_compra").fetchall()]


def test_a_segunda_carga_nao_duplica_nem_muda_linha(con):
    total = len(EXIGENCIAS)
    assert lista.gravar(con, EXIGENCIAS) == {"exigencias": total, "novas": total, "mudadas": 0, "retiradas": 0}
    antes = {linha["chave"]: linha for linha in _foto(con)}
    assert {chave: {campo: linha[campo] for campo in lista.CAMPOS} for chave, linha in antes.items()} \
        == {e["chave"]: {campo: e[campo] for campo in lista.CAMPOS} for e in EXIGENCIAS}
    assert lista.gravar(con, EXIGENCIAS) == {"exigencias": total, "novas": 0, "mudadas": 0, "retiradas": 0}
    assert {linha["chave"]: linha for linha in _foto(con)} == antes


def test_a_exigencia_que_muda_e_atualizada_e_a_que_sai_fica_marcada_sem_ser_apagada(con):
    primeira, segunda, terceira = EXIGENCIAS[:3]
    lista.gravar(con, [primeira, segunda, terceira])
    mudada = {**segunda, "exigencia": "Outra frase."}
    assert lista.gravar(con, [primeira, mudada]) == {"exigencias": 2, "novas": 0, "mudadas": 1, "retiradas": 1}
    linhas = {linha["chave"]: linha for linha in _foto(con)}
    assert len(linhas) == 3
    assert linhas[segunda["chave"]]["exigencia"] == "Outra frase."
    assert linhas[terceira["chave"]]["retirada_em"] and linhas[primeira["chave"]]["retirada_em"] is None
    assert lista.gravar(con, [primeira, mudada])["retiradas"] == 0
    assert lista.gravar(con, [primeira, mudada, terceira])["mudadas"] == 1
    assert {linha["chave"]: linha["retirada_em"] for linha in _foto(con)}[terceira["chave"]] is None


# ---------- a numeração reservada ----------

@pytest.mark.skipif(not migracoes_reservadas.faltam(), reason="os pacotes com os números reservados já entraram")
def test_o_codigo_de_producao_recusa_a_0018_enquanto_faltar_numero_reservado():
    with pytest.raises(db.MigracaoInvalida):
        db.listar_migracoes.__wrapped__(compras_banco.PASTA)
