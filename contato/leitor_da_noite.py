"""O leitor único da noite, às 00:30, no Fargate (item 0.1.15 do sistema de compras de Contagem, 20/12/2026).

Entrada: o relógio das 00:30 de Brasília (carga_mapa/terraform/compras_leitura_de_imagem.tf) sobe o contêiner das fontes com
`python -m contato.leitor_da_noite`. Ele fala com o banco do piloto pela função carga-mapa-compras-banco e com o portal federal.
O que acontece, nesta ordem e com um tempo-limite só (LEITOR_DA_NOITE_TEMPO_S, 6.300 s) que cobre todas as etapas:
0- A atualização das fontes (contato/atualizacao_da_noite.py, com a chave ATUALIZACAO_DAS_FONTES_LIGADA e teto de 900 s): os decretos de
   Contagem a cada 30 dias e pelo botão (item 0.1.7) e as decisões novas do TCE-MG e do TCU toda noite (item 0.1.11), pelas Decisões 97
   e 98 do Ramon (22/12/2026: "Decisão 97 roda dentro da leitura da meia-noite e meia." e "Decisão 98, também dentro da leitura da
   meia-noite e meia."). Ela fala com outros portais (a legislação de Contagem, o diário do TCE-MG e o CSV do TCU), então um bloqueio
   lá vira aviso e não para as etapas do portal federal.
1- Os arquivos das compras de Contagem: a leitura de texto que a função dos leitores fazia às 05:30 (contato/documentos_da_compra_leitor.py).
   Antes da fila, quando a regra da separação em partes mudou, ela pede ao banco que separe de novo os textos já guardados (24/12/2026), um
   lote por pedido. Pede ao banco as compras sem leitura, lê uma por uma e, no fim, mede os textos antigos com o tempo que sobra. Uma compra que falha
   (erro do banco, resposta estranha do portal) é anotada e a fila segue na próxima. Só a recusa do portal (401, 403, 429, 451, 5xx ou
   página de verificação) para tudo, e nenhuma etapa seguinte baixa nada, porque o robô é honesto. A exceção é a compra que o portal já tinha
   recusado noutra rodada (25/12/2026): na segunda recusa ela vai para a lista das recusadas, que documentos_da_compra.contar mostra, a rodada segue
   e sai com o aviso. Até ali toda rodada parava outra vez na mesma compra. Duas compras recusadas uma depois da outra param a rodada, porque aí o
   bloqueio é do portal, e o 429 e a página de verificação param sempre, porque falam do robô (contato/recusa_do_portal.py).
2- A leitura de imagem do que veio escaneado (contato/leitura_de_imagem.py, com a chave LEITURA_DE_IMAGEM_LIGADA). O arquivo que o portal recusa
   segue a mesma regra da compra recusada, com a lista dele em leitura_de_imagem.contar. A compra recusada no fim da etapa 1 conta como a
   anterior do primeiro arquivo daqui, porque o portal é o mesmo.
A carga das compras de 2024 e 2025 (Decisões 134 e 166, 23/12/2026): enquanto o banco diz que falta ler alguma compra de antes de 2026
(`da_carga`), a rodada que começa à meia-noite dá 3 horas à etapa 1, e o total cresce o mesmo tanto. Quando a contagem chega a zero, a
rodada seguinte volta sozinha aos 45 minutos, sem publicação e sem variável para desfazer. Passado CARGA_ATE os 45 minutos valem de
qualquer jeito. A rodada à mão, de dia, fica nos 45 minutos. De 1 a 4 de janeiro a carga não anda, porque os relógios do plano anual (04:00 e
04:30) usam a mesma trava: as compras dela ficam na fila e as novas são lidas.
Pedir de novo a lista das compras sem termo (24/12/2026): o leitor passou a baixar o termo que o órgão publicou como "Outros Documentos", e as
compras já lidas não voltam sozinhas. O disparo à mão com LEITOR_DA_NOITE_SEM_TERMO_ANTES_DE (data e hora ISO com o fuso) traz, no fim da
fila, as compras sem termo de referência seguro cuja lista foi lida antes desse instante. Cada uma é pedida uma vez, porque a leitura nova
passa do instante, e um segundo disparo com o mesmo instante só faz o que faltou. A rodada das 00:30 não tem essa variável.
A etapa da fila dos pedidos sem nada parecido (item 0.1.13), que estava desligada, saiu em 22/12/2026, porque o Ramon recusou a
arquitetura ("Fila de pedidos: eu nunca aceitei essa arquitetura.", 15:33:01): o servidor não espera a noite pela resposta do pedido.
Ninguém é lido duas vezes na mesma noite: toda compra que entra na etapa 1 vai para a lista `vistas`, e o banco pode devolvê-la de novo
(a que falhou sem resposta volta sem espera), mas ela é descartada. A leitura de imagem tem a lista dela de arquivos. Uma rodada por
vez: a etapa 1 usa a trava "leitor" do banco (a mesma da função dos leitores) e a etapa 2 usa a dela.
Saída: um JSON no log com a contagem de cada etapa. O código de saída é 1 quando o portal recusou o robô, 2 quando falta programa da
leitura de imagem (a etapa 1 já rodou), 3 quando a atualização das fontes deixou aviso (decreto novo de compras que entrou,
decreto de Contagem citado e fora da base, bloqueio ou falha de gravação) ou quando uma compra ou um arquivo escaneado foi para a lista dos recusados, e 0 no resto. O alarme da tarefa parada com código diferente
de 0 (carga_mapa/terraform/alerta.tf) é o que leva o aviso por e-mail.

Rodar à mão (no contêiner): python -m contato.leitor_da_noite, com LEITOR_DA_NOITE_LIGADO=1
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import sys
import time
from collections.abc import Callable, Mapping
from typing import Any
from zoneinfo import ZoneInfo

from carga_mapa import rodada
from contato import documentos_da_compra_leitor as leitor
from contato import leitura_de_imagem, recusa_do_portal
from contato.compras_leitor import Prazo
from contato.nova_tentativa import registro_na_captacao
from contato.porta_do_cpf import para_o_log

CHAVE_LIGADO = "LEITOR_DA_NOITE_LIGADO"
CHAVE_TEMPO = "LEITOR_DA_NOITE_TEMPO_S"
CHAVE_TEMPO_DOS_ARQUIVOS = "LEITOR_DA_NOITE_ARQUIVOS_S"
CHAVE_SEM_TERMO = "LEITOR_DA_NOITE_SEM_TERMO_ANTES_DE"
TEMPO_TOTAL_S = 6300.0            # 105 minutos, o default do Terraform: 45 dos arquivos, 55 da leitura de imagem e 5 de folga (eram da fila)
TEMPO_DOS_ARQUIVOS_S = 2700.0     # o teto da etapa 1
TEMPO_DOS_ARQUIVOS_NA_CARGA_S = 10800.0   # 3 horas: com os 15 minutos da etapa 0 a etapa 1 acaba até 03:45, antes dos relógios das 04:00
CARGA_ATE = dt.date(2027, 1, 31)  # o fim de garantia: uma compra que falha toda noite não segura o teto maior para sempre
DIAS_SEM_CARGA = ((1, 1), (1, 2), (1, 3), (1, 4))   # (mês, dia)
FUSO = ZoneInfo("America/Sao_Paulo")
TEMPO_DAS_FONTES_S = 900.0        # o teto da etapa 0 (contato/atualizacao_da_noite.TEMPO_S)
SAIDA_COM_AVISO = leitura_de_imagem.SAIDA_COM_AVISO
RESERVA_DA_IMAGEM_S = 600.0       # as etapas 0 e 1 nunca comem os últimos 10 minutos: a leitura de imagem sempre tem a vez dela
NOME_DA_TRAVA = "leitor"          # a mesma da função dos leitores (contato/lambdas/compras_leitor.py)
SEGUNDOS_DA_TRAVA = 1200          # o máximo que a trava do banco aceita
RESERVA_DA_TRAVA_S = 240.0
FALHAS_SEGUIDAS_PARA_PARAR = 5    # o banco fora do ar falha em todas: parar poupa o tempo
MAXIMO_DO_LOTE = leitor.LIMITE_MAXIMO_DE_COMPRAS
LOTE_DE_COMPRAS = 50
Pedir = Callable[[str, dict], Any]
AtualizarFontes = Callable[[float], dict]

class _Trava:
    """A trava "leitor" do banco: vale até 1200 s e é renovada (soltar e pegar de novo) entre compras."""

    def __init__(self, pedir: Pedir, dono: str, relogio: Callable[[], float]) -> None:
        self._pedir, self.dono, self._relogio, self._ate = pedir, dono, relogio, 0.0

    def pegar(self) -> bool:
        pegou = bool(self._pedir("trava_do_leitor.pegar", {"nome": NOME_DA_TRAVA, "dono": self.dono, "segundos": SEGUNDOS_DA_TRAVA})["pegou"])
        if pegou:
            self._ate = self._relogio() + SEGUNDOS_DA_TRAVA
        return pegou

    def renovar_se_preciso(self) -> bool:
        if self._relogio() + RESERVA_DA_TRAVA_S < self._ate:
            return True
        self.soltar()
        return self.pegar()

    def soltar(self) -> None:
        self._pedir("trava_do_leitor.soltar", {"nome": NOME_DA_TRAVA, "dono": self.dono})
        self._ate = 0.0


def _resultado_dos_arquivos() -> dict[str, Any]:
    return {"parou_por": None, "pendentes_no_inicio": None, "compras_lidas": 0, "compras_com_falha": [], "falhas": 0,
            "completo": True, "pendentes": [], "pedidos": 0, "arquivos_baixados": 0, "bytes_baixados": 0, "textos_gravados": 0,
            "textos_recusados": 0, "para_a_leitura_de_imagem": 0, "falhas_depois_do_texto": 0, "textos_medidos": 0, "textos_ruins": 0,
            "textos_sem_medida": None, "por_situacao": {}, "listas_que_falharam": 0, "chaves_fora_do_formato": 0, "compras_gravadas": 0,
            "partes_conferidas": 0, "partes_refeitas": 0, "partes_por_refazer": None, "compras_recusadas": [], "foram_para_a_lista_das_recusadas": 0,
            "recusou_a_ultima": False}


def ler_arquivos(pedir: Pedir, cliente: Mapping[str, Any], prazo: Prazo, vistas: set[str], *, buscar: leitor.Buscar | None = None,
                 dormir: Callable[[float], None] = time.sleep, relogio: Callable[[], float] = time.monotonic,
                 trava: _Trava | None = None, com_carga: bool = True, sem_termo_antes_de: str | None = None) -> dict:
    """A etapa 1: lê as compras que o banco ainda não leu, uma a uma, até acabar a fila ou o prazo. `vistas` recebe cada compra tocada."""
    buscar = buscar or leitor.buscar_do_portal
    ritmo = leitor.Ritmo(dormir, relogio)
    espera = cliente.get(leitor.CHAVE_DA_ESPERA, leitor.ESPERA_PADRAO_DA_LISTA_DIAS)
    r = _resultado_dos_arquivos()
    try:   # antes da fila, porque ela pergunta quais compras têm termo seguro
        leitor.refazer_partes(pedir, prazo, r, continua=lambda: trava is None or trava.renovar_se_preciso())
    except Exception as erro:  # noqa: BLE001 - refazer é extra: a separação antiga continua valendo, e a noite segue
        r["erro_nas_partes"] = f"{type(erro).__name__}: {para_o_log(erro)[:160]}"
    seguidas = 0
    recusas = recusa_do_portal.Recusas()
    while r["parou_por"] is None:
        # as compras já vistas na noite voltam do banco (falha sem resposta volta sem espera) e ocupam lugar no lote: o pedido cresce com elas
        lote = pedir(leitor.OP_PENDENTES, {"limite": min(MAXIMO_DO_LOTE, LOTE_DE_COMPRAS + len(vistas)), "espera_dias": espera,
                                           **({} if com_carga else {"com_carga": False}),
                                           **({"sem_termo_lidas_antes_de": sem_termo_antes_de} if sem_termo_antes_de else {})})
        if r["pendentes_no_inicio"] is None:
            r["pendentes_no_inicio"] = lote["total_pendentes"]
        novas = [c for c in lote["compras"] if c["chave_compra"] not in vistas]
        if not novas:
            r["parou_por"] = "fila_vazia"
            break
        for compra in novas:
            chave = compra["chave_compra"]
            if not prazo.cabe(leitor.MARGEM_DA_COMPRA_S):
                r["parou_por"] = "tempo"
                r["completo"] = False
                break
            if trava is not None and not trava.renovar_se_preciso():
                r["parou_por"] = "trava"
                r["completo"] = False
                break
            vistas.add(chave)
            try:
                leitor._ler_compra(chave, compra, pedir, buscar, ritmo, prazo, r)
                r["compras_lidas"] += 1
                seguidas = 0
                recusas.leu()
            except leitor.FonteRecusou as erro:
                r["compras_recusadas"].append({"chave_compra": chave, "recusas": erro.recusas, "motivo": para_o_log(erro.motivo)[:160]})
                r["foram_para_a_lista_das_recusadas"] += erro.na_lista
                if recusas.segue(erro.na_lista, erro.do_robo):   # o problema é desta compra
                    continue
                r["parou_por"] = "recusa"
                r["recusa"] = para_o_log(erro)[:300]
                break
            except Exception as erro:  # noqa: BLE001 - uma compra que falha não para a fila: anota e segue na próxima
                r["falhas"] += 1
                r["compras_com_falha"].append({"chave_compra": chave, "erro": f"{type(erro).__name__}: {para_o_log(erro)[:160]}"})
                seguidas += 1
                if seguidas >= FALHAS_SEGUIDAS_PARA_PARAR:
                    r["parou_por"] = "falhas_seguidas"
                    break
    r["recusou_a_ultima"] = recusas.recusou_o_anterior
    if r["parou_por"] != "recusa":
        try:
            leitor.medir_textos_antigos(pedir, prazo, r)
        except Exception as erro:  # noqa: BLE001 - a medida é extra: não derruba a noite
            r["erro_na_medida"] = f"{type(erro).__name__}: {para_o_log(erro)[:160]}"
    return r


def _carga(pedir: Pedir, cliente: Mapping[str, Any], agora: dt.datetime, tempo_dos_arquivos_s: float) -> dict[str, Any]:
    """O que falta da carga e o teto da etapa 1 nesta rodada. O banco que não responde deixa o teto de sempre: a etapa 1 mostra o erro."""
    local = agora.astimezone(FUSO)
    r: dict[str, Any] = {"faltam": None, "pausada": (local.month, local.day) in DIAS_SEM_CARGA, "teto_dos_arquivos_s": tempo_dos_arquivos_s}
    try:
        r["faltam"] = int(pedir(leitor.OP_PENDENTES, {
            "limite": 1, "espera_dias": cliente.get(leitor.CHAVE_DA_ESPERA, leitor.ESPERA_PADRAO_DA_LISTA_DIAS)}).get("da_carga") or 0)
    except Exception as erro:  # noqa: BLE001 - a contagem é só para o teto
        r["erro"] = f"{type(erro).__name__}: {para_o_log(erro)[:200]}"
    if r["faltam"] and not r["pausada"] and local.hour == 0 and local.date() <= CARGA_ATE:
        r["teto_dos_arquivos_s"] = max(tempo_dos_arquivos_s, TEMPO_DOS_ARQUIVOS_NA_CARGA_S)
    return r


def rodar(pedir: Pedir, cliente: Mapping[str, Any], *, buscar: leitor.Buscar | None = None, roda: leitura_de_imagem.Roda | None = None,
          dormir: Callable[[float], None] = time.sleep, relogio: Callable[[], float] = time.monotonic,
          tempo_s: float = TEMPO_TOTAL_S, tempo_dos_arquivos_s: float = TEMPO_DOS_ARQUIVOS_S,
          tempo_da_imagem_s: float = leitura_de_imagem.TEMPO_MAXIMO_S, teto_de_paginas: int = leitura_de_imagem.TETO_DE_PAGINAS_COM_OCR,
          com_imagem: bool = True, dono: str | None = None,
          atualizar_fontes: AtualizarFontes | None = None, tempo_das_fontes_s: float = TEMPO_DAS_FONTES_S,
          agora: dt.datetime | None = None, sem_termo_antes_de: str | None = None) -> dict:
    """Uma noite: fontes, arquivos e leitura de imagem, dentro de um tempo só. Cada etapa devolve o que fez, e a falha de uma não
    apaga as outras. `atualizar_fontes` recebe os segundos que a etapa 0 pode usar."""
    inicio = relogio()
    carga = _carga(pedir, cliente, agora or dt.datetime.now(FUSO), tempo_dos_arquivos_s)
    tempo_s += carga["teto_dos_arquivos_s"] - tempo_dos_arquivos_s
    tempo_dos_arquivos_s = carga["teto_dos_arquivos_s"]
    fim = inicio + tempo_s
    dono = dono or f"leitor-da-noite-{os.getpid()}-{time.time_ns()}"
    vistas: set[str] = set()
    r: dict[str, Any] = {"carga": carga, "fontes": None, "arquivos": None, "imagem": None, "recusa": False}

    def sobra() -> float:
        return fim - relogio()

    def prazo_ate(teto_s: float) -> Prazo:
        """O prazo de uma etapa: o teto dela, e nunca além do que sobra do total menos a reserva da leitura de imagem."""
        return Prazo(max(0.0, min(teto_s, sobra() - (RESERVA_DA_IMAGEM_S if com_imagem else 0.0))), relogio)

    if atualizar_fontes is None:
        r["fontes"] = {"situacao": "desligada"}
    else:
        try:
            r["fontes"] = atualizar_fontes(max(0.0, min(tempo_das_fontes_s, sobra() - (RESERVA_DA_IMAGEM_S if com_imagem else 0.0))))
        except Exception as erro:  # noqa: BLE001 - a etapa 0 caiu inteira: as do portal federal seguem
            texto = f"{type(erro).__name__}: {para_o_log(erro)[:200]}"
            r["fontes"] = {"situacao": "erro", "erro": texto, "aviso": [f"a atualização das fontes caiu: {texto}"]}

    trava = _Trava(pedir, dono, relogio)
    try:
        if not trava.pegar():
            r["arquivos"] = {"parou_por": "trava"}
        else:
            try:
                r["arquivos"] = ler_arquivos(pedir, cliente, prazo_ate(tempo_dos_arquivos_s), vistas, buscar=buscar, dormir=dormir,
                                             relogio=relogio, trava=trava, com_carga=not carga["pausada"], sem_termo_antes_de=sem_termo_antes_de)
            except Exception as erro:  # noqa: BLE001 - a etapa caiu inteira (o banco não respondeu): as outras seguem
                r["arquivos"] = {"parou_por": "erro", "erro": f"{type(erro).__name__}: {para_o_log(erro)[:200]}"}
            if (r["arquivos"] or {}).get("parou_por") == "recusa":
                r["recusa"] = True
    finally:
        try:
            trava.soltar()
        except Exception as erro:  # noqa: BLE001 - a trava vence sozinha, e soltar não pode esconder o resultado
            print(para_o_log(f"[leitor-da-noite] a trava nao foi solta ({type(erro).__name__}): vence sozinha"), file=sys.stderr, flush=True)
    if r["recusa"]:
        r["imagem"] = {"parou_por": "nao_rodou", "motivo": "recusa"}
    elif not com_imagem:
        r["imagem"] = {"parou_por": "nao_rodou", "motivo": "desligada"}
    else:
        tempo_da_etapa = min(tempo_da_imagem_s, sobra())
        if tempo_da_etapa <= leitura_de_imagem.MARGEM_DO_ARQUIVO_S:
            r["imagem"] = {"parou_por": "tempo", "motivo": "o tempo da noite acabou antes da leitura de imagem"}
        else:
            kwargs: dict[str, Any] = {} if roda is None else {"roda": roda}
            try:
                r["imagem"] = leitura_de_imagem.rodar(pedir, buscar=buscar, dormir=dormir, relogio=relogio, tempo_s=tempo_da_etapa,
                                                      teto_de_paginas=teto_de_paginas,
                                                      recusou_o_anterior=bool(r["arquivos"].get("recusou_a_ultima")), **kwargs)
            except Exception as erro:  # noqa: BLE001
                r["imagem"] = {"parou_por": "erro", "erro": f"{type(erro).__name__}: {para_o_log(erro)[:200]}"}
            r["recusa"] = r["recusa"] or r["imagem"].get("parou_por") == "recusa"
    r["segundos"] = round(relogio() - inicio, 1)
    r["compras_vistas"] = len(vistas)
    return r


def ligado(ambiente: Mapping[str, str] | None = None) -> bool:
    return (os.environ if ambiente is None else ambiente).get(CHAVE_LIGADO) == "1"


PROGRAMA = "carga-mapa-compras-leitura-imagem"   # o nome da tarefa do contêiner, na linha da rodada


def _linhas(r: Mapping[str, Any]) -> tuple[int, int]:
    """Lidos são os arquivos baixados e os documentos que passaram pela leitura de imagem, e gravados os textos das duas etapas."""
    arquivos, imagem = r.get("arquivos") or {}, r.get("imagem") or {}
    return (rodada.soma(arquivos, "arquivos_baixados") + rodada.soma(imagem, "documentos"),
            rodada.soma(arquivos, "textos_gravados") + rodada.soma(imagem, "lidos"))


class _NoiteComErro(RuntimeError):
    """A noite terminou com erro numa etapa ou com recusa. Só marca a linha da rodada como falha: o código de saída não muda."""


def _erros_da_noite(r: Mapping[str, Any], faltam: list[str]) -> str | None:
    partes = [f"{etapa}: {(r.get(etapa) or {}).get('erro')}" for etapa in ("fontes", "arquivos", "imagem") if (r.get(etapa) or {}).get("erro")]
    if (r.get("arquivos") or {}).get("erro_nas_partes"):
        partes.append(f"a regra nova da separação não chegou a todos os textos: {r['arquivos']['erro_nas_partes']}")
    if r["recusa"]:
        partes.append("o portal recusou o pedido")
    if faltam:
        partes.append(f"faltam programas da leitura de imagem: {', '.join(faltam)}")
    return " | ".join(partes) or None


def main(argv: list[str] | None = None, ambiente: Mapping[str, str] | None = None) -> int:
    ambiente = os.environ if ambiente is None else ambiente
    if not ligado(ambiente):
        print(para_o_log(json.dumps({"leitor_da_noite": "desligado", "motivo": f"{CHAVE_LIGADO} nao e 1: nada foi baixado nem lido"})), flush=True)
        return 0
    from contato import compras_leitor, config  # só aqui: a chave desligada não lê configuração nem abre a AWS
    cliente = compras_leitor.cliente_da_config(config.carregar("compras"))
    pedir = compras_leitor.pedir_ao_piloto(cliente["funcao_do_banco"])
    com_imagem = leitura_de_imagem.ligada(ambiente)
    faltam = [p for p in leitura_de_imagem.PROGRAMAS if shutil.which(p) is None] if com_imagem else []
    atualizar_fontes = None
    from contato import atualizacao_da_noite  # só com o leitor ligado: ela traz o boto3 e os leitores dos portais
    if atualizacao_da_noite.ligada(ambiente):
        def atualizar_fontes(segundos: float) -> dict:
            return atualizacao_da_noite.rodar_na_nuvem(pedir, ambiente, tempo_s=segundos)
    r: dict[str, Any] = {}

    def noite() -> dict[str, Any]:
        r.update(rodar(pedir, cliente, com_imagem=com_imagem and not faltam, atualizar_fontes=atualizar_fontes,
                       tempo_s=float(ambiente.get(CHAVE_TEMPO) or TEMPO_TOTAL_S),
                       tempo_dos_arquivos_s=float(ambiente.get(CHAVE_TEMPO_DOS_ARQUIVOS) or TEMPO_DOS_ARQUIVOS_S),
                       tempo_da_imagem_s=float(ambiente.get(leitura_de_imagem.CHAVE_TEMPO) or leitura_de_imagem.TEMPO_MAXIMO_S),
                       teto_de_paginas=int(ambiente.get(leitura_de_imagem.CHAVE_TETO) or leitura_de_imagem.TETO_DE_PAGINAS_COM_OCR),
                       sem_termo_antes_de=ambiente.get(CHAVE_SEM_TERMO) or None))
        erros = _erros_da_noite(r, faltam)
        if erros:
            raise rodada.com_contagens(_NoiteComErro(erros), r)
        return r

    try:
        rodada.rodar(PROGRAMA, noite, _linhas, registro_na_captacao)
    except _NoiteComErro:
        pass  # a linha da rodada já saiu como falha, e o código de saída abaixo continua dizendo o que avisar
    if faltam:
        r["imagem"] = {"parou_por": "sem_programa", "faltam": faltam}
    print(para_o_log(json.dumps({"leitor_da_noite": r}, ensure_ascii=False)), flush=True)
    if r["recusa"]:
        return 1
    if faltam:
        return 2
    avisa = ((r.get("fontes") or {}).get("aviso") or (r.get("arquivos") or {}).get("foram_para_a_lista_das_recusadas")
             or (r.get("imagem") or {}).get("foram_para_a_lista_dos_recusados"))
    return SAIDA_COM_AVISO if avisa else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
