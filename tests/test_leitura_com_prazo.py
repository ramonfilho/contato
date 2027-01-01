"""A busca do item no banco lê menos, responde o mesmo e tem prazo (contato/leitura_com_prazo.py, contato/encaixe_no_catalogo.py e contato/compras_por_item.py)."""
import time

import psycopg
import pytest

from contato import compras_por_item as compras
from contato import encaixe_no_catalogo as encaixe
from contato.lambdas import compras_banco
from tests.test_compras_por_item import BIC, carregar
from tests.test_pedido_pelo_catalogo import con  # noqa: F401 - a fixture

NOMES = ["papel sulfite", "papel toalha", "caneta esferográfica", "serviço limpeza predial"]
TETO_S = compras_banco.PRAZO_DOS_CANDIDATOS_S + 1      # a máquina dos testes cheia atrasa o relógio. Sem o prazo, a consulta presa levava 7,5 s


@pytest.fixture
def banco(con, tmp_path):  # noqa: F811
    carregar(con, tmp_path, BIC)
    return con


def _dorme(con, *_):  # noqa: F811
    con.execute("SELECT pg_sleep(20)")


def _candidatos(banco, texto, nomes=()):
    inicio = time.perf_counter()
    return compras_banco.executar(banco, "pedido.candidatos", {"texto": texto, "nomes": list(nomes)}), time.perf_counter() - inicio


def test_no_tempo_a_resposta_e_a_mesma_de_quem_nao_tem_prazo(banco):
    for texto in ("bic cristal", "papel", "faxina das escolas", "1001"):
        assert _candidatos(banco, texto, NOMES)[0] == {"itens": compras.finalistas(banco, texto, NOMES)}


def test_quando_a_busca_demora_ficam_os_itens_que_as_compras_ja_trouxeram(banco, monkeypatch, capsys):
    monkeypatch.setattr(encaixe, "_em_ordem", _dorme)
    resposta, tempo = _candidatos(banco, "bic cristal")
    primeiro = resposta["itens"][0]
    assert resposta["cortada"] is True and tempo < TETO_S
    assert (primeiro["codigo"], primeiro["descricao"], primeiro["orgaos"]) == (1003, "CANETA ESFEROGRAFICA AZUL", 2)      # a contagem ainda cabe no que ficou para o fim
    registro = capsys.readouterr().out
    assert "candidatos-cortados" in registro and "cristal" not in registro
    assert banco.execute("SHOW statement_timeout").fetchone()[0] == "0" and not banco.in_transaction


def test_o_nome_que_demora_nao_leva_os_que_a_busca_ja_achou(banco, monkeypatch):
    de_verdade = encaixe._do_nome
    monkeypatch.setattr(encaixe, "_do_nome", lambda con, nome, *resto: _dorme(con) if nome.startswith("serviço") else de_verdade(con, nome, *resto))
    monkeypatch.setattr(compras, "familias_dos_textos", lambda *_: {(False, "PAPEL TOALHA INTERFOLHA"): 1.0, (True, "SERVICO DE LIMPEZA PREDIAL"): .5})
    resposta, tempo = _candidatos(banco, "helicóptero")
    assert [i["codigo"] for i in resposta["itens"]] == [1002, 1001] and resposta["cortada"] and tempo < TETO_S
    assert all(i["descricao"] and i["classe"] == "" for i in resposta["itens"])


def test_a_primeira_leitura_que_nao_volta_da_lista_vazia_e_nao_erro(banco):
    """A tabela das compras presa por outra conexão, e não uma função trocada: é o Postgres que cancela a consulta."""
    with psycopg.connect(banco.info.dsn) as outra:
        outra.execute("LOCK TABLE compra_do_item IN ACCESS EXCLUSIVE MODE")
        resposta, tempo = _candidatos(banco, "bic cristal")
    assert resposta == {"itens": [], "cortada": True} and tempo < TETO_S
    assert _candidatos(banco, "bic cristal")[0]["itens"][0]["codigo"] == 1003      # a conexão segue boa para o próximo pedido


def _semear_repetidos(con):  # noqa: F811
    """Muitos itens com o mesmo nome e as mesmas palavras, que é onde a busca deixa de fora quem não pode ganhar, e serviços em que a palavra só aparece depois da segunda parte."""
    con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, pdm_nome, classe_nome, grupo_codigo, grupo_nome, situacao, incluido_em) "
                "SELECT 'material', 5000 + g, 'PAPEL ' || (ARRAY['KRAFT','CREPOM','VEGETAL'])[1 + g % 3] || ', COR: ' || (ARRAY['AZUL','BRANCO'])[1 + g % 2] || repeat(', MEDIDA', g % 5), "
                "'PAPEL ' || (ARRAY['KRAFT','CREPOM','VEGETAL'])[1 + g % 3], 'PAPELARIA', 1, 'GRUPO', 'ativo', '2027-01-01' FROM generate_series(1, 300) AS g")
    con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, classe_nome, grupo_codigo, grupo_nome, situacao, incluido_em) SELECT 'servico', 7000 + n, d, 'SERVICOS', 1, 'GRUPO', 'ativo', "
                "'2027-01-01' FROM unnest(ARRAY['MANUTENCAO - PREDIAL - LIMPEZA DE PAPEL', 'LIMPEZA / CAPINA', 'LIMPEZA - RUA', 'MANUTENCAO DE LIMPEZA']) WITH ORDINALITY AS s(d, n)")


def test_o_que_a_busca_deixa_de_ler_nao_muda_item_nem_ordem(banco, monkeypatch):
    """O catálogo lido inteiro, sem atalho, é a conta de antes. A busca pelo resumo tem de dar os mesmos itens, na mesma ordem e com os mesmos textos."""
    _semear_repetidos(banco)
    textos = ("papel azul", "papel crepom branco", "limpeza", "serviço de limpeza de papel", "manutenção predial", "papel vegetal medida")
    pelo_resumo = [(encaixe.para_o_modelo(banco, t, NOMES), encaixe.encaixar(banco, t)) for t in textos]
    monkeypatch.setattr(encaixe, "tem_o_resumo", lambda _: False)
    assert pelo_resumo == [(encaixe.para_o_modelo(banco, t, NOMES), encaixe.encaixar(banco, t)) for t in textos]
    assert all(len(itens) > 20 for itens, _ in pelo_resumo[:2])


def test_as_buscas_dos_nomes_nao_trazem_descricao_e_ela_e_lida_uma_vez_por_item(banco):
    lidas = []

    class Espia:
        def execute(self, sql, parametros=None):
            linhas = banco.execute(sql, parametros).fetchall()
            lidas.extend((l["tipo"], l["codigo"]) for l in linhas if "descricao" in l.keys() and l["descricao"])      # noqa: SIM118 - a linha do banco anda pelos valores
            return banco.execute(sql, parametros)
    _semear_repetidos(banco)
    itens = encaixe.para_o_modelo(Espia(), "helicóptero", ["papel kraft", "papel crepom", "papel vegetal"])
    assert len(itens) > 20 and sorted(lidas) == sorted((i["tipo"], i["codigo"]) for i in itens)
