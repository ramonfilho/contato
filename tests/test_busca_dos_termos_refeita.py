"""A busca dos termos refeita sozinha quando o catálogo muda (contato.marca.refazer_se_o_catalogo_mudou).

Os testes cobrem a impressão do catálogo, a busca que só roda quando o catálogo é outro e que continua de onde parou,
a operação refazer_busca_dos_termos da função da migração, o programa scripts/aws/refaz_busca_dos_termos.py e a ordem
dos passos no workflow da publicação. Nada aqui fala com a nuvem.
"""
from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from contato import db, marca, publicacao
from contato.lambdas import migracao
from tests.test_marca import LISTA, contrato, marcas, termos

RAIZ = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("refaz_busca_dos_termos",
                                               RAIZ / "scripts" / "aws" / "refaz_busca_dos_termos.py")
programa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(programa)
WORKFLOW = (RAIZ / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")

# O catálogo depois da mudança: o chatbot deixa de valer e o e-SIC passa a ser evidência específica.
NOVA = (*termos({"termo": "chatbot", "veredito": "nao_entra"}, produto="atendimento"), *termos({"termo": "e-SIC"}))
DOIS_PRODUTOS = "Licença de chatbot e portal com e-SIC"


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("venda", novo_banco_url())
    yield conexao
    conexao.close()


@pytest.fixture
def com_a_lista(monkeypatch):
    monkeypatch.setattr(marca, "termos", lambda caminho=None: LISTA)


def guardado(con, chave: str) -> str | None:
    linha = con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s",
                        (chave,)).fetchone()
    return None if linha is None else linha[0]


def um_lote_so():
    """O relógio que deixa abrir um lote e depois diz que o tempo acabou."""
    respostas = iter([True, False])
    return lambda: next(respostas)


# ---------------------------------------------------------------------------------------------------------
# A impressão do catálogo

def test_a_impressao_muda_com_o_que_decide_a_busca_e_nao_com_o_motivo():
    base = marca.impressao_do_catalogo(termos({"termo": "chatbot", "motivo": "um"}))
    assert re.fullmatch(r"[0-9a-f]{64}", base)
    assert base == marca.impressao_do_catalogo(termos({"termo": "chatbot", "motivo": "outro", "conferido": True}))
    for outro in ({"termo": "chatbot", "veredito": "nao_entra"}, {"termo": "chatbot", "variantes": ["chatbots"]},
                  {"termo": "chatbot", "acompanhantes": ["licença"]}, {"termo": "chatbot", "excluem": ["curso"]},
                  {"termo": "chatbot", "veredito": "entra_com_condicao", "evidencia": "pacote"}):
        assert marca.impressao_do_catalogo(termos(outro)) != base, outro
    assert marca.impressao_do_catalogo(termos({"termo": "chatbot"}, produto="atendimento")) != base
    # a ordem do catálogo decide qual termo fica com o contrato, e por isso entra na impressão
    assert (marca.impressao_do_catalogo(termos({"termo": "chatbot"}, {"termo": "e-SIC"}))
            != marca.impressao_do_catalogo(termos({"termo": "e-SIC"}, {"termo": "chatbot"})))


def test_a_impressao_do_catalogo_de_verdade_sai_do_arquivo():
    assert marca.impressao_do_catalogo() == marca.impressao_do_catalogo(marca.termos())


# ---------------------------------------------------------------------------------------------------------
# A busca só roda com o catálogo novo, e continua de onde parou

def test_a_busca_so_e_refeita_quando_o_catalogo_muda_e_continua_de_onde_parou(con, com_a_lista):
    publicacao.gravar(con, [contrato(n, DOIS_PRODUTOS) for n in range(1, 6)])
    assert len(marcas(con)) == 10
    # banco sem impressão guardada: a primeira chamada passa a base inteira e guarda a impressão
    primeira = marca.refazer_se_o_catalogo_mudou(con, LISTA, lote=2)
    assert primeira == {"mudou": True, "catalogo": marca.impressao_do_catalogo(LISTA), "retomada_de": None,
                        "publicacoes": 5, "marcas": 10, "fim": True, "proxima": None}
    assert guardado(con, marca.CHAVE_DO_CATALOGO_BUSCADO) == marca.impressao_do_catalogo(LISTA)
    assert guardado(con, marca.CHAVE_DA_BUSCA_EM_CURSO) is None
    # o mesmo catálogo: nenhuma publicação é lida e nenhuma linha é regravada
    gravadas_em = con.execute("SELECT max(marcada_em) FROM contrato_potencial").fetchone()[0]
    assert marca.refazer_se_o_catalogo_mudou(con, LISTA, lote=2) == {
        "mudou": False, "catalogo": marca.impressao_do_catalogo(LISTA), "retomada_de": None, "publicacoes": 0,
        "marcas": 0, "fim": True, "proxima": None}
    assert con.execute("SELECT max(marcada_em) FROM contrato_potencial").fetchone()[0] == gravadas_em
    # o catálogo muda e o tempo só dá para um lote: o ponto de parada fica guardado, e o catálogo buscado ainda é o antigo
    parou = marca.refazer_se_o_catalogo_mudou(con, NOVA, lote=2, tem_tempo=um_lote_so())
    assert (parou["mudou"], parou["publicacoes"], parou["fim"]) == (True, 2, False)
    assert json.loads(guardado(con, marca.CHAVE_DA_BUSCA_EM_CURSO)) == {
        "catalogo": marca.impressao_do_catalogo(NOVA), "proxima": parou["proxima"]}
    assert guardado(con, marca.CHAVE_DO_CATALOGO_BUSCADO) == marca.impressao_do_catalogo(LISTA)
    assert len(marcas(con)) == 2 * 1 + 3 * 2
    # a chamada seguinte continua do ponto guardado, termina e troca a impressão guardada
    continua = marca.refazer_se_o_catalogo_mudou(con, NOVA, lote=2)
    assert (continua["retomada_de"], continua["publicacoes"], continua["fim"]) == (parou["proxima"], 3, True)
    assert guardado(con, marca.CHAVE_DA_BUSCA_EM_CURSO) is None
    assert guardado(con, marca.CHAVE_DO_CATALOGO_BUSCADO) == marca.impressao_do_catalogo(NOVA)
    assert {linha[1:] for linha in marcas(con)} == {("ouvidoria", "e-SIC", "especifico")} and len(marcas(con)) == 5
    assert marca.refazer_se_o_catalogo_mudou(con, NOVA)["mudou"] is False


def test_a_busca_parada_de_um_catalogo_nao_vale_para_outro_catalogo(con, com_a_lista):
    publicacao.gravar(con, [contrato(n, DOIS_PRODUTOS) for n in range(1, 4)])
    parou = marca.refazer_se_o_catalogo_mudou(con, LISTA, lote=1, tem_tempo=um_lote_so())
    assert (parou["publicacoes"], parou["fim"]) == (1, False)
    outra = marca.refazer_se_o_catalogo_mudou(con, NOVA, lote=1)
    assert (outra["retomada_de"], outra["publicacoes"], outra["fim"]) == (None, 3, True)
    assert len(marcas(con)) == 3


# ---------------------------------------------------------------------------------------------------------
# A operação da função da migração

def test_a_funcao_da_migracao_refaz_a_busca_sem_argumento_e_nao_repete(novo_banco_url, monkeypatch, com_a_lista):
    url = novo_banco_url()
    dono = db.conectar("venda", url)
    publicacao.gravar_com_marca(dono, [contrato(n, "Licença de chatbot") for n in range(1, 4)], marcar=False)
    dono.close()
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "carga-mapa-migracao")
    monkeypatch.setenv("CONTATO_INSTANCIA", "venda")
    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", url)
    assert "refazer_busca_dos_termos" in migracao.OPERACOES
    # a função sem tempo sobrando não abre lote, responde com ok e deixa o ponto guardado
    sem_tempo = migracao.handler({"op": "refazer_busca_dos_termos"},
                                 SimpleNamespace(get_remaining_time_in_millis=lambda: 1000))
    assert sem_tempo["ok"] is True, sem_tempo
    assert (sem_tempo["resultado"]["publicacoes"], sem_tempo["resultado"]["fim"]) == (0, False)
    primeira = migracao.handler({"op": "refazer_busca_dos_termos"})
    assert primeira["ok"] is True, primeira
    assert {c: primeira["resultado"][c] for c in ("mudou", "publicacoes", "marcas", "fim")} == {
        "mudou": True, "publicacoes": 3, "marcas": 3, "fim": True}
    segunda = migracao.handler({"op": "refazer_busca_dos_termos"})
    assert (segunda["resultado"]["mudou"], segunda["resultado"]["publicacoes"]) == (False, 0)
    recusada = migracao.handler({"op": "refazer_busca_dos_termos", "depois_de": ["pncp", "x"]})
    assert recusada["ok"] is False


# ---------------------------------------------------------------------------------------------------------
# O programa que a publicação roda

def fila(*respostas):
    """As respostas da função, na ordem. A chamada a mais levanta StopIteration e reprova o teste."""
    restantes = iter(respostas)
    return lambda: next(restantes)


def parte(publicacoes: int, fim: bool, marcas_gravadas: int = 0) -> dict:
    return {"ok": True, "resultado": {"mudou": True, "publicacoes": publicacoes, "marcas": marcas_gravadas, "fim": fim}}


def test_o_programa_repete_uma_chamada_por_vez_ate_o_fim():
    ditas: list[str] = []
    assert programa.roda(fila(parte(4000, False, 7), parte(1500, True, 2)), 9, True, ditas.append) == programa.TERMINOU
    assert "5500 publicações lidas e 9 achados" in ditas[-1] and "2 chamadas" in ditas[-1]


def test_o_programa_para_na_primeira_chamada_quando_o_catalogo_nao_mudou():
    ditas: list[str] = []
    nada = {"ok": True, "resultado": {"mudou": False, "publicacoes": 0, "marcas": 0, "fim": True}}
    assert programa.roda(fila(nada), 9, True, ditas.append) == programa.TERMINOU
    assert "nada foi refeito" in ditas[-1]


def test_o_programa_falha_quando_a_funcao_nao_responde_com_ok_ou_nao_anda():
    ditas: list[str] = []
    assert programa.roda(fila({"ok": False, "erro": "sem banco"}), 9, False, ditas.append) == programa.FALHOU
    assert ditas[-1].startswith("::error::") and "sem banco" in ditas[-1]
    assert programa.roda(fila({"errorMessage": "Task timed out"}), 9, False, ditas.append) == programa.FALHOU
    assert programa.roda(fila(parte(0, False)), 9, False, ditas.append) == programa.FALHOU


def test_o_teto_de_chamadas_so_reprova_na_rodada_que_exige_o_fim():
    ditas: list[str] = []
    assert programa.roda(fila(parte(2000, False), parte(2000, False)), 2, False, ditas.append) == programa.TERMINOU
    assert ditas[-1].startswith("::notice::")
    assert programa.roda(fila(parte(2000, False), parte(2000, False)), 2, True, ditas.append) == programa.FALHOU
    assert ditas[-1].startswith("::error::") and "continua dali" in ditas[-1]


def test_a_chamada_usa_a_credencial_do_ambiente_e_nunca_repete_sozinha(monkeypatch):
    vistos: dict = {}

    def aws(comando, **opcoes):
        vistos["comando"], vistos["ambiente"] = comando, opcoes["env"]
        Path(comando[-1]).write_text(json.dumps(parte(10, True)), encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(programa.subprocess, "run", aws)
    assert programa.invoca("carga-mapa-migracao") == parte(10, True)
    comando = vistos["comando"]
    assert comando[:5] == ["aws", "lambda", "invoke", "--function-name", "carga-mapa-migracao"]
    assert json.loads(comando[comando.index("--payload") + 1]) == {"op": "refazer_busca_dos_termos"}
    assert comando[comando.index("--cli-read-timeout") + 1] == "330" and "--profile" not in comando
    assert vistos["ambiente"]["AWS_MAX_ATTEMPTS"] == "1"
    monkeypatch.setattr(programa.subprocess, "run", lambda comando, **opcoes: SimpleNamespace(
        returncode=255, stdout="", stderr="AccessDenied"))
    assert programa.invoca("carga-mapa-migracao") == {"ok": False, "erro": "AccessDenied"}


# ---------------------------------------------------------------------------------------------------------
# A ordem no workflow da publicação

def test_a_publicacao_refaz_a_busca_depois_da_carga_das_respostas_em_trabalho_proprio():
    carga = WORKFLOW.index("""--payload '{"op": "carregar_classificacao"}'""")
    trabalho = WORKFLOW.index("\n  busca_dos_termos:\n")
    assert carga < trabalho
    trecho = WORKFLOW[trabalho:WORKFLOW.index("\n  pacote:\n")]
    # o trabalho só começa quando a publicação terminou, e por isso a carga das respostas já rodou
    assert "    needs: publica\n" in trecho and "    if: github.ref == 'refs/heads/main'\n" in trecho
    # cinco rodadas de 9 chamadas, cada uma com credencial nova, porque a credencial dura uma hora. As 45 chamadas
    # cobrem a base inteira com folga: em 12/12/2026 a busca feita à mão pediu cerca de 31 chamadas.
    assert trecho.count("uses: aws-actions/configure-aws-credentials@") == 5
    chamadas = [linha.strip() for linha in trecho.splitlines() if "scripts/aws/refaz_busca_dos_termos.py" in linha]
    rodada = 'run: python3 scripts/aws/refaz_busca_dos_termos.py --funcao "${PREFIXO}-migracao" --chamadas 9'
    assert chamadas == [rodada, rodada, rodada, rodada, rodada + " --exige-fim"]
    # cada rodada cabe na hora da credencial (9 chamadas de até 300 segundos), e o trabalho inteiro cabe no limite dele
    assert 9 * 300 < 3600 and "    timeout-minutes: 250\n" in trecho and 5 * 9 * 330 < 250 * 60
    # a publicação chama a função com a credencial do papel do GitHub, e nunca com perfil do Mac
    assert "--profile" not in trecho
    # a operação com argumentos, que apaga e regrava sem conferir o catálogo, fica fora da publicação
    assert '"op": "recalcular_marcas"' not in WORKFLOW
