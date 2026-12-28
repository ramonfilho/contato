"""O programa que manda os preços ao banco (contato/envio_dos_precos.py): os lotes, a memória do que já foi, a parada e a volta."""
from __future__ import annotations

import pytest

from contato import envio_dos_precos as envio
from contato.lambdas import compras_banco
from tests.test_compra_em_andamento import banco, piloto, quem  # noqa: F401
from tests.test_pesquisa_de_precos import conta_todas_as_descricoes, preco  # noqa: F401


def sem_espera(_segundos):
    pass


@pytest.fixture
def memoria(tmp_path):
    return envio.Memoria(tmp_path / "memoria.db")


def no_banco(con, falha_no=None):
    """Grava no banco de teste pela mesma porta do ar, com as permissões de lá. O lote de número `falha_no` é recusado sempre."""
    feitos = []

    def pedir(op, argumentos):
        if op == "base_de_precos.gravar" and falha_no is not None and len(feitos) + 1 == falha_no:
            raise RuntimeError("tempo esgotado")
        resposta = compras_banco.executar(con, op, argumentos)
        if op == "base_de_precos.gravar":
            feitos.append(resposta)
        return resposta
    return pedir, feitos


def quantos(con):
    return con.execute("SELECT count(*) AS n FROM preco_de_compra_concluida").fetchone()["n"]


def test_a_primeira_vez_manda_tudo_e_a_seguinte_so_o_novo_e_o_que_mudou(banco, memoria):  # noqa: F811
    pedir, feitos = no_banco(banco)
    dez = [preco(n, 100.0 + n) for n in range(1, 11)]
    r = envio.enviar(pedir, memoria, dez, tamanho=4, espera=sem_espera)
    assert (r["lidos"], r["novos"], r["lotes"], r["parou"]) == (10, 10, 3, None) and quantos(banco) == 10
    assert envio.enviar(pedir, memoria, dez, tamanho=4, espera=sem_espera)["lotes"] == 0
    r = envio.enviar(pedir, memoria, [*dez[:9], preco(10, 999.0), preco(11, 50.0)], tamanho=4, espera=sem_espera)
    assert (r["novos"], feitos[-1]["gravadas"], quantos(banco)) == (2, 2, 11)
    assert float(banco.execute("SELECT preco FROM preco_de_compra_concluida WHERE id = 10").fetchone()["preco"]) == 999.0


def test_o_lote_que_falha_para_o_envio_e_a_volta_continua_dali(banco, memoria):  # noqa: F811
    dez = [preco(n, 100.0 + n) for n in range(1, 11)]
    r = envio.enviar(no_banco(banco, falha_no=2)[0], memoria, dez, tamanho=4, espera=sem_espera)
    assert "tempo esgotado" in r["parou"] and (r["novos"], quantos(banco)) == (4, 4)
    r = envio.enviar(no_banco(banco)[0], memoria, dez, tamanho=4, espera=sem_espera)
    assert (r["novos"], r["parou"], quantos(banco)) == (6, None, 10)


def test_a_carga_anda_em_pedacos_e_o_lote_grande_demais_vai_em_dois(banco, memoria, monkeypatch):  # noqa: F811
    pedir, feitos = no_banco(banco)
    dez = [preco(n, 100.0 + n) for n in range(1, 11)]
    assert envio.enviar(pedir, memoria, dez, tamanho=4, no_maximo=1, espera=sem_espera)["novos"] == 4
    monkeypatch.setattr(envio, "TAMANHO_DO_PEDIDO", 1)
    assert envio.enviar(pedir, memoria, dez, tamanho=6, espera=sem_espera)["novos"] == 6
    assert quantos(banco) == 10 and max(f["recebidas"] for f in feitos[1:]) == 1


def test_a_chave_repetida_no_arquivo_vale_uma_vez_e_nao_volta_no_dia_seguinte(banco, memoria):  # noqa: F811
    pedir, _ = no_banco(banco)
    repetidos = [preco(1, 100.0), preco(2, 200.0), preco(1, 150.0)]
    assert envio.enviar(pedir, memoria, repetidos, espera=sem_espera)["novos"] == 2
    assert envio.enviar(pedir, memoria, repetidos, espera=sem_espera)["novos"] == 0
    assert float(banco.execute("SELECT preco FROM preco_de_compra_concluida WHERE id = 1").fetchone()["preco"]) == 100.0


def test_a_contagem_que_nao_chegou_ao_fim_e_refeita_mesmo_sem_preco_novo(banco, memoria):  # noqa: F811
    contagens = []

    def pedir(op, argumentos):
        if op == "base_de_precos.gravar":
            return no_banco(banco)[0](op, argumentos)
        contagens.append(op)
        if len(contagens) == 1:
            raise KeyboardInterrupt       # o programa caiu no meio da contagem, com todos os lotes já na memória
    dez = [preco(n, 100.0 + n) for n in range(1, 11)]
    with pytest.raises(KeyboardInterrupt):
        envio.enviar(pedir, memoria, dez, espera=sem_espera)
    assert envio.enviar(pedir, memoria, dez, espera=sem_espera)["novos"] == 0 and len(contagens) == 2
    # contada até o fim, ela não se repete enquanto não chega preço novo
    assert envio.enviar(pedir, memoria, dez, espera=sem_espera)["novos"] == 0 and len(contagens) == 2
