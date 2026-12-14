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
Lambda banco recusa fica sem recibo fechado, a rodada segue para os outros, e o erro sobe no fim.
O arquivo com mais de 500 linhas vai em mais de um pedido (13/12/2026). Antes do primeiro pedido a rodada confere que
nenhum id se repete no arquivo inteiro. Depois de cada pedido gravado ela regrava o recibo com "parcial": true, com
quantas linhas já entraram e com as linhas anteriores delas. Se um pedido seguinte falha, a rodada do dia seguinte
continua da linha onde parou, sem mandar de novo o que já entrou, e o recibo só perde o "parcial" quando o arquivo
inteiro entrou. Assim a resposta anterior do modelo nunca se perde e nenhum arquivo fica pela metade sem aviso.

A saída. A rodada pede as dúvidas abertas em páginas de 500 e grava lotes de 300 linhas em
PASTA/abertas/dt=AAAA-MM-DD/lote_NN.jsonl, no formato do lote que a pessoa já usou na leitura grande de 12/12/2026,
mais o INDICE.json da pasta do dia e o PASTA/abertas/INDICE.json, que aponta para o dia mais novo. O índice leva a
versão e o texto do critério e diz como responder. A pasta do dia anterior fica onde está. No fim a rodada lista a
pasta do dia e conta os lotes que estão lá de verdade. Com dúvida aberta no banco e nenhum lote na pasta, a rodada
termina com erro (DuvidasSemArquivo), e o alarme da função avisa por e-mail.

A planilha (14/12/2026, decisão do Ramon às 09:01: "Quero link com arquivo xlsx no Google Sheets, em que é possível
digitar a classificação em uma linha na planilha."). A planilha do Google de CARGA_PLANILHA_DAS_DUVIDAS é onde a pessoa
responde, e a conversa com ela mora em carga_mapa/planilha_das_duvidas.py. Entrada: a aba "Dúvidas abertas", com uma
linha por dúvida e as colunas "Sua classificação" e "Motivo" para a pessoa. O que acontece, nesta ordem, depois da
volta por arquivo: a rodada lê as linhas preenchidas, grava cada uma pela mesma operação da volta por arquivo
(classificacoes.resolver_duvidas, com o modelo "pessoa" e o recibo em PASTA/recibos/planilha_<hora>.json), acrescenta
as gravadas na aba "Respondidas" com a data, e regrava a aba das abertas só com o que continua aberto. "continua
dúvida" grava a linha com duvida verdadeira. A linha com valor fora da lista não é gravada, continua na aba com o que
a pessoa digitou e entra em fora_da_lista e nos avisos do resumo. Saída: o campo planilha do resumo. Sem o parâmetro
da chave no cofre, ou com a planilha sem responder, a rodada não falha: ela segue com os lotes e os arquivos, e o
motivo vai para os avisos do resumo.

O e-mail (13/12/2026, palavras do Ramon às 18:42:21: "faz as dúvidas chegarem para a pessoa por e-mail"). Entrada: a
contagem das dúvidas abertas e o tópico do SNS de CARGA_TOPICO_DAS_DUVIDAS (carga_mapa/terraform/duvidas.tf). O que
acontece: com dúvida aberta e a aba das abertas regravada nesta rodada, a rodada publica no tópico uma mensagem curta,
com quantas dúvidas esperam a pessoa, o link da planilha e duas frases de como responder. Sem dúvida aberta, ou com a
planilha sem atualizar, não sai e-mail, e o motivo fica no campo aviso. Saída: o e-mail para quem assina o tópico, e
o campo aviso no resumo da saída. Responder ao e-mail não grava nada. O envio que falha entra no resumo e sobe como
AvisoNaoEnviado no fim da rodada, para o alarme da função avisar.

Quem chega aqui (13/12/2026): só a dúvida que o modelo forte já leu e também devolveu como dúvida (a segunda leitura,
em carga_mapa/leitura_do_modelo.py). A que ainda espera o modelo forte não sai no lote nem na planilha, e a contagem
dela vai no índice (duvidas_que_ainda_esperam_o_modelo_forte).

Três escolhas isoladas aqui, fáceis de trocar, porque as frases do Ramon não as cobrem:
1- o lugar do arquivo é a pasta PASTA do bucket da carga, debaixo de estado/, onde o papel do leitor já grava e lê.
2- a rodada anda uma vez por dia, de carona na função da conferência de prorrogação das 08:45
   (carga_mapa/prorrogacao.py, handler), com a chave CARGA_DUVIDAS_LIGADAS. A entrada handler deste arquivo existe
   para a rodada virar função própria, com relógio próprio, sem mudar o resto.
3- a pessoa responde na planilha, e o arquivo posto em PASTA/respostas/ continua aceito.
Saída: o resumo da rodada, que vai para o log da função.
"""
from __future__ import annotations

import json
import os
from typing import Callable

from carga_mapa import armazem as arm
from carga_mapa import planilha_das_duvidas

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
    "dia seguinte grava as respostas. Depois disso: a dúvida respondida sai dos lotes. A dúvida que você devolver "
    "com \"duvida\": true também sai dos lotes e não volta para você todo dia. O órgão dela continua na lista alvo, "
    "sinalizado como dúvida, até alguém gravar outra resposta com o mesmo id num arquivo de respostas."
)


def texto_do_aviso(total: int, link: str) -> tuple[str, str]:
    """O assunto e o corpo do e-mail das dúvidas: quantas esperam a pessoa, o link da planilha e como responder."""
    esperam = "1 dúvida da classificação dos contratos espera" if total == 1 else (
        f"{total} dúvidas da classificação dos contratos esperam")
    corpo = (f"{esperam} a sua resposta.\n\nA planilha: {link}\n\n"
             'Em cada linha, escolha a classificação na lista da coluna "Sua classificação" e escreva o motivo na '
             'coluna "Motivo". A resposta é gravada na rodada seguinte, e a linha passa para a aba "Respondidas".\n')
    return f"Duvidas da classificacao: {total} para responder", corpo  # o assunto do SNS só aceita ASCII


def avisador(ambiente: dict | None = None, cliente: object | None = None) -> Callable[[str, str], None] | None:
    """Quem manda o e-mail: a publicação no tópico de CARGA_TOPICO_DAS_DUVIDAS. Sem o tópico no ambiente, None."""
    topico = (os.environ if ambiente is None else ambiente).get("CARGA_TOPICO_DAS_DUVIDAS", "")
    if not topico:
        return None
    guardado = {"sns": cliente}

    def avisar(assunto: str, corpo: str) -> None:
        if guardado["sns"] is None:
            import boto3  # só existe na nuvem e na imagem

            guardado["sns"] = boto3.client("sns")
        guardado["sns"].publish(TopicArn=topico, Subject=assunto, Message=corpo)
    return avisar


def chave_do_lote(dia: str, numero: int) -> str:
    return f"{PASTA}/abertas/dt={dia}/lote_{numero:02d}.jsonl"


def chave_do_recibo(chave: str, etag: str) -> str:
    return f"{PASTA}/recibos/{chave.rsplit('/', 1)[-1]}.{etag}.json"


def _jsonl(linhas: list[dict]) -> bytes:
    return "".join(json.dumps(linha, ensure_ascii=False) + "\n" for linha in linhas).encode("utf-8")


def publicar_abertas(pedir: Callable[[dict], dict], armazem, dia: str,
                     tem_tempo: Callable[[], bool] = lambda: True,
                     avisar: Callable[[str, str], None] | None = None, planilha=None,
                     digitado: dict | None = None) -> dict:
    """Grava no armazém os lotes das dúvidas abertas de hoje e os dois índices, regrava a aba das abertas da planilha
    e manda o e-mail. Devolve a conta."""
    duvidas: list[dict] = []
    total, versao, texto, depois_de, incompleta, devolvidas, esperam = 0, None, None, None, False, 0, 0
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
        devolvidas = pagina.get("devolvidas_como_duvida", 0)
        esperam = pagina.get("esperam_o_modelo_forte", 0)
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
              "devolvidas_como_duvida_que_nao_saem_mais": devolvidas,
              "duvidas_que_ainda_esperam_o_modelo_forte": esperam,
              "lotes": lotes, "versao_do_criterio": versao, "texto_do_criterio": texto,
              "pasta_das_respostas": f"{PASTA}/respostas/", "como_responder": COMO_RESPONDER}
    arm.gravar_json(armazem, f"{PASTA}/abertas/dt={dia}/INDICE.json", indice)
    arm.gravar_json(armazem, f"{PASTA}/abertas/INDICE.json", indice)
    # A conferência lê a pasta de novo, em vez de confiar na conta de cima: é o que a pessoa vai achar quando abrir.
    na_pasta = sum(1 for chave, _ in armazem.listar(f"{PASTA}/abertas/dt={dia}/")
                   if chave.rsplit("/", 1)[-1].startswith("lote_") and chave.endswith(".jsonl"))
    # A aba das abertas da planilha fica só com o que continua aberto. A lista incompleta não regrava a aba, para a
    # dúvida que ficou de fora não perder o que a pessoa digitou nela. A falha da planilha vira aviso e a rodada segue.
    folha: dict = {"atualizada": False}
    if planilha is not None and incompleta:
        folha["aviso"] = "a lista das dúvidas veio incompleta, e a aba das abertas ficou como estava"
    elif planilha is not None:
        try:
            folha = {"atualizada": True, "linhas": planilha_das_duvidas.regravar(planilha, duvidas, digitado)}
        except planilha_das_duvidas.ErroDaPlanilha as erro:
            folha["aviso"] = f"a aba das abertas não foi regravada: {erro}"[:300]
    # O e-mail só sai com dúvida aberta e com a aba regravada nesta rodada, porque ele leva a pessoa para a planilha.
    aviso: dict = {"enviado": False, "motivo": "sem dúvida aberta" if not duvidas else "sem lote na pasta do dia"}
    if duvidas and na_pasta:
        if not folha["atualizada"]:
            aviso = {"enviado": False, "motivo": "a planilha não foi atualizada nesta rodada"}
        elif avisar is None:
            aviso = {"enviado": False, "motivo": "sem o tópico em CARGA_TOPICO_DAS_DUVIDAS"}
        else:
            assunto, corpo = texto_do_aviso(total, planilha.link)
            try:
                avisar(assunto, corpo)
                aviso = {"enviado": True, "assunto": assunto}
            except Exception as erro:  # noqa: BLE001 - o erro entra no resumo e sobe no fim da rodada, pelo conferir_recusas
                aviso = {"enviado": False, "erro": f"{type(erro).__name__}: {erro}"[:300]}
    return {"duvidas_abertas_no_banco": total, "duvidas_nos_lotes": len(duvidas), "lotes": len(lotes),
            "lotes_na_pasta_do_dia": na_pasta, "devolvidas_como_duvida": devolvidas, "incompleta": incompleta,
            "esperam_o_modelo_forte": esperam, "versao_do_criterio": versao, "planilha": folha, "aviso": aviso}


def ler_planilha(pedir: Callable[[dict], dict], armazem, planilha, agora: str) -> tuple[dict, dict]:
    """A volta pela planilha: grava o que a pessoa preencheu na aba das abertas e passa as linhas para a aba
    "Respondidas". A gravação é a mesma da volta por arquivo (classificacoes.resolver_duvidas, em pedidos de até
    LOTE_DA_VOLTA), com o recibo em PASTA/recibos/planilha_<hora>.json, que guarda a linha da tabela como estava antes
    de cada troca. Devolve o resumo e o que a pessoa digitou e não foi gravado, para a aba regravada não perder."""
    resumo: dict = {"respostas": 0, "gravadas": 0, "fora_da_tabela": 0, "sem_publicacao": 0, "fora_da_lista": [],
                    "recusadas": [], "avisos": []}
    lido = planilha_das_duvidas.preenchidas(planilha)
    resumo["fora_da_lista"], digitado, respostas = lido["fora_da_lista"], lido["digitado"], lido["respostas"]
    if resumo["fora_da_lista"]:
        resumo["avisos"].append(f"{len(resumo['fora_da_lista'])} linha(s) com classificação fora da lista não foram "
                                "gravadas e continuam na aba das abertas")
    anteriores, gravadas = [], []
    for inicio in range(0, len(respostas), LOTE_DA_VOLTA):
        fatia = respostas[inicio:inicio + LOTE_DA_VOLTA]
        try:
            gravado = pedir({"op": "classificacoes.resolver_duvidas", "respostas": fatia})
        except Exception as erro:  # noqa: BLE001 - as respostas ficam na aba, e o erro sobe no fim da rodada
            resumo["recusadas"].append({"respostas": len(fatia), "erro": f"{type(erro).__name__}: {erro}"[:300]})
            continue
        resumo["respostas"] += gravado["recebidas"]
        for campo in ("gravadas", "fora_da_tabela", "sem_publicacao"):
            resumo[campo] += gravado[campo]
        anteriores.extend(gravado["anteriores"])
        na_tabela = {(linha["fonte"], f"{linha['produto']}|{linha['termo']}|{linha['chave_origem']}")
                     for linha in gravado["anteriores"]}
        gravadas.extend(resposta for resposta in fatia if (resposta["fonte"], resposta["id"]) in na_tabela)
    if not gravadas:
        return resumo, digitado
    arm.gravar_json(armazem, f"{PASTA}/recibos/planilha_{agora[:19].replace(':', '')}.json", {
        "origem": "planilha", "planilha": planilha.id, "lido_em": agora, "respostas": gravadas,
        **{campo: resumo[campo] for campo in ("gravadas", "fora_da_tabela", "sem_publicacao")}, "anteriores": anteriores})
    for resposta in gravadas:
        digitado.pop((resposta["fonte"], resposta["id"]), None)
    try:
        planilha_das_duvidas.acrescentar_respondidas(
            planilha, [lido["linhas"][(resposta["fonte"], resposta["id"])] for resposta in gravadas], agora)
    except planilha_das_duvidas.ErroDaPlanilha as erro:
        resumo["avisos"].append(f'as respostas foram gravadas no banco, e a aba "Respondidas" não recebeu as linhas: '
                                f"{erro}"[:300])
    return resumo, digitado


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
    vistos: set[tuple[str, str]] = set()
    for linha in linhas:  # a função do banco só vê um pedido por vez, então a repetição entre pedidos é conferida aqui
        if isinstance(linha, dict):
            chave = (str(linha.get("fonte") or ""), str(linha.get("id") or ""))
            if chave in vistos:
                raise ValueError(f"o id {chave[1]} aparece duas vezes no arquivo")
            vistos.add(chave)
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
        guardado = arm.ler_json(armazem, recibo)
        if guardado is not None and not guardado.get("parcial"):
            resumo["ja_lidos"] += 1
            continue
        if not tem_tempo():
            resumo["ficaram_para_depois"] += 1
            continue
        # O recibo parcial é do arquivo grande que parou no meio: a rodada continua da linha seguinte à última gravada.
        conta = guardado or {"arquivo": chave, "etag": etag, "respostas": 0, "gravadas": 0, "fora_da_tabela": 0,
                             "sem_publicacao": 0, "anteriores": [], "linhas_gravadas": 0}
        conta["lido_em"] = agora
        try:
            linhas = _linhas_da_resposta(armazem.ler(chave) or b"")
            for inicio in range(conta["linhas_gravadas"], len(linhas), LOTE_DA_VOLTA):
                fatia = linhas[inicio:inicio + LOTE_DA_VOLTA]
                gravado = pedir({"op": "classificacoes.resolver_duvidas", "respostas": fatia})
                conta["respostas"] += gravado["recebidas"]
                for campo in ("gravadas", "fora_da_tabela", "sem_publicacao"):
                    conta[campo] += gravado[campo]
                conta["anteriores"].extend(gravado["anteriores"])
                conta["linhas_gravadas"] = inicio + len(fatia)
                if conta["linhas_gravadas"] < len(linhas):
                    arm.gravar_json(armazem, recibo, {**conta, "parcial": True})
        except Exception as erro:  # noqa: BLE001 - o arquivo recusado não impede os outros, e o erro sobe no fim da rodada
            resumo["recusados"].append({"arquivo": chave, "erro": f"{type(erro).__name__}: {erro}"[:300],
                                        "linhas_ja_gravadas": conta["linhas_gravadas"]})
            continue
        conta.pop("parcial", None)
        arm.gravar_json(armazem, recibo, conta)
        resumo["lidos"] += 1
        for campo in ("respostas", "gravadas", "fora_da_tabela", "sem_publicacao"):
            resumo[campo] += conta[campo]
    return resumo


class RespostaRecusada(RuntimeError):
    """Um arquivo de respostas ficou sem recibo fechado nesta rodada."""


class DuvidasSemArquivo(RuntimeError):
    """A rodada andou, o banco tem dúvida aberta e a pasta do dia ficou sem nenhum lote para a pessoa baixar."""


class AvisoNaoEnviado(RuntimeError):
    """Havia dúvida aberta e o e-mail para a pessoa não saiu."""


def rodar(pedir: Callable[[dict], dict], armazem, agora: str,
          tem_tempo: Callable[[], bool] = lambda: True, avisar: Callable[[str, str], None] | None = None,
          planilha=None, sem_planilha: str | None = None) -> dict:
    """A rodada do dia: primeiro a volta (os arquivos e depois a planilha), para a dúvida resolvida já não sair, e
    depois a saída. agora é a hora de Brasília em texto ISO, e o dia da pasta são os 10 primeiros caracteres dela.
    planilha é a planilha das dúvidas, e sem ela sem_planilha diz por quê. A planilha que não responde na leitura vira
    aviso no resumo, a aba dela fica como estava, e a rodada segue com os lotes e os arquivos."""
    volta = ler_respostas(pedir, armazem, agora, tem_tempo)
    da_planilha: dict = {"avisos": [sem_planilha or "sem a planilha"]}
    digitado: dict = {}
    if planilha is not None:
        try:
            da_planilha, digitado = ler_planilha(pedir, armazem, planilha, agora)
        except planilha_das_duvidas.ErroDaPlanilha as erro:
            da_planilha = {"avisos": [f"a planilha não foi lida, e a rodada seguiu sem ela: {erro}"[:300]]}
            planilha = None
    saida = publicar_abertas(pedir, armazem, agora[:10], tem_tempo, avisar, planilha, digitado)
    if saida["planilha"].get("aviso"):
        da_planilha["avisos"].append(saida["planilha"]["aviso"])
    return {"volta": volta, "planilha": da_planilha, "saida": saida}


def planilha_do_ambiente(clientes: Callable[[str], object]) -> dict:
    """Os dois argumentos da planilha para rodar, lidos do ambiente da função (planilha_das_duvidas.do_ambiente)."""
    planilha, aviso = planilha_das_duvidas.do_ambiente(dict(os.environ), lambda: clientes("ssm"))
    return {"planilha": planilha, "sem_planilha": aviso}


def conferir_recusas(resumo: dict) -> None:
    """Levanta o erro da rodada depois de o resumo já ter ido para o log: RespostaRecusada quando um arquivo ficou sem
    recibo fechado ou a gravação recusou respostas da planilha, DuvidasSemArquivo quando há dúvida aberta no banco e a
    pasta do dia ficou sem lote, e
    AvisoNaoEnviado quando o e-mail das dúvidas falhou."""
    recusados = resumo["volta"]["recusados"]
    if recusados:
        raise RespostaRecusada(f"{len(recusados)} arquivo(s) de respostas recusado(s): {recusados[0]['arquivo']}")
    da_planilha = (resumo.get("planilha") or {}).get("recusadas")
    if da_planilha:
        raise RespostaRecusada(f"{sum(item['respostas'] for item in da_planilha)} resposta(s) da planilha "
                               f"recusada(s) pela gravação: {da_planilha[0]['erro']}")
    saida = resumo["saida"]
    # A rodada incompleta que não chegou a ler a primeira página não sabe quantas dúvidas há, e também não deixa arquivo.
    if (saida["duvidas_abertas_no_banco"] > 0 or saida["incompleta"]) and not saida.get("lotes_na_pasta_do_dia"):
        raise DuvidasSemArquivo(f"{saida['duvidas_abertas_no_banco']} dúvida(s) aberta(s) no banco e nenhum lote "
                                f"gravado em {PASTA}/abertas/ na rodada de hoje")
    erro_do_aviso = (saida.get("aviso") or {}).get("erro")
    if erro_do_aviso:
        raise AvisoNaoEnviado(f"o e-mail das {saida['duvidas_abertas_no_banco']} dúvida(s) abertas não saiu: "
                              f"{erro_do_aviso}")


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
    resumo = rodar(banco._pedir, arm.ArmazemS3(balde), agora_em_texto(evento.agora_brasilia()),  # noqa: SLF001
                   avisar=avisador(), **planilha_do_ambiente(boto3.client))
    print(json.dumps({"rodada": "duvidas_da_classificacao", **resumo}, ensure_ascii=False), flush=True)
    conferir_recusas(resumo)
    return resumo
