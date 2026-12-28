"""O que o sistema faz sozinho na compra (contato/segue_sozinho.py): com o pedido confirmado, ninguém escolhe modelo nem manda escrever, e cada etapa tem um botão principal só."""
import re
import time

import pytest

from contato import compra_em_andamento, nuvem, pesquisa_de_precos, segue_sozinho, tela_do_piloto as tela
from contato import tela_compras_parecidas as parecidas
from contato import tela_do_documento as doc
from contato.lambdas import redator as na_nuvem
from tests.test_compra_em_andamento import abrir, banco, certo, escolher, piloto, quem  # noqa: F401
from tests.test_tela_da_compra import com_o_exemplo, site  # noqa: F401

PARECIDA = "18715508000131-1-000123/2025"


def principais(pagina):
    """O texto de cada botão principal que a pessoa vê no corpo da página, sem os que estão dentro de formulário fechado."""
    corpo = re.sub(r'<form[^>]*\bhidden\b.*?</form>|<template.*?</template>', "", pagina.split('id="conteudo"')[-1], flags=re.S)
    return [re.sub("<[^>]+>", "", t).strip() for t in re.findall(r'<(?:a|button) class="br-button primary[^>]*>(.*?)</(?:a|button)>', corpo, re.S)]


@pytest.fixture
def chamadas(monkeypatch):
    feitas = []
    monkeypatch.setenv(doc.VARIAVEL_DO_REDATOR, "funcao-do-redator")
    monkeypatch.setattr(nuvem, "disparar", lambda funcao, evento, **_: feitas.append(evento))
    return feitas


@pytest.fixture
def busca(monkeypatch):
    """A busca do modelo sem rede: uma compra igual, nenhuma, ou a que demora."""
    diz = {"lista": {"compras": [], "sugerida": None, "modelo_disse": "nenhuma", "medida": {}}, "demora": 0.0}
    monkeypatch.setattr(tela.Fonte, "tres_compras", lambda self, *a, **k: time.sleep(diz["demora"]) or diz["lista"])
    return diz


def test_ate_confirmar_o_unico_botao_principal_e_o_de_completar_o_pedido(site, quem, chamadas, busca):  # noqa: F811
    compra = abrir(quem["saude"])
    for rota, mais in (("/compra", ""), ("/documento", "&tipo=estudo_tecnico")):
        pagina = site.pagina("saude", rota, f"processo={compra}{mais}")
        assert principais(pagina) == ["Completar o pedido"] and f"/completar?processo={compra}" in pagina, rota
    assert site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "seguir", "pedaco": "1"})["body"] == '{"parou": "pedido"}' and chamadas == []


def test_quem_confirma_o_pedido_nao_aperta_mais_nada_ate_o_estudo(site, quem, banco, chamadas, busca):  # noqa: F811
    compra = abrir(quem["saude"])
    assert site.confirma("saude", compra).endswith(f"/compra?processo={compra}&feito=completo")
    assert [e["op"] for e in chamadas] == ["redator.preparar", "redator.escrever"]          # os preços e o estudo
    lida = compra_em_andamento.ler(banco, quem["saude"], compra)
    assert lida["modelo"]["origem"] == "sem_modelo" and lida["documentos"]["estudo_tecnico"]["estado"] == "escrevendo"
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert principais(pagina) == [] and "Você pode sair e voltar." in pagina and "<strong>Preços</strong>" in pagina and "Trocar o modelo" in pagina
    agora = site.abre("saude", "/compra", f"processo={compra}&pedaco=agora")["body"]
    assert "data-acompanha" in agora and "O sistema está escrevendo o estudo técnico" in agora


def test_a_linha_do_plano_que_ainda_nao_chegou_nao_segura_a_compra(site, quem, banco, chamadas, busca):  # noqa: F811
    """Quem confirma antes de a linha do plano chegar segue na hora. O estudo começa, e a linha espera na página da compra, com o único botão principal."""
    compra = abrir(quem["saude"])
    assert site.confirma("saude", compra, plano_depois="1").endswith(f"/compra?processo={compra}&feito=guardado")
    lida = compra_em_andamento.ler(banco, quem["saude"], compra)
    assert lida["plano"] and lida["documentos"]["estudo_tecnico"]["estado"] == "escrevendo"
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert principais(pagina) == ["Confirmar a linha"] and "Falta confirmar a linha do plano anual" in pagina and "Falta confirmar o pedido" not in pagina
    assert [e["op"] for e in chamadas] == ["redator.preparar", "redator.escrever"]
    confirmou = site.abre("saude", "/completar", campos={"processo": str(compra), "acao": "plano", "plano": "fora"})["headers"]["location"]
    assert confirmou.endswith("&feito=linha") and "O estudo técnico já escrito não muda sozinho." in site.pagina("saude", "/compra", f"processo={compra}&feito=linha")          # o aviso não promete o que não acontece
    assert "Falta confirmar a linha do plano anual" not in site.pagina("saude", "/compra", f"processo={compra}")


def test_a_busca_que_nao_cabe_no_clique_termina_na_pagina_da_compra(site, quem, banco, chamadas, busca, monkeypatch):  # noqa: F811
    monkeypatch.setattr(segue_sozinho, "PRAZO_DO_CLIQUE_S", 0.2)
    monkeypatch.setattr(segue_sozinho.seguir, "__kwdefaults__", {"prazo_s": 0.2, "com_calma": False})
    busca["demora"], compra = 0.6, abrir(quem["saude"])
    comeco = time.monotonic()
    site.confirma("saude", compra)
    assert time.monotonic() - comeco < 3 and [e["op"] for e in chamadas] == ["redator.preparar"]
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "data-segue" in pagina and principais(pagina) == ["Escrever o estudo técnico"]          # sem JavaScript, o botão diz o que faz, e é um só
    busca["demora"] = 0.0
    assert "escrevendo" in site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "seguir", "pedaco": "1"})["body"]
    assert site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "seguir", "pedaco": "1"})["statusCode"] == 200          # a segunda aba não começa outra vez
    assert [e["op"] for e in chamadas].count("redator.escrever") == 1


def test_a_aprovacao_abre_a_etapa_seguinte_ja_escrevendo_e_cada_etapa_tem_um_botao(site, quem, banco, com_o_exemplo, busca, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pesquisa_de_precos, "o_que_impede", lambda *a: None)
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    site.confirma("saude", compra)
    da = lambda pessoa: principais(site.pagina(pessoa, "/compra", f"processo={compra}"))  # noqa: E731
    anda = lambda pessoa, etapa, acao, por: site.abre(pessoa, "/compra", campos={"processo": str(compra), "acao": acao, "por": por, "etapa": etapa})["statusCode"]  # noqa: E731
    assert da("saude") == ["Enviar ao setor de compras"] and da("central") == []
    assert anda("saude", "estudo-tecnico", "enviou", "secretaria") == 303 and da("central") == ["Aprovar"]
    assert anda("central", "estudo-tecnico", "aprovou", "compras") == 303
    assert anda("saude", "pesquisa-de-precos", "enviou", "secretaria") == 303 and da("central") == ["Fechar o valor"]
    assert anda("central", "pesquisa-de-precos", "aprovou", "compras") == 303
    # quem fechou o valor é o setor de compras, e o termo, que é da secretaria, já está escrito
    assert compra_em_andamento.ler(banco, quem["saude"], compra)["documentos"]["termo_de_referencia"]["estado"] == "pronto"
    assert da("saude") == ["Enviar ao setor de compras"]


@pytest.fixture
def fora(monkeypatch):
    """A função dos outros órgãos sem rede: uma compra que é a mesma coisa, com o documento por conferir, até o teste dizer o que foi achado nele."""
    diz = {"busca": {"situacao": "encontradas", "compras": [{"chave_compra": "46422408000152-1-000152/2026", "objeto": "Drones", "orgao": "Prefeitura de Santa Bárbara d'Oeste",
                                                            "linhas_da_mesma_compra": ["46422408000152-1-000152/2026"], "tem_o_documento": None, "relacao": "igual"}], "reserva": [], "sugerida": None, "so_proximas": False, "sem_o_modelo": False},
           "tem": {}, "escolha": {"decidida": False, "chave": None}, "buscas": 0, "demora": 0.0}

    def busca(*_):
        diz["buscas"] += 1
        time.sleep(diz["demora"])
        return diz["busca"]
    monkeypatch.setenv(parecidas.VARIAVEL_FUNCAO_DE_FORA, "de-fora")
    monkeypatch.setattr(parecidas, "buscar_de_fora", busca)
    monkeypatch.setattr(parecidas, "adiantar_os_textos", lambda *a: None)
    monkeypatch.setattr(parecidas, "conferidas", lambda *a, **k: (diz["tem"], diz["escolha"]))
    monkeypatch.setattr(segue_sozinho, "PRAZO_DA_PAGINA_S", 0.3)
    return diz


def seguir_pela_pagina(site, compra):  # noqa: F811
    return site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "seguir", "pedaco": "1"})["body"]


def test_o_prazo_que_acaba_com_documento_por_conferir_nao_vira_sem_modelo(site, quem, banco, chamadas, busca, fora):  # noqa: F811
    """A conferência a frio passou do prazo da página (39,7 s contra 24 s, em 28/12/2026), e a compra saía sem modelo. Agora a página chama de novo, e a segunda continua de onde a primeira parou."""
    compra = abrir(quem["saude"])
    assert site.confirma("saude", compra).endswith(f"/compra?processo={compra}&feito=completo")
    assert [seguir_pela_pagina(site, compra) for _ in range(2)] == ['{"parou": "escolhendo"}'] * 2
    lida = compra_em_andamento.ler(banco, quem["saude"], compra)
    assert lida["modelo"] is None and "estudo_tecnico" not in lida["documentos"] and "escolhendo a compra que serve de modelo" in site.pagina("saude", "/compra", f"processo={compra}")
    fora.update(tem={"46422408000152-1-000152/2026": True}, escolha={"decidida": True, "chave": "46422408000152-1-000152/2026"})
    assert seguir_pela_pagina(site, compra) == '{"parou": "escrevendo"}'
    lida = compra_em_andamento.ler(banco, quem["saude"], compra)
    assert (lida["modelo"]["origem"], lida["modelo"]["chave_compra"]) == ("outro_orgao", "46422408000152-1-000152/2026") and lida["documentos"]["estudo_tecnico"]["estado"] == "escrevendo"


@pytest.mark.parametrize("muda", ["a busca falhou", "o modelo caiu", "o documento não abriu"])
def test_o_que_nao_respondeu_nao_quer_dizer_que_nenhuma_serve(site, quem, banco, chamadas, busca, fora, monkeypatch, muda):  # noqa: F811
    compra, chave = abrir(quem["saude"]), "46422408000152-1-000152/2026"
    if muda == "a busca falhou":
        fora["busca"] = {"situacao": "falhou", "compras": [], "reserva": [], "sugerida": None, "so_proximas": False}
    elif muda == "o modelo caiu":
        fora["busca"]["sem_o_modelo"] = True
    else:
        fora.update(tem={chave: None}, escolha={"decidida": True, "chave": None})          # o portal recusou agora: a função diz que não vai saber
    site.confirma("saude", compra)
    assert seguir_pela_pagina(site, compra) == '{"parou": "escolhendo"}' and compra_em_andamento.ler(banco, quem["saude"], compra)["modelo"] is None
    monkeypatch.setattr(segue_sozinho, "NAO_ABRE_EM", segue_sozinho.timedelta(0))          # meia hora depois, só o documento que não abre deixa de contar
    assert seguir_pela_pagina(site, compra) == ('{"parou": "escrevendo"}' if muda == "o documento não abriu" else '{"parou": "escolhendo"}')


def test_a_compra_que_foi_aberta_e_nao_tem_o_documento_deixa_comecar_sem_modelo(site, quem, banco, chamadas, busca, fora):  # noqa: F811
    fora.update(tem={"46422408000152-1-000152/2026": False}, escolha={"decidida": True, "chave": None})
    compra = abrir(quem["saude"])
    site.confirma("saude", compra)
    assert seguir_pela_pagina(site, compra) == '{"parou": "escrevendo"}' and compra_em_andamento.ler(banco, quem["saude"], compra)["modelo"]["origem"] == "sem_modelo"


def test_duas_abas_nao_escolhem_ao_mesmo_tempo(site, quem, chamadas, busca, fora, novo_banco_url):  # noqa: F811
    """Com a escolha andando numa aba, a outra só espera. A vez é a mesma que outra máquina da nuvem veria, no banco."""
    compra = abrir(quem["saude"])
    site.confirma("saude", compra)
    antes = fora["buscas"]
    da_outra = {"usuario_id": quem["saude"], "processo_id": compra, "trabalho": "modelo", "quem": "outra-aba"}
    assert certo("complemento.pegar_a_vez", **da_outra)["minha"] and seguir_pela_pagina(site, compra) == '{"parou": "escolhendo"}' and fora["buscas"] == antes
    certo("complemento.soltar_a_vez", **da_outra)
    fora.update(tem={"46422408000152-1-000152/2026": True}, escolha={"decidida": True, "chave": "46422408000152-1-000152/2026"})
    assert seguir_pela_pagina(site, compra) == '{"parou": "escrevendo"}' and fora["buscas"] == antes + 1


def test_quem_fecha_a_pagina_tem_o_modelo_escolhido_do_mesmo_jeito(site, quem, banco, chamadas, busca, fora, monkeypatch):  # noqa: F811
    """A função do redator tenta de novo até o documento ser conferido, e quando o tempo dela acaba ela chama a si mesma."""
    compra, pausas = abrir(quem["saude"]), []
    site.confirma("saude", compra)
    monkeypatch.setenv(na_nuvem.FUNCAO_BANCO, "banco")
    monkeypatch.setattr(tela, "fonte_pela_lambda", lambda funcao: tela.fonte_direta(banco))
    evento, seguintes = {"op": "redator.preparar", "usuario_id": quem["saude"], "processo_id": compra, "confirmado": True}, []
    tempo = iter([900.0, 100.0])
    assert na_nuvem.seguir_sem_a_pagina(evento, resta=lambda: next(tempo), dormir=pausas.append, chamar_a_seguinte=seguintes.append) == "continua" and seguintes == [{**evento, "etapa": 2}]
    assert na_nuvem.seguir_sem_a_pagina({**evento, "etapa": na_nuvem.ETAPAS}, resta=lambda: 100.0, dormir=pausas.append, chamar_a_seguinte=seguintes.append) == "escolhendo" and len(seguintes) == 1

    def dorme(segundos):
        pausas.append(segundos)
        if len(pausas) == 4:
            fora.update(tem={"46422408000152-1-000152/2026": True}, escolha={"decidida": True, "chave": "46422408000152-1-000152/2026"})
    assert na_nuvem.seguir_sem_a_pagina(evento, resta=lambda: 900.0, dormir=dorme, chamar_a_seguinte=None) == "escrevendo" and pausas[1:] == [30.0, 45.0, 67.5]
    assert compra_em_andamento.ler(banco, quem["saude"], compra)["modelo"]["origem"] == "outro_orgao"
