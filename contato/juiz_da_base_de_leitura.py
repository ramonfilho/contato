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
(contato/entrega_do_edital_de_fora.py) também, com a pergunta de duas respostas.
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
import re
import ssl
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from contato.porta_do_cpf import para_o_log, texto_sem_cpf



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
TEMPO_DA_CHAMADA_S = 8.0        # o pior caso da prova foi 4,4 s, e a tela tem 30 s para tudo
SISTEMA = ("Você compara o pedido de compra de um servidor da prefeitura com compras que a prefeitura já fez. Escreva "
           "uma frase curta com o motivo e, na última linha, só o número da candidata que compra a mesma coisa do pedido (o mesmo assunto, "
           "mesmo com outras palavras), ou só a palavra nenhuma quando nenhuma candidata compra a mesma coisa.")
# A pergunta da página das 3 compras, com a terceira resposta (Decisão 191, 23/12/2026: "191 sim"). O redator e a busca em outros órgãos seguem
# com SISTEMA, de duas respostas.
IGUAL, PARECIDA = "igual", "parecida"
# Com o pensamento desligado, o modelo começava pela resposta e quase nunca dizia parecida (0 de 4 no ar em 23/12/2026). Por isso ele preenche a
# comparação linha a linha, e o resultado é a última. Medida no Mac em 23/12/2026, com o pensamento desligado: parecida em 11 de 12 pedidos novos, e
# 1 de 12 com a pergunta de antes.
# A sexta linha (24/12/2026) vem depois do resultado, para não mudar a escolha. Ela diz quais outras compras são a mesma coisa, e a página põe na frente
# a que tem o documento da vez.
SISTEMA_COM_PARECIDA = (
    "Você compara o pedido de compra de um servidor da prefeitura com compras que a prefeitura já fez. Ache a candidata mais próxima do pedido e "
    "responda só com estas seis linhas, curtas:\n"
    "PEDIDO: o que o pedido quer comprar\nMAIS PRÓXIMA: o número da candidata\nELA COMPRA: o que a candidata comprou\n"
    "DIFERENÇA: o que o pedido quer e ela não comprou, ou nada\nRESULTADO: igual, parecida ou diferente\n"
    "OUTRAS IGUAIS: os números das outras candidatas que também são iguais ao pedido, ou nenhuma\n"
    "Igual: o assunto é o mesmo, ainda que com outras palavras, menos detalhes, outra quantidade ou outra forma de contratar. "
    "Parecida: é outra coisa do mesmo tipo, e o documento dela serviria de ponto de partida, como um produto que cumpre a mesma função, ou o mesmo "
    "serviço com outro tema, para outro público ou em outro lugar. "
    "Diferente: só a área ou o público é o mesmo, ou nem isso.")
MAX_TOKENS_COM_PARECIDA = 600    # as linhas têm uns 190 tokens, e 1 em 153 passou de 300 na medida de 23/12/2026
PRECOS = Path(__file__).resolve().parent / "precos_modelo.json"
NUMERO = re.compile(r"\b(\d{1,2})\b")

_chave: dict[str, str] = {}     # a chave lida uma vez por container, só na memória, nunca em saída


class ErroDoJuiz(RuntimeError):
    """O juiz não respondeu (sem chave, erro da Anthropic, tempo esgotado, recusa ou resposta cortada). A mensagem nunca traz a chave."""


def pergunta(objeto: str, candidatas: list[dict[str, Any]]) -> str:
    """O texto que o modelo lê: o pedido e as candidatas numeradas, cada objeto numa linha só e sem CPF."""
    linhas = [f"{c['numero']}. {texto_sem_cpf(' '.join(str(c['objeto'] or '').split()))}" for c in candidatas]
    return f"Pedido: {texto_sem_cpf(' '.join(objeto.split()))}\n\nCandidatas:\n" + "\n".join(linhas) + "\n\nResposta:"


def corpo(objeto: str, candidatas: list[dict[str, Any]], sistema: str = SISTEMA) -> dict[str, Any]:
    return {"model": MODELO, "max_tokens": MAX_TOKENS_COM_PARECIDA if sistema == SISTEMA_COM_PARECIDA else MAX_TOKENS, "system": sistema, "thinking": {"type": "disabled"},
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


def veredito(resposta: str, candidatas: list[dict[str, Any]]) -> tuple[str, dict[str, Any] | None]:
    """O resultado da pergunta de três respostas: igual ou parecida, com a candidata, ou nenhuma (o "diferente"). Sem o resultado, ou com igual
    ou parecida sem o número de uma candidata, levanta ErroDoJuiz, porque resposta fora do formato não pode contar como "nenhuma"."""
    resultado, numero = _linha(resposta, "RESULTADO"), NUMERO.search(_linha(resposta, "MAIS PR[ÓO]XIMA"))
    if resultado.startswith("diferente"):
        return NENHUMA, None
    achada = next((c for c in candidatas if numero and c["numero"] == int(numero.group(1))), None)
    qual = next((q for q in (IGUAL, PARECIDA) if resultado.startswith(q)), None)
    if qual is None or achada is None:
        raise ErroDoJuiz("a resposta veio fora do formato")
    return qual, achada


def outras_iguais(resposta: str, candidatas: list[dict[str, Any]]) -> list[str]:
    """As chaves das outras candidatas que a resposta disse serem iguais ao pedido. Sem a linha, ou com número fora da lista, não vem nada."""
    numeros = {int(n) for n in NUMERO.findall(_linha(resposta, "OUTRAS IGUAIS"))}
    return [c["chave_compra"] for c in candidatas if c["numero"] in numeros]


def custo_em_dolar(uso: dict[str, Any]) -> float:
    """O custo da chamada pelo uso que a Anthropic devolve, com o preço da primeira faixa do Haiku 5.5 (contato/precos_modelo.json)."""
    faixa = json.loads(PRECOS.read_text(encoding="utf-8"))["modelos"][MODELO]["faixas"][0]
    criado = uso.get("cache_creation") or {}
    soma = (uso.get("input_tokens", 0) * faixa["entrada"] + uso.get("cache_read_input_tokens", 0) * faixa["cache_leitura"]
            + criado.get("ephemeral_5m_input_tokens", 0) * faixa["cache_escrita_5m"]
            + criado.get("ephemeral_1h_input_tokens", 0) * faixa["cache_escrita_1h"] + uso.get("output_tokens", 0) * faixa["saida"])
    return soma / 1e6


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
    chave_do_parametro(parametro)
    nuvem.abrir_antes(HOST, VOTOS)


def chamar(chave: str, pedido: dict[str, Any], abre: Callable = _abrir, tempo: float = TEMPO_DA_CHAMADA_S) -> dict:
    """Uma chamada à Messages API. O erro traz o status e o texto da Anthropic, nunca o cabeçalho com a chave."""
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
        raise ErroDoJuiz(para_o_log(f"HTTP {erro.code} {dito.get('type', '')}: {dito.get('message', '')}")[:300].replace(chave, "[oculto]")) from None
    except Exception as erro:  # noqa: BLE001 - rede, tempo esgotado ou resposta que não é JSON
        raise ErroDoJuiz(f"{type(erro).__name__}"[:300]) from None
    if not isinstance(dado, dict):
        raise ErroDoJuiz("a resposta nao e um objeto JSON")
    return dado


def chave_do_parametro(nome: str, ler: Callable[..., str] | None = None) -> str:
    """A chave da Anthropic, lida do SSM uma vez por container e guardada só na memória."""
    if nome not in _chave:
        if ler is None:
            from contato import nuvem  # só aqui: o teste passa um leitor falso
            ler = nuvem.ler_parametro
        try:
            _chave[nome] = ler(nome, decifrar=True)
        except Exception as erro:  # noqa: BLE001 - a mensagem do leitor já vem sem o valor
            raise ErroDoJuiz(f"chave nao lida: {para_o_log(erro)[:200]}") from None
    return _chave[nome]


def julgar(objeto: str, candidatas: list[dict[str, Any]], chave: str, chamada: Callable[[str, dict], dict] | None = None, *,
           com_parecida: bool = False) -> dict[str, Any]:
    """A escolha do juiz para um pedido. Levanta ErroDoJuiz quando o modelo não deu uma resposta inteira. Com `com_parecida`, a pergunta é a de três
    respostas: "veredito" diz qual foi, "escolha" só vem na igual, com as outras iguais em "iguais", e a parecida vem em "parecida"."""
    if not candidatas:
        raise ErroDoJuiz("sem candidatas")
    inicio = time.perf_counter()
    dado = (chamada or chamar)(chave, corpo(objeto, candidatas, SISTEMA_COM_PARECIDA if com_parecida else SISTEMA))
    ms = round((time.perf_counter() - inicio) * 1000, 1)
    if dado.get("stop_reason") != "end_turn":
        raise ErroDoJuiz(f"o modelo parou por {dado.get('stop_reason')!r}")
    texto = "".join(b.get("text", "") for b in dado.get("content") or [] if isinstance(b, dict) and b.get("type") == "text").strip()
    if not texto:
        raise ErroDoJuiz("o modelo respondeu sem texto")
    uso = dado.get("usage") or {}
    qual, achada = veredito(texto, candidatas) if com_parecida else (IGUAL, escolha(texto, candidatas))
    escolhida = achada if qual == IGUAL else None
    tres = {"veredito": qual, "parecida": achada["chave_compra"] if qual == PARECIDA else None,
            "iguais": outras_iguais(texto, candidatas) if qual == IGUAL else []} if com_parecida else {}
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


def _iguais(votos: list[dict[str, Any]], candidatas: list[dict[str, Any]]) -> list[str]:
    """As compras que todas as respostas disseram serem a mesma coisa do pedido, na ordem da lista. Uma resposta só não basta, e uma que discorda tira a
    compra: na medida de 24/12/2026, as que só 2 das 3 citaram eram às vezes de outra coisa."""
    citadas = [{v["escolha"], *v["iguais"]} for v in votos if v["veredito"] == IGUAL]
    em_todas = set.intersection(*citadas) if len(citadas) == len(votos) > 1 else set()
    return [c["chave_compra"] for c in candidatas if c["chave_compra"] in em_todas]


def _maioria_de_duas(votos: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Na pergunta de duas respostas: a compra mais citada, quando mais da metade das respostas escolheu alguma, ou None. No empate vale a que
    vem primeiro na lista. Duas compras podem servir ao mesmo pedido, e por isso cada resposta citar uma não vira "nenhuma"."""
    escolheram = [v for v in votos if v["escolha"]]
    if len(escolheram) * 2 <= len(votos):
        return None
    citadas = Counter(v["numero"] for v in escolheram)
    numero = min(citadas, key=lambda n: (-citadas[n], n))
    return next(v for v in escolheram if v["numero"] == numero)


def julgar_por_maioria(objeto: str, candidatas: list[dict[str, Any]], chave: str,
                       chamada: Callable[[str, dict], dict] | None = None, *, com_parecida: bool = True, prazo_s: float | None = None) -> dict[str, Any]:
    """A pergunta de três respostas (igual, parecida ou nenhuma), VOTOS vezes ao mesmo tempo, porque o modelo às vezes muda de resposta com a mesma
    lista. Volta assim que duas dizem o mesmo, sem esperar a que falta. A resposta que falha não vota. O custo soma as que chegaram e conta a
    que falta pela média delas, porque ela também é cobrada. Saída: "veredito", "escolha" (só na igual), "iguais" (as compras
    que todas as respostas disseram serem a mesma coisa, só quando o veredito é igual), "parecida" e "votos".
    Sem `com_parecida` a pergunta é a de duas respostas (busca em outros órgãos), e saem "escolha", "numero", "resposta" e "votos".
    Com `prazo_s`, a resposta que não chegou até lá não vota, e sem nenhuma levanta ErroDoJuiz. Sem ele a espera é a de cada chamada."""
    if not candidatas:
        raise ErroDoJuiz("sem candidatas")
    inicio = time.perf_counter()
    votos: list[dict[str, Any]] = []
    erro: ErroDoJuiz | None = None
    fila = ThreadPoolExecutor(VOTOS)
    try:
        for pronta in as_completed([fila.submit(julgar, objeto, candidatas, chave, chamada, com_parecida=com_parecida) for _ in range(VOTOS)], timeout=prazo_s):
            try:
                votos.append(pronta.result())
            except ErroDoJuiz as falha:
                erro = falha
                continue
            if Counter((v.get("veredito"), v["escolha"] or v.get("parecida")) for v in votos).most_common(1)[0][1] * 2 > VOTOS:
                break
    except TimeoutError:
        erro = ErroDoJuiz("o modelo passou do prazo")
    finally:
        fila.shutdown(wait=False)
    if not votos:
        raise erro or ErroDoJuiz("nenhuma resposta")
    conta = {"ms": round((time.perf_counter() - inicio) * 1000, 1), "custo_usd": round(sum(v["custo_usd"] for v in votos) / len(votos) * VOTOS, 8)}
    if not com_parecida:
        eleita = _maioria_de_duas(votos)
        return {"modelo": votos[0]["modelo"], "escolha": eleita and eleita["escolha"], "numero": eleita and eleita["numero"],
                "resposta": (eleita or next((v for v in votos if not v["escolha"]), votos[0]))["resposta"],
                "votos": [v["escolha"] or NENHUMA for v in votos], "tokens_de_saida": max(v["tokens_de_saida"] for v in votos),
                **({"falhas": para_o_log(erro)[:200]} if erro else {}), **conta}
    qual, compra = _maioria(votos, candidatas)
    return {"modelo": votos[0]["modelo"], "veredito": qual, "escolha": compra if qual == IGUAL else None, "parecida": compra if qual == PARECIDA else None,
            "iguais": _iguais(votos, candidatas) if qual == IGUAL else [],
            "votos": [" ".join(filter(None, (v["veredito"], v["escolha"] or v["parecida"]))) for v in votos], **conta}
