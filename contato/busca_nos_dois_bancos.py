"""A busca de compra parecida nos dois bancos ao mesmo tempo, para a tela do piloto (item 0.1.13 do fluxo da compra, 20/12/2026).

Critério do Ramon, 20/12/2026: "uma busca deve levar até 2 segundos. Preferencialmente menos de 1 segundo.", "Antes baixar na hora o mais
parecido, ou o topk mais parecido.", "alguma mensagem de que o texto está sendo baixado com justificativa deve aparecer na tela do usuário." e
"Tem que carregar em 1s".

Para que serve: quando o servidor procura uma compra parecida com a que vai fazer, a tela pergunta ao mesmo tempo ao banco do piloto (as
compras de Contagem, base_de_leitura.buscar) e ao banco da captação (as compras do país inteiro, pelo índice de palavras do item 0.1.12).
O que consome: a função do banco do piloto (carga-mapa-compras-banco: base_de_leitura.buscar, compra_de_fora.estado, fila_da_noite.guardar),
a função do banco da captação (contato-venda-banco: compras_parecidas.buscar) e a função dos leitores (carga-mapa-compras-leitor:
compras.baixar_na_hora, disparada sem esperar).
Quem usa: contato/tela_do_piloto.py, nas rotas /compras-parecidas, /compras-parecidas/de-fora e /compras-parecidas/texto.
Como se prova: tests/test_busca_nos_dois_bancos.py e scripts/prova_da_tela_com_os_dois_bancos.py (o tempo no Mac, com os dois bancos de teste).

Entrada: o usuário, o tipo do documento e o objeto.
O que acontece:
1- As duas consultas saem juntas, cada uma numa linha de execução. A de Contagem tem PRAZO_DE_DENTRO_S. A de fora tem o próprio teto,
   PRAZO_DE_FORA_S, contado de quando saiu, e a página não espera por ela: a página sai quando a de Contagem chega, e leva a de fora só se ela
   chegou até lá (ou até ESPERA_DE_FORA_NA_PAGINA_S). Quando a de fora ainda está vindo, a página diz isso e o script da tela pede a parte de
   fora à rota /compras-parecidas/de-fora, que reaproveita a consulta que já saiu (a reserva em voo, por objeto, dura VIDA_NA_RESERVA_S).
   Uma consulta lenta ou caída não derruba a outra: a tela mostra o que chegou e diz o que faltou, com o motivo.
2- Das compras de fora, sai a de órgão de Contagem (ela já está na lista de dentro). O banco do piloto diz quais já têm arquivo lido.
3- Quando a compra de fora mais parecida não tem arquivo lido, a tela dispara a baixa das COMPRAS_BAIXADAS mais parecidas que têm arquivo no
   portal e ainda não foram lidas (contato/baixa_na_hora.py), sem esperar, e mostra o aviso com o motivo. O contrato do Tribunal de Contas de
   Minas não tem arquivo no portal federal (`baixar` nulo na captação): a tela diz isso na própria compra e não o conta na baixa.
   Antes de disparar, a tela reserva as compras no banco do piloto (baixa_na_hora.reservar, contato/tentativa_de_baixa.py) e só dispara as
   que reservou. A compra com baixa em curso não é disparada de novo (a tela mostra o aviso e espera o texto da baixa que já saiu), a que
   não rendeu texto legível espera o prazo da próxima tentativa, e com o portal em pausa nada é disparado. A tela diz cada caso.
4- O pedido sem compra parecida em nenhum dos dois bancos vai à fila da noite (fila_da_noite.guardar), e só quando os dois responderam.
Saída: {"dentro": {...}, "fora": {...}, "baixando": {...} ou nulo, "fila_da_noite": bool, "tempos_ms": {...}}.
"""
from __future__ import annotations

import re
import threading
import time
import unicodedata
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import wait as esperar
from dataclasses import dataclass
from typing import Any

Chamar = Callable[[str, dict], Any]
Disparar = Callable[[dict], None]

OP_DA_CAPTACAO = "compras_parecidas.buscar"
OP_DE_DENTRO = "base_de_leitura.buscar"
OP_ESTADO = "compra_de_fora.estado"
OP_FILA = "fila_da_noite.guardar"
OP_BAIXA = "compras.baixar_na_hora"        # contato/baixa_na_hora.py (OP), na função dos leitores
OP_RESERVA = "baixa_na_hora.reservar"     # contato/tentativa_de_baixa.py, no banco do piloto
PRAZO_DE_DENTRO_S = 1.5
PRAZO_DE_FORA_S = 9.0                     # a consulta da captação é cancelada no banco aos 8 s (TEMPO_MAXIMO_DA_CONSULTA_MS)
ESPERA_DE_FORA_NA_PAGINA_S = 0.5          # a página espera a de fora no máximo até aqui, se a de dentro chegou antes (sobra folga para o 1 s)
VIDA_NA_RESERVA_S = 30.0
COMPRAS_POR_GRUPO = 5
COMPRAS_BAIXADAS = 3
TETO_DO_AVISO_S = 60                      # o mesmo teto da baixa (baixa_na_hora.TETO_S): depois dele a tela para de esperar o texto
LIMIAR_DE_COMPRA_PARECIDA = 0.300         # o de base_de_leitura (a tela não importa o módulo, que traz o psycopg)
TAMANHO_MINIMO, TAMANHO_MAXIMO = 3, 2000
TIPOS = {"termo_de_referencia": "termo de referência", "estudo_tecnico": "estudo técnico preliminar", "edital": "edital",
         "contrato": "contrato"}
TIPO_PADRAO = "termo_de_referencia"
ESFERAS = {"M": "municipal", "E": "estadual", "F": "federal", "D": "distrital"}
PORTAL = "https://pncp.gov.br/app"
CHAVE_DO_PILOTO = re.compile(r"\d{14}-[12]-\d+/\d{4}")   # a de compra_de_fora.gravar (a captação aceita também o CNPJ com letras)

_linhas = ThreadPoolExecutor(max_workers=8, thread_name_prefix="dois-bancos")
_em_voo: dict[str, tuple[float, Future]] = {}
_trava_da_reserva = threading.Lock()


@dataclass
class Bancos:
    """Quem a busca chama. `captacao` nulo ou `disparar` nulo quer dizer que a tela não tem a função configurada."""
    piloto: Chamar
    captacao: Chamar | None
    disparar: Disparar | None


def chave_do_objeto(objeto: str) -> str:
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", objeto) if unicodedata.category(c) != "Mn")
    return " ".join(sem_acento.lower().split())


def link_do_portal(chave: dict | None) -> str | None:
    """O endereço da compra (CNPJ-1-...) ou do contrato (CNPJ-2-...) na página pública do portal, a mesma de busca_fora_de_contagem."""
    if not chave:
        return None
    pasta = "contratos" if "-2-" in str(chave.get("chave") or "") else "editais"
    return f"{PORTAL}/{pasta}/{chave['cnpj']}/{chave['ano']}/{chave['sequencial']}"


# --------------------------------------------------------------------------------------------- o contrato da captação, num lugar só

def compras_na_captacao(chamar: Chamar, objeto: str, limite: int = COMPRAS_POR_GRUPO) -> dict[str, Any]:
    """O único ponto da tela que conhece o contrato da busca da captação (operação compras_parecidas.buscar da função contato-venda-banco,
    item 0.1.12): objeto, limite por grupo, e na resposta as compras dos grupos minas, brasil e federal, nessa ordem, com `baixar` nulo
    quando não há arquivo no portal (o contrato do Tribunal de Contas de Minas). Se o contrato mudar, só esta função muda."""
    resposta = chamar(OP_DA_CAPTACAO, {"objeto": objeto, "limite": limite})
    compras = []
    for c in resposta["compras"]:
        baixar = c.get("baixar") or {}
        compra, contrato = baixar.get("compra"), baixar.get("contrato")
        compras.append({
            "chave": c["chave_origem"], "grupo": c["grupo"], "semelhanca": c["semelhanca"], "fonte": c["fonte"], "etapa": c["etapa"],
            "objeto": c["objeto"], "orgao": c["orgao"], "cnpj": c.get("cnpj_orgao"), "cidade": c.get("municipio"), "uf": c.get("uf"),
            "esfera": ESFERAS.get(c.get("esfera") or "", c.get("esfera")), "valor": c.get("valor"), "data": c.get("data"),
            "situacao": c.get("situacao"), "link": link_do_portal(compra or contrato),
            "baixar_compra": compra, "baixar_contrato": contrato, "sem_arquivo_no_portal": not (compra or contrato)})
    return {"compras": compras, "tempos_ms": resposta.get("tempos_ms")}


def compra_para_baixar(c: dict[str, Any], tipo: str) -> dict[str, Any] | None:
    """A compra no formato de compra_de_fora.gravar, com a chave que o tipo pede: a do contrato para o contrato, a da compra para os outros."""
    alvo = c["baixar_contrato"] if tipo == "contrato" else c["baixar_compra"]
    if not alvo or not CHAVE_DO_PILOTO.fullmatch(str(alvo.get("chave") or "")) or not c.get("uf") or c.get("esfera") not in ("municipal", "estadual", "federal", "distrital"):
        return None
    valor = c.get("valor")
    try:
        valor = float(valor) if valor is not None else None
    except (TypeError, ValueError):
        valor = None
    return {"chave_origem": alvo["chave"], "cnpj_orgao": alvo["cnpj"], "orgao": c.get("orgao"), "ano_da_compra": alvo["ano"],
            "numero_da_compra": str(alvo["sequencial"]), "objeto": " ".join(str(c.get("objeto") or "").split()) or None,
            "situacao": c.get("situacao"), "publicada_em": c.get("data"), "link_do_portal": link_do_portal(alvo), "esfera": c["esfera"],
            "municipio": c.get("cidade"), "uf": c["uf"], "valor_estimado": valor}


# ------------------------------------------------------------------------------------------------------------- as linhas

def _medida(chamar: Chamar, op: str, argumentos: dict) -> tuple[Any, float]:
    inicio = time.perf_counter()
    return chamar(op, argumentos), round((time.perf_counter() - inicio) * 1000, 1)


def _captacao_medida(chamar: Chamar, objeto: str) -> tuple[Any, float]:
    inicio = time.perf_counter()
    return compras_na_captacao(chamar, objeto), round((time.perf_counter() - inicio) * 1000, 1)


def _de_fora_em_voo(chamar: Chamar, objeto: str, relogio: Callable[[], float]) -> tuple[float, Future]:
    """A consulta de fora deste objeto que já saiu (a da página, quando o script pede a parte de fora depois), ou uma nova. A que falhou
    não é reaproveitada."""
    chave = chave_do_objeto(objeto)
    with _trava_da_reserva:
        agora = relogio()
        for k, (saiu, f) in list(_em_voo.items()):
            if agora - saiu > VIDA_NA_RESERVA_S:
                del _em_voo[k]
        guardada = _em_voo.get(chave)
        if guardada is not None and not (guardada[1].done() and guardada[1].exception() is not None):
            return guardada
        nova = (agora, _linhas.submit(_captacao_medida, chamar, objeto))
        _em_voo[chave] = nova
        return nova


def _desfecho(futuro: Future, nome: str, prazo_s: float) -> dict[str, Any]:
    if not futuro.done():
        return {"veio": False, "vindo": True, "motivo": f"a busca {nome} ainda não respondeu em {prazo_s:.1f} s"}
    erro = futuro.exception()
    if erro is not None:
        # o motivo vai à tela, e o detalhe do erro só ao registro da função (nada do erro vaza para quem usa)
        return {"veio": False, "vindo": False, "motivo": f"a busca {nome} falhou", "detalhe": f"{type(erro).__name__}: {str(erro)[:200]}"}
    dados, ms = futuro.result()
    return {"veio": True, "vindo": False, "dados": dados, "ms": ms}


def entrada(tipo: str, objeto: str) -> tuple[str, str]:
    tipo = tipo if tipo in TIPOS else TIPO_PADRAO
    objeto = " ".join(str(objeto or "").split())
    if not TAMANHO_MINIMO <= len(objeto) <= TAMANHO_MAXIMO:
        raise ValueError(f"o objeto tem de ter de {TAMANHO_MINIMO} a {TAMANHO_MAXIMO} letras")
    return tipo, objeto


def em_paralelo(funcao: Callable[..., Any], *argumentos: Any) -> Future:
    """Uma chamada numa das linhas da busca: a tela pede a cascata do usuário junto com as duas consultas, e não depois delas."""
    return _linhas.submit(funcao, *argumentos)


# ------------------------------------------------------------------------------------------------------------- a busca

def buscar(bancos: Bancos, *, usuario_id: int, tipo: str, objeto: str, esperar_de_fora: bool = False,
           relogio: Callable[[], float] = time.monotonic) -> dict[str, Any]:
    """A página: as duas consultas juntas, a de dentro com o prazo dela, a de fora até a de dentro chegar (ou com o teto inteiro, com
    esperar_de_fora, que é o caminho da página sem script)."""
    tipo, objeto = entrada(tipo, objeto)
    inicio = relogio()
    t0 = time.perf_counter()
    dentro = _linhas.submit(_medida, bancos.piloto, OP_DE_DENTRO, {"usuario_id": usuario_id, "tipo": tipo, "objeto": objeto})
    fora = _de_fora_em_voo(bancos.captacao, objeto, relogio) if bancos.captacao else None
    esperar([dentro], timeout=PRAZO_DE_DENTRO_S)
    if fora is not None:
        saiu, futuro = fora
        ate = saiu + (PRAZO_DE_FORA_S if esperar_de_fora else max(ESPERA_DE_FORA_NA_PAGINA_S, relogio() - inicio))
        esperar([futuro], timeout=max(0.0, ate - relogio()))
    de_dentro = _desfecho(dentro, "nas compras de Contagem", PRAZO_DE_DENTRO_S)
    if fora is None:
        de_fora = {"veio": False, "vindo": False, "motivo": "a tela não tem a função do banco da captação configurada"}
    else:
        de_fora = _desfecho(fora[1], "nas compras de outras cidades", PRAZO_DE_FORA_S if esperar_de_fora else relogio() - inicio)
    resultado = {"tipo": tipo, "objeto": objeto, "dentro": de_dentro, "fora": de_fora, "baixando": None, "fila_da_noite": False,
                 "dentro_vazio": de_dentro["veio"] and _dentro_vazio(de_dentro["dados"])}
    if de_fora["veio"]:
        resultado.update(_completar_de_fora(bancos, usuario_id, tipo, objeto, de_fora, resultado["dentro_vazio"]))
    resultado["tempos_ms"] = {"dentro": de_dentro.get("ms"), "fora": de_fora.get("ms"), "pagina": round((time.perf_counter() - t0) * 1000, 1)}
    return resultado


def de_fora(bancos: Bancos, *, usuario_id: int, tipo: str, objeto: str, dentro_vazio: bool,
            relogio: Callable[[], float] = time.monotonic) -> dict[str, Any]:
    """A parte de fora, que o script da tela pede quando a página saiu antes dela. Reaproveita a consulta em voo e respeita o teto dela."""
    tipo, objeto = entrada(tipo, objeto)
    t0 = time.perf_counter()
    if not bancos.captacao:
        return {"tipo": tipo, "objeto": objeto, "fora": {"veio": False, "vindo": False, "motivo": "a tela não tem a função do banco da captação configurada"},
                "baixando": None, "fila_da_noite": False}
    saiu, futuro = _de_fora_em_voo(bancos.captacao, objeto, relogio)
    esperar([futuro], timeout=max(0.0, saiu + PRAZO_DE_FORA_S - relogio()))
    fora = _desfecho(futuro, "nas compras de outras cidades", PRAZO_DE_FORA_S)
    if fora.get("vindo"):
        fora["vindo"] = False   # o teto próprio acabou: daqui em diante é "não veio"
    resultado = {"tipo": tipo, "objeto": objeto, "fora": fora, "baixando": None, "fila_da_noite": False}
    if fora["veio"]:
        resultado.update(_completar_de_fora(bancos, usuario_id, tipo, objeto, fora, dentro_vazio))
    resultado["tempos_ms"] = {"fora": fora.get("ms"), "rota": round((time.perf_counter() - t0) * 1000, 1)}
    return resultado


def _cnpj(valor: Any) -> str | None:
    texto = str(valor or "")
    return texto if len(texto) == 14 and texto.isdigit() else None


def _dentro_vazio(dados: dict[str, Any]) -> bool:
    return not dados["sinal"]["contagem_tem_compra_parecida"] and not dados["outra_esfera"]["compras_parecidas"]


def _completar_de_fora(bancos: Bancos, usuario_id: int, tipo: str, objeto: str, fora: dict[str, Any], dentro_vazio: bool) -> dict[str, Any]:
    """Tira as compras de órgão de Contagem, marca as que já têm arquivo lido, dispara a baixa quando a mais parecida não tem e guarda o
    pedido na fila da noite quando nenhum dos dois bancos achou nada."""
    compras = [dict(c) for c in fora["dados"]["compras"]]   # cópia: a resposta fica na reserva em voo e não pode mudar
    fora["dados"] = {**fora["dados"], "compras": compras}
    extra: dict[str, Any] = {"baixando": None, "fila_da_noite": False}
    if compras:
        # uma pergunta só ao banco do piloto: a chave que a captação mostrou e a que a baixa usaria (a da compra, quando a linha é contrato)
        consulta: dict[str, str | None] = {}
        for c in compras:
            c["para_baixar"] = compra_para_baixar(c, tipo)
            consulta.setdefault(c["chave"], _cnpj(c.get("cnpj")))
            if c["para_baixar"]:
                consulta.setdefault(c["para_baixar"]["chave_origem"], c["para_baixar"]["cnpj_orgao"])
        try:
            estado = bancos.piloto(OP_ESTADO, {"compras": [{"chave": k, "cnpj": v} for k, v in consulta.items() if 1 <= len(k) <= 80][:60],
                                               "tipo": tipo})["compras"]
        except Exception as erro:  # noqa: BLE001 - o banco do piloto caiu: a lista de fora sai assim mesmo, sem baixa e sem fila
            for c in compras:
                c["de_contagem"], c["arquivo_lido"], c["baixando"] = False, None, False
            extra["sem_estado"] = f"o banco do piloto não disse quais já têm arquivo lido ({type(erro).__name__})"
            return extra
        for c in compras:
            e = estado.get(c["chave"], {})
            a = estado.get(c["para_baixar"]["chave_origem"], {}) if c["para_baixar"] else {}
            c["de_contagem"] = bool(e.get("de_contagem") or a.get("de_contagem"))
            c["arquivo_lido"] = bool(e.get("tem_arquivo_lido") or a.get("tem_arquivo_lido"))
            c["baixando"] = False
        compras[:] = [c for c in compras if not c["de_contagem"]]
    if compras and not compras[0]["arquivo_lido"]:
        alvo = [c for c in compras[:COMPRAS_BAIXADAS] if c["para_baixar"] and not c["arquivo_lido"]]
        if alvo:
            extra["baixando"] = _disparar_baixa(bancos, tipo, alvo, dentro_vazio)
    elif not compras and dentro_vazio:
        try:
            bancos.piloto(OP_FILA, {"usuario_id": usuario_id, "tipo": tipo, "objeto": objeto})
            extra["fila_da_noite"] = True
        except Exception as erro:  # noqa: BLE001 - o pedido não entrou na fila: a tela diz isso em vez de prometer a leitura da noite
            extra["sem_fila"] = f"o pedido não entrou na fila da noite ({type(erro).__name__})"
    return extra


def _disparar_baixa(bancos: Bancos, tipo: str, alvo: list[dict[str, Any]], dentro_vazio: bool) -> dict[str, Any]:
    chaves = [c["para_baixar"]["chave_origem"] for c in alvo]
    aviso = aviso_da_baixa(tipo, alvo, dentro_vazio)
    if bancos.disparar is None:
        return {"chaves": chaves, "aviso": aviso, "disparou": False, "motivo": "a tela não tem a função dos leitores configurada"}
    try:
        reserva = bancos.piloto(OP_RESERVA, {"tipo": tipo, "chaves": chaves})
    except Exception as erro:  # noqa: BLE001 - sem a reserva, nada sai ao portal: a tela diz isso e a lista continua
        return {"chaves": chaves, "aviso": aviso, "disparou": False, "motivo": f"o banco do piloto não reservou a baixa ({type(erro).__name__})"}
    if reserva.get("pausa"):
        return {"chaves": chaves, "aviso": aviso, "disparou": False,
                "motivo": f"o portal federal recusou um pedido e as baixas estão em pausa até {reserva['pausa']['ate']} (horário de Brasília)"}
    reservadas = list(reserva.get("reservadas") or [])
    outras = reserva.get("outras") or {}
    em_curso = [k for k, v in outras.items() if v.get("situacao") == "em_curso"]
    seguem = [c for c in alvo if c["para_baixar"]["chave_origem"] in reservadas or c["para_baixar"]["chave_origem"] in em_curso]
    if not seguem:
        datas = sorted({v["depois_de"] for v in outras.values() if v.get("depois_de")})
        sem_texto = any(v.get("situacao") == "sem_texto" for v in outras.values())
        return {"chaves": chaves, "aviso": aviso, "disparou": False,
                "motivo": ("a última tentativa não rendeu texto legível" if sem_texto else "a última tentativa não terminou bem")
                + (f", e a próxima fica para depois de {datas[0]}" if datas else "")}
    if reservadas:
        try:
            bancos.disparar({"op": OP_BAIXA, "tipo": tipo,
                             "compras": [c["para_baixar"] for c in alvo if c["para_baixar"]["chave_origem"] in reservadas]})
        except Exception as erro:  # noqa: BLE001 - a baixa que não saiu vira aviso na tela, e a lista de fora continua
            return {"chaves": chaves, "aviso": aviso, "disparou": False, "motivo": f"a baixa não saiu ({type(erro).__name__})"}
    for c in seguem:
        c["baixando"] = True
    seguem_chaves = [c["para_baixar"]["chave_origem"] for c in seguem]
    return {"chaves": seguem_chaves, "aviso": aviso_da_baixa(tipo, seguem, dentro_vazio), "disparou": True, "motivo": None,
            "ja_em_curso": [k for k in seguem_chaves if k in em_curso]}


def aviso_da_baixa(tipo: str, alvo: list[dict[str, Any]], dentro_vazio: bool) -> str:
    """O aviso com a justificativa, na tela enquanto o texto não chega."""
    n = len(alvo)
    quais = "da compra mais parecida" if n == 1 else f"das {n} compras mais parecidas"
    onde = "de outras cidades" if all(c.get("esfera") == "municipal" for c in alvo) else "de outras cidades e órgãos"
    documento = TIPOS[tipo]
    if dentro_vazio:
        return (f"Contagem ainda não fez essa compra, e o sistema está baixando do portal federal o {documento} {quais} {onde}. "
                "O texto aparece aqui quando chegar.")
    return (f"O sistema está baixando do portal federal o {documento} {quais} {onde}, porque a mais parecida ainda não tem o arquivo "
            "lido no sistema. O texto aparece aqui quando chegar.")


def texto_chegou(bancos: Bancos, *, tipo: str, chaves: list[str]) -> dict[str, Any]:
    """Se o texto de alguma compra da baixa já chegou ao banco do piloto, e o começo dele."""
    tipo = tipo if tipo in TIPOS else TIPO_PADRAO
    chaves = [c for c in chaves if isinstance(c, str) and 1 <= len(c) <= 80][:COMPRAS_BAIXADAS]
    if not chaves:
        return {"chegou": False, "trecho": None}
    r = bancos.piloto(OP_ESTADO, {"compras": [{"chave": c, "cnpj": None} for c in chaves], "tipo": tipo, "com_trecho": True})
    return {"chegou": r["trecho"] is not None, "trecho": r["trecho"]}
