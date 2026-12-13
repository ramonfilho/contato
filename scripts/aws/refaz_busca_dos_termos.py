#!/usr/bin/env python3
"""Busca dos termos refeita pela publicação: chama a função da migração até a base inteira passar pelo catálogo novo.

O workflow .github/workflows/publica.yml chama este programa no trabalho busca_dos_termos, que só começa depois de o
trabalho da publicação terminar. Por isso a busca roda depois da migração, do pacote novo e da carga das respostas da
leitura grande (operação carregar_classificacao), e o contrato que o termo novo acha já encontra a resposta dele.

Entrada: o nome da função da migração (--funcao), o teto de chamadas desta rodada (--chamadas) e, na última rodada do
trabalho, --exige-fim.
O que acontece: cada chamada manda {"op": "refazer_busca_dos_termos"} para a função, sem argumento, e espera a
resposta antes de mandar a seguinte. Nunca há duas chamadas ao mesmo tempo, e a linha de comando da AWS não repete a
chamada sozinha (AWS_MAX_ATTEMPTS=1), porque o banco é pequeno e a busca usa uma conexão só. Com o catálogo igual ao
da última busca completa, a função responde na primeira chamada que nada mudou. Com o catálogo novo, a função refaz
a busca só nas publicações cujo objeto traz um termo que mudou (o caminho curto). Na primeira vez ela parte do
retrato inicial do pacote (contato/dados/retrato_inicial_do_catalogo.json), e só passa a base inteira quando não há
retrato confiável do catálogo buscado. Cada chamada passa as fatias que cabem no limite da função e guarda
no banco o ponto em que parou, e a chamada seguinte continua dali.
Saída: 0 quando a busca chegou ao fim ou quando nada mudou. 0 também quando o teto de chamadas acabou sem --exige-fim,
porque a rodada seguinte continua do ponto guardado. 1 quando a função não respondeu com ok, quando uma chamada não
andou nenhuma fatia e não chegou ao fim, ou quando o teto acabou com --exige-fim. Nesse último caso o ponto fica guardado, e a
publicação seguinte continua dali.

O tamanho: para os termos que mudaram em 13/12/2026 a varredura do caminho curto mediu 134 segundos de banco e
achou 8.311 publicações para refazer, o que cabe em uma ou duas chamadas. A base inteira é a reserva: em 12/12/2026 a busca feita à mão andou a umas 300 publicações
por segundo, cada chamada tem 240 segundos úteis, e as 2,22 milhões de publicações pedem cerca de 31 chamadas. O
workflow dá 45, em cinco rodadas de 9.

Uso: python3 scripts/aws/refaz_busca_dos_termos.py --funcao carga-mapa-migracao --chamadas 9 --exige-fim
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

TERMINOU, FALHOU = 0, 1
PEDIDO = {"op": "refazer_busca_dos_termos"}
ESPERA_DA_RESPOSTA = "330"  # segundos. O limite da função é 300, e a espera maior evita a chamada repetida.


def invoca(funcao: str) -> object:
    """Uma chamada à função da migração, com a credencial que o workflow já pôs no ambiente."""
    with tempfile.TemporaryDirectory() as pasta:
        resposta = Path(pasta) / "resposta.json"
        feito = subprocess.run(
            ["aws", "lambda", "invoke", "--function-name", funcao, "--cli-binary-format", "raw-in-base64-out",
             "--cli-read-timeout", ESPERA_DA_RESPOSTA, "--payload", json.dumps(PEDIDO), str(resposta)],
            check=False, capture_output=True, text=True, env={**os.environ, "AWS_MAX_ATTEMPTS": "1"})
        if feito.returncode != 0:
            return {"ok": False, "erro": (feito.stderr or feito.stdout)[-400:]}
        try:
            return json.loads(resposta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"ok": False, "erro": "a função não devolveu uma resposta em JSON"}


def roda(chama, chamadas: int, exige_fim: bool, escreve=print) -> int:
    """Repete a chamada, uma por vez, até a busca chegar ao fim ou o teto de chamadas acabar."""
    publicacoes = achados = 0
    for numero in range(1, chamadas + 1):
        resposta = chama()
        resultado = resposta.get("resultado") if isinstance(resposta, dict) else None
        if not (isinstance(resposta, dict) and resposta.get("ok") is True and isinstance(resultado, dict)):
            escreve(f"::error::a busca dos termos não terminou com ok na chamada {numero}: "
                    f"{json.dumps(resposta, ensure_ascii=False)[:400]}")
            return FALHOU
        if resultado.get("mudou") is False:
            escreve("o catálogo de termos é o mesmo da última busca completa, e nada foi refeito")
            return TERMINOU
        lidas, gravados, fim = int(resultado.get("publicacoes") or 0), int(resultado.get("marcas") or 0), resultado.get("fim")
        publicacoes, achados = publicacoes + lidas, achados + gravados
        escreve(f"chamada {numero}, caminho {resultado.get('caminho')}: {lidas} publicações refeitas, "
                f"{gravados} achados gravados, fim {fim}")
        if fim is True:
            escreve(f"a busca dos termos chegou ao fim: {publicacoes} publicações refeitas e {achados} achados gravados "
                    f"nesta rodada, em {numero} chamadas")
            return TERMINOU
        if not resultado.get("andou", lidas > 0):
            escreve("::error::a chamada não andou nenhuma fatia e a busca não chegou ao fim")
            return FALHOU
    if exige_fim:
        escreve(f"::error::a busca dos termos não chegou ao fim em {chamadas} chamadas desta rodada. O ponto em que "
                "ela parou está guardado no banco, e a publicação seguinte continua dali")
        return FALHOU
    escreve(f"::notice::a busca dos termos refez {publicacoes} publicações em {chamadas} chamadas e continua na rodada "
            "seguinte, do ponto guardado no banco")
    return TERMINOU


def main(argumentos: list[str] | None = None) -> int:
    leitor = argparse.ArgumentParser(description="Refaz a busca dos termos pela função da migração, uma chamada por vez.")
    leitor.add_argument("--funcao", required=True)
    leitor.add_argument("--chamadas", type=int, default=9)
    leitor.add_argument("--exige-fim", action="store_true")
    pedido = leitor.parse_args(argumentos)
    if pedido.chamadas < 1:
        leitor.error("--chamadas tem de ser 1 ou mais")
    return roda(lambda: invoca(pedido.funcao), pedido.chamadas, pedido.exige_fim)


if __name__ == "__main__":
    sys.exit(main())
