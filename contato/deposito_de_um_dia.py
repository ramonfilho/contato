"""O depósito temporário dos textos de fora: até 3 editais baixados enquanto o servidor olha os cartões (Decisão 149 do Ramon, 23/12/2026).

Para que serve: o texto baixado antes do clique precisa ficar em algum lugar até o servidor escolher. Fica aqui por 1 dia e some.
O que consome: a pasta textos_de_fora/ do balde de dados que a captação já tem (carga_mapa/terraform/main.tf). Nenhum banco.
Quem usa: contato/entrega_do_edital_de_fora.py.
Como se prova: tests/test_deposito_de_um_dia.py, com um S3 de mentira na memória.

O que acontece:
- ler: devolve a resposta guardada, ou None. A resposta com mais de 1 dia conta como ausente, porque a regra do balde só apaga na virada do dia
  seguinte (o S3 arredonda para a meia-noite), e a falha do S3 também: quem chama baixa do portal.
- guardar: grava a resposta. A falha não derruba a entrega, que já tem o texto na mão.
- vistos: o que as consultas anteriores descobriram, por 30 dias (Decisão 203, 23/12/2026): se a compra tem o documento que o sistema abre.
  Cada guardar deixa uma linha na pasta editais_vistos/, sem o texto. É cópia do que o portal respondeu, e por isso não vai para banco: o
  mapa dos bancos (contato/bancos.toml) não tem tabela de compra de outro órgão no SISC, e o SISC não grava no banco da captação.
  O "não tem" leva JEITO_DE_PROCURAR e só vale enquanto a procura for a mesma: até 24/12/2026 a leitura não via o termo de dentro do edital, e até 26/12/2026 parava nos escaneados.
- anotar_falha, que_falharam e robo_recusado (25/12/2026): a compra que o sistema acabou de tentar abrir e não conseguiu, por VALIDADE_DA_FALHA_S. A página
  pede o preparo de novo a cada poucos segundos, e sem isto a compra que falha passava na frente das outras em toda volta. A recusa que fala do robô (pedidos
  demais ou página de verificação) vale para todas as compras.
- resposta e guardar_resposta (26/12/2026): as compras que a busca em outros órgãos deu a um pedido, por 1 dia, para as mesmas palavras darem as mesmas compras.
- pegar_a_vez_da_resposta e soltar_a_vez_da_resposta (28/12/2026): quem está fazendo a pergunta agora, para a mesma feita ao mesmo tempo esperar por ela em vez de pagar de novo.
  A função não pode apagar estes arquivos: a vez solta ou vencida é regravada por cima, e só se ninguém a regravou antes (IfMatch).
- pegar_a_vez e soltar_a_vez: uma preparação por vez na conta inteira. A vez é um arquivo que só nasce se não existir, e a que ficou para
  trás por queda vence em VALIDADE_DA_VEZ_S. Quem não a consegue deixa um recado, e quem está com ela pergunta por outra_espera antes de abrir as de reserva.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Any

from contato.porta_do_cpf import para_o_log

PASTA = "textos_de_fora/"
VEZ = PASTA + "vez.json"
RECADO = PASTA + "espera.json"
VALIDADE_DO_RECADO_S = 15              # a página que espera pede de novo a cada 6 a 8 s, e o recado se renova
VALIDADE_S = 24 * 3600
FALHAS = PASTA + "falhas/"
RESPOSTAS = PASTA + "respostas/"
VEZES = PASTA + "vezes/"
DO_ROBO = FALHAS + "do_robo.json"
VALIDADE_DA_FALHA_S = 120              # a página pergunta por até 150 s: nesse tempo o que falhou é pedido de novo uma vez, no máximo
VISTOS = "editais_vistos/"
VALIDADE_DO_VISTO_S = 30 * 24 * 3600   # depois disso o órgão pode ter publicado o que faltava, e vale olhar de novo
JEITO_DE_PROCURAR = 3                  # sobe quando a procura do documento muda: o "não tem" de um jeito antigo não vale mais, e o "tem" continua valendo
ESPERA_DOS_VISTOS_S = 0.4              # a busca não espera mais que isto: o que não chegou conta como não sabido
VALIDADE_DA_VEZ_S = 90   # o tempo máximo da função: depois disso quem pegou a vez não existe mais


OCUPADA = ("PreconditionFailed", "ConditionalRequestConflict", "412", "409")


def _codigo(erro: Exception) -> str:
    return str((getattr(erro, "response", None) or {}).get("Error", {}).get("Code", type(erro).__name__))


def _aviso(o_que: str, erro: Exception) -> None:
    print(para_o_log(f"[deposito-de-um-dia] {o_que}: {_codigo(erro)}"), file=sys.stderr, flush=True)


class Deposito:
    def __init__(self, balde: str, s3: Any) -> None:
        self._balde, self._s3 = balde, s3

    @staticmethod
    def _nome(chave: str, documento: str, pasta: str = PASTA) -> str:
        return f"{pasta}{documento}/{chave.replace('/', '-')}.json"

    def _idade_s(self, objeto: dict[str, Any]) -> float:
        return (dt.datetime.now(dt.UTC) - objeto["LastModified"]).total_seconds()

    def ler(self, chave: str, documento: str) -> dict[str, Any] | None:
        try:
            objeto = self._s3.get_object(Bucket=self._balde, Key=self._nome(chave, documento))
            guardado = json.loads(objeto["Body"].read())
            vale = self._idade_s(objeto) < VALIDADE_S and (guardado.get("situacao", "entregue") == "entregue" or guardado.get("jeito") == JEITO_DE_PROCURAR)
            return guardado if vale else None
        except Exception as erro:  # noqa: BLE001 - sem o guardado, quem chama baixa do portal
            if _codigo(erro) not in ("NoSuchKey", "404"):
                _aviso("nao li", erro)
            return None

    def guardar(self, chave: str, documento: str, resposta: dict[str, Any]) -> bool:
        try:
            self._s3.put_object(Bucket=self._balde, Key=self._nome(chave, documento), ContentType="application/json",
                                Body=json.dumps({**resposta, "jeito": JEITO_DE_PROCURAR}, ensure_ascii=False).encode("utf-8"))
            if "situacao" in resposta:
                self._s3.put_object(Bucket=self._balde, Key=self._nome(chave, documento, VISTOS), ContentType="application/json",
                                    Body=json.dumps({"tem_o_documento": resposta["situacao"] == "entregue", "jeito": JEITO_DE_PROCURAR,
                                                     "forma": (resposta.get("documento") or {}).get("forma")}).encode("utf-8"))
            return True
        except Exception as erro:  # noqa: BLE001 - o texto já está na mão de quem chama
            _aviso("nao guardei", erro)
            return False

    def resposta(self, nome: str) -> dict[str, Any] | None:
        try:
            objeto = self._s3.get_object(Bucket=self._balde, Key=f"{RESPOSTAS}{nome}.json")
            return json.loads(objeto["Body"].read()) if self._idade_s(objeto) < VALIDADE_S else None
        except Exception as erro:  # noqa: BLE001 - sem a guardada, a busca corre
            if _codigo(erro) not in ("NoSuchKey", "404"):
                _aviso("nao li a resposta guardada", erro)
            return None

    def guardar_resposta(self, nome: str, resposta: dict[str, Any]) -> None:
        try:
            self._s3.put_object(Bucket=self._balde, Key=f"{RESPOSTAS}{nome}.json", ContentType="application/json", Body=json.dumps(resposta, ensure_ascii=False).encode("utf-8"))
        except Exception as erro:  # noqa: BLE001 - a resposta já está na mão de quem chama
            _aviso("nao guardei a resposta", erro)

    def _marcar_a_vez(self, vez: str, ate: float, **so_se: str) -> None:
        self._s3.put_object(Bucket=self._balde, Key=f"{VEZES}{vez}.json", ContentType="application/json", Body=json.dumps({"ate": ate}).encode("utf-8"), **so_se)

    def pegar_a_vez_da_resposta(self, vez: str, segundos: float) -> str:
        """Devolve "livre" quando ninguém fez a pergunta hoje, "tomada" quando quem a fez já soltou a vez ou caiu, e vazio quando outra pessoa a está fazendo agora. Sem saber, é "livre":
        quem chama pergunta, como se estivesse só."""
        try:
            try:
                self._marcar_a_vez(vez, time.time() + segundos, IfNoneMatch="*")
                return "livre"
            except Exception as erro:  # noqa: BLE001 - a que já existe pode estar solta ou vencida
                if _codigo(erro) not in OCUPADA:
                    raise
            objeto = self._s3.get_object(Bucket=self._balde, Key=f"{VEZES}{vez}.json")
            if json.loads(objeto["Body"].read())["ate"] >= time.time():
                return ""
            self._marcar_a_vez(vez, time.time() + segundos, IfMatch=objeto["ETag"])
            return "tomada"
        except Exception as erro:  # noqa: BLE001 - outra pessoa a pegou no meio, ou o S3 falhou
            if _codigo(erro) in OCUPADA:
                return ""
            _aviso("nao sei de quem e a vez", erro)
            return "livre"

    def soltar_a_vez_da_resposta(self, vez: str) -> None:
        try:
            self._marcar_a_vez(vez, 0)
        except Exception as erro:  # noqa: BLE001 - ela vence sozinha
            _aviso("nao soltei a vez da resposta", erro)

    def _visto(self, chave: str, documento: str, serve: Callable[[str, str | None], bool]) -> bool | None:
        try:
            objeto = self._s3.get_object(Bucket=self._balde, Key=self._nome(chave, documento, VISTOS))
            visto = json.loads(objeto["Body"].read())
            tem = visto["tem_o_documento"] is True and serve(chave, visto.get("forma"))
            return tem if self._idade_s(objeto) < VALIDADE_DO_VISTO_S and (tem or visto.get("jeito") == JEITO_DE_PROCURAR) else None
        except Exception as erro:  # noqa: BLE001 - sem saber, a busca segue pela forma da compra
            if _codigo(erro) not in ("NoSuchKey", "404"):
                _aviso("nao li o que ja foi visto", erro)
            return None

    def vistos(self, chaves: list[str], documento: str, serve: Callable[[str, str | None], bool] = lambda chave, forma: True) -> dict[str, bool]:
        """Das compras dadas, as que uma consulta anterior já abriu (True) ou não achou o documento (False). As outras não aparecem. `serve` recebe a chave e a
        forma que o documento disse, e o que não serve ao pedido sai como False."""
        if not chaves:
            return {}
        fila = ThreadPoolExecutor(len(chaves))
        pedidos = {fila.submit(self._visto, chave, documento, serve): chave for chave in chaves}
        prontos, _ = wait(pedidos, timeout=ESPERA_DOS_VISTOS_S)
        fila.shutdown(wait=False)
        return {pedidos[p]: p.result() for p in prontos if p.result() is not None}

    def anotar_falha(self, chave: str, documento: str, do_robo: bool = False) -> None:
        try:
            self._s3.put_object(Bucket=self._balde, Key=DO_ROBO if do_robo else self._nome(chave, documento, FALHAS), Body=b"{}")
        except Exception as erro:  # noqa: BLE001 - sem a anotação, a próxima volta tenta de novo
            _aviso("nao anotei a falha", erro)

    def _falhou(self, nome: str) -> bool:
        try:
            return self._idade_s(self._s3.head_object(Bucket=self._balde, Key=nome)) < VALIDADE_DA_FALHA_S
        except Exception as erro:  # noqa: BLE001 - sem saber, vale tentar
            if _codigo(erro) not in ("NoSuchKey", "404"):
                _aviso("nao li a falha", erro)
            return False

    def robo_recusado(self) -> bool:
        """O portal disse há pouco que o robô pede demais, ou pediu a verificação de que é gente."""
        return self._falhou(DO_ROBO)

    def que_falharam(self, chaves: list[str], documento: str) -> set[str]:
        """Das compras dadas, as que não abriram há pouco. São todas, quando o portal recusou o robô."""
        if not chaves:
            return set()
        fila = ThreadPoolExecutor(len(chaves) + 1)
        pedidos = {fila.submit(self._falhou, nome): quais for nome, quais in
                   [(DO_ROBO, chaves), *((self._nome(c, documento, FALHAS), [c]) for c in chaves)]}
        prontos, _ = wait(pedidos, timeout=ESPERA_DOS_VISTOS_S)
        fila.shutdown(wait=False)
        return {c for p in prontos if p.result() for c in pedidos[p]}

    def outra_espera(self, de_quem: str) -> bool:
        """Outra página, com outras compras, pediu a vez há pouco e não a conseguiu?"""
        try:
            objeto = self._s3.get_object(Bucket=self._balde, Key=RECADO)
            return self._idade_s(objeto) < VALIDADE_DO_RECADO_S and json.loads(objeto["Body"].read()).get("de") != de_quem
        except Exception as erro:  # noqa: BLE001 - sem saber, a preparação segue
            if _codigo(erro) not in ("NoSuchKey", "404"):
                _aviso("nao li o recado", erro)
            return False

    def pegar_a_vez(self, de_quem: str = "") -> bool:
        pegou = self._pegar_a_vez()
        if not pegou:
            try:
                self._s3.put_object(Bucket=self._balde, Key=RECADO, Body=json.dumps({"de": de_quem}).encode("utf-8"))
            except Exception as erro:  # noqa: BLE001 - sem o recado, espera-se a volta inteira da outra
                _aviso("nao deixei o recado", erro)
        return pegou

    def _pegar_a_vez(self) -> bool:
        for _ in range(2):
            try:
                self._s3.put_object(Bucket=self._balde, Key=VEZ, Body=b"{}", IfNoneMatch="*")
                return True
            except Exception as erro:  # noqa: BLE001 - ocupada, ou o S3 falhou: nos dois casos não se prepara nada
                if _codigo(erro) not in OCUPADA:
                    _aviso("nao peguei a vez", erro)
                    return False
            try:
                if self._idade_s(self._s3.head_object(Bucket=self._balde, Key=VEZ)) < VALIDADE_DA_VEZ_S:
                    return False
                self.soltar_a_vez()   # a vez de uma chamada que caiu
            except Exception as erro:  # noqa: BLE001 - a vez foi solta entre os dois pedidos: tenta de novo
                if _codigo(erro) not in ("NoSuchKey", "404"):
                    return False
        return False

    def soltar_a_vez(self) -> None:
        try:
            self._s3.delete_object(Bucket=self._balde, Key=VEZ)
        except Exception as erro:  # noqa: BLE001 - ela vence sozinha
            _aviso("nao soltei a vez", erro)
