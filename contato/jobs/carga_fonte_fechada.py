"""A carga das fontes fechadas na nuvem: o arquivo que o Mac baixou e enviou, lido do S3 (16/12/2026).

    python -m contato.jobs.carga_fonte_fechada --instancia venda --fonte todas --avisa-atraso       a rodada das 21:00
    python -m contato.jobs.carga_fonte_fechada --instancia venda --fonte tce_mg [--origem s3://...] [--de-novo]

Entrada: os downloads no S3, cada um em s3://<balde>/bruto/<fonte>/dt=AAAA-MM-DD/, com o manifesto.json, que sobe por
último, e o bruto/<fonte>/visita.json, com a data da última visita do Mac ao site (contato/envio_de_fonte_fechada.py). O
balde e o barramento vêm das variáveis CARGA_BALDE e CARGA_BARRAMENTO da definição da tarefa carga-mapa-fontes
(carga_mapa/terraform/fontes.tf), o mesmo contêiner das fontes abertas. Quem chama é o fluxo das fontes fechadas
(carga_mapa/fluxos/carga_tce_mg.yaml.tftpl), todo dia, depois do último horário do Mac.

O que acontece, uma fonte por vez:
1- o job pede a trava da fonte ao banco (a_vez). Duas rodadas ao mesmo tempo não gravam em dobro: a que chega depois
   encontra a trava tomada e sai sem gravar nada.
2- o job acha os downloads completos (fonte_fechada.downloads_completos). A pasta com o manifesto incompleto, ou com
   arquivo faltando, nunca é lida, e o motivo sai no resumo.
3- da pasta mais nova para a mais antiga, o job pula a que já entrou inteira (ja_carregado, do leitor da fonte) e
   carrega a que falta, direto no banco, com o usuário restrito, pelo mesmo código da Lambda banco (carregar). O leitor
   compara o arquivo com o que já está gravado e grava só o contrato novo ou diferente. Com --de-novo, só a pasta mais
   nova é lida, e ela é gravada inteira, sem comparar. Todo contrato vai para a tabela comum publicacao, com o nome da
   fonte na linha.
4- com --avisa-atraso, quando o Mac está há dias demais sem entrar no site (fonte_fechada.visita_atrasada, com
   DIAS_SEM_VISITA_NO_EMAIL), o job publica o evento arquivo.atrasado no barramento, e a regra arquivo_atrasado
   (carga_mapa/terraform/alerta.tf) manda o e-mail. A data da visita avisada fica gravada no banco, na chave
   <fonte>.aviso_de_atraso, e por isso cada atraso manda um e-mail só. O atraso não é erro do job: ele termina com o
   código 0, para o contêiner não mandar um segundo e-mail. O pacote velho com a visita em dia não é atraso, porque quem
   decide quando o arquivo muda é quem publica.
A fonte que falha não para a seguinte. No fim, qualquer falha faz o job terminar com o código 1, que vira e-mail pela
regra tarefa_parou_com_erro.

Saída: uma linha de JSON por fonte (carga = gravada, nada_novo, sem_download, manifesto_incompleto ou outra_rodada), e o
número de contratos gravados na linha da rodada em historico_de_execucao_dos_programas_com_custo_e_erro, pelo molde de
contato/jobs/base.py. Nenhum modelo de linguagem é chamado.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import os
import sys
import traceback
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from contato import db, fonte_fechada
from contato.jobs import base

NOME = "carga_fonte_fechada"
TODAS = "todas"
REGIAO = "us-east-1"
_LER = "SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s"
_GUARDAR = ("INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s) "
            "ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor")
_TRAVA = "hashtext(%s::text || ':' || current_schema())"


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


@contextlib.contextmanager
def a_vez(con: db.Conexao, fonte: str) -> Iterator[bool]:
    """A trava da fonte. Devolve True a quem chegou primeiro e False a quem encontrou outra rodada no meio. A trava é da
    conexão, e o banco a solta sozinho quando o contêiner cai."""
    chave = f"{NOME}:{fonte}"
    minha = bool(con.execute(f"SELECT pg_try_advisory_lock({_TRAVA}) AS minha", (chave,)).fetchone()["minha"])
    try:
        yield minha
    finally:
        if minha:
            with contextlib.suppress(db.Error):  # com a conexão caída o banco já soltou, e o erro de dentro é o que sai
                con.execute(f"SELECT pg_advisory_unlock({_TRAVA})", (chave,))


def acha(s3: Any, balde: str, qual: fonte_fechada.FonteFechada,
         origem: str | None = None) -> tuple[list[fonte_fechada.Download], list[dict]]:
    """Os downloads que a rodada vai olhar e as pastas recusadas: todos os completos, do mais novo para o mais antigo, ou
    só o de --origem, que também tem de estar completo."""
    if origem is None:
        return fonte_fechada.downloads_completos(s3, balde, qual)
    outro_balde, _, pasta = origem.removeprefix("s3://").partition("/")
    manifesto = fonte_fechada.manifesto_completo_no_s3(s3, outro_balde, pasta)
    return [fonte_fechada.Download(origem.rstrip("/"), fonte_fechada.dia_da_pasta(origem), manifesto)], []


def carrega(con: db.Conexao, s3: Any, qual: fonte_fechada.FonteFechada, downloads: Sequence[fonte_fechada.Download],
            de_novo: bool = False) -> dict:
    """Grava no banco o que ainda não entrou, pelo leitor da fonte, e devolve as contagens somadas das pastas lidas. A
    mais nova vai primeiro, e a conferência da seguinte é feita depois dela, porque a nova pode já cobrir a antiga."""
    leitor, origens, contagens = qual.modulo(), [], Counter()
    for download in downloads[:1] if de_novo else downloads:
        if not de_novo and leitor.ja_carregado(con, download.dia, download.manifesto):
            continue
        contagens.update(leitor.carregar(download.origem, leitor.DestinoBanco(con), cliente_s3=s3,
                                         so_o_que_mudou=not de_novo))
        origens.append(download.origem)
    return {**contagens, "carga": "gravada", "origens": origens} if origens else {"carga": "nada_novo"}


def _por_extenso(dia: Any, sem_data: str) -> str:
    try:
        return f"{dt.date.fromisoformat(dia):%d/%m/%Y}"
    except (TypeError, ValueError):
        return sem_data


def motivo_do_atraso(visita: Mapping, recusados: Sequence[Mapping]) -> str:
    """Por que a visita está atrasada, pelo que chegou à nuvem, numa linha que cabe no e-mail. As aspas saem porque a
    regra do EventBridge põe o texto dentro de aspas."""
    if recusados:
        motivo = f"a pasta de {recusados[0]['dia']} está incompleta: {recusados[0]['motivo']}"
    elif visita:
        motivo = visita.get("motivo") or "o Mac não entrou no site depois dessa data"
    else:
        motivo = "nenhuma visita do Mac chegou à nuvem"
    return " ".join(str(motivo).replace('"', "").split())[:300]


def avisa_atraso(con: db.Conexao, eventos: Any, barramento: str, qual: fonte_fechada.FonteFechada, visita: Mapping,
                 downloads: Sequence[fonte_fechada.Download], recusados: Sequence[Mapping], dia: dt.date) -> str:
    """Um e-mail por atraso. Devolve no_prazo, ja_avisado ou avisado. A data avisada só é gravada depois que o barramento
    aceita o evento: quando ele recusa, o job falha e a rodada seguinte tenta o aviso de novo."""
    if not fonte_fechada.visita_atrasada(visita.get("ultima_visita"), dia, fonte_fechada.DIAS_SEM_VISITA_NO_EMAIL):
        return "no_prazo"
    chave, ultima_visita = f"{qual.nome}.aviso_de_atraso", _por_extenso(visita.get("ultima_visita"), "nenhuma")
    gravado = con.execute(_LER, (chave,)).fetchone()
    if gravado and gravado["valor"] == ultima_visita:
        return "ja_avisado"
    from carga_mapa import evento  # aqui dentro, porque a imagem da função do banco não leva a pasta carga_mapa

    entrada = evento.entrada_arquivo_atrasado(barramento, {
        "fonte": qual.nome, "descricao": qual.descricao, "visita": ultima_visita,
        "ultimo": _por_extenso(downloads[0].dia if downloads else None, "nenhum"),
        "motivo": motivo_do_atraso(visita, recusados)})
    if evento.publicar(eventos, [entrada])["falhas"]:
        raise RuntimeError(f"o barramento {barramento} recusou o aviso de atraso de {qual.nome}")
    with db.escrever(con):
        con.execute(_GUARDAR, (chave, ultima_visita))
    return "avisado"


def rodada(con: db.Conexao, s3: Any, qual: fonte_fechada.FonteFechada, pedido: argparse.Namespace) -> dict:
    """A conferência de uma fonte, com a trava dela já na mão: acha, carrega o que falta e, quando pedido, avisa o atraso."""
    downloads, recusados = acha(s3, pedido.balde, qual, pedido.origem)
    resumo: dict = {"fonte": qual.nome, "ultimo_download": downloads[0].dia if downloads else None}
    if recusados:
        resumo["recusados"] = recusados
    resumo |= (carrega(con, s3, qual, downloads, pedido.de_novo) if downloads
               else {"carga": "manifesto_incompleto" if recusados else "sem_download"})
    if pedido.avisa_atraso:
        visita = fonte_fechada.visita_no_s3(s3, pedido.balde, qual)
        resumo["ultima_visita"] = visita.get("ultima_visita")
        resumo["aviso"] = avisa_atraso(con, cliente_eventos(), pedido.barramento, qual, visita, downloads, recusados, hoje())
    return resumo


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--fonte", required=True, choices=[*sorted(fonte_fechada.FONTES), TODAS],
                        help="a fonte fechada, ou todas")
    parser.add_argument("--balde", default=os.environ.get("CARGA_BALDE", ""),
                        help="o balde dos downloads (o padrao e a variavel CARGA_BALDE)")
    parser.add_argument("--origem", default=None,
                        help="s3://balde/bruto/<fonte>/dt=AAAA-MM-DD, para carregar uma data certa de uma fonte so")
    parser.add_argument("--de-novo", action="store_true",
                        help="grava a pasta mais nova inteira, sem olhar o progresso e sem comparar com o banco")
    parser.add_argument("--avisa-atraso", action="store_true",
                        help="manda o e-mail de quando o Mac esta ha dias sem entrar no site, um por atraso")
    parser.add_argument("--barramento", default=os.environ.get("CARGA_BARRAMENTO", ""),
                        help="o barramento do aviso (o padrao e a variavel CARGA_BARRAMENTO)")
    pedido, resto = parser.parse_known_args(argv)
    if pedido.origem and (pedido.fonte == TODAS or not pedido.origem.startswith("s3://")
                          or f"/{fonte_fechada.fonte(pedido.fonte).pasta_no_balde()}dt=" not in pedido.origem):
        parser.error("--origem vale para uma fonte so, e tem de ser s3://balde/bruto/<fonte>/dt=AAAA-MM-DD")
    if not pedido.balde and (pedido.avisa_atraso or not pedido.origem):
        parser.error("falta o balde: --balde ou a variavel CARGA_BALDE")
    if pedido.avisa_atraso and not pedido.barramento:
        parser.error("falta o barramento do aviso: --barramento ou a variavel CARGA_BARRAMENTO")
    fontes = list(fonte_fechada.FONTES) if pedido.fonte == TODAS else [pedido.fonte]

    def corpo(cfg, con) -> int:
        s3, contratos, falhas = cliente_s3(), 0, []
        for nome in fontes:
            try:
                with a_vez(con, nome) as minha:
                    resumo = (rodada(con, s3, fonte_fechada.fonte(nome), pedido) if minha
                              else {"fonte": nome, "carga": "outra_rodada"})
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
        descricao="a conferência diária das fontes fechadas no S3 e a carga do que chegou "
                  "(--fonte, --balde, --origem, --de-novo, --avisa-atraso)",
    )


if __name__ == "__main__":
    raise SystemExit(main())
