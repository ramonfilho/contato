"""As proteções que valem para toda resposta da tela (27/12/2026)."""
from contato import tela_do_piloto as tela


def _pedir(caminho, metodo="GET"):
    return tela.tratar({"rawPath": caminho, "requestContext": {"http": {"method": metodo}}}, tela.Fonte(lambda op, argumentos: {}), "s" * 40)


def test_toda_resposta_manda_o_navegador_usar_so_o_endereco_cifrado():
    for caminho in ("/prefeituras/compras/entrar", "/prefeituras/compras/", "/prefeituras/compras/static/tela.css", "/prefeituras/compras/nao-existe"):
        cabecalho = _pedir(caminho)["headers"]["strict-transport-security"]
        assert cabecalho == "max-age=31536000", caminho      # sem includeSubDomains: a regra não alcança os outros endereços da empresa
