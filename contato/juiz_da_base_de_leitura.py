"""O juiz da base de leitura do redator (item 0.1.4 do fluxo da compra, Decisão 110 de 22/12/2026).

Para que serve: a busca da base de leitura (contato/base_de_leitura.py) acha a compra parecida pelas palavras do objeto. Quando o
servidor escreve o pedido com outras palavras (paráfrase), a compra certa fica abaixo do limiar, e quando o pedido tem palavras de uma
compra de outro assunto, a busca diz que Contagem tem compra parecida sem ter. O juiz é o segundo passo: um modelo barato lê as 10
compras de Contagem mais perto do pedido e escolhe a que compra a mesma coisa, ou responde "nenhuma". Na prova de 22/12/2026, com as
candidatas pelas palavras, a paráfrase achada foi de 8 para 16 em 20, o texto do portal ficou em 19 de 20 (eram 20), e as compras
falsas (pedido de algo que Contagem nunca comprou que sai com compra parecida) foram de 9 para 2 em 40. O tempo mediano da chamada foi
1,9 s (p90 2,6 s), e o custo, uns US$ 0,0003 por pedido.
O que consome: as candidatas que a função do banco devolve com candidatas_do_juiz (regra 10 de contato/base_de_leitura.py) e a chave
da Anthropic, num parâmetro cifrado do SSM cujo nome vem do ambiente (CONTATO_TELA_PARAMETRO_DO_JUIZ). O Terraform só passa o nome.
Quem usa: a tela do piloto, na operação direta base_de_leitura.buscar (contato/tela_do_piloto.py, buscar_com_sentido).
A página das 3 compras (contato/tela_compras_parecidas.py) usa julgar_por_maioria, e a busca em outros órgãos
(contato/entrega_do_edital_de_fora.py) usa julgar_todas_as_iguais, que diz quais são a mesma coisa e quais são parecidas. Os nomes com que ela procura saem de
nomes_da_coisa, que a página pergunta enquanto a busca de Contagem corre.
Como se prova: tests/test_juiz_da_base_de_leitura.py (sem rede: a chamada é sempre um falso), e a prova cega no ar, feita por um
agente que não construiu a peça.

Entrada: o objeto do pedido e a lista de candidatas ({"numero", "chave_compra", "objeto"}, numeradas de 1 em diante).
Processamento: Claude Haiku 5.5 pela Messages API, sem o SDK (o pacote da tela é leve, como a rota da Anthropic em
carga_mapa/rota_do_modelo.py), pelas conexões que contato/nuvem.py mantém abertas (_abrir). O pedido de sistema é o da versão 2 da prova (uma frase curta com o motivo e, na última linha, só o
número da candidata ou só "nenhuma"), que acertou 58 das 64 formas da calibração (a versão que pedia só o número acertou 54). O
pensamento fica desligado (thinking disabled, que o Haiku 5.5 aceita no esforço padrão, medium), porque a resposta é uma frase e o
tempo conta. A escolha sai da última linha que tem texto: um número de 1 ao total de candidatas, e a palavra "nenhuma" ausente. Linha
sem número válido vale "nenhuma", como na prova.
Saída: {"modelo", "escolha" (a chave ou None), "numero" (ou None), "resposta" (até 300 caracteres), "tokens_de_entrada",
"tokens_de_saida", "custo_usd", "ms"}, ou ErroDoJuiz, sem a chave na mensagem.
"""
from __future__ import annotations

import io
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from contato.mesmas_palavras import para_o_modelo
from contato.porta_do_cpf import corta_sem_cpf, para_o_log, pedido_sem_cpf, texto_sem_cpf
from contato.respostas_guardadas import chave_da_pergunta, versao_da_pergunta



MODELO = "claude-haiku-5-5"
HOST = "api.anthropic.com"
URL = f"https://{HOST}/v1/messages"
VERSAO_DA_API = "2023-06-01"
VARIAVEL_DO_PARAMETRO = "CONTATO_TELA_PARAMETRO_DO_JUIZ"
NENHUMA = "nenhuma"              # a escolha que manda o banco tirar a compra parecida (o mesmo valor de contato/base_de_leitura.py)
# O pedido é uma frase curta e o número, mas o modelo às vezes escreve parágrafos: em 164 respostas de 23/12/2026 a mediana foi de 103 tokens com
# SISTEMA e 144 com SISTEMA_COM_PARECIDA, e a maior teve 407. Com o limite de 300 essas vinham cortadas, sem a última linha, e viravam falha. A
# pergunta fica como foi calibrada, porque trocar a frase muda as escolhas. Só se paga o que o modelo escreve, e não o limite.
MAX_TOKENS = 1000
VOTOS = 3                       # Decisão 182 (Ramon, 23/12/2026: "Cento e oitenta e dois, pode ser."): 3 respostas, e vale a maioria
PERGUNTAS_COM_PRESSA = 5        # quantas saem na busca curta com os nomes prontos (31/12/2026). Os votos continuam 3: valem as primeiras que chegam, como em VOTOS_DE_FORA e BASTAM
TEMPO_DA_CHAMADA_S = 8.0        # o pior caso da prova foi 4,4 s, e a tela tem 30 s para tudo
SISTEMA = ("Você compara o pedido de compra de um servidor da prefeitura com compras que a prefeitura já fez. Escreva "
           "uma frase curta com o motivo e, na última linha, só o número da candidata que compra a mesma coisa do pedido (o mesmo assunto, "
           "mesmo com outras palavras), ou só a palavra nenhuma quando nenhuma candidata compra a mesma coisa.")
# A pergunta da busca em outros órgãos: todas as que compram a mesma coisa, e não uma só, para o sistema abrir o documento de várias, e as que são só parecidas,
# para o cartão dizer o que cada uma é. Ela separa o serviço do material: num pedido de serviço, as compras só do material tomavam o lugar das do serviço.
# Em 25/12/2026 perdeu a frase solta com o motivo e passou a pedir todas, na ordem da lista. Em 64 pedidos, nas mesmas listas e pela mesma assinatura, a segunda de 3
# respostas chega 0,04 s depois da pergunta que estava no ar, e com a frase chegava 0,63 s depois. O acerto das iguais é o mesmo (96%).
SISTEMA_DE_FORA = (
    "Você compara o pedido de compra de um servidor da prefeitura com compras que outros órgãos já fizeram. Responda só com estas três linhas:\n"
    "O PEDIDO QUER: serviço, aluguel ou material, e qual\n"
    "IGUAIS: os números de todas as candidatas que compram a mesma coisa do pedido, na ordem da lista, ou nenhuma\n"
    "PARECIDAS: os números das que compram outra coisa do mesmo tipo, com um documento que serviria de ponto de partida, no máximo 6, ou nenhuma\n"
    "É a mesma coisa quando o produto ou o serviço principal da compra é o do pedido, mesmo com outras palavras, outra quantidade, outro lugar ou outro público. "
    "Não é quando só o assunto, a secretaria ou o lugar é o mesmo. O serviço e o material dele são coisas diferentes: a compra só do material não é igual ao pedido do serviço, nem o contrário.")
# A mesma pergunta para as compras de Contagem (28/12/2026), feita junto da que aponta a mais próxima (SISTEMA_COM_PARECIDA): a página mostra a compra em que as respostas concordam
# (contato/tela_compras_parecidas.py, _Concordancia).
SISTEMA_DE_CONTAGEM = SISTEMA_DE_FORA.replace("compras que outros órgãos já fizeram", "compras que a prefeitura já fez")
# Com a mesma lista, as 3 da tela mudavam de uma vez para a outra mais do que com outros nomes: metade delas era outra. Por isso são 5 perguntas ao mesmo tempo, e decidem as 3
# primeiras que chegam, no mesmo tempo da segunda de 3. Em 49 pedidos, a compra que as 3 chamaram de igual é a mesma coisa em 97 de cada 100, a de 2 iguais e 1 parecida em
# 88, a de 1 igual e 2 parecidas em 69 e a que só uma citou em 24.
VOTOS_DE_FORA, BASTAM = 5, 3
# Os nomes com que a busca em outros órgãos procura, além do pedido inteiro (25/12/2026). O servidor escreve com as palavras dele, e o edital com outras. A linha
# COMUM é para o pedido que ninguém comprou: ela traz a compra que serve de ponto de partida, como "limpeza de fachadas" para o robô que limpa janelas.
SISTEMA_DOS_NOMES = (
    "Você ajuda a achar compras públicas parecidas com o pedido de um servidor de prefeitura. Diga só o nome da coisa que ele quer comprar ou contratar, sem o motivo, o lugar nem quem vai usar, "
    "em quatro linhas curtas, de 1 a 6 palavras cada:\nEDITAL: como ela sai no título de um edital\nPOPULAR: o nome popular dela\nOUTRO: outro nome que um edital usa para ela\n"
    "COMUM: a compra mais comum nas prefeituras que faz o mesmo papel dela, em 2 a 4 palavras")
# Com uma resposta só, 2 de 64 pedidos ficavam sem nenhuma compra certa na lista que o modelo lê, e com três nenhum. Com cinco as certas são as mesmas, e a lista muda menos
# de uma vez para a outra: em 81 pedidos, 59 de cada 100 compras dela se repetem, contra 52 com três. Mais nomes na busca, em vez de mais respostas, faziam a lista mudar mais.
VOTOS_DOS_NOMES, QUANTOS_NOMES = 5, 3
TEMPO_DOS_NOMES_S = 4.0
TAMANHO_DO_NOME = 120
# A pergunta da página das 3 compras, com a terceira resposta (Decisão 191, 23/12/2026: "191 sim"). O redator segue com SISTEMA, de duas respostas.
IGUAL, PARECIDA = "igual", "parecida"
# Com o pensamento desligado, o modelo começava pela resposta e quase nunca dizia parecida (0 de 4 no ar em 23/12/2026). Por isso ele preenche a
# comparação linha a linha, e o resultado é a última. Medida no Mac em 23/12/2026, com o pensamento desligado: parecida em 11 de 12 pedidos novos, e
# 1 de 12 com a pergunta de antes.
SISTEMA_COM_PARECIDA = (
    "Você compara o pedido de compra de um servidor da prefeitura com compras que a prefeitura já fez. Ache a candidata mais próxima do pedido e "
    "responda só com estas cinco linhas, curtas:\n"
    "PEDIDO: o que o pedido quer comprar\nMAIS PRÓXIMA: o número da candidata\nELA COMPRA: o que a candidata comprou\n"
    "DIFERENÇA: o que o pedido quer e ela não comprou, ou nada\nRESULTADO: igual, parecida ou diferente\n"
    "Igual: o assunto é o mesmo, ainda que com outras palavras, menos detalhes, outra quantidade ou outra forma de contratar. "
    "Parecida: é outra coisa do mesmo tipo, e o documento dela serviria de ponto de partida, como um produto que cumpre a mesma função, ou o mesmo "
    "serviço com outro tema, para outro público ou em outro lugar. "
    "Diferente: só a área ou o público é o mesmo, ou nem isso.")
# muda junto com o modelo ou a pergunta, e entra no nome da resposta guardada (contato/respostas_guardadas.py)
RESUMO_DA_PERGUNTA = versao_da_pergunta(SISTEMA_COM_PARECIDA, MODELO, VOTOS)
MAX_TOKENS_COM_PARECIDA = 600    # as cinco linhas têm uns 190 tokens, e 1 em 153 passou de 300 na medida de 23/12/2026
PRECOS = Path(__file__).resolve().parent / "precos_modelo.json"
PAIS_DO_MODELO = "us"            # o texto do pedido é processado só nos Estados Unidos. Sem este campo, o serviço usa qualquer país em que ele tem máquina
AUMENTO_DO_PAIS = 1.1            # o preço da chamada presa a um país, contra o da tabela
NUMERO = re.compile(r"\b(\d{1,2})\b")

_chave: dict[str, str] = {}     # a chave que esta cópia da função leu, só na memória, nunca em saída
_lida_em: dict[str, float] = {}
VALE_POR_S, QUEM_AQUECE_RELE_S = 600, 200       # trocar o valor no cofre basta: em 10 minutos toda cópia já usa o novo, e quem relê é o toque, e não a pessoa


class ErroDoJuiz(RuntimeError):
    """O juiz não respondeu (sem chave, erro da Anthropic, tempo esgotado, recusa ou resposta cortada). A mensagem nunca traz a chave."""


def pergunta(objeto: str, candidatas: list[dict[str, Any]]) -> str:
    """O texto que o modelo lê: o pedido, com as mesmas palavras sempre escritas do mesmo jeito, e as candidatas numeradas, cada objeto numa linha só e sem CPF."""
    linhas = [f"{c['numero']}. {texto_sem_cpf(' '.join(str(c['objeto'] or '').split()))}" for c in candidatas]
    return f"Pedido: {para_o_modelo(texto_sem_cpf(objeto))}\n\nCandidatas:\n" + "\n".join(linhas) + "\n\nResposta:"


def nomes_da_coisa(objeto: str, chave: str, chamada: Callable[[str, dict], dict] | None = None) -> dict[str, Any]:
    """Uma resposta com os nomes da coisa que o pedido quer: {"nomes" (até 3), "comum" (o da compra mais comum que faz o mesmo papel, ou None), "custo_usd"}. Levanta
    ErroDoJuiz quando o modelo não respondeu."""
    dado = (chamada or (lambda chave, pedido: chamar(chave, pedido, tempo=TEMPO_DOS_NOMES_S)))(chave, {
        "model": MODELO, "inference_geo": PAIS_DO_MODELO, "max_tokens": 200, "system": SISTEMA_DOS_NOMES, "thinking": {"type": "disabled"},
        "messages": [{"role": "user", "content": f"Pedido: {para_o_modelo(texto_sem_cpf(objeto))}"}]})
    ditos = {qual.upper(): " ".join(re.sub(r"[^\w\s-]", " ", nome.lower()).split())[:TAMANHO_DO_NOME].strip()
             for qual, nome in re.findall(r"^\W*(EDITAL|POPULAR|OUTRO|COMUM)[^\w\n]+(.*)$", _texto_da_resposta(dado), re.IGNORECASE | re.MULTILINE)}
    ditos = {qual: nome for qual, nome in ditos.items() if len(re.sub(r"[\W\d_]", "", nome)) >= 3}
    return {"nomes": list(dict.fromkeys(ditos[q] for q in ("EDITAL", "POPULAR", "OUTRO") if q in ditos)), "comum": ditos.get("COMUM"),
            "custo_usd": round(custo_em_dolar(dado.get("usage") or {}), 8)}


def chave_dos_nomes(objeto: str) -> str:
    """O nome da resposta guardada: o modelo, a pergunta dos nomes e as palavras do pedido. Quando um deles muda, a pergunta é feita de novo."""
    return chave_da_pergunta("nomes_da_coisa", objeto, versao=versao_da_pergunta(SISTEMA_DOS_NOMES, MODELO, VOTOS_DOS_NOMES, QUANTOS_NOMES))


def juntar_os_nomes(respostas: list[dict[str, Any]]) -> dict[str, Any]:
    """Os nomes que mais respostas deram, até QUANTOS_NOMES, e o comum mais citado: {"nomes", "comum", "custo_usd"}. No empate vale o que elas puseram mais na frente."""
    citados = Counter(n for r in respostas for n in r["nomes"])
    lugar = {n: min(r["nomes"].index(n) for r in respostas if n in r["nomes"]) for n in citados}
    comuns = Counter(r["comum"] for r in respostas if r["comum"])
    return {"nomes": sorted(citados, key=lambda n: (-citados[n], lugar[n], n))[:QUANTOS_NOMES], "comum": min(comuns, key=lambda n: (-comuns[n], n), default=None),
            "custo_usd": _custo_de_todos(respostas, VOTOS_DOS_NOMES)}


def nomes_por_maioria(objeto: str, chave: str, chamada: Callable[[str, dict], dict] | None = None) -> dict[str, Any]:
    """VOTOS_DOS_NOMES respostas ao mesmo tempo, juntas (juntar_os_nomes) assim que BASTAM delas chegam, porque quem chama espera por elas. A que falha não conta, e sem
    nenhuma levanta ErroDoJuiz: a busca sai só com o pedido. "inteira" diz se as BASTAM chegaram: com menos, os nomes servem à página da vez, e não se guardam."""
    respostas, erro = [], None
    fila = ThreadPoolExecutor(VOTOS_DOS_NOMES)
    for pronta in as_completed([fila.submit(nomes_da_coisa, objeto, chave, chamada) for _ in range(VOTOS_DOS_NOMES)]):
        try:
            respostas.append(pronta.result())
        except ErroDoJuiz as falha:
            erro = falha
        if len(respostas) == BASTAM:
            break
    fila.shutdown(wait=False)
    if not respostas:
        raise erro or ErroDoJuiz("nenhuma resposta")
    return {**juntar_os_nomes(respostas), "inteira": len(respostas) == BASTAM}


def corpo(objeto: str, candidatas: list[dict[str, Any]], sistema: str = SISTEMA) -> dict[str, Any]:
    return {"model": MODELO, "inference_geo": PAIS_DO_MODELO, "max_tokens": MAX_TOKENS_COM_PARECIDA if sistema == SISTEMA_COM_PARECIDA else MAX_TOKENS, "system": sistema, "thinking": {"type": "disabled"},
            "messages": [{"role": "user", "content": pergunta(objeto, candidatas)}]}


def escolha(resposta: str, candidatas: list[dict[str, Any]]) -> dict[str, Any] | None:
    """A candidata escolhida, pela última linha com texto, ou None ("nenhuma", ou nenhum número de 1 ao total)."""
    final = ([linha for linha in resposta.splitlines() if linha.strip()] or [""])[-1]
    achado = NUMERO.search(final)
    if achado is None or "nenhuma" in final.lower():
        return None
    return next((c for c in candidatas if c["numero"] == int(achado.group(1))), None)


def _linha(resposta: str, nome: str) -> str:
    achado = re.search(rf"^\W*{nome}\W+(.*)$", resposta, re.IGNORECASE | re.MULTILINE)
    return achado[1].strip().lower() if achado else ""


def escolhas(resposta: str, candidatas: list[dict[str, Any]]) -> tuple[list[int], list[int]]:
    """(as iguais, as parecidas) da pergunta dos outros órgãos: os números de cada linha que são de alguma candidata, na ordem em que o modelo os escreveu. A
    que está nas duas conta como igual. Sem número na linha das iguais, ela tem de começar por "nenhuma". Senão levanta ErroDoJuiz: resposta fora do formato não conta como
    "nenhuma". Em 11 de 3.892 respostas o modelo repetiu ali o texto da pergunta (25/12/2026)."""
    linhas = {nome.upper(): numeros for nome, numeros in re.findall(r"^\W*(IGUAIS|PARECIDAS)[^\w\n]+(.*)$", resposta, re.IGNORECASE | re.MULTILINE)}
    if not NUMERO.search(linhas.get("IGUAIS", "")) and not linhas.get("IGUAIS", "").strip().lower().startswith("nenhum"):
        raise ErroDoJuiz("a resposta veio fora do formato")
    da_lista = {c["numero"] for c in candidatas}
    iguais, parecidas = ([n for n in dict.fromkeys(map(int, NUMERO.findall(linhas.get(nome, "")))) if n in da_lista] for nome in ("IGUAIS", "PARECIDAS"))
    return iguais, [n for n in parecidas if n not in iguais]


def veredito(resposta: str, candidatas: list[dict[str, Any]]) -> tuple[str, dict[str, Any] | None]:
    """As cinco linhas da pergunta de três respostas: igual ou parecida, com a candidata, ou nenhuma (o "diferente"). Sem o resultado, ou com igual
    ou parecida sem o número de uma candidata, levanta ErroDoJuiz, porque resposta fora do formato não pode contar como "nenhuma"."""
    resultado, numero = _linha(resposta, "RESULTADO"), NUMERO.search(_linha(resposta, "MAIS PR[ÓO]XIMA"))
    if resultado.startswith("diferente"):
        return NENHUMA, None
    achada = next((c for c in candidatas if numero and c["numero"] == int(numero.group(1))), None)
    qual = next((q for q in (IGUAL, PARECIDA) if resultado.startswith(q)), None)
    if qual is None or achada is None:
        raise ErroDoJuiz("a resposta veio fora do formato")
    return qual, achada


def custo_em_dolar(uso: dict[str, Any]) -> float:
    """O custo da chamada pelo uso que a Anthropic devolve, com o preço da primeira faixa do Haiku 5.5 (contato/precos_modelo.json)."""
    faixa = json.loads(PRECOS.read_text(encoding="utf-8"))["modelos"][MODELO]["faixas"][0]
    criado = uso.get("cache_creation") or {}
    soma = (uso.get("input_tokens", 0) * faixa["entrada"] + uso.get("cache_read_input_tokens", 0) * faixa["cache_leitura"]
            + criado.get("ephemeral_5m_input_tokens", 0) * faixa["cache_escrita_5m"]
            + criado.get("ephemeral_1h_input_tokens", 0) * faixa["cache_escrita_1h"] + uso.get("output_tokens", 0) * faixa["saida"])
    return soma / 1e6 * (AUMENTO_DO_PAIS if uso.get("inference_geo") == PAIS_DO_MODELO else 1)      # a resposta diz em que país a chamada rodou


def _abrir(requisicao: urllib.request.Request, timeout: float) -> io.BytesIO:
    """O POST por uma conexão da reserva (contato/nuvem.py), que a tela abre enquanto a busca corre, em vez de um aperto de mão novo por pergunta. A
    conexão guardada pode ter caído do outro lado: aí a pergunta vai de novo, uma vez, numa nova. A resposta de erro sai como no urllib."""
    from contato import nuvem  # só aqui: o teste passa um `abre` falso
    for tentativa in (1, 2):
        try:
            with nuvem.conexao(requisicao.host) as con:
                con.sock.settimeout(timeout)
                con.request("POST", requisicao.selector, body=requisicao.data, headers=dict(requisicao.header_items()))
                resposta, dados = nuvem.resposta_inteira(con)
            break
        except (ConnectionError, ssl.SSLError):
            if tentativa == 2:
                raise
    if resposta.status >= 400:
        raise urllib.error.HTTPError(requisicao.full_url, resposta.status, resposta.reason, resposta.headers, io.BytesIO(dados))
    return io.BytesIO(dados)


def aquecer(parametro: str) -> None:
    """Lê a chave e abre as conexões das VOTOS perguntas antes de elas saírem."""
    from contato import nuvem
    chave_do_parametro(parametro, vale_por_s=QUEM_AQUECE_RELE_S)
    nuvem.abrir_antes(HOST, VOTOS)


FUSO = timezone(timedelta(hours=-3))
# {o texto de sistema: o nome da pergunta na tela Custo de IA}. contato/juiz_dos_precos.py põe as dele. Pergunta sem nome reprova em tests/test_custo_de_tudo_no_banco.py
TAREFAS = {SISTEMA: "escolha_da_compra", SISTEMA_COM_PARECIDA: "escolha_da_compra", SISTEMA_DE_CONTAGEM: "escolha_da_compra", SISTEMA_DE_FORA: "escolha_em_outros_orgaos", SISTEMA_DOS_NOMES: "nomes_da_coisa"}


def chamar(chave: str, pedido: dict[str, Any], abre: Callable = _abrir, tempo: float = TEMPO_DA_CHAMADA_S) -> dict:
    """Uma chamada à Messages API, com o custo anotado. A que falhou também vira linha, sem custo. Quem atende o pedido grava (carga_mapa/rodada.py, gravar_chamadas)."""
    from carga_mapa import rodada  # só aqui: a partida da tela não paga a importação
    pedido = pedido_sem_cpf(pedido)
    chamada = {"tarefa": TAREFAS.get(str(pedido.get("system")), "pergunta_sem_nome"), "tipo": "leitura", "modelo": MODELO, "inicio": datetime.now(FUSO).isoformat(timespec="seconds")}
    uso, falha = {}, {"estado": "falhou"}
    try:
        dado = _responder(chave, pedido, abre, tempo)
        uso, falha = dado.get("usage") or {}, {}
        return dado
    except ErroDoJuiz as erro:
        falha["erro"] = para_o_log(erro)[:300]
        raise
    finally:
        rodada.anotar_gasto_da_chave(custo_em_dolar(uso), "escolha das compras", {**chamada, "uso": tokens(uso), **falha})


def tokens(uso: dict[str, Any]) -> dict[str, int]:
    """Os tokens da resposta com os nomes da tabela do custo (contato/registro.py, CAMPOS_USO)."""
    return {nome: int(uso.get(campo) or 0) for nome, campo in (("entrada", "input_tokens"), ("saida", "output_tokens"), ("cache_lidos", "cache_read_input_tokens"),
                                                              ("cache_escritos", "cache_creation_input_tokens"))}


def _responder(chave: str, pedido: dict[str, Any], abre: Callable, tempo: float) -> dict:
    """O erro traz o status e o texto da Anthropic, nunca o cabeçalho com a chave."""
    if not chave:
        raise ErroDoJuiz("a chave veio vazia do parametro")
    requisicao = urllib.request.Request(URL, data=json.dumps(pedido, ensure_ascii=False).encode("utf-8"), method="POST",
                                        headers={"x-api-key": chave, "anthropic-version": VERSAO_DA_API, "content-type": "application/json"})
    try:
        with abre(requisicao, timeout=tempo) as resposta:
            dado = json.loads(resposta.read())
    except urllib.error.HTTPError as erro:
        try:
            dito = (json.loads(erro.read()) or {}).get("error") or {}
        except Exception:  # noqa: BLE001 - o corpo do erro pode não ser JSON
            dito = {}
        _a_chave_nao_paga(erro.code, dito)
        raise ErroDoJuiz(para_o_log(f"HTTP {erro.code} {dito.get('type', '')}: {dito.get('message', '')}")[:300].replace(chave, "[oculto]")) from None
    except Exception as erro:  # noqa: BLE001 - rede, tempo esgotado ou resposta que não é JSON
        raise ErroDoJuiz(f"{type(erro).__name__}"[:300]) from None
    if not isinstance(dado, dict):
        raise ErroDoJuiz("a resposta nao e um objeto JSON")
    return dado


def _a_chave_nao_paga(status: int, dito: dict[str, Any]) -> None:
    """Sem crédito, ou com a chave recusada: a próxima pergunta relê o cofre, porque a chave nova pode já estar lá, e o redator manda o e-mail (contato/gasto_da_chave.py)."""
    from contato import gasto_da_chave, nuvem
    motivo, redator = gasto_da_chave.motivo_da_chave(status, dito), os.environ.get("CONTATO_TELA_FUNCAO_REDATOR", "")
    if motivo:
        _lida_em.update(dict.fromkeys(_lida_em, float("-inf")))
    if motivo and redator:
        try:
            nuvem.disparar(redator, {"op": "redator.sem_credito", "motivo": motivo})
        except nuvem.NuvemErro:       # o redator percebe sozinho no próximo documento
            pass


def chave_do_parametro(nome: str, ler: Callable[..., str] | None = None, vale_por_s: float = VALE_POR_S) -> str:
    """A chave da Anthropic, lida do SSM e guardada só na memória, por até `vale_por_s`. Se a releitura falha, vale a que já estava."""
    if nome not in _chave or time.monotonic() - _lida_em.setdefault(nome, time.monotonic()) > vale_por_s:
        if ler is None:
            from contato import nuvem  # só aqui: o teste passa um leitor falso
            ler = nuvem.ler_parametro
        try:
            _chave[nome] = ler(nome, decifrar=True)
        except Exception as erro:  # noqa: BLE001 - a mensagem do leitor já vem sem o valor
            if nome not in _chave:
                raise ErroDoJuiz(f"chave nao lida: {para_o_log(erro)[:200]}") from None
        _lida_em[nome] = time.monotonic()
    return _chave[nome]


def _texto_da_resposta(dado: dict[str, Any]) -> str:
    """O texto inteiro que o modelo escreveu. A resposta cortada e a vazia levantam ErroDoJuiz."""
    if dado.get("stop_reason") != "end_turn":
        raise ErroDoJuiz(f"o modelo parou por {dado.get('stop_reason')!r}")
    texto = "".join(b.get("text", "") for b in dado.get("content") or [] if isinstance(b, dict) and b.get("type") == "text").strip()
    if not texto:
        raise ErroDoJuiz("o modelo respondeu sem texto")
    return texto


def julgar(objeto: str, candidatas: list[dict[str, Any]], chave: str, chamada: Callable[[str, dict], dict] | None = None, *,
           com_parecida: bool = False) -> dict[str, Any]:
    """A escolha do juiz para um pedido. Levanta ErroDoJuiz quando o modelo não deu uma resposta inteira. Com `com_parecida`, a pergunta é a de três
    respostas: "veredito" diz qual foi, "escolha" só vem na igual, e a parecida vem em "parecida"."""
    if not candidatas:
        raise ErroDoJuiz("sem candidatas")
    inicio = time.perf_counter()
    dado = (chamada or chamar)(chave, corpo(objeto, candidatas, SISTEMA_COM_PARECIDA if com_parecida else SISTEMA))
    ms = round((time.perf_counter() - inicio) * 1000, 1)
    texto = _texto_da_resposta(dado)
    uso = dado.get("usage") or {}
    qual, achada = veredito(texto, candidatas) if com_parecida else (IGUAL, escolha(texto, candidatas))
    escolhida = achada if qual == IGUAL else None
    tres = {"veredito": qual, "parecida": achada["chave_compra"] if qual == PARECIDA else None} if com_parecida else {}
    return {"modelo": dado.get("model", MODELO), **tres, "escolha": escolhida["chave_compra"] if escolhida else None,
            "numero": escolhida["numero"] if escolhida else None, "resposta": para_o_log(texto)[:300],
            "tokens_de_entrada": uso.get("input_tokens", 0) + uso.get("cache_read_input_tokens", 0) + uso.get("cache_creation_input_tokens", 0),
            "tokens_de_saida": uso.get("output_tokens", 0), "custo_usd": round(custo_em_dolar(uso), 8), "ms": ms}


def _maioria(votos: list[dict[str, Any]], candidatas: list[dict[str, Any]]) -> tuple[str, str | None]:
    """O que mais da metade das respostas sustenta. Igual pede a mesma compra na maioria. Parecida pede que a maioria tenha dito igual ou parecida, e
    a compra é a mais citada por elas. No empate vale a que teve voto de igual, e depois a que vem primeiro na lista, e nunca a resposta que chegou
    antes. O resto é nenhuma. Assim, uma igual, uma parecida e uma nenhuma dão parecida."""
    iguais = Counter(v["escolha"] for v in votos if v["veredito"] == IGUAL).most_common(1)
    if iguais and iguais[0][1] * 2 > len(votos):
        return IGUAL, iguais[0][0]
    perto = [v["escolha"] or v["parecida"] for v in votos if v["veredito"] != NENHUMA]
    if len(perto) * 2 > len(votos):
        citadas, com_igual = Counter(perto), {v["escolha"] for v in votos if v["veredito"] == IGUAL}
        lugar = {c["chave_compra"]: n for n, c in enumerate(candidatas)}
        return PARECIDA, min(citadas, key=lambda k: (-citadas[k], k not in com_igual, lugar.get(k, len(lugar))))
    return NENHUMA, None


def _uma_com_todas(objeto: str, candidatas: list[dict[str, Any]], chave: str, chamada: Callable[[str, dict], dict], sistema: str) -> dict[str, Any]:
    """Uma resposta da pergunta que diz todas as iguais e as parecidas, dos outros órgãos ou de Contagem."""
    dado = chamada(chave, corpo(objeto, candidatas, sistema))
    texto = _texto_da_resposta(dado)
    uso = dado.get("usage") or {}
    iguais, parecidas = escolhas(texto, candidatas)
    return {"modelo": dado.get("model", MODELO), "iguais": iguais, "parecidas": parecidas, "resposta": para_o_log(texto)[:300],
            "tokens_de_saida": uso.get("output_tokens", 0), "custo_usd": round(custo_em_dolar(uso), 8)}


def julgar_todas_as_iguais(objeto: str, candidatas: list[dict[str, Any]], chave: str, chamada: Callable[[str, dict], dict] | None = None, *,
                           prazo_s: float | None = None) -> dict[str, Any]:
    """A pergunta da busca em outros órgãos, VOTOS_DE_FORA vezes ao mesmo tempo (Decisão 218), decidida pelas BASTAM primeiras que chegam. Saída: os números das "iguais", que
    mais da metade delas chamou de igual, das "parecidas", que mais da metade citou numa das duas linhas, e das "duvidosas", que só a minoria citou. Em cada lista a mais
    bem votada vem antes, com a igual valendo 2 e a parecida 1, e no empate vale a ordem das candidatas. "escolha" é a chave da primeira igual. A resposta que falha ou passa de
    `prazo_s` não vota, e sem nenhuma levanta ErroDoJuiz."""
    votos, erro, ms = _votar(lambda: _uma_com_todas(objeto, candidatas, chave, chamada or chamar, SISTEMA_DE_FORA), candidatas, prazo_s, lambda votos: len(votos) >= BASTAM, VOTOS_DE_FORA)
    de_igual = Counter(n for v in votos for n in v["iguais"])
    citadas = de_igual + Counter(n for v in votos for n in v["parecidas"])
    na_ordem = sorted(citadas, key=lambda n: (-citadas[n] - de_igual[n], n))
    iguais = [n for n in na_ordem if de_igual[n] * 2 > len(votos)]
    parecidas = [n for n in na_ordem if n not in iguais and citadas[n] * 2 > len(votos)]
    return {"modelo": votos[0]["modelo"], "iguais": iguais, "parecidas": parecidas, "duvidosas": [n for n in na_ordem if n not in iguais and n not in parecidas],
            "escolha": next((c["chave_compra"] for c in candidatas if iguais and c["numero"] == iguais[0]), None), "resposta": votos[0]["resposta"], "votos": [v["iguais"] for v in votos],
            "tokens_de_saida": max(v["tokens_de_saida"] for v in votos), **({"falhas": para_o_log(erro)[:200]} if erro else {}),
            "ms": ms, "custo_usd": _custo_de_todos(votos, VOTOS_DE_FORA)}


def chave_das_iguais(objeto: str, candidatas: list[dict[str, Any]]) -> str:
    """O nome da resposta guardada de iguais_de_contagem: as palavras do pedido e a lista que o modelo lê."""
    versao = versao_da_pergunta(SISTEMA_DE_CONTAGEM, MODELO, VOTOS_DE_FORA, BASTAM)
    return chave_da_pergunta("iguais_de_contagem", objeto, [[c["chave_compra"], c["objeto"]] for c in candidatas], versao=versao)


def iguais_de_contagem(objeto: str, candidatas: list[dict[str, Any]], chave: str, chamada: Callable[[str, dict], dict] | None = None, *, prazo_s: float | None = None) -> dict[str, Any]:
    """Quais das compras de Contagem são a mesma coisa que o pedido, e quais são parecidas, em VOTOS_DE_FORA respostas ao mesmo tempo, das quais valem as BASTAM primeiras. Saída: em "iguais" e em
    "parecidas", as chaves que cada resposta disse, uma lista por resposta, porque quem monta a lista conta em quantas a compra está. "inteira" diz se as BASTAM chegaram. Sem nenhuma, levanta ErroDoJuiz."""
    votos, _, ms = _votar(lambda: _uma_com_todas(objeto, candidatas, chave, chamada or chamar, SISTEMA_DE_CONTAGEM), candidatas, prazo_s, lambda votos: len(votos) >= BASTAM, VOTOS_DE_FORA)
    da = {c["numero"]: c["chave_compra"] for c in candidatas}
    return {**{qual: [[da[n] for n in v[qual]] for v in votos] for qual in ("iguais", "parecidas")}, "inteira": len(votos) >= BASTAM, "ms": ms, "custo_usd": _custo_de_todos(votos, VOTOS_DE_FORA)}


def _custo_de_todos(votos: list[dict[str, Any]], quantas: int = VOTOS) -> float:
    """O que as `quantas` respostas custam: a que não foi esperada também é cobrada, e conta pela média das que chegaram."""
    return round(sum(v["custo_usd"] for v in votos) / len(votos) * quantas, 8)


def _votar(uma: Callable[[], dict[str, Any]], candidatas: list[dict[str, Any]], prazo_s: float | None,
           basta: Callable[[list[dict[str, Any]]], bool], quantas: int = VOTOS) -> tuple[list[dict[str, Any]], ErroDoJuiz | None, float]:
    """`quantas` respostas ao mesmo tempo, até `basta` ou até o prazo: (as que chegaram, o último erro, quanto levou). Sem nenhuma, levanta ErroDoJuiz."""
    if not candidatas:
        raise ErroDoJuiz("sem candidatas")
    inicio = time.perf_counter()
    votos: list[dict[str, Any]] = []
    erro: ErroDoJuiz | None = None
    fila = ThreadPoolExecutor(quantas)
    try:
        for pronta in as_completed([fila.submit(uma) for _ in range(quantas)], timeout=prazo_s):
            try:
                votos.append(pronta.result())
            except ErroDoJuiz as falha:
                erro = falha
                continue
            if basta(votos):
                break
    except TimeoutError:
        erro = ErroDoJuiz("o modelo passou do prazo")
    finally:
        fila.shutdown(wait=False)
    if not votos:
        raise erro or ErroDoJuiz("nenhuma resposta")
    return votos, erro, round((time.perf_counter() - inicio) * 1000, 1)


def julgar_por_maioria(objeto: str, candidatas: list[dict[str, Any]], chave: str, chamada: Callable[[str, dict], dict] | None = None, *,
                       prazo_s: float | None = None, perguntas: int = VOTOS) -> dict[str, Any]:
    """A pergunta de três respostas (igual, parecida ou nenhuma), VOTOS vezes ao mesmo tempo, porque o modelo às vezes muda de resposta com a mesma
    lista. Volta assim que duas dizem o mesmo, sem esperar a que falta. A resposta que falha não vota. O custo soma as que chegaram e conta a
    que falta pela média delas, porque ela também é cobrada. Saída: "veredito", "escolha" (só na igual), "parecida" e "votos".
    Com `prazo_s`, a resposta que não chegou até lá não vota, e sem nenhuma levanta ErroDoJuiz. Sem ele a espera é a de cada chamada.
    Com mais `perguntas` do que VOTOS, votam só as VOTOS primeiras que chegam, e a página não espera a mais lenta (PERGUNTAS_COM_PRESSA)."""
    votos, _, ms = _votar(lambda: julgar(objeto, candidatas, chave, chamada, com_parecida=True), candidatas, prazo_s,
                          lambda votos: Counter((v["veredito"], v["escolha"] or v["parecida"]) for v in votos).most_common(1)[0][1] * 2 > VOTOS or len(votos) >= VOTOS, perguntas)
    qual, compra = _maioria(votos, candidatas)
    return {"modelo": votos[0]["modelo"], "veredito": qual, "escolha": compra if qual == IGUAL else None, "parecida": compra if qual == PARECIDA else None,
            "votos": [" ".join(filter(None, (v["veredito"], v["escolha"] or v["parecida"]))) for v in votos], "ms": ms,
            "custo_usd": _custo_de_todos(votos, perguntas)}


def inteira(decisao: dict[str, Any]) -> bool:
    """Se a escolha de julgar_por_maioria pode ser guardada: as VOTOS respostas chegaram, ou duas dizem o mesmo. Com menos do que isso ela serve à página da vez, e só."""
    votos = decisao.get("votos")
    return votos is None or len(votos) == VOTOS or bool(votos) and Counter(votos).most_common(1)[0][1] * 2 > VOTOS


# A relação de cada compra de Contagem da tela com o pedido, para a etiqueta do cartão (26/12/2026), perguntada depois que os cartões saíram. É a mesma pergunta que escolhe as 3
# (SISTEMA_COM_PARECIDA), com uma compra por vez. Com duas na mesma pergunta a resposta seguia o lugar da compra na lista e acertava 39 de 62. Com uma acerta de 57 a 59, e o texto
# cortado abaixo acerta o mesmo que o inteiro. O começo do termo de referência na pergunta não ajudou.
LETRAS_DO_PEDIDO_NA_RELACAO, LETRAS_DA_COMPRA_NA_RELACAO = 300, 150
RESPOSTAS_DA_RELACAO, TENTATIVAS_DA_RELACAO = 2, 3
RELACAO_COM_PRESSA = 3           # quantas saem de cada compra na busca curta com os nomes prontos, em que a página espera por elas


def chave_da_relacao(objeto: str, da_compra: str) -> str:
    """O nome da resposta guardada desta relação: as palavras do pedido e o texto da compra que o modelo lê. A versão diz quantas respostas ela junta e que guarda a dúvida: a guardada
    antes de 28/12/2026 não dizia se as duas discordaram, e não serve mais."""
    versao = versao_da_pergunta(SISTEMA_COM_PARECIDA, MODELO, RESPOSTAS_DA_RELACAO, "com a duvida")
    return chave_da_pergunta("relacao", corta_sem_cpf(para_o_modelo(objeto), LETRAS_DO_PEDIDO_NA_RELACAO), corta_sem_cpf(da_compra, LETRAS_DA_COMPRA_NA_RELACAO), versao=versao)


def _uma_relacao(objeto: str, compra: dict[str, Any], chave: str, chamada: Callable[[str, dict], dict] | None, ate: float) -> tuple[str | None, float]:
    """(igual, parecida, nenhuma ou None quando não se sabe, custo) de uma resposta. A que falha é pedida de novo enquanto há prazo."""
    candidata = [{"numero": 1, "chave_compra": compra["chave"], "objeto": corta_sem_cpf(str(compra["objeto"]), LETRAS_DA_COMPRA_NA_RELACAO)}]
    for _ in range(TENTATIVAS_DA_RELACAO - 1):
        if time.perf_counter() > ate:
            break
        try:
            r = julgar(corta_sem_cpf(para_o_modelo(objeto), LETRAS_DO_PEDIDO_NA_RELACAO), candidata, chave, chamada, com_parecida=True)
            return r["veredito"], r["custo_usd"]
        except ErroDoJuiz:
            continue
    return None, 0.0


def _juntar_as_duas(ditas: list[str | None]) -> str | None:
    """Só vale igual ou nenhuma quando as duas respostas dizem o mesmo. Na dúvida é parecida, porque o erro que importa é esconder uma compra que serve."""
    if PARECIDA in ditas or len(set(ditas) - {None}) == 2:
        return PARECIDA
    return None if None in ditas else ditas[0]


def relacoes(objeto: str, compras: list[dict[str, Any]], chave: str, chamada: Callable[[str, dict], dict] | None = None, *, prazo_s: float, perguntas: int = RESPOSTAS_DA_RELACAO) -> dict[str, Any]:
    """{"relacao": {chave da compra: igual, parecida ou nenhuma}, "custo_usd", "ms"} das `compras` ({"chave", "objeto"}), cada uma na sua pergunta e todas ao mesmo tempo. A de que
    não vieram as respostas não aparece, e depois de `prazo_s` nenhuma pergunta nova sai. Sem nenhuma relação, levanta ErroDoJuiz. Com mais `perguntas` por compra do que RESPOSTAS_DA_RELACAO,
    valem as primeiras que chegam (RELACAO_COM_PRESSA)."""
    inicio = time.perf_counter()
    prontas: list[list[str]] = [[] for _ in compras]          # as respostas de cada compra, na ordem em que chegam
    custos: list[float] = []
    # as respostas de cada compra saem juntas, porque a página espera por elas antes de mostrar a lista
    fila = ThreadPoolExecutor(max(1, len(compras) * perguntas))
    de_qual = {fila.submit(_uma_relacao, objeto, c, chave, chamada, inicio + prazo_s): i for i, c in enumerate(compras) for _ in range(perguntas)}
    for lidas, pronta in enumerate(as_completed(de_qual), 1):
        qual, custo = pronta.result()
        if qual is not None:
            prontas[de_qual[pronta]].append(qual)
            custos.append(custo)
        if all(len(p) >= RESPOSTAS_DA_RELACAO for p in prontas):
            break
    fila.shutdown(wait=False)
    ditas = [_juntar_as_duas([*p, *[None] * RESPOSTAS_DA_RELACAO][:RESPOSTAS_DA_RELACAO]) for p in prontas]
    saida = {c["chave"]: qual for c, qual in zip(compras, ditas, strict=True) if qual is not None}
    if not saida:
        raise ErroDoJuiz("nenhuma resposta sobre as compras de Contagem")
    duvida = [c["chave"] for c, p in zip(compras, prontas, strict=True) if NENHUMA in p[:RESPOSTAS_DA_RELACAO] and len({*p[:RESPOSTAS_DA_RELACAO], *([None] if len(p) < RESPOSTAS_DA_RELACAO else [])}) > 1]
    return {"relacao": saida, "duvida": duvida, "custo_usd": round(sum(custos) * (1 + (len(de_qual) - lidas) / len(custos)), 8), "ms": round((time.perf_counter() - inicio) * 1000, 1)}
