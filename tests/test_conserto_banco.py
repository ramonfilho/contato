"""O conserto de 23/10 à tarde (docs/revisao_banco/03_o_que_mudou.md, seção 6): oportunidade por órgão e
produto, várias respostas na mesma conversa sem envio duplicado, o aquecimento do Instagram, a resposta
solta apagada junto com a pessoa, o Message-ID da resposta, o fuso único e o comando de quem pediu para sair."""

import pytest

from contato import config, db


def test_catalogo_de_produtos_tem_os_12_ativos_e_a_transitolandia_fica_escrita_e_inativa():
    """Em 07/12/2026 a Transitolândia saiu do catálogo por enquanto: o bloco fica no arquivo com ativo = false."""
    produtos = config.produtos()
    assert len(produtos) == 12
    assert {"atendimento", "camara", "rpps", "central_voz"} <= set(produtos)
    assert all(config.PADRAO_PRODUTO.match(ident) for ident in produtos)
    assert "transitolandia" not in produtos
    assert "transitolandia" not in config.produtos_com_trava()
    inteiro = config.produtos(com_inativos=True)
    assert set(inteiro) - set(produtos) == {"transitolandia"}
    assert inteiro["transitolandia"]["ativo"] is False


def test_ativo_que_nao_e_verdadeiro_nem_falso_e_recusado_na_leitura(tmp_path):
    arquivo = tmp_path / "produtos.toml"
    arquivo.write_text('[produtos.camara]\nnome = "Câmara"\nativo = "nao"\n', encoding="utf-8")
    with pytest.raises(config.ConfigError, match="ativo"):
        config.produtos(arquivo)


def test_todo_produto_do_catalogo_diz_que_o_curso_de_treinamento_vem_dentro_da_implantacao():
    """O curso fica dentro da implantação de cada produto, com a mesma frase nos 13 blocos do arquivo (os 12 ativos e
    o inativo), e não vira produto à parte."""
    frase = "Cada sistema já vem com o curso de treinamento de como usar, dentro da implantação."
    produtos = config.produtos(com_inativos=True)
    assert len(produtos) == 13
    assert {ident: item.get("implantacao") for ident, item in produtos.items()} == dict.fromkeys(produtos, frase)
    assert not [ident for ident in produtos if "curso" in ident or "treinamento" in ident]


def test_toda_data_sai_no_fuso_de_brasilia():
    agora = db.agora_iso()
    assert agora.endswith("-03:00") and len(agora) == 25


