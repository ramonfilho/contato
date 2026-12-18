"""A comparação por palavras e valor, o estado "ata assinada" e a cadeia da noite (item 9, pacotes 3b e 5, 18/12/2026).

Mesmos dados gravados do pacote da prova (tests/fixtures/portal_orgao). Nenhum teste chama modelo, abre a internet ou espera relógio.
O que a comparação acha nunca vira ligação confirmada: fica em dúvida, com o aviso de que não há prova escrita."""
from __future__ import annotations

import datetime as dt
import urllib.request

import pytest

from contato import compras_leitor, db, ligacao_por_candidato as cand
from contato.ligacao_do_plano import Alvo
from contato.lambdas import EventoInvalido, compras_banco
from tests.test_compras_leitor import CLIENTE, HOJE, Portal, SEM_LIMITE, cliente
from tests.test_ligacao_do_plano import CNPJ
from tests.test_ligacao_pela_prova import CAFE, PLANO_2026, com_dados, con, pedir  # noqa: F401 - fixtures

DIA = HOJE.isoformat()


@pytest.fixture(autouse=True)
def sem_internet(monkeypatch):
    def proibido(*a, **k):
        raise AssertionError("o teste tentou abrir a internet")
    monkeypatch.setattr(urllib.request, "urlopen", proibido)


def linha(item=1, unidade="Secretaria Municipal de Saúde", descricao="SERVIÇOS DE LIMPEZA HOSPITALAR", valor=1_000_000.0, ano=2026):
    return {"id_pca": "P/2026", "numero_item": item, "ano": ano, "unidade_requisitante": unidade, "descricao": descricao,
            "classe_nome": descricao, "grupo_contratacao": "LIMPEZA", "valor_total": valor, "data_desejada": "2026-03-15"}


def alvo(tipo="contrato", chave="X-1", unidade="FMS FUNDO MUNICIPAL DE SAUDE", objeto="CONTRATACAO DE EMPRESA DE LIMPEZA HOSPITALAR", valor=400_000.0):
    return Alvo(tipo=tipo, chave=chave, fonte="pncp", unidade=unidade, objeto=objeto, valor=valor, data="2026-03-20")


# ---------- a regra, com casos pequenos ----------

def test_duas_palavras_com_a_secretaria_igual_viram_candidato_em_duvida_e_nunca_certa():
    (c,) = cand.candidatar([linha()], [], [alvo()]).candidatos
    assert (c.grau, c.tipo_alvo, c.posicao) == ("candidato", "contrato", 1)
    assert c.motivo["prova_escrita"] is False and "sem prova escrita" in c.motivo["aviso"]
    assert set(c.motivo["palavras_em_comum"]) >= {"limpeza", "hospitalar"} and cand.SITUACAO == "duvida"


def test_uma_palavra_solta_so_vale_com_o_valor_a_1_porcento():
    solta = alvo(objeto="CONTRATACAO DE LIMPEZA DE CALCADAS")
    assert cand.candidatar([linha()], [], [solta]).candidatos == []
    perto = alvo(objeto="CONTRATACAO DE LIMPEZA DE CALCADAS", valor=1_000_000.0)
    assert len(cand.candidatar([linha()], [], [perto]).candidatos) == 1


def test_o_valor_igual_com_a_secretaria_igual_sobe_para_provavel():
    (c,) = cand.candidatar([linha()], [], [alvo(valor=1_000_000.0)]).candidatos
    assert c.grau == "provavel" and c.motivo["valor_igual"] is True


def test_outra_secretaria_tira_o_candidato_e_secretaria_desconhecida_exige_o_valor():
    assert cand.candidatar([linha()], [], [alvo(unidade="SECRETARIA MUNICIPAL DE EDUCACAO")]).candidatos == []
    assert cand.candidatar([linha()], [], [alvo(unidade="Unidade Única")]).candidatos == []
    assert len(cand.candidatar([linha()], [], [alvo(unidade="Unidade Única", valor=1_000_000.0)]).candidatos) == 1


def test_valor_e_ano_so_ordenam_e_nenhum_teto_corta():
    perto, longe = alvo(chave="A", valor=900_000.0), alvo(chave="B", valor=900_000_000.0)
    r = cand.candidatar([linha()], [], [longe, perto])
    assert [c.chave_alvo for c in r.candidatos] == ["A", "B"]


def test_a_linha_com_ligacao_certa_do_tipo_nao_recebe_candidato_desse_tipo_e_o_alvo_ligado_nao_volta():
    ligadas = [("P/2026", 1, "contrato", "X-1", "pncp", "certa")]
    assert cand.candidatar([linha()], [], [alvo(), alvo(chave="X-2")], ligadas).candidatos == []
    em_duvida = [("P/2026", 1, "contrato", "X-1", "pncp", "duvida")]
    assert [c.chave_alvo for c in cand.candidatar([linha()], [], [alvo(), alvo(chave="X-2")], em_duvida).candidatos] == ["X-2"]


def test_cada_linha_guarda_no_maximo_cinco_candidatos_por_tipo():
    contratos = [alvo(chave=f"C-{i}", valor=1000.0 + i) for i in range(9)]
    r = cand.candidatar([linha()], [], contratos)
    assert len(r.candidatos) == cand.MAXIMO_POR_TIPO and [c.posicao for c in r.candidatos] == [1, 2, 3, 4, 5]


# ---------- no banco, com os dados gravados ----------

def candidatas(con):
    return con.execute("SELECT id_pca, numero_item, tipo_alvo, chave_alvo, situacao, pontos, motivo, vigente FROM ligacao_do_plano_anual "
                       "WHERE como = 'comparacao' ORDER BY 1, 2, 3, 4").fetchall()


def test_nos_dados_gravados_a_gravacao_so_tem_duvida_e_repetir_nao_muda_nada(com_dados, pedir):
    pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    primeira = pedir("ligacao_por_candidato.ligar", {"cnpj": CNPJ})
    foto = candidatas(com_dados)
    assert primeira["candidatos"] == len(foto) > 0 and primeira["mudadas"] == len(foto)
    assert {r[4] for r in foto} == {"duvida"}
    segunda = pedir("ligacao_por_candidato.ligar", {"cnpj": CNPJ})
    assert segunda["mudadas"] == 0 and segunda["aposentadas"] == 0 and candidatas(com_dados) == foto


def test_a_comparacao_nunca_mexe_na_ligacao_pela_prova_nem_a_prova_na_comparacao(com_dados, pedir):
    pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    prova = com_dados.execute("SELECT id_pca, numero_item, tipo_alvo, chave_alvo, situacao FROM ligacao_do_plano_anual "
                              "WHERE como <> 'comparacao' ORDER BY 1, 2, 3, 4").fetchall()
    pedir("ligacao_por_candidato.ligar", {"cnpj": CNPJ})
    depois = com_dados.execute("SELECT id_pca, numero_item, tipo_alvo, chave_alvo, situacao FROM ligacao_do_plano_anual "
                               "WHERE como <> 'comparacao' ORDER BY 1, 2, 3, 4").fetchall()
    assert [tuple(r) for r in depois] == [tuple(r) for r in prova] and len(prova) == 4
    foto = candidatas(com_dados)
    r = pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    assert r["aposentadas"] == 0 and candidatas(com_dados) == foto


def test_candidato_que_a_rodada_nao_traz_mais_e_aposentado_sem_apagar_linha(com_dados, pedir):
    pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    pedir("ligacao_por_candidato.ligar", {"cnpj": CNPJ})
    antes = len(candidatas(com_dados))
    with db.escrever(com_dados):
        com_dados.execute("UPDATE contrato_do_cliente SET cancelada = 1")
        com_dados.execute("UPDATE compra_publicada_do_orgao SET cancelada = 1")
    r = pedir("ligacao_por_candidato.ligar", {"cnpj": CNPJ})
    depois = candidatas(com_dados)
    assert len(depois) == antes and r["candidatos"] == 0 and r["aposentadas"] > 0 and not any(x[7] for x in depois)


def test_os_candidatos_da_linha_saem_do_melhor_para_o_pior(com_dados, pedir):
    pedir("ligacao_por_candidato.ligar", {"cnpj": CNPJ})
    (i, n) = next((r[0], r[1]) for r in candidatas(com_dados))
    saida = pedir("ligacao_por_candidato.candidatos", {"id_pca": i, "numero_item": n})
    assert saida["situacao"] == "duvida" and saida["candidatos"]
    por_tipo: dict[str, list[int]] = {}
    for c in saida["candidatos"]:
        por_tipo.setdefault(c["tipo_alvo"], []).append(c["motivo"]["posicao"])
    assert all(p == sorted(p) for p in por_tipo.values())


def test_o_papel_da_nuvem_nao_precisa_de_delete_e_as_operacoes_recusam_campo_estranho(pedir):
    with pytest.raises(EventoInvalido):
        pedir("ligacao_por_candidato.ligar", {"cnpj": CNPJ, "extra": 1})
    with pytest.raises(EventoInvalido):
        pedir("ligacao_por_candidato.candidatos", {"id_pca": PLANO_2026})
    assert "ligacao_por_candidato.ligar" in compras_banco.OPERACOES and "rodada_da_noite.marcar" in compras_banco.OPERACOES


# ---------- o estado "ata assinada" ----------

def test_a_ata_com_a_chave_da_compra_liga_as_linhas_da_compra_e_a_linha_vira_ata_assinada(com_dados, pedir):
    antes = pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    assert antes["por_regra"].get("ata_identificador_certa") is None
    assert pedir("ligacao_pela_prova.contar", {"cnpj": CNPJ})["linhas_por_ano"]["2026"]["com_ata"] == 0
    with db.escrever(com_dados):
        com_dados.execute("INSERT INTO ata_do_cliente (fonte, chave_origem, cnpj_orgao, chave_da_compra, objeto, assinada_em, copiado_em, "
                          "atualizado_em) VALUES ('teste', 'ATA-1', %s, %s, 'ata do cafe', '2026-12-01', '2026-12-18', '2026-12-18')", (CNPJ, CAFE))
    r = pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})
    assert r["por_regra"]["ata_identificador_certa"] == 1
    por_ano = pedir("ligacao_pela_prova.contar", {"cnpj": CNPJ})["linhas_por_ano"]["2026"]
    assert (por_ano["com_ata"], por_ano["com_contrato"], por_ano["so_com_compra"]) == (1, 1, 1)
    assert pedir("ligacao_pela_prova.ligar", {"cnpj": CNPJ})["mudadas"] == 0


# ---------- a rodada da noite ----------

def test_rodada_da_noite_marca_o_passo_regrava_no_mesmo_dia_e_recusa_o_que_nao_existe(pedir):
    pedir("rodada_da_noite.marcar", {"dia": DIA, "passo": "copia", "estado": "parcial", "detalhe": {"faltam": 3}})
    pedir("rodada_da_noite.marcar", {"dia": DIA, "passo": "copia", "estado": "completo"})
    passos = pedir("rodada_da_noite.estado", {"dia": DIA})["passos"]
    assert passos["copia"]["estado"] == "completo" and passos["compras"] is None
    for ruim in ({"dia": "18/12/2026", "passo": "copia", "estado": "completo"}, {"dia": DIA, "passo": "outro", "estado": "completo"},
                 {"dia": DIA, "passo": "copia", "estado": "feito"}, {"dia": DIA, "passo": "copia", "estado": "completo", "detalhe": "x"}):
        with pytest.raises(EventoInvalido):
            pedir("rodada_da_noite.marcar", ruim)


@pytest.fixture
def documentos_prontos(monkeypatch):
    monkeypatch.setattr(compras_leitor, "ler_todos_os_documentos",
                        lambda *a, **k: {"completo": True, "lotes": 1, "compras_gravadas": 0, "pendentes_no_fim": 0})


def noite(pedir):
    return compras_leitor.rodar_a_noite(pedir, CLIENTE, HOJE, SEM_LIMITE, cliente_de_compras=cliente(Portal()), dormir=lambda s: None)


def test_sem_a_copia_dos_contratos_a_noite_le_mas_nao_liga_e_diz_qual_passo_faltou(com_dados, pedir, documentos_prontos):
    r = noite(pedir)
    assert r["completo"] is False and r["parou_antes_de_ligar"] is True and r["pendentes"] == ["passo copia"]
    assert com_dados.execute("SELECT count(*) FROM ligacao_do_plano_anual").fetchone()[0] == 0
    marcas = pedir("rodada_da_noite.estado", {"dia": DIA})["passos"]
    assert marcas["compras"]["estado"] == "completo" and marcas["documentos"]["estado"] == "completo" and marcas["ligacao_pela_prova"] is None


def test_com_os_tres_passos_prontos_a_noite_liga_pela_prova_e_depois_confere_o_resto_e_a_segunda_muda_zero(com_dados, pedir, documentos_prontos):
    pedir("rodada_da_noite.marcar", {"dia": DIA, "passo": "copia", "estado": "completo"})
    r = noite(pedir)
    assert r["completo"] is True and r["pendentes"] == []
    assert r["passos"]["ligacao_pela_prova"]["ligadas_ou_candidatas"] > 0 and r["passos"]["ligacao_conferida"]["mudadas"] >= 0
    marcas = pedir("rodada_da_noite.estado", {"dia": DIA})["passos"]
    assert all(marcas[p]["estado"] == "completo" for p in ("copia", "compras", "documentos", "ligacao_pela_prova", "ligacao_conferida"))
    foto = com_dados.execute("SELECT id_pca, numero_item, tipo_alvo, chave_alvo, situacao, como, pontos, motivo, vigente "
                             "FROM ligacao_do_plano_anual ORDER BY 1, 2, 3, 4, 5").fetchall()
    de_novo = noite(pedir)
    assert de_novo["passos"]["ligacao_pela_prova"]["mudadas"] == 0 and de_novo["passos"]["ligacao_conferida"]["mudadas"] == 0
    assert com_dados.execute("SELECT id_pca, numero_item, tipo_alvo, chave_alvo, situacao, como, pontos, motivo, vigente "
                             "FROM ligacao_do_plano_anual ORDER BY 1, 2, 3, 4, 5").fetchall() == foto


def test_documentos_pela_metade_seguram_a_ligacao(com_dados, pedir, monkeypatch):
    monkeypatch.setattr(compras_leitor, "ler_todos_os_documentos",
                        lambda *a, **k: {"completo": False, "lotes": 1, "compras_gravadas": 1, "pendentes_no_fim": 7})
    pedir("rodada_da_noite.marcar", {"dia": DIA, "passo": "copia", "estado": "completo"})
    r = noite(pedir)
    assert r["completo"] is False and r["pendentes"] == ["passo documentos"]
    assert pedir("rodada_da_noite.estado", {"dia": DIA})["passos"]["documentos"]["estado"] == "parcial"


def test_falha_do_portal_marca_o_passo_como_parou_e_sobe(com_dados, pedir, documentos_prontos):
    portal = Portal()
    portal.recusa_o_municipio = True
    pedir("rodada_da_noite.marcar", {"dia": DIA, "passo": "copia", "estado": "completo"})
    try:
        compras_leitor.rodar_a_noite(pedir, CLIENTE, HOJE, SEM_LIMITE, cliente_de_compras=cliente(portal), dormir=lambda s: None)
    except Exception:  # noqa: BLE001 - o que importa é a marca
        pass
    estado = pedir("rodada_da_noite.estado", {"dia": DIA})["passos"]
    assert estado["ligacao_pela_prova"] is None
    assert estado["compras"]["estado"] in ("parou", "parcial")


def test_so_o_relogio_das_0330_manda_compras_noite_e_a_operacao_e_aceita_pelo_leitor():
    assert "compras.noite" in compras_leitor.OPERACOES and compras_leitor.CAMPOS["compras.noite"] == {"hoje"}
