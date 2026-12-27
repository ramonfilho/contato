"""A tabela publicacao, o registro de leitura e a releitura dos dias incompletos (migração 0006, 08/12/2026).

O banco é o Postgres de teste, pela Lambda banco chamada direto, e o PNCP é a FonteFalsa de test_carga_mapa, sem rede.
"""
from __future__ import annotations

import contextlib
import json
import re
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from carga_mapa import armazem as arm  # noqa: E402
from carga_mapa import evento, laco, permissoes, pncp  # noqa: E402
from carga_mapa import publicacao as leitor  # noqa: E402
from contato import db, publicacao  # noqa: E402
from contato.lambdas import banco  # noqa: E402
from tests.test_carga_mapa import ENTROU, PASTA, Corte, FonteFalsa, cliente_de  # noqa: E402
from tests.test_lambdas import FUNCAO_BANCO, InvocadorLocal, na_banco, url_dona  # noqa: E402, F401

AGORA = datetime(2026, 12, 8, 12, 30, 0)
CAMPO = pncp.CAMPO_HORA["publicacao"]


def item(n: int, dia: str = "2026-12-08", **mudar) -> dict:
    """Uma compra do PNCP como a API devolve, com os campos que a tabela publicacao guarda."""
    hora = f"{dia}T08:{n // 60 % 60:02d}:{n % 60:02d}"
    base = {
        "numeroControlePNCP": f"{n:014d}-1-000001/2026",
        "dataPublicacaoPncp": hora,
        "dataAtualizacaoGlobal": hora,
        "dataAberturaProposta": None,
        "dataEncerramentoProposta": None,
        "objetoCompra": f"objeto {n}",
        "modalidadeId": 8,
        "modalidadeNome": "Dispensa",
        "modoDisputaNome": "Dispensa Com Disputa",
        "processo": f"{n}/2026",
        "srp": False,
        "amparoLegal": {"nome": "Lei 14.133/2021, Art. 75, II"},
        "valorTotalEstimado": 48000.0,
        "valorTotalHomologado": None,
        "situacaoCompraId": 1,
        "situacaoCompraNome": "Divulgada no PNCP",
        "linkSistemaOrigem": "https://exemplopolis.mg.gov.br/compras/1",
        "usuarioNome": "Sistema de Compras Exemplo",
        "orgaoEntidade": {"cnpj": f"{n:014d}", "razaoSocial": f"MUNICIPIO {n}", "esferaId": "M", "poderId": "E"},
        "unidadeOrgao": {"ufSigla": "MG", "codigoIbge": "3106200", "municipioNome": "Exemplópolis",
                         "codigoUnidade": "1", "nomeUnidade": "Prefeitura Municipal"},
    }
    base.update(mudar)
    return base


LINHA = leitor.linha(item(1, "2026-11-13"), CAMPO)
LEITURA = leitor.leitura("20261113", 8, 4)


def ler(url: str, consulta: str) -> list:
    con = db.conectar("venda", url)
    try:
        return list(con.execute(consulta))
    finally:
        con.close()


def quantas(url: str, tabela: str) -> int:
    return ler(url, f"SELECT COUNT(*) AS n FROM {tabela}")[0]["n"]


# ---------- o banco: as três operações novas da Lambda banco ----------

def test_publicacoes_gravar_grava_a_compra_do_pncp_e_a_segunda_leitura_so_atualiza(na_banco):
    linhas = leitor.linhas([item(1, "2026-11-13"),
                            item(2, "2026-11-13", srp=True, situacaoCompraId=3, valorTotalHomologado=41000.5)], CAMPO)
    r = banco.handler({"op": "publicacoes.gravar", "publicacoes": linhas}, None)
    assert r == {"ok": True, "op": "publicacoes.gravar",
                 "resultado": {"gravadas": 2, "marcas": 0, "erro_marca": None}}
    antes = {linha["chave_origem"]: linha for linha in ler(na_banco, "SELECT * FROM publicacao")}
    uma = antes[item(1)["numeroControlePNCP"]]
    assert (uma["fonte"], uma["etapa"], uma["esfera"], uma["poder"]) == ("pncp", "compra", "M", "E")
    assert uma["publicada_em"] == "2026-11-13T08:00:01-03:00" and uma["plataforma"] == "Sistema de Compras Exemplo"
    assert (uma["registro_preco"], uma["cancelada"], uma["valor_final"]) == (0, 0, None)
    # a lista de compras do PNCP não traz fornecedor, vigência, adesão nem o endereço do documento
    assert all(uma[coluna] is None
               for coluna in ("fornecedor_cnpj", "fornecedor", "vigencia_fim", "permite_adesao", "documento_url"))
    outra = antes[item(2)["numeroControlePNCP"]]
    assert (outra["registro_preco"], outra["cancelada"], outra["valor_final"]) == (1, 1, 41000.5)

    alterada = leitor.linhas([item(1, "2026-11-13", objetoCompra="objeto alterado")], CAMPO)
    r = banco.handler({"op": "publicacoes.gravar", "publicacoes": alterada}, None)
    assert r["ok"] is True and r["resultado"]["gravadas"] == 1
    depois = {linha["chave_origem"]: linha for linha in ler(na_banco, "SELECT * FROM publicacao")}
    assert len(depois) == 2
    assert depois[uma["chave_origem"]]["objeto"] == "objeto alterado"
    assert depois[uma["chave_origem"]]["lido_em"] == uma["lido_em"]  # a primeira leitura fica


def test_leituras_gravar_conta_o_dia_no_banco_e_guarda_a_primeira_leitura(na_banco):
    do_dia_13 = [item(n, "2026-11-13") for n in range(3)]
    outras = [item(10, "2026-11-14"), item(11, "2026-11-13", modalidadeId=6)]
    banco.handler({"op": "publicacoes.gravar", "publicacoes": leitor.linhas(do_dia_13 + outras, CAMPO)}, None)
    r = banco.handler({"op": "leituras.gravar", "leituras": [leitor.leitura("20261113", 8, 4)]}, None)
    assert r["ok"] is True, r
    (primeira,) = r["resultado"]["leituras"]
    assert (primeira["fonte"], primeira["lista"], primeira["pedaco"], primeira["dia"]) == (
        "pncp", "compra/8", "2026-11-13", "2026-11-13")
    # a contagem é do banco: as 3 dispensas do dia 13, sem a do dia 14 e sem a de outra modalidade
    assert (primeira["total_fonte"], primeira["total_gravado"]) == (4, 3)
    assert primeira["primeira_leitura_em"] == primeira["lido_em"]
    assert not laco.completo(primeira)

    banco.handler({"op": "publicacoes.gravar", "publicacoes": leitor.linhas([item(3, "2026-11-13")], CAMPO)}, None)
    r = banco.handler({"op": "leituras.gravar",
                       "leituras": [leitor.leitura("20261113", 8, 4), leitor.leitura("20261114", 8, 1)]}, None)
    assert r["ok"] is True, r
    segunda, do_dia_14 = r["resultado"]["leituras"]
    assert (segunda["total_fonte"], segunda["total_gravado"]) == (4, 4) and laco.completo(segunda)
    assert segunda["primeira_leitura_em"] == primeira["primeira_leitura_em"]  # a primeira leitura fica
    assert do_dia_14["total_gravado"] == 1

    r = banco.handler({"op": "leituras.ler", "fonte": "pncp", "lista": "compra/8", "desde": "2026-11-14"}, None)
    assert [linha["dia"] for linha in r["resultado"]["leituras"]] == ["2026-11-14"]
    r = banco.handler({"op": "leituras.ler", "fonte": "pncp", "lista": "compra/8", "desde": "2026-11-01"}, None)
    assert [linha["dia"] for linha in r["resultado"]["leituras"]] == ["2026-11-13", "2026-11-14"]
    assert quantas(na_banco, "progresso_da_leitura_por_data_e_fonte") == 2


@pytest.mark.parametrize("pedido", [
    {"op": "publicacoes.gravar", "publicacoes": [{**LINHA, "sql": "DROP TABLE publicacao"}]},
    {"op": "publicacoes.gravar", "publicacoes": [{**LINHA, "etapa": "edital"}]},
    {"op": "publicacoes.gravar", "publicacoes": [{k: v for k, v in LINHA.items() if k != "chave_origem"}]},
    {"op": "publicacoes.gravar", "publicacoes": [LINHA], "outro": 1},
    {"op": "leituras.gravar", "leituras": [{**LEITURA, "dia": "13/11/2026"}]},
    {"op": "leituras.gravar", "leituras": [{**LEITURA, "total_fonte": -1}]},
    {"op": "leituras.ler", "fonte": "pncp", "lista": "compra/8"},
])
def test_pedido_fora_do_formato_e_recusado_sem_gravar(na_banco, pedido):
    r = banco.handler(pedido, None)
    assert r["ok"] is False, r
    assert quantas(na_banco, "publicacao") == 0 and quantas(na_banco, "progresso_da_leitura_por_data_e_fonte") == 0


def test_o_leitor_manda_os_campos_que_o_banco_confere_e_a_permissao_cobre_as_tabelas_novas():
    # a linha da compra não leva os três campos da migração 0007, que só o contrato preenche (test_contratos_pncp.py)
    assert set(LINHA) == set(publicacao.CAMPOS) - {"chave_compra", "link_fonte", "tipo"}
    assert set(LEITURA) == set(publicacao.CAMPOS_LEITURA)
    assert {"publicacoes.gravar", "leituras.gravar", "leituras.ler"} <= set(banco.OPERACOES)
    assert {"publicacao", "progresso_da_leitura_por_data_e_fonte"} <= set(permissoes.ESCRITA)


# ---------- o laço: a gravação, o registro e a releitura ----------

def pecas(tmp_path):
    return arm.ArmazemPasta(str(tmp_path)), evento.PublicadorMemoria()


def marcar_completos(memoria: leitor.BancoMemoria, agora: datetime, *menos: str) -> None:
    """Põe no registro, como completos (zero de zero), os dias fechados que o teste não quer reler."""
    for data in laco.dias_fechados(agora):
        if data.isoformat() not in menos:
            memoria.gravar_leituras([leitor.leitura(data.strftime("%Y%m%d"), 8, 0)])


def test_o_dia_completo_tem_o_total_da_fonte_inteiro():
    assert laco.completo({"total_fonte": 100, "total_gravado": 100}) is True
    assert laco.completo({"total_fonte": 100, "total_gravado": 101}) is True  # a compra que saiu da lista continua no banco
    assert laco.completo({"total_fonte": 100, "total_gravado": 99}) is False  # com o corte de 98% ela nunca mais era lida
    assert laco.completo({"total_fonte": 0, "total_gravado": 0}) is True
    assert laco.completo({"total_fonte": None, "total_gravado": 5}) is True  # a fonte não disse o total
    assert laco.completo(None) is False  # o dia sem linha no registro ainda não foi conferido
    assert (laco.DIAS_CONFERIDOS, laco.DIAS_ATE_ALERTA) == (30, 2)
    fechados = [data.isoformat() for data in laco.dias_fechados(AGORA)]
    assert fechados[:2] == ["2026-12-05", "2026-12-04"] and fechados[-1] == "2026-11-08" and len(fechados) == 28


def test_rodada_grava_a_publicacao_e_o_registro_dos_dias_abertos(tmp_path):
    itens = ([item(n, "2026-12-08") for n in range(3)] + [item(n, "2026-12-07") for n in range(10, 12)]
             + [item(20, "2026-12-06")])
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    cfg = laco.Config(grava_publicacao=True)
    fonte = FonteFalsa(itens)
    resumo = laco.rodar_modalidade(cfg, 8, cliente_de(fonte), armazem, publicador, AGORA, banco=memoria)
    assert resumo["fim"] is True
    assert (resumo["novos"], resumo["publicacoes"]) == (6, 6)
    registro = {pedaco: (linha["total_fonte"], linha["total_gravado"])
                for (_, _, pedaco), linha in memoria.leituras.items()}
    assert registro == {"2026-12-08": (3, 3), "2026-12-07": (2, 2), "2026-12-06": (1, 1)}
    # a rodada seguinte não acha compra nova e o registro continua dizendo o total do dia
    resumo = laco.rodar_modalidade(cfg, 8, cliente_de(fonte), armazem, publicador, AGORA + timedelta(minutes=15),
                                   banco=memoria)
    assert (resumo["novos"], resumo["publicacoes"]) == (0, 0)
    assert memoria.leituras[("pncp", "compra/8", "2026-12-08")]["total_gravado"] == 3


def test_sem_a_chave_o_laco_nao_toca_a_tabela_nova_nem_rele(tmp_path):
    assert laco.config_do_ambiente({}).grava_publicacao is False
    assert laco.config_do_ambiente({"CARGA_GRAVA_PUBLICACAO": "1"}).grava_publicacao is True
    armazem, publicador = pecas(tmp_path)
    cliente = cliente_de(FonteFalsa([item(n, "2026-12-08") for n in range(3)]))
    resultado = laco.rodar(laco.Config(), cliente, armazem, publicador, AGORA, registrar=lambda _: None)
    assert resultado["erros"] == []
    (resumo,) = resultado["modalidades"]
    assert resumo["publicacoes"] == 0 and "releitura" not in resumo
    assert resultado["pedidos"] == 3  # só as listas de hoje, de ontem e de anteontem


def test_rodar_com_a_chave_confere_os_dias_fechados_depois_dos_dias_abertos(tmp_path):
    itens = [item(n, "2026-12-08") for n in range(3)] + [item(n, "2026-12-03") for n in range(100, 160)]
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    cfg = laco.Config(grava_publicacao=True, paginas_releitura=60)
    resultado = laco.rodar(cfg, cliente_de(FonteFalsa(itens)), armazem, publicador, AGORA, registrar=lambda _: None,
                           banco=memoria)
    assert resultado["erros"] == []
    releitura = resultado["modalidades"][0]["releitura"]
    # os 27 dias fechados sem compra custam 2 pedidos cada (a lista vazia e a prova), e o dia 03/12 custa 3 (a 1, a 2 e a 1)
    assert releitura["paginas"] == 57 and releitura["abaixo"] == [] and releitura["erro"] is None
    assert memoria.leituras[("pncp", "compra/8", "2026-12-03")]["total_gravado"] == 60
    assert len(memoria.publicacoes) == 63
    assert len(memoria.leituras) == 31  # os 3 dias abertos e os 28 fechados


def test_releitura_anda_em_lotes_e_a_rodada_seguinte_continua_do_cursor(tmp_path):
    dia = "2026-12-04"
    itens = [item(n, dia) for n in range(120)]  # 3 páginas de 50
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    memoria.gravar_publicacoes(leitor.linhas(itens[:40], CAMPO))
    memoria.gravar_leituras([leitor.leitura("20261204", 8, 120)])  # o banco tem 40 das 120
    marcar_completos(memoria, AGORA, dia)
    cfg = laco.Config(grava_publicacao=True, paginas_releitura=2)
    fonte = FonteFalsa(itens)
    chave = ("pncp", "compra/8", dia)

    def rodada(agora: datetime) -> dict:
        return laco.reler_incompletos(cfg, 8, cliente_de(fonte), armazem, publicador, agora, lambda: True, memoria)

    primeira = rodada(AGORA)
    assert (primeira["dias"], primeira["paginas"], primeira["novos"]) == ([dia], 3, 100)
    assert primeira["abaixo"] == [dia] and primeira["alertas"] == []
    assert memoria.leituras[chave]["total_gravado"] == 100
    estado = arm.ler_json(armazem, arm.chave_releitura("publicacao", 8))
    assert estado["cursores"][dia]["pagina"] == 2 and dia not in estado["relidos"]

    segunda = rodada(AGORA + timedelta(minutes=15))
    assert (segunda["paginas"], segunda["novos"], segunda["abaixo"]) == (3, 20, [])
    assert memoria.leituras[chave]["total_gravado"] == 120
    estado = arm.ler_json(armazem, arm.chave_releitura("publicacao", 8))
    assert estado["cursores"] == {} and dia in estado["relidos"]
    assert len(memoria.publicacoes) == 120  # o banco ficou com o dia inteiro

    terceira = rodada(AGORA + timedelta(minutes=30))
    assert (terceira["paginas"], terceira["dias"]) == (0, [])  # o dia completo não é relido
    assert publicador.entradas == []


def test_dia_que_continua_abaixo_dois_dias_depois_vira_um_alerta_por_dia(tmp_path):
    dia = "2026-12-01"
    itens = [item(n, dia) for n in range(90)] + [item(0, dia)] * 10  # o PNCP diz 100, e só 90 são compras diferentes
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria(agora="2026-12-05T10:00:00-03:00")
    memoria.gravar_leituras([leitor.leitura("20261201", 8, 100)])  # o registro viu o dia pela primeira vez em 05/12
    memoria.agora = "2026-12-08T12:30:00-03:00"
    marcar_completos(memoria, AGORA, dia)
    marcar_completos(memoria, AGORA + timedelta(hours=25), dia)
    cfg = laco.Config(grava_publicacao=True)
    fonte = FonteFalsa(itens)

    def rodada(agora: datetime) -> dict:
        return laco.reler_incompletos(cfg, 8, cliente_de(fonte), armazem, publicador, agora, lambda: True, memoria)

    primeira = rodada(AGORA)
    assert (primeira["dias"], primeira["abaixo"], primeira["alertas"]) == ([dia], [dia], [dia])
    (entrada,) = publicador.entradas
    assert entrada["DetailType"] == evento.TIPO_LEITURA_INCOMPLETA == "leitura.incompleta"
    assert entrada["Source"] == evento.FONTE
    assert json.loads(entrada["Detail"]) == {"fonte": "pncp", "lista": "compra/8", "minimo_pct": 100, "quantos": 1,
                                             "dias": "2026-12-01: 90 de 100"}

    segunda = rodada(AGORA + timedelta(minutes=15))  # relido até o fim há menos de 24 horas: espera
    assert (segunda["paginas"], segunda["alertas"]) == (0, []) and len(publicador.entradas) == 1

    terceira = rodada(AGORA + timedelta(hours=25))  # um dia depois o laço relê e avisa de novo
    # 2 páginas cheias, a 1 relida no fim e a 3, que vem vazia e diz que a 2 era mesmo a última
    assert (terceira["paginas"], terceira["alertas"]) == (4, [dia]) and len(publicador.entradas) == 2


def test_o_dia_que_veio_vazio_sem_prova_so_entra_no_registro_quando_outra_rodada_acha_o_mesmo(tmp_path):
    # A modalidade rara, sem compra nenhuma do dia até hoje: a pergunta do período também vem vazia e não prova nada.
    dia = "2026-12-04"
    (armazem, publicador), memoria, fonte = pecas(tmp_path), leitor.BancoMemoria(), FonteFalsa([])
    marcar_completos(memoria, AGORA, dia)

    def rodada(agora: datetime) -> dict:
        return laco.reler_incompletos(laco.Config(grava_publicacao=True), 8, cliente_de(fonte), armazem, publicador, agora,
                                      lambda: True, memoria)

    primeira = rodada(AGORA)
    assert (primeira["paginas"], primeira["erro"]) == (2, None) and ("pncp", "compra/8", dia) not in memoria.leituras
    rodada(AGORA + timedelta(minutes=15))  # uma falha do Portal pode durar mais que uma rodada
    assert ("pncp", "compra/8", dia) not in memoria.leituras
    rodada(AGORA + timedelta(hours=2))
    assert memoria.leituras[("pncp", "compra/8", dia)]["total_fonte"] == 0
    assert rodada(AGORA + timedelta(hours=3))["paginas"] == 0


def test_pncp_fora_no_meio_da_releitura_para_a_releitura_e_a_rodada_termina_sem_erro(tmp_path):
    class FonteQueCai(FonteFalsa):
        def __call__(self, url: str) -> tuple[int, bytes]:
            if "dataInicial=20261205" in url:
                return 500, b""
            return super().__call__(url)

    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    resultado = laco.rodar(laco.Config(grava_publicacao=True), cliente_de(FonteQueCai([item(1, "2026-12-08")])),
                           armazem, publicador, AGORA, registrar=lambda _: None, banco=memoria)
    assert resultado["erros"] == []
    releitura = resultado["modalidades"][0]["releitura"]
    assert "HTTP 500" in releitura["erro"] and releitura["dias"] == []
    assert len(memoria.publicacoes) == 1  # a leitura dos dias abertos foi gravada antes da releitura


def test_releitura_fecha_o_dia_incompleto_no_banco_de_verdade(na_banco, tmp_path):
    """O caminho inteiro: o registro diz que 04/12 tem 40 de 120, o laço relê o dia e o banco fica com as 120."""
    dia = "2026-12-04"
    itens = [item(n, dia) for n in range(120)]
    nuvem = leitor.BancoLambda(InvocadorLocal(), FUNCAO_BANCO)
    assert nuvem.gravar_publicacoes(leitor.linhas(itens[:40], CAMPO)) == 40
    (linha,) = nuvem.gravar_leituras([leitor.leitura("20261204", 8, 120)])
    assert (linha["total_fonte"], linha["total_gravado"]) == (120, 40)
    armazem, publicador = pecas(tmp_path)
    cfg = laco.Config(grava_publicacao=True, paginas_releitura=60)
    fonte = FonteFalsa([*itens, item(900, "2026-12-08")])  # a compra de hoje prova os dias vazios antes dela
    resumo = laco.reler_incompletos(cfg, 8, cliente_de(fonte), armazem, publicador, AGORA, lambda: True, nuvem)
    assert resumo["erro"] is None and dia in resumo["dias"] and resumo["abaixo"] == []
    assert resumo["publicacoes"] == 120
    registro = {linha["dia"]: linha for linha in nuvem.ler_leituras("pncp", "compra/8", "2026-11-08")}
    assert (registro[dia]["total_fonte"], registro[dia]["total_gravado"]) == (120, 120)
    # os outros 27 dias fechados entram no registro com o total que a fonte disse ter, que nesta fonte falsa é zero
    assert len(registro) == 28 and all(laco.completo(linha) for linha in registro.values())
    assert quantas(na_banco, "publicacao") == 120


def test_a_imagem_e_o_terraform_levam_a_publicacao_a_chave_e_o_alerta():
    assert (PASTA / "Dockerfile").read_text(encoding="utf-8").count("publicacao.py") == 2
    terraform = PASTA / "terraform"
    laco_tf = (terraform / "laco.tf").read_text(encoding="utf-8")
    assert 'CARGA_GRAVA_PUBLICACAO = var.grava_publicacao ? "1" : "0"' in laco_tf
    variaveis = (terraform / "variables.tf").read_text(encoding="utf-8")
    assert re.search(r'variable "grava_publicacao" \{[^}]*default\s*=\s*true', variaveis, re.DOTALL)
    alerta = (terraform / "alerta.tf").read_text(encoding="utf-8")
    assert f'source      = ["{evento.FONTE}"]' in alerta
    assert f'detail-type = ["{evento.TIPO_LEITURA_INCOMPLETA}"]' in alerta
    # o laço tem até 10 minutos, 10 s abaixo do intervalo, e para de pedir página quando faltam 2 minutos
    assert "limite_laco_s = min(600, var.intervalo_pncp_minutos * 60 - 10)" in (terraform / "main.tf").read_text(encoding="utf-8")
    assert laco.MARGEM_MS == 120_000


def test_a_compra_copiada_so_conta_como_lida_depois_que_o_leitor_a_regrava(novo_banco_url, compra_copiada):
    """A cópia da migração 0010 não fecha o dia no registro: a copiada fica fora da conta até o leitor a regravar."""
    con = db.conectar("venda", novo_banco_url())
    try:
        lida, copiada = item(1, "2026-12-07"), item(2, "2026-12-07")
        publicacao.gravar_com_marca(con, leitor.linhas([lida], CAMPO), marcar=False)
        compra_copiada(con, copiada["numeroControlePNCP"], copiada["objetoCompra"])
        assert publicacao.contar_do_dia(con, "pncp", "compra", 8, "2026-12-07") == 1
        (antes,) = publicacao.gravar_leituras(con, [leitor.leitura("20261207", 8, 2)])
        assert (antes["total_fonte"], antes["total_gravado"]) == (2, 1) and not laco.completo(antes)
        # a releitura do dia regrava a copiada pela mesma chave, com as colunas que só o leitor preenche
        publicacao.gravar_com_marca(con, leitor.linhas([copiada], CAMPO), marcar=False)
        (depois,) = publicacao.gravar_leituras(con, [leitor.leitura("20261207", 8, 2)])
        assert (depois["total_fonte"], depois["total_gravado"]) == (2, 2) and laco.completo(depois)
        assert con.execute("SELECT COUNT(*) AS n FROM publicacao").fetchone()["n"] == 2
    finally:
        con.close()


# ---------- a releitura cortada no meio do pedaço (25/12/2026) ----------

@pytest.mark.parametrize("parcial", [False, True])
@pytest.mark.parametrize("modo", ["queda", "banco", "morte"])
def test_a_releitura_do_dia_fechado_cortada_guarda_a_subida_e_o_dia_nao_passa_por_completo(modo, parcial, tmp_path):
    dia = "2026-12-04"
    fonte = FonteFalsa([item(n, dia) for n in range(1000)])
    corte = Corte(fonte, modo)
    armazem, memoria, cfg = corte.armazem(tmp_path), corte.recusa_no(leitor.BancoMemoria()), laco.Config(grava_publicacao=True, paginas_releitura=60)
    marcar_completos(memoria, AGORA, dia)
    lista = replace(laco.lista_de_compras(cfg, 8), parcial=parcial)

    def rodada(minutos: int = 0, tem_tempo=lambda: True) -> dict:
        return laco.reler_incompletos(cfg, 8, cliente_de(corte), armazem, evento.PublicadorMemoria(), AGORA + timedelta(minutes=minutos),
                                      tem_tempo, memoria, lista)

    def estado() -> dict:
        return arm.ler_json(armazem, arm.chave_releitura("publicacao", 8))

    rodada(tem_tempo=lambda: len(fonte.urls) < 12)  # para no meio da lista
    assert not estado()["cursores"][dia]["subiu"]
    corte.roda(lambda: rodada(15))
    assert estado()["cursores"][dia]["subiu"] and estado()["cursores"][dia]["maior"] == 1001
    assert rodada(30)["abaixo"] == [dia] and estado()["faltam"][dia]  # relido até o fim, e o dia espera outra leitura
    seguinte = rodada(30 + 25 * 60)
    assert ENTROU["numeroControlePNCP"] in {chave for _, chave in memoria.publicacoes}
    assert dia not in seguinte["abaixo"] and estado()["faltam"] == {}


@pytest.mark.parametrize("total, fecha", [(49, True), (50, False)])
def test_o_dia_que_ja_declarou_uma_pagina_cheia_nao_fecha_vazio_sem_prova(total, fecha, tmp_path):
    dia, memoria, cfg = "2026-12-04", leitor.BancoMemoria(), laco.Config(grava_publicacao=True, paginas_releitura=60)
    marcar_completos(memoria, AGORA, dia)
    memoria.gravar_leituras([leitor.leitura("20261204", 8, total)])  # o registro diz quantas a lista tinha, e o banco não tem nenhuma
    armazem = arm.ArmazemPasta(str(tmp_path))
    for minutos in (0, 60, 120):
        resumo = laco.reler_incompletos(cfg, 8, cliente_de(FonteFalsa([])), armazem, evento.PublicadorMemoria(),
                                        AGORA + timedelta(minutes=minutos), lambda: True, memoria)
    assert (resumo["abaixo"] == []) is fecha


@pytest.mark.parametrize("morre", [False, True])
def test_o_dia_lido_pela_metade_continua_mesmo_com_o_banco_no_total(morre, tmp_path):
    # O banco nunca apaga a compra que saiu da lista. Com 80 delas guardadas, as 450 primeiras de 520 já passam do total, e o dia não foi
    # lido até o fim. Com morre, a função cai entre as duas gravações do fim do lote, a do ponto e a da conta do dia.
    dia, memoria, cfg, feitas = "2026-12-04", leitor.BancoMemoria(), laco.Config(grava_publicacao=True, paginas_releitura=60), []
    fonte, armazem = FonteFalsa([item(n, dia) for n in range(520)]), arm.ArmazemPasta(str(tmp_path))
    marcar_completos(memoria, AGORA, dia)
    memoria.gravar_publicacoes(leitor.linhas([item(1000 + n, dia) for n in range(80)], CAMPO))

    def cai_na_segunda(grava, do_fim_do_lote=lambda nome: True):
        def gravar(primeiro, *resto):
            if morre and do_fim_do_lote(primeiro):
                feitas.append(primeiro)
                if len(feitas) == 2:
                    raise KeyboardInterrupt
            return grava(primeiro, *resto)
        return gravar

    conta, guarda = memoria.gravar_leituras, armazem.gravar
    memoria.gravar_leituras = cai_na_segunda(conta)
    armazem.gravar = cai_na_segunda(guarda, lambda nome: nome == arm.chave_releitura("publicacao", 8))

    def rodada(minutos: int, tem_tempo=lambda: True) -> dict:
        return laco.reler_incompletos(cfg, 8, cliente_de(fonte), armazem, evento.PublicadorMemoria(), AGORA + timedelta(minutes=minutos),
                                      tem_tempo, memoria)

    with contextlib.suppress(KeyboardInterrupt):
        rodada(0, lambda: len(fonte.urls) < 12)
    memoria.gravar_leituras, armazem.gravar = conta, guarda
    assert len(memoria.publicacoes) == 530 and len(feitas) == 2 * morre
    rodada(15)
    assert {i["numeroControlePNCP"] for i in fonte.itens} <= {chave for _, chave in memoria.publicacoes}


@pytest.mark.parametrize("modo", ["banco", "morte no banco"])
def test_a_espera_da_lista_vazia_recomeca_quando_ela_mostra_compra_nem_que_o_lote_se_perca(modo, tmp_path):
    # A lista vem vazia sem prova, uma hora depois mostra uma compra que não chega ao banco, e outra hora depois vem vazia de novo. São 2
    # horas entre as duas vazias, e o dia não fecha: o programa viu compra nele no meio.
    dia, memoria, cfg = "2026-12-04", leitor.BancoMemoria(), laco.Config(grava_publicacao=True, paginas_releitura=60)
    fonte = FonteFalsa([])
    corte = Corte(fonte, modo)
    armazem = corte.armazem(tmp_path)
    marcar_completos(memoria, AGORA, dia)
    corte.recusa_no(memoria)

    def rodada(minutos: int) -> dict:
        return laco.reler_incompletos(cfg, 8, cliente_de(corte), armazem, evento.PublicadorMemoria(), AGORA + timedelta(minutes=minutos),
                                      lambda: True, memoria)

    assert rodada(0)["abaixo"] == [dia]
    fonte.itens, corte.caiu = [item(1, dia)], True
    with pytest.raises((KeyboardInterrupt, leitor.PublicacaoNaoGravada)):
        rodada(60)
    fonte.itens, corte.caiu, corte.morto = [], False, False
    assert rodada(120)["abaixo"] == [dia]
    fonte.itens = [item(1, dia)]
    assert rodada(135)["publicacoes"] == 1 and rodada(150)["abaixo"] == []


def test_o_registro_da_rodada_traz_o_menor_e_o_maior_total_que_o_portal_declarou_em_cada_lista(tmp_path):
    # O Portal responde uma vez que a lista de 120 tem 50 compras. A leitura não perde nada, e o registro mostra a resposta errada.
    fonte, linhas, mente = FonteFalsa([item(n) for n in range(120)]), [], {"no_pedido": 2}

    def busca(url: str) -> tuple[int, bytes]:
        status, corpo = fonte(url)
        if len(fonte.urls) == mente["no_pedido"]:
            corpo = json.dumps({**json.loads(corpo), "totalRegistros": 50}).encode()
        return status, corpo

    memoria, armazem = leitor.BancoMemoria(), arm.ArmazemPasta(str(tmp_path))
    marcar_completos(memoria, AGORA)
    laco.rodar(laco.Config(grava_publicacao=True), cliente_de(busca), armazem, evento.PublicadorMemoria(), AGORA, registrar=linhas.append, banco=memoria)
    assert len(memoria.publicacoes) == 120
    assert json.loads(linhas[0])["declarados"] == {"20261208": [50, 120]}
    # a rodada seguinte é outro cliente, e a conta recomeça
    laco.rodar(laco.Config(grava_publicacao=True), cliente_de(busca), armazem, evento.PublicadorMemoria(), AGORA + timedelta(minutes=15),
               registrar=linhas.append, banco=memoria)
    assert json.loads(linhas[-1])["declarados"] == {"20261208": [120, 120]}
