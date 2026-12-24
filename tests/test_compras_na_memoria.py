"""As compras da base de leitura guardadas na memória da cópia da função do banco (contato/compras_na_memoria.py), contra o Postgres de teste: o que está
guardado é sempre o que está no banco, e só a linha que mudou é lida de novo."""
from __future__ import annotations

from contato import db
from contato.compras_na_memoria import ComprasNaMemoria
from tests.test_base_de_leitura import MUNICIPIO, TR, _compra_com_partes, _parte, _texto, base, con  # noqa: F401
from tests.test_vetor_de_sentido import _grava_vetores, _unitario


class _Anota:
    """A conexão de teste, com as chaves que cada leitura pediu. A leitura da base inteira não pede chave nenhuma."""

    def __init__(self, con):
        self.con, self.lidas = con, []

    def execute(self, consulta, parametros=(), **mais):
        self.lidas += [sorted(p) for p in parametros if isinstance(p, list)]
        return self.con.execute(consulta, parametros, **mais)


def _por_chave(memoria):
    return {c["chave_compra"]: c for c in memoria.compras()}


def test_so_a_compra_que_mudou_e_lida_de_novo(con, base):  # noqa: F811
    _grava_vetores(con, {base["cafe"]: _unitario((0, 1.0)), base["acucar"]: _unitario((1, 1.0))})
    anota, memoria = _Anota(con), ComprasNaMemoria()
    memoria.atualizar(anota, com_vetores=True)
    antes, versao = _por_chave(memoria), memoria.versao
    assert anota.lidas == [sorted([base["cafe"], base["acucar"]])]            # a cópia nova lê a base inteira, e os dois vetores que existem
    assert set(antes) == set(base.values()) and antes[base["ambulancia"]]["vetores"] is None and antes[base["cafe"]]["vetores"] is not None
    assert memoria.atualizar(anota, com_vetores=True).versao == versao and len(anota.lidas) == 1       # nada mudou, e nada é lido
    with db.escrever(con):
        con.execute("UPDATE compra_publicada_do_orgao SET objeto = 'Aquisição de chá mate' WHERE chave_origem = %s", (base["cafe"],))
    depois = _por_chave(memoria.atualizar(anota, com_vetores=True))
    assert anota.lidas[1:] == [[base["cafe"]], [base["cafe"]]] and memoria.versao != versao           # só a linha dela, e o vetor
    assert depois[base["cafe"]]["objeto"] == "Aquisição de chá mate" and depois[base["cafe"]]["palavras"] != antes[base["cafe"]]["palavras"]
    assert depois[base["cafe"]]["vetores"] is None and depois[base["acucar"]] == antes[base["acucar"]]    # o vetor guardado era do objeto antigo
    memoria.atualizar(anota, com_vetores=True)
    assert len(anota.lidas) == 3                                              # a compra sem vetor que valha não é lida a cada pedido


def test_o_que_entra_e_o_que_sai_da_base_aparece_no_pedido_seguinte(con, base):  # noqa: F811
    memoria = ComprasNaMemoria()
    assert all(c["de_contagem"] for c in memoria.atualizar(con, com_vetores=False).compras())
    nova = _compra_com_partes(con, MUNICIPIO, 20, "Aquisição de pão francês", _parte(TR, 1, [_texto(20)]))
    with db.escrever(con):
        con.execute("UPDATE parte_do_documento_da_compra SET vigente = FALSE WHERE chave_compra = %s", (base["acucar"],))
    assert set(_por_chave(memoria.atualizar(con, com_vetores=False))) == {base["cafe"], base["ambulancia"], nova}
    with db.escrever(con):
        con.execute("UPDATE orgao_do_cliente SET situacao = 'duvida' WHERE cnpj = %s", (MUNICIPIO,))
    versao = memoria.versao
    assert not any(c["de_contagem"] for c in memoria.atualizar(con, com_vetores=False).compras()) and memoria.versao != versao


def test_duas_copias_da_funcao_chegam_a_mesma_versao_e_quem_recebe_pode_escrever(con, base):  # noqa: F811
    _grava_vetores(con, {base["cafe"]: _unitario((0, 1.0))})
    a, b = (ComprasNaMemoria().atualizar(con, com_vetores=True) for _ in range(2))
    assert a.versao == b.versao and a.compras() == b.compras()
    assert ComprasNaMemoria().atualizar(con, com_vetores=False).versao != a.versao          # a que não leu os vetores não serve à busca por sentido
    a.compras()[0]["nota"] = 1.0
    assert all("nota" not in c for c in a.compras())
