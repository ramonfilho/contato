"""Os leitores do portal federal de compras (PNCP) que rodam FORA da rede privada, sem banco e sem segredo (18/12/2026).

Entrada: o evento de uma das cinco operações da função carga-mapa-compras-leitor (contato/lambdas/compras_leitor.py), a
configuração da instância (instancias/compras.toml: [piloto], com o nome da função do banco do piloto e o CNPJ do Município) e o dia
de hoje. A mesma entrada vale para o relógio da nuvem e para o disparo simulado: o relógio só manda um evento, e quem
quiser provar a rotina manda o mesmo evento à mão.
O que acontece: a função do banco do piloto vive na rede privada e não alcança a internet, e a internet não alcança o
banco. Esta peça lê o portal com o leitor de contato/plano_anual.py e grava pela função do banco do piloto (operação
plano_anual.gravar), igual à cópia noturna (contato/compras_contratos.py).
1- plano.ler: lê o plano anual de cada CNPJ (quem nunca foi lido, ou foi há mais tempo, vai primeiro, e o que não coube no tempo
   fica em `pendentes`: a chamada seguinte começa por ele) para um ano (ou o ano corrente e o seguinte) e grava cada plano inteiro. Plano
   é gravado de uma vez, porque o item que o portal deixou de trazer só se sabe olhando o plano todo.
2- plano.rotina: o que o relógio chama. Lê o ano corrente (a conferência mensal) e o seguinte (o plano novo, que aparece
   sozinho na primeira rodada depois de publicado) e, depois, anota a secretaria de cada linha (a operação 3). O campo modo (anual ou
   mensal) só diz qual relógio chamou.
3- plano.secretarias (item 8 do cartão do sistema 1): lê o plano do Município no portal federal e pede à função do banco (operação
   secretaria_do_plano.do_portal) que anote a secretaria que o portal traz em cada linha. A linha que o portal manda sem a secretaria
   mantém a que o banco já tinha, e a que nunca teve fica sem secretaria, com o motivo escrito.
   Até 31/12/2026 esta operação baixava o PDF do plano no portal da prefeitura, das pastas /imgeditor/ e /arquivos/. O robots.txt daquele
   portal proíbe as duas a programas, e o PDF saiu daqui. Ele trazia dois dados que o portal federal não traz: a secretaria de 427 das 580
   linhas de 2026 e das 510 de 2027, e o número da demanda (DFD) de todas. Quem receber o arquivo da prefeitura grava a secretaria pela
   operação secretaria_do_plano.gravar da função do banco, que continua igual.
   O órgão cujo plano o portal recusa segue a regra comum (25/12/2026, carga_mapa/recusa_do_portal.py): no dia seguinte ele é o último, e
   na segunda recusa vai para a lista visível (recusas_do_portal.lista) e os outros são lidos.
4- pagamentos.ler: os pagamentos da prefeitura a cada credor, lidos por contato/pagamentos_do_municipio.py. O relógio chama às 5, 7, 9 e 11 horas, com
   tenta_ate = 11, e só a primeira rodada que lê tudo vai ao portal até o fim: as seguintes do dia não pedem nada (contato/lambdas/compras_leitor.py).
5- intencoes.copiar: quem está abrindo registro de preços no país, dos dados abertos do governo (contato/copia_das_intencoes.py). O relógio dos pagamentos a faz antes deles, uma vez por dia útil,
   e esta operação é o disparo à mão, que serve também para a primeira carga.
As compras não são lidas aqui: quem as traz é a cópia das 23:50 (contato/compras_da_copia.py), da lista que a captação lê do Brasil
inteiro. Os arquivos delas são do leitor único das 00:30 (contato/leitor_da_noite.py).
Saída: um dicionário com `completo` (false quando ficou pela metade), `pendentes`, as contagens e o resumo. Falha do portal
ou leitura que não bate com o total do portal sobe como exceção, para a invocação ficar marcada como falha.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from carga_mapa import pncp
from contato.nova_tentativa import com_nova_tentativa
from contato import (
    config,
    copia_das_intencoes,
    documentos_da_compra_leitor,
    nuvem,
    pagamentos_do_municipio,
    plano_anual,
    recusas_no_banco,
)
from contato.porta_do_cpf import para_o_log

OP_PLANO = "plano_anual.gravar"
OP_CONFERIDOS = "plano_anual.conferidos"
OP_SECRETARIAS = "secretaria_do_plano.do_portal"
OP_ORGAOS = "orgaos_do_cliente.listar"
LIMITE_DO_PEDIDO_BYTES = 5 * 1024 * 1024  # o limite de uma Lambda é 6 MB
A_LISTA_ANDA_POR_DIA = 10  # quantos órgãos o começo da lista do plano anda de um dia da rotina para o outro
MARGEM_DO_PLANO_S = 120.0  # as três janelas do plano de um órgão, de 3 s entre pedidos, cabem com folga
TEMPO_PADRAO_S = 840.0
FUSO_DE_BRASILIA = dt.timezone(dt.timedelta(hours=-3))
PREFEITURA_PADRAO = "contagem"
PEDIDOS_DEMAIS = 429
CODIGOS_DE_RECUSA = (401, 403, PEDIDOS_DEMAIS, 451)

Pedir = Callable[[str, dict], Any]


class LeitorFalhou(RuntimeError):
    """A leitura não pôde seguir (configuração, função do banco recusou ou pedido grande demais)."""


class Prazo:
    """O tempo que a função ainda tem. `cabe(margem)` diz se dá para começar mais uma leitura."""

    def __init__(self, segundos: float, relogio: Callable[[], float] = time.monotonic) -> None:
        self._relogio = relogio
        self._fim = relogio() + segundos

    def cabe(self, margem_s: float) -> bool:
        return self._relogio() + margem_s < self._fim


def hoje_em_brasilia() -> dt.date:
    return dt.datetime.now(FUSO_DE_BRASILIA).date()


def cliente_da_config(cfg: config.Config) -> dict:
    """O nome da função do banco do piloto, o CNPJ do Município e a espera da lista de documentos, todos lidos da configuração."""
    piloto = cfg.dados.get("piloto") or {}
    if not piloto.get("funcao_do_banco"):
        raise LeitorFalhou(f"a configuracao da instancia {cfg.instancia} precisa de [piloto].funcao_do_banco")
    espera = (cfg.dados.get("leitor") or {}).get(documentos_da_compra_leitor.CHAVE_DA_ESPERA, documentos_da_compra_leitor.ESPERA_PADRAO_DA_LISTA_DIAS)
    if isinstance(espera, bool) or not isinstance(espera, int) or not 0 <= espera <= 365:
        raise LeitorFalhou(f"[leitor].{documentos_da_compra_leitor.CHAVE_DA_ESPERA} tem de ser um inteiro de 0 a 365 dias")
    if not piloto.get("cnpj_do_pdf"):
        raise LeitorFalhou("[piloto].cnpj_do_pdf e obrigatorio (o CNPJ do Municipio, dono do plano que as telas usam)")
    # Os CNPJs do cliente moram no banco do piloto (tabela orgao_do_cliente, migracao 0010) e entram em com_orgaos_do_banco.
    return {"cnpjs": [], "cnpj_do_pdf": piloto["cnpj_do_pdf"], "funcao_do_banco": piloto["funcao_do_banco"],
            documentos_da_compra_leitor.CHAVE_DA_ESPERA: espera, "prefeitura": piloto.get("prefeitura", PREFEITURA_PADRAO)}


def com_orgaos_do_banco(cliente: Mapping[str, Any], pedir: Pedir) -> dict:
    """O cliente da configuração com a lista de órgãos que o banco do piloto tem hoje (os de situação 'incluido'). Quem entrou na
    rodada da noite já vale na rodada seguinte, porque a lista é lida no começo de cada chamada. Lista vazia, ou sem o
    Município, para a leitura com erro claro: ler com a lista errada gravaria só uma parte do município."""
    cnpjs = list(pedir(OP_ORGAOS, {})["cnpjs"])
    if not cnpjs:
        raise LeitorFalhou("o banco do piloto nao tem nenhum orgao incluido em orgao_do_cliente")
    if cliente.get("cnpj_do_pdf") not in cnpjs:
        raise LeitorFalhou("[piloto].cnpj_do_pdf tem de ser um dos orgaos incluidos em orgao_do_cliente")
    return {**cliente, "cnpjs": cnpjs}


def pedir_ao_piloto(funcao: str, api: Any = None) -> Pedir:
    def pedir(op: str, argumentos: dict) -> Any:
        resposta = nuvem.invocar(funcao, {"op": op, **argumentos}, api=api)
        if not isinstance(resposta, Mapping) or not resposta.get("ok"):
            erro = resposta.get("erro") if isinstance(resposta, Mapping) else resposta
            raise LeitorFalhou(f"a funcao do banco do piloto recusou {op}: {para_o_log(erro)[:300]}")
        return resposta["resultado"]
    return com_nova_tentativa(pedir)


def _tamanho(argumentos: dict) -> int:
    return len(json.dumps(argumentos, ensure_ascii=False).encode("utf-8"))


# ---------- o plano anual ----------

def _plano_como_json(plano: plano_anual.PlanoLido) -> dict:
    return {"id_pca": plano.id_pca, "cnpj_orgao": plano.cnpj_orgao, "ano": plano.ano, "cabecalho": plano.cabecalho, "itens": plano.itens}


def _recusa_do_portal(erro: Exception) -> tuple[bool, bool]:
    """O portal recusou este órgão, e a recusa fala do robô? A falta de resposta conta como o erro 5xx. A resposta que não é JSON é a página de verificação."""
    if isinstance(erro, json.JSONDecodeError):
        return True, True
    achou = re.search(r"HTTP (\d{3})$", str(erro))
    codigo = int(achou.group(1)) if achou else 500
    return isinstance(erro, pncp.FonteFora) and (codigo in CODIGOS_DE_RECUSA or codigo >= 500), codigo == PEDIDOS_DEMAIS


def ler_plano(pedir: Pedir, cliente_pncp: pncp.Cliente, cliente: Mapping[str, Any], hoje: dt.date, prazo: Prazo, *,
              anos: Sequence[int], cnpj: str | None = None, pular_conferidos_no_mes: bool = False) -> dict:
    """`pular_conferidos_no_mes` é a rodada dos dias 2 e 3 (e 2 a 4 de janeiro) da rotina: o órgão que já tem plano conferido no mês
    de `hoje` não vai ao portal de novo (a rodada do dia 1 leu tudo o que coube), e o que ficou pendente é lido agora. O Município
    (cnpj_do_pdf) nunca é pulado, porque a secretaria é anotada na mesma rodada. Órgão sem plano publicado não deixa registro e é lido de novo.

    O órgão cuja leitura falha entra em `falharam`, com o motivo (25/12/2026). Quem nunca foi lido vai primeiro, então o que falhava sempre era o
    primeiro de toda rodada e deixava todos sem leitura. A recusa do portal, com ou sem resposta, para a rodada na primeira vez. No dia seguinte os dois
    anos desse órgão são os últimos, e na segunda recusa ele vai para a lista dos recusados e a leitura segue (carga_mapa/recusa_do_portal.py). O erro
    que é só do órgão (404, total que não fecha, plano que o banco não aceita) não para. Dois planos seguidos que o banco não aceita param."""
    r: dict[str, Any] = {"anos": list(anos), "completo": True, "pendentes": [], "falharam": [], "planos": [], "ja_conferidos_no_mes": 0}
    orgaos = [cnpj] if cnpj else list(cliente["cnpjs"])
    # Quem nunca foi lido ou foi lido há mais tempo vai primeiro: se o tempo acabar, a chamada seguinte (o relógio seguinte ou o
    # mesmo evento mandado à mão) começa por quem ficou para trás, sem guardar estado novo.
    conferidos = {ano: pedir(OP_CONFERIDOS, {"ano": ano})["conferidos"] for ano in anos}
    recusas = recusas_no_banco.NoBanco(pedir, recusas_no_banco.PLANO)
    recusados = {item.split("/")[0] for item in recusas.marcas}
    # O órgão sem plano publicado não deixa registro e vem sempre na frente. Com o portal lento (8 s por resposta), as seis rodadas de janeiro liam os
    # mesmos 16 dos 28 órgãos e nunca chegavam aos outros 12. Por isso o começo da lista anda a cada dia da rotina, que começa no dia 1 (26/12/2026).
    lugar = {o: (n - (hoje.day - 1) * A_LISTA_ANDA_POR_DIA) % len(orgaos) for n, o in enumerate(orgaos)}
    fila = sorted(((o, a) for o in orgaos for a in anos),
                  key=lambda oa: (oa[0] in recusados, conferidos[oa[1]].get(oa[0], ""), lugar[oa[0]], oa[1]))
    do_pdf = cliente.get("cnpj_do_pdf")
    parou = banco_falhou = False
    for orgao, ano in recusas.por_ultimo(fila, lambda oa: f"{oa[0]}/{oa[1]}"):
        item = f"{orgao}/{ano}"
        if pular_conferidos_no_mes and orgao != do_pdf and conferidos[ano].get(orgao, "").startswith(hoje.strftime("%Y-%m")):
            r["ja_conferidos_no_mes"] += 1
            continue
        if parou or recusas.descansa(item) or not prazo.cabe(MARGEM_DO_PLANO_S):
            r["completo"] = False
            r["pendentes"].append(item)
            continue
        try:
            lidos = plano_anual.ler_plano(cliente_pncp, orgao, ano, hoje)
            recusas.entregou(item)
            if not lidos:
                r["planos"].append({"cnpj": orgao, "ano": ano, "id_pca": None, "situacao": "nenhum plano publicado"})
            for plano in lidos:
                pedido = {"plano": _plano_como_json(plano)}
                if _tamanho(pedido) > LIMITE_DO_PEDIDO_BYTES:
                    raise LeitorFalhou(f"o plano {plano.id_pca} nao cabe num pedido so a funcao do banco do piloto")
                g = pedir(OP_PLANO, pedido)
                r["planos"].append({"cnpj": orgao, "ano": ano, "itens_lidos": len(plano.itens), **g, "situacao": "sem mudança" if g["sem_mudanca"] else "mudou"})
            banco_falhou = False
        except (pncp.FonteFora, json.JSONDecodeError, plano_anual.LeituraIncompleta, LeitorFalhou) as erro:
            if banco_falhou and isinstance(erro, LeitorFalhou):
                raise
            banco_falhou = isinstance(erro, LeitorFalhou)
            r["completo"] = False
            r["pendentes"].append(item)
            r["falharam"].append(f"{item}: {para_o_log(erro)[:200]}")
            recusou, do_robo = _recusa_do_portal(erro)
            if recusou:
                parou = not recusas.recusou(item, str(erro), do_robo)
            else:
                recusas.entregou(item)
    gravados = [p for p in r["planos"] if p["id_pca"]]
    if not gravados:
        r["resumo"] = "nenhum plano publicado"
    elif all(p["sem_mudanca"] for p in gravados):
        r["resumo"] = "sem mudança"
    else:
        r["resumo"] = "; ".join(f"{p['id_pca']}: {p['novos']} novos, {p['alterados']} alterados, {p['retirados']} retirados, {p.get('completados', 0)} completados"
                                for p in gravados if not p["sem_mudanca"])
    return r


# ---------- a secretaria de cada linha do plano, como o portal federal a traz ----------

def anotar_secretarias(pedir: Pedir, cliente: Mapping[str, Any], planos: Sequence[Mapping[str, Any]]) -> dict:
    """Para cada plano do Município gravado nesta rodada, pede ao banco que anote a secretaria que o portal traz em cada linha. Nada aqui vai à rede, e nada
    que o banco já sabia se apaga (contato/secretaria_do_plano.py). O plano que o banco não aceita entra em `falharam`, e o do outro ano é anotado."""
    r: dict[str, Any] = {"completo": True, "pendentes": [], "falharam": [], "planos": []}
    do_municipio = cliente.get("cnpj_do_pdf")
    for plano in sorted((p for p in planos if p.get("id_pca")), key=lambda p: (p["ano"], p["id_pca"])):
        if do_municipio and plano.get("cnpj", do_municipio) != do_municipio:
            continue
        try:
            r["planos"].append({"ano": plano["ano"], **pedir(OP_SECRETARIAS, {"prefeitura": cliente.get("prefeitura", PREFEITURA_PADRAO), "id_pca": plano["id_pca"]})})
        except (LeitorFalhou, OSError) as erro:
            r["completo"] = False
            r["pendentes"].append(str(plano["id_pca"]))
            r["falharam"].append(f"a secretaria do plano {plano['ano']}: {para_o_log(erro)[:200]}")
    return r


def _plano_e_secretarias(pedir: Pedir, cliente: Mapping[str, Any], hoje: dt.date, prazo: Prazo, *, cnpj: str | None,
                         cliente_do_plano: pncp.Cliente | None, so_o_municipio: bool = False, pular_conferidos_no_mes: bool = False) -> dict:
    portal = ler_plano(pedir, cliente_do_plano or pncp.Cliente(), cliente, hoje, prazo, anos=plano_anual.anos_da_rotina(hoje),
                       cnpj=cnpj or (cliente.get("cnpj_do_pdf") if so_o_municipio else None),
                       pular_conferidos_no_mes=pular_conferidos_no_mes)
    secretarias = anotar_secretarias(pedir, cliente, portal["planos"])
    return {**portal, "secretarias": secretarias, "completo": portal["completo"] and secretarias["completo"],
            **{campo: portal[campo] + secretarias[campo] for campo in ("pendentes", "falharam")}}


# ---------- a porta das cinco operações ----------

OPERACOES = ("plano.ler", "plano.rotina", "plano.secretarias", "pagamentos.ler", "intencoes.copiar")
CAMPOS = {"plano.ler": {"hoje", "cnpj", "ano"}, "plano.rotina": {"hoje", "modo"}, "plano.secretarias": {"hoje", "cnpj"},
          "pagamentos.ler": {"hoje", "desde", "tenta_ate"}, "intencoes.copiar": {"hoje"}}
MODOS = ("anual", "mensal")


def rodar(op: str, argumentos: Mapping[str, Any], cliente: Mapping[str, Any], pedir: Pedir, *, prazo: Prazo,
          cliente_do_plano: pncp.Cliente | None = None,
          dormir: Callable[[float], None] = time.sleep,
          portal_de_pagamentos: pagamentos_do_municipio.Portal | None = None,
          portal_das_intencoes: copia_das_intencoes.Portal | None = None) -> dict:
    """Valida o evento e roda a operação. Evento com campo fora da lista, CNPJ que não é do cliente ou data mal escrita é recusado."""
    if op not in OPERACOES:
        raise ValueError(f"operacao {op!r} fora de {list(OPERACOES)}")
    if set(argumentos) - CAMPOS[op]:
        raise ValueError(f"{op} aceita so {sorted(CAMPOS[op])}")
    try:
        hoje = dt.date.fromisoformat(argumentos["hoje"]) if "hoje" in argumentos else hoje_em_brasilia()
    except (TypeError, ValueError):
        raise ValueError("hoje tem de ser uma data AAAA-MM-DD") from None
    cnpj = argumentos.get("cnpj")
    if cnpj is not None and cnpj not in cliente["cnpjs"]:
        raise ValueError("cnpj fora da lista do cliente em instancias/compras.toml")
    if op == "plano.ler":
        ano = argumentos.get("ano")
        if ano is not None and (isinstance(ano, bool) or not isinstance(ano, int) or not 2000 <= ano <= hoje.year + 1):
            raise ValueError("ano tem de ser um inteiro entre 2000 e o ano seguinte")
        anos = [ano] if ano is not None else plano_anual.anos_da_rotina(hoje)
        return ler_plano(pedir, cliente_do_plano or pncp.Cliente(), cliente, hoje, prazo, anos=anos, cnpj=cnpj)
    if op == "pagamentos.ler":
        ate = argumentos.get("tenta_ate")      # quem o usa é contato/lambdas/compras_leitor.py
        if ate is not None and (isinstance(ate, bool) or not isinstance(ate, int) or not 0 <= ate <= 23 or "desde" in argumentos):
            raise ValueError("tenta_ate tem de ser uma hora de 0 a 23, sem desde")
        portal = portal_de_pagamentos or pagamentos_do_municipio.Portal(pagamentos_do_municipio.PORTAL, pagamentos_do_municipio.GRUPO_UG, dormir=dormir)
        meses = None
        if "desde" in argumentos:  # a leitura do passado, uma vez: do mês dito até o de `hoje`, no máximo 36 meses
            try:
                ano, mes = (int(x) for x in str(argumentos["desde"]).split("-"))
                meses = pagamentos_do_municipio.meses_desde(ano, mes, hoje)
            except ValueError:
                raise ValueError("desde tem de ser um mes AAAA-MM, no maximo 36 meses antes de hoje") from None
        return pagamentos_do_municipio.ler_e_gravar(portal, pedir, hoje, meses, prazo=prazo)
    if op == "intencoes.copiar":
        return copia_das_intencoes.ler_e_gravar(portal_das_intencoes or copia_das_intencoes.Portal(dormir=dormir), pedir, hoje, prazo)
    if op == "plano.secretarias":
        return _plano_e_secretarias(pedir, cliente, hoje, prazo, cnpj=cnpj, cliente_do_plano=cliente_do_plano, so_o_municipio=True)
    modo = argumentos.get("modo", "mensal")
    if modo not in MODOS:
        raise ValueError(f"modo tem de ser um de {list(MODOS)}")
    # Os relógios do plano rodam em 3 dias seguidos (1 a 3, e 2 a 4 de janeiro): só a rodada do primeiro dia lê tudo, as outras só
    # leem o que ficou pendente no mês.
    return {"modo": modo, **_plano_e_secretarias(pedir, cliente, hoje, prazo, cnpj=cnpj, cliente_do_plano=cliente_do_plano,
                                                 pular_conferidos_no_mes=hoje.day > 1)}
