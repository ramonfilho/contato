"""A ligação da linha do plano à compra e ao contrato (passo 13, 18/12/2026).

Os dados são os gravados: as 580 linhas do plano de 2026 de Contagem e as 50 compras de pregão eletrônico (respostas do
portal de 18/12/2026) e os 235 contratos de Contagem do pacote de 2026 do Tribunal de Contas de Minas (arquivo de
17/12/2026, só prefeitura e autarquias/fundações, com a unidade que a migração 0027 passa a carregar). O banco é o
Postgres de teste, com o esquema do piloto aplicado.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
from pathlib import Path

import pytest

from contato import banco_do_piloto as banco
from contato import compras_do_orgao, db, plano_anual
from contato import ligacao_do_plano as lig
from contato.lambdas import compras_banco
from contato.ligacao_do_plano import Alvo

PASTA = Path(__file__).resolve().parent / "fixtures" / "portal_orgao"
CNPJ = "18715508000131"
HOJE = dt.date(2026, 12, 18)
AGORA = "2026-12-18T14:00:00Z"


def gravado(nome: str):
    return json.loads(gzip.open(PASTA / f"{nome}.json.gz").read())


def planos_gravados() -> list[plano_anual.PlanoLido]:
    por_id: dict[str, plano_anual.PlanoLido] = {}
    for n in (1, 2):
        for plano in gravado(f"pca_pagina{n}")["data"]:
            if plano["anoPca"] != 2026:
                continue
            cab = plano_anual.cabecalho_do_plano(plano)
            lido = por_id.setdefault(cab["id_pca"], plano_anual.PlanoLido(cab["id_pca"], CNPJ, 2026, cab))
            lido.itens.extend(plano_anual.linha_do_item(i) for i in plano["itens"])
    return list(por_id.values())


def compras_gravadas() -> compras_do_orgao.CompraLida:
    linhas = [compras_do_orgao.linha_da_compra(x) for x in gravado("compras_pregao_eletronico_pagina1")["data"]]
    return compras_do_orgao.CompraLida(6, 50, linhas)


def contratos_gravados() -> list[Alvo]:
    return [lig.alvo_do_contrato_do_tribunal(x) for x in gravado("contratos_contagem_2026_tribunal")]


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)  # as migrações 0003 e 0005 trazem as tabelas
    yield con
    con.close()


@pytest.fixture
def con_com_dados(con):
    for plano in planos_gravados():
        banco.gravar_plano(con, plano, AGORA)
    banco.gravar_compras(con, CNPJ, dt.date(2026, 1, 1), HOJE, [compras_gravadas()], AGORA)
    return con


def linha(**campos) -> dict:
    base = {"id_pca": "P/2026", "numero_item": 1, "ano": 2026, "unidade_requisitante": "Secretaria Municipal de Saúde",
            "descricao": "SERVIÇOS DE LIMPEZA HOSPITALAR", "classe_nome": "SERVIÇOS DE LIMPEZA HOSPITALAR",
            "grupo_contratacao": "LIMPEZA", "valor_total": 1_000_000.0, "data_desejada": "2026-03-15"}
    return {**base, **campos}


def alvo(tipo="compra", **campos) -> Alvo:
    base = dict(tipo=tipo, chave="X-1", fonte="pncp" if tipo == "compra" else "tce_mg", unidade="FMS FUNDO MUNICIPAL DE SAUDE",
                objeto="CONTRATACAO DE EMPRESA DE LIMPEZA HOSPITALAR PARA A REDE", valor=400_000.0, data="2026-03-20")
    return Alvo(**{**base, **campos})


# ---------- a secretaria ----------

@pytest.mark.parametrize("a,b,esperado", [
    (" Secretaria Municipal de Saúde", "FMS FUNDO MUNICIPAL DE SAUDE", "mesma"),
    ("Secretaria Municipal de Saúde", "Secretaria Municipal de Saúde", "mesma"),
    (" Autarquia Municipal de Trânsito e Transportes", "TRANSCON AUTARQUIA MUNICIPAL DE TRANSITO E TRANSPO", "mesma"),
    ("Secretaria Municipal de Obras", "SECRETARIA MUNICIPAL DE EDUCACAO", "outra"),
    ("Secretaria Municipal de Desenvolvimento Social e Segurança Alimentar", "FMAS FUNDO MUNICIPAL DE ASSISTENCIA SOCIAL", "parecida"),
    ("Secretaria Municipal de Desenvolvimento Urbano", "SECRETARIA MUNICIPAL DE SERVICOS URBANOS", "parecida"),
    (None, "Secretaria Municipal de Saúde", "desconhecida"),
    ("Secretaria Municipal de Saúde", "Unidade Única", "desconhecida"),
    ("Secretaria Municipal de Saúde", "Prefeitura Municipal de Contagem", "desconhecida"),
    ("Secretaria Municipal de Meio Ambiente e Desenvolvimento Sustentável", "SECRETARIA MUN. DE MEIO AMBIENTE E DESENV. SUSTENT", "mesma"),
])
def test_secretaria_entre_fontes(a, b, esperado):
    assert lig.comparar_secretarias(a, b) == esperado


# ---------- a regra, com casos pequenos ----------

def test_valor_igual_e_secretaria_igual_liga_como_certa():
    r = lig.ligar([linha(valor_total=400_000.0)], [alvo()], [])
    (l,) = r.ligacoes
    assert (l.situacao, l.como, l.tipo_alvo) == ("certa", "comparacao", "compra")
    assert r.estado_por_linha[("P/2026", 1)] == "compra"


def test_texto_forte_com_tres_palavras_e_secretaria_igual_liga_como_certa_mesmo_sem_o_valor():
    l = linha(descricao="SERVIÇOS DE LIMPEZA HOSPITALAR PREDIAL", classe_nome=None, grupo_contratacao=None)
    r = lig.ligar([l], [alvo(objeto="Limpeza hospitalar e predial para a rede")], [])
    assert r.ligacoes[0].situacao == "certa"


def test_valor_a_1_porcento_sem_ser_igual_nao_liga_como_certa():
    r = lig.ligar([linha(valor_total=401_000.0)], [alvo()], [])
    (l,) = r.ligacoes
    assert l.situacao == "duvida" and "não igual" in l.motivo["por_que_duvida"]


def test_sem_a_secretaria_na_linha_a_ligacao_fica_em_duvida_com_o_motivo_escrito():
    r = lig.ligar([linha(unidade_requisitante=None, valor_total=400_000.0, descricao="LIMPEZA HOSPITALAR")], [alvo()], [])
    (l,) = r.ligacoes
    assert l.situacao == "duvida" and "secretaria" in l.motivo["por_que_duvida"]
    assert r.estado_por_linha[("P/2026", 1)] == "em_duvida"


def test_outra_secretaria_tira_o_candidato():
    r = lig.ligar([linha()], [alvo(unidade="SECRETARIA MUNICIPAL DE OBRAS")], [])
    assert r.ligacoes == [] and r.estado_por_linha[("P/2026", 1)] == "sem_ligacao"


def test_alvo_que_custa_mais_que_a_linha_sai_e_alvo_de_outro_ano_sai():
    assert lig.ligar([linha()], [alvo(valor=1_200_000.0)], []).ligacoes == []
    assert lig.ligar([linha()], [alvo(data="2025-12-30")], []).ligacoes == []


def test_uma_palavra_solta_em_comum_nao_vira_nem_duvida():
    r = lig.ligar([linha(unidade_requisitante=None, descricao="MOBILIÁRIO ESCOLAR", classe_nome=None, grupo_contratacao=None,
                         valor_total=900_000.0)],
                  [alvo(objeto="Aquisição de mobiliário para consultórios odontológicos", valor=100_000.0)], [])
    assert r.ligacoes == []


def test_o_contrato_que_a_fonte_liga_a_compra_vem_pelo_identificador():
    compra = alvo(valor=400_000.0)
    contrato = alvo("contrato", chave="4000999", objeto="OUTRO TEXTO SEM PALAVRA EM COMUM", valor=399_000.0, chave_da_compra=compra.chave)
    r = lig.ligar([linha(valor_total=400_000.0)], [compra], [contrato])
    por_tipo = {l.tipo_alvo: l for l in r.ligacoes}
    assert por_tipo["contrato"].como == "identificador" and por_tipo["contrato"].situacao == "certa"
    assert r.estado_por_linha[("P/2026", 1)] == "contrato"
    assert r.contar()["contrato_identificador"] == 1


def test_contrato_que_so_aponta_para_compra_em_duvida_nao_vira_certo():
    compra = alvo(unidade=None, valor=400_000.0)
    contrato = alvo("contrato", chave="4000999", objeto="OUTRO TEXTO", valor=399_000.0, chave_da_compra=compra.chave)
    r = lig.ligar([linha(valor_total=400_000.0)], [compra], [contrato])
    por_tipo = {l.tipo_alvo: l for l in r.ligacoes}
    assert por_tipo["compra"].situacao == "duvida"
    assert por_tipo["contrato"].situacao == "duvida" and por_tipo["contrato"].como == "identificador"
    assert r.estado_por_linha[("P/2026", 1)] == "em_duvida"


def contratos_do_portal() -> list[Alvo]:
    return [lig.alvo_do_contrato_do_portal(x) for n in (1, 2) for x in gravado(f"contratos_portal_pagina{n}")["data"]]


def test_contrato_do_portal_traz_a_chave_da_compra_e_a_unidade():
    contratos = contratos_do_portal()
    assert len(contratos) == 100 and all(c.fonte == "pncp" and c.tipo == "contrato" for c in contratos)
    assert sum(1 for c in contratos if c.chave_da_compra) == 100


def test_o_identificador_do_portal_acha_13_pares_com_as_50_compras_gravadas():
    compras = [lig.alvo_da_compra(x) for x in (compras_gravadas().linhas)]
    pares = lig.contratos_por_identificador(compras, contratos_do_portal())
    assert len(pares) == 13 and len({c for c, _ in pares}) <= 13


def test_cada_linha_guarda_no_maximo_cinco_candidatos_de_cada_tipo():
    compras = [alvo(chave=f"C-{i}", valor=1000.0 + i) for i in range(9)]
    r = lig.ligar([linha(unidade_requisitante=None)], compras, [])
    assert len([l for l in r.ligacoes if l.tipo_alvo == "compra"]) == lig.MAXIMO_POR_TIPO


# ---------- os dados gravados ----------

def linhas_de_2026() -> list[dict]:
    return [{**item, "id_pca": plano.id_pca, "ano": 2026} for plano in planos_gravados() for item in plano.itens]


def test_a_contagem_das_580_linhas_do_plano_de_contagem():
    linhas = linhas_de_2026()
    compras = [lig.alvo_da_compra(c) for c in compras_gravadas().linhas]
    resultado = lig.ligar(linhas, compras, contratos_gravados())
    c = resultado.contar()
    assert len(linhas) == 580 == sum(c[e] for e in lig.ESTADOS)
    # Os números medidos em 18/12/2026. Se mudarem, o leitor da diferença e o relatório do ramo explicam.
    assert (c["contrato"], c["compra"], c["em_duvida"], c["sem_ligacao"]) == (1, 0, 7, 572)
    assert c["compra_identificador"] == c["contrato_identificador"] == 0  # nenhuma fonte gravada traz identificador
    assert (c["compra_comparacao_certa"], c["compra_duvida"], c["compra_nenhuma"]) == (0, 0, 580)
    assert (c["contrato_comparacao_certa"], c["contrato_duvida"]) == (1, 7)


def test_nenhuma_ligacao_certa_sem_a_secretaria_igual_e_toda_duvida_tem_motivo():
    resultado = lig.ligar(linhas_de_2026(), [lig.alvo_da_compra(c) for c in compras_gravadas().linhas], contratos_gravados())
    for l in resultado.ligacoes:
        if l.situacao == "certa":
            assert l.motivo["secretaria"] == "mesma"
        else:
            assert l.motivo["por_que_duvida"]
        assert l.motivo["secretaria"] != "outra"


def test_a_ligacao_gravada_no_banco_e_a_do_painel_e_repetir_nao_muda_nada(con_com_dados):
    con = con_com_dados
    contratos = contratos_gravados()
    primeiro = lig.ligar_e_gravar(con, CNPJ, 2026, contratos, AGORA)
    foto = con.execute("SELECT id_pca, numero_item, tipo_alvo, chave_alvo, situacao, como, pontos, motivo "
                       "FROM ligacao_do_plano_anual ORDER BY 1, 2, 3, 4").fetchall()
    assert len(foto) == len(primeiro.ligacoes) > 0
    lig.ligar_e_gravar(con, CNPJ, 2026, contratos, "2026-12-19T14:00:00Z")
    assert con.execute("SELECT id_pca, numero_item, tipo_alvo, chave_alvo, situacao, como, pontos, motivo "
                       "FROM ligacao_do_plano_anual ORDER BY 1, 2, 3, 4").fetchall() == foto
    painel = lig.situacao_das_linhas(con, CNPJ, 2026, HOJE)
    assert len(painel) == 580
    contagem = {e: sum(1 for p in painel if p["estado"] == e) for e in lig.ESTADOS}
    assert contagem == {e: primeiro.contar()[e] for e in lig.ESTADOS}
    assert sum(1 for p in painel if p["secretaria_do_plano"] is None) == 427


def test_linha_retirada_do_plano_nao_entra_na_ligacao(con_com_dados):
    con = con_com_dados
    con.execute("UPDATE item_do_plano_anual SET retirado_em = %s WHERE numero_item = 4", (AGORA,))
    assert all(l["numero_item"] != 4 for l in lig.ler_linhas(con, CNPJ, 2026))
    assert len(lig.ler_linhas(con, CNPJ, 2026)) == 579
