"""O laço do PNCP: a função Lambda que o relógio da AWS (EventBridge Scheduler) chama de N em N minutos.

Entrada: o cursor de cada modalidade, guardado no armazém (S3) em estado/pncp_<rota>_<modalidade>.json, e a consulta
do PNCP do dia de hoje. O cursor diz em que página a leitura anterior parou, o piso (a hora do primeiro item daquela
página) e quais itens daquela página já foram vistos.
O que acontece:
1- a leitura recomeça na página do cursor, porque a lista do dia vem em ordem crescente de hora (medido em 13/11/2026)
   e o que é novo aparece no fim. Quando o primeiro item dessa página é desconhecido e mais novo que o piso, a lista
   andou (na rota atualizacao, uma compra alterada vai para o fim) e a leitura recua página por página até achar item
   conhecido ou mais velho que o piso. Dali para a frente ela sobe até 9 páginas e vem descendo, para a compra que muda
   de lugar durante a leitura aparecer duas vezes em vez de fazer outra ser pulada (24/12/2026, ler_novos).
2- item novo é o que está no piso ou depois dele e não está na lista de vistos. A chave é o número de controle mais a
   hora, então a mesma compra alterada conta como nova na rota atualizacao.
3- os itens novos vão para o arquivo bruto com a data, as compras com proposta ainda aberta viram o evento
   compra.aberta no barramento, cada item novo vira uma linha da tabela publicacao no banco do contato (item 6), e
   só depois o cursor é gravado. Se a função cair no meio, a rodada seguinte lê de novo, e o evento e a linha saem
   repetidos em vez de se perder (entrega de pelo menos uma vez, e a linha repetida só atualiza a mesma compra).
   De 16/11 a 10/12/2026 cada item ia também para a tabela antiga compra, que a publicacao substituiu.
4- ontem e anteontem continuam abertos (DIAS_ABERTOS): cada rodada lê o fim da lista de hoje e depois o fim das listas
   de ontem e de anteontem, cada dia com o seu cursor, porque o PNCP entrega o fim da lista de um dia depois da
   meia-noite (medido em 08/12/2026: em 11 de 15 dias úteis, de 30% a 81% das dispensas do dia). O arquivo de estado
   guarda o cursor de hoje no nível de cima, como sempre guardou, e os cursores dos dias abertos em "abertos".
5- a leitura para quando acaba a lista, quando chega ao teto de páginas ou quando o tempo da função está no fim, e a
   rodada seguinte continua de onde esta parou.
6- com a chave CARGA_GRAVA_PUBLICACAO ligada (08/12/2026), cada item novo vira uma linha da tabela única
   publicacao (publicacao.py, migração 0006 do contato, pela Lambda banco), e cada dia lido ganha a sua linha no
   registro de leitura: quantas compras o PNCP disse ter no dia e quantas o banco tem. Sem a chave, nada vai para
   o banco.
7- com a mesma chave, depois de ler os três dias abertos até o fim, a rodada confere no registro os dias fechados dos
   últimos 30 dias (reler_incompletos). O dia sem linha no registro, ou com menos de 98% do total do PNCP no banco, é
   relido do começo, do mais novo para o mais velho, em lotes de 10 páginas, até o teto de páginas da releitura ou o
   fim do tempo da rodada. Cada lote passa pelo mesmo caminho do item 3 e guarda o seu cursor, então a rodada seguinte
   continua de onde esta parou. O dia relido até o fim que continua abaixo espera 24 horas pela releitura seguinte, e
   o dia que continua abaixo dois dias depois de entrar na releitura vira o evento leitura.incompleta, que a regra do
   barramento manda ao tópico de alerta por e-mail, uma vez por dia.
8- com a chave CARGA_GRAVA_CONTRATOS ligada junto com a do item 6 (08/12/2026), a rodada lê também a lista de contratos
   do PNCP, depois de todo o trabalho das compras e só com o tempo que sobrou. O contrato não tem proposta aberta,
   então ele não é lido nos dias abertos: o dia entra na conferência quando fecha, e a conferência dos contratos olha
   365 dias para trás, do mais novo para o mais velho (é assim que os 12 meses passados entram). O mecanismo é o do
   item 7, com a mesma regra de 98%, a mesma espera de 24 horas e o mesmo alerta, e muda o que a Lista diz: a rota, o
   nome no registro (contrato), o teto de páginas por rodada (CARGA_PAGINAS_CONTRATOS) e o destino, que é só o arquivo
   bruto e a tabela publicacao, com a etapa contrato. A leitura de contratos só pede página com mais de 150 s de
   tempo na função, porque um pedido dessa lista leva até 119 s no pior caso.
9- desde 09/12/2026 a lista de contratos tem um robô só dela (handler_historico, a função
   carga-mapa-historico-contratos, de 15 em 15 minutos até 11/12/2026, com 900 s). Ele roda só o item 8, com o mesmo arquivo de estado,
   e lê do dia fechado mais novo para o mais velho. O relógio do robô parou em 11/12/2026, porque a carga dos 12 meses
   fechou em 10/12/2026, e saiu do Terraform em 23/12/2026. O item 8 vale neste laço, e o robô só roda por chamada à
   mão, com o laço parado, para os dois não lerem a mesma página nem gravarem o mesmo cursor.
10- desde 09/12/2026 as outras modalidades têm um leitor só delas (handler_outras_modalidades, a função
   carga-mapa-leitor-pregao-concorrencia-inexigibilidade, uma rodada por hora, com 900 s). Ele lê pregão eletrônico
   (6), pregão presencial (7), concorrência eletrônica (4), concorrência presencial (5) e inexigibilidade (9) pelos
   itens 1 a 7, com um cursor e uma linha do registro de leitura por modalidade, e grava só o arquivo bruto e a
   tabela publicacao: nada vira o evento compra.aberta. A dispensa (8) continua só
   neste laço, e os dois leitores nunca leem a mesma modalidade nem gravam o mesmo cursor.
11- desde 14/12/2026 a entrada deste laço e a do leitor de hora em hora gravam a vez do Portal (vez.py): a hora em que
   a rodada começou, a hora em que terminou e o intervalo do relógio. O leitor lento dos contratos antigos
   (leitor_lento.py) lê esse registro antes de cada pedido e só pede com os dois parados. Nada muda no que este laço lê.
Saída: uma linha de JSON no log por modalidade, com páginas lidas, itens novos, compras abertas, eventos enviados,
publicações gravadas no banco, o atraso da fonte (agora menos a hora do item mais novo que o PNCP mostrou) e, quando a
releitura rodou, o resumo dela em "releitura". Erro do PNCP ou da Lambda banco não mexe no cursor e faz a função
terminar com erro, para o alarme do CloudWatch contar. O PNCP fora no meio da releitura só para a releitura.

O que este laço não cobre: o dia de compras fechado há mais de 30 dias e o dia de contratos fechado há mais de 365.
A reserva diária (reconciliar, chamada por fluxos/carga_diaria.yaml e pelo relógio da reserva) relê o dia anterior pela
rota atualizacao, em lotes e com um cursor por dia, e guarda só o arquivo bruto, sem gravar no banco. O contrato que muda depois de lido também fica de fora: a prorrogação não
devolve o contrato à lista do dia em que ele foi publicado, e só aparece na lista por data de atualização, que este
laço não lê (medido em 08/12/2026, em O_QUE_EXISTE.md).
"""
from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta

from carga_mapa import armazem as arm
from carga_mapa import compra, evento, pncp, publicacao, rodada, vez

# A função para de pedir página quando faltam 120 s, ou um quinto do tempo dela quando ela tem menos de 10 minutos. Um
# página do PNCP leva até 108 s no pior caso, com as repetições dentro (TETO_DA_PAGINA_S, pncp.py), e a margem de
# 25 s de antes era menor que o tempo de uma página lenta do Portal.
MARGEM_MS = 120_000


def margem_ms(contexto: object) -> int:
    restante = getattr(contexto, "get_remaining_time_in_millis", None)
    return MARGEM_MS if restante is None else min(MARGEM_MS, restante() // 5)


def limite_da_funcao_s(contexto: object) -> int:
    """O tempo máximo desta rodada na nuvem, lido no começo dela. Sem o contexto da Lambda vale 900 s, o maior limite."""
    restante = getattr(contexto, "get_remaining_time_in_millis", None)
    return 900 if restante is None else restante() // 1000 + 1


def intervalo_do_ambiente(ambiente: Mapping[str, str] = os.environ) -> int | None:
    """De quantos em quantos segundos o relógio chama este leitor (CARGA_INTERVALO_S). Vazio é relógio sem intervalo fixo."""
    valor = ambiente.get("CARGA_INTERVALO_S", "").strip()
    return int(valor) if valor.isdigit() and int(valor) > 0 else None


@dataclass(frozen=True)
class Config:
    rota: str = "publicacao"
    modalidades: tuple[int, ...] = (8,)  # 8 é dispensa, a compra com janela de 3 dias úteis
    uf: str | None = None  # None é o Brasil inteiro (Ramon, 13/11/2026: "5.1- é Brasil.")
    barramento: str = "default"
    balde: str = ""
    paginas_max: int = 12
    funcao_banco: str = ""  # a Lambda banco do contato que grava as compras, e vazio não grava
    grava_publicacao: bool = False  # liga a tabela publicacao, o registro de leitura e a releitura dos dias incompletos
    paginas_releitura: int = 30  # o teto de páginas da releitura por rodada, além do tempo da função
    grava_contratos: bool = False  # liga a leitura da lista de contratos, e só vale junto com grava_publicacao
    paginas_contratos: int = 10  # a fatia de contratos por rodada: 10 páginas de 500 são até 5.000 contratos
    grava_marca: bool = True  # desligada, a Lambda banco grava a publicação sem a marca de produto (migração 0008)
    avisa_compra_aberta: bool = True  # desligada, a compra aberta entra na conta do resumo e não vira evento
    pedidos_rodada: int = 60  # o teto de pedidos ao PNCP por rodada do leitor das outras modalidades, somadas todas


def config_do_ambiente(ambiente: Mapping[str, str] = os.environ) -> Config:
    modalidades = tuple(int(m) for m in ambiente.get("CARGA_MODALIDADES", "8").split(",") if m.strip())
    return Config(
        rota=ambiente.get("CARGA_ROTA", "publicacao"),
        modalidades=modalidades or (8,),
        uf=ambiente.get("CARGA_UF") or None,
        barramento=ambiente.get("CARGA_BARRAMENTO", "default"),
        balde=ambiente.get("CARGA_BALDE", ""),
        paginas_max=int(ambiente.get("CARGA_PAGINAS_MAX", "12")),
        funcao_banco=ambiente.get("CARGA_FUNCAO_BANCO", ""),
        grava_publicacao=ambiente.get("CARGA_GRAVA_PUBLICACAO", "") == "1",
        paginas_releitura=int(ambiente.get("CARGA_PAGINAS_RELEITURA", "30")),
        grava_contratos=ambiente.get("CARGA_GRAVA_CONTRATOS", "") == "1",
        paginas_contratos=int(ambiente.get("CARGA_PAGINAS_CONTRATOS", "10")),
        # A marca só desliga com o "0" escrito. Sem a variável ela fica ligada, porque a falha dela nunca impede a
        # gravação da publicação, e o pedido à Lambda banco só muda quando a chave está desligada.
        grava_marca=ambiente.get("CARGA_GRAVA_MARCA", "1") != "0",
        pedidos_rodada=int(ambiente.get("CARGA_PEDIDOS_RODADA", "60")),
    )


def _chave(item: dict, campo: str) -> tuple[str, str]:
    return str(item.get("numeroControlePNCP")), str(item.get(campo) or "")


# Quantas páginas a leitura sobe de cada vez acima da última já lida, antes de descer lendo até ela (24/12/2026).
PAGINAS_ACIMA = 9


# Quantas páginas a leitura sobe de cada vez acima da última já lida, antes de descer lendo até ela (24/12/2026).
PAGINAS_ACIMA = 9


def ler_novos(cliente: pncp.Cliente, rota: str, dia: str, modalidade: int, cursor: dict | None, *,
              uf: str | None = None, paginas_max: int = 12, tem_tempo: Callable[[], bool] = lambda: True,
              parcial: bool = False) -> dict:
    """Lê o fim da lista do dia e devolve {'novos', 'cursor', 'fim', 'paginas', 'mais_nova', 'total', 'erro'}.

    A lista anda enquanto é lida: a compra que sai dela puxa as seguintes uma posição para trás. Quem lê a página 5 e depois
    a 6 perde a primeira da 6, que nesse meio tempo passou para a 5 (aconteceu em 09/12 e em 23/12/2026). Por isso a leitura
    sobe até PAGINAS_ACIMA páginas e vem descendo, com a de baixo relida no fim. Assim a compra que anda aparece duas vezes,
    em vez de sumir, e a repetida é descartada. Só a lista de contratos segue página por página, porque o dia dela já fechou
    há 3 dias ou mais e cada página leva até 43 s.

    Com parcial ligado, o Portal que cai numa página do meio não joga fora as páginas já lidas: a leitura devolve o
    que leu, com o cursor na última página lida, 'fim' falso e o motivo em 'erro'. Isso só vale quando houve item
    novo ou página andada. Sem avanço nenhum, e sempre que parcial está desligado, o erro sobe como pncp.FonteFora.
    A página vazia dentro do tamanho que a lista tem é queda do Portal, e não o fim da lista.

    O teto de páginas (paginas_max) conta também a página relida, e só o primeiro pedaço pode passar dele, em um pedido, para a
    leitura sempre andar. O recuo até o ponto já lido só para no fim do tempo, e a leitura seguinte continua da página em que
    ele parou.

    O total é quantos registros o PNCP disse ter no dia. Ele vem nulo quando o dia já tinha itens vistos e o PNCP
    devolveu só página vazia, porque aí a resposta não diz nada sobre o tamanho da lista."""
    campo = pncp.CAMPO_HORA[rota]
    mesmo_dia = bool(cursor) and cursor.get("dia") == dia
    ponto = dict(cursor) if mesmo_dia else {"dia": dia, "pagina": 1, "piso": None, "vistos": []}
    pagina_do_cursor = int(ponto.get("pagina") or 1) if mesmo_dia else 0
    vistos = {tuple(par) for par in ponto.get("vistos", [])}
    so_sobe = rota == pncp.ROTA_CONTRATOS
    acima = int(ponto.get("acima") or PAGINAS_ACIMA)
    lido: dict = {"novos": [], "cursor": ponto, "fim": False, "paginas": 0, "mais_nova": None,
                  "total": None if vistos else 0, "erro": None}
    desta_leitura: set[tuple[str, str]] = set()
    na_lista = 0  # quantas páginas a lista tinha na última resposta com item
    pedida = 0  # a última página pedida, para quem trata a queda e o fim do tempo saber onde a leitura parou

    def vazia(numero: int) -> pncp.FonteFora:
        return pncp.FonteFora(f"PNCP {rota} dia {dia} modalidade {modalidade} pagina {numero}: vazia no meio da lista")

    def pede(numero: int) -> pncp.Pagina:
        nonlocal na_lista, pedida
        pedida = numero
        pagina = cliente.pagina(rota, dia, modalidade, numero, uf)
        lido["paginas"] += 1
        if pagina.itens:
            na_lista = pagina.total_paginas
            lido["total"] = max(lido["total"] or 0, pagina.total_registros)
        elif numero <= na_lista:
            raise vazia(numero)
        return pagina

    def comeca_no_lido(pagina: pncp.Pagina) -> bool:
        """O primeiro item já foi visto ou é mais velho que o ponto, então nas páginas de baixo não falta nada."""
        if not pagina.itens or ponto.get("piso") is None:
            return bool(pagina.itens)
        primeiro = _chave(pagina.itens[0], campo)
        return primeiro in vistos or primeiro[1] < ponto["piso"]

    def desce(topo: int, base: int) -> dict[int, pncp.Pagina] | None:
        """Lê da página topo até a base, e segue para baixo enquanto a página começar em item não lido. None é sem tempo."""
        nonlocal pedida
        achadas: dict[int, pncp.Pagina] = {}
        for numero in range(topo, 0, -1):
            pedida = numero
            if not tem_tempo():
                return None
            achadas[numero] = pede(numero)
            if numero <= base and comeca_no_lido(achadas[numero]):
                break
        return achadas

    def guarda(achadas: dict[int, pncp.Pagina], topo: int) -> None:
        """Os itens novos das páginas lidas, da mais baixa para a mais alta, e o ponto novo na mais alta. A lista acaba nela
        quando a própria resposta dela disse isso: a resposta de uma página lida depois não vale, porque a lista pode ter
        encolhido e trazido para ela compra que estava na seguinte."""
        nonlocal ponto, vistos
        for numero in sorted(achadas):
            for item in achadas[numero].itens:
                chave = _chave(item, campo)
                if chave in vistos or chave in desta_leitura or (ponto.get("piso") is not None and chave[1] < ponto["piso"]):
                    continue
                desta_leitura.add(chave)
                lido["novos"].append(item)
        chaves = [_chave(item, campo) for item in achadas[topo].itens]
        ponto = {"dia": dia, "pagina": topo, "piso": chaves[0][1], "vistos": [list(c) for c in chaves]}
        vistos = set(chaves)
        lido.update(cursor=ponto, mais_nova=chaves[-1][1], fim=topo >= achadas[topo].total_paginas)

    def parou(fora: pncp.FonteFora) -> dict:
        """A queda depois de algum avanço sai em 'erro', com o que já estava guardado. Sem avanço ela sobe."""
        if not parcial or not (lido["novos"] or lido["cursor"]["pagina"] != pagina_do_cursor):
            raise fora
        lido["erro"] = str(fora)
        return lido

    # 1- A página do ponto. O 204 dela não diz o tamanho da lista, e a página 1 diz. Em 23/12/2026 a lista de atualizações da
    # dispensa de 22/12 tinha encolhido de 105 para 86 páginas, porque a compra atualizada de novo passa para o dia novo.
    numero = max(1, pagina_do_cursor)
    pagina = pede(numero)
    if not pagina.itens and numero > 1:
        if not tem_tempo():
            return lido
        pagina = pede(1)
        if pagina.total_paginas >= numero:
            raise vazia(numero)
        numero = max(1, pagina.total_paginas)
        if numero > 1:
            pagina = pede(numero)
    if not pagina.itens:
        lido["fim"] = True  # a lista inteira veio vazia
        return lido

    # 2- O recuo até o ponto já lido, quando a lista andou desde a última leitura. O teto de páginas não vale para ele, porque
    # parar no meio pula item que ainda não foi lido: em 24/12/2026 a lista da dispensa de 23/12 tinha ido de 37 para 71
    # páginas, o ponto estava perto da 16, o recuo parou na 28, e 564 compras ficaram sem leitura.
    achadas: dict[int, pncp.Pagina] | None = {}
    if numero > 1 and not comeca_no_lido(pagina):
        queda = None
        try:
            achadas = desce(numero - 1, numero - 1)
        except pncp.FonteFora as fora:
            achadas, queda = None, fora
        if achadas is None:
            lido["cursor"] = {**ponto, "pagina": pedida + 1}  # a leitura seguinte continua o recuo daqui
            return parou(queda) if queda else lido
    guarda({**achadas, numero: pagina}, numero)

    # 3- Os pedaços, um de cada vez: sobe e vem descendo até a última página já lida, que é relida.
    minimo = 1
    while not lido["fim"] and paginas_max - lido["paginas"] >= minimo and tem_tempo():
        minimo = 1 if so_sobe else 2
        cabem = 1 if so_sobe else min(acima, max(1, paginas_max - lido["paginas"] - 1))
        topo = min(na_lista, ponto["pagina"] + cabem)
        base = min(topo, ponto["pagina"])
        try:
            achadas = {topo: pede(topo)} if so_sobe else desce(topo, base)
        except pncp.FonteFora as fora:
            # O que está abaixo da página que caiu sai num pedaço menor. Se ele cair também, fica o que já estava guardado.
            if parcial and pedida - 1 > base:
                topo = pedida - 1
                try:
                    achadas = desce(topo, base)
                except pncp.FonteFora:
                    achadas = None
                if achadas:
                    guarda(achadas, topo)
            return parou(fora)
        if achadas is None:
            # Sem tempo para o pedaço inteiro: a leitura seguinte tenta um terço dele, para andar mesmo com o Portal lento.
            lido["cursor"] = {**ponto, "acima": max(1, (topo - base) // 3)}
            return lido
        guarda(achadas, topo)
    return lido


def _atraso_s(mais_nova: str | None, agora: datetime) -> int | None:
    if not mais_nova:
        return None
    try:
        return int((agora - datetime.fromisoformat(mais_nova[:19])).total_seconds())
    except ValueError:
        return None


# Quantos dias para trás continuam abertos, além de hoje: ontem e anteontem. O PNCP entrega o fim da lista de um dia
# depois da meia-noite, e a leitura que fechava o dia na primeira rodada depois da meia-noite perdia esse fim.
DIAS_ABERTOS = 2

# A conferência dos dias fechados (08/12/2026). A rodada olha o registro de leitura dos últimos 30 dias, e o dia conta
# como completo quando o banco tem pelo menos 98% do total que o PNCP disse ter. O corte de 98% sai de duas medições de
# 08/12/2026: o dia completo tem no banco o total do PNCP ou um pouco mais, e a compra que entra no meio da lista foi no
# máximo 1% do dia (28 de 2.787 em 26/11). O dia que continua abaixo dois dias depois de entrar na releitura vira alerta.
DIAS_CONFERIDOS = 30
MINIMO_GRAVADO_PCT = 98
DIAS_ATE_ALERTA = 2
HORAS_ENTRE_RELEITURAS = 24  # o dia relido até o fim que continua abaixo espera isto pela releitura seguinte
HORAS_ENTRE_ALERTAS = 24  # o mesmo dia não vira e-mail mais de uma vez neste intervalo
LOTE_RELEITURA = 10  # páginas por lote: cada lote é gravado e guarda o cursor antes do lote seguinte

# A lista de contratos (08/12/2026). A conferência dela olha 12 meses para trás (decisão 870 do Ramon: "A primeira
# versão lê 12 meses da lista de contratos"), e é por ela que o passado entra, sem script rodado à mão. O dia de semana
# teve de 7.918 a 9.709 contratos nos 6 dias medidos, que são 16 a 20 páginas de 500.
DIAS_CONFERIDOS_CONTRATOS = 365
# Um pedido da lista de contratos levou de 17 a 43 s na medição e leva até 119 s no pior caso (pncp.py). A leitura de
# contratos só pede página com mais do que isso de tempo na função, e os 30 s a mais são para gravar a página. Numa
# função de 120 s ela nunca roda, e numa de 600 s cabem perto de 10 páginas por rodada.
MARGEM_CONTRATOS_MS = 150_000


def dias_da_rodada(agora: datetime) -> list[str]:
    """Hoje primeiro, depois ontem e anteontem, porque a compra de hoje é a que ainda aceita proposta."""
    return [(agora - timedelta(days=n)).strftime("%Y%m%d") for n in range(DIAS_ABERTOS + 1)]


def dias_fechados(agora: datetime, conferidos: int = DIAS_CONFERIDOS) -> list[date]:
    """Os dias que saíram da janela aberta e ainda estão na conferência, do mais novo para o mais velho."""
    return [agora.date() - timedelta(days=n) for n in range(DIAS_ABERTOS + 1, conferidos + 1)]


@dataclass(frozen=True)
class Lista:
    """O que muda de uma lista do PNCP para a outra na conferência dos dias fechados (reler_incompletos)."""
    rota: str  # a rota do PNCP, uma das chaves de pncp.CAMPO_HORA
    modalidade: int  # a modalidade da lista, e 0 na lista de contratos, que não separa por modalidade
    nome: str  # o nome da lista no registro de leitura
    dias: int  # quantos dias para trás a conferência olha
    paginas: int  # o teto de páginas por rodada
    contratos: bool = False  # a lista de contratos grava só o bruto e a tabela publicacao, sem evento e sem compra
    parcial: bool = False  # guarda o lote parcial quando o Portal cai no meio (ler_novos com parcial)


def lista_de_compras(cfg: Config, modalidade: int) -> Lista:
    return Lista(rota=cfg.rota, modalidade=modalidade, nome=publicacao.lista_de(modalidade), dias=DIAS_CONFERIDOS,
                 paginas=cfg.paginas_releitura)


def lista_de_contratos(cfg: Config) -> Lista:
    return Lista(rota=pncp.ROTA_CONTRATOS, modalidade=0, nome=publicacao.LISTA_CONTRATOS,
                 dias=DIAS_CONFERIDOS_CONTRATOS, paginas=cfg.paginas_contratos, contratos=True, parcial=True)


# A queda do Portal no meio da leitura (09/12/2026). A reserva diária e o robô de histórico guardam o lote parcial
# (ler_novos com parcial) e tentam de novo a página que falhou, até TENTATIVAS_A_MAIS vezes, com uma pausa curta antes
# de cada tentativa. O laço de 15 minutos não insiste, porque a rodada dele tem 600 s e a seguinte vem em 15 minutos.
# Desde 12/12/2026 o leitor de hora em hora (rodar_outras_modalidades) guarda o lote parcial nos dias abertos e na
# conferência dos 30 dias: a rodada seguinte continua da última página gravada, em vez de reler o dia inteiro.
TENTATIVAS_A_MAIS = 2
PAUSA_TENTATIVA_S = 20.0


def _pausar(cliente: pncp.Cliente, resumo: dict) -> None:
    """A pausa curta antes de tentar de novo a página que o Portal não entregou, contada no resumo de quem chama."""
    resumo["novas_tentativas"] = resumo.get("novas_tentativas", 0) + 1
    cliente.pausar(PAUSA_TENTATIVA_S)


def completo(linha: dict | None) -> bool:
    """O dia do registro com pelo menos 98% do total da fonte no banco. Dia sem linha no registro não é completo."""
    if not linha:
        return False
    total = linha.get("total_fonte")
    return total is None or int(linha.get("total_gravado") or 0) * 100 >= int(total) * MINIMO_GRAVADO_PCT


def _momento(texto: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(texto)[:19])
    except ValueError:
        return None


def _ha_menos_de(marca: object, agora: datetime, horas: int) -> bool:
    momento = _momento(marca) if marca else None
    return momento is not None and agora - momento < timedelta(hours=horas)


def _cursores(estado: dict | None, dias: list[str]) -> dict[str, dict]:
    """Um cursor por dia desta rodada. O estado antigo, de um cursor só, vale como o cursor do dia que ele traz."""
    if not estado:
        return {}
    guardados = dict(estado.get("abertos") or {})
    if estado.get("dia"):
        guardados[estado["dia"]] = {k: v for k, v in estado.items() if k != "abertos"}
    return {dia: cursor for dia, cursor in guardados.items() if dia in dias}


def _estado(cursores: dict[str, dict], hoje: str) -> dict:
    """O cursor de hoje no nível de cima, como o arquivo sempre guardou, e os dos dias abertos em 'abertos'."""
    estado = dict(cursores.get(hoje) or {})
    abertos = {dia: cursores[dia] for dia in sorted(cursores) if dia != hoje}
    if abertos:
        estado["abertos"] = abertos
    return estado


def _despachar(cfg: Config, modalidade: int, dia: str, lido: dict, armazem, publicador, agora: datetime,
               banco, resumo: dict) -> None:
    """Os itens novos de um dia: o bruto, o evento e a tabela publicacao, nessa ordem."""
    if not lido["novos"]:
        return
    campo = pncp.CAMPO_HORA[cfg.rota]
    pacote = {"lido_em": agora.isoformat(timespec="seconds"), "rota": cfg.rota, "dia": dia,
              "modalidade": modalidade, "itens": lido["novos"]}
    armazem.gravar(arm.chave_bruta(cfg.rota, dia, modalidade, agora, lido["cursor"]["pagina"]),
                   json.dumps(pacote, ensure_ascii=False).encode("utf-8"))
    lista = evento.entradas(lido["novos"], cfg.barramento, agora, campo)
    resumo["abertas"] += len(lista)
    if lista and cfg.avisa_compra_aberta:  # o leitor das outras modalidades conta a compra aberta e não avisa
        publicado = evento.publicar(publicador, lista)
        resumo["eventos"] += publicado["enviados"]
        resumo["falhas"] += publicado["falhas"]
    if banco is not None:
        resumo["publicacoes"] += banco.gravar_publicacoes(publicacao.linhas(lido["novos"], campo))


def rodar_modalidade(cfg: Config, modalidade: int, cliente: pncp.Cliente, armazem, publicador, agora: datetime,
                     tem_tempo: Callable[[], bool] = lambda: True, banco=None, parcial: bool = False) -> dict:
    """Uma modalidade: lê, guarda o bruto, publica os eventos, grava as publicações no banco e grava o cursor, nessa ordem.

    A rodada lê hoje, ontem e anteontem, cada dia a partir do seu cursor, e o teto de páginas vale para os três juntos.
    Sem o banco (a rodada local e a configuração sem CARGA_FUNCAO_BANCO ou sem CARGA_GRAVA_PUBLICACAO), nada vai para
    o banco. Com o banco, cada item vai para a tabela publicacao e cada dia lido vai para o registro de leitura, no
    fim da rodada.
    Com parcial ligado (o leitor de hora em hora), o Portal que cai no meio de um dia não joga fora as páginas já
    lidas: elas vão para o bruto, para o banco e para o cursor, o motivo sai em 'erro' e a rodada seguinte continua da
    última página gravada. Sem avanço nenhum, e sempre que parcial está desligado, o erro sobe como pncp.FonteFora."""
    chave_e = arm.chave_estado(cfg.rota, modalidade)
    hoje = agora.strftime("%Y%m%d")
    dias = dias_da_rodada(agora)
    cursores = _cursores(arm.ler_json(armazem, chave_e), dias)
    resumo = {"rota": cfg.rota, "modalidade": modalidade, "paginas": 0, "novos": 0, "abertas": 0, "eventos": 0,
              "falhas": 0, "publicacoes": 0, "atraso_fonte_s": None, "dia": hoje, "dias": [],
              "fim": False}
    leituras: list[dict] = []
    for dia in dias:
        if resumo["dias"] and (resumo["paginas"] >= cfg.paginas_max or not tem_tempo()):
            break  # o teto chegou antes deste dia: a rodada seguinte continua daqui
        cursor = cursores.get(dia)
        lido = ler_novos(cliente, cfg.rota, dia, modalidade, cursor, uf=cfg.uf,
                         paginas_max=cfg.paginas_max - resumo["paginas"], tem_tempo=tem_tempo, parcial=parcial)
        if lido["erro"]:
            resumo["erro"] = f"dia {dia}: {lido['erro']}"  # o lote parcial é gravado abaixo, e o dia fica sem fim
        resumo["dias"].append(dia)
        resumo["paginas"] += lido["paginas"]
        resumo["novos"] += len(lido["novos"])
        _despachar(cfg, modalidade, dia, lido, armazem, publicador, agora, banco, resumo)
        if lido["total"] is not None:
            leituras.append(publicacao.leitura(dia, modalidade, lido["total"]))
        if lido["cursor"] != cursor:
            cursores[dia] = lido["cursor"]
            arm.gravar_json(armazem, chave_e, _estado(cursores, hoje))
        if dia == hoje:
            resumo["atraso_fonte_s"] = _atraso_s(lido["mais_nova"], agora)
        if not lido["fim"]:
            break  # a lista deste dia não acabou: a rodada seguinte continua daqui
    else:
        resumo["fim"] = True  # as listas de hoje, de ontem e de anteontem foram lidas até o fim
    if banco is not None and leituras:
        banco.gravar_leituras(leituras)
    return resumo


def _despachar_contratos(cfg: Config, dia: str, lido: dict, armazem, agora: datetime, banco, resumo: dict) -> None:
    """Os contratos novos de um dia: o bruto e a tabela publicacao. Contrato não vira evento nem linha da tabela compra."""
    if not lido["novos"]:
        return
    rota = pncp.ROTA_CONTRATOS
    pacote = {"lido_em": agora.isoformat(timespec="seconds"), "rota": rota, "dia": dia, "itens": lido["novos"]}
    armazem.gravar(arm.chave_bruta(rota, dia, 0, agora, lido["cursor"]["pagina"]),
                   json.dumps(pacote, ensure_ascii=False).encode("utf-8"))
    resumo["publicacoes"] += banco.gravar_publicacoes(
        publicacao.linhas_contratos(lido["novos"], pncp.CAMPO_HORA[rota], cfg.uf))


def _leitura(cfg: Config, lista: Lista, dia: str, total: int) -> dict:
    """A linha do registro do dia. Com a UF na configuração o total do PNCP é do Brasil e não serve de régua."""
    if lista.contratos:
        return publicacao.leitura_contratos(dia, None if cfg.uf else total)
    return publicacao.leitura(dia, lista.modalidade, total)


def reler_incompletos(cfg: Config, modalidade: int, cliente: pncp.Cliente, armazem, publicador, agora: datetime,
                      tem_tempo: Callable[[], bool], banco, lista: Lista | None = None,
                      insistir: int = 0) -> dict:
    """A conferência e o conserto dos dias fechados: compara o registro de leitura e relê o dia abaixo de 98%.

    Sem a Lista, a conferência é a da lista de compras da modalidade, com 30 dias. Com a Lista dos contratos
    (lista_de_contratos), ela olha 365 dias e manda cada lote só para o bruto e para a tabela publicacao.

    Entra o registro dos dias fechados dos últimos 30 dias (leituras.ler) e o estado da releitura, guardado no armazém
    em estado/pncp_releitura_<rota>_<modalidade>.json: o cursor de cada dia em releitura, a hora em que cada dia foi
    relido até o fim e a hora do último alerta de cada dia.
    O dia sem linha no registro, ou abaixo de 98%, é relido do começo, do mais novo para o mais velho, em lotes de
    LOTE_RELEITURA páginas. Cada lote vai para o bruto, o evento e a tabela publicacao, atualiza a
    linha do dia no registro e guarda o cursor. O teto de páginas da releitura e o tempo da rodada param o trabalho, e
    a rodada seguinte continua do cursor. O dia relido até o fim que continua abaixo espera 24 horas.
    Sai o resumo da releitura, com os dias mexidos, os dias que continuam abaixo e os dias que viraram alerta."""
    lista = lista or lista_de_compras(cfg, modalidade)
    fechados = dias_fechados(agora, lista.dias)
    isos = [data.isoformat() for data in fechados]
    registro = {linha["dia"]: linha for linha in banco.ler_leituras(publicacao.FONTE, lista.nome, isos[-1])}
    chave_r = arm.chave_releitura(lista.rota, lista.modalidade)
    guardado = arm.ler_json(armazem, chave_r) or {}
    estado = {parte: {dia: valor for dia, valor in (guardado.get(parte) or {}).items() if dia in isos}
              for parte in ("cursores", "relidos", "alertados")}
    resumo = {"dias": [], "paginas": 0, "novos": 0, "abertas": 0, "eventos": 0, "falhas": 0,
              "publicacoes": 0, "abaixo": [], "alertas": [], "erro": None}

    def falta() -> int:
        return lista.paginas - resumo["paginas"]

    falhou = 0  # quantas vezes seguidas a mesma página falhou
    try:
        for data, iso in zip(fechados, isos):
            # na lista de contratos, o dia com cursor guardado ainda não foi lido até o fim, mesmo quando o registro o
            # dá por completo (com a UF na configuração o registro não tem o total do PNCP)
            no_meio = lista.contratos and iso in estado["cursores"]
            if not no_meio and (completo(registro.get(iso))
                                or _ha_menos_de(estado["relidos"].get(iso), agora, HORAS_ENTRE_RELEITURAS)):
                continue
            dia = data.strftime("%Y%m%d")
            # com menos de 2 páginas a leitura só repetiria a página do cursor, sem andar
            while falta() >= 2 and tem_tempo():
                try:
                    # a lista de contratos e as listas do leitor de hora em hora guardam o lote parcial quando o Portal
                    # cai no meio (ler_novos com parcial)
                    lido = ler_novos(cliente, lista.rota, dia, lista.modalidade, estado["cursores"].get(iso), uf=cfg.uf,
                                     paginas_max=min(LOTE_RELEITURA, falta()), tem_tempo=tem_tempo,
                                     parcial=lista.parcial)
                except pncp.FonteFora:
                    falhou += 1  # a página falhou sem a leitura andar
                    if falhou > insistir or not tem_tempo():
                        raise
                    _pausar(cliente, resumo)
                    continue
                resumo["paginas"] += lido["paginas"]
                if lido["total"] is None:
                    break  # o PNCP devolveu página vazia para um dia que tinha itens: a rodada seguinte tenta de novo
                resumo["novos"] += len(lido["novos"])
                if iso not in resumo["dias"]:
                    resumo["dias"].append(iso)
                if lista.contratos:
                    _despachar_contratos(cfg, dia, lido, armazem, agora, banco, resumo)
                else:
                    _despachar(cfg, modalidade, dia, lido, armazem, publicador, agora, banco, resumo)
                registro[iso] = banco.gravar_leituras([_leitura(cfg, lista, dia, lido["total"])])[0]
                if lido["fim"]:
                    estado["cursores"].pop(iso, None)
                    estado["relidos"][iso] = agora.isoformat(timespec="seconds")
                else:
                    estado["cursores"][iso] = lido["cursor"]
                arm.gravar_json(armazem, chave_r, estado)
                if lido["fim"]:
                    break
                if not lido["erro"]:
                    falhou = 0
                    continue
                # O Portal caiu depois de o lote andar. O que foi lido já está gravado, com o cursor na última página
                # lida, e a página que falhou ganha as tentativas a mais de quem pediu para insistir.
                falhou = 1
                if falhou > insistir or not tem_tempo():
                    raise pncp.FonteFora(lido["erro"])
                _pausar(cliente, resumo)
            else:
                break  # o teto de páginas ou o tempo da rodada acabou: a rodada seguinte continua deste dia
    except pncp.FonteFora as erro:
        resumo["erro"] = str(erro)  # o PNCP caiu no meio da releitura, e o que foi gravado antes já tem cursor

    pendentes: list[dict] = []
    for data, iso in zip(fechados, isos):
        linha = registro.get(iso)
        if linha is None:
            continue  # o dia ainda não foi conferido
        if completo(linha):
            estado["alertados"].pop(iso, None)
            continue
        resumo["abaixo"].append(iso)
        # o dia entra na releitura quando sai da janela aberta, ou na primeira vez que o registro o viu, o que vier depois
        entrou = max(_momento(linha.get("primeira_leitura_em")) or agora,
                     datetime.combine(data + timedelta(days=DIAS_ABERTOS + 1), time.min))
        if (agora - entrou >= timedelta(days=DIAS_ATE_ALERTA)
                and not _ha_menos_de(estado["alertados"].get(iso), agora, HORAS_ENTRE_ALERTAS)):
            pendentes.append(linha)
    if pendentes:
        detalhe = {"fonte": publicacao.FONTE, "lista": lista.nome, "minimo_pct": MINIMO_GRAVADO_PCT,
                   "quantos": len(pendentes),
                   "dias": ". ".join(f"{linha['dia']}: {linha['total_gravado']} de {linha['total_fonte']}"
                                     for linha in pendentes)}
        publicado = evento.publicar(publicador, [evento.entrada_leitura_incompleta(cfg.barramento, detalhe)])
        resumo["falhas"] += publicado["falhas"]
        if publicado["enviados"]:
            for linha in pendentes:
                estado["alertados"][linha["dia"]] = agora.isoformat(timespec="seconds")
            resumo["alertas"] = [linha["dia"] for linha in pendentes]
    if estado != guardado:
        arm.gravar_json(armazem, chave_r, estado)
    return resumo


def rodar(cfg: Config, cliente: pncp.Cliente, armazem, publicador, agora: datetime,
          tem_tempo: Callable[[], bool] = lambda: True, registrar: Callable[[str], None] = print,
          banco=None, cliente_contratos: pncp.Cliente | None = None,
          tem_tempo_contratos: Callable[[], bool] | None = None) -> dict:
    """Todas as modalidades da configuração. Devolve {'modalidades': [...], 'erros': [...], 'pedidos': n}.

    Com o banco, a releitura dos dias incompletos roda depois que os três dias abertos foram lidos até o fim, porque a
    compra de hoje é a que ainda aceita proposta. Com o banco e a chave dos contratos, a lista de contratos vem por
    último, com o tempo que as compras deixaram, e o resumo dela sai em 'contratos'."""
    resumos: list[dict] = []
    erros: list[str] = []
    for modalidade in cfg.modalidades:
        if not tem_tempo():
            erros.append(f"modalidade {modalidade}: sem tempo nesta rodada")
            continue
        try:
            resumo = rodar_modalidade(cfg, modalidade, cliente, armazem, publicador, agora, tem_tempo, banco)
        except (pncp.FonteFora, compra.CompraNaoGravada) as erro:
            erros.append(str(erro))
            registrar(json.dumps({"laco": "pncp", "modalidade": modalidade, "erro": str(erro)}, ensure_ascii=False))
            continue
        falhas = resumo["falhas"]
        if banco is not None and resumo["fim"] and tem_tempo():
            try:
                resumo["releitura"] = reler_incompletos(cfg, modalidade, cliente, armazem, publicador, agora,
                                                        tem_tempo, banco)
                falhas += resumo["releitura"]["falhas"]
            except compra.CompraNaoGravada as erro:
                resumo["releitura"] = {"erro": str(erro)}
                erros.append(f"modalidade {modalidade}: releitura: {erro}")
        if falhas:
            erros.append(f"modalidade {modalidade}: o barramento recusou {falhas} eventos")
        resumos.append(resumo)
        registrar(json.dumps({"laco": "pncp", **resumo}, ensure_ascii=False))
    resultado = {"modalidades": resumos, "erros": erros, "pedidos": cliente.pedidos}
    if banco is not None and cfg.grava_contratos:
        leitor = cliente_contratos or cliente
        resultado["contratos"] = rodar_contratos(cfg, leitor, armazem, publicador, agora,
                                                 tem_tempo_contratos or tem_tempo, banco, erros)
        registrar(json.dumps({"laco": "pncp", "lista": publicacao.LISTA_CONTRATOS, **resultado["contratos"]},
                             ensure_ascii=False))
        if leitor is not cliente:
            resultado["pedidos"] += leitor.pedidos
    resumo_da_marca = getattr(banco, "resumo_da_marca", None)
    if resumo_da_marca is not None:
        # A marca de produto que falha não impede a publicação nem vira erro da rodada: ela entra contada aqui, e o
        # recálculo (contato.marca.recalcular) marca depois o que ficou sem marca.
        resultado["marca"] = resumo_da_marca()
        registrar(json.dumps({"laco": "pncp", "marca": resultado["marca"]}, ensure_ascii=False))
    return resultado


def rodar_contratos(cfg: Config, cliente: pncp.Cliente, armazem, publicador, agora: datetime,
                    tem_tempo: Callable[[], bool], banco, erros: list[str], insistir: int = 0) -> dict:
    """A lista de contratos na rodada: a conferência dos dias fechados dos últimos 365 dias, uma fatia por rodada.

    Entra o tempo que as compras deixaram. Sem tempo para um pedido inteiro, a rodada não pede página nenhuma e diz
    isso no resumo. O PNCP fora só para a leitura de contratos, e a Lambda banco que recusa a gravação vira erro da
    rodada, como nas compras."""
    if not tem_tempo():
        return {"sem_tempo": True}
    try:
        resumo = reler_incompletos(cfg, 0, cliente, armazem, publicador, agora, tem_tempo, banco,
                                   lista_de_contratos(cfg), insistir=insistir)
    except compra.CompraNaoGravada as erro:
        erros.append(f"contratos: {erro}")
        return {"erro": str(erro)}
    if resumo["falhas"]:
        erros.append(f"contratos: o barramento recusou {resumo['falhas']} eventos")
    return resumo


def _linhas_do_laco(resultado: dict) -> tuple[int, int]:
    """As linhas da rodada (carga_mapa/rodada.py): lidas são os itens novos de cada lista, com os da releitura e os dos
    contratos, e gravadas são as publicações que a função do banco confirmou."""
    partes = [*resultado.get("modalidades", []), *(m.get("releitura") or {} for m in resultado.get("modalidades", [])),
              resultado.get("contratos") or {}]
    return sum(rodada.soma(p, "novos") for p in partes), sum(rodada.soma(p, "publicacoes") for p in partes)


@rodada.registrada("carga-mapa-laco-pncp", _linhas_do_laco)
def handler(evento_aws: object = None, contexto: object = None) -> dict:
    """A entrada da Lambda. As peças da nuvem (S3 e EventBridge) nascem aqui, do ambiente."""
    import boto3  # só existe na nuvem e na imagem

    cfg = config_do_ambiente()
    if not cfg.balde:
        raise RuntimeError("falta a variavel CARGA_BALDE com o nome do bucket")
    margem = margem_ms(contexto)

    def tem_tempo() -> bool:
        restante = getattr(contexto, "get_remaining_time_in_millis", None)
        return True if restante is None else restante() > margem

    cliente_lambda = boto3.client("lambda") if cfg.funcao_banco else None
    banco = (publicacao.BancoLambda(cliente_lambda, cfg.funcao_banco, marcar=cfg.grava_marca)
             if cfg.funcao_banco and cfg.grava_publicacao else None)
    def tem_tempo_contratos() -> bool:
        restante = getattr(contexto, "get_remaining_time_in_millis", None)
        return True if restante is None else restante() > max(margem, MARGEM_CONTRATOS_MS)

    armazem = arm.ArmazemS3(cfg.balde)
    # A vez do Portal (vez.py, 14/12/2026): a rodada deixa escrito quando começou e quando terminou, e o leitor lento
    # dos contratos antigos só pede fora dela e longe da rodada seguinte. O registro que falha não derruba a rodada.
    with vez.do_leitor(armazem, vez.LEITOR_DE_15_MINUTOS, evento.agora_brasilia, limite_da_funcao_s(contexto),
                       intervalo_do_ambiente()):
        resultado = rodar(cfg, pncp.Cliente(), armazem, boto3.client("events"), evento.agora_brasilia(),
                          tem_tempo, banco=banco, cliente_contratos=pncp.cliente_contratos(),
                          tem_tempo_contratos=tem_tempo_contratos)
    if resultado["erros"]:
        print(json.dumps({"laco": "pncp", "erros": resultado["erros"]}, ensure_ascii=False), file=sys.stderr, flush=True)
        raise rodada.com_contagens(RuntimeError("; ".join(resultado["erros"])), resultado)
    return resultado


# O robô de histórico dos contratos (09/12/2026). Ele tem função e relógio próprios (terraform/historico.tf), com 900 s,
# e para de pedir página 90 s antes do fim. Um pedido da lista de contratos levou de 16 a 43 s na medição. O pedido que
# passar dos 90 s (o pior caso é de 119 s, pncp.py) é cortado pelo limite da função: o lote em leitura se perde, o
# cursor do lote anterior já está guardado e a rodada seguinte refaz o lote. Quando é o Portal que cai no meio do
# lote, nada se perde: as páginas lidas são gravadas, e a página que falhou ganha 2 tentativas a mais.
MARGEM_HISTORICO_MS = 90_000


def rodar_historico(cfg: Config, cliente: pncp.Cliente, armazem, publicador, agora: datetime,
                    tem_tempo: Callable[[], bool], banco, registrar: Callable[[str], None] = print) -> dict:
    """O robô de histórico: só a lista de contratos, pela conferência dos dias fechados que o laço já usava.

    Entra o estado da releitura dos contratos (estado/pncp_releitura_contratos_0.json, o mesmo arquivo que o laço de 15
    minutos gravava), então o robô continua do dia e da página em que a leitura parou. Entra também o registro de
    leitura da lista contrato, que diz quais dias da janela de 365 dias já estão completos.
    A rodada lê do dia fechado mais novo para o mais velho, em lotes, até o teto de páginas (CARGA_PAGINAS_CONTRATOS)
    ou o fim do tempo, e guarda o cursor a cada lote (rodar_contratos). Sem dia para ler, ela não pede página nenhuma.
    Sai o resumo da rodada, numa linha de log: as páginas lidas, os contratos gravados, quantos dias da janela ainda
    não estão completos (faltam_dias), e o dia e a página em que a leitura parou. O Portal fora vai para "erro" sem
    derrubar a rodada, e a Lambda banco que recusa a gravação vai para "erros", que a entrada transforma em erro."""
    erros: list[str] = []
    # o robô insiste na página que falhou, e a queda do Portal no meio do lote não joga fora as páginas já lidas
    resumo = rodar_contratos(cfg, cliente, armazem, publicador, agora, tem_tempo, banco, erros,
                             insistir=TENTATIVAS_A_MAIS)
    fechados = [data.isoformat() for data in dias_fechados(agora, DIAS_CONFERIDOS_CONTRATOS)]
    guardado = arm.ler_json(armazem, arm.chave_releitura(pncp.ROTA_CONTRATOS, 0)) or {}
    cursores = {dia: cursor for dia, cursor in (guardado.get("cursores") or {}).items() if dia in fechados}
    faltam: list[str] | None = None
    registro: dict = {}
    try:
        registro = {linha["dia"]: linha
                    for linha in banco.ler_leituras(publicacao.FONTE, publicacao.LISTA_CONTRATOS, fechados[-1])}
        faltam = [iso for iso in fechados if iso in cursores or not completo(registro.get(iso))]
    except compra.CompraNaoGravada as erro:
        erros.append(f"historico: {erro}")
    em_leitura = max(cursores, default=None)  # a conferência lê um dia por vez, e o cursor guardado é o dele
    total = (registro.get(em_leitura) or {}).get("total_fonte") if em_leitura else None
    saida = {
        "historico": publicacao.LISTA_CONTRATOS,
        "paginas": resumo.get("paginas", 0),
        "contratos_gravados": resumo.get("publicacoes", 0),
        "dias": resumo.get("dias", []),
        "faltam_dias": None if faltam is None else len(faltam),
        "janela_dias": len(fechados),
        "dia_em_leitura": em_leitura,
        "pagina": cursores[em_leitura].get("pagina") if em_leitura else None,
        "total_paginas_do_dia": -(-int(total) // pncp.TAMANHO_PAGINA_CONTRATOS) if total else None,
        "fim": faltam == [],
        "sem_tempo": bool(resumo.get("sem_tempo")),
        "novas_tentativas": resumo.get("novas_tentativas", 0),
        "alertas": resumo.get("alertas", []),
        "erro": resumo.get("erro"),
        "erros": erros,
    }
    resumo_da_marca = getattr(banco, "resumo_da_marca", None)
    if resumo_da_marca is not None:
        saida["marca"] = resumo_da_marca()  # o contrato potencial: a conta dos lotes marcados e dos que falharam
    registrar(json.dumps(saida, ensure_ascii=False))
    return saida


@rodada.registrada("carga-mapa-historico-contratos", lambda r: (None, r["contratos_gravados"]))
def handler_historico(evento_aws: object = None, contexto: object = None) -> dict:
    """A entrada da Lambda do robô de histórico dos contratos, chamada pelo relógio dele de 15 em 15 minutos."""
    import boto3  # só existe na nuvem e na imagem

    cfg = config_do_ambiente()
    if not (cfg.balde and cfg.funcao_banco):
        raise RuntimeError("faltam as variaveis CARGA_BALDE e CARGA_FUNCAO_BANCO")
    restante = getattr(contexto, "get_remaining_time_in_millis", None)
    margem = MARGEM_HISTORICO_MS if restante is None else min(MARGEM_HISTORICO_MS, restante() // 5)

    def tem_tempo() -> bool:
        return True if restante is None else restante() > margem

    banco = publicacao.BancoLambda(boto3.client("lambda"), cfg.funcao_banco, marcar=cfg.grava_marca)
    resultado = rodar_historico(cfg, pncp.cliente_contratos(), arm.ArmazemS3(cfg.balde), boto3.client("events"),
                                evento.agora_brasilia(), tem_tempo, banco)
    if resultado["erros"]:
        print(json.dumps({"historico": publicacao.LISTA_CONTRATOS, "erros": resultado["erros"]}, ensure_ascii=False),
              file=sys.stderr, flush=True)
        raise rodada.com_contagens(RuntimeError("; ".join(resultado["erros"])), resultado)
    return resultado


# O leitor de pregão, concorrência e inexigibilidade (09/12/2026). O laço de 15 minutos lê só a dispensa (8), e as
# outras modalidades têm função e relógio próprios (terraform/outras_modalidades.tf), uma rodada por hora, com 900 s.
# Os códigos foram conferidos no Portal em 09/12/2026, na lista de 08/12/2026: 6 é "Pregão - Eletrônico" (1.092 avisos,
# 22 páginas de 50), 7 é "Pregão - Presencial" (25, 1 página), 4 é "Concorrência - Eletrônica" (203, 5), 5 é
# "Concorrência - Presencial" (16, 1) e 9 é "Inexigibilidade" (676, 14). A soma é 2.012 avisos em 43 páginas.
# Desde 20/12/2026 (item 0.1.16 do sistema de compras, Decisão 37) o leitor lê também o credenciamento (12) e o concurso
# (3), códigos de contato/compras_do_orgao.py. Medido no Portal em 16 e 17/12/2026: 53 e 135 avisos de credenciamento
# por dia e 1 de concurso por dia. Eles só gravam a tabela publicacao: este leitor nunca manda o evento compra.aberta
# (avisa_compra_aberta desligado), e a consulta de situação (contato/situacao.py) deixa as duas fora de "comprando_agora".
MODALIDADES_OUTRAS = (6, 7, 4, 5, 9, 12, 3)
MODALIDADE_DO_LACO = 8  # a dispensa tem o leitor de 15 minutos e o cursor dela, e nunca entra neste leitor
LEITOR_OUTRAS = "pregao_concorrencia_inexigibilidade"  # o nome deste leitor nas linhas de log


def ordem_da_rodada(modalidades: tuple[int, ...], agora: datetime) -> list[int]:
    """A modalidade que abre a rodada muda a cada hora, para o tempo curto nunca deixar sempre a mesma por último."""
    if not modalidades:
        return []
    passo = (agora.toordinal() * 24 + agora.hour) % len(modalidades)
    return list(modalidades[passo:] + modalidades[:passo])


def rodar_outras_modalidades(cfg: Config, cliente: pncp.Cliente, armazem, publicador, agora: datetime,
                             tem_tempo: Callable[[], bool], banco,
                             registrar: Callable[[str], None] = print) -> dict:
    """Uma rodada do leitor de pregão, concorrência e inexigibilidade.

    Entra a configuração com as modalidades, o cursor de cada uma no armazém (estado/pncp_publicacao_<modalidade>.json
    e estado/pncp_releitura_publicacao_<modalidade>.json) e o registro de leitura de cada lista (compra/<modalidade>).
    O que acontece, em duas voltas pelas modalidades:
    1- os dias abertos (hoje, ontem e anteontem) de cada modalidade, pelo mesmo rodar_modalidade do laço, com até
       cfg.paginas_max páginas por modalidade;
    2- a conferência dos dias fechados dos últimos 30 dias (reler_incompletos) de cada modalidade que leu os dias
       abertos até o fim, com até cfg.paginas_releitura páginas por modalidade. É por ela que a primeira carga traz os
       avisos publicados nos últimos 30 dias, do dia mais novo para o mais velho.
    A rodada inteira para no teto de pedidos ao PNCP (cfg.pedidos_rodada, contadas as tentativas repetidas) ou no fim
    do tempo da função, e a rodada seguinte continua dos cursores. A modalidade que ficou sem vez entra em 'sem_vez' e
    não é erro. Cada aviso vai para o arquivo bruto e para a tabela publicacao, com a marca de produto, e nada vai
    para a tabela compra nem vira o evento compra.aberta.
    O Portal que cai no meio de um dia, nas duas voltas, não joga fora as páginas já lidas (o lote parcial de
    ler_novos): elas são gravadas, o cursor fica na última página lida, o motivo sai em 'erro' no resumo da modalidade
    e a rodada seguinte continua dali, em vez de reler o dia inteiro. Como na reserva, avançar sem fechar o dia não é
    erro da rodada: só vira erro a modalidade em que a leitura não andou nenhuma página.
    Sai {'modalidades': [...], 'ordem': [...], 'sem_vez': [...], 'pedidos': n, 'publicacoes': n, 'erros': [...]}, com
    uma linha de JSON no log por modalidade em cada volta e uma linha da rodada no fim. O PNCP fora nos dias abertos de
    uma modalidade, sem nenhuma página lida, e a Lambda banco que recusa a gravação viram erro da rodada, e as outras
    modalidades continuam."""
    if MODALIDADE_DO_LACO in cfg.modalidades:
        raise RuntimeError(f"a modalidade {MODALIDADE_DO_LACO} (dispensa) é do laço de 15 minutos e não entra neste leitor")
    cfg = replace(cfg, avisa_compra_aberta=False)
    ordem = ordem_da_rodada(cfg.modalidades, agora)
    partida = cliente.pedidos
    resumos: dict[int, dict] = {}
    sem_vez: list[int] = []
    erros: list[str] = []

    def falta() -> int:
        return cfg.pedidos_rodada - (cliente.pedidos - partida)

    for modalidade in ordem:  # a primeira volta: os dias abertos
        teto = min(cfg.paginas_max, falta())
        if teto < 1 or not tem_tempo():
            sem_vez.append(modalidade)
            continue
        try:
            resumo = rodar_modalidade(replace(cfg, paginas_max=teto), modalidade, cliente, armazem, publicador, agora,
                                      tem_tempo, banco, parcial=True)
        except (pncp.FonteFora, compra.CompraNaoGravada) as erro:
            erros.append(f"modalidade {modalidade}: {erro}")
            registrar(json.dumps({"leitor": LEITOR_OUTRAS, "modalidade": modalidade, "erro": str(erro)},
                                 ensure_ascii=False))
            continue
        resumos[modalidade] = resumo
        registrar(json.dumps({"leitor": LEITOR_OUTRAS, **resumo}, ensure_ascii=False))

    for modalidade in ordem:  # a segunda volta: a conferência dos 30 dias, só de quem leu os dias abertos até o fim
        resumo = resumos.get(modalidade)
        teto = min(cfg.paginas_releitura, falta())
        if resumo is None or not resumo["fim"] or teto < 2 or not tem_tempo():
            continue
        try:
            releitura = reler_incompletos(cfg, modalidade, cliente, armazem, publicador, agora, tem_tempo, banco,
                                          replace(lista_de_compras(cfg, modalidade), paginas=teto, parcial=True),
                                          insistir=TENTATIVAS_A_MAIS)
        except compra.CompraNaoGravada as erro:
            releitura = {"erro": str(erro)}
            erros.append(f"modalidade {modalidade}: releitura: {erro}")
        resumo["releitura"] = releitura
        if releitura.get("falhas"):
            erros.append(f"modalidade {modalidade}: o barramento recusou {releitura['falhas']} eventos")
        registrar(json.dumps({"leitor": LEITOR_OUTRAS, "modalidade": modalidade, "releitura": releitura},
                             ensure_ascii=False))

    publicacoes = sum(r["publicacoes"] + int((r.get("releitura") or {}).get("publicacoes") or 0)
                      for r in resumos.values())
    resultado = {"modalidades": [resumos[m] for m in ordem if m in resumos], "ordem": ordem, "sem_vez": sem_vez,
                 "pedidos": cliente.pedidos - partida, "teto_de_pedidos": cfg.pedidos_rodada,
                 "publicacoes": publicacoes, "erros": erros}
    resumo_da_marca = getattr(banco, "resumo_da_marca", None)
    if resumo_da_marca is not None:
        resultado["marca"] = resumo_da_marca()  # a marca que falha entra contada aqui e não vira erro da rodada
    registrar(json.dumps({"leitor": LEITOR_OUTRAS,
                          "rodada": {campo: valor for campo, valor in resultado.items() if campo != "modalidades"}},
                         ensure_ascii=False))
    return resultado


@rodada.registrada("carga-mapa-leitor-pregao-concorrencia-inexigibilidade", _linhas_do_laco)
def handler_outras_modalidades(evento_aws: object = None, contexto: object = None) -> dict:
    """A entrada da Lambda do leitor de pregão, concorrência e inexigibilidade, chamada pelo relógio dele de hora em hora."""
    import boto3  # só existe na nuvem e na imagem

    cfg = config_do_ambiente()
    if not (cfg.balde and cfg.funcao_banco):
        raise RuntimeError("faltam as variaveis CARGA_BALDE e CARGA_FUNCAO_BANCO")
    margem = margem_ms(contexto)
    restante = getattr(contexto, "get_remaining_time_in_millis", None)

    def tem_tempo() -> bool:
        return True if restante is None else restante() > margem

    banco = publicacao.BancoLambda(boto3.client("lambda"), cfg.funcao_banco, marcar=cfg.grava_marca)
    armazem = arm.ArmazemS3(cfg.balde)
    with vez.do_leitor(armazem, LEITOR_OUTRAS, evento.agora_brasilia, limite_da_funcao_s(contexto),
                       intervalo_do_ambiente()):  # a vez do Portal, como no leitor de 15 minutos
        resultado = rodar_outras_modalidades(cfg, pncp.Cliente(), armazem, boto3.client("events"),
                                             evento.agora_brasilia(), tem_tempo, banco)
    if resultado["erros"]:
        print(json.dumps({"leitor": LEITOR_OUTRAS, "erros": resultado["erros"]}, ensure_ascii=False),
              file=sys.stderr, flush=True)
        raise rodada.com_contagens(RuntimeError("; ".join(resultado["erros"])), resultado)
    return resultado


# A reserva diária (09/12/2026). O estado dela fica no armazém, em estado/pncp_reserva_atualizacao_<modalidade>.json: o
# cursor de cada dia que ainda não fechou e a hora em que cada dia fechou, só dos últimos 7 dias. Antes a reserva relia o
# dia desde a primeira página a cada chamada, e o dia 08/12/2026 tinha mais páginas do que cabem em 900 s (51 lidas às
# 06:00 e 47 às 06:52, com o Portal a uns 16 s por página), então repetir a chamada nunca chegava ao fim da lista.
ROTA_RESERVA = "atualizacao"
DIAS_RETOMADA = 7  # o dia que não fechou é retomado sozinho enquanto está nesta janela, que termina em ontem
LOTE_RESERVA = 10  # páginas por lote: cada lote vai para o bruto e para o barramento e guarda o cursor antes do seguinte
LIMITE_RESERVA_S = 900  # o tempo da função na nuvem, que é por quanto tempo uma chamada segura a vez


def janela_da_reserva(agora: datetime) -> list[date]:
    """Os dias que a reserva lê e retoma, do mais velho para o mais novo. O último é ontem, o dia mais novo já fechado."""
    ontem = agora.date() - timedelta(days=1)
    return [ontem - timedelta(days=n) for n in range(DIAS_RETOMADA - 1, -1, -1)]


def pendentes_da_reserva(estado: dict, agora: datetime, pedido: str | None = None, hoje: bool = False) -> list[date]:
    """Os dias que esta chamada lê, do mais velho para o mais novo, para o dia que ficou para trás fechar antes de ontem.

    Sem pedido (a chamada do relógio), entram ontem e todo dia da janela a partir do primeiro que o estado conhece,
    menos os que já fecharam. O dia anterior ao primeiro que o estado conhece não entra, para a primeira chamada desta
    versão não reler a semana inteira. Com pedido, entra só o dia pedido, se ele ainda não fechou."""
    if hoje:  # a chamada da noite lê o dia de hoje até onde a lista está, e o dia só fecha na chamada da manhã seguinte
        return [agora.date()]
    janela = janela_da_reserva(agora)
    if pedido:
        data = datetime.strptime(pedido, "%Y%m%d").date()
        if data not in janela:
            raise ValueError(f"o dia {pedido} esta fora da janela da reserva, de {janela[0]:%Y%m%d} a {janela[-1]:%Y%m%d}")
        return [] if data.isoformat() in estado["fechados"] else [data]
    primeiro = min([*estado["cursores"], *estado["fechados"]], default=janela[-1].isoformat())
    return [data for data in janela if data.isoformat() >= primeiro and data.isoformat() not in estado["fechados"]]


def _ocupada(guardado: dict, agora: datetime) -> bool:
    """Outra chamada da reserva ainda está dentro do tempo dela. A marca vence sozinha quando a função morre."""
    ate = _momento(guardado.get("ocupada_ate")) if guardado.get("ocupada_ate") else None
    return ate is not None and agora < ate


def _reconciliar_dia(cfg: Config, modalidade: int, data: date, estado: dict, chave_e: str, cliente: pncp.Cliente,
                     armazem, publicador, agora: datetime, tem_tempo: Callable[[], bool],
                     registrar: Callable[[str], None], resumo: dict, banco=None, parcial_do_dia: bool = False,
                     pode_fechar: bool = True) -> dict:
    """Um dia da reserva: lê do cursor em diante, lote por lote, e devolve o resumo do dia.

    Quando o Portal cai no meio do lote, as páginas já lidas saem como lote parcial, e a página que falhou é tentada
    de novo até TENTATIVAS_A_MAIS vezes, com pausa de PAUSA_TENTATIVA_S segundos.
    Cada lote vai para o bruto, vira evento das compras ainda abertas e só depois guarda o cursor. A chamada que morre
    entre o evento e o cursor faz a seguinte repetir no máximo esse lote, e quem ouve descarta o repetido pela chave.
    Com banco (20/12/2026), o lote também vira linha da tabela publicacao, depois do evento e antes do cursor, pelo mesmo
    caminho do laço (publicacao.linhas e banco.gravar_publicacoes): a compra antiga que o órgão atualizou chega à tabela
    com a hora nova de atualização, e a cópia do piloto de compras leva essa hora ao leitor de documentos.
    A lista de uma página que já tinha compra e veio vazia não é erro (24/12/2026): o dia fecha quando duas chamadas
    seguidas a acham vazia. A lista de mais de uma página, ou com a página 1 cheia, que vem vazia continua sendo erro.
    Com pode_fechar falso (o Portal ainda não mostra compra de hoje, portal_mostra_hoje), o que a lista tem é lido e guardado,
    e o dia fica aberto, sem erro, para a chamada seguinte ler o que ainda vai aparecer."""
    iso, dia = data.isoformat(), data.strftime("%Y%m%d")
    campo = pncp.CAMPO_HORA[ROTA_RESERVA]
    comeco = int((estado["cursores"].get(iso) or {}).get("pagina") or 0)
    r = {"dia": dia, "da_pagina": comeco, "pagina": comeco, "total_paginas": None, "paginas": 0, "itens": 0,
         "abertas": 0, "eventos": 0, "falhas": 0, "publicacoes": 0, "fim": False, "erro": None}
    parou = None  # o motivo, quando quem parou a leitura foi o Portal, e não o tempo nem o teto de páginas
    falhou = 0  # quantas vezes seguidas a mesma página falhou
    try:
        # com menos de 2 páginas a leitura só repetiria a página do cursor, sem andar
        while cfg.paginas_max - resumo["paginas"] >= 2 and tem_tempo():
            try:
                lido = ler_novos(cliente, ROTA_RESERVA, dia, modalidade, estado["cursores"].get(iso), uf=cfg.uf,
                                 paginas_max=min(LOTE_RESERVA, cfg.paginas_max - resumo["paginas"]), tem_tempo=tem_tempo,
                                 parcial=True)
            except pncp.FonteFora:
                falhou += 1  # a página falhou sem a leitura andar
                if falhou > TENTATIVAS_A_MAIS or not tem_tempo():
                    raise
                _pausar(cliente, r)
                continue
            resumo["paginas"] += lido["paginas"]
            r["paginas"] += lido["paginas"]
            if lido["total"] is None:
                cursor = estado["cursores"][iso]
                if int(cursor.get("pagina") or 1) > 1 or len(cursor["vistos"]) >= pncp.TAMANHO_PAGINA:
                    # Mais de 50 compras não saem todas da lista de um dia em poucas horas: é o Portal que falhou. A página 1
                    # cheia também conta, porque a leitura pode ter parado nela com mais páginas na lista.
                    if tem_tempo():
                        parou = "o PNCP devolveu pagina vazia para um dia que tinha itens"
                    break  # sem tempo para olhar a página 1: a chamada seguinte continua daqui
                # A lista de uma página esvaziou (24/12/2026). A compra atualizada de novo passa para a lista do dia novo, e a
                # que muda de modalidade passa para a lista da outra. As duas são lidas lá, e aqui não falta nada.
                r["esvaziou"], r["total_paginas"] = True, 0
                if parcial_do_dia:
                    r["fim"] = True  # hoje: o cursor fica, e a chamada seguinte continua dele
                elif cursor.get("vazia_em") and pode_fechar:
                    estado["cursores"].pop(iso)
                    estado["fechados"][iso] = agora.isoformat(timespec="seconds")
                    r["fim"] = True
                else:
                    # O dia só fecha quando outra chamada também achar a lista vazia, para uma resposta vazia por engano não
                    # fechar o dia com compra por ler.
                    estado["cursores"][iso] = {"vazia_em": agora.isoformat(timespec="seconds"), **cursor}
                break
            lote = {"itens": len(lido["novos"]), "abertas": 0, "eventos": 0, "falhas": 0}
            if lido["novos"]:
                pacote = {"lido_em": agora.isoformat(timespec="seconds"), "rota": "atualizacao_dia", "dia": dia,
                          "modalidade": modalidade, "itens": lido["novos"]}
                # O nome do arquivo leva a hora da chamada e a página do cursor. Um segundo a mais por lote impede que
                # dois lotes da mesma chamada que terminam na mesma página gravem um por cima do outro.
                nome = arm.chave_bruta("atualizacao_dia", dia, modalidade, agora + timedelta(seconds=resumo["lotes"]),
                                       lido["cursor"]["pagina"])
                armazem.gravar(nome, json.dumps(pacote, ensure_ascii=False).encode("utf-8"))
                entradas = evento.entradas(lido["novos"], cfg.barramento, agora, campo)
                if entradas and modalidade != MODALIDADE_DO_LACO:
                    # Decisão 50 (21/12/2026): a reserva lê também as outras modalidades de Contagem, e elas só gravam a
                    # publicacao. O evento compra.aberta é só da dispensa, como no leitor das outras modalidades, e a
                    # compra que não vira evento também não entra na conta de abertas.
                    entradas = []
                if entradas:
                    publicado = evento.publicar(publicador, entradas)
                    lote.update(abertas=len(entradas), eventos=publicado["enviados"], falhas=publicado["falhas"])
                if banco is not None:
                    lote["publicacoes"] = banco.gravar_publicacoes(publicacao.linhas(lido["novos"], campo))
            for conta in ("itens", "abertas", "eventos", "falhas"):
                r[conta] += lote[conta]
                resumo[conta] += lote[conta]
            r["publicacoes"] += lote.get("publicacoes", 0)
            resumo["publicacoes"] += lote.get("publicacoes", 0)
            anterior = r["pagina"]
            r["pagina"] = int(lido["cursor"].get("pagina") or 0)
            r["total_paginas"] = -(-lido["total"] // pncp.TAMANHO_PAGINA)
            if lido["fim"] and parcial_do_dia:
                estado["cursores"][iso] = lido["cursor"]  # hoje: o dia não fecha, a chamada da manhã continua deste cursor
                r["fim"] = True
            elif lido["fim"] and not pode_fechar:
                estado["cursores"][iso], r["espera_o_portal"] = lido["cursor"], True
            elif lido["fim"]:
                estado["cursores"].pop(iso, None)
                estado["fechados"][iso] = agora.isoformat(timespec="seconds")
                r["fim"] = True
            else:
                estado["cursores"][iso] = lido["cursor"]
            arm.gravar_json(armazem, chave_e, estado)
            resumo["lotes"] += 1
            registrar(json.dumps({"reconciliacao": "pncp", "lote": resumo["lotes"], "dia": dia, "modalidade": modalidade,
                                  "da_pagina": anterior, "pagina": r["pagina"], "total_paginas": r["total_paginas"],
                                  **lote, **({"erro": lido["erro"]} if lido["erro"] else {})}, ensure_ascii=False))
            if lido["fim"]:
                break
            if lido["erro"]:
                # O Portal caiu depois de o lote andar. O que foi lido já virou evento e cursor, e a página que falhou
                # ganha as tentativas a mais.
                falhou = 1
                if falhou > TENTATIVAS_A_MAIS or not tem_tempo():
                    raise pncp.FonteFora(lido["erro"])
                _pausar(cliente, r)
                continue
            falhou = 0
            if not lido["novos"] and r["pagina"] <= anterior:
                if tem_tempo():
                    parou = "o PNCP nao entregou pagina nova"
                break  # sem tempo para a página seguinte: a chamada seguinte continua daqui
    except pncp.FonteFora as erro:
        parou = str(erro)  # o Portal não entregou a página depois das tentativas, e o que foi lido já tem cursor
    r["erro"] = parou
    if not r["fim"]:
        resumo["faltam"].append({"dia": dia, "pagina": r["pagina"], "total_paginas": r["total_paginas"]})
        if parou and not r["itens"] and r["pagina"] <= comeco:
            resumo["sem_avanco"].append(dia)
    return r


def _reconciliar_modalidade(cfg: Config, modalidade: int, cliente: pncp.Cliente, armazem, publicador, agora: datetime,
                            pedido: str | None, tem_tempo: Callable[[], bool], registrar: Callable[[str], None],
                            limite_s: int, banco=None, hoje: bool = False,
                            mostra_hoje: Callable[[], bool] = lambda: True) -> dict:
    chave_e = arm.chave_reserva(ROTA_RESERVA, modalidade)
    guardado = arm.ler_json(armazem, chave_e) or {}
    # O dia de hoje fica na lista do que se guarda: a chamada da noite deixa nele o cursor que a da manhã continua.
    isos = {data.isoformat() for data in janela_da_reserva(agora)} | {agora.date().isoformat()}
    estado = {parte: {iso: valor for iso, valor in (guardado.get(parte) or {}).items() if iso in isos}
              for parte in ("cursores", "fechados")}
    resumo = {"reconciliacao": "pncp", "modalidade": modalidade, "dias": [], "lotes": 0, "paginas": 0, "itens": 0,
              "abertas": 0, "eventos": 0, "falhas": 0, "publicacoes": 0, "faltam": [], "sem_avanco": [],
              # o dia que saiu da janela sem fechar: o cursor dele é apagado e a leitura dele não volta sozinha
              "abandonados": sorted(set(guardado.get("cursores") or {}) - isos), "fim": False}

    def fecha(**extra: object) -> dict:
        resumo.update(extra)
        registrar(json.dumps(resumo, ensure_ascii=False))
        return resumo

    if _ocupada(guardado, agora):
        return fecha(ocupada_ate=guardado["ocupada_ate"])
    pendentes = pendentes_da_reserva(estado, agora, pedido, hoje)
    if not pendentes:
        if estado != guardado:
            arm.gravar_json(armazem, chave_e, estado)
        return fecha(nada_a_fazer=True, fim=True)
    estado["ocupada_ate"] = (agora + timedelta(seconds=limite_s)).isoformat(timespec="seconds")
    arm.gravar_json(armazem, chave_e, estado)
    try:
        pode_fechar = hoje or mostra_hoje()  # perguntado antes da leitura, porque a compra pode aparecer durante ela
        for data in pendentes:
            resumo["dias"].append(_reconciliar_dia(cfg, modalidade, data, estado, chave_e, cliente, armazem, publicador,
                                                   agora, tem_tempo, registrar, resumo, banco, parcial_do_dia=hoje,
                                                   pode_fechar=pode_fechar))
    finally:
        estado.pop("ocupada_ate", None)
        arm.gravar_json(armazem, chave_e, estado)
    return fecha(fim=not resumo["faltam"])


def portal_mostra_hoje(cliente: pncp.Cliente, agora: datetime) -> Callable[[], bool]:
    """Diz se o Portal já mostra dispensa atualizada hoje, com um pedido só por chamada, e a queda dele conta como não.

    O Portal mostra as atualizações em ordem de hora e com atraso, o mesmo nas 13 modalidades. Em 23/12/2026, às 22:20, todas
    iam só até as 10:20, e nas madrugadas de atraso grande o fim da véspera chegou perto das 05:08. Sem compra de hoje na
    lista, a véspera pode não estar inteira, e o dia que fecha antes da hora perde o que falta sem nenhum erro."""
    resposta: list[bool] = []

    def mostra() -> bool:
        if not resposta:
            try:
                resposta.append(bool(cliente.pagina(ROTA_RESERVA, agora.strftime("%Y%m%d"), MODALIDADE_DO_LACO, 1).itens))
            except pncp.FonteFora:
                resposta.append(False)
        return resposta[0]

    return mostra


def reconciliar(cfg: Config, cliente: pncp.Cliente, armazem, publicador, agora: datetime, dia: str | None = None,
                tem_tempo: Callable[[], bool] = lambda: True, registrar: Callable[[str], None] = print,
                limite_s: int = LIMITE_RESERVA_S, banco=None, hoje: bool = False,
                mostra_hoje: Callable[[], bool] = lambda: True) -> dict:
    """A reserva diária: relê pela rota atualizacao os dias fechados que ainda não leu até o fim e guarda tudo no bruto.

    Entra o estado da reserva (o cursor de cada dia que não fechou e os dias já fechados dos últimos 7 dias) e, quando
    alguém chama à mão, o dia AAAAMMDD. Sem dia, a chamada lê os dias que ficaram para trás e depois o dia de ontem.
    Cada dia é lido do cursor em diante, em lotes de LOTE_RESERVA páginas. O lote vai para o bruto, a compra que ainda
    aceita proposta vira evento de novo (quem ouve descarta a repetida pela chave) e o cursor é guardado. O tempo da
    função e o teto de páginas param a leitura, e a chamada seguinte continua da página do cursor, sem voltar à
    primeira e sem repetir o evento do que já foi lido. O Portal fora num dia não impede a leitura do dia seguinte.
    A chamada que chega enquanto outra ainda está no tempo dela (ocupada_ate) sai sem ler nada.
    O dia só fecha quando mostra_hoje diz que o Portal já passou dele. A entrada da nuvem passa portal_mostra_hoje, e sem ela
    o dia fecha na primeira leitura completa.
    Sai uma linha de log por lote e o resumo por modalidade: os dias lidos, as páginas, os eventos, o que falta em cada
    dia (faltam) e os dias em que o Portal não deixou a leitura andar nada (sem_avanco)."""
    resumos = []
    for modalidade in cfg.modalidades:
        try:
            resumos.append(_reconciliar_modalidade(cfg, modalidade, cliente, armazem, publicador, agora, dia, tem_tempo, registrar,
                                                   limite_s, banco, hoje, mostra_hoje))
        except compra.CompraNaoGravada as erro:
            # A gravação que a Lambda banco recusou (PublicacaoNaoGravada) derruba só esta modalidade (21/12/2026). O cursor
            # dela não andou, a chamada seguinte tenta o mesmo lote, e as modalidades seguintes seguem nesta chamada.
            falha = {"reconciliacao": "pncp", "modalidade": modalidade, "dias": [], "lotes": 0, "paginas": 0, "itens": 0,
                     "abertas": 0, "eventos": 0, "falhas": 0, "publicacoes": 0, "faltam": [], "sem_avanco": [], "abandonados": [],
                     "fim": False, "erro_de_gravacao": str(erro)[:300]}
            registrar(json.dumps(falha, ensure_ascii=False))
            resumos.append(falha)
    return {"modalidades": resumos, "pedidos": cliente.pedidos}


def falha_da_reserva(resultado: dict) -> str | None:
    """O texto do erro da chamada, ou None. Avançar sem fechar o dia não é erro: a chamada seguinte do relógio continua.

    Vira erro o dia em que a leitura tentou e não andou nada (o Portal fora ou sem página nova) e o evento que o
    barramento recusou. A lista de uma página que esvaziou não é erro (_reconciliar_dia)."""
    partes: list[str] = []
    for resumo in resultado["modalidades"]:
        if resumo.get("sem_avanco"):
            motivos = ". ".join(f"{d['dia']}: {d['erro']}" for d in resumo["dias"] if d["dia"] in resumo["sem_avanco"])
            partes.append(f"reserva sem avanco na modalidade {resumo['modalidade']}: {motivos}")
        if resumo.get("falhas"):
            partes.append(f"modalidade {resumo['modalidade']}: o barramento recusou {resumo['falhas']} eventos")
        if resumo.get("erro_de_gravacao"):
            partes.append(f"modalidade {resumo['modalidade']}: a gravacao na publicacao foi recusada: {resumo['erro_de_gravacao']}")
    return "; ".join(partes) or None


def _linhas_da_reserva(resultado: dict) -> tuple[int, int]:
    return (sum(rodada.soma(m, "itens") for m in resultado["modalidades"]),
            sum(rodada.soma(m, "publicacoes") for m in resultado["modalidades"]))


def _programa_da_reserva(evento_aws: object) -> str:
    """A chamada que lê o dia de hoje (as 4 da tarde e da noite) grava a rodada com nome próprio. Com um nome só, a chamada da manhã que
    começava atrasada contava como se fosse da noite, e a conferência dos programas agendados não via a noite que falhou (24/12/2026)."""
    hoje = isinstance(evento_aws, dict) and bool(evento_aws.get("hoje"))
    return "carga-mapa-reserva-pncp hoje" if hoje else "carga-mapa-reserva-pncp"


@rodada.registrada(_programa_da_reserva, _linhas_da_reserva)
def handler_reconciliacao(evento_aws: object = None, contexto: object = None) -> dict:
    """A entrada da Lambda da reserva diária, chamada pela varredura diária das 06:00 e pelo relógio da reserva.

    Sem dia no pedido, lê os dias que ficaram para trás e o dia de ontem. Com {"dia": "AAAAMMDD"}, lê só esse dia, e
    {"paginas": n} troca o teto de páginas da chamada. Com {"hoje": true} (as chamadas da noite, 21/12/2026), lê o dia de hoje
    até onde a lista está e guarda o cursor sem fechar o dia: a compra atualizada à tarde chega à publicacao antes da cópia
    das 23:50, e a chamada da manhã seguinte continua do mesmo cursor e fecha o dia. A função nunca chama a si mesma: quem
    repete é o relógio."""
    import boto3  # só existe na nuvem e na imagem

    pedido = evento_aws if isinstance(evento_aws, dict) else {}
    paginas = pedido.get("paginas") or os.environ.get("CARGA_PAGINAS_MAX_DIA", "250")
    cfg = replace(config_do_ambiente(), paginas_max=int(paginas))
    agora = evento.agora_brasilia()
    dia = str(pedido["dia"]) if pedido.get("dia") else None
    margem = margem_ms(contexto)
    restante = getattr(contexto, "get_remaining_time_in_millis", None)
    limite_s = LIMITE_RESERVA_S if restante is None else restante() // 1000

    def tem_tempo() -> bool:
        return True if restante is None else restante() > margem

    # Com CARGA_FUNCAO_BANCO e CARGA_GRAVA_PUBLICACAO, a reserva grava na publicacao o que lê (20/12/2026).
    banco = (publicacao.BancoLambda(boto3.client("lambda"), cfg.funcao_banco, marcar=cfg.grava_marca)
             if cfg.funcao_banco and cfg.grava_publicacao else None)
    cliente = pncp.Cliente()
    resultado = reconciliar(cfg, cliente, arm.ArmazemS3(cfg.balde), boto3.client("events"), agora, dia, tem_tempo,
                            limite_s=limite_s, banco=banco, hoje=bool(pedido.get("hoje")),
                            mostra_hoje=portal_mostra_hoje(cliente, agora))
    falha = falha_da_reserva(resultado)
    if falha:
        raise rodada.com_contagens(RuntimeError(falha), resultado)
    return resultado


def main(argv: list[str] | None = None) -> int:
    """Rodada local de leitura, sem AWS: python3 -m carga_mapa.laco <pasta> [paginas_max]. Lê o PNCP de verdade,
    guarda o bruto e o cursor na pasta e mostra os eventos que sairiam, sem mandar nada a lugar nenhum.
    Com CARGA_GRAVA_PUBLICACAO=1 no ambiente, a rodada local também monta as publicações e a releitura, em memória."""
    argumentos = sys.argv[1:] if argv is None else argv
    if not argumentos:
        print("uso: python3 -m carga_mapa.laco <pasta de saida> [paginas_max]", file=sys.stderr)
        return 2
    cfg = config_do_ambiente({**os.environ, "CARGA_PAGINAS_MAX": argumentos[1] if len(argumentos) > 1 else "3"})
    publicador = evento.PublicadorMemoria()
    banco = publicacao.BancoMemoria() if cfg.grava_publicacao else None
    resultado = rodar(cfg, pncp.Cliente(), arm.ArmazemPasta(argumentos[0]), publicador, evento.agora_brasilia(),
                      banco=banco, cliente_contratos=pncp.cliente_contratos())
    contratos = [p for p in banco.publicacoes.values() if p["etapa"] == publicacao.ETAPA_CONTRATO] if banco else []
    print(json.dumps({"pedidos": resultado["pedidos"], "erros": resultado["erros"],
                      "eventos_que_sairiam": len(publicador.entradas),
                      "publicacoes_que_seriam_gravadas": len(banco.publicacoes) if banco else 0,
                      "contratos_que_seriam_gravados": len(contratos)}, ensure_ascii=False))
    return 1 if resultado["erros"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
