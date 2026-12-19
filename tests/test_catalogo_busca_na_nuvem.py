"""A busca no catálogo federal pela função do banco do piloto e a última conferência no catalogo.estado (19/12/2026, migração 0018)."""
from __future__ import annotations

import pytest

from contato import db
from contato.lambdas import compras_banco, compras_catalogo
from contato import catalogo_federal_nuvem as nuvem_catalogo
from tests.test_catalogo_federal_nuvem import Fontes, SABADO, corpo_de_material, corpo_de_servico, passada
from tests.test_catalogo_federal_nuvem import con, pedir  # noqa: F401 - fixtures

ITENS_DE_MATERIAL = [
    # codigo, descricao, grupo, classe, pdm, status
    (1, "PAPEL, TIPO: SULFITE, FORMATO: A4, GRAMATURA: 75 G/M2", "75 MATERIAL DE EXPEDIENTE", "7530 PAPEL", "1 PAPEL A4", "True"),
    (2, "CANETA ESFEROGRÁFICA, COR: AZUL, PONTA: MÉDIA", "75 MATERIAL DE EXPEDIENTE", "7520 CANETA", "2 CANETA", "True"),
    (3, "CANETA ESFEROGRÁFICA, COR: PRETA", "75 MATERIAL DE EXPEDIENTE", "7520 CANETA", "2 CANETA", "True"),
    (4, "DIPIRONA SÓDICA, 500 MG/ML, SOLUÇÃO INJETÁVEL", "65 MEDICAMENTOS", "6505 ANALGÉSICO", "3 DIPIRONA", "True"),
    (5, "PAPEL HIGIÊNICO, FOLHA SIMPLES", "75 MATERIAL DE EXPEDIENTE", "7530 PAPEL", "4 PAPEL HIGIENICO", "False"),
    (6, "REFIL TINTA, COR: AZUL , APLICAÇÃO: CANETA", "75 MATERIAL DE EXPEDIENTE", "7521 REFIL", "5 REFIL TINTA", "True"),
]
ITENS_DE_SERVICO = [
    (10, "SERVIÇOS DE LIMPEZA E CONSERVAÇÃO PREDIAL", "Z LIMPEZA", "L PREDIAL", "True"),
    (11, "LOCAÇÃO DE VEÍCULOS LEVES, COM MOTORISTA", "Z TRANSPORTE", "T VEICULOS", "True"),
    (12, "AR CONDICIONADO - MANUTENCAO DE APARELHOS DE PAREDE", "Z MANUTENCAO", "M APARELHOS", "True"),
]


def _carrega(con):
    itens_m = [[cod, d, int(g.split()[0]), g.split(" ", 1)[1], int(c.split()[0]), c.split(" ", 1)[1], int(p.split()[0]), p.split(" ", 1)[1],
                "ativo" if st == "True" else "inativo"] for cod, d, g, c, p, st in ITENS_DE_MATERIAL]
    itens_s = [[cod, d, 13, "LIMPEZA", 1301, "PREDIAL", None, None, "ativo"] for cod, d, *_ in ITENS_DE_SERVICO]
    for tipo, itens in (("material", itens_m), ("servico", itens_s)):
        carga = compras_banco.executar(con, "catalogo.abrir", {"tipo": tipo, "arquivo": "x.csv", "dia": "2026-12-19"})
        compras_banco.executar(con, "catalogo.gravar", {"carga_id": carga["carga_id"], "lote": 1, "itens": itens})
        compras_banco.executar(con, "catalogo.fechar", {"carga_id": carga["carga_id"], "lotes": 1, "linhas_no_arquivo": len(itens), "sha256": "0" * 64})


def buscar(con, texto, **extra):
    return compras_banco.executar(con, "catalogo.buscar", {"texto": texto, **extra})["itens"]


def test_acha_sem_acento_fora_de_ordem_e_com_a_nota(con):   # noqa: F811
    _carrega(con)
    assert [i["codigo"] for i in buscar(con, "papel a4")] == [1]
    assert [i["codigo"] for i in buscar(con, "A4 PAPEL")] == [1]
    assert [i["codigo"] for i in buscar(con, "dipirona")] == [4]
    assert [i["codigo"] for i in buscar(con, "servico de limpeza")] == [10]
    assert [i["codigo"] for i in buscar(con, "limpeza servicos", tipo="servico")] == [10]
    achado = buscar(con, "azul caneta")[0]
    assert achado["codigo"] == 2 and achado["unidade"] is None and 0 < achado["nota"] <= 1 and "fora_do_arquivo_em" not in achado
    assert set(achado) == {"nota", "unidade", "tipo", "codigo", "descricao", "grupo", "classe", "pdm", "situacao"}


def test_pedido_escrito_como_o_servidor_escreve(con):   # noqa: F811
    _carrega(con)
    assert [i["codigo"] for i in buscar(con, "caneta azul")][:2] == [2, 6]   # a caneta (nome) antes do refil que só cita "caneta" na aplicação
    assert [i["codigo"] for i in buscar(con, "manutenção de ar-condicionado")] == [12]   # o hífen do pedido não existe no texto do catálogo
    assert [i["codigo"] for i in buscar(con, "locação de veículo")] == [11]   # singular, com acento, contra "LOCAÇÃO DE VEÍCULOS"


def test_tipo_limite_codigo_e_ativos_primeiro(con):   # noqa: F811
    _carrega(con)
    assert {i["tipo"] for i in buscar(con, "papel", tipo="material")} == {"material"}
    assert [i["tipo"] for i in buscar(con, "limpeza", tipo="material")] == []
    assert [i["codigo"] for i in buscar(con, "papel")][-1] == 5          # o ativo antes do inativo
    assert len(buscar(con, "caneta", limite=1)) == 1
    assert [i["codigo"] for i in buscar(con, "10")] == [10] and buscar(con, "10")[0]["nota"] == 1.0
    assert buscar(con, "xyzzy") == []


@pytest.mark.parametrize("argumentos", [{}, {"texto": ""}, {"texto": "  "}, {"texto": "a" * 301}, {"texto": 5}, {"texto": "x", "tipo": "outro"},
                                         {"texto": "x", "limite": "3"}, {"texto": "x", "limite": True}, {"texto": "x", "extra": 1}])
def test_pedido_mal_formado_e_recusado(con, argumentos):   # noqa: F811
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "catalogo.buscar", argumentos)


def test_estado_mostra_a_ultima_conferencia_com_hora_e_origem(con, pedir):   # noqa: F811
    antes = compras_banco.executar(con, "catalogo.estado", {})
    assert antes["material"]["ultima_conferencia"] is None
    fontes = Fontes(corpo_de_material(5), corpo_de_servico(3))
    passada(fontes, pedir, origem="relogio")
    passada(fontes, pedir)   # a segunda só confere o ETag: ja_carregada, e vem "da mão"
    estado = compras_banco.executar(con, "catalogo.estado", {})
    for tipo in ("material", "servico"):
        c = estado[tipo]["ultima_conferencia"]
        assert c["origem"] == "manual" and c["situacao"] == "ja_carregada"
        assert len(c["conferida_em_utc"]) == 19 and c["dia_da_semana"] in ("sabado", "domingo", "segunda", "terca", "quarta", "quinta", "sexta")
    assert con.execute("SELECT origem, situacao FROM conferencia_do_catalogo_federal WHERE tipo = 'material' ORDER BY id").fetchall()[0]["origem"] == "relogio"


def test_so_o_evento_do_relogio_conta_como_relogio(monkeypatch):
    vistos = []
    monkeypatch.setattr(nuvem_catalogo, "rotina", lambda **k: vistos.append(k["origem"]) or {})
    compras_catalogo.handler({"op": "catalogo.carregar", "origem": "relogio"})
    compras_catalogo.handler({"op": "catalogo.carregar"})
    compras_catalogo.handler({"op": "catalogo.carregar", "origem": "qualquer"})
    assert vistos == ["relogio", "manual", "manual"]


def test_conferir_recusa_origem_e_situacao_desconhecidas(con):   # noqa: F811
    for ruim in ({"tipo": "material", "origem": "x", "situacao": "carregada"}, {"tipo": "material", "origem": "manual", "situacao": "x"},
                 {"tipo": "outro", "origem": "manual", "situacao": "carregada"}, {"tipo": "material"}):
        with pytest.raises(compras_banco.EventoInvalido):
            compras_banco.executar(con, "catalogo.conferir", ruim)
