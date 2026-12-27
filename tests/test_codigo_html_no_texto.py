"""O nome que o portal manda com código HTML no lugar do sinal (&quot; no lugar das aspas) entra certo no banco e aparece certo na tela (26/12/2026).

Em 26/12/2026 a tela mostrava o código em 12 das 893 compras, em 15 objetos de contrato e em 10 nomes de empresa. Cada teste de gravação começa com a linha
como ela está no ar, já gravada com o código, e os da tela mostram o que está no banco antes de a cópia da noite passar."""
from __future__ import annotations

import html
import re
from pathlib import Path

import pytest

from contato import acesso_do_piloto as acesso
from contato import (
    banco_do_piloto,
    compras_contratos,
    compras_da_copia,
    db,
    documentos_da_compra,
    fornecedores_na_tela,
    orgaos_do_cliente,
)
from contato import tela_compras_parecidas as parecidas
from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from contato.codigo_html_no_texto import sem_codigo_html
from contato.lambdas import compras_banco
from contato.plano_anual import PlanoLido

PASTA = Path(__file__).resolve().parents[1] / "contato"
ORGAO, FORNECEDOR = "18715508000131", "11222333000181"
AGORA = "2026-12-25T23:50:00-03:00"
COM_CODIGO = "Inscrição no curso &quot;Formação Avançada&quot; da S&amp;W, turma de&#8239;2026"
CERTO = 'Inscrição no curso "Formação Avançada" da S&W, turma de 2026'
EMPRESA, EMPRESA_CERTA = "SILVEIRA &amp; DALMAS LTDA", "SILVEIRA & DALMAS LTDA"
NA_PAGINA = html.escape(CERTO)      # o que o navegador mostra como CERTO


@pytest.mark.parametrize("da_fonte, certo", [
    (COM_CODIGO, CERTO), (EMPRESA, EMPRESA_CERTA), ("&#039;Praça do PAC&#039; &#x27;x&#X27;", "'Praça do PAC' 'x'"), ("&amp;quot;Bebê a Bordo&amp;quot;", '"Bebê a Bordo"'),
    ("lote 1 &#150; 2 e temperatura &#8805; 5", "lote 1 – 2 e temperatura ≥ 5"), ("a&nbsp;b", "a b"), ("linha&#13;&#10;outra", "linha\r\noutra"),
    ("FULANO&LTDA", "FULANO&LTDA"), ("P&D; manutenção", "P&D; manutenção"), ("A & B; C", "A & B; C"), ("&notit; &xyz;", "&notit; &xyz;"), ("?a=1&copy=2", "?a=1&copy=2"),
    ("sem nada", "sem nada"), ("", ""), (None, None), (12, 12)])
def test_o_codigo_vira_o_sinal_e_o_resto_fica_como_esta(da_fonte, certo):
    assert sem_codigo_html(da_fonte) == certo and sem_codigo_html(certo) == certo


# ----------------------------------------------------------------------------------------------------------------------------- a entrada

@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    acesso.criar_usuario(conexao, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central", senha_clara="c" * 40)
    yield conexao
    conexao.close()


def _gravada_como_no_ar(con, chave=f"{ORGAO}-1-000158/2026"):
    con.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, orgao, unidade, ano_da_compra, numero_da_compra, objeto, publicada_em, lido_em, atualizado_em) "
                "VALUES (%s, %s, 'MUNICIPIO DE CONTAGEM', 'Secretaria Municipal de Saúde', 2026, '158', %s, '2026-06-01', %s, %s)", (chave, ORGAO, COM_CODIGO, AGORA, AGORA))
    return chave


def _da_captacao(chave, **mais):
    return {"chave_origem": chave, "cnpj_orgao": ORGAO, "orgao": "MUNICIPIO DE CONTAGEM", "unidade": "Secretaria Municipal de Saúde", "numero_da_compra": "158", "objeto": COM_CODIGO,
            "publicada_em": "2026-06-01", **mais}


def test_a_copia_da_noite_conserta_a_compra_ja_gravada_e_a_nova_entra_certa(con):
    chave = _gravada_como_no_ar(con)
    linhas = [compras_da_copia.linha_do_piloto(_da_captacao(k)) for k in (chave, f"{ORGAO}-1-000159/2026")]
    primeira, segunda = (banco_do_piloto.gravar_compras_da_lista(con, linhas, ciclo="2026-12-26") for _ in range(2))
    assert (primeira["mudadas"], primeira["novas"]) == (1, 1) and segunda["iguais"] == 2
    assert {l["objeto"] for l in con.execute("SELECT objeto FROM compra_publicada_do_orgao").fetchall()} == {CERTO}


def test_a_compra_de_orgao_fora_da_lista_entra_certa(con):
    fora = compras_da_copia.de_fora_do_piloto(_da_captacao("99999999000191-1-000001/2026", cnpj_orgao="99999999000191", orgao="CONSÓRCIO A &amp; B"))
    orgaos_do_cliente.registrar_compras_de_fora(con, [fora], "2026-12-26")
    linha = con.execute("SELECT orgao, objeto FROM compra_de_orgao_fora_da_lista").fetchone()
    assert (linha["orgao"], linha["objeto"]) == ("CONSÓRCIO A & B", CERTO)


def test_a_copia_da_noite_conserta_o_contrato_e_o_nome_da_empresa(con):
    contrato = {"fonte": "pncp", "chave_origem": f"{ORGAO}-2-000010/2026", "cnpj_orgao": ORGAO, "unidade": "Secretaria Municipal de Saúde", "objeto": COM_CODIGO, "fornecedor": EMPRESA,
                "fornecedor_cnpj": FORNECEDOR, "valor_final": 10.0}
    con.execute("INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, secretaria, objeto, valor, fornecedor_cnpj, fornecedor, cancelada, copiado_em, atualizado_em) "
                "VALUES ('pncp', %s, %s, 'Secretaria Municipal de Saúde', %s, 10, %s, %s, 0, %s, %s)", (contrato["chave_origem"], ORGAO, COM_CODIGO, FORNECEDOR, EMPRESA, AGORA, AGORA))
    primeira, segunda = (compras_contratos.gravar_lidos(con, [contrato], []) for _ in range(2))
    assert primeira["contratos_mudados"] == 1 and segunda["contratos_mudados"] == 0
    linha = con.execute("SELECT objeto, fornecedor FROM contrato_do_cliente").fetchone()
    assert (linha["objeto"], linha["fornecedor"]) == (CERTO, EMPRESA_CERTA)


def test_a_compra_de_outro_orgao_o_plano_e_o_nome_do_arquivo_entram_certos(con):
    compra = {"chave_origem": "99999999000191-1-000001/2026", "cnpj_orgao": "99999999000191", "orgao": "CÂMARA DE A &amp; B", "objeto": COM_CODIGO, "esfera": "municipal", "uf": "MG"}
    assert compras_banco.executar(con, "compra_de_fora.gravar", {"compra": compra})["gravada"] is True
    linha = con.execute("SELECT orgao, objeto FROM compra_publicada_do_orgao").fetchone()
    assert (linha["orgao"], linha["objeto"]) == ("CÂMARA DE A & B", CERTO)
    item = {**dict.fromkeys(banco_do_piloto.COLUNAS_ITEM), "numero_item": 1, "descricao": COM_CODIGO, "valor_total": 5.0}
    plano = PlanoLido("PCA-TESTE/2026", ORGAO, 2026, dict.fromkeys(("unidade_codigo", "unidade", "publicado_em", "atualizado_no_portal_em")), [item])
    assert (banco_do_piloto.gravar_plano(con, plano).novos, banco_do_piloto.gravar_plano(con, plano).sem_mudanca) == (1, True)
    assert con.execute("SELECT descricao FROM item_do_plano_anual").fetchone()["descricao"] == CERTO
    chave = _gravada_como_no_ar(con)
    documentos_da_compra.gravar(con, chave_compra=chave, atualizada_no_portal_em=None, arquivos_na_lista=1, completa=True, arquivos=[
        {"sequencial_documento": 1, "tipo_id": 2, "tipo_nome": "Edital", "titulo": "Edital S&amp;W.pdf", "situacao": "nao_citou"}])
    assert con.execute("SELECT titulo FROM documento_da_compra").fetchone()["titulo"] == "Edital S&W.pdf"


# ------------------------------------------------------------------------------------------------------------------------------- a tela

def test_a_busca_mostra_o_sinal_da_compra_ainda_gravada_com_o_codigo(con):
    _gravada_como_no_ar(con)
    con.execute("INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, objeto, fornecedor_cnpj, fornecedor, copiado_em, atualizado_em) "
                "VALUES ('pncp', 'CT-1/2026', %s, %s, %s, %s, %s, %s)", (ORGAO, COM_CODIGO, FORNECEDOR, EMPRESA, AGORA, AGORA))
    fonte = tela.fonte_direta(con)
    uid = con.execute("SELECT id FROM usuario").fetchone()["id"]
    pedido = {"rawPath": tela.BASE_PADRAO + "/busca", "requestContext": {"http": {"method": "GET"}}, "rawQueryString": "q=Formação",
              "cookies": [f"{tela.COOKIE}={tela.abrir_sessao('x' * 40, uid)}"]}
    pagina = tela.tratar(pedido, fonte, "x" * 40)["body"]
    assert pagina.count(NA_PAGINA) == 2 and "Fornecedor: SILVEIRA &amp; DALMAS LTDA" in pagina and "&amp;quot;" not in pagina and "&amp;amp;" not in pagina


def test_os_cartoes_das_compras_parecidas_e_os_contratos_da_empresa_mostram_o_sinal():
    compra = {"chave_compra": f"{ORGAO}-1-000158/2026", "objeto": COM_CODIGO, "numero_da_compra": "158", "ano_da_compra": 2026, "orgao": "CÂMARA DE A &amp; B", "onde": "MG", "documentos": None}
    cartao = parecidas._cartoes({"compras": [compra]}, "estudo_tecnico", "compra", None)
    assert cartao.count(NA_PAGINA) == 2 and "CÂMARA DE A &amp; B - MG" in cartao
    daqui = {"objeto": COM_CODIGO, "numero": "1/2026", "secretaria": None, "valor": 1, "assinado_em": None, "vigencia_fim": None}
    de_fora = {"objeto": COM_CODIGO, "orgao": "CÂMARA DE A &amp; B", "municipio": "Betim", "uf": "MG", "valor_final": 1, "assinada_em": None, "fim": None}
    for linha in (cartao, fornecedores_na_tela._contrato(daqui), fornecedores_na_tela._contrato_de_fora(de_fora)):
        assert NA_PAGINA in linha and "&amp;quot;" not in linha and "&amp;amp;" not in linha


def test_o_sinal_que_volta_nao_vira_marcacao_na_pagina():
    assert visual._e("&lt;script&gt;alert(1)&lt;/script&gt;") == "&lt;script&gt;alert(1)&lt;/script&gt;"
    assert visual._e('" onfocus=&quot;x&quot;') == "&quot; onfocus=&quot;x&quot;"


def test_so_a_porta_da_tela_escapa_texto():
    """A tela nova que escapar por conta própria volta a mostrar o código. Todas usam o _e de contato/tela_visual.py."""
    por_conta = {arquivo.name: re.findall(r"html\.escape\(|\bescape\(", arquivo.read_text(encoding="utf-8")) for arquivo in sorted(PASTA.glob("*tela*.py"))}
    assert {nome: len(achados) for nome, achados in por_conta.items() if achados} == {"tela_visual.py": 1}
