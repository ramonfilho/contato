"""Monta o arquivo da carga da leitura grande: as 7.609 respostas dos agentes de 12/12/2026, já fechadas (13/12/2026).

Entrada: duas pastas, as duas só lidas.
1- a pasta lotes_agente/ do ramo medicao-agente-termos-2026-12-12 (PR 95), com respostas_agente_lote_NN.jsonl: 7.609
   respostas do agente Haiku, uma por contrato, produto e termo, 1.362 delas em dúvida.
2- a pasta duvidas_2026-12-12/ da pasta de trabalho do Escritório, com respostas_duvida_NN.jsonl: as 932 dúvidas relidas
   por agente Opus com o texto inteiro do contrato (decisão 973 do registro do Escritório), 72 delas ainda em dúvida.
O que acontece, para cada resposta do agente Haiku:
1- se o par foi relido, vale a releitura (categoria, motivo e dúvida), com a origem releitura_das_duvidas.
2- se o par ficou em dúvida só porque o curso junta a IA a outra tarefa (produto treino_ia, categoria curso, motivo
   "IA junto de outro tema, tema principal em aberto"), a dúvida sai pela frase do Ramon de 13/12/2026 às 09:59:19:
   "Conta. Dependendo do teor, curso de IA completo, dependendo, sistema." (decisão 982). A linha fica em curso, sem
   dúvida, com a origem passada_grande_com_a_decisao_982. Nenhuma dessas linhas foi relida.
3- o resto fica como o agente respondeu, com a origem passada_grande. Dúvida fora dos dois casos acima continua dúvida.
A categoria (seis valores) vira a classificação da tabela (quatro valores) pela régua de
contato/criterio_da_classificacao.py.
Saída: contato/dados/classificacao_da_passada_grande_2026-12-12.jsonl, uma linha por par, em ordem de contrato, produto
e termo, e a contagem na tela. O programa não lê nem escreve banco nenhum.

    python3 analises/classificacao_passada_grande_2026-12-13/monta_carga.py <pasta lotes_agente> <pasta duvidas>
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from contato import classificacao_do_contrato as tabela  # noqa: E402
from contato import criterio_da_classificacao as criterio  # noqa: E402

MOTIVO_DA_DUVIDA_DA_TAREFA_COM_IA = "IA junto de outro tema, tema principal em aberto"
MOTIVO_DA_DECISAO_982 = "curso sobre tarefa feita com IA conta (decisão 982, 13/12/2026)"


def le(pasta: Path, padrao: str) -> dict[str, dict]:
    lidas: dict[str, dict] = {}
    for arquivo in sorted(pasta.glob(padrao)):
        for texto in arquivo.read_text(encoding="utf-8").splitlines():
            if texto.strip():
                resposta = json.loads(texto)
                if resposta["id"] in lidas:
                    raise SystemExit(f"{arquivo.name}: o id {resposta['id']} aparece duas vezes")
                lidas[resposta["id"]] = resposta
    return lidas


def monta(respostas: dict[str, dict], releitura: dict[str, dict]) -> list[dict]:
    sobra = set(releitura) - set(respostas)
    if sobra:
        raise SystemExit(f"{len(sobra)} pares da releitura não estão nas respostas da leitura grande")
    linhas = []
    for identificador, resposta in respostas.items():
        produto, termo, chave = identificador.split("|", 2)
        categoria, motivo, duvida = resposta["categoria"], resposta.get("motivo"), bool(resposta.get("duvida"))
        quem, origem = resposta.get("modelo") or "agente-haiku", tabela.ORIGEM_DA_PASSADA_GRANDE
        if identificador in releitura:
            relida = releitura[identificador]
            categoria, motivo, duvida = relida["categoria"], relida.get("motivo"), bool(relida.get("duvida"))
            quem, origem = "agente-opus", tabela.ORIGEM_DA_RELEITURA
        elif (duvida and produto == criterio.PRODUTO_QUE_E_CURSO and categoria == "curso"
              and (motivo or "").startswith(MOTIVO_DA_DUVIDA_DA_TAREFA_COM_IA)):
            motivo, duvida, origem = MOTIVO_DA_DECISAO_982, False, tabela.ORIGEM_DA_DECISAO_982
        linhas.append({"chave_origem": chave, "produto": produto, "termo": termo, "categoria": categoria,
                       "classificacao": criterio.classificacao_da_categoria(produto, categoria),
                       "em_duvida": int(duvida), "motivo": (motivo or "")[:tabela.MOTIVO_MAXIMO] or None,
                       "classificada_por": quem, "origem": origem})
    return sorted(linhas, key=lambda linha: (linha["chave_origem"], linha["produto"], linha["termo"]))


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    respostas = le(Path(sys.argv[1]), "respostas_agente_lote_*.jsonl")
    releitura = le(Path(sys.argv[2]), "respostas_duvida_*.jsonl")
    linhas = monta(respostas, releitura)
    destino = tabela.ARQUIVO_DA_PASSADA_GRANDE
    destino.write_text("".join(json.dumps(linha, ensure_ascii=False, separators=(",", ":")) + "\n" for linha in linhas),
                       encoding="utf-8")
    conta = collections.Counter
    print(json.dumps({
        "linhas": len(linhas), "contratos": len({linha["chave_origem"] for linha in linhas}),
        "em_duvida": sum(linha["em_duvida"] for linha in linhas),
        "por_classificacao": dict(sorted(conta(linha["classificacao"] for linha in linhas).items())),
        "por_origem": dict(sorted(conta(linha["origem"] for linha in linhas).items())),
        "em_duvida_por_classificacao": dict(sorted(conta(linha["classificacao"] for linha in linhas
                                                         if linha["em_duvida"]).items())),
        "arquivo": str(destino.relative_to(RAIZ))}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
