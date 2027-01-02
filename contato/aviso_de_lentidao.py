"""O aviso de lentidão do sistema de compras, que chega antes da reclamação (27/12/2026).

Para que serve: Ramon, 27/12/2026, às 11:03: "Isso tem que ser escalável de forma que, quando gerarmos n cadastros para n secretarias, não trave e só
fiquemos sabendo depois, com reclamações de lentidão e etc." Os alarmes de antes só tocavam com erro. A página que levava 8 segundos e abria não avisava ninguém.
Quem usa: a tela (contato/tela_do_piloto.py) anota a página lenta, e a função que acorda as cópias de 5 em 5 minutos (contato/lambdas/compras_copia.py) lê o que
foi anotado e manda o e-mail pelo tópico dos avisos (carga_mapa/terraform/alerta.tf). Nenhum relógio, nenhum alarme e nenhuma função nasce por causa dele.
O que consome: o registro da tela e o da função do banco no CloudWatch, que já existem.
Como se prova: tests/test_aviso_de_lentidao.py.

Entrada: as linhas "[pagina-lenta]" que a tela escreve quando um pedido em que a pessoa espera passa de LIMITE_S, e as "[conexao] o teto estava cheio" que a função
do banco escreve quando a consulta espera vaga (contato/conexao_da_funcao.py).
O que acontece: a cada chamada ele lê o que foi anotado desde a última leitura que deu certo. Se há página lenta ou espera por vaga, e os 30 minutos de antes foram
quietos, ele manda um e-mail. A lentidão que continua não manda outro. A crise (alguém esperou vaga, ou MUITAS páginas lentas de uma vez) tem o silêncio dela, para a
página lenta solta de antes não a calar. Até onde ele leu e até quando ele cala vão na linha "[aviso-de-lentidao]" do registro da própria função, e a chamada
seguinte começa por ela: a leitura ou o envio que falha não anota nada, e o toque seguinte manda. A publicação, que chama a função fora de hora, não repete o e-mail.
Saída: o e-mail, em português, com quantas páginas, quais e a pior. Se a leitura ou o envio falhar, a mesma linha diz o motivo, e as cópias continuam acordadas.

O código da senha esquecida que o serviço de e-mail recusou sai pelo mesmo caminho (27/12/2026). A tela não pode dizer que falhou, porque isso diria quem tem cadastro, e só este
aviso conta à equipe. Ele lê as linhas "[envio-de-email] nao saiu" (contato/envio_de_email.py), com o silêncio dele: a lentidão não cala a recusa, nem a recusa a lentidão.
"""
from __future__ import annotations

import collections
import json
import os
import re
import time
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from contato.envio_de_email import NAO_SAIU
from contato.porta_do_cpf import para_o_log

# O Ramon não aceita mais de 3 segundos de espera. A pessoa espera o tempo da função mais o caminho até ela: em 574 pedidos de 27/12/2026 o caminho levou 0,16 s
# na metade e até 0,26 em 9 de cada 10.
LIMITE_S = 2.7
JANELA_S, QUIETO_S = 300, 1800
FOLGA_S = 20                  # a linha leva alguns segundos para aparecer na leitura do CloudWatch
MEMORIA_S = QUIETO_S + 600    # até onde se procura a última linha dele
MUITAS = 5                    # páginas lentas entre um toque e outro que já são uma crise, mesmo sem ninguém esperar vaga no banco
CONEXAO_S, LEITURA_S, PRAZO_S = 3, 8, 20    # o CloudWatch que não responde prendia a função por mais de 172 s, com as cópias esperando o toque
MARCA, ESPERA, MINHA, ARQUIVO = "[pagina-lenta]", "o teto estava cheio: esperou", "[aviso-de-lentidao]", "[arquivo-que-nao-veio]"
VARIAVEL_DO_TOPICO = "CONTATO_TOPICO_DO_ALERTA"
REGISTROS = ("/aws/lambda/carga-mapa-compras-tela", "/aws/lambda/carga-mapa-compras-banco")
MEU_REGISTRO = "/aws/lambda/carga-mapa-compras-copia"
# o que a página pergunta sozinha, com a pessoa já usando o que está na tela
POR_TRAS = frozenset({"conferir", "nomes", "relacoes", "de_fora", "outros_orgaos"})
# o mesmo, só nesta página: o que o modelo respondeu, as medidas que mexem no preço e a linha do plano chegam depois que ela abriu. No Novo pedido, "linha" é a pessoa que pede, e espera
SOZINHA = {"/compra": frozenset({"as_tres", "rascunho"}), "/completar": frozenset({"modelo", "medidas", "linha", "rascunho"})}
SEM_PAGINA = ("/static/", "/no-ar", "/renovar", "/arquivo-que-nao-veio")
OUTRA = "Outra página"        # a que ainda não tem nome aqui. O endereço dela não vai ao registro, porque pode trazer texto da pessoa
TELAS = {"/": "Início", "/entrar": "Entrada", "/processos": "Processos de compra", "/pedido": "Novo pedido", "/compras-parecidas": "Compras parecidas",
         "/fornecedores": "Fornecedores", "/busca": "Busca geral", "/usuarios": "Usuários", "/acessos": "Registro de acesso", "/dados-do-teste": "Dados do teste", "/minha-senha": "Minha senha",
         "/privacidade": "Aviso de privacidade", "/plano-anual": "Plano anual", "/custo-ia": "Custo de IA",
         "/compras": "Compras", "/compra": "Página da compra", "/documento": "Documento da compra", "/documento/baixar": "Documento em PDF", "/precos": "Pesquisa de preços",
         "/completar": "Complete o pedido", "/liberacoes": "Liberações", "/publicar": "Pronto para publicar"}
TELAS |= {"/esqueci-a-senha": "Esqueci a senha", "/esqueci-a-senha/codigo": "Crie a senha nova"}      # contato/tela_da_senha_esquecida.py
# o assunto do SNS só aceita letra sem acento
ASSUNTO_LENTO, ASSUNTO_CHEIO = "Sistema de compras de Contagem lento agora", "Sistema de compras de Contagem perto do limite de uso"
ASSUNTO_RECUSA = "Sistema de compras de Contagem sem mandar e-mail de senha esquecida"
ASSUNTO_ARQUIVO = "Um arquivo nao chegou no sistema de compras de Contagem"
POR_PESSOA, HORA_S = 3, 3600    # o limite de avisos por pessoa em cada hora do relógio. O que passa dele fica só no registro da tela
BRASILIA = timezone(timedelta(hours=-3))


def anotar(rota: str, acao: str, segundos: float) -> None:
    """A tela chama depois de cada pedido. Só o nome da tela vai ao registro: o texto que a pessoa procurou fica fora."""
    if segundos > LIMITE_S and acao not in POR_TRAS and acao not in SOZINHA.get(rota, ()) and not rota.startswith(SEM_PAGINA):
        print(f"{MARCA} {json.dumps({'tela': TELAS.get(rota, OUTRA), 's': round(segundos, 2)}, ensure_ascii=False)}", flush=True)


def anotar_arquivo(rota: str, quem: str) -> None:
    """A página pediu um arquivo 3 vezes e ele não chegou, ou não existe mais (28/12/2026). `quem` só distingue uma pessoa da outra para o limite por hora, e não diz quem ela é."""
    print(f"{ARQUIVO} {json.dumps({'tela': TELAS.get(rota, OUTRA), 'quem': quem}, ensure_ascii=False)}", flush=True)


def _do_arquivo(linha: str) -> dict[str, str]:
    return json.loads(linha[linha.index(ARQUIVO) + len(ARQUIVO):])


def _no_limite(antes: list[tuple[float, str]], novos: list[tuple[float, str]]) -> list[str]:
    """Os avisos novos que ainda cabem no limite da pessoa, contando os que ela já gerou na mesma hora do relógio."""
    vez = [(_do_arquivo(x)["quem"], t // HORA_S) for t, x in antes + novos]
    return [x for n, (_, x) in enumerate(novos, len(antes)) if vez[:n].count(vez[n]) < POR_PESSOA]


def email_dos_arquivos(linhas: list[str], inicio: float, fim: float) -> tuple[str, str]:
    de, ate = (datetime.fromtimestamp(t, BRASILIA) for t in (inicio, fim))
    telas = collections.Counter(_do_arquivo(x)["tela"] for x in linhas)
    return ASSUNTO_ARQUIVO, (f"Entre {de:%H:%M} e {ate:%H:%M} de {de:%d/%m/%Y}, alguém pediu um arquivo no sistema de compras de Contagem e ele não chegou.\n\n"
                             f"As telas: {', '.join(f'{nome} ({n})' for nome, n in telas.most_common())}.\n\n"
                             "A página já parou de pedir, e a pessoa ficou sem ele. O motivo está no registro da tela, no mesmo horário.\n\n"
                             f"Cada pessoa gera até {POR_PESSOA} avisos por hora. O que passar disso fica só no registro da tela.")


def _cliente(servico: str) -> Any:
    """Desiste em segundos e não repete sozinho. Quem tenta de novo é o toque seguinte."""
    import boto3  # só existe na nuvem
    from botocore.config import Config
    return boto3.client(servico, config=Config(connect_timeout=CONEXAO_S, read_timeout=LEITURA_S, retries={"total_max_attempts": 1, "mode": "standard"}))


def _ler_do_registro(grupos: Sequence[str], frases: Sequence[str], inicio: float, fim: float) -> list[tuple[float, str]]:
    """As linhas com uma das frases, de `inicio` até antes de `fim`. Passado o PRAZO_S, valem as que já vieram: bastam para avisar."""
    registro, linhas, limite = _cliente("logs"), [], time.monotonic() + PRAZO_S
    for grupo in grupos:
        for pagina in registro.get_paginator("filter_log_events").paginate(logGroupName=grupo, startTime=int(inicio * 1000), endTime=int(fim * 1000) - 1,
                                                                           filterPattern=" ".join(f'?"{f}"' for f in frases)):
            linhas += [(e["timestamp"] / 1000, e["message"]) for e in pagina["events"]]
            if time.monotonic() > limite:
                return linhas
    return linhas


def _mandar(assunto: str, corpo: str) -> None:
    _cliente("sns").publish(TopicArn=os.environ[VARIAVEL_DO_TOPICO], Subject=assunto, Message=corpo)


def _virgula(segundos: float) -> str:
    return f"{segundos:.1f}".replace(".", ",")


def email(linhas: list[str], inicio: float, fim: float) -> tuple[str, str]:
    """O assunto e o texto do aviso, com o que foi anotado de `inicio` a `fim`."""
    lentas = [json.loads(x[x.index(MARCA) + len(MARCA):]) for x in linhas if MARCA in x]
    esperas = [float(m[1]) for x in linhas if (m := re.search(re.escape(ESPERA) + r" ([\d.]+) s", x))]
    de, ate = (datetime.fromtimestamp(t, BRASILIA) for t in (inicio, fim))
    como = "ficou lento" if lentas else "chegou perto do limite de uso"
    partes = [f"O sistema de compras de Contagem {como} entre {de:%H:%M} e {ate:%H:%M} de {de:%d/%m/%Y}."]
    if lentas:
        telas = ", ".join(f"{nome} ({n})" for nome, n in collections.Counter(x["tela"] for x in lentas).most_common())
        quantas = "1 página passou" if len(lentas) == 1 else f"{len(lentas)} páginas passaram"
        partes.append(f"{quantas} de 3 segundos, e a mais demorada levou {_virgula(max(x['s'] for x in lentas))}. As telas: {telas}.")
    if esperas:
        quantas = "1 consulta esperou" if len(esperas) == 1 else f"{len(esperas)} consultas esperaram"
        partes.append(f"{quantas} uma vaga no banco de dados, porque todas estavam ocupadas. A maior espera foi de {_virgula(max(esperas))} segundos.")
    partes.append("Tem mais gente usando do que o sistema atende de uma vez." if esperas else "Nenhuma consulta esperou vaga no banco, então a causa provável é uma consulta pesada.")
    partes.append(f"Se continuar assim, este e-mail não se repete. Ele volta a sair {'' if _crise(linhas) else 'se piorar, ou '}quando acontecer de novo depois de 30 minutos normais.")
    return ASSUNTO_LENTO if lentas else ASSUNTO_CHEIO, "\n\n".join(partes)


def email_da_recusa(linhas: list[str], inicio: float, fim: float) -> tuple[str, str]:
    """O assunto e o texto de quando o serviço de e-mail recusou o código da senha esquecida."""
    de, ate = (datetime.fromtimestamp(t, BRASILIA) for t in (inicio, fim))
    motivos = collections.Counter(x[x.index(NAO_SAIU) + len(NAO_SAIU):].strip() for x in linhas).most_common()
    quantos = "1 e-mail" if len(linhas) == 1 else f"{len(linhas)} e-mails"
    return ASSUNTO_RECUSA, "\n\n".join([
        f"O serviço de e-mail da AWS recusou {quantos} com o código da senha esquecida entre {de:%H:%M} e {ate:%H:%M} de {de:%d/%m/%Y}. "
        f"O motivo que ele deu: {', '.join(f'{motivo} ({n})' for motivo, n in motivos)}.",
        "Quem pediu está sem o código e não sabe que o envio falhou. A página é igual para todo mundo, para ninguém descobrir por ela quem tem cadastro, e manda procurar quem cuida dos acessos.",
        "O Registro de acesso diz quem foi. O conserto é no serviço de e-mail da AWS, que se chama SES.",
        "Se continuar assim, este e-mail não se repete. Ele volta a sair quando acontecer de novo depois de 30 minutos sem recusa."])


def _crise(linhas: list[str]) -> bool:
    return any(ESPERA in x for x in linhas) or sum(MARCA in x for x in linhas) >= MUITAS


def _de_antes(minhas: list[tuple[float, str]]) -> dict[str, float]:
    """O que a última leitura que deu certo anotou: até onde leu, e até quando cala a lentidão e a crise."""
    ditos = [json.loads(x[x.index(MINHA) + len(MINHA):]) for _, x in sorted(minhas) if MINHA in x]
    return next((d for d in reversed(ditos) if "lido_ate" in d), {})


def conferir(agora: Callable[[], float] = time.time, ler: Callable[[Sequence[str], Sequence[str], float, float], list[tuple[float, str]]] = _ler_do_registro,
             mandar: Callable[[str, str], None] = _mandar) -> dict[str, Any]:
    """Nunca levanta: quem chama também acorda as cópias, e o aviso não pode derrubar esse trabalho."""
    if VARIAVEL_DO_TOPICO not in os.environ:
        return {"aviso": "sem o tópico no ambiente"}
    hora = agora()
    fim = hora - FOLGA_S
    try:
        antes = _de_antes(ler((MEU_REGISTRO,), (MINHA,), hora - MEMORIA_S, hora))
        inicio = max(antes.get("lido_ate", fim - JANELA_S), fim - QUIETO_S)
        lidas = sorted(ler(REGISTROS, (MARCA, ESPERA, ARQUIVO, NAO_SAIU), inicio, fim)) if inicio < fim else []
        arquivos, recusas = [x for x in lidas if ARQUIVO in x[1]], [x for x in lidas if NAO_SAIU in x[1]]
        novas = [x for x in lidas if ARQUIVO not in x[1] and NAO_SAIU not in x[1]]
        if arquivos:                 # só com arquivo perdido se lê o começo da hora, para contar o que cada pessoa já gerou nela
            da_hora = ler(REGISTROS[:1], (ARQUIVO,), arquivos[0][0] // HORA_S * HORA_S, inicio) if arquivos[0][0] // HORA_S * HORA_S < inicio else []
            if cabem := _no_limite([x for x in da_hora if ARQUIVO in x[1]], arquivos):
                mandar(*email_dos_arquivos(cabem, inicio, fim))
        linhas, cala, cala_a_crise = [x for _, x in novas], antes.get("cala_ate", 0.0), antes.get("cala_a_crise_ate", 0.0)
        crise = _crise(linhas)
        mandou = bool(novas) and (novas[0][0] >= cala or crise and novas[0][0] >= cala_a_crise)
        cala_a_recusa = antes.get("cala_a_recusa_ate", 0.0)
        mandou_a_recusa = bool(recusas) and recusas[0][0] >= cala_a_recusa
        # um e-mail só por toque, com os dois assuntos quando os dois acontecem: o envio que falha pela metade repetiria o que já saiu
        falas = []
        if mandou_a_recusa:
            falas.append(email_da_recusa([x for _, x in recusas], inicio, fim))
        if mandou:
            falas.append(email(linhas, inicio, fim))
        if falas:
            mandar(falas[0][0], "\n\n".join(corpo for _, corpo in falas))
        if novas:                    # só depois do envio: o que falhou não cala ninguém
            cala = novas[-1][0] + QUIETO_S
            cala_a_crise = cala if crise else cala_a_crise
        if recusas:
            cala_a_recusa = recusas[-1][0] + QUIETO_S
        resultado: dict[str, Any] = {"lentas": sum(MARCA in x for x in linhas), "esperas": sum(ESPERA in x for x in linhas), "mandou": mandou,
                                     "lido_ate": max(inicio, fim), "cala_ate": cala, "cala_a_crise_ate": cala_a_crise,
                                     "recusas": len(recusas), "mandou_a_recusa": mandou_a_recusa, "cala_a_recusa_ate": cala_a_recusa}
    except Exception as erro:  # noqa: BLE001 - a falha vai ao registro, e o próximo toque lê desde onde este parou
        resultado = {"erro": para_o_log(f"{type(erro).__name__}: {erro}")[:200]}
    print(f"{MINHA} {json.dumps(resultado, ensure_ascii=False)}", flush=True)
    return resultado
