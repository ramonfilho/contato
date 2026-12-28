"""A palavra digitada pela metade é completada por regra, sem a IA (contato/palavra_pela_metade.py, 28/12/2026).

Letra por letra, de "pos" a "postal", dez vezes cada uma, pela operação da busca do alto e pela das compras parecidas, com o usuário do ar no banco (tests/usuario_do_ar.py).
A IA daqui diz uma coisa por vez sobre a palavra pela metade, como a de verdade fazia com "post", e nada fica guardado entre uma vez e outra.
"""
from __future__ import annotations

import re

import pytest

from contato import parecidas_na_busca, tela_do_piloto as tela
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
        monkeypatch.setattr(tela, "dizer_as_relacoes", lambda _objeto, compras: {"relacao": {c["chave"]: "igual" for c in compras}, "custo_usd": 0.0, "ms": 1})

    def _nomes(self, objeto, _chave):
        self.perguntas.append("nomes")
        return {"nomes": [objeto if objeto in INTEIRAS else self.sorte.choice(("poste", "correios", "posto de saúde"))], "comum": None, "custo_usd": 0.0}

    def _escolhe(self, objeto, candidatas):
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
