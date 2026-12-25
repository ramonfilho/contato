#!/usr/bin/env python3
"""Publica uma PR e confere a publicação na nuvem, num comando só e sem modelo.

Por que existe (09/12/2026): a publicação da PR 60 foi conferida à mão, passo a passo, por um agente. Os passos são
sempre os mesmos, então viraram este programa.

Quem pode chamar (24/12/2026): só o roteiro da fila (roda_lote_fila.sh), que confere antes a conferência e a medida de cada pacote do lote. Chamado
direto, o programa não publica e diz isso (recusa_fora_da_fila). O --sem-merge continua direto, porque ele só confere a PR que já entrou.
Na emergência, a volta atrás não depende do roteiro: o merge pelo GitHub publica sozinho (docs/runbook.md, "Publicar e conferir a publicação").

Entrada: o número da PR.

O que acontece, nesta ordem:
  0. Lê na descrição da PR a linha "Item do checklist:", desde 22/12/2026. Ela diz qual item de checklist do sistema
     de compras a PR fecha no quadro Gestão Empresarial, no formato "Item do checklist: <link do cartão> | <nome exato
     do item>" (uma linha por item, e o cartão também pode vir pelo nome), ou "Item do checklist: nenhum". Sem a linha,
     com o cartão fora dos quatro do sistema de compras ou sem o nome do item, o programa não começa e diz o que falta.
     Em seguida ele lê o cartão pelo script do quadro (checklist-ler, só leitura) e confere que o item existe com esse
     nome, uma vez só. Item que não existe para e mostra os nomes parecidos do cartão, item já fechado segue com aviso,
     e a leitura do Trello que falha para com o motivo, sem endereço, key nem token. A linha "nenhum" não chama o Trello.
  1. Confere se o perfil da AWS responde e, respondendo, lê quantas linhas cada tabela tem antes (operação estado da
     função da migração, que só lê). Desde 23/12/2026 há uma contagem por vez: antes de chamar, o programa espera a
     que já está rodando na função (START sem REPORT no registro dela) e a de outro publica.py deste Mac, chama uma
     vez só e espera a resposta até o limite da função (900 s). Contagem que não termina para a publicação, sem
     repetir. Antes o comando aws desistia em 60 s e chamava de novo, e as contagens se somaram no banco. O perfil padrão é o agentes, o usuário agentes-captacao, que tem chave própria
     no Keychain do Mac e não vence. Quando o perfil pedido em --perfil está com a sessão vencida, a conferência
     segue sozinha com o perfil agentes.
  2. Confere a CI da PR com o scripts/espera_ci.py e faz o squash merge, como o scripts/feature-finish.sh. A PR que já
     entrou na linha principal pula este passo sozinha, e o --sem-merge recusa fazer o merge. Entre a CI verde e o
     merge passa o porteiro (scripts/porteiro_leitores.py), desde 13/12/2026: ele espera quando outra publicação está
     rodando, quando um leitor do Portal está no meio de uma rodada ou quando a próxima rodada cairia no trecho em que
     a publicação troca o código. Antes disso quem publicava esperava, com o relógio, o minuto seguinte a uma rodada
     (08, 23, 38 ou 53), até 15 minutos. Sem perfil da AWS o porteiro não lê nada e o merge não sai. O --sem-porteiro
     volta ao que era: o merge sai na hora, e a janela fica por conta de quem rodou o comando. Desde 14/12/2026 o
     porteiro só espera na PR que muda o formato do banco, a que toca um arquivo de contato/migrations. A PR que não
     toca essa pasta segue direto para o merge, sem ler nada na AWS, e na dúvida sobre a lista de arquivos da PR o
     porteiro espera como antes. A saída diz em uma linha qual dos caminhos a PR tomou e por quê.
  3. Espera a rodada do workflow Publicação do commit que entrou, consultando o gh a cada 5 s, e imprime o link.
     Quando ela termina verde, o programa escreve quantos segundos se passaram do comando até o código novo no ar.
  4. Lê no log da publicação quantos recursos o Terraform criou, mudou e destruiu. Destruição acima do esperado falha.
  5. Espera a primeira rodada do leitor carga-mapa-laco-pncp que começou depois da publicação e confere o resumo dela:
     0 falhas, nenhum erro, tempo abaixo de 600 s e o campo marca sem erro. Desde 19/12/2026 essa espera só acontece
     na PR que entra no caminho do leitor (scripts/caminho_do_leitor.py): a que muda a pasta carga_mapa/,
     contato/migrations/, scripts/aws/, infra/, o workflow da publicação, instancias/venda.toml,
     instancias/produtos.toml, um dos módulos de contato/ que a função do banco e a da migração carregam ou um arquivo
     de dados que esses módulos podem ler. A rodada começa a cada 15 minutos, e a espera somava de 0 a 15 minutos em
     toda publicação, mesmo na PR que não mexia em nada do leitor. Na dúvida (lista de arquivos ausente, git que não lê
     o commit) ela espera como antes, e o --espera-o-leitor obriga a esperar sempre. A saída diz em uma linha qual dos
     caminhos a PR tomou e por quê. Desde 21/12/2026, quando o relógio do leitor está DISABLED na hora da conferência
     (pausa de propósito para uma migração), o passo não espera uma rodada que não virá, e a saída diz isso. Falha ao
     ler o estado do relógio conta como ligado e espera como antes. O --espera-o-leitor continua obrigando a esperar.
     Desde 23/12/2026 o programa chama essa rodada ele mesmo assim que a publicação termina, e confere a que ele chamou.
     Ele só chama com espaço livre (motivo_para_nao_chamar): ele parado, a rodada cabendo antes da do
     relógio, e o leitor lento dos contratos antigos parado até lá, porque a rodada a mais muda a hora que ele lê para
     se afastar do leitor de 15 minutos (carga_mapa/vez.py). A chamada não prova o relógio, então ele lê antes se o relógio
     segue ligado e chama a função certa, e a PR que mexe no relógio ou no papel dele espera a rodada do relógio. Sem espaço, ou com a chamada que falha, espera o relógio.
  6. Lê as contagens das tabelas de novo e mostra o antes e o depois. Este passo roda em toda publicação, com ou sem a
     espera do passo 5.
  7. Com tudo conferido, marca no quadro o item ou os itens da linha do passo 0, pelo script do quadro, e escreve o
     nome de cada um. A prova que falha, a publicação que para e a conferência na nuvem que ficou sem fazer (saída 2)
     não fecham nada. A falha do Trello não desfaz a publicação: a saída continua 0, diz que o item ficou aberto e
     mostra o comando que tenta de novo. A chave do Trello fica com o script do quadro, e este programa nunca a lê.

Saída: 0 com tudo conferido, 1 com qualquer falha (com o link da rodada e o caminho para desligar a chave), 2 quando
nenhum perfil da AWS responde: a parte do GitHub foi feita e a conferência na nuvem ficou sem fazer, e 130 com Ctrl+C.

O que a tela mostra fica gravado, desde 23/12/2026: cada rodada tem um arquivo em PASTA_DAS_RODADAS, com o número da PR, a
data e a hora no nome, escrito linha por linha na hora e com a hora em cada linha. Pasta que não se grava vira um aviso, e
a publicação segue. O arquivo passa por sem_credencial_no_arquivo, que tira senha, chave e token.
Enquanto espera a CI, o porteiro, a contagem das tabelas (a dele ou a de outra publicação), a rodada de publicação, o log
dela ou a rodada do leitor, o programa escreve o que está esperando e quanto falta, a cada AVISO_A_CADA_S segundos. O
Ctrl+C escreve em uma frase o que continua na nuvem e como retomar: antes do merge, pelo roteiro da fila, e depois dele, com o --sem-merge.

Nenhum passo daqui usa o login do administrador (perfil ramon-admin, que vence em 12 horas). Em 11/12/2026 o padrão
do --perfil era esse login, e a conferência da PR 76 parou nele. Tudo o que o programa lê na nuvem (a identidade, a
operação estado e o registro do leitor) o perfil agentes já lia, sem permissão nova.

O programa nunca imprime senha, variável de ambiente nem endereço de banco. Das respostas da nuvem ele mostra só
contagens, e o texto de erro passa por sem_segredo antes de sair.

Uso:  python3 scripts/publica.py <pr> [--repo dono/nome] [--sem-merge] [--perfil agentes] [--regiao us-east-1]
          [--teto-ci 1800] [--teto-publicacao <do workflow>] [--teto-rodada 1800] [--intervalo 20] [--destruicoes-esperadas 0]
          [--sem-porteiro] [--teto-porteiro 900] [--espera-o-leitor]
      A descrição da PR precisa da linha "Item do checklist:" (passo 0). Sem o --sem-merge, quem chama é o roteiro da fila.
"""
import argparse
import base64
import contextlib
import difflib
import fcntl
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import caminho_do_leitor as caminho  # noqa: E402
import porteiro_leitores as porteiro  # noqa: E402

CERTO, FALHOU, SEM_NUVEM, INTERROMPIDO = 0, 1, 2, 130
REPO = "ramonfilho/contato"
WORKFLOW = "publica.yml"
# O roteiro que publica os lotes. Ele mora fora do repositório, ao lado do registro das publicações, e chama este programa.
ROTEIRO_DA_FILA = "roda_lote_fila.sh"
_DA_FILA = re.compile(rf"(?:\S*/)?(?:ba)?sh\s+(?:-\S+\s+)*(?:\S*/)?{re.escape(ROTEIRO_DA_FILA)}(?:\s|$)")
ACIMA_NO_MAXIMO = 8      # quantos processos acima são olhados: entre os dois há o shell do roteiro e, no Mac, o do pyenv
# O perfil da conferência. O tests/test_perfil_aws.py reprova o programa de scripts/ que volte a ter o login do
# administrador como padrão.
PERFIL_PADRAO = "agentes"
FUNCAO_LEITOR = "carga-mapa-laco-pncp"
FUNCAO_MIGRACAO = "carga-mapa-migracao"
GRUPO_DO_LEITOR = f"/aws/lambda/{FUNCAO_LEITOR}"
LIMITE_DA_RODADA_MS = 600_000
# O único leitor do Portal que se afasta do leitor de 15 minutos. Os outros já rodam ao mesmo tempo que ele todo dia.
LEITOR_LENTO = "carga-mapa-leitor-lento-contratos"
FOLGA_ATE_O_RELOGIO_S = 60        # com menos que isso até a rodada do relógio, esperar por ela é mais curto e mais seguro
FOLGA_DO_LEITOR_LENTO_S = 90      # a mesma FOLGA_S do carga_mapa/leitor_lento.py
INTERVALO_DA_RODADA_CHAMADA_S = 5
# A contagem das tabelas (operação estado). O limite é o timeout da função em carga_mapa/terraform/migracao.tf, e um
# teste confere que os dois números são o mesmo.
GRUPO_DA_MIGRACAO = f"/aws/lambda/{FUNCAO_MIGRACAO}"
FILTRO_DA_CONTAGEM = '"RequestId"'
LIMITE_DA_CONTAGEM_S = 900
FOLGA_DA_CONTAGEM_S = 60          # a resposta que chega logo depois do limite, e o atraso do registro da nuvem
TETO_DA_VEZ_S = 2 * (LIMITE_DA_CONTAGEM_S + FOLGA_DA_CONTAGEM_S)
INTERVALO_DA_CONTAGEM_S = 15
# O arquivo que dá a vez entre os publica.py deste Mac, de qualquer cópia do repositório. Ele guarda a hora da última
# contagem chamada que ficou sem resposta.
VEZ_DA_CONTAGEM = Path.home() / ".cache" / "contato" / "contagem_das_tabelas.vez"
# Onde fica o arquivo de cada rodada do programa. É a pasta que as sessões leem para saber o que apareceu no terminal.
PASTA_DAS_RODADAS = Path("/Users/ramonmoreira/Desktop/empregabilidade/estrategia/escritorio_2026-10/dados/publicacoes")
# O programa nunca passa de 30 s calado enquanto espera. O aviso sai antes disso, para caber a demora da própria escrita.
AVISO_A_CADA_S = 25
# Quanto levou a última contagem e a última publicação, para o aviso dizer quanto falta de verdade, além do limite.
DURACOES = Path.home() / ".cache" / "contato" / "duracoes_da_publicacao.json"
# A espera pela rodada de publicação consulta o gh de 5 em 5 s. Com os 20 s do --intervalo, o programa demorava até
# 20 s para ver que a publicação tinha terminado. O --intervalo continua valendo para a espera da rodada do leitor.
INTERVALO_DA_PUBLICACAO_S = 5
# O log da rodada que acabou de terminar pode demorar a ficar pronto no GitHub. A leitura tenta 6 vezes, de 10 em 10 s.
TENTATIVAS_DO_LOG = 6
ESPERA_DO_LOG_S = 10
# A tabela antiga compra saiu daqui em 10/12/2026, com a migração 0011, que a apaga.
TABELAS = ("publicacao", "contrato_potencial", "progresso_da_leitura_por_data_e_fonte")
NAO_ENCOLHEM = ("publicacao",)
# O nome que duas tabelas tinham até a migração 0014 (11/12/2026). Na publicação que aplica a 0014 o estado de antes
# ainda traz o nome antigo, e a comparação usa a contagem dele em vez de dizer que a tabela não existia.
NOME_ANTIGO = {"contrato_potencial": "publicacao_produto", "progresso_da_leitura_por_data_e_fonte": "leitura_fonte"}
FILTRO = '?"START RequestId" ?"REPORT RequestId" ?"laco" ?"timed out"'
ESPERA_CI = Path(__file__).resolve().parent / "espera_ci.py"
# A cópia do repositório onde o programa mora: é no git dela que o caminho_do_leitor lê os módulos do commit.
RAIZ = Path(__file__).resolve().parent.parent
WORKFLOW_ARQUIVO = RAIZ / ".github" / "workflows" / WORKFLOW
FOLGA_DA_PUBLICACAO_S = 300
TETO_DA_PUBLICACAO_SEM_ARQUIVO_S = 45 * 60 + FOLGA_DA_PUBLICACAO_S
_TIMEOUT_DO_TRABALHO = re.compile(r"^  publica:\n(?:(?!^  \S).*\n)*?    timeout-minutes: (\d+)", re.MULTILINE)


def teto_da_publicacao(arquivo=None):
    """Quantos segundos o comando espera a rodada da publicação: o timeout-minutes do trabalho `publica` do workflow mais
    5 minutos de folga. Em 20/12/2026 o limite do trabalho foi de 30 para 45 minutos, e o teto fixo de 900 s fazia o
    comando desistir de esperar com a publicação ainda correndo. Ler o número do workflow amarra os dois: o GitHub mata
    o trabalho no timeout-minutes, então a rodada nunca passa dele, e o comando só desiste depois disso."""
    try:
        texto = (arquivo or WORKFLOW_ARQUIVO).read_text(encoding="utf-8")
    except OSError:
        return TETO_DA_PUBLICACAO_SEM_ARQUIVO_S
    achou = _TIMEOUT_DO_TRABALHO.search(texto)
    if not achou:
        return TETO_DA_PUBLICACAO_SEM_ARQUIVO_S
    return int(achou.group(1)) * 60 + FOLGA_DA_PUBLICACAO_S


COMO_DESLIGAR = ("Para desligar uma chave do leitor, abra uma PR que troca o padrão da variável para false em "
                 "carga_mapa/terraform/variables.tf (grava_marca, grava_contratos ou grava_publicacao).")

# O código de cor do Terraform. O log baixado pelo gh traz o caractere de escape escrito com dois caracteres (o acento
# circunflexo e o colchete), e o terminal traz o caractere de verdade. As duas formas saem.
_ANSI = re.compile(r"(?:\x1b|\^\[)\[[0-9;]*m")
_PLANO = re.compile(r"Plan: (\d+) to add, (\d+) to change, (\d+) to destroy")
# A definição de tarefa do ECS é imutável: a imagem nova das fontes registra uma revisão e aposenta a anterior, e o
# Terraform conta isso como 1 recurso destruído. A trava do workflow (scripts/aws/trava_destruicao.py) já deixa essa
# substituição passar, e aqui ela sai da conta dos destruídos.
_REVISAO_DE_TAREFA = re.compile(r"# (aws_ecs_task_definition\.\S+) must be replaced")
# Desde 21/12/2026 a trava também deixa passar o apagamento declarado em carga_mapa/terraform/apagamentos_declarados.toml
# (o tipo que o papel da publicação consegue apagar, como o relógio). Ele sai da conta dos destruídos pelo endereço que
# o plano escreve no log, e o apagamento que não está declarado continua contando.
_APAGADO = re.compile(r"# (\S+) will be destroyed")
PASTA_DA_CARGA = RAIZ / "carga_mapa" / "terraform"
_APPLY = re.compile(r"Apply complete! Resources: (\d+) added, (\d+) changed, (\d+) destroyed")
_SEM_MUDANCA = re.compile(r"No changes\.")
_ENDERECO = re.compile(r"[a-z][a-z0-9+.-]*://\S+", re.IGNORECASE)
_START = re.compile(r"^START RequestId: (\S+)")
_REPORT = re.compile(r"^REPORT RequestId: (\S+)\s+Duration: ([0-9.]+) ms")


class Falha(RuntimeError):
    """Um passo não passou. O texto é a frase que vai para o resumo."""


class InterrompidaNaContagem(KeyboardInterrupt):
    """Ctrl+C com a contagem das tabelas chamada: a função continua na nuvem depois que o programa para."""


# ---------------------------------------------------------------- a tela, o arquivo da rodada e os avisos de espera

# O que nunca vai para o arquivo da rodada. O link do GitHub fica, porque quem lê o arquivo precisa dele.
_SEGREDOS = (
    (re.compile(r"([a-z][a-z0-9+.-]*://)[^\s/@]+@", re.IGNORECASE), r"\1[oculto]@"),
    (re.compile(r"\bpostgres(?:ql)?://\S+", re.IGNORECASE), "[oculto]"),
    (re.compile(r"\b(bearer|basic)\s+[\w.~+/=-]{8,}", re.IGNORECASE), r"\1 [oculto]"),
    (re.compile(r"""([\w-]*(?:password|passwd|pwd|senha|secret|token|api_?key|access_?key(?:_?id)?|\bkey)["']?\s*[:=]\s*)"""
                r"""("[^"]*"|'[^']*'|[^\s&,}]+)""", re.IGNORECASE), r"\1[oculto]"),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{12,}|\bgh[pousr]_\w+|\bgithub_pat_\w+|\bsk-[\w-]{16,}|\beyJ[\w-]+\.[\w.-]+"),
     "[oculto]"),
    (re.compile(r"\b[0-9A-Za-z]{32,}\b"), "[oculto]"),
)
_NOME_DE_SEGREDO = re.compile(r"password|passwd|senha|secret|token|key", re.IGNORECASE)


def sem_credencial_no_arquivo(texto):
    """O texto sem senha, chave nem token: pela forma, e pelo valor das variáveis de ambiente que guardam segredo."""
    texto = str(texto)
    for nome, valor in os.environ.items():
        if _NOME_DE_SEGREDO.search(nome) and len(valor) >= 8:
            texto = texto.replace(valor, "[oculto]")
    for padrao, troca in _SEGREDOS:
        texto = padrao.sub(troca, texto)
    return texto


class Registro:
    """Escreve na tela e, na mesma hora, no arquivo da rodada, com a hora em cada linha. Um problema com o arquivo vira um
    aviso na tela e nunca para a publicação."""

    def __init__(self, pr):
        self._trava, self._arquivo, self.caminho = threading.RLock(), None, None
        nome = f"pacote-{re.sub(r'[^0-9A-Za-z]+', '-', str(pr)).strip('-')}_{datetime.now():%Y-%m-%d_%H-%M-%S}"
        try:
            PASTA_DAS_RODADAS.mkdir(parents=True, exist_ok=True)
            for n in range(1, 100):
                caminho_do_arquivo = PASTA_DAS_RODADAS / f"{nome}{'' if n == 1 else f'-{n}'}.txt"
                try:
                    self._arquivo = caminho_do_arquivo.open("x", encoding="utf-8")
                except FileExistsError:
                    continue
                self.caminho = caminho_do_arquivo
                break
        except OSError as e:
            self._avisa_que_parou(e)

    def _avisa_que_parou(self, erro):
        self._arquivo = None
        print(f"O arquivo desta rodada não pôde ser gravado em {PASTA_DAS_RODADAS} ({erro.strerror or type(erro).__name__}). A "
              "publicação segue, e o que aparecer daqui em diante fica só na tela.", flush=True)

    def so_no_arquivo(self, texto):
        with self._trava:
            if self._arquivo is None:
                return
            hora = datetime.now().strftime("%H:%M:%S")
            try:
                for linha in sem_credencial_no_arquivo(texto).splitlines() or [""]:
                    self._arquivo.write(f"{hora} {linha}\n")
                self._arquivo.flush()
            except OSError as e:
                self._avisa_que_parou(e)

    def escreve(self, texto):
        with self._trava:
            print(texto, flush=True)
            self.so_no_arquivo(texto)

    def fecha(self):
        with self._trava:
            if self._arquivo is not None:
                with contextlib.suppress(OSError):
                    self._arquivo.close()
                self._arquivo = None


def por_extenso(segundos):
    """90 vira '1 min 30 s'."""
    minutos, resto = divmod(max(0, int(segundos)), 60)
    return f"{resto} s" if not minutos else f"{minutos} min" + (f" {resto} s" if resto else "")


def _duracoes():
    try:
        dados = json.loads(DURACOES.read_text(encoding="utf-8"))
        return {k: float(v) for k, v in dados.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def _guarda_duracao(nome, segundos):
    with contextlib.suppress(OSError):
        DURACOES.parent.mkdir(parents=True, exist_ok=True)
        DURACOES.write_text(json.dumps({**_duracoes(), nome: round(segundos)}), encoding="utf-8")


def frase_da_espera(o_que, esperou_s, limite_s, ultima_s=None):
    frase = f"Esperando {o_que}, há {por_extenso(esperou_s)}."
    no_maximo = f"no máximo {por_extenso(limite_s - esperou_s)} até o limite"
    if ultima_s and ultima_s > esperou_s:
        return (f"{frase} Da última vez levou {por_extenso(ultima_s)}, então falta mais ou menos "
                f"{por_extenso(ultima_s - esperou_s)}, e {no_maximo}.")
    if ultima_s:
        return f"{frase} Da última vez levou {por_extenso(ultima_s)}, e agora está demorando mais. Falta {no_maximo}."
    return f"{frase} Falta {no_maximo}."


@contextlib.contextmanager
def avisa_enquanto_espera(o_que, limite_s, escreve, duracao=None):
    """Enquanto o bloco roda, escreve a cada AVISO_A_CADA_S o que está esperando e quanto falta. O aviso sai de outra linha
    de execução, porque o bloco pode estar parado num comando que só responde no fim. Com o nome em `duracao`, o tempo do
    bloco fica guardado e vira a estimativa da próxima vez, a não ser que o bloco marque vale = False no que recebe."""
    comeco, acabou = time.monotonic(), threading.Event()
    ultima = _duracoes().get(duracao) if duracao else None

    def avisa():
        while not acabou.wait(AVISO_A_CADA_S):
            escreve(frase_da_espera(o_que, time.monotonic() - comeco, limite_s, ultima))

    fio = threading.Thread(target=avisa, daemon=True)
    fio.start()
    medida = {"vale": True}
    try:
        yield medida
    finally:
        acabou.set()
        fio.join()
    levou = time.monotonic() - comeco
    if duracao and medida["vale"] and levou >= 1:
        _guarda_duracao(duracao, levou)


def frase_da_interrupcao(pr, andamento, na_contagem, comando):
    """O que o Ctrl+C deixou na nuvem e o comando que retoma, em uma frase."""
    ficou = {
        "comeco": f"este comando ainda não tinha pedido o merge da PR {pr} e não publicou nada",
        "ci": f"os testes da PR {pr} continuam no GitHub, ela não entrou na linha principal e nada foi publicado",
        "merge": f"o pedido de merge da PR {pr} já tinha saído, e se ele entrou a publicação está rodando no GitHub",
        "publicacao": f"a PR {pr} já entrou na linha principal e a publicação dela continua rodando no GitHub",
        "no_ar": f"o código da PR {pr} já está no ar e faltou só terminar a conferência",
    }[andamento["fase"]]
    if na_contagem:
        ficou += (f", a contagem das tabelas, que só lê, continua na nuvem por até {por_extenso(LIMITE_DA_CONTAGEM_S)}")
    if andamento.get("chamou_o_leitor"):
        ficou += ", a rodada do leitor do Portal que ele chamou continua na nuvem por até 10 min"
    if "--sem-merge" in comando.split():
        return f"O programa parou com o Ctrl+C: {ficou}, e o mesmo comando retoma: {comando}"
    if andamento["fase"] in ("comeco", "ci"):
        return f"O programa parou com o Ctrl+C: {ficou}, e quem retoma é o mesmo comando do roteiro da fila, {ROTEIRO_DA_FILA}"
    return f"O programa parou com o Ctrl+C: {ficou}, e este comando retoma só a conferência: {comando} --sem-merge"


def pela_fila(roda=None, processo=None):
    """Verdadeiro quando algum processo acima deste é o roteiro da fila. A prova é a linha de comando de quem chamou, lida pelo ps, e não uma variável
    de ambiente, que ficaria valendo no terminal depois de escrita uma vez. O ps que não responde conta como fora da fila."""
    processo = os.getppid() if processo is None else processo
    for _ in range(ACIMA_NO_MAXIMO):
        # um -o para cada coluna: no Linux, tudo o que vem depois do primeiro "=" vira cabeçalho, e "ppid=,command=" traz só o ppid
        r = (roda or roda_de_verdade)(["ps", "-ww", "-o", "ppid=", "-o", "command=", "-p", processo])
        achou = re.match(r"\s*(\d+)\s+(.*)", r.stdout or "") if r.returncode == 0 else None
        if not achou:
            return False
        if _DA_FILA.match(achou.group(2)):
            return True
        processo = int(achou.group(1))
        if processo <= 1:
            return False
    return False


def recusa_fora_da_fila(argv, roda=None, escreve=print):
    """O código de saída de quem chama o programa direto para publicar, ou None quando ele pode seguir."""
    if le_opcoes(argv).sem_merge or pela_fila(roda):
        return None
    escreve(f"A publicação não começou. Este programa só publica quando o roteiro da fila ({ROTEIRO_DA_FILA}) o chama, porque é o roteiro que confere o "
            f"veredito e a medida de cada pacote do lote. O comando é: bash {PASTA_DAS_RODADAS.parent / ROTEIRO_DA_FILA} <lote anterior> <este lote> <número da "
            "PR> <pasta da sala>. Para só conferir uma PR que já entrou, use --sem-merge. O caminho de emergência está no docs/runbook.md, na seção "
            "\"Publicar e conferir a publicação\".")
    return FALHOU


def roda_de_verdade(args):
    """Roda o comando. A chamada de uma função da nuvem sai uma vez só: por padrão o aws repete sozinho até 3 vezes quando
    a resposta demora, e a execução anterior continua rodando na nuvem."""
    argv = [str(a) for a in args]
    uma_vez_so = {"env": {**os.environ, "AWS_MAX_ATTEMPTS": "1"}} if argv[:3] == ["aws", "lambda", "invoke"] else {}
    return subprocess.run(argv, capture_output=True, text=True, **uma_vez_so)


def sem_segredo(texto):
    """O texto sem nenhum endereço com esquema (postgresql://..., https://...), que é onde uma senha poderia vir."""
    return _ENDERECO.sub("<endereço oculto>", str(texto or "")).strip()


def documentos_json(texto):
    """Os documentos JSON de um texto, na ordem. O aws lambda invoke escreve a resposta da função e o resumo da
    chamada um depois do outro na mesma saída."""
    texto = texto or ""
    leitor = json.JSONDecoder()
    achados, i = [], 0
    while i < len(texto):
        if texto[i] not in "{[":
            i += 1
            continue
        try:
            dado, fim = leitor.raw_decode(texto, i)
        except json.JSONDecodeError:
            i += 1
            continue
        achados.append(dado)
        i = fim
    return achados


def ms_de(instante):
    """Milissegundos desde 1970 de um instante do GitHub, como 2026-12-09T09:05:10Z."""
    quando = datetime.strptime(instante, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return int(quando.timestamp() * 1000)


# ---------------------------------------------------------------- GitHub


def le_pr(pr, repo, roda):
    r = roda(["gh", "pr", "view", pr, "--repo", repo, "--json", "state,isDraft,mergeCommit,url,title,files"])
    try:
        dados = json.loads(r.stdout or "")
    except json.JSONDecodeError as e:
        raise Falha(f"O gh não devolveu a PR {pr}: {sem_segredo(r.stderr)[:300]}") from e
    return dados


def faz_o_merge(pr, repo, teto_ci, intervalo, roda, dorme, escreve, antes_do_merge=None):
    """CI verde pelo scripts/espera_ci.py e squash merge, os dois últimos passos do scripts/feature-finish.sh. O
    antes_do_merge roda entre a CI verde e o merge: é onde o porteiro espera, e a falha dele segura o merge."""
    with avisa_enquanto_espera(f"os testes da PR {pr} no GitHub", teto_ci, escreve):
        r = roda([sys.executable, ESPERA_CI, pr, "--repo", repo, "--workflow", "CI", "--teto", teto_ci])
    for linha in (r.stdout or "").splitlines():
        escreve(linha)
    if r.returncode != 0:
        raise Falha(f"A CI da PR {pr} não está verde (o espera_ci.py saiu com {r.returncode}), e o merge não saiu.")
    if antes_do_merge:
        antes_do_merge()
    r = roda(["gh", "pr", "merge", pr, "--repo", repo, "--squash"])
    if r.returncode != 0:
        raise Falha(f"O squash merge da PR {pr} falhou: {sem_segredo(r.stderr)[:300]}")
    for _ in range(6):
        dados = le_pr(pr, repo, roda)
        if dados.get("state") == "MERGED" and (dados.get("mergeCommit") or {}).get("oid"):
            return dados
        dorme(min(intervalo, 5))
    raise Falha(f"O merge da PR {pr} saiu, mas o GitHub ainda não mostrou o commit dela.")


def espera_publicacao(commit, repo, teto, intervalo, roda, agora, dorme, escreve):
    """A rodada do workflow Publicação do commit, já terminada. O link sai assim que a rodada aparece."""
    inicio = agora()
    avisou = False
    while True:
        r = roda(["gh", "run", "list", "--repo", repo, "--workflow", WORKFLOW, "--commit", commit, "--limit", "5",
                  "--json", "databaseId,status,conclusion,url,updatedAt"])
        try:
            rodadas = json.loads(r.stdout or "[]")
        except json.JSONDecodeError:
            rodadas = []
        if rodadas:
            rodada = rodadas[0]
            if not avisou:
                escreve(f"A rodada de publicação é {rodada.get('url')}.")
                avisou = True
            if rodada.get("status") == "completed":
                return rodada
        if agora() - inicio >= teto:
            if avisou:
                raise Falha(f"A publicação passou de {int(teto)} s sem terminar. O comando só parou de esperar: a rodada "
                            "continua no GitHub e nada foi cancelado nem solto.")
            raise Falha(f"Nenhuma rodada de publicação apareceu para o commit {commit[:7]} em {int(teto)} s. O workflow "
                        "não publica o commit que só muda documento (.md), docs/ ou tests/.")
        dorme(intervalo)


def _como_veio_o_log(r, texto):
    """A frase que diz por que a leitura do log não trouxe o plano."""
    if r.returncode != 0:
        return f"o gh saiu com {r.returncode}: {sem_segredo(r.stderr)[:200] or 'sem mensagem'}"
    if not texto.strip():
        return "o log veio vazio"
    return f"o log veio com {len(texto.splitlines())} linhas e sem a linha do plano"


def le_plano(rodada, repo, roda, dorme=time.sleep, tentativas=None, espera_s=None):
    """O que o Terraform fez, lido do log da rodada: {"cria", "muda", "destroi", "aplicou", "sem_mudanca"}.

    O log de uma rodada que acabou de terminar pode não estar pronto no GitHub: o gh sai com erro, ou devolve o log
    vazio ou sem o trabalho que roda o Terraform. Em 19/12/2026 a publicação da PR 195 parou aqui, com a linha do
    plano no log da rodada 50531405108, porque a leitura não conferia o código de saída do gh nem lia de novo. Agora
    a leitura confere o código de saída e tenta de novo, com espera curta, antes de falhar."""
    tentativas = TENTATIVAS_DO_LOG if tentativas is None else tentativas
    espera_s = ESPERA_DO_LOG_S if espera_s is None else espera_s
    for tentativa in range(1, tentativas + 1):
        r = roda(["gh", "run", "view", rodada, "--repo", repo, "--log"])
        texto = _ANSI.sub("", r.stdout or "") if r.returncode == 0 else ""
        planos, applies = _PLANO.findall(texto), _APPLY.findall(texto)
        if planos or _SEM_MUDANCA.search(texto):
            break
        motivo = _como_veio_o_log(r, texto)
        if tentativa < tentativas:
            dorme(espera_s)
    else:
        raise Falha(f"Não achei o plano do Terraform no log da publicação em {tentativas} leituras, "
                    f"{int(espera_s)} s uma da outra ({motivo}), então não dá para dizer o que mudou.")
    cria, muda, destroi = (int(n) for n in planos[-1]) if planos else (0, 0, 0)
    if applies:
        destroi = max(destroi, int(applies[-1][2]))
    destroi = max(0, destroi - len(set(_REVISAO_DE_TAREFA.findall(texto))) - len(apagados_declarados(texto)))
    return {"cria": cria, "muda": muda, "destroi": destroi, "aplicou": bool(applies), "sem_mudanca": not planos}


def apagados_declarados(texto, pasta=None):
    """Os endereços que o plano do log apaga e que estão declarados na pasta da carga, pela mesma leitura da trava
    (scripts/aws/trava_destruicao.py). Declaração fora da forma não tira nada da conta, porque a trava já teria parado."""
    spec = importlib.util.spec_from_file_location("trava_destruicao", RAIZ / "scripts" / "aws" / "trava_destruicao.py")
    trava = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(trava)
    try:
        declarados = trava.le_declarados(PASTA_DA_CARGA if pasta is None else pasta)
    except trava.DeclaracaoInvalida:
        return set()
    return {e for e in _APAGADO.findall(texto or "") if trava.sem_indice(e) in declarados}


# ---------------------------------------------------------------- o item do checklist no quadro

# Os cartões do sistema de compras no quadro Gestão Empresarial, pelo código curto do link. Só neles a publicação fecha
# item de checklist: o resto do quadro não muda por aqui.
CARTOES_DO_QUADRO = {
    "tjEux8fz": "Prefeituras - Setor de Compras",
    "1POaKXvR": "1 - Redação e tramitação",
    "uaGkuEaF": "2 - Pesquisa de preços",
    "H1bzPJMN": "3 - Pós-compra",
}
# O script do quadro mora no repositório escritorio, e este é o caminho de chamada documentado dele. A chave do Trello
# fica com ele.
PYTHON_DO_QUADRO = "/usr/bin/python3"
SCRIPT_DO_QUADRO = "/Users/ramonmoreira/Desktop/empregabilidade/sistema/trello_gestao.py"
ROTULO_DO_ITEM = "Item do checklist"
_LINHA_DO_ITEM = re.compile(r"^[\s>*`-]*item do checklist[*`]*\s*:[*`]*\s*(.*?)\s*$", re.IGNORECASE)
_LINK_DO_CARTAO = re.compile(r"trello\.com/c/([A-Za-z0-9]{8})")
# O que pode ser credencial na mensagem de erro do script do quadro: key= e token= de endereço, e palavra longa.
_CREDENCIAL = re.compile(r"\b(?:key|token)=[^\s&]+|\b[0-9A-Za-z]{32,}\b", re.IGNORECASE)
COMO_ESCREVER_O_ITEM = (f"Escreva na descrição da PR uma linha '{ROTULO_DO_ITEM}: <link do cartão> | <nome exato do "
                        f"item>' para cada item que ela fecha, ou '{ROTULO_DO_ITEM}: nenhum', e rode de novo.")


def _normaliza(texto):
    texto = unicodedata.normalize("NFKD", texto or "")
    return re.sub(r"\s+", " ", "".join(c for c in texto if not unicodedata.combining(c))).strip().lower()


def _cartao(texto):
    """O código curto do cartão, pelo link ou pelo nome, só entre os cartões do sistema de compras."""
    achou = _LINK_DO_CARTAO.search(texto)
    por_nome = {_normaliza(nome): curto for curto, nome in CARTOES_DO_QUADRO.items()}
    if achou and achou.group(1) in CARTOES_DO_QUADRO:
        return achou.group(1)
    if not achou and _normaliza(texto) in por_nome:
        return por_nome[_normaliza(texto)]
    raise Falha(f"O cartão '{texto}' da linha '{ROTULO_DO_ITEM}:' não é um dos cartões do sistema de compras ("
                + ", ".join(CARTOES_DO_QUADRO.values()) + ").")


def itens_da_descricao(corpo):
    """Os itens que a PR fecha, das linhas 'Item do checklist:' da descrição: lista de (código do cartão, nome do
    item), vazia quando a linha diz nenhum. Sem a linha, ou com linha incompleta, sobe Falha com o que falta."""
    valores = [m.group(1) for linha in (corpo or "").splitlines() if (m := _LINHA_DO_ITEM.match(linha))]
    if not valores:
        raise Falha(f"A descrição da PR não tem a linha '{ROTULO_DO_ITEM}:'. {COMO_ESCREVER_O_ITEM}")
    nenhum = [v for v in valores if _normaliza(v.strip("`")) == "nenhum"]
    if nenhum:
        if len(nenhum) != len(valores):
            raise Falha(f"A descrição da PR diz '{ROTULO_DO_ITEM}: nenhum' e também cita item. Deixe só um dos dois.")
        return []
    itens = []
    for valor in valores:
        cartao, barra, item = valor.partition("|")
        item = item.strip().strip("`").strip()
        if not barra or not item:
            raise Falha(f"A linha '{ROTULO_DO_ITEM}: {valor}' não traz o nome do item depois da barra. "
                        f"{COMO_ESCREVER_O_ITEM}")
        par = (_cartao(cartao.strip().strip("`<>").strip()), item)
        if par not in itens:
            itens.append(par)
    return itens


def le_itens_da_pr(pr, repo, roda):
    r = roda(["gh", "pr", "view", pr, "--repo", repo, "--json", "body"])
    try:
        corpo = json.loads(r.stdout or "").get("body")
    except (json.JSONDecodeError, AttributeError) as e:
        raise Falha(f"O gh não devolveu a descrição da PR {pr}: {sem_segredo(r.stderr)[:300]}") from e
    return itens_da_descricao(corpo)


def comando_do_item(curto, item):
    return [PYTHON_DO_QUADRO, SCRIPT_DO_QUADRO, "checklist-item", "--cartao", f"https://trello.com/c/{curto}",
            "--item", item, "--marca"]


def _sem_credencial(texto):
    return _CREDENCIAL.sub("[oculto]", sem_segredo(texto))[:300] or "sem mensagem"


def le_itens_do_cartao(curto, roda):
    """Os itens das checklists do cartão, lidos pelo script do quadro (checklist-ler, que só lê), cada um com nome e
    estado. A leitura que falha sobe Falha com o motivo, sem endereço nem credencial."""
    cartao = CARTOES_DO_QUADRO[curto]
    with tempfile.TemporaryDirectory() as pasta:
        arquivo = Path(pasta) / "checklists.json"
        comando = [PYTHON_DO_QUADRO, SCRIPT_DO_QUADRO, "checklist-ler", "--cartao", f"https://trello.com/c/{curto}",
                   "--saida", str(arquivo)]
        try:
            r = roda(comando)
            codigo, erro = r.returncode, r.stderr or ""
        except Exception as e:  # noqa: BLE001 - qualquer erro ao rodar o script vira o motivo da parada
            codigo, erro = None, str(e)
        dados = None
        if codigo == 0:
            try:
                dados = json.loads(arquivo.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as e:
                erro = f"o script do quadro não deixou as checklists em JSON ({type(e).__name__})"
        elif codigo is not None:
            erro = f"o script do quadro saiu com {codigo}: {erro}"
    if not isinstance(dados, dict):
        raise Falha(f"A leitura do cartão {cartao} no quadro falhou ({_sem_credencial(erro)}), e o item da linha "
                    f"'{ROTULO_DO_ITEM}:' não pôde ser conferido. Rode de novo quando o quadro responder.")
    return [i for cl in dados.get("checklists") or [] if isinstance(cl, dict)
            for i in cl.get("itens") or [] if isinstance(i, dict)]


def confere_os_itens(itens, roda, escreve):
    """Antes da AWS e do merge: cada item da PR existe no cartão com esse nome, uma vez só, na mesma comparação que o
    script do quadro usa para marcar (sem acento, caixa e espaço repetido). Item que não existe para com os nomes
    parecidos do cartão, item já fechado segue com aviso, e a leitura que falha para. Sem item, o Trello não é chamado."""
    lidos = {}
    for curto, item in itens:
        cartao = CARTOES_DO_QUADRO[curto]
        if curto not in lidos:
            lidos[curto] = le_itens_do_cartao(curto, roda)
        achados = [i for i in lidos[curto] if _normaliza(i.get("nome")) == _normaliza(item)]
        if not achados:
            nomes = {_normaliza(i.get("nome")): str(i.get("nome")) for i in lidos[curto]}
            parecidos = [nomes[n] for n in difflib.get_close_matches(_normaliza(item), list(nomes), n=5, cutoff=0.5)]
            lista = (", ".join(f"'{n}'" for n in parecidos) if parecidos
                     else f"nenhum, entre os {len(nomes)} itens do cartão")
            raise Falha(f"O item '{item}' não existe no cartão {cartao}. Nomes parecidos no cartão: {lista}. Corrija a "
                        f"linha '{ROTULO_DO_ITEM}:' com o nome exato do item e rode de novo.")
        if len(achados) > 1:
            raise Falha(f"O item '{item}' aparece {len(achados)} vezes nas checklists do cartão {cartao}, e o script do "
                        "quadro não sabe qual fechar. Deixe um nome só no cartão e rode de novo.")
        if achados[0].get("estado") == "complete":
            escreve(f"O item do checklist '{item}' do cartão {cartao} já está fechado no quadro. A publicação segue.")
        else:
            escreve(f"O item do checklist '{item}' existe no cartão {cartao} e está aberto. Ele fecha no quadro "
                    "depois da prova final.")


def fecha_os_itens(itens, roda, escreve):
    """Marca no quadro os itens da PR, pelo script do quadro, depois da prova final. A falha de um item não desfaz
    nada: a publicação já está no ar e conferida, e a saída diz que o item ficou aberto e como tentar de novo. Devolve
    os nomes dos itens que ficaram abertos."""
    if not itens:
        escreve("A PR não fecha item de checklist, e o quadro não foi mexido.")
        return []
    abertos = []
    for curto, item in itens:
        cartao, comando = CARTOES_DO_QUADRO[curto], comando_do_item(curto, item)
        try:
            r = roda(comando)
            codigo, saida, erro = r.returncode, r.stdout or "", r.stderr or ""
        except Exception as e:  # noqa: BLE001 - nada do quadro derruba a publicação já conferida
            codigo, saida, erro = None, "", str(e)
        if codigo == 0:
            fez = "já estava fechado" if "JA ESTA" in saida else "foi fechado"
            escreve(f"O item do checklist '{item}' do cartão {cartao} {fez} no quadro.")
            continue
        abertos.append(item)
        motivo = _sem_credencial(erro)
        escreve(f"A publicação está no ar e conferida, mas o item do checklist '{item}' do cartão {cartao} ficou "
                f"aberto no quadro ({motivo}). Para tentar de novo: {shlex.join(comando)}")
    return abertos


# ---------------------------------------------------------------- AWS


def sessao_vale(perfil, regiao, roda):
    """Verdadeiro quando o perfil ainda tem sessão. A resposta do aws não é impressa."""
    r = roda(["aws", "sts", "get-caller-identity", "--profile", perfil, "--region", regiao,
              "--query", "Account", "--output", "text"])
    return r.returncode == 0


def perfil_que_responde(pedido, regiao, roda, escreve):
    """O perfil que a conferência usa: o pedido, quando ele responde, e o perfil agentes quando a sessão do pedido
    venceu. None quando nenhum dos dois responde."""
    if sessao_vale(pedido, regiao, roda):
        return pedido
    if pedido != PERFIL_PADRAO and sessao_vale(PERFIL_PADRAO, regiao, roda):
        escreve(f"A sessão da AWS do perfil {pedido} está vencida, e a conferência segue com o perfil "
                f"{PERFIL_PADRAO}, que lê tudo o que este programa lê.")
        return PERFIL_PADRAO
    return None


@contextlib.contextmanager
def vez_da_contagem(dorme, relogio, escreve):
    """Segura a vez da contagem entre os publica.py deste Mac. O sistema solta a vez quando o programa termina ou cai."""
    VEZ_DA_CONTAGEM.parent.mkdir(parents=True, exist_ok=True)
    with VEZ_DA_CONTAGEM.open("a+", encoding="utf-8") as arquivo:
        comeco, avisou = relogio(), False
        with avisa_enquanto_espera("a contagem de outro publica.py deste Mac terminar", TETO_DA_VEZ_S, escreve):
            while True:
                try:
                    fcntl.flock(arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if relogio() - comeco >= TETO_DA_VEZ_S:
                        raise Falha(f"Outro publica.py deste Mac segura a contagem das tabelas há {TETO_DA_VEZ_S} s. Nenhuma "
                                    "contagem foi chamada.") from None
                    if not avisou:
                        escreve("Outro publica.py deste Mac está contando as tabelas. O programa espera a vez.")
                        avisou = True
                    dorme(INTERVALO_DA_CONTAGEM_S)
        yield arquivo


def _sem_resposta_desde(arquivo):
    """A hora da última contagem chamada que ficou sem resposta (segundos desde 1970), ou 0."""
    arquivo.seek(0)
    try:
        return float(arquivo.read().strip() or 0)
    except ValueError:
        return 0.0


def _anota(arquivo, texto):
    arquivo.seek(0)
    arquivo.truncate()
    arquivo.write(texto)
    arquivo.flush()


def funcao_ocupada(sem_resposta_desde, agora_s, perfil, regiao, roda):
    """Verdadeiro quando a função da migração tem execução em curso: um START sem o REPORT dele nos últimos 900 s e pouco,
    de qualquer publicação. A chamada sem resposta feita há menos de um minuto também conta enquanto o START dela não
    aparece, porque o registro da nuvem atrasa alguns segundos."""
    desde_ms = int((agora_s - LIMITE_DA_CONTAGEM_S - FOLGA_DA_CONTAGEM_S) * 1000)
    r = roda(["aws", "logs", "filter-log-events", "--profile", perfil, "--region", regiao,
              "--log-group-name", GRUPO_DA_MIGRACAO, "--start-time", str(desde_ms), "--filter-pattern", FILTRO_DA_CONTAGEM,
              "--query", "events[].[timestamp,message]", "--output", "json"])
    try:
        linhas = json.loads(r.stdout or "[]") or [] if r.returncode == 0 else None
    except json.JSONDecodeError:
        linhas = None
    if linhas is None:
        raise Falha(f"O registro da função {FUNCAO_MIGRACAO} não pôde ser lido, e sem ele não dá para saber se já há uma "
                    f"contagem em curso. Nenhuma contagem foi chamada. {sem_segredo(r.stderr)[:300]}")
    inicios, terminadas = {}, set()
    for ts, texto in linhas:
        if m := _START.match(str(texto).strip()):
            inicios[m.group(1)] = int(ts)
        elif m := _REPORT.match(str(texto).strip()):
            terminadas.add(m.group(1))
    if set(inicios) - terminadas:
        return True
    recente = agora_s - sem_resposta_desde < FOLGA_DA_CONTAGEM_S
    return recente and not any(ts >= (sem_resposta_desde - 5) * 1000 for ts in inicios.values())


def espera_a_funcao(arquivo, perfil, regiao, roda, dorme, relogio, escreve):
    """Espera a contagem que já está em curso terminar. Passado o teto, a publicação para sem chamar outra."""
    comeco, avisou = relogio(), False
    while funcao_ocupada(_sem_resposta_desde(arquivo), relogio(), perfil, regiao, roda):
        if relogio() - comeco >= TETO_DA_VEZ_S:
            raise Falha(f"A função {FUNCAO_MIGRACAO} está ocupada há {TETO_DA_VEZ_S} s. Nenhuma contagem foi chamada.")
        if not avisou:
            escreve(f"A função {FUNCAO_MIGRACAO} já está rodando para outra publicação. O programa espera ela terminar antes de "
                    "contar as tabelas.")
            avisou = True
        dorme(INTERVALO_DA_CONTAGEM_S)


def le_estado(perfil, regiao, roda, dorme=time.sleep, relogio=time.time, escreve=print):
    """A versão do banco e as linhas das tabelas da base de contratos, pela operação estado, que só lê. Há uma contagem por
    vez, chamada uma vez só, e o programa espera a resposta até o limite da função."""
    with vez_da_contagem(dorme, relogio, escreve) as arquivo:
        with avisa_enquanto_espera("a contagem que já está rodando na nuvem terminar", TETO_DA_VEZ_S, escreve):
            espera_a_funcao(arquivo, perfil, regiao, roda, dorme, relogio, escreve)
        _anota(arquivo, str(relogio()))
        escreve("O programa está contando as linhas das tabelas na nuvem.")
        try:
            with avisa_enquanto_espera("a contagem das tabelas na nuvem", LIMITE_DA_CONTAGEM_S + FOLGA_DA_CONTAGEM_S, escreve,
                                       duracao="contagem") as medida:
                r = roda(["aws", "lambda", "invoke", "--profile", perfil, "--region", regiao, "--function-name", FUNCAO_MIGRACAO,
                          "--cli-binary-format", "raw-in-base64-out",
                          "--cli-read-timeout", str(LIMITE_DA_CONTAGEM_S + FOLGA_DA_CONTAGEM_S),
                          "--payload", json.dumps({"op": "estado"}), "/dev/stdout"])
                medida["vale"] = r.returncode == 0 and "errorMessage" not in (r.stdout or "")
        except KeyboardInterrupt:
            raise InterrompidaNaContagem from None
        if r.returncode == 0 or "TooManyRequestsException" in (r.stderr or ""):
            _anota(arquivo, "")   # a função respondeu, ou recusou sem começar
    erro_da_funcao = " ".join(str(d.get("errorMessage")) for d in documentos_json(r.stdout)
                              if isinstance(d, dict) and d.get("errorMessage"))
    if "timed out" in erro_da_funcao or "Read timeout" in (r.stderr or ""):
        raise Falha(f"A contagem das tabelas não terminou no limite de {LIMITE_DA_CONTAGEM_S} s da função {FUNCAO_MIGRACAO}. O "
                    "programa parou e não chamou outra. Confira se o banco está lento antes de rodar de novo.")
    if r.returncode != 0:
        raise Falha(f"A função {FUNCAO_MIGRACAO} não respondeu à operação estado, e o programa não chamou de novo: "
                    f"{sem_segredo(r.stderr)[:300]}")
    resposta = next((d for d in documentos_json(r.stdout) if isinstance(d, dict) and "ok" in d), None)
    if not (resposta and resposta.get("ok") is True):
        raise Falha(f"A operação estado da função {FUNCAO_MIGRACAO} voltou sem ok.")
    resultado = resposta.get("resultado") or {}
    linhas = resultado.get("linhas") or {}
    return {"versao": resultado.get("versao"), "linhas": {t: linhas.get(t, linhas.get(NOME_ANTIGO.get(t))) for t in TABELAS}}


def le_eventos(desde_ms, perfil, regiao, roda):
    """As linhas do registro do leitor desde um instante: começo e fim de rodada, resumos e estouro de tempo."""
    r = roda(["aws", "logs", "filter-log-events", "--profile", perfil, "--region", regiao,
              "--log-group-name", GRUPO_DO_LEITOR, "--start-time", str(int(desde_ms)), "--filter-pattern", FILTRO,
              "--query", "events[].[timestamp,message]", "--output", "json"])
    if r.returncode != 0:
        raise Falha(f"O registro da função {FUNCAO_LEITOR} não pôde ser lido: {sem_segredo(r.stderr)[:300]}")
    try:
        dados = json.loads(r.stdout or "[]") or []
    except json.JSONDecodeError as e:
        raise Falha(f"O registro da função {FUNCAO_LEITOR} não veio em JSON.") from e
    return [(int(ts), str(mensagem)) for ts, mensagem in dados]


def acha_rodada(eventos, depois_ms, pedido=None):
    """A primeira rodada do leitor que começou depois do instante dado, ou None quando nenhuma começou ainda. Com o
    pedido (o RequestId), só a rodada dele serve."""
    eventos = sorted(eventos, key=lambda e: e[0])
    comeco = next(((ts, m.group(1)) for ts, texto in eventos
                   if ts >= depois_ms and (m := _START.match(texto.strip())) and pedido in (None, m.group(1))), None)
    if comeco is None:
        return None
    ts0, pedido = comeco
    rodada = {"pedido": pedido, "inicio_ms": ts0, "terminou": False, "duracao_ms": None, "resumos": [],
              "estourou": False}
    for ts, texto in eventos:
        texto = texto.strip()
        if ts < ts0:
            continue
        fim = _REPORT.match(texto)
        if fim and fim.group(1) == pedido:
            rodada["terminou"], rodada["duracao_ms"] = True, float(fim.group(2))
            break
        if "Task timed out" in texto and pedido in texto:
            rodada["estourou"] = True
        elif texto.startswith("{"):
            try:
                linha = json.loads(texto)
            except json.JSONDecodeError:
                continue
            if isinstance(linha, dict) and linha.get("laco"):
                rodada["resumos"].append(linha)
    return rodada


def laco_pausado(perfil, regiao, roda):
    """Verdadeiro só quando o relógio do leitor está DISABLED neste momento. Qualquer outra resposta (ligado, comando
    que falha, saída que não é JSON, estado que não é texto) devolve falso, e a conferência espera a rodada como antes:
    erro de leitura nunca pula a espera."""
    try:
        r = roda(["aws", "scheduler", "get-schedule", "--profile", perfil, "--region", regiao,
                  "--name", FUNCAO_LEITOR, "--query", "State", "--output", "json"])
        return r.returncode == 0 and json.loads(r.stdout or "null") == "DISABLED"
    except Exception:  # noqa: BLE001 - qualquer falha de leitura vale como "não está pausado"
        return False


def motivo_para_nao_chamar(depois_ms, arquivos, perfil, regiao, roda, agora_s):
    """Por que a rodada do leitor não pode ser chamada agora, ou None com o espaço livre. Quem prevê as rodadas é o
    porteiro, com os relógios ligados e o registro de cada função.

    Duas rodadas do leitor ao mesmo tempo não perdem compra (o cursor velho só faz ler de novo), mas dobram os pedidos ao
    Portal, que responde 429 em rajada, e repetem o aviso de compra aberta. E a rodada a mais grava a hora dela na vez do
    Portal: até a rodada seguinte do relógio, o leitor lento calcula errado quando se afastar. A recusa dobra a pausa dele,
    que não cai sozinha."""
    if acha_rodada(le_eventos(depois_ms, perfil, regiao, roda), depois_ms):
        return "ela já começou depois da publicação"
    if caminho.muda_o_relogio(arquivos):
        return "a PR pode mudar o relógio dele ou a permissão do relógio, e só a rodada do relógio prova os dois"
    relogios = [r for r in porteiro.relogios_ligados(perfil, regiao, roda)
                if r["nome"] in (FUNCAO_LEITOR, LEITOR_LENTO)]
    leitor = next((r for r in relogios if r["nome"] == FUNCAO_LEITOR), None)
    if leitor is None:
        return "o relógio dele não está ligado"
    if leitor["funcao"] != FUNCAO_LEITOR:
        raise Falha(f"O relógio {FUNCAO_LEITOR} está ligado, mas não chama a função do leitor (ele chama "
                    f"{leitor['funcao'] or 'outra coisa'}). O leitor do Portal vai parar.")
    observado = dict(zip((r["nome"] for r in relogios), porteiro._juntas(
        lambda r: porteiro.le_rodadas(r["funcao"], agora_s - porteiro.olha_para_tras_s(r), perfil, regiao, roda), relogios)))
    rodadas, maior = observado[FUNCAO_LEITOR]
    if not rodadas or maior is None:
        return "o registro dele não mostra nenhuma rodada recente"
    dura = max(FOLGA_ATE_O_RELOGIO_S, maior * porteiro.FOLGA_DA_DURACAO)
    periodo = porteiro.periodo_s(leitor["expressao"])
    if not periodo:
        return "o relógio dele não tem intervalo fixo"
    proxima = porteiro.inicios_previstos(leitor["expressao"], leitor["fuso"], rodadas[-1]["inicio_s"], agora_s,
                                         agora_s + periodo)[0]
    for r in relogios:
        ate = max(dura, proxima - agora_s + FOLGA_DO_LEITOR_LENTO_S) if r["nome"] == LEITOR_LENTO else dura
        if porteiro.bloqueios([r], observado, agora_s, 0, ate):
            return f"o relógio {r['nome']} tem uma rodada em andamento ou perto demais"
    return None


def chama_o_leitor(perfil, regiao, roda, escreve):
    """Chama uma rodada do leitor e espera a resposta. Devolve o RequestId dela, ou None quando a chamada falhou ou não disse
    qual foi. A rodada que terminou com erro também tem RequestId, e quem a reprova é a conferência."""
    r = roda(["aws", "lambda", "invoke", "--profile", perfil, "--region", regiao, "--function-name", FUNCAO_LEITOR,
              "--cli-binary-format", "raw-in-base64-out",
              "--cli-read-timeout", str(LIMITE_DA_RODADA_MS // 1000 + FOLGA_DA_CONTAGEM_S),
              "--log-type", "Tail", "--payload", "{}", "/dev/stdout"])
    if r.returncode != 0:
        escreve(f"A chamada do leitor {FUNCAO_LEITOR} falhou, e o programa espera a rodada do relógio, como antes: "
                f"{sem_segredo(r.stderr)[:200] or 'sem mensagem'}")
        return None
    cauda = next((d["LogResult"] for d in documentos_json(r.stdout) if isinstance(d, dict) and d.get("LogResult")), "")
    try:
        linhas = base64.b64decode(cauda).decode("utf-8", "replace").splitlines()
    except ValueError:
        linhas = []
    pedido = next((m.group(1) for linha in reversed(linhas) if (m := _REPORT.match(linha.strip()))), None)
    if pedido is None:
        escreve("A chamada do leitor respondeu sem dizer qual foi a rodada, e o programa confere a primeira rodada depois da "
                "publicação, como antes.")
    return pedido


def rodada_para_conferir(depois_ms, arquivos, perfil, a, roda, agora, dorme, escreve, relogio, andamento):
    """A rodada do leitor que a conferência lê: a que já começou depois da publicação, a que o programa chama, ou a do
    relógio quando não dá para chamar."""
    pedido, motivo = None, None
    try:
        motivo = motivo_para_nao_chamar(depois_ms, arquivos, perfil, a.regiao, roda, relogio())
        if motivo is None:
            escreve(f"O relógio do leitor segue ligado e chama a função {FUNCAO_LEITOR}.")
            escreve(f"O programa chama agora uma rodada do leitor {FUNCAO_LEITOR}, em vez de esperar a do relógio.")
            andamento["chamou_o_leitor"] = True
            with avisa_enquanto_espera("a rodada do leitor do Portal que o programa chamou", LIMITE_DA_RODADA_MS // 1000, escreve):
                pedido = chama_o_leitor(perfil, a.regiao, roda, escreve)
            andamento["chamou_o_leitor"] = False
    except porteiro.Travado as e:
        motivo = str(e).rstrip(".")
    if motivo:
        escreve(f"O programa não chama a rodada do leitor e espera a do relógio, porque {motivo}.")
    o_que = ("o registro da rodada que o programa chamou" if pedido
             else "a rodada do leitor do Portal, que começa a cada 15 minutos, terminar")
    with avisa_enquanto_espera(o_que, a.teto_rodada, escreve):
        return espera_rodada(depois_ms, perfil, a.regiao, a.teto_rodada,
                             INTERVALO_DA_RODADA_CHAMADA_S if pedido else a.intervalo, roda, agora, dorme, escreve, pedido)


def espera_rodada(depois_ms, perfil, regiao, teto, intervalo, roda, agora, dorme, escreve, pedido=None):
    inicio = agora()
    avisou = False
    while True:
        rodada = acha_rodada(le_eventos(depois_ms, perfil, regiao, roda), depois_ms, pedido)
        if rodada and not avisou and not pedido:
            escreve("A primeira rodada do leitor depois da publicação começou, e o programa espera ela terminar.")
            avisou = True
        if rodada and rodada["terminou"]:
            return rodada
        if agora() - inicio >= teto:
            raise Falha(f"A rodada do leitor depois da publicação não terminou em {int(teto)} s.")
        dorme(intervalo)


def conta_da_rodada(rodada):
    """O que a rodada gravou, somado dos resumos: compras, contratos e marcas."""
    conta = {"compras": 0, "contratos": 0, "marcas": 0}
    for r in rodada["resumos"]:
        if r.get("lista") == "contrato":
            conta["contratos"] += int(r.get("publicacoes") or 0)
        elif "rota" in r:
            releitura = r.get("releitura") if isinstance(r.get("releitura"), dict) else {}
            conta["compras"] += int(r.get("publicacoes") or 0) + int(releitura.get("publicacoes") or 0)
        if isinstance(r.get("marca"), dict):
            conta["marcas"] += int(r["marca"].get("gravadas") or 0)
    return conta


def confere_rodada(rodada):
    """A lista dos problemas da rodada, em frases. Lista vazia quer dizer rodada boa."""
    problemas = []
    duracao = rodada.get("duracao_ms") or 0
    if rodada.get("estourou") or duracao >= LIMITE_DA_RODADA_MS:
        problemas.append(f"A rodada levou {duracao / 1000:.0f} s e passou do limite de {LIMITE_DA_RODADA_MS // 1000} s.")
    if not rodada["resumos"]:
        problemas.append("A rodada não escreveu nenhuma linha de resumo no registro.")
    falhas, erros, marca = 0, [], None
    for r in rodada["resumos"]:
        if isinstance(r.get("marca"), dict):
            marca = r["marca"]
        releitura = r.get("releitura") if isinstance(r.get("releitura"), dict) else None
        for pedaco in (r, releitura):
            if pedaco:
                falhas += int(pedaco.get("falhas") or 0)
                if pedaco.get("erro"):
                    erros.append(str(pedaco["erro"]))
        erros.extend(str(e) for e in (r.get("erros") or []))
    if falhas:
        problemas.append(f"A rodada teve {falhas} falhas de leitura ou de gravação.")
    if erros:
        problemas.append(f"A rodada trouxe erro no resumo: {sem_segredo(erros[-1])[:200]}")
    if marca is None:
        problemas.append("O resumo da rodada não trouxe o campo marca.")
    elif int(marca.get("lotes_com_falha") or 0) or marca.get("erro"):
        problemas.append(f"A marca falhou em {int(marca.get('lotes_com_falha') or 0)} lotes, com "
                         f"{int(marca.get('publicacoes_sem_marca') or 0)} publicações sem marca. O último erro foi: "
                         f"{sem_segredo(marca.get('erro'))[:200]}")
    return problemas


def compara_tabelas(antes, depois):
    """As frases do antes e do depois de cada tabela, e a lista das tabelas que encolheram e não podiam."""
    frases, encolheram = [], []
    for tabela in TABELAS:
        a, d = antes["linhas"].get(tabela), depois["linhas"].get(tabela)
        if a is None and d is None:
            continue
        frases.append(f"A tabela {tabela} tinha {'nenhuma linha (ainda não existia)' if a is None else f'{a} linhas'} "
                      f"antes e tem {d} depois.")
        if tabela in NAO_ENCOLHEM and a is not None and d is not None and d < a:
            encolheram.append(tabela)
    return frases, encolheram


# ---------------------------------------------------------------- o comando


def le_opcoes(argv):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("pr")
    p.add_argument("--repo", default=REPO)
    p.add_argument("--sem-merge", action="store_true", help="recusa fazer o merge: a PR precisa já ter entrado")
    p.add_argument("--perfil", default=PERFIL_PADRAO)
    p.add_argument("--regiao", default="us-east-1")
    p.add_argument("--teto-ci", type=float, default=1800)
    p.add_argument("--teto-publicacao", type=float, default=None,
                   help="segundos de espera da publicação (padrão: o timeout-minutes do workflow mais 300 s)")
    p.add_argument("--teto-rodada", type=float, default=1800)
    p.add_argument("--intervalo", type=float, default=20)
    p.add_argument("--destruicoes-esperadas", type=int, default=0)
    p.add_argument("--sem-porteiro", action="store_true",
                   help="faz o merge sem conferir os leitores do Portal: a janela fica por conta de quem roda")
    p.add_argument("--teto-porteiro", type=float, default=900)
    p.add_argument("--espera-o-leitor", action="store_true",
                   help="espera a rodada do leitor mesmo na PR que não entra no caminho dele")
    a = p.parse_args(argv)
    if a.teto_publicacao is None:
        a.teto_publicacao = teto_da_publicacao()
    return a


def publica(argv=None, roda=roda_de_verdade, agora=time.monotonic, dorme=time.sleep, escreve=None, relogio=time.time):
    """O programa inteiro. Devolve o código de saída. O agora mede intervalos, e o relogio são os segundos desde
    1970, que o porteiro compara com a hora das linhas do registro dos leitores. Sem o escreve, o que sai na tela também
    vai para o arquivo da rodada."""
    argv = sys.argv[1:] if argv is None else list(argv)
    a = le_opcoes(argv)
    comando = shlex.join(["python3", str(Path(__file__).resolve()), *argv])
    registro = Registro(a.pr) if escreve is None else None
    if registro:
        escreve = registro.escreve
        registro.so_no_arquivo(f"Rodada de {datetime.now():%d/%m/%Y}, processo {os.getpid()}, comando: {comando}")
        if registro.caminho:
            escreve(f"O que aparecer aqui também fica gravado em {registro.caminho}")
    andamento, saida = {"fase": "comeco"}, None
    try:
        saida = _publica(a, roda, agora, dorme, escreve, relogio, andamento)
    except KeyboardInterrupt as e:
        escreve(frase_da_interrupcao(a.pr, andamento, isinstance(e, InterrompidaNaContagem), comando))
        saida = INTERROMPIDO
    except Exception:
        if registro:
            registro.so_no_arquivo(traceback.format_exc())
        raise
    finally:
        if registro:
            registro.so_no_arquivo("O programa caiu com o erro acima." if saida is None
                                   else f"O programa terminou com a saída {saida}.")
            registro.fecha()
    return saida


def _publica(a, roda, agora, dorme, escreve, relogio, andamento):
    """Os passos 0 a 7. O andamento guarda a fase, para o Ctrl+C dizer o que ficou na nuvem."""
    try:
        itens = le_itens_da_pr(a.pr, a.repo, roda)
        confere_os_itens(itens, roda, escreve)
    except Falha as e:
        escreve(f"A publicação não começou. {e}")
        return FALHOU
    link = None
    comeco, tempos, fez_o_merge = agora(), {"ci": 0.0, "porteiro": 0.0}, False
    try:
        perfil = perfil_que_responde(a.perfil, a.regiao, roda, escreve)
        nuvem = perfil is not None
        antes = None
        if nuvem:
            antes = le_estado(perfil, a.regiao, roda, dorme, relogio, escreve)
        else:
            escreve(f"O perfil {a.perfil} da AWS não respondeu. O programa faz a parte do GitHub e para antes da "
                    "conferência na nuvem.")

        pr = le_pr(a.pr, a.repo, roda)
        if pr.get("state") == "MERGED":
            escreve(f"A PR {a.pr} já entrou na linha principal, e o merge foi pulado.")
        elif a.sem_merge:
            raise Falha(f"O --sem-merge pede uma PR que já entrou, e a PR {a.pr} está em {pr.get('state')}.")
        elif pr.get("state") != "OPEN":
            raise Falha(f"A PR {a.pr} está em {pr.get('state')}, e só PR aberta ou já fundida pode ser publicada.")
        elif pr.get("isDraft"):
            raise Falha(f"A PR {a.pr} está em rascunho. Tire do rascunho com gh pr ready {a.pr} e rode de novo.")
        else:
            espera_os_leitores, caminho_do_porteiro = porteiro.muda_o_formato_do_banco(pr.get("files"))
            if not nuvem and not a.sem_porteiro and espera_os_leitores:
                escreve(caminho_do_porteiro)
                raise Falha("O porteiro precisa ler os relógios e o registro dos leitores do Portal, e nenhum perfil "
                            "da AWS respondeu. O merge não saiu. Confira o perfil com aws sts get-caller-identity "
                            f"--profile {PERFIL_PADRAO} e rode de novo.")
            com_imagem = porteiro.muda_a_imagem_das_fontes(
                [f.get("path") for f in pr.get("files") or [] if isinstance(f, dict)])
            antes_da_ci = agora()
            andamento["fase"] = "ci"

            def antes_do_merge():
                tempos["ci"] = agora() - antes_da_ci
                andamento["fase"] = "comeco"
                libera_o_merge()
                andamento["fase"] = "merge"

            def libera_o_merge():
                if a.sem_porteiro:
                    escreve("O porteiro foi dispensado pelo --sem-porteiro: a janela entre as leituras do Portal fica "
                            "por conta de quem rodou o comando.")
                    return
                escreve(caminho_do_porteiro)
                if not espera_os_leitores:
                    return
                fim = porteiro.FIM_CRITICO_COM_IMAGEM_S if com_imagem else porteiro.FIM_CRITICO_S
                if com_imagem:
                    escreve("A PR mexe em arquivo que entra na imagem das fontes. A publicação monta a imagem, e o "
                            f"porteiro conta o trecho da troca do código até {fim} s depois do merge.")
                try:
                    with avisa_enquanto_espera("o porteiro liberar o merge, entre as rodadas dos leitores do Portal",
                                               a.teto_porteiro, escreve):
                        tempos["porteiro"] = porteiro.espera_caminho_livre(perfil, a.regiao, a.repo, fim, a.teto_porteiro,
                                                                           roda, relogio, dorme, escreve)
                except porteiro.Travado as e:
                    raise Falha(str(e)) from e

            pr = faz_o_merge(a.pr, a.repo, a.teto_ci, a.intervalo, roda, dorme, escreve, antes_do_merge)
            fez_o_merge = True
            escreve(f"A PR {a.pr} entrou na linha principal por squash merge.")
        commit = (pr.get("mergeCommit") or {}).get("oid")
        if not commit:
            raise Falha(f"O GitHub não informou o commit da PR {a.pr} na linha principal.")

        andamento["fase"] = "publicacao"
        # Só a publicação esperada desde o merge vira a estimativa da próxima: a retomada pega a rodada no meio.
        with avisa_enquanto_espera("a publicação no GitHub terminar", a.teto_publicacao, escreve,
                                   duracao="publicacao" if fez_o_merge else None) as medida:
            rodada = espera_publicacao(commit, a.repo, a.teto_publicacao, min(a.intervalo, INTERVALO_DA_PUBLICACAO_S),
                                       roda, agora, dorme, escreve)
            medida["vale"] = rodada.get("conclusion") == "success"
        link = rodada.get("url")
        if rodada.get("conclusion") != "success":
            raise Falha(f"A publicação do commit {commit[:7]} terminou em {rodada.get('conclusion')}.")
        andamento["fase"] = "no_ar"
        if fez_o_merge:
            escreve(f"O código novo está no ar: do comando ao fim da publicação foram {agora() - comeco:.0f} s, dos "
                    f"quais {tempos['ci']:.0f} s de espera da CI e {tempos['porteiro']:.0f} s de espera do porteiro.")
        with avisa_enquanto_espera("o log da publicação ficar pronto no GitHub", TENTATIVAS_DO_LOG * ESPERA_DO_LOG_S, escreve):
            plano = le_plano(rodada.get("databaseId"), a.repo, roda, dorme)
        if plano["sem_mudanca"]:
            escreve("O Terraform não achou nada para mudar.")
        else:
            escreve(f"O Terraform criou {plano['cria']} recursos, mudou {plano['muda']} e destruiu {plano['destroi']}.")
        if plano["destroi"] > a.destruicoes_esperadas:
            raise Falha(f"A publicação destruiu {plano['destroi']} recursos, e o esperado era "
                        f"{a.destruicoes_esperadas}.")

        if not nuvem:
            escreve(f"A publicação do commit {commit[:7]} terminou verde: {link}")
            escreve("A conferência na nuvem ficou sem fazer: a rodada do leitor e as contagens das tabelas não foram "
                    f"lidas. O perfil {PERFIL_PADRAO} lê a chave no Keychain do Mac (item aws-agentes) e não pede "
                    f"login. Confira com aws sts get-caller-identity --profile {PERFIL_PADRAO} e rode de novo com "
                    f"python3 scripts/publica.py {a.pr} --sem-merge.")
            if itens:
                escreve("O item do checklist fica aberto no quadro, porque a conferência na nuvem não foi feita. Ele "
                        "fecha na rodada com --sem-merge que passar.")
            return SEM_NUVEM

        if a.espera_o_leitor:
            espera_o_leitor = True
            escreve(f"A conferência espera a rodada do leitor {FUNCAO_LEITOR}, porque o --espera-o-leitor pediu.")
        else:
            # A lista de arquivos é a da PR já fundida: a leitura feita depois do merge, ou a única, na PR que já
            # tinha entrado.
            espera_o_leitor, caminho_tomado = caminho.mexe_no_leitor(pr.get("files"), commit, RAIZ, roda)
            escreve(caminho_tomado)
            if espera_o_leitor and laco_pausado(perfil, a.regiao, roda):
                espera_o_leitor = False
                escreve(f"A conferência não espera a rodada do leitor {FUNCAO_LEITOR}: o relógio dele está DISABLED, "
                        "pausado de propósito. A conferência da primeira rodada fica para a publicação que religa.")
        do_leitor, problemas = None, []
        if espera_o_leitor:
            do_leitor = rodada_para_conferir(ms_de(rodada["updatedAt"]), pr.get("files"), perfil, a, roda, agora, dorme, escreve,
                                             relogio, andamento)
            problemas = confere_rodada(do_leitor)
        depois = le_estado(perfil, a.regiao, roda, dorme, relogio, escreve)
        frases, encolheram = compara_tabelas(antes, depois)
        for frase in frases:
            escreve(frase)
        problemas.extend(f"A tabela {t} perdeu linhas depois da publicação." for t in encolheram)
        if problemas:
            raise Falha(" ".join(problemas))
        if do_leitor:
            conta = conta_da_rodada(do_leitor)
            escreve(f"A primeira rodada do leitor depois da publicação terminou em "
                    f"{do_leitor['duracao_ms'] / 1000:.0f} s, sem falha e sem erro na marca. Ela gravou "
                    f"{conta['compras']} compras, {conta['contratos']} contratos e {conta['marcas']} marcas.")
        escreve(f"O banco está na versão {depois['versao']}. A publicação do commit {commit[:7]} foi conferida: {link}")
        fecha_os_itens(itens, roda, escreve)
        return CERTO
    except Falha as e:
        escreve(f"A publicação não foi dada por boa. {e}")
        if itens:
            escreve("Nenhum item do checklist foi fechado no quadro, porque a publicação não foi dada por boa.")
        if link:
            escreve(f"A rodada de publicação é {link}.")
        escreve(COMO_DESLIGAR)
        return FALHOU


if __name__ == "__main__":
    fora = recusa_fora_da_fila(sys.argv[1:])
    sys.exit(publica() if fora is None else fora)
