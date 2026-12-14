"""A segunda leitura de todo dia pelo lote da Anthropic, com a parte fixa da pergunta em cache (14/12/2026).

Palavras do Ramon, 14/12/2026: "Eu precisaria que cada dúvida custasse no máximo 5 centavos.", "manter a parte fixa da
pergunta em cache também é uma ótima opção" e, depois do ensaio (carga_mapa/ensaio_em_lote.py), "fable em lote com
cache, pode escrever". Até aqui a rodada do relógio lia cada dúvida numa chamada direta ao Claude Fable 5.2, a
US$ 0,0278 por dúvida na medida de 13 e 14/12/2026.

Entrada: a fila da operação classificacoes.duvidas_para_o_modelo_forte da função do banco (os pares em dúvida que o
modelo forte ainda não leu), a mesma de antes.

O que acontece, na rodada do relógio da função carga-mapa-leitura-do-modelo, depois da leitura diária:
1- Com um lote enviado e ainda sem colher, a rodada pergunta por ele (GET /v1/messages/batches/<id>). Enquanto ele não
   acaba, a rodada conta um lote pendente e não envia outro. Quando acaba, ela baixa as respostas (GET .../results) e
   grava cada resposta que veio com sucesso pela operação classificacoes.gravar_do_modelo_forte, a mesma da leitura
   direta. O pedido que voltou com erro, cancelado ou expirado não é gravado, e por isso a dúvida dele continua na
   fila e entra num lote seguinte.
2- Sem lote pendente, a rodada lê a fila. Com menos de LOTE_MINIMO dúvidas ela não envia nada: as dúvidas ficam na
   fila, sem prazo para sair, e o resumo diz quantas esperam (duvidas_esperando_juntar). Com LOTE_MINIMO ou mais, ela
   monta um pedido por dúvida (o mesmo da leitura direta, com o critério num
   bloco de sistema com cache_control) e soma o custo máximo de cada um no gasto do dia do relógio
   (relogio_no_dia, no arquivo segunda_leitura.json) até o teto de leitura_do_modelo.TETO_DA_SEGUNDA_LEITURA_EM_DOLARES.
   O gasto do dia e a lista dos pares vão para o S3 antes do pedido, e só então o lote é criado
   (POST /v1/messages/batches).
3- É um lote por vez. A dúvida que está num lote pendente não entra em outro lote nem na chamada à mão da segunda
   leitura (leitura_do_modelo.segunda_leitura tira da fila dela os pares de chaves_no_lote), e assim cada dúvida vai
   uma vez só ao modelo forte.

Saída: o resumo da rodada, com lotes_enviados, lotes_colhidos, lotes_pendentes, lotes_abandonados, lote_minimo e
duvidas_esperando_juntar, e as respostas no banco com o nome do modelo forte. O lote sai numa rodada do relógio e é colhido numa rodada seguinte, de hora em hora.

A conta do teto, com os preços da página da Anthropic conferidos em 14/12/2026 (Fable 5.2: US$ 8 e US$ 40 por milhão
de tokens de entrada e de saída, o lote pela metade, a gravação do cache de 5 minutos a 1,25 vez a entrada e a leitura
do cache a 0,025 vez). O custo máximo de um pedido supõe o pior caso inteiro: todo o texto de entrada pago como
gravação de cache (US$ 5,00 por milhão no lote) e a saída no teto do max_tokens (US$ 20,00 por milhão no lote). Os
tokens de entrada saem dos caracteres do pedido divididos por 1,5, o divisor da rota do modelo forte. Exemplo com um
pedido de 5.150 caracteres: 5.150 / 1,5 = 3.433 tokens, 3.433 x 5,00 / 1.000.000 = US$ 0,0172, mais
1.024 x 20,00 / 1.000.000 = US$ 0,0205, o que dá US$ 0,0377 reservados por dúvida. No teto de US$ 2,00 por dia cabem
perto de 53 dúvidas, e na chamada direta cabiam 29. O gasto do dia conta o custo reservado, e não o medido: o que o
lote custou de fato sai no resumo da colheita (custo_medido_em_dolares) e não devolve nada ao teto.

O lote mínimo (14/12/2026). O Ramon respondeu, perto de 12:20, à pergunta se os 5 centavos valiam para cada dúvida
mesmo no dia em que só há uma: "Cinco, pode segurar a dúvida para se juntar às outras." O critério (a parte fixa do
pedido) é gravado no cache por um pedido do lote e lido pelos outros, então a dúvida sozinha paga a gravação inteira
e fica acima do teto dele. LOTE_MINIMO é o menor número de dúvidas em que o custo esperado de cada uma cabe no teto.
A conta, em dólares, para um lote de n dúvidas:

    custo(n) = [n x F x 4,00 + C x 5,00 + (n - 1) x C x 0,10 + n x S x 20,00] / n / 1.000.000

- F são os tokens de entrada fora do cache por dúvida (TOKENS_FORA_DO_CACHE_POR_DUVIDA, 328,03: os 32.803 do ensaio
  de 100 dúvidas), pagos a US$ 4,00 por milhão.
- C são os tokens da parte fixa (TOKENS_DA_PARTE_FIXA, 1.666 no ensaio). Um pedido grava no cache, a US$ 5,00 por
  milhão, e os outros n - 1 leem, a US$ 0,10 por milhão. No ensaio 1 pedido gravou e 99 leram.
- S são os tokens de saída por dúvida (TOKENS_DE_SAIDA_POR_DUVIDA, 297), pagos a US$ 20,00 por milhão. É a saída
  do próprio Fable 5.2 nas 701 dúvidas lidas pela chamada direta em 13 e 14/12/2026. No ensaio quem respondeu foi o
  Opus 5.5, com 212,25 tokens de saída por dúvida, e com esse número o lote mínimo seria de 3 dúvidas. Com 3 dúvidas
  e a saída de 297, cada uma custaria 5,48 centavos, acima do teto, e por isso a conta usa a saída do Fable.
- O teto é TETO_POR_DUVIDA_EM_CENTAVOS_DE_REAL (5) dividido por 100 e por REAIS_POR_DOLAR (5,40, suposição da sessão
  de 14/12/2026, e não uma cotação lida): US$ 0,009259.

Exemplo com n = 5: 5 x 328,03 x 4,00 = 6.560,6, mais 1.666 x 5,00 = 8.330,0, mais 4 x 1.666 x 0,10 = 666,4, mais
5 x 297 x 20,00 = 29.700,0. A soma de 45.257,0 dividida por 5 e por 1.000.000 dá US$ 0,009051, ou 4,89 centavos.
Com n = 4 a soma é 37.838,3 e a dúvida custa US$ 0,009460, ou 5,11 centavos, acima do teto. O lote mínimo é 5.
Os extremos: a dúvida sozinha custa US$ 0,015582 (8,41 centavos), e com n muito grande o custo desce até US$ 0,007419
(4,01 centavos), que é o piso da conta. A conta é do custo esperado, e não uma garantia: num lote em que mais de um
pedido grava o cache (a Anthropic processa os pedidos do lote ao mesmo tempo), a dúvida custa mais, e o custo de
verdade sai na colheita (custo_medido_por_duvida_em_dolares). Quando o que sobra do teto do dia paga menos que
LOTE_MINIMO dúvidas, a rodada também não envia (parou_no_teto).

O lote de prova (14/12/2026), chamado à mão com o evento {"op": "prova_do_lote"}. Ele existe para conferir na nuvem
um envio e uma colheita de verdade quando a fila está vazia.
Entrada: LOTE_MINIMO pares que o modelo forte já leu, da operação classificacoes.lidas_pelo_modelo_forte da função
do banco, que só lê (a mesma amostra do ensaio em lote, sempre os mesmos pares). A fila das dúvidas não é lida.
O que acontece: o envio é o de todo dia (o mesmo pedido_do_par com o critério em cache, o mesmo custo máximo somado
em relogio_no_dia contra o mesmo teto, o mesmo estado e o mesmo POST), e o lote fica no estado com "prova": true. A
rodada seguinte do relógio pergunta por ele e baixa as respostas como faz com qualquer lote. Na colheita do lote de
prova a função do banco não é chamada: nenhuma resposta é gravada, a classificação que vale não muda, e nada novo
chega à planilha nem ao e-mail da pessoa.
Saída: o resumo do envio e o da colheita com "prova": true, e o arquivo PASTA_DA_PROVA/resultado_<id do lote>.json
no bucket, com o resumo e uma linha por par (a chave, a resposta que está no banco e a resposta do lote).
Com um lote pendente, com a leitura desligada ou com campo a mais no evento, a prova não envia nada. Cada prova
reserva perto de US$ 0,19 do teto de US$ 2,00 do dia e custa perto de US$ 0,045 (5 x US$ 0,009051).

O que pode dar errado e o que a rodada faz:
- O envio sem resposta (a rede caiu ou a função acabou depois do POST). O lote pode ter sido criado. Os pares do envio
  ficam no estado (enviando), e a rodada seguinte procura na lista dos lotes da Anthropic (GET /v1/messages/batches) um
  lote criado na janela daquele envio com o mesmo número de pedidos. Achou, ela adota o lote e colhe como os outros.
  Não achou, os pares voltam para a fila. O custo reservado continua contado no dia nos dois casos.
- O lote que a Anthropic expira (24 horas) acaba com os pedidos marcados como expirados, e as dúvidas voltam para a
  fila sem contar como lidas.
- O lote que não se deixa colher em ESPERA_DO_LOTE_EM_HORAS horas (a consulta falha, o banco recusa a gravação, o lote
  não acaba) é deixado para trás, e as dúvidas dele voltam para a fila.
- Todo erro sobe como LeituraParada depois do resumo no log, para o alarme da função avisar.
- A rodada só começa um passo com TEMPO_MINIMO_EM_SEGUNDOS de função pela frente. Sem esse tempo ela não pergunta nem
  envia (parou_no_tempo), e o passo fica para a rodada seguinte.

Só biblioteca padrão. O pedido HTTP e a leitura da chave são os do ensaio (ensaio_em_lote.cliente_da_anthropic): a
chave fica só na memória e nunca entra em log, erro, estado ou resumo.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta, timezone

from carga_mapa import ensaio_em_lote as ensaio
from carga_mapa import leitura_do_modelo as leitura
from carga_mapa import lote_modelo, rota_do_modelo

CHAVE_DO_ESTADO = f"{lote_modelo.PASTA_ENTRADA}{leitura.PASTA}/segunda_leitura_em_lote.json"
PASTA_DA_PROVA = f"{lote_modelo.PASTA_ENTRADA}{leitura.PASTA}/prova_do_lote"  # o resultado de cada lote de prova
CAMPOS_DA_PROVA = frozenset({"op"})
LEITURA_DO_CACHE = 0.025  # Fable 5.2: ler do cache custa 0,025 vez a entrada (US$ 0,20 por milhão, US$ 0,10 no lote)
TEMPO_MINIMO_EM_SEGUNDOS = 90  # a consulta, o resultado e a gravação no banco (20 + 40 + 15 s) cabem com folga
TEMPO_DA_CONSULTA_EM_SEGUNDOS = 20
TEMPO_DO_RESULTADO_EM_SEGUNDOS = 40
TEMPO_DO_ENVIO_EM_SEGUNDOS = 40
ESPERA_DO_LOTE_EM_HORAS = 30  # a Anthropic expira o lote em 24 horas
MARGEM_DO_RELOGIO_EM_SEGUNDOS = 60  # o relógio da função e o da Anthropic podem diferir
JANELA_DO_ENVIO_EM_SEGUNDOS = 600  # o lote de um envio sem resposta nasce até 10 minutos depois do começo do envio
LOTES_DA_BUSCA = 20
BRASILIA = timezone(timedelta(hours=-3))  # a hora da rodada vem sem fuso (evento.agora_brasilia), sempre em UTC-3

# O lote mínimo (a conta está na docstring do módulo). O teto e o câmbio ficam só aqui.
TETO_POR_DUVIDA_EM_CENTAVOS_DE_REAL = 5.0  # Ramon, 14/12/2026: "cada dúvida custasse no máximo 5 centavos"
REAIS_POR_DOLAR = 5.40  # suposição da sessão de 14/12/2026, e não uma cotação lida
TOKENS_FORA_DO_CACHE_POR_DUVIDA = 328.03  # ensaio de 14/12/2026: 32.803 tokens em 100 dúvidas
TOKENS_DA_PARTE_FIXA = 1666  # ensaio de 14/12/2026: o critério, gravado no cache por 1 pedido e lido por 99
TOKENS_DE_SAIDA_POR_DUVIDA = 297.0  # o Fable 5.2 na chamada direta de 13 e 14/12/2026 (701 dúvidas). O Opus: 212,25


# ---------- o pedido de cada dúvida e a conta ----------

def pedido_do_par(par: Mapping, criterio: str) -> dict:
    """O pedido de uma dúvida: o da leitura direta do modelo forte, com o critério num bloco de sistema com cache."""
    corpo = leitura.corpo_direto(rota_do_modelo.rota_forte(), par, criterio)
    return {**corpo, "system": [{"type": "text", "text": corpo["system"], "cache_control": dict(ensaio.CACHE)}]}


def custo_maximo(pedido: Mapping) -> float:
    """O pior caso de um pedido no lote, em dólares: a entrada inteira como gravação de cache e a saída no teto."""
    forte = rota_do_modelo.rota_forte()
    entrada = len(json.dumps(pedido, ensure_ascii=False)) / forte.caracteres_por_token
    return (entrada * forte.preco_entrada_por_milhao * ensaio.GRAVACAO_DO_CACHE
            + int(pedido["max_tokens"]) * forte.preco_saida_por_milhao) * ensaio.DESCONTO_DO_LOTE / 1e6


def custo_medido(uso: Mapping) -> float:
    """O custo em dólares do uso que a Anthropic devolveu, aos preços do Fable 5.2 no lote."""
    forte = rota_do_modelo.rota_forte()
    entrada = (uso["input_tokens"] + uso["cache_creation_input_tokens"] * ensaio.GRAVACAO_DO_CACHE
               + uso["cache_read_input_tokens"] * LEITURA_DO_CACHE) * forte.preco_entrada_por_milhao
    return round((entrada + uso["output_tokens"] * forte.preco_saida_por_milhao) * ensaio.DESCONTO_DO_LOTE / 1e6, 6)


# ---------- o lote mínimo ----------

def teto_por_duvida_em_dolares() -> float:
    """O teto do Ramon para uma dúvida, em dólares: 5 centavos de real a R$ 5,40 por dólar dão US$ 0,009259."""
    return TETO_POR_DUVIDA_EM_CENTAVOS_DE_REAL / 100 / REAIS_POR_DOLAR


def custo_esperado_por_duvida(duvidas: int) -> float:
    """O custo esperado de cada dúvida, em dólares, num lote com esse número de dúvidas: um pedido grava a parte fixa
    no cache e os outros leem. A fórmula, o exemplo e os extremos estão na docstring do módulo."""
    forte = rota_do_modelo.rota_forte()
    entrada = (duvidas * TOKENS_FORA_DO_CACHE_POR_DUVIDA + TOKENS_DA_PARTE_FIXA * ensaio.GRAVACAO_DO_CACHE
               + (duvidas - 1) * TOKENS_DA_PARTE_FIXA * LEITURA_DO_CACHE) * forte.preco_entrada_por_milhao
    saida = duvidas * TOKENS_DE_SAIDA_POR_DUVIDA * forte.preco_saida_por_milhao
    return (entrada + saida) * ensaio.DESCONTO_DO_LOTE / 1e6 / duvidas


def lote_minimo() -> int:
    """O menor número de dúvidas em que o custo esperado de cada uma cabe no teto por dúvida. O custo desce com o
    tamanho do lote, então o primeiro tamanho que cabe é o mínimo. Sem tamanho que caiba até a fila inteira de uma
    rodada (leitura.PAGINA), a conta sobe o erro em vez de devolver um lote que nunca sairia."""
    teto = teto_por_duvida_em_dolares()
    for duvidas in range(1, leitura.PAGINA + 1):
        if custo_esperado_por_duvida(duvidas) <= teto:
            return duvidas
    raise ValueError(f"nenhum lote de até {leitura.PAGINA} dúvidas custa US$ {teto:.6f} ou menos por dúvida: o lote "
                     f"de {leitura.PAGINA} custa US$ {custo_esperado_por_duvida(leitura.PAGINA):.6f}")


LOTE_MINIMO = lote_minimo()  # 5 dúvidas: US$ 0,009051 (4,89 centavos) cada, e com 4 seriam US$ 0,009460 (5,11)


# ---------- o estado do lote e o gasto do dia no S3 ----------

def le_estado(s3, cfg: leitura.Config) -> dict:
    return json.loads(leitura._le_texto(s3, cfg.balde, CHAVE_DO_ESTADO) or "{}")


def _guarda(s3, cfg: leitura.Config, estado: Mapping) -> None:
    ensaio._guarda(s3, cfg, CHAVE_DO_ESTADO, estado)


def chaves_no_lote(s3, cfg: leitura.Config) -> set[tuple]:
    """As chaves dos pares que estão num lote pendente ou num envio sem resposta. Eles não vão ao modelo de novo."""
    estado = le_estado(s3, cfg)
    return {tuple(par[campo] for campo in leitura.CAMPOS_DA_CHAVE)
            for nome in ("lote", "enviando") for par in ((estado.get(nome) or {}).get("pares") or {}).values()}


def _le_contador(s3, cfg: leitura.Config) -> dict:
    return json.loads(leitura._le_texto(s3, cfg.balde, leitura.CHAVE_DA_SEGUNDA_LEITURA) or "{}")


def _do_dia(contador: Mapping, dia: str) -> tuple[float, int]:
    """O custo reservado e os pedidos do relógio no dia, no mesmo campo e formato da leitura direta. Outro dia, ou
    campo ausente, vale zero."""
    do_dia = contador.get(leitura.CAMPO_DO_DIA_DO_RELOGIO) or {}
    if do_dia.get("dia") != dia:
        return 0.0, 0
    return float(do_dia.get("custo_maximo_em_dolares") or 0), int(do_dia.get("chamadas") or 0)


def _horas(desde: str | None, agora: datetime) -> float:
    return (agora - datetime.fromisoformat(desde)).total_seconds() / 3600 if desde else 0.0


# ---------- o envio sem resposta ----------

def acha_o_lote_do_envio(anthropic: Callable[..., bytes], enviando: Mapping, conhecidos: set[str]) -> str | None:
    """O id do lote que um envio sem resposta criou, ou None. É o lote mais antigo da lista da Anthropic criado na
    janela do envio, com o mesmo número de pedidos e que a rodada ainda não conhece."""
    desde = datetime.fromisoformat(enviando["desde"]).replace(tzinfo=BRASILIA)
    lista = json.loads(anthropic("GET", f"{ensaio.URL_DOS_LOTES}?limit={LOTES_DA_BUSCA}",
                                 tempo=TEMPO_DA_CONSULTA_EM_SEGUNDOS))
    achados: list[tuple[datetime, str]] = []
    for lote in (lista.get("data") if isinstance(lista, dict) else None) or []:
        ident = str(lote.get("id") or "")
        try:
            criado = datetime.fromisoformat(str(lote.get("created_at")))
        except ValueError:
            continue
        if criado.tzinfo is None:
            criado = criado.replace(tzinfo=UTC)
        depois = (criado - desde).total_seconds()
        pedidos = sum(int(valor or 0) for valor in (lote.get("request_counts") or {}).values())
        if (ensaio._ID_DO_LOTE.match(ident) and ident not in conhecidos and pedidos == len(enviando["pares"])
                and -MARGEM_DO_RELOGIO_EM_SEGUNDOS <= depois <= JANELA_DO_ENVIO_EM_SEGUNDOS):
            achados.append((criado, ident))
    return min(achados)[1] if achados else None


# ---------- a colheita ----------

def colhe(cfg: leitura.Config, banco: Callable[[dict], dict], anthropic: Callable[..., bytes], agora: datetime,
          lote: Mapping) -> dict:
    """Pergunta pelo lote e, se ele acabou, grava as respostas que vieram com sucesso. Devolve o que viu, com
    "acabou" dizendo se o lote foi colhido."""
    ident = lote["id"]
    visto = json.loads(anthropic("GET", f"{ensaio.URL_DOS_LOTES}/{ident}", tempo=TEMPO_DA_CONSULTA_EM_SEGUNDOS))
    situacao = visto.get("processing_status") if isinstance(visto, dict) else None
    if situacao != "ended":
        return {"acabou": False, "lote": ident, "situacao": situacao, "enviado_em": lote.get("enviado_em"),
                "pares_do_lote": len(lote["pares"]),
                "contagem_do_lote": visto.get("request_counts") if isinstance(visto, dict) else None,
                "expira_em": visto.get("expires_at") if isinstance(visto, dict) else None}
    texto = anthropic("GET", f"{ensaio.URL_DOS_LOTES}/{ident}/results",
                      tempo=TEMPO_DO_RESULTADO_EM_SEGUNDOS).decode("utf-8")
    pares = lote["pares"]
    uso = dict.fromkeys(ensaio.CAMPOS_DO_USO, 0)
    resultados: dict[str, int] = {}
    itens: list[dict] = []
    vistos: set[str] = set()
    leram_do_cache = pararam_no_max_tokens = nao_decidiu = 0
    for bruta in texto.splitlines():
        if not bruta.strip():
            continue
        linha = json.loads(bruta)
        do_par = linha.get("custom_id")
        if do_par not in pares or do_par in vistos:
            continue
        vistos.add(do_par)
        resultado = linha.get("result") or {}
        tipo = str(resultado.get("type") or "sem_tipo")
        resultados[tipo] = resultados.get(tipo, 0) + 1
        if tipo != "succeeded":  # com erro, cancelado ou expirado: não é cobrado, e a dúvida continua na fila
            continue
        mensagem = resultado.get("message") or {}
        usado = mensagem.get("usage") or {}
        for campo in ensaio.CAMPOS_DO_USO:
            uso[campo] += int(usado.get(campo) or 0)
        leram_do_cache += int(usado.get("cache_read_input_tokens") or 0) > 0
        pararam_no_max_tokens += mensagem.get("stop_reason") == "max_tokens"
        dito = leitura.resposta_da_linha({"modelOutput": mensagem})
        nao_decidiu += dito["categoria"] is None
        itens.append({**pares[do_par], **dito})
    soma = {"gravadas": 0, "em_duvida": 0, "ja_tinham_resposta": 0, "sem_publicacao": 0}
    prova = lote.get("prova") is True  # o lote de prova não chama a função do banco: nada é gravado
    for inicio in range(0, 0 if prova else len(itens), leitura.LOTE_DE_GRAVACAO):
        gravado = banco({"op": "classificacoes.gravar_do_modelo_forte",
                         "versao_do_criterio": lote["versao_do_criterio"],
                         "respostas": itens[inicio:inicio + leitura.LOTE_DE_GRAVACAO]})
        for campo in soma:
            soma[campo] += int(gravado.get(campo) or 0)
    custo = custo_medido(uso)
    return {"acabou": True, "lote": ident, "situacao": situacao, "enviado_em": lote.get("enviado_em"),
            "colhido_em": agora.isoformat(timespec="seconds"), "contagem_do_lote": visto.get("request_counts"),
            "pares_do_lote": len(pares), "respostas_lidas": len(itens),
            "voltaram_para_a_fila": len(pares) - len(itens), "resultados_do_lote": resultados,
            "o_modelo_nao_decidiu": nao_decidiu, "pararam_no_max_tokens": pararam_no_max_tokens, **soma,
            "resolvidas_pelo_modelo_forte": soma["gravadas"] - soma["em_duvida"],
            "continuam_em_duvida": soma["em_duvida"], "versao_do_criterio": lote["versao_do_criterio"],
            "tokens": {**uso, "entrada_total": uso["input_tokens"] + uso["cache_creation_input_tokens"]
                       + uso["cache_read_input_tokens"]},
            "pares_que_leram_do_cache": leram_do_cache, "custo_medido_em_dolares": custo,
            "custo_medido_por_duvida_em_dolares": round(custo / len(itens), 6) if itens else None,
            "custo_maximo_reservado_em_dolares": lote.get("custo_maximo_em_dolares"),
            **({"prova": True, "gravou_no_banco": False,
                "respostas_sem_duvida": sum(1 for item in itens if not item["duvida"]),
                "respostas_em_duvida": sum(1 for item in itens if item["duvida"]),
                "linhas_da_prova": itens} if prova else {})}


# ---------- o envio ----------

def envia(cfg: leitura.Config, s3, banco: Callable[[dict], dict], anthropic: Callable[..., bytes], agora: datetime,
          estado: dict, prova: bool = False) -> dict:
    """Lê a fila, reserva o custo máximo no gasto do dia do relógio e cria o lote. Devolve a conta e o que fez em
    "envio": "enviado", "fila_vazia", "espera_juntar" (a fila tem menos de LOTE_MINIMO dúvidas, e elas ficam na fila)
    ou "parou_no_teto" (o que sobra do teto do dia paga menos de LOTE_MINIMO dúvidas). O erro do pedido sobe com os
    pares guardados em enviando. Com prova, os pares são LOTE_MINIMO dúvidas que o modelo forte já leu, a fila não é
    lida, e o lote vai para o estado com "prova": true, para a colheita não gravar nada no banco."""
    if prova:
        lido = banco({"op": ensaio.OPERACAO_DA_AMOSTRA, "limite": LOTE_MINIMO})  # só lê
    else:
        lido = banco({"op": "classificacoes.duvidas_para_o_modelo_forte", "limite": leitura.PAGINA})
    pares, criterio, versao = lido["pares"], lido["criterio"], lido["versao_do_criterio"]
    dia = f"{agora:%Y-%m-%d}"
    contador = _le_contador(s3, cfg)
    gasto_antes, pedidos_antes = _do_dia(contador, dia)
    teto = leitura.TETO_DA_SEGUNDA_LEITURA_EM_DOLARES
    pedidos: list[dict] = []
    mapa: dict[str, dict] = {}
    reservado = 0.0
    juntou = len(pares) >= LOTE_MINIMO
    for par in pares if juntou else ():
        pedido = pedido_do_par(par, criterio)
        custo = custo_maximo(pedido)
        if gasto_antes + reservado + custo > teto:
            break
        do_par = f"par-{len(pedidos):04d}"
        pedidos.append({"custom_id": do_par, "params": pedido})
        mapa[do_par] = {campo: par[campo] for campo in leitura.CAMPOS_DA_CHAVE}
        if prova:  # a resposta que está no banco vai ao lado da resposta do lote no arquivo da prova
            mapa[do_par]["no_banco"] = par.get("no_banco")
        reservado += custo
    if len(pedidos) < LOTE_MINIMO:  # o lote menor que o mínimo custaria mais que o teto por dúvida, e não sai
        pedidos, mapa, reservado = [], {}, 0.0
    forte = rota_do_modelo.rota_forte()
    conta = {**({"prova": True, "lidas_pelo_modelo_forte_no_banco": lido.get("lidas_pelo_modelo_forte")} if prova
                else {"duvidas_que_esperavam_o_modelo_forte": lido["duvidas_sem_segunda_leitura"]}),
             "pares_da_fila_lida": len(pares), "pares_do_lote": len(pedidos), "lote_minimo": LOTE_MINIMO,
             "duvidas_esperando_juntar": 0 if juntou else len(pares),
             "teto_por_duvida_em_dolares": round(teto_por_duvida_em_dolares(), 6),
             "custo_esperado_por_duvida_em_dolares": (round(custo_esperado_por_duvida(len(pedidos)), 6)
                                                      if pedidos else None),
             "max_tokens": forte.max_tokens,
             "custo_maximo_do_lote_em_dolares": round(reservado, 6),
             "custo_maximo_por_par_em_dolares": round(reservado / len(pedidos), 6) if pedidos else 0.0,
             "ja_gasto_no_dia_em_dolares": round(gasto_antes, 6), "teto_em_dolares": teto,
             "contador_do_dia": leitura.CAMPO_DO_DIA_DO_RELOGIO, "versao_do_criterio": versao}
    leitura._log({"leitura": "custo", "modo": leitura.LOTE, "modelo": forte.modelo, **conta})  # antes do pedido
    if not pedidos and prova and not juntou:  # o banco tem menos de LOTE_MINIMO dúvidas lidas pelo modelo forte
        return {**conta, "envio": "sem_amostra"}
    if not pedidos:
        return {**conta, "envio": "fila_vazia" if not pares else "parou_no_teto" if juntou else "espera_juntar"}
    hora = agora.isoformat(timespec="seconds")
    # O custo e os pares entram no S3 antes do pedido: se a resposta se perder, o lote pode ter sido criado, e a
    # rodada seguinte procura por ele em vez de pagar outro pelos mesmos pares.
    contador[leitura.CAMPO_DO_DIA_DO_RELOGIO] = {
        "dia": dia, "custo_maximo_em_dolares": round(gasto_antes + reservado, 6),
        "chamadas": pedidos_antes + len(pedidos), "rota": forte.nome}
    ensaio._guarda(s3, cfg, leitura.CHAVE_DA_SEGUNDA_LEITURA, contador)
    enviando = {"desde": hora, "versao_do_criterio": versao, "custo_maximo_em_dolares": round(reservado, 6),
                "pares": mapa, **({"prova": True} if prova else {})}
    estado["enviando"] = enviando
    _guarda(s3, cfg, estado)
    criado = json.loads(anthropic("POST", ensaio.URL_DOS_LOTES, {"requests": pedidos},
                                  tempo=TEMPO_DO_ENVIO_EM_SEGUNDOS))
    ident = str(criado.get("id") or "") if isinstance(criado, dict) else ""
    if not ensaio._ID_DO_LOTE.match(ident):
        raise rota_do_modelo.ErroDaRota("Anthropic: a resposta da criação do lote veio sem o id do lote")
    leitura._log({"segunda_leitura_em_lote": "lote_criado", "lote": ident})  # antes do estado, para o id não se perder
    del estado["enviando"]
    estado["lote"] = {**enviando, "id": ident, "enviado_em": hora}
    _guarda(s3, cfg, estado)
    return {**conta, "envio": "enviado", "lote": ident, "enviado_em": hora,
            "situacao": criado.get("processing_status"), "expira_em": criado.get("expires_at")}


# ---------- a rodada do relógio ----------

def roda_do_relogio(cfg: leitura.Config, s3, banco: Callable[[dict], dict], anthropic: Callable[..., bytes],
                    agora: datetime, ritmo: leitura.Ritmo) -> dict:
    """A segunda leitura da rodada do relógio: colhe o lote que acabou e envia o seguinte, quando a fila tem pelo
    menos LOTE_MINIMO dúvidas. Devolve o resumo."""
    if not (cfg.balde and cfg.funcao_banco):
        raise leitura.LeituraParada("faltam CARGA_BALDE ou CARGA_FUNCAO_BANCO no ambiente da função")
    # A chamada à mão da segunda leitura está lendo a fila agora: o lote desta rodada levaria os mesmos pares.
    desde = _le_contador(s3, cfg).get("lendo_desde")
    if desde and (agora - datetime.fromisoformat(desde)).total_seconds() < leitura.TRAVA_EM_SEGUNDOS:
        return {"ok": True, "leitura": "outra_chamada_em_curso", "lendo_desde": desde}
    estado = le_estado(s3, cfg)
    forte = rota_do_modelo.rota_forte()
    resumo: dict = {"ok": True, "leitura": leitura.LOTE, "modo": leitura.LOTE, "rota": forte.nome,
                    "modelo": forte.modelo, "lotes_enviados": 0, "lotes_colhidos": 0, "lotes_pendentes": 0,
                    "lotes_abandonados": 0, "lote_minimo": LOTE_MINIMO}
    erros: list[str] = []

    def sem_tempo() -> bool:
        if ritmo.resta() >= TEMPO_MINIMO_EM_SEGUNDOS:
            return False
        resumo["parou_no_tempo"] = True
        return True

    enviando = estado.get("enviando")
    if enviando and not estado.get("lote") and not sem_tempo():  # o envio de uma rodada anterior ficou sem resposta
        try:
            achado = acha_o_lote_do_envio(anthropic, enviando, {str((estado.get("ultimo_colhido") or {}).get("lote"))})
        except (rota_do_modelo.ErroDaRota, ValueError) as erro:
            erros.append(f"o envio de {enviando['desde']} ficou sem resposta e a lista dos lotes não foi lida: {erro}")
            if _horas(enviando["desde"], agora) > ESPERA_DO_LOTE_EM_HORAS:
                del estado["enviando"]
                resumo["lotes_abandonados"] += 1
                _guarda(s3, cfg, estado)
        else:
            del estado["enviando"]
            if achado:
                estado["lote"] = {**enviando, "id": achado, "enviado_em": enviando["desde"], "achado_na_lista": True}
                resumo["envio_recuperado"] = achado
            else:  # nenhum lote nasceu daquele envio, e os pares voltam para a fila
                resumo["envio_sem_lote"] = enviando["desde"]
            _guarda(s3, cfg, estado)

    lote = estado.get("lote")
    if lote and not sem_tempo():
        try:
            visto = colhe(cfg, banco, anthropic, agora, lote)
        except (rota_do_modelo.ErroDaRota, ValueError, leitura.LeituraParada) as erro:
            erros.append(f"o lote {lote['id']} não foi colhido: {erro}"[:400])
        else:
            if visto.pop("acabou"):
                linhas = visto.pop("linhas_da_prova", None)
                if linhas is not None:  # o lote de prova: o resultado vai para o bucket, e não para o banco
                    visto["resultado"] = f"{PASTA_DA_PROVA}/resultado_{visto['lote']}.json"
                    ensaio._guarda(s3, cfg, visto["resultado"], {**visto, "linhas": linhas})
                resumo["colhido"] = visto
                resumo["lotes_colhidos"] = 1
                del estado["lote"]
                estado["ultimo_colhido"] = {campo: visto[campo] for campo in (
                    "lote", "enviado_em", "colhido_em", "pares_do_lote", "respostas_lidas", "voltaram_para_a_fila",
                    "custo_medido_em_dolares")} | ({"prova": True} if visto.get("prova") else {})
                _guarda(s3, cfg, estado)
            else:
                resumo["pendente"] = visto
        if estado.get("lote") and _horas(lote.get("enviado_em"), agora) > ESPERA_DO_LOTE_EM_HORAS:
            del estado["lote"]
            estado["ultimo_abandonado"] = {"lote": lote["id"], "enviado_em": lote.get("enviado_em"),
                                           "deixado_em": agora.isoformat(timespec="seconds")}
            _guarda(s3, cfg, estado)
            resumo["lotes_abandonados"] += 1
            resumo.pop("pendente", None)
            erros.append(f"o lote {lote['id']}, enviado em {lote.get('enviado_em')}, não foi colhido em "
                         f"{ESPERA_DO_LOTE_EM_HORAS} horas e foi deixado: as dúvidas dele voltam para a fila")

    if not estado.get("lote") and not estado.get("enviando") and not sem_tempo():
        try:
            resumo["enviado"] = envia(cfg, s3, banco, anthropic, agora, estado)
            resumo["lotes_enviados"] = int(resumo["enviado"]["envio"] == "enviado")
            # As dúvidas que esperam juntar o lote mínimo ficam na fila, sem prazo e sem erro para o alarme.
            resumo["duvidas_esperando_juntar"] = resumo["enviado"]["duvidas_esperando_juntar"]
        except (rota_do_modelo.ErroDaRota, ValueError) as erro:
            erros.append(f"o envio do lote parou com erro, e a rodada seguinte confere se ele foi criado: {erro}"[:400])

    resumo["lotes_pendentes"] = int(bool(estado.get("lote") or estado.get("enviando")))
    if erros:
        resumo.update({"ok": False, "erros": erros})
        leitura._log({"segunda_leitura": resumo})  # o que a rodada fez fica no log, e o erro sobe para o alarme
        raise leitura.LeituraParada("segunda leitura em lote: " + " | ".join(erros))
    return resumo


# ---------- o lote de prova, chamado à mão ----------

def prova(ev: Mapping, cfg: leitura.Config, s3, banco: Callable[[dict], dict], anthropic: Callable[..., bytes],
          agora: datetime, ritmo: leitura.Ritmo) -> dict:
    """O evento {"op": "prova_do_lote"}: envia um lote de prova com LOTE_MINIMO dúvidas que o modelo forte já leu,
    pelo envio de todo dia. A colheita é da rodada seguinte do relógio, e nela nada é gravado no banco. Com um lote
    pendente, com a leitura desligada ou com campo a mais no evento, nada é enviado."""
    base = {"ok": True, "prova": True, "leitura": leitura.OP_DA_PROVA_DO_LOTE, "lote_minimo": LOTE_MINIMO,
            "lotes_enviados": 0}
    if set(ev) - CAMPOS_DA_PROVA:
        return {**base, "ok": False, "envio": "prova_recusada",
                "erro": f"a prova do lote recebe só op, e vieram {sorted(set(ev) - CAMPOS_DA_PROVA)}"}
    if not cfg.ligada:  # quem colhe o lote é a rodada do relógio, e com a leitura desligada ele ficaria sem colher
        return {**base, "ok": False, "envio": "prova_recusada",
                "erro": "a leitura está desligada, e o lote de prova é colhido pela rodada do relógio"}
    if not (cfg.balde and cfg.funcao_banco):
        raise leitura.LeituraParada("faltam CARGA_BALDE ou CARGA_FUNCAO_BANCO no ambiente da função")
    desde = _le_contador(s3, cfg).get("lendo_desde")
    if desde and (agora - datetime.fromisoformat(desde)).total_seconds() < leitura.TRAVA_EM_SEGUNDOS:
        return {**base, "envio": "outra_chamada_em_curso", "lendo_desde": desde}
    estado = le_estado(s3, cfg)
    pendente = estado.get("lote") or estado.get("enviando")
    if pendente:  # é um lote por vez: a prova espera a rodada do relógio colher o que está pendente
        return {**base, "envio": "lote_pendente", "lote": pendente.get("id"),
                "enviado_em": pendente.get("enviado_em") or pendente.get("desde"),
                "pendente_e_prova": pendente.get("prova") is True}
    if ritmo.resta() < TEMPO_MINIMO_EM_SEGUNDOS:
        return {**base, "envio": "parou_no_tempo"}
    try:
        enviado = envia(cfg, s3, banco, anthropic, agora, estado, prova=True)
    except (rota_do_modelo.ErroDaRota, ValueError) as erro:
        raise leitura.LeituraParada("prova do lote: o envio parou com erro, e a rodada seguinte do relógio confere "
                                    f"se o lote foi criado: {erro}"[:400]) from None
    return {**base, "envio": enviado["envio"], "lotes_enviados": int(enviado["envio"] == "enviado"),
            "enviado": enviado, "colheita": "na rodada seguinte do relógio, sem gravar no banco",
            "resultado": f"{PASTA_DA_PROVA}/resultado_{enviado['lote']}.json" if enviado.get("lote") else None}
