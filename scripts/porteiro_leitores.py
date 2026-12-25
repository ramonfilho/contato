#!/usr/bin/env python3
"""O porteiro da publicação: diz se dá para publicar agora sem trocar o código em cima de uma leitura do Portal.

Por que existe (13/12/2026): a publicação só saía logo depois de uma rodada do leitor de 15 minutos (minutos 08, 23, 38
ou 53), nunca no minuto 47 (o leitor de pregão) e nunca com outra publicação rodando. A regra era seguida à mão, com o
relógio, e quem publicava esperava até 15 minutos pelo minuto certo. O que a regra protege é um trecho curto da
publicação: do terraform apply da carga (que troca a imagem dos leitores) até o papel só de leitura, passando pela
migração do banco e pelo pacote novo da função do banco. Nas 2 publicações verdes de 12 e 13/12/2026 que não montaram
a imagem das fontes (rodadas 49017546606 e 49116986638) esse trecho começou 91 e 102 s depois do merge e terminou aos
122 e aos 138 s.

Desde 14/12/2026 o porteiro só espera na PR que muda o formato do banco (Ramon, 14/12/2026: "trava só quando muda o
formato do banco"). O formato do banco é versionado pelas migrações de contato/migrations (o banco estava na versão 22
nesse dia). A PR que muda, cria ou apaga um arquivo dessa pasta espera como antes, e a que não toca a pasta segue direto
para o merge, sem ler relógio, registro nem outra publicação. Na dúvida sobre a lista de arquivos da PR o porteiro
espera como antes. Quem decide é a função muda_o_formato_do_banco, e o scripts/publica.py escreve a frase dela.

Entrada: o perfil da AWS que lê (o agentes), a região, o repositório e o fim do trecho da troca, em segundos depois
do merge.

O que acontece, nesta ordem, e de novo a cada espera:
  1. O gh lista as rodadas do workflow Publicação. Com alguma que não terminou, o porteiro espera.
  2. O aws lista os relógios ligados da carga (EventBridge Scheduler, prefixo carga-mapa), com a expressão, o fuso e a
     função que cada um chama. Os quatro toques do piloto de compras (RELOGIOS_DE_TOQUE) ficam de fora.
  3. O aws lê, no registro de cada função, o começo e o fim das rodadas recentes (linhas START e REPORT). Rodada com
     começo e sem fim é rodada em andamento, e o porteiro espera ela terminar.
  4. O porteiro prevê as próximas rodadas: no relógio de ritmo fixo (rate), o último começo lido no registro mais o
     período; no relógio de horário (cron), os minutos e as horas da expressão, no fuso dela. Os campos de dia do cron
     são ignorados, o que só pode prever rodada a mais. A duração prevista é a maior duração lida no registro vezes
     1,5, com piso de 30 s, e 900 s quando o registro não tem nenhuma.
  5. Rodada prevista que encosta no trecho da troca faz o porteiro esperar até ela caber inteira antes do trecho.

Saída: os segundos que o porteiro esperou, quando o caminho ficou livre. Travado quando o teto de espera estoura, quando
um comando de leitura falha ou quando uma expressão de relógio não pôde ser lida: na dúvida a publicação não sai.

O que o porteiro não vê: a carga diária das 06:00 e as cargas mensais, que rodam no Fargate pelo Airflow e não por
relógio do Scheduler, e o atraso da própria publicação (fila do GitHub ou montagem de imagem mais lenta que o previsto).
A previsão do trecho tem folga para isso, e a conferência do fim do scripts/publica.py continua lendo a primeira rodada
do leitor depois da publicação.

O porteiro só lê. Ele nunca imprime ARN, número de conta nem texto de erro da AWS.
"""
import fnmatch
import json
import math
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent / "aws"))
from etiqueta_fontes import ENTRADAS  # noqa: E402

PREFIXO_DOS_RELOGIOS = "carga-mapa"
# Os quatro toques do piloto de compras (compras_toque.tf e compras_edital_de_fora.tf, rate de 5 minutos) que o porteiro não conta como leitura. A lista é
# explícita e fechada: nenhum deles lê fonte nem grava (e_toque em contato/toque.py), e a janela de 60 a 350 s da troca do código sempre pegava um deles,
# o que fez a publicação do PR 240 desistir depois de 904 s em 21/12/2026. O terceiro, desde 23/12/2026, chama a função da cópia noturna só para acordar as
# cópias das funções que o servidor espera (contato/copias_do_sentido.py). Desde 24/12/2026 esse toque também lê as compras do banco do piloto, por alguns
# centésimos de segundo e sem gravar, como a página faz a cada pedido. Sem ele aqui, a cópia noturna pareceria rodar de 5 em 5 minutos.
# O quarto toca a função das 3 compras de outros órgãos: ela só lê o arquivo da busca no depósito e responde (handler em
# contato/entrega_do_edital_de_fora.py), sem abrir banco, sem chamar o Portal e sem gravar. Ele nasceu no PR 314 fora desta lista, e segurava em todo
# instante a PR que muda o banco e a imagem das fontes, porque o trecho protegido (350 s) é mais comprido que o ritmo dele (Decisão 208, 23/12/2026).
# Relógio com outro nome, mesmo parecido, continua contando.
RELOGIOS_DE_TOQUE = frozenset({"carga-mapa-compras-toque-tela", "carga-mapa-compras-toque-banco", "carga-mapa-compras-toque-sentido",
                               "carga-mapa-compras-toque-edital-de-fora"})
WORKFLOW = "publica.yml"
FILTRO = '?"START RequestId" ?"REPORT RequestId"'
# O trecho da troca do código, em segundos depois do merge. Sem imagem das fontes para montar, o medido foi de 91 a
# 138 s (as 2 publicações verdes de 12 e 13/12/2026 que não a montaram), e a folga cobre a fila do GitHub. Com a
# imagem das fontes, a montagem sem emulação levou 50 s na rodada de medição 49138132605, e o envio e a prova da
# imagem ainda não foram medidos: o fim de 350 s deixa 150 s para os três.
INICIO_CRITICO_S = 60
FIM_CRITICO_S = 200
FIM_CRITICO_COM_IMAGEM_S = 350
TETO_DA_FUNCAO_S = 900  # o tempo máximo de uma função Lambda
DURACAO_MINIMA_S = 30
FOLGA_DA_DURACAO = 1.5
OLHA_PARA_TRAS_CRON_S = 26 * 3600  # o relógio de uma vez por dia tem pelo menos uma rodada nesse intervalo
ESPERA_CURTA_S = 5
# As leituras da AWS saem juntas: uma por uma, as 9 chamadas dos 4 relógios ligados levaram 11,9 s em 13/12/2026.
LEITURAS_JUNTAS = 8
RELE_A_CADA_S = 60
MUITOS_ARQUIVOS = 100  # o gh pr view devolve no máximo 100 arquivos
# O formato do banco é versionado pelas migrações desta pasta (PASTA_MIGRACOES do contato/db.py), a de volta inclusive.
PASTA_DAS_MIGRACOES = "contato/migrations"

_START = re.compile(r"^START RequestId: (\S+)")
_REPORT = re.compile(r"^REPORT RequestId: (\S+)\s+Duration: ([0-9.]+) ms")
_RATE = re.compile(r"^rate\((\d+) (minute|hour|day)s?\)$")
_CRON = re.compile(r"^cron\((\S+) (\S+) (\S+) (\S+) (\S+) (\S+)\)$")
_UNIDADE_S = {"minute": 60, "hour": 3600, "day": 86400}


class Travado(RuntimeError):
    """O porteiro não liberou a publicação. O texto é a frase que vai para o resumo."""


def _json(resposta, o_que):
    """O JSON de uma resposta do aws ou do gh. O texto de erro do comando nunca entra na frase."""
    if resposta.returncode != 0:
        raise Travado(f"O porteiro não conseguiu ler {o_que} (o comando saiu com {resposta.returncode}).")
    try:
        return json.loads(resposta.stdout or "null")
    except json.JSONDecodeError as e:
        raise Travado(f"O porteiro leu {o_que} e a resposta não veio em JSON.") from e


def muda_a_imagem_das_fontes(caminhos):
    """Verdadeiro quando algum arquivo da PR entra na imagem das fontes, e a publicação vai montar a imagem. A lista de
    100 arquivos ou mais pode ter vindo cortada, e conta como verdadeiro."""
    caminhos = [str(c) for c in caminhos]
    if len(caminhos) >= MUITOS_ARQUIVOS:
        return True
    for caminho in caminhos:
        pasta, _, nome = caminho.rpartition("/")
        for entrada in ENTRADAS:
            if entrada.startswith(":(glob)"):
                pasta_do_padrao, _, padrao = entrada[len(":(glob)"):].rpartition("/")
                if pasta == pasta_do_padrao and fnmatch.fnmatchcase(nome, padrao):
                    return True
            elif caminho == entrada or caminho.startswith(entrada + "/"):
                return True
    return False


def muda_o_formato_do_banco(arquivos):
    """Diz se o porteiro espera, pela lista de arquivos que a PR muda contra a main (o campo files do gh pr view).
    Devolve (espera, frase), e a frase é a linha que a publicação escreve com o caminho tomado e o motivo.

    A PR muda o formato do banco quando toca um arquivo de contato/migrations: só nela o porteiro espera. Na dúvida
    sobre a lista (ausente, vazia, com item sem caminho ou com 100 arquivos ou mais, que o gh pode ter cortado) o
    porteiro também espera, como antes de 14/12/2026."""
    def na_duvida(motivo):
        return True, f"O porteiro espera como antes, na dúvida: {motivo}."

    if not isinstance(arquivos, list):
        return na_duvida("o gh não devolveu a lista dos arquivos que a PR muda")
    if not arquivos:
        return na_duvida("a lista dos arquivos que a PR muda veio vazia")
    if len(arquivos) >= MUITOS_ARQUIVOS:
        return na_duvida(f"a PR muda {MUITOS_ARQUIVOS} arquivos ou mais, e a lista do gh pode ter vindo cortada")
    caminhos = []
    for arquivo in arquivos:
        caminho = arquivo.get("path") if isinstance(arquivo, dict) else None
        if not isinstance(caminho, str) or not caminho.strip():
            return na_duvida("um arquivo da lista da PR veio sem caminho")
        caminhos.append(caminho.strip())
    migracoes = sorted(c for c in caminhos if c.startswith(PASTA_DAS_MIGRACOES + "/"))
    if migracoes:
        mostra = ", ".join(migracoes[:3]) + (f" e mais {len(migracoes) - 3}" if len(migracoes) > 3 else "")
        return True, f"O porteiro espera a janela dos leitores, como antes: a PR muda o formato do banco ({mostra})."
    return False, ("O porteiro não esperou e o merge segue direto: a PR não muda o formato do banco (nenhum dos "
                   f"{len(caminhos)} arquivos dela fica em {PASTA_DAS_MIGRACOES}/).")


# ---------------------------------------------------------------- a expressão do relógio


def periodo_s(expressao):
    """O período, em segundos, de um relógio de ritmo fixo, como rate(15 minutes). None quando a expressão é outra."""
    m = _RATE.match(str(expressao).strip())
    return int(m.group(1)) * _UNIDADE_S[m.group(2)] if m else None


def _campo(texto, minimo, maximo):
    """Os valores de um campo de minuto ou de hora do cron da AWS: asterisco, número, lista, faixa e passo (20/20 são
    os minutos 20 e 40). None quando o campo tem algo que esta função não lê."""
    valores = set()
    for parte in texto.split(","):
        passo, com_passo = 1, False
        if "/" in parte:
            parte, _, texto_do_passo = parte.partition("/")
            if not texto_do_passo.isdigit() or int(texto_do_passo) < 1:
                return None
            passo, com_passo = int(texto_do_passo), True
        if parte in ("*", "?"):
            de, ate = minimo, maximo
        elif "-" in parte:
            a, _, b = parte.partition("-")
            if not (a.isdigit() and b.isdigit()):
                return None
            de, ate = int(a), int(b)
        elif parte.isdigit():
            de = int(parte)
            ate = maximo if com_passo else de
        else:
            return None
        if not minimo <= de <= ate <= maximo:
            return None
        valores.update(range(de, ate + 1, passo))
    return valores


def inicios_previstos(expressao, fuso, ultimo_inicio_s, de_s, ate_s):
    """Os começos de rodada previstos entre dois instantes (segundos desde 1970), em ordem."""
    periodo = periodo_s(expressao)
    if periodo:
        if ultimo_inicio_s is None:
            raise Travado(f"O relógio {expressao} está ligado e o registro não mostra nenhuma rodada recente, então "
                          "não dá para prever a próxima.")
        k = max(1, math.ceil((de_s - ultimo_inicio_s) / periodo))
        previstos = []
        while ultimo_inicio_s + k * periodo <= ate_s:
            previstos.append(ultimo_inicio_s + k * periodo)
            k += 1
        return previstos
    m = _CRON.match(str(expressao).strip())
    minutos = _campo(m.group(1), 0, 59) if m else None
    horas = _campo(m.group(2), 0, 23) if m else None
    if minutos is None or horas is None:
        raise Travado(f"O porteiro não sabe ler a expressão de relógio {expressao}.")
    try:
        zona = ZoneInfo(fuso or "UTC")
    except (KeyError, ValueError) as e:
        raise Travado(f"O porteiro não conhece o fuso {fuso} de um relógio.") from e
    previstos = []
    instante = math.ceil(de_s / 60) * 60
    while instante <= ate_s:
        local = datetime.fromtimestamp(instante, zona)
        if local.minute in minutos and local.hour in horas:
            previstos.append(float(instante))
        instante += 60
    return previstos


# ---------------------------------------------------------------- as leituras


def publicacoes_em_andamento(repo, roda):
    """As rodadas do workflow Publicação que ainda não terminaram (na fila, esperando ou rodando)."""
    dados = _json(roda(["gh", "run", "list", "--repo", repo, "--workflow", WORKFLOW, "--limit", "20",
                        "--json", "databaseId,status,url"]), "as rodadas de publicação do GitHub") or []
    return [d for d in dados if d.get("status") != "completed"]


def relogios_ligados(perfil, regiao, roda):
    """Os relógios ligados da carga: [{"nome", "expressao", "fuso", "funcao"}]. A função é None quando o relógio não
    chama uma função Lambda."""
    nomes = _json(roda(["aws", "scheduler", "list-schedules", "--profile", perfil, "--region", regiao,
                        "--name-prefix", PREFIXO_DOS_RELOGIOS, "--query", "Schedules[?State=='ENABLED'].Name",
                        "--output", "json"]), "a lista dos relógios da carga") or []
    def le(nome):
        dado = _json(roda(["aws", "scheduler", "get-schedule", "--profile", perfil, "--region", regiao, "--name", nome,
                           "--query", "{expressao: ScheduleExpression, fuso: ScheduleExpressionTimezone, "
                                      "alvo: Target.Arn}", "--output", "json"]), f"o relógio {nome}") or {}
        alvo = str(dado.get("alvo") or "")
        funcao = alvo.split(":function:", 1)[1].split(":")[0] if ":function:" in alvo else None
        return {"nome": nome, "expressao": str(dado.get("expressao") or ""), "fuso": dado.get("fuso") or "UTC",
                "funcao": funcao}

    return _juntas(le, sorted(str(n) for n in nomes if str(n) not in RELOGIOS_DE_TOQUE))


def _juntas(funcao, itens):
    """O resultado de funcao para cada item, na ordem dos itens, com as chamadas saindo ao mesmo tempo."""
    itens = list(itens)
    if len(itens) < 2:
        return [funcao(item) for item in itens]
    with ThreadPoolExecutor(max_workers=LEITURAS_JUNTAS) as juntas:
        return list(juntas.map(funcao, itens))


def le_rodadas(funcao, desde_s, perfil, regiao, roda):
    """As rodadas de uma função desde um instante, lidas do registro: a lista dos começos em ordem, cada um com a
    duração (None na rodada sem fim), e a maior duração lida, em segundos (None sem nenhum fim)."""
    dados = _json(roda(["aws", "logs", "filter-log-events", "--profile", perfil, "--region", regiao,
                        "--log-group-name", f"/aws/lambda/{funcao}", "--start-time", str(int(desde_s * 1000)),
                        "--filter-pattern", FILTRO, "--query", "events[].[timestamp,message]", "--output", "json"]),
                  f"o registro da função {funcao}") or []
    inicios, duracoes = {}, {}
    for ts, mensagem in dados:
        texto = str(mensagem).strip()
        comeco, fim = _START.match(texto), _REPORT.match(texto)
        if comeco:
            inicios[comeco.group(1)] = int(ts) / 1000
        elif fim:
            duracoes[fim.group(1)] = float(fim.group(2)) / 1000
    rodadas = sorted(({"inicio_s": t, "duracao_s": duracoes.get(pedido)} for pedido, t in inicios.items()),
                     key=lambda r: r["inicio_s"])
    return rodadas, (max(duracoes.values()) if duracoes else None)


def olha_para_tras_s(relogio_):
    periodo = periodo_s(relogio_["expressao"])
    return max(3 * periodo, 3600) if periodo else OLHA_PARA_TRAS_CRON_S


# ---------------------------------------------------------------- a decisão


def bloqueios(relogios, observado, agora_s, inicio_critico_s, fim_critico_s):
    """O que impede a publicação agora: [(chave, frase, segundos de espera)]. Lista vazia é caminho livre.

    observado: nome do relógio -> (rodadas, maior duração), como o le_rodadas devolve."""
    achados = []
    for r in relogios:
        nome = r["nome"]
        rodadas, maior = observado.get(nome, ([], None))
        duracao = TETO_DA_FUNCAO_S if maior is None else max(DURACAO_MINIMA_S, maior * FOLGA_DA_DURACAO)
        for rodada in rodadas:
            idade = agora_s - rodada["inicio_s"]
            if rodada["duracao_s"] is None and idade < TETO_DA_FUNCAO_S + DURACAO_MINIMA_S:
                achados.append((f"{nome}:andamento", f"O relógio {nome} tem uma rodada em andamento, começada há "
                                f"{max(0, idade):.0f} s, e o porteiro espera ela terminar.", ESPERA_CURTA_S))
        ultimo = rodadas[-1]["inicio_s"] if rodadas else None
        terminadas = [x["inicio_s"] for x in rodadas if x["duracao_s"] is not None]
        for inicio in inicios_previstos(r["expressao"], r["fuso"], ultimo, agora_s - duracao, agora_s + fim_critico_s):
            fim = inicio + duracao
            if inicio <= agora_s:
                # A rodada prevista para agora que o registro já mostra terminada não segura ninguém.
                if fim >= agora_s and not any(t >= inicio - ESPERA_CURTA_S for t in terminadas):
                    achados.append((f"{nome}:agora", f"O relógio {nome} tinha rodada prevista para agora, e o porteiro "
                                    "espera o registro mostrar o fim dela.", ESPERA_CURTA_S))
            elif fim >= agora_s + inicio_critico_s:
                achados.append((f"{nome}:{inicio:.0f}", f"A próxima rodada do relógio {nome} começa em "
                                f"{inicio - agora_s:.0f} s, dentro do trecho em que a publicação troca o código (de "
                                f"{inicio_critico_s:.0f} a {fim_critico_s:.0f} s depois do merge). O porteiro espera "
                                "ela caber inteira antes do trecho.", fim - inicio_critico_s - agora_s + 1))
    return achados


def espera_caminho_livre(perfil, regiao, repo, fim_critico_s, teto_s, roda, relogio, dorme, escreve,
                         inicio_critico_s=INICIO_CRITICO_S):
    """Espera até não haver publicação rodando, leitura em andamento nem leitura prevista para o trecho da troca.
    Devolve os segundos esperados. relogio() são os segundos desde 1970."""
    comeco = relogio()
    relogios = relogios_ligados(perfil, regiao, roda)
    avisados = set()
    while True:
        achados = [(f"publicacao:{p.get('databaseId')}", f"Outra publicação está em andamento ({p.get('url')}), e o "
                    "porteiro espera ela terminar.", ESPERA_CURTA_S) for p in publicacoes_em_andamento(repo, roda)]
        if not achados:
            agora_s = relogio()
            com_funcao = [r for r in relogios if r["funcao"]]
            lidas = _juntas(lambda r: le_rodadas(r["funcao"], agora_s - olha_para_tras_s(r), perfil, regiao, roda),
                            com_funcao)
            observado = {r["nome"]: lida for r, lida in zip(com_funcao, lidas)}
            achados = bloqueios(relogios, observado, relogio(), inicio_critico_s, fim_critico_s)
        esperou = relogio() - comeco
        if not achados:
            escreve(f"O porteiro liberou a publicação depois de {esperou:.0f} s: nenhuma outra publicação rodando, "
                    f"nenhuma leitura em andamento nos {len(relogios)} relógios ligados e nenhuma prevista para o "
                    "trecho da troca do código.")
            return esperou
        for chave, frase, _ in achados:
            if chave not in avisados:
                escreve(frase)
                avisados.add(chave)
        espera = max(1.0, min(RELE_A_CADA_S, max(segundos for _, _, segundos in achados)))
        if esperou + espera > teto_s:
            raise Travado(f"O porteiro esperou {esperou:.0f} s e o caminho não ficou livre no teto de {teto_s:.0f} s. "
                          "O merge não saiu.")
        dorme(espera)
