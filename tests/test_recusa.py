"""A regra do item que o portal recusa (carga_mapa/recusa.py), com uma fila e um portal de mentira. Cada fila de verdade tem o teste dela, com o primeiro item recusado em
três rodadas."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from carga_mapa import recusa

RAIZ = Path(__file__).resolve().parents[1]
FUSO = dt.timezone(dt.timedelta(hours=-3))
NOITE = dt.datetime(2026, 12, 25, 0, 40, tzinfo=FUSO)


def rodada(fila: list[str], recusados: dict[str, bool], guardadas: dict, dia: int = 0, **extra) -> dict:
    """Uma noite de leitura. `recusados` diz os itens que o portal recusa, e se a recusa fala do robô."""
    recusas = recusa.Recusas(guardadas, NOITE + dt.timedelta(days=dia), **extra)
    r: dict = {"lidos": [], "pedidos": [], "parou": False}
    for item in recusas.na_ordem(fila):
        r["pedidos"].append(item)
        if item in recusados:
            if recusas.segue(item, f"HTTP 500 ao pedir {item}", do_robo=recusados[item]):
                continue
            r["parou"] = True
            break
        recusas.leu(item)
        r["lidos"].append(item)
    return {**r, "avisos": [a["item"] for a in recusas.avisos]}


def test_o_primeiro_da_fila_recusado_em_tres_rodadas_vai_para_a_lista_e_os_de_tras_sao_lidos():
    guardadas: dict = {}
    assert rodada(list("abc"), {"a": False}, guardadas) == {"lidos": [], "pedidos": ["a"], "parou": True, "avisos": []}
    assert recusa.lista(guardadas) == []
    assert rodada(list("abc"), {"a": False}, guardadas, 1) == {"lidos": ["b", "c"], "pedidos": ["b", "c", "a"], "parou": False, "avisos": ["a"]}
    assert recusa.lista(guardadas) == [{"item": "a", "vezes": 2, "motivo": "HTTP 500 ao pedir a", "em": "2026-12-26T00:40:00-03:00", "volta_em": "2026-12-26T18:40:00-03:00"}]
    assert rodada(list("ade"), {"a": False}, guardadas, 2) == {"lidos": ["d", "e"], "pedidos": ["d", "e", "a"], "parou": False, "avisos": ["a"]}


def test_a_espera_comeca_em_um_dia_dobra_ate_sete_e_nenhum_item_sai_para_sempre():
    guardadas: dict = {}
    noites = [dia for dia in range(40) if rodada(["a"], {"a": False}, guardadas, dia)["pedidos"]]
    assert noites == [0, 1, 2, 4, 8, 15, 22, 29, 36]


@pytest.mark.parametrize("noites_fora, volta_na", [(1, 1), (2, 2), (3, 4)])
def test_a_queda_curta_do_portal_nao_tira_item_bom(noites_fora, volta_na):
    """O portal cai por uma, duas ou três noites e recusa tudo. Com um item só na fila, que é o pior caso, ele é lido no máximo uma noite depois da volta do portal."""
    guardadas: dict = {}
    for dia in range(noites_fora):
        assert rodada(["a"], {"a": False}, guardadas, dia)["lidos"] == []
    lido = next(dia for dia in range(noites_fora, 10) if rodada(["a"], {}, guardadas, dia)["lidos"])
    assert lido == volta_na and guardadas == {}


def test_dois_itens_ruins_no_comeco_nao_seguram_a_fila():
    """Dois recusados seguidos param a rodada, mas a conta deles anda, e em poucas noites todos os bons são lidos."""
    guardadas: dict = {}
    ruins, lidos = {"a": False, "b": False}, []
    for dia in range(4):
        r = rodada([i for i in "abcdef" if i not in lidos], ruins, guardadas, dia)
        lidos += r["lidos"]
    assert lidos == ["c", "d", "e", "f"] and [i["item"] for i in recusa.lista(guardadas)] == ["a", "b"]


def test_a_recusa_que_fala_do_robo_para_sempre_mas_nao_segura_as_rodadas_seguintes():
    guardadas: dict = {}
    assert rodada(list("abc"), {"a": True}, guardadas)["parou"]
    r = rodada(list("abc"), {"a": True}, guardadas, 1)
    assert r["parou"] and r["lidos"] == ["b", "c"] and r["avisos"] == ["a"]


def test_a_recusa_na_etapa_de_antes_conta_como_a_do_item_anterior():
    guardadas = {"a": {"vezes": 1, "motivo": "HTTP 500", "em": NOITE.isoformat(), "volta_em": NOITE.isoformat()}}
    assert rodada(["a"], {"a": False}, dict(guardadas), 1)["parou"] is False
    assert rodada(["a"], {"a": False}, dict(guardadas), 1, recusou_o_anterior=True)["parou"] is True


def test_o_item_entregue_perde_a_conta():
    guardadas: dict = {}
    rodada(["a"], {"a": False}, guardadas)
    assert rodada(["a"], {}, guardadas, 1)["lidos"] == ["a"] and guardadas == {}


def test_o_arquivo_vai_na_imagem_da_captacao_na_do_leitor_da_noite_e_no_pacote_das_compras():
    """A captação não leva o pacote contato, e as duas imagens e o zip copiam arquivo por arquivo."""
    copias = [l for l in (RAIZ / "carga_mapa" / "Dockerfile").read_text(encoding="utf-8").splitlines() if l.startswith("COPY __init__.py")]
    assert len(copias) == 2 and all(" recusa.py " in l for l in copias)
    zip_ = (RAIZ / "scripts" / "aws" / "montar_pacote_lambda.sh").read_text(encoding="utf-8")
    assert '"rodada.py", "recusa.py", *leitores' in zip_
    assert "contato" not in {l.split()[1].split(".")[0] for l in (RAIZ / "carga_mapa" / "recusa.py").read_text(encoding="utf-8").splitlines() if l.startswith(("import ", "from "))}
