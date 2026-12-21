"""O encaixe do texto livre no Catálogo Federal contra o gabarito de 57 pedidos e a lista separada de 44 (20/12/2026).

O catálogo do teste é o recorte real do catálogo inteiro (350.539 itens) que as consultas das duas listas devolvem, gravado em
tests/fixtures/catalogo_federal_recorte_do_gabarito.jsonl.gz por analises/gabarito_do_encaixe_no_catalogo.py --recorte. Como a ordem do
encaixe só usa a própria linha, o recorte dá o mesmo resultado do catálogo inteiro. Quando o encaixe mudar, o script mede de novo no
catálogo inteiro e regrava o recorte. Os números abaixo são o piso medido, e o teste falha quando o encaixe piora.

Os padrões conferem o item, e não só o nome do produto (segunda conferência, 20/12/2026). Os seis pedidos do gabarito que o encaixe ainda
erra, e por quê (em 21/12/2026 a amoxicilina saiu da lista, com o número e a unidade escritos do mesmo jeito dos dois lados, migração 0036,
e a resma de sulfite também, porque a tela passou de cinco para dez opções, as mesmas dez que o modelo recebe):
1- "pintura de parede" e "fornecimento de alimentação escolar": o catálogo não tem o serviço (13455 "PEQUENAS OBRAS / PINTURA EM GERAL" só
   tem "pintura" depois da barra, e nenhum serviço fala em alimentação escolar ou merenda).
2- "óleo diesel S10": o catálogo escreve "CONCENTRAÇÃO DE ENXOFRE 10 MG/KG" (461548), sem a palavra S10.
3- "gasolina para os veículos da frota", "paracetamol gotas" e "monitor 24 polegadas": o nome do produto certo vem, mas a variante comum
   (automotiva, em gotas, de 24 POL) não está entre as dez opções, porque o catálogo não diz qual variante se compra mais."""
import gzip
import json
from pathlib import Path

import pytest

from contato import db, encaixe_no_catalogo
from contato.lambdas import compras_banco
from tests.encaixe_gabarito_apoio import GABARITO, LISTA_SEPARADA, confere

RECORTE = Path(__file__).parent / "fixtures" / "catalogo_federal_recorte_do_gabarito.jsonl.gz"
ERROS_CONHECIDOS = {"pintura de parede", "fornecimento de alimentação escolar", "óleo diesel S10", "gasolina para os veículos da frota",
                    "paracetamol gotas", "monitor 24 polegadas"}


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
    assert errados <= ERROS_CONHECIDOS and certos >= 51 and no_item >= 45
    certos, no_item, _ = _mede(con, LISTA_SEPARADA)
    assert certos >= 40 and no_item >= 33
