"""A busca fora de Contagem no portal nacional (PNCP) para a base de leitura do redator (item 0.1.4, 19/12/2026).

Palavras do Ramon, 19/12/2026, que valem aqui: "Outro município só é buscado quando Contagem não tiver compra parecida." e "Depois do
material de Contagem, a base de leitura traz também os estudos técnicos, os termos de referência e os contratos de órgãos federais, com a
esfera do órgão guardada em cada um." Decisão 17: "primeiro os municípios de Minas, depois o resto do país, sempre a compra mais parecida
e mais recente que tenha o documento pedido [...] Só entrariam compras de 2024 em diante" (resposta: "independente da 16, parece fazer
sentido."). Decisão 18: documentos de órgãos federais buscados pelo objeto na hora de escrever, com tudo o que for baixado guardado para a
próxima vez (resposta: "sim"). Decisão 16: buscar fora também quando Contagem tem compra parecida mas não tem o tipo de documento pedido
(resposta do Ramon, 19/12/2026: "Decisão 16: busca fora. Mas existe mesmo isso? Compra feita com parte faltando?", que o coordenador
traduziu em chave ligada por padrão, DECISAO_16 abaixo).

Para que serve: dar à redação dos passos 3, 5 e 8 o estudo técnico, o termo de referência ou o edital de uma compra parecida que Contagem
nunca fez, ou que fez sem o documento pedido, e os do órgão federal.
O que consome: a busca de texto do portal (https://www.pncp.gov.br/api/search/, medida em 19/12/2026: q com as palavras em AND, filtros ufs,
esferas, anos, modalidades, poderes, municipios e tipos_documento, 0,1 a 0,5 s por pedido), a lista de arquivos de cada compra
(/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}/arquivos) e o arquivo (.../arquivos/{n}), sempre no host com www, que é o que serve o
certificado certo, com a conferência ligada. As operações do banco são as de contato/compra_de_fora.py e a base de leitura.
Quem usa: o leitor de fora da rede privada (scripts/busca_fora_de_contagem.py), antes de a redação escrever.
Como se prova: tests/test_busca_fora_de_contagem.py (respostas gravadas, sem rede) e a prova real em scripts/prova_da_busca_fora_de_contagem.py
contra scripts/gabarito_da_busca_fora_de_contagem.py, escrito antes.

Entrada: o usuário, o tipo do documento (estudo_tecnico, termo_de_referencia ou edital) e o objeto da compra nova.
Processamento:
1- Pergunta ao banco a base de leitura (base_de_leitura.buscar). O sinal diz se Contagem tem compra parecida e se ela tem o tipo pedido.
2- Municipal: roda quando Contagem não tem compra parecida, ou (Decisão 16) quando tem e a parecida não tem o tipo pedido. Busca primeiro nos
   municípios de Minas (ufs=MG, esferas=M) e, se nenhuma compra serve, no resto do país (esferas=M), só de 2024 em diante (anos=2024...).
3- Federal: roda sempre (Decisão 18), com esferas=F, sem UF, pelo mesmo caminho. O tipo contrato (contrato assinado de órgão federal) só tem esta etapa: busca com tipos_documento=contrato, lista os arquivos em /orgaos/{cnpj}/contratos/{ano}/{seq}/arquivos (tipoDocumentoNome "Contrato"), grava a compra com a chave CNPJ-2-SEQ/ANO e o arquivo inteiro como uma parte só do tipo contrato.
4- Cada etapa: o portal só aceita as palavras em AND, então o banco devolve as palavras do pedido da mais rara para a mais comum (pelos pesos
   da base de leitura) e a busca pede as 3 mais raras, depois 2, depois 1, até o portal devolver compra. Duas páginas de 50, pela relevância do
   portal. O banco mede a semelhança do objeto de cada candidata pela medida da base de leitura. Ficam as de semelhança igual ou maior que
   LIMIAR_DE_COMPRA_PARECIDA, de órgão que não é da lista do cliente, não cancelada e de 2024 em diante, em ordem de semelhança e, a igual,
   da publicação mais recente (ORDEM_DA_ESCOLHA, pergunta aberta na devolução do PR).
5- Para cada candidata, em ordem, até MAXIMO_DE_COMPRAS_TENTADAS: se o banco já a tem, usa o que ele tem (nenhum pedido ao portal). Senão
   pede a lista de arquivos e baixa os do tipo pedido no portal (estudo técnico: 7 e 30, termo de referência: 4, 31, 6 e 32, edital: 2), os de outro tipo cujo título diz que são o documento pedido e, depois deles, o arquivo do edital (o termo e o estudo costumam ir dentro dele),
   no máximo MAXIMO_DE_ARQUIVOS_POR_COMPRA. Lê o texto (quem chama diz como, e a guarda de qualidade pode recusar), separa em partes pela
   mesma regra do banco e grava a compra com a origem, a esfera, o município e a UF, o documento, o texto e as partes, mesmo quando o tipo
   não aparece, para a próxima busca não baixar de novo. A compra serve quando tem parte SEGURA do tipo pedido. A primeira que serve fecha
   a etapa.
6- Uma requisição por vez, 3 s depois da resposta anterior, e a busca para no primeiro 401, 403, 429, 451 ou 5xx e na primeira página de
   verificação, como o leitor dos documentos. Conexão derrubada (o portal faz isso de vez em quando) é tentada uma vez de novo.
7- Nada que falhe aqui derruba a resposta de Contagem: se o portal falhar, a resposta de Contagem sai como estava e traz
   `busca_fora.rodou = false` com o motivo no `aviso`.
Saída: a resposta da base de leitura (depois da gravação, quando gravou algo) mais `busca_fora`: {"rodou", "aviso", "pedidos_ao_portal",
"grupos": [{"grupo", "etapa", "motivo_de_rodar", "achou", "chave_compra", "ja_guardada", "tentadas", "palavras_usadas"}]}. O material de fora vem
em `outra_esfera`, com origem, esfera, município e UF em cada compra e em cada trecho, e nunca na lista de Contagem.
"""
from __future__ import annotations

import datetime as dt
import re
import urllib.error
import urllib.parse
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from contato import correcao_das_partes
from contato import documentos_da_compra_leitor as leitor
from contato import partes_do_documento_da_compra as partes
from contato import referencia_ao_plano
from contato.base_de_leitura import LIMIAR_DE_COMPRA_PARECIDA
from contato.depois_do_texto_novo import MAXIMO_DO_TEXTO
from contato.nome_do_arquivo_da_compra import documento_do_titulo

HOST = "https://www.pncp.gov.br"
URL_BUSCA = HOST + "/api/search/"
URL_COMPRA = HOST + "/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}"
URL_CONTRATO = HOST + "/api/pncp/v1/orgaos/{cnpj}/contratos/{ano}/{seq}"
PRIMEIRO_ANO = 2024
DECISAO_16 = True                    # buscar fora também quando Contagem tem compra parecida sem o tipo pedido (Ramon, 19/12/2026)
PAGINAS_POR_BUSCA = 2
TAMANHO_DA_PAGINA = 50
PALAVRAS_DA_BUSCA = (3, 2, 1)
MAXIMO_DE_COMPRAS_TENTADAS = 5      # teto de 5 compras tentadas por etapa, definido pelo coordenador em 19/12/2026
MAXIMO_DE_ARQUIVOS_POR_COMPRA = 3
MAXIMO_DO_ARQUIVO_BYTES = leitor.MAXIMO_DO_ARQUIVO_BYTES
MAXIMO_DA_RESPOSTA_BYTES = 8 * 1024 * 1024
ORDEM_DA_ESCOLHA = ("semelhanca", "publicacao_mais_recente")
TIPOS_NO_PORTAL = {partes.ESTUDO_TECNICO: (7, 30), partes.TERMO_DE_REFERENCIA: (4, 31, 6, 32), partes.EDITAL: (2,)}
ESFERA_POR_CODIGO = {"M": "municipal", "E": "estadual", "F": "federal", "D": "distrital"}
OP_COMPRA, OP_SEMELHANCA, OP_GUARDADAS = "compra_de_fora.gravar", "compra_de_fora.semelhanca", "compra_de_fora.guardadas"

Banco = Callable[[str, dict], Any]
Baixar = Callable[[str, int], tuple[int, bytes, bool]]
LerTexto = Callable[[bytes], "str | referencia_ao_plano.TextoLido"]   # quem devolve só o texto não sabe dizer se ficou documento de fora
AceitaTexto = Callable[[str], bool]


class PortalFora(RuntimeError):
    """O portal não respondeu (conexão derrubada duas vezes, resposta que não é JSON). A busca fora para, e a resposta de Contagem sai."""


def _texto_do_pdf_ou_zip(corpo: bytes) -> referencia_ao_plano.TextoLido:
    return referencia_ao_plano.texto_do_arquivo(corpo)


@dataclass
class Contexto:
    banco: Banco
    baixar: Baixar
    ritmo: leitor.Ritmo
    ler_texto: LerTexto = _texto_do_pdf_ou_zip
    aceita_texto: AceitaTexto = lambda texto: bool(texto.strip())
    ano_de_hoje: int = field(default_factory=lambda: dt.date.today().year)
    pedidos: int = 0

    def pedir(self, url: str, maximo: int) -> tuple[int, bytes, bool]:
        """Um GET com a espera de 3 s antes. Para no que o leitor dos documentos para, e tenta de novo uma vez só a conexão derrubada."""
        for tentativa in (1, 2):
            self.ritmo.esperar()
            self.pedidos += 1
            try:
                codigo, corpo, grande = self.baixar(url, maximo)
            except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as erro:
                self.ritmo.respondeu()
                if tentativa == 2:
                    raise PortalFora(f"o portal derrubou a conexao duas vezes ({type(erro).__name__}) em {url.split('?')[0]}") from None
                continue
            self.ritmo.respondeu()
            leitor._conferir(url.split("?")[0], codigo, corpo)
            return codigo, corpo, grande
        raise AssertionError("inalcancavel")

    def json(self, url: str, maximo: int = MAXIMO_DA_RESPOSTA_BYTES) -> Any:
        codigo, corpo, _ = self.pedir(url, maximo)
        if codigo == 204:
            return []
        if codigo != 200:
            raise PortalFora(f"o portal respondeu HTTP {codigo} em {url.split('?')[0]}")
        try:
            return json.loads(corpo)
        except ValueError:
            raise PortalFora(f"o portal devolveu algo que nao e JSON em {url.split('?')[0]}") from None


# ------------------------------------------------------------------------------------------------------------------ o portal

def url_da_busca(palavras: list[str], filtros: dict[str, str], pagina: int, registro: str = "edital") -> str:
    anos = "|".join(str(a) for a in range(PRIMEIRO_ANO, dt.date.today().year + 1))
    parametros = {"q": " ".join(palavras), "tipos_documento": registro, "status": "todos", "anos": anos,
                  "tam_pagina": TAMANHO_DA_PAGINA, "pagina": pagina, **filtros}
    return f"{URL_BUSCA}?{urllib.parse.urlencode(parametros)}"


def compra_do_item(item: dict) -> dict | None:
    """A compra que um item da busca descreve, no formato de compra_de_fora.gravar. Item sem o que a gravação exige fica de fora."""
    chave, esfera = item.get("numero_controle_pncp"), ESFERA_POR_CODIGO.get(item.get("esfera_id"))
    cnpj, uf = item.get("orgao_cnpj"), item.get("uf")
    if not (chave and esfera and cnpj and uf and re.fullmatch(r"\d{14}-[12]-\d+/\d{4}", chave)):
        return None
    ibge = str(item.get("codigo_ibge") or "")
    mod = item.get("modalidade_licitacao_id")
    return {
        "chave_origem": chave, "cnpj_orgao": cnpj, "orgao": item.get("orgao_nome"), "unidade": item.get("unidade_nome"),
        "unidade_codigo": item.get("unidade_codigo"), "ano_da_compra": int(item["ano"]) if str(item.get("ano", "")).isdigit() else None,
        "numero_da_compra": item.get("numero"), "modalidade": int(mod) if str(mod or "").isdigit() else None,
        "modalidade_nome": item.get("modalidade_licitacao_nome"), "objeto": " ".join(str(item.get("description") or "").split()),
        "situacao": item.get("situacao_nome"), "cancelada": 1 if item.get("cancelado") else 0,
        "publicada_em": item.get("data_publicacao_pncp"), "atualizada_no_portal_em": item.get("data_atualizacao_pncp"),
        "link_do_portal": f"https://pncp.gov.br/app/{'contratos' if '-2-' in chave else 'editais'}/{cnpj}/{chave.split('/')[1]}/{int(chave.split('-')[2].split('/')[0])}",
        "esfera": esfera, "municipio": item.get("municipio_nome"), "uf": uf, "codigo_ibge": ibge if re.fullmatch(r"\d{7}", ibge) else None}


def _candidatas(ctx: Contexto, palavras: list[dict], filtros: dict[str, str], registro: str = "edital") -> tuple[list[dict], list[str]]:
    """As compras que o portal devolve para as palavras mais raras do pedido: 3, depois 2, depois 1, até devolver alguma."""
    for quantas in PALAVRAS_DA_BUSCA:
        usadas = [p["palavra"] for p in palavras[:quantas]]
        if not usadas:
            continue
        itens: list[dict] = []
        for pagina in range(1, PAGINAS_POR_BUSCA + 1):
            dado = ctx.json(url_da_busca(usadas, filtros, pagina, registro))
            lote = dado.get("items") or []
            itens += lote
            if len(lote) < TAMANHO_DA_PAGINA or len(itens) >= int(dado.get("total") or 0):
                break
        compras = {c["chave_origem"]: c for c in (compra_do_item(i) for i in itens) if c}
        if compras:
            return list(compras.values()), usadas
    return [], [p["palavra"] for p in palavras[:1]]


# ----------------------------------------------------------------------------------------------------------- baixar e gravar

def _baixar_e_gravar(ctx: Contexto, compra: dict, tipo: str) -> bool:
    """Baixa os arquivos do tipo pedido da compra, grava tudo e diz se saiu parte segura do tipo. Nada é gravado quando nenhum arquivo foi lido."""
    cnpj, ano, seq = compra["chave_origem"][:14], int(compra["chave_origem"].split("/")[1]), int(compra["chave_origem"].split("-")[2].split("/")[0])
    contrato = tipo == partes.CONTRATO
    base = (URL_CONTRATO if contrato else URL_COMPRA).format(cnpj=cnpj, ano=ano, seq=seq)
    lista = ctx.json(base + "/arquivos", leitor.MAXIMO_DA_LISTA_BYTES)
    if not isinstance(lista, list):
        return False
    if contrato:   # a lista de arquivos do contrato não traz o id do tipo nem statusAtivo: o tipo é o nome "Contrato"
        do_tipo = lambda a: partes.dobra(str(a.get("tipoDocumentoNome") or "")).strip() == "contrato"  # noqa: E731
    else:
        # O termo de referência e o estudo técnico quase sempre vão dentro do PDF do edital (medido em 19/12/2026: 14 de 15 compras federais
        # de computadores só listavam um arquivo "Edital"), então o arquivo do edital também é lido, depois dos arquivos do tipo pedido.
        ids = TIPOS_NO_PORTAL[tipo] + (() if tipo == partes.EDITAL else TIPOS_NO_PORTAL[partes.EDITAL])
        # O termo e o estudo também saem com outro tipo ("Outros Documentos"), e aí o título é que diz (24/12/2026).
        do_tipo = lambda a: a.get("statusAtivo", True) is not False and (a.get("tipoDocumentoId") in ids or documento_do_titulo(a.get("titulo")) == tipo)  # noqa: E731
    escolhidos = sorted((a for a in lista if isinstance(a, dict) and do_tipo(a) and isinstance(a.get("sequencialDocumento"), int)),
                        key=lambda a: (ids.index(a["tipoDocumentoId"]) if not contrato and a.get("tipoDocumentoId") in ids else 0,
                                       a["sequencialDocumento"]))[:MAXIMO_DE_ARQUIVOS_POR_COMPRA]
    lidos: list[tuple[dict, bytes, referencia_ao_plano.TextoLido]] = []
    for arquivo in escolhidos:
        codigo, corpo, grande = ctx.pedir(f"{base}/arquivos/{arquivo['sequencialDocumento']}", MAXIMO_DO_ARQUIVO_BYTES)
        if codigo != 200 or grande or not corpo:
            continue
        try:
            lido = ctx.ler_texto(corpo)
        except referencia_ao_plano.ArquivoIlegivel:
            continue
        if isinstance(lido, str):
            lido = referencia_ao_plano.TextoLido(None, lido)
        if ctx.aceita_texto(lido.texto):
            lidos.append((arquivo, corpo, lido))
    if not lidos:
        return False
    ctx.banco(OP_COMPRA, {"compra": compra})
    ctx.banco("documentos_da_compra.gravar", {
        "chave_compra": compra["chave_origem"], "atualizada_no_portal_em": compra.get("atualizada_no_portal_em"),
        "arquivos_na_lista": len(lista), "completa": False, "arquivos": [
            {"sequencial_documento": a["sequencialDocumento"], "tipo_id": a.get("tipoDocumentoId"), "tipo_nome": a.get("tipoDocumentoNome"),
             "titulo": a.get("titulo"), "tamanho_bytes": len(corpo), "situacao": "nao_citou",
             "motivo": referencia_ao_plano.aviso_dos_de_fora(lido.documentos_de_fora)} for a, corpo, lido in lidos]})
    documentos = []
    for arquivo, _, lido in lidos:
        sequencial = arquivo["sequencialDocumento"]
        ctx.banco("documentos_da_compra.gravar_texto", {"chave_compra": compra["chave_origem"], "sequencial_documento": sequencial, "texto": lido.texto,
                                                        **({"cortado_na_leitura": True} if lido.documentos_de_fora else {})})
        texto = lido.texto.replace("\x00", "")[:MAXIMO_DO_TEXTO]   # as partes saem do texto como o banco o guarda
        # o contrato é uma parte só, do arquivo inteiro: o portal já disse que o arquivo é o contrato, e a separação não procura contrato
        separadas = ([partes.Parte(partes.CONTRATO, 1, len(partes.paginas_do_texto(texto)), arquivo.get("titulo"), partes.SEGURA, None)]
                     if contrato else correcao_das_partes.separar_documento(compra["chave_origem"], sequencial, texto, cortado=partes.parou_no_teto(texto, MAXIMO_DO_TEXTO),
                                                                               objeto=compra.get("objeto"), fracao=partes.FRACAO_DO_OBJETO_DE_FORA))
        documentos.append({"sequencial_documento": sequencial, "versao_da_regra": partes.VERSAO_DA_REGRA, "partes": [
            {**p.como_dicionario(), "texto": partes.texto_da_parte(texto, p)} for p in separadas]})
    ctx.banco("partes_do_documento_da_compra.gravar", {"chave_compra": compra["chave_origem"], "documentos": documentos})
    return any(p["tipo"] == tipo and p["separacao"] == partes.SEGURA for d in documentos for p in d["partes"])


def _etapa(ctx: Contexto, objeto: str, tipo: str, palavras: list[dict], filtros: dict[str, str]) -> dict:
    achadas, usadas = _candidatas(ctx, palavras, filtros, "contrato" if tipo == partes.CONTRATO else "edital")
    resultado = {"achou": False, "chave_compra": None, "ja_guardada": False, "tentadas": [], "palavras_usadas": usadas}
    candidatas = [c for c in achadas if not c["cancelada"] and (c["ano_da_compra"] or 0) >= PRIMEIRO_ANO]
    if not candidatas:
        return resultado
    medidas = ctx.banco(OP_SEMELHANCA, {"objeto": objeto, "candidatas": [
        {"chave_compra": c["chave_origem"], "objeto": c["objeto"] or "", "cnpj_orgao": c["cnpj_orgao"]} for c in candidatas[:200]]})["candidatas"]
    por_chave = {m["chave_compra"]: m for m in medidas}
    serve = [c for c in candidatas if c["chave_origem"] in por_chave and not por_chave[c["chave_origem"]]["de_contagem"]
             and por_chave[c["chave_origem"]]["semelhanca"] >= LIMIAR_DE_COMPRA_PARECIDA]
    serve.sort(key=lambda c: (-por_chave[c["chave_origem"]]["semelhanca"], _de_cabeca_para_baixo(c.get("publicada_em")), c["chave_origem"]))
    guardadas = ctx.banco(OP_GUARDADAS, {"chaves": [c["chave_origem"] for c in serve]})["guardadas"]
    for compra in serve:
        if len(resultado["tentadas"]) >= MAXIMO_DE_COMPRAS_TENTADAS:
            break
        chave = compra["chave_origem"]
        if chave in guardadas:
            if tipo in guardadas[chave]["tipos_seguros"]:
                return {**resultado, "achou": True, "chave_compra": chave, "ja_guardada": True}
            continue
        resultado["tentadas"].append(chave)
        if _baixar_e_gravar(ctx, compra, tipo):
            return {**resultado, "achou": True, "chave_compra": chave}
    return resultado


def _de_cabeca_para_baixo(data: str | None) -> str:
    """Chave de ordenação para a data mais recente vir primeiro dentro da mesma semelhança (data ISO, sem data por último)."""
    return "".join(chr(0x10FFFF - ord(c)) for c in (data or "")) + "\U0010FFFF"


# --------------------------------------------------------------------------------------------------------------------- busca

def _ja_guardado(resposta: dict, esfera: str, tipo: str) -> str | None:
    for c in resposta["outra_esfera"]["compras_parecidas"]:
        if c.get("origem") == "busca_fora" and c.get("esfera") == esfera and c.get("tem_documento_do_tipo"):
            return c["chave_compra"]
    return None


def buscar(ctx: Contexto, usuario_id: int, *, tipo: str, objeto: str, limite: int | None = None,
           buscar_fora_se_faltar_o_tipo: bool = DECISAO_16, incluir_federal: bool = True,
           incluir_municipal: bool = True) -> dict:
    """A base de leitura e, quando as regras mandam, o material de fora. O erro do portal nunca derruba a resposta de Contagem."""
    pedido = {"usuario_id": usuario_id, "tipo": tipo, "objeto": objeto, **({"limite": limite} if limite else {})}
    resposta = ctx.banco("base_de_leitura.buscar", pedido)
    sinal = resposta["sinal"]
    grupos: list[dict] = []
    aviso = None
    gravou = False
    incluir_municipal = incluir_municipal and tipo != partes.CONTRATO   # contrato só de órgão federal (texto aprovado em 19/12/2026)
    quero_municipal = incluir_municipal and not sinal["contagem_tem_compra_parecida"]
    motivo = "Contagem nao tem compra parecida"
    if incluir_municipal and not quero_municipal and buscar_fora_se_faltar_o_tipo and not sinal["tem_documento_do_tipo"]:
        quero_municipal, motivo = True, "Contagem tem compra parecida, mas nao tem o tipo de documento pedido (Decisao 16)"
    pedidos = [("municipal", etapa, filtros, motivo) for etapa, filtros in
               (("MG", {"ufs": "MG", "esferas": "M"}), ("Brasil", {"esferas": "M"}))] if quero_municipal else []
    if incluir_federal:
        pedidos.append(("federal", "federal", {"esferas": "F"}, "documento de orgao federal, sempre (Decisao 18)"))
    palavras: list[dict] | None = None
    feitos: set[str] = set()
    try:
        for grupo, etapa, filtros, porque in pedidos:
            if grupo in feitos:
                continue
            guardada = _ja_guardado(resposta, "municipal" if grupo == "municipal" else "federal", tipo)
            if guardada:
                grupos.append({"grupo": grupo, "etapa": "guardado", "motivo_de_rodar": porque, "achou": True, "chave_compra": guardada,
                               "ja_guardada": True, "tentadas": [], "palavras_usadas": []})
                feitos.add(grupo)
                continue
            if palavras is None:
                palavras = ctx.banco(OP_SEMELHANCA, {"objeto": objeto, "candidatas": []})["palavras_do_pedido"]
            if not palavras:
                aviso = "o objeto nao tem palavra que o portal entenda"
                break
            r = _etapa(ctx, objeto, tipo, palavras, filtros)
            grupos.append({"grupo": grupo, "etapa": etapa, "motivo_de_rodar": porque, **r})
            if r["achou"]:
                feitos.add(grupo)
                gravou = gravou or not r["ja_guardada"]
    except (leitor.FonteRecusou, PortalFora) as erro:
        aviso = f"a busca fora de Contagem nao rodou ate o fim: {erro}"
    if gravou:
        resposta = ctx.banco("base_de_leitura.buscar", pedido)
    resposta["busca_fora"] = {"rodou": aviso is None, "aviso": aviso, "pedidos_ao_portal": ctx.pedidos, "grupos": grupos}
    return resposta
