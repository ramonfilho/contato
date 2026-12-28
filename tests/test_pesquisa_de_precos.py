"""A pesquisa de preços (migração 0058): a carga da base, o que vale e o que não vale, a conta, o que a pessoa muda e o que segura o envio."""
from __future__ import annotations

import base64
import datetime as dt
import re
from pathlib import Path

import pytest

from contato import busca_de_precos as busca
from contato import precos_no_banco
from contato.lambdas import compras_banco
from contato.precos_do_tribunal import Preco
from tests.test_compra_em_andamento import andar, ate, banco, certo, piloto, quem  # noqa: F401

HOJE = dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).date()      # o dia de Brasília, que é o do programa: das 21:00 à meia-noite a máquina do GitHub já está no dia seguinte


def preco(n, valor, dias=30, descricao="CADEIRA DE RODAS DOBRAVEL EM ACO", unidade="UNIDADE", cidade="Betim", cnpj=None):
    return Preco("tribunal", str(n), (HOJE - dt.timedelta(days=dias)).isoformat(), f"PREFEITURA DE {cidade.upper()} {n}", cidade, "MG", cnpj or f"{n:014d}", f"EMPRESA {n}",
                 f"contrato {n}/2026", descricao, unidade, 10.0, valor)


def abrir(quem):
    """Uma compra da secretaria já na etapa dos preços, que é a única em que eles mudam."""
    r = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": "2", "texto": "cadeira de rodas", "unidade": "unidade"}])
    ate(quem["saude"], quem["central"], r["id"], "pesquisa-de-precos")
    return r["id"]


@pytest.fixture(autouse=True)
def conta_todas_as_descricoes(monkeypatch):
    """No ar a contagem lê 1 em 20 descrições. Com dez preços de teste a amostra viria vazia, e aqui a mesma operação lê todas."""
    monkeypatch.setattr(precos_no_banco.contar_palavras, "__defaults__", (100,))


def carregar(con, *precos):
    """Pela porta da função do banco, como a carga faz no ar: os testes a abrem com as permissões de lá (tests/usuario_do_ar.py)."""
    r = compras_banco.executar(con, "base_de_precos.gravar", {"pacote": precos_no_banco.empacotar(precos)})
    compras_banco.executar(con, "base_de_precos.contar_palavras", {})
    return r


def test_a_mesma_carga_duas_vezes_nao_repete(banco):  # noqa: F811
    lote = [preco(1, 500.0), preco(2, 600.0)]
    assert carregar(banco, *lote) == {"recebidas": 2, "gravadas": 2} == carregar(banco, *lote)
    assert banco.execute("SELECT count(*) AS n FROM preco_de_compra_concluida").fetchone()["n"] == 2


def test_a_contagem_das_palavras_se_refaz_sem_apagar_que_o_usuario_do_ar_nao_pode(banco):  # noqa: F811
    """Em 27/12/2026 ela apagava a tabela antes de contar. O ar recusou, e a busca ficou sem o peso das palavras."""
    def vezes():
        return {l["palavra"]: l["vezes"] for l in banco.execute("SELECT palavra, vezes FROM palavra_dos_precos")}
    carregar(banco, preco(1, 500.0, descricao="CADEIRA DE RODAS"), preco(2, 600.0, descricao="CADEIRA DE BANHO"))
    assert vezes() == {"cadeir": 2, "rod": 1, "banh": 1}
    # as duas descrições mudaram: a palavra que sumiu da base volta ao 1, o mesmo peso da que a tabela não tem
    carregar(banco, preco(1, 500.0, descricao="MESA DE BANHO"), preco(2, 600.0, descricao="MESA DE JANTAR"))
    assert vezes() == {"cadeir": 1, "rod": 1, "banh": 1, "mes": 2, "jant": 1}
    # a palavra que a tabela já tem troca de número
    carregar(banco, preco(3, 700.0, descricao="MESA DE BANHO"))
    assert vezes() == {"cadeir": 1, "rod": 1, "banh": 2, "mes": 3, "jant": 1}


def test_o_sistema_acha_os_precos_sozinho_e_da_o_preco_do_meio(banco, quem):  # noqa: F811
    carregar(banco, preco(1, 500.0), preco(2, 600.0), preco(3, 700.0), preco(4, 5000.0), preco(5, 90.0, descricao="ALMOFADA PARA CADEIRA DE RODAS"), preco(6, 610.0, unidade="CAIXA"))
    compra = abrir(quem)
    r = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)
    item = r["itens"][0]
    motivos = {p["id"]: p["motivo"] for p in item["precos"] if not p["usa"]}
    assert {p["id"] for p in item["precos"] if p["usa"]} == {1, 2, 3} and float(item["unitario"]) == 600.0 and float(r["total"]) == 1200.0 and r["faltam"] == 0
    assert "excessivamente elevado" in motivos[4] and "unidade é outra" in motivos[6]
    resumo = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["precos"]
    assert float(resumo["total"]) == 1200.0 and resumo["itens"][0]["precos"] == 3
    assert certo("precos.ler", usuario_id=quem["obras"], processo_id=compra) is None      # outra secretaria não vê


def test_sem_tres_do_ultimo_ano_entra_a_antiga_corrigida_com_a_conta(banco, quem):  # noqa: F811
    carregar(banco, preco(1, 500.0), preco(2, 100.0, dias=800), preco(3, 520.0, dias=800), preco(4, 480.0, dias=900))
    item = certo("precos.ler", usuario_id=quem["saude"], processo_id=abrir(quem))["itens"][0]
    antiga = next(p for p in item["precos"] if p["id"] == 3)
    assert antiga["antigo"] and antiga["usa"] and antiga["vale"] == round(520.0 * antiga["conta"]["indice_ate"] / antiga["conta"]["indice_de"], 2) > 520
    assert item["falta"] is None and "corrigido pelo IPCA" in item["justificativa_do_sistema"]


def test_a_compra_sem_preco_nenhum_nao_segue_nem_por_envio_direto_nem_com_justificativa(banco, quem):  # noqa: F811
    usuario, compra = quem["saude"], abrir(quem)
    assert "ainda não foram pesquisados" in andar(usuario, compra, "pesquisa-de-precos", "enviou", "secretaria")["recusado"]       # ninguém abriu a página dos preços
    item = certo("precos.ler", usuario_id=usuario, processo_id=compra)["itens"][0]
    assert item["falta"] == "sem_preco"
    certo("precos.anotar", usuario_id=usuario, processo_id=compra, item_id=item["item_id"], acao="justificou", texto="Nenhum órgão comprou.")
    assert "Falta 1 item" in andar(usuario, compra, "pesquisa-de-precos", "enviou", "secretaria")["recusado"]


def test_sem_preco_segura_o_envio_ate_a_cotacao_ou_a_justificativa(banco, quem):  # noqa: F811
    carregar(banco, preco(1, 500.0, cnpj="11222333000181"))
    usuario, compra = quem["saude"], abrir(quem)
    item = certo("precos.ler", usuario_id=usuario, processo_id=compra)["itens"][0]
    assert item["falta"] == "justificativa" and item["quem_vendeu"][0]["cnpj"] == "11222333000181"
    from contato import acesso_do_piloto, pesquisa_de_precos
    with acesso_do_piloto.visao_do_usuario(banco, usuario) as v:
        assert "Falta 1 item" in pesquisa_de_precos.o_que_impede(v, compra, "enviou")
    base = dict(usuario_id=usuario, processo_id=compra, item_id=item["item_id"])
    pdf = {"nome": "resposta.pdf", "base64": base64.b64encode(b"%PDF-1.4 teste").decode()}
    r = certo("precos.anotar", **base, acao="cotou", empresa="Casa do Hospital", valor="540.00", dia=HOJE.isoformat(), anexo=pdf)
    cotacao = r["itens"][0]["cotacoes"][0]
    assert cotacao["anexo"] == "resposta.pdf" and float(r["itens"][0]["unitario"]) == 520.0
    assert certo("precos.anexo", usuario_id=usuario, processo_id=compra, acao_id=cotacao["id"])["base64"] == pdf["base64"]
    assert certo("precos.anexo", usuario_id=quem["obras"], processo_id=compra, acao_id=cotacao["id"]) is None
    assert "PDF" in certo("precos.anotar", **base, acao="cotou", empresa="Casa", valor="1", dia=HOJE.isoformat(), anexo={"nome": "a.exe", "base64": "TVo="})["recusado"]
    velha = certo("precos.anotar", **base, acao="cotou", empresa="Outra", valor="1", dia=(HOJE - dt.timedelta(days=200)).isoformat())["itens"][0]["cotacoes"][1]
    assert velha["usa"] is False and "seis meses" in velha["motivo"] and "Peça" not in velha["motivo"]      # o motivo vai para o processo
    assert "Peça o preço de novo" in certo("precos.ler", usuario_id=usuario, processo_id=compra)["itens"][0]["o_que_fazer"]
    r = certo("precos.anotar", **base, acao="justificou", texto="Só há dois fornecedores.")
    assert r["faltam"] == 0


def test_tirar_um_preco_pede_o_motivo_e_refaz_a_conta(banco, quem):  # noqa: F811
    carregar(banco, preco(1, 500.0), preco(2, 600.0), preco(3, 700.0), preco(4, 800.0))
    compra = abrir(quem)
    item = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]
    base = dict(usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], preco_id=4)
    assert "por que" in certo("precos.anotar", **base, acao="tirou")["recusado"]
    r = certo("precos.anotar", **base, acao="tirou", texto="O produto é diferente.")
    assert float(item["unitario"]) == 650.0 and float(r["itens"][0]["unitario"]) == 600.0
    assert float(certo("precos.anotar", **base, acao="pos")["itens"][0]["unitario"]) == 650.0


@pytest.mark.parametrize("escrita,nome", [("UND", "unidade"), ("PÇ", "unidade"), ("SERVIÇO", "unidade"), ("Kg", "quilo"), ("M²", "metro quadrado"), ("PARCELA", "parcela"), ("", None)])
def test_a_unidade_escrita_de_varios_jeitos(escrita, nome):
    assert busca.unidade(escrita) == nome


def test_preco_enviado_ou_fechado_nao_muda_nem_por_envio_direto(banco, quem):  # noqa: F811
    carregar(banco, preco(1, 500.0), preco(2, 600.0), preco(3, 700.0), preco(4, 800.0))
    compra, etapa = abrir(quem), "pesquisa-de-precos"
    item = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]
    base = dict(processo_id=compra, item_id=item["item_id"], preco_id=4)
    assert "não mudam agora" in certo("precos.anotar", usuario_id=quem["central"], **base, acao="tirou", texto="x")["recusado"]      # a vez é da secretaria
    assert andar(quem["saude"], compra, etapa, "enviou", "secretaria")["feito"] is True
    for usuario in (quem["saude"], quem["central"]):
        assert "não mudam agora" in certo("precos.anotar", usuario_id=usuario, **base, acao="tirou", texto="Outro produto.")["recusado"]
    assert andar(quem["central"], compra, etapa, "devolveu", "compras", motivo="Tire o mais caro.")["feito"] is True
    assert float(certo("precos.anotar", usuario_id=quem["saude"], **base, acao="tirou", texto="Outro produto.")["total"]) == 1200.0
    assert andar(quem["saude"], compra, etapa, "enviou", "secretaria")["feito"] is True and andar(quem["central"], compra, etapa, "aprovou", "compras")["feito"] is True
    assert "não mudam agora" in certo("precos.anotar", usuario_id=quem["saude"], **base, acao="pos")["recusado"]
    assert float(certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["precos"]["total"]) == 1200.0
    # a compra que passou desta etapa sem pesquisa continua sem ela: abrir a página não muda o valor de compra fechada
    banco.execute("DELETE FROM precos_achados_do_item")
    assert certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]["falta"] == "sem_pesquisa"
    assert banco.execute("SELECT count(*) AS n FROM precos_achados_do_item").fetchone()["n"] == 0


def test_antes_da_etapa_dos_precos_ninguem_anota(banco, quem):  # noqa: F811
    carregar(banco, preco(1, 500.0))
    compra = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": "1", "texto": "cadeira de rodas", "unidade": "unidade"}])["id"]
    item = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]
    assert item["valem"] == 1 and "não mudam agora" in certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], acao="justificou", texto="x")["recusado"]


def test_a_procura_le_os_meses_mais_novos_e_so_volta_quando_nao_bastam(banco, monkeypatch):  # noqa: F811
    carregar(banco, *(preco(n, 100.0 + n, dias=20) for n in range(1, 6)), *(preco(n, 100.0 + n, dias=300) for n in range(6, 11)))
    um_ano = HOJE - dt.timedelta(days=365)
    monkeypatch.setattr(busca, "POR_PROCURA", 5)
    assert {l["id"] for l in busca._procura(banco, ["cadeir", "rod"], um_ano, HOJE)} == {1, 2, 3, 4, 5}
    monkeypatch.setattr(busca, "POR_PROCURA", 8)
    assert len(busca._procura(banco, ["cadeir", "rod"], um_ano, HOJE)) == 8
    janelas = busca._janelas(um_ano, HOJE)
    assert janelas[0][1] == HOJE.year * 12 + HOJE.month and janelas[-1][0] == um_ano.year * 12 + um_ano.month
    assert all(a[0] == b[1] + 1 for a, b in zip(janelas, janelas[1:], strict=False))


def test_a_palavra_que_nenhuma_compra_tem_nao_zera_a_procura(banco):  # noqa: F811
    """"Kit vegano" e a palavra com erro de digitação voltavam com zero compras, porque a palavra mais rara era a última a sair. O nome do produto nunca sai."""
    carregar(banco, *(preco(n, 100.0 + n, dias=20) for n in range(1, 4)))
    assert {l["id"] for l in busca.para_conferir(banco, "cadeira obesso de rodas", HOJE)} == {1, 2, 3}
    assert busca.para_conferir(banco, "geladeira obesso de rodas", HOJE) == []


def test_o_indice_da_base_e_o_que_a_procura_usa(banco):  # noqa: F811
    """A procura só é rápida quando a conta dela é igual à do índice da migração 0058. Uma letra diferente e o banco lê a tabela inteira."""
    banco.execute("SET enable_seqscan = off")
    plano = str(banco.execute(f"EXPLAIN SELECT id FROM {busca.TABELA} WHERE ({busca.INDICE}) @@ \'\'\'cadeir\'\'\'::tsquery".replace("\\'", "'")).fetchall())
    banco.execute("RESET enable_seqscan")
    assert "idx_preco_pelas_palavras" in plano


def test_o_numero_do_lote_nao_vira_o_nome_do_produto_e_a_palavra_colada_se_separa(banco):  # noqa: F811
    assert busca.palavras(banco, "2 1 CONDICIONADOR DE AR 12000 BTUS")[0][0] == "condicion"
    assert "10" in [p for p, _ in busca.palavras(banco, "CAIXA ORGANIZADORA DE10 LITROS")]


def test_nenhum_teste_de_preco_usa_o_dia_da_maquina():
    """Das 21:00 à meia-noite a máquina do GitHub já está no dia seguinte, o programa recusa a cotação com a data de amanhã, e a suíte cai toda noite. O dia é o de Brasília, o HOJE deste arquivo."""
    usam = [a.name for a in Path(__file__).parent.glob("test_*.py") if "prec" in (texto := a.read_text(encoding="utf-8")) and re.search(r"\bdate\.today\(\)[^\n]*(?:isoformat|strftime|timedelta)|= dt\.date\.today\(\)", texto)]
    assert usam == []
