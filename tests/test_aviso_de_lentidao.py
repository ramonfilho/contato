"""O aviso de lentidão (contato/aviso_de_lentidao.py): a tela anota a página lenta, e o toque de 5 em 5 minutos manda um e-mail só.

Entrada: linhas de registro de mentira, um relógio parado e a tela com uma resposta que demora. Nada fala com a nuvem.
O que acontece: cada teste confere quando o e-mail sai, o que ele diz, o que a tela escreve e o pedido que vai ao CloudWatch.
Saída: o aviso que se repete, que cala a primeira lentidão, que se perde numa falha, que leva o texto da busca ao registro ou que segura o toque das cópias reprova."""
import contextlib
import io
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from contato import aviso_de_lentidao as aviso, copias_do_sentido, tela_do_piloto as tela
from contato.lambdas import compras_copia

RAIZ = Path(__file__).resolve().parents[1]
DEZ_E_CINCO = datetime(2027, 1, 4, 10, 5, tzinfo=aviso.BRASILIA).timestamp()
TOQUE = DEZ_E_CINCO + 300 + aviso.FOLGA_S          # o que lê das 10:05 às 10:10
BUSCA = '[pagina-lenta] {"tela": "Busca geral", "s": 6.83}'
PEDIDO = '[pagina-lenta] {"tela": "Novo pedido", "s": 3.1}'
ESPERA = "[conexao] o teto estava cheio: esperou 4.07 s"
RECUSA = "[envio-de-email] nao saiu: MessageRejected"


class Nuvem:
    """O registro das funções e o tópico dos avisos, de mentira. A linha que o aviso escreve fica no registro dele, como no ar."""

    def __init__(self, *linhas):
        self.linhas, self.minhas, self.emails = list(linhas), [], []

    def toque(self, agora, cai_a_leitura=False, cai_o_envio=False):
        def ler(grupos, frases, inicio, fim):
            minhas = aviso.MEU_REGISTRO in grupos
            if cai_a_leitura and not minhas:
                raise RuntimeError("ThrottlingException")
            return [(t, x) for t, x in (self.minhas if minhas else self.linhas) if inicio <= t < fim]

        def mandar(*email):
            if cai_o_envio:
                raise RuntimeError("o tópico não respondeu")
            self.emails.append(email)

        with contextlib.redirect_stdout(io.StringIO()) as dito:
            resultado = aviso.conferir(agora=lambda: agora, ler=ler, mandar=mandar)
        self.minhas.append((agora, dito.getvalue()))
        return resultado


@pytest.fixture(autouse=True)
def topico(monkeypatch):
    monkeypatch.setenv(aviso.VARIAVEL_DO_TOPICO, "arn:de:mentira")


def test_a_primeira_lentidao_manda_um_email_com_os_numeros():
    nuvem = Nuvem((DEZ_E_CINCO + 1, BUSCA), (DEZ_E_CINCO + 2, BUSCA), (DEZ_E_CINCO + 299, PEDIDO), (DEZ_E_CINCO + 3, ESPERA))
    r = nuvem.toque(TOQUE)
    assert (r["lentas"], r["esperas"], r["mandou"], r["lido_ate"]) == (3, 1, True, DEZ_E_CINCO + 300)
    [(assunto, corpo)] = nuvem.emails
    assert assunto == "Sistema de compras de Contagem lento agora"
    assert "ficou lento entre 10:05 e 10:10 de 04/01/2027" in corpo
    assert "3 páginas passaram de 3 segundos, e a mais demorada levou 6,8. As telas: Busca geral (2), Novo pedido (1)." in corpo
    assert "1 consulta esperou uma vaga no banco de dados" in corpo and "4,1 segundos" in corpo and "mais gente usando" in corpo


def test_so_a_espera_por_vaga_avisa_que_o_uso_chegou_perto_do_limite():
    nuvem = Nuvem((DEZ_E_CINCO + 3, ESPERA))
    nuvem.toque(TOQUE)
    [(assunto, corpo)] = nuvem.emails
    assert assunto == "Sistema de compras de Contagem perto do limite de uso" and "chegou perto do limite de uso" in corpo and "páginas" not in corpo


@pytest.mark.parametrize("linhas, emails", [
    ([], 0),
    ([BUSCA], 1),
    ([BUSCA, BUSCA, BUSCA], 1),                                       # a lentidão que continua
    ([BUSCA, None, None, None, None, BUSCA], 1),                      # a que volta 25 minutos depois ainda é a mesma
    ([BUSCA, None, None, None, None, None, BUSCA], 2),                # a que volta depois de 30 minutos quietos
    ([BUSCA, ESPERA, ESPERA], 2),                                     # a página lenta solta não cala a crise, e a crise que continua não repete
    ([BUSCA, [BUSCA] * 5, [BUSCA] * 5], 2),                           # a crise em que ninguém espera vaga: muitas páginas lentas de uma vez
    ([ESPERA, BUSCA, [BUSCA] * 5], 1),                                # a crise já avisada cala a lentidão que vem dela
])
def test_quantos_emails_saem_com_uma_linha_ou_uma_leva_a_cada_5_minutos(linhas, emails):
    nuvem = Nuvem()
    for n, leva in enumerate(linhas):
        nuvem.linhas += [(DEZ_E_CINCO + 300 * n + 1, x) for x in (leva if isinstance(leva, list) else [leva] if leva else [])]
        nuvem.toque(TOQUE + 300 * n)
    assert len(nuvem.emails) == emails


def test_a_pagina_lenta_a_cada_25_minutos_nao_cala_a_crise_das_14_horas():
    """O defeito que a conferência achou em 27/12/2026: a solta renovava o silêncio, e a crise começava sem aviso nenhum."""
    soltas = [(DEZ_E_CINCO + 1500 * n, PEDIDO) for n in range(9)]
    crise = [(DEZ_E_CINCO + 13_500 + n, BUSCA) for n in range(400)]
    nuvem = Nuvem(*soltas, *crise)
    for n in range(60):
        nuvem.toque(TOQUE + 300 * n)
    assert [assunto for assunto, _ in nuvem.emails] == [aviso.ASSUNTO_LENTO] * 2
    assert "se piorar" in nuvem.emails[0][1] and "se piorar" not in nuvem.emails[1][1]


@pytest.mark.parametrize("falha", [{"cai_a_leitura": True}, {"cai_o_envio": True}, None])
def test_a_falha_no_comeco_da_crise_nao_perde_o_email_dela(falha):
    """A leitura que cai, o envio que cai e o toque que não aconteceu: o toque seguinte lê desde onde o último certo parou."""
    nuvem = Nuvem((DEZ_E_CINCO + 5, ESPERA), *[(DEZ_E_CINCO + 200 + 10 * n, BUSCA) for n in range(60)])
    nuvem.toque(TOQUE - 300)
    if falha:
        assert set(nuvem.toque(TOQUE, **falha)) == {"erro"} and nuvem.emails == []
    nuvem.toque(TOQUE + 300)
    nuvem.toque(TOQUE + 600)
    assert len(nuvem.emails) == 1 and "entre 10:05 e 10:15" in nuvem.emails[0][1]


def _arquivo(segundo, quem, tela="Pesquisa de preços"):
    return DEZ_E_CINCO + segundo, f'{aviso.ARQUIVO} {{"tela": "{tela}", "quem": "{quem}"}}'


def test_cada_pessoa_gera_ate_tres_avisos_de_arquivo_por_hora_e_o_resto_fica_so_no_registro():
    """Uma pessoa pede um arquivo que falha a cada 5 minutos, das 10:05 às 11:15. Só os 3 primeiros de cada hora do relógio viram e-mail, e o de outra pessoa sai sempre."""
    nuvem = Nuvem(*(_arquivo(60 + 300 * n, "a1") for n in range(14)), _arquivo(61 + 300 * 8, "b2", "Custo de IA"))
    for n in range(15):
        nuvem.toque(TOQUE + 300 * n)
    assert [c.split(" de ")[0].removeprefix("Entre ") + (", a outra" if "Custo de IA" in c else "") for _, c in nuvem.emails] == [
        "10:05 e 10:10", "10:10 e 10:15", "10:15 e 10:20", "10:45 e 10:50, a outra", "11:00 e 11:05", "11:05 e 11:10", "11:10 e 11:15"]
    assert "Custo de IA (1)" in nuvem.emails[3][1] and "Pesquisa de preços" not in nuvem.emails[3][1]


def test_a_leva_de_avisos_da_mesma_pessoa_conta_so_ate_o_limite_e_o_email_diz_isso():
    nuvem = Nuvem(*(_arquivo(n, "a1") for n in range(1, 9)), _arquivo(20, "b2"))
    nuvem.toque(TOQUE)
    [(assunto, corpo)] = nuvem.emails
    assert assunto == aviso.ASSUNTO_ARQUIVO and "Pesquisa de preços (4)" in corpo and "até 3 avisos por hora" in corpo and "continua pedindo" not in corpo


def test_a_publicacao_no_meio_da_lentidao_nao_repete_o_email():
    nuvem = Nuvem(*[(DEZ_E_CINCO + 10 * n, BUSCA) for n in range(60)])
    for quando in (TOQUE, TOQUE + 5, TOQUE + 40, TOQUE + 95, TOQUE + 300):          # o relógio, e a publicação que chama a mesma operação
        nuvem.toque(quando)
    assert len(nuvem.emails) == 1


def test_o_codigo_da_senha_que_o_servico_de_email_recusou_vira_email_para_a_equipe():
    nuvem = Nuvem((DEZ_E_CINCO + 1, RECUSA), (DEZ_E_CINCO + 9, RECUSA), (DEZ_E_CINCO + 20, "[envio-de-email] nao saiu: ConnectTimeoutError"))
    r = nuvem.toque(TOQUE)
    assert (r["recusas"], r["mandou_a_recusa"], r["lentas"], r["mandou"]) == (3, True, 0, False)
    [(assunto, corpo)] = nuvem.emails
    assert assunto == "Sistema de compras de Contagem sem mandar e-mail de senha esquecida"
    assert "recusou 3 e-mails com o código da senha esquecida entre 10:05 e 10:10 de 04/01/2027" in corpo and "MessageRejected (2), ConnectTimeoutError (1)." in corpo


@pytest.mark.parametrize("minutos, emails", [([0], 1), ([0, 5, 10, 15, 20, 25, 30, 35, 40], 1), ([0, 45], 2)], ids=["uma", "sem parar", "outra depois de 45 minutos"])
def test_a_recusa_que_continua_nao_manda_outro_email(minutos, emails):
    nuvem = Nuvem(*[(DEZ_E_CINCO + 60 * m + 1, RECUSA) for m in minutos])
    for n in range(10):
        nuvem.toque(TOQUE + 300 * n)
    assert len(nuvem.emails) == emails


def test_a_lentidao_nao_cala_a_recusa_nem_a_recusa_a_lentidao():
    for primeira, segunda in ((BUSCA, RECUSA), (RECUSA, BUSCA)):
        nuvem = Nuvem((DEZ_E_CINCO + 1, primeira), (DEZ_E_CINCO + 301, primeira), (DEZ_E_CINCO + 302, segunda))
        nuvem.toque(TOQUE)
        nuvem.toque(TOQUE + 300)
        assert {assunto for assunto, _ in nuvem.emails} == {aviso.ASSUNTO_LENTO, aviso.ASSUNTO_RECUSA} and len(nuvem.emails) == 2


def test_a_recusa_e_a_lentidao_no_mesmo_toque_vao_num_email_so_e_o_envio_que_falha_nao_perde_nenhuma():
    nuvem = Nuvem((DEZ_E_CINCO + 1, BUSCA), (DEZ_E_CINCO + 2, RECUSA))
    nuvem.toque(TOQUE - 300)
    assert "erro" in nuvem.toque(TOQUE, cai_o_envio=True) and nuvem.emails == []
    nuvem.toque(TOQUE + 300)
    nuvem.toque(TOQUE + 600)
    [(assunto, corpo)] = nuvem.emails
    assert assunto == aviso.ASSUNTO_RECUSA and "recusou 1 e-mail com o código" in corpo and "1 página passou de 3 segundos" in corpo


def test_o_erro_vai_ao_registro_e_nao_sobe():
    nuvem = Nuvem((DEZ_E_CINCO, BUSCA))
    assert nuvem.toque(TOQUE, cai_a_leitura=True) == {"erro": "RuntimeError: ThrottlingException"}
    assert "[aviso-de-lentidao]" in nuvem.minhas[0][1] and nuvem.emails == []


def test_o_email_segue_a_escrita_do_ramon_e_o_assunto_cabe_no_sns():
    for linhas in ([BUSCA, ESPERA], [PEDIDO], [ESPERA], [BUSCA] * 6):
        assunto, corpo = aviso.email(linhas, DEZ_E_CINCO, DEZ_E_CINCO + 300)
        assert assunto.isascii() and len(assunto) < 100 and "\n" not in assunto
        assert not re.search("[;\u2013\u2014]", corpo)
    assunto, corpo = aviso.email_da_recusa([RECUSA], DEZ_E_CINCO, DEZ_E_CINCO + 300)
    assert assunto.isascii() and len(assunto) < 100 and not re.search("[;\u2013\u2014]", corpo)


@pytest.fixture
def aws(monkeypatch):
    """O boto3 de mentira: guarda cada pedido, a configuração do cliente, e devolve duas páginas de linhas."""
    pedidos = []

    def cliente(servico, config):
        def paginate(**pedido):
            pedidos.append(("ler", config, pedido))
            yield {"events": [{"timestamp": pedido["startTime"], "message": BUSCA}]}
            yield {"events": [{"timestamp": pedido["endTime"], "message": BUSCA}]}
        return SimpleNamespace(get_paginator=lambda nome: SimpleNamespace(paginate=paginate), publish=lambda **pedido: pedidos.append(("mandar", config, pedido)))

    boto3, botocore, config = ModuleType("boto3"), ModuleType("botocore"), ModuleType("botocore.config")
    boto3.client, config.Config = cliente, dict
    for nome, modulo in (("boto3", boto3), ("botocore", botocore), ("botocore.config", config)):
        monkeypatch.setitem(sys.modules, nome, modulo)
    return pedidos


def test_o_pedido_ao_cloudwatch_leva_a_hora_em_milesimos_e_a_linha_volta_em_segundos(aws):
    linhas = aviso._ler_do_registro(aviso.REGISTROS, (aviso.MARCA, aviso.ESPERA), DEZ_E_CINCO, DEZ_E_CINCO + 300)
    assert [p["logGroupName"] for _, _, p in aws] == list(aviso.REGISTROS)
    for _, _, pedido in aws:
        assert pedido["startTime"] == 1_799_067_900_000 and pedido["endTime"] == 1_799_068_199_999          # 04/01/2027, de 10:05:00.000 a 10:09:59.999
        assert pedido["filterPattern"] == '?"[pagina-lenta]" ?"o teto estava cheio: esperou"'
    assert len(linhas) == 4 and linhas[0] == (DEZ_E_CINCO, BUSCA) and linhas[1][0] == DEZ_E_CINCO + 299.999


def test_a_nuvem_que_nao_responde_segura_o_toque_por_segundos_e_nao_por_minutos(aws, monkeypatch):
    aviso._ler_do_registro([aviso.MEU_REGISTRO], [aviso.MINHA], 0, 1)
    aviso._mandar("assunto", "corpo")
    assert [feito for feito, _, _ in aws] == ["ler", "mandar"]
    for _, config, _ in aws:
        assert config["retries"]["total_max_attempts"] == 1 and config["connect_timeout"] + config["read_timeout"] <= 11
    relogio = iter([0.0, aviso.PRAZO_S + 1.0])                              # a primeira página já passou do prazo: fica o que veio
    monkeypatch.setattr(aviso, "time", SimpleNamespace(monotonic=lambda: next(relogio)))
    assert len(aviso._ler_do_registro(aviso.REGISTROS, [aviso.MARCA], 0, 1)) == 1


@pytest.mark.parametrize("rota, acao, segundos, tela_anotada", [
    ("/", "", 2.71, "Início"), ("/busca", "", 2.71, "Busca geral"), ("/busca", "", 2.7, None), ("/compras-parecidas", "buscar", 5.0, "Compras parecidas"),
    ("/compras-parecidas", "de_fora", 9.0, None), ("/compras-parecidas", "conferir", 9.0, None), ("/fornecedores", "outros_orgaos", 9.0, None),
    ("/completar", "modelo", 9.0, None), ("/completar", "medidas", 9.0, None), ("/completar", "linha", 9.0, None), ("/completar", "confirmar", 9.0, "Complete o pedido"),
    ("/pedido", "linha", 9.0, "Novo pedido"), ("/no-ar", "", 9.0, None), ("/static/tela.js", "", 9.0, None), ("/nova/Maria da Silva", "", 9.0, "Outra página")])
def test_so_conta_o_pedido_em_que_a_pessoa_espera(rota, acao, segundos, tela_anotada, capsys):
    aviso.anotar(rota, acao, segundos)
    dito = capsys.readouterr().out
    assert dito == (f'[pagina-lenta] {{"tela": "{tela_anotada}", "s": {segundos}}}\n' if tela_anotada else "")


def test_todo_endereco_que_a_tela_atende_tem_nome_no_aviso():
    """O defeito que a conferência achou em 27/12/2026: a lista dizia /inicio, e a Início é a /. Tela nova: ponha o nome dela em aviso_de_lentidao.TELAS."""
    fonte = Path(tela.__file__).read_text(encoding="utf-8")
    enderecos = {r for trecho in re.findall(r"rota (?:==|in) (\(?\"/[^)\n:]*)", fonte) for r in re.findall(r'"(/[a-z-]*)"', trecho)} | set(getattr(tela, "PAGINAS_DA_COMPRA", {}))
    assert {"/", "/entrar", "/busca", "/pedido"} <= enderecos
    sem_nome = {r for r in enderecos if r not in aviso.TELAS and not r.startswith(aviso.SEM_PAGINA)} - {"/sair"}
    assert not sem_nome, f"sem nome no aviso de lentidão, e saem como {aviso.OUTRA}: {sorted(sem_nome)}"


@pytest.mark.parametrize("cai", [False, True])
def test_a_tela_anota_a_pagina_lenta_sem_o_texto_da_pessoa(cai, monkeypatch, capsys):
    comeco = [100.0]                                  # a primeira leitura do relógio é a da chegada do pedido
    monkeypatch.setattr(tela, "time", SimpleNamespace(monotonic=lambda: comeco.pop() if comeco else 106.83, time=time.time))      # só o relógio da tela
    monkeypatch.setenv(tela.VARIAVEL_SEGREDO, "s" * 32)
    monkeypatch.setenv(tela.VARIAVEL_FUNCAO, "banco")
    monkeypatch.setattr(tela, "repasse_confere", lambda *a: True)
    monkeypatch.setattr(tela, "_fonte_do_container", lambda f: None)

    def tratar(*a, **k):
        if cai:
            raise tela.FonteIndisponivel("o teto estava cheio")
        return {"statusCode": 200}

    monkeypatch.setattr(tela, "tratar", tratar)
    r = tela.handler({"rawPath": f"{tela.BASE_PADRAO}/busca", "rawQueryString": "q=segredo", "requestContext": {"http": {"method": "GET"}}})
    dito = capsys.readouterr().out
    assert r["statusCode"] == (503 if cai else 200) and BUSCA in dito and "segredo" not in dito


@pytest.mark.parametrize("consulta, anota", [("processo=7", True), ("processo=7&pedaco=1&depois_de=3", False), ("processo=7&prepara=1", False), ("processo=7&chegaram=1&esperam=2-3", False)])
def test_o_que_a_pagina_busca_sozinha_nao_conta(consulta, anota, capsys):
    tela._anotar_a_lenta({"rawPath": f"{tela.BASE_PADRAO}/precos", "rawQueryString": consulta, "requestContext": {"http": {"method": "GET"}}}, tela.BASE_PADRAO, 9.0)
    assert ("Pesquisa de preços" in capsys.readouterr().out) is anota


def test_o_toque_confere_a_lentidao_mesmo_quando_as_copias_sao_recusadas(monkeypatch):
    ordem = []
    monkeypatch.setattr(aviso, "conferir", lambda: ordem.append("aviso"))

    def recusa():
        ordem.append("copias")
        raise copias_do_sentido.CopiasRecusadas("banco: 403")

    monkeypatch.setattr(copias_do_sentido, "acordar", recusa)
    with pytest.raises(copias_do_sentido.CopiasRecusadas):
        compras_copia.handler({"op": "copias_do_sentido.acordar"})
    assert ordem == ["aviso", "copias"]


def test_a_nuvem_deixa_ler_os_tres_registros_e_mandar_no_topico_que_ja_existe():
    tf = (RAIZ / "carga_mapa/terraform/compras_copia.tf").read_text(encoding="utf-8")
    le = tf[tf.index('"LeOQueFicouLento"'):tf.index('"MandaOAvisoDeLentidao"')]
    assert 'actions   = ["logs:FilterLogEvents"]' in le and '"*"' not in le
    assert set(re.findall(r"log_group\.(\w+)", le)) == {"compras_tela", "compras_banco", "compras_copia"}
    assert "CONTATO_TOPICO_DO_ALERTA  = aws_sns_topic.alerta.arn" in tf
    from contato import conexao_da_funcao
    fonte = Path(conexao_da_funcao.__file__).read_text(encoding="utf-8")
    assert f"{aviso.ESPERA} " in fonte                # a frase que ele procura é a que a função do banco escreve
    copias = {f.nome for f in copias_do_sentido.FUNCOES.values()}
    assert {r.removeprefix("/aws/lambda/") for r in aviso.REGISTROS} <= copias and aviso.MEU_REGISTRO.endswith("-compras-copia")


def _da_ia(segundo, passo="novo_pedido", tarefa="pergunta_sem_nome", estado=aviso.FALHOU, chega=1, **mais):
    """A linha como contato/chamadas_de_ia.py a escreve: ela chega ao registro um pouco depois da hora da chamada."""
    hora = datetime.fromtimestamp(DEZ_E_CINCO + segundo, aviso.BRASILIA).isoformat(timespec="seconds")
    return DEZ_E_CINCO + segundo + chega, f"{aviso.DA_IA} {json.dumps({'passo': passo, 'tarefa': tarefa, 'hora': hora, 'estado': estado, **mais})}"


def _toques(nuvem, quantos, comeco=0):
    for n in range(comeco, comeco + quantos):
        nuvem.toque(TOQUE + 300 * n)


@pytest.mark.parametrize("segundos, emails", [
    ([10, 200], 0),                       # 2 falhas em 5 minutos
    ([10, 100, 200], 1),                  # 3 falhas em 5 minutos
    ([10, 610, 1190], 0),                 # 3 espalhadas em 20 minutos
    ([10, 160, 311], 0),                  # 3 em 5 minutos e 1 segundo
    ([200, 290, 310], 1),                 # 3 em 5 minutos, divididas entre dois toques
    ([10, 20, 30, 400, 800, 1200], 1),    # a que continua não manda outro
    ([10, 20, 30, 1900, 1910, 1920], 2),  # a que volta depois de 30 minutos
])
def test_a_ia_avisa_com_3_falhas_em_5_minutos(segundos, emails):
    nuvem = Nuvem(*[_da_ia(s) for s in segundos])
    _toques(nuvem, 8)
    assert [assunto for assunto, _ in nuvem.emails] == [aviso.ASSUNTO_IA] * emails


def test_o_email_da_ia_diz_a_parte_quantas_falhas_desde_quando_e_o_que_a_pessoa_ve():
    nuvem = Nuvem(_da_ia(10), _da_ia(70), _da_ia(80, "compras_parecidas", "escolha_da_compra"), _da_ia(130))
    r = nuvem.toque(TOQUE)
    [(assunto, corpo)] = nuvem.emails
    assert assunto == "IA do sistema de compras de Contagem parou de responder" and assunto.isascii() and len(assunto) <= 100
    assert "falhou 4 vezes desde as 10:05 de 04/01/2027" in corpo
    assert "Item do Novo pedido: 3 falhas, desde as 10:05. Enquanto isso, a linha mostra os itens que o programa comum achou" in corpo
    assert "Compras parecidas: 1 falha, desde as 10:06. Enquanto isso," in corpo
    assert (r["falhas_da_ia"], r["mandou_a_ia"], r["lentas"], r["mandou"]) == (4, True, 0, False)


def test_a_parte_que_falha_o_dia_todo_nao_esconde_a_outra_que_parou_depois():
    o_item = [_da_ia(60 * n) for n in range(60)]
    os_precos = [_da_ia(2400 + n, "pesquisa_de_precos", "mesmo_item_do_preco") for n in range(30)]
    nuvem = Nuvem(*o_item, *os_precos)
    _toques(nuvem, 13)
    assert len(nuvem.emails) == 2 and "Pesquisa de preços" not in nuvem.emails[0][1] and "Pesquisa de preços: 30 falhas, desde as 10:45" in nuvem.emails[1][1]


def test_a_ia_parada_nao_cala_a_lentidao_nem_a_lentidao_a_ia_e_o_envio_que_cai_nao_perde_o_email():
    nuvem = Nuvem((DEZ_E_CINCO + 1, BUSCA), _da_ia(301), _da_ia(302), _da_ia(303), (DEZ_E_CINCO + 2400, BUSCA))
    nuvem.toque(TOQUE)
    assert set(nuvem.toque(TOQUE + 300, cai_o_envio=True)) == {"erro"}
    _toques(nuvem, 8, 2)
    assert [assunto for assunto, _ in nuvem.emails] == [aviso.ASSUNTO_LENTO, aviso.ASSUNTO_IA, aviso.ASSUNTO_LENTO]


def test_os_dois_no_mesmo_toque_saem_num_email_so():
    nuvem = Nuvem((DEZ_E_CINCO + 1, BUSCA), _da_ia(1), _da_ia(2), _da_ia(3))
    nuvem.toque(TOQUE)
    [(assunto, corpo)] = nuvem.emails
    assert assunto == aviso.ASSUNTO_IA and "falhou 3 vezes" in corpo and "ficou lento entre" in corpo


def test_a_consulta_acima_do_teto_de_custo_avisa_uma_vez():
    nuvem = Nuvem(*[_da_ia(60 * n, "compras_de_outros_orgaos", "escolha_em_outros_orgaos", aviso.PASSOU_DO_CUSTO, usd=0.0123) for n in range(20)])
    _toques(nuvem, 5)
    [(assunto, corpo)] = nuvem.emails
    assert assunto == aviso.ASSUNTO_CUSTO and assunto.isascii()
    assert "5 consultas passaram de 1 centavo de dólar" in corpo and "1,2 centavos" in corpo and "Compras parecidas de outros órgãos (5)" in corpo


def test_toda_parte_com_nome_diz_o_que_a_pessoa_ve_sem_a_ia():
    from contato import juiz_da_base_de_leitura as juiz, juiz_dos_precos  # noqa: F401 - o segundo põe as perguntas dele no primeiro
    assert set(juiz.TAREFAS.values()) <= set(aviso.PELA_PERGUNTA)          # pergunta nova: ponha o nome dela em aviso_de_lentidao.PELA_PERGUNTA
    assert {*aviso.PELA_PERGUNTA.values(), *aviso.PELO_PASSO.values()} == set(aviso.SEM_A_IA)
