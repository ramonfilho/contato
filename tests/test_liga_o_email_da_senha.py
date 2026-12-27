"""O comando do Ramon que liga o e-mail da senha esquecida (scripts/aws/liga_o_email_da_senha.py), numa AWS e numa Cloudflare de mentira: fazer, repetir, desfazer e parar."""
import importlib.util
import io
import json
import urllib.error
from pathlib import Path

import pytest

from contato import envio_de_email

RAIZ = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("liga_o_email_da_senha", RAIZ / "scripts/aws/liga_o_email_da_senha.py")
liga = importlib.util.module_from_spec(spec)
spec.loader.exec_module(liga)
MUDAM = {"create-email-identity", "put-email-identity-mail-from-attributes", "delete-email-identity", "create-policy-version", "delete-policy-version", "POST", "DELETE", "PUT", "PATCH"}
DO_SITE = {"id": "site", "type": "CNAME", "name": "bring-data.com", "content": "bring-data.pages.dev"}


@pytest.fixture
def nuvem():
    n = liga.DeMentira()
    n.registros.append(dict(DO_SITE))
    return n


def _liga(n):
    dito = []
    liga.ligar(n.aws, n.cloudflare, dito.append, lambda _s: None)
    return "\n".join(dito)


def _mudancas(n):
    return [p[1] for p in n.pedidos if p[1] in MUDAM]


def test_liga_repete_sem_mudar_nada_e_desfaz_so_o_que_fez(nuvem):
    antes = nuvem.versoes[-1][1]
    assert "Pus 6 registros" in _liga(nuvem) and len(nuvem.registros) == 7 and liga.DOMINIO in nuvem.remetentes
    assert nuvem.versoes[-1][1] == liga.teto_do_codigo() and [s["Sid"] for s in nuvem.versoes[-1][1]["Statement"] if s not in antes["Statement"]] == [liga.SID]
    nuvem.pedidos.clear()
    assert "já estava criado" in (dito := _liga(nuvem)) and "Pus 0 registros" in dito and "Já estava dada" in dito and _mudancas(nuvem) == []
    for _ in range(2):
        liga.voltar(nuvem.aws, nuvem.cloudflare, lambda _t: None)
        assert nuvem.registros == [DO_SITE] and nuvem.remetentes == {} and nuvem.versoes[-1][1] == antes
    assert "Pus 6 registros" in _liga(nuvem)


def test_registro_de_outro_dono_e_teto_diferente_param_sem_trocar(nuvem):
    nuvem.registros.append({"id": "alheio", "type": "MX", "name": liga.VOLTA_DO_ERRO, "content": "outra.caixa.com"})
    with pytest.raises(liga.Parei, match="outro valor"):
        _liga(nuvem)
    assert len(nuvem.registros) == 2 and len(nuvem.versoes) == 1
    outro = liga.DeMentira()
    outro.versoes = [("v7", {"Version": "2012-10-17", "Statement": []})]
    for faz in (_liga, lambda n: liga.voltar(n.aws, n.cloudflare)):
        with pytest.raises(liga.Parei, match="não é o do código"):
            faz(outro)
    assert _mudancas(outro) == []


def test_com_cinco_versoes_do_teto_sai_a_mais_velha_que_nao_vale(nuvem):
    nuvem.versoes = [(f"v{n}", nuvem.versoes[0][1]) for n in (8, 9, 10, 11, 12)]
    _liga(nuvem)
    assert [v for v, _ in nuvem.versoes] == ["v9", "v10", "v11", "v12", "v13"]


def test_o_ensaio_nao_abre_chave_nem_chama_ninguem(monkeypatch, capsys):
    def nunca(*_a, **_k):
        raise AssertionError("o ensaio chamou alguma coisa de verdade")
    monkeypatch.setattr(liga.subprocess, "run", nunca)
    monkeypatch.setattr(liga.urllib.request, "urlopen", nunca)
    monkeypatch.setattr(liga.Path, "exists", nunca)
    assert liga.principal([]) == 0 and "Nada foi mudado" in capsys.readouterr().out and liga.principal(["--outra"]) == 2


def test_a_recusa_da_cloudflare_nao_mostra_o_token(monkeypatch, tmp_path):
    (tmp_path / "c.md").write_text("conta: x\ntoken: chave-de-mentira-123\n", encoding="utf-8")
    monkeypatch.setattr(liga, "ARQUIVO_DO_TOKEN", tmp_path / "c.md")
    vistos = []

    def recusa(pedido, timeout):
        vistos.append(pedido.get_header("Authorization"))
        raise urllib.error.HTTPError(pedido.full_url, 403, "Forbidden", {}, io.BytesIO(b'{"errors":[{"message":"Authentication error"}]}'))
    monkeypatch.setattr(liga.urllib.request, "urlopen", recusa)
    with pytest.raises(liga.Parei) as erro:
        liga.cloudflare("GET")
    assert vistos == ["Bearer chave-de-mentira-123"] and "403" in str(erro.value) and "chave-de-mentira" not in str(erro.value) and erro.value.__cause__ is None


def test_o_remetente_e_o_mesmo_no_comando_no_teto_e_na_funcao_da_tela():
    tela = (RAIZ / "carga_mapa/terraform/compras_tela.tf").read_text(encoding="utf-8")
    assert f'dominio_do_remetente = "{liga.DOMINIO}"' in tela and f'"{liga.REMETENTE.split("@")[0]}@${{local.dominio_do_remetente}}"' in tela
    assert f"{envio_de_email.VARIAVEL_DO_REMETENTE} = local.remetente_da_tela" in tela and '"ses:FromAddress"' in tela
    nosso = [s for s in liga.teto_do_codigo()["Statement"] if "ses:" in json.dumps(s)]
    assert [(s["Sid"], s["Action"]) for s in nosso] == [(liga.SID, "ses:SendEmail")] and nosso[0]["Resource"].endswith(f":identity/{liga.DOMINIO}")
