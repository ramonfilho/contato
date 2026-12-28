"""A função só do redator (decisão "onde a escrita roda", 27/12/2026): recebe o pedido da página da compra, escreve e grava cada parte assim que ela fica pronta.

Entrada: {"op": "redator.escrever", usuario_id, processo_id, documento_id, tipo}, da tela, sem esperar a resposta (contrato C7). {"op": "redator.pronto"} confere o banco e diz a
versão da chave que esta função lê, e com "chamar": true faz uma chamada mínima em cada modelo. {"op": "redator.continuar"} chama de novo todo documento parado, e é o comando da troca da
chave que pede. {"op": "redator.sem_credito", motivo} manda o e-mail do crédito acabado, quando quem percebeu foi a tela. {"op": "redator.preparar", usuario_id, processo_id} sai da tela
quando o pedido abre: faz a pesquisa do objeto, que a página "Complete o pedido" mostra, e confere os preços que faltam (contato/preparo_do_pedido.py).
O que acontece:
1- pega a vez de escrever o documento (documentos_do_processo.pegar_a_vez). Outra rodada viva com a vez, e esta sai sem gastar nada. A rodada que morreu perde a vez em 90 segundos;
2- lê a compra, as partes já prontas e a compra que serve de modelo, e chama contato/redator.py, que escreve só o que falta. O estudo decide a ficha da compra e a guarda na
   hora (contato/ficha_guardada.py), e a etapa seguinte dele, o termo, o edital e a minuta leem a mesma, já com o que a pessoa corrigiu;
3- cada parte vai ao banco na hora, e cada chamada ao modelo vira uma linha em chamada_de_ia, com o custo, que a tela Custo de IA lê. A que falhou também. As gravações de
   um documento saem uma de cada vez, porque o banco aceita 10 conexões ao todo e as telas usam as mesmas;
4- o serviço do modelo caiu: a chamada espera e tenta de novo sozinha (2 a 30 segundos, redator.Redacao.perguntar). O tempo acabou com ele ainda caído: a rodada chama a
   etapa seguinte, que continua da parte em que parou, e termina com erro, para o aviso sair;
5- o documento não coube nos 15 minutos com o serviço no ar: a rodada chama a etapa seguinte e termina sem erro. São no máximo ETAPAS, e não existe fila de pedidos;
6- no fim, a parte que a pessoa mandou escrever de novo no meio da rodada é escrita antes de a vez ser solta;
7- a conta da chave ficou sem crédito: a chamada relê o cofre e segue com a chave nova, se ela já estiver lá. Se não estiver, o e-mail sai na hora e a rodada acaba. As partes prontas
   ficam no banco, e o documento continua da parte em que parou quando a chave nova entrar;
8- a mesma falha se repete: a página espera cada vez mais para chamar de novo (documentos_do_processo.retomar), e na terceira chamada sem nenhuma parte nova sai um e-mail para a
   equipe, um por documento e por dia. A página nunca pede nada à pessoa.
9- a chamada que gasta e volta vazia ou com erro conta para o teto do dia, 6 por documento. No teto a escrita para, a equipe recebe um e-mail, e a página diz que continua amanhã.
Saída: {"ok": true, "situacao": pronto, continua, teto_do_dia, outra_rodada_escreve, ninguem_espera, sem_credito ou desligado}. Quem chama não lê: a tela lê o banco.
Quem usa: a página do documento. Como se prova: tests/test_redator_na_nuvem.py, com um modelo de mentira que falha, demora e corta no meio.
A chave do modelo vem de um parâmetro cifrado do cofre, cujo nome está no ambiente. Ela não entra em log, em erro nem em resposta.
"""
from __future__ import annotations

import contextlib
import json
import os
import threading
import time
import urllib.request
import uuid
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timezone
from typing import Any

import anthropic
import httpx2

from carga_mapa import rodada
from contato import db, edital, ficha_guardada, gasto_da_chave, jornada_de_trabalho, lei_da_compra, modelo, nuvem, preparo_do_pedido, redator, redator_leitura_forte, redator_palavras, regras_do_edital, valor_preliminar, vetor_de_sentido
from contato.porta_do_cpf import para_o_log, texto_sem_cpf

FUNCAO_BANCO, PARAMETRO_DA_CHAVE = "CONTATO_REDATOR_FUNCAO_BANCO", "CONTATO_REDATOR_PARAMETRO_DA_CHAVE"
FUNCAO_DE_FORA, LIGADO = "CONTATO_REDATOR_FUNCAO_EDITAL_DE_FORA", "CONTATO_REDATOR_LIGADO"
TOPICO_DO_ALERTA = "CONTATO_TOPICO_DO_ALERTA"                # o aviso de que o crédito da chave está acabando (contato/gasto_da_chave.py)
VALIDADE_DA_VEZ_S, RENOVA_A_CADA_S, ESPIA_A_CADA_S = 90, 25, 10
ESPIA_O_PREPARO_A_CADA_S = 3.0
ESPERA_A_PAGINA_S = 30.0         # quanto a página da compra, aberta, tem para escolher o modelo antes de esta função tentar
TEMPO_DA_CHAMADA_S = 300        # a chamada mais longa medida no ensaio levou perto de 60 s
SILENCIO_S = 60                 # sem nenhum pedaço por esse tempo, a conexão morreu: o serviço manda sinal enquanto pensa
PARA_FECHAR_S = 30              # soltar a vez e chamar a etapa seguinte
LEITURA_FORTE = "CONTATO_REDATOR_LEITURA_FORTE"         # "1" liga a leitura forte do documento pronto (contato/redator_leitura_forte.py). Nasce desligada, porque custa dinheiro por compra
LIMITES = {redator_leitura_forte.TAREFA: redator_leitura_forte.SEGUNDOS_DA_LEITURA}          # a chamada que tem outro caminho não espera os 5 minutos
MINIMO_PARA_CHAMAR_S = 180      # com menos do que isso, a chamada nova fica para a etapa seguinte: 90 s de resposta, o silêncio e o fecho
MAXIMO_DE_SAIDA = 64_000
PAIS_DO_MODELO, AUMENTO_DO_PAIS = "us", 1.1        # o texto da compra é processado só nos Estados Unidos, e a Anthropic cobra 10% a mais por isso
EDITAIS_PARECIDOS, TEMPO_DOS_EDITAIS_S, PAUSA_DO_PORTAL_S = 4, 45.0, 3.0          # o que a consulta à lei lê de outros órgãos (contato/leis_procura.py), sem ninguém esperando
ESPERA_DO_VALOR_S = 240         # quanto o estudo espera pelos preços que ainda se conferem ao lado dele
ETAPAS = 6                      # 90 minutos no total
PASSADAS = 5
VOLTAS_ATE_O_AVISO = 3          # a página já chamou três vezes seguidas e nenhuma parte ficou pronta: uns 15 minutos
VAZIAS_SEGUIDAS = 3             # a mesma pergunta, quando o modelo termina sem dizer nada
ESPERA_DA_PESQUISA_S = 60       # quanto a pesquisa do objeto insiste com o serviço do modelo fora do ar. Depois disso o estudo segue sem ela
O_PORTAL_RECUSOU = ("portal_recusou", "portal_falhou", "sem_tempo")       # contato/entrega_do_edital_de_fora.py, PASSAGEIRAS
NOMES = {**{tipo: nomes[:2] for tipo, nomes in redator.NOMES.items()}, **edital.NOMES}        # o edital e a minuta são montados por regra, e o modelo só lê o termo (contato/edital.py)
TENTATIVAS_DO_BANCO = 6
TIPOS = {**{t: "redacao" for t in ("redacao_decide", "redacao_escreve", "redacao_escreve_leve", "redacao_corrige", "redacao_completa", "redacao_pesquisa")}, "redacao_le": "conferencia", "redacao_le_o_fim": "conferencia", redator_leitura_forte.TAREFA: "conferencia", **dict.fromkeys(lei_da_compra.DAS_TAREFAS, "conferencia"), "edital_le": "conferencia", "edital_regras": "conferencia", "edital_regras_de_novo": "conferencia"}


OPERACOES = ("redator.escrever", "redator.preparar", "redator.pronto", "redator.continuar", "redator.sem_credito")


SemTempo = redator.SemTempo


class SemChave(Exception):
    """A chave não paga mais nada: a conta ficou sem crédito, ou a chave foi recusada. Só outra chave resolve, e o documento espera por ela."""


class RespostaVazia(Exception):
    """O modelo terminou sem dizer nada, VAZIAS_SEGUIDAS vezes na mesma pergunta. A etapa seguinte pergunta de novo: vazio nunca vale como "está tudo certo"."""


class TetoDoDia(Exception):
    """O documento já perdeu hoje todas as chamadas que podia perder. A escrita para sem gastar mais nada, e continua no dia seguinte."""


class DocumentoParou(RuntimeError):
    """O documento parou no meio. Vira erro da função, que é o que o alarme conta."""


def anotar(**campos: Any) -> None:
    print(json.dumps(campos, ensure_ascii=False), flush=True)


class Banco:
    """As operações da função do banco, em nome de quem mandou escrever. Banco ocupado ou fora do ar: tenta de novo com espera que cresce. As 8 partes escritas ao mesmo
    tempo gravam uma de cada vez: cada operação ocupa uma das 10 conexões do usuário do banco (compras_migracao.TETO_DE_CONEXOES), e as telas usam as mesmas."""

    def __init__(self, funcao: str, *, invocar: Callable[[str, dict], Any] = nuvem.invocar, dormir: Callable[[float], None] = time.sleep):
        self.funcao, self.invocar, self.dormir, self.uma_por_vez = funcao, invocar, dormir, threading.Lock()

    def outra_entrada(self) -> Banco:
        """Para a renovação da vez, que não pode esperar as gravações."""
        return Banco(self.funcao, invocar=self.invocar, dormir=self.dormir)

    def op(self, op: str, *, aceita_recusa: bool = False, **campos: Any) -> Any:
        """A regra que recusa ({"recusado": a frase}) dá a mesma resposta na vez seguinte: a rodada para na primeira, em vez de pagar o mesmo texto outra vez."""
        motivo, espera = "", 1.0
        for vez in range(TENTATIVAS_DO_BANCO):
            if vez:
                self.dormir(espera)
                espera = min(espera * 2, 16.0)
            try:
                with self.uma_por_vez:
                    dados = self.invocar(self.funcao, {"op": op, **campos})
            except nuvem.NuvemErro as erro:
                motivo = str(erro)
                continue
            if isinstance(dados, dict) and dados.get("ok") is True:
                r = dados.get("resultado")
                if isinstance(r, dict) and r.get("parar") is True:
                    raise redator.Parar(op)
                if isinstance(r, dict) and r.get("recusado") and not aceita_recusa:
                    raise DocumentoParou(f"{op}: o banco recusou: {para_o_log(r['recusado'])[:200]}")
                return r
            motivo = str(dados.get("erro") if isinstance(dados, dict) else dados)
            if motivo.startswith(("EventoInvalido", "PedidoInvalido", "AcessoNegado", "EntradaInvalida")):
                break
        raise DocumentoParou(f"{op}: {para_o_log(motivo)[:300]}")


class _Registro:
    """A linha de custo de cada chamada, pelo ponto único (carga_mapa/rodada.py). O passo é o tipo do documento. A que não entrou espera na memória e vai com a seguinte."""

    def __init__(self, banco: Banco, *, passo: str, documento: str | None):
        self.banco, self.passo, self.documento = banco, passo, documento

    def gravar(self) -> None:
        rodada.gravar_chamadas(lambda evento: self.banco.op(evento["op"], linhas=evento["linhas"]), self.passo, self.documento)


class EscritorDaChavePaga:
    """Uma chamada ao modelo, recebida em pedaços, com o texto que se repete guardado pelo serviço por 5 minutos. O que passa sozinho vira ServicoForaDoAr."""

    def __init__(self, abrir: Callable[[], anthropic.Anthropic], registro: _Registro, resta: Callable[[], float], falhas_que_restam: int = 6):
        self.restam, self.a_caminho, self.vaga = falhas_que_restam, 0, threading.Condition()
        self.abrir, self.cliente, self.registro, self.resta, self.trava = abrir, abrir(), registro, resta, threading.Lock()
        self.caido = ""              # o que a última resposta do serviço disse, quando foi falha. A chamada que dá certo apaga

    @contextmanager
    def _lugar(self) -> Iterator[None]:
        """As chamadas a caminho nunca são mais do que as que ainda podem se perder hoje (documentos_do_processo.TETO_DE_FALHAS). A que volta boa devolve o lugar, e por isso não conta."""
        with self.vaga:
            self.vaga.wait_for(lambda: self.restam <= 0 or self.a_caminho < self.restam)
            if self.restam <= 0:
                raise TetoDoDia
            self.a_caminho += 1
        try:
            yield
        finally:
            with self.vaga:
                self.a_caminho -= 1
                self.vaga.notify_all()

    def escrever(self, sistema: str, entrada: str, *, tarefa: str) -> redator.Resposta:
        vazias = 0
        while vazias < VAZIAS_SEGUIDAS:
            cliente = self.cliente
            try:
                with self._lugar():
                    resposta = self._uma_chamada(cliente, sistema, entrada, tarefa)
                if resposta.texto.strip():
                    return resposta
                vazias += 1              # aqui, e não em quem perguntou: a conferência e a correção leriam o vazio como "nada a mudar"
            except SemChave:
                with self.trava:                     # as partes escritas ao mesmo tempo caem juntas, e só a primeira relê o cofre
                    if self.cliente is cliente:
                        nova = self.abrir()
                        if nova.api_key == cliente.api_key:
                            raise
                        self.cliente = nova
        raise RespostaVazia(f"{tarefa}: o modelo devolveu {VAZIAS_SEGUIDAS} respostas vazias seguidas")

    def _uma_chamada(self, cliente: anthropic.Anthropic, sistema: str, entrada: str, tarefa: str) -> redator.Resposta:
        sobra = self.resta()
        if sobra < MINIMO_PARA_CHAMAR_S:
            raise SemTempo(f"restam {int(sobra)} segundos")
        # o limite só é conferido quando chega um pedaço, e o silêncio pode vir logo antes dele: os dois juntos ainda deixam o tempo de fechar
        limite, comecou, inicio = min(LIMITES.get(tarefa, TEMPO_DA_CHAMADA_S), sobra - SILENCIO_S - PARA_FECHAR_S), time.monotonic(), db.agora_iso()
        sistema, entrada = texto_sem_cpf(sistema), texto_sem_cpf(entrada)          # o que vem do banco já chega limpo. Aqui a regra vale para tudo o que sai para o modelo
        fluxo, (nome, esforco) = None, redator.modelo_da(tarefa)
        pensa = {"thinking": {"type": "adaptive"}} if nome == redator.MODELO else {}         # quem só lê fica com o padrão do modelo dele, que também pensa antes: a pesquisa do objeto foi medida assim, e roda fora da tela
        try:
            with cliente.messages.stream(
                    model=nome, inference_geo=PAIS_DO_MODELO, max_tokens=MAXIMO_DE_SAIDA, output_config={"effort": esforco}, **pensa,
                    system=[{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}], messages=[{"role": "user", "content": entrada}]) as fluxo:
                for _ in fluxo:
                    if time.monotonic() - comecou > limite:
                        raise redator.ServicoForaDoAr(f"a resposta passou de {int(limite)} segundos")
                mensagem = fluxo.get_final_message()
            if mensagem.stop_reason is None:         # a conexão fechou sem o fim da mensagem, e a biblioteca não reclama
                raise redator.ServicoForaDoAr("a resposta foi cortada no meio")
        except Exception as erro:
            traduzido = _traduzir(erro)
            if isinstance(traduzido, redator.ServicoForaDoAr):
                self.caido = str(traduzido)
            if isinstance(traduzido, SemChave):
                anotar(sem_chave=str(traduzido), tarefa=tarefa, documento=self.registro.documento)       # a chamada recusada não custou nada
            else:
                self._registrar(tarefa, inicio, _uso_ate_aqui(fluxo), f"{type(erro).__name__}: {traduzido}")
            raise traduzido from None                # sem a cadeia: o erro da biblioteca carrega o pedido inteiro
        self.caido, uso = "", modelo.uso_da_resposta(mensagem.usage)
        texto = "".join(b.text for b in mensagem.content if b.type == "text")
        if mensagem.stop_reason != "end_turn":
            self._registrar(tarefa, inicio, uso, f"parada {mensagem.stop_reason}")
            raise DocumentoParou(f"{tarefa}: o modelo parou por {mensagem.stop_reason}")
        self._registrar(tarefa, inicio, uso, None if texto.strip() else "resposta vazia")
        return redator.Resposta(texto, uso, time.monotonic() - comecou)

    def _registrar(self, tarefa: str, inicio: str, uso: modelo.Uso, erro: str | None) -> None:
        nome = redator.modelo_da(tarefa)[0]
        custo = modelo.custo_usd(nome, uso) * AUMENTO_DO_PAIS
        if erro and custo > 0:                       # a mesma conta que o banco faz para o dia inteiro
            with self.vaga:
                self.restam -= 1
        rodada.anotar_gasto_da_chave(custo, "redator", {
            "tarefa": tarefa, "tipo": TIPOS[tarefa], "modelo": nome, "uso": modelo.tokens(uso), "inicio": inicio, **({"estado": "falhou", "erro": erro[:300]} if erro else {})})
        self.registro.gravar()                       # na hora, porque esta função pode morrer no meio do documento


def _uso_ate_aqui(fluxo: Any) -> modelo.Uso:
    """O que a chamada interrompida já tinha gasto, pelo que o serviço disse no começo dela."""
    try:
        return modelo.uso_da_resposta(fluxo.current_message_snapshot.usage)
    except Exception:
        return modelo.Uso()


def _traduzir(erro: Exception) -> Exception:
    if isinstance(erro, (redator.ServicoForaDoAr, SemTempo)):
        return erro
    if isinstance(erro, anthropic.APIStatusError) and (motivo := gasto_da_chave.motivo_da_chave(erro.status_code, erro.body)):
        return SemChave(motivo)
    if isinstance(erro, (anthropic.APIConnectionError, httpx2.HTTPError)):
        return redator.ServicoForaDoAr("sem conexão com o serviço do modelo, ou resposta cortada")
    if isinstance(erro, anthropic.APIStatusError):
        if erro.status_code in (200, 408, 409, 429) or erro.status_code >= 500:      # 200 é o erro que chega no meio da resposta
            pedida = erro.response.headers.get("retry-after", "")
            return redator.ServicoForaDoAr(f"o serviço do modelo respondeu {erro.status_code}", float(pedida) if pedida.isdigit() else None)
        return DocumentoParou(f"o serviço do modelo recusou o pedido com {erro.status_code}")
    return DocumentoParou(f"falha na chamada ao modelo: {type(erro).__name__}")


class Vez:
    """A vez de escrever o documento: pega, renova enquanto escreve e solta no fim."""

    def __init__(self, banco: Banco, usuario_id: int, documento_id: int, comeco: str = ""):
        self.banco, self.quem = banco, comeco + uuid.uuid4().hex           # o número do pedido não serve: a nuvem pode entregar o mesmo pedido duas vezes
        self.dele = {"usuario_id": usuario_id, "documento_id": documento_id, "quem": self.quem}
        self.fim, self.perdida, self.minha = threading.Event(), False, False

    def _pedir(self) -> dict[str, Any]:
        return self.banco.op("documento.pegar_a_vez", segundos=VALIDADE_DA_VEZ_S, **self.dele)

    def pegar(self) -> bool:
        ate = None
        while True:
            r = self._pedir()
            if r.get("minha"):
                self.minha = True
                threading.Thread(target=self._renovar, daemon=True).start()
                return True
            if ate is not None and r["ate"] != ate:       # quem tem a vez renovou: está vivo
                return False
            ate = r["ate"]
            self.banco.dormir(ESPIA_A_CADA_S)

    def _renovar(self) -> None:
        while not self.fim.wait(RENOVA_A_CADA_S):
            try:
                self.perdida = not self._pedir().get("minha")
            except redator.Parar:
                self.perdida = True
            except Exception as erro:
                anotar(vez_sem_renovar=type(erro).__name__)
            if self.perdida:
                return

    def soltar(self, so_se_acabou: bool = False) -> bool:
        r = self.banco.op("documento.soltar_a_vez", so_se_acabou=so_se_acabou, **self.dele)
        self.minha = bool(r["faltam"]) if so_se_acabou else False
        return not self.minha


class VezDoPreparo(Vez):
    """A vez de preparar o pedido. Quem confirma logo depois de abrir põe duas rodadas para correr, e o estudo pode ser a terceira: a que chega depois espera a primeira acabar, e faz só o que
    faltar. A que morreu perde a vez em VALIDADE_DA_VEZ_S (contato/complemento_do_pedido.pegar_a_vez)."""

    def __init__(self, banco: Banco, quem: Mapping[str, int], trabalho: str = "preparo"):
        super().__init__(banco, quem["usuario_id"], 0)
        self.dele = {**quem, "trabalho": trabalho, "quem": self.quem}

    def _pedir(self) -> dict[str, Any]:
        return self.banco.op("complemento.pegar_a_vez", segundos=VALIDADE_DA_VEZ_S, **self.dele)

    @contextlib.contextmanager
    def esperar(self, pode: Callable[[], bool]) -> Iterator[bool]:
        """Verdadeiro quando chega a vez desta rodada. Falso quando o tempo dela acaba antes."""
        while not (minha := bool(self._pedir()["minha"])) and pode():
            self.banco.dormir(ESPIA_O_PREPARO_A_CADA_S)
        if minha:
            threading.Thread(target=self._renovar, daemon=True).start()
        try:
            yield minha
        finally:
            self.fim.set()
            if minha:
                with contextlib.suppress(Exception):       # a vez vence sozinha
                    self.banco.op("complemento.soltar_a_vez", **self.dele)


def _texto_do_modelo(banco: Banco, quem: Mapping[str, Any], tipo: str) -> str:
    """O documento da compra que a pessoa escolheu como modelo. Sem ele, ou com a leitura fora do ar, o redator escreve sem modelo (Decisão 246)."""
    m = banco.op("compras_para_escolher.modelo", aceita_recusa=True, tipo=tipo, **quem) or {}
    if m.get("situacao") != "escolhida":
        return ""
    if m.get("partes"):
        return "\n\n".join(p["texto"] for p in m["partes"] if p.get("vale") and p.get("texto"))
    funcao, chave = os.environ.get(FUNCAO_DE_FORA, ""), m.get("chave")
    if not funcao or not chave:
        return ""
    try:
        r = banco.invocar(funcao, {"op": "edital_de_fora.texto", "chave": chave, "documento": tipo})
        r = r.get("resultado", r) if isinstance(r, dict) else {}
        return str(r.get("texto") or "")
    except nuvem.NuvemErro as erro:
        anotar(sem_o_texto_de_fora=para_o_log(erro)[:200])
        return ""


def _compras_de_fora(banco: Banco, textos: Any) -> dict[str, list[dict[str, Any]]]:
    """O que os outros órgãos escreveram ao comprar a mesma coisa: a função que guarda o índice do dia responde, sem ir ao portal."""
    r = banco.invocar(os.environ[FUNCAO_DE_FORA], {"op": "edital_de_fora.objetos", "textos": list(textos)})
    if not isinstance(r, dict) or r.get("ok") is not True:
        raise nuvem.NuvemErro(para_o_log(r.get("erro") if isinstance(r, dict) else r)[:200])
    return r["resultado"]["compras"]


def _termo_de_fora(banco: Banco, chave: str, objeto: str) -> str | None:
    """O termo de referência de uma compra de fora, ou None quando ela não tem. O portal que recusa levanta erro, e a leitura para sem insistir."""
    r = banco.invocar(os.environ[FUNCAO_DE_FORA], {"op": "edital_de_fora.texto", "chave": chave, "documento": "termo_de_referencia", "objeto": objeto[:400]})
    r = r.get("resultado") or {} if isinstance(r, dict) else {}
    if r.get("situacao") in O_PORTAL_RECUSOU:
        raise ConnectionError(r["situacao"])
    return r["texto"] if len(r.get("texto") or "") > preparo_do_pedido.LETRAS_DO_TERMO else None


def _pergunta_curta(escritor: EscritorDaChavePaga, resta: Callable[[], float], dormir: Callable[[float], None], tarefa: str = "redacao_pesquisa") -> Callable[[str, str], str]:
    """A pergunta da pesquisa do objeto. O serviço fora do ar espera e tenta de novo, como na escrita, mas só por ESPERA_DA_PESQUISA_S: há quem espere pelo que vem depois."""
    ate, esperou = time.monotonic() + ESPERA_DA_PESQUISA_S, 0.0

    def perguntar(sistema: str, entrada: str) -> str:
        nonlocal esperou
        espera = 2.0
        while True:
            try:
                return escritor.escrever(sistema, entrada, tarefa=tarefa).texto
            except redator.ServicoForaDoAr as erro:
                pausa = min(erro.espera or espera, 15.0)
                esperou += pausa
                if esperou > ESPERA_DA_PESQUISA_S or time.monotonic() + pausa > ate or resta() < pausa + MINIMO_PARA_CHAMAR_S:
                    raise
                dormir(pausa)
                espera *= 2
    return perguntar


def preparar(evento: Mapping[str, Any], *, banco: Banco, cliente: Callable[[], anthropic.Anthropic], resta: Callable[[], float], chamada: Callable[[str, dict], dict] | None = None,
             dormir: Callable[[float], None] = time.sleep, chamar_a_seguinte: Callable[[dict], Any] | None = None) -> dict[str, Any]:
    """O pedido acabou de abrir, ou de ser confirmado: a pesquisa do objeto, que a página espera, e os preços andam juntos. Por último vêm os termos do portal, só quando sobrou pergunta sem sugestão."""
    quem = {c: evento.get(c) for c in ("usuario_id", "processo_id")}
    if not all(isinstance(n, int) and not isinstance(n, bool) and n > 0 for n in quem.values()):
        raise ValueError("EventoInvalido: recebe usuario_id e processo_id")
    if evento.get("lei") is True:
        return consultar_a_lei(quem, banco=banco, cliente=cliente, resta=resta, dormir=dormir)
    if evento.get("confirmado") is True:
        _pedir_a_lei(quem, chamar_a_seguinte)
    with ThreadPoolExecutor(1) as por_tras:
        segue = por_tras.submit(seguir_sem_a_pagina, evento, resta=resta, dormir=dormir, chamar_a_seguinte=chamar_a_seguinte) if evento.get("confirmado") is True else None
        try:
            with VezDoPreparo(banco.outra_entrada(), quem).esperar(lambda: resta() > MINIMO_PARA_CHAMAR_S) as minha:
                r = _preparar(quem, banco=banco, cliente=cliente, resta=resta, chamada=chamada, dormir=dormir) if minha else {"situacao": "outra_rodada_prepara"}
        except redator.Parar:          # a compra não existe, ou quem pede não a vê
            r = {"situacao": "ninguem_espera"}
        return {**r, "seguiu": segue.result()} if segue else r


def _pedir_a_lei(quem: Mapping[str, int], chamar: Callable[[dict], Any] | None) -> None:
    """Chama a consulta à lei desta compra numa rodada só dela. Quem pede não espera, e o que falhar aqui não segura nada."""
    if os.environ.get(lei_da_compra.LIGA) != "1" or chamar is None:
        return
    try:
        chamar({"op": "redator.preparar", **quem, "lei": True})
    except Exception as erro:
        anotar(lei_da_compra=quem["processo_id"], situacao="falhou", motivo=f"a rodada não saiu: {type(erro).__name__}")


def _editais_parecidos(banco: Banco, objeto: str, dormir: Callable[[float], None]) -> list[dict[str, Any]]:
    """O edital de até EDITAIS_PARECIDOS compras da mesma coisa, um por vez, por até TEMPO_DOS_EDITAIS_S. O portal que recusa ou falha para a leitura, e a lei segue com os que já vieram."""
    ate, saem = time.monotonic() + TEMPO_DOS_EDITAIS_S, []
    try:
        for c in [c for lista in _compras_de_fora(banco, [objeto]).values() for c in lista if c.get("chave")][:EDITAIS_PARECIDOS]:
            if time.monotonic() > ate:
                break
            r = banco.invocar(os.environ[FUNCAO_DE_FORA], {"op": "edital_de_fora.texto", "chave": c["chave"], "documento": edital.EDITAL, "objeto": objeto[:400]})
            r = r.get("resultado") or {} if isinstance(r, dict) else {}
            if r.get("situacao") in O_PORTAL_RECUSOU:
                break
            if r.get("texto"):
                saem.append({"orgao": str(c.get("orgao") or c["chave"]), "compra": c["chave"], "texto": r["texto"]})
            dormir(PAUSA_DO_PORTAL_S)
    except Exception as erro:
        anotar(lei_sem_todos_os_editais=type(erro).__name__, vieram=len(saem))
    return saem


def _vetores_ou_nada(textos: list[str]) -> Any:
    try:
        return vetor_de_sentido.vetores(textos)[0]
    except Exception as erro:             # sem o sentido, a procura segue por palavra (contato/leis_obrigacoes.py)
        raise vetor_de_sentido.VetorInvalido(type(erro).__name__) from None


def consultar_a_lei(quem: Mapping[str, int], *, banco: Banco, cliente: Callable[[], anthropic.Anthropic], resta: Callable[[], float], dormir: Callable[[float], None]) -> dict[str, Any]:
    """A consulta à lei desta compra, uma vez por compra e por conjunto de fatos (contato/lei_da_compra.py). A segunda rodada espera a primeira e acha a lista pronta. O que falhar fica no registro,
    com o motivo, e o documento sai como sairia sem a lista."""
    comecou, situacao = time.monotonic(), {}
    try:
        with VezDoPreparo(banco.outra_entrada(), quem, "lei").esperar(lambda: resta() > MINIMO_PARA_CHAMAR_S) as minha:
            lido = banco.op("compra.ler", **quem) if minha else None
            if not lido:
                return {"situacao": "ninguem_espera" if minha else "outra_rodada_consulta"}
            compra, pedir = {**lido["processo"], **lido}, lambda op, campos: banco.op(op, **campos)
            if lei_da_compra.guardada(pedir, quem["usuario_id"], compra):
                return {"situacao": "ja_consultada"}
            registro = _Registro(banco, passo="lei_da_compra", documento=f"Lei da compra {quem['processo_id']}")
            escritor = EscritorDaChavePaga(cliente, registro, resta)
            perguntas = {tarefa: _pergunta_curta(escritor, resta, dormir, tarefa) for tarefa in lei_da_compra.DAS_TAREFAS}
            lista = lei_da_compra.consultar(compra, usuario_id=quem["usuario_id"], pedir=pedir, perguntar=lambda instrucao, texto, qual: perguntas[lei_da_compra.TAREFAS[qual]](instrucao, texto),
                                            vetores=_vetores_ou_nada, editais=lambda: _editais_parecidos(banco, str(compra.get("titulo") or ""), dormir))
            situacao = {"situacao": "consultada", "certas": len(lista["certas"]), "confira": len(lista["confira"]), **({"aviso": lista["aviso"]} if lista["aviso"] else {})}
    except redator.Parar:
        return {"situacao": "ninguem_espera"}
    except Exception as erro:
        situacao = {"situacao": "falhou", "motivo": para_o_log(f"{type(erro).__name__}: {erro}")[:300]}
    anotar(lei_da_compra=quem["processo_id"], **situacao, segundos=round(time.monotonic() - comecou, 1))
    return situacao


def seguir_sem_a_pagina(evento: Mapping[str, Any], *, resta: Callable[[], float], dormir: Callable[[float], None], chamar_a_seguinte: Callable[[dict], Any] | None) -> str:
    """Quem confirmou o pedido pode fechar a página: o modelo é escolhido e o estudo começa do mesmo jeito (contato/segue_sozinho.py). Com a página aberta é ela quem faz, e esta rodada só confere.
    Enquanto falta abrir documento de outro órgão, tenta de novo, e a função chama a si mesma quando o tempo dela acaba, até ETAPAS vezes."""
    from contato import segue_sozinho, tela_do_piloto
    fonte, espera, falhas = tela_do_piloto.fonte_pela_lambda(os.environ[FUNCAO_BANCO]), ESPERA_A_PAGINA_S, 0
    while resta() > MINIMO_PARA_CHAMAR_S and falhas < VAZIAS_SEGUIDAS:
        dormir(espera)
        parou = segue_sozinho.seguir(fonte, evento["usuario_id"], evento["processo_id"], prazo_s=segue_sozinho.PRAZO_DA_PAGINA_S * 2, com_calma=True)
        if parou not in ("escolhendo", "falhou"):
            anotar(seguiu=evento["processo_id"], parou=parou)
            return parou
        espera, falhas = min(espera * 1.5, 120.0), falhas + 1 if parou == "falhou" else 0
    if chamar_a_seguinte and evento.get("etapa", 1) < ETAPAS and not falhas:
        chamar_a_seguinte({**evento, "etapa": evento.get("etapa", 1) + 1})
        return "continua"
    anotar(seguiu=evento["processo_id"], parou="escolhendo")
    return "escolhendo"


def _preparar(quem: Mapping[str, int], *, banco: Banco, cliente: Callable[[], anthropic.Anthropic], resta: Callable[[], float], chamada: Callable[[str, dict], dict] | None,
              dormir: Callable[[float], None]) -> dict[str, Any]:
    lido = banco.op("compra.ler", **quem)          # com a vez na mão: o que a rodada de antes gravou já está aqui
    if not lido:
        return {"situacao": "ninguem_espera"}
    compra, comecou, ao_lado = {**lido["processo"], **lido}, time.monotonic(), banco.outra_entrada()       # os preços gravam por outra entrada, e não esperam a pesquisa
    registro = _Registro(banco, passo="preparo_do_pedido", documento=f"Preparo do pedido da compra {quem['processo_id']}")
    escritor = EscritorDaChavePaga(cliente, registro, resta)
    perguntar, achada, vistas, fez = _pergunta_curta(escritor, resta, dormir), lido.get("objeto"), {}, {}
    with ThreadPoolExecutor(1) as fila:
        dos_precos = fila.submit(preparo_do_pedido.terminar_os_precos, lambda op, campos: ao_lado.op(op, **campos), quem, escritor.cliente.api_key, resta=resta, chamada=chamada, dormir=dormir)
        if achada is None:
            try:
                achada, vistas = preparo_do_pedido.do_objeto(compra, quem=quem, banco=banco.op, de_fora=lambda textos: _compras_de_fora(banco, textos), perguntar=perguntar)
                fez = {"perguntas": len(achada["medidas"]), "faltou": achada["faltou"], "segundos_do_objeto": round(time.monotonic() - comecou, 1)}
            except preparo_do_pedido.SemModelo as erro:
                fez = {"objeto_sem_modelo": str(erro)}
                if isinstance(erro.__cause__, SemChave):
                    return {"situacao": "sem_credito", "motivo": str(erro.__cause__)}
        precos = dos_precos.result()
    if vistas and achada:
        fez["abriu_o_portal"] = preparo_do_pedido.completar_o_objeto(achada, compra, vistas, quem=quem, banco=banco.op, texto_de_fora=lambda c, o: _termo_de_fora(banco, c, o), perguntar=perguntar, dormir=dormir)
    registro.gravar()
    anotar(preparou=quem["processo_id"], **fez, precos=precos, segundos=round(time.monotonic() - comecou, 1))
    return {"situacao": "preparado", "precos_que_faltam": precos["faltam"]}


def _pagina_oficial(endereco: str) -> str:
    """Uma página da Câmara ou do Planalto, com até 6 segundos de espera. A que não vier deixa o edital com a projeção e o aviso."""
    with urllib.request.urlopen(urllib.request.Request(endereco, headers={"User-Agent": "Mozilla/5.0 (Macintosh)", "Accept": "text/html,*/*", "Accept-Language": "pt-BR"}), timeout=6) as r:
        bruto = r.read()
    return bruto.decode("utf-8", "replace") if b"utf-8" in bruto[:3000].lower() else bruto.decode("latin-1")


def _dia(documento: Mapping[str, Any]) -> date:
    """O dia em que o documento começou, no horário do Brasil. A parte escrita dias depois segue a mesma data das outras."""
    return date.fromisoformat(documento["comecou_em"][:10])


def _regras_de_hoje(compra: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    """As linhas da ficha que saem do pedido, do que Contagem mais usa e, depois da pesquisa de preços, a cota de microempresa pelo valor de cada item.
    O limite da cota muda em 01/01/2027, e quem manda é o dia em que começou o documento mais novo: a virada do ano não muda o que já está escrito."""
    natureza = edital.natureza(compra)
    dia = max(_dia(d) for t, d in compra["documentos"].items() if t in redator.NOMES)
    cota = ficha_guardada.da_participacao(edital.itens_com_valor(compra), natureza, regras_do_edital.calendario(dia, natureza).publicacao)
    return {**redator.regras_da_compra(compra), **({"participacao": cota} if cota else {})}


def _precos_ao_lado(banco: Banco, quem: Mapping[str, int], escritor: EscritorDaChavePaga, resta: Callable[[], float], dormir: Callable[[float], None],
                    chamada: Callable[[str, dict], dict] | None) -> Callable[[], Any]:
    """Termina de conferir os preços enquanto o estudo se escreve, por até ESPERA_DO_VALOR_S. Devolve a função que espera por eles e entrega o valor que o banco tem."""
    ao_lado, ate, fila = banco.outra_entrada(), time.monotonic() + ESPERA_DO_VALOR_S, ThreadPoolExecutor(1)
    sobra = lambda: min(resta(), ate - time.monotonic() + preparo_do_pedido.preparo_dos_precos.LIMITE_S + preparo_do_pedido.SOBRA_S)          # noqa: E731

    def terminar() -> None:
        with VezDoPreparo(banco.outra_entrada(), quem).esperar(lambda: time.monotonic() < ate) as minha:          # o preparo que ainda corre termina os preços, e este só faz o que faltar
            if minha:
                preparo_do_pedido.terminar_os_precos(lambda op, campos: ao_lado.op(op, **campos), quem, escritor.cliente.api_key, resta=sobra, chamada=chamada, dormir=dormir)
    andam = fila.submit(terminar)
    fila.shutdown(wait=False)

    def valor() -> Any:
        try:
            andam.result()
        except Exception as erro:            # sem o modelo dos preços, o estudo sai com o que o banco já tem
            anotar(precos_do_estudo=type(erro).__name__)
        return banco.op("precos.preliminar", **quem)
    return valor


def escrever(evento: Mapping[str, Any], *, banco: Banco, cliente: Callable[[], anthropic.Anthropic], resta: Callable[[], float],
             chamar_a_seguinte: Callable[[dict], Any], dormir: Callable[[float], None] = time.sleep, chamada: Callable[[str, dict], dict] | None = None) -> dict[str, Any]:
    numeros = {c: evento.get(c) for c in ("usuario_id", "processo_id", "documento_id")}
    tipo, etapa = evento.get("tipo"), evento.get("etapa", 1)
    if tipo not in NOMES or not all(isinstance(n, int) and not isinstance(n, bool) and n > 0 for n in [*numeros.values(), etapa]):
        raise ValueError("EventoInvalido: recebe usuario_id, processo_id, documento_id e tipo")
    documento_id, quem = numeros["documento_id"], {"usuario_id": numeros["usuario_id"], "processo_id": numeros["processo_id"]}
    dele = {"usuario_id": numeros["usuario_id"], "documento_id": documento_id}
    # com a chave ligada, quem escreve para quando tudo está pronto, e a leitura roda numa etapa só dela. A etapa que vem depois da leitura confere como hoje
    ligada = os.environ.get(LEITURA_FORTE) == "1" and tipo in redator.NOMES
    leitura = evento.get("leitura") if ligada else None
    com_a_lei = os.environ.get(lei_da_compra.LIGA) == "1" and tipo in redator.NOMES
    vez, escritor, dizia = Vez(banco.outra_entrada(), numeros["usuario_id"], documento_id, redator_palavras.VEZ_DA_LEITURA if leitura == "forte" else ""), None, 0          # dizia: a jornada acima do limite que o pedido trazia

    def seguinte(motivo: str, leitura_que_segue: str | None = "de_hoje" if leitura else None) -> bool:
        if etapa >= ETAPAS:
            return False
        try:
            vez.soltar()
        except DocumentoParou:              # o banco não respondeu: a vez vence sozinha em 90 segundos, e a etapa seguinte espera por ela
            anotar(vez_sem_soltar=documento_id)
            vez.minha = False
        chamar_a_seguinte({**evento, "etapa": etapa + 1, **({"leitura": leitura_que_segue} if leitura_que_segue else {})})
        anotar(documento_id=documento_id, etapa=etapa, continua_porque=motivo)
        return True

    def gravar(parte: redator.Parte, exigencias: list[dict[str, Any]]) -> None:
        if vez.perdida:
            raise redator.Parar("outra rodada tem a vez")
        campos = {**dele, "ordem": parte.ordem, "vez": vez.quem}
        if parte.estado != "escrevendo" and parte.ordem not in comecadas:      # a assinatura e o mapa de riscos saem do programa, direto para pronta
            banco.op("documento.gravar_parte", estado="escrevendo", **campos)
        comecadas.add(parte.ordem)
        certa = jornada_de_trabalho.na_parte({"texto": parte.texto, "quadros": parte.quadros, "avisos": parte.avisos}, date.fromisoformat(db.agora_iso()[:10]), dizia)
        conteudo = {} if parte.estado == "escrevendo" else {**certa, "exigencias": exigencias}
        gravou = banco.op("documento.gravar_parte", estado=parte.estado, **conteudo, **campos)
        if ligada and conteudo and (gravou or {}).get("gravada"):
            no_banco[parte.ordem] = {"texto": (certa["texto"] or "").strip(), "quadros": certa["quadros"]}

    def trocar(parte: redator.Parte, se_mudou: list[dict[str, str]]) -> dict[str, Any]:
        """A troca da leitura forte: só entra se a parte no banco ainda é a que foi lida. A que a pessoa mudou volta como ela deixou, com o apontamento ao lado."""
        if vez.perdida:
            raise redator.Parar("outra rodada tem a vez")
        certa = jornada_de_trabalho.na_parte({"texto": parte.texto, "quadros": parte.quadros, "avisos": parte.avisos}, date.fromisoformat(db.agora_iso()[:10]), dizia)
        volta = banco.op("documento.gravar_parte", estado="pronta", ordem=parte.ordem, vez=vez.quem, lido=no_banco.get(parte.ordem) or {}, se_mudou=se_mudou, exigencias=parte.exigencias, **certa, **dele)
        if volta.get("gravada"):
            no_banco[parte.ordem] = {"texto": (certa["texto"] or "").strip(), "quadros": certa["quadros"]}
        return volta

    def ja_paga(chave: str) -> str | None:
        with contextlib.suppress(DocumentoParou):          # sem a resposta guardada, a leitura pergunta
            return ((banco.op("leis.guardadas", usuario_id=numeros["usuario_id"], chaves=[chave]) or {}).get(chave) or {}).get("achados")
        return None

    def guardar_leitura(chave: str, texto: str) -> None:
        with contextlib.suppress(DocumentoParou):
            banco.op("leis.guardar", usuario_id=numeros["usuario_id"], chave=chave, resposta={"assunto": "leitura_do_documento", "achados": texto})

    pediu_a_lei = False
    try:
        if not vez.pegar():
            return {"situacao": "outra_rodada_escreve"}
        for _ in range(PASSADAS):
            lido = banco.op("documento.ler", tipo=tipo, **quem) or {}
            documento = lido.get("documento")
            if not documento or documento["id"] != documento_id:
                raise redator.Parar("o documento nao e mais este")

            guardada = banco.op("documento.ler_ficha", **quem) or {}
            ficha, mudancas = guardada.get("ficha") or {}, guardada.get("mudancas") or []

            def gravadas(outro: str) -> list[dict[str, Any]]:       # letra por letra: é assim que o termo aprovado vira o Anexo I do edital
                return [p for p in (banco.op("documento.ler", tipo=outro, **quem) or {}).get("partes") or [] if p.get("texto") or p.get("quadros")]

            do_pedido, dizia = jornada_de_trabalho.na_compra({**lido["compra"]["processo"], **lido["compra"]}, date.fromisoformat(db.agora_iso()[:10]))        # o redator e o edital leem o nome da secretaria no alto da compra, e o banco o entrega dentro do processo
            compra = {**ficha_guardada.na_compra(do_pedido, ficha), **({"equipe_guardada": guardada["equipe"]} if guardada.get("equipe") else {})}
            compra["responsavel"] = compra.get("responsavel") or (compra.get("quem_elabora") or {}).get(tipo)
            nome = NOMES[tipo][0]
            registro = _Registro(banco, passo=tipo, documento=f"{nome[0].upper()}{nome[1:]} da compra {quem['processo_id']}, versão {documento['versao']}")
            comecadas = {p["ordem"] for p in lido["partes"] if p["estado"] == "pronta"}
            no_banco = {p["ordem"]: {"texto": p["texto"] or "", "quadros": p["quadros"]} for p in lido["partes"]}
            # a leitura roda uma vez por versão, quando o documento fica pronto pela primeira vez. A que já caiu uma vez só usa a resposta que foi paga
            nova = ligada and documento["terminou_em"] is None
            caiu = bool(documento["voltas_sem_parte"]) and len(comecadas) == len(lido["partes"]) > 0
            escritor = EscritorDaChavePaga(cliente, registro, resta, documento.get("falhas_que_restam", 6))
            if tipo in edital.NOMES:
                if os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):          # o valor do ano sai por decreto no fim de dezembro, e o edital usa o oficial assim que ele aparece
                    regras_do_edital.busca_o_ato(regras_do_edital.calendario(date.today(), edital.natureza(compra)).publicacao.year, _pagina_oficial)
                redacao = edital.RedacaoDoEdital(tipo, compra, escritor, gravar, termo=gravadas("termo_de_referencia"), antigo=_texto_do_modelo(banco, quem, edital.EDITAL),
                                                 outro=gravadas(next(t for t in edital.NOMES if t != tipo)), guardada=ficha, mudancas=mudancas, hoje=_dia(documento), resta=resta, dormir=dormir)
            else:
                partes_do_estudo = gravadas("estudo_tecnico") if tipo == "termo_de_referencia" else []
                estudo = "\n\n".join(f"{p['titulo']}\n{p['texto']}" for p in partes_do_estudo if p.get("texto"))
                de_hoje = _regras_de_hoje(do_pedido)
                crua = {**lido["compra"]["processo"], **lido["compra"]}          # a mesma leitura que a consulta fez: é ela que dá a chave

                def ler_a_lei(crua: Mapping[str, Any] = crua) -> Mapping[str, Any] | None:
                    try:
                        return lei_da_compra.guardada(lambda op, campos: banco.op(op, **campos), numeros["usuario_id"], crua)
                    except DocumentoParou:             # o banco não respondeu a tempo, e o documento segue sem a lista
                        return None
                if com_a_lei and etapa == 1 and not pediu_a_lei and ler_a_lei() is None:          # um fato mudou depois da confirmação, ou a consulta caiu: ela roda de novo, ao lado
                    pediu_a_lei = True
                    _pedir_a_lei(quem, chamar_a_seguinte)

                def guardar(nova: dict[str, Any]) -> dict[str, Any]:
                    return banco.op("documento.guardar_ficha", ficha={"documento_id": documento_id, **nova}, vez=vez.quem, **dele)["ficha"]
                if tipo == "estudo_tecnico" and ficha.get("documento_id") != documento_id:
                    ficha = {}               # o estudo escrito outra vez decide de novo, e o banco põe por cima o que a pessoa corrigiu
                elif ficha and (hoje := ficha_guardada.do_dia(ficha, de_hoje)) != ficha:          # o pedido ou os preços mudaram depois que ela foi guardada
                    ficha = guardar(hoje)
                    compra = ficha_guardada.na_compra(do_pedido, ficha)
                espera = None
                if tipo == "estudo_tecnico" and any(p["chave"] == "valor_estimado" and p["estado"] != "pronta" for p in lido["partes"] or [{"chave": "valor_estimado", "estado": "fila"}]):
                    compra["preliminar"] = banco.op("precos.preliminar", **quem)
                    if (compra["preliminar"] or {}).get("faltam"):
                        espera = _precos_ao_lado(banco, quem, escritor, resta, dormir, chamada)
                elif do_estudo := valor_preliminar.lido_do_estudo(partes_do_estudo, compra.get("itens") or []):
                    compra["preliminar"] = do_estudo          # o termo explica por que o valor dele não é o do estudo aprovado
                redacao = redator.Redacao(tipo, compra, escritor, gravar, antigo=_texto_do_modelo(banco, quem, tipo), estudo=estudo or None, ficha=ficha,
                                          guardar_ficha=lambda nova: guardar({**nova, "regras": de_hoje, "do_pedido": ficha_guardada.do_pedido(de_hoje)}),
                                          ano=_dia(documento).year, resta=resta, dormir=dormir, valor_que_chega=espera, tem_outra_etapa=etapa < ETAPAS,
                                          **({"da_pessoa": [p["ordem"] for p in lido["partes"] if p.get("por") == "pessoa"]} if ligada or com_a_lei else {}), **({"ler_a_lei": ler_a_lei} if com_a_lei else {}),
                                          **(dict(ler_depois=nova and leitura is None and etapa < ETAPAS, leitura_forte=nova and leitura == "forte", so_a_guardada=caiu, trocar_no_banco=trocar,
                                                  leitura_guardada=ja_paga, guardar_leitura=guardar_leitura,
                                                  abrir_lei=lambda lei, artigos: banco.op("leis.artigos", lei=lei, artigos=artigos), passa=(redator.Parar, SemChave, TetoDoDia)) if ligada else {}))
            if not lido["partes"]:
                banco.op("documento.partes", redator=NOMES[tipo][1], partes=[{"ordem": p.ordem, "chave": p.chave, "titulo": p.titulo} for p in redacao.partes], **dele)
            resumo = redacao.escrever({p["ordem"]: p for p in lido["partes"]})
            # aqui a recusa é esperada: alguém mandou escrever uma parte de novo no meio da rodada, e a passada seguinte escreve só ela
            if not banco.op("documento.terminar", aceita_recusa=True, **dele).get("recusado") and vez.soltar(so_se_acabou=True):
                if resumo.get("lei_da_compra"):
                    anotar(documento_id=documento_id, lei_no_documento=lei_da_compra.no_registro(resumo["lei_da_compra"]))
                if leitura == "forte":
                    anotar(documento_id=documento_id, leitura={k: v for k, v in ((resumo.get("leitura_final") or {}).get("forte") or {}).items() if k not in ("primeira", "ficaram")})
                anotar(documento_id=documento_id, pronto=True, etapa=etapa, chamadas=resumo["chamadas"], quedas=resumo["quedas"], restavam=int(resta()))
                return {"situacao": "pronto", "etapa": etapa}
        raise DocumentoParou("a escrita nao fechou")
    except redator.HoraDeLer:
        seguinte("a leitura do documento inteiro", "forte")
        return {"situacao": "continua", "etapa": etapa + 1}
    except redator.Parar:
        return {"situacao": "ninguem_espera"}
    except SemChave as motivo:
        return {"situacao": "sem_credito", "motivo": str(motivo)}
    except TetoDoDia:
        return {"situacao": "teto_do_dia", "etapa": etapa}
    except (SemTempo, RespostaVazia, redator.ServicoForaDoAr) as motivo:
        if escritor and escritor.restam <= 0:
            return {"situacao": "teto_do_dia", "etapa": etapa}
        # quem percebe primeiro que o tempo acabou é a chamada nova, e não a que falhou: o que diz se o serviço está caído é a última resposta dele
        caido = (escritor.caido if escritor else "") or ("" if isinstance(motivo, SemTempo) else str(motivo))
        continua = seguinte(caido or str(motivo))
        if caido:
            raise DocumentoParou(f"o serviço do modelo ficou fora do ar na etapa {etapa} do documento {documento_id} ({caido})"
                                 + (", e a etapa seguinte ja foi chamada" if continua else "")) from None
        if not continua:
            raise DocumentoParou(f"o documento {documento_id} nao coube em {ETAPAS} etapas") from None
        return {"situacao": "continua", "etapa": etapa + 1}
    finally:
        vez.fim.set()
        if vez.minha:
            try:
                vez.soltar()
            except Exception:       # a vez vence sozinha em 90 segundos
                pass


def _cliente(chave: str | None = None) -> anthropic.Anthropic:
    """O endereço é fixo, para a chave só viajar para o oficial. Quem tenta de novo é o redator, que conta a queda e sabe quanto tempo resta."""
    return anthropic.Anthropic(api_key=chave or nuvem.ler_parametro(os.environ[PARAMETRO_DA_CHAVE], decifrar=True), base_url=modelo.URL_API, max_retries=0,
                               timeout=anthropic.Timeout(SILENCIO_S, connect=10.0))


def _pronto(banco: Banco, chamar: bool) -> dict[str, Any]:
    """A versão da chave que esta função lê do cofre. Com `chamar`, uma chamada mínima em cada modelo do redator: é a prova de que a chave nova vale daqui de dentro."""
    lida = nuvem.cliente("ssm").get_parameter(Name=os.environ[PARAMETRO_DA_CHAVE], WithDecryption=True)["Parameter"]
    ligado, r = os.environ.get(LIGADO) == "1", {"versao_da_chave": lida["Version"]}
    if ligado:
        banco.op("ping")
    if ligado and chamar:
        for nome in dict.fromkeys((redator.MODELO, *(redator.modelo_da(t)[0] for t in TIPOS))):
            try:
                uso = _cliente(lida["Value"]).messages.create(model=nome, inference_geo=PAIS_DO_MODELO, max_tokens=16, messages=[{"role": "user", "content": "Responda: ok"}]).usage
            except anthropic.APIError as erro:
                return {**r, "situacao": "recusada", "motivo": gasto_da_chave.motivo_da_chave(getattr(erro, "status_code", None), erro.body) or f"{nome}: {type(erro).__name__}"}
            usado = modelo.uso_da_resposta(uso)
            rodada.anotar_gasto_da_chave(modelo.custo_usd(nome, usado) * AUMENTO_DO_PAIS, "conferência da chave", {"tarefa": "conferencia_da_chave", "tipo": "conferencia", "modelo": nome, "uso": modelo.tokens(usado), "inicio": db.agora_iso()})
        _Registro(banco, passo="conferencia_da_chave", documento=None).gravar()
    return {**r, "situacao": "pronto" if ligado else "desligado"}


def _aviso(qual: Callable[..., Any], *mais: Any) -> Any:
    return qual(lambda servico, tentativas=1: nuvem.cliente(servico), os.environ[TOPICO_DO_ALERTA], os.environ[PARAMETRO_DA_CHAVE], os.environ[gasto_da_chave.VARIAVEL_DO_GRUPO],
                datetime.now(timezone.utc), *mais)


def handler(evento: Any, contexto: Any = None) -> dict[str, Any]:
    op = evento.get("op") if isinstance(evento, dict) else None
    if op not in OPERACOES:
        return {"ok": False, "op": op, "erro": f"EventoInvalido: a operacao e {', '.join(OPERACOES[:-1])} ou {OPERACOES[-1]}"}
    banco = Banco(os.environ[FUNCAO_BANCO])
    if op == "redator.pronto":
        return {"ok": True, "op": op, **_pronto(banco, evento.get("chamar") is True)}
    if os.environ.get(LIGADO) != "1":
        return {"ok": True, "op": op, "situacao": "desligado"}
    if op == "redator.continuar":
        parados = banco.op("documento.parados")
        for d in parados:
            nuvem.disparar(os.environ["AWS_LAMBDA_FUNCTION_NAME"], {"op": "redator.escrever", **d})
        return {"ok": True, "op": op, "situacao": "continua", "documentos": len(parados)}
    if op == "redator.sem_credito":
        return {"ok": True, "op": op, "situacao": "sem_credito", "avisou": _aviso(gasto_da_chave.avisar_sem_credito, str(evento.get("motivo") or "a chave foi recusada")[:80])}
    if isinstance(voltas := evento.get("voltas"), int) and voltas >= VOLTAS_ATE_O_AVISO:
        try:
            _aviso(gasto_da_chave.avisar_documento_parado, evento.get("documento_id"), evento.get("processo_id"), voltas)
        except Exception as erro:                   # o aviso que não saiu não segura a escrita, e o texto dele fica no registro
            anotar(aviso_do_documento_parado=type(erro).__name__)
    try:
        r = _rodada(evento, contexto, banco)
        if r["situacao"] == "sem_credito":
            r["avisou"] = _aviso(gasto_da_chave.avisar_sem_credito, r["motivo"])
        if r["situacao"] == "teto_do_dia":
            r["avisou"] = _aviso(gasto_da_chave.avisar_documento_parado, evento["documento_id"], evento["processo_id"], 0)
        return {"ok": True, "op": op, **r}
    finally:
        if os.environ.get(TOPICO_DO_ALERTA):
            try:
                anotar(gasto_da_chave=_aviso(gasto_da_chave.conferir))
            except gasto_da_chave.AvisoNaoSaiu:
                raise
            except Exception as erro:               # a conferência de todo dia soma de novo, e o documento já está no banco
                anotar(gasto_sem_conferir=type(erro).__name__)


def _rodada(evento: dict, contexto: Any, banco: Banco) -> dict[str, Any]:
    comecou, total = time.monotonic(), (contexto.get_remaining_time_in_millis() / 1000 if contexto is not None else 900.0)
    if evento["op"] == "redator.preparar":
        return preparar(evento, banco=banco, cliente=_cliente, resta=lambda: total - (time.monotonic() - comecou),
                        chamar_a_seguinte=lambda e: nuvem.disparar(os.environ["AWS_LAMBDA_FUNCTION_NAME"], e))
    return escrever(evento, banco=banco, cliente=_cliente, resta=lambda: total - (time.monotonic() - comecou),
                    chamar_a_seguinte=lambda e: nuvem.disparar(os.environ["AWS_LAMBDA_FUNCTION_NAME"], e))
