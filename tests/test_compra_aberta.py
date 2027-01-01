"""A conferência das compras abertas: a fila, a releitura no Portal e a gravação da situação (10/12/2026).

O Portal do teste é um dicionário de endereço para resposta, e nenhum pedido sai para a rede. O banco é o Postgres de
teste. O dia do teste é 09/12/2026 às 10:00, e a compra está aberta quando o prazo de proposta acaba depois disso.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta

import pytest

from carga_mapa import prorrogacao as leitor
from contato import compra_aberta, db, publicacao
from contato.lambdas import EventoInvalido, banco
from contato.publicacao import PedidoInvalido
from tests.test_prorrogacao import AGORA, CNPJ, OUVIDORIA, PortalDeTeste, _nos, com_a_lista  # noqa: F401 - fixture do pytest

ABERTA = "2026-12-20T18:00:00-03:00"


def chave(numero: int) -> str:
    return f"{CNPJ}-1-{numero:06d}/2026"


def compra(numero: int, objeto: str = OUVIDORIA, **campos) -> dict:
    return {"fonte": "pncp", "chave_origem": chave(numero), "etapa": "compra", "objeto": objeto, "cnpj_orgao": CNPJ,
            "orgao": "MUNICIPIO DE EXEMPLOPOLIS", **campos}


CONTRATO = f"{CNPJ}-2-000006/2026"
COMPRAS = [
    compra(1, encerra_em=ABERTA, situacao="Divulgada no PNCP"),
    compra(2, encerra_em="2026-12-15T18:00:00-03:00", situacao="Suspensa"),          # suspensa continua na fila
    compra(3, encerra_em=ABERTA, situacao="Revogada", cancelada=1),                  # cancelada sai
    compra(4, encerra_em="2026-12-01T18:00:00-03:00", situacao="Divulgada no PNCP"),  # o prazo já fechou
    compra(5, "Aquisição de merenda escolar", encerra_em=ABERTA),                    # sem marca de produto
    {**compra(6, vigencia_fim="2027-02-01"), "etapa": "contrato", "chave_origem": CONTRATO},
]


@pytest.fixture
def con(novo_banco_url, com_a_lista, monkeypatch):  # noqa: F811
    monkeypatch.setattr(db, "agora_iso", lambda: AGORA)
    conexao = db.conectar("venda", novo_banco_url())
    publicacao.gravar(conexao, COMPRAS)
    yield conexao
    conexao.close()


def pela_banco(con):
    def pedir(pedido: dict) -> dict:
        return banco.executar(con, pedido["op"], {campo: valor for campo, valor in pedido.items() if campo != "op"})
    return pedir


def guardada(con, numero: int) -> tuple:
    linha = con.execute("SELECT situacao, cancelada FROM publicacao WHERE chave_origem = %s", (chave(numero),)).fetchone()
    return linha[0], linha[1]


def test_a_fila_tem_so_a_compra_aberta_com_marca_de_produto_e_a_suspensa_continua_nela(con):
    fila = compra_aberta.a_conferir(con, "pncp", agora=AGORA)
    assert [item["chave_origem"] for item in fila["compras"]] == [chave(2), chave(1)]  # gravadas na mesma hora: a que encerra primeiro
    assert fila["total"] == 2
    curta = compra_aberta.a_conferir(con, "pncp", 1, agora=AGORA)
    assert ([item["chave_origem"] for item in curta["compras"]], curta["total"]) == ([chave(2)], 2)
    assert compra_aberta.a_conferir(con, "outra_fonte", agora=AGORA) == {"compras": [], "total": 0, "recusados": []}


def test_a_compra_suspensa_ou_anulada_depois_da_leitura_tem_a_situacao_trocada_e_nenhuma_linha_some(con):
    respostas = {
        leitor.endereco_da_compra(chave(1)): (200, {"situacaoCompraId": 4, "situacaoCompraNome": "Suspensa"}),
        leitor.endereco_da_compra(chave(2)): (200, {"situacaoCompraId": 3, "situacaoCompraNome": "Anulada"}),
    }
    linhas_antes = con.execute("SELECT COUNT(*) FROM publicacao").fetchone()[0]
    resumo = leitor.conferir_compras_abertas(pela_banco(con), PortalDeTeste(respostas).portal())
    assert (resumo["na_fila"], resumo["abertas_com_produto"], resumo["conferidas"], resumo["gravadas"]) == (2, 2, 2, 2)
    assert resumo["pedidos_ao_portal"] == 2
    assert {item["chave_origem"]: (item["de"], item["para"]) for item in resumo["mudaram"]} == {
        chave(1): ("Divulgada no PNCP", "Suspensa"), chave(2): ("Suspensa", "Anulada")}
    assert guardada(con, 1) == ("Suspensa", 0)
    assert guardada(con, 2) == ("Anulada", 1)
    assert con.execute("SELECT COUNT(*) FROM publicacao").fetchone()[0] == linhas_antes
    # na rodada seguinte a anulada saiu da fila, e a suspensa, que não mudou, só tem a hora da gravação renovada
    pedidos: list[str] = []

    def pedir(pedido: dict) -> dict:
        pedidos.append(pedido["op"])
        return pela_banco(con)(pedido)

    de_novo = leitor.conferir_compras_abertas(pedir, PortalDeTeste(respostas).portal())
    assert (de_novo["na_fila"], de_novo["conferidas"], de_novo["gravadas"], de_novo["mudaram"]) == (1, 1, 1, [])
    assert pedidos == ["compras_abertas.a_conferir", "compras_abertas.gravar_situacao"]
    assert guardada(con, 1) == ("Suspensa", 0)


def test_a_compra_retomada_pelo_orgao_volta_a_contar_como_divulgada(con):
    respostas = {leitor.endereco_da_compra(chave(2)): (200, {"situacaoCompraId": 1,
                                                             "situacaoCompraNome": "Divulgada no PNCP"}),
                 leitor.endereco_da_compra(chave(1)): (200, {"situacaoCompraId": 1,
                                                             "situacaoCompraNome": "Divulgada no PNCP"})}
    resumo = leitor.conferir_compras_abertas(pela_banco(con), PortalDeTeste(respostas).portal())
    assert (resumo["conferidas"], resumo["gravadas"], len(resumo["mudaram"])) == (2, 2, 1)
    assert guardada(con, 2) == ("Divulgada no PNCP", 0)


def test_o_rodizio_faz_a_rodada_seguinte_continuar_de_onde_a_anterior_parou(con, monkeypatch):
    divulgada = (200, {"situacaoCompraId": 1, "situacaoCompraNome": "Divulgada no PNCP"})
    suspensa = (200, {"situacaoCompraId": 4, "situacaoCompraNome": "Suspensa"})
    respostas = {leitor.endereco_da_compra(chave(1)): divulgada, leitor.endereco_da_compra(chave(2)): suspensa}
    relidas: list[str] = []
    for hora in ("11", "12", "13", "14"):  # quatro rodadas que só têm tempo para uma compra cada
        monkeypatch.setattr(db, "agora_iso", lambda hora=hora: f"2026-12-09T{hora}:00:00-03:00")
        portal = PortalDeTeste(respostas)
        resumo = leitor.conferir_compras_abertas(pela_banco(con), portal.portal(), limite=1)
        assert (resumo["na_fila"], resumo["abertas_com_produto"], resumo["conferidas"], resumo["mudaram"]) == (1, 2, 1, [])
        relidas += portal.pedidos
    # nenhuma compra mudou, e mesmo assim as duas se revezam: a relida vai para o fim da fila
    assert relidas == [leitor.endereco_da_compra(chave(numero)) for numero in (2, 1, 2, 1)]
    assert [item["chave_origem"] for item in compra_aberta.a_conferir(con, "pncp")["compras"]] == [chave(2), chave(1)]


def test_a_rodada_que_fica_sem_tempo_grava_o_que_releu_e_a_seguinte_pega_o_resto(con, monkeypatch):
    divulgada = (200, {"situacaoCompraId": 1, "situacaoCompraNome": "Divulgada no PNCP"})
    respostas = {leitor.endereco_da_compra(chave(1)): divulgada, leitor.endereco_da_compra(chave(2)): divulgada}
    monkeypatch.setattr(db, "agora_iso", lambda: "2026-12-09T11:00:00-03:00")
    tempo = iter([True, False])
    primeira = PortalDeTeste(respostas)
    resumo = leitor.conferir_compras_abertas(pela_banco(con), primeira.portal(), lambda: next(tempo))
    assert (resumo["na_fila"], resumo["conferidas"], resumo["gravadas"]) == (2, 1, 1)  # o tempo acabou na segunda
    monkeypatch.setattr(db, "agora_iso", lambda: "2026-12-09T12:00:00-03:00")
    segunda = PortalDeTeste(respostas)
    leitor.conferir_compras_abertas(pela_banco(con), segunda.portal(), limite=1)
    assert primeira.pedidos == [leitor.endereco_da_compra(chave(2))]
    assert segunda.pedidos == [leitor.endereco_da_compra(chave(1))]  # a que ficou de fora é a primeira da vez seguinte


def test_o_portal_fora_do_ar_ou_sem_a_compra_nao_muda_a_situacao_dela(con):
    respostas = {leitor.endereco_da_compra(chave(1)): (404, None), leitor.endereco_da_compra(chave(2)): OSError}
    resumo = leitor.conferir_compras_abertas(pela_banco(con), PortalDeTeste(respostas).portal())
    assert (resumo["fora_do_portal"], resumo["sem_resposta"], resumo["conferidas"], resumo["gravadas"]) == (1, 1, 0, 1)
    assert (guardada(con, 1), guardada(con, 2)) == (("Divulgada no PNCP", 0), ("Suspensa", 0))
    sem_tempo = leitor.conferir_compras_abertas(pela_banco(con), PortalDeTeste(respostas).portal(), lambda: False)
    assert (sem_tempo["na_fila"], sem_tempo["pedidos_ao_portal"]) == (1, 0)  # a que não respondeu só volta no dia seguinte


# ---------- a compra que o Portal recusa (25/12/2026) ----------

def rodada_do_dia(con, monkeypatch, dia: int, ruins: dict[int, object], numeros=range(1, 40), **argumentos) -> tuple[dict, list[int]]:
    """A rodada das 10:00, dia dias depois de 09/12/2026. Devolve o resumo e as compras pedidas, na ordem."""
    hora = (datetime.fromisoformat(AGORA) + timedelta(days=dia)).isoformat()
    monkeypatch.setattr(db, "agora_iso", lambda: hora)
    divulgada = (200, {"situacaoCompraId": 1, "situacaoCompraNome": "Divulgada no PNCP"})
    fonte = PortalDeTeste({leitor.endereco_da_compra(chave(n)): ruins.get(n, divulgada) for n in numeros})
    resumo = leitor.conferir_compras_abertas(pela_banco(con), fonte.portal(), **argumentos)
    return resumo, list(dict.fromkeys(int(url.rsplit("/", 1)[1]) for url in fonte.pedidos))


@pytest.fixture
def tres_compras(con, monkeypatch):
    monkeypatch.setattr(db, "agora_iso", lambda: "2026-12-08T10:00:00-03:00")
    with db.escrever(con):
        con.execute("DELETE FROM publicacao")
    publicacao.gravar(con, [compra(n, encerra_em=f"2027-01-0{n}T18:00:00-03:00", situacao="Divulgada no PNCP") for n in (1, 2, 3)])
    return con


@pytest.mark.parametrize("recusa", [(403, None), (429, None), (200, b"<html>captcha</html>")])
def test_a_primeira_compra_recusada_em_tres_rodadas_nao_segura_as_de_tras(tres_compras, monkeypatch, recusa):
    primeira, pedidas = rodada_do_dia(tres_compras, monkeypatch, 0, {1: recusa})
    assert (pedidas, primeira["conferidas"], primeira["foram_para_a_lista"]) == ([1], 0, {})  # a primeira recusa para a rodada
    segunda, pedidas = rodada_do_dia(tres_compras, monkeypatch, 1, {1: recusa})
    assert (pedidas, segunda["conferidas"], list(segunda["foram_para_a_lista"])) == ([2, 3, 1], 2, [chave(1)])
    terceira, pedidas = rodada_do_dia(tres_compras, monkeypatch, 2, {1: recusa})
    assert (pedidas, terceira["conferidas"], terceira["foram_para_a_lista"]) == ([2, 3], 2, {})
    assert [item["chave_origem"] for item in terceira["recusados"]] == [chave(1)] and terceira["recusa_do_portal"] is None
    volta, pedidas = rodada_do_dia(tres_compras, monkeypatch, 8, {})  # 7 dias depois ela volta sozinha, e a leitura boa apaga a marca
    assert (pedidas, volta["conferidas"]) == ([2, 3, 1], 3)
    assert tres_compras.execute("SELECT COUNT(*) AS n FROM publicacao WHERE recusa_do_portal IS NOT NULL").fetchone()["n"] == 0


@pytest.mark.parametrize("codigo", [404, 410])
def test_a_compra_tirada_do_portal_vai_para_o_fim_da_fila_como_estava(tres_compras, monkeypatch, codigo):
    """Medido no registro de 16 a 24/12/2026: compras com 410 voltavam à frente da fila todo dia, até 3 dos 60 lugares da rodada."""
    primeira, pedidas = rodada_do_dia(tres_compras, monkeypatch, 0, {1: (codigo, None)}, limite=2)
    assert pedidas == [1, 2] and primeira["fora"] == [{"chave_origem": chave(1), "codigo": codigo}]
    assert (primeira["fora_do_portal"], primeira["sem_resposta"], primeira["conferidas"], primeira["gravadas"]) == (1, 0, 1, 2)
    assert guardada(tres_compras, 1) == ("Divulgada no PNCP", 0)
    assert rodada_do_dia(tres_compras, monkeypatch, 1, {1: (codigo, None)}, limite=2)[1] == [3, 1]


def test_compras_que_esgotam_o_tempo_da_rodada_nao_seguram_as_outras(tres_compras, monkeypatch):
    publicacao.gravar(tres_compras, [compra(n, encerra_em=f"2027-01-0{n}T18:00:00-03:00") for n in (4, 5, 6)])
    lidas = []
    for dia in range(2):
        tempo = iter([True] * 3)
        lidas.append(rodada_do_dia(tres_compras, monkeypatch, dia, {n: OSError for n in (1, 2, 3)}, tem_tempo=lambda: next(tempo, False))[1])
    assert lidas == [[1, 2, 3], [4, 5, 6]]


def test_a_gravacao_so_troca_a_linha_da_compra_e_recusa_o_pedido_torto(con):
    nova = {"fonte": "pncp", "situacao": "Suspensa", "cancelada": 0}
    resultado = compra_aberta.gravar_situacao(con, [
        {**nova, "chave_origem": chave(1)}, {**nova, "chave_origem": CONTRATO}, {**nova, "chave_origem": chave(99)}])
    assert resultado == {"atualizadas": 1, "sem_publicacao": 2}  # o contrato e a chave que não existe ficam de fora
    assert con.execute("SELECT situacao FROM publicacao WHERE chave_origem = %s", (CONTRATO,)).fetchone()[0] is None
    for torto in ({"fonte": "pncp"}, {**nova, "chave_origem": chave(1), "cancelada": 2},
                  {**nova, "chave_origem": chave(1), "situacao": 7}, {**nova, "chave_origem": ""}):
        with pytest.raises(PedidoInvalido):
            compra_aberta.gravar_situacao(con, [torto])
    with pytest.raises(PedidoInvalido):
        compra_aberta.gravar_situacao(con, "tudo")


def test_o_endereco_da_compra_sai_da_chave_e_a_chave_de_contrato_nao_tem_endereco():
    assert leitor.endereco_da_compra("83102277000152-1-000662/2026") == (
        "https://www.pncp.gov.br/api/consulta/v1/orgaos/83102277000152/compras/2026/662")
    assert leitor.endereco_da_compra(CONTRATO) is None
    assert leitor.endereco_da_compra("") is None


def test_a_funcao_do_banco_tem_as_duas_operacoes_e_confere_os_campos(con):
    assert {"compras_abertas.a_conferir", "compras_abertas.gravar_situacao"} <= set(banco.OPERACOES)
    for op, argumentos in (("compras_abertas.a_conferir", {}), ("compras_abertas.a_conferir", {"fonte": "pncp", "x": 1}),
                           ("compras_abertas.gravar_situacao", {}), ("compras_abertas.gravar_situacao", {"compras": []})):
        with pytest.raises(EventoInvalido):
            banco.executar(con, op, argumentos)


def test_a_compra_de_credenciamento_e_de_concurso_nao_entra_na_fila_e_a_de_pregao_continua_entrando(con):
    """Item 0.1.16 (Decisão 37): as duas modalidades gravadas pelo leitor de hora em hora não gastam o orçamento de
    pedidos da conferência diária, e a de modalidade nula ou de outra modalidade segue na fila."""
    publicacao.gravar(con, [compra(7, encerra_em=ABERTA, modalidade=12), compra(8, encerra_em=ABERTA, modalidade=3),
                            compra(9, encerra_em=ABERTA, modalidade=6)])
    fila = compra_aberta.a_conferir(con, "pncp", agora=AGORA)
    assert {item["chave_origem"] for item in fila["compras"]} == {chave(1), chave(2), chave(9)}
    assert fila["total"] == 3


# ---------------------------------------------------------------------------------------------------------
# A fila com o índice da migração 0038 (31/12/2026): as mesmas compras de antes, sem abrir a linha de cada marca na tabela

FILA_DE_ANTES = f"""
SELECT p.fonte, p.chave_origem, p.cnpj_orgao, p.situacao, p.cancelada, p.encerra_em, COUNT(*) OVER () AS total,
       p.atualizado_em, p.recusa_do_portal
  FROM publicacao p
 WHERE p.fonte = %(fonte)s
   AND p.etapa = 'compra'
   AND p.cancelada = 0
   AND NOT {compra_aberta.SQL_MODALIDADE_FORA_DA_VENDA}
   AND p.encerra_em > %(agora)s
   AND (p.fonte, p.chave_origem) IN (SELECT m.fonte, m.chave_origem FROM contrato_potencial m WHERE m.fonte = %(fonte)s)
"""


def _base_variada(con) -> None:
    """600 publicações sorteadas com semente fixa, com todo tipo de valor que a fila olha."""
    sorteio = random.Random(38)
    linhas = []
    for n in range(100, 700):
        linha = compra(n, sorteio.choice([OUVIDORIA, OUVIDORIA, "Merenda escolar"]), cancelada=int(sorteio.random() < 0.1),
                       modalidade=sorteio.choice([None, 6, 8, 12, 3]), situacao=sorteio.choice(["Divulgada no PNCP", "Suspensa", None]),
                       encerra_em=sorteio.choice([None, f"2026-12-{sorteio.randint(1, 28):02d}T18:00:00-03:00"]))
        linhas.append({**linha, "etapa": sorteio.choice(["compra", "compra", "contrato"]), "fonte": sorteio.choice(["pncp", "pncp", "outra_fonte"])})
    publicacao.gravar(con, linhas[:300])
    publicacao.gravar(con, linhas[300:])
    with db.escrever(con):
        for n in range(100, 700):
            vezes = sorteio.choice([0, 0, 0, 1, 2])
            recusa = f"o portal recusou {vezes} {'vez' if vezes == 1 else 'vezes'}, a última em 2026-12-{sorteio.randint(1, 9):02d}T08:00:00-03:00: HTTP 404"
            con.execute("UPDATE publicacao SET atualizado_em = %s, recusa_do_portal = %s WHERE chave_origem = %s",
                        (f"2026-12-{sorteio.randint(1, 9):02d}T08:00:00-03:00", recusa if vezes else None, chave(n)))


def test_a_fila_devolve_o_mesmo_que_a_consulta_de_antes(con, monkeypatch):
    _base_variada(con)
    pedidos = [(fonte, limite, agora) for fonte in ("pncp", "outra_fonte", "sem_nada") for limite in (1, 7, 500)
               for agora in (AGORA, "2026-11-01T10:00:00-03:00", "2026-12-20T18:00:00-03:00", "2027-06-01T10:00:00-03:00")]
    de_agora = [compra_aberta.a_conferir(con, fonte, limite, agora=agora) for fonte, limite, agora in pedidos]
    monkeypatch.setattr(compra_aberta, "_FILA", FILA_DE_ANTES)
    assert de_agora == [compra_aberta.a_conferir(con, fonte, limite, agora=agora) for fonte, limite, agora in pedidos]
    assert sum(len(fila["compras"]) for fila in de_agora) > 100 and any(fila["recusados"] for fila in de_agora)


def test_a_fila_procura_cada_marca_no_indice_das_compras_em_aberto(con):
    """Até 31/12/2026 a consulta abria a linha de cada marca da fonte na tabela e levava de 11 a 12 segundos dos 15 da função do banco."""
    _base_variada(con)
    con.execute("VACUUM ANALYZE publicacao")
    pedidos = []

    class Escuta:
        def execute(self, consulta, valores=None):
            pedidos.append((consulta, valores))
            return con.execute(consulta, valores)

    compra_aberta.a_conferir(Escuta(), "pncp", agora=AGORA)
    (consulta, valores), = pedidos
    con.execute("SET enable_seqscan = off")  # a tabela do teste é pequena, e nela o banco leria tudo de uma vez
    con.execute("SET enable_bitmapscan = off")
    nos = _nos(con.execute("EXPLAIN (FORMAT JSON) " + consulta, valores).fetchone()[0][0]["Plan"])
    procura, = [no for no in nos if no.get("Relation Name") == "publicacao"]
    assert procura["Index Name"] == "idx_publicacao_compra_em_aberto"
    assert "chave_origem = " in procura["Index Cond"] and "encerra_em > " in procura["Index Cond"]
