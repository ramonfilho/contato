"""A nova tentativa do erro passageiro e a linha de cada rodada (item 0.1.18, Decisão 212, 23/12/2026).

Entrada: chamadas de mentira que estouram o tempo, recusam a conexão ou recusam o dado, e o Postgres de teste.
O que se prova: a primeira chamada estoura o tempo, a segunda passa, e a linha da rodada sai ok com tentativas 2. O erro de dado falha na
primeira vez. A linha presa vira falha. As chaves que faltaram no piloto vão inteiras no erro da linha.
"""
import json
import re
from pathlib import Path

import pytest

from carga_mapa import fontes, laco, pncp, rodada
from contato import (
    compras_contratos,
    conferencia_da_copia,
    config,
    db,
    leitor_da_noite,
    nova_tentativa,
    nuvem,
    registro,
)
from contato.jobs import base
from contato.lambdas import banco, compras_catalogo, compras_copia, compras_leitor
from tests.vizinhos import TempoDoModulo

RAIZ = Path(__file__).resolve().parents[1]
TERRAFORM = RAIZ / "carga_mapa" / "terraform"
TABELA = "historico_de_execucao_dos_programas_com_custo_e_erro"
TEMPO = "QueryCanceled: canceling statement due to statement timeout"
COPIA = "carga-mapa-compras-copia"


@pytest.fixture
def con(banco_url):
    aberta = db.conectar("venda", banco_url)
    yield aberta
    aberta.close()


@pytest.fixture
def pausas(monkeypatch):
    feitas: list[float] = []
    monkeypatch.setattr(rodada, "time", TempoDoModulo(sleep=feitas.append))
    return feitas


def pela_funcao(con):
    """O caminho de verdade até a linha: o pedido passa pela lista de operações da função do banco da captação."""
    def pedir(pedido):
        op = pedido["op"]
        assert op in banco.OPERACOES
        return banco.executar(con, op, {k: v for k, v in json.loads(json.dumps(pedido)).items() if k != "op"})
    return lambda: pedir


def linhas(con):
    return [dict(l) for l in con.execute(f"SELECT job, estado, itens, lidas, gravadas, tentativas, erro, inicio, fim FROM {TABELA} ORDER BY id")]


def que_falha(*falhas):
    """Uma chamada que levanta cada falha, uma por vez, e depois devolve 'passou'."""
    resta = list(falhas)

    def chamar():
        if resta:
            raise resta.pop(0)
        return "passou"
    return chamar


# ---------- a nova tentativa ----------

def test_a_primeira_estoura_o_tempo_a_segunda_passa_e_a_linha_mostra_2_tentativas(con, pausas):
    chamar = que_falha(RuntimeError(f"a captacao recusou contratos.ler_do_cliente: {TEMPO}"))
    assert rodada.rodar(COPIA, lambda: rodada.tentar(chamar, "leitura"), lambda r: (2390, 3), pela_funcao(con)) == "passou"
    assert pausas == [2.0]
    linha, = linhas(con)
    assert (linha["job"], linha["estado"], linha["tentativas"], linha["lidas"], linha["gravadas"], linha["erro"]) == (COPIA, "ok", 2, 2390, 3, None)
    assert linha["inicio"] <= linha["fim"]


def test_tres_repeticoes_com_2_4_e_8_segundos_e_a_quarta_falha_sobe(con, pausas):
    def corpo():
        return rodada.tentar(que_falha(*[RuntimeError(TEMPO)] * 9), "leitura")
    with pytest.raises(RuntimeError, match="statement timeout"):
        rodada.rodar(COPIA, corpo, lambda r: (1, 1), pela_funcao(con))
    assert pausas == [2.0, 4.0, 8.0]
    linha, = linhas(con)
    assert (linha["estado"], linha["tentativas"], linha["lidas"]) == ("falhou", 4, None) and "statement timeout" in linha["erro"]


@pytest.mark.parametrize("motivo", [
    TEMPO, "Sandbox.Timedout: Task timed out after 15.00 seconds", "TimeoutError: The read operation timed out",
    "OperationalError: nao deu para abrir compras: too many connections for role", "ConnectionRefusedError: [Errno 61] Connection refused",
    "invocacao de f falhou: HTTP 503: b''", "PNCP: HTTP 429", "ConnectionResetError: reset"])
def test_o_erro_passageiro_e_repetido(motivo, pausas):
    assert rodada.tentar(que_falha(RuntimeError(motivo)), "x") == "passou" and pausas == [2.0]


@pytest.mark.parametrize("motivo", [
    "EventoInvalido: campo desconhecido", "UniqueViolation: duplicate key", "HTTP 404", "KeyError: 'compras'",
    "OperationalError: nao deu para abrir compras: password authentication failed"])
def test_o_erro_de_dado_ou_de_programa_falha_na_primeira_vez(motivo, pausas):
    with pytest.raises(RuntimeError):
        rodada.tentar(que_falha(RuntimeError(motivo)), "x")
    assert pausas == []


def test_a_repeticao_nao_comeca_quando_a_funcao_esta_no_fim_do_tempo(pausas):
    with pytest.raises(RuntimeError):
        rodada.rodar(COPIA, lambda: rodada.tentar(que_falha(RuntimeError(TEMPO)), "x"), lambda r: (0, 0), lambda: None, lambda: 20_000)
    assert pausas == []


def test_os_pedidos_aos_dois_bancos_usam_a_mesma_regra(monkeypatch, pausas):
    respostas = [{"ok": False, "erro": TEMPO}, {"ok": True, "resultado": 7}] * 4
    monkeypatch.setattr(nuvem, "invocar", lambda funcao, evento, **k: respostas.pop(0))
    from contato import catalogo_federal_nuvem
    from contato import compras_leitor as leitor
    for pedir in (compras_contratos._pedir_a("f"), compras_contratos.pedir_pela_nuvem(config.carregar("compras")),
                  leitor.pedir_ao_piloto("f"), catalogo_federal_nuvem.pedir_ao_piloto("f")):
        assert pedir("contar", {}) == 7
    assert pausas == [2.0] * 4


def test_a_marca_da_recusa_repete_tambem_quando_o_banco_nao_respondeu(pausas):
    """Ela vai pronta, e gravar duas vezes a mesma marca não conta duas recusas."""
    chamar = que_falha(nuvem.NuvemErro("invocacao falhou: TimeoutError"))
    assert nova_tentativa.com_nova_tentativa(lambda op, a: chamar())("recusas_do_portal.guardar", {}) == "passou" and pausas == [2.0]


@pytest.mark.parametrize("op", ["trava_do_leitor.pegar", "leitura_de_imagem.concluir", "leitura_de_imagem.completar_numeros"])
def test_a_trava_e_as_operacoes_que_contam_so_repetem_quando_o_banco_respondeu(pausas, op):
    """A resposta que se perde pode ter gravado, e a repetição contaria duas tentativas numa só."""
    sem_resposta = nova_tentativa.com_nova_tentativa(lambda op, a: que_falha(nuvem.NuvemErro("invocacao falhou: TimeoutError"))())
    with pytest.raises(nuvem.NuvemErro):
        sem_resposta(op, {})
    assert pausas == []
    chamar = que_falha(RuntimeError("recusou: " + TEMPO))
    assert nova_tentativa.com_nova_tentativa(lambda op, a: chamar())(op, {}) == "passou"


def test_o_portal_fora_do_ar_ganha_as_mesmas_pausas():
    dormidas: list[float] = []
    cliente = pncp.Cliente(buscar=lambda url: (503, b""), dormir=dormidas.append, relogio=iter(range(0, 100_000, 5)).__next__)
    with pytest.raises(pncp.FonteFora, match="HTTP 503"):
        cliente.ler_url("u", 1, "x")
    assert cliente.pedidos == 4 and dormidas == [2.0, 4.0, 8.0]


# ---------- a linha da rodada ----------

def test_o_registro_que_falha_nao_derruba_a_rodada(pausas, capsys):
    def caido():
        def pedir(pedido):
            raise RuntimeError("EventoInvalido: operacao 'runs.abrir' fora da lista")
        return pedir
    assert rodada.rodar(COPIA, lambda: "feito", lambda r: (1, 1), caido) == "feito"
    saida = capsys.readouterr()
    assert json.loads(saida.out.splitlines()[0]) == {"rodada_aberta": COPIA} and saida.err.count('"registro_da_rodada": "falhou"') == 2


def test_a_linha_presa_por_mais_do_dobro_do_tempo_maximo_vira_falha(con):
    def abre(job, segundos):
        con.execute(f"INSERT INTO {TABELA} (job, run_id, versao, inicio, estado) VALUES (%s, %s, 'v0', "
                    "to_char((now() - make_interval(secs => %s)) AT TIME ZONE 'America/Sao_Paulo', 'YYYY-MM-DD\"T\"HH24:MI:SS') || '-03:00', 'rodando')",
                    (job, registro.novo_run_id(), segundos))
    abre("carga_pncp_assinatura", 2 * 3600 + 60)   # como as 8 presas desde 13/12
    abre("carga_pncp_assinatura", 2 * 3600 - 60)   # ainda pode estar rodando
    abre("programa_sem_tempo_conhecido", 10 ** 6)
    assert registro.abrir_rodada(con, COPIA, registro.novo_run_id())["presas_fechadas"] == 1
    presa, viva, fora, _nova = linhas(con)
    assert presa["estado"] == "falhou" and "dobro do tempo maximo" in presa["erro"] and presa["fim"]
    assert viva["estado"] == fora["estado"] == "rodando"


def test_abrir_duas_vezes_nao_duplica_e_o_pedido_errado_e_recusado(con):
    run_id = registro.novo_run_id()
    registro.abrir_rodada(con, COPIA, run_id)
    registro.abrir_rodada(con, COPIA, run_id)
    assert len(linhas(con)) == 1
    for errado in ({"programa": "outro", "run_id": run_id}, {"programa": COPIA, "run_id": None}):
        with pytest.raises(registro.PedidoInvalido):
            registro.abrir_rodada(con, **errado)
    for errado in ({"estado": "rodando"}, {"estado": "ok", "lidas": -1}, {"estado": "ok", "tentativas": 0}):
        with pytest.raises(registro.PedidoInvalido):
            registro.fechar_rodada(con, run_id=run_id, **errado)
    with pytest.raises(registro.RegistroErro):
        registro.fechar_rodada(con, run_id=registro.novo_run_id(), estado="ok")


def test_a_copia_que_deixa_chave_de_fora_grava_as_50_chaves_na_linha_da_rodada(con, monkeypatch, pausas):
    chaves = [["tce_mg", f"3118601-2026-CONTRATO-{n:05d}-0001"] for n in range(60)]
    falta = conferencia_da_copia.faltas({"contratos": {"enviadas": 2390, "no_piloto": 2330, "faltam": chaves[:50], "total_que_falta": 60}})

    def rotina(instancia):
        raise rodada.com_contagens(compras_contratos.CopiaFalhou(f"contratos: {falta}"),
                                   {"contratos_lidos": 2390, "contratos_novos": 1, "contratos_mudados": 2, "compras": {"compras_lidas": 35, "novas": 4}})
    monkeypatch.setattr(compras_contratos, "rotina", rotina)
    monkeypatch.setattr(compras_copia.vetor_de_sentido, "preencher", lambda pedir: {"feitos": 0})
    pedir = pela_funcao(con)()
    monkeypatch.setattr(nova_tentativa.nuvem, "invocar", lambda funcao, pedido, **k: {"ok": True, "resultado": pedir(pedido)})
    monkeypatch.setenv(nuvem.VARIAVEL_LAMBDA, COPIA)
    with pytest.raises(RuntimeError, match="faltam 60 de 2390 contratos"):
        compras_copia.handler({"op": "copiar"}, None)
    linha, = linhas(con)
    assert (linha["job"], linha["estado"], linha["lidas"], linha["gravadas"]) == (COPIA, "falhou", 2425, 7)
    assert all("/".join(c) in linha["erro"] for c in chaves[:50]) and "/".join(chaves[50]) not in linha["erro"]


def test_o_toque_e_as_operacoes_a_mao_da_copia_nao_deixam_linha():
    assert compras_copia._programa({"op": "copiar"}) == compras_copia._programa(None) == COPIA
    assert {compras_copia._programa({"op": op}) for op in (compras_copia.OP_ACORDAR, compras_copia.OP_CALCULAR, compras_copia.OP_PREENCHER)} == {None}


def test_as_contagens_de_cada_programa_do_piloto():
    assert compras_catalogo._linhas({"resultado": {"servico": {"situacao": "ja_carregada"}, "material": {
        "linhas_no_arquivo": 300, "novos": 2, "alterados": 3, "fora_do_arquivo": 1}}}) == (300, 6)
    pagamentos = {"linhas_lidas": 900, "meses": [{"novos": 1, "mudados": 2, "zerados": 0}, {"novos": 4, "mudados": 0, "zerados": 1}]}
    assert compras_leitor._linhas({"resultado": pagamentos}) == compras_leitor._linhas(pagamentos) == (900, 8)
    assert compras_leitor._linhas({"planos": [{"itens_lidos": 580, "novos": 1, "alterados": 1, "retirados": 0}]}) == (580, 2)
    assert leitor_da_noite._linhas({"arquivos": {"arquivos_baixados": 5, "textos_gravados": 4}, "imagem": {"documentos": 2, "lidos": 1}}) == (7, 5)


def test_no_mac_a_rodada_nao_deixa_linha_no_banco_do_ar(monkeypatch):
    monkeypatch.delenv(nuvem.VARIAVEL_LAMBDA, raising=False)
    monkeypatch.delenv(nova_tentativa.VARIAVEL_DO_CONTEINER, raising=False)
    assert nova_tentativa.registro_na_captacao() is None


def test_o_programa_do_conteiner_repete_a_conexao_recusada_e_grava_as_contagens(banco_url, monkeypatch, pausas):
    abrir, vezes = base.abrir_banco, []

    def recusa_uma_vez(cfg, url):
        vezes.append(1)
        if len(vezes) == 1:
            raise db.OperationalError("nao deu para abrir contato-venda: connection refused")
        return abrir(cfg, url)
    monkeypatch.setattr(base, "abrir_banco", recusa_uma_vez)
    assert base.executar("vazio", lambda cfg, con: base.Itens(5, lidas=9, gravadas=5), ["--instancia", "venda", "--banco", banco_url]) == 0
    con = db.conectar("venda", banco_url)
    linha, = linhas(con)
    con.close()
    assert (linha["estado"], linha["itens"], linha["lidas"], linha["gravadas"], linha["tentativas"]) == ("ok", 5, 9, 5, 2) and pausas == [2.0]


def test_a_comparacao_do_relogio_deixa_linha_e_a_da_copia_nao(con):
    banco.executar(con, "contratos.comparar_entre_fontes", {"limite": 10})
    banco.executar(con, "contratos.comparar_entre_fontes", {"limite": 10, "fonte": "tce_mg", "outra_fonte": "pncp", "cnpjs": ["18715508000131"]})
    linha, = linhas(con)
    assert (linha["job"], linha["estado"], linha["lidas"], linha["tentativas"]) == ("carga-mapa-comparacao-entre-fontes", "ok", 0, 1)


# ---------- a nuvem ----------

def test_nenhum_relogio_nem_funcao_tem_nova_tentativa_da_aws():
    achadas = {(a.name, v) for a in TERRAFORM.glob("*.tf") for v in re.findall(r"maximum_retry_attempts\s*=\s*(\d+)", a.read_text(encoding="utf-8"))}
    assert achadas and {v for _, v in achadas} == {"0"}


def test_o_tempo_maximo_de_cada_programa_e_o_da_funcao_no_terraform():
    tudo = "\n".join(a.read_text(encoding="utf-8") for a in TERRAFORM.glob("*.tf"))
    nomes = dict(re.findall(r'(nome_\w+)\s*=\s*"\$\{var\.prefixo\}-([\w-]+)"', tudo))
    tempos = {}
    for corpo in re.findall(r'resource "aws_lambda_function" "\w+" \{(.+?)\n\}', tudo, re.DOTALL):
        nome = re.search(r"function_name\s*=\s*local\.(\w+)", corpo).group(1)
        tempos["carga-mapa-" + nomes[nome]] = re.search(r"\btimeout\s*=\s*(\S+)", corpo).group(1)
    assert tempos["carga-mapa-laco-pncp"] == "local.limite_laco_s"  # min(600, ...)
    for programa, segundos in registro.TEMPO_MAXIMO_S.items():
        funcao = programa.split(" ")[0]
        if funcao in tempos and funcao != "carga-mapa-laco-pncp":
            assert tempos[funcao] == str(segundos), programa
    entradas = "\n".join((RAIZ / "carga_mapa" / f"{n}.py").read_text(encoding="utf-8") for n in ("laco", "leitor_lento", "prorrogacao", "leitura_do_modelo"))
    decorados = set(re.findall(r'@rodada\.registrada\("([\w-]+)"', entradas))
    assert len(decorados) == 6 and entradas.count("@rodada.registrada(") == 7 and decorados <= registro.PROGRAMAS
    pelo_evento = {laco._programa_da_reserva(e) for e in ({}, {"dia": "20261224"}, {"hoje": True}, None)}
    pelo_evento |= {compras_leitor._programa({"op": op}) for op in compras_leitor.compras_leitor.OPERACOES}
    pelo_evento |= {compras_leitor._programa({"op": "plano.rotina", "modo": modo}) for modo in compras_leitor.compras_leitor.MODOS}
    assert len(pelo_evento) == 2 + 4 + 1 and pelo_evento | {leitor_da_noite.PROGRAMA, *fontes.NO_REGISTRO.values()} <= registro.PROGRAMAS


def test_o_programa_que_nao_rodou_avisa_pelo_mesmo_e_mail_e_a_janela_cabe_no_limite_da_aws():
    tf = (TERRAFORM / "programa_que_nao_rodou.tf").read_text(encoding="utf-8")
    assert set(re.findall(r'^resource "(\w+)"', tf, re.MULTILINE)) == {"aws_cloudwatch_metric_alarm", "aws_cloudwatch_log_metric_filter"}
    assert tf.count("alarm_actions       = [aws_sns_topic.alerta.arn]") == 2 == tf.count('treat_missing_data  = "breaching"')
    horas = [int(h) for h in re.findall(r"horas\s*= (\d+)", tf)]
    assert len(horas) == 10 and max(horas) * 3600 <= 604_800
    for programa in re.findall(r'rodada = "([^"]+)"', tf):   # o filtro conta a linha que o programa escreve
        assert programa in registro.PROGRAMAS


def test_o_modulo_da_regra_vai_em_toda_imagem_e_em_todo_zip():
    docker = (RAIZ / "carga_mapa" / "Dockerfile").read_text(encoding="utf-8")
    assert [linha.count("rodada.py") for linha in docker.splitlines() if linha.startswith("COPY __init__.py")] == [1, 1]
    assert '"rodada.py", *leitores' in (RAIZ / "scripts" / "aws" / "montar_pacote_lambda.sh").read_text(encoding="utf-8")
    fonte = (RAIZ / "carga_mapa" / "rodada.py").read_text(encoding="utf-8")
    assert not re.search(r"^from (contato|carga_mapa)", fonte, re.MULTILINE)
