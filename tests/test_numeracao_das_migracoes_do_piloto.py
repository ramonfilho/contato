"""A numeração das migrações do piloto de compras (20/12/2026): a 0031 é a do modelo de documento, já aplicada no banco do ar, e a 0032 é a do
cadastro de usuários pela tela. A sequência vai de 1 a 56 sem salto nem repetição (a 0033 é a da lista de órgãos e a 0034 é a das palavras do objeto guardadas na compra a 0035 a dos itens do pedido, a 0036 a das secretarias e dos fundos de Contagem a 0037 a que apaga só dado de teste, a 0038 a dos vetores de sentido das compras a 0039 a da causa dada pelo modelo nas decisões dos
tribunais a 0040 a da esfera e dos tipos das normas a 0041 a do catálogo das normas a 0042 a das versões e das citadas das normas a 0043 a dos rótulos do modelo forte a 0044 a da compra parecida que o servidor escolheu a 0045 a dos rótulos das decisões de texto completado a 0046 a da conferência dos números da página escaneada a 0047 a que apaga só decisão de teste a 0048 a do código repetido no pedido a 0049 a do resumo do catálogo a 0050 a do índice das palavras sem fila e a 0051 a de quem abriu o processo), e um banco que já está na versão 31 só recebe da 0032 à 0051."""
import shutil

from contato import db
from contato.lambdas import compras_banco
from tests import migracoes_reservadas


def test_a_sequencia_vai_de_1_a_68_sem_salto_nem_repeticao():
    numeros = [int(arquivo.name[:4]) for arquivo in compras_banco.PASTA.glob("*.sql")] + migracoes_reservadas.faltam()  # a reservada entra com a PR dela
    assert sorted(numeros) == list(range(1, 69))
    assert [n for n, _nome, _arquivo in db.listar_migracoes(compras_banco.PASTA)] == list(range(1, 69))


def test_a_0031_e_a_do_modelo_e_a_0032_e_a_dos_usuarios():
    nomes = {int(n.name[:4]): n.name for n in compras_banco.PASTA.glob("*.sql")}
    assert nomes[31] == "0031_modelo_de_documento_de_contagem.sql"
    assert nomes[32] == "0032_cadastro_de_usuarios_pelo_central.sql"
    assert nomes[33] == "0033_orgaos_de_estado_e_uniao_fora_com_confirmacao_pendente.sql"
    assert nomes[34] == "0034_palavras_do_objeto_guardadas_na_compra.sql"


def test_banco_na_versao_31_so_recebe_da_0032_a_0068(novo_banco_url, tmp_path):
    """O banco do ar está na 31 (a do modelo). A pasta de 1 a 31 leva um banco novo até lá, e a pasta de 1 a 68 aplica só da 0032 à 0068."""
    ate_31 = tmp_path / "ate_31"
    ate_31.mkdir()
    for arquivo in compras_banco.PASTA.glob("*.sql"):
        if int(arquivo.name[:4]) <= 31:
            shutil.copy(arquivo, ate_31 / arquivo.name)
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=ate_31)
    try:
        assert db.versao_atual(con) == 31
        aplicadas = db.migrar(con, compras_banco.PASTA)
        assert aplicadas == [32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68] and db.versao_atual(con) == 68
        assert db.migrar(con, compras_banco.PASTA) == []
    finally:
        con.close()
