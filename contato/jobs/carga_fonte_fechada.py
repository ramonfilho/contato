"""A carga das fontes fechadas na nuvem: o arquivo que o Mac baixou e enviou, lido do S3 (16/12/2026).

    python -m contato.jobs.carga_fonte_fechada --instancia venda --fonte todas --avisa-atraso       a rodada do dia 20
    python -m contato.jobs.carga_fonte_fechada --instancia venda --fonte tce_mg [--origem s3://...] [--de-novo]

Entrada: o download no S3, em s3://<balde>/bruto/<fonte>/dt=AAAA-MM-DD/, com o manifesto.json, que sobe por último
(contato/envio_de_fonte_fechada.py). O balde e o barramento vêm das variáveis CARGA_BALDE e CARGA_BARRAMENTO da
definição da tarefa carga-mapa-fontes (carga_mapa/terraform/fontes.tf), o mesmo contêiner das fontes abertas. Quem chama
é o fluxo das fontes fechadas (carga_mapa/fluxos/carga_tce_mg.yaml.tftpl), uma vez por mês.

O que acontece, uma fonte por vez:
1- o job acha o download completo mais novo (fonte_fechada.download_mais_novo). A pasta com o manifesto incompleto, ou
   com arquivo faltando, nunca é lida, e o motivo sai no resumo.
2- quando o leitor da fonte diz que aquela data já entrou inteira (ja_carregado), nada é gravado, a não ser com
   --de-novo. Senão, o leitor copia cada arquivo e grava direto no banco, com o usuário restrito, pelo mesmo código da
   Lambda banco (carregar). Todo contrato vai para a tabela comum publicacao, com o nome da fonte na linha.
3- com --avisa-atraso, quando o arquivo do mês não chegou (fonte_fechada.atrasado), o job publica o evento
   arquivo.atrasado no barramento, e a regra arquivo_atrasado (carga_mapa/terraform/alerta.tf) manda o e-mail. O mês
   avisado fica gravado no banco, na chave <fonte>.aviso_de_atraso, e a rodada repetida no mesmo mês não manda outro.
   O atraso não é erro do job: ele termina com o código 0, para o contêiner não mandar um segundo e-mail.
A fonte que falha não para a seguinte. No fim, qualquer falha faz o job terminar com o código 1, que vira e-mail pela
regra tarefa_parou_com_erro.

Saída: uma linha de JSON por fonte (carga = sem_download, manifesto_incompleto, nada_novo ou gravada), e o número de
contratos gravados na linha da rodada em historico_de_execucao_dos_programas_com_custo_e_erro, pelo molde de
contato/jobs/base.py. Nenhum modelo de linguagem é chamado.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import traceback

from contato import db, fonte_fechada
from contato.jobs import base

NOME = "carga_fonte_fechada"
TODAS = "todas"
REGIAO = "us-east-1"
_LER = "SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s"
_GUARDAR = ("INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s) "
            "ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor")


def _cliente(servico: str):
    """O boto3 entra só na imagem da nuvem (scripts/aws/requisitos_lambda.txt), por isso ele é importado aqui dentro."""
    import boto3

    return boto3.client(servico, region_name=os.environ.get("AWS_REGION", REGIAO))


def cliente_s3():
    return _cliente("s3")


def cliente_eventos():
    return _cliente("events")


def hoje() -> dt.date:
    return dt.datetime.now(db.FUSO).date()


def acha(s3, balde: str, qual: fonte_fechada.FonteFechada, origem: str | None = None) -> fonte_fechada.Download:
    """O download que a rodada vai ler: o completo mais novo, ou o de --origem, que também tem de estar completo."""
    if origem is None:
        return fonte_fechada.download_mais_novo(s3, balde, qual)
    outro_balde, _, pasta = origem.removeprefix("s3://").partition("/")
    manifesto = fonte_fechada.manifesto_completo_no_s3(s3, outro_balde, pasta)
    return fonte_fechada.Download(origem.rstrip("/"), fonte_fechada.dia_da_pasta(origem), manifesto)


def carrega(con, s3, qual: fonte_fechada.FonteFechada, download: fonte_fechada.Download, de_novo: bool = False) -> dict:
    """Grava o download no banco pelo leitor da fonte e devolve o resumo da rodada."""
    resumo: dict = {"fonte": qual.nome, "origem": download.origem}
    if download.recusados:
        resumo["recusados"] = download.recusados
    if download.origem is None:
        return {**resumo, "carga": "manifesto_incompleto" if download.recusados else "sem_download"}
    leitor = qual.modulo()
    if not de_novo and leitor.ja_carregado(con, download.dia, download.manifesto):
        return {**resumo, "carga": "nada_novo"}
    return {**resumo, **leitor.carregar(download.origem, leitor.DestinoBanco(con), cliente_s3=s3), "carga": "gravada"}


def avisa_atraso(con, eventos, barramento: str, qual: fonte_fechada.FonteFechada, download: fonte_fechada.Download,
                 dia: dt.date) -> str:
    """Um e-mail por mês atrasado. Devolve no_prazo, ja_avisado ou avisado. O mês só é gravado depois que o barramento
    aceita o evento: quando ele recusa, o job falha e a rodada seguinte tenta o aviso de novo."""
    if not fonte_fechada.atrasado(download.dia, dia):
        return "no_prazo"
    chave, mes = f"{qual.nome}.aviso_de_atraso", f"{dia:%Y-%m}"
    gravado = con.execute(_LER, (chave,)).fetchone()
    if gravado and gravado["valor"] == mes:
        return "ja_avisado"
    from carga_mapa import evento  # aqui dentro, porque a imagem da função do banco não leva a pasta carga_mapa

    motivo = "nenhum arquivo novo chegou ao S3 depois da carga do mês anterior"
    if download.recusados:
        motivo = f"a pasta de {download.recusados[0]['dia']} está incompleta: {download.recusados[0]['motivo']}"
    ultimo = f"{dt.date.fromisoformat(download.dia):%d/%m/%Y}" if download.dia else "nenhum"
    entrada = evento.entrada_arquivo_atrasado(barramento, {
        "fonte": qual.nome, "descricao": qual.descricao, "mes": f"{dia:%m/%Y}", "ultimo": ultimo, "motivo": motivo})
    if evento.publicar(eventos, [entrada])["falhas"]:
        raise RuntimeError(f"o barramento {barramento} recusou o aviso de atraso de {qual.nome}")
    with db.escrever(con):
        con.execute(_GUARDAR, (chave, mes))
    return "avisado"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--fonte", required=True, choices=[*sorted(fonte_fechada.FONTES), TODAS],
                        help="a fonte fechada, ou todas")
    parser.add_argument("--balde", default=os.environ.get("CARGA_BALDE", ""),
                        help="o balde do download (o padrao e a variavel CARGA_BALDE)")
    parser.add_argument("--origem", default=None,
                        help="s3://balde/bruto/<fonte>/dt=AAAA-MM-DD, para carregar uma data certa de uma fonte so")
    parser.add_argument("--de-novo", action="store_true",
                        help="carrega mesmo quando o progresso diz que a data ja entrou inteira")
    parser.add_argument("--avisa-atraso", action="store_true",
                        help="manda o e-mail do arquivo do mes que nao chegou, uma vez por mes")
    parser.add_argument("--barramento", default=os.environ.get("CARGA_BARRAMENTO", ""),
                        help="o barramento do aviso (o padrao e a variavel CARGA_BARRAMENTO)")
    proprios, resto = parser.parse_known_args(argv)
    if proprios.origem and (proprios.fonte == TODAS or not proprios.origem.startswith("s3://")
                            or f"/{fonte_fechada.fonte(proprios.fonte).pasta_no_balde()}dt=" not in proprios.origem):
        parser.error("--origem vale para uma fonte so, e tem de ser s3://balde/bruto/<fonte>/dt=AAAA-MM-DD")
    if not proprios.origem and not proprios.balde:
        parser.error("falta o balde: --balde ou a variavel CARGA_BALDE")
    if proprios.avisa_atraso and not proprios.barramento:
        parser.error("falta o barramento do aviso: --barramento ou a variavel CARGA_BARRAMENTO")
    fontes = list(fonte_fechada.FONTES) if proprios.fonte == TODAS else [proprios.fonte]

    def corpo(cfg, con) -> int:
        s3, contratos, falhas = cliente_s3(), 0, []
        for nome in fontes:
            qual = fonte_fechada.fonte(nome)
            try:
                download = acha(s3, proprios.balde, qual, proprios.origem)
                resumo = carrega(con, s3, qual, download, proprios.de_novo)
                if proprios.avisa_atraso:
                    resumo["aviso"] = avisa_atraso(con, cliente_eventos(), proprios.barramento, qual, download, hoje())
            except Exception as erro:  # noqa: BLE001  (a fonte seguinte roda, e a falha sai no fim com o código 1)
                print(f"[{NOME}] {cfg.instancia} {nome}:\n{traceback.format_exc()}", file=sys.stderr)
                falhas.append(f"{nome} ({type(erro).__name__}: {erro})")
                continue
            contratos += int(resumo.get("contratos", 0))
            print(f"[{NOME}] {cfg.instancia}: {json.dumps(resumo, ensure_ascii=False, sort_keys=True)}", flush=True)
        if falhas:
            raise RuntimeError("a carga falhou em " + ", ".join(falhas))
        return contratos

    return base.executar(
        NOME, corpo, resto,
        descricao="a carga mensal das fontes fechadas pelo S3 (--fonte, --balde, --origem, --de-novo, --avisa-atraso)",
    )


if __name__ == "__main__":
    raise SystemExit(main())
