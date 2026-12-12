"""O teto em dólares do classifica.py (regra de 12/12/2026): a conta acumulada para o laço ao atingir o teto.

O script mora em analises/medicao_modelo_termos_2026-12-11/, uma pasta com hífen, e por isso entra por caminho. A chamada
ao modelo é trocada por uma função que devolve um custo simulado, sem rede e sem gasto."""
import argparse
import importlib.util
import json
from pathlib import Path

import pytest

CAMINHO = Path(__file__).resolve().parent.parent / "analises" / "medicao_modelo_termos_2026-12-11" / "classifica.py"


@pytest.fixture(scope="module")
def classifica():
    spec = importlib.util.spec_from_file_location("classifica_termos", CAMINHO)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def exemplos_e_produtos(pasta: Path, quantos: int) -> tuple[Path, Path]:
    exemplos = [{"produto": "ouvidoria", "termo": "ouvidoria digital", "posicao": i, "rotulo": "1",
                 "orgao": f"Prefeitura {i}", "objeto": f"Contrato {i}"} for i in range(quantos)]
    caminho_exemplos = pasta / "exemplos.json"
    caminho_exemplos.write_text(json.dumps(exemplos), encoding="utf-8")
    caminho_produtos = pasta / "produtos.toml"
    caminho_produtos.write_text('[produtos.ouvidoria]\nnome = "Ouvidoria digital"\n', encoding="utf-8")
    return caminho_exemplos, caminho_produtos


def argumentos(exemplos: Path, produtos: Path, respostas: Path, **extras) -> argparse.Namespace:
    base = {"exemplos": str(exemplos), "produtos": str(produtos), "respostas": str(respostas),
            "modelo": "modelo-de-teste", "perfil": "agentes", "regiao": "us-east-1", "segundos": 60, "paralelo": 1,
            "teto_dolar": 2.0, "preco_entrada": 1.0, "preco_saida": 5.0}
    base.update(extras)
    return argparse.Namespace(**base)


def test_teto_e_dois_dolares_e_os_precos_sao_constantes_nomeadas(classifica):
    assert classifica.TETO_EM_DOLARES == 2.0
    assert classifica.PRECO_ENTRADA_POR_MILHAO == 1.0
    assert classifica.PRECO_SAIDA_POR_MILHAO == 5.0
    assert classifica.custo_chamada(1_000_000, 0) == 1.0
    assert classifica.custo_chamada(0, 200_000) == pytest.approx(1.0)


def test_acumulado_levanta_ao_atingir_o_teto(classifica):
    conta = classifica.Acumulado(0.0, 2.0)
    conta.soma(1_000_000, 0)
    assert conta.gasto == 1.0
    with pytest.raises(classifica.TetoAtingido):
        conta.soma(1_000_000, 0)
    with pytest.raises(classifica.TetoAtingido):
        conta.confere()


def test_roda_para_o_laco_no_teto_e_diz_quantos_faltaram(classifica, tmp_path, monkeypatch, capsys):
    """Custo simulado de 1 dólar por chamada: a segunda chega aos 2 dólares, o laço para e 3 dos 5 contratos faltam."""
    chamadas = []

    def chama_simulada(modelo, perfil, regiao, texto):
        chamadas.append(texto)
        return "licenca", "simulado", 1_000_000, 0

    monkeypatch.setattr(classifica, "chama", chama_simulada)
    exemplos, produtos = exemplos_e_produtos(tmp_path, 5)
    respostas = tmp_path / "respostas.jsonl"
    with pytest.raises(classifica.TetoAtingido, match="Faltaram 3 contratos"):
        classifica.roda(argumentos(exemplos, produtos, respostas))
    assert len(chamadas) == 2
    gravadas = respostas.read_text(encoding="utf-8").strip().splitlines()
    assert len(gravadas) == 2
    saida = capsys.readouterr().out
    assert "TETO: gasto acumulado US$ 2.0000 atingiu o teto de US$ 2.00" in saida
    assert "faltaram 3 contratos de 5" in saida


def test_teto_da_linha_de_comando_nunca_passa_da_constante(classifica, tmp_path, monkeypatch):
    """--teto-dolar 50 não vale: a constante do código segura o laço nos 2 dólares."""
    monkeypatch.setattr(classifica, "chama", lambda *a: ("licenca", "simulado", 1_000_000, 0))
    exemplos, produtos = exemplos_e_produtos(tmp_path, 4)
    with pytest.raises(classifica.TetoAtingido, match="teto de US\\$ 2.00"):
        classifica.roda(argumentos(exemplos, produtos, tmp_path / "r.jsonl", teto_dolar=50.0))


def test_gasto_ja_gravado_conta_no_acumulado(classifica, tmp_path, monkeypatch):
    """Rodada anterior que já gastou 2 dólares: nenhuma chamada nova sai."""
    chamadas = []
    monkeypatch.setattr(classifica, "chama", lambda *a: chamadas.append(a) or ("licenca", "x", 1, 1))
    exemplos, produtos = exemplos_e_produtos(tmp_path, 3)
    respostas = tmp_path / "r.jsonl"
    respostas.write_text(json.dumps({"id": "ouvidoria|ouvidoria digital|0", "modelo": "m", "categoria": "licenca",
                                     "motivo": "", "entrada": 2_000_000, "saida": 0}) + "\n", encoding="utf-8")
    with pytest.raises(classifica.TetoAtingido, match="Faltaram 2 contratos"):
        classifica.roda(argumentos(exemplos, produtos, respostas))
    assert chamadas == []


def test_abaixo_do_teto_termina_sem_erro(classifica, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(classifica, "chama", lambda *a: ("licenca", "simulado", 1_000, 100))
    exemplos, produtos = exemplos_e_produtos(tmp_path, 3)
    classifica.roda(argumentos(exemplos, produtos, tmp_path / "r.jsonl"))
    assert "TETO" not in capsys.readouterr().out
