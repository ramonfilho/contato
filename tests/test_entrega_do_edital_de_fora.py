"""A entrega do edital de outro órgão ao redator (contato/entrega_do_edital_de_fora.py), sem rede: a busca, o juiz e o portal são falsos."""
from __future__ import annotations

import contextlib
import io
import json
import re
import tempfile
import threading
import time
import urllib.error
import zipfile
from pathlib import Path

import pytest

from contato import entrega_do_edital_de_fora as entrega
from contato import juiz_da_base_de_leitura as juiz
from contato import nuvem
from contato.documentos_da_compra_leitor import Ritmo
from tests import documentos_de_mentira as mentira
from tests.pdf_apoio import pdf_de_teste

TEXTO = "O prazo de entrega da proposta para a compra de material de limpeza é de cinco dias com o aviso da prefeitura. " * 16   # passa de MENOR_DOCUMENTO
OBJETO = "Aquisição de material de limpeza"


def pdf(texto: str) -> bytes:
    with tempfile.TemporaryDirectory() as pasta:
        caminho = Path(pasta) / "a.pdf"
        pdf_de_teste(texto, caminho)
        return caminho.read_bytes()


def compra(n: int, **troca) -> dict:
    return {"chave": f"18457226000181-1-{n:06d}/2026", "objeto": f"material {n}",
            "orgao": "Prefeitura", "municipio": "Betim", "uf": "MG", "semelhanca": 0.5, "forma": "pregao_eletronico", "acima_da_dispensa": False, "grupo": "minas", **troca}


def numero_de(c: dict) -> int:
    return int(c["chave"][17:-5])


class Portal:
    """A lista de arquivos e os arquivos de uma compra. Anota os endereços pedidos."""

    def __init__(self, lista, corpo: bytes = b"", codigo: int = 200, codigo_da_lista: int = 200, grande: bool = False):
        self.lista, self.corpo, self.codigo, self.codigo_da_lista, self.grande, self.pedidos = lista, corpo, codigo, codigo_da_lista, grande, []

    def __call__(self, url, maximo):
        self.pedidos.append(url)
        if url.endswith("/arquivos"):
            return self.codigo_da_lista, json.dumps(self.lista).encode(), False
        return self.codigo, self.corpo, self.grande


def arquivo(n: int, tipo: int = 2, titulo: str = "Edital.pdf", ativo: bool = True) -> dict:
    return {"sequencialDocumento": n, "tipoDocumentoId": tipo, "titulo": titulo, "tipoDocumentoNome": "Edital", "statusAtivo": ativo}


def escolhe(*iguais, parecidas=()):
    """Um juiz falso, com os números das iguais e das parecidas."""
    def julgar(objeto, candidatas):
        julgar.viu = candidatas
        certas = [n for n in iguais if n]
        return {"iguais": certas, "parecidas": list(parecidas), "escolha": candidatas[certas[0] - 1]["chave_compra"] if certas else None, "custo_usd": 0.0004, "resposta": "motivo"}
    return julgar


CHAVE = "18457226000181-1-000002/2026"


@pytest.fixture(autouse=True)
def sem_os_nomes(monkeypatch):
    """A pergunta dos nomes da coisa só sai no teste que a pede."""
    monkeypatch.setattr(entrega, "_nomes_no_prazo", diz())


def diz(*nomes, comum=None, custo=0.0):
    return lambda objeto: {"nomes": list(nomes), "comum": comum, "custo_usd": custo}


def pedir(compras=None, numero=1, **mais):
    return entrega.sugerir(OBJETO, buscar=lambda objeto, registro: compras if compras is not None else [compra(n) for n in range(1, 6)],
                           julgar=mais.pop("julgar", escolhe(numero)), **mais)


def test_uma_busca_so_da_as_3_com_a_do_juiz_na_frente():
    buscas = []

    def buscar(objeto, registro):
        buscas.append((objeto, registro))
        return [compra(n) for n in range(1, 6)]
    r = entrega.sugerir(OBJETO, buscar=buscar, julgar=escolhe(4))
    assert buscas == [(OBJETO, "compra")] and r["situacao"] == "encontradas" and r["custo_do_modelo_usd"] == 0.0004
    assert [(numero_de(c), c["escolhida_pelo_juiz"]) for c in r["compras"]] == [(4, True), (1, False), (2, False)]
    assert set(r["tempos_ms"]) == {"nomes", "busca", "juiz", "total"} and "prova" not in r
    assert [numero_de(c) for c in pedir(compras=[compra(1), compra(2)], numero=1)["compras"]] == [1, 2]   # menos de 3 na busca


def test_nenhuma_do_juiz_ou_da_busca_nao_devolve_compra():
    r = pedir(numero=None)
    assert (r["situacao"], r["compras"]) == ("nenhuma", []) and [numero_de(c) for c in r["recusadas_pelo_juiz"]] == [1, 2, 3]
    vazio = pedir(compras=[], julgar=None)   # sem candidata o juiz nem é chamado
    assert (vazio["situacao"], vazio["compras"], vazio["juiz"]) == ("nenhuma", [], None)


def test_o_juiz_le_so_as_10_primeiras_de_fora_da_cidade_e_o_modo_de_prova_as_devolve():
    julgar = escolhe(10)
    r = pedir(compras=[compra(0, municipio="Contagem"), *[compra(n) for n in range(1, 15)]], julgar=julgar, prova=True)
    assert [c["numero"] for c in julgar.viu] == list(range(1, 11)) and julgar.viu[0]["objeto"] == "material 1"
    assert [numero_de(c) for c in r["prova"]["primeiras"]] == list(range(1, 11)) and r["prova"]["achadas_pela_busca"] == 15
    assert [numero_de(c) for c in r["compras"]] == [10, 1, 2]


def cartoes(r, campo="compras"):
    return [(numero_de(c), c["relacao"], c["escolhida_pelo_juiz"]) for c in r[campo]]


def test_as_iguais_vem_antes_das_parecidas_e_as_que_sobram_ficam_de_reserva():
    dez = [compra(n) for n in range(1, 11)]
    r = pedir(compras=dez, julgar=escolhe(5, 9, 2, 7, 3, 6, parecidas=(1, 8)))
    # na ordem em que o modelo as pôs, da mais votada para a menos
    assert cartoes(r) == [(5, "igual", True), (9, "igual", False), (2, "igual", False)]
    assert cartoes(r, "reserva") == [(7, "igual", False), (3, "igual", False), (6, "igual", False), (1, "parecida", False), (8, "parecida", False)]
    com_vinte = lambda **mais: entrega.sugerir(OBJETO, procurar=lambda textos, comum, registro: [compra(n) for n in range(1, 11)] + [compra(n, a_mais="propria") for n in range(11, 21)], **mais)  # noqa: E731
    r = com_vinte(julgar=escolhe(*range(1, 19), parecidas=(19, 20)))
    assert [c[0] for c in cartoes(r) + cartoes(r, "reserva")] == list(range(1, 16))                    # com as 3 da tela são 15 a conferir
    r = pedir(compras=dez, julgar=escolhe(5, parecidas=(8, 1, 4, 2)))
    assert cartoes(r) == [(5, "igual", True), (8, "parecida", False), (1, "parecida", False)] and cartoes(r, "reserva") == [(4, "parecida", False), (2, "parecida", False)]
    r = pedir(compras=dez, julgar=escolhe(5))      # as seguintes da busca completam as 3, e o cartão diz que elas não têm relação
    assert cartoes(r) == [(5, "igual", True), (1, "nenhuma", False), (2, "nenhuma", False)] and r["reserva"] == []


def test_na_reserva_a_mais_citada_vem_antes_mesmo_sem_dizer_a_forma():
    """O pedido 3 da medida de 25/12/2026, à tarde: a certa, citada pelas 3 respostas, só aparecia pelo contrato, e ficou atrás das que diziam ser licitação."""
    lista = [compra(4, forma=None), *(compra(n) for n in (1, 2, 3, 5))]
    r = pedir(compras=lista, documento="termo_de_referencia", julgar=lambda objeto, numeradas: escolhe(parecidas=[n for certa in (4, 1, 2, 3, 5) for n, c in enumerate(numeradas, 1)
                                                                                                               if c["chave_compra"] == compra(certa)["chave"]])(objeto, numeradas))
    assert [numero_de(c) for c in r["compras"]] == [1, 2, 3] and [numero_de(c) for c in r["reserva"]] == [4, 5]


def test_as_que_so_uma_resposta_citou_fecham_a_lista():
    """Elas são a mesma coisa menos vezes que as outras, e só valem quando faltam iguais e parecidas."""
    dez = [compra(n) for n in range(1, 11)]
    decide = lambda **decisao: lambda objeto, numeradas: {**escolhe(5, parecidas=(8,))(objeto, numeradas), **decisao}  # noqa: E731
    r = pedir(compras=dez, julgar=decide(duvidosas=[2, 9]))
    assert cartoes(r) == [(5, "igual", True), (8, "parecida", False), (2, "parecida", False)] and cartoes(r, "reserva") == [(9, "parecida", False)]
    # sem nenhuma que a maioria sustente, elas não bastam: a página diz que não achou
    r = pedir(compras=dez, julgar=lambda objeto, numeradas: {**escolhe()(objeto, numeradas), "duvidosas": [2]})
    assert r["situacao"] == "nenhuma"


def test_uma_compra_de_cada_orgao_antes_da_segunda_do_mesmo():
    """O órgão que não publicou o documento de uma compra quase nunca publicou o da outra, e abrir a segunda dele gasta a vez de outro órgão."""
    de = lambda n, orgao, **mais: compra(n, chave=f"{orgao:014d}-1-{n:06d}/2026", **mais)  # noqa: E731
    lista = [de(1, 10), de(2, 10), de(3, 20), de(4, 10), de(5, 30), de(6, 20)]
    r = pedir(compras=lista, julgar=escolhe(1, 2, 3, 4, 5, parecidas=(6,)))
    assert [numero_de(c) for c in r["compras"]] == [1, 3, 5] and [numero_de(c) for c in r["reserva"]] == [2, 4, 6]      # e a igual continua antes da parecida
    assert [numero_de(c) for c in pedir(compras=lista, julgar=escolhe(2, 1, 3))["compras"]] == [2, 3, 1]      # a mais votada do órgão é a que vem antes


def test_so_com_parecidas_elas_aparecem_sem_nenhuma_marcada():
    r = pedir(julgar=escolhe(parecidas=(4, 2)))
    assert r["situacao"] == "encontradas" and cartoes(r) == [(4, "parecida", False), (2, "parecida", False), (1, "nenhuma", False)] and r["reserva"] == []
    r = pedir(julgar=escolhe())
    assert (r["situacao"], r["compras"]) == ("nenhuma", []) and cartoes(r, "recusadas_pelo_juiz") == [(n, "nenhuma", False) for n in (1, 2, 3)]


def test_a_que_tem_o_documento_vem_antes_da_que_nao_tem():
    lista = [compra(1), compra(2, forma="dispensa"), compra(3, forma=None), compra(4), compra(5)]

    def com(vistos, julgar):
        por_chave = {compra(n)["chave"]: tem for n, tem in vistos.items()}
        return entrega.sugerir(OBJETO, documento="termo_de_referencia", buscar=lambda o, reg: lista, julgar=julgar, ja_vistos=lambda chaves, documento, serve: por_chave)
    # a ordem que o modelo lê já vem com as que costumam ter: 1, 4, 5 (pregão), 3 (sem forma) e 2 (dispensa). A escolha 5 é a da compra 2
    assert cartoes(com({}, escolhe(5, 1, 4))) == [(1, "igual", True), (3, "igual", False), (2, "igual", False)]
    # a que se sabe que tem passa na frente da mais votada, e a que se sabe que não tem vai para o fim, sem marca
    assert [(numero_de(c), c.get("tem_o_documento"), c["escolhida_pelo_juiz"]) for c in com({2: True, 1: False}, escolhe(2, 1, 5))["compras"]] == [(2, True, True), (4, None, False), (1, False, False)]
    # sem o modelo, e com ele recusando todas, a ordem é a mesma
    def quebra(*_):
        raise juiz.ErroDoJuiz("HTTP 529")
    assert [numero_de(c) for c in com({2: True, 1: False}, quebra)["primeiras_da_busca"]] == [numero_de(c) for c in com({2: True, 1: False}, escolhe())["recusadas_pelo_juiz"]] == [2, 4, 5]
    r = com({1: False}, escolhe(1))      # a única igual não tem o documento: nenhuma sai marcada
    assert cartoes(r) == [(1, "igual", False), (4, "nenhuma", False), (5, "nenhuma", False)]
    r = com({1: False, 4: False}, escolhe(1, 2, parecidas=(3,)))      # a parecida que pode ter o documento passa na frente das iguais que não têm
    assert cartoes(r) == [(5, "parecida", False), (1, "igual", False), (4, "igual", False)] and r["reserva"] == []


def test_a_busca_sai_com_o_pedido_e_com_cada_nome_da_coisa():
    """24/12/2026: só o nome da coisa achava 11 compras, e o pedido inteiro, com o motivo e o lugar, nenhuma."""
    achadas = {OBJETO: [compra(1, semelhanca=0.4), compra(2, semelhanca=0.3), compra(9, semelhanca=0.9, uf="SP", grupo="brasil")],
               "limpeza": [compra(2, semelhanca=0.8), compra(3, semelhanca=0.4), compra(1, semelhanca=0.2)], "faxina": [compra(4, semelhanca=0.35)]}
    buscas = []

    def buscar(objeto, registro):
        buscas.append(objeto)
        return achadas[objeto]
    juntas = entrega.procura_com(buscar)([OBJETO, "limpeza", "faxina"], None, "compra")
    # vale a maior das notas, no empate a soma, e Minas continua na frente (Decisão 17)
    assert [numero_de(c) for c in juntas] == [2, 1, 3, 4, 9] and sorted(buscas) == sorted(achadas)
    buscas.clear()
    for sem_nome in ([], [OBJETO.upper()]):
        assert [numero_de(c) for c in entrega.sugerir(OBJETO, nomes=sem_nome, buscar=buscar, julgar=escolhe(1, 2, 3))["compras"]] == [1, 2, 9]
    assert buscas == [OBJETO, OBJETO]      # sem o nome, ou com o nome igual ao pedido, a busca é uma só
    muitas = [compra(n) for n in range(1, 41)]
    assert len(entrega.procura_com(lambda o, r: muitas[:20] if o == OBJETO else muitas[20:])([OBJETO, "limpeza"], None, "compra")) == entrega.LIMITE_POR_GRUPO


def test_com_os_nomes_prontos_o_modelo_nao_e_perguntado_de_novo():
    """25/12/2026: a pergunta dos nomes corria antes da busca de fora e somava 1 segundo a ela (Decisão 238). A página já manda os que pediu junto da busca de Contagem."""
    recebidos = []

    def procurar(textos, comum, registro):
        recebidos.append((textos, comum, registro))
        return [compra(1)]
    r = entrega.sugerir(OBJETO, nomes=["limpeza", "faxina"], comum="material de escritório", procurar=procurar, julgar=escolhe(1), nomear=lambda objeto: pytest.fail("não se pergunta"))
    assert recebidos == [([OBJETO, "limpeza", "faxina"], "material de escritório", "compra")] and set(r["tempos_ms"]) == {"busca", "juiz", "total"}
    assert (r["nomes"], r["comum"], r["custo_do_modelo_usd"]) == (["limpeza", "faxina"], "material de escritório", 0.0004)
    r = entrega.sugerir(OBJETO, procurar=procurar, julgar=escolhe(1), nomear=diz("limpeza", comum="sabão", custo=0.0001))      # sem eles, a função os pergunta
    assert recebidos[1] == ([OBJETO, "limpeza"], "sabão", "compra") and r["custo_do_modelo_usd"] == 0.0005 and "nomes" in r["tempos_ms"]
    for ruins in ({"nomes": "limpeza"}, {"nomes": ["a"] * 16}, {"nomes": [1]}, {"nomes": ["x" * 121]}, {"nomes": [], "comum": 3}):
        with pytest.raises(entrega.EntradaInvalida, match="nomes sao"):
            entrega.sugerir(OBJETO, **ruins)


def test_no_edital_de_dispensa_e_de_credenciamento_a_busca_leva_tambem_a_palavra_da_forma():
    """25/12/2026: num pedido de credenciamento, a busca só pelo nome da coisa trazia pregões, e a regra das Decisões 143 e 144 os recusa."""
    textos = []
    procurar = lambda recebidos, comum, registro: textos.append(recebidos) or [compra(1)]  # noqa: E731
    for mais in ({"forma": "credenciamento"}, {"forma": "dispensa"}, {"forma": "pregao_eletronico"}, {}, {"forma": "credenciamento", "documento": "termo_de_referencia"}):
        entrega.sugerir(OBJETO, nomes=["limpeza", "faxina"], comum="sabão", procurar=procurar, julgar=escolhe(1), **mais)
    entrega.sugerir(OBJETO, nomes=[], forma="credenciamento", procurar=procurar, julgar=escolhe(1))
    sempre = [OBJETO, "limpeza", "faxina"]
    assert textos == [[*sempre, "credenciamento limpeza", "credenciamento sabão"], [*sempre, "dispensa limpeza", "dispensa sabão"], *[sempre] * 3, [OBJETO]]


def test_alem_das_primeiras_o_modelo_le_as_que_a_forma_diz_que_tem_o_documento_e_as_da_coisa_mais_comum():
    """25/12/2026: o pregão entrega o edital em 82 de cada 100 compras abertas, e a dispensa em 18. O pregão da mesma coisa que ficava atrás das primeiras não era lido."""
    primeiras = [compra(n, forma=None) for n in range(1, 13)]
    a_mais = [compra(n, a_mais="propria", forma=forma) for n, forma in ((21, "dispensa"), (22, "pregao_eletronico"), (23, "concorrencia_eletronica"), (24, None))]
    comuns = [compra(n, a_mais="comum", forma=None) for n in range(31, 41)] + [compra(3, a_mais="comum")]
    lidas = lambda **mais: [numero_de(c) for c in entrega.sugerir(OBJETO, prova=True, procurar=lambda *_: [*primeiras, *a_mais, *comuns], julgar=escolhe(1), **mais)["prova"]["primeiras"]]  # noqa: E731
    assert lidas() == [22, 23, *range(1, 11), *range(31, 37)]                    # as de forma que costuma ter o documento na frente (Decisão 203)
    assert lidas(forma="dispensa") == [21, *range(1, 11), *range(31, 37)]        # quem pede dispensa recebe as dispensas, e a licitação sai pela regra da forma
    muitos = [compra(n, a_mais="propria") for n in range(50, 70)]
    assert len(entrega.as_primeiras([*primeiras, *muitos], "edital", None, entrega.ler_regra())[0]) == 10 + entrega.MAIS_PELA_FORMA


def test_sem_os_nomes_a_busca_sai_so_com_o_pedido(capsys):
    def quebra(objeto):
        raise juiz.ErroDoJuiz("HTTP 529")
    buscas = []
    r = entrega.sugerir(OBJETO, buscar=lambda o, reg: buscas.append(o) or [compra(1)], julgar=escolhe(1), nomear=quebra)
    assert r["situacao"] == "encontradas" and buscas == [OBJETO] and "529" in capsys.readouterr().err


def test_a_falha_de_uma_das_buscas_nao_derruba_a_outra():
    def buscar(objeto, registro):
        if objeto == caiu or caiu == "as duas":
            raise entrega.BuscaFalhou("o indice nao foi lido")
        return [compra(1)]
    for caiu in (OBJETO, "limpeza"):
        assert entrega.sugerir(OBJETO, nomear=diz("limpeza"), buscar=buscar, julgar=escolhe(1))["situacao"] == "encontradas"
    caiu = "as duas"
    assert entrega.sugerir(OBJETO, nomear=diz("limpeza"), buscar=buscar, julgar=escolhe(1))["situacao"] == "busca_falhou"


def test_o_modelo_le_so_o_comeco_do_objeto_comprido_e_a_consulta_custa_menos_de_1_centavo():
    """O teto é do Ramon (22/12/2026, 11:24:08). Em 24/12/2026 uma busca de fora custou US$ 0,0090, por causa de objetos de milhares de letras."""
    julgar = escolhe(1)
    r = pedir(compras=[compra(n, objeto="material de limpeza " * 300) for n in range(1, 31)], julgar=julgar)
    assert len(r["compras"][0]["objeto"]) == 6000 and {len(c["objeto"]) for c in julgar.viu} == {entrega.LETRAS_PARA_O_MODELO}      # o cartão continua com ele inteiro
    quantas = entrega.CANDIDATAS_COM_30 + entrega.MAIS_PELA_FORMA + entrega.MAIS_COMUNS
    letras = len(juiz.pergunta(OBJETO, [{"numero": n, "objeto": "x" * entrega.LETRAS_PARA_O_MODELO} for n in range(1, quantas + 1)])) + len(juiz.SISTEMA_DE_FORA)
    # todas as compras com o objeto no limite, 0,6 token por letra e uma resposta de 300 tokens, com 5 perguntas. A de Contagem custou no máximo US$ 0,0021, e os nomes, 0,0002
    assert juiz.VOTOS_DE_FORA * juiz.custo_em_dolar({"input_tokens": 0.6 * letras, "output_tokens": 300}) + 0.0021 + 0.0002 < 0.01


def test_o_nome_da_coisa_vai_sem_cpf_para_a_busca():
    buscas = []
    com_cpf = "limpeza 529.982." + "247-25"
    entrega.sugerir(OBJETO, nomear=diz(com_cpf), buscar=lambda objeto, registro: buscas.append(objeto) or [compra(1)], julgar=escolhe(1))
    entrega.sugerir(OBJETO, nomes=[com_cpf], comum=com_cpf, procurar=lambda textos, comum, registro: buscas.extend([*textos, comum]) or [compra(1)], julgar=escolhe(1))
    assert len(buscas) == 5 and not any("529" in b for b in buscas)


def test_a_falha_do_juiz_ou_da_busca_nunca_devolve_compra():
    def quebra(*_):
        raise juiz.ErroDoJuiz("HTTP 529")
    r = pedir(julgar=quebra)
    assert (r["situacao"], r["compras"]) == ("juiz_falhou", [])

    def sem_busca(objeto, registro):
        raise entrega.BuscaFalhou("passou de 8000 ms")
    r = entrega.sugerir(OBJETO, buscar=sem_busca)
    assert (r["situacao"], r["compras"], r["motivo"]) == ("busca_falhou", [], "passou de 8000 ms")


def test_o_texto_da_compra_que_o_servidor_escolheu_sai_com_a_pausa_do_robo():
    portal, esperas = Portal([arquivo(1)], pdf(TEXTO)), []
    r = entrega.texto(CHAVE, baixar=portal, dormir=esperas.append)
    assert r["situacao"] == "entregue" and "material de limpeza" in r["texto"] and r["documento"]["sequencial"] == 1
    assert [u.split("/compras/")[1] for u in portal.pedidos] == ["2026/2/arquivos", "2026/2/arquivos/1"]
    assert len(esperas) == 1 and 2.5 < esperas[0] <= 3   # 3 s entre os dois pedidos ao portal
    assert set(r["tempos_ms"]) == {"lista_de_arquivos", "arquivo", "espera_entre_pedidos", "texto", "total"}


PREGAO, DISPENSA = "pregao_eletronico", "dispensa"


def sequenciais(**mais) -> list[int]:
    compras = [compra(1, forma=DISPENSA), compra(2, forma=None), compra(3, forma=PREGAO + "_registro_de_precos"), compra(4, forma="credenciamento"),
               compra(5, forma="concorrencia_eletronica"), compra(6, forma="inexigibilidade"), compra(7, forma=PREGAO)]
    return sorted(numero_de(c) for c in pedir(compras=compras, prova=True, **mais)["prova"]["primeiras"])   # quem fica, e não a ordem


def test_o_pedido_de_contrato_vai_ao_registro_do_contrato():
    portal = Portal([arquivo(1, tipo=12, titulo="contrato")], pdf(TEXTO))
    r = entrega.texto("18457226000181-2-000009/2026", "contrato", baixar=portal, dormir=lambda s: None)
    assert r["situacao"] == "entregue" and portal.pedidos[1].endswith("/orgaos/18457226000181/contratos/2026/9/arquivos/1")
    vistos = []
    entrega.sugerir(OBJETO, documento="contrato", buscar=lambda objeto, registro: vistos.append(registro) or [], julgar=None)
    assert vistos == ["contrato"]


def test_a_regra_da_forma_que_o_ramon_decidiu():
    # Decisões 143 e 144 (23/12/2026), com o arquivo que vai no pacote
    for licitacao in (PREGAO, PREGAO + "_registro_de_precos", "concorrencia_presencial"):
        assert sequenciais(forma=licitacao) == [2, 3, 5, 6, 7]   # a 2 sem forma e a 6 inexigibilidade ficaram sem decidir
    assert sequenciais(forma=DISPENSA) == [1, 2, 6] and sequenciais(forma="credenciamento") == [2, 4, 6]
    assert sequenciais(forma="inexigibilidade") == sequenciais(forma="concurso") == list(range(1, 8))
    for documento in ("termo_de_referencia", "contrato", "estudo_tecnico"):   # neles a forma não exclui
        assert sequenciais(forma=PREGAO, documento=documento) == list(range(1, 8))
    assert sequenciais() == list(range(1, 8))   # sem a forma do pedido a regra não tem como valer, e a resposta diz
    assert pedir()["regra_da_forma"] == {"a_forma_exclui": True, "aplicada": False, "tiradas": 0}
    assert pedir(compras=[compra(1, forma=DISPENSA), compra(2)], forma=PREGAO)["regra_da_forma"] == {
        "a_forma_exclui": True, "aplicada": True, "tiradas": 1}


def test_no_edital_a_licitacao_vem_na_frente_e_a_dispensa_fica_na_dela():
    """Decisão 203 (23/12/2026): primeiro as compras com o documento que o sistema abre. A forma diz quase tudo: das abertas em 24 e 25/12/2026, o pregão
    entregou o edital em 39 de 42 e a dispensa em 14 de 24. No termo de referência e no estudo técnico a diferença vai na mesma direção."""
    lista = [compra(1, forma="dispensa"), compra(2, forma=None), compra(3, forma="pregao_eletronico_registro_de_precos"),
             compra(4, forma="inexigibilidade"), compra(5, forma="concorrencia_eletronica")]
    ordem = lambda **mais: [numero_de(c) for c in pedir(compras=lista, numero=1, prova=True, **mais)["prova"]["primeiras"]]  # noqa: E731
    assert ordem() == [3, 5, 2, 1, 4]                                   # sem a forma do pedido
    # a que só aparece pelo contrato não diz a forma, e o valor dela separa a que foi licitada
    lista.append(compra(6, forma=None, acima_da_dispensa=True))
    assert ordem() == [3, 5, 6, 2, 1, 4] and ordem(forma="dispensa") == [1, 2, 4, 6]
    lista.pop()
    assert ordem(forma="pregao_eletronico") == [3, 5, 2, 4]             # a dispensa já saía pela regra da forma
    assert ordem(forma="dispensa") == [1, 2, 4]                         # quem pede dispensa fica com a ordem da busca, e a licitação já saía
    assert ordem(documento="termo_de_referencia") == ordem(documento="estudo_tecnico") == [3, 5, 2, 1, 4]
    assert ordem(documento="contrato") == [1, 2, 3, 4, 5]               # o contrato mora num registro só dele, que toda forma publica
    onze = [compra(n, forma=None) for n in range(1, 11)] + [compra(11)]
    assert 11 not in [numero_de(c) for c in pedir(compras=onze, prova=True)["prova"]["primeiras"]]   # a ordem muda dentro das 10, e não quem entra nelas


def test_o_que_ja_se_sabe_e_lido_enquanto_o_modelo_responde():
    """A leitura do depósito leva até 0,4 s, e a pessoa não espera por ela: as duas correm juntas."""
    juntos = threading.Barrier(2, timeout=5)
    r = entrega.sugerir(OBJETO, buscar=lambda o, reg: [compra(1), compra(2)], ja_vistos=lambda chaves, documento, serve: juntos.wait() * 0 or {chaves[1]: True},
                        julgar=lambda objeto, numeradas: juntos.wait() * 0 or escolhe(1, 2)(objeto, numeradas))
    assert [(numero_de(c), c["escolhida_pelo_juiz"]) for c in r["compras"]] == [(2, True), (1, False)] and "ja_vistos" not in r["tempos_ms"]


def test_o_que_uma_consulta_descobriu_vale_na_seguinte():
    lista = [compra(1), compra(2), compra(3, forma=None), compra(4)]
    vistos = {lista[0]["chave"]: False, lista[2]["chave"]: True}
    # o modelo lê pela forma da compra (1, 2, 4 e 3), e a tela já sai com o que se sabe
    r = entrega.sugerir(OBJETO, buscar=lambda o, reg: lista, julgar=escolhe(4), ja_vistos=lambda chaves, documento, serve: vistos)
    assert [(numero_de(c), c.get("tem_o_documento")) for c in r["compras"]] == [(3, True), (2, None), (4, None)]
    r = entrega.sugerir(OBJETO, buscar=lambda o, reg: lista[:2], julgar=escolhe(None), ja_vistos=lambda chaves, documento, serve: vistos)
    assert [(numero_de(c), c.get("tem_o_documento")) for c in r["recusadas_pelo_juiz"]] == [(2, None), (1, False)]


def test_o_modelo_que_falha_nao_esconde_as_3_da_busca():
    def quebra(*_):
        raise juiz.ErroDoJuiz("o modelo parou por 'max_tokens'")
    r = pedir(julgar=quebra)
    assert (r["situacao"], r["compras"]) == ("juiz_falhou", [])                       # quem quer só a escolhida pelo modelo continua sem nenhuma
    assert [(numero_de(c), c["escolhida_pelo_juiz"]) for c in r["primeiras_da_busca"]] == [(1, False), (2, False), (3, False)]
    assert "primeiras_da_busca" not in pedir()


def test_o_modelo_le_20_no_ar_e_10_com_a_chave_desligada(monkeypatch):
    trinta = [compra(n) for n in range(1, 31)]
    lidas = lambda: len(pedir(compras=trinta, prova=True)["prova"]["primeiras"])  # noqa: E731
    assert lidas() == 10
    for valor, quantas in (("", 10), ("0", 10), ("1", 20)):
        monkeypatch.setenv(entrega.VARIAVEL_LE_20, valor)
        assert lidas() == quantas
    julgar = escolhe(20)
    assert numero_de(pedir(compras=trinta, julgar=julgar)["compras"][0]) == 20 and len(julgar.viu) == 20
    raiz = Path(entrega.__file__).resolve().parents[1]
    tf = (raiz / "carga_mapa/terraform/compras_edital_de_fora.tf").read_text(encoding="utf-8")
    assert re.search(r'variable "busca_de_fora_le_20" \{[^}]*default\s*=\s*true', tf)   # Decisão 206 (23/12/2026)
    assert re.search(entrega.VARIAVEL_LE_20 + r'\s*=\s*var\.busca_de_fora_le_20 \? "1" : "0"', tf)


def test_no_ar_o_modelo_responde_5_vezes_e_decidem_as_3_primeiras(monkeypatch):
    """Decisão 218 (23/12/2026). Sem um julgar de fora, a função usa o voto, com a pergunta que traz as iguais e as parecidas."""
    from contato import tela_compras_parecidas
    pedidos, tempos = [], set()
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "chave-falsa")
    monkeypatch.setattr(juiz, "chamar", lambda chave, corpo, tempo: pedidos.append(corpo["system"]) or tempos.add((tempo, corpo["max_tokens"])) or {
        "stop_reason": "end_turn", "content": [{"type": "text", "text": "O PEDIDO QUER: material, limpeza\nIGUAIS: 2\nPARECIDAS: nenhuma"}], "usage": {"input_tokens": 1000, "output_tokens": 50}})
    r = entrega.sugerir(OBJETO, buscar=lambda o, registro: [compra(n) for n in range(1, 6)])
    # as duas últimas perguntas não são esperadas pela função. Aqui elas são, senão caem na conta do teste seguinte
    limite = time.monotonic() + 5
    while len(pedidos) < 5 and time.monotonic() < limite:
        time.sleep(0.01)
    assert numero_de(r["compras"][0]) == 2 and r["juiz"]["votos"] == [[2]] * 3 and pedidos == [juiz.SISTEMA_DE_FORA] * 5
    # a mais longa com 30 compras levou 8,4 s (estimado do Mac), e o prazo do pedido acaba antes de a página parar de esperar
    assert tempos == {(entrega.TEMPO_DO_MODELO_S, entrega.MAX_TOKENS_DE_FORA)} and 1.5 * 8.4 < entrega.TEMPO_DO_MODELO_S and 1.4 * 2080 <= entrega.MAX_TOKENS_DE_FORA
    assert entrega.TEMPO_DO_MODELO_S < entrega.PRAZO_DO_PEDIDO_S <= tela_compras_parecidas.TEMPO_DA_BUSCA_DE_FORA_S - 3.5   # a folga da partida fria
    assert tela_compras_parecidas.TEMPO_DA_BUSCA_DE_FORA_S < 20      # o teto de espera (Ramon, 23/12/2026)
    assert r["custo_do_modelo_usd"] == pytest.approx(5 * (1000 * 0.10 + 50 * 0.50) / 1e6)


def test_a_busca_e_o_modelo_lentos_juntos_cabem_no_prazo_e_mostram_as_3_da_busca(monkeypatch):
    """Decisão 221 (23/12/2026): a página para antes de 20 s, e o modelo só tem o que a busca deixou. No estouro saem as 3 primeiras da busca."""
    solta, chamadas = threading.Event(), []
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "chave-falsa")
    monkeypatch.setattr(juiz, "chamar", lambda chave, corpo, tempo: chamadas.append(tempo) or solta.wait(5) and {})
    monkeypatch.setattr(entrega, "PRAZO_DO_PEDIDO_S", 0.6)

    def pedido(demora):
        inicio = time.perf_counter()
        r = entrega.sugerir(OBJETO, buscar=lambda o, registro: time.sleep(demora) or [compra(n) for n in range(1, 6)])
        assert r["situacao"] == "juiz_falhou" and [numero_de(c) for c in r["primeiras_da_busca"]] == [1, 2, 3]
        return time.perf_counter() - inicio
    try:
        assert 0.55 < pedido(0.3) < 2 and chamadas and max(chamadas) <= 0.31      # o que sobrou da busca, e não os 15 s
        chamadas.clear()
        assert pedido(0.7) < 2 and chamadas == []                              # a busca gastou tudo: o modelo nem é chamado
        assert not solta.is_set()
    finally:
        solta.set()


def test_no_ar_o_modelo_le_30(monkeypatch):
    """Decisão 219: o modelo lê 30, na ordem da busca, com Minas na frente (Decisão 17). A nota maior de fora de Minas não muda a ordem."""
    lista = [compra(n, semelhanca=0.4) for n in range(1, 21)] + [compra(n, uf="SP", semelhanca=0.3 + n / 100) for n in range(21, 41)]
    lidas = lambda compras=lista: [numero_de(c) for c in entrega.as_que_o_modelo_le(compras)]  # noqa: E731
    monkeypatch.setenv(entrega.VARIAVEL_LE_20, "1")
    assert lidas() == list(range(1, 21))
    monkeypatch.setenv(entrega.VARIAVEL_LE_30, "1")
    assert lidas() == list(range(1, 31))
    assert lidas(lista[:20]) == list(range(1, 21)) and lidas(lista[:5]) == [1, 2, 3, 4, 5]
    tf = (Path(entrega.__file__).resolve().parents[1] / "carga_mapa/terraform/compras_edital_de_fora.tf").read_text(encoding="utf-8")
    assert re.search(r'variable "busca_de_fora_le_30" \{[^}]*default\s*=\s*true', tf)
    assert re.search(rf'{entrega.VARIAVEL_LE_30}\s*=\s*var\.busca_de_fora_le_30 \? "1" : "0"', tf)


def test_com_20_minas_continua_na_frente_e_o_tempo_cabe(monkeypatch):
    """Decisão 17 (19/12/2026): a busca entrega Minas primeiro, e ler mais só acrescenta compras no fim da lista. A de fora só entra
    depois de acabarem as de Minas. A ordem das que têm edital (Decisão 203) vem depois, dentro das que entraram."""
    monkeypatch.setenv(entrega.VARIAVEL_LE_20, "1")
    regra = entrega.ler_regra()
    de = lambda uf, inicio, quantas: [compra(n, uf=uf, municipio="Outra") for n in range(inicio, inicio + quantas)]  # noqa: E731
    ufs = lambda achadas: [c["uf"] for c in entrega.as_primeiras(achadas, "edital", None, regra)[0]]  # noqa: E731
    assert ufs(de("MG", 1, 20) + de("SP", 21, 20)) == ["MG"] * 20
    assert ufs(de("MG", 1, 12) + de("SP", 13, 20)) == ["MG"] * 12 + ["SP"] * 8
    tf = (Path(entrega.__file__).resolve().parents[1] / "carga_mapa/terraform/compras_edital_de_fora.tf").read_text(encoding="utf-8")
    limite = int(re.search(r"timeout\s*=\s*(\d+)", tf)[1])
    assert entrega.PRAZO_DO_PEDIDO_S < limite / 2


def test_nome_errado_na_regra_para_na_leitura(tmp_path):
    ruim = tmp_path / "r.json"
    ruim.write_text(json.dumps({"documentos_em_que_a_forma_exclui": ["edital"], "grupos_que_nao_se_misturam": [["pregao", DISPENSA]]}))
    with pytest.raises(ValueError, match="pregao"):
        entrega.ler_regra(ruim)
    assert entrega.forma_da_compra(6, 1) == PREGAO + "_registro_de_precos" and entrega.forma_da_compra(8, 0) == DISPENSA
    assert entrega.forma_da_compra(None, 1) is None


@pytest.mark.parametrize("documento, lista, numero", [
    ("edital", [arquivo(3, titulo="Edital retificado"), arquivo(1), arquivo(4, tipo=4)], 3),
    ("edital", [arquivo(1, titulo="ETP.pdf"), arquivo(2, titulo="Edital"), arquivo(3, titulo="Mapa.pdf")], 2),
    ("edital", [arquivo(1, titulo="PE 071/2026"), arquivo(2, ativo=False)], 1),
    ("edital", [arquivo(1, titulo="PO_Mobiliario.pdf"), arquivo(2, tipo=16, titulo="Edital_PE_moveis.pdf")], 2),
    ("edital", [arquivo(1, tipo=1, titulo="Aviso de dispensa"), arquivo(2, tipo=1, titulo="TERMO DE AUTORIZACAO")], 1),
    ("edital", [arquivo(1, tipo=4), arquivo(2, tipo=1, titulo="TERMO DE AUTORIZACAO")], None),
    ("termo_de_referencia", [arquivo(1), arquivo(2, tipo=4, titulo="TR")], 2), ("estudo_tecnico", [arquivo(1), arquivo(2, tipo=7)], 2),
    ("contrato", [arquivo(1, tipo=16), arquivo(2, tipo=12, titulo="contrato")], 2),
    # 24/12/2026: o termo e o estudo publicados com outro tipo são achados pelo título, e o tipo certo continua na frente
    ("termo_de_referencia", [arquivo(1), arquivo(2, tipo=16, titulo="TERMO_DE_REFER_NCIA_Aud.pdf"), arquivo(3, tipo=16, titulo="Errata do termo de referencia")], 2),
    ("termo_de_referencia", [arquivo(1, tipo=4, titulo="anexo I"), arquivo(2, tipo=20, titulo="Termo de Referência")], 1),
    ("estudo_tecnico", [arquivo(1), arquivo(2, tipo=16, titulo="ETP_Campo_Estrelilha__vs01.pdf")], 2),
    ("termo_de_referencia", [arquivo(1), arquivo(2, tipo=6, titulo="PB_obra.pdf"), arquivo(3, tipo=16, titulo="TR antigo.pdf")], 2),   # o tipo projeto básico
    ("estudo_tecnico", [arquivo(1), arquivo(2, tipo=6, titulo="PB_obra.pdf")], None),
    ("termo_de_referencia", [arquivo(1), arquivo(2, tipo=16, titulo="ETP.pdf"), arquivo(3, tipo=16, titulo="TR.pdf", ativo=False)], None)])
def test_o_documento_da_lista(documento, lista, numero):
    achado = entrega.documento_da_lista(lista, documento)
    assert (achado and achado["sequencialDocumento"]) == numero


@pytest.mark.parametrize("documento, lista, abre", [
    # o próprio documento, pelo tipo, e depois o edital, que costuma trazê-lo dentro
    ("termo_de_referencia", [arquivo(1), arquivo(2, tipo=4, titulo="TR")], [(2, True), (1, False)]),
    ("termo_de_referencia", [arquivo(1), arquivo(2, tipo=6, titulo="Projeto")], [(2, True), (1, False)]),
    ("termo_de_referencia", [arquivo(1), arquivo(2, tipo=16, titulo="ANEXO I - TERMO DE REFERENCIA.pdf")], [(2, False), (1, False)]),      # só o título diz que é ele
    ("termo_de_referencia", [arquivo(1, tipo=1, titulo="Aviso de dispensa"), arquivo(2, tipo=20, titulo="Ato")], [(1, False), (2, False)]),
    ("estudo_tecnico", [arquivo(1), arquivo(2, tipo=4, titulo="TR"), arquivo(3, tipo=7, titulo="ETP")], [(3, True), (2, False), (1, False)]),
    ("estudo_tecnico", [arquivo(1), arquivo(2, tipo=16, titulo="Anexos.zip")], [(1, False), (2, False)]),
    # o que é do fim da compra não se abre
    ("termo_de_referencia", [arquivo(1, tipo=16, titulo="Ata final.zip"), arquivo(2, tipo=16, titulo="HOMOLOGACAO"), arquivo(3, tipo=16, titulo="PARECER JURIDICO")], []),
    ("edital", [arquivo(1), arquivo(2, tipo=4, titulo="TR")], [(1, True)]),
    ("contrato", [arquivo(1), arquivo(2, tipo=12, titulo="contrato")], [(2, True)]),
    ("termo_de_referencia", [arquivo(1, ativo=False), arquivo(2, tipo=4, ativo=False)], []), ("termo_de_referencia", None, [])])
def test_os_arquivos_em_que_o_documento_pode_estar(documento, lista, abre):
    assert [(a["sequencialDocumento"], proprio) for a, proprio in entrega.arquivos_a_abrir(lista, documento)] == abre


EDITAL_COM_TERMO = mentira.arquivo(mentira.edital(), mentira.termo(), mentira.minuta("ANEXO II – MINUTA DE CONTRATO"))
SO_O_EDITAL = mentira.arquivo(mentira.edital())
DO_TERMO, DO_EDITAL, DA_MINUTA = "MODELO DE GESTÃO DO CONTRATO", "DA SESSÃO PÚBLICA", "Fica eleito o foro"


class Compra(Portal):
    """O portal com um texto por arquivo. O leitor de PDF é trocado por um que devolve o texto como veio."""

    def __init__(self, monkeypatch, lista, textos):
        super().__init__(lista)
        self.textos = textos
        monkeypatch.setattr(entrega, "texto_pelo_pdfium", lambda corpo, passou=None: corpo[5:].decode())

    def __call__(self, url, maximo):
        r = super().__call__(url, maximo)
        return r if url.endswith("/arquivos") else (200, b"%PDF-" + self.textos[int(url.rsplit("/", 1)[1])].encode(), False)


def test_o_termo_que_esta_dentro_do_edital_chega_ao_redator_so_ele(monkeypatch):
    """24/12/2026: a entrega só aceitava o que foi publicado como termo, e a maioria dos órgãos o publica dentro do arquivo do edital."""
    portal = Compra(monkeypatch, [arquivo(1)], {1: EDITAL_COM_TERMO})
    r = entrega.texto(CHAVE, "termo_de_referencia", baixar=portal, dormir=lambda s: None)
    assert r["situacao"] == "entregue" and (r["documento"]["de_dentro"], r["documento"]["inteiro"], r["documento"]["paginas"]) == (True, True, len(mentira.termo()))
    assert DO_TERMO in r["texto"] and "1. OBJETO" in r["texto"] and "ADEQUAÇÃO ORÇAMENTÁRIA" in r["texto"] and DO_EDITAL not in r["texto"] and DA_MINUTA not in r["texto"]
    # quem pede o edital recebe o arquivo inteiro, como antes
    assert entrega.texto(CHAVE, baixar=portal, dormir=lambda s: None)["texto"] == EDITAL_COM_TERMO


@pytest.mark.parametrize("texto", [
    SO_O_EDITAL,                                                                                                        # não tem termo
    mentira.arquivo(mentira.edital(), mentira.capa("ANEXO I – TERMO DE REFERÊNCIA", "publicado em arquivo separado"))])    # só a folha de rosto dele, que a separação dá como duvidosa
def test_sem_o_documento_por_certo_nada_chega_ao_redator(monkeypatch, texto):
    portal = Compra(monkeypatch, [arquivo(1)], {1: texto})
    r = entrega.texto(CHAVE, "termo_de_referencia", baixar=portal, dormir=lambda s: None)
    assert (r["situacao"], r["texto"]) == ("sem_documento", None)


def test_quando_o_primeiro_arquivo_nao_traz_o_documento_abre_mais_um_e_para(monkeypatch):
    lista = [arquivo(1), arquivo(2, tipo=16, titulo="Anexos"), arquivo(3, tipo=16, titulo="Mais anexos")]
    portal = Compra(monkeypatch, lista, {1: SO_O_EDITAL, 3: EDITAL_COM_TERMO})
    r = entrega.texto(CHAVE, "termo_de_referencia", baixar=portal, dormir=lambda s: None)
    assert r["situacao"] == "entregue" and r["documento"]["sequencial"] == 3 and len(portal.pedidos) == 1 + entrega.MAXIMO_DE_ARQUIVOS
    portal = Compra(monkeypatch, lista, dict.fromkeys((1, 2, 3), SO_O_EDITAL))
    assert entrega.texto(CHAVE, "termo_de_referencia", baixar=portal, dormir=lambda s: None)["situacao"] == "sem_documento" and len(portal.pedidos) == 3


@pytest.mark.parametrize("titulos, abre", [
    # 26/12/2026: dois PDFs escaneados na frente do Word do mesmo edital, e a função parava neles
    (("Edital", "Edital assinado", "Edital com anexos"), [3, 2, 1]),
    (("EDITAL.docx", "Edital assinado", "Edital.pdf"), [3, 1]),                    # o que se diz em Word vem antes
    (("Edital assinado", "Edital.pdf", "Edital com anexos.pdf"), [3, 1]),          # e o que não diz o formato, antes do PDF
    (("Edital editável", *("Edital.pdf",) * 5), [6, 1])])
def test_o_arquivo_sem_texto_nao_gasta_a_vez_dos_outros(monkeypatch, titulos, abre):
    lista = [arquivo(n, titulo=t) for n, t in enumerate(titulos, 1)]
    portal = Compra(monkeypatch, lista, {**dict.fromkeys(range(1, 7), ""), 1: EDITAL_COM_TERMO})
    r = entrega.texto(CHAVE, "termo_de_referencia", baixar=portal, dormir=lambda s: None)
    assert (r["situacao"], r["documento"]["sequencial"]) == ("entregue", 1) and DO_TERMO in r["texto"]
    assert [int(url.rsplit("/", 1)[1]) for url in portal.pedidos[1:]] == abre
    # com todos escaneados, para depois de MAXIMO_DE_TENTATIVAS. O que tem texto e não é o documento gasta a vez, como antes
    portal = Compra(monkeypatch, [arquivo(n) for n in range(1, 7)], dict.fromkeys(range(1, 7), ""))
    assert entrega.texto(CHAVE, "termo_de_referencia", baixar=portal, dormir=lambda s: None)["situacao"] == "sem_texto" and len(portal.pedidos) == 1 + entrega.MAXIMO_DE_TENTATIVAS
    portal = Compra(monkeypatch, [arquivo(n) for n in range(1, 7)], {**dict.fromkeys(range(1, 7), SO_O_EDITAL), 6: ""})
    assert entrega.texto(CHAVE, "termo_de_referencia", baixar=portal, dormir=lambda s: None)["situacao"] == "sem_texto" and len(portal.pedidos) == 1 + 1 + entrega.MAXIMO_DE_ARQUIVOS


@pytest.mark.parametrize("cada_um, situacao", [(9.0, "entregue"), (13.0, "sem_tempo")])
def test_depois_de_dois_escaneados_o_word_ainda_cabe_no_tempo_da_compra(monkeypatch, cada_um, situacao):
    agora = [0.0]
    compra = Compra(monkeypatch, [arquivo(n) for n in (1, 2, 3)], {1: EDITAL_COM_TERMO, 2: "", 3: ""})

    def demora(url, maximo):
        agora[0] += cada_um if url.endswith(("/2", "/3")) else 0.5
        return compra(url, maximo)
    ritmo = Ritmo(lambda s: agora.__setitem__(0, agora[0] + s), lambda: agora[0])
    assert entrega._do_portal("https://x", "termo_de_referencia", demora, ritmo, lambda: agora[0], entrega.UMA_COMPRA_S)[0] == situacao


def test_o_documento_que_nao_esta_inteiro_nao_encerra_a_procura(monkeypatch):
    """O órgão publica como termo de referência uma folha que manda ler o anexo do edital."""
    lista = [arquivo(1), arquivo(2, tipo=4, titulo="TR")]
    curta = f"{mentira.CAB}\nTERMO DE REFERÊNCIA\nVeja o Anexo I do edital.\n"
    folha = curta + mentira.enche(30)
    r = entrega.texto(CHAVE, "termo_de_referencia", baixar=Compra(monkeypatch, lista, {1: EDITAL_COM_TERMO, 2: folha}), dormir=lambda s: None)
    assert (r["situacao"], r["documento"]["sequencial"], r["documento"]["inteiro"]) == ("entregue", 1, True)
    # sem outro melhor, vale o que há, e a resposta diz que não está inteiro
    r = entrega.texto(CHAVE, "termo_de_referencia", baixar=Compra(monkeypatch, lista, {1: SO_O_EDITAL, 2: folha}), dormir=lambda s: None)
    assert (r["situacao"], r["documento"]["sequencial"], r["documento"]["inteiro"], r["texto"]) == ("entregue", 2, False, folha)
    # menos o que nem uma página cheia tem: 4 dos 5 textos assim eram o anúncio da compra ou a assinatura de um PDF de imagem (25/12/2026)
    r = entrega.texto(CHAVE, "termo_de_referencia", baixar=Compra(monkeypatch, lista[1:], {2: curta + mentira.enche(8)}), dormir=lambda s: None)
    assert (r["situacao"], r["texto"]) == ("sem_documento", None) and "letras" in r["documento"]["motivo"]


def test_o_arquivo_com_o_nome_do_documento_sai_completo_mesmo_sem_a_separacao(monkeypatch):
    texto = f"{mentira.CAB}\n{mentira.enche(20)}"
    portal = Compra(monkeypatch, [arquivo(1, tipo=16, titulo="TERMO DE REFERENCIA.pdf")], {1: texto})
    r = entrega.texto(CHAVE, "termo_de_referencia", baixar=portal, dormir=lambda s: None)
    assert (r["situacao"], r["texto"], r["documento"]["de_dentro"]) == ("entregue", texto, False)


def test_o_documento_de_outra_compra_nao_chega_ao_redator(monkeypatch):
    """O órgão publica por engano, numa compra, o arquivo de outra. O objeto da compra vem da página, que já o tem."""
    da_outra = "Contratação de serviços de dedetização, desratização e descupinização dos cemitérios"
    portal = lambda: Compra(monkeypatch, [arquivo(1)], {1: EDITAL_COM_TERMO})  # noqa: E731
    for documento in ("termo_de_referencia", "edital"):
        pede = lambda objeto: entrega.texto(CHAVE, documento, objeto, baixar=portal(), dormir=lambda s: None)  # noqa: B023, E731
        assert [pede(o)["situacao"] for o in (None, mentira.OBJETO, da_outra)] == ["entregue", "entregue", "sem_documento"]
        assert "de outra compra" in pede(da_outra)["documento"]["motivo"]


def test_o_confronto_com_o_objeto_usa_o_limite_das_compras_de_fora(monkeypatch):
    """Nas de fora não há lista de correções à mão. Em 149 documentos certos de 25/12/2026, o limite de Contagem barrava 8, e o delas, 4."""
    limites = []
    monkeypatch.setattr(entrega.partes, "de_outra_compra", lambda objeto, texto, fracao=None: limites.append(fracao))
    entrega.texto(CHAVE, "edital", mentira.OBJETO, baixar=Compra(monkeypatch, [arquivo(1)], {1: EDITAL_COM_TERMO}), dormir=lambda s: None)
    assert limites == [entrega.partes.FRACAO_DO_OBJETO_DE_FORA] and entrega.partes.FRACAO_DO_OBJETO_DE_FORA < entrega.partes.FRACAO_DO_OBJETO


def test_a_leitura_que_demora_para_antes_do_fim_da_funcao(monkeypatch):
    """Um PDF de 54 páginas levou 18 s para virar texto no Mac (24/12/2026). A função para aos 90 s, e antes disso ela tem de soltar a vez."""
    from contato import referencia_ao_plano
    with pytest.raises(referencia_ao_plano.ArquivoIlegivel, match="tempo na pagina 1"):
        entrega.texto_pelo_pdfium(pdf(TEXTO), lambda: True)
    agora = [0.0]

    def baixar(url, maximo):
        agora[0] += 65.0      # o portal lento: a resposta da lista chega depois da hora de abrir outro arquivo
        return portal(url, maximo)
    portal = Portal([arquivo(1)], pdf(TEXTO))
    r = entrega.texto(CHAVE, baixar=baixar, dormir=lambda s: None, relogio=lambda: agora[0])
    assert r["situacao"] == "sem_tempo" and len(portal.pedidos) == 1
    agora[0] = 0.0
    quebrado = Portal([arquivo(1)], pdf(TEXTO))
    r = entrega.texto(CHAVE, baixar=lambda url, maximo: agora.__setitem__(0, agora[0] + 45.0) or quebrado(url, maximo), dormir=lambda s: None, relogio=lambda: agora[0])
    assert r["situacao"] == "sem_tempo" and "passou do tempo" in r["documento"]["motivo"] and len(quebrado.pedidos) == 2      # o arquivo chegou, e a leitura parou
    assert {"sem_tempo", "portal_falhou", "portal_recusou"} == set(entrega.PASSAGEIRAS)      # o que faltou por tempo não vira "não tem" por 30 dias
    tf = (Path(entrega.__file__).resolve().parents[1] / "carga_mapa/terraform/compras_edital_de_fora.tf").read_text(encoding="utf-8")
    assert entrega.TEMPO_DA_PREPARACAO_S + entrega.ULTIMO_ARQUIVO_S < entrega.FIM_DO_PEDIDO_S < int(re.search(r"timeout\s*=\s*(\d+)", tf)[1])


def _zip(**dentro) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nome, corpo in dentro.items():
            z.writestr(nome + ".pdf", corpo)
    return b.getvalue()


@pytest.mark.parametrize("portal, situacao", [
    (Portal([arquivo(1)], _zip(edital=pdf(TEXTO))), "entregue"),
    (Portal([arquivo(1, tipo=4)]), "sem_documento"), (Portal([], codigo_da_lista=204), "sem_documento"),
    (Portal([arquivo(1)], codigo=429), "portal_recusou"), (Portal([arquivo(1)], codigo_da_lista=503), "portal_recusou"),
    (Portal([arquivo(1)], codigo=404), "portal_falhou"), (Portal([arquivo(1)], codigo_da_lista=400), "portal_falhou"),
    (Portal([arquivo(1)], codigo_da_lista=404), "sem_documento"),
    (Portal([arquivo(1)], grande=True), "grande_demais"),
    (Portal([arquivo(1)], b"\xd0\xcf\x11\xe0 doc antigo"), "sem_texto"), (Portal([arquivo(1)], b"%PDF-1.4 quebrado"), "sem_texto"),
    (Portal([arquivo(1)], pdf("")), "sem_texto")])
def test_cada_fim_do_portal_tem_uma_situacao_e_so_a_entrega_traz_texto(portal, situacao):
    r = entrega.texto(CHAVE, baixar=portal, dormir=lambda s: None)
    assert r["situacao"] == situacao and situacao in entrega.SITUACOES_DO_TEXTO and bool(r["texto"]) == (situacao == "entregue")
    assert r["chave"] == CHAVE


def test_o_zip_com_documentos_que_a_leitura_nao_abriu_sai_marcado_como_cortado():
    muitos = {f"p{n:02d}": pdf(TEXTO) for n in range(22)}
    for dentro, cortado in ((muitos, True), ({"edital": pdf(TEXTO)}, False)):
        r = entrega.texto(CHAVE, baixar=Portal([arquivo(1)], _zip(**dentro)), dormir=lambda s: None)
        assert (r["situacao"], r["documento"]["cortado"]) == ("entregue", cortado)


def test_o_portal_fora_do_ar_vira_situacao():
    def sem_rede(url, maximo):
        raise urllib.error.URLError("sem rede")
    assert entrega.texto(CHAVE, baixar=sem_rede, dormir=lambda s: None)["situacao"] == "portal_falhou"


def test_a_busca_de_hoje_segue_a_interface():
    linha = {"objeto": "limpeza", "orgao": "P", "municipio": "Betim", "uf": "MG", "semelhanca": 0.4, "modalidade": 6, "registro_preco": 1, "valor": 80_000.0,
             "baixar": {"compra": {"chave": "18457226000181-1-000007/2026"}, "contrato": {"chave": "18457226000181-2-000009/2026"}}}
    pedidos = []

    def invocar(funcao, pedido):
        pedidos.append((funcao, pedido))
        return {"ok": True, "resultado": {"compras": [linha, {**linha, "baixar": None}, {**linha, "baixar": {"compra": None, "contrato": {}}}]}}
    achadas = entrega.busca_na_captacao(OBJETO, invocar=invocar, funcao="contato-venda-banco")
    assert pedidos == [("contato-venda-banco", {"op": "compras_parecidas.buscar", "objeto": OBJETO, "limite": 20, "registro": "compra"})]
    assert len(achadas) == 1 and set(achadas[0]) == set(compra(1)) and achadas[0]["forma"] == "pregao_eletronico_registro_de_precos" and achadas[0]["acima_da_dispensa"] is True

    assert [c["chave"] for c in entrega.busca_na_captacao(OBJETO, "contrato", invocar=invocar, funcao="x")] == ["18457226000181-2-000009/2026"] and pedidos[1][1]["registro"] == "contrato"

    def recusa(funcao, pedido):
        raise nuvem.NuvemErro("HTTP 429")
    for ruim in (recusa, lambda f, p: {"ok": False, "erro": "EventoInvalido: passou de 8000 ms"}):
        with pytest.raises(entrega.BuscaFalhou):
            entrega.busca_na_captacao(OBJETO, invocar=ruim, funcao="x")


S, T, A, C = entrega.OP_SUGERIR, entrega.OP_TEXTO, entrega.OP_ADIANTAR, entrega.OP_CONFERIDAS


@pytest.mark.parametrize("evento", [None, {"op": "outra", "objeto": OBJETO}, {"op": S}, {"op": S, "objeto": "ab"}, {"op": S, "objeto": OBJETO, "forma": "pregao"},
                                    {"op": S, "objeto": OBJETO, "prova": 1}, {"op": S, "objeto": OBJETO, "documento": "ata"}, {"op": S, "objeto": OBJETO, "headers": {}}, {"op": T},
                                    {"op": T, "chave": "18457226000181-2-000002/2026"}, {"op": T, "chave": CHAVE, "documento": "contrato"}, {"op": T, "chave": CHAVE, "objeto": 5}, {"op": A, "chaves": [CHAVE], "objetos": [OBJETO]},
                                    {"op": S, "objeto": OBJETO, "nome": "x"}, {"op": A, "chaves": [CHAVE], "forma": "pregao"}, {"op": C, "chaves": [CHAVE], "forma": 5}, {"op": A, "chaves": [CHAVE], "reserva": [CHAVE] * 13},
                                    {"op": A, "chaves": [CHAVE], "reserva": "x"}, {"op": C}, {"op": C, "chaves": [CHAVE] * 16}, {"op": C, "chaves": ["x"]},
                                    {"op": S, "objeto": OBJETO, "nomes": "x"}, {"op": S, "objeto": OBJETO, "comum": 5}, {"op": C, "chaves": [CHAVE], "com_a_forma": ["x"]}])
def test_o_pedido_fora_do_formato_e_recusado(evento):
    r = entrega.handler(evento)
    assert r["ok"] is False and r["erro"].startswith("EntradaInvalida")


def test_a_resposta_da_funcao_cabe_nos_6_mb_e_o_log_nao_leva_o_texto(monkeypatch, capsys):
    monkeypatch.setattr(entrega, "texto", lambda chave, documento, objeto, deposito: {"situacao": "entregue", "chave": chave, "texto": "ã" * entrega.MAXIMO_DO_TEXTO, "tempos_ms": {}})
    r = entrega.handler({"op": T, "chave": CHAVE})
    assert len(json.dumps(r, ensure_ascii=False).encode()) < 6_000_000 and "ã" not in capsys.readouterr().err


def test_as_perguntas_ao_modelo_que_falharam_ficam_no_registro(monkeypatch, capsys):
    """Com 2 das 5 recusadas nada muda na página, e sem isto ninguém saberia que o limite da conta está perto."""
    monkeypatch.setattr(entrega, "_deposito", lambda: None)
    for falhas in ({}, {"falhas": "HTTP 429 rate_limit_error"}):
        monkeypatch.setattr(entrega, "sugerir", lambda *a, falhas=falhas, **k: {"situacao": "encontradas", "compras": [], "juiz": {"iguais": [1], **falhas}})
        assert entrega.handler({"op": S, "objeto": OBJETO})["ok"] is True
        assert ('"falhas_do_modelo": "HTTP 429 rate_limit_error"' in capsys.readouterr().err) is bool(falhas)


def test_a_versao_do_pdfium_e_a_mesma_no_pacote_e_na_ci():
    raiz = Path(entrega.__file__).resolve().parents[1]
    versoes = {re.search(r"^pypdfium2==(\S+)$", (raiz / f).read_text(), re.MULTILINE)[1] for f in ("requirements.txt", "scripts/aws/requisitos_edital.txt")}
    assert len(versoes) == 1


def test_o_modo_de_prova_grava_cada_pedido_e_refaz_so_o_que_a_busca_perdeu(tmp_path):
    import importlib.util
    raiz = Path(entrega.__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("prova_da_entrega", raiz / "scripts" / "prova_da_entrega_do_edital_de_fora.py")
    prova = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prova)
    pedidos, saida = tmp_path / "p.jsonl", tmp_path / "s.jsonl"
    pedidos.write_text('{"id": 1, "objeto": "limpeza"}\n{"id": 2, "objeto": "obra", "forma": "dispensa"}\n')
    vistos, situacoes = [], iter(["encontradas", "busca_falhou", "nenhuma"])

    def chamada(pedido, perfil):
        vistos.append(pedido)
        if pedido["op"] == T:
            return {"ok": True, "resultado": {"situacao": "entregue", "texto": "ç"}}
        s = next(situacoes)
        return {"ok": True, "resultado": {"situacao": s, "compras": [{"chave": f"c{n}"} for n in range(3)] if s == "encontradas" else [], "prova": {}}}
    argumentos = ["--pedidos", str(pedidos), "--saida", str(saida), "--textos", "2"]
    for _ in range(2):
        assert prova.main(argumentos, chamada, lambda s: None) == 0
    assert [p.get("objeto") or p["chave"] for p in vistos] == ["limpeza", "c0", "c1", "obra", "obra"]
    assert vistos[3]["forma"] == "dispensa" and vistos[0]["prova"] is True
    linhas = [json.loads(x) for x in saida.read_text().splitlines()]
    assert [(x["id"], x["resposta"]["resultado"]["situacao"], len(x["textos"])) for x in linhas] == [(1, "encontradas", 2), (2, "nenhuma", 0)]


# ---------- a forma da compra que o próprio edital diz (Decisões 143 e 144) ----------

def test_no_edital_de_dispensa_a_compra_que_se_sabe_de_dispensa_vem_antes():
    lista = [compra(1, forma=None), compra(2, forma="dispensa"), compra(3, forma=None), compra(4, forma="dispensa")]
    ordem = lambda documento, forma: [numero_de(c) for c in entrega.com_o_documento_na_frente(lista, documento, forma, {})]  # noqa: E731
    assert ordem("edital", "dispensa") == [2, 4, 1, 3] and ordem("termo_de_referencia", "dispensa") == [1, 2, 3, 4]


@pytest.mark.parametrize(("comeco", "forma"), [
    ("PREFEITURA DE BETIM\nEDITAL DE PREGÃO ELETRÔNICO Nº 5/2026\nObjeto: café. Sem dispensa de garantia.", "pregao_eletronico"),
    ("AVISO DE CONTRATAÇÃO DIRETA Nº 9/2026\nDispensa eletrônica", "dispensa"), ("EDITAL DE CREDENCIAMENTO Nº 2/2026, por inexigibilidade", "credenciamento"),
    ("Edital de concorrência nº 1", "pregao_eletronico"), ("TERMO DE INEXIGIBILIDADE", "inexigibilidade"), ("Edital nº 4", None), ("x" * 3001 + " pregão", None)])
def test_a_forma_sai_do_primeiro_nome_que_o_edital_traz(comeco, forma):
    assert entrega.forma_do_edital(comeco) == forma


def test_a_forma_que_o_edital_diz_segue_na_resposta_e_so_no_edital(monkeypatch):
    aviso = "AVISO DE DISPENSA ELETRÔNICA nº 3 de 2026. " + TEXTO
    monkeypatch.setattr(entrega, "texto_pelo_pdfium", lambda corpo, passou_do_tempo: aviso)
    r = entrega.texto(CHAVE, baixar=Portal([arquivo(1)], pdf("x")), dormir=lambda s: None)
    assert (r["situacao"], r["documento"]["forma"]) == ("entregue", "dispensa")
    r = entrega.texto(CHAVE, "termo_de_referencia", baixar=Portal([arquivo(1, tipo=4)], pdf("x")), dormir=lambda s: None)
    assert "forma" not in r["documento"]


@pytest.mark.parametrize(("comeco", "forma"), [
    ("O estudo é indispensável à contratação. PREGÃO ELETRÔNICO Nº 12/2026", "pregao_eletronico"),                       # a conferência de 25/12/2026: "indispensável" contava como dispensa
    ("SUMÁRIO. 5. DO CREDENCIAMENTO. 6. DA PROPOSTA. EDITAL DE PREGÃO ELETRÔNICO N. 4", "pregao_eletronico"),             # a seção do pregão que trata do credenciamento no sistema
    ("Instrumento equivalente (dispensa de contrato). Modelo para pregão eletrônico.", "pregao_eletronico"),
    ("INEXIGIBILIDADE Nº 35/2026. CREDENCIAMENTO ELETRÔNICO Nº 04/2026", "credenciamento"), ("Edital de credenciamento de médicos", "credenciamento"),
    ("INEXIGIBILIDADE Nº 35/2026. Edital de chamamento para credenciamento de clínicas", "credenciamento"),               # o credenciamento que não traz o número dele
    ("PROCESSO 9/2026. Tomada de preços nº 2", "pregao_eletronico"), ("Aviso de contratação direta", "dispensa"), ("Inexigibilidade para o show", "inexigibilidade"),
    ("Este documento é indispensável.", None), ("Convite para a reunião", None), ("x" * 3000 + " PREGÃO ELETRÔNICO Nº 1", None)])
def test_a_forma_do_edital_e_a_palavra_inteira_e_o_nome_do_processo(comeco, forma):
    assert entrega.forma_do_edital(comeco) == forma


def test_a_regra_da_forma_e_a_do_arquivo_e_so_vale_no_edital():
    formas = ("pregao_eletronico", "dispensa", "credenciamento", "inexigibilidade", None)
    serve = lambda documento, forma, sabidas=(): [entrega.quem_serve(entrega.ler_regra(), documento, forma, sabidas)("a", f) for f in formas]  # noqa: E731
    assert serve("edital", "concorrencia_eletronica") == [True, False, False, True, True] and serve("edital", "dispensa") == [False, True, False, True, True]
    # a modalidade que o portal informou já passou na regra, na busca: o que o texto diz não muda isso
    assert serve("edital", "dispensa", ["b"]) == [False, True, False, True, True] and serve("edital", "dispensa", ["a"]) == [True] * 5
    assert serve("edital", None) == serve("termo_de_referencia", "dispensa") == [True] * 5


# ---------- a segunda procura, a escolha decidida e a etiqueta de Contagem (26/12/2026) ----------

def test_a_busca_principal_segue_so_com_os_tres_nomes_da_frente():
    recebidos = []
    entrega.sugerir(OBJETO, nomes=["a1", "b2", "c3", "d4", "e5"], procurar=lambda textos, comum, registro: recebidos.append(textos) or [compra(1)], julgar=escolhe(1), nomear=None)
    assert recebidos == [[OBJETO, "a1", "b2", "c3"]]


def test_a_segunda_procura_usa_os_outros_nomes_e_tira_o_que_o_modelo_ja_leu():
    """Ela pergunta só das compras novas, sem as da lista principal, as da tela, as da própria cidade e as que já se sabe que não têm o documento, e devolve só as iguais."""
    pedidos, juiz_falso = [], escolhe(2, 1)

    def procurar(textos, comum, registro):
        pedidos.append(textos)
        return [compra(1), compra(2)]

    def larga(textos, registro):
        pedidos.append(textos)
        return [compra(1), compra(5), compra(6), compra(7, municipio="Contagem"), compra(8), compra(9, forma=None), compra(4)]
    r = entrega.segunda_procura(OBJETO, ["a1", "b2", "c3", "d4"], "sabão", "termo_de_referencia", None, da_tela=[compra(6)["chave"]], sem_o_documento=lambda chaves: {compra(8)["chave"]},
                                procurar=procurar, procurar_larga=larga, nomear=diz("limpeza geral", "A1", custo=0.0001), julgar=juiz_falso)
    assert pedidos == [[OBJETO, "a1", "b2", "c3"], ["d4", "limpeza geral"]]
    assert [c["objeto"] for c in juiz_falso.viu] == ["material 5", "material 9", "material 4"] and all(len(c["objeto"]) <= entrega.LETRAS_DA_SEGUNDA for c in juiz_falso.viu)
    assert [(numero_de(c), c["relacao"]) for c in r["achadas"]] == [(5, "igual"), (9, "igual")] and r["custo_usd"] == pytest.approx(0.0005)
    assert entrega.segunda_procura(OBJETO, ["a1"], None, "edital", None, procurar=procurar, procurar_larga=larga, nomear=diz("A1"), julgar=juiz_falso)["achadas"] == []      # sem nome novo


def test_a_escolha_sai_assim_que_nenhuma_antes_dela_pode_ter_o_documento():
    k = [compra(n)["chave"] for n in (1, 2, 3)]
    cartoes = [[k[0], "parecida"], [k[1], "igual"], [k[2], "igual"]]
    escolha = lambda tem, falharam=(): entrega._a_escolha(cartoes, tem, falharam)  # noqa: E731
    assert escolha({}) == escolha({k[0]: True}) == escolha({k[1]: False}) == {"decidida": False, "chave": None}      # a parecida espera as iguais
    assert escolha({k[1]: True}) == {"decidida": True, "chave": k[1]} and escolha({k[2]: True, k[1]: False})["chave"] == k[2]
    assert escolha({k[0]: True, k[1]: False}, {k[2]})["chave"] == k[0]      # a que não abriu há pouco conta como sem o documento
    assert escolha({k[0]: False, k[1]: False, k[2]: False}) == {"decidida": True, "chave": None}      # nenhuma da tela serve


def test_a_etiqueta_de_contagem_pergunta_so_do_que_falta_e_sai_sem_ela_quando_o_modelo_falha():
    vistas = []

    def relacionar(objeto, compras):
        vistas.append([c["chave"] for c in compras])
        return {"relacao": {"b": "nenhuma"}, "custo_usd": 0.0003, "ms": 1.0}
    compras = [{"chave": "a", "objeto": "café"}, {"chave": "b", "objeto": "obra"}]
    r = entrega.relacao_das_de_contagem("café", compras, {"a": "igual"}, relacionar=relacionar)
    assert r["relacao"] == {"a": "igual", "b": "nenhuma"} and vistas == [["b"]] and r["custo_do_modelo_usd"] == 0.0003

    def falha(objeto, compras):
        raise juiz.ErroDoJuiz("fora do ar")
    assert entrega.relacao_das_de_contagem("café", compras, relacionar=falha)["relacao"] == {}
    for ruim in ({"compras": []}, {"compras": [{"chave": "a"}]}, {"compras": compras, "ditas": {"a": "talvez"}}):
        assert entrega.handler({"op": "compras_de_contagem.relacao", "objeto": "café", **ruim})["erro"].startswith("EntradaInvalida")


def test_o_portal_e_pedido_pela_mesma_conexao(monkeypatch):
    """26/12/2026: nos Estados Unidos cada aperto de mão novo com o portal custa perto de meio segundo."""
    feitos = []

    class Resposta:
        def __init__(self, status, corpo, **cabecalhos): self.status, self._corpo, self._cabecalhos = status, corpo, cabecalhos
        def getheader(self, nome, padrao=None): return self._cabecalhos.get(nome, padrao)
        def read(self, quantos): return self._corpo[:quantos]

    class Conexao:
        sock = type("Sock", (), {"settimeout": lambda self, s: None})()
        def request(self, metodo, caminho, headers): feitos.append((metodo, caminho, headers["User-Agent"]))
        def getresponse(self): return respostas.pop(0)
        def close(self): feitos.append("fechada")

    @contextlib.contextmanager
    def conexao(host):
        assert host == "www.pncp.gov.br"
        yield Conexao()
    monkeypatch.setattr(nuvem, "conexao", conexao)
    respostas = [Resposta(200, b"abc"), Resposta(200, b"abcdef"), Resposta(404, b"x")]
    assert [entrega._pela_mesma_conexao("https://www.pncp.gov.br/a/1", 5) for _ in range(3)] == [(200, b"abc", False), (200, b"abcde", True), (404, b"", False)]
    assert feitos.count("fechada") == 1 and all(f[1] == "/a/1" for f in feitos if f != "fechada")      # a que não leu tudo não volta para a reserva
