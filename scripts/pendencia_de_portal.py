"""A leitura que espera um portal de fora voltar não segura o lote seguinte (Decisão 341, opção A, 28/12/2026).

Por que existe: a publicação só fecha quando cada função que mudou roda certo, e a seguinte espera por isso. O leitor dos pagamentos depende do portal da
prefeitura, que responde 500 de madrugada, e em 28/12/2026 dois lotes prontos ficaram parados das 02:15 às 06:43.
A regra: "Quando o portal já estava fora antes da publicação, o lote fecha com uma pendência, o seguinte pode subir, e a leitura é refeita quando o portal
volta. Se ela falhar com o portal no ar, a publicação seguinte para."

Quem usa: o roda_lote_fila.sh e o confere_funcoes_do_lote.py, que moram fora do repositório e usam a cópia deste arquivo que fica ao lado deles. A cópia é
trocada à mão depois da conferência. O lote nunca é julgado pela versão que ele mesmo traz.
Uso: python3 pendencia_de_portal.py, chamado pelo roteiro logo antes de publicar. Ele faz um pedido só ao portal, de até 90 s, e escreve no registro do lote
uma linha com a hora e a resposta. Essa linha é a primeira prova.
O que acontece depois da publicação (decide), só para as funções de PORTAIS:
1- A resposta de antes da publicação tem de ser portal fora do ar: erro 5xx ou tempo esgotado. A última rodada do relógio não serve de prova, porque ela pode
   ser de horas antes: em 28/12/2026 a das 22:58 deu certo, e o lote das 00:43 já saiu com o portal fora.
2- Toda rodada da versão nova que lê os pagamentos tem de ter caído pela resposta do portal, em todos os meses que ela pediu. Uma falha nossa, mesmo antiga, ou uma
   rodada aberta tira a espera. As outras operações da função, como a rotina do plano anual, rodam na mesma versão e não leem esse portal: a falha delas nunca é dele, e
   segura o lote.
3- Um pedido feito agora pelo curl, sem o código do leitor, tem de cair do mesmo jeito. Ele só é feito quando 1 e 2 valem.
Saída: (vale, frase). A frase diz a hora, a resposta do portal e como refazer a leitura, ou por que a espera não vale.
O que não conta como portal fora: a conexão que nem abre (URLError no leitor, erro do curl que não é tempo), porque pode ser rede nossa, e a página que
responde com o formulário quebrado. Nesses casos o lote fica sem conferir, como antes."""
import re
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

AGENTE = "carga-mapa/1.0"
ESPERA_S = 90            # o mesmo tempo que o leitor espera por pedido. Em 28/12/2026 o portal levou uns 60 s para responder o erro 500
RODADAS = 100            # umas três semanas do leitor dos pagamentos
CURL_TEMPO_ESGOTADO = 28


@dataclass(frozen=True)
class Portal:
    nome: str
    pagina: str          # a página que o leitor abre primeiro
    programa: str        # o nome do programa que lê o portal, no registro de rodada
    comeco: str          # o que vem antes dos motivos, no erro que o leitor grava
    agenda: str          # quando o relógio chama a leitura
    a_mao: str           # a entrada para refazer a leitura à mão


PORTAIS = {
    "carga-mapa-compras-leitor": Portal(
        nome="o portal Contas Públicas da prefeitura", pagina="https://contaspublicas.contagem.mg.gov.br/relatorio/pagamentosDespesas",
        programa="carga-mapa-compras-leitor pagamentos.ler", comeco="a leitura dos pagamentos ficou pela metade ou recusou linha: ",
        agenda="às 05:00, 07:00, 09:00 e 11:00", a_mao='{"op": "pagamentos.ler", "tenta_ate": 11}'),
}
_CAIU = re.compile(r"\d{4}-\d\d: o portal (?:respondeu (5\d\d) a \S+|nao respondeu \(TimeoutError\)), em \d+ tentativa\(s\)")

BR = timezone(timedelta(hours=-3))
FORA, NO_AR = "fora do ar", "não estava fora do ar"
_PERGUNTA = re.compile(rf"(\d\d:\d\d:\d\d) Antes de publicar, pergunta ao portal de (\S+): ({FORA}|{NO_AR}), (.+)\.")


def linha_da_pergunta(funcao: str, hora: str, fora: bool, resposta: str) -> str:
    return f"{hora} Antes de publicar, pergunta ao portal de {funcao}: {FORA if fora else NO_AR}, {resposta}."


def pergunta_antes_de_publicar(roda: Callable = subprocess.run) -> None:
    """Uma pergunta a cada portal, com a hora da resposta. Quem guarda a linha é o roteiro, no registro do lote."""
    for funcao, portal in PORTAIS.items():
        fora, resposta = pergunta(portal, roda)
        print(linha_da_pergunta(funcao, f"{datetime.now(BR):%H:%M:%S}", fora, resposta), flush=True)


def de_antes(registros: Iterable[str], lote: str, funcao: str) -> tuple[str, bool, str] | None:
    """(hora, estava fora, resposta) da pergunta feita antes da última publicação do lote. registros são os textos dele, do mais velho ao mais novo."""
    achada = None
    for texto in registros:
        feita = None
        for linha in texto.splitlines():
            if (c := _PERGUNTA.fullmatch(linha)) and c[2] == funcao:
                feita = (c[1], c[3] == FORA, c[4])
            elif re.match(rf"\d\d:\d\d:\d\d Começa a publicação do lote {re.escape(lote)}\b", linha):
                achada, feita = feita, None
    return achada


def consulta(portal: Portal, tabela: str) -> str:
    """As últimas rodadas de todas as operações da função, porque todas rodam na mesma versão."""
    return (f"SELECT job, inicio, estado, left(coalesce(erro, ''), 4000) FROM {tabela} "
            f"WHERE split_part(job, ' ', 1) = '{portal.programa.split()[0]}' ORDER BY inicio DESC LIMIT {RODADAS}")


def do_portal(portal: Portal, erro: str) -> str | None:
    """O que o portal respondeu, quando todos os motivos da falha são dele. Um motivo de outro tipo, ou um texto desconhecido, dá None."""
    _, achou, motivos = erro.partition(portal.comeco)
    casos = [_CAIU.fullmatch(m.strip()) for m in motivos.split(" | ")] if achou else []
    if not casos or not all(casos):
        return None
    return " e ".join(dict.fromkeys(f"erro {c[1]}" if c[1] else "tempo esgotado" for c in casos))


def pergunta(portal: Portal, roda: Callable = subprocess.run) -> tuple[bool, str]:
    """(o portal está fora, o que ele respondeu). Um pedido só, sem seguir desvio e sem repetir."""
    r = roda(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", str(ESPERA_S), "-A", AGENTE, portal.pagina], capture_output=True, text=True)
    if r.returncode == CURL_TEMPO_ESGOTADO:
        return True, "tempo esgotado"
    if r.returncode:
        return False, f"o pedido não chegou ao portal, erro {r.returncode} do curl"
    codigo = r.stdout.strip()
    return bool(re.fullmatch(r"5\d\d", codigo)), f"resposta {codigo}"


def decide(portal: Portal, antes: tuple[str, bool, str] | None, rodadas: Iterable[tuple[str, datetime, str, str]], troca: datetime,
           perguntar: Callable[[], tuple[bool, str]]) -> tuple[bool, str]:
    """(a espera vale, a frase). antes é o que de_antes leu. rodadas são (programa, começo, estado, erro), em qualquer ordem, e só
    contam as da versão nova."""
    if antes is None:
        return False, "ninguém perguntou ao portal antes de publicar"
    if not antes[1]:
        return False, f"às {antes[0]}, logo antes da publicação, o portal não estava fora ({antes[2]})"
    chamada = "a versão nova ainda não foi chamada"
    for programa, inicio, estado, erro in sorted((r for r in rodadas if r[1] >= troca), key=lambda r: r[1]):
        if programa != portal.programa and estado == "ok":
            continue
        resposta = do_portal(portal, erro) if programa == portal.programa and estado == "falhou" else None
        if not resposta:
            como = {"ok": "deu certo", "falhou": "caiu por outro motivo, que não é a resposta do portal"}.get(estado, "ainda não terminou")
            return False, f"a rodada da versão nova em {programa.partition(' ')[2]}, das {inicio:%H:%M de %d/%m}, {como}"
        chamada = f"a versão nova foi chamada às {inicio:%H:%M} e caiu com {resposta}"
    fora, agora = perguntar()
    if not fora:
        return False, f"{portal.nome} não está fora agora ({agora}): refaça a leitura à mão com {portal.a_mao}"
    return True, (f"{portal.nome} já estava fora às {antes[0]}, logo antes da publicação ({antes[2]}), e segue fora agora ({agora}), em pedidos sem o nosso "
                  f"código, e {chamada}. A leitura roda sozinha {portal.agenda}, e à mão com {portal.a_mao}")


if __name__ == "__main__":
    pergunta_antes_de_publicar()
