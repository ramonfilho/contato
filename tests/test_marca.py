"""A marca de produto: os termos do catálogo, o casamento com o objeto e a gravação junto com a publicação
(migração 0008, 08/12/2026).

Os testes do casamento montam os termos na mão, para não depender dos vereditos do catálogo, que mudam quando o Ramon
confere. Os testes do catálogo leem o arquivo de verdade e conferem só a estrutura. O banco é o Postgres de teste.
"""
from __future__ import annotations

import pytest

from carga_mapa import permissoes
from contato import config, db, marca, publicacao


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
    assert all(bloco["quem_compra"] == ["camara"] and bloco.get("origem") for ident, bloco in todos.items() if ident in NOVOS)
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


def test_todo_termo_do_catalogo_e_valido_e_o_crm_e_o_repositorio_ficam_sem_termo():
    lista = marca.termos()
    assert lista == marca.ler_termos(config.produtos_da_captacao())
    com_termo = {termo.produto for termo in lista}
    assert com_termo <= set(config.produtos_da_captacao())
    assert not {"crm", "repositorio"} & com_termo
    assert {termo.veredito for termo in lista} == set(marca.VEREDITOS)
    assert {termo.evidencia for termo in lista} <= set(marca.EVIDENCIAS)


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
    assert "publicacao_produto" in permissoes.ESCRITA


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
    linhas = con.execute("SELECT chave_origem, produto, termo, evidencia, marcada_em FROM publicacao_produto "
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
    hora = con.execute("SELECT p.atualizado_em, m.marcada_em FROM publicacao p JOIN publicacao_produto m "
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


def test_a_marca_que_falha_desfaz_a_publicacao_do_mesmo_pedido(con, monkeypatch):
    def quebra(cursor, publicacoes, agora, lista=None):
        raise RuntimeError("marca quebrada")

    monkeypatch.setattr(marca, "gravar", quebra)
    with pytest.raises(RuntimeError, match="marca quebrada"):
        publicacao.gravar(con, [contrato(1, "Licença de chatbot")])
    assert con.execute("SELECT COUNT(*) AS n FROM publicacao").fetchone()["n"] == 0


def test_a_tabela_da_marca_recusa_marca_sem_publicacao_e_some_junto_com_ela(con, com_a_lista):
    with pytest.raises(db.IntegrityError):
        con.execute("INSERT INTO publicacao_produto (fonte, chave_origem, produto, termo, evidencia, marcada_em) "
                    "VALUES ('pncp', 'nao-existe', 'atendimento', 'chatbot', 'especifico', '2026-12-08T15:00:00-03:00')")
    publicacao.gravar(con, [contrato(1, "Licença de chatbot")])
    con.execute("DELETE FROM publicacao")
    assert marcas(con) == []


def test_recalcular_refaz_a_base_inteira_com_os_termos_de_agora(con, com_a_lista):
    publicacao.gravar(con, [contrato(n, "Licença de chatbot e portal com e-SIC") for n in range(1, 6)])
    assert len(marcas(con)) == 10
    # o veredito do chatbot muda para nao_entra, e o e-SIC passa a ser evidência específica
    nova = (*termos({"termo": "chatbot", "veredito": "nao_entra"}, produto="atendimento"), *termos({"termo": "e-SIC"}))
    assert marca.recalcular(con, nova, lote=2) == {"publicacoes": 5, "marcas": 5}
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
