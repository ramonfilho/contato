#!/usr/bin/env python3
"""Teste de uma vez só: o Diário Oficial de Contas do TCE-MG responde a uma máquina da AWS em São Paulo?

Para que serve: o diário recusa a nuvem dos Estados Unidos com HTTP 403, e a leitura dele precisa rodar na nuvem (Ramon, 22/12/2026, às
17:25:32: "Não. Solução online é o desejado aqui."). Ele aprovou este teste no mesmo dia, às 16:33:11: "Sim, pode testar SP."
Quem usa: o workflow .github/workflows/teste-sao-paulo.yml, à mão, com o papel da publicação (o perfil dos agentes não tem São Paulo).

Este arquivo tem as duas pontas. No GitHub (main), ele cria a função, chama e apaga. Na função (handler), ele pede o diário.
Entrada: nenhuma. O endereço e a edição pedida são fixos no código, e a função não aceita endereço no pedido.
O que acontece:
1- cria em sa-east-1 a função carga-mapa-teste-diario-tce-mg, com este arquivo e contato/decisoes_doc_tce_mg.py no zip. O papel dela é o
   carga-mapa-compras-sentido, que já existe e só escreve o próprio log em us-east-1: não abre banco, não lê segredo e não grava nada.
2- chama a função UMA vez, sem repetição. Ela pede a página inicial do diário e, só se ela responder 200, o PDF de uma edição já lida.
   Uma requisição por vez, 3 s entre elas, TLS ligado, o nome de cliente do leitor, e parada na primeira resposta que não for 200.
3- apaga a função sempre, dê o teste certo ou errado, e confere que ela saiu.
Saída: o código de resposta de cada pedido, no log e no resumo do workflow. Sai com 0 quando mediu (200 ou recusa, os dois são resposta) e
com 1 quando não conseguiu medir ou não conseguiu apagar a função. Nenhum grupo de log nasce em São Paulo (o teto da publicação nega).
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

REGIAO = "sa-east-1"
FUNCAO = "carga-mapa-teste-diario-tce-mg"
PAPEL = "carga-mapa-compras-sentido"
EDICAO = 28631                   # já lida na carga do item 0.1.8: o PDF que volta tem de começar com %PDF
TEMPO_DA_FUNCAO_S = 90
RAIZ = Path(__file__).resolve().parents[2]
LEITOR = RAIZ / "contato" / "decisoes_doc_tce_mg.py"

Aws = Callable[..., dict]


# ---------- dentro da função, em São Paulo ----------

def pede_o_diario(doc, **kwargs) -> list[dict]:
    """A página inicial e, só com 200 nela, o PDF da edição. Devolve o que contato.decisoes_doc_tce_mg.sonda_enderecos mede de cada um."""
    respostas = doc.sonda_enderecos((("página inicial do diário", doc.BASE + "/"),), **kwargs)
    if respostas[0]["codigo"] == 200:
        kwargs.get("dorme", doc.time.sleep)(doc.PAUSA)
        respostas += doc.sonda_enderecos(((f"PDF da edição {EDICAO}", f"{doc.BASE}/Busca/ViewDiario/{EDICAO}"),), **kwargs)
    return respostas


def handler(evento, contexto) -> dict:
    import decisoes_doc_tce_mg as doc
    return {"ok": True, "regiao": os.environ.get("AWS_REGION", ""), "respostas": pede_o_diario(doc)}


# ---------- no GitHub ----------

class FalhaDaAws(RuntimeError):
    """O comando da AWS não terminou bem."""


def aws(*args: str) -> dict:
    """Um comando da AWS em São Paulo, sem repetição automática: a função é chamada uma vez só."""
    p = subprocess.run(["aws", *args, "--region", REGIAO, "--output", "json"], capture_output=True, text=True,
                       env={**os.environ, "AWS_MAX_ATTEMPTS": "1"})
    if p.returncode:
        raise FalhaDaAws(p.stderr.strip()[:400])
    return json.loads(p.stdout) if p.stdout.strip() else {}


def monta_zip() -> bytes:
    pacote = io.BytesIO()
    with zipfile.ZipFile(pacote, "w", zipfile.ZIP_DEFLATED) as z:
        for arquivo in (Path(__file__).resolve(), LEITOR):
            item = zipfile.ZipInfo(arquivo.name, date_time=(2026, 1, 1, 0, 0, 0))
            item.external_attr = 0o644 << 16
            z.writestr(item, arquivo.read_bytes())
    return pacote.getvalue()


def testa(conta: str, pasta: Path, aws: Aws = aws, dorme: Callable[[float], None] = time.sleep) -> dict:
    """Cria, espera, chama uma vez e apaga. A saída da função volta mesmo que o diário tenha recusado."""
    pacote, saida = pasta / "funcao.zip", pasta / "resposta.json"
    pacote.write_bytes(monta_zip())
    falha: FalhaDaAws | None = None
    resposta: dict = {}
    try:
        aws("lambda", "create-function", "--function-name", FUNCAO, "--runtime", "python3.13", "--architectures", "arm64",
            "--handler", f"{Path(__file__).stem}.handler", "--role", f"arn:aws:iam::{conta}:role/{PAPEL}",
            "--timeout", str(TEMPO_DA_FUNCAO_S), "--memory-size", "256", "--zip-file", f"fileb://{pacote}")
        aws("lambda", "wait", "function-active-v2", "--function-name", FUNCAO)
        r = aws("lambda", "invoke", "--function-name", FUNCAO, "--cli-read-timeout", str(TEMPO_DA_FUNCAO_S + 30), str(saida))
        resposta = json.loads(saida.read_text(encoding="utf-8"))
        if r.get("FunctionError") or not (isinstance(resposta, dict) and resposta.get("ok") is True):
            falha = FalhaDaAws(f"a função não mediu: {str(resposta)[:300]}")
    except FalhaDaAws as erro:
        falha = erro
    try:
        apaga(aws, dorme)
    except FalhaDaAws as erro:
        raise FalhaDaAws(f"{falha or 'o teste mediu'}. E a função {FUNCAO} pode ter ficado em {REGIAO}: {erro}. Resposta: {resposta}") from erro
    if falha:
        raise falha
    return resposta


def apaga(aws: Aws = aws, dorme: Callable[[float], None] = time.sleep) -> None:
    """Apaga a função e confere que ela saiu. Função que não existe conta como apagada."""
    for comando in ("delete-function", *["get-function"] * 4):
        try:
            aws("lambda", comando, "--function-name", FUNCAO)
        except FalhaDaAws as erro:
            if "ResourceNotFoundException" in str(erro):
                return
            raise
        dorme(3)
    raise FalhaDaAws("ela ainda aparece depois do pedido de apagar")


def resumo(resposta: dict) -> str:
    linhas = [f"Região: {resposta['regiao']}"]
    for r in resposta["respostas"]:
        codigo = f"HTTP {r['codigo']}" if r["codigo"] else f"sem resposta ({r['erro']})"
        linhas.append(f"{r['nome']}: {codigo}, {r['bytes']} bytes, título \"{r['titulo']}\"")
    aceitou = len(resposta["respostas"]) == 2 and all(r["codigo"] == 200 for r in resposta["respostas"])
    linhas.append("O diário respondeu a São Paulo." if aceitou else "O diário não respondeu com 200 a São Paulo.")
    return "\n".join(linhas)


def main() -> int:
    try:
        conta = aws("sts", "get-caller-identity")["Account"]
        with tempfile.TemporaryDirectory() as pasta:
            texto = resumo(testa(conta, Path(pasta)))
    except FalhaDaAws as erro:
        print(f"::error::o teste de São Paulo não mediu: {erro}")
        return 1
    print(texto)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(f"## O diário do TCE-MG a partir de São Paulo\n\n```\n{texto}\n```\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
