"""O pedido ao Diário Oficial de Contas do TCE-MG saindo pela nuvem de São Paulo (item 0.1.11, Decisão 174 do Ramon, 23/12/2026: "174: sim").

Por que existe: o diário recusa a nuvem dos Estados Unidos com HTTP 403, e a leitura da noite roda lá (us-east-1). Em 23/12/2026, às 11:50,
ele respondeu 200 a uma função em São Paulo (sa-east-1).
Quem usa: contato/atualizacao_da_noite.py (rodar_na_nuvem), quando a variável DIARIO_DO_TCE_MG_POR_SAO_PAULO traz o ARN da função. Vazia, o
pedido sai direto do contêiner, como antes.

Este arquivo tem as duas pontas:
1- handler, a função carga-mapa-compras-diario-de-minas, em São Paulo. Entrada: um pedido (metodo, url, cabecalhos, corpo_b64, tempo_s). Ela
   faz esse pedido ao diário, com TLS ligado, sem seguir redirecionamento e sem repetir. Saída: codigo, cabecalhos e corpo_b64. Pedido para
   outro site é recusado antes de a conexão abrir. Ela não abre banco, não lê segredo e não guarda nada.
2- abre_por_sao_paulo, no contêiner. Entrada: a chamada da função. Saída: o abridor que contato.decisoes_doc_tce_mg.Cliente recebe em abre. A
   pausa de 3 s, os cookies, o redirecionamento e a parada no 401, 403, 429 ou captcha continuam do lado do leitor.

O limite: a resposta de uma função da AWS tem no máximo 6 MB, e o corpo viaja em base64, que cresce um terço. A resposta acima de
LIMITE_DO_CORPO não viaja: a função devolve só o motivo, e o leitor recebe RespostaNaoVeio, sem byte nenhum do arquivo.
"""
from __future__ import annotations

import base64
import http.client
import http.cookiejar
import io
import json
import urllib.error
import urllib.parse
import urllib.request
import urllib.response
from collections.abc import Callable

from contato import decisoes_doc_tce_mg as doc

CHAVE_DA_FUNCAO = "DIARIO_DO_TCE_MG_POR_SAO_PAULO"
LIMITE_DO_CORPO = 4_600_000       # em base64 dá 6.133.336 bytes, e o resto dos 6 MB (6.291.456) fica para os cabeçalhos
TEMPO_MAXIMO_S = 120              # o maior tempo que o leitor pede (o PDF da edição). A função morre em 150 s (Terraform)
ESPERA_DA_CHAMADA_S = 160         # acima do tempo da função, para a chamada nunca ser cortada com o pedido ainda no diário
CABECALHOS_QUE_VAO = ("user-agent", "content-type", "cookie")
Invoca = Callable[[dict], dict]


class RespostaNaoVeio(urllib.error.URLError):
    """A função não trouxe a resposta do diário (falhou, recusou o endereço ou a resposta passou do limite). É um URLError para o leitor
    tratar como falha de rede: na busca ela para a leitura, e no PDF a edição entra na lista das que faltaram."""


# ---------- em São Paulo ----------

def handler(evento: dict, contexto=None, conecta=http.client.HTTPSConnection) -> dict:
    url = urllib.parse.urlsplit(str(evento.get("url", "")))
    if f"{url.scheme}://{url.netloc}" != doc.BASE or evento.get("metodo") not in ("GET", "POST"):
        return {"ok": False, "erro": "a função só atende o endereço do diário do TCE-MG"}
    caminho = (url.path or "/") + (f"?{url.query}" if url.query else "")
    cabecalhos = {k: v for k, v in evento.get("cabecalhos", {}).items() if k.lower() in CABECALHOS_QUE_VAO}
    corpo = base64.b64decode(evento["corpo_b64"]) if evento.get("corpo_b64") else None
    conexao = conecta(url.netloc, timeout=min(float(evento.get("tempo_s") or 60), TEMPO_MAXIMO_S))
    try:
        conexao.request(evento["metodo"], caminho, body=corpo, headers={**cabecalhos, "Connection": "close"})
        r = conexao.getresponse()
        bruto = r.read(LIMITE_DO_CORPO + 1)
        if len(bruto) > LIMITE_DO_CORPO:
            tamanho = f"{r.getheader('Content-Length')} bytes" if r.getheader("Content-Length") else "tamanho não informado"
            return {"ok": False, "erro": f"a resposta ({tamanho}) passa do limite de {LIMITE_DO_CORPO} bytes da função de São Paulo"}
        return {"ok": True, "codigo": r.status, "cabecalhos": [[k, v] for k, v in r.getheaders() if k.lower() != "transfer-encoding"],
                "corpo_b64": base64.b64encode(bruto).decode("ascii")}
    except (OSError, http.client.HTTPException) as erro:
        return {"ok": False, "erro": f"o diário não respondeu a São Paulo: {type(erro).__name__}: {str(erro)[:120]}"}
    finally:
        conexao.close()


# ---------- no contêiner, nos Estados Unidos ----------

def invoca_pela_aws(arn: str, api=None) -> Invoca:
    """A chamada da função, uma vez só por pedido: com a repetição automática do boto3, o diário receberia o mesmo pedido em dobro."""
    def invoca(evento: dict) -> dict:
        nonlocal api
        if api is None:
            import boto3  # só na nuvem
            from botocore.config import Config
            api = boto3.client("lambda", region_name=arn.split(":")[3], config=Config(
                connect_timeout=5, read_timeout=ESPERA_DA_CHAMADA_S, retries={"total_max_attempts": 1, "mode": "standard"}))
        r = api.invoke(FunctionName=arn, InvocationType="RequestResponse", Payload=json.dumps(evento).encode("utf-8"))
        dados = json.loads(r["Payload"].read())
        if r.get("FunctionError"):
            return {"ok": False, "erro": f"a função de São Paulo falhou: {str(dados.get('errorMessage', dados))[:200]}"}
        return dados
    return invoca


class _PorSaoPaulo(urllib.request.HTTPSHandler):
    def __init__(self, invoca: Invoca):
        super().__init__()
        self.invoca = invoca

    def https_open(self, req):
        try:
            r = self.invoca({"metodo": req.get_method(), "url": req.full_url, "cabecalhos": dict(req.header_items()),
                             "corpo_b64": base64.b64encode(req.data).decode("ascii") if req.data else "", "tempo_s": req.timeout})
            if not r.get("ok"):
                raise RespostaNaoVeio(r.get("erro") or "a função de São Paulo não disse o motivo")
            corpo = base64.b64decode(r["corpo_b64"], validate=True)
            cabecalhos = http.client.HTTPMessage()
            for nome, valor in r["cabecalhos"]:
                cabecalhos.add_header(nome, valor)
            resposta = urllib.response.addinfourl(io.BytesIO(corpo), cabecalhos, req.full_url, int(r["codigo"]))
        except RespostaNaoVeio:
            raise
        except Exception as erro:  # noqa: BLE001 - a AWS recusou a chamada, ou a resposta veio quebrada: nada dela é usado
            raise RespostaNaoVeio(f"a chamada da função de São Paulo falhou: {type(erro).__name__}: {str(erro)[:200]}") from erro
        resposta.msg = http.client.responses.get(resposta.code, "")
        return resposta


class _SemHttp(urllib.request.HTTPHandler):
    """Um redirecionamento para http:// sairia direto dos Estados Unidos e sem TLS, então ele é recusado."""

    def http_open(self, req):
        raise RespostaNaoVeio(f"o diário mandou para um endereço sem TLS: {req.full_url[:120]}")


def abre_por_sao_paulo(invoca: Invoca):
    """O abridor do Cliente do diário: os cookies ficam aqui, de um pedido para o outro, e cada pedido vira uma chamada da função."""
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), _PorSaoPaulo(invoca), _SemHttp()).open


def cliente_do_diario(ambiente) -> doc.Cliente | None:
    """O cliente que o leitor da noite usa, ou None (o pedido direto) quando a variável está vazia."""
    arn = ambiente.get(CHAVE_DA_FUNCAO, "")
    return doc.Cliente(abre=abre_por_sao_paulo(invoca_pela_aws(arn))) if arn else None
