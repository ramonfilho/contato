#!/usr/bin/env python3
"""Liga o e-mail da senha esquecida: o remetente sistema@acesso.bring-data.com, os registros do domínio e a permissão (27/12/2026, Decisão 325).

Para que serve: quem esqueceu a senha recebe um código por e-mail, e o e-mail só sai com um remetente que a AWS conhece e uma permissão que só o administrador dá.
Quem roda: o Ramon, com o perfil ramon-admin, logo antes da publicação do lote que leva este arquivo. Três jeitos:
    python3 scripts/aws/liga_o_email_da_senha.py             ensaio: faz tudo numa AWS e numa Cloudflare de mentira, sem chave, sem internet e sem mudar nada
    python3 scripts/aws/liga_o_email_da_senha.py --aplicar   faz de verdade. Rodar de novo não repete o que já está feito
    python3 scripts/aws/liga_o_email_da_senha.py --volta     desfaz só o que este comando fez
O que acontece: 1) cria o remetente no serviço de e-mail da AWS (SES). 2) Põe seis registros novos no bring-data.com, que fica na Cloudflare, com o mesmo token que o projeto já usa
(a linha "token: " do arquivo do Ramon). Registro que já existe com outro valor não é trocado, e o comando para. 3) Espera a AWS confirmar o domínio. 4) Manda uma mensagem à caixa de
teste dela. 5) Só então põe no teto dos serviços o envio por esse remetente, igual ao arquivo infra/github/tetos/servicos.json.tftpl. Se o teto do ar não for o do código, ele para sem
mexer. Parou antes do passo 5, o teto é o de antes e as outras publicações seguem. Rodar de novo continua dali.
CUIDADO: a publicação não pode mudar teto. Entre o fim deste comando (o passo 5) e a publicação deste pacote não sai outro lote, senão a publicação para com acesso negado (infra/github/README.md).
Como se prova: tests/test_liga_o_email_da_senha.py."""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[2]
CONTA, REGIAO, PERFIL = "205138673153", "us-east-1", "ramon-admin"
DOMINIO = "acesso.bring-data.com"
REMETENTE, VOLTA_DO_ERRO = f"sistema@{DOMINIO}", f"envio.{DOMINIO}"          # o segundo recebe o aviso de e-mail que não chegou
TETO = f"arn:aws:iam::{CONTA}:policy/captacao-teto-dos-servicos"
ARQUIVO_DO_TETO = RAIZ / "infra/github/tetos/servicos.json.tftpl"
SID = "MandaOCodigoDaSenhaEsquecida"
ZONA = "1d50a8cbb77c6e9ea425fd2dd5c0572b"                                      # o bring-data.com na Cloudflare. Não é segredo
ARQUIVO_DO_TOKEN = Path.home() / ".config/emprego_doc/credenciais/cloudflare.md"
CAIXA_DE_TESTE = "success@simulator.amazonses.com"                             # aceita tudo e não chega a ninguém
ESPERA_SEGUNDOS, DE_QUANTO_EM_QUANTO = 900, 15
TETO_DIFERENTE = "O teto dos serviços que está na AWS não é o do código deste pacote, e eu não mexi nele. Avise a sessão, que compara os dois."


class Parei(RuntimeError):
    """O comando para aqui, e a frase diz o que fazer."""


class NaoExiste(RuntimeError):
    """A AWS respondeu que o que se procura não existe."""


def aws(*partes: str) -> dict[str, Any]:
    r = subprocess.run(["aws", *partes, "--profile", PERFIL, "--region", REGIAO, "--output", "json"], capture_output=True, text=True, timeout=90)
    if r.returncode:
        if "NotFoundException" in r.stderr or "NoSuchEntity" in r.stderr:
            raise NaoExiste(partes[1])
        raise Parei(f"A AWS recusou {partes[0]} {partes[1]}: {' '.join(r.stderr.split())[:300]}")
    return json.loads(r.stdout) if r.stdout.strip() else {}


def cloudflare(metodo: str, fim: str = "", dados: dict | None = None) -> Any:
    """O token só existe dentro desta função. O erro leva o número e a frase da Cloudflare, e nunca o cabeçalho."""
    linhas = [linha for linha in ARQUIVO_DO_TOKEN.read_text(encoding="utf-8").splitlines() if linha.startswith("token: ")] if ARQUIVO_DO_TOKEN.exists() else []
    if not linhas:
        raise Parei(f"Não achei a linha do token em {ARQUIVO_DO_TOKEN}.")
    pedido = urllib.request.Request(f"https://api.cloudflare.com/client/v4/zones/{ZONA}/dns_records{fim}", method=metodo, data=json.dumps(dados).encode() if dados else None,
                                    headers={"Authorization": f"Bearer {linhas[0].split(' ', 1)[1].strip()}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=40) as r:
            return json.load(r)["result"]
    except urllib.error.HTTPError as erro:
        raise Parei(f"A Cloudflare recusou ({erro.code}): {erro.read().decode(errors='replace')[:300]}") from None
    except OSError as erro:
        raise Parei(f"A Cloudflare não respondeu ({type(erro).__name__}). Nada se perdeu: o mesmo comando segue de onde parou.") from None


class DeMentira:
    """A AWS e a Cloudflare do ensaio e dos testes, na memória. Guarda cada pedido em `pedidos`."""

    def __init__(self) -> None:
        velho = {**teto_do_codigo(), "Statement": [s for s in teto_do_codigo()["Statement"] if s["Sid"] != SID]}
        self.remetentes, self.registros, self.versoes, self.pedidos, self.perguntas = {}, [], [("v1", velho)], [], 0

    def aws(self, *p: str) -> dict[str, Any]:
        self.pedidos.append(p[:2])
        vem = {p[i]: p[i + 1] for i in range(2, len(p) - 1) if p[i].startswith("--")}
        nome = vem.get("--email-identity", "")
        if p[1] == "get-caller-identity":
            return {"Account": CONTA}
        if p[1] == "create-email-identity":
            self.remetentes[nome] = {"MailFromAttributes": {}}
        elif p[1] == "put-email-identity-mail-from-attributes":
            self.remetentes[nome]["MailFromAttributes"] = {"MailFromDomain": vem["--mail-from-domain"]} if "--mail-from-domain" in vem else {}
        elif p[1] == "delete-email-identity":
            if self.remetentes.pop(nome, None) is None:
                raise NaoExiste(nome)
        elif p[1] == "get-email-identity":
            if nome not in self.remetentes:
                raise NaoExiste(nome)
            self.perguntas += sum("dkim.amazonses.com" in r["content"] for r in self.registros) == 3
            certo = self.perguntas >= 2        # a confirmação demora, como na de verdade
            return {**self.remetentes[nome], "VerifiedForSendingStatus": certo, "DkimAttributes": {"Tokens": ["um", "dois", "tres"], "Status": "SUCCESS" if certo else "PENDING"}}
        elif p[1] == "send-email":
            return {"MessageId": "de-mentira"}
        elif p[1] == "list-policy-versions":
            return {"Versions": [{"VersionId": v, "IsDefaultVersion": v == self.versoes[-1][0]} for v, _ in reversed(self.versoes)]}
        elif p[1] == "get-policy-version":
            return {"PolicyVersion": {"Document": dict(self.versoes)[vem["--version-id"]]}}
        elif p[1] == "delete-policy-version":
            self.versoes = [v for v in self.versoes if v[0] != vem["--version-id"]]
        elif p[1] == "create-policy-version":
            if len(self.versoes) >= 5:
                raise Parei("a AWS guarda só cinco versões")
            self.versoes.append((f"v{int(self.versoes[-1][0][1:]) + 1}", json.loads(vem["--policy-document"])))
        return {}

    def cloudflare(self, metodo: str, fim: str = "", dados: dict | None = None) -> Any:
        self.pedidos.append(("cloudflare", metodo))
        if metodo == "POST":
            self.registros.append({"id": f"r{len(self.pedidos)}", **dados})
        elif metodo == "DELETE":
            self.registros = [r for r in self.registros if r["id"] != fim.strip("/")]
        return list(self.registros)


def teto_do_codigo() -> dict[str, Any]:
    return json.loads(ARQUIVO_DO_TETO.read_text(encoding="utf-8").replace("${conta}", CONTA).replace("${regiao}", REGIAO))


def registros(chaves: list[str]) -> list[dict[str, Any]]:
    """Os seis: três provam que o remetente é nosso, dois recebem o aviso do e-mail que não chegou, e um diz às outras caixas que só observem (como o do bring-data.com)."""
    return [*({"type": "CNAME", "name": f"{c}._domainkey.{DOMINIO}", "content": f"{c}.dkim.amazonses.com", "ttl": 1, "proxied": False} for c in chaves),
            {"type": "MX", "name": VOLTA_DO_ERRO, "content": f"feedback-smtp.{REGIAO}.amazonses.com", "priority": 10, "ttl": 1},
            {"type": "TXT", "name": VOLTA_DO_ERRO, "content": '"v=spf1 include:amazonses.com ~all"', "ttl": 1},
            {"type": "TXT", "name": f"_dmarc.{DOMINIO}", "content": '"v=DMARC1; p=none"', "ttl": 1}]


def _valor(registro: dict[str, Any]) -> str:
    return registro["content"].strip().strip('"').rstrip(".").lower()


def _no_dominio(nuvem: Any) -> list[dict[str, Any]]:
    return [r for r in nuvem("GET", "?per_page=1000") if r["name"].lower() == DOMINIO or r["name"].lower().endswith("." + DOMINIO)]


def _mesmo_lugar(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return (a["type"], a["name"].lower()) == (b["type"], b["name"].lower())


def _teto_do_ar(chama: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    versoes = chama("iam", "list-policy-versions", "--policy-arn", TETO)["Versions"]
    vale = next(v["VersionId"] for v in versoes if v["IsDefaultVersion"])
    return versoes, chama("iam", "get-policy-version", "--policy-arn", TETO, "--version-id", vale)["PolicyVersion"]["Document"]


def _troca_o_teto(chama: Any, versoes: list[dict[str, Any]], novo: dict[str, Any]) -> None:
    if len(versoes) >= 5:       # a AWS guarda cinco: sai a mais velha das que não valem
        velha = min((v["VersionId"] for v in versoes if not v["IsDefaultVersion"]), key=lambda v: int(v[1:]))
        chama("iam", "delete-policy-version", "--policy-arn", TETO, "--version-id", velha)
    chama("iam", "create-policy-version", "--policy-arn", TETO, "--policy-document", json.dumps(novo), "--set-as-default")


def ligar(chama: Any, nuvem: Any, diz: Any = print, dorme: Any = time.sleep) -> None:
    com, sem = teto_do_codigo(), {**teto_do_codigo(), "Statement": [s for s in teto_do_codigo()["Statement"] if s["Sid"] != SID]}
    if _teto_do_ar(chama)[1] not in (com, sem):       # antes de mexer em qualquer coisa
        raise Parei(TETO_DIFERENTE)
    try:
        remetente = chama("sesv2", "get-email-identity", "--email-identity", DOMINIO)
        diz(f"1. O remetente {REMETENTE} já estava criado.")
    except NaoExiste:
        chama("sesv2", "create-email-identity", "--email-identity", DOMINIO)
        remetente = chama("sesv2", "get-email-identity", "--email-identity", DOMINIO)
        diz(f"1. Criei o remetente {REMETENTE} no serviço de e-mail da AWS.")
    if remetente.get("MailFromAttributes", {}).get("MailFromDomain") != VOLTA_DO_ERRO:
        chama("sesv2", "put-email-identity-mail-from-attributes", "--email-identity", DOMINIO, "--mail-from-domain", VOLTA_DO_ERRO, "--behavior-on-mx-failure", "USE_DEFAULT_VALUE")
    achados, criar = _no_dominio(nuvem), []
    for quero in registros(remetente["DkimAttributes"]["Tokens"]):
        iguais = [r for r in achados if _mesmo_lugar(r, quero)]
        if any(_valor(r) != _valor(quero) for r in iguais):
            raise Parei(f"O domínio já tem um registro {quero['type']} em {quero['name']} com outro valor. Não troquei nada nele. Avise a sessão.")
        criar += [] if iguais else [quero]
    for quero in criar:
        nuvem("POST", "", quero)
    diz(f"2. Pus {len(criar)} registros no bring-data.com, na Cloudflare. {6 - len(criar)} já estavam lá.")
    for vez in range(ESPERA_SEGUNDOS // DE_QUANTO_EM_QUANTO):
        if chama("sesv2", "get-email-identity", "--email-identity", DOMINIO).get("VerifiedForSendingStatus"):
            break
        if vez == 0:
            diz("3. Esperando a AWS confirmar o domínio. Costuma levar poucos minutos, e o comando espera até 15.")
        dorme(DE_QUANTO_EM_QUANTO)
    else:
        raise Parei("A AWS ainda não confirmou o domínio. O teto não mudou, e as outras publicações seguem normais. Rode este mesmo comando daqui a uma hora, e ele continua daqui.")
    parte = lambda t: {"Data": t, "Charset": "UTF-8"}  # noqa: E731
    chama("sesv2", "send-email", "--from-email-address", REMETENTE, "--destination", json.dumps({"ToAddresses": [CAIXA_DE_TESTE]}),
          "--content", json.dumps({"Simple": {"Subject": parte("Prova do remetente"), "Body": {"Text": parte("Mensagem de prova, para a caixa de teste da AWS.")}}}))
    diz("4. A AWS confirmou o domínio e aceitou uma mensagem de prova, que foi para a caixa de teste dela e não chega a ninguém.")
    versoes, no_ar = _teto_do_ar(chama)       # de novo, porque a espera pode ter levado minutos
    if no_ar not in (com, sem):
        raise Parei(TETO_DIFERENTE)
    if no_ar == sem:       # por último: daqui até a publicação deste pacote, as outras param
        _troca_o_teto(chama, versoes, com)
    diz(f"5. {'Dei' if no_ar == sem else 'Já estava dada'} a permissão para o sistema de compras mandar e-mail, e só por este remetente. Ela passa a valer com a publicação.")
    diz("Pronto. Avise a sessão: a próxima publicação tem de ser a do pacote da senha esquecida, e nenhuma outra sai antes dela.")


def voltar(chama: Any, nuvem: Any, diz: Any = print) -> None:
    com, sem = teto_do_codigo(), {**teto_do_codigo(), "Statement": [s for s in teto_do_codigo()["Statement"] if s["Sid"] != SID]}
    versoes, no_ar = _teto_do_ar(chama)
    if no_ar not in (com, sem):
        raise Parei(TETO_DIFERENTE)
    if no_ar == com:
        _troca_o_teto(chama, versoes, sem)
    diz("1. O sistema não pode mais mandar e-mail. A página da senha esquecida continua no ar e diz a quem pedir ajuda.")
    try:
        nossos = registros(chama("sesv2", "get-email-identity", "--email-identity", DOMINIO)["DkimAttributes"]["Tokens"])
    except NaoExiste:
        nossos = registros([])
    tirar = [r for r in _no_dominio(nuvem) if any(_mesmo_lugar(r, n) and _valor(r) == _valor(n) for n in nossos)]
    for r in tirar:
        nuvem("DELETE", f"/{r['id']}")
    diz(f"2. Tirei {len(tirar)} registros do bring-data.com. Os outros registros do domínio não mudaram.")
    try:
        chama("sesv2", "delete-email-identity", "--email-identity", DOMINIO)
        diz(f"3. Apaguei o remetente {REMETENTE}.")
    except NaoExiste:
        diz(f"3. O remetente {REMETENTE} já não existia.")
    diz("Pronto. Avise a sessão: a próxima publicação tem de sair sem a permissão deste pacote.")


def _entra_na_aws() -> None:
    """A entrada do administrador vence em 12 horas. Vencida, o comando abre a mesma entrada de sempre."""
    try:
        conta = aws("sts", "get-caller-identity")["Account"]
    except Parei:
        subprocess.run(["aws", "login", "--remote", "--profile", PERFIL], check=True)
        conta = aws("sts", "get-caller-identity")["Account"]
    if conta != CONTA:
        raise Parei("Este perfil é de outra conta da AWS. Nada foi mudado.")


def principal(pedido: list[str]) -> int:
    if pedido not in ([], ["--aplicar"], ["--volta"]):
        print("Use sem nada para ensaiar, --aplicar para fazer ou --volta para desfazer.")
        return 2
    try:
        if not pedido:
            mentira = DeMentira()
            print("ENSAIO, sem chave e sem internet. É isto que o comando faz com --aplicar:")
            ligar(mentira.aws, mentira.cloudflare, dorme=lambda _s: None)
            print("\nE isto com --volta:")
            voltar(mentira.aws, mentira.cloudflare)
            print("\nFim do ensaio. Nada foi mudado.")
            return 0
        _entra_na_aws()
        (ligar if pedido == ["--aplicar"] else voltar)(aws, cloudflare)
        return 0
    except (Parei, subprocess.SubprocessError, OSError) as erro:
        print(f"PAREI. {erro}")
        return 1


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
