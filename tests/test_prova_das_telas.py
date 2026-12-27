"""A prova das telas (scripts/prova_das_telas) sem navegador: a lista de telas se lê, e o pedido que vem na mensagem do commit escolhe as certas.

Entrada: o telas.txt e mensagens de commit. O que acontece: o teste lê a lista e escolhe telas pelo nome. Saída: linha torta no telas.txt ou nome que não existe param aqui, e não no GitHub."""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("prova_das_telas", RAIZ / "scripts/prova_das_telas/__main__.py")
prova = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prova)
NUMEROS = {"processo": 1, "outro_processo": 2, "da_saude": 3}


def test_cada_linha_do_telas_txt_se_le_e_so_usa_passo_que_existe():
    todas = prova.telas(NUMEROS)
    assert len(todas) >= 33 and len({t["nome"] for t in todas}) == len(todas)
    for t in todas:
        assert not re.search(r"[,;\]]", t["nome"]), t["nome"]                                     # a vírgula separa os nomes na mensagem do commit
        assert t["perfil"] in ("central", "saude", "educacao", "ninguem") and t["endereco"].startswith("/") and "{" not in t["endereco"], t
        for passo in t["passos"]:
            verbo, _, resto = passo.removeprefix("no celular ").partition(" ")
            assert verbo in ("clica", "escreve", "tecla", "espera", "pausa") and resto and (verbo != "escreve" or " = " in resto), (t["nome"], passo)
    casa = (RAIZ / "scripts/prova_das_telas/casa.py").read_text(encoding="utf-8")
    assert all(f'"{chave}"' in casa for chave in NUMEROS)                                       # os números entre chaves são os que o banco inventado devolve


@pytest.mark.parametrize("mensagem, quantas, primeira", [
    ("Conserta a busca [telas]", None, "entrar"),
    ("[telas: usuarios]", 3, "usuários"),
    ("Troca o botão\n\n[telas: Novo Pedido com, BUSCA vazia]", 3, "novo pedido com itens"),
])
def test_a_mensagem_do_commit_escolhe_as_telas_pelo_comeco_do_nome(mensagem, quantas, primeira):
    todas = prova.telas(NUMEROS)
    escolhidas = prova.escolhidas(todas, None, mensagem)
    assert len(escolhidas) == (quantas or len(todas)) and escolhidas[0]["nome"] == primeira


def test_nome_que_nao_existe_para_com_a_lista_dos_que_existem():
    with pytest.raises(SystemExit, match="não há tela com o nome pagina inventada. As que há: entrar, "):
        prova.escolhidas(prova.telas(NUMEROS), None, "[telas: página inventada]")


def test_o_github_so_roda_a_prova_quando_a_mensagem_pede_e_nas_tres_larguras_dos_dois_motores():
    fluxo = (RAIZ / ".github/workflows/telas.yml").read_text(encoding="utf-8")
    assert "contains(github.event.head_commit.message, '[telas')" in fluxo and "motor: [webkit, chromium]" in fluxo and "largura: [390, 1280, 1800]" in fluxo
    comandos = re.findall(r"^\s+(?:- )?run: (.+)$", fluxo, re.M)
    assert not any("github.event" in c for c in comandos)                                        # a mensagem é texto livre, e só entra pela variável
