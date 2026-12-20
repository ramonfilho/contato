"""A numeração das migrações do piloto de compras (20/12/2026): a 0031 é a do modelo de documento, já aplicada no banco do ar, e a 0032 é a do
cadastro de usuários pela tela. A sequência vai de 1 até a última sem salto nem repetição (as migrações seguintes entram sem mexer neste teste),
e um banco que já está na versão 31 recebe a 0032 primeiro."""
import shutil

from contato import db
from contato.lambdas import compras_banco


def test_a_sequencia_vai_de_1_a_ultima_sem_salto_nem_repeticao():
    numeros = [int(arquivo.name[:4]) for arquivo in compras_banco.PASTA.glob("*.sql")]
    assert len(numeros) >= 32 and sorted(numeros) == list(range(1, len(numeros) + 1))
    assert [n for n, _nome, _arquivo in db.listar_migracoes(compras_banco.PASTA)] == list(range(1, len(numeros) + 1))


def test_a_0031_e_a_do_modelo_e_a_0032_e_a_dos_usuarios():
    nomes = {int(n.name[:4]): n.name for n in compras_banco.PASTA.glob("*.sql")}
    assert nomes[31] == "0031_modelo_de_documento_de_contagem.sql"
    assert nomes[32] == "0032_cadastro_de_usuarios_pelo_central.sql"


def test_banco_na_versao_31_recebe_a_0032_primeiro(novo_banco_url, tmp_path):
    """O banco do ar está na 31 (a do modelo). A pasta de 1 a 31 leva um banco novo até lá, e a pasta inteira aplica a 0032 e as seguintes."""
    ate_31 = tmp_path / "ate_31"
    ate_31.mkdir()
    for arquivo in compras_banco.PASTA.glob("*.sql"):
        if int(arquivo.name[:4]) <= 31:
            shutil.copy(arquivo, ate_31 / arquivo.name)
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=ate_31)
    try:
        assert db.versao_atual(con) == 31
        aplicadas = db.migrar(con, compras_banco.PASTA)
        ultima = len(list(compras_banco.PASTA.glob("*.sql")))
        assert aplicadas == list(range(32, ultima + 1)) and db.versao_atual(con) == ultima
        assert db.migrar(con, compras_banco.PASTA) == []
    finally:
        con.close()
