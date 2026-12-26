"""Os pagamentos da prefeitura por credor, e o órgão público que só recebe dinheiro dela (18/12/2026, migração 0012).

Critério do Ramon, 18/12/2026: "entra todo e qualquer dinheiro que tenha sido transitado na prefeitura." E antes: "se o dinheiro sai da
prefeitura para um órgão e existe qualquer arquivo, processo ou contrato que mencione isso, deve estar no sistema. Sem falta."
A leitura das compras só vê quem compra. Este módulo vê quem RECEBE: o convênio, o repasse, a cessão, o rateio e o pagamento.

Fonte: o portal Contas Públicas da prefeitura, relatório "Pagamento de despesa" (a "Ordem Cronológica de Pagamentos"), que a prefeitura
atualiza todo dia e que o robô lê inteiro uma vez por dia. O portal é um formulário Livewire (o mesmo que uma pessoa preenche): o robô abre a página,
preenche ano, datas e grupo de unidade gestora, pesquisa e pede "Exportar para CSV", com 3 s entre pedidos e a identificação honesta
`carga-mapa/1.0`. O robots.txt do portal não proíbe nada. Se o portal recusar (403, 429, captcha, página de desafio), a leitura para na
hora e não tenta outro caminho. O mês recusado segue a regra comum (25/12/2026, carga_mapa/recusa_do_portal.py): no dia seguinte ele é o
último, e na segunda recusa vai para a lista visível e o outro mês é lido. Se ele não responder (erro 5xx, tempo esgotado ou conexão caída), o mês é pedido de novo até
TENTATIVAS vezes, com ESPERAS_S de pausa, e o mês que não veio não impede a leitura do seguinte (23/12/2026: das 05:00 de 19 a 23/12
cada rodada parou no primeiro mês que falhou, sem dizer o motivo). Se nem assim ele responder, o relógio tenta de novo às 7, às 9 e às 11 horas
(26/12/2026, contato/lambdas/compras_leitor.py): de 24 a 26/12 o portal respondeu 500 às 05:00 e voltou de manhã. O CSV traz o NOME do credor e não o CNPJ, por isso a ligação ao órgão é por nome (ver `ligar`).
Entrada: o mês (ano e mês), o grupo de unidade gestora (GRUPO_UG, o do Poder Executivo mais a Câmara: 1, "MUNICIPIO") e, na ligação, o banco do piloto.
O que acontece:
1- ler_mes baixa o CSV do mês e devolve uma linha por pagamento (credor, número da NAP, tipo, data, valor líquido, liberação). O portal às
   vezes mistura no arquivo linhas de outra pesquisa (em 18/12/2026 o de agosto de 2025 trouxe um pagamento de agosto de 2026, e em
   23/12/2026 o de abril e o de outubro de 2026 gravaram valor a mais). Por isso `conferir` compara o arquivo com o total que o portal
   mostra na tela, recusa o mês que traz linha de outro mês (so_do_mes) e conta uma vez só o pagamento repetido (sem_repetidas). O mês
   recusado é pedido de novo. Se continuar misturado, nada dele é gravado, o banco fica com a leitura anterior e a rodada levanta erro.
   A linha sem data de liberação com mais de um mês de atraso fica fora da soma, e a rodada levanta erro com a NAP dela (Decisão 170).
2- agregar soma por credor (pagamentos, valor em centavos, até 3 números de NAP) e guarda só o credor com cara de órgão público
   (e_orgao_publico). Empresa privada e pessoa física ficam fora, como o critério pede.
3- gravar escreve uma linha por (ano, mês, credor) em pagamento_a_credor. Repetir o mês não duplica.
4- ligar tenta casar cada credor público com um CNPJ que o banco já conhece pelo nome (orgao_do_cliente e as compras de fora da
   lista). Só o nome IGUAL (mesmas palavras, mesma esfera Estado, Município ou União, um CNPJ só) liga o pagamento ao CNPJ. Desde
   19/12/2026 o CNPJ que ainda não estava na tabela entra em 'duvida', com o pagamento como prova, e não em 'incluido' (Ramon,
   19/12/2026: "órgão novo fica em dúvida e o vetor fica pra depois"). Só uma pessoa, pelo decidir de contato/orgaos_do_cliente.py,
   leva a dúvida para 'incluido' ou 'excecao'. A dúvida nova já nasce com a confirmação do setor pendente para o dia da implantação
   (migração 0033, orgaos_do_cliente.CONFIRMACAO_DA_DUVIDA). Quem já estava incluído ou em dúvida ganha o pagamento na prova e fica
   onde estava.
   Nome parecido, nome sem CNPJ e nome com dois CNPJs ficam em credor_publico_sem_cnpj, com o CNPJ candidato escrito, na lista
   de dúvidas com nome, quantidade e valor, e nunca somem nem entram sozinhos.
Saída: contagens e a lista dos órgãos ligados e dos credores sem CNPJ."""
from __future__ import annotations

import base64
import csv
import datetime as dt
import html
import http.cookiejar
import io
import json
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from contato import db, orgaos_do_cliente, recusas_no_banco
from contato.cpf_no_texto import sem_cpf

AGENTE = "carga-mapa/1.0"
PORTAL = "https://contaspublicas.contagem.mg.gov.br"
GRUPO_UG = "1"  # "MUNICIPIO": o portal soma a Prefeitura e a Câmara (o 81, Poder Executivo, dá o mesmo arquivo do 1)
PAUSA_S = 3.0
TEMPO_DO_PEDIDO_S = 90
MAXIMO_DE_NAPS = 3
RELATORIO = "/relatorio/pagamentosDespesas"
MARCA_DO_COMPONENTE = "anoPagementoDespesa"  # o nome que o portal deu à propriedade (com o erro de grafia dele)
COLUNAS = ("Nome do credor", "Número da NAP / Liquidação", "Tipo de NAP", "Data da NAP / Liquidação", "Valor líquido", "Data da liberação")
LIMITE_DE_CREDORES_SEM_CNPJ = 200
LINHAS_POR_PAGINA = 10  # com até uma página o portal pode não escrever o total
# Decisão 170 do Ramon, 23/12/2026 ("170 sim"): a linha sem data de liberação cuja NAP é de mais de um mês antes do mês pedido fica fora da
# soma, e a NAP dela sai escrita no alarme. O resto do mês é gravado. Com False, ela volta a entrar na soma.
RECUSAR_SEM_LIBERACAO_ANTIGA = True
MAXIMO_DE_RECUSADAS_NO_ALARME = 20

# O que faz um credor parecer órgão público. A lista é deliberadamente larga, porque o critério é "sem falta", e quem sobra sem CNPJ
# fica na dúvida para uma pessoa conferir, nunca é jogado fora. Empresa com "ADMINISTRACAO" ou "FUNDO DE INVESTIMENTO" não entra.
_PUBLICO = re.compile(
    r"\b(MUNICIPIO|PREFEITURA|CAMARA|SECRETARIA|MINISTERIO|ESTADO|UNIAO|GOVERNO|TRIBUNAL|DEFENSORIA|PROCURADORIA|"
    r"POLICIA|BOMBEIRO|AUTARQUIA|INSTITUTO (NACIONAL|DE PREVIDENCIA|MINEIRO|DE METROLOGIA|ESTADUAL)|"
    r"FUNDO (NACIONAL|ESTADUAL|FINANCEIRO|PREVIDENCIARIO|DE PREVIDENCIA)|FUNDACAO (ESTADUAL|NACIONAL|DE ENSINO)|CONSORCIO INTERMUNICIPAL|"
    r"IPREVICON|PREVICON|CONPREVI|FINPREVI|INSS|IPSEMG|PRODEMGE|CEASA|CENTRAIS DE ABASTECIMENTO|EMATER|EPAMIG|JUNTA COMERCIAL|"
    r"CONSELHO (NACIONAL|REGIONAL|REG)|RECEITA FEDERAL|SERPRO|CODEMIG|CODEMGE|MGS|DETRAN|DNIT|FNDE|FNAS|FEAS|ICISMEP|CIAS|"
    r"AGENCIA (NACIONAL|DE DESENVOLVIMENTO)|TRANSCON|PARC-AUTARQUIA)\b")
_NAO_PUBLICO = re.compile(r"\b(FUNDO DE INVESTIMENTO|FII|ADMINISTRADORA|ADMINISTRACAO DE IMOVEIS|ADVOGADOS|LTDA|EIRELI|EPP|S/A LTDA)\b")
_PALAVRAS_VAZIAS = frozenset({"DE", "DO", "DA", "DOS", "DAS", "E", "S", "A", "SA", "S/A", "-"})
# A esfera do nome: "Secretaria de Estado de Saúde" (E) não é "Secretaria Municipal de Saúde de Contagem" (M), mesmo com as outras palavras iguais.
_ESFERAS = {"ESTADO": "E", "ESTADUAL": "E", "MUNICIPAL": "M", "MUNICIPIO": "M", "FEDERAL": "F", "NACIONAL": "F", "UNIAO": "F"}

class PagamentosInvalidos(ValueError):
    """O CSV ou o pedido não tem o formato combinado."""


class PortalRecusou(RuntimeError):
    """O portal respondeu com recusa, desafio ou erro. A leitura para na hora e não tenta outro caminho. do_robo diz que ele falou do robô (429 ou desafio)."""

    def __init__(self, mensagem: str, do_robo: bool = False) -> None:
        super().__init__(mensagem)
        self.do_robo = do_robo


class PortalForaDoAr(PortalRecusou):
    """O portal não respondeu ou respondeu 5xx: não é recusa, e pedir de novo mais tarde é permitido."""


class MesMisturado(RuntimeError):
    """O arquivo do mês traz linha de outro mês, ou não fecha com o total do portal. O mês não é gravado e pode ser pedido de novo."""


def sem_acento(texto: str) -> str:
    troca = str.maketrans("áàâãäéèêëíìîïóòôõöúùûüçÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇ", "aaaaaeeeeiiiiooooouuuucAAAAAEEEEIIIIOOOOOUUUUC")
    return texto.translate(troca)


def normalizar(nome: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9/ ]", " ", sem_acento(nome).upper())).strip()


def e_orgao_publico(nome: str) -> bool:
    n = normalizar(nome)
    return bool(_PUBLICO.search(n)) and not _NAO_PUBLICO.search(n)


def _palavras(nome: str) -> tuple[frozenset[str], frozenset[str]]:
    """O nome em duas partes: as palavras que dizem qual órgão é (o núcleo) e a esfera (E, M ou F) que o nome declara."""
    todas = [p for p in normalizar(nome).split() if p not in _PALAVRAS_VAZIAS and len(p) > 1]
    return frozenset(p for p in todas if p not in _ESFERAS), frozenset(_ESFERAS[p] for p in todas if p in _ESFERAS)


def comparar_nomes(credor: str, orgao: str) -> str | None:
    """'igual': o mesmo núcleo de palavras e nenhuma esfera contra a outra. Só 'igual' entra sozinho. 'parecido' (um nome dentro do outro,
    ou 70% das palavras) vai para a dúvida com o CNPJ candidato escrito, porque "SECRETARIA DE ESTADO DA FAZENDA" dentro de "Secretaria de
    Estado de Fazenda de Minas Gerais" pode ser outro estado. Esfera contra esfera (Estado contra Município) nunca casa, nem parecido."""
    (a, ea), (b, eb) = _palavras(credor), _palavras(orgao)
    if len(a) + len(ea) < 2 or len(b) + len(eb) < 2 or not a or not b or (ea and eb and not (ea & eb)):
        return None
    if a == b:
        return "igual"
    if a <= b or b <= a or len(a & b) / len(a | b) >= 0.7:
        return "parecido"
    return None


def nomes_casam(credor: str, orgao: str) -> bool:
    """O mesmo órgão escrito de dois jeitos (só o casamento 'igual', o único que entra sozinho).
    "POLÍCIA MILITAR DE MINAS GERAIS" casa com "POLICIA MILITAR DO ESTADO DE MINAS GERAIS"."""
    return comparar_nomes(credor, orgao) == "igual"


def _centavos(texto: str) -> int:
    limpo = texto.replace("R$", "").replace(".", "").replace(",", ".").strip()
    try:
        return round(float(limpo) * 100)
    except ValueError:
        raise PagamentosInvalidos(f"valor que nao e dinheiro: {texto!r}") from None


def ler_csv(texto: str) -> list[dict]:
    """Uma linha por pagamento. Exige as colunas do portal: se o portal mudar o CSV, a leitura para em vez de gravar errado."""
    leitor = csv.DictReader(io.StringIO(texto.lstrip("\ufeff")))
    faltam = [c for c in COLUNAS if c not in (leitor.fieldnames or [])]
    if faltam:
        raise PagamentosInvalidos(f"o CSV do portal mudou, faltam as colunas {faltam}")
    return [{"credor": (r["Nome do credor"] or "").strip(), "nap": (r["Número da NAP / Liquidação"] or "").strip(),
             "tipo": (r["Tipo de NAP"] or "").strip(), "data": (r["Data da NAP / Liquidação"] or "").strip(),
             "liberacao": (r["Data da liberação"] or "").strip(), "centavos": _centavos(r["Valor líquido"] or "0")} for r in leitor if (r["Nome do credor"] or "").strip()]


def _mes_da_data(data: str) -> tuple[int, int] | None:
    achou = re.fullmatch(r"\d{2}/(\d{2})/(\d{4})", data)
    return (int(achou.group(2)), int(achou.group(1))) if achou else None


def _sem_liberacao_antiga(linha: Mapping[str, Any], ano: int, mes: int) -> bool:
    """A linha sem data de liberação com a NAP de mais de um mês antes do mês pedido (para abril, a NAP de fevereiro ou de antes)."""
    da_nap = _mes_da_data(linha["data"])
    return _mes_da_data(linha["liberacao"]) is None and da_nap is not None and (ano * 12 + mes) - (da_nap[0] * 12 + da_nap[1]) > 1


def so_do_mes(linhas: Sequence[Mapping[str, Any]], ano: int, mes: int) -> list[Mapping[str, Any]]:
    """As linhas do mês pedido. O portal escolhe pelo dia da liberação, então a linha liberada em outro mês é mistura dele e sai. A
    linha ainda sem liberação fica, a não ser que a NAP seja de um mês depois do pedido."""
    ficam = []
    for l in linhas:
        liberada, da_nap = _mes_da_data(l["liberacao"]), _mes_da_data(l["data"])
        if liberada == (ano, mes) or (liberada is None and (da_nap is None or da_nap <= (ano, mes))):
            ficam.append(l)
    return ficam


def sem_repetidas(linhas: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Cada pagamento uma vez só. O pagamento é o credor, o número da NAP e o ano dela (o número recomeça todo ano). O mesmo pagamento com
    dois valores não é repetição: não dá para saber qual vale, e o mês é recusado."""
    vistos: dict[tuple, int] = {}
    ficam = []
    for l in linhas:
        chave = (l["credor"], l["nap"], l["data"][-4:])
        if chave not in vistos:
            vistos[chave] = l["centavos"]
            ficam.append(l)
        elif vistos[chave] != l["centavos"]:
            raise MesMisturado(f"a NAP {l['nap']} de {l['data'][-4:]} veio duas vezes com valores diferentes")
    return ficam


def conferir(texto: str, ano: int, mes: int) -> dict:
    """O arquivo do mês pronto para somar: as linhas sem repetição e as contagens. Com linha de outro mês, levanta MesMisturado."""
    lidas = ler_csv(texto) if texto else []
    do_mes = so_do_mes(lidas, ano, mes)
    if len(do_mes) != len(lidas):
        raise MesMisturado(f"o arquivo do portal trouxe {len(lidas) - len(do_mes)} linha(s) que nao sao do mes, entre {len(lidas)}")
    unicas = sem_repetidas(do_mes)
    recusadas = [l for l in unicas if RECUSAR_SEM_LIBERACAO_ANTIGA and _sem_liberacao_antiga(l, ano, mes)]
    return {"linhas": [l for l in unicas if l not in recusadas] if recusadas else unicas, "repetidas": len(do_mes) - len(unicas),
            "recusadas": recusadas}


def conferir_total(pagina: str, texto: str) -> None:
    """Compara as linhas do arquivo com o "Mostrando 1 até 10 de 3163 resultados" da mesma pesquisa. Fecha com as linhas como vieram ou
    já sem as repetidas. O portal não mostra soma em reais, só a quantidade."""
    achou = re.search(r"\bde ([\d.]+) resultados", re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", pagina))))
    no_arquivo = sum(1 for l in csv.reader(io.StringIO(texto)) if l) - 1
    if achou is None:
        if no_arquivo > LINHAS_POR_PAGINA:
            raise PortalRecusou("a pagina do relatorio mudou: sem o total de resultados para conferir o arquivo")
        return
    total = int(achou.group(1).replace(".", ""))
    if total != no_arquivo and total != len(sem_repetidas(ler_csv(texto))):
        raise MesMisturado(f"o portal mostra {total} resultados e o arquivo trouxe {no_arquivo} linhas")


def agregar(linhas: Sequence[Mapping[str, Any]], ano: int, mes: int) -> list[dict]:
    """Soma por credor público. Pagamento de valor zero conta como pagamento (a NAP existe) e soma 0."""
    por_credor: dict[str, dict] = {}
    for l in linhas:
        if not e_orgao_publico(l["credor"]):
            continue
        a = por_credor.setdefault(l["credor"], {"ano": ano, "mes": mes, "credor": l["credor"], "pagamentos": 0, "centavos": 0, "naps": []})
        a["pagamentos"] += 1
        a["centavos"] += l["centavos"]
        if len(a["naps"]) < MAXIMO_DE_NAPS and l["nap"] not in a["naps"]:
            a["naps"].append(l["nap"])
    return [{**a, "naps": ",".join(a["naps"])} for a in sorted(por_credor.values(), key=lambda x: x["credor"])]


# ---------- o portal ----------

class Portal:
    """O cliente do formulário Livewire do portal. `abrir` é trocável nos testes (respostas gravadas, nenhuma chamada à rede)."""

    def __init__(self, base: str, grupo_ug: str, *, abrir: Callable[[urllib.request.Request], bytes] | None = None,
                 dormir: Callable[[float], None] = time.sleep) -> None:
        self.base = base.rstrip("/")
        self.grupo_ug = str(grupo_ug)
        self.dormir = dormir
        self._abrir = abrir or self._abrir_de_verdade
        self._cookies = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self._cookies))

    def _abrir_de_verdade(self, pedido: urllib.request.Request) -> bytes:
        try:
            return self._opener.open(pedido, timeout=TEMPO_DO_PEDIDO_S).read()
        except urllib.error.HTTPError as erro:
            falha = PortalForaDoAr if erro.code >= 500 else PortalRecusou
            raise falha(f"o portal respondeu {erro.code} a {pedido.full_url.rsplit('/', 1)[-1]}", erro.code == 429) from None
        except (urllib.error.URLError, TimeoutError, OSError) as erro:
            raise PortalForaDoAr(f"o portal nao respondeu ({type(erro).__name__})") from None

    def _post(self, csrf: str, componente: dict) -> dict:
        corpo = json.dumps({"_token": csrf, "components": [componente]}).encode()
        pedido = urllib.request.Request(self.base + "/livewire/update", data=corpo, headers={
            "User-Agent": AGENTE, "Content-Type": "application/json", "X-Livewire": "", "X-CSRF-TOKEN": csrf, "Accept": "application/json"})
        try:
            return json.loads(self._abrir(pedido))["components"][0]
        except (ValueError, KeyError, IndexError):
            raise PortalRecusou("o portal devolveu algo que nao e a resposta do formulario") from None

    def _abrir_a_pagina(self) -> tuple[str, str]:
        pagina = self._abrir(urllib.request.Request(self.base + RELATORIO, headers={"User-Agent": AGENTE})).decode("utf-8", "replace")
        achou = re.search(r'data-csrf="([^"]+)"', pagina)
        snapshots = [html.unescape(s) for s in re.findall(r'wire:snapshot="([^"]+)"', pagina) if MARCA_DO_COMPONENTE in html.unescape(s)]
        if not achou or not snapshots:
            if "Just a moment" in pagina or "captcha" in pagina.lower():
                raise PortalRecusou("o portal pediu teste de robo: a leitura para e nao tenta outro caminho", True)
            raise PortalRecusou("a pagina do relatorio mudou: sem token ou sem o formulario de pagamentos")
        return achou.group(1), snapshots[0]

    def ler_mes(self, ano: int, mes: int) -> str:
        """O CSV do mês, como o portal entrega, já conferido com o total que a tela da mesma pesquisa mostra."""
        ultimo = (dt.date(ano + (mes == 12), mes % 12 + 1, 1) - dt.timedelta(days=1)).day
        csrf, snapshot = self._abrir_a_pagina()
        self.dormir(PAUSA_S)
        atualizacoes = {"anoPagementoDespesa": str(ano), "dataInicialPagementoDespesa": f"{ano}-{mes:02d}-01",
                        "dataFinalPagementoDespesa": f"{ano}-{mes:02d}-{ultimo:02d}", "ugPagementoDespesa": self.grupo_ug}
        pesquisa = self._post(csrf, {"snapshot": snapshot, "updates": atualizacoes,
                                     "calls": [{"path": "", "method": "pesquisar", "params": []}]})
        self.dormir(PAUSA_S)
        baixa = self._post(csrf, {"snapshot": pesquisa["snapshot"], "updates": {},
                                  "calls": [{"path": "", "method": "exportarCsv", "params": []}]})
        arquivo = (baixa.get("effects") or {}).get("download")
        if not arquivo:
            # Mês sem nenhum pagamento: o portal responde "Não foi encontrado nenhum registro" e não gera arquivo.
            if "nenhum registro" in (pesquisa.get("effects") or {}).get("html", ""):
                return ""
            raise PortalRecusou("o portal nao gerou o CSV do mes")
        self.dormir(PAUSA_S)
        texto = base64.b64decode(arquivo["content"]).decode("utf-8")
        conferir_total((pesquisa.get("effects") or {}).get("html", ""), texto)
        return texto


def meses_da_rodada(hoje: dt.date) -> list[tuple[int, int]]:
    """O mês corrente e o anterior: o pagamento de fim de mês aparece no portal nos primeiros dias do mês seguinte."""
    anterior = hoje.replace(day=1) - dt.timedelta(days=1)
    return [(anterior.year, anterior.month), (hoje.year, hoje.month)]


def _nome_do_mes(mes: tuple[int, int]) -> str:
    return f"{mes[0]}-{mes[1]:02d}"


def meses_desde(ano: int, mes: int, hoje: dt.date) -> list[tuple[int, int]]:
    """Do mês dito até o mês de `hoje`, para ler o passado uma vez. Mês fora de 1 a 12, no futuro ou a mais de 36 meses é recusado."""
    inicio, fim = ano * 12 + mes - 1, hoje.year * 12 + hoje.month - 1
    if not 1 <= mes <= 12 or not 0 <= fim - inicio < 36:
        raise ValueError("mes fora da janela de 36 meses")
    return [(n // 12, n % 12 + 1) for n in range(inicio, fim + 1)]


TENTATIVAS = 3
ESPERAS_S = (60.0, 180.0)  # a pausa antes da segunda e da terceira tentativa do mesmo mês
MARGEM_DO_MES_S = 60  # um mês leva uns 15 s com as três pausas. Sem esta folga no prazo da função, a rodada para e diz o que faltou


def _ler_mes_com_repeticao(portal: Portal, ano: int, mes: int, prazo: Any) -> dict:
    """O mês lido e conferido. A falta de resposta do portal e o arquivo misturado são tentados de novo. A recusa sobe na primeira vez."""
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            return conferir(portal.ler_mes(ano, mes), ano, mes)
        except (PortalForaDoAr, MesMisturado) as erro:
            espera = ESPERAS_S[tentativa - 1] if tentativa < TENTATIVAS else 0.0
            if tentativa == TENTATIVAS or (prazo is not None and not prazo.cabe(espera + MARGEM_DO_MES_S)):
                raise type(erro)(f"{erro}, em {tentativa} tentativa(s)") from None
            portal.dormir(espera)
    raise AssertionError("inalcancavel")


def ler_e_gravar(portal: Portal, pedir: Callable[[str, dict], Any], hoje: dt.date, meses: Sequence[tuple[int, int]] | None = None, *,
                 prazo: Any = None) -> dict:
    """A rodada diária: lê os meses, grava o que é de órgão público e pede a ligação. A primeira recusa de um mês para tudo. Na segunda, noutro dia, ele vai
    para a lista dos recusados e o outro mês é lido (carga_mapa/recusa_do_portal.py). O mês em que o portal não respondeu fica em `pendentes`, com o
    motivo, e a leitura segue para o mês seguinte. O mês que continuou misturado ou que não se lê também, e nada dele é gravado. O mês com linha recusada
    pela Decisão 170 é gravado sem ela. Os dois entram em `com_alarme`. A leitura do passado, com `meses`, não lê nem deixa marca de recusa."""
    r: dict[str, Any] = {"meses": [], "credores_publicos": 0, "linhas_lidas": 0, "recusa": None, "com_alarme": []}
    pendentes: list[str] = []
    recusas = recusas_no_banco.NoBanco(pedir, recusas_no_banco.PAGAMENTOS) if meses is None else recusas_no_banco.Fila()
    fila = recusas.por_ultimo(meses or meses_da_rodada(hoje), _nome_do_mes)
    vao = recusas.na_ordem(fila, _nome_do_mes) or fila[:1]      # com todos descansando, um pedido por dia mostra se o portal voltou a entregar
    r["descansam"] = [_nome_do_mes(m) for m in fila if m not in vao]
    for ano, mes in vao:
        item = _nome_do_mes((ano, mes))
        if prazo is not None and not prazo.cabe(MARGEM_DO_MES_S):
            pendentes.append(f"{item}: o prazo da funcao acabou, a proxima rodada continua daqui (passe desde={item})")
            break
        try:
            lido = _ler_mes_com_repeticao(portal, ano, mes, prazo)
        except PortalForaDoAr as erro:
            pendentes.append(f"{item}: {erro}")
            continue
        except (MesMisturado, PagamentosInvalidos) as erro:
            recusas.entregou(item)
            pendentes.append(f"{item}: {erro}, e o mes nao foi gravado")
            r["com_alarme"].append(item)
            continue
        except PortalRecusou as erro:
            segue = recusas.recusou(item, str(erro), erro.do_robo)
            if item in recusas.entraram_na_lista:
                r["com_alarme"].append(item)      # quem entra na lista avisa na hora, mesmo com outra rodada no mesmo dia
            if segue:
                pendentes.append(f"{item}: {erro}, e o mes foi para a lista dos recusados")
                continue
            pendentes.append(f"{item}: {erro}, e os meses seguintes nao foram pedidos")
            break
        recusas.entregou(item)
        linhas = lido["linhas"]
        agregados = agregar(linhas, ano, mes)
        gravado = pedir("pagamentos_do_municipio.gravar", {"ano": ano, "mes": mes, "hoje": hoje.isoformat(), "credores": agregados,
                                                          "linhas_lidas": len(linhas)})
        r["meses"].append({"mes": item, "linhas": len(linhas), "repetidas": lido["repetidas"],
                           "recusadas": len(lido["recusadas"]), "credores_publicos": len(agregados), **gravado})
        r["linhas_lidas"] += len(linhas)
        r["credores_publicos"] += len(agregados)
        if lido["recusadas"]:
            naps = ", ".join(f"{l['nap']} de {l['data']}" for l in lido["recusadas"][:MAXIMO_DE_RECUSADAS_NO_ALARME])
            pendentes.append(f"{item}: gravado sem {len(lido['recusadas'])} linha(s) sem data de liberacao e com mais de um mes de atraso, NAP {naps}")
            r["com_alarme"].append(item)
    r["ligacao"] = pedir("pagamentos_do_municipio.ligar", {"dia": hoje.isoformat()})
    r["recusa"] = " | ".join(pendentes) or None
    r["completo"] = not pendentes
    r["pendentes"] = pendentes
    return r


# ---------- o banco do piloto ----------

def gravar(con: db.Conexao, ano: int, mes: int, dia: str, credores: Sequence[Mapping[str, Any]], linhas_lidas: int,
           fonte: str) -> dict:
    """Uma linha por (ano, mês, credor). O mês lido de novo troca os números da linha (o portal corrige NAP). O credor que
    sumiu do mês fica com 0 pagamento e valor 0, sem a linha ser apagada, e a coluna naps passa a dizer o dia em que foi zerado e o que
    havia antes (Decisão 148 do Ramon, 23/12/2026). Se ele voltar ao portal, a linha volta a ter os números. Mês sem nenhuma linha
    lida não zera ninguém: pode ser falha do portal, e falha de leitura não é sumiço."""
    novos = mudados = zerados = 0
    with db.escrever(con):
        for c in credores:
            cursor = con.execute(
                "INSERT INTO pagamento_a_credor (ano, mes, credor, credor_normalizado, pagamentos, valor_centavos, naps, fonte, lido_em) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (ano, mes, credor) DO UPDATE SET pagamentos = EXCLUDED.pagamentos, "
                "valor_centavos = EXCLUDED.valor_centavos, naps = EXCLUDED.naps, lido_em = EXCLUDED.lido_em "
                "WHERE (pagamento_a_credor.pagamentos, pagamento_a_credor.valor_centavos, pagamento_a_credor.naps) "
                "IS DISTINCT FROM (EXCLUDED.pagamentos, EXCLUDED.valor_centavos, EXCLUDED.naps) RETURNING (xmax = 0) AS novo",
                (ano, mes, c["credor"], normalizar(c["credor"]), c["pagamentos"], c["centavos"], c["naps"], fonte, dia))
            linha = cursor.fetchone()
            if linha is not None:
                novos += 1 if linha["novo"] else 0
                mudados += 0 if linha["novo"] else 1
        if linhas_lidas > 0:
            zerados = len(con.execute(
                "UPDATE pagamento_a_credor SET naps = 'zerado em ' || %s || ', antes ' || pagamentos || ' pagamento(s), ' || valor_centavos "
                "|| ' centavos, NAP ' || naps, pagamentos = 0, valor_centavos = 0, lido_em = %s "
                "WHERE ano = %s AND mes = %s AND pagamentos > 0 AND NOT (credor = ANY(%s)) RETURNING credor",
                (dia, dia, ano, mes, [c["credor"] for c in credores])).fetchall())
    return {"novos": novos, "mudados": mudados, "iguais": len(credores) - novos - mudados, "zerados": zerados, "linhas_lidas": linhas_lidas}


def _prova(credor: str, soma: Mapping[str, Any], fonte: str) -> str:
    valor = f"R$ {soma['centavos'] / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return (f"{soma['pagamentos']} pagamento(s) da prefeitura a '{credor}' entre {soma['de']} e {soma['ate']}, somando {valor} "
            f"(NAP {soma['naps']}). Fonte: {fonte}, relatório Pagamento de despesa")


def ligar(con: db.Conexao, dia: str, fonte: str) -> dict:
    """Casa cada credor público com o CNPJ que o banco conhece pelo nome. O CNPJ que casa e ainda não está na tabela entra em dúvida,
    com a prova do pagamento, e espera uma pessoa. Quem já estava incluído ou em dúvida ganha o pagamento na prova e não muda de
    situação. Quem não casa fica em credor_publico_sem_cnpj. Quem uma pessoa decidiu (origem 'pessoa') não muda."""
    somas = con.execute(
        "SELECT credor, sum(pagamentos) AS pagamentos, sum(valor_centavos) AS centavos, "
        "coalesce(min(ano * 100 + mes) FILTER (WHERE pagamentos > 0), min(ano * 100 + mes)) AS de, "
        "coalesce(max(ano * 100 + mes) FILTER (WHERE pagamentos > 0), max(ano * 100 + mes)) AS ate, "
        "coalesce(string_agg(naps, ',' ORDER BY ano, mes) FILTER (WHERE pagamentos > 0), '') AS naps FROM pagamento_a_credor GROUP BY credor ORDER BY credor").fetchall()
    conhecidos = [(l["cnpj"], l["nome"]) for l in con.execute("SELECT cnpj, nome FROM orgao_do_cliente WHERE nome IS NOT NULL").fetchall()]
    conhecidos += [(l["cnpj_orgao"], l["orgao"]) for l in con.execute(
        "SELECT DISTINCT cnpj_orgao, orgao FROM compra_de_orgao_fora_da_lista WHERE orgao IS NOT NULL").fetchall()]
    ligados: list[dict] = []
    sem_cnpj: list[dict] = []
    with db.escrever(con):
        for s in somas:
            soma = {"pagamentos": int(s["pagamentos"]), "centavos": int(s["centavos"]), "naps": ",".join(str(s["naps"]).split(",")[:MAXIMO_DE_NAPS]),
                    "de": f"{str(s['de'])[:4]}-{str(s['de'])[4:]}", "ate": f"{str(s['ate'])[:4]}-{str(s['ate'])[4:]}"}
            if soma["pagamentos"] == 0:  # zerado em todos os meses: não prova nada, e a linha sem CNPJ dele acompanha a soma
                con.execute("UPDATE credor_publico_sem_cnpj SET pagamentos = 0, valor_centavos = 0, naps = '', visto_em = %s "
                            "WHERE credor = %s AND pagamentos > 0", (dia, s["credor"]))
                continue
            candidatos = sorted({c for c, n in conhecidos if nomes_casam(s["credor"], n)})
            parecidos = sorted({c for c, n in conhecidos if comparar_nomes(s["credor"], n) == "parecido"} - set(candidatos))
            if len(candidatos) == 1:
                cnpj = candidatos[0]
                prova = _prova(s["credor"], soma, fonte)
                atual = con.execute("SELECT situacao, origem, prova FROM orgao_do_cliente WHERE cnpj = %s", (cnpj,)).fetchone()
                if atual is not None and atual["origem"] == "pessoa":
                    continue
                if atual is None:
                    motivo = (f"{orgaos_do_cliente.FRASE_DA_DUVIDA}. O portal da prefeitura mostra pagamento a este órgão, com o nome do "
                              "credor igual ao do CNPJ (a prova está na linha): uma pessoa confere e decide")
                    con.execute("INSERT INTO orgao_do_cliente (cnpj, nome, situacao, motivo, prova, origem, decidido_em, visto_em, "
                                "confirmacao_pendente) VALUES (%s, %s, 'duvida', %s, %s, 'rotina', %s, %s, %s)",
                                (cnpj, s["credor"], motivo, prova, dia, dia, orgaos_do_cliente.CONFIRMACAO_DA_DUVIDA))
                    situacao = "duvida"
                else:
                    if atual["situacao"] in ("incluido", "duvida"):
                        # O pagamento vira a prova que a linha ainda não tinha, sem tirar a que já tinha e sem mudar a situação.
                        con.execute("UPDATE orgao_do_cliente SET prova = CASE WHEN prova IS NULL THEN %s WHEN prova LIKE %s THEN prova "
                                    "ELSE prova || ' | ' || %s END WHERE cnpj = %s", (prova, "%pagamento(s) da prefeitura%", prova, cnpj))
                    situacao = atual["situacao"]
                con.execute("UPDATE credor_publico_sem_cnpj SET cnpj_ligado = %s WHERE credor = %s", (cnpj, s["credor"]))
                ligados.append({"cnpj": cnpj, "credor": sem_cpf(s["credor"]), "situacao": situacao, **soma})
            else:
                if candidatos:
                    motivo = "o nome casa com mais de um CNPJ conhecido: " + ", ".join(candidatos)
                elif parecidos:
                    motivo = ("nome parecido, mas não igual, com o CNPJ " + ", ".join(parecidos[:5]) +
                              ": nome parecido não basta, uma pessoa confere e liga ao CNPJ ou decide que fica de fora")
                else:
                    motivo = "nenhum CNPJ conhecido tem este nome: uma pessoa liga ao CNPJ ou decide que fica de fora"
                con.execute(
                    "INSERT INTO credor_publico_sem_cnpj (credor, motivo, pagamentos, valor_centavos, de_mes, ate_mes, naps, visto_em) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (credor) DO UPDATE SET motivo = EXCLUDED.motivo, "
                    "pagamentos = EXCLUDED.pagamentos, valor_centavos = EXCLUDED.valor_centavos, de_mes = EXCLUDED.de_mes, "
                    "ate_mes = EXCLUDED.ate_mes, naps = EXCLUDED.naps, visto_em = EXCLUDED.visto_em",
                    (s["credor"], motivo, soma["pagamentos"], soma["centavos"], soma["de"], soma["ate"], soma["naps"], dia))
                sem_cnpj.append({"credor": sem_cpf(s["credor"]), **soma})
    return {"dia": dia, "credores": len(somas), "ligados": ligados, "sem_cnpj": sem_cnpj[:LIMITE_DE_CREDORES_SEM_CNPJ],
            "total_sem_cnpj": len(sem_cnpj)}


def credores_sem_cnpj(con: db.Conexao, limite: int = LIMITE_DE_CREDORES_SEM_CNPJ) -> list[dict]:
    """Só lê: os credores públicos sem CNPJ, do maior valor para o menor, para a Bring Data ligar ou decidir."""
    linhas = con.execute("SELECT credor, motivo, pagamentos, valor_centavos, de_mes, ate_mes, naps FROM credor_publico_sem_cnpj "
                         "WHERE cnpj_ligado IS NULL ORDER BY valor_centavos DESC, credor LIMIT %s", (limite,)).fetchall()
    return [{**l, "credor": sem_cpf(l["credor"])} for l in linhas]
