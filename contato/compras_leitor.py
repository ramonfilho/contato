"""Os leitores do portal federal de compras (PNCP) que rodam FORA da rede privada, sem banco e sem segredo (18/12/2026).

Entrada: o evento de uma das três operações da função carga-mapa-compras-leitor (contato/lambdas/compras_leitor.py), a
configuração da instância (instancias/compras.toml: [cliente] com os CNPJs, [leitor] com a data inicial das compras e
[piloto] com o nome da função do banco do piloto) e o dia de hoje. A mesma entrada vale para o relógio da nuvem e para o
disparo simulado: o relógio só manda um evento, e quem quiser provar a rotina manda o mesmo evento à mão.
O que acontece: a função do banco do piloto vive na rede privada e não alcança a internet, e a internet não alcança o
banco. Esta peça lê o portal com os leitores de contato/plano_anual.py e contato/compras_do_orgao.py e grava pela função do
banco do piloto (operações plano_anual.gravar, compras_do_orgao.estado e compras_do_orgao.gravar_pagina), igual à cópia
noturna (contato/compras_contratos.py).
1- compras.ler: para o MUNICÍPIO do cliente (código IBGE em [cliente].ibge), cada ano-calendário desde a data inicial e cada
   uma das 13 modalidades, lê o portal de 50 em 50 compras (uma consulta por modalidade para a cidade inteira, com o filtro
   codigoMunicipioIbge) e grava página por página SÓ as compras cujo CNPJ de órgão está em [cliente].cnpjs. Com o campo `cnpj`
   no evento, lê só aquele órgão pela consulta por CNPJ (o caminho de antes). O progresso da leitura do município fica sob a
   chave "ibge:<código>" no lugar do CNPJ. O portal que recusar o parâmetro (HTTP 400 ou 422) para a leitura com erro claro. Pergunta antes à função do banco onde cada modalidade parou no ciclo de
   hoje: modalidade concluída é pulada, a que parou no meio continua da página seguinte, e `refazer` lê tudo de novo (a segunda
   leitura grava 0 linhas, porque só a compra nova ou mudada é escrita). Quando o tempo da função está acabando, ela para antes
   de abrir a página seguinte e devolve completo = false com a lista do que falta. A chamada seguinte continua dali.
2- plano.ler: lê o plano anual de cada CNPJ (quem nunca foi lido, ou foi há mais tempo, vai primeiro, e o que não coube no tempo
   fica em `pendentes`: a chamada seguinte começa por ele) para um ano (ou o ano corrente e o seguinte) e grava cada plano inteiro. Plano
   é gravado de uma vez, porque o item que o portal deixou de trazer só se sabe olhando o plano todo.
3- plano.rotina: o que o relógio chama. Lê o ano corrente (a conferência mensal) e o seguinte (o plano novo, que aparece
   sozinho na primeira rodada depois de publicado) e, depois da leitura do portal, lê a secretaria de cada linha no PDF da
   prefeitura (a operação 4). O campo modo (anual ou mensal) só diz qual relógio chamou.
7- atas.ler (item 9, leitor das atas): lê, só dos CNPJs da lista do cliente, as atas de registro de preços (/v1/atas, por vigência, um ano-calendário
   por janela, 3 s entre pedidos) e grava em ata_do_cliente. A nuvem não escreve ata em outro lugar, então esta é a única fonte da tabela.
6- compras.noite (pacote 5 do item 9): a cadeia da noite. Confere a marca da cópia dos contratos, lê as compras, lê as atas de registro de preços dos CNPJs da lista, lê os documentos em lotes e só
   então chama, na função do banco, ligacao_pela_prova.ligar e ligacao_por_candidato.ligar de cada órgão. Marca cada passo em rodada_da_noite.
5- compras.documentos (pacote 1 do item 9, contato/documentos_da_compra_leitor.py): lê, nas compras que o banco ainda não leu, a lista de
   arquivos e o edital, o termo, o projeto básico e o estudo, e grava a linha do plano anual que o texto cita. Retoma entre chamadas.
4- plano.secretarias (item 8 do cartão do sistema 1): lê o plano do portal federal e, depois, a página de transparência da
   prefeitura (portal.contagem.mg.gov.br/portal/transparencia/822/plano-de-contratacoes-anual/), acha o PDF mais recente de cada
   plano, baixa, tira o texto em Python puro (contato/plano_pdf.py, pdfminer.six) e manda as linhas à operação
   secretaria_do_plano.gravar da função do banco. Só 2 pedidos por PDF, com 3 s entre eles, o robô se identifica no User-Agent,
   e a leitura PARA no primeiro HTTP 401, 403, 429 ou 5xx, na primeira resposta que não seja um PDF e na primeira página de
   verificação (captcha): nada é tentado de novo e a invocação fica marcada como falha. Rodar duas vezes não muda nenhuma linha.
Saída: um dicionário com `completo` (false quando ficou pela metade), `pendentes`, as contagens e o resumo. Falha do portal
ou leitura que não bate com o total do portal sobe como exceção, para a invocação ficar marcada como falha.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from carga_mapa import pncp
from contato import atas_do_cliente, compras_do_orgao, config, documentos_da_compra_leitor, nuvem, plano_anual, plano_pdf, secretaria_do_plano
from contato.fontes import atas_pncp

OP_PLANO = "plano_anual.gravar"
OP_CONFERIDOS = "plano_anual.conferidos"
OP_ESTADO = "compras_do_orgao.estado"
OP_PAGINA = "compras_do_orgao.gravar_pagina"
OP_SECRETARIAS = "secretaria_do_plano.gravar"
OP_ATAS = "atas_do_cliente.gravar"
LIMITE_DO_PEDIDO_BYTES = 5 * 1024 * 1024  # o limite de uma Lambda é 6 MB
MARGEM_DA_COMPRA_S = 150.0  # uma página de compras pode levar duas tentativas de 55 s mais as esperas
MARGEM_DA_ATA_S = 150.0  # um órgão com uma página de atas: duas tentativas de 55 s, as esperas e a gravação
MARGEM_DO_PLANO_S = 120.0  # as três janelas do plano de um órgão, de 3 s entre pedidos, cabem com folga
TEMPO_PADRAO_S = 840.0
FUSO_DE_BRASILIA = dt.timezone(dt.timedelta(hours=-3))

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
    """Os CNPJs, a data inicial das compras e o nome da função do banco do piloto, todos lidos da configuração."""
    cliente = cfg.dados.get("cliente")
    if not isinstance(cliente, dict) or not cliente.get("cnpjs"):
        raise LeitorFalhou(f"a configuracao da instancia {cfg.instancia} nao tem [cliente] com cnpjs")
    desde = (cfg.dados.get("leitor") or {}).get("compras_desde")
    funcao = (cfg.dados.get("piloto") or {}).get("funcao_do_banco")
    if not desde or not funcao:
        raise LeitorFalhou(f"a configuracao da instancia {cfg.instancia} precisa de [leitor].compras_desde e [piloto].funcao_do_banco")
    try:
        data = dt.date.fromisoformat(desde)
    except ValueError:
        raise LeitorFalhou(f"[leitor].compras_desde tem de ser AAAA-MM-DD: {desde!r}") from None
    espera = (cfg.dados.get("leitor") or {}).get(documentos_da_compra_leitor.CHAVE_DA_ESPERA, documentos_da_compra_leitor.ESPERA_PADRAO_DA_LISTA_DIAS)
    if isinstance(espera, bool) or not isinstance(espera, int) or not 0 <= espera <= 365:
        raise LeitorFalhou(f"[leitor].{documentos_da_compra_leitor.CHAVE_DA_ESPERA} tem de ser um inteiro de 0 a 365 dias")
    ibge = str(cliente.get("ibge") or "")
    if not (ibge.isdigit() and len(ibge) == 7):
        raise LeitorFalhou(f"[cliente].ibge tem de ser o codigo IBGE de 7 digitos: {ibge!r}")
    cnpj_do_pdf = (cfg.dados.get("piloto") or {}).get("cnpj_do_pdf") or cliente["cnpjs"][0]
    if cnpj_do_pdf not in cliente["cnpjs"]:
        raise LeitorFalhou("[piloto].cnpj_do_pdf tem de ser um dos CNPJs de [cliente].cnpjs")
    return {"cnpjs": list(cliente["cnpjs"]), "ibge": ibge, "cnpj_do_pdf": cnpj_do_pdf, "compras_desde": data, "funcao_do_banco": funcao,
            documentos_da_compra_leitor.CHAVE_DA_ESPERA: espera,
            "prefeitura": (cfg.dados.get("piloto") or {}).get("prefeitura", PREFEITURA_PADRAO)}


def pedir_ao_piloto(funcao: str, api: Any = None) -> Pedir:
    def pedir(op: str, argumentos: dict) -> Any:
        resposta = nuvem.invocar(funcao, {"op": op, **argumentos}, api=api)
        if not isinstance(resposta, Mapping) or not resposta.get("ok"):
            erro = resposta.get("erro") if isinstance(resposta, Mapping) else resposta
            raise LeitorFalhou(f"a funcao do banco do piloto recusou {op}: {str(erro)[:300]}")
        return resposta["resultado"]
    return pedir


def _tamanho(argumentos: dict) -> int:
    return len(json.dumps(argumentos, ensure_ascii=False).encode("utf-8"))


def janelas_de_compras(desde: dt.date, hoje: dt.date) -> list[tuple[dt.date, dt.date]]:
    """Uma janela por ano-calendário, da data inicial (ou 1º de janeiro) até 31 de dezembro (ou hoje). O portal recusa mais de 365 dias."""
    return [(max(desde, dt.date(ano, 1, 1)), min(hoje, dt.date(ano, 12, 31))) for ano in range(desde.year, hoje.year + 1)]


# ---------- as compras ----------

def chave_do_municipio(ibge: str) -> str:
    """O que ocupa o lugar do CNPJ no progresso da leitura quando o escopo é o município inteiro."""
    return f"ibge:{ibge}"


def _recusa_do_filtro(erro: pncp.FonteFora) -> bool:
    return any(f"HTTP {codigo}" in str(erro) for codigo in (400, 422))

def ler_compras(pedir: Pedir, cliente_pncp: pncp.Cliente, cliente: Mapping[str, Any], hoje: dt.date, prazo: Prazo, *,
                cnpj: str | None = None, modalidades: Sequence[int] | None = None, refazer: bool = False) -> dict:
    ciclo = hoje.isoformat()
    todas = tuple(modalidades or compras_do_orgao.MODALIDADES)
    r: dict[str, Any] = {"ciclo": ciclo, "completo": True, "pendentes": [], "modalidades_concluidas": 0, "modalidades_puladas": 0,
                         "paginas_lidas": 0, "compras_novas": 0, "compras_mudadas": 0, "compras_iguais": 0, "compras_de_outros_orgaos": 0, "por_modalidade": {}}
    ibge = None if cnpj else cliente.get("ibge")
    if not cnpj and not ibge:
        raise LeitorFalhou("a leitura do municipio precisa de [cliente].ibge")
    do_cliente = list(cliente["cnpjs"])
    for orgao in ([cnpj] if cnpj else [chave_do_municipio(ibge)]):
        for inicio, fim in janelas_de_compras(cliente["compras_desde"], hoje):
            estado = pedir(OP_ESTADO, {"cnpj": orgao, "ano": inicio.year, "ciclo": ciclo})["modalidades"]
            for modalidade in todas:
                antes = estado.get(str(modalidade))
                if antes and antes["concluida"] and not refazer:
                    r["modalidades_puladas"] += 1
                    continue
                numero = antes["proxima_pagina"] if antes and not refazer else 1
                recebidos = antes["recebidos"] if antes and not refazer else 0
                while True:
                    if not prazo.cabe(MARGEM_DA_COMPRA_S):
                        r["completo"] = False
                        r["pendentes"].append(f"{orgao}/{inicio.year}/modalidade {modalidade}/pagina {numero}")
                        break
                    de, ate = inicio.strftime("%Y%m%d"), fim.strftime("%Y%m%d")
                    if ibge:
                        try:
                            pagina, linhas = compras_do_orgao.ler_pagina_do_municipio(cliente_pncp, ibge, de, ate, modalidade, numero)
                        except pncp.FonteFora as erro:
                            if _recusa_do_filtro(erro):
                                raise LeitorFalhou(f"o portal recusou a consulta por municipio ({erro}): a leitura parou, sem tentar de novo") from None
                            raise
                        total_lido = len(linhas)
                        linhas = [l for l in linhas if l["cnpj_orgao"] in do_cliente]
                        r["compras_de_outros_orgaos"] += total_lido - len(linhas)
                    else:
                        pagina, linhas = compras_do_orgao.ler_pagina(cliente_pncp, orgao, de, ate, modalidade, numero)
                    recebidos += len(pagina.itens)
                    pedido = {"cnpj": orgao, "inicio": inicio.isoformat(), "fim": fim.isoformat(), "ciclo": ciclo,
                              "modalidade": modalidade, "pagina": numero, "total_paginas": pagina.total_paginas,
                              "total_na_fonte": pagina.total_registros, "recebidos_ate_aqui": recebidos, "linhas": linhas}
                    if ibge:
                        pedido["cnpjs"] = do_cliente
                    if _tamanho(pedido) > LIMITE_DO_PEDIDO_BYTES:
                        raise LeitorFalhou(f"a pagina {numero} da modalidade {modalidade} nao cabe num pedido so a funcao do banco do piloto")
                    gravado = pedir(OP_PAGINA, pedido)
                    r["paginas_lidas"] += 1
                    for chave, soma in (("novas", "compras_novas"), ("mudadas", "compras_mudadas"), ("iguais", "compras_iguais")):
                        r[soma] += gravado[chave]
                    if not gravado["conferiu"]:
                        raise compras_do_orgao.LeituraIncompleta(
                            f"o portal disse ter {gravado['total_na_fonte']} compras de {orgao} na modalidade {modalidade} "
                            f"entre {inicio} e {fim}, e vieram {gravado['recebidos']}: a modalidade recomeca na proxima chamada")
                    if gravado["concluida"]:
                        r["modalidades_concluidas"] += 1
                        r["por_modalidade"][f"{orgao}/{inicio.year}/{modalidade}"] = {
                            "total_na_fonte": gravado["total_na_fonte"], "no_banco": gravado["no_banco"]}
                        break
                    numero += 1
    return r


# ---------- as atas de registro de preços (leitor de atas do item 9) ----------

def ler_atas(pedir: Pedir, cliente_pncp: pncp.Cliente, cliente: Mapping[str, Any], hoje: dt.date, prazo: Prazo, *,
             cnpj: str | None = None) -> dict:
    """Lê, no portal, as atas de registro de preços de cada CNPJ da lista do cliente (só eles, 3 s entre pedidos) e grava em ata_do_cliente pela
    função do banco do piloto. O período é o das compras (de [leitor].compras_desde até hoje, um ano-calendário por janela), porque a consulta
    de atas filtra pela vigência da ata. A ata repetida entre janelas vale uma vez. Leitura que não bate com o total do portal sobe como
    LeituraIncompleta, sem gravar aquele órgão. Quando o tempo acaba, os órgãos que faltam ficam em `pendentes` e a chamada seguinte recomeça
    pela lista (cada órgão leva poucos pedidos e a gravação não duplica nada)."""
    r: dict[str, Any] = {"completo": True, "pendentes": [], "orgaos_lidos": 0, "atas_lidas": 0, "atas_novas": 0, "atas_mudadas": 0, "atas_iguais": 0,
                         "atas_de_outros_orgaos": 0, "atas_sem_chave": 0, "por_orgao": {}}
    for orgao in ([cnpj] if cnpj else list(cliente["cnpjs"])):
        if not prazo.cabe(MARGEM_DA_ATA_S):
            r["completo"] = False
            r["pendentes"].append(orgao)
            continue
        por_chave: dict[tuple[str, str], dict] = {}
        for inicio, fim in janelas_de_compras(cliente["compras_desde"], hoje):
            lidas = atas_pncp.ler_atas_do_orgao(cliente_pncp, orgao, inicio.strftime("%Y%m%d"), fim.strftime("%Y%m%d"))
            r["atas_de_outros_orgaos"] += lidas.de_outros_orgaos
            r["atas_sem_chave"] += lidas.sem_chave
            for linha in lidas.linhas:
                por_chave[(linha["fonte"], linha["chave_origem"])] = linha
        linhas = list(por_chave.values())
        lote = atas_do_cliente.MAXIMO_DE_LINHAS_POR_PEDIDO
        for primeiro in range(0, len(linhas), lote):
            pedido = {"cnpj": orgao, "linhas": linhas[primeiro:primeiro + lote]}
            if _tamanho(pedido) > LIMITE_DO_PEDIDO_BYTES:
                raise LeitorFalhou(f"as atas de {orgao} nao cabem num pedido so a funcao do banco do piloto")
            gravado = pedir(OP_ATAS, pedido)
            for chave, soma in (("novas", "atas_novas"), ("mudadas", "atas_mudadas"), ("iguais", "atas_iguais")):
                r[soma] += gravado[chave]
        r["orgaos_lidos"] += 1
        r["atas_lidas"] += len(linhas)
        r["por_orgao"][orgao] = len(linhas)
    return r


# ---------- o plano anual ----------

def _plano_como_json(plano: plano_anual.PlanoLido) -> dict:
    return {"id_pca": plano.id_pca, "cnpj_orgao": plano.cnpj_orgao, "ano": plano.ano, "cabecalho": plano.cabecalho, "itens": plano.itens}


def ler_plano(pedir: Pedir, cliente_pncp: pncp.Cliente, cliente: Mapping[str, Any], hoje: dt.date, prazo: Prazo, *,
              anos: Sequence[int], cnpj: str | None = None, pular_conferidos_no_mes: bool = False) -> dict:
    """`pular_conferidos_no_mes` é a rodada dos dias 2 e 3 (e 2 a 4 de janeiro) da rotina: o órgão que já tem plano conferido no mês
    de `hoje` não vai ao portal de novo (a rodada do dia 1 leu tudo o que coube), e o que ficou pendente é lido agora. O órgão do PDF
    nunca é pulado, porque a secretaria é gravada na mesma rodada. Órgão sem plano publicado não deixa registro e é lido de novo."""
    r: dict[str, Any] = {"anos": list(anos), "completo": True, "pendentes": [], "planos": [], "ja_conferidos_no_mes": 0}
    orgaos = [cnpj] if cnpj else list(cliente["cnpjs"])
    # Quem nunca foi lido ou foi lido há mais tempo vai primeiro: se o tempo acabar, a chamada seguinte (o relógio seguinte ou o
    # mesmo evento mandado à mão) começa por quem ficou para trás, sem guardar estado novo.
    conferidos = {ano: pedir(OP_CONFERIDOS, {"ano": ano})["conferidos"] for ano in anos}
    fila = sorted(((o, a) for o in orgaos for a in anos),
                  key=lambda oa: (conferidos[oa[1]].get(oa[0], ""), orgaos.index(oa[0]), oa[1]))
    do_pdf = cliente.get("cnpj_do_pdf")
    for orgao, ano in fila:
        if pular_conferidos_no_mes and orgao != do_pdf and conferidos[ano].get(orgao, "").startswith(hoje.strftime("%Y-%m")):
            r["ja_conferidos_no_mes"] += 1
            continue
        if not prazo.cabe(MARGEM_DO_PLANO_S):
            r["completo"] = False
            r["pendentes"].append(f"{orgao}/{ano}")
            continue
        lidos = plano_anual.ler_plano(cliente_pncp, orgao, ano, hoje)
        if not lidos:
            r["planos"].append({"cnpj": orgao, "ano": ano, "id_pca": None, "situacao": "nenhum plano publicado"})
        for plano in lidos:
            pedido = {"plano": _plano_como_json(plano)}
            if _tamanho(pedido) > LIMITE_DO_PEDIDO_BYTES:
                raise LeitorFalhou(f"o plano {plano.id_pca} nao cabe num pedido so a funcao do banco do piloto")
            g = pedir(OP_PLANO, pedido)
            r["planos"].append({"cnpj": orgao, "ano": ano, **g, "situacao": "sem mudança" if g["sem_mudanca"] else "mudou"})
    gravados = [p for p in r["planos"] if p["id_pca"]]
    if not gravados:
        r["resumo"] = "nenhum plano publicado"
    elif all(p["sem_mudanca"] for p in gravados):
        r["resumo"] = "sem mudança"
    else:
        r["resumo"] = "; ".join(f"{p['id_pca']}: {p['novos']} novos, {p['alterados']} alterados, {p['retirados']} retirados, {p.get('completados', 0)} completados"
                                for p in gravados if not p["sem_mudanca"])
    return r


# ---------- a secretaria de cada linha do plano, no PDF da prefeitura ----------

PAGINA_DO_PLANO = "https://portal.contagem.mg.gov.br/portal/transparencia/822/plano-de-contratacoes-anual/"
USER_AGENT_DO_PDF = pncp.USER_AGENT  # a mesma identificacao do leitor de compras (carga-mapa/1.0), sem contato
ESPERA_ENTRE_PEDIDOS_DO_PDF_S = 3.0
LIMITE_DO_PDF_BYTES = 40 * 1024 * 1024
MARGEM_DO_PDF_S = 120.0  # baixar o PDF e tirar o texto de 167 paginas leva uns 10 s, e a funcao do banco responde em poucos segundos
PREFEITURA_PADRAO = "contagem"
CODIGOS_DE_RECUSA = (401, 403, 429, 451)
SINAIS_DE_VERIFICACAO = ("g-recaptcha", "h-captcha", "cf-challenge", "challenge-platform", "verifique que voce e humano",
                         "verify you are human", "acesso negado")

# O título de cada bloco da página ("Plano de Contratações Anual - 2026") e, logo depois, o endereço do arquivo.
BLOCO_DO_PLANO = re.compile(
    r'ptrans_titulo_nivel_transparencia[^>]*>\s*Plano de Contrata\S+ Anual\s*-\s*(\d{4})\s*</div>\s*<a\s+href="([^"]+)"', re.I)
ATUALIZACAO_NO_NOME = re.compile(r"Atualiza\S+\s+(\d{1,2})_(\d{4})", re.I)

Buscar = Callable[[str], tuple[int, bytes]]


class FonteRecusou(RuntimeError):
    """A prefeitura recusou o robô ou devolveu coisa que não é o PDF. A leitura para, sem tentar de novo."""


def endereco_seguro(url: str) -> str:
    """O endereço só com ASCII: letra acentuada e espaço viram %XX (UTF-8), e o que já vem com %XX fica como está.

    O urllib recusa letra fora do ASCII na linha do pedido (foi o que derrubou a função na nuvem em 18/12/2026, no "ÇÕ" do
    nome do PDF)."""
    return urllib.parse.quote(url.strip(), safe="%/:?=&#+@,;~!$'()*[]")


def _dominio(url: str) -> str:
    return (urllib.parse.urlsplit(url).hostname or "").lower().removeprefix("www.")


def conferir_dominio_do_pdf(endereco: str) -> None:
    """O PDF tem de ser do mesmo domínio da página oficial da prefeitura, em https. Outro domínio para a leitura com erro claro."""
    partes = urllib.parse.urlsplit(endereco)
    if partes.scheme != "https" or _dominio(endereco) != _dominio(PAGINA_DO_PLANO):
        raise FonteRecusou(f"o PDF do plano esta em {partes.hostname or 'endereco sem dominio'}, que nao e o dominio da pagina oficial "
                           f"({_dominio(PAGINA_DO_PLANO)}): a leitura parou, sem baixar")


def buscar_do_portal_da_prefeitura(url: str, limite_s: float = 60.0) -> tuple[int, bytes]:
    """Um GET com o robô identificado. O erro HTTP vira código, e o arquivo maior que o limite é cortado e recusado."""
    pedido = urllib.request.Request(endereco_seguro(url), headers={"User-Agent": USER_AGENT_DO_PDF, "Accept": "text/html,application/pdf"})
    try:
        with urllib.request.urlopen(pedido, timeout=limite_s) as resposta:
            if _dominio(resposta.geturl()) != _dominio(PAGINA_DO_PLANO):
                raise FonteRecusou(f"a prefeitura redirecionou para {_dominio(resposta.geturl())}, fora do dominio da pagina oficial")
            corpo = resposta.read(LIMITE_DO_PDF_BYTES + 1)
            return resposta.status, corpo
    except urllib.error.HTTPError as erro:
        return erro.code, b""


def pdfs_publicados(pagina_html: str) -> list[dict]:
    """Os PDFs de plano que a página lista, do mais recente ao mais antigo: ano do título e depois a atualização do nome do arquivo."""
    achados = []
    for ano, endereco in BLOCO_DO_PLANO.findall(pagina_html):
        endereco = html.unescape(endereco).strip()
        nome = endereco.rsplit("/", 1)[-1]
        if not endereco.lower().endswith(".pdf") or nome.lower().startswith("relat"):
            continue  # o bloco de 2025 aponta para o relatório 2024-2025, que não é o plano
        mes_ano = ATUALIZACAO_NO_NOME.search(nome)
        atualizacao = (int(mes_ano.group(2)), int(mes_ano.group(1))) if mes_ano else (0, 0)
        achados.append({"ano": int(ano), "endereco": endereco_seguro(endereco), "nome": nome, "atualizacao": atualizacao})
    return sorted(achados, key=lambda a: (a["ano"], a["atualizacao"]), reverse=True)


def _conferir_resposta(rotulo: str, codigo: int, corpo: bytes) -> None:
    if codigo in CODIGOS_DE_RECUSA or codigo >= 500:
        raise FonteRecusou(f"a prefeitura respondeu HTTP {codigo} em {rotulo}: a leitura parou, sem tentar de novo")
    if codigo != 200:
        raise FonteRecusou(f"a prefeitura respondeu HTTP {codigo} em {rotulo}")
    if len(corpo) > LIMITE_DO_PDF_BYTES:
        raise FonteRecusou(f"{rotulo} passa de {LIMITE_DO_PDF_BYTES // (1024 * 1024)} MB")


def ler_secretarias(pedir: Pedir, cliente: Mapping[str, Any], planos: Sequence[Mapping[str, Any]], prazo: Prazo, *,
                    buscar: Buscar | None = None, dormir: Callable[[float], None] = time.sleep) -> dict:
    """Para cada plano gravado (id_pca e ano), lê a secretaria de cada linha no PDF mais recente do mesmo ano e grava."""
    buscar = buscar or buscar_do_portal_da_prefeitura
    r: dict[str, Any] = {"completo": True, "pendentes": [], "pedidos": 0, "pdfs": []}
    # O PDF da página de transparência é o plano de UM órgão (o Município): os planos dos outros órgãos não se casam com ele, e o
    # PDF de um ano é baixado uma vez, mesmo que o órgão tenha mais de um plano naquele ano.
    do_pdf = cliente.get("cnpj_do_pdf")
    gravados = [p for p in planos if p.get("id_pca") and p.get("ano") and (not do_pdf or p.get("cnpj", do_pdf) == do_pdf)]
    if not gravados:
        r["resumo"] = "nenhum plano gravado para ligar ao PDF"
        return r
    if not prazo.cabe(MARGEM_DO_PDF_S):
        r["completo"] = False
        r["pendentes"] = [str(p["id_pca"]) for p in gravados]
        return r
    r["pedidos"] += 1
    codigo, corpo = buscar(PAGINA_DO_PLANO)
    _conferir_resposta("a pagina do plano de contratacoes", codigo, corpo)
    texto = corpo.decode("utf-8", errors="replace")
    achados = pdfs_publicados(texto)
    if not achados:
        baixo = texto.lower()
        if any(sinal in baixo for sinal in SINAIS_DE_VERIFICACAO) and "ptrans_titulo_nivel_transparencia" not in baixo:
            raise FonteRecusou("a pagina do plano pediu verificacao de robo (captcha): a leitura parou, sem tentar de novo")
        raise FonteRecusou("a pagina do plano de contratacoes nao lista nenhum PDF de plano: o endereco ou o desenho da pagina mudou")
    por_ano: dict[int, dict] = {}
    for a in achados:
        por_ano.setdefault(a["ano"], a)  # a lista vem do mais recente ao mais antigo: fica a atualizacao mais nova do ano
    lidos_do_ano: dict[int, tuple[dict, list]] = {}
    for plano in sorted(gravados, key=lambda p: p["ano"]):
        pdf = por_ano.get(plano["ano"])
        if pdf is None:
            r["pdfs"].append({"id_pca": plano["id_pca"], "ano": plano["ano"], "situacao": "a pagina nao tem PDF deste ano"})
            continue
        if not prazo.cabe(MARGEM_DO_PDF_S):
            r["completo"] = False
            r["pendentes"].append(str(plano["id_pca"]))
            continue
        if plano["ano"] not in lidos_do_ano:
            conferir_dominio_do_pdf(pdf["endereco"])
            dormir(ESPERA_ENTRE_PEDIDOS_DO_PDF_S)
            r["pedidos"] += 1
            codigo, corpo = buscar(pdf["endereco"])
            _conferir_resposta(f"o PDF do plano {plano['ano']}", codigo, corpo)
            if not corpo.startswith(b"%PDF"):
                raise FonteRecusou(f"o endereco do PDF do plano {plano['ano']} devolveu outra coisa que nao um PDF (pagina de verificacao ou redirecionamento)")
            with tempfile.TemporaryDirectory() as pasta:
                arquivo = Path(pasta) / "plano.pdf"
                arquivo.write_bytes(corpo)
                lidos_do_ano[plano["ano"]] = (pdf, plano_pdf.ler_linhas(plano_pdf.texto_do_pdf(arquivo)))
        linhas = lidos_do_ano[plano["ano"]][1]
        pedido = {"prefeitura": cliente.get("prefeitura", PREFEITURA_PADRAO), "id_pca": plano["id_pca"],
                  "linhas": secretaria_do_plano.linhas_como_dicionarios(linhas)}
        if _tamanho(pedido) > LIMITE_DO_PEDIDO_BYTES:
            raise LeitorFalhou(f"as linhas do PDF do plano {plano['ano']} nao cabem num pedido so a funcao do banco do piloto")
        g = pedir(OP_SECRETARIAS, pedido)
        r["pdfs"].append({"id_pca": plano["id_pca"], "ano": plano["ano"], "arquivo": pdf["nome"], "linhas_do_pdf": len(linhas), **g})
    return r


def _plano_e_secretarias(pedir: Pedir, cliente: Mapping[str, Any], hoje: dt.date, prazo: Prazo, *, cnpj: str | None,
                         cliente_do_plano: pncp.Cliente | None, buscar: Buscar | None, dormir: Callable[[float], None],
                         so_o_do_pdf: bool = False, pular_conferidos_no_mes: bool = False) -> dict:
    portal = ler_plano(pedir, cliente_do_plano or pncp.Cliente(), cliente, hoje, prazo, anos=plano_anual.anos_da_rotina(hoje),
                       cnpj=cnpj or (cliente.get("cnpj_do_pdf") if so_o_do_pdf else None),
                       pular_conferidos_no_mes=pular_conferidos_no_mes)
    pdf = ler_secretarias(pedir, cliente, portal["planos"], prazo, buscar=buscar, dormir=dormir)
    return {**portal, "secretarias": pdf, "completo": portal["completo"] and pdf["completo"],
            "pendentes": portal["pendentes"] + pdf["pendentes"]}


# ---------- a cadeia da noite (pacote 5 do item 9) ----------

MAXIMO_DE_LOTES_DE_DOCUMENTOS = 40   # 40 lotes de 50 compras por chamada: a conta fecha muito antes dos 900 s, e o laço não gira sem fim


def _somar(total: dict, parte: Mapping[str, Any]) -> None:
    for chave in ("compras_gravadas", "pedidos", "arquivos_baixados", "bytes_baixados", "listas_que_falharam"):
        total[chave] = total.get(chave, 0) + parte.get(chave, 0)
    for situacao, n in parte.get("por_situacao", {}).items():
        total.setdefault("por_situacao", {})[situacao] = total.get("por_situacao", {}).get(situacao, 0) + n


def ler_todos_os_documentos(pedir: Pedir, cliente: Mapping[str, Any], prazo: Prazo, **opcoes: Any) -> dict:
    """Chama compras.documentos em lotes até não faltar compra, o tempo acabar ou um lote não gravar nada (para o laço não girar sem fim)."""
    total: dict[str, Any] = {"completo": False, "lotes": 0, "pendentes_no_fim": 0}
    for _ in range(MAXIMO_DE_LOTES_DE_DOCUMENTOS):
        lote = documentos_da_compra_leitor.ler_documentos(pedir, cliente, prazo, **opcoes)
        total["lotes"] += 1
        _somar(total, lote)
        total["pendentes_no_fim"] = max(0, lote["total_pendentes_no_inicio"] - lote["compras_gravadas"])
        if lote["completo"]:
            total["completo"] = True
            break
        if lote["compras_gravadas"] == 0 or not prazo.cabe(documentos_da_compra_leitor.MARGEM_DA_COMPRA_S):
            break
    return total


def rodar_a_noite(pedir: Pedir, cliente: Mapping[str, Any], hoje: dt.date, prazo: Prazo, *, cliente_de_compras: pncp.Cliente | None = None,
                  buscar_documento: documentos_da_compra_leitor.Buscar | None = None,
                  dormir: Callable[[float], None] = time.sleep, relogio: Callable[[], float] = time.monotonic) -> dict:
    """A cadeia da noite do piloto, na ordem: (1) confere que a cópia dos contratos rodou hoje (ela marca o passo dela, às 03:00), (2) lê as
    compras, (3) lê os documentos das compras e só então (4) liga as linhas do plano pela prova escrita e (5) acha os candidatos por palavras e
    valor. A ligação só roda quando a cópia, as compras e os documentos estão completos no dia: com um deles pela metade, a cadeia diz qual
    foi, não liga e devolve completo = false, e a chamada seguinte (o mesmo evento, à mão ou no outro dia) continua de onde parou, porque
    cada passo é regravável e só lê o que falta. Cada passo marca o resultado em rodada_da_noite. Falha do portal sobe como exceção depois de
    marcar o passo como "parou". Nenhum modelo é chamado."""
    dia = hoje.isoformat()

    def marcar(passo: str, estado: str, detalhe: Mapping[str, Any]) -> None:
        pedir(OP_MARCAR, {"dia": dia, "passo": passo, "estado": estado, "detalhe": dict(detalhe)})

    def lendo(passo: str, funcao: Callable[[], dict], resumir: Callable[[dict], dict]) -> dict:
        try:
            r = funcao()
        except Exception as erro:  # noqa: BLE001 - marca o passo como parado e deixa a falha subir para o alarme
            marcar(passo, "parou", {"erro": f"{type(erro).__name__}: {str(erro)[:300]}"})
            raise
        marcar(passo, "completo" if r["completo"] else "parcial", resumir(r))
        return r

    passos: dict[str, Any] = {}
    copia = pedir(OP_ESTADO_DA_NOITE, {"dia": dia})["passos"]["copia"]
    passos["copia"] = {"estado": copia["estado"] if copia else "nao_rodou_hoje"}
    compras = lendo("compras", lambda: ler_compras(pedir, cliente_de_compras or pncp.cliente_contratos(), cliente, hoje, prazo),
                    lambda r: {c: r[c] for c in ("modalidades_concluidas", "paginas_lidas", "compras_novas", "compras_mudadas") if c in r}
                    | {"pendentes": len(r["pendentes"])})
    passos["compras"] = {"completo": compras["completo"], "compras_novas": compras["compras_novas"], "pendentes": len(compras["pendentes"])}
    atas = lendo("atas", lambda: ler_atas(pedir, cliente_de_compras or pncp.cliente_contratos(), cliente, hoje, prazo),
                 lambda r: {c: r[c] for c in ("orgaos_lidos", "atas_lidas", "atas_novas", "atas_mudadas", "atas_de_outros_orgaos") if c in r}
                 | {"pendentes": len(r["pendentes"])})
    passos["atas"] = {"completo": atas["completo"], "atas_lidas": atas["atas_lidas"], "atas_novas": atas["atas_novas"], "pendentes": len(atas["pendentes"])}
    documentos = lendo("documentos", lambda: ler_todos_os_documentos(pedir, cliente, prazo, buscar=buscar_documento, dormir=dormir, relogio=relogio),
                       lambda r: {c: r.get(c, 0) for c in ("lotes", "compras_gravadas", "pedidos", "arquivos_baixados", "pendentes_no_fim")})
    passos["documentos"] = {"completo": documentos["completo"], "compras_gravadas": documentos["compras_gravadas"],
                            "pendentes_no_fim": documentos["pendentes_no_fim"]}
    faltam = [nome for nome, pronto in (("copia", copia is not None), ("compras", compras["completo"]), ("atas", atas["completo"]), ("documentos", documentos["completo"]))
              if not pronto]
    if faltam:
        passos["ligacao_pela_prova"] = passos["candidatos"] = {"estado": "esperando", "falta": faltam}
        return {"dia": dia, "completo": False, "pendentes": [f"passo {nome}" for nome in faltam], "parou_antes_de_ligar": True, "passos": passos}
    for passo, op, contagem in (("ligacao_pela_prova", OP_LIGAR_PELA_PROVA, "ligacoes"), ("candidatos", OP_LIGAR_CANDIDATOS, "candidatos")):
        soma = {"ligadas_ou_candidatas": 0, "mudadas": 0, "aposentadas": 0}
        try:
            for cnpj in cliente["cnpjs"]:
                r = pedir(op, {"cnpj": cnpj})
                soma["ligadas_ou_candidatas"] += r[contagem]
                soma["mudadas"] += r["mudadas"]
                soma["aposentadas"] += r["aposentadas"]
        except Exception as erro:  # noqa: BLE001
            marcar(passo, "parou", {**soma, "erro": f"{type(erro).__name__}: {str(erro)[:300]}"})
            raise
        marcar(passo, "completo", soma)
        passos[passo] = {"estado": "completo", **soma}
    return {"dia": dia, "completo": True, "pendentes": [], "parou_antes_de_ligar": False, "passos": passos}


# ---------- a porta das cinco operações ----------

OP_MARCAR = "rodada_da_noite.marcar"
OP_ESTADO_DA_NOITE = "rodada_da_noite.estado"
OP_LIGAR_PELA_PROVA = "ligacao_pela_prova.ligar"
OP_LIGAR_CANDIDATOS = "ligacao_por_candidato.ligar"
OPERACOES = ("compras.ler", "plano.ler", "plano.rotina", "plano.secretarias", "compras.documentos", "compras.noite", "atas.ler")
CAMPOS = {"compras.ler": {"hoje", "cnpj", "modalidades", "refazer"}, "plano.ler": {"hoje", "cnpj", "ano"},
          "plano.rotina": {"hoje", "modo"}, "plano.secretarias": {"hoje", "cnpj"},
          "compras.documentos": {"hoje", "cnpj", "limite_de_compras"}, "compras.noite": {"hoje"}, "atas.ler": {"hoje", "cnpj"}}
MODOS = ("anual", "mensal")


def rodar(op: str, argumentos: Mapping[str, Any], cliente: Mapping[str, Any], pedir: Pedir, *, prazo: Prazo,
          cliente_de_compras: pncp.Cliente | None = None, cliente_do_plano: pncp.Cliente | None = None,
          buscar_pdf: Buscar | None = None, dormir: Callable[[float], None] = time.sleep,
          buscar_documento: documentos_da_compra_leitor.Buscar | None = None,
          relogio: Callable[[], float] = time.monotonic) -> dict:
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
    if op == "compras.ler":
        modalidades = argumentos.get("modalidades")
        if modalidades is not None and (not isinstance(modalidades, list) or not modalidades or any(
                isinstance(m, bool) or m not in compras_do_orgao.MODALIDADES for m in modalidades)):
            raise ValueError("modalidades tem de ser uma lista de codigos de 1 a 13")
        refazer = argumentos.get("refazer", False)
        if not isinstance(refazer, bool):
            raise ValueError("refazer tem de ser verdadeiro ou falso")
        return ler_compras(pedir, cliente_de_compras or pncp.cliente_contratos(), cliente, hoje, prazo,
                           cnpj=cnpj, modalidades=modalidades, refazer=refazer)
    if op == "atas.ler":
        return ler_atas(pedir, cliente_de_compras or pncp.cliente_contratos(), cliente, hoje, prazo, cnpj=cnpj)
    if op == "plano.ler":
        ano = argumentos.get("ano")
        if ano is not None and (isinstance(ano, bool) or not isinstance(ano, int) or not 2000 <= ano <= hoje.year + 1):
            raise ValueError("ano tem de ser um inteiro entre 2000 e o ano seguinte")
        anos = [ano] if ano is not None else plano_anual.anos_da_rotina(hoje)
        return ler_plano(pedir, cliente_do_plano or pncp.Cliente(), cliente, hoje, prazo, anos=anos, cnpj=cnpj)
    if op == "compras.documentos":
        limite = argumentos.get("limite_de_compras", documentos_da_compra_leitor.LIMITE_PADRAO_DE_COMPRAS)
        if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= documentos_da_compra_leitor.LIMITE_MAXIMO_DE_COMPRAS:
            raise ValueError(f"limite_de_compras tem de ser um inteiro de 1 a {documentos_da_compra_leitor.LIMITE_MAXIMO_DE_COMPRAS}")
        return documentos_da_compra_leitor.ler_documentos(pedir, cliente, prazo, cnpj=cnpj, limite_de_compras=limite,
                                                          buscar=buscar_documento, dormir=dormir, relogio=relogio)
    if op == "compras.noite":
        return rodar_a_noite(pedir, cliente, hoje, prazo, cliente_de_compras=cliente_de_compras, buscar_documento=buscar_documento,
                             dormir=dormir, relogio=relogio)
    if op == "plano.secretarias":
        return _plano_e_secretarias(pedir, cliente, hoje, prazo, cnpj=cnpj, cliente_do_plano=cliente_do_plano,
                                    buscar=buscar_pdf, dormir=dormir, so_o_do_pdf=True)
    modo = argumentos.get("modo", "mensal")
    if modo not in MODOS:
        raise ValueError(f"modo tem de ser um de {list(MODOS)}")
    # Os relógios do plano rodam em 3 dias seguidos (1 a 3, e 2 a 4 de janeiro): só a rodada do primeiro dia lê tudo, as outras só
    # leem o que ficou pendente no mês.
    return {"modo": modo, **_plano_e_secretarias(pedir, cliente, hoje, prazo, cnpj=cnpj, cliente_do_plano=cliente_do_plano,
                                                 buscar=buscar_pdf, dormir=dormir, pular_conferidos_no_mes=hoje.day > 1)}
