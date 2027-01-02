"""A Lambda carga-mapa-compras-leitor: os leitores do portal federal de compras, FORA da rede privada (18/12/2026).

Entrada: um evento {"op": ..., ...}. O relógio da nuvem manda {"op": "pagamentos.ler"} todo dia, {"op": "plano.rotina", "modo":
"mensal"} nos dias 1 a 3 de cada mês e {"op": "plano.rotina", "modo": "anual"} de 2 a 4 de janeiro. O disparo simulado é o mesmo evento
mandado à mão (`aws lambda invoke`), e ele aceita "hoje" (AAAA-MM-DD) para simular outro dia. A rotina do plano (`plano.rotina`)
lê o portal federal e anota a secretaria que ele traz em cada linha, sem baixar nada do portal da prefeitura. A mesma leitura só do Município é
{"op": "plano.secretarias", "hoje": "AAAA-MM-DD"}. As compras vêm da cópia das 23:50 (contato/compras_da_copia.py), e os arquivos
delas são lidos pelo leitor único das 00:30 (contato/leitor_da_noite.py), e não por esta função.
O que acontece: esta função não tem rede privada, banco nem segredo. Pede ao banco do piloto a lista de órgãos do cliente (tabela
orgao_do_cliente) no começo de cada chamada. Lê o portal (contato/compras_leitor.py) e grava chamando a carga-mapa-compras-banco, a
única que abre o banco do piloto. O papel dela só pode chamar essa função.
Desde 23/12/2026 a rodada diária dos pagamentos que termina pela metade também levanta erro, depois de gravar os meses que leu: é o que
acende o alarme de erro desta função. A leitura do passado (com "desde") volta incompleta sem erro, porque quem chamou lê a resposta, a não ser que o arquivo de
um mês tenha vindo misturado do portal (o mês não é gravado) ou com linha recusada (o mês é gravado sem ela): aí ela também levanta erro.
Desde 26/12/2026 o relógio dos pagamentos chama às 5, 7, 9 e 11 horas, com "tenta_ate": 11, porque o portal da prefeitura cai de madrugada e voltava depois da
única rodada do dia. A rodada com tenta_ate que vem depois de uma completa no mesmo dia não pede nada ao portal (a pergunta vai ao registro de rodada da captação). A
que não leu tudo fecha a linha dela como falha, sem erro na função, e a próxima lê de novo. O alarme toca quando a das 11 horas falha, e na hora quando um mês
entra na lista dos recusados ou vem com linha errada. Sem tenta_ate, que é o disparo à mão, ela sempre lê, e a falha sempre levanta erro.
Desde 02/01/2027 o relógio dos pagamentos copia antes deles, de segunda a sexta, as intenções de registro de preços do país (contato/copia_das_intencoes.py). A que acabou no dia não pede mais nada ao
governo. A falha dela não segura os pagamentos: a chamada seguinte tenta de novo, e o alarme toca quando a das 11 horas também falha. {"op": "intencoes.copiar"} é o disparo à mão.
Desde 25/12/2026 a leitura do plano anual que falha num órgão levanta o erro no fim, depois de gravar o que leu, e o erro diz quais falharam.
Saída: {"ok": true, "op": ..., "resultado": {..., "completo": true|false, "pendentes": [...]}}. Quando falha, levanta o erro (a
invocação fica marcada como falha no CloudWatch), com o motivo sem segredo.
"""
from __future__ import annotations

import datetime as dt
import os
import sys
import time

from carga_mapa import rodada
from contato import compras_leitor, config, copia_das_intencoes
from contato.lambdas import EventoInvalido, falha, ok, operacao
from contato.nova_tentativa import registro_na_captacao
from contato.porta_do_cpf import para_o_log, resposta_sem_cpf

INSTANCIA = "compras"
NOME_DA_TRAVA = "leitor"
PAGAMENTOS_DO_DIA = "carga-mapa-compras-leitor pagamentos.ler"
# a cópia leva uns 12 minutos. Às 5 horas ela tem 5 minutos, e o resto é dos pagamentos. Às 7, com os pagamentos já lidos, ela tem o tempo da função menos a folga da última intenção, e acaba
TETO_DAS_INTENCOES_S, FOLGA_DAS_INTENCOES_S = 300.0, 240.0


def _programa(evento: object) -> str | None:
    """O nome da rodada leva a operação, porque três relógios chamam esta função, e na rotina do plano leva também o modo, porque dois deles a
    chamam. A leitura do passado (com desde) tem nome próprio, para não passar pela do dia. Operação que não existe não vira rodada."""
    op = evento.get("op") if isinstance(evento, dict) else None
    if op not in compras_leitor.OPERACOES:
        return None
    return f"carga-mapa-compras-leitor {op}" + (f" {evento.get('modo', 'mensal')}" if op == "plano.rotina" else " desde" if "desde" in evento else "")


def _agora() -> dt.datetime:
    return dt.datetime.now(compras_leitor.FUSO_DE_BRASILIA)


def _pagamentos_ja_lidos_hoje() -> str | None:
    """A hora da rodada que já leu todos os pagamentos hoje, pelo registro de rodada da captação. Sem a resposta dele a rodada lê: repetir dá no mesmo."""
    try:
        pedir = registro_na_captacao()
        if pedir is None:
            return None
        return pedir({"op": "consulta.ler", "sql": "SELECT min(inicio) FROM historico_de_execucao_dos_programas_com_custo_e_erro "
                                                   f"WHERE job = '{PAGAMENTOS_DO_DIA}' AND estado = 'ok' AND inicio >= '{_agora():%Y-%m-%d}'"})["linhas"][0][0]
    except Exception as erro:  # noqa: BLE001 - na dúvida ela lê
        print(para_o_log(f"[compras-leitor] nao deu para saber se os pagamentos de hoje ja foram lidos: {type(erro).__name__}"), file=sys.stderr, flush=True)
        return None


def _intencoes_do_dia(pedir, vale_s: float, so_ela: bool) -> str | None:
    """A cópia das intenções de registro de preços, na carona do relógio dos pagamentos. Volta o motivo quando ela não acabou, e os pagamentos são lidos do mesmo jeito."""
    try:
        r = copia_das_intencoes.do_dia(copia_das_intencoes.Portal(), pedir, _agora().date(), compras_leitor.Prazo(vale_s - FOLGA_DAS_INTENCOES_S if so_ela else min(TETO_DAS_INTENCOES_S, vale_s / 2)))
        motivo = f"faltam {len(r['pendentes'])}: {' | '.join(r['pendentes'][:3])}" if r and not r["completo"] else None
        dito = "nada a copiar" if r is None else motivo or f"{r['lidas']} lidas, {r['na_lista']} no prazo" + (f", sem leitura: {' | '.join(r['sem_leitura'][:3])}" if r["sem_leitura"] else "")
        print(para_o_log(f"[compras-leitor] intencoes de registro de precos: {dito}"), file=sys.stderr, flush=True)
        return motivo
    except Exception as erro:  # noqa: BLE001 - a falha vira o motivo, e a chamada seguinte do relógio tenta de novo
        motivo = para_o_log(f"{type(erro).__name__}: {erro}")[:300]
        print(para_o_log(f"[compras-leitor] intencoes de registro de precos nao copiadas: {motivo}"), file=sys.stderr, flush=True)
        return motivo


def _avisar_das_intencoes(faltou: str | None, tenta_ate: int | None) -> None:
    """Na última chamada do dia a cópia que não acabou levanta erro, depois de os pagamentos gravados, e o alarme toca."""
    if faltou and tenta_ate is not None and _agora().hour >= tenta_ate:
        raise RuntimeError(f"os pagamentos foram lidos, e a copia das intencoes de registro de precos nao acabou: {faltou}")


def _linhas(resposta: dict) -> tuple[int | None, int | None]:
    """As linhas de cada operação que tem relógio: os pagamentos e a rotina do plano. As operações chamadas à mão ficam sem contagem."""
    r = resposta.get("resultado", resposta)
    if "meses" in r:
        return r["linhas_lidas"], sum(rodada.soma(m, "novos", "mudados", "zerados") for m in r["meses"])
    if "planos" in r:
        return (sum(rodada.soma(p, "itens_lidos") for p in r["planos"]),
                sum(rodada.soma(p, "novos", "alterados", "retirados", "completados") for p in r["planos"]))
    return None, None


def _reler_as_telas(pedir) -> None:
    """A carga tira da memória do banco as tabelas das telas, e a primeira página da manhã esperava o disco. A leitura já está gravada: a falha aqui só vira linha no registro."""
    try:
        relidas = pedir("telas.reler", {})
        print(para_o_log(f"[compras-leitor] telas relidas: {relidas['relidas']} partes, {relidas['mb']} MB"), file=sys.stderr, flush=True)
    except Exception as erro:  # noqa: BLE001
        print(para_o_log(f"[compras-leitor] telas nao relidas: {type(erro).__name__}"), file=sys.stderr, flush=True)


@rodada.registrada(_programa, _linhas, registro_na_captacao)
def handler(evento: object, contexto: object = None) -> dict:
    op = evento.get("op") if isinstance(evento, dict) else None
    try:
        os.environ.setdefault("CONTATO_INSTANCIA", INSTANCIA)
        op, argumentos = operacao(evento, compras_leitor.OPERACOES)
        tenta_ate = argumentos.get("tenta_ate") if op == "pagamentos.ler" else None
        cliente = compras_leitor.cliente_da_config(config.carregar(INSTANCIA))
        restante = getattr(contexto, "get_remaining_time_in_millis", None)
        vale_s = restante() / 1000 if callable(restante) else compras_leitor.TEMPO_PADRAO_S
        prazo = compras_leitor.Prazo(vale_s)
        pedir = compras_leitor.pedir_ao_piloto(cliente["funcao_do_banco"])
        quando = _pagamentos_ja_lidos_hoje() if tenta_ate is not None else None
        faltou = _intencoes_do_dia(pedir, vale_s, bool(quando)) if tenta_ate is not None else None
        if quando:
            _avisar_das_intencoes(faltou, tenta_ate)
            return ok(op, {"meses": [], "linhas_lidas": 0, "ja_lidos_hoje_em": quando, "completo": True, "pendentes": []})
        dono = str(getattr(contexto, "aws_request_id", None) or f"local-{os.getpid()}-{time.time_ns()}")
        # Uma rodada por vez (18/12/2026): o aws cli repetiu uma chamada longa e a leitura rodou três vezes juntas.
        trava = pedir("trava_do_leitor.pegar", {"nome": NOME_DA_TRAVA, "dono": dono,
                                                 "segundos": max(30, min(1200, int(vale_s) + 15))})
        if not trava["pegou"]:
            raise RuntimeError(f"ja ha uma rodada do leitor em andamento ({trava['dono']}): esta foi recusada e nada foi lido")
        try:
            cliente = compras_leitor.com_orgaos_do_banco(cliente, pedir)  # a lista de órgãos mora no banco do piloto
            try:
                resultado = compras_leitor.rodar(op, argumentos, cliente, pedir, prazo=prazo)
            except ValueError as erro:
                raise EventoInvalido(str(erro)) from None
            _reler_as_telas(pedir)
        finally:
            try:
                pedir("trava_do_leitor.soltar", {"nome": NOME_DA_TRAVA, "dono": dono})
            except Exception as erro:  # noqa: BLE001 - a trava vence sozinha, e soltar não pode esconder o resultado
                print(para_o_log(f"[compras-leitor] a trava nao foi solta ({type(erro).__name__}): vence sozinha"), file=sys.stderr, flush=True)
        if not resultado["completo"]:
            print(para_o_log(f"[compras-leitor] {op} ficou pela metade, faltam {len(resultado['pendentes'])}: a proxima chamada continua"), file=sys.stderr, flush=True)
            if op == "pagamentos.ler":
                motivo = " | ".join(resultado["pendentes"])
                print(para_o_log(f"[compras-leitor] pagamentos.ler, o que faltou: {motivo}"), file=sys.stderr, flush=True)
                if "desde" not in argumentos or resultado.get("com_alarme"):
                    mensagem = f"a leitura dos pagamentos ficou pela metade ou recusou linha: {motivo}"
                    if tenta_ate is not None and _agora().hour < tenta_ate and not resultado.get("com_alarme"):
                        raise rodada.com_contagens(rodada.TentaMaisTarde(mensagem, ok(op, resposta_sem_cpf(resultado))), resultado)
                    raise rodada.com_contagens(RuntimeError(mensagem), resultado)
            if resultado.get("falharam"):
                raise rodada.com_contagens(RuntimeError(f"a leitura do plano anual falhou em {len(resultado['falharam'])}: {' | '.join(resultado['falharam'])}. "
                                                        f"Ficaram pendentes {len(resultado['pendentes'])}, com os que falharam"), resultado)
        _avisar_das_intencoes(faltou, tenta_ate)
        return ok(op, resposta_sem_cpf(resultado))
    except rodada.TentaMaisTarde:
        raise
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem segredo
        resposta = falha(op, erro)
        print(para_o_log(f"[compras-leitor] {resposta['op']}: {resposta['erro']}"), file=sys.stderr, flush=True)
        raise rodada.com_contagens(RuntimeError(resposta["erro"]), getattr(erro, "resultado_da_rodada", None)) from None
