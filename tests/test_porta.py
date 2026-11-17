"""O aceite da 3.6 (roadmap): a primeira captura de um órgão cria pelo menos uma porta antes de existir mensagem,
a ordem é a do Permaneo, e a porta seguinte abre depois de falha ou de 4 dias úteis sem resposta.

As portas são gravadas direto no banco de teste, como as fontes da fase 0 gravam (receita.carregar põe setor
institucional e origem receita, e ordem fica nula). Nada aqui usa rede. Nenhum nome de teste cita uma instância,
porque o caminho do tmp_path leva o nome do teste e a guarda leria a palavra."""
import datetime as dt

import pytest

from contato import db, envio, nao_contatar
from contato.jobs import base, levantamento

CNPJ = "11111111000111"
OUTRO = "22222222000122"
SEGUNDA = "2026-11-30T09:12:00-03:00"  # uma segunda-feira


def _cidade(con):
    with db.escrever(con):
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3106200', 'Exemplopolis', 'MG')")
        con.execute("INSERT INTO conta_envio (id, canal, identificador) VALUES (1, 'email', 'vendas@exemplo.com.br')")


def _orgao(con, cnpj=CNPJ):
    con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte) VALUES (%s, '3106200', 'prefeitura', 'Prefeitura', 'receita_2026-10')",
                (cnpj,))


def _equipe(con, porta_id, endereco, setor, canal="email", cnpj=CNPJ):
    con.execute("INSERT INTO porta (id, cnpj_orgao, canal, endereco, setor, origem) VALUES (%s, %s, %s, %s, %s, 'receita')",
                (porta_id, cnpj, canal, endereco, setor))


def _pessoa(con, pessoa_id, papel, cargo_ate=None, cnpj=CNPJ):
    con.execute("INSERT INTO pessoa (id, cnpj_orgao, nome, papel_publico, fonte, cargo_ate) VALUES (%s, %s, %s, %s, 'dom_amm', %s)",
                (pessoa_id, cnpj, f"Pessoa Exemplo {pessoa_id}", papel, cargo_ate))


def _pessoal(con, porta_id, pessoa_id, endereco, canal="email"):
    con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (%s, %s, %s, %s, 'dom_amm')",
                (porta_id, pessoa_id, canal, endereco))


@pytest.fixture
def banco(novo_banco_url, tmp_path):
    con = db.conectar("venda", novo_banco_url())
    _cidade(con)
    yield con
    con.close()


@pytest.fixture
def duas_portas(banco):
    """Um órgão com o atendimento (ordem 1) e a licitação (ordem 2), já ordenados pelo levantamento."""
    with db.escrever(banco):
        _orgao(banco)
        _equipe(banco, 1, "atendimento@exemplopolis.mg.gov.br", "atendimento")
        _equipe(banco, 2, "licitacao@exemplopolis.mg.gov.br", "licitacao")
    assert levantamento.para_orgao(banco, CNPJ) == [1, 2]
    return banco


def _envia(con, porta_id, quando, passo="primeira", conta=1):
    """A mensagem pelo caminho do envio (registrar, enviando, enviada), com a data trocada para a do teste."""
    mensagem = envio.registrar(con, porta_id=porta_id, passo=passo, texto="Bom dia")
    envio.marcar_enviando(con, mensagem, conta_id=conta)
    envio.marcar_enviada(con, mensagem, referencia=f"<{mensagem}@exemplo>")
    with db.escrever(con):
        con.execute("UPDATE mensagem SET enviada_em = %s WHERE id = %s", (quando, mensagem))
        con.execute("UPDATE porta SET tentada_em = %s WHERE id = %s", (quando, porta_id))
    return mensagem


# 1. A primeira captura cria a porta, em ordem, antes de existir mensagem

def _captura(cnpj=CNPJ):
    """O corpo de uma captura como a da fase 0: o órgão, as portas de equipe da Receita e um secretário."""
    def corpo(cfg, con):
        with db.escrever(con):
            _orgao(con, cnpj)
            con.execute(
                "INSERT INTO porta (cnpj_orgao, canal, endereco, setor, origem, fonte_url, lido_em) "
                "VALUES (%s, 'email', 'prefeitura@exemplopolis.mg.gov.br', 'institucional', 'receita', %s, %s)",
                (cnpj, "https://dados.gov.br/cnpj", db.agora_iso()),
            )
            con.execute("INSERT INTO porta (cnpj_orgao, canal, endereco, setor, origem) VALUES (%s, 'telefone', '3133330000', "
                        "'institucional', 'receita')", (cnpj,))
            _pessoa(con, 7, "secretario", cnpj=cnpj)
            _pessoal(con, 99, 7, "secretaria.saude@exemplopolis.mg.gov.br")
        return 3
    return corpo


def test_primeira_captura_cria_porta_antes_de_mensagem(novo_banco_url, tmp_path, capsys):
    caminho = novo_banco_url()
    con = db.conectar("venda", caminho)
    _cidade(con)
    assert con.execute("SELECT COUNT(*) FROM porta").fetchone()[0] == 0
    assert base.executar("carga_fontes", _captura(), ["--instancia", "venda", "--banco", str(caminho)]) == 0
    assert "[levantamento]" in capsys.readouterr().out
    portas = con.execute(
        "SELECT id, ordem, estado FROM porta WHERE cnpj_orgao = %s OR pessoa_id = 7 ORDER BY ordem", (CNPJ,)
    ).fetchall()
    assert len(portas) >= 1
    assert [p["ordem"] for p in portas] == [1, 2, 3]
    assert {p["estado"] for p in portas} == {"por_tentar"}
    assert portas[0]["id"] == 99  # o secretário vem antes do cadastro da Receita
    assert con.execute("SELECT COUNT(*) FROM mensagem").fetchone()[0] == 0
    assert tuple(con.execute("SELECT job, estado, itens FROM runs").fetchone()) == ("carga_fontes", "ok", 3)
    assert levantamento.proxima_porta(con, CNPJ) == levantamento.Proxima("abre", 99)
    con.close()


def test_job_que_nao_e_captura_deixa_para_a_rodada_das_oito(novo_banco_url, tmp_path, capsys):
    caminho = novo_banco_url()
    con = db.conectar("venda", caminho)
    _cidade(con)
    assert base.executar("outro", _captura(), ["--instancia", "venda", "--banco", str(caminho)]) == 0
    assert con.execute("SELECT COUNT(*) FROM porta WHERE ordem IS NULL").fetchone()[0] == 3
    assert levantamento.main(["--instancia", "venda", "--banco", str(caminho)]) == 0
    assert "[levantamento] ok" in capsys.readouterr().out
    assert con.execute("SELECT COUNT(*) FROM porta WHERE ordem IS NULL").fetchone()[0] == 0
    assert con.execute("SELECT itens FROM runs WHERE job = 'levantamento'").fetchone()[0] == 3
    assert levantamento.main(["--instancia", "venda", "--banco", str(caminho)]) == 0  # nada ficou para trás
    assert con.execute("SELECT itens FROM runs WHERE job = 'levantamento' ORDER BY id DESC").fetchone()[0] == 0
    con.close()


def test_ordem_que_cai_nao_derruba_a_captura(novo_banco_url, tmp_path, capsys, monkeypatch):
    """O banco travou na hora de ordenar: a captura já está gravada, a linha de runs fica ok com os itens dela, e a
    rodada das 08:00 ordena depois."""
    caminho = novo_banco_url()
    con = db.conectar("venda", caminho)
    _cidade(con)

    def trava(con):
        raise db.OperationalError("database is locked")

    monkeypatch.setattr(levantamento, "ordenar_pendentes", trava)
    assert base.executar("carga_fontes", _captura(), ["--instancia", "venda", "--banco", str(caminho)]) == 0
    assert "ficou para a rodada das 08:00" in capsys.readouterr().err
    assert tuple(con.execute("SELECT job, estado, itens FROM runs").fetchone()) == ("carga_fontes", "ok", 3)
    assert con.execute("SELECT COUNT(*) FROM porta WHERE ordem IS NULL").fetchone()[0] == 3
    monkeypatch.undo()
    assert levantamento.main(["--instancia", "venda", "--banco", str(caminho)]) == 0
    assert con.execute("SELECT COUNT(*) FROM porta WHERE ordem IS NULL").fetchone()[0] == 0
    con.close()


def test_leitor_novo_passa_captura(novo_banco_url, tmp_path):
    caminho = novo_banco_url()
    con = db.conectar("venda", caminho)
    _cidade(con)
    assert base.executar("leitor_novo", _captura(), ["--instancia", "venda", "--banco", str(caminho)], captura=True) == 0
    assert con.execute("SELECT COUNT(*) FROM porta WHERE ordem IS NULL").fetchone()[0] == 0
    con.close()


def _sem_rodada_das_oito(con):
    """A ordem saiu da rodada do leitor: nenhuma linha de runs do job levantamento."""
    return con.execute("SELECT COUNT(*) FROM runs WHERE job = 'levantamento'").fetchone()[0] == 0


def test_leitor_de_assinatura_do_pncp_ordena_a_porta_na_mesma_rodada(pasta_dados, novo_banco_url, capsys):
    """A porta de licitação que o leitor do PNCP acha sai com ordem, à frente do cadastro da Receita, sem esperar a
    rodada das 08:00. A rede e o texto dos editais são os simulados de tests/test_pncp_assinatura.py."""
    from contato.jobs import carga_pncp_assinatura
    from tests.test_carga_pncp_assinatura import _banco_com_prefeituras
    from tests.test_pncp_assinatura import TEXTOS, _api_de_editais, _rede

    caminho = _banco_com_prefeituras(pasta_dados, novo_banco_url)
    argv = ["--instancia", "venda", "--banco", str(caminho), "--ate", "2026-10-20", "--dias", "3", "--sem-modelo"]
    assert carga_pncp_assinatura.main(argv, rede=_rede(_api_de_editais())[0], ler_texto=TEXTOS.get) == 0
    saida = capsys.readouterr().out
    con = db.conectar("venda", caminho)
    licitacao = con.execute("SELECT id, cnpj_orgao, ordem FROM porta WHERE origem = 'pncp' AND setor = 'licitacao'").fetchone()
    assert licitacao["ordem"] == 1  # o degrau licitacao vem antes do institucional da Receita
    ordens = [p["ordem"] for p in con.execute("SELECT ordem FROM porta WHERE cnpj_orgao = %s ORDER BY ordem",
                                               (licitacao["cnpj_orgao"],))]
    assert ordens == list(range(1, len(ordens) + 1))
    assert con.execute("SELECT COUNT(*) FROM porta WHERE ordem IS NULL").fetchone()[0] == 0
    assert _sem_rodada_das_oito(con)
    con.close()
    assert "depois de carga_pncp_assinatura: 1 portas novas em ordem" in saida


def test_leitor_do_portal_da_prefeitura_ordena_as_portas_na_mesma_rodada(pasta_dados, novo_banco_url, capsys):
    """O telefone, o e-mail e o formulário que o leitor do portal acha saem com ordem na própria rodada. As páginas são
    as gravadas de tests/fixtures (o portal de Reduto), lidas sem rede."""
    from contato.jobs import carga_portal_prefeitura
    from tests.test_carga_portal_prefeitura import _banco_com_prefeituras, _leitor_gravado

    caminho = _banco_com_prefeituras(pasta_dados, novo_banco_url)
    argv = ["--instancia", "venda", "--banco", str(caminho), "--max-orgaos", "1", "--sem-modelo", "--trabalhadores", "1"]
    assert carga_portal_prefeitura.main(argv, leitor=_leitor_gravado("reduto")) == 0
    saida = capsys.readouterr().out
    con = db.conectar("venda", caminho)
    do_site = con.execute("SELECT COUNT(*) AS todas, COUNT(ordem) AS com_ordem FROM porta WHERE origem = 'site_prefeitura'").fetchone()
    assert do_site["todas"] > 0 and do_site["com_ordem"] == do_site["todas"]
    assert con.execute("SELECT COUNT(*) FROM porta WHERE ordem IS NULL").fetchone()[0] == 0
    assert _sem_rodada_das_oito(con)
    con.close()
    assert "depois de carga_portal_prefeitura:" in saida


def test_captura_seguinte_encaixa_a_porta_nova(duas_portas):
    con = duas_portas
    with db.escrever(con):
        _equipe(con, 3, "ouvidoria@exemplopolis.mg.gov.br", "ouvidoria")
    assert levantamento.ordenar_pendentes(con) == 1
    assert [tuple(p) for p in con.execute("SELECT id, ordem FROM porta ORDER BY ordem")] == [(1, 1), (3, 2), (2, 3)]


# 2. A ordem do Permaneo

def test_ordem_do_permaneo(banco):
    con = banco
    with db.escrever(con):
        _orgao(con)
        for pessoa_id, papel, ate in ((1, "prefeito", None), (2, "chefe_gabinete", None), (3, "secretario", None),
                                      (4, "secretario", "2026-10-01")):
            _pessoa(con, pessoa_id, papel, ate)
        # gravadas de trás para a frente, para que a ordem não saia do id
        _equipe(con, 1, "https://exemplopolis.mg.gov.br/fale-conosco", "ouvidoria", canal="formulario")
        _equipe(con, 2, "prefeitura@exemplopolis.mg.gov.br", "institucional")
        _equipe(con, 3, "3133330000", "institucional", canal="telefone")
        _pessoal(con, 4, 1, "prefeito@exemplopolis.mg.gov.br")
        _pessoal(con, 5, 2, "chefia.gabinete@exemplopolis.mg.gov.br")
        _pessoal(con, 6, 3, "31999990001", canal="whatsapp")
        _pessoal(con, 7, 3, "secretaria.saude@exemplopolis.mg.gov.br")
        _equipe(con, 8, "gabinete@exemplopolis.mg.gov.br", "gabinete")
        _equipe(con, 9, "licitacao@exemplopolis.mg.gov.br", "licitacao")
        _equipe(con, 10, "3133330001", "ouvidoria", canal="telefone")
        _equipe(con, 11, "31999990002", "atendimento", canal="whatsapp")
        _equipe(con, 12, "atendimento@exemplopolis.mg.gov.br", "atendimento")
        _equipe(con, 13, "contato@exemplopolis.mg.gov.br", None)
        _pessoal(con, 14, 4, "ex.secretaria@exemplopolis.mg.gov.br")
    esperado = [12, 11, 10, 9, 8, 7, 6, 5, 2, 3, 1, 4, 13, 14]
    assert levantamento.para_orgao(con, CNPJ) == esperado
    ordens = dict(tuple(p) for p in con.execute("SELECT id, ordem FROM porta"))
    assert [ordens[i] for i in esperado] == list(range(1, 15))
    linhas = {p["id"]: p for p in con.execute(f"SELECT {levantamento.COLUNAS} FROM porta t LEFT JOIN pessoa p ON p.id = t.pessoa_id")}
    degraus = [levantamento.DEGRAUS[levantamento.degrau(linhas[i])] for i in esperado]
    assert degraus == ["atendimento_ouvidoria"] * 3 + ["licitacao", "gabinete", "secretario", "secretario", "chefe_gabinete",
                                                       "institucional", "institucional", "formulario", "resto", "resto",
                                                       "fora_do_cargo"]
    antes = con.execute("SELECT id, xmin::text FROM porta ORDER BY id").fetchall()  # xmin muda quando a linha é gravada
    assert levantamento.para_orgao(con, CNPJ) == esperado  # rodar de novo não grava nada
    assert con.execute("SELECT id, xmin::text FROM porta ORDER BY id").fetchall() == antes
    assert {p[0] for p in con.execute("SELECT estado FROM porta")} == {"por_tentar"}


def test_mandato_com_fim_marcado_fica_no_degrau_do_papel():
    porta = {"id": 1, "pessoa_id": 4, "canal": "email", "setor": None, "papel_publico": "secretario",
             "cargo_ate": "2026-12-31"}
    assert levantamento.DEGRAUS[levantamento.degrau(porta, hoje="2026-12-30")] == "secretario"
    assert levantamento.DEGRAUS[levantamento.degrau(porta, hoje=dt.date(2026, 12, 31))] == "fora_do_cargo"


def test_ordem_nao_reabre_porta_tentada(duas_portas):
    con = duas_portas
    with db.escrever(con):
        con.execute("UPDATE porta SET estado = 'falhou', falhou_motivo = '550 caixa inexistente' WHERE id = 1")
    assert levantamento.para_orgao(con, CNPJ) == [1, 2]
    assert con.execute("SELECT estado FROM porta WHERE id = 1").fetchone()[0] == "falhou"


def test_pessoa_sem_orgao_tem_fila_propria(banco):
    con = banco
    with db.escrever(con):
        _orgao(con)
        con.execute("INSERT INTO pessoa (id, ibge, nome, papel_publico, fonte) VALUES (20, '3106200', 'Vereador Exemplo', "
                    "'vereador', 'tse_2024')")
        _pessoal(con, 21, 20, "vereador.exemplo", canal="instagram")
        _pessoal(con, 22, 20, "vereador@exemplo.com.br")
        _pessoa(con, 30, "secretario")
        _pessoal(con, 31, 30, "secretaria@exemplopolis.mg.gov.br")
    assert levantamento.para_pessoa(con, 20) == [22, 21]
    assert levantamento.para_pessoa(con, 30) == [31]  # pessoa com órgão entra na fila do órgão
    assert levantamento.para_orgao(con, OUTRO) == []
    with db.escrever(con):
        con.execute("UPDATE porta SET ordem = NULL")
    assert levantamento.ordenar_pendentes(con) == 3
    assert con.execute("SELECT ordem FROM porta WHERE id = 21").fetchone()[0] == 2


# 3. A porta seguinte abre depois de falha ou de 4 dias úteis sem resposta

def test_primeira_porta_abre_e_espera_a_mensagem(duas_portas):
    con = duas_portas
    assert levantamento.proxima_porta(con, CNPJ) == ("abre", 1)
    envio.registrar(con, porta_id=1, passo="primeira", texto="Bom dia")
    assert levantamento.proxima_porta(con, CNPJ) == ("esperando", 1)


@pytest.mark.parametrize("falha", ["porta_falhou", "porta_desatualizada", "mensagem_permanente", "resposta_devolvido",
                                   "resposta_sem_whatsapp"])
def test_porta_seguinte_abre_depois_de_falha(duas_portas, falha):
    con = duas_portas
    mensagem = _envia(con, 1, SEGUNDA)
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-01") == ("esperando", 1)
    with db.escrever(con):
        if falha == "porta_falhou":
            con.execute("UPDATE porta SET estado = 'falhou', falhou_motivo = '550 caixa inexistente' WHERE id = 1")
        elif falha == "porta_desatualizada":
            con.execute("UPDATE porta SET estado = 'desatualizada' WHERE id = 1")
        elif falha == "mensagem_permanente":
            con.execute("UPDATE mensagem SET estado = 'falhou', classe_erro = 'permanente', erro = '550' WHERE id = %s", (mensagem,))
        else:
            con.execute("INSERT INTO resposta (mensagem_id, porta_id, remetente, recebida_em, classe) "
                        "VALUES (%s, 1, 'mailer-daemon@exemplo.com.br', '2026-11-30T09:20:00-03:00', %s)",
                        (mensagem, falha.removeprefix("resposta_")))
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-01") == ("abre", 2)
    assert envio.recusa(con, 2) is None  # o envio aceita a porta que o levantamento abriu
    envio.registrar(con, porta_id=2, passo="primeira", texto="Bom dia")


@pytest.mark.parametrize("tentativas", [1, 3])
def test_falha_passageira_espera_e_nao_fecha_a_porta(duas_portas, tentativas):
    """Com as 3 tentativas gastas, a engenharia 3.4 manda a linha BLOQUEIO para a gestora e não fecha a porta: uma
    queda de rede ou de servidor não faz o órgão pular de porta sozinho."""
    con = duas_portas
    mensagem = envio.registrar(con, porta_id=1, passo="primeira", texto="Bom dia")
    with db.escrever(con):
        con.execute("UPDATE mensagem SET estado = 'falhou', classe_erro = 'passageiro', tentativas = %s WHERE id = %s",
                    (tentativas, mensagem))
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-31") == ("esperando", 1)


def test_porta_seguinte_abre_depois_de_4_dias_uteis_sem_resposta(duas_portas):
    con = duas_portas
    _envia(con, 1, SEGUNDA)
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-03") == ("esperando", 1)  # quinta: 3 dias úteis
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-04") == ("abre", 2)       # sexta: 4 dias úteis
    assert levantamento.proxima_porta(con, CNPJ, hoje=dt.date(2026, 12, 7)) == ("abre", 2)


def test_fim_de_semana_e_feriado_nao_contam(duas_portas):
    con = duas_portas
    _envia(con, 1, "2026-11-17T10:00:00-03:00")  # terça, e a sexta 20/11 é feriado
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-11-23") == ("esperando", 1)
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-11-24") == ("abre", 2)


def test_cobranca_pela_mesma_porta_recomeca_o_prazo(duas_portas):
    con = duas_portas
    _envia(con, 1, SEGUNDA)
    _envia(con, 1, "2026-12-04T09:00:00-03:00", passo="cobranca_1")
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-09") == ("esperando", 1)
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-10") == ("abre", 2)


def test_resposta_segura_a_porta_seguinte(duas_portas):
    con = duas_portas
    mensagem = _envia(con, 1, SEGUNDA)
    with db.escrever(con):
        con.execute("INSERT INTO resposta (mensagem_id, porta_id, remetente, recebida_em, classe) "
                    "VALUES (%s, 1, 'atendimento@exemplopolis.mg.gov.br', '2026-12-01T11:00:00-03:00', 'interesse')", (mensagem,))
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-31") == ("respondeu", 1)


def test_uma_porta_por_vez(duas_portas):
    con = duas_portas
    _envia(con, 2, SEGUNDA)  # a licitação foi tentada, e depois a captura achou o atendimento de novo
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-02") == ("esperando", 2)
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-04") == ("abre", 1)


def test_cobrancas_conta_o_prazo_da_cobranca(duas_portas):
    """O desenho A.1 conta os 4 dias úteis da cobrança. Com cobrancas=1 a porta só fica para trás depois dela, e o
    resultado não depende de a cobrança das 08:20 entrar na fila antes de o job mensagem das 08:45 ler."""
    con = duas_portas
    _envia(con, 1, SEGUNDA)
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-04") == ("abre", 2)
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-04", cobrancas=1) == ("esperando", 1)
    _envia(con, 1, "2026-12-04T09:00:00-03:00", passo="cobranca_1")
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-09", cobrancas=1) == ("esperando", 1)
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-10", cobrancas=1) == ("abre", 2)


# 3.1 Duas portas da mesma pessoa no mesmo canal: o levantamento e o envio decidem igual

def _secretario_com_duas_portas(con, canal):
    """O secretário com dois endereços no mesmo canal (portas 1 e 2) e o cadastro da Receita (porta 3)."""
    enderecos = {"email": ("secretario@exemplopolis.mg.gov.br", "secretario.saude@exemplo.com.br"),
                 "whatsapp": ("31999990001", "31999990002")}[canal]
    with db.escrever(con):
        con.execute("INSERT INTO conta_envio (id, canal, identificador) VALUES (2, 'whatsapp', '31999990009')")
        _orgao(con)
        _pessoa(con, 7, "secretario")
        _pessoal(con, 1, 7, enderecos[0], canal=canal)
        _pessoal(con, 2, 7, enderecos[1], canal=canal)
        _equipe(con, 3, "prefeitura@exemplopolis.mg.gov.br", "institucional")
    assert levantamento.para_orgao(con, CNPJ) == [1, 2, 3]
    return {"email": 1, "whatsapp": 2}[canal]


def test_falha_passageira_nao_abre_a_segunda_porta_da_mesma_pessoa(banco):
    """O caso do verificador: antes, a falha passageira com 3 tentativas abria a porta 2, o envio recusava a porta 2
    com EnvioDuplicado todo dia, e a porta 3 nunca abria."""
    con = banco
    _secretario_com_duas_portas(con, "email")
    mensagem = envio.registrar(con, porta_id=1, passo="primeira", texto="Bom dia")
    with db.escrever(con):
        con.execute("UPDATE mensagem SET estado = 'falhou', classe_erro = 'passageiro', tentativas = 3 WHERE id = %s", (mensagem,))
    assert envio.recusa(con, 2) is not None
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-31") == ("esperando", 1)


@pytest.mark.parametrize("canal, falha", [("email", "permanente"), ("email", "devolvido"), ("whatsapp", "sem_whatsapp")])
def test_segunda_porta_da_mesma_pessoa_abre_depois_de_falha_de_vez(banco, canal, falha):
    con = banco
    conta = _secretario_com_duas_portas(con, canal)
    mensagem = _envia(con, 1, SEGUNDA, conta=conta)
    with db.escrever(con):
        if falha == "permanente":
            con.execute("UPDATE mensagem SET estado = 'falhou', classe_erro = 'permanente', erro = '550' WHERE id = %s", (mensagem,))
        else:
            con.execute("INSERT INTO resposta (mensagem_id, porta_id, remetente, recebida_em, classe) "
                        "VALUES (%s, 1, 'aviso', '2026-11-30T09:20:00-03:00', %s)", (mensagem, falha))
    # o número sem WhatsApp abre o segundo número de WhatsApp do secretário antes do e-mail da equipe (decisão de
    # 17/11/2026), e no e-mail vale a ordem do levantamento: nos dois canais a segunda porta dele é a seguinte
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-01") == ("abre", 2)
    envio.registrar(con, porta_id=2, passo="primeira", texto="Bom dia")
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-01") == ("esperando", 2)


POLITICA = envio.Politica(esperas=(5, 30, 120), esperas_resposta=(5, 30))


def _numero_sem_whatsapp(con, porta_id, conta, falha):
    """A primeira de WhatsApp pela porta, e o aviso de que o número não tem WhatsApp: o 131026 da Meta na hora do envio
    (falha permanente, a porta vai para falhou) ou a resposta sem_whatsapp depois da mensagem enviada."""
    if falha == "131026":
        mensagem = envio.registrar(con, porta_id=porta_id, passo="primeira", texto="Bom dia")
        envio.marcar_enviando(con, mensagem, conta_id=conta)
        envio.marcar_falha(con, mensagem, envio.classe_da_falha("whatsapp", falha), falha, politica=POLITICA, agora=SEGUNDA)
        return
    mensagem = _envia(con, porta_id, SEGUNDA, conta=conta)
    with db.escrever(con):
        con.execute("INSERT INTO resposta (mensagem_id, porta_id, remetente, recebida_em, classe) "
                    "VALUES (%s, %s, 'aviso', '2026-11-30T09:20:00-03:00', 'sem_whatsapp')", (mensagem, porta_id))


@pytest.mark.parametrize("falha", ["131026", "sem_whatsapp"])
def test_numero_sem_whatsapp_tenta_o_segundo_numero_antes_do_email(banco, falha):
    """Decisão de 17/11/2026 (escopo da tarefa 7, seção 11.4, item 3, opção b): quando o número de WhatsApp do
    secretário não tem WhatsApp, o segundo número de WhatsApp dele abre antes do e-mail da equipe. Quando o segundo
    número também não tem WhatsApp, a vez é do e-mail."""
    con = banco
    conta = _secretario_com_duas_portas(con, "whatsapp")
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-11-30") == ("abre", 1)
    _numero_sem_whatsapp(con, 1, conta, falha)
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-11-30") == ("abre", 2)
    _numero_sem_whatsapp(con, 2, conta, falha)
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-11-30") == ("abre", 3)


@pytest.mark.parametrize("classe, erro", [("espera_24h", "131049"), ("bloqueio", "bloqueada")])
def test_whatsapp_barrado_do_secretario_abre_o_email_e_nao_o_segundo_numero(banco, classe, erro):
    """O caminho barrado (a Meta segurou a mensagem, ou a nossa conta foi bloqueada) não diz nada do número dele: a
    mensagem continua na fila, o segundo número fica de fora pela regra 4 da chave, e o e-mail abre na hora (6a)."""
    con = banco
    conta = _secretario_com_duas_portas(con, "whatsapp")
    mensagem = envio.registrar(con, porta_id=1, passo="primeira", texto="Bom dia")
    envio.marcar_enviando(con, mensagem, conta_id=conta)
    envio.marcar_falha(con, mensagem, classe, erro, politica=POLITICA, agora=SEGUNDA)
    assert envio.recusa(con, 2) is not None
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-11-30") == ("abre", 3)


def test_prazo_vencido_pula_a_segunda_porta_da_mesma_pessoa(banco):
    """Quatro dias úteis sem resposta no primeiro e-mail do secretário: o segundo e-mail dele não recebe a primeira de
    novo (regra 4 da chave), e a vez é do cadastro da Receita."""
    con = banco
    _secretario_com_duas_portas(con, "email")
    _envia(con, 1, SEGUNDA)
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-03") == ("esperando", 1)
    with pytest.raises(envio.EnvioDuplicado):
        envio.registrar(con, porta_id=2, passo="primeira", texto="Bom dia")
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-04") == ("abre", 3)
    envio.registrar(con, porta_id=3, passo="primeira", texto="Bom dia")


def test_mesmo_endereco_em_duas_portas_recebe_a_primeira_uma_vez(banco):
    """O gabinete e o chefe de gabinete com o mesmo e-mail: vencido o prazo do gabinete, a porta pessoal com o mesmo
    endereço fica de fora (regra 5 da chave), e a vez é do cadastro da Receita."""
    con = banco
    with db.escrever(con):
        _orgao(con)
        _equipe(con, 1, "gabinete@exemplopolis.mg.gov.br", "gabinete")
        _pessoa(con, 8, "chefe_gabinete")
        _pessoal(con, 2, 8, "gabinete@exemplopolis.mg.gov.br")
        _equipe(con, 3, "prefeitura@exemplopolis.mg.gov.br", "institucional")
    assert levantamento.para_orgao(con, CNPJ) == [1, 2, 3]
    _envia(con, 1, SEGUNDA)
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-04") == ("abre", 3)


def test_porta_barrada_e_ex_secretario_ficam_de_fora(duas_portas):
    con = duas_portas
    with db.escrever(con):
        _pessoa(con, 5, "secretario", cargo_ate="2026-11-01")
        _pessoal(con, 6, 5, "ex.secretario@exemplopolis.mg.gov.br")
    levantamento.para_orgao(con, CNPJ)
    nao_contatar.gravar(con, nao_contatar.chave_endereco("atendimento@exemplopolis.mg.gov.br"), "endereco", "pediu_sair")
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-01") == ("abre", 2)
    with db.escrever(con):
        con.execute("UPDATE porta SET estado = 'falhou' WHERE id = 2")
    assert levantamento.proxima_porta(con, CNPJ, hoje="2026-12-01") == ("acabou", None)


def test_sem_porta(banco):
    with db.escrever(banco):
        _orgao(banco)
    assert levantamento.proxima_porta(banco, CNPJ) == ("sem_porta", None)
    with pytest.raises(LookupError):
        envio.recusa(banco, 999)


# 4. Os dias úteis

def test_dias_uteis_e_feriados():
    assert levantamento.dias_uteis_entre(SEGUNDA, "2026-12-04") == 4
    assert levantamento.dias_uteis_entre("2026-12-04", "2026-12-04") == 0
    assert levantamento.dias_uteis_entre("2026-12-23", "2026-12-30") == 4  # o Natal cai na sexta
    assert {dt.date(2026, 2, 16), dt.date(2026, 2, 17), dt.date(2026, 4, 3), dt.date(2026, 6, 4),
            dt.date(2026, 11, 20)} <= levantamento.feriados(2026)
    assert {dt.date(2027, 2, 8), dt.date(2027, 2, 9), dt.date(2027, 3, 26), dt.date(2027, 5, 27)} <= levantamento.feriados(2027)
    assert not levantamento.dia_util(dt.date(2026, 12, 5))
    assert levantamento.dia_util(dt.date(2026, 12, 7))
