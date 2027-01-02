"""A tela do piloto de compras: login e senha, e a navegação em cascata prefeitura, setor de compras e sistema (passo 5).

Entrada: um pedido HTTP no formato do endereço de função da AWS (rawPath, método, cookies, corpo), vindo do site das
prefeituras, que repassa o caminho /prefeituras/compras/ a esta função.
Processamento: a tela não abre o banco. Ela pede tudo à função do banco do piloto, pelas operações acesso.entrar,
acesso.cascata e acesso.processos (contato/lambdas/banco.py), e por isso o que cada pessoa vê é o que a regra de acesso por
secretaria (contato/acesso_do_piloto.py) devolve. A sessão é um cookie assinado (HMAC-SHA256) com o número do usuário e a
validade, só HTTPS, sem acesso por JavaScript. O segredo da assinatura vem da variável CONTATO_TELA_SEGREDO e nunca tem
valor padrão: sem ele a tela responde 503.
Saída: páginas HTML com a aparência da Bring Data (contato/tela_visual.py, folhas e script em contato/tela_estatica/, servidos
pela própria tela em /static/). O plano anual vem de uma fonte com `itens(secretarias)`: por enquanto os dados de exemplo
(contato/tela_exemplo.py), porque o banco do piloto ainda não guarda o plano.

Rotas, a partir do caminho base (padrão /prefeituras/compras):
  GET  /entrar            formulário de login
  POST /entrar            confere e-mail e senha, abre a sessão e leva à página inicial
  POST /sair              apaga o cookie da sessão (com o token do formulário da sessão, que a casca de toda página põe no botão Sair)
  GET  /                  a cascata do usuário: prefeitura, setor de compras e os quatro sistemas
  GET  /plano-anual       o painel do plano anual (filtros, tabela, resumo), com ?ano, secretaria, situacao, vmin, vmax, q, ordem, dir, pagina
  GET  /plano-anual/<n>   o detalhe de uma compra (404 igual para o que não existe e para o que é de outra secretaria)
  GET  /plano-anual/exportar  a tabela filtrada em planilha (CSV)
  GET  /busca?q=          a busca geral (plano anual, compras, contratos e documentos), só no que o usuário pode ver (busca.buscar da função do banco), com ?tipo e ?pagina
  GET  /pedido            o pedido em texto livre: a secretaria escreve o que precisa e a quantidade, o sistema encaixa cada linha no item do catálogo e mostra (POST com acao=linha), e ela abre (POST, 303 para /processos?aberto=1)
  GET  /compras           as compras que o usuário vê, com a etapa e de quem é a vez. É também a página inicial (/) e o endereço antigo (/processos). Toda compra começa em /pedido.
                          Com ?processo=<n>&painel=etapas, historico ou documentos, a lista abre com esse painel aberto naquela compra
  GET  /compra?processo=<n>  a página da compra: as 9 etapas, o próximo passo, o histórico e os itens (contato/tela_da_compra.py). Com &painel=, só o painel, para a lista. POST envia, aprova, devolve e anota
  GET  /documento?processo=<n>&tipo=<t>  um documento por partes (contato/tela_do_documento.py). POST manda escrever, corrige, envia, aprova e devolve
  GET  /precos?processo=<n>  a pesquisa de preços da compra (contato/tela_dos_precos.py)
  GET  /compras-parecidas?processo=<n>  as 3 compras parecidas de Contagem para escolher o modelo do documento, ou a escolha já feita (com &lista=1, que o tela.js põe no
                              clique, a página já vem com a lista. POST procura de novo, procura em outros órgãos, escolhe ou segue sem modelo)
  GET  /fornecedores      as empresas que já venderam para a prefeitura, com os contratos de cada uma, com ?q, ordem, pagina (fornecedores.listar da função do banco)
  GET  /fornecedores?empresa=<CNPJ>  os contratos dessa empresa em outros órgãos, buscados na hora no banco da captação (com pedaco=1, só o pedaço que a aba põe na empresa aberta)
  GET  /usuarios          os usuários e o formulário de cadastro, do perfil central e de quem ele autorizou na secretaria (POST cadastra ou muda, 303 de volta)
  GET  /custo-ia          o relatório de custo de IA, só do usuário com a permissão ve_custo (a Bring Data) (chamadas_de_ia.relatorio), com /custo-ia/exportar em planilha
  GET  /static/<arquivo>  folhas, script, fonte e logos (sem login)
O handler da função só atende pedido que traz o cabeçalho x-repasse-bring com o segredo do repasse (CONTATO_TELA_REPASSE), que o site
das prefeituras acrescenta ao repassar o caminho. Sem o cabeçalho, ou com a variável vazia, responde 403.
Tudo o mais responde 404, e página que exige login sem sessão leva a /entrar. Sistema que ainda não está pronto não aparece no menu.

Fora do endereço, a função atende duas chamadas da própria nuvem, que só chegam pela API da Lambda, com a permissão do IAM: o toque do
agendador ({"toque": "compras"}, que só mantém a função acordada) e, desde 22/12/2026 (item 0.1.4, Decisão 91), a operação direta
{"op": "base_de_leitura.buscar", "usuario_id", "tipo", "objeto", "limite"}: a busca da base de leitura do redator com o vetor de sentido
do pedido, que a tela pede à função do modelo aberto carga-mapa-compras-sentido (contato/vetor_de_sentido.py, Decisão 118), porque a
função do banco fica na rede privada, sem internet.
Desde a Decisão 110 (22/12/2026) a mesma operação passa pelo juiz (contato/juiz_da_base_de_leitura.py): o modelo barato lê as 10
compras de Contagem mais perto do pedido e escolhe a que compra a mesma coisa, ou "nenhuma", e a escolha dele manda no sinal. O evento
pode trazer "juiz": false para a busca sair sem ele (a comparação da prova cega).
O evento do endereço traz sempre requestContext e rawPath, e por isso quem chega pela internet nunca monta nenhuma das duas.
"""
from __future__ import annotations

import base64
import copy
import csv
import hashlib
import hmac
import importlib
import io
import json
import os
import random
import re
import secrets
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, parse_qsl, unquote, urlencode, urlsplit

from contato import (
    nuvem,  # chamadas_de_ia e cotacao_dolar entram dentro das funções do custo: arrastam o psycopg, que a partida a frio paga
    toque,
)
from contato import tela_exemplo as exemplo
from contato import tela_visual as visual
from contato.caracteres_dos_campos import SOMEM, VIRAM_ESPACO, expressao
from contato import aviso_de_lentidao, envio_unico, ia_sem_resposta, registro_de_acesso, toque
from contato.porta_do_cpf import para_o_log


def __getattr__(nome: str) -> Any:
    """`tela.chamadas_de_ia` e `tela.cotacao_dolar` continuam existindo para quem os lê (os testes), mas só são importados na primeira
    leitura: a partida a frio da função não paga o psycopg que eles trazem."""
    if nome in ("chamadas_de_ia", "cotacao_dolar"):
        return importlib.import_module(f"contato.{nome}")
    raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")


VARIAVEL_SEGREDO = "CONTATO_TELA_SEGREDO"
VARIAVEL_BASE = "CONTATO_TELA_BASE"
VARIAVEL_FUNCAO = "CONTATO_TELA_FUNCAO_BANCO"
VARIAVEL_DO_CREDITO = "CONTATO_TELA_PARAMETRO_DO_CREDITO"      # o nome do parâmetro da chave que o redator usa: o crédito fica ao lado dele (contato/gasto_da_chave.py)
VARIAVEL_REPASSE = "CONTATO_TELA_REPASSE"
CABECALHO_DO_REPASSE = "x-repasse-bring"
BASE_PADRAO = "/prefeituras/compras"
COOKIE = "sessao_compras"
VALIDADE_SEGUNDOS = 8 * 3600
TAMANHO_MAXIMO_DO_CORPO = 4096
# a lista assinada das compras de outros órgãos volta no formulário com até 15 delas (a maior de 400 listas teve 4.177, em 25/12/2026), e o texto da procura
# vai junto: 2.000 letras, que com acento ocupam 6 cada uma no envio
TAMANHO_DA_LISTA_DAS_COMPRAS = 16384
# quatro textos de até 500 letras por linha do pedido, e uma letra com acento ocupa 6 no envio
TAMANHO_DA_LINHA_DO_PEDIDO = 5 * 500 * 6 + 200
# A limpeza de todo campo que a pessoa escreve, num lugar só: _campos a aplica na entrada, e nenhuma tela limpa campo por conta própria. O caractere que
# não aparece some, e o que vale por espaço (controle, quebra de linha, U+00A0, U+FEFF) vira um espaço só, fora das pontas. A lista dos dois está em
# contato/caracteres_dos_campos.py, e a página usa a mesma, porque a página e o servidor comparam o texto do pedido.
INVISIVEIS, ESPACOS = expressao(SOMEM), expressao(VIRAM_ESPACO, "+")
CAMPOS_CRUS = frozenset({"senha", "senha2", "senha_atual"})      # a senha é conferida letra por letra: limpar mudaria a senha de quem a criou com esse caractere
TEMPO_DO_COMPLEMENTO_S, TOKENS_DO_COMPLEMENTO = 20.0, 1500      # o pensamento conta nos tokens da resposta, que mede de 100 a 900. quanto o modelo tem para ordenar as opções da verba. A página já está aberta, e a pessoa não espera por ele
# o texto de uma parte de documento tem parágrafos e listas: cada linha dele é limpa como os outros campos, e a quebra de linha fica
CAMPOS_COM_LINHAS = frozenset({"texto_da_parte", "texto_da_liberacao", "escrito"})
ROTA_COM_ARQUIVO, ARQUIVO_MAXIMO = ("/precos", "/liberacoes"), 4_000_000      # bytes. A AWS recusa envio de mais de 6 MB, e o arquivo vai ao banco em base64, um terço maior
TEXTO_NO_ENVIO_COM_ARQUIVO = 200_000     # bytes de um campo de texto que vai junto do arquivo, como o parecer colado
TEXTOS_POR_CONSULTA = 5                  # pedido.encaixar aceita até 10. Cinco por vez, em chamadas ao mesmo tempo, porque em fila vinte linhas compridas passavam de 4 s (27/12/2026)
CONSULTAS_AO_MESMO_TEMPO = 4
PADRAO_SLUG = re.compile(r"^[a-z][a-z0-9-]{1,59}$")
CABECALHOS = {
    "content-type": "text/html; charset=utf-8",
    "cache-control": "no-store",
    "x-frame-options": "DENY",
    "x-content-type-options": "nosniff",
    "referrer-policy": "same-origin",
    "strict-transport-security": "max-age=31536000",      # por um ano o navegador nem tenta o endereço sem cifra. Sem includeSubDomains: os outros sites decidem por si
    "content-security-policy": ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; font-src 'self'; "
                                "form-action 'self'; frame-ancestors 'none'"),
}
PASTA_ESTATICA = Path(__file__).parent / "tela_estatica"
ESTATICOS = {"govbr.css": "text/css; charset=utf-8", "tema-bring.css": "text/css; charset=utf-8", "tela.css": "text/css; charset=utf-8",
             "interface.css": "text/css; charset=utf-8", "interface.js": "text/javascript; charset=utf-8", "interface-ajustes.js": "text/javascript; charset=utf-8",
             "tela.js": "text/javascript; charset=utf-8", "compra.css": "text/css; charset=utf-8", "compra.js": "text/javascript; charset=utf-8", "sora-400-latin.woff2": "font/woff2", "sora-400-latin-ext.woff2": "font/woff2",
             "logo-branca-bring.svg": "image/svg+xml", "logo-azul-escura-bring.svg": "image/svg+xml"}
CASCATA_SEGUNDOS = 60  # quanto a cascata de um usuário fica em memória (a lista de secretarias não muda no meio de uma visita)
FUSO_DO_BRASIL = timezone(timedelta(hours=-3))
PADRAO_PASSO = re.compile(r"^[a-z][a-z0-9_]{1,39}$")


class FonteIndisponivel(RuntimeError):
    """A função do banco do piloto não respondeu, ou respondeu recusando."""


class SemAcesso(FonteIndisponivel):
    """Quem pede não pode mais usar o sistema: o acesso foi bloqueado, ou a senha foi trocada depois de esta sessão abrir. A tela fecha a sessão e leva à entrada."""


class SemVaga(FonteIndisponivel):
    """O prazo acabou com todas as cópias da função do banco, ou todas as conexões, ocupadas. A operação não rodou, e nada foi gravado."""


class EnvioJaGravado(Exception):
    """O banco já tinha gravado este envio, e a resposta da primeira vez se perdeu. A tela mostra o que ficou gravado."""


FUNCAO_ANTIGA = "' fora de ["                       # o que a função do banco responde pela operação que ela ainda não tem
BANCO_CHEIO = "too many connections"               # a função não achou vaga no banco: a operação não rodou, e a página espera e pede de novo
ESPERA_NA_LINHA_S = {"linha": 5.0, "escolher": 1.5}      # a página larga estas duas antes das outras (tela.js, aos 8 e aos 5 s). Sem vaga até aqui, a busca nem começa: ninguém a leria
ESPERA_PELOS_PRECOS_S = 5.0      # quanto a página dos preços espera vaga para pesquisar sozinha. Depois disto ela abre com o que há, e o compra.js pede o resto em seguida
PRAZO_DA_FILA_S = 22.0                            # quanto a página inteira espera vaga, somando as chamadas. A função da tela tem 30 s
FORMATO_RECUSADO = "EventoInvalido"      # a função do banco recusou os campos do pedido antes de rodar
FORA_DO_CADASTRO = "usuario fora do cadastro"      # o que a função do banco responde por quem não existe ou está bloqueado (acesso_do_piloto.usuario_por_id)


class Fonte:
    """Quem responde às três operações. `chamar(op, argumentos)` devolve o resultado da operação da função do banco. A operação que tem prazo
    próprio manda também `leitura_s`, quantos segundos a tela espera a resposta.
    Com `guardar_cascata_segundos` maior que zero, a cascata de cada usuário (a lista das secretarias, os sistemas) fica em memória
    esse tempo, e o login já a traz junto (uma chamada ao banco em vez de duas). Quem grava algo que muda a cascata chama
    `esquecer_cascata`."""

    def __init__(self, chamar: Callable[[str, dict], Any], guardar_cascata_segundos: float = 0, relogio: Callable[[], float] = time.monotonic,
                 disparar: Callable[[str, dict], None] | None = None):
        self._chamar = self._com_o_numero(chamar)
        self.envio: str | None = None      # o número do envio da pessoa que esta cópia está atendendo
        self._disparar = disparar          # manda gravar sem esperar. Sem ele nada fica guardado, e é assim que a bancada mede o modelo
        self._guardar = guardar_cascata_segundos
        self._relogio = relogio
        self._cascatas: dict[int, tuple[float, dict]] = {}
        self._adiantada: tuple[str, str, Any] | None = None      # a lista que veio junto com os acessos, até a página a pedir

    def _com_o_numero(self, chamar: Callable[..., Any]) -> Callable[..., Any]:
        """Cada gravação leva o número do envio da pessoa, e o banco grava o mesmo envio uma vez só (contato/envio_unico.py)."""
        def com(op: str, argumentos: dict, **mais: Any) -> Any:
            if self.envio is None or op not in envio_unico.GRAVACOES:
                return chamar(op, argumentos, **mais)
            resposta = chamar(op, {**argumentos, "envio": self.envio}, **mais)
            if isinstance(resposta, dict) and resposta.get("repetido") is True:
                raise EnvioJaGravado(op)
            return resposta
        return com

    def comecar(self, envio: str | None) -> None:
        """No começo de cada pedido: a lista e o número de uma pessoa nunca chegam a outra."""
        self._adiantada, self.envio = None, envio

    def _pedir(self, op: str, argumentos: dict) -> Any:
        """A resposta que já veio junto com os acessos, uma vez só, ou a chamada."""
        adiantada, self._adiantada = self._adiantada, None
        if adiantada is not None and adiantada[:2] == (op, json.dumps(argumentos, sort_keys=True)):
            return adiantada[2]
        return self._chamar(op, argumentos)

    def adiantar(self, usuario_id: int, op: str, argumentos: dict) -> None:
        """Sem os acessos da pessoa guardados nesta cópia, eles e a lista da página vêm numa chamada só (27/12/2026, Decisão 306). Eram duas, e a dos
        acessos levou 112 das 142 recusas da medida. A página continua conferindo a sessão nos acessos antes de usar a lista."""
        guardada = self._cascatas.get(usuario_id)
        if not self._guardar or (guardada is not None and guardada[0] > self._relogio()):
            return
        try:
            juntas = self._chamar("acesso.cascata_e_pagina", {"usuario_id": usuario_id, "lista": op, "argumentos": argumentos})
        except SemAcesso:
            raise
        except FonteIndisponivel as erro:
            if "acesso.cascata_e_pagina" in str(erro) and FUNCAO_ANTIGA in str(erro):     # nos segundos da publicação
                return
            raise
        self._cascatas[usuario_id] = (self._relogio() + self._guardar, juntas["cascata"])
        if "pagina" in juntas:                              # a lista recusada fica para a página pedir e tratar como sempre
            self._adiantada = (op, json.dumps(argumentos, sort_keys=True), juntas["pagina"])

    _pediu = _da_copia = False         # neste pedido: o banco já conferiu a sessão, e o acesso saiu da cópia guardada

    def na_sessao(self, usuario_id: int, aberta_em: int) -> Fonte:
        """Esta fonte no pedido de quem está dentro do sistema. Cada chamada leva de quem é a sessão e quando ela abriu, e a função do banco recusa na hora a de antes da troca da
        senha, sem esperar a cópia guardada do acesso vencer. A cópia guardada é a mesma. A entrada não leva a sessão velha que estiver no navegador."""
        outra = copy.copy(self)

        def chamar(op: str, argumentos: dict, **mais: Any) -> Any:
            if op in ("acesso.entrar", "ping") or op.startswith("senha."):      # quem esqueceu a senha não depende da sessão velha do navegador
                return self._chamar(op, argumentos, **mais)
            outra._pediu = True
            try:
                return self._chamar(op, {**argumentos, "sessao": {"usuario_id": usuario_id, "aberta_em": aberta_em}}, **mais)
            except Exception as erro:  # noqa: BLE001 - sobe logo abaixo
                # na publicação a tela troca uns 11 segundos antes da função do banco, e a de antes recusa o campo que não conhece, sem rodar nada
                if FORMATO_RECUSADO not in f"{type(erro).__name__}: {erro}":
                    raise
            return {"vale": None} if op == "acesso.sessao" else self._chamar(op, argumentos, **mais)
        outra._chamar = chamar
        return outra

    def conferir_sessao(self) -> None:
        """A página que saiu só da cópia guardada, sem pedir nada ao banco, pergunta se a sessão ainda vale."""
        if self._da_copia and not self._pediu:
            self._chamar("acesso.sessao", {})

    def chamar(self, op: str, argumentos: dict) -> Any:
        """Uma operação da função do banco, para quem escreve um documento pela ordem do contrato (contato/documentos_do_processo.py)."""
        return self._chamar(op, argumentos)

    def entrar(self, email: str, chave: str) -> dict:
        if not self._guardar:
            return self._chamar("acesso.entrar", {"email": email, "chave": chave})
        try:
            retorno = self._chamar("acesso.entrar", {"email": email, "chave": chave, "com_cascata": True})
        except FonteIndisponivel as erro:
            if "acesso.entrar recebe so" not in str(erro):
                raise
            return self._chamar("acesso.entrar", {"email": email, "chave": chave})  # função do banco antiga: recusou antes de rodar
        if retorno.get("entrou") is True and isinstance(retorno.get("cascata"), dict):
            self._cascatas[retorno["usuario"]["id"]] = (self._relogio() + self._guardar, retorno.pop("cascata"))
        return retorno

    def cascata(self, usuario_id: int) -> dict:
        guardada = self._cascatas.get(usuario_id)
        if guardada is not None and guardada[0] > self._relogio():
            self._da_copia = True
            return copy.deepcopy(guardada[1])
        dados = self._chamar("acesso.cascata", {"usuario_id": usuario_id})
        if self._guardar:
            self._cascatas[usuario_id] = (self._relogio() + self._guardar, copy.deepcopy(dados))
        return dados

    def esquecer_cascata(self, usuario_id: int | None = None) -> None:
        """Descarta a cascata guardada de um usuário (ou de todos), para a próxima página buscá-la de novo no banco."""
        if usuario_id is None:
            self._cascatas.clear()
        else:
            self._cascatas.pop(usuario_id, None)

    def no_ar(self) -> None:
        """Levanta FonteIndisponivel quando a função do banco ou o banco não respondem."""
        self._chamar("ping", {})

    def processos(self, usuario_id: int, sistema: str) -> dict | None:
        return self._chamar("acesso.processos", {"usuario_id": usuario_id, "sistema": sistema})

    def usuarios(self, usuario_id: int) -> dict:
        """Os usuários da prefeitura de quem pede (só o central recebe a lista: para os outros volta listou=False)."""
        return self._chamar("acesso.usuarios", {"usuario_id": usuario_id})

    def criar_usuario(self, usuario_id: int, dados: dict) -> dict:
        """Cadastra um usuário na prefeitura de quem pede. O banco recusa quem não é central (motivo negado) e e-mail repetido."""
        return self._chamar("acesso.criar_usuario", {"usuario_id": usuario_id, **dados})

    def mudar_usuario(self, usuario_id: int, alvo_id: int, mudanca: dict) -> dict:
        """Uma mudança num usuário: o poder de criar acessos, o bloqueio ou a senha. O banco decide se quem pede alcança o alvo."""
        return self._chamar("acesso.mudar_usuario", {"usuario_id": usuario_id, "alvo_id": alvo_id, **mudanca})

    def trocar_a_propria_senha(self, usuario_id: int, atual: str, nova: str) -> dict:
        """A pessoa troca a senha dela. Volta a hora desde a qual as sessões valem, ou o motivo da recusa."""
        return self._chamar("acesso.trocar_a_propria_senha", {"usuario_id": usuario_id, "atual": atual, "nova": nova})

    def identificar_usuario(self, usuario_id: int, alvo_id: int, cargo: str, matricula: str, portaria: str = "") -> dict:
        """O cargo, a matrícula e a portaria de nomeação da pessoa, que saem nos documentos da compra. O banco decide se quem pede alcança o alvo."""
        return self._chamar("acesso.identificar_usuario", {"usuario_id": usuario_id, "alvo_id": alvo_id, "cargo": cargo, "matricula": matricula, "portaria": portaria})

    def pedir_codigo(self, email: str, endereco: str | None, assinatura: str) -> dict:
        """Quem esqueceu a senha pede o código. O banco diz a quem mandar, e a tela nunca mostra se havia alguém."""
        return self._chamar("senha.pedir", {"email": email, "endereco": endereco, "assinatura": assinatura})

    def trocar_com_codigo(self, email: str, assinatura: str, nova: str) -> dict:
        return self._chamar("senha.trocar", {"email": email, "assinatura": assinatura, "nova": nova})

    def nomear_aprovador(self, usuario_id: int, alvo_id: int, tipos: list[str], secretaria: str = "") -> dict:
        """O que a pessoa aprova: o estudo técnico, o termo de referência, os dois ou nada. O banco decide se quem pede alcança o alvo."""
        return self._chamar("acesso.nomear_aprovador", {"usuario_id": usuario_id, "alvo_id": alvo_id, "tipos": tipos, **({"secretaria": secretaria} if secretaria else {})})

    def compras(self, usuario_id: int, pagina: int = 1, por: int = visual.POR_PAGINA, filtro: dict | None = None, alto: int = 0) -> dict:
        """As compras que o usuário vê, com o ponto de cada uma (contato/compra_em_andamento.py). A regra de acesso do banco separa a secretaria do setor central."""
        pedido = {"usuario_id": usuario_id, "pagina": pagina, "por": por, "filtro": filtro or {}}
        try:
            return self._pedir("compra.listar", {**pedido, **({"alto": alto} if alto else {})})
        except FonteIndisponivel as erro:
            if not alto or "compra.listar recebe" not in str(erro):
                raise
            return self._pedir("compra.listar", pedido)      # nos segundos da publicação, a função do banco de antes não conhece `alto`

    def compra(self, usuario_id: int, compra_id: int) -> dict | None:
        return self._chamar("compra.ler", {"usuario_id": usuario_id, "processo_id": compra_id})

    def andar(self, usuario_id: int, compra_id: int, etapa: str, acao: str, por: str, motivo: str | None = None, liberacao: dict | None = None, visto: str | None = None) -> dict:
        """Envia, aprova ou devolve. Volta feito, ou recusado com a frase da regra. `liberacao` é o que veio no papel da CCOAF, do jurídico ou da autoridade."""
        return self._chamar("compra.andar", {"usuario_id": usuario_id, "processo_id": compra_id, "etapa": etapa, "acao": acao, "por": por, **({"motivo": motivo} if motivo else {}),
                                             **({"liberacao": liberacao} if liberacao else {}), **({"visto": visto} if visto else {})})

    def mudar_a_forma(self, usuario_id: int, compra_id: int, forma: str, motivo: str, visto: str | None) -> dict:
        """Dispensa, licitação, fornecedor único, emergência ou ata (contato/forma_da_compra.py). Volta mudou, ou recusado com a frase da regra."""
        return self._chamar("compra.mudar_a_forma", {"usuario_id": usuario_id, "processo_id": compra_id, "forma": forma, "motivo": motivo, **({"visto": visto} if visto else {})})

    def responder_as_intencoes(self, usuario_id: int, compra_id: int, resposta: str | None, qual: str | None, lista_vista: str) -> dict:
        """A secretaria entra no registro de preços de outro órgão, ou não (contato/intencoes_de_registro.py). Sem ninguém comprando o item, guarda só a consulta. Volta feito, ou recusado com a frase."""
        return self._chamar("intencoes.responder", {"usuario_id": usuario_id, "processo_id": compra_id, **({"resposta": resposta, "lista_vista": lista_vista} if resposta else {}), **({"qual": qual} if qual else {})})

    def seguir_a_sugestao(self, usuario_id: int, compra_id: int) -> bool:
        """A compra que esperava o valor, ou o motivo do pedido na emergência, segue sozinha quando ele chega (contato/compra_em_andamento.py). Verdadeiro quando ela andou."""
        return bool(self._chamar("compra.seguir_a_sugestao", {"usuario_id": usuario_id, "processo_id": compra_id}).get("andou"))

    def justificar(self, usuario_id: int, compra_id: int, porque: str) -> dict:
        """Por que a compra não precisa de estudo técnico, na frase da secretaria (contato/estudo_dispensado.py). Volta feito, ou recusado com a frase da regra."""
        return self._chamar("compra.justificar", {"usuario_id": usuario_id, "processo_id": compra_id, "porque": porque})

    def arquivo_da_liberacao(self, usuario_id: int, compra_id: int, andamento_id: int) -> dict | None:
        """O arquivo que veio com a resposta, como o PDF do parecer: {nome, tipo, base64}."""
        return self._chamar("compra.arquivo", {"usuario_id": usuario_id, "processo_id": compra_id, "andamento_id": andamento_id})

    def deixar_pronta(self, usuario_id: int, compra_id: int, campos: dict, faltas: dict) -> dict:
        """Os números do edital, do processo, do pregão e do SEI, com a data da disputa contada de novo (contato/publicacao_da_compra.py)."""
        return self._chamar("compra.deixar_pronta", {"usuario_id": usuario_id, "processo_id": compra_id, "campos": campos, "faltas": faltas})

    def anotar(self, usuario_id: int, compra_id: int, etapa: str, campos: dict, sobre: int) -> dict:
        """O responsável e o prazo de uma etapa, ou o número do SEI. `sobre` é a última linha que a pessoa tinha na tela."""
        return self._chamar("compra.anotar", {"usuario_id": usuario_id, "processo_id": compra_id, "etapa": etapa, "campos": campos, "sobre": sobre})

    def mudar_o_tipo(self, usuario_id: int, compra_id: int, tipo: str, ciente: bool = False) -> dict:
        """Obra, serviço de engenharia ou compra comum (contato/obra.py). Volta mudou, ou recusado com a frase da regra."""
        return self._chamar("compra.mudar_o_tipo", {"usuario_id": usuario_id, "processo_id": compra_id, "tipo": tipo, **({"ciente": True} if ciente else {})})

    def anotar_a_obra(self, usuario_id: int, compra_id: int, campos: dict, sobre: int) -> dict:
        """Os papéis da engenharia que chegaram, o valor da planilha, a data-base, o prazo e o número do SEI. `sobre` é a última linha que a pessoa tinha na tela."""
        return self._chamar("compra.anotar_a_obra", {"usuario_id": usuario_id, "processo_id": compra_id, "campos": campos, "sobre": sobre})

    def complemento(self, usuario_id: int, compra_id: int, demanda: str | None = None) -> dict:
        """A entrega, os tamanhos, o item do plano anual e a verba do pedido, já com a sugestão (contato/complemento_do_pedido.py). `demanda` é o número que a pessoa acabou de digitar."""
        return self._chamar("complemento.ler", {"usuario_id": usuario_id, "processo_id": compra_id, **({} if demanda is None else {"demanda": demanda[:40]})})

    def o_modelo_disse(self, usuario_id: int, compra_id: int, respostas: dict[str, str], falha: str = "") -> dict:
        return self._chamar("complemento.o_modelo_disse", {"usuario_id": usuario_id, "processo_id": compra_id, "respostas": respostas, **({"falha": falha} if falha else {})})

    def responder_medidas(self, usuario_id: int, compra_id: int, precos: dict[str, str]) -> dict:
        return self._chamar("complemento.responder_medidas", {"usuario_id": usuario_id, "processo_id": compra_id, "precos": precos})

    def trocar_verba(self, usuario_id: int, compra_id: int, dotacao: dict, visto: int | None = None) -> dict:
        """As verbas da compra, em qualquer etapa em que ela está com quem escreve. `voltou` traz o motivo quando a compra foi para a requisição."""
        return self._chamar("complemento.trocar_verba", {"usuario_id": usuario_id, "processo_id": compra_id, "dotacao": dotacao, **({} if visto is None else {"visto": visto})})

    def trocar_endereco(self, usuario_id: int, compra_id: int, endereco: str, motivo: dict, visto: int | None = None, **mais: Any) -> dict:
        """O endereço da entrega e o motivo, até a compra ficar pronta para publicar (contato/endereco_e_motivo.py)."""
        return self._chamar("complemento.trocar_endereco", {"usuario_id": usuario_id, "processo_id": compra_id, "endereco": endereco, "motivo": motivo, **mais, **({} if visto is None else {"visto": visto})})

    def guardar_rascunho(self, usuario_id: int, compra_id: int, campos: dict[str, str], chegou: int) -> dict:
        """O que a pessoa escreveu em Complete o pedido e ainda não confirmou. Só ela o vê."""
        try:
            return self._chamar("complemento.rascunho", {"usuario_id": usuario_id, "processo_id": compra_id, "campos": campos, "chegou": chegou})
        except FonteIndisponivel as erro:
            if "complemento.rascunho" in str(erro) and FUNCAO_ANTIGA in str(erro):       # nos segundos da publicação: a página abre com o que a pessoa enviou, e tenta guardar de novo
                return {"recusado": "o sistema está sendo atualizado, e o rascunho ainda não foi guardado"}
            raise

    def guardar_tela(self, usuario_id: int, compra_id: int, tela: str, campos: list, chegou: int) -> dict:
        """O que a pessoa escreveu num formulário de qualquer página da compra e ainda não gravou. A lista vazia apaga."""
        try:
            return self._chamar("complemento.rascunho", {"usuario_id": usuario_id, "processo_id": compra_id, "tela": tela, "campos": campos, "chegou": chegou})
        except FonteIndisponivel as erro:
            print(para_o_log(f"[tela-do-piloto] o rascunho da página não foi guardado: {type(erro).__name__}"), file=sys.stderr, flush=True)
            return {"recusado": "o rascunho ainda não foi guardado"}

    def confirmar_complemento(self, usuario_id: int, compra_id: int, enviado: dict) -> dict:
        return self._chamar("complemento.confirmar", {"usuario_id": usuario_id, "processo_id": compra_id, **enviado})

    def precos(self, usuario_id: int, compra_id: int, so_item: int | None = None, procura: bool = True) -> dict | None:
        """A pesquisa de preços da compra, item por item (contato/pesquisa_de_precos.py), com as empresas consultadas. O item que ninguém pesquisou é pesquisado nesta chamada, e com
        `procura` falso ele volta como está, sem esperar. Com `so_item`, só ele vem com os preços dentro, e com 0 é o primeiro que falta resolver.
        A pesquisa espera a vaga dela (contato/vez_da_busca.py) por até ESPERA_PELOS_PRECOS_S, e depois a página abre com o que há. A lista inteira, sem `so_item`, é a da planilha e da folha que vão
        para o processo: ela espera o que a página puder, e sem vaga sai a página de espera, e não um papel pela metade."""
        from contato import vez_da_busca
        pedido = {"usuario_id": usuario_id, "processo_id": compra_id, **({} if so_item is None else {"so_item": so_item})}
        fim = time.monotonic() + (nuvem.tempo_na_fila() if so_item is None else min(ESPERA_PELOS_PRECOS_S, nuvem.tempo_na_fila()))
        while procura:
            pesquisa = self._chamar("consultadas.pesquisa", pedido)
            if not (pesquisa and pesquisa.get("sem_vez")):
                return pesquisa
            pausa = random.uniform(*vez_da_busca.PERGUNTA_DE_NOVO_S)
            if time.monotonic() + pausa > fim:
                if so_item is None:
                    raise SemVaga("consultadas.pesquisa: as vagas da busca de precos estao ocupadas")
                break
            time.sleep(pausa)
        return self._chamar("consultadas.pesquisa", {**pedido, "procura": False})

    def precos_do_item(self, usuario_id: int, compra_id: int, item_id: int) -> dict | None:
        """O item que a pessoa abriu, com os preços, as respostas e as empresas consultadas."""
        return self._chamar("consultadas.um_item", {"usuario_id": usuario_id, "processo_id": compra_id, "item_id": item_id})

    def confere_os_precos(self) -> bool:
        """Se há um modelo para conferir os preços achados. Sem a chave dele no ambiente, a página fica com a pesquisa que o banco faz sozinho."""
        return bool(_parametro_do_juiz())

    def preparar_precos(self, usuario_id: int, compra_id: int) -> dict:
        """Confere os itens que faltam (contato/preparo_dos_precos.py). Volta {prontos, faltam}. O modelo fora do ar não segura a página: ela abre com a pesquisa que o banco faz sozinho."""
        from contato import juiz_da_base_de_leitura as juiz, preparo_dos_precos, vez_da_busca
        parametro = _parametro_do_juiz()
        na_vez = vez_da_busca.esperando_a_vez(self._chamar, preparo_dos_precos.PRAZO_S, lambda: juiz.ErroDoJuiz("a vaga da busca de precos nao chegou"))
        try:
            feito = preparo_dos_precos.preparar(na_vez, usuario_id, compra_id, juiz.chave_do_parametro(parametro)) if parametro else {}
        except juiz.ErroDoJuiz as erro:
            print(para_o_log(f"[tela-do-piloto] preparo dos precos: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
            feito = {}
        return {"prontos": feito.get("prontos", 0), "faltam": feito.get("faltam", 0), **({"esperando": feito["esperando"]} if feito.get("esperando") else {})}

    def anexo_da_cotacao(self, usuario_id: int, compra_id: int, cotacao_id: int) -> dict | None:
        """O arquivo que a empresa mandou com o preço: {nome, tipo, base64}."""
        return self._chamar("precos.anexo", {"usuario_id": usuario_id, "processo_id": compra_id, "acao_id": cotacao_id})

    def anotar_consulta(self, usuario_id: int, compra_id: int, item_id: int, acao: str, **mais: Any) -> dict:
        """Anota a empresa que recebeu o pedido de preço, ou desfaz a anotação (contato/empresas_consultadas.py)."""
        return self._chamar("consultadas.anotar", {"usuario_id": usuario_id, "processo_id": compra_id, "item_id": item_id, "acao": acao, **mais})

    def anotar_preco(self, usuario_id: int, compra_id: int, item_id: int, acao: str, **mais: Any) -> dict:
        """Tira ou põe um preço, justifica, anota ou desfaz a resposta de uma empresa. O banco refaz a conta."""
        return self._chamar("precos.anotar", {"usuario_id": usuario_id, "processo_id": compra_id, "item_id": item_id, "acao": acao, "devolve": False, **mais})

    def pesquisar_de_novo(self, usuario_id: int, compra_id: int) -> dict:
        """Anota o pedido de pesquisa nova em cada item: {pedidos}. O preço de antes vale até o preparo terminar."""
        return self._chamar("precos.pedir_de_novo", {"usuario_id": usuario_id, "processo_id": compra_id})

    def justificar_todas(self, usuario_id: int, compra_id: int) -> dict:
        """Grava as justificativas que o sistema já escreveu, todas numa chamada só: {feitas}."""
        return self._chamar("precos.justificar_todas", {"usuario_id": usuario_id, "processo_id": compra_id})

    def documento(self, usuario_id: int, compra_id: int, tipo: str, depois_de: int = 0) -> dict | None:
        """A compra e o documento por partes (contato/documentos_do_processo.py). Com `depois_de`, só o que mudou."""
        return self._chamar("documento.ler", {"usuario_id": usuario_id, "processo_id": compra_id, "tipo": tipo, "depois_de": depois_de})

    def comecar_documento(self, usuario_id: int, compra_id: int, tipo: str, de_novo: bool = False, sobre: int | None = None) -> dict:
        return self._chamar("documento.comecar", {"usuario_id": usuario_id, "processo_id": compra_id, "tipo": tipo, "de_novo": de_novo, **({} if sobre is None else {"sobre": sobre})})

    def retomar_documento(self, usuario_id: int, compra_id: int, tipo: str) -> dict:
        return self._chamar("documento.retomar", {"usuario_id": usuario_id, "processo_id": compra_id, "tipo": tipo})

    def corrigir_parte(self, usuario_id: int, compra_id: int, tipo: str, ordem: int, texto: str, sobre: int) -> dict:
        return self._chamar("documento.corrigir_parte", {"usuario_id": usuario_id, "processo_id": compra_id, "tipo": tipo, "ordem": ordem, "texto": texto, "sobre": sobre})

    def trocar_dado(self, usuario_id: int, compra_id: int, tipo: str, visto: str, escolhidas: list[int]) -> dict:
        return self._chamar("documento.trocar_dado", {"usuario_id": usuario_id, "processo_id": compra_id, "tipo": tipo, "visto": visto, "escolhidas": escolhidas})

    def desfazer_troca(self, usuario_id: int, compra_id: int, tipo: str, troca: int) -> dict:
        return self._chamar("documento.desfazer_troca", {"usuario_id": usuario_id, "processo_id": compra_id, "tipo": tipo, "troca": troca})

    def devolver_o_termo(self, usuario_id: int, compra_id: int) -> dict:
        return self._chamar("documento.devolver_o_termo", {"usuario_id": usuario_id, "processo_id": compra_id})

    def parte_de_novo(self, usuario_id: int, compra_id: int, tipo: str, ordem: int, sobre: int) -> dict:
        return self._chamar("documento.escrever_parte_de_novo", {"usuario_id": usuario_id, "processo_id": compra_id, "tipo": tipo, "ordem": ordem, "sobre": sobre})

    def encaixar(self, usuario_id: int, textos: list[str]) -> list[dict]:
        """O item do catálogo federal em que cada texto livre se encaixa (pedido.encaixar), com as alternativas. Item vazio: nada encaixou."""
        return self._chamar("pedido.encaixar", {"usuario_id": usuario_id, "textos": textos})["encaixes"]

    def candidatos(self, texto: str, nomes: list[str]) -> list[dict]:
        """Os itens do catálogo que o modelo lê para escolher o da linha (pedido.candidatos)."""
        while (r := self._chamar("pedido.candidatos", {"texto": texto, "nomes": nomes})).get("sem_vez"):      # as vagas das buscas estão ocupadas (contato/vez_da_busca.py)
            if (pausa := nuvem.pausa_na_fila(0)) > nuvem.tempo_na_fila():
                raise SemVaga("pedido.candidatos: as vagas das buscas estao ocupadas")
            time.sleep(pausa)
        return r["itens"]

    def medidas(self, texto: str, rotulo: str, codigos: list[int]) -> list[dict]:
        """Um item do catálogo por medida, para a pergunta da medida que falta no pedido (pedido.medidas)."""
        return self._chamar("pedido.medidas", {"texto": texto, "rotulo": rotulo, "codigos": codigos})["itens"]

    def anotar_o_que_falta_pensar(self, usuario_id: int, respostas: dict[str, dict]) -> None:
        """O texto em que o modelo não terminou de pensar vai para a lista do programa do Mac, sem a página esperar. A escolha inteira a porta única já guardou."""
        if self._disparar is not None:
            try:
                self._disparar("item_ja_escolhido.guardar", {"usuario_id": usuario_id, "respostas": respostas})
            except (FonteIndisponivel, nuvem.NuvemErro) as erro:
                print(para_o_log(f"[tela-do-piloto] anotar o item que falta pensar: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)

    def abrir_pedido(self, usuario_id: int, secretaria: str, itens: list[dict], pagina: str = "") -> dict:
        """Abre o pedido pelo catálogo. Volta aberto=True com o id e a referência, ou aberto=False com o texto da regra que recusou.
        O segundo envio da mesma `pagina` com o mesmo pedido volta com o processo do primeiro."""
        return self._chamar("pedido.abrir", {"usuario_id": usuario_id, "secretaria": secretaria, "itens": itens, **({"pagina": pagina} if pagina else {})})

    def trocar_item(self, usuario_id: int, compra_id: int, itens: list[dict], visto: int) -> dict:
        """Troca os itens do pedido já aberto: {trocou: quantas linhas} (contato/troca_do_item.py)."""
        return self._chamar("compra.trocar_item", {"usuario_id": usuario_id, "processo_id": compra_id, "itens": itens, "visto": visto})

    def texto_certo(self, usuario_id: int, compra_id: int, campos: dict[str, str]) -> dict:
        """O texto escrito à mão continua certo depois da edição do pedido que a página mostrava."""
        return self._chamar("compra.texto_certo", {"usuario_id": usuario_id, "processo_id": compra_id, "qual": campos.get("qual", ""), "troca": _inteiro(campos.get("troca", ""), 0, 0, 10 ** 9)})

    def cancelar_o_pedido(self, usuario_id: int, compra_id: int) -> dict:
        return self._chamar("compra.cancelar", {"usuario_id": usuario_id, "processo_id": compra_id})

    def pedido_para_escolher(self, usuario_id: int, processo_id: int, tipo: str | None, forma: str | None = None) -> dict:
        """O pedido do processo e a compra parecida já escolhida (contato/compras_para_escolher.py). Volta achou=False fora do alcance."""
        return self._chamar("compras_para_escolher.pedido", {"usuario_id": usuario_id, "processo_id": processo_id,
                                                             **({"tipo": tipo} if tipo else {}), **({"forma": forma} if forma else {})})

    def tres_compras(self, usuario_id: int, tipo: str, objeto: str, secretaria: str | None = None, forma: str | None = None,
                     so_palavras: bool = False, adiantada: Any = None, prazo_s: float | None = None) -> dict:
        """As 3 compras parecidas de Contagem, com a escolhida pelo modelo na frente (contato/tela_compras_parecidas.py). `so_palavras` pula o
        vetor de sentido e dá menos tempo ao modelo: é o pedido que a página faz aos 12 s de espera, e que tem de voltar antes dos 20 s. `adiantada` é o
        que adiantar_a_busca devolveu para este mesmo objeto. `prazo_s` é o tempo da busca inteira nas três que saem na página da compra (contato/modelo_em_tres.py): o vetor e o
        modelo que passam dele ficam de fora, e a lista sai com o que chegou."""
        from contato import tela_compras_parecidas
        if so_palavras:
            return tela_compras_parecidas.listar(self._chamar, usuario_id, tipo=tipo, objeto=objeto, julgar=julgar_candidatas, vetor=None, secretaria=secretaria,
                                                 forma=forma, prazo_s=tela_compras_parecidas.PRAZO_SO_PALAVRAS_S, guarda=self.respostas_guardadas(usuario_id))
        adiantada = adiantada or adiantar_a_busca(objeto)
        if prazo_s is not None:
            return tela_compras_parecidas.listar(self._chamar, usuario_id, tipo=tipo, objeto=objeto, julgar=julgar_candidatas, vetor=lambda _: _o_vetor_no_prazo(adiantada),
                                                 secretaria=secretaria, forma=forma, prazo_s=prazo_s, guarda=self.respostas_guardadas(usuario_id))
        return tela_compras_parecidas.listar(self._chamar, usuario_id, tipo=tipo, objeto=objeto, julgar=julgar_candidatas, vetor=lambda _: adiantada.result(),
                                             secretaria=secretaria, forma=forma, guarda=self.respostas_guardadas(usuario_id))

    def respostas_guardadas(self, usuario_id: int) -> Any:
        """A porta das respostas que o modelo já deu à prefeitura desta pessoa (contato/respostas_guardadas.py). Guardar não faz a página esperar: sem quem dispare, nada se guarda."""
        from contato.respostas_guardadas import PelaFuncaoDoBanco
        return PelaFuncaoDoBanco(self._chamar, usuario_id, self._disparar or (lambda *_: None), espera=self._disparar is not None)

    def registrar(self, linha: dict) -> None:
        """Manda gravar uma linha do registro de acesso, sem a página esperar. A falha não derruba a página de ninguém: ela aparece no log, e a nuvem repete sozinha
        a gravação que recebeu e falhou."""
        if self._disparar is not None:
            try:
                self._disparar("registro_de_acesso.gravar", linha)
            except (FonteIndisponivel, nuvem.NuvemErro) as erro:
                print(para_o_log(f"[tela-do-piloto] registro de acesso: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)

    def apagar_conta(self, usuario_id: int, alvo_id: int) -> dict:
        return self._chamar("acesso.apagar_conta", {"usuario_id": usuario_id, "alvo_id": alvo_id})

    def nomes_que_ficaram(self, usuario_id: int, decisao: dict | None = None) -> dict:
        return self._chamar("acesso.decidir_o_que_ficou" if decisao else "acesso.nomes_que_ficaram", {"usuario_id": usuario_id, **(decisao or {})})

    def teste(self, usuario_id: int, o_que: str, dados: dict | None = None) -> dict:
        return self._chamar(f"teste.{o_que}", {"usuario_id": usuario_id, **(dados or {})})

    def registro_de_acesso(self, usuario_id: int, filtros: dict) -> dict:
        return self._chamar("registro_de_acesso.ler", {"usuario_id": usuario_id, **{k: v for k, v in filtros.items() if v not in (None, "")}})

    def compras_mostradas(self, usuario_id: int, processo_id: int, tipo: str, secretaria: str | None = None, forma: str | None = None) -> dict:
        """As compras que estavam na tela quando a escolha foi feita, relidas pela chave, sem vetor e sem modelo (o botão Trocar).
        A página só abre depois desta leitura, e por isso ela tem prazo curto: a que passa dele vira FonteIndisponivel, e a página abre buscando."""
        from contato import tela_compras_parecidas
        return self._chamar("compras_para_escolher.mostradas", {"usuario_id": usuario_id, "processo_id": processo_id, "tipo": tipo,
                                                                **({"secretaria": secretaria} if secretaria else {}), **({"forma": forma} if forma else {})},
                            leitura_s=tela_compras_parecidas.PRAZO_DA_TROCA_S)

    def gravar_escolha(self, usuario_id: int, processo_id: int, dados: dict) -> dict:
        return self._chamar("compras_para_escolher.escolher", {"usuario_id": usuario_id, "processo_id": processo_id, **dados})

    def busca(self, usuario_id: int, q: str, tipo: str = "", pagina: int = 1) -> dict:
        """O que bate com o texto, já limitado pelo banco ao que esse usuário pode ver. Com `tipo`, a página pedida dele."""
        return self._pedir("busca.buscar", self.pedido_da_busca(usuario_id, q, tipo, pagina))

    @staticmethod
    def pedido_da_busca(usuario_id: int, q: str, tipo: str = "", pagina: int = 1) -> dict:
        return {"usuario_id": usuario_id, "q": q, **({"tipo": tipo, "pagina": pagina} if tipo else {})}

    def custo(self, filtros: dict) -> dict:
        """O relatório de custo de IA (chamadas_de_ia.relatorio) com os filtros que têm valor."""
        return self._chamar("chamadas_de_ia.relatorio", {k: v for k, v in filtros.items() if v})

    def fornecedores(self, usuario_id: int, p: dict) -> dict:
        """As empresas que já venderam, com os contratos de cada uma, iguais para todo usuário logado (fornecedores.listar da função do banco)."""
        return self._pedir("fornecedores.listar", self.pedido_dos_fornecedores(usuario_id, p))

    @staticmethod
    def pedido_dos_fornecedores(usuario_id: int, p: dict) -> dict:
        return {"usuario_id": usuario_id, "q": p["q"], "ordem": p["ordem"], "pagina": p["pagina"]}

    def empresa(self, usuario_id: int, cnpj: str) -> dict:
        """O nome da empresa da aba e os órgãos que ficam fora do pedido à captação (fornecedores.empresa da função do banco)."""
        return self._chamar("fornecedores.empresa", {"usuario_id": usuario_id, "cnpj": cnpj})

    def cotacoes_gravadas(self) -> list[dict]:
        return self._chamar("cotacao_dolar.ler", {})

    def gravar_cotacoes(self, linhas: list[dict]) -> None:
        if linhas:
            self._chamar("cotacao_dolar.gravar", {"linhas": linhas})


def fonte_pela_lambda(funcao: str, api: Any = None, guardar_cascata_segundos: float = CASCATA_SEGUNDOS) -> Fonte:
    def chamar(op: str, argumentos: dict, leitura_s: float | None = None) -> Any:
        fim = time.monotonic() + nuvem.tempo_na_fila()
        while True:
            try:
                dados = nuvem.invocar(funcao, {"op": op, **argumentos}, api=api, **({"leitura_s": leitura_s} if leitura_s is not None else {}))
            except nuvem.NuvemErro as erro:
                raise (SemVaga if isinstance(erro, nuvem.FuncaoCheia) else FonteIndisponivel)(str(erro)) from None
            if not (isinstance(dados, dict) and BANCO_CHEIO in str(dados.get("erro", "")) and time.monotonic() < fim):
                break
            time.sleep(nuvem.pausa_na_fila(0))
        if not isinstance(dados, dict) or dados.get("ok") is not True:
            motivo = dados.get("erro") if isinstance(dados, dict) else dados
            raise (SemAcesso if FORA_DO_CADASTRO in str(motivo) else SemVaga if BANCO_CHEIO in str(motivo) else FonteIndisponivel)(f"{op} recusado: {para_o_log(motivo)[:200]}")
        return dados.get("resultado")
    return Fonte(chamar, guardar_cascata_segundos, disparar=lambda op, argumentos: nuvem.disparar(funcao, {"op": op, **argumentos}, api=api))


_FONTES: dict[str, Fonte] = {}


def _parametro_do_juiz() -> str:
    """O nome do parâmetro com a chave do modelo pequeno, o mesmo das compras parecidas. Vazio quer dizer que este ambiente não tem modelo."""
    from contato import juiz_da_base_de_leitura as juiz
    return os.environ.get(juiz.VARIAVEL_DO_PARAMETRO, "")


def _fonte_do_container(funcao: str) -> Fonte:
    """Uma Fonte só por função do banco enquanto o container da tela vive, para a cascata guardada valer no pedido seguinte."""
    if funcao not in _FONTES:
        _FONTES[funcao] = fonte_pela_lambda(funcao)
    return _FONTES[funcao]


def fonte_direta(con: Any) -> Fonte:
    """A mesma fonte, chamando a operação no banco de uma conexão aberta (para teste e para o ensaio local)."""
    from contato.acesso_do_piloto import AcessoNegado
    from contato.lambdas import compras_banco  # as operações acesso.* moram na função do banco do piloto

    # No ar cada chamada tem a conexão dela. Aqui a conexão é uma só, e duas operações juntas misturariam as transações: a resposta do modelo é guardada enquanto os cartões são lidos.
    # Quem já está numa operação pode chamar outra: com a trava comum ela esperaria por si mesma para sempre (28/12/2026)
    uma_por_vez = threading.RLock()

    def chamar(op: str, argumentos: dict, leitura_s: float | None = None) -> Any:
        try:
            with uma_por_vez:
                return compras_banco.executar(con, op, argumentos)
        except AcessoNegado as erro:
            raise (SemAcesso if FORA_DO_CADASTRO in str(erro) else FonteIndisponivel)(str(erro)) from None
    return Fonte(chamar, disparar=lambda op, argumentos: chamar(op, argumentos) and None)


# ---------------------------------------------------------------------------------------------------------
# Sessão: cookie assinado.

def _assinar(segredo: str, corpo: str) -> str:
    return hmac.new(segredo.encode(), corpo.encode(), hashlib.sha256).hexdigest()


def abrir_sessao(segredo: str, usuario_id: int, agora: float | None = None, marca: str | None = None) -> str:
    """O cookie da sessão, que vale VALIDADE_SEGUNDOS a partir de agora. `marca` é o nome da sessão, e fica igual quando ela é renovada: é ela que o token dos formulários assina,
    e por isso a página que já estava aberta continua podendo enviar."""
    corpo = base64.urlsafe_b64encode(json.dumps({"u": usuario_id, "ate": int((agora or time.time()) + VALIDADE_SEGUNDOS), "s": marca or secrets.token_hex(16)},
                                               separators=(",", ":")).encode()).decode()
    return f"{corpo}.{_assinar(segredo, corpo)}"


def usuario_da_sessao(segredo: str, valor: str | None, agora: float | None = None) -> int | None:
    """O número do usuário do cookie, ou None quando a assinatura não confere, o cookie venceu ou está malformado."""
    if not valor or valor.count(".") != 1:
        return None
    corpo, assinatura = valor.split(".")
    if not hmac.compare_digest(assinatura, _assinar(segredo, corpo)):
        return None
    try:
        dados = json.loads(base64.urlsafe_b64decode(corpo.encode()))
        usuario, ate = dados["u"], dados["ate"]
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(usuario, int) or isinstance(usuario, bool) or not isinstance(ate, int) or ate < (agora or time.time()):
        return None
    return usuario


def _dados_da_sessao(valor: str) -> dict:
    """O que o cookie diz. Só recebe cookie que usuario_da_sessao já conferiu."""
    return json.loads(base64.urlsafe_b64decode(valor.split(".")[0].encode()))


def _abertura_da_sessao(valor: str) -> int:
    """Quando a sessão abriu, ou foi renovada, em segundos desde 1970."""
    return _dados_da_sessao(valor)["ate"] - VALIDADE_SEGUNDOS


def _marca_da_sessao(valor: str) -> str:
    """O nome da sessão, que a renovação não muda. O cookie de antes de 27/12/2026 não tem nome, e ele inteiro serve de nome."""
    return _dados_da_sessao(valor).get("s") or valor


def _pagina_de_volta(pedida: str, base: str) -> str:
    """A página em que a pessoa estava quando a sessão acabou, para ela cair lá depois de entrar. Só serve endereço destas telas, e nunca o de outro site nem a própria entrada."""
    if not pedida.startswith(f"{base}/") or len(pedida) > 600 or re.search(r"[^!-~]|\\|//|\.\.", pedida):
        return ""
    primeira = re.split(r"[/?#]", pedida.removeprefix(f"{base}/"))[0]
    return "" if primeira in ("entrar", "sair", "renovar", "esqueci-a-senha", "static", "no-ar") else pedida


LINK_DA_COMPRA = {"/compra", "/completar", "/compras-parecidas", "/documento", "/precos", "/liberacoes", "/publicar"}      # as páginas de uma compra que se abrem por um link


def _depois_de_entrar(volta: str, caiu: bool, base: str) -> str:
    """Onde a pessoa cai depois de entrar: em Compras, com a última compra dela no alto (Decisão 417). Quem abriu o link de uma compra cai nela. Com `caiu`, a sessão acabou no meio
    do trabalho, e a compra em que a pessoa estava é a que vai ao alto. `volta` já passou por _pagina_de_volta, e a compra de outra secretaria é negada pela página dela."""
    dela = urlsplit(volta.removeprefix(base))
    numero = dict(parse_qsl(dela.query)).get("processo", "")
    if not re.fullmatch(r"[1-9][0-9]{0,8}", numero):
        return "/"
    return f"/compras?alto={numero}" if caiu or dela.path not in LINK_DA_COMPRA else f"{dela.path}?{dela.query}"


def _para_entrar(evento: dict, base: str, sessao: str | None) -> dict:
    """Quem não tem sessão vai à entrada, que recebe a página pedida (só a leitura: envio não se refaz). Com cookie vencido, a entrada diz que o tempo acabou."""
    http = evento.get("requestContext", {}).get("http", {}).get("method") or evento.get("httpMethod") or "GET"
    rota = "/" + str(evento.get("rawPath") or "/").removeprefix(base).strip("/")
    consulta = "&".join(c for c in str(evento.get("rawQueryString") or "").split("&") if c and c != "lista=1")
    volta = _pagina_de_volta(f"{base}{rota}{'?' + consulta if consulta else ''}", base) if http.upper() == "GET" and rota != "/" else ""
    if http.upper() == "POST" and (rota == "/compras-parecidas" or rota in PAGINAS_DA_COMPRA) and "processo=" in (dela := _para_onde_volta(evento, base)[0]):
        volta = _pagina_de_volta(dela, base)      # o envio não se refaz, e a pessoa volta à página da mesma compra
    pares = {**({"motivo": "tempo"} if sessao else {}), **({"volta": volta} if volta else {})}
    return _redireciona(base, "/entrar" + ("?" + urlencode(pares) if pares else ""), [_cookie("", base, 0)] if sessao else None)


def _cookie(valor: str, base: str, segundos: int) -> str:
    return f"{COOKIE}={valor}; Max-Age={segundos}; Path={base}; HttpOnly; Secure; SameSite=Lax"


# ---------------------------------------------------------------------------------------------------------
# O pedido.

def _resposta(codigo: int, corpo: str, cookies: list[str] | None = None, extra: dict | None = None) -> dict:
    r: dict[str, Any] = {"statusCode": codigo, "headers": {**CABECALHOS, **(extra or {})}, "body": corpo}
    if cookies:
        r["cookies"] = cookies
    return r


def _em_json(codigo: int, dados: dict) -> dict:
    """A resposta que o programa da página lê. No envio sem trocar de página, `aviso` é a frase do que faltou, e `ir`, o endereço que a página abre depois de gravar."""
    return _resposta(codigo, json.dumps(dados, ensure_ascii=False), extra={"content-type": "application/json; charset=utf-8"})


def _redireciona(base: str, destino: str, cookies: list[str] | None = None) -> dict:
    return _resposta(303, "", cookies, {"location": f"{base}{destino}"})


def _cookie_do_pedido(evento: dict) -> str | None:
    for item in evento.get("cookies") or []:
        nome, _, valor = str(item).partition("=")
        if nome.strip() == COOKIE:
            return valor.strip()
    return None


def limpo(texto: str) -> str:
    return ESPACOS.sub(" ", INVISIVEIS.sub("", texto)).strip(" ")


def limpo_com_linhas(texto: str) -> str:
    """As linhas limpas uma a uma, com no máximo uma linha vazia entre dois parágrafos."""
    return re.sub(r"\n{3,}", "\n\n", "\n".join(limpo(l) for l in texto.replace("\r\n", "\n").replace("\r", "\n").split("\n"))).strip("\n")


def _campos(bruto: str) -> dict[str, str]:
    """Todo campo que chega do navegador, de formulário ou de endereço, passa por aqui e sai limpo. Só os de CAMPOS_CRUS saem como vieram."""
    return {k: v[0] if k in CAMPOS_CRUS else limpo_com_linhas(v[0]) if k in CAMPOS_COM_LINHAS else limpo(v[0]) for k, v in parse_qs(bruto, keep_blank_values=True).items() if v}


def _formulario_com_arquivo(evento: dict) -> dict[str, str]:
    """O envio que leva um arquivo, como a proposta da empresa em /precos. Os campos saem limpos como nos outros formulários. O arquivo sai em <campo>_nome e <campo>_base64, e o que
    passa do tamanho sai só com o nome e com <campo>_grande, para a página dizer o que houve."""
    corpo = base64.b64decode(evento.get("body") or "") if evento.get("isBase64Encoded") else str(evento.get("body") or "").encode("utf-8", errors="replace")
    limite = re.search(r'boundary="?([^";,\s]{1,70})"?', _cabecalho(evento, "content-type"), re.IGNORECASE)
    campos: dict[str, str] = {}
    for parte in (b"\r\n" + corpo).split(b"\r\n--" + limite[1].encode())[1:-1] if limite else ():
        cabecalho, _, dados = parte.partition(b"\r\n\r\n")
        nome = re.search(rb';\s*name="([^"]{1,60})"', cabecalho)
        if nome is None:
            continue
        campo, arquivo = nome[1].decode("ascii", errors="ignore"), re.search(rb';\s*filename="([^"]*)"', cabecalho)
        if arquivo is None:
            texto = dados[:TEXTO_NO_ENVIO_COM_ARQUIVO if campo in CAMPOS_COM_LINHAS else TAMANHO_MAXIMO_DO_CORPO].decode("utf-8", errors="replace")
            campos.setdefault(campo, texto if campo in CAMPOS_CRUS else limpo_com_linhas(texto) if campo in CAMPOS_COM_LINHAS else limpo(texto))
        elif arquivo[1] and dados:
            campos[f"{campo}_nome"] = limpo(arquivo[1].decode("utf-8", errors="replace").replace("\\", "/").rsplit("/", 1)[-1])[-160:]
            campos[f"{campo}_grande" if len(dados) > ARQUIVO_MAXIMO else f"{campo}_base64"] = "1" if len(dados) > ARQUIVO_MAXIMO else base64.b64encode(dados).decode("ascii")
    return campos


def _formulario(evento: dict, maximo: int = TAMANHO_MAXIMO_DO_CORPO) -> dict[str, str]:
    if _cabecalho(evento, "content-type").lower().startswith("multipart/form-data"):
        return _formulario_com_arquivo(evento) if str(evento.get("rawPath") or "").rstrip("/").endswith(ROTA_COM_ARQUIVO) else {}
    corpo = _corpo(evento)
    return {} if len(corpo) > maximo else _campos(corpo)


def _corpo(evento: dict) -> str:
    corpo = evento.get("body") or ""
    return base64.b64decode(corpo).decode("utf-8", errors="replace") if evento.get("isBase64Encoded") else str(corpo)


NUMERO_NO_CORPO = re.compile(r'(?:(?:^|&)ui_envio=|name="ui_envio"\r\n\r\n)(' + envio_unico.NUMERO.pattern + r')(?=&|\r\n|$)')


def _metodo(evento: dict) -> str:
    return (evento.get("requestContext", {}).get("http", {}).get("method") or evento.get("httpMethod") or "GET").upper()


def _numero_do_envio(evento: dict) -> str | None:
    """O número que o pacote de interface põe em cada envio. O mesmo conteúdo, mandado de novo, leva o mesmo número."""
    achado = NUMERO_NO_CORPO.search(_corpo(evento)) if _metodo(evento) == "POST" else None
    return achado[1] if achado else None


def _sem_sair(evento: dict) -> bool:
    """O envio veio do programa da página, que não troca de página (data-ui-envia) e lê a resposta em JSON."""
    return _metodo(evento) == "POST" and _cabecalho(evento, "x-requested-with") == "interface"


def _consulta(evento: dict) -> dict[str, str]:
    bruto = evento.get("rawQueryString")
    if bruto is None:
        bruto = "&".join(f"{k}={v}" for k, v in (evento.get("queryStringParameters") or {}).items())
    return {k: v for k, v in _campos(str(bruto)[:600]).items() if v}


def _por_pagina(evento: dict, consulta: dict[str, str]) -> int:
    """Quantos itens a pessoa quer por página. A escolha vem no endereço e fica no computador dela (o interface.js guarda em ui_por_pagina), e vale nas outras listas."""
    guardado = next((c.partition("=")[2] for c in evento.get("cookies") or [] if c.startswith("ui_por_pagina=")), "")
    pedido = consulta.get("por_pagina") or guardado
    return int(pedido) if pedido in map(str, visual.ESCOLHAS_POR_PAGINA) else visual.POR_PAGINA


def _valor(texto: str) -> Decimal | None:
    """O número que a pessoa digita, em reais ou em quantidade, lido como se escreve aqui: em 1.234,56, 1.000 e 1.234.567 o ponto separa o milhar, e em 1234.56, 1.5 e 0.250
    separa a parte menor que um. Todo campo de número das telas passa por aqui. Vazio ou inválido vira None (o filtro some, a tela não quebra)."""
    t = (texto or "").replace("R$", "").replace(" ", "")
    if not t:
        return None
    if re.fullmatch(r"\d{1,3}(,\d{3})+\.\d{1,2}", t):          # 195,500.00, copiado de uma planilha em inglês: lido como o daqui, virava 195,50
        t = t.replace(",", "")
    t = t.replace(".", "").replace(",", ".") if "," in t or re.fullmatch(r"[1-9]\d{0,2}(\.\d{3})+", t) else t
    try:
        v = Decimal(t)
    except InvalidOperation:
        return None
    return v if v.is_finite() and 0 <= v < Decimal(10) ** 13 else None


def _inteiro(texto: str, padrao: int, minimo: int = 1, maximo: int = 10_000) -> int:
    return int(texto) if texto and texto.isdigit() and minimo <= int(texto) <= maximo else padrao


def parametros_do_painel(consulta: dict[str, str], cascata: dict) -> dict:
    """Os filtros da URL, já limpos. A secretaria de quem é de secretaria vem sempre do acesso, nunca da URL."""
    secretarias = {s["slug"] for s in cascata["secretarias"]}
    central = cascata["usuario"]["papel"] == "central"
    secretaria = consulta.get("secretaria", "") if central and consulta.get("secretaria", "") in secretarias else ""
    situacao = consulta.get("situacao", "") if consulta.get("situacao", "") in exemplo.SITUACOES else ""
    ordem = consulta.get("ordem", "") if consulta.get("ordem", "") in exemplo.COLUNAS_DE_ORDEM else ""
    if not central and ordem == "secretaria":
        ordem = ""
    return {"ano": _inteiro(consulta.get("ano", ""), exemplo.ANO_INICIAL, 1900, 2200), "secretaria": secretaria, "situacao": situacao,
            "vmin": consulta.get("vmin", "")[:20], "vmax": consulta.get("vmax", "")[:20], "q": consulta.get("q", "")[:80],
            "ordem": ordem, "dir": "desc" if consulta.get("dir") == "desc" else ("asc" if ordem else ""),
            "pagina": _inteiro(consulta.get("pagina", ""), 1)}


def _filtrar_do_painel(itens: list, p: dict) -> list:
    achados = exemplo.filtrar(itens, ano=p["ano"], secretaria=p["secretaria"], situacao=p["situacao"], vmin=_valor(p["vmin"]),
                              vmax=_valor(p["vmax"]), texto=p["q"])
    return exemplo.ordenar(achados, p["ordem"] or "data", p["dir"] == "desc")


def _csv_seguro(texto: Any) -> str:
    """Célula de planilha sem fórmula: texto que começa com = + - @ ganha uma aspa antes, para o Excel não executar."""
    t = str(texto)
    return "'" + t if t[:1] in ("=", "+", "-", "@", "\t", "\r") else t


def exportar(itens: list, central: bool) -> str:
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(["Objeto"] + (["Secretaria"] if central else []) + ["Valor (R$)", "Situação", "Data prevista", "Fonte", "Link da fonte"])
    for i in itens:
        escritor.writerow([_csv_seguro(i.objeto)] + ([_csv_seguro(i.secretaria)] if central else []) +
                          [f"{i.valor:.2f}".replace(".", ","), i.situacao_rotulo, visual.data_br(i.data_prevista), i.fonte_nome, i.fonte_url])
    return "\ufeff" + saida.getvalue()


def _data(texto: str):
    """O dia que veio do endereço: 31/12/2026, como a pessoa escreve, ou 2026-12-31, dos endereços guardados."""
    escrito = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", texto)
    try:
        return date(int(escrito[3]), int(escrito[2]), int(escrito[1])) if escrito else date.fromisoformat(texto)
    except ValueError:
        return None


def parametros_do_custo(consulta: dict[str, str]) -> dict:
    """Os filtros da URL do relatório de custo, já limpos. O que não é um dia, um passo, um tipo ou um modelo possível some."""
    from contato import chamadas_de_ia

    de, ate = _data(consulta.get("de", "")), _data(consulta.get("ate", ""))
    passo, modelo = consulta.get("passo", ""), consulta.get("modelo", "")
    return {"de": de.isoformat() if de else "", "ate": ate.isoformat() if ate else "",
            "passo": passo if PADRAO_PASSO.match(passo) else "",
            "tipo": consulta.get("tipo", "") if consulta.get("tipo", "") in chamadas_de_ia.TIPOS else "",
            "modelo": modelo if 0 < len(modelo) <= 100 and modelo.isprintable() else "",
            "pagina": _inteiro(consulta.get("pagina", ""), 1)}


def _quatro_casas(valor: Any) -> Decimal:
    return Decimal(str(valor)).quantize(Decimal("0.0001"), ROUND_HALF_UP)


def linhas_do_custo(relatorio: dict, cotacoes: dict[str, dict]) -> tuple[list[dict], dict, list[dict]]:
    """As linhas do relatório com o custo em US$ e em R$ (quatro casas, porque uma chamada barata custa frações de centavo), o
    total e o custo por tipo. O reais de cada linha é a soma, dia a dia, do dólar do dia vezes a PTAX do dia (cotacao_dolar.py).
    O total é a SOMA das linhas já arredondadas, e por isso o que está no rodapé fecha com a tabela."""
    from contato import chamadas_de_ia, cotacao_dolar

    em_reais = cotacao_dolar.reais_das_linhas(relatorio["por_linha_dia"], cotacoes)
    linhas = [{"passo": l["passo"], "documento": l["documento"], "tipo": l["tipo"], "modelo": l["modelo"], "chamadas": int(l["chamadas"]),
               "falharam": int(l["falharam"]), "sem_pagar": int(l.get("sem_pagar", 0)), "usd": _quatro_casas(l["custo_usd"]),
               "brl": _quatro_casas(em_reais.get((l["passo"], l["documento"], l["tipo"], l["modelo"]), Decimal(0)))} for l in relatorio["por_linha"]]
    total = {"chamadas": sum(l["chamadas"] for l in linhas), "falharam": sum(l["falharam"] for l in linhas), "sem_pagar": sum(l["sem_pagar"] for l in linhas),
             "usd": sum((l["usd"] for l in linhas), Decimal(0)), "brl": sum((l["brl"] for l in linhas), Decimal(0))}
    por_tipo = []
    for t in sorted({l["tipo"] for l in linhas}, key=lambda t: chamadas_de_ia.TIPOS.index(t)):
        do_tipo = [l for l in linhas if l["tipo"] == t]
        por_tipo.append({"tipo": t, "chamadas": sum(l["chamadas"] for l in do_tipo),
                         "usd": sum((l["usd"] for l in do_tipo), Decimal(0)), "brl": sum((l["brl"] for l in do_tipo), Decimal(0))})
    return linhas, total, por_tipo


def custo_por_dia(relatorio: dict, cotacoes: dict[str, dict]) -> list[dict]:
    """O gasto de cada dia, do mais novo para o mais antigo: {"dia", "usd", "brl", "tipos": {tipo: dólares}}."""
    dias: dict[str, dict] = {}
    for l in relatorio["por_linha_dia"]:
        d, usd = dias.setdefault(l["dia"], {"dia": l["dia"], "usd": Decimal(0), "tipos": {}}), Decimal(str(l["custo_usd"]))
        d["usd"] += usd
        d["tipos"][l["tipo"]] = d["tipos"].get(l["tipo"], Decimal(0)) + usd
    return [{**d, "brl": d["usd"] * cotacoes[d["dia"]]["venda"]} for d in sorted(dias.values(), key=lambda d: d["dia"], reverse=True)]


def credito_da_chave() -> dict[str, Any] | None:
    """Quanto já foi gasto do crédito da conta da IA e quanto sobra, pela mesma soma que manda os e-mails (contato/gasto_da_chave.py). None quando a nuvem não respondeu ou
    a página roda fora dela, e aí a tela diz que não conseguiu ler."""
    parametro = os.environ.get(VARIAVEL_DO_CREDITO, "")
    if not parametro:
        return None
    from contato import gasto_da_chave  # só aqui: o resto da tela não paga a importação
    try:
        return gasto_da_chave.situacao(nuvem.LeituraLeve, parametro, datetime.now(FUSO_DO_BRASIL))
    except Exception as erro:  # noqa: BLE001 - a página do custo abre mesmo sem o crédito
        print(para_o_log(f"[tela-do-piloto] sobra do credito sem leitura: {type(erro).__name__}"), file=sys.stderr, flush=True)
        return None


def cotacoes_do_relatorio(fonte: Fonte, relatorio: dict, buscar: Any = None, hoje: date | None = None) -> dict[str, dict]:
    """A PTAX de cada dia com chamada no relatório. Busca no Banco Central, num pedido só, os dias que ainda não estão gravados, e grava o que achou."""
    from contato import cotacao_dolar

    dias = [l["dia"] for l in relatorio["por_linha_dia"]]
    if not dias:
        return {}
    gravadas = relatorio["cotacoes"] if "cotacoes" in relatorio else fonte.cotacoes_gravadas()
    cotacoes, novas = cotacao_dolar.cotacoes_dos_dias(dias, gravadas, hoje or datetime.now(FUSO_DO_BRASIL).date(),
                                                      buscar or cotacao_dolar.buscar_periodo)
    try:
        fonte.gravar_cotacoes(novas)
    except FonteIndisponivel:
        pass  # a cotação já está na mão e vale para esta página. Ficou sem gravar, e a próxima visita busca de novo
    return cotacoes


def exportar_custo(linhas: list[dict], total: dict) -> str:
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(["Passo", "Documento", "Tipo", "Modelo", "Chamadas", "Sem pagar", "Custo (US$)", "Custo (R$)"])
    for l in linhas:
        escritor.writerow([_csv_seguro(l["passo"]), _csv_seguro(l["documento"]), visual.rotulo_do_tipo(l["tipo"]), _csv_seguro(visual.rotulo_do_modelo(l["modelo"])),
                           l["chamadas"], l["sem_pagar"], f"{l['usd']:.4f}".replace(".", ","), f"{l['brl']:.4f}".replace(".", ",")])
    escritor.writerow(["Total", "", "", "", total["chamadas"], total["sem_pagar"], f"{total['usd']:.4f}".replace(".", ","), f"{total['brl']:.4f}".replace(".", ",")])
    return "\ufeff" + saida.getvalue()


def _estatico(nome: str, versionado: bool = False) -> dict:
    tipo = ESTATICOS.get(nome)
    arquivo = PASTA_ESTATICA / nome
    if tipo is None or not arquivo.is_file():
        return _resposta(404, "", extra={"content-type": "text/plain; charset=utf-8"})
    dados = arquivo.read_bytes()
    # Com ?v=<resumo do arquivo> na URL (tela_visual.estatico) o conteúdo daquele endereço nunca muda, e o navegador não pergunta de novo.
    cabecalhos = {"content-type": tipo, "cache-control": "public, max-age=31536000, immutable" if versionado else "public, max-age=3600"}
    if tipo.startswith(("font/", "image/")):
        return {"statusCode": 200, "headers": {**CABECALHOS, **cabecalhos}, "body": base64.b64encode(dados).decode(), "isBase64Encoded": True}
    return _resposta(200, dados.decode("utf-8"), extra=cabecalhos)


def _volta(consulta: dict[str, str]) -> str:
    """O `?v=` do detalhe: a string de filtros do painel de onde a pessoa veio, refeita só com os nomes conhecidos."""
    bruto = _campos(unquote(consulta.get("v", "")).lstrip("?")[:600])
    return visual.consulta({k: v for k, v in bruto.items() if v and k in ("ano", "secretaria", "situacao", "vmin", "vmax", "q", "ordem", "dir", "pagina")})


class _Plano:
    """Quem entrega os itens do plano anual: os de exemplo, até o banco guardar o plano."""

    @staticmethod
    def itens(secretarias: list[dict]) -> list:
        return exemplo.itens_de_exemplo(secretarias)


# A mesma frase e o mesmo código para a senha errada, a conta que espera os 15 minutos e o e-mail sem cadastro: a resposta não conta quem tem cadastro (27/12/2026).
NAO_ENTROU = "E-mail ou senha incorretos. Depois de cinco senhas erradas seguidas, a entrada fica fechada por 15 minutos, mesmo para a senha certa."
ACESSO_BLOQUEADO = "O seu acesso está bloqueado. Fale com quem cuida dos acessos da sua secretaria."


def tratar(evento: dict, fonte: Fonte, segredo: str, base: str = BASE_PADRAO, agora: float | None = None, plano: Any = None,
           buscar_cotacao: Any = None) -> dict:
    """Por aqui passa todo pedido, e cada um deixa uma linha no registro de acesso (contato/registro_de_acesso.py), já com a resposta pronta. O módulo da página que quer
    dizer melhor o que houve põe na resposta a chave "registro", com o_que e detalhe em nome fixo, e ela sai daqui antes de a resposta voltar."""
    fonte.comecar(_numero_do_envio(evento))
    comecou = time.time() if agora is None else agora
    sessao = _cookie_do_pedido(evento)
    quem = usuario_da_sessao(segredo, sessao, agora)
    dentro = fonte if quem is None else fonte.na_sessao(quem, _abertura_da_sessao(sessao))
    try:
        resposta = _tratar(evento, dentro, segredo, base, agora, plano, buscar_cotacao)
        dentro.conferir_sessao()
    except EnvioJaGravado as erro:
        print(para_o_log(f"[tela-do-piloto] envio repetido, ja gravado: {erro}"), file=sys.stderr, flush=True)
        resposta = _redireciona(base, _para_onde_volta(evento, base)[0].removeprefix(base))
    except SemAcesso as erro:
        print(para_o_log(f"[tela-do-piloto] sessao fechada: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
        resposta = {**_redireciona(base, "/entrar", [_cookie("", base, 0)]), "registro": {"o_que": "recusado", "detalhe": "acesso-fechado"}}
    except FonteIndisponivel:
        _registrar(evento, fonte, segredo, base, agora, comecou, _resposta(503, ""))      # o pedido pode ter chegado ao banco antes de a resposta se perder
        raise
    _registrar(evento, fonte, segredo, base, agora, comecou, resposta)
    resposta.pop("registro", None)
    destino = resposta["headers"].get("location", "") if resposta["statusCode"] == 303 and _sem_sair(evento) else ""
    if not destino or destino.startswith(f"{base}/entrar"):       # a sessão que acabou leva à entrada como sempre, e o pacote de interface a reconhece
        return resposta
    # quem enviou sem sair da página (data-ui-envia) recebe o endereço, e ela mesma o abre
    return {**_em_json(200, {"ir": destino}), **({"cookies": resposta["cookies"]} if "cookies" in resposta else {})}


SEM_REGISTRO = ("/static/", "/no-ar", "/renovar", "/arquivo-que-nao-veio")       # as peças da página, a espera do sistema voltar, a sessão que se renova sozinha e o aviso do arquivo que não chegou


def _registrar(evento: dict, fonte: Fonte, segredo: str, base: str, agora: float | None, comecou: float, resposta: dict) -> None:
    metodo, rota = _metodo_e_rota(evento, base)
    if rota.startswith(SEM_REGISTRO):
        return
    quem = usuario_da_sessao(segredo, _cookie_do_pedido(evento), agora)
    if rota.startswith("/esqueci-a-senha"):       # a conta é a do e-mail digitado, e nunca a de quem deixou o sistema aberto neste navegador
        quem = None
    if rota == "/entrar":       # quem entrou é a sessão que acabou de abrir, e nunca a que já estava no navegador
        abertas = [c.partition("=")[2].partition(";")[0] for c in resposta.get("cookies", []) if c.startswith(COOKIE + "=")]
        quem = usuario_da_sessao(segredo, abertas[0], agora) if abertas else None
    campos = _formulario(evento, TAMANHO_DO_MAIOR_ENVIO) if metodo == "POST" else {}
    linha = registro_de_acesso.do_pedido(metodo=metodo, rota=rota, consulta=_consulta(evento), campos=campos, resposta=resposta, dito=resposta.get("registro"),
                                         usuario_id=quem, endereco=_cabecalho(evento, registro_de_acesso.CABECALHO_DO_VISITANTE), quando=comecou)
    if linha is not None:
        fonte.registrar(linha)


def _metodo_e_rota(evento: dict, base: str) -> tuple[str, str]:
    return _metodo(evento), "/" + str(evento.get("rawPath") or "/").removeprefix(base).strip("/")


def _tratar(evento: dict, fonte: Fonte, segredo: str, base: str, agora: float | None, plano: Any, buscar_cotacao: Any) -> dict:
    plano = plano or _Plano()
    metodo, rota = _metodo_e_rota(evento, base)
    sessao = _cookie_do_pedido(evento)
    usuario_id = usuario_da_sessao(segredo, sessao, agora)

    if rota.startswith("/static/"):
        return _estatico(rota[len("/static/"):], "v" in _consulta(evento)) if metodo == "GET" else _resposta(405, "")
    if rota == "/no-ar" and metodo == "GET":    # a página que espera o sistema voltar pergunta aqui
        fonte.no_ar()
        return _resposta(200, "ok", extra={"content-type": "text/plain; charset=utf-8"})
    if rota == "/entrar":
        if metodo == "GET":
            # sem dado de ninguém: o navegador reaproveita. A página de volta fica no endereço, e quem a lê é o pacote de interface
            pedida = _consulta(evento)
            return _resposta(200, visual.pagina_de_entrada(base, volta=_pagina_de_volta(pedida.get("volta", ""), base), caiu=pedida.get("motivo") == "tempo",
                                                           senha_trocada=pedida.get("feito") == "senha"), extra={"cache-control": "public, max-age=300"})
        if metodo != "POST":
            return _resposta(405, visual.pagina_de_erro("Pedido não aceito", "Use o formulário de entrada.", base))
        if not _envio_do_proprio_site(evento):
            return _resposta(403, visual.pagina_de_erro("Envio recusado", "Entre pelo formulário desta página.", base))
        campos = _formulario(evento)
        volta, caiu = _pagina_de_volta(campos.get("volta", ""), base), campos.get("caiu") == "1"
        retorno = fonte.entrar(campos.get("email", ""), campos.get("senha", ""))
        if retorno.get("entrou") is True:
            abre = max(agora or time.time(), retorno.get("sessoes_valem_desde", 0))
            return _redireciona(base, _depois_de_entrar(volta, caiu, base), [_cookie(abrir_sessao(segredo, retorno["usuario"]["id"], abre), base, VALIDADE_SEGUNDOS)])
        codigo, aviso, porque = {"bloqueada": (401, NAO_ENTROU, "senha-errada-cinco-vezes"), "acesso_bloqueado": (403, ACESSO_BLOQUEADO, "acesso-bloqueado")}.get(
            retorno.get("motivo"), (401, NAO_ENTROU, "senha-ou-email-errado"))
        return {**_resposta(codigo, visual.pagina_de_entrada(base, aviso, campos.get("email", "")[:200], volta, caiu)),
                "registro": {"detalhe": porque, "conta": retorno.get("conta")}}
    if rota == "/renovar" and metodo == "POST":
        return _renovar(evento, fonte, usuario_id, sessao, base, segredo, agora)
    if rota == "/arquivo-que-nao-veio" and metodo == "POST":    # a página pediu o arquivo 3 vezes e ele não chegou: a linha no registro vira o e-mail à equipe, com o limite por pessoa
        if aceito := usuario_id is not None and _envio_do_proprio_site(evento):
            aviso_de_lentidao.anotar_arquivo("/" + _formulario(evento).get("pagina", "").removeprefix(base).strip("/"), _assinar(segredo, f"aviso:{usuario_id}")[:12])
        return _resposta(200 if aceito else 403, "{}", extra={"content-type": "application/json; charset=utf-8"})
    if rota == "/privacidade" and metodo == "GET":       # abre sem login: quem vai entrar precisa poder ler antes
        from contato import tela_da_privacidade  # só aqui: o resto da tela não paga a importação
        return _resposta(200, tela_da_privacidade.pagina(base), extra={"cache-control": "public, max-age=300"})
    if rota in ("/esqueci-a-senha", "/esqueci-a-senha/codigo"):
        from contato import tela_da_senha_esquecida  # só aqui: o resto da tela não paga a importação
        return tela_da_senha_esquecida.atender(sys.modules[__name__], evento, metodo, rota, fonte, segredo, base,
                                               registro_de_acesso.endereco_valido(_cabecalho(evento, registro_de_acesso.CABECALHO_DO_VISITANTE)))
    if rota == "/sair":
        if metodo != "POST":
            return _resposta(405, visual.pagina_de_erro("Pedido não aceito", "Use o botão Sair.", base))
        # O botão Sair leva o token da sessão, como os outros formulários: um site de fora não derruba a sessão de ninguém. Sem cookie não há
        # sessão para derrubar, e o pedido só leva ao login.
        if sessao and not _token_confere(_formulario(evento), segredo, sessao):
            return _envio_recusado(evento, base, _cascata(fonte, usuario_id, segredo, sessao) if usuario_id is not None else None, marca="")
        if usuario_id is not None:
            fonte.esquecer_cascata(usuario_id)
        return _redireciona(base, "/entrar", [_cookie("", base, 0)])
    if rota == "/pedido" and metodo in ("GET", "POST"):
        return _pedido(evento, fonte, usuario_id, sessao, base, metodo, segredo)
    if rota in ("/", "/compras", "/processos") and metodo == "GET":      # /processos é o endereço de antes de 27/12/2026, e quem o guardou chega na mesma lista
        return _compras(evento, fonte, usuario_id, sessao, base, segredo)
    if rota in PAGINAS_DA_COMPRA and metodo in ("GET", "POST"):
        return _da_compra(rota, evento, fonte, usuario_id, sessao, base, metodo, segredo)
    if rota == "/compras-parecidas" and metodo in ("GET", "POST"):
        return _compras_parecidas(evento, fonte, usuario_id, sessao, base, metodo, segredo)
    if rota == "/usuarios" and metodo in ("GET", "POST"):
        return _usuarios(evento, fonte, usuario_id, sessao, base, metodo, segredo)
    if metodo != "GET":
        return _resposta(405, visual.pagina_de_erro("Pedido não aceito", "Esta página só abre para leitura.", base))
    partes = rota.strip("/").split("/") if rota != "/" else []
    if rota != "/" and not (PADRAO_SLUG.match(partes[0]) and len(partes) <= 2 and (len(partes) == 1 or partes[0] in ("plano-anual", "custo-ia"))
                            and (len(partes) == 1 or re.fullmatch(r"[a-z0-9]{1,12}", partes[1]))):
        return _resposta(404, visual.pagina_de_erro("Página não encontrada", "O endereço não leva a nenhuma página.", base))
    if usuario_id is None:
        return _para_entrar(evento, base, sessao)
    consulta = _consulta(evento)
    _adiantar_a_lista(rota, fonte, usuario_id, consulta)
    cascata = _cascata(fonte, usuario_id, segredo, sessao)
    central = cascata["usuario"]["papel"] == "central"

    def nao_achou(texto: str = "O endereço não leva a nenhuma página.") -> dict:
        return _resposta(404, visual.pagina_de_erro("Página não encontrada", texto, base, cascata))

    if rota == "/busca":
        from contato import busca_na_tela  # só aqui: o resto da tela não paga a importação
        p = busca_na_tela.parametros(consulta)
        return _resposta(200, busca_na_tela.pagina(base=base, cascata=cascata, p=p, resultado=fonte.busca(usuario_id, **p) if len(p["q"]) >= 2 else None))
    if rota == "/fornecedores":
        from contato import fornecedores_na_tela  # só aqui: o resto da tela não paga a importação
        cnpj, de_fora = consulta.get("empresa", ""), os.environ.get(fornecedores_na_tela.VARIAVEL_FUNCAO_DE_FORA, "")
        if cnpj:
            emp = fonte.empresa(usuario_id, cnpj) if de_fora and re.fullmatch(r"[0-9]{14}", cnpj) else {"achou": False}
            if not emp["achou"]:
                return nao_achou("Esta empresa não está na lista de fornecedores.")
            try:
                dados = fornecedores_na_tela.buscar_em_outros_orgaos(de_fora, emp)
            except nuvem.NuvemErro as erro:
                raise FonteIndisponivel(f"contratos em outros orgaos: {para_o_log(erro)[:160]}") from None
            if consulta.get("pedaco") == "1":
                return _resposta(200, fornecedores_na_tela.outros_orgaos(emp, dados))
            return _resposta(200, fornecedores_na_tela.pagina_da_empresa(base=base, cascata=cascata, emp=emp, dados=dados))
        p = fornecedores_na_tela.parametros(consulta)
        return _resposta(200, fornecedores_na_tela.pagina(base=base, cascata=cascata, p=p, dados=fonte.fornecedores(usuario_id, p), de_fora=bool(de_fora)))
    if partes[0] == visual.CUSTO_IA:
        if not (central and cascata["usuario"].get("ve_custo") is True) or len(partes) > 2 or (len(partes) == 2 and partes[1] != "exportar"):
            return nao_achou()  # quem não tem a permissão ve_custo (só a Bring Data) recebe o mesmo 404 de página que não existe
        p = parametros_do_custo(consulta)
        with ThreadPoolExecutor(1) as ao_lado:       # o crédito vem da métrica da conta, enquanto o banco soma
            credito = ao_lado.submit(credito_da_chave) if len(partes) == 1 else None
            relatorio = fonte.custo({"desde": p["de"], "ate": p["ate"], "passo": p["passo"], "tipo": p["tipo"], "modelo": p["modelo"]})
            cotacoes = cotacoes_do_relatorio(fonte, relatorio, buscar_cotacao)
        linhas, total, por_tipo = linhas_do_custo(relatorio, cotacoes)
        if len(partes) == 2:
            return _resposta(200, exportar_custo(linhas, total), extra={"content-type": "text/csv; charset=utf-8",
                             "content-disposition": 'attachment; filename="custo-de-ia.csv"'})
        paginas = max(1, -(-len(linhas) // exemplo.POR_PAGINA))
        p["pagina"] = min(p["pagina"], paginas)
        inicio = (p["pagina"] - 1) * exemplo.POR_PAGINA
        filtrado = any(p[k] for k in ("de", "ate", "passo", "tipo", "modelo"))
        return _resposta(200, visual.pagina_custo_ia(
            base=base, cascata=cascata, p=p, opcoes=relatorio["opcoes"], linhas=linhas, pagina_itens=linhas[inicio:inicio + exemplo.POR_PAGINA],
            total=total, por_tipo=por_tipo, cotacoes=cotacoes, sem_registro=not linhas and not filtrado,
            por_dia=custo_por_dia(relatorio, cotacoes), credito=credito.result()))
    if partes[0] != "plano-anual" or "plano-anual" not in visual.SISTEMAS_NA_NAVEGACAO or not any(s["slug"] == "plano-anual" for s in cascata["sistemas"]):
        return nao_achou("O endereço não leva a nenhum sistema.")
    try:
        todos = plano.itens(cascata["secretarias"])
    except Exception as erro:  # noqa: BLE001 - a fonte do plano caiu: a tela mostra que está abrindo, volta sozinha, e nada do erro vaza
        print(para_o_log(f"[tela-do-piloto] plano anual indisponivel: {type(erro).__name__}"), file=sys.stderr, flush=True)
        p = parametros_do_painel(consulta, cascata)
        return _resposta(503, visual.painel(base=base, cascata=cascata, p=p, filtrados=[], pagina_itens=[], total_sem_filtro=0, total=0,
                                            r=exemplo.resumo([]), ano_sem_dados=False, erro=True))
    if len(partes) == 2 and partes[1] == "exportar":
        p = parametros_do_painel(consulta, cascata)
        linhas = _filtrar_do_painel(todos, p)
        return _resposta(200, exportar(linhas, central), extra={"content-type": "text/csv; charset=utf-8",
                         "content-disposition": f'attachment; filename="plano-anual-{p["ano"]}.csv"'})
    if len(partes) == 2:
        item = next((i for i in todos if str(i.id) == partes[1]), None)
        if item is None:
            return nao_achou()
        return _resposta(200, visual.detalhe(base=base, cascata=cascata, item=item, voltar=_volta(consulta)))
    p = parametros_do_painel(consulta, cascata)
    filtrados = _filtrar_do_painel(todos, p)
    paginas = max(1, -(-len(filtrados) // exemplo.POR_PAGINA))
    p["pagina"] = min(p["pagina"], paginas)
    inicio = (p["pagina"] - 1) * exemplo.POR_PAGINA
    ano_sem_dados = not any(i.data_prevista.year == p["ano"] for i in todos)
    return _resposta(200, visual.painel(base=base, cascata=cascata, p=p, filtrados=filtrados,
                                        pagina_itens=filtrados[inicio:inicio + exemplo.POR_PAGINA], total_sem_filtro=len(todos),
                                        total=len(filtrados), r=exemplo.resumo(filtrados), ano_sem_dados=ano_sem_dados))


def token_do_formulario(segredo: str, sessao: str | None) -> str:
    """O token que cada formulário de escrita leva escondido: a assinatura (HMAC-SHA256, com o segredo da sessão) do próprio cookie de
    sessão. Um site de fora não tem o cookie nem o segredo, e por isso não monta um envio que passe. O que se assina é o nome da sessão, que a renovação mantém."""
    try:
        marca = _marca_da_sessao(sessao) if sessao else ""
    except (ValueError, TypeError, AttributeError):       # cookie malformado: a assinatura dele inteiro não confere com formulário nenhum
        marca = sessao or ""
    return _assinar(segredo, "formulario|" + marca)


def _token_confere(campos: dict[str, str], segredo: str, sessao: str | None) -> bool:
    return bool(sessao) and hmac.compare_digest(campos.get("token", "").encode(), token_do_formulario(segredo, sessao).encode())


def _adiantar_a_lista(rota: str, fonte: Fonte, usuario_id: int, consulta: dict[str, str]) -> None:
    """As duas páginas que toda pessoa abre e que têm uma lista só. O pedido tem de ser igual ao que a página faz depois: o diferente custa uma chamada a mais."""
    if rota == "/busca":
        from contato import busca_na_tela
        p = busca_na_tela.parametros(consulta)
        if len(p["q"]) >= 2:
            fonte.adiantar(usuario_id, "busca.buscar", fonte.pedido_da_busca(usuario_id, **p))
    elif rota == "/fornecedores" and not consulta.get("empresa"):
        from contato import fornecedores_na_tela
        fonte.adiantar(usuario_id, "fornecedores.listar", fonte.pedido_dos_fornecedores(usuario_id, fornecedores_na_tela.parametros(consulta)))


def _cascata(fonte: Fonte, usuario_id: int, segredo: str, sessao: str | None) -> dict:
    """A cascata do usuário com o token do formulário desta sessão, que a casca de toda página põe no botão Sair. É uma cópia: a cascata
    guardada na Fonte vale para todas as sessões do usuário, e o token é de uma sessão só. A sessão aberta antes da última troca de senha não vale mais."""
    dados = fonte.cascata(usuario_id)
    if sessao and _abertura_da_sessao(sessao) < dados["usuario"].get("sessoes_valem_desde", 0):
        raise SemAcesso("sessao aberta antes da troca da senha")
    return {**dados, "usuario": {**dados["usuario"], "id": usuario_id}, "token": token_do_formulario(segredo, sessao),
            **({"sessao_segundos": max(1, _dados_da_sessao(sessao)["ate"] - int(time.time()))} if sessao else {})}


def _renovar(evento: dict, fonte: Fonte, usuario_id: int | None, sessao: str | None, base: str, segredo: str, agora: float | None) -> dict:
    """Mais 8 horas para quem clicou em Continuar trabalhando, na janela que avisa um minuto antes do fim da sessão. O acesso é lido de novo no banco, sem a cópia de 60 segundos:
    quem foi bloqueado, ou teve a senha trocada, não renova. A sessão continua com o mesmo nome, e os formulários abertos em outras abas seguem valendo."""
    json_ = {"content-type": "application/json; charset=utf-8"}
    if usuario_id is None or not sessao or not _envio_do_proprio_site(evento):
        return _resposta(401, "{}", extra=json_)
    fonte.esquecer_cascata(usuario_id)
    try:
        _cascata(fonte, usuario_id, segredo, sessao)
    except SemAcesso:
        return _resposta(401, "{}", [_cookie("", base, 0)], json_)
    nova = abrir_sessao(segredo, usuario_id, agora, _marca_da_sessao(sessao))
    return _resposta(200, json.dumps({"segundos": VALIDADE_SEGUNDOS}), [_cookie(nova, base, VALIDADE_SEGUNDOS)], json_)


SEM_CONFIRMACAO = "O formulário veio sem a confirmação da sua sessão, e nada foi gravado."
# o envio que a página mandou sozinha: a primeira vez pode ter sido gravada, e a tela não diz o que não sabe
SEM_SABER = "A sua sessão mudou durante o envio, e o sistema ainda está conferindo se ele foi gravado. Abra a página outra vez para ver. O que você escreveu continua na tela."


def _envio_recusado(evento: dict, base: str, cascata: dict | None, marca: str = " data-envio-recusado") -> dict:
    """O token do formulário é de uma sessão que já não vale. O envio que a página mandou sozinha (REENVIO) volta para a página de onde saiu, e ela devolve o que a pessoa escreveu.
    Ele não diz que nada foi gravado, porque a primeira vez pode ter sido. No formulário que não sai da página (data-ui-envia) o texto continua nele.
    No clique da pessoa, a marca diz ao tela.js para guardar o texto até ela abrir o formulário outra vez. O botão Sair não leva texto, e vai sem ela."""
    if not _sem_sair(evento) and _formulario(evento, MAIOR_ENVIO_GUARDADO).get(REENVIO):
        volta = "/pedido" if _metodo_e_rota(evento, base)[1] == "/pedido" else _para_onde_volta(evento, base)[0].removeprefix(base)
        return {**_redireciona(base, volta), "registro": {"o_que": "recusado"}}
    return _resposta(403, visual.pagina_de_erro("Envio recusado", SEM_CONFIRMACAO, base, cascata, marca))


def _usuarios(evento: dict, fonte: Fonte, usuario_id: int | None, sessao: str | None, base: str, metodo: str, segredo: str) -> dict:
    """A tela de usuários, do perfil central e de quem ele autorizou a criar os acessos da secretaria. Os outros recebem o mesmo 404 de página que não existe, no GET
    e no POST. Quem não é central cria só usuário comum da própria secretaria: os dois vêm do acesso, e nunca do formulário. O cadastro confere as duas senhas aqui, e o
    resto (formato, perfil, secretaria, e-mail repetido, quem pode) o banco confere. A senha digitada não volta em página nenhuma.
    acao=mudar: uma mudança num usuário que já existe (usuarios_na_tela.MUDANCAS)."""
    if usuario_id is None:
        return _para_entrar(evento, base, sessao)
    from contato import usuarios_na_tela  # só aqui: o resto da tela não paga a importação
    cascata = _cascata(fonte, usuario_id, segredo, sessao)
    central = cascata["usuario"]["papel"] == "central"
    nao_ha = lambda: _resposta(404, visual.pagina_de_erro("Página não encontrada", "O endereço não leva a nenhuma página.", base, cascata))
    if not central and cascata["usuario"].get("cria_acessos") is not True:
        return nao_ha()

    def da_compra() -> dict | None:
        """A compra de onde a pessoa veio, pelo campo Quem pede. O banco só a devolve a quem a vê, e o número de outra secretaria é como se não viesse."""
        numero = _inteiro((_consulta(evento) if metodo == "GET" else campos).get("compra", ""), 0, 0, 10 ** 9 - 1)
        compra = fonte.compra(usuario_id, numero) if numero else None
        return compra["processo"] if compra else None

    def pagina(codigo: int = 200, **mais: Any) -> dict:
        if codigo != 200 and _sem_sair(evento):      # o formulário com senha não sai da página: a frase entra no campo, e o que a pessoa escreveu continua lá
            return _em_json(codigo, {"erros": {mais["campo_errado"]: mais["erro"]}} if mais.get("campo_errado") else {"aviso": mais["erro"]})
        lista = fonte.usuarios(usuario_id)
        if lista.get("listou") is False:            # o poder foi tirado agora há pouco, e a cascata guardada ainda não sabe
            fonte.esquecer_cascata(usuario_id)
            return nao_ha()
        return _resposta(codigo, usuarios_na_tela.pagina(base=base, cascata=cascata, usuarios=lista.get("usuarios", []), ficaram=lista.get("nomes_que_ficaram", 0), token=cascata["token"], da_compra=da_compra(), **mais))

    def dos_nomes(codigo: int = 200, **mais: Any) -> dict:
        lidos = fonte.nomes_que_ficaram(usuario_id)
        return _resposta(codigo, usuarios_na_tela.pagina_dos_nomes(base=base, cascata=cascata, nomes=lidos["nomes"], token=cascata["token"], **mais)) if lidos.get("listou") else nao_ha()

    if metodo == "GET":
        consulta = _consulta(evento)
        if consulta.get("conferir") == "1":
            return dos_nomes(feito=consulta.get("feito", "")) if central else nao_ha()
        return pagina(feito=consulta.get("feito", ""), quem=_inteiro(consulta.get("quem", ""), 0, 0, 10 ** 9))
    campos = _formulario(evento)
    if not _token_confere(campos, segredo, sessao):
        return _envio_recusado(evento, base, cascata)
    if campos.get("acao") == "nome" and central:
        alvo, quantos = campos.get("alvo", ""), campos.get("quantos", "")
        if campos.get("decisao") not in ("tirar", "deixar") or not re.fullmatch(r"[1-9]\d{0,8}", alvo) or not re.fullmatch(r"\d{1,6}", quantos):
            return dos_nomes(400, erro=usuarios_na_tela.NADA_MUDOU)
        feito = "tirou" if campos["decisao"] == "tirar" else "deixou"
        if fonte.nomes_que_ficaram(usuario_id, {"conta_id": int(alvo), "quantos": int(quantos), "sai": feito == "tirou"}).get("mudou") is not True:
            return dos_nomes(409, erro=usuarios_na_tela.TRECHOS_MUDARAM)
        return {**_redireciona(base, f"/usuarios?conferir=1&feito={feito}"), "registro": {"detalhe": f"{feito}-{int(alvo)}"}}
    aprova = [tipo for campo, tipo, _ in usuarios_na_tela.APROVA if campos.get(campo)]
    if campos.get("acao") == "mudar":
        muda, alvo = campos.get("muda", ""), campos.get("alvo", "")
        if muda == "apagar" and re.fullmatch(r"[1-9]\d{0,8}", alvo):
            if campos.get("palavra", "").upper() != usuarios_na_tela.PALAVRA_DE_APAGAR:
                return pagina(400, erro=usuarios_na_tela.FALTA_A_PALAVRA)
            retorno = fonte.apagar_conta(usuario_id, int(alvo))
            if retorno.get("mudou") is not True:
                return pagina(403, erro=usuarios_na_tela.FORA_DO_ALCANCE)
            fonte.esquecer_cascata(int(alvo))
            feito = "apagou" if retorno.get("nos_textos") else "apagou-menos-textos"
            return {**_redireciona(base, f"/usuarios?feito={feito}"), "registro": {"detalhe": f"apagar-{int(alvo)}"}}
        if muda not in usuarios_na_tela.MUDANCAS or not re.fullmatch(r"[1-9]\d{0,8}", alvo):
            return pagina(400, erro=usuarios_na_tela.NADA_MUDOU)
        if muda == "senha" and (not campos.get("senha") or campos.get("senha") != campos.get("senha2")):
            return pagina(400, erro=visual.SENHAS_DIFERENTES)
        if muda == "aprova":
            retorno = fonte.nomear_aprovador(usuario_id, int(alvo), aprova, campos.get("secretaria", "")[:60])
            retorno = {**retorno, "mudou": retorno.get("nomeou"), "texto": None}
            if retorno.get("motivo") == "invalido":
                return pagina(400, erro=usuarios_na_tela.FALTA_A_SECRETARIA_DE_QUEM_APROVA)
        elif muda == "identifica":
            retorno = fonte.identificar_usuario(usuario_id, int(alvo), *(campos.get(c, "")[:200] for c in ("cargo", "matricula", "portaria")))
        else:
            retorno = fonte.mudar_usuario(usuario_id, int(alvo), {"senha": campos["senha"]} if muda == "senha" else usuarios_na_tela.MUDANCAS[muda])
        if retorno.get("mudou") is not True:
            return pagina(400 if retorno.get("motivo") == "invalido" else 403,
                          erro="Dado fora da regra: " + str(retorno.get("texto")) + "." if retorno.get("texto") else usuarios_na_tela.FORA_DO_ALCANCE)
        fonte.esquecer_cascata(int(alvo))
        return {**_redireciona(base, f"/usuarios?feito={muda}&quem={int(alvo)}"), "registro": {"detalhe": f"{muda}-{int(alvo)}"}}
    valores = {k: campos.get(k, "")[:200] for k in ("nome", "email", "papel", "secretaria", "cargo", "matricula", "portaria", *(campo for campo, _, _ in usuarios_na_tela.APROVA))}
    if not central:
        valores.update(papel="secretaria", secretaria=cascata["secretarias"][0]["slug"] if cascata["secretarias"] else "")
    de_novo = lambda codigo, texto, campo="": pagina(codigo, valores=valores, erro=texto, campo_errado=campo)
    if not campos.get("senha") or campos.get("senha") != campos.get("senha2"):
        return de_novo(400, visual.SENHAS_DIFERENTES, "senha2")
    if valores["papel"] not in usuarios_na_tela.PERFIS:
        return de_novo(400, "Escolha o perfil do usuário.", "papel")
    if valores["papel"] != "central" and not valores["secretaria"]:
        return de_novo(400, visual.FALTA_A_SECRETARIA, "secretaria")
    if aprova and not valores["secretaria"]:
        return de_novo(400, usuarios_na_tela.FALTA_A_SECRETARIA_DE_QUEM_APROVA, "secretaria")
    com_o_poder = valores["papel"] == usuarios_na_tela.COM_O_PODER
    retorno = fonte.criar_usuario(usuario_id, {"nome": valores["nome"], "email": valores["email"], "papel": "secretaria" if com_o_poder else valores["papel"],
                                               "secretaria": valores["secretaria"] if valores["papel"] != "central" else "", "senha": campos["senha"],
                                               **({"cria_acessos": True} if com_o_poder else {})})
    if retorno.get("criado") is True:
        if any(valores[c].strip() for c in ("cargo", "matricula", "portaria")):
            fonte.identificar_usuario(usuario_id, int(retorno["id"]), valores["cargo"][:120], valores["matricula"][:30], valores["portaria"][:120])
        if aprova:                          # criar o acesso e dizer o que a pessoa aprova são um formulário só
            fonte.nomear_aprovador(usuario_id, int(retorno["id"]), aprova, valores["secretaria"])
        fonte.esquecer_cascata(usuario_id)  # quem grava usuário não deixa cascata guardada para trás (a lista de processos nunca é guardada)
        novo = _inteiro(str(retorno.get("id") or ""), 0, 0, 10 ** 9)
        volta = da_compra()                 # quem veio de um pedido volta a ele, com a pessoa nova já escolhida, quando ela é da secretaria que pede
        no_pedido = volta and valores["papel"] != "central" and valores["secretaria"] == volta["secretaria_slug"]
        para = f"/completar?processo={volta['id']}&cadastrada={novo}" if no_pedido else f"/usuarios?feito=criado&quem={novo}" + (f"&compra={volta['id']}" if volta else "")
        return {**_redireciona(base, para), "registro": {"detalhe": f"criado-{novo}"}}
    if retorno.get("motivo") == "negado":
        return nao_ha()
    if retorno.get("motivo") == "email_repetido":
        return de_novo(409, visual.EMAIL_REPETIDO, "email")
    return de_novo(400, "Dado fora da regra: " + str(retorno.get("texto") or "confira os campos") + ".")


def _pedido(evento: dict, fonte: Fonte, usuario_id: int | None, sessao: str | None, base: str, metodo: str, segredo: str) -> dict:
    """O pedido em texto livre (item 2.1, Ramon, 20/12/2026: "é escrever texto livre e encaixe em item no Catálogo Federal"). A secretaria escreve o
    que precisa, a quantidade e a unidade, o sistema encaixa cada texto num item do catálogo e MOSTRA o item (código e descrição), e só então ela abre o
    pedido, que vira processo na etapa do pedido. A linha que o catálogo não atende segue com o texto dela (visual.SEM_ITEM). A secretaria abre só na dela (vem do acesso, nunca do
    formulário), e o setor central abre em nome da secretaria que escolher. Quem vê o quê é o banco (regra de acesso por linha).
    acao=linha: o tela.js pede o item de uma linha só (24/12/2026), e volta o pedaço da coluna do item. Com p, é a troca pedida em Procurar outro. Com item e a, a linha já tinha
    esse item, que saiu do texto a: ele continua, mesmo que a busca não o traga, a não ser que o texto seja outro.
    acao=escolher: o tela.js pede ao modelo o item da mesma linha (27/12/2026). Sem resposta dele, a linha volta com o aviso e o primeiro item marcado (_sem_a_ia). Sem modelo ligado, volta
    204, e a linha fica com a sugestão que já estava, sem aviso.
    acao=encaixar e acao=mais: os itens de todas as linhas, e uma linha a mais, para quem está sem JavaScript.
    acao=abrir: grava. Se alguma linha chega sem resposta, com o item de um texto que já mudou ou com uma troca por procurar, nada é gravado: a página volta com o item dela.
    O pedido só abre com item escolhido para o texto da linha (28/12/2026). A sugestão da busca, que aparece antes da escolha do modelo, volta para a pessoa conferir (_quem_escolheu).
    Os campos de cada linha n: t_n o texto, n_n a quantidade, u_n a unidade, i_n o item, c_n quem o escolheu, b_n o nome que trocou o item, a_n o texto que gerou a lista na tela, p_n a troca digitada, f_n por que a IA não respondeu
    e g_n o item que ela já tinha escolhido e a página não conseguiu mostrar, porque a consulta da linha não voltou (só a página aberta antes de 01/01/2027 o manda).
    Cada número do catálogo entra uma vez só no pedido (_linha_repetida)."""
    if usuario_id is None:
        return _para_entrar(evento, base, sessao)
    if metodo == "POST" and (espera := ESPERA_NA_LINHA_S.get(_formulario(evento).get("acao", ""))):
        nuvem.esperar_vaga_ate(time.monotonic() + espera)
    cascata = _cascata(fonte, usuario_id, segredo, sessao)
    central = cascata["usuario"]["papel"] == "central"
    token = cascata["token"]
    numero, compra = _consulta(evento).get("troca", "") if metodo == "GET" else "", None
    if metodo == "GET" and not numero:
        return _resposta(200, visual.pagina_pedido(base=base, cascata=cascata, token=token, linhas=[], valores={}))
    campos = _formulario(evento, TAMANHO_MAXIMO_DO_CORPO + visual.LINHAS_DO_PEDIDO * TAMANHO_DA_LINHA_DO_PEDIDO) if metodo == "POST" else {}
    if metodo == "POST" and not _token_confere(campos, segredo, sessao):
        return _envio_recusado(evento, base, cascata)
    if numero := numero or (campos.get("troca", "") if campos.get("acao") not in ("linha", "escolher") else ""):          # a troca do item de um pedido já aberto (contato/tela_da_troca.py)
        from contato import tela_da_compra, tela_da_troca
        compra = fonte.compra(usuario_id, int(numero)) if re.fullmatch(r"[1-9]\d{0,8}", numero) else None
        if compra is None:
            return tela_da_compra.nao_achou(sys.modules[__name__], base, cascata)
        if not tela_da_troca.pode(cascata["usuario"], compra):
            return _redireciona(base, f"/compra?processo={numero}#h-itens")
    if metodo == "GET":
        linhas = tela_da_troca.linhas(compra, DA_PESSOA)
        _encaixar(fonte, usuario_id, linhas, segredo)
        return _resposta(200, visual.pagina_pedido(base=base, cascata=cascata, token=token, linhas=linhas, valores={}, troca=tela_da_troca.dados(base, compra)))
    escrito = lambda nome: campos.get(nome, "")[:500]
    acao = campos.get("acao")
    if acao == "linha":
        n, texto, busca = campos.get("n", ""), escrito("t"), escrito("b")
        if not re.fullmatch(r"[1-9]\d{0,2}", n) or int(n) > visual.LINHAS_DO_PEDIDO or not texto:
            return _resposta(400, "")
        linha = {"n": int(n), "texto": texto, "busca": busca, "procura": escrito("p"), "item": campos.get("item", ""), "aplicada": escrito("a")}
        _encaixar(fonte, usuario_id, [linha], segredo)
        return _resposta(200, visual.item_da_linha(int(n), linha))
    if acao == "escolher":      # contato/escolha_do_item.py
        n, texto = campos.get("n", ""), escrito("t")
        if not re.fullmatch(r"[1-9]\d{0,2}", n) or int(n) > visual.LINHAS_DO_PEDIDO or not texto:
            return _resposta(400, "")
        linha = _escolher_pelo_modelo(fonte, usuario_id, texto, segredo, trouxe=campos.get("trouxe") == "1")
        if not linha:
            return _resposta(204, "")
        return _resposta(200, visual.item_da_linha(int(n), linha))
    valores = {"secretaria": campos.get("secretaria", "") if central else "",
               "linhas": min(_inteiro(campos.get("linhas", ""), 0) + (acao == "mais"), visual.LINHAS_DO_PEDIDO)}
    linhas, erro = [], ""
    for n in range(1, visual.LINHAS_DO_PEDIDO + 1):
        texto, quantidade_digitada, busca, procura = (escrito(f"{letra}_{n}") for letra in "tnbp")
        if not (texto or quantidade_digitada or busca or procura):
            continue
        quantidade, unidade, guardado = _valor(quantidade_digitada), campos.get(f"u_{n}", ""), campos.get(f"g_{n}", "")
        if not texto or quantidade is None or quantidade <= 0:
            erro = erro or f"Cada linha precisa do texto do que você quer e de uma quantidade maior que zero. Confira a linha {n}."
        elif unidade and unidade not in (*visual.UNIDADES_DO_PEDIDO, *(i["unidade"] for i in (compra or {"itens": []})["itens"])):
            erro = erro or "Escolha na lista a unidade de cada linha."
        linhas.append({"n": n, "texto": texto, "quantidade_digitada": quantidade_digitada, "quantidade": quantidade, "unidade": unidade,
                       # sem JavaScript, a opção à vista que a pessoa marcou vem em v_n
                       "item": guardado or campos.get(f"i_{n}", "") or campos.get(f"v_{n}", ""), "busca": busca, "procura": procura, "aplicada": (busca or texto) if guardado else escrito(f"a_{n}"),
                       "motivo_sem_ia": campos.get(f"f_{n}", "") if campos.get(f"f_{n}") in ia_sem_resposta.MOTIVOS else "", "por_mostrar": bool(guardado), "marca": campos.get(f"c_{n}", "")[:len(DA_PESSOA) + 500]})
    secretaria = valores["secretaria"] if central else (cascata["secretarias"][0]["slug"] if cascata["secretarias"] else "")
    if compra is not None:
        secretaria = compra["processo"]["secretaria_slug"]
        usados = set()
        for l in linhas:          # a linha que já estava no pedido traz o número dela, e a nova vem sem ele
            numero_da_linha = campos.get(f"d_{l['n']}", "")
            l["item_id"] = next((i["id"] for i in compra["itens"] if str(i["id"]) == numero_da_linha and i["id"] not in usados), None)
            usados.add(l["item_id"])
    if not linhas:
        erro = visual.FALTA_TUDO
    elif not erro and (not secretaria or secretaria not in {s["slug"] for s in cascata["secretarias"]}):
        erro = "Escolha a secretaria do pedido."

    def pagina(codigo: int, erro: str = "", aviso: str = "") -> dict:
        return _resposta(codigo, visual.pagina_pedido(base=base, cascata=cascata, token=token, linhas=linhas, valores=valores, erro=erro, aviso=aviso, troca=tela_da_troca.dados(base, compra, campos.get("visto")) if compra is not None else None))

    def mostrar(quais: list[dict]) -> None:
        """A página inteira mostra o item de cada linha. O único item da linha vale como escolha dela no clique seguinte em Abrir pedido. Das opções, nenhuma volta escolhida por ela."""
        for l in quais:
            l["mostra"] = True
            if not l["por_mostrar"] and not l["marca"]:      # a sugestão que ninguém escolheu
                l["item"] = ""
        _encaixar(fonte, usuario_id, quais, segredo)
        for l in quais:
            l.update(mostra=not l["marca"], marca=l["marca"] or DA_PESSOA + l["texto"])

    if acao == "mais":
        mostrar([l for l in linhas if l["texto"]])
        return pagina(200)
    if erro:
        return pagina(400, erro)
    if acao != "abrir":
        mostrar(linhas)
        return pagina(200)

    def conferir(estas: list[dict]) -> dict:
        mostrar(linhas)
        quais = [str(l["n"]) for l in estas]
        return pagina(200, aviso=f"Confira {'a linha ' + quais[0] if len(quais) == 1 else 'as linhas ' + ', '.join(quais[:-1]) + ' e ' + quais[-1]} e clique em "
                                 f"{'Abrir pedido' if compra is None else visual.TROCAR}. Nada foi gravado ainda.")
    # a_n é o texto que gerou a lista da linha. A linha sem item (visual.SEM_ITEM) também tem de ter sido mostrada assim
    a_conferir = [l for l in linhas if l["procura"] or l["por_mostrar"] or ((l["busca"] or l["aplicada"]) and (l["busca"] or l["texto"]) != l["aplicada"])
                  or not re.fullmatch(rf"(material|servico):\d{{1,10}}|{visual.SEM_ITEM}", l["item"]) or not _quem_escolheu(segredo, l)]
    if a_conferir:
        return conferir(a_conferir)
    if repetida := _linha_repetida(linhas):
        mostrar(linhas)
        return pagina(400, "{} da linha {} já está na linha {}. Cada item entra uma vez só no pedido.".format(*repetida))
    itens = []
    for l in linhas:
        tipo, _, codigo = l["item"].partition(":")
        itens.append({"tipo": tipo if codigo else None, "codigo": int(codigo) if codigo else None, "quantidade": str(l["quantidade"]), "texto": l["texto"],
                      "unidade": l["unidade"] or None, "escolha": {"por": _quem_escolheu(segredo, l), "para": l["texto"]}, **({"sem_ia": l["motivo_sem_ia"]} if l["motivo_sem_ia"] else {})})
    if compra is not None:
        retorno = fonte.trocar_item(usuario_id, int(numero), [{**i, "item_id": l["item_id"]} for i, l in zip(itens, linhas, strict=True)], _inteiro(campos.get("visto", ""), 0, 0, 10 ** 12))
        if "recusado" not in retorno:
            return _redireciona(base, f"/completar?processo={numero}&feito={'trocou' if retorno.get('trocou') or retorno.get('repetido') else 'sem_troca'}")
        if not retorno.get("conferir"):
            return pagina(400, tela_da_compra.a_recusa(retorno["recusado"]))
    else:
        retorno = fonte.abrir_pedido(usuario_id, secretaria, itens, campos.get("pagina", "")[:64])
    if retorno.get("aberto") is True:
        return _redireciona(base, f"/completar?processo={_inteiro(str(retorno.get('id') or ''), 0, 0, 10 ** 9)}&feito=aberta")
    if retorno.get("conferir"):      # a resposta guardada deste texto tem outro item na frente
        estas = [linhas[n] for n in retorno["conferir"]]
        for l in estas:
            l.update(marca="", item="")
        return conferir(estas)
    return pagina(400, "Não foi possível abrir o pedido: " + str(retorno.get("texto") or "confira os campos") + ".")


def _procurar(fonte: Fonte, usuario_id: int, textos: list[str]) -> dict[str, dict]:
    """{texto: o encaixe dele no catálogo}, sem repetir texto."""
    unicos = list(dict.fromkeys(textos))
    partes = [unicos[i:i + TEXTOS_POR_CONSULTA] for i in range(0, len(unicos), TEXTOS_POR_CONSULTA)]
    if len(partes) < 2:
        voltas = [fonte.encaixar(usuario_id, parte) for parte in partes]
    else:
        with ThreadPoolExecutor(CONSULTAS_AO_MESMO_TEMPO) as fila:      # a primeira que falha sobe, como quando iam em fila
            voltas = list(fila.map(lambda parte: fonte.encaixar(usuario_id, parte), partes))
    return {t: e for parte, volta in zip(partes, voltas, strict=True) for t, e in zip(parte, volta, strict=True)}


def _linha_repetida(linhas: list[dict]) -> tuple[str, int, int] | None:
    """(o que se repete, a linha, a linha em que ele já está). Cada número do Catálogo Federal entra uma vez só no pedido, e na linha sem número vale o texto igual (Ramon, 01/01/2027)."""
    onde: dict[str, int] = {}
    for l in linhas:
        sem_numero = l["item"] == visual.SEM_ITEM
        chave = " ".join(l["texto"].split()).casefold() if sem_numero else "{}:{}".format(l["item"].partition(":")[0], int(l["item"].partition(":")[2]))
        if chave in onde:
            return "O texto" if sem_numero else "O item", l["n"], onde[chave]
        onde[chave] = l["n"]
    return None


DO_SISTEMA, DA_PESSOA = "sistema:", "pessoa:"      # o começo de c_n, que diz quem escolheu o item da linha. Vazio, ninguém escolheu: é a sugestão da busca


def _selo(segredo: str, texto: str, item: str) -> str:
    """O sistema escolheu este item para este texto: pelo modelo, pela resposta guardada dele ou pelo código que a pessoa digitou. Só o servidor o escreve, e ele não serve a outro texto nem a outro item."""
    return DO_SISTEMA + _assinar(segredo, f"item do pedido\n{texto}\n{item}")[:32]


def _quem_escolheu(segredo: str, linha: dict) -> str:
    """"sistema", "pessoa" ou "": quem escolheu o item desta linha para o texto que está nela agora. A marca da pessoa leva o texto, e não vale quando ele muda."""
    quem, dois_pontos, para = linha["marca"].partition(":")
    if quem + dois_pontos == DA_PESSOA and para.strip() == linha["texto"].strip():
        return "pessoa"
    return "sistema" if hmac.compare_digest(linha["marca"].encode(), _selo(segredo, linha["texto"], linha["item"]).encode()) else ""


TRES_OPCOES_A_VISTA = "PEDIDO_TRES_OPCOES"      # ligadas pela Decisão 319 (Ramon, 27/12/2026, às 18:00: "Sim, três opções"). O valor "nao" desliga sem publicar de novo


def _linha_nova(fonte: Fonte, usuario_id: int, texto: str, segredo: str) -> dict:
    """A linha como este texto a abriria num pedido novo, com o item guardado ou o da busca selecionado."""
    linha = {"n": 0, "texto": texto, "busca": "", "procura": "", "item": "", "aplicada": ""}
    _encaixar(fonte, usuario_id, [linha], segredo)
    return linha


def _escolher_pelo_modelo(fonte: Fonte, usuario_id: int, texto: str, segredo: str, trouxe: bool = False) -> dict | None:
    """A linha com o item que o modelo escolheu selecionado, os outros dele e depois os da busca, sem repetir. Sem a resposta dele, o primeiro da conta do banco vem selecionado, com o aviso
    de contato/ia_sem_resposta.py. None quando o modelo não está ligado ou falta o banco: a pessoa segue com a sugestão da busca, que já está na tela. O mesmo texto nunca paga duas vezes, porque a pergunta passa pela porta única (contato/respostas_guardadas.py): o que já tem item guardado veio com ele na
    consulta da linha, e aqui também é None.
    `trouxe` diz que a linha ficou com o item que a pessoa escolheu para outro texto. A consulta manteve esse item, e o que já se sabe do texto novo sai por aqui, para virar sugestão."""
    from contato import escolha_do_item, item_ja_escolhido, respostas_guardadas
    from contato import juiz_da_base_de_leitura as juiz
    parametro = os.environ.get(juiz.VARIAVEL_DO_PARAMETRO, "")
    if not parametro:
        return None
    if texto.strip().isdigit():      # só dígitos é o código do item, e a busca já o acha
        return _linha_nova(fonte, usuario_id, texto, segredo) if trouxe else None
    inicio, nome, guarda, escolha = time.perf_counter(), item_ja_escolhido.chave(texto), fonte.respostas_guardadas(usuario_id), {}

    def perguntar(_: list[str]) -> dict:
        chave, prazo_s = juiz.chave_do_parametro(parametro), escolha_do_item.PRAZO_S - (time.perf_counter() - inicio)
        escolha.update(escolha_do_item.escolher(texto, lambda nomes: fonte.candidatos(texto, nomes), chave, prazo_s=prazo_s,
                                                medidas=lambda rotulo, codigos: fonte.medidas(texto, rotulo, codigos)))
        dita = item_ja_escolhido.resposta(texto, escolha)[nome]
        return {nome: respostas_guardadas.Resposta(dita, inteira=dita["grau"] != item_ja_escolhido.FALTA_PENSAR)}
    lidas, com_outra = guarda.ler(item_ja_escolhido.ASSUNTO, [nome])
    try:
        respostas_guardadas.perguntar_uma_vez("item_do_pedido", [nome], perguntar, guarda, lidas, com_outra, espera_s=escolha_do_item.ESPERA_PELA_OUTRA_S)
        if not escolha:      # já guardada, e a consulta da linha veio com ela. A que outra pessoa pediu agora e chegou na espera ainda não está na página
            print(para_o_log(json.dumps({"evento": "item-escolhido", "por": "guardado", "custo": 0})))
            return _linha_nova(fonte, usuario_id, texto, segredo) if trouxe or nome not in lidas else None
    except (escolha_do_item.EscolhaIndisponivel, juiz.ErroDoJuiz, FonteIndisponivel) as erro:
        print(para_o_log(json.dumps({"evento": "item-sem-modelo", "motivo": type(erro).__name__})))      # nunca o texto do pedido
        return _sem_a_ia(_linha_nova(fonte, usuario_id, texto, segredo), ia_sem_resposta.falha(erro)) if isinstance(erro, juiz.ErroDoJuiz) else None
    print(para_o_log(json.dumps({"evento": "item-escolhido", "por": escolha["por"], "custo": round(escolha["custo"], 5)})))
    if escolha["por"] != "escolha":      # o modelo não terminou de pensar, e só o texto fica na lista do que falta
        fonte.anotar_o_que_falta_pensar(usuario_id, item_ja_escolhido.resposta(texto, escolha))
    primeiro, opcoes = f"{escolha['itens'][0]['tipo']}:{escolha['itens'][0]['codigo']}", _com_as_medidas(escolha["itens"], _medida(escolha))
    do_modelo = escolha["por"] == "escolha"      # sem a resposta dele, o primeiro é o da conta do banco, e quem decide é a pessoa
    na_duvida = bool(_a_vista(escolha) or _medida(escolha))      # com opções à vista, nenhuma vem escolhida
    linha = {"texto": texto, "aplicada": texto, "encaixe": {"opcoes": opcoes, "escolhido": "" if na_duvida else primeiro}, "a_vista": _a_vista(escolha), "medida": _medida(escolha),
             "marca": _selo(segredo, texto, primeiro) if do_modelo and not na_duvida else "", "por_confirmar": [] if do_modelo else _por_confirmar(opcoes, texto)}
    return _sem_a_ia(linha, escolha["sem_ia"]) if escolha.get("sem_ia") else linha


def _sem_a_ia(linha: dict, sem_ia: dict) -> dict | None:
    """A IA não respondeu: o primeiro item do programa vem marcado, e a linha diz por que e quando tentar de novo (Decisão 1409). Sem item nenhum, não há o que marcar."""
    opcoes = linha["encaixe"]["opcoes"]
    if not opcoes:
        return None
    a_vista = linha["a_vista"] or _por_confirmar(opcoes, linha["texto"])
    primeiro = (a_vista or opcoes)[0]
    return {**linha, "a_vista": a_vista if len(a_vista) > 1 else [], "medida": None, "por_confirmar": [], "marca": "", "sem_ia": sem_ia,
            "encaixe": {**linha["encaixe"], "escolhido": f"{primeiro['tipo']}:{primeiro['codigo']}"}}


def _por_confirmar(opcoes: list[dict], texto: str) -> list[dict]:
    """As opções que ficam à vista quando a escolha do modelo não chega: até três coisas diferentes, com a mais provável na frente."""
    from contato import escolha_do_item  # só aqui: a linha que já tem item escolhido não paga a importação
    return [] if os.environ.get(TRES_OPCOES_A_VISTA) == "nao" else escolha_do_item.diferentes(opcoes, texto) or opcoes[:escolha_do_item.A_VISTA]


def _modelo_ligado() -> bool:
    """Sem o modelo ligado neste lugar, quem escolhe o item é a busca, e não há outra escolha a esperar."""
    from contato import juiz_da_base_de_leitura as juiz
    return bool(os.environ.get(juiz.VARIAVEL_DO_PARAMETRO, ""))


def _a_vista(escolha: dict) -> list[dict]:
    return [] if os.environ.get(TRES_OPCOES_A_VISTA) == "nao" else escolha.get("a_vista") or []


def _medida(escolha: dict) -> dict | None:
    """A pergunta da medida que falta (contato/medida_que_falta.py). A chave que desliga as opções à vista também a desliga."""
    return None if os.environ.get(TRES_OPCOES_A_VISTA) == "nao" else escolha.get("medida")


def _com_as_medidas(opcoes: list[dict], medida: dict | None) -> list[dict]:
    """A lista da linha com os itens da pergunta no fim, porque é dela que o pedido sai."""
    ja = {(o["tipo"], o["codigo"]) for o in opcoes}
    return [*opcoes, *(i for i in (medida or {}).get("itens", []) if (i["tipo"], i["codigo"]) not in ja)]


def _encaixar(fonte: Fonte, usuario_id: int, linhas: list[dict], segredo: str) -> None:
    """Põe em cada linha o item em que o texto dela se encaixa, ou o do nome que ela digitou em Procurar outro, com as alternativas. O item que ela já tinha
    escolhido continua, se está na lista e a lista saiu do mesmo texto, e a escolha de seguir sem item também. A troca que não acha nada deixa o item como estava, e a linha diz isso.
    A linha leva o selo do sistema quando o item é o que ele escolheu para o texto dela. Sem selo, ele é só a sugestão da busca, e a linha leva também as opções para a pessoa confirmar."""
    achados = _procurar(fonte, usuario_id, [l["procura"] or l["busca"] or l["texto"] for l in linhas])
    for l in linhas:
        if l["procura"] and _opcoes(achados[l["procura"]])[0]:
            l["busca"], l["procura"], l["antes"] = l["procura"], "", l["item"]
        elif l["procura"]:
            l["nada"] = l["procura"]
    achados.update(_procurar(fonte, usuario_id, [t for t in (l["busca"] or l["texto"] for l in linhas) if t not in achados]))
    # o item que a linha já tem pode não estar na lista de agora, porque só o modelo o achou ou porque a lista mudou: ele é achado pelo código e continua
    de_fora = {l["n"]: l["item"] for l in linhas if l["aplicada"] == (l["busca"] or l["texto"]) and re.fullmatch(r"(material|servico):\d{1,9}", l["item"])
               and l["item"] not in _opcoes(achados[l["busca"] or l["texto"]])[1]}
    pelo_codigo = _procurar(fonte, usuario_id, [i.partition(":")[2] for i in de_fora.values()]) if de_fora else {}
    for l in linhas:
        texto = l["busca"] or l["texto"]
        opcoes, chaves = _opcoes(achados[texto])
        guardado = de_fora.get(l["n"], "")
        for o, chave in zip(*_opcoes(pelo_codigo[guardado.partition(":")[2]])) if guardado else ():
            if chave == guardado:
                opcoes, chaves = [o, *opcoes], [chave, *chaves]
        fica = l["aplicada"] in ("", texto) and l["item"] in [*chaves, *([visual.SEM_ITEM] if l["aplicada"] else [])]
        l["aplicada"], l["a_vista"], l["medida"] = texto, _a_vista(achados[texto]), _medida(achados[texto])      # do texto que já tem item guardado (contato/item_ja_escolhido.py)
        na_duvida = bool(l["a_vista"] or l["medida"])      # com opções à vista, nenhuma vem escolhida: só fica o item que a pessoa já tinha
        l["item"] = l["item"] if fica else "" if na_duvida else chaves[0] if chaves else visual.SEM_ITEM
        l["encaixe"] = {**achados[texto], "opcoes": opcoes, "escolhido": l["item"]}
        guardada = "a_vista" in achados[texto]      # só a resposta guardada do modelo diz o que fica à vista
        do_sistema = not na_duvida and not l["busca"] and l["item"] == (chaves[0] if chaves else visual.SEM_ITEM) and (
            guardada or l["item"].endswith(f":{texto.strip().lstrip('0')}") or not _modelo_ligado())
        l["marca"] = _selo(segredo, l["texto"], l["item"]) if do_sistema else l.get("marca", "")
        if not _quem_escolheu(segredo, l):
            l["marca"], l["por_confirmar"] = "", [] if l["busca"] else _por_confirmar(opcoes, texto)
            if l.get("mostra") and not fica and len(l["por_confirmar"]) > 1:
                l["item"] = l["encaixe"]["escolhido"] = ""


def _opcoes(encaixe: dict) -> tuple[list[dict], list[str]]:
    """Os itens que a linha do pedido oferece (o encaixado e as alternativas) e a chave de cada um, no formato do campo i_n (tipo:código)."""
    opcoes = _com_as_medidas(([encaixe["item"]] if encaixe["item"] else []) + encaixe["alternativas"], _medida(encaixe))
    return opcoes, [f"{o['tipo']}:{o['codigo']}" for o in opcoes]


def _compras(evento: dict, fonte: Fonte, usuario_id: int | None, sessao: str | None, base: str, segredo: str) -> dict:
    """A página inicial: as compras que a pessoa vê, com as que esperam por ela na frente. Toda compra começa no botão Novo pedido (Decisões 259 e 291)."""
    if usuario_id is None:
        return _para_entrar(evento, base, sessao)
    from contato import tela_da_compra  # só aqui: o resto da tela não paga a importação
    consulta = _consulta(evento)
    p = {k: consulta.get(k, "")[:80] for k in tela_da_compra.FILTROS}
    pedida = {"pagina": _inteiro(consulta.get("pagina", ""), 1), "por": _por_pagina(evento, consulta), "filtro": {k: v for k, v in p.items() if v}}
    if (alto := tela_da_compra.numero_da_compra({"processo": consulta.get("alto", "")})) is not None:      # a compra em que a pessoa estava quando a sessão acabou
        pedida["alto"] = alto
    fonte.adiantar(usuario_id, "compra.listar", {"usuario_id": usuario_id, **pedida})
    cascata = _cascata(fonte, usuario_id, segredo, sessao)
    lista, aberta = fonte.compras(usuario_id, **pedida), None
    if consulta.get("painel") in tela_da_compra.PAINEIS:          # só o endereço de um painel lê uma compra inteira
        aberta = fonte.compra(usuario_id, n) if (n := tela_da_compra.numero_da_compra(consulta)) is not None else None
        if aberta is None:
            return tela_da_compra.nao_achou(sys.modules[__name__], base, cascata)
    return _resposta(200, tela_da_compra.pagina_das_compras(base=base, cascata=cascata, lista=lista, p=p, alto=pedida.get("alto", 0), aberta=aberta, consulta=consulta))


GUARDADA = "tela_guardada"        # o formulário de onde o envio saiu, para o rascunho dele sair do banco (compra.js)
SEM_SAIR = "sem_sair"        # o campo que diz à página que o envio veio do programa dela, que não troca de página (data-ui-envia)
# rota: (o módulo, o tamanho máximo do envio)
PAGINAS_DA_COMPRA = {"/compra": ("tela_da_compra", 400_000), "/documento": ("tela_do_documento", 400_000), "/precos": ("tela_dos_precos", 16_384),
                     "/documento/baixar": ("baixar_documentos", 1_024),
                     "/liberacoes": ("tela_das_liberacoes", 400_000), "/publicar": ("tela_do_publicar", 65_536),
                     "/acessos": ("tela_dos_acessos", 4_096), "/dados-do-teste": ("tela_dos_dados_do_teste", 65_536), "/minha-senha": ("tela_da_minha_senha", 4_096),
                     "/completar": ("tela_do_complemento", 65_536)}


TAMANHO_DO_MAIOR_ENVIO = max(TAMANHO_MAXIMO_DO_CORPO + TAMANHO_DA_LISTA_DAS_COMPRAS, *(tamanho for _, tamanho in PAGINAS_DA_COMPRA.values()))


def _da_compra(rota: str, evento: dict, fonte: Fonte, usuario_id: int | None, sessao: str | None, base: str, metodo: str, segredo: str) -> dict:
    """As páginas de uma compra: a dela, a de cada documento e a dos preços. Todas atendem com a mesma assinatura."""
    sem_sair = _sem_sair(evento)
    if usuario_id is None:
        return _em_json(401, {}) if sem_sair else _para_entrar(evento, base, sessao)
    modulo, tamanho = PAGINAS_DA_COMPRA[rota]
    pagina = importlib.import_module(f"contato.{modulo}")
    campos = _formulario(evento, tamanho) if metodo == "POST" else {}
    if metodo == "POST" and not _token_confere(campos, segredo, sessao):
        return _em_json(403, {"aviso": SEM_SABER if campos.get(REENVIO) else SEM_CONFIRMACAO}) if sem_sair else _envio_recusado(evento, base, _cascata(fonte, usuario_id, segredo, sessao))
    if sem_sair:
        campos[SEM_SAIR] = "1"
    guardada = campos.pop(GUARDADA, "")
    if rota in ("/completar", "/compra") and metodo == "POST":      # a hora da porta da nuvem põe em ordem as gravações do rascunho, e a que ficou na fila não passa por cima da mais nova
        campos["chegou"] = str((evento.get("requestContext") or {}).get("timeEpoch") or int(time.time() * 1000))
    resposta = pagina.atender(sys.modules[__name__], metodo, _consulta(evento), campos, fonte, usuario_id, lambda: _cascata(fonte, usuario_id, segredo, sessao), segredo, base)
    # o envio aceito leva embora o que estava guardado daquele formulário. O recusado, e o que não mudou nada, deixam como está
    if guardada and campos.get("processo", "").isdigit() and (resposta["statusCode"] == 303 and "feito=andou" not in resposta["headers"].get("location", "") or sem_sair and resposta["statusCode"] == 200):
        fonte.guardar_tela(usuario_id, int(campos["processo"]), guardada, [], int(time.time() * 1000))
    return resposta


def _cabecalho(evento: dict, nome: str) -> str:
    cabecalhos = evento.get("headers")
    return next((str(v) for k, v in cabecalhos.items() if str(k).lower() == nome), "") if isinstance(cabecalhos, dict) else ""


def _envio_do_proprio_site(evento: dict) -> bool:
    """O formulário de entrada não tem token, porque a página dele é pública e fica no cache por 5 minutos, e por isso o POST de /entrar confere
    de onde o envio saiu. O navegador diz no Sec-Fetch-Site se o formulário estava no mesmo site ("same-origin") ou se a pessoa digitou o
    endereço ("none"), e qualquer outro valor é um site de fora tentando abrir sessão em nome de alguém. Sem Sec-Fetch-Site (navegador antigo ou
    cliente que não é navegador), Origin "null" é recusado."""
    sec_fetch_site = _cabecalho(evento, "sec-fetch-site").strip().lower()
    if sec_fetch_site:
        return sec_fetch_site in ("same-origin", "none")
    return _cabecalho(evento, "origin").strip().lower() != "null"


def repasse_confere(evento: dict, esperado: str) -> bool:
    """O pedido veio do site, que carrega o segredo do repasse no cabeçalho x-repasse-bring. Sem segredo configurado, nada confere."""
    if len(esperado) < 32:
        return False
    cabecalhos = evento.get("headers")
    recebido = next((str(v) for k, v in cabecalhos.items() if str(k).lower() == CABECALHO_DO_REPASSE), "") if isinstance(cabecalhos, dict) else ""
    return hmac.compare_digest(recebido.encode(), esperado.encode())


def _compras_parecidas(evento: dict, fonte: Fonte, usuario_id: int | None, sessao: str | None, base: str, metodo: str, segredo: str) -> dict:
    """A página em que o servidor escolhe entre 3 compras parecidas (contato/tela_compras_parecidas.py, Decisões 138 e 140 a 145)."""
    if usuario_id is None:
        return _para_entrar(evento, base, sessao)
    from contato import tela_compras_parecidas  # só aqui: o resto da tela não paga a importação
    ler_cascata = lambda: _cascata(fonte, usuario_id, segredo, sessao)
    campos = _formulario(evento, TAMANHO_MAXIMO_DO_CORPO + TAMANHO_DA_LISTA_DAS_COMPRAS) if metodo == "POST" else {}
    if metodo == "POST" and not _token_confere(campos, segredo, sessao):
        return _envio_recusado(evento, base, ler_cascata())
    return tela_compras_parecidas.atender(sys.modules[__name__], metodo, _consulta(evento), campos, fonte, usuario_id, ler_cascata, segredo, base)


TOQUE = {"toque": "compras"}      # o endereço da função põe sempre requestContext e rawPath no evento, e quem chega pela internet nunca monta um assim


def _aprontar_a_copia() -> dict:
    """O que a primeira pessoa pagaria nesta cópia: os módulos que só entram quando a página pede e a chave do modelo que escolhe."""
    from contato import fornecedores_na_tela, tela_compras_parecidas, vetor_de_sentido  # noqa: F401
    from contato import juiz_da_base_de_leitura as juiz
    parametro = os.environ.get(juiz.VARIAVEL_DO_PARAMETRO, "")
    try:
        if parametro:
            juiz.chave_do_parametro(parametro)
    except juiz.ErroDoJuiz as erro:              # a pergunta lê a chave na hora dela, e o motivo fica no registro
        print(para_o_log(f"[tela-do-piloto] toque: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
        return {"sem_chave": True}
    return {}


OPERACOES_DIRETAS = ("base_de_leitura.buscar", "compras_para_escolher.listar")
# Depois de um limite de chamadas (nuvem.LimiteDoModelo), a tela deixa de pedir o vetor por 10 minutos: cada pedido recusado custaria uma
# chamada a mais antes da busca. Nasceu com o HTTP 429 do Titan V2 (cota 0 desde 22/12/2026) e continua valendo para a função do modelo
# aberto (Decisão 118). O relógio é do container, e um container novo tenta de novo na primeira busca.
PAUSA_DO_SENTIDO_DEPOIS_DO_LIMITE_S = 600
_sentido_parado_ate = 0.0
CAMPOS_DO_ENDERECO = ("requestContext", "rawPath", "headers", "body", "routeKey", "version")


def operacao_direta(evento: object) -> str | None:
    """A operação que outra função (ou o Mac, com o perfil que pode invocar) chama pela API da Lambda, nunca pelo endereço público: o
    evento do endereço traz sempre requestContext e rawPath, e um evento com qualquer campo do endereço nunca é operação direta."""
    if not isinstance(evento, dict) or evento.get("op") not in OPERACOES_DIRETAS or set(CAMPOS_DO_ENDERECO) & set(evento):
        return None
    return evento["op"]


LETRAS_NO_SENTIDO = 300                  # quantas letras do pedido entram no cálculo do sentido


def _para_o_sentido(objeto: str) -> str:
    """O começo do pedido, até uma palavra inteira. Em 28/12/2026 o cálculo de um pedido de 1.844 letras levava 2,1 s no ar, e a busca passava de 4,5. O texto inteiro também acha menos: em 60 pedidos
    de 1.900 letras tirados dos documentos, a compra certa ficou entre as 3 primeiras em 28, e com 300 letras em 36. As palavras e o modelo que escolhe continuam lendo o pedido inteiro."""
    texto = " ".join(objeto.split())
    return texto if len(texto) <= LETRAS_NO_SENTIDO else texto[:LETRAS_NO_SENTIDO + 1].rsplit(" ", 1)[0][:LETRAS_NO_SENTIDO]


def vetor_do_pedido(objeto: str, invocar_modelo: Callable[[str, dict], dict] | None = None,
                    relogio: Callable[[], float] = time.monotonic) -> tuple[str | None, dict[str, Any]]:
    """O vetor de sentido do pedido em base64, com o que a chamada gastou, ou None com o erro (a busca sai então só pelas palavras)."""
    global _sentido_parado_ate
    from contato import vetor_de_sentido
    objeto = _para_o_sentido(objeto)
    if relogio() < _sentido_parado_ate:
        return None, {"erro": f"LimiteDoModelo: vetor em pausa depois de um HTTP 429 (mais {round(_sentido_parado_ate - relogio())} s)"}
    inicio = time.perf_counter()
    levou = lambda: {"ms_do_vetor": round((time.perf_counter() - inicio) * 1000, 1)}
    try:
        vetor, gasto = vetor_de_sentido.calcular_um(objeto, invocar_modelo)
        return vetor_de_sentido.para_base64(vetor), {**gasto, **levou()}
    except (vetor_de_sentido.VetorInvalido, nuvem.NuvemErro) as erro:
        if isinstance(erro, nuvem.LimiteDoModelo):
            _sentido_parado_ate = relogio() + PAUSA_DO_SENTIDO_DEPOIS_DO_LIMITE_S
        return None, {"erro": f"{type(erro).__name__}: {para_o_log(erro)[:200]}", **levou()}


def _o_vetor_no_prazo(adiantada: Future) -> tuple[str | None, dict[str, Any]]:
    """O vetor que chegou até PRAZO_DO_VETOR_S, ou nenhum: a busca sai então só pelas palavras."""
    from contato import modelo_em_tres
    try:
        return adiantada.result(timeout=modelo_em_tres.PRAZO_DO_VETOR_S)
    except TimeoutError:
        return None, {"erro": "o vetor passou do prazo da pagina"}


def _aquecer_o_modelo() -> None:
    """Lê a chave e abre as conexões do modelo que escolhe enquanto o vetor e o banco trabalham. É só adiantamento: se falhar, a pergunta faz isso na hora dela."""
    from contato import juiz_da_base_de_leitura as juiz
    parametro = os.environ.get(juiz.VARIAVEL_DO_PARAMETRO, "")
    if parametro and nuvem.na_lambda():
        try:
            juiz.aquecer(parametro)
        except (juiz.ErroDoJuiz, OSError) as erro:
            print(para_o_log(f"[tela-do-piloto] aquecer o modelo: {type(erro).__name__}"), file=sys.stderr, flush=True)


def adiantar_a_busca(objeto: str) -> Future:
    """Começa a calcular o vetor do pedido e volta na hora. O resultado é o de vetor_do_pedido, para o tres_compras deste mesmo objeto."""
    fila = ThreadPoolExecutor(2)
    do_vetor = fila.submit(vetor_do_pedido, objeto)
    fila.submit(_aquecer_o_modelo)
    fila.shutdown(wait=False)
    return do_vetor


def adiantar_os_nomes(objeto: str) -> Callable[..., dict[str, Any] | None] | None:
    """Pergunta ao modelo os nomes da coisa enquanto a busca de Contagem corre, para a busca em outros órgãos sair já com eles (25/12/2026). Volta na hora com uma
    função que diz o que já chegou, ou None, sem esperar. Com `espera`, ela aguarda as respostas. Sem o nome do parâmetro da chave no ambiente, volta None."""
    from contato import juiz_da_base_de_leitura as juiz
    parametro = os.environ.get(juiz.VARIAVEL_DO_PARAMETRO, "")
    if not parametro:
        return None
    fila = ThreadPoolExecutor(juiz.VOTOS_DOS_NOMES)
    chave = fila.submit(juiz.chave_do_parametro, parametro)      # lida uma vez para todas: numa cópia nova da tela, cada leitura tira processador da busca de Contagem
    pedidas = [fila.submit(lambda: juiz.nomes_da_coisa(objeto, chave.result())) for _ in range(juiz.VOTOS_DOS_NOMES)]
    fila.shutdown(wait=False)

    def chegaram(espera: bool = False) -> dict[str, Any] | None:
        prontas = [f for f in pedidas if espera or f.done()]
        respostas = [f.result() for f in prontas if f.exception() is None]
        return juiz.juntar_os_nomes(respostas) if respostas else None
    return chegaram


def julgar_candidatas(objeto: str, candidatas: list[dict]) -> dict:
    """O juiz da página das 3 compras: 3 respostas ao mesmo tempo, e vale a maioria (Decisão 182), com a chave do ambiente. Sem o nome do parâmetro, é como o modelo fora do ar."""
    from contato import juiz_da_base_de_leitura as juiz
    parametro = os.environ.get(juiz.VARIAVEL_DO_PARAMETRO, "")
    if not parametro:
        raise juiz.ErroDoJuiz("sem o parametro da chave no ambiente")
    return juiz.julgar_por_maioria(objeto, candidatas, juiz.chave_do_parametro(parametro))


def perguntar_ao_modelo(perguntas: dict[str, dict[str, str]], falhas: dict[str, dict]) -> dict[str, str]:
    """{nome: a resposta} de cada pergunta ({"sistema", "texto", "modelo"}), feitas ao mesmo tempo. Sem a chave, ou com o modelo fora do ar, a que falhou fica de fora, e a tela segue com
    a sugestão que já tinha. O porquê entra em `falhas`, {nome: {"erro", "espera_s"}}, e a página avisa (tela_do_complemento.aviso_sem_ia). O pensamento fica como o modelo quer, com o esforço que a pergunta diz, ou o médio: o Sonnet 5.6 recusa (400) o pedido que o desliga, e a medida foi feita assim."""
    from contato import juiz_da_base_de_leitura as juiz
    parametro = os.environ.get(juiz.VARIAVEL_DO_PARAMETRO, "")
    try:
        if not parametro:
            raise juiz.ErroDoJuiz("sem o parametro da chave no ambiente")
        chave = juiz.chave_do_parametro(parametro)
    except juiz.ErroDoJuiz as erro:
        falhas.update({nome: {"erro": f"sem a chave: {erro}"[:200], "espera_s": None} for nome in perguntas})
        return {}
    pais = {"inference_geo": juiz.PAIS_DO_MODELO} if hasattr(juiz, "PAIS_DO_MODELO") else {}      # o campo chega com o pacote de segurança

    def uma(nome: str, p: dict[str, str]) -> str:
        pedido = {"model": p["modelo"], "max_tokens": TOKENS_DO_COMPLEMENTO, "system": p["sistema"], "output_config": {"effort": p.get("esforco", "medium")}, **pais,
                  "messages": [{"role": "user", "content": p["texto"]}]}
        inicio = time.monotonic()
        try:
            dado = juiz.chamar(chave, pedido, tempo=TEMPO_DO_COMPLEMENTO_S)
            resposta, uso = juiz._texto_da_resposta(dado), dado.get("usage") or {}
        except juiz.ErroDoJuiz as erro:
            print(para_o_log(f"[tela-do-piloto] complemento sem modelo: {nome}: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
            falhas[nome] = {"erro": para_o_log(erro)[:200], "espera_s": getattr(erro, "espera_s", None)}          # o tempo que a IA pediu. Hoje a chamada não o traz, e a página usa o fixo
            return ""
        print(para_o_log(f"[tela-do-piloto] complemento {nome}: {p['modelo']}, {uso.get('input_tokens', 0)} e {uso.get('output_tokens', 0)} tokens, "
                         f"US$ {custo_da_resposta(p['modelo'], uso):.5f}, {time.monotonic() - inicio:.1f} s"), file=sys.stderr, flush=True)
        return resposta
    with ThreadPoolExecutor(max_workers=max(1, len(perguntas))) as fila:
        ditas = dict(zip(perguntas, fila.map(uma, perguntas, perguntas.values()), strict=True))
    return {nome: dita for nome, dita in ditas.items() if dita}


def custo_da_resposta(modelo: str, uso: dict) -> float:
    """O custo em dólar de uma resposta, pela tabela contato/precos_modelo.json, na primeira faixa de preço do modelo."""
    preco = json.loads((Path(__file__).parent / "precos_modelo.json").read_text(encoding="utf-8"))["modelos"][modelo]["faixas"][0]
    return (uso.get("input_tokens", 0) * preco["entrada"] + uso.get("output_tokens", 0) * preco["saida"]) / 1e6


def dizer_as_relacoes(objeto: str, compras: list[dict]) -> dict:
    """A relação de cada compra de Contagem com o pedido, para a etiqueta do cartão: {"relacao": {chave: igual, parecida ou nenhuma}, "custo_usd", "ms"}. É a pergunta que escolhe as
    3, feita com uma compra por vez (juiz.relacoes), quando a lista já está na tela. Ela sai daqui, e não da função dos outros órgãos, porque aquela tem uma cópia quente só, e a busca de fora precisa dela."""
    from contato import juiz_da_base_de_leitura as juiz
    parametro = os.environ.get(juiz.VARIAVEL_DO_PARAMETRO, "")
    if not parametro:
        raise juiz.ErroDoJuiz("sem o parametro da chave no ambiente")
    return juiz.relacoes(objeto, compras, juiz.chave_do_parametro(parametro), prazo_s=juiz.TEMPO_DA_CHAMADA_S)


def listar_tres(evento: dict, fonte: Fonte) -> dict:
    """A operação direta compras_para_escolher.listar (usuario_id, tipo, objeto e, se quiser, secretaria e forma): as 3 que a página mostraria,
    para a prova e a medida."""
    op, obrigatorios = "compras_para_escolher.listar", {"op", "usuario_id", "tipo", "objeto"}
    if not obrigatorios <= set(evento) <= obrigatorios | {"secretaria", "forma"}:
        return {"ok": False, "op": op, "erro": "EventoInvalido: recebe usuario_id, tipo, objeto e, se quiser, secretaria e forma"}
    try:
        return {"ok": True, "op": op, "resultado": fonte.tres_compras(evento["usuario_id"], evento["tipo"], evento["objeto"],
                                                                      evento.get("secretaria"), evento.get("forma"))}
    except FonteIndisponivel as erro:
        return {"ok": False, "op": op, "erro": para_o_log(erro)[:300]}


def buscar_com_sentido(evento: dict, funcao: str, invocar_banco: Callable[[str, dict], Any] | None = None,
                       invocar_modelo: Callable[[str, dict], dict] | None = None,
                       julgar: Callable[[str, list[dict]], dict] | None = None, parametro_do_juiz: str | None = None,
                       relogio: Callable[[], float] = time.monotonic) -> dict:
    """A busca da base de leitura do redator com o vetor de sentido do pedido (Decisão 91, 22/12/2026). Entrada: os argumentos da
    operação base_de_leitura.buscar da função do banco (usuario_id, tipo, objeto e, se quiser, limite). Processamento: a função do
    modelo aberto (carga-mapa-compras-sentido, Decisão 118) dá o vetor do objeto, e a função do banco recebe o pedido com vetor_do_pedido.
    Se o modelo falhar, a busca sai só pelas palavras e a resposta diz o erro, sem segredo. Saída: a resposta da função do banco, com
    "sentido_do_pedido" no resultado (modelo, o tempo que a função do modelo mediu, o custo estimado em dólar e o tempo de cada etapa, em
    milissegundos, medido aqui).

    O juiz (Decisão 110): com o nome do parâmetro da chave no ambiente (CONTATO_TELA_PARAMETRO_DO_JUIZ) e sem "juiz": false no evento,
    a primeira chamada ao banco pede também as candidatas do juiz. O juiz lê as candidatas e escolhe. Quando a escolha dele é a mesma da
    busca pelas palavras (a mesma primeira compra parecida, ou nenhuma), a resposta fica como veio. Quando é outra, a tela chama o banco
    de novo com escolha_do_juiz, e a resposta passa a ser essa. Se o juiz falhar (chave, erro, tempo, recusa), a resposta é a das palavras
    e "juiz" diz o erro. Em "juiz" vão as candidatas, a escolha, a frase do modelo, os tokens, o custo e o tempo."""
    from contato import juiz_da_base_de_leitura as juiz  # só aqui: o resto da tela nunca paga a importação
    from contato import vetor_de_sentido
    inicio = time.perf_counter()
    argumentos = {k: v for k, v in evento.items() if k not in ("op", "juiz")}
    parametro = parametro_do_juiz if parametro_do_juiz is not None else os.environ.get(juiz.VARIAVEL_DO_PARAMETRO, "")
    com_juiz = evento.get("juiz") is not False and bool(parametro or julgar)
    objeto = argumentos.get("objeto")
    medida: dict[str, Any] = {"modelo": vetor_de_sentido.MODELO}
    if isinstance(objeto, str) and objeto.strip() and "vetor_do_pedido" not in argumentos:
        vetor, gasto = vetor_do_pedido(objeto, invocar_modelo, relogio)
        medida.update(gasto)
        if vetor is not None:
            argumentos["vetor_do_pedido"] = vetor
    t_vetor = time.perf_counter()
    banco = invocar_banco or nuvem.invocar
    try:
        resposta = banco(funcao, {"op": "base_de_leitura.buscar", **argumentos, **({"candidatas_do_juiz": True} if com_juiz else {})})
    except nuvem.NuvemErro as erro:
        return {"ok": False, "op": "base_de_leitura.buscar", "erro": f"NuvemErro: {para_o_log(erro)[:300]}"}
    fim = time.perf_counter()
    if not (isinstance(resposta, dict) and resposta.get("ok") is True and isinstance(resposta.get("resultado"), dict)):
        return resposta
    medida.update({"ms_do_vetor": round((t_vetor - inicio) * 1000, 1), "ms_da_funcao_do_banco": round((fim - t_vetor) * 1000, 1),
                   "ms_total": round((fim - inicio) * 1000, 1)})
    resposta["resultado"]["sentido_do_pedido"] = medida
    if not com_juiz:
        return resposta
    return _com_juiz(resposta, argumentos, funcao, banco, julgar, parametro, inicio)


def _com_juiz(resposta: dict, argumentos: dict, funcao: str, banco: Callable[[str, dict], Any],
              julgar: Callable[[str, list[dict]], dict] | None, parametro: str, inicio: float) -> dict:
    """O segundo passo da busca (Decisão 110): o juiz escolhe entre as candidatas, e a escolha que difere da busca pelas palavras vai ao
    banco numa segunda chamada. Qualquer falha devolve a resposta das palavras, com o erro em "juiz"."""
    from contato import juiz_da_base_de_leitura as juiz
    resultado = resposta["resultado"]
    bloco = resultado.get("juiz") if isinstance(resultado.get("juiz"), dict) else {}
    candidatas = bloco.get("candidatas") or []
    info: dict[str, Any] = {"modelo": juiz.MODELO, "decidiu": False}
    try:
        if julgar is not None:
            decisao = julgar(argumentos["objeto"], candidatas)
        else:
            decisao = juiz.julgar(argumentos["objeto"], candidatas, juiz.chave_do_parametro(parametro))
    except juiz.ErroDoJuiz as erro:
        resultado["juiz"] = {**bloco, **info, "erro": f"ErroDoJuiz: {para_o_log(erro)[:200]}",
                             "ms_total_da_tela": round((time.perf_counter() - inicio) * 1000, 1)}
        return resposta
    info.update(decisao)
    escolha = decisao["escolha"]
    # a compra escolhida, e não só a linha: as chaves de todas as linhas dela (a republicação no portal é outra linha, regra 10)
    info["linhas_da_escolha"] = next((c.get("linhas_da_mesma_compra") or [escolha] for c in candidatas if c.get("chave_compra") == escolha),
                                     [escolha] if escolha else [])
    sem_juiz = {"contagem_tem_compra_parecida": resultado.get("sinal", {}).get("contagem_tem_compra_parecida"),
                "primeira_parecida": bloco.get("primeira_parecida_sem_juiz")}
    if escolha == bloco.get("primeira_parecida_sem_juiz"):
        if isinstance(resultado.get("sinal"), dict):
            resultado["sinal"]["escolha_do_juiz"] = escolha or juiz.NENHUMA
        resultado["juiz"] = {**bloco, **info, "decidiu": True, "segunda_chamada": False, "sem_juiz": sem_juiz,
                             "ms_total_da_tela": round((time.perf_counter() - inicio) * 1000, 1)}
        return resposta
    t_segunda = time.perf_counter()
    try:
        segunda = banco(funcao, {"op": "base_de_leitura.buscar", **argumentos, "escolha_do_juiz": escolha or juiz.NENHUMA})
    except nuvem.NuvemErro as erro:
        segunda = {"ok": False, "erro": f"NuvemErro: {para_o_log(erro)[:200]}"}
    if not (isinstance(segunda, dict) and segunda.get("ok") is True and isinstance(segunda.get("resultado"), dict)):
        erro = segunda.get("erro") if isinstance(segunda, dict) else type(segunda).__name__
        resultado["juiz"] = {**bloco, **info, "erro": f"segunda chamada ao banco: {para_o_log(erro)[:200]}",
                             "ms_total_da_tela": round((time.perf_counter() - inicio) * 1000, 1)}
        return resposta
    fim = time.perf_counter()
    segunda["resultado"]["sentido_do_pedido"] = resultado["sentido_do_pedido"]
    segunda["resultado"]["juiz"] = {**bloco, **info, "decidiu": True, "segunda_chamada": True, "sem_juiz": sem_juiz,
                                    "ms_da_segunda_chamada": round((fim - t_segunda) * 1000, 1),
                                    "ms_total_da_tela": round((fim - inicio) * 1000, 1)}
    return segunda


VOLTA_DO_ENVIO = {"/pedido": "/compras", "/entrar": "/entrar", "/sair": "/entrar"}    # os outros envios voltam para a própria página


REENVIO, REENVIOS = "reenvio", 3      # quantas vezes a página manda sozinha o envio que caiu com vaga no banco. Sem vaga ela espera o tempo que for: nada rodou
MAIOR_ENVIO_GUARDADO = 1_000_000      # caracteres. O maior formulário das telas tem 400 mil, e a resposta da função da tela tem teto de 6 MB


def _para_mandar_de_novo(evento: dict, rota: str, cheio: bool) -> list[tuple[str, str]] | None:
    """Os campos do envio que caiu, para a página os guardar e mandar de novo. Nada, quando ela não pode mandar: sem o número o banco não reconhece o envio repetido, e a
    senha e o arquivo não voltam em página nenhuma. Os formulários com senha e com arquivo não saem da página (data-ui-envia), e lá o que a pessoa escreveu continua."""
    if _cabecalho(evento, "content-type").lower().startswith("multipart/"):
        return None
    campos = _formulario(evento, MAIOR_ENVIO_GUARDADO)
    vezes = _inteiro(campos.get(REENVIO, ""), 0) + (not cheio)
    if not campos.get("pagina" if rota == "/pedido" else "ui_envio") or any(nome.startswith("senha") for nome in campos) or vezes > REENVIOS:
        return None
    return [par for par in campos.items() if par[0] != REENVIO] + [(REENVIO, str(vezes))]


def resposta_da_queda(evento: dict, base: str, cheio: bool = False) -> dict:
    """O que a pessoa recebe quando o banco não respondeu. A leitura volta sozinha. O envio fica guardado na página, e ela o manda de novo sozinha."""
    if _sem_sair(evento):
        ainda = cheio or _inteiro(_formulario(evento).get(REENVIO, ""), 0) < REENVIOS
        return _em_json(503, {"aviso": visual.SAI_SOZINHO if ainda else visual.NAO_CONFIRMOU})
    return _resposta(503, visual.pagina_que_volta(base, *_para_onde_volta(evento, base, cheio)))


def _para_onde_volta(evento: dict, base: str, cheio: bool = False) -> tuple[str, str | None, dict | None]:
    """(o endereço que a página abre quando o sistema voltar, o que ela pergunta enquanto espera, o envio que caiu). A leitura volta para o mesmo endereço. O envio sai de
    novo com os mesmos campos e o mesmo número. Quando a página não pode mandar de novo, ela abre o que ficou gravado. A página de entrada abre sem banco, e por isso
    quem estava entrando ou saindo pergunta por /no-ar."""
    metodo = _metodo(evento)
    rota = "/" + re.sub(r"[^!-~]", "", str(evento.get("rawPath") or "/")).removeprefix(base).strip("/")
    if metodo == "GET":
        consulta = re.sub(r"[^!-~]", "", str(evento.get("rawQueryString") or ""))      # vai a um cabeçalho: só caractere visível
        # a página que volta pergunta por este endereço de 3 em 3 segundos, e com lista=1 cada pergunta seria uma busca inteira
        consulta = "&".join(campo for campo in consulta.split("&") if campo != "lista=1")
        return f"{base}{rota}{'?' + consulta if consulta else ''}", None, None
    destino = VOLTA_DO_ENVIO.get(rota, rota)
    if rota == "/compras-parecidas" or rota in PAGINAS_DA_COMPRA:
        campos = _formulario(evento, PAGINAS_DA_COMPRA.get(rota, ("", TAMANHO_MAXIMO_DO_CORPO))[1])
        guardados = {k: campos[k] for k in ("processo", "tipo", "forma", "de") if re.fullmatch(r"[a-z0-9_]{1,40}", campos.get(k, ""))}
        destino += "?" + urlencode(guardados) if guardados else ""
    if rota in ("/entrar", "/sair"):
        if rota == "/entrar" and (volta := _pagina_de_volta(_formulario(evento).get("volta", ""), base)):      # quem entra pelo link de uma compra não o perde na espera
            destino += "?" + urlencode({"volta": volta})
        return base + destino, f"{base}/no-ar", None
    guardados = _para_mandar_de_novo(evento, rota, cheio)
    return base + destino, f"{base}/no-ar" if guardados else None, {"para": base + rota, "campos": guardados}


def _anotar_a_lenta(evento: object, base: str, segundos: float) -> None:
    """A página que passa do limite vira uma linha no registro, e dela sai o e-mail (contato/aviso_de_lentidao.py)."""
    if segundos <= aviso_de_lentidao.LIMITE_S or not isinstance(evento, dict):
        return
    try:
        # o que a página busca sozinha, com o resto já aberto: os contratos em outros órgãos, a escrita que anda, o preparo dos preços e os que chegaram
        por_tras = {"pedaco", "prepara", "chegaram"}.intersection(_consulta(evento))
        acao = "outros_orgaos" if por_tras else _formulario(evento).get("acao", "")
    except Exception:  # noqa: BLE001 - o pedido que não se lê não esconde a demora
        acao = ""
    aviso_de_lentidao.anotar("/" + str(evento.get("rawPath") or "/").removeprefix(base).strip("/"), acao, segundos)


def handler(evento: object, contexto: object = None) -> dict:
    """O pedido e, no fim dele, o custo do que ele perguntou ao modelo, numa ida só ao banco e sem esperar a gravação."""
    from carga_mapa import rodada as das_perguntas
    das_perguntas.atende_agora(*de_quem_e_o_custo(evento))
    try:
        return _atender(evento)
    finally:
        das_perguntas.atende_agora()
        rodada, funcao = sys.modules.get("carga_mapa.rodada"), os.environ.get(VARIAVEL_FUNCAO, "")       # sem o módulo na memória, nada foi perguntado
        if rodada is not None and funcao:
            rodada.gravar_chamadas(lambda chamadas: nuvem.disparar(funcao, chamadas), *de_quem_e_o_custo(evento))


PASSO_DO_CUSTO = {"/pedido": "novo_pedido", "/precos": "pesquisa_de_precos"}       # a pergunta que nasce em outra página é da escolha das compras parecidas


def de_quem_e_o_custo(evento: object) -> tuple[str, str | None]:
    """(a parte do sistema que perguntou, a compra), pelo endereço da página. É o que a tela Custo de IA mostra em Passo e em Documento."""
    dado = evento if isinstance(evento, dict) else {}
    compra = re.search(r"(?:^|&)processo=(\d{1,12})(?:&|$)", str(dado.get("rawQueryString") or ""))
    rota = str(dado.get("rawPath") or "").removeprefix(os.environ.get(VARIAVEL_BASE, BASE_PADRAO)).rstrip("/")
    return PASSO_DO_CUSTO.get(rota, "compras_parecidas"), f"Compra {compra[1]}" if compra else None


def _atender(evento: object) -> dict:
    nuvem.esperar_vaga_ate(None)        # o prazo da página anterior desta cópia não vale para este pedido
    if toque.e_toque(evento, TOQUE):  # nada de cookie, de repasse, de banco ou de gravação. O que segura (contato/copias_do_sentido.py) também apronta a cópia
        return toque.segurar(evento, _aprontar_a_copia) if "segura_ms" in evento else {"toque": "ok"}
    op = operacao_direta(evento)
    if op is not None:  # chamada da nuvem pela API da Lambda, com a permissão do IAM: nada de cookie nem de repasse
        funcao = os.environ.get(VARIAVEL_FUNCAO, "")
        if not funcao:
            return {"ok": False, "op": op, "erro": "configuracao incompleta"}
        return listar_tres(evento, _fonte_do_container(funcao)) if op == "compras_para_escolher.listar" else buscar_com_sentido(evento, funcao)
    base = os.environ.get(VARIAVEL_BASE, BASE_PADRAO)
    segredo = os.environ.get(VARIAVEL_SEGREDO, "")
    funcao = os.environ.get(VARIAVEL_FUNCAO, "")
    if len(segredo) < 32 or not funcao:
        print("[tela-do-piloto] configuracao incompleta", file=sys.stderr, flush=True)
        # sem configuração nem o tela.js abre, então quem recarrega a página é o cabeçalho
        destino = _para_onde_volta(evento if isinstance(evento, dict) else {}, base)[0]
        return _resposta(503, visual.pagina_que_volta(base, destino, fora=True), extra={"refresh": f"10;url={destino}"})
    # O endereço da função abre sem login da AWS. Quem não vem pelo site (sem o cabeçalho combinado) leva 403 antes de qualquer outra coisa.
    if not repasse_confere(evento if isinstance(evento, dict) else {}, os.environ.get(VARIAVEL_REPASSE, "")):
        print("[tela-do-piloto] pedido sem o cabecalho do repasse", file=sys.stderr, flush=True)
        return {"statusCode": 403, "headers": {"content-type": "text/plain; charset=utf-8", "cache-control": "no-store"}, "body": "Acesso negado."}
    inicio = time.monotonic()
    nuvem.esperar_vaga_ate(inicio + PRAZO_DA_FILA_S)
    try:
        return tratar(evento if isinstance(evento, dict) else {}, _fonte_do_container(funcao), segredo, base)
    except FonteIndisponivel as erro:
        print(para_o_log(f"[tela-do-piloto] {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
        return resposta_da_queda(evento, base, isinstance(erro, SemVaga))
    finally:                                     # a página de espera também conta: quem esperou por ela foi a pessoa
        _anotar_a_lenta(evento, base, time.monotonic() - inicio)
