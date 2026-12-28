"""A palavra com letra errada vira a que existe, antes de a busca e a IA lerem o pedido (contato/palavra_certa.py).

Prova no banco: 20 pedidos escritos com erro saem certos, 20 certos saem como entraram, e a página diz o que procurou."""
import pytest

from contato import db, palavra_certa, parecidas_na_busca, tela_do_piloto as tela
from contato import tela_compras_parecidas as parecidas
from contato.lambdas import compras_banco
from tests.test_documentos_da_compra import como_compras_app  # noqa: F401 - a fixture do papel restrito da nuvem
from tests.test_parecidas_na_busca import CASCATA

TITULOS = ("Aquisição de postes de concreto", "Posto de saúde", "Aquisição de cadeira de rodas", "Câmera de vigilância", "Câmeras e gravadores", "Transporte por ônibus escolar", "Pavimentação com asfalto",
           "Aquisição de medicamento", "Seringa descartável", "Merenda para a escola", "Alimentação escolar", "Uniforme escolar", "Aquisição de computador e impressora", "Tijolo e cimento", "Locação de ambulância")
ITENS = ("Geladeira", "Luva cirúrgica", "Papel sulfite", "Pneu automóvel", "Vassoura", "Detergente", "Ventilador", "Extintor incêndio", "Televisão", "Escavadeira", "Lixeira", "Merenda escolar", "Quiosque", "Poste de madeira")
COM_ERRO = {"posted de concreto": "poste de concreto", "cadera de rodas": "cadeira de rodas", "onibos escolar": "ônibus escolar", "asfauto": "asfalto", "medicameto": "medicamento",
            "seringua descartavel": "seringa descartavel", "merenda escolra": "merenda escolar", "uniformi": "uniforme", "computadro": "computador", "impresora": "impressora", "tijollo": "tijolo",
            "cimeto": "cimento", "ambulansia": "ambulância", "GELADERA": "GELADEIRA", "Jeladeira": "Geladeira", "luva sirurgica": "luva cirúrgica", "papel sufite": "papel sulfite", "pneo": "pneu",
            "escavadera": "escavadeira", "televizao": "televisão"}
CERTAS = ("poste de concreto", "posto de saude", "câmeras", "cadeiras de rodas", "onibus", "asfalto", "medicamentos", "seringas", "escolas", "uniformes", "computadores", "tijolos", "ambulancia", "geladeiras",
          "cuidador de idosos", "pneus", "lixeiras", "quiosques", "kombi", "cap-50/70 e papel A4")


@pytest.fixture
def con(banco_url):
    c = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield c
    c.close()


@pytest.fixture
def com_palavras(con):
    for n, titulo in enumerate(TITULOS, 1):
        con.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, ano_da_compra, objeto, origem, lido_em, atualizado_em) VALUES (%s, '18715508000131', 2026, %s, 'contagem', now(), now())", (f"18715508000131-1-{n:06}/2026", titulo))
    for nome in ITENS:
        con.execute("INSERT INTO nome_do_item_no_catalogo (nome, origem, busca) VALUES (%s, '', to_tsvector('portuguese', normaliza_busca(%s)))", (nome, nome))
    return con


def test_vinte_palavras_com_erro_saem_certas(com_palavras):
    assert {errada: palavra_certa.corrigir(com_palavras, errada)["texto"] for errada in COM_ERRO} == COM_ERRO and len(COM_ERRO) == 20


def test_com_o_usuario_do_ar_a_palavra_tambem_sai_certa(com_palavras, request):
    request.getfixturevalue("como_compras_app")
    assert palavra_certa.corrigir(com_palavras, "posted de concreto") == {"texto": "poste de concreto", "trocas": {"posted": "poste"}}


def test_vinte_palavras_certas_saem_como_entraram(com_palavras, monkeypatch):
    monkeypatch.setattr(palavra_certa, "_do_pacote", frozenset)          # nem com o banco sozinho decidindo a palavra que existe é trocada
    com_palavras.execute("INSERT INTO nome_do_item_no_catalogo (nome, origem, busca) SELECT n, '', to_tsvector('portuguese', n) FROM unnest(ARRAY['cuidador', 'cuidados', 'idosos', 'kombi', 'zumbi']) n")
    assert len(CERTAS) == 20
    for certa in CERTAS:
        assert palavra_certa.corrigir(com_palavras, certa) == {"texto": certa, "trocas": {}}, certa


def test_fica_como_foi_escrita_a_que_esta_longe_a_curta_e_o_codigo(com_palavras):
    # em palavra de até 7 letras vale 1 letra de diferença: "colxao" está a duas de colchão
    com_palavras.execute("INSERT INTO nome_do_item_no_catalogo (nome, origem, busca) VALUES ('Colchão', '', to_tsvector('portuguese', 'colchao'))")
    for texto in ("colxao", "pos", "pneo12", "PED-2026-3D8EE7", "xilofone"):
        assert palavra_certa.corrigir(com_palavras, texto)["texto"] == texto


def test_a_palavra_do_pacote_nao_vai_ao_banco():
    class Fonte:
        idas: list[str] = []

        def texto_certo(self, _usuario, texto):
            self.idas.append(texto)
            return texto.replace("posted", "poste")
    fonte = Fonte()
    assert parecidas.texto_certo(fonte, 1, "aquisição de postes de concreto") == "aquisição de postes de concreto" and fonte.idas == []
    assert parecidas.texto_certo(fonte, 1, "posted de concreto") == "poste de concreto" and fonte.idas == ["posted de concreto"]


def test_sem_o_banco_vale_o_que_a_pessoa_escreveu():
    def caiu(*_a, **_k):
        raise tela.FonteIndisponivel("fora do ar")
    fonte = tela.fonte_direta(None)
    fonte._chamar = caiu
    assert fonte.texto_certo(1, "posted de concreto") == "posted de concreto"


def test_a_busca_diz_o_que_procurou_e_as_duas_partes_leem_o_mesmo_texto(monkeypatch):
    lidos = []

    class Fonte:
        def texto_certo(self, _usuario, _texto):
            return "poste de concreto"

        def respostas_guardadas(self, _usuario):
            return None

        def tres_compras(self, _usuario, _tipo, objeto, *_a, **_k):
            lidos.append(objeto)
            return {"compras": [], "relacoes": {}, "medida": {}, "modelo_disse": "nenhuma"}
    monkeypatch.setenv(parecidas.VARIAVEL_FUNCAO_DE_FORA, "funcao-de-fora")
    monkeypatch.setattr(tela, "adiantar_os_nomes", lambda objeto, _fonte=None: lidos.append(objeto))
    monkeypatch.setattr(parecidas, "buscar_de_fora", lambda objeto, *_a, **_k: lidos.append(objeto) or {"situacao": "ok", "compras": [], "so_proximas": False})
    corpo = {parte: parecidas_na_busca.atender(tela, {"texto": "posted de concreto", "parte": parte, "pedaco": "1"}, Fonte(), 1, lambda: CASCATA, "")["body"] for parte in ("contagem", "fora")}
    assert set(lidos) == {"poste de concreto"} and len(lidos) == 3
    assert "Procurando por <strong>poste de concreto</strong>." in corpo["contagem"] and "Procurando por" not in corpo["fora"]


def test_a_pagina_do_pedido_tambem_diz_o_que_procurou():
    p = {"tipo": "estudo_tecnico", "processo": {"id": 1, "secretaria": None}, "estado": {"situacao": "perguntar", "motivo": None, "escolha": None}}
    pg = parecidas._Pagina("", "segredo", 1, {"token": "t"}, p, "posted de concreto", None)
    lista = {"compras": [], "relacoes": {}, "modelo_disse": "nenhuma", "sugerida": None}
    assert "Procurando por" not in pg.corpo_da_lista(lista, False)
    pg.corrige = lambda texto: texto.replace("posted", "poste")
    assert '<p class="ajuda">Procurando por <strong>poste de concreto</strong>.</p>' in pg.corpo_da_lista(lista, False) and pg.texto == "posted de concreto"
