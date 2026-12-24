"""A entrega, na hora, do edital parecido de outro órgão ao redator (item 0.1.9 do fluxo da compra, Decisões 121, 123 e 124, 23/12/2026).

Para que serve: quando Contagem não tem compra parecida, o servidor vê até 3 compras de outros órgãos e escolhe uma, e o texto do edital dela
vai na hora ao redator (o programa que escreve o documento) como modelo. Nada fica em fila e nada é gravado em banco. Frases do Ramon:
"desde que o texto seja imediatamente disponibilizado para o redator utilizar. Adicionar no banco de dados por adicionar não faz sentido."
(22/12/2026, 16:07:01), "Se não é entregue documento lixo nada a ver e, consequentemente, o redator usa o lixo para redigir." (22/12/2026,
16:11:17) e "Se as três compras de outros órgãos gastarem os mesmos oito segundos para vir, está tudo bem" (23/12/2026).
O que consome: a busca de compras de outros órgãos (atrás de uma interface, ver Buscar: no banco da captação, ou no arquivo do dia
quando CONTATO_ENTREGA_BALDE_DO_INDICE está preenchida), o juiz de contato/juiz_da_base_de_leitura.py
(Haiku 5.5) e o portal nacional (a lista de arquivos da compra escolhida e o arquivo).
Quem usa: a página das 3 compras, só quando Contagem não tem compra parecida, e o redator. As duas pela chamada direta da API da Lambda.
Como se prova: tests/test_entrega_do_edital_de_fora.py (sem rede) e scripts/prova_da_entrega_do_edital_de_fora.py (no ar, com o modo de
prova, que grava as 10 primeiras, a ordem das 3 e o texto de cada pedido para outro modelo julgar).

São três operações:
edital_de_fora.sugerir. Entrada: {"objeto", "forma" (opcional, a forma do pedido, um dos nomes de FORMAS, com o fim "_registro_de_precos"
quando for registro de preços), "documento" (opcional, um de DOCUMENTOS, e sem ele vale "edital"), "prova" (opcional, verdadeiro devolve
também as 10 primeiras)}.
1- Uma busca só devolve as compras parecidas em ordem, só com o registro que tem o documento pedido: a compra (também a que a captação só
   conhece pelo contrato, com a chave da compra), ou o contrato quando o documento é o contrato. Saem as de órgão da própria cidade do cliente, as sem chave de compra no portal e as
   que a regra da forma recusa (contato/formas_que_servem.json, um parâmetro só). Sem a forma do pedido a regra não tem como valer, e a
   resposta diz isso em regra_da_forma. Ficam as primeiras (30 no ar, ver as_que_o_modelo_le), com as que têm o documento na frente (Decisão 203, ver _posto). A compra que
   uma consulta anterior já olhou leva tem_o_documento, verdadeiro ou falso, e a página avisa no cartão quando é falso.
2- O juiz escolhe a primeira das 3 entre as que leu, em 3 perguntas ao mesmo tempo, e vale a maioria (Decisão 218), ou "nenhuma". Aí compras vem vazia, e as 3 primeiras da busca vão em recusadas_pelo_juiz,
   para quem chama mostrar ou não: em 2 de 40 pedidos de 22/12/2026 o juiz recusou uma lista cuja primeira servia. Se o juiz falha, compras também
   vem vazia, porque a primeira da busca erra 5 em cada 16 (22/12/2026), e as 3 primeiras vão em primeiras_da_busca. A página as mostra sem
   nenhuma selecionada, em vez de uma tela vazia, como na Decisão 193 (23/12/2026, "193 Sim.").
3- A busca completa com as 2 seguintes, na ordem dela. O juiz não conferiu essas 2, e escolhida_pelo_juiz diz qual é qual.
Saída: {"situacao": "encontradas", "nenhuma", "busca_falhou" ou "juiz_falhou", "compras" (de 0 a 3), "juiz", "custo_do_modelo_usd",
"tempos_ms", "regra_da_forma"}. Não vai ao portal.

edital_de_fora.texto. Entrada: {"chave"} da compra que o servidor escolheu e "documento" (opcional, como acima).
1- Pede ao portal a lista de arquivos da compra, pega o documento pedido (documento_da_lista) e baixa o arquivo. O robô é o de sempre: identificado, 3 s
   entre dois pedidos e parada na recusa.
2- O texto sai do PDF pelo pdfium (pypdfium2), do DOCX e do ZIP com PDF ou DOCX dentro. O escaneado e o texto ilegível não são entregues.
Saída: {"situacao": uma de SITUACOES_DO_TEXTO, "chave", "documento", "texto", "tempos_ms"}. Só a "entregue" traz texto.
Antes do portal ela olha o depósito de 1 dia (contato/deposito_de_um_dia.py), e "de_onde" diz se o texto veio do "deposito" ou do "portal".

edital_de_fora.adiantar (Decisão 149, 23/12/2026). Entrada: {"chaves" (de 1 a 3, na ordem dos cartões) e "documento"}. A página das 3 compras a
dispara ao mostrar os cartões, sem esperar a resposta (InvocationType Event).
Ela baixa o texto de cada compra, na ordem dos cartões, e o deixa no depósito para o clique. Os 3 s entre pedidos valem para todos eles.
A conta tem 10 vagas de execução, e por isso só uma preparação roda por vez: a que acha outra rodando sai na hora, e aquele servidor
espera o download no clique, como antes. Ela não começa download novo depois de TEMPO_DA_PREPARACAO_S.
"""
from __future__ import annotations

import functools
import json
import os
import re
import sys
import time
import urllib.error
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any

from contato import deposito_de_um_dia, nuvem
from contato import juiz_da_base_de_leitura as juiz
from contato import outros_nomes
from contato import qualidade_do_texto as qualidade
from contato import referencia_ao_plano as arquivos

OP_SUGERIR = "edital_de_fora.sugerir"
OP_TEXTO = "edital_de_fora.texto"
OP_ADIANTAR = "edital_de_fora.adiantar"
CAMPOS = {OP_SUGERIR: {"objeto", "forma", "documento", "prova"}, OP_TEXTO: {"chave", "documento"},
          OP_ADIANTAR: {"chaves", "documento"}}
OP_DA_BUSCA = "compras_parecidas.buscar"
TOQUE = {"toque": "edital_de_fora"}
VARIAVEL_FUNCAO_DA_BUSCA = "CONTATO_ENTREGA_FUNCAO_DA_BUSCA"
VARIAVEL_PARAMETRO_DO_JUIZ = "CONTATO_ENTREGA_PARAMETRO_DO_JUIZ"
VARIAVEL_BALDE_DO_INDICE = "CONTATO_ENTREGA_BALDE_DO_INDICE"   # com ela a busca lê o arquivo, e sem ela pergunta ao banco da captação
VARIAVEL_BALDE = "CONTATO_ENTREGA_BALDE"
TEMPO_DA_PREPARACAO_S = 30.0      # três editais de tamanho comum levam uns 22 s (conta sobre a medida de 23/12/2026)
PASSAGEIRAS = ("portal_recusou", "portal_falhou")   # não se guardam: a próxima tentativa pode dar certo
CANDIDATAS_DO_JUIZ = 10
CANDIDATAS_COM_A_CHAVE = 20       # com VARIAVEL_LE_20 em "1", ligada no Terraform pela Decisão 206 (23/12/2026)
VARIAVEL_LE_20 = "CONTATO_ENTREGA_LE_20"
# Duas formas de a compra de maior nota chegar ao modelo mesmo sendo de fora de Minas (Decisão 218, 23/12/2026). Ler 30 está
# ligada no Terraform, e a reserva não (Decisão 219, depois do julgamento cego). Minas continua na frente da lista nas duas (Decisão 17).
VARIAVEL_LE_30, CANDIDATAS_COM_30 = "CONTATO_ENTREGA_LE_30", 30
VARIAVEL_RESERVA, LUGARES_DA_NOTA = "CONTATO_ENTREGA_RESERVA_8", 8
# A busca também com 3 a 5 outros nomes do pedido, escritos pelo modelo (contato/outros_nomes.py, Decisão 219). Desligada até o julgamento cego.
VARIAVEL_OUTROS_NOMES = "CONTATO_ENTREGA_OUTROS_NOMES"
TEMPO_DOS_NOMES_S = 2.5           # contado do começo do pedido: passou disso, a busca segue só com o pedido original
TEMPO_DAS_BUSCAS_DOS_NOMES_S = 2.5   # as buscas dos nomes, todas juntas: a que não acabou fica de fora, para sobrar tempo ao modelo
QUANTAS_DEVOLVE = 3
LIMITE_POR_GRUPO = 20             # o máximo da busca, o mesmo da medida de 22/12/2026
TEMPO_DA_BUSCA_S = 20.0
TEMPO_DO_MODELO_S = 15.0          # com 30 compras a resposta mais longa de 1.107 levou uns 8,4 s, e o limite geral é 8
PRAZO_DO_PEDIDO_S = 18.0          # do começo do pedido ao fim do modelo. A página para aos 19,5 s, e no estouro ela ainda recebe as 3 da busca
MAX_TOKENS_DE_FORA = 3000         # a resposta mais longa de 1.107, com 20 e 30 compras, teve 2.080 tokens. O limite geral é 1.000
TAMANHO_DO_OBJETO = (3, 2000)
CIDADE_DO_CLIENTE = ("contagem", "MG")
EDITAL = "edital"
TIPO_EDITAL, TIPO_AVISO, TIPO_OUTROS = 2, 1, 16   # o tipoDocumentoId do portal: o edital, o aviso de contratação direta e os outros
DOCUMENTOS = {EDITAL: TIPO_EDITAL, "termo_de_referencia": 4, "estudo_tecnico": 7, "contrato": 12}
COMPRA, CONTRATO = "compra", "contrato"   # o registro do portal: o pedido de contrato quer o contrato, e os outros documentos a compra
URL_CONTRATO = "https://www.pncp.gov.br/api/pncp/v1/orgaos/{cnpj}/contratos/{ano}/{seq}"
MAXIMO_DO_ARQUIVO_BYTES = 30 * 1024 * 1024
MAXIMO_DE_PAGINAS = 1000
MAXIMO_DO_TEXTO = 1_500_000       # o mesmo teto de contato/documentos_da_compra.py: a resposta cabe nos 6 MB da Lambda
SITUACOES = ("encontradas", "nenhuma", "busca_falhou", "juiz_falhou")
SITUACOES_DO_TEXTO = ("entregue", "portal_recusou", "portal_falhou", "sem_documento", "grande_demais", "sem_texto")
# A modalidade no portal (codigoModalidadeContratacao) e o nome que a regra da forma usa
FORMAS = {1: "leilao_eletronico", 2: "dialogo_competitivo", 3: "concurso", 4: "concorrencia_eletronica", 5: "concorrencia_presencial",
          6: "pregao_eletronico", 7: "pregao_presencial", 8: "dispensa", 9: "inexigibilidade", 10: "manifestacao_de_interesse",
          11: "pre_qualificacao", 12: "credenciamento", 13: "leilao_presencial"}
CHAVE = re.compile(r"^([0-9A-Z]{14})-([12])-(\d+)/(\d{4})$")   # 1 é a compra e 2 é o contrato
REGISTRO_DE_PRECOS = "_registro_de_precos"
LICITACAO = {"pregao_eletronico", "pregao_presencial", "concorrencia_eletronica", "concorrencia_presencial"}
ARQUIVO_DA_REGRA = Path(__file__).resolve().parent / "formas_que_servem.json"

# A interface da busca: recebe o objeto e o registro do portal que serve (COMPRA ou CONTRATO) e devolve só esse registro, de outros órgãos, do
# primeiro a ser tentado para o último. Cada um traz chave (a do registro), objeto, orgao, municipio, uf, semelhanca e forma (uma das formas
# de FORMAS, ou None quando a busca não sabe). Trocar a arquitetura da busca é escrever outra função com esta assinatura e apontar BUSCA_PADRAO para ela.
Buscar = Callable[[str, str], list[dict[str, Any]]]
Baixar = Callable[[str, int], tuple[int, bytes, bool]]


class EntradaInvalida(ValueError):
    """O pedido não segue o formato combinado."""


class BuscaFalhou(RuntimeError):
    """A busca não respondeu ou passou do tempo dela."""


# ---------- a regra da forma ----------

def _formas_validas() -> set[str]:
    return {f + fim for f in FORMAS.values() for fim in ("", REGISTRO_DE_PRECOS)}


def ler_regra(caminho: Path = ARQUIVO_DA_REGRA) -> dict[str, Any]:
    """A regra da forma: em quais documentos a forma exclui, e os grupos de formas que não se misturam. A forma que não está em grupo
    nenhum ficou sem decidir e nunca é excluída, e o registro de preços não separa. Nome fora da lista para na leitura, para um erro de digitação não passar."""
    lida = json.loads(caminho.read_text(encoding="utf-8"))
    regra = {"documentos": lida["documentos_em_que_a_forma_exclui"], "grupos": lida["grupos_que_nao_se_misturam"]}
    erradas = sorted({f for g in regra["grupos"] for f in g} - set(FORMAS.values()) | set(regra["documentos"]) - set(DOCUMENTOS))
    if erradas:
        raise ValueError(f"nomes fora da lista: {erradas}")
    return regra


def serve_a_forma(regra: dict[str, Any], do_pedido: str, da_compra: str | None) -> bool:
    def grupo(forma: str | None) -> int | None:
        return next((i for i, g in enumerate(regra["grupos"]) if (forma or "").removesuffix(REGISTRO_DE_PRECOS) in g), None)

    a, b = grupo(do_pedido), grupo(da_compra)
    return a is None or b is None or a == b


def forma_da_compra(modalidade: Any, registro_de_precos: Any) -> str | None:
    nome = FORMAS.get(modalidade) if isinstance(modalidade, int) else None
    return nome + (REGISTRO_DE_PRECOS if registro_de_precos == 1 else "") if nome else None


# ---------- a busca, atrás da interface ----------

def registro_do(documento: str) -> str:
    return CONTRATO if documento == CONTRATO else COMPRA


def busca_na_captacao(objeto: str, registro: str = COMPRA, *, invocar: Callable[..., Any] | None = None, funcao: str | None = None) -> list[dict[str, Any]]:
    """A busca de hoje: compras_parecidas.buscar da função do banco da captação (contato/compra_parecida_na_captacao.py)."""
    funcao = funcao or os.environ.get(VARIAVEL_FUNCAO_DA_BUSCA, "")
    pedido = {"op": OP_DA_BUSCA, "objeto": objeto, "limite": LIMITE_POR_GRUPO, "registro": registro}
    try:
        r = invocar(funcao, pedido) if invocar else nuvem.invocar(funcao, pedido, leitura_s=TEMPO_DA_BUSCA_S)
    except nuvem.NuvemErro as erro:
        raise BuscaFalhou(str(erro)[:300]) from None
    if not (isinstance(r, dict) and r.get("ok") is True and isinstance(r.get("resultado"), dict)):
        raise BuscaFalhou(str(r.get("erro") if isinstance(r, dict) else type(r).__name__)[:300])
    return _na_interface(r["resultado"]["compras"], registro)


def _na_interface(compras: list[dict[str, Any]], registro: str) -> list[dict[str, Any]]:
    saida = []
    for c in compras:
        chave = (c.get("baixar") or {}).get(registro)
        if chave:   # sem a chave no portal não há arquivo para baixar
            saida.append({"chave": chave["chave"], "objeto": c["objeto"], "orgao": c.get("orgao"), "municipio": c.get("municipio"), "uf": c.get("uf"),
                          "semelhanca": c.get("semelhanca"), "forma": forma_da_compra(c.get("modalidade"), c.get("registro_preco"))})
    return saida


_indice_aberto: Any = None        # o índice fica na memória entre os pedidos, enquanto a função estiver acordada


def _indice_do_arquivo() -> Any:
    from contato import indice_de_fora   # só aqui: com a busca no banco a função não paga a importação do numpy
    global _indice_aberto
    if _indice_aberto is None:
        _indice_aberto = indice_de_fora.Aberto(indice_de_fora.FonteNoS3(os.environ.get(VARIAVEL_BALDE_DO_INDICE, ""), indice_de_fora.PASTA_NO_BALDE))
    return _indice_aberto.indice()


def busca_no_arquivo(objeto: str, registro: str = COMPRA, *, indice: Callable[[], Any] = _indice_do_arquivo) -> list[dict[str, Any]]:
    """A mesma busca lida do arquivo que o programa das 06:00 monta (contato/indice_de_fora.py), dentro desta função e sem banco. Ela só vê o que
    estava no banco da captação quando o arquivo foi montado. No pedido de compra entra também a que só aparece pelo contrato. O edital mora na
    compra, e por isso a chave que sai é a dela. A forma sai desconhecida, porque a linha do contrato não a traz, e a regra da forma não a tira."""
    from contato import compra_parecida_na_captacao, indice_de_fora
    try:
        r = indice_de_fora.buscar(indice(), objeto=objeto, limite=LIMITE_POR_GRUPO, registro=registro, compra_pelo_contrato=registro == COMPRA)
    except compra_parecida_na_captacao.EntradaInvalida as erro:
        raise BuscaFalhou(str(erro)[:300]) from None
    except indice_de_fora.IndiceAusente as erro:
        raise BuscaFalhou(f"o indice nao foi lido: {erro}"[:300]) from None
    return _na_interface(r["compras"], registro)


BUSCA_PADRAO: Buscar = busca_no_arquivo if os.environ.get(VARIAVEL_BALDE_DO_INDICE) else busca_na_captacao


def as_que_o_modelo_le(compras: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Quais compras vão ao modelo, na ordem da busca: as 10 primeiras, 20 com VARIAVEL_LE_20 ou 30 com VARIAVEL_LE_30. Com VARIAVEL_RESERVA, 8
    desses lugares são das de maior nota de qualquer estado, e os outros são das primeiras da busca que sobraram (com as duas, 22 mais 8).
    Com outros nomes a lista já vem com `nota`, e Minas passa para a frente depois da escolha, para não tirar o lugar da busca do pedido."""
    ligada = lambda nome: os.environ.get(nome) == "1"  # noqa: E731
    quantas = CANDIDATAS_COM_30 if ligada(VARIAVEL_LE_30) else CANDIDATAS_COM_A_CHAVE if ligada(VARIAVEL_LE_20) else CANDIDATAS_DO_JUIZ
    com_nomes = any("nota" in c for c in compras)
    minas_na_frente = lambda lidas: sorted(lidas, key=lambda c: c.get("uf") != "MG") if com_nomes else lidas  # noqa: E731
    if not ligada(VARIAVEL_RESERVA):
        return minas_na_frente(compras[:quantas])
    da_nota = sorted(range(len(compras)), key=lambda i: -(compras[i].get("nota", compras[i].get("semelhanca")) or 0.0))[:LUGARES_DA_NOTA]   # no empate, a ordem da busca
    da_busca = [i for i in range(len(compras)) if i not in da_nota][:quantas - LUGARES_DA_NOTA]
    return minas_na_frente([compras[i] for i in sorted(da_nota + da_busca)])


def as_primeiras(compras: list[dict[str, Any]], documento: str, forma: str | None, regra: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """As que podem servir de modelo e vão ao modelo (as_que_o_modelo_le), e o que a regra da forma fez."""
    de_fora = [c for c in compras if ((c.get("municipio") or "").strip().lower(), c.get("uf")) != CIDADE_DO_CLIENTE]
    exclui = documento in regra["documentos"]
    aplicada = exclui and forma is not None
    ficam = [c for c in de_fora if not aplicada or serve_a_forma(regra, forma, c.get("forma"))]
    return as_que_o_modelo_le(ficam), {"a_forma_exclui": exclui, "aplicada": aplicada, "tiradas": len(de_fora) - len(ficam)}


def _posto(compra: dict[str, Any], documento: str, forma: str | None, vistos: dict[str, bool]) -> int:
    """O lugar da compra na ordem: 0 é a que uma consulta anterior abriu, e 4 a que se sabe que não tem (Decisão 203, 23/12/2026).
    Sem consulta anterior, no edital vale a forma: a licitação publica o edital, e a contratação direta quase nunca. Só muda a ordem de quem
    pede licitação ou não disse a forma. Quem pede dispensa ou credenciamento fica com a ordem da busca, para não perder as dele."""
    visto = vistos.get(compra["chave"])
    if visto is not None:
        return 0 if visto else 4
    if documento != EDITAL or (forma is not None and forma.removesuffix(REGISTRO_DE_PRECOS) not in LICITACAO):
        return 2
    da_compra = compra.get("forma")
    return 2 if da_compra is None else 1 if da_compra.removesuffix(REGISTRO_DE_PRECOS) in LICITACAO else 3


def com_o_documento_na_frente(primeiras: list[dict[str, Any]], documento: str, forma: str | None, vistos: dict[str, bool]) -> list[dict[str, Any]]:
    """As mesmas compras, com as que têm o documento na frente. Quem entra na lista não muda, e entre iguais vale a ordem da busca."""
    marcadas = [{**c, "tem_o_documento": vistos[c["chave"]]} if c["chave"] in vistos else c for c in primeiras]
    return sorted(marcadas, key=lambda c: _posto(c, documento, forma, vistos))


# ---------- o portal e o texto ----------

def texto_pelo_pdfium(corpo: bytes) -> str:
    """O texto do PDF pelo pdfium, uma página por \\f. Nos 27 PDFs da amostra de 22/12/2026 ele deu as mesmas palavras do pdftotext (99,8%
    ou mais) e menos tempo na maioria."""
    import pypdfium2  # só aqui: a chamada que termina em "nenhum" não paga a importação
    try:
        pdf = pypdfium2.PdfDocument(corpo)
    except pypdfium2.PdfiumError as erro:
        raise arquivos.ArquivoIlegivel(f"o PDF nao abriu ({erro})") from None
    try:
        paginas = []
        for i in range(min(len(pdf), MAXIMO_DE_PAGINAS)):
            pagina = pdf[i]
            trecho = pagina.get_textpage()
            paginas.append(trecho.get_text_bounded().replace("\r\n", "\n"))
            trecho.close()
            pagina.close()
    except pypdfium2.PdfiumError as erro:
        raise arquivos.ArquivoIlegivel(f"o PDF nao abriu inteiro ({erro})") from None
    finally:
        pdf.close()
    return "\f".join(paginas)


def documento_da_lista(lista: Any, documento: str = EDITAL) -> dict[str, Any] | None:
    """O arquivo ativo do documento pedido, o de número mais alto, porque a retificação entra no portal como arquivo novo, com número maior.
    Entre vários arquivos do tipo edital valem primeiro os que dizem "edital" no título: há órgão que publica o estudo e o termo de
    referência com o tipo do edital (47970769000104-1-000624/2026, lida em 23/12/2026), e há o que publica uma planilha nesse tipo e o edital
    em "outros documentos" (00627781000149-1-000059/2026). A compra direta tem o aviso no lugar do edital, e
    ele só vale com "aviso" no título, porque nesse tipo também saem o ato de autorização e o termo (18715383000140-2-000593/2026)."""
    ativos = sorted((a for a in lista if isinstance(a, dict) and a.get("statusAtivo", True) is not False
                     and type(a.get("sequencialDocumento")) is int), key=lambda a: a["sequencialDocumento"]) if isinstance(lista, list) else []

    def com(tipo: int, palavra: str = "") -> list[dict[str, Any]]:
        return [a for a in ativos if a.get("tipoDocumentoId") == tipo and palavra in str(a.get("titulo") or "").lower()]

    if documento != EDITAL:
        achados = com(DOCUMENTOS[documento])
    else:
        achados = (com(TIPO_EDITAL, "edital") or com(TIPO_OUTROS, "edital") or com(TIPO_EDITAL, "aviso") or com(TIPO_AVISO, "aviso")
                   or com(TIPO_OUTROS, "aviso") or com(TIPO_EDITAL))
    return achados[-1] if achados else None


def _do_portal(base: str, qual: str, baixar: Baixar | None, ritmo: Any,
                   relogio: Callable[[], float]) -> tuple[str, dict[str, Any], str, dict[str, float]]:
    """(situação, documento, texto, tempos) do registro que mora no endereço base: dois pedidos ao portal, a lista e o arquivo."""
    from contato import documentos_da_compra_leitor as leitor
    baixar = baixar or leitor.buscar_do_portal
    tempos: dict[str, float] = {}

    def pede(nome: str, url: str, maximo: int) -> tuple[int, bytes, bool]:
        t = relogio()
        ritmo.esperar()
        tempos["espera_entre_pedidos"] = tempos.get("espera_entre_pedidos", 0.0) + (relogio() - t) * 1000
        t = relogio()
        try:
            return baixar(url, maximo)
        finally:
            ritmo.respondeu()
            tempos[nome] = (relogio() - t) * 1000

    documento: dict[str, Any] = {}
    try:
        codigo, corpo, _ = pede("lista_de_arquivos", base + "/arquivos", leitor.MAXIMO_DA_LISTA_BYTES)
        leitor._conferir("a lista de arquivos", codigo, corpo)
        if codigo not in (200, leitor.HTTP_SEM_CONTEUDO):
            return "portal_falhou", {"motivo": f"HTTP {codigo} na lista de arquivos"}, "", tempos
        arquivo = documento_da_lista(json.loads(corpo) if codigo == 200 else [], qual)
        if arquivo is None:
            return "sem_documento", {}, "", tempos
        numero = arquivo["sequencialDocumento"]
        documento = {"sequencial": numero, "titulo": arquivo.get("titulo"), "tipo": arquivo.get("tipoDocumentoNome"),
                     "endereco": f"{base}/arquivos/{numero}"}
        codigo, corpo, grande = pede("arquivo", documento["endereco"], MAXIMO_DO_ARQUIVO_BYTES)
        leitor._conferir("o documento", codigo, corpo)
    except leitor.FonteRecusou as erro:
        return "portal_recusou", {**documento, "motivo": str(erro)[:200]}, "", tempos
    except (urllib.error.URLError, TimeoutError, OSError) as erro:
        return "portal_falhou", {**documento, "motivo": leitor.motivo_sem_resposta(erro)}, "", tempos
    except ValueError:
        return "portal_falhou", {"motivo": "a lista de arquivos nao e um JSON"}, "", tempos
    if codigo != 200:
        return "portal_falhou", {**documento, "motivo": f"HTTP {codigo} no arquivo"}, "", tempos
    if grande:
        return "grande_demais", {**documento, "motivo": f"passa de {MAXIMO_DO_ARQUIVO_BYTES // (1024 * 1024)} MiB"}, "", tempos
    documento["bytes"] = len(corpo)
    t = relogio()
    try:
        lido = arquivos.texto_do_arquivo(corpo, pdf=texto_pelo_pdfium)
    except arquivos.ArquivoIlegivel as erro:
        return "sem_texto", {**documento, "motivo": str(erro)[:200]}, "", tempos
    texto = lido.texto.replace("\x00", "")
    guardado = texto[:MAXIMO_DO_TEXTO]
    nota = qualidade.nota(guardado) if lido.situacao is None and guardado.strip() else None
    tempos["texto"] = (relogio() - t) * 1000
    if nota is None or not nota.bom:
        return "sem_texto", {**documento, "motivo": lido.situacao or (nota.motivo if nota else "vazio")}, "", tempos
    documento.update(paginas=guardado.count("\f") + 1, caracteres=len(guardado), cortado=len(texto) > len(guardado))
    return "entregue", documento, guardado, tempos


# ---------- as duas operações ----------

def _nomes_no_ar(objeto: str) -> dict[str, Any]:
    return outros_nomes.pedir(objeto, juiz.chave_do_parametro(os.environ.get(VARIAVEL_PARAMETRO_DO_JUIZ, "")), TEMPO_DOS_NOMES_S)


def _com_os_outros_nomes(achadas: list[dict[str, Any]], pedido_dos_nomes: Future, espera_s: float, buscar: Buscar, registro: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """A lista com o que os outros nomes acharam, e o que aconteceu. Nada aqui derruba a busca do pedido: o nome que falha fica de fora."""
    try:
        r = pedido_dos_nomes.result(timeout=max(0.0, espera_s))
    except (juiz.ErroDoJuiz, TimeoutError) as erro:
        return achadas, {"nomes": [], "custo_usd": 0.0, "motivo": (str(erro) or "passou do tempo")[:200]}

    def busca_do_nome(nome: str) -> list[dict[str, Any]]:
        try:
            return buscar(nome, registro)
        except BuscaFalhou:
            return []
    if not r["nomes"]:
        return achadas, r
    fila = ThreadPoolExecutor(len(r["nomes"]))
    buscas = [fila.submit(busca_do_nome, nome) for nome in r["nomes"]]
    prontas, _ = wait(buscas, timeout=TEMPO_DAS_BUSCAS_DOS_NOMES_S)
    fila.shutdown(wait=False)
    return outros_nomes.juntar(achadas, [b.result() for b in buscas if b in prontas]), r


def _confere_o_documento(documento: Any) -> None:
    if not isinstance(documento, str) or documento not in DOCUMENTOS:
        raise EntradaInvalida(f"documento tem de ser um de {sorted(DOCUMENTOS)}")


def _voto_no_prazo(objeto: str, numeradas: list[dict[str, Any]], sobra: Callable[[], float]) -> dict[str, Any]:
    """As 3 respostas do modelo, no menor tempo entre TEMPO_DO_MODELO_S e o que sobra do pedido depois da busca e da leitura da chave."""
    chave = juiz.chave_do_parametro(os.environ.get(VARIAVEL_PARAMETRO_DO_JUIZ, ""))
    prazo = min(TEMPO_DO_MODELO_S, sobra())
    if prazo <= 0:
        raise juiz.ErroDoJuiz("a busca gastou o prazo do pedido")
    return juiz.julgar_por_maioria(objeto, numeradas, chave, com_parecida=False, prazo_s=prazo,
                                   chamada=lambda chave, corpo: juiz.chamar(chave, {**corpo, "max_tokens": MAX_TOKENS_DE_FORA}, tempo=prazo))


def sugerir(objeto: Any, forma: Any = None, documento: Any = EDITAL, prova: Any = False, *, buscar: Buscar | None = None,
            julgar: Callable[[str, list[dict[str, Any]]], dict[str, Any]] | None = None,
            regra: Callable[[], dict[str, Any]] = ler_regra, relogio: Callable[[], float] = time.perf_counter,
            ja_vistos: Callable[[list[str], str], dict[str, bool]] | None = None,
            nomear: Callable[[str], dict[str, Any]] | None = None) -> dict[str, Any]:
    """Até 3 compras de outros órgãos, de uma busca só: a que o juiz escolheu e as 2 seguintes da busca."""
    if not isinstance(objeto, str) or not TAMANHO_DO_OBJETO[0] <= len(objeto.strip()) <= TAMANHO_DO_OBJETO[1]:
        raise EntradaInvalida("objeto tem de ser um texto de {} a {} caracteres".format(*TAMANHO_DO_OBJETO))
    if forma is not None and forma not in _formas_validas():
        raise EntradaInvalida(f"forma tem de ser uma de {sorted(FORMAS.values())}, com o fim {REGISTRO_DE_PRECOS} no registro de precos")
    _confere_o_documento(documento)
    if not isinstance(prova, bool):
        raise EntradaInvalida("prova tem de ser verdadeiro ou falso")
    objeto = objeto.strip()
    inicio = relogio()
    tempos: dict[str, float] = {}
    r: dict[str, Any] = {"situacao": "nenhuma", "compras": [], "juiz": None, "custo_do_modelo_usd": 0.0}

    def fecha(situacao: str, **mais: Any) -> dict[str, Any]:
        tempos["total"] = (relogio() - inicio) * 1000
        r.update({"situacao": situacao, **mais, "tempos_ms": {k: round(v, 1) for k, v in tempos.items()}})
        return r

    fila = ThreadPoolExecutor(1) if os.environ.get(VARIAVEL_OUTROS_NOMES) == "1" else None
    try:
        nomes = fila.submit(nomear or _nomes_no_ar, objeto) if fila else None   # sai junto com a busca do pedido
        try:
            achadas = (buscar or BUSCA_PADRAO)(objeto, registro_do(documento))
        except BuscaFalhou as erro:
            tempos["busca"] = (relogio() - inicio) * 1000
            return fecha("busca_falhou", motivo=str(erro))
        tempos["busca"] = (relogio() - inicio) * 1000
        if nomes:
            t = relogio()
            achadas, r["outros_nomes"] = _com_os_outros_nomes(achadas, nomes, TEMPO_DOS_NOMES_S - (t - inicio), buscar or BUSCA_PADRAO, registro_do(documento))
            tempos["outros_nomes"] = (relogio() - t) * 1000
            r["custo_do_modelo_usd"] = r["outros_nomes"]["custo_usd"]
    finally:
        if fila:
            fila.shutdown(wait=False)
    primeiras, r["regra_da_forma"] = as_primeiras(achadas, documento, forma, regra())
    vistos: dict[str, bool] = {}
    if ja_vistos and primeiras:
        t = relogio()
        vistos = ja_vistos([c["chave"] for c in primeiras], documento)
        tempos["ja_vistos"] = (relogio() - t) * 1000
    primeiras = com_o_documento_na_frente(primeiras, documento, forma, vistos)
    if prova:
        r["prova"] = {"achadas_pela_busca": len(achadas), "primeiras": [{"numero": i, **c} for i, c in enumerate(primeiras, 1)]}
    if not primeiras:
        return fecha("nenhuma", motivo="a busca nao trouxe compra de outro orgao que possa servir")
    numeradas = [{"numero": i, "chave_compra": c["chave"], "objeto": c["objeto"]} for i, c in enumerate(primeiras, 1)]
    t = relogio()
    try:
        decisao = julgar(objeto, numeradas) if julgar else _voto_no_prazo(objeto, numeradas, lambda: PRAZO_DO_PEDIDO_S - (relogio() - inicio))
    except juiz.ErroDoJuiz as erro:
        tempos["juiz"] = (relogio() - t) * 1000
        return fecha("juiz_falhou", motivo=str(erro)[:200], primeiras_da_busca=[{**c, "escolhida_pelo_juiz": False} for c in primeiras[:QUANTAS_DEVOLVE]])
    tempos["juiz"] = (relogio() - t) * 1000
    r["juiz"] = decisao
    r["custo_do_modelo_usd"] = round(r["custo_do_modelo_usd"] + decisao.get("custo_usd", 0.0), 8)
    if decisao["escolha"] is None:
        return fecha("nenhuma", motivo="o juiz nao achou, nas primeiras, compra da mesma coisa",
                     recusadas_pelo_juiz=[{**c, "escolhida_pelo_juiz": False} for c in primeiras[:QUANTAS_DEVOLVE]])
    escolhida = primeiras[decisao["numero"] - 1]
    outras = [c for c in primeiras if c is not escolhida][:QUANTAS_DEVOLVE - 1]
    return fecha("encontradas", compras=[{**c, "escolhida_pelo_juiz": c is escolhida} for c in (escolhida, *outras)])


def _endereco(chave: Any, documento: str) -> str:
    from contato.documentos_da_compra_leitor import URL_COMPRA
    achou = CHAVE.match(chave) if isinstance(chave, str) else None
    if not achou or (achou[2] == "2") != (registro_do(documento) == CONTRATO):
        raise EntradaInvalida("chave tem de ser a da compra no portal (CNPJ-1-SEQUENCIAL/ANO), ou a do contrato (CNPJ-2-...) no pedido de contrato")
    return (URL_CONTRATO if achou[2] == "2" else URL_COMPRA).format(cnpj=achou[1], ano=int(achou[4]), seq=int(achou[3]))


def _baixa_e_guarda(chave: str, documento: str, deposito: Any, baixar: Baixar | None, ritmo: Any, relogio: Callable[[], float]) -> dict[str, Any]:
    inicio = relogio()
    situacao, arquivo, lido, tempos = _do_portal(_endereco(chave, documento), documento, baixar, ritmo, relogio)
    tempos["total"] = (relogio() - inicio) * 1000
    r = {"situacao": situacao, "chave": chave, "documento": arquivo, "texto": lido or None, "tempos_ms": {k: round(v, 1) for k, v in tempos.items()}}
    if deposito is not None and situacao not in PASSAGEIRAS:
        deposito.guardar(chave, documento, r)
    return r


def texto(chave: Any, documento: Any = EDITAL, *, deposito: Any = None, baixar: Baixar | None = None, dormir: Callable[[float], None] = time.sleep,
          relogio: Callable[[], float] = time.perf_counter) -> dict[str, Any]:
    """O texto inteiro do edital (ou do outro documento pedido) da compra que o servidor escolheu, para o redator."""
    from contato.documentos_da_compra_leitor import Ritmo
    _confere_o_documento(documento)
    _endereco(chave, documento)   # recusa a chave errada antes de qualquer leitura
    inicio = relogio()
    guardado = deposito.ler(chave, documento) if deposito is not None else None
    if guardado is not None:
        return {**guardado, "de_onde": "deposito", "tempos_ms": {"total": round((relogio() - inicio) * 1000, 1)}}
    return {**_baixa_e_guarda(chave, documento, deposito, baixar, Ritmo(dormir, relogio), relogio), "de_onde": "portal"}


def adiantar(chaves: Any, documento: Any = EDITAL, *, deposito: Any, baixar: Baixar | None = None, dormir: Callable[[float], None] = time.sleep,
             relogio: Callable[[], float] = time.perf_counter) -> dict[str, Any]:
    """Baixa para o depósito o texto das compras que a página está mostrando, uma de cada vez e com a mesma pausa entre todos os pedidos."""
    from contato.documentos_da_compra_leitor import Ritmo
    _confere_o_documento(documento)
    if not isinstance(chaves, list) or not 1 <= len(chaves) <= QUANTAS_DEVOLVE:
        raise EntradaInvalida(f"chaves tem de ser uma lista de 1 a {QUANTAS_DEVOLVE}")
    for chave in chaves:
        _endereco(chave, documento)
    if deposito is None or not deposito.pegar_a_vez():
        return {"situacao": "sem_vez" if deposito is not None else "sem_deposito", "feitas": {}}
    inicio, ritmo, feitas = relogio(), Ritmo(dormir, relogio), {}
    try:
        for chave in chaves:
            if relogio() - inicio > TEMPO_DA_PREPARACAO_S:
                return {"situacao": "tempo", "feitas": feitas}
            if deposito.ler(chave, documento) is not None:
                feitas[chave] = "ja_estava"
                continue
            feitas[chave] = _baixa_e_guarda(chave, documento, deposito, baixar, ritmo, relogio)["situacao"]
            if feitas[chave] == "portal_recusou":   # o robô para na primeira recusa
                return {"situacao": "portal_recusou", "feitas": feitas}
        return {"situacao": "preparadas", "feitas": feitas}
    finally:
        deposito.soltar_a_vez()


@functools.cache
def _deposito() -> Any:
    balde = os.environ.get(VARIAVEL_BALDE, "")
    return deposito_de_um_dia.Deposito(balde, nuvem.cliente("s3")) if balde else None


def handler(evento: object, contexto: object = None) -> dict[str, Any]:
    """A chamada direta pela API da Lambda. A função não tem endereço público: quem chama precisa da permissão do IAM."""
    if evento == TOQUE:   # o toque que mantém a função acordada: abre o índice e responde, sem buscar nem gravar
        if BUSCA_PADRAO is busca_no_arquivo:
            try:
                _indice_do_arquivo()
            except Exception as erro:  # noqa: BLE001 - o toque nunca vira erro da função: o pedido de verdade diz o motivo
                return {"toque": "sem indice", "erro": type(erro).__name__}
        return {"toque": "ok"}
    op = evento.get("op") if isinstance(evento, dict) else None
    if op not in CAMPOS or set(evento) - {"op"} - CAMPOS[op]:
        return {"ok": False, "op": op if isinstance(op, str) else None,
                "erro": f"EntradaInvalida: o pedido e {OP_SUGERIR} (objeto, forma, documento, prova) ou {OP_TEXTO} (chave, documento)"}
    try:
        documento = evento.get("documento", EDITAL)
        if op == OP_SUGERIR:
            deposito = _deposito()
            resultado = sugerir(evento.get("objeto"), evento.get("forma"), documento, evento.get("prova", False),
                                ja_vistos=deposito.vistos if deposito is not None else None)
            chaves = [c["chave"] for c in resultado["compras"]]
        elif op == OP_TEXTO:
            chaves = [evento.get("chave")]
            resultado = texto(chaves[0], documento, deposito=_deposito())
        else:
            chaves = evento.get("chaves")
            resultado = adiantar(chaves, documento, deposito=_deposito())
    except EntradaInvalida as erro:
        return {"ok": False, "op": op, "erro": f"EntradaInvalida: {erro}"}
    print(json.dumps({"op": op, "chaves": chaves, **{k: resultado[k] for k in ("situacao", "motivo", "custo_do_modelo_usd", "de_onde", "feitas", "tempos_ms") if k in resultado}},
                     ensure_ascii=False), file=sys.stderr, flush=True)
    return {"ok": True, "op": op, "resultado": resultado}


if nuvem.na_lambda():   # na partida do contêiner, fora do tempo do pedido
    import pypdfium2  # noqa: F401

    from contato import documentos_da_compra_leitor  # noqa: F401
    _deposito()
