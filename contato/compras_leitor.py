"""Os leitores do portal federal de compras (PNCP) que rodam FORA da rede privada, sem banco e sem segredo (18/12/2026).

Entrada: o evento de uma das quatro operações da função carga-mapa-compras-leitor (contato/lambdas/compras_leitor.py), a
configuração da instância (instancias/compras.toml: [piloto], com o nome da função do banco do piloto e o órgão do PDF) e o dia
de hoje. A mesma entrada vale para o relógio da nuvem e para o disparo simulado: o relógio só manda um evento, e quem
quiser provar a rotina manda o mesmo evento à mão.
O que acontece: a função do banco do piloto vive na rede privada e não alcança a internet, e a internet não alcança o
banco. Esta peça lê o portal com o leitor de contato/plano_anual.py e grava pela função do banco do piloto (operação
plano_anual.gravar), igual à cópia noturna (contato/compras_contratos.py).
1- plano.ler: lê o plano anual de cada CNPJ (quem nunca foi lido, ou foi há mais tempo, vai primeiro, e o que não coube no tempo
   fica em `pendentes`: a chamada seguinte começa por ele) para um ano (ou o ano corrente e o seguinte) e grava cada plano inteiro. Plano
   é gravado de uma vez, porque o item que o portal deixou de trazer só se sabe olhando o plano todo.
2- plano.rotina: o que o relógio chama. Lê o ano corrente (a conferência mensal) e o seguinte (o plano novo, que aparece
   sozinho na primeira rodada depois de publicado) e, depois da leitura do portal, lê a secretaria de cada linha no PDF da
   prefeitura (a operação 3). O campo modo (anual ou mensal) só diz qual relógio chamou.
3- plano.secretarias (item 8 do cartão do sistema 1): lê o plano do portal federal e, depois, a página de transparência da
   prefeitura (portal.contagem.mg.gov.br/portal/transparencia/822/plano-de-contratacoes-anual/), acha o PDF mais recente de cada
   plano, baixa, tira o texto em Python puro (contato/plano_pdf.py, pdfminer.six) e manda as linhas à operação
   secretaria_do_plano.gravar da função do banco. Só 2 pedidos por PDF, com 3 s entre eles, o robô se identifica no User-Agent,
   e a leitura PARA no primeiro HTTP 401, 403, 429 ou 5xx, na primeira resposta que não seja um PDF e na primeira página de
   verificação (captcha): nada é tentado de novo e a invocação fica marcada como falha. Rodar duas vezes não muda nenhuma linha.
   O órgão cujo plano o portal recusa e o PDF que a prefeitura recusa seguem a regra comum (25/12/2026, carga_mapa/recusa_do_portal.py):
   no dia seguinte são os últimos, e na segunda recusa vão para a lista visível (recusas_do_portal.lista) e os outros são lidos.
4- pagamentos.ler: os pagamentos da prefeitura a cada credor, lidos por contato/pagamentos_do_municipio.py. O relógio chama às 5, 7, 9 e 11 horas, com
   tenta_ate = 11, e só a primeira rodada que lê tudo vai ao portal até o fim: as seguintes do dia não pedem nada (contato/lambdas/compras_leitor.py).
As compras não são lidas aqui: quem as traz é a cópia das 23:50 (contato/compras_da_copia.py), da lista que a captação lê do Brasil
inteiro. Os arquivos delas são do leitor único das 00:30 (contato/leitor_da_noite.py).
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
from contato import (
    config,
    documentos_da_compra_leitor,
    nuvem,
    pagamentos_do_municipio,
    plano_anual,
    plano_pdf,
    recusas_no_banco,
    secretaria_do_plano,
)
from contato.nova_tentativa import com_nova_tentativa
from contato.porta_do_cpf import para_o_log

OP_PLANO = "plano_anual.gravar"
OP_CONFERIDOS = "plano_anual.conferidos"
OP_SECRETARIAS = "secretaria_do_plano.gravar"
OP_ORGAOS = "orgaos_do_cliente.listar"
LIMITE_DO_PEDIDO_BYTES = 5 * 1024 * 1024  # o limite de uma Lambda é 6 MB
A_LISTA_ANDA_POR_DIA = 10  # quantos órgãos o começo da lista do plano anda de um dia da rotina para o outro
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
    """O nome da função do banco do piloto, o órgão do PDF do plano e a espera da lista de documentos, todos lidos da configuração."""
    piloto = cfg.dados.get("piloto") or {}
    if not piloto.get("funcao_do_banco"):
        raise LeitorFalhou(f"a configuracao da instancia {cfg.instancia} precisa de [piloto].funcao_do_banco")
    espera = (cfg.dados.get("leitor") or {}).get(documentos_da_compra_leitor.CHAVE_DA_ESPERA, documentos_da_compra_leitor.ESPERA_PADRAO_DA_LISTA_DIAS)
    if isinstance(espera, bool) or not isinstance(espera, int) or not 0 <= espera <= 365:
        raise LeitorFalhou(f"[leitor].{documentos_da_compra_leitor.CHAVE_DA_ESPERA} tem de ser um inteiro de 0 a 365 dias")
    if not piloto.get("cnpj_do_pdf"):
        raise LeitorFalhou("[piloto].cnpj_do_pdf e obrigatorio (o orgao cujo PDF de plano anual a prefeitura publica)")
    # Os CNPJs do cliente moram no banco do piloto (tabela orgao_do_cliente, migracao 0010) e entram em com_orgaos_do_banco.
    return {"cnpjs": [], "cnpj_do_pdf": piloto["cnpj_do_pdf"], "funcao_do_banco": piloto["funcao_do_banco"],
            documentos_da_compra_leitor.CHAVE_DA_ESPERA: espera, "prefeitura": piloto.get("prefeitura", PREFEITURA_PADRAO)}


def com_orgaos_do_banco(cliente: Mapping[str, Any], pedir: Pedir) -> dict:
    """O cliente da configuração com a lista de órgãos que o banco do piloto tem hoje (os de situação 'incluido'). Quem entrou na
    rodada da noite já vale na rodada seguinte, porque a lista é lida no começo de cada chamada. Lista vazia, ou sem o órgão do
    PDF do plano, para a leitura com erro claro: ler com a lista errada gravaria só uma parte do município."""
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
    de `hoje` não vai ao portal de novo (a rodada do dia 1 leu tudo o que coube), e o que ficou pendente é lido agora. O órgão do PDF
    nunca é pulado, porque a secretaria é gravada na mesma rodada. Órgão sem plano publicado não deixa registro e é lido de novo.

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


# ---------- a secretaria de cada linha do plano, no PDF da prefeitura ----------

PAGINA_DO_PLANO = "https://portal.contagem.mg.gov.br/portal/transparencia/822/plano-de-contratacoes-anual/"
USER_AGENT_DO_PDF = pncp.USER_AGENT  # a mesma identificacao do leitor de compras (carga-mapa/1.0), sem contato
ESPERA_ENTRE_PEDIDOS_DO_PDF_S = 3.0
LIMITE_DO_PDF_BYTES = 40 * 1024 * 1024
MARGEM_DO_PDF_S = 120.0  # baixar o PDF e tirar o texto de 167 paginas leva uns 10 s, e a funcao do banco responde em poucos segundos
PREFEITURA_PADRAO = "contagem"
PEDIDOS_DEMAIS = 429
CODIGOS_DE_RECUSA = (401, 403, PEDIDOS_DEMAIS, 451)
SINAIS_DE_VERIFICACAO = ("g-recaptcha", "h-captcha", "cf-challenge", "challenge-platform", "verifique que voce e humano",
                         "verify you are human", "acesso negado")

# O título de cada bloco da página ("Plano de Contratações Anual - 2026") e, logo depois, o endereço do arquivo.
BLOCO_DO_PLANO = re.compile(
    r'ptrans_titulo_nivel_transparencia[^>]*>\s*Plano de Contrata\S+ Anual\s*-\s*(\d{4})\s*</div>\s*<a\s+href="([^"]+)"', re.IGNORECASE)
ATUALIZACAO_NO_NOME = re.compile(r"Atualiza\S+\s+(\d{1,2})_(\d{4})", re.IGNORECASE)

Buscar = Callable[[str], tuple[int, bytes]]


class FonteRecusou(RuntimeError):
    """A prefeitura recusou o robô ou devolveu coisa que não é o PDF. A leitura para, sem tentar de novo. do_robo diz que ela falou do robô (429 ou verificação)."""

    def __init__(self, mensagem: str, do_robo: bool = False) -> None:
        super().__init__(mensagem)
        self.do_robo = do_robo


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
    if codigo != 200:
        raise FonteRecusou(f"a prefeitura respondeu HTTP {codigo} em {rotulo}", codigo == PEDIDOS_DEMAIS)
    if len(corpo) > LIMITE_DO_PDF_BYTES:
        raise FonteRecusou(f"{rotulo} passa de {LIMITE_DO_PDF_BYTES // (1024 * 1024)} MB")


def _linhas_do_pdf(pdf: Mapping[str, Any], buscar: Buscar, dormir: Callable[[float], None], r: dict) -> list:
    """As linhas do PDF de um ano, baixado uma vez."""
    conferir_dominio_do_pdf(pdf["endereco"])
    dormir(ESPERA_ENTRE_PEDIDOS_DO_PDF_S)
    r["pedidos"] += 1
    codigo, corpo = buscar(pdf["endereco"])
    _conferir_resposta(f"o PDF do plano {pdf['ano']}", codigo, corpo)
    if not corpo.startswith(b"%PDF"):
        raise FonteRecusou(f"o endereco do PDF do plano {pdf['ano']} devolveu outra coisa que nao um PDF (pagina de verificacao ou redirecionamento)", True)
    with tempfile.TemporaryDirectory() as pasta:
        arquivo = Path(pasta) / "plano.pdf"
        arquivo.write_bytes(corpo)
        return plano_pdf.ler_linhas(plano_pdf.texto_do_pdf(arquivo))


def ler_secretarias(pedir: Pedir, cliente: Mapping[str, Any], planos: Sequence[Mapping[str, Any]], prazo: Prazo, *,
                    buscar: Buscar | None = None, dormir: Callable[[float], None] = time.sleep) -> dict:
    """Para cada plano gravado (id_pca e ano), lê a secretaria de cada linha no PDF mais recente do mesmo ano e grava. O PDF recusado para a
    leitura na primeira vez. No dia seguinte ele é o último, e na segunda recusa ele entra em `falharam` e na lista dos recusados, e o do outro ano é
    lido (25/12/2026, carga_mapa/recusa_do_portal.py). O PDF que veio e não se lê também entra em `falharam`, sem parar."""
    buscar = buscar or buscar_do_portal_da_prefeitura
    r: dict[str, Any] = {"completo": True, "pendentes": [], "falharam": [], "pedidos": 0, "pdfs": []}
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
            raise FonteRecusou("a pagina do plano pediu verificacao de robo (captcha): a leitura parou, sem tentar de novo", True)
        raise FonteRecusou("a pagina do plano de contratacoes nao lista nenhum PDF de plano: o endereco ou o desenho da pagina mudou")
    por_ano: dict[int, dict] = {}
    for a in achados:
        por_ano.setdefault(a["ano"], a)  # a lista vem do mais recente ao mais antigo: fica a atualizacao mais nova do ano
    lidos_do_ano: dict[int, list | None] = {}      # nulo no ano cujo PDF falhou nesta rodada
    recusas = recusas_no_banco.NoBanco(pedir, recusas_no_banco.PDF_DO_PLANO)
    for plano in recusas.por_ultimo(sorted(gravados, key=lambda p: p["ano"]), lambda p: str(p["ano"])):
        item = str(plano["ano"])
        pdf = por_ano.get(plano["ano"])
        if pdf is None:
            r["pdfs"].append({"id_pca": plano["id_pca"], "ano": plano["ano"], "situacao": "a pagina nao tem PDF deste ano"})
            continue
        if plano["ano"] not in lidos_do_ano and not recusas.descansa(item) and prazo.cabe(MARGEM_DO_PDF_S):
            lidos_do_ano[plano["ano"]] = None
            try:
                lidos_do_ano[plano["ano"]] = _linhas_do_pdf(pdf, buscar, dormir, r)
                recusas.entregou(item)
            except plano_pdf.PdfIlegivel as erro:
                recusas.entregou(item)
                r["falharam"].append(f"o PDF do plano {item}: {para_o_log(erro)[:200]}")
            except (FonteRecusou, OSError) as erro:
                if not recusas.recusou(item, str(erro), getattr(erro, "do_robo", False)):
                    raise
                r["falharam"].append(f"o PDF do plano {item}: {para_o_log(erro)[:200]}")
        linhas = lidos_do_ano.get(plano["ano"])
        if linhas is None:
            r["completo"] = False
            r["pendentes"].append(str(plano["id_pca"]))
            continue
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
    try:
        pdf = ler_secretarias(pedir, cliente, portal["planos"], prazo, buscar=buscar, dormir=dormir)
    except (FonteRecusou, LeitorFalhou, OSError) as erro:      # a falha daqui não apaga a lista dos órgãos que falharam no portal federal
        pdf = {"completo": False, "pendentes": [], "falharam": [f"o PDF do plano na prefeitura: {para_o_log(erro)[:200]}"], "pdfs": []}
    return {**portal, "secretarias": pdf, "completo": portal["completo"] and pdf["completo"],
            **{campo: portal[campo] + pdf[campo] for campo in ("pendentes", "falharam")}}


# ---------- a porta das quatro operações ----------

OPERACOES = ("plano.ler", "plano.rotina", "plano.secretarias", "pagamentos.ler")
CAMPOS = {"plano.ler": {"hoje", "cnpj", "ano"}, "plano.rotina": {"hoje", "modo"}, "plano.secretarias": {"hoje", "cnpj"},
          "pagamentos.ler": {"hoje", "desde", "tenta_ate"}}
MODOS = ("anual", "mensal")


def rodar(op: str, argumentos: Mapping[str, Any], cliente: Mapping[str, Any], pedir: Pedir, *, prazo: Prazo,
          cliente_do_plano: pncp.Cliente | None = None, buscar_pdf: Buscar | None = None,
          dormir: Callable[[float], None] = time.sleep,
          portal_de_pagamentos: pagamentos_do_municipio.Portal | None = None) -> dict:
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
