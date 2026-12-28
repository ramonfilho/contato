"""Os caminhos até a norma sem depender de fato (contato/leis_procura.py, migração 0071), e os dois defeitos da leitura e da resposta guardada (28/12/2026). A IA é de mentira."""
import json

import pytest

from contato import db, leis_leitura, leis_obrigacoes, leis_procura
from contato.lambdas import compras_banco
from tests.test_catalogo_das_normas import _usuario
from tests.test_leis_obrigacoes import TEXTO, UMA, _guarda_a_lei, _le, _pedir

MUDOU = [TEXTO[0], "§ 1º A embalagem do raticida tem no máximo 300 gramas.", TEXTO[2]]
VENENO = {"limpeza_ou_veneno": "sim"}
FICHA = {"objeto": "raticida em bloco", "jeito": "só entrega", "uso": "zoonoses", "itens": "raticida", "fatos": {}, "procurar": ["raticida com desnaturante na formulação", "autorização do exército"]}


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


# ---------- os dois defeitos ----------

def test_a_releitura_recusada_mantem_a_leitura_anterior_e_o_artigo_volta_para_a_fila(con):
    _guarda_a_lei(con)
    _le(con, UMA)
    _guarda_a_lei(con, MUDOU, "2026-12-28")
    _le(con, {**UMA, "trecho": "O raticida nunca contém substância alguma"})
    candidatas = _pedir(con)("leis.candidatas", {"usuario_id": _usuario(con), "fatos": VENENO})
    assert [x["obriga"] for x in candidatas] == [UMA["obriga"]]                  # a lei nunca passa a não pedir nada porque a leitura falhou
    assert [x["artigo"] for x in _pedir(con)("leis.para_ler", {})] == ["1"]


def test_a_recusa_fica_registrada_e_a_leitura_boa_que_vem_depois_a_troca(con):
    _guarda_a_lei(con)
    _le(con, UMA)
    _guarda_a_lei(con, MUDOU, "2026-12-28")
    ruim = _le(con, {**UMA, "trecho": "O raticida nunca contém substância alguma"})
    assert ruim["sem_leitura_nova"] == ["1"] and ruim["recusadas"][0]["motivo"] == "o trecho não está no artigo"
    assert con.execute("SELECT sum(recusadas) AS n FROM leitura_do_artigo").fetchone()["n"] == 1
    nova = {**UMA, "trecho": "tem no máximo 300 gramas", "obriga": "A embalagem tem no máximo 300 gramas."}
    _le(con, nova)
    candidatas = _pedir(con)("leis.candidatas", {"usuario_id": _usuario(con), "fatos": VENENO})
    assert [(x["obriga"], x["leitura_anterior"]) for x in candidatas] == [(nova["obriga"], False)]
    assert _pedir(con)("leis.para_ler", {}) == []


def test_um_usuario_nao_sobrescreve_a_resposta_que_vale_para_todos_os_orgaos(con):
    quem, chave = _usuario(con), "a" * 64
    for escolha in ([[1, "vale", "a primeira", 9]], [[1, "depende", "a do outro", 1]]):
        _pedir(con)("leis.guardar", {"usuario_id": quem, "chave": chave, "resposta": {"assunto": "obrigacoes_da_compra", "escolha": escolha}})
    assert _pedir(con)("leis.guardadas", {"usuario_id": quem, "chaves": [chave]})[chave]["escolha"][0][2] == "a primeira"


def test_quem_cuida_do_sistema_troca_a_comum_e_a_correcao_do_orgao_vale_so_para_ele(con):
    def resposta(motivo):
        return {"assunto": "obrigacoes_da_compra", "escolha": [[1, "vale", motivo, 9]]}

    def lida(orgao):
        return leis_obrigacoes.ler_guardadas(con, ["b" * 64], orgao)["b" * 64]["escolha"][0][2]
    leis_obrigacoes.guardar_resposta(con, "b" * 64, resposta("comum"))
    leis_obrigacoes.guardar_resposta(con, "b" * 64, resposta("do órgão 7"), orgao=7)
    assert (lida(7), lida(8), lida(None)) == ("do órgão 7", "comum", "comum")
    _pedir(con)("leis.trocar_guardada", {"chave": "b" * 64, "resposta": resposta("trocada")})
    assert (lida(7), lida(8)) == ("do órgão 7", "trocada")


# ---------- a procura direta ----------

def test_a_procura_acha_por_palavra_e_por_sentido_a_norma_que_nenhum_fato_abriu(con):
    _guarda_a_lei(con)
    _le(con, {**UMA, "sentido": "f" * 192})
    quem = _usuario(con)
    for frase in ({"texto": "raticida com desnaturante", "sinais": ""}, {"texto": "veneno de camundongo", "sinais": "1" * 768}):
        r = _pedir(con)("leis.procuradas", {"usuario_id": quem, "fatos": {}, "frases": [frase]})
        assert [(x["obriga"], x["caminhos"]) for x in r["obrigacoes"]] == [(UMA["obriga"], ["procura"])]
    assert _pedir(con)("leis.procuradas", {"usuario_id": quem, "fatos": {}, "frases": [{"texto": "congresso de direito", "sinais": ""}]})["obrigacoes"] == []
    juntos = _pedir(con)("leis.procuradas", {"usuario_id": quem, "fatos": VENENO, "frases": [{"texto": "raticida", "sinais": ""}],
                                             "citadas": [{"norma": "resolucao 682/2022", "artigos": ["1"]}, {"norma": "lei 10711/2003", "artigos": []}]})
    assert [x["caminhos"] for x in juntos["obrigacoes"]] == [["procura", "fatos", "editais"]] and juntos["fora"] == ["lei 10711/2003"]


def test_a_frase_fora_do_formato_e_recusada(con):
    with pytest.raises(leis_obrigacoes.PedidoInvalido):
        leis_procura.postos(con, [{"texto": "x", "sinais": "101"}])


def test_as_normas_e_os_registros_que_o_edital_cita():
    texto = ("Conforme a Lei  Federal nº\n 10.711, de 05 de agosto de 2003, e a NR-06. Atender ao art. 69 da Lei nº 5.194/1966 e à RDC nº 216/2004 da Anvisa.\n"
             "O Decreto Municipal nº 123/2020 e a Portaria 99 não contam. Inscrição da empresa no RENASEM. REGISTRO DA EMPRESA vencedora, a empresa.")
    n = leis_procura.normas_citadas(texto)
    assert set(n) == {"lei 10711/2003", "nr 6", "lei 5194/1966", "resolucao 216/2004"} and n["lei 5194/1966"]["artigos"] == ["69"] and n["lei 10711/2003"]["nome"] == "Lei 10.711/2003"
    assert set(leis_procura.registros_pedidos(texto)) == {"registro RENASEM"}


def test_a_norma_que_quase_todo_edital_cita_sai_e_a_de_mais_orgaos_vem_primeiro():
    editais = [{"orgao": "A", "texto": "Lei 14.133/2021. Lei 10.711/2003. NR-6."}, {"orgao": "B", "texto": "Lei 14.133/2021. Lei 10.711/2003."}]
    r = leis_procura.juntar_citadas(editais, {"lei 14133/2021": 0.97, "nr 6": 0.05})
    assert [(x["norma"], x["orgaos"]) for x in r] == [("lei 10711/2003", ["A", "B"]), ("nr 6", ["A"])]


# ---------- a compra inteira ----------

def test_a_compra_junta_os_caminhos_guarda_cada_grupo_e_diz_o_que_faltou(con):
    _guarda_a_lei(con)
    _le(con, UMA, {**UMA, "trecho": "A embalagem do raticida tem no máximo 200 gramas", "obriga": "A embalagem do raticida tem no máximo 200 gramas."})
    perguntas = []

    def ia(instrucao, texto, modelo):
        perguntas.append(instrucao[:40])
        if instrucao == leis_obrigacoes.INSTRUCAO_DA_ESCOLHA:
            assert "esperada: raticida com desnaturante" in texto
            linhas = [x for x in texto.splitlines() if x[:1].isdigit()]
            return json.dumps([[int(x.split(".")[0]), "vale" if "deve ter" in x else "confira", 9 if "deve ter" in x else 4, "conferir o peso"] for x in linhas])
        return '[[1, "muda com inscrição"]]' if instrucao == leis_obrigacoes.INSTRUCAO_DAS_DE_FORA else json.dumps(FICHA)
    editais = [{"orgao": f"Prefeitura {n}", "texto": "Inscrição do produtor no RENASEM."} for n in "AB"]

    def compra(**mais):
        return leis_obrigacoes.obrigacoes_da_compra(_pedir(con), ia, quem, secretaria="Saúde", objeto="Raticida", itens="300 kg de raticida", editais=editais, **mais)
    quem = _usuario(con)
    r = compra()
    assert [x["obriga"] for x in r["obrigacoes"]] == [UMA["obriga"]] and [x["motivo"] for x in r["confira"]] == ["conferir o peso"]
    assert r["fora_da_base"][0]["orgaos"] == ["Prefeitura A", "Prefeitura B"] and "RENASEM" in r["fora_da_base"][0]["nome"]
    assert r["sem_resposta"] == ["autorização do exército"] and "achei só 1 obrigação" in r["aviso"] and "2 editais" in r["aviso"]
    antes = len(perguntas)
    assert compra()["da_guarda"] == {"fatos": True, "escolha": True} and len(perguntas) == antes          # a mesma compra não paga de novo


def test_sem_o_modelo_do_sentido_a_procura_segue_por_palavra(con):
    from contato import vetor_de_sentido
    _guarda_a_lei(con)
    _le(con, UMA)

    def caiu(textos):
        raise vetor_de_sentido.VetorInvalido("fora do ar")
    r = leis_obrigacoes.obrigacoes_da_compra(_pedir(con), lambda i, t, m: json.dumps(FICHA) if "fatos" in i[:80] else '[[1, "vale", 8, "é raticida"]]', _usuario(con),
                                             secretaria="Saúde", objeto="Raticida", vetores=caiu)
    assert [x["caminhos"] for x in r["obrigacoes"]] == [["procura"]]


def test_o_filtro_usa_menos_esforco_do_que_a_escolha():
    assert leis_obrigacoes.ESFORCO[leis_obrigacoes.MODELO_DO_FILTRO] == "low" and leis_leitura.pela_assinatura.__defaults__[0] == "medium"


def test_o_grupo_que_vem_fora_do_formato_e_perguntado_de_novo_e_nunca_some_calado():
    uma = {**UMA, "id": 7, "nome": "RDC 682/2022", "impressao": "x"}
    respostas = iter(['{"erro": 1}', '[[1, "vale", 8, "é raticida"]]'])
    assert leis_obrigacoes.escolher(FICHA, [uma], lambda i, t, m: next(respostas)) == [[7, "vale", "é raticida", 8]]
    with pytest.raises(leis_obrigacoes.PedidoInvalido):
        leis_obrigacoes.escolher(FICHA, [uma], lambda i, t, m: '{"erro": 1}')
