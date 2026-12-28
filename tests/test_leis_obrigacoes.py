"""As obrigações que a lei cria em uma compra, pelos fatos dela (Decisão 335, migração 0070, contato/leis_obrigacoes.py e contato/leis_leitura.py).
As operações passam pela função do banco, que nos testes entra com o usuário do ar (tests/usuario_do_ar.py). A IA é de mentira."""
import json

import pytest

from contato import acesso_do_piloto, db, leis_corte, leis_fontes, leis_leitura, leis_obrigacoes
from contato.lambdas import EventoInvalido, compras_banco
from contato.leis_conferencia import para_o_banco
from contato.leis_fontes import LeiLida, Norma
from tests.test_catalogo_das_normas import _usuario

RDC = Norma("resolucao_anvisa", 682, 2022, portal="anvisa")
TEXTO = ["Art. 1º O raticida contém substância desnaturante na formulação.", "§ 1º A embalagem do raticida tem no máximo 200 gramas.", "Art. 2º Esta resolução trata dos desinfestantes."]
UMA = {"artigo": "1", "trecho": "O raticida contém substância desnaturante", "obriga": "O raticida deve ter desnaturante.", "quem": "produto", "quando": "Compra de raticida.",
       "quando_nao": "Compra de inseticida.", "fatos": ["limpeza_ou_veneno"], "frase": "O raticida terá desnaturante (RDC 682/2022, art. 1º)."}


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


def _pedir(con):
    return lambda op, dados: compras_banco.executar(con, op, dados)


def _guarda_a_lei(con, linhas=TEXTO, dia="2026-12-27"):
    lida = LeiLida(RDC, "Trata do teste.", "Anvisa", "https://anvisalegis.datalegis.net/682", True, leis_corte.cortar_lei(linhas))
    return _pedir(con)("leis.gravar", para_o_banco(lida, dia))


def _le(con, *obrigacoes):
    return leis_leitura.ler(_pedir(con), lambda instrucao, texto, modelo: json.dumps(list(obrigacoes)), juntas=1)


def test_a_leitura_recusa_o_trecho_que_nao_esta_na_lei_e_marca_o_artigo_que_nao_obriga_nada(con):
    _guarda_a_lei(con)
    inventada = {**UMA, "trecho": "O raticida contém substância corante"}
    r = _le(con, UMA, inventada, {**UMA, "fatos": ["fato_inventado"]}, {**UMA, "artigo": "9"})
    assert (r["lidos"], r["obrigacoes"]) == (2, 1)
    assert [x["motivo"] for x in r["recusadas"]] == ["o trecho não está no artigo", "fato ou responsável fora da lista"]
    assert _pedir(con)("leis.para_ler", {}) == []                    # o art. 2º foi lido, com zero obrigação


def test_o_artigo_que_muda_derruba_a_obrigacao_e_volta_para_a_fila_de_leitura(con):
    quem = _usuario(con)
    _guarda_a_lei(con)
    _le(con, UMA)
    abre = lambda: _pedir(con)("leis.candidatas", {"usuario_id": quem, "fatos": {"limpeza_ou_veneno": "sim"}})
    assert [(x["artigo"], x["dispositivos"]) for x in abre()] == [("1", ["caput"])]
    _guarda_a_lei(con, [TEXTO[0], TEXTO[1].replace("200", "100"), TEXTO[2]], "2027-01-03")
    assert abre() == []                                              # mudou o parágrafo do mesmo artigo
    assert [x["artigo"] for x in _pedir(con)("leis.para_ler", {})] == ["1"]
    _le(con, UMA)
    assert len(abre()) == 1 and con.execute("SELECT count(*) AS n FROM obrigacao_da_lei").fetchone()["n"] == 2


def test_a_compra_com_os_mesmos_fatos_nao_paga_de_novo_e_o_fato_com_nao_fecha_a_obrigacao(con):
    quem = _usuario(con)
    _guarda_a_lei(con)
    _le(con, UMA, {**UMA, "obriga": "O serviço de saúde treina quem usa.", "fatos": ["limpeza_ou_veneno", "atende_paciente"]})
    pedidos = []

    def ia(instrucao, texto, modelo):
        pedidos.append(instrucao)
        if instrucao == leis_obrigacoes.instrucao_dos_fatos():
            return json.dumps({"objeto": "Raticida em bloco", "jeito": "só entrega", "uso": "escolas", "fatos": {"limpeza_ou_veneno": "sim", "fato_inventado": "sim"}})
        assert "Prédio da Rua Azul" not in texto                     # a escolha não vê o texto do pedido
        return "```json\n" + json.dumps([[1, "vale", 9, "é raticida"], [7, "vale", 9, "número que não existe"]]) + "\n```"
    pede = lambda objeto: leis_obrigacoes.obrigacoes_da_compra(_pedir(con), ia, quem, secretaria="Saúde", objeto=objeto, itens="300 kg")
    r = pede("Raticida para o Prédio da Rua Azul")
    assert [(x["nome"], x["artigo"], x["trecho"], x["certeza"]) for x in r["obrigacoes"]] == [("RDC 682/2022", "1", UMA["trecho"], "vale")]
    assert r["abertas"] == 1 and len(pedidos) == 2                   # a que precisa de atende_paciente ficou de fora sem IA
    assert pede("Raticida para o Prédio da Rua Azul")["da_guarda"] == {"fatos": True, "escolha": True} and len(pedidos) == 2
    assert pede("Veneno de rato para escolas")["da_guarda"] == {"fatos": False, "escolha": True} and len(pedidos) == 3


def test_o_fato_em_duvida_nunca_sai_como_certo_e_o_servidor_pode_responder(con):
    quem = _usuario(con)
    _guarda_a_lei(con)
    _le(con, UMA)

    def ia(instrucao, texto, modelo):
        return json.dumps({"objeto": "kit", "jeito": "só entrega", "uso": "escolas", "fatos": {"limpeza_ou_veneno": "talvez"}} if instrucao == leis_obrigacoes.instrucao_dos_fatos()
                          else [[1, "vale", 9, "é raticida"]])
    pede = lambda **resto: leis_obrigacoes.obrigacoes_da_compra(_pedir(con), ia, quem, secretaria="Saúde", objeto="Kit", **resto)
    r = pede()
    assert r["obrigacoes"][0]["certeza"] == "depende" and "limpeza_ou_veneno" in r["duvidas"]
    assert pede(fatos_confirmados={"limpeza_ou_veneno": "sim"})["obrigacoes"][0]["certeza"] == "vale"
    assert pede(fatos_confirmados={"limpeza_ou_veneno": "nao"})["obrigacoes"] == []


def test_a_funcao_do_banco_recusa_quem_nao_tem_cadastro_e_a_resposta_fora_do_formato(con):
    with pytest.raises(acesso_do_piloto.AcessoNegado):
        _pedir(con)("leis.candidatas", {"usuario_id": 999, "fatos": {}})
    with pytest.raises(EventoInvalido):
        _pedir(con)("respostas_guardadas.guardar", {"usuario_id": _usuario(con), "assunto": "outro", "respostas": {"a" * 64: {}}})


def test_os_fatos_sao_25_e_toda_norma_deles_esta_na_lista_das_normas():
    from contato.leis_conferencia import normas_da_lista
    assert len(leis_obrigacoes.fatos()) == 25
    assert set(leis_obrigacoes.abertos()) <= {n.chave for n in normas_da_lista()}


def test_o_corte_abre_a_faixa_de_artigos_revogados_e_o_regulamento_do_anexo():
    d = leis_corte.cortar_lei(["Art. 1º Fica aprovado o regulamento.", "Art. 2º Entra em vigor hoje.", "ANEXO I", "Art. 1º O registro é obrigatório.", "Arts. 2º a 4º (Revogados pelo Decreto 9)",
                               "Art. 5º A guia acompanha a carga."])
    assert [x.artigo for x in d if x.em_vigor] == ["1", "2", "Anexo I, art. 1", "Anexo I, art. 5"]


def test_a_constituicao_sai_do_texto_em_portugues_e_sem_as_disposicoes_transitorias():
    paginas = {"en": "<p>Article 1. The Republic</p>", "pt": "<p>Art. 1º A República.</p><p>Art. 2º São Poderes.</p><p>ATO DAS DISPOSIÇÕES CONSTITUCIONAIS TRANSITÓRIAS</p><p>Art. 1º O Presidente.</p>"}
    leitor = leis_fontes.Leitor(abre=lambda e: (404, e, b"") if "robots" in e else (200, e, paginas[e[-2:]].encode()), dorme=lambda s: None)
    assert leis_fontes._em_portugues(["https://x.leg.br/en", "https://x.leg.br/pt"], leitor) == ["Art. 1º A República.", "Art. 2º São Poderes."]
