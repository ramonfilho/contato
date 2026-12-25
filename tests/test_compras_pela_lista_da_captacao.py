"""As compras do piloto de Contagem vêm da lista da captação, na cópia noturna (item 0.1.14, 20/12/2026).

Dois bancos de teste: o da captação (instância venda, tabela comum publicacao, com a migração 0030) e o do piloto (instância compras,
todas as migrações). As compras são as 50 pregões eletrônicos de Contagem gravados de verdade em 18/12/2026
(tests/fixtures/portal_orgao/). A prova central é a igualdade: a mesma compra, lida pelo leitor do portal e gravada pela página dele,
tem de ficar igual, coluna por coluna, à que a captação guardou e a cópia trouxe."""
from __future__ import annotations

import datetime as dt
import gzip
import json
import urllib.parse
from datetime import datetime
from pathlib import Path

import pytest

from carga_mapa import armazem as arm
from carga_mapa import evento, laco, pncp
from carga_mapa import publicacao as publicacao_pncp
from contato import banco_do_piloto, compras_contratos, compras_da_copia, compras_do_orgao, db, documentos_da_compra, orgaos_do_cliente
from contato import publicacao
from contato.lambdas import EventoInvalido, banco, compras_banco

RAIZ = Path(__file__).resolve().parent.parent
PASTA = Path(__file__).resolve().parent / "fixtures" / "portal_orgao"
CNPJ = "18715508000131"   # o Município, incluído na lista de órgãos desde a semente
OUTRO = "22222222000101"  # um órgão da mesma cidade que a lista não tem
IBGE = "3118601"
CIDADE = {"nome": "Contagem"}
CICLO = dt.date(2026, 12, 20)


def itens_do_portal() -> list[dict]:
    return json.loads(gzip.open(PASTA / "compras_pregao_eletronico_pagina1.json.gz").read())["data"]


@pytest.fixture()
def captacao(banco_url):
    con = db.conectar("venda", banco_url)
    yield con
    con.close()


@pytest.fixture()
def piloto(novo_banco_url):
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


@pytest.fixture()
def piloto_do_leitor(novo_banco_url):
    """O segundo piloto: nele a compra entra pelo leitor do portal, para a comparação coluna por coluna."""
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


def guardar_na_captacao(con, itens: list[dict]) -> None:
    """O que o leitor do Brasil inteiro faz: cada compra do portal vira uma linha da tabela comum publicacao."""
    publicacao.gravar(con, publicacao_pncp.linhas(itens, "dataPublicacaoPncp"))


def da_captacao(con):
    return lambda op, argumentos: banco.executar(con, op, argumentos)


def ao_piloto_de(con):
    return lambda op, argumentos: compras_banco.executar(con, op, argumentos)


def copiar(captacao, piloto, **extra) -> dict:
    cnpjs = orgaos_do_cliente.listar(piloto)["cnpjs"]
    return compras_da_copia.copiar(da_captacao(captacao), ao_piloto_de(piloto), cnpjs, IBGE, cidade="Contagem", hoje=CICLO, **extra)


def compras_do_piloto(con) -> dict[str, dict]:
    colunas = ", ".join(banco_do_piloto.COLUNAS_COMPRA)
    return {l["chave_origem"]: dict(l) for l in con.execute(f"SELECT {colunas} FROM compra_publicada_do_orgao").fetchall()}


def pelo_leitor(con, itens: list[dict]) -> None:
    """O caminho de antes: o leitor do portal lê a página e a função do banco do piloto grava (compras_do_orgao.gravar_pagina)."""
    linhas = [compras_do_orgao.linha_da_compra(i) for i in itens]
    banco_do_piloto.gravar_pagina_de_compras(
        con, cnpj=CNPJ, inicio=dt.date(2026, 1, 1), fim=dt.date(2026, 12, 31), ciclo=CICLO.isoformat(), modalidade=6, pagina=1,
        total_paginas=1, total_na_fonte=len(linhas), recebidos_ate_aqui=len(linhas), linhas=linhas)


# ---------- a prova central: a compra copiada é igual à compra lida pelo leitor ----------

def test_a_compra_copiada_da_lista_fica_igual_a_compra_lida_pelo_leitor_coluna_por_coluna(captacao, piloto, piloto_do_leitor):
    itens = itens_do_portal()
    assert CNPJ in orgaos_do_cliente.listar(piloto)["cnpjs"]
    pelo_leitor(piloto_do_leitor, itens)
    guardar_na_captacao(captacao, itens)
    r = copiar(captacao, piloto)
    copiadas, lidas = compras_do_piloto(piloto), compras_do_piloto(piloto_do_leitor)
    assert len(lidas) == 50 and r["compras_lidas"] == 50 and r["novas"] == 50 and set(copiadas) == set(lidas)
    assert set(banco_do_piloto.COLUNAS_COMPRA) == set(next(iter(copiadas.values())))
    assert len(banco_do_piloto.COLUNAS_COMPRA) == 22
    for chave, linha in lidas.items():
        assert copiadas[chave] == linha, chave
    # os campos que a busca e a leitura dos documentos usam chegam preenchidos pela lista, sem nenhuma consulta ao portal
    um = copiadas["18715508000131-1-000002/2026"]
    assert um["numero_da_compra"] == "59" and um["ano_da_compra"] == 2026
    assert um["atualizada_no_portal_em"] == "2026-04-15T13:44:11-03:00"
    assert um["link_do_portal"] == "https://pncp.gov.br/app/editais/18715508000131/2026/2"


def test_a_segunda_rodada_seguida_sem_mudanca_na_captacao_grava_zero_compras(captacao, piloto):
    guardar_na_captacao(captacao, itens_do_portal())
    copiar(captacao, piloto)
    antes = compras_do_piloto(piloto)
    r = copiar(captacao, piloto)
    assert r["novas"] == 0 and r["mudadas"] == 0 and r["iguais"] == 50
    assert compras_do_piloto(piloto) == antes


class PortalDasAtualizacoes:
    """O Portal Nacional da rota atualizacao: devolve, para o dia pedido, as compras cuja dataAtualizacaoGlobal cai nele."""

    def __init__(self, itens: list[dict]) -> None:
        self.itens = itens

    def __call__(self, url: str) -> tuple[int, bytes]:
        consulta = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        dia, pagina = consulta["dataInicial"][0], int(consulta["pagina"][0])
        do_dia = [i for i in self.itens if i["dataAtualizacaoGlobal"][:10].replace("-", "") == dia]
        fatia = do_dia[(pagina - 1) * 50:pagina * 50]
        if not fatia:
            return 204, b""
        return 200, json.dumps({"data": fatia, "totalRegistros": len(do_dia), "totalPaginas": -(-len(do_dia) // 50)}).encode()


class BancoDaCaptacao:
    """O que a Lambda banco da captação faz com publicacoes.gravar, sobre o banco de teste (contato.publicacao.gravar_com_marca)."""

    def __init__(self, con) -> None:
        self.con = con

    def gravar_publicacoes(self, lista: list[dict]) -> int:
        return int(publicacao.gravar_com_marca(self.con, lista)["gravadas"])


def test_a_compra_antiga_que_o_portal_atualizou_percorre_o_caminho_real_ate_a_fila_dos_documentos(captacao, piloto, tmp_path):
    """Sem o relógio do leitor de compras, a hora nova de uma compra antiga só chega pela reserva diária (rota atualizacao), que grava na
    publicacao, que a cópia noturna leva ao piloto, onde o leitor de documentos vê a data mudar e põe a compra na fila."""
    itens = itens_do_portal()
    chave = itens[0]["numeroControlePNCP"]
    guardar_na_captacao(captacao, itens)  # o leitor do Brasil inteiro, no dia em que a compra saiu
    copiar(captacao, piloto)
    velha = compras_do_piloto(piloto)[chave]["atualizada_no_portal_em"]
    documentos_da_compra.gravar(piloto, chave_compra=chave, atualizada_no_portal_em=velha, arquivos_na_lista=0, completa=True, arquivos=[])
    assert chave not in [c["chave_compra"] for c in documentos_da_compra.pendentes(piloto, 500)["compras"]]  # já lida

    # O órgão atualiza a compra de abril em 19/12: o Portal passa a listá-la na rota atualizacao desse dia.
    atualizada = {**itens[0], "dataAtualizacaoGlobal": "2026-12-19T08:00:00"}
    armazem, publicador = arm.ArmazemPasta(tmp_path), evento.PublicadorMemoria()
    cliente = pncp.Cliente(buscar=PortalDasAtualizacoes([atualizada]), dormir=lambda s: None, relogio=iter(range(10_000_000)).__next__)
    resultado = laco.reconciliar(laco.Config(paginas_max=250), cliente, armazem, publicador, datetime(2026, 12, 20, 12, 0, 0), "20261219",
                                 registrar=lambda s: None, banco=BancoDaCaptacao(captacao))
    assert resultado["modalidades"][0]["publicacoes"] == 1
    assert list((tmp_path / "bruto/pncp/atualizacao_dia/dt=2026-12-19/modalidade=8").glob("*.json"))  # a compra antiga ganhou arquivo
    na_publicacao = captacao.execute("SELECT atualizada_no_portal_em, numero_da_compra FROM publicacao WHERE chave_origem = %s", (chave,)).fetchone()
    assert (na_publicacao[0], na_publicacao[1]) == ("2026-12-19T08:00:00-03:00", "59")

    r = copiar(captacao, piloto)
    assert r["mudadas"] == 1 and r["novas"] == 0
    assert compras_do_piloto(piloto)[chave]["atualizada_no_portal_em"] == "2026-12-19T08:00:00-03:00"
    assert chave in [c["chave_compra"] for c in documentos_da_compra.pendentes(piloto, 500)["compras"]]  # a data mudou: volta à fila


def test_a_compra_que_a_captacao_atualizou_chega_mudada_com_a_situacao_e_a_hora_nova(captacao, piloto):
    itens = itens_do_portal()
    guardar_na_captacao(captacao, itens)
    copiar(captacao, piloto)
    itens[0]["situacaoCompraNome"] = "Revogada"
    itens[0]["situacaoCompraId"] = 2
    itens[0]["dataAtualizacaoGlobal"] = "2026-12-19T08:00:00"
    guardar_na_captacao(captacao, itens)
    r = copiar(captacao, piloto)
    assert r["mudadas"] == 1 and r["novas"] == 0
    mudou = compras_do_piloto(piloto)[itens[0]["numeroControlePNCP"]]
    assert (mudou["situacao"], mudou["cancelada"], mudou["atualizada_no_portal_em"]) == ("Revogada", 1, "2026-12-19T08:00:00-03:00")


# ---------- o que a cópia nunca faz ----------

def test_compra_lida_antes_da_migracao_chega_sem_numero_e_a_copia_nao_apaga_o_que_o_piloto_tinha(captacao, piloto):
    itens = itens_do_portal()
    pelo_leitor(piloto, itens)  # o leitor do portal já tinha gravado, com número e hora de atualização
    antes = compras_do_piloto(piloto)
    guardar_na_captacao(captacao, itens)
    captacao.execute("UPDATE publicacao SET numero_da_compra = NULL, atualizada_no_portal_em = NULL")  # a captação ainda não os guardava
    r = copiar(captacao, piloto)
    assert r["novas"] == 0 and r["mudadas"] == 0 and r["iguais"] == 50
    assert compras_do_piloto(piloto) == antes
    assert all(l["numero_da_compra"] and l["atualizada_no_portal_em"] for l in compras_do_piloto(piloto).values())


def test_nada_e_apagado_no_piloto_nem_a_compra_que_a_captacao_nao_tem(captacao, piloto):
    itens = itens_do_portal()
    pelo_leitor(piloto, itens[:10])  # dez compras do leitor antigo, e a captação só tem as outras quarenta
    guardar_na_captacao(captacao, itens[10:])
    copiar(captacao, piloto)
    assert len(compras_do_piloto(piloto)) == 50
    assert piloto.execute("SELECT count(*) FROM leitura_do_portal_por_orgao").fetchone()[0] == 1  # só a que o leitor deixou


def test_compra_de_orgao_que_nao_esta_incluido_na_lista_nao_entra_pelo_pedido_da_copia(captacao, piloto):
    linha = compras_da_copia.linha_do_piloto({**publicacao_pncp.linha(itens_do_portal()[0], "x"), "cnpj_orgao": OUTRO})
    with pytest.raises(EventoInvalido, match="orgao incluido"):
        compras_banco.executar(piloto, "compras_do_cliente.gravar", {"compras": [linha], "de_fora": [], "ciclo": "2026-12-20"})
    assert compras_do_piloto(piloto) == {}


def test_o_pedido_de_gravar_recusa_o_que_nao_e_compra_do_piloto(piloto):
    for pedido in ({"compras": "x", "de_fora": [], "ciclo": "2026-12-20"}, {"compras": [{"chave_origem": "a"}], "de_fora": [], "ciclo": "2026-12-20"},
                   {"compras": [], "de_fora": [{"chave_origem": "a"}], "ciclo": "2026-12-20"}, {"compras": [], "de_fora": []},
                   {"compras": [], "de_fora": [], "ciclo": "20/12/2026"}):
        with pytest.raises(EventoInvalido):
            compras_banco.executar(piloto, "compras_do_cliente.gravar", pedido)
    assert "compras_do_cliente.gravar" in compras_banco.OPERACOES


# ---------- o órgão que faltava na lista continua sendo achado de noite ----------

def test_compra_da_cidade_de_orgao_fora_da_lista_vira_orgao_em_duvida_na_mesma_noite(captacao, piloto):
    itens = itens_do_portal()
    de_outro = json.loads(json.dumps(itens[0]))
    de_outro["orgaoEntidade"] = {"cnpj": OUTRO, "razaoSocial": "FUNDO MUNICIPAL DE TESTE", "esferaId": "M", "poderId": "E"}
    de_outro["numeroControlePNCP"] = f"{OUTRO}-1-000001/2026"
    de_outra_cidade = json.loads(json.dumps(de_outro))
    de_outra_cidade["unidadeOrgao"] = {**de_outra_cidade["unidadeOrgao"], "codigoIbge": "3106200"}
    de_outra_cidade["numeroControlePNCP"] = f"{OUTRO}-1-000002/2026"
    guardar_na_captacao(captacao, [*itens, de_outro, de_outra_cidade])
    r = copiar(captacao, piloto)
    assert r["compras_lidas"] == 50 and r["de_orgao_fora_da_lista_lidas"] == 1 and r["de_fora_mudadas"] == 1
    assert OUTRO not in {l["cnpj_orgao"] for l in compras_do_piloto(piloto).values()}
    guardada = piloto.execute("SELECT chave_origem, esfera, poder, link_do_portal FROM compra_de_orgao_fora_da_lista").fetchall()
    assert [dict(g) for g in guardada] == [{"chave_origem": f"{OUTRO}-1-000001/2026", "esfera": "M", "poder": "E",
                                             "link_do_portal": f"https://pncp.gov.br/app/editais/{OUTRO}/2026/1"}]
    novo = piloto.execute("SELECT situacao, confirmacao_pendente IS NOT NULL AS pendente FROM orgao_do_cliente WHERE cnpj = %s", (OUTRO,)).fetchone()
    assert (novo["situacao"], novo["pendente"]) == ("duvida", True)
    assert OUTRO in json.dumps(r["orgaos"])


def test_a_segunda_noite_nao_repete_o_registro_do_orgao_de_fora(captacao, piloto):
    itens = itens_do_portal()
    de_outro = json.loads(json.dumps(itens[0]))
    de_outro["orgaoEntidade"] = {"cnpj": OUTRO, "razaoSocial": "FUNDO MUNICIPAL DE TESTE", "esferaId": "M", "poderId": "E"}
    de_outro["numeroControlePNCP"] = f"{OUTRO}-1-000001/2026"
    guardar_na_captacao(captacao, [de_outro])
    assert copiar(captacao, piloto)["de_fora_mudadas"] == 1
    assert copiar(captacao, piloto)["de_fora_mudadas"] == 0



# ---------- item 0.1.19: a comparação de contagem depois da cópia ----------

def test_a_compra_que_nao_chegou_ao_piloto_faz_a_rodada_falhar_com_a_chave_dela(captacao, piloto):
    itens = itens_do_portal()
    de_outro = json.loads(json.dumps(itens[0]))
    de_outro["orgaoEntidade"] = {"cnpj": OUTRO, "razaoSocial": "FUNDO MUNICIPAL DE TESTE", "esferaId": "M", "poderId": "E"}
    de_outro["numeroControlePNCP"] = f"{OUTRO}-1-000001/2026"
    guardar_na_captacao(captacao, [*itens, de_outro])
    r = copiar(captacao, piloto)
    assert r["conferencia"]["compras"] == {"enviadas": 50, "no_piloto": 50, "faltam": [], "total_que_falta": 0}
    assert r["conferencia"]["de_fora"] == {"enviadas": 1, "no_piloto": 1, "faltam": [], "total_que_falta": 0}
    apagada = sorted(compras_do_piloto(piloto))[7]

    def ao_piloto(op, argumentos):
        if op == "copia.conferir":  # a compra some do piloto entre a gravação e a conferência
            with db.escrever(piloto):
                piloto.execute("DELETE FROM compra_publicada_do_orgao WHERE chave_origem = %s", (apagada,))
        return compras_banco.executar(piloto, op, argumentos)
    cnpjs = orgaos_do_cliente.listar(piloto)["cnpjs"]
    with pytest.raises(compras_da_copia.CopiaDeComprasFalhou, match=f"faltam 1 de 50 compras no piloto \\({apagada}\\)"):
        compras_da_copia.copiar(da_captacao(captacao), ao_piloto, cnpjs, IBGE, hoje=CICLO)


def test_a_rotina_da_noite_levanta_a_falta_da_compra_e_os_contratos_seguem(captacao, piloto, monkeypatch):
    guardar_na_captacao(captacao, itens_do_portal())

    def ao_piloto(op, argumentos):
        if op == "contratos_do_cliente.gravar":
            return {"contratos_lidos": 0}
        if op == "copia.conferir":
            return {"compras": {"enviadas": 50, "no_piloto": 49, "faltam": ["x-1-000009/2026"], "total_que_falta": 1}}
        return compras_banco.executar(piloto, op, argumentos)
    monkeypatch.setattr(compras_contratos, "comparar_antes", lambda *a, **k: {"completa": True, "comparadas": 0})
    with pytest.raises(compras_contratos.CopiaFalhou, match="compras: faltam 1 de 50 compras no piloto \\(x-1-000009/2026\\)"):
        compras_contratos.rotina("compras", pedir=da_captacao(captacao), pedir_ao_piloto=ao_piloto, par=("a", "b"))


def test_a_conferencia_so_le_e_recusa_pedido_fora_do_formato(piloto):
    for pedido in ({}, {"outra": []}, {"compras": "x"}, {"compras": [1]}, {"de_fora": [""]}, {"contratos": [["a"]]},
                   {"contratos": [["a", 1]]}, {"compras": ["a"] * 20_001}):
        with pytest.raises(EventoInvalido):
            compras_banco.executar(piloto, "copia.conferir", pedido)
    assert compras_banco.executar(piloto, "copia.conferir", {"compras": [], "de_fora": ["nao-existe"]}) == {
        "compras": {"enviadas": 0, "no_piloto": 0, "faltam": [], "total_que_falta": 0},
        "de_fora": {"enviadas": 1, "no_piloto": 0, "faltam": ["nao-existe"], "total_que_falta": 1}}
    assert "copia.conferir" in compras_banco.OPERACOES
    fonte = Path(compras_banco.__file__).read_text()  # a operação roda numa transação só de leitura
    trecho = fonte[fonte.index("if op == conferencia_da_copia.OP:"):]
    assert "transacao_so_leitura" in trecho[:400]


# ---------- a leitura na captação ----------

def test_a_leitura_so_traz_compra_do_pncp_e_nao_traz_contrato_nem_ata(captacao):
    itens = itens_do_portal()
    guardar_na_captacao(captacao, itens[:3])
    base = publicacao_pncp.linha(itens[0], "x")
    publicacao.gravar(captacao, [{**base, "chave_origem": "contrato-1", "etapa": "contrato"}, {**base, "chave_origem": "ata-1", "etapa": "ata"},
                                 {**base, "chave_origem": "compra-de-outra-fonte", "fonte": "fonte_x"}])
    r = banco.executar(captacao, "compras.ler_do_cliente", {"parte": "compras", "cnpjs": [CNPJ]})
    assert [c["chave_origem"] for c in r["compras"]] == sorted(i["numeroControlePNCP"] for i in itens[:3]) and r["proxima"] is None
    assert r["compras"][0]["numero_da_compra"] and r["compras"][0]["atualizada_no_portal_em"]


def test_a_leitura_anda_por_paginas_pela_chave_e_nao_repete_compra(captacao):
    itens = itens_do_portal()
    guardar_na_captacao(captacao, itens)
    achadas, depois, paginas = [], None, 0
    while True:
        argumentos = {"parte": "compras", "cnpjs": [CNPJ], "limite": 20, **({"depois_de": depois} if depois else {})}
        r = banco.executar(captacao, "compras.ler_do_cliente", argumentos)
        achadas += [c["chave_origem"] for c in r["compras"]]
        paginas += 1
        depois = r["proxima"]
        if depois is None:
            break
    assert paginas == 3 and len(achadas) == 50 and achadas == sorted(set(achadas))


def test_a_leitura_nao_grava_nada_na_captacao_e_recusa_pedido_fora_da_regra(captacao):
    guardar_na_captacao(captacao, itens_do_portal())
    antes = captacao.execute("SELECT count(*), max(atualizado_em) FROM publicacao").fetchone()
    banco.executar(captacao, "compras.ler_do_cliente", {"parte": "compras", "cnpjs": [CNPJ]})
    assert tuple(captacao.execute("SELECT count(*), max(atualizado_em) FROM publicacao").fetchone()) == tuple(antes)
    for pedido in ({"cnpjs": [CNPJ]}, {"parte": "tudo", "cnpjs": [CNPJ]}, {"parte": "compras", "cnpjs": []}, {"parte": "compras", "cnpjs": ["1"]},
                   {"parte": "de_fora", "cnpjs": [CNPJ]}, {"parte": "compras", "cnpjs": [CNPJ], "limite": 0},
                   {"parte": "compras", "cnpjs": [CNPJ], "sql": "x"}, {"parte": "compras", "cnpjs": [CNPJ], "depois_de": {"x": 1}}):
        with pytest.raises(Exception):
            banco.executar(captacao, "compras.ler_do_cliente", pedido)
    assert "compras.ler_do_cliente" in banco.OPERACOES


def test_a_copia_le_um_cnpj_por_vez_e_so_pede_a_parte_de_fora_com_o_ibge(captacao):
    guardar_na_captacao(captacao, itens_do_portal())
    pedidos = []

    def pedir(op, argumentos):
        pedidos.append((op, argumentos["parte"], tuple(argumentos["cnpjs"]), argumentos.get("ibge")))
        return banco.executar(captacao, op, argumentos)
    outro = "99999999000199"
    compras, de_fora = compras_da_copia.ler_da_captacao(pedir, [CNPJ, outro, CNPJ], IBGE)
    assert len(compras) == 50 and de_fora == []
    assert pedidos == [("compras.ler_do_cliente", "compras", (CNPJ,), None), ("compras.ler_do_cliente", "compras", (outro,), None),
                       ("compras.ler_do_cliente", "de_fora", (CNPJ, outro), IBGE)]


def test_leitura_que_passa_do_tempo_falha_sem_gravar_nada(captacao, piloto):
    guardar_na_captacao(captacao, itens_do_portal())
    horas = iter([0.0, 0.0, 1000.0, 2000.0, 3000.0, 4000.0])
    sempre_mais = lambda op, a: {"compras": [], "proxima": {"chave_origem": "x"}, "parte": a["parte"]}  # a captação nunca acaba a parte
    gravacoes = []
    with pytest.raises(compras_da_copia.CopiaDeComprasFalhou, match="nada foi gravado"):
        compras_da_copia.copiar(sempre_mais, lambda op, a: gravacoes.append(op), [CNPJ], IBGE, relogio=lambda: next(horas), hoje=CICLO)
    assert gravacoes == [] and compras_do_piloto(piloto) == {}


def test_compra_publicada_antes_da_data_inicial_da_configuracao_fica_de_fora(captacao, piloto):
    itens = itens_do_portal()
    guardar_na_captacao(captacao, itens)
    cnpjs = orgaos_do_cliente.listar(piloto)["cnpjs"]
    r = compras_da_copia.copiar(da_captacao(captacao), ao_piloto_de(piloto), cnpjs, IBGE, desde="2026-12-01", hoje=CICLO)
    assert all(i["dataPublicacaoPncp"][:10] < "2026-12-01" for i in itens) and r["compras_lidas"] == 0
    r = compras_da_copia.copiar(da_captacao(captacao), ao_piloto_de(piloto), cnpjs, IBGE, desde="2026-01-01", hoje=CICLO)
    assert r["compras_lidas"] == 50


# ---------- a rotina da cópia noturna ----------

def test_a_rotina_da_noite_copia_as_compras_e_o_resultado_traz_a_chave_compras(captacao, piloto, monkeypatch):
    guardar_na_captacao(captacao, itens_do_portal())
    chamadas = []

    def ao_piloto(op, argumentos):
        chamadas.append(op)
        if op == "contratos_do_cliente.gravar":
            return {"contratos_lidos": 0}
        return compras_banco.executar(piloto, op, argumentos)
    monkeypatch.setattr(compras_contratos, "comparar_antes", lambda *a, **k: {"completa": True, "comparadas": 0})
    resultado = compras_contratos.rotina("compras", pedir=da_captacao(captacao), pedir_ao_piloto=ao_piloto, par=("a", "b"))
    assert resultado["compras"]["novas"] == 50 and resultado["compras"]["compras_lidas"] == 50
    assert chamadas == ["orgaos_do_cliente.listar", "contratos_do_cliente.gravar", "compras_do_cliente.gravar", "orgaos_do_cliente.classificar",
                        "copia.conferir"]
    assert resultado["compras"]["conferencia"]["compras"]["no_piloto"] == resultado["compras"]["conferencia"]["compras"]["enviadas"] == 50
    assert len(compras_do_piloto(piloto)) == 50


def test_contrato_que_falha_nao_impede_as_compras_de_gravar_e_a_rotina_levanta_o_erro(captacao, piloto, monkeypatch):
    guardar_na_captacao(captacao, itens_do_portal())

    def ao_piloto(op, argumentos):
        if op == "contratos_do_cliente.gravar":
            raise compras_contratos.CopiaFalhou("o banco do piloto recusou")
        return compras_banco.executar(piloto, op, argumentos)
    monkeypatch.setattr(compras_contratos, "comparar_antes", lambda *a, **k: {"completa": True, "comparadas": 0})
    with pytest.raises(compras_contratos.CopiaFalhou, match="contratos: o banco do piloto recusou"):
        compras_contratos.rotina("compras", pedir=da_captacao(captacao), pedir_ao_piloto=ao_piloto, par=("a", "b"))
    assert len(compras_do_piloto(piloto)) == 50


def test_compras_que_falham_nao_impedem_os_contratos_e_a_rotina_levanta_o_erro(captacao, piloto, monkeypatch):
    gravados = []

    def ao_piloto(op, argumentos):
        if op == "contratos_do_cliente.gravar":
            gravados.append(op)
            return {"contratos_lidos": 0}
        if op == "compras_do_cliente.gravar":
            raise compras_contratos.CopiaFalhou("o banco do piloto recusou")
        return compras_banco.executar(piloto, op, argumentos)
    guardar_na_captacao(captacao, itens_do_portal())
    monkeypatch.setattr(compras_contratos, "comparar_antes", lambda *a, **k: {"completa": True, "comparadas": 0})
    with pytest.raises(compras_contratos.CopiaFalhou, match="compras: o banco do piloto recusou"):
        compras_contratos.rotina("compras", pedir=da_captacao(captacao), pedir_ao_piloto=ao_piloto, par=("a", "b"))
    assert gravados == ["contratos_do_cliente.gravar"]


def test_o_pedido_de_gravar_vai_em_lotes_que_cabem_numa_lambda(captacao, piloto, monkeypatch):
    guardar_na_captacao(captacao, itens_do_portal())
    monkeypatch.setattr(compras_da_copia, "COMPRAS_POR_PEDIDO", 20)
    tamanhos = []

    def ao_piloto(op, argumentos):
        if op == "compras_do_cliente.gravar":
            tamanhos.append(len(argumentos["compras"]))
        return compras_banco.executar(piloto, op, argumentos)
    cnpjs = orgaos_do_cliente.listar(piloto)["cnpjs"]
    r = compras_da_copia.copiar(da_captacao(captacao), ao_piloto, cnpjs, IBGE, hoje=CICLO)
    assert tamanhos == [20, 20, 10] and r["novas"] == 50
    assert max(len(json.dumps(compras_do_piloto(piloto)[k], default=str)) for k in compras_do_piloto(piloto)) * compras_da_copia.COMPRAS_POR_PEDIDO < 5_000_000


# ---------- a nuvem: os relógios e a função ----------

def test_a_copia_noturna_ganhou_tempo_e_o_leitor_das_compras_perdeu_os_relogios():
    copia = (RAIZ / "carga_mapa" / "terraform" / "compras_copia.tf").read_text(encoding="utf-8")
    leitor = (RAIZ / "carga_mapa" / "terraform" / "compras_leitor.tf").read_text(encoding="utf-8")
    funcoes = (RAIZ / "carga_mapa" / "terraform" / "compras_funcoes.tf").read_text(encoding="utf-8")
    assert "timeout       = 600" in copia and "timeout       = 420" not in copia
    assert 'jsonencode({ op = "compras.ler" })' not in leitor and "cron(30 22 * * ? *)" not in leitor and "cron(15 23 * * ? *)" not in leitor
    assert "schedule_expression          = var.horario_rotinas_compras" in funcoes  # o relógio da cópia continua (o horário é da variável)
    assert "compras.ler_do_cliente" in copia and "compras_do_cliente.gravar" in copia
    # a política da cópia continua só com InvokeFunction nas duas funções que ela já chamava
    politica = copia.split('data "aws_iam_policy_document" "compras_copia"')[1].split('resource "aws_iam_role" "compras_copia"')[0]
    # e na do modelo aberto da busca por sentido (22/12/2026, Decisão 118)
    assert "[local.arn_compras_sentido]" in politica
    assert politica.count('"lambda:InvokeFunction"') == 4 and "lambda:*" not in politica      # a quarta é o toque das 5 cópias (24/12/2026)


def test_a_reserva_diaria_recebe_no_terraform_a_funcao_do_banco_e_as_chaves_que_ligam_a_gravacao():
    texto = (RAIZ / "carga_mapa" / "terraform" / "laco.tf").read_text(encoding="utf-8")
    reserva = texto[texto.index('resource "aws_lambda_function" "reserva"'):texto.index('resource "aws_lambda_function_event_invoke_config"')]
    for variavel in ("CARGA_FUNCAO_BANCO", "CARGA_GRAVA_PUBLICACAO", "CARGA_GRAVA_MARCA"):
        assert variavel in reserva


def test_a_reserva_diaria_cobre_as_treze_modalidades_e_so_a_dispensa_manda_o_evento(captacao, tmp_path):
    """Decisão 50 (21/12/2026): a reserva lê 8, 6, 7, 4, 5, 9 e 12 e grava todas na publicacao, mas compra.aberta é só da dispensa."""
    variaveis = (RAIZ / "carga_mapa" / "terraform" / "variables.tf").read_text(encoding="utf-8")
    padrao = variaveis.split('variable "modalidades_reserva"')[1].split("}")[0]
    assert 'default     = "8,6,7,4,5,9,12,3,1,2,10,11,13"' in padrao  # as 13 modalidades do leitor que saiu (compras_do_orgao.py:28)
    laco_tf = (RAIZ / "carga_mapa" / "terraform" / "laco.tf").read_text(encoding="utf-8")
    assert "CARGA_MODALIDADES     = var.modalidades_reserva" in laco_tf and "CARGA_MODALIDADES = var.modalidades_pncp" in laco_tf
    aberta = {**itens_do_portal()[0], "dataAtualizacaoGlobal": "2026-12-19T08:00:00", "dataEncerramentoProposta": "2027-01-10T10:00:00"}
    for modalidade, eventos in ((8, 1), (6, 0), (12, 0), (1, 0), (13, 0), (3, 0)):
        pasta = tmp_path / str(modalidade)
        publicador = evento.PublicadorMemoria()
        cliente = pncp.Cliente(buscar=PortalDasAtualizacoes([aberta]), dormir=lambda s: None, relogio=iter(range(10_000_000)).__next__)
        resultado = laco.reconciliar(laco.Config(paginas_max=250, modalidades=(modalidade,)), cliente, arm.ArmazemPasta(pasta), publicador,
                                     datetime(2026, 12, 20, 12, 0, 0), "20261219", registrar=lambda s: None, banco=BancoDaCaptacao(captacao))
        resumo = resultado["modalidades"][0]
        assert (resumo["modalidade"], resumo["publicacoes"], len(publicador.entradas)) == (modalidade, 1, eventos)
        assert resumo["abertas"] == (1 if modalidade == 8 else 0)  # o contador só conta o evento que sai
        assert list((pasta / "bruto/pncp/atualizacao_dia/dt=2026-12-19" / f"modalidade={modalidade}").glob("*.json"))


def test_as_13_modalidades_do_leitor_que_saiu_tem_caminho_pela_reserva():
    variaveis = (RAIZ / "carga_mapa" / "terraform" / "variables.tf").read_text(encoding="utf-8")
    padrao = variaveis.split('variable "modalidades_reserva"')[1].split("}")[0]
    lista = {int(m) for m in padrao.split('default     = "')[1].split('"')[0].split(",")}
    assert lista == set(range(1, 14))


def test_a_reserva_da_noite_le_hoje_guarda_o_cursor_e_a_chamada_da_manha_continua_e_fecha_o_dia(captacao, tmp_path):
    hoje = {**itens_do_portal()[0], "dataAtualizacaoGlobal": "2026-12-20T15:00:00"}
    armazem = arm.ArmazemPasta(tmp_path)

    def chamada(agora, itens, **extra):
        cliente = pncp.Cliente(buscar=PortalDasAtualizacoes(itens), dormir=lambda s: None, relogio=iter(range(10_000_000)).__next__)
        return laco.reconciliar(laco.Config(paginas_max=250, modalidades=(1,)), cliente, armazem, evento.PublicadorMemoria(), agora,
                                None, registrar=lambda s: None, banco=BancoDaCaptacao(captacao), **extra)

    noite = chamada(datetime(2026, 12, 20, 20, 20, 0), [hoje], hoje=True)
    assert noite["modalidades"][0]["publicacoes"] == 1
    estado = arm.ler_json(armazem, arm.chave_reserva(laco.ROTA_RESERVA, 1))
    assert "2026-12-20" in estado["cursores"] and "2026-12-20" not in estado["fechados"]  # o dia ficou aberto
    depois = {**hoje, "numeroControlePNCP": hoje["numeroControlePNCP"] + "x", "dataAtualizacaoGlobal": "2026-12-20T23:00:00"}
    manha = chamada(datetime(2026, 12, 21, 6, 0, 0), [hoje, depois])
    assert "2026-12-20" in arm.ler_json(armazem, arm.chave_reserva(laco.ROTA_RESERVA, 1))["fechados"]  # a manhã fechou o dia
    assert manha["modalidades"][0]["publicacoes"] >= 1  # e leu o que chegou depois do cursor da noite


def test_gravacao_recusada_numa_modalidade_nao_aborta_as_seguintes(captacao, tmp_path):
    item = {**itens_do_portal()[0], "dataAtualizacaoGlobal": "2026-12-19T08:00:00"}

    class BancoQueRecusaAPrimeira(BancoDaCaptacao):
        chamadas = 0

        def gravar_publicacoes(self, lista):
            BancoQueRecusaAPrimeira.chamadas += 1
            if BancoQueRecusaAPrimeira.chamadas == 1:
                raise publicacao_pncp.PublicacaoNaoGravada("a Lambda recusou publicacoes.gravar: campos desconhecidos")
            return super().gravar_publicacoes(lista)

    cliente = pncp.Cliente(buscar=PortalDasAtualizacoes([item]), dormir=lambda s: None, relogio=iter(range(10_000_000)).__next__)
    resultado = laco.reconciliar(laco.Config(paginas_max=250, modalidades=(6, 7, 3)), cliente, arm.ArmazemPasta(tmp_path),
                                 evento.PublicadorMemoria(), datetime(2026, 12, 20, 12, 0, 0), "20261219", registrar=lambda s: None,
                                 banco=BancoQueRecusaAPrimeira(captacao))
    primeira, segunda, terceira = resultado["modalidades"]
    assert "erro_de_gravacao" in primeira and primeira["fim"] is False and primeira["publicacoes"] == 0
    assert segunda["publicacoes"] == 1 and terceira["publicacoes"] == 1  # as seguintes seguiram
    texto = laco.falha_da_reserva(resultado)
    assert texto and "modalidade 6" in texto and "recusada" in texto  # e a chamada ainda falha no fim, para o alarme ver


class _LambdaDoBanco:
    def __init__(self, antigo: bool) -> None:
        self.antigo, self.pedidos = antigo, []

    def invoke(self, FunctionName, InvocationType, Payload):  # noqa: N803
        import io
        pedido = json.loads(Payload)
        self.pedidos.append(pedido)
        novas = {"numero_da_compra", "atualizada_no_portal_em"}
        if self.antigo and any(novas.intersection(p) for p in pedido["publicacoes"]):
            corpo = {"ok": False, "erro": "campos desconhecidos: atualizada_no_portal_em, numero_da_compra"}
        else:
            corpo = {"ok": True, "resultado": {"gravadas": len(pedido["publicacoes"]), "marcas": 0}}
        return {"Payload": io.BytesIO(json.dumps(corpo).encode())}


def test_o_codigo_novo_com_o_banco_antigo_regrava_sem_as_duas_colunas_e_com_o_banco_novo_manda_as_duas():
    lista = [{"fonte": "pncp", "chave_origem": "k1", "numero_da_compra": "59", "atualizada_no_portal_em": "2026-12-19T08:00:00-03:00"}]
    antigo = _LambdaDoBanco(antigo=True)
    banco_velho = publicacao_pncp.BancoLambda(antigo, "contato-venda-banco")
    assert banco_velho.gravar_publicacoes(lista) == 1
    assert len(antigo.pedidos) == 2 and "numero_da_compra" not in antigo.pedidos[1]["publicacoes"][0]
    banco_velho.gravar_publicacoes(lista)  # a rodada já manda sem elas, sem nova recusa
    assert len(antigo.pedidos) == 3 and "numero_da_compra" not in antigo.pedidos[2]["publicacoes"][0]
    novo = _LambdaDoBanco(antigo=False)
    assert publicacao_pncp.BancoLambda(novo, "contato-venda-banco").gravar_publicacoes(lista) == 1
    assert len(novo.pedidos) == 1 and "numero_da_compra" in novo.pedidos[0]["publicacoes"][0]


def test_a_aws_nao_repete_a_copia_e_ela_tem_folga_antes_do_leitor_e_alarme_de_erro_e_a_reserva_da_noite_tem_relogio():
    copia = (RAIZ / "carga_mapa" / "terraform" / "compras_copia.tf").read_text(encoding="utf-8")
    bloco = copia.split('resource "aws_lambda_function_event_invoke_config" "compras_copia_repeticao"')[1].split("\nresource ")[0]
    assert "maximum_retry_attempts = 0" in bloco  # item 0.1.18: quem repete é o código, só o pedido que falhou
    # a conta: 23:50 + 600 s, contra as 00:30 do leitor único
    assert 24 * 60 + 30 - (23 * 60 + 50 + 600 // 60) >= 10
    alerta = (RAIZ / "carga_mapa" / "terraform" / "alerta.tf").read_text(encoding="utf-8")
    assert 'compras_copia = { funcao = local.nome_compras_copia, alarme = "${local.nome_compras_copia}-com-erro" }' in alerta
    padrao = alerta.split('resource "aws_cloudwatch_metric_alarm" "funcao_com_erro"')[1].split("\n}\n")[0]
    assert 'metric_name         = "Errors"' in padrao and "alarm_actions       = [aws_sns_topic.alerta.arn]" in padrao
    laco_tf = (RAIZ / "carga_mapa" / "terraform" / "laco.tf").read_text(encoding="utf-8")
    noite = laco_tf.split('resource "aws_scheduler_schedule" "reserva_da_noite"')[1].split("# ----------")[0]
    assert "var.horarios_reserva_da_noite" in noite and "jsonencode({ hoje = true })" in noite and "maximum_retry_attempts = 0" in noite
