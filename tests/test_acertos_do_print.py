"""O que apareceu errado nos prints do Ramon de 27/12/2026: a busca do alto e o item Custo de IA no menu."""
from contato.nome_da_compra import titulo_limpo
from tests.test_compra_em_andamento import abrir, banco, piloto, quem  # noqa: F401
from tests.test_tela_da_compra import BASE, site  # noqa: F401


def test_a_compra_em_andamento_e_o_primeiro_resultado_e_so_para_quem_pode_ver(site, quem):  # noqa: F811
    numero = abrir(quem["saude"])
    for pessoa in ("saude", "central"):
        pagina = site.pagina(pessoa, "/busca", "q=cadeira+DE+rodas")
        assert "Compras em andamento (1)" in pagina and f'href="{BASE}/compra?processo={numero}">Cadeiras de rodas</a>' in pagina and "Etapa 2 de 9: Modelo" in pagina
        assert "data-parecidas" in pagina and "Ver as compras parecidas" not in pagina and 'name="texto" value="cadeira DE rodas"' in pagina
    assert "Cadeiras de rodas" not in site.pagina("obras", "/busca", "q=cadeira+de+rodas")


def test_o_titulo_da_publicacao_sai_limpo():
    assert titulo_limpo("[Portal de Compras Públicas] - SERVIÇOS EM VIAS DE CONTAGEM/MG, COM CONCRETO (CBUQ)") == "Serviços em vias de Contagem/MG, com concreto (CBUQ)"
    assert titulo_limpo("Aquisição de papel A4") == "Aquisição de papel A4" and titulo_limpo(None) == ""


def test_o_custo_de_ia_so_aparece_e_so_abre_para_a_conta_da_bring(site, quem):  # noqa: F811
    for pessoa in ("central", "saude", "obras"):
        assert "Custo de IA" not in site.pagina(pessoa, "/compras") and "Custo de IA" not in site.pagina(pessoa, "/fornecedores")
        for rota in ("/custo-ia", "/custo-ia/exportar"):
            assert site.abre(pessoa, rota)["statusCode"] == 404, (pessoa, rota)
    assert "ve_custo" not in site.pagina("central", "/usuarios"), "a tela Usuários não dá esta permissão"
