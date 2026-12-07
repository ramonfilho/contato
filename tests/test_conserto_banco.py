"""O conserto de 23/10 à tarde (docs/revisao_banco/03_o_que_mudou.md, seção 6): oportunidade por órgão e
produto, várias respostas na mesma conversa sem envio duplicado, o aquecimento do Instagram, a resposta
solta apagada junto com a pessoa, o Message-ID da resposta, o fuso único e o comando de quem pediu para sair."""

import pytest

from contato import config, db, envio, instagram, nao_contatar, oportunidade


def _base(con, pessoa=True):
    with db.escrever(con):
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3106200', 'Belo Horizonte', 'MG')")
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES ('11111111000111', '3106200', 'prefeitura', 'Prefeitura Exemplo')")
        con.execute("INSERT INTO conta_envio (id, canal, identificador) VALUES (1, 'email', 'vendas@exemplo.com.br')")
        con.execute("INSERT INTO conta_envio (id, canal, identificador) VALUES (2, 'instagram', 'exemplo.oficial')")
        if pessoa:
            con.execute(
                "INSERT INTO pessoa (id, cnpj_orgao, nome, papel_publico, fonte) "
                "VALUES (7, '11111111000111', 'Ana Exemplo', 'secretario', 'dom_amm')"
            )
            con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (1, 7, 'email', 'ana@exemplo.mg.gov.br', 'dom_amm')")


@pytest.fixture
def venda(novo_banco_url, tmp_path):
    con = db.conectar("venda", novo_banco_url())
    _base(con)
    yield con
    con.close()


def test_oportunidade_e_por_orgao_e_produto(venda):
    with db.escrever(venda):
        for produto in ("atendimento", "central_voz"):
            venda.execute(
                "INSERT INTO oportunidade (cnpj_orgao, produto, criada_em) VALUES ('11111111000111', %s, '2026-11-30T07:00:00-03:00')",
                (produto,),
            )
    assert venda.execute("SELECT COUNT(*) FROM oportunidade").fetchone()[0] == 2
    for sql in (
        "INSERT INTO oportunidade (cnpj_orgao, produto, criada_em) VALUES ('11111111000111', 'atendimento', 'x')",
        "INSERT INTO oportunidade (cnpj_orgao, criada_em) VALUES ('11111111000111', 'x')",
        "INSERT INTO oportunidade (ibge, produto, criada_em) VALUES ('3106200', 'atendimento', 'x')",
        "INSERT INTO oportunidade (cnpj_orgao, produto, criada_em) VALUES ('11111111000111', 'Atendimento Novo', 'x')",
    ):
        with pytest.raises(db.IntegrityError):
            venda.execute(sql)
    venda.execute("INSERT INTO oportunidade (ibge, criada_em) VALUES ('3106200', '2026-11-30T07:00:00-03:00')")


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


def test_o_produto_inativo_volta_ao_catalogo_quando_a_linha_ativo_false_sai(tmp_path):
    """O caminho de volta é apagar uma linha do catálogo, e a trava da venda volta junto."""
    texto = config.CATALOGO_PRODUTOS.read_text(encoding="utf-8")
    linhas = [linha for linha in texto.splitlines() if not linha.startswith("ativo = false")]
    assert len(texto.splitlines()) - len(linhas) == 1
    arquivo = tmp_path / "produtos.toml"
    arquivo.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    assert len(config.produtos(arquivo)) == 13
    assert "transitolandia" in config.produtos(arquivo)
    assert "transitolandia" in config.produtos_com_trava(arquivo)


def test_ativo_que_nao_e_verdadeiro_nem_falso_e_recusado_na_leitura(tmp_path):
    arquivo = tmp_path / "produtos.toml"
    arquivo.write_text('[produtos.camara]\nnome = "Câmara"\nativo = "nao"\n', encoding="utf-8")
    with pytest.raises(config.ConfigError, match="ativo"):
        config.produtos(arquivo)


def test_a_venda_recusa_oportunidade_e_mensagem_do_produto_inativo(venda):
    """Fora do catálogo, o produto não entra nem pela mão da gestora (origem 'pessoa') nem numa mensagem."""
    with pytest.raises(oportunidade.OportunidadeRecusada, match="fora do catalogo"):
        oportunidade.criar(venda, cnpj_orgao="11111111000111", produto="transitolandia", origem="pessoa")
    with pytest.raises(envio.EnvioRecusado, match="fora do catalogo"):
        envio.conferir_produto("venda", 1, "transitolandia")
    assert envio.trava_vale_no_produto("transitolandia") is True
    assert venda.execute("SELECT COUNT(*) FROM oportunidade").fetchone()[0] == 0


def test_todo_produto_do_catalogo_diz_que_o_curso_de_treinamento_vem_dentro_da_implantacao():
    """O curso fica dentro da implantação de cada produto, com a mesma frase nos 13 blocos do arquivo (os 12 ativos e
    o inativo), e não vira produto à parte."""
    frase = "Cada sistema já vem com o curso de treinamento de como usar, dentro da implantação."
    produtos = config.produtos(com_inativos=True)
    assert len(produtos) == 13
    assert {ident: item.get("implantacao") for ident, item in produtos.items()} == dict.fromkeys(produtos, frase)
    assert not [ident for ident in produtos if "curso" in ident or "treinamento" in ident]


def _resposta(con, texto, referencia):
    with db.escrever(con):
        return int(
            con.execute(
                "INSERT INTO resposta (mensagem_id, porta_id, conta_id, referencia, texto, recebida_em) "
                "VALUES (1, 1, 1, %s, %s, '2026-12-02T14:58:00-03:00') RETURNING id",
                (referencia, texto),
            ).fetchone()[0]
        )


def test_varias_respostas_na_mesma_conversa_sem_envio_duplicado(venda):
    primeira = envio.registrar(venda, porta_id=1, passo="primeira", texto="Bom dia")
    assert primeira == 1
    r1 = _resposta(venda, "Quanto custa?", "<r1@exemplo>")
    r2 = _resposta(venda, "E para a câmara?", "<r2@exemplo>")
    m1 = envio.registrar(venda, porta_id=1, passo="resposta", resposta_id=r1, texto="Custa R$ 19.320 no ano 1.")
    m2 = envio.registrar(venda, porta_id=1, passo="resposta", resposta_id=r2, texto="A câmara tem o produto 3.6.")
    assert m1 != m2
    with pytest.raises(envio.EnvioDuplicado):
        envio.registrar(venda, porta_id=1, passo="resposta", resposta_id=r1, texto="De novo")
    with pytest.raises(ValueError):
        envio.registrar(venda, porta_id=1, passo="resposta", texto="sem a resposta")
    with pytest.raises(ValueError):
        envio.registrar(venda, porta_id=1, passo="cobranca_1", resposta_id=r1, texto="cobrança não responde")
    with pytest.raises(LookupError):
        envio.registrar(venda, porta_id=1, passo="resposta", resposta_id=999, texto="resposta que não existe")


def test_a_chave_da_resposta_e_a_conta_escrita_no_documento():
    import hashlib

    bruto = envio.SEPARADOR.join(["venda", "7", "email", "resposta", "3"])
    assert envio.chave_envio("venda", 7, "email", "resposta", 3) == hashlib.sha256(bruto.encode()).hexdigest()
    assert envio.chave_envio("venda", 7, "email", "resposta", 3) != envio.chave_envio("venda", 7, "email", "resposta", 4)
    bruto_fixo = envio.SEPARADOR.join(["venda", "porta:2", "email", "primeira"])
    assert envio.chave_envio("venda", "porta:2", "email", "primeira") == hashlib.sha256(bruto_fixo.encode()).hexdigest()


def test_o_mesmo_message_id_nao_entra_duas_vezes(venda):
    envio.registrar(venda, porta_id=1, passo="primeira", texto="Bom dia")
    _resposta(venda, "Oi", "<a1@exemplo>")
    with pytest.raises(db.IntegrityError):
        _resposta(venda, "Oi", "<a1@exemplo>")


@pytest.mark.parametrize(
    "canal, endereco, remetente",
    [("email", "  Caio@Exemplo.com ", "caio@exemplo.com"), ("instagram", "@Caio.Exemplo", "caio.exemplo"),
     ("whatsapp", "+55 (31) 99999-0000", "31999990000")],
)
def test_apagar_a_pessoa_apaga_a_resposta_solta_dela(novo_banco_url, tmp_path, canal, endereco, remetente):
    con = db.conectar("partido", novo_banco_url())
    _base(con, pessoa=False)
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (id, ibge, nome, papel_publico, fonte) VALUES (5, '3106200', 'Caio', 'nao_eleito', 'tse_2024')")
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (9, 5, %s, %s, 'tse_2024')", (canal, remetente))
        assert nao_contatar.normalizar_endereco(endereco, canal) == remetente
        con.execute("INSERT INTO resposta (conta_id, remetente, texto, recebida_em) VALUES (1, %s, 'me tira da lista', '2026-12-02T10:00:00-03:00')", (remetente,))
        con.execute("INSERT INTO resposta (conta_id, remetente, texto, recebida_em) VALUES (1, 'outra@exemplo.com', 'oi', '2026-12-02T10:00:00-03:00')")
    with db.escrever(con):
        con.execute("DELETE FROM pessoa WHERE id = 5")
    sobra = [linha[0] for linha in con.execute("SELECT remetente FROM resposta")]
    assert sobra == ["outra@exemplo.com"]
    con.close()


def test_instagram_eventos_e_curva_de_seguidores(venda):
    seguiu = instagram.registrar_interacao(venda, conta_id=2, tipo="seguiu", perfil="@PrefeituraExemplo", em="2026-11-16T16:00:00-03:00")
    assert venda.execute("SELECT perfil FROM interacao_instagram WHERE id = %s", (seguiu,)).fetchone()[0] == "prefeituraexemplo"
    assert not instagram.pode_deixar_de_seguir(venda, 2, "prefeituraexemplo", hoje="2026-12-15")
    assert instagram.pode_deixar_de_seguir(venda, 2, "prefeituraexemplo", hoje="2026-12-16")
    with db.escrever(venda):
        venda.execute("INSERT INTO post_instagram (id, conta_id, imagem) VALUES (1, 2, 'telas/a.png')")
    recebido = instagram.registrar_interacao(venda, conta_id=2, tipo="comentario_recebido", perfil="joao.exemplo", post_id=1,
                                             texto="Funciona na câmara?", referencia="c1")
    instagram.registrar_interacao(venda, conta_id=2, tipo="respondeu", perfil="joao.exemplo", post_id=1, pai_id=recebido, texto="Funciona.")
    with pytest.raises(db.IntegrityError):
        instagram.registrar_interacao(venda, conta_id=2, tipo="respondeu", perfil="joao.exemplo", post_id=1, pai_id=recebido, texto="De novo")
    nao_contatar.gravar(venda, nao_contatar.chave_endereco("Bloqueado.Perfil", "instagram"), "endereco", "pediu_sair", canal="instagram")
    with pytest.raises(envio.NaoContatar):
        instagram.registrar_interacao(venda, conta_id=2, tipo="curtiu", perfil="@bloqueado.perfil", post_url="https://www.instagram.com/p/X/")
    dia = instagram.gravar_seguidores(venda, conta_id=2, seguidores=10)
    instagram.gravar_seguidores(venda, conta_id=2, seguidores=12, seguindo=40)
    assert tuple(venda.execute("SELECT dia, seguidores, seguindo FROM seguidores_dia").fetchone()) == (dia, 12, 40)


def test_toda_data_sai_no_fuso_de_brasilia():
    agora = db.agora_iso()
    assert agora.endswith("-03:00") and len(agora) == 25


def test_comando_de_quem_pediu_para_sair(novo_banco_url, tmp_path, capsys):
    caminho = novo_banco_url()
    con = db.conectar("venda", caminho)
    nao_contatar.gravar(con, nao_contatar.chave_endereco("fulano@exemplo.com.br"), "endereco", "pediu_sair", canal="email", origem="resposta")
    nao_contatar.gravar(con, nao_contatar.chave_pessoa("José da Silva", "3106200"), "pessoa", "pediu_apagar")
    con.close()
    banco = ["--banco", str(caminho)]
    assert nao_contatar.main(["venda", "procurar", " Fulano@Exemplo.com.br ", *banco]) == 0
    assert "BLOQUEADO" in capsys.readouterr().out
    assert nao_contatar.main(["venda", "procurar", "outro@exemplo.com.br", *banco]) == 1
    assert nao_contatar.main(["venda", "pessoa", "JOSE DA SILVA", "3106200", *banco]) == 0
    assert nao_contatar.main(["venda", "listar", *banco]) == 0
    assert capsys.readouterr().out.count("pediu_") >= 3
    assert nao_contatar.main(["venda", "procurar", *banco]) == 2
    assert nao_contatar.main(["venda", "listar", "--banco", "postgresql://127.0.0.1:1/nao_existe"]) == 2
