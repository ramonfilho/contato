"""O nome da compra com o que a pessoa escreveu, e o botão Continuar, que abre a tela em que ela parou (contato/onde_parou.py)."""
import re

import pytest

from contato import onde_parou
from contato import tela_da_compra as tc
from tests.test_complemento_pela_tela import _campos, pedido, saude, semear_plano  # noqa: F401 - o pedido já aberto
from tests.test_pedido_pelo_catalogo import abre, con, fonte, sessao_de, tok, tratar  # noqa: F401


def _item(texto, quantidade="1", unidade="unidade"):
    return {"texto": texto, "quantidade": quantidade, "unidade": unidade}


@pytest.mark.parametrize("itens, nome", [
    ([_item("bolas de tênis de mesa", "100.000"), _item("propulsor da Starship")], "100 bolas de tênis de mesa e propulsor da Starship"),
    ([_item("papel", "500", "pacote"), _item("starship", "10"), _item("caneta"), _item("lápis")], "Papel (500 pacotes), 10 starship e mais 2"),
    ([_item("areia", "2.5", "metro cúbico")], "Areia (2,5 metro cúbico)"),
    ([_item("  exame de \n sangue ", "1", None)], "Exame de sangue"),
])
def test_o_nome_e_o_texto_da_pessoa(itens, nome):
    assert onde_parou.nome_da_compra(itens, len(itens)) == nome


def test_o_cpf_nao_entra_no_nome_e_o_texto_comprido_para_numa_palavra():
    cpf = "123.456.789-" + "09"
    assert cpf not in (nome := onde_parou.nome_da_compra([_item(f"exame de {cpf}"), _item("fralda " * 60)], 2)) and nome.endswith("fralda…") and len(nome) < 300


def _botao(corpo):
    """(o que diz, para onde leva) do botão da primeira compra da lista."""
    destino, texto = re.search(r'<li class="linha-compra.*?<a class="br-button [^"]*" href="([^"]+)">([^<]+)</a></li>', corpo, re.DOTALL).groups()
    return texto, destino.replace("&amp;", "&")


def test_a_compra_aberta_continua_no_complete_o_pedido_ate_ele_ser_confirmado(con, fonte, saude, pedido):  # noqa: F811
    con.execute("UPDATE processo SET titulo = 'Pedido de 20 x PAPEL DO CATALOGO' WHERE id = %s", (pedido,))          # o nome é lido na hora, e por isso a compra de antes também muda
    lista = tratar(fonte, "/compras", sessao=saude)["body"]
    texto, destino = _botao(lista)
    assert texto == "Continuar" and destino.endswith(f"/completar?processo={pedido}")
    assert "<strong>20 papel sulfite a4</strong>" in lista and "PAPEL DO CATALOGO" not in lista and onde_parou.CONFERIR in lista and "Etapa 2 de 9" in lista
    pagina = tratar(fonte, "/compra", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert "<h1>20 papel sulfite a4</h1>" in pagina and f'/completar?processo={pedido}">Continuar</a>' in pagina and "Falta escolher a compra" not in pagina
    assert pedido in tratar(fonte, "/compras", consulta="busca=catalogo", sessao=saude)["body"], "a busca pelo nome do catálogo continua achando"

    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    feito = tratar(fonte, "/completar", "POST", _campos(corpo) | {"token": tok(saude), "processo": pedido, "acao": "confirmar", "endereco": "Rua Dois, 225", "dotacao": "registro"}, sessao=saude)
    assert feito["statusCode"] == 303, re.findall(r"Nada foi gravado[^<]*", feito["body"])
    lista = tratar(fonte, "/compras", sessao=saude)["body"]
    texto, destino = _botao(lista)
    assert texto == "Continuar" and f"/compra?processo={pedido}" in destino and "Falta escolher a compra que serve de modelo." in lista
    assert con.execute("SELECT titulo FROM processo WHERE id = %s", (pedido,)).fetchone()["titulo"].endswith("PAPEL DO CATALOGO"), "o título gravado, que os documentos levam, não muda"


def test_quem_nao_esta_com_a_vez_so_abre_a_compra(con, fonte, pedido):  # noqa: F811
    texto, destino = _botao(tratar(fonte, "/compras", sessao=sessao_de(fonte, "central"))["body"])
    assert texto == "Abrir a compra" and f"/compra?processo={pedido}" in destino


@pytest.mark.parametrize("etapa, momento, vai", [
    ("modelo", "escolher", "/compra?"), ("estudo-tecnico", "escrever", "/documento?"), ("estudo-tecnico", "justificar", "/compra?"), ("estudo-tecnico", "completar", "/completar?"),
    ("pesquisa-de-precos", "conferir", "/precos?"), ("pesquisa-de-precos", "aprovar", "/compra?"), ("termo-de-referencia", "corrigir", "/documento?"), ("edital", "escrevendo", "/documento?"),
    ("aprovacoes", "juridico", "/liberacoes?"), ("requisicao", "orcamento", "/liberacoes?"), ("pronto", "numeros", "/publicar?")])
def test_depois_de_confirmado_continuar_abre_a_etapa_de_agora(etapa, momento, vai):
    assert vai in tc.continua_em("/b", 7, {"etapa": etapa, "momento": momento}, False)
    assert tc.continua_em("/b", 7, {"etapa": etapa, "momento": momento}, True) == "/b/completar?processo=7"


def test_a_leitura_da_funcao_de_antes_nao_muda_nada():
    """No minuto entre a troca das duas funções, a compra chega sem o nome e sem o completado."""
    compra = {"processo": {"titulo": "Pedido de 3 x PAPEL"}}
    assert onde_parou.nome(compra) == "Pedido de 3 x PAPEL" and not onde_parou.falta_completar(compra, {"momento": "escolher", "numero": 2})


def test_a_ultima_compra_de_quem_le_fica_no_alto_mesmo_com_outra_pessoa(con, fonte, pedido):  # noqa: F811
    saude, central = sessao_de(fonte, "saude"), sessao_de(fonte, "central")
    assert abre(fonte, saude, [("caneta", "1")], escolhas={1: "material:1002"})["statusCode"] == 303
    titulos = lambda sessao, consulta="": re.findall(r"<h2 id=\"g-[a-z]+\">([^<]+)</h2>", tratar(fonte, "/compras", consulta=consulta, sessao=sessao)["body"])  # noqa: E731
    lista = tratar(fonte, "/compras", sessao=saude)["body"]
    assert titulos(saude) == ["Sua última compra", "Esperam você (1)"] and lista.index("Caneta") < lista.index("papel sulfite") and lista.count('<li class="linha-compra') == 2
    assert titulos(saude, "situacao=minhas") == ["Esperam você (2)"], "com filtro, a lista é a que a pessoa pediu"
    assert titulos(central) == ["Estão com outras pessoas (2)"], "quem não abriu nenhuma não tem última compra"


@pytest.mark.parametrize(("nome", "textos", "na_faixa"), [
    ("Papel sulfite A4, resma com 500 folhas (exemplo) (6000 resmas) e 8000 Caneta esferográfica azul (exemplo)", ("Papel sulfite A4, resma com 500 folhas (exemplo)", "Caneta esferográfica azul (exemplo)"),
     "Papel sulfite A4, resma com 500 folhas (exemplo)… e mais 1"),          # a compra 742: o texto do primeiro item termina bem no limite, e a unidade dele vem depois
    ("100 BOLINHA TENIS DE MESA OFICIAL 40 MM TRES ESTRELAS BRANCA e 40 camiseta", ("BOLINHA TENIS DE MESA OFICIAL 40 MM TRES ESTRELAS BRANCA", "camiseta"), "100 BOLINHA TENIS DE MESA OFICIAL 40 MM TRES… e mais 1"),
    ("Papel sulfite A4 branco para impressora (500 resmas) e 8000 caneta azul", ("Papel sulfite A4 branco para impressora", "caneta azul"), "Papel sulfite A4 branco para impressora (500… e mais 1"),
    ("Papel sulfite A4 para impressora (500 resmas) e 8000 canetas-tinteiro azuis", ("Papel sulfite A4 para impressora", "canetas-tinteiro azuis"), "Papel sulfite A4 para impressora (500 resmas) e mais 1"),
    ("40 camiseta de malha e papel sulfite A4 branco gramatura 75 (500 resmas)", ("camiseta de malha", "papel sulfite A4 branco gramatura 75"), "40 camiseta de malha e papel sulfite A4 branco gramatura…"),
    ("100 BOLINHA TENIS DE MESA OFICIAL 40 MM TRES ESTRELAS BRANCA, 40 camiseta e mais 1", ("BOLINHA TENIS DE MESA OFICIAL 40 MM TRES ESTRELAS BRANCA", "camiseta", "caneta"), "100 BOLINHA TENIS DE MESA OFICIAL 40 MM TRES… e mais 2"),
    ("Papel sulfite A4 e caneta", ("Papel sulfite A4", "caneta"), "Papel sulfite A4 e caneta"),
])
def test_a_faixa_do_alto_nunca_esconde_que_ha_outro_item(nome, textos, na_faixa):
    from contato.tela_da_compra import nome_curto
    curto = nome_curto(nome, itens=[{"texto": t} for t in textos])
    assert curto == na_faixa and len(curto) <= 58
