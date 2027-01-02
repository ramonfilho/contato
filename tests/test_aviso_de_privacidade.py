"""O aviso de privacidade abre sem login, tem ligação na entrada e no rodapé, e cada prazo dele é o que o sistema cumpre."""
import html
import re

import pytest

from contato import dados_do_teste, registro_de_acesso, tela_da_privacidade, tela_dos_acessos
from contato import tela_do_piloto as tela
from contato import tela_visual as visual

BASE = "/prefeituras/compras"
CASCATA = {"usuario": {"nome": "Ana", "papel": "central", "ve_custo": True, "cria_acessos": False}, "prefeitura": {"slug": "contagem", "nome": "Contagem"},
           "setor": {"slug": "compras", "nome": "Setor de compras"}, "sistemas": [], "secretarias": [], "token": "t"}


def _abre(rota):
    return tela.tratar({"requestContext": {"http": {"method": "GET"}}, "rawPath": BASE + rota, "headers": {}}, tela.Fonte(lambda op, a: pytest.fail(f"pediu {op} ao banco")), "s" * 40, BASE)


def _texto(corpo):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", corpo.split("<body", 1)[1])))


def test_o_aviso_abre_sem_login_e_diz_com_quem_falar():
    r = _abre("/privacidade")
    assert r["statusCode"] == 200 and "mailto:ramon@bring-data.com" in r["body"] and "6 meses" in r["body"] and "30 dias depois" in r["body"]
    assert len(_texto(r["body"]).split()) < 290      # curto: cabe em dois minutos de leitura


def test_a_entrada_e_o_rodape_levam_ao_aviso():
    casca = visual.pagina_com_casca("Teste", "<h1>Teste</h1>", base=BASE, cascata=CASCATA)
    for corpo in (_abre("/entrar")["body"], _abre("/esqueci-a-senha")["body"], _abre("/esqueci-a-senha/codigo")["body"], casca):
        assert corpo.count(f'href="{BASE}/privacidade"') == 1
    assert casca.index("rodape-da-tela") < casca.index("</main>")


def test_os_textos_do_pacote_sao_frases_sem_travessao_nem_ponto_e_virgula():
    textos = [p for _, partes in tela_da_privacidade.PARTES for p in partes] + [*registro_de_acesso.O_QUE.values(), *registro_de_acesso.PAGINAS.values(), *tela_dos_acessos.MUDOU_NA_CONTA.values()]
    assert not [t for t in textos if re.search(r"[—;–]|\bmarcas?\b", t)]
    assert all(p.endswith(".") for _, partes in tela_da_privacidade.PARTES for p in partes)


def test_o_prazo_escrito_no_aviso_e_o_que_o_sistema_cumpre():
    aviso = " ".join(p for _, partes in tela_da_privacidade.PARTES for p in partes)
    assert f"saem {dados_do_teste.DIAS_ATE_SAIR} dias depois" in aviso
    migracao = next((tela.Path(tela.__file__).parent / "migracoes_compras").glob("0060_*.sql")).read_text(encoding="utf-8")
    assert "INTERVAL '6 months'" in migracao and "terminou_em + 30" in migracao and "fica 6 meses" in aviso
