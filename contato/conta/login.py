"""O login das contas do navegador no perfil do Playwright da instância (roadmap 4.9, e as peças do
WhatsApp e do partido).

As peças dele chamam, com o venv ativo:
    python -m contato.conta.login --instancia venda --canal instagram --com-tela
O comando abre o Chromium do Playwright COM tela no perfil persistente da instância, que é o
[caminhos].perfil_navegador do TOML (~/.config/venda/playwright na venda, ~/.config/dcmg/playwright no
partido), na página de login do canal, e espera ele fechar a janela. Quem roda o --com-tela é ele, no
Terminal dele, porque a janela vem para a frente da tela e o comando fica parado até ela fechar. Ele
digita a senha e o código na própria página do site: nenhum dos dois passa pelo programa, que não tem
argumento, variável nem campo para isso, e não escreve nada na página. Antes de abrir o perfil, o
programa desliga o gerenciador de senhas do Chromium no Default/Preferences, para o navegador não
oferecer "Salvar senha?" depois do login. Fechada a janela, o comando confere a sessão sem tela.

    python -m contato.conta.login --instancia venda --canal instagram --confere
abre o mesmo perfil sem tela (headless) e diz se a sessão continua logada. Os dois modos saem 0 com a
sessão logada, 1 deslogada, sem perfil ou interrompida por Ctrl+C, 3 quando a guarda recusa a
instância, o perfil ou a pasta do log, e 4 quando o Playwright falha (Chromium não instalado, site fora
do ar). A conferência olha só o NOME do cookie de sessão, o endereço final e um elemento que só existe
na página logada. Valor de cookie e token nunca saem da função, nem na tela nem no log.

O log é uma linha por chamada em <[caminhos].logs>/login_<aaaa-mm-dd>.log, com a hora, a instância, a
conta e o resultado, e nada mais. O perfil fica com chmod 700, porque o cookie da sessão mora nele.
O Playwright é o do requirements.txt, e o Chromium dele se instala uma vez com
`python -m playwright install chromium`.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from contato import config, db, guarda

CODIGO_LOGADO = 0
CODIGO_DESLOGADO = 1
CODIGO_RECUSADO = 3
CODIGO_ERRO = 4                      # o Playwright falhou: sem o Chromium, site fora do ar
TEMPO_PAGINA_MS = 60_000             # o goto espera até 60 segundos pela página
ESPERA_LOGADO_S = 30                 # o WhatsApp Web leva uns segundos para montar a lista de conversas
IDIOMA = "pt-BR"
FUSO_NAVEGADOR = "America/Sao_Paulo"
ACOES = ("login", "confere")
ESTADOS = ("logado", "deslogado", "sem_perfil", "interrompido")
RESULTADOS = tuple(f"{acao}_{estado}" for acao in ACOES for estado in ESTADOS) + ("erro",)

Fabrica = Callable[[], Any]


class LoginErro(RuntimeError):
    """O Playwright não está instalado neste Python, ou o canal não existe."""


@dataclass(frozen=True)
class Canal:
    nome: str
    url_login: str
    url_confere: str
    cookie_sessao: str | None = None      # o NOME do cookie que só existe com a sessão aberta
    marca_deslogado: str | None = None    # trecho do endereço quando o site manda de volta ao login
    seletor_logado: str | None = None     # um elemento que só aparece na página logada
    agente_sem_headless: bool = False     # a conferência sem tela troca HeadlessChrome por Chrome no user agent


# Os canais com peça que chama este comando no roadmap. facebook e linkedin, que conta_envio.canal
# também aceita, entram no dia em que uma peça os chamar.
CANAIS = {
    "instagram": Canal(
        nome="instagram",
        url_login="https://www.instagram.com/accounts/login/",
        url_confere="https://www.instagram.com/",
        cookie_sessao="sessionid",
        marca_deslogado="/accounts/login",
    ),
    "whatsapp": Canal(
        nome="whatsapp",
        url_login="https://web.whatsapp.com/",
        url_confere="https://web.whatsapp.com/",
        seletor_logado="#pane-side",
        agente_sem_headless=True,
    ),
}


def perfil(cfg: config.Config) -> Path:
    """A pasta do perfil da instância: [caminhos].perfil_navegador do TOML, ou ~/.config/<instancia>/playwright.

    A guarda recusa o perfil que cita a outra instância (contato/guarda.py)."""
    bruto = cfg.dados["caminhos"].get("perfil_navegador") or f"~/.config/{cfg.instancia}/playwright"
    return guarda.conferir_caminho(cfg.instancia, bruto)


def pasta_log(cfg: config.Config) -> Path:
    bruto = cfg.dados["caminhos"].get("logs") or f"~/sistemas/{cfg.instancia}/logs"
    return guarda.conferir_caminho(cfg.instancia, bruto)


def registrar(cfg: config.Config, canal: str, resultado: str) -> str:
    """Grava e devolve a linha do log: hora, instância, conta e resultado, e nada mais.

    O resultado vem de RESULTADOS. Texto livre (mensagem de erro, endereço, cookie) não entra."""
    if resultado not in RESULTADOS:
        raise ValueError(f"resultado fora da lista: {resultado!r}")
    if canal not in CANAIS:
        raise ValueError(f"canal desconhecido: {canal!r}")
    hora = db.agora_iso()
    linha = f"{hora}\tinstancia={cfg.instancia}\tconta={canal}\tresultado={resultado}"
    pasta = pasta_log(cfg)
    pasta.mkdir(parents=True, exist_ok=True)
    with open(pasta / f"login_{hora[:10]}.log", "a", encoding="utf-8") as arquivo:
        arquivo.write(linha + "\n")
    return linha


def _sync_playwright() -> Any:
    """O sync_playwright do pacote fixado no requirements.txt, importado só aqui (os testes trocam esta função)."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as erro:
        raise LoginErro(
            "o playwright nao esta instalado neste python: pip install -r requirements.txt, "
            "depois python -m playwright install chromium"
        ) from erro
    return sync_playwright()


def desligar_gerenciador_de_senhas(pasta: Path) -> Path:
    """Desliga o gerenciador de senhas do Chromium no perfil, antes de o navegador abrir.

    O Playwright abre o Chromium com --password-store=basic e --use-mock-keychain, e nada desliga o
    balão "Salvar senha?" que aparece depois do login. Um clique nele gravaria a senha em
    Default/Login Data, cifrada com a chave fixa do keychain falso, e quem lesse a pasta a recuperaria.
    Aqui o Default/Preferences recebe credentials_enable_service e profile.password_manager_enabled
    falsos. O JSON que já existir é mesclado e só essas duas chaves mudam. Um arquivo ilegível é trocado
    por um JSON novo só com as duas."""
    arquivo = pasta / "Default" / "Preferences"
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        dados = {}
    if not isinstance(dados, dict):
        dados = {}
    dados["credentials_enable_service"] = False
    if not isinstance(dados.get("profile"), dict):
        dados["profile"] = {}
    dados["profile"]["password_manager_enabled"] = False
    provisorio = arquivo.with_name(arquivo.name + ".contato")
    provisorio.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    os.replace(provisorio, arquivo)
    return arquivo


def _agente_sem_headless(pw: Any) -> str | None:
    """O user agent do Chromium sem tela com HeadlessChrome trocado por Chrome, ou None se ele não diz isso.

    O WhatsApp Web costuma mandar o navegador que se diz HeadlessChrome para a página de navegador sem
    suporte, e o whatsapp-web.js troca o user agent pelo mesmo motivo. O texto vem do próprio Chromium do
    Playwright fixado, num navegador descartável que não toca o perfil, e acompanha a versão dele."""
    navegador = pw.chromium.launch(headless=True)
    try:
        agente = str(navegador.new_page().evaluate("() => navigator.userAgent"))
    finally:
        _fechar(navegador)
    return agente.replace("HeadlessChrome", "Chrome") if "HeadlessChrome" in agente else None


def _abrir_contexto(pw: Any, pasta: Path, *, com_tela: bool, agente: str | None = None) -> Any:
    """O contexto persistente no perfil da instância, com o gerenciador de senhas desligado. Com tela, a
    página ocupa a janela inteira. O agente, quando vem, troca o user agent do Chromium sem tela."""
    pasta.mkdir(parents=True, exist_ok=True)
    pasta.chmod(0o700)
    desligar_gerenciador_de_senhas(pasta)
    opcoes: dict[str, Any] = {
        "headless": not com_tela,
        "no_viewport": com_tela,
        "locale": IDIOMA,
        "timezone_id": FUSO_NAVEGADOR,
    }
    if agente is not None:
        opcoes["user_agent"] = agente
    return pw.chromium.launch_persistent_context(str(pasta), **opcoes)


def _pagina(contexto: Any) -> Any:
    """O contexto persistente já nasce com uma aba. Sem ela, abre uma."""
    return contexto.pages[0] if contexto.pages else contexto.new_page()


def _fechar(contexto: Any) -> None:
    """Fecha o contexto ou o navegador. Se ele fechou o navegador inteiro (Cmd+Q), já não há o que fechar."""
    with contextlib.suppress(Exception):
        contexto.close()


def _esperar_fechar(pagina: Any) -> None:
    """Espera a janela fechar, sem limite de tempo. Fechar o navegador inteiro derruba a espera com erro do
    Playwright, e isso também é o fim esperado. Ctrl+C no Terminal sobe como KeyboardInterrupt."""
    try:
        pagina.wait_for_event("close", timeout=0)
    except Exception:  # noqa: BLE001  (o navegador fechado inteiro)
        return


def _logado(contexto: Any, pagina: Any, canal: Canal, espera_s: int) -> bool:
    """A sessão está aberta? Lê só o nome dos cookies, o endereço final e a presença de um elemento."""
    if canal.cookie_sessao is not None:
        nomes = {cookie.get("name") for cookie in contexto.cookies(canal.url_confere)}
        if canal.cookie_sessao not in nomes:
            return False
    if canal.marca_deslogado is not None and canal.marca_deslogado in str(pagina.url):
        return False
    if canal.seletor_logado is None:
        return True
    for _ in range(max(1, espera_s)):
        if pagina.query_selector(canal.seletor_logado) is not None:
            return True
        pagina.wait_for_timeout(1000)
    return False


def _conferir_com(pw: Any, pasta: Path, canal: Canal, espera_s: int) -> bool:
    agente = _agente_sem_headless(pw) if canal.agente_sem_headless else None
    contexto = _abrir_contexto(pw, pasta, com_tela=False, agente=agente)
    try:
        pagina = _pagina(contexto)
        pagina.goto(canal.url_confere, wait_until="domcontentloaded", timeout=TEMPO_PAGINA_MS)
        return _logado(contexto, pagina, canal, espera_s)
    finally:
        _fechar(contexto)


def _canal(nome: str) -> Canal:
    try:
        return CANAIS[nome]
    except KeyError as erro:
        raise LoginErro(f"canal desconhecido: {nome!r} (conhecidos: {', '.join(CANAIS)})") from erro


def conferir(cfg: config.Config, canal: str, *, fabrica: Fabrica | None = None, espera_s: int = ESPERA_LOGADO_S) -> str:
    """Abre o perfil sem tela e devolve 'logado', 'deslogado' ou 'sem_perfil'. Não grava log."""
    alvo = _canal(canal)
    pasta = perfil(cfg)
    if not pasta.is_dir() or not any(pasta.iterdir()):
        return "sem_perfil"
    with (fabrica or _sync_playwright)() as pw:
        return "logado" if _conferir_com(pw, pasta, alvo, espera_s) else "deslogado"


def abrir_login(
    cfg: config.Config,
    canal: str,
    *,
    fabrica: Fabrica | None = None,
    espera_s: int = ESPERA_LOGADO_S,
    avisar: Callable[[str], None] = print,
) -> str:
    """Abre o perfil COM tela na página de login e espera ele fechar a janela. Depois confere sem tela e
    devolve 'logado' ou 'deslogado'. O programa só abre a página: senha e código ele digita no site."""
    alvo = _canal(canal)
    pasta = perfil(cfg)
    with (fabrica or _sync_playwright)() as pw:
        contexto = _abrir_contexto(pw, pasta, com_tela=True)
        try:
            pagina = _pagina(contexto)
            pagina.goto(alvo.url_login, timeout=TEMPO_PAGINA_MS)
            avisar(
                f"[login] {cfg.instancia} {alvo.nome}: a janela do Chromium esta aberta em {alvo.url_login}, "
                f"no perfil {pasta}. Digite a senha e o codigo na pagina e feche a janela quando terminar."
            )
            _esperar_fechar(pagina)
        finally:
            _fechar(contexto)
        return "logado" if _conferir_com(pw, pasta, alvo, espera_s) else "deslogado"


def argumentos(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m contato.conta.login",
        description=(
            "Abre a pagina de login do canal no perfil do Playwright da instancia, "
            "ou confere a sessao sem tela."
        ),
        epilog="Saida: 0 logada, 1 deslogada ou sem perfil, 3 recusado pela guarda, 4 erro do Playwright.",
    )
    parser.add_argument("--instancia", required=True, choices=config.INSTANCIAS, help="venda ou partido")
    parser.add_argument(
        "--canal",
        "--conta",
        dest="canal",
        default="instagram",
        choices=tuple(CANAIS),
        help="a conta a logar (padrao: instagram)",
    )
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--com-tela", action="store_true", help="abre a pagina de login com tela (o padrao)")
    modo.add_argument("--confere", action="store_true", help="abre o perfil sem tela e diz se a sessao continua logada")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = argumentos(sys.argv[1:] if argv is None else list(argv))
    try:
        guarda.conferir_ambiente(args.instancia)
        cfg = config.carregar(args.instancia)
        perfil(cfg)
        pasta_log(cfg)
    except (config.ConfigError, guarda.BancoErrado) as erro:
        print(f"[login] RECUSADO: {erro}", file=sys.stderr)
        return CODIGO_RECUSADO
    acao = "confere" if args.confere else "login"
    try:
        estado = conferir(cfg, args.canal) if args.confere else abrir_login(cfg, args.canal)
    except KeyboardInterrupt:
        estado = "interrompido"
    except Exception as erro:  # noqa: BLE001  (Playwright sem o Chromium, site fora do ar: o log leva só "erro")
        primeira = (str(erro).splitlines() or [""])[0][:300]
        print(f"[login] ERRO ({type(erro).__name__}): {primeira}", file=sys.stderr)
        estado = None
    resultado = "erro" if estado is None else f"{acao}_{estado}"
    print(registrar(cfg, args.canal, resultado).replace("\t", " "))
    if estado is None:
        return CODIGO_ERRO
    return CODIGO_LOGADO if estado == "logado" else CODIGO_DESLOGADO


if __name__ == "__main__":
    raise SystemExit(main())
