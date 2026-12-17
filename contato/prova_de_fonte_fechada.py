"""A prova de uma fonte fechada na nuvem: um contrato seguido do arquivo do Mac até a lista alvo (16/12/2026).

    python -m contato.prova_de_fonte_fechada --fonte tce_mg --pasta ~/sistemas/venda/tce_mg/dt=AAAA-MM-DD

Entrada: o nome da fonte (contato/fonte_fechada.py) e a pasta do download, que o Mac já enviou e a nuvem já carregou.
Com --contrato a prova segue o contrato daquela chave, e sem ele o programa escolhe um.
O que acontece, elo por elo, sem gravar nada em lugar nenhum:
1- o arquivo chegou ao S3: cada arquivo do manifesto, e o próprio manifesto.json, tem no S3 o tamanho e o hash do Mac.
2- a nuvem carregou: o progresso da fonte tem a data da pasta, e a rodada que terminou de gravar esse progresso está em
   historico_de_execucao_dos_programas_com_custo_e_erro, com o job carga_fonte_fechada e o estado ok.
3- o contrato está na tabela comum publicacao, com o nome da fonte, e o objeto, as datas e o valor são os do arquivo do
   Mac. O contrato que o programa escolhe é um que aquela rodada gravou. O de --contrato pode ter entrado antes, porque a
   carga não regrava o contrato que veio igual.
4- o contrato explica a situação do órgão num produto do catálogo (situacao_do_orgao.consultar).
5- o órgão está na lista alvo com aquele produto (situacao_do_orgao.orgaos_com_potencial, a operação que a rodada da
   planilha chama).
Quando o programa escolhe, ele tenta até CANDIDATOS contratos potenciais, que são os que citam um produto do catálogo
(a tabela contrato_potencial), primeiro os que entraram na base pela primeira vez naquela rodada, e por último os que a
leitura deu como fora do produto. Nem todo contrato potencial chega à lista: o repetido de outra fonte e o do órgão que
já tem o produto também ficam de fora dela. O que não chega sai em tentados, com o motivo, e o programa tenta o
seguinte. O contrato que está diferente do arquivo, no elo 3, encerra a prova na hora. O contrato que só veio em aditivo
(contato/termo_do_contrato.py) não entra na escolha, porque o arquivo não tem o contrato original para o elo 3 comparar.
Saída: uma linha por elo e um JSON com os fatos. O código é 0 com a cadeia inteira e 1 no primeiro elo que falta, ou
quando a função do banco ou o S3 não responde, com uma frase diferente para cada caso.

O S3 e a função do banco são chamados com o perfil agentes, só para ler.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from contato import db, envio_de_fonte_fechada, fonte_fechada, situacao, termo_do_contrato
from contato.envio_de_fonte_fechada import PERFIL, S3PeloAws
from contato.jobs.carga_fonte_fechada import NOME as JOB
from contato.tce_mg import DestinoLambda

CANDIDATOS = 40
_FIM_DA_VIGENCIA = "GREATEST(p.vigencia_fim, p.fim_da_vigencia_no_contrato, p.fim_da_vigencia_nos_aditivos)"
# Só a ordem das tentativas. Quem decide se o contrato conta é a consulta da situação, que custa segundos por órgão.
_LIDO_COMO_FORA = ("EXISTS (SELECT 1 FROM classificacao_do_contrato_potencial c WHERE c.fonte = m.fonte "
                   "AND c.chave_origem = m.chave_origem AND c.produto = m.produto AND c.classificacao = 'fora' "
                   "AND c.em_duvida = 0)")


class EloFaltando(RuntimeError):
    """Um elo da cadeia não foi achado. O texto diz qual e por quê."""


def _texto(valor: str) -> str:
    """O valor como texto de SQL, porque a operação consulta.ler recebe a consulta pronta, sem parâmetros."""
    return "'" + str(valor).replace("'", "''") + "'"


def _ler(banco: Any, sql: str) -> list[dict]:
    resposta = banco.pedir("consulta.ler", {"sql": sql})
    return [dict(zip(resposta["colunas"], linha)) for linha in resposta["linhas"]]


def arquivo_no_s3(qual: fonte_fechada.FonteFechada, pasta: Path, s3: Any) -> dict:
    """Elo 1. Cada arquivo da pasta, conferido no disco e depois no S3, pelo tamanho e pelo hash."""
    lugar = qual.pasta_no_balde(fonte_fechada.dia_da_pasta(pasta.name))
    arquivos = envio_de_fonte_fechada.confere_no_disco(pasta)
    no_s3 = s3.tamanhos(lugar)
    for arquivo in arquivos:
        if lugar + arquivo["nome"] not in no_s3:
            raise EloFaltando(f"o arquivo não chegou ao S3: {arquivo['nome']} não está em s3://{s3.balde}/{lugar}")
        tamanho, sha256 = s3.tamanho_e_hash(lugar + arquivo["nome"])
        if not sha256:
            raise EloFaltando(f"{arquivo['nome']} está no S3 sem o hash, porque não subiu pelo envio, e não dá para "
                              f"conferir se ele é o do Mac. Envie a pasta com contato.envio_de_fonte_fechada e tente de novo")
        if (tamanho, sha256) != (arquivo["bytes"], arquivo["sha256"]):
            raise EloFaltando(f"{arquivo['nome']} no S3 não é o do Mac: {tamanho} bytes de {arquivo['bytes']}, e o hash é "
                              + ("o mesmo" if sha256 == arquivo["sha256"] else "outro"))
    return {"origem": f"s3://{s3.balde}/{lugar.rstrip('/')}", "arquivos": len(arquivos),
            "bytes": sum(arquivo["bytes"] for arquivo in arquivos)}


def rodada_que_carregou(banco: Any, qual: fonte_fechada.FonteFechada, dia: str) -> dict:
    """Elo 2. A rodada da nuvem que terminou de gravar o progresso daquela data, com o registro dela. Ela pode ter
    continuado uma que parou no meio, e por isso só a última linha do progresso tem de caber no horário dela."""
    (progresso,) = _ler(banco, "SELECT COUNT(*) AS linhas, MAX(lido_em) AS ultima "
                               "FROM progresso_da_leitura_por_data_e_fonte "
                               f"WHERE fonte = {_texto(qual.nome)} AND dia = {_texto(dia)}")
    if not progresso["linhas"]:
        raise EloFaltando(f"o progresso da fonte não tem a data {dia}: a nuvem ainda não carregou esse arquivo, ou uma "
                          "pasta mais nova já trouxe os mesmos anos")
    rodadas = _ler(banco, "SELECT run_id, versao, inicio, fim, itens "
                          "FROM historico_de_execucao_dos_programas_com_custo_e_erro "
                          f"WHERE job = {_texto(JOB)} AND estado = 'ok' AND inicio <= {_texto(progresso['ultima'])} "
                          f"AND fim >= {_texto(progresso['ultima'])} ORDER BY id DESC LIMIT 1")
    if not rodadas:
        raise EloFaltando(f"o arquivo de {dia} está na base, gravado até {progresso['ultima']}, e nenhuma rodada ok de "
                          f"{JOB} cobre esse horário")
    return {**rodadas[0], "linhas_do_progresso": progresso["linhas"]}


def candidatos(banco: Any, qual: fonte_fechada.FonteFechada, inicio: str, contrato: str | None = None) -> list[dict]:
    """Os contratos potenciais da fonte, de produto vendido ao tipo do órgão e com o contrato original no arquivo. Sem
    contrato, só os gravados desde o início da rodada que já venceram ou vencem em até 120 dias, que são os que põem o
    órgão na lista alvo."""
    pares = ", ".join(f"({_texto(produto)}, {_texto(tipo)})" for produto, tipo in situacao.pares_vendidos())
    vence_ate = dt.datetime.now(db.FUSO).date() + dt.timedelta(days=situacao.DIAS_PARA_VENCER)
    corte = (f"p.chave_origem = {_texto(contrato)}" if contrato else
             f"p.atualizado_em >= {_texto(inicio)} AND {_FIM_DA_VIGENCIA} <= {_texto(vence_ate.isoformat())}")
    return _ler(banco, "SELECT p.chave_origem, m.produto, o.cnpj, o.razao AS orgao, p.ibge, p.ano_do_exercicio, "
                       "p.objeto, p.assinada_em, p.vigencia_inicio, p.vigencia_fim, p.valor_final, p.lido_em "
                       "FROM contrato_potencial m "
                       "JOIN publicacao p ON p.fonte = m.fonte AND p.chave_origem = m.chave_origem "
                       "JOIN orgao o ON o.cnpj = p.cnpj_orgao "
                       f"WHERE m.fonte = {_texto(qual.nome)} AND p.etapa = 'contrato' "
                       f"AND p.tipo IS DISTINCT FROM {_texto(termo_do_contrato.SEM_O_ORIGINAL)} "
                       f"AND (m.produto, o.tipo) IN (VALUES {pares}) AND {corte} "
                       f"ORDER BY {_LIDO_COMO_FORA}, (p.lido_em >= {_texto(inicio)}) DESC, {_FIM_DA_VIGENCIA} DESC, "
                       f"p.chave_origem, m.produto LIMIT {CANDIDATOS}")


def _coluna_na_lista(linha: dict, fonte: str, chave: str) -> str | None:
    """Em qual coluna da lista alvo o contrato põe o produto do órgão: a da situação que ele define, ou em_duvida."""
    if not linha["ainda_nao_tem"]:
        return None
    for item in linha["evidencia"]:
        if (item["fonte"], item["chave_origem"], item["situacao"]) == (fonte, chave, linha["situacao"]):
            return linha["situacao"]
    return "em_duvida" if any((item["fonte"], item["chave_origem"]) == (fonte, chave)
                              for item in linha["contrato_em_duvida"]) else None


def igual_ao_arquivo(qual: fonte_fechada.FonteFechada, pasta: Path, candidato: dict) -> dict:
    """Elo 3. O contrato como o arquivo do Mac traz, depois de conferir que a tabela comum diz a mesma coisa."""
    chave = candidato["chave_origem"]
    no_arquivo = qual.modulo().contrato_no_arquivo(str(pasta), candidato)
    if no_arquivo is None:
        raise EloFaltando(f"o contrato {chave} está na tabela comum e não está no arquivo do Mac")
    diferentes = [campo for campo, valor in no_arquivo.items() if candidato[campo] != valor]
    if diferentes:
        raise EloFaltando(f"a tabela comum e o arquivo do Mac não dizem a mesma coisa do contrato {chave} em: "
                          + ", ".join(diferentes))
    return no_arquivo


def na_lista_alvo(banco: Any, qual: fonte_fechada.FonteFechada, candidato: dict) -> dict:
    """Os elos 4 e 5: o contrato na situação do órgão, e o órgão na lista alvo com o produto na mesma coluna."""
    chave, produto, cnpj = candidato["chave_origem"], candidato["produto"], candidato["cnpj"]
    linhas = banco.pedir("situacao_do_orgao.consultar", {"cnpj": cnpj, "produto": produto})["linhas"]
    coluna = _coluna_na_lista(linhas[0], qual.nome, chave) if linhas else None
    if coluna is None:
        raise EloFaltando(f"ele não explica a situação do órgão em {produto}: "
                          + (linhas[0]["situacao"] if linhas else "o órgão não aparece na consulta"))
    pagina = banco.pedir("situacao_do_orgao.orgaos_com_potencial", {"depois_de": cnpj[:-1], "limite": 1})
    na_lista = next((orgao for orgao in pagina["orgaos"] if orgao["cnpj_do_orgao"] == cnpj), None)
    if na_lista is None or produto not in na_lista["ainda_nao_tem"] or produto not in na_lista[coluna]:
        raise EloFaltando(f"o órgão não está na lista alvo com {produto} em {coluna}")
    return {"cnpj_do_orgao": cnpj, "orgao": na_lista["orgao"], "municipio": na_lista["municipio"], "uf": na_lista["uf"],
            "situacao": linhas[0]["situacao"], "coluna_na_lista_alvo": coluna}


def prova(fonte: str, pasta: Path, s3: Any, banco: Any, contrato: str | None = None,
          diz: Callable[[str], None] = print) -> dict:
    """A cadeia inteira. Devolve os fatos, ou levanta EloFaltando no primeiro elo que não foi achado."""
    qual, pasta = fonte_fechada.fonte(fonte), Path(pasta).expanduser()
    dia = fonte_fechada.dia_da_pasta(pasta.name)
    arquivo = arquivo_no_s3(qual, pasta, s3)
    diz(f"1. O arquivo chegou ao S3: {arquivo['arquivos']} arquivos com o tamanho e o hash do Mac, em {arquivo['origem']}")
    rodada = rodada_que_carregou(banco, qual, dia)
    diz(f"2. A nuvem carregou: a rodada {rodada['run_id']} terminou a data {dia}, de {rodada['inicio']} a {rodada['fim']}, "
        f"e gravou {rodada['itens']} contratos novos ou mudados")
    achados = candidatos(banco, qual, rodada["inicio"], contrato)
    if not achados:
        raise EloFaltando((f"o contrato {contrato} não está na tabela comum com a fonte {fonte}" if contrato else
                           f"nenhum contrato que a rodada gravou está na tabela comum com a fonte {fonte}")
                          + ", citando um produto vendido ao tipo do órgão, com o contrato original")
    tentados: list[dict] = []
    for candidato in achados:
        do_arquivo = igual_ao_arquivo(qual, pasta, candidato)
        chave, produto = candidato["chave_origem"], candidato["produto"]
        try:
            na_lista = na_lista_alvo(banco, qual, candidato)
        except EloFaltando as motivo:
            tentados.append({"contrato": chave, "produto": produto, "motivo": str(motivo)})
            continue
        novo = candidato["lido_em"] >= rodada["inicio"]
        diz(f"3. O contrato {chave} está na tabela comum com a fonte {fonte}, igual ao do arquivo, e "
            + ("entrou pela primeira vez nessa rodada" if novo else "já estava na base antes dela")
            + f": {do_arquivo['objeto'][:120]}")
        diz(f"4. Ele explica a situação de {na_lista['orgao']} em {produto}: {na_lista['situacao']}")
        diz(f"5. {na_lista['orgao']} está na lista alvo, com {produto} em {na_lista['coluna_na_lista_alvo']}")
        return {"fonte": fonte, "dia": dia, "arquivo": arquivo, "rodada": rodada, "tentados": tentados,
                "contrato": {"chave_origem": chave, "produto": produto, **do_arquivo, **na_lista, "entrou_nesta_rodada": novo}}
    raise EloFaltando(f"nenhum dos {len(tentados)} contratos tentados chegou à lista alvo:\n" + "\n".join(
        f"- {tentado['contrato']} ({tentado['produto']}): {tentado['motivo']}" for tentado in tentados))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m contato.prova_de_fonte_fechada", description=__doc__.splitlines()[0])
    p.add_argument("--fonte", required=True, choices=sorted(fonte_fechada.FONTES))
    p.add_argument("--pasta", required=True, type=Path, help="a pasta dt=AAAA-MM-DD do download, no Mac")
    p.add_argument("--contrato", help="a chave do contrato na fonte, para seguir um contrato certo")
    p.add_argument("--balde", default=fonte_fechada.BALDE)
    p.add_argument("--perfil", default=PERFIL, help="o perfil do programa aws")
    a = p.parse_args(argv)
    try:
        fatos = prova(a.fonte, a.pasta, S3PeloAws(a.balde, a.perfil), DestinoLambda(a.perfil), a.contrato)
    except EloFaltando as erro:
        print(f"A cadeia parou aqui: {erro}")
        return 1
    except (RuntimeError, ValueError, OSError) as erro:  # a pasta, o S3 (EnvioFalhou) ou a função do banco
        print(f"A prova não terminou, e o que falta da cadeia não foi conferido: {erro}")
        return 1
    print(json.dumps(fatos, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
