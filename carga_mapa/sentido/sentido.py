"""A função carga-mapa-compras-sentido: o modelo aberto de vetores da busca por sentido (item 0.1.4, Decisão 118 de 22/12/2026).

Para que serve: a busca por sentido da base de leitura do redator dá a cada compra antiga de Contagem e a cada pedido novo um vetor (uma
lista de 768 números em que textos de mesmo sentido ficam perto), para achar a compra parecida mesmo quando o servidor escreve com as
palavras dele. O Titan V2 do Bedrock está com cota 0 na conta, e por isso o vetor sai deste modelo aberto, o intfloat/multilingual-e5-base
(licença MIT), rodando numa função própria com o modelo dentro da imagem. A medida de 22/12/2026 no Mac (dados/busca_por_sentido_destravar
_2026-12-22.txt, parte B), com este modelo trazendo 7 das 10 candidatas do juiz: 20 de 20 no texto do portal, 19 de 20 em paráfrase e
2 falsas em 40 pedidos nunca comprados, 17 ms por vetor e 1,14 GB de memória.
O que consome: os pesos do modelo, baixados na montagem da imagem (carga_mapa/sentido/Dockerfile) na revisão fixa REVISAO, e o torch.
Quem usa: a tela (contato/tela_do_piloto.py), para o vetor do pedido, e a cópia noturna (contato/lambdas/compras_copia.py), para o das
compras novas, as duas pelo contato/vetor_de_sentido.py. A cada 5 minutos o contato/copias_do_sentido.py manda 5 toques juntos
({"toque": "sentido", "segura_ms": 400}), para 5 cópias desta função ficarem acordadas (Decisão 202 de 23/12/2026).
Os pesos são lidos antes do pedido (24/12/2026): carregar o modelo só mapeia o arquivo de 1,1 GB, e o pedaço que um texto usa pela primeira vez vinha do
disco da imagem na hora. Na prova cega de 24/12/2026 o vetor levou 497 ms na página e 205 ms no mesmo texto repetido. A cópia começa a ler o arquivo
inteiro assim que sobe, em outra linha de execução (comecar_a_leitura), o pedido não espera por isso, e o toque espera, porque fora de uma chamada a AWS
congela a cópia e a leitura para.
Como se prova: tests/test_sentido_da_imagem.py (o contrato, sem o modelo) e a fumaça no ar.

Entrada: {"op": "vetores", "tipo": "query" ou "passage", "textos": [de 1 a TEXTOS_POR_CHAMADA textos]}, ou {"toque": "sentido"} com "segura_ms", se quiser.
O toque devolve {"toque": "ok", "copia", "pesos_lidos", "ms"}, com o nome da cópia que respondeu e se ela já leu os pesos inteiros.
Processamento: o mesmo da medida (busca_por_sentido_destravar_vetores_locais.py): o texto perde os espaços repetidos e ganha "query: "
(o pedido) ou "passage: " (o objeto da compra) na frente, como o modelo pede. O tokenizador corta em 512 tokens, o modelo devolve um vetor
por token, a média dos tokens (sem o enchimento) vira o vetor do texto e ele é levado à norma 1.
Saída: {"ok": true, "modelo", "dimensoes", "vetores": [base64 dos 768 números de 4 bytes, little-endian, na mesma ordem], "ms"}, o mesmo
formato que contato/vetor_de_sentido.py lê (de_base64). Erro de entrada volta {"ok": false, "erro"}, sem levantar.
"""
from __future__ import annotations

import base64
import os
import struct
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

MODELO = "intfloat/multilingual-e5-base"
REVISAO = "d128750597153bb5987e10b1c3493a34e5a4502a"  # a do cache do Mac na medida de 22/12/2026
DIMENSOES = 768
PASTA_DO_MODELO = os.environ.get("CONTATO_PASTA_DO_MODELO", "/opt/modelo")
PREFIXOS = {"query": "query: ", "passage": "passage: "}
TEXTOS_POR_CHAMADA = 64
TEXTOS_POR_PASSADA = 8           # quantos textos o modelo lê de uma vez: com 512 tokens cada, cabe folgado nos 2,5 GB da função
TAMANHO_MAXIMO_DO_TEXTO = 8000   # caracteres, o mesmo corte de contato/vetor_de_sentido.py
TOKENS_MAXIMOS = 512
SEGURA_NO_MAXIMO_MS = 2000       # quanto um toque pode segurar a cópia
TEXTO_DO_TOQUE = "aquisição de material de escritório para as escolas"
ARQUIVO_DOS_PESOS = "model.safetensors"
BLOCO_DA_LEITURA = 1024 * 1024
LEITURAS_JUNTAS = 16             # a espera é do disco da imagem, e não do processador
ESPERA_DA_LEITURA_S = 30.0       # quanto um toque espera a leitura. O que faltar continua no toque seguinte

_tokenizador = None
_modelo = None
_leitura: threading.Thread | None = None
_copia = uuid.uuid4().hex[:12]     # uma por container: é como quem toca sabe que acordou cópias diferentes


def carregar() -> None:
    """Carrega o tokenizador e o modelo uma vez por container (na partida, fora do tempo do pedido)."""
    global _tokenizador, _modelo
    if _modelo is not None:
        return
    import torch
    from transformers import AutoModel, AutoTokenizer
    torch.set_grad_enabled(False)
    _tokenizador = AutoTokenizer.from_pretrained(PASTA_DO_MODELO)
    _modelo = AutoModel.from_pretrained(PASTA_DO_MODELO).eval()


def ler_os_pesos() -> None:
    """Traz o arquivo dos pesos do disco da imagem para a memória de arquivos do sistema, a mesma que o modelo mapeou, e joga fora o que leu. Não copia os
    pesos: a cópia ocuparia memória que o sistema não pode soltar, e a função tem 2,5 GB. Se falhar, o pedido lê o pedaço dele na hora, como antes."""
    inicio = time.perf_counter()
    try:
        with open(os.path.join(PASTA_DO_MODELO, ARQUIVO_DOS_PESOS), "rb", buffering=0) as arquivo, ThreadPoolExecutor(LEITURAS_JUNTAS) as leitores:
            inteiro = os.fstat(arquivo.fileno()).st_size
            lidos = sum(leitores.map(lambda onde: len(os.pread(arquivo.fileno(), BLOCO_DA_LEITURA, onde)), range(0, inteiro, BLOCO_DA_LEITURA)))
        print(f"[sentido] pesos lidos: {lidos} de {inteiro} bytes em {time.perf_counter() - inicio:.1f} s", flush=True)
    except OSError as erro:
        print(f"[sentido] pesos nao lidos: {type(erro).__name__}", flush=True)


def comecar_a_leitura() -> threading.Thread:
    """Uma leitura por container, na primeira vez que alguém pede. Volta na hora."""
    global _leitura
    if _leitura is None:
        _leitura = threading.Thread(target=ler_os_pesos, daemon=True)
        _leitura.start()
    return _leitura


def texto_de_entrada(texto: str, tipo: str) -> str:
    return PREFIXOS[tipo] + " ".join(str(texto).split())[:TAMANHO_MAXIMO_DO_TEXTO]


def para_base64(numeros) -> str:
    """Os números em 4 bytes cada, little-endian, em base64: o formato de contato/vetor_de_sentido.py (para_base64 e de_base64)."""
    return base64.b64encode(struct.pack(f"<{len(numeros)}f", *numeros)).decode("ascii")


def vetores(textos: list[str], tipo: str) -> list[list[float]]:
    """Um vetor de norma 1 por texto, na mesma ordem: média dos tokens sem o enchimento, como na medida."""
    import torch
    carregar()
    saida: list[list[float]] = []
    entradas = [texto_de_entrada(t, tipo) for t in textos]
    for i in range(0, len(entradas), TEXTOS_POR_PASSADA):
        lote = _tokenizador(entradas[i:i + TEXTOS_POR_PASSADA], padding=True, truncation=True, max_length=TOKENS_MAXIMOS,
                            return_tensors="pt")
        h = _modelo(**lote).last_hidden_state
        mascara = lote["attention_mask"].unsqueeze(-1).float()
        media = (h * mascara).sum(1) / mascara.sum(1)
        saida += torch.nn.functional.normalize(media, dim=-1).tolist()
    return saida


def _erro_de_entrada(evento: object) -> str | None:
    if not isinstance(evento, dict) or set(evento) != {"op", "tipo", "textos"} or evento.get("op") != "vetores":
        return 'o evento e {"op": "vetores", "tipo": "query" ou "passage", "textos": [...]}'
    if evento["tipo"] not in PREFIXOS:
        return "tipo e query (o pedido) ou passage (o objeto da compra)"
    textos = evento["textos"]
    if not isinstance(textos, list) or not 1 <= len(textos) <= TEXTOS_POR_CHAMADA or not all(
            isinstance(t, str) and t.strip() for t in textos):
        return f"textos e uma lista de 1 a {TEXTOS_POR_CHAMADA} textos com alguma letra"
    return None


def handler(evento: object = None, contexto: object = None) -> dict:
    if isinstance(evento, dict) and evento.get("toque") == "sentido" and set(evento) <= {"toque", "segura_ms"}:
        inicio = time.perf_counter()
        segura = evento.get("segura_ms", 0)
        # o cálculo tira os pesos do disco da imagem: a cópia que só carregava o modelo levava até 21,7 s no primeiro pedido (23/12/2026)
        vetores([TEXTO_DO_TOQUE], "query")
        leitura = comecar_a_leitura()
        leitura.join(ESPERA_DA_LEITURA_S)
        if isinstance(segura, int) and 0 < segura <= SEGURA_NO_MAXIMO_MS:
            time.sleep(max(0.0, segura / 1000 - (time.perf_counter() - inicio)))
        return {"toque": "ok", "copia": _copia, "pesos_lidos": not leitura.is_alive(), "ms": round((time.perf_counter() - inicio) * 1000, 1)}
    erro = _erro_de_entrada(evento)
    if erro:
        return {"ok": False, "erro": erro}
    inicio = time.perf_counter()
    numeros = vetores(evento["textos"], evento["tipo"])
    return {"ok": True, "modelo": MODELO, "dimensoes": DIMENSOES, "vetores": [para_base64(v) for v in numeros],
            "ms": round((time.perf_counter() - inicio) * 1000, 1)}


if os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
    carregar()  # na partida da função (init), para o primeiro pedido não pagar a carga
    comecar_a_leitura()  # depois da carga, que já leva de 8 a 9,5 s dos 10 s que a AWS dá à partida
