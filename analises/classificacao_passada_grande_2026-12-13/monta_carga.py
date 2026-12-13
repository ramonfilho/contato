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

A leva grande de 13/12/2026 (--leva): os pares que a fila da leitura ainda devolvia sem resposta, lidos por agentes na
assinatura com o mesmo roteiro e o critério 2026-12-13.
Entrada: a pasta saida/ da leva, fora do repositório, com um lote_NN.jsonl por lote (uma linha por par, com id,
modelo, categoria, motivo e, quando em dúvida, "duvida": true). Com --entrada, também a pasta entrada/ dos mesmos
lotes, só para a conferência. As duas pastas são só lidas.
O que acontece:
1- cada resposta passa pelas regras 2 e 3 acima, sem releitura: a dúvida do curso sobre tarefa feita com IA sai pela
   decisão 982 e o resto fica como o agente respondeu, com a origem passada_grande, a mesma das 7.609.
2- com --entrada, o id que está na resposta e não está na entrada derruba o montador. O par da entrada que ficou sem
   resposta também derruba, a não ser com --parcial, que monta o arquivo só com o que foi respondido e conta a falta.
3- o par que já está no arquivo da leitura grande sai da leva e é contado, porque a carga nunca regrava linha.
4- o arquivo é gravado ao lado do destino, conferido pela mesma regra da carga
   (contato.classificacao_do_contrato.linhas_da_passada_grande) e só então troca de nome.
Saída: contato/dados/classificacao_da_leva_grande_2026-12-13.jsonl, no mesmo formato do arquivo da leitura grande, e a
contagem na tela. Ele não entra no repositório por este programa: quem monta faz o commit.

    python3 analises/classificacao_passada_grande_2026-12-13/monta_carga.py --leva <pasta saida> --entrada <pasta entrada>
"""
from __future__ import annotations

import argparse
import collections
import json
import os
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


def _texto(linhas: list[dict]) -> str:
    return "".join(json.dumps(linha, ensure_ascii=False, separators=(",", ":")) + "\n" for linha in linhas)


def _contagem(linhas: list[dict]) -> dict:
    conta = collections.Counter
    return {
        "linhas": len(linhas), "contratos": len({linha["chave_origem"] for linha in linhas}),
        "em_duvida": sum(linha["em_duvida"] for linha in linhas),
        "por_classificacao": dict(sorted(conta(linha["classificacao"] for linha in linhas).items())),
        "por_origem": dict(sorted(conta(linha["origem"] for linha in linhas).items())),
        "em_duvida_por_classificacao": dict(sorted(conta(linha["classificacao"] for linha in linhas
                                                         if linha["em_duvida"]).items()))}


def monta_leva(respostas: dict[str, dict], entrada: dict[str, dict] | None, ja_respondidas: set[tuple[str, str, str]],
               *, parcial: bool = False) -> tuple[list[dict], dict]:
    """As linhas da leva, sem o par que a leitura grande já respondeu, e a conta do que ficou de fora."""
    sem_resposta = 0
    if entrada is not None:
        sobra = sorted(set(respostas) - set(entrada))
        if sobra:
            raise SystemExit(f"{len(sobra)} respostas têm id que não está na entrada, a primeira é {sobra[0]}")
        sem_resposta = len(set(entrada) - set(respostas))
        if sem_resposta and not parcial:
            raise SystemExit(f"{sem_resposta} pares da entrada ficaram sem resposta. Com --parcial o arquivo sai só "
                             "com o que foi respondido")
    for identificador, resposta in respostas.items():
        if identificador.count("|") < 2 or resposta.get("categoria") not in criterio.CATEGORIAS:
            raise SystemExit(f"resposta fora do formato (id com produto|termo|chave e categoria entre "
                             f"{list(criterio.CATEGORIAS)}): {identificador}")
    linhas = monta(respostas, {})
    novas = [linha for linha in linhas
             if (linha["chave_origem"], linha["produto"], linha["termo"]) not in ja_respondidas]
    return novas, {"sem_resposta_na_entrada": sem_resposta, "ja_na_leitura_grande": len(linhas) - len(novas)}


def grava_leva(linhas: list[dict], destino: Path) -> None:
    """Grava ao lado do destino, confere pela regra da carga e só então troca de nome. Fora da regra, nada fica."""
    provisorio = destino.with_name(destino.name + ".montando")
    provisorio.write_text(_texto(linhas), encoding="utf-8")
    try:
        tabela.linhas_da_passada_grande(provisorio)
    except Exception as erro:
        provisorio.unlink()
        raise SystemExit(f"a carga recusaria o arquivo da leva: {erro}") from erro
    os.replace(provisorio, destino)


def main(argumentos: list[str] | None = None, *, destino_da_leva: Path = tabela.ARQUIVO_DA_LEVA_GRANDE) -> None:
    leitor = argparse.ArgumentParser(description="Monta o arquivo da carga das respostas dos agentes.")
    leitor.add_argument("pastas", nargs="*", help="leitura grande: <pasta lotes_agente> <pasta duvidas>")
    leitor.add_argument("--leva", type=Path, help="a pasta saida/ da leva grande de 13/12/2026")
    leitor.add_argument("--entrada", type=Path, help="a pasta entrada/ da leva, para conferir os ids")
    leitor.add_argument("--parcial", action="store_true", help="aceita par da entrada sem resposta")
    pedido = leitor.parse_args(argumentos)
    if pedido.leva is not None:
        if pedido.pastas:
            raise SystemExit("com --leva não vão as pastas da leitura grande")
        respostas = le(pedido.leva, "lote_*.jsonl")
        entrada = le(pedido.entrada, "lote_*.jsonl") if pedido.entrada is not None else None
        ja_respondidas = {(linha["chave_origem"], linha["produto"], linha["termo"])
                          for linha in tabela.linhas_da_passada_grande()}
        linhas, fora = monta_leva(respostas, entrada, ja_respondidas, parcial=pedido.parcial)
        grava_leva(linhas, destino_da_leva)
        print(json.dumps({**_contagem(linhas), **fora, "arquivo": destino_da_leva.name}, ensure_ascii=False, indent=1))
        return
    if len(pedido.pastas) != 2 or pedido.entrada is not None or pedido.parcial:
        raise SystemExit(__doc__)
    respostas = le(Path(pedido.pastas[0]), "respostas_agente_lote_*.jsonl")
    releitura = le(Path(pedido.pastas[1]), "respostas_duvida_*.jsonl")
    linhas = monta(respostas, releitura)
    destino = tabela.ARQUIVO_DA_PASSADA_GRANDE
    destino.write_text(_texto(linhas), encoding="utf-8")
    print(json.dumps({**_contagem(linhas), "arquivo": str(destino.relative_to(RAIZ))}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
