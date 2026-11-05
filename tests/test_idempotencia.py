"""A chave de idempotência e os estados de envio (engenharia, seção 3.3, tarefa 3.7 do roadmap de 22/10).

O aceite: a mesma chave não entra duas vezes, duas respostas na mesma conversa entram e a mesma resposta
respondida duas vezes não, e um enviando velho é conferido na plataforma antes de repetir. A plataforma é
um conferidor falso escrito aqui, e nenhum teste usa rede. O bloco 3 também prova a ordem do sem hora, a
releitura que aceita o nulo, a resposta fora do contrato do conferidor, a recusa da transação aberta e a
gravação à mão do runbook igual à da reconciliação."""
import datetime as dt

import psycopg
import pytest

from contato import db, envio, nao_contatar


class _Rastro:
    """Os comandos SQL que a conexão manda ao banco entre ligar() e desligar(), pelo cursor_factory do psycopg.

    Serve para conferir o SQL que uma função escreve (NULLS FIRST, IS NOT DISTINCT FROM) sem olhar o resultado."""

    def __init__(self, con):
        self.con = con
        self.comandos: list[str] = []
        self._anterior = con.cursor_factory
        comandos = self.comandos

        class CursorRastro(psycopg.Cursor):
            def execute(self, query, params=None, **kw):
                comandos.append(str(query))
                return super().execute(query, params, **kw)

        self._cursor = CursorRastro

    def ligar(self) -> None:
        self.con.cursor_factory = self._cursor

    def desligar(self) -> None:
        self.con.cursor_factory = self._anterior


def _base(con):
    with db.escrever(con):
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3106200', 'Belo Horizonte', 'MG')")
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES ('11111111000111', '3106200', 'prefeitura', 'Prefeitura')")
        con.execute("INSERT INTO conta_envio (id, canal, identificador) VALUES (1, 'email', 'vendas@exemplo.com.br')")
        con.execute("INSERT INTO pessoa (id, cnpj_orgao, nome, papel_publico, fonte) VALUES (7, '11111111000111', 'Ana Exemplo', 'secretario', 'dom_amm')")
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (1, 7, 'email', 'ana@exemplo.mg.gov.br', 'dom_amm')")
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (2, 7, 'email', 'ana.dois@exemplo.mg.gov.br', 'dom_amm')")
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (3, 7, 'whatsapp', '31999990000', 'dom_amm')")
        con.execute(
            "INSERT INTO porta (id, cnpj_orgao, canal, endereco, setor, origem, ordem) "
            "VALUES (5, '11111111000111', 'email', 'atendimento@exemplo.mg.gov.br', 'atendimento', 'receita', 1)"
        )


@pytest.fixture
def venda(novo_banco_url, tmp_path):
    con = db.conectar("venda", novo_banco_url())
    _base(con)
    yield con
    con.close()


def _resposta(con, mensagem_id, referencia, texto):
    with db.escrever(con):
        return int(
            con.execute(
                "INSERT INTO resposta (mensagem_id, porta_id, conta_id, referencia, texto, recebida_em) VALUES (%s, 1, 1, %s, %s, %s) RETURNING id",
                (mensagem_id, referencia, texto, db.agora_iso()),
            ).fetchone()[0]
        )


def _depois(con, mensagem_id, minutos, fuso=db.FUSO):
    """A hora `minutos` depois do enviando_em da mensagem, no fuso pedido (a hora vem do Python)."""
    enviando_em = con.execute("SELECT enviando_em FROM mensagem WHERE id = %s", (mensagem_id,)).fetchone()[0]
    momento = dt.datetime.fromisoformat(enviando_em) + dt.timedelta(minutes=minutos)
    return momento.astimezone(fuso).isoformat(timespec="seconds")


def _linha(con, mensagem_id):
    return con.execute("SELECT * FROM mensagem WHERE id = %s", (mensagem_id,)).fetchone()


class Plataforma:
    """O conferidor falso: anota cada mensagem conferida e devolve (ou levanta) o que o teste mandou."""

    def __init__(self, achou):
        self.achou = achou
        self.conferidas = []

    def __call__(self, linha):
        self.conferidas.append(int(linha["id"]))
        if isinstance(self.achou, Exception):
            raise self.achou
        return self.achou


# 1. a mesma chave não entra duas vezes

def test_a_mesma_chave_nao_entra_duas_vezes(venda):
    primeira = envio.registrar(venda, porta_id=1, passo="primeira", texto="Bom dia")
    chave = _linha(venda, primeira)["chave_envio"]
    assert chave == envio.chave_envio("venda", 7, "email", "primeira")
    with pytest.raises(envio.EnvioDuplicado):
        envio.registrar(venda, porta_id=1, passo="primeira", texto="Bom dia de novo")
    # o segundo e-mail da mesma pessoa dá a mesma chave, porque o destino é a pessoa
    with pytest.raises(envio.EnvioDuplicado):
        envio.registrar(venda, porta_id=2, passo="primeira", texto="Bom dia pelo outro e-mail")
    # o banco recusa sozinho, mesmo sem passar pelo registrar
    with pytest.raises(db.IntegrityError, match="chave_envio"):
        venda.execute(
            "INSERT INTO mensagem (chave_envio, porta_id, passo, texto, gerado_por, criada_em) "
            "VALUES (%s, 1, 'primeira', 'x', 'molde', %s)",
            (chave, db.agora_iso()),
        )
    # dentro de uma transação de fora, a recusa desfaz só a segunda e a primeira fica
    with db.escrever(venda):
        envio.registrar(venda, porta_id=1, passo="cobranca_1", texto="Passando de novo")
        with pytest.raises(envio.EnvioDuplicado):
            envio.registrar(venda, porta_id=1, passo="cobranca_1", texto="Passando de novo")
    contagem = dict(venda.execute("SELECT passo, COUNT(*) FROM mensagem GROUP BY passo").fetchall())
    assert contagem == {"primeira": 1, "cobranca_1": 1}


# 2. duas respostas na mesma conversa entram, e a mesma resposta respondida duas vezes não

def test_duas_respostas_na_mesma_conversa_entram_e_a_mesma_resposta_nao(venda):
    primeira = envio.registrar(venda, porta_id=1, passo="primeira", texto="Bom dia")
    r1 = _resposta(venda, primeira, "<r1@exemplo>", "Quanto custa?")
    r2 = _resposta(venda, primeira, "<r2@exemplo>", "E para a câmara?")
    m1 = envio.registrar(venda, porta_id=1, passo="resposta", resposta_id=r1, texto="Custa R$ 19.320 no ano 1.")
    m2 = envio.registrar(venda, porta_id=1, passo="resposta", resposta_id=r2, texto="A câmara tem outro produto.")
    assert m1 != m2
    chaves = {linha[0] for linha in venda.execute("SELECT chave_envio FROM mensagem WHERE passo = 'resposta'")}
    assert chaves == {
        envio.chave_envio("venda", 7, "email", "resposta", r1),
        envio.chave_envio("venda", 7, "email", "resposta", r2),
    }
    with pytest.raises(envio.EnvioDuplicado):
        envio.registrar(venda, porta_id=1, passo="resposta", resposta_id=r1, texto="De novo")
    # nem pelo outro e-mail da mesma pessoa
    with pytest.raises(envio.EnvioDuplicado):
        envio.registrar(venda, porta_id=2, passo="resposta", resposta_id=r1, texto="De novo, por outra porta")
    # nem depois que a primeira resposta saiu
    envio.marcar_enviando(venda, m1, conta_id=1)
    envio.marcar_enviada(venda, m1, referencia="<m1@mail.exemplo.com.br>")
    with pytest.raises(envio.EnvioDuplicado):
        envio.registrar(venda, porta_id=1, passo="resposta", resposta_id=r1, texto="De novo, depois de enviada")
    assert venda.execute("SELECT COUNT(*) FROM mensagem WHERE passo = 'resposta'").fetchone()[0] == 2


# 3. o enviando velho é conferido na plataforma antes de repetir

def test_enviando_recente_nao_e_conferido_nem_repetido(venda):
    mensagem = envio.registrar(venda, porta_id=5, passo="primeira", texto="Bom dia")
    envio.marcar_enviando(venda, mensagem, conta_id=1)
    plataforma = Plataforma(None)
    # 10 minutos exatos ainda não é velho: a regra é "mais de 10 minutos"
    resultado = envio.reconciliar(venda, {"email": plataforma}, agora=_depois(venda, mensagem, 10))
    assert plataforma.conferidas == []
    assert resultado == envio.Reconciliacao()
    assert _linha(venda, mensagem)["estado"] == "enviando"
    with pytest.raises(envio.EnvioRecusado):
        envio.marcar_enviando(venda, mensagem, conta_id=1)


@pytest.mark.parametrize("achou, referencia", [("<a1b2@mail.exemplo.com.br>", "<a1b2@mail.exemplo.com.br>"), (True, None)])
def test_enviando_velho_que_saiu_vira_enviada_sem_repetir(venda, achou, referencia):
    mensagem = envio.registrar(venda, porta_id=1, passo="primeira", texto="Bom dia")
    envio.marcar_enviando(venda, mensagem, conta_id=1)
    enviando_em = _linha(venda, mensagem)["enviando_em"]
    plataforma = Plataforma(achou)
    resultado = envio.reconciliar(venda, {"email": plataforma}, agora=_depois(venda, mensagem, 11))
    assert plataforma.conferidas == [mensagem]
    assert resultado.enviadas == [mensagem]
    linha = _linha(venda, mensagem)
    assert (linha["estado"], linha["referencia"], linha["conferida"], linha["enviada_em"]) == ("enviada", referencia, 1, enviando_em)
    assert venda.execute("SELECT estado FROM porta WHERE id = 1").fetchone()[0] == "tentada"
    with pytest.raises(envio.EnvioRecusado):
        envio.marcar_enviando(venda, mensagem, conta_id=1)
    # a rodada seguinte não confere de novo o que já saiu
    envio.reconciliar(venda, {"email": plataforma}, agora=_depois(venda, mensagem, 30))
    assert plataforma.conferidas == [mensagem]


@pytest.mark.parametrize("achou", [None, False])
def test_enviando_velho_que_nao_saiu_volta_para_a_fila_e_so_entao_repete(venda, achou):
    mensagem = envio.registrar(venda, porta_id=5, passo="primeira", texto="Bom dia")
    envio.marcar_enviando(venda, mensagem, conta_id=1)
    eventos = []

    def conferidor(linha):
        eventos.append(("conferiu", int(linha["id"]), linha["canal"], linha["endereco"], linha["chave_envio"]))
        return achou

    # antes da conferência, a repetição é recusada
    with pytest.raises(envio.EnvioRecusado):
        envio.marcar_enviando(venda, mensagem, conta_id=1)
    agora = _depois(venda, mensagem, 11)
    resultado = envio.reconciliar(venda, {"email": conferidor}, agora=agora)
    assert resultado.de_volta_na_fila == [mensagem]
    linha = _linha(venda, mensagem)
    assert (linha["estado"], linha["enviando_em"], linha["agendada_para"], linha["tentativas"]) == ("fila", None, agora, 0)
    assert linha["erro"].startswith("reconciliacao:")
    # só agora o remetente repete, e a mesma linha (a mesma chave) é que sai
    envio.marcar_enviando(venda, mensagem, conta_id=1)
    envio.marcar_enviada(venda, mensagem, referencia="<nova@mail.exemplo.com.br>")
    assert eventos == [("conferiu", mensagem, "email", "atendimento@exemplo.mg.gov.br", linha["chave_envio"])]
    assert tuple(venda.execute("SELECT COUNT(*), MAX(estado) FROM mensagem").fetchone()) == (1, "enviada")


def test_sem_conferencia_a_mensagem_fica_em_enviando(venda):
    email = envio.registrar(venda, porta_id=5, passo="primeira", texto="Bom dia")
    envio.marcar_enviando(venda, email, conta_id=1)
    zap = envio.registrar(venda, porta_id=3, passo="primeira", texto="Bom dia")
    envio.marcar_enviando(venda, zap)
    caiu = Plataforma(TimeoutError("IMAP fora do ar"))
    resultado = envio.reconciliar(venda, {"email": caiu}, agora=_depois(venda, email, 15))
    assert set(resultado.sem_conferencia) == {email, zap}
    assert "TimeoutError" in resultado.sem_conferencia[email]
    assert "whatsapp" in resultado.sem_conferencia[zap]
    assert resultado.de_volta_na_fila == [] and resultado.enviadas == []
    assert {_linha(venda, i)["estado"] for i in (email, zap)} == {"enviando"}
    with pytest.raises(envio.EnvioRecusado):
        envio.marcar_enviando(venda, email, conta_id=1)
    # na rodada seguinte, com a plataforma de volta, as duas se resolvem
    seguinte = envio.reconciliar(
        venda, {"email": Plataforma("<x@mail.exemplo.com.br>"), "whatsapp": Plataforma(None)}, agora=_depois(venda, email, 20)
    )
    assert (seguinte.enviadas, seguinte.de_volta_na_fila) == ([email], [zap])


def test_nao_saiu_e_pediu_para_sair_vai_para_falhou(venda):
    mensagem = envio.registrar(venda, porta_id=1, passo="primeira", texto="Bom dia")
    envio.marcar_enviando(venda, mensagem, conta_id=1)
    with db.escrever(venda):  # gravado por fora, sem o cancelamento do nao_contatar.gravar
        venda.execute(
            "INSERT INTO nao_contatar (chave_hash, tipo, motivo, em) VALUES (%s, 'endereco', 'pediu_sair', %s)",
            (nao_contatar.chave_endereco("ana@exemplo.mg.gov.br"), db.agora_iso()),
        )
    resultado = envio.reconciliar(venda, {"email": Plataforma(None)}, agora=_depois(venda, mensagem, 11))
    assert resultado.barradas == [mensagem]
    linha = _linha(venda, mensagem)
    assert (linha["estado"], linha["classe_erro"], linha["erro"]) == ("falhou", "permanente", "nao_contatar")


def test_remetente_lento_que_terminou_durante_a_conferencia_nao_e_tocado(venda):
    mensagem = envio.registrar(venda, porta_id=5, passo="primeira", texto="Bom dia")
    envio.marcar_enviando(venda, mensagem, conta_id=1)

    def conferidor(linha):
        envio.marcar_enviada(venda, int(linha["id"]), referencia="<lento@mail.exemplo.com.br>")
        return None

    resultado = envio.reconciliar(venda, {"email": conferidor}, agora=_depois(venda, mensagem, 11))
    assert resultado.mudaram == [mensagem]
    linha = _linha(venda, mensagem)
    assert (linha["estado"], linha["referencia"]) == ("enviada", "<lento@mail.exemplo.com.br>")


def test_enviando_sem_hora_conta_como_velho_e_a_hora_precisa_de_fuso(venda):
    mensagem = envio.registrar(venda, porta_id=5, passo="primeira", texto="Bom dia")
    with db.escrever(venda):
        venda.execute("UPDATE mensagem SET estado = 'enviando' WHERE id = %s", (mensagem,))
    assert [int(linha["id"]) for linha in envio.enviando_velhos(venda)] == [mensagem]
    with pytest.raises(ValueError):
        envio.enviando_velhos(venda, agora="2026-12-02T10:00:00")
    with pytest.raises(ValueError):
        envio.reconciliar(venda, {}, minutos=0)
    # a hora em outro fuso é convertida para -03:00 antes de comparar
    outra = envio.registrar(venda, porta_id=1, passo="primeira", texto="Bom dia")
    envio.marcar_enviando(venda, outra, conta_id=1)
    em_utc = _depois(venda, outra, 11, fuso=dt.timezone.utc)
    assert em_utc.endswith("+00:00")
    assert {int(linha["id"]) for linha in envio.enviando_velhos(venda, agora=em_utc)} == {mensagem, outra}
    assert [int(linha["id"]) for linha in envio.enviando_velhos(venda, agora=_depois(venda, outra, 5))] == [mensagem]


def _enviando_a_mao(con, mensagem_id, enviando_em):
    """Põe a mensagem em enviando por fora do remetente, com a hora pedida ou sem hora."""
    with db.escrever(con):
        con.execute("UPDATE mensagem SET estado = 'enviando', enviando_em = %s WHERE id = %s", (enviando_em, mensagem_id))


def test_enviando_velhos_vem_do_sem_hora_para_o_mais_novo(venda):
    # os ids crescem ao contrário da hora, para a ordem não sair do id por acaso
    nova = envio.registrar(venda, porta_id=5, passo="primeira", texto="Bom dia")
    antiga = envio.registrar(venda, porta_id=1, passo="primeira", texto="Bom dia")
    sem_hora = envio.registrar(venda, porta_id=3, passo="primeira", texto="Bom dia")
    _enviando_a_mao(venda, nova, "2026-12-02T09:40:00-03:00")
    _enviando_a_mao(venda, antiga, "2026-12-02T09:30:00-03:00")
    _enviando_a_mao(venda, sem_hora, None)
    rastro = _Rastro(venda)
    rastro.ligar()
    try:
        velhas = envio.enviando_velhos(venda, agora="2026-12-02T10:00:00-03:00")
    finally:
        rastro.desligar()
    comandos = rastro.comandos
    assert [int(linha["id"]) for linha in velhas] == [sem_hora, antiga, nova]
    # o lugar do nulo fica escrito na consulta, porque sem ele o Postgres poria o sem hora por último
    assert any("NULLS FIRST" in comando for comando in comandos)


def test_releitura_compara_o_enviando_em_aceitando_o_nulo(venda):
    saiu = envio.registrar(venda, porta_id=5, passo="primeira", texto="Bom dia")
    mudou = envio.registrar(venda, porta_id=1, passo="primeira", texto="Bom dia")
    _enviando_a_mao(venda, saiu, None)
    _enviando_a_mao(venda, mudou, None)
    rastro = _Rastro(venda)

    def conferidor(linha):
        if int(linha["id"]) == mudou:  # outro processo grava a hora enquanto a plataforma é conferida
            _enviando_a_mao(venda, mudou, db.agora_iso())
        rastro.ligar()
        return True

    try:
        resultado = envio.reconciliar(venda, {"email": conferidor})
    finally:
        rastro.desligar()
    comandos = rastro.comandos
    # nulo com nulo é a mesma linha (com "=" ela sumiria), e nulo com hora é linha que mudou
    assert (resultado.enviadas, resultado.mudaram) == ([saiu], [mudou])
    assert (_linha(venda, saiu)["estado"], _linha(venda, mudou)["estado"]) == ("enviada", "enviando")
    assert _linha(venda, saiu)["enviada_em"] is not None
    assert any("IS NOT DISTINCT FROM" in comando for comando in comandos)


@pytest.mark.parametrize("fora", ["", "   ", 0, 1])
def test_resposta_fora_do_contrato_fica_em_enviando_com_o_motivo(venda, fora):
    mensagem = envio.registrar(venda, porta_id=5, passo="primeira", texto="Bom dia")
    envio.marcar_enviando(venda, mensagem, conta_id=1)
    plataforma = Plataforma(fora)
    resultado = envio.reconciliar(venda, {"email": plataforma}, agora=_depois(venda, mensagem, 11))
    # não vira enviada sem prova (perderia a mensagem calada) nem volta para a fila (poderia sair duas vezes)
    assert plataforma.conferidas == [mensagem]
    assert (resultado.enviadas, resultado.de_volta_na_fila) == ([], [])
    assert "fora do contrato" in resultado.sem_conferencia[mensagem]
    linha = _linha(venda, mensagem)
    assert (linha["estado"], linha["referencia"], linha["conferida"]) == ("enviando", None, 0)
    assert venda.execute("SELECT estado FROM porta WHERE id = 5").fetchone()[0] == "por_tentar"
    # na rodada seguinte, com a resposta dentro do contrato, ela se resolve
    seguinte = envio.reconciliar(venda, {"email": Plataforma("<ok@mail.exemplo.com.br>")}, agora=_depois(venda, mensagem, 20))
    assert seguinte.enviadas == [mensagem]


def test_reconciliar_recusa_a_transacao_aberta(venda):
    mensagem = envio.registrar(venda, porta_id=5, passo="primeira", texto="Bom dia")
    envio.marcar_enviando(venda, mensagem, conta_id=1)
    plataforma = Plataforma(None)
    with db.escrever(venda):
        with pytest.raises(RuntimeError, match="fora de transacao"):
            envio.reconciliar(venda, {"email": plataforma}, agora=_depois(venda, mensagem, 11))
    assert plataforma.conferidas == []
    assert _linha(venda, mensagem)["estado"] == "enviando"


# A gravação à mão do caso saiu, a mesma que o runbook manda rodar no psql (seção "Mensagem parada em
# enviando", que entra no docs/runbook.md depois do merge da fase 0 e do login). Ela marca a porta por_tentar
# como tentada, como _gravar_enviada, e a porta vem antes porque o filtro dela lê a mensagem ainda em enviando.
SAIU_A_MAO = (
    "UPDATE porta SET estado = 'tentada', tentada_em = (SELECT COALESCE(enviando_em, %(agora)s) FROM mensagem WHERE id = %(id)s) "
    "WHERE id = (SELECT porta_id FROM mensagem WHERE id = %(id)s AND estado = 'enviando') AND estado = 'por_tentar'",
    "UPDATE mensagem SET estado = 'enviada', enviada_em = COALESCE(enviando_em, %(agora)s), conferida = 1, "
    "referencia = %(referencia)s WHERE id = %(id)s AND estado = 'enviando'",
)


def test_gravacao_a_mao_do_runbook_deixa_o_mesmo_estado_que_a_reconciliacao(venda):
    pela_funcao = envio.registrar(venda, porta_id=5, passo="primeira", texto="Bom dia")
    pela_mao = envio.registrar(venda, porta_id=1, passo="primeira", texto="Bom dia")
    envio.marcar_enviando(venda, pela_funcao, conta_id=1)
    envio.marcar_enviando(venda, pela_mao, conta_id=1)
    agora = _depois(venda, pela_funcao, 11)
    with db.escrever(venda):
        for comando in SAIU_A_MAO:
            venda.execute(comando, {"id": pela_mao, "agora": agora, "referencia": "<mao@mail.exemplo.com.br>"})
    resultado = envio.reconciliar(venda, {"email": Plataforma("<funcao@mail.exemplo.com.br>")}, agora=agora)
    assert resultado.enviadas == [pela_funcao]

    def estado(mensagem_id):
        linha = _linha(venda, mensagem_id)
        porta = venda.execute("SELECT estado, tentada_em FROM porta WHERE id = %s", (linha["porta_id"],)).fetchone()
        return (
            linha["estado"], linha["conferida"], linha["enviada_em"] == linha["enviando_em"],
            porta["estado"], porta["tentada_em"] == linha["enviando_em"],
        )

    assert estado(pela_mao) == estado(pela_funcao) == ("enviada", 1, True, "tentada", True)
