"""As três peças do encaixe do texto livre de 21/12/2026: o número e a unidade do mesmo jeito nos dois lados (migração 0036), a tabela de
sinônimos e a escolha pelo modelo entre os 10 candidatos, DESLIGADA e com volta para a busca depois de 1,5 s.

Nenhum teste chama o modelo: a escolha é uma função simulada, e a ligação com o gateway (contato/modelo.py) é conferida com o gateway
trocado por um dublê."""
import gzip
import importlib.util
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from contato import catalogo_federal, db, encaixe_no_catalogo, modelo, sinonimos_do_catalogo
from contato.lambdas import compras_banco
from tests.test_encaixe_gabarito import RECORTE

_ESPEC = importlib.util.spec_from_file_location(
    "medir_pedidos_no_catalogo", Path(__file__).resolve().parents[1] / "analises" / "medir_pedidos_no_catalogo.py")
medida = importlib.util.module_from_spec(_ESPEC)
_ESPEC.loader.exec_module(medida)

SORO = {"tipo": "material", "codigo": 603474, "descricao": "SORO, TIPO*: MONOVALENTE ANTI SALMONELLA SOMÁTICO , COMPONENTES: ANTI O:9",
        "pdm_nome": "SORO"}
CLORETO = {"tipo": "material", "codigo": 900001, "descricao": "CLORETO DE SÓDIO, CONCENTRAÇÃO: 0,9 %, FORMA FARMACÊUTICA: SOLUÇÃO INJETÁVEL",
           "pdm_nome": "CLORETO DE SÓDIO"}
CLORETO_20 = {"tipo": "material", "codigo": 900002, "descricao": "CLORETO DE SÓDIO, CONCENTRAÇÃO: 20 %, FORMA FARMACÊUTICA: SOLUÇÃO INJETÁVEL",
              "pdm_nome": "CLORETO DE SÓDIO"}


def _inserir(con, itens):
    with con.cursor() as cur:
        cur.executemany(
            "INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, pdm_nome, situacao, incluido_em) "
            "VALUES (%s, %s, %s, 65, 'MEDICAMENTOS', %s, 'ativo', '2026-12-21')",
            [(i["tipo"], i["codigo"], i["descricao"], i["pdm_nome"]) for i in itens])


@pytest.fixture
def con_pequeno(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    _inserir(conexao, [SORO, CLORETO, CLORETO_20])
    yield conexao
    conexao.close()


@pytest.fixture
def con_recorte(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    with gzip.open(RECORTE, "rt", encoding="utf-8") as arquivo:
        linhas = [json.loads(linha) for linha in arquivo]
    colunas = list(linhas[0])
    with conexao.cursor() as cur:
        cur.executemany(f"INSERT INTO item_do_catalogo_federal ({', '.join(colunas)}) VALUES ({', '.join(['%s'] * len(colunas))})",
                        [tuple(linha[c] for c in colunas) for linha in linhas])
    yield conexao
    conexao.close()


@pytest.fixture(autouse=True)
def sem_chave_do_modelo(monkeypatch):
    monkeypatch.delenv(encaixe_no_catalogo.CHAVE_DO_MODELO, raising=False)
    monkeypatch.delenv(encaixe_no_catalogo.INSTANCIA_DO_MODELO, raising=False)


# 1- Número e unidade.

def test_o_pedido_escreve_numero_e_unidade_como_o_catalogo():
    assert encaixe_no_catalogo.palavras_do_item("ar condicionado split 12.000 BTUs") == ["ar", "condicionado", "split", "12000", "btu"]
    assert encaixe_no_catalogo.palavras_do_item("ar condicionado split 12000btus") == ["ar", "condicionado", "split", "12000", "btu"]
    assert encaixe_no_catalogo.palavras_do_item("amoxicilina 500mg") == ["amoxicilina", "500", "mg"]


def test_o_catalogo_separa_a_unidade_colada_e_tira_o_ponto_de_milhar(con_pequeno):
    linha = con_pequeno.execute(
        "SELECT normaliza_numero_do_catalogo('amoxicilina, concentracao: 500mg , capacidade: 12.000 btu, 0,9 %') AS t").fetchone()
    assert linha["t"] == "amoxicilina, concentracao: 500 mg , capacidade: 12000 btu, 0,9 %"


def test_amoxicilina_500mg_escolhe_a_amoxicilina_sem_associacao(con_recorte):
    item = encaixe_no_catalogo.encaixar(con_recorte, "amoxicilina 500mg")["item"]
    assert item["descricao"].startswith("AMOXICILINA, CONCENTRAÇÃO: 500MG") and "+" not in item["descricao"]


def test_a_busca_por_palavras_do_catalogo_acha_o_numero_colado_dos_dois_jeitos(con_recorte):
    for consulta in ("amoxicilina 500mg", "amoxicilina 500 mg"):
        assert any(i["descricao"].startswith("AMOXICILINA, CONCENTRAÇÃO: 500MG") for i in catalogo_federal.buscar(con_recorte, consulta))


# 2- Sinônimos.

def _arquivo(tmp_path, linhas, nome="lote_1.jsonl"):
    caminho = tmp_path / nome
    caminho.write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in linhas), encoding="utf-8")
    return caminho


def test_sem_sinonimo_soro_fisiologico_cai_no_soro_de_laboratorio(con_pequeno):
    assert encaixe_no_catalogo.encaixar(con_pequeno, "soro fisiológico 0,9%")["item"]["codigo"] == SORO["codigo"]


def test_o_sinonimo_carregado_leva_soro_fisiologico_ao_cloreto_de_sodio(con_pequeno, tmp_path):
    caminho = _arquivo(tmp_path, [
        {"codigo": "1", "nome": "Cloreto de Sodio", "sinonimos": ["soro fisiológico", "  ", "cloreto de sódio", "SF 0,9"]},
        {"codigo": "2", "nome": "NOME QUE NÃO EXISTE", "sinonimos": ["qualquer coisa"]},
    ])
    carga = sinonimos_do_catalogo.carregar(con_pequeno, caminho)
    assert (carga.linhas, carga.nomes_achados, carga.nomes_desconhecidos, carga.sinonimos_gravados, carga.sinonimos_descartados) == (
        2, 1, 1, 2, 2)
    resultado = encaixe_no_catalogo.encaixar(con_pequeno, "soro fisiológico 0,9%")
    assert resultado["item"]["codigo"] == CLORETO["codigo"]
    assert SORO["codigo"] in {a["codigo"] for a in resultado["alternativas"]}
    # carregar o mesmo arquivo de novo troca as linhas dele, sem somar
    assert sinonimos_do_catalogo.carregar(con_pequeno, caminho).sinonimos_gravados == 2
    assert con_pequeno.execute("SELECT count(*) AS n FROM sinonimo_do_catalogo").fetchone()["n"] == 2


def test_o_sinonimo_nao_mexe_no_pedido_que_ja_achou_o_item_com_confianca(con_pequeno, tmp_path):
    sinonimos_do_catalogo.carregar(con_pequeno, _arquivo(tmp_path, [{"nome": "SORO", "sinonimos": ["cloreto de sodio"]}]))
    assert encaixe_no_catalogo.encaixar(con_pequeno, "cloreto de sódio 0,9%")["item"]["codigo"] == CLORETO["codigo"]


def test_o_arquivo_de_sinonimos_com_json_quebrado_e_recusado_sem_gravar(con_pequeno, tmp_path):
    caminho = tmp_path / "quebrado.jsonl"
    caminho.write_text('{"nome": "CLORETO DE SÓDIO", "sinonimos": ["soro"]}\n{quebrado\n', encoding="utf-8")
    with pytest.raises(sinonimos_do_catalogo.ArquivoInvalido):
        sinonimos_do_catalogo.carregar(con_pequeno, caminho)
    assert con_pequeno.execute("SELECT count(*) AS n FROM sinonimo_do_catalogo").fetchone()["n"] == 0


# 3- Escolha pelo modelo (simulada).

def test_a_chave_do_modelo_vem_desligada():
    assert encaixe_no_catalogo.escolha_ligada() is None


def test_a_chave_ligada_sem_instancia_continua_sem_modelo(monkeypatch):
    monkeypatch.setenv(encaixe_no_catalogo.CHAVE_DO_MODELO, "1")
    assert encaixe_no_catalogo.escolha_ligada() is None


def test_a_escolha_simulada_vira_o_item_e_os_outros_seguem_na_tela(con_pequeno):
    recebidos = []

    def escolher(texto, lista):
        recebidos.append((texto, [i["codigo"] for i in lista]))
        return [i["codigo"] for i in lista].index(CLORETO_20["codigo"])

    resultado = encaixe_no_catalogo.encaixar(con_pequeno, "cloreto de sódio", escolher)
    assert resultado["item"]["codigo"] == CLORETO_20["codigo"] and resultado["escolha"] == "modelo"
    assert CLORETO["codigo"] in {a["codigo"] for a in resultado["alternativas"]}
    assert recebidos[0][0] == "cloreto de sódio" and len(recebidos[0][1]) <= encaixe_no_catalogo.CANDIDATOS_PARA_O_MODELO


@pytest.mark.parametrize("resposta", [99, -1, None, True, "2"])
def test_escolha_fora_da_lista_fica_com_a_busca(con_pequeno, resposta):
    sem = encaixe_no_catalogo.encaixar(con_pequeno, "cloreto de sódio")
    com = encaixe_no_catalogo.encaixar(con_pequeno, "cloreto de sódio", lambda texto, lista: resposta)
    assert com["item"] == sem["item"] and com["escolha"] == "busca"


def test_erro_do_modelo_fica_com_a_busca(con_pequeno):
    def escolher(texto, lista):
        raise RuntimeError("a API caiu")

    assert encaixe_no_catalogo.encaixar(con_pequeno, "cloreto de sódio", escolher)["escolha"] == "busca"


def test_modelo_lento_volta_para_a_busca_em_ate_1_5_s(con_pequeno):
    solta = threading.Event()

    def escolher(texto, lista):
        solta.wait(10)
        return 1

    inicio = time.perf_counter()
    resultado = encaixe_no_catalogo.encaixar(con_pequeno, "cloreto de sódio", escolher)
    gasto = time.perf_counter() - inicio
    solta.set()
    assert resultado["escolha"] == "busca"
    assert encaixe_no_catalogo.LIMITE_DO_MODELO_S <= gasto < encaixe_no_catalogo.LIMITE_DO_MODELO_S + 0.4


def test_as_linhas_do_pedido_vao_ao_modelo_ao_mesmo_tempo(con_pequeno):
    def escolher(texto, lista):
        time.sleep(0.4)
        return 0

    inicio = time.perf_counter()
    resultados = encaixe_no_catalogo.encaixar_varios(con_pequeno, ["cloreto de sódio"] * 10, escolher)
    assert time.perf_counter() - inicio < 1.2
    assert [r["escolha"] for r in resultados] == ["modelo"] * 10


def test_a_escolha_de_verdade_passa_pelo_gateway_na_tarefa_do_haiku(monkeypatch):
    from contato import config

    chamadas = []

    class Cliente:
        def with_options(self, **opcoes):
            chamadas.append(("opcoes", opcoes))
            return self

    monkeypatch.setattr(config, "carregar", lambda instancia: SimpleNamespace(instancia=instancia))
    monkeypatch.setattr(modelo, "_cliente", lambda cfg: Cliente())

    def chamar(cfg, tarefa, entrada, **kw):
        chamadas.append((tarefa, entrada, kw["bloco_fixo"]))
        return SimpleNamespace(texto='{"numero": 3}')

    monkeypatch.setattr(modelo, "chamar", chamar)
    escolher = encaixe_no_catalogo.escolha_pelo_modelo("venda")
    assert escolher("soro fisiológico", [{"descricao": f"ITEM {n}"} for n in range(5)]) == 2
    assert chamadas[0] == ("opcoes", {"timeout": encaixe_no_catalogo.LIMITE_DO_MODELO_S, "max_retries": 0})
    tarefa, entrada, bloco = chamadas[1]
    assert tarefa == "escolher_no_catalogo" and entrada.startswith("Pedido: soro fisiológico\nCandidatos:\n1. ITEM 0")
    assert bloco == encaixe_no_catalogo.INSTRUCAO_DA_ESCOLHA
    definicao = modelo.TAREFAS["escolher_no_catalogo"]
    assert definicao.modelo == modelo.HAIKU and not definicao.lote and definicao.formato["required"] == ["numero"]


def test_o_modelo_da_escolha_fica_na_configuracao_com_o_haiku_de_padrao():
    """O padrão é o Haiku 5.5 (claude-haiku-5-5, conferido na documentação da Anthropic em 21/12/2026), e a instância troca o modelo
    na seção [modelo.tarefas.escolher_no_catalogo] do TOML dela sem perder o formato da resposta nem o limite de tokens."""
    import dataclasses

    from contato import config

    base = config.carregar("venda")
    padrao = modelo.tarefas_da_instancia(base)["escolher_no_catalogo"]
    assert padrao.modelo == modelo.HAIKU == "claude-haiku-5-5" and padrao.esforco == "low"
    trocada = dataclasses.replace(base, dados={**base.dados, "modelo": {"tarefas": {"escolher_no_catalogo": {"modelo": modelo.SONNET}}}})
    nova = modelo.tarefas_da_instancia(trocada)["escolher_no_catalogo"]
    assert nova.modelo == modelo.SONNET and nova.formato == padrao.formato and nova.max_tokens == padrao.max_tokens
    assert modelo.TAREFAS["escolher_no_catalogo"].modelo == modelo.HAIKU   # a troca vale só para a instância


# 4- O comando de medida.

def test_o_comando_de_medida_devolve_escolhido_tela_e_candidatos(con_recorte, tmp_path, monkeypatch):
    monkeypatch.setenv(encaixe_no_catalogo.CHAVE_DO_MODELO, "1")
    arquivo = tmp_path / "pedidos.jsonl"
    arquivo.write_text('{"id": "a1", "texto": "amoxicilina 500mg"}\nbanana prata\n\n', encoding="utf-8")
    resultados = medida.medir(con_recorte, medida.ler_pedidos(arquivo))
    assert [r["id"] for r in resultados] == ["a1", 2]
    primeiro = resultados[0]
    assert primeiro["escolhido"]["descricao"].startswith("AMOXICILINA, CONCENTRAÇÃO: 500MG")
    assert primeiro["tela"][0] == primeiro["escolhido"] and 1 < len(primeiro["tela"]) <= 1 + encaixe_no_catalogo.ALTERNATIVAS
    assert len(primeiro["candidatos"]) == encaixe_no_catalogo.CANDIDATOS_PARA_O_MODELO and primeiro["ms"] > 0
    assert encaixe_no_catalogo.escolha_ligada() is None  # o comando tirou a chave: medir nunca paga
