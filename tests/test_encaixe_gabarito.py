"""O encaixe do texto livre no Catálogo Federal contra o gabarito de 57 pedidos comuns de prefeitura (20/12/2026).

O catálogo do teste é o recorte real do catálogo inteiro (350.539 itens) que as consultas do gabarito devolvem, gravado em
tests/fixtures/catalogo_federal_recorte_do_gabarito.jsonl.gz por analises/gabarito_do_encaixe_no_catalogo.py --recorte. Como a ordem do
encaixe só usa a própria linha, o recorte dá o mesmo resultado do catálogo inteiro. Quando o encaixe mudar, o script mede de novo no
catálogo inteiro e regrava o recorte.

Os dois pedidos que o catálogo não tem como acertar:
1- "pintura de parede": o catálogo não tem serviço de pintura de parede ou de prédio. O mais perto, 13455 "OBRAS CIVIS - PEQUENAS OBRAS /
   PINTURA EM GERAL", só tem "pintura" depois da barra, empatado com uns dez serviços de pintura de veículo e de peça.
2- "fornecimento de alimentação escolar": nenhum serviço fala em alimentação escolar ou merenda, e os mais perto (3697 "FORNECIMENTO DE
   REFEICOES / LANCHES" e 5320 "REFEICOES INDUSTRIAIS") não têm nenhuma palavra do texto."""
import gzip
import json
from pathlib import Path

import pytest

from contato import db, encaixe_no_catalogo
from contato.lambdas import compras_banco
from tests.encaixe_gabarito_apoio import GABARITO, confere

RECORTE = Path(__file__).parent / "fixtures" / "catalogo_federal_recorte_do_gabarito.jsonl.gz"
SEM_ITEM_NO_CATALOGO = {"pintura de parede", "fornecimento de alimentação escolar"}
DO_CONFERENTE = 15   # os dez do conferente e os mesmos pedidos escritos do jeito de quem pede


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


def test_o_encaixe_acerta_o_gabarito_e_os_erros_do_conferente_viram_acerto_no_item_encaixado(con):
    no_item_ou_alternativa, no_item, errados = 0, 0, set()
    for n, (texto, tipo, padrao) in enumerate(GABARITO):
        acerto, acerto_no_item = confere(encaixe_no_catalogo.encaixar(con, texto), tipo, padrao)
        no_item_ou_alternativa += acerto
        no_item += acerto_no_item
        if not acerto:
            errados.add(texto)
        if n < DO_CONFERENTE:
            assert acerto_no_item, texto
    assert len(GABARITO) == 57
    assert errados <= SEM_ITEM_NO_CATALOGO
    assert no_item_ou_alternativa >= 55 and no_item >= 55
