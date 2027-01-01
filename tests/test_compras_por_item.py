"""As compras que os órgãos já fizeram de cada item, e a conta que separa os finalistas de um pedido (contato/compras_por_item.py)."""
import csv
import io
import json
import re
import zipfile

import pytest

from contato import compras_por_item as compras
from contato import encaixe_no_catalogo, escolha_do_item
from contato import juiz_da_base_de_leitura as juiz
from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from contato.jobs import chegada_das_compras_por_item as chegada
from contato.lambdas import compras_banco
from tests.test_pedido_pelo_catalogo import CHAVES, con, envia, fonte, pedido, sessao_de, tratar  # noqa: F401

TITULOS = ["orgao_entidade_cnpj", "material_ou_servico", "cod_item_catalogo", "descricao_resumida", "descricao_detalhada"]
CANETA, TOALHA, LIMPEZA = "CANETA ESFEROGRAFICA AZUL", "PAPEL TOALHA INTERFOLHA", "SERVICO DE LIMPEZA PREDIAL"


def arquivo(pasta, linhas):
    texto = io.StringIO()
    csv.writer(texto, delimiter=";").writerows([TITULOS, *linhas])
    caminho = pasta / "compra_item_2026_11.csv.zip"
    with zipfile.ZipFile(caminho, "w") as z:
        z.writestr("compra_item_2026_11.csv", "\ufeff" + texto.getvalue())
    return caminho


def carregar(con, pasta, linhas, lote="2026-11", tamanho=10, fora=()):  # noqa: F811
    lidas = compras.ler_o_mes(arquivo(pasta, linhas), lambda chaves: compras.descricoes_do_catalogo(con, chaves), fora)
    return compras.gravar_o_mes(con, lote, tamanho, lidas)


BIC = [["1", "M", "1003", "", CANETA + " bic cristal ponta média"], ["2", "M", "1003", "", CANETA + " Bic Cristal para escrita"], ["3", "M", "1002", "", TOALHA],
       ["1", "S", "2001", "", LIMPEZA + " faxina diária das escolas"], ["4", "M", "77", "", "item que não está no catálogo"]]


@pytest.mark.parametrize(("texto", "sobra"), [
    (CANETA + " bic cristal", "bic cristal"), (CANETA, ""), ("Caneta Esferográfica Caneta Esferográfica Azul", ""), (CANETA + ". Em caso de divergência, vale o edital.", ""),
    (CANETA + " bic cristal. Conforme termo de referência.", "bic cristal.")])
def test_da_compra_fica_so_o_que_o_orgao_escreveu_alem_do_catalogo(texto, sobra):
    assert compras.so_o_do_orgao(texto, CANETA) == sobra


def test_a_palavra_da_pessoa_acha_o_item_pelas_compras_e_a_descricao_do_catalogo_tambem_conta(con, tmp_path):  # noqa: F811
    assert carregar(con, tmp_path, BIC) == {"itens": 3, "textos": 3, "itens_novos": 3, "palavras": 16}
    da_bic = compras.finalistas(con, "bic cristal")
    assert (da_bic[0]["codigo"], da_bic[0]["orgaos"]) == (1003, 2) and "bic cristal" in da_bic[0]["exemplo"]
    assert compras.finalistas(con, "faxina das escolas")[0]["codigo"] == 2001
    assert compras.finalistas(con, "papel toalha")[0]["codigo"] == 1002      # ninguém escreveu nada além do Catálogo, e a compra conta assim mesmo
    assert not compras.parecidas(con, "de da para") and not compras.parecidas(con, "helicóptero")


def test_o_mes_que_o_governo_refaz_troca_o_antigo_sem_somar_duas_vezes(con, tmp_path):  # noqa: F811
    carregar(con, tmp_path, BIC)
    carregar(con, tmp_path, BIC[:1], lote="2026-10", tamanho=5)
    assert compras.quantos_compraram(con, [(False, 1003)]) == {(False, 1003): 3}
    carregar(con, tmp_path, BIC, tamanho=11)
    assert compras.quantos_compraram(con, [(False, 1003), (True, 2001)]) == {(False, 1003): 3, (True, 2001): 1}
    carregar(con, tmp_path, [["9", "M", "1003", "", CANETA]], tamanho=12)
    assert compras.quantos_compraram(con, [(False, 1003), (True, 2001)]) == {(False, 1003): 2, (True, 2001): 0}
    assert compras.ja_lidos(con) == {"2026-10": 5, "2026-11": 12}
    assert con.execute("SELECT count(*) AS n FROM compra_do_item WHERE do_catalogo").fetchone()["n"] == 3
    assert con.execute("SELECT count(*) AS n FROM compra_do_item WHERE NOT do_catalogo AND texto <> ''").fetchone()["n"] == 1      # só a do lote de outubro


def test_o_orgao_que_fica_de_fora_nao_entra_em_conta_nenhuma(con, tmp_path):  # noqa: F811
    carregar(con, tmp_path, BIC, fora={"1"})
    assert compras.quantos_compraram(con, [(False, 1003), (True, 2001)]) == {(False, 1003): 1}


def test_sem_compra_nenhuma_na_base_a_busca_do_catalogo_ainda_da_finalistas(con):  # noqa: F811
    assert compras.finalistas(con, "caneta azul")[0]["codigo"] == 1003


def test_a_operacao_do_banco_devolve_os_finalistas_e_recusa_o_que_nao_e_texto(con, tmp_path):  # noqa: F811
    carregar(con, tmp_path, BIC)
    itens = compras_banco.executar(con, "pedido.candidatos", {"texto": "bic cristal", "nomes": ["caneta esferográfica"]})["itens"]
    assert itens[0]["codigo"] == 1003 and set(itens[0]) == {"tipo", "codigo", "descricao", "classe", "orgaos", "exemplo", "nota"}
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "pedido.candidatos", {"texto": "", "nomes": []})


def _na_tela(fonte, monkeypatch, resposta):  # noqa: F811
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/x")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda _: "chave")
    monkeypatch.setattr(escolha_do_item, "escolher", resposta)
    sessao = sessao_de(fonte, "saude")
    return envia(fonte, sessao, tratar(fonte, "/pedido", sessao=sessao), "escolher", n="1", t="caneta bic")


def test_a_escolha_do_modelo_chega_pronta_para_a_linha_e_a_falha_nao_diz_nada(con, fonte, tmp_path, monkeypatch):  # noqa: F811
    carregar(con, tmp_path, BIC)
    escolhe = lambda texto, finalistas, chave, **_: {"itens": finalistas([]), "por": "direto", "custo": 0.004, "a_vista": []}
    saida = _na_tela(fonte, monkeypatch, escolhe)
    assert saida["statusCode"] == 200 and '<option value="material:1003" selected>' in saida["body"] and "data-a-vista" not in saida["body"]

    def falha(*_, **__):
        raise escolha_do_item.EscolhaIndisponivel("x")
    saida = _na_tela(fonte, monkeypatch, falha)
    assert (saida["statusCode"], saida["body"]) == (204, "")


def test_o_pedido_em_duvida_mostra_tres_opcoes_com_a_mais_provavel_escolhida(con, fonte, tmp_path, monkeypatch):  # noqa: F811
    carregar(con, tmp_path, BIC)
    itens = [{"tipo": "material", "codigo": c, "descricao": f"COISA {c}"} for c in (1, 2, 3, 4)]
    corpo = _na_tela(fonte, monkeypatch, lambda *_, **__: {"itens": itens, "por": "pensando", "custo": 0.0, "a_vista": itens[:3]})["body"]
    assert re.findall(r'type="radio" name="v_1" value="material:(\d+)"( checked)?', corpo) == [("1", " checked"), ("2", ""), ("3", "")] and visual.QUAL_DESTES in corpo
    monkeypatch.setenv(tela.TRES_OPCOES_A_VISTA, "nao")
    assert "data-a-vista" not in _na_tela(fonte, monkeypatch, lambda *_, **__: {"itens": itens, "por": "pensando", "custo": 0.0, "a_vista": itens[:3]})["body"]


def test_o_texto_velho_do_mes_trocado_nao_aparece_mais_e_a_linha_dele_e_reaproveitada(con, tmp_path):  # noqa: F811
    """O usuário do ar não apaga linha: a troca grava por cima da linha velha e esvazia a que sobra."""
    do_mes = lambda *textos: [[str(n), "M", "1003", "", f"{CANETA} {texto}"] for n, texto in enumerate(textos, 1)]
    carregar(con, tmp_path, do_mes("lapiseira dourada", "borracha escolar"), tamanho=11)
    assert compras.parecidas(con, "lapiseira dourada")[0][2].endswith(" lapiseira dourada")
    carregar(con, tmp_path, do_mes("apontador vermelho"), tamanho=12)
    assert not compras.parecidas(con, "lapiseira dourada") and not compras.parecidas(con, "borracha escolar") and compras.parecidas(con, "apontador")[0][2].endswith(" apontador vermelho")
    assert sorted(l["texto"] for l in con.execute("SELECT texto FROM compra_do_item WHERE NOT do_catalogo").fetchall()) == ["", f"{CANETA.lower()} apontador vermelho"]


def test_a_chegada_so_baixa_o_mes_que_mudou_e_pula_o_que_o_governo_nao_publicou(con, tmp_path, monkeypatch):  # noqa: F811
    na_origem = {"2026-10": None, "2026-11": 7, "2026-12": 9}
    baixados = []
    monkeypatch.setattr(chegada, "PAUSA_S", 0)
    monkeypatch.setattr(chegada, "os_nomes_do_pacote", lambda pedir: 0)      # os do pacote inteiro têm teste em tests/test_consertos_do_qa.py
    monkeypatch.setattr(chegada, "tamanho_na_origem", na_origem.get)
    monkeypatch.setattr(chegada, "baixar", lambda mes, destino: (baixados.append(mes), destino.write_bytes(arquivo(tmp_path, BIC).read_bytes())))
    pedir = lambda op, argumentos: json.loads(json.dumps(compras_banco.executar(con, op, json.loads(json.dumps(argumentos)))))
    assert [c["mes"] for c in chegada.rodada(pedir, "2026-10", "2026-12")] == ["2026-12", "2026-11"] and chegada.rodada(pedir, "2026-10", "2026-12") == []
    na_origem["2026-12"] = 10
    chegada.rodada(pedir, "2026-10", "2026-12")
    assert baixados == ["2026-12", "2026-11", "2026-12"] and compras.quantos_compraram(con, [(False, 1003)]) == {(False, 1003): 4}


@pytest.mark.parametrize(("texto", "ordem"), [("poste", [2, 3, 1]), ("Postes", [2, 3, 1]), ("transporte de poste até a obra", [1, 2, 3]), ("poste 9 m", [1, 2, 3]), ("helicóptero", [1, 2, 3])])
def test_quem_escreve_so_o_nome_da_coisa_ve_a_coisa_antes_do_servico_feito_com_ela(texto, ordem):
    itens = [{"tipo": "servico", "codigo": 1, "descricao": "TRANSPORTE DE POSTES"}, {"tipo": "material", "codigo": 2, "descricao": "POSTE CONCRETO, ALTURA: 9 M"},
             {"tipo": "material", "codigo": 3, "descricao": "ABRAÇADEIRA, APLICAÇÃO: POSTE"}]
    assert [i["codigo"] for i in encaixe_no_catalogo.produto_antes(texto, itens)] == ordem


@pytest.mark.parametrize(("nota", "ordem"), [(9.0, [1, 2, 3]), (6.0, [2, 3, 1])])
def test_o_servico_que_as_compras_dizem_com_folga_nao_cai_para_o_fim(nota, ordem):
    """"publicação de editais" é serviço, e havia um material chamado PUBLICAÇÃO PERIÓDICA que mandava todo serviço para o fim da lista (28/12/2026)."""
    itens = [{"tipo": "servico", "codigo": 1, "descricao": "PUBLICACAO LEGAL / EDITAIS", "nota": nota}, {"tipo": "material", "codigo": 2, "descricao": "PUBLICAÇÃO PERIÓDICA, TIPO: JORNAL", "nota": 4.0},
             {"tipo": "material", "codigo": 3, "descricao": "MURAL, APLICAÇÃO: EDITAIS", "nota": 1.0}]
    assert [i["codigo"] for i in compras._produto_antes("publicação de editais", itens)] == ordem
