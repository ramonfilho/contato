"""O resumo do Catálogo Federal que a busca do Novo pedido lê (migração 0049) acompanha o que a carga semanal grava.

Entrada: um catálogo de poucas linhas no banco de teste, gravado, mudado e retirado pelos comandos que a carga usa (INSERT, ON CONFLICT e UPDATE).
Saída: o item novo é achado, o texto velho deixa de achar, o inativo e o que saiu do arquivo somem, e o usuário restrito da nuvem consegue ler."""
import shutil

import pytest

from contato import acesso_do_piloto as acesso
from contato import db, encaixe_no_catalogo
from contato.lambdas import compras_banco
from tests.test_documentos_da_compra import como_compras_app  # noqa: F401 - a fixture do papel restrito da nuvem
from tests.test_pedido_pelo_catalogo import CHAVES, semear_catalogo


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    semear_catalogo(conexao)
    yield conexao
    conexao.close()


def _acha(con, texto):
    item = encaixe_no_catalogo.encaixar(con, texto)["item"]
    return item and item["codigo"]


def _resumidos(con):
    return [l["codigo"] for l in con.execute("SELECT codigo FROM item_ativo_do_catalogo ORDER BY codigo").fetchall()]


GRAVA = ("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, pdm_nome, grupo_codigo, grupo_nome, situacao, incluido_em) "
         "VALUES ('material', %s, %s, %s, 1, 'GRUPO', %s, '2026-12-24') "
         "ON CONFLICT (tipo, codigo) DO UPDATE SET descricao = excluded.descricao, pdm_nome = excluded.pdm_nome, situacao = excluded.situacao")


def test_o_resumo_acompanha_o_item_novo_o_mudado_o_inativo_e_o_que_saiu(con, request):
    assert _resumidos(con) == [1001, 1002, 1003, 2001]                              # o inativo da semente fica fora
    request.getfixturevalue("como_compras_app")                                    # a carga e a busca rodam com o usuário restrito
    con.execute(GRAVA, (3001, "BIOMBO, MATERIAL: AÇO", "BIOMBO", "ativo"))
    assert _acha(con, "biombo de aço") == 3001
    con.execute(GRAVA, (3001, "ARMÁRIO, MATERIAL: AÇO", "ARMÁRIO", "ativo"))
    assert _acha(con, "biombo") is None and _acha(con, "armário de aço") == 3001
    con.execute(GRAVA, (3001, "ARMÁRIO, MATERIAL: AÇO", "ARMÁRIO", "inativo"))
    assert _acha(con, "armário") is None and 3001 not in _resumidos(con)
    con.execute(GRAVA, (3001, "ARMÁRIO, MATERIAL: AÇO", "ARMÁRIO", "ativo"))
    con.execute("UPDATE item_do_catalogo_federal SET fora_do_arquivo_em = '2026-12-24' WHERE codigo IN (3001, 1003)")
    assert _acha(con, "armário") is None and _acha(con, "caneta") is None and _resumidos(con) == [1001, 1002, 2001]


def test_o_nome_comprido_cabe_e_o_mesmo_codigo_de_material_e_de_servico_nao_se_misturam(con):
    con.execute(GRAVA, (2001, "X" * 57 + " " + "PALAVRA " * 900, None, "ativo"))
    assert _acha(con, "palavra") == 2001 and encaixe_no_catalogo.encaixar(con, "limpeza predial")["item"]["tipo"] == "servico"


def test_a_busca_usa_o_indice_do_resumo_e_nao_le_a_tabela_grande_inteira(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    semear_catalogo(conexao, extra=20_000)
    conexao.execute("ANALYZE item_ativo_do_catalogo")
    planos = []

    class Espia:
        def execute(self, sql, parametros=None):
            if "achados" in sql:
                planos.append("\n".join(l[0] for l in conexao.execute("EXPLAIN " + sql, parametros).fetchall()))
            return conexao.execute(sql, parametros)
    assert encaixe_no_catalogo.encaixar(Espia(), "cadeira de madeira")["item"] is not None
    assert planos and all("item_ativo_do_catalogo_busca" in p and "Seq Scan on item_do_catalogo_federal" not in p for p in planos)
    conexao.close()


@pytest.mark.parametrize("falta", ["sem_a_0049", "vazio"])
def test_sem_o_resumo_a_busca_responde_igual_pelo_catalogo_inteiro(con, falta):
    """Na publicação o código troca antes de a migração rodar, e a 0049 pode falhar: o Novo pedido continua achando o item."""
    textos = ("resma de papel sulfite a4 branco", "papel toalha", "limpeza predial", "caneta azul", "papel carbono", "1001", "zzzzqq")
    com = [encaixe_no_catalogo.encaixar(con, t) for t in textos]
    if falta == "vazio":
        con.execute("DELETE FROM item_ativo_do_catalogo")
    else:
        con.execute("DROP TABLE item_ativo_do_catalogo, nome_do_item_no_catalogo CASCADE")
    assert not encaixe_no_catalogo.tem_o_resumo(con) and [encaixe_no_catalogo.encaixar(con, t) for t in textos] == com
    assert com[0]["item"]["codigo"] == 1001 and com[1]["confianca"] == "alta"          # a melhor linha vem primeiro, com qualquer plano da consulta


def test_entre_o_codigo_novo_e_a_migracao_o_item_aparece_e_o_pedido_diz_que_o_sistema_esta_sendo_atualizado(novo_banco_url, tmp_path):
    """O banco sem a migração 0056, com o código que grava a unidade: acha o item, e o pedido não grava pela metade nem perde a unidade sem dizer."""
    for arquivo in compras_banco.PASTA.glob("*.sql"):
        if int(arquivo.name[:4]) < 56:
            shutil.copy(arquivo, tmp_path / arquivo.name)
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=tmp_path)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    acesso.criar_usuario(conexao, prefeitura="contagem", email="saude@teste.invalid", nome="Saude", papel="secretaria", secretaria="saude", senha_clara=CHAVES["saude"])
    semear_catalogo(conexao)
    quem = acesso.autenticar(conexao, "saude@teste.invalid", CHAVES["saude"]).id
    executar = lambda op, **a: compras_banco.executar(conexao, op, a)  # noqa: E731
    assert executar("pedido.encaixar", textos=["caneta azul"])["encaixes"][0]["item"]["codigo"] == 1003
    item = {"tipo": "material", "codigo": 1003, "quantidade": 1, "texto": "caneta", "unidade": "caixa", "escolha": {"por": "pessoa", "para": "caneta"}}
    r = executar("pedido.abrir", usuario_id=quem, secretaria="saude", itens=[item], pagina="a1")
    assert r["aberto"] is False and "sendo atualizado, e nada foi gravado" in r["texto"]
    assert conexao.execute("SELECT count(*) AS n FROM processo").fetchone()["n"] == 0 and not conexao.in_transaction
    conexao.close()


def test_a_consulta_do_item_tem_limite_de_tempo_no_banco_e_ele_nao_fica_na_conexao(con, monkeypatch):
    vistos = []
    monkeypatch.setattr(encaixe_no_catalogo, "encaixar", lambda c, t: vistos.append(c.execute("SHOW statement_timeout").fetchone()[0]) or {})
    compras_banco.executar(con, "pedido.encaixar", {"textos": ["papel"]})
    assert vistos == ["2500ms"] and con.execute("SHOW statement_timeout").fetchone()[0] == "0"


def test_os_candidatos_do_modelo_saem_so_para_leitura_e_com_limite_de_tempo(con, monkeypatch):
    vistos = []
    monkeypatch.setattr(encaixe_no_catalogo, "para_o_modelo", lambda c, t, n: vistos.append(
        (c.execute("SHOW statement_timeout").fetchone()[0], c.execute("SHOW transaction_read_only").fetchone()[0], t, n)) or [])
    assert compras_banco.executar(con, "pedido.candidatos", {"texto": " papel ", "nomes": ["papel sulfite "]}) == {"itens": []}
    (limite, *resto), = vistos
    assert resto == ["on", "papel", []]      # a primeira escolha não espera pelos nomes do modelo barato
    assert 0 < int(limite.removesuffix("ms")) <= 1000 * (compras_banco.PRAZO_DOS_CANDIDATOS_S - compras_banco.PARA_FECHAR_OS_CANDIDATOS_S)
    assert con.execute("SHOW statement_timeout").fetchone()[0] == "0"


@pytest.mark.parametrize("argumentos", [{"texto": "papel"}, {"texto": "", "nomes": []}, {"texto": "papel", "nomes": ["x" * 81]}, {"texto": "papel", "nomes": ["a"] * 9},
                                        {"texto": "papel", "nomes": [], "outro": 1}])
def test_os_candidatos_recusam_entrada_fora_da_forma(con, argumentos):
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "pedido.candidatos", argumentos)
