"""O pedido de não contato (desenho de 21/10, seções 9 e 12): o hash do endereço e o da pessoa barram o
envio nos dois bancos, antes de qualquer remetente."""
import hashlib

import pytest

from contato import db, envio, nao_contatar


def _porta(con, canal="email", endereco="Ana@Exemplo.mg.gov.br", pessoa=True):
    with db.escrever(con):
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3106200', 'Belo Horizonte', 'MG') ON CONFLICT DO NOTHING")
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES ('11111111000111', '3106200', 'camara', 'Camara Exemplo') ON CONFLICT DO NOTHING")
        if pessoa:
            con.execute(
                "INSERT INTO pessoa (id, ibge, nome, papel_publico, fonte) "
                "VALUES (1, '3106200', 'José  da Silva Exemplo', 'nao_eleito', 'tse_2024') ON CONFLICT DO NOTHING"
            )
            sql = "INSERT INTO porta (pessoa_id, canal, endereco, origem) VALUES (1, %s, %s, 'tse_2024') RETURNING id"
        else:
            sql = "INSERT INTO porta (cnpj_orgao, canal, endereco, origem) VALUES ('11111111000111', %s, %s, 'receita') RETURNING id"
        return int(con.execute(sql, (canal, nao_contatar.normalizar_endereco(endereco, canal))).fetchone()[0])


@pytest.mark.parametrize("instancia", ["venda", "partido"])
def test_endereco_em_nao_contatar_barra_o_envio(novo_banco_url, tmp_path, instancia):
    con = db.conectar(instancia, novo_banco_url())
    porta = _porta(con)
    nao_contatar.gravar(con, nao_contatar.chave_endereco("  ana@exemplo.MG.gov.br "), "endereco", "pediu_sair", canal="email")
    with pytest.raises(envio.NaoContatar):
        envio.registrar(con, porta_id=porta, passo="primeira", texto="Bom dia")
    assert con.execute("SELECT COUNT(*) FROM mensagem").fetchone()[0] == 0
    con.close()


def test_pessoa_em_nao_contatar_barra_qualquer_porta_dela(novo_banco_url, tmp_path):
    con = db.conectar("partido", novo_banco_url())
    porta = _porta(con, canal="instagram", endereco="@jose.exemplo")
    nao_contatar.gravar(con, nao_contatar.chave_pessoa("JOSE DA SILVA EXEMPLO", "3106200"), "pessoa", "pediu_apagar")
    with pytest.raises(envio.NaoContatar):
        envio.registrar(con, porta_id=porta, passo="primeira", texto="Oi")
    con.close()


def test_telefone_bloqueia_o_whatsapp_do_mesmo_numero(novo_banco_url, tmp_path):
    con = db.conectar("venda", novo_banco_url())
    porta = _porta(con, canal="whatsapp", endereco="+55 (31) 99999-0000", pessoa=False)
    nao_contatar.gravar(con, nao_contatar.chave_endereco("5531999990000", "telefone"), "endereco", "pediu_sair")
    assert nao_contatar.barrada(con, porta)
    con.close()


def test_porta_livre_passa_e_gravar_duas_vezes_nao_quebra(novo_banco_url, tmp_path):
    con = db.conectar("venda", novo_banco_url())
    porta = _porta(con, pessoa=False, endereco="atendimento@exemplo.mg.gov.br")
    chave = nao_contatar.chave_endereco("outra@exemplo.mg.gov.br")
    nao_contatar.gravar(con, chave, "endereco", "pediu_sair")
    nao_contatar.gravar(con, chave, "endereco", "pediu_sair")
    assert con.execute("SELECT COUNT(*) FROM nao_contatar").fetchone()[0] == 1
    assert envio.registrar(con, porta_id=porta, passo="primeira", texto="Bom dia") > 0
    con.close()


def test_a_chave_do_endereco_e_a_mesma_do_terminal():
    """printf '%s' 'ana@exemplo.mg.gov.br' | shasum -a 256 dá a mesma chave (docs/banco_de_dados.md)."""
    assert nao_contatar.chave_endereco(" Ana@Exemplo.mg.gov.br ") == hashlib.sha256(b"ana@exemplo.mg.gov.br").hexdigest()
    with pytest.raises(ValueError):
        nao_contatar.chave_endereco("   ")
