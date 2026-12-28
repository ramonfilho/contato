"""O que o sistema faz sozinho na compra, sem ninguém apertar nada (Ramon, 27/12/2026: "O SERVIDOR N TEM QUE FICAR LENDO NEM ESCOLHENDO NADA.").

Para que serve: quem confirma o pedido não escolhe modelo nem manda escrever. A compra anda até o ponto em que só uma pessoa decide.
Entrada: a fonte da tela (contato/tela_do_piloto.py), quem está com a página aberta e o número da compra.
Processamento, só com o pedido confirmado:
1- Na etapa do modelo, escolhe a compra que serve de modelo. Vale a que a página do modelo já traria marcada: a mesma coisa em Contagem e, sem ela, a mesma coisa em outro órgão, com o documento conferido. Sem nenhuma das
   duas, os documentos saem sem modelo. A pessoa troca quando quiser, na página do modelo. O prazo que acaba com documento por conferir não é resposta: o sistema tenta de novo, e o estudo só
   começa sem modelo quando nenhuma compra serve mesmo (27/12/2026).
2- Na etapa que ainda não tem o documento, manda escrever. O banco só deixa começar assim a primeira versão do documento da etapa de agora (documentos_do_processo.comecar, sozinho=True), porque quem fecha uma etapa pode não ser quem
   escreve a seguinte.
Saída: "pedido" (falta confirmar), "escolhendo" (o modelo ainda não foi escolhido, e quem chamou chama outra vez, sem limite de vezes), "falhou" (nem deu para tentar), "escrevendo" ou "nada".
Quem chama: o Confirmar e seguir, a aprovação que abre uma etapa (tela_da_compra.responder), a página da compra, que faz o que os dois não terminaram, e a função do redator, com a página
fechada. Duas abas não escolhem ao mesmo tempo (complemento_do_pedido.pegar_a_vez). Uma falha aqui nunca derruba a página de quem chamou."""
from __future__ import annotations

import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

from contato import etapas_da_compra as etapas
from contato import db, nuvem
from contato.porta_do_cpf import para_o_log

PRAZO_DO_CLIQUE_S = 1.4        # quanto o Confirmar e seguir espera a escolha do modelo. Com o 1 segundo que o compra.js dá à conferência do plano, a página abre em até 3. A busca já correu uma vez enquanto a pessoa conferia o pedido
NAO_ABRE_EM = timedelta(minutes=30)          # o documento que não abriu em meia hora de tentativas não serve de modelo
PRAZO_DA_PAGINA_S = 24.0       # na página da compra ninguém espera por esta chamada, e nela cabe a busca em outros órgãos. O site corta aos 30


def o_que_fazer(compra: dict[str, Any]) -> str | None:
    """modelo, escrever ou nada, sem ir ao banco: é o que a página da compra usa para mostrar que o sistema está andando."""
    from contato import tela_do_documento
    s = etapas.situar(compra)
    if etapas.falta_confirmar(compra):
        return None
    da_vez = "estudo-tecnico" if s["etapa"] == "modelo" else s["etapa"]
    if da_vez not in etapas.DOCUMENTOS or not all(tela_do_documento.redator_ligado(t) for t in etapas.DOCUMENTOS[da_vez]):
        return None
    return "modelo" if s["etapa"] == "modelo" else "escrever" if s["momento"] == "escrever" else None


def seguir(fonte: Any, usuario_id: int, numero: int, *, prazo_s: float = PRAZO_DO_CLIQUE_S, com_calma: bool = False) -> str:
    """Anda com a compra até onde só uma pessoa decide. `com_calma` é a chamada da página da compra: ela procura também em outros órgãos."""
    ate = time.monotonic() + prazo_s
    try:
        compra = fonte.compra(usuario_id, numero)
        if compra is None or etapas.falta_confirmar(compra):
            return "nada" if compra is None else "pedido"
        fazer = o_que_fazer(compra)
        if fazer == "modelo":
            if not _escolher(fonte, usuario_id, numero, ate, com_calma):
                return "escolhendo"
            compra = fonte.compra(usuario_id, numero)
            fazer = o_que_fazer(compra)
        return _escrever(fonte, usuario_id, numero, etapas.situar(compra)["etapa"]) if fazer == "escrever" else "nada"
    except Exception as falha:  # noqa: BLE001 - o clique da pessoa já foi gravado, e a página da compra chama de novo
        print(para_o_log(f"[tela-do-piloto] segue sozinho, compra {numero}: {type(falha).__name__}: {para_o_log(falha)[:200]}"), file=sys.stderr, flush=True)
        return "falhou"


def com_o_modelo_novo(fonte: Any, usuario_id: int, numero: int, tipo: str) -> str:
    """A pessoa trocou o modelo com o documento já começado: ele é escrito de novo com a compra escolhida, e a versão de antes fica guardada. Com parte corrigida à mão, o texto da pessoa fica, e a página diz isso.
    Devolve o nome do aviso da página da compra."""
    from contato import tela_do_documento
    compra = fonte.compra(usuario_id, numero)
    documento, s = compra["documentos"].get(tipo), etapas.situar(compra)
    if not documento or s["etapa"] != etapas.ETAPA_DO_DOCUMENTO.get(tipo) or s["momento"] not in ("escrevendo", "conferir", "corrigir"):
        return "modelo"
    if documento["corrigidas"]:
        return "mantido"
    r = fonte.comecar_documento(usuario_id, numero, tipo, True)
    if r.get("chamar"):
        tela_do_documento.chamar_o_redator(fonte, usuario_id, numero, r)
    return "refez" if r.get("chamar") else "modelo"


def _escrever(fonte: Any, usuario_id: int, numero: int, etapa: str) -> str:
    from contato import tela_do_documento
    comecou = False
    for tipo in etapas.DOCUMENTOS[etapa]:          # o edital e a minuta nascem juntos, e cada um é escrito por uma chamada
        r = fonte.comecar_documento(usuario_id, numero, tipo, sozinho=True)
        if r.get("chamar"):
            tela_do_documento.chamar_o_redator(fonte, usuario_id, numero, r)
        comecou = comecou or "recusado" not in r
    return "escrevendo" if comecou else "nada"


def _escolher(fonte: Any, usuario_id: int, numero: int, ate: float, com_calma: bool) -> bool:
    """Grava o modelo da compra. Falso quando outra aba está escolhendo, quando a busca ou a conferência dos documentos não coube no prazo, ou quando falta procurar em outros órgãos e quem
    chamou não pode esperar."""
    with fonte.na_vez(usuario_id, numero, "modelo", int(max(5.0, ate - time.monotonic())) + 10) as vez:
        return bool(vez["minha"]) and _escolher_agora(fonte, usuario_id, numero, ate, com_calma, vez["desde"])


def _escolher_agora(fonte: Any, usuario_id: int, numero: int, ate: float, com_calma: bool, desde: str) -> bool:
    from contato import tela_compras_parecidas as parecidas
    p = fonte.pedido_para_escolher(usuario_id, numero, None, None)
    if not p["achou"] or p["estado"]["situacao"] != "perguntar":
        return p["achou"]                          # alguém escolheu enquanto isso, e a escolha da pessoa vale
    texto = parecidas._para_fora(" ".join(p["texto"].split())[:parecidas.TAMANHO_DO_TEXTO], p["texto"])
    lista = _em_contagem(fonte, usuario_id, p, texto, ate) if len(texto) >= 3 else {"compras": [], "sugerida": None, "modelo_disse": "nenhuma"}
    if lista is None or lista["modelo_disse"] == "falhou":
        if not com_calma:
            return False
        lista = lista or {"compras": [], "sugerida": None}
    igual = next((c for c in lista["compras"] if c["chave_compra"] == lista["sugerida"]), None)
    if igual:
        dados = {"origem": "contagem", "chave_compra": igual["chave_compra"], "linhas": igual["linhas_da_mesma_compra"]}
    else:
        funcao = os.environ.get(parecidas.VARIAVEL_FUNCAO_DE_FORA, "")
        if funcao and not com_calma:
            return False
        fora = _em_outro_orgao(funcao, texto, p["tipo"], ate, desde) if funcao else None
        if fora is AINDA:
            return False
        dados = {"origem": "outro_orgao", "chave_compra": fora["chave_compra"], "linhas": fora["linhas_da_mesma_compra"], "objeto": fora["objeto"], "orgao": fora["orgao"]} if fora else {"origem": "sem_modelo"}
    # sem `sugerida`: a pessoa não viu lista nenhuma, e esta escolha não conta como sugestão que ela aceitou. `mostradas` leva a lista inteira, porque é ela que o Trocar o modelo abre
    mostradas = [c["chave_compra"] for c in lista["compras"]] if igual else [dados["chave_compra"]] if "chave_compra" in dados else []
    gravada = fonte.gravar_escolha(usuario_id, numero, {"tipo": p["tipo"], "mostradas": mostradas, "texto_buscado": texto or "sem texto", "so_o_documento": False, **dados})
    return "recusado" not in gravada


def _em_contagem(fonte: Any, usuario_id: int, p: dict[str, Any], texto: str, ate: float) -> dict[str, Any] | None:
    """A lista da página do modelo, ou nada quando ela passa do prazo. A busca que atrasa não grava nada depois."""
    fila = ThreadPoolExecutor(1)
    try:
        return fila.submit(fonte.tres_compras, usuario_id, p["tipo"], texto, p["processo"]["secretaria"]).result(timeout=max(0.1, ate - time.monotonic()))
    except (TimeoutError, nuvem.NuvemErro, OSError, RuntimeError, ValueError) as falha:
        print(para_o_log(f"[tela-do-piloto] segue sozinho, a busca do modelo: {type(falha).__name__}: {para_o_log(falha)[:160]}"), file=sys.stderr, flush=True)
        return None
    finally:
        fila.shutdown(wait=False)


AINDA: dict[str, Any] = {"ainda": True}          # não se sabe se alguma serve: a busca não respondeu, ou falta abrir documento


def _em_outro_orgao(funcao: str, texto: str, tipo: str, ate: float, desde: str) -> dict[str, Any] | None:
    """A compra de outro órgão que a página marcaria sozinha: a que é a mesma coisa e tem o documento, conferido. Nenhuma, só quando todas foram abertas e nenhuma serve, ou quando a que falta não
    abriu em meia hora. AINDA, em todo o resto: o que a função já abriu fica guardado nela, e a tentativa seguinte continua dali."""
    from contato import tela_compras_parecidas as parecidas
    achadas = parecidas.buscar_de_fora(texto, funcao, tipo, None)
    if achadas["situacao"] == "falhou" or achadas.get("sem_o_modelo"):
        return AINDA
    if achadas["so_proximas"] or not achadas["compras"]:
        return None
    cartoes = {c["chave_compra"]: c for c in [*achadas["compras"], *achadas["reserva"]]}
    a_conferir = parecidas._para_conferir([c for c in achadas["compras"] if c["tem_o_documento"] is not False])
    parecidas.adiantar_os_textos(funcao, a_conferir, tipo, parecidas._para_conferir(achadas["reserva"]), None)
    while a_conferir:
        tem, escolha = parecidas.conferidas(funcao, a_conferir, tipo, None, na_tela=a_conferir)
        if escolha and escolha.get("decidida"):
            nao_abriu = not escolha.get("chave") and any(t is None for t in tem.values())
            return AINDA if nao_abriu and datetime.fromisoformat(db.agora_iso()) - datetime.fromisoformat(desde) < NAO_ABRE_EM else cartoes.get(escolha.get("chave") or "")
        if time.monotonic() >= ate:
            return AINDA
        time.sleep(1.0)
    return None
