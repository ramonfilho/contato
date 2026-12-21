"""A leitura de antemão das compras de outros órgãos, na rodada da noite (Decisão 66, a metade da noite, 21/12/2026).

O que se prova: 1- a fila no banco (contato/fila_da_leitura_de_antemao.py, migração 0036): de onde saem os textos de objeto, o lugar de
cada compra como a tela numera e a ordem de leitura (pedido do dia, as 3 primeiras, as 15, e por último a que já tem texto do navegador).
2- o robô (contato/leitura_de_antemao.py): lê o edital, grava o texto pelo contrato do texto de fora, anota os segundos, para no primeiro
429 sem anotar nada, não chama serviço nenhum para o PDF escaneado, respeita o tempo e retoma na noite seguinte. 3- o que falta no ar não
vira erro: sem as operações do texto de fora (PR 234) ele só busca, sem a tabela dos pedidos ele segue, sem a busca da captação ele lê o
que já está na fila. 4- a etapa 4 do leitor da noite só roda depois do que é de Contagem e nunca depois de uma recusa do portal.

O banco é o Postgres de teste e a função do banco é a de verdade (compras_banco.executar, com a mesma recusa de operação fora da lista
que a Lambda dá). O portal e a captação são de mentira. As duas operações texto_de_fora.* ainda não existem na main: aqui elas são um
dublê com as regras da tabela texto_da_compra_de_fora do contrato (versão 1). Nenhum teste abre a internet nem a AWS."""
from __future__ import annotations

import datetime as dt
import json
import re
import tomllib
import urllib.request
from pathlib import Path

import pytest

from contato import db, documentos_da_compra, partes_no_banco
from contato import documentos_da_compra_leitor as leitor
from contato import fila_da_leitura_de_antemao as fila
from contato import leitor_da_noite as noite
from contato import leitura_de_antemao as antemao
from contato import leitura_de_imagem as li
from contato.compras_leitor import FUSO_DE_BRASILIA, LeitorFalhou, Prazo
from contato.fontes.pncp_assinatura import URL_COMPRA, url_arquivo
from contato.lambdas import EventoInvalido, compras_banco, falha, operacao
from tests.pdf_apoio import pdf_de_teste
from tests.test_documentos_da_compra import CNPJ, PLANO, arquivo, compra

RAIZ = Path(__file__).resolve().parents[1]
MINAS, OUTRO_ESTADO, FEDERAL = "17000000000100", "46000000000100", "00394000000100"
CFG = antemao.configuracao(None)
SEM_LIMITE = 10 ** 9
LINHAS_DO_EDITAL = (
    "EDITAL DE PREGAO ELETRONICO 12/2025",
    "Objeto: aquisicao de cafe torrado e moido para as unidades da rede municipal de ensino",
    "O prazo de entrega e de trinta dias corridos, contados da ordem de fornecimento da secretaria",
    "A proposta deve conter a descricao, o preco unitario e o preco total de cada item do termo de referencia",
    "O pagamento sera feito em ate trinta dias depois da entrega e da conferencia da nota fiscal",
)


def de_fora(n: int, cnpj: str = MINAS, ano: int = 2025) -> str:
    return f"{cnpj}-1-{n:06d}/{ano}"


def parecida(chave: str | None, cnpj: str = MINAS, grupo: str = "minas") -> dict:
    """Uma compra como compras_parecidas.buscar devolve. Sem chave, é o contrato do TCE-MG, que não tem arquivo no portal federal."""
    baixar = None
    if chave:
        achou = re.fullmatch(r"(\d{14})-1-(\d{6})/(\d{4})", chave)
        cnpj = achou.group(1)
        baixar = {"compra": {"chave": chave, "cnpj": cnpj, "ano": int(achou.group(3)), "sequencial": int(achou.group(2))}, "contrato": None}
    return {"chave_origem": chave or "tce-mg:1", "grupo": grupo, "semelhanca": 0.5, "objeto": "AQUISICAO DE CAFE", "cnpj_orgao": cnpj,
            "baixar": baixar}


class Relogio:
    def __init__(self) -> None:
        self.agora = 0.0
        self.esperas: list[float] = []

    def __call__(self) -> float:
        return self.agora

    def dormir(self, segundos: float) -> None:
        self.esperas.append(segundos)
        self.agora += segundos


class Portal:
    """O portal de mentira: url -> (codigo, corpo). O que não está no dicionário é 404. Cada pedido gasta `demora` segundos do relógio."""

    def __init__(self, relogio: Relogio | None = None, demora: float = 2.0) -> None:
        self.respostas: dict[str, tuple[int, bytes]] = {}
        self.urls: list[str] = []
        self.relogio, self.demora = relogio, demora

    @staticmethod
    def _partes(chave: str) -> tuple[str, int, int]:
        achou = re.fullmatch(r"(\d{14})-1-(\d{6})/(\d{4})", chave)
        return achou.group(1), int(achou.group(3)), int(achou.group(2))

    def lista(self, chave: str, *arquivos: dict, codigo: int = 200) -> None:
        cnpj, ano, seq = self._partes(chave)
        self.respostas[URL_COMPRA.format(cnpj=cnpj, ano=ano, seq=seq) + "/arquivos"] = (codigo, json.dumps(list(arquivos)).encode() if arquivos or codigo == 200 else b"")

    def corpo(self, chave: str, numero: int, corpo: bytes, codigo: int = 200) -> None:
        cnpj, ano, seq = self._partes(chave)
        self.respostas[url_arquivo(cnpj, ano, seq, numero)] = (codigo, corpo)

    def __call__(self, url: str, maximo: int):
        self.urls.append(url)
        if self.relogio is not None:
            self.relogio.agora += self.demora
        codigo, corpo = self.respostas.get(url, (404, b""))
        return codigo, corpo[:maximo], len(corpo) > maximo


class Captacao:
    """A busca de compra parecida de mentira: objeto -> lista de compras. Guarda cada pergunta (objeto, compras por grupo)."""

    def __init__(self, respostas: dict[str, list] | None = None, erro: Exception | None = None) -> None:
        self.respostas, self.erro, self.perguntas = respostas or {}, erro, []

    def __call__(self, objeto: str, por_grupo: int) -> list:
        self.perguntas.append((objeto, por_grupo))
        if self.erro is not None:
            raise self.erro
        resposta = self.respostas.get(objeto, [])
        if isinstance(resposta, Exception):
            raise resposta
        return resposta


class TextoDeFora:
    """O dublê das duas operações do contrato do texto de fora (versão 1), com as faixas da tabela texto_da_compra_de_fora."""

    CHAVE = re.compile(r"[0-9]{14}-[12]-[0-9]{6}/[0-9]{4}")
    CAMPOS = {"chave_compra", "sequencial_documento", "tipo_documento_id", "tipo_documento_nome", "titulo", "texto", "paginas",
              "bytes_do_arquivo", "metodo"}

    def __init__(self) -> None:
        self.linhas: dict[tuple[str, int], dict] = {}

    def do_navegador(self, chave: str, numero: int, texto: str = "texto que o navegador de um servidor mandou " * 10) -> None:
        self.linhas[(chave, numero)] = {"texto": texto, "origem": "navegador", "metodo": "pdfjs"}

    def executar(self, op: str, a: dict) -> dict:
        if op == antemao.OP_QUAIS_TEM:
            assert set(a) == {"chaves"} and 1 <= len(a["chaves"]) <= 200 and all(self.CHAVE.fullmatch(c) for c in a["chaves"])
            tem: dict[str, dict] = {}
            for (chave, numero), linha in sorted(self.linhas.items()):
                if chave in a["chaves"]:
                    achado = tem.setdefault(chave, {"origem": "noite", "sequenciais": []})
                    achado["sequenciais"].append(numero)
                    if linha["origem"] == "navegador":
                        achado["origem"] = "navegador"
            return {"tem": tem}
        assert op == antemao.OP_GRAVAR_TEXTO, op
        assert set(a) <= self.CAMPOS and {"chave_compra", "sequencial_documento", "texto", "paginas", "metodo"} <= set(a), sorted(a)
        assert self.CHAVE.fullmatch(a["chave_compra"]) and 1 <= a["sequencial_documento"] <= 9999
        assert 200 <= len(a["texto"]) <= 2_000_000 and 1 <= a["paginas"] <= 5000 and 1 <= len(a["metodo"]) <= 40
        assert a.get("bytes_do_arquivo") is None or 1 <= a["bytes_do_arquivo"] <= 104857600
        assert a.get("tipo_documento_nome") is None or len(a["tipo_documento_nome"]) <= 200
        assert a.get("titulo") is None or len(a["titulo"]) <= 500
        chave = (a["chave_compra"], a["sequencial_documento"])
        antiga = self.linhas.get(chave)
        if antiga and antiga["origem"] == "noite" and antiga["texto"] == a["texto"]:
            return {"gravou": False, "motivo": "igual"}
        self.linhas[chave] = {**a, "origem": "noite"}   # a noite grava por cima da linha do navegador e da própria
        return {"gravou": True, "motivo": None}


def funcao_do_banco(con, texto_de_fora: TextoDeFora | None = None, sem: tuple[str, ...] = ()):
    """A função do banco do piloto vista pelo robô: a operação fora da lista volta com a mesma recusa da Lambda, por pedir_ao_piloto."""
    pedidos: list[str] = []

    def pedir(op: str, argumentos: dict):
        pedidos.append(op)
        argumentos = json.loads(json.dumps(argumentos))
        if texto_de_fora is not None and op.startswith("texto_de_fora."):
            return json.loads(json.dumps(texto_de_fora.executar(op, argumentos)))
        try:
            nome, resto = operacao({"op": op, **argumentos}, tuple(o for o in compras_banco.OPERACOES if not o.startswith(sem or ("#",))))
            return json.loads(json.dumps(compras_banco.executar(con, nome, resto)))
        except Exception as erro:  # noqa: BLE001 - como o handler: toda falha volta como resposta
            raise LeitorFalhou(f"a funcao do banco do piloto recusou {op}: {falha(op, erro)['erro'][:300]}") from None
    pedir.pedidos = pedidos
    return pedir


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    with db.escrever(con):
        con.execute("INSERT INTO orgao_do_cliente (cnpj, nome, situacao, motivo, origem, decidido_em) VALUES (%s, 'MUNICIPIO DE CONTAGEM', "
                    "'incluido', 'teste', 'pessoa', '2026-12-18') ON CONFLICT (cnpj) DO UPDATE SET situacao = 'incluido'", (CNPJ,))
    yield con
    con.close()


@pytest.fixture(autouse=True)
def sem_internet(monkeypatch):
    def proibido(*a, **k):
        raise AssertionError("o teste tentou abrir a internet ou a AWS")
    monkeypatch.setattr(urllib.request, "urlopen", proibido)
    monkeypatch.setattr(antemao.nuvem, "invocar", proibido)


@pytest.fixture
def edital(tmp_path) -> bytes:
    return pdf_de_teste("\n".join(LINHAS_DO_EDITAL), tmp_path / "edital.pdf").read_bytes()


@pytest.fixture
def escaneado(tmp_path) -> bytes:
    return pdf_de_teste("a\fb\fc", tmp_path / "escaneado.pdf").read_bytes()   # três páginas quase vazias, como a imagem sem texto


def linhas_do_plano(con, *descricoes: str) -> None:
    agora = db.agora_iso()
    with db.escrever(con):
        con.execute("INSERT INTO plano_anual_de_contratacoes (id_pca, cnpj_orgao, ano, total_de_itens, valor_total, lido_em, conferido_em) "
                    "VALUES (%s, %s, 2026, %s, 0, %s, %s) ON CONFLICT DO NOTHING", (PLANO, CNPJ, len(descricoes), agora, agora))
        for n, descricao in enumerate(descricoes, 1):
            con.execute("INSERT INTO item_do_plano_anual (id_pca, numero_item, cnpj_orgao, ano, descricao, lido_em) VALUES (%s, %s, %s, 2026, %s, %s)",
                        (PLANO, n, CNPJ, descricao, agora))


def tabela_dos_pedidos(con, *objetos: str) -> None:
    """A fila dos pedidos do dia sem texto, com as colunas que o PR 234 cria (a migração dele, não a deste pacote)."""
    with db.escrever(con):
        con.execute("CREATE TABLE IF NOT EXISTS pedido_sem_compra_parecida (id BIGSERIAL PRIMARY KEY, tipo TEXT NOT NULL, objeto TEXT NOT NULL, "
                    "chave TEXT NOT NULL, usuario_id BIGINT, vezes INTEGER NOT NULL DEFAULT 1, pedido_em TEXT NOT NULL, "
                    "ultimo_pedido_em TEXT NOT NULL, lido_em TEXT)")
        for objeto in objetos:
            con.execute("INSERT INTO pedido_sem_compra_parecida (tipo, objeto, chave, pedido_em, ultimo_pedido_em) VALUES ('livre', %s, %s, %s, %s)",
                        (objeto, objeto.lower(), db.agora_iso(), db.agora_iso()))


def guardar(pedir, objeto: str, origem: str, *compras: dict) -> dict:
    return pedir(antemao.OP_GUARDAR, {"chave": fila.chave_do_objeto(objeto), "objeto": objeto, "origem": origem,
                                      "situacao": "buscado" if compras else "sem_parecida",
                                      "compras": [antemao._para_o_banco(c) for c in compras]})


def a_fila(con) -> dict:
    return {l["chave_compra"]: dict(l) for l in con.execute("SELECT * FROM compra_de_fora_a_ler").fetchall()}


def roda(pedir, portal, captacao, *, tempo_s: float = SEM_LIMITE, relogio: Relogio | None = None, cfg=CFG, trava=None) -> dict:
    relogio = relogio or Relogio()
    return antemao.rodar(pedir, tempo_s, parecidas=captacao, cfg=cfg, buscar=portal, dormir=relogio.dormir, relogio=relogio, trava=trava)


# ---------- 1: a fila no banco ----------

def test_os_objetos_saem_das_compras_de_contagem_e_das_linhas_do_plano_sem_repetir_texto(con):
    compra(con, 1, objeto="AQUISICAO DE CAFE TORRADO")
    compra(con, 2, objeto="Aquisição  de café torrado")   # o mesmo texto com acento, caixa e espaço diferentes: uma busca só
    compra(con, 3, objeto="SERVICO DE LIMPEZA PREDIAL")
    linhas_do_plano(con, "SERVIÇOS DE ENGENHARIA", "SERVIÇOS DE ENGENHARIA", "servico de limpeza predial", "AB")
    pedir = funcao_do_banco(con)
    r = pedir(antemao.OP_OBJETOS, {})
    assert r["fila_de_pedidos"] == "nao_existe"   # a tabela dos pedidos só nasce com o PR 234: sem ela, nenhum erro
    assert [(o["objeto"], o["origem"]) for o in r["objetos"]] == [
        ("AQUISICAO DE CAFE TORRADO", "compra"), ("SERVICO DE LIMPEZA PREDIAL", "compra"), ("SERVIÇOS DE ENGENHARIA", "linha_do_plano")]
    assert r["total"] == 3 and r["candidatos"] == 3   # "AB" tem menos de 3 caracteres, o piso da busca da captação
    assert all(o["chave"] == fila.chave_do_objeto(o["objeto"]) for o in r["objetos"])


def test_compra_de_orgao_fora_da_lista_do_cliente_nao_entra_na_busca(con):
    with db.escrever(con):
        con.execute("UPDATE orgao_do_cliente SET situacao = 'excecao' WHERE cnpj = %s", (CNPJ,))
    compra(con, 1, objeto="AQUISICAO DE CAFE TORRADO")
    assert funcao_do_banco(con)(antemao.OP_OBJETOS, {})["objetos"] == []


def test_o_pedido_do_dia_vem_antes_e_o_objeto_buscado_so_volta_quando_envelhece(con):
    compra(con, 1, objeto="AQUISICAO DE CAFE TORRADO")
    tabela_dos_pedidos(con, "locação de tendas para evento")
    pedir = funcao_do_banco(con)
    r = pedir(antemao.OP_OBJETOS, {})
    assert r["fila_de_pedidos"] == "existe"
    assert [(o["objeto"], o["origem"]) for o in r["objetos"]] == [("locação de tendas para evento", "pedido"), ("AQUISICAO DE CAFE TORRADO", "compra")]
    guardar(pedir, "AQUISICAO DE CAFE TORRADO", "compra", parecida(de_fora(1)))
    assert [o["origem"] for o in pedir(antemao.OP_OBJETOS, {})["objetos"]] == ["pedido"]
    with db.escrever(con):
        con.execute("UPDATE objeto_buscado_de_antemao SET buscado_em = now() - interval '31 days'")
    assert [o["origem"] for o in pedir(antemao.OP_OBJETOS, {"refazer_dias": 30})["objetos"]] == ["pedido", "compra"]
    assert [o["origem"] for o in pedir(antemao.OP_OBJETOS, {"refazer_dias": 60})["objetos"]] == ["pedido"]


def test_a_tabela_dos_pedidos_com_outro_formato_e_ignorada_sem_erro(con):
    with db.escrever(con):
        con.execute("CREATE TABLE pedido_sem_compra_parecida (id BIGSERIAL PRIMARY KEY, texto TEXT)")
    compra(con, 1, objeto="AQUISICAO DE CAFE TORRADO")
    r = funcao_do_banco(con)(antemao.OP_OBJETOS, {})
    assert r["fila_de_pedidos"] == "outro_formato" and [o["origem"] for o in r["objetos"]] == ["compra"]


def test_o_lugar_e_o_da_tela_sem_orgao_de_contagem_e_contando_a_compra_sem_arquivo(con):
    pedir = funcao_do_banco(con)
    r = guardar(pedir, "AQUISICAO DE CAFE TORRADO", "compra",
                parecida(de_fora(1)), parecida(de_fora(7, CNPJ, 2026)), parecida(None), parecida(de_fora(2)),
                parecida(de_fora(3, OUTRO_ESTADO), grupo="brasil"), parecida(de_fora(1)))
    # a compra de Contagem sai antes da numeração, o contrato sem arquivo ocupa o lugar 2 e a repetida fica com o menor lugar
    assert (r["na_lista"], r["de_contagem"], r["sem_arquivo_no_portal"], r["para_ler"], r["novas"]) == (5, 1, 1, 3, 3)
    assert {c: l["melhor_posicao"] for c, l in a_fila(con).items()} == {de_fora(1): 1, de_fora(2): 3, de_fora(3, OUTRO_ESTADO): 4}
    # outro objeto acha a mesma compra num lugar melhor: fica o menor lugar, e a compra não entra duas vezes
    r = guardar(pedir, "CAFE EM GRAO", "linha_do_plano", parecida(de_fora(2)), parecida(de_fora(1)))
    assert r["novas"] == 0 and a_fila(con)[de_fora(2)]["melhor_posicao"] == 1 and a_fila(con)[de_fora(1)]["melhor_posicao"] == 1
    linha = con.execute("SELECT * FROM objeto_buscado_de_antemao WHERE chave = %s", (fila.chave_do_objeto("AQUISICAO DE CAFE TORRADO"),)).fetchone()
    assert (linha["situacao"], linha["compras_na_lista"], linha["compras_para_ler"], linha["buscas"]) == ("buscado", 5, 3, 1)


def test_a_lista_so_com_orgao_de_contagem_vira_sem_parecida(con):
    r = guardar(funcao_do_banco(con), "AQUISICAO DE CAFE TORRADO", "compra", parecida(de_fora(7, CNPJ, 2026)))
    assert r["situacao"] == "sem_parecida" and a_fila(con) == {}


def test_a_ordem_e_pedido_do_dia_as_primeiras_as_restantes_e_por_ultimo_a_que_tem_texto_do_navegador(con):
    pedir = funcao_do_banco(con)
    guardar(pedir, "AQUISICAO DE CAFE TORRADO", "compra", *[parecida(de_fora(n)) for n in range(1, 7)])       # lugares 1 a 6
    guardar(pedir, "locação de tendas", "pedido", parecida(None), parecida(None), parecida(None), parecida(None), parecida(de_fora(50)))  # lugar 5, de pedido
    pedir(antemao.OP_NAVEGADOR, {"chaves": [de_fora(1)]})
    r = pedir(antemao.OP_PROXIMAS, {"primeiras": 3, "total": 15})
    assert [(c["chave_compra"], c["faixa"]) for c in r["compras"]] == [
        (de_fora(50), 0), (de_fora(2), 1), (de_fora(3), 1), (de_fora(4), 2), (de_fora(5), 2), (de_fora(6), 2), (de_fora(1), 3)]
    assert r["a_ler"] == {"de_pedido": 1, "primeiras": 2, "restantes": 3, "com_texto_do_navegador": 1}
    # o 3 e o 15 são do pedido: com total 4, os lugares 5 e 6 ficam de fora (até a de pedido, que está no lugar 5)
    r = pedir(antemao.OP_PROXIMAS, {"primeiras": 1, "total": 4})
    assert [(c["chave_compra"], c["faixa"]) for c in r["compras"]] == [(de_fora(2), 2), (de_fora(3), 2), (de_fora(4), 2), (de_fora(1), 3)]


def test_a_que_falhou_espera_a_noite_seguinte_e_sai_da_fila_na_terceira_tentativa(con):
    pedir = funcao_do_banco(con)
    guardar(pedir, "AQUISICAO DE CAFE TORRADO", "compra", parecida(de_fora(1)))
    assert pedir(antemao.OP_ANOTAR, {"chave_compra": de_fora(1), "situacao": "falhou", "motivo": "o pedido falhou"})["tentativas"] == 1
    assert pedir(antemao.OP_PROXIMAS, {"primeiras": 3, "total": 15})["compras"] == []   # nunca na mesma noite
    def passa_a_noite() -> int:
        with db.escrever(con):
            con.execute("UPDATE compra_de_fora_a_ler SET tentar_depois_de = now() - interval '1 minute'")
        return len(pedir(antemao.OP_PROXIMAS, {"primeiras": 3, "total": 15})["compras"])

    for tentativas in (2, 3):
        assert passa_a_noite() == 1
        assert pedir(antemao.OP_ANOTAR, {"chave_compra": de_fora(1), "situacao": "falhou"})["tentativas"] == tentativas
    assert passa_a_noite() == 0 and a_fila(con)[de_fora(1)]["situacao"] == "falhou"   # três tentativas: a compra sai da fila de vez


def test_as_operacoes_recusam_o_que_foge_do_formato(con):
    pedir = funcao_do_banco(con)
    for op, argumentos in (
            (antemao.OP_GUARDAR, {"chave": "x", "objeto": "CAFE TORRADO", "origem": "compra", "situacao": "sem_parecida", "compras": []}),
            (antemao.OP_GUARDAR, {"chave": fila.chave_do_objeto("CAFE TORRADO"), "objeto": "CAFE TORRADO", "origem": "compra",
                                  "situacao": "buscado", "compras": []}),
            (antemao.OP_ANOTAR, {"chave_compra": de_fora(1), "situacao": "lida"}),            # a compra não está na fila
            (antemao.OP_ANOTAR, {"chave_compra": de_fora(1), "situacao": "lida", "senha": 1}),
            (antemao.OP_PROXIMAS, {"primeiras": 16, "total": 15}),
            (antemao.OP_NAVEGADOR, {"chaves": ["18715508000131-1-1/2026"]})):
        with pytest.raises(LeitorFalhou, match="EventoInvalido"):
            pedir(op, argumentos)
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "leitura_de_antemao.apagar", {})


def test_a_compra_que_a_busca_de_fora_ja_leu_entra_como_lida(con):
    agora = db.agora_iso()
    with db.escrever(con):
        con.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, ano_da_compra, numero_da_compra, modalidade_nome, objeto, "
                    "atualizada_no_portal_em, lido_em, atualizado_em, origem, esfera, uf) VALUES (%s, %s, 2025, '1/2025', 'Pregão - Eletrônico', "
                    "'CAFE', %s, %s, %s, 'busca_fora', 'municipal', 'MG')", (de_fora(1), MINAS, agora, agora, agora))
    documentos_da_compra.gravar(con, chave_compra=de_fora(1), atualizada_no_portal_em=None, arquivos_na_lista=1, completa=True, arquivos=[
        {"sequencial_documento": 1, "tipo_id": 2, "tipo_nome": "Edital", "titulo": "edital", "situacao": "nao_citou"}])
    partes_no_banco.gravar(con, chave_compra=de_fora(1), documentos=[{"sequencial_documento": 1, "versao_da_regra": "1", "partes": [
        {"tipo": "edital", "pagina_inicial": 1, "pagina_final": 2, "titulo": "EDITAL", "separacao": "segura", "motivo": None, "texto": "texto"}]}])
    pedir = funcao_do_banco(con)
    r = guardar(pedir, "AQUISICAO DE CAFE TORRADO", "compra", parecida(de_fora(1)), parecida(de_fora(2)))
    assert (r["para_ler"], r["novas"], r["ja_lidas"]) == (2, 2, 1)   # a tela já tem as partes da primeira: o portal não é pedido de novo
    assert a_fila(con)[de_fora(1)]["situacao"] == "lida" and a_fila(con)[de_fora(1)]["motivo"] == fila.JA_LIDA_PELA_BUSCA_DE_FORA
    assert [c["chave_compra"] for c in pedir(antemao.OP_PROXIMAS, {"primeiras": 3, "total": 15})["compras"]] == [de_fora(2)]


# ---------- 2: o robô ----------

@pytest.fixture
def cena(con, edital, escaneado):
    """Duas compras de Contagem e uma linha do plano, a captação com as parecidas e o portal com os arquivos delas."""
    compra(con, 1, objeto="AQUISICAO DE CAFE TORRADO")
    linhas_do_plano(con, "SERVIÇOS DE ENGENHARIA", "SERVIÇOS DE ENGENHARIA")
    captacao = Captacao({
        "AQUISICAO DE CAFE TORRADO": [parecida(de_fora(1)), parecida(de_fora(2)), parecida(de_fora(9, CNPJ, 2026)), parecida(None),
                                      parecida(de_fora(3, OUTRO_ESTADO), grupo="brasil"), parecida(de_fora(4, FEDERAL), grupo="federal")],
        "SERVIÇOS DE ENGENHARIA": [parecida(de_fora(1)), parecida(de_fora(5))],
    })
    relogio = Relogio()
    portal = Portal(relogio)
    portal.lista(de_fora(1), arquivo(1), arquivo(2, 4, "Termo de Referência"), arquivo(3, 16, "Outros"), arquivo(4, ativo=False))
    portal.corpo(de_fora(1), 1, edital)
    portal.corpo(de_fora(1), 2, edital + b"\n% outro arquivo")
    portal.lista(de_fora(2), arquivo(1))
    portal.corpo(de_fora(2), 1, escaneado)
    portal.lista(de_fora(3, OUTRO_ESTADO), codigo=204)
    portal.lista(de_fora(4, FEDERAL), arquivo(1, 16, "Outros"))
    portal.lista(de_fora(5), arquivo(7, 2))
    portal.corpo(de_fora(5), 7, b"isto nao e um PDF nem um ZIP")
    return {"captacao": captacao, "portal": portal, "relogio": relogio, "textos": TextoDeFora()}


def test_a_noite_busca_as_parecidas_le_o_edital_grava_o_texto_e_anota_os_segundos(con, cena):
    pedir = funcao_do_banco(con, cena["textos"])
    r = roda(pedir, cena["portal"], cena["captacao"], relogio=cena["relogio"])
    assert r["situacao"] == "rodou" and r["recusa"] is False
    # a busca: uma pergunta por texto de objeto (as duas linhas iguais do plano viram uma), 5 por grupo, que somam as 15 da tela
    assert cena["captacao"].perguntas == [("AQUISICAO DE CAFE TORRADO", 5), ("SERVIÇOS DE ENGENHARIA", 5)]
    assert r["busca"]["objetos"] == 2 and r["busca"]["por_origem"] == {"compra": 1, "linha_do_plano": 1}
    assert r["busca"]["parou_por"] == "sem_objeto" and r["busca"]["fila_de_pedidos"] == "nao_existe" and r["busca"]["compras_novas"] == 5
    # a leitura: na ordem do lugar (1, 1... e depois o resto), cada compra com a lista e os arquivos de edital e termo de referência
    leitura = r["leitura"]
    assert leitura["parou_por"] == "fila_vazia" and leitura["compras_tentadas"] == 5
    assert leitura["por_situacao"] == {"lida": 1, "so_imagem": 1, "sem_arquivo": 2, "sem_texto": 1}
    assert leitura["a_ler_no_inicio"] == {"de_pedido": 0, "primeiras": 3, "restantes": 2, "com_texto_do_navegador": 0}
    estado = a_fila(con)
    assert {c: l["situacao"] for c, l in estado.items()} == {
        de_fora(1): "lida", de_fora(2): "so_imagem", de_fora(3, OUTRO_ESTADO): "sem_arquivo", de_fora(4, FEDERAL): "sem_arquivo",
        de_fora(5): "sem_texto"}
    # o texto entra pelo contrato: uma linha por arquivo, com o método, as páginas e o tipo, e só o que é edital ou termo de referência
    assert sorted(cena["textos"].linhas) == [(de_fora(1), 1), (de_fora(1), 2)]
    linha = cena["textos"].linhas[(de_fora(1), 1)]
    assert (linha["metodo"], linha["paginas"], linha["tipo_documento_id"], linha["titulo"], linha["origem"]) == ("pdfminer", 1, 2, "arquivo1.pdf", "noite")
    assert "aquisicao de cafe torrado" in linha["texto"] and "usuario_id" not in linha
    # as medidas ficam na fila: é delas que sai o tempo por documento
    lida = estado[de_fora(1)]
    assert (lida["pedidos_ao_portal"], lida["arquivos_na_lista"], lida["arquivos_escolhidos"], lida["arquivos_com_texto"]) == (3, 4, 2, 2)
    assert lida["segundos"] == pytest.approx(3 * 2.0 + 2 * 3.0) and lida["tentativas"] == 1 and lida["bytes_baixados"] > 1000
    assert leitura["pedidos"] == len(cena["portal"].urls) == 3 + 2 + 1 + 1 + 2
    assert leitura["segundos_por_compra"] == pytest.approx(sum(l["segundos"] for l in estado.values()) / 5, abs=0.1)
    # o robô honesto: um pedido por vez e 3 s depois da resposta anterior, do segundo pedido em diante
    assert cena["relogio"].esperas == [leitor.ESPERA_ENTRE_PEDIDOS_S] * (len(cena["portal"].urls) - 1)
    contagem = pedir("leitura_de_antemao.contar", {})
    assert contagem["compras"] == 5 and contagem["arquivos_com_texto"] == 2 and contagem["segundos_por_compra_lida"] == lida["segundos"]
    assert contagem["objetos_buscados"] == {"compra": {"buscado": 1}, "linha_do_plano": {"buscado": 1}}


def test_o_pdf_escaneado_fica_anotado_com_as_paginas_e_nenhum_servico_e_chamado(con, cena, monkeypatch):
    def proibido(*a, **k):
        raise AssertionError("a leitura de antemão não roda OCR nem chama serviço de leitura")
    monkeypatch.setattr(li, "texto_do_arquivo", proibido)
    monkeypatch.setattr(li, "texto_do_pdf", proibido)
    pedir = funcao_do_banco(con, cena["textos"])
    r = roda(pedir, cena["portal"], cena["captacao"], relogio=cena["relogio"])
    linha = a_fila(con)[de_fora(2)]
    assert (linha["situacao"], linha["arquivos_de_imagem"], linha["paginas_de_imagem"]) == ("so_imagem", 1, 3)
    assert r["leitura"]["arquivos_de_imagem"] == 1 and r["leitura"]["paginas_de_imagem"] == 3
    assert not any(chave == de_fora(2) for chave, _ in cena["textos"].linhas)
    # a fila de imagem de Contagem não recebe nada de fora: ela aponta para os documentos de Contagem
    assert con.execute("SELECT count(*) AS n FROM leitura_de_imagem_do_documento").fetchone()["n"] == 0
    assert "leitura_de_imagem" not in " ".join(pedir.pedidos)


def test_a_segunda_noite_nao_pergunta_de_novo_nem_baixa_o_que_ja_foi_lido(con, cena):
    pedir = funcao_do_banco(con, cena["textos"])
    roda(pedir, cena["portal"], cena["captacao"], relogio=cena["relogio"])
    perguntas, pedidos = len(cena["captacao"].perguntas), len(cena["portal"].urls)
    r = roda(pedir, cena["portal"], cena["captacao"], relogio=cena["relogio"])
    assert (len(cena["captacao"].perguntas), len(cena["portal"].urls)) == (perguntas, pedidos)
    assert r["busca"]["objetos"] == 0 and r["leitura"]["parou_por"] == "fila_vazia" and r["leitura"]["compras_tentadas"] == 0


def test_o_429_para_a_etapa_sem_anotar_a_compra_e_a_noite_seguinte_retoma(con, cena):
    cena["portal"].corpo(de_fora(1), 2, b"Too Many Requests", codigo=429)
    pedir = funcao_do_banco(con, cena["textos"])
    r = roda(pedir, cena["portal"], cena["captacao"], relogio=cena["relogio"])
    assert r["recusa"] is True and r["leitura"]["parou_por"] == "recusa" and "429" in r["leitura"]["recusa"]
    assert len(cena["portal"].urls) == 3   # a lista, o primeiro arquivo e o 429: nenhum pedido depois da recusa
    linha = a_fila(con)[de_fora(1)]
    assert (linha["situacao"], linha["tentativas"]) == ("esperando", 0)   # nada anotado: a recusa não conta como tentativa da compra
    # a pausa depois da recusa fica só no robô: nenhuma tabela nova guarda pausa para a tela ler
    assert {l["table_name"] for l in con.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema() "
                                                 "AND table_name LIKE '%%pausa%%'").fetchall()} == set()
    # a noite seguinte: o portal voltou, e o arquivo 1 (já gravado pela noite) não é baixado de novo
    cena["portal"].corpo(de_fora(1), 2, cena["portal"].respostas[url_arquivo(MINAS, 2025, 1, 1)][1])
    antes = len(cena["portal"].urls)
    r = roda(pedir, cena["portal"], cena["captacao"], relogio=cena["relogio"])
    assert r["recusa"] is False and a_fila(con)[de_fora(1)]["situacao"] == "lida"
    da_primeira = [u for u in cena["portal"].urls[antes:] if "/000001/" in u or "/1/arquivos" in u]
    assert url_arquivo(MINAS, 2025, 1, 1) not in cena["portal"].urls[antes:] and da_primeira
    assert a_fila(con)[de_fora(1)]["arquivos_com_texto"] == 2


@pytest.mark.parametrize("corpo, codigo", [(b"", 403), (b"", 503), (b"<html><div class='g-recaptcha'></div></html>", 200)])
def test_toda_recusa_do_portal_para_a_etapa(con, cena, corpo, codigo):
    cena["portal"].respostas[URL_COMPRA.format(cnpj=MINAS, ano=2025, seq=1) + "/arquivos"] = (codigo, corpo)
    r = roda(funcao_do_banco(con, cena["textos"]), cena["portal"], cena["captacao"], relogio=cena["relogio"])
    assert r["recusa"] is True and len(cena["portal"].urls) == 1 and cena["textos"].linhas == {}


def test_o_tempo_da_noite_para_a_leitura_e_a_noite_seguinte_continua_de_onde_parou(con, cena):
    pedir = funcao_do_banco(con, cena["textos"])
    # cada pedido gasta 2 s e a margem para começar uma compra é de 200 s: com 215 s cabem só as duas primeiras compras
    r = roda(pedir, cena["portal"], cena["captacao"], relogio=cena["relogio"], tempo_s=leitor.MARGEM_DA_COMPRA_S + 15)
    assert r["leitura"]["parou_por"] == "tempo" and 1 <= r["leitura"]["compras_tentadas"] < 5
    feitas = r["leitura"]["compras_tentadas"]
    assert sum(l["situacao"] != "esperando" for l in a_fila(con).values()) == feitas
    r = roda(pedir, cena["portal"], cena["captacao"], relogio=cena["relogio"])
    assert r["leitura"]["parou_por"] == "fila_vazia" and r["leitura"]["compras_tentadas"] == 5 - feitas
    assert all(l["situacao"] != "esperando" for l in a_fila(con).values())


def test_a_busca_tem_o_teto_de_tempo_dela_e_continua_na_noite_seguinte(con, cena):
    relogio = cena["relogio"]

    def lenta(objeto, por_grupo):
        relogio.agora += 40.0
        return cena["captacao"](objeto, por_grupo)

    pedir = funcao_do_banco(con, cena["textos"])
    cfg = antemao.configuracao({"tempo_da_busca_s": 60})
    r = antemao.rodar(pedir, SEM_LIMITE, parecidas=lenta, cfg=cfg, buscar=cena["portal"], dormir=relogio.dormir, relogio=relogio)
    assert r["busca"]["parou_por"] == "tempo" and r["busca"]["objetos"] == 1 and r["busca"]["objetos_no_inicio"] == 2
    r = antemao.rodar(pedir, SEM_LIMITE, parecidas=lenta, cfg=cfg, buscar=cena["portal"], dormir=relogio.dormir, relogio=relogio)
    assert r["busca"]["objetos"] == 1 and r["busca"]["objetos_no_inicio"] == 1


def test_o_pedido_do_dia_passa_na_frente_e_sai_da_fila_dos_pedidos(con, cena, edital):
    tabela_dos_pedidos(con, "locação de tendas para evento", "pedido sem nada parecido")
    cena["captacao"].respostas["locação de tendas para evento"] = [parecida(None), parecida(None), parecida(None), parecida(de_fora(60))]
    cena["portal"].lista(de_fora(60), arquivo(1))
    cena["portal"].corpo(de_fora(60), 1, edital)
    pedir = funcao_do_banco(con, cena["textos"])
    r = roda(pedir, cena["portal"], cena["captacao"], relogio=cena["relogio"])
    assert r["busca"]["fila_de_pedidos"] == "existe" and r["busca"]["por_origem"]["pedido"] == 2 and r["busca"]["pedidos_marcados"] == 1
    assert cena["captacao"].perguntas[0][0] == "locação de tendas para evento"   # o pedido é o primeiro a ser buscado
    primeira = next(u for u in cena["portal"].urls)
    assert primeira == URL_COMPRA.format(cnpj=MINAS, ano=2025, seq=60) + "/arquivos"   # e a compra dele é a primeira a ser lida, mesmo no lugar 4
    assert r["leitura"]["por_faixa"]["de_pedido"] == 1 and (de_fora(60), 1) in cena["textos"].linhas
    pedidos = {l["objeto"]: l["lido_em"] for l in con.execute("SELECT objeto, lido_em FROM pedido_sem_compra_parecida").fetchall()}
    # o pedido sem nenhuma compra parecida continua pendente na tabela dele: a busca no portal para ele não é deste pacote
    assert pedidos["locação de tendas para evento"] is not None and pedidos["pedido sem nada parecido"] is None


def test_a_compra_com_texto_do_navegador_vai_para_o_fim_e_a_noite_grava_por_cima(con, cena):
    cena["textos"].do_navegador(de_fora(1), 1)
    pedir = funcao_do_banco(con, cena["textos"])
    r = roda(pedir, cena["portal"], cena["captacao"], relogio=cena["relogio"])
    assert r["leitura"]["ja_com_texto_do_navegador"] == 1 and r["leitura"]["por_faixa"]["com_texto_do_navegador"] == 1
    listas = [u for u in cena["portal"].urls if u.endswith("/arquivos")]
    assert listas[-1] == URL_COMPRA.format(cnpj=MINAS, ano=2025, seq=1) + "/arquivos"   # a que a tela já mostra é a última da noite
    linha = cena["textos"].linhas[(de_fora(1), 1)]
    assert linha["origem"] == "noite" and linha["metodo"] == "pdfminer" and "aquisicao de cafe" in linha["texto"]
    assert a_fila(con)[de_fora(1)]["texto_do_navegador"] is False and a_fila(con)[de_fora(1)]["situacao"] == "lida"


def test_a_falha_de_rede_numa_compra_nao_para_a_fila_e_cinco_seguidas_param(con):
    pedir = funcao_do_banco(con, TextoDeFora())
    guardar(pedir, "AQUISICAO DE CAFE TORRADO", "compra", *[parecida(de_fora(n)) for n in range(1, 9)])

    def sem_rede(url, maximo):
        raise TimeoutError("timed out")

    r = roda(pedir, sem_rede, Captacao())
    assert r["leitura"]["parou_por"] == "falhas_seguidas" and r["leitura"]["falhas"] == antemao.FALHAS_SEGUIDAS_PARA_PARAR
    assert r["recusa"] is False and sum(l["situacao"] == "falhou" for l in a_fila(con).values()) == 5
    assert "o pedido falhou" in r["leitura"]["compras_com_falha"][0]["erro"]


# ---------- 3: o que falta no ar não vira erro ----------

def test_sem_as_operacoes_do_texto_de_fora_a_etapa_so_busca_e_nenhum_pedido_vai_ao_portal(con, cena):
    pedir = funcao_do_banco(con)   # a main de hoje: sem texto_de_fora.*
    r = roda(pedir, cena["portal"], cena["captacao"], relogio=cena["relogio"])
    assert r["situacao"] == "sem_onde_gravar" and "PR 234" in r["falta"] and r["recusa"] is False
    assert cena["portal"].urls == [] and r["busca"]["objetos"] == 2
    assert all(l["situacao"] == "esperando" and l["tentativas"] == 0 for l in a_fila(con).values()) and len(a_fila(con)) == 5


def test_sem_as_operacoes_deste_pacote_a_etapa_sai_nao_ligada(con, cena):
    pedir = funcao_do_banco(con, cena["textos"], sem=("leitura_de_antemao.",))
    r = roda(pedir, cena["portal"], cena["captacao"], relogio=cena["relogio"])
    assert r["situacao"] == "nao_ligada" and "leitura_de_antemao" in r["falta"] and r["recusa"] is False
    assert cena["portal"].urls == [] and cena["captacao"].perguntas == []


@pytest.mark.parametrize("captacao", [None, Captacao(erro=antemao.BuscaIndisponivel("a funcao ainda nao tem a operacao"))])
def test_sem_a_busca_na_captacao_a_etapa_le_o_que_ja_esta_na_fila(con, cena, captacao):
    pedir = funcao_do_banco(con, cena["textos"])
    guardar(pedir, "CAFE EM GRAO", "linha_do_plano", parecida(de_fora(1)))
    r = roda(pedir, cena["portal"], captacao, relogio=cena["relogio"])
    assert r["busca"]["parou_por"] == "sem_captacao" and r["busca"]["objetos"] == 0 and r["busca"]["falta"]
    assert r["leitura"]["por_situacao"] == {"lida": 1} and a_fila(con)[de_fora(1)]["situacao"] == "lida"
    assert con.execute("SELECT count(*) AS n FROM objeto_buscado_de_antemao").fetchone()["n"] == 1   # nenhum objeto anotado como falho


def test_o_objeto_que_a_captacao_recusa_fica_anotado_e_a_busca_segue(con, cena):
    cena["captacao"].respostas["AQUISICAO DE CAFE TORRADO"] = antemao.ObjetoRecusado("EventoInvalido: a busca precisa de uma palavra")
    r = roda(funcao_do_banco(con, cena["textos"]), cena["portal"], cena["captacao"], relogio=cena["relogio"])
    assert r["busca"]["por_situacao"] == {"objeto_invalido": 1, "buscado": 1} and r["leitura"]["compras_tentadas"] == 2
    linha = con.execute("SELECT situacao, motivo FROM objeto_buscado_de_antemao WHERE objeto = 'AQUISICAO DE CAFE TORRADO'").fetchone()
    assert linha["situacao"] == "objeto_invalido" and "palavra" in linha["motivo"]


def test_a_busca_na_captacao_separa_operacao_ausente_objeto_recusado_e_falha(monkeypatch):
    respostas: list = []
    chamadas: list = []

    def invocar(funcao, evento, *, api=None):
        chamadas.append((funcao, evento))
        resposta = respostas.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    monkeypatch.setattr(antemao.nuvem, "invocar", invocar)
    parecidas = antemao.buscar_na_captacao("contato-venda-banco")
    respostas.append({"ok": True, "resultado": {"compras": [parecida(de_fora(1))]}})
    assert parecidas("cafe torrado", 5)[0]["baixar"]["compra"]["chave"] == de_fora(1)
    assert chamadas == [("contato-venda-banco", {"op": "compras_parecidas.buscar", "objeto": "cafe torrado", "limite": 5})]
    respostas.append({"ok": False, "erro": "EventoInvalido: operacao 'compras_parecidas.buscar' fora de ['ping']"})
    with pytest.raises(antemao.BuscaIndisponivel):
        parecidas("cafe torrado", 5)
    respostas.append(antemao.nuvem.NuvemErro("invocacao de contato-venda-banco falhou: AccessDeniedException"))
    with pytest.raises(antemao.BuscaIndisponivel):
        parecidas("cafe torrado", 5)
    respostas.append({"ok": False, "erro": "EventoInvalido: o objeto precisa de ao menos uma palavra util"})
    with pytest.raises(antemao.ObjetoRecusado):
        parecidas("de da do", 5)
    respostas.append({"ok": False, "erro": "OperationalError: o banco nao respondeu"})
    with pytest.raises(RuntimeError, match="recusou a busca"):
        parecidas("cafe torrado", 5)


def test_a_escolha_dos_arquivos_pega_um_de_cada_tipo_antes_do_segundo():
    lista = [arquivo(1, 16, "Outros"), arquivo(2, 2), arquivo(3, 2), arquivo(4, 7, "ETP"), arquivo(5, 4, "TR"), arquivo(6, 4, "TR"),
             arquivo(7, 2, ativo=False), {"sequencialDocumento": "8", "tipoDocumentoId": 2}]
    assert [a["sequencialDocumento"] for a in antemao.escolher_arquivos(lista, 4)] == [2, 5, 4, 3]
    assert [a["sequencialDocumento"] for a in antemao.escolher_arquivos(lista, 2)] == [2, 5]
    assert [a["sequencialDocumento"] for a in antemao.escolher_arquivos([arquivo(1, 16), arquivo(2, 20, "Ato"), arquivo(3, 1, "Aviso")], 4)] == [3, 2]
    assert antemao.escolher_arquivos([arquivo(1, 16, "Outros")], 4) == [] and antemao.escolher_arquivos({"erro": 1}, 4) == []


# ---------- a configuração e a hora-limite ----------

def test_o_3_e_o_15_ficam_na_configuracao_e_valor_fora_da_faixa_e_recusado():
    secao = tomllib.loads((RAIZ / "instancias" / "compras.toml").read_text(encoding="utf-8"))[antemao.SECAO]
    assert secao == antemao.PADRAO and (secao["primeiras"], secao["total"]) == (3, 15)
    assert antemao.configuracao({"primeiras": 5})["primeiras"] == 5
    for errada in ({"primeiras": 16}, {"total": 0}, {"termina_ate": "5h"}, {"tempo_por_noite_s": 99999}, {"chave_nova": 1}, {"primeiras": True}):
        with pytest.raises(antemao.ConfiguracaoInvalida):
            antemao.configuracao(errada)


def test_a_etapa_nunca_passa_da_hora_limite_e_o_teto_da_noite_vale_quando_sobra_tempo(con, cena):
    def as_(hora: int, minuto: int, dia: int = 22) -> dt.datetime:
        return dt.datetime(2026, 12, dia, hora, minuto, tzinfo=FUSO_DE_BRASILIA)

    assert antemao.segundos_ate("04:40", as_(0, 30)) == 4 * 3600 + 600
    assert antemao.segundos_ate("04:40", as_(4, 40)) == 24 * 3600
    dados = {"captacao": {"funcao_do_banco": ""}, antemao.SECAO: {"tempo_por_noite_s": 7200}}
    pedir = funcao_do_banco(con, cena["textos"])
    guardar(pedir, "CAFE EM GRAO", "linha_do_plano", parecida(de_fora(1)))
    horas = iter([as_(0, 30), as_(2, 15)])   # a rodada começa às 00:30 e a etapa 4 às 02:15: sobram 2h25 até as 04:40, e o teto é de 2 h
    r = antemao.etapa_da_noite(dados, buscar=cena["portal"], dormir=cena["relogio"].dormir, relogio=cena["relogio"], agora=lambda: next(horas))(pedir)
    assert r["tempo_s"] == 7200 and r["leitura"]["por_situacao"] == {"lida": 1}
    horas = iter([as_(0, 30), as_(4, 30)])   # as etapas de Contagem atrasaram: faltam 10 minutos, e o tempo da etapa é o que falta
    r = antemao.etapa_da_noite(dados, buscar=cena["portal"], dormir=cena["relogio"].dormir, relogio=cena["relogio"], agora=lambda: next(horas))(pedir)
    assert r["tempo_s"] == 600
    horas = iter([as_(0, 30), as_(4, 45)])   # passou das 04:40: a etapa não roda
    r = antemao.etapa_da_noite(dados, buscar=cena["portal"], agora=lambda: next(horas))(pedir)
    assert r["situacao"] == "nao_rodou" and "04:40" in r["motivo"]
    r = antemao.etapa_da_noite({antemao.SECAO: {"total": 2}}, agora=lambda: as_(0, 30))(pedir)
    assert r["situacao"] == "configuracao_invalida" and r["recusa"] is False


# ---------- 4: a etapa 4 do leitor da noite ----------

class Noite:
    """O banco de mentira do leitor da noite: nenhuma compra de Contagem pendente, e a trava "leitor" com dono."""

    def __init__(self) -> None:
        self.pedidos: list[str] = []
        self.trava_livre = True

    def pedir(self, op: str, argumentos: dict):
        self.pedidos.append(op)
        if op == "trava_do_leitor.pegar":
            pegou, self.trava_livre = self.trava_livre, False
            return {"pegou": pegou, "dono": "teste"}
        if op == "trava_do_leitor.soltar":
            self.trava_livre = True
            return {}
        if op == leitor.OP_PENDENTES:
            return {"total_pendentes": 0, "compras": []}
        if op == leitor.OP_MEDIR_TEXTOS:
            return {"medidos": 0, "ruins": 0, "faltam": 0}
        raise AssertionError(f"pedido inesperado: {op}")


def test_a_etapa_4_roda_depois_de_tudo_o_que_e_de_contagem_e_com_a_trava_solta(monkeypatch):
    mundo, ordem = Noite(), []
    monkeypatch.setattr(li, "rodar", lambda pedir, **k: ordem.append("imagem") or {"parou_por": "fila_vazia"})

    def de_antemao(pedir, trava):
        ordem.append("de_antemao")
        assert mundo.trava_livre and trava.pegar() and not mundo.trava_livre   # a etapa pega a trava "leitor" quando vai ao portal
        trava.soltar()
        return {"situacao": "rodou", "recusa": False}

    r = noite.rodar(mundo.pedir, {"cnpjs": [CNPJ]}, relogio=lambda: 0.0, dormir=lambda s: None, dono="teste", de_antemao=de_antemao)
    assert ordem == ["imagem", "de_antemao"] and r["de_antemao"]["situacao"] == "rodou" and r["recusa"] is False and mundo.trava_livre
    # sem a chave ligada, a noite é a de antes: nenhuma etapa nova e nenhuma linha nova no resultado
    r = noite.rodar(mundo.pedir, {"cnpjs": [CNPJ]}, relogio=lambda: 0.0, dormir=lambda s: None, dono="teste")
    assert "de_antemao" not in r


def test_a_etapa_4_nao_roda_depois_de_uma_recusa_do_portal_e_a_recusa_dela_vira_o_codigo_1(monkeypatch):
    mundo = Noite()
    monkeypatch.setattr(li, "rodar", lambda pedir, **k: {"parou_por": "recusa"})
    r = noite.rodar(mundo.pedir, {"cnpjs": [CNPJ]}, relogio=lambda: 0.0, dormir=lambda s: None, dono="teste",
                    de_antemao=lambda pedir, trava: pytest.fail("a etapa 4 rodou depois de uma recusa"))
    assert r["de_antemao"] == {"situacao": "nao_rodou", "motivo": "recusa"} and r["recusa"] is True
    monkeypatch.setattr(li, "rodar", lambda pedir, **k: {"parou_por": "fila_vazia"})
    r = noite.rodar(mundo.pedir, {"cnpjs": [CNPJ]}, relogio=lambda: 0.0, dormir=lambda s: None, dono="teste",
                    de_antemao=lambda pedir, trava: {"situacao": "rodou", "recusa": True})
    assert r["recusa"] is True
    r = noite.rodar(mundo.pedir, {"cnpjs": [CNPJ]}, relogio=lambda: 0.0, dormir=lambda s: None, dono="teste",
                    de_antemao=lambda pedir, trava: 1 / 0)
    assert r["de_antemao"]["situacao"] == "erro" and r["recusa"] is False   # o erro da etapa nova não apaga o que é de Contagem


def test_outra_rodada_com_a_trava_deixa_a_leitura_de_fora_e_a_busca_roda(con, cena):
    class TravaOcupada:
        def pegar(self):
            return False

        def soltar(self):
            raise AssertionError("a trava que não foi pega não é solta")

    r = roda(funcao_do_banco(con, cena["textos"]), cena["portal"], cena["captacao"], relogio=cena["relogio"], trava=TravaOcupada())
    assert r["leitura"] == {"parou_por": "trava"} and r["busca"]["objetos"] == 2 and cena["portal"].urls == []


def test_o_main_so_monta_a_etapa_4_com_a_chave_ligada(monkeypatch, capsys):
    from contato import compras_leitor
    montadas: list = []
    monkeypatch.setattr(compras_leitor, "pedir_ao_piloto", lambda funcao: Noite().pedir)
    monkeypatch.setattr(li, "rodar", lambda pedir, **k: {"parou_por": "fila_vazia"})
    monkeypatch.setattr(antemao, "etapa_da_noite", lambda dados: montadas.append(dados[antemao.SECAO]) or (lambda pedir, trava: {"situacao": "rodou", "recusa": False}))
    ambiente = {noite.CHAVE_LIGADO: "1", li.CHAVE_LIGADA: "0"}
    assert noite.main([], ambiente) == 0 and montadas == []
    assert "de_antemao" not in json.loads(capsys.readouterr().out)["leitor_da_noite"]
    assert noite.main([], {**ambiente, antemao.CHAVE_LIGADA: "1"}) == 0 and montadas == [antemao.PADRAO]
    assert json.loads(capsys.readouterr().out)["leitor_da_noite"]["de_antemao"]["situacao"] == "rodou"


def test_o_terraform_liga_a_etapa_e_deixa_o_conteiner_chamar_a_busca_da_captacao():
    tf = (RAIZ / "carga_mapa" / "terraform" / "compras_leitura_de_imagem.tf").read_text(encoding="utf-8")
    assert '{ name = "LEITURA_DE_ANTEMAO_LIGADA", value = var.leitura_de_antemao_ligada ? "1" : "0" }' in tf
    papel = tf.split('data "aws_iam_policy_document" "leitura_de_imagem"')[1].split("\n}\n")[0]
    assert "local.nome_compras_banco" in papel and "var.funcao_banco" in papel and papel.count('"lambda:InvokeFunction"') == 2
    assert "textract" not in tf.lower() and "bedrock" not in tf.lower()   # nenhum serviço pago de leitura
    # a rodada das 00:30, as três etapas de Contagem (até 6.300 s) e a hora-limite da etapa nova cabem antes das 05:00
    assert antemao.PADRAO["termina_ate"] < "05:00" and 30 * 60 + noite.TEMPO_TOTAL_S < 4 * 3600 + 40 * 60
    assert Prazo(10, lambda: 0.0).cabe(5)
