"""Várias pessoas ao mesmo tempo: as vagas das buscas pesadas (contato/vez_da_busca.py), e a busca que não segue quando a página já desistiu (02/01/2027)."""
from __future__ import annotations

import re
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

from contato import busca_de_precos, db, escolha_do_item, ia_sem_resposta, nuvem, pesquisa_de_precos, preparo_dos_precos, vez_da_busca
from contato import juiz_da_base_de_leitura as juiz
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco
from tests.test_compra_em_andamento import banco, certo, piloto, quem  # noqa: F401
from tests.test_pesquisa_de_precos import carregar, preco
from tests.test_preparo_dos_precos import compra, modelo, no_banco  # noqa: F401


@contextmanager
def ocupadas(con, *vagas):
    """Outras pessoas, na conexão delas, com a busca rodando nestas vagas."""
    con.execute("BEGIN")
    try:
        for v in vagas:
            con.execute("SELECT pg_advisory_xact_lock(hashtext('busca pesada'), %s)", (v,))
        yield
    finally:
        con.execute("ROLLBACK")


def procurar_item():
    return certo("pedido.candidatos", texto="papel sulfite", nomes=[])


def test_sem_vaga_a_busca_do_item_volta_na_hora_e_nao_diz_que_nada_foi_achado(banco):  # noqa: F811
    with ocupadas(banco, *vez_da_busca.DO_ITEM):
        inicio = time.perf_counter()
        assert procurar_item() == {"sem_vez": True} and time.perf_counter() - inicio < 2
    assert "itens" in procurar_item()


def test_os_precos_nunca_tomam_a_vaga_de_quem_espera_o_item(banco, quem, compra):  # noqa: F811
    (item,) = certo("precos.a_preparar", usuario_id=quem["saude"], processo_id=compra)["itens"]
    dele = {"usuario_id": quem["saude"], "processo_id": compra, "item_id": item["item_id"]}
    assert set(vez_da_busca.DO_ITEM) > set(vez_da_busca.DOS_PRECOS) and len(vez_da_busca.DO_ITEM) < 15      # o resto das 15 cópias da função do banco é das telas
    with ocupadas(banco, *vez_da_busca.DOS_PRECOS):
        assert certo("precos.candidatos", **dele) == {"sem_vez": True}
        assert "itens" in procurar_item()
    assert len(certo("precos.candidatos", **dele)["candidatos"]) == 5


def test_a_busca_de_precos_nao_espera_nem_segura_a_trava_das_gravacoes(banco, quem, compra):  # noqa: F811
    """Era a fila escondida: toda gravação do sistema espera a mesma trava, e a busca de preços ficava com ela do começo ao fim."""
    (item,) = certo("precos.a_preparar", usuario_id=quem["saude"], processo_id=compra)["itens"]
    with db.escrever(banco):
        banco.execute("SET LOCAL idle_in_transaction_session_timeout = 20000")
        inicio = time.perf_counter()
        assert certo("precos.candidatos", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"])["candidatos"]
        assert time.perf_counter() - inicio < 5


def test_a_pagina_que_procura_sozinha_procura_fora_da_trava(banco, quem, compra, monkeypatch):  # noqa: F811
    livre, de_verdade = [], busca_de_precos.achar

    def achar(*args):
        livre.append(banco.execute("SELECT pg_try_advisory_xact_lock(hashtext('contato:' || current_schema())) AS livre").fetchone()["livre"])
        return de_verdade(*args)
    monkeypatch.setattr(busca_de_precos, "achar", achar)
    (item,) = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"]
    assert livre == [True] and item["precos"]


def test_o_preparo_espera_a_vaga_sem_ocupar_o_banco_e_segue_quando_ela_chega(quem, compra, monkeypatch):  # noqa: F811
    monkeypatch.setattr(vez_da_busca, "PERGUNTA_DE_NOVO_S", (0.0, 0.0))
    recusas = [vez_da_busca.SEM_VEZ] * 3
    chamar = lambda op, argumentos: recusas.pop() if op == "precos.candidatos" and recusas else no_banco(op, argumentos)  # noqa: E731
    chamar = vez_da_busca.esperando_a_vez(chamar, 20, lambda: juiz.ErroDoJuiz("sem vaga"))
    assert preparo_dos_precos.preparar(chamar, quem["saude"], compra, "chave", modelo())["prontos"] == 1 and not recusas


def test_sem_vaga_ate_o_prazo_o_item_volta_na_chamada_seguinte_e_o_tipo_nao_se_paga_de_novo(quem, compra, monkeypatch):  # noqa: F811
    monkeypatch.setattr(vez_da_busca, "PERGUNTA_DE_NOVO_S", (0.05, 0.05))
    sem = lambda op, argumentos: vez_da_busca.SEM_VEZ if op == "precos.candidatos" else no_banco(op, argumentos)  # noqa: E731
    sem = vez_da_busca.esperando_a_vez(sem, 1.0, lambda: juiz.ErroDoJuiz("sem vaga"))
    r = preparo_dos_precos.preparar(sem, quem["saude"], compra, "chave", modelo())
    assert (r["prontos"], r["faltam"]) == (0, 1) and r["custo_usd"] > 0
    assert certo("precos.a_preparar", usuario_id=quem["saude"], processo_id=compra, quem="outra-chamada")["itens"][0]["tipo"]


def test_a_escolha_do_item_desiste_da_vaga_no_prazo_da_pagina():
    vezes = []
    fonte = tela.Fonte(lambda op, argumentos: vezes.append(op) or vez_da_busca.SEM_VEZ)
    nuvem.esperar_vaga_ate(time.monotonic() + 0.4)
    try:
        inicio = time.monotonic()
        with pytest.raises(tela.SemVaga):
            fonte.candidatos("papel", [])
        assert time.monotonic() - inicio < 2 and len(vezes) > 1
    finally:
        nuvem.esperar_vaga_ate(None)


def test_o_servidor_acaba_antes_de_a_pagina_desistir():
    """A busca do item não pode começar tão tarde que termine depois de a página largar: ela seguraria uma cópia da função do banco para ninguém."""
    js = (Path(tela.__file__).parent / "tela_estatica" / "tela.js").read_text(encoding="utf-8")
    escolha = js[js.index("var pedirEscolha"):js.index("var consultar")]
    assert re.findall(r"controle\.abort\(\); \}, (.+?)\);", escolha) == ["1000 * pedido.getAttribute('data-corte-da-ia')"]
    assert escolha_do_item.PRAZO_S < ia_sem_resposta.CORTE_DA_TELA_S == 5      # Decisão 397: até 5 segundos
    assert tela.ESPERA_NA_LINHA_S["escolher"] + compras_banco.PRAZO_DOS_CANDIDATOS_S < escolha_do_item.PRAZO_S
    consulta = js[js.index("var consultar"):js.index("var pedirItem")]
    assert re.findall(r"controle\.abort\(\); \}, (\d+)\)", consulta) == ["8000"] and tela.ESPERA_NA_LINHA_S["linha"] + 2.5 < 8


@pytest.mark.parametrize("acao", ["linha", "escolher"])
def test_a_linha_do_pedido_diz_ate_quando_espera_vaga(acao, monkeypatch):
    class Parou(Exception):
        pass

    def cascata(*_):
        raise Parou
    ate = []
    monkeypatch.setattr(nuvem, "esperar_vaga_ate", ate.append)
    monkeypatch.setattr(tela, "_cascata", cascata)
    evento = {"body": f"acao={acao}&t=papel", "headers": {"content-type": "application/x-www-form-urlencoded"}}
    agora = time.monotonic()
    with pytest.raises(Parou):
        tela._pedido(evento, None, 1, "sessao", "", "POST", "segredo")
    assert len(ate) == 1 and ate[0] - agora == pytest.approx(tela.ESPERA_NA_LINHA_S[acao], abs=0.5)


def no_meio_da_busca(monkeypatch, faz):
    """A busca da página roda, e antes de ela gravar acontece `faz`, uma vez só, noutra conexão."""
    de_verdade = busca_de_precos.achar

    def achar(*args):
        achados = de_verdade(*args)
        monkeypatch.setattr(busca_de_precos, "achar", de_verdade)
        faz()
        return achados
    monkeypatch.setattr(busca_de_precos, "achar", achar)


def conferir(con, usuario_id, compra_id):
    """O preparo de outra página, na conexão dela, com o modelo aceitando todas as compras. Volta quantos itens esperavam."""
    itens = pesquisa_de_precos.a_preparar(con, usuario_id, compra_id)["itens"]
    for i in itens:
        achadas = pesquisa_de_precos.candidatos(con, usuario_id, compra_id, item_id=i["item_id"])["candidatos"]
        pesquisa_de_precos.guardar(con, usuario_id, compra_id, item_id=i["item_id"], conferencia=[{"id": c["id"], "nota": c["nota"], "veredito": "mesmo", "cabem": 1, "porque": ""} for c in achadas])
    return len(itens)


def quantas_linhas(con):
    return [l["conferido"] for l in con.execute("SELECT conferido FROM precos_achados_do_item ORDER BY id").fetchall()]


def test_o_preco_conferido_no_meio_da_busca_da_pagina_nao_muda_sem_ninguem_pedir(banco, quem, compra, monkeypatch):  # noqa: F811
    """A busca sozinha gravava depois do conferido, e a linha dela era lida como pedido de pesquisa nova. Com preço novo na base, o valor mudava (conferência do PR 537, 02/01/2027)."""
    dela = {"usuario_id": quem["saude"], "processo_id": compra}
    no_meio_da_busca(monkeypatch, lambda: conferir(banco, quem["saude"], compra))
    (item,) = certo("precos.ler", **dela)["itens"]
    assert quantas_linhas(banco) == [True] and item["conferido"] and not item["espera"] and not item["pedida"]
    carregar(banco, *[preco(n, 2000.0) for n in range(20, 26)])
    assert conferir(banco, quem["saude"], compra) == 0
    assert certo("precos.ler", **dela)["itens"][0]["unitario"] == item["unitario"]


def test_duas_paginas_da_mesma_compra_gravam_o_preco_uma_vez(banco, quem, compra, monkeypatch):  # noqa: F811
    # a outra página pegou a outra vaga dos preços, e acabou antes
    no_meio_da_busca(monkeypatch, lambda: pesquisa_de_precos.ler(banco, quem["saude"], compra))
    (item,) = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"]
    assert quantas_linhas(banco) == [False] and item["precos"]


def test_a_pagina_que_procura_sozinha_tambem_espera_a_vaga(banco, quem, compra):  # noqa: F811
    dela = {"usuario_id": quem["saude"], "processo_id": compra}
    with ocupadas(banco, *vez_da_busca.DOS_PRECOS):
        assert certo("precos.ler", **dela) == certo("consultadas.pesquisa", **dela, so_item=0) == {"sem_vez": True}
        assert certo("consultadas.pesquisa", **dela, procura=False)["itens"][0]["falta"] == "sem_pesquisa"      # quem só acompanha não precisa de vaga
    assert quantas_linhas(banco) == [] and certo("precos.ler", **dela)["itens"][0]["precos"]
    with ocupadas(banco, *vez_da_busca.DOS_PRECOS):
        assert certo("precos.ler", **dela)["itens"][0]["precos"]      # sem nada a procurar, também não


def test_sem_vaga_a_pagina_abre_com_o_que_ha_e_a_planilha_nao_sai_pela_metade(monkeypatch):
    monkeypatch.setattr(vez_da_busca, "PERGUNTA_DE_NOVO_S", (0.01, 0.01))
    monkeypatch.setattr(tela, "ESPERA_PELOS_PRECOS_S", 0.1)
    pedidos, como_esta = [], {"itens": [{"falta": "sem_pesquisa"}]}
    fonte = tela.Fonte(lambda op, a: pedidos.append(a) or (como_esta if a.get("procura") is False else vez_da_busca.SEM_VEZ))
    assert fonte.precos(1, 2, so_item=0) == como_esta and len(pedidos) > 2 and pedidos[-1] == {"usuario_id": 1, "processo_id": 2, "so_item": 0, "procura": False}
    nuvem.esperar_vaga_ate(time.monotonic() + 0.1)
    try:
        with pytest.raises(tela.SemVaga):
            fonte.precos(1, 2)
    finally:
        nuvem.esperar_vaga_ate(None)
