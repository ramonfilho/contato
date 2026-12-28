"""O sistema de verdade, com contas de teste que nascem na tela Usuários e somem no fim.

Entrada: a pasta da última prova no ar, em QA_PROVA_NO_AR, que tem o prova.py com a entrada do setor de compras, o cadastro pela tela e a limpeza. As senhas ficam só na memória.
O que acontece: confere que não há dado de teste de outra prova, cria as contas de CONTAS, anota cada compra aberta e, no fim, apaga tudo pela operação do sistema e compara com o retrato de antes.
Saída: `NoAr`, com `raiz`, `chave(quem)`, `numeros` e `apaga()`. Quem chama precisa da liberação do chat, porque a prova grava no banco do ar antes de limpar."""
from __future__ import annotations

import importlib.util
import os
import secrets
import sys
from pathlib import Path

PADRAO = "/Users/ramonmoreira/Desktop/empregabilidade/estrategia/escritorio_2026-10/dados/prova_no_ar_lote33_2026-12-28"
CONTAS = (("saude", "Pessoa da Saúde", "secretaria", "Municipal de Saúde", ()), ("educacao", "Pessoa da Educação", "secretaria", "Municipal de Educação", ()),
          ("central", "Pessoa das Compras", "central", "", ()), ("aprova", "Pessoa que aprova", "secretaria", "Municipal de Saúde", ("estudo", "termo")),
          ("aprova_educacao", "Pessoa que aprova na Educação", "secretaria", "Municipal de Educação", ("estudo", "termo")), ("bloqueada", "Pessoa bloqueada", "secretaria", "Municipal de Saúde", ()))


def _da_prova():
    pasta = Path(os.environ.get("QA_PROVA_NO_AR", PADRAO))
    sys.path.insert(0, str(pasta))
    spec = importlib.util.spec_from_file_location("prova_no_ar", pasta / "prova.py")
    prova = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prova)
    return prova


class NoAr:
    onde = "ar"

    def __init__(self, navegador) -> None:
        if os.environ.get("QA_NO_AR") != "sim":
            sys.exit("PAREI: a prova no ar cria contas e compras de teste. Peça a liberação do chat e rode com QA_NO_AR=sim.")
        self.b, self.numeros, self.contas = _da_prova(), {}, {}
        self.raiz = self.b.SITE
        if self.b.comeca() is None:
            sys.exit("PAREI: o banco do ar tem dado de outra prova, ou está numa versão antiga. Nada foi criado.")
        sessao, *_ = self.b.r.entrar()
        try:
            central = self.b.Pessoa(navegador, self.b.Conta("qa_contas"), "central", cookie=sessao.cookie)
            for apelido, nome, papel, secretaria, aprova in CONTAS:
                email, senha = f"qa-{apelido}-{secrets.token_hex(3)}@teste.invalid", secrets.token_urlsafe(18)
                central.pg.goto(self.raiz + "/usuarios")
                self.b.cadastra(central, nome + self.b.DE_TESTE, email, senha, papel, secretaria, aprova)
                self.contas[apelido] = (email, senha)
            central.ctx.close()
        except BaseException:
            self.apaga()      # a conta criada antes do erro não fica no ar
            raise
        finally:
            sessao.fechar()

    def aberta(self, numero: int) -> None:
        """Anota a compra que a prova abriu, para a limpeza conferir que ela saiu."""
        processos = self.b.r.banco("processo.listar", usuario_id=self.b.r.CENTRAL_QUE_CRIA)["processos"]
        referencia = next((x["referencia"] for x in processos if x["id"] == numero), "")
        self.b.r.anotar({"evento": "pedido_de_teste_aberto", "hora": self.b.r.agora(), "id": numero, "referencia": referencia})

    def processos(self) -> int:
        return len(self.b.r.banco("processo.listar", usuario_id=self.b.r.CENTRAL_QUE_CRIA)["processos"])

    def chave(self, quem: str) -> tuple[str, str]:
        return self.contas[quem]

    def apaga(self) -> None:
        if self.b.p.limpar():
            print("ATENÇÃO: a limpeza do ar não fechou. Veja acima o que ficou e apague antes de terminar.", file=sys.stderr)
