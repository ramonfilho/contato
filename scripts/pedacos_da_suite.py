"""Divide a suíte em Python em pedaços de tempo parecido (ci.yml, trabalho test) e confere a soma deles no trabalho final.

Cada arquivo de teste vai inteiro para um pedaço, porque os testes de um arquivo rodam no mesmo trabalhador. Os testes com a
marca em_serie não se dividem: rodam inteiros no pedaço 1. Cada pedaço grava em pedaco_da_suite.json quantos testes a suíte tem,
quantos ele rodou e os segundos de cada arquivo. O trabalho final reprova quando falta pedaço ou a soma não é a suíte inteira.
No pytest: -p scripts.pedacos_da_suite --pedaco-da-suite 2/4. No trabalho final: python scripts/pedacos_da_suite.py <pasta> 3.11 3.13
"""
import collections
import json
import pathlib
import sys

PEDACOS = 4
# segundos de cada arquivo demorado no GitHub, medidos em 02/01/2027 (o trabalho final escreve a lista de novo a cada rodada). Os outros contam por teste
SEGUNDOS = {f"tests/test_{a}.py": s for a, s in {
    "campos_limpos": 1080, "campos_limpos_da_secretaria": 1080, "campos_limpos_no_codigo": 500, "forma_da_compra": 373, "fonte_do_dinheiro": 343, "dotacao_da_compra": 341, "percurso_dos_quatro_documentos": 181,
    "obra": 168, "fonte_no_texto_dos_documentos": 163, "compras_para_escolher": 147, "bancada_da_busca": 142, "compra_em_andamento": 130,
    "tela_dos_precos": 129, "login_por_secretaria": 126, "python_da_nuvem": 107, "redator_na_nuvem": 100, "envio_unico": 97,
    "pedido_pelo_catalogo": 97, "documentos_da_compra": 93, "documentos_diarios_na_nuvem": 82, "compras_piloto": 80, "requisicao_e_liberacoes": 77,
    "compras_leitor": 72, "ligacao_do_plano": 67, "busca_geral_rapida": 64, "exigencias_do_edital": 64, "precos_firmes": 63, "base_de_leitura": 62,
    "partes_no_banco": 62, "dado_de_teste": 61, "telas_das_liberacoes": 61, "busca_no_texto_dos_documentos": 60, "empresas_consultadas": 60,
    "quem_cria_acessos": 59, "baixar_e_avisos_pela_tela": 56, "pagamentos_do_municipio": 53, "consertos_do_qa": 51, "carga_mapa": 50,
    "senha_esquecida": 49, "conta_dos_precos": 43, "busca_e_custo_do_piloto": 42, "troca_da_senha": 41, "complemento_pela_tela": 40,
    "situacao_mesma_resposta": 40, "registro_das_acoes_da_compra": 39, "respostas_guardadas": 39, "tela_da_compra": 39, "isolamento_pelo_plano": 36,
    "processo_da_compra": 36, "modelo": 35, "dados_do_teste": 34, "orgaos_do_cliente": 34, "pesquisa_de_precos": 34, "normas_por_artigo": 33,
    "sorteio_dos_leitores": 33, "estudo_da_compra_repetida": 32, "perda_do_escrito": 32, "edital": 30, "modelo_em_tres": 30,
    "pedido_comprido_nas_parecidas": 30, "busca_fora_de_contagem": 29, "conexao_da_funcao": 28, "compra_parecida_na_captacao": 27,
    "capa_do_edital": 26, "catalogo_das_normas": 26, "troca_do_dado": 26, "chamadas_de_ia": 25, "conferencia_dos_numeros": 25,
    "encaixe_gabarito": 25, "pacote_de_interface": 25, "verba_com_os_cortes": 25, "compras_pela_lista_da_captacao": 24, "leis_guardadas": 24,
    "preparo_dos_precos": 24, "registro_de_acesso": 24, "leitura_da_ligacao": 23, "sinais_dos_numeros_chegam": 23, "tela_velocidade": 23,
    "exigencias_das_decisoes": 22, "ficha_do_termo": 22, "ressalva_do_juridico": 22, "resumo_do_catalogo": 22, "versoes_e_citadas_das_normas": 22,
    "busca_em_paralelo": 21, "leitura_do_modelo": 21, "porta_do_cpf": 21}.items()}
POR_TESTE = 0.1
EM_SERIE = 100   # os testes em série param os 4 trabalhadores do pedaço 1 por uns 25 segundos
rodou = collections.Counter()   # segundos por arquivo, no processo que comanda os trabalhadores
conta = {"todos": 0, "rodados": 0}


def divide(testes_por_arquivo, partes=PEDACOS):
    """O pedaço de cada arquivo. Do mais demorado ao mais rápido, cada um vai para o pedaço mais leve até ali."""
    peso = {a: SEGUNDOS.get(a, n * POR_TESTE) for a, n in testes_por_arquivo.items()}
    soma, onde = [EM_SERIE] + [0] * (partes - 1), {}
    for a in sorted(peso, key=lambda a: (-peso[a], a)):
        onde[a] = soma.index(min(soma))
        soma[onde[a]] += peso[a]
    return onde


def confere(pasta, versoes):
    """Por que a soma dos pedaços não é a suíte inteira. Lista vazia quando é."""
    erros = []
    for v in versoes:
        partes = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(pathlib.Path(pasta).glob(f"suite-{v}-*.json"))]
        todos, soma = {p["todos"] for p in partes}, sum(p["rodados"] for p in partes)
        if len(partes) != PEDACOS or todos != {soma}:
            erros.append(f"Python {v}: {len(partes)} pedaços de {PEDACOS}, {soma} testes rodados, e a suíte tem {sorted(todos)}")
        for n, p in enumerate(partes, 1):
            print(f"Python {v}, pedaço {n}: {p['rodados']} testes, {sum(p['segundos'].values()):.0f} segundos somados")
        print({a: round(s) for p in partes for a, s in p["segundos"].items() if s >= 20})
    return erros


def pytest_addoption(parser):
    parser.addoption("--pedaco-da-suite", default="1/1")


def pytest_collection_modifyitems(config, items):
    qual, de = map(int, config.getoption("--pedaco-da-suite").split("/"))
    arquivo = {i: i.nodeid.split("::")[0] for i in items if not i.get_closest_marker("em_serie")}
    testes = collections.Counter(arquivo.values())
    onde = divide(testes, de)
    config.hook.pytest_deselected(items=[i for i in items if i not in arquivo or onde[arquivo[i]] != qual - 1])
    items[:] = [i for i in items if i in arquivo and onde[arquivo[i]] == qual - 1]
    items.sort(key=lambda i: -SEGUNDOS.get(arquivo[i], 0))   # o arquivo demorado começa antes, para não acabar sozinho
    if hasattr(config, "workeroutput"):
        config.workeroutput["todos"] = len(arquivo)


pytest_collection_modifyitems.pytest_impl = {"tryfirst": True}   # antes do -m do pytest e do conftest.py


def pytest_testnodedown(node, error):
    conta["todos"] = max(conta["todos"], getattr(node, "workeroutput", {}).get("todos", 0))


def pytest_runtest_logreport(report):
    rodou[report.nodeid.split("::")[0]] += report.duration
    conta["rodados"] += report.when == "setup"   # todo teste passa pelo preparo, também o pulado


def pytest_sessionfinish(session):
    if not hasattr(session.config, "workerinput"):
        pathlib.Path("pedaco_da_suite.json").write_text(json.dumps({**conta, "segundos": rodou}), encoding="utf-8")


if __name__ == "__main__":
    erros = confere(sys.argv[1], sys.argv[2:])
    print("\n".join(erros) or "a soma dos pedaços é a suíte inteira")
    sys.exit(bool(erros))
