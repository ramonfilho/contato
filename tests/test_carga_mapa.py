"""Testes da carga do mapa público (carga_mapa/, na raiz do repositório contato). Nenhum teste abre a rede, a AWS ou o banco.

O PNCP do teste é a classe FonteFalsa: uma lista de compras em ordem crescente de hora, servida em páginas de 50 pelo
mesmo endereço que o cliente monta, com 204 depois do fim, como a API respondeu em 13/11/2026.
"""
import inspect
import json
import random
import re
import sys
import urllib.parse
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from carga_mapa import armazem as arm  # noqa: E402
from carga_mapa import evento, fontes, laco, pncp  # noqa: E402

PASTA = Path(__file__).resolve().parent.parent / "carga_mapa"
AGORA = datetime(2026, 11, 13, 12, 30, 0)
DIA = "20261113"


def compra(n: int, hora: str = "", encerra: str | None = None) -> dict:
    hora = hora or f"2026-11-13T08:{n // 60:02d}:{n % 60:02d}"
    return {
        "numeroControlePNCP": f"{n:014d}-1-000001/2026",
        "dataPublicacaoPncp": hora,
        "dataAtualizacaoGlobal": hora,
        "dataEncerramentoProposta": encerra,
        "objetoCompra": f"objeto {n}",
        "modalidadeId": 8,
        "orgaoEntidade": {"cnpj": f"{n:014d}", "razaoSocial": f"Prefeitura {n}"},
        "unidadeOrgao": {"ufSigla": "MG", "codigoIbge": "3101607", "municipioNome": "Alfenas"},
    }


class FonteFalsa:
    def __init__(self, itens: list[dict], falhas: list[int] | None = None) -> None:
        self.itens = itens
        self.falhas = list(falhas or [])  # códigos HTTP devolvidos antes da resposta de verdade
        self.urls: list[str] = []

    def __call__(self, url: str) -> tuple[int, bytes]:
        self.urls.append(url)
        if self.falhas:
            return self.falhas.pop(0), b""
        consulta = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        pagina, tamanho = int(consulta["pagina"][0]), int(consulta["tamanhoPagina"][0])
        de, ate = consulta["dataInicial"][0], consulta["dataFinal"][0]  # de mais de um dia, a lista vem junta, em ordem de hora
        do_dia = [i for i in self.itens if de <= i["dataPublicacaoPncp"][:10].replace("-", "") <= ate]
        do_dia = sorted(do_dia, key=lambda i: i["dataPublicacaoPncp"][:10])
        fatia = do_dia[(pagina - 1) * tamanho:pagina * tamanho]
        if not fatia:
            return 204, b""
        total = -(-len(do_dia) // tamanho)
        return 200, json.dumps({"data": fatia, "totalRegistros": len(do_dia), "totalPaginas": total}).encode()


def cliente_de(fonte: FonteFalsa, dormidas: list[float] | None = None) -> pncp.Cliente:
    relogio = iter(range(10_000_000))
    dormir = (dormidas if dormidas is not None else []).append
    return pncp.Cliente(buscar=fonte, dormir=dormir, relogio=lambda: next(relogio) * 0.001)


# ---------- o cliente ----------

def test_url_do_brasil_inteiro_nao_leva_uf():
    url = pncp.montar_url("publicacao", DIA, 8, 3)
    consulta = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    assert consulta == {"dataInicial": [DIA], "dataFinal": [DIA], "codigoModalidadeContratacao": ["8"],
                        "pagina": ["3"], "tamanhoPagina": ["50"]}
    assert "uf=MG" in pncp.montar_url("atualizacao", DIA, 8, 1, uf="MG")
    with pytest.raises(ValueError):
        pncp.montar_url("proposta", DIA, 8, 1)


def test_cliente_espera_3_segundos_entre_pedidos_e_tenta_de_novo_no_429():
    fonte = FonteFalsa([compra(n) for n in range(60)], falhas=[429])
    dormidas: list[float] = []
    cliente = cliente_de(fonte, dormidas)
    pagina = cliente.pagina("publicacao", DIA, 8, 1)
    assert (pagina.total_paginas, pagina.total_registros, len(pagina.itens)) == (2, 60, 50)
    assert cliente.pedidos == 2
    assert dormidas[0] == 2.0  # a primeira pausa da regra única (item 0.1.18)
    assert 2.9 < dormidas[1] <= 3.0  # o intervalo entre o primeiro e o segundo pedido
    cliente.pagina("publicacao", DIA, 8, 2)
    assert 2.9 < dormidas[2] <= 3.0


def test_cliente_204_vira_pagina_vazia_e_400_nao_repete():
    cliente = cliente_de(FonteFalsa([]))
    vazia = cliente.pagina("publicacao", DIA, 8, 1)
    assert (vazia.itens, vazia.total_paginas) == ([], 0)
    fonte = FonteFalsa([], falhas=[400, 400, 400])
    cliente = cliente_de(fonte)
    with pytest.raises(pncp.FonteFora, match="HTTP 400"):
        cliente.pagina("publicacao", DIA, 8, 1)
    assert len(fonte.urls) == 1


def test_cliente_desiste_depois_de_3_repeticoes():
    def cai(url: str) -> tuple[int, bytes]:
        raise ConnectionResetError("reset")

    cliente = pncp.Cliente(buscar=cai, dormir=lambda s: None, relogio=lambda: 0.0)
    with pytest.raises(pncp.FonteFora, match="ConnectionResetError"):
        cliente.pagina("publicacao", DIA, 8, 1)
    assert cliente.pedidos == 4  # a chamada e as 3 repetições (item 0.1.18)


# ---------- o cursor ----------

def test_primeira_leitura_traz_tudo_e_a_segunda_custa_um_pedido():
    fonte = FonteFalsa([compra(n) for n in range(120)])
    cliente = cliente_de(fonte)
    primeira = laco.ler_novos(cliente, "publicacao", DIA, 8, None)
    assert len(primeira["novos"]) == 120 and primeira["fim"]
    assert paginas_pedidas(fonte) == [(DIA, 1), (DIA, 3), (DIA, 2), (DIA, 1)] and primeira["paginas"] == 4
    assert primeira["cursor"]["pagina"] == 3 and len(primeira["cursor"]["vistos"]) == 20
    segunda = laco.ler_novos(cliente, "publicacao", DIA, 8, primeira["cursor"])
    assert segunda["novos"] == [] and segunda["paginas"] == 1
    assert segunda["cursor"] == primeira["cursor"]


def test_so_o_que_chegou_depois_e_novo_na_mesma_pagina_e_na_pagina_seguinte():
    fonte = FonteFalsa([compra(n) for n in range(120)])
    cliente = cliente_de(fonte)
    cursor = laco.ler_novos(cliente, "publicacao", DIA, 8, None)["cursor"]
    fonte.itens += [compra(n) for n in range(120, 165)]  # 30 fecham a página 3 e 15 abrem a 4
    lido = laco.ler_novos(cliente, "publicacao", DIA, 8, cursor)
    assert [i["objetoCompra"] for i in lido["novos"]] == [f"objeto {n}" for n in range(120, 165)]
    assert lido["paginas"] == 3 and lido["cursor"]["pagina"] == 4  # a 3, a 4 e a 3 de novo


def test_teto_de_paginas_para_a_leitura_e_a_rodada_seguinte_continua_sem_perder_nem_repetir():
    fonte = FonteFalsa([compra(n) for n in range(230)])
    cliente = cliente_de(fonte)
    vistos: list[str] = []
    cursor = None
    rodadas = 0
    while True:
        lido = laco.ler_novos(cliente, "publicacao", DIA, 8, cursor, paginas_max=2)
        vistos += [i["numeroControlePNCP"] for i in lido["novos"]]
        cursor = lido["cursor"]
        rodadas += 1
        if lido["fim"]:
            break
    assert rodadas == 4  # páginas 1-2, 2-3, 3-4, 4-5
    assert vistos == [compra(n)["numeroControlePNCP"] for n in range(230)]


def test_tempo_no_fim_para_depois_da_primeira_pagina():
    fonte = FonteFalsa([compra(n) for n in range(120)])
    lido = laco.ler_novos(cliente_de(fonte), "publicacao", DIA, 8, None, tem_tempo=lambda: False)
    assert lido["paginas"] == 1 and not lido["fim"] and len(lido["novos"]) == 50


def test_compra_alterada_vai_para_o_fim_e_conta_como_nova_uma_vez():
    fonte = FonteFalsa([compra(n) for n in range(120)])
    cliente = cliente_de(fonte)
    cursor = laco.ler_novos(cliente, "atualizacao", DIA, 8, None)["cursor"]
    alterada = fonte.itens.pop(10)  # a compra 10 foi alterada: sai do lugar e volta no fim, com hora nova
    alterada = {**alterada, "dataAtualizacaoGlobal": "2026-11-13T09:30:00", "dataPublicacaoPncp": "2026-11-13T09:30:00"}
    fonte.itens.append(alterada)
    lido = laco.ler_novos(cliente, "atualizacao", DIA, 8, cursor)
    assert [i["objetoCompra"] for i in lido["novos"]] == ["objeto 10"]
    de_novo = laco.ler_novos(cliente, "atualizacao", DIA, 8, lido["cursor"])
    assert de_novo["novos"] == []


def test_lista_que_andou_mais_de_uma_pagina_faz_a_leitura_recuar():
    fonte = FonteFalsa([compra(n) for n in range(120)])
    cliente = cliente_de(fonte)
    cursor = laco.ler_novos(cliente, "atualizacao", DIA, 8, None)["cursor"]
    alteradas = [fonte.itens.pop(0) for _ in range(80)]  # 80 compras do começo foram alteradas e foram para o fim
    for k, item in enumerate(alteradas):
        hora = f"2026-11-13T10:{k // 60:02d}:{k % 60:02d}"
        fonte.itens.append({**item, "dataAtualizacaoGlobal": hora, "dataPublicacaoPncp": hora})
    lido = laco.ler_novos(cliente, "atualizacao", DIA, 8, cursor)
    assert sorted(i["objetoCompra"] for i in lido["novos"]) == sorted(f"objeto {n}" for n in range(80))
    assert lido["fim"]


def test_cursor_depois_do_fim_da_lista_recua_em_vez_de_travar():
    fonte = FonteFalsa([compra(n) for n in range(120)])
    cliente = cliente_de(fonte)
    cursor = laco.ler_novos(cliente, "publicacao", DIA, 8, None)["cursor"]
    del fonte.itens[60:]  # a lista encolheu para 2 páginas e a página 3 do cursor passou a responder 204
    lido = laco.ler_novos(cliente, "publicacao", DIA, 8, cursor)
    assert lido["novos"] == [] and lido["cursor"]["pagina"] == 2 and lido["fim"]


def _lista_que_encolheu(sobram: int, novas: int) -> tuple[FonteFalsa, dict, list[str]]:
    """O dia lido até o fim em 25 páginas. Depois só sobram as últimas compras, e entram compras novas no fim."""
    fonte = FonteFalsa([compra(n) for n in range(1230)])
    cursor = laco.ler_novos(cliente_de(fonte), laco.ROTA_RESERVA, DIA, 8, None, paginas_max=30)["cursor"]
    assert cursor["pagina"] == 25
    del fonte.itens[:-sobram]  # as outras foram atualizadas no dia seguinte e saíram da lista deste dia
    fonte.itens += [compra(n) for n in range(1230, 1230 + novas)]
    fonte.urls.clear()
    return fonte, cursor, [f"objeto {n}" for n in range(1230, 1230 + novas)]


def test_lista_que_encolheu_mais_paginas_que_o_lote_pula_para_a_ultima_pagina():
    # O caso de 23/12/2026: o cursor na página 105 e a lista com 86, e as 10 páginas do lote vinham todas vazias.
    fonte, cursor, esperadas = _lista_que_encolheu(sobram=300, novas=70)
    lido = laco.ler_novos(cliente_de(fonte), laco.ROTA_RESERVA, DIA, 8, cursor, paginas_max=laco.LOTE_RESERVA, parcial=True)
    assert [i["objetoCompra"] for i in lido["novos"]] == esperadas
    assert (lido["total"], lido["fim"], lido["cursor"]["pagina"]) == (370, True, 8)
    assert lido["paginas"] == len(fonte.urls) <= 5  # a do cursor, a 1, a última e o recuo até o piso


def test_recuo_da_lista_que_encolheu_nao_pula_item_quando_passa_do_lote():
    fonte, cursor, esperadas = _lista_que_encolheu(sobram=100, novas=700)  # 14 páginas novas, mais que o lote de 10
    cliente, lidas = cliente_de(fonte), []
    for _ in range(20):
        lido = laco.ler_novos(cliente, laco.ROTA_RESERVA, DIA, 8, cursor, paginas_max=laco.LOTE_RESERVA, parcial=True)
        lidas += [i["objetoCompra"] for i in lido["novos"]]
        cursor = lido["cursor"]
        if lido["fim"]:
            break
    assert lidas == esperadas and lido["fim"]


def test_recuo_da_lista_que_encolheu_sem_tempo_guarda_a_pagina_em_que_parou():
    fonte, cursor, _ = _lista_que_encolheu(sobram=100, novas=700)
    lido = laco.ler_novos(cliente_de(fonte), laco.ROTA_RESERVA, DIA, 8, cursor, paginas_max=laco.LOTE_RESERVA,
                          tem_tempo=lambda: len(fonte.urls) < 6, parcial=True)
    assert (lido["novos"], lido["cursor"], lido["fim"], lido["total"]) == ([], {**cursor, "pagina": 13}, False, 800)


def test_recuo_sem_tempo_continua_na_leitura_seguinte_tambem_na_lista_que_cresceu():
    fonte = FonteFalsa([compra(n) for n in range(1230)])
    cursor = laco.ler_novos(cliente_de(fonte), laco.ROTA_RESERVA, DIA, 8, None, paginas_max=30)["cursor"]
    del fonte.itens[:700]
    fonte.itens += [compra(n) for n in range(1230, 2730)]  # 41 páginas, com o ponto lido na 11 e o cursor na 25
    fonte.urls.clear()
    lido = laco.ler_novos(cliente_de(fonte), laco.ROTA_RESERVA, DIA, 8, cursor, paginas_max=laco.LOTE_RESERVA,
                          tem_tempo=lambda: len(fonte.urls) < 12, parcial=True)
    assert (lido["novos"], lido["cursor"], lido["fim"], lido["total"]) == ([], {**cursor, "pagina": 14}, False, 2030)
    segue = laco.ler_novos(cliente_de(fonte), laco.ROTA_RESERVA, DIA, 8, lido["cursor"], paginas_max=laco.LOTE_RESERVA)
    assert segue["novos"][0]["objetoCompra"] == "objeto 1230" and paginas_pedidas(fonte)[12:15] == [(DIA, 14), (DIA, 13), (DIA, 12)]
    fonte.itens.clear()
    vazia = laco.ler_novos(cliente_de(fonte), laco.ROTA_RESERVA, DIA, 8, cursor, tem_tempo=lambda: False)
    assert (vazia["cursor"], vazia["fim"], vazia["total"]) == (cursor, False, None)  # a página 25 vazia não diz o total


def test_reserva_fecha_o_dia_que_encolheu_depois_da_chamada_da_noite(tmp_path):
    fonte = FonteFalsa([compra(n) for n in range(1230)])
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    cfg = laco.Config(paginas_max=250)
    noite, manha = datetime(2026, 11, 13, 22, 20), datetime(2026, 11, 14, 6, 0)
    laco.reconciliar(cfg, cliente_de(fonte), armazem, publicador, noite, registrar=lambda linha: None, hoje=True)
    del fonte.itens[:900]
    fonte.itens += [compra(n) for n in range(1230, 1240)]
    resultado = laco.reconciliar(cfg, cliente_de(fonte), armazem, publicador, manha, registrar=lambda linha: None)
    dia = resultado["modalidades"][0]["dias"][0]
    assert (dia["dia"], dia["itens"], dia["fim"], dia["erro"]) == (DIA, 10, True, None)
    assert (dia["no_portal"], dia["lidas"], dia["faltam"], dia["paginas"]) == (340, 340, 0, 7)  # a conta que fechou o dia
    assert laco.falha_da_reserva(resultado) is None


# ---------- o evento ----------

def test_aberta_e_so_a_compra_com_encerramento_no_futuro():
    assert evento.aberta(compra(1, encerra="2026-11-16T09:00:00"), AGORA)
    assert not evento.aberta(compra(2, encerra="2026-11-13T11:23:53"), AGORA)  # o caso real lido em 13/11/2026
    assert not evento.aberta(compra(3, encerra=None), AGORA)  # dispensa sem disputa
    assert not evento.aberta(compra(4, encerra="sem data"), AGORA)


def test_entrada_do_evento_leva_a_chave_e_o_orgao():
    lista = evento.entradas([compra(7, encerra="2026-11-16T09:00:00"), compra(8)], "carga-mapa", AGORA, "dataPublicacaoPncp")
    assert len(lista) == 1
    assert (lista[0]["EventBusName"], lista[0]["Source"], lista[0]["DetailType"]) == (
        "carga-mapa", "bringdata.carga_mapa", "compra.aberta")
    detalhe = json.loads(lista[0]["Detail"])
    assert detalhe["chave"] == "00000000000007-1-000001/2026|2026-11-13T08:00:07"
    assert (detalhe["uf"], detalhe["ibge"], detalhe["cnpj_orgao"]) == ("MG", "3101607", "00000000000007")
    assert detalhe["encerra_em"] == "2026-11-16T09:00:00"


def test_publicar_manda_em_lotes_de_10_e_conta_a_recusa():
    class Barramento:
        def __init__(self):
            self.lotes = []

        def put_events(self, Entries):
            self.lotes.append(len(Entries))
            return {"FailedEntryCount": 1 if len(self.lotes) == 3 else 0}

    barramento = Barramento()
    resultado = evento.publicar(barramento, [{"Detail": "{}"}] * 25)
    assert barramento.lotes == [10, 10, 5]
    assert resultado == {"enviados": 24, "falhas": 1}


# ---------- a rodada ----------

def test_rodada_guarda_o_bruto_com_a_data_publica_so_as_abertas_e_grava_o_cursor(tmp_path):
    itens = [compra(n, encerra="2026-11-16T09:00:00" if n % 3 == 0 else None) for n in range(60)]
    fonte = FonteFalsa(itens)
    armazem = arm.ArmazemPasta(tmp_path)
    publicador = evento.PublicadorMemoria()
    linhas: list[str] = []
    cfg = laco.Config(barramento="carga-mapa")
    resultado = laco.rodar(cfg, cliente_de(fonte), armazem, publicador, AGORA, registrar=linhas.append)
    resumo = resultado["modalidades"][0]
    assert (resumo["novos"], resumo["abertas"], resumo["eventos"], resumo["falhas"]) == (60, 20, 20, 0)
    assert resumo["atraso_fonte_s"] == int((AGORA - datetime(2026, 11, 13, 8, 0, 59)).total_seconds())
    brutos = sorted(p.relative_to(tmp_path).as_posix() for p in (tmp_path / "bruto").rglob("*.json"))
    assert brutos == ["bruto/pncp/publicacao/dt=2026-11-13/modalidade=8/20261113T123000_p0002.json"]
    pacote = json.loads((tmp_path / brutos[0]).read_text(encoding="utf-8"))
    assert len(pacote["itens"]) == 60 and pacote["itens"][0] == itens[0]  # o item vai para o bruto como veio
    assert arm.ler_json(armazem, "estado/pncp_publicacao_8.json")["pagina"] == 2
    assert json.loads(linhas[0])["laco"] == "pncp"

    de_novo = laco.rodar(cfg, cliente_de(fonte), armazem, publicador, AGORA, registrar=linhas.append)
    assert de_novo["modalidades"][0]["novos"] == 0 and len(publicador.entradas) == 20
    assert len(list((tmp_path / "bruto").rglob("*.json"))) == 1


def test_pncp_fora_nao_mexe_no_cursor_e_vira_erro(tmp_path):
    fonte = FonteFalsa([compra(n) for n in range(10)])
    armazem = arm.ArmazemPasta(tmp_path)
    cfg = laco.Config()
    laco.rodar(cfg, cliente_de(fonte), armazem, evento.PublicadorMemoria(), AGORA, registrar=lambda s: None)
    antes = arm.ler_json(armazem, "estado/pncp_publicacao_8.json")
    fonte.itens += [compra(n) for n in range(10, 20)]
    fonte.falhas = [500] * 4
    resultado = laco.rodar(cfg, cliente_de(fonte), armazem, evento.PublicadorMemoria(), AGORA, registrar=lambda s: None)
    assert resultado["modalidades"] == [] and "HTTP 500" in resultado["erros"][0]
    depois = arm.ler_json(armazem, "estado/pncp_publicacao_8.json")
    assert list(depois.pop("recusados")) == [DIA] and depois == antes      # só entra a marca do dia que não veio (carga_mapa/recusa_do_portal.py)


class FonteSemUmDia(FonteFalsa):
    """O Portal que responde 503 na lista de um dia e entrega as dos outros."""

    def __init__(self, itens: list[dict], dia: str) -> None:
        super().__init__(itens)
        self.dia = dia

    def __call__(self, url: str) -> tuple[int, bytes]:
        return (503, b"") if f"dataInicial={self.dia}&" in url else super().__call__(url)


def test_o_dia_aberto_recusado_de_novo_deixa_ler_os_outros_e_continua_no_erro_da_rodada(tmp_path):
    """O erro da rodada é o que acende o alarme do leitor. Sem ele, o dia de hoje podia ficar sem leitura por horas com tudo verde."""
    fonte = FonteSemUmDia([{**compra(1), "dataPublicacaoPncp": "2026-11-12T08:00:00"}], DIA)
    armazem, rodadas = arm.ArmazemPasta(tmp_path), []
    for minutos in (0, 15, 30):
        rodadas.append(laco.rodar(laco.Config(), cliente_de(fonte), armazem, evento.PublicadorMemoria(), AGORA + timedelta(minutes=minutos), registrar=lambda s: None))
    assert rodadas[0]["modalidades"] == []                              # a primeira recusa para a rodada
    assert rodadas[1]["modalidades"][0]["dias"] == ["20261112", "20261111"] and rodadas[1]["modalidades"][0]["novos"] == 1
    assert all(len(r["erros"]) == 1 and f"dia {DIA}" in r["erros"][0] and "HTTP 503" in r["erros"][0] for r in rodadas)


def test_queda_antes_do_cursor_repete_o_evento_em_vez_de_perder(tmp_path):
    class Cai:
        def put_events(self, Entries):
            raise RuntimeError("barramento fora")

    fonte = FonteFalsa([compra(n, encerra="2026-11-16T09:00:00") for n in range(5)])
    armazem = arm.ArmazemPasta(tmp_path)
    cfg = laco.Config()
    with pytest.raises(RuntimeError, match="barramento fora"):
        laco.rodar(cfg, cliente_de(fonte), armazem, Cai(), AGORA, registrar=lambda s: None)
    assert armazem.ler("estado/pncp_publicacao_8.json") is None  # o cursor não andou
    publicador = evento.PublicadorMemoria()
    laco.rodar(cfg, cliente_de(fonte), armazem, publicador, AGORA, registrar=lambda s: None)
    assert len(publicador.entradas) == 5


def test_virada_do_dia_le_o_comeco_de_hoje_e_o_fim_de_ontem_na_mesma_rodada(tmp_path):
    ontem = [compra(n, hora=f"2026-11-12T23:{n:02d}:00") for n in range(10)]
    fonte = FonteFalsa(list(ontem))
    armazem = arm.ArmazemPasta(tmp_path)
    cfg = laco.Config()
    laco.rodar(cfg, cliente_de(fonte), armazem, evento.PublicadorMemoria(), datetime(2026, 11, 12, 23, 55), registrar=lambda s: None)
    fonte.itens.append(compra(10, hora="2026-11-12T23:58:00", encerra="2026-11-17T09:00:00"))  # entrou depois da leitura
    fonte.itens.append(compra(11, hora="2026-11-13T00:01:00", encerra="2026-11-17T09:00:00"))
    publicador = evento.PublicadorMemoria()
    resultado = laco.rodar(cfg, cliente_de(fonte), armazem, publicador, datetime(2026, 11, 13, 0, 2), registrar=lambda s: None)
    assert resultado["modalidades"][0]["novos"] == 2
    chaves = sorted(json.loads(e["Detail"])["publicada_em"] for e in publicador.entradas)
    assert chaves == ["2026-11-12T23:58:00", "2026-11-13T00:01:00"]
    estado = arm.ler_json(armazem, "estado/pncp_publicacao_8.json")
    assert estado["dia"] == "20261113" and estado["abertos"]["20261112"]["dia"] == "20261112"  # ontem não fecha


def test_ontem_e_anteontem_continuam_abertos_e_o_que_o_pncp_entrega_depois_da_meia_noite_entra(tmp_path):
    fonte = FonteFalsa([compra(n, hora=f"2026-11-12T10:{n:02d}:00") for n in range(10)])
    armazem = arm.ArmazemPasta(tmp_path)
    novos: list[int] = []

    def roda(quando: datetime) -> dict:
        resumo = laco.rodar(laco.Config(), cliente_de(fonte), armazem, evento.PublicadorMemoria(), quando,
                            registrar=lambda s: None)["modalidades"][0]
        novos.append(resumo["novos"])
        return resumo

    roda(datetime(2026, 11, 12, 23, 55))
    primeira = roda(datetime(2026, 11, 13, 0, 8))  # a primeira rodada do dia 13 não fecha o dia 12
    assert primeira["dias"] == ["20261113", "20261112", "20261111"] and primeira["novos"] == 0
    # o PNCP entrega o fim da lista do dia 12 de madrugada, e mais um pedaço só no dia 14
    fonte.itens += [compra(n, hora=f"2026-11-12T17:{n:02d}:00") for n in range(10, 25)]
    assert roda(datetime(2026, 11, 13, 3, 8))["novos"] == 15
    fonte.itens += [compra(n, hora=f"2026-11-12T18:{n:02d}:00") for n in range(25, 30)]
    assert roda(datetime(2026, 11, 14, 9, 8))["novos"] == 5  # o dia 12 é anteontem e ainda está aberto
    fonte.itens.append(compra(30, hora="2026-11-12T19:00:00"))
    fora = roda(datetime(2026, 11, 15, 9, 8))  # no dia 15 o dia 12 saiu da janela de 2 dias
    assert fora["dias"] == ["20261115", "20261114", "20261113"] and fora["novos"] == 0
    assert sum(novos) == 30  # nenhuma compra perdida nem repetida enquanto o dia esteve aberto
    assert sorted(arm.ler_json(armazem, "estado/pncp_publicacao_8.json")["abertos"]) == ["20261113", "20261114"]


def test_teto_de_paginas_serve_hoje_primeiro_e_o_dia_aberto_continua_na_rodada_seguinte(tmp_path):
    ontem = [compra(n, hora=f"2026-11-12T{9 + n // 60:02d}:{n % 60:02d}:00") for n in range(120)]
    hoje = [compra(1000 + n, hora=f"2026-11-13T08:{n:02d}:00") for n in range(60)]
    fonte = FonteFalsa(ontem + hoje)
    armazem = arm.ArmazemPasta(tmp_path)
    cfg = laco.Config(paginas_max=4)

    def roda() -> dict:
        return laco.rodar(cfg, cliente_de(fonte), armazem, evento.PublicadorMemoria(), AGORA,
                          registrar=lambda s: None)["modalidades"][0]

    primeira = roda()  # 2 páginas de hoje, com a 1 relida, e 1 de ontem, que não tinha cursor e começa da página 1
    assert (primeira["dias"], primeira["paginas"], primeira["novos"], primeira["fim"]) == (
        ["20261113", "20261112"], 4, 110, False)
    segunda = roda()  # 1 página de hoje, sem nada novo, e a 2 de ontem, com a 1 relida
    assert (segunda["novos"], segunda["fim"]) == (50, False)
    terceira = roda()  # ontem acaba e o teto chega antes de anteontem
    assert (terceira["dias"], terceira["novos"], terceira["fim"]) == (["20261113", "20261112"], 20, False)
    quarta = roda()
    assert (quarta["dias"], quarta["novos"], quarta["fim"]) == (["20261113", "20261112", "20261111"], 0, True)


def test_estado_antigo_de_um_cursor_so_continua_valendo_na_primeira_rodada_da_versao_nova(tmp_path):
    fonte = FonteFalsa([compra(n, hora=f"2026-11-12T10:{n:02d}:00") for n in range(10)])
    armazem = arm.ArmazemPasta(tmp_path)
    antigo = laco.ler_novos(cliente_de(fonte), "publicacao", "20261112", 8, None)["cursor"]
    arm.gravar_json(armazem, "estado/pncp_publicacao_8.json", antigo)  # o estado da versão anterior: um cursor só
    fonte.itens.append(compra(10, hora="2026-11-12T17:00:00"))
    resumo = laco.rodar(laco.Config(), cliente_de(fonte), armazem, evento.PublicadorMemoria(), AGORA,
                        registrar=lambda s: None)["modalidades"][0]
    assert resumo["novos"] == 1  # só a compra que entrou depois, sem reler as 10 que o cursor já cobria
    estado = arm.ler_json(armazem, "estado/pncp_publicacao_8.json")
    assert estado["dia"] == DIA and estado["abertos"]["20261112"]["vistos"][-1][1] == "2026-11-12T17:00:00"


# ---------- a reserva diária com cursor (09/12/2026) ----------

ONTEM = "20261112"  # o dia que a chamada do relógio lê, com AGORA em 13/11/2026
CHAVE_RESERVA = "estado/pncp_reserva_atualizacao_8.json"


def compras_do_dia(dia_iso: str, quantas: int, abertas: int = 0) -> list[dict]:
    """As compras alteradas num dia, em ordem crescente de hora. As primeiras ainda aceitam proposta."""
    return [compra(n, hora=f"{dia_iso}T{8 + n // 3600:02d}:{n // 60 % 60:02d}:{n % 60:02d}",
                   encerra="2026-11-20T09:00:00" if n < abertas else None) for n in range(quantas)]


class FonteQueCai(FonteFalsa):
    """O Portal que responde 503 nas páginas marcadas, até o teste tirar a marca."""

    def __init__(self, itens: list[dict], fora: set[int]) -> None:
        super().__init__(itens)
        self.fora = set(fora)

    def __call__(self, url: str) -> tuple[int, bytes]:
        pagina = int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["pagina"][0])
        if pagina in self.fora:
            self.urls.append(url)
            return 503, b""
        return super().__call__(url)


def paginas_pedidas(fonte: FonteFalsa, desde: int = 0) -> list[tuple[str, int]]:
    consultas = [urllib.parse.parse_qs(urllib.parse.urlsplit(url).query) for url in fonte.urls[desde:]]
    return [(c["dataInicial"][0], int(c["pagina"][0])) for c in consultas]


def chaves_dos_eventos(publicador: evento.PublicadorMemoria) -> list[str]:
    return [json.loads(entrada["Detail"])["chave"] for entrada in publicador.entradas]


MANHA = datetime(2026, 11, 13, 6, 0, 0)  # a primeira chamada do dia, antes da hora em que o dia aberto vira erro


def reserva(fonte, armazem, publicador, dia=None, paginas_max=250, tem_tempo=lambda: True, agora=MANHA):
    resultado = laco.reconciliar(laco.Config(paginas_max=paginas_max), cliente_de(fonte), armazem, publicador, agora,
                                 dia, tem_tempo=tem_tempo, registrar=lambda s: None)
    return resultado, resultado["modalidades"][0]


def em_aberto(resumo: dict) -> list[tuple]:
    """Os dias que a chamada deixou abertos: o dia, a página em que parou, o tamanho da lista e quantas compras faltam."""
    return [(d["dia"], d["pagina"], d["total_paginas"], d["faltam"]) for d in resumo["faltam"]]


def test_reserva_retoma_do_meio_sem_voltar_a_primeira_pagina_e_sem_repetir_evento(tmp_path):
    fonte = FonteFalsa(compras_do_dia("2026-11-12", 230, abertas=230))  # 5 páginas, e toda compra ainda aceita proposta
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    resultado, primeira = reserva(fonte, armazem, publicador, dia=ONTEM, paginas_max=4)
    assert paginas_pedidas(fonte) == [(ONTEM, 1), (ONTEM, 5), (ONTEM, 4), (ONTEM, 3)]  # a 1 diz o total, e a leitura desce
    assert em_aberto(primeira) == [(ONTEM, 2, 5, 50)] and primeira["fim"] is False
    assert primeira["faltam"][0]["motivo"] == "a passada parou na pagina 2 de 5"
    assert laco.falha_da_reserva(resultado) is None  # avançou sem fechar o dia: a chamada termina sem erro
    antes = len(fonte.urls)
    resultado, segunda = reserva(fonte, armazem, publicador, dia=ONTEM, paginas_max=4)
    assert paginas_pedidas(fonte, antes) == [(ONTEM, 2)] and segunda["fim"] is True
    chaves = chaves_dos_eventos(publicador)
    assert len(chaves) == 230 and len(set(chaves)) == 230  # cada compra aberta virou evento uma vez só
    assert (primeira["eventos"], segunda["eventos"]) == (180, 50)
    guardado = arm.ler_json(armazem, CHAVE_RESERVA)
    assert guardado["fechados"] == {"2026-11-12": "2026-11-13T06:00:00"}
    assert guardado["contas"] == {"2026-11-12": {"passadas": 1, "no_portal": 230, "lidas": 230, "faltam": 0}}
    assert guardado["cursores"] == guardado["passadas"] == guardado["gravadas"] == {}
    assert len(list((tmp_path / "bruto/pncp/atualizacao_dia/dt=2026-11-12/modalidade=8").glob("*.json"))) == 2
    assert armazem.ler("estado/pncp_atualizacao_8.json") is None  # a reserva não mexe no cursor do laço


def test_reserva_do_relogio_fecha_o_dia_em_duas_chamadas_e_a_terceira_nao_tem_nada_a_fazer(tmp_path, monkeypatch):
    monkeypatch.setattr(laco, "LOTE_RESERVA", 2)
    fonte = FonteFalsa(compras_do_dia("2026-11-12", 180, abertas=7))  # 4 páginas
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    resultado, primeira = reserva(fonte, armazem, publicador, tem_tempo=lambda: len(fonte.urls) < 3)  # o tempo acaba
    assert em_aberto(primeira) == [(ONTEM, 2, 4, 50)] and primeira["sem_avanco"] == []
    assert primeira["fim"] is False and laco.falha_da_reserva(resultado) is None
    resultado, segunda = reserva(fonte, armazem, publicador)
    assert (segunda["fim"], segunda["faltam"], segunda["dias"][0]["da_pagina"]) == (True, [], 2)
    assert primeira["itens"] + segunda["itens"] == 180
    assert len(publicador.entradas) == 7 and len(set(chaves_dos_eventos(publicador))) == 7
    antes = len(fonte.urls)
    resultado, terceira = reserva(fonte, armazem, publicador)
    assert terceira["nada_a_fazer"] is True and terceira["dias"] == [] and len(fonte.urls) == antes
    assert laco.falha_da_reserva(resultado) is None


def test_reserva_pedida_para_um_dia_ja_fechado_nao_le_o_portal_de_novo(tmp_path):
    fonte = FonteFalsa(compras_do_dia("2026-11-12", 70, abertas=4))
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    _, primeira = reserva(fonte, armazem, publicador, dia=ONTEM)
    assert (primeira["itens"], primeira["abertas"], primeira["eventos"], primeira["fim"]) == (70, 4, 4, True)
    antes = len(fonte.urls)
    _, segunda = reserva(fonte, armazem, publicador, dia=ONTEM)
    assert segunda["nada_a_fazer"] is True and len(fonte.urls) == antes and len(publicador.entradas) == 4


def test_reserva_guarda_o_que_leu_quando_o_portal_cai_no_meio_e_so_vira_erro_sem_avanco(tmp_path, monkeypatch):
    monkeypatch.setattr(laco, "LOTE_RESERVA", 2)
    fonte = FonteQueCai(compras_do_dia("2026-11-12", 230, abertas=230), fora={4})
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    resultado, primeira = reserva(fonte, armazem, publicador)
    assert (em_aberto(primeira), primeira["itens"], primeira["sem_avanco"]) == ([(ONTEM, 4, 5, 150)], 80, [])
    assert "pagina 4" in primeira["dias"][0]["erro"] and laco.falha_da_reserva(resultado) is None
    resultado, segunda = reserva(fonte, armazem, publicador)  # o Portal continua fora: a chamada não anda nada
    assert (segunda["sem_avanco"], segunda["itens"], segunda["faltam"][0]["pagina"]) == ([ONTEM], 0, 4)
    assert "sem avanco" in laco.falha_da_reserva(resultado) and "pagina 4" in laco.falha_da_reserva(resultado)
    fonte.fora.clear()
    resultado, terceira = reserva(fonte, armazem, publicador)
    assert (terceira["fim"], terceira["itens"]) == (True, 150)
    chaves = chaves_dos_eventos(publicador)
    assert len(chaves) == 230 and len(set(chaves)) == 230  # a retomada depois da queda não repetiu evento


def test_reserva_do_relogio_retoma_o_dia_que_ficou_para_tras_antes_de_ontem(tmp_path):
    fonte = FonteFalsa(compras_do_dia("2026-11-10", 60, abertas=60) + compras_do_dia("2026-11-11", 120, abertas=3)
                       + compras_do_dia("2026-11-12", 60, abertas=2))
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    _, pedida = reserva(fonte, armazem, publicador, dia="20261111", paginas_max=2)  # o dia 11 para na página 2 de 3
    assert em_aberto(pedida) == [("20261111", 2, 3, 50)]
    antes = len(fonte.urls)
    resultado, relogio = reserva(fonte, armazem, publicador)
    assert paginas_pedidas(fonte, antes) == [("20261111", 2), ("20261112", 1), ("20261112", 2)]
    assert [d["dia"] for d in relogio["dias"]] == ["20261111", "20261112"] and relogio["fim"] is True
    assert len(publicador.entradas) == 5  # o dia 10, anterior ao primeiro que o estado conhece, não entra sozinho
    assert laco.falha_da_reserva(resultado) is None


def test_reserva_recusa_dia_fora_da_janela_e_nao_le_junto_com_outra_chamada(tmp_path):
    fonte = FonteFalsa(compras_do_dia("2026-11-12", 60))
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    for fora in ("20261113", "20261105"):  # hoje ainda não fechou, e o dia 5 saiu da janela de 7 dias
        with pytest.raises(ValueError):
            reserva(fonte, armazem, publicador, dia=fora)
    arm.gravar_json(armazem, CHAVE_RESERVA, {"cursores": {}, "fechados": {}, "ocupada_ate": "2026-11-13T06:10:00"})
    resultado, ocupada = reserva(fonte, armazem, publicador)
    assert ocupada["ocupada_ate"] == "2026-11-13T06:10:00" and fonte.urls == []
    assert laco.falha_da_reserva(resultado) is None
    arm.gravar_json(armazem, CHAVE_RESERVA, {"cursores": {}, "fechados": {}, "ocupada_ate": "2026-11-13T05:50:00"})
    _, livre = reserva(fonte, armazem, publicador)  # a vez venceu: a chamada que morreu não segura a seguinte
    assert livre["fim"] is True and "ocupada_ate" not in arm.ler_json(armazem, CHAVE_RESERVA)


def test_falha_da_reserva_conta_o_evento_que_o_barramento_recusou():
    resultado = {"modalidades": [{"modalidade": 8, "sem_avanco": [], "falhas": 2, "dias": []}]}
    assert laco.falha_da_reserva(resultado) == "modalidade 8: o barramento recusou 2 eventos"


def _chamada_da_reserva(fonte, armazem, publicador, quando: str, hoje: bool = False,
                        tem_tempo=lambda: True) -> tuple[dict, dict]:
    """Uma chamada da reserva na hora dada. Com hoje, é a da noite, que lê o próprio dia e não o fecha."""
    resultado = laco.reconciliar(laco.Config(paginas_max=250), cliente_de(fonte), armazem, publicador,
                                 datetime.fromisoformat(quando), tem_tempo=tem_tempo, registrar=lambda s: None, hoje=hoje)
    return resultado, resultado["modalidades"][0]


def test_reserva_fecha_o_dia_cuja_lista_esvaziou_e_nenhuma_chamada_vira_erro(tmp_path):
    # O caso de 24/12/2026: o leilão presencial tinha uma compra na lista de 23/12, lida na chamada das 16:20. O órgão a
    # atualizou de novo às 03:26 do dia seguinte, e ela passou para a lista do dia novo. A de 23/12 ficou vazia, e as 12
    # chamadas da manhã terminaram com erro. A pergunta dos dois dias juntos começa no dia novo, e isso prova o dia vazio.
    fonte = FonteFalsa([compra(1)])
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    _, noite = _chamada_da_reserva(fonte, armazem, publicador, "2026-11-13T22:20:00", hoje=True)
    assert (noite["itens"], noite["fim"]) == (1, True)
    fonte.itens = [compra(1, hora="2026-11-14T03:26:07")]
    resultado, manha = _chamada_da_reserva(fonte, armazem, publicador, "2026-11-14T06:00:00")
    assert laco.falha_da_reserva(resultado) is None
    assert (manha["fim"], manha["faltam"], manha["dias"][0]["total_paginas"]) == (True, [], 0)
    antes = len(fonte.urls)
    _, depois = _chamada_da_reserva(fonte, armazem, publicador, "2026-11-14T06:20:00")
    assert depois["nada_a_fazer"] is True and len(fonte.urls) == antes


def test_a_lista_vazia_que_o_portal_nao_prova_so_fecha_o_dia_com_duas_chamadas_separadas_por_horas(tmp_path):
    # A compra mudou de modalidade e saiu das duas listas: a pergunta dos dois dias juntos também vem vazia.
    fonte = FonteFalsa([compra(1)])
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    _chamada_da_reserva(fonte, armazem, publicador, "2026-11-13T22:20:00", hoje=True)
    fonte.itens.clear()
    for hora in ("06:00", "06:20", "06:40", "07:20", "07:40"):  # uma falha do Portal pode durar várias chamadas seguidas
        resultado, manha = _chamada_da_reserva(fonte, armazem, publicador, f"2026-11-14T{hora}:00")
        assert laco.falha_da_reserva(resultado) is None and (manha["fim"], manha["sem_avanco"]) == (False, [])
        assert manha["faltam"][0]["motivo"].startswith("a lista veio vazia sem prova")
    resultado, manha = _chamada_da_reserva(fonte, armazem, publicador, "2026-11-14T08:20:00")
    assert laco.falha_da_reserva(resultado) is None and manha["fim"] is True
    assert arm.ler_json(armazem, CHAVE_RESERVA)["fechados"] == {"2026-11-13": "2026-11-14T08:20:00"}


def test_a_lista_vazia_que_aguarda_a_segunda_olhada_nao_vira_erro_das_10h(tmp_path):
    # Numa manhã com o Portal a 27 s por página, como a de 10/12/2026, a primeira olhada nas listas pequenas sai depois das 10h.
    resultado, manha = _chamada_da_reserva(FonteFalsa([]), arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria(), "2026-11-14T10:40:00")
    assert laco.falha_da_reserva(resultado) is None and manha["fim"] is False
    assert manha["faltam"][0]["motivo"].startswith("a lista veio vazia sem prova")


def test_chamada_da_noite_que_acha_a_lista_vazia_nao_vira_erro_e_a_da_manha_le_o_que_chegou_depois(tmp_path):
    # O caso de 23/12/2026: a compra lida às 16:20 mudou de modalidade no mesmo dia e saiu da lista, que veio vazia às
    # 18:20, às 20:20 e às 22:20. As quatro compras seguintes só apareceram de madrugada.
    fonte = FonteFalsa([compra(1)])
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    _chamada_da_reserva(fonte, armazem, publicador, "2026-11-13T16:20:00", hoje=True)
    fonte.itens.clear()
    for hora in ("18:20:00", "20:20:00", "22:20:00"):
        resultado, noite = _chamada_da_reserva(fonte, armazem, publicador, f"2026-11-13T{hora}", hoje=True)
        assert laco.falha_da_reserva(resultado) is None and (noite["fim"], noite["itens"]) == (True, 0)
    fonte.itens += [compra(n) for n in range(2, 6)]
    resultado, manha = _chamada_da_reserva(fonte, armazem, publicador, "2026-11-14T06:00:00")
    assert laco.falha_da_reserva(resultado) is None and (manha["itens"], manha["fim"]) == (4, True)


def test_lista_que_volta_a_ter_compra_depois_de_vir_vazia_uma_vez_e_lida_antes_de_o_dia_fechar(tmp_path):
    fonte = FonteFalsa([compra(1)])
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    _chamada_da_reserva(fonte, armazem, publicador, "2026-11-13T22:20:00", hoje=True)
    guardadas, fonte.itens = fonte.itens, []
    _, vazia = _chamada_da_reserva(fonte, armazem, publicador, "2026-11-14T06:00:00")
    assert em_aberto(vazia) == [(DIA, 0, 0, 0)] and vazia["fim"] is False
    fonte.itens = [*guardadas, compra(2)]
    _, cheia = _chamada_da_reserva(fonte, armazem, publicador, "2026-11-14T06:20:00")
    assert (cheia["itens"], cheia["fim"]) == (1, True)  # só a compra nova, e o dia fecha


def test_lista_de_mais_de_uma_pagina_que_volta_vazia_continua_sendo_erro(tmp_path):
    # Mais de 50 compras atualizadas todas de novo em poucas horas é defeito do Portal, e o alarme tem de contar.
    fonte = FonteFalsa([compra(n) for n in range(1230)])
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    _chamada_da_reserva(fonte, armazem, publicador, "2026-11-13T22:20:00", hoje=True)
    fonte.itens.clear()
    fonte.urls.clear()
    for hora in ("06:00:00", "06:20:00"):
        resultado, manha = _chamada_da_reserva(fonte, armazem, publicador, f"2026-11-14T{hora}")
        assert manha["sem_avanco"] == [DIA] and "pagina vazia" in laco.falha_da_reserva(resultado)
    assert paginas_pedidas(fonte) == [(DIA, 1), (DIA, 1)] * 2  # a página 1 e a pergunta dos dois dias juntos, também vazia


@pytest.mark.parametrize("parou_por", ["queda", "tempo"])
def test_leitura_parada_na_pagina_1_de_uma_lista_maior_nao_fecha_o_dia_com_a_lista_vindo_vazia(tmp_path, parou_por):
    # A lista tem 120 compras em 3 páginas, e a chamada das 06:00 só leu a página 1. As respostas vazias das 06:20 e das 06:40
    # são defeito do Portal, porque 50 compras lidas dizem que a lista pode ter mais de uma página.
    fonte = FonteQueCai([compra(n) for n in range(120)], fora={2, 3} if parou_por == "queda" else set())
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    tem_tempo = (lambda: True) if parou_por == "queda" else (lambda: not fonte.urls)
    _, primeira = _chamada_da_reserva(fonte, armazem, publicador, "2026-11-14T06:00:00", tem_tempo=tem_tempo)
    assert (primeira["itens"], em_aberto(primeira)) == (50, [(DIA, 3, 3, 70)])
    fonte.fora.clear()
    guardadas, fonte.itens = fonte.itens, []
    for hora in ("06:20:00", "06:40:00"):
        resultado, vazia = _chamada_da_reserva(fonte, armazem, publicador, f"2026-11-14T{hora}")
        assert vazia["sem_avanco"] == [DIA] and "pagina vazia" in laco.falha_da_reserva(resultado)
    fonte.itens = guardadas
    resultado, cheia = _chamada_da_reserva(fonte, armazem, publicador, "2026-11-14T07:20:00")
    assert laco.falha_da_reserva(resultado) is None and (cheia["itens"], cheia["fim"]) == (70, True)


@pytest.mark.parametrize("da_noite", [1830, 1850])  # com 1850 a última compra lida fecha a página 16, que fica sem compra nova
def test_reserva_nao_pula_compra_quando_a_lista_cresce_e_o_ponto_lido_recua_mais_que_o_lote(tmp_path, da_noite):
    # O caso de 24/12/2026, na dispensa: a noite parou na página 37, com o Portal atrasado, e de manhã a lista tinha 71
    # páginas. O ponto lido estava na 16, o recuo parou na 28, no teto do lote, e o dia fechou sem as compras das 10:20
    # às 11:50.
    def do_dia(de: int, ate: int) -> list[dict]:
        return [compra(n, hora=f"2026-11-13T{n // 3600:02d}:{n // 60 % 60:02d}:{n % 60:02d}") for n in range(de, ate)]

    fonte = FonteFalsa(do_dia(0, da_noite))
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    _, noite = _chamada_da_reserva(fonte, armazem, publicador, "2026-11-13T22:20:00", hoje=True)
    assert noite["dias"][0]["pagina"] == 37
    del fonte.itens[:1050]  # atualizadas de novo depois da meia-noite
    fonte.itens += do_dia(da_noite, 4600)
    antes = len(fonte.urls)
    resultado, manha = _chamada_da_reserva(fonte, armazem, publicador, "2026-11-14T06:00:00")
    lidas = [item["objetoCompra"] for arquivo in sorted((tmp_path / "bruto").rglob("20261114T*.json"))
             for item in json.loads(arquivo.read_text(encoding="utf-8"))["itens"]]
    assert sorted(lidas) == sorted(f"objeto {n}" for n in range(da_noite, 4600))  # todas as novas, uma vez cada
    assert (manha["itens"], manha["dias"][0]["lidas"], manha["fim"]) == (4600 - da_noite, 3550, True)
    assert laco.falha_da_reserva(resultado) is None
    # a manhã lê a lista inteira, da última página à primeira, com um pedido por página
    assert [pagina for _, pagina in paginas_pedidas(fonte, antes)] == [1, *range(71, 1, -1)]


# ---------- a lista que muda enquanto é lida, e a resposta vazia no meio dela (24/12/2026) ----------


class FonteQueAnda(FonteFalsa):
    """A lista que muda entre um pedido e outro: mexe roda depois de cada resposta. Uma página em `vazias` vem vazia uma vez."""

    def __init__(self, itens: list[dict], mexe=lambda fonte: None, vazias: set[int] = frozenset()) -> None:
        super().__init__(itens)
        self.mexe, self.vazias = mexe, set(vazias)

    def __call__(self, url: str) -> tuple[int, bytes]:
        pagina = int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["pagina"][0])
        if pagina in self.vazias:
            self.vazias.discard(pagina)
            self.urls.append(url)
            return 204, b""
        resposta = super().__call__(url)
        self.mexe(self)
        return resposta


def _do_bruto(pasta: Path) -> list[dict]:
    """Os itens de todos os arquivos brutos que a leitura guardou."""
    return [item for arquivo in pasta.rglob("*_p*.json") for item in json.loads(arquivo.read_text(encoding="utf-8"))["itens"]]


def _faltam(fonte: FonteFalsa, lidas: list[dict], campo: str) -> list[str]:
    """As compras que estão na lista e não foram lidas com a hora de agora."""
    tem = {(item["numeroControlePNCP"], item[campo]) for item in lidas}
    return [item["objetoCompra"] for item in fonte.itens if (item["numeroControlePNCP"], item[campo]) not in tem]


@pytest.mark.parametrize("rota", ["atualizacao", "publicacao"])
def test_a_compra_que_sai_da_lista_durante_a_leitura_nao_faz_outra_ser_pulada(rota):
    # O caso de 23/12/2026, às 20:20: uma compra já lida mudou de hora entre a página 24 e a 25, a primeira da 25 passou para
    # a 24, e a rotina não a leu. A reserva lê por atualização, e os outros leitores de compra leem por publicação.
    fonte = FonteQueAnda([compra(n) for n in range(1230)], mexe=lambda f: f.itens.pop(0))
    lidas, cursor = [], None
    for _ in range(20):
        lido = laco.ler_novos(cliente_de(fonte), rota, DIA, 8, cursor, paginas_max=laco.LOTE_RESERVA)
        lidas, cursor = lidas + lido["novos"], lido["cursor"]
        if lido["fim"]:
            break
    assert lido["fim"] and _faltam(fonte, lidas, pncp.CAMPO_HORA[rota]) == []


def test_noites_sorteadas_com_a_lista_mudando_durante_a_leitura_nao_deixam_compra_sem_ler(tmp_path):
    # A mesma simulação que mediu o defeito: em 2.000 noites a leitura página por página deixava 15.175 compras sem ler.
    def hora(n: int) -> str:
        return f"2026-11-13T{n // 3600:02d}:{n // 60 % 60:02d}:{n % 60:02d}"

    for noite in range(25):
        sorteio, armazem = random.Random(noite), arm.ArmazemPasta(tmp_path / str(noite))
        proxima, de_madrugada = [sorteio.randrange(60, 1500)], [False]

        def mexe(fonte: FonteFalsa) -> None:
            if fonte.itens and sorteio.random() < 0.6:
                sai = fonte.itens.pop(sorteio.randrange(len(fonte.itens)))
                if not de_madrugada[0]:  # no mesmo dia a compra atualizada volta no fim da lista, e depois da meia-noite não volta
                    fonte.itens.append({**sai, "dataAtualizacaoGlobal": hora(proxima[0])})
                    proxima[0] += 1

        fonte = FonteQueAnda([compra(n, hora=hora(n)) for n in range(proxima[0])], mexe)
        for quando in ("16:20", "18:20", "20:20", "22:20"):
            _chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), f"2026-11-13T{quando}:00", hoje=True)
            chegaram = sorteio.randrange(300)
            fonte.itens += [compra(n, hora=hora(n)) for n in range(proxima[0], proxima[0] + chegaram)]
            proxima[0] += chegaram
        de_madrugada[0] = True
        fonte.itens = [item for item in fonte.itens if sorteio.random() > 0.5]
        # com compra saindo da lista em 6 de cada 10 pedidos a conta quase nunca bate de primeira, e a segunda passada explica a falta
        for quando in ("06:00", "06:20", "06:40"):
            resultado, manha = _chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), f"2026-11-14T{quando}:00")
            assert laco.falha_da_reserva(resultado) is None
            if manha["fim"]:
                break
        lidas = _do_bruto(tmp_path / str(noite))
        assert manha["fim"], f"noite {noite}"
        assert _faltam(fonte, lidas, "dataAtualizacaoGlobal") == [], f"noite {noite}"


@pytest.mark.parametrize("vazia", [1, 12, 16, 25, 37, 50, 71])  # a primeira, as do recuo, a do ponto guardado, uma do meio e a última
def test_uma_resposta_vazia_no_meio_da_lista_nao_fecha_o_dia_nem_joga_pagina_fora(tmp_path, vazia):
    def do_dia(de: int, ate: int) -> list[dict]:
        return [compra(n, hora=f"2026-11-13T{n // 3600:02d}:{n // 60 % 60:02d}:{n % 60:02d}") for n in range(de, ate)]

    fonte = FonteQueAnda(do_dia(0, 1830))
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    _chamada_da_reserva(fonte, armazem, publicador, "2026-11-13T22:20:00", hoje=True)
    fonte.itens = do_dia(1050, 4600)
    fonte.vazias = {vazia}
    resultado, manha = _chamada_da_reserva(fonte, armazem, publicador, "2026-11-14T06:00:00")
    assert laco.falha_da_reserva(resultado) is None and manha["fim"]
    lidas = [item for arquivo in (tmp_path / "bruto").rglob("*.json") for item in json.loads(arquivo.read_text(encoding="utf-8"))["itens"]]
    assert _faltam(fonte, lidas, "dataAtualizacaoGlobal") == []


def test_pagina_vazia_no_meio_da_lista_de_contratos_e_queda_do_portal_e_nao_o_fim_do_dia():
    fonte = FonteQueAnda([compra(n) for n in range(2100)], vazias={3})  # 5 páginas de 500
    lido = laco.ler_novos(cliente_de(fonte), pncp.ROTA_CONTRATOS, DIA, 0, None, parcial=True)
    assert (len(lido["novos"]), lido["cursor"]["pagina"], lido["fim"]) == (1000, 2, False) and "vazia no meio" in lido["erro"]
    resto = laco.ler_novos(cliente_de(fonte), pncp.ROTA_CONTRATOS, DIA, 0, lido["cursor"], parcial=True)
    assert (len(resto["novos"]), resto["fim"]) == (1100, True)
    assert [pagina for _, pagina in paginas_pedidas(fonte)] == [1, 2, 3, 2, 3, 4, 5]  # a de contratos segue página por página


def test_leitura_sem_tempo_para_o_pedaco_inteiro_encurta_o_seguinte_e_chega_ao_fim():
    # Com o Portal lento cabem 5 pedidos por chamada, e o pedaço de 9 páginas nunca caberia.
    fonte = FonteFalsa([compra(n) for n in range(600)])
    lidas, cursor, chamadas = [], None, 0
    while chamadas < 20:
        limite, chamadas = len(fonte.urls) + 5, chamadas + 1
        lido = laco.ler_novos(cliente_de(fonte), laco.ROTA_RESERVA, DIA, 8, cursor, paginas_max=laco.LOTE_RESERVA,
                              tem_tempo=lambda: len(fonte.urls) < limite)
        lidas, cursor = lidas + lido["novos"], lido["cursor"]
        if lido["fim"]:
            break
    assert lido["fim"] and len(lidas) == 600 and chamadas <= 12


# ---------- o dia fecha quando a conta do Portal bate (24/12/2026) ----------
# Um teste por achado da conferência independente. Em cada caso o dia fechava, sem erro, com compra ou contrato sem ler.


class FonteDeDuasCopias(FonteQueAnda):
    """O Portal que responde ora pela lista de agora, ora por uma cópia de dois pedidos atrás, que ainda tem a compra que saiu."""

    def __init__(self, itens: list[dict], mexe, sorteio: random.Random) -> None:
        super().__init__(itens, mexe)
        self.sorteio, self.antes = sorteio, []

    def __call__(self, url: str) -> tuple[int, bytes]:
        self.antes.append(self.itens)
        agora, self.itens = self.itens, list(self.antes[max(0, len(self.antes) - 3)] if self.sorteio.random() < 0.5 else self.itens)
        resposta = FonteFalsa.__call__(self, url)
        self.itens = list(agora)
        self.mexe(self)
        return resposta


class FonteQueRepete(FonteFalsa):
    """O Portal que abre uma página com a última compra da anterior no lugar da que devia estar ali, e declara o mesmo total."""

    def __init__(self, itens: list[dict], pagina: int, vezes: int = 1) -> None:
        super().__init__(itens)
        self.pagina, self.vezes = pagina, vezes

    def __call__(self, url: str) -> tuple[int, bytes]:
        codigo, corpo = super().__call__(url)
        if paginas_pedidas(self, -1)[0][1] != self.pagina or not self.vezes:
            return codigo, corpo
        self.vezes -= 1
        resposta, tamanho = json.loads(corpo), int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["tamanhoPagina"][0])
        resposta["data"][0] = self.itens[(self.pagina - 1) * tamanho - 1]
        return codigo, json.dumps(resposta).encode()


def _manhas_ate_fechar(fonte, armazem, horas=("06:00", "06:20", "06:40", "07:20", "07:40", "08:20", "08:40", "09:20", "09:40")) -> int:
    """Chama a reserva nos horários do relógio, na manhã seguinte, até o dia fechar. Devolve quantas chamadas foram."""
    for numero, hora in enumerate(horas, start=1):
        resultado, manha = _chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), f"2026-11-14T{hora}:00")
        assert laco.falha_da_reserva(resultado) is None
        if manha["fim"]:
            return numero
    raise AssertionError(f"o dia nao fechou: {manha['faltam']}")


def test_achado_a4_o_portal_que_responde_por_duas_copias_da_lista_nao_deixa_compra_sem_ler(tmp_path):
    # Em 24/12/2026, às 13:39, a mesma compra veio no fim da página 24 e no começo da 25, e outra foi pulada na virada da 26.
    # Enquanto as cópias discordam o total sobe e desce, e o dia fica aberto com o motivo. Quando a lista para, ele fecha.
    for caso in range(20):
        sorteio, armazem = random.Random(caso), arm.ArmazemPasta(tmp_path / str(caso))
        fonte = FonteDeDuasCopias([compra(n) for n in range(1500)],
                                  lambda f: f.itens.pop(sorteio.randrange(300)) if len(f.urls) < 90 and sorteio.random() < 0.3 else None, sorteio)
        assert _manhas_ate_fechar(fonte, armazem) <= 5
        assert _faltam(fonte, _do_bruto(tmp_path / str(caso)), "dataAtualizacaoGlobal") == [], f"caso {caso}"


def test_achado_a4_a_compra_que_a_chamada_da_noite_pulou_e_lida_na_manha_seguinte(tmp_path):
    # Durante a leitura da noite entra compra no meio da lista, e a que passa para uma página já lida escapa daquela chamada.
    chegam = iter(range(2000, 2015))
    fonte = FonteQueAnda([compra(n) for n in range(0, 2 * 650, 2)],
                         lambda f: f.itens.insert(100, {**compra(1), "numeroControlePNCP": f"{next(chegam, 1):014d}-1-000009/2026"})
                         if len(f.itens) < 665 else None)
    armazem = arm.ArmazemPasta(tmp_path)
    _chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), "2026-11-13T22:20:00", hoje=True)
    assert _faltam(fonte, _do_bruto(tmp_path), "dataAtualizacaoGlobal") != []
    assert _manhas_ate_fechar(fonte, armazem) == 1
    assert _faltam(fonte, _do_bruto(tmp_path), "dataAtualizacaoGlobal") == []


@pytest.mark.parametrize("da_noite", [0, 200])  # o leilão com 3 compras e o ponto sem nenhuma, e o dia cheio que a noite não leu
def test_achado_a5_uma_resposta_vazia_por_engano_nao_fecha_o_dia_que_a_noite_nao_leu(tmp_path, da_noite):
    fonte = FonteQueAnda([compra(n) for n in range(da_noite or 3)], vazias={1})
    assert _manhas_ate_fechar(fonte, arm.ArmazemPasta(tmp_path)) == 1  # a pergunta dos dois dias mostra a compra, e a página é pedida de novo
    assert _faltam(fonte, _do_bruto(tmp_path), "dataAtualizacaoGlobal") == []


def test_achado_a6_a_lista_vazia_em_duas_chamadas_seguidas_nao_fecha_o_dia_que_tem_compra_nova(tmp_path):
    # A noite leu 10 compras, e 12 chegaram de madrugada. A lista do dia vem vazia nas duas primeiras chamadas, por engano.
    class FonteQueFalha(FonteFalsa):
        falha = False

        def __call__(self, url: str) -> tuple[int, bytes]:
            consulta = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            if self.falha and consulta["dataInicial"] == consulta["dataFinal"]:
                self.urls.append(url)
                return 204, b""
            return super().__call__(url)

    fonte, armazem = FonteQueFalha([compra(n) for n in range(10)]), arm.ArmazemPasta(tmp_path)
    _chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), "2026-11-13T22:20:00", hoje=True)
    fonte.itens += [compra(n) for n in range(10, 22)]
    fonte.falha = True
    chamadas = [_chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), f"2026-11-14T{hora}:00") for hora in ("06:00", "06:20")]
    assert [manha["fim"] for _, manha in chamadas] == [False, False], "o dia fechou com as 12 sem ler"
    assert all("vazia, e o dia tem compra" in laco.falha_da_reserva(resultado) for resultado, _ in chamadas)
    fonte.falha = False
    assert _manhas_ate_fechar(fonte, armazem, horas=("06:40",)) == 1
    assert _faltam(fonte, _do_bruto(tmp_path), "dataAtualizacaoGlobal") == []


def test_a_conta_acusa_a_compra_que_nao_veio_e_a_passada_seguinte_a_le(tmp_path):
    # O caso do pregão de 21/12/2026: 3.780 compras lidas de 3.795, o dia fechado sem erro, e 14 delas ainda na lista em 24/12.
    fonte, armazem = FonteQueRepete([compra(n) for n in range(230)], pagina=3), arm.ArmazemPasta(tmp_path)
    _, primeira = _chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), "2026-11-14T06:00:00")
    assert _faltam(fonte, _do_bruto(tmp_path), "dataAtualizacaoGlobal") == ["objeto 100"]
    assert primeira["fim"] is False, "o dia fechou com a compra sem ler"
    assert (primeira["faltam"][0]["faltam"], primeira["faltam"][0]["motivo"]) == (1, "a conta nao bateu com o total do Portal")
    assert _manhas_ate_fechar(fonte, armazem, horas=("06:20",)) == 1
    assert _faltam(fonte, _do_bruto(tmp_path), "dataAtualizacaoGlobal") == []


def test_a_compra_que_entra_na_segunda_leitura_nao_fica_sem_ler(tmp_path):
    def mexe(fonte: FonteFalsa) -> None:
        fonte.pedidos = getattr(fonte, "pedidos", 0) + 1
        if fonte.pedidos == 7:  # na leitura das 06:00 sai uma compra que ela ainda não leu
            fonte.itens.pop(60)
        if fonte.segunda == 7:  # na das 06:20 entra uma, na parte que ela já leu
            fonte.itens.insert(775, {**fonte.itens[775], "numeroControlePNCP": "9001-1-000001/2026", "objetoCompra": "ENTROU"})
        fonte.segunda += fonte.segunda > 0

    fonte, armazem = FonteQueAnda([compra(n) for n in range(1000)], mexe), arm.ArmazemPasta(tmp_path)
    fonte.segunda = 0
    assert not _chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), "2026-11-14T06:00:00")[1]["fim"]
    fonte.segunda = 1
    _manhas_ate_fechar(fonte, armazem, horas=("06:20", "06:40", "07:20"))
    assert _faltam(fonte, _do_bruto(tmp_path), "dataAtualizacaoGlobal") == []


# O que a lista faz em cada leitura da manhã: a compra entra, sai, sai e volta ao lugar, entra e sai, ou nada disso.
MOVIMENTOS = ("nada", "sobe", "desce", "volta", "sobe_e_desce")


@pytest.mark.parametrize("semente", range(4))
def test_a_regra_e_uma_so_em_toda_leitura_e_nenhuma_fecha_o_dia_com_compra_sem_ler(tmp_path, semente):
    # Um sorteio só, com a lista mudando em qualquer das quatro primeiras leituras. Os três primeiros casos têm o lugar fixo: a compra
    # sai da parte que falta ler e entra na que já foi lida. A que entra é contada como se fosse uma que saiu, e o dia fechava sem
    # ela na segunda leitura ou, quando a segunda sobe e desce sem trazer compra nova, na terceira.
    fixos = [("desce", "sobe_e_desce", "sobe", "nada"), ("desce", "volta", "sobe", "volta"), ("desce", "sobe", "sobe", "sobe")]
    for caso in range(40):
        sorteio, armazem = random.Random(9000 * semente + caso), arm.ArmazemPasta(tmp_path / str(caso))
        plano = fixos[caso] if caso < len(fixos) else [sorteio.choice(MOVIMENTOS) for _ in range(4)]
        paginas = 20 if caso < len(fixos) else sorteio.choice([5, 12, 20])
        # depois de quais pedidos de cada leitura a lista muda
        vezes = [(5, 8) if caso < len(fixos) else sorted(sorteio.sample(range(2, paginas), 2)) for _ in plano]
        estado = {"leitura": 0, "comeco": 0, "saiu": None, "entrou": None}

        def mexe(fonte: FonteFalsa) -> None:
            if estado["leitura"] > 4 or len(fonte.urls) - estado["comeco"] not in vezes[estado["leitura"] - 1]:
                return
            primeira = len(fonte.urls) - estado["comeco"] == vezes[estado["leitura"] - 1][0]
            movimento = plano[estado["leitura"] - 1]
            lugar = sorteio.randrange(len(fonte.itens)) if caso >= len(fixos) else 900 if movimento.startswith("sobe") else 60
            if movimento == "desce" or (movimento == "volta" and primeira):
                estado["saiu"] = (lugar, fonte.itens.pop(lugar))
            elif movimento == "volta":
                fonte.itens.insert(*estado["saiu"])
            elif movimento == "sobe" or (movimento == "sobe_e_desce" and primeira):
                estado["entrou"] = {**fonte.itens[lugar], "numeroControlePNCP": f"{9000 + len(fonte.urls)}-1-000001/2026",
                                    "objetoCompra": f"entrou no pedido {len(fonte.urls)}"}
                fonte.itens.insert(lugar, estado["entrou"])
            elif movimento == "sobe_e_desce":
                fonte.itens.remove(estado["entrou"])

        fonte = FonteQueAnda([compra(n) for n in range(50 * paginas)], mexe)
        for hora in ("06:00", "06:20", "06:40", "07:20", "07:40", "08:20", "08:40"):
            estado.update(leitura=estado["leitura"] + 1, comeco=len(fonte.urls))
            _, manha = _chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), f"2026-11-14T{hora}:00")
            if manha["fim"]:
                break
        assert manha["fim"], (caso, plano)
        assert _faltam(fonte, _do_bruto(tmp_path / str(caso)), "dataAtualizacaoGlobal") == [], (caso, plano)


class FonteDeTotalErrado(FonteFalsa):
    """O Portal que, na primeira resposta de cada lista, entrega a página 1 cheia e declara um total menor que o de verdade."""

    def __init__(self, itens: list[dict], total: int) -> None:
        super().__init__(itens)
        self.total, self.errou = total, False

    def __call__(self, url: str) -> tuple[int, bytes]:
        codigo, corpo = super().__call__(url)
        if self.errou or not corpo:
            return codigo, corpo
        self.errou = True
        return codigo, json.dumps({**json.loads(corpo), "totalRegistros": self.total, "totalPaginas": min(1, self.total)}).encode()


@pytest.mark.parametrize("total", [50, 0])
def test_a_pagina_1_cheia_que_diz_ser_a_unica_nao_fecha_o_dia_com_o_resto_sem_ler(tmp_path, total):
    fonte = FonteDeTotalErrado([compra(n) for n in range(1000)], total)
    assert _manhas_ate_fechar(fonte, arm.ArmazemPasta(tmp_path)) <= 2
    assert _faltam(fonte, _do_bruto(tmp_path), "dataAtualizacaoGlobal") == []
    # e a lista que tem mesmo 50 compras fecha na primeira chamada, com a página 2 vazia de prova
    certa = FonteFalsa([compra(n) for n in range(50)])
    assert _manhas_ate_fechar(certa, arm.ArmazemPasta(tmp_path / "certa")) == 1 and paginas_pedidas(certa) == [(DIA, 1), (DIA, 2)]


def test_a_ultima_pagina_cheia_so_fecha_a_leitura_dos_outros_leitores_com_a_seguinte_vazia():
    hoje = date(2026, 11, 20)
    fonte = FonteDeTotalErrado([compra(n) for n in range(2100)], 500)  # 5 páginas de 500, e a primeira resposta diz que é 1
    lido = laco.ler_novos(cliente_de(fonte), pncp.ROTA_CONTRATOS, DIA, 0, None, parcial=True, fecha=hoje)
    assert lido["fim"] and len(lido["novos"]) == 2100
    assert lido["faltam"] == 1  # o total subiu no meio, então quem chama não fecha o dia com esta leitura
    certa = FonteFalsa([compra(n) for n in range(1000)])
    lido = laco.ler_novos(cliente_de(certa), pncp.ROTA_CONTRATOS, DIA, 0, None, parcial=True, fecha=hoje)
    assert (lido["fim"], lido["faltam"], [pagina for _, pagina in paginas_pedidas(certa)]) == (True, 0, [1, 2, 3])


def test_sem_tempo_para_os_pedidos_a_mais_a_passada_para_e_a_chamada_seguinte_continua(tmp_path):
    # Depois da página vazia a passada pedia a mesma página e a 1 sem olhar o relógio, e a chamada passava dos 900 s dela.
    fonte, armazem = FonteQueAnda([compra(n) for n in range(230)], vazias={4}), arm.ArmazemPasta(tmp_path)
    _, manha = _chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), "2026-11-14T06:00:00", tem_tempo=lambda: len(fonte.urls) < 3)
    assert [pagina for _, pagina in paginas_pedidas(fonte)] == [1, 5, 4] and em_aberto(manha) == [(DIA, 4, 5, 150)]
    assert _manhas_ate_fechar(fonte, armazem, horas=("06:20",)) == 1
    assert _faltam(fonte, _do_bruto(tmp_path), "dataAtualizacaoGlobal") == []
    vazia, outro = FonteFalsa([]), arm.ArmazemPasta(tmp_path / "vazia")  # nem a pergunta da lista vazia sai sem tempo
    _, manha = _chamada_da_reserva(vazia, outro, evento.PublicadorMemoria(), "2026-11-14T06:00:00", tem_tempo=lambda: not vazia.urls)
    assert len(vazia.urls) == 1 and manha["faltam"][0]["motivo"] == "a leitura parou pelo tempo"


def test_o_dia_fechado_sem_conta_que_sai_da_janela_sem_ser_relido_e_erro(tmp_path):
    # As dispensas de 18/12/2026 saem da janela em 26/12. Quem sai sem a conta fechar não é lido de novo, e alguém precisa saber.
    armazem = arm.ArmazemPasta(tmp_path)
    antigo = {"cursores": {}, "fechados": {f"2026-11-{n:02d}": "2026-11-13T06:01:00" for n in range(6, 13)},
              "contas": {f"2026-11-{n:02d}": {"passadas": 1, "faltam": 0} for n in range(9, 13)}}
    arm.gravar_json(armazem, CHAVE_RESERVA, antigo)
    fonte = FonteQueCai([compra(n, hora=f"2026-11-{d:02d}T08:00:{n % 60:02d}") for d in (7, 8, 13, 14) for n in range(d, d + 3)], fora=set())

    def chamada(quando: str, tem_tempo=lambda: True) -> tuple[str | None, list[dict]]:
        resultado = laco.reconciliar(laco.Config(paginas_max=250), cliente_de(fonte), armazem, evento.PublicadorMemoria(),
                                     datetime.fromisoformat(quando), tem_tempo=tem_tempo, registrar=lambda s: None)
        return laco.falha_da_reserva(resultado), [d for m in resultado["modalidades"] for d in m["faltam"]]

    def so_ontem(antes: int):
        return lambda: len(fonte.urls) - antes < 1

    falha, faltam = chamada("2026-11-14T06:00:00", so_ontem(0))
    assert falha == "modalidade 8: saiu da janela sem a conta fechar: 2026-11-06"  # a janela vai de 07 a 13
    assert [(d["dia"], d["espera"]) for d in faltam] == [("20261107", False), ("20261108", True)]
    assert chamada("2026-11-14T06:20:00", lambda: False)[0] is None  # avisa uma vez, e antes das 10h ninguém é cobrado
    # no último dia da janela ele é cobrado, enquanto ainda dá para ler
    assert "o dia 20261107 segue aberto na modalidade 8: a versao anterior fechou este dia sem contar" in chamada(
        "2026-11-14T10:20:00", lambda: False)[0]
    assert chamada("2026-11-14T10:40:00") == (None, [])
    assert set(arm.ler_json(armazem, CHAVE_RESERVA)["contas"]) >= {"2026-11-07", "2026-11-08", "2026-11-13"}


@pytest.mark.parametrize("hoje", ["2026-12-26", "2026-12-28"])  # sábado e segunda
def test_a_pergunta_da_compra_de_hoje_que_cai_nao_passa_por_portal_sem_compra(tmp_path, hoje):
    ontem = (date.fromisoformat(hoje) - timedelta(days=1)).isoformat()

    class FonteQueCaiHoje(FonteFalsa):
        def __call__(self, url: str) -> tuple[int, bytes]:
            if f"dataInicial={hoje.replace('-', '')}" in url:
                self.urls.append(url)
                return 503, b""
            return super().__call__(url)

    resultado, manha = _manha_com_portal_atrasado(FonteQueCaiHoje(compras_do_dia(ontem, 60)), arm.ArmazemPasta(tmp_path), f"{hoje}T10:20:00")
    assert manha["fim"] is False and "a pergunta sobre a compra de hoje caiu: PNCP atualizacao" in laco.falha_da_reserva(resultado)


def test_sem_tempo_para_a_segunda_pergunta_a_leitura_nao_fecha_nem_pula_nada():
    # A página de contratos leva até 119 s, e o pedido a mais (a prova da lista vazia, a página anterior relida) só sai com tempo.
    hoje = date(2026, 11, 20)
    vazia = laco.ler_novos(cliente_de(FonteFalsa([])), pncp.ROTA_CONTRATOS, DIA, 0, None, parcial=True, fecha=hoje, tem_tempo=lambda: False)
    assert (vazia["fim"], vazia["novos"], vazia["paginas"]) == (False, [], 1)
    fonte = FonteQueAnda([compra(n) for n in range(2100)], lambda f: f.itens.pop(3) if len(f.urls) == 2 else None)
    lido = laco.ler_novos(cliente_de(fonte), pncp.ROTA_CONTRATOS, DIA, 0, None, parcial=True, fecha=hoje, tem_tempo=lambda: len(fonte.urls) < 3)
    assert (lido["cursor"]["pagina"], len(lido["novos"]), lido["fim"]) == (2, 1000, False)
    resto = laco.ler_novos(cliente_de(fonte), pncp.ROTA_CONTRATOS, DIA, 0, lido["cursor"], parcial=True, fecha=hoje)
    assert resto["fim"] and resto["faltam"] == 0 and _faltam(fonte, lido["novos"] + resto["novos"], "dataPublicacaoPncp") == []


def test_das_10h_em_diante_o_dia_aberto_e_erro_com_a_falta_e_o_motivo_e_o_que_sai_da_janela_tambem(tmp_path):
    fonte, armazem = FonteQueRepete([compra(n) for n in range(230)], pagina=3, vezes=99), arm.ArmazemPasta(tmp_path)

    def chamada(quando: str) -> str | None:
        return laco.falha_da_reserva(_chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), quando)[0])

    assert chamada("2026-11-14T06:00:00") is None and chamada("2026-11-14T09:40:00") is None
    for hora in ("10:20", "11:40"):
        assert chamada(f"2026-11-14T{hora}:00") == ("o dia 20261113 segue aberto na modalidade 8, com 1 compras sem ler: "
                                                   "a conta nao bateu com o total do Portal")
    assert chamada("2026-11-20T06:00:00") is None  # o último dia da janela
    assert "saiu da janela sem a conta fechar: 2026-11-13" in chamada("2026-11-21T06:00:00")
    assert chamada("2026-11-22T06:00:00") is None  # a chamada que larga o dia avisa uma vez


def test_o_dia_que_a_versao_anterior_fechou_sem_contar_volta_sozinho_depois_dos_dias_abertos(tmp_path):
    # O pregão de 21/12/2026 fechou em 22/12 com 14 compras sem ler. O estado antigo só tem a hora em que cada dia fechou.
    dias = {f"2026-11-{n}": compras_do_dia(f"2026-11-{n}", 120) for n in (11, 12, 13)}
    fonte, armazem = FonteFalsa([item for lista in dias.values() for item in lista]), arm.ArmazemPasta(tmp_path)
    for modalidade in (8, 6):
        arm.gravar_json(armazem, arm.chave_reserva("atualizacao", modalidade), {
            "cursores": {}, "fechados": {"2026-11-11": "2026-11-12T06:01:00", "2026-11-12": "2026-11-13T06:01:00"}})
    cfg, linhas = laco.Config(paginas_max=250, modalidades=(8, 6)), []

    def chamada(quando: str, tem_tempo=lambda: True) -> dict:
        return laco.reconciliar(cfg, cliente_de(fonte), armazem, evento.PublicadorMemoria(), datetime.fromisoformat(quando),
                                tem_tempo=tem_tempo, registrar=linhas.append)

    primeira = chamada("2026-11-14T06:00:00", tem_tempo=lambda: len(fonte.urls) < 8)  # o tempo acaba no meio do dia 11
    lidos = [(m["modalidade"], d["dia"], d["fim"]) for m in primeira["modalidades"] for d in m["dias"]]
    # ontem primeiro, nas duas listas, e depois o mais velho, que sai da janela antes
    assert lidos == [(8, "20261113", True), (6, "20261113", True), (8, "20261111", False)]
    esperam = [(m["modalidade"], d["dia"]) for m in primeira["modalidades"] for d in m["faltam"] if d["motivo"].startswith("a versao anterior")]
    assert esperam == [(8, "20261112"), (6, "20261111"), (6, "20261112")]  # os que não couberam ficam na lista do que falta
    segunda = chamada("2026-11-14T06:20:00")
    assert laco.falha_da_reserva(primeira) is None and laco.falha_da_reserva(segunda) is None
    assert _faltam(fonte, _do_bruto(tmp_path), "dataAtualizacaoGlobal") == []
    for modalidade in (8, 6):
        guardado = arm.ler_json(armazem, arm.chave_reserva("atualizacao", modalidade))
        assert set(guardado["fechados"]) == set(guardado["contas"]) == set(dias)
        assert all(conta["faltam"] == 0 and conta["no_portal"] == 120 for conta in guardado["contas"].values())
    antes = len(fonte.urls)
    assert all(m["nada_a_fazer"] for m in chamada("2026-11-14T06:40:00")["modalidades"]) and len(fonte.urls) == antes


def test_o_dia_antigo_no_meio_da_primeira_passada_nao_vira_erro_das_10h_e_o_que_termina_com_falta_vira(tmp_path):
    fonte, armazem = FonteQueRepete(compras_do_dia("2026-11-12", 230), pagina=3, vezes=99), arm.ArmazemPasta(tmp_path)
    arm.gravar_json(armazem, CHAVE_RESERVA, {"cursores": {}, "fechados": {"2026-11-12": "2026-11-13T06:01:00",
                                                                        "2026-11-13": "2026-11-14T06:01:00"}})
    guardado = arm.ler_json(armazem, CHAVE_RESERVA)
    arm.gravar_json(armazem, CHAVE_RESERVA, {**guardado, "contas": {"2026-11-13": {"passadas": 1, "faltam": 0}}})
    resultado, _ = _chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), "2026-11-14T10:20:00",
                                       tem_tempo=lambda: len(fonte.urls) < 3)
    assert laco.falha_da_reserva(resultado) is None
    assert [d["motivo"] for m in resultado["modalidades"] for d in m["faltam"]] == ["a passada parou na pagina 3 de 5"]
    resultado, _ = _chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), "2026-11-14T10:40:00")
    assert "o dia 20261112 segue aberto na modalidade 8, com 1 compras sem ler" in laco.falha_da_reserva(resultado)


def test_o_dia_fechado_sem_conta_pedido_a_mao_e_lido_de_novo(tmp_path):
    fonte, armazem = FonteFalsa(compras_do_dia("2026-11-12", 120)), arm.ArmazemPasta(tmp_path)
    arm.gravar_json(armazem, CHAVE_RESERVA, {"cursores": {}, "fechados": {"2026-11-12": "2026-11-13T06:01:00"}})
    _, pedida = reserva(fonte, armazem, evento.PublicadorMemoria(), dia=ONTEM)
    assert (pedida["itens"], pedida["fim"]) == (120, True)
    assert reserva(fonte, armazem, evento.PublicadorMemoria(), dia=ONTEM)[1]["nada_a_fazer"] is True


def test_a_chamada_que_acha_outra_lendo_nao_sai_certa_das_10h_em_diante_com_o_dia_aberto(tmp_path):
    fonte, armazem = FonteFalsa([compra(n) for n in range(3)]), arm.ArmazemPasta(tmp_path)
    arm.gravar_json(armazem, CHAVE_RESERVA, {"cursores": {}, "fechados": {}, "ocupada_ate": "2026-11-14T10:35:00"})
    resultado, ocupada = _chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), "2026-11-14T10:21:00")
    assert fonte.urls == [] and ocupada["fim"] is False
    assert laco.falha_da_reserva(resultado) == "o dia 20261113 segue aberto na modalidade 8: outra chamada ainda estava lendo"


@pytest.mark.parametrize("fecha", [True, False])
def test_o_programa_das_12h10_diz_certo_so_quando_o_dia_fechou(tmp_path, fecha):
    """A conferência dos programas agendados (contato/agendados.py) acredita no estado que cada chamada grava. A manhã inteira
    roda aqui, e a que não fecha o dia tem de sair como falha. O programa veio em outro pacote, e sem ele o teste não roda."""
    agendados = pytest.importorskip("contato.agendados")
    fuso, nome = agendados.db.FUSO, "carga-mapa-reserva-pncp"
    fonte, armazem = FonteQueRepete(compras_do_dia("2026-12-26", 230), pagina=3, vezes=1 if fecha else 999), arm.ArmazemPasta(tmp_path)
    rodadas = []
    for hora in ("06:00", *(f"{h:02d}:{m}" for h in range(6, 12) for m in (20, 40))):
        resultado, _ = _chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), f"2026-12-27T{hora}:00")
        rodadas.append(agendados.Rodada(inicio=datetime.fromisoformat(f"2026-12-27T{hora}:20").replace(tzinfo=fuso), programa=nome,
                                        estado="falhou" if laco.falha_da_reserva(resultado) else "ok"))
    relogio = {"nome": nome, "ligado": True, "funcao": nome, "evento": {}, "horario": "cron(20/20 6-11 * * ? *)",
               "fuso": "America/Sao_Paulo", "descricao": ""}
    agora = datetime(2026, 12, 27, 12, 10, tzinfo=fuso)
    veredito = agendados.julgar(relogio, rodadas, agendados.Relogio(nasceu=datetime(2026, 1, 1, tzinfo=fuso), ligado=True), agora)
    assert veredito.situacao == ("certo" if fecha else "falhou")


def test_achado_a7_o_contrato_excluido_durante_a_leitura_nao_faz_outro_ser_pulado():
    def exclui(fonte: FonteFalsa) -> None:
        if len(fonte.urls) == 2:
            fonte.itens.pop(3)  # um contrato já lido sai da lista, e o primeiro da página 3 passa para a 2

    fonte = FonteQueAnda([compra(n) for n in range(2100)], exclui)
    lido = laco.ler_novos(cliente_de(fonte), pncp.ROTA_CONTRATOS, DIA, 0, None, parcial=True)
    assert lido["fim"] and _faltam(fonte, lido["novos"], "dataPublicacaoPncp") == []
    assert [pagina for _, pagina in paginas_pedidas(fonte)] == [1, 2, 3, 2, 4, 5]  # o total caiu, e a página 2 é relida


# ---------- o dia só fecha quando o Portal já passou dele (24/12/2026) ----------


def _manha_com_portal_atrasado(fonte, armazem, quando: str) -> tuple[dict, dict]:
    """A chamada da manhã como a nuvem faz: a reserva pergunta ao Portal se ele já mostra compra do dia dela."""
    agora, cliente = datetime.fromisoformat(quando), cliente_de(fonte)
    resultado = laco.reconciliar(laco.Config(paginas_max=250), cliente, armazem, evento.PublicadorMemoria(), agora,
                                 registrar=lambda s: None, mostra_hoje=laco.portal_mostra_hoje(cliente, agora))
    return resultado, resultado["modalidades"][0]


@pytest.mark.parametrize("da_noite, chegam", [(range(120), range(120, 300)), (range(1), range(80, 84))])
def test_o_dia_espera_aberto_e_sem_erro_ate_o_portal_mostrar_compra_de_hoje(tmp_path, da_noite, chegam):
    # Em 23/12/2026, às 22:20, o Portal só mostrava as atualizações até as 10:20. Se ele amanhecer atrasado, o dia lido até o
    # fim da lista ainda não está inteiro. O segundo caso é o da lista de uma compra que esvaziou.
    fonte, armazem = FonteFalsa([compra(n) for n in da_noite]), arm.ArmazemPasta(tmp_path)
    _chamada_da_reserva(fonte, armazem, evento.PublicadorMemoria(), "2026-11-13T22:20:00", hoje=True)
    if len(da_noite) == 1:
        fonte.itens.clear()
    for hora in ("06:00", "06:20", "06:40"):
        resultado, manha = _manha_com_portal_atrasado(fonte, armazem, f"2026-11-14T{hora}:00")
        assert laco.falha_da_reserva(resultado) is None and manha["fim"] is False and manha["sem_avanco"] == []
    fonte.itens += [compra(n) for n in chegam] + [compra(9000, hora="2026-11-14T00:00:05")]
    antes = len(fonte.urls)
    resultado, manha = _manha_com_portal_atrasado(fonte, armazem, "2026-11-14T07:20:00")
    assert laco.falha_da_reserva(resultado) is None and (manha["itens"], manha["fim"]) == (len(chegam), True)
    assert [dia for dia, _ in paginas_pedidas(fonte, antes)].count("20261114") == 1  # um pedido a mais por chamada
    antes = len(fonte.urls)
    _, depois = _manha_com_portal_atrasado(fonte, armazem, "2026-11-14T07:40:00")
    assert depois["nada_a_fazer"] is True and len(fonte.urls) == antes  # sem dia aberto, nem esse pedido sai


@pytest.mark.parametrize("hoje, cobra", [("2026-12-25", False), ("2026-12-27", False), ("2026-12-28", True)])  # Natal, domingo e segunda
def test_sem_compra_de_hoje_ate_as_10h_o_dia_util_vira_erro_e_o_feriado_e_o_fim_de_semana_nao(tmp_path, hoje, cobra):
    ontem = (date.fromisoformat(hoje) - timedelta(days=1)).isoformat()
    fonte, armazem = FonteFalsa(compras_do_dia(ontem, 120)), arm.ArmazemPasta(tmp_path)
    resultado, manha = _manha_com_portal_atrasado(fonte, armazem, f"{hoje}T10:20:00")
    assert (manha["fim"], manha["itens"], manha["faltam"][0]["motivo"]) == (False, 120, "o Portal ainda nao mostrou compra atualizada hoje")
    assert bool(laco.falha_da_reserva(resultado)) is cobra
    fonte.itens += compras_do_dia(hoje, 1)
    resultado, manha = _manha_com_portal_atrasado(fonte, armazem, f"{hoje}T10:40:00")
    assert manha["fim"] is True and laco.falha_da_reserva(resultado) is None


def test_a_queda_do_portal_na_pergunta_do_dia_deixa_o_dia_aberto_e_a_entrada_da_nuvem_faz_a_pergunta(tmp_path):
    fonte = FonteFalsa([compra(n) for n in range(3)], falhas=[400])  # a pergunta é o primeiro pedido da chamada
    resultado, manha = _manha_com_portal_atrasado(fonte, arm.ArmazemPasta(tmp_path), "2026-11-14T06:00:00")
    assert (manha["itens"], manha["fim"]) == (3, False) and laco.falha_da_reserva(resultado) is None
    assert "mostra_hoje=portal_mostra_hoje(cliente, agora)" in inspect.getsource(laco.handler_reconciliacao)


def test_terraform_chama_a_reserva_em_mais_horarios_pelo_relogio():
    terraform = PASTA / "terraform"
    laco_tf = (terraform / "laco.tf").read_text(encoding="utf-8")
    bloco = re.search(r'resource "aws_scheduler_schedule" "reserva" \{(.+?)\n\}', laco_tf, re.DOTALL).group(1)
    assert "schedule_expression          = var.horarios_reserva" in bloco
    assert 'schedule_expression_timezone = "America/Sao_Paulo"' in bloco
    assert "aws_lambda_function.reserva[0].arn" in bloco and "maximum_retry_attempts = 0" in bloco
    # o papel do relógio chama as duas funções, e a política continua com o mesmo nome para não ser recriada
    assert "aws_lambda_function.laco[0].arn, aws_lambda_function.reserva[0].arn, aws_lambda_function.historico[0].arn" in laco_tf
    assert 'name  = "chama-o-laco"' in laco_tf
    variaveis = (terraform / "variables.tf").read_text(encoding="utf-8")
    assert re.search(r'variable "horarios_reserva" \{[^}]*default\s*=\s*"cron\(20/20 6-11 \* \* \? \*\)"', variaveis,
                     re.DOTALL)


def test_config_do_ambiente():
    cfg = laco.config_do_ambiente({"CARGA_MODALIDADES": "8, 6", "CARGA_BALDE": "b", "CARGA_BARRAMENTO": "x"})
    assert (cfg.modalidades, cfg.uf, cfg.balde, cfg.barramento, cfg.rota) == ((8, 6), None, "b", "x", "publicacao")


# ---------- a varredura das fontes ----------

@pytest.fixture(autouse=True)
def _rodar_nunca_sobe_comando_de_verdade(monkeypatch):
    """O padrão do parâmetro executar do fontes.rodar é o subprocess.call, preso na definição da função. Em 14/12/2026
    um teste chamou o fontes.main sem trocar o rodar, e os comandos subiram de verdade, com a rede e com o endereço do
    banco que a máquina tinha no Keychain. Com esta troca, todo teste deste arquivo que esquecer o executar falso para
    na hora, sem subir processo."""
    def proibido(comando):
        raise AssertionError(f"o teste subiria um comando de verdade: {' '.join(comando)}")

    padroes = fontes.rodar.__defaults__
    assert padroes[-1] is fontes.subprocess.call
    monkeypatch.setattr(fontes.rodar, "__defaults__", padroes[:-1] + (proibido,))


def test_a_guarda_dos_testes_troca_o_executor_padrao_da_varredura(tmp_path):
    with pytest.raises(AssertionError, match="comando de verdade"):
        fontes.rodar("sapl", str(tmp_path), None, date(2026, 12, 14), ufs=("MG",))


def test_comandos_cobrem_as_27_ufs_e_usam_os_modulos_do_contato():
    assert len(fontes.UFS) == 27 and len(set(fontes.UFS)) == 27
    assert "ibge" not in fontes.FONTES  # o download do IBGE e do Siconfi foi apagado em 14/12/2026
    with pytest.raises(ValueError, match="fonte desconhecida"):
        fontes.comandos("ibge", "/d", date(2026, 11, 13))
    sapl = fontes.comandos("sapl", "/d", date(2026, 11, 13))
    # o coletar do SAPL lê os nomes dos municípios na tabela municipio do banco
    assert len(sapl) == 27 * 2 and sapl[0][2:4] == ["contato.fontes.sapl", "coletar"]
    assert sapl[27] == ["python", "-m", "contato.jobs.carga_fontes", "--instancia", "venda", "--fonte", "sapl",
                        "--pasta-dados", "/d", "--uf", "AC"]
    receita = fontes.comandos("receita", "/d", date(2026, 11, 13))
    assert len(receita) == 1 + 1 + 27 + 1 and receita[0][3] == "baixar" and receita[-2][-2:] == ["--mes", "2026-11"]
    # a carga da Receita lê o CNPJ das prefeituras na tabela orgao: nenhum comando dela pede nada ao IBGE nem ao Siconfi
    assert all("ibge" not in " ".join(c) for c in receita)
    assert receita[1] == ["python", "-m", "carga_mapa.receita_nuvem", "--mes", "2026-11", "--pasta", "/d",
                           "--ufs", ",".join(fontes.UFS)]
    # as cidades de cada consórcio pelo Portal vêm por último, depois que a carga da Receita pôs os consórcios em orgao
    assert receita[-1] == ["python", "-m", "contato.jobs.carga_cidades_dos_consorcios", "--instancia", "venda"]
    assert all(c[2] != "contato.jobs.carga_cidades_dos_consorcios" for fonte in ("sapl", "tse", "dom_amm")
               for c in fontes.comandos(fonte, "/d", date(2026, 11, 13)))
    # o DF tem a eleição geral de 2022, e o BR traz o presidente e o vice-presidente
    assert len(fontes.comandos("tse", "/d", date(2026, 11, 13))) == 1 + 27 + 1
    dom = fontes.comandos("dom_amm", "/d", date(2026, 11, 13))
    assert dom[0][3:6] == ["coletar", "--desde", "2026-11-12"] and dom[1][-4:] == ["--uf", "MG", "--desde", "2026-11-12"]
    assert fontes.comandos("dom_amm", "/d", date(2026, 11, 13), ufs=("SP",)) == []


def test_tse_roda_no_df_porque_le_tambem_a_eleicao_geral(tmp_path):
    tse = fontes.comandos("tse", "/d", date(2026, 11, 13))
    assert tse[0][-4:] == ["--uf", "AC", "--pasta-dados", "/d"]  # o download dos zips nacionais roda uma vez
    # a carga do DF lê só a geral de 2022 (contato.fontes.tse.eleicoes_da_uf), então ela não fica mais de fora
    assert fontes.comandos("tse", "/d", date(2026, 11, 13), ufs=("DF",))[-1][-2:] == ["--uf", "DF"]

    vistos: list[list[str]] = []

    def executar(comando: list[str]) -> int:
        vistos.append(comando)
        return 0

    resumo = fontes.rodar("tse", str(tmp_path), None, date(2026, 11, 16), ufs=("AC", "DF", "MG"), executar=executar)
    assert resumo["falhas"] == [] and resumo["comandos"] == 4 and "puladas" not in resumo
    assert [c[-1] for c in vistos[1:]] == ["AC", "DF", "MG"]


def test_tse_sem_ufs_roda_no_br_e_as_outras_fontes_nao(monkeypatch, tmp_path, capsys):
    from contato.fontes import tse as tse_contato

    assert fontes.UE_NACIONAL == tse_contato.UE_NACIONAL
    assert fontes.UFS_TSE == fontes.UFS + ("BR",)
    assert fontes.ufs_padrao("tse") == fontes.UFS_TSE
    for fonte in ("sapl", "receita"):
        assert fontes.ufs_padrao(fonte) == fontes.UFS and "BR" not in fontes.UFS
    tse = fontes.comandos("tse", "/d", date(2026, 11, 13))
    assert tse[0][-4:] == ["--uf", "AC", "--pasta-dados", "/d"]
    assert tse[-1] == ["python", "-m", "contato.jobs.carga_fontes", "--instancia", "venda", "--fonte", "tse",
                       "--pasta-dados", "/d", "--uf", "BR"]
    # a linha de comando sem --ufs chega ao mesmo padrão, e com --ufs vale só a lista dada
    vistos: list[tuple] = []
    monkeypatch.delenv("CARGA_BALDE", raising=False)
    monkeypatch.setattr(fontes, "rodar", lambda fonte, pasta, armazem, hoje, ufs, mes: vistos.append((fonte, ufs)) or
                        {"fonte": fonte, "comandos": 0, "falhas": [], "enviados": 0, "acima_do_teto": []})
    assert fontes.main(["tse", "--pasta", str(tmp_path)]) == 0
    assert fontes.main(["sapl", "--pasta", str(tmp_path)]) == 0
    assert fontes.main(["tse", "--ufs", "mg, br", "--pasta", str(tmp_path)]) == 0
    assert vistos == [("tse", fontes.UFS_TSE), ("sapl", fontes.UFS), ("tse", ("MG", "BR"))]
    capsys.readouterr()


def test_varredura_sobe_o_bruto_entre_o_download_e_a_carga_e_conta_a_falha(tmp_path):
    dados, balde = tmp_path / "dados", tmp_path / "balde"
    ordem: list[str] = []

    def executar(comando: list[str]) -> int:
        ordem.append(comando[2])
        if comando[2].startswith("contato.fontes."):
            uf = comando[comando.index("--uf") + 1]
            (dados / "sapl").mkdir(parents=True, exist_ok=True)
            (dados / "sapl" / f"vereadores_{uf}.csv").write_text("slug\n", encoding="utf-8")
            return 1 if uf == "SP" else 0
        assert (balde / "bruto/sapl/dt=2026-11-13/sapl/vereadores_MG.csv").exists()  # o bruto subiu antes da carga
        return 0

    resumo = fontes.rodar("sapl", str(dados), arm.ArmazemPasta(balde), date(2026, 11, 13), ufs=("MG", "SP"), executar=executar)
    assert ordem == ["contato.fontes.sapl"] * 2 + ["contato.jobs.carga_fontes"] * 2
    assert resumo["enviados"] == 2 and len(resumo["falhas"]) == 1 and "--uf SP" in resumo["falhas"][0]


def _executar_sem_falha(rodados: list[list[str]]):
    def executar(comando: list[str]) -> int:
        rodados.append(comando[2:])
        return 0

    return executar


def _main_sem_comando_de_verdade(monkeypatch) -> None:
    """O fontes.main chama o rodar sem o parâmetro executar, e o padrão dele (subprocess.call) fica preso na definição
    da função: trocar fontes.subprocess.call não alcança. Sem esta troca do rodar, o teste sobe os comandos de verdade,
    com a rede e com o banco que a máquina tiver no segredo."""
    de_verdade = fontes.rodar
    monkeypatch.setattr(fontes, "rodar", lambda fonte, pasta, armazem, hoje, ufs, mes: de_verdade(
        fonte, pasta, armazem, hoje, ufs, mes, executar=_executar_sem_falha([])))


def test_o_sapl_so_coleta_e_grava_uma_vez_por_uf_sem_pedir_nada_ao_ibge(tmp_path, monkeypatch):
    rodados: list[list[str]] = []
    resumo = fontes.rodar("sapl", str(tmp_path), None, date(2026, 12, 14), ufs=("ES", "MG", "RJ", "SP"),
                          executar=_executar_sem_falha(rodados))
    # nenhum download do IBGE sobe no contêiner do SAPL: só o coletar e a carga, uma vez por UF
    assert [c[:2] for c in rodados] == ([["contato.fontes.sapl", "coletar"]] * 4
                                        + [["contato.jobs.carga_fontes", "--instancia"]] * 4)
    assert resumo["falhas"] == [] and "ibge_fora" not in resumo and "avisos" not in resumo
    monkeypatch.delenv("CARGA_BALDE", raising=False)
    _main_sem_comando_de_verdade(monkeypatch)
    assert fontes.main(["sapl", "--ufs", "ES,MG", "--pasta", str(tmp_path)]) == 0  # o dom_amm e o dbt rodam depois


def test_falha_do_sapl_continua_falha_e_a_receita_roda_sem_o_ibge_nem_o_siconfi(tmp_path):
    def executar(comando: list[str]) -> int:
        return 1 if comando[2:4] == ["contato.fontes.sapl", "coletar"] and "MG" in comando else 0

    resumo = fontes.rodar("sapl", str(tmp_path), None, date(2026, 12, 14), ufs=("ES", "MG"), executar=executar)
    assert len(resumo["falhas"]) == 1 and "contato.fontes.sapl coletar --uf MG" in resumo["falhas"][0]
    rodados: list[list[str]] = []
    receita = fontes.rodar("receita", str(tmp_path), None, date(2026, 12, 14), ufs=("ES", "MG"),
                           executar=_executar_sem_falha(rodados))
    # o download dos zips, o filtro no Glue, a carga das duas UFs e as cidades dos consórcios: nada do IBGE nem do Siconfi
    assert receita["falhas"] == [] and [c[0] for c in rodados] == [
        "contato.fontes.receita", "carga_mapa.receita_nuvem", "contato.jobs.carga_fontes", "contato.jobs.carga_fontes",
        "contato.jobs.carga_cidades_dos_consorcios"]
    assert all("ibge" not in " ".join(c) for c in rodados)


def test_arquivo_acima_do_teto_nao_sobe(tmp_path):
    (tmp_path / "d" / "receita").mkdir(parents=True)
    (tmp_path / "d" / "receita" / "Estabelecimentos0.zip").write_bytes(b"x" * 20)
    (tmp_path / "d" / "receita" / "filtrado.csv").write_bytes(b"x" * 5)
    envio = fontes.subir_pasta(arm.ArmazemPasta(tmp_path / "b"), tmp_path / "d", "receita", date(2026, 11, 13), teto_bytes=10)
    assert envio == {"enviados": ["receita/filtrado.csv"], "acima_do_teto": ["receita/Estabelecimentos0.zip"]}


def test_url_do_banco_vira_variaveis_do_dbt():
    # A URL é montada em duas partes para o grep de segredo da CI (ci.yml) não ler uma senha de teste como real.
    url = "postgresql://leitor:" + "s%40nha@banco.exemplo:5433/contato"
    ambiente = fontes.ambiente_dbt(url)
    assert ambiente == {"DBT_HOST": "banco.exemplo", "DBT_PORT": "5433", "DBT_USER": "leitor", "DBT_PASSWORD": "s@nha",
                        "DBT_DBNAME": "contato"}
    with pytest.raises(ValueError):
        fontes.ambiente_dbt("sqlite:///x.db")


# ---------- os fluxos do Airflow e o Terraform, lidos como texto ----------

def _fluxo(nome: str) -> dict:
    yaml = pytest.importorskip("yaml")
    texto = (PASTA / "fluxos" / nome).read_text(encoding="utf-8")
    texto = re.sub(r"\$\{subredes_json\}", '["subnet-x"]', texto)
    texto = re.sub(r"\$\{[a-z_]+\}", "x", texto)
    return yaml.safe_load(texto)


@pytest.mark.parametrize("nome", ["carga_diaria.yaml.tftpl", "carga_mensal.yaml.tftpl", "carga_tce_mg.yaml.tftpl"])
def test_fluxo_e_yaml_valido_com_operador_da_aws_e_dependencia_que_existe(nome):
    fluxo = _fluxo(nome)
    assert len(fluxo) == 1
    (chave, dag), = fluxo.items()
    assert dag["dag_id"] == chave and re.match(r"^cron\(.+\)$", dag["schedule"])
    tarefas = dag["tasks"]
    for tarefa in tarefas.values():
        assert tarefa["operator"].startswith("airflow.providers.amazon.aws.operators.")
        assert set(tarefa.get("dependencies", [])) <= set(tarefas)
        assert "trigger_rule" not in tarefa and "deferrable" not in tarefa  # o MWAA Serverless ignora os dois


def test_fluxo_diario_respeita_a_ordem_que_a_carga_pede_e_o_sapl_cobre_as_27_ufs():
    tarefas = _fluxo("carga_diaria.yaml.tftpl")["carga_mapa_diaria"]["tasks"]
    sapl = {nome: tarefa for nome, tarefa in tarefas.items() if nome.startswith("sapl_")}
    ufs: list[str] = []
    for tarefa in sapl.values():
        comando = tarefa["overrides"]["containerOverrides"][0]["command"]
        assert comando[:5] == ["python", "-m", "carga_mapa.fontes", "sapl", "--ufs"]
        grupo = comando[5].split(",")
        assert len(grupo) <= 5  # 5 UFs de até 500 s cada cabem no teto de 1 hora por tarefa
        ufs += grupo
        assert "dependencies" not in tarefa  # o SAPL é a primeira leva do fluxo e não espera tarefa nenhuma
    assert sorted(ufs) == sorted(fontes.UFS)
    assert sorted(tarefas["dom_amm"]["dependencies"]) == sorted(sapl)
    assert tarefas["dbt"]["dependencies"] == ["dom_amm"]
    assert tarefas["reserva_pncp"]["invocation_type"] == "Event"


def test_fluxo_diario_nao_baixa_a_tabela_de_municipios_do_ibge():
    """Em 14/12/2026 o servidor do IBGE ficou fora, a tarefa ibge falhou e a execução do dia terminou FAILED por uma
    tabela que quase nunca muda. A tarefa saiu do fluxo, e as do SAPL leem os nomes dos municípios no banco."""
    tarefas = _fluxo("carga_diaria.yaml.tftpl")["carga_mapa_diaria"]["tasks"]
    assert sorted(tarefas) == sorted(["sapl_norte_1", "sapl_norte_2", "sapl_nordeste_1", "sapl_nordeste_2", "sapl_sudeste",
                                      "sapl_sul", "sapl_centro_oeste", "dom_amm", "carga_pncp_assinatura", "reserva_pncp", "indice_de_fora",
                                      "dbt"])
    for nome, tarefa in tarefas.items():
        comando = (tarefa.get("overrides") or {}).get("containerOverrides", [{}])[0].get("command", [])
        assert "ibge" not in comando, nome
        if comando[:3] == ["python", "-m", "carga_mapa.fontes"] and comando[3] in fontes.FONTES:
            ufs = tuple(comando[5].split(",")) if "--ufs" in comando else None
            assert all("contato.fontes.ibge" not in c for c in fontes.comandos(comando[3], "/d", date(2026, 12, 14), ufs)), nome


def test_o_arquivo_da_busca_de_fora_e_montado_no_fluxo_diario_sem_esperar_ninguem_e_com_4_gb():
    tarefas = _fluxo("carga_diaria.yaml.tftpl")["carga_mapa_diaria"]["tasks"]
    tarefa = tarefas["indice_de_fora"]
    assert tarefa["overrides"]["containerOverrides"][0]["command"] == ["python", "-m", "contato.montagem_do_indice_de_fora"]
    assert "dependencies" not in tarefa and tarefa["wait_for_completion"] is False and tarefa["overrides"]["memory"] == "4096"
    assert not any("indice_de_fora" in t.get("dependencies", []) for t in tarefas.values())
    fontes_tf = (PASTA / "terraform" / "fontes.tf").read_text(encoding="utf-8")
    entrega_tf = (PASTA / "terraform" / "compras_edital_de_fora.tf").read_text(encoding="utf-8")
    assert all('Resource = "${aws_s3_bucket.dados.arn}/indice_de_fora/*"' in t or 'resources = ["${aws_s3_bucket.dados.arn}/indice_de_fora/*"]' in t
               for t in (fontes_tf, entrega_tf))
    # as Decisões 155 e 164 (23/12/2026) ligaram as duas chaves: a busca lê o arquivo, e o toque segura a função acordada
    for chave in ("busca_de_fora_no_arquivo", "toque_do_edital_de_fora_ligado"):
        assert re.search(rf'variable "{chave}" \{{[^}}]*default\s*=\s*true', entrega_tf), chave


def test_fluxo_diario_roda_o_leitor_do_pncp_depois_do_dom_amm_e_deixa_o_do_portal_fora():
    from contato.jobs import levantamento

    tarefas = _fluxo("carga_diaria.yaml.tftpl")["carga_mapa_diaria"]["tasks"]
    jobs = PASTA.parent / "contato" / "jobs"
    opcao = re.compile(r'add_argument\(\s*"(--[a-z-]+)"')
    comuns = set(opcao.findall((jobs / "base.py").read_text(encoding="utf-8")))
    # a prova de 17/11/2026 na nuvem, uma rodada de cada leitor: o do PNCP gastou 893 s na consulta das compras de 45
    # dias e 4,44 s por prefeitura (200 em 888 s), e o do portal 1,83 s por prefeitura (100 em 183 s), sem parte fixa
    # o leitor do portal saiu do fluxo em 17/11/2026 (22 de 100 portais recusaram o pedido vindo da nuvem), e volta
    # com a medida dele (1,83 s por prefeitura, sem parte fixa) depois da prova das regiões
    medido = {"carga_pncp_assinatura": (893, 4.44)}
    assert "carga_portal_prefeitura" not in tarefas
    assert not any("carga_portal_prefeitura" in " ".join(t["overrides"]["containerOverrides"][0]["command"])
                   for t in tarefas.values() if "overrides" in t)
    assert "carga_portal_prefeitura" in levantamento.JOBS_DE_CAPTURA  # o job continua existindo e roda à mão
    for nome, (fixo_s, por_prefeitura_s) in medido.items():
        tarefa = tarefas[nome]
        comando = tarefa["overrides"]["containerOverrides"][0]["command"]
        # o leitor é um job do pacote contato e entra direto, porque o carga_mapa.fontes só conhece as fontes de download
        assert comando[:3] == ["python", "-m", f"contato.jobs.{nome}"]
        assert nome in levantamento.JOBS_DE_CAPTURA  # a porta nova sai da rodada já com ordem
        assert len(comando) % 2 == 1
        opcoes = dict(zip(comando[3::2], comando[4::2]))
        assert opcoes["--instancia"] == "venda" and opcoes["--uf"] == "MG"
        # a opção que o job não conhece derruba o contêiner no argparse, com código 2, antes da primeira linha em runs
        assert set(opcoes) <= comuns | set(opcao.findall((jobs / f"{nome}.py").read_text(encoding="utf-8")))
        # o MWAA Serverless dá 1 hora por tarefa: pela medida, o teto de prefeituras cabe em 40 minutos, com 20 de folga
        assert int(opcoes["--max-orgaos"]) > 0
        assert fixo_s + int(opcoes["--max-orgaos"]) * por_prefeitura_s <= 40 * 60
        assert tarefa["dependencies"] == ["dom_amm"]
    # as tabelas derivadas do dbt são visões, então o dbt não espera os leitores e o leitor que falha não segura o dbt
    assert tarefas["dbt"]["dependencies"] == ["dom_amm"]


def test_fluxo_mensal_nao_espera_e_o_tse_so_comeca_depois_da_receita_inteira():
    tarefas = _fluxo("carga_mensal.yaml.tftpl")["carga_mapa_mensal"]["tasks"]
    # uma tarefa só: a Receita passa de 1 hora (o teto da tarefa no MWAA Serverless) e o serviço ignora trigger_rule,
    # então a ordem fica no comando do contêiner, que roda o TSE depois que o comando da Receita (Glue incluído) termina
    assert list(tarefas) == ["receita_e_tse"]
    tarefa = tarefas["receita_e_tse"]
    assert tarefa["wait_for_completion"] is False
    comando = tarefa["overrides"]["containerOverrides"][0]["command"]
    assert comando[:2] == ["sh", "-c"] and len(comando) == 3
    passos = [p.strip() for p in comando[2].split(";")]
    # cada comando tem um teto de tempo, e o comando que passa dele sai com 124 (o _fluxo troca o ${teto_*} por x)
    assert passos[0] == "timeout -k 60 x python -m carga_mapa.fontes receita"
    assert passos[1] == "receita=$?"
    tse = passos[2].split()
    assert tse[:4] == ["timeout", "-k", "60", "x"]
    tse = tse[4:]
    assert tse[:4] == ["python", "-m", "carga_mapa.fontes", "tse"]
    # o TSE grava o bruto da própria pasta, sem levar os arquivos da Receita para bruto/tse/
    assert tse[tse.index("--pasta") + 1] == "/tmp/dados_tse"
    # sem --ufs, o TSE roda nas 27 UFs e no BR (fontes.UFS_TSE): o DF tem candidato da eleição geral de 2022, e o BR
    # traz o presidente e o vice-presidente, que a venda guarda desde a v0.5.4
    assert "--ufs" not in tse
    # o contêiner sai com o maior código dos dois, então a falha de qualquer um aparece no ECS
    assert passos[3:] == ["tse=$?", "exit $((receita > tse ? receita : tse))"]


@pytest.mark.parametrize("nome", ["carga_diaria.yaml.tftpl", "carga_mensal.yaml.tftpl", "carga_tce_mg.yaml.tftpl"])
def test_toda_tarefa_dos_fluxos_tem_uma_nova_tentativa(nome):
    (dag,) = _fluxo(nome).values()
    for nome_da_tarefa, tarefa in dag["tasks"].items():
        # o MWAA Serverless aceita de 0 a 3. A exceção é o leitor das assinaturas (entrada 1016 do registro, 14/12/2026):
        # depois de uma recusa do Portal ele não volta a pedir, e as janelas ficam para a carga seguinte
        esperado = 0 if nome_da_tarefa == "carga_pncp_assinatura" else 1
        assert tarefa["retries"] == esperado


def test_definicao_da_tarefa_leva_o_codigo_da_receita_sem_parametro_no_ssm():
    fontes_tf = (PASTA / "terraform" / "fontes.tf").read_text(encoding="utf-8")
    assert '{ name = "CONTATO_RECEITA_COMPARTILHAMENTO", value = var.receita_compartilhamento }' in fontes_tf
    variaveis = (PASTA / "terraform" / "variables.tf").read_text(encoding="utf-8")
    padrao = re.search(r'variable "receita_compartilhamento" \{[^}]*default\s*=\s*"([^"]*)"', variaveis, re.DOTALL)
    assert padrao and re.fullmatch(r"[A-Za-z0-9]{10,}", padrao.group(1))
    principal = "".join(p.read_text(encoding="utf-8") for p in sorted((PASTA / "terraform").glob("*.tf")))
    assert 'resource "aws_ssm_parameter"' not in principal


def test_fluxo_e_atualizado_quando_o_yaml_muda():
    fontes_tf = (PASTA / "terraform" / "fontes.tf").read_text(encoding="utf-8")
    # o serviço guarda a cópia do YAML na criação, então a descrição leva o resumo dele e muda junto
    assert "md5(local.definicao_fluxo[each.key])" in fontes_tf
    assert "content      = local.definicao_fluxo[each.key]" in fontes_tf


def test_bucket_apaga_a_extracao_mensal_e_o_bruto_da_receita_depois_de_35_dias():
    principal = (PASTA / "terraform" / "main.tf").read_text(encoding="utf-8")
    bloco = principal[principal.index('resource "aws_s3_bucket_lifecycle_configuration" "dados"'):]
    bloco = bloco[:bloco.index("\n}\n")]
    regras = bloco.split("rule {")[1:]
    # a terceira é a do depósito de 1 dia dos textos de fora (Decisão 149, 23/12/2026), conferida em tests/test_deposito_de_um_dia.py
    # e a quarta é a do que já se viu dos editais de fora (Decisão 203, 23/12/2026)
    assert len(regras) == 4 and "transition" not in bloco
    prefixos = [re.search(r'prefix = "([^"]+)"', regra).group(1) for regra in regras]
    assert prefixos == ["receita/mes=", "bruto/receita/", "textos_de_fora/", "editais_vistos/"]
    # as duas da Receita expiram no mesmo prazo, e os ids não se repetem (o S3 recusa id repetido na mesma configuração)
    assert all("days = var.dias_dos_pedacos_receita" in regra and 'status = "Enabled"' in regra for regra in regras[:2])
    ids = re.findall(r'id\s*=\s*"([^"]+)"', bloco)
    assert len(ids) == 4 and len(set(ids)) == 4
    # o arquivo bruto da Receita é o que a varredura sobe em bruto/<fonte>/dt=<dia>/
    assert fontes.chave_do_arquivo("receita", date(2026, 11, 16), "receita/Empresas0.zip").startswith("bruto/receita/")
    variaveis = (PASTA / "terraform" / "variables.tf").read_text(encoding="utf-8")
    assert re.search(r'variable "dias_dos_pedacos_receita" \{[^}]*default\s*=\s*35\b', variaveis, re.DOTALL)
    # os pedaços que o contêiner extrai ficam dentro desse prefixo
    nuvem = (PASTA / "receita_nuvem.py").read_text(encoding="utf-8")
    assert "s3://<balde>/receita/mes=<mês>/utf8/" in nuvem


def test_ecr_guarda_10_imagens_com_etiqueta_e_apaga_a_parte_sem_etiqueta_em_1_dia():
    principal = (PASTA / "terraform" / "main.tf").read_text(encoding="utf-8")
    bloco = principal[principal.index('resource "aws_ecr_lifecycle_policy" "imagem"'):]
    bloco = bloco[:bloco.index("\n}\n")]
    regras = re.findall(r"\{\s*rulePriority\s*=\s*(\d+).*?selection\s*=\s*\{([^}]*)\}", bloco, re.DOTALL)
    assert [numero for numero, _ in regras] == ["1", "2"]
    com_etiqueta, sem_etiqueta = (selecao for _, selecao in regras)
    assert 'tagStatus = "tagged"' in com_etiqueta and 'countType = "imageCountMoreThan"' in com_etiqueta
    assert re.search(r'countNumber = each\.key == "sentido" \? 3 : 10\b', com_etiqueta)  # a do modelo de sentido passa de 1 GB
    assert 'tagStatus = "untagged"' in sem_etiqueta and 'countType = "sinceImagePushed"' in sem_etiqueta
    assert 'countUnit = "days"' in sem_etiqueta and re.search(r"countNumber = 1\b", sem_etiqueta)
    assert bloco.count('type = "expire"') == 2



def test_fluxo_mensal_poe_teto_de_horas_em_cada_comando_pelas_variaveis_do_terraform():
    texto = (PASTA / "fluxos" / "carga_mensal.yaml.tftpl").read_text(encoding="utf-8")
    assert "timeout -k 60 ${teto_receita} python -m carga_mapa.fontes receita;" in texto
    assert "timeout -k 60 ${teto_tse} python -m carga_mapa.fontes tse" in texto
    fontes_tf = (PASTA / "terraform" / "fontes.tf").read_text(encoding="utf-8")
    assert 'teto_receita  = "${var.teto_receita_horas}h"' in fontes_tf
    assert 'teto_tse      = "${var.teto_tse_horas}h"' in fontes_tf
    variaveis = (PASTA / "terraform" / "variables.tf").read_text(encoding="utf-8")
    # o pior caso estimado da Receita é perto de 4 horas, e o TSE levou uns 6 minutos em 16/11/2026
    assert re.search(r'variable "teto_receita_horas" \{[^}]*default\s*=\s*6\b', variaveis, re.DOTALL)
    assert re.search(r'variable "teto_tse_horas" \{[^}]*default\s*=\s*1\b', variaveis, re.DOTALL)


def _blocos_do_alerta() -> dict[str, str]:
    texto = (PASTA / "terraform" / "alerta.tf").read_text(encoding="utf-8")
    blocos = {}
    for achado in re.finditer(r'^(resource|data) "([a-z_0-9]+)" "([a-z_0-9]+)" \{\n(.*?)^\}', texto, re.MULTILINE | re.DOTALL):
        blocos[f"{achado.group(2)}.{achado.group(3)}"] = achado.group(4)
    return blocos


def test_alerta_manda_email_pelo_sns_a_partir_de_cinco_regras():
    blocos = _blocos_do_alerta()
    regras = sorted(nome.split(".")[1] for nome in blocos if nome.startswith("aws_cloudwatch_event_rule."))
    assert regras == ["arquivo_atrasado", "fluxo_falhou", "glue_da_receita_falhou", "leitura_incompleta",
                      "tarefa_parou_com_erro"]
    for regra in regras:
        alvo = blocos[f"aws_cloudwatch_event_target.{regra}"]
        if regra in ("arquivo_atrasado", "leitura_incompleta"):
            # o evento do laço e o da carga das fontes fechadas saem no barramento da captação, e a regra fica nele
            assert "event_bus_name = aws_cloudwatch_event_bus.captacao.name" in blocos[f"aws_cloudwatch_event_rule.{regra}"]
            assert "event_bus_name = aws_cloudwatch_event_bus.captacao.name" in alvo
        else:
            # os eventos dos serviços da AWS só chegam ao barramento padrão, então a regra não leva event_bus_name
            assert "event_bus_name" not in blocos[f"aws_cloudwatch_event_rule.{regra}"]
        assert re.search(rf"rule\s+= aws_cloudwatch_event_rule\.{regra}\.name", alvo)
        assert re.search(r"arn\s+= aws_sns_topic\.alerta\.arn", alvo)
        # toda variável do texto do e-mail sai de um caminho do evento
        caminhos = set(re.findall(r"^\s+([a-z_]+)\s+= \"\$", alvo, re.MULTILINE))
        usadas = set(re.findall(r"<([a-z_]+)>", alvo[alvo.index("input_template"):]))
        assert usadas and usadas <= caminhos, (regra, usadas - caminhos)
        # só a regra publica no tópico
        assert f"aws_cloudwatch_event_rule.{regra}.arn" in blocos["aws_iam_policy_document.alerta"]
    assert 'protocol  = "email"' in blocos["aws_sns_topic_subscription.alerta_email"]
    assert "endpoint  = var.email_alerta" in blocos["aws_sns_topic_subscription.alerta_email"]
    # sem chave KMS: o EventBridge não publica em tópico cifrado sem permissão na chave
    assert "kms_master_key_id" not in blocos["aws_sns_topic.alerta"]
    variaveis = (PASTA / "terraform" / "variables.tf").read_text(encoding="utf-8")
    assert re.search(r'variable "email_alerta" \{[^}]*default\s*=\s*"ramon@bring-data.com"', variaveis, re.DOTALL)


def test_alerta_pega_codigo_diferente_de_zero_glue_que_falha_e_fluxo_que_passa_do_tempo():
    blocos = _blocos_do_alerta()
    tarefa = blocos["aws_cloudwatch_event_rule.tarefa_parou_com_erro"]
    assert "clusterArn = [aws_ecs_cluster.carga.arn]" in tarefa and 'lastStatus = ["STOPPED"]' in tarefa
    assert "exitCode = [{ anything-but = 0 }]" in tarefa and 'stopCode = ["TaskFailedToStart"]' in tarefa
    glue = blocos["aws_cloudwatch_event_rule.glue_da_receita_falhou"]
    assert "jobName = [aws_glue_job.receita.name]" in glue
    assert 'state   = ["FAILED", "TIMEOUT", "ERROR"]' in glue
    fluxo = blocos["aws_cloudwatch_event_rule.fluxo_falhou"]
    for tipo in ("Workflow Run Failed", "Workflow Run Timeout", "Task Timeout"):
        assert f'"MWAA Serverless {tipo}"' in fluxo
    assert "resources = [{ prefix = local.prefixo_fluxos }]" in fluxo


def test_todo_nome_entre_chaves_do_fluxo_e_preenchido_pelo_terraform():
    terraform = (PASTA / "terraform" / "fontes.tf").read_text(encoding="utf-8")
    bloco = terraform[terraform.index("templatefile("):]
    entregues = set(re.findall(r"^\s+([a-z_]+)\s+=", bloco[:bloco.index("})")], re.MULTILINE))
    for nome in ("carga_diaria.yaml.tftpl", "carga_mensal.yaml.tftpl", "carga_tce_mg.yaml.tftpl"):
        pedidos = set(re.findall(r"\$\{([a-z_]+)\}", (PASTA / "fluxos" / nome).read_text(encoding="utf-8")))
        assert pedidos and pedidos <= entregues, (nome, pedidos - entregues)


def test_terraform_nasce_com_o_laco_de_15_minutos_e_log_de_14_dias():
    variaveis = (PASTA / "terraform" / "variables.tf").read_text(encoding="utf-8")
    bloco = re.search(r'variable "intervalo_pncp_minutos" \{(.+?)\n\}', variaveis, re.DOTALL).group(1)
    assert re.search(r"default\s*=\s*15\b", bloco)
    principal = "".join(p.read_text(encoding="utf-8") for p in sorted((PASTA / "terraform").glob("*.tf")))
    assert set(re.findall(r"retention_in_days\s*=\s*(\S+)", principal)) == {"var.dias_de_log"}
    assert re.search(r'variable "dias_de_log" \{[^}]*default\s*=\s*14\b', variaveis, re.DOTALL)
    # Desde 14/12/2026 a palavra google aparece num lugar só, o nome do parâmetro cifrado com a chave da planilha das
    # dúvidas (duvidas.tf). O que continua proibido é recurso ou provedor do Google no Terraform.
    sem_o_parametro = principal.replace("/contato/venda/google_planilhas_conta_de_servico", "")
    for proibido in ("aws_nat_gateway", "aws_eks_cluster", "aws_mwaa_environment", "aws_msk", "google"):
        assert proibido not in sem_o_parametro


def test_glue_da_receita_usa_a_versao_do_pyspark_local_e_o_minimo_de_trabalhadores():
    variaveis = (PASTA / "terraform" / "variables.tf").read_text(encoding="utf-8")
    assert re.search(r'variable "glue_versao" \{[^}]*default\s*=\s*"6\.0"', variaveis, re.DOTALL)
    assert re.search(r'variable "glue_trabalhadores" \{[^}]*default\s*=\s*2\b', variaveis, re.DOTALL)
    # O Glue 6.0 roda o Spark 4.1.1 (docs.aws.amazon.com/glue/latest/dg/release-notes.html, lida em 13/11/2026)
    requisitos = (PASTA.parent / "requirements.txt").read_text(encoding="utf-8")
    assert re.search(r"^pyspark==4\.1\.1$", requisitos, re.MULTILINE)
    glue = (PASTA / "terraform" / "glue.tf").read_text(encoding="utf-8")
    assert 'source = local.script_glue' in glue and '"../receita_spark.py"' not in glue
    assert "receita_spark.py" in glue and 'worker_type       = "G.1X"' in glue
    # o contêiner da varredura chama o job pelo nome e leva os dois arquivos novos na imagem
    assert 'name = "CARGA_GLUE_JOB"' in (PASTA / "terraform" / "fontes.tf").read_text(encoding="utf-8")
    assert "receita_nuvem.py receita_spark.py" in (PASTA / "Dockerfile").read_text(encoding="utf-8")


# ---------- a chamada à função do banco ----------

def test_banco_fora_nao_mexe_no_cursor_e_a_rodada_seguinte_grava(tmp_path):
    from carga_mapa import publicacao as publicacao_laco

    class Recusa(publicacao_laco.BancoMemoria):
        def gravar_publicacoes(self, lista):
            raise publicacao_laco.PublicacaoNaoGravada("a Lambda contato-venda-banco recusou publicacoes.gravar: tempo")

    cfg = laco.Config(grava_publicacao=True)
    fonte = FonteFalsa([compra(n) for n in range(5)])
    armazem = arm.ArmazemPasta(tmp_path)
    resultado = laco.rodar(cfg, cliente_de(fonte), armazem, evento.PublicadorMemoria(), AGORA,
                           registrar=lambda s: None, banco=Recusa())
    assert resultado["modalidades"] == [] and "recusou publicacoes.gravar" in resultado["erros"][0]
    assert armazem.ler("estado/pncp_publicacao_8.json") is None  # o cursor não andou
    memoria = publicacao_laco.BancoMemoria()
    resumo = laco.rodar_modalidade(cfg, 8, cliente_de(fonte), armazem, evento.PublicadorMemoria(), AGORA, banco=memoria)
    assert resumo["publicacoes"] == 5 and len(memoria.publicacoes) == 5
    assert "gravadas" not in resumo  # a conta da tabela antiga compra saiu do resumo em 10/12/2026


def test_sem_o_banco_a_rodada_le_e_nao_chama_a_funcao_do_banco(tmp_path):
    # Até 10/12/2026 o laço mandava cada compra também para a tabela antiga compra, pela operação compras.gravar.
    from contato.lambdas import banco as funcao_banco

    assert "compras.gravar" not in funcao_banco.OPERACOES and "publicacoes.gravar" in funcao_banco.OPERACOES
    resultado = laco.rodar(laco.Config(funcao_banco="contato-venda-banco"), cliente_de(FonteFalsa([compra(1)])),
                           arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria(), AGORA, registrar=lambda s: None)
    assert resultado["erros"] == [] and resultado["modalidades"][0]["novos"] == 1


def test_hora_do_pncp_ganha_o_fuso_e_hora_ruim_fica_nula():
    from carga_mapa import compra as compra_laco

    assert compra_laco._hora("2026-11-13T08:00:01.123") == "2026-11-13T08:00:01-03:00"
    assert compra_laco._hora("31/12/2026") is None and compra_laco._hora(None) is None


def test_a_funcao_do_banco_que_estoura_o_tempo_ganha_tres_chamadas_a_mais():
    # 10/12/2026, 06:08: a carga diária das Câmaras segurou a trava de escrita do banco por mais de 15 s, a função do
    # banco morreu no limite de tempo e o robô de histórico terminou com "recusou publicacoes.gravar: None".
    # Desde 23/12/2026 (item 0.1.18) a regra é a de carga_mapa/rodada.py: 3 repetições, com 2, 4 e 8 s.
    import io

    from carga_mapa import publicacao as publicacao_laco

    estouro = (b'{"errorMessage": "2026-12-10T09:08:30.394Z b712d34f Task timed out after 15.00 seconds", '
               b'"errorType": "Sandbox.Timedout"}')

    class Cliente:
        def __init__(self, respostas):
            self.respostas = list(respostas)
            self.pedidos = []

        def invoke(self, FunctionName, InvocationType, Payload):
            self.pedidos.append(json.loads(Payload)["op"])
            corpo = self.respostas.pop(0)
            erro = {"FunctionError": "Unhandled"} if b"errorMessage" in corpo else {}
            return {"StatusCode": 200, "Payload": io.BytesIO(corpo), **erro}

    pausas: list = []
    linha = {"fonte": "pncp", "chave_origem": "x"}
    ok = json.dumps({"ok": True, "op": "publicacoes.gravar", "resultado": {"gravadas": 1, "marcas": 0}}).encode()
    # a função ocupada na primeira chamada grava na segunda, e o lote não se perde
    cliente = Cliente([estouro, ok])
    banco = publicacao_laco.BancoLambda(cliente, "contato-venda-banco", dormir=pausas.append)
    assert banco.gravar_publicacoes([linha]) == 1
    assert cliente.pedidos == ["publicacoes.gravar"] * 2 and pausas == [2.0]
    pausas.clear()
    # quatro estouros seguidos viram erro, com o texto que a AWS escreveu no lugar do None
    cliente = Cliente([estouro] * 4)
    banco = publicacao_laco.BancoLambda(cliente, "contato-venda-banco", dormir=pausas.append)
    with pytest.raises(publicacao_laco.PublicacaoNaoGravada, match="Task timed out after 15.00 seconds"):
        banco.gravar_publicacoes([linha])
    assert len(cliente.pedidos) == 4 and pausas == [2.0, 4.0, 8.0]
    # a consulta que o banco cancelou por tempo volta como resposta, e também é repetida
    cancelada = b'{"ok": false, "op": "publicacoes.gravar", "erro": "QueryCanceled: canceling statement due to statement timeout"}'
    cliente = Cliente([cancelada, ok])
    assert publicacao_laco.BancoLambda(cliente, "contato-venda-banco", dormir=pausas.append).gravar_publicacoes([linha]) == 1
    # a recusa por outro motivo (pedido malformado, regra do banco) não ganha chamada nova
    recusa = b'{"ok": false, "op": "publicacoes.gravar", "erro": "EventoInvalido: campo desconhecido"}'
    cliente = Cliente([recusa, ok])
    banco = publicacao_laco.BancoLambda(cliente, "contato-venda-banco", dormir=pausas.append)
    with pytest.raises(publicacao_laco.PublicacaoNaoGravada, match="EventoInvalido"):
        banco.gravar_publicacoes([linha])
    assert len(cliente.pedidos) == 1


def test_a_imagem_e_o_terraform_levam_a_gravacao_da_compra():
    assert "armazem.py compra.py evento.py" in (PASTA / "Dockerfile").read_text(encoding="utf-8")
    texto = (PASTA / "terraform" / "laco.tf").read_text(encoding="utf-8")
    assert "CARGA_FUNCAO_BANCO = var.funcao_banco" in texto and '"lambda:InvokeFunction"' in texto
    variaveis = (PASTA / "terraform" / "variables.tf").read_text(encoding="utf-8")
    assert re.search(r'variable "funcao_banco" \{[^}]*default\s*=\s*"contato-venda-banco"', variaveis, re.DOTALL)
    assert laco.config_do_ambiente({"CARGA_FUNCAO_BANCO": "contato-venda-banco"}).funcao_banco == "contato-venda-banco"
    assert laco.config_do_ambiente({}).funcao_banco == ""


# ---------- o pdftotext na imagem da varredura (17/11/2026) ----------

def _alvo_do_dockerfile(nome: str) -> str:
    """O trecho do Dockerfile de um alvo, do FROM dele até o FROM seguinte, com a linha quebrada por barra emendada."""
    texto = (PASTA / "Dockerfile").read_text(encoding="utf-8").replace("\\\n", " ")
    alvos = [alvo for alvo in re.split(r"(?m)^(?=FROM\s)", texto) if re.match(rf"FROM\s+\S+\s+AS\s+{nome}\b", alvo)]
    assert len(alvos) == 1, nome
    return alvos[0]


def test_imagem_da_varredura_instala_o_pdftotext_que_o_leitor_do_pncp_chama():
    # O leitor do PNCP (contato/fontes/pncp_assinatura.py) tira o texto do edital em PDF pelo pdftotext. No Debian da
    # python:3.13-slim o programa vem do pacote poppler-utils, em /usr/bin/pdftotext. A imagem 0.5.8 nasceu sem ele, e
    # nela o texto_pdf devolve vazio: o edital em PDF conta como "sem_edital" e a rodada não grava pessoa nem porta.
    alvo = _alvo_do_dockerfile("fontes")
    assert alvo.startswith("FROM python:3.13-slim AS fontes")
    comandos = [linha for linha in alvo.splitlines() if linha.startswith("RUN ") and "apt-get install" in linha]
    assert comandos, "o alvo fontes não instala pacote do sistema"
    instalados = {
        palavra
        for comando in comandos
        for trecho in re.findall(r"apt-get install\s+([^&;]+)", comando)
        for palavra in trecho.split() if not palavra.startswith("-")
    }
    assert "poppler-utils" in instalados
    # a imagem slim nasce sem a lista de pacotes, então a instalação só acha o pacote depois do apt-get update
    assert all(re.search(r"apt-get update\s+&&\s+apt-get install", comando) for comando in comandos)
    # a Lambda do laço não lê edital e continua sem pacote do sistema
    assert "apt-get" not in _alvo_do_dockerfile("laco")


# ---------- a queda do Portal no meio do lote (09/12/2026) ----------


def cliente_que_volta(fonte: FonteQueCai, pausas: list[float], volta_na: int = 1) -> pncp.Cliente:
    """O cliente do teste que anota as pausas do laço. O Portal volta a responder na pausa de número volta_na."""
    relogio = iter(range(10_000_000))

    def dormir(segundos: float) -> None:
        if segundos == laco.PAUSA_TENTATIVA_S:
            pausas.append(segundos)
            if len(pausas) >= volta_na:
                fonte.fora.clear()

    return pncp.Cliente(buscar=fonte, dormir=dormir, relogio=lambda: next(relogio) * 0.001)


def test_ler_novos_com_parcial_devolve_o_que_leu_antes_da_queda_e_sem_avanco_o_erro_sobe():
    fonte = FonteQueCai(compras_do_dia("2026-11-12", 230), fora={4})
    with pytest.raises(pncp.FonteFora):  # sem parcial, a queda na página 4 joga fora as páginas 1 a 3
        laco.ler_novos(cliente_de(fonte), laco.ROTA_RESERVA, ONTEM, 8, None)
    lido = laco.ler_novos(cliente_de(fonte), laco.ROTA_RESERVA, ONTEM, 8, None, parcial=True)
    assert (len(lido["novos"]), lido["cursor"]["pagina"], lido["fim"]) == (150, 3, False)
    assert "pagina 4" in lido["erro"] and lido["paginas"] == 5  # a 1, a 5, e o pedaço abaixo da que caiu: a 3, a 2 e a 1
    with pytest.raises(pncp.FonteFora):  # do cursor em diante a leitura não anda, e o erro sobe
        laco.ler_novos(cliente_de(fonte), laco.ROTA_RESERVA, ONTEM, 8, lido["cursor"], parcial=True)
    fonte.fora.clear()
    resto = laco.ler_novos(cliente_de(fonte), laco.ROTA_RESERVA, ONTEM, 8, lido["cursor"], parcial=True)
    assert (len(resto["novos"]), resto["fim"], resto["erro"]) == (80, True, None)


def test_reserva_guarda_as_paginas_lidas_quando_o_portal_cai_no_meio_do_lote(tmp_path):
    fonte = FonteQueCai(compras_do_dia("2026-11-12", 430, abertas=430), fora={5})  # 9 páginas, e a 5 responde 503
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    pausas, linhas = [], []
    resultado = laco.reconciliar(laco.Config(paginas_max=250), cliente_que_volta(fonte, pausas, volta_na=99), armazem,
                                 publicador, MANHA, None, registrar=linhas.append)
    resumo = resultado["modalidades"][0]
    dia = resumo["dias"][0]
    # as páginas 1 e 9 a 6 do lote de 10 viraram evento e ponto guardado, em vez de se perderem com a queda na página 5
    assert (dia["pagina"], dia["itens"], dia["eventos"], dia["fim"]) == (5, 230, 230, False)
    assert arm.ler_json(armazem, CHAVE_RESERVA)["passadas"]["2026-11-12"]["proxima"] == 5
    assert "pagina 5" in dia["erro"] and "pagina 5" in json.loads(linhas[0])["erro"]
    # a página 5 ganhou 2 tentativas a mais, e a rodada que andou não termina como erro
    assert (pausas, dia["novas_tentativas"]) == ([laco.PAUSA_TENTATIVA_S] * 2, 2)
    assert resumo["sem_avanco"] == [] and laco.falha_da_reserva(resultado) is None

    fonte.fora.clear()
    resultado, segunda = reserva(fonte, armazem, publicador)
    assert (segunda["dias"][0]["da_pagina"], segunda["fim"], segunda["itens"]) == (5, True, 200)
    chaves = chaves_dos_eventos(publicador)
    assert len(chaves) == 430 and len(set(chaves)) == 430  # o lote parcial e a retomada não repetiram evento


def test_reserva_tenta_de_novo_a_pagina_que_falhou_e_fecha_o_dia_na_mesma_chamada(tmp_path):
    fonte = FonteQueCai(compras_do_dia("2026-11-12", 430, abertas=430), fora={5})
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    pausas = []
    resultado = laco.reconciliar(laco.Config(paginas_max=250), cliente_que_volta(fonte, pausas, volta_na=1), armazem,
                                 publicador, MANHA, None, registrar=lambda s: None)
    resumo = resultado["modalidades"][0]
    dia = resumo["dias"][0]
    assert (dia["fim"], dia["itens"], dia["erro"], resumo["faltam"]) == (True, 430, None, [])
    assert pausas == [laco.PAUSA_TENTATIVA_S] and laco.falha_da_reserva(resultado) is None
    chaves = chaves_dos_eventos(publicador)
    assert len(chaves) == 430 and len(set(chaves)) == 430


def test_reserva_que_nao_anda_nenhuma_pagina_so_vira_erro_depois_das_duas_tentativas_a_mais(tmp_path):
    fonte = FonteQueCai(compras_do_dia("2026-11-12", 430, abertas=430), fora={1})
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    pausas = []
    resultado = laco.reconciliar(laco.Config(paginas_max=250), cliente_que_volta(fonte, pausas, volta_na=99), armazem,
                                 publicador, MANHA, None, registrar=lambda s: None)
    resumo = resultado["modalidades"][0]
    assert pausas == [laco.PAUSA_TENTATIVA_S] * laco.TENTATIVAS_A_MAIS == [20.0, 20.0]
    assert (resumo["sem_avanco"], resumo["itens"], publicador.entradas) == ([ONTEM], 0, [])
    assert "sem avanco" in laco.falha_da_reserva(resultado) and "pagina 1" in laco.falha_da_reserva(resultado)


def test_nenhuma_tarefa_do_fluxo_diario_espera_o_leitor_das_assinaturas():
    """Desde 14/12/2026 o leitor sai com o código 75 quando deixa janela da consulta para a próxima rodada ou leva recusa
    do Portal (decisão 1014 do registro do Escritório), e a tarefa dele aparece como falha nesse dia. Nada pode depender
    dela: o dbt e as outras tarefas rodam do mesmo jeito."""
    tarefas = _fluxo("carga_diaria.yaml.tftpl")["carga_mapa_diaria"]["tasks"]
    assert tarefas["carga_pncp_assinatura"]["dependencies"] == ["dom_amm"]
    assert tarefas["dbt"]["dependencies"] == ["dom_amm"]
    assert [nome for nome, tarefa in tarefas.items() if "carga_pncp_assinatura" in tarefa.get("dependencies", [])] == []
    # sem nova tentativa (entrada 1016): depois de uma recusa a leitura não volta ao Portal, e as outras seguem com 1
    assert tarefas["carga_pncp_assinatura"]["retries"] == 0
    # a regra que manda o e-mail pega qualquer código diferente de 0 de qualquer contêiner do cluster
    alerta = (PASTA / "terraform" / "alerta.tf").read_text(encoding="utf-8")
    assert "{ containers = { exitCode = [{ anything-but = 0 }] } }," in alerta


# ---------- a leitura cortada no meio do pedaço não joga fora o que o Portal disse do total (25/12/2026) ----------

ENTROU = {"numeroControlePNCP": "9001-1-000001/2026", "objetoCompra": "ENTROU"}


@pytest.mark.parametrize("antes_do_corte", ["entra", "sai"])
def test_a_subida_que_uma_resposta_jogada_fora_mostrou_nao_se_perde(antes_do_corte):
    # Na parte já lida entra uma compra e sai outra, uma antes e a outra depois do corte, e o total volta ao de antes. A resposta do meio
    # mostra a mudança, e o tempo acaba antes de o pedaço ser guardado.
    fonte, hoje, corte = FonteFalsa([compra(n) for n in range(1000)]), date(2026, 11, 20), {"em": None}
    passos = [lambda: fonte.itens.insert(0, {**fonte.itens[0], **ENTROU}), lambda: fonte.itens.pop(10)][::1 if antes_do_corte == "entra" else -1]

    def busca(url: str) -> tuple[int, bytes]:
        if len(fonte.urls) == corte["em"]:
            passos[0]()
        return fonte(url)

    def le(cursor: dict | None, tem_tempo=lambda: True) -> dict:
        return laco.ler_novos(cliente_de(busca), "publicacao", DIA, 8, cursor, paginas_max=10, tem_tempo=tem_tempo, fecha=hoje)

    lido = le(None)
    corte["em"] = len(fonte.urls) + 1  # depois da página do ponto, e antes da de cima do pedaço
    lido = le(lido["cursor"], lambda: len(fonte.urls) <= corte["em"])
    assert not lido["fim"] and len(fonte.itens) != 1000
    passos[1]()
    while not lido["fim"]:
        lido = le(lido["cursor"])
    assert len(fonte.itens) == 1000 and lido["faltam"]  # e quem chama não dá o dia por lido


def test_quem_tenta_de_novo_com_o_mesmo_ponto_depois_da_queda_nao_perde_a_subida():
    fonte, hoje = FonteFalsa([compra(n) for n in range(100)]), date(2026, 11, 20)
    lido = laco.ler_novos(cliente_de(fonte), "publicacao", DIA, 8, None, paginas_max=1, fecha=hoje)
    ponto, urls = lido["cursor"], len(fonte.urls)

    def cai_na_segunda(url: str) -> tuple[int, bytes]:
        if len(fonte.urls) > urls:
            return 500, b""
        fonte.itens.insert(0, {**fonte.itens[0], **ENTROU})
        return fonte(url)

    ultimo = ponto["ultimo"]
    with pytest.raises(pncp.FonteFora):
        laco.ler_novos(cliente_de(cai_na_segunda), "publicacao", DIA, 8, ponto, fecha=hoje)
    assert ultimo == 100 and ponto["subiu"] and ponto["ultimo"] == 101
    fonte.itens.pop(10)
    while not lido["fim"]:
        lido = laco.ler_novos(cliente_de(fonte), "publicacao", DIA, 8, lido["cursor"], fecha=hoje)
    assert lido["faltam"]


class Corte:
    """No pedido `em` entra uma compra na parte já lida, o Portal responde com o total maior, e a rodada termina ali sem guardar a página.
    "queda" é o Portal que cai dali em diante, "banco" é o banco que recusa o lote, e "morte" é a nuvem que mata a função no pedido seguinte
    (ou na gravação do lote, em "morte no banco"): nem o que roda no fim dela acontece, e o armazém não recebe mais nada."""

    def __init__(self, fonte: FonteFalsa, modo: str) -> None:
        self.fonte, self.modo, self.em, self.caiu, self.morto = fonte, modo, None, False, False

    def __call__(self, url: str) -> tuple[int, bytes]:
        if self.caiu and self.modo == "morte":
            self.morto = True
            raise KeyboardInterrupt
        if self.caiu and self.modo == "queda":
            self.fonte.urls.append(url)
            return 500, b""
        if len(self.fonte.urls) + 1 == self.em:
            self.fonte.itens.insert(0, {**self.fonte.itens[0], **ENTROU})
            self.caiu = True
        return self.fonte(url)

    def armazem(self, pasta: Path):
        corte = self

        class Armazem(arm.ArmazemPasta):
            def gravar(self, nome: str, corpo: bytes) -> None:
                if not corte.morto:
                    super().gravar(nome, corpo)

        return Armazem(str(pasta))

    def recusa_no(self, banco):
        grava = banco.gravar_publicacoes

        def gravar(lista: list[dict]) -> int:
            if self.caiu and self.modo == "banco":
                raise laco.publicacao.PublicacaoNaoGravada("o banco recusou")
            if self.caiu and self.modo == "morte no banco":
                self.morto = True
                raise KeyboardInterrupt
            return grava(lista)

        banco.gravar_publicacoes = gravar
        return banco

    def roda(self, rodada) -> None:
        """Uma rodada com o corte no segundo pedido dela, e a volta do que caiu. Antes da rodada seguinte sai uma compra já lida."""
        self.em = len(self.fonte.urls) + 2
        try:
            rodada()
        except (KeyboardInterrupt, laco.publicacao.PublicacaoNaoGravada):
            pass
        assert self.caiu
        self.modo = self.em = None
        self.caiu = self.morto = False
        self.fonte.itens.pop(10)


@pytest.mark.parametrize("modo", ["queda", "banco", "morte"])
def test_a_releitura_das_6h_as_11h_cortada_guarda_a_subida_e_a_compra_que_entrou_e_lida(modo, tmp_path):
    fonte = FonteFalsa([compra(n) for n in range(1000)])
    corte = Corte(fonte, modo)
    armazem, banco = corte.armazem(tmp_path), corte.recusa_no(laco.publicacao.BancoMemoria())

    linhas: list[str] = []

    def chamada(quando: str, tem_tempo=lambda: True) -> dict:
        return laco.reconciliar(laco.Config(paginas_max=250), cliente_de(corte), armazem, evento.PublicadorMemoria(),
                                datetime.fromisoformat(quando), tem_tempo=tem_tempo, registrar=linhas.append, banco=banco)["modalidades"][0]

    def passada() -> dict:
        return arm.ler_json(armazem, arm.chave_reserva(laco.ROTA_RESERVA, 8))["passadas"]["2026-11-13"]

    chamada("2026-11-14T06:00:00", lambda: len(fonte.urls) < 12)  # para no meio da lista
    assert not passada()["subiu"] and passada()["total"] == 1000
    corte.roda(lambda: chamada("2026-11-14T06:20:00"))
    assert passada()["subiu"] and passada()["total"] == 1001
    if modo != "morte":  # o registro da chamada cortada traz o menor e o maior total, com a resposta que ela jogou fora
        assert json.loads(linhas[-1])["declarados"] == {"20261113": [1000, 1001]}
    for quando in ("06:40", "07:20", "07:40"):
        if chamada(f"2026-11-14T{quando}:00")["fim"]:
            break
    else:
        raise AssertionError("o dia nao fechou")
    assert _faltam(fonte, _do_bruto(tmp_path), "dataAtualizacaoGlobal") == []


@pytest.mark.parametrize("modo", ["banco", "morte no banco"])
@pytest.mark.parametrize("depois", ["08:20", "08:40"])
def test_a_lista_vazia_so_fecha_quando_nada_foi_visto_entre_as_duas_leituras_nem_mesmo_num_lote_perdido(depois, modo, tmp_path):
    # Às 06:20 a lista vem vazia sem prova. Às 06:40 ela mostra a compra, e o banco recusa o lote ou a função morre na gravação dele. A
    # espera de quase 2 horas recomeça.
    fonte = FonteFalsa([])
    corte = Corte(fonte, modo)
    armazem, banco = corte.armazem(tmp_path), corte.recusa_no(laco.publicacao.BancoMemoria())

    def chamada(quando: str) -> dict:
        return laco.reconciliar(laco.Config(paginas_max=250), cliente_de(corte), armazem, evento.PublicadorMemoria(),
                                datetime.fromisoformat(f"2026-11-14T{quando}:00"), registrar=lambda s: None, banco=banco)["modalidades"][0]

    assert not chamada("06:20")["fim"]
    fonte.itens = [compra(1)]
    corte.caiu = True
    if modo == "banco":
        assert chamada("06:40")["erro_de_gravacao"]
    else:
        with pytest.raises(KeyboardInterrupt):
            chamada("06:40")
    corte.caiu, corte.morto, fonte.itens = False, False, []
    assert not chamada(depois)["fim"]
    fonte.itens = [compra(1)]
    assert chamada("09:20")["fim"] and _faltam(fonte, _do_bruto(tmp_path), "dataAtualizacaoGlobal") == []


@pytest.mark.parametrize("quantas, fecha", [(49, True), (50, False)])
def test_o_dia_que_mostrou_uma_pagina_cheia_num_lote_perdido_nao_fecha_vazio_sem_prova(quantas, fecha, tmp_path):
    # Às 06:00 a lista mostra as compras, e a função morre na gravação do lote. Depois ela vem vazia sem prova, com 2 horas entre uma vez e
    # a outra. Quem já declarou uma página cheia não esvazia em poucas horas, e só o total anotado antes da morte diz isso.
    fonte = FonteFalsa([compra(n) for n in range(quantas)])
    corte = Corte(fonte, "morte no banco")
    armazem, banco = corte.armazem(tmp_path), corte.recusa_no(laco.publicacao.BancoMemoria())

    def chamada(quando: str) -> dict:
        return laco.reconciliar(laco.Config(paginas_max=250), cliente_de(corte), armazem, evento.PublicadorMemoria(),
                                datetime.fromisoformat(f"2026-11-14T{quando}:00"), registrar=lambda s: None, banco=banco)["modalidades"][0]

    corte.caiu = True
    with pytest.raises(KeyboardInterrupt):
        chamada("06:00")
    corte.caiu, corte.morto, fonte.itens = False, False, []
    assert not chamada("06:20")["fim"]
    assert chamada("08:20")["fim"] is fecha
