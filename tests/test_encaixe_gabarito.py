"""O encaixe do texto livre no Catálogo Federal contra o gabarito de 57 pedidos e a lista separada de 44 (20/12/2026).

O catálogo do teste é o recorte real do catálogo inteiro (350.539 itens) que as consultas das duas listas devolvem, gravado em
tests/fixtures/catalogo_federal_recorte_do_gabarito.jsonl.gz por analises/gabarito_do_encaixe_no_catalogo.py --recorte. Como a ordem do
encaixe só usa a própria linha, o recorte dá o mesmo resultado do catálogo inteiro. Quando o encaixe mudar, o script mede de novo no
catálogo inteiro e regrava o recorte. Os números abaixo são o piso medido, e o teste falha quando o encaixe piora.

Os padrões conferem o item, e não só o nome do produto (segunda conferência, 20/12/2026). Os oito pedidos do gabarito que o encaixe ainda
erra, e por quê:
1- "pintura de parede" e "fornecimento de alimentação escolar": o catálogo não tem o serviço (13455 "PEQUENAS OBRAS / PINTURA EM GERAL" só
   tem "pintura" depois da barra, e nenhum serviço fala em alimentação escolar ou merenda).
2- "óleo diesel S10": o catálogo escreve "CONCENTRAÇÃO DE ENXOFRE 10 MG/KG" (461548), sem a palavra S10.
3- "gasolina para os veículos da frota", "resma de papel sulfite A4 para impressora", "amoxicilina 500mg", "paracetamol gotas" e "monitor 24
   polegadas": o nome do produto certo vem, mas a variante comum (automotiva, branca, sem associação, em gotas, de 24 POL) não está entre as
   cinco opções, porque o catálogo não diz qual variante se compra mais."""
import gzip
import json
from pathlib import Path

import pytest

from contato import db, encaixe_no_catalogo
from contato.lambdas import compras_banco
from tests.encaixe_gabarito_apoio import GABARITO, LISTA_SEPARADA, confere

RECORTE = Path(__file__).parent / "fixtures" / "catalogo_federal_recorte_do_gabarito.jsonl.gz"
ERROS_CONHECIDOS = {"pintura de parede", "fornecimento de alimentação escolar", "óleo diesel S10", "gasolina para os veículos da frota",
                    "resma de papel sulfite A4 para impressora", "amoxicilina 500mg", "paracetamol gotas", "monitor 24 polegadas"}


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    with gzip.open(RECORTE, "rt", encoding="utf-8") as arquivo:
        linhas = [json.loads(linha) for linha in arquivo]
    colunas = list(linhas[0])
    with conexao.cursor() as cur:
        cur.executemany(f"INSERT INTO item_do_catalogo_federal ({', '.join(colunas)}) VALUES ({', '.join(['%s'] * len(colunas))})",
                        [tuple(linha[c] for c in colunas) for linha in linhas])
    yield conexao
    conexao.close()


def _mede(con, casos):
    no_item_ou_alternativa, no_item, errados = 0, 0, set()
    for texto, tipo, padrao in casos:
        acerto, acerto_no_item = confere(encaixe_no_catalogo.encaixar(con, texto), tipo, padrao)
        no_item_ou_alternativa += acerto
        no_item += acerto_no_item
        if not acerto:
            errados.add(texto)
    return no_item_ou_alternativa, no_item, errados


def test_o_encaixe_nao_piora_no_gabarito_nem_na_lista_separada(con):
    assert len(GABARITO) == 57 and len(LISTA_SEPARADA) == 44
    certos, no_item, errados = _mede(con, GABARITO)
    assert errados <= ERROS_CONHECIDOS and certos >= 49 and no_item >= 44
    certos, no_item, _ = _mede(con, LISTA_SEPARADA)
    assert certos >= 40 and no_item >= 33


# Itens reais do Catálogo. Entre as primeiras palavras dos 14.576 nomes de material, só estas três se separam apenas pelo acento.
QUASE_IGUAIS = [
    (389340, "MAÇA, MATERIAL: PVC , PESO: 150 G, COMPRIMENTO: 45 CM, APLICAÇÃO: RECREAÇÃO", "MAÇA"),
    (607935, "MACA DE RESGATE, MATERIAL: POLIETILENO , TIPO: PRANCHA , TAMANHO: ADULTO M", "MACA DE RESGATE"),
    (256114, "MAÇÃ IN NATURA, ESPÉCIE: ARGENTINA", "MAÇÃ IN NATURA"),
    (332551, "MAÇÃ IN NATURA, TIPO: NACIONAL , ESPÉCIE: FUJI", "MAÇÃ IN NATURA"),
    (352306, "CÔCO SECO, APRESENTAÇÃO: SEM CASCA", "CÔCO SECO"),
    (900001, "CAMINHAO BASCULANTE, NOME: CAMINHAO BASCULANTE", "CAMINHAO BASCULANTE")]


def test_entre_palavras_que_so_o_acento_separa_vale_a_que_a_pessoa_escreveu(con):
    """Até 27/12/2026, "maçã" e "maca" eram encaixadas na MAÇA de PVC da ginástica."""
    for codigo, descricao, nome in QUASE_IGUAIS:
        con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, pdm_nome, grupo_codigo, grupo_nome, situacao, incluido_em) "
                    "VALUES ('material', %s, %s, %s, 1, 'GRUPO', 'ativo', '2026-12-27') ON CONFLICT DO NOTHING", (codigo, descricao, nome))
    acha = lambda texto: encaixe_no_catalogo.encaixar(con, texto)  # noqa: E731
    for texto, codigo in (("maçã", 256114), ("MAÇÃS", 256114), ("ma\u0063\u0327a\u0303", 256114), ("maçã nacional", 332551), ("maca", 607935), ("Macas", 607935), ("maca de resgate", 607935),
                          ("maça", 389340), ("coco", 352306), ("côco", 352306), ("caminhão basculante", 900001)):      # o nome sem acento nenhum continua valendo
        achado = acha(texto)
        assert (achado["item"]["codigo"], achado["confianca"]) == (codigo, "alta"), texto
    assert 389340 not in [i["codigo"] for i in acha("maçã")["alternativas"][:1]]


@pytest.mark.parametrize("texto, codigo", [
    ("maca fuji", 332551), ("MACA FUJI", 332551), ("maca nacional", 332551), ("maça argentina", 256114),              # nenhuma maca é fuji, e nenhuma maça é argentina
    ("maca de resgate", 607935), ("maca de resgate adulto", 607935), ("maca adulto", 607935), ("maça recreação", 389340),   # o resto do pedido confirma a que ela escreveu
    ("maca", 607935), ("maça", 389340), ("maçã de resgate", 256114)])                                                  # e quem pôs o acento quis a maçã
def test_a_palavra_escrita_sem_o_acento_vale_a_que_o_resto_do_pedido_confirma(con, texto, codigo):
    """Até 28/12/2026, "MACA FUJI" vinha com a maca de resgate já escolhida, sem aviso. A operação roda com o usuário do ar."""
    for codigo_do_item, descricao, nome in QUASE_IGUAIS:
        con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, pdm_nome, grupo_codigo, grupo_nome, situacao, incluido_em) "
                    "VALUES ('material', %s, %s, %s, 1, 'GRUPO', 'ativo', '2026-12-27') ON CONFLICT DO NOTHING", (codigo_do_item, descricao, nome))
    [achado] = compras_banco.executar(con, "pedido.encaixar", {"textos": [texto]})["encaixes"]
    assert achado["item"]["codigo"] == codigo
