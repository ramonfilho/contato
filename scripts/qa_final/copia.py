"""A cópia do Mac: o sistema inteiro da pasta do código num endereço deste computador, sobre um banco que nasce e morre com a prova.

Entrada: a variável CONTATO_TESTE_BANCO_URL e, se quiser, o nome de uma cópia da base do dia (--base) no mesmo Postgres. Sem ela o banco é inventado.
O que acontece: parte da casa da prova das telas (scripts/prova_das_telas/casa.py), com o redator de exemplo ligado, e acrescenta uma compra de cada secretaria parada em cada etapa,
quem aprova, uma conta bloqueada e um serviço no catálogo. A palavra de MARCAS só existe nas compras daquela secretaria: achá-la na tela de outra prova o vazamento.
Saída: `Copia`, com `raiz`, `chave(quem)`, `numeros` e `quebra`, que diz o que está fora do ar agora."""
from __future__ import annotations

import os
import sys

import casa as da_prova

from contato import acesso_do_piloto as acesso
from contato import nuvem, pesquisa_de_precos, redator_de_exemplo
from contato import tela_do_documento as documento
from contato import tela_do_piloto as tela
from tests import test_busca_e_custo_do_piloto as do_plano
from tests import test_compra_em_andamento as caminho
from tests.test_compras_para_escolher import _compra

try:
    from contato import modelo  # quem chama a inteligência artificial. Sem o pacote dela neste Mac, nada a chama
except ModuleNotFoundError:
    modelo = None

MARCAS = {"saude": "zarcão", "educacao": "jequitibá"}
PARADAS = ("estudo-tecnico", "pesquisa-de-precos", "termo-de-referencia", "requisicao", "edital", "aprovacoes", "pronto")
MAIS_GENTE = (("aprova", "Zilda Lima", "saude"), ("aprova_educacao", "Zeca Reis", "educacao"), ("bloqueada", "Zélia Souza", "saude"))      # nomes do fim do alfabeto, para a lista de usuários da prova das telas continuar na mesma página
SERVICOS = ("PRESTAÇÃO DE SERVIÇOS DE LIMPEZA E CONSERVAÇÃO", "MANUTENÇÃO DE ELEVADORES")
ERROS_DA_IA = {"fora": "Error code: 529 - overloaded_error: Overloaded", "sem_credito": "Error code: 400 - Your credit balance is too low to access the Anthropic API", "demora": "Request timed out."}


def _semear_mais(con, numeros: dict) -> dict:
    fonte, original = tela.fonte_direta(con), caminho.certo
    quem = {linha["email"].split("@")[0]: linha["id"] for linha in con.execute("SELECT id, email FROM usuario WHERE email LIKE '%@prova.invalid'").fetchall()}
    for codigo, descricao in enumerate(SERVICOS, 901):
        con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) VALUES ('servico', %s, %s, 9, 'SERVIÇOS', 'ativo', '2026-12-20') "
                    "ON CONFLICT DO NOTHING", (codigo, descricao))
    for n, objeto in enumerate(("Contratação de empresa para limpeza e conservação predial das unidades de saúde", "Serviço mensal de limpeza e conservação das escolas municipais"), 31):
        _compra(con, n, objeto, tipos=("estudo_tecnico", "termo_de_referencia", "edital"))
    _compra(con, 33, "Aquisição de papel sulfite A4 para as unidades de saúde, com os documentos", tipos=("estudo_tecnico", "termo_de_referencia", "edital"))
    con.execute("INSERT INTO plano_anual_de_contratacoes (id_pca, cnpj_orgao, ano, total_de_itens, valor_total, lido_em, conferido_em) VALUES ('PCA-QA/2026', %s, 2026, 2, 0, %s, %s)",
                (do_plano.ORGAO, do_plano.AGORA, do_plano.AGORA))
    for n, (secretaria, nome) in enumerate((("saude", "Secretaria Municipal de Saúde"), ("educacao", "Secretaria Municipal de Educação")), 1):      # a linha do plano de cada uma, com a palavra dela
        do_plano._plano(con, n, "PCA-QA/2026", f"Papel sulfite a4 {MARCAS[secretaria]} para o ano", 900000, secretaria, nome)
    caminho.certo = lambda op, **campos: fonte._chamar(op, campos)
    try:
        for secretaria, marca in MARCAS.items():
            for parada in PARADAS:
                itens = [{"tipo": None, "codigo": None, "quantidade": "1000", "texto": f"papel sulfite a4 {marca}", "unidade": "unidade"}]
                compra = fonte.abrir_pedido(quem[secretaria], secretaria, itens, f"qa{secretaria}{parada}")["id"]
                caminho.ate(quem[secretaria], quem["central"], compra, parada)
                numeros[f"{secretaria}:{parada}"] = compra
            enviada = fonte.abrir_pedido(quem[secretaria], secretaria, [{"tipo": None, "codigo": None, "quantidade": "1000", "texto": f"papel sulfite a4 {marca}", "unidade": "unidade"}], f"qa{secretaria}enviado")["id"]
            caminho.ate(quem[secretaria], quem["central"], enviada, "estudo-tecnico")
            caminho.escrever(quem[secretaria], enviada, "estudo_tecnico")
            caminho.andar(quem[secretaria], enviada, "estudo-tecnico", "enviou", "secretaria")
            numeros[f"{secretaria}:enviado"] = enviada      # o estudo técnico enviado, à espera de quem aprova
    finally:
        caminho.certo = original
    for apelido, nome, secretaria in MAIS_GENTE:
        acesso.criar_usuario(con, prefeitura="contagem", email=f"{apelido}@prova.invalid", nome=nome, papel="secretaria", secretaria=secretaria, senha_clara=da_prova.SENHA)
    novos = {linha["email"].split("@")[0]: linha["id"] for linha in con.execute("SELECT id, email FROM usuario WHERE email LIKE '%@prova.invalid'").fetchall()}
    for apelido, _, secretaria in MAIS_GENTE[:2]:      # nomeada depois de as compras andarem, porque com alguém nomeado o setor de compras deixa de aprovar
        acesso.nomear_aprovador(con, novos["central"], novos[apelido], tipos=["estudo_tecnico", "termo_de_referencia"], secretaria=secretaria)
    return numeros | {f"usuario:{k}": v for k, v in novos.items()}


def _so_a_gente(con) -> dict:
    """Na cópia da base do dia o catálogo, as compras e os preços são os de verdade, e entram só as pessoas da prova."""
    acesso.semear_cadastro(con, acesso.carregar_cadastro())
    for apelido, (nome, papel, secretaria) in da_prova.PESSOAS.items():
        acesso.criar_usuario(con, prefeitura="contagem", email=f"{apelido}@prova.invalid", nome=nome, papel=papel, secretaria=secretaria, senha_clara=da_prova.SENHA)
    return {}


class Copia(da_prova.Casa):
    onde = "copia"

    def __init__(self, base: str = "") -> None:
        self.base, self.quebra, self.perde_a_resposta, self.fora_do_ar = base, "", 0, False
        semear, preparar = da_prova._semear, pesquisa_de_precos.pesquisar
        os.environ[documento.VARIAVEL_DO_EXEMPLO] = "1"
        redator_de_exemplo.LIGACAO.update(chamar=self._do_redator, pausa_s=0.12)

        def tudo(con) -> dict:
            if base:
                return _so_a_gente(con)
            numeros = semear(con)
            pesquisa_de_precos.pesquisar = redator_de_exemplo.precos_de_exemplo
            return _semear_mais(con, numeros)
        da_prova._semear = tudo
        try:
            super().__init__()
        finally:
            da_prova._semear = semear
        if base:
            pesquisa_de_precos.pesquisar = preparar
        for onde, nome in ((nuvem, "invocar"), *([(modelo, "chamar")] if modelo else [])):
            setattr(onde, nome, lambda *a, _antes=getattr(onde, nome), **k: self._ou_quebra(_antes, *a, **k))      # noqa: B008

    def _administra(self, comando: str) -> None:
        super()._administra(comando + (f" TEMPLATE {self.base}" if self.base and comando.startswith("CREATE") and comando.endswith("_molde") and "TEMPLATE" not in comando else ""))

    def _ou_quebra(self, chama, *a, **k):
        if self.quebra:
            raise nuvem.NuvemErro(ERROS_DA_IA[self.quebra])
        return chama(*a, **k)

    def _nao_responde(self, *_a, **_k):
        raise tela.FonteIndisponivel("a prova desligou o banco")

    def _do_redator(self, op, argumentos, leitura_s=None):
        """O que o redator de exemplo grava. Com a inteligência artificial fora, a parte que ele escreveria não chega."""
        if self.quebra and "parte" in str(op):
            raise nuvem.NuvemErro(ERROS_DA_IA[self.quebra])
        with self.vez:
            return self.fonte._chamar(op, argumentos)

    def _atende(self, h) -> None:
        if self.fora_do_ar and "/static/" not in h.path:      # o banco parou de responder, e a tela continua de pé
            with self.vez:
                antes, self.fonte._chamar = self.fonte._chamar, self._nao_responde
                try:
                    return super()._atende(h)
                finally:
                    self.fonte._chamar = antes
        if h.command == "POST" and self.perde_a_resposta:      # o sistema atende o envio, e a resposta se perde no caminho
            self.perde_a_resposta -= 1
            h.wfile = open(os.devnull, "wb")                   # noqa: SIM115 - o http.server fecha este arquivo no fim do pedido
            h.close_connection = True
        super()._atende(h)

    def processos(self) -> int:
        with self.vez:
            return len(self.fonte._chamar("processo.listar", {"usuario_id": self.numeros["usuario:central"]})["processos"])

    def so_o_exemplo(self) -> bool:
        return not os.environ.get(documento.VARIAVEL_DO_REDATOR)

    def chave(self, quem: str) -> tuple[str, str]:
        return f"{quem}@prova.invalid", da_prova.SENHA

    def apaga(self) -> None:
        self.fecha()
        print("a cópia do Mac foi apagada com o banco dela", file=sys.stderr)
