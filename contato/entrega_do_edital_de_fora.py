"""A entrega, na hora, do edital parecido de outro órgão ao redator (item 0.1.9 do fluxo da compra, Decisões 121, 123 e 124, 23/12/2026).

Para que serve: o redator (o programa que escreve o documento da compra) precisa do texto de um edital parecido como modelo. Esta função
recebe o objeto do pedido e devolve o texto inteiro do edital de outro órgão que compra a mesma coisa, ou "nenhum", na mesma chamada. Nada
fica em fila e nada é gravado em banco. Frases do Ramon, 22/12/2026: "desde que o texto seja imediatamente disponibilizado para o redator
utilizar. Adicionar no banco de dados por adicionar não faz sentido." (16:07:01) e "Se não é entregue documento lixo nada a ver e,
consequentemente, o redator usa o lixo para redigir." (16:11:17).
O que consome: a busca de compras de outros órgãos (atrás de uma interface, ver Buscar), o juiz de contato/juiz_da_base_de_leitura.py
(Haiku 5.5) e o portal nacional (a lista de arquivos da compra escolhida e o arquivo).
Quem usa: por enquanto a chamada direta pela API da Lambda. A ligação ao redator é do passo 3.
Como se prova: tests/test_entrega_do_edital_de_fora.py (sem rede) e scripts/prova_da_entrega_do_edital_de_fora.py (no ar, com o modo de
prova, que grava as 10 primeiras, a escolha e o texto de cada pedido para outro modelo julgar).

Entrada: {"op": "edital_de_fora.entregar", "objeto", "forma" (opcional, a forma do pedido, uma das chaves de FORMAS, com o fim
"_registro_de_precos" quando for registro de preços), "prova" (opcional, verdadeiro devolve também as 10 primeiras)}.
O que acontece:
1- A busca devolve as compras parecidas em ordem. Saem as de órgão da própria cidade do cliente, as sem chave de compra no portal e as que
   a regra da forma recusa (contato/formas_que_servem.json, um parâmetro só, hoje sem valor: nada sai por ela). Ficam as 10 primeiras.
2- O juiz escolhe uma das 10 ou "nenhuma". Se o juiz falha, nada é entregue, porque a primeira da lista erra 5 em cada 16 (22/12/2026).
3- A função pede ao portal a lista de arquivos da compra escolhida, pega o edital (edital_da_lista) e baixa o arquivo. O robô é o de sempre: identificado, 3 s entre dois pedidos e parada na recusa.
4- O texto sai do PDF pelo pdfium (pypdfium2), do DOCX e do ZIP com PDF ou DOCX dentro. O escaneado e o texto ilegível não são entregues.
Saída: {"situacao": uma de SITUACOES, "compra", "documento", "texto", "juiz", "custo_do_modelo_usd", "tempos_ms", "regra_da_forma"}. Só a
situação "entregue" traz texto.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
from collections.abc import Callable
from pathlib import Path
from typing import Any

from contato import juiz_da_base_de_leitura as juiz
from contato import nuvem
from contato import qualidade_do_texto as qualidade
from contato import referencia_ao_plano as arquivos

OP = "edital_de_fora.entregar"
OP_DA_BUSCA = "compras_parecidas.buscar"
VARIAVEL_FUNCAO_DA_BUSCA = "CONTATO_ENTREGA_FUNCAO_DA_BUSCA"
VARIAVEL_PARAMETRO_DO_JUIZ = "CONTATO_ENTREGA_PARAMETRO_DO_JUIZ"
CANDIDATAS_DO_JUIZ = 10
LIMITE_POR_GRUPO = 20             # o máximo da busca, o mesmo da medida de 22/12/2026
TEMPO_DA_BUSCA_S = 20.0
TAMANHO_DO_OBJETO = (3, 2000)
CIDADE_DO_CLIENTE = ("contagem", "MG")
TIPO_EDITAL = 2                   # o tipoDocumentoId do edital no portal
MAXIMO_DO_ARQUIVO_BYTES = 30 * 1024 * 1024
MAXIMO_DE_PAGINAS = 1000
MAXIMO_DO_TEXTO = 1_500_000       # o mesmo teto de contato/documentos_da_compra.py: a resposta cabe nos 6 MB da Lambda
SITUACOES = ("entregue", "nenhum", "busca_falhou", "juiz_falhou", "portal_recusou", "portal_falhou", "sem_edital", "grande_demais", "sem_texto")
# A modalidade no portal (codigoModalidadeContratacao) e o nome que a regra da forma usa
FORMAS = {1: "leilao_eletronico", 2: "dialogo_competitivo", 3: "concurso", 4: "concorrencia_eletronica", 5: "concorrencia_presencial",
          6: "pregao_eletronico", 7: "pregao_presencial", 8: "dispensa", 9: "inexigibilidade", 10: "manifestacao_de_interesse",
          11: "pre_qualificacao", 12: "credenciamento", 13: "leilao_presencial"}
REGISTRO_DE_PRECOS = "_registro_de_precos"
ARQUIVO_DA_REGRA = Path(__file__).resolve().parent / "formas_que_servem.json"

# A interface da busca: recebe o objeto e devolve as compras parecidas de outros órgãos, da primeira a ser tentada para a última. Cada uma
# traz chave_compra, cnpj, ano, sequencial, objeto, orgao, municipio, uf, semelhanca e forma (uma das formas de FORMAS, ou None quando a
# busca não sabe). Trocar a arquitetura da busca é escrever outra função com esta assinatura e apontar BUSCA_PADRAO para ela.
Buscar = Callable[[str], list[dict[str, Any]]]
Baixar = Callable[[str, int], tuple[int, bytes, bool]]


class EntradaInvalida(ValueError):
    """O pedido não segue o formato combinado."""


class BuscaFalhou(RuntimeError):
    """A busca não respondeu ou passou do tempo dela."""


# ---------- a regra da forma ----------

def _formas_validas() -> set[str]:
    return {f + fim for f in FORMAS.values() for fim in ("", REGISTRO_DE_PRECOS)}


def ler_regra(caminho: Path = ARQUIVO_DA_REGRA) -> dict[str, list[str]] | None:
    """A regra de quais formas servem de modelo: {"forma do pedido": ["formas que servem", ...]}, ou None enquanto não foi decidida. A
    própria forma também tem de estar escrita na lista dela. Nome fora de FORMAS para na leitura, para um erro de digitação não tirar nada."""
    serve = json.loads(caminho.read_text(encoding="utf-8"))["serve"]
    if serve is None:
        return None
    validas = _formas_validas()
    if not isinstance(serve, dict) or not serve or not all(isinstance(v, list) for v in serve.values()):
        raise ValueError("serve tem de ser um objeto com uma lista de formas para cada forma do pedido")
    erradas = sorted({f for k, v in serve.items() for f in (k, *v)} - validas)
    if erradas:
        raise ValueError(f"formas fora da lista: {erradas}")
    return serve


def forma_da_compra(modalidade: Any, registro_de_precos: Any) -> str | None:
    nome = FORMAS.get(modalidade) if isinstance(modalidade, int) else None
    return nome + (REGISTRO_DE_PRECOS if registro_de_precos == 1 else "") if nome else None


# ---------- a busca, atrás da interface ----------

def busca_na_captacao(objeto: str, *, invocar: Callable[..., Any] | None = None, funcao: str | None = None) -> list[dict[str, Any]]:
    """A busca de hoje: compras_parecidas.buscar da função do banco da captação (contato/compra_parecida_na_captacao.py)."""
    funcao = funcao or os.environ.get(VARIAVEL_FUNCAO_DA_BUSCA, "")
    pedido = {"op": OP_DA_BUSCA, "objeto": objeto, "limite": LIMITE_POR_GRUPO}
    try:
        r = invocar(funcao, pedido) if invocar else nuvem.invocar(funcao, pedido, leitura_s=TEMPO_DA_BUSCA_S)
    except nuvem.NuvemErro as erro:
        raise BuscaFalhou(str(erro)[:300]) from None
    if not (isinstance(r, dict) and r.get("ok") is True and isinstance(r.get("resultado"), dict)):
        raise BuscaFalhou(str(r.get("erro") if isinstance(r, dict) else type(r).__name__)[:300])
    saida = []
    for c in r["resultado"]["compras"]:
        chave = (c.get("baixar") or {}).get("compra")
        if chave:   # sem a chave da compra no portal não há arquivo para baixar
            saida.append({"chave_compra": chave["chave"], "cnpj": chave["cnpj"], "ano": chave["ano"], "sequencial": chave["sequencial"],
                          "objeto": c["objeto"], "orgao": c.get("orgao"), "municipio": c.get("municipio"), "uf": c.get("uf"),
                          "semelhanca": c.get("semelhanca"), "forma": forma_da_compra(c.get("modalidade"), c.get("registro_preco"))})
    return saida


BUSCA_PADRAO: Buscar = busca_na_captacao


def as_primeiras(compras: list[dict[str, Any]], forma: str | None, regra: dict[str, list[str]] | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """As 10 primeiras que podem servir de modelo, e o que a regra da forma fez. Com a regra decidida e a forma do pedido conhecida, a
    compra de forma desconhecida sai junto com as que não servem, porque ninguém conferiu a forma dela."""
    de_fora = [c for c in compras if ((c.get("municipio") or "").strip().lower(), c.get("uf")) != CIDADE_DO_CLIENTE]
    aplicada = regra is not None and forma is not None
    if aplicada and forma not in regra:
        raise EntradaInvalida(f"a regra da forma nao diz o que serve para {forma}")
    ficam = [c for c in de_fora if not aplicada or c.get("forma") in regra[forma]]
    return ficam[:CANDIDATAS_DO_JUIZ], {"decidida": regra is not None, "aplicada": aplicada, "tiradas": len(de_fora) - len(ficam)}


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


def edital_da_lista(lista: Any) -> dict[str, Any] | None:
    """O edital ativo de número mais alto, porque a retificação entra no portal como arquivo novo, com número maior. Entre vários arquivos do
    tipo edital valem primeiro os que dizem "edital" no título: há órgão que publica o estudo e o termo de referência com o tipo do edital
    (47970769000104-1-000624/2026, lida em 23/12/2026)."""
    from contato import documentos_da_compra_leitor as leitor
    achados = [a for a in leitor.arquivos_da_lista(lista) if a.get("tipoDocumentoId") == TIPO_EDITAL]
    com_nome = [a for a in achados if "edital" in str(a.get("titulo") or "").lower()]
    return (com_nome or achados or [None])[-1]


def buscar_o_texto(compra: dict[str, Any], baixar: Baixar | None, dormir: Callable[[float], None],
                   relogio: Callable[[], float]) -> tuple[str, dict[str, Any], str, dict[str, float]]:
    """(situação, documento, texto, tempos) da compra escolhida: dois pedidos ao portal, a lista e o arquivo."""
    from contato import documentos_da_compra_leitor as leitor
    baixar = baixar or leitor.buscar_do_portal
    ritmo = leitor.Ritmo(dormir, relogio)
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

    onde = (compra["cnpj"], compra["ano"], compra["sequencial"])
    documento: dict[str, Any] = {}
    try:
        codigo, corpo, _ = pede("lista_de_arquivos", leitor.URL_COMPRA.format(cnpj=onde[0], ano=onde[1], seq=onde[2]) + "/arquivos",
                                leitor.MAXIMO_DA_LISTA_BYTES)
        leitor._conferir("a lista de arquivos", codigo, corpo)
        if codigo not in (200, leitor.HTTP_SEM_CONTEUDO):
            return "portal_falhou", {"motivo": f"HTTP {codigo} na lista de arquivos"}, "", tempos
        edital = edital_da_lista(json.loads(corpo) if codigo == 200 else [])
        if edital is None:
            return "sem_edital", {}, "", tempos
        numero = edital["sequencialDocumento"]
        documento = {"sequencial": numero, "titulo": edital.get("titulo"), "tipo": edital.get("tipoDocumentoNome"),
                     "endereco": leitor.url_arquivo(*onde, numero)}
        codigo, corpo, grande = pede("arquivo", documento["endereco"], MAXIMO_DO_ARQUIVO_BYTES)
        leitor._conferir("o edital", codigo, corpo)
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


# ---------- a entrega ----------

def entregar(objeto: Any, forma: Any = None, prova: Any = False, *, buscar: Buscar | None = None,
             julgar: Callable[[str, list[dict[str, Any]]], dict[str, Any]] | None = None, baixar: Baixar | None = None,
             regra: dict[str, list[str]] | None | Callable[[], Any] = ler_regra, dormir: Callable[[float], None] = time.sleep,
             relogio: Callable[[], float] = time.perf_counter) -> dict[str, Any]:
    if not isinstance(objeto, str) or not TAMANHO_DO_OBJETO[0] <= len(objeto.strip()) <= TAMANHO_DO_OBJETO[1]:
        raise EntradaInvalida("objeto tem de ser um texto de {} a {} caracteres".format(*TAMANHO_DO_OBJETO))
    if forma is not None and forma not in _formas_validas():
        raise EntradaInvalida(f"forma tem de ser uma de {sorted(FORMAS.values())}, com o fim {REGISTRO_DE_PRECOS} no registro de precos")
    if not isinstance(prova, bool):
        raise EntradaInvalida("prova tem de ser verdadeiro ou falso")
    objeto = objeto.strip()
    inicio = relogio()
    tempos: dict[str, float] = {}
    r: dict[str, Any] = {"situacao": "nenhum", "compra": None, "documento": None, "texto": None, "juiz": None, "custo_do_modelo_usd": 0.0}

    def fecha(situacao: str, **mais: Any) -> dict[str, Any]:
        tempos["total"] = (relogio() - inicio) * 1000
        r.update({"situacao": situacao, **mais, "tempos_ms": {k: round(v, 1) for k, v in tempos.items()}})
        return r

    regra = regra() if callable(regra) else regra
    try:
        achadas = (buscar or BUSCA_PADRAO)(objeto)
    except BuscaFalhou as erro:
        tempos["busca"] = (relogio() - inicio) * 1000
        return fecha("busca_falhou", motivo=str(erro))
    tempos["busca"] = (relogio() - inicio) * 1000
    primeiras, r["regra_da_forma"] = as_primeiras(achadas, forma, regra)
    if prova:
        r["prova"] = {"achadas_pela_busca": len(achadas), "primeiras": [{"numero": i, **c} for i, c in enumerate(primeiras, 1)]}
    if not primeiras:
        return fecha("nenhum", motivo="a busca nao trouxe compra de outro orgao que possa servir")
    numeradas = [{"numero": i, "chave_compra": c["chave_compra"], "objeto": c["objeto"]} for i, c in enumerate(primeiras, 1)]
    t = relogio()
    try:
        decisao = julgar(objeto, numeradas) if julgar else juiz.julgar(
            objeto, numeradas, juiz.chave_do_parametro(os.environ.get(VARIAVEL_PARAMETRO_DO_JUIZ, "")))
    except juiz.ErroDoJuiz as erro:
        tempos["juiz"] = (relogio() - t) * 1000
        return fecha("juiz_falhou", motivo=str(erro)[:200])
    tempos["juiz"] = (relogio() - t) * 1000
    r["juiz"] = decisao
    r["custo_do_modelo_usd"] = decisao.get("custo_usd", 0.0)
    if decisao["escolha"] is None:
        return fecha("nenhum", motivo="o juiz nao achou, nas primeiras, compra da mesma coisa")
    compra = primeiras[decisao["numero"] - 1]
    situacao, documento, texto, do_portal = buscar_o_texto(compra, baixar, dormir, relogio)
    tempos.update(do_portal)
    return fecha(situacao, compra=compra, documento=documento, texto=texto or None)


def handler(evento: object, contexto: object = None) -> dict[str, Any]:
    """A chamada direta pela API da Lambda. A função não tem endereço público: quem chama precisa da permissão do IAM."""
    if not isinstance(evento, dict) or evento.get("op") != OP or set(evento) - {"op", "objeto", "forma", "prova"}:
        return {"ok": False, "op": OP, "erro": f"EntradaInvalida: o pedido e {{op: {OP}, objeto, forma, prova}}"}
    try:
        resultado = entregar(evento.get("objeto"), evento.get("forma"), evento.get("prova", False))
    except EntradaInvalida as erro:
        return {"ok": False, "op": OP, "erro": f"EntradaInvalida: {erro}"}
    print(json.dumps({"edital_de_fora": {k: resultado.get(k) for k in ("situacao", "motivo", "custo_do_modelo_usd", "tempos_ms")},
                      "chave_compra": (resultado["compra"] or {}).get("chave_compra")}, ensure_ascii=False), file=sys.stderr, flush=True)
    return {"ok": True, "op": OP, "resultado": resultado}


if nuvem.na_lambda():   # na partida do contêiner, fora do tempo do pedido
    import pypdfium2  # noqa: F401

    from contato import documentos_da_compra_leitor  # noqa: F401
