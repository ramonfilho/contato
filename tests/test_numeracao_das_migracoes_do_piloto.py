"""A numeração das migrações do piloto de compras (20/12/2026): de 1 à última, sem salto nem repetição, e nenhuma que já está na main muda.

Desde 27/12/2026 o pacote que traz uma migração nova não mexe neste teste: ele usa o número seguinte ao último da main, e a conta se faz sozinha. O banco do ar não lê de novo a
migração que já aplicou. Por isso a que já entrou não se edita, e o que faltar nela vai numa nova."""
import shutil

from contato import db
from contato.lambdas import compras_banco
from tests import migracoes_reservadas
from tests.test_o_que_existe import BASE, RAIZ, _git

JA_ENTRARAM = 68   # as dez últimas entraram juntas em 27/12/2026, antes dos pacotes que as usam. É um piso: não precisa subir a cada migração


def _numeros() -> list[int]:
    return sorted([int(arquivo.name[:4]) for arquivo in compras_banco.PASTA.glob("*.sql")] + migracoes_reservadas.faltam())  # a reservada entra com a PR dela


def test_a_sequencia_vai_de_1_a_ultima_sem_salto_nem_repeticao():
    numeros = _numeros()
    assert numeros == list(range(1, len(numeros) + 1)) and len(numeros) >= JA_ENTRARAM
    assert [n for n, _nome, _arquivo in db.listar_migracoes(compras_banco.PASTA)] == numeros


def test_a_migracao_que_ja_esta_na_main_nao_muda():
    saida = _git(RAIZ, "merge-base", BASE, "HEAD")
    if saida is None:
        return   # a cópia veio sem a main (a prova das telas baixa um commit só), e a suíte confere
    mudadas = _git(RAIZ, "diff", "--name-status", "--no-renames", "--diff-filter=MD", saida.strip(), "--", str(compras_banco.PASTA))
    assert not mudadas, f"o banco do ar já aplicou estas migrações e não as lê de novo. Deixe-as como na main e ponha a mudança numa nova, com o número seguinte:\n{mudadas}"


def test_a_0031_e_a_do_modelo_e_a_0032_e_a_dos_usuarios():
    nomes = {int(n.name[:4]): n.name for n in compras_banco.PASTA.glob("*.sql")}
    assert nomes[31] == "0031_modelo_de_documento_de_contagem.sql"
    assert nomes[32] == "0032_cadastro_de_usuarios_pelo_central.sql"
    assert nomes[33] == "0033_orgaos_de_estado_e_uniao_fora_com_confirmacao_pendente.sql"
    assert nomes[34] == "0034_palavras_do_objeto_guardadas_na_compra.sql"


def test_banco_na_versao_31_so_recebe_da_0032_em_diante(novo_banco_url, tmp_path):
    """A pasta de 1 a 31 leva um banco novo até a 31, e a pasta inteira aplica só da 0032 em diante."""
    ate_31 = tmp_path / "ate_31"
    ate_31.mkdir()
    for arquivo in compras_banco.PASTA.glob("*.sql"):
        if int(arquivo.name[:4]) <= 31:
            shutil.copy(arquivo, ate_31 / arquivo.name)
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=ate_31)
    try:
        assert db.versao_atual(con) == 31
        assert db.migrar(con, compras_banco.PASTA) == _numeros()[31:] and db.versao_atual(con) == len(_numeros())
        assert db.migrar(con, compras_banco.PASTA) == []
    finally:
        con.close()
