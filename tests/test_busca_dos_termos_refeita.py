"""A busca dos termos refeita sozinha quando o catálogo muda (contato.marca.refazer_se_o_catalogo_mudou).

Os testes cobrem a impressão e o retrato do catálogo, a descoberta dos termos que mudaram, a normalização do objeto
feita no banco, o caminho curto (só as publicações que trazem um termo que mudou) comparado com a base inteira numa
amostra, a busca que continua de onde parou, a operação refazer_busca_dos_termos da função da migração, o programa
scripts/aws/refaz_busca_dos_termos.py e a ordem dos passos no workflow da publicação. Nada aqui fala com a nuvem.
"""
from __future__ import annotations

import dataclasses
import importlib.util
import json
import random
import re
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest

from contato import db, marca, publicacao
from contato.lambdas import migracao
from tests.test_marca import LISTA, contrato, marcas, termos

# O caminho curto guarda como começo da busca a transação aberta mais antiga do servidor Postgres inteiro
# (marca._INSTANTE), de qualquer banco e de qualquer processo, e o fecho refaz toda publicação escrita depois desse
# começo que traz uma forma. Quando outra conexão do servidor tem uma transação de escrita aberta desde antes de o
# teste gravar as publicações dele, o começo fica mais velho que elas, o fecho refaz as que a varredura já refez, e
# publicacoes sai somado (10 em vez de 5). O que fica gravado é igual, porque refazer duas vezes dá o mesmo achado.
# Em 15/12/2026 a contagem dobrou com a suíte em paralelo (2 falhas em 4 rodadas), e estes testes foram para a rodada em
# série da CI. A marca em_serie só tira da conta os outros trabalhadores do pytest da CI. No Mac o servidor de teste
# (porta 5499) é de todas as salas ao mesmo tempo, e em 21/12/2026 a contagem dobrou de novo, em três conferências.
# Por isso nenhum teste daqui confere publicacoes numa chamada que chega ao fecho. Eles conferem as publicações da
# varredura (refeitas_na_varredura), que só dependem da tabela do teste, e o teste
# test_a_transacao_aberta_em_outra_conexao_faz_o_fecho_refazer_o_que_a_varredura_ja_refez abre essa transação de
# propósito e confere a soma.
pytestmark = pytest.mark.em_serie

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


def relogio(vezes: int):
    """O relógio que deixa abrir tantas fatias e depois diz que o tempo acabou."""
    respostas = iter([True] * vezes + [False] * 50)
    return lambda: next(respostas)


def paginas_da_tabela(con) -> int:
    return int(con.execute(marca._PAGINAS_DA_TABELA).fetchone()[0])


def refeitas_na_varredura(resultado: dict) -> int:
    """As publicações que a varredura do caminho curto refez, sem as que o fecho refez de novo (tardias).

    A varredura só depende da tabela do teste. O fecho depende do servidor inteiro: com uma transação de escrita aberta
    em outra conexão desde antes da gravação das publicações, ele refaz as que a varredura já tinha refeito."""
    return resultado["publicacoes"] - resultado["tardias"]


# ---------------------------------------------------------------------------------------------------------
# A impressão do catálogo e os termos que mudaram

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


def test_a_impressao_do_catalogo_de_verdade_sai_do_arquivo_e_o_retrato_passa_pelo_json():
    assert marca.impressao_do_catalogo() == marca.impressao_do_catalogo(marca.termos())
    retrato = marca.retrato_do_catalogo()
    assert json.loads(json.dumps(retrato, ensure_ascii=False)) == retrato


def mudaram(antes, agora) -> tuple[str, ...]:
    return marca.formas_que_mudaram(marca.retrato_do_catalogo(antes), marca.retrato_do_catalogo(agora))


def test_as_formas_que_mudaram_sao_so_as_dos_termos_que_entraram_sairam_ou_mudaram():
    chatbot, esic = {"termo": "chatbot", "variantes": ["chatbots"]}, {"termo": "e-SIC"}
    base = (*termos(chatbot, produto="atendimento"), *termos(esic, {"termo": "software de ouvidoria"}))
    assert mudaram(base, base) == ()
    # o termo novo e o termo que saiu entram com as formas deles, e os outros termos ficam de fora
    com_novo = (*base, *termos({"termo": "taquigrafia"}, produto="ata"))
    assert mudaram(base, com_novo) == (" taquigrafia ",) == mudaram(com_novo, base)
    # a mudança de veredito, de palavra acompanhante, de palavra que exclui e de evidência traz as formas do termo
    for mudanca in ({"veredito": "nao_entra"}, {"acompanhantes": ["licença"]}, {"excluem": ["curso"]},
                    {"veredito": "entra_com_condicao", "evidencia": "pacote"}):
        mudado = (*termos({**chatbot, **mudanca}, produto="atendimento"), *base[1:])
        assert mudaram(base, mudado) == (" chatbot ", " chatbots "), mudanca
    # a grafia nova entra junto com as antigas
    assert mudaram(base, (*termos({"termo": "chatbot", "variantes": ["robô"]}, produto="atendimento"), *base[1:])) == (
        " chatbot ", " chatbots ", " robo ")
    # o termo que é nao_entra dos dois lados não acha nada em nenhum deles, e não pede busca
    parado = termos({"termo": "merenda", "veredito": "nao_entra"})
    assert mudaram(parado, termos({"termo": "merenda", "variantes": ["merendas"], "veredito": "nao_entra"})) == ()
    # o motivo e o conferido não mudam o que a busca acha
    assert mudaram(base, (*termos({**chatbot, "motivo": "outro", "conferido": True}, produto="atendimento"), *base[1:])) == ()
    # a ordem trocada dentro de um produto traz todos os termos dele, e só os dele
    trocada = (base[0], base[2], base[1])
    assert mudaram(base, trocada) == (" e sic ", " software de ouvidoria ")
    # o produto com o mesmo termo escrito duas vezes traz todos os termos dele
    dobrado = (*base, *termos({"termo": "e-SIC", "acompanhantes": ["portal"]}))
    assert mudaram(dobrado, dobrado[:3] + termos({"termo": "e-SIC", "excluem": ["curso"]})) == (
        " e sic ", " software de ouvidoria ")


# ---------------------------------------------------------------------------------------------------------
# A normalização feita no banco é a mesma do Python

TEXTOS_DIFICEIS = [
    "", "   ", "Licença de CHATBOT", "Gestão–PREVIDENCIÁRIA nº 12/2026: e-SIC", "licitação decomposta",
    "ATENÇÃO: AÇÃO, CORAÇÃO, PÚBLICO e Ônibus", "linha\nquebrada\te tabulada", "proto­colo com hífen escondido",
    "1ª via, 2º andar, m² e 10%", "e-mail/whatsapp;inteligência_artificial", "Ångström, Øresund, straße e Kelvin K",
    "aspas “curvas” e ‘simples’ … reticências", "emoji 😀 no meio do texto", "İstanbul e ǅ", "ÀÉÎÕÜ àéîõü Ññ Çç",
]


def test_a_normalizacao_do_banco_e_igual_a_do_python(con):
    sorteio = random.Random(13)
    alfabeto = ("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" + " " * 12 + ".,;:/-_()\n\t%&'\""
                + "áàâãäéêíóôõúüçÁÀÂÃÉÊÍÓÔÕÚÜÇñÑ" + "̧́̃̂" + "–\u2014ºª°§²½«»€")
    textos = TEXTOS_DIFICEIS + ["".join(sorteio.choice(alfabeto) for _ in range(sorteio.randint(1, 80)))
                                for _ in range(400)]
    consulta = "SELECT " + marca.NORMAL_NO_BANCO.format(coluna="%s::text") + " AS n"
    diferentes = [(texto, do_banco, marca.normalizar(texto)) for texto in textos
                  for do_banco in [con.execute(consulta, (texto,)).fetchone()[0]] if do_banco != marca.normalizar(texto)]
    assert diferentes == []


# ---------------------------------------------------------------------------------------------------------
# O caminho curto dá o mesmo resultado da base inteira

# As mudanças desta PR, escritas sobre o catálogo de verdade: 8 termos largos novos, 10 termos que deixaram de ser
# nao_entra e termos que perderam a palavra acompanhante. As chaves vão normalizadas (sem acento e sem maiúscula).
OITO_NOVOS = {("assistente_servidor", "agentes de ia"), ("ata_legislativa", "transcricao"),
              ("ata_legislativa", "transcricao automatica"), ("atendimento", "multicanal"), ("atendimento", "whatsapp"),
              ("atendimento", "whatsapp business"), ("lembrete_consulta", "whatsapp"), ("ouvidoria", "ouvidoria digital")}
DEZ_QUE_VOLTARAM = {("assistente_servidor", "inteligencia artificial"), ("treino_ia", "inteligencia artificial"),
                    ("protocolo", "protocolo digital"), ("rpps", "gestao previdenciaria"),
                    ("participacao", "participacao popular"), ("ouvidoria", "pesquisa de satisfacao"),
                    ("contribuinte", "atendimento ao contribuinte"), ("ata_legislativa", "taquigrafia"),
                    ("automacao", "automacao de tarefas"), ("redes", "monitoramento de midias sociais")}
PERDERAM_A_ACOMPANHANTE = {("email", "correio eletronico"), ("site", "sitio eletronico"),
                           ("automacao", "automacao de processos"), ("participacao", "participacao cidada")}
PALAVRAS = ("aquisição", "de", "licença", "serviço", "curso", "para", "a", "prefeitura", "municipal", "sistema",
            "software", "manutenção", "contratação", "merenda", "escolar", "plataforma", "com", "e", "solução")


def chave_do_termo(termo: marca.Termo) -> tuple[str, str]:
    return termo.produto, marca.normalizar(termo.termo).strip()


def catalogo_de_antes(real: tuple[marca.Termo, ...]) -> tuple[marca.Termo, ...]:
    """O catálogo de verdade como ele era antes desta PR, nos termos que ela mudou."""
    saida = []
    for termo in real:
        chave = chave_do_termo(termo)
        if chave in OITO_NOVOS:
            continue
        if chave in DEZ_QUE_VOLTARAM:
            termo = dataclasses.replace(termo, veredito="nao_entra")
        elif chave in PERDERAM_A_ACOMPANHANTE:
            termo = dataclasses.replace(termo, veredito="entra_com_condicao", acompanhantes=(" licenca",))
        saida.append(termo)
    return tuple(saida)


def catalogo_sorteado(real: tuple[marca.Termo, ...], semente: int) -> tuple[marca.Termo, ...]:
    """O catálogo de verdade com oito mudanças sorteadas: termo que sai, veredito trocado, palavra que exclui, palavra
    acompanhante, evidência trocada e dois termos do mesmo produto com a ordem trocada."""
    sorteio, lista = random.Random(semente), list(real)
    for _ in range(8):
        posicao = sorteio.randrange(len(lista))
        termo, mudanca = lista[posicao], sorteio.randrange(6)
        if mudanca == 0:
            del lista[posicao]
        elif mudanca == 1:
            lista[posicao] = dataclasses.replace(termo, veredito="entra" if termo.veredito == "nao_entra" else "nao_entra")
        elif mudanca == 2:
            lista[posicao] = dataclasses.replace(termo, excluem=(" curso",))
        elif mudanca == 3:
            lista[posicao] = dataclasses.replace(termo, acompanhantes=(" licenca",))
        elif mudanca == 4:
            lista[posicao] = dataclasses.replace(
                termo, evidencia="pacote" if termo.evidencia == marca.ESPECIFICO else marca.ESPECIFICO)
        else:
            irmaos = [i for i, outro in enumerate(lista) if outro.produto == termo.produto and i != posicao]
            if irmaos:
                outra = sorteio.choice(irmaos)
                lista[posicao], lista[outra] = lista[outra], lista[posicao]
    return tuple(lista)


def objetos_sorteados(real: tuple[marca.Termo, ...], quantos: int, semente: int) -> list[str]:
    """Objetos de contrato montados com palavras comuns e com termos do catálogo, escritos de vários jeitos: como estão
    no catálogo, em maiúsculas, com o acento decomposto, sem acento e com outro separador entre as palavras."""
    sorteio = random.Random(semente)
    frases = sorted({termo.termo.lstrip("~") for termo in real} | {forma.strip() for termo in real for forma in termo.formas})
    saida = []
    for _ in range(quantos):
        partes = [sorteio.choice(PALAVRAS) for _ in range(sorteio.randint(2, 6))]
        for _ in range(sorteio.choice((0, 0, 1, 1, 2))):
            frase, jeito = sorteio.choice(frases), sorteio.randrange(4)
            if jeito == 1:
                frase = frase.upper()
            elif jeito == 2:
                frase = unicodedata.normalize("NFD", frase)
            elif jeito == 3:
                frase = frase.replace(" ", sorteio.choice((" – ", "/", "\n", "  ")))
            partes.insert(sorteio.randrange(len(partes) + 1), frase)
        saida.append(sorteio.choice((" ", ", ", " - ")).join(partes))
    return saida


def base_com_o_catalogo(con, monkeypatch, catalogo: tuple[marca.Termo, ...], objetos: list[str]) -> list[tuple]:
    """Grava os contratos com o catálogo recebido e passa a base inteira uma vez, o que guarda o retrato dele."""
    monkeypatch.setattr(marca, "termos", lambda caminho=None: catalogo)
    contratos = [contrato(n, objeto) for n, objeto in enumerate(objetos, start=1)]
    for inicio in range(0, len(contratos), 200):
        publicacao.gravar(con, contratos[inicio:inicio + 200])
    primeira = marca.refazer_se_o_catalogo_mudou(con, catalogo)
    assert (primeira["caminho"], primeira["fim"], primeira["publicacoes"]) == (marca.CAMINHO_INTEIRO, True, len(objetos))
    return marcas(con)


def test_o_caminho_curto_da_o_mesmo_resultado_da_base_inteira_nos_termos_desta_pr(con, monkeypatch):
    real = marca.termos()
    antes = catalogo_de_antes(real)
    assert len(real) - len(antes) == 8
    assert {chave_do_termo(termo) for termo in real} >= OITO_NOVOS | DEZ_QUE_VOLTARAM | PERDERAM_A_ACOMPANHANTE
    objetos = objetos_sorteados(real, 600, semente=13)
    de_antes = base_com_o_catalogo(con, monkeypatch, antes, objetos)
    assert paginas_da_tabela(con) >= 3
    curto = marca.refazer_se_o_catalogo_mudou(con, real, paginas=2)
    assert (curto["caminho"], curto["fim"], curto["retomada_de"]) == (marca.CAMINHO_CURTO, True, 0)
    # o caminho curto refez só uma parte dos contratos, e mudou o que estava gravado
    assert 0 < refeitas_na_varredura(curto) < len(objetos) and curto["formas"] > 0
    do_curto = marcas(con)
    assert do_curto != de_antes
    # a base inteira, refeita por cima com o mesmo catálogo, não acha nada para mudar
    assert marca.recalcular(con, real)["publicacoes"] == len(objetos)
    assert marcas(con) == do_curto
    assert guardado(con, marca.CHAVE_DO_CATALOGO_BUSCADO) == marca.impressao_do_catalogo(real)
    assert json.loads(guardado(con, marca.CHAVE_DO_RETRATO_BUSCADO)) == marca.retrato_do_catalogo(real)
    assert guardado(con, marca.CHAVE_DA_BUSCA_EM_CURSO) is None
    assert marca.refazer_se_o_catalogo_mudou(con, real)["mudou"] is False


@pytest.mark.parametrize("semente", [1, 2, 3, 4])
def test_o_caminho_curto_da_o_mesmo_resultado_da_base_inteira_em_mudancas_sorteadas(con, monkeypatch, semente):
    real = marca.termos()
    depois = catalogo_sorteado(real, semente)
    objetos = objetos_sorteados(real, 300, semente=100 + semente)
    base_com_o_catalogo(con, monkeypatch, real, objetos)
    curto = marca.refazer_se_o_catalogo_mudou(con, depois, paginas=1)
    assert (curto["caminho"], curto["fim"]) == (marca.CAMINHO_CURTO, True)
    assert refeitas_na_varredura(curto) < len(objetos)
    do_curto = marcas(con)
    marca.recalcular(con, depois)
    assert marcas(con) == do_curto


def test_a_busca_curta_continua_da_pagina_em_que_parou(con, monkeypatch):
    real = marca.termos()
    objetos = objetos_sorteados(real, 600, semente=21)
    base_com_o_catalogo(con, monkeypatch, catalogo_de_antes(real), objetos)
    parou = marca.refazer_se_o_catalogo_mudou(con, real, paginas=1, tem_tempo=relogio(1))
    assert (parou["caminho"], parou["fim"], parou["andou"], parou["proxima"]) == (marca.CAMINHO_CURTO, False, True, 1)
    estado = json.loads(guardado(con, marca.CHAVE_DA_BUSCA_EM_CURSO))
    assert (estado["catalogo"], estado["caminho"], estado["pagina"]) == (
        marca.impressao_do_catalogo(real), marca.CAMINHO_CURTO, 1)
    assert estado["desde"] and estado["retratos"] == [marca.retrato_do_catalogo(real)]
    # o catálogo buscado ainda é o de antes, até a busca terminar
    assert guardado(con, marca.CHAVE_DO_CATALOGO_BUSCADO) == marca.impressao_do_catalogo(catalogo_de_antes(real))
    # a varredura passou da última página e o tempo não deu para o fecho: a busca ainda não terminou
    sem_fecho = marca.refazer_se_o_catalogo_mudou(con, real, paginas=1, tem_tempo_do_fecho=lambda: False)
    assert (sem_fecho["retomada_de"], sem_fecho["fim"], sem_fecho["andou"]) == (1, False, True)
    continua = marca.refazer_se_o_catalogo_mudou(con, real, paginas=1)
    assert (continua["retomada_de"], continua["fim"]) == (sem_fecho["proxima"], True)
    assert parou["publicacoes"] + sem_fecho["publicacoes"] > 0
    do_curto = marcas(con)
    marca.recalcular(con, real)
    assert marcas(con) == do_curto


def test_o_fecho_acha_a_linha_regravada_no_meio_da_varredura(con, monkeypatch):
    real = marca.termos()
    objetos = [f"Aquisição de merenda escolar, lote {n}" for n in range(1, 401)]
    base_com_o_catalogo(con, monkeypatch, catalogo_de_antes(real), objetos)
    assert marcas(con) == []
    parou = marca.refazer_se_o_catalogo_mudou(con, real, paginas=1, tem_tempo=relogio(1))
    assert (parou["fim"], parou["publicacoes"]) == (False, 0)
    # cinco contratos são regravados sem a busca, como fazem a conferência da prorrogação e a da compra aberta, e o
    # objeto novo traz um termo que mudou. A linha regravada muda de lugar na tabela.
    con.execute("UPDATE publicacao SET objeto = 'Solução de atendimento por WhatsApp e inteligência artificial' "
                "WHERE chave_origem IN (SELECT chave_origem FROM publicacao ORDER BY chave_origem LIMIT 5)")
    assert marcas(con) == []
    continua = marca.refazer_se_o_catalogo_mudou(con, real, paginas=1)
    assert continua["fim"] is True and continua["tardias"] >= 5
    do_curto = marcas(con)
    assert len({linha[0] for linha in do_curto}) == 5
    marca.recalcular(con, real)
    assert marcas(con) == do_curto


def test_a_transacao_aberta_em_outra_conexao_faz_o_fecho_refazer_o_que_a_varredura_ja_refez(con, com_a_lista,
                                                                                            novo_banco_url):
    """O começo da busca é a transação aberta mais antiga do servidor inteiro. Uma transação de escrita aberta em outra
    conexão desde antes da gravação das publicações, que não toca tabela nenhuma, deixa o começo mais velho que elas.
    A varredura refaz as cinco, o fecho refaz as mesmas cinco, publicacoes sai somado e o que fica gravado é o mesmo."""
    with psycopg.connect(novo_banco_url(), autocommit=True) as vizinha:
        vizinha.execute("BEGIN")
        vizinha.execute("SELECT pg_current_xact_id()")  # a transação ganha número e fica aberta, sem escrever nada
        publicacao.gravar(con, [contrato(n, DOIS_PRODUTOS) for n in range(1, 6)])
        assert marca.refazer_se_o_catalogo_mudou(con, LISTA)["fim"] is True
        curto = marca.refazer_se_o_catalogo_mudou(con, NOVA)
        vizinha.execute("ROLLBACK")
    assert (curto["caminho"], curto["fim"]) == (marca.CAMINHO_CURTO, True)
    assert (refeitas_na_varredura(curto), curto["tardias"], curto["publicacoes"]) == (5, 5, 10)
    do_curto = marcas(con)
    assert {linha[1:] for linha in do_curto} == {("ouvidoria", "e-SIC", "especifico")} and len(do_curto) == 5
    # a base inteira, refeita por cima com o mesmo catálogo, não acha nada para mudar
    marca.recalcular(con, NOVA)
    assert marcas(con) == do_curto


def test_o_catalogo_que_muda_com_uma_busca_curta_pela_metade_junta_as_duas_mudancas(con, monkeypatch):
    real = marca.termos()
    antes, terceiro = catalogo_de_antes(real), catalogo_sorteado(real, 9)
    objetos = objetos_sorteados(real, 600, semente=31)
    base_com_o_catalogo(con, monkeypatch, antes, objetos)
    assert marca.refazer_se_o_catalogo_mudou(con, real, paginas=1, tem_tempo=relogio(1))["fim"] is False
    # outro catálogo chega com a busca do anterior pela metade: parte da base está no catálogo anterior e parte no
    # de antes, e a busca nova leva as formas que mudaram desde os dois
    parou = marca.refazer_se_o_catalogo_mudou(con, terceiro, paginas=1, tem_tempo=relogio(1))
    assert (parou["caminho"], parou["retomada_de"], parou["fim"]) == (marca.CAMINHO_CURTO, 0, False)
    estado = json.loads(guardado(con, marca.CHAVE_DA_BUSCA_EM_CURSO))
    assert estado["retratos"] == [marca.retrato_do_catalogo(real), marca.retrato_do_catalogo(terceiro)]
    so_do_terceiro = set(marca.formas_que_mudaram(marca.retrato_do_catalogo(antes), marca.retrato_do_catalogo(terceiro)))
    assert parou["formas"] >= len(so_do_terceiro)
    assert marca.refazer_se_o_catalogo_mudou(con, terceiro, paginas=1)["fim"] is True
    do_curto = marcas(con)
    marca.recalcular(con, terceiro)
    assert marcas(con) == do_curto


def test_o_catalogo_que_volta_ao_de_antes_com_a_busca_pela_metade_desfaz_o_que_a_busca_ja_mudou(con, monkeypatch):
    real = marca.termos()
    antes = catalogo_de_antes(real)
    objetos = objetos_sorteados(real, 600, semente=41)
    de_antes = base_com_o_catalogo(con, monkeypatch, antes, objetos)
    parou = marca.refazer_se_o_catalogo_mudou(con, real, paginas=2, tem_tempo=relogio(1))
    assert parou["fim"] is False and parou["publicacoes"] > 0 and marcas(con) != de_antes
    # o catálogo do pacote volta a ser o que o banco guarda como buscado, mas parte da base já está no outro
    volta = marca.refazer_se_o_catalogo_mudou(con, antes, paginas=2)
    assert (volta["mudou"], volta["caminho"], volta["fim"]) == (True, marca.CAMINHO_CURTO, True)
    sem_a_hora = lambda linhas: sorted(linha[:4] for linha in linhas)  # noqa: E731
    assert sem_a_hora(marcas(con)) == sem_a_hora(de_antes)
    assert guardado(con, marca.CHAVE_DA_BUSCA_EM_CURSO) is None
    assert marca.refazer_se_o_catalogo_mudou(con, antes)["mudou"] is False


def test_a_base_inteira_parada_no_meio_recomeca_quando_o_catalogo_volta_ao_ja_buscado(con, com_a_lista):
    publicacao.gravar(con, [contrato(n, DOIS_PRODUTOS) for n in range(1, 4)])
    assert marca.refazer_se_o_catalogo_mudou(con, LISTA)["fim"] is True
    de_antes = sorted(linha[:4] for linha in marcas(con))
    con.execute("DELETE FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s",
                (marca.CHAVE_DO_RETRATO_BUSCADO,))
    parou = marca.refazer_se_o_catalogo_mudou(con, NOVA, lote=1, tem_tempo=relogio(1))
    assert (parou["caminho"], parou["fim"]) == (marca.CAMINHO_INTEIRO, False)
    volta = marca.refazer_se_o_catalogo_mudou(con, LISTA, lote=1)
    assert (volta["mudou"], volta["caminho"], volta["publicacoes"], volta["fim"]) == (True, marca.CAMINHO_INTEIRO, 3, True)
    assert sorted(linha[:4] for linha in marcas(con)) == de_antes


# ---------------------------------------------------------------------------------------------------------
# O ponto de partida: o banco que ainda não guarda catálogo buscado parte do retrato inicial do pacote

def ponto_de_partida(con, monkeypatch, tmp_path, catalogo, anteriores=(), **troca) -> dict:
    """Grava um retrato inicial para o banco do teste, com a identidade dele, e põe o arquivo no lugar do do pacote."""
    def item(lista) -> dict:
        return {"impressao": marca.impressao_do_catalogo(lista), "retrato": marca.retrato_do_catalogo(lista)}

    banco = {chave: guardado(con, chave) for chave in ("instancia", "criado_em")}
    assert all(banco.values()), banco
    conteudo = {"versao": "teste-1", "banco": banco, **item(catalogo), "anteriores": [item(a) for a in anteriores], **troca}
    arquivo = tmp_path / "retrato_inicial.json"
    arquivo.write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(marca, "RETRATO_INICIAL", arquivo)
    return conteudo


def gravados_com(con, monkeypatch, catalogo, objetos) -> None:
    """Grava os contratos com a busca do catálogo recebido, como os leitores fazem, sem guardar catálogo buscado."""
    monkeypatch.setattr(marca, "termos", lambda caminho=None: catalogo)
    contratos = [contrato(n, objeto) for n, objeto in enumerate(objetos, start=1)]
    for inicio in range(0, len(contratos), 200):
        publicacao.gravar(con, contratos[inicio:inicio + 200])
    assert guardado(con, marca.CHAVE_DO_CATALOGO_BUSCADO) is None


def test_o_retrato_inicial_do_pacote_esta_inteiro_e_so_vale_no_banco_conferido(con):
    inicial = json.loads(marca.RETRATO_INICIAL.read_text(encoding="utf-8"))
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", inicial["versao"]) and set(inicial["banco"]) == {"instancia", "criado_em"}
    for item in (inicial, *inicial["anteriores"]):
        assert marca._retrato_valido(item["retrato"]) and marca._impressao(item["retrato"]) == item["impressao"]
        assert item["origem"]
    assert len(inicial["anteriores"]) == 1 and len(inicial["anteriores"][0]["retrato"]) < len(inicial["retrato"])
    # o catálogo deste pacote sai do retrato inicial com poucas grafias mudadas, e não com o catálogo inteiro
    todas = {forma for termo in marca.termos() for forma in termo.formas}
    assert len(marca.formas_que_mudaram(inicial["retrato"], marca.retrato_do_catalogo())) < len(todas) / 2
    # o banco do teste não é o banco conferido, e o retrato não vale nele
    assert marca.retrato_inicial(con) is None
    for chave, valor in inicial["banco"].items():
        con.execute(marca._GUARDAR_VALOR, (chave, valor))
    assert marca.retrato_inicial(con)["versao"] == inicial["versao"]


def test_o_retrato_inicial_cortado_editado_ou_de_outro_banco_nao_vale(con, monkeypatch, tmp_path):
    bom = ponto_de_partida(con, monkeypatch, tmp_path, LISTA, anteriores=[NOVA])
    assert marca.retrato_inicial(con)["versao"] == "teste-1"
    arquivo = marca.RETRATO_INICIAL
    editado = [[*bom["retrato"][0][:3], "nao_entra", *bom["retrato"][0][4:]], *bom["retrato"][1:]]
    estragos = [
        {"versao": ""}, {"versao": 7}, {"retrato": editado}, {"impressao": "0" * 64}, {"retrato": "texto"},
        {"retrato": [["produto", "termo"]]}, {"anteriores": "texto"}, {"anteriores": [{"retrato": bom["retrato"]}]},
        {"anteriores": [{"retrato": editado, "impressao": bom["impressao"]}]}, {"banco": None},
        {"banco": {**bom["banco"], "criado_em": "2020-01-01T00:00:00-03:00"}}, {"banco": {**bom["banco"], "instancia": "outra"}},
        {"banco": {"instancia": bom["banco"]["instancia"]}}, {"banco": {**bom["banco"], "a_mais": "x"}},
        {"banco": {"instancia": None, "criado_em": None}},
    ]
    for estrago in estragos:
        arquivo.write_text(json.dumps({**bom, **estrago}, ensure_ascii=False), encoding="utf-8")
        assert marca.retrato_inicial(con) is None, estrago
    for texto in ("isto não é json", "[1, 2]", json.dumps(bom)[:200]):
        arquivo.write_text(texto, encoding="utf-8")
        assert marca.retrato_inicial(con) is None, texto[:20]
    arquivo.unlink()
    assert marca.retrato_inicial(con) is None
    # sem retrato inicial confiável, a primeira busca passa a base inteira
    publicacao.gravar(con, [contrato(n, DOIS_PRODUTOS) for n in range(1, 4)])
    primeira = marca.refazer_se_o_catalogo_mudou(con, LISTA)
    assert (primeira["caminho"], primeira["partida"], primeira["publicacoes"]) == (marca.CAMINHO_INTEIRO, None, 3)


def test_a_primeira_busca_parte_do_retrato_inicial_e_da_o_mesmo_resultado_da_base_inteira(con, monkeypatch, tmp_path):
    real = marca.termos()
    antes = catalogo_de_antes(real)
    objetos = objetos_sorteados(real, 600, semente=51)
    gravados_com(con, monkeypatch, antes, objetos)
    de_antes = marcas(con)
    ponto_de_partida(con, monkeypatch, tmp_path, antes)
    # o banco não guarda nada: a busca parte do retrato inicial, pelo caminho curto, e o tempo só dá para uma fatia
    parou = marca.refazer_se_o_catalogo_mudou(con, real, paginas=1, tem_tempo=relogio(1))
    assert (parou["caminho"], parou["partida"], parou["retomada_de"], parou["fim"]) == (
        marca.CAMINHO_CURTO, "teste-1", 0, False)
    assert guardado(con, marca.CHAVE_DO_CATALOGO_BUSCADO) is None
    # a chamada seguinte ainda não acha catálogo buscado, parte do mesmo retrato e continua da página guardada
    continua = marca.refazer_se_o_catalogo_mudou(con, real, paginas=1)
    assert (continua["caminho"], continua["partida"], continua["retomada_de"], continua["fim"]) == (
        marca.CAMINHO_CURTO, "teste-1", 1, True)
    assert 0 < refeitas_na_varredura(parou) + refeitas_na_varredura(continua) < len(objetos)
    do_curto = marcas(con)
    assert do_curto != de_antes
    assert marca.recalcular(con, real)["publicacoes"] == len(objetos)
    assert marcas(con) == do_curto
    # com o catálogo buscado guardado, o retrato inicial não é mais lido
    assert guardado(con, marca.CHAVE_DO_CATALOGO_BUSCADO) == marca.impressao_do_catalogo(real)
    assert marca.refazer_se_o_catalogo_mudou(con, real)["mudou"] is False
    marca.RETRATO_INICIAL.write_text("estragado", encoding="utf-8")
    volta = marca.refazer_se_o_catalogo_mudou(con, antes)
    assert (volta["caminho"], volta["partida"], volta["fim"]) == (marca.CAMINHO_CURTO, None, True)


def test_o_catalogo_anterior_do_retrato_inicial_conserta_a_parte_da_base_que_ficou_nele(con, monkeypatch, tmp_path):
    real = marca.termos()
    antes = catalogo_de_antes(real)
    # o catálogo mais velho não tinha um em cada seis termos que valem, e só metade da base passou pelo de antes
    valem = [termo for termo in antes if termo.veredito != "nao_entra"]
    mais_velho = tuple(termo for termo in antes if termo not in valem[::6])
    objetos = objetos_sorteados(real, 600, semente=61)
    gravados_com(con, monkeypatch, mais_velho, objetos)
    assert marca.recalcular(con, antes, lote=100, maximo=300)["fim"] is False
    assert len(marcas(con)) < sum(len(marca.casar(objeto, antes)) for objeto in objetos)
    ponto_de_partida(con, monkeypatch, tmp_path, antes, anteriores=[mais_velho])
    curto = marca.refazer_se_o_catalogo_mudou(con, real, paginas=2)
    assert (curto["caminho"], curto["partida"], curto["fim"]) == (marca.CAMINHO_CURTO, "teste-1", True)
    so_da_mudanca = marca.formas_que_mudaram(marca.retrato_do_catalogo(antes), marca.retrato_do_catalogo(real))
    assert curto["formas"] > len(so_da_mudanca) and refeitas_na_varredura(curto) < len(objetos)
    do_curto = marcas(con)
    marca.recalcular(con, real)
    assert marcas(con) == do_curto


def test_o_catalogo_igual_ao_retrato_inicial_termina_sem_refazer_nada(con, monkeypatch, tmp_path):
    gravados_com(con, monkeypatch, LISTA, [DOIS_PRODUTOS] * 3)
    de_antes = marcas(con)
    ponto_de_partida(con, monkeypatch, tmp_path, LISTA)
    igual = marca.refazer_se_o_catalogo_mudou(con, LISTA)
    assert {c: igual[c] for c in ("mudou", "caminho", "partida", "publicacoes", "formas", "fim")} == {
        "mudou": True, "caminho": marca.CAMINHO_CURTO, "partida": "teste-1", "publicacoes": 0, "formas": 0, "fim": True}
    assert marcas(con) == de_antes and guardado(con, marca.CHAVE_DO_CATALOGO_BUSCADO) == marca.impressao_do_catalogo(LISTA)
    assert marca.refazer_se_o_catalogo_mudou(con, LISTA)["mudou"] is False


# ---------------------------------------------------------------------------------------------------------
# A base inteira continua como reserva

def test_sem_retrato_guardado_a_busca_passa_a_base_inteira_e_continua_de_onde_parou(con, com_a_lista):
    publicacao.gravar(con, [contrato(n, DOIS_PRODUTOS) for n in range(1, 6)])
    assert len(marcas(con)) == 10
    # banco sem nada guardado, o caso da primeira vez: a busca passa a base inteira, e o tempo só dá para um lote
    parou = marca.refazer_se_o_catalogo_mudou(con, LISTA, lote=2, tem_tempo=relogio(1))
    assert (parou["caminho"], parou["publicacoes"], parou["fim"], parou["andou"]) == (marca.CAMINHO_INTEIRO, 2, False, True)
    assert parou["partida"] is None  # o retrato inicial do pacote é de outro banco, e não vale neste
    assert json.loads(guardado(con, marca.CHAVE_DA_BUSCA_EM_CURSO)) == {
        "catalogo": marca.impressao_do_catalogo(LISTA), "caminho": marca.CAMINHO_INTEIRO, "proxima": parou["proxima"]}
    assert guardado(con, marca.CHAVE_DO_CATALOGO_BUSCADO) is None
    continua = marca.refazer_se_o_catalogo_mudou(con, LISTA, lote=2)
    assert (continua["retomada_de"], continua["publicacoes"], continua["marcas"], continua["fim"]) == (
        parou["proxima"], 3, 6, True)
    assert guardado(con, marca.CHAVE_DO_CATALOGO_BUSCADO) == marca.impressao_do_catalogo(LISTA)
    assert json.loads(guardado(con, marca.CHAVE_DO_RETRATO_BUSCADO)) == marca.retrato_do_catalogo(LISTA)
    assert guardado(con, marca.CHAVE_DA_BUSCA_EM_CURSO) is None
    # o mesmo catálogo: nenhuma publicação é lida e nenhuma linha é regravada
    gravadas_em = con.execute("SELECT max(marcada_em) FROM contrato_potencial").fetchone()[0]
    assert marca.refazer_se_o_catalogo_mudou(con, LISTA, lote=2) == {
        "mudou": False, "catalogo": marca.impressao_do_catalogo(LISTA), "caminho": None, "retomada_de": None,
        "publicacoes": 0, "marcas": 0, "fim": True, "proxima": None, "andou": False}
    assert con.execute("SELECT max(marcada_em) FROM contrato_potencial").fetchone()[0] == gravadas_em
    # com o retrato guardado, a mudança seguinte vai pelo caminho curto
    curto = marca.refazer_se_o_catalogo_mudou(con, NOVA)
    assert (curto["caminho"], refeitas_na_varredura(curto), curto["fim"]) == (marca.CAMINHO_CURTO, 5, True)
    assert {linha[1:] for linha in marcas(con)} == {("ouvidoria", "e-SIC", "especifico")} and len(marcas(con)) == 5


def test_a_base_inteira_parada_de_um_catalogo_recomeca_do_comeco_com_outro_catalogo(con, com_a_lista):
    publicacao.gravar(con, [contrato(n, DOIS_PRODUTOS) for n in range(1, 4)])
    parou = marca.refazer_se_o_catalogo_mudou(con, LISTA, lote=1, tem_tempo=relogio(1))
    assert (parou["publicacoes"], parou["fim"]) == (1, False)
    outra = marca.refazer_se_o_catalogo_mudou(con, NOVA, lote=1)
    assert (outra["caminho"], outra["retomada_de"], outra["publicacoes"], outra["fim"]) == (
        marca.CAMINHO_INTEIRO, None, 3, True)
    assert len(marcas(con)) == 3


def test_o_retrato_ilegivel_ou_de_outro_catalogo_manda_a_busca_para_a_base_inteira(con, com_a_lista):
    publicacao.gravar(con, [contrato(n, DOIS_PRODUTOS) for n in range(1, 4)])
    assert marca.refazer_se_o_catalogo_mudou(con, LISTA)["fim"] is True
    for estragado in ("isto não é json", json.dumps(marca.retrato_do_catalogo(NOVA))):
        con.execute("UPDATE identidade_do_banco_e_ponto_de_parada_de_cada_fonte SET valor = %s WHERE chave = %s",
                    (estragado, marca.CHAVE_DO_RETRATO_BUSCADO))
        outro = termos({"termo": "chatbot", "motivo": estragado[:5]}, {"termo": "portal"})
        refeita = marca.refazer_se_o_catalogo_mudou(con, outro)
        assert (refeita["caminho"], refeita["publicacoes"], refeita["fim"]) == (marca.CAMINHO_INTEIRO, 3, True)
        assert marca.refazer_se_o_catalogo_mudou(con, LISTA)["fim"] is True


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
    # a função sem tempo sobrando não abre lote, responde com ok e diz que não andou
    sem_tempo = migracao.handler({"op": "refazer_busca_dos_termos"},
                                 SimpleNamespace(get_remaining_time_in_millis=lambda: 1000))
    assert sem_tempo["ok"] is True, sem_tempo
    assert {c: sem_tempo["resultado"][c] for c in ("publicacoes", "fim", "andou")} == {
        "publicacoes": 0, "fim": False, "andou": False}
    primeira = migracao.handler({"op": "refazer_busca_dos_termos"})
    assert primeira["ok"] is True, primeira
    assert {c: primeira["resultado"][c] for c in ("mudou", "caminho", "publicacoes", "marcas", "fim")} == {
        "mudou": True, "caminho": "inteiro", "publicacoes": 3, "marcas": 3, "fim": True}
    segunda = migracao.handler({"op": "refazer_busca_dos_termos"})
    assert (segunda["resultado"]["mudou"], segunda["resultado"]["publicacoes"]) == (False, 0)
    # o catálogo do pacote muda: a mesma chamada, sem argumento, vai pelo caminho curto
    monkeypatch.setattr(marca, "termos", lambda caminho=None: NOVA)
    terceira = migracao.handler({"op": "refazer_busca_dos_termos"},
                                SimpleNamespace(get_remaining_time_in_millis=lambda: 290_000))
    assert {c: terceira["resultado"][c] for c in ("mudou", "caminho", "marcas", "fim")} == {
        "mudou": True, "caminho": "curto", "marcas": 0, "fim": True}
    assert refeitas_na_varredura(terceira["resultado"]) == 3
    recusada = migracao.handler({"op": "refazer_busca_dos_termos", "depois_de": ["pncp", "x"]})
    assert recusada["ok"] is False


# ---------------------------------------------------------------------------------------------------------
# O programa que a publicação roda

def fila(*respostas):
    """As respostas da função, na ordem. A chamada a mais levanta StopIteration e reprova o teste."""
    restantes = iter(respostas)
    return lambda: next(restantes)


def parte(publicacoes: int, fim: bool, marcas_gravadas: int = 0, andou: bool = True) -> dict:
    return {"ok": True, "resultado": {"mudou": True, "caminho": "curto", "publicacoes": publicacoes,
                                      "marcas": marcas_gravadas, "fim": fim, "andou": andou}}


def test_o_programa_repete_uma_chamada_por_vez_ate_o_fim():
    ditas: list[str] = []
    assert programa.roda(fila(parte(4000, False, 7), parte(1500, True, 2)), 9, True, ditas.append) == programa.TERMINOU
    assert "5500 publicações refeitas e 9 achados" in ditas[-1] and "2 chamadas" in ditas[-1]
    # a fatia sem nenhuma publicação para refazer conta como andamento, e a busca segue
    assert programa.roda(fila(parte(0, False), parte(0, True)), 9, True, ditas.append) == programa.TERMINOU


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
    assert programa.roda(fila(parte(0, False, andou=False)), 9, False, ditas.append) == programa.FALHOU
    assert "não andou" in ditas[-1]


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
    # cinco rodadas de 9 chamadas, cada uma com credencial nova, porque a credencial dura uma hora. O caminho curto
    # cabe na primeira rodada. As 45 chamadas são para a reserva, a base inteira, que em 12/12/2026 pediu cerca de 31.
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
