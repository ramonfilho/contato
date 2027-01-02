"""A abertura da tela feita à mão vale como prova quando uma rodada rápida trocou a tela depois da publicação (Decisão 419, 02/01/2027).

Por que existe: a publicação só fecha quando cada função que mudou roda certo, e a seguinte espera por isso. A prova da tela do piloto era só o passo da publicação que abre a entrada.
Desde 02/01/2027 o caminho rápido das telas troca a função da tela de novo, minutos depois, e esse passo fica sempre mais velho que a troca: o lote nunca fechava.
A regra: "o programa de publicar pode aceitar o teste da tela feito à mão, hoje e sempre que uma rodada rápida trocar a tela? [...] O teste continua obrigatório."
Resposta do Ramon, 02/01/2027, 10:38:56: "419: SIM".

Uso: python3 prova_da_tela.py, à mão, depois de cada rodada rápida. Ele lê na nuvem a versão que está no ar, abre a página pelo site, lê a versão de novo e escreve uma linha em
aberturas_da_tela.txt, ao lado deste arquivo, com a hora, a resposta e a versão. Saída 0 quando a página abriu certa, e 1 quando não.
Quem usa a linha (procura): o confere_funcoes_do_lote.py, que mora fora do repositório e usa a cópia deste arquivo que fica ao lado dele. A cópia é trocada à mão depois da conferência,
junto com a chamada: na função carga-mapa-compras-tela, quando a prova pelo passo não serve, ele pede procura(a hora em que o passo do lote passou, a hora da troca).
A abertura só vale quando as três coisas são verdade:
1- O passo da publicação do próprio lote passou, e a troca veio depois dele. A publicação que não provou a tela não se salva por aqui.
2- A abertura é da versão que está no ar agora, e foi feita depois da troca. Outra rodada rápida pede outra abertura.
3- A última abertura dessa versão deu certo. Sem abertura, ou com a última errada, o lote continua sem conferir.
A página é a Esqueci a senha, porque o site nunca a guarda em cache. A entrada fica guardada por 5 minutos, e abrir ela pode não chegar à função.
O que a prova não alcança: ela diz que a função sobe e desenha uma página. A página que mudou se prova à parte."""
import json
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

FUNCAO = "carga-mapa-compras-tela"
PAGINA = "https://bring-data.com/prefeituras/compras/esqueci-a-senha"
TITULO = "<h1>Esqueci a senha</h1>"
ARQUIVO = Path(__file__).resolve().parent / "aberturas_da_tela.txt"
BR = timezone(timedelta(hours=-3))
FOLGA = timedelta(seconds=20)       # a mesma do confere_funcoes_do_lote.py: a chamada junto da troca ainda pode cair na versão velha
ESPERA_S = 30
CERTA, ERRADA = "abriu certa", "não abriu certa"
_LINHA = re.compile(rf"(\d\d/\d\d/\d{{4}} \d\d:\d\d:\d\d) A tela ({CERTA}|{ERRADA}), (.+), na versão (\S+)\.")


@dataclass(frozen=True)
class Abertura:
    hora: datetime
    certa: bool
    resposta: str
    versao: str          # o CodeSha256 da função, que a nuvem calcula do código


def linha(a: Abertura) -> str:
    return f"{a.hora:%d/%m/%Y %H:%M:%S} A tela {CERTA if a.certa else ERRADA}, {a.resposta}, na versão {a.versao}."


def le(texto: str) -> list[Abertura]:
    """As aberturas do arquivo, na ordem. Linha de outro formato não conta."""
    casos = (_LINHA.fullmatch(x.strip()) for x in texto.splitlines())
    return [Abertura(datetime.strptime(c[1], "%d/%m/%Y %H:%M:%S").replace(tzinfo=BR), c[2] == CERTA, c[3], c[4]) for c in casos if c]


def decide(passo: datetime | None, troca: datetime, versao: str, aberturas: Iterable[Abertura]) -> tuple[datetime | None, str]:
    """(a hora da abertura que vale ou None, a frase). passo é a hora em que o passo da publicação do lote abriu a entrada certa. troca e versao são da função que está no ar."""
    if passo is None:
        return None, "o passo da publicação que abre a entrada não passou, e a abertura à mão não serve no lugar dele"
    if troca <= passo:
        return None, "nenhuma rodada rápida trocou a tela depois da publicação, e a prova é a do passo dela"
    a_mao = "Abra com python3 prova_da_tela.py"
    destas = [a for a in aberturas if a.versao == versao and a.hora >= troca + FOLGA]
    if not destas:
        return None, f"uma rodada rápida trocou a tela às {troca:%H:%M:%S}, e ninguém abriu a tela nessa versão. {a_mao}"
    ultima = max(destas, key=lambda a: (a.hora, not a.certa))      # no mesmo segundo, a errada manda
    if not ultima.certa:
        return None, f"a última abertura à mão, às {ultima.hora:%H:%M:%S}, não deu certo ({ultima.resposta}). {a_mao}"
    return ultima.hora, f"aberta à mão às {ultima.hora:%H:%M:%S}, {ultima.resposta}, na versão {versao[:12]}, que uma rodada rápida pôs no ar às {troca:%H:%M:%S}"


class NuvemNaoRespondeu(Exception):
    """Ninguém sabe que versão está no ar, e nenhuma abertura vale."""


def no_ar(roda: Callable = subprocess.run) -> tuple[str, bool]:
    """(a versão da função, se a troca dela já terminou)."""
    r = roda(["aws", "lambda", "get-function-configuration", "--function-name", FUNCAO, "--query", "[CodeSha256, LastUpdateStatus]", "--output", "json",
              "--profile", "agentes", "--region", "us-east-1"], capture_output=True, text=True)
    if r.returncode:
        raise NuvemNaoRespondeu(" ".join(r.stderr.split())[:200] or f"erro {r.returncode}")
    try:
        versao, estado = json.loads(r.stdout)
    except (ValueError, TypeError):
        raise NuvemNaoRespondeu("resposta vazia ou de outro formato") from None
    if not versao or not isinstance(versao, str):
        raise NuvemNaoRespondeu("resposta sem a versão")
    return versao, estado == "Successful"


def abre(roda: Callable = subprocess.run, agora: Callable[[], datetime] = lambda: datetime.now(BR)) -> Abertura:
    """Um pedido só, sem repetir. A hora é a de antes do pedido. A versão que muda no meio não prova nenhuma das duas."""
    versao, parada = no_ar(roda)
    hora = agora().replace(microsecond=0)
    r = roda(["curl", "-s", "-i", "--max-time", str(ESPERA_S), PAGINA], capture_output=True, text=True)
    cabeca, _, corpo = r.stdout.replace("\r\n", "\n").partition("\n\n")
    codigo = (re.match(r"HTTP/\S+ (\d{3})", cabeca) or [None, None])[1]
    if r.returncode:
        certa, resposta = False, f"o pedido caiu com o erro {r.returncode} do curl"
    elif codigo != "200":
        certa, resposta = False, f"resposta {codigo}"
    elif re.search(r"(?im)^age:", cabeca):
        certa, resposta = False, "resposta guardada pelo site, que não chegou à função"
    elif TITULO not in corpo:
        certa, resposta = False, "resposta 200 sem o título da página"
    else:
        certa, resposta = True, "resposta 200"
    if not parada or no_ar(roda) != (versao, True):
        certa, resposta = False, f"{resposta}, com a função sendo trocada"
    return Abertura(hora, certa, resposta, versao)


def procura(passo: datetime | None, troca: datetime, arquivo: Path = ARQUIVO, roda: Callable = subprocess.run) -> tuple[datetime | None, str]:
    """O que o confere_funcoes_do_lote.py pergunta: decide, com a versão que está no ar agora e as aberturas do arquivo."""
    try:
        versao, parada = no_ar(roda)
    except NuvemNaoRespondeu as erro:
        return None, f"a nuvem não disse que versão da tela está no ar: {erro}"
    if not parada:
        return None, "a função da tela está sendo trocada agora"
    return decide(passo, troca, versao, le(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else [])


def principal(arquivo: Path = ARQUIVO, roda: Callable = subprocess.run) -> int:
    try:
        aberta = abre(roda)
    except NuvemNaoRespondeu as erro:
        print(f"A tela não foi provada: a nuvem não disse que versão está no ar ({erro}).")
        return 1
    with arquivo.open("a", encoding="utf-8") as f:
        f.write(linha(aberta) + "\n")
    print(linha(aberta))
    return 0 if aberta.certa else 1


if __name__ == "__main__":
    sys.exit(principal())
