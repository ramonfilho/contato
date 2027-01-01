"""As empresas consultadas de cada item (contato/empresas_consultadas.py): quem respondeu, quem não respondeu, o que não se grava, e quem não vê."""
from __future__ import annotations

import base64
import datetime as dt

import psycopg
import pytest

from contato import acesso_do_piloto, db, pesquisa_de_precos, tabela_dos_precos
from contato.compras_leitor import hoje_em_brasilia
from tests import test_compra_em_andamento as caminho
from tests.test_compra_em_andamento import andar, ate, banco, certo, chamar, piloto, quem  # noqa: F401
from tests.test_pesquisa_de_precos import abrir, carregar, preco

HOJE = hoje_em_brasilia().isoformat()


@pytest.fixture
def compra(quem):  # noqa: F811
    r = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": "2", "texto": "cadeira de rodas", "unidade": "unidade"}])
    ate(quem["saude"], quem["central"], r["id"], "pesquisa-de-precos")
    return r["id"]


def o_item(quem, compra):  # noqa: F811
    return certo("consultadas.pesquisa", usuario_id=quem["saude"], processo_id=compra)["itens"][0]


def anota(quem, compra, acao="consultou", de="saude", **campos):  # noqa: F811
    return certo("consultadas.anotar", usuario_id=quem[de], processo_id=compra, item_id=o_item(quem, compra)["item_id"], acao=acao, **campos)


def test_a_empresa_consultada_aparece_sem_resposta_ate_a_resposta_chegar(quem, compra):  # noqa: F811
    assert anota(quem, compra, empresa="Ortopedia Betim Ltda.", cnpj="11.222.333/0001-81", dia=HOJE) == {"feito": True}
    assert anota(quem, compra, empresa="ORTOPEDIA BETIM LTDA", dia=HOJE) == {"feito": False}      # a mesma empresa, uma vez só
    item = o_item(quem, compra)
    uma = item["consultadas"][0]
    assert len(item["consultadas"]) == 1 and uma["cnpj"] == "11222333000181" and uma["pedido_em"] == HOJE and uma["respondeu_em"] is None
    certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], acao="cotou", empresa="Ortopedia Betim LTDA", valor="500", dia=HOJE)
    certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], acao="cotou", empresa="Outra que respondeu", valor="510", dia=HOJE)
    item = o_item(quem, compra)
    assert [(e["empresa"], e["pedido_em"], e["respondeu_em"]) for e in item["consultadas"]] == [("Ortopedia Betim Ltda.", HOJE, HOJE), ("Outra que respondeu", None, HOJE)]
    certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], acao="desfez_a_cotacao", preco_id=item["cotacoes"][0]["id"])
    assert o_item(quem, compra)["consultadas"][0]["respondeu_em"] is None                          # desfeita a resposta, ela volta a não ter respondido
    assert anota(quem, compra, acao="desfez", consulta_id=uma["id"]) == {"feito": True}
    assert anota(quem, compra, acao="desfez", consulta_id=uma["id"]) == {"feito": False}
    assert [e["empresa"] for e in o_item(quem, compra)["consultadas"]] == ["Outra que respondeu"]


@pytest.mark.parametrize("campos, frase", [
    ({"empresa": " ", "dia": HOJE}, "Escreva o nome da empresa."), ({"empresa": "Empresa A", "dia": "ontem"}, "Escreva o dia"), ({"empresa": "Empresa A", "cnpj": "123", "dia": HOJE}, "14 números"),
    ({"empresa": "Empresa A", "dia": (hoje_em_brasilia() + dt.timedelta(days=3)).isoformat()}, "depois de hoje")])
def test_o_que_falta_volta_como_frase_e_nao_grava(quem, compra, campos, frase):  # noqa: F811
    assert frase in anota(quem, compra, **campos)["recusado"] and o_item(quem, compra)["consultadas"] == []


def test_so_muda_na_vez_de_quem_pesquisa_e_a_outra_secretaria_nao_alcanca(quem, compra, banco):  # noqa: F811
    assert "não mudam agora" in anota(quem, compra, de="central", empresa="Empresa A", dia=HOJE)["recusado"]
    assert "fora do alcance" in anota(quem, compra, de="obras", empresa="Empresa A", dia=HOJE)["recusado"]
    anota(quem, compra, empresa="Empresa A", dia=HOJE)
    item = o_item(quem, compra)["item_id"]
    for n in range(3):
        certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item, acao="cotou", empresa=f"Empresa {n}", valor="500", dia=HOJE)
    assert andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")["feito"] is True
    assert "não mudam agora" in anota(quem, compra, empresa="Empresa B", dia=HOJE)["recusado"]
    with banco.transacao() if hasattr(banco, "transacao") else banco as b:
        assert b.execute("SELECT count(*) AS n FROM consulta_a_empresa WHERE processo_id = %s", (compra,)).fetchone()["n"] == 1


def test_a_consulta_que_chega_no_instante_do_envio_nao_entra_depois_dele(quem, compra, banco, monkeypatch):  # noqa: F811
    """A vez é conferida com a trava já segura. O cadastro é lido antes dela, e aqui o envio entra bem nesse meio."""
    item, de_verdade = o_item(quem, compra)["item_id"], pesquisa_de_precos._andamento().do_cadastro
    for n in range(3):
        certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item, acao="cotou", empresa=f"Empresa {n}", valor="500", dia=HOJE)

    def envia_no_meio(con, usuario_id, processo_id):
        cadastro = de_verdade(con, usuario_id, processo_id)
        monkeypatch.setattr(pesquisa_de_precos._andamento(), "do_cadastro", de_verdade)
        assert andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")["feito"] is True
        return cadastro
    monkeypatch.setattr(pesquisa_de_precos._andamento(), "do_cadastro", envia_no_meio)
    assert "não mudam agora" in certo("consultadas.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item, acao="consultou", empresa="Empresa B", dia=HOJE)["recusado"]


def test_a_regra_de_acesso_do_banco_guarda_a_consulta_da_outra_secretaria_para_ler_e_para_gravar(quem, compra, banco):  # noqa: F811
    """Direto na tabela, sem o programa na frente: a outra secretaria não lê a linha, não grava nesta compra, e ninguém grava em nome de outra pessoa nem com o item de outra compra."""
    anota(quem, compra, empresa="Empresa A", dia=HOJE)
    item = o_item(quem, compra)["item_id"]
    outra = certo("pedido.abrir", usuario_id=quem["obras"], secretaria="obras", itens=[{"tipo": None, "codigo": None, "quantidade": "1", "texto": "cimento", "unidade": "saco"}])["id"]
    caminho.ate(quem["obras"], quem["central"], outra, "pesquisa-de-precos")       # antes desta etapa quem recusa é a trava da vez
    linhas = {}
    for nome in ("saude", "obras"):
        with acesso_do_piloto.visao_do_usuario(banco, quem[nome]) as v:
            linhas[nome] = v.execute("SELECT count(*) AS n FROM consulta_a_empresa").fetchone()["n"]
    assert linhas == {"saude": 1, "obras": 0}

    def grava(de, processo, em_nome_de):
        with acesso_do_piloto.acao_do_usuario(banco, quem[de]) as a:
            a.execute("INSERT INTO consulta_a_empresa (processo_id, item_id, acao, empresa, dia, usuario_id, feita_em) VALUES (%s, %s, 'consultou', 'Empresa B', %s, %s, %s)",
                      (processo, item, HOJE, quem[em_nome_de], db.agora_iso()))
    for tentativa in (("obras", compra, "obras"), ("saude", compra, "obras"), ("obras", outra, "obras")):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            grava(*tentativa)
    grava("saude", compra, "saude")
    assert [e["empresa"] for e in o_item(quem, compra)["consultadas"]] == ["Empresa A", "Empresa B"]


def test_o_cnpj_com_letra_entra_e_o_que_falta_algarismo_volta(quem, compra):  # noqa: F811
    assert anota(quem, compra, empresa="Empresa Nova", cnpj="CNPJ: 12.abc.345/01de-35", dia=HOJE) == {"feito": True}
    assert o_item(quem, compra)["consultadas"][0]["cnpj"] == "12ABC34501DE35"
    assert anota(quem, compra, empresa="O mesmo CNPJ, com outro nome", cnpj="12ABC34501DE35", dia=HOJE) == {"feito": False}
    for errado in ("12.345.678/0001", "12.ABC.345/01DE-3A"):
        assert "CNPJ" in anota(quem, compra, empresa="Empresa Torta", cnpj=errado, dia=HOJE)["recusado"]


@pytest.mark.parametrize("escrito", ["Papelaria Silva", "PAPELARIA SILVA LTDA. - ME", "papelaría  silva s/a", "Papelaria Silva EIRELI"])
def test_a_empresa_com_o_nome_escrito_de_outro_jeito_aparece_como_quem_respondeu(quem, compra, escrito):  # noqa: F811
    anota(quem, compra, empresa="PAPELARIA SILVA LTDA", dia=HOJE)
    anota(quem, compra, empresa="Papelaria Silva Souza", dia=HOJE)
    certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=o_item(quem, compra)["item_id"], acao="cotou", empresa=escrito, valor="500", dia=HOJE)
    assert [(e["empresa"], e["respondeu_em"]) for e in o_item(quem, compra)["consultadas"]] == [("PAPELARIA SILVA LTDA", HOJE), ("Papelaria Silva Souza", None)]


# ---------------------------------------------------------------------------------------------------------
# Duas empresas de nome parecido (28/12/2026). Com o CNPJ das duas, é ele que diz se são a mesma. Os CNPJs são inventados.
A, FILIAL_DE_A, B = "11222333000181", "11222333000262", "44555666000181"


def respondeu(quem, compra, nome, valor="500", dias=0, **mais):  # noqa: F811
    item, dia = o_item(quem, compra)["item_id"], hoje_em_brasilia() - dt.timedelta(days=dias)
    return certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item, acao="cotou", empresa=nome, valor=valor, dia=dia.isoformat(), **mais)


def test_duas_empresas_de_cnpj_diferente_com_o_nome_parecido_contam_as_duas(banco, quem):  # noqa: F811
    carregar(banco, preco(1, 500.0, cnpj=A)._replace(empresa="SILVA ME"), preco(2, 510.0, cnpj=B)._replace(empresa="SILVA LTDA"))
    compra = abrir(quem)
    for nome, cnpj in (("SILVA ME", A), ("SILVA LTDA", B)):
        assert anota(quem, compra, empresa=nome, cnpj=cnpj, dia=HOJE) == {"feito": True}
    respondeu(quem, compra, "SILVA LTDA", "1000", 2)
    assert [(e["cnpj"], bool(e["respondeu_em"])) for e in o_item(quem, compra)["consultadas"]] == [(A, False), (B, True)]      # a SILVA ME continua na relação de quem não respondeu
    respondeu(quem, compra, "SILVA ME", "900", 5)
    item = o_item(quem, compra)
    assert item["valem"] == 4 and all(c["usa"] for c in item["cotacoes"]) and float(item["unitario"]) == 705.0 and item["falta"] is None
    assert {c["cnpj"] for c in item["cotacoes"]} == {A, B}
    respondeu(quem, compra, "SILVA ME", "800")      # a que respondeu de novo continua contando uma vez, com a mais nova
    assert sorted(float(c["preco"]) for c in o_item(quem, compra)["cotacoes"] if c["usa"]) == [800.0, 1000.0]


def test_a_tabela_do_processo_so_diz_que_ja_vendeu_de_quem_vendeu():
    item = {"quem_vendeu": [{"empresa": "SILVA ME", "cnpj": A}]}
    diz = [tabela_dos_precos._escolha(item, {"empresa": nome, "cnpj": cnpj}).startswith("Já vendeu") for nome, cnpj in (("SILVA LTDA", B), ("Silva", None), ("OUTRO NOME", FILIAL_DE_A))]
    assert diz == [False, True, True]


def test_o_cnpj_escrito_na_resposta_separa_as_empresas_e_e_opcional(quem, compra):  # noqa: F811
    for nome, mais in (("Silva ME", {"cnpj": "11.222.333/0001-81"}), ("Silva Ltda", {"cnpj": B}), ("João da Silva", {}), ("Pedro Souza", {"cnpj": " "})):
        assert "recusado" not in respondeu(quem, compra, nome, **mais)
    item = o_item(quem, compra)
    assert [(c["empresa"], c["cnpj"], c["usa"]) for c in item["cotacoes"]] == [("Silva ME", A, True), ("Silva Ltda", B, True), ("João da Silva", None, True), ("Pedro Souza", None, True)]
    assert [(e["empresa"], e["cnpj"]) for e in item["consultadas"]] == [("Silva ME", A), ("Silva Ltda", B), ("João da Silva", None), ("Pedro Souza", None)]


@pytest.mark.parametrize("cnpj", ["11.222.333/0001-82", "00000000000000", "123", "1122233300018", "12.ABC.345/01DE-36"])
def test_o_cnpj_que_nao_fecha_volta_como_frase_e_nao_grava(quem, compra, cnpj):  # noqa: F811
    assert "Confira o CNPJ" in respondeu(quem, compra, "Silva ME", cnpj=cnpj)["recusado"]
    assert o_item(quem, compra)["cotacoes"] == []


def test_o_cnpj_com_letra_fecha_a_conta_dos_dois_ultimos_numeros(quem, compra):  # noqa: F811
    respondeu(quem, compra, "Silva ME", cnpj="12.abc.345/01de-35")
    assert o_item(quem, compra)["cotacoes"][0]["cnpj"] == "12ABC34501DE35"


def test_a_mesma_resposta_mandada_de_novo_com_o_cnpj_guarda_o_cnpj(quem, compra):  # noqa: F811
    anexo = {"nome": "proposta.pdf", "base64": base64.b64encode(b"%PDF-1.4 proposta").decode()}
    for mais in ({}, {}, {"cnpj": A}, {"cnpj": A}):
        respondeu(quem, compra, "Silva ME", anexo=anexo, **mais)
    assert [(c["cnpj"], c["usa"]) for c in o_item(quem, compra)["cotacoes"]] == [(None, False), (A, True)]


def test_a_resposta_sem_cnpj_escrito_leva_o_da_lista_so_quando_ele_e_um(quem, compra):  # noqa: F811
    def cnpjs():
        return [c["cnpj"] for c in o_item(quem, compra)["cotacoes"]]
    anota(quem, compra, empresa="Casa A", cnpj=A, dia=HOJE)
    respondeu(quem, compra, "Casa A")
    assert cnpjs() == [A]
    anota(quem, compra, acao="desfez", consulta_id=o_item(quem, compra)["consultadas"][0]["id"])       # tirada da lista, o CNPJ sai com ela
    assert cnpjs() == [None]
    for cnpj in (A, B):
        anota(quem, compra, empresa="Casa A", cnpj=cnpj, dia=HOJE)
    assert cnpjs() == [None]                         # duas com o mesmo nome: ninguém sabe de qual é


def test_o_banco_guarda_o_cnpj_da_resposta_e_recusa_o_que_foge_do_formato(quem, compra, banco):  # noqa: F811
    """Direto na tabela, com o usuário compras_acesso e sem o programa na frente."""
    item = o_item(quem, compra)["item_id"]

    def grava(cnpj):
        with acesso_do_piloto.acao_do_usuario(banco, quem["saude"]) as a:
            assert a.execute("SELECT current_user AS u").fetchone()["u"] == "compras_acesso"
            a.execute("INSERT INTO acao_na_pesquisa_de_precos (processo_id, item_id, acao, empresa, valor, dia, cnpj, usuario_id, feita_em) VALUES (%s, %s, 'cotou', 'Empresa B', 500, %s, %s, %s, %s)",
                      (compra, item, HOJE, cnpj, quem["saude"], db.agora_iso()))
    for errado in ("11.222.333/0001-81", "123", "1122233300018A"):
        with pytest.raises(psycopg.errors.CheckViolation):
            grava(errado)
    grava(A)
    grava(None)
    assert [c["cnpj"] for c in o_item(quem, compra)["cotacoes"]] == [A, None]


@pytest.mark.parametrize("cnpj", ["11.222.333/0001-82", "00000000000000", "12.ABC.345/01DE-36"])
def test_o_cnpj_que_nao_fecha_nao_entra_na_lista_das_consultadas(quem, compra, cnpj):  # noqa: F811
    """A lista conferia só o formato, e um número trocado virava outra empresa na conta. Vale a mesma conferência da resposta."""
    assert "Confira o CNPJ: os números dele não fecham" in anota(quem, compra, empresa="Silva ME", cnpj=cnpj, dia=HOJE)["recusado"]
    assert o_item(quem, compra)["consultadas"] == []
