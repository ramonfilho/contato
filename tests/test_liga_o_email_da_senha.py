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


def _que_cai(n, qual, depois):
    """A mesma nuvem, que cai no pedido de número `qual`: antes de ele valer, ou depois de ele valer e antes de a resposta chegar."""
    conta = []

    def cai(chama):
        def com_queda(*p, **k):
            conta.append(p)
            if len(conta) == qual and not depois:
                raise liga.Parei("caiu")
            try:
                return chama(*p, **k)
            finally:
                if len(conta) == qual:       # também quando a resposta que se perdeu era "não existe"
                    raise liga.Parei("caiu")
        return com_queda
    return cai(n.aws), cai(n.cloudflare)


def _mudo(_t):
    return None


def _quantos(faz, n):
    antes = len(n.pedidos)
    faz(n.aws, n.cloudflare)
    return len(n.pedidos) - antes


def _ligar(a, c):
    liga.ligar(a, c, _mudo, lambda _s: None)


def _voltar(a, c):
    liga.voltar(a, c, _mudo)


def _nova():
    n = liga.DeMentira()
    n.registros.append(dict(DO_SITE))
    return n


def _confere_ligado(n):
    assert len(n.registros) == 7 and list(n.remetentes) == [liga.DOMINIO] and n.versoes[-1][1] == liga.teto_do_codigo()
    assert n.remetentes[liga.DOMINIO]["MailFromAttributes"] == {"MailFromDomain": liga.VOLTA_DO_ERRO}


def _confere_desligado(n, teto):
    assert n.registros == [DO_SITE] and n.remetentes == {} and n.versoes[-1][1] == teto


@pytest.mark.parametrize("depois", [False, True], ids=["antes_de_valer", "sem_a_resposta"])
def test_a_parada_em_cada_ponto_continua_dali_e_o_volta_desfaz(depois):
    """O teto é a última mudança: a parada em qualquer pedido antes dele deixa as outras publicações livres."""
    passos = _quantos(_ligar, _nova())
    trocas = 0
    for qual in range(1, passos + 1):
        for segue in (_ligar, _voltar):
            n = _nova()
            teto = n.versoes[-1][1]
            with pytest.raises(liga.Parei, match="caiu"):
                _ligar(*_que_cai(n, qual, depois))
            if n.versoes[-1][1] != teto:
                trocas += 1
                assert qual == passos and ("sesv2", "send-email") in n.pedidos
            segue(n.aws, n.cloudflare)
            _confere_ligado(n) if segue is _ligar else _confere_desligado(n, teto)
    assert passos > 10 and trocas == (2 if depois else 0)


@pytest.mark.parametrize("depois", [False, True], ids=["antes_de_valer", "sem_a_resposta"])
def test_o_volta_que_para_no_meio_termina_na_segunda_vez(depois):
    n = _nova()
    _ligar(n.aws, n.cloudflare)
    for qual in range(1, _quantos(_voltar, n) + 1):
        n = _nova()
        teto = n.versoes[-1][1]
        _ligar(n.aws, n.cloudflare)
        with pytest.raises(liga.Parei, match="caiu"):
            _voltar(*_que_cai(n, qual, depois))
        _voltar(n.aws, n.cloudflare)
        _confere_desligado(n, teto)


def test_sem_a_confirmacao_no_prazo_o_teto_nao_e_tocado_e_rodar_de_novo_continua(nuvem, monkeypatch):
    teto, esperas = nuvem.versoes[-1][1], []
    confirma = nuvem.aws

    def nao_confirma(*p):
        r = confirma(*p)
        return {**r, "VerifiedForSendingStatus": False} if p[1] == "get-email-identity" else r
    for _ in range(2):
        with pytest.raises(liga.Parei, match="O teto não mudou"):
            liga.ligar(nao_confirma, nuvem.cloudflare, _mudo, esperas.append)
        assert len(nuvem.registros) == 7 and nuvem.versoes == [("v1", teto)] and ("sesv2", "send-email") not in nuvem.pedidos
    assert sum(esperas) == 2 * liga.ESPERA_SEGUNDOS
    assert "Pus 0 registros" in _liga(nuvem)
    _confere_ligado(nuvem)


def test_o_teto_que_mudou_durante_a_espera_nao_e_trocado(nuvem):
    outro = {"Version": "2012-10-17", "Statement": []}
    with pytest.raises(liga.Parei, match="não é o do código"):
        liga.ligar(nuvem.aws, nuvem.cloudflare, _mudo, lambda _s: nuvem.versoes.append(("v2", outro)))
    assert nuvem.versoes[-1] == ("v2", outro) and len(nuvem.versoes) == 2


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
