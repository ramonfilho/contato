"""As marcas dos itens que o portal recusou, no banco do piloto (contato/recusas_no_banco.py, migração 0052, 25/12/2026).

A regra é a de carga_mapa/recusa_do_portal.py, provada em tests/test_recusa_do_portal.py. Aqui se prova o que é destas filas: a marca que o banco guarda entre as rodadas, a
ordem da fila, a lista visível e a falha do banco. passam_os_dias e BancoDasMarcas servem aos testes de cada fila, que recusam o primeiro item em três rodadas."""
from __future__ import annotations

import datetime as dt
import json
import random
import re

import pytest

from carga_mapa import recusa_do_portal as regra
from contato import db, porta_do_cpf
from contato import recusas_no_banco as rb
from contato.lambdas import EventoInvalido, compras_banco


def dias_antes(marca: str, dias: float) -> str:
    """A mesma marca, como se a recusa tivesse acontecido `dias` antes."""
    quando = re.search(r" em (\S+): ", marca).group(1)
    return marca.replace(quando, (dt.datetime.fromisoformat(quando) - dt.timedelta(days=dias)).isoformat(timespec="seconds"))


def passam_os_dias(con, dias: float = 1) -> None:
    """A próxima rodada é `dias` depois: toda marca do banco fica mais velha."""
    with db.escrever(con):
        for l in con.execute("SELECT fila, item, marca FROM item_recusado_pelo_portal WHERE marca IS NOT NULL").fetchall():
            con.execute("UPDATE item_recusado_pelo_portal SET marca = %s WHERE fila = %s AND item = %s", (dias_antes(l["marca"], dias), l["fila"], l["item"]))


class BancoDasMarcas:
    """As duas operações das marcas, para o teste que usa um banco de mentira."""

    def __init__(self) -> None:
        self.filas: dict[str, dict[str, str]] = {}

    def __call__(self, op: str, argumentos: dict) -> dict:
        marcas = self.filas.setdefault(argumentos["fila"], {})
        if op == rb.OP_GUARDAR:
            marcas.pop(argumentos["item"], None)
            if argumentos["marca"]:
                marcas[argumentos["item"]] = argumentos["marca"]
            return {}
        assert op == rb.OP_LER, op
        return {"fila": argumentos["fila"], "marcas": dict(marcas)}

    def passam_os_dias(self, dias: float = 1) -> None:
        for marcas in self.filas.values():
            marcas.update({item: dias_antes(marca, dias) for item, marca in marcas.items()})


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


@pytest.fixture
def pedir(con):
    def _pedir(op: str, argumentos: dict):
        return json.loads(json.dumps(compras_banco.executar(con, op, json.loads(json.dumps(argumentos)))))
    return _pedir


def rodada(pedir, itens, recusados, fila=rb.PLANO, do_robo=False) -> tuple[list[str], rb.NoBanco]:
    """Uma rodada de uma fila qualquer: pede os itens na ordem da regra até o portal parar. Devolve os que ela pediu."""
    recusas, pedidos = rb.NoBanco(pedir, fila), []
    for item in recusas.na_ordem(itens):
        pedidos.append(item)
        if item not in recusados:
            recusas.entregou(item)
        elif not recusas.recusou(item, f"HTTP 403 ao pedir {item}", do_robo):
            break
    return pedidos, recusas


def test_o_primeiro_item_recusado_em_tres_rodadas_nao_esconde_os_outros(con, pedir):
    assert rodada(pedir, "abc", {"a"})[0] == ["a"]                      # a primeira recusa para
    assert pedir("recusas_do_portal.lista", {}) == {"total": 0, "itens": []}
    passam_os_dias(con)
    pedidos, recusas = rodada(pedir, "abc", {"a"})
    assert pedidos == ["b", "c", "a"] and list(recusas.entraram_na_lista) == ["a"]
    lista = pedir("recusas_do_portal.lista", {})
    assert lista["total"] == 1 and (lista["itens"][0]["fila"], lista["itens"][0]["chave_do_item"]) == (rb.PLANO, "a")
    assert re.fullmatch(r"o portal recusou 2 vezes, a última em \S+: HTTP 403 ao pedir a", lista["itens"][0]["marca"])
    passam_os_dias(con)
    assert rodada(pedir, "abc", {"a"})[0] == ["b", "c"]                 # na lista, ele descansa 7 dias
    passam_os_dias(con, regra.DIAS_NA_LISTA)
    assert rodada(pedir, "abc", {})[0] == ["b", "c", "a"]               # e volta sozinho. Entregue, a marca sai
    assert rodada(pedir, "abc", {})[0] == ["a", "b", "c"] and pedir("recusas_do_portal.lista", {})["total"] == 0


def test_a_queda_curta_nao_tira_item_bom_da_fila(con, pedir):
    """O portal caiu por uma tarde: as recusas do mesmo dia contam uma vez só, e no dia seguinte o item é lido e a marca sai."""
    assert rodada(pedir, "ab", {"a", "b"})[0] == ["a"]
    assert rodada(pedir, "ab", {"a", "b"})[0] == ["b"]                  # duas horas depois: a descansa, e a recusa de b para a rodada
    passam_os_dias(con)
    assert rodada(pedir, "ab", {})[0] == ["a", "b"] and pedir("recusas_do_portal.ler", {"fila": rb.PLANO})["marcas"] == {}


def test_duas_recusas_seguidas_e_a_que_fala_do_robo_param_sempre(con, pedir):
    for _ in range(3):
        rodada(pedir, "a", {"a"})
        passam_os_dias(con, regra.DIAS_NA_LISTA + 1)
    pedidos, recusas = rodada(pedir, "abc", {"a", "b", "c"})
    assert pedidos == ["b"]                                             # b nunca foi recusado, e a primeira recusa dele para
    passam_os_dias(con, regra.DIAS_NA_LISTA + 1)
    pedidos, recusas = rodada(pedir, "ab", {"a", "b"})
    assert pedidos == ["a", "b"] and list(recusas.entraram_na_lista) == ["a"]      # a já está na lista, b é o segundo seguido
    assert regra.quantas(recusas.marcas["b"]) == 1
    passam_os_dias(con, regra.DIAS_NA_LISTA + 1)
    assert rodada(pedir, "abc", {"a", "b"}, do_robo=True)[0] == ["c", "a"]


def test_a_recusa_da_etapa_de_antes_conta_como_a_anterior(con, pedir):
    rb.NoBanco(pedir, rb.IMAGEM).recusou("x", "HTTP 500")
    passam_os_dias(con)
    assert rb.NoBanco(pedir, rb.IMAGEM, recusou_o_anterior=True).recusou("x", "HTTP 500") is False
    passam_os_dias(con)
    assert rb.NoBanco(pedir, rb.IMAGEM).recusou("x", "HTTP 500") is True


def test_cada_fila_tem_as_marcas_dela_e_a_lista_visivel_junta_todas(con, pedir):
    for n, fila in enumerate(rb.FILAS):
        for vezes in range(2):
            rb.NoBanco(pedir, fila).recusou(f"item{n}", "HTTP 403")
            passam_os_dias(con)
        assert list(pedir("recusas_do_portal.ler", {"fila": fila})["marcas"]) == [f"item{n}"]
    rb.NoBanco(pedir, rb.PLANO).recusou("uma_vez_so", "HTTP 403")
    itens = pedir("recusas_do_portal.lista", {})["itens"]
    assert [(i["fila"], i["chave_do_item"]) for i in itens] == [(fila, f"item{n}") for n, fila in reversed(list(enumerate(rb.FILAS)))]   # o mais novo primeiro
    # o item que ninguém pede há 60 dias saiu da fila dele, e não fica na lista para sempre
    passam_os_dias(con, rb.DIAS_GUARDADOS)
    assert pedir("recusas_do_portal.lista", {})["total"] == 0 and pedir("recusas_do_portal.ler", {"fila": rb.PLANO})["marcas"] == {}


def test_guardar_repetido_da_no_mesmo_e_a_marca_nula_tira_da_lista_a_mao(con, pedir):
    marca = regra.marcar(regra.marcar(None, "HTTP 403", "2026-12-24T05:00:00-03:00"), "HTTP 403", "2026-12-25T05:00:00-03:00")
    for _ in range(3):
        assert pedir("recusas_do_portal.guardar", {"fila": rb.PAGAMENTOS, "item": "2026-11", "marca": marca}) == {
            "fila": rb.PAGAMENTOS, "item": "2026-11", "recusas": 2, "na_lista": True}
    assert con.execute("SELECT count(*) FROM item_recusado_pelo_portal").fetchone()[0] == 1
    pedir("recusas_do_portal.guardar", {"fila": rb.PAGAMENTOS, "item": "2026-11", "marca": None})
    assert pedir("recusas_do_portal.lista", {})["total"] == 0


@pytest.mark.parametrize("op, argumentos", [
    ("recusas_do_portal.ler", {}), ("recusas_do_portal.ler", {"fila": "outra"}), ("recusas_do_portal.ler", {"fila": None}), ("recusas_do_portal.lista", {"fila": rb.PLANO}),
    ("recusas_do_portal.guardar", {"fila": rb.PLANO, "item": "a"}), ("recusas_do_portal.guardar", {"fila": rb.PLANO, "item": "", "marca": None}),
    ("recusas_do_portal.guardar", {"fila": rb.PLANO, "item": "x" * 201, "marca": None}), ("recusas_do_portal.guardar", {"fila": rb.PLANO, "item": 1, "marca": None}),
    ("recusas_do_portal.guardar", {"fila": rb.PLANO, "item": "a", "marca": "qualquer texto"}), ("recusas_do_portal.guardar", {"fila": rb.PLANO, "item": "a", "marca": 2})])
def test_pedido_fora_da_regra_e_recusado(con, op, argumentos):
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, op, argumentos)
    assert con.execute("SELECT count(*) FROM item_recusado_pelo_portal").fetchone()[0] == 0


@pytest.mark.parametrize("quebra", [rb.OP_LER, rb.OP_GUARDAR])
def test_a_falha_do_banco_nunca_esconde_a_recusa(capsys, quebra):
    """O banco de antes da publicação não conhece a operação, e o banco fora do ar não responde. A rodada para como parava antes."""
    banco = BancoDasMarcas()

    def pedir(op, argumentos):
        if op == quebra:
            raise RuntimeError("operacao desconhecida")
        return banco(op, argumentos)

    for _ in range(3):
        recusas = rb.NoBanco(pedir, rb.DOCUMENTOS)
        assert recusas.recusou("a", "HTTP 500") is False and recusas.descansa("a")
        banco.passam_os_dias()
    assert "a marca da recusa nao foi lida nem guardada (RuntimeError: operacao desconhecida)" in capsys.readouterr().err


def test_a_marca_atravessa_a_porta_do_cpf_sem_mudar_e_o_cpf_do_motivo_nao_entra(pedir):
    """O leitor compara a hora da marca. Uma hora trocada por bolinhas derrubaria a rodada, e a chave trocada não acharia mais o item."""
    sorteio = random.Random(25)
    marcas = {}
    for n in range(20000):
        quando = dt.datetime(2026, 1, 1, tzinfo=db.FUSO) + dt.timedelta(seconds=sorteio.randrange(10 * 365 * 86400))
        chave = f"{sorteio.randrange(10 ** 14):014d}-1-{n:06d}/2026#{n % 30}"
        marcas[chave] = regra.marcar(None, f"HTTP {sorteio.choice((403, 500, 503))} ao pedir o arquivo {n % 30} da compra", quando.isoformat(timespec="seconds"))
    assert porta_do_cpf.resposta_sem_cpf({"fila": rb.DOCUMENTOS, "marcas": marcas}, "recusas_do_portal.ler") == {"fila": rb.DOCUMENTOS, "marcas": marcas}
    lista = {"total": 1, "itens": [{"fila": rb.DOCUMENTOS, "chave_do_item": chave, "marca": marca} for chave, marca in marcas.items()]}
    assert porta_do_cpf.resposta_sem_cpf(lista, "recusas_do_portal.lista") == lista
    numero = "111.444.777" + "-35"
    rb.NoBanco(pedir, rb.PLANO).recusou("a", f"HTTP 403 em /pessoa/{numero}")
    assert numero not in str(pedir("recusas_do_portal.ler", {"fila": rb.PLANO})) and "•" in str(pedir("recusas_do_portal.ler", {"fila": rb.PLANO}))


def test_o_papel_restrito_da_nuvem_grava_a_marca_sem_poder_apagar(con, pedir):
    from contato.lambdas import compras_migracao

    papel = "teste_marcas_" + str(random.randrange(10 ** 9))
    compras_migracao.conceder(con, "senha-de-teste", papel)
    con.execute(f'SET ROLE "{papel}"')
    try:
        recusas = rb.NoBanco(pedir, rb.PLANO)
        recusas.recusou("a", "HTTP 403")
        assert list(pedir("recusas_do_portal.ler", {"fila": rb.PLANO})["marcas"]) == ["a"]
        recusas.entregou("a")
        assert pedir("recusas_do_portal.ler", {"fila": rb.PLANO})["marcas"] == {} and pedir("recusas_do_portal.lista", {})["total"] == 0
    finally:
        con.execute("RESET ROLE")
        con.execute(f'DROP OWNED BY "{papel}"')
        con.execute(f'DROP ROLE "{papel}"')
