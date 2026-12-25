"""O porteiro da publicação (scripts/porteiro_leitores.py): a leitura da expressão dos relógios, a previsão da próxima
rodada e a decisão de esperar. As horas do registro são as medidas em 13/12/2026 no leitor de 15 minutos (começo aos
8 minutos e 27 segundos de cada quarto de hora, rodada de 10 a 11 s). Nenhum teste usa rede: o aws e o gh são uma
função de mentira. O caminho inteiro, com o merge, está em tests/test_publica.py."""
import json
import socket
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
import porteiro_leitores as porteiro  # noqa: E402

sys.path.insert(0, str(RAIZ / "scripts" / "aws"))
import etiqueta_fontes  # noqa: E402

LACO = {"nome": "carga-mapa-laco-pncp", "expressao": "rate(15 minutes)", "fuso": "UTC", "funcao": "carga-mapa-laco-pncp"}
PREGAO = {"nome": "carga-mapa-leitor-pregao", "expressao": "cron(47 * * * ? *)", "fuso": "UTC",
          "funcao": "carga-mapa-leitor-pregao"}
# 13/12/2026 às 17:00:00 da hora universal, uma hora cheia, para o minuto do cron ficar fácil de ler.
HORA_CHEIA = datetime(2026, 12, 13, 17, 0, 0, tzinfo=timezone.utc).timestamp()


def terminada(comecou_em_s, duracao_s=10.0):
    return {"inicio_s": comecou_em_s, "duracao_s": duracao_s}


# ---------------------------------------------------------------- a expressão do relógio


@pytest.mark.parametrize("expressao, esperado", [
    ("rate(15 minutes)", 900), ("rate(1 minute)", 60), ("rate(1 hour)", 3600), ("rate(2 hours)", 7200),
    ("rate(1 day)", 86400), ("cron(47 * * * ? *)", None), ("at(2026-12-13T17:00:00)", None)])
def test_o_periodo_do_relogio_de_ritmo_fixo(expressao, esperado):
    assert porteiro.periodo_s(expressao) == esperado


@pytest.mark.parametrize("texto, esperado", [
    ("47", {47}), ("*", set(range(60))), ("20/20", {20, 40}), ("*/15", {0, 15, 30, 45}), ("5,35", {5, 35}),
    ("6-11", {6, 7, 8, 9, 10, 11}), ("0-30/10", {0, 10, 20, 30}), ("abc", None), ("70", None), ("5/0", None),
    ("11-6", None)])
def test_o_campo_de_minuto_do_cron(texto, esperado):
    assert porteiro._campo(texto, 0, 59) == esperado


def test_o_relogio_de_ritmo_fixo_preve_a_partir_do_ultimo_comeco_lido():
    ultimo = HORA_CHEIA - 400
    assert porteiro.inicios_previstos("rate(15 minutes)", "UTC", ultimo, HORA_CHEIA, HORA_CHEIA + 1500) == [
        ultimo + 900, ultimo + 1800]
    # O último começo lido nunca volta como previsto, mesmo com a busca começando antes dele.
    assert porteiro.inicios_previstos("rate(15 minutes)", "UTC", ultimo, ultimo - 50, HORA_CHEIA) == []


def test_o_relogio_de_ritmo_fixo_sem_rodada_no_registro_trava():
    with pytest.raises(porteiro.Travado, match="não dá para prever"):
        porteiro.inicios_previstos("rate(15 minutes)", "UTC", None, HORA_CHEIA, HORA_CHEIA + 900)


def test_o_relogio_de_horario_preve_pelo_minuto_e_pela_hora_no_fuso_dele():
    assert porteiro.inicios_previstos("cron(47 * * * ? *)", "UTC", None, HORA_CHEIA, HORA_CHEIA + 3600) == [
        HORA_CHEIA + 47 * 60]
    # 17:00 da hora universal são 14:00 em São Paulo: a reserva das 6 às 11 não roda, e a das 14 roda.
    assert porteiro.inicios_previstos("cron(20/20 6-11 * * ? *)", "America/Sao_Paulo", None, HORA_CHEIA,
                                      HORA_CHEIA + 3600) == []
    assert porteiro.inicios_previstos("cron(20/20 14 * * ? *)", "America/Sao_Paulo", None, HORA_CHEIA,
                                      HORA_CHEIA + 3600) == [HORA_CHEIA + 20 * 60, HORA_CHEIA + 40 * 60]
    # O campo de dia é ignorado: o relógio de um dia só da semana é previsto todo dia, o que só faz esperar a mais.
    assert porteiro.inicios_previstos("cron(15 17 ? * MON *)", "UTC", None, HORA_CHEIA, HORA_CHEIA + 3600) == [
        HORA_CHEIA + 15 * 60]


@pytest.mark.parametrize("expressao", ["at(2026-12-13T17:00:00)", "cron(L * * * ? *)", "qualquer coisa", ""])
def test_expressao_que_o_porteiro_nao_le_trava(expressao):
    with pytest.raises(porteiro.Travado, match="não sabe ler"):
        porteiro.inicios_previstos(expressao, "UTC", HORA_CHEIA, HORA_CHEIA, HORA_CHEIA + 900)


# ---------------------------------------------------------------- a imagem das fontes


def test_o_arquivo_que_entra_na_imagem_das_fontes_e_reconhecido():
    assert porteiro.muda_a_imagem_das_fontes(["contato/fontes/sapl.py"])
    assert porteiro.muda_a_imagem_das_fontes(["carga_mapa/laco.py"])
    assert porteiro.muda_a_imagem_das_fontes(["carga_mapa/dbt/models/x.sql"])
    assert porteiro.muda_a_imagem_das_fontes(["README.md", "scripts/aws/requisitos_lambda.txt"])
    assert porteiro.muda_a_imagem_das_fontes(["carga_mapa/Dockerfile"])
    # A pasta terraform fica fora da imagem: o asterisco de carga_mapa/*.py para na barra.
    assert not porteiro.muda_a_imagem_das_fontes(["carga_mapa/terraform/variables.tf", "scripts/publica.py",
                                                  ".github/workflows/publica.yml", "contato.md", "tests/test_x.py"])
    assert not porteiro.muda_a_imagem_das_fontes([])


def test_a_lista_cortada_do_gh_conta_como_imagem_nova():
    assert porteiro.muda_a_imagem_das_fontes([f"docs/{n}.md" for n in range(100)])


def test_toda_entrada_da_etiqueta_das_fontes_e_coberta_pelo_porteiro():
    """A lista é a mesma do scripts/aws/etiqueta_fontes.py: a entrada nova de lá vale aqui sem mais nada."""
    assert porteiro.ENTRADAS is etiqueta_fontes.ENTRADAS
    for entrada in etiqueta_fontes.ENTRADAS:
        exemplo = entrada.replace(":(glob)", "").replace("*", "exemplo")
        assert porteiro.muda_a_imagem_das_fontes([exemplo]), entrada


# ---------------------------------------------------------------- a decisão


def test_caminho_livre_com_a_proxima_rodada_longe_do_trecho():
    # A última rodada começou há 300 s: a próxima começa em 600 s, depois do trecho de 60 a 200 s.
    observado = {LACO["nome"]: ([terminada(HORA_CHEIA - 300)], 10.0)}
    assert porteiro.bloqueios([LACO], observado, HORA_CHEIA, 60, 200) == []


def test_rodada_que_cabe_inteira_antes_do_trecho_nao_segura():
    # A próxima começa em 20 s e dura até 30 s (o piso): termina aos 50 s, antes dos 60 s do começo do trecho.
    observado = {LACO["nome"]: ([terminada(HORA_CHEIA - 880)], 10.0)}
    assert porteiro.bloqueios([LACO], observado, HORA_CHEIA, 60, 200) == []


@pytest.mark.parametrize("comecou_ha_s, falta_s", [(865, 35), (780, 120), (701, 199)])
def test_rodada_prevista_dentro_do_trecho_segura_ate_caber_antes_dele(comecou_ha_s, falta_s):
    observado = {LACO["nome"]: ([terminada(HORA_CHEIA - comecou_ha_s)], 10.0)}
    achados = porteiro.bloqueios([LACO], observado, HORA_CHEIA, 60, 200)
    assert len(achados) == 1
    chave, frase, espera = achados[0]
    assert f"começa em {falta_s} s" in frase and "de 60 a 200 s depois do merge" in frase
    assert espera == falta_s + 30 - 60 + 1  # a rodada prevista dura 30 s e tem de acabar antes dos 60 s


def test_rodada_em_andamento_segura():
    observado = {LACO["nome"]: ([terminada(HORA_CHEIA - 904), terminada(HORA_CHEIA - 4, None)], 10.0)}
    achados = porteiro.bloqueios([LACO], observado, HORA_CHEIA, 60, 200)
    assert [chave for chave, _, _ in achados] == ["carga-mapa-laco-pncp:andamento"]
    assert "rodada em andamento, começada há 4 s" in achados[0][1]


def test_rodada_prevista_para_agora_segura_ate_o_registro_mostrar_o_fim():
    # O registro ainda não trouxe a rodada que começou há 3 s: a última lida é a de 903 s atrás.
    sem_a_linha = {LACO["nome"]: ([terminada(HORA_CHEIA - 903)], 10.0)}
    assert [c for c, _, _ in porteiro.bloqueios([LACO], sem_a_linha, HORA_CHEIA, 60, 200)] == [
        "carga-mapa-laco-pncp:agora"]
    com_o_fim = {LACO["nome"]: ([terminada(HORA_CHEIA - 903), terminada(HORA_CHEIA - 13)], 10.0)}
    assert porteiro.bloqueios([LACO], com_o_fim, HORA_CHEIA, 60, 200) == []


def test_o_leitor_de_pregao_do_minuto_47_segura_pela_duracao_medida():
    # São 17:45:00. O leitor de pregão começa em 120 s e a maior rodada lida durou 46 s: a prevista dura 69 s.
    agora = HORA_CHEIA + 45 * 60
    observado = {LACO["nome"]: ([terminada(agora - 393)], 10.0), PREGAO["nome"]: ([terminada(agora - 3480, 46.0)], 46.0)}
    achados = porteiro.bloqueios([LACO, PREGAO], observado, agora, 60, 200)
    assert [chave.split(":")[0] for chave, _, _ in achados] == [PREGAO["nome"]]
    assert achados[0][2] == 120 + 69 - 60 + 1


def test_relogio_sem_nenhuma_duracao_no_registro_conta_o_teto_da_funcao():
    # Sem nenhum fim lido, a rodada prevista vale 900 s. O cron do minuto 47 visto às 17:50 ainda segura.
    agora = HORA_CHEIA + 50 * 60
    achados = porteiro.bloqueios([PREGAO], {PREGAO["nome"]: ([], None)}, agora, 60, 200)
    assert [chave for chave, _, _ in achados] == [f"{PREGAO['nome']}:agora"]


# ---------------------------------------------------------------- a espera, com o aws e o gh de mentira


class Resposta:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


class Nuvem:
    """O gh e o aws que o porteiro chama. O registro do leitor é uma função da hora, para a rodada andar com o relógio."""

    def __init__(self, registro, publicando=(), falha_em=None):
        self.registro, self.publicando, self.falha_em = registro, list(publicando), falha_em
        self.hora, self.saida, self.chamadas = HORA_CHEIA, [], []

    def __call__(self, args):
        self.chamadas.append(args)
        if self.falha_em and args[:len(self.falha_em)] == self.falha_em:
            return Resposta("", 254, "An error occurred (AccessDenied) arn:aws:iam::123456789012:user/agentes")
        if args[:3] == ["gh", "run", "list"]:
            return Resposta(json.dumps(self.publicando.pop(0) if self.publicando else []))
        if args[:3] == ["aws", "scheduler", "list-schedules"]:
            return Resposta(json.dumps([LACO["nome"]]))
        if args[:3] == ["aws", "scheduler", "get-schedule"]:
            return Resposta(json.dumps({"expressao": LACO["expressao"], "fuso": None,
                                        "alvo": "arn:aws:lambda:us-east-1:123456789012:function:carga-mapa-laco-pncp"}))
        if args[:3] == ["aws", "logs", "filter-log-events"]:
            assert "/aws/lambda/carga-mapa-laco-pncp" in args and porteiro.FILTRO in args
            return Resposta(json.dumps(self.registro(self.hora)))
        raise AssertionError(f"comando que o teste não esperava: {args}")

    def dorme(self, segundos):
        self.hora += segundos

    def espera(self, fim_critico_s=200, teto_s=900):
        return porteiro.espera_caminho_livre("agentes", "us-east-1", "ramonfilho/contato", fim_critico_s, teto_s,
                                             self, lambda: self.hora, self.dorme, self.saida.append)


def registro_do_laco(comeco_s, duracao_s=10.0):
    """O registro de um leitor que começa uma rodada em comeco_s e em todo múltiplo de 900 s antes dele."""
    def linhas(hora):
        achadas = []
        for n, inicio in enumerate((comeco_s - 900, comeco_s)):
            if inicio > hora:
                continue
            achadas.append([int(inicio * 1000), f"START RequestId: pedido-{n} Version: $LATEST\n"])
            if inicio + duracao_s <= hora:
                achadas.append([int((inicio + duracao_s) * 1000),
                                f"REPORT RequestId: pedido-{n}\tDuration: {duracao_s * 1000:.2f} ms\tBilled Duration: 1 ms"])
        return achadas
    return linhas


def test_a_espera_libera_na_hora_com_o_caminho_livre():
    nuvem = Nuvem(registro_do_laco(HORA_CHEIA + 600))
    assert nuvem.espera() == 0
    assert "O porteiro liberou a publicação depois de 0 s" in nuvem.saida[-1]
    assert "1 relógios ligados" in nuvem.saida[-1]


def test_a_espera_atravessa_a_rodada_prevista_e_libera_quando_ela_cabe_antes_do_trecho():
    nuvem = Nuvem(registro_do_laco(HORA_CHEIA + 120))
    esperou = nuvem.espera()
    assert esperou == 91  # 120 s até o começo, mais 30 s da rodada prevista, menos os 60 s do começo do trecho
    assert sum("A próxima rodada do relógio" in frase for frase in nuvem.saida) == 1  # o aviso sai uma vez só


def test_a_espera_acompanha_a_rodada_em_andamento_ate_o_fim():
    nuvem = Nuvem(registro_do_laco(HORA_CHEIA - 2, duracao_s=11.0))
    esperou = nuvem.espera()
    assert 9 <= esperou <= 15
    assert "rodada em andamento" in "\n".join(nuvem.saida)


def test_a_espera_segura_enquanto_ha_outra_publicacao():
    outra = [{"databaseId": 7, "status": "queued", "url": "https://github.com/ramonfilho/contato/actions/runs/7"}]
    nuvem = Nuvem(registro_do_laco(HORA_CHEIA + 600), publicando=[outra, outra, outra])
    assert nuvem.espera() == 15
    assert "Outra publicação está em andamento" in nuvem.saida[0]


def test_o_teto_da_espera_trava():
    nuvem = Nuvem(registro_do_laco(HORA_CHEIA + 120))
    with pytest.raises(porteiro.Travado, match="no teto de 30 s"):
        nuvem.espera(teto_s=30)


@pytest.mark.parametrize("comando", [["gh", "run", "list"], ["aws", "scheduler", "list-schedules"],
                                     ["aws", "scheduler", "get-schedule"], ["aws", "logs", "filter-log-events"]])
def test_leitura_que_falha_trava_sem_mostrar_o_erro_da_aws(comando):
    nuvem = Nuvem(registro_do_laco(HORA_CHEIA + 600), falha_em=comando)
    with pytest.raises(porteiro.Travado) as travou:
        nuvem.espera()
    assert "não conseguiu ler" in str(travou.value)
    assert "arn:aws" not in str(travou.value) and "123456789012" not in str(travou.value)


def test_o_porteiro_so_le():
    nuvem = Nuvem(registro_do_laco(HORA_CHEIA + 120))
    nuvem.espera()
    verbos = {(c[0], c[2]) for c in nuvem.chamadas}
    assert verbos == {("gh", "list"), ("aws", "list-schedules"), ("aws", "get-schedule"), ("aws", "filter-log-events")}


# ---------------------------------------------------------------- só a PR que muda o banco espera (14/12/2026)


def arquivos_da_pr(*caminhos):
    return [{"path": c, "additions": 1, "deletions": 0} for c in caminhos]


def test_a_pasta_das_migracoes_e_a_que_o_banco_le():
    assert (RAIZ / porteiro.PASTA_DAS_MIGRACOES / "0001_init.sql").is_file()
    codigo_do_banco = (RAIZ / "contato" / "db.py").read_text(encoding="utf-8")
    assert 'PASTA_MIGRACOES = Path(__file__).resolve().parent / "migrations"' in codigo_do_banco


def test_pr_que_nao_toca_migracao_nao_espera():
    espera, frase = porteiro.muda_o_formato_do_banco(arquivos_da_pr(
        "carga_mapa/laco.py", "contato/db.py", "contato/lambdas/banco.py", "carga_mapa/terraform/laco.tf",
        "docs/contato/migrations/nota.md", "contato/migrations.py"))
    assert espera is False
    assert frase == ("O porteiro não esperou e o merge segue direto: a PR não muda o formato do banco (nenhum dos 6 "
                     "arquivos dela fica em contato/migrations/).")


@pytest.mark.parametrize("caminho", ["contato/migrations/0023_tabela_nova.sql",
                                     "contato/migrations/volta/0023_tabela_nova.sql",
                                     "contato/migrations/0001_init.sql"])
def test_pr_que_toca_uma_migracao_espera(caminho):
    espera, frase = porteiro.muda_o_formato_do_banco(arquivos_da_pr("contato/db.py", caminho, "tests/test_db.py"))
    assert espera is True
    assert frase == f"O porteiro espera a janela dos leitores, como antes: a PR muda o formato do banco ({caminho})."


def test_a_frase_mostra_tres_migracoes_e_conta_as_outras():
    cinco = [f"contato/migrations/00{n}_x.sql" for n in range(23, 28)]
    espera, frase = porteiro.muda_o_formato_do_banco(arquivos_da_pr(*cinco))
    assert espera is True
    assert frase.endswith("(contato/migrations/0023_x.sql, contato/migrations/0024_x.sql, "
                          "contato/migrations/0025_x.sql e mais 2).")


@pytest.mark.parametrize("arquivos", [None, "contato/db.py", {}, [], [None], ["contato/db.py"], [{"path": ""}],
                                      [{"path": 7}], [{"additions": 1}],
                                      [{"path": f"docs/{n}.md"} for n in range(100)]])
def test_na_duvida_sobre_a_lista_de_arquivos_o_porteiro_espera(arquivos):
    espera, frase = porteiro.muda_o_formato_do_banco(arquivos)
    assert espera is True
    assert frase.startswith("O porteiro espera como antes, na dúvida: ")


# ---------------------------------------------------------------- os toques do piloto não contam (21/12/2026)

TOQUE_DE_FORA = "carga-mapa-compras-toque-edital-de-fora"


def _relogios_lidos(nomes):
    """O que relogios_ligados devolve quando a lista da AWS traz estes nomes, e os nomes que o get-schedule leu."""
    lidos = []

    def roda(args):
        if args[:3] == ["aws", "scheduler", "list-schedules"]:
            assert "--name-prefix" in args and args[args.index("--name-prefix") + 1] == "carga-mapa"
            return Resposta(json.dumps(nomes))
        assert args[:3] == ["aws", "scheduler", "get-schedule"]
        nome = args[args.index("--name") + 1]
        lidos.append(nome)
        return Resposta(json.dumps({"expressao": "rate(5 minutes)", "fuso": None,
                                    "alvo": f"arn:aws:lambda:us-east-1:123456789012:function:{nome}"}))

    return [r["nome"] for r in porteiro.relogios_ligados("agentes", "us-east-1", roda)], sorted(lidos)


def test_a_lista_dos_toques_e_fechada_e_tem_so_os_quatro_nomes_do_piloto():
    assert porteiro.RELOGIOS_DE_TOQUE == frozenset({"carga-mapa-compras-toque-tela", "carga-mapa-compras-toque-banco", "carga-mapa-compras-toque-sentido",
                                                    TOQUE_DE_FORA})
    texto = (RAIZ / "carga_mapa" / "terraform" / "compras_toque.tf").read_text(encoding="utf-8")
    assert '"${var.prefixo}-compras-toque-${each.key}"' in texto and "tela" in texto and "banco" in texto
    de_fora = (RAIZ / "carga_mapa" / "terraform" / "compras_edital_de_fora.tf").read_text(encoding="utf-8")
    assert '"${var.prefixo}-compras-toque-edital-de-fora"' in de_fora and 'jsonencode({ toque = "edital_de_fora" })' in de_fora


def test_os_dois_toques_ficam_fora_e_nao_sao_nem_lidos():
    nomes = ["carga-mapa-compras-toque-banco", "carga-mapa-laco-pncp", "carga-mapa-compras-toque-tela"]
    contados, lidos = _relogios_lidos(nomes)
    assert contados == ["carga-mapa-laco-pncp"] and lidos == ["carga-mapa-laco-pncp"]


@pytest.mark.parametrize("nome", [
    "carga-mapa-laco-pncp", "carga-mapa-reserva-pncp", "carga-mapa-leitor-pregao-concorrencia-inexigibilidade",
    "carga-mapa-leitor-lento-contratos", "carga-mapa-comparacao-tce-mg", "carga-mapa-conferencia-prorrogacao",
    "carga-mapa-leitura-do-modelo", "carga-mapa-historico-contratos", "carga-mapa-compras-leitor-compras",
    "carga-mapa-compras-rotinas", "carga-mapa-compras-leitura-imagem",
    # nomes parecidos com os dos toques: só o nome exato fica de fora
    "carga-mapa-compras-toque-tela-2", "carga-mapa-compras-toque-outro", "carga-mapa-compras-toque",
    "carga-mapa-toque-tela", "carga-mapa-compras-toque-banco-copia", "Carga-Mapa-Compras-Toque-Tela",
    "carga-mapa-compras-toque-edital-de-fora-2", "carga-mapa-compras-edital-de-fora",
])
def test_qualquer_outro_relogio_da_carga_ligado_continua_contando(nome):
    contados, lidos = _relogios_lidos([nome, "carga-mapa-compras-toque-tela"])
    assert contados == [nome] and lidos == [nome]


def test_o_toque_da_busca_de_fora_nao_tranca_a_publicacao_que_muda_o_banco():
    """O trecho protegido, com a imagem das fontes, é mais comprido que os 5 minutos deste relógio: contado como leitor, ele segura em todo
    segundo do ritmo dele, e a publicação só acaba no teto da espera. Por isso ele fica de fora e nem é lido."""
    toque = {"nome": TOQUE_DE_FORA, "expressao": "rate(5 minutes)", "fuso": "UTC", "funcao": "carga-mapa-compras-edital-de-fora"}
    for passaram_s in range(1, 300):
        observado = {TOQUE_DE_FORA: ([terminada(HORA_CHEIA - passaram_s, 0.8)], 0.8)}
        assert porteiro.bloqueios([toque], observado, HORA_CHEIA, porteiro.INICIO_CRITICO_S, porteiro.FIM_CRITICO_COM_IMAGEM_S)
    contados, lidos = _relogios_lidos([TOQUE_DE_FORA, "carga-mapa-laco-pncp"])
    assert contados == ["carga-mapa-laco-pncp"] and lidos == ["carga-mapa-laco-pncp"]


def test_o_toque_da_busca_de_fora_so_le_o_arquivo_dela_no_deposito(monkeypatch):
    """É o que deixa o porteiro não contar este relógio: o toque não abre banco, não chama o Portal e não grava. Se ele passar a fazer uma
    dessas coisas, este teste reprova, e o nome sai da lista."""
    from contato import entrega_do_edital_de_fora as entrega
    from contato import indice_de_fora
    pedidos = []

    class Conexao:
        def __init__(self, host, **_):
            self.host = host

        def request(self, metodo, caminho, body=None, headers=None):
            pedidos.append((metodo, self.host, caminho.split("/")[1], body))

        def getresponse(self):
            return types.SimpleNamespace(status=404, read=lambda: b"")

        def close(self):
            pass

    def proibido(*_, **__):
        raise AssertionError("o toque abriu uma conexão que não é a do arquivo da busca")

    for nome, valor in {"AWS_ACCESS_KEY_ID": "chave-de-teste", "AWS_SECRET_ACCESS_KEY": "valor-de-teste", "AWS_REGION": "us-east-1",
                        entrega.VARIAVEL_BALDE_DO_INDICE: "balde-de-teste"}.items():
        monkeypatch.setenv(nome, valor)
    monkeypatch.setattr(indice_de_fora.http.client, "HTTPSConnection", Conexao)
    monkeypatch.setattr(socket, "socket", proibido)
    monkeypatch.setattr(socket, "create_connection", proibido)
    monkeypatch.setattr(entrega, "PROCURA_PADRAO", entrega.procura_no_arquivo)
    monkeypatch.setattr(entrega, "_indice_aberto", None)
    assert entrega.handler({"toque": "edital_de_fora"}) == {"toque": "sem indice", "erro": "IndiceAusente"}
    assert set(pedidos) == {("GET", "balde-de-teste.s3.us-east-1.amazonaws.com", indice_de_fora.PASTA_NO_BALDE, None)}
