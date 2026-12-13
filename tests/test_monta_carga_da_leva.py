"""O montador do arquivo da leva grande de 13/12/2026 (analises/classificacao_passada_grande_2026-12-13/monta_carga.py,
opção --leva). As pastas de lotes são de teste, e o destino é um arquivo de teste: o teste não grava em contato/dados."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from contato import classificacao_do_contrato as classificacao

PROGRAMA = (Path(__file__).resolve().parents[1] / "analises" / "classificacao_passada_grande_2026-12-13"
            / "monta_carga.py")
CHAVE = "11111111000111-2-000321/2026"
DUVIDA_DA_TAREFA_COM_IA = "IA junto de outro tema, tema principal em aberto"


@pytest.fixture(scope="module")
def montador():
    receita = importlib.util.spec_from_file_location("monta_carga", PROGRAMA)
    modulo = importlib.util.module_from_spec(receita)
    receita.loader.exec_module(modulo)
    return modulo


def _resposta(identificador: str, categoria: str, **mais) -> dict:
    return {"id": identificador, "modelo": "agente-haiku", "categoria": categoria, "motivo": "motivo curto",
            "entrada": 0, "saida": 0, **mais}


def _lote(pasta: Path, nome: str, *linhas: dict) -> None:
    pasta.mkdir(exist_ok=True)
    (pasta / nome).write_text("".join(json.dumps(linha, ensure_ascii=False) + "\n" for linha in linhas),
                              encoding="utf-8")


@pytest.fixture
def pastas(tmp_path):
    ids = [f"automacao|automação de processos|{CHAVE}", f"treino_ia|inteligência artificial|{CHAVE}",
           "ouvidoria|e-SIC|22222222000122-1-000018/2026", "treino_ia|inteligência artificial|33333333000133-2-000002/2026"]
    entrada, saida = tmp_path / "entrada", tmp_path / "saida"
    _lote(entrada, "lote_01.jsonl", *({"id": i, "fonte": "pncp", "etapa": "contrato"} for i in ids[:2]))
    _lote(entrada, "lote_02.jsonl", *({"id": i, "fonte": "pncp", "etapa": "contrato"} for i in ids[2:]))
    _lote(saida, "lote_01.jsonl", _resposta(ids[0], "licenca"), _resposta(ids[1], "curso", duvida=True,
                                                                         motivo=DUVIDA_DA_TAREFA_COM_IA))
    _lote(saida, "lote_02.jsonl", _resposta(ids[2], "modulo", duvida=True, modelo="agente-sonnet", motivo="x" * 900),
          _resposta(ids[3], "outro"))
    return entrada, saida, ids


def test_a_leva_sai_no_formato_da_carga_com_a_origem_da_leitura_grande(montador, pastas, tmp_path, capsys):
    entrada, saida, _ = pastas
    destino = tmp_path / "leva.jsonl"
    montador.main(["--leva", str(saida), "--entrada", str(entrada)], destino_da_leva=destino)
    gravadas = [json.loads(texto) for texto in destino.read_text(encoding="utf-8").splitlines()]
    assert [(g["chave_origem"], g["produto"], g["termo"], g["categoria"], g["classificacao"], g["em_duvida"],
             g["classificada_por"], g["origem"]) for g in gravadas] == [
        (CHAVE, "automacao", "automação de processos", "licenca", "produto_nosso", 0, "agente-haiku", "passada_grande"),
        (CHAVE, "treino_ia", "inteligência artificial", "curso", "produto_nosso", 0, "agente-haiku",
         "passada_grande_com_a_decisao_982"),
        ("22222222000122-1-000018/2026", "ouvidoria", "e-SIC", "modulo", "modulo", 1, "agente-sonnet",
         "passada_grande"),
        ("33333333000133-2-000002/2026", "treino_ia", "inteligência artificial", "outro", "fora", 0, "agente-haiku",
         "passada_grande")]
    assert len(gravadas[2]["motivo"]) == classificacao.MOTIVO_MAXIMO
    assert set(gravadas[0]) == {"chave_origem", "produto", "termo", "categoria", "classificacao", "em_duvida",
                                "motivo", "classificada_por", "origem"}
    assert len(classificacao.linhas_da_passada_grande(destino)) == 4
    contagem = json.loads(capsys.readouterr().out)
    assert (contagem["linhas"], contagem["contratos"], contagem["em_duvida"], contagem["sem_resposta_na_entrada"],
            contagem["ja_na_leitura_grande"], contagem["arquivo"]) == (4, 3, 1, 0, 0, "leva.jsonl")
    assert not list(tmp_path.glob("*.montando"))


def test_o_par_sem_resposta_derruba_o_montador_e_com_parcial_e_contado(montador, pastas, tmp_path, capsys):
    entrada, saida, _ = pastas
    (saida / "lote_02.jsonl").unlink()
    destino = tmp_path / "leva.jsonl"
    with pytest.raises(SystemExit, match="2 pares da entrada ficaram sem resposta"):
        montador.main(["--leva", str(saida), "--entrada", str(entrada)], destino_da_leva=destino)
    assert not destino.exists()
    montador.main(["--leva", str(saida), "--entrada", str(entrada), "--parcial"], destino_da_leva=destino)
    contagem = json.loads(capsys.readouterr().out)
    assert (contagem["linhas"], contagem["sem_resposta_na_entrada"]) == (2, 2)


def test_o_par_que_a_leitura_grande_ja_respondeu_sai_da_leva(montador, pastas):
    _, saida, _ = pastas
    respostas = montador.le(saida, "lote_*.jsonl")
    linhas, fora = montador.monta_leva(respostas, None, {(CHAVE, "automacao", "automação de processos")})
    assert [(linha["produto"], linha["chave_origem"]) for linha in linhas] == [
        ("treino_ia", CHAVE), ("ouvidoria", "22222222000122-1-000018/2026"),
        ("treino_ia", "33333333000133-2-000002/2026")]
    assert fora == {"sem_resposta_na_entrada": 0, "ja_na_leitura_grande": 1}


@pytest.mark.parametrize("ruim, mensagem", [
    (_resposta(f"automacao|automação de tarefas|{CHAVE}", "licenca"), "id que não está na entrada"),
    (_resposta(f"automacao|automação de processos|{CHAVE}", "talvez"), "resposta fora do formato"),
    (_resposta(f"automacao|automação de processos|{CHAVE}", "licenca", modelo="Agente Haiku"),
     "a carga recusaria o arquivo da leva"),
])
def test_a_resposta_fora_da_regra_derruba_o_montador_sem_deixar_arquivo(montador, pastas, tmp_path, ruim, mensagem):
    entrada, saida, _ = pastas
    _lote(saida, "lote_01.jsonl", ruim)
    destino = tmp_path / "leva.jsonl"
    with pytest.raises(SystemExit, match=mensagem):
        montador.main(["--leva", str(saida), "--entrada", str(entrada), "--parcial"], destino_da_leva=destino)
    assert list(tmp_path.glob("leva.jsonl*")) == []


def test_o_id_repetido_em_dois_lotes_derruba_o_montador(montador, pastas, tmp_path):
    _, saida, ids = pastas
    _lote(saida, "lote_03.jsonl", _resposta(ids[0], "outro"))
    with pytest.raises(SystemExit, match="aparece duas vezes"):
        montador.main(["--leva", str(saida)], destino_da_leva=tmp_path / "leva.jsonl")


def test_o_destino_da_leva_e_o_arquivo_que_a_carga_le(montador):
    assert montador.main.__kwdefaults__["destino_da_leva"] == classificacao.ARQUIVO_DA_LEVA_GRANDE
