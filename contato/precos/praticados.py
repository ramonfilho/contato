"""Preços já praticados: o que os órgãos pagaram por sistemas parecidos com os nossos, tirado do PNCP.

Entrada: a busca pública do PNCP (https://www.pncp.gov.br/api/search/), só contratos, com os termos de cada sistema em
CATALOGO, por padrão no Poder Legislativo municipal (as Câmaras, o mesmo universo da planilha de preço). Para o porte
do fornecedor, a API de itens e de resultado homologado da compra ligada a cada contrato
(https://www.pncp.gov.br/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens/{n}/resultados).

Processamento:
1- cada contrato vira uma linha com o preço final (o valor global do contrato assinado), o órgão (CNPJ, nome, poder,
   município, UF e código do IBGE), a modalidade e o fornecedor;
2- o valor anual é o valor global vezes 12 dividido pelos meses de vigência, e o contrato de 11 a 13 meses fica como
   está (o mesmo método de dados/prospeccao/precos_atendimento_pncp.py, de onde saiu a faixa da planilha);
3- o objeto do contrato diz o sistema, pelas palavras de NUCLEO, e as decisões do Ramon de 13/11/2026 dizem o que
   entra na conta (seção 4.1 de preco/decisoes_2026-11-12.md):
   3.1- contrato feito por pessoas entra ("entram");
   3.2- ouvidoria por WhatsApp conta como ouvidoria ("ouvidoria");
   3.3- ouvidoria junto com outra coisa (portal legislativo, por exemplo) só entra quando o valor é igual ou maior que
        o da ouvidoria sozinha ("não entra, pq tem outra coisa junto. se o valor já for semelhante a ouvidoria, ou
        maior, entra"), comparado com a mediana anual das ouvidorias sozinhas da mesma coleta;
   3.4- pacote por dispensa fica fora, e por outro meio entra ("entra se forem valor grande. varios sistemas juntos
        dentro de uma única dispensa não entra.");
   3.5- o contrato da fronteira entre o assistente e a redação conta como assistente ("fronteira entra");
   3.6- leitura da sessão, mudável (LV0 da coleta da voz): telefonia sozinha (linha, PABX, VoIP, URA de menu) não é a
        voz, porque não tem ninguém atendendo;
   3.7- leitura da sessão, mudável (FORA_SESSAO): curso, inscrição em evento, compra de aparelho e serviço de
        contabilidade ou publicidade ficam fora, porque citam o sistema de passagem;
4- o porte do fornecedor (ME, EPP ou demais), o benefício de ME ou EPP e o desconto sobre o valor estimado vêm do
   resultado homologado dos itens que o fornecedor ganhou na compra.
Saída: um json em ~/sistemas/venda/precos/praticados_<data>.json (fora do repositório), com uma linha por contrato e o
registro de cada consulta. O `resumo` dá o primeiro quartil, a mediana e o terceiro quartil por sistema, com um ponto
por fornecedor (o contrato mais recente), como nas coletas da planilha.

Rede: uma tentativa por endereço e uma segunda e última só quando a conexão cai sem código HTTP. HTTP 402, 403 ou 429
encerra a fonte inteira, sem nova tentativa e sem trocar de caminho. O User-Agent diz o que é, sem imitar navegador.
Fornecedor pessoa física sai sem o CPF e sem o nome, e o MEI sai só pelo CNPJ.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from contato.precos.planilha import NOMES, SISTEMAS

BUSCA = "https://www.pncp.gov.br/api/search/"
API = "https://www.pncp.gov.br/api/pncp/v1/orgaos"
USER_AGENT = "pesquisa-precos/1.0 (python-urllib)"
CODIGOS_BLOQUEIO = {402, 403, 429}
PAUSA_S = 1.0
TAM_PAGINA = 100
PASTA_SAIDA = "~/sistemas/venda/precos"

# Termos da busca de cada sistema, tirados das coletas de preço de 11 e 13/11/2026 (preco/_scripts/ e
# dados/prospeccao/precos_atendimento_pncp.py, na pasta do Escritório).
CATALOGO = {
    "whatsapp": ["chatbot", "atendimento virtual", "assistente virtual", "atendimento via whatsapp"],
    "voz": ["serviço de telefonista", "recepcionista", "atendimento telefônico"],
    "ouvidoria": ["ouvidoria", "e-sic"],
    "ata": ["degravação", "transcrição das sessões", "elaboração de atas"],
    "redacao": ["redação legislativa", "revisão de textos", "elaboração de proposições"],
    "assistente": ["inteligência artificial", "assistente jurídico", "documentos legislativos"],
}
# Palavras do objeto (sem acento, minúsculas) que dizem o sistema. A busca acha o contrato, e o núcleo confirma.
NUCLEO = {
    "ouvidoria": ["ouvidoria", "e-sic", "esic", "acesso a informacao"],
    "voz": ["telefonista", "recepcionista", "recepcao", "atendimento telefonico", "central de atendimento",
            "agente de voz", "voicebot", "assistente de voz"],
    "whatsapp": ["chatbot", "chat bot", "whatsapp", "atendimento virtual", "assistente virtual", "atendente virtual",
                 "atendimento digital", "omnichannel", "omnicanal"],
    "ata": ["degravacao", "transcricao", "taquigraf", "estenotipia", "elaboracao de atas", "elaboracao das atas",
            "atas das sessoes", "atas legislativas"],
    "redacao": ["redacao legislativa", "redacao oficial", "revisao de texto", "revisao de textos", "proposicoes"],
    "assistente": ["inteligencia artificial generativa", "ia generativa", "chatgpt", "copilot", "modelo de linguagem",
                   "assistente juridico", "assistente legislativo", "documentos legislativos",
                   "elaboracao de pareceres", "minutas de documentos"],
}
# O que não é software nem atendimento (as regras "fora" de precos_atendimento_pncp.py).
FORA_OBJETO = ["imovel", "salas comerciais", "brindes", "premiacao", "aparelho celular", "certificado digital",
               "telemedicina", "telessaude", "teleconsulta", "link dedicado", "banda larga", "veiculo"]
# Leitura da sessão (13/11/2026, mudável), tirada da primeira coleta: curso, inscrição em evento, compra de aparelho e
# serviço de contabilidade ou publicidade citam o sistema de passagem e não são sistema parecido com o nosso. Vale
# por palavra inteira, para "curso" não pegar "recursos".
FORA_SESSAO = ["curso", "cursos", "inscricao", "inscricoes", "seminario", "congresso", "oficina de",
               "treinamento profissional", "fornecimento do treinamento", "servico de capacitacao",
               "servicos de capacitacao", "aparelho de tv", "televisor", "aparelhos celulares", "telefonia movel",
               "consultoria contabil", "assessoria contabil", "publicidade"]
# Telefonia sozinha (leitura LV0 da coleta da voz, mudável).
TELEFONIA = ["pabx", "voip", "voz sobre ip", "tronco sip", "ramal", "ramais", "linha telefonica", "linhas telefonicas",
             "telefonia", "telefonista virtual", "(ura)", " ura "]
# Outra coisa junto com o sistema, que faz do contrato um pacote.
JUNTO = ["sistema integrado", "sistemas integrados", "gestao publica", "processo legislativo", "portal legislativo",
         "portal da transparencia", "website", "site institucional", " erp", "contabil", "folha de pagamento",
         "protocolo", "gestao documental", "gestao de documentos", "painel de votacao", "votacao eletronica",
         "servicos gerais", "limpeza", "vigilancia", "motorista", "zelador", "copeir"]

Pede = Callable[[str], tuple[object, str | None]]


class FonteBloqueada(RuntimeError):
    """O PNCP respondeu 402, 403 ou 429: a coleta para inteira, sem nova tentativa."""


def sem_acento(texto: str | None) -> str:
    base = unicodedata.normalize("NFD", texto or "")
    return " ".join("".join(c for c in base if unicodedata.category(c) != "Mn").lower().split())


def conserta_texto(texto: str | None) -> str:
    """A busca do PNCP às vezes devolve UTF-8 lido como Latin-1 ("ContrataÃ§Ã£o"). Desfaz quando é o caso."""
    if not texto:
        return ""
    if "Ã" in texto or "Â" in texto:
        try:
            return texto.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return texto
    return texto


def _numero(valor) -> Decimal | None:
    if valor in (None, "", "None"):
        return None
    try:
        return Decimal(str(valor))
    except Exception:  # noqa: BLE001 - valor estranho do PNCP fica sem número
        return None


def meses_de(inicio: str | None, fim: str | None) -> float | None:
    try:
        a = date.fromisoformat(str(inicio)[:10])
        b = date.fromisoformat(str(fim)[:10])
    except (TypeError, ValueError):
        return None
    dias = (b - a).days
    return round(dias / 30.4375, 2) if dias > 0 else None


def valor_anual(valor_global: Decimal | None, meses: float | None) -> tuple[Decimal | None, str]:
    """O valor de 12 meses: o contrato de 11 a 13 meses fica como está, e o resto é proporcional à vigência."""
    if valor_global is None or valor_global <= 0:
        return None, "sem_valor"
    if meses is None:
        return valor_global, "sem_vigencia"
    if 11 <= meses <= 13:
        return valor_global, "12_meses"
    return (valor_global * 12 / Decimal(str(meses))).quantize(Decimal("0.01")), "proporcional"


def partes_compra(controle: str) -> tuple[str, int, int]:
    """'02093122000103-1-000006/2026' vira ('02093122000103', 2026, 6)."""
    achado = re.match(r"(\d{14})-\d-0*(\d+)/(\d{4})", controle or "")
    if not achado:
        raise ValueError(f"número de controle de compra inválido: {controle!r}")
    return achado.group(1), int(achado.group(3)), int(achado.group(2))


def url_busca(termo: str, pagina: int, *, poderes: str | None = "L", esferas: str | None = "M",
              tam_pagina: int = TAM_PAGINA) -> str:
    parametros = {"q": f'"{termo}"', "tipos_documento": "contrato", "ordenacao": "-data", "status": "todos",
                  "pagina": pagina, "tam_pagina": tam_pagina}
    if poderes:
        parametros["poderes"] = poderes
    if esferas:
        parametros["esferas"] = esferas
    return BUSCA + "?" + urllib.parse.urlencode(parametros)


def url_itens(compra: str) -> str:
    cnpj, ano, seq = partes_compra(compra)
    return f"{API}/{cnpj}/compras/{ano}/{seq}/itens?pagina=1&tamanhoPagina=200"


def url_resultados(compra: str, numero_item) -> str:
    cnpj, ano, seq = partes_compra(compra)
    return f"{API}/{cnpj}/compras/{ano}/{seq}/itens/{numero_item}/resultados"


def pede_pncp(url: str, *, abrir=urllib.request.urlopen, dormir=time.sleep, pausa: float = PAUSA_S):
    """(dados, erro). Uma tentativa, mais uma só quando a conexão cai sem código HTTP. 402, 403 e 429 param tudo."""
    erro = None
    for _ in range(2):
        pedido = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with abrir(pedido, timeout=60) as resposta:
                bruto = resposta.read()
            dormir(pausa)
            return (json.loads(bruto) if bruto else None), None
        except urllib.error.HTTPError as falha:
            dormir(pausa)
            if falha.code in CODIGOS_BLOQUEIO:
                raise FonteBloqueada(f"HTTP {falha.code} em {url}") from falha
            return None, f"HTTP {falha.code}"
        except json.JSONDecodeError:
            return None, "resposta que não é json"
        except OSError as falha:  # conexão fechada, tempo esgotado: a única que ganha a segunda tentativa
            erro = repr(falha)[:160]
            dormir(pausa * 3)
    return None, erro


def _fornecedor(item: dict) -> tuple[str | None, str | None]:
    """CNPJ e nome do fornecedor. Pessoa física sai sem CPF e sem nome, e o MEI (nome que começa pelo CNPJ) sai só
    pelo CNPJ, para nenhum dado pessoal ir ao arquivo."""
    ni = (item.get("fornecedor_ni") or "").strip() or None
    nome = conserta_texto(item.get("fornecedor_nome")) or None
    if item.get("fornecedor_tipo_pessoa") == "PF" or (ni and len(ni) == 11):
        return None, "pessoa física"
    if nome and re.match(r"^\d{2}\.?\d{3}\.?\d{3}", nome):
        return ni, None
    return ni, nome


def linha_de_contrato(item: dict, sistema_busca: str, termo: str) -> dict | None:
    """Uma linha por contrato da busca. Contrato cancelado ou sem valor não vira linha."""
    if str(item.get("cancelado")).lower() == "true":
        return None
    valor = _numero(item.get("valor_global"))
    if valor is None or valor <= 0:
        return None
    meses = meses_de(item.get("data_inicio_vigencia"), item.get("data_fim_vigencia"))
    anual, anualizacao = valor_anual(valor, meses)
    ni, nome = _fornecedor(item)
    url = item.get("item_url") or ""
    return {
        "sistema_busca": sistema_busca,
        "termo": termo,
        "numero_controle_pncp": item.get("numero_controle_pncp"),
        "compra": item.get("numero_contratacao"),
        "link": f"https://pncp.gov.br/app{url}" if url else None,
        "orgao_cnpj": item.get("orgao_cnpj"),
        "orgao_nome": conserta_texto(item.get("orgao_nome")),
        "poder": item.get("poder_id"),
        "esfera": item.get("esfera_id"),
        "municipio": conserta_texto(item.get("municipio_nome")),
        "uf": item.get("uf"),
        "codigo_ibge": item.get("codigo_ibge"),
        "modalidade": conserta_texto(item.get("modalidade_licitacao_nome")),
        "objeto": conserta_texto(item.get("description")),
        "fornecedor_ni": ni,
        "fornecedor_nome": nome,
        "valor_global": str(valor),
        "data_assinatura": (item.get("data_assinatura") or "")[:10] or None,
        "inicio_vigencia": (item.get("data_inicio_vigencia") or "")[:10] or None,
        "fim_vigencia": (item.get("data_fim_vigencia") or "")[:10] or None,
        "meses": meses,
        "valor_anual": str(anual) if anual is not None else None,
        "anualizacao": anualizacao,
    }


def classifica(objeto: str, modalidade: str, sistema_busca: str | None = None) -> dict:
    """O sistema do contrato e se ele entra na conta, pelas decisões de 13/11/2026 (docstring do módulo, item 3)."""
    texto = f" {sem_acento(objeto)} "
    fora = [p for p in FORA_OBJETO if p in texto]
    fora += [p for p in FORA_SESSAO if re.search(rf"\b{re.escape(p)}\b", texto)]
    if fora:
        return {"sistema": None, "entra": False, "motivo": f"fora do escopo ({fora[0]})", "pacote": False,
                "junto": False}
    achados = [s for s in NUCLEO if any(p in texto for p in NUCLEO[s])]
    if "ouvidoria" in achados and "whatsapp" in achados:
        achados.remove("whatsapp")  # decisão 2: ouvidoria por WhatsApp é ouvidoria
    if "assistente" in achados and "redacao" in achados:
        achados.remove("redacao")  # fronteira entra, como assistente
    if "voz" in achados and any(p in texto for p in TELEFONIA):
        achados.remove("voz")  # LV0: telefonia sozinha não é a voz
        if not achados:
            return {"sistema": None, "entra": False, "motivo": "telefonia sem atendimento (leitura LV0)",
                    "pacote": False, "junto": False}
    if not achados:
        return {"sistema": None, "entra": False, "motivo": "o objeto não cita nenhum sistema nosso", "pacote": False,
                "junto": False}
    sistema = sistema_busca if sistema_busca in achados else achados[0]
    pacote = len(achados) > 1
    junto = any(p in texto for p in JUNTO)
    dispensa = "dispensa" in sem_acento(modalidade)
    if sistema == "ouvidoria" and junto:
        return {"sistema": sistema, "entra": None, "pacote": pacote, "junto": True,
                "motivo": "ouvidoria junto com outra coisa: entra se o valor for igual ou maior que o da ouvidoria "
                          "sozinha (decisão 3)"}
    if (pacote or junto) and dispensa:
        return {"sistema": sistema, "entra": False, "pacote": pacote, "junto": junto,
                "motivo": "pacote por dispensa (decisão 6)"}
    motivo = "pacote por outro meio (decisão 6)" if (pacote or junto) else "sistema nosso"
    return {"sistema": sistema, "entra": True, "motivo": motivo, "pacote": pacote, "junto": junto}


def aplica_decisao_3(linhas: list[dict]) -> None:
    """Ouvidoria junto com outra coisa entra quando o valor anual é igual ou maior que a mediana das ouvidorias
    sozinhas da mesma coleta. Sem ouvidoria sozinha para comparar, fica fora."""
    sozinhas = [Decimal(linha["valor_anual"]) for linha in linhas
                if linha.get("sistema") == "ouvidoria" and linha.get("entra") is True and linha.get("valor_anual")]
    mediana = Decimal(str(statistics.median(sozinhas))) if sozinhas else None
    for linha in linhas:
        if linha.get("sistema") == "ouvidoria" and linha.get("entra") is None:
            valor = Decimal(linha["valor_anual"]) if linha.get("valor_anual") else None
            linha["entra"] = bool(mediana is not None and valor is not None and valor >= mediana)
            linha["motivo"] += (f", mediana das sozinhas R$ {mediana}" if mediana is not None
                                else ", sem ouvidoria sozinha para comparar")


def porte_do_fornecedor(compra: str | None, fornecedor_ni: str | None, pede: Pede, *, max_itens: int = 20) -> dict:
    """Porte, benefício de ME ou EPP e desconto sobre o estimado, dos itens que o fornecedor ganhou na compra."""
    if not compra:
        return {"porte_erro": "contrato sem compra ligada"}
    try:
        itens, erro = pede(url_itens(compra))
    except ValueError as falha:
        return {"porte_erro": str(falha)}
    if not isinstance(itens, list):
        return {"porte_erro": erro or "a compra não tem itens"}
    estimado = homologado = Decimal("0")
    porte, beneficio, desempate = None, False, False
    for item in [i for i in itens if i.get("temResultado")][:max_itens]:
        resultados, _ = pede(url_resultados(compra, item.get("numeroItem")))
        for resultado in resultados if isinstance(resultados, list) else []:
            if fornecedor_ni and resultado.get("niFornecedor") != fornecedor_ni:
                continue
            porte = resultado.get("porteFornecedorNome") or porte
            beneficio = beneficio or bool(resultado.get("aplicacaoBeneficioMeEpp"))
            desempate = desempate or bool(resultado.get("aplicacaoCriterioDesempate"))
            estimado += _numero(item.get("valorTotal")) or Decimal("0")
            homologado += _numero(resultado.get("valorTotalHomologado")) or Decimal("0")
    saida = {"porte_fornecedor": porte, "beneficio_me_epp": beneficio, "desempate": desempate,
             "valor_estimado_itens": str(estimado) if estimado else None,
             "valor_homologado_itens": str(homologado) if homologado else None}
    if estimado > 0 and homologado > 0:
        saida["desconto_sobre_estimado"] = str(((1 - homologado / estimado) * 100).quantize(Decimal("0.1")))
    if porte is None:
        saida["porte_erro"] = "nenhum resultado homologado do fornecedor nesta compra"
    return saida


def coletar(sistemas=SISTEMAS, *, paginas: int = 1, poderes: str | None = "L", esferas: str | None = "M",
            com_porte: bool = True, max_porte: int = 60, pede: Pede | None = None,
            avisa: Callable[[str], None] = print) -> dict:
    """Busca, classifica e (opcional) completa o porte. Devolve o conteúdo do json de saída."""
    pede = pede or pede_pncp
    linhas: dict[str, dict] = {}
    registro: list[dict] = []
    bloqueio = None
    try:
        for sistema in sistemas:
            for termo in CATALOGO[sistema]:
                for pagina in range(1, paginas + 1):
                    dados, erro = pede(url_busca(termo, pagina, poderes=poderes, esferas=esferas))
                    if erro or not isinstance(dados, dict):
                        registro.append({"sistema": sistema, "termo": termo, "pagina": pagina,
                                         "erro": erro or "resposta vazia"})
                        avisa(f"{sistema}: {termo!r} página {pagina} sem resposta ({erro})")
                        break
                    itens = dados.get("items") or []
                    total = dados.get("total") or 0
                    registro.append({"sistema": sistema, "termo": termo, "pagina": pagina, "total": total,
                                     "itens": len(itens)})
                    avisa(f"{sistema}: {termo!r} página {pagina}, {len(itens)} de {total} contratos")
                    for item in itens:
                        linha = linha_de_contrato(item, sistema, termo)
                        if linha and linha["numero_controle_pncp"] not in linhas:
                            linha.update(classifica(linha["objeto"], linha["modalidade"], sistema))
                            linhas[linha["numero_controle_pncp"]] = linha
                    if pagina * TAM_PAGINA >= total:
                        break
        lista = list(linhas.values())
        aplica_decisao_3(lista)
        if com_porte:
            entram = sorted((linha for linha in lista if linha["entra"]),
                            key=lambda linha: linha.get("data_assinatura") or "", reverse=True)
            for linha in entram[:max_porte]:
                linha.update(porte_do_fornecedor(linha.get("compra"), linha.get("fornecedor_ni"), pede))
    except FonteBloqueada as falha:
        bloqueio = str(falha)
        registro.append({"bloqueio": bloqueio})
        avisa(f"coleta parada: {bloqueio}")
        lista = list(linhas.values())
        aplica_decisao_3(lista)
    return {
        "gerado_em": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "fonte": "PNCP, busca pública de contratos e resultado homologado dos itens",
        "parametros": {"sistemas": list(sistemas), "paginas": paginas, "poderes": poderes, "esferas": esferas,
                       "com_porte": com_porte, "max_porte": max_porte},
        "bloqueio": bloqueio,
        "linhas": lista,
        "registro": registro,
    }


def _quartis(valores: list[Decimal]) -> tuple[Decimal, Decimal, Decimal]:
    if len(valores) == 1:
        return valores[0], valores[0], valores[0]
    q1, q2, q3 = statistics.quantiles([float(v) for v in valores], n=4, method="inclusive")
    return tuple(Decimal(str(q)).quantize(Decimal("0.01")) for q in (q1, q2, q3))


def resumo(linhas: list[dict], sistema: str, *, poder: str | None = "L") -> dict:
    """Faixa praticada de um sistema: um ponto por fornecedor (o contrato mais recente), só o que entra na conta e,
    por padrão, só Câmaras. O quartil é o inclusivo, o mesmo da planilha (PERCENTILE do Excel)."""
    pontos = [linha for linha in linhas
              if linha.get("sistema") == sistema and linha.get("entra") is True and linha.get("valor_anual")
              and (poder is None or linha.get("poder") == poder)]
    por_fornecedor: dict[str, dict] = {}
    for linha in sorted(pontos, key=lambda x: x.get("data_assinatura") or ""):
        por_fornecedor[linha.get("fornecedor_ni") or linha["numero_controle_pncp"]] = linha
    escolhidos = list(por_fornecedor.values())
    valores = sorted(Decimal(linha["valor_anual"]) for linha in escolhidos)
    saida = {"sistema": sistema, "nome": NOMES.get(sistema, sistema), "poder": poder, "n": len(valores),
             "contratos_lidos": len(pontos)}
    if valores:
        p25, mediana, p75 = _quartis(valores)
        saida.update({"minimo": valores[0], "p25": p25, "mediana": mediana, "p75": p75, "maximo": valores[-1]})
    saida["pontos"] = [{k: linha.get(k) for k in ("orgao_nome", "uf", "modalidade", "valor_anual", "porte_fornecedor",
                                                  "data_assinatura", "link")}
                       for linha in sorted(escolhidos, key=lambda x: Decimal(x["valor_anual"]))]
    return saida


def reclassifica(dados: dict) -> dict:
    """Refaz a classificação de um json já coletado com as regras de agora, sem rede. O porte fica como estava."""
    for linha in dados["linhas"]:
        linha.update(classifica(linha.get("objeto") or "", linha.get("modalidade") or "", linha.get("sistema_busca")))
    aplica_decisao_3(dados["linhas"])
    dados["reclassificado_em"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    return dados


def carregar(caminho: str | Path) -> list[dict]:
    with open(Path(caminho).expanduser(), encoding="utf-8") as arquivo:
        return json.load(arquivo)["linhas"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m contato.precos.praticados", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="comando", required=True)
    col = sub.add_parser("coletar", help="busca os contratos no PNCP e grava o json")
    col.add_argument("--sistemas", default=",".join(SISTEMAS))
    col.add_argument("--paginas", type=int, default=1)
    col.add_argument("--poderes", default="L", help="L para Câmaras, vazio para todos")
    col.add_argument("--esferas", default="M")
    col.add_argument("--sem-porte", action="store_true")
    col.add_argument("--max-porte", type=int, default=60)
    col.add_argument("--saida", default=None)
    res = sub.add_parser("resumo", help="faixa praticada por sistema, de um json já coletado")
    res.add_argument("arquivo")
    res.add_argument("--todos-os-poderes", action="store_true")
    rec = sub.add_parser("reclassifica", help="refaz a classificação de um json já coletado, sem rede")
    rec.add_argument("arquivo")
    args = parser.parse_args(argv)
    if args.comando == "reclassifica":
        caminho = Path(args.arquivo).expanduser()
        dados = reclassifica(json.loads(caminho.read_text(encoding="utf-8")))
        caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
        entram = sum(1 for linha in dados["linhas"] if linha["entra"])
        print(f"{len(dados['linhas'])} contratos reclassificados, {entram} entram na conta, gravado em {caminho}")
        return 0
    if args.comando == "coletar":
        sistemas = [s.strip() for s in args.sistemas.split(",") if s.strip()]
        desconhecidos = [s for s in sistemas if s not in CATALOGO]
        if desconhecidos:
            parser.error(f"sistema desconhecido: {', '.join(desconhecidos)}")
        saida = Path(args.saida or f"{PASTA_SAIDA}/praticados_{date.today().isoformat()}.json").expanduser()
        saida.parent.mkdir(parents=True, exist_ok=True)
        dados = coletar(sistemas, paginas=args.paginas, poderes=args.poderes or None, esferas=args.esferas or None,
                        com_porte=not args.sem_porte, max_porte=args.max_porte)
        saida.write_text(json.dumps(dados, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
        entram = sum(1 for linha in dados["linhas"] if linha["entra"])
        print(f"{len(dados['linhas'])} contratos lidos, {entram} entram na conta, gravado em {saida}")
        return 1 if dados["bloqueio"] else 0
    linhas = carregar(args.arquivo)
    for sistema in SISTEMAS:
        r = resumo(linhas, sistema, poder=None if args.todos_os_poderes else "L")
        if r["n"]:
            print(f"{r['nome']}: {r['n']} fornecedores, de R$ {r['minimo']} a R$ {r['maximo']} por ano, quartis "
                  f"R$ {r['p25']}, R$ {r['mediana']} e R$ {r['p75']}")
        else:
            print(f"{r['nome']}: nenhum contrato na conta")
    return 0


if __name__ == "__main__":
    sys.exit(main())
