"""O limite da função que aplica a mudança de estrutura do piloto e o do cliente que a chama (22/12/2026): a mudança do pedido em texto
livre regrava o catálogo e foi estimada em 50 a 125 s no ar, então a função aguenta 900 s e o cliente da publicação espera 930 s,
sempre mais que a função, para o cliente nunca desistir antes dela."""
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _limite_da_funcao():
    texto = (RAIZ / "carga_mapa/terraform/compras_funcoes.tf").read_text()
    bloco = texto.split('resource "aws_lambda_function" "compras_migracao" {')[1].split("\n}\n")[0]
    return int(re.search(r"^\s*timeout\s*=\s*(\d+)\s*$", bloco, re.M).group(1))


def _limite_do_cliente():
    texto = (RAIZ / ".github/workflows/publica.yml").read_text()
    passo = texto.split("- name: migração do banco do piloto de compras")[1].split("\n      - name:")[0]
    return int(re.search(r"--cli-read-timeout\s+(\d+)", passo).group(1))


def test_a_funcao_aguenta_900_s_e_o_cliente_espera_930_s():
    assert _limite_da_funcao() == 900
    assert _limite_do_cliente() == 930


def test_o_cliente_espera_mais_que_a_funcao():
    assert _limite_do_cliente() > _limite_da_funcao()
