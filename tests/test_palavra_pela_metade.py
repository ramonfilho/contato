"""A palavra digitada pela metade é completada por regra, sem a IA (contato/palavra_pela_metade.py, 28/12/2026).

Letra por letra, de "pos" a "postal", dez vezes cada uma, pela operação da busca do alto e pela das compras parecidas, com o usuário do ar no banco (tests/usuario_do_ar.py).
A IA daqui diz uma coisa por vez sobre a palavra pela metade, como a de verdade fazia com "post", e nada fica guardado entre uma vez e outra.
"""
from __future__ import annotations

import re

import pytest

from contato import palavra_pela_metade, parecidas_na_busca, tela_do_piloto as tela
from contato.lambdas import compras_banco
from tests.test_base_de_leitura import MUNICIPIO, _compra_com_partes, _parte
from tests.test_compras_para_escolher import TR, _compra, con, usuarios  # noqa: F401
from tests.test_parecidas_na_busca import CASCATA, Bancada

POSTES = ("Modificação em rede trifásica de distribuição com troca de postes", "Aquisição de postes de concreto para iluminação", "Locação de poste para a iluminação do parque")
CORREIOS = ("Contratação da Empresa Brasileira de Correios e Telégrafos para serviços postais", "Serviço postal de entrega de correspondência")
OUTRAS = ("Locação de imóvel para posto de saúde", "Aquisição de herbicida pós-emergente", "Aquisição de leite em pó")
INTEIRAS = ("poste", "postal")


class IAQueMuda(Bancada):
    """Da palavra inteira a IA sabe o que é. Da palavra pela metade ela diz uma coisa por vez. Nenhuma resposta fica guardada."""

    def __init__(self, con, monkeypatch, usuario_id):  # noqa: F811
        super().__init__(con, monkeypatch, usuario_id)
        self.fonte.guardar_respostas = lambda *_a, **_k: None
        monkeypatch.setattr(tela, "dizer_as_relacoes", lambda _objeto, compras, **_: {"relacao": {c["chave"]: "igual" for c in compras}, "custo_usd": 0.0, "ms": 1})

    def _nomes(self, objeto, _chave):
        self.perguntas.append("nomes")
        return {"nomes": [objeto if objeto in INTEIRAS else self.sorte.choice(("poste", "correios", "posto de saúde"))], "comum": None, "custo_usd": 0.0}

    def _escolhe(self, objeto, candidatas, perguntas=None):
        self.perguntas.append("escolha")
        return {"escolha": (candidatas[0] if objeto in INTEIRAS else self.sorte.choice(candidatas))["chave_compra"]}

    def parecidas(self, texto, parte="contagem"):
        resposta = parecidas_na_busca.atender(tela, {"texto": texto, "parte": parte, "pedaco": "1"}, self.fonte, self.usuario_id, lambda: CASCATA, "")
        assert resposta["statusCode"] == 200
        return resposta["body"]


@pytest.fixture
def titulos(con):  # noqa: F811
    """{chave da compra: título}. O nobreak tem "POST" só no texto do documento, e era ele que a busca do alto trazia."""
    chaves = {_compra(con, n, titulo): titulo for n, titulo in enumerate((*CORREIOS, *OUTRAS, *POSTES), 11)}
    chaves[_compra_com_partes(con, MUNICIPIO, 40, "Aquisição de nobreak", _parte(TR, 1, ["O equipamento mostra o resultado do POST ao ligar", "fim"]))] = "Aquisição de nobreak"
    return chaves


def _no_alto(con, usuario_id, texto):  # noqa: F811
    """Os títulos das compras que a busca do alto mostra, na ordem, e depois os dos documentos."""
    grupos = {g["tipo"]: [i["titulo"] for i in g["itens"]] for g in compras_banco.executar(con, "busca.buscar", {"usuario_id": usuario_id, "q": texto})["grupos"]}
    return grupos["compra"], grupos["documento"]


@pytest.mark.parametrize(("digitado", "primeiras", "nunca"), [("pos", POSTES, ()), ("post", POSTES, ()), ("poste", POSTES, CORREIOS), ("posta", CORREIOS, POSTES), ("postal", CORREIOS, POSTES)])
def test_letra_por_letra_as_dez_vezes_dao_a_mesma_lista_e_a_certa_vem_primeiro(con, usuarios, titulos, monkeypatch, usuario_do_ar, digitado, primeiras, nunca):  # noqa: F811
    ia, antes = IAQueMuda(con, monkeypatch, usuarios["central"]), usuario_do_ar.chamadas.get("busca.buscar", 0)
    vezes = []
    for _ in range(10):
        no_alto, nos_documentos = _no_alto(con, usuarios["central"], digitado)
        vezes.append((no_alto, nos_documentos, [titulos[c] for c in re.findall(r'data-chave="([^"]+)"', ia.parecidas(digitado))]))
    assert all(vez == vezes[0] for vez in vezes), f"{digitado}: {len({str(v) for v in vezes})} listas diferentes em dez vezes"
    no_alto, nos_documentos, parecidas = vezes[0]
    assert set(no_alto[:len(primeiras)]) == set(primeiras) and set(parecidas) == set(primeiras)
    assert not set(nunca).intersection(no_alto, parecidas) and "Aquisição de nobreak" not in nos_documentos
    assert digitado in INTEIRAS or ia.perguntas == [], "a palavra pela metade não é pergunta para a IA"
    assert usuario_do_ar.chamadas["busca.buscar"] == antes + 10


# 28/12/2026: "hospital" era dado como metade de "hospitalares", e a busca não achava mais os hospitais. Em cada linha, a palavra inteira, a outra forma dela, que é a única nos
# títulos, e uma palavra maior que começa com ela. As onze primeiras só existem no plural nos títulos de verdade de Contagem.
INTEIRAS_EM_OUTRA_FORMA = (
    ("refeição", "refeições", None), ("galão", "galões", None), ("leilão", "leilões", None), ("competição", "competições", None), ("mensagem", "mensagens", None),
    ("reciclável", "recicláveis", None), ("removível", "removíveis", None), ("cadeira", "cadeiras", "cadeirante"), ("armário", "armários", None), ("lixeira", "lixeiras", None),
    ("colete", "coletes", None), ("hospital", "hospitais", "hospitalares"), ("sinal", "sinais", "sinalização"), ("carnaval", "carnavais", "carnavalesca"), ("cortes", "corte", "cortesia"))


@pytest.mark.parametrize(("digitada", "no_titulo", "maior"), INTEIRAS_EM_OUTRA_FORMA)
def test_a_palavra_inteira_que_os_titulos_so_tem_em_outra_forma_nao_e_metade(con, usuarios, usuario_do_ar, digitada, no_titulo, maior):  # noqa: F811
    _compra(con, 11, f"Aquisição de {no_titulo} para a rede")
    if maior:
        _compra(con, 12, f"Aquisição de material {maior}")
    assert palavra_pela_metade.ler(con, digitada) is None
    assert _no_alto(con, usuarios["central"], digitada)[0] == [f"Aquisição de {no_titulo} para a rede"]


@pytest.mark.parametrize(("digitado", "outra", "completa"), [("lim", "Contratação do escritório Lins", "limpeza"), ("cadas", "Um cartão para cada servidor", "cadastro"),
                                                             ("ultras", "Aquisição de filtro ultra", "ultrassom")])
def test_a_outra_forma_que_e_outra_palavra_nao_desliga_a_metade(con, usuarios, usuario_do_ar, digitado, outra, completa):  # noqa: F811
    _compra(con, 11, outra)
    _compra(con, 12, f"Aquisição de {completa}")
    assert _no_alto(con, usuarios["central"], digitado)[0] == [f"Aquisição de {completa}"]


@pytest.mark.parametrize(("digitada", "titulo", "nos_textos", "achados"), [
    ("van", "Locação de vans com motorista", ["Uma van leva os alunos"] * 3 + ["O transporte é feito em vans"], 3),            # inteira nos documentos
    ("post", "Aquisição de postes de concreto", ["O nobreak mostra o POST ao ligar"] + ["Troca de poste da praça"] * 2, 2)])    # menos comum que a que a completa
def test_a_palavra_que_mais_documentos_tem_inteira_conta_como_inteira_neles(con, usuarios, usuario_do_ar, digitada, titulo, nos_textos, achados):  # noqa: F811
    """Em Contagem, "van" está em 80 documentos e "vans" em 13, e a busca do alto trazia só os 13. As compras são as mesmas: a do título vem primeiro."""
    _compra(con, 11, titulo)
    for n, texto in enumerate(nos_textos):
        _compra_com_partes(con, MUNICIPIO, 40 + n, f"Compra número {n}", _parte(TR, 1, [texto, "fim"]))
    no_alto, documentos = _no_alto(con, usuarios["central"], digitada)
    assert no_alto == [titulo] and len(documentos) == achados      # um documento a mais ou a menos é o da outra palavra
