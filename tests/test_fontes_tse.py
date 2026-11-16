"""Os candidatos e as redes sociais do TSE 2024 (contato/fontes/tse.py): papel público, classificação do link e carga por instância."""
import pytest

from contato import envio
from contato.fontes import tse


@pytest.mark.parametrize(
    ("cargo", "situacao", "esperado"),
    [
        ("11", "ELEITO", "prefeito"),
        ("12", "ELEITO", "vice"),
        ("13", "ELEITO POR QP", "vereador"),
        ("13", "ELEITO POR MÉDIA", "vereador"),
        ("13", "SUPLENTE", "suplente"),
        ("13", "NÃO ELEITO", "nao_eleito"),
        ("11", "NÃO ELEITO", "nao_eleito"),
        ("11", "2º TURNO", None),
        ("13", "#NULO", None),
        ("13", "INDEFERIDO", None),
        ("7", "ELEITO", None),  # outro cargo, outra eleição
    ],
)
def test_papel_publico(cargo, situacao, esperado):
    assert tse.papel_publico(cargo, situacao) == esperado


def test_um_candidato_por_sq_e_vale_o_ultimo_turno(pasta_dados):
    candidatos = tse.ler_candidatos(pasta_dados)
    assert len(candidatos) == 9
    assert candidatos["8"]["turno"] == 2 and candidatos["8"]["papel"] == "prefeito"
    assert candidatos["3"]["nome"] == "Carlos da Câmara"  # o nome de urna, que é o que o SAPL escreve
    assert candidatos["7"]["papel"] is None
    assert "cpf" not in " ".join(candidatos["1"]).lower()  # a leitura não carrega documento


@pytest.mark.parametrize(
    ("url", "rede"),
    [
        ("https://www.instagram.com/fulano/", "instagram"),
        ("instagran.com/fulano", "instagram"),  # o erro de digitação comum é aceito
        ("https://m.facebook.com/fulano", "facebook"),
        ("https://wa.me/5531999990000", "whatsapp"),
        ("https://www.linkedin.com/in/fulano", "linkedin"),
        ("https://www.tiktok.com/@fulano", "tiktok"),
        ("https://x.com/fulano", "x_twitter"),
        ("https://linktr.ee/fulano", "agregador_links"),
        ("https://www.fulano.com.br", "site_proprio"),
        ("https://camara.mg.gov.br/fulano", "site_publico"),
        ("fulano@gmail.com", "email_no_campo"),
        ("", "sem_endereco_reconhecivel"),
    ],
)
def test_classificar_link(url, rede):
    assert tse.classificar_link(url) == rede


@pytest.mark.parametrize(
    ("canal", "url", "esperado"),
    [
        ("instagram", "https://www.instagram.com/Ana.Prefeita/?hl=pt", "ana.prefeita"),
        ("instagram", "https://www.instagram.com/p/Cxyz123/", None),  # post, não perfil
        ("instagram", "https://www.instagram.com/reel/Cxyz123/", None),
        ("instagram", "https://www.instagram.com/stories/fulano/123/", None),
        ("facebook", "https://www.facebook.com/ana.prefeita", "ana.prefeita"),
        ("facebook", "https://www.facebook.com/profile.php?id=100012345", "profile.php?id=100012345"),
        ("facebook", "https://www.facebook.com/share/p/abc", None),
        ("whatsapp", "https://wa.me/5534999990001", "34999990001"),
        ("whatsapp", "https://wa.me/qr/ABCDEF", None),
        ("whatsapp", "https://api.whatsapp.com/send?phone=5534999990001", "34999990001"),
        ("linkedin", "https://www.linkedin.com/in/Carlos-Exemplo", "in/carlos-exemplo"),
        ("linkedin", "https://www.linkedin.com/feed/", None),
    ],
)
def test_endereco_da_porta(canal, url, esperado):
    assert tse.endereco_da_porta(canal, url) == esperado


def test_ler_links_marca_o_que_nao_cabe_em_porta(pasta_dados):
    por_sq = {}
    for link in tse.ler_links(pasta_dados):
        por_sq.setdefault(link["sq"], []).append((link["rede"], link["endereco"]))
    assert sum(len(v) for v in por_sq.values()) == 9
    assert por_sq["3"] == [("tiktok", None), ("facebook", None), ("linkedin", "in/carlos-exemplo")]
    assert tse.contar_links(tse.ler_links(pasta_dados))["instagram"] == 4


def test_a_venda_carrega_eleitos_e_nao_eleitos_e_o_partido_nao_carrega_agente_publico():
    assert tse.papeis_da_instancia("venda") == {"prefeito", "vice", "vereador", "nao_eleito", "suplente"}
    assert tse.papeis_da_instancia("partido") == {"vereador", "nao_eleito", "suplente"}


def test_carga_da_venda(pasta_dados, abrir_banco):
    con = abrir_banco("venda")
    contagem = tse.carregar(con, "venda", tse.ler_candidatos(pasta_dados), tse.ler_links(pasta_dados))
    papeis = dict(con.execute("SELECT papel_publico, COUNT(*) FROM pessoa GROUP BY papel_publico").fetchall())
    assert papeis == {"prefeito": 3, "vice": 1, "vereador": 2, "suplente": 1, "nao_eleito": 1}
    assert "fora_da_instancia" not in contagem and contagem["sem_papel"] == 1
    assert contagem["pessoa_nao_eleito"] == 1 and contagem["pessoa_suplente"] == 1
    # o não eleito e o suplente não têm órgão: ficam ligados à cidade, como no partido
    assert tuple(con.execute("SELECT cnpj_orgao, ibge FROM pessoa WHERE id_fonte = '6'").fetchone()) == (None, "3100203")
    assert con.execute("SELECT COUNT(DISTINCT base_legal) FROM pessoa WHERE base_legal = 'legitimo_interesse_LIA_v1'").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM pessoa WHERE base_legal IS NULL").fetchone()[0] == 0
    # Dona Euzébia: o TSE escreve DONA EUSÉBIA, o IBGE Dona Euzébia
    assert con.execute("SELECT sg_ue_tse FROM municipio WHERE ibge = '3122355'").fetchone()[0] == "10024"
    assert contagem["ues_sem_cidade"] == 0 and "sem_cidade" not in contagem
    # prefeito e vice ficam na prefeitura, vereador na câmara
    assert con.execute("SELECT cnpj_orgao FROM pessoa WHERE id_fonte = '1'").fetchone()[0] == "18000001000101"
    assert con.execute("SELECT cnpj_orgao FROM pessoa WHERE id_fonte = '3'").fetchone()[0] == "18000011000111"
    # a prefeitura que só existe no Siconfi também recebe o prefeito
    assert con.execute("SELECT cnpj_orgao FROM pessoa WHERE id_fonte = '9'").fetchone()[0] == "18000004000104"


def test_as_portas_da_venda_fecham_a_conta_dos_links(pasta_dados, abrir_banco):
    con = abrir_banco("venda")
    links = tse.ler_links(pasta_dados)
    contagem = tse.carregar(con, "venda", tse.ler_candidatos(pasta_dados), links)
    gravadas = sum(v for k, v in contagem.items() if k.startswith("porta_"))
    assert gravadas == con.execute("SELECT COUNT(*) FROM porta WHERE origem = 'tse_2024'").fetchone()[0] == 5
    # cada link está em exatamente um destino
    assert gravadas + contagem["link_repetido_da_mesma_pessoa"] + contagem["link_sem_canal_de_porta"] + contagem["link_de_pessoa_fora"] == len(links)
    assert contagem["link_repetido_da_mesma_pessoa"] == 1  # o instagram que a Ana declarou duas vezes
    assert con.execute("SELECT endereco FROM porta WHERE canal = 'instagram' ORDER BY id").fetchall()[0][0] == "ana.prefeita"


def test_a_venda_grava_o_nao_eleito_e_o_suplente_mas_o_envio_recusa_os_dois(pasta_dados, abrir_banco):
    con = abrir_banco("venda")
    tse.carregar(con, "venda", tse.ler_candidatos(pasta_dados), tse.ler_links(pasta_dados))
    portas = con.execute(
        "SELECT t.id, p.papel_publico FROM porta t JOIN pessoa p ON p.id = t.pessoa_id "
        "WHERE p.papel_publico IN ('nao_eleito', 'suplente') ORDER BY t.id"
    ).fetchall()
    assert [papel for _, papel in portas] == ["suplente", "nao_eleito"]
    for porta_id, papel in portas:
        assert envio.recusa(con, porta_id) == f"porta {porta_id}: a venda nunca contata {papel} (Lei 9.504, art. 57-E)"
    # a trava do envio não mudou: o prefeito da mesma carga continua livre
    ana = con.execute("SELECT t.id FROM porta t JOIN pessoa p ON p.id = t.pessoa_id WHERE p.id_fonte = '1' ORDER BY t.id").fetchone()[0]
    assert envio.recusa(con, ana) is None


def test_carga_do_partido(pasta_dados, abrir_banco):
    con = abrir_banco("partido")
    tse.carregar(con, "partido", tse.ler_candidatos(pasta_dados), tse.ler_links(pasta_dados))
    papeis = dict(con.execute("SELECT papel_publico, COUNT(*) FROM pessoa GROUP BY papel_publico").fetchall())
    assert papeis == {"vereador": 2, "suplente": 1, "nao_eleito": 1}
    assert con.execute("SELECT COUNT(*) FROM pessoa WHERE base_legal IS NOT NULL").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM orgao").fetchone()[0] == 0
    # sem órgão cadastrado, a pessoa fica ligada à cidade
    assert tuple(con.execute("SELECT cnpj_orgao, ibge FROM pessoa WHERE id_fonte = '3'").fetchone()) == (None, "3100104")
    # nenhuma pessoa do partido nasce liberada: quem libera é o quem_quando (7.3)
    assert con.execute("SELECT COUNT(*) FROM pessoa WHERE liberado_em IS NOT NULL OR eliminar_em IS NOT NULL").fetchone()[0] == 0
    assert con.execute("SELECT endereco FROM porta WHERE canal = 'whatsapp'").fetchone()[0] == "34999990001"


@pytest.mark.parametrize("instancia", ["venda", "partido"])
def test_carregar_de_novo_nao_duplica(pasta_dados, abrir_banco, instancia):
    con = abrir_banco(instancia)
    candidatos, links = tse.ler_candidatos(pasta_dados), tse.ler_links(pasta_dados)
    primeira = tse.carregar(con, instancia, candidatos, links)
    antes = [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("pessoa", "porta")]
    segunda = tse.carregar(con, instancia, candidatos, links)
    assert primeira == segunda
    assert [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("pessoa", "porta")] == antes
