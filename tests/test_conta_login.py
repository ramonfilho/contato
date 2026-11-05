"""O login das contas do navegador (contato/conta/login.py) com um Playwright falso: nenhum navegador de
verdade, nenhuma rede. O que o teste segura: o perfil de cada instância, a recusa da instância
desconhecida e do perfil da outra instância, o --confere logado e deslogado, o login com tela que espera
a janela fechar, o gerenciador de senhas desligado no perfil, e a prova de que nada parecido com senha,
cookie ou token vai para arquivo ou log."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from contato import config, guarda
from contato.conta import login

RAIZ = Path(__file__).resolve().parent.parent
VALOR_COOKIE = "VALOR-DO-COOKIE-QUE-NUNCA-SAI-" + "0123456789abcdef"
AGENTE_SEM_TELA = (
    "Mozilla/5.0 (Macintosh, Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
    "HeadlessChrome/151.0.0.0 Safari/537.36"
)
LINHA_LOG = re.compile(r"^\S+\tinstancia=(venda|partido)\tconta=(instagram|whatsapp)\tresultado=[a-z_]+$")


class _Pagina:
    def __init__(self, falso):
        self.falso = falso
        self.url = "about:blank"

    def goto(self, url, **opcoes):
        self.falso.visitas.append(url)
        self.url = self.falso.url_final or url

    def wait_for_event(self, evento, timeout=None):
        self.falso.esperas_fechar.append((evento, timeout))
        if self.falso.ao_esperar is not None:
            raise self.falso.ao_esperar

    def query_selector(self, seletor):
        self.falso.seletores.append(seletor)
        return object() if self.falso.seletor_presente else None

    def wait_for_timeout(self, ms):
        self.falso.pausas += 1


class _Contexto:
    def __init__(self, falso):
        self.falso = falso
        self.pages = [_Pagina(falso)]

    def cookies(self, url=None):
        return [dict(cookie) for cookie in self.falso.cookies]

    def new_page(self):
        return _Pagina(self.falso)

    def close(self):
        self.falso.fechados += 1


class _Descartavel:
    """O navegador descartável sem perfil que só lê o user agent."""

    def __init__(self, falso):
        self.falso = falso

    def new_page(self):
        return self

    def evaluate(self, expressao):
        return self.falso.agente

    def close(self):
        self.falso.descartaveis_fechados += 1


class _Chromium:
    def __init__(self, falso):
        self.falso = falso

    def launch(self, **opcoes):
        self.falso.descartaveis.append(opcoes)
        return _Descartavel(self.falso)

    def launch_persistent_context(self, user_data_dir, **opcoes):
        if self.falso.erro_ao_abrir is not None:
            raise self.falso.erro_ao_abrir
        self.falso.lancamentos.append((user_data_dir, opcoes))
        Path(user_data_dir, "Default").mkdir(parents=True, exist_ok=True)
        return _Contexto(self.falso)


class _PlaywrightFalso:
    """Faz o papel de sync_playwright(): é a fábrica, o gerenciador de contexto e o objeto com .chromium."""

    def __init__(
        self, cookies=(), url_final=None, seletor_presente=False, ao_esperar=None, erro_ao_abrir=None,
        agente=AGENTE_SEM_TELA,
    ):
        self.cookies = list(cookies)
        self.agente = agente
        self.descartaveis = []
        self.descartaveis_fechados = 0
        self.url_final = url_final
        self.seletor_presente = seletor_presente
        self.ao_esperar = ao_esperar
        self.erro_ao_abrir = erro_ao_abrir
        self.chromium = _Chromium(self)
        self.lancamentos = []
        self.visitas = []
        self.esperas_fechar = []
        self.seletores = []
        self.pausas = 0
        self.fechados = 0
        self.chamadas = 0

    def __call__(self):
        self.chamadas += 1
        return self

    def __enter__(self):
        return self

    def __exit__(self, *erro):
        return False


@pytest.fixture
def casa(tmp_path, monkeypatch):
    """HOME num diretório temporário: o perfil e o log do TOML (~/...) caem aqui, nunca na casa dele."""
    monkeypatch.setenv("HOME", str(tmp_path))
    for nome in [nome for nome in os.environ if nome.startswith("CONTATO_")]:
        monkeypatch.delenv(nome)
    return tmp_path


def _falso(monkeypatch, **opcoes):
    falso = _PlaywrightFalso(**opcoes)
    monkeypatch.setattr(login, "_sync_playwright", falso)
    return falso


def _perfil_com_sessao(casa, pasta=".config/venda/playwright"):
    perfil = casa / pasta
    (perfil / "Default").mkdir(parents=True)
    return perfil


def _logs(casa, instancia="venda"):
    return sorted((casa / "sistemas" / instancia / "logs").glob("login_*.log"))


def _cookie_sessao(nome="sessionid"):
    return {"name": nome, "value": VALOR_COOKIE, "domain": ".instagram.com", "path": "/"}


def test_perfil_por_instancia_vem_do_toml(casa):
    assert login.perfil(config.carregar("venda")) == casa / ".config" / "venda" / "playwright"
    assert login.perfil(config.carregar("partido")) == casa / ".config" / "dcmg" / "playwright"


def test_perfil_sem_chave_no_toml_cai_em_config_instancia_playwright(casa):
    cfg = config.Config(instancia="venda", caminho=Path("x.toml"), dados={"caminhos": {}})
    assert login.perfil(cfg) == casa / ".config" / "venda" / "playwright"


def test_perfil_que_cita_a_outra_instancia_e_recusado(casa):
    caminhos = {"perfil_navegador": "~/.config/partido/playwright"}
    cfg = config.Config(instancia="venda", caminho=Path("x.toml"), dados={"caminhos": caminhos})
    with pytest.raises(guarda.BancoErrado):
        login.perfil(cfg)


def test_instancia_desconhecida_e_recusada(casa, monkeypatch, capsys):
    falso = _falso(monkeypatch)
    with pytest.raises(SystemExit) as saida:
        login.main(["--instancia", "dcmg", "--confere"])
    assert saida.value.code == 2
    with pytest.raises(config.ConfigError):
        config.carregar("dcmg")
    assert falso.chamadas == 0
    assert not (casa / ".config").exists()


def test_ambiente_da_outra_instancia_sai_com_codigo_3(casa, monkeypatch, capsys):
    falso = _falso(monkeypatch)
    monkeypatch.setenv("CONTATO_BANCO", "postgresql://127.0.0.1:5499/partido")
    assert login.main(["--instancia", "venda", "--confere"]) == login.CODIGO_RECUSADO
    assert "RECUSADO" in capsys.readouterr().err
    assert falso.chamadas == 0


def test_confere_logado_sai_0_sem_tela(casa, monkeypatch, capsys):
    perfil = _perfil_com_sessao(casa)
    falso = _falso(monkeypatch, cookies=[_cookie_sessao()])
    assert login.main(["--instancia", "venda", "--canal", "instagram", "--confere"]) == login.CODIGO_LOGADO
    assert len(falso.lancamentos) == 1
    pasta, opcoes = falso.lancamentos[0]
    assert pasta == str(perfil)
    assert opcoes["headless"] is True
    assert falso.visitas == ["https://www.instagram.com/"]
    assert falso.fechados == 1
    assert "resultado=confere_logado" in capsys.readouterr().out
    assert "resultado=confere_logado" in _logs(casa)[0].read_text(encoding="utf-8")


def test_confere_deslogado_sem_cookie_de_sessao_sai_1(casa, monkeypatch, capsys):
    _perfil_com_sessao(casa)
    _falso(monkeypatch, cookies=[{"name": "csrftoken", "value": VALOR_COOKIE}])
    assert login.main(["--instancia", "venda", "--confere"]) == login.CODIGO_DESLOGADO
    assert "resultado=confere_deslogado" in capsys.readouterr().out


def test_confere_deslogado_quando_o_site_manda_de_volta_ao_login(casa, monkeypatch, capsys):
    _perfil_com_sessao(casa)
    _falso(monkeypatch, cookies=[_cookie_sessao()], url_final="https://www.instagram.com/accounts/login/?next=/")
    assert login.main(["--instancia", "venda", "--conta", "instagram", "--confere"]) == login.CODIGO_DESLOGADO


def test_confere_do_whatsapp_olha_a_lista_de_conversas(casa, monkeypatch, capsys):
    _perfil_com_sessao(casa)
    falso = _falso(monkeypatch, seletor_presente=True)
    assert login.main(["--instancia", "venda", "--canal", "whatsapp", "--confere"]) == login.CODIGO_LOGADO
    assert falso.seletores == ["#pane-side"]

    falso = _falso(monkeypatch, seletor_presente=False)
    assert login.main(["--instancia", "venda", "--canal", "whatsapp", "--confere"]) == login.CODIGO_DESLOGADO
    assert falso.pausas == login.ESPERA_LOGADO_S


def test_confere_sem_perfil_nem_abre_o_navegador(casa, monkeypatch, capsys):
    falso = _falso(monkeypatch, cookies=[_cookie_sessao()])
    assert login.main(["--instancia", "partido", "--confere"]) == login.CODIGO_DESLOGADO
    assert falso.chamadas == 0
    assert "resultado=confere_sem_perfil" in _logs(casa, "partido")[0].read_text(encoding="utf-8")


def test_login_abre_com_tela_na_pagina_de_login_e_espera_fechar(casa, monkeypatch, capsys):
    falso = _falso(monkeypatch, cookies=[_cookie_sessao()])
    assert login.main(["--instancia", "venda", "--canal", "instagram", "--com-tela"]) == login.CODIGO_LOGADO
    perfil = casa / ".config" / "venda" / "playwright"
    assert [opcoes["headless"] for _, opcoes in falso.lancamentos] == [False, True]
    assert all(pasta == str(perfil) for pasta, _ in falso.lancamentos)
    assert falso.visitas == ["https://www.instagram.com/accounts/login/", "https://www.instagram.com/"]
    assert falso.esperas_fechar == [("close", 0)]
    assert falso.fechados == 2
    assert perfil.stat().st_mode % 0o1000 == 0o700
    saida = capsys.readouterr().out
    assert "feche a janela" in saida
    assert "resultado=login_logado" in saida


def test_login_do_partido_usa_o_perfil_dcmg(casa, monkeypatch, capsys):
    falso = _falso(monkeypatch, cookies=[])
    assert login.main(["--instancia", "partido"]) == login.CODIGO_DESLOGADO
    assert falso.lancamentos[0][0] == str(casa / ".config" / "dcmg" / "playwright")
    assert "resultado=login_deslogado" in _logs(casa, "partido")[0].read_text(encoding="utf-8")


def test_navegador_fechado_inteiro_conta_como_fim_da_espera(casa, monkeypatch, capsys):
    fechado = RuntimeError("Target page, context or browser has been closed")
    falso = _falso(monkeypatch, cookies=[_cookie_sessao()], ao_esperar=fechado)
    assert login.main(["--instancia", "venda"]) == login.CODIGO_LOGADO
    assert len(falso.lancamentos) == 2


def test_ctrl_c_fecha_o_contexto_e_registra_interrompido(casa, monkeypatch, capsys):
    falso = _falso(monkeypatch, ao_esperar=KeyboardInterrupt())
    assert login.main(["--instancia", "venda"]) == login.CODIGO_DESLOGADO
    assert falso.fechados == 1
    assert "resultado=login_interrompido" in _logs(casa)[0].read_text(encoding="utf-8")


def test_erro_do_playwright_vai_para_stderr_e_o_log_leva_so_erro(casa, monkeypatch, capsys):
    _falso(monkeypatch, erro_ao_abrir=RuntimeError("Executable doesn't exist\nlinha dois"))
    assert login.main(["--instancia", "venda"]) == login.CODIGO_ERRO
    erro = capsys.readouterr().err
    assert "Executable doesn't exist" in erro
    assert "linha dois" not in erro
    assert _logs(casa)[0].read_text(encoding="utf-8").rstrip().endswith("resultado=erro")


def test_sem_playwright_instalado_a_mensagem_diz_como_instalar(casa, monkeypatch):
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    with pytest.raises(login.LoginErro, match="pip install -r requirements.txt"):
        login._sync_playwright()


def test_canal_desconhecido_e_recusado(casa):
    cfg = config.carregar("venda")
    with pytest.raises(login.LoginErro):
        login.conferir(cfg, "telegrama")
    with pytest.raises(ValueError):
        login.registrar(cfg, "telegrama", "confere_logado")


def test_o_log_so_aceita_resultado_da_lista(casa):
    cfg = config.carregar("venda")
    with pytest.raises(ValueError):
        login.registrar(cfg, "instagram", VALOR_COOKIE)
    linha = login.registrar(cfg, "instagram", "confere_logado")
    assert LINHA_LOG.match(linha)


def test_nada_parecido_com_senha_cookie_ou_token_vai_para_arquivo_ou_log(casa, monkeypatch, capsys):
    _falso(monkeypatch, cookies=[_cookie_sessao(), {"name": "ds_user_id", "value": VALOR_COOKIE}])
    assert login.main(["--instancia", "venda", "--canal", "instagram"]) == login.CODIGO_LOGADO
    assert login.main(["--instancia", "venda", "--canal", "instagram", "--confere"]) == login.CODIGO_LOGADO
    saida = capsys.readouterr()
    tela = saida.out + saida.err
    assert VALOR_COOKIE not in tela
    assert "sessionid" not in tela
    gravados = sorted(arquivo for arquivo in casa.rglob("*") if arquivo.is_file())
    preferencias = casa / ".config" / "venda" / "playwright" / "Default" / "Preferences"
    assert gravados == sorted([*_logs(casa), preferencias])
    assert VALOR_COOKIE not in preferencias.read_text(encoding="utf-8")
    linhas = _logs(casa)[0].read_text(encoding="utf-8").splitlines()
    assert len(linhas) == 2
    for linha in linhas:
        assert LINHA_LOG.match(linha), linha
        assert VALOR_COOKIE not in linha
        assert not re.search(r"senha|password|token|cookie|sessionid", linha, re.IGNORECASE)


def test_o_programa_nao_tem_por_onde_receber_nem_digitar_senha(casa):
    for proibido in (["--senha", "x"], ["--password", "x"], ["--codigo", "123456"]):
        with pytest.raises(SystemExit) as saida:
            login.argumentos(["--instancia", "venda", *proibido])
        assert saida.value.code == 2
    fonte = (RAIZ / "contato" / "conta" / "login.py").read_text(encoding="utf-8")
    for chamada in (".fill(", ".type(", ".press(", "keyboard", "getpass", "input(", "os.environ"):
        assert chamada not in fonte, chamada


def test_confere_e_com_tela_nao_andam_juntos(casa):
    with pytest.raises(SystemExit):
        login.argumentos(["--instancia", "venda", "--confere", "--com-tela"])


def test_requirements_fixa_o_playwright():
    linhas = (RAIZ / "requirements.txt").read_text(encoding="utf-8").splitlines()
    fixados = [linha for linha in linhas if linha.startswith("playwright==")]
    assert len(fixados) == 1
    assert re.fullmatch(r"playwright==\d+\.\d+\.\d+", fixados[0])


def test_python_m_contato_conta_login_responde_ao_help():
    saida = subprocess.run(
        [sys.executable, "-m", "contato.conta.login", "--help"], cwd=RAIZ, capture_output=True, text=True, timeout=60,
        check=False,
    )
    assert saida.returncode == 0
    assert "--instancia" in saida.stdout
    assert "--confere" in saida.stdout
    assert "--conta" in saida.stdout


def _preferencias(casa, pasta=".config/venda/playwright"):
    return json.loads((casa / pasta / "Default" / "Preferences").read_text(encoding="utf-8"))


def test_login_desliga_o_gerenciador_de_senhas_antes_de_abrir_o_perfil(casa, monkeypatch, capsys):
    falso = _falso(monkeypatch, cookies=[_cookie_sessao()])
    assert login.main(["--instancia", "venda", "--canal", "instagram", "--com-tela"]) == login.CODIGO_LOGADO
    assert len(falso.lancamentos) == 2
    preferencias = _preferencias(casa)
    assert preferencias["credentials_enable_service"] is False
    assert preferencias["profile"]["password_manager_enabled"] is False
    assert not list((casa / ".config" / "venda" / "playwright" / "Default").glob("*.contato"))


def test_gerenciador_de_senhas_mescla_o_preferences_que_ja_existe(casa):
    perfil = _perfil_com_sessao(casa)
    arquivo = perfil / "Default" / "Preferences"
    anterior = {
        "profile": {"name": "Pessoa 1", "password_manager_enabled": True},
        "intl": {"accept_languages": "pt-BR"},
    }
    arquivo.write_text(json.dumps(anterior), encoding="utf-8")
    assert login.desligar_gerenciador_de_senhas(perfil) == arquivo
    preferencias = _preferencias(casa)
    assert preferencias["profile"] == {"name": "Pessoa 1", "password_manager_enabled": False}
    assert preferencias["intl"] == {"accept_languages": "pt-BR"}
    assert preferencias["credentials_enable_service"] is False


@pytest.mark.parametrize("conteudo", ["{ quebrado", "[1, 2]", '{"profile": "texto"}'])
def test_preferences_ilegivel_vira_json_novo_com_o_gerenciador_desligado(casa, conteudo):
    perfil = _perfil_com_sessao(casa)
    (perfil / "Default" / "Preferences").write_text(conteudo, encoding="utf-8")
    login.desligar_gerenciador_de_senhas(perfil)
    preferencias = _preferencias(casa)
    assert preferencias["credentials_enable_service"] is False
    assert preferencias["profile"]["password_manager_enabled"] is False


def test_confere_do_whatsapp_troca_headlesschrome_por_chrome_no_user_agent(casa, monkeypatch, capsys):
    _perfil_com_sessao(casa)
    falso = _falso(monkeypatch, seletor_presente=True)
    assert login.main(["--instancia", "venda", "--canal", "whatsapp", "--confere"]) == login.CODIGO_LOGADO
    assert falso.descartaveis == [{"headless": True}]
    assert falso.descartaveis_fechados == 1
    agente = falso.lancamentos[0][1]["user_agent"]
    assert "HeadlessChrome" not in agente
    assert "Chrome/151.0.0.0" in agente


def test_user_agent_so_muda_quando_diz_headlesschrome(casa, monkeypatch, capsys):
    _perfil_com_sessao(casa)
    falso = _falso(monkeypatch, seletor_presente=True, agente=AGENTE_SEM_TELA.replace("HeadlessChrome", "Chrome"))
    assert login.main(["--instancia", "venda", "--canal", "whatsapp", "--confere"]) == login.CODIGO_LOGADO
    assert "user_agent" not in falso.lancamentos[0][1]


def test_confere_do_instagram_nao_mexe_no_user_agent(casa, monkeypatch, capsys):
    _perfil_com_sessao(casa)
    falso = _falso(monkeypatch, cookies=[_cookie_sessao()])
    assert login.main(["--instancia", "venda", "--canal", "instagram", "--confere"]) == login.CODIGO_LOGADO
    assert falso.descartaveis == []
    assert "user_agent" not in falso.lancamentos[0][1]


def test_pasta_do_log_da_outra_instancia_sai_3_antes_do_navegador(casa, monkeypatch, capsys):
    real = config.carregar("venda")
    caminhos = {**real.dados["caminhos"], "logs": "~/sistemas/partido/logs"}
    trocado = config.Config(instancia="venda", caminho=real.caminho, dados={**real.dados, "caminhos": caminhos})
    monkeypatch.setattr(config, "carregar", lambda instancia: trocado)
    falso = _falso(monkeypatch, cookies=[_cookie_sessao()])
    assert login.main(["--instancia", "venda", "--com-tela"]) == login.CODIGO_RECUSADO
    assert "RECUSADO" in capsys.readouterr().err
    assert falso.chamadas == 0
    assert not (casa / "sistemas").exists()


def test_help_lista_os_codigos_de_saida(capsys):
    with pytest.raises(SystemExit):
        login.argumentos(["--help"])
    texto = " ".join(capsys.readouterr().out.split())
    assert "3 recusado pela guarda, 4 erro do Playwright" in texto
