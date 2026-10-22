"""Segredos (engenharia, seção 3.11): o valor nunca entra no repositório, no TOML, no log nem no chat.

Cada instância declara em [segredos] do próprio TOML só o NOME da variável de ambiente de cada segredo
(instancias/venda.toml: anthropic = "CONTATO_VENDA_ANTHROPIC"). O valor vem, nesta ordem:
1- da variável de ambiente (no servidor, /etc/contato/<instancia>.env com chmod 600, carregado pelo
   EnvironmentFile= do systemd);
2- do Keychain do Mac, item <instancia>.<nome> do serviço `contato`, gravado uma vez com
   `security add-generic-password -s contato -a venda.anthropic -w` (o valor é pedido na tela, nunca
   fica no histórico do shell) e lido com `security find-generic-password -s contato -a venda.anthropic -w`.

Quem precisa de um segredo chama config.segredo(cfg, "anthropic"), que passa por aqui.

Linha de comando (nunca imprime o valor, só se existe e de onde vem):
    python -m contato.segredos conferir venda
"""
from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable

SERVICO_KEYCHAIN = "contato"
TEMPO_MAXIMO_S = 10


class SegredoAusente(LookupError):
    """Nem a variável de ambiente nem o Keychain têm o valor. A mensagem diz como gravar, sem o valor."""


def conta_keychain(instancia: str, nome: str) -> str:
    return f"{instancia}.{nome}"


def comando_gravar(instancia: str, nome: str) -> str:
    """O comando que ele roda uma vez no Terminal. O -w sem valor pede o segredo na tela."""
    return f"security add-generic-password -s {SERVICO_KEYCHAIN} -a {conta_keychain(instancia, nome)} -w"


def keychain(instancia: str, nome: str) -> str | None:
    """Lê o item <instancia>.<nome> do serviço contato. Sem o item, ou fora do Mac, devolve None."""
    comando = [
        "security",
        "find-generic-password",
        "-s",
        SERVICO_KEYCHAIN,
        "-a",
        conta_keychain(instancia, nome),
        "-w",
    ]
    try:
        saida = subprocess.run(comando, capture_output=True, text=True, check=False, timeout=TEMPO_MAXIMO_S)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if saida.returncode != 0:
        return None
    return saida.stdout.strip() or None


def origem(
    instancia: str,
    variavel: str,
    nome: str,
    *,
    leitor_keychain: Callable[[str, str], str | None] | None = None,
) -> tuple[str, str] | None:
    """(origem, valor) do segredo, com origem "ambiente" ou "keychain", ou None quando não existe."""
    valor = os.environ.get(variavel)
    if valor:
        return "ambiente", valor
    valor = (leitor_keychain or keychain)(instancia, nome)
    if valor:
        return "keychain", valor
    return None


def ler(
    instancia: str,
    variavel: str,
    nome: str,
    *,
    leitor_keychain: Callable[[str, str], str | None] | None = None,
) -> str:
    """O valor do segredo, ou SegredoAusente com a instrução de gravar (sem o valor em lugar nenhum)."""
    achado = origem(instancia, variavel, nome, leitor_keychain=leitor_keychain)
    if achado is None:
        raise SegredoAusente(
            f"segredo {nome!r} da instancia {instancia} nao encontrado: defina {variavel} "
            f"(/etc/contato/{instancia}.env no servidor) ou grave no Keychain do Mac com "
            f"{comando_gravar(instancia, nome)}"
        )
    return achado[1]


def conferir(instancia: str, declarados: dict[str, str]) -> dict[str, str | None]:
    """Para cada segredo declarado no TOML, de onde ele viria (ambiente, keychain) ou None se falta."""
    resultado: dict[str, str | None] = {}
    for nome, variavel in declarados.items():
        achado = origem(instancia, variavel, nome)
        resultado[nome] = None if achado is None else achado[0]
    return resultado


def main(argv: list[str] | None = None) -> int:
    from contato import config

    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 2 or args[0] != "conferir" or args[1] not in config.INSTANCIAS:
        print("uso: python -m contato.segredos conferir <venda|partido>", file=sys.stderr)
        return 2
    cfg = config.carregar(args[1])
    faltam = 0
    for nome, de_onde in conferir(cfg.instancia, cfg.dados["segredos"]).items():
        if de_onde is None:
            faltam += 1
            print(f"{nome}: AUSENTE (grave com: {comando_gravar(cfg.instancia, nome)})")
        else:
            print(f"{nome}: {de_onde}")
    print(f"{cfg.instancia}: {len(cfg.dados['segredos']) - faltam} presentes, {faltam} ausentes")
    return 0 if faltam == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
