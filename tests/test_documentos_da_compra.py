"""A leitura dos documentos das compras e as duas chaves do plano (pacotes 1 e 2 do item 9, 18/12/2026).

O portal federal é um dicionário de respostas montado aqui, e a função do banco do piloto é a de verdade (compras_banco.executar)
sobre o Postgres de teste. Nenhum teste abre a internet nem espera relógio. Os documentos são escritos à mão, sem nome de pessoa."""
from __future__ import annotations

import datetime as dt
import json
import re
import socket
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

import pytest

from carga_mapa import pncp
from contato import compras_leitor, db, documentos_da_compra, documentos_da_compra_leitor as leitor, plano_anual
from contato.fontes.pncp_assinatura import URL_COMPRA, url_arquivo
from contato.lambdas import EventoInvalido, compras_banco, compras_leitor as lambda_leitor
from tests import documentos_de_mentira as mentira
from tests.pdf_apoio import pdf_de_teste
from tests.test_compras_leitor import CLIENTE, HOJE, SEM_LIMITE, Portal, PrazoDe, cliente as cliente_do_portal
from tests.test_recusas_no_banco import passam_os_dias
from tests.vizinhos import TempoDoModulo

CNPJ = "18715508000131"
PLANO = f"{CNPJ}-0-000001/2026"


def sem_espera(segundos):
    return None


def chave(n: int) -> str:
    return f"{CNPJ}-1-{n:06d}/2026"


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


@pytest.fixture
def pedir(con):
    def _pedir(op: str, argumentos: dict):
        argumentos = json.loads(json.dumps(argumentos))
        return json.loads(json.dumps(compras_banco.executar(con, op, argumentos)))
    return _pedir


@pytest.fixture(autouse=True)
def sem_internet(monkeypatch):
    def proibido(*a, **k):
        raise AssertionError("o teste tentou abrir a internet ou esperar relógio")
    monkeypatch.setattr(urllib.request, "urlopen", proibido)
    monkeypatch.setattr(leitor, "time", TempoDoModulo(sleep=proibido))


def compra(con, n: int, atualizada="2026-12-01T10:00:00", numero=None, objeto="AQUISICAO DE CAFE"):
    agora = db.agora_iso()
    with db.escrever(con):
        con.execute(
            "INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, ano_da_compra, numero_da_compra, modalidade_nome, objeto, "
            "atualizada_no_portal_em, lido_em, atualizado_em) VALUES (%s, %s, 2026, %s, 'Pregão - Eletrônico', %s, %s, %s, %s) "
            "ON CONFLICT (chave_origem) DO UPDATE SET atualizada_no_portal_em = EXCLUDED.atualizada_no_portal_em",
            (chave(n), CNPJ, numero or f"{n}/2026", objeto, atualizada, agora, agora))


def arquivo(seq: int, tipo: int = 2, nome: str = "Edital", ativo: bool = True) -> dict:
    return {"tipoDocumentoId": tipo, "tipoDocumentoNome": nome, "sequencialDocumento": seq, "titulo": f"arquivo{seq}.pdf", "statusAtivo": ativo}


class PortalDeDocumentos:
    """O portal de mentira dos arquivos: url -> (codigo, corpo). O que não está no dicionário é 404."""

    def __init__(self) -> None:
        self.respostas: dict[str, tuple[int, bytes]] = {}
        self.urls: list[str] = []

    def lista(self, n: int, *arquivos: dict, codigo: int = 200) -> None:
        self.respostas[URL_COMPRA.format(cnpj=CNPJ, ano=2026, seq=n) + "/arquivos"] = (codigo, json.dumps(list(arquivos)).encode())

    def corpo(self, n: int, seq: int, corpo: bytes, codigo: int = 200) -> None:
        self.respostas[url_arquivo(CNPJ, 2026, n, seq)] = (codigo, corpo)

    def __call__(self, url: str, maximo: int):
        self.urls.append(url)
        codigo, corpo = self.respostas.get(url, (404, b""))
        return codigo, corpo[:maximo], len(corpo) > maximo

    def arquivos_pedidos(self) -> list[str]:
        return [u for u in self.urls if not u.endswith("/arquivos")]


def edital(tmp_path, item: int | None, nome="a") -> bytes:
    texto = "EDITAL\nObjeto: aquisicao de material de consumo para as unidades da rede municipal, conforme as especificacoes do anexo"
    if item is not None:
        texto += f"\nID PCA no PNCP: {PLANO}\nID do item no PCA: {item}\nClasse/Grupo: 2992734560 - CAFE\nAssinado por Pessoa Exemplo"
    return pdf_de_teste(texto, tmp_path / f"{nome}.pdf").read_bytes()


def rodar(pedir, portal, prazo=SEM_LIMITE, esperas=None, **extra):
    return leitor.ler_documentos(pedir, CLIENTE, prazo, buscar=portal, dormir=(esperas.append if esperas is not None else sem_espera),
                                 relogio=lambda: 0.0, **extra)


def situacoes(con) -> dict:
    return {l["chave_compra"]: l["situacao"] for l in con.execute("SELECT chave_compra, situacao FROM leitura_de_documentos_da_compra").fetchall()}


@pytest.fixture
def tres_compras(con, tmp_path):
    for n in (1, 2, 3):
        compra(con, n, numero=f"{n * 18}/2026")
    portal = PortalDeDocumentos()
    portal.lista(1, arquivo(1), arquivo(2, 4, "Termo de Referência"), arquivo(9, 16, "Outros"), arquivo(3, ativo=False))
    portal.corpo(1, 1, edital(tmp_path, 208, "e1"))
    portal.corpo(1, 2, edital(tmp_path, None, "t1"))
    portal.lista(2, arquivo(1))
    portal.corpo(2, 1, edital(tmp_path, None, "e2"))
    portal.lista(3)
    return portal


# ---------- a rodada, a prova na nuvem e a segunda rodada sem baixar nada ----------

def test_a_primeira_rodada_acha_o_item_208_e_conta_as_compras_por_situacao(con, pedir, tres_compras):
    r = rodar(pedir, tres_compras)
    assert r["completo"] and r["compras_gravadas"] == 3 and r["arquivos_baixados"] == 3
    assert situacoes(con) == {chave(1): "citou", chave(2): "nao_citou", chave(3): "sem_arquivo"}
    # o tipo "Outros" e o arquivo inativo não entram: 3 arquivos pedidos e 3 listas
    assert len(tres_compras.arquivos_pedidos()) == 3 and len(tres_compras.urls) == 6
    contagem = pedir("documentos_da_compra.contar", {})
    assert contagem["compras_por_situacao"] == {"citou": 1, "nao_citou": 1, "sem_arquivo": 1}
    assert contagem["arquivos_por_situacao"] == {"citou": 1, "nao_citou": 2} and contagem["compras_que_citam"] == 1
    achada = pedir("documentos_da_compra.citacoes", {"item": 208})["citacoes"]
    assert [(c["chave_compra"], c["numero_da_compra"], c["itens"], c["id_pca"], c["classe_codigo"]) for c in achada] == [
        (chave(1), "18/2026", [208], PLANO, "2992734560")]
    assert pedir("documentos_da_compra.citacoes", {"item": 999})["citacoes"] == []


def test_a_segunda_rodada_seguida_nao_faz_pedido_nenhum_ao_portal(con, pedir, tres_compras):
    rodar(pedir, tres_compras)
    antes = list(tres_compras.urls)
    linhas = con.execute("SELECT chave_compra, lista_lida_em FROM leitura_de_documentos_da_compra ORDER BY 1").fetchall()
    r = rodar(pedir, tres_compras)
    assert tres_compras.urls == antes and r["pedidos"] == 0 and r["arquivos_baixados"] == 0 and r["completo"]
    assert r["total_pendentes_no_inicio"] == 0
    depois = con.execute("SELECT chave_compra, lista_lida_em FROM leitura_de_documentos_da_compra ORDER BY 1").fetchall()
    assert [tuple(l) for l in linhas] == [tuple(l) for l in depois]


def test_a_compra_que_o_portal_atualizou_pede_a_lista_de_novo_mas_nao_baixa_o_arquivo_ja_lido(con, pedir, tres_compras, tmp_path):
    rodar(pedir, tres_compras)
    compra(con, 1, atualizada="2026-12-17T09:00:00")
    tres_compras.lista(1, arquivo(1), arquivo(2, 4, "Termo de Referência"), arquivo(5, 7, "ETP"))
    tres_compras.corpo(1, 5, edital(tmp_path, None, "etp"))
    antes = len(tres_compras.urls)
    r = rodar(pedir, tres_compras)
    assert tres_compras.urls[antes:] == [URL_COMPRA.format(cnpj=CNPJ, ano=2026, seq=1) + "/arquivos", url_arquivo(CNPJ, 2026, 1, 5)]
    assert r["arquivos_baixados"] == 1 and situacoes(con)[chave(1)] == "citou"


# ---------- a retomada entre chamadas ----------

def test_sem_tempo_a_chamada_para_entre_compras_e_a_seguinte_continua_sem_repetir(con, pedir, tres_compras):
    primeira = rodar(pedir, tres_compras, prazo=PrazoDe(3))   # compra 1 (1) e os dois arquivos dela (2), e o tempo acaba
    assert primeira["completo"] is False and primeira["compras_gravadas"] == 1
    assert chave(2) in primeira["pendentes"] and chave(3) in primeira["pendentes"]
    assert situacoes(con) == {chave(1): "citou"}
    antes = len(tres_compras.urls)
    segunda = rodar(pedir, tres_compras)
    assert segunda["completo"] and segunda["compras_gravadas"] == 2
    assert not any("/000001/" in u or "/1/arquivos" in u for u in tres_compras.urls[antes:])
    assert pedir("documentos_da_compra.contar", {})["compras"] == 3


def test_sem_tempo_no_meio_da_compra_ela_fica_pendente_e_o_arquivo_lido_nao_volta(con, pedir, tres_compras):
    r = rodar(pedir, tres_compras, prazo=PrazoDe(2))   # compra 1 (1) e o primeiro arquivo (1), sem tempo para o segundo
    assert r["completo"] is False and r["pendentes"][0] == chave(1)
    assert situacoes(con)[chave(1)] == "pendente"
    antes = len(tres_compras.arquivos_pedidos())
    rodar(pedir, tres_compras)
    baixados = tres_compras.arquivos_pedidos()[antes:]
    assert url_arquivo(CNPJ, 2026, 1, 1) not in baixados and url_arquivo(CNPJ, 2026, 1, 2) in baixados
    assert situacoes(con)[chave(1)] == "citou"


def test_o_lote_menor_que_o_que_falta_diz_que_ficou_pela_metade(con, pedir, tres_compras):
    r = rodar(pedir, tres_compras, limite_de_compras=2)
    assert r["completo"] is False and r["compras_gravadas"] == 2 and r["total_pendentes_no_inicio"] == 3
    assert rodar(pedir, tres_compras, limite_de_compras=2)["completo"]


# ---------- o robô honesto ----------

def test_o_robo_espera_tres_segundos_entre_pedidos_e_o_primeiro_vai_sem_espera(con, pedir, tres_compras):
    esperas: list[float] = []
    rodar(pedir, tres_compras, esperas=esperas)
    assert esperas == [leitor.ESPERA_ENTRE_PEDIDOS_S] * (len(tres_compras.urls) - 1) and esperas[0] == 3.0


def test_o_robo_se_identifica_como_o_resto_da_carga_sem_email_nem_contato(monkeypatch):
    vistos = []

    class Resposta:
        status = 200
        headers = {"Content-Length": "3"}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n):
            return b"abc"

    def abrir(pedido, timeout):
        vistos.append((pedido, timeout))
        return Resposta()

    monkeypatch.setattr(urllib.request, "urlopen", abrir)
    assert leitor.buscar_do_portal("https://exemplo.invalido/x", 100) == (200, b"abc", False)
    pedido, tempo = vistos[0]
    assert pedido.get_header("User-agent") == pncp.USER_AGENT == "carga-mapa/1.0" and tempo == leitor.LIMITE_DO_PEDIDO_S
    assert not any(h.lower() in ("from", "x-contact") for h in pedido.headers) and "@" not in str(pedido.headers)


def test_arquivo_com_tamanho_declarado_acima_do_teto_nem_e_lido(monkeypatch):
    class Resposta:
        status = 200
        headers = {"Content-Length": str(leitor.MAXIMO_DO_ARQUIVO_BYTES + 1)}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n):
            raise AssertionError("o corpo nao devia ser lido")

    monkeypatch.setattr(urllib.request, "urlopen", lambda pedido, timeout: Resposta())
    assert leitor.buscar_do_portal("https://exemplo.invalido/x", leitor.MAXIMO_DO_ARQUIVO_BYTES) == (200, b"", True)


@pytest.mark.parametrize("codigo", [401, 403, 429, 451, 500, 503])
def test_na_primeira_recusa_no_arquivo_a_leitura_para_sem_tentar_de_novo_e_guarda_o_que_leu(con, pedir, tres_compras, codigo):
    tres_compras.corpo(1, 2, b"", codigo=codigo)
    with pytest.raises(leitor.FonteRecusou, match=str(codigo)):
        rodar(pedir, tres_compras)
    assert tres_compras.urls.count(url_arquivo(CNPJ, 2026, 1, 2)) == 1
    assert not any(f"/{n}/arquivos" in u for u in tres_compras.urls for n in (2, 3))
    assert situacoes(con) == {chave(1): "pendente"} and lista_motivo(con, 1) is None
    marcas = pedir("recusas_do_portal.ler", {"fila": "documentos_da_compra"})["marcas"]
    assert list(marcas) == [f"{chave(1)}#2"] and marcas[f"{chave(1)}#2"].endswith(f": HTTP {codigo} ao pedir o arquivo 2 da compra")
    assert con.execute("SELECT situacao FROM documento_da_compra WHERE sequencial_documento = 1").fetchone()[0] == "citou"


def test_na_recusa_da_lista_a_leitura_para_antes_de_qualquer_outra_compra(con, pedir, tres_compras):
    tres_compras.lista(1, codigo=429)
    with pytest.raises(leitor.FonteRecusou, match="429"):
        rodar(pedir, tres_compras)
    assert len(tres_compras.urls) == 1 and situacoes(con) == {chave(1): "erro"}


def test_pagina_de_verificacao_no_lugar_do_arquivo_para_a_leitura(con, pedir, tres_compras):
    tres_compras.corpo(1, 2, b"<!DOCTYPE html><html><div class='g-recaptcha'></div></html>")
    with pytest.raises(leitor.FonteRecusou, match="captcha"):
        rodar(pedir, tres_compras)
    assert len(tres_compras.arquivos_pedidos()) == 2


# ---------- as seis situações do arquivo ----------

def test_arquivo_maior_que_o_teto_vira_grande_demais_sem_ser_lido_e_nao_volta(con, pedir, tres_compras, monkeypatch):
    assert leitor.MAXIMO_DO_ARQUIVO_BYTES == 20 * 1024 * 1024
    monkeypatch.setattr(leitor, "MAXIMO_DO_ARQUIVO_BYTES", 50)
    r = rodar(pedir, tres_compras)
    estado = {l["situacao"] for l in con.execute("SELECT situacao FROM documento_da_compra").fetchall()}
    assert estado == {"grande_demais"} and r["arquivos_baixados"] == 0 and situacoes(con)[chave(1)] == "nao_lido"
    assert rodar(pedir, tres_compras)["pedidos"] == 0


def test_escaneado_formato_desconhecido_e_arquivo_quebrado(con, pedir, tmp_path, monkeypatch):
    for n in (1, 2, 3):
        compra(con, n)
    portal = PortalDeDocumentos()
    for n in (1, 2, 3):
        portal.lista(n, arquivo(1))
    portal.corpo(1, 1, b"GIF89a-uma-imagem")
    portal.corpo(2, 1, b"%PDF-1.4 quebrado")
    portal.corpo(3, 1, edital(tmp_path, None))
    monkeypatch.setattr(leitor.regra, "pagina_tem_texto", lambda pagina: "aquisicao" not in pagina)   # o texto do PDF de teste passa por "imagem"
    rodar(pedir, portal)
    assert situacoes(con) == {chave(1): "nao_lido", chave(2): "nao_lido", chave(3): "escaneado"}
    motivos = {l["chave_compra"]: l["motivo"] for l in con.execute("SELECT chave_compra, motivo FROM documento_da_compra").fetchall()}
    assert "nao abre" in motivos[chave(2)] and motivos[chave(1)] is None


def test_arquivo_que_falhou_deixa_a_compra_em_erro_e_so_ele_volta_na_rodada_seguinte(con, pedir, tres_compras, tmp_path):
    tres_compras.corpo(1, 2, b"", codigo=404)
    rodar(pedir, tres_compras)
    assert situacoes(con)[chave(1)] == "erro"
    antes = len(tres_compras.arquivos_pedidos())
    tres_compras.corpo(1, 2, edital(tmp_path, None, "refeito"))
    rodar(pedir, tres_compras)
    assert tres_compras.arquivos_pedidos()[antes:] == [url_arquivo(CNPJ, 2026, 1, 2)] and situacoes(con)[chave(1)] == "citou"


def test_sem_edital_o_aviso_ou_o_ato_de_contratacao_direta_vale(con, pedir, tmp_path):
    compra(con, 1)
    portal = PortalDeDocumentos()
    portal.lista(1, arquivo(1, 16, "Outros"), arquivo(2, 1, "Aviso de Contratação Direta"))
    portal.corpo(1, 2, edital(tmp_path, 7))
    rodar(pedir, portal)
    assert portal.arquivos_pedidos() == [url_arquivo(CNPJ, 2026, 1, 2)] and situacoes(con)[chave(1)] == "citou"


def com_titulo(seq: int, tipo: int, titulo: str, **mais) -> dict:
    return {**arquivo(seq, tipo, "Outros Documentos", **mais), "titulo": titulo}


def test_o_termo_publicado_com_outro_tipo_e_baixado_pelo_titulo(con, pedir, tmp_path):
    # 24/12/2026: 6 das 25 compras com só a folha de rosto do termo no edital têm o termo inteiro no portal como "Outros Documentos" ou ato que autoriza
    compra(con, 1)
    portal = PortalDeDocumentos()
    portal.lista(1, arquivo(1), com_titulo(2, 16, "TERMO_DE_REFER_NCIA_Aud._CAF_VS.03.pdf"), com_titulo(3, 16, "ETP_Campo_Estrelilha__vs01.pdf"),
                 com_titulo(4, 20, "Termo de Referência"), com_titulo(5, 16, "Relatorio analise proposta de precos.pdf"), com_titulo(6, 16, "MOP.rar"),
                 com_titulo(7, 16, "TERMO DE REFERENCIA antigo.pdf", ativo=False), arquivo(8, 1, "Aviso de Contratação Direta"))
    for seq in range(1, 9):
        portal.corpo(1, seq, edital(tmp_path, None, f"a{seq}"))
    rodar(pedir, portal)
    # o relatório, a planilha, o inativo e o aviso ao lado do edital continuam de fora
    assert portal.arquivos_pedidos() == [url_arquivo(CNPJ, 2026, 1, seq) for seq in (1, 2, 3, 4)]


def test_sem_edital_o_termo_achado_pelo_titulo_vem_junto_do_aviso(con, pedir, tmp_path):
    compra(con, 1)
    portal = PortalDeDocumentos()
    portal.lista(1, com_titulo(1, 16, "ANX_1-TR_assinado (1)"), arquivo(2, 1, "Aviso de Contratação Direta"), com_titulo(3, 20, "Termo de Referência"))
    for seq in (1, 2, 3):
        portal.corpo(1, seq, edital(tmp_path, None, f"b{seq}"))
    rodar(pedir, portal)
    assert portal.arquivos_pedidos() == [url_arquivo(CNPJ, 2026, 1, seq) for seq in (1, 2, 3)]   # uma vez cada, mesmo o que serve pelos dois caminhos


# ---------- privacidade ----------

def test_so_a_citacao_fica_no_banco_sem_assinatura_nem_nome(con, pedir, tres_compras):
    rodar(pedir, tres_compras)
    tudo = json.dumps([[str(v) for v in l] for t in ("referencia_ao_plano_na_compra", "documento_da_compra", "leitura_de_documentos_da_compra")
                       for l in con.execute(f"SELECT * FROM {t}").fetchall()])
    assert "Pessoa Exemplo" not in tudo and "Assinado" not in tudo and "EDITAL" not in tudo and "aquisicao de material" not in tudo
    assert "ID do item no PCA: 208" in tudo
    colunas = {l[0] for l in con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'documento_da_compra'").fetchall()}
    assert not {"texto", "corpo", "conteudo"} & colunas


# ---------- as operações do banco recusam o que não cabe ----------

@pytest.mark.parametrize("op, argumentos", [
    ("documentos_da_compra.pendentes", {"limite": 0}), ("documentos_da_compra.pendentes", {"limite": 501}),
    ("documentos_da_compra.pendentes", {"outro": 1}), ("documentos_da_compra.contar", {"x": 1}), ("plano_anual.contar", {"x": 1}),
    *[("documentos_da_compra.pendentes", {"sem_termo_lidas_antes_de": ruim}) for ruim in ("ontem", "2026-12-26T10:00:00", "2026-12-26", 20261226, "", "2999-01-01T00:00:00-03:00")],
    ("documentos_da_compra.citacoes", {"limite": 101}), ("documentos_da_compra.citacoes", {"item": 0}),
    ("documentos_da_compra.gravar", {"chave_compra": "x"}),
    ("documentos_da_compra.gravar", {"chave_compra": chave(1), "atualizada_no_portal_em": None, "arquivos_na_lista": 0, "completa": "sim", "arquivos": []}),
    ("documentos_da_compra.gravar", {"chave_compra": chave(1), "atualizada_no_portal_em": None, "arquivos_na_lista": 1, "completa": True,
                                     "arquivos": [{"sequencial_documento": 1, "situacao": "inventada"}]}),
    ("documentos_da_compra.gravar", {"chave_compra": chave(99), "atualizada_no_portal_em": None, "arquivos_na_lista": 0, "completa": True, "arquivos": []}),
])
def test_operacoes_novas_recusam_pedido_fora_da_regra(con, op, argumentos):
    compra(con, 1)
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, op, argumentos)


def test_as_operacoes_novas_do_banco_estao_na_lista_fechada():
    for op in ("documentos_da_compra.pendentes", "documentos_da_compra.gravar", "documentos_da_compra.contar",
               "documentos_da_compra.citacoes", "plano_anual.contar"):
        assert op in compras_banco.OPERACOES


def test_a_funcao_dos_leitores_nao_le_mais_os_documentos_e_continua_com_os_pagamentos_e_os_planos(monkeypatch):
    """Item 0.1.15: quem lê os arquivos das compras é o leitor único das 00:30 (contato/leitor_da_noite.py)."""
    assert compras_leitor.OPERACOES == ("plano.ler", "plano.rotina", "plano.secretarias", "pagamentos.ler", "intencoes.copiar")
    assert set(compras_leitor.CAMPOS) == set(compras_leitor.OPERACOES)

    def nao_chama(*_a, **_k):
        raise AssertionError("o evento recusado nao pode chegar ao banco nem ao portal")

    with pytest.raises(ValueError, match="compras.documentos"):
        compras_leitor.rodar("compras.documentos", {}, CLIENTE, nao_chama, prazo=SEM_LIMITE)
    monkeypatch.setattr(compras_leitor, "pedir_ao_piloto", nao_chama)
    with pytest.raises(RuntimeError, match="EventoInvalido: operacao 'compras.documentos' fora de"):
        lambda_leitor.handler({"op": "compras.documentos"})


# ---------- pacote 2: o código do grupo no plano ----------

def test_o_item_do_portal_traz_o_codigo_do_grupo_alem_do_nome():
    linha = plano_anual.linha_do_item({"numeroItem": 1, "grupoContratacaoCodigo": "928040-119/2026", "grupoContratacaoNome": "CAFE"})
    assert linha["grupo_contratacao_codigo"] == "928040-119/2026" and linha["grupo_contratacao"] == "CAFE"


def test_o_plano_entra_com_o_codigo_do_grupo_e_a_linha_ja_gravada_e_completada_sem_historico(con, pedir):
    portal = Portal()
    primeira = compras_leitor.ler_plano(pedir, cliente_do_portal(portal), CLIENTE, HOJE, SEM_LIMITE, anos=[2026])["planos"][0]
    assert primeira["novos"] == 580 and primeira["completados"] == 0
    contagem = pedir("plano_anual.contar", {})
    assert contagem["itens_ativos"] == 580 and contagem["com_codigo_do_grupo"] > 0
    assert contagem["com_codigo_do_grupo"] + contagem["sem_codigo_do_grupo"] == 580
    com = contagem["com_codigo_do_grupo"]
    historico = con.execute("SELECT count(*) FROM mudanca_do_plano_anual").fetchone()[0]
    with db.escrever(con):   # o estado de hoje na nuvem: 580 linhas sem o código
        con.execute("UPDATE item_do_plano_anual SET grupo_contratacao_codigo = NULL")
    assert pedir("plano_anual.contar", {})["com_codigo_do_grupo"] == 0
    segunda = compras_leitor.ler_plano(pedir, cliente_do_portal(portal), CLIENTE, HOJE, SEM_LIMITE, anos=[2026])["planos"][0]
    assert segunda["completados"] == com and segunda["alterados"] == 0 and segunda["novos"] == 0 and not segunda["sem_mudanca"]
    assert pedir("plano_anual.contar", {})["com_codigo_do_grupo"] == com
    assert con.execute("SELECT count(*) FROM mudanca_do_plano_anual").fetchone()[0] == historico
    terceira = compras_leitor.ler_plano(pedir, cliente_do_portal(portal), CLIENTE, HOJE, SEM_LIMITE, anos=[2026])["planos"][0]
    assert terceira["sem_mudanca"] is True and terceira["completados"] == 0


def test_o_plano_sem_o_codigo_do_grupo_e_recusado_pela_funcao_do_banco(con):
    portal = Portal()
    plano = plano_anual.ler_plano(cliente_do_portal(portal), CNPJ, 2026, HOJE)[0]
    dados = {"id_pca": plano.id_pca, "cnpj_orgao": plano.cnpj_orgao, "ano": plano.ano, "cabecalho": plano.cabecalho,
             "itens": [{k: v for k, v in plano.itens[0].items() if k != "grupo_contratacao_codigo"}]}
    with pytest.raises(EventoInvalido, match="grupo_contratacao_codigo"):
        compras_banco.executar(con, "plano_anual.gravar", {"plano": dados})


# ---------- a lista de arquivos que dá erro não trava o lote ----------

def test_lista_que_da_404_e_gravada_como_erro_nao_trava_as_seguintes_e_so_volta_depois_da_espera(con, pedir, tres_compras):
    tres_compras.lista(1, codigo=404)
    r = rodar(pedir, tres_compras)
    assert r["completo"] and r["listas_que_falharam"] == 1 and r["compras_gravadas"] == 2
    assert situacoes(con) == {chave(1): "erro", chave(2): "nao_citou", chave(3): "sem_arquivo"}
    assert con.execute("SELECT lista_motivo FROM leitura_de_documentos_da_compra WHERE chave_compra = %s", (chave(1),)).fetchone()[0] == "HTTP 404"
    antes = len(tres_compras.urls)
    assert rodar(pedir, tres_compras)["pedidos"] == 0 and len(tres_compras.urls) == antes
    com_espera_zero = rodar(pedir, tres_compras, espera_da_lista_dias=0)
    assert com_espera_zero["pedidos"] == 1 and com_espera_zero["listas_que_falharam"] == 1


def test_a_lista_que_volta_a_funcionar_limpa_o_motivo_e_a_espera_vem_da_configuracao(con, pedir, tres_compras, monkeypatch):
    tres_compras.lista(1, codigo=404)
    rodar(pedir, tres_compras)
    tres_compras.lista(1, arquivo(1))
    assert leitor.CHAVE_DA_ESPERA == "espera_da_lista_com_erro_dias"
    cfg = compras_leitor.cliente_da_config(compras_leitor.config.carregar("compras"))
    assert cfg[leitor.CHAVE_DA_ESPERA] == 7
    rodar(pedir, tres_compras, espera_da_lista_dias=0)
    assert con.execute("SELECT lista_motivo FROM leitura_de_documentos_da_compra WHERE chave_compra = %s", (chave(1),)).fetchone()[0] is None


def test_lista_com_erro_de_rede_tambem_e_gravada_sem_derrubar_o_lote(con, pedir, tres_compras):
    import urllib.error

    def buscar(url, maximo):
        if url.endswith("/000001/2026/arquivos") or "/1/arquivos" in url:
            raise urllib.error.URLError("sem rota")
        return tres_compras(url, maximo)

    r = leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=buscar, dormir=sem_espera, relogio=lambda: 0.0)
    assert r["listas_que_falharam"] == 1 and situacoes(con)[chave(1)] == "erro"
    assert "URLError" in con.execute("SELECT lista_motivo FROM leitura_de_documentos_da_compra WHERE chave_compra = %s", (chave(1),)).fetchone()[0]


# ---------- 19/12/2026: a lista que nem respondeu volta no dia seguinte, e o motivo guarda a razão ----------

def lista_motivo(con, n: int) -> str | None:
    return con.execute("SELECT lista_motivo FROM leitura_de_documentos_da_compra WHERE chave_compra = %s", (chave(n),)).fetchone()[0]


def test_lista_sem_resposta_volta_na_rodada_seguinte_sem_a_espera_de_7_dias(con, pedir, tres_compras):
    # 19/12/2026, 20:39 a 21:02: metade dos pedidos ao portal falhou antes da resposta, e 18 compras ficaram presas por 7 dias
    lista_1 = URL_COMPRA.format(cnpj=CNPJ, ano=2026, seq=1) + "/arquivos"

    def sem_nome(url, maximo):
        if url == lista_1:
            raise urllib.error.URLError(socket.gaierror(-3, "Temporary failure in name resolution"))
        return tres_compras(url, maximo)

    r = leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=sem_nome, dormir=sem_espera, relogio=lambda: 0.0)
    assert r["listas_que_falharam"] == 1 and situacoes(con)[chave(1)] == "erro"
    assert lista_motivo(con, 1) == "o pedido falhou (URLError/gaierror: [Errno -3] Temporary failure in name resolution)"
    pendentes = pedir("documentos_da_compra.pendentes", {"limite": 10, "espera_dias": 7})
    assert [c["chave_compra"] for c in pendentes["compras"]] == [chave(1)]
    segunda = rodar(pedir, tres_compras)   # a espera vem da configuração (7 dias), e a lista agora responde
    assert segunda["pedidos"] == 3 and segunda["listas_que_falharam"] == 0
    assert situacoes(con)[chave(1)] == "citou" and lista_motivo(con, 1) is None
    assert rodar(pedir, tres_compras)["pedidos"] == 0


def test_a_lista_de_404_continua_esperando_e_a_gravada_antes_so_com_o_tipo_volta(con, pedir, tres_compras):
    # as 18 compras do ar têm o motivo antigo, "o pedido falhou (URLError)", sem a razão: elas também voltam sem a espera
    rodar(pedir, tres_compras)
    for n, motivo in ((1, "o pedido falhou (URLError)"), (2, "HTTP 404"), (3, "a lista nao e um JSON")):
        pedir("documentos_da_compra.gravar", {"chave_compra": chave(n), "atualizada_no_portal_em": "2026-12-01T10:00:00",
                                              "arquivos_na_lista": 0, "completa": True, "arquivos": [], "lista_falhou": motivo})
    assert set(situacoes(con).values()) == {"erro"}
    pendentes = pedir("documentos_da_compra.pendentes", {"limite": 10, "espera_dias": 7})
    assert [c["chave_compra"] for c in pendentes["compras"]] == [chave(1)] and pendentes["total_pendentes"] == 1
    assert pedir("documentos_da_compra.pendentes", {"limite": 10, "espera_dias": 0})["total_pendentes"] == 3
    assert leitor.MOTIVO_SEM_RESPOSTA == documentos_da_compra.MOTIVO_SEM_RESPOSTA


def test_arquivo_sem_resposta_guarda_a_razao_e_volta_na_rodada_seguinte(con, pedir, tres_compras):
    arquivo_2 = url_arquivo(CNPJ, 2026, 1, 2)

    def sem_tempo(url, maximo):
        if url == arquivo_2:
            raise urllib.error.URLError(TimeoutError("timed out"))
        return tres_compras(url, maximo)

    leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=sem_tempo, dormir=sem_espera, relogio=lambda: 0.0)
    motivo = con.execute("SELECT situacao, motivo FROM documento_da_compra WHERE chave_compra = %s AND sequencial_documento = 2",
                         (chave(1),)).fetchone()
    assert (motivo["situacao"], motivo["motivo"]) == ("falhou", "o pedido falhou (URLError/TimeoutError: timed out)")
    assert situacoes(con)[chave(1)] == "erro" and lista_motivo(con, 1) is None
    antes = len(tres_compras.arquivos_pedidos())
    rodar(pedir, tres_compras)
    assert tres_compras.arquivos_pedidos()[antes:] == [arquivo_2] and situacoes(con)[chave(1)] == "citou"


@pytest.mark.parametrize("erro, esperado", [
    (urllib.error.URLError(ConnectionRefusedError()), "o pedido falhou (URLError/ConnectionRefusedError)"),
    (TimeoutError("The read operation timed out"), "o pedido falhou (TimeoutError: The read operation timed out)"),
    (ConnectionResetError(104, "Connection reset by peer"), "o pedido falhou (ConnectionResetError: [Errno 104] Connection reset by peer)"),
    (urllib.error.URLError("sem\nrota"), "o pedido falhou (URLError: sem rota)"),
])
def test_o_motivo_sem_resposta_traz_o_tipo_e_a_razao_numa_linha(erro, esperado):
    assert leitor.motivo_sem_resposta(erro) == esperado


def test_a_razao_longa_e_cortada():
    motivo = leitor.motivo_sem_resposta(urllib.error.URLError("x" * 1000))
    assert motivo == "o pedido falhou (URLError: " + "x" * leitor.MAXIMO_DA_RAZAO + ")"
    assert len(motivo) <= 300   # cabe no MAXIMO_DO_MOTIVO do banco e no resultado da fila da leitura de imagem


def test_citacao_que_a_releitura_nao_acha_mais_sai_por_update_e_nao_aparece(con, pedir, tres_compras):
    rodar(pedir, tres_compras)
    assert len(pedir("documentos_da_compra.citacoes", {"item": 208})["citacoes"]) == 1
    pedir("documentos_da_compra.gravar", {"chave_compra": chave(1), "atualizada_no_portal_em": None, "arquivos_na_lista": 1, "completa": True,
                                          "arquivos": [{"sequencial_documento": 1, "situacao": "nao_citou", "referencias": []}]})
    assert pedir("documentos_da_compra.citacoes", {"item": 208})["citacoes"] == []
    assert pedir("documentos_da_compra.contar", {})["citacoes"] == 0
    assert con.execute("SELECT count(*) FROM referencia_ao_plano_na_compra WHERE NOT vigente").fetchone()[0] == 1   # a linha continua, marcada
    pedir("documentos_da_compra.gravar", {"chave_compra": chave(1), "atualizada_no_portal_em": None, "arquivos_na_lista": 1, "completa": True,
                                          "arquivos": [{"sequencial_documento": 1, "situacao": "citou", "referencias": [
                                              {"id_pca": PLANO, "ano_do_plano": 2026, "itens": [208], "linha": "ID do item no PCA: 208"}]}]})
    assert len(pedir("documentos_da_compra.citacoes", {"item": 208})["citacoes"]) == 1


# ---------- com o papel restrito da nuvem (SELECT, INSERT e UPDATE, sem DELETE) ----------

@pytest.fixture
def como_compras_app(con):
    """Troca a sessão do teste para um papel com os mesmos privilégios que a função de migração dá ao compras_app."""
    from contato.lambdas import compras_migracao

    papel = "teste_compras_app_" + db.agora_iso()[-14:-6].replace(":", "") + str(id(con) % 10000)
    compras_migracao.conceder(con, "senha-de-teste", papel)
    con.execute(f'SET ROLE "{papel}"')
    yield papel
    con.execute("RESET ROLE")
    con.execute(f'DROP OWNED BY "{papel}"')
    con.execute(f'DROP ROLE "{papel}"')


def test_o_papel_restrito_nao_tem_delete_e_a_gravacao_dos_documentos_funciona_com_ele(con, pedir, tres_compras, como_compras_app):
    import psycopg
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        con.execute("DELETE FROM referencia_ao_plano_na_compra")
    r = rodar(pedir, tres_compras)
    assert r["completo"] and r["compras_gravadas"] == 3
    assert rodar(pedir, tres_compras)["pedidos"] == 0
    pedir("documentos_da_compra.gravar", {"chave_compra": chave(1), "atualizada_no_portal_em": None, "arquivos_na_lista": 1, "completa": True,
                                          "arquivos": [{"sequencial_documento": 1, "situacao": "citou", "referencias": [
                                              {"id_pca": PLANO, "itens": [208], "linha": "x"}, {"id_pca": PLANO, "itens": [209], "linha": "y"}]}]})
    pedir("documentos_da_compra.gravar", {"chave_compra": chave(1), "atualizada_no_portal_em": None, "arquivos_na_lista": 1, "completa": True,
                                          "arquivos": [{"sequencial_documento": 1, "situacao": "citou", "referencias": [
                                              {"id_pca": PLANO, "itens": [208], "linha": "x"}]}]})
    assert [c["itens"] for c in pedir("documentos_da_compra.citacoes", {})["citacoes"]] == [[208]]
    pedir("documentos_da_compra.contar", {})
    pedir("documentos_da_compra.pendentes", {"limite": 5, "espera_dias": 7})
    pedir("documentos_da_compra.pendentes", {"limite": 5, "sem_termo_lidas_antes_de": "2026-12-24T10:00:00-03:00"})
    pedir("plano_anual.contar", {})
    # a regra nova da separação no que já estava separado (24/12/2026): as partes antigas vão para as substituídas com o mesmo papel
    con.execute("UPDATE parte_do_documento_da_compra SET versao_da_regra = '3', titulo = 'OUTRO' WHERE chave_compra = %s", (chave(1),))
    refeitas = pedir("partes_do_documento_da_compra.refazer", {})
    assert (refeitas["documentos"], refeitas["mudaram"], refeitas["faltam"]) == (2, 2, 0)


def test_o_papel_restrito_grava_o_plano_completa_a_linha_e_copia_contrato(con, pedir, como_compras_app):
    portal = Portal()
    primeira = compras_leitor.ler_plano(pedir, cliente_do_portal(portal), CLIENTE, HOJE, SEM_LIMITE, anos=[2026])["planos"][0]
    assert primeira["novos"] == 580
    con.execute("RESET ROLE")
    con.execute("UPDATE item_do_plano_anual SET grupo_contratacao_codigo = NULL")
    con.execute(f'SET ROLE "{como_compras_app}"')
    segunda = compras_leitor.ler_plano(pedir, cliente_do_portal(portal), CLIENTE, HOJE, SEM_LIMITE, anos=[2026])["planos"][0]
    assert segunda["completados"] > 0
    contrato = {"fonte": "tce_mg", "chave_origem": "1", "cnpj_orgao": CNPJ, "chave_compra": chave(1), "valor_final": 1.0}
    from contato import compras_contratos
    campos = {c: contrato.get(c) for c in compras_contratos.CAMPOS_LIDOS}
    assert compras_banco.executar(con, "contratos_do_cliente.gravar", {"contratos": [campos], "ligacoes": []})["contratos_novos"] == 1
    assert compras_banco.executar(con, "contratos_do_cliente.contar", {})["com_chave_da_compra"] == 1


# ---------- o urllib de verdade, contra um servidor local ----------

URLOPEN_DE_VERDADE = urllib.request.urlopen


@pytest.fixture
def servidor_local(monkeypatch):
    import http.server
    import threading

    monkeypatch.setattr(urllib.request, "urlopen", URLOPEN_DE_VERDADE)
    pedidos: list[str] = []

    class Manejador(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def do_GET(self):
            pedidos.append(self.path)
            if self.path == "/ok":
                corpo = b"abc"
                self.send_response(200)
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)
            elif self.path == "/declarado":
                self.send_response(200)
                self.send_header("Content-Length", str(leitor.MAXIMO_DO_ARQUIVO_BYTES + 1))
                self.end_headers()
            elif self.path == "/sem-tamanho":
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"x" * 500)
            elif self.path == "/a%C3%A7%C3%A3o/edital%20n%C2%BA1.pdf":
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")
            else:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()

        def log_message(self, *a):
            pass

    servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
    fio = threading.Thread(target=servidor.serve_forever, daemon=True)
    fio.start()
    yield f"http://127.0.0.1:{servidor.server_address[1]}", pedidos
    servidor.shutdown()
    servidor.server_close()
    fio.join(5)


def test_a_busca_de_verdade_cobre_200_404_tamanho_declarado_corpo_sem_tamanho_e_caminho_com_acento(servidor_local):
    base, pedidos = servidor_local
    assert leitor.buscar_do_portal(base + "/ok", 100) == (200, b"abc", False)
    assert leitor.buscar_do_portal(base + "/nao-existe", 100) == (404, b"", False)
    assert leitor.buscar_do_portal(base + "/declarado", leitor.MAXIMO_DO_ARQUIVO_BYTES) == (200, b"", True)
    codigo, corpo, grande = leitor.buscar_do_portal(base + "/sem-tamanho", 100)
    assert (codigo, len(corpo), grande) == (200, 100, True)
    assert leitor.buscar_do_portal(base + "/ação/edital nº1.pdf", 100) == (200, b"ok", False)
    assert pedidos[-1] == "/a%C3%A7%C3%A3o/edital%20n%C2%BA1.pdf"


# ---------- só compra de órgão incluído é lida (19/12/2026) ----------

TRANSCON = "08435854000102"   # em excecao desde a migração 0026
EM_DUVIDA = "03389126000198"  # um dos três órgãos em duvida da migração 0012


def compra_de(con, cnpj: str, n: int) -> str:
    chave_de_outro = f"{cnpj}-1-{n:06d}/2026"
    agora = db.agora_iso()
    with db.escrever(con):
        con.execute(
            "INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, ano_da_compra, numero_da_compra, modalidade_nome, objeto, "
            "atualizada_no_portal_em, lido_em, atualizado_em) VALUES (%s, %s, 2026, %s, 'Pregão - Eletrônico', 'AQUISICAO DE CAFE', "
            "'2026-12-01T10:00:00', %s, %s)", (chave_de_outro, cnpj, f"{n}/2026", agora, agora))
    return chave_de_outro


def test_a_fila_pula_sem_apagar_a_compra_de_orgao_em_excecao_ou_em_duvida(con, pedir):
    compra(con, 1)
    da_transcon, da_duvida = compra_de(con, TRANSCON, 1), compra_de(con, EM_DUVIDA, 1)
    fila = pedir("documentos_da_compra.pendentes", {"limite": 50})
    assert [c["chave_compra"] for c in fila["compras"]] == [chave(1)] and fila["total_pendentes"] == 1
    assert fila["puladas_fora_da_lista"] == {"duvida": 1, "excecao": 1}
    so_da_transcon = pedir("documentos_da_compra.pendentes", {"limite": 50, "cnpj": TRANSCON})
    assert so_da_transcon["compras"] == [] and so_da_transcon["puladas_fora_da_lista"] == {"excecao": 1}
    assert con.execute("SELECT count(*) FROM compra_publicada_do_orgao WHERE chave_origem IN (%s, %s)", (da_transcon, da_duvida)).fetchone()[0] == 2


def test_a_rodada_le_a_compra_do_orgao_incluido_como_antes_e_nao_pede_nada_da_que_ficou_de_fora(con, pedir, tres_compras):
    da_transcon, da_duvida = compra_de(con, TRANSCON, 1), compra_de(con, EM_DUVIDA, 1)
    r = rodar(pedir, tres_compras)
    assert r["completo"] and r["compras_gravadas"] == 3 and r["puladas_fora_da_lista"] == {"duvida": 1, "excecao": 1}
    assert situacoes(con) == {chave(1): "citou", chave(2): "nao_citou", chave(3): "sem_arquivo"}
    assert not any(TRANSCON in u or EM_DUVIDA in u for u in tres_compras.urls)
    assert all(k not in situacoes(con) for k in (da_transcon, da_duvida))


def test_a_compra_volta_para_a_fila_quando_uma_pessoa_inclui_o_orgao(con, pedir):
    da_duvida = compra_de(con, EM_DUVIDA, 1)
    assert pedir("documentos_da_compra.pendentes", {"limite": 50})["compras"] == []
    pedir("orgaos_do_cliente.decidir", {"cnpj": EM_DUVIDA, "situacao": "incluido", "dia": "2026-12-19",
                                       "motivo": "a compra passa pela secretaria de compras"})
    fila = pedir("documentos_da_compra.pendentes", {"limite": 50})
    assert [c["chave_compra"] for c in fila["compras"]] == [da_duvida] and fila["puladas_fora_da_lista"] == {}


def test_lista_vazia_do_portal_http_204_vira_sem_arquivo_e_so_volta_quando_o_portal_atualiza(con, pedir, tres_compras):
    # 20/12/2026 16:02: a compra 000211 recebeu HTTP 204 (ainda sem arquivo publicado) e ficou em erro, com espera de 7 dias
    tres_compras.respostas[URL_COMPRA.format(cnpj=CNPJ, ano=2026, seq=1) + "/arquivos"] = (204, b"")
    r = rodar(pedir, tres_compras)
    assert r["listas_que_falharam"] == 0 and r["compras_gravadas"] == 3
    assert situacoes(con)[chave(1)] == "sem_arquivo" and lista_motivo(con, 1) is None
    antes = len(tres_compras.urls)
    assert rodar(pedir, tres_compras, espera_da_lista_dias=0)["pedidos"] == 0 and len(tres_compras.urls) == antes


def test_erro_de_verdade_na_lista_continua_erro_e_500_continua_parando_a_leitura(con, pedir, tres_compras):
    tres_compras.lista(1, codigo=404)
    tres_compras.respostas[URL_COMPRA.format(cnpj=CNPJ, ano=2026, seq=2) + "/arquivos"] = (500, b"")
    with pytest.raises(leitor.FonteRecusou):
        rodar(pedir, tres_compras)
    assert situacoes(con) == {chave(1): "erro", chave(2): "erro"}
    assert (lista_motivo(con, 1), lista_motivo(con, 2)) == ("HTTP 404", "HTTP 500 ao pedir a lista de arquivos")


def test_lista_com_200_que_nao_e_json_continua_erro(con, pedir, tres_compras):
    tres_compras.respostas[URL_COMPRA.format(cnpj=CNPJ, ano=2026, seq=1) + "/arquivos"] = (200, b"nao e json")
    r = rodar(pedir, tres_compras)
    assert r["listas_que_falharam"] == 1 and situacoes(con)[chave(1)] == "erro"
    assert lista_motivo(con, 1) == "a lista nao e um JSON"


# ---------- a carga das compras de 2024 e 2025 (Decisões 134 e 167) ----------

def test_a_carga_vem_depois_das_novas_e_a_revogada_anulada_ou_suspensa_de_antes_de_2026_fica_de_fora(con, pedir):
    def poe(n, publicada, situacao="Divulgada no PNCP"):
        compra(con, n)
        with db.escrever(con):
            con.execute("UPDATE compra_publicada_do_orgao SET publicada_em = %s, situacao = %s WHERE chave_origem = %s", (publicada, situacao, chave(n)))

    def fila(**extra):
        r = pedir("documentos_da_compra.pendentes", {"limite": 50, **extra})
        return [int(c["chave_compra"].split("-")[2][:6]) for c in r["compras"]], r

    poe(1, "2024-01-08T10:00:00")
    poe(2, "2025-12-31T23:59:59")
    for n, situacao in ((3, "Revogada"), (4, "Anulada"), (5, "Suspensa")):
        poe(n, "2025-06-01T10:00:00", situacao)
    poe(6, "2026-01-01T00:00:00")
    poe(7, "2026-03-01T10:00:00", "Revogada")   # a de 2026 segue como era
    poe(8, None)
    ordem, r = fila()
    assert ordem == [6, 7, 8, 1, 2] and r["total_pendentes"] == 5
    assert (r["da_carga"], r["da_carga_fora_pela_situacao"]) == (2, 3)
    ordem, r = fila(com_carga=False)
    assert ordem == [6, 7, 8] and r["total_pendentes"] == 3 and r["da_carga"] == 2
    poe(5, "2025-06-01T10:00:00")               # a suspensa que volta a valer entra sozinha
    assert fila()[0] == [6, 7, 8, 1, 2, 5]

    def grava(n, motivo=None):
        pedir("documentos_da_compra.gravar", {"chave_compra": chave(n), "atualizada_no_portal_em": "2026-12-01T10:00:00", "arquivos_na_lista": 0,
                                              "completa": True, "arquivos": [], **({"lista_falhou": motivo} if motivo else {})})

    grava(1)
    grava(2, "o pedido falhou (TimeoutError)")   # o portal não respondeu: ainda falta
    assert fila()[1]["da_carga"] == 2
    grava(2, "HTTP 404")
    grava(5)
    assert fila()[1]["da_carga"] == 0             # acabou: a rodada seguinte volta aos 45 minutos
    with pytest.raises(compras_banco.EventoInvalido):
        pedir("documentos_da_compra.pendentes", {"com_carga": "nao"})


# ---------- a lista pedida de novo das compras sem termo (24/12/2026) ----------

LIDA = "2001-01-01T00:40:00-03:00"          # a leitura de antes de o leitor olhar o título
ANTES_DE = "2001-01-02T10:00:00-03:00"      # o instante que o disparo à mão manda


def ja_lida(con, n: int, *partes: tuple[str, str]) -> None:
    """A compra n com o edital lido em LIDA, o texto dele guardado e as partes dadas (tipo, separação), uma por página."""
    from contato import partes_no_banco
    compra(con, n)
    documentos_da_compra.gravar(con, chave_compra=chave(n), atualizada_no_portal_em="2026-12-01T10:00:00", arquivos_na_lista=1, completa=True,
                                arquivos=[{"sequencial_documento": 1, "tipo_id": 2, "tipo_nome": "Edital", "titulo": "arquivo1.pdf", "situacao": "nao_citou"}])
    with db.escrever(con):
        con.execute("INSERT INTO texto_do_documento_da_compra (chave_compra, sequencial_documento, texto, caracteres, gravado_em) VALUES (%s, 1, %s, %s, %s)",
                    (chave(n), "texto do edital", len("texto do edital"), LIDA))
    partes_no_banco.gravar(con, chave_compra=chave(n), documentos=[{"sequencial_documento": 1, "versao_da_regra": "4", "partes": [
        {"tipo": tipo, "pagina_inicial": i, "pagina_final": i, "titulo": None, "separacao": separacao, "motivo": "x" if separacao == "duvidosa" else None,
         "texto": "x"} for i, (tipo, separacao) in enumerate(partes, 1)]}])
    with db.escrever(con):
        con.execute("UPDATE leitura_de_documentos_da_compra SET lista_lida_em = %s WHERE chave_compra = %s", (LIDA, chave(n)))


def test_a_compra_sem_termo_volta_uma_vez_e_no_fim_da_fila_so_quando_o_pedido_traz_o_instante(con, pedir):
    ja_lida(con, 1, ("edital", "segura"), ("termo_de_referencia", "segura"))
    ja_lida(con, 2, ("edital", "segura"), ("termo_de_referencia", "duvidosa"))
    ja_lida(con, 3, ("edital", "segura"))
    compra(con, 4)                                       # a compra nova, que ninguém leu
    outra = compra_de(con, TRANSCON, 5)                  # de órgão que não é da lista

    def fila(**extra):
        r = pedir("documentos_da_compra.pendentes", {"limite": 50, **extra})
        assert r["total_pendentes"] == len(r["compras"]) and outra not in [c["chave_compra"] for c in r["compras"]]
        return [int(c["chave_compra"].split("-")[2][:6]) for c in r["compras"]]

    assert fila() == [4]                                 # a rodada das 00:30 não manda o campo, e nada muda para ela
    assert fila(sem_termo_lidas_antes_de=None) == [4]
    assert fila(sem_termo_lidas_antes_de="2000-12-31T00:00:00-03:00") == [4]
    assert fila(sem_termo_lidas_antes_de=ANTES_DE) == [4, 2, 3]
    assert fila(sem_termo_lidas_antes_de="2001-01-01T03:40:00+00:00") == [4]        # a mesma hora em outro fuso: 00:40 não é antes de 00:40
    assert fila(sem_termo_lidas_antes_de="2001-01-01T03:41:00+00:00") == [4, 2, 3]
    # a compra que volta traz o que já foi lido, para o leitor só baixar o que é novo
    r = pedir("documentos_da_compra.pendentes", {"limite": 2, "sem_termo_lidas_antes_de": ANTES_DE})
    assert r["total_pendentes"] == 3 and r["compras"][1] == {"chave_compra": chave(2), "atualizada_no_portal_em": "2026-12-01T10:00:00",
                                                             "arquivos_lidos": r["compras"][1]["arquivos_lidos"]}
    assert [a["sequencial_documento"] for a in r["compras"][1]["arquivos_lidos"]] == [1]
    # a leitura nova passa do instante, com ou sem termo achado, e a compra não volta outra vez
    pedir("documentos_da_compra.gravar", {"chave_compra": chave(3), "atualizada_no_portal_em": "2026-12-01T10:00:00", "arquivos_na_lista": 1,
                                          "completa": True, "arquivos": []})
    assert fila(sem_termo_lidas_antes_de=ANTES_DE) == [4, 2]


def test_a_leitura_a_mao_acha_o_termo_que_faltava_sem_baixar_de_novo_o_que_ja_foi_lido(con, pedir, tmp_path):
    from contato import leitor_da_noite
    ja_lida(con, 1, ("edital", "segura"))
    ja_lida(con, 2, ("edital", "segura"), ("termo_de_referencia", "segura"))
    portal = PortalDeDocumentos()
    portal.lista(1, arquivo(1), com_titulo(2, 16, "TERMO_DE_REFER_NCIA_Aud._CAF_VS.03.pdf"), com_titulo(3, 16, "MOP.rar"))
    portal.corpo(1, 2, pdf_de_teste(mentira.arquivo(mentira.termo("TERMO DE REFERÊNCIA")).replace("canecas", "café"), tmp_path / "termo.pdf").read_bytes())

    def noite():
        r = leitor_da_noite.rodar(pedir, CLIENTE, buscar=portal, dormir=sem_espera, relogio=lambda: 0.0, com_imagem=False, sem_termo_antes_de=ANTES_DE)
        return r["arquivos"]

    r = noite()
    assert portal.urls == [URL_COMPRA.format(cnpj=CNPJ, ano=2026, seq=1) + "/arquivos", url_arquivo(CNPJ, 2026, 1, 2)]
    assert (r["pendentes_no_inicio"], r["compras_lidas"], r["textos_gravados"], r["falhas"]) == (1, 1, 1, 0)
    partes = con.execute("SELECT sequencial_documento, tipo, separacao FROM parte_do_documento_da_compra WHERE chave_compra = %s AND vigente ORDER BY 1",
                         (chave(1),)).fetchall()
    assert [tuple(p) for p in partes] == [(1, "edital", "segura"), (2, "termo_de_referencia", "segura")]
    antes = list(portal.urls)
    assert noite()["pendentes_no_inicio"] == 0 and portal.urls == antes      # o segundo disparo com o mesmo instante não pede nada


# ---------- a compra que o portal recusa sempre não segura a fila (25/12/2026) ----------

def endereco_da_lista(n: int) -> str:
    return URL_COMPRA.format(cnpj=CNPJ, ano=2026, seq=n) + "/arquivos"


@pytest.fixture
def noite(pedir):
    """Uma rodada do leitor da noite, sem a leitura de imagem. Devolve o que ela contou e os endereços que ela pediu ao portal."""
    from contato import leitor_da_noite

    def _noite(portal, **extra):
        antes = len(portal.urls)
        r = leitor_da_noite.rodar(extra.pop("pedir", pedir), CLIENTE, buscar=portal, dormir=sem_espera, relogio=lambda: 0.0, com_imagem=False, **extra)
        return r, portal.urls[antes:]
    return _noite


def na_fila(pedir, **extra) -> list[str]:
    return [c["chave_compra"] for c in pedir("documentos_da_compra.pendentes", {"limite": 50, **extra})["compras"]]


def na_lista(pedir) -> list[tuple[str, str]]:
    """A lista visível: o item e a marca sem a hora."""
    return [(i["chave_do_item"], re.sub(r", a última em \S+: ", ": ", i["marca"])) for i in pedir("recusas_do_portal.lista", {})["itens"]]


def test_a_compra_recusada_em_tres_rodadas_vai_para_a_lista_visivel_e_a_fila_segue(con, pedir, tres_compras, noite):
    tres_compras.lista(1, codigo=500)
    r, pedidos = noite(tres_compras)
    assert r["recusa"] and r["arquivos"]["parou_por"] == "recusa" and pedidos == [endereco_da_lista(1)] and na_lista(pedir) == []
    assert na_fila(pedir) == [chave(2), chave(3)]                       # ela só volta na noite seguinte, e por último
    passam_os_dias(con)
    assert na_fila(pedir) == [chave(2), chave(3), chave(1)]
    r, pedidos = noite(tres_compras)
    assert pedidos == [endereco_da_lista(2), url_arquivo(CNPJ, 2026, 2, 1), endereco_da_lista(3), endereco_da_lista(1)]
    assert not r["recusa"] and (r["arquivos"]["parou_por"], r["arquivos"]["compras_lidas"]) == ("fila_vazia", 2)
    assert list(r["arquivos"]["entraram_na_lista"]) == [chave(1)] and na_lista(pedir) == [(chave(1), "o portal recusou 2 vezes: HTTP 500 ao pedir a lista de arquivos")]
    # na terceira noite ela descansa, e com 7 dias volta sozinha
    passam_os_dias(con)
    assert noite(tres_compras)[1] == [] and na_fila(pedir) == []
    passam_os_dias(con, 7)
    assert na_fila(pedir) == [chave(1)]
    r, pedidos = noite(tres_compras)
    assert pedidos == [endereco_da_lista(1)] and not r["recusa"] and na_lista(pedir)[0][1].startswith("o portal recusou 3 vezes: ")


def test_o_primeiro_arquivo_recusado_em_tres_rodadas_nao_esconde_os_outros_da_compra(con, pedir, noite, tmp_path):
    """O caso da conferência de 25/12/2026: com o arquivo 1 recusado, o 2 e o 3 nunca eram pedidos."""
    for n in (1, 2):
        compra(con, n)
    portal = PortalDeDocumentos()
    portal.lista(1, arquivo(1), arquivo(2, 4, "Termo de Referência"), arquivo(3, 7, "ETP"))
    portal.corpo(1, 1, b"", codigo=500)
    portal.corpo(1, 2, edital(tmp_path, 208, "termo"))
    portal.corpo(1, 3, edital(tmp_path, None, "etp"))
    portal.lista(2)
    r, pedidos = noite(portal)
    assert r["recusa"] and pedidos == [endereco_da_lista(1), url_arquivo(CNPJ, 2026, 1, 1)]
    passam_os_dias(con)
    r, pedidos = noite(portal)
    assert pedidos == [endereco_da_lista(2), endereco_da_lista(1)] + [url_arquivo(CNPJ, 2026, 1, seq) for seq in (2, 3, 1)]
    assert not r["recusa"] and list(r["arquivos"]["entraram_na_lista"]) == [f"{chave(1)}#1"]
    documentos = con.execute("SELECT sequencial_documento, situacao, motivo FROM documento_da_compra WHERE chave_compra = %s ORDER BY 1", (chave(1),)).fetchall()
    assert [tuple(d) for d in documentos] == [(1, "falhou", "o portal recusou: HTTP 500 ao pedir o arquivo 1 da compra"), (2, "citou", None), (3, "nao_citou", None)]
    assert na_lista(pedir) == [(f"{chave(1)}#1", "o portal recusou 2 vezes: HTTP 500 ao pedir o arquivo 1 da compra")]
    passam_os_dias(con)
    assert noite(portal)[1] == []
    # 7 dias depois só a lista e o arquivo que falta são pedidos, e o arquivo entregue sai da lista
    passam_os_dias(con, 7)
    portal.corpo(1, 1, edital(tmp_path, None, "edital"))
    assert noite(portal)[1] == [endereco_da_lista(1), url_arquivo(CNPJ, 2026, 1, 1)] and na_lista(pedir) == [] and situacoes(con)[chave(1)] == "citou"


@pytest.mark.parametrize("codigo", [500, 404])
def test_o_arquivo_que_falhou_e_o_orgao_tirou_da_lista_nao_segura_a_compra_em_erro(con, pedir, noite, tmp_path, codigo):
    """Conferência de 26/12/2026: a compra ficava em erro para sempre e era pedida toda noite, sem nada para ler."""
    compra(con, 1)
    portal = PortalDeDocumentos()
    portal.lista(1, arquivo(1), arquivo(2, 4, "Termo de Referência"))
    portal.corpo(1, 1, edital(tmp_path, 208, "edital"))
    portal.corpo(1, 2, b"", codigo=codigo)
    for _ in range(3):
        noite(portal)
        passam_os_dias(con)
    assert situacoes(con)[chave(1)] == "erro"                            # com o arquivo ainda na lista, ela continua em erro
    portal.lista(1, arquivo(1))
    compra(con, 1, atualizada="2026-12-26T10:00:00")
    assert noite(portal)[1] == [endereco_da_lista(1)] and situacoes(con)[chave(1)] == "citou" and na_lista(pedir) == []
    passam_os_dias(con)
    assert noite(portal)[1] == [] and na_fila(pedir) == []               # e não é pedida de novo
    linhas = con.execute("SELECT sequencial_documento, situacao FROM documento_da_compra WHERE chave_compra = %s ORDER BY 1", (chave(1),)).fetchall()
    assert [tuple(l) for l in linhas] == [(1, "citou"), (2, "falhou")]   # o que o banco guardou do arquivo tirado fica


@pytest.mark.parametrize("na_lista", ["1", ["1"], [True], {"1": 1}])
def test_na_lista_fora_do_formato_e_recusado(con, na_lista):
    compra(con, 1)
    with pytest.raises(EventoInvalido, match="na_lista"):
        compras_banco.executar(con, "documentos_da_compra.gravar", {"chave_compra": chave(1), "atualizada_no_portal_em": None, "arquivos_na_lista": 0,
                                                                    "completa": True, "arquivos": [], "na_lista": na_lista})


def test_a_compra_da_lista_volta_antes_quando_o_portal_a_atualiza_e_a_leitura_boa_tira_a_marca(con, pedir, tres_compras, noite):
    tres_compras.lista(1, codigo=503)
    noite(tres_compras)
    passam_os_dias(con)
    noite(tres_compras)
    assert na_fila(pedir) == [] and len(na_lista(pedir)) == 1
    compra(con, 1, atualizada="2026-12-20T09:00:00")
    tres_compras.lista(1, arquivo(1), arquivo(2, 4, "Termo de Referência"))
    r, pedidos = noite(tres_compras)
    assert len(pedidos) == 3 and r["arquivos"]["entraram_na_lista"] == {}
    assert situacoes(con)[chave(1)] == "citou" and lista_motivo(con, 1) is None and na_lista(pedir) == []


def test_o_arquivo_recusado_nao_apaga_o_que_a_compra_ja_tinha(con, pedir, tres_compras, noite):
    noite(tres_compras)
    compra(con, 1, atualizada="2026-12-20T09:00:00")
    tres_compras.lista(1, arquivo(1), arquivo(2, 4, "Termo de Referência"), arquivo(5, 7, "ETP"))
    tres_compras.corpo(1, 5, b"", codigo=403)
    assert noite(tres_compras)[0]["recusa"]
    passam_os_dias(con)
    assert not noite(tres_compras)[0]["recusa"] and na_lista(pedir) == [(f"{chave(1)}#5", "o portal recusou 2 vezes: HTTP 403 ao pedir o arquivo 5 da compra")]
    documentos = con.execute("SELECT sequencial_documento, situacao FROM documento_da_compra WHERE chave_compra = %s ORDER BY 1", (chave(1),)).fetchall()
    assert [tuple(d) for d in documentos] == [(1, "citou"), (2, "nao_citou"), (5, "falhou")]
    assert [c["chave_compra"] for c in pedir("documentos_da_compra.citacoes", {"item": 208})["citacoes"]] == [chave(1)]
    # o órgão tira o arquivo da compra: a marca dele sai junto, e a lista não fica com um arquivo que não existe mais
    compra(con, 1, atualizada="2026-12-21T09:00:00")
    tres_compras.lista(1, arquivo(1), arquivo(2, 4, "Termo de Referência"))
    noite(tres_compras)
    assert na_lista(pedir) == [] and pedir("recusas_do_portal.ler", {"fila": "documentos_da_compra"})["marcas"] == {}


@pytest.mark.parametrize("resposta", [(429, b""), (200, b"<!DOCTYPE html><html><script src='https://exemplo/g-recaptcha'></script></html>")])
def test_a_recusa_que_fala_do_robo_para_sempre_a_rodada_mas_nao_segura_as_seguintes(con, pedir, tres_compras, noite, resposta):
    tres_compras.respostas[endereco_da_lista(1)] = resposta
    assert noite(tres_compras)[0]["recusa"]
    passam_os_dias(con)
    r, pedidos = noite(tres_compras)
    assert r["recusa"] and r["arquivos"]["parou_por"] == "recusa" and pedidos[-1] == endereco_da_lista(1) and endereco_da_lista(3) in pedidos
    assert len(na_lista(pedir)) == 1
    passam_os_dias(con)
    r, pedidos = noite(tres_compras)
    assert not r["recusa"] and pedidos == []


def test_o_portal_fora_do_ar_por_tres_noites_nao_tira_nenhuma_compra_da_fila(con, pedir, tres_compras, noite):
    """O portal recusa todas. A rodada não insiste compra por compra, e quando ele volta todas são lidas."""
    boas = dict(tres_compras.respostas)
    for n in (1, 2, 3):
        tres_compras.lista(n, codigo=502)
    for n in (1, 2, 3):
        assert noite(tres_compras)[1] == [endereco_da_lista(n)]          # a que nunca foi recusada vem antes, e a primeira recusa dela para a rodada
        passam_os_dias(con)
    r, pedidos = noite(tres_compras)
    assert pedidos == [endereco_da_lista(1), endereco_da_lista(2)] and r["recusa"]      # duas seguidas, e só a primeira conta
    assert [item for item, _ in na_lista(pedir)] == [chave(1)]
    tres_compras.respostas = boas
    passam_os_dias(con, 7)
    noite(tres_compras)
    assert situacoes(con) == {chave(1): "citou", chave(2): "nao_citou", chave(3): "sem_arquivo"} and na_lista(pedir) == []


def test_o_disparo_a_mao_nao_para_sempre_na_compra_que_o_portal_recusa(con, pedir, noite):
    """O caso da conferência de 24/12/2026: toda repetição do disparo com o mesmo instante parava na mesma compra."""
    for n in (1, 2, 3):
        ja_lida(con, n, ("edital", "segura"))
    portal = PortalDeDocumentos()
    portal.lista(1, codigo=500)
    portal.lista(2, arquivo(1))
    portal.lista(3, arquivo(1))
    r, pedidos = noite(portal, sem_termo_antes_de=ANTES_DE)
    assert r["recusa"] and pedidos == [endereco_da_lista(1)]
    # a repetição do mesmo dia já lê as outras
    r, pedidos = noite(portal, sem_termo_antes_de=ANTES_DE)
    assert not r["recusa"] and pedidos == [endereco_da_lista(2), endereco_da_lista(3)]
    passam_os_dias(con)
    assert noite(portal, sem_termo_antes_de=ANTES_DE)[1] == [endereco_da_lista(1)] and len(na_lista(pedir)) == 1
    assert noite(portal, sem_termo_antes_de=ANTES_DE)[1] == []
    assert len(con.execute("SELECT 1 FROM parte_do_documento_da_compra WHERE chave_compra = %s AND vigente", (chave(1),)).fetchall()) == 1


@pytest.mark.parametrize("op", ["recusas_do_portal.guardar", "documentos_da_compra.gravar"])
@pytest.mark.parametrize("no_arquivo", [False, True])
def test_a_falha_do_banco_nao_esconde_a_recusa(con, pedir, tres_compras, noite, op, no_arquivo):
    """A rodada para na recusa mesmo quando o banco não guarda nada dela: o robô não pede a compra seguinte."""
    def banco_que_falha(pedida, argumentos):
        if pedida == op:
            raise RuntimeError("EventoInvalido: operacao desconhecida")
        return pedir(pedida, argumentos)

    if no_arquivo:
        tres_compras.corpo(1, 1, b"", codigo=429)
    else:
        tres_compras.lista(1, codigo=429)
    r, pedidos = noite(tres_compras, pedir=banco_que_falha)
    assert r["recusa"] and pedidos == [endereco_da_lista(1), url_arquivo(CNPJ, 2026, 1, 1)][:1 + no_arquivo]


# a carga das compras antigas para de 1 a 4 de janeiro, e o teste que a exercita não pode depender do dia em que roda
FORA_DA_PAUSA = dt.datetime(2026, 12, 30, 0, 31, tzinfo=ZoneInfo("America/Sao_Paulo"))


def test_a_compra_da_carga_recusada_uma_vez_ainda_falta_e_a_da_lista_nao_segura_a_carga(con, pedir, noite):
    compra(con, 1)
    with db.escrever(con):
        con.execute("UPDATE compra_publicada_do_orgao SET publicada_em = '2025-03-01T10:00:00' WHERE chave_origem = %s", (chave(1),))
    portal = PortalDeDocumentos()
    portal.lista(1, codigo=500)

    def falta() -> int:
        return pedir("documentos_da_compra.pendentes", {})["da_carga"]

    noite(portal, agora=FORA_DA_PAUSA)
    passam_os_dias(con)
    assert falta() == 1                              # a noite seguinte ainda tem o teto da carga
    noite(portal, agora=FORA_DA_PAUSA)
    assert falta() == 0 and len(na_lista(pedir)) == 1
    passam_os_dias(con, 7)
    assert falta() == 1


@pytest.mark.parametrize("dia", [1, 2, 3, 4])
def test_de_1_a_4_de_janeiro_a_compra_da_carga_nao_e_pedida_ao_portal_e_no_dia_5_ela_volta(con, pedir, noite, dia):
    """A pausa da carga (contato/leitor_da_noite.py, DIAS_SEM_CARGA), com o banco de verdade: a compra antiga continua contada como falta, e nada é pedido dela."""
    compra(con, 1)
    with db.escrever(con):
        con.execute("UPDATE compra_publicada_do_orgao SET publicada_em = '2025-03-01T10:00:00' WHERE chave_origem = %s", (chave(1),))
    portal = PortalDeDocumentos()
    portal.lista(1, codigo=500)
    r, pedidos = noite(portal, agora=FORA_DA_PAUSA.replace(year=2027, month=1, day=dia))
    assert r["carga"]["pausada"] is True and pedidos == [] and na_lista(pedir) == []
    assert pedir("documentos_da_compra.pendentes", {})["da_carga"] == 1
    r, pedidos = noite(portal, agora=FORA_DA_PAUSA.replace(year=2027, month=1, day=5))
    assert r["carga"]["pausada"] is False and pedidos == [endereco_da_lista(1)]
