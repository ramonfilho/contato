#!/usr/bin/env python3
"""Espera a CI de uma PR e diz se ela passou, olhando só os checks do workflow da CI.

O scripts/feature-finish.sh chama este programa antes do squash merge. Os checks de outro workflow (a revisão
automática do Claude, que comenta a PR e não segura o merge) só viram aviso com o link do log.

Por que existe (13/11/2026): o feature-finish esperava a CI com `gh pr checks <pr> | grep -q .` dentro de um
`set -o pipefail`. O `gh pr checks` sai com 1 quando QUALQUER check falhou e com 8 quando algum ainda roda, então a
revisão automática falhando deixava o laço sem saída, e depois de 3 minutos o script dizia "a CI não começou" com a
CI já verde. Em seguida o `--watch --fail-fast` parava na mesma falha da revisão. Aqui a lista vem pelo `--json`, que
sai com 0 e traz o nome do workflow de cada check.

Uso:  python3 scripts/espera_ci.py <pr> --repo dono/nome [--workflow CI] [--comeco 180] [--teto 1800] [--intervalo 10]

Saída: 0 com a CI verde, 1 com a CI vermelha ou cancelada, 2 quando nenhum check da CI apareceu no prazo de começo,
3 quando a CI passou do teto sem terminar, 4 quando o gh falhou cinco vezes seguidas.
"""
import argparse
import json
import re
import subprocess
import sys
import time

VERDE, VERMELHA, SEM_CI, TETO, ERRO_GH = 0, 1, 2, 3, 4
CAMPOS = "name,workflow,bucket,state,link"
# Os nomes do trabalho final da CI. No rascunho ele tem outro nome, e esse check continua na lista do commit depois que
# o pedido fica pronto: ele não conta, e sem o check exigido pela proteção a CI ainda não terminou.
EXIGIDO = "pytest (Python 3.11, cobertura mínima 60%)"
DO_RASCUNHO = "pytest do rascunho (só no Python 3.13)"
FALHA = {"fail", "cancel"}
RODANDO = {"pending"}


class ErroGh(RuntimeError):
    """O gh não respondeu com uma lista de checks (rede, autenticação, PR inexistente)."""


def roda_gh(args, gh="gh"):
    return subprocess.run([gh, *args], capture_output=True, text=True)


def le_checks(pr, repo, gh="gh"):
    """Lista de checks da PR, cada um com name, workflow, bucket (pass, fail, pending, skipping, cancel) e link.

    Lista vazia quando o GitHub ainda não registrou nenhum check. O código de saída do gh não decide nada, porque é
    ele que fazia o laço antigo errar: o que vale é o texto que chega."""
    r = roda_gh(["pr", "checks", str(pr), "--repo", repo, "--json", CAMPOS], gh)
    texto = (r.stdout or "").strip()
    if texto:
        try:
            dados = json.loads(texto)
        except json.JSONDecodeError as e:
            raise ErroGh(f"resposta do gh que não é JSON: {texto[:200]}") from e
        if isinstance(dados, list):
            return dados
        raise ErroGh(f"resposta do gh fora do formato de lista: {texto[:200]}")
    if "no checks reported" in (r.stderr or ""):
        return []
    raise ErroGh((r.stderr or "").strip()[:300] or f"gh saiu com {r.returncode} sem texto")


def separa(checks, workflow):
    """Os checks da CI de um lado e os de qualquer outro workflow do outro."""
    # fora também o trabalho de matriz pulado no rascunho, que aparece com o ${{ }} sem preencher
    ci = [c for c in checks if c.get("workflow") == workflow
          and c.get("name") != DO_RASCUNHO and "${{" not in (c.get("name") or "")]
    outros = [c for c in checks if c.get("workflow") != workflow]
    return ci, outros


def classifica(checks, workflow="CI"):
    """'sem_ci' (nenhum check da CI ainda), 'vermelha' (algum falhou ou foi cancelado), 'rodando' ou 'verde'.

    Check pulado (skipping) conta como passado, como no próprio gh."""
    ci, _ = separa(checks, workflow)
    so_do_rascunho = (any(c.get("workflow") == workflow and c.get("name") == DO_RASCUNHO for c in checks)
                      and not any(c.get("name") == EXIGIDO for c in ci))
    if not ci:
        return "rodando" if so_do_rascunho else "sem_ci"
    baldes = {c.get("bucket") for c in ci}
    if baldes & FALHA:
        return "vermelha"
    if baldes & RODANDO or so_do_rascunho:
        return "rodando"
    return "verde"


def avisos(checks, workflow="CI"):
    """Uma linha por check de fora da CI que falhou, para ninguém confundir a falha dele com a CI."""
    _, outros = separa(checks, workflow)
    return [
        f"aviso: '{c.get('name')}' (workflow '{c.get('workflow')}') terminou em {c.get('bucket')} e não segura o "
        f"merge. Log: {c.get('link')}"
        for c in outros
        if c.get("bucket") in FALHA
    ]


def runs_da_ci(checks, workflow="CI"):
    """Os ids das execuções da CI, tirados do link de cada check (.../actions/runs/<id>/job/<id>)."""
    ci, _ = separa(checks, workflow)
    ids = set()
    for c in ci:
        m = re.search(r"/actions/runs/(\d+)", c.get("link") or "")
        if m:
            ids.add(m.group(1))
    return sorted(ids)


def estado_dos_runs(ids, repo, gh="gh"):
    """'verde' quando toda execução da CI terminou com sucesso, 'rodando' quando alguma ainda não terminou e
    'vermelha' quando alguma terminou sem sucesso. Cobre o trabalho com `needs`, cujo check só aparece quando o
    anterior acaba: sem esta conferência, os checks já listados verdes fariam o merge sair antes dele."""
    for i in ids:
        r = roda_gh(["run", "view", i, "--repo", repo, "--json", "status,conclusion"], gh)
        try:
            dados = json.loads(r.stdout or "")
        except json.JSONDecodeError as e:
            raise ErroGh(f"gh run view {i} não devolveu JSON: {(r.stderr or '').strip()[:200]}") from e
        if dados.get("status") != "completed":
            return "rodando"
        if dados.get("conclusion") not in ("success", "skipped"):
            return "vermelha"
    return "verde"


def linha_ci(checks, workflow="CI"):
    ci, _ = separa(checks, workflow)
    return ", ".join(f"{c.get('name')}={c.get('bucket')}" for c in ci) or "nenhum"


def espera(pr, repo, workflow="CI", comeco=180, teto=1800, intervalo=10, gh="gh",
           agora=time.monotonic, dorme=time.sleep, escreve=print):
    """Laço da espera. Devolve o código de saída do programa."""
    inicio = agora()
    erros_seguidos = 0
    ja_avisado = set()
    ultimo = None
    while True:
        try:
            checks = le_checks(pr, repo, gh)
            erros_seguidos = 0
        except ErroGh as e:
            erros_seguidos += 1
            escreve(f"gh falhou ({erros_seguidos}/5): {e}")
            if erros_seguidos >= 5:
                return ERRO_GH
            dorme(intervalo)
            continue

        for linha in avisos(checks, workflow):
            if linha not in ja_avisado:
                ja_avisado.add(linha)
                escreve(linha)

        estado = classifica(checks, workflow)
        decorrido = agora() - inicio
        if estado != ultimo:
            escreve(f"CI da PR #{pr}: {estado} ({linha_ci(checks, workflow)})")
            ultimo = estado

        if estado == "vermelha":
            ci, _ = separa(checks, workflow)
            for c in ci:
                if c.get("bucket") in FALHA:
                    escreve(f"CI vermelha: '{c.get('name')}' terminou em {c.get('bucket')}. Log: {c.get('link')}")
            return VERMELHA
        if estado == "verde":
            try:
                runs = estado_dos_runs(runs_da_ci(checks, workflow), repo, gh)
            except ErroGh as e:
                escreve(f"gh falhou ao conferir a execução da CI: {e}")
                runs = "rodando"
            if runs == "verde":
                escreve(f"CI da PR #{pr} verde e terminada: o merge pode sair.")
                return VERDE
            if runs == "vermelha":
                escreve(f"CI vermelha: a execução {', '.join(runs_da_ci(checks, workflow))} terminou sem sucesso.")
                return VERMELHA
        if estado == "sem_ci" and decorrido >= comeco:
            outros = [f"{c.get('name')} ({c.get('workflow')})={c.get('bucket')}" for c in checks]
            escreve(f"Nenhum check do workflow '{workflow}' apareceu na PR #{pr} em {int(comeco)} s. "
                    f"Checks vistos: {', '.join(outros) or 'nenhum'}.")
            return SEM_CI
        if decorrido >= teto:
            escreve(f"A CI da PR #{pr} passou de {int(teto)} s sem terminar ({linha_ci(checks, workflow)}).")
            return TETO
        dorme(intervalo)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("pr")
    p.add_argument("--repo", required=True)
    p.add_argument("--workflow", default="CI")
    p.add_argument("--comeco", type=float, default=180)
    p.add_argument("--teto", type=float, default=1800)
    p.add_argument("--intervalo", type=float, default=10)
    p.add_argument("--gh", default="gh")
    a = p.parse_args(argv)
    return espera(a.pr, a.repo, a.workflow, a.comeco, a.teto, a.intervalo, a.gh,
                  escreve=lambda s: print(s, flush=True))


if __name__ == "__main__":
    sys.exit(main())
