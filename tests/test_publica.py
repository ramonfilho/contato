"""A publicação num comando só (scripts/publica.py): merge com a CI verde, espera da rodada de publicação, leitura do
plano do Terraform e conferência da primeira rodada do leitor depois dela. O gh e o aws são um objeto de mentira que
responde a cada comando no formato real (copiado da publicação da PR 60, em 09/12/2026). Nenhum teste usa rede."""
import json
import re
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
import publica  # noqa: E402

COMMIT = "9270a1c" + "0" * 33


@pytest.fixture(autouse=True)
def _vez_da_contagem_do_teste(tmp_path, monkeypatch):
    monkeypatch.setattr(publica, "VEZ_DA_CONTAGEM", tmp_path / "vez" / "contagem.vez")
    monkeypatch.setattr(publica, "DURACOES", tmp_path / "duracoes" / "duracoes.json")
    monkeypatch.setattr(publica, "PASTA_DAS_RODADAS", tmp_path / "rodadas")
    # Os testes daqui são os da espera pelo relógio. A rodada que o programa chama tem os dela em test_publica_leitor.py.
    monkeypatch.setattr(publica, "motivo_para_nao_chamar", lambda *a: "o teste é o da espera pelo relógio")


LINK = "https://github.com/ramonfilho/contato/actions/runs/48266727504"
FIM_DA_PUBLICACAO = "2026-12-09T09:05:10Z"
T0 = publica.ms_de(FIM_DA_PUBLICACAO)
PEDIDO = "6a6b1913-560f-4221-a178-c98015c81d77"
ESC = "^["  # o log baixado pelo gh traz o escape da cor escrito assim, com o acento circunflexo e o colchete
# O porteiro (scripts/porteiro_leitores.py) compara a hora do relógio com a das linhas do registro dos leitores.
HORA0 = 1_797_180_000.0  # o instante em que o programa começa, em segundos desde 1970
RELOGIO_DO_LEITOR = {"carga-mapa-laco-pncp": {
    "expressao": "rate(15 minutes)", "fuso": None,
    "alvo": "arn:aws:lambda:us-east-1:123456789012:function:carga-mapa-laco-pncp"}}


# A PR que muda o formato do banco leva um arquivo de contato/migrations. Só nela o porteiro espera (14/12/2026).
MIGRACAO = "contato/migrations/0023_exemplo.sql"
# O pacote contato que o git de mentira devolve: as duas raízes do caminho do leitor (scripts/caminho_do_leitor.py), o
# db que elas carregam e um módulo do piloto de compras que nenhuma das duas carrega.
ARVORE = {
    "contato/__init__.py": "",
    "contato/lambdas/__init__.py": "",
    "contato/lambdas/banco.py": "from contato import db\n",
    "contato/lambdas/migracao.py": "from contato.db import aplica\n",
    "contato/db.py": "def aplica():\n    return 1\n",
    "contato/compras_banco.py": "from contato import db\n",
    "contato/migracoes_compras/0001_x.sql": "select 1;",
}


def rodada_do_leitor(comecou_ha_s, duracao_s=10.0, pedido="rodada-do-porteiro"):
    """As linhas START e REPORT de uma rodada, como o porteiro lê. duracao_s None é a rodada que ainda não acabou."""
    inicio_ms = int((HORA0 - comecou_ha_s) * 1000)
    linhas = [[inicio_ms, f"START RequestId: {pedido} Version: $LATEST\n"]]
    if duracao_s is not None:
        linhas.append([inicio_ms + int(duracao_s * 1000),
                       f"REPORT RequestId: {pedido}\tDuration: {duracao_s * 1000:.2f} ms\tBilled Duration: 100 ms"])
    return linhas

ANTES = {"versao": 7, "linhas": {"compra": 54387, "publicacao": 70230, "progresso_da_leitura_por_data_e_fonte": 32, "orgao": 49429}}
DEPOIS = {"versao": 8, "linhas": {"compra": 55739, "publicacao": 76081, "contrato_potencial": 41, "progresso_da_leitura_por_data_e_fonte": 33}}
MARCA_BOA = {"ligada": True, "gravadas": 12, "lotes_com_falha": 0, "publicacoes_sem_marca": 0, "erro": None}


def log(cria=0, muda=3, destroi=0):
    return "\n".join([
        f"publica\tterraform plan\t2026-12-09T09:04:20Z {ESC}[1mPlan:{ESC}[0m {ESC}[0m{cria} to add, {muda} to change, "
        f"{destroi} to destroy.",
        "publica\ttrava\t2026-12-09T09:04:22Z trava: nenhum recurso destruído, o apply pode rodar.",
        f"publica\tterraform apply\t2026-12-09T09:04:40Z Apply complete! Resources: {cria} added, {muda} changed, "
        f"{destroi} destroyed.{ESC}[0m",
    ])


def rodadas_gh(status="completed", conclusao="success"):
    return [{"databaseId": 48266727504, "status": status, "conclusion": conclusao if status == "completed" else None,
             "url": LINK, "updatedAt": FIM_DA_PUBLICACAO}]


def eventos(falhas=0, erro=None, duracao_ms=436414.88, marca=MARCA_BOA, com_fim=True, estouro=False):
    """O registro do leitor: o fim de uma rodada antiga, e a rodada que começou 197 s depois da publicação."""
    compras = {"laco": "pncp", "rota": "publicacao", "modalidade": 8, "paginas": 3, "novos": 1, "falhas": falhas,
               "publicacoes": 1,
               "releitura": {"dias": ["2026-11-11"], "paginas": 30, "falhas": 0, "publicacoes": 1350,
                             "erro": erro}}
    contratos = {"laco": "pncp", "lista": "contrato", "dias": ["2026-12-03"], "paginas": 10, "novos": 4500,
                 "falhas": 0, "publicacoes": 4500, "erro": None}
    linhas = [
        [T0 - 400_000, "REPORT RequestId: rodada-antiga\tDuration: 461516.61 ms\tBilled Duration: 461708 ms"],
        [T0 + 197_000, f"START RequestId: {PEDIDO} Version: $LATEST\n"],
        [T0 + 500_000, json.dumps(compras) + "\n"],
        [T0 + 600_000, json.dumps(contratos) + "\n"],
    ]
    if marca is not None:
        linhas.append([T0 + 600_100, json.dumps({"laco": "pncp", "marca": marca}) + "\n"])
    if estouro:
        linhas.append([T0 + 797_000, f"2026-12-09T09:18:27.000Z {PEDIDO} Task timed out after 600.00 seconds\n"])
    if com_fim:
        linhas.append([T0 + 797_100, f"REPORT RequestId: {PEDIDO}\tDuration: {duracao_ms} ms\tBilled Duration: 436654 ms"])
    return linhas


# As checklists dos cartões no quadro de mentira, pelo código curto do link: o que o checklist-ler do script do quadro
# grava no arquivo do --saida. Uma Resposta ou uma exceção no lugar da lista é a leitura que falha.
CHECKLISTS_DO_QUADRO = {
    "uaGkuEaF": [{"nome": "Busca no Catálogo Federal", "estado": "incomplete"},
                 {"nome": "Tela de compras parecidas", "estado": "complete"}],
    "1POaKXvR": [{"nome": "Minuta do edital", "estado": "incomplete"}],
    "H1bzPJMN": [{"nome": "Aviso de entrega", "estado": "complete"}],
}


class Resposta:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


class Mundo:
    """O gh e o aws de mentira, com relógio próprio. Cada lista de respostas anda uma casa por chamada, e a última
    resposta se repete."""

    def __init__(self, pr_estado="OPEN", rascunho=False, sessao=True, ci=0, rodadas=None, texto_do_log=None,
                 registro=None, estados=None, sessoes=None, arquivos=None, publicando=None, relogios=None,
                 leitores=None, arvore=None, laco="ENABLED", corpo="Item do checklist: nenhum", quadro=None,
                 checklists=None, contagens=None):
        fundida = pr_estado == "MERGED"
        self.pr = {"state": pr_estado, "isDraft": rascunho, "mergeCommit": {"oid": COMMIT} if fundida else None,
                   "url": "https://github.com/ramonfilho/contato/pull/60", "title": "PR de teste",
                   "files": [{"path": c, "additions": 1, "deletions": 0}
                             for c in (["carga_mapa/terraform/variables.tf"] if arquivos is None else arquivos)],
                   "body": corpo}
        # O script do quadro de mentira: cada chamada anda uma casa. Uma exceção na lista vira erro ao rodar o comando.
        self.checklists = CHECKLISTS_DO_QUADRO if checklists is None else checklists
        self.quadro = list(quadro if quadro is not None else [Resposta("ITEM https://trello.com/c/x | item | complete\n")])
        # O que o porteiro lê: as publicações em andamento, os relógios ligados e o registro de cada leitor. O padrão
        # é o caminho livre: nada publicando, e a última rodada do leitor de 15 minutos terminada há 5 minutos.
        self.publicando = list(publicando if publicando is not None else [[]])
        self.relogios = RELOGIO_DO_LEITOR if relogios is None else relogios
        self.leitores = list(leitores if leitores is not None else [rodada_do_leitor(300)])
        self.sessao, self.ci = sessao, ci
        self.sessoes = dict(sessoes or {})  # perfil -> a sessão dele vale. O perfil fora daqui segue o campo sessao.
        self.rodadas = list(rodadas if rodadas is not None else [rodadas_gh("in_progress"), rodadas_gh()])
        self.texto_do_log = log() if texto_do_log is None else texto_do_log
        self.registro = list(registro if registro is not None else [[], eventos(com_fim=False), eventos()])
        self.estados = list(estados if estados is not None else [ANTES, DEPOIS])
        self.arvore = arvore  # None: o teste não espera nenhum comando do git
        self.laco = laco  # o estado do relógio do leitor: "ENABLED", "DISABLED", ou "erro" (a leitura falha)
        self.chamadas, self.relogio, self.saida = [], 0.0, []
        self.contagens = list(contagens if contagens is not None else [[]])  # o registro da função da migração

    @staticmethod
    def _proxima(lista):
        return lista.pop(0) if len(lista) > 1 else lista[0]

    def __call__(self, args):
        args = [str(a) for a in args]
        self.chamadas.append(args)
        if args[:3] == ["gh", "pr", "view"]:
            return Resposta(json.dumps(self.pr))
        if len(args) > 2 and args[1] == publica.SCRIPT_DO_QUADRO and args[2] == "checklist-ler":
            lido = self.checklists.get(args[args.index("--cartao") + 1].rsplit("/", 1)[-1], [])
            if isinstance(lido, Exception):
                raise lido
            if isinstance(lido, Resposta):
                return lido
            Path(args[args.index("--saida") + 1]).write_text(
                json.dumps({"cartao": {}, "checklists": [{"nome": "Entrega", "itens": lido}]}), encoding="utf-8")
            return Resposta("Entrega\n")
        if len(args) > 1 and args[1] == publica.SCRIPT_DO_QUADRO:
            resposta = self._proxima(self.quadro)
            if isinstance(resposta, Exception):
                raise resposta
            return resposta
        if "espera_ci.py" in args[1]:
            return Resposta("CI da PR #60 verde e terminada: o merge pode sair.\n" if self.ci == 0 else "", self.ci)
        if args[:3] == ["gh", "pr", "merge"]:
            self.pr = {**self.pr, "state": "MERGED", "mergeCommit": {"oid": COMMIT}}
            return Resposta()
        if args[:3] == ["gh", "run", "list"] and "--commit" not in args:
            return Resposta(json.dumps(self._proxima(self.publicando)))
        if args[:3] == ["gh", "run", "list"]:
            assert COMMIT in args
            return Resposta(json.dumps(self._proxima(self.rodadas)))
        if args[:3] == ["aws", "scheduler", "list-schedules"]:
            return Resposta(json.dumps(sorted(self.relogios)))
        if args[:3] == ["aws", "scheduler", "get-schedule"] and args[args.index("--query") + 1] == "State":
            return Resposta("", 255, "AccessDenied") if self.laco == "erro" else Resposta(json.dumps(self.laco))
        if args[:3] == ["aws", "scheduler", "get-schedule"]:
            return Resposta(json.dumps(self.relogios[args[args.index("--name") + 1]]))
        if args[:2] == ["aws", "logs"] and publica.porteiro.FILTRO in args:
            return Resposta(json.dumps(self._proxima(self.leitores)))
        if args[:3] == ["gh", "run", "view"]:
            # Uma lista de logs anda uma casa por leitura: cada item é o texto do log ou a Resposta inteira do gh.
            log_lido = self._proxima(self.texto_do_log) if isinstance(self.texto_do_log, list) else self.texto_do_log
            return log_lido if isinstance(log_lido, Resposta) else Resposta(log_lido)
        if args[:2] == ["aws", "sts"]:
            vale = self.sessoes.get(args[args.index("--profile") + 1], self.sessao)
            return Resposta("123456789012\n") if vale else Resposta("", 255, "Your session has expired.")
        if args[:2] == ["aws", "lambda"]:
            resposta = {"ok": True, "op": "estado", "resultado": {**self._proxima(self.estados), "usuario": "dono"}}
            return Resposta(json.dumps(resposta) + json.dumps({"StatusCode": 200, "ExecutedVersion": "$LATEST"}))
        if args[:2] == ["aws", "logs"] and publica.GRUPO_DA_MIGRACAO in args:
            return Resposta(json.dumps(self._proxima(self.contagens)))
        if args[:2] == ["aws", "logs"]:
            return Resposta(json.dumps(self._proxima(self.registro)))
        if args[:2] == ["git", "-C"] and self.arvore is not None:
            return self._git(args[3:])
        raise AssertionError(f"comando que o teste não esperava: {args}")

    def _git(self, args):
        if args[0] == "cat-file":
            return Resposta("", 0 if self.arvore != "sem commit" else 128)
        if args[0] == "fetch":
            return Resposta()
        if args[0] == "ls-tree":
            assert COMMIT in args
            return Resposta("\n".join(sorted(self.arvore)) + "\n")
        if args[0] == "show":
            return Resposta(self.arvore[args[1].split(":", 1)[1]])
        raise AssertionError(f"comando do git que o teste não esperava: {args}")

    def roda_o_programa(self, *opcoes):
        def dorme(segundos):
            self.relogio += segundos

        return publica.publica(["60", *opcoes], roda=self, agora=lambda: self.relogio, dorme=dorme,
                               escreve=self.saida.append, relogio=lambda: HORA0 + self.relogio)

    def chamou(self, *comeco):
        return [c for c in self.chamadas if c[:len(comeco)] == list(comeco)]

    @property
    def texto(self):
        return "\n".join(self.saida)


# ---------------------------------------------------------------- o caminho inteiro


def test_verde_faz_o_merge_espera_a_publicacao_e_confere_a_rodada():
    mundo = Mundo()
    assert mundo.roda_o_programa() == publica.CERTO
    assert len(mundo.chamou("gh", "pr", "merge")) == 1
    assert "--squash" in mundo.chamou("gh", "pr", "merge")[0]
    assert LINK in mundo.texto
    assert "O Terraform criou 0 recursos, mudou 3 e destruiu 0." in mundo.texto
    assert "A tabela publicacao tinha 70230 linhas antes e tem 76081 depois." in mundo.texto
    assert "tabela compra" not in mundo.texto  # a tabela antiga saiu da conferência com a migração 0011
    assert "A tabela contrato_potencial tinha nenhuma linha (ainda não existia) antes e tem 41 depois." in mundo.texto
    assert "terminou em 436 s" in mundo.texto
    assert "1351 compras, 4500 contratos e 12 marcas" in mundo.texto


def test_a_espera_usa_o_intervalo_pedido():
    mundo = Mundo()
    assert mundo.roda_o_programa("--intervalo", "20") == publica.CERTO
    # Uma espera de 5 s pela publicação (o teto de INTERVALO_DA_PUBLICACAO_S) e duas de 20 s pela rodada do leitor.
    assert mundo.relogio == 45


def test_pr_que_ja_entrou_pula_o_merge():
    mundo = Mundo(pr_estado="MERGED")
    assert mundo.roda_o_programa() == publica.CERTO
    assert mundo.chamou("gh", "pr", "merge") == []
    assert "o merge foi pulado" in mundo.texto


def test_sem_merge_recusa_a_pr_aberta():
    mundo = Mundo()
    assert mundo.roda_o_programa("--sem-merge") == publica.FALHOU
    assert mundo.chamou("gh", "pr", "merge") == []
    assert mundo.chamou("gh", "run", "list") == []


def test_pr_em_rascunho_nao_publica():
    mundo = Mundo(rascunho=True)
    assert mundo.roda_o_programa() == publica.FALHOU
    assert mundo.chamou("gh", "pr", "merge") == []
    assert "rascunho" in mundo.texto


def test_ci_vermelha_nao_faz_o_merge():
    mundo = Mundo(ci=1)
    assert mundo.roda_o_programa() == publica.FALHOU
    assert mundo.chamou("gh", "pr", "merge") == []
    assert "A CI da PR 60 não está verde" in mundo.texto


# ---------------------------------------------------------------- a publicação


def test_publicacao_que_falha_sai_com_1_o_link_e_o_caminho_da_chave():
    mundo = Mundo(rodadas=[rodadas_gh(conclusao="failure")])
    assert mundo.roda_o_programa() == publica.FALHOU
    assert "terminou em failure" in mundo.texto
    assert LINK in mundo.texto
    assert "carga_mapa/terraform/variables.tf" in mundo.texto
    assert [c for c in mundo.chamou("aws", "logs") if publica.FILTRO in c] == []  # só o porteiro leu o registro


def test_recurso_destruido_falha():
    mundo = Mundo(texto_do_log=log(cria=1, muda=2, destroi=1))
    assert mundo.roda_o_programa() == publica.FALHOU
    assert "destruiu 1 recursos, e o esperado era 0" in mundo.texto
    assert LINK in mundo.texto
    # A conferência da rodada do leitor não chega a ler o registro. O porteiro leu antes do merge, com outro filtro.
    assert [c for c in mundo.chamou("aws", "logs") if publica.FILTRO in c] == []


def test_destruicao_esperada_passa():
    mundo = Mundo(texto_do_log=log(cria=1, muda=2, destroi=1))
    assert mundo.roda_o_programa("--destruicoes-esperadas", "1") == publica.CERTO


def test_log_sem_plano_falha():
    mundo = Mundo(texto_do_log="publica\tetiqueta\t2026-12-09T09:03:00Z etiqueta da publicação: 0.5.10-9270a1c")
    assert mundo.roda_o_programa() == publica.FALHOU
    assert "Não achei o plano do Terraform" in mundo.texto
    assert len(mundo.chamou("gh", "run", "view")) == publica.TENTATIVAS_DO_LOG


# O log da rodada que acabou de terminar pode não estar pronto no GitHub (publicação da PR 195, 19/12/2026).
LOG_CORTADO = "pacote\tmonta\t2026-12-09T09:03:00Z zip montado\npublica\tetiqueta\t2026-12-09T09:03:01Z etiqueta 0.5.10"
GH_SEM_LOG = Resposta("", 1, "failed to get run log: log not found")


class LeituraDoLog:
    """O gh run view --log de mentira: cada leitura devolve o próximo item da lista, e a última se repete."""

    def __init__(self, *respostas):
        self.respostas, self.leituras, self.esperas = list(respostas), 0, []

    def __call__(self, args):
        assert args[:3] == ["gh", "run", "view"] and "--log" in args
        self.leituras += 1
        item = self.respostas.pop(0) if len(self.respostas) > 1 else self.respostas[0]
        return item if isinstance(item, Resposta) else Resposta(item)


@pytest.mark.parametrize("primeira", ["", LOG_CORTADO, GH_SEM_LOG], ids=["vazio", "cortado", "gh com erro"])
def test_log_que_ainda_nao_esta_pronto_e_lido_de_novo(primeira):
    gh = LeituraDoLog(primeira, primeira, log(cria=6, muda=15, destroi=0))
    plano = publica.le_plano(1, "dono/nome", gh, gh.esperas.append)
    assert (plano["cria"], plano["muda"], plano["destroi"], plano["aplicou"]) == (6, 15, 0, True)
    assert gh.leituras == 3
    assert gh.esperas == [publica.ESPERA_DO_LOG_S] * 2


def test_log_completo_e_lido_uma_vez_so():
    gh = LeituraDoLog(log(cria=1, muda=2, destroi=0))
    publica.le_plano(1, "dono/nome", gh, gh.esperas.append)
    assert gh.leituras == 1 and gh.esperas == []


@pytest.mark.parametrize("resposta, motivo", [
    ("", "o log veio vazio"),
    ("   \n", "o log veio vazio"),
    (LOG_CORTADO, "o log veio com 2 linhas e sem a linha do plano"),
    (GH_SEM_LOG, "o gh saiu com 1: failed to get run log: log not found"),
    (Resposta(log(), 1, ""), "o gh saiu com 1: sem mensagem"),
], ids=["vazio", "só espaço", "cortado", "gh com erro", "gh com erro e log"])
def test_log_sem_plano_em_todas_as_leituras_falha_dizendo_como_veio(resposta, motivo):
    gh = LeituraDoLog(resposta)
    with pytest.raises(publica.Falha) as falha:
        publica.le_plano(1, "dono/nome", gh, gh.esperas.append)
    assert str(falha.value) == (f"Não achei o plano do Terraform no log da publicação em {publica.TENTATIVAS_DO_LOG} "
                                f"leituras, {publica.ESPERA_DO_LOG_S} s uma da outra ({motivo}), então não dá para "
                                "dizer o que mudou.")
    assert gh.leituras == publica.TENTATIVAS_DO_LOG
    assert len(gh.esperas) == publica.TENTATIVAS_DO_LOG - 1


def test_publicacao_com_log_atrasado_segue_ate_as_tabelas():
    mundo = Mundo(texto_do_log=[GH_SEM_LOG, "", log(cria=6, muda=15, destroi=0)])
    assert mundo.roda_o_programa() == publica.CERTO
    assert len(mundo.chamou("gh", "run", "view")) == 3
    assert "O Terraform criou 6 recursos, mudou 15 e destruiu 0." in mundo.texto
    assert "A tabela publicacao tinha 70230 linhas antes e tem 76081 depois." in mundo.texto


def test_log_atrasado_com_destruicao_continua_falhando():
    mundo = Mundo(texto_do_log=["", log(cria=1, muda=2, destroi=1)])
    assert mundo.roda_o_programa() == publica.FALHOU
    assert "destruiu 1 recursos, e o esperado era 0" in mundo.texto


def test_plano_sem_mudanca_e_lido():
    plano = publica.le_plano(1, "dono/nome", lambda args: Resposta("x\ty\tNo changes. Your infrastructure matches."))
    assert plano == {"cria": 0, "muda": 0, "destroi": 0, "aplicou": False, "sem_mudanca": True}


@pytest.mark.parametrize("escape", ["^[", "\x1b"])
def test_plano_com_cor_e_lido_nas_duas_formas_do_escape(escape):
    texto = (f"publica\tterraform plan\t2026-12-09T09:04:07Z {escape}[1mPlan:{escape}[0m {escape}[0m0 to add, "
             "3 to change, 0 to destroy.")
    plano = publica.le_plano(1, "dono/nome", lambda args: Resposta(texto))
    assert (plano["cria"], plano["muda"], plano["destroi"]) == (0, 3, 0)


def test_prazo_da_publicacao_estourado():
    mundo = Mundo(rodadas=[rodadas_gh("in_progress")])
    assert mundo.roda_o_programa("--teto-publicacao", "100") == publica.FALHOU
    assert "A publicação passou de 100 s sem terminar." in mundo.texto
    assert "nada foi cancelado nem solto" in mundo.texto
    assert LINK in mundo.texto


def test_o_teto_da_espera_cobre_o_limite_do_trabalho_da_publicacao_com_folga():
    """O workflow mata o trabalho no timeout-minutes, e o comando tem de esperar mais que isso. Lê os dois do disco."""
    yml = (publica.RAIZ / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    minutos = int(re.search(r"^  publica:\n(?:(?!^  \S).*\n)*?    timeout-minutes: (\d+)", yml, re.MULTILINE).group(1))
    assert publica.teto_da_publicacao() == minutos * 60 + publica.FOLGA_DA_PUBLICACAO_S
    assert publica.teto_da_publicacao() >= minutos * 60 + 300
    tf = (publica.RAIZ / "carga_mapa" / "terraform" / "migracao.tf").read_text(encoding="utf-8")
    limite_da_funcao = int(re.search(r"^  timeout = (\d+)", tf, re.MULTILINE).group(1))
    assert minutos * 60 >= limite_da_funcao + 600  # a migração mais o resto da publicação (10 a 15 min)


def test_sem_arquivo_ou_sem_o_numero_o_teto_e_o_de_45_minutos_mais_folga(tmp_path):
    assert publica.teto_da_publicacao(tmp_path / "nao_existe.yml") == 3000
    vazio = tmp_path / "x.yml"
    vazio.write_text("jobs:\n  outro:\n    timeout-minutes: 5\n", encoding="utf-8")
    assert publica.teto_da_publicacao(vazio) == 3000


def test_o_padrao_do_comando_usa_o_teto_do_workflow(monkeypatch):
    visto = {}

    def espera(commit, repo, teto, *args, **kwargs):
        visto["teto"] = teto
        raise publica.Falha("para aqui")

    monkeypatch.setattr(publica, "espera_publicacao", espera)
    Mundo(rodadas=[rodadas_gh("in_progress")]).roda_o_programa()
    assert visto["teto"] == publica.teto_da_publicacao() >= 3000


def test_nenhuma_rodada_de_publicacao_no_prazo():
    mundo = Mundo(rodadas=[[]])
    assert mundo.roda_o_programa("--teto-publicacao", "60") == publica.FALHOU
    assert "Nenhuma rodada de publicação apareceu para o commit 9270a1c" in mundo.texto


# ---------------------------------------------------------------- a rodada do leitor


@pytest.mark.parametrize("registro, trecho", [
    (eventos(falhas=2), "A rodada teve 2 falhas"),
    (eventos(erro="o Portal respondeu 502"), "A rodada trouxe erro no resumo: o Portal respondeu 502"),
    (eventos(duracao_ms=600000.0), "passou do limite de 600 s"),
    (eventos(estouro=True), "passou do limite de 600 s"),
    (eventos(marca=None), "não trouxe o campo marca"),
    (eventos(marca={**MARCA_BOA, "lotes_com_falha": 1, "publicacoes_sem_marca": 500, "erro": "tabela não existe"}),
     "A marca falhou em 1 lotes, com 500 publicações sem marca"),
])
def test_rodada_com_problema_sai_com_1(registro, trecho):
    mundo = Mundo(registro=[registro])
    assert mundo.roda_o_programa() == publica.FALHOU
    assert trecho in mundo.texto
    assert LINK in mundo.texto
    assert "carga_mapa/terraform/variables.tf" in mundo.texto


def test_prazo_da_rodada_estourado():
    mundo = Mundo(registro=[eventos(com_fim=False)])
    assert mundo.roda_o_programa("--teto-rodada", "100") == publica.FALHOU
    assert "não terminou em 100 s" in mundo.texto


def test_rodada_que_comecou_antes_da_publicacao_nao_conta():
    antiga = [[T0 - 1000, f"START RequestId: {PEDIDO} Version: $LATEST"],
              [T0 + 5000, f"REPORT RequestId: {PEDIDO}\tDuration: 436414.88 ms"]]
    assert publica.acha_rodada(antiga, T0) is None


def test_tabela_que_perde_linhas_falha():
    mundo = Mundo(estados=[ANTES, {**DEPOIS, "linhas": {**DEPOIS["linhas"], "publicacao": 100}}])
    assert mundo.roda_o_programa() == publica.FALHOU
    assert "A tabela publicacao perdeu linhas" in mundo.texto


# ---------------------------------------------------------------- a sessão e o segredo


def test_sessao_vencida_faz_o_github_e_sai_com_codigo_proprio():
    mundo = Mundo(sessao=False)
    assert mundo.roda_o_programa("--sem-porteiro") == publica.SEM_NUVEM
    assert publica.SEM_NUVEM not in (publica.CERTO, publica.FALHOU)
    assert len(mundo.chamou("gh", "pr", "merge")) == 1
    assert len(mundo.chamou("gh", "run", "view")) == 1
    assert mundo.chamou("aws", "lambda") == [] and mundo.chamou("aws", "logs") == []
    assert "A conferência na nuvem ficou sem fazer" in mundo.texto
    assert "python3 scripts/publica.py 60 --sem-merge" in mundo.texto
    assert LINK in mundo.texto


def perfis_usados(mundo):
    return {c[c.index("--profile") + 1] for c in mundo.chamou("aws")}


def test_o_padrao_e_o_perfil_dos_agentes_e_nenhum_comando_usa_o_do_administrador():
    mundo = Mundo()
    assert mundo.roda_o_programa() == publica.CERTO
    assert publica.PERFIL_PADRAO == "agentes"
    assert perfis_usados(mundo) == {"agentes"}
    assert len(mundo.chamou("aws", "lambda")) == 2 and "A tabela publicacao tinha" in mundo.texto


def test_perfil_pedido_com_sessao_vencida_segue_com_o_perfil_dos_agentes():
    mundo = Mundo(sessoes={"ramon-admin": False, "agentes": True})
    assert mundo.roda_o_programa("--perfil", "ramon-admin") == publica.CERTO
    assert {c[c.index("--profile") + 1] for c in mundo.chamou("aws", "lambda")} == {"agentes"}
    assert {c[c.index("--profile") + 1] for c in mundo.chamou("aws", "logs")} == {"agentes"}
    assert "a conferência segue com o perfil agentes" in mundo.texto
    assert "A tabela publicacao tinha" in mundo.texto


def test_perfil_pedido_que_responde_e_usado():
    mundo = Mundo(sessoes={"outro": True, "agentes": False})
    assert mundo.roda_o_programa("--perfil", "outro") == publica.CERTO
    assert perfis_usados(mundo) == {"outro"}


def test_sem_perfil_nenhum_a_saida_nao_manda_fazer_login():
    mundo = Mundo(sessao=False)
    assert mundo.roda_o_programa("--perfil", "ramon-admin", "--sem-porteiro") == publica.SEM_NUVEM
    assert "aws login" not in mundo.texto
    assert "aws sts get-caller-identity --profile agentes" in mundo.texto


def test_sessao_vencida_com_recurso_destruido_continua_falhando():
    mundo = Mundo(sessao=False, texto_do_log=log(destroi=2))
    assert mundo.roda_o_programa("--sem-porteiro") == publica.FALHOU
    assert len(mundo.chamou("gh", "pr", "merge")) == 1


def test_erro_da_marca_nunca_mostra_endereco_de_banco():
    endereco = "postgresql" + "://" + "banco.interno:5432/contato"
    marca = {**MARCA_BOA, "lotes_com_falha": 1, "erro": f"falha ao abrir {endereco} na gravação"}
    mundo = Mundo(registro=[eventos(marca=marca)])
    assert mundo.roda_o_programa() == publica.FALHOU
    assert "banco.interno" not in mundo.texto
    assert "<endereço oculto>" in mundo.texto


def test_a_resposta_da_funcao_vem_antes_do_resumo_da_chamada():
    texto = json.dumps({"ok": True, "resultado": {"versao": 8}}) + "\n" + json.dumps({"StatusCode": 200})
    assert publica.documentos_json(texto) == [{"ok": True, "resultado": {"versao": 8}}, {"StatusCode": 200}]


def test_o_estado_so_guarda_contagem_e_versao():
    mundo = Mundo()
    estado = publica.le_estado("perfil", "us-east-1", mundo)
    assert estado == {"versao": 7, "linhas": {"publicacao": 70230, "contrato_potencial": None,
                                              "progresso_da_leitura_por_data_e_fonte": 32}}


def test_a_revisao_nova_da_definicao_de_tarefa_das_fontes_nao_conta_como_destruicao():
    troca_da_tarefa = (f"publica\tterraform plan\t2026-12-10T16:40:00Z {ESC}[1m  # aws_ecs_task_definition.fontes[0]{ESC}[0m "
                       "must be replaced")
    mundo = Mundo(texto_do_log=troca_da_tarefa + "\n" + log(cria=1, muda=2, destroi=1))
    assert mundo.roda_o_programa() == publica.CERTO
    assert "destruiu 0" in mundo.texto
    outro_recurso = Mundo(texto_do_log=troca_da_tarefa + "\n" + log(cria=1, muda=2, destroi=2))
    assert outro_recurso.roda_o_programa() == publica.FALHOU  # a revisão sai da conta, e a outra destruição continua barrando
    assert "destruiu 1 recursos, e o esperado era 0" in outro_recurso.texto


def test_o_apagamento_declarado_nao_conta_como_destruicao_e_o_nao_declarado_conta():
    """Os dois relógios do leitor próprio das compras (PR 229) estão em carga_mapa/terraform/apagamentos_declarados.toml.
    A trava deixou passar, e a conferência depois da publicação não os conta como destruição acima do esperado."""
    linhas = [f"publica\tterraform plan\t2026-12-21T10:00:00Z {ESC}[1m  # aws_scheduler_schedule.{nome}{ESC}[0m "
              "will be destroyed" for nome in ("compras_leitor_compras", "compras_leitor_compras_continuacao")]
    mundo = Mundo(texto_do_log="\n".join(linhas) + "\n" + log(cria=0, muda=2, destroi=2))
    assert mundo.roda_o_programa() == publica.CERTO
    assert "destruiu 0" in mundo.texto
    nao_declarado = (f"publica\tterraform plan\t2026-12-21T10:00:00Z {ESC}[1m  # aws_lambda_function.outra{ESC}[0m "
                     "will be destroyed")
    mundo = Mundo(texto_do_log="\n".join(linhas + [nao_declarado]) + "\n" + log(cria=0, muda=2, destroi=3))
    assert mundo.roda_o_programa() == publica.FALHOU
    assert "destruiu 1 recursos, e o esperado era 0" in mundo.texto


# ---------------------------------------------------------------- o porteiro antes do merge (13/12/2026)
# Desde 14/12/2026 o porteiro só espera na PR que muda o formato do banco, então os testes da espera levam a MIGRACAO.


def relogios_lidos_pelo_porteiro(mundo):
    """As leituras de relógio do porteiro. A leitura do estado do laço (--query State), da conferência da rodada, não
    conta: ela só acontece depois do merge, e o porteiro não participa dela."""
    return [c for c in mundo.chamou("aws", "scheduler") if c[c.index("--query") + 1] != "State"]


def ordem(mundo, *comeco):
    return next(i for i, c in enumerate(mundo.chamadas) if c[:len(comeco)] == list(comeco))


def test_o_porteiro_passa_depois_da_ci_e_antes_do_merge_e_o_caminho_livre_nao_espera():
    mundo = Mundo(arquivos=[MIGRACAO])
    assert mundo.roda_o_programa() == publica.CERTO
    ci = next(i for i, c in enumerate(mundo.chamadas) if "espera_ci.py" in c[1])
    assert ci < ordem(mundo, "aws", "scheduler", "list-schedules") < ordem(mundo, "gh", "pr", "merge")
    assert "O porteiro liberou a publicação depois de 0 s" in mundo.texto
    assert "O código novo está no ar: do comando ao fim da publicação foram 5 s" in mundo.texto
    assert "0 s de espera do porteiro" in mundo.texto


def test_rodada_do_leitor_em_andamento_segura_o_merge_ate_ela_terminar():
    andando = rodada_do_leitor(3, duracao_s=None, pedido="agora")
    terminou = rodada_do_leitor(3, duracao_s=10.0, pedido="agora")
    mundo = Mundo(leitores=[andando, andando, terminou], arquivos=[MIGRACAO])
    assert mundo.roda_o_programa() == publica.CERTO
    assert "O relógio carga-mapa-laco-pncp tem uma rodada em andamento" in mundo.texto
    assert "O porteiro liberou a publicação depois de 10 s" in mundo.texto
    assert "10 s de espera do porteiro" in mundo.texto


def test_rodada_prevista_para_o_trecho_da_troca_segura_o_merge():
    # A última rodada começou há 780 s, então a próxima começa em 120 s, dentro do trecho da troca.
    mundo = Mundo(leitores=[rodada_do_leitor(780)], arquivos=[MIGRACAO])
    assert mundo.roda_o_programa() == publica.CERTO
    assert "A próxima rodada do relógio carga-mapa-laco-pncp começa em 120 s" in mundo.texto
    # A rodada prevista dura 30 s (o piso), e o porteiro espera até ela caber antes dos 60 s: 120 + 30 - 60 + 1.
    assert "O porteiro liberou a publicação depois de 91 s" in mundo.texto


def test_pr_que_mexe_na_imagem_das_fontes_conta_o_trecho_mais_longo():
    # A próxima rodada começa em 300 s: fora do trecho de 200 s, dentro do trecho de 350 s da imagem das fontes. A
    # migração fica em contato/, que entra na imagem das fontes, então o trecho de 200 s só aparece na dúvida.
    livre = Mundo(leitores=[rodada_do_leitor(600)], arquivos=[])
    assert livre.roda_o_programa() == publica.CERTO
    assert "O porteiro liberou a publicação depois de 0 s" in livre.texto
    preso = Mundo(leitores=[rodada_do_leitor(600)], arquivos=[MIGRACAO])
    assert preso.roda_o_programa() == publica.CERTO
    assert "A PR mexe em arquivo que entra na imagem das fontes" in preso.texto
    assert "A próxima rodada do relógio carga-mapa-laco-pncp começa em 300 s" in preso.texto


def test_outra_publicacao_rodando_segura_o_merge():
    outra = [{"databaseId": 1, "status": "in_progress", "url": "https://github.com/ramonfilho/contato/actions/runs/1"}]
    mundo = Mundo(publicando=[outra, outra, []], arquivos=[MIGRACAO])
    assert mundo.roda_o_programa() == publica.CERTO
    assert "Outra publicação está em andamento (https://github.com/ramonfilho/contato/actions/runs/1)" in mundo.texto
    assert "O porteiro liberou a publicação depois de 10 s" in mundo.texto


def test_porteiro_que_nao_libera_no_teto_nao_faz_o_merge():
    mundo = Mundo(leitores=[rodada_do_leitor(3, duracao_s=None)], arquivos=[MIGRACAO])
    assert mundo.roda_o_programa("--teto-porteiro", "20") == publica.FALHOU
    assert mundo.chamou("gh", "pr", "merge") == []
    assert "o caminho não ficou livre no teto de 20 s" in mundo.texto


def test_sem_perfil_da_aws_o_porteiro_nao_le_e_o_merge_nao_sai():
    mundo = Mundo(sessao=False, arquivos=[MIGRACAO])
    assert mundo.roda_o_programa() == publica.FALHOU
    assert mundo.chamou("gh", "pr", "merge") == []
    assert "O porteiro precisa ler os relógios e o registro dos leitores do Portal" in mundo.texto


def test_sem_porteiro_faz_o_merge_sem_ler_os_relogios():
    mundo = Mundo(leitores=[rodada_do_leitor(3, duracao_s=None)], arquivos=[MIGRACAO])
    assert mundo.roda_o_programa("--sem-porteiro") == publica.CERTO
    assert relogios_lidos_pelo_porteiro(mundo) == []
    assert "O porteiro foi dispensado pelo --sem-porteiro" in mundo.texto


def test_pr_que_ja_entrou_nao_passa_pelo_porteiro():
    mundo = Mundo(pr_estado="MERGED", arquivos=[MIGRACAO])
    assert mundo.roda_o_programa() == publica.CERTO
    assert relogios_lidos_pelo_porteiro(mundo) == []
    assert "O código novo está no ar" not in mundo.texto


def test_o_porteiro_nunca_escreve_o_endereco_da_funcao_na_aws():
    mundo = Mundo(leitores=[rodada_do_leitor(780)], arquivos=[MIGRACAO])
    assert mundo.roda_o_programa() == publica.CERTO
    assert "arn:aws" not in mundo.texto and "123456789012" not in mundo.texto


# ---------------------------------------------------------------- só a PR que muda o banco espera (14/12/2026)

OUTRA_PUBLICACAO = [{"databaseId": 1, "status": "in_progress",
                     "url": "https://github.com/ramonfilho/contato/actions/runs/1"}]
SEM_LISTA = object()


def linhas_do_porteiro(mundo):
    return [linha for linha in mundo.saida if linha.startswith("O porteiro")]


def test_pr_que_nao_muda_o_formato_do_banco_segue_direto_para_o_merge():
    # Uma rodada em andamento e outra publicação rodando seguravam esse merge até 13/12/2026.
    mundo = Mundo(leitores=[rodada_do_leitor(3, duracao_s=None)], publicando=[OUTRA_PUBLICACAO],
                  arquivos=["carga_mapa/leitura_do_modelo.py", "contato/lambdas/banco.py", "tests/test_banco.py"])
    assert mundo.roda_o_programa() == publica.CERTO
    assert relogios_lidos_pelo_porteiro(mundo) == []
    assert [c for c in mundo.chamou("aws", "logs") if publica.porteiro.FILTRO in c] == []
    assert [c for c in mundo.chamou("gh", "run", "list") if "--commit" not in c] == []
    assert len(mundo.chamou("gh", "pr", "merge")) == 1
    assert linhas_do_porteiro(mundo) == [
        ("O porteiro não esperou e o merge segue direto: a PR não muda o formato do banco (nenhum dos 3 arquivos dela "
         "fica em contato/migrations/).")]
    assert "0 s de espera do porteiro" in mundo.texto


@pytest.mark.parametrize("migracao", [MIGRACAO, "contato/migrations/volta/0023_exemplo.sql"])
def test_pr_com_migracao_espera_a_janela_dos_leitores_como_antes(migracao):
    andando = rodada_do_leitor(3, duracao_s=None, pedido="agora")
    terminou = rodada_do_leitor(3, duracao_s=10.0, pedido="agora")
    mundo = Mundo(leitores=[andando, andando, terminou], arquivos=["contato/db.py", migracao, "tests/test_db.py"])
    assert mundo.roda_o_programa() == publica.CERTO
    assert linhas_do_porteiro(mundo)[0] == ("O porteiro espera a janela dos leitores, como antes: a PR muda o formato "
                                            f"do banco ({migracao}).")
    assert ordem(mundo, "aws", "scheduler", "list-schedules") < ordem(mundo, "gh", "pr", "merge")
    assert "O porteiro liberou a publicação depois de 10 s" in mundo.texto


@pytest.mark.parametrize("arquivos, motivo", [
    (SEM_LISTA, "o gh não devolveu a lista dos arquivos que a PR muda"),
    (None, "o gh não devolveu a lista dos arquivos que a PR muda"),
    ([], "a lista dos arquivos que a PR muda veio vazia"),
    ([{"additions": 1, "deletions": 0}], "um arquivo da lista da PR veio sem caminho"),
    ([{"path": f"docs/{n}.md"} for n in range(100)],
     "a PR muda 100 arquivos ou mais, e a lista do gh pode ter vindo cortada"),
])
def test_na_duvida_sobre_os_arquivos_da_pr_o_porteiro_espera_como_antes(arquivos, motivo):
    andando = rodada_do_leitor(3, duracao_s=None, pedido="agora")
    terminou = rodada_do_leitor(3, duracao_s=10.0, pedido="agora")
    mundo = Mundo(leitores=[andando, andando, terminou])
    if arquivos is SEM_LISTA:
        del mundo.pr["files"]
    else:
        mundo.pr["files"] = arquivos
    assert mundo.roda_o_programa() == publica.CERTO
    assert linhas_do_porteiro(mundo)[0] == f"O porteiro espera como antes, na dúvida: {motivo}."
    assert ordem(mundo, "aws", "scheduler", "list-schedules") < ordem(mundo, "gh", "pr", "merge")
    assert "O porteiro liberou a publicação depois de 10 s" in mundo.texto


def test_sem_perfil_da_aws_a_pr_que_nao_muda_o_formato_do_banco_faz_o_merge():
    # O porteiro não lê nada nesse caminho, então a falta do perfil só deixa a conferência na nuvem sem fazer.
    mundo = Mundo(sessao=False)
    assert mundo.roda_o_programa() == publica.SEM_NUVEM
    assert len(mundo.chamou("gh", "pr", "merge")) == 1
    assert "a PR não muda o formato do banco" in mundo.texto


# ---------------------------------------------------------------- a espera do leitor só no caminho dele (19/12/2026)


def leu_o_registro_do_leitor(mundo):
    return [c for c in mundo.chamou("aws", "logs") if publica.FILTRO in c]


def test_pr_fora_do_caminho_do_leitor_nao_espera_a_rodada_e_confere_as_tabelas():
    # O registro traz uma rodada ruim: a PR que não mexe no leitor não é reprovada por ela.
    mundo = Mundo(arquivos=["docs/x.md", "tests/test_x.py", "scripts/outro.py"], registro=[eventos(falhas=2)])
    assert mundo.roda_o_programa() == publica.CERTO
    assert leu_o_registro_do_leitor(mundo) == []
    assert mundo.chamou("git") == []
    assert len(mundo.chamou("aws", "lambda")) == 2  # o estado antes e depois continua sendo lido
    assert ("A conferência não espera a rodada do leitor carga-mapa-laco-pncp: nenhum dos 3 arquivos da PR entra no "
            "caminho dele.") in mundo.texto
    assert "A tabela publicacao tinha 70230 linhas antes e tem 76081 depois." in mundo.texto
    assert "A publicação do commit 9270a1c foi conferida" in mundo.texto
    assert "A primeira rodada do leitor" not in mundo.texto
    assert mundo.relogio == 5  # só a espera da publicação, sem os 20 s de cada consulta ao registro do leitor


def test_pr_com_modulo_que_a_funcao_do_banco_nao_carrega_nao_espera():
    mundo = Mundo(arquivos=["contato/compras_banco.py", "contato/migracoes_compras/0001_x.sql"], arvore=ARVORE,
                  registro=[eventos(falhas=2)])
    assert mundo.roda_o_programa() == publica.CERTO
    assert leu_o_registro_do_leitor(mundo) == []
    assert ordem(mundo, "gh", "run", "view") < ordem(mundo, "git")
    assert "nenhum dos 5 módulos de contato/ que a função do banco e a da migração carregam" in mundo.texto


def test_pr_com_modulo_que_a_funcao_do_banco_carrega_espera_a_rodada():
    mundo = Mundo(arquivos=["contato/db.py", "tests/test_db.py"], arvore=ARVORE)
    assert mundo.roda_o_programa() == publica.CERTO
    assert leu_o_registro_do_leitor(mundo) != []
    assert ("A conferência espera a rodada do leitor carga-mapa-laco-pncp, como antes: a PR muda contato/db.py, que a "
            "função do banco ou a da migração carrega ou pode ler.") in mundo.texto
    assert "terminou em 436 s" in mundo.texto


def test_pr_no_caminho_do_leitor_com_rodada_ruim_continua_falhando():
    mundo = Mundo(arquivos=["contato/db.py"], arvore=ARVORE, registro=[eventos(falhas=2)])
    assert mundo.roda_o_programa() == publica.FALHOU
    assert "A rodada teve 2 falhas" in mundo.texto


def test_git_que_nao_acha_o_commit_espera_a_rodada_na_duvida():
    mundo = Mundo(arquivos=["contato/compras_banco.py"], arvore="sem commit")
    assert mundo.roda_o_programa() == publica.CERTO
    assert leu_o_registro_do_leitor(mundo) != []
    assert [c[3] for c in mundo.chamou("git")] == ["cat-file", "fetch", "cat-file"]
    assert "como antes, na dúvida: o git não achou o commit 9270a1c" in mundo.texto


def test_espera_o_leitor_obriga_a_esperar_a_rodada():
    mundo = Mundo(arquivos=["docs/x.md"], registro=[eventos(falhas=2)])
    assert mundo.roda_o_programa("--espera-o-leitor") == publica.FALHOU
    assert leu_o_registro_do_leitor(mundo) != []
    assert "porque o --espera-o-leitor pediu" in mundo.texto
    assert "A rodada teve 2 falhas" in mundo.texto


def test_pr_fora_do_caminho_que_perde_linhas_continua_falhando():
    mundo = Mundo(arquivos=["docs/x.md"], estados=[ANTES, {**DEPOIS, "linhas": {**DEPOIS["linhas"], "publicacao": 100}}])
    assert mundo.roda_o_programa() == publica.FALHOU
    assert "A tabela publicacao perdeu linhas" in mundo.texto


def test_pr_fora_do_caminho_com_recurso_destruido_continua_falhando():
    mundo = Mundo(arquivos=["docs/x.md"], texto_do_log=log(cria=1, muda=2, destroi=1))
    assert mundo.roda_o_programa() == publica.FALHOU
    assert "destruiu 1 recursos, e o esperado era 0" in mundo.texto


def test_pr_ja_fundida_decide_pela_lista_de_arquivos_dela():
    mundo = Mundo(pr_estado="MERGED", arquivos=["docs/x.md"])
    assert mundo.roda_o_programa("--sem-merge") == publica.CERTO
    assert leu_o_registro_do_leitor(mundo) == []
    assert "A conferência não espera a rodada do leitor" in mundo.texto


# ---------------------------------------------------------------- o laço pausado de propósito (21/12/2026)


def test_laco_ligado_espera_a_rodada_como_antes():
    mundo = Mundo(laco="ENABLED")
    assert mundo.roda_o_programa() == publica.CERTO
    assert leu_o_registro_do_leitor(mundo) != []
    assert "terminou em 436 s" in mundo.texto
    assert "pausado de propósito" not in mundo.texto


def test_laco_pausado_pula_a_espera_da_rodada_e_diz_por_que():
    # O registro traz uma rodada ruim e nenhuma boa: com a espera, a publicação falharia ou ficaria 1.800 s parada.
    mundo = Mundo(laco="DISABLED", registro=[eventos(falhas=2)])
    assert mundo.roda_o_programa() == publica.CERTO
    assert leu_o_registro_do_leitor(mundo) == []
    assert ("A conferência não espera a rodada do leitor carga-mapa-laco-pncp: o relógio dele está DISABLED, pausado de "
            "propósito. A conferência da primeira rodada fica para a publicação que religa.") in mundo.texto
    assert "A tabela publicacao tinha 70230 linhas antes e tem 76081 depois." in mundo.texto
    assert "A publicação do commit 9270a1c foi conferida" in mundo.texto
    assert mundo.relogio == 5  # só a espera da publicação


def test_erro_ao_ler_o_estado_do_relogio_espera_a_rodada_como_antes():
    mundo = Mundo(laco="erro")
    assert mundo.roda_o_programa() == publica.CERTO
    assert leu_o_registro_do_leitor(mundo) != []
    assert "pausado de propósito" not in mundo.texto


def test_laco_pausado_nao_muda_o_porteiro_nem_as_outras_conferencias():
    mundo = Mundo(laco="DISABLED", arquivos=[MIGRACAO], estados=[ANTES, {**DEPOIS, "linhas": {**DEPOIS["linhas"], "publicacao": 1}}])
    assert mundo.roda_o_programa() == publica.FALHOU  # a tabela que encolheu continua reprovando
    assert "O porteiro" in mundo.texto
    assert "perdeu linhas" in mundo.texto


def test_espera_o_leitor_obriga_a_esperar_mesmo_com_o_laco_pausado():
    mundo = Mundo(laco="DISABLED", registro=[eventos(falhas=2)])
    assert mundo.roda_o_programa("--espera-o-leitor") == publica.FALHOU
    assert leu_o_registro_do_leitor(mundo) != []


# ---------------------------------------------------------------- o item do checklist no quadro (22/12/2026)

CARTAO_PRECOS = "https://trello.com/c/uaGkuEaF"
COM_ITEM = f"Muda a busca.\n\n- **Item do checklist:** {CARTAO_PRECOS} | Busca no Catálogo Federal\n"


def chamadas_ao_quadro(mundo, comando="checklist-item"):
    return [c for c in mundo.chamadas
            if len(c) > 2 and c[1] == publica.SCRIPT_DO_QUADRO and comando in (None, c[2])]


@pytest.mark.parametrize("corpo, trecho", [
    ("Muda a busca, sem a linha.", "não tem a linha 'Item do checklist:'"),
    (None, "não tem a linha 'Item do checklist:'"),
    (f"Item do checklist: {CARTAO_PRECOS}", "não traz o nome do item depois da barra"),
    ("Item do checklist: https://trello.com/c/AbCd1234 | Outro cartão", "não é um dos cartões do sistema de compras"),
    ("Item do checklist: Cartão que não existe | Item", "não é um dos cartões do sistema de compras"),
    (f"Item do checklist: nenhum\nItem do checklist: {CARTAO_PRECOS} | X", "Deixe só um dos dois"),
])
def test_sem_a_linha_do_item_o_programa_nao_comeca_e_diz_o_que_falta(corpo, trecho):
    mundo = Mundo(corpo=corpo)
    assert mundo.roda_o_programa() == publica.FALHOU
    assert mundo.chamadas == [["gh", "pr", "view", "60", "--repo", publica.REPO, "--json", "body"]]
    assert mundo.texto.startswith("A publicação não começou.")
    assert trecho in mundo.texto
    assert chamadas_ao_quadro(mundo) == []


def test_prova_que_passa_fecha_o_item_no_quadro_e_escreve_o_nome():
    mundo = Mundo(corpo=COM_ITEM)
    assert mundo.roda_o_programa() == publica.CERTO
    assert chamadas_ao_quadro(mundo) == [["/usr/bin/python3", publica.SCRIPT_DO_QUADRO, "checklist-item", "--cartao",
                                          CARTAO_PRECOS, "--item", "Busca no Catálogo Federal", "--marca"]]
    # O quadro só muda depois da última conferência, a das tabelas.
    assert mundo.chamadas[-1][1] == publica.SCRIPT_DO_QUADRO
    assert mundo.saida[-1] == ("O item do checklist 'Busca no Catálogo Federal' do cartão 2 - Pesquisa de preços foi "
                               "fechado no quadro.")


def test_varios_itens_pelo_nome_do_cartao_fecham_um_a_um():
    corpo = ("Item do checklist: 1 - Redação e tramitação | Minuta do edital\n"
             "* Item do checklist: 3 - pos-compra | `Aviso de entrega`\n"
             "Item do checklist: 1 - Redação e tramitação | Minuta do edital\n")
    mundo = Mundo(corpo=corpo, quadro=[Resposta("ITEM x | complete\n"), Resposta("JA ESTA x | complete\n")])
    assert mundo.roda_o_programa() == publica.CERTO
    assert len(chamadas_ao_quadro(mundo, "checklist-ler")) == 2  # um cartão é lido uma vez só
    assert "'Aviso de entrega' do cartão 3 - Pós-compra já está fechado no quadro. A publicação segue." in mundo.texto
    assert [(c[4], c[6]) for c in chamadas_ao_quadro(mundo)] == [
        ("https://trello.com/c/1POaKXvR", "Minuta do edital"), ("https://trello.com/c/H1bzPJMN", "Aviso de entrega")]
    assert "'Minuta do edital' do cartão 1 - Redação e tramitação foi fechado no quadro." in mundo.texto
    assert "'Aviso de entrega' do cartão 3 - Pós-compra já estava fechado no quadro." in mundo.texto


def test_pr_que_nao_fecha_item_nao_chama_o_quadro():
    mundo = Mundo()
    assert mundo.roda_o_programa() == publica.CERTO
    assert chamadas_ao_quadro(mundo, None) == []
    assert mundo.saida[-1] == "A PR não fecha item de checklist, e o quadro não foi mexido."


@pytest.mark.parametrize("opcoes", [
    {"rodadas": [rodadas_gh(conclusao="failure")]},
    {"ci": 1},
    {"texto_do_log": log(destroi=2)},
    {"estados": [ANTES, {**DEPOIS, "linhas": {**DEPOIS["linhas"], "publicacao": 1}}]},
    {"registro": [[], eventos(falhas=3)]},
])
def test_prova_que_falha_ou_publicacao_que_para_nao_fecha_nada(opcoes):
    mundo = Mundo(corpo=COM_ITEM, **opcoes)
    assert mundo.roda_o_programa() == publica.FALHOU
    assert chamadas_ao_quadro(mundo) == []
    assert "Nenhum item do checklist foi fechado no quadro" in mundo.texto


def test_conferencia_na_nuvem_sem_fazer_deixa_o_item_aberto():
    mundo = Mundo(corpo=COM_ITEM, sessao=False)
    assert mundo.roda_o_programa() == publica.SEM_NUVEM
    assert chamadas_ao_quadro(mundo) == []
    assert "O item do checklist fica aberto no quadro" in mundo.texto


@pytest.mark.parametrize("falha", [
    Resposta("", 3, "FALHA: https://api.trello.com/1/cards/x?key=abc123&token=" + "f" * 64 + " respondeu 500"),
    Resposta("", 3, "FALHA: o Trello respondeu 401 com token=ATTA" + "9" * 64),
    Resposta("", 2, "RECUSADO: o item 'Busca no Catálogo Federal' não está em nenhuma checklist do cartão"),
    FileNotFoundError("/usr/bin/python3"),
])
def test_trello_que_falha_nao_desfaz_a_publicacao_e_mostra_o_comando(falha):
    mundo = Mundo(corpo=COM_ITEM, quadro=[falha])
    assert mundo.roda_o_programa() == publica.CERTO
    assert len(mundo.chamou("gh", "pr", "merge")) == 1
    assert mundo.chamadas[-1][1] == publica.SCRIPT_DO_QUADRO  # nada roda depois: nada é desfeito
    assert "ficou aberto no quadro" in mundo.texto
    assert ("Para tentar de novo: /usr/bin/python3 " + publica.SCRIPT_DO_QUADRO + " checklist-item --cartao "
            f"{CARTAO_PRECOS} --item 'Busca no Catálogo Federal' --marca") in mundo.texto
    for segredo in ("abc123", "f" * 64, "9" * 64, "api.trello.com"):
        assert segredo not in mundo.texto


# A conferência do item no cartão, antes da AWS e do merge (22/12/2026).


def indice_da_primeira(mundo, comeco):
    return next(n for n, c in enumerate(mundo.chamadas) if c[:len(comeco)] == comeco)


def test_a_conferencia_le_o_cartao_antes_da_aws_e_do_merge():
    mundo = Mundo(corpo=COM_ITEM)
    assert mundo.roda_o_programa() == publica.CERTO
    leitura = chamadas_ao_quadro(mundo, "checklist-ler")
    assert len(leitura) == 1 and leitura[0][4] == CARTAO_PRECOS
    posicao = mundo.chamadas.index(leitura[0])
    assert posicao < indice_da_primeira(mundo, ["aws"]) and posicao < indice_da_primeira(mundo, ["gh", "pr", "merge"])
    assert "'Busca no Catálogo Federal' existe no cartão 2 - Pesquisa de preços e está aberto" in mundo.texto


@pytest.mark.parametrize("item, trecho", [
    ("Busca no Catálogo Estadual", "Nomes parecidos no cartão: 'Busca no Catálogo Federal'."),
    ("Algo sem relação nenhuma", "Nomes parecidos no cartão: nenhum, entre os 2 itens do cartão."),
])
def test_item_que_nao_existe_no_cartao_para_e_mostra_os_nomes_parecidos(item, trecho):
    mundo = Mundo(corpo=f"Item do checklist: {CARTAO_PRECOS} | {item}")
    assert mundo.roda_o_programa() == publica.FALHOU
    assert [c[:3] for c in mundo.chamadas] == [["gh", "pr", "view"],
                                               ["/usr/bin/python3", publica.SCRIPT_DO_QUADRO, "checklist-ler"]]
    assert mundo.texto.startswith(f"A publicação não começou. O item '{item}' não existe no cartão 2 - Pesquisa de "
                                  "preços.")
    assert trecho in mundo.texto


def test_item_repetido_no_cartao_para():
    repetido = {"uaGkuEaF": [{"nome": "Busca no Catálogo Federal", "estado": "incomplete"},
                             {"nome": "busca no catalogo federal", "estado": "incomplete"}]}
    mundo = Mundo(corpo=COM_ITEM, checklists=repetido)
    assert mundo.roda_o_programa() == publica.FALHOU
    assert "aparece 2 vezes nas checklists do cartão 2 - Pesquisa de preços" in mundo.texto
    assert mundo.chamou("gh", "pr", "merge") == [] and chamadas_ao_quadro(mundo) == []


def test_item_ja_fechado_segue_e_avisa():
    fechado = {"uaGkuEaF": [{"nome": "Busca no Catálogo Federal", "estado": "complete"}]}
    mundo = Mundo(corpo=COM_ITEM, checklists=fechado, quadro=[Resposta("JA ESTA x | complete\n")])
    assert mundo.roda_o_programa() == publica.CERTO
    assert ("O item do checklist 'Busca no Catálogo Federal' do cartão 2 - Pesquisa de preços já está fechado no "
            "quadro. A publicação segue.") in mundo.texto
    assert len(mundo.chamou("gh", "pr", "merge")) == 1


@pytest.mark.parametrize("leitura, trecho", [
    (Resposta("", 3, "FALHA: https://api.trello.com/1/cards/x?key=abc123&token=" + "f" * 64 + " respondeu 500"),
     "o script do quadro saiu com 3"),
    (Resposta("", 3, "FALHA: o Trello respondeu 401 com key=abc123 token=ATTA" + "9" * 64), "[oculto]"),
    (Resposta("", 2, "RECUSADO: o cartão https://trello.com/c/uaGkuEaF está arquivado"), "está arquivado"),
    (Resposta("Entrega\n", 0), "não deixou as checklists em JSON"),
    (FileNotFoundError("/usr/bin/python3"), "/usr/bin/python3"),
])
def test_leitura_do_trello_que_falha_para_e_diz_o_motivo_sem_credencial(leitura, trecho):
    mundo = Mundo(corpo=COM_ITEM, checklists={"uaGkuEaF": leitura})
    assert mundo.roda_o_programa() == publica.FALHOU
    assert mundo.texto.startswith("A publicação não começou. A leitura do cartão 2 - Pesquisa de preços no quadro "
                                  "falhou (")
    assert trecho in mundo.texto
    assert [c[0] for c in mundo.chamadas] == ["gh", "/usr/bin/python3"]  # nada da AWS e nada de merge
    for segredo in ("abc123", "f" * 64, "9" * 64, "api.trello.com"):
        assert segredo not in mundo.texto


def test_linha_nenhum_nao_chama_o_trello_nem_para_conferir():
    mundo = Mundo()
    assert mundo.roda_o_programa() == publica.CERTO
    assert chamadas_ao_quadro(mundo, None) == []
