"""A regra da palavra inteira, que as duas buscas do sistema de compras usam (contato/palavra_inteira.py, 27/12/2026)."""
import pytest

from contato.palavra_inteira import _as_mesmas, _Indice, codigo, em_ordem, formas_escritas, mesma, parecida, quantas_inteiras, que_contam, sem_acento

# os oito que o Ramon escreveu e os dez do Catálogo Federal em que a conta antiga, dos pedaços de três letras, dava 0,6 ou mais
PARES = [("poste", "postal"), ("bota", "botão"), ("carta", "cartão"), ("cabo", "cabelo"), ("pena", "penal"), ("luva", "luminária"),
         ("cabo", "cabeça"), ("capa", "capacete"), ("porta", "portal"), ("papel", "papelão"), ("rolo", "rolamento"), ("caixa", "caixilho"), ("ponte", "ponteira"),
         ("leite", "leitora"), ("guia", "guindaste"), ("colete", "coletor")]
PLURAIS = {"postal": "postais", "botão": "botões", "cartão": "cartões", "penal": "penais", "portal": "portais", "papel": "papéis", "papelão": "papelões", "coletor": "coletores"}


def _plural(palavra):
    return PLURAIS.get(palavra, palavra + "s")


@pytest.mark.parametrize("uma, outra", PARES + [(b, a) for a, b in PARES])
def test_a_palavra_que_engana_nao_aparece_nos_dois_sentidos(uma, outra):
    linhas = [f"Aquisição de {_plural(outra)}", f"SERVIÇO DE {outra.upper()} E OUTROS", f"Aquisição de {_plural(uma)}", f"Compra de {uma} para a escola"]
    assert mesma(uma, outra) == 0
    assert em_ordem(uma, linhas) == linhas[2:]
    assert em_ordem(_plural(uma), linhas) == linhas[2:]


@pytest.mark.parametrize("uma, outra", [("maca", "maçã"), ("coco", "cocô")])
def test_quando_so_o_acento_muda_a_digitada_vem_na_frente(uma, outra):
    linhas = [f"Compra de {outra}s", f"Compra de {uma}s"]
    assert em_ordem(uma, linhas) == [linhas[1], linhas[0]] and em_ordem(outra, linhas) == linhas


@pytest.mark.parametrize("singular, plural", [("poste", "postes"), ("pão", "pães"), ("fuzil", "fuzis"), ("gás", "gases"), ("luz", "luzes"), ("lençol", "lençóis"), ("fusível", "fusíveis"),
                                             ("mês", "meses"), ("extintor", "extintores"), ("item", "itens"), ("base", "bases"), ("anel", "anéis"), ("cartao", "cartões")])
def test_o_plural_e_a_mesma_palavra(singular, plural):
    assert mesma(singular, plural) and mesma(plural, singular)


@pytest.mark.parametrize("errado, certo", [("posti", "Poste de concreto"), ("concretto", "Poste de concreto"), ("seringa descartavel", "Seringas descartáveis de 5 ml"),
                                          ("seringga", "Seringa"), ("cadera", "Cadeiras giratórias"), ("posti de concretto", "POSTES DE CONCRETO")])
def test_o_erro_de_digitacao_continua_achando(errado, certo):
    assert em_ordem(errado, ["Serviço postal", certo, "Luminária"]) == [certo]


def test_a_parecida_nao_aparece_quando_outro_lugar_da_pagina_tem_a_inteira():
    assert em_ordem("posti", ["Poste"]) == ["Poste"] and em_ordem("posti", ["Poste"], achadas=["posti"]) == []
    assert not parecida("poste", "postal")


def test_quem_tem_todas_as_palavras_vem_antes_e_so_a_palavra_comum_nao_basta():
    comuns = [f"Concreto usinado, trecho {n}" for n in range(8)]
    linhas = [*comuns, "Poste metálico", "Concreto em volta do poste", "Postes de concreto armado"]
    assert que_contam("poste DE concreto") == ["poste", "concreto"]
    assert em_ordem("poste DE concreto", linhas) == ["Postes de concreto armado", "Concreto em volta do poste", "Poste metálico"]
    assert em_ordem("poste de concreto", comuns) == comuns, "sem nada melhor, a página mostra o que há"


def test_a_linha_que_veio_pelo_sentido_fica_no_fim():
    linhas = [{"nome": "Aparelho de refrigeração", "sentido": True}, {"nome": "Condicionador de cabelo", "sentido": False}, {"nome": "Ar condicionado", "sentido": False}]
    achadas = em_ordem("ar condicionado", linhas, lambda l: l["nome"], fica=lambda l: l["sentido"])
    assert [l["nome"] for l in achadas] == ["Ar condicionado", "Aparelho de refrigeração"]


def test_texto_sem_palavra_nao_muda_nada():
    assert em_ordem("...", ["a", "b"]) == ["a", "b"] and em_ordem("poste", []) == [] and em_ordem("poste", [None, "poste"], lambda t: t) == ["poste"]


def test_as_formas_escritas_sao_as_que_a_regra_aceita_e_nunca_a_de_outra_palavra():
    assert formas_escritas("poste") == ("poste", "postes") and formas_escritas("Postes")[0] == "postes" and "poste" in formas_escritas("Postes")
    for uma, outra in (("cartão", "cartoes"), ("papéis", "papel"), ("extintores", "extintor"), ("animal", "animais"), ("homem", "homens"), ("mês", "meses"), ("rapaz", "rapazes"), ("azul", "azuis")):
        assert outra in formas_escritas(uma), uma
    for p in ("poste", "posto", "postal", "cartão", "papel", "maca", "mês", "pena", "a4"):
        assert all(mesma(sem_acento(p), f) for f in formas_escritas(p))
    assert set(formas_escritas("poste")).isdisjoint({"posto", "postos", "postal", "posterior"})


@pytest.mark.parametrize("digitado, tem, nao_tem", [("TESTE-PLANO-227eb9cf5a61", "Prova TESTE-PLANO-227eb9cf5a61", "Compra de teste"), ("ped-2026-3d8ee7", "poste | ped-2026-3d8ee7 |", "poste | ped-2026-3d8ee7b |"),
                                                    ("IN-65/2021", "conforme a in 65/2021", "in 5/2021"), ("PCA-TESTE/2026.", "pca-teste/2026", "pca 2026")])
def test_o_codigo_inteiro_so_acha_o_proprio_codigo(digitado, tem, nao_tem):
    acha = codigo(digitado)
    assert acha is not None and acha.search(sem_acento(tem)) and not acha.search(sem_acento(nao_tem))


@pytest.mark.parametrize("digitado", ["covid-19", "ca-50", "cap-50/70", "ar-condicionado", "poste de concreto", "42/2026", "18715508000131-1-000210/2026", "PED-2026-3D8EE7 poste", "...", ""])
def test_palavra_e_numero_nao_sao_codigo(digitado):
    assert codigo(digitado) is None


def test_a_conta_de_muitas_palavras_diz_o_mesmo_que_a_regra_par_a_par():
    vocabulario = ["poste", "postes", "Posto".lower(), "maca", "maçã", "macas", "maçãs", "pão", "pães", "pao", "paes", "base", "bases", "gás", "gas", "gases", "mês", "mes", "meses", "a4", "10", "cartão",
                   "cartoes", "cartões", "fuzil", "fuzis", "papel", "papéis", "papeis", "lençol", "lencois", "anel", "anéis", "luz", "luzes", "item", "itens", "s", "as"]
    for p, iguais in zip(vocabulario, _as_mesmas(vocabulario, _Indice([vocabulario]))):
        assert iguais == {v: m for v in vocabulario if (m := mesma(p, v))}, p
    assert quantas_inteiras(["poste", "concreto", "maca"], ["Postes de concreto", "Maçãs e postes", "Posto", None]) == [2, 2, 0, 0]
