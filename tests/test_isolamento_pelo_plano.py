"""A prova desfeita do isolamento pelo plano anual (item 0.4, 24/12/2026), pela função do banco com o usuário restrito, como no ar."""
from __future__ import annotations

import pytest

from contato import busca_do_piloto, db
from tests.test_compras_piloto import piloto  # noqa: F401 - a fixture do banco com o usuário restrito
from tests.test_login_por_secretaria import AGORA, chamar, montar

TABELAS = ("compra_publicada_do_orgao", "ligacao_do_plano_anual", "usuario", "item_do_plano_anual", "secretaria_do_item_do_plano")

@pytest.fixture(autouse=True)
def sem_a_trava_das_etapas(monkeypatch):
    """Aqui se testa quem vê cada linha. Que o movimento solto só vale depois do edital pronto está em tests/test_compra_em_andamento.py."""
    from contato import processo_da_compra as p
    monkeypatch.setattr(p, "PRIMEIRA_ETAPA_FORA_DA_PAGINA", "pedido")


@pytest.fixture
def cidade(piloto, monkeypatch):  # noqa: F811
    c = montar(piloto, monkeypatch, ["saude", "educacao", "fazenda"])
    with db.escrever(c.dono):
        c.dono.execute("INSERT INTO plano_anual_de_contratacoes (id_pca, cnpj_orgao, ano, total_de_itens, valor_total, lido_em, conferido_em) "
                       "VALUES ('PCA-TESTE/2026', '00000000000191', 2026, 2, 0, %s, %s)", (AGORA, AGORA))
        for numero, slug in ((1, "saude"), (2, "educacao")):
            c.dono.execute("INSERT INTO item_do_plano_anual (id_pca, numero_item, cnpj_orgao, ano, descricao, lido_em) "
                           "VALUES ('PCA-TESTE/2026', %s, '00000000000191', 2026, 'Item', %s)", (numero, AGORA))
            c.dono.execute("INSERT INTO secretaria_do_item_do_plano (id_pca, numero_item, secretaria_id, nome_lido, origem, como, calculada_em) "
                           "SELECT 'PCA-TESTE/2026', %s, id, nome, 'pdf', 'pdf_unico', %s FROM secretaria WHERE slug = %s", (numero, AGORA, slug))
    yield c
    c.dono.close()


def _retrato(c):
    return {t: sorted(map(str, (tuple(l) for l in c.dono.execute(f"SELECT * FROM {t}").fetchall()))) for t in TABELAS}


def _provar(c, usuario_id=None, **campos):
    return chamar("prova.isolamento_pelo_plano", usuario_id=usuario_id or c.central, **{"secretaria": "saude", "outra": "educacao", **campos})


@pytest.mark.parametrize("dona, outra, item", [("saude", "educacao", 1), ("educacao", "saude", 2)])
def test_so_a_dona_da_linha_e_o_central_acham_a_compra_e_nada_fica(cidade, dona, outra, item):
    antes = _retrato(cidade)
    resposta = _provar(cidade, secretaria=dona, outra=outra)
    assert resposta["ok"] is True, resposta
    r = resposta["resultado"]
    assert r["ok"] is True, [p for p in r["passos"] if not p["certo"]]
    vistos = {p["passo"]: p["visto"] for p in r["passos"]}
    assert (vistos[f"{dona} acha a compra com ligacao certa"], vistos[f"{outra} acha a compra com ligacao certa"]) == (1, 0)
    assert vistos[f"{dona} acha a compra com ligacao em duvida"] == 0
    assert r["linha_do_plano"] == {"id_pca": "PCA-TESTE/2026", "numero_item": item}
    assert _retrato(cidade) == antes


def test_a_prova_acusa_a_busca_que_mostra_a_compra_para_todas(cidade, monkeypatch):
    """Se a regra da busca quebrar, a prova tem de dizer. Aqui a busca trata toda secretaria como central."""
    original = busca_do_piloto._secretarias_visiveis
    monkeypatch.setattr(busca_do_piloto, "_secretarias_visiveis", lambda *a, **k: (True, original(*a, **k)[1]))
    antes = _retrato(cidade)
    r = _provar(cidade)["resultado"]
    assert r["ok"] is False
    assert "educacao acha a compra com ligacao certa" in [p["passo"] for p in r["passos"] if not p["certo"]]
    assert _retrato(cidade) == antes


def test_erro_no_meio_da_prova_nao_deixa_linha(cidade, monkeypatch):
    antes = _retrato(cidade)
    monkeypatch.setattr("contato.ligacao_do_plano.inserir", lambda *a: 1 / 0)
    assert _provar(cidade)["ok"] is False
    assert _retrato(cidade) == antes


@pytest.mark.parametrize("campos", [{"outra": "saude"}, {"outra": "nao-existe"}, {"secretaria": "fazenda"}, {"sobra": 1}])
def test_pedido_errado_e_recusado_sem_gravar(cidade, campos):
    antes = _retrato(cidade)
    assert _provar(cidade, **campos)["ok"] is False
    assert _retrato(cidade) == antes


def test_so_o_central_roda_a_prova(cidade):
    assert _provar(cidade, cidade.usuarios["saude"])["ok"] is False
