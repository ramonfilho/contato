"""A escolha do item do Catálogo pelo modelo no Novo pedido (contato/escolha_do_item.py), com o modelo e o banco de mentira."""
from __future__ import annotations

import time

import pytest

from contato import escolha_do_item as m
from contato import juiz_da_base_de_leitura as juiz

ITENS = [{"tipo": "material", "codigo": 10, "descricao": "FITA ADESIVA, LARGURA: 12 MM", "classe": "FITAS"},
         {"tipo": "material", "codigo": 11, "descricao": "FITA ADESIVA, LARGURA: 48 MM", "classe": "FITAS"},
         {"tipo": "servico", "codigo": 20, "descricao": "REPARO DE PNEU / CAMARA DE AR", "classe": "OFICINA"}]


def _dado(texto: str, entrada: int = 1000, saida: int = 100) -> dict:
    return {"stop_reason": "end_turn", "content": [{"type": "text", "text": texto}], "usage": {"input_tokens": entrada, "output_tokens": saida}}


class Modelo:
    """Responde pelos nomes (o médio e o barato) e pela escolha, e guarda o que foi perguntado."""

    def __init__(self, medio: str = "fita adesiva", barato: str = "fita adesiva", votos: tuple[str, ...] = ("Itens: 2, 1",) * 3, demora_do_medio: float = 0.0):
        self.medio, self.barato, self.votos, self.demora, self.pedidos = medio, barato, list(votos), demora_do_medio, []

    def __call__(self, chave: str, corpo: dict, tempo: float | None = None) -> dict:
        self.pedidos.append(corpo)
        if "\n\nItens:\n" in corpo["messages"][0]["content"]:
            voto = self.votos.pop()
            if voto == "falha":
                raise juiz.ErroDoJuiz("fora do ar")
            return _dado(voto)
        if corpo["model"] == m.MODELO_DOS_NOMES:
            time.sleep(self.demora)
            return _dado(self.medio)
        return _dado(self.barato)

    def da_escolha(self) -> str:
        return next(p["messages"][0]["content"] for p in self.pedidos if "\n\nItens:\n" in p["messages"][0]["content"])


def _escolher(modelo: Modelo, texto: str = "durex largo", itens: list[dict] = ITENS, **mais) -> tuple[dict, list[str]]:
    ditos: list[str] = []

    def buscar(nomes: list[str]) -> list[dict]:
        ditos.extend(nomes)
        return itens
    return m.escolher(texto, buscar, "chave", modelo, **mais), ditos


def test_vale_o_que_duas_respostas_poem_em_primeiro_e_o_numero_da_analise_nao_conta():
    r, _ = _escolher(Modelo(votos=("Análise: 48 mm, item 1 tem 12.\nItens: 2, 1", "Itens: 2, 3", "Itens: 1, 2")))
    assert [i["codigo"] for i in r["itens"]][:2] == [11, 10]


def test_uma_resposta_que_falha_nao_derruba_a_escolha_e_as_tres_que_falham_derrubam():
    r, _ = _escolher(Modelo(votos=("falha", "Itens: 2", "Itens: 2")))
    assert r["itens"][0]["codigo"] == 11
    with pytest.raises(m.EscolhaIndisponivel):
        _escolher(Modelo(votos=("falha",) * 3))


def test_os_nomes_dos_dois_modelos_vao_para_a_busca_com_os_do_medio_na_frente():
    _, ditos = _escolher(Modelo(medio="1. fita adesiva\n- fita de embalagem", barato="fita adesiva\nfita crepe"))
    assert ditos == ["fita adesiva", "fita de embalagem", "fita crepe"]


def test_o_modelo_medio_que_demora_fica_de_fora_e_a_pessoa_nao_espera_por_ele():
    comeco = time.perf_counter()
    r, ditos = _escolher(Modelo(medio="fita de embalagem", demora_do_medio=1.0), espera_do_medio_s=0.05)
    assert time.perf_counter() - comeco < 0.8 and ditos == ["fita adesiva"] and r["itens"]


@pytest.mark.parametrize("medio, com_servico, tem", [("serviço reparo de pneu", True, True), ("pneu", True, False), ("serviço reparo de pneu", False, False)])
def test_o_pedido_de_servico_avisa_a_escolha_so_quando_ha_servico_para_escolher(medio, com_servico, tem):
    modelo = Modelo(medio=medio)
    _escolher(modelo, "troca de pneu", ITENS if com_servico else ITENS[:2])
    assert ("O pedido é de um serviço" in modelo.da_escolha()) is tem


def test_o_cpf_escrito_no_pedido_nunca_vai_ao_modelo():
    modelo = Modelo()
    _escolher(modelo, "cadeira de rodas para 529.982.247-25")
    assert all("529.982.247-25" not in str(p["messages"]) for p in modelo.pedidos)


def test_o_custo_soma_os_dois_modelos_pelo_preco_de_cada_um():
    r, _ = _escolher(Modelo())
    assert r["custo"] == pytest.approx(4 * (1000 * 0.10 + 100 * 0.50) / 1e6 + (1000 * 2.0 + 100 * 10.0) / 1e6)


def test_sem_item_para_escolher_a_linha_fica_com_a_sugestao_que_ja_estava():
    with pytest.raises(m.EscolhaIndisponivel):
        _escolher(Modelo(), itens=[])
