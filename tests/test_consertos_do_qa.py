"""Os defeitos que o teste de ponta a ponta de 31/12/2026 achou no ar e que nenhum outro pacote consertava. Cada teste repete o que a pessoa fez quando o defeito apareceu."""
from __future__ import annotations

import re
from decimal import Decimal

from contato import orcamento_da_prefeitura, publicacao_da_compra, tela_da_compra
from contato import tela_visual as visual
from contato.compra_em_andamento import CAMPOS_DO_FIM, TAMANHO_DOS_CAMPOS
from tests.test_compra_em_andamento import abrir, andar, banco, certo, piloto, quem  # noqa: F401
from tests.test_requisicao_e_liberacoes import NUMEROS, ate_a_requisicao, ate_os_numeros, com_precos  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401


def test_o_historico_nao_mostra_o_campo_que_e_so_do_sistema(com_precos, site, quem):  # noqa: F811
    """A compra pronta para publicar mostrava a linha "ultima_parte_aprovada: 448"."""
    compra = ate_os_numeros(quem)
    certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos=NUMEROS)
    pagina = site.pagina("central", "/compra", f"processo={compra}")
    assert publicacao_da_compra.APROVADA not in pagina and f'Número do edital: {NUMEROS["numero_do_edital"]}' in pagina
    # e o campo que a pessoa preenche nunca some por falta de nome
    gravados = [{"etapa": "pronto", "campo": c, "valor": "2027-02-01", "usuario_id": quem["central"], "gravado_em": "2027-01-04T10:00:00-03:00"} for c in (*CAMPOS_DO_FIM, *TAMANHO_DOS_CAMPOS)]
    lida = certo("compra.ler", usuario_id=quem["central"], processo_id=compra)
    ditos = [a["oque"] for a in tela_da_compra.acontecimentos({**lida, "campos_gravados": gravados})]
    assert len([d for d in ditos if d.endswith(": 01/02/2027") or d.endswith(": 2027-02-01")]) == len(gravados) and not [d for d in ditos if re.match(r"[a-z]+(_[a-z]+)+:", d)]


def _da_dotacao(site, compra):  # noqa: F811
    pagina = site.pagina("saude", "/completar", f"processo={compra}")
    return re.search(r'<fieldset data-assunto="dotacao">.*?</fieldset>', pagina, re.DOTALL)[0]


def test_a_dotacao_vazia_nao_diz_que_foi_sugerida(site, quem, banco):  # noqa: F811
    """Sem a lei do orçamento no banco, a página dizia "Sugerida" ao lado do campo vazio. Com ela, a mesma secretaria recebe a sugestão, com a etiqueta e com o código."""
    vazia = _da_dotacao(site, abrir(quem["saude"]))
    assert "Escreva o código." in vazia and 'name="dotacao_outra" type="text" value=""' in vazia and "Sugerida" not in vazia
    orcamento_da_prefeitura.carregar(banco)
    com_a_lei = _da_dotacao(site, abrir(quem["saude"]))
    assert "Sugerida" in com_a_lei and re.search(r'name="dotacao" type="radio" value="113\d\.[\d.]+" checked', com_a_lei)


def test_o_documento_do_pedido_diz_o_valor_depois_que_a_pesquisa_fecha(com_precos, site, quem):  # noqa: F811
    """Com o valor fechado em R$ 248.898,50, o papel continuava dizendo que ele sairia da pesquisa de preços."""
    def quanto(compra):
        return re.search(r"Quanto deve custar.*?Até quando", re.sub(r"<[^>]+>", " ", site.pagina("saude", "/documento", f"processo={compra}&tipo=pedido")), re.DOTALL)[0]
    aberta, passou = abrir(quem["saude"]), ate_a_requisicao(quem)
    total = visual.reais(Decimal(str(certo("compra.ler", usuario_id=quem["saude"], processo_id=passou)["precos"]["total"])))
    assert "O valor da compra sai da pesquisa de preços." in quanto(aberta)
    assert f"O valor estimado da compra é {total}, pela pesquisa de preços" in quanto(passou) and "sai da pesquisa" not in quanto(passou)


def test_quem_volta_ao_pedido_depois_do_estudo_aprovado_le_na_hora_que_ele_nao_muda(com_precos, site, quem):  # noqa: F811
    """A página abria o formulário inteiro e só recusava no fim, depois de a pessoa preencher tudo."""
    compra = abrir(quem["saude"])
    assert "Confirmar e seguir" in site.pagina("saude", "/completar", f"processo={compra}")
    ate_a_requisicao(quem, compra=compra)
    pagina = site.pagina("saude", "/completar", f"processo={compra}")
    assert "Os dados deste pedido não mudam mais." in pagina and "<form id=" not in pagina and "Confirmar e seguir" not in pagina and "O que completa o pedido" in pagina
    assert tela_da_compra.DADOS_FECHADOS in pagina and tela_da_compra.DADOS_FECHADOS in site.pagina("saude", "/compra", f"processo={compra}")
    assert site.abre("obras", "/completar", f"processo={compra}")["statusCode"] == 404
