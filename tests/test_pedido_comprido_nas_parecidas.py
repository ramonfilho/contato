"""O pedido comprido na procura de compras parecidas: até 2.000 letras são lidas, e a página diz quando não leu tudo.

A procura lia só as 500 primeiras letras do pedido, sem avisar. Num pedido de 22 linhas as 3 últimas ficavam de fora, e a compra que aparecia na frente era a de outro assunto.
"""
from __future__ import annotations

import html
import re

import pytest

from contato import compras_para_escolher, juiz_da_base_de_leitura as juiz, palavra_certa, tela_compras_parecidas as pagina, tela_do_piloto as tela
from tests.test_compra_em_andamento import banco, certo, piloto, quem  # noqa: F401
from tests.test_compras_para_escolher import _compra
from tests.test_porta_do_cpf import NUMEROS, _sem_pedaco
from tests.test_tela_da_compra import site  # noqa: F401

ESCRITORIO = ["caneta esferográfica azul", "caneta esferográfica preta", "caneta esferográfica vermelha", "lápis preto número 2", "borracha branca macia", "apontador com depósito",
              "régua de 30 centímetros", "tesoura escolar sem ponta", "cola branca de 90 gramas", "papel sulfite A4 branco", "clipe de metal número 2", "grampeador de mesa", "grampo 26/6 galvanizado",
              "pasta suspensa parda", "envelope pardo A4", "marca-texto amarelo", "fita adesiva transparente", "bloco de recado adesivo"]
SAUDE = ["desfibrilador externo automático", "ventilador pulmonar para UTI", "monitor multiparâmetro", "bomba de infusão"]
AVISO = re.compile(r"A procura leu as primeiras (\d+) das (\d+) linhas do pedido\.")


def abrir(usuario: int, textos: list[str]) -> int:
    r = certo("pedido.abrir", usuario_id=usuario, secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": "2", "texto": t, "unidade": "unidade"} for t in textos])
    assert r["aberto"], r
    return r["id"]


@pytest.fixture
def lidos(monkeypatch):
    """O texto que cada procura manda para o modelo do sentido e para a pergunta da melhor compra."""
    textos: list[str] = []
    # sem "branca" em título nenhum do teste, a palavra vira "branco" antes da procura (contato/palavra_certa.py, com teste próprio). Aqui a conta é só das linhas lidas
    monkeypatch.setattr(palavra_certa, "corrigir", lambda _con, texto: {"texto": texto, "trocas": {}})
    monkeypatch.setattr(tela, "vetor_do_pedido", lambda objeto, *a, **k: textos.append(objeto) or (None, {"erro": "sem vetor no teste"}))
    monkeypatch.setattr(tela, "julgar_candidatas", lambda objeto, candidatas, **_: textos.append(objeto) or {"escolha": None, "custo_usd": 0.0})
    return textos


def comprido(quantas: int = 22) -> list[str]:
    return [f"{t}, na embalagem de fábrica, com nota fiscal, garantia de um ano e entrega na farmácia central" for t in (ESCRITORIO + SAUDE)[:quantas]]


def test_a_procura_le_as_linhas_do_fim_e_a_compra_certa_vem_na_frente(banco, quem, site, lidos, monkeypatch):  # noqa: F811
    # com 26 itens nenhuma compra tem metade das palavras do pedido, e quem acha as duas são os nomes da coisa que o modelo diz (contato/nomes_da_coisa.py)
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/parametro")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda _nome: "chave")
    monkeypatch.setattr(juiz, "nomes_da_coisa", lambda *_a: {"nomes": ["caneta esferográfica", "ventilador pulmonar"], "comum": None, "custo_usd": 0.0})
    monkeypatch.setattr(tela, "dizer_as_relacoes", lambda _objeto, compras, **_: {"relacao": {c["chave"]: "igual" for c in compras}, "custo_usd": 0.0, "ms": 1})
    escritorio = _compra(banco, 1, "Aquisição de material de escritório: caneta esferográfica, lápis, borracha, clipe e grampo")
    saude = _compra(banco, 2, "Aquisição de desfibrilador externo automático, ventilador pulmonar, monitor multiparâmetro e bomba de infusão")
    corpo = site.pagina("saude", "/compras-parecidas", f"processo={abrir(quem['saude'], ESCRITORIO + SAUDE)}&lista=1")
    assert set(lidos) == {"; ".join(ESCRITORIO + SAUDE)}
    assert corpo.index(saude) < corpo.index(escritorio) and not AVISO.search(corpo)


def test_o_pedido_que_nao_coube_diz_quantas_linhas_a_procura_leu(banco, quem, site, lidos):  # noqa: F811
    _compra(banco, 1, "Aquisição de material de escritório: caneta esferográfica, lápis, borracha, clipe e grampo")
    linhas = comprido()
    compra = abrir(quem["saude"], linhas)
    corpo = site.pagina("saude", "/compras-parecidas", f"processo={compra}&lista=1")
    lidas, todas = map(int, AVISO.search(corpo).groups())
    assert todas == 22 and 10 < lidas < 22 and "escreva o nome delas na caixa" in corpo
    assert set(lidos) == {"; ".join(linhas[:lidas])}, "o texto lido é o das linhas que o aviso conta, inteiras"
    assert len("; ".join(linhas[:lidas + 1])) > pagina.TAMANHO_DO_TEXTO >= len("; ".join(linhas[:lidas])), "não cabia mais nenhuma"
    caixa = re.search(r'<textarea id="cp-texto"[^>]*>(.*?)</textarea>', corpo, re.S)[1]
    de_novo = html.unescape(site.abre("saude", "/compras-parecidas", campos={"processo": str(compra), "tipo": "estudo_tecnico", "acao": "buscar", "texto": "bomba de infusão"})["body"])
    assert "bomba de infusão" in de_novo and not AVISO.search(de_novo), "a pessoa escreveu outro texto, e a procura leu tudo o que ela escreveu"
    igual = html.unescape(site.abre("saude", "/compras-parecidas", campos={"processo": str(compra), "tipo": "estudo_tecnico", "acao": "buscar", "texto": caixa})["body"])
    assert AVISO.search(igual), "ela clicou em Procurar de novo sem mudar a caixa, e as outras linhas continuam sem ser lidas"


@pytest.mark.parametrize("numero", NUMEROS)
def test_o_pedido_comprido_nao_deixa_pedaco_de_cpf_na_procura(banco, quem, site, lidos, numero):  # noqa: F811
    """O número cai em volta do corte de 2.000 letras, e nenhum pedaço dele chega ao modelo nem ao que fica guardado."""
    cheia = "; ".join(["palavra " * 60] * 4).strip()
    for antes in range(0, len(numero) + 6, 3):
        sobra = pagina.TAMANHO_DO_TEXTO - len(" ".join(cheia.split())) - 2 - antes
        textos = [*(["palavra " * 60] * 4), f"{'palavra ' * 60}"[:sobra - 1].strip() + f" {numero}", "caneta azul"]
        compra = abrir(quem["saude"], textos)
        site.pagina("saude", "/compras-parecidas", f"processo={compra}&lista=1")
        assert lidos
        for texto in lidos:
            _sem_pedaco(texto)
        lidos.clear()
        certo("compras_para_escolher.escolher", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico", origem="sem_modelo", mostradas=[],
              texto_buscado=certo("compras_para_escolher.pedido", usuario_id=quem["saude"], processo_id=compra)["texto"])
        guardado = certo("compras_para_escolher.modelo", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")
        _sem_pedaco(guardado["escolha"]["texto_buscado"])


def test_o_texto_mais_comprido_da_caixa_cabe_no_envio(banco, quem, site, lidos):  # noqa: F811
    """2.000 letras, todas com acento, ocupam 6 vezes mais no envio. Quando ele passava do limite, a página recusava tudo o que a pessoa escreveu."""
    _compra(banco, 1, "Aquisição de material de escritório: caneta esferográfica, lápis, borracha, clipe e grampo")
    texto = ("ção" * 700)[:pagina.TAMANHO_DO_TEXTO]
    r = site.abre("saude", "/compras-parecidas", campos={"processo": str(abrir(quem["saude"], ["caneta azul"])), "tipo": "estudo_tecnico", "acao": "buscar", "texto": texto, "lista": "x" * 6000})
    assert r["statusCode"] == 200 and texto in html.unescape(r["body"]) and lidos[0] == texto
    assert compras_para_escolher.TAMANHO_DO_TEXTO[1] == pagina.TAMANHO_DO_TEXTO, "a página e a função do banco leem o mesmo tanto"


def test_o_calculo_do_sentido_le_so_o_comeco_do_pedido_comprido(monkeypatch):
    """O cálculo cresce com o texto, e um pedido de 1.844 letras passava dos 3 segundos no ar (28/12/2026). O corte é numa palavra inteira, e o pedido curto vai como veio."""
    from contato import tela_do_piloto, vetor_de_sentido
    lidos = []
    monkeypatch.setattr(tela_do_piloto, "_VETORES_FEITOS", {})
    monkeypatch.setattr(vetor_de_sentido, "calcular_um", lambda texto, _invocar=None: (lidos.append(texto), ([0.1] * vetor_de_sentido.DIMENSOES, {"custo_usd": 0.0}))[1])
    comprido = "postes de concreto para a iluminação das praças " * 40
    for pedido in ("postes  de concreto", comprido, comprido + " e das escolas"):
        assert tela_do_piloto.vetor_do_pedido(pedido)[0]
    assert lidos[0] == "postes de concreto" and len(lidos) == 2 and 250 < len(lidos[1]) <= tela_do_piloto.LETRAS_NO_SENTIDO and comprido.startswith(lidos[1] + " ")
