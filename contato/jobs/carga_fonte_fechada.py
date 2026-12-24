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
5- depois de cada fonte, com a carga boa ou com a falha, o job grava em s3://<balde>/bruto/<fonte>/carga.json o
   resultado de cada pasta (gravada, com os contratos novos e mudados, ou falhou, com o erro), pela permissão de gravar
   em bruto/ que o papel da tarefa já tem. O Mac lê esse arquivo para trocar o aviso do arquivo novo pelo resultado
   (contato/aviso_do_arquivo_novo.py, 17/12/2026). A gravação que falha fica no resumo e não derruba a carga, e o aviso
   do Mac mostra "não rodou".
6- com --avisa-atraso, a pasta nova que falhou na carga, ou que só entrou numa noite depois da primeira noite em que ela
   já estava inteira no S3, manda um e-mail pela mesma regra arquivo_atrasado, um por pasta e por caso, com a chave
   <fonte>.aviso_da_carga no banco.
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
HORA_DA_CARGA = 21          # a rodada da noite (hora_fontes_fechadas_utc, em carga_mapa/terraform/variables.tf, menos 3)
PASTAS_NO_RESULTADO = 30    # as pastas mais novas que o carga.json guarda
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
    mais nova vai primeiro, e a conferência da seguinte é feita depois dela, porque a nova pode já cobrir a antiga.

    O contrato que a fonte só cita em aditivo (o passo gravar_aditivos_sem_contrato do leitor, quando ele tem) roda toda
    noite. O carregar já faz esse passo no fim. Na noite em que nenhuma pasta precisou de carga, ele roda sozinho, com a
    pasta mais nova, porque a pasta que entrou antes do passo existir, ou o contrato que só começa a contar por um
    aditivo novo, não esperam o próximo arquivo do site."""
    leitor, origens, contagens = qual.modulo(), [], Counter()
    for download in downloads[:1] if de_novo else downloads:
        if not de_novo and leitor.ja_carregado(con, download.dia, download.manifesto):
            continue
        contagens.update(leitor.carregar(download.origem, leitor.DestinoBanco(con), cliente_s3=s3,
                                         so_o_que_mudou=not de_novo))
        origens.append(download.origem)
    if origens:
        return {**contagens, "carga": "gravada", "origens": origens}
    so_os_aditivos = getattr(leitor, "gravar_aditivos_sem_contrato", None)
    if so_os_aditivos is None or not downloads:
        return {"carga": "nada_novo"}
    passo = so_os_aditivos(downloads[0].origem, leitor.DestinoBanco(con), cliente_s3=s3, so_o_que_mudou=True)
    return {"carga": "nada_novo", "aditivos_sem_contrato": {campo: valor for campo, valor in passo.items()
                                                            if campo != "segundos"}}


def _por_extenso(dia: Any, sem_data: str) -> str:
    try:
        return f"{dt.date.fromisoformat(dia):%d/%m/%Y}"
    except (TypeError, ValueError):
        return sem_data


def _uma_linha(texto: Any, maximo: int = 300) -> str:
    """O texto numa linha que cabe no e-mail. As aspas saem porque a regra do EventBridge põe o texto dentro de aspas."""
    return " ".join(str(texto).replace('"', "").split())[:maximo]


def motivo_do_atraso(visita: Mapping, recusados: Sequence[Mapping]) -> str:
    """Por que a visita está atrasada, pelo que chegou à nuvem, numa linha que cabe no e-mail. As aspas saem porque a
    regra do EventBridge põe o texto dentro de aspas."""
    if recusados:
        motivo = f"a pasta de {recusados[0]['dia']} está incompleta: {recusados[0]['motivo']}"
    elif visita:
        motivo = visita.get("motivo") or "o Mac não entrou no site depois dessa data"
    else:
        motivo = "nenhuma visita do Mac chegou à nuvem"
    return _uma_linha(motivo)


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
    _publica(eventos, barramento, qual, visita, downloads, assunto="o Mac está há dias sem entrar no site.",
             motivo=motivo_do_atraso(visita, recusados), o_que_fazer=(
                 "quando o motivo é o teste de robô do site, resolver o quadro na aba parada do Safari do Mac. Quando "
                 "a caixa do teste abriu vazia, nada: o Mac abre o site de novo na primeira rodada do dia seguinte. Nos "
                 "outros casos, deixar o Mac ligado com o Safari aberto e ler o log da tarefa, em ~/sistemas/venda/logs/."))
    with db.escrever(con):
        con.execute(_GUARDAR, (chave, ultima_visita))
    return "avisado"


def _publica(eventos: Any, barramento: str, qual: fonte_fechada.FonteFechada, visita: Mapping,
             downloads: Sequence[fonte_fechada.Download], assunto: str, motivo: str, o_que_fazer: str) -> None:
    """O evento arquivo.atrasado, que a regra do barramento manda por e-mail. Todo campo do texto vai em todo evento."""
    from carga_mapa import evento  # aqui dentro, porque a imagem da função do banco não leva a pasta carga_mapa

    entrada = evento.entrada_arquivo_atrasado(barramento, {
        "fonte": qual.nome, "descricao": qual.descricao, "assunto": assunto,
        "visita": _por_extenso(visita.get("ultima_visita"), "nenhuma"),
        "ultimo": _por_extenso(downloads[0].dia if downloads else None, "nenhum"),
        "motivo": _uma_linha(motivo), "o_que_fazer": o_que_fazer})
    if evento.publicar(eventos, [entrada])["falhas"]:
        raise RuntimeError(f"o barramento {barramento} recusou o aviso de {qual.nome}")


def primeira_noite(chegou_em: dt.datetime | None) -> dt.date | None:
    """A primeira rodada da noite depois de a pasta chegar inteira ao S3: a do mesmo dia, quando ela chegou antes das
    21:00 de Brasília, e a do dia seguinte, quando chegou depois. None quando o S3 não deu a hora."""
    if chegou_em is None:
        return None
    local = chegou_em.astimezone(db.FUSO)
    return local.date() + dt.timedelta(days=int(local.hour >= HORA_DA_CARGA))


def avisa_a_carga(con: db.Conexao, eventos: Any, barramento: str, qual: fonte_fechada.FonteFechada, visita: Mapping,
                  downloads: Sequence[fonte_fechada.Download], nova: fonte_fechada.Download, caso: str,
                  erro: str = "") -> str:
    """O e-mail da pasta nova que falhou na carga (caso falhou) ou que entrou depois da primeira noite (caso atrasou),
    um por pasta e por caso. Devolve avisado ou ja_avisado."""
    chave, valor = f"{qual.nome}.aviso_da_carga", f"{nova.dia}:{caso}"
    gravado = con.execute(_LER, (chave,)).fetchone()
    if gravado and gravado["valor"] == valor:
        return "ja_avisado"
    pasta = _por_extenso(nova.dia, nova.dia)
    if caso == "falhou":
        assunto, motivo = "a carga do arquivo novo falhou.", f"a pasta de {pasta} não entrou: {erro}"
        o_que_fazer = ("ler o log da tarefa carga-mapa-fontes no CloudWatch. A carga tenta de novo na noite seguinte, e o "
                       "aviso do arquivo novo no chat do Escritório mostra o mesmo resultado.")
    else:
        assunto = "o arquivo novo não entrou na carga da noite em que chegou."
        motivo = (f"a pasta de {pasta} estava inteira no S3 antes da carga de "
                  f"{_por_extenso(str(primeira_noite(nova.chegou_em)), 'outra noite')}, e só entrou na carga de hoje, "
                  f"{_por_extenso(str(hoje()), 'hoje')}: a carga das noites do meio não rodou ou falhou.")
        o_que_fazer = ("conferir se o fluxo das fontes fechadas rodou nessas noites, pelo histórico do job "
                       f"{NOME} na tabela historico_de_execucao_dos_programas_com_custo_e_erro.")
    _publica(eventos, barramento, qual, visita, downloads, assunto, motivo, o_que_fazer)
    with db.escrever(con):
        con.execute(_GUARDAR, (chave, valor))
    return "avisado"


def grava_o_resultado(s3: Any, balde: str, qual: fonte_fechada.FonteFechada, resumo: Mapping,
                      nova: fonte_fechada.Download | None, erro: str = "") -> str:
    """Grava o carga.json da fonte, com o resultado das pastas desta rodada somado ao das rodadas anteriores, e devolve
    gravado ou o motivo da falha. A falha não derruba a rodada, porque a carga já aconteceu."""
    quando = db.agora_iso()
    try:
        anterior = fonte_fechada.carga_no_s3(s3, balde, qual)
        pastas = dict(anterior.get("pastas") or {}) if isinstance(anterior.get("pastas"), dict) else {}
        origens = list(resumo.get("origens", []))
        for origem in origens:
            pastas[fonte_fechada.dia_da_pasta(origem)] = {
                "carga": "gravada", "quando": quando, "pastas_na_mesma_carga": len(origens),
                **{campo: int(resumo.get(campo, 0)) for campo in ("contratos", "contratos_novos", "contratos_mudados")}}
        if erro and nova is not None:
            pastas[nova.dia] = {"carga": "falhou", "quando": quando, "erro": _uma_linha(erro)}
        corpo = {"fonte": qual.nome, "rodou_em": quando, "carga": "falhou" if erro else resumo.get("carga"),
                 "ultimo_download": resumo.get("ultimo_download"), "erro": _uma_linha(erro) if erro else None,
                 "pastas": dict(sorted(pastas.items())[-PASTAS_NO_RESULTADO:])}
        s3.put_object(Bucket=balde, Key=qual.pasta_no_balde() + fonte_fechada.CARGA, ContentType="application/json",
                      Body=json.dumps(corpo, ensure_ascii=False, indent=1).encode("utf-8"))
    except Exception as falha:  # noqa: BLE001  (o resultado que não subiu vira "não rodou" no aviso do Mac)
        return f"falhou: {_uma_linha(falha, 200)}"
    return "gravado"


def rodada(con: db.Conexao, s3: Any, qual: fonte_fechada.FonteFechada, pedido: argparse.Namespace) -> dict:
    """A conferência de uma fonte, com a trava dela já na mão: acha, carrega o que falta, grava o resultado no
    carga.json e, quando pedido, avisa o atraso e a carga que falhou ou que atrasou."""
    downloads, recusados = acha(s3, pedido.balde, qual, pedido.origem)
    balde = pedido.balde or str(pedido.origem).removeprefix("s3://").partition("/")[0]
    resumo: dict = {"fonte": qual.nome, "ultimo_download": downloads[0].dia if downloads else None}
    if recusados:
        resumo["recusados"] = recusados
    # A pasta mais nova que ainda não entrou é a que o aviso do arquivo novo do Mac espera.
    nova = (downloads[0] if downloads and not pedido.de_novo
            and not qual.modulo().ja_carregado(con, downloads[0].dia, downloads[0].manifesto) else None)
    try:
        resumo |= (carrega(con, s3, qual, downloads, pedido.de_novo) if downloads
                   else {"carga": "manifesto_incompleto" if recusados else "sem_download"})
    except Exception as erro:
        texto = f"{type(erro).__name__}: {erro}"
        resumo["resultado_no_s3"] = grava_o_resultado(s3, balde, qual, resumo, nova, texto)
        if pedido.avisa_atraso and nova is not None:
            with contextlib.suppress(Exception):  # o erro da carga é o que sai, e o contêiner também manda o dele
                avisa_a_carga(con, cliente_eventos(), pedido.barramento, qual,
                              fonte_fechada.visita_no_s3(s3, balde, qual), downloads, nova, "falhou", texto)
        raise
    resumo["resultado_no_s3"] = grava_o_resultado(s3, balde, qual, resumo, nova)
    if pedido.avisa_atraso:
        visita, eventos = fonte_fechada.visita_no_s3(s3, pedido.balde, qual), cliente_eventos()
        resumo["ultima_visita"] = visita.get("ultima_visita")
        resumo["aviso"] = avisa_atraso(con, eventos, pedido.barramento, qual, visita, downloads, recusados, hoje())
        noite = primeira_noite(nova.chegou_em) if nova is not None else None
        if noite is not None and noite < hoje() and nova.origem in resumo.get("origens", []):
            resumo["aviso_da_carga"] = avisa_a_carga(con, eventos, pedido.barramento, qual, visita, downloads, nova,
                                                     "atrasou")
    return resumo


def _linhas(resumo: Mapping) -> tuple[int, int]:
    """As linhas lidas e gravadas de uma fonte (colunas da linha da rodada, item 0.1.18), somados os contratos e os termos deles. Lida é
    a linha do arquivo que foi comparada com o banco ou gravada. A noite sem arquivo novo só conta o passo dos aditivos."""
    def soma(*campos: str) -> int:
        return sum(int(resumo.get(campo) or 0) + int((resumo.get("aditivos_sem_contrato") or {}).get(campo) or 0) for campo in campos)

    gravadas = soma("contratos", "termos", "termos_com_outra_chave", "contratos_sem_o_original")
    return gravadas + soma("contratos_iguais", "termos_iguais"), gravadas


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
        s3, contratos, lidas, gravadas, falhas = cliente_s3(), 0, 0, 0, []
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
            da_fonte = _linhas(resumo)
            lidas, gravadas = lidas + da_fonte[0], gravadas + da_fonte[1]
            print(f"[{NOME}] {cfg.instancia}: {json.dumps(resumo, ensure_ascii=False, sort_keys=True)}", flush=True)
        if falhas:
            raise RuntimeError("a carga falhou em " + ", ".join(falhas))
        return base.Itens(contratos, lidas=lidas, gravadas=gravadas)

    return base.executar(
        NOME, corpo, resto,
        descricao="a conferência diária das fontes fechadas no S3 e a carga do que chegou "
                  "(--fonte, --balde, --origem, --de-novo, --avisa-atraso)",
    )


if __name__ == "__main__":
    raise SystemExit(main())
