"""O leitor das atas de registro de preços (18/12/2026): lê o portal federal só dos CNPJs da lista, 3 s entre pedidos, e grava em ata_do_cliente.

ATENÇÃO sobre as respostas do portal: o agente que escreveu este teste não podia chamar o portal, então as respostas abaixo NÃO são gravações
reais. Elas seguem o esquema oficial AtaRegistroPrecoPeriodoDTO do swagger da consulta (campos numeroControlePNCPAta, numeroControlePNCPCompra,
cnpjOrgao, objetoContratacao, dataAssinatura, cancelado). Quando alguém gravar uma resposta real, troca-se o gerador `ata()` por ela."""
from __future__ import annotations

import datetime as dt
import json
import urllib.parse

import pytest

from carga_mapa import pncp
from contato import atas_do_cliente, compras_leitor, db
from contato.fontes import atas_pncp
from contato.lambdas import compras_banco

CNPJ = "18715508000131"
OUTRO = "11111111000191"
HOJE = dt.date(2026, 12, 18)
CLIENTE = {"cnpjs": [CNPJ], "ibge": "3118601", "compras_desde": dt.date(2026, 1, 1), "funcao_do_banco": "carga-mapa-compras-banco"}
SEM_LIMITE = compras_leitor.Prazo(10 ** 9)


def ata(n: int, cnpj: str = CNPJ, cancelado: bool = False, compra: str | None = None) -> dict:
    return {"numeroControlePNCPAta": f"{cnpj}-1-{n:06d}/2026-{n:06d}", "numeroControlePNCPCompra": compra or f"{cnpj}-1-{n:06d}/2026",
            "cnpjOrgao": cnpj, "objetoContratacao": f"registro de precos {n}", "dataAssinatura": "2026-03-10T00:00:00",
            "vigenciaInicio": "2026-03-10", "vigenciaFim": "2027-03-10", "cancelado": cancelado}


class Portal:
    def __init__(self, atas: list[dict], por_pagina: int = 2, total_mentido: int | None = None) -> None:
        self.atas, self.por_pagina, self.total_mentido, self.urls = atas, por_pagina, total_mentido, []
        self.ignora_o_filtro = False

    def __call__(self, url: str):
        self.urls.append(url)
        partes = urllib.parse.urlsplit(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(partes.query).items()}
        assert partes.path.endswith("/v1/atas")
        mesmas = [a for a in self.atas if self.ignora_o_filtro or a["cnpjOrgao"] == q["cnpj"]]
        if q["dataInicial"][:4] != "2026" or not mesmas:
            return 204, b""
        n = int(q["pagina"])
        fatia = mesmas[(n - 1) * self.por_pagina: n * self.por_pagina]
        if not fatia:
            return 204, b""
        total = self.total_mentido if self.total_mentido is not None else len(mesmas)
        return 200, json.dumps({"data": fatia, "totalRegistros": total, "totalPaginas": -(-len(mesmas) // self.por_pagina), "numeroPagina": n}).encode()


def cliente(portal: Portal, pausas: list | None = None) -> pncp.Cliente:
    return pncp.Cliente(buscar=portal, dormir=(pausas.append if pausas is not None else (lambda s: None)), relogio=lambda: 0.0)


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


@pytest.fixture
def pedir(con):
    def _pedir(op: str, argumentos: dict):
        argumentos = json.loads(json.dumps(argumentos))
        return json.loads(json.dumps(compras_banco.executar(con, op, argumentos)))
    return _pedir


def test_a_linha_da_ata_traz_a_chave_da_compra_e_o_cancelamento():
    linha = atas_pncp.linha_da_ata(ata(1, cancelado=True))
    assert linha["chave_origem"] == f"{CNPJ}-1-000001/2026-000001" and linha["chave_da_compra"] == f"{CNPJ}-1-000001/2026"
    assert linha["cancelada"] == 1 and linha["assinada_em"] == "2026-03-10" and linha["fonte"] == "pncp"
    assert atas_pncp.linha_da_ata({"objetoContratacao": "sem numero"}) is None


def test_le_todas_as_paginas_e_espera_3_segundos_entre_os_pedidos():
    portal, pausas = Portal([ata(i) for i in range(1, 6)]), []
    lidas = atas_pncp.ler_atas_do_orgao(cliente(portal, pausas), CNPJ, "20260101", "20261231")
    assert len(lidas.linhas) == 5 and lidas.total_na_fonte == 5 and len(portal.urls) == 3
    assert pausas == [3.0, 3.0]
    assert all(f"cnpj={CNPJ}" in u for u in portal.urls)


def test_204_e_orgao_sem_ata_e_nao_e_erro():
    lidas = atas_pncp.ler_atas_do_orgao(cliente(Portal([])), CNPJ, "20260101", "20261231")
    assert lidas.linhas == [] and lidas.total_na_fonte == 0


def test_ata_de_outro_orgao_que_o_portal_devolva_nao_entra_e_e_contada():
    portal = Portal([ata(1), ata(2, cnpj=OUTRO)])
    portal.ignora_o_filtro = True
    lidas = atas_pncp.ler_atas_do_orgao(cliente(portal), CNPJ, "20260101", "20261231")
    assert [l["chave_origem"] for l in lidas.linhas] == [f"{CNPJ}-1-000001/2026-000001"] and lidas.de_outros_orgaos == 1


def test_total_que_nao_bate_com_o_recebido_nao_grava_nada():
    portal = Portal([ata(1), ata(2)], total_mentido=9)
    with pytest.raises(atas_pncp.LeituraIncompleta):
        atas_pncp.ler_atas_do_orgao(cliente(portal), CNPJ, "20260101", "20261231")


def test_a_leitura_grava_e_a_segunda_rodada_muda_zero(con, pedir):
    portal = Portal([ata(1), ata(2, cancelado=True), ata(3)])
    r = compras_leitor.ler_atas(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE)
    assert r["completo"] and r["atas_lidas"] == 3 and r["atas_novas"] == 3 and r["orgaos_lidos"] == 1
    assert atas_do_cliente.contar(con)["atas"] == 3 and atas_do_cliente.contar(con)["canceladas"] == 1
    de_novo = compras_leitor.ler_atas(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE)
    assert (de_novo["atas_novas"], de_novo["atas_mudadas"], de_novo["atas_iguais"]) == (0, 0, 3)
    portal.atas[0]["cancelado"] = True
    mudou = compras_leitor.ler_atas(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE)
    assert (mudou["atas_mudadas"], mudou["atas_iguais"]) == (1, 2)
    assert con.execute("SELECT count(*) FROM ata_do_cliente").fetchone()[0] == 3


def test_so_os_cnpjs_da_lista_vao_ao_portal(con, pedir):
    portal = Portal([ata(1), ata(2, cnpj=OUTRO)])
    compras_leitor.ler_atas(pedir, cliente(portal), CLIENTE, HOJE, SEM_LIMITE)
    assert portal.urls and all(f"cnpj={CNPJ}" in u for u in portal.urls)
    assert con.execute("SELECT count(*) FROM ata_do_cliente WHERE cnpj_orgao = %s", (OUTRO,)).fetchone()[0] == 0


def test_sem_tempo_o_orgao_fica_pendente_e_nada_vai_ao_portal(con, pedir):
    class SemTempo(compras_leitor.Prazo):
        def __init__(self) -> None:
            pass

        def cabe(self, margem_s: float) -> bool:
            return False
    portal = Portal([ata(1)])
    r = compras_leitor.ler_atas(pedir, cliente(portal), CLIENTE, HOJE, SemTempo())
    assert r["completo"] is False and r["pendentes"] == [CNPJ] and portal.urls == []


def test_o_banco_recusa_ata_de_outro_cnpj_e_chave_ruim(con):
    boa = atas_pncp.linha_da_ata(ata(1))
    with pytest.raises(atas_do_cliente.AtaInvalida):
        atas_do_cliente.gravar(con, CNPJ, [{**boa, "cnpj_orgao": OUTRO}])
    with pytest.raises(atas_do_cliente.AtaInvalida):
        atas_do_cliente.gravar(con, "123", [boa])
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "atas_do_cliente.gravar", {"cnpj": CNPJ, "linhas": [{**boa, "cnpj_orgao": OUTRO}]})
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "atas_do_cliente.gravar", {"cnpj": CNPJ, "linhas": [boa], "extra": 1})


def test_a_ata_gravada_tem_o_que_a_ligacao_pela_prova_le(con, pedir):
    compras_leitor.ler_atas(pedir, cliente(Portal([ata(1, compra="CHAVE-DA-COMPRA")])), CLIENTE, HOJE, SEM_LIMITE)
    linha = con.execute("SELECT cnpj_orgao, chave_da_compra, cancelada FROM ata_do_cliente").fetchone()
    assert tuple(linha) == (CNPJ, "CHAVE-DA-COMPRA", 0)


def test_a_noite_tem_o_passo_atas_e_a_operacao_e_aceita_pelo_leitor():
    from contato import rodada_da_noite
    assert rodada_da_noite.PASSOS.index("compras") < rodada_da_noite.PASSOS.index("atas") < rodada_da_noite.PASSOS.index("ligacao_pela_prova")
    assert "atas.ler" in compras_leitor.OPERACOES and compras_leitor.CAMPOS["atas.ler"] == {"hoje", "cnpj"}
    assert "atas_do_cliente.gravar" in compras_banco.OPERACOES


def test_a_noite_com_atas_pela_metade_nao_liga(con, pedir, monkeypatch):
    monkeypatch.setattr(compras_leitor, "ler_todos_os_documentos",
                        lambda *a, **k: {"completo": True, "lotes": 1, "compras_gravadas": 0, "pendentes_no_fim": 0})
    monkeypatch.setattr(compras_leitor, "ler_compras", lambda *a, **k: {"completo": True, "compras_novas": 0, "pendentes": []})
    pedir("rodada_da_noite.marcar", {"dia": "2026-12-18", "passo": "copia", "estado": "completo"})
    portal = Portal([ata(1)], total_mentido=5)
    with pytest.raises(atas_pncp.LeituraIncompleta):
        compras_leitor.rodar_a_noite(pedir, CLIENTE, HOJE, SEM_LIMITE, cliente_de_compras=cliente(portal), dormir=lambda s: None)
    marcas = pedir("rodada_da_noite.estado", {"dia": "2026-12-18"})["passos"]
    assert marcas["atas"]["estado"] in ("parou", "parcial") and marcas["ligacao_pela_prova"] is None


def test_a_noite_com_atas_completas_marca_o_passo(con, pedir, monkeypatch):
    monkeypatch.setattr(compras_leitor, "ler_todos_os_documentos",
                        lambda *a, **k: {"completo": True, "lotes": 1, "compras_gravadas": 0, "pendentes_no_fim": 0})
    monkeypatch.setattr(compras_leitor, "ler_compras", lambda *a, **k: {"completo": True, "compras_novas": 0, "pendentes": []})
    pedir("rodada_da_noite.marcar", {"dia": "2026-12-18", "passo": "copia", "estado": "completo"})
    r = compras_leitor.rodar_a_noite(pedir, CLIENTE, HOJE, SEM_LIMITE, cliente_de_compras=cliente(Portal([ata(1), ata(2)])), dormir=lambda s: None)
    assert r["passos"]["atas"]["atas_lidas"] == 2
    assert pedir("rodada_da_noite.estado", {"dia": "2026-12-18"})["passos"]["atas"]["estado"] == "completo"
