"""A página das compras parecidas: o servidor vê 3, abre cada uma e escolhe com qual seguir (itens 0.1.4 e 0.1.13, 23/12/2026).

Para que serve: escolher a compra que o redator vai usar de modelo. Ramon, 23/12/2026: "o sistema mostra as compras mais parecidas são para
usar de base, e aí mostra, por exemplo, top 3, e ele clica em uma, vê se quer, aceita continuar ou retorna." O caminho é o C do desenho
estrategia/escritorio_2026-10/dados/desenho_tres_compras_para_o_servidor_2026-12-23.txt (Decisão 140), com as regras da Decisão 141.
O que consome: as operações compras_para_escolher.* da função do banco (contato/compras_para_escolher.py), o vetor de sentido e o juiz que a
busca da base de leitura já usa, e a operação edital_de_fora.sugerir da função carga-mapa-compras-edital-de-fora.
Quem usa: a tela do piloto (contato/tela_do_piloto.py), nas rotas /compras-parecidas e, sem o endereço, na operação direta
compras_para_escolher.listar, para a prova e a medida.
Como se prova: tests/test_compras_para_escolher.py.

Entrada: o processo, o documento da vez e o texto do pedido, que a pessoa pode trocar.
O que acontece:
1- O banco dá as 20 compras de Contagem mais perto do pedido e, depois delas, as que têm o nome da coisa, já sem as formas que não servem (Decisão 188). Na busca curta, de até 4 palavras, são no
   máximo 14, antes as que têm o nome. O modelo barato lê a lista em duas perguntas ao mesmo tempo: uma aponta a mais próxima e diz se ela é a mesma coisa ou só parecida, 3 vezes (Decisões 182 e 191), e a
   outra diz todas as iguais e as parecidas. Na busca curta ele diz também a relação de cada uma das primeiras com o pedido. Aparece a compra em que as respostas concordam (_Concordancia,
   28/12/2026), com a apontada na frente, e ela só vem selecionada quando é a mesma coisa. A só parecida vem com o aviso de que não há uma igual (Decisão 179). Num pedido comprido, as
   mais perto completam as 3, com as da mesma secretaria na frente (Decisão 145), e a primeira parte da lista não usa os outros nomes da coisa. Na busca curta nada completa: a lista pode ter menos de 3.
2- Quando nenhuma compra de Contagem serve, a página diz que não encontrou compra parecida em Contagem. Aí, ou com só parecida, ela diz que está procurando em outros órgãos e faz
   essa busca sem segurar a página (Decisão 142). No pedido comprido as mais próximas de Contagem ficam embaixo, para quem discordar do modelo. Se o modelo
   também recusa as de fora, elas aparecem com o aviso de que são só as mais próximas (Decisão 147). Quando a busca de fora volta, a página
   manda baixar o texto delas, para o redator não esperar a escolha (Decisão 149, forma A).
3- Quando Contagem tem compra parecida mas nenhuma das 3 tem o documento da vez, ou a selecionada ou a escolhida não tem, a página avisa e
   oferece a mesma busca logo abaixo do aviso, antes dos cartões (Decisão 16, 19/12/2026: "Decisão 16: busca fora."). A escolha de fora vale então só para esse documento, e a de Contagem segue valendo.
4- Na etapa do edital, a página pergunta a forma da compra nova, porque o aviso de dispensa não serve para licitação (Decisão 143,
   contato/formas_do_documento.py) e o processo não guarda a forma. Sem resposta, nada sai, e o cartão mostra a forma de cada compra.
5- A escolha vai ao banco assinada: a lista mostrada volta no formulário com uma assinatura, e chave fora dela é recusada.
   Quem já escolheu vê marcada só a escolha dele, ou nenhuma se ela não está ali, e o alto da lista diz qual é a escolha atual. A assinatura leva a
   que veio marcada: Continuar sem mexer deixa a escolha gravada como está, também na página velha, e o clique em outra sempre grava.
6- Do clique até a lista são no máximo 7 segundos (31/12/2026), e a frase da espera muda com o tempo. Quando a busca não termina em PRAZO_DA_BUSCA_S, sai a lista da busca de antes, a das
   compras mais perto do pedido (_as_mais_perto), sem aviso, e a página não a troca depois. O tempo do banco fora do ar é outro: aí não há lista nenhuma, e o tela.js insiste até 20 segundos. Nada na página pede
   para tentar de novo ("Um aviso de tente novamente é inaceitável"): o sistema insiste sozinho, e só depois de 40 segundos a página diz no próprio lugar o
   que houve e o que ficou guardado (27/12/2026). Por isso a página abre na hora, com a mensagem de espera e o carregamento, e o
   tela.js pede a lista e a põe no lugar. Aos 12 segundos ele pede também só pelas palavras, sem largar a busca completa, e mostra essa resposta
   aos 20 se a completa não vier. Se nada volta, a lista que estava na tela continua, com a frase que diz a que pedido ela responde e sem
   compra selecionada. Sem JavaScript, a página abre com um botão que faz a mesma busca. A espera da busca em outros órgãos também muda de frase
   aos 5, 10 e 15 segundos (FRASES_DA_ESPERA_DE_FORA).
7- Trocar relê as compras que estavam na tela na hora da escolha, sem busca e sem modelo, e a que o servidor escolheu vem marcada. Só Procurar de novo busca outra vez. Quando a mesma
   lista não pode ser repetida (a escolha é de outro órgão, ou uma das compras saiu da base) ou a leitura passa de PRAZO_DA_TROCA_S, a página busca como na primeira vez.
8- O que não depende um do outro corre junto (24/12/2026), e a lista é a mesma de quando corria em fila. O vetor do pedido sai antes de a página ler o
   processo. Enquanto ele é calculado, o banco prepara a parte da busca pelas palavras e deixa os vetores das compras na memória. Quando ele chega, o banco
   compara com o vetor de cada compra. Enquanto o modelo escolhe, o banco monta os cartões. As chamadas ao banco vão uma por vez,
   porque o usuário dele tem teto de conexões.
9- A busca começa no clique em Compras parecidas, na página dos processos (24/12/2026). O tela.js mostra a frase da espera no lugar da tabela na mesma hora e
   pede esta página com lista=1, que já volta com a lista, num pedido só. Antes eram dois, um para a página abrir e outro para a lista, e o primeiro
   custava de 0,3 a 0,7 s a cada pessoa. A busca que falha, ou que passa de PRAZO_DO_CLIQUE_S, não segura a página: ela abre com a espera, como quando o
   endereço chega sem lista=1, e o tela.js pede a lista descontando os segundos que já passaram.
10- Cada cartão de outro órgão diz em palavras o que a compra é: a mesma coisa que o pedido, parecida ou sem relação com ele (25/12/2026, DA_RELACAO).
11- Os cartões de fora aparecem assim que a busca responde, na ordem final, no lugar que a espera já guardava para eles (25/12/2026). Dali em diante nenhum muda de
   lugar. O sistema abre os documentos depois, uma compra de cada vez, e o tela.js pergunta o que já se sabe (acao=conferir) e troca a etiqueta de cada cartão: tem o
   documento, não tem ou ainda está vendo. Só a que é a mesma coisa que o pedido ou parecida diz que o documento serve de modelo. Se nenhum dos 3 que são a mesma coisa que o
   pedido tem e outra compra tem, a frase logo abaixo deles diz, com o botão que a põe na lista. A página da escolha feita também diz se o documento da compra de fora não chegou.
   Nenhuma de fora vem selecionada, porque a que vinha terminava sem o documento em 13 de 29 pedidos. Assim que a função diz que a escolha está decidida, porque nenhuma que vem
   antes pode ter o documento, e a pessoa ainda não escolheu, o tela.js seleciona essa, sem esperar as outras (26/12/2026). Dali em diante só o clique a troca. Sem compra
   selecionada, o botão de continuar diz para escolher uma. A escolha da pessoa vale sempre, também a que ela já tinha feito antes.
   Quando nenhuma de fora serve, a frase diz isso, com o botão de seguir sem modelo ao lado. Se uma de Contagem tem o documento e serve, a frase aponta para ela.
12- A busca de fora procura também pelos nomes da coisa, que o modelo diz numa pergunta curta. Ela corre junto da busca de Contagem, e a página já chega com eles
   (_Pagina.nomes), para a busca de fora não esperar 1 segundo a mais (Decisão 238). Onde não houve busca de Contagem, como no Trocar, o tela.js pede os nomes assim que
   a página abre (acao=nomes), antes de a pessoa apertar o botão.
13- Cada cartão de Contagem também diz se é a mesma coisa que o pedido, parecido ou sem relação (26/12/2026), menos quando a busca disse que nenhuma de Contagem serve, porque o
   alto da página já diz isso. O que a busca já disse vem com o cartão (_ja_ditas), e das outras o
   tela.js pergunta (acao=relacoes) quando a lista já está na tela e não há busca de fora no caminho. A pergunta que escolhe as 3 não muda. A etiqueta entra num lugar já guardado
   do cartão: nada anda, nada muda de seleção, nenhuma compra some, e sem resposta o cartão fica como sempre foi.
Saída: a página, o pedaço dela com as 3 de Contagem, o pedaço com as 3 de outros órgãos ou, no acao=conferir, no acao=nomes e no acao=relacoes, um JSON.
"""
from __future__ import annotations

import base64
import binascii
import functools
import hmac
import json
import os
import re
import sys
import time
import zlib
from collections import Counter
from collections.abc import Callable, Collection, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import Any

from contato import etapas_da_compra, formas_do_documento, nuvem, palavra_certa
from contato import tela_visual as visual
from contato.nomes_da_coisa import ITENS, ORDEM as DO_NOME, PALAVRA, PARTE, PERTO, TRECHO, busca_curta as _busca_curta
from contato.tela_visual import _e, icone
from contato.cpf_no_texto import sem_cpf
from contato.mesmas_palavras import para_o_modelo
from contato.porta_do_cpf import corta_sem_cpf, para_o_log, ponta_do_corte, texto_sem_cpf

ROTA = "/compras-parecidas"
VARIAVEL_FUNCAO_DE_FORA = "CONTATO_TELA_FUNCAO_EDITAL_DE_FORA"   # vazia: a busca em outros órgãos ainda não está ligada, e a página não a oferece
OP_DE_FORA = "edital_de_fora.sugerir"
OP_ADIANTAR = "edital_de_fora.adiantar"
OP_CONFERIDAS = "edital_de_fora.conferidas"
# a função dos outros órgãos recebe uma modalidade: qualquer uma das licitações dá no mesmo, porque elas servem entre si (Decisão 143)
FORMA_PARA_A_BUSCA_DE_FORA = {"licitacao": "pregao_eletronico", "dispensa": "dispensa", "credenciamento": "credenciamento"}
TEMPO_DA_BUSCA_DE_FORA_S = 19.5          # os 20 s de espera (Ramon, 23/12/2026) menos meio segundo
TEMPO_DA_CONFERENCIA_S = 5.0             # o que já se sabe dos documentos de fora: uma leitura do depósito, que o tela.js repete a cada 3 s sem segurar nada
QUANTAS = 3
LETRAS_SEM_CORTE = 4200                  # a lista da busca curta inteira: base_de_leitura.LETRAS_DA_LISTA_CURTA
RELACOES_DE_PERTO = 2                    # e, quando nenhuma da lista tem o nome inteiro, a relação das primeiras que só estão perto do pedido
RELACOES_DA_LISTA, RELACOES_DO_NOME = 6, 4   # na busca curta, de quantas das primeiras da lista, e das primeiras que têm o nome da coisa, o modelo diz a relação com o pedido
PRAZO_DA_LISTA_S = 2.6                   # os 3 s de espera menos a rede e a página: daí em diante a lista sai com o que o modelo já disse, se há compra com o nome no título ou nos itens
QUANTAS_DE_RESERVA = 12                  # as de fora que o sistema abre quando nenhuma das 3 tem o documento, como em contato/entrega_do_edital_de_fora.py
ESPERA_DA_PRIMEIRA_S = 1.5               # na busca curta com uma compra que tem o que a pessoa digitou, desde o clique: se até aqui nenhuma delas tem lugar certo, a lista com os outros nomes vai ao modelo também
PRAZO_DAS_DUAS_S = 2.85                  # com as duas listas no modelo: daí em diante sai o que a primeira aprovou, ou a frase de que falta o resto. Eram 3,5 s sem nenhuma aprovada até 31/12/2026, e a página passava dos 3
TETO_DA_BUSCA_USD = 0.0095               # a régua do Ramon é até 1 centavo de dólar por busca. A segunda lista é cortada para as duas caberem aqui (_Gasto)
PRAZO_DA_BUSCA_S = 6.2                   # do clique até a lista são no máximo 7 s (31/12/2026), e sobra 0,8 s para a rede e a página. Passando disso, sai a lista de _as_mais_perto, sem aviso. Eram 19,5 s
RESERVA_DAS_MAIS_PERTO_S = 2.2           # quanto antes do prazo a lista de _as_mais_perto começa a ser feita: uma ida ao banco e uma pergunta ao modelo
TEMPO_DO_BANCO_S = 1.5                   # nela, o vetor que não chegou até aqui antes do prazo fica de fora, e a busca é só pelas palavras
PRAZO_SO_PALAVRAS_S = 5.0                # o pedido só pelas palavras sai aos 12 s da espera: sobram 3 s para o site e a rede antes dos 20 s
PRAZO_DA_TROCA_S = 3.0                   # o Trocar relê as compras antes de a página abrir. Passando disso, ela abre com a espera e a busca
PRAZO_DO_CLIQUE_S = 5.0                  # quanto o clique espera a página já com a lista. Em 192 buscas de 24/12/2026, 1,7 s na mediana e 2,3 s em 95% delas
PRAZO_MINIMO_DO_MODELO_S = 1.0
TEMPO_DA_PERGUNTA_S = 1.2                # o que o modelo leva no meio das vezes para dizer a relação de uma compra. Com menos que isso até o prazo, a pergunta fica para o resto da lista
PRAZO_DO_PREPARO_S = 8.0                 # a conexão do banco espera até 6 s quando o teto dele está cheio. Passando disso, a busca faz tudo numa chamada só
# As frases da espera: de quantos segundos em diante, e o texto. A primeira é a da Decisão 189. As duas buscas começam por UM_MOMENTO, e nenhuma escreve o começo por conta própria
UM_MOMENTO = "Um momento, estamos procurando compras parecidas"
FRASES_DA_ESPERA = (
    (0, f"{UM_MOMENTO}. Isso pode levar alguns segundos."),
    (5, "Esta busca está levando mais tempo que o normal. Continuamos procurando."),
    (10, "Ainda procurando as compras mais parecidas com o seu pedido."),
    (15, "Só mais alguns segundos."),
)
TAMANHO_DO_OBJETO = 300                  # do objeto de cada compra de fora, na conferência do documento dela
TAMANHO_DO_TEXTO = 2000                  # o que a função do banco aceita (compras_para_escolher.TAMANHO_DO_TEXTO) e o modelo do sentido lê. Cabe no formulário desta página mesmo todo acentuado
TIPOS = {"estudo_tecnico": "Estudo técnico", "termo_de_referencia": "Termo de referência", "edital": "Edital"}
ETIQUETA_DO_PORTAL = re.compile(r"^\s*\[[^\]]*\]\s*-?\s*")
CHAVE_DA_COMPRA = re.compile(r"^(\d{14})-1-(\d{1,6})/(\d{4})$")
REGISTRO_DE_PRECOS = "_registro_de_precos"
NOME_DA_FORMA = {"leilao_eletronico": "Leilão eletrônico", "dialogo_competitivo": "Diálogo competitivo", "concurso": "Concurso",
                 "concorrencia_eletronica": "Concorrência eletrônica", "concorrencia_presencial": "Concorrência presencial",
                 "pregao_eletronico": "Pregão eletrônico", "pregao_presencial": "Pregão presencial", "dispensa": "Dispensa",
                 "inexigibilidade": "Inexigibilidade", "manifestacao_de_interesse": "Manifestação de interesse",
                 "pre_qualificacao": "Pré-qualificação", "credenciamento": "Credenciamento", "leilao_presencial": "Leilão presencial"}


# ---------- a lista das 3 ----------

def _uma(c: dict[str, Any]) -> str:
    """A compra, em qualquer das publicações dela: o cartão pode ser o de outra publicação, a que tem o documento da vez."""
    return min(c["linhas_da_mesma_compra"])


def _as_da_relacao(candidatas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """De quais o modelo diz a relação, na ordem em que as perguntas valem: das que têm o nome da coisa, as que estão entre as primeiras da lista e as primeiras pelo nome, antes as que têm o que a pessoa digitou. A que só está
    perto do pedido quase nunca é perguntada: com todas elas, a busca de 28/12/2026 chegava a custar 1,27 centavo de dólar, e o teto é 1. Ela aparece quando a maioria a chama de igual."""
    do_nome = sorted((c for c in candidatas if c.get("bate_por", PALAVRA) != PERTO), key=lambda c: (not c.get("digitada", True), DO_NOME.index(c.get("bate_por", PALAVRA))))
    quais = {_uma(c) for c in [*(c for c in candidatas[:RELACOES_DA_LISTA] if c in do_nome), *do_nome[:RELACOES_DO_NOME]]}
    # sem nenhuma com o nome inteiro, a que serve costuma ser das primeiras, e sem a relação a regra barrava a que o modelo apontou: em 60 buscas de 28/12/2026, isso trouxe uma certa e nenhuma errada
    perto = [] if any(c.get("bate_por", PALAVRA) not in (TRECHO, PARTE, PERTO) for c in candidatas) else [c for c in candidatas if c.get("bate_por") == PERTO][:RELACOES_DE_PERTO]
    return [*(c for c in do_nome if _uma(c) in quais), *perto]


class _Concordancia:
    """Quais compras aparecem, pelo que as respostas do modelo dizem juntas (28/12/2026). `aponta` é a resposta da pergunta que aponta a mais próxima, `todas` a da que lista as iguais e as parecidas, e
    `relacoes` a da que olha uma compra por vez, que só a busca curta faz.
    Num pedido comprido aparece a que a maioria chama de igual, e a apontada que a maioria põe ao menos entre as parecidas.
    Na busca curta, a compra que tem o nome da coisa aparece quando todas a chamam de igual, ou quando a relação diz que ela serve. A que tem só parte do nome precisa também da maioria.
    A que só tem as palavras do nome num pedaço de documento precisa das duas coisas: todas a chamam de igual, e a relação não diz que não. Em 60 buscas de 31/12/2026, bastando uma, 83% das mostradas
    serviam, e com as duas, 91%.
    A que está na lista só por ser das mais perto do pedido precisa ser apontada, com a maioria ou a relação a favor, e a relação não pode dizer que não.
    Sem a resposta de `todas`, vale a apontada, e na busca curta também a que tem o nome e a relação diz que serve. Sem resposta nenhuma sobre ela, a que tem o nome inteiro no título."""

    def __init__(self, candidatas: list[dict[str, Any]], curta: bool, aponta: dict[str, Any], todas: dict[str, Any], relacoes: _Relacoes):
        from contato import juiz_da_base_de_leitura as juiz
        da = {k: _uma(c) for c in candidatas for k in c["linhas_da_mesma_compra"]}
        conta = lambda chaves: Counter(da[k] for k in chaves if k in da)  # noqa: E731
        self.curta, self.relacoes, self.serve, self.igual, self.nenhuma = curta, relacoes, (juiz.IGUAL, juiz.PARECIDA), juiz.IGUAL, juiz.NENHUMA
        self.maioria, self.quantas = juiz.BASTAM // 2 + 1, juiz.BASTAM
        self.lugar = {_uma(c): n for n, c in enumerate(candidatas)}
        self.apontada, self.apontada_igual = da.get(aponta.get("escolha") or aponta.get("parecida") or ""), bool(aponta.get("escolha"))
        self.votos = conta(voto.partition(" ")[2] for voto in aponta.get("votos") or [])
        self.com_todas = bool(todas.get("iguais"))
        self.iguais = conta(k for uma in todas.get("iguais", []) for k in uma)
        self.citadas = self.iguais + conta(k for uma in todas.get("parecidas", []) for k in uma)

    def ordem(self, c: dict[str, Any]) -> tuple:
        k = _uma(c)
        return k != self.apontada, -self.iguais[k], -self.citadas[k], -self.votos[k], self.lugar[k]

    def aparece(self, c: dict[str, Any], a_caminho: set[str]) -> bool | None:
        """Se a compra aparece, ou None quando a relação dela está `a_caminho` e pode mudar isso."""
        k, por, relacao = _uma(c), c.get("bate_por", PALAVRA), self.relacoes.ditas.get(_uma(c))
        duvida, falta, tem_o_nome = k in self.relacoes.duvidas, k in a_caminho, por != PERTO
        serve, nega = relacao in self.serve and not duvida, relacao == self.nenhuma or duvida
        if not self.com_todas:
            if k == self.apontada:
                return None if falta else not nega
            if not self.curta or not tem_o_nome:
                return False
            if relacao is None:
                return None if falta else por == PALAVRA
            return serve and (por != PARTE or relacao == self.igual)
        maioria = self.iguais[k] >= self.maioria
        if not self.curta:
            return maioria or self.votos[k] > 0 and self.citadas[k] >= self.maioria
        if por == TRECHO:
            return False if self.iguais[k] < self.quantas else None if falta else not nega
        if tem_o_nome:
            if self.iguais[k] >= self.quantas:
                return True
            return False if por == PARTE and not maioria else None if falta else serve
        return False if not self.votos[k] else None if falta else not nega and (maioria or serve)

    def as_primeiras(self, candidatas: list[dict[str, Any]], quantas: int, esperando: bool = False) -> tuple[list[dict[str, Any]], bool]:
        """As que aparecem, até `quantas`, na ordem das respostas, e se falta a resposta de alguma que pode entrar antes de a conta fechar."""
        aparecem: list[dict[str, Any]] = []
        falta, a_caminho = False, self.relacoes.faltam_chegar() if esperando else set()
        for c in sorted(candidatas, key=self.ordem):
            if len(aparecem) >= quantas:
                break
            sim = self.aparece(c, a_caminho)
            falta = falta or sim is None
            aparecem += [c] if sim else []
        return aparecem, falta

    def relacao_da_tela(self, c: dict[str, Any]) -> str | None:
        """O que a etiqueta do cartão da compra que aparece diz, ou None quando nenhuma resposta falou dela. Aí o tela.js pergunta depois (acao=relacoes)."""
        k, dita = _uma(c), self.relacoes.ditas.get(_uma(c))
        if self.iguais[k] >= self.maioria or dita == self.igual or self.apontada_igual and k == self.apontada:
            return self.igual
        return self.serve[1] if k == self.apontada or self.votos[k] or self.citadas[k] or dita in self.serve else None


class _DaLista:
    """Uma pergunta sobre a lista inteira, pela porta das respostas guardadas. O nome dela, a resposta que já está guardada e se outra pessoa a está fazendo agora vêm do banco com as candidatas."""

    def __init__(self, assunto: str, do_banco: dict[str, Any], guarda: Any, espera_s: float | None):
        self.assunto, self.nome, self.com_outra, self.espera_s = assunto, do_banco.get("chave") or "", bool(do_banco.get("com_outra_pessoa")), espera_s
        self.guardada, self.guarda = do_banco.get("guardada"), guarda if self.nome else None
        self.dita: dict[str, Any] = self.guardada or {}
        self.futura: Future | None = None
        self.de_onde, self.erro, self.chegou = "", "", False

    def perguntar(self, fila: ThreadPoolExecutor, fazer: Callable[[], dict[str, Any]], inteira: Callable[[dict[str, Any]], bool]) -> None:
        from contato import respostas_guardadas

        def uma_vez(_: list[str]) -> dict[str, Any]:
            dita = fazer()
            return {self.nome: respostas_guardadas.Resposta(dita, inteira(dita))}
        self.futura = fila.submit(respostas_guardadas.perguntar_uma_vez, self.assunto, [self.nome], uma_vez, self.guarda, {self.nome: self.guardada} if self.guardada else {},
                                  [self.nome] if self.com_outra else [], self.espera_s)

    def falta_chegar(self) -> bool:
        return self.futura is not None and not self.chegou

    def juntar(self) -> None:
        """A resposta que chegou, ou o erro dela."""
        from contato import juiz_da_base_de_leitura as juiz
        self.chegou = True
        try:
            self.dita, self.de_onde = self.futura.result()[self.nome]
        except juiz.ErroDoJuiz as erro:
            self.erro = para_o_log(erro)[:200]

    def encerrar(self) -> None:
        """A página volta: a pergunta que ficou no meio, ou que nem saiu, não segura quem a fizer a seguir."""
        if self.guarda is not None and not self.guardada and not self.com_outra and (self.futura is None or not self.futura.done()):
            self.guarda.soltar(self.assunto, [self.nome])


class _Relacoes:
    """A relação de cada compra com o pedido, na ordem em que o modelo responde: a página não espera a resposta que já não muda as 3. É a pergunta da etiqueta do cartão, feita
    antes de mostrar, e passa pela porta das respostas guardadas (contato/respostas_guardadas.py): a que já foi respondida para estas palavras não se paga de novo, em nenhuma secretaria."""

    def __init__(self, relacionar: Callable[[str, list[dict]], dict] | None, guarda: Any, objeto: str):
        from contato import respostas_guardadas
        self.relacionar, self.objeto, self.custo_usd = relacionar, objeto, 0.0
        self.guarda = None if guarda is None or relacionar is None else respostas_guardadas.NumaChamadaSo(guarda, "relacao")
        self.ditas: dict[str, str] = {}
        self.nomes: dict[str, str] = {}                     # {chave da compra: o nome da pergunta sobre ela}. Duas compras com o mesmo texto são uma pergunta só
        self.pedidas: dict[Future, list[str]] = {}          # as perguntas feitas e ainda sem resposta, pelo nome
        self.da_vez: set[str] = set()                       # as que esta página ficou de perguntar
        self.duvidas: set[str] = set()                      # as que uma resposta disse que servem e a outra disse que não

    def faltam_chegar(self) -> set[str]:
        """As compras de que a pergunta saiu e a resposta não chegou."""
        sem_resposta = {nome for nomes in self.pedidas.values() for nome in nomes}
        return {k for k, nome in self.nomes.items() if nome in sem_resposta}

    def _juntar(self, respostas: dict[str, dict[str, Any]]) -> None:
        for k, nome in self.nomes.items():
            if nome in respostas:
                self.ditas[k] = respostas[nome]["relacao"]
                self.duvidas.update([k] if respostas[nome].get("duvida") else [])

    def _uma_vez(self, compras: dict[str, dict[str, Any]], com_outra: list[str]) -> tuple[dict[str, Any], float]:
        """{o nome da pergunta: a resposta} e o que ela custou. A que outra pessoa está fazendo agora é esperada, como a porta espera. Sem o modelo, a compra fica sem relação."""
        from contato import juiz_da_base_de_leitura as juiz, respostas_guardadas
        custos: list[float] = []

        def perguntar(faltam: list[str]) -> dict[str, Any]:
            try:
                r = self.relacionar(self.objeto, [compras[nome] for nome in faltam])
            except juiz.ErroDoJuiz:
                print("[tela-do-piloto] relacao das compras: ErroDoJuiz", file=sys.stderr, flush=True)
                return {}
            custos.append(r["custo_usd"])
            return _para_guardar(r, {nome: compras[nome]["chave"] for nome in faltam})
        ditas = respostas_guardadas.perguntar_uma_vez("relacao", list(compras), perguntar, self.guarda, {}, com_outra)
        return {nome: dita for nome, (dita, _) in ditas.items()}, sum(custos)

    def perguntar(self, compras: list[dict[str, Any]], bastam: Callable[[dict[str, str]], bool], da_tempo: Callable[[], bool] = lambda: True, quantas: int | None = None,
                  muda: Callable[[str], bool] = lambda _: True) -> None:
        """`compras` traz a chave e o texto que o modelo lê. Quando as guardadas já bastam, ou não `da_tempo` de o modelo responder, nenhuma pergunta sai. Com `quantas`, só saem as primeiras,
        porque a busca tem um teto de gasto (_Gasto), e as outras ficam sem relação. Também não sai a da compra que não `muda` a lista, diga o que disser."""
        from contato import juiz_da_base_de_leitura as juiz
        novas = {c["chave"]: c for c in compras if c["chave"] not in self.nomes}
        if self.relacionar is None or not novas:
            return
        self.nomes.update({k: juiz.chave_da_relacao(self.objeto, c["objeto"]) for k, c in novas.items()})
        por_nome = {self.nomes[k]: c for k, c in novas.items()}
        guardadas, com_outra = self.guarda.ler("relacao", list(por_nome)) if self.guarda is not None else ({}, [])
        self._juntar(guardadas)
        minhas = [nome for nome in por_nome if nome not in guardadas and nome not in com_outra]
        valem = [nome for nome in minhas if muda(por_nome[nome]["chave"])][:quantas]
        if len(minhas) > len(valem) and self.guarda is not None:
            self.guarda.soltar("relacao", [nome for nome in minhas if nome not in valem])
        minhas = valem
        self.da_vez.update(minhas)
        if bastam(self.ditas) or not da_tempo() or not (minhas or com_outra):
            return
        grupos = [*([nome] for nome in minhas), *([list(com_outra)] if com_outra else [])]      # as que estão com outra pessoa são esperadas juntas, numa leitura só
        fila = ThreadPoolExecutor(len(grupos))
        self.pedidas.update({fila.submit(self._uma_vez, {nome: por_nome[nome] for nome in grupo}, grupo if grupo[0] in com_outra else []): grupo for grupo in grupos})
        fila.shutdown(wait=False)

    def juntar(self, prontas: Collection[Future]) -> None:
        """As respostas que chegaram."""
        for pedida in [p for p in self.pedidas if p in prontas]:
            self.pedidas.pop(pedida)
            ditas, custo = pedida.result()
            self._juntar(ditas)
            self.custo_usd += custo

    def encerrar(self) -> None:
        """A página vai voltar: as respostas que chegaram ficam guardadas numa chamada só, e a vez das outras é solta, para o pedido que completa a lista perguntar na hora."""
        if self.guarda is not None:
            self.guarda.mandar(self.da_vez)


class _Gasto:
    """Quanto a busca curta ainda pode gastar no modelo. A conta é feita antes de perguntar, pelas letras e pelo número de perguntas, porque a segunda lista sai antes de as respostas da primeira
    dizerem o que custaram. Os números são de 1.266 perguntas de 28/12/2026, em dólar: cada uma tem uma parte fixa, que é a instrução e a resposta, e a lista inteira é lida em 8 perguntas."""
    DOS_NOMES, DA_RELACAO, FIXO_DA_LISTA, POR_LETRA = 0.00066, 0.00046, 0.0020, 0.00000037
    A_MENOR_LISTA = 0.0037               # uma lista com 150 letras de cada compra (base_de_leitura.MENOS_LETRAS_NA_BUSCA_CURTA) e a relação de duas delas

    def __init__(self, ja_gastou: float, ja_perdeu: float = 0.0):
        self.previsto, self.reserva, self.antes_da_segunda = ja_gastou, 0.0, None
        self.ja_perdeu = ja_perdeu           # o que a primeira parte gastou na segunda lista. A conta das letras não o soma, para a lista ser a mesma

    def da_lista(self, candidatas: list[dict[str, Any]], texto: Callable[[dict[str, Any]], str]) -> None:
        self.previsto += self.quanto_a_lista(candidatas, texto)

    def quanto_a_lista(self, candidatas: list[dict[str, Any]], texto: Callable[[dict[str, Any]], str]) -> float:
        return self.FIXO_DA_LISTA + self.POR_LETRA * sum(len(texto(c)) for c in candidatas)

    def das_relacoes(self, quantas: int) -> None:
        self.previsto += self.DA_RELACAO * quantas

    def letras(self) -> int:
        """Quantas letras a lista que falta pode ter, com lugar para a relação de duas compras dela."""
        return max(0, int((TETO_DA_BUSCA_USD - self.previsto - self.FIXO_DA_LISTA - 2 * self.DA_RELACAO) / self.POR_LETRA))

    def cabe_a_que_aponta(self, candidatas: list[dict[str, Any]], texto: Callable[[dict[str, Any]], str]) -> bool:
        """Se a pergunta que aponta a mais próxima, feita 3 vezes, ainda cabe no teto. São 3 das 8 perguntas da conta da lista. Quando cabe, ela já entra na conta."""
        quanto = self.quanto_a_lista(candidatas, texto) * 3 / 8
        if self.previsto + self.ja_perdeu + quanto > TETO_DA_BUSCA_USD:
            return False
        self.previsto += quanto
        return True

    def quantas_relacoes(self) -> int:
        """Enquanto a segunda lista ainda pode vir, a primeira deixa o lugar da menor que ela pode ser."""
        return max(0, int((TETO_DA_BUSCA_USD - self.reserva - self.previsto - self.ja_perdeu) / self.DA_RELACAO))


class _Rodada:
    """Uma lista de compras lida pelo modelo: as duas perguntas sobre ela inteira e, na busca curta, a relação de cada uma das primeiras (`relacoes`, que as rodadas da mesma página dividem).
    `achadas` é o que o banco devolveu com a lista: as compras, o nome das duas perguntas, o que já está guardado e se outra pessoa as está fazendo agora."""

    def __init__(self, achadas: dict[str, Any], curta: bool, relacoes: _Relacoes, guarda: Any, espera_s: float | None, na_tela: Collection[str]):
        self.candidatas, self.curta, self.relacoes, self.na_tela, self.lida = achadas["candidatas"], curta, relacoes, set(na_tela), [(c["chave_compra"], _texto_do_modelo(c)) for c in achadas["candidatas"]]
        self.aponta = _DaLista("compra_parecida", {"chave": achadas.get("chave_da_resposta"), "guardada": achadas.get("resposta_guardada"), "com_outra_pessoa": achadas.get("com_outra_pessoa")}, guarda, espera_s)
        self.todas = _DaLista("iguais_de_contagem", achadas.get("das_iguais") or {}, guarda, espera_s)
        self.perguntas: tuple[_DaLista, ...] = (self.aponta, self.todas)
        self.saiu = False                # se as perguntas sobre a lista inteira saíram

    def perguntar(self, fila: ThreadPoolExecutor, objeto: str, julgar: Callable[[str, list[dict]], dict], iguais: Callable[[str, list[dict]], dict] | None, da_tempo: Callable[[], bool],
                  gasto: _Gasto) -> None:
        """As perguntas saem todas juntas. A que já está guardada volta na hora, e a que não teria tempo de responder não sai."""
        from contato import juiz_da_base_de_leitura as juiz
        if not self.candidatas:
            return
        as_que_ele_le = [{"numero": n, "chave_compra": c["chave_compra"], "objeto": _texto_do_modelo(c)} for n, c in enumerate(self.candidatas, 1)]
        self.perguntas = (self.aponta, self.todas) if iguais is not None else (self.aponta,)
        # a primeira parte já pagou as duas listas e não ouviu a resposta: pagar de novo passaria do teto, e a página fica com a lista de _as_mais_perto
        cabe = not gasto.ja_perdeu or gasto.previsto + gasto.ja_perdeu + gasto.quanto_a_lista(self.candidatas, _texto_do_modelo) <= TETO_DA_BUSCA_USD
        for uma, fazer, inteira in ((self.aponta, julgar, juiz.inteira), (self.todas, iguais, lambda dita: dita["inteira"])):
            if fazer is not None and (uma.guardada or cabe and da_tempo()):
                uma.perguntar(fila, functools.partial(fazer, objeto, as_que_ele_le), inteira)
        self.saiu = all(uma.futura is not None for uma in self.perguntas)
        if self.saiu and not all(uma.guardada for uma in self.perguntas):
            gasto.da_lista(self.candidatas, _texto_do_modelo)

    def perguntar_as_relacoes(self, da_tempo: Callable[[], bool], gasto: _Gasto) -> None:
        antes, por_chave = len(self.relacoes.da_vez), {_uma(c): c for c in self.candidatas}
        # com as duas respostas sobre a lista já guardadas, sabe-se de quais compras a relação ainda decide alguma coisa. As outras não se pagam
        muda = lambda k: not all(uma.guardada for uma in self.perguntas) or self.concordam().aparece(por_chave[k], {k}) is None  # noqa: E731
        self.relacoes.perguntar([{"chave": _uma(c), "objeto": _texto_do_modelo(c)} for c in _as_da_relacao(self.candidatas) if c in self.novas()],
                                lambda _: all(uma.dita for uma in self.perguntas) and self.acabou(), da_tempo, gasto.quantas_relacoes(), muda)
        gasto.das_relacoes(len(self.relacoes.da_vez) - antes)

    def novas(self) -> list[dict[str, Any]]:
        return [c for c in self.candidatas if self.na_tela.isdisjoint(c["linhas_da_mesma_compra"])]

    def concordam(self) -> _Concordancia:
        return _Concordancia(self.candidatas, self.curta, self.aponta.dita, self.todas.dita, self.relacoes)

    def as_primeiras(self, esperando: bool = True) -> tuple[list[dict[str, Any]], bool]:
        return self.concordam().as_primeiras(self.novas(), QUANTAS - len(self.na_tela), esperando=esperando)

    def acabou(self) -> bool:
        """Se a resposta que falta já não muda o que aparece, ou não falta nenhuma."""
        return not any(uma.falta_chegar() for uma in self.perguntas) and not self.as_primeiras()[1]

    def aprovou(self) -> bool:
        """Se já se sabe de alguma compra que aparece, com as perguntas sobre a lista respondidas."""
        return self.saiu and self.acabou() and bool(self.as_primeiras()[0])

    def respondida(self, mostradas: list[dict[str, Any]], relacoes: _Relacoes) -> bool:
        """Se o que a página vai mostrar tem alguma resposta do modelo por trás. Dizer que não há nenhuma pede a da pergunta que aponta a mais próxima, que lê a lista inteira."""
        return not self.candidatas or bool(self.aponta.dita) or bool(mostradas) and (bool(self.todas.dita) or any(_uma(c) in relacoes.ditas for c in mostradas))

    def tem_uma_certa(self) -> bool:
        """Se alguma compra já tem lugar na lista, digam o que disserem as respostas que faltam: tem o nome da coisa no título ou nos itens, e a relação disse que ela serve."""
        regra = self.concordam()
        return any(c.get("bate_por", PALAVRA) in (PALAVRA, ITENS) and self.relacoes.ditas.get(_uma(c)) in regra.serve and _uma(c) not in self.relacoes.duvidas for c in self.novas())

    def encerrar(self) -> None:
        for uma in (self.aponta, self.todas):
            uma.encerrar()


def _esperar(rodadas: Sequence[_Rodada], relacoes: _Relacoes, ate: float, basta: Callable[[], bool], tambem: Future | None = None) -> None:
    """Junta as respostas à medida que chegam, até `basta`, até não faltar nenhuma ou até a hora `ate`. `tambem` é outra espera que acorda a página: os nomes da coisa."""
    while not basta() and time.perf_counter() < ate:
        das_listas = [uma for r in rodadas for uma in r.perguntas if uma.falta_chegar()]
        faltam = {*(uma.futura for uma in das_listas), *relacoes.pedidas, *([tambem] if tambem is not None and not tambem.done() else [])}
        if not faltam:
            return
        prontas = wait(faltam, timeout=max(0.0, ate - time.perf_counter()), return_when=FIRST_COMPLETED)[0]
        for uma in das_listas:
            if uma.futura in prontas:
                uma.juntar()
        relacoes.juntar(prontas)


def _texto_do_modelo(c: dict[str, Any]) -> str:
    return c.get("objeto_para_o_juiz") or c["objeto"]


def _para_guardar(ditas: dict[str, Any], nomes: dict[str, str]) -> dict[str, Any]:
    """{o nome da pergunta: a Resposta da porta} do que tela.dizer_as_relacoes devolveu, com a dúvida junto: sem ela, a compra de resposta dividida voltaria a aparecer quando a resposta
    viesse da guarda. `nomes` é {o nome da pergunta: a chave da compra}."""
    from contato import respostas_guardadas
    return {nome: respostas_guardadas.Resposta({"relacao": ditas["relacao"][k], "duvida": k in ditas.get("duvida", ())}) for nome, k in nomes.items() if k in ditas["relacao"]}


def _preparar(chamar_banco: Callable[..., dict], usuario_id: int, objeto: str) -> dict[str, Any] | None:
    """A parte da busca que não depende do vetor do pedido. Quando ela falha, volta None, e a busca faz tudo numa chamada só, depois do vetor."""
    try:
        return chamar_banco("compras_para_escolher.preparar", {"usuario_id": usuario_id, "objeto": objeto}, leitura_s=PRAZO_DO_PREPARO_S)
    except RuntimeError as erro:                 # a FonteIndisponivel da tela
        if "palavra que a busca entenda" in str(erro):
            raise
        print(para_o_log(f"[tela-do-piloto] preparo da busca: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
        return None


def _pela_nova(chamar_banco: Callable[..., dict], usuario_id: int, *, tipo: str, objeto: str, vetor: Callable[[str], tuple[str | None, dict]] | None,
           julgar: Callable[[str, list[dict]], dict], secretaria: str | None = None, forma: str | None = None,
           prazo_s: float | None = None, guarda: Any = None,
           nomes: Callable[..., dict[str, Any] | None] | None = None, relacionar: Callable[[str, list[dict]], dict] | None = None,
           iguais: Callable[[str, list[dict]], dict] | None = None, em_partes: bool = False, na_tela: list[str] | None = None, ja_passou_s: float = 0.0,
           ja_gastou_usd: float = 0.0, gasto: _Gasto | None = None) -> dict[str, Any]:
    """As 3 de Contagem pelo caminho C. O banco dá as mais perto do pedido e as que têm o nome da coisa, e o modelo lê a lista em duas perguntas ao mesmo tempo: `julgar` aponta a mais próxima, e
    `iguais` diz todas as iguais e as parecidas. Na busca curta, `relacionar` diz também a relação de cada uma das primeiras com o pedido. Aparece a compra em que as respostas concordam
    (_Concordancia), com a apontada na frente e, nas seguintes, antes as que têm o que a pessoa digitou e as da mesma secretaria. Num pedido comprido, as mais perto completam as 3 (Decisão 145):
    o modelo não as escolheu, e a etiqueta do cartão diz o que cada uma é.
    Quando o modelo já respondeu a esta mesma lista e às mesmas palavras, vale a resposta guardada, e ele não é perguntado de novo. As que ele dá agora ficam em `guarda`
    (contato/respostas_guardadas.py), quando são inteiras. `vetor` devolve o vetor em base64 (ou None) e a medida, ou é None na busca só pelas palavras. `nomes` diz os nomes da coisa (adiantar_os_nomes).
    `prazo_s` é o tempo da busca inteira (sem ele, PRAZO_DA_BUSCA_S desde o clique): a resposta do modelo que chega depois não entra.
    Com `em_partes` (27/12/2026), a lista sai até PRAZO_DA_LISTA_S, contado desde o clique (`ja_passou_s` é o que a página gastou antes), sem esperar os outros nomes da coisa.
    `falta_completar` diz que a página tem de pedir o resto. Esse pedido traz em `na_tela` as que já estão nela: elas ficam como estão, e as novas vêm depois. Sem as respostas do modelo no
    prazo da primeira parte, "compras" vem vazia, com `falta_completar`.
    Na busca curta em partes (28/12/2026), a lista com os outros nomes pode ir ao modelo já no primeiro pedido, ao lado da primeira (com_os_outros_nomes): em 46 de 70 buscas ela é a mesma lista, e não
    há o que completar. `ja_gastou_usd` é o que a primeira lista desta busca já gastou no modelo, e volta em "gastou_usd" (_Gasto). O pedido do resto refaz a conta com ele, chega à mesma segunda lista
    e só paga as respostas dela que não chegaram.
    Saída: {"compras", "relacoes", "sugerida", "modelo_disse": escolheu (a mesma coisa), parecida, nenhuma ou falhou, "falta_completar", "medida"}. A parecida vem
    primeiro nas "compras", e só a mesma coisa vem em "sugerida". Na medida, `ms_do_vetor` e `ms_do_preparo` correm juntos, `ms_do_banco` é só a lista,
    depois do vetor, e `ms_dos_cartoes` corre junto com `ms_do_modelo`."""
    from contato import juiz_da_base_de_leitura as juiz, respostas_guardadas
    ms = lambda a, b: round((b - a) * 1000, 1)  # noqa: E731
    pronto, medida, preparo, na_tela, espera_dos_nomes, curta = None, {}, None, na_tela or [], 0.0, _busca_curta(objeto)
    fila, relacoes = ThreadPoolExecutor(8), _Relacoes(relacionar if curta else None, guarda, objeto)      # o vetor e, depois, o modelo, que não segura a página além do prazo
    inicio = t_preparo = time.perf_counter()
    t_vetor = t_banco = t_cartoes = None
    tres, etiquetas, sugerida, falta_completar, rodadas = [], {}, None, False, []
    gasto = gasto or _Gasto(ja_gastou_usd or (_Gasto.DOS_NOMES if curta else 0.0))
    limite = inicio + PRAZO_DA_LISTA_S - ja_passou_s if em_partes else None
    ate_quando = lambda prazo: inicio + prazo - ja_passou_s  # noqa: E731
    sobra = lambda: None if limite is None else max(0.0, limite - time.perf_counter())  # noqa: E731
    # a busca que ficou presa no banco e voltou depois do prazo não pergunta mais nada: a página já saiu, e ninguém leria a resposta
    fim_do_prazo = ate_quando(PRAZO_DA_BUSCA_S) if prazo_s is None else inicio + prazo_s
    da_tempo = lambda: time.perf_counter() < fim_do_prazo if limite is None else sobra() >= TEMPO_DA_PERGUNTA_S  # noqa: E731

    def no_prazo(fazer: Callable[[], Any]) -> Any:
        """O que `fazer` devolve. Na primeira parte da lista, o que passa do limite levanta TimeoutError, e a página pede a lista de novo."""
        return fazer() if limite is None else fila.submit(fazer).result(timeout=sobra())

    def as_candidatas(com_os_nomes: bool, letras: int | None = None) -> dict[str, Any]:
        """A lista que o modelo lê, já com o cartão quando não houve preparo. O banco lê também as respostas guardadas das duas perguntas sobre ela e fica com a vez de as fazer. `letras` é o
        tamanho que a lista pode ter para a busca não passar do teto de gasto."""
        nonlocal espera_dos_nomes
        antes = time.perf_counter()
        ditos = (nomes(espera=True) if com_os_nomes and nomes is not None else None) or {}
        espera_dos_nomes += time.perf_counter() - antes
        da_coisa = [*ditos.get("nomes", []), *([ditos["comum"]] if ditos.get("comum") else [])]
        return chamar_banco("compras_para_escolher.candidatas", {
            "pergunta": juiz.RESUMO_DA_PERGUNTA, "usuario_id": usuario_id, "tipo": tipo, "objeto": objeto, **({"vetor_do_pedido": pronto} if pronto else {}), **({"forma": forma} if forma else {}),
            **({"nomes": da_coisa} if da_coisa else {}), **({} if com_os_nomes else {"so_o_digitado": True}), **({"letras": letras} if letras is not None and letras < LETRAS_SEM_CORTE else {}),
            **({"preparo": preparo, "com_o_cartao": False} if preparo else {"secretaria": secretaria} if secretaria else {})})

    def uma_rodada(achadas: dict[str, Any]) -> _Rodada:
        nova = _Rodada(achadas, curta, relacoes, guarda, None if prazo_s is None else 0.0, na_tela)      # o pedido só pelas palavras já sai atrasado, e não espera pela mesma pergunta de outra pessoa
        rodadas.append(nova)
        return nova

    def com_os_cartoes(r: _Rodada) -> None:
        if preparo and r.candidatas:
            r.candidatas = chamar_banco("compras_para_escolher.cartoes", {"usuario_id": usuario_id, "tipo": tipo, "candidatas": r.candidatas, **({"secretaria": secretaria} if secretaria else {})})["candidatas"]

    def com_os_outros_nomes(primeira: _Rodada) -> tuple[_Rodada | None, bool]:
        """Na busca curta, a lista com os outros nomes da coisa ao lado da primeira: (a segunda rodada, ou None, e se a lista já é a final). Assim que os nomes chegam, o banco diz se eles mudam a
        lista. Quando não mudam, vale a primeira, e a vez de perguntar dela já é desta página: perguntar de novo era esperar por ela mesma. Quando mudam, a segunda sai na hora: até 31/12/2026 ela
        esperava 1,2 s pela primeira, que nunca respondia antes disso. Quando alguma compra tem o que a pessoa digitou, a primeira aprova quase sempre (21 de 22 buscas), e a segunda só sai se ela
        acabou sem aprovar, ou se até ESPERA_DA_PRIMEIRA_S nenhuma tem lugar certo. A que só tem o digitado num pedaço de documento não conta, porque quase metade delas não passa."""
        dos_nomes, terminou = fila.submit(nomes, espera=True), lambda: primeira.acabou()
        _esperar([primeira], relacoes, ate_quando(PRAZO_DA_LISTA_S), lambda: dos_nomes.done() or primeira.aprovou(), dos_nomes)
        if primeira.aprovou() and not dos_nomes.done():
            return None, False
        try:
            dos_nomes.result(timeout=max(0.0, ate_quando(PRAZO_DAS_DUAS_S - TEMPO_DA_PERGUNTA_S) - time.perf_counter()))
        except TimeoutError:
            return None, False
        gasto.reserva, gasto.antes_da_segunda = 0.0, gasto.previsto
        try:
            achadas = fila.submit(as_candidatas, True, gasto.letras()).result(timeout=max(0.0, ate_quando(PRAZO_DA_BUSCA_S - RESERVA_DAS_MAIS_PERTO_S) - time.perf_counter()))
        except TimeoutError:                  # o banco ficou preso lendo os documentos: a página pede o resto, que tem outro caminho (_as_mais_perto)
            return None, False
        if primeira.lida == [(c["chave_compra"], _texto_do_modelo(c)) for c in achadas["candidatas"]]:
            return None, True
        # sem nada da primeira para mostrar, a página espera pela segunda até a hora de _as_mais_perto começar, e a relação que decide a lista cabe nesse tempo
        segunda, da_tempo = uma_rodada(achadas), lambda: ate_quando(PRAZO_DA_BUSCA_S - RESERVA_DAS_MAIS_PERTO_S) - time.perf_counter() >= TEMPO_DA_PERGUNTA_S
        tem_o_digitado = any(c.get("digitada", True) and c.get("bate_por") != TRECHO for c in primeira.candidatas)
        if tem_o_digitado and not (segunda.aponta.guardada and segunda.todas.guardada):
            _esperar([primeira], relacoes, ate_quando(ESPERA_DA_PRIMEIRA_S), lambda: terminou() or primeira.tem_uma_certa())
            if primeira.tem_uma_certa():
                _esperar([primeira], relacoes, ate_quando(PRAZO_DA_LISTA_S), terminou)
        if primeira.aprovou():
            return segunda, False
        segunda.perguntar(fila, objeto, julgar, iguais, da_tempo, gasto)
        segunda.perguntar_as_relacoes(da_tempo, gasto)
        if segunda.saiu:
            com_os_cartoes(segunda)
            pronta = lambda: segunda.aprovou() or segunda.acabou() and primeira.acabou()  # noqa: E731
            _esperar([primeira, segunda], relacoes, ate_quando(PRAZO_DAS_DUAS_S), pronta)
        return segunda, segunda.saiu and segunda.acabou()

    def a_lista_de(r: _Rodada) -> tuple[list[dict[str, Any]], dict[str, str], str | None, bool]:
        """As compras que aparecem, a etiqueta de cada uma, a sugerida e se falta a resposta de alguma que pode entrar."""
        regra, fixas = r.concordam(), [c for k in na_tela for c in r.candidatas if k in c["linhas_da_mesma_compra"]]
        aparecem, falta = regra.as_primeiras(r.novas(), QUANTAS - len(fixas), esperando=limite is not None)
        na_frente = 1 if aparecem and regra.relacao_da_tela(aparecem[0]) else 0      # só a compra de que as respostas falaram tem o primeiro lugar garantido
        aparecem = [*aparecem[:na_frente], *sorted(aparecem[na_frente:], key=lambda c: (not c.get("digitada", True), not c["mesma_secretaria"]))] if not fixas else aparecem
        ditas = {c["chave_compra"]: relacao for c in aparecem if (relacao := regra.relacao_da_tela(c))}
        perto = [] if curta or fixas else sorted([c for c in r.candidatas if c not in aparecem][:QUANTAS - len(aparecem)], key=lambda c: not c["mesma_secretaria"])
        return [*fixas, *aparecem, *perto], ditas, next((c["chave_compra"] for c in aparecem if regra.apontada_igual and _uma(c) == regra.apontada), None), falta

    try:
        if vetor is not None:
            do_vetor = fila.submit(vetor, objeto)
            preparo, t_preparo = no_prazo(lambda: _preparar(chamar_banco, usuario_id, objeto)), time.perf_counter()
            pronto, medida = do_vetor.result(timeout=sobra())
        t_vetor = time.perf_counter()
        # no pedido comprido a primeira parte já sai completa, e é sempre a lista sem os outros nomes: a segunda busca igual recebe a mesma lista e as respostas guardadas
        com_nomes = not em_partes or bool(na_tela) or nomes is None or curta and getattr(nomes, "prontos", lambda: True)()
        gasto.reserva = gasto.A_MENOR_LISTA if curta and not com_nomes else 0.0
        vale = primeira = uma_rodada(no_prazo(lambda: as_candidatas(com_nomes, gasto.letras() if ja_gastou_usd else None)))
        t_banco = t_cartoes = time.perf_counter()
        primeira.perguntar(fila, objeto, julgar, iguais, da_tempo, gasto)
        if curta:
            no_prazo(lambda: primeira.perguntar_as_relacoes(da_tempo, gasto))
        no_prazo(lambda: com_os_cartoes(primeira))
        t_cartoes = time.perf_counter()
        if limite is not None and curta and not com_nomes and (primeira.saiu or not primeira.candidatas):
            segunda, com_nomes = com_os_outros_nomes(primeira)
            vale = segunda if segunda is not None and segunda.saiu and (segunda.acabou() or not primeira.aprovou()) else primeira
        if limite is not None:
            ate = limite
        else:
            ate = max(t_banco + PRAZO_MINIMO_DO_MODELO_S, fim_do_prazo)
        _esperar([vale], relacoes, ate, vale.acabou)
        if limite is not None and vale.saiu and not vale.aprovou():      # sem nada para mostrar, esperar aqui leva menos do que um pedido novo, que pagaria as mesmas perguntas outra vez
            _esperar([vale], relacoes, ate_quando(PRAZO_DA_BUSCA_S - RESERVA_DAS_MAIS_PERTO_S), vale.acabou)
            com_nomes = com_nomes or vale is not primeira and vale.acabou()      # a segunda lista acabou nessa espera, e ela já é a final
        atrasou = limite is not None and bool(vale.candidatas) and (not vale.saiu or any(uma.falta_chegar() for uma in vale.perguntas))
        if not atrasou:
            tres, etiquetas, sugerida, falta = a_lista_de(vale)
            if vale is not primeira and primeira.aprovou():       # a que só a primeira lista aprovou entra no fim, e fica sozinha quando a segunda não aprovou nenhuma
                da_primeira, ditas, a_sugerida, _ = a_lista_de(primeira)
                ja_estao = {_uma(c) for c in tres}
                mais = [c for c in da_primeira if _uma(c) not in ja_estao][:QUANTAS - len(tres)]
                etiquetas, sugerida = {**{c["chave_compra"]: ditas[c["chave_compra"]] for c in mais if c["chave_compra"] in ditas}, **etiquetas}, sugerida if tres else a_sugerida
                tres = [*tres, *mais]
            falta_completar = len(tres) < QUANTAS and (not com_nomes or falta)
            # as respostas que não chegaram se perdem quando a página volta. Pedir o resto pagaria a segunda lista outra vez, e a busca passava de 1 centavo: a que tem o que mostrar para aqui
            perdidas = len(rodadas) > 1 and any(uma.falta_chegar() for uma in rodadas[1].perguntas)
            falta_completar = falta_completar and not (tres and perdidas and gasto.previsto + gasto.A_MENOR_LISTA > TETO_DA_BUSCA_USD)
            if limite is not None and not vale.respondida(tres, relacoes):      # o modelo caiu: o pedido do resto pergunta de novo e tem a lista de _as_mais_perto
                tres, etiquetas, sugerida, falta_completar = [], {}, None, True
        else:
            falta_completar = True
    except TimeoutError:                      # o banco, o vetor ou os nomes passaram do limite da primeira parte: ainda não há o que mostrar
        if limite is None:
            raise
        tres, falta_completar = [], True
    finally:
        fila.shutdown(wait=False)
        # a página volta: a pergunta que ficou no meio, ou que nem saiu, não segura quem a fizer a seguir
        relacoes.encerrar()
        for r in rodadas:
            r.encerrar()
        getattr(nomes, "soltar", lambda: None)()
    fim = time.perf_counter()
    t_vetor, t_banco, t_cartoes = t_vetor or fim, t_banco or fim, t_cartoes or fim
    perguntas = [uma for r in rodadas for uma in r.perguntas]
    da_vez = vale.perguntas if rodadas else ()
    sem_resposta = not any(uma.dita for uma in da_vez) and not any(_uma(c) in relacoes.ditas for c in tres)
    disse = "escolheu" if sugerida else "falhou" if sem_resposta and tres else "parecida" if etiquetas else "nenhuma"
    de_onde = [uma.de_onde for uma in perguntas if uma.futura is not None]
    erro_do_modelo = next((uma.erro for uma in da_vez if uma.erro), "") or ("o modelo passou do prazo da pagina" if any(uma.falta_chegar() for uma in da_vez) else "")
    votos = next((uma.dita["votos"] for uma in da_vez if "votos" in uma.dita), None)
    return {"compras": tres, "relacoes": etiquetas, "sugerida": sugerida, "modelo_disse": disse,
            "falta_completar": falta_completar, "respondida": not rodadas or vale.respondida(tres, relacoes), "gastou_usd": round(gasto.previsto if gasto.antes_da_segunda is None else gasto.antes_da_segunda, 6),
            "perdeu_usd": round(0.0 if gasto.antes_da_segunda is None else gasto.previsto - gasto.antes_da_segunda, 6),
            "medida": {"candidatas": len(vale.candidatas) if rodadas else 0, **({"resposta_guardada": True} if de_onde and set(de_onde) == {respostas_guardadas.GUARDADA} else {}), **({"votos": votos} if votos is not None else {}),
                       "ms_do_vetor": medida.get("ms_do_vetor", ms(inicio, t_vetor)), "ms_do_preparo": ms(inicio, t_preparo),
                       "ms_dos_nomes": round(espera_dos_nomes * 1000, 1), "ms_do_banco": ms(t_vetor, t_banco), "ms_dos_cartoes": ms(t_banco, t_cartoes), "ms_do_modelo": ms(t_banco, fim),
                       "ms_total": ms(inicio, fim), "custo_usd": round(medida.get("custo_usd", 0.0) + sum(uma.dita.get("custo_usd", 0.0) for uma in perguntas) + relacoes.custo_usd, 8),
                       **({"em_partes": True} if falta_completar else {}), **({"completou": len(tres) - len(na_tela)} if na_tela else {}), **({"duas_listas": True} if sum(r.saiu for r in rodadas) > 1 else {}),
                       **({"erro_do_vetor": medida["erro"]} if "erro" in medida else {}),
                       **({"erro_do_modelo": erro_do_modelo} if erro_do_modelo else {})}}


def as_tres(candidatas: list[dict[str, Any]], escolha: str | None) -> list[dict[str, Any]]:
    """A escolhida pelo modelo primeiro. As que completam são as primeiras da busca, e entre elas as da mesma secretaria vão na frente."""
    primeira = [c for c in candidatas if escolha is not None and escolha in c["linhas_da_mesma_compra"]]
    outras = [c for c in candidatas if c not in primeira][:QUANTAS - len(primeira)]
    return primeira + sorted(outras, key=lambda c: not c["mesma_secretaria"])


def _vale_para_as_duas(erro: Exception) -> bool:
    """O erro que a outra lista também teria: o pedido sem palavra que a busca entenda, e a pessoa que perdeu o acesso."""
    from contato.tela_do_piloto import SemAcesso
    return isinstance(erro, SemAcesso) or "palavra que a busca entenda" in str(erro)


def _as_mais_perto(chamar_banco: Callable[..., dict], usuario_id: int, *, tipo: str, objeto: str, vetor: Callable[[str], tuple[str | None, dict]] | None,
                   julgar: Callable[[str, list[dict]], dict], secretaria: str | None, forma: str | None, guarda: Any, ate: float, gasto: _Gasto) -> dict[str, Any]:
    """A lista da busca que estava no ar até 31/12/2026, para quando a nova não termina no prazo: as compras mais perto do pedido, sem os nomes da coisa e sem ler documento, com a que o modelo
    aponta na frente. O vetor que não chegou fica de fora, como sempre ficou. O modelo que não disse nada até `ate`, ou que faria a busca passar do teto de gasto, também, e aí saem as 3 mais perto."""
    from contato import juiz_da_base_de_leitura as juiz
    inicio, pronto, fila, aponta = time.perf_counter(), None, ThreadPoolExecutor(2), None
    sobra = lambda menos=0.0: max(0.0, ate - menos - time.perf_counter())  # noqa: E731
    try:
        if vetor is not None:
            try:
                pronto = fila.submit(vetor, objeto).result(timeout=sobra(TEMPO_DO_BANCO_S))[0]
            except (RuntimeError, TimeoutError) as erro:      # sem o vetor, a busca é só pelas palavras
                print(para_o_log(f"[tela-do-piloto] as mais perto, sem o vetor: {type(erro).__name__}"), file=sys.stderr, flush=True)
        t_vetor = time.perf_counter()
        achadas = chamar_banco("compras_para_escolher.candidatas", {
            "pergunta": juiz.RESUMO_DA_PERGUNTA, "usuario_id": usuario_id, "tipo": tipo, "objeto": objeto, "so_as_mais_perto": True,
            **({"vetor_do_pedido": pronto} if pronto else {}), **({"forma": forma} if forma else {}), **({"secretaria": secretaria} if secretaria else {})})
        candidatas, t_banco = achadas["candidatas"], time.perf_counter()
        aponta = _DaLista("compra_parecida", {"chave": achadas.get("chave_da_resposta"), "guardada": achadas.get("resposta_guardada"), "com_outra_pessoa": achadas.get("com_outra_pessoa")}, guarda, 0.0)
        if candidatas and (aponta.guardada or sobra() >= TEMPO_DA_PERGUNTA_S and gasto.cabe_a_que_aponta(candidatas, _texto_do_modelo)):
            lidas = [{"numero": n, "chave_compra": c["chave_compra"], "objeto": _texto_do_modelo(c)} for n, c in enumerate(candidatas, 1)]
            aponta.perguntar(fila, functools.partial(julgar, objeto, lidas), juiz.inteira)
            if wait([aponta.futura], timeout=sobra())[0]:
                aponta.juntar()
    finally:
        fila.shutdown(wait=False)
        if aponta is not None:
            aponta.encerrar()
    dita, fim, ms = aponta.dita, time.perf_counter(), lambda a, b: round((b - a) * 1000, 1)
    tres = as_tres(candidatas, dita.get("escolha") or dita.get("parecida"))
    disse = "escolheu" if dita.get("escolha") else "parecida" if dita.get("parecida") else "nenhuma" if dita or not candidatas else "falhou"
    return {"compras": tres, "relacoes": {}, "sugerida": tres[0]["chave_compra"] if disse == "escolheu" else None, "modelo_disse": disse, "falta_completar": False, "gastou_usd": round(gasto.previsto, 6),
            "medida": {"candidatas": len(candidatas), "as_mais_perto": True, "ms_do_vetor": ms(inicio, t_vetor), "ms_do_banco": ms(t_vetor, t_banco), "ms_do_modelo": ms(t_banco, fim), "ms_total": ms(inicio, fim),
                       "custo_usd": dita.get("custo_usd", 0.0),
                       **({"erro_do_modelo": aponta.erro} if aponta.erro else {})}}


def listar(chamar_banco: Callable[..., dict], usuario_id: int, *, tipo: str, objeto: str, vetor: Callable[[str], tuple[str | None, dict]] | None,
           julgar: Callable[[str, list[dict]], dict], secretaria: str | None = None, forma: str | None = None, prazo_s: float | None = None, guarda: Any = None,
           em_partes: bool = False, na_tela: list[str] | None = None, ja_passou_s: float = 0.0, ja_gastou_usd: float = 0.0, ja_perdeu_usd: float = 0.0,
           **mais: Any) -> dict[str, Any]:
    """As 3 de Contagem (_pela_nova, com as mesmas entradas e a mesma saída), sem passar do prazo: `prazo_s`, ou PRAZO_DA_BUSCA_S desde o clique, contando o que `ja_passou_s`.
    Ramon, 31/12/2026: "Acertando 58 de 60, a gente aceita pagar mais de latência em edge cases." e "Um aviso de tente novamente é inaceitável". A busca que não terminou RESERVA_DAS_MAIS_PERTO_S
    antes do prazo, ou que voltou sem resposta do modelo, corre ao lado de _as_mais_perto. Até o prazo vale a nova, e dali em diante a outra, sem aviso. A página não troca a lista depois.
    A primeira parte da lista (`em_partes`) tem o prazo dela, e o resto da lista que já está na tela (`na_tela`) não precisa de outra."""
    gasto = _Gasto(ja_gastou_usd or (_Gasto.DOS_NOMES if _busca_curta(objeto) else 0.0), ja_perdeu_usd)
    procurar = functools.partial(_pela_nova, chamar_banco, usuario_id, tipo=tipo, objeto=objeto, vetor=vetor, julgar=julgar, secretaria=secretaria, forma=forma, prazo_s=prazo_s, guarda=guarda,
                                 em_partes=em_partes, na_tela=na_tela, ja_passou_s=ja_passou_s, ja_gastou_usd=ja_gastou_usd, gasto=gasto, **mais)
    if na_tela:
        return procurar()
    if em_partes:
        try:
            return procurar()
        except RuntimeError as erro:            # uma parte da busca caiu: a página abre e pede o resto, que tem a outra lista
            if _vale_para_as_duas(erro):
                raise
            print(para_o_log(f"[tela-do-piloto] primeira parte da lista: {type(erro).__name__}: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
            return {"compras": [], "relacoes": {}, "sugerida": None, "modelo_disse": "falhou", "falta_completar": True, "medida": {"caiu": True, "em_partes": True}}
    ate, fila = time.perf_counter() + (PRAZO_DA_BUSCA_S - ja_passou_s if prazo_s is None else prazo_s), ThreadPoolExecutor(2)

    def chegou(busca: Future, quando: float | None) -> dict[str, Any] | None:
        """A lista que `busca` trouxe até `quando`, ou None se ela não chegou, caiu ou veio sem resposta do modelo."""
        try:
            lista = busca.result(timeout=None if quando is None else max(0.0, quando - time.perf_counter()))
        except (RuntimeError, TimeoutError) as erro:      # a outra lista ainda pode sair, e sem nenhuma o erro sobe no fim
            if _vale_para_as_duas(erro):
                raise
            if busca.done():
                print(para_o_log(f"[tela-do-piloto] lista de Contagem: {type(erro).__name__}: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
            return None
        return lista if lista.get("respondida", True) else None
    try:
        nova = fila.submit(procurar)
        lista = chegou(nova, ate - RESERVA_DAS_MAIS_PERTO_S)
        if lista is None:
            perto = fila.submit(_as_mais_perto, chamar_banco, usuario_id, tipo=tipo, objeto=objeto, vetor=vetor, julgar=julgar, secretaria=secretaria, forma=forma, guarda=guarda, ate=ate, gasto=gasto)
            # a nova para sozinha no prazo, com o que o modelo já disse
            lista = chegou(nova, ate + 0.1) or chegou(perto, None)
        return lista if lista is not None else nova.result()
    finally:
        fila.shutdown(wait=False)


def _cartao_de_fora(c: dict[str, Any]) -> dict[str, Any]:
    chave, nome = CHAVE_DA_COMPRA.match(c["chave"]), str(c.get("forma") or "")
    if chave is None:
        raise ValueError("chave fora do padrao do portal")
    return {"chave_compra": c["chave"], "linhas_da_mesma_compra": [c["chave"]], "objeto": str(c["objeto"]), "orgao": str(c.get("orgao") or ""),
            "onde": " - ".join(str(c[k]) for k in ("municipio", "uf") if c.get(k)), "ano_da_compra": int(chave[3]),
            "modalidade_nome": NOME_DA_FORMA.get(nome.removesuffix(REGISTRO_DE_PRECOS)), "registro_preco": int(nome.endswith(REGISTRO_DE_PRECOS)),
            "forma_sabida": bool(nome), "valor_estimado": c.get("valor"), "link_do_portal": f"https://pncp.gov.br/app/editais/{chave[1]}/{chave[3]}/{int(chave[2])}", "documentos": None,
            "relacao": c.get("relacao"), "tem_o_documento": c.get("tem_o_documento")}


def buscar_de_fora(objeto: str, funcao: str, tipo: str, forma: str | None, invocar: Callable[..., Any] | None = None, nomes: dict[str, Any] | None = None,
                   prefeitura: str = "", guarda: Any = None) -> dict[str, Any]:
    """As até 3 compras de outros órgãos, de uma busca só, e as de "reserva", que a página oferece quando nenhuma das 3 tem o documento. `nomes` são os da coisa
    ({"nomes", "comum", "nomes_do_modelo"}), e sem eles a função os pergunta. Interface: {"op": "edital_de_fora.sugerir", "objeto", "documento", "forma", "nomes", "comum"} devolve
    {"ok", "resultado": {"situacao": encontradas, nenhuma, busca_falhou ou juiz_falhou, "compras" e "reserva": [{chave, objeto, orgao, municipio, uf, forma,
    relacao, tem_o_documento, escolhida_pelo_juiz}, ...], "recusadas_pelo_juiz": [as 3 primeiras da busca, quando o modelo disse nenhuma]}}. As recusadas aparecem com o
    aviso de que são só as mais próximas (Decisão 147: "147: SIM"), e nenhuma vem selecionada. Quando só o modelo falha ("juiz_falhou"), as
    3 de "primeiras_da_busca" aparecem sem aviso e sem seleção, como na Decisão 193. Qualquer outra falha vira falhou."""
    pedido = {"op": OP_DE_FORA, "objeto": texto_sem_cpf(objeto), "documento": tipo, **_a_forma(forma)}
    mais = {**(nomes or {}), **({"prefeitura": prefeitura} if prefeitura else {})}
    try:
        r = (invocar or nuvem.invocar)(funcao, {**pedido, **mais}, leitura_s=TEMPO_DA_BUSCA_DE_FORA_S)
        if mais and r["ok"] is not True:      # no meio de uma publicação a função pode ser a de antes, que não conhece os nomes ou a prefeitura
            r = (invocar or nuvem.invocar)(funcao, pedido, leitura_s=TEMPO_DA_BUSCA_DE_FORA_S)
        resultado = r["resultado"] if r["ok"] is True else {"situacao": "busca_falhou"}
        if guarda is not None and resultado.get("de_onde") == "resposta_guardada":
            guarda.contar("compra_de_fora")
        sem_o_modelo = resultado["situacao"] == "juiz_falhou" and bool(resultado.get("primeiras_da_busca"))
        if resultado["situacao"] not in ("encontradas", "nenhuma") and not sem_o_modelo:
            raise ValueError(f"situacao {resultado['situacao']}")
        if sem_o_modelo:
            print(para_o_log(f"[tela-do-piloto] outros orgaos sem o modelo: {para_o_log(resultado.get('motivo'))[:200]}"), file=sys.stderr, flush=True)
        so_proximas = resultado["situacao"] == "nenhuma"
        servem = lambda compras, quantas=QUANTAS: [c for c in (compras or [])[:quantas] if formas_do_documento.serve(tipo, forma, c.get("forma"))]  # noqa: E731
        achadas = servem(resultado["primeiras_da_busca"] if sem_o_modelo else resultado.get("recusadas_pelo_juiz") if so_proximas else resultado["compras"])
        return {"situacao": "encontradas" if achadas else "nenhuma", "compras": [_cartao_de_fora(c) for c in achadas], "so_proximas": so_proximas,
                "reserva": [_cartao_de_fora(c) for c in servem(resultado.get("reserva"), QUANTAS_DE_RESERVA)] if achadas else [],
                "sugerida": None if so_proximas else next((c["chave"] for c in achadas if c.get("escolhida_pelo_juiz") is True), None)}
    except (nuvem.NuvemErro, KeyError, TypeError, ValueError, AttributeError) as erro:
        print(para_o_log(f"[tela-do-piloto] busca em outros orgaos: {type(erro).__name__}: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
        return {"situacao": "falhou", "compras": [], "reserva": [], "sugerida": None, "so_proximas": False}


def _a_forma(forma: str | None) -> dict[str, str]:
    return {"forma": FORMA_PARA_A_BUSCA_DE_FORA[forma]} if forma else {}


def _com_a_forma(compras: list[list[Any]]) -> dict[str, list[str]]:
    """As chaves das compras de que o portal diz a modalidade: nelas a regra da forma já valeu na busca, e o que o texto do edital diz não a muda."""
    sabidas = [c[0] for c in compras if c[2]]
    return {"com_a_forma": sabidas} if sabidas else {}


def _iguais(compras: list[list[Any]]) -> list[list[Any]]:
    """As que são a mesma coisa que o pedido, das montadas por _para_conferir."""
    return [c for c in compras if c[3] == "igual"]


def adiantar_os_textos(funcao: str, compras: list[list[Any]], tipo: str, reserva: list[list[Any]], forma: str | None) -> None:
    """Pede à função dos outros órgãos que comece a baixar o documento das compras mostradas, na ordem dos cartões, enquanto a pessoa os lê
    (Decisão 149, forma A), e o das de reserva, se nenhuma das que são a mesma coisa que o pedido o tiver. Cada compra vem como _para_conferir a monta, e o objeto barra o
    arquivo de outra compra publicado por engano. A página não espera: se o pedido falhar, o texto da escolhida é baixado na hora."""
    if not compras:
        return
    try:
        nuvem.disparar(funcao, {"op": OP_ADIANTAR, "chaves": [c[0] for c in compras], "reserva": [c[0] for c in reserva], "documento": tipo,
                                "objetos": {c[0]: c[1] for c in [*compras, *reserva]}, "iguais": [c[0] for c in _iguais(compras)], **_a_forma(forma), **_com_a_forma([*compras, *reserva])})
    except nuvem.NuvemErro as erro:
        print(para_o_log(f"[tela-do-piloto] adiantar os textos: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)


def conferidas(funcao: str, compras: list[list[Any]], tipo: str, forma: str | None, invocar: Callable[..., Any] | None = None,
               na_tela: list[list[Any]] | None = None) -> tuple[dict[str, bool | None], dict[str, Any] | None]:
    """{chave: a compra tem o documento?} das compras de fora que o sistema já abriu, com None na que não abriu, de que não se vai saber agora, e a escolha: {"decidida", "chave"},
    que a função diz pelos cartões `na_tela`, na ordem deles, assim que nenhuma que vem antes pode ter o documento. A pergunta que falha é o mesmo que ainda não saber."""
    chaves = [c[0] for c in compras]
    pedido = {"op": OP_CONFERIDAS, "chaves": chaves, "documento": tipo, **_a_forma(forma), **_com_a_forma(compras)}
    cartoes = {"cartoes": [[c[0], c[3] or "nenhuma"] for c in na_tela]} if na_tela and any(c[3] for c in na_tela) else {}
    try:
        r = (invocar or nuvem.invocar)(funcao, {**pedido, **cartoes}, leitura_s=TEMPO_DA_CONFERENCIA_S)
        if cartoes and r["ok"] is not True:      # no meio de uma publicação a função pode ser a de antes, que não conhece os cartões
            r = (invocar or nuvem.invocar)(funcao, pedido, leitura_s=TEMPO_DA_CONFERENCIA_S)
        r = r["resultado"]
        return {**{k: None for k in r.get("falharam", []) if k in chaves}, **{k: v is True for k, v in r["tem"].items() if k in chaves}}, r.get("escolha")
    except (nuvem.NuvemErro, KeyError, TypeError, AttributeError) as erro:
        print(para_o_log(f"[tela-do-piloto] documentos de fora: {type(erro).__name__}: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
        return {}, None


# ---------- a lista assinada que volta no formulário ----------

def _assinatura(segredo: str, corpo: str) -> str:
    return hmac.new(segredo.encode(), f"compras-parecidas|{corpo}".encode(), "sha256").hexdigest()


def selar(segredo: str, dados: dict[str, Any]) -> str:
    corpo = base64.urlsafe_b64encode(zlib.compress(json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode(), 9)).decode()
    return f"{corpo}.{_assinatura(segredo, corpo)}"


def abrir_selo(segredo: str, selo: str) -> dict[str, Any] | None:
    corpo, _, assinatura = selo.partition(".")
    if not corpo or not hmac.compare_digest(assinatura.encode(), _assinatura(segredo, corpo).encode()):
        return None
    try:
        return json.loads(zlib.decompress(base64.urlsafe_b64decode(corpo)))
    except (ValueError, binascii.Error, zlib.error):
        return None


# ---------- o HTML ----------

def _para_fora(texto: str, digitado: str) -> str:
    """O texto sem CPF, como ele vai ao banco e ao modelo. Quando o que foi digitado chegou cortado no tamanho máximo, some também o começo de CPF do fim."""
    limpo = texto_sem_cpf(texto)
    return ponta_do_corte(limpo) if len(digitado) >= TAMANHO_DO_TEXTO - 2 else limpo      # o espaço do fim se perde no formulário, e o repetido também


def texto_certo(fonte: Any, usuario_id: int, texto: str) -> str:
    """O pedido que as buscas e o modelo leem, com a palavra errada trocada pela que existe. Só vai ao banco quando há palavra que o pacote não conhece (contato/palavra_certa.py)."""
    return fonte.texto_certo(usuario_id, texto) if len(texto) >= 3 and palavra_certa.em_duvida(texto) else texto


def procurando_por(certo: str, escrito: str) -> str:
    """A frase que diz o que foi procurado, quando não é o que a pessoa escreveu."""
    return f'<p class="ajuda">Procurando por <strong>{_e(certo)}</strong>.</p>' if certo != escrito else ""


class _Pagina:
    """O que todo pedaço da página precisa: quem pede, o processo, o documento da vez, o texto buscado e a forma da compra nova."""

    def __init__(self, base: str, segredo: str, usuario_id: int, cascata: dict, p: dict[str, Any], texto: str, forma: str | None):
        self.base, self.segredo, self.usuario_id, self.cascata, self.p = base, segredo, usuario_id, cascata, p
        self.texto, self.forma, self.tipo, self.processo = texto, forma, p["tipo"], p["processo"]["id"]
        self.pedido_completo = ""
        self.falta_na_escolhida = p["estado"]["motivo"] == "falta_o_documento"
        # a escolha que já valia só para este documento continua valendo só para ele quando o servidor a troca
        self.so_o_documento = self.falta_na_escolhida or (p["estado"]["escolha"] or {}).get("vale_para") == "documento"
        self.ler_compra: Callable[[], dict[str, Any]] = dict      # a compra inteira, para a página mostrar as 9 etapas (contato/tela_da_compra.py)
        self.de = "compra"
        self.corrige: Callable[[str], str] = lambda texto: texto      # a palavra errada vira a que existe (texto_certo)
        self.nomes: Callable[[], dict[str, Any] | None] = lambda: None      # os nomes da coisa que já chegaram, sem esperar pelos que faltam

    def custo_dos_nomes(self) -> dict[str, float]:
        nomes = self.nomes()
        return {"custo_dos_nomes_usd": nomes["custo_usd"]} if nomes else {}

    @property
    def documento(self) -> str:
        return TIPOS[self.tipo].lower()

    @property
    def texto_para_fora(self) -> str:
        """O pedido que vai ao banco, ao modelo e à frase da lista. A caixa fica com o que o servidor digitou, já cortado, e por isso o começo de CPF
        que o corte deixou no fim também some aqui."""
        return self.corrige(self._limpo(self.texto))

    def _limpo(self, texto: str) -> str:
        return _para_fora(texto, self.texto)

    def escondidos(self, acao: str, **campos: str) -> str:
        todos = {"token": self.cascata["token"], "processo": str(self.processo), "tipo": self.tipo, "acao": acao,
                 **({"forma": self.forma} if self.forma else {}), **campos}
        return "".join(f'<input type="hidden" name="{k}" value="{_e(v)}">' for k, v in todos.items())

    def endereco(self, **mais: str) -> str:
        partes = {"processo": str(self.processo), "tipo": self.tipo, **({"forma": self.forma} if self.forma else {}), **mais}
        return ROTA + "?" + "&".join(f"{k}={v}" for k, v in partes.items())

    @property
    def a_marca_e_a_sugerida(self) -> bool:
        """A marca é a sugestão do sistema quando não há escolha da pessoa ou quando a escolhida não tem o documento da vez (Decisão 138)."""
        return self.p["estado"]["escolha"] is None or (self.falta_na_escolhida and not self.p["estado"].get("a_forma_recusa"))

    def marcada(self, lista: dict[str, Any]) -> str | None:
        """A compra que vem marcada: a sugerida pelo modelo (a_marca_e_a_sugerida) ou, nos outros casos, só a que o servidor escolheu, e nenhuma quando ela não
        está na lista, não serve pela forma ou ele segue sem modelo."""
        escolha = self.p["estado"]["escolha"]
        if self.a_marca_e_a_sugerida:
            return lista["sugerida"]
        # o cartão pode ser o de outra publicação da mesma compra. O que traz a própria chave escolhida ganha do que só divide uma republicação com ela
        chave, dela = escolha["chave_compra"], set(escolha["linhas_da_mesma_compra"])
        dele = [c for c in lista["compras"] if not dela.isdisjoint(c["linhas_da_mesma_compra"])]
        return min(dele, key=lambda c: (c["chave_compra"] != chave, chave not in c["linhas_da_mesma_compra"]))["chave_compra"] if dele else None

    def na_lista(self, corpo: str, com_a_frase: bool = True) -> str:
        """O lugar da lista. A frase da escolha atual vai dentro dele, para o tela.js trocar as duas juntas."""
        return f'<div id="lista">{self.escolha_atual() if com_a_frase else ""}{corpo}</div>'

    def escolha_atual(self) -> str:
        estado = self.p["estado"]
        if estado["situacao"] == "perguntar":
            return ""
        if estado["situacao"] == "sem_modelo":
            return f'<p class="sub">{_e(SEM_MODELO_ATUAL)}</p>\n'
        objeto, orgao = _objeto(estado["escolha"]), estado["escolha"].get("orgao")
        qual = f"“{objeto if len(objeto) <= 160 else objeto[:160].rstrip() + '...'}”" + (f", de {orgao}" if orgao else "")
        return f'<p class="sub">{_e(ESCOLHA_ATUAL.format(qual))}</p>\n'

    def pergunta_do_resto(self, lista: dict[str, Any]) -> str:
        """A linha no fim da lista que ainda se completa com as compras que têm outro nome da coisa, com o formulário escondido com que o tela.js as pede."""
        if not lista.get("falta_completar"):
            return ""
        # com compras na tela, o tela.js põe aqui a assinatura do formulário delas. Sem nenhuma, a assinatura da lista vazia já vai pronta, e os cartões cinza seguram o lugar
        vazia = "" if lista["compras"] else selar(self.segredo, {"u": self.usuario_id, "p": self.processo, "t": self.tipo, "x": self.texto, "o": "contagem", "s": None, "n": 0, "c": [], "g": lista.get("gastou_usd", 0.0), "gp": lista.get("perdeu_usd", 0.0)})
        return (f'<form class="falta-completar" method="post" action="{_e(self.base)}{ROTA}" data-completar>{self.escondidos("completar", texto=self.texto, lista=vazia)}'
                f'{self._lugar_do_resto(PROCURANDO_OUTRO_NOME if vazia else COMPLETANDO, not vazia)}</form>'
                + ('<div class="cartoes-por-vir" aria-hidden="true"><i></i><i></i><i></i></div>' if vazia else ""))

    def _lugar_do_resto(self, frase: str, tem_compras: bool) -> str:
        """A frase da espera. Com compras na tela, o aviso e o botão "Ver mais 2 compras" entram neste mesmo lugar, que já nasce com a altura deles: o botão de continuar e tudo o que
        a pessoa vê ficam parados, e as compras que chegaram só entram na lista quando ela pede (28/12/2026)."""
        espera = f'<p class="espera" role="status">{icone("search")}<span>{_e(frase)}</span></p>'
        if not tem_compras:
            return espera
        guarda = _so_o_lugar(f'<p class="ajuda" aria-hidden="true" hidden><span>{_e(f"Nenhuma destas compras de Contagem tem {self.documento}.")} {_e(PODE_SEGUIR)}</span></p>')
        return f'<div class="pilha" role="status">{espera}{guarda}</div><div class="botoes"><button class="br-button secondary small mostrar" type="button" data-ver-mais hidden>&nbsp;</button></div>'

    def formulario_da_lista(self, lista: dict[str, Any], origem: str, so_o_documento: bool) -> str:
        de_fora = origem == "outro_orgao"
        marcada = None if de_fora and self.a_marca_e_a_sugerida else self.marcada(lista)      # a de fora só é selecionada pelo tela.js, depois de se saber se tem o documento
        selo = selar(self.segredo, {
            "u": self.usuario_id, "p": self.processo, "t": self.tipo, "x": self.texto, "o": origem, "s": lista["sugerida"], "d": so_o_documento, "m": marcada,
            "n": len(lista["compras"]), **({"sr": [c["chave_compra"] for c in lista["compras"] if not c.get("relacao")], "g": lista.get("gastou_usd", 0.0), "gp": lista.get("perdeu_usd", 0.0)} if lista.get("falta_completar") else {}),
            "c": [[c["chave_compra"], c["linhas_da_mesma_compra"], *([c["objeto"][:200], c["orgao"][:80]] if de_fora else [])]
                  for c in [*lista["compras"], *lista.get("reserva", [])]]})
        # em outros órgãos o tela.js escreve as que a pessoa pôs na lista, a que a página selecionou sozinha, e se a pessoa clicou em alguma: o clique na que já está
        # selecionada também é escolha
        do_script = {"vistas": "", "sozinha": "", "clicou": ""} if de_fora else {}
        continuar = f'<span class="com-escolha">{CONTINUAR}</span><span class="sem-escolha">{ESCOLHA_UMA}</span>' if de_fora else CONTINUAR
        return (f'<form method="post" action="{_e(self.base)}{ROTA}" aria-label="Escolher a compra" autocomplete="off">{self.escondidos("escolher", lista=selo, **do_script)}'
                # o Enter aciona o primeiro botão do formulário: este manda a marcada, e não a do primeiro cartão. Sem o autocomplete, o Voltar do
                # navegador não repõe a marca antiga
                '<button type="submit" hidden>Continuar</button>'
                f'{_cartoes(lista, self.tipo, origem, marcada)}{self._frase_dos_documentos() if de_fora else ""}<div class="acoes"><button class="br-button primary" type="submit">{continuar}'
                "</button></div></form>")

    def _frase_dos_documentos(self) -> str:
        """O que se soube depois dos cartões, logo abaixo deles, no lugar de uma frase só (tela.js): ainda conferindo as outras, achou outra que tem, ou nenhuma tem. O
        data-seleciona diz que a pessoa não tem escolha que valha, e que a página pode selecionar uma quando a conferência acabar."""
        frases = " ".join(f'data-{qual}="{_e(frase.format(self.documento, n="{n}"))}"' for qual, frase in ACHOU.items())
        return (f'<div data-sinal{" data-seleciona" if self.a_marca_e_a_sugerida else ""} {frases}><div class="pilha" role="status">{self._lugar_da_frase()}'
                f'<p class="ajuda" data-quando="conferindo" hidden>{_e(CONFERINDO.format(self.documento))}</p>'
                f'<p class="ajuda" data-quando="conferindo-mais" hidden>{_e(CONFERINDO_MAIS)}</p>'
                '<p class="ajuda" data-quando="achou" data-quantas hidden></p>'
                f'{NADA_SERVE}</div><div class="botoes">'
                f'<button class="br-button secondary small mostrar" type="button" data-quando="achou" data-mostrar hidden>{_e(MOSTRAR)}</button>{SEGUIR_SEM_MODELO}</div></div>')

    def _lugar_da_frase(self) -> str:
        """As mais compridas das frases, que nunca aparecem: elas só guardam a altura, para o que está abaixo não andar quando uma delas entra ou troca. O botão fica numa linha só
        dele, porque a frase cresce quando o sistema acha a segunda compra, e o botão pode estar debaixo do mouse."""
        return _so_o_lugar(f'<p class="ajuda" aria-hidden="true" hidden><span>{_e(ACHOU["igual-n"].format(self.documento, n=2))}</span></p>'
                           f'<p class="ajuda nada-serve" aria-hidden="true" hidden><span>{_e(SO_CONTAGEM_SERVE)}</span></p>')

    def conferencia(self, compras: list[list[Any]], reserva: list[list[Any]]) -> str:
        """O formulário escondido com que o tela.js pergunta, de tempos em tempos, quais das compras de fora têm o documento."""
        selo = selar(self.segredo, {"u": self.usuario_id, "t": self.tipo, "f": self.forma, "k": compras, "r": reserva})
        return f'<form method="post" action="{_e(self.base)}{ROTA}" data-conferir hidden>{self.escondidos("conferir", lista=selo)}</form>'

    def procura_de_fora(self, motivo: str, sozinha: bool, depois_da_lista: bool = False) -> str:
        """O pedaço que busca em outros órgãos. `sozinha` faz a busca assim que a página abre (tela.js), e com `depois_da_lista` ela espera a lista de Contagem se completar. Sem JavaScript, é um botão. O lugar dos cartões fica
        guardado enquanto a busca corre, para nada do que está abaixo andar quando eles entram."""
        botao = f"Procurar {self.documento} em outros órgãos" if motivo == "falta_o_documento" else "Procurar em outros órgãos"
        return (f'<form id="de-fora" class="de-fora" method="post" action="{_e(self.base)}{ROTA}" data-de-fora="{"depois" if depois_da_lista else "ja" if sozinha else "clique"}" data-falhou="{_e(FORA_SEM_RESPOSTA)}">'
                f'{self.escondidos("de_fora", texto=self.texto, motivo=motivo, nomes=_nomes_no_campo(self.segredo, self.texto_para_fora, self.nomes()))}'
                f'<div class="lugar-dos-cartoes" hidden><p class="espera" role="status" data-frases="{_e(json.dumps(FRASES_DA_ESPERA_DE_FORA, ensure_ascii=False))}">{icone("search")}'
                f'<span>{_e(ESPERA_DE_FORA)}</span></p><div aria-hidden="true">{_cartoes_por_vir(self.tipo)}<div class="pilha">{self._lugar_da_frase()}</div><div class="botoes"><span class="br-button secondary small mostrar">&nbsp;</span></div>'
                '<div class="acoes"><span class="br-button primary">&nbsp;</span></div></div></div>'
                f'<button class="br-button secondary" type="submit">{_e(botao)}</button></form>')

    def seguir_sem_modelo(self, so_o_documento: bool) -> str:
        """O formulário escondido do botão Escrever sem modelo que aparece com a frase de que nenhuma serve. Quando a busca de fora era só para este documento, ele também é."""
        return (f'<form id="fora-sem-modelo" method="post" action="{_e(self.base)}{ROTA}" hidden>'
                f'{self.escondidos("sem_modelo", texto=self.texto, **({"so_o_documento": "1"} if so_o_documento else {}))}</form>')

    def pergunta_das_relacoes(self, lista: dict[str, Any], ditas: dict[str, str]) -> str:
        """O formulário escondido com que o tela.js pede a etiqueta das compras de Contagem que a busca ainda não disse. Sem nenhuma a dizer, ele não existe."""
        faltam = [[c["chave_compra"], corta_sem_cpf(_objeto(c), TAMANHO_DO_OBJETO)] for c in lista["compras"] if c["chave_compra"] not in ditas]
        if not faltam:
            return ""
        selo = selar(self.segredo, {"u": self.usuario_id, "x": self.texto_para_fora, "q": faltam, "m": lista["modelo_disse"]})
        return f'<form method="post" action="{_e(self.base)}{ROTA}" data-relacoes hidden>{self.escondidos("relacoes", lista=selo)}</form>'

    def lista_por_vir(self, ja_esperou_s: float = 0.0) -> str:
        """O que fica no lugar da lista até ela chegar. O tela.js envia este formulário assim que a página abre. `ja_esperou_s` é quanto a pessoa já
        esperou desde o clique, e sai das frases e dos 20 segundos da espera."""
        ja = f' data-ja-esperou="{ja_esperou_s:.1f}"' if ja_esperou_s else ""
        return (f'<form method="post" action="{_e(self.base)}{ROTA}" data-lista{ja} aria-label="Compras parecidas">'
                f'{self.escondidos("buscar", texto=self.texto)}'
                '<button class="br-button primary" type="submit">Procurar compras parecidas</button></form>')

    def pedaco_de_fora(self, motivo: str, achadas: dict[str, Any]) -> str:
        if achadas["situacao"] == "falhou":
            return self.procura_de_fora(motivo, False)      # o tela.js pede de novo sozinho, e só depois diz no lugar o que houve (data-falhou)
        so_o_documento = self.so_o_documento or motivo == "falta_o_documento"
        if not achadas["compras"]:
            return (f'<section id="de-fora" class="de-fora"><div>{_aviso("Também não encontramos compras parecidas em outros órgãos.")}<div data-sinal><div class="pilha" role="status">'
                    f'{NADA_SERVE}</div><div class="botoes">{SEGUIR_SEM_MODELO}</div></div>{self.seguir_sem_modelo(so_o_documento)}</div></section>')
        aviso, titulo = "", "Compras parecidas de outros órgãos"
        if achadas["so_proximas"]:
            aviso, titulo = _aviso("Também não encontramos compras parecidas em outros órgãos.", "As compras abaixo são só as mais próximas."), "As mais próximas em outros órgãos"
        return (f'<section id="de-fora" class="de-fora" aria-labelledby="h-fora"><div>{aviso}<h2 id="h-fora" class="h-mini">{titulo}</h2>'
                + self.formulario_da_lista(achadas, "outro_orgao", so_o_documento)
                + self.conferencia(_para_conferir(achadas["compras"]), _para_conferir(achadas["reserva"])) + self.seguir_sem_modelo(so_o_documento) + "</div></section>")

    def corpo_da_lista(self, lista: dict[str, Any], tem_de_fora: bool) -> str:
        """A frase escondida diz a que pedido a lista responde. O tela.js a mostra quando uma busca nova não volta e esta lista continua na tela."""
        antiga = f'<p class="lista-antiga" role="status" hidden>{_e(LISTA_ANTIGA.format(self._limpo(sem_cpf(_a_vista(self.texto)))))}</p>' if lista["compras"] else ""
        antiga += procurando_por(self.texto_para_fora, self._limpo(self.texto))
        ditas = _ja_ditas(lista)
        compras = [{**c, "relacao": ditas.get(c["chave_compra"])} for c in lista["compras"]]
        return antiga + self._avisos_e_cartoes({**lista, "compras": compras}, tem_de_fora) + ("" if lista.get("falta_completar") else self.pergunta_das_relacoes(lista, ditas))

    def _avisos_e_cartoes(self, lista: dict[str, Any], tem_de_fora: bool) -> str:
        completou = lista.get("completou", False)      # a lista já está na tela, com as que chegaram agora no fim dela: só falta o que vem depois
        cartoes = self.formulario_da_lista(lista, "contagem", self.so_o_documento) if lista["compras"] and not completou else ""
        topo = ""
        if self.falta_na_escolhida and not completou:
            topo = _aviso(f"A compra escolhida não tem {self.documento} que sirva de modelo.",
                          f'Escolha outra só para esse documento. A escolhida continua valendo para os outros: {_objeto(self.p["estado"]["escolha"])[:160]}')
        # com a lista já na tela, o aviso entra no lugar que a espera guardou, numa frase (_lugar_do_resto)
        dizer = (lambda titulo, texto="": f'<p class="ajuda">{_e(" ".join(filter(None, (titulo, texto))))}</p>') if completou else _aviso
        if lista.get("falta_completar"):       # o aviso só se sabe com a lista inteira. O lugar dos outros órgãos já nasce guardado, porque há menos de 3 compras na tela
            fora = self.procura_de_fora("falta_o_documento" if self.falta_na_escolhida else "sem_parecida", True, True) if tem_de_fora and cartoes else ""
            return (f'{topo if cartoes else ""}<section aria-labelledby="h-contagem"><h2 id="h-contagem" class="h-mini">As mais parecidas em Contagem</h2>{cartoes}'
                    f"{self.pergunta_do_resto(lista)}</section>{fora}")
        if lista["modelo_disse"] in ("parecida", "nenhuma"):
            fora = self.procura_de_fora("falta_o_documento" if self.falta_na_escolhida else "sem_parecida", True) if tem_de_fora else ""
            perto = f'<section aria-labelledby="h-perto"><h2 id="h-perto" class="h-mini">As mais próximas em Contagem</h2>{cartoes}</section>' if cartoes else ""
            aviso = (dizer("Não encontramos uma compra igual em Contagem.", f"As mais próximas estão {'acima' if completou else 'abaixo'}.") if lista["modelo_disse"] == "parecida"
                     else dizer("Não encontramos compras parecidas em Contagem."))
            return topo + aviso + fora + perto
        selecionada = next((c for c in lista["compras"] if c["chave_compra"] == self.marcada(lista)), None)
        poucas = tem_de_fora and len(lista["compras"]) < QUANTAS and lista["modelo_disse"] != RELIDA      # as de outros órgãos completam a lista, sem clique
        # na lista do Trocar não se sabe se o modelo achou só parecidas: sem sugerida, a oferta fica, sem aviso
        fora = self.procura_de_fora("sem_parecida", False) if tem_de_fora and lista["modelo_disse"] == RELIDA and lista["sugerida"] is None else ""
        if not any(self.tipo in c["documentos"] for c in lista["compras"]):
            topo += dizer(f"Nenhuma destas compras de Contagem tem {self.documento}.", PODE_SEGUIR if tem_de_fora else "")
            fora = self.procura_de_fora("falta_o_documento", False) if tem_de_fora else ""
        elif selecionada is not None and self.tipo not in selecionada["documentos"]:
            # o tela.js esconde este aviso quando a pessoa marca outra compra, e a oferta fica
            aviso = dizer(f"A compra selecionada não tem {self.documento}.",
                           "Você pode escolher outra da lista" + (" ou procurar em outros órgãos." if tem_de_fora else "."))
            topo += f'<div data-da-selecionada="{_e(selecionada["chave_compra"])}">{aviso}</div>'
            fora = self.procura_de_fora("falta_o_documento", False) if tem_de_fora else ""
        fora = self.procura_de_fora("falta_o_documento" if fora else "sem_parecida", True) if poucas else fora
        if completou:
            return topo + fora
        return f'{topo}{fora}<section aria-labelledby="h-contagem"><h2 id="h-contagem" class="h-mini">As mais parecidas em Contagem</h2>{cartoes}</section>'

    def escolha_feita(self, tem_de_fora: bool) -> str:
        estado = self.p["estado"]
        # o modelo de um documento já enviado ou aprovado não muda, e o botão fica apagado
        pode = etapas_da_compra.pode_escolher_o_modelo(self.cascata["usuario"], self.ler_compra(), self.tipo)
        trocar = (f'<div class="acoes"><a class="br-button secondary" href="{_e(self.base + self.endereco(trocar="1"))}">Trocar</a></div>' if pode else
                  '<div class="acoes"><button class="br-button secondary" type="button" disabled>Trocar</button></div>')
        if estado["situacao"] == "sem_modelo":
            return _aviso("Este processo segue sem compra de modelo.") + trocar
        e = estado["escolha"]
        falta = "" if estado["tem_o_documento"] else f'<p class="ajuda">Ela não tem {_e(self.documento)}.</p>'
        fora = self.procura_de_fora("falta_o_documento", False) if falta and tem_de_fora else ""
        if e["origem"] == "outro_orgao" and tem_de_fora:      # quem escolheu antes de o sistema abrir o documento dela fica sabendo aqui
            falta = f'<p class="documentos" data-documento="{_e(e["chave_compra"])}"><span class="pilha">{_do_documento(None, self.tipo)}</span></p>{self.conferencia(_para_conferir([e]), [])}'
        return (f'{_aviso("Compra escolhida como modelo.")}<section class="bloco"><h2>{_e(_objeto(e))}</h2><p>{_e(e["orgao"])}</p>{falta}</section>'
                f"{trocar}{fora}")

    def inteira(self, corpo: str, erro: str = "", com_sem_modelo: bool = True) -> str:
        proc = self.p["processo"]
        forma = ""
        if formas_do_documento.tem_regra(self.tipo):
            forma = visual._campo_select("cp-forma", "forma", "Como esta compra vai ser feita",
                                         [("", "Ainda não sei"), *formas_do_documento.GRUPOS.items()], self.forma or "")
        procurar = (f'<form class="procurar" method="post" action="{_e(self.base)}{ROTA}" aria-label="Mudar o pedido">'
                    + self.escondidos("buscar").replace(f'<input type="hidden" name="forma" value="{_e(self.forma)}">', "")
                    + f'<div class="br-input"><label for="cp-texto">O que você quer comprar</label><textarea id="cp-texto" name="texto" rows="2" '
                      f'maxlength="{TAMANHO_DO_TEXTO}" required>{_e(_a_vista(self.texto))}</textarea></div>{forma}'
                      '<button class="br-button secondary" type="submit">Procurar de novo</button></form>')
        linhas, lidas = self.p.get("linhas", 0), self.p.get("linhas_lidas", 0)
        if lidas < linhas and _a_vista(self.texto) == _a_vista(self.p["texto"]):      # a pessoa ainda não escreveu outro texto na caixa
            procurar += _aviso(f"A procura leu as primeiras {lidas} das {linhas} linhas do pedido.", "Para procurar pelas outras, escreva o nome delas na caixa e clique em Procurar de novo.")
        sem = (f'<form method="post" action="{_e(self.base)}{ROTA}">{self.escondidos("sem_modelo", texto=self.texto)}'
               '<button class="br-button secondary" type="submit">Escrever sem modelo</button></form>') if com_sem_modelo else ""
        from contato import tela_da_compra
        compra = self.ler_compra()
        return tela_da_compra.moldura(
            "Compras parecidas",
            (visual.aviso_certo(tela_da_compra.AVISOS[self.pedido_completo].format(proc["referencia"]), tira="feito") if self.pedido_completo else "")
            + f'<div class="titulo-pagina"><h1>Compras parecidas</h1></div>\n<p class="sub">{_e(proc["referencia"])}: {_e(proc["titulo"])}</p>\n'
            f'<p class="sub">Documento da vez: {_e(self.documento)}</p>\n{_aviso(erro, "", "danger") if erro else ""}\n{procurar}\n{CARREGANDO}\n{self.na_lista(corpo, com_sem_modelo)}\n'
            # depois das compras que já existem, e sempre à vista: a barra fica no pé da janela enquanto a lista rola
            f'<div class="acoes rodape-da-escolha">{COMO_SEM_MODELO if com_sem_modelo else ""}{sem}{tela_da_compra.botao_de_voltar(self.base, compra, self.de)}</div>',
            base=self.base, cascata=self.cascata, compra=compra, aqui="modelo")


# a busca que passou de 20 segundos: o sistema segue procurando sozinho, e a página diz o que está acontecendo, no alto da lista
CONTINUA_PROCURANDO = "A busca está demorando, e o sistema continua procurando."
PAROU_DE_PROCURAR = "As compras deste pedido ainda não chegaram. O seu pedido está guardado."
SEGUE_COM_A_LISTA = "Você pode seguir com as compras desta lista."
MUDOU_O_TEXTO = "Você mudou o texto. As compras desta lista são as da procura anterior."
FORA_SEM_RESPOSTA = "O sistema pediu as compras de outros órgãos mais de uma vez, e elas não chegaram. O seu pedido está guardado."
CHEGOU_DEPOIS, VER_AS_QUE_CHEGARAM = "As compras do seu pedido chegaram.", "Ver as compras que chegaram"
CARREGANDO = (f'<div id="carregando" class="carregando" hidden data-continua="{_e(CONTINUA_PROCURANDO)}" data-parou="{_e(PAROU_DE_PROCURAR)}" data-segue="{_e(SEGUE_COM_A_LISTA)}" data-mudou="{_e(MUDOU_O_TEXTO)}" '
              f'data-chegou="{_e(CHEGOU_DEPOIS)}" data-ver="{_e(VER_AS_QUE_CHEGARAM)}"><p class="espera" role="status">{icone("search")}<span></span></p>'
              f'<div class="cartoes-por-vir" aria-hidden="true" data-frases="{_e(json.dumps(FRASES_DA_ESPERA, ensure_ascii=False))}"><i></i><i></i><i></i></div></div>')
# o que o tela.js põe no lugar da tabela de processos assim que a pessoa clica em Compras parecidas, até a página chegar
MOLDE_DA_ESPERA = f'<template id="molde-compras-parecidas"><div class="titulo-pagina"><h1>Compras parecidas</h1></div>{CARREGANDO}</template>'
LISTA_ANTIGA = "As compras abaixo respondem ao pedido “{}”."
# no alto da lista, quando o documento já tem escolha
ESCOLHA_ATUAL = "A sua escolha atual é {}. Ela continua valendo até você trocar."
SEM_MODELO_ATUAL = "A sua escolha atual é escrever sem modelo. Ela continua valendo até você trocar."
# o que se soube do documento das compras de fora, logo abaixo dos cartões, com o documento da vez no lugar das chaves. Quando outra compra o tem, a frase diz se ela é da
# mesma coisa ou só parecida, e quantas são. A "outra" é para quando uma parecida à vista já tem, ou quando o portal não deixou abrir alguma das que estão à vista: aí não se
# diz que nenhuma tem
CONFERINDO = "Nenhuma destas compras tem {} que sirva de modelo. Ainda estamos conferindo outras."
CONFERINDO_MAIS = "Ainda estamos conferindo outras compras."
ACHOU = {"igual": "Nenhuma destas compras tem {} que sirva de modelo. Achamos outra da mesma coisa que tem.",
         "igual-n": "Nenhuma destas compras tem {} que sirva de modelo. Achamos outras {n} da mesma coisa que têm.",
         "parecida": "Nenhuma destas compras tem {} que sirva de modelo. Achamos uma parecida que tem.",
         "parecida-n": "Nenhuma destas compras tem {} que sirva de modelo. Achamos {n} parecidas que têm.",
         "outra": "Achamos outra compra com {} que serve de modelo.",
         "outra-n": "Achamos outras {n} compras com {} que serve de modelo."}
MOSTRAR = "Pôr na lista"
# o fim da procura, quando nenhuma de fora serve (Ramon, 26/12/2026): se uma de Contagem tem o documento e serve, a frase aponta para ela. O botão fica junto da frase, porque o do
# rodapé está longe, e a página da escolha feita não tem um
NADA_SERVE_NENHUMA = "Não achamos uma compra que sirva de modelo para este pedido. Você pode escrever sem modelo."
SO_CONTAGEM_SERVE = "Nenhuma compra de outro órgão serve de modelo para este pedido. Você pode usar uma de Contagem, abaixo, ou escrever sem modelo."
NADA_SERVE = "".join(f'<p class="ajuda nada-serve" data-quando="{quando}" hidden>{_e(frase)}</p>' for quando, frase in (("nada", NADA_SERVE_NENHUMA), ("so-contagem", SO_CONTAGEM_SERVE)))
COMO_SEM_MODELO = '<p>Nenhuma serve? O sistema também escreve só com o seu pedido e as exigências da lei.</p>'
# sem nenhuma parecida, escrever sem modelo é a única opção, e o compra.css põe este botão em destaque (Ramon, 27/12/2026)
SEGUIR_SEM_MODELO = '<button class="br-button secondary small mostrar" type="submit" form="fora-sem-modelo" data-quando="nada so-contagem" hidden>Escrever sem modelo</button>'
# o botão de continuar das compras de fora, com e sem compra selecionada, e o que o navegador diz a quem o aperta sem escolher
CONTINUAR_COM_ESTA = "Continuar com esta"      # em cada cartão, ao lado de Abrir esta compra: quem já sabe qual quer não precisa abrir (26/12/2026)
CONTINUAR, ESCOLHA_UMA, SEM_ESCOLHA = "Continuar com a selecionada", "Escolha uma compra", "Escolha uma compra para continuar."
RELIDA = "relida"                        # a lista do Trocar: o que o modelo disse não fica gravado, só a sugerida
PODE_SEGUIR = "Você pode seguir com uma delas ou procurar em outros órgãos."
VER_MAIS = ("Ver mais 1 compra", "Ver mais {} compras")
COMPLETANDO = "Procurando também as compras que têm outro nome para a mesma coisa."
PROCURANDO_OUTRO_NOME = "Procurando as compras que têm outro nome para a mesma coisa."      # quando nenhuma apareceu ainda
ESPERA_DE_FORA = f"{UM_MOMENTO} em outros órgãos."
# a frase muda nos mesmos segundos da espera de Contagem
FRASES_DA_ESPERA_DE_FORA = ((0, ESPERA_DE_FORA), FRASES_DA_ESPERA[1], (10, "Ainda procurando compras parecidas em outros órgãos."), FRASES_DA_ESPERA[3])


def _aviso(titulo: str, texto: str = "", classe: str = "info") -> str:
    ruim = classe == "danger"
    return (f'<div class="br-message {classe}" role="{"alert" if ruim else "status"}"><div class="icon">{icone("x" if ruim else "info")}</div>'
            f'<div class="content"><span class="message-title">{_e(titulo)}</span>{f"<span>{_e(texto)}</span>" if texto else ""}</div></div>')


def _para_conferir(compras: list[dict[str, Any]]) -> list[list[Any]]:
    """Cada compra de fora como [chave, objeto, o portal diz a forma?, a relação com o pedido]. A relação é None quando o modelo não a disse."""
    return [[c["chave_compra"], corta_sem_cpf(str(c.get("objeto") or ""), TAMANHO_DO_OBJETO), int(bool(c.get("forma_sabida"))), c.get("relacao")] for c in compras]


def _nomes_no_campo(segredo: str, pedido: str, nomes: dict[str, Any] | None) -> str:
    """Os nomes que o modelo disse para o pedido, num campo do formulário, assinados junto com ele. Eles guiam a busca de fora, e a resposta dela serve depois aos colegas que pedem o mesmo."""
    return selar(segredo, {"pedido": para_o_modelo(pedido), "nomes": nomes["nomes"], "comum": nomes["comum"]}) if nomes else ""


def _nomes_do_campo(segredo: str, pedido: str, campo: str) -> dict[str, Any] | None:
    """Os nomes do campo, só quando o modelo os disse para este mesmo pedido. O campo trocado, e o que saiu da página de outro pedido, valem como vazios: a função dos outros órgãos pergunta."""
    selo = abrir_selo(segredo, campo)
    return {"nomes": selo["nomes"], "comum": selo["comum"], "nomes_do_modelo": True} if selo and selo.get("pedido") == para_o_modelo(pedido) else None


def _a_vista(texto: str) -> str:
    """O pedido de vários itens, como a pessoa o lê: separado por vírgula. A busca e a pergunta ao modelo continuam com o texto que compras_para_escolher monta, e por isso a lista não muda."""
    return re.sub(r"\s*;\s*", ", ", texto)


def _objeto(c: dict[str, Any]) -> str:
    return ETIQUETA_DO_PORTAL.sub("", " ".join(str(c.get("objeto") or "").split())) or "Objeto não informado"


def _reais(valor: Any) -> str | None:
    return visual.reais_com_casas(valor) if isinstance(valor, (int, float)) and valor > 0 else None


def _valor(c: dict[str, Any]) -> str:
    estimado, final = _reais(c.get("valor_estimado")), _reais(c.get("valor_final"))
    return f"{estimado} (estimado)" if estimado else f"{final} (final)" if final else "Valor não informado"


def _forma(c: dict[str, Any]) -> str:
    return str(c.get("modalidade_nome") or "Modalidade não informada") + (", registro de preços" if c.get("registro_preco") == 1 else "")


def _dia(texto: Any) -> str | None:
    achado = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(texto or ""))
    return f"{achado[3]}/{achado[2]}/{achado[1]}" if achado else None


# o que o modelo disse de cada compra de outro órgão, em palavras (24/12/2026). Sem a resposta dele, o cartão sai sem a etiqueta
DA_RELACAO = {"igual": ("ok", "check", "Mesma coisa que o pedido"), "parecida": ("info", "info", "Parecida com o pedido"), "nenhuma": ("warn", "x", "Sem relação com o pedido")}


def _etiqueta(classe: str, ic: str, texto: str, atributos: str = "") -> str:
    return f'<span class="br-tag sit {classe}"{atributos}>{icone(ic, "ic mini")}<span>{_e(texto)}</span></span>'


def _do_documento(tem: bool | None, tipo: str, relacao: str | None = None) -> str:
    """As etiquetas do documento da compra de fora, com só a que vale à vista: tem, não tem (Decisão 203), ou nenhuma, quando o sistema ainda não a abriu. Aí o
    tela.js mostra a de espera, pergunta de tempos em tempos e troca por uma das outras. A que o portal não deixou abrir diz que não deu para ver.
    Só a que é a mesma coisa que o pedido ou parecida diz que o documento serve de modelo (Ramon, 26/12/2026)."""
    nome = TIPOS[tipo].lower()
    serve = " que serve de modelo" if relacao in ("igual", "parecida") else ""
    return "".join(_etiqueta(classe, ic, texto, f' data-quando="{quando}"{"" if vale is tem and tem is not None else " hidden"}') for quando, vale, classe, ic, texto in (
        ("sim", True, "ok", "check", f"Com {nome}{serve}"), ("nao", False, "warn", "info", f"Sem {nome} que sirva de modelo"),
        ("vendo", None, "mute", "search", f"Vendo se tem {nome}"), ("falhou", None, "mute", "info", f"Não deu para ver se tem {nome}")))


def _da_relacao(relacao: str | None) -> str:
    """As etiquetas da relação da compra de Contagem com o pedido, com só a que vale à vista. Enquanto ela não se sabe, nenhuma aparece, e o lugar fica guardado: a resposta do
    modelo chega depois dos cartões (tela.js), e nada anda. É a última da linha, para o cartão sem ela ficar como sempre foi."""
    as_tres = (_etiqueta(classe, ic, texto, f' data-qual="{qual}"{"" if qual == relacao else " hidden"}') for qual, (classe, ic, texto) in DA_RELACAO.items())
    return f'<span class="pilha" data-lugar-da-relacao>{"".join(as_tres)}</span>'


def _etiquetas(c: dict[str, Any], tipo: str) -> str:
    if c["documentos"] is None:      # de outro órgão
        relacao, tem = _etiqueta(*DA_RELACAO[c["relacao"]]) if c.get("relacao") in DA_RELACAO else "", c.get("tem_o_documento")
        return (f'<p class="documentos" data-documento="{_e(c["chave_compra"])}" data-tem="{"" if tem is None else "sim" if tem else "nao"}">'
                f'{relacao}<span class="pilha">{_do_documento(tem, tipo, c.get("relacao"))}</span></p>')
    falta = "" if tipo in c["documentos"] else _etiqueta("warn", "info", f"Sem {TIPOS[tipo].lower()}")
    # quando a busca disse que nenhuma de Contagem serve, o alto da página já diz isso, e o cartão sai sem a etiqueta: 7 dos 10 erros dela vinham dessas páginas (26/12/2026)
    da_relacao = "" if c.get("relacao") == "nenhuma" else _da_relacao(c.get("relacao"))
    return f'<p class="documentos">{falta}{"".join(_etiqueta("ok" if t == tipo else "mute", "check", n) for t, n in TIPOS.items() if t in c["documentos"])}{da_relacao}</p>'


def _aberta(c: dict[str, Any], tipo: str) -> str:
    """A compra aberta, para decidir sem ler o documento inteiro."""
    documentos = ", ".join(f"{TIPOS[t]} ({n} {'página' if n == 1 else 'páginas'})" for t, n in (c["documentos"] or {}).items())
    ficha = "".join(f"<dt>{nome}</dt><dd>{_e(valor)}</dd>" for nome, valor in (
        ("Objeto", _objeto(c)), ("Processo", c.get("processo")), ("Publicada em", _dia(c.get("publicada_em"))), ("Base legal", c.get("amparo_legal")),
        ("Situação", c.get("situacao")), ("Valor estimado", _reais(c.get("valor_estimado"))), ("Valor final", _reais(c.get("valor_final"))),
        ("Documentos", documentos)) if valor)
    comeco = ""
    if c.get("comeco"):
        comeco = f'<h3 class="h-mini">Começo do documento: {_e(TIPOS[tipo].lower())}</h3><pre class="comeco">{_e(c["comeco"])}</pre>'
    elif c["documentos"] is not None:
        comeco = f'<p class="ajuda">Esta compra não tem {_e(TIPOS[tipo].lower())} separado na nossa base.</p>'
    link = str(c.get("link_do_portal") or "")
    portal = (f'<p><a href="{_e(link)}" target="_blank" rel="noopener noreferrer">Abrir no portal nacional</a></p>'
              if link.startswith("https://pncp.gov.br/") else "")
    return f"<dl>{ficha}</dl>{comeco}{portal}"


def _so_o_lugar(html: str) -> str:
    """O mesmo HTML com cada texto num atributo, que o tela.css desenha: ele ocupa o lugar de sempre, e ninguém o lê nem o acha na página."""
    return re.sub(r"<span([^>]*)>([^<>]+)</span>", r'<span\1 data-texto="\2"></span>', html)


def _cartoes_por_vir(tipo: str) -> str:
    """Três cartões vazios, da altura dos de verdade com o título em duas linhas: o lugar deles enquanto a busca de fora corre."""
    linhas = "<span>Prefeitura Municipal de Conceição do Mato Dentro - Conceição do Mato Dentro - MG</span><span>00000/2026 · Concorrência eletrônica, registro de preços · R$ 000.000.000,00 (estimado)</span>"
    etiquetas = _etiquetas({"chave_compra": "", "documentos": None, "relacao": "igual"}, tipo).replace("data-documento", "data-vazia")
    cartao = (f'<li class="vazia"><input type="radio" disabled><label><strong>&nbsp;<br>&nbsp;</strong>{linhas}</label>{etiquetas}'
              f'<div class="do-cartao"><span class="abrir">Abrir esta compra</span><span class="br-button secondary small">{CONTINUAR_COM_ESTA}</span></div></li>')
    return f'<ol class="compras-parecidas">{_so_o_lugar(cartao) * QUANTAS}</ol>'


def _cartoes(lista: dict[str, Any], tipo: str, grupo: str, marcada: str | None, depois_de: int = 0) -> str:
    saida, reserva = "", lista.get("reserva", [])       # a de reserva sai escondida, e o tela.js decide quais delas aparecem
    for n, c in enumerate([*lista["compras"], *reserva], depois_de + 1):
        id_ = f"{grupo}-{n}"
        numero = f'{c["numero_da_compra"]}/{c["ano_da_compra"]}' if c.get("numero_da_compra") else str(c["ano_da_compra"])
        de_quem = " - ".join(x for x in (c.get("orgao"), c.get("onde")) if x) if c["documentos"] is None else c.get("secretaria") or ""
        publicacoes = f'<span>Esta compra tem {c["publicacoes"]} publicações no portal.</span>' if c.get("publicacoes", 1) > 1 else ""
        relacao = f' data-relacao="{_e(c["relacao"])}"' if c.get("relacao") else ""
        relacao += " data-com-documento" if tipo in (c["documentos"] or {}) else ""      # a de Contagem que pode servir de modelo, se nenhuma de fora servir
        saida += (
            f'<li class="compra"{relacao}{" hidden" if n - depois_de > len(lista["compras"]) else ""}><input type="radio" data-falta="{_e(SEM_ESCOLHA)}" id="{id_}" name="escolha" value="{_e(c["chave_compra"])}"'
            f'{" checked" if c["chave_compra"] == marcada else ""} required>'
            f'<label for="{id_}"><strong>{_e(_objeto(c))}</strong>{f"<span>{_e(de_quem)}</span>" if de_quem else ""}'
            f'<span>{_e(numero)} · {_e(_forma(c))} · {_e(_valor(c))}</span>{publicacoes}</label>{_etiquetas(c, tipo)}'
            f'<div class="do-cartao"><details name="{grupo}"><summary><span class="abre">Abrir esta compra</span><span class="fecha">Voltar para a lista</span></summary>'
            f'<div class="aberta">{_aberta(c, tipo)}</div></details>'
            f'<button class="br-button secondary small" type="submit" name="seguir_com" value="{_e(c["chave_compra"])}" formnovalidate>{CONTINUAR_COM_ESTA}</button></div></li>')
    return f'<ol class="compras-parecidas">{saida}</ol>'


def _ja_ditas(lista: dict[str, Any]) -> dict[str, str]:
    """{chave: relação} do que a busca de Contagem já disse, para a etiqueta do cartão não se contradizer com o aviso do alto: a sugerida é a mesma coisa que o pedido, a primeira é
    parecida quando o modelo só achou parecida, e nenhuma tem relação com ele quando o modelo recusou todas. Aí o cartão sai sem a etiqueta, e a relação fica só no atributo, que a
    frase de que nada serve lê (tela.js)."""
    chaves, disse = [c["chave_compra"] for c in lista["compras"]], lista["modelo_disse"]
    da_lista = {k: "parecida" if qual == "igual" and k != lista["sugerida"] and disse != "escolheu" else qual for k, qual in (lista.get("relacoes") or {}).items()}
    return dict.fromkeys(chaves, "nenhuma") if disse == "nenhuma" else da_lista | dict.fromkeys(chaves[:1], "parecida") if disse == "parecida" else da_lista | {k: "igual" for k in chaves if k == lista["sugerida"]}


# ---------- as rotas ----------

def _lista_da_troca(tela: Any, pg: _Pagina, fonte: Any) -> dict[str, Any] | None:
    """As compras que estavam na tela na hora da escolha, ou None quando a página tem de buscar."""
    escolha = pg.p["estado"]["escolha"] or {}
    if escolha.get("origem") != "contagem":
        return None
    try:
        lista = fonte.compras_mostradas(pg.usuario_id, pg.processo, pg.tipo, pg.p["processo"]["secretaria"], pg.forma)
    except tela.FonteIndisponivel as falha:
        print(para_o_log(f"[tela-do-piloto] compras da troca: {para_o_log(falha)[:200]}"), file=sys.stderr, flush=True)
        return None
    return {"compras": lista["compras"], "sugerida": lista["sugerida"], "modelo_disse": RELIDA} if lista["compras"] else None


def _conferir(tela: Any, campos: dict[str, str], usuario_id: int, segredo: str) -> dict:
    """O que o sistema já sabe do documento das compras de fora que estão na tela, em JSON, para o tela.js: {chave: tem ou não tem}, com null na que não abriu.
    A que falta não aparece. "escolha" é a que a página pode selecionar, assim que a função a diz (conferidas).
    Enquanto falta saber de alguma, a pergunta de vez ímpar, que o tela.js manda a cada 6 s, manda preparar de novo, porque só uma preparação roda por vez, a de outra pessoa podia estar na
    frente, e cada volta abre só as que cabem no tempo dela. As de reserva só faltam enquanto nenhuma das 3 que são a mesma coisa que o pedido tem o documento. A lista vem
    assinada, e por isso a pergunta não passa pelo banco."""
    selo, funcao = abrir_selo(segredo, campos.get("lista", "")), os.environ.get(VARIAVEL_FUNCAO_DE_FORA, "")
    if not funcao or selo is None or selo.get("u") != usuario_id or not selo.get("k"):
        return tela._resposta(400, "{}", extra={"content-type": "application/json"})
    tem, escolha = conferidas(funcao, [*selo["k"], *selo["r"]], selo["t"], selo.get("f"), na_tela=selo["k"])
    quantas = lambda compras: sum(tem.get(c[0]) is True for c in compras)  # noqa: E731
    basta = quantas(_iguais(selo["k"])) or quantas(selo["r"]) >= QUANTAS
    falta = any(c[0] not in tem for c in selo["k"]) or (not basta and any(c[0] not in tem for c in selo["r"]))
    if falta and re.fullmatch(r"\d{1,3}", campos.get("vez", "")) and int(campos["vez"]) % 2 == 1:
        adiantar_os_textos(funcao, selo["k"], selo["t"], selo["r"], selo.get("f"))
    return tela._resposta(200, json.dumps({**tem, **({"escolha": escolha} if escolha else {})}), extra={"content-type": "application/json"})


def _relacoes(tela: Any, campos: dict[str, str], fonte: Any, usuario_id: int, segredo: str) -> dict:
    """A etiqueta das compras de Contagem que a busca ainda não disse, em JSON, para o tela.js: {chave: igual, parecida ou nenhuma}. Se o modelo não responde, volta vazio, e o
    cartão fica como estava. A que o modelo chama de igual sai como parecida quando a busca disse que não há uma igual, porque o aviso do alto diz isso. A lista vem assinada, e
    o banco só diz o que o modelo já respondeu destas mesmas palavras: a relação guardada não é perguntada de novo."""
    from contato import juiz_da_base_de_leitura as juiz, respostas_guardadas
    selo = abrir_selo(segredo, campos.get("lista", ""))
    if selo is None or selo.get("u") != usuario_id or not selo.get("q"):
        return tela._resposta(400, "{}", extra={"content-type": "application/json"})
    nomes, medida = {c[0]: juiz.chave_da_relacao(selo["x"], c[1]) for c in selo["q"]}, {"custo_usd": 0.0, "ms": 0.0}

    def perguntar(faltam: list[str]) -> dict[str, Any]:
        """Uma pergunta por texto: duas compras com o mesmo objeto têm a mesma resposta. Sem o modelo, só as guardadas voltam."""
        uma = {nomes[c[0]]: {"chave": c[0], "objeto": c[1]} for c in selo["q"] if nomes[c[0]] in faltam}
        try:
            r = tela.dizer_as_relacoes(selo["x"], list(uma.values()))
        except juiz.ErroDoJuiz as erro:
            print(para_o_log(f"[tela-do-piloto] etiquetas de Contagem: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
            return {}
        medida.update(custo_usd=r["custo_usd"], ms=r["ms"])
        return _para_guardar(r, {nome: c["chave"] for nome, c in uma.items()})
    ditas_por_nome = respostas_guardadas.perguntar_uma_vez("relacao", list(nomes.values()), perguntar, fonte.respostas_guardadas(usuario_id))
    relacao = {k: ditas_por_nome[nome][0]["relacao"] for k, nome in nomes.items() if nome in ditas_por_nome}
    guardadas = sum(de_onde == respostas_guardadas.GUARDADA for _, de_onde in ditas_por_nome.values())
    print(para_o_log(f"[tela-do-piloto] etiquetas de Contagem: {json.dumps({'ditas': len(relacao), 'guardadas': guardadas, **medida})}"), flush=True)
    ditas = {k: juiz.PARECIDA if qual == juiz.IGUAL and selo.get("m") == "parecida" else qual for k, qual in relacao.items()}
    return tela._resposta(200, json.dumps(ditas), extra={"content-type": "application/json"})


def quanto_passou(campos: dict[str, str], sem_dizer: float = 0.0) -> float:
    """Quantos segundos a pessoa já esperou desde o clique, que o tela.js manda em `passou`. Depois do prazo o banco esteve fora do ar, e a busca começa outra vez do zero."""
    passou = float(campos["passou"]) if re.fullmatch(r"\d{1,4}(\.\d{1,3})?", campos.get("passou", "")) else sem_dizer
    return passou if passou < PRAZO_DA_BUSCA_S else 0.0


def _completar(tela: Any, pg: _Pagina, fonte: Any, campos: dict[str, str], tem_de_fora: bool, adiantada: Any, nomes: Any, inicio: float) -> dict:
    """O resto da lista que já está na tela, em JSON, para o tela.js: os cartões novos, que entram no fim dela, a assinatura da lista inteira e o que vem depois dela (o aviso e a
    busca em outros órgãos). O que está na tela não muda. A assinatura da lista mostrada diz quais são, e o texto do pedido é o dela. Quando a primeira parte saiu sem nenhuma compra,
    volta a lista inteira ("inteira"), que entra no lugar da espera."""
    selo = abrir_selo(pg.segredo, campos.get("lista", ""))
    if selo is None or (selo.get("u"), selo.get("p"), selo.get("t"), selo.get("o")) != (pg.usuario_id, pg.processo, pg.tipo, "contagem") or selo["x"] != pg.texto:
        return tela._resposta(400, "{}", extra={"content-type": "application/json"})
    na_tela, ja_gastou, ja_perdeu = [c[0] for c in selo["c"]], selo.pop("g", 0.0), selo.pop("gp", 0.0)
    ja_passou = quanto_passou(campos, PRAZO_DAS_DUAS_S) + time.monotonic() - inicio
    try:
        lista = fonte.tres_compras(pg.usuario_id, pg.tipo, pg.texto_para_fora, pg.p["processo"]["secretaria"], pg.forma, adiantada=adiantada, nomes=nomes, na_tela=na_tela, ja_gastou_usd=ja_gastou,
                                   ja_perdeu_usd=ja_perdeu, ja_passou_s=ja_passou)
    except tela.FonteIndisponivel as falha:
        print(para_o_log(f"[tela-do-piloto] completar a lista: {para_o_log(falha)[:200]}"), file=sys.stderr, flush=True)
        return tela._resposta(503, "{}", extra={"content-type": "application/json"})
    print(para_o_log(f"[tela-do-piloto] compras parecidas: {json.dumps(lista['medida'])}"), flush=True)
    if not na_tela:
        return tela._resposta(200, json.dumps({"inteira": pg.corpo_da_lista(lista, tem_de_fora)}, ensure_ascii=False), extra={"content-type": "application/json"})
    novas = [{**c, "relacao": lista["relacoes"].get(c["chave_compra"])} for c in lista["compras"] if c["chave_compra"] not in na_tela]
    sem_etiqueta = [*selo.pop("sr", []), *(c["chave_compra"] for c in novas)]
    igual = selo["s"] or any(c["relacao"] == "igual" for c in novas)
    selo.update(c=[*selo["c"], *([c["chave_compra"], c["linhas_da_mesma_compra"]] for c in novas)], n=len(na_tela) + len(novas))
    inteira = {**lista, "completou": True, "sugerida": selo["s"], "modelo_disse": "escolheu" if igual else "parecida"}
    return tela._resposta(200, json.dumps({
        "cartoes": _cartoes({"compras": novas}, pg.tipo, "contagem", None, len(na_tela)) if novas else "", "mais": VER_MAIS[len(novas) > 1].format(len(novas)), "lista": selar(pg.segredo, selo),
        "depois": pg._avisos_e_cartoes(inteira, tem_de_fora) + pg.pergunta_das_relacoes({**inteira, "compras": [c for c in lista["compras"] if c["chave_compra"] in sem_etiqueta]}, lista["relacoes"])}, ensure_ascii=False),
        extra={"content-type": "application/json"})


def _os_nomes(tela: Any, campos: dict[str, str], fonte: Any, usuario_id: int, segredo: str, corrige: Callable[[str], str]) -> dict:
    """Os nomes da coisa para a página que não veio de uma busca de Contagem, em JSON: o tela.js os guarda no formulário antes de a pessoa apertar o botão. Os que
    o modelo já disse para estas palavras saem do que está guardado."""
    digitado = campos.get("texto", "")[:TAMANHO_DO_TEXTO]
    pedido = corrige(_para_fora(digitado, digitado))
    nomes = tela.adiantar_os_nomes(pedido, fonte.respostas_guardadas(usuario_id)) if os.environ.get(VARIAVEL_FUNCAO_DE_FORA) and len(digitado) >= 3 else None
    return tela._resposta(200, json.dumps({"nomes": _nomes_no_campo(segredo, pedido, nomes(espera=True)) if nomes else ""}), extra={"content-type": "application/json"})


def _pagina_do_clique(tela: Any, pg: _Pagina, fonte: Any, adiantada: Any, tem_de_fora: bool, inicio: float) -> dict:
    """A página já com a lista. A busca corre à parte, e o que ela demora ou erra não segura a página: ela abre com a espera, e o tela.js busca."""
    fila = ThreadPoolExecutor(1)
    busca = fila.submit(fonte.tres_compras, pg.usuario_id, pg.tipo, pg.texto_para_fora, pg.p["processo"]["secretaria"], pg.forma, adiantada=adiantada, nomes=pg.nomes_da_busca, em_partes=True,
                        ja_passou_s=time.monotonic() - inicio)
    fila.shutdown(wait=False)
    try:
        lista = busca.result(timeout=max(0.0, inicio + PRAZO_DO_CLIQUE_S - time.monotonic()))
    except Exception as falha:  # noqa: BLE001 - o tela.js faz o mesmo pedido a seguir, e o erro dele aparece como sempre
        print(para_o_log(f"[tela-do-piloto] compras parecidas no clique: {type(falha).__name__}: {para_o_log(falha)[:200]}"), file=sys.stderr, flush=True)
        return tela._resposta(200, pg.inteira(pg.lista_por_vir(time.monotonic() - inicio)))
    print(para_o_log(f"[tela-do-piloto] compras parecidas: {json.dumps({**lista['medida'], **pg.custo_dos_nomes(), 'no_clique': True})}"), flush=True)
    return tela._resposta(200, pg.inteira(pg.corpo_da_lista(lista, tem_de_fora)))


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Callable[[], dict],
            segredo: str, base: str) -> dict:
    """GET mostra a escolha feita ou a mensagem de espera, sem buscar nada, e com lista=1 (o clique, pelo tela.js) já traz a lista. POST: buscar (a lista,
    com o texto do pedido ou outro), de_fora (outros órgãos), conferir (o documento das de fora), relacoes (a etiqueta das de Contagem), escolher e sem_modelo. O token da sessão já foi conferido por quem chama. `tela` é o módulo
    contato.tela_do_piloto, que traz a resposta HTTP, o vetor e o juiz. `ler_cascata` pode ir ao banco, e por isso só roda depois de o vetor sair."""
    if campos.get("acao") == "conferir":
        return _conferir(tela, campos, usuario_id, segredo)
    corrige = functools.lru_cache(maxsize=8)(lambda texto: texto_certo(fonte, usuario_id, texto))      # uma ida ao banco por pedido, no máximo
    if campos.get("acao") == "nomes":
        return _os_nomes(tela, campos, fonte, usuario_id, segredo, corrige)
    if campos.get("acao") == "relacoes":
        return _relacoes(tela, campos, fonte, usuario_id, segredo)
    inicio, entrada = time.monotonic(), campos if metodo == "POST" else consulta
    numero, tipo, forma = entrada.get("processo", ""), entrada.get("tipo") or None, entrada.get("forma") or None
    # o vetor do pedido não depende do processo: ele começa a ser calculado antes de o banco dizer se o processo existe e se a pessoa o vê
    digitado, adiantada, nomes = campos.get("texto", "")[:TAMANHO_DO_TEXTO], None, None
    if campos.get("acao") in ("buscar", "completar") and campos.get("so_palavras") != "1" and len(digitado) >= 3:
        adiantada = tela.adiantar_a_busca(corrige(_para_fora(digitado, digitado)))
        nomes = tela.adiantar_os_nomes(corrige(_para_fora(digitado, digitado)), fonte.respostas_guardadas(usuario_id)) if os.environ.get(VARIAVEL_FUNCAO_DE_FORA) else None
    p = None
    if re.fullmatch(r"[1-9]\d{0,8}", numero) and (tipo is None or tipo in TIPOS) and (forma is None or forma in formas_do_documento.GRUPOS):
        p = fonte.pedido_para_escolher(usuario_id, int(numero), tipo, forma)
    if p is None or not p["achou"]:
        return tela._resposta(404, visual.pagina_de_erro("Página não encontrada", "O endereço não leva a nenhum processo.", base, ler_cascata()))
    acao, funcao_de_fora, erro = campos.get("acao", ""), os.environ.get(VARIAVEL_FUNCAO_DE_FORA, ""), ""
    # quem já escolheu volta ao texto que digitou, e não ao título do processo
    pedido = campos.get("texto") or (p["estado"]["escolha"] or {}).get("texto_buscado") or p["texto"]
    texto = " ".join(pedido.split())[:TAMANHO_DO_TEXTO]
    no_clique = metodo == "GET" and consulta.get("lista") == "1" and p["estado"]["situacao"] == "perguntar" and len(texto) >= 3
    if no_clique:
        adiantada = tela.adiantar_a_busca(corrige(_para_fora(texto, texto)))
        nomes = tela.adiantar_os_nomes(corrige(_para_fora(texto, texto)), fonte.respostas_guardadas(usuario_id)) if funcao_de_fora else None
    pg = _Pagina(base, segredo, usuario_id, ler_cascata(), p, texto, forma)
    pg.nomes, pg.nomes_da_busca, pg.corrige = nomes or pg.nomes, nomes, corrige
    pg.pedido_completo = consulta["feito"] if metodo == "GET" and consulta.get("feito") in ("completo", "guardado") else ""      # quem confirmou o pedido e veio direto para cá (tela_do_complemento)
    pg.ler_compra = functools.lru_cache(maxsize=1)(lambda: fonte.compra(usuario_id, pg.processo))
    from contato.tela_da_compra import VOLTAS
    pg.de = entrada.get("de", "") if entrada.get("de") in VOLTAS and entrada.get("de") != "modelo" else "compra"
    ja_passou = f"/compra?processo={pg.processo}&feito=andou"      # a compra já passou do ponto em que o modelo mudava
    feita = f"/compra?processo={pg.processo}&feito=modelo"      # quem escolhe volta para a compra, que diz o próximo passo (Decisão 291)
    if no_clique:
        return _pagina_do_clique(tela, pg, fonte, adiantada, bool(funcao_de_fora), inicio)

    if acao == "completar":
        return _completar(tela, pg, fonte, campos, bool(funcao_de_fora), adiantada, nomes, inicio)
    if acao == "sem_modelo":
        gravada = fonte.gravar_escolha(usuario_id, pg.processo, {"tipo": pg.tipo, "origem": "sem_modelo", "mostradas": [], "texto_buscado": pg.texto,
                                                      "so_o_documento": pg.so_o_documento or campos.get("so_o_documento") == "1"})
        return tela._redireciona(base, feita if "recusado" not in gravada else ja_passou)
    if acao == "escolher":
        lista = abrir_selo(segredo, campos.get("lista", ""))
        if lista is None or (lista.get("u"), lista.get("p"), lista.get("t")) != (usuario_id, pg.processo, pg.tipo):
            erro = "A lista desta página não vale mais. Escolha uma das compras abaixo."
        else:
            compra = next((c for c in lista["c"] if c[0] == (campos.get("seguir_com") or campos.get("escolha"))), None)
            if compra is not None:
                chaves, sozinha = [c[0] for c in lista["c"]], campos.get("sozinha")
                nao_mexeu = compra[0] in (lista.get("m"), sozinha) and not campos.get("seguir_com") and campos.get("clicou") != "1"
                if p["estado"]["situacao"] != "perguntar" and nao_mexeu:
                    return tela._redireciona(base, feita)      # vale a escolha gravada, também na página velha
                # a sugerida de fora é a que a página selecionou depois de conferir os documentos, e pode não haver nenhuma
                sugerida = lista["s"] if lista["o"] != "outro_orgao" else sozinha if sozinha in chaves else None
                vistas = [k for k in re.findall(r"\S+", campos.get("vistas", "")) if k in chaves][:QUANTAS] or chaves[:lista.get("n")]
                mostradas = list(dict.fromkeys([*vistas, *([sugerida] if sugerida else []), compra[0]]))
                gravada = fonte.gravar_escolha(usuario_id, pg.processo, {
                    "tipo": pg.tipo, "origem": lista["o"], "chave_compra": compra[0], "linhas": compra[1], "mostradas": mostradas,
                    "sugerida": sugerida, "texto_buscado": lista["x"], "so_o_documento": lista["d"] or pg.so_o_documento,
                    **({"objeto": compra[2], "orgao": compra[3]} if lista["o"] == "outro_orgao" else {})})
                return tela._redireciona(base, feita if "recusado" not in gravada else ja_passou)
            erro, pg.texto = "Escolha uma das compras da lista.", lista["x"]
    if acao == "de_fora" and funcao_de_fora:
        motivo = "falta_o_documento" if campos.get("motivo") == "falta_o_documento" else "sem_parecida"
        achadas = buscar_de_fora(pg.texto_para_fora, funcao_de_fora, pg.tipo, forma, nomes=_nomes_do_campo(segredo, pg.texto_para_fora, campos.get("nomes", "")),
                                 prefeitura=(ler_cascata().get("prefeitura") or {}).get("slug", ""), guarda=fonte.respostas_guardadas(usuario_id))
        adiantar_os_textos(funcao_de_fora, _para_conferir([c for c in achadas["compras"] if c["tem_o_documento"] is not False]), pg.tipo, _para_conferir(achadas["reserva"]), forma)
        pedaco = pg.pedaco_de_fora(motivo, achadas)
        # o tela.js pede só o pedaço. Sem JavaScript, a página inteira volta com ele.
        return tela._resposta(200, pedaco if campos.get("pedaco") == "1" else pg.inteira(pedaco))
    if metodo == "GET" and p["estado"]["situacao"] != "perguntar" and consulta.get("trocar") != "1":
        return tela._resposta(200, pg.inteira(pg.escolha_feita(bool(funcao_de_fora)), com_sem_modelo=False))
    if metodo == "GET" and p["estado"]["situacao"] == "escolhida":      # Trocar
        relida = _lista_da_troca(tela, pg, fonte)
        if relida is not None:
            return tela._resposta(200, pg.inteira(pg.corpo_da_lista(relida, bool(funcao_de_fora))))
    if metodo == "GET" or erro:         # a página abre na hora, e o tela.js pede a lista
        return tela._resposta(400 if erro else 200, pg.inteira(pg.lista_por_vir(), erro))
    so_a_lista = campos.get("pedaco") == "1"
    if len(pg.texto) < 3:
        return _recusa(tela, pg, so_a_lista, "Escreva o que você quer comprar.")
    # a busca que o clique não terminou volta aqui com o tempo já gasto: o que sobra não dá para a lista em partes
    ja_passou = quanto_passou(campos) + time.monotonic() - inicio
    em_partes = (so_a_lista or campos.get("refaz") == "1") and ja_passou < PRAZO_DA_LISTA_S - TEMPO_DA_PERGUNTA_S
    try:
        lista = fonte.tres_compras(usuario_id, pg.tipo, pg.texto_para_fora, p["processo"]["secretaria"], forma, ja_passou_s=ja_passou, **({"so_palavras": True} if campos.get("so_palavras") == "1" else {}),
                                   **({"adiantada": adiantada} if adiantada is not None and pg.texto == digitado else {}),
                                   **({"nomes": nomes} if nomes is not None and pg.texto == digitado else {}), **({"em_partes": True} if em_partes else {}))
    except tela.FonteIndisponivel as falha:
        if "palavra que a busca entenda" not in str(falha):
            print(para_o_log(f"[tela-do-piloto] compras parecidas: a busca caiu: {para_o_log(falha)[:200]}"), file=sys.stderr, flush=True)
            # o tela.js refaz o pedido e, se ele não voltar, deixa na tela a lista que já estava. Sem JavaScript, volta o botão da busca.
            return tela._resposta(503, "") if campos.get("pedaco") == "1" or campos.get("refaz") == "1" else tela._resposta(200, pg.inteira(pg.lista_por_vir()))
        return _recusa(tela, pg, so_a_lista, "Escreva o que você quer comprar com palavras, e não só com números.")
    print(para_o_log(f"[tela-do-piloto] compras parecidas: {json.dumps({**lista['medida'], **pg.custo_dos_nomes()})}"), flush=True)
    corpo = pg.corpo_da_lista(lista, bool(funcao_de_fora))
    return tela._resposta(200, pg.na_lista(corpo) if so_a_lista else pg.inteira(corpo))


def _recusa(tela: Any, pg: _Pagina, so_a_lista: bool, motivo: str) -> dict:
    """O texto que a busca não entende. O pedaço volta com 200, para o aviso entrar no lugar da lista."""
    if so_a_lista:
        return tela._resposta(200, f'<div id="lista">{_aviso(motivo, "", "danger")}</div>')
    return tela._resposta(400, pg.inteira(_aviso(motivo, "", "danger")))
