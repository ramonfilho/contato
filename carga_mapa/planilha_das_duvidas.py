"""A planilha do Google onde a pessoa responde as dúvidas da classificação (14/12/2026).

Decisão do Ramon de 14/12/2026 às 09:01: "Quero link com arquivo xlsx no Google Sheets, em que é possível digitar a
classificação em uma linha na planilha." A planilha passa a ser o caminho de volta da pessoa, no lugar do arquivo
.jsonl no bucket, que continua aceito.

Entrada: a chave da conta de serviço do Google (o JSON inteiro, lido do parâmetro cifrado de
CARGA_PARAMETRO_DA_PLANILHA em tempo de execução) e o id da planilha (CARGA_PLANILHA_DAS_DUVIDAS).
O que acontece: a classe Planilha troca a chave por um token de 1 hora e fala com a API do Google Sheets por HTTPS. A
aba "Dúvidas abertas" tem uma linha por dúvida, com as colunas "Sua classificação" e "Motivo" para a pessoa, e as
colunas id, versao_do_criterio e fonte escondidas. A aba "Respondidas" guarda o que já foi gravado, com a data.
1- preenchidas() lê a aba das abertas e devolve as respostas no formato que a volta por arquivo já usa, as linhas com
   valor fora da lista e o que a pessoa digitou em cada linha (para nada se perder quando a aba é regravada).
2- acrescentar_respondidas() põe na aba "Respondidas" as linhas que o banco gravou.
3- regravar() escreve a aba das abertas com as dúvidas que continuam abertas e devolve à linha o que a pessoa
   digitou e ainda não foi gravado.
Saída: as respostas para a rodada (carga_mapa/duvidas.py) gravar pela operação classificacoes.resolver_duvidas, e as
duas abas atualizadas.

Só a biblioteca padrão: a imagem do laço não tem biblioteca de criptografia, então a assinatura do pedido de token
(RS256, RSA com SHA-256 no preenchimento PKCS#1 v1.5) é feita aqui com hashlib e a potência modular do Python. A
chave fica só na memória e nunca entra em log, erro ou retorno. Toda falha de rede ou do Google vira ErroDaPlanilha,
e a rodada segue sem a planilha.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

ABA_ABERTAS = "Dúvidas abertas"
ABA_RESPONDIDAS = "Respondidas"
CABECALHO_ABERTAS = ["Nº", "Órgão", "Produto procurado", "Objeto do contrato", "O que o modelo achou",
                     "Sua classificação", "Motivo", "id", "versao_do_criterio", "fonte"]
CABECALHO_RESPONDIDAS = ["Nº", "Órgão", "Objeto do contrato", "Sua classificação", "Motivo", "Gravada em"]
CONTINUA_DUVIDA = "continua dúvida"
# O texto da lista da coluna "Sua classificação" e o código da categoria que a gravação entende.
CATEGORIA_DA_LISTA = {"licença": "licenca", "módulo": "modulo", "serviço de pessoas": "servico_pessoas",
                      "curso": "curso", "coincidência": "coincidencia", "outro": "outro"}
LISTA = [*CATEGORIA_DA_LISTA, CONTINUA_DUVIDA]
# O que o modelo achou, na régua de quatro valores da tabela, em palavras para a coluna "O que o modelo achou".
ROTULO_DO_MODELO = {"produto_nosso": "licença (compra o sistema)", "modulo": "módulo",
                    "servico_de_pessoas": "serviço de pessoas", "fora": "fora (curso, outro assunto ou coincidência)"}
# Quem responde "continua dúvida" não escolhe categoria, e a gravação pede uma: vai a que o modelo achou, lida do
# começo da coluna "O que o modelo achou", para a classificação da linha ficar como estava.
_CATEGORIA_DO_ROTULO = (("licença", "licenca"), ("módulo", "modulo"), ("serviço de pessoas", "servico_pessoas"))
MODELO = "pessoa"      # o nome que entra em classificada_por na resposta digitada na planilha
FONTE_PADRAO = "pncp"  # o mesmo padrão da volta por arquivo (contato/duvidas_da_classificacao.py)
MOTIVO_MAXIMO = 500    # o limite da coluna motivo na gravação (contato/classificacao_do_contrato.py)
ESCOPO = "https://www.googleapis.com/auth/spreadsheets"
ENDERECO_DO_TOKEN = "https://oauth2.googleapis.com/token"
API = "https://sheets.googleapis.com/v4/spreadsheets"
ESPERA_S = 15
_SHA256_NO_PKCS1 = bytes.fromhex("3031300d060960864801650304020105000420")
_VERSAO_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}(\.\d+)?$")
_DATA_BR = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")


class ErroDaPlanilha(RuntimeError):
    """A planilha não respondeu, recusou o pedido ou está fora do formato. A mensagem nunca leva chave nem token."""


# ---------- a assinatura do pedido de token ----------

def _der(dados: bytes, inicio: int) -> tuple[int, bytes, int]:
    """Um campo do DER: (o tipo, o conteúdo, onde começa o campo seguinte)."""
    tipo, tamanho, inicio = dados[inicio], dados[inicio + 1], inicio + 2
    if tamanho & 0x80:
        bytes_do_tamanho = tamanho & 0x7F
        tamanho = int.from_bytes(dados[inicio:inicio + bytes_do_tamanho], "big")
        inicio += bytes_do_tamanho
    return tipo, dados[inicio:inicio + tamanho], inicio + tamanho


def _campos(dados: bytes) -> list[tuple[int, bytes]]:
    campos, inicio = [], 0
    while inicio < len(dados):
        tipo, conteudo, inicio = _der(dados, inicio)
        campos.append((tipo, conteudo))
    return campos


def chave_rsa(pem: str) -> tuple[int, int]:
    """(o módulo n, o expoente privado d) da chave privada RSA em PEM, no envelope PKCS#8 (o da conta de serviço do
    Google) ou direto em PKCS#1."""
    try:
        der = base64.b64decode("".join(linha for linha in pem.strip().splitlines() if not linha.startswith("-----")))
        campos = _campos(_der(der, 0)[1])
        if len(campos) >= 3 and campos[2][0] == 0x04:  # PKCS#8: versão, algoritmo e a chave dentro de um OCTET STRING
            campos = _campos(_der(campos[2][1], 0)[1])
        return int.from_bytes(campos[1][1], "big"), int.from_bytes(campos[3][1], "big")
    except Exception:  # noqa: BLE001 - o erro sai sem nenhum pedaço da chave
        raise ErroDaPlanilha("a chave privada da conta de serviço não é uma chave RSA em PEM") from None


def assinatura_rs256(mensagem: bytes, n: int, d: int) -> bytes:
    """A assinatura RSA com SHA-256 e preenchimento PKCS#1 v1.5 (o RS256 do JWT)."""
    tamanho = (n.bit_length() + 7) // 8
    resumo = _SHA256_NO_PKCS1 + hashlib.sha256(mensagem).digest()
    bloco = b"\x00\x01" + b"\xff" * (tamanho - len(resumo) - 3) + b"\x00" + resumo
    return pow(int.from_bytes(bloco, "big"), d, n).to_bytes(tamanho, "big")


def _b64(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode("ascii")


def pedido_de_token(conta: dict, agora: int) -> str:
    """O JWT assinado que a conta de serviço troca por um token de 1 hora, só com o escopo das planilhas."""
    try:
        email, pem = conta["client_email"], conta["private_key"]
    except (KeyError, TypeError):
        raise ErroDaPlanilha("o parâmetro não é o JSON da conta de serviço (faltam client_email e private_key)") from None
    cabeca = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    corpo = _b64(json.dumps({"iss": email, "scope": ESCOPO, "aud": ENDERECO_DO_TOKEN, "iat": agora,
                             "exp": agora + 3600}).encode())
    return f"{cabeca}.{corpo}." + _b64(assinatura_rs256(f"{cabeca}.{corpo}".encode("ascii"), *chave_rsa(pem)))


# ---------- a conversa com a API ----------

def _http(metodo: str, url: str, cabecalhos: dict, corpo: bytes | None) -> dict:
    pedido = urllib.request.Request(url, data=corpo, headers=cabecalhos, method=metodo)
    with urllib.request.urlopen(pedido, timeout=ESPERA_S) as resposta:  # noqa: S310 - só https, endereços fixos acima
        return json.loads(resposta.read() or b"{}")


class Planilha:
    """Uma planilha do Google, pela conta de serviço. http e relogio são trocados nos testes."""

    def __init__(self, conta: dict, identificador: str, http: Callable[..., dict] = _http,
                 relogio: Callable[[], float] = time.time) -> None:
        self.id, self.link = identificador, f"https://docs.google.com/spreadsheets/d/{identificador}/edit"
        self._conta, self._http, self._relogio, self._token = conta, http, relogio, None

    def _pedir(self, metodo: str, caminho: str = "", corpo: dict | None = None, o_que: str = "") -> dict:
        o_que_falhou = "o pedido de token ao Google"
        try:
            if self._token is None:
                formulario = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                                     "assertion": pedido_de_token(self._conta, int(self._relogio()))})
                self._token = self._http("POST", ENDERECO_DO_TOKEN,
                                         {"Content-Type": "application/x-www-form-urlencoded"},
                                         formulario.encode("ascii"))["access_token"]
            o_que_falhou = o_que
            cabecalhos = {"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"}
            dados = None if corpo is None else json.dumps(corpo, ensure_ascii=False).encode("utf-8")
            return self._http(metodo, f"{API}/{self.id}{caminho}", cabecalhos, dados)
        except ErroDaPlanilha:
            raise
        except urllib.error.HTTPError as erro:  # 403 é a planilha que não foi compartilhada com a conta de serviço
            raise ErroDaPlanilha(f"{o_que_falhou} recebeu o código {erro.code}") from None
        except Exception as erro:  # noqa: BLE001 - só o tipo do erro, para o token e a chave nunca irem ao log
            raise ErroDaPlanilha(f"{o_que_falhou} falhou ({type(erro).__name__})") from None

    @staticmethod
    def _intervalo(intervalo: str) -> str:
        return "/values/" + urllib.parse.quote(intervalo, safe="!:'")

    def abas(self) -> dict[str, dict]:
        """As abas da planilha: o título leva ao id e ao número de linhas da grade."""
        resposta = self._pedir("GET", "?fields=sheets.properties(sheetId,title,gridProperties.rowCount)",
                               o_que="a leitura das abas")
        return {aba["properties"]["title"]: {"id": aba["properties"]["sheetId"],
                                             "linhas": aba["properties"].get("gridProperties", {}).get("rowCount", 0)}
                for aba in resposta.get("sheets", [])}

    def ler(self, intervalo: str) -> list[list]:
        return self._pedir("GET", self._intervalo(intervalo), o_que=f"a leitura de {intervalo}").get("values", [])

    def gravar(self, intervalo: str, linhas: list[list]) -> None:
        # RAW: o texto entra como texto, e o objeto do contrato que começa com "=" não vira fórmula.
        self._pedir("PUT", self._intervalo(intervalo) + "?valueInputOption=RAW", {"values": linhas},
                    o_que=f"a gravação de {intervalo}")

    def acrescentar(self, intervalo: str, linhas: list[list]) -> None:
        self._pedir("POST", self._intervalo(intervalo) + ":append?valueInputOption=RAW&insertDataOption=INSERT_ROWS",
                    {"values": linhas}, o_que=f"o acréscimo em {intervalo}")

    def limpar(self, intervalo: str) -> None:
        self._pedir("POST", self._intervalo(intervalo) + ":clear", {}, o_que=f"a limpeza de {intervalo}")

    def mudar(self, pedidos: list[dict]) -> None:
        self._pedir("POST", ":batchUpdate", {"requests": pedidos}, o_que="a mudança das abas")


def garantir_abas(planilha: Planilha) -> dict[str, dict]:
    """As duas abas, criadas quando faltam (a das respondidas já com o cabeçalho)."""
    abas = planilha.abas()
    faltam = [titulo for titulo in (ABA_ABERTAS, ABA_RESPONDIDAS) if titulo not in abas]
    if faltam:
        planilha.mudar([{"addSheet": {"properties": {"title": titulo}}} for titulo in faltam])
        if ABA_RESPONDIDAS in faltam:
            planilha.gravar(f"'{ABA_RESPONDIDAS}'!A1", [CABECALHO_RESPONDIDAS])
        abas = planilha.abas()
    return abas


# ---------- o que a pessoa digitou ----------

def _chao(texto: object) -> str:
    """O texto sem acento, em minúsculas e com um espaço só, para "Licenca" e "licença " valerem o mesmo."""
    sem_acento = "".join(letra for letra in unicodedata.normalize("NFD", str(texto or ""))
                         if unicodedata.category(letra) != "Mn")
    return " ".join(sem_acento.lower().split())


_DA_LISTA = {_chao(texto): texto for texto in LISTA}


def _versao(valor: str) -> str:
    """A versão do critério como a gravação espera. A planilha pode mostrar 2026-12-13 como 13/12/2026."""
    casou = _DATA_BR.match(valor)
    return f"{casou.group(3)}-{casou.group(2)}-{casou.group(1)}" if casou and not _VERSAO_ISO.match(valor) else valor


def preenchidas(planilha: Planilha) -> dict:
    """Lê a aba das abertas e separa o que a pessoa preencheu.

    Saída: {"respostas": [...], "linhas": {(fonte, id): a linha da aba em dicionário}, "fora_da_lista": [...],
    "digitado": {(fonte, id): (classificação, motivo)}}. respostas tem o formato da volta por arquivo. digitado traz
    toda linha com alguma coisa nas duas colunas da pessoa, e quem regrava a aba tira dali o que já foi gravado.
    """
    saida: dict = {"respostas": [], "linhas": {}, "fora_da_lista": [], "digitado": {}}
    if ABA_ABERTAS not in garantir_abas(planilha):
        return saida
    tabela = planilha.ler(f"'{ABA_ABERTAS}'!A1:J")
    if not tabela:
        return saida
    cabecalho = [_chao(coluna) for coluna in tabela[0]]
    coluna = {nome: next((indice for indice, titulo in enumerate(cabecalho) if titulo.startswith(_chao(nome))), None)
              for nome in CABECALHO_ABERTAS}
    if coluna["id"] is None or coluna["Sua classificação"] is None:
        raise ErroDaPlanilha(f'a aba "{ABA_ABERTAS}" está sem a coluna id ou sem a coluna "Sua classificação"')
    for numero, bruta in enumerate(tabela[1:], start=2):
        linha = {nome: (str(bruta[indice]).strip() if indice is not None and indice < len(bruta) else "")
                 for nome, indice in coluna.items()}
        escolha, motivo, chave = linha["Sua classificação"], linha["Motivo"], (linha["fonte"] or FONTE_PADRAO, linha["id"])
        if not linha["id"] or not (escolha or motivo) or chave in saida["digitado"]:
            continue
        saida["digitado"][chave] = (escolha, motivo)
        if not escolha:
            continue
        da_lista = _DA_LISTA.get(_chao(escolha))
        if da_lista is None:
            saida["fora_da_lista"].append({"linha": numero, "valor": escolha[:60]})
            continue
        resposta = {"id": linha["id"], "modelo": MODELO, "versao_do_criterio": _versao(linha["versao_do_criterio"]),
                    "motivo": motivo[:MOTIVO_MAXIMO], "fonte": chave[0]}
        if da_lista == CONTINUA_DUVIDA:
            achado = _chao(linha["O que o modelo achou"])
            resposta["categoria"] = next((categoria for rotulo, categoria in _CATEGORIA_DO_ROTULO
                                          if achado.startswith(_chao(rotulo))), "outro")
            resposta["duvida"] = True
        else:
            resposta["categoria"] = CATEGORIA_DA_LISTA[da_lista]
        saida["respostas"].append(resposta)
        saida["linhas"][chave] = {**linha, "Sua classificação": da_lista}
    return saida


def acrescentar_respondidas(planilha: Planilha, linhas: list[dict], agora: str) -> None:
    """Põe no fim da aba "Respondidas" as linhas gravadas, com a data e a hora de Brasília da gravação."""
    quando = f"{agora[8:10]}/{agora[5:7]}/{agora[:4]} {agora[11:16]}"
    planilha.acrescentar(f"'{ABA_RESPONDIDAS}'!A1", [
        [linha["Nº"], linha["Órgão"], linha["Objeto do contrato"], linha["Sua classificação"], linha["Motivo"], quando]
        for linha in linhas])


def regravar(planilha: Planilha, duvidas: list[dict], digitado: dict | None = None) -> int:
    """Regrava a aba das abertas só com as dúvidas que continuam abertas e devolve quantas linhas ela tem.

    digitado é o que a pessoa escreveu e ainda não foi gravado (valor fora da lista, motivo sem classificação, resposta
    que o banco recusou): volta para a linha da mesma dúvida. A gravação vem antes da limpeza do resto, para a falha no
    meio não deixar a aba vazia.
    """
    digitado = digitado or {}
    linhas = [CABECALHO_ABERTAS]
    for numero, duvida in enumerate(duvidas, start=1):
        achado = duvida.get("resposta_do_modelo") or {}
        rotulo = ROTULO_DO_MODELO.get(achado.get("classificacao"), str(achado.get("classificacao") or ""))
        fonte = duvida.get("fonte") or FONTE_PADRAO
        escolha, motivo = digitado.get((fonte, duvida["id"]), ("", ""))
        linhas.append([numero, duvida.get("orgao") or "", duvida.get("produto") or "", duvida.get("objeto") or "",
                       f"{rotulo}. {achado.get('motivo') or ''}".strip(), escolha, motivo,
                       duvida["id"], duvida.get("versao_do_criterio") or "", fonte])
    aba = garantir_abas(planilha)[ABA_ABERTAS]
    if aba["linhas"] < len(linhas):
        planilha.mudar([{"appendDimension": {"sheetId": aba["id"], "dimension": "ROWS",
                                             "length": len(linhas) - aba["linhas"]}}])
    planilha.gravar(f"'{ABA_ABERTAS}'!A1", linhas)
    if aba["linhas"] > len(linhas):
        planilha.limpar(f"'{ABA_ABERTAS}'!A{len(linhas) + 1}:J{aba['linhas']}")
    planilha.mudar([
        # A lista da coluna "Sua classificação", da linha 2 até o fim. strict false deixa a pessoa digitar: o valor
        # fora da lista ganha um aviso na célula e fica na aba até ser corrigido.
        {"setDataValidation": {
            "range": {"sheetId": aba["id"], "startRowIndex": 1, "startColumnIndex": 5, "endColumnIndex": 6},
            "rule": {"condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": texto} for texto in LISTA]},
                     "showCustomUi": True, "strict": False}}},
        # As três colunas técnicas (id, versao_do_criterio e fonte) ficam escondidas.
        {"updateDimensionProperties": {
            "range": {"sheetId": aba["id"], "dimension": "COLUMNS", "startIndex": 7, "endIndex": 10},
            "properties": {"hiddenByUser": True}, "fields": "hiddenByUser"}},
    ])
    return len(linhas) - 1


def do_ambiente(ambiente: dict, cliente_ssm: Callable[[], object]) -> tuple[Planilha | None, str | None]:
    """A planilha do ambiente da função, ou None com o aviso que vai para o resumo da rodada.

    Sem o id da planilha, sem o parâmetro no cofre ou com um valor que não é o JSON da conta de serviço, a rodada segue
    como antes (lotes no bucket e respostas por arquivo). O aviso leva o nome do parâmetro e o tipo do erro, nunca o valor.
    """
    identificador = ambiente.get("CARGA_PLANILHA_DAS_DUVIDAS", "")
    parametro = ambiente.get("CARGA_PARAMETRO_DA_PLANILHA", "")
    if not identificador or not parametro:
        return None, "sem a planilha: faltam CARGA_PLANILHA_DAS_DUVIDAS e CARGA_PARAMETRO_DA_PLANILHA no ambiente"
    try:
        valor = cliente_ssm().get_parameter(Name=parametro, WithDecryption=True)["Parameter"]["Value"]
    except Exception as erro:  # noqa: BLE001 - parâmetro que ainda não existe é o caso esperado antes de a chave entrar
        return None, f"sem a planilha: o parâmetro {parametro} não foi lido ({type(erro).__name__})"
    try:
        conta = json.loads(valor)
        if not isinstance(conta, dict) or not conta.get("client_email") or not conta.get("private_key"):
            raise ValueError
    except ValueError:
        return None, f"sem a planilha: o parâmetro {parametro} não é o JSON da conta de serviço"
    return Planilha(conta, identificador), None
