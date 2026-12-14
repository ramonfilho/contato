"""O ensaio em lote (14/12/2026): o Claude Opus 5.5 relê, pelo lote da Anthropic e com a parte fixa da pergunta em
cache, até 100 dúvidas que o Claude Fable 5.2 já respondeu. O resultado sai num arquivo do bucket, e nada é gravado no
banco.

Palavras do Ramon, 14/12/2026: "15 centavos por dúvida, achei caro. Eu precisaria que cada dúvida custasse no máximo 5
centavos. A gente tem alguma opção para isso? Principalmente considerando que o modelo foda está tirando somente metade
das dúvidas." E depois: "1.6, Pode testar. E manter a parte fixa da pergunta em cache também é uma ótima opção." O ensaio
mede e relata, e quem decide é ele.

É uma operação à parte da função carga-mapa-leitura-do-modelo, com dois pedidos, porque o lote pode demorar:

1. {"op": "ensaio_em_lote", "pedido": "enviar"} (e "pares", opcional, de 1 a 100).
   Entrada: a amostra da operação classificacoes.lidas_pelo_modelo_forte da função do banco, que só lê. Ela traz os
   pares que o Fable já leu, os que ele resolveu e os que ele deixou em dúvida, na proporção real, na ordem do md5 da
   chave (a mesma amostra em todo pedido).
   O que acontece: cada par vira um pedido igual ao da segunda leitura de todo dia (o mesmo texto, pela mesma função
   leitura_do_modelo.corpo_direto), com três diferenças: o modelo é o claude-opus-5-5, o critério vai num bloco de
   sistema com cache_control, e o max_tokens é MAX_TOKENS. O custo máximo do lote é somado antes do envio e, acima de
   TETO_EM_DOLARES no dia, nada é enviado.
   Saída: um lote criado na Anthropic (POST /v1/messages/batches) e o estado em CHAVE_DO_ESTADO, com o id do lote, a
   chave de cada par e a resposta que estava no banco.
2. {"op": "ensaio_em_lote", "pedido": "colher"}.
   Entrada: o estado gravado pelo envio.
   O que acontece: a função pergunta pelo lote (GET /v1/messages/batches/<id>). Enquanto ele não acaba, ela devolve
   "esperando_o_lote" e não faz mais nada. Quando acaba, ela baixa as respostas (GET .../results), soma o uso de cada
   resposta e compara com o que o Fable deixou no banco.
   Saída: o arquivo PASTA/resultado_<id do lote>.json no bucket, com o resumo e uma linha por par, e o mesmo resumo na
   resposta da função.

A conta do teto, com os preços da página da Anthropic conferidos em 14/12/2026 (Opus 5.5: US$ 4 e US$ 20 por milhão de
tokens de entrada e de saída, o lote pela metade, a gravação do cache de 5 minutos a 1,25 vez a entrada e a leitura do
cache a 0,05 vez). O custo máximo de um par supõe o pior caso inteiro: todo o texto de entrada pago como gravação de
cache (US$ 2,50 por milhão no lote) e a saída no teto do max_tokens (US$ 10 por milhão no lote). Os tokens de entrada
saem dos caracteres do pedido divididos por CARACTERES_POR_TOKEN = 2,0. Nas 701 dúvidas que o Fable leu em 13 e
14/12/2026 o pedido tinha perto de 5.070 caracteres e custou 1.991 tokens de entrada na média (2,55 caracteres por
token), então o divisor 2,0 deixa 27% de folga. Exemplo com um pedido de 5.150 caracteres: 5.150 / 2,0 = 2.575 tokens,
2.575 x 2,50 / 1.000.000 = US$ 0,0064, mais 768 x 10 / 1.000.000 = US$ 0,0077, o que dá US$ 0,0141 por par e US$ 1,41
em 100 pares, abaixo do teto de US$ 1,50.

Duas escolhas saem dessa conta e ficam ditas no resultado. O max_tokens é 768, e não os 1.024 da leitura de todo dia,
porque com 1.024 só a saída de 100 pares já chega a US$ 1,02 no pior caso. A saída média do Fable foi de 297 tokens
por dúvida, e o resultado conta quantas respostas pararam no max_tokens e qual foi a maior saída. O cache é o de 5
minutos, e não o de 1 hora que a Anthropic recomenda para lote, porque a gravação de 1 hora custa 2 vezes a entrada e
o pior caso de 100 pares passaria de US$ 1,50.

O que o banco guarda do Fable é a classificação pela régua do critério (produto_nosso, modulo, servico_de_pessoas ou
fora) e a marca de dúvida, e não a categoria que ele disse. Por isso "concorda com o Fable" é a mesma classificação
pela régua, a comparação que leitura_do_modelo.compara já fazia.

Só biblioteca padrão. A chave da Anthropic é lida do parâmetro cifrado uma vez por execução, fica só na memória e
nunca entra em log, erro, estado ou resultado. O pedido HTTP não segue redirecionamento, para a chave nunca ir a outro
endereço.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from datetime import datetime

from carga_mapa import leitura_do_modelo as leitura
from carga_mapa import lote_modelo, rota_do_modelo

OP = "ensaio_em_lote"
ENVIAR, COLHER = "enviar", "colher"
CAMPOS = frozenset({"op", "pedido", "pares"})
OPERACAO_DA_AMOSTRA = "classificacoes.lidas_pelo_modelo_forte"
MODELO = "claude-opus-5-5"
PRECO_ENTRADA_POR_MILHAO = 4.0  # Opus 5.5 na chamada direta, em dólares
PRECO_SAIDA_POR_MILHAO = 20.0
DESCONTO_DO_LOTE = 0.5  # o lote custa metade, na entrada e na saída
GRAVACAO_DO_CACHE = 1.25  # o cache de 5 minutos: gravar custa 1,25 vez a entrada
LEITURA_DO_CACHE = 0.05  # ler do cache custa 0,05 vez a entrada
CACHE = {"type": "ephemeral"}  # sem ttl: o cache de 5 minutos, o mesmo em todo pedido do lote
MAX_TOKENS = 768
CARACTERES_POR_TOKEN = 2.0  # o divisor da conta do custo máximo (medido: 2,55 caracteres por token)
TETO_EM_DOLARES = 1.50  # o custo máximo somado dos lotes enviados num dia nunca passa disto
PARES = 100  # o teto da operação classificacoes.lidas_pelo_modelo_forte
PASTA = f"{lote_modelo.PASTA_ENTRADA}{leitura.PASTA}/ensaio_em_lote/"
CHAVE_DO_ESTADO = f"{PASTA}estado.json"
URL_DOS_LOTES = f"{rota_do_modelo.URL_ANTHROPIC}/batches"
TEMPO_DO_PEDIDO_EM_SEGUNDOS = 60
CAMPOS_DO_USO = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
_ID_DO_LOTE = re.compile(r"^msgbatch_[A-Za-z0-9_]{1,80}$")


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *argumentos, **nomeados):  # a assinatura é a da biblioteca
        return None


_ABRE = urllib.request.build_opener(_SemRedirecionar).open


# ---------- o pedido de cada par e a conta ----------

def pedido_do_par(par: Mapping, criterio: str) -> dict:
    """O pedido de um par: o da segunda leitura de todo dia, com o Opus 5.5 e o critério num bloco com cache."""
    da_rota = rota_do_modelo.Rota(rota_do_modelo.ANTHROPIC, MODELO, PRECO_ENTRADA_POR_MILHAO, PRECO_SAIDA_POR_MILHAO,
                                  CARACTERES_POR_TOKEN, MAX_TOKENS)
    corpo = leitura.corpo_direto(da_rota, par, criterio)
    return {**corpo, "system": [{"type": "text", "text": corpo["system"], "cache_control": dict(CACHE)}]}


def custo_maximo(pedido: Mapping) -> float:
    """O pior caso de um pedido no lote, em dólares: a entrada inteira como gravação de cache e a saída no teto."""
    entrada = len(json.dumps(pedido, ensure_ascii=False)) / CARACTERES_POR_TOKEN
    return (entrada * PRECO_ENTRADA_POR_MILHAO * GRAVACAO_DO_CACHE
            + int(pedido["max_tokens"]) * PRECO_SAIDA_POR_MILHAO) * DESCONTO_DO_LOTE / 1e6


def custo_medido(uso: Mapping) -> float:
    """O custo em dólares do uso que a Anthropic devolveu, aos preços do lote."""
    entrada = (uso["input_tokens"] + uso["cache_creation_input_tokens"] * GRAVACAO_DO_CACHE
               + uso["cache_read_input_tokens"] * LEITURA_DO_CACHE) * PRECO_ENTRADA_POR_MILHAO
    return round((entrada + uso["output_tokens"] * PRECO_SAIDA_POR_MILHAO) * DESCONTO_DO_LOTE / 1e6, 6)


# ---------- a Anthropic por HTTP ----------

def pede_a_anthropic(chave: str, metodo: str, url: str, corpo: Mapping | None = None, abre: Callable = _ABRE,
                     tempo: float = TEMPO_DO_PEDIDO_EM_SEGUNDOS) -> bytes:
    """Um pedido à API dos lotes. O erro traz o status e o texto da Anthropic, e nunca o cabeçalho com a chave."""
    if not chave:
        raise rota_do_modelo.ErroDaRota("Anthropic: a chave veio vazia do parâmetro", definitivo=True)
    dados = None if corpo is None else json.dumps(corpo, ensure_ascii=False).encode("utf-8")
    requisicao = urllib.request.Request(
        url, data=dados, method=metodo,
        headers={"x-api-key": chave, "anthropic-version": rota_do_modelo.VERSAO_DA_API,
                 "content-type": "application/json"})
    try:
        with abre(requisicao, timeout=tempo) as resposta:
            return resposta.read()
    except urllib.error.HTTPError as erro:
        try:
            dito = (json.loads(erro.read()) or {}).get("error") or {}
        except Exception:  # noqa: BLE001 - o corpo do erro pode não ser JSON
            dito = {}
        texto = f"Anthropic: HTTP {erro.code} {dito.get('type', '')}: {dito.get('message', '')}"
        raise rota_do_modelo.ErroDaRota(texto[:300].replace(chave, "***")) from None
    except Exception as erro:  # noqa: BLE001 - rede ou tempo esgotado
        raise rota_do_modelo.ErroDaRota(f"Anthropic: {type(erro).__name__}"[:300]) from None


def cliente_da_anthropic(clientes: Callable[[str], object], cfg: leitura.Config) -> Callable[..., bytes]:
    """O pedido à Anthropic com a chave do parâmetro cifrado, lida só no primeiro pedido e guardada só na memória."""
    guardado: dict = {}

    def pedir(metodo: str, url: str, corpo: Mapping | None = None, tempo: float | None = None) -> bytes:
        """tempo é o limite do pedido em segundos. Sem ele vale TEMPO_DO_PEDIDO_EM_SEGUNDOS."""
        if "chave" not in guardado:
            try:
                parametro = clientes("ssm").get_parameter(Name=cfg.parametro_da_chave, WithDecryption=True)
                guardado["chave"] = str(parametro["Parameter"]["Value"]).strip()
            except Exception as erro:  # noqa: BLE001 - o erro sai só com o nome do parâmetro e o tipo, sem valor
                raise rota_do_modelo.ErroDaRota(
                    f"o parâmetro {cfg.parametro_da_chave} não foi lido: {type(erro).__name__}",
                    definitivo=True) from None
        if tempo is None:
            return pede_a_anthropic(guardado["chave"], metodo, url, corpo)
        return pede_a_anthropic(guardado["chave"], metodo, url, corpo, tempo=tempo)
    return pedir


# ---------- o estado e o resultado no S3 ----------

def _guarda(s3, cfg: leitura.Config, chave: str, conteudo: Mapping) -> None:
    s3.put_object(Bucket=cfg.balde, Key=chave, ContentType="application/json",
                  Body=json.dumps(conteudo, ensure_ascii=False).encode("utf-8"))


def _identificador(par: Mapping) -> str:
    """O id do par no formato da planilha das dúvidas: produto, termo e chave do contrato."""
    return f"{par['produto']}|{par['termo']}|{par['chave_origem']}"


# ---------- o envio ----------

def envia(pares: int, cfg: leitura.Config, s3, banco: Callable[[dict], dict], anthropic: Callable[..., bytes],
          agora: datetime, estado: dict) -> dict:
    lote = estado.get("lote")
    if lote and not estado.get("colhido_em"):
        return {"ok": False, OP: "ja_enviado", "lote": lote, "enviado_em": estado.get("enviado_em"),
                "erro": "já existe um lote enviado e ainda não colhido, e o próximo pedido é o de colher"}
    # A linha de comando da AWS repete a chamada que demora, e a repetição pagaria um segundo lote.
    desde = estado.get("enviando_desde")
    if desde and (agora - datetime.fromisoformat(desde)).total_seconds() < leitura.TRAVA_EM_SEGUNDOS:
        return {"ok": True, OP: "outro_envio_em_curso", "enviando_desde": desde}
    amostra = banco({"op": OPERACAO_DA_AMOSTRA, "limite": pares})  # o único pedido à função do banco, e só de leitura
    no_banco = {campo: amostra.get(campo) for campo in ("lidas_pelo_modelo_forte", "resolvidas", "em_duvida", "amostra")}
    if not amostra["pares"]:
        return {"ok": False, OP: "sem_amostra", "no_banco": no_banco,
                "erro": "nenhum par lido pelo modelo forte na versão vigente do critério"}
    pedidos = [{"custom_id": f"par-{numero:03d}", "params": pedido_do_par(par, amostra["criterio"])}
               for numero, par in enumerate(amostra["pares"])]
    maximo = round(sum(custo_maximo(pedido["params"]) for pedido in pedidos), 6)
    dia = f"{agora:%Y-%m-%d}"
    ja_no_dia = float(estado.get("maximo_enviado_no_dia") or 0) if estado.get("dia") == dia else 0.0
    conta = {"modelo": MODELO, "pares_do_lote": len(pedidos), "max_tokens": MAX_TOKENS,
             "custo_maximo_do_lote_em_dolares": maximo,
             "custo_maximo_por_par_em_dolares": round(maximo / len(pedidos), 6),
             "maximo_ja_enviado_no_dia_em_dolares": round(ja_no_dia, 6), "teto_em_dolares": TETO_EM_DOLARES,
             "versao_do_criterio": amostra["versao_do_criterio"], "no_banco": no_banco}
    if ja_no_dia + maximo > TETO_EM_DOLARES:
        return {"ok": False, OP: "parou_no_teto", **conta,
                "erro": "o custo máximo do lote, somado ao que já foi enviado no dia, passa do teto, e nada foi enviado"}
    hora = agora.isoformat(timespec="seconds")
    # O máximo entra no dia antes do pedido: se a resposta da Anthropic se perder, o lote pode ter sido criado mesmo
    # assim, e o segundo envio do dia para no teto em vez de pagar outro lote.
    base = {"dia": dia, "maximo_enviado_no_dia": round(ja_no_dia + maximo, 6)}
    _guarda(s3, cfg, CHAVE_DO_ESTADO, {**estado, **base, "enviando_desde": hora})
    try:
        criado = json.loads(anthropic("POST", URL_DOS_LOTES, {"requests": pedidos}))
        ident = str(criado.get("id") or "") if isinstance(criado, dict) else ""
        if not _ID_DO_LOTE.match(ident):
            raise rota_do_modelo.ErroDaRota("Anthropic: a resposta da criação do lote veio sem o id do lote")
    except (rota_do_modelo.ErroDaRota, ValueError) as erro:
        sem_trava = {campo: valor for campo, valor in estado.items() if campo != "enviando_desde"}
        _guarda(s3, cfg, CHAVE_DO_ESTADO, {**sem_trava, **base, "ultimo_erro_do_envio": f"{erro}"[:300]})
        return {"ok": False, OP: "envio_parou_com_erro", **conta, "erro": f"{erro}"[:300],
                "aviso": "o custo máximo deste envio ficou contado no dia, porque o lote pode ter sido criado"}
    leitura._log({OP: "lote_criado", "lote": ident})  # antes do estado: se a gravação falhar, o id fica no registro
    _guarda(s3, cfg, CHAVE_DO_ESTADO, {
        **base, "lote": ident, "enviado_em": hora, **conta, "regua_por_produto": amostra["regua_por_produto"],
        "pares": [{"custom_id": pedido["custom_id"], **{campo: par[campo] for campo in leitura.CAMPOS_DA_CHAVE},
                   "no_banco": par["no_banco"]} for pedido, par in zip(pedidos, amostra["pares"], strict=True)]})
    return {"ok": True, OP: "enviado", "lote": ident, "enviado_em": hora, **conta, "gravou_na_tabela": False,
            "situacao": criado.get("processing_status"), "expira_em": criado.get("expires_at"),
            "proximo_pedido": {"op": OP, "pedido": COLHER}}


# ---------- a colheita ----------

def resume(estado: Mapping, linhas: list[dict]) -> tuple[dict, list[dict]]:
    """O resumo do ensaio e uma linha por par, a partir das respostas do lote e do que o envio guardou do banco."""
    do_par = {par["custom_id"]: par for par in estado["pares"]}
    regua = estado["regua_por_produto"]
    uso = dict.fromkeys(CAMPOS_DO_USO, 0)
    resultados: dict[str, int] = {}
    paradas: dict[str, int] = {}
    lidas: list[dict] = []
    por_par: list[dict] = []
    cruzamento = {"os_dois_resolveram": 0, "os_dois_resolveram_com_a_mesma_classificacao": 0,
                  "so_o_fable_resolveu": 0, "so_o_opus_resolveu": 0, "nenhum_dos_dois_resolveu": 0}
    maior_saida = caracteres = leram_do_cache = gravaram_o_cache = 0
    for linha in linhas:
        par = do_par.get(linha.get("custom_id"))
        if par is None:
            continue
        resultado = linha.get("result") or {}
        tipo = str(resultado.get("type") or "sem_tipo")
        resultados[tipo] = resultados.get(tipo, 0) + 1
        chave = {campo: par[campo] for campo in leitura.CAMPOS_DA_CHAVE}
        do_fable = par["no_banco"]
        if tipo != "succeeded":  # errored, canceled e expired não são cobrados
            por_par.append({"id": _identificador(par), **chave, "no_banco": do_fable, "resultado": tipo,
                            "erro": json.dumps(resultado.get("error") or {}, ensure_ascii=False)[:300]})
            continue
        mensagem = resultado.get("message") or {}
        usado = mensagem.get("usage") or {}
        for campo in CAMPOS_DO_USO:
            uso[campo] += int(usado.get(campo) or 0)
        maior_saida = max(maior_saida, int(usado.get("output_tokens") or 0))
        leram_do_cache += int(usado.get("cache_read_input_tokens") or 0) > 0
        gravaram_o_cache += int(usado.get("cache_creation_input_tokens") or 0) > 0
        parada = str(mensagem.get("stop_reason") or "sem_motivo")
        paradas[parada] = paradas.get(parada, 0) + 1
        blocos = [bloco for bloco in mensagem.get("content") or [] if isinstance(bloco, Mapping)]
        visivel = sum(len(bloco.get("text") or "") for bloco in blocos if bloco.get("type") == "text")
        caracteres += visivel
        dito = leitura.resposta_da_linha({"modelOutput": mensagem})
        lidas.append({**chave, **dito})
        fable_resolveu = not do_fable["em_duvida"]
        opus_resolveu = bool(dito["categoria"]) and not dito["duvida"]
        agora = regua[par["produto"]][dito["categoria"]] if dito["categoria"] else None
        if fable_resolveu and opus_resolveu:
            cruzamento["os_dois_resolveram"] += 1
            cruzamento["os_dois_resolveram_com_a_mesma_classificacao"] += agora == do_fable["classificacao"]
        elif fable_resolveu:
            cruzamento["so_o_fable_resolveu"] += 1
        elif opus_resolveu:
            cruzamento["so_o_opus_resolveu"] += 1
        else:
            cruzamento["nenhum_dos_dois_resolveu"] += 1
        por_par.append({"id": _identificador(par), **chave, "no_banco": do_fable, "resultado": tipo,
                        "agora": {**dito, "classificacao": agora}, "uso": usado, "parou_em": parada,
                        "caracteres_da_resposta_visivel": visivel,
                        "blocos_de_pensamento": sum(1 for bloco in blocos if bloco.get("type") == "thinking")})
    comparacao = leitura.compara({"regua_por_produto": regua, "pares": estado["pares"]}, lidas)
    respondidos = len(lidas)
    custo = custo_medido(uso)
    resolvidas = sum(1 for lida in lidas if lida["categoria"] and not lida["duvida"])
    fable_resolvidas = sum(1 for par in estado["pares"] if not par["no_banco"]["em_duvida"])
    discordancias = [{"id": _identificador(diferenca), **diferenca} for diferenca in comparacao["diferencas"]]
    resumo = {
        "modelo": estado.get("modelo", MODELO), "versao_do_criterio": estado.get("versao_do_criterio"),
        "gravou_na_tabela": False, "pares_enviados": len(estado["pares"]), "pares_respondidos": respondidos,
        "resultados_do_lote": resultados, "paradas_do_modelo": paradas,
        "pararam_no_max_tokens": paradas.get("max_tokens", 0), "max_tokens": MAX_TOKENS,
        "maior_saida_de_um_par_em_tokens": maior_saida,
        "tokens": {**uso, "entrada_total": uso["input_tokens"] + uso["cache_creation_input_tokens"]
                   + uso["cache_read_input_tokens"]},
        "caracteres_da_resposta_visivel": caracteres,
        "pares_que_leram_do_cache": leram_do_cache, "pares_que_gravaram_o_cache": gravaram_o_cache,
        "custo_medido_em_dolares": custo,
        "custo_medido_por_duvida_em_dolares": round(custo / respondidos, 6) if respondidos else None,
        "custo_maximo_do_lote_em_dolares": estado.get("custo_maximo_do_lote_em_dolares"),
        "teto_em_dolares": TETO_EM_DOLARES, "dentro_do_teto": custo <= TETO_EM_DOLARES,
        "o_fable_tinha_resolvido": fable_resolvidas,
        "o_fable_tinha_deixado_em_duvida": len(estado["pares"]) - fable_resolvidas,
        "o_opus_resolveu": resolvidas, "o_opus_deixou_em_duvida": respondidos - resolvidas,
        "cruzamento": cruzamento,
        "mesma_classificacao_que_o_fable": comparacao["iguais"],
        "classificacao_diferente_da_do_fable": comparacao["diferentes"],
        "trocas": comparacao["trocas"], "discordancias": discordancias,
        "no_banco": estado.get("no_banco"),
    }
    return resumo, por_par


def colhe(cfg: leitura.Config, s3, anthropic: Callable[..., bytes], agora: datetime, estado: dict) -> dict:
    ident = str(estado.get("lote") or "")
    if not _ID_DO_LOTE.match(ident):
        return {"ok": False, OP: "nada_a_colher", "erro": "nenhum lote foi enviado, e o primeiro pedido é o de enviar"}
    try:
        visto = json.loads(anthropic("GET", f"{URL_DOS_LOTES}/{ident}"))
        situacao = visto.get("processing_status") if isinstance(visto, dict) else None
        if situacao != "ended":
            return {"ok": True, OP: "esperando_o_lote", "lote": ident, "situacao": situacao,
                    "contagem": visto.get("request_counts") if isinstance(visto, dict) else None,
                    "enviado_em": estado.get("enviado_em"),
                    "expira_em": visto.get("expires_at") if isinstance(visto, dict) else None}
        texto = anthropic("GET", f"{URL_DOS_LOTES}/{ident}/results").decode("utf-8")
        linhas = [json.loads(linha) for linha in texto.splitlines() if linha.strip()]
    except (rota_do_modelo.ErroDaRota, ValueError) as erro:
        return {"ok": False, OP: "colheita_parou_com_erro", "lote": ident, "erro": f"{erro}"[:300]}
    resumo, por_par = resume(estado, linhas)
    hora = agora.isoformat(timespec="seconds")
    arquivo = f"{PASTA}resultado_{ident}.json"
    cabecalho = {"lote": ident, "enviado_em": estado.get("enviado_em"), "colhido_em": hora,
                 "contagem_do_lote": visto.get("request_counts")}
    _guarda(s3, cfg, arquivo, {**cabecalho, **resumo, "por_par": por_par})
    _guarda(s3, cfg, CHAVE_DO_ESTADO, {**estado, "colhido_em": hora, "arquivo": arquivo})
    return {"ok": True, OP: "colhido", **cabecalho, "arquivo": f"s3://{cfg.balde}/{arquivo}", **resumo}


# ---------- a entrada ----------

def roda(ev: Mapping, cfg: leitura.Config, s3, banco: Callable[[dict], dict], anthropic: Callable[..., bytes],
         agora: datetime) -> dict:
    """A entrada do ensaio em lote. Não lê nem grava o estado da leitura de todo dia nem o da segunda leitura."""
    pedido, pares = ev.get("pedido"), ev.get("pares", PARES)
    recusa = None
    if set(ev) - CAMPOS:
        recusa = f"o ensaio em lote recebe só {sorted(CAMPOS)}, e vieram {sorted(set(ev) - CAMPOS)}"
    elif pedido not in (ENVIAR, COLHER):
        recusa = f"pedido tem de ser {ENVIAR!r} ou {COLHER!r}"
    elif pedido == COLHER and "pares" in ev:
        recusa = "o pedido de colher não recebe pares: ele colhe o lote que o envio guardou"
    elif isinstance(pares, bool) or not isinstance(pares, int) or not 1 <= pares <= PARES:
        recusa = f"pares tem de ser um inteiro de 1 a {PARES}"
    if recusa:
        return {"ok": False, OP: "recusado", "erro": recusa}
    if not (cfg.balde and cfg.funcao_banco):
        raise leitura.LeituraParada("faltam CARGA_BALDE ou CARGA_FUNCAO_BANCO no ambiente da função")
    estado = json.loads(leitura._le_texto(s3, cfg.balde, CHAVE_DO_ESTADO) or "{}")
    if pedido == ENVIAR:
        return envia(pares, cfg, s3, banco, anthropic, agora, estado)
    return colhe(cfg, s3, anthropic, agora, estado)
