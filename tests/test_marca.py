"""A marca de produto: os termos do catálogo, o casamento com o objeto e a gravação junto com a publicação
(migração 0008, 08/12/2026).

Os testes do casamento montam os termos na mão, para não depender dos vereditos do catálogo, que mudam quando o Ramon
confere. Os testes do catálogo leem o arquivo de verdade e conferem só a estrutura. O banco é o Postgres de teste.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from carga_mapa import laco, permissoes
from carga_mapa import publicacao as leitor
from contato import config, db, marca, publicacao
from contato.lambdas import migracao
from tests.test_lambdas import FUNCAO_BANCO, InvocadorLocal, na_banco, url_dona  # noqa: F401 - fixtures do pytest


def termos(*itens: dict, produto: str = "ouvidoria") -> tuple[marca.Termo, ...]:
    return marca.ler_termos({produto: {"termos": [{"veredito": "entra", "conferido": False, **item} for item in itens]}})


def casados(objeto: str, lista) -> list[tuple[str, str, str]]:
    return [(m["produto"], m["termo"], m["evidencia"]) for m in marca.casar(objeto, lista)]


# ---------------------------------------------------------------------------------------------------------
# O casamento


@pytest.mark.parametrize("objeto, casa", [
    ("Contratação de sistema de URA para a central telefônica", True),
    ("Locação de ura (unidade de resposta audível)", True),
    ("Serviço de URA.", True),
    ("Assessoria à procuradoria do município", False),          # "ura" no fim de outra palavra
    ("Reforma da cobertura e da estrutura do prédio", False),
    ("Aquisição de uraninita para o laboratório", False),       # "ura" no começo de outra palavra
    ("", False),
    (None, False),
])
def test_a_sigla_so_casa_como_palavra_inteira(objeto, casa):
    lista = termos({"termo": "URA"}, produto="central_voz")
    assert bool(marca.casar(objeto, lista)) is casa


def test_acento_maiuscula_e_pontuacao_nao_contam_e_a_variante_vale_como_o_termo():
    lista = termos({"termo": "e-SIC", "variantes": ["esic"]}, {"termo": "serviço de informação ao cidadão"})
    assert casados("Implantação do E-SIC municipal", lista) == [("ouvidoria", "e-SIC", "especifico")]
    assert casados("licença do eSIC", lista) == [("ouvidoria", "e-SIC", "especifico")]
    assert casados("SERVICO DE INFORMACAO AO CIDADAO (SIC)", lista) == [
        ("ouvidoria", "serviço de informação ao cidadão", "especifico")]
    assert casados("serviço de informação", lista) == []  # a frase inteira precisa estar escrita
    assert casados("manutenção do basic", lista) == []


def test_o_termo_com_acompanhantes_so_casa_com_uma_delas_no_objeto():
    lista = termos({"termo": "ouvidoria", "veredito": "entra_com_condicao",
                    "acompanhantes": ["sistema", "software", "licença"]})
    assert casados("Curso de capacitação em ouvidoria pública", lista) == []
    assert casados("Licença de uso de software de ouvidoria", lista) == [("ouvidoria", "ouvidoria", "especifico")]
    # a acompanhante casa pelo começo da palavra: sistemas e licenças valem
    assert casados("Locação de sistemas para a ouvidoria", lista) == [("ouvidoria", "ouvidoria", "especifico")]
    assert casados("Renovação das licenças da ouvidoria", lista) == [("ouvidoria", "ouvidoria", "especifico")]
    # e só pelo começo: "ecossistema" não é "sistema"
    assert casados("Estudo do ecossistema de ouvidoria", lista) == []


def test_o_termo_com_excluem_nao_casa_quando_o_objeto_traz_a_palavra():
    lista = termos({"termo": "automação de processos", "veredito": "entra_com_condicao", "excluem": ["licitatório"]},
                   produto="automacao")
    assert casados("Plataforma de automação de processos do gabinete", lista) == [
        ("automacao", "automação de processos", "especifico")]
    assert casados("Software de automação de processos licitatórios", lista) == []


def test_a_marca_copia_o_tipo_de_evidencia_do_termo():
    lista = termos({"termo": "portal do contribuinte", "veredito": "entra_com_condicao", "evidencia": "pacote"},
                   produto="contribuinte")
    assert casados("Sistema tributário com portal do contribuinte e nota fiscal", lista) == [
        ("contribuinte", "portal do contribuinte", "pacote")]


def test_cada_produto_sai_uma_vez_e_o_termo_especifico_fica_no_lugar_do_de_pacote():
    lista = (*termos({"termo": "sistema de ouvidoria", "veredito": "entra_com_condicao", "evidencia": "pacote"},
                     {"termo": "e-SIC", "veredito": "entra_com_condicao", "evidencia": "pacote"},
                     {"termo": "software de ouvidoria"}),
             *termos({"termo": "chatbot"}, {"termo": "atendimento via whatsapp"}, produto="atendimento"))
    # dois termos de pacote do mesmo produto: fica o primeiro, na ordem do catálogo
    assert casados("Portal com e-SIC e sistema de ouvidoria", lista) == [("ouvidoria", "sistema de ouvidoria", "pacote")]
    # um termo específico do mesmo produto também casa: a marca fica específica
    assert casados("Sistema de ouvidoria: licença do software de ouvidoria", lista) == [
        ("ouvidoria", "software de ouvidoria", "especifico")]
    # dois produtos no mesmo objeto: uma marca para cada um
    assert casados("Chatbot para atendimento via WhatsApp e software de ouvidoria", lista) == [
        ("ouvidoria", "software de ouvidoria", "especifico"), ("atendimento", "chatbot", "especifico")]


def test_o_termo_com_nao_entra_fica_escrito_e_nao_marca():
    lista = termos({"termo": "recepcionista", "veredito": "nao_entra"}, produto="central_voz")
    assert len(lista) == 1
    assert marca.casar("Posto de recepcionista terceirizada", lista) == []


@pytest.mark.parametrize("item, pedaco", [
    ({"termo": ""}, "campo termo"),
    ({"termo": "x", "veredito": "talvez"}, "veredito"),
    ({"termo": "x", "evidencia": "forte"}, "evidencia"),
    ({"termo": "x", "veredito": "entra_com_condicao"}, "entra_com_condicao"),
    ({"termo": "x", "acompanhantes": "sistema"}, "acompanhantes"),
    ({"termo": "x", "excluem": [""]}, "excluem"),
    ({"termo": "x", "conferido": "sim"}, "conferido"),
    ({"termo": "x", "peso": 3}, "campos desconhecidos"),
])
def test_o_termo_malformado_e_recusado_na_leitura(item, pedaco):
    with pytest.raises(config.ConfigError, match=pedaco):
        termos(item)


def test_o_mesmo_termo_escrito_duas_vezes_no_produto_e_recusado():
    with pytest.raises(config.ConfigError, match="duas vezes"):
        termos({"termo": "e-SIC"}, {"termo": "E SIC"})


# ---------------------------------------------------------------------------------------------------------
# O catálogo de verdade


NOVOS = {"redacao_legislativa", "processo_legislativo", "papel_zero", "treino_ia", "emendas", "crm", "redes", "site",
         "hospedagem", "email", "participacao", "gabinete", "repositorio", "automacao"}


def test_o_catalogo_da_captacao_tem_os_27_produtos_e_a_venda_continua_com_os_dela():
    todos = config.produtos_da_captacao()
    assert len(todos) == 27
    assert {ident for ident, bloco in todos.items() if bloco.get("venda") is False} == NOVOS
    assert all(bloco["quem_compra"] == ["camara", "consorcio", "associacao_de_municipios"] and bloco.get("origem")
               for ident, bloco in todos.items() if ident in NOVOS)
    # a venda por mensagem não enxerga os produtos novos em nenhum dos dois modos
    assert not NOVOS & set(config.produtos(com_inativos=True))
    assert set(todos) - NOVOS == set(config.produtos(com_inativos=True))


def test_as_entradas_que_o_registro_de_decisoes_pede_estao_no_catalogo():
    todos = config.produtos_da_captacao()
    assert "camara" in todos["ouvidoria"]["quem_compra"]                    # a Câmara também compra a ouvidoria
    assert todos["ata_legislativa"]["nome"] == "Ata da sessão"              # a ata e a redação são duas entradas
    assert todos["redacao_legislativa"]["nome"] == "Redação legislativa"
    assert todos["protocolo"]["tambem_chamado"] == ["Processo Eletrônico"]  # o Processo Eletrônico é o protocolo
    assert "processo_eletronico" not in todos
    assert "camara" in todos["protocolo"]["quem_compra"]


def test_quem_compra_segue_as_decisoes_de_11_12_2026():
    todos = config.produtos_da_captacao()
    assert len(todos) == 27
    # O fundo de saúde deixou de ser comprador separado: os dois produtos dele passam para a prefeitura.
    assert not [ident for ident, bloco in todos.items() if "fundo_saude" in bloco["quem_compra"]]
    assert todos["lembrete_consulta"]["quem_compra"] == ["prefeitura", "consorcio", "associacao_de_municipios"]
    assert todos["central_voz"]["quem_compra"] == ["prefeitura", "camara", "saae", "consorcio", "associacao_de_municipios"]
    # O serviço de água e esgoto e o instituto de previdência são alvo próprio, cada um com o produto dele.
    assert todos["saae"]["quem_compra"] == ["saae", "consorcio", "associacao_de_municipios"]
    assert todos["rpps"]["quem_compra"] == ["rpps", "consorcio", "associacao_de_municipios"]
    assert {ident for ident, bloco in todos.items() if "saae" in bloco["quem_compra"]} == {"saae", "central_voz"}
    assert {ident for ident, bloco in todos.items() if "rpps" in bloco["quem_compra"]} == {"rpps"}
    # O consórcio de cidades e a associação de municípios (12/12/2026) recebem os 27 produtos, sem lista de exceção, e
    # cada par entra na consulta da situação.
    assert all("consorcio" in bloco["quem_compra"] for bloco in todos.values())
    assert all("associacao_de_municipios" in bloco["quem_compra"] for bloco in todos.values())
    from contato import situacao

    assert len([par for par in situacao.pares_vendidos() if par[1] == "consorcio"]) == 27
    assert len([par for par in situacao.pares_vendidos() if par[1] == "associacao_de_municipios"]) == 27


def test_todo_termo_do_catalogo_e_valido_e_todo_produto_tem_termo():
    lista = marca.termos()
    assert lista == marca.ler_termos(config.produtos_da_captacao())
    com_termo = {termo.produto for termo in lista}
    assert com_termo == set(config.produtos_da_captacao())   # o crm e o repositorio ganharam termo em 12/12/2026
    assert {termo.veredito for termo in lista} == set(marca.VEREDITOS)
    assert {termo.evidencia for termo in lista} <= set(marca.EVIDENCIAS)


# Os 15 termos que entraram em 12/12/2026 (decisão 967 do registro de decisões): os 11 de CRM e repositório como
# produto, e os 4 de redação legislativa como serviço feito por pessoas. Cada caso é um objeto de contrato como o
# Portal Nacional escreve, e o esperado é o produto e o tipo de evidência da linha gravada.
TERMOS_DE_12_12 = [
    ("crm", "gestão de relacionamento com o cidadão", "especifico",
     "Contratação de licença de uso de plataforma de gestão de relacionamento com o cidadão com chatbot"),
    ("crm", "gestão de relacionamento com o cidadão", "especifico",
     "SISTEMA DE GESTAO DE RELACIONAMENTO COM CIDADAOS DO MUNICIPIO"),
    ("crm", "relacionamento com o eleitor", "especifico", "Software de relacionamento com os eleitores do gabinete"),
    ("crm", "CRM parlamentar", "especifico", "Licença anual de CRM parlamentar para 9 gabinetes"),
    ("crm", "CRM legislativo", "especifico", "Contratação de crm legislativo em nuvem"),
    ("crm", "relacionamento com o munícipe", "especifico", "Plataforma de relacionamento com munícipes da Câmara"),
    ("crm", "gestão de demandas parlamentares", "especifico", "Sistema de gestão de demanda parlamentar"),
    ("repositorio", "repositório de proposições", "especifico", "Implantação de repositório de proposições da Câmara"),
    ("repositorio", "banco de proposições", "especifico", "Banco de proposições legislativas com busca"),
    ("repositorio", "repositório legislativo", "especifico", "Licença do repositório legislativo municipal"),
    ("repositorio", "banco de leis", "especifico",
     "Atualização da biblioteca digital de normas (banco de leis) e manutenção do sistema"),
    ("repositorio", "acervo legislativo digital", "especifico", "Digitalização e acervo legislativo digital"),
    ("redacao_legislativa", "técnica legislativa", "servico_de_gente",
     "CONSULTORIA EM TÉCNICA LEGISLATIVA, INCLUINDO DIAGNÓSTICO DA SITUAÇÃO FISCAL DO MUNICÍPIO"),
    ("redacao_legislativa", "técnica legislativa", "servico_de_gente",
     "Curso de técnica legislativa para servidores da Câmara"),
    ("redacao_legislativa", "minutas de projetos de lei", "servico_de_gente",
     "Assessoria jurídica para emissão de minutas de Projetos de Leis e decretos"),
    ("redacao_legislativa", "minutas de projetos de lei", "servico_de_gente",
     "ELABORAÇÃO DE MINUTA DE PROJETO DE LEI PARA ATUALIZAÇÃO DO CÓDIGO TRIBUTÁRIO MUNICIPAL"),
    ("redacao_legislativa", "elaboração de projetos de lei", "servico_de_gente",
     "Assessoria jurídica na elaboração de projetos de lei e pareceres"),
    ("redacao_legislativa", "elaboração de projetos de lei", "servico_de_gente",
     "Serviços técnicos de elaboração de projeto de lei da reforma administrativa"),
    ("redacao_legislativa", "assessoria legislativa", "servico_de_gente",
     "Prestação de serviços de assessoria legislativa ao gabinete da presidência"),
]


@pytest.mark.parametrize("produto, termo, evidencia, objeto", TERMOS_DE_12_12)
def test_cada_termo_de_12_12_2026_casa_no_produto_dele_com_a_evidencia_do_catalogo(produto, termo, evidencia, objeto):
    do_produto = [linha for linha in marca.casar(objeto) if linha["produto"] == produto]
    assert do_produto == [{"produto": produto, "termo": termo, "evidencia": evidencia}]


def test_os_15_termos_de_12_12_2026_estao_no_catalogo_e_os_de_redacao_sao_servico_de_gente():
    por_produto = {produto: {termo.termo: termo for termo in marca.termos() if termo.produto == produto}
                   for produto in ("crm", "repositorio", "redacao_legislativa")}
    assert set(por_produto["crm"]) == {"gestão de relacionamento com o cidadão", "relacionamento com o eleitor",
                                       "CRM parlamentar", "CRM legislativo", "relacionamento com o munícipe",
                                       "gestão de demandas parlamentares"}
    assert set(por_produto["repositorio"]) == {"repositório de proposições", "banco de proposições",
                                               "repositório legislativo", "banco de leis", "acervo legislativo digital"}
    de_gente = {"técnica legislativa", "minutas de projetos de lei", "elaboração de projetos de lei",
                "assessoria legislativa"}
    assert de_gente <= set(por_produto["redacao_legislativa"])
    for lista, veredito, evidencia in ((por_produto["crm"], "entra", "especifico"),
                                       (por_produto["repositorio"], "entra", "especifico")):
        assert all(t.veredito == veredito and t.evidencia == evidencia for t in lista.values())
    for nome in de_gente:
        termo = por_produto["redacao_legislativa"][nome]
        assert termo.veredito == "entra_com_condicao" and termo.evidencia == "servico_de_gente"
    # o produto da redação continua sem termo que leia o objeto como o sistema: nenhum dos 9 medidos achou sistema
    assert not [t for t in por_produto["redacao_legislativa"].values() if t.veredito == "entra"]
    # a consultoria jurídica comum, sem o termo, não vira serviço de redação legislativa
    assert not [linha for linha in marca.casar("Assessoria jurídica ao gabinete do prefeito")
                if linha["produto"] == "redacao_legislativa"]


def test_a_palavra_ia_dentro_de_um_termo_do_catalogo_tambem_e_palavra_inteira():
    lista = [termo for termo in marca.termos() if termo.termo == "IA generativa"]
    assert lista and all(" ia generativa " in termo.formas for termo in lista)
    solto = marca.ler_termos({"assistente_servidor": {"termos": [
        {"termo": "IA generativa", "veredito": "entra", "conferido": False}]}})
    assert marca.casar("Licença de IA generativa", solto)
    assert marca.casar("Curso de teoria generativa", solto) == []


def test_sem_o_arquivo_do_catalogo_nao_ha_termo(tmp_path):
    """É o caso do pacote da Lambda do partido, que não leva o catálogo da venda."""
    assert marca.termos(tmp_path / "produtos.toml") == ()


def test_a_permissao_da_carga_cobre_a_tabela_da_marca():
    assert "contrato_potencial" in permissoes.ESCRITA


# ---------------------------------------------------------------------------------------------------------
# A gravação


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("venda", novo_banco_url())
    yield conexao
    conexao.close()


LISTA = (*termos({"termo": "chatbot", "variantes": ["chatbots"]}, produto="atendimento"),
         *termos({"termo": "e-SIC", "veredito": "entra_com_condicao", "evidencia": "pacote"},
                 {"termo": "software de ouvidoria"}))


def contrato(n: int, objeto: str | None) -> dict:
    return {"fonte": "pncp", "chave_origem": f"{n:014d}-2-000001/2026", "etapa": "contrato", "objeto": objeto}


def marcas(con) -> list[tuple]:
    linhas = con.execute("SELECT chave_origem, produto, termo, evidencia, marcada_em FROM contrato_potencial "
                         "ORDER BY chave_origem, produto").fetchall()
    return [tuple(linha[c] for c in ("chave_origem", "produto", "termo", "evidencia")) for linha in linhas]


@pytest.fixture
def com_a_lista(monkeypatch):
    monkeypatch.setattr(marca, "termos", lambda caminho=None: LISTA)


def test_a_marca_entra_junto_com_a_publicacao_uma_linha_por_produto(con, com_a_lista):
    gravadas = publicacao.gravar(con, [
        contrato(1, "Licença de chatbot e de software de ouvidoria"),
        contrato(2, "Portal da transparência com e-SIC"),
        contrato(3, "Aquisição de merenda escolar"),
        contrato(4, None),
    ])
    assert gravadas == 4
    assert marcas(con) == [
        ("00000000000001-2-000001/2026", "atendimento", "chatbot", "especifico"),
        ("00000000000001-2-000001/2026", "ouvidoria", "software de ouvidoria", "especifico"),
        ("00000000000002-2-000001/2026", "ouvidoria", "e-SIC", "pacote"),
    ]
    hora = con.execute("SELECT p.atualizado_em, m.marcada_em FROM publicacao p JOIN contrato_potencial m "
                       "USING (fonte, chave_origem) WHERE m.produto = 'atendimento'").fetchone()
    assert hora["marcada_em"] == hora["atualizado_em"]


def test_gravar_de_novo_atualiza_a_marca_sem_repetir_linha(con, com_a_lista):
    publicacao.gravar(con, [contrato(2, "Portal da transparência com e-SIC")])
    publicacao.gravar(con, [contrato(2, "Portal da transparência com e-SIC e licença do software de ouvidoria")])
    assert marcas(con) == [("00000000000002-2-000001/2026", "ouvidoria", "software de ouvidoria", "especifico")]


def test_a_compra_e_a_ata_tambem_sao_marcadas(con, com_a_lista):
    publicacao.gravar(con, [{**contrato(5, "Sistema de chatbots"), "etapa": "compra"},
                            {**contrato(6, "Ata de registro de preços de chatbot"), "etapa": "ata"}])
    assert [linha[1] for linha in marcas(con)] == ["atendimento", "atendimento"]


def test_a_marca_que_falha_nao_impede_a_gravacao_da_publicacao(con, monkeypatch):
    def quebra(cursor, publicacoes, agora, lista=None):
        raise RuntimeError("marca quebrada")

    monkeypatch.setattr(marca, "gravar", quebra)
    resultado = publicacao.gravar_com_marca(con, [contrato(1, "Licença de chatbot"), contrato(2, "Merenda escolar")])
    assert resultado == {"gravadas": 2, "marcas": 0, "erro_marca": "RuntimeError: marca quebrada"}
    assert con.execute("SELECT COUNT(*) AS n FROM publicacao").fetchone()["n"] == 2
    assert marcas(con) == []
    assert publicacao.gravar(con, [contrato(3, "Licença de chatbot")]) == 1  # quem só pede a contagem não vê a falha


def test_o_erro_do_banco_na_marca_desfaz_so_a_marca(con, com_a_lista):
    """O caso da nuvem: o pacote novo da função do banco roda com a tabela da marca ainda sem existir."""
    con.execute("DROP TABLE contrato_potencial CASCADE")
    resultado = publicacao.gravar_com_marca(con, [contrato(1, "Licença de chatbot")])
    assert (resultado["gravadas"], resultado["marcas"]) == (1, 0)
    assert "contrato_potencial" in resultado["erro_marca"]
    assert con.execute("SELECT objeto FROM publicacao").fetchone()["objeto"] == "Licença de chatbot"
    assert publicacao.gravar(con, [contrato(2, "Merenda escolar")]) == 1  # a conexão continua boa para o lote seguinte


def test_o_catalogo_malformado_nao_impede_a_gravacao_da_publicacao(con, monkeypatch):
    def quebra(caminho=None):
        raise config.ConfigError("produto 'x': veredito tem de ser um de ['entra']")

    monkeypatch.setattr(marca, "termos", quebra)
    resultado = publicacao.gravar_com_marca(con, [contrato(1, "Licença de chatbot")])
    assert resultado["gravadas"] == 1 and resultado["erro_marca"].startswith("ConfigError: produto 'x'")
    assert con.execute("SELECT COUNT(*) AS n FROM publicacao").fetchone()["n"] == 1


def test_marcar_false_grava_a_publicacao_sem_marca(con, com_a_lista):
    resultado = publicacao.gravar_com_marca(con, [contrato(1, "Licença de chatbot")], marcar=False)
    assert resultado == {"gravadas": 1, "marcas": 0, "erro_marca": None}
    assert marcas(con) == []


def test_a_tabela_da_marca_recusa_marca_sem_publicacao_e_some_junto_com_ela(con, com_a_lista):
    with pytest.raises(db.IntegrityError):
        con.execute("INSERT INTO contrato_potencial (fonte, chave_origem, produto, termo, evidencia, marcada_em) "
                    "VALUES ('pncp', 'nao-existe', 'atendimento', 'chatbot', 'especifico', '2026-12-08T15:00:00-03:00')")
    publicacao.gravar(con, [contrato(1, "Licença de chatbot")])
    con.execute("DELETE FROM publicacao")
    assert marcas(con) == []


def test_recalcular_refaz_a_base_inteira_com_os_termos_de_agora(con, com_a_lista):
    publicacao.gravar(con, [contrato(n, "Licença de chatbot e portal com e-SIC") for n in range(1, 6)])
    assert len(marcas(con)) == 10
    # o veredito do chatbot muda para nao_entra, e o e-SIC passa a ser evidência específica
    nova = (*termos({"termo": "chatbot", "veredito": "nao_entra"}, produto="atendimento"), *termos({"termo": "e-SIC"}))
    assert marca.recalcular(con, nova, lote=2) == {"publicacoes": 5, "marcas": 5, "fim": True, "proxima": None}
    assert {linha[1:] for linha in marcas(con)} == {("ouvidoria", "e-SIC", "especifico")}
    assert len(marcas(con)) == 5


def test_o_catalogo_de_verdade_marca_um_objeto_de_chatbot(con):
    """Com os termos do arquivo: a marca sai para os produtos cujo termo está escrito, com o termo e a evidência dele."""
    publicacao.gravar(con, [contrato(9, "Aquisição de merenda escolar para a rede municipal")])
    assert marcas(con) == []
    esperado = {(m["produto"], m["termo"], m["evidencia"])
                for m in marca.casar("Contratação de plataforma de chatbot", marca.termos())}
    publicacao.gravar(con, [contrato(8, "Contratação de plataforma de chatbot")])
    assert {linha[1:] for linha in marcas(con)} == esperado


def test_recalcular_marca_o_que_entrou_antes_da_marca_e_rodar_de_novo_nao_duplica(con, com_a_lista):
    publicacao.gravar_com_marca(con, [{**contrato(1, "Licença de chatbot"), "etapa": "compra"},
                                      contrato(2, "Portal da transparência com e-SIC"),
                                      {**contrato(3, "Ata de registro de preços de chatbots"), "etapa": "ata"},
                                      contrato(4, "Aquisição de merenda escolar")], marcar=False)
    assert marcas(con) == []
    assert marca.recalcular(con, lote=3) == {"publicacoes": 4, "marcas": 3, "fim": True, "proxima": None}
    primeira = marcas(con)
    assert sorted(linha[1] for linha in primeira) == ["atendimento", "atendimento", "ouvidoria"]  # compra, contrato e ata
    assert marca.recalcular(con, lote=3) == {"publicacoes": 4, "marcas": 3, "fim": True, "proxima": None}
    assert marcas(con) == primeira


def test_recalcular_para_no_teto_e_continua_da_chave_que_devolveu(con, com_a_lista):
    lista = [contrato(n, "Licença de chatbot") for n in range(1, 6)]
    publicacao.gravar_com_marca(con, lista, marcar=False)
    terceira = sorted((item["fonte"], item["chave_origem"]) for item in lista)[2]
    primeira = marca.recalcular(con, lote=2, maximo=3)
    assert primeira == {"publicacoes": 3, "marcas": 3, "fim": False, "proxima": list(terceira)}
    assert len(marcas(con)) == 3
    segunda = marca.recalcular(con, lote=2, depois_de=primeira["proxima"])
    assert segunda == {"publicacoes": 2, "marcas": 2, "fim": True, "proxima": None}
    assert len(marcas(con)) == 5
    assert marca.recalcular(con, tem_tempo=lambda: False) == {"publicacoes": 0, "marcas": 0, "fim": False,
                                                               "proxima": ["", ""]}
    assert len(marcas(con)) == 5


def test_recalcular_sem_o_catalogo_recusa_antes_de_apagar(con, com_a_lista, monkeypatch, tmp_path):
    publicacao.gravar(con, [contrato(1, "Licença de chatbot")])
    monkeypatch.setattr(config, "CATALOGO_PRODUTOS", tmp_path / "produtos.toml")
    with pytest.raises(config.ConfigError, match="nada foi apagado"):
        marca.recalcular(con)
    assert len(marcas(con)) == 1


def test_a_funcao_da_migracao_recalcula_as_marcas_com_o_dono(novo_banco_url, monkeypatch, com_a_lista):
    url = novo_banco_url()
    dono = db.conectar("venda", url)
    publicacao.gravar_com_marca(dono, [contrato(n, "Licença de chatbot") for n in range(1, 4)], marcar=False)
    dono.close()
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "carga-mapa-migracao")
    monkeypatch.setenv("CONTATO_INSTANCIA", "venda")
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", url)
    primeira = migracao.handler({"op": "recalcular_marcas", "maximo": 2})
    assert primeira["ok"] is True, primeira
    assert {c: primeira["resultado"][c] for c in ("publicacoes", "marcas", "fim")} == {
        "publicacoes": 2, "marcas": 2, "fim": False}
    segunda = migracao.handler({"op": "recalcular_marcas", "depois_de": primeira["resultado"]["proxima"]})
    assert (segunda["resultado"]["marcas"], segunda["resultado"]["fim"]) == (1, True)
    recusada = migracao.handler({"op": "recalcular_marcas", "depois_de": "pncp"})
    assert recusada["ok"] is False and "depois_de" in recusada["erro"]


def test_a_lambda_banco_grava_a_publicacao_e_o_laco_conta_a_falha_da_marca(na_banco, monkeypatch):
    nuvem = leitor.BancoLambda(InvocadorLocal(), FUNCAO_BANCO)
    assert nuvem.gravar_publicacoes([contrato(1, "Contratação de plataforma de chatbot")]) == 1
    assert nuvem.resumo_da_marca()["lotes_com_falha"] == 0 and nuvem.resumo_da_marca()["gravadas"] >= 1

    def quebra(cursor, publicacoes, agora, lista=None):
        raise RuntimeError("marca quebrada")

    monkeypatch.setattr(marca, "gravar", quebra)
    assert nuvem.gravar_publicacoes([contrato(2, "Chatbot"), contrato(3, "Merenda escolar")]) == 2  # a base segue
    resumo = nuvem.resumo_da_marca()
    assert resumo["ligada"] is True
    assert (resumo["lotes_com_falha"], resumo["publicacoes_sem_marca"]) == (1, 2)
    assert resumo["erro"] == "RuntimeError: marca quebrada"
    con = db.conectar("venda", na_banco)
    try:
        assert con.execute("SELECT COUNT(*) FROM publicacao").fetchone()[0] == 3
    finally:
        con.close()


def test_a_chave_desligada_manda_marcar_false_e_ligada_o_pedido_nao_muda(na_banco):
    ligado, desligado = InvocadorLocal(), InvocadorLocal()
    leitor.BancoLambda(ligado, FUNCAO_BANCO).gravar_publicacoes([contrato(1, "Contratação de plataforma de chatbot")])
    assert set(ligado.eventos[0]) == {"op", "publicacoes"}  # o pedido de sempre, que o pacote antigo da banco aceita
    nuvem = leitor.BancoLambda(desligado, FUNCAO_BANCO, marcar=False)
    assert nuvem.gravar_publicacoes([contrato(2, "Contratação de plataforma de chatbot")]) == 1
    assert desligado.eventos[0]["marcar"] is False
    assert nuvem.resumo_da_marca() == {"ligada": False, "gravadas": 0, "lotes_com_falha": 0,
                                       "publicacoes_sem_marca": 0, "erro": None}
    con = db.conectar("venda", na_banco)
    try:
        chaves = [linha[0] for linha in con.execute("SELECT chave_origem FROM contrato_potencial")]
    finally:
        con.close()
    assert chaves and set(chaves) == {contrato(1, "x")["chave_origem"]}


def test_a_chave_da_marca_esta_no_terraform_ligada_e_o_laco_le_do_ambiente():
    terraform = Path(__file__).resolve().parents[1] / "carga_mapa" / "terraform"
    laco_tf = (terraform / "laco.tf").read_text(encoding="utf-8")
    variaveis = (terraform / "variables.tf").read_text(encoding="utf-8")
    assert laco_tf.count('CARGA_GRAVA_MARCA = var.grava_marca ? "1" : "0"') == 1
    assert re.search(r'variable "grava_marca" \{[^}]*default\s*=\s*true', variaveis, re.DOTALL)
    assert laco.config_do_ambiente({}).grava_marca is True  # sem a variável a marca fica ligada
    assert laco.config_do_ambiente({"CARGA_GRAVA_MARCA": "1"}).grava_marca is True
    assert laco.config_do_ambiente({"CARGA_GRAVA_MARCA": "0"}).grava_marca is False


def test_o_resumo_da_rodada_traz_a_conta_da_marca_sem_virar_erro():
    class Banco:
        def resumo_da_marca(self):
            return {"ligada": True, "gravadas": 7, "lotes_com_falha": 1, "publicacoes_sem_marca": 100, "erro": "x"}

    linhas = []
    resultado = laco.rodar(laco.Config(modalidades=()), SimpleNamespace(pedidos=0), None, None,
                           datetime(2026, 12, 8, 16, 0), registrar=linhas.append, banco=Banco())
    assert resultado["marca"]["lotes_com_falha"] == 1 and resultado["erros"] == []
    assert json.loads(linhas[-1]) == {"laco": "pncp", "marca": resultado["marca"]}


def test_o_recalculo_so_das_copiadas_marca_a_compra_copiada_e_deixa_as_outras(con, com_a_lista, compra_copiada):
    """O recálculo só das copiadas marca a compra que a migração 0010 copiou e não refaz a marca de mais ninguém."""
    publicacao.gravar(con, [contrato(1, "Licença de chatbot")])
    velha = "2026-12-01T00:00:00-03:00"
    with db.escrever(con):
        con.execute("UPDATE contrato_potencial SET marcada_em = %s", (velha,))
    compra_copiada(con, "11111111000111-1-000001/2026", "Licença de chatbot")
    compra_copiada(con, "11111111000111-1-000002/2026", "Compra de papel")
    assert marca.recalcular(con, lote=1, so_copiadas=True) == {"publicacoes": 2, "marcas": 1, "fim": True,
                                                              "proxima": None}
    assert marcas(con) == [("00000000000001-2-000001/2026", "atendimento", "chatbot", "especifico"),
                           ("11111111000111-1-000001/2026", "atendimento", "chatbot", "especifico")]
    datas = {linha["chave_origem"]: linha["marcada_em"]
             for linha in con.execute("SELECT chave_origem, marcada_em FROM contrato_potencial")}
    assert datas["00000000000001-2-000001/2026"] == velha  # a marca do contrato não foi refeita
    assert datas["11111111000111-1-000001/2026"] != velha
    # rodar de novo não duplica nada
    assert marca.recalcular(con, so_copiadas=True)["marcas"] == 1 and len(marcas(con)) == 2


def test_a_funcao_da_migracao_recalcula_so_as_copiadas(novo_banco_url, monkeypatch, com_a_lista, compra_copiada):
    url = novo_banco_url()
    dono = db.conectar("venda", url)
    publicacao.gravar_com_marca(dono, [contrato(1, "Licença de chatbot")], marcar=False)
    compra_copiada(dono, "11111111000111-1-000001/2026", "Licença de chatbot")
    dono.close()
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "carga-mapa-migracao")
    monkeypatch.setenv("CONTATO_INSTANCIA", "venda")
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", url)
    so_copiadas = migracao.handler({"op": "recalcular_marcas", "so_copiadas": True})
    assert so_copiadas["ok"] is True, so_copiadas
    assert {c: so_copiadas["resultado"][c] for c in ("publicacoes", "marcas", "fim")} == {
        "publicacoes": 1, "marcas": 1, "fim": True}
    recusada = migracao.handler({"op": "recalcular_marcas", "so_copiadas": "sim"})
    assert recusada["ok"] is False and "so_copiadas" in recusada["erro"]


def test_a_publicacao_de_qualquer_fonte_recebe_a_marca_na_gravacao_no_leitor_e_no_recalculo(banco_url):
    """15/12/2026: a publicacao recebe contrato de qualquer fonte, e a marca de produto vale para todas. Nenhuma lista
    de fontes decide quem recebe a marca: com ela, o contrato entra na fila da leitura pelo modelo e na situação."""
    assert not hasattr(marca, "FONTES_COM_MARCA_DE_PRODUTO")
    con = db.conectar("venda", banco_url)

    def fontes_marcadas() -> list[str]:
        return sorted(linha[0] for linha in con.execute("SELECT fonte FROM contrato_potencial"))

    try:
        lista = termos({"termo": "ouvidoria"})
        hora = db.agora_iso()
        linhas = [{"fonte": fonte, "chave_origem": "C-1", "objeto": "Licença de sistema de ouvidoria"}
                  for fonte in ("pncp", "fonte_nova")]
        with db.escrever(con), con.cursor() as cursor:
            for linha in linhas:
                cursor.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, objeto, cancelada, lido_em, atualizado_em) "
                               "VALUES (%s, %s, 'contrato', %s, 0, %s, %s)", (linha["fonte"], "C-1", linha["objeto"], hora, hora))
            assert marca.gravar(cursor, linhas, hora, lista) == 2
        assert fontes_marcadas() == ["fonte_nova", "pncp"]
        # O leitor que grava na publicacao por comando próprio marca pelas chaves que acabou de gravar.
        with db.escrever(con):
            con.execute("DELETE FROM contrato_potencial")
        with db.escrever(con), con.cursor() as cursor:
            assert marca.marcar_as_gravadas(con, cursor, "fonte_nova", ["C-1", "C-que-nao-existe"], hora, lista) == {
                "marcas": 1, "erro_marca": None}
            assert marca.marcar_as_gravadas(con, cursor, "fonte_nova", [], hora, lista) == {"marcas": 0, "erro_marca": None}
        assert fontes_marcadas() == ["fonte_nova"]
        # A marca que falha devolve o erro e não desfaz o que o leitor gravou na mesma transação.
        with db.escrever(con), con.cursor() as cursor:
            cursor.execute("UPDATE publicacao SET orgao = 'ORGAO NOVO' WHERE fonte = 'fonte_nova'")
            falha = marca.marcar_as_gravadas(con, cursor, "fonte_nova", ["C-1"], hora, lista=object())
            assert falha["marcas"] == 0 and falha["erro_marca"].startswith("TypeError")
        assert con.execute("SELECT orgao FROM publicacao WHERE fonte = 'fonte_nova'").fetchone()[0] == "ORGAO NOVO"
        # O recálculo marca as duas fontes, e o depois_de com o nome de uma fonte começa a rodada nela.
        refeito = marca.recalcular(con, lista)
        assert (refeito["publicacoes"], refeito["marcas"]) == (2, 2)
        assert fontes_marcadas() == ["fonte_nova", "pncp"]
        da_fonte_em_diante = marca.recalcular(con, lista, depois_de=("pncp", ""))
        assert (da_fonte_em_diante["publicacoes"], da_fonte_em_diante["marcas"]) == (1, 1)
    finally:
        con.close()
