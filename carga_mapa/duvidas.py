"""As dúvidas da classificação na nuvem: o arquivo que a pessoa baixa e a leitura das respostas dela (13/12/2026).

O passo 5 do desenho aprovado em 13/12/2026 (decisão 987 do registro do Escritório), nas palavras do Ramon: "Passo 5: o
que o modelo não decidir fica como dúvida, o órgão continua na lista (sinalizado como dúvoda), e uma pessoa resolve com
o modelo forte dela." e "isso, e aí uma pessoa vem, pega as dúvidas e joga num modelo forte, dela."

Entrada: a Lambda banco (operações classificacoes.duvidas_abertas e classificacoes.resolver_duvidas) e o bucket da
carga. Este programa não abre o banco. Uma rodada tem duas partes, nesta ordem:

A volta. Cada arquivo .jsonl que a pessoa pôs em PASTA/respostas/ é lido uma vez. As linhas vão para
classificacoes.resolver_duvidas em pedidos de até 500, e no fim a rodada grava o recibo do arquivo em
PASTA/recibos/<nome>.<etag>.json, com a conta e com a linha da tabela como estava antes de cada troca (a resposta do
modelo, que a tabela não guarda depois da troca). O arquivo que já tem recibo é pulado, e por isso rodar de novo não
muda nada. O arquivo regravado com o mesmo nome e outro conteúdo tem outro etag e é lido de novo. O arquivo que a
Lambda banco recusa fica sem recibo, a rodada segue para os outros, e o erro sobe no fim.

A saída. A rodada pede as dúvidas abertas em páginas de 500 e grava lotes de 300 linhas em
PASTA/abertas/dt=AAAA-MM-DD/lote_NN.jsonl, no formato do lote que a pessoa já usou na leitura grande de 12/12/2026,
mais o INDICE.json da pasta do dia e o PASTA/abertas/INDICE.json, que aponta para o dia mais novo. O índice leva a
versão e o texto do critério e diz como responder. A pasta do dia anterior fica onde está.

Três escolhas isoladas aqui, fáceis de trocar, porque as frases do Ramon não as cobrem:
1- o lugar do arquivo é a pasta PASTA do bucket da carga, debaixo de estado/, onde o papel do leitor já grava e lê.
2- a rodada anda uma vez por dia, de carona na função da conferência de prorrogação das 05:15
   (carga_mapa/prorrogacao.py, handler), com a chave CARGA_DUVIDAS_LIGADAS. A entrada handler deste arquivo existe
   para a rodada virar função própria, com relógio próprio, sem mudar o resto.
3- a pessoa entrega a resposta pondo o arquivo em PASTA/respostas/.
Saída: o resumo da rodada, que vai para o log da função.
"""
from __future__ import annotations

import json
import os
from typing import Callable

from carga_mapa import armazem as arm

PASTA = "estado/duvidas_da_classificacao"
TAMANHO_DO_LOTE = 300   # o tamanho dos lotes da leitura grande, que cabem no contexto de um modelo
PAGINA = 500            # o limite da operação classificacoes.duvidas_abertas
TETO_DE_PAGINAS = 40    # 20 mil dúvidas numa rodada. Acima disso o índice sai com "incompleta": true
LOTE_DA_VOLTA = 500     # o limite da operação classificacoes.resolver_duvidas
MARGEM_MS = 780_000     # de carona na função de 900 s, a rodada das dúvidas só usa os primeiros 120 s
COMO_RESPONDER = (
    "Cada linha de lote_NN.jsonl é uma dúvida: id, fonte, produto, termo, orgao, objeto, versao_do_criterio e "
    "resposta_do_modelo (o que o modelo da nuvem achou). Leia o objeto pelo texto_do_criterio deste índice e grave "
    "uma linha por dúvida num arquivo .jsonl, com id e versao_do_criterio copiados da linha do lote, modelo (o nome "
    "do modelo usado), categoria (licenca, modulo, servico_pessoas, curso, coincidencia ou outro) e motivo (até 15 "
    "palavras). Ponha \"duvida\": true só quando o texto inteiro também não decide. Quando a fonte não for pncp, "
    "copie também o campo fonte. O arquivo pronto vai para a pasta pasta_das_respostas deste bucket, e a rodada do "
    "dia seguinte grava as respostas."
)


def chave_do_lote(dia: str, numero: int) -> str:
    return f"{PASTA}/abertas/dt={dia}/lote_{numero:02d}.jsonl"


def chave_do_recibo(chave: str, etag: str) -> str:
    return f"{PASTA}/recibos/{chave.rsplit('/', 1)[-1]}.{etag}.json"


def _jsonl(linhas: list[dict]) -> bytes:
    return "".join(json.dumps(linha, ensure_ascii=False) + "\n" for linha in linhas).encode("utf-8")


def publicar_abertas(pedir: Callable[[dict], dict], armazem, dia: str,
                     tem_tempo: Callable[[], bool] = lambda: True) -> dict:
    """Grava no armazém os lotes das dúvidas abertas de hoje e os dois índices. Devolve a conta."""
    duvidas: list[dict] = []
    total, versao, texto, depois_de, incompleta = 0, None, None, None, False
    for _ in range(TETO_DE_PAGINAS):
        if not tem_tempo():
            incompleta = True
            break
        pedido = {"op": "classificacoes.duvidas_abertas", "limite": PAGINA}
        if depois_de is not None:
            pedido["depois_de"] = depois_de
        pagina = pedir(pedido)
        duvidas.extend(pagina["duvidas"])
        total, versao, texto = pagina["total"], pagina["versao_do_criterio"], pagina["texto_do_criterio"]
        depois_de = pagina.get("proxima")
        if depois_de is None:
            break
    else:
        incompleta = True
    lotes = []
    for inicio in range(0, len(duvidas), TAMANHO_DO_LOTE):
        fatia = duvidas[inicio:inicio + TAMANHO_DO_LOTE]
        chave = chave_do_lote(dia, len(lotes) + 1)
        armazem.gravar(chave, _jsonl(fatia))
        lotes.append({"arquivo": chave, "duvidas": len(fatia)})
    indice = {"dia": dia, "duvidas_abertas_no_banco": total, "duvidas_nos_lotes": len(duvidas), "incompleta": incompleta,
              "lotes": lotes, "versao_do_criterio": versao, "texto_do_criterio": texto,
              "pasta_das_respostas": f"{PASTA}/respostas/", "como_responder": COMO_RESPONDER}
    arm.gravar_json(armazem, f"{PASTA}/abertas/dt={dia}/INDICE.json", indice)
    arm.gravar_json(armazem, f"{PASTA}/abertas/INDICE.json", indice)
    return {"duvidas_abertas_no_banco": total, "duvidas_nos_lotes": len(duvidas), "lotes": len(lotes),
            "incompleta": incompleta, "versao_do_criterio": versao}


def _linhas_da_resposta(conteudo: bytes) -> list[dict]:
    linhas = []
    for numero, texto in enumerate(conteudo.decode("utf-8").splitlines(), start=1):
        if not texto.strip():
            continue
        try:
            linhas.append(json.loads(texto))
        except ValueError as erro:
            raise ValueError(f"linha {numero} nao e JSON ({erro})") from None
    if not linhas:
        raise ValueError("o arquivo de respostas esta vazio")
    return linhas


def ler_respostas(pedir: Callable[[dict], dict], armazem, agora: str,
                  tem_tempo: Callable[[], bool] = lambda: True) -> dict:
    """Lê cada arquivo de respostas que ainda não tem recibo, manda gravar e grava o recibo com as linhas anteriores."""
    resumo: dict = {"arquivos": 0, "ja_lidos": 0, "lidos": 0, "recusados": [], "respostas": 0, "gravadas": 0,
                    "fora_da_tabela": 0, "sem_publicacao": 0, "ficaram_para_depois": 0}
    for chave, etag in sorted(armazem.listar(f"{PASTA}/respostas/")):
        if not chave.endswith(".jsonl"):
            continue
        resumo["arquivos"] += 1
        recibo = chave_do_recibo(chave, etag)
        if armazem.ler(recibo) is not None:
            resumo["ja_lidos"] += 1
            continue
        if not tem_tempo():
            resumo["ficaram_para_depois"] += 1
            continue
        conta = {"arquivo": chave, "etag": etag, "lido_em": agora, "respostas": 0, "gravadas": 0, "fora_da_tabela": 0,
                 "sem_publicacao": 0, "anteriores": []}
        try:
            linhas = _linhas_da_resposta(armazem.ler(chave) or b"")
            for inicio in range(0, len(linhas), LOTE_DA_VOLTA):
                gravado = pedir({"op": "classificacoes.resolver_duvidas",
                                 "respostas": linhas[inicio:inicio + LOTE_DA_VOLTA]})
                conta["respostas"] += gravado["recebidas"]
                for campo in ("gravadas", "fora_da_tabela", "sem_publicacao"):
                    conta[campo] += gravado[campo]
                conta["anteriores"].extend(gravado["anteriores"])
        except Exception as erro:  # noqa: BLE001 - o arquivo recusado não impede os outros, e o erro sobe no fim da rodada
            resumo["recusados"].append({"arquivo": chave, "erro": f"{type(erro).__name__}: {erro}"[:300]})
            continue
        arm.gravar_json(armazem, recibo, conta)
        resumo["lidos"] += 1
        for campo in ("respostas", "gravadas", "fora_da_tabela", "sem_publicacao"):
            resumo[campo] += conta[campo]
    return resumo


class RespostaRecusada(RuntimeError):
    """Um arquivo de respostas ficou sem recibo nesta rodada."""


def rodar(pedir: Callable[[dict], dict], armazem, agora: str,
          tem_tempo: Callable[[], bool] = lambda: True) -> dict:
    """A rodada do dia: primeiro a volta, para a dúvida resolvida já não sair, e depois a saída. agora é a hora de
    Brasília em texto ISO, e o dia da pasta são os 10 primeiros caracteres dela."""
    volta = ler_respostas(pedir, armazem, agora, tem_tempo)
    saida = publicar_abertas(pedir, armazem, agora[:10], tem_tempo)
    return {"volta": volta, "saida": saida}


def conferir_recusas(resumo: dict) -> None:
    """Levanta RespostaRecusada quando a rodada deixou arquivo sem recibo, depois de o resumo já ter ido para o log."""
    recusados = resumo["volta"]["recusados"]
    if recusados:
        raise RespostaRecusada(f"{len(recusados)} arquivo(s) de respostas recusado(s): {recusados[0]['arquivo']}")


def ligada(ambiente: dict | None = None) -> bool:
    """A rodada só anda com a chave CARGA_DUVIDAS_LIGADAS em 1 e com o nome do bucket em CARGA_BALDE."""
    ambiente = os.environ if ambiente is None else ambiente
    return ambiente.get("CARGA_DUVIDAS_LIGADAS") == "1" and bool(ambiente.get("CARGA_BALDE"))


def agora_em_texto(agora) -> str:
    """A hora de Brasília do leitor em texto ISO com o fuso, como a tabela guarda."""
    return agora.replace(tzinfo=None).isoformat(timespec="seconds") + "-03:00"


def handler(evento_aws: object = None, contexto: object = None) -> dict:
    """A entrada para a rodada virar função própria. Precisa das variáveis CARGA_FUNCAO_BANCO e CARGA_BALDE."""
    import boto3  # só existe na nuvem e na imagem

    from carga_mapa import evento, publicacao

    funcao, balde = os.environ.get("CARGA_FUNCAO_BANCO", ""), os.environ.get("CARGA_BALDE", "")
    if not funcao or not balde:
        raise RuntimeError("faltam as variaveis CARGA_FUNCAO_BANCO e CARGA_BALDE")
    banco = publicacao.BancoLambda(boto3.client("lambda"), funcao)
    resumo = rodar(banco._pedir, arm.ArmazemS3(balde), agora_em_texto(evento.agora_brasilia()))  # noqa: SLF001
    print(json.dumps({"rodada": "duvidas_da_classificacao", **resumo}, ensure_ascii=False), flush=True)
    conferir_recusas(resumo)
    return resumo
