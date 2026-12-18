#!/usr/bin/env python3
"""Cria (ou redefine a senha de) um usuário da tela de login do piloto de compras, na nuvem, sem a senha passar por arquivo
versionado, agente ou chat.

Uso: python3 scripts/compras_cria_usuario.py --perfil PERFIL_AWS [--redefinir] [--custo] [--prefeitura contagem]

Regras do cadastro (o comando avisa antes de perguntar e repete só o campo recusado):
  e-mail      letras minúsculas, sem espaço, no formato nome@dominio.com (de 5 a 200 caracteres). Maiúscula vira minúscula.
  nome        de 1 a 120 caracteres.
  papel       central (vê todas as secretarias da prefeitura) ou secretaria (vê só a dela).
  secretaria  só para o papel secretaria, e é o slug do cadastro (minúsculas, números e hífen, de 2 a 60 caracteres).
              O papel central não leva secretaria.
  senha       mínimo de 10 caracteres, digitada duas vezes, e não aparece enquanto você digita.
  --custo     liga a página e o relatório de custo de IA (só a Bring Data). Vale só para o papel central.
  --redefinir obrigatório quando o e-mail já existe: troca nome, papel, secretaria, permissão do custo e senha. Sem --custo, a
              permissão do custo é desligada.
Entrada: e-mail, nome, papel e secretaria por input, e a senha duas vezes por getpass.
Processamento: grava o evento num arquivo temporário de permissão 600, chama a função carga-mapa-compras-migracao
(operação usuario.criar) por `aws lambda invoke` e apaga o arquivo no finally. O evento nunca é impresso.
Saída: ok e o papel, ou a mensagem de erro da função (que não traz senha).
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import subprocess
import sys
import tempfile

FUNCAO = "carga-mapa-compras-migracao"
REGIAO = "us-east-1"


def montar_evento(prefeitura: str, email: str, nome: str, papel: str, secretaria: str | None, senha: str, redefinir: bool,
                  ve_custo: bool = False) -> dict:
    evento = {"op": "usuario.criar", "prefeitura": prefeitura, "email": email, "nome": nome, "papel": papel, "senha": senha}
    if secretaria:
        evento["secretaria"] = secretaria
    if redefinir:
        evento["redefinir"] = True
    if ve_custo:
        evento["ve_custo"] = True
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


SENHA_MINIMA = 10
PADRAO_EMAIL = re.compile(r"^[a-z0-9._+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+$")
PADRAO_SLUG = re.compile(r"^[a-z][a-z0-9-]{1,59}$")
PAPEIS = ("central", "secretaria")
AVISO_DA_SENHA = f"senha, mínimo de {SENHA_MINIMA} caracteres, não aparece enquanto você digita"
TENTATIVAS = 5


def erro_do_email(email: str) -> str | None:
    email = email.strip().lower()
    return None if 5 <= len(email) <= 200 and PADRAO_EMAIL.match(email) else "e-mail fora do formato nome@dominio.com (sem espaço)"


def erro_do_nome(nome: str) -> str | None:
    return None if 1 <= len(nome.strip()) <= 120 else "nome precisa ter de 1 a 120 caracteres"


def erro_do_papel(papel: str) -> str | None:
    return None if papel in PAPEIS else "papel tem de ser central ou secretaria"


def erro_da_secretaria(secretaria: str, papel: str) -> str | None:
    if papel == "central":
        return None if not secretaria else "usuario central nao leva secretaria (deixe vazio)"
    return None if PADRAO_SLUG.match(secretaria) else "usuario de secretaria leva o slug dela (minusculas, numeros e hifen, de 2 a 60 caracteres)"


def erro_da_senha(senha: str) -> str | None:
    return None if len(senha) >= SENHA_MINIMA else f"a senha precisa ter pelo menos {SENHA_MINIMA} caracteres"


def pedir_texto(rotulo: str, valida, ler=None, escrever=print) -> str:
    """Pergunta um campo até a regra passar. Só o campo recusado é perguntado de novo."""
    for _ in range(TENTATIVAS):
        valor = (ler or input)(rotulo).strip()
        erro = valida(valor)
        if erro is None:
            return valor
        escrever(f"recusado: {erro}", file=sys.stderr)
    raise SystemExit("muitas tentativas, tente de novo")


def pedir_senha(ler=None, escrever=print) -> str:
    """Pede a senha duas vezes. Se for recusada (curta ou diferente), pede só a senha de novo."""
    for _ in range(TENTATIVAS):
        ler = ler or getpass.getpass
        senha = ler("senha: ")
        erro = erro_da_senha(senha)
        if erro is None and ler("senha de novo: ") != senha:
            erro = "as duas senhas diferem"
        if erro is None:
            return senha
        escrever(f"recusado: {erro}. Digite só a senha de novo.", file=sys.stderr)
    raise SystemExit("muitas tentativas, tente de novo")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--perfil", required=True, help="perfil AWS (obrigatório)")
    ap.add_argument("--prefeitura", default="contagem")
    ap.add_argument("--redefinir", action="store_true", help="troca a senha de um e-mail que já existe (obrigatório nesse caso)")
    ap.add_argument("--custo", action="store_true", help="dá a este usuário (papel central) a página de custo de IA, só da Bring Data")
    a = ap.parse_args(argv)
    print(f"Regras: e-mail em minúsculas, papel central ou secretaria, slug da secretaria só para o papel secretaria, {AVISO_DA_SENHA}.")
    email = pedir_texto("e-mail: ", erro_do_email).lower()
    nome = pedir_texto("nome: ", erro_do_nome)
    papel = pedir_texto("papel (central ou secretaria): ", erro_do_papel)
    if a.custo and papel != "central":
        raise SystemExit("--custo vale só para o papel central")
    secretaria = pedir_texto("slug da secretaria (vazio para central): ", lambda v: erro_da_secretaria(v, papel)) or None
    print(AVISO_DA_SENHA.capitalize() + ".")
    senha = pedir_senha()
    resposta = chamar(montar_evento(a.prefeitura, email, nome, papel, secretaria, senha, a.redefinir, a.custo), a.perfil)
    for _ in range(TENTATIVAS):
        if resposta.get("ok") is True:
            r = resposta["resultado"]
            print(f"ok, papel {r['papel']}, redefinido: {r['redefinido']}, custo de IA: {'sim' if r.get('ve_custo') else 'não'}")
            return 0
        motivo = str(resposta.get("erro") or resposta.get("errorMessage", "sem detalhe"))
        if "senha" not in motivo.lower():
            break
        print(f"recusado: {motivo}. Digite só a senha de novo.", file=sys.stderr)
        senha = pedir_senha()
        resposta = chamar(montar_evento(a.prefeitura, email, nome, papel, secretaria, senha, a.redefinir, a.custo), a.perfil)
    print(f"recusado: {resposta.get('erro') or resposta.get('errorMessage', 'sem detalhe')}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
