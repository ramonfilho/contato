"""Os candidatos e as redes sociais do TSE, a municipal de 2024 e a geral de 2022 (contato/fontes/tse.py): papel público,
classificação do link e carga por instância."""
import pytest

from contato import papeis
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
        ("3", "ELEITO", "governador"),
        ("4", "ELEITO", "vice_governador"),
        ("5", "ELEITO", "senador"),
        ("6", "ELEITO POR QP", "deputado_federal"),
        ("7", "ELEITO POR MÉDIA", "deputado_estadual"),
        ("8", "ELEITO", "deputado_distrital"),
        ("1", "ELEITO", "presidente"),
        ("2", "ELEITO", "vice_presidente"),
        ("9", "ELEITO", "suplente"),  # o 1º suplente de senador sai eleito com a chapa e continua suplente
        ("10", "NÃO ELEITO", "nao_eleito"),
        ("7", "SUPLENTE", "suplente"),
        ("3", "2º TURNO", None),
        ("99", "ELEITO", None),  # cargo que nenhuma das duas eleições tem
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


def test_ler_links_marca_o_que_nao_cabe_em_porta(pasta_dados):
    por_sq = {}
    for link in tse.ler_links(pasta_dados):
        por_sq.setdefault(link["sq"], []).append((link["rede"], link["endereco"]))
    assert sum(len(v) for v in por_sq.values()) == 9
    assert por_sq["3"] == [("tiktok", None), ("facebook", None), ("linkedin", "in/carlos-exemplo")]
    assert tse.contar_links(tse.ler_links(pasta_dados))["instagram"] == 4


def test_a_venda_guarda_so_eleitos_no_cargo_e_o_partido_guarda_todo_mundo():
    assert tse.papeis_da_instancia("venda") == {
        "prefeito", "vice", "vereador", "presidente", "vice_presidente",
        "governador", "vice_governador", "senador", "deputado_federal", "deputado_estadual", "deputado_distrital",
    }
    assert tse.papeis_da_instancia("partido") == {
        "prefeito", "vice", "vereador", "nao_eleito", "suplente", "presidente", "vice_presidente",
        "governador", "vice_governador", "senador", "deputado_federal", "deputado_estadual", "deputado_distrital",
    }
    # a venda não guarda nenhum papel que o envio recusa nela
    assert tse.papeis_da_instancia("venda").isdisjoint(papeis.PAPEIS_NUNCA_NA_VENDA)


def test_eleicoes_de_cada_uf():
    assert tse.eleicoes_da_uf("MG") == (tse.MUNICIPAL_2024, tse.GERAL_2022)
    assert tse.eleicoes_da_uf("DF") == (tse.GERAL_2022,)  # Brasília não tem prefeito nem vereador
    assert tse.eleicoes_da_uf("BR") == (tse.GERAL_2022,)  # o presidente e o vice-presidente
    assert tse.eleicoes_da_uf("XX") == ()
    assert (tse.GERAL_2022.fonte, tse.GERAL_2022.zip_candidatos) == ("tse_2022", "consulta_cand_2022.zip")


def test_carga_da_venda(pasta_dados, abrir_banco):
    con = abrir_banco("venda")
    contagem = tse.carregar(con, "venda", tse.ler_candidatos(pasta_dados), tse.ler_links(pasta_dados))
    papeis = dict(con.execute("SELECT papel_publico, COUNT(*) FROM pessoa GROUP BY papel_publico").fetchall())
    assert papeis == {"prefeito": 3, "vice": 1, "vereador": 2}
    # o suplente e o não eleito ficam fora da venda (16/11/2026), e o #NULO não tem papel
    assert contagem["fora_da_instancia"] == 2 and contagem["sem_papel"] == 1
    assert "pessoa_nao_eleito" not in contagem and "pessoa_suplente" not in contagem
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
    assert gravadas == con.execute("SELECT COUNT(*) FROM forma_de_contato WHERE origem = 'tse_2024'").fetchone()[0] == 3
    # cada link está em exatamente um destino
    assert gravadas + contagem["link_repetido_da_mesma_pessoa"] + contagem["link_sem_canal_de_porta"] + contagem["link_de_pessoa_fora"] == len(links)
    assert contagem["link_repetido_da_mesma_pessoa"] == 1  # o instagram que a Ana declarou duas vezes
    assert con.execute("SELECT endereco FROM forma_de_contato WHERE canal = 'instagram' ORDER BY id").fetchall()[0][0] == "ana.prefeita"


def test_carga_do_partido(pasta_dados, abrir_banco):
    con = abrir_banco("partido")
    tse.carregar(con, "partido", tse.ler_candidatos(pasta_dados), tse.ler_links(pasta_dados))
    papeis = dict(con.execute("SELECT papel_publico, COUNT(*) FROM pessoa GROUP BY papel_publico").fetchall())
    # o partido guarda todo mundo que foi a voto, eleito ou não, prefeito e vice incluídos (16/11/2026)
    assert papeis == {"prefeito": 3, "vice": 1, "vereador": 2, "suplente": 1, "nao_eleito": 1}
    assert con.execute("SELECT COUNT(*) FROM pessoa WHERE base_legal IS NOT NULL").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM orgao").fetchone()[0] == 0
    # sem órgão cadastrado, a pessoa fica ligada à cidade
    assert tuple(con.execute("SELECT cnpj_orgao, ibge FROM pessoa WHERE id_fonte = '3'").fetchone()) == (None, "3100104")
    assert tuple(con.execute("SELECT cnpj_orgao, ibge FROM pessoa WHERE id_fonte = '1'").fetchone()) == (None, "3100104")
    assert con.execute("SELECT COUNT(*) FROM forma_de_contato WHERE origem = 'tse_2024'").fetchone()[0] == 5
    # nenhuma pessoa do partido nasce liberada: quem libera é o quem_quando (7.3)
    assert con.execute("SELECT COUNT(*) FROM pessoa WHERE liberado_em IS NOT NULL OR eliminar_em IS NOT NULL").fetchone()[0] == 0
    assert con.execute("SELECT endereco FROM forma_de_contato WHERE canal = 'whatsapp'").fetchone()[0] == "34999990001"


def test_leitura_da_eleicao_geral(pasta_dados):
    candidatos = tse.ler_candidatos(pasta_dados, "MG", tse.GERAL_2022)
    assert len(candidatos) == 8
    assert candidatos["101"]["turno"] == 2 and candidatos["101"]["papel"] == "governador"
    assert candidatos["101"]["sg_ue"] == "MG"  # na eleição geral, a unidade eleitoral é o estado
    assert candidatos["104"]["papel"] == "suplente" and candidatos["108"]["papel"] is None
    links = tse.ler_links(pasta_dados, "MG", tse.GERAL_2022)
    assert [(l["sq"], l["canal"], l["endereco"]) for l in links][:2] == [
        ("101", "instagram", "gil.governador"), ("104", "instagram", "saulo.suplente")]
    assert tse.ler_candidatos(pasta_dados, "BR", tse.GERAL_2022)["201"]["papel"] == "presidente"


@pytest.mark.parametrize("instancia", ["venda", "partido"])
def test_carregar_de_novo_nao_duplica(pasta_dados, abrir_banco, instancia):
    con = abrir_banco(instancia)
    primeira = tse.carregar_uf(con, instancia, pasta_dados, "MG")
    antes = [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("pessoa", "forma_de_contato")]
    segunda = tse.carregar_uf(con, instancia, pasta_dados, "MG")
    assert primeira == segunda
    assert [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("pessoa", "forma_de_contato")] == antes
