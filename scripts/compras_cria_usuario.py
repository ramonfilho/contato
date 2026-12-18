#!/usr/bin/env python3
"""Cria (ou redefine a senha de) um usuário da tela de login do piloto de compras, na nuvem, sem a senha passar por arquivo
versionado, agente ou chat.

Uso: python3 scripts/compras_cria_usuario.py --perfil PERFIL_AWS [--redefinir] [--prefeitura contagem]

Entrada: e-mail, nome, papel e secretaria por input, e a senha duas vezes por getpass (não aparece na tela).
Processamento: grava o evento num arquivo temporário de permissão 600, chama a função carga-mapa-compras-migracao
(operação usuario.criar) por `aws lambda invoke` e apaga o arquivo no finally. O evento nunca é impresso.
Saída: ok e o papel, ou a mensagem de erro da função (que não traz senha).
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import subprocess
import sys
import tempfile

FUNCAO = "carga-mapa-compras-migracao"
REGIAO = "us-east-1"


def montar_evento(prefeitura: str, email: str, nome: str, papel: str, secretaria: str | None, senha: str, redefinir: bool) -> dict:
    evento = {"op": "usuario.criar", "prefeitura": prefeitura, "email": email, "nome": nome, "papel": papel, "senha": senha}
    if secretaria:
        evento["secretaria"] = secretaria
    if redefinir:
        evento["redefinir"] = True
    return evento


def chamar(evento: dict, perfil: str, funcao: str = FUNCAO) -> dict:
    """Invoca a função com o evento num arquivo 600 e devolve só a resposta. Apaga os dois arquivos no finally."""
    pasta = tempfile.mkdtemp(prefix="compras_usuario_")
    entrada, saida = os.path.join(pasta, "evento.json"), os.path.join(pasta, "resposta.json")
    try:
        fd = os.open(entrada, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(evento, f)
        execucao = subprocess.run(
            ["aws", "lambda", "invoke", "--profile", perfil, "--region", REGIAO, "--function-name", funcao,
             "--cli-binary-format", "raw-in-base64-out", "--payload", f"fileb://{entrada}", saida,
             "--query", "{status: StatusCode, erro_da_funcao: FunctionError}", "--output", "json"],
            capture_output=True, text=True, check=False)
        if execucao.returncode != 0:
            raise SystemExit(f"a chamada falhou: {execucao.stderr.strip()[:300]}")
        with open(saida, encoding="utf-8") as f:
            return json.load(f)
    finally:
        for caminho in (entrada, saida):
            if os.path.exists(caminho):
                os.remove(caminho)
        os.rmdir(pasta)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--perfil", required=True, help="perfil AWS (obrigatório)")
    ap.add_argument("--prefeitura", default="contagem")
    ap.add_argument("--redefinir", action="store_true", help="troca a senha de um e-mail que já existe")
    a = ap.parse_args()
    email = input("e-mail: ").strip()
    nome = input("nome: ").strip()
    papel = input("papel (central ou secretaria): ").strip()
    secretaria = input("slug da secretaria (vazio para central): ").strip() or None
    senha = getpass.getpass("senha: ")
    if getpass.getpass("senha de novo: ") != senha:
        print("as duas senhas diferem", file=sys.stderr)
        return 1
    resposta = chamar(montar_evento(a.prefeitura, email, nome, papel, secretaria, senha, a.redefinir), a.perfil)
    if resposta.get("ok") is True:
        print(f"ok, papel {resposta['resultado']['papel']}, redefinido: {resposta['resultado']['redefinido']}")
        return 0
    print(f"recusado: {resposta.get('erro') or resposta.get('errorMessage', 'sem detalhe')}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
