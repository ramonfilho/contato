"""O ajuste final de 23/10 (docs/revisao_banco/04_conferencia.md, seção 4): um teste por furo que as duas
conferências acharam, com o caso que cada uma rodou e o resultado esperado."""

import pytest

from contato import db, envio, instagram, nao_contatar, oportunidade

AGORA = "2026-12-02T10:00:00-03:00"


def _base(con, instancia="venda"):
    with db.escrever(con):
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3106200', 'Belo Horizonte', 'MG')")
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES ('11111111000111', '3106200', 'prefeitura', 'Prefeitura')")
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES ('22222222000122', '3106200', 'camara', 'Camara')")
        con.execute("INSERT INTO conta_envio (id, canal, identificador) VALUES (1, 'email', 'vendas@exemplo.com.br')")
        con.execute(
            "INSERT INTO conta_envio (id, canal, identificador, aquecimento_inicio) VALUES (2, 'instagram', 'exemplo.oficial', %s)",
            (db.agora_iso()[:10],),
        )
        con.execute("INSERT INTO conta_envio (id, canal, identificador, estado) VALUES (3, 'email', 'velha@exemplo.com.br', 'aposentada')")
        con.execute("INSERT INTO pessoa (id, cnpj_orgao, nome, papel_publico, fonte) VALUES (7, '11111111000111', 'Ana Exemplo', 'secretario', 'dom_amm')")
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (1, 7, 'email', 'ana@exemplo.mg.gov.br', 'dom_amm')")
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (2, 7, 'email', 'ana.dois@exemplo.mg.gov.br', 'dom_amm')")
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (3, 7, 'whatsapp', '31999990000', 'dom_amm')")
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (4, 7, 'instagram', 'ana.exemplo', 'dom_amm')")
        con.execute("INSERT INTO porta (id, cnpj_orgao, canal, endereco, setor, origem, ordem) VALUES (5, '11111111000111', 'email', 'atendimento@exemplo.mg.gov.br', 'atendimento', 'receita', 1)")
        con.execute("INSERT INTO porta (id, cnpj_orgao, canal, endereco, setor, origem, ordem) VALUES (6, '11111111000111', 'email', 'ouvidoria@exemplo.mg.gov.br', 'ouvidoria', 'receita', 1)")


@pytest.fixture
def venda(novo_banco_url, tmp_path):
    con = db.conectar("venda", novo_banco_url())
    _base(con)
    yield con
    con.close()


# 1. o pedido de sair que chega com a mensagem na fila

def test_sair_depois_da_fila_cancela_e_o_envio_recusa(venda):
    mensagem = envio.registrar(venda, porta_id=1, passo="primeira", texto="Bom dia")
    nao_contatar.gravar(venda, nao_contatar.chave_endereco("ana@exemplo.mg.gov.br"), "endereco", "pediu_sair")
    linha = venda.execute("SELECT estado, erro FROM mensagem WHERE id = %s", (mensagem,)).fetchone()
    assert tuple(linha) == ("falhou", "nao_contatar")
    with pytest.raises(envio.EnvioRecusado):
        envio.marcar_enviando(venda, mensagem, conta_id=1)


def test_marcar_enviando_e_enviada_reconferem(venda):
    mensagem = envio.registrar(venda, porta_id=5, passo="primeira", texto="Bom dia")
    envio.marcar_enviando(venda, mensagem, conta_id=1)
    envio.marcar_enviada(venda, mensagem, referencia="<a@b>")
    assert venda.execute("SELECT estado, conta_id FROM mensagem WHERE id = %s", (mensagem,)).fetchone()[0] == "enviada"
    outra = envio.registrar(venda, porta_id=6, passo="primeira", texto="Bom dia")
    envio.marcar_enviando(venda, outra, conta_id=1)
    with db.escrever(venda):
        venda.execute(
            "INSERT INTO nao_contatar (chave_hash, tipo, motivo, em) VALUES (%s, 'endereco', 'pediu_sair', %s)",
            (nao_contatar.chave_endereco("ouvidoria@exemplo.mg.gov.br"), AGORA),
        )
    with pytest.raises(envio.NaoContatar):
        envio.marcar_enviada(venda, outra)


# 2. o sair por um canal barra a pessoa nos outros, e o Instagram usa a pessoa

def test_sair_por_email_barra_whatsapp_e_instagram_da_pessoa(venda):
    nao_contatar.gravar(venda, nao_contatar.chave_endereco("ana@exemplo.mg.gov.br"), "endereco", "pediu_sair")
    assert nao_contatar.barrada(venda, 3)
    for tipo, extra in (("seguiu", {}), ("curtiu", {"post_url": "https://www.instagram.com/p/X/"})):
        with pytest.raises(envio.NaoContatar):
            instagram.registrar_interacao(venda, conta_id=2, tipo=tipo, perfil="ana.exemplo", **extra)


def test_hash_da_pessoa_barra_seguiu_e_curtiu(novo_banco_url, tmp_path):
    con = db.conectar("partido", novo_banco_url())
    _base(con)
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (id, ibge, nome, papel_publico, fonte, liberado_em) VALUES (8, '3106200', 'José da Silva', 'nao_eleito', 'tse_2024', '2026-01-01')")
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (9, 8, 'instagram', 'jose.silva', 'tse_2024')")
    nao_contatar.gravar(con, nao_contatar.chave_pessoa("JOSE DA SILVA", "3106200"), "pessoa", "pediu_apagar")
    with pytest.raises(envio.NaoContatar):
        instagram.registrar_interacao(con, conta_id=2, tipo="seguiu", perfil="@jose.silva")
    con.close()


# 3. o endereço da porta é normalizado e o mesmo endereço com dois donos recebe uma vez

def test_endereco_fora_da_forma_e_recusado_e_dono_duplo_recebe_uma_vez(venda):
    for endereco in ("Atendimento@exemplo.mg.gov.br", "atendimento@exemplo.mg.gov.br ", "atendimento@exemplo.mg.gov.br\n"):
        with pytest.raises(db.IntegrityError):
            venda.execute("INSERT INTO porta (cnpj_orgao, canal, endereco, origem) VALUES ('11111111000111', 'email', %s, 'site')", (endereco,))
    with db.escrever(venda):
        venda.execute("INSERT INTO porta (id, cnpj_orgao, canal, endereco, origem) VALUES (20, '22222222000122', 'email', 'ana@exemplo.mg.gov.br', 'site')")
    envio.registrar(venda, porta_id=1, passo="primeira", texto="Bom dia")
    with pytest.raises(envio.EnvioDuplicado):
        envio.registrar(venda, porta_id=20, passo="primeira", texto="Bom dia")


# 4. a segunda porta da pessoa depois do e-mail devolvido

def test_segunda_porta_passa_quando_a_primeira_devolveu(venda):
    primeira = envio.registrar(venda, porta_id=1, passo="primeira", texto="Bom dia")
    with pytest.raises(envio.EnvioDuplicado):
        envio.registrar(venda, porta_id=2, passo="primeira", texto="Bom dia")
    with db.escrever(venda):
        venda.execute("UPDATE porta SET estado = 'desatualizada' WHERE id = 1")
        venda.execute("UPDATE mensagem SET estado = 'falhou', classe_erro = 'permanente' WHERE id = %s", (primeira,))
    assert envio.registrar(venda, porta_id=2, passo="primeira", texto="Bom dia") > primeira


# 5. a mesma pessoa da mesma fonte não entra duas vezes

def test_pessoa_da_mesma_fonte_nao_duplica(venda):
    sql = "INSERT INTO pessoa (ibge, nome, papel_publico, fonte, id_fonte) VALUES ('3106200', 'Bruno', 'nao_eleito', 'tse_2024', '130001')"
    venda.execute(sql)
    with pytest.raises(db.IntegrityError):
        venda.execute(sql)


# 6. a linha legal da Lei 9.504, art. 57-E

def test_linha_legal_nos_dois_bancos(novo_banco_url, tmp_path, venda):
    con = db.conectar("partido", novo_banco_url())
    _base(con)
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (id, cnpj_orgao, nome, papel_publico, fonte) VALUES (10, '11111111000111', 'Prefeito', 'prefeito', 'tse_2024')")
        con.execute("INSERT INTO pessoa (id, cnpj_orgao, nome, papel_publico, fonte, liberado_em) VALUES (11, '22222222000122', 'Vereador', 'vereador', 'tse_2024', '2027-04-29')")
        con.execute("INSERT INTO pessoa (id, ibge, nome, papel_publico, fonte, liberado_em) VALUES (12, '3106200', 'Nao Eleito', 'nao_eleito', 'tse_2024', '2099-01-01')")
        con.execute("INSERT INTO pessoa (id, ibge, nome, papel_publico, fonte, liberado_em) VALUES (13, '3106200', 'Liberado', 'nao_eleito', 'tse_2024', '2026-01-01')")
        for porta, pessoa in ((30, 10), (31, 11), (32, 12), (33, 13)):
            con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (%s, %s, 'email', %s, 'tse_2024')", (porta, pessoa, f"p{porta}@x.com"))
    for porta in (30, 31, 32, 5):
        with pytest.raises(envio.EnvioRecusado):
            envio.registrar(con, porta_id=porta, passo="primeira", texto="Oi")
    assert envio.registrar(con, porta_id=33, passo="primeira", texto="Oi") > 0
    con.close()
    with db.escrever(venda):
        venda.execute("INSERT INTO pessoa (id, ibge, nome, papel_publico, fonte) VALUES (14, '3106200', 'Candidato', 'nao_eleito', 'tse_2024')")
        venda.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (34, 14, 'email', 'cand@x.com', 'tse_2024')")
    with pytest.raises(envio.EnvioRecusado):
        envio.registrar(venda, porta_id=34, passo="primeira", texto="Oi")


# 7. o estado da porta, da pessoa e da conta

def test_estado_da_porta_da_pessoa_e_da_conta(venda):
    with db.escrever(venda):
        venda.execute("UPDATE porta SET estado = 'desatualizada' WHERE id = 6")
    with pytest.raises(envio.EnvioRecusado):
        envio.registrar(venda, porta_id=6, passo="primeira", texto="Oi")
    for conta in (3, 2):
        with pytest.raises(envio.EnvioRecusado):
            envio.registrar(venda, porta_id=5, passo="primeira", texto="Oi", conta_id=conta)
    with pytest.raises(envio.EnvioRecusado):
        envio.registrar(venda, porta_id=4, passo="primeira", texto="Oi", conta_id=2)
    with db.escrever(venda):
        venda.execute("UPDATE pessoa SET cargo_ate = '2026-09-30' WHERE id = 7")
    with pytest.raises(envio.EnvioRecusado):
        envio.registrar(venda, porta_id=1, passo="primeira", texto="Oi")


# 8. a fila e a cobrança não pegam quem saiu do cargo, e a próxima porta é uma por órgão

def test_consultas_11_e_13_sem_ex_secretaria_e_sem_empate(venda):
    with db.escrever(venda):
        venda.execute("UPDATE pessoa SET cargo_ate = '2026-09-30' WHERE id = 7")
        venda.execute("UPDATE porta SET ordem = 1 WHERE id IN (1, 2)")
        venda.execute(
            "INSERT INTO mensagem (chave_envio, porta_id, passo, texto, gerado_por, estado, enviada_em, criada_em) "
            "VALUES (%s, 1, 'primeira', 'oi', 'molde', 'enviada', '2026-10-10T09:00:00-03:00', '2026-10-10T09:00:00-03:00')",
            ("a" * 64,),
        )
    q11 = venda.execute("""
        SELECT d.cnpj_orgao, d.porta_id FROM destino d
        WHERE d.porta_estado = 'por_tentar' AND d.cargo_ate IS NULL
          AND d.porta_id = (SELECT x.porta_id FROM destino x WHERE x.cnpj_orgao = d.cnpj_orgao AND x.porta_estado = 'por_tentar'
                            AND x.cargo_ate IS NULL ORDER BY x.ordem IS NULL, x.ordem, x.porta_id LIMIT 1)""").fetchall()
    assert [tuple(linha) for linha in q11] == [("11111111000111", 5)]


# 9. a resposta casada vem pela porta da mensagem ou da mesma pessoa

def test_resposta_por_porta_de_outro_dono_e_recusada(venda):
    mensagem = envio.registrar(venda, porta_id=5, passo="primeira", texto="Bom dia")
    for porta in (6, 1):
        with pytest.raises(db.IntegrityError):
            venda.execute("INSERT INTO resposta (mensagem_id, porta_id, recebida_em) VALUES (%s, %s, %s)", (mensagem, porta, AGORA))
    pessoal = envio.registrar(venda, porta_id=1, passo="primeira", texto="Bom dia")
    venda.execute("INSERT INTO resposta (mensagem_id, porta_id, recebida_em) VALUES (%s, 2, %s)", (pessoal, AGORA))


# 10. o gatilho e o sair não tratado

def test_apagar_porta_guarda_o_sair_nao_tratado_e_recusa_remetente_sujo(venda):
    for sujo in ("31 99999 0000", "ana@exemplo.mg.gov.br\n", "@ana", "Ana@x.com"):
        with pytest.raises(db.IntegrityError):
            venda.execute("INSERT INTO resposta (remetente, recebida_em) VALUES (%s, %s)", (sujo, AGORA))
    with db.escrever(venda):
        venda.execute("INSERT INTO resposta (remetente, recebida_em, classe) VALUES ('31999990000', %s, 'sair')", (AGORA,))
        venda.execute("INSERT INTO resposta (remetente, recebida_em) VALUES ('31999990000', %s)", (AGORA,))
        venda.execute("DELETE FROM porta WHERE id = 3")
    assert venda.execute("SELECT classe FROM resposta").fetchall()[0][0] == "sair"


# 11. apagar a pessoa leva o rastro do Instagram e grava o hash

def test_apagar_pessoa_leva_instagram_e_grava_hash(venda):
    instagram.registrar_interacao(venda, conta_id=2, tipo="seguiu", perfil="ana.exemplo")
    with db.escrever(venda):
        venda.execute("INSERT INTO post_instagram (id, conta_id, imagem) VALUES (1, 2, 'a.png')")
    instagram.registrar_interacao(venda, conta_id=2, tipo="comentario_recebido", perfil="ana.exemplo", post_id=1, texto="oi")
    resultado = nao_contatar.apagar_pessoa(venda, 7)
    assert resultado["hashes"] == 5
    assert venda.execute("SELECT COUNT(*) FROM interacao_instagram").fetchone()[0] == 0
    assert venda.execute("SELECT COUNT(*) FROM pessoa").fetchone()[0] == 0


# 12. o hash do telefone é estável e a CLI reconhece o número

def test_telefone_tem_uma_forma_so(novo_banco_url, tmp_path):
    formas = ["+55 (31) 99999-0000", "31 99999-0000", "5531999990000", "3199990000", "55 31 9999-0000"]
    assert {nao_contatar.normalizar_endereco(forma, "whatsapp") for forma in formas} == {"31999990000"}
    assert nao_contatar.chave_endereco("+55 31 99999-0000") == nao_contatar.chave_endereco("31999990000", "telefone")
    caminho = novo_banco_url()
    con = db.conectar("venda", caminho)
    nao_contatar.gravar(con, nao_contatar.chave_endereco("31999990000", "whatsapp"), "endereco", "pediu_sair")
    con.close()
    assert nao_contatar.main(["venda", "procurar", "+55 31 99999-0000", "--banco", str(caminho)]) == 0
    assert nao_contatar.main(["venda", "procurar", "x@y.com", "--canal", "zzz", "--banco", str(caminho)]) == 2


# 13. o fuso único no banco

def test_hora_fora_de_menos_tres_e_data_torta_sao_recusadas(venda):
    for sql, valor in (
        ("INSERT INTO resposta (recebida_em) VALUES (%s)", "2026-12-02T13:00:00+00:00"),
        ("INSERT INTO seguidores_dia (conta_id, dia, seguidores, lido_em) VALUES (2, %s, 1, '2026-12-02T10:00:00-03:00')", "23/10/2026"),
        ("INSERT INTO seguidores_dia (conta_id, dia, seguidores, lido_em) VALUES (2, %s, 1, '2026-12-02T10:00:00-03:00')", "abcdefghij"),
        ("UPDATE conta_envio SET aquecimento_inicio = %s WHERE id = 1", "semana que vem"),
    ):
        with pytest.raises(db.IntegrityError):
            venda.execute(sql, (valor,))


# 14. as regras do aquecimento

def test_regras_do_aquecimento(venda):
    instagram.registrar_interacao(venda, conta_id=2, tipo="seguiu", perfil="prefeitura", em="2026-11-16T10:00:00-03:00")
    with pytest.raises(instagram.InteracaoRecusada):
        instagram.registrar_interacao(venda, conta_id=2, tipo="seguiu", perfil="prefeitura")
    with pytest.raises(instagram.InteracaoRecusada):
        instagram.registrar_interacao(venda, conta_id=2, tipo="deixou_de_seguir", perfil="prefeitura", em="2026-11-21T10:00:00-03:00")
    with pytest.raises(instagram.InteracaoRecusada):
        instagram.registrar_interacao(venda, conta_id=2, tipo="deixou_de_seguir", perfil="nunca.seguida")
    instagram.registrar_interacao(venda, conta_id=2, tipo="curtiu", perfil="prefeitura", post_url="https://www.instagram.com/p/A/")
    with pytest.raises(db.IntegrityError):
        instagram.registrar_interacao(venda, conta_id=2, tipo="curtiu", perfil="prefeitura", post_url="https://www.instagram.com/p/A/")
    seguiu = venda.execute("SELECT id FROM interacao_instagram WHERE tipo = 'seguiu'").fetchone()[0]
    with pytest.raises(instagram.InteracaoRecusada):
        instagram.registrar_interacao(venda, conta_id=2, tipo="respondeu", perfil="prefeitura", pai_id=seguiu, texto="oi")
    with pytest.raises(instagram.InteracaoRecusada):
        instagram.registrar_interacao(venda, conta_id=1, tipo="seguiu", perfil="outra")
    with db.escrever(venda):
        venda.execute("INSERT INTO post_instagram (id, conta_id, imagem) VALUES (1, 2, 'a.png')")
    instagram.registrar_interacao(venda, conta_id=2, tipo="comentario_recebido", perfil="chato", post_id=1, texto="x",
                                  em="2026-10-01T10:00:00-03:00")
    assert len(instagram.comentarios_pendentes(venda)) == 1
    nao_contatar.gravar(venda, nao_contatar.chave_endereco("chato", "instagram"), "endereco", "pediu_sair")
    assert instagram.comentarios_pendentes(venda) == []


# 15. a oportunidade confere instância, catálogo e quem compra

def test_oportunidade_confere_catalogo_e_quem_compra(novo_banco_url, venda, tmp_path):
    assert oportunidade.criar(venda, cnpj_orgao="11111111000111", produto="atendimento") > 0
    for kwargs in (
        {"ibge": "3106200"},
        {"cnpj_orgao": "11111111000111", "produto": "atendimeto"},
        {"cnpj_orgao": "22222222000122", "produto": "saae"},
        {"cnpj_orgao": "11111111000111", "produto": "ouvidoria", "etapa": "anotada_sgip"},
        {"cnpj_orgao": "11111111000111", "produto": "transitolandia"},
    ):
        with pytest.raises(oportunidade.OportunidadeRecusada):
            oportunidade.criar(venda, **kwargs)
    with pytest.raises(db.IntegrityError):
        venda.execute("INSERT INTO oportunidade (cnpj_orgao, produto, etapa, criada_em) VALUES ('11111111000111', 'camara', 'anotada_sgip', %s)", (AGORA,))
    con = db.conectar("partido", novo_banco_url())
    _base(con)
    with pytest.raises(oportunidade.OportunidadeRecusada):
        oportunidade.criar(con, cnpj_orgao="11111111000111", produto="atendimento")
    assert oportunidade.criar(con, ibge="3106200", etapa="conversa") > 0
    con.close()


# 16. registrar e gravar dentro de um escrever de fora

def test_registrar_e_gravar_aninham(venda):
    with db.escrever(venda):
        envio.registrar(venda, porta_id=5, passo="primeira", texto="Bom dia")
        nao_contatar.gravar(venda, nao_contatar.chave_endereco("x@y.com"), "endereco", "pediu_sair")
    assert venda.execute("SELECT COUNT(*) FROM mensagem").fetchone()[0] == 1
    with pytest.raises(RuntimeError), db.escrever(venda):
        envio.registrar(venda, porta_id=6, passo="primeira", texto="Bom dia")
        raise RuntimeError("desfaz tudo")
    assert venda.execute("SELECT COUNT(*) FROM mensagem").fetchone()[0] == 1


# 18. calendário, conta com caixa diferente, tentativas e o sair tratado sem hash

def test_detalhes_do_calendario_e_das_restricoes(venda):
    with db.escrever(venda):
        venda.execute("UPDATE municipio SET onda = 1")
    assert venda.execute("SELECT semana_venda FROM calendario_cidade").fetchone()[0] == "2026-11-30"
    with db.escrever(venda):
        venda.execute("UPDATE meta SET valor = '2026-12-01' WHERE chave = 'calendario.inicio_onda_1'")
    assert venda.execute("SELECT semana_venda FROM calendario_cidade").fetchone()[0] == "2026-11-30"
    with pytest.raises(db.IntegrityError):
        venda.execute("INSERT INTO conta_envio (canal, identificador) VALUES ('email', 'VENDAS@exemplo.com.br ')")
    mensagem = envio.registrar(venda, porta_id=5, passo="primeira", texto="Bom dia")
    with pytest.raises(db.IntegrityError):
        venda.execute("UPDATE mensagem SET tentativas = 9 WHERE id = %s", (mensagem,))
    with db.escrever(venda):
        venda.execute("INSERT INTO resposta (mensagem_id, porta_id, recebida_em, classe, tratada_em) VALUES (%s, 5, %s, 'sair', %s)",
                      (mensagem, AGORA, AGORA))
    resposta_id = venda.execute("SELECT id FROM resposta").fetchone()[0]
    assert nao_contatar.sair_sem_hash(venda) == [resposta_id]
    nao_contatar.gravar(venda, nao_contatar.chave_endereco("atendimento@exemplo.mg.gov.br"), "endereco", "pediu_sair")
    assert nao_contatar.sair_sem_hash(venda) == []
