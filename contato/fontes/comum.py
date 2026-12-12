"""O que as quatro fontes repartem: nome sem acento, download com retomada e conferência, e a marca de leitura em identidade_do_banco_e_ponto_de_parada_de_cada_fonte."""
from __future__ import annotations

import gzip
import os
import re
import time
import unicodedata
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path

from contato import db

UF_CODIGO = {
    "RO": "11", "AC": "12", "AM": "13", "RR": "14", "PA": "15", "AP": "16", "TO": "17", "MA": "21", "PI": "22",
    "CE": "23", "RN": "24", "PB": "25", "PE": "26", "AL": "27", "SE": "28", "BA": "29", "MG": "31", "ES": "32",
    "RJ": "33", "SP": "35", "PR": "41", "SC": "42", "RS": "43", "MS": "50", "MT": "51", "GO": "52", "DF": "53",
}
PASTA_DADOS_PADRAO = "~/sistemas/dados_fontes"
USER_AGENT = "Mozilla/5.0 (contato, fase 0)"
SEM_COMPRESSAO = {"Accept-Encoding": "identity"}  # o IBGE devolve gzip mesmo sem pedir, e o arquivo baixado tem de ser o texto
BLOCO = 1 << 20
# A espera antes de cada nova tentativa, quando o arquivo chega vazio ou o .zip não abre: 4 tentativas a mais, 7 minutos
# e meio no pior caso. Em 16/11/2026 a Receita mandou o Estabelecimentos6 e o 7 com 0 bytes às 17:10, e às 17:18 o
# mesmo servidor mandou os dois inteiros (368 MB e 337 MB), então a resposta vazia passa em minutos.
ESPERAS_S = (30.0, 60.0, 120.0, 240.0)


class DownloadIncompleto(RuntimeError):
    """O servidor cortou a conexão antes do fim. Rodar de novo retoma de onde parou."""


class DownloadInvalido(RuntimeError):
    """O arquivo chegou vazio, ou o .zip chegou e não abre, em todas as tentativas. O arquivo ruim não fica no disco."""


def sem_acento(texto: str) -> str:
    """Maiúsculas, sem acento e com um espaço só entre as palavras: a chave para casar o NM_UE do TSE com o nome do IBGE."""
    base = unicodedata.normalize("NFD", str(texto))
    base = "".join(c for c in base if unicodedata.category(c) != "Mn")
    return " ".join(base.upper().replace("'", " ").replace("-", " ").split())


def pasta_dados(argumento: str | os.PathLike | None = None) -> Path:
    """A pasta dos arquivos baixados: o argumento, a variável CONTATO_DADOS ou ~/sistemas/dados_fontes. Fora do repositório."""
    return Path(argumento or os.environ.get("CONTATO_DADOS") or PASTA_DADOS_PADRAO).expanduser()


def defeito_do_arquivo(caminho: Path) -> str | None:
    """O que impede o arquivo baixado de seguir para a leitura, ou None quando ele serve.

    Arquivo vazio nunca serve. O .zip tem de abrir (zipfile.is_zipfile lê o diretório no fim do arquivo, sem extrair)."""
    caminho = Path(caminho)
    tamanho = caminho.stat().st_size if caminho.exists() else 0
    if tamanho == 0:
        return "chegou com 0 bytes"
    if caminho.suffix.lower() == ".zip" and not zipfile.is_zipfile(caminho):
        return f"chegou com {tamanho} bytes e não abre como zip"
    return None


def baixar(url: str, destino: Path, *, cabecalhos: Mapping[str, str] | None = None, limite_s: float = 540.0,
           esperas_s: Sequence[float] | None = None, dormir: Callable[[float], None] = time.sleep) -> int:
    """Baixa url para destino, retomando de onde o arquivo parou (cabeçalho Range). Devolve o tamanho final em bytes.

    Arquivo já completo não baixa de novo. Levanta DownloadIncompleto quando a conexão cai no meio. Depois de cada
    tentativa o arquivo é conferido (defeito_do_arquivo): vazio ou .zip que não abre sai do disco, e o download recomeça
    do zero depois da espera seguinte de esperas_s (ESPERAS_S quando None). Se a última tentativa também vem ruim,
    levanta DownloadInvalido, e quem chamou para antes de extrair ou ler o arquivo."""
    destino = Path(destino)
    esperas = tuple(ESPERAS_S if esperas_s is None else esperas_s)
    defeito = None
    for tentativa in range(len(esperas) + 1):
        if tentativa:
            dormir(esperas[tentativa - 1])
        tamanho = _baixar_uma_vez(url, destino, cabecalhos, limite_s)
        defeito = defeito_do_arquivo(destino)
        if defeito is None:
            return tamanho
        destino.unlink(missing_ok=True)  # sem o arquivo ruim, a tentativa seguinte pede o arquivo inteiro, sem Range
    raise DownloadInvalido(
        f"{destino.name} {defeito} em {len(esperas) + 1} tentativas ({url}). O arquivo ruim saiu do disco e nada foi "
        "extraído: rode o download de novo quando o servidor voltar a mandar o arquivo inteiro")


def _baixar_uma_vez(url: str, destino: Path, cabecalhos: Mapping[str, str] | None, limite_s: float) -> int:
    destino.parent.mkdir(parents=True, exist_ok=True)
    cab = {"User-Agent": USER_AGENT, **SEM_COMPRESSAO, **(cabecalhos or {})}
    tamanho = destino.stat().st_size if destino.exists() else 0
    if tamanho:
        cab["Range"] = f"bytes={tamanho}-"
    pedido = urllib.request.Request(url, headers=cab)
    try:
        resposta = urllib.request.urlopen(pedido, timeout=limite_s)
    except urllib.error.HTTPError as erro:
        if erro.code == 416:  # o arquivo local já tem o tamanho todo
            return tamanho
        raise
    with resposta:
        retomou = resposta.status == 206
        esperado = int(resposta.headers.get("Content-Length") or 0)
        modo = "ab" if retomou else "wb"
        if not retomou:
            tamanho = 0
        origem = resposta
        if resposta.headers.get("Content-Encoding", "").lower() == "gzip":  # só os JSON pequenos das APIs chegam assim
            origem, esperado = gzip.GzipFile(fileobj=resposta), 0
        with open(destino, modo) as saida:
            lidos = 0
            while True:
                bloco = origem.read(BLOCO)
                if not bloco:
                    break
                saida.write(bloco)
                lidos += len(bloco)
    if esperado and lidos < esperado:
        raise DownloadIncompleto(f"{url}: vieram {lidos} de {esperado} bytes, rode de novo para retomar")
    return tamanho + lidos


def gravar_marca(con: db.Conexao, fonte: str, ultima_data: str) -> None:
    """identidade_do_banco_e_ponto_de_parada_de_cada_fonte, chave <fonte>.ultima_data: de onde a fonte parou (docs/banco_de_dados.md, ficha de identidade_do_banco_e_ponto_de_parada_de_cada_fonte)."""
    con.execute(
        "INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s) ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor",
        (f"{fonte}.ultima_data", ultima_data),
    )


def gravar_contagem(con: db.Conexao, chave: str, valor: int) -> None:
    """identidade_do_banco_e_ponto_de_parada_de_cada_fonte, chave <chave>: uma contagem lida da fonte, para o aceite comparar com o banco."""
    con.execute(
        "INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s) ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor",
        (chave, str(valor)),
    )


def hoje() -> str:
    return db.agora_iso()[:10]


# A fila dos dois leitores de pessoa (pncp_assinatura e portal_prefeitura). A prefeitura em que a tentativa não deu
# pessoa fica com o dia e o motivo em identidade_do_banco_e_ponto_de_parada_de_cada_fonte, na chave <fonte>.tentativa.<cnpj>, e a rodada seguinte só chega nela depois
# de todas as que nunca ficaram sem pessoa. Na primeira rodada da nuvem, em 17/11/2026, 20 das 200 prefeituras do PNCP
# e 12 das 100 do portal ficaram sem pessoa. Na ordem do CNPJ elas voltavam todo dia para a frente da fila e gastavam o
# teto de prefeituras da rodada (--max-orgaos) antes das que ainda não tinham sido lidas.
TENTATIVA_OK = "ok"


def tentativas_sem_pessoa(con: db.Conexao, fonte: str) -> dict[str, str]:
    """{cnpj: "AAAA-MM-DD motivo"} das prefeituras em que a última tentativa da fonte não deu pessoa."""
    prefixo = f"{fonte}.tentativa."
    saida: dict[str, str] = {}
    for linha in con.execute("SELECT chave, valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE starts_with(chave, %s)", (prefixo,)):
        if not linha[1].endswith(f" {TENTATIVA_OK}"):
            saida[linha[0][len(prefixo):]] = linha[1]
    return saida


def gravar_tentativa(con: db.Conexao, fonte: str, cnpj: str, motivo: str) -> None:
    """identidade_do_banco_e_ponto_de_parada_de_cada_fonte, chave <fonte>.tentativa.<cnpj> = "AAAA-MM-DD motivo": o dia da última tentativa e por que ela não deu pessoa.

    O motivo TENTATIVA_OK tira a prefeitura do fim da fila, quando uma tentativa posterior dá pessoa. A linha é
    trocada e nunca apagada, porque o usuário restrito da nuvem não apaga linha (carga_mapa/permissoes.py)."""
    with db.escrever(con):
        con.execute(
            "INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s) ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor",
            (f"{fonte}.tentativa.{cnpj}", f"{hoje()} {motivo}"),
        )


def fila(cnpjs: Iterable[str], tentativas: Mapping[str, str]) -> list[str]:
    """A ordem em que a rodada tenta as prefeituras: primeiro as que nunca ficaram sem pessoa, na ordem do CNPJ, e
    depois as que ficaram, da tentativa mais antiga para a mais nova."""
    return sorted(cnpjs, key=lambda cnpj: (tentativas.get(cnpj, "")[:10], cnpj))


PADRAO_SO_DIGITOS = re.compile(r"\D")


def normalizar_numero(texto: str) -> str:
    """Só os dígitos, sem o 55 do país, e com o nono dígito quando o número de 10 dígitos é de celular."""
    digitos = re.sub(r"\D", "", str(texto))
    if len(digitos) in (12, 13) and digitos.startswith("55"):
        digitos = digitos[2:]
    if len(digitos) == 10 and digitos[2] in "6789":
        digitos = digitos[:2] + "9" + digitos[2:]
    return digitos
