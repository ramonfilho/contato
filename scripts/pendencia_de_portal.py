"""A leitura que espera um portal de fora voltar não segura o lote seguinte (Decisão 341, opção A, 28/12/2026).

Por que existe: a publicação só fecha quando cada função que mudou roda certo, e a seguinte espera por isso. O leitor dos pagamentos depende do portal da
prefeitura, que responde 500 de madrugada, e em 28/12/2026 dois lotes prontos ficaram parados das 02:15 às 06:43.
A regra: "Quando o portal já estava fora antes da publicação, o lote fecha com uma pendência, o seguinte pode subir, e a leitura é refeita quando o portal
volta. Se ela falhar com o portal no ar, a publicação seguinte para."

Quem usa: o confere_funcoes_do_lote.py, que mora com o roda_lote_fila.sh fora do repositório e usa a cópia deste arquivo que fica ao lado dele. A cópia é
trocada à mão depois da conferência. O lote nunca é julgado pela versão que ele mesmo traz.
Entrada: as rodadas do programa no registro da nuvem, a hora em que o código da função foi trocado e a resposta do portal agora.
O que acontece (decide), só para as funções de PORTAIS:
1- Toda rodada da versão nova tem de ter caído pela resposta do portal. Uma falha nossa, mesmo antiga, ou uma rodada aberta tira a espera.
2- A última rodada antes da troca também tem de ter caído pela resposta do portal: erro 5xx ou tempo esgotado, em todos os meses que ela pediu.
3- Um pedido feito agora pelo curl, sem o código do leitor, tem de cair do mesmo jeito. Ele só é feito quando 1 e 2 valem.
Saída: (vale, frase). A frase diz a hora, a resposta do portal e como refazer a leitura, ou por que a espera não vale.
O que não conta como portal fora: a conexão que nem abre (URLError no leitor, erro do curl que não é tempo), porque pode ser rede nossa, e a página que
responde com o formulário quebrado. Nesses casos o lote fica sem conferir, como antes."""
import re
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime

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
    a_mao: str           # a entrada para refazer a leitura à mão


PORTAIS = {
    "carga-mapa-compras-leitor": Portal(
        nome="o portal Contas Públicas da prefeitura", pagina="https://contaspublicas.contagem.mg.gov.br/relatorio/pagamentosDespesas",
        programa="carga-mapa-compras-leitor pagamentos.ler", comeco="a leitura dos pagamentos ficou pela metade ou recusou linha: ",
        a_mao='{"op": "pagamentos.ler", "tenta_ate": 11}'),
}
_CAIU = re.compile(r"\d{4}-\d\d: o portal (?:respondeu (5\d\d) a \S+|nao respondeu \(TimeoutError\)), em \d+ tentativa\(s\)")


def consulta(portal: Portal, tabela: str) -> str:
    return (f"SELECT inicio, estado, left(coalesce(erro, ''), 4000) FROM {tabela} WHERE job = '{portal.programa}' "
            f"ORDER BY inicio DESC LIMIT {RODADAS}")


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


def decide(portal: Portal, rodadas: Iterable[tuple[datetime, str, str]], troca: datetime, perguntar: Callable[[], tuple[bool, str]]) -> tuple[bool, str]:
    """(a espera vale, a frase). rodadas são (começo, estado, erro), em qualquer ordem. A de antes da troca é a da versão anterior."""
    em_ordem = sorted(rodadas, key=lambda r: r[0])
    antes, novas = [r for r in em_ordem if r[0] < troca], [r for r in em_ordem if r[0] >= troca]
    if not antes:
        return False, "não há rodada de antes do lote para comparar"
    respostas = []
    for quem, (inicio, estado, erro) in [("a última rodada antes do lote", antes[-1]), *(("a rodada da versão nova", r) for r in novas)]:
        resposta = do_portal(portal, erro) if estado == "falhou" else None
        if not resposta:
            como = {"ok": "deu certo", "falhou": "caiu por outro motivo, que não é a resposta do portal"}.get(estado, "ainda não terminou")
            return False, f"{quem}, das {inicio:%H:%M de %d/%m}, {como}"
        respostas.append(resposta)
    fora, agora = perguntar()
    if not fora:
        return False, f"{portal.nome} não está fora agora ({agora}): refaça a leitura à mão com {portal.a_mao}"
    return True, (f"{portal.nome} já estava fora antes do lote: a última rodada da versão anterior, das {antes[-1][0]:%H:%M de %d/%m}, caiu com {respostas[0]}. "
                  f"Agora ele deu {agora} a um pedido sem o nosso código. Refaça a leitura quando ele voltar: {portal.a_mao}")
