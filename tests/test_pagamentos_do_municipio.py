"""Os pagamentos da prefeitura por credor e o órgão que só recebe dinheiro dela (18/12/2026, migração 0012).

O portal é um simulado do formulário Livewire, montado com o arquivo CSV gravado de verdade (tests/fixtures/pagamentos_2025-01.csv.txt,
cortado em órgãos e em três credores fictícios). Nenhuma chamada à rede, e o banco é o Postgres de teste."""
from __future__ import annotations

import base64
import datetime as dt
import html
import json
import re
import urllib.error
from pathlib import Path

import pytest
from test_compras_leitor import CLIENTE, SEM_LIMITE

from contato import compras_da_copia, compras_leitor, db, orgaos_do_cliente
from contato import pagamentos_do_municipio as pm
from contato.lambdas import EventoInvalido, compras_banco
from tests.test_recusas_no_banco import passam_os_dias

CSV = (Path(__file__).parent / "fixtures" / "pagamentos_2025-01.csv.txt").read_text(encoding="utf-8")
HOJE = dt.date(2026, 12, 18)
PMMG = "16695025000197"


def csv_do(texto: str, mes: str) -> str:
    """O CSV gravado, com a data da liberação no mês pedido, como o portal de verdade devolve."""
    return re.sub(r'"(\d{2})/01/2025"(?=\r?$)', rf'"\g<1>/{mes}"', texto, flags=re.M)


class Livewire:
    """O portal de mentira: abre a página, aceita 'pesquisar' e entrega o CSV em 'exportarCsv'. Guarda o que recebeu."""

    def __init__(self, csv_do_mes: str = CSV, recusa_na_pagina: int | None = None, desafio: bool = False,
                 total: int | str | None = None) -> None:
        self.csv, self.recusa, self.desafio = csv_do_mes, recusa_na_pagina, desafio
        self.total = len(csv_do_mes.splitlines()) - 1 if total is None else total  # o que a tela da pesquisa diz que achou
        self.pedidos: list = []
        self.mes = "01/2025"
        self.snapshot = json.dumps({"data": {"anoPagementoDespesa": None}, "memo": {"name": "pagamentos"}})

    def __call__(self, pedido) -> bytes:
        self.pedidos.append(pedido)
        if self.recusa is not None:
            raise pm.PortalRecusou(f"o portal respondeu {self.recusa} a x")
        if pedido.get_method() == "GET":
            if self.desafio:
                return b"<html><title>Just a moment...</title></html>"
            cabecalho = json.dumps({"data": {"anoDespesaConvenio": None}})
            return (f'<div data-csrf="TOKEN" wire:snapshot="{html.escape(cabecalho)}"></div>'
                    f'<div wire:snapshot="{html.escape(self.snapshot)}"></div>').encode()
        corpo = json.loads(pedido.data)
        componente = corpo["components"][0]
        chamada = componente["calls"][0]["method"]
        assert corpo["_token"] == "TOKEN" and pedido.get_header("User-agent") == pm.AGENTE
        if chamada == "pesquisar":
            ano, mes, _ = componente["updates"]["dataInicialPagementoDespesa"].split("-")
            self.mes = f"{mes}/{ano}"
            return json.dumps({"components": [{"snapshot": '{"depois":"pesquisar"}', "effects": {"html": (
                f"<p>Mostrando <span>1</span> até <span>10</span> de <span>{self.total}</span> resultados</p>")}}]}).encode()
        assert componente["snapshot"] == '{"depois":"pesquisar"}'
        return json.dumps({"components": [{"snapshot": "{}", "effects": {"download": {
            "content": base64.b64encode(csv_do(self.csv, self.mes).encode()).decode()}}}]}).encode()


def portal(**kw) -> tuple[pm.Portal, Livewire, list]:
    servidor, pausas = Livewire(**kw), []
    return pm.Portal("https://portal.exemplo", "1", abrir=servidor, dormir=pausas.append), servidor, pausas


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


@pytest.fixture
def pedir(con):
    def _pedir(op, argumentos):
        argumentos = json.loads(json.dumps(argumentos))
        return json.loads(json.dumps(compras_banco.executar(con, op, argumentos)))
    return _pedir


# ---------- o CSV e o filtro ----------

def test_o_csv_gravado_vira_pagamentos_e_so_o_credor_publico_fica():
    linhas = pm.ler_csv(CSV)
    assert linhas[0] == {"credor": "POLÍCIA MILITAR DE MINAS GERAIS", "nap": "44874", "tipo": "Restos a Pagar", "data": "20/12/2024",
                         "liberacao": "15/01/2025", "centavos": 12244897}
    por_credor = {a["credor"]: a for a in pm.agregar(linhas, 2025, 1)}
    assert por_credor["POLÍCIA MILITAR DE MINAS GERAIS"]["pagamentos"] == 3
    assert por_credor["POLÍCIA MILITAR DE MINAS GERAIS"]["naps"].split(",")[0] == "44874"
    assert "PADARIA FICTICIA LTDA" not in por_credor and "JOAO FICTICIO DA SILVA" not in por_credor
    assert {"CAMARA MUNICIPAL DE CONTAGEM", "SECRETARIA DE ESTADO DA SAUDE", "INSTITUTO ESTADUAL DE TESTE"} <= set(por_credor)


def test_csv_que_mudou_de_colunas_para_a_leitura():
    with pytest.raises(pm.PagamentosInvalidos, match="mudou"):
        pm.ler_csv('"Credor","Valor"\n"X","R$1,00"\n')


@pytest.mark.parametrize("credor,orgao,casa", [
    ("POLÍCIA MILITAR DE MINAS GERAIS", "POLICIA MILITAR DO ESTADO DE MINAS GERAIS", True),
    ("Secretaria de Estado de Fazenda de Minas Gerais", "SECRETARIA DE ESTADO DE FAZENDA DE MINAS GERAIS", True),
    ("SECRETARIA DE ESTADO DA SAUDE", "SECRETARIA DE ESTADO DE FAZENDA DE MINAS GERAIS", False),
    ("SECRETARIA DE ESTADO DE SAUDE", "SECRETARIA MUNICIPAL DE SAUDE DE CONTAGEM", False),
    ("ESTADO DE MINAS GERAIS", "Secretaria de Estado de Fazenda de Minas Gerais", False),
    ("SECRETARIA DE ESTADO DA FAZENDA", "Secretaria de Estado de Fazenda de Minas Gerais", False),
    ("POLICIA MILITAR DO ESTADO DE SAO PAULO", "POLICIA MILITAR DE MINAS GERAIS", False),
    ("PADARIA", "PADARIA FICTICIA", False)])
def test_o_nome_do_credor_casa_so_com_o_mesmo_orgao(credor, orgao, casa):
    assert pm.nomes_casam(credor, orgao) is casa


# ---------- o portal ----------

def test_o_portal_pesquisa_o_mes_e_baixa_o_csv_com_3_segundos_entre_pedidos():
    p, servidor, pausas = portal()
    assert p.ler_mes(2025, 1) == CSV
    assert pausas == [3.0, 3.0, 3.0]
    pesquisa = json.loads(servidor.pedidos[1].data)["components"][0]["updates"]
    assert pesquisa == {"anoPagementoDespesa": "2025", "dataInicialPagementoDespesa": "2025-01-01",
                        "dataFinalPagementoDespesa": "2025-01-31", "ugPagementoDespesa": "1"}


def test_o_portal_escolhe_o_snapshot_do_proprio_formulario_e_nao_o_primeiro_da_pagina():
    p, servidor, _ = portal()
    p.ler_mes(2025, 2)
    assert json.loads(servidor.pedidos[1].data)["components"][0]["snapshot"] == servidor.snapshot


@pytest.mark.parametrize("kw,texto", [({"recusa_na_pagina": 429}, "429"), ({"desafio": True}, "teste de robo")])
def test_recusa_ou_desafio_para_a_leitura_sem_tentar_outro_caminho(kw, texto):
    p, servidor, _ = portal(**kw)
    with pytest.raises(pm.PortalRecusou, match=texto):
        p.ler_mes(2025, 1)
    assert len(servidor.pedidos) == 1


def test_erro_de_rede_vira_recusa_sem_o_endereco_do_pedido():
    p = pm.Portal("https://portal.exemplo", "1")
    p._opener.open = lambda *a, **k: (_ for _ in ()).throw(urllib.error.HTTPError("u", 403, "x", {}, None))  # type: ignore[method-assign]
    with pytest.raises(pm.PortalRecusou, match="403"):
        p.ler_mes(2025, 1)


def test_os_meses_da_rodada_sao_o_anterior_e_o_corrente():
    assert pm.meses_da_rodada(dt.date(2026, 1, 3)) == [(2025, 12), (2026, 1)]


# ---------- o banco ----------

def test_a_rotina_grava_liga_o_orgao_incluido_e_repetir_nao_muda_nada(con, pedir):
    # A PMMG saiu da lista em 20/12/2026 (migração 0033, decisão de pessoa). Para provar o caminho do órgão incluído, que continua no
    # código, o teste a devolve à situação da semente.
    con.execute("UPDATE orgao_do_cliente SET situacao = 'incluido', origem = 'semente' WHERE cnpj = %s", (PMMG,))
    p, _, _ = portal()
    r = pm.ler_e_gravar(p, pedir, HOJE, meses=[(2025, 1)])
    assert r["completo"] and r["credores_publicos"] == 5
    assert con.execute("SELECT count(*) FROM pagamento_a_credor").fetchone()[0] == 5
    linha = con.execute("SELECT situacao, origem, prova FROM orgao_do_cliente WHERE cnpj = %s", (PMMG,)).fetchone()
    assert linha["situacao"] == "incluido" and "pagamento" in linha["prova"].lower()
    assert {l["cnpj"]: l["situacao"] for l in r["ligacao"]["ligados"]}[PMMG] == "incluido"  # o já incluído continua incluído
    segunda = pm.ler_e_gravar(portal()[0], pedir, HOJE, meses=[(2025, 1)])
    assert segunda["meses"][0]["novos"] == 0 and segunda["meses"][0]["mudados"] == 0 and segunda["meses"][0]["iguais"] == 5


ESTADUAL = "33333333000102"  # o "INSTITUTO ESTADUAL DE TESTE" do CSV, que o banco só conhece por uma compra de fora da lista


def _compra_de_fora_do_instituto(con):
    compra = compras_da_copia.de_fora_do_piloto({"chave_origem": f"{ESTADUAL}-1-000001/2026", "objeto": "teste", "cnpj_orgao": ESTADUAL,
                                                 "orgao": "INSTITUTO ESTADUAL DE TESTE", "esfera": "E", "poder": "E"})
    orgaos_do_cliente.registrar_compras_de_fora(con, [compra], "2026-12-18")


def test_orgao_novo_que_recebe_pagamento_fica_em_duvida_e_duas_rodadas_nao_o_incluem(con, pedir):
    # Ramon, 19/12/2026, à pergunta "órgão municipal novo entra sozinho ou espera uma pessoa?": "órgão novo fica em dúvida e o vetor fica pra depois".
    _compra_de_fora_do_instituto(con)
    r = pm.ler_e_gravar(portal()[0], pedir, HOJE, meses=[(2025, 1)])
    assert {l["cnpj"]: l["situacao"] for l in r["ligacao"]["ligados"]}[ESTADUAL] == "duvida"
    pm.ler_e_gravar(portal()[0], pedir, HOJE, meses=[(2025, 1)])
    pedir("orgaos_do_cliente.classificar", {"ciclo": "2026-12-19", "cidade": "Contagem"})
    linha = con.execute("SELECT situacao, origem, prova, motivo, esfera, poder FROM orgao_do_cliente WHERE cnpj = %s", (ESTADUAL,)).fetchone()
    assert linha["situacao"] == "duvida" and linha["origem"] == "rotina" and "pagamento(s) da prefeitura" in linha["prova"]
    assert "órgão novo fica em dúvida e o vetor fica pra depois" in linha["motivo"] and (linha["esfera"], linha["poder"]) == ("E", "E")
    # Decisão 27 e Decisão 29 do Ramon, 20/12/2026: a dúvida nova já nasce com a confirmação do setor pendente (migração 0033).
    pendente = con.execute("SELECT confirmacao_pendente FROM orgao_do_cliente WHERE cnpj = %s", (ESTADUAL,)).fetchone()[0]
    assert pendente == orgaos_do_cliente.CONFIRMACAO_DA_DUVIDA
    assert ESTADUAL not in pedir("orgaos_do_cliente.listar", {})["cnpjs"]
    assert ESTADUAL in [d["cnpj"] for d in pedir("orgaos_do_cliente.duvidas", {})["duvidas"]]


def test_a_duvida_que_ja_estava_na_tabela_ganha_o_pagamento_na_prova_e_continua_em_duvida(con, pedir):
    con.execute("INSERT INTO orgao_do_cliente (cnpj, nome, situacao, motivo, origem, decidido_em) VALUES (%s, 'INSTITUTO ESTADUAL DE TESTE', "
                "'duvida', 'aberta pela rotina', 'rotina', '2026-12-18')", (ESTADUAL,))
    pm.ler_e_gravar(portal()[0], pedir, HOJE, meses=[(2025, 1)])
    linha = con.execute("SELECT situacao, prova, motivo FROM orgao_do_cliente WHERE cnpj = %s", (ESTADUAL,)).fetchone()
    assert linha["situacao"] == "duvida" and "pagamento(s) da prefeitura" in linha["prova"] and linha["motivo"] == "aberta pela rotina"


def test_credor_publico_sem_cnpj_fica_na_lista_e_nao_some(con, pedir):
    pm.ler_e_gravar(portal()[0], pedir, HOJE, meses=[(2025, 1)])
    sem = {c["credor"]: c for c in pedir("pagamentos_do_municipio.sem_cnpj", {})["credores"]}
    assert sem["SECRETARIA DE ESTADO DA SAUDE"]["valor_centavos"] == 100050
    assert "nenhum CNPJ" in sem["SECRETARIA DE ESTADO DA SAUDE"]["motivo"]
    assert "POLÍCIA MILITAR DE MINAS GERAIS" not in sem


def test_a_prova_da_camara_fica_e_a_decisao_de_pessoa_nao_muda(con, pedir):
    # A PMMG saiu da lista por decisão de pessoa (migração 0033, Decisão 29 do Ramon): o pagamento não a põe de volta nem muda a linha.
    antes = con.execute("SELECT situacao, origem, prova, motivo, confirmacao_pendente FROM orgao_do_cliente WHERE cnpj = %s", (PMMG,)).fetchone()
    r = pm.ler_e_gravar(portal()[0], pedir, HOJE, meses=[(2025, 1)])
    assert con.execute("SELECT situacao, origem, prova, motivo, confirmacao_pendente FROM orgao_do_cliente WHERE cnpj = %s", (PMMG,)).fetchone() == antes
    assert antes["situacao"] == "excecao" and PMMG not in [l["cnpj"] for l in r["ligacao"]["ligados"]]
    camara = con.execute("SELECT situacao, prova FROM orgao_do_cliente WHERE cnpj = '18561209000190'").fetchone()
    # A Câmara saiu da lista por decisão de pessoa (migração 0026): o pagamento não a põe de volta, e a prova do repasse continua na linha.
    assert camara["situacao"] == "excecao" and "lei_5539" in camara["prova"] and "lei_e_anexo_n_5679" in camara["prova"]


def test_a_migracao_traz_a_prova_dos_nove_cnpjs_das_168_compras(con):
    linhas = {l["cnpj"]: l for l in con.execute("SELECT cnpj, situacao, prova, motivo FROM orgao_do_cliente").fetchall()}
    # Os 7 da 0012 saíram da lista em 20/12/2026 (migração 0033, Decisão 29 do Ramon), e a prova de cada um ficou na linha.
    do_estado_e_da_uniao = ["16695025000197", "16907746000113", "17504325000104", "05487631000109", "00394494010441", "00394494011928",
                            "00394494011090"]
    assert all(linhas[c]["situacao"] == "excecao" and linhas[c]["prova"] for c in do_estado_e_da_uniao)
    for c in ("03389126000198", "17322264000164", "65179400000151"):
        assert linhas[c]["situacao"] == "duvida" and linhas[c]["prova"] is None and "Procurado em 18/12/2026" in linhas[c]["motivo"]


def test_as_operacoes_da_lambda_recusam_evento_fora_do_formato(con):
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "pagamentos_do_municipio.gravar", {"ano": 2025})
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "pagamentos_do_municipio.gravar", {"ano": 2025, "mes": 13, "hoje": "2026-12-18", "credores": [], "linhas_lidas": 0})
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "pagamentos_do_municipio.ligar", {"dia": "ontem"})


# ---------- a porta do leitor ----------

def test_a_porta_do_leitor_roda_pagamentos_ler_e_recusa_campo_fora_da_lista(pedir):
    p, _, _ = portal()
    r = compras_leitor.rodar("pagamentos.ler", {"hoje": "2026-12-18"}, CLIENTE, pedir, prazo=SEM_LIMITE, portal_de_pagamentos=p)
    assert r["completo"] and [m["mes"] for m in r["meses"]] == ["2026-11", "2026-12"]
    with pytest.raises(ValueError, match="aceita so"):
        compras_leitor.rodar("pagamentos.ler", {"cnpj": "1"}, CLIENTE, pedir, prazo=SEM_LIMITE)


def test_recusa_do_portal_volta_incompleta_com_o_motivo(pedir):
    p, _, _ = portal(recusa_na_pagina=403)
    r = compras_leitor.rodar("pagamentos.ler", {"hoje": "2026-12-18"}, CLIENTE, pedir, prazo=SEM_LIMITE, portal_de_pagamentos=p)
    assert r["completo"] is False and "403" in r["pendentes"][0]


def test_nome_parecido_ou_de_outra_esfera_nunca_entra_sozinho_e_empresa_privada_nao_vira_orgao(con, pedir):
    """O relatório só traz o nome do credor. Os três casos que enganariam um casamento frouxo: Estado contra Município, nome contido em outro
    (outro estado) e empresa privada com palavra de órgão no nome."""
    for cnpj, nome in (("11111111000111", "Secretaria Municipal de Saúde de Contagem"), ("22222222000122", "Secretaria de Estado de Fazenda de Minas Gerais")):
        con.execute("INSERT INTO orgao_do_cliente (cnpj, nome, situacao, motivo, origem, decidido_em) VALUES (%s, %s, 'duvida', 'teste', 'rotina', '2026-12-18')",
                    (cnpj, nome))
    antes = con.execute("SELECT cnpj, situacao FROM orgao_do_cliente ORDER BY cnpj").fetchall()
    csv = (CSV.splitlines()[0] + "\n" + "\n".join(f'"{n}",{i},2,"Restos a Pagar","10/01/2025","1","15/01/2025","R$100,00","R$0,00","15/01/2025"' for i, n in enumerate(
        ["SECRETARIA DE ESTADO DE SAUDE", "ESTADO DE MINAS GERAIS", "SECRETARIA DE ESTADO DA FAZENDA", "ESTADO MAIOR SERVICOS DE ENGENHARIA", "UNIAO COMERCIO DE ALIMENTOS LTDA"], 1)))
    r = pm.ler_e_gravar(portal(csv_do_mes=csv)[0], pedir, HOJE, meses=[(2025, 1)])
    assert r["ligacao"]["ligados"] == []
    assert con.execute("SELECT cnpj, situacao FROM orgao_do_cliente ORDER BY cnpj").fetchall() == antes
    sem = {c["credor"]: c["motivo"] for c in pedir("pagamentos_do_municipio.sem_cnpj", {})["credores"]}
    assert "22222222000122" in sem["SECRETARIA DE ESTADO DA FAZENDA"] and "parecido" in sem["SECRETARIA DE ESTADO DA FAZENDA"]
    assert "nenhum CNPJ" in sem["SECRETARIA DE ESTADO DE SAUDE"] and "UNIAO COMERCIO DE ALIMENTOS LTDA" not in sem
    assert con.execute("SELECT count(*) FROM orgao_do_cliente WHERE origem = 'rotina' AND prova IS NOT NULL").fetchone()[0] == 0


def test_desde_le_o_passado_uma_vez_e_o_prazo_curto_para_dizendo_de_onde_continuar(pedir):
    p, _, _ = portal()
    r = compras_leitor.rodar("pagamentos.ler", {"hoje": "2026-12-18", "desde": "2025-01"}, CLIENTE, pedir, prazo=SEM_LIMITE, portal_de_pagamentos=p)
    assert r["completo"] and len(r["meses"]) == 24 and r["meses"][0]["mes"] == "2025-01" and r["meses"][-1]["mes"] == "2026-12"
    for ruim in ("2020-01", "2027-01", "2025-13", "x"):
        with pytest.raises(ValueError, match="desde"):
            compras_leitor.rodar("pagamentos.ler", {"hoje": "2026-12-18", "desde": ruim}, CLIENTE, pedir, prazo=SEM_LIMITE)
    curto = compras_leitor.Prazo(30)  # menos que a folga de um mes: nao comeca nenhum e diz de onde continuar
    r = compras_leitor.rodar("pagamentos.ler", {"hoje": "2026-12-18", "desde": "2025-01"}, CLIENTE, pedir, prazo=curto, portal_de_pagamentos=p)
    assert r["completo"] is False and "desde=2025-01" in r["pendentes"][0] and r["meses"] == []


# ---------- a rodada das 05:00 que parava pela metade (23/12/2026) ----------

class PortalQueCai:
    """O portal que não responde nas primeiras chamadas de um mês. `quedas` diz quantas por mês."""

    def __init__(self, quedas: dict, erro=pm.PortalForaDoAr) -> None:
        self.quedas, self.erro, self.pedidos, self.pausas = dict(quedas), erro, [], []
        self.dormir = self.pausas.append

    def ler_mes(self, ano, mes):
        self.pedidos.append((ano, mes))
        if self.quedas.get((ano, mes), 0) > 0:
            self.quedas[(ano, mes)] -= 1
            raise self.erro("o portal respondeu 504 a update")
        return csv_do(CSV, f"{mes:02d}/{ano}")


def _rodar(p, pedir, prazo=SEM_LIMITE, **argumentos):
    return compras_leitor.rodar("pagamentos.ler", {"hoje": "2026-12-18", **argumentos}, CLIENTE, pedir, prazo=prazo, portal_de_pagamentos=p)


def test_o_mes_que_caiu_uma_vez_e_pedido_de_novo_e_a_rodada_fecha_completa(pedir):
    p = PortalQueCai({(2026, 11): 1})
    r = _rodar(p, pedir)
    assert r["completo"] and r["recusa"] is None and [m["mes"] for m in r["meses"]] == ["2026-11", "2026-12"]
    assert p.pedidos == [(2026, 11), (2026, 11), (2026, 12)] and p.pausas == [pm.ESPERAS_S[0]]


def test_o_mes_que_nao_veio_nao_impede_o_seguinte_e_o_motivo_volta_escrito(pedir):
    p = PortalQueCai({(2026, 11): 99})
    r = _rodar(p, pedir)
    assert not r["completo"] and [m["mes"] for m in r["meses"]] == ["2026-12"]
    assert r["pendentes"] == ["2026-11: o portal respondeu 504 a update, em 3 tentativa(s)"] and p.pausas == list(pm.ESPERAS_S)
    r = _rodar(PortalQueCai({(2026, 11): 99, (2026, 12): 99}), pedir)
    assert len(r["pendentes"]) == 2 and r["meses"] == []


def test_a_recusa_nao_e_tentada_de_novo_nem_pede_o_mes_seguinte(pedir):
    p = PortalQueCai({(2026, 11): 99}, erro=pm.PortalRecusou)
    r = _rodar(p, pedir)
    assert p.pedidos == [(2026, 11)] and p.pausas == [] and len(r["pendentes"]) == 1


def test_o_mes_recusado_em_tres_dias_nao_deixa_o_outro_sem_leitura(con, pedir):
    """25/12/2026: a leitura começava sempre pelo mês anterior, parava na recusa dele, e o mês corrente só era lido na virada do mês."""
    def dia(dias: float = 1, **quedas) -> tuple[dict, list]:
        passam_os_dias(con, dias)
        p = PortalQueCai({(2026, 11): 99} if quedas.get("recusa", True) else {}, erro=pm.PortalRecusou)
        return _rodar(p, pedir), p.pedidos

    r, pedidos = dia()
    assert pedidos == [(2026, 11)] and "os meses seguintes nao foram pedidos" in r["recusa"]
    r, pedidos = dia()
    assert pedidos == [(2026, 12), (2026, 11)] and [m["mes"] for m in r["meses"]] == ["2026-12"] and "o mes foi para a lista dos recusados" in r["recusa"]
    assert [(i["fila"], i["chave_do_item"]) for i in pedir("recusas_do_portal.lista", {})["itens"]] == [("pagamentos_do_municipio", "2026-11")]
    r, pedidos = dia()
    assert pedidos == [(2026, 12)] and r["completo"] and r["descansam"] == ["2026-11"]                     # na lista, ele descansa sem alarme
    r, pedidos = dia(dias=7, recusa=False)
    assert pedidos == [(2026, 12), (2026, 11)] and r["completo"] and r["descansam"] == [] and pedir("recusas_do_portal.lista", {})["total"] == 0


def test_com_os_dois_meses_recusados_um_pedido_por_dia_mostra_se_o_portal_voltou(con, pedir):
    """Com a fila inteira descansando, a rodada não fica muda: ela pede um mês, e o alarme toca todo dia até o portal voltar."""
    for _ in range(8):
        passam_os_dias(con)
        p = PortalQueCai({(2026, 11): 99, (2026, 12): 99}, erro=pm.PortalRecusou)
        assert _rodar(p, pedir)["recusa"] and 1 <= len(p.pedidos) <= 2
    passam_os_dias(con)
    r = _rodar(PortalQueCai({}), pedir)
    assert r["meses"] and r["recusa"] is None


def test_a_leitura_do_passado_nao_le_nem_deixa_marca_de_recusa(con, pedir):
    for _ in range(2):
        p = PortalQueCai({(2026, 11): 99}, erro=pm.PortalRecusou)
        assert "nao foram pedidos" in _rodar(p, pedir, desde="2026-11")["recusa"] and p.pedidos == [(2026, 11)]
        passam_os_dias(con)
    assert pedir("recusas_do_portal.ler", {"fila": "pagamentos_do_municipio"})["marcas"] == {}


def test_o_mes_que_nao_se_le_nao_esconde_o_seguinte(pedir):
    p = PortalQueCai({})
    p.ler_mes = lambda ano, mes: "outra coluna\nx\n" if mes == 11 else csv_do(CSV, f"{mes:02d}/{ano}")
    r = _rodar(p, pedir)
    assert [m["mes"] for m in r["meses"]] == ["2026-12"] and r["com_alarme"] == ["2026-11"] and "faltam as colunas" in r["recusa"]


def test_sem_tempo_para_a_espera_o_mes_fica_pendente_sem_dormir(pedir):
    p = PortalQueCai({(2026, 11): 99})
    r = _rodar(p, pedir, prazo=compras_leitor.Prazo(90))  # cabe um mês, não cabe a espera de 60 s mais outro mês
    assert p.pausas == [] and "em 1 tentativa(s)" in r["pendentes"][0]


@pytest.mark.parametrize("codigo,classe", [(502, True), (504, True), (403, False), (429, False)])
def test_so_o_erro_do_servidor_conta_como_portal_fora_do_ar(codigo, classe):
    p = pm.Portal("https://portal.exemplo", "1")
    p._opener.open = lambda *a, **k: (_ for _ in ()).throw(urllib.error.HTTPError("u", codigo, "x", {}, None))  # type: ignore[method-assign]
    with pytest.raises(pm.PortalRecusou) as erro:
        p.ler_mes(2025, 1)
    assert isinstance(erro.value, pm.PortalForaDoAr) is classe and erro.value.do_robo is (codigo == 429)


def test_a_lambda_termina_com_erro_quando_a_rodada_diaria_fica_pela_metade(monkeypatch, capsys):
    """O alarme desta função olha a métrica Errors. Antes a rodada incompleta voltava ok e nenhum alarme acendia."""
    from contato.lambdas import compras_leitor as lambda_leitor
    monkeypatch.setattr(compras_leitor, "pedir_ao_piloto", lambda funcao, api=None: lambda op, argumentos: {"pegou": True, "dono": "x"})
    monkeypatch.setattr(compras_leitor, "com_orgaos_do_banco", lambda cliente, pedir: cliente)
    monkeypatch.setattr(compras_leitor, "rodar", lambda *a, **k: {"completo": False, "pendentes": ["2026-11: o portal respondeu 504 a update"]})
    with pytest.raises(RuntimeError, match="pela metade.*504"):
        lambda_leitor.handler({"op": "pagamentos.ler"})
    assert "o que faltou: 2026-11" in capsys.readouterr().err
    assert lambda_leitor.handler({"op": "pagamentos.ler", "desde": "2025-01"})["ok"]  # a leitura do passado continua na chamada seguinte
    assert lambda_leitor.handler({"op": "plano.ler"})["ok"]



# ---------- a rodada que tenta de novo no mesmo dia (26/12/2026) ----------

@pytest.fixture
def dia_dos_pagamentos(con, pedir, monkeypatch):
    """O dia inteiro pela função de verdade, com o registro de rodada numa lista. rodada(hora, quedas) devolve a resposta e os meses que ela pediu ao portal."""
    from carga_mapa import rodada as registro
    from contato.lambdas import compras_leitor as funcao

    linhas: dict[str, dict] = {}
    agora = [dt.datetime(2026, 12, 18, 5, tzinfo=db.FUSO)]

    def captacao(pedido: dict):
        if pedido["op"] == registro.OP_ABRIR:
            linhas[pedido["run_id"]] = {"programa": pedido["programa"], "estado": "rodando", "inicio": agora[0].isoformat(timespec="seconds")}
        elif pedido["op"] == registro.OP_FECHAR:
            linhas[pedido["run_id"]].update(estado=pedido["estado"], erro=pedido["erro"])
        else:
            assert pedido["op"] == "consulta.ler" and f"job = '{funcao.PAGAMENTOS_DO_DIA}' AND estado = 'ok' AND inicio >= '{agora[0]:%Y-%m-%d}'" in pedido["sql"]
            return {"linhas": [[min((l["inicio"] for l in linhas.values() if (l["programa"], l["estado"]) == (funcao.PAGAMENTOS_DO_DIA, "ok")
                                     and l["inicio"] >= f"{agora[0]:%Y-%m-%d}"), default=None)]]}

    portais: list = []
    monkeypatch.setattr(funcao, "registro_na_captacao", lambda: captacao)
    monkeypatch.setattr(funcao, "_agora", lambda: agora[0])
    monkeypatch.setattr(compras_leitor, "pedir_ao_piloto", lambda nome, api=None: pedir)
    monkeypatch.setattr(compras_leitor, "com_orgaos_do_banco", lambda cliente, pedir: cliente)
    monkeypatch.setattr(pm, "Portal", lambda *a, **k: portais[-1])
    monkeypatch.setattr(funcao.copia_das_intencoes, "do_dia", lambda *a: None)          # a cópia das intenções já foi feita. Quem a prova é tests/test_intencoes_de_registro.py
    entrada = registro.registrada(funcao._programa, funcao._linhas, lambda: captacao)(funcao.handler.__wrapped__)

    def rodada(hora: int, quedas: dict, erro=pm.PortalForaDoAr, **evento):
        agora[0] = agora[0].replace(hour=hora)
        portais.append(PortalQueCai(quedas, erro=erro))
        return entrada({"op": "pagamentos.ler", "hoje": "2026-12-18", **({} if "desde" in evento else {"tenta_ate": 11}), **evento}), portais[-1].pedidos
    rodada.linhas = linhas
    return rodada


FORA = {(2026, 11): 99, (2026, 12): 99}


def test_a_queda_das_5_e_lida_as_7_sem_alarme_e_as_seguintes_nao_pedem_nada(dia_dos_pagamentos):
    """As três quedas de 24 a 26/12/2026: o portal respondeu 500 às 05:00 e voltou de manhã, e a rodada seguinte era só a do outro dia."""
    r, pedidos = dia_dos_pagamentos(5, dict(FORA))
    assert r["ok"] and r["resultado"]["completo"] is False and len(pedidos) == 2 * pm.TENTATIVAS      # sem erro na função: o alarme não toca
    (linha,) = dia_dos_pagamentos.linhas.values()
    assert linha["estado"] == "falhou" and "504" in linha["erro"]                                      # e a linha da rodada diz o que houve
    r, pedidos = dia_dos_pagamentos(7, {})
    assert r["resultado"]["completo"] and [m["mes"] for m in r["resultado"]["meses"]] == ["2026-11", "2026-12"]
    for hora in (9, 11):
        r, pedidos = dia_dos_pagamentos(hora, dict(FORA))
        assert pedidos == [] and r["resultado"]["ja_lidos_hoje_em"].startswith("2026-12-18T07:00") and r["resultado"]["completo"]


def test_o_portal_fora_ate_as_11_levanta_o_erro_na_ultima(dia_dos_pagamentos):
    for hora in (5, 7, 9):
        assert dia_dos_pagamentos(hora, dict(FORA))[0]["resultado"]["completo"] is False
    with pytest.raises(RuntimeError, match="ficou pela metade.*504"):
        dia_dos_pagamentos(11, dict(FORA))
    assert [l["estado"] for l in dia_dos_pagamentos.linhas.values()] == ["falhou"] * 4


def test_o_mes_que_entra_na_lista_dos_recusados_avisa_na_hora_e_o_disparo_a_mao_sempre_le(con, dia_dos_pagamentos):
    dia_dos_pagamentos(5, {(2026, 11): 1}, erro=pm.PortalRecusou)      # a primeira recusa espera a rodada das 7, como manda a regra comum
    passam_os_dias(con)
    with pytest.raises(RuntimeError, match="2026-11: .*foi para a lista dos recusados"):
        dia_dos_pagamentos(5, {(2026, 11): 1}, erro=pm.PortalRecusou)
    assert dia_dos_pagamentos(7, {})[1] == [(2026, 12)]                # na lista, novembro descansa
    assert dia_dos_pagamentos(9, {}, tenta_ate=None)[1] == [(2026, 12)]      # sem tenta_ate ela lê, mesmo com o dia já lido


def test_a_leitura_do_passado_nao_passa_pela_do_dia(dia_dos_pagamentos):
    assert dia_dos_pagamentos(6, {}, desde="2026-12")[0]["resultado"]["completo"]
    assert [l["programa"] for l in dia_dos_pagamentos.linhas.values()] == ["carga-mapa-compras-leitor pagamentos.ler desde"]
    assert dia_dos_pagamentos(7, {})[1] == [(2026, 11), (2026, 12)]


def test_sem_o_registro_de_rodada_ela_le(dia_dos_pagamentos, monkeypatch, capsys):
    from contato.lambdas import compras_leitor as funcao

    def fora():
        raise RuntimeError("a captacao nao respondeu")

    monkeypatch.setattr(funcao, "registro_na_captacao", fora)
    assert len(dia_dos_pagamentos(7, {})[1]) == 2 and "nao deu para saber" in capsys.readouterr().err



def test_a_pergunta_ao_registro_roda_na_funcao_de_verdade_da_captacao(novo_banco_url, monkeypatch):
    """A consulta.ler de verdade, sobre o registro de rodada: só a rodada do dia, completa e de hoje, conta."""
    from contato import registro
    from contato.lambdas import banco, compras_leitor as funcao

    con = db.conectar("venda", novo_banco_url())
    try:
        monkeypatch.setattr(funcao, "registro_na_captacao", lambda: lambda pedido: banco.executar(con, pedido["op"], {"sql": pedido["sql"]}))
        for n, (programa, estado) in enumerate(((funcao.PAGAMENTOS_DO_DIA, "falhou"), (f"{funcao.PAGAMENTOS_DO_DIA} desde", "ok"), ("vazio", "ok"))):
            registro.abrir_rodada(con, programa if programa != "vazio" else "carga-mapa-compras-copia", f"{n:032x}")
            registro.fechar_rodada(con, run_id=f"{n:032x}", estado=estado)
        assert funcao._pagamentos_ja_lidos_hoje() is None
        registro.abrir_rodada(con, funcao.PAGAMENTOS_DO_DIA, "a" * 32)
        assert funcao._pagamentos_ja_lidos_hoje() is None       # a que ainda roda não conta
        registro.fechar_rodada(con, run_id="a" * 32, estado="ok")
        assert funcao._pagamentos_ja_lidos_hoje().startswith(f"{dt.datetime.now(db.FUSO):%Y-%m-%dT}")
        with db.escrever(con):
            con.execute("UPDATE historico_de_execucao_dos_programas_com_custo_e_erro SET inicio = %s", (f"{dt.datetime.now(db.FUSO) - dt.timedelta(days=1):%Y-%m-%dT%H:%M:%S}-03:00",))
        assert funcao._pagamentos_ja_lidos_hoje() is None       # a de ontem também não
    finally:
        con.close()


@pytest.mark.parametrize("ruim", [{"tenta_ate": 24}, {"tenta_ate": "11"}, {"tenta_ate": True}, {"tenta_ate": 11, "desde": "2026-11"}])
def test_tenta_ate_fora_da_regra_e_recusado(ruim):
    with pytest.raises(ValueError, match="tenta_ate"):
        compras_leitor.rodar("pagamentos.ler", {"hoje": "2026-12-18", **ruim}, CLIENTE, lambda op, argumentos: {}, prazo=SEM_LIMITE)


def test_o_que_o_banco_guardou_por_mes_sai_em_paginas_so_de_leitura(pedir):
    _rodar(portal()[0], pedir)
    linhas, depois = [], None
    while True:
        r = pedir("leitura.pagina", {"conjunto": "pagamentos_a_credor", "limite": 2, **({"depois_de": depois} if depois else {})})
        linhas, depois = linhas + r["linhas"], r["proxima"]
        if depois is None:
            break
    assert len(linhas) == 10 and len({(l["ano"], l["mes"], l["credor"]) for l in linhas}) == 10
    assert [(l["mes"], l["pagamentos"], l["valor_centavos"]) for l in linhas if l["credor"] == "CAMARA MUNICIPAL DE CONTAGEM"] == [(11, 1, 753785013), (12, 1, 753785013)]


CABECALHO = CSV.splitlines()[0]
INSS, PREFEITURA = "INSS - INSTITUTO NACIONAL DO SEGURO SOCIAL", "PREFEITURA MUNICIPAL DE CONTAGEM"
CONPREVI, MGS = "CONPREVI-FUNDO PREVIDENCIÁRIO SERVIDORES  MUNIC. CONTAGEM", "MGS MINAS GERAIS ADMINISTRAÇÃO E SERVIÇOS SA"


def linha(credor, nap, data, valor, liberacao) -> str:
    return f'"{credor}","{nap}","4","Despesa Extraorçamentária","{data}","01500000","{data}","R${valor}","R$0,00","{liberacao}"'


def arquivo(*linhas) -> str:
    return "\n".join([CABECALHO, *linhas]) + "\n"


# Os dois casos de 23/12/2026, com as linhas como o portal publica. Outubro: os 5 pagamentos que entraram duas vezes (R$ 2.860.733,75).
OUTUBRO = [linha(CONPREVI, "33138", "01/10/2026", "1.794.179,21", "05/10/2026"), linha(MGS, "33437", "05/10/2026", "538.629,34", "07/10/2026"),
           linha(MGS, "33447", "05/10/2026", "400.679,00", "07/10/2026"), linha(INSS, "33440", "05/10/2026", "72.967,03", "19/10/2026"),
           linha(INSS, "33448", "05/10/2026", "54.279,17", "19/10/2026")]
# Abril: duas linhas certas do mês e as 5 de dezembro de 2025, sem data de liberação, que somaram R$ 15.385,14 a mais.
ABRIL = [linha(PREFEITURA, "2177", "23/01/2026", "5.094,77", "10/04/2026"), linha(PREFEITURA, "2179", "23/01/2026", "1.222,74", "10/04/2026")]
DE_DEZEMBRO = [linha(INSS, "44382", "11/12/2025", "9.533,66", ""), linha(PREFEITURA, "45312", "15/12/2025", "800,90", ""),
               linha(PREFEITURA, "45314", "15/12/2025", "1.922,16", ""), linha(PREFEITURA, "45322", "15/12/2025", "1.319,21", ""),
               linha(PREFEITURA, "45324", "15/12/2025", "1.809,21", "")]


def ler(pedir, ano, mes, linhas, total=None):
    p, servidor, pausas = portal(csv_do_mes=arquivo(*linhas), total=total)
    return pm.ler_e_gravar(p, pedir, HOJE, meses=[(ano, mes)]), servidor, pausas


def guardado(pedir) -> dict:
    return {l["credor"]: (l["pagamentos"], l["valor_centavos"]) for l in pedir("leitura.pagina", {"conjunto": "pagamentos_a_credor"})["linhas"]}


def test_o_mes_com_linha_de_outro_mes_e_pedido_de_novo_e_nao_e_gravado(pedir):
    """Em 18/12/2026 o arquivo de agosto de 2025 trouxe a parcela da Câmara de agosto de 2026 (NAP 27468), e o banco somou uma a mais."""
    camara = "CAMARA MUNICIPAL DE CONTAGEM"
    certa = [linha(camara, "26079", "05/08/2025", "7.537.850,13", "05/08/2025"), linha(camara, "30001", "20/08/2025", "1,00", "")]
    ler(pedir, 2025, 8, certa)
    antes = guardado(pedir)
    assert antes == {camara: (2, 753785113)}
    for errada in (linha(camara, "27468", "16/08/2026", "8.448.679,37", "19/08/2026"), linha(camara, "30002", "20/09/2025", "2,00", "")):
        r, servidor, pausas = ler(pedir, 2025, 8, [*certa, errada])
        assert not r["completo"] and r["meses"] == [] and r["com_alarme"] == ["2025-08"] and guardado(pedir) == antes
        assert "1 linha(s) que nao sao do mes, entre 3, em 3 tentativa(s), e o mes nao foi gravado" in r["pendentes"][0]
        assert len(servidor.pedidos) == 9 and [x for x in pausas if x > 3] == list(pm.ESPERAS_S)


def test_o_arquivo_que_vem_limpo_na_segunda_leitura_e_gravado_sem_alarme(pedir):
    class Alterna(PortalQueCai):
        def ler_mes(self, ano, mes):
            self.pedidos.append((ano, mes))
            return csv_do(CSV, "06/2026" if len(self.pedidos) == 1 else f"{mes:02d}/{ano}")
    p = Alterna({})
    r = _rodar(p, pedir)
    assert r["completo"] and r["com_alarme"] == [] and len(r["meses"]) == 2 and p.pausas == [pm.ESPERAS_S[0]]


@pytest.mark.parametrize("total", [5, 10])  # o total da tela sem as repetidas, ou com elas
def test_outubro_de_2026_o_pagamento_repetido_conta_uma_vez_so(pedir, total):
    ler(pedir, 2026, 10, OUTUBRO)
    certo = guardado(pedir)
    assert certo == {CONPREVI: (1, 179417921), MGS: (2, 93930834), INSS: (2, 12724620)}
    r, _, _ = ler(pedir, 2026, 10, OUTUBRO + OUTUBRO, total=total)
    assert r["completo"] and r["meses"][0]["repetidas"] == 5 and r["meses"][0]["linhas"] == 5 and guardado(pedir) == certo


def test_o_mesmo_numero_em_outro_ano_ou_de_outro_credor_nao_e_repeticao_e_dois_valores_recusam_o_mes(pedir):
    outras = [linha(INSS, "33440", "05/10/2025", "1,00", "19/10/2026"), linha(MGS, "33440", "05/10/2026", "2,00", "19/10/2026")]
    r, _, _ = ler(pedir, 2026, 10, OUTUBRO + outras)
    assert r["completo"] and r["meses"][0]["repetidas"] == 0 and guardado(pedir)[INSS] == (3, 12724720)
    antes = guardado(pedir)
    r, _, _ = ler(pedir, 2026, 10, [*OUTUBRO, linha(INSS, "33440", "05/10/2026", "9,99", "19/10/2026")])
    assert r["com_alarme"] == ["2026-10"] and "valores diferentes" in r["pendentes"][0] and guardado(pedir) == antes


def test_abril_de_2026_as_linhas_de_dezembro_nao_fecham_com_o_total_do_portal(pedir):
    ler(pedir, 2026, 4, ABRIL)
    certo = guardado(pedir)
    assert certo == {PREFEITURA: (2, 631751)}
    r, _, _ = ler(pedir, 2026, 4, ABRIL + DE_DEZEMBRO, total=2)
    assert r["com_alarme"] == ["2026-04"] and "mostra 2 resultados e o arquivo trouxe 7 linhas" in r["pendentes"][0] and guardado(pedir) == certo


def test_decisao_170_as_5_linhas_de_abril_ficam_de_fora_e_aparecem_no_alarme(pedir, monkeypatch):
    """O total da tela pode vir misturado também. Aí só a regra da Decisão 170 pega as 5 linhas, e o resto do mês é gravado."""
    ler(pedir, 2026, 4, ABRIL)
    certo = guardado(pedir)
    r, _, _ = ler(pedir, 2026, 4, ABRIL + DE_DEZEMBRO)
    assert not r["completo"] and r["com_alarme"] == ["2026-04"] and r["meses"][0]["recusadas"] == 5 and guardado(pedir) == certo
    assert r["pendentes"] == ["2026-04: gravado sem 5 linha(s) sem data de liberacao e com mais de um mes de atraso, NAP 44382 de 11/12/2025, "
                              "45312 de 15/12/2025, 45314 de 15/12/2025, 45322 de 15/12/2025, 45324 de 15/12/2025"]
    r, _, _ = ler(pedir, 2026, 4, [*ABRIL, linha(PREFEITURA, "9001", "31/03/2026", "1,00", "")])
    assert r["completo"] and guardado(pedir)[PREFEITURA] == (3, 631851)  # um mês de atraso continua entrando
    monkeypatch.setattr(pm, "RECUSAR_SEM_LIBERACAO_ANTIGA", False)
    r, _, _ = ler(pedir, 2026, 4, ABRIL + DE_DEZEMBRO)
    assert r["completo"] and guardado(pedir) == {INSS: (1, 953366), PREFEITURA: (6, 1216899)}  # o erro de 23/12/2026


def test_o_total_que_sumiu_da_tela_para_a_leitura_e_o_mes_de_uma_pagina_passa():
    muitas = arquivo(*[linha(PREFEITURA, str(n), "10/04/2026", "1,00", "10/04/2026") for n in range(11)])
    with pytest.raises(pm.PortalRecusou, match="sem o total"):
        pm.conferir_total("<p>ok</p>", muitas)
    pm.conferir_total("<p>ok</p>", arquivo(*ABRIL))
    pm.conferir_total("Mostrando 1 até 10 de 11 resultados", muitas)
    with pytest.raises(pm.MesMisturado, match="1200 resultados"):
        pm.conferir_total("Mostrando 1 até 10 de 1.200 resultados", muitas)


def test_o_mes_misturado_acende_o_alarme_tambem_na_leitura_do_passado(monkeypatch):
    from contato.lambdas import compras_leitor as lambda_leitor
    monkeypatch.setattr(compras_leitor, "pedir_ao_piloto", lambda funcao, api=None: lambda op, argumentos: {"pegou": True, "dono": "x"})
    monkeypatch.setattr(compras_leitor, "com_orgaos_do_banco", lambda cliente, pedir: cliente)
    monkeypatch.setattr(compras_leitor, "rodar", lambda *a, **k: {"completo": False, "com_alarme": ["2026-04"], "pendentes": ["2026-04: misturado"]})
    for evento in ({"op": "pagamentos.ler"}, {"op": "pagamentos.ler", "desde": "2025-01"}):
        with pytest.raises(RuntimeError, match="pela metade.*2026-04"):
            lambda_leitor.handler(evento)
