"""A entrega, na hora, do edital parecido de outro órgão ao redator (item 0.1.9 do fluxo da compra, Decisões 121, 123 e 124, 23/12/2026).

Para que serve: quando Contagem não tem compra parecida, o servidor vê até 3 compras de outros órgãos e escolhe uma, e o texto do edital dela
vai na hora ao redator (o programa que escreve o documento) como modelo. Nada fica em fila e nada é gravado em banco. Frases do Ramon:
"desde que o texto seja imediatamente disponibilizado para o redator utilizar. Adicionar no banco de dados por adicionar não faz sentido."
(22/12/2026, 16:07:01), "Se não é entregue documento lixo nada a ver e, consequentemente, o redator usa o lixo para redigir." (22/12/2026,
16:11:17) e "Se as três compras de outros órgãos gastarem os mesmos oito segundos para vir, está tudo bem" (23/12/2026).
O que consome: a busca de compras de outros órgãos (atrás de uma interface, ver Buscar: no banco da captação, ou no arquivo do dia
quando CONTATO_ENTREGA_BALDE_DO_INDICE está preenchida), o juiz de contato/juiz_da_base_de_leitura.py
(Haiku 5.5) e o portal nacional (a lista de arquivos da compra escolhida e o arquivo).
Quem usa: a página das 3 compras, só quando Contagem não tem compra parecida, e o redator. As duas pela chamada direta da API da Lambda.
Como se prova: tests/test_entrega_do_edital_de_fora.py (sem rede) e scripts/prova_da_entrega_do_edital_de_fora.py (no ar, com o modo de
prova, que grava as 10 primeiras, a ordem das 3 e o texto de cada pedido para outro modelo julgar).

São quatro operações:
edital_de_fora.sugerir. Entrada: {"objeto", "forma" (opcional, a forma do pedido, um dos nomes de FORMAS, com o fim "_registro_de_precos" quando for registro
de preços), "documento" (opcional, um de DOCUMENTOS, e sem ele vale "edital"), "nomes" e "comum" (opcionais, até 3 nomes da coisa e o da compra mais comum que faz o mesmo
papel), "prova" (opcional, verdadeiro devolve também as compras que o modelo leu)}.
1- A busca é uma só, com o pedido inteiro e com os nomes da coisa, porque o motivo e o lugar que o servidor também escreve pesam na nota, e o edital usa outras palavras
   (procura_no_arquivo). Os nomes vêm da página, que os pergunta ao modelo enquanto a busca de Contagem corre. Sem eles a função pergunta antes de procurar, e isso soma perto
   de 1 segundo. Ela só traz o registro que tem o documento pedido: a compra (também a que a captação só conhece pelo contrato, com a chave da
   compra), ou o contrato quando o documento é o contrato. Saem as de órgão da própria cidade do cliente, as sem chave de compra no portal e as que a regra da
   forma recusa (contato/formas_que_servem.json, um parâmetro só). Sem a forma do pedido a regra não tem como valer, e a resposta diz isso em regra_da_forma.
   Ficam as primeiras (30 no ar, ver as_que_o_modelo_le) e, além delas, as da mesma busca que a forma diz que costumam ter o documento e as da coisa mais comum
   (as_primeiras). As que costumam ter o documento vêm na frente (Decisão 203, ver _posto).
2- O juiz diz quais são a mesma coisa do pedido e quais são só parecidas. São 5 perguntas ao mesmo tempo, e decidem as 3 primeiras que chegam (Decisão 218). Se ele não acha
   nenhuma das duas, compras vem vazia, e as 3 primeiras da busca vão em recusadas_pelo_juiz, para quem chama mostrar ou não: em 2 de 40 pedidos de 22/12/2026
   o juiz recusou uma lista cuja primeira servia. Se o juiz falha, compras também vem vazia, porque a primeira da busca erra 5 em cada 16 (22/12/2026), e as 3
   primeiras vão em primeiras_da_busca. A página as mostra sem nenhuma selecionada, em vez de uma tela vazia, como na Decisão 193 (23/12/2026, "193 Sim.").
3- As 3 da tela são as iguais, depois as parecidas e, se faltar, as seguintes da busca (as_da_tela). Elas já saem na ordem final: a página as mostra assim que esta resposta
   chega e não muda mais nenhuma de lugar. Cada uma diz a "relacao" dela com o pedido, e a que uma consulta anterior já abriu diz se tem_o_documento. As outras iguais e
   parecidas vão na "reserva", até 12.
Saída: {"situacao": "encontradas", "nenhuma", "busca_falhou" ou "juiz_falhou", "compras" (de 0 a 3), "reserva", "juiz", "custo_do_modelo_usd",
"tempos_ms", "regra_da_forma"}. Não vai ao portal.

edital_de_fora.texto. Entrada: {"chave"} da compra que o servidor escolheu, "documento" (opcional, como acima) e "objeto" (opcional, o da compra).
1- Pede ao portal a lista de arquivos da compra e abre os que podem trazer o documento, até MAXIMO_DE_ARQUIVOS (arquivos_a_abrir): o que o órgão marcou como
   ele e, se não há ou se ele não está inteiro, o que costuma trazê-lo dentro. O escaneado, de que não sai texto, não conta: ela tenta os outros do mesmo documento, porque
   há órgão que publica o edital em Word e também em PDF escaneado (26/12/2026). Desde 25/12/2026 o termo e o estudo que estão dentro do arquivo do edital, do aviso
   ou de um ZIP também chegam. Antes só valia o publicado à parte, e na maioria das compras ele não existe. O robô é o de sempre: identificado, 3 s entre
   dois pedidos e parada na recusa.
2- O texto sai do PDF pelo pdfium (pypdfium2), do DOCX e do ZIP com PDF ou DOCX dentro, também de um ZIP dentro de outro. Onde o documento começa e acaba quem
   diz é a separação das compras de Contagem (contato/partes_do_documento_da_compra.py), e só vale o que ela dá por certo. O escaneado, o texto ilegível e, com o
   objeto, o arquivo de outra compra não são entregues.
Saída: {"situacao": uma de SITUACOES_DO_TEXTO, "chave", "documento", "texto", "tempos_ms"}. Só a "entregue" traz texto.
Antes do portal ela olha o depósito de 1 dia (contato/deposito_de_um_dia.py), e "de_onde" diz se o texto veio do "deposito" ou do "portal".

edital_de_fora.adiantar (Decisão 149, 23/12/2026). Entrada: {"chaves" (de 1 a 3, na ordem dos cartões), "reserva" (até 12), "documento", "forma" (opcional, a do
pedido), "objetos" ({chave: objeto}), "com_a_forma" (opcional, as chaves das compras de que o portal informa a modalidade) e "iguais" (opcional, quais das "chaves" são a mesma
coisa que o pedido)}. A página das 3 compras a dispara quando a busca volta, sem esperar a resposta (InvocationType Event).
Ela baixa o texto das 3 compras da tela e o deixa no depósito para o clique. Se uma da mesma coisa que o pedido tem um documento que serve, ela para ali. Se não, abre as de
reserva, até 3 terem ou elas acabarem. A só parecida que tem o documento não segura a reserva: no pedido 3 da medida de 25/12/2026, à tarde, a compra certa ficou ali sem ser
aberta, porque um cartão de outra coisa já tinha edital. Os 3 s entre pedidos valem para todos eles, e só uma preparação roda por vez: a que acha outra rodando deixa um recado e sai na hora, e a página pede de novo.
Ela não começa compra nova depois de TEMPO_DA_PREPARACAO_S, nem de reserva quando outra página espera a vez.
O edital diz a forma da compra (forma_do_edital), e a que não serve ao pedido pela regra da forma conta como sem o documento. Isso é para a compra que só aparece pelo
contrato, que a busca traz sem a forma. Nas de "com_a_forma" a regra já valeu na busca, e o que o texto diz não muda nada.

Uma compra não depende da outra (25/12/2026): a que o portal recusa, não responde ou demora demais para ler fica anotada por 2 minutos, e a fila segue na próxima.
Quem escolhe a que falhou faz uma tentativa nova, e só a recusa que fala do robô vale também para o clique.

Com "pedido" (o texto do pedido), "nomes" e "comum" (os da busca), ela faz a segunda procura (26/12/2026): quando a primeira da mesma coisa que se abre não tem o documento,
ou logo no começo quando nenhuma da tela é a mesma coisa, outra procura corre por baixo com os nomes que ficaram fora da primeira e com o tipo do que se contrata (segunda_procura).
Só as da mesma coisa são abertas, depois das iguais da reserva e antes das parecidas dela. "iguais" pode trazer também as da reserva. Ela roda uma vez por pedido.

edital_de_fora.conferidas (25/12/2026). Entrada: {"chaves" (até 15), "documento", "forma" (opcional, a do pedido), "com_a_forma" (opcional, como acima), "cartoes" (opcional, os da
tela, [[chave, relacao], ...] na ordem deles) e "pedido" (opcional, o mesmo texto do adiantar)}. Saída: {"tem": {chave: verdadeiro ou falso}} das que já foram abertas, e
"falharam", as que não abriram há pouco. Com "cartoes", "escolha" diz se já dá para selecionar e qual (_a_escolha), sem esperar a reserva. Com "pedido", "segunda" traz as compras que
a segunda procura achou e que têm o documento. Só lê o depósito. A página pergunta a cada 3 s enquanto o adiantar roda, e o cartão passa a dizer se a compra tem o documento.

compras_de_contagem.relacao (26/12/2026). Entrada: {"objeto" (o texto do pedido), "compras" ([{"chave", "objeto"}], de 1 a 3, as de Contagem que estão na tela) e "ditas" (opcional,
{chave: relacao} das que a busca de Contagem já disse, que não se perguntam de novo)}. Saída: {"relacao": {chave: "igual", "parecida" ou "nenhuma"}, "custo_do_modelo_usd"}. A pergunta
da busca de Contagem não muda. Se o modelo não responde, "relacao" traz só as "ditas", e a página fica sem a etiqueta das outras.
"""
from __future__ import annotations

import functools
import hashlib
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any

from contato import deposito_de_um_dia, nuvem
from contato.porta_do_cpf import corta_sem_cpf
from contato import juiz_da_base_de_leitura as juiz
from contato import qualidade_do_texto as qualidade
from contato import referencia_ao_plano as arquivos
from contato import texto_do_doc, toque
from contato import partes_do_documento_da_compra as partes
from contato.porta_do_cpf import para_o_log, resposta_sem_cpf, texto_sem_cpf
from contato.nome_do_arquivo_da_compra import documento_do_titulo

OP_SUGERIR = "edital_de_fora.sugerir"
OP_TEXTO = "edital_de_fora.texto"
OP_ADIANTAR = "edital_de_fora.adiantar"
OP_CONFERIDAS = "edital_de_fora.conferidas"
OP_CONTRATOS = "contratos_de_fora.da_empresa"
OP_RELACAO = "compras_de_contagem.relacao"
CAMPOS = {OP_SUGERIR: {"objeto", "forma", "documento", "prova", "nomes", "comum"}, OP_TEXTO: {"chave", "documento", "objeto"},
          OP_ADIANTAR: {"chaves", "reserva", "documento", "objetos", "forma", "com_a_forma", "iguais", "pedido", "nomes", "comum"},
          OP_CONFERIDAS: {"chaves", "documento", "forma", "com_a_forma", "cartoes", "pedido"}, OP_RELACAO: {"objeto", "compras", "ditas"},
          OP_CONTRATOS: {"cnpj", "orgaos", "ibge"}}
OP_NA_CAPTACAO = "contratos.da_empresa_em_outros_orgaos"
TEMPO_DOS_CONTRATOS_S = 8.0       # o banco corta a leitura aos 5 s
OP_DA_BUSCA = "compras_parecidas.buscar"
TOQUE = {"toque": "edital_de_fora"}
VARIAVEL_FUNCAO_DA_BUSCA = "CONTATO_ENTREGA_FUNCAO_DA_BUSCA"
VARIAVEL_PARAMETRO_DO_JUIZ = "CONTATO_ENTREGA_PARAMETRO_DO_JUIZ"
VARIAVEL_BALDE_DO_INDICE = "CONTATO_ENTREGA_BALDE_DO_INDICE"   # com ela a busca lê o arquivo, e sem ela pergunta ao banco da captação
VARIAVEL_BALDE = "CONTATO_ENTREGA_BALDE"
TEMPO_DA_PREPARACAO_S = 45.0      # depois disso não se começa outra compra nesta volta. Cada uma leva uns 7 s. A página pede outra volta, e a vez de outra pessoa entra entre as duas
FIM_DO_PEDIDO_S = 80.0            # a função para aos 90 s, e antes disso ela tem de guardar o que leu e soltar a vez
ULTIMO_ARQUIVO_S = 20.0           # com menos do que isto até o fim do pedido, não se abre outro arquivo
DEPOIS_DO_ESCANEADO_S = 8.0       # o mesmo, para o que vem depois de um arquivo sem texto: dois escaneados de 26 MB gastam mais da metade do tempo da compra, e o Word do mesmo edital abre em 2 s
UMA_COMPRA_S = 40.0               # na preparação, o máximo de cada compra: a mais demorada de 231 levou 35,5 s, e a mediana é 6
RESPOSTA_DO_PORTAL_S = 12.0       # quanto se espera o portal começar a responder: o pedido mais demorado de 1.357 levou 8,8 s inteiro. O leitor da noite espera 40
PASSAGEIRAS = ("portal_recusou", "portal_falhou", "sem_tempo")   # não se guardam: a próxima tentativa pode dar certo
DO_ROBO, DA_COMPRA, SEM_RESPOSTA = "do_robo", "da_compra", "sem_resposta"   # de quem fala a recusa: pedidos demais e página de verificação falam do robô
CANDIDATAS_DO_JUIZ = 10
CANDIDATAS_COM_A_CHAVE = 20       # com VARIAVEL_LE_20 em "1", ligada no Terraform pela Decisão 206 (23/12/2026)
VARIAVEL_LE_20 = "CONTATO_ENTREGA_LE_20"
# Com 30, a compra de maior nota chega ao modelo mesmo sendo de fora de Minas. Ligada no Terraform (Decisão 219, 23/12/2026, depois do
# julgamento cego). Minas continua na frente da lista (Decisão 17).
VARIAVEL_LE_30, CANDIDATAS_COM_30 = "CONTATO_ENTREGA_LE_30", 30
# Além delas o modelo lê até 10 da mesma busca que a forma diz que costumam ter o documento, e até 6 da coisa mais comum que faz o mesmo papel (25/12/2026). Nas compras
# abertas, o pregão entregou o edital em 82 de cada 100, o termo em 73 e o estudo em 31. A dispensa, em 18, 36 e 8, e a que só aparece pelo contrato, em 52, 57 e 23.
MAIS_PELA_FORMA, MAIS_COMUNS = 10, 6
PROPRIAS_LIDAS, COMUNS_LIDAS = 24, 8      # quantas a busca lê para achar essas: só o texto da publicação diz a forma, e a leitura vai na mesma leva das outras
QUANTAS_DEVOLVE = 3
QUANTAS_DE_RESERVA = 12           # as iguais, e depois as parecidas, que não couberam na tela. O sistema só as abre quando nenhuma das 3 que são a mesma coisa tem o documento
LIMITE_POR_GRUPO = 20             # o máximo da busca, o mesmo da medida de 22/12/2026
GRUPOS = ("minas", "brasil", "federal")   # os da busca (contato/compra_parecida_na_captacao.py), nesta ordem
TEMPO_DA_BUSCA_S = 20.0
TEMPO_DO_MODELO_S = 15.0          # com 30 compras a resposta mais longa de 1.107 levou uns 8,4 s, e o limite geral é 8
PRAZO_DO_PEDIDO_S = 16.0          # do começo do pedido ao fim do modelo. A página para aos 19,5 s desde o envio: a folga é da partida fria, e no estouro ela ainda recebe as 3 da busca
LETRAS_PARA_O_MODELO = 400        # de cada objeto. Há compra com mais de 5.000, e a lista cheia delas custaria mais de 1 centavo de dólar por consulta, o teto do Ramon (22/12/2026)
# A segunda procura (26/12/2026). Ela pergunta uma vez os 3 nomes largos e, de até 10 compras novas, com 150 letras cada, 3 vezes quais são a mesma coisa. A resposta que passa de
# MAX_TOKENS_DA_SEGUNDA é cortada e não conta, e o pedido vai cortado em 600 letras. Com esses limites ela custa uns US$ 0,0007, e a consulta inteira, com a etiqueta de Contagem,
# fica em até 1 centavo de dólar, o teto do Ramon.
MAIS_LARGAS_LIDAS, CANDIDATAS_DA_SEGUNDA, LETRAS_DA_SEGUNDA = 60, 10, 150
VOTOS_DA_SEGUNDA, MAX_TOKENS_DA_SEGUNDA, LETRAS_DO_PEDIDO_NA_SEGUNDA = 3, 150, 600
COMECO_DA_SEGUNDA_S = 40.0        # depois disso ela não começa nesta volta: a volta seguinte a faz
DA_SEGUNDA_ANTES = 3              # quantas das que ela achou se abrem antes das parecidas da reserva. As outras vêm depois, porque cada compra leva uns 9 s no ar
ESPERA_PELA_SEGUNDA_S = 15.0      # quanto se espera por ela quando não há mais nada para abrir
FIM_DA_SEGUNDA_S = 86.0           # a função para aos 90 s, e antes disso ela tem de ter guardado o que achou
MAX_TOKENS_DE_FORA = 3000         # a resposta mais longa de 1.107, com 20 e 30 compras, teve 2.080 tokens. O limite geral é 1.000
TAMANHO_DO_OBJETO = (3, 2000)
CIDADE_DO_CLIENTE = ("contagem", "MG")
EDITAL = "edital"
TIPO_EDITAL, TIPO_AVISO, TIPO_OUTROS = 2, 1, 16   # o tipoDocumentoId do portal: o edital, o aviso de contratação direta e os outros
TIPO_PROJETO_BASICO = 6           # nas obras ele é o termo de referência, como no leitor das compras de Contagem
DOCUMENTOS = {EDITAL: TIPO_EDITAL, "termo_de_referencia": 4, "estudo_tecnico": 7, "contrato": 12}
COMPRA, CONTRATO = "compra", "contrato"   # o registro do portal: o pedido de contrato quer o contrato, e os outros documentos a compra
URL_CONTRATO = "https://www.pncp.gov.br/api/pncp/v1/orgaos/{cnpj}/contratos/{ano}/{seq}"
MAXIMO_DO_ARQUIVO_BYTES = 30 * 1024 * 1024
MAXIMO_DE_PAGINAS = 1000
MAXIMO_DO_TEXTO = 1_500_000       # o mesmo teto de contato/documentos_da_compra.py: a resposta cabe nos 6 MB da Lambda
MENOR_DOCUMENTO = 1500            # em letras. O arquivo menor que isto e sem as seções do documento é só o anúncio da compra, ou um PDF de imagem com a assinatura em texto (4 de 5, 25/12/2026)
TIPO_ATO = 20                     # o ato que autoriza a contratação direta: há órgão que publica nele o aviso, com o termo dentro
MAXIMO_DE_ARQUIVOS = 2            # quantos arquivos de uma compra se abrem atrás do documento: 149 de 152 vieram do primeiro (24/12/2026), e cada um custa a pausa de 3 s
MAXIMO_DE_TENTATIVAS = 4          # contando os que não deram texto, que não gastam uma das vagas acima: o primeiro é assim em 10 de cada 100 compras (128 de 1.194, 26/12/2026)
SEM_LEITURA = ("sem_texto", "grande_demais")
SITUACOES = ("encontradas", "nenhuma", "busca_falhou", "juiz_falhou")
SITUACOES_DO_TEXTO = ("entregue", "portal_recusou", "portal_falhou", "sem_tempo", "sem_documento", "grande_demais", "sem_texto")
# A modalidade no portal (codigoModalidadeContratacao) e o nome que a regra da forma usa
FORMAS = {1: "leilao_eletronico", 2: "dialogo_competitivo", 3: "concurso", 4: "concorrencia_eletronica", 5: "concorrencia_presencial",
          6: "pregao_eletronico", 7: "pregao_presencial", 8: "dispensa", 9: "inexigibilidade", 10: "manifestacao_de_interesse",
          11: "pre_qualificacao", 12: "credenciamento", 13: "leilao_presencial"}
CHAVE = re.compile(r"^([0-9A-Z]{14})-([12])-(\d+)/(\d{4})$")   # 1 é a compra e 2 é o contrato
REGISTRO_DE_PRECOS = "_registro_de_precos"
LIMITE_DA_DISPENSA = 65_000       # em reais, perto do que a lei deixa comprar sem licitação em 2026. Só serve para a ordem das compras de forma desconhecida
LICITACAO = {"pregao_eletronico", "pregao_presencial", "concorrencia_eletronica", "concorrencia_presencial"}
DITAS_NO_OBJETO = ("dispensa", "credenciamento")
ARQUIVO_DA_REGRA = Path(__file__).resolve().parent / "formas_que_servem.json"

# A interface da busca: recebe o objeto e o registro do portal que serve (COMPRA ou CONTRATO) e devolve só esse registro, de outros órgãos, do
# primeiro a ser tentado para o último. Cada um traz chave (a do registro), objeto, orgao, municipio, uf, semelhanca, forma (uma das formas
# de FORMAS, ou None quando a busca não sabe) e grupo (um de GRUPOS, para juntar duas buscas sem perder a ordem).
Buscar = Callable[[str, str], list[dict[str, Any]]]
# A procura inteira: recebe os textos (o pedido e os nomes da coisa), o nome da compra mais comum que faz o mesmo papel (ou None) e o registro, e devolve as compras na
# mesma forma. As que vêm além do limite de cada grupo trazem "a_mais": "propria" ou "comum". Trocar a arquitetura da busca é escrever outra e apontar PROCURA_PADRAO para ela.
Procurar = Callable[[list[str], str | None, str], list[dict[str, Any]]]
Baixar = Callable[[str, int], tuple[int, bytes, bool]]


class EntradaInvalida(ValueError):
    """O pedido não segue o formato combinado."""


class BuscaFalhou(RuntimeError):
    """A busca não respondeu ou passou do tempo dela."""


# ---------- a regra da forma ----------

def _formas_validas() -> set[str]:
    return {f + fim for f in FORMAS.values() for fim in ("", REGISTRO_DE_PRECOS)}


def ler_regra(caminho: Path = ARQUIVO_DA_REGRA) -> dict[str, Any]:
    """A regra da forma: em quais documentos a forma exclui, e os grupos de formas que não se misturam. A forma que não está em grupo
    nenhum ficou sem decidir e nunca é excluída, e o registro de preços não separa. Nome fora da lista para na leitura, para um erro de digitação não passar."""
    lida = json.loads(caminho.read_text(encoding="utf-8"))
    regra = {"documentos": lida["documentos_em_que_a_forma_exclui"], "grupos": lida["grupos_que_nao_se_misturam"]}
    erradas = sorted({f for g in regra["grupos"] for f in g} - set(FORMAS.values()) | set(regra["documentos"]) - set(DOCUMENTOS))
    if erradas:
        raise ValueError(f"nomes fora da lista: {erradas}")
    return regra


def serve_a_forma(regra: dict[str, Any], do_pedido: str, da_compra: str | None) -> bool:
    def grupo(forma: str | None) -> int | None:
        return next((i for i, g in enumerate(regra["grupos"]) if (forma or "").removesuffix(REGISTRO_DE_PRECOS) in g), None)

    a, b = grupo(do_pedido), grupo(da_compra)
    return a is None or b is None or a == b


def forma_da_compra(modalidade: Any, registro_de_precos: Any) -> str | None:
    nome = FORMAS.get(modalidade) if isinstance(modalidade, int) else None
    return nome + (REGISTRO_DE_PRECOS if registro_de_precos == 1 else "") if nome else None


# ---------- a busca, atrás da interface ----------

def registro_do(documento: str) -> str:
    return CONTRATO if documento == CONTRATO else COMPRA


def busca_na_captacao(objeto: str, registro: str = COMPRA, *, invocar: Callable[..., Any] | None = None, funcao: str | None = None) -> list[dict[str, Any]]:
    """A busca de hoje: compras_parecidas.buscar da função do banco da captação (contato/compra_parecida_na_captacao.py)."""
    funcao = funcao or os.environ.get(VARIAVEL_FUNCAO_DA_BUSCA, "")
    pedido = {"op": OP_DA_BUSCA, "objeto": objeto, "limite": LIMITE_POR_GRUPO, "registro": registro}
    try:
        r = invocar(funcao, pedido) if invocar else nuvem.invocar(funcao, pedido, leitura_s=TEMPO_DA_BUSCA_S)
    except nuvem.NuvemErro as erro:
        raise BuscaFalhou(para_o_log(erro)[:300]) from None
    if not (isinstance(r, dict) and r.get("ok") is True and isinstance(r.get("resultado"), dict)):
        raise BuscaFalhou(para_o_log(r.get("erro") if isinstance(r, dict) else type(r).__name__)[:300])
    return _na_interface(r["resultado"]["compras"], registro)


def _na_interface(compras: list[dict[str, Any]], registro: str) -> list[dict[str, Any]]:
    saida = []
    for c in compras:
        chave = (c.get("baixar") or {}).get(registro)
        if chave:   # sem a chave no portal não há arquivo para baixar
            saida.append({"chave": chave["chave"], "objeto": c["objeto"], "orgao": c.get("orgao"), "municipio": c.get("municipio"), "uf": c.get("uf"),
                          "semelhanca": c.get("semelhanca"), "forma": forma_da_compra(c.get("modalidade"), c.get("registro_preco")), "acima_da_dispensa": (c.get("valor") or 0) > LIMITE_DA_DISPENSA, "grupo": c.get("grupo")})
    return saida


_indice_aberto: Any = None        # o índice fica na memória entre os pedidos, enquanto a função estiver acordada


def _indice_do_arquivo() -> Any:
    from contato import indice_de_fora   # só aqui: com a busca no banco a função não paga a importação do numpy
    global _indice_aberto
    if _indice_aberto is None:
        _indice_aberto = indice_de_fora.Aberto(indice_de_fora.FonteNoS3(os.environ.get(VARIAVEL_BALDE_DO_INDICE, ""), indice_de_fora.PASTA_NO_BALDE))
    return _indice_aberto.indice()


def procura_no_arquivo(textos: list[str], comum: str | None = None, registro: str = COMPRA, *, indice: Callable[[], Any] = _indice_do_arquivo) -> list[dict[str, Any]]:
    """A procura lida do arquivo que o programa das 06:00 monta (contato/indice_de_fora.py), dentro desta função e sem banco. Ela só vê o que
    estava no banco da captação quando o arquivo foi montado. No pedido de compra entra também a que só aparece pelo contrato. O edital mora na
    compra, e por isso a chave que sai é a dela. A forma sai desconhecida, porque a linha do contrato não a traz, e a regra da forma não a tira."""
    from contato import compra_parecida_na_captacao, indice_de_fora
    try:
        r = indice_de_fora.buscar_por_nomes(indice(), textos, limite=LIMITE_POR_GRUPO, registro=registro, compra_pelo_contrato=registro == COMPRA, comum=comum,
                                            proprias=PROPRIAS_LIDAS, comuns=COMUNS_LIDAS)
    except compra_parecida_na_captacao.EntradaInvalida as erro:
        raise BuscaFalhou(para_o_log(erro)[:300]) from None
    except indice_de_fora.IndiceAusente as erro:
        raise BuscaFalhou(para_o_log(f"o indice nao foi lido: {erro}")[:300]) from None
    return [*_na_interface(r["compras"], registro), *({**c, "a_mais": qual} for qual, lista in (("propria", "proprias"), ("comum", "comuns")) for c in _na_interface(r[lista], registro))]


def procura_com(buscar: Buscar) -> Procurar:
    """A procura com uma busca que só recebe um texto, como a do banco: uma para cada texto, ao mesmo tempo, numa lista só. A compra vale pela maior das notas e, no
    empate, pela soma. Os grupos seguem na ordem de sempre (Minas, o resto do país e os federais), com o mesmo limite cada um. A falha de uma das buscas não derruba as
    outras."""
    def procurar(textos: list[str], comum: str | None, registro: str) -> list[dict[str, Any]]:
        listas: list[list[dict[str, Any]]] = []
        erro: BuscaFalhou | None = None
        with ThreadPoolExecutor(3) as fila:
            for feita in [fila.submit(buscar, texto, registro) for texto in textos]:
                try:
                    listas.append(feita.result())
                except BuscaFalhou as falha:
                    erro = erro or falha
        if not listas:
            raise erro or BuscaFalhou("nenhuma das buscas respondeu")
        juntas: dict[str, tuple[dict[str, Any], list[float]]] = {}
        for c in (c for lista in listas for c in lista):
            juntas.setdefault(c["chave"], (c, []))[1].append(c.get("semelhanca") or 0.0)
        ordem = sorted(juntas.values(), key=lambda x: (-max(x[1]), -sum(x[1])))
        grupos = dict.fromkeys(c.get("grupo") for lista in listas for c in lista)
        return [c for g in sorted(grupos, key=lambda g: GRUPOS.index(g) if g in GRUPOS else len(GRUPOS)) for c in [c for c, _ in ordem if c.get("grupo") == g][:LIMITE_POR_GRUPO]]
    return procurar


PROCURA_PADRAO: Procurar = procura_no_arquivo if os.environ.get(VARIAVEL_BALDE_DO_INDICE) else procura_com(busca_na_captacao)


def _procura_larga(textos: list[str], registro: str) -> list[dict[str, Any]]:
    """A procura da segunda, no arquivo do dia: as de maior nota de todos os órgãos juntos, com os federais e sem Minas na frente. O texto de que a busca não entende
    nenhuma palavra sai."""
    from contato import compra_parecida_na_captacao, indice_de_fora
    for n in range(len(textos)):
        try:
            r = indice_de_fora.buscar_por_nomes(_indice_do_arquivo(), textos[n:], limite=MAIS_LARGAS_LIDAS, registro=registro, compra_pelo_contrato=registro == COMPRA, sem_grupo=True)
            return _na_interface(r["compras"], registro)
        except compra_parecida_na_captacao.EntradaInvalida:
            continue
        except indice_de_fora.IndiceAusente as erro:
            raise BuscaFalhou(para_o_log(f"o indice nao foi lido: {erro}")[:300]) from None
    return []


ProcurarLarga = Callable[[list[str], str], list[dict[str, Any]]]
PROCURA_LARGA_PADRAO: ProcurarLarga = _procura_larga if os.environ.get(VARIAVEL_BALDE_DO_INDICE) else lambda textos, registro: procura_com(busca_na_captacao)(textos, None, registro)


def as_que_o_modelo_le(compras: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """As primeiras da busca que vão ao modelo: 10, 20 com VARIAVEL_LE_20 ou 30 com VARIAVEL_LE_30."""
    ligada = lambda nome: os.environ.get(nome) == "1"  # noqa: E731
    return compras[:CANDIDATAS_COM_30 if ligada(VARIAVEL_LE_30) else CANDIDATAS_COM_A_CHAVE if ligada(VARIAVEL_LE_20) else CANDIDATAS_DO_JUIZ]


def _que_podem_servir(compras: list[dict[str, Any]], documento: str, forma: str | None, regra: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """As de fora da cidade do cliente que a regra da forma aceita, e o que ela fez."""
    de_fora = [c for c in compras if ((c.get("municipio") or "").strip().lower(), c.get("uf")) != CIDADE_DO_CLIENTE]
    exclui = documento in regra["documentos"]
    aplicada = exclui and forma is not None
    ficam = [c for c in de_fora if not aplicada or serve_a_forma(regra, forma, c.get("forma"))]
    return ficam, {"a_forma_exclui": exclui, "aplicada": aplicada, "tiradas": len(de_fora) - len(ficam)}


def as_primeiras(compras: list[dict[str, Any]], documento: str, forma: str | None, regra: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """As que podem servir e vão ao modelo, e o que a regra da forma fez. São as primeiras da busca (as_que_o_modelo_le) e, das que vieram a mais, as que a forma
    diz que costumam ter o documento e as da coisa mais comum."""
    ficam, da_forma = _que_podem_servir(compras, documento, forma, regra)
    a_mais = lambda qual: [c for c in ficam if c.get("a_mais") == qual]  # noqa: E731
    vao = [*as_que_o_modelo_le(a_mais(None)), *[c for c in a_mais("propria") if _posto(c, documento, forma, {}) == 1][:MAIS_PELA_FORMA], *a_mais("comum")[:MAIS_COMUNS]]
    return list({c["chave"]: c for c in reversed(vao)}.values())[::-1], da_forma


VISTA_SEM_O_DOCUMENTO = 5


def _posto(compra: dict[str, Any], documento: str, forma: str | None, vistos: dict[str, bool]) -> int:
    """O lugar da compra na ordem: 0 é a que uma consulta anterior abriu, e 5 a que se sabe que não tem (Decisão 203, 23/12/2026).
    Sem consulta anterior vale a forma, nos três documentos que o redator escreve: primeiro a licitação, depois a que só aparece pelo contrato, que não diz a forma, e por fim
    a dispensa. Entre as que não dizem, o valor separa: acima de 80 mil reais elas entregaram o edital em 71 de cada 100 e o estudo em 31, e até 20 mil, em 42 e 18.
    Só muda a ordem de quem pede licitação ou não disse a forma. Quem pede dispensa ou credenciamento fica com a ordem da busca, para não perder as dele, e no edital vem
    antes a compra que se sabe da mesma forma, depois a que não a diz."""
    visto = vistos.get(compra["chave"])
    if visto is not None:
        return 0 if visto else VISTA_SEM_O_DOCUMENTO
    da_compra, cara = (compra.get("forma") or "").removesuffix(REGISTRO_DE_PRECOS), compra.get("acima_da_dispensa", False)
    if documento == "contrato" or (forma is not None and forma.removesuffix(REGISTRO_DE_PRECOS) not in LICITACAO):
        return 2 if documento != EDITAL else 1 if da_compra == forma else 2 if not cara or da_compra else 3
    return 1 if da_compra in LICITACAO else 4 if da_compra else 2 if cara else 3


def com_o_documento_na_frente(primeiras: list[dict[str, Any]], documento: str, forma: str | None, vistos: dict[str, bool]) -> list[dict[str, Any]]:
    """As mesmas compras, com as que têm o documento na frente. Quem entra na lista não muda, e entre iguais vale a ordem da busca."""
    return sorted(_com_o_que_se_sabe(primeiras, vistos), key=lambda c: _posto(c, documento, forma, vistos))


def _com_o_que_se_sabe(compras: list[dict[str, Any]], vistos: dict[str, bool]) -> list[dict[str, Any]]:
    return [{**c, "tem_o_documento": vistos[c["chave"]]} if c["chave"] in vistos else c for c in compras]


# ---------- o portal e o texto ----------

def texto_pelo_pdfium(corpo: bytes, passou_do_tempo: Callable[[], bool] = lambda: False) -> str:
    """O texto do PDF pelo pdfium, uma página por \\f. Nos 27 PDFs da amostra de 22/12/2026 ele deu as mesmas palavras do pdftotext (99,8%
    ou mais) e menos tempo na maioria. Há PDF que leva um terço de segundo por página (um de 54 páginas levou 18 s no Mac em 24/12/2026), e por isso ele
    olha o relógio a cada página."""
    import pypdfium2  # só aqui: a chamada que termina em "nenhum" não paga a importação
    try:
        pdf = pypdfium2.PdfDocument(corpo)
    except pypdfium2.PdfiumError as erro:
        raise arquivos.ArquivoIlegivel(f"o PDF nao abriu ({erro})") from None
    try:
        paginas = []
        for i in range(min(len(pdf), MAXIMO_DE_PAGINAS)):
            if passou_do_tempo():
                raise arquivos.ArquivoIlegivel(f"a leitura do PDF passou do tempo na pagina {i + 1}")
            pagina = pdf[i]
            trecho = pagina.get_textpage()
            paginas.append(trecho.get_text_bounded().replace("\r\n", "\n"))
            trecho.close()
            pagina.close()
    except pypdfium2.PdfiumError as erro:
        raise arquivos.ArquivoIlegivel(f"o PDF nao abriu inteiro ({erro})") from None
    finally:
        pdf.close()
    return "\f".join(paginas)


def documento_da_lista(lista: Any, documento: str = EDITAL) -> dict[str, Any] | None:
    """O arquivo ativo do documento pedido, o de número mais alto, porque a retificação entra no portal como arquivo novo, com número maior.
    Entre vários arquivos do tipo edital valem primeiro os que dizem "edital" no título: há órgão que publica o estudo e o termo de
    referência com o tipo do edital (47970769000104-1-000624/2026, lida em 23/12/2026), e há o que publica uma planilha nesse tipo e o edital
    em "outros documentos" (00627781000149-1-000059/2026). A compra direta tem o aviso no lugar do edital, e
    ele só vale com "aviso" no título, porque nesse tipo também saem o ato de autorização e o termo (18715383000140-2-000593/2026)."""
    ativos = sorted((a for a in lista if isinstance(a, dict) and a.get("statusAtivo", True) is not False
                     and type(a.get("sequencialDocumento")) is int), key=lambda a: a["sequencialDocumento"]) if isinstance(lista, list) else []

    def com(tipo: int, palavra: str = "") -> list[dict[str, Any]]:
        return [a for a in ativos if a.get("tipoDocumentoId") == tipo and palavra in str(a.get("titulo") or "").lower()]

    if documento != EDITAL:   # sem o tipo certo vale o título: há órgão que publica o termo e o estudo como "Outros Documentos" (24/12/2026)
        achados = (com(DOCUMENTOS[documento]) or (com(TIPO_PROJETO_BASICO) if documento == "termo_de_referencia" else [])
                   or [a for a in ativos if documento_do_titulo(a.get("titulo")) == documento])
    else:
        achados = (com(TIPO_EDITAL, "edital") or com(TIPO_OUTROS, "edital") or com(TIPO_EDITAL, "aviso") or com(TIPO_AVISO, "aviso")
                   or com(TIPO_OUTROS, "aviso") or com(TIPO_EDITAL))
    return achados[-1] if achados else None


_DO_FIM_DA_COMPRA = re.compile(r"\b(?:atas?|homologac\w*|adjudicac\w*|ratificac\w*|extratos?|parecer(?:es)?|impugnac\w*|esclareciment\w*|recursos?|contrarraz\w*|"
                              r"propostas?|catalogos?|certid\w*|resultados?|vencedor\w*|julgamento|empenhos?|contratos?|despachos?|mapa|publicac\w*)\b")


_EM_WORD, _EM_PDF = re.compile(r"\b(?:docx?|odt|rtf|word|editavel)\b"), re.compile(r"\bpdf\b")


def _o_titulo(arquivo: dict[str, Any]) -> str:
    return re.sub(r"[^a-z0-9]+", " ", partes.dobra(str(arquivo.get("titulo") or "")))


def _depois_do_escaneado(arquivo: dict[str, Any]) -> int:
    """O lugar dos outros arquivos quando um não deu texto: primeiro o que se diz em Word, depois o que não diz o formato (43 de cada 100 títulos) e por fim o PDF."""
    titulo = _o_titulo(arquivo)
    return 0 if _EM_WORD.search(titulo) else 2 if _EM_PDF.search(titulo) else 1


def arquivos_a_abrir(lista: Any, documento: str) -> list[tuple[dict[str, Any], bool]]:
    """Os arquivos ativos em que o documento pode estar, na ordem de abrir, e se o arquivo é o próprio documento pelo tipo que o
    órgão marcou no portal. Primeiro o que é o documento (documento_da_lista). Depois os que costumam trazê-lo dentro: o termo, para quem pede o estudo, o
    edital ou o aviso, e o resto do que o órgão publicou na abertura da compra. O que o título diz ser do fim da compra (ata, homologação, parecer) fica
    de fora. O contrato mora num registro só dele, e nada mais se abre atrás dele."""
    proprio = documento_da_lista(lista, documento)
    ordem = [proprio] if proprio else []
    if documento != "contrato":
        ordem += [a for a in (documento_da_lista(lista, d) for d in {"estudo_tecnico": ("termo_de_referencia", EDITAL), "termo_de_referencia": (EDITAL,)}.get(documento, ())) if a]
        ativos = [a for a in lista if isinstance(a, dict) and a.get("statusAtivo", True) is not False and type(a.get("sequencialDocumento")) is int] \
            if isinstance(lista, list) else []
        # o edital não se procura no que não é edital nem aviso: em 25 compras sem um dos dois, abrir o resto não o achou nenhuma vez
        for tipo in (TIPO_EDITAL, TIPO_AVISO, *(() if documento == EDITAL else (TIPO_ATO, TIPO_OUTROS))):
            ordem += sorted((a for a in ativos if a.get("tipoDocumentoId") == tipo and not _DO_FIM_DA_COMPRA.search(_o_titulo(a))),
                            key=lambda a: -a["sequencialDocumento"])
    e_o_documento = lambda a: a is proprio and (documento == EDITAL or a.get("tipoDocumentoId") in (DOCUMENTOS[documento], TIPO_PROJETO_BASICO))  # noqa: E731
    unicos: dict[int, dict[str, Any]] = {}
    for a in ordem:
        unicos.setdefault(a["sequencialDocumento"], a)
    return [(a, e_o_documento(a)) for a in unicos.values()]


def documento_de_dentro(texto: str, documento: str) -> str | None:
    """O trecho do arquivo que é o documento pedido, pela mesma separação que serve às compras de Contagem (contato/partes_do_documento_da_compra.py). Só
    vale o que ela dá por certo, porque é a regra do que chega ao redator. Entre dois do mesmo tipo vale o que está inteiro, e entre os inteiros o maior."""
    trechos = [partes.texto_da_parte(texto, p) for p in partes.separar_em_partes(texto) if p.tipo == documento and p.separacao == partes.SEGURA]
    return max(trechos, key=lambda trecho: (partes.esta_inteiro(documento, trecho), len(trecho)), default=None)


def _pela_mesma_conexao(url: str, maximo: int) -> tuple[int, bytes, bool]:
    """O pedido ao portal por uma conexão que fica aberta de um para o outro (contato/nuvem.py), em vez de um aperto de mão novo por pedido: a função roda nos Estados Unidos, e ali a
    lista levou 0,64 s e o arquivo 2,1 s na mediana, contra 0,11 s e 0,36 s no Mac (26/12/2026). A pausa entre os pedidos é a mesma de sempre. O redirecionamento, que não
    apareceu nos pedidos medidos, segue pelo urllib depois da pausa."""
    from contato import documentos_da_compra_leitor as leitor
    endereco = urllib.parse.urlsplit(leitor.endereco_seguro(url))
    try:
        with nuvem.conexao(endereco.netloc) as con:
            con.sock.settimeout(RESPOSTA_DO_PORTAL_S)
            con.request("GET", endereco.path + (f"?{endereco.query}" if endereco.query else ""), headers={"User-Agent": leitor.USER_AGENT, "Accept": "application/json, application/pdf, */*"})
            resposta = con.getresponse()
            declarado = resposta.getheader("Content-Length")
            grande = resposta.status == 200 and bool(declarado) and declarado.isdigit() and int(declarado) > maximo
            corpo = b"" if grande else resposta.read(maximo + 1)
            if grande or len(corpo) > maximo or resposta.getheader("Connection", "").lower() == "close":
                con.close()
    except http.client.HTTPException as erro:
        raise urllib.error.URLError(erro) from None
    if 300 <= resposta.status < 400:
        time.sleep(leitor.ESPERA_ENTRE_PEDIDOS_S)
        return leitor.buscar_do_portal(url, maximo, RESPOSTA_DO_PORTAL_S)
    return (resposta.status, corpo[:maximo], grande or len(corpo) > maximo) if resposta.status == 200 else (resposta.status, b"", False)


def _do_portal(base: str, qual: str, baixar: Baixar | None, ritmo: Any, relogio: Callable[[], float],
               fim_do_pedido: float, objeto: str | None = None) -> tuple[str, dict[str, Any], str, dict[str, float]]:
    """(situação, documento, texto, tempos) do registro que mora no endereço base: a lista de arquivos e, um de cada vez, os que podem trazer o documento,
    até um deles o entregar inteiro. São até MAXIMO_DE_ARQUIVOS lidos, e o que não deu texto não conta (_depois_do_escaneado). Sem nenhum inteiro vale o primeiro que entregou alguma coisa. Sem nenhuma entrega, a situação é a do arquivo que era o
    próprio documento, ou "sem_documento". `fim_do_pedido` é a hora do relógio em que tudo tem de estar pronto, e o arquivo que ela não deixou abrir dá
    "sem_tempo", porque não se sabe se o documento está nele. `objeto` é o da compra, para barrar o documento de outra."""
    from contato import documentos_da_compra_leitor as leitor
    baixar = baixar or _pela_mesma_conexao
    tempos: dict[str, float] = {}

    def pede(nome: str, url: str, maximo: int) -> tuple[int, bytes, bool]:
        t = relogio()
        ritmo.esperar()
        tempos["espera_entre_pedidos"] = tempos.get("espera_entre_pedidos", 0.0) + (relogio() - t) * 1000
        t = relogio()
        try:
            return baixar(url, maximo)
        finally:
            ritmo.respondeu()
            tempos[nome] = tempos.get(nome, 0.0) + (relogio() - t) * 1000

    documento: dict[str, Any] = {}
    fim: tuple[str, dict[str, Any], str] = ("sem_documento", {}, "")
    try:
        codigo, corpo, _ = pede("lista_de_arquivos", base + "/arquivos", leitor.MAXIMO_DA_LISTA_BYTES)
        leitor._conferir("a lista de arquivos", codigo, corpo)
        if codigo == 404:   # "Compra não encontrada": o órgão a tirou do portal, e não adianta tentar de novo
            return "sem_documento", {"motivo": "nao esta mais no portal"}, "", tempos
        if codigo not in (200, leitor.HTTP_SEM_CONTEUDO):
            return "portal_falhou", {"motivo": f"HTTP {codigo} na lista de arquivos"}, "", tempos
        fila, lidos, tentados = arquivos_a_abrir(json.loads(corpo) if codigo == 200 else [], qual), 0, 0
        while fila and lidos < MAXIMO_DE_ARQUIVOS and tentados < MAXIMO_DE_TENTATIVAS:
            arquivo, proprio = fila.pop(0)
            if relogio() > fim_do_pedido - (DEPOIS_DO_ESCANEADO_S if tentados > lidos else ULTIMO_ARQUIVO_S):
                fim = fim if fim[0] == "entregue" else ("sem_tempo", documento, "")
                break
            numero = arquivo["sequencialDocumento"]
            documento = {"sequencial": numero, "titulo": arquivo.get("titulo"), "tipo": arquivo.get("tipoDocumentoNome"), "endereco": f"{base}/arquivos/{numero}"}
            codigo, corpo, grande = pede("arquivo", documento["endereco"], MAXIMO_DO_ARQUIVO_BYTES)
            leitor._conferir("o documento", codigo, corpo)
            t = relogio()
            situacao, texto = _le_o_arquivo(codigo, corpo, grande, qual, proprio, documento, objeto, lambda: relogio() > fim_do_pedido)
            tempos["texto"] = tempos.get("texto", 0.0) + (relogio() - t) * 1000
            if situacao == "entregue" and documento.get("inteiro", True):
                return situacao, documento, texto, tempos
            if fim[0] != "entregue" and (situacao == "entregue" or fim[0] == "sem_documento"):
                fim = (situacao, documento, texto)
            tentados += 1
            if situacao in SEM_LEITURA:
                fila.sort(key=lambda outro: _depois_do_escaneado(outro[0]))
            else:
                lidos += 1
    except leitor.FonteRecusou as erro:
        return "portal_recusou", {**documento, "motivo": para_o_log(erro)[:200], "recusa": DO_ROBO if codigo in (200, 429) else DA_COMPRA}, "", tempos
    except (urllib.error.URLError, TimeoutError, OSError) as erro:
        return "portal_falhou", {**documento, "motivo": leitor.motivo_sem_resposta(erro), "recusa": SEM_RESPOSTA}, "", tempos
    except ValueError:
        return "portal_falhou", {"motivo": "a lista de arquivos nao e um JSON"}, "", tempos
    return *fim, tempos


_FORMA_NO_TEXTO = re.compile(r"\b(?:(credenciamento)|(dispensa|contratacao direta)|(inexigibilidade)|(pregao|concorrencia|tomada de precos))\b")
_NOME_DO_PROCESSO = re.compile(r"\s*(?:n[º°o.]|eletronic|presencial|srp\b|\d)")      # o que vem depois do nome da forma quando ele é o do processo: "pregão eletrônico nº 12"


def forma_do_edital(texto: str) -> str | None:
    """A forma da compra que o começo do edital ou do aviso diz, ou None: a que é o nome do processo e, sem ela, a primeira que aparece. Só vale a palavra inteira, porque
    "indispensável" não é dispensa, e a seção "do credenciamento" de um pregão não é o nome dele. O credenciamento é feito por inexigibilidade, e ganha dela também quando
    não traz o número dele. Os nomes são os de FORMAS, e a licitação sai como pregão, porque pela regra as licitações servem entre si."""
    comeco = partes.dobra(texto[:3000])
    achadas = [(("credenciamento", "dispensa", "inexigibilidade", "pregao_eletronico")[a.lastindex - 1], a.end()) for a in _FORMA_NO_TEXTO.finditer(comeco)]
    do_processo = [forma for forma, fim in achadas if _NOME_DO_PROCESSO.match(comeco, fim)]
    dita = next(iter([*do_processo, *(forma for forma, _ in achadas)]), None)
    return "credenciamento" if dita == "inexigibilidade" and any(forma == "credenciamento" for forma, _ in achadas) else dita


def _le_o_arquivo(codigo: int, corpo: bytes, grande: bool, qual: str, proprio: bool, documento: dict[str, Any], objeto: str | None = None,
                  passou_do_tempo: Callable[[], bool] = lambda: False) -> tuple[str, str]:
    """A situação e o texto do documento pedido, num arquivo já baixado. `documento` ganha o que se soube do arquivo. O arquivo que o órgão marcou como o
    documento sai completo. Dos outros sai só a parte que é o documento, e o que se chama como ele sai completo quando a separação não achou nenhuma. O arquivo
    que não fala do objeto da compra é de outra, e nada dele sai."""
    if codigo != 200:
        documento["motivo"] = f"HTTP {codigo} no arquivo"
        return "portal_falhou", ""
    if grande:
        documento["motivo"] = f"passa de {MAXIMO_DO_ARQUIVO_BYTES // (1024 * 1024)} MiB"
        return "grande_demais", ""
    documento["bytes"] = len(corpo)
    try:
        lido = arquivos.texto_do_arquivo(corpo, pdf=lambda pdf: texto_pelo_pdfium(pdf, passou_do_tempo), doc=texto_do_doc.texto)
    except arquivos.ArquivoIlegivel as erro:
        documento["motivo"] = para_o_log(erro)[:200]
        return "sem_tempo" if passou_do_tempo() else "sem_texto", ""
    texto = lido.texto.replace("\x00", "")
    de_outra = partes.de_outra_compra(objeto, texto, fracao=partes.FRACAO_DO_OBJETO_DE_FORA) if lido.situacao is None and qual in partes.PRINCIPAIS else None
    if de_outra:
        documento["motivo"] = de_outra
        return "sem_documento", ""
    if lido.situacao is None and not proprio:
        dentro = documento_de_dentro(texto, qual)
        if dentro is None and documento_do_titulo(documento["titulo"]) != qual:
            return "sem_documento", ""
        texto = dentro or texto
        documento["de_dentro"] = dentro is not None
    guardado = texto[:MAXIMO_DO_TEXTO]
    nota = qualidade.nota(guardado) if lido.situacao is None and guardado.strip() else None
    if nota is None or not nota.bom:
        documento["motivo"] = lido.situacao or (nota.motivo if nota else "vazio")
        return "sem_texto", ""
    documento.update(paginas=guardado.count("\f") + 1, caracteres=len(guardado), cortado=len(texto) > len(guardado) or lido.documentos_de_fora > 0)
    if qual in partes.PRINCIPAIS:
        documento["inteiro"] = partes.esta_inteiro(qual, guardado)
        if not documento["inteiro"] and len(guardado) < MENOR_DOCUMENTO:
            documento["motivo"] = f"tem so {len(guardado)} letras, e nao as secoes do documento"
            return "sem_documento", ""
    if qual == EDITAL:
        documento["forma"] = forma_do_edital(guardado)
    return "entregue", guardado


# ---------- as duas operações ----------

def _confere_o_documento(documento: Any) -> None:
    if not isinstance(documento, str) or documento not in DOCUMENTOS:
        raise EntradaInvalida(f"documento tem de ser um de {sorted(DOCUMENTOS)}")


def _um_por_orgao(compras: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """As mesmas compras, com a primeira de cada órgão antes das outras dele. O órgão repete o hábito de publicar: das compras abertas em 24 e 25/12/2026, a
    segunda do órgão que não entregou o estudo técnico da primeira nunca o entregou (48 pares), e o termo de referência saiu em 5 de 23."""
    dos_orgaos = [c["chave"].split("-")[0] for c in compras]
    return [c for repetida in (False, True) for n, c in enumerate(compras) if (dos_orgaos[n] in dos_orgaos[:n]) is repetida]


def as_da_tela(primeiras: list[dict[str, Any]], decisao: dict[str, Any], posto: Callable[[dict[str, Any]], int]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(as 3 da tela, as de reserva), cada uma com a "relacao" que o modelo disse que ela tem com o pedido: igual, parecida ou nenhuma. É a ordem final, e a página não
    a muda. As iguais vêm antes das parecidas, e dentro de cada grupo as que têm ou costumam ter o documento (_posto, a Decisão 203), depois as que mais respostas do modelo
    citaram, com um órgão de cada vez (_um_por_orgao). As que já se sabe que não têm o documento ficam atrás das que podem ter. Quando elas não completam as 3, entram as
    seguintes da busca. A reserva são as outras iguais e parecidas que podem ter o documento, e fecham a lista as duvidosas, que só uma das respostas do modelo
    citou: elas também dizem "parecida". Nela vale só a ordem do modelo, sem a forma: ali o sistema abre uma por uma e para em 3, e a que mais respostas citaram tem de ser
    aberta antes. No pedido 3 da medida de 25/12/2026, à tarde, a certa foi citada pelas 3 e estava atrás das que diziam ser licitação. A primeira da tela sai como escolhida
    só quando é igual e pode ter o documento."""
    grupos = ((decisao["iguais"], juiz.IGUAL), (decisao["parecidas"], juiz.PARECIDA), (decisao.get("duvidosas", []), juiz.PARECIDA))
    ditas = [[{**primeiras[n - 1], "relacao": relacao} for n in quais] for quais, relacao in grupos]
    ordem = [c for sem_o_documento in (False, True) for quais in ditas for c in _um_por_orgao([c for c in sorted(quais, key=posto) if (posto(c) == VISTA_SEM_O_DOCUMENTO) is sem_o_documento])]
    ja = {c["chave"] for c in ordem}
    ordem += sorted(({**c, "relacao": juiz.NENHUMA} for c in primeiras if c["chave"] not in ja), key=posto)
    marca = bool(ordem) and ordem[0]["relacao"] == juiz.IGUAL and posto(ordem[0]) != VISTA_SEM_O_DOCUMENTO
    na_tela = {c["chave"] for c in ordem[:QUANTAS_DEVOLVE]}
    reserva = [c for quais in ditas for c in _um_por_orgao(quais) if c["chave"] not in na_tela and posto(c) != VISTA_SEM_O_DOCUMENTO][:QUANTAS_DE_RESERVA]
    return [{**c, "escolhida_pelo_juiz": marca and n == 0} for n, c in enumerate(ordem[:QUANTAS_DEVOLVE])], [{**c, "escolhida_pelo_juiz": False} for c in reserva]


def _voto_no_prazo(objeto: str, numeradas: list[dict[str, Any]], sobra: Callable[[], float]) -> dict[str, Any]:
    """As respostas do modelo, no menor tempo entre TEMPO_DO_MODELO_S e o que sobra do pedido depois da busca e da leitura da chave."""
    chave = juiz.chave_do_parametro(os.environ.get(VARIAVEL_PARAMETRO_DO_JUIZ, ""))
    prazo = min(TEMPO_DO_MODELO_S, sobra())
    if prazo <= 0:
        raise juiz.ErroDoJuiz("a busca gastou o prazo do pedido")
    return juiz.julgar_todas_as_iguais(objeto, numeradas, chave, prazo_s=prazo,
                                       chamada=lambda chave, corpo: juiz.chamar(chave, {**corpo, "max_tokens": MAX_TOKENS_DE_FORA}, tempo=prazo))


def _nomes_no_prazo(objeto: str) -> dict[str, Any]:
    return juiz.nomes_por_maioria(objeto, juiz.chave_do_parametro(os.environ.get(VARIAVEL_PARAMETRO_DO_JUIZ, "")))


def _confere_a_forma(forma: Any) -> None:
    if forma is not None and forma not in _formas_validas():
        raise EntradaInvalida(f"forma tem de ser uma de {sorted(FORMAS.values())}, com o fim {REGISTRO_DE_PRECOS} no registro de precos")


def quem_serve(regra: dict[str, Any], documento: str, forma: str | None, com_a_forma: Iterable[str]) -> Callable[[str, str | None], bool]:
    """A regra da forma para um pedido: recebe a chave de uma compra e a forma que o documento dela diz, e responde se ele serve de modelo. As de `com_a_forma` já
    passaram na regra pela modalidade que o portal informou, e o que o texto diz não muda isso."""
    sabidas = frozenset(com_a_forma)
    return lambda chave, dita: forma is None or documento not in regra["documentos"] or chave in sabidas or serve_a_forma(regra, forma, dita)


def _textos_da_busca(objeto: str, nomes: list[str], comum: str | None, documento: str, forma: str | None) -> list[str]:
    """Os textos da busca principal: o pedido, os nomes da coisa da frente e, na dispensa e no credenciamento, o nome com a palavra da forma. O aviso de dispensa e o edital de
    credenciamento só servem a quem pede a mesma forma, e quase sempre é a palavra dela, no objeto, que os separa do pregão da mesma coisa."""
    da_frente = nomes[:juiz.NOMES_DA_FRENTE]
    com_a_palavra = [f"{forma} {n}" for n in (*da_frente[:1], comum) if n] if documento == EDITAL and forma in DITAS_NO_OBJETO else []
    return [objeto, *(n for n in da_frente if n.lower() != objeto.lower()), *com_a_palavra]


def _os_nomes(nomes: Any, comum: Any) -> list[str] | None:
    if not (nomes is None or isinstance(nomes, list) and len(nomes) <= juiz.QUANTOS_NOMES) or not all(isinstance(n, str) and len(n) <= juiz.TAMANHO_DO_NOME for n in [*(nomes or []), comum or ""]):
        raise EntradaInvalida(f"nomes sao ate {juiz.QUANTOS_NOMES} textos, e comum um so, de ate {juiz.TAMANHO_DO_NOME} caracteres")
    return nomes


def sugerir(objeto: Any, forma: Any = None, documento: Any = EDITAL, prova: Any = False, nomes: Any = None, comum: Any = None, *, buscar: Buscar | None = None,
            procurar: Procurar | None = None, julgar: Callable[[str, list[dict[str, Any]]], dict[str, Any]] | None = None, nomear: Callable[[str], dict[str, Any]] | None = None,
            regra: Callable[[], dict[str, Any]] = ler_regra, relogio: Callable[[], float] = time.perf_counter,
            ja_vistos: Callable[[list[str], str, Callable[[str, str | None], bool]], dict[str, bool]] | None = None) -> dict[str, Any]:
    """Até 3 compras de outros órgãos e até 12 de reserva: as que o juiz disse serem a mesma coisa do pedido, depois as parecidas e, se elas não completam as 3,
    as seguintes da busca. Sem os `nomes`, a função os pergunta ao modelo antes de procurar, e isso soma perto de 1 segundo."""
    if not isinstance(objeto, str) or not TAMANHO_DO_OBJETO[0] <= len(objeto.strip()) <= TAMANHO_DO_OBJETO[1]:
        raise EntradaInvalida("objeto tem de ser um texto de {} a {} caracteres".format(*TAMANHO_DO_OBJETO))
    _confere_a_forma(forma)
    _confere_o_documento(documento)
    if not isinstance(prova, bool):
        raise EntradaInvalida("prova tem de ser verdadeiro ou falso")
    ditos: dict[str, Any] = {"nomes": _os_nomes(nomes, comum), "comum": comum, "custo_usd": 0.0}
    objeto = texto_sem_cpf(objeto.strip())
    inicio = relogio()
    tempos: dict[str, float] = {}
    if ditos["nomes"] is None:
        try:
            ditos = (nomear or _nomes_no_prazo)(objeto)
        except juiz.ErroDoJuiz as erro:      # sem os nomes, a busca é a do pedido
            print(para_o_log(f"[edital-de-fora] sem os nomes da coisa: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
            ditos = {"nomes": [], "comum": None, "custo_usd": 0.0}
        tempos["nomes"] = (relogio() - inicio) * 1000
    limpos, o_comum = [texto_sem_cpf(n) for n in ditos["nomes"]], texto_sem_cpf(ditos["comum"] or "") or None
    r: dict[str, Any] = {"situacao": "nenhuma", "compras": [], "juiz": None, "custo_do_modelo_usd": ditos["custo_usd"], "nomes": limpos, "comum": o_comum}

    def fecha(situacao: str, **mais: Any) -> dict[str, Any]:
        tempos["total"] = (relogio() - inicio) * 1000
        r.update({"situacao": situacao, **mais, "tempos_ms": {k: round(v, 1) for k, v in tempos.items()}})
        return r

    t = relogio()
    try:
        achadas = (procurar or (procura_com(buscar) if buscar else PROCURA_PADRAO))(_textos_da_busca(objeto, limpos, o_comum, documento, forma), o_comum, registro_do(documento))
    except BuscaFalhou as erro:
        tempos["busca"] = (relogio() - t) * 1000
        return fecha("busca_falhou", motivo=str(erro))
    tempos["busca"] = (relogio() - t) * 1000
    da_forma = regra()
    primeiras, r["regra_da_forma"] = as_primeiras(achadas, documento, forma, da_forma)
    primeiras = com_o_documento_na_frente(primeiras, documento, forma, {})
    if prova:
        r["prova"] = {"achadas_pela_busca": len(achadas), "primeiras": [{"numero": i, **c} for i, c in enumerate(primeiras, 1)]}
    if not primeiras:
        return fecha("nenhuma", motivo="a busca nao trouxe compra de outro orgao que possa servir")
    numeradas = [{"numero": i, "chave_compra": c["chave"], "objeto": corta_sem_cpf(c["objeto"], LETRAS_PARA_O_MODELO)} for i, c in enumerate(primeiras, 1)]
    t = relogio()
    # o que as consultas anteriores descobriram é lido enquanto o modelo responde, e só muda a ordem da tela
    fila = ThreadPoolExecutor(1)
    serve = quem_serve(da_forma, documento, forma, [c["chave"] for c in primeiras if c.get("forma")])
    lendo = fila.submit(ja_vistos, [c["chave"] for c in primeiras], documento, serve) if ja_vistos else None
    fila.shutdown(wait=False)
    try:
        decisao = julgar(objeto, numeradas) if julgar else _voto_no_prazo(objeto, numeradas, lambda: PRAZO_DO_PEDIDO_S - (relogio() - inicio))
    except juiz.ErroDoJuiz as erro:
        tempos["juiz"] = (relogio() - t) * 1000
        na_ordem = com_o_documento_na_frente(primeiras, documento, forma, lendo.result() if lendo else {})
        return fecha("juiz_falhou", motivo=para_o_log(erro)[:200], primeiras_da_busca=[{**c, "escolhida_pelo_juiz": False} for c in na_ordem[:QUANTAS_DEVOLVE]])
    tempos["juiz"] = (relogio() - t) * 1000
    vistos = lendo.result() if lendo else {}
    r["juiz"] = decisao
    r["custo_do_modelo_usd"] = round(r["custo_do_modelo_usd"] + decisao.get("custo_usd", 0.0), 8)
    compras, reserva = as_da_tela(_com_o_que_se_sabe(primeiras, vistos), decisao, lambda c: _posto(c, documento, forma, vistos))
    if not decisao["iguais"] and not decisao["parecidas"]:
        return fecha("nenhuma", motivo="o juiz nao achou, nas primeiras, compra da mesma coisa nem parecida", recusadas_pelo_juiz=compras)
    return fecha("encontradas", compras=compras, reserva=reserva)


def _nomes_largos_no_prazo(pedido: str) -> dict[str, Any]:
    return juiz.nomes_largos(pedido, juiz.chave_do_parametro(os.environ.get(VARIAVEL_PARAMETRO_DO_JUIZ, "")))


def _voto_da_segunda(pedido: str, numeradas: list[dict[str, Any]]) -> dict[str, Any]:
    return juiz.julgar_todas_as_iguais(pedido, numeradas, juiz.chave_do_parametro(os.environ.get(VARIAVEL_PARAMETRO_DO_JUIZ, "")), prazo_s=TEMPO_DO_MODELO_S,
                                       quantas=VOTOS_DA_SEGUNDA, bastam=VOTOS_DA_SEGUNDA,
                                       chamada=lambda chave, corpo: juiz.chamar(chave, {**corpo, "max_tokens": MAX_TOKENS_DA_SEGUNDA}, tempo=TEMPO_DO_MODELO_S))


def segunda_procura(pedido: str, nomes: list[str], comum: str | None, documento: str, forma: str | None, *, da_tela: Iterable[str] = (),
                    sem_o_documento: Callable[[list[str]], set[str]] = lambda chaves: set(), procurar: Procurar | None = None, procurar_larga: ProcurarLarga | None = None,
                    nomear: Callable[[str], dict[str, Any]] | None = None, julgar: Callable[[str, list[dict[str, Any]]], dict[str, Any]] | None = None,
                    regra: Callable[[], dict[str, Any]] = ler_regra) -> dict[str, Any]:
    """As compras da mesma coisa que a busca principal não trouxe: {"achadas" (na ordem de abrir, com a "relacao" igual), "nomes", "custo_usd"}. Ela procura com os nomes que
    ficaram fora da principal e com o tipo do que se contrata (juiz.nomes_largos), porque num pedido da medida os nomes eram todos do assunto e nenhum dizia o serviço. Tira o que
    o modelo já leu, refazendo a lista da principal, as da tela e as que já se sabe que não têm o documento, e pergunta de até CANDIDATAS_DA_SEGUNDA quais são a mesma coisa. As
    só parecidas não saem: elas ficam atrás das parecidas da reserva, que o modelo já viu com as outras."""
    pedido, custo = corta_sem_cpf(pedido, LETRAS_DO_PEDIDO_NA_SEGUNDA), 0.0
    da_frente = {n.lower() for n in (pedido, *nomes[:juiz.NOMES_DA_FRENTE])}
    try:
        largos = (nomear or _nomes_largos_no_prazo)(pedido)
        custo += largos["custo_usd"]
    except juiz.ErroDoJuiz as erro:      # sem eles, vão só os nomes que o modelo já deu
        print(para_o_log(f"[edital-de-fora] segunda procura sem os nomes largos: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
        largos = {"nomes": []}
    textos = list(dict.fromkeys(n for n in (*nomes[juiz.NOMES_DA_FRENTE:], *largos["nomes"]) if n.lower() not in da_frente))
    r: dict[str, Any] = {"achadas": [], "nomes": textos, "custo_usd": custo}
    if not textos:
        return r
    registro, da_forma = registro_do(documento), regra()
    ja = {c["chave"] for c in as_primeiras((procurar or PROCURA_PADRAO)(_textos_da_busca(pedido, nomes, comum, documento, forma), comum, registro), documento, forma, da_forma)[0]} | set(da_tela)
    novas = [c for c in _que_podem_servir((procurar_larga or PROCURA_LARGA_PADRAO)(textos, registro), documento, forma, da_forma)[0] if c["chave"] not in ja]
    sem = sem_o_documento([c["chave"] for c in novas]) if novas else set()
    novas = [c for c in novas if c["chave"] not in sem][:CANDIDATAS_DA_SEGUNDA]
    if not novas:
        return r
    numeradas = [{"numero": i, "chave_compra": c["chave"], "objeto": corta_sem_cpf(c["objeto"], LETRAS_DA_SEGUNDA)} for i, c in enumerate(novas, 1)]
    decisao = (julgar or _voto_da_segunda)(pedido, numeradas)
    iguais = sorted((novas[n - 1] for n in decisao["iguais"]), key=lambda c: _posto(c, documento, forma, {}))
    return {**r, "achadas": [{**c, "relacao": juiz.IGUAL, "escolhida_pelo_juiz": False} for c in _um_por_orgao(iguais)], "custo_usd": round(custo + decisao.get("custo_usd", 0.0), 8)}


def chave_do_pedido(pedido: str, documento: str, forma: str | None) -> str:
    """O nome do que a segunda procura guarda, igual no adiantar e na conferidas."""
    return hashlib.sha256(f"{documento}|{forma or ''}|{texto_sem_cpf(pedido.strip())}".encode()).hexdigest()[:32]


def _endereco(chave: Any, documento: str) -> str:
    from contato.documentos_da_compra_leitor import URL_COMPRA
    achou = CHAVE.match(chave) if isinstance(chave, str) else None
    if not achou or (achou[2] == "2") != (registro_do(documento) == CONTRATO):
        raise EntradaInvalida("chave tem de ser a da compra no portal (CNPJ-1-SEQUENCIAL/ANO), ou a do contrato (CNPJ-2-...) no pedido de contrato")
    return (URL_CONTRATO if achou[2] == "2" else URL_COMPRA).format(cnpj=achou[1], ano=int(achou[4]), seq=int(achou[3]))


def _baixa_e_guarda(chave: str, documento: str, deposito: Any, baixar: Baixar | None, ritmo: Any, relogio: Callable[[], float],
                    fim_do_pedido: float, objeto: str | None) -> dict[str, Any]:
    inicio = relogio()
    situacao, arquivo, lido, tempos = _do_portal(_endereco(chave, documento), documento, baixar, ritmo, relogio, fim_do_pedido, objeto)
    tempos["total"] = (relogio() - inicio) * 1000
    r = {"situacao": situacao, "chave": chave, "documento": arquivo, "texto": lido or None, "tempos_ms": {k: round(v, 1) for k, v in tempos.items()}}
    if deposito is not None and situacao in PASSAGEIRAS:
        deposito.anotar_falha(chave, documento, do_robo=arquivo.get("recusa") == DO_ROBO)
    elif deposito is not None:
        deposito.guardar(chave, documento, r)
    return r


def _objetos(objetos: Any) -> dict[str, str]:
    if not isinstance(objetos, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in objetos.items()):
        raise EntradaInvalida("os objetos têm de vir como {chave da compra: objeto}")
    return objetos


def texto(chave: Any, documento: Any = EDITAL, objeto: Any = None, *, deposito: Any = None, baixar: Baixar | None = None, dormir: Callable[[float], None] = time.sleep,
          relogio: Callable[[], float] = time.perf_counter) -> dict[str, Any]:
    """O texto inteiro do edital (ou do outro documento pedido) da compra que o servidor escolheu, para o redator. Com o `objeto` dela, o documento de outra
    compra publicado por engano não sai."""
    from contato.documentos_da_compra_leitor import Ritmo
    _confere_o_documento(documento)
    _endereco(chave, documento)   # recusa a chave errada antes de qualquer leitura
    _objetos({} if objeto is None else {chave: objeto})
    inicio = relogio()
    guardado = deposito.ler(chave, documento) if deposito is not None else None
    if guardado is not None:
        return {**guardado, "de_onde": "deposito", "tempos_ms": {"total": round((relogio() - inicio) * 1000, 1)}}
    if deposito is not None and deposito.robo_recusado():
        return {"situacao": "portal_recusou", "chave": chave, "documento": {"motivo": "o portal recusou o robo ha pouco", "recusa": DO_ROBO}, "texto": None,
                "de_onde": "deposito", "tempos_ms": {"total": round((relogio() - inicio) * 1000, 1)}}
    return {**_baixa_e_guarda(chave, documento, deposito, baixar, Ritmo(dormir, relogio), relogio, inicio + FIM_DO_PEDIDO_S, objeto), "de_onde": "portal"}


def _as_chaves(nome: str, chaves: Any, documento: str, minimo: int, maximo: int) -> list[str]:
    if not isinstance(chaves, list) or not minimo <= len(chaves) <= maximo:
        raise EntradaInvalida(f"{nome} tem de ser uma lista de {minimo} a {maximo}")
    for chave in chaves:
        _endereco(chave, documento)
    return chaves


def _o_pedido(pedido: Any) -> str | None:
    if pedido is not None and (not isinstance(pedido, str) or not TAMANHO_DO_OBJETO[0] <= len(pedido.strip()) <= TAMANHO_DO_OBJETO[1]):
        raise EntradaInvalida("pedido tem de ser um texto de {} a {} caracteres".format(*TAMANHO_DO_OBJETO))
    return pedido


class _Segunda:
    """A segunda procura dentro do adiantar: corre numa linha de execução à parte, guarda o que achou no depósito e nunca derruba o adiantar. O depósito diz à página o estado dela:
    "aberta" enquanto o adiantar roda e ela ainda pode vir, "pronta" com as achadas, ou "nao_precisou"."""

    def __init__(self, deposito: Any, chave: str, procurar: Callable[[], dict[str, Any]]) -> None:
        guardada = deposito.ler_a_segunda(chave)
        self._deposito, self._chave, self._procurar, self._tarefa = deposito, chave, procurar, None
        self.pronta: dict[str, Any] | None = guardada if guardada and guardada["estado"] == "pronta" and not guardada.get("falhou") else None
        if self.pronta is None:
            deposito.guardar_a_segunda(chave, {"estado": "aberta"})

    @property
    def achadas(self) -> list[dict[str, Any]]:
        return self.pronta["achadas"] if self.pronta else []

    @property
    def correndo(self) -> bool:
        return self._tarefa is not None and self.pronta is None

    def comecar(self) -> None:
        if self.pronta is None and self._tarefa is None:
            fila = ThreadPoolExecutor(1)
            self._tarefa = fila.submit(self._rodar)
            fila.shutdown(wait=False)

    def _rodar(self) -> None:
        inicio = time.perf_counter()
        try:
            r: dict[str, Any] = self._procurar()
        except Exception as erro:  # noqa: BLE001 - ela é um acréscimo: sem ela, a página segue com a reserva
            print(para_o_log(f"[edital-de-fora] segunda procura: {type(erro).__name__}: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
            r = {"achadas": [], "custo_usd": 0.0, "falhou": True}
        self.pronta = {**r, "estado": "pronta", "ms": round((time.perf_counter() - inicio) * 1000, 1)}
        self._deposito.guardar_a_segunda(self._chave, self.pronta)

    def esperar(self, segundos: float) -> None:
        if self._tarefa is not None and segundos > 0:
            wait([self._tarefa], timeout=segundos)

    def fechar(self) -> None:
        if self.pronta is None and self._tarefa is None:
            self._deposito.guardar_a_segunda(self._chave, {"estado": "nao_precisou"})


def adiantar(chaves: Any, documento: Any = EDITAL, reserva: Any = None, objetos: Any = None, forma: Any = None, com_a_forma: Any = None, iguais: Any = None, pedido: Any = None,
             nomes: Any = None, comum: Any = None, *, deposito: Any, baixar: Baixar | None = None, dormir: Callable[[float], None] = time.sleep,
             relogio: Callable[[], float] = time.perf_counter, segunda: Callable[..., dict[str, Any]] = segunda_procura) -> dict[str, Any]:
    """Baixa para o depósito o texto das compras que a página está mostrando, uma de cada vez e com a mesma pausa entre todos os pedidos. Quando nenhuma das `iguais`, as que são a
    mesma coisa que o pedido, tem um documento que serve, ele segue pelas de reserva, até QUANTAS_DEVOLVE delas terem. Sem saber quais são, vale qualquer uma da tela. O depósito guarda o que se soube de cada uma assim que ela acaba, e é
    dali que a página lê, por conferidas(). `objetos` ({chave: objeto}) barra o documento de outra compra, e `com_a_forma` são as chaves das que o portal diz a modalidade.
    Cada compra é pedida sem depender da anterior (25/12/2026): a que falha fica anotada, a fila segue na próxima, e a volta seguinte não começa por ela. Só param
    a fila a recusa que fala do robô, na hora, e duas falhas seguidas do portal, antes da reserva, porque aí o bloqueio é dele.
    Com o `pedido`, a segunda procura (segunda_procura) começa quando a primeira da mesma coisa não tem o documento, ou no começo quando nenhuma da tela é a mesma coisa, e as que ela
    acha abrem depois das iguais da reserva, até DA_SEGUNDA_ANTES delas antes das parecidas. A compra que uma consulta de até 30 dias abriu e que não tem o documento não se abre de novo (26/12/2026)."""
    from contato.documentos_da_compra_leitor import Ritmo
    _confere_o_documento(documento)
    chaves = _as_chaves("chaves", chaves, documento, 1, QUANTAS_DEVOLVE)
    reserva = _as_chaves("reserva", reserva if reserva is not None else [], documento, 0, QUANTAS_DE_RESERVA)
    objetos = _objetos(objetos if objetos is not None else {})
    _confere_a_forma(forma)
    serve = quem_serve(ler_regra(), documento, forma, _as_chaves("com_a_forma", com_a_forma or [], documento, 0, QUANTAS_DEVOLVE + QUANTAS_DE_RESERVA))
    iguais = None if iguais is None else _as_chaves("iguais", iguais, documento, 0, QUANTAS_DEVOLVE + QUANTAS_DE_RESERVA)
    seguram = chaves if iguais is None else [c for c in chaves if c in iguais]      # a que tem o documento e segura a reserva
    iguais_da_reserva = [c for c in reserva if iguais is not None and c in iguais]
    pedido, nomes = _o_pedido(pedido), _os_nomes(nomes, comum) or []
    tem = lambda chave, r: r["situacao"] == "entregue" and serve(chave, (r.get("documento") or {}).get("forma"))  # noqa: E731
    de_quem = "|".join([documento, *chaves])
    if deposito is None or not deposito.pegar_a_vez(de_quem):
        return {"situacao": "sem_vez" if deposito is not None else "sem_deposito", "feitas": {}}
    inicio, ritmo, feitas, iguais_com, na_reserva, seguidas = relogio(), Ritmo(dormir, relogio), {}, 0, 0, 0
    tempos: dict[str, float] = {}
    da_segunda = None if pedido is None else _Segunda(deposito, chave_do_pedido(pedido, documento, forma), lambda: segunda(
        pedido, [texto_sem_cpf(n) for n in nomes], texto_sem_cpf(comum or "") or None, documento, forma, da_tela=[*chaves, *reserva],
        sem_o_documento=lambda quais: {c for c, tem_ in deposito.vistos(quais, documento, serve).items() if not tem_}))

    def fecha(situacao: str) -> dict[str, Any]:
        r: dict[str, Any] = {"situacao": situacao, "feitas": feitas, "tempos_ms": {**{k: round(v) for k, v in tempos.items()}, "total": round((relogio() - inicio) * 1000)}}
        if da_segunda is not None and da_segunda.pronta is not None and "custo_usd" in da_segunda.pronta:
            r.update(segunda={"achadas": len(da_segunda.achadas), "ms": da_segunda.pronta.get("ms")}, custo_do_modelo_usd=da_segunda.pronta["custo_usd"])
        return r

    try:
        falharam = deposito.que_falharam([*chaves, *reserva], documento)
        sem_documento = {c for c, tem_ in deposito.vistos([*chaves, *reserva], documento, serve).items() if not tem_}
        if da_segunda is not None and not seguram:
            da_segunda.comecar()
        while True:
            achadas = [c["chave"] for c in da_segunda.achadas] if da_segunda is not None else []
            chave = next((c for c in dict.fromkeys([*chaves, *iguais_da_reserva, *achadas[:DA_SEGUNDA_ANTES], *reserva, *achadas]) if c not in feitas), None)
            extra = chave not in chaves      # a que não está na tela
            if (chave is None or extra) and (iguais_com or na_reserva >= QUANTAS_DEVOLVE or seguidas > 1):
                break
            if chave is None:
                if da_segunda is None or not da_segunda.correndo or deposito.outra_espera(de_quem):
                    break
                da_segunda.esperar(min(ESPERA_PELA_SEGUNDA_S, TEMPO_DA_PREPARACAO_S - (relogio() - inicio)))
                if da_segunda.correndo:
                    break
                continue
            if relogio() - inicio > TEMPO_DA_PREPARACAO_S:
                return fecha("tempo")
            if extra and deposito.outra_espera(de_quem):      # as 3 primeiras de outra pessoa vêm antes das de reserva desta
                return fecha("cedeu")
            guardado = deposito.ler(chave, documento)
            if guardado is None and chave in falharam:
                feitas[chave], seguidas = "falhou_ha_pouco", seguidas + 1
                continue
            if guardado is None and chave in sem_documento:
                feitas[chave] = "ja_visto_sem"
                continue
            if guardado is None:
                feita = _baixa_e_guarda(chave, documento, deposito, baixar, ritmo, relogio, min(inicio + FIM_DO_PEDIDO_S, relogio() + UMA_COMPRA_S),
                                        objetos.get(chave) or next((c["objeto"] for c in (da_segunda.achadas if da_segunda else []) if c["chave"] == chave), None))
                for nome, ms in feita["tempos_ms"].items():
                    tempos[nome] = tempos.get(nome, 0.0) + ms
                feitas[chave], recusa = feita["situacao"], feita["documento"].get("recusa")
                if recusa == DO_ROBO:
                    return fecha("portal_recusou")
                seguidas = seguidas + 1 if recusa else 0
            else:
                feita, feitas[chave] = guardado, "ja_estava"
            serviu = tem(chave, feita)
            iguais_com, na_reserva = iguais_com + (chave in seguram and serviu), na_reserva + (extra and serviu)
            if da_segunda is not None and not extra and not serviu and chave in seguram and relogio() - inicio < COMECO_DA_SEGUNDA_S:
                da_segunda.comecar()
        return fecha("preparadas")
    finally:
        deposito.soltar_a_vez()
        if da_segunda is not None:      # depois da resposta a cópia da função congela, e o que ela achou tem de estar guardado
            da_segunda.esperar(min(ESPERA_PELA_SEGUNDA_S, FIM_DA_SEGUNDA_S - (relogio() - inicio)))
            da_segunda.fechar()


def _a_escolha(cartoes: list[list[str]], tem: dict[str, bool], falharam: Iterable[str]) -> dict[str, Any]:
    """{"decidida", "chave"}: a compra que a página pode selecionar, na ordem dos cartões, com as da mesma coisa antes das parecidas. Ela está decidida quando se sabe que nenhuma das
    que vêm antes tem o documento, sem esperar a reserva. A que não abriu há pouco conta como sem ele. Decidida sem chave quer dizer que nenhuma da tela serve."""
    for relacao in (juiz.IGUAL, juiz.PARECIDA):
        for chave, dela in cartoes:
            if dela == relacao and tem.get(chave) is True:
                return {"decidida": True, "chave": chave}
            if dela == relacao and chave not in tem and chave not in falharam:
                return {"decidida": False, "chave": None}
    return {"decidida": True, "chave": None}


def _os_cartoes(cartoes: Any, documento: str) -> list[list[str]]:
    if not isinstance(cartoes, list) or len(cartoes) > QUANTAS_DEVOLVE or not all(isinstance(c, list) and len(c) == 2 and c[1] in (juiz.IGUAL, juiz.PARECIDA, juiz.NENHUMA) for c in cartoes):
        raise EntradaInvalida(f"cartoes sao ate {QUANTAS_DEVOLVE} pares de chave e relacao, na ordem da tela")
    _as_chaves("cartoes", [c[0] for c in cartoes], documento, 0, QUANTAS_DEVOLVE)
    return cartoes


def _o_que_a_segunda_achou(guardada: dict[str, Any] | None, na_tela: list[list[str]], da_reserva: list[str], tem: dict[str, bool], falharam: Iterable[str]) -> dict[str, Any]:
    """{"situacao", "compras", "abrindo"}. "correndo" enquanto o adiantar ainda pode trazê-la, "pronta" quando ela acabou, ou "nao_correu". `compras` são as da mesma coisa que têm o
    documento, prontas para o cartão, e `abrindo`, quantas ainda vão ser abertas. Zero quando uma da mesma coisa da tela já tem o documento, porque aí o adiantar não as abre."""
    estado = (guardada or {}).get("estado")
    if estado == "aberta" and guardada["idade_s"] < deposito_de_um_dia.VALIDADE_DA_VEZ_S:
        return {"situacao": "correndo", "compras": [], "abrindo": 0}
    if estado != "pronta":
        return {"situacao": "nao_correu", "compras": [], "abrindo": 0}
    achadas = guardada["achadas"]
    basta = any(r == juiz.IGUAL and tem.get(c) is True for c, r in na_tela) or sum(tem.get(c) is True for c in [*da_reserva, *(a["chave"] for a in achadas)]) >= QUANTAS_DEVOLVE
    return {"situacao": "pronta", "compras": [{**a, "tem_o_documento": True} for a in achadas if tem.get(a["chave"]) is True],
            "abrindo": 0 if basta else sum(a["chave"] not in tem and a["chave"] not in falharam for a in achadas)}


def conferidas(chaves: Any, documento: Any = EDITAL, forma: Any = None, com_a_forma: Any = None, cartoes: Any = None, pedido: Any = None, *, deposito: Any) -> dict[str, Any]:
    """O que já se sabe de cada compra da tela: {"tem": {chave: verdadeiro ou falso}, "falharam": [as que não abriram há pouco]}. A que ainda não foi aberta
    não aparece. Com os `cartoes`, também a "escolha" (_a_escolha), e com o `pedido`, a "segunda" (_o_que_a_segunda_achou). Só lê o depósito."""
    _confere_o_documento(documento)
    todas = QUANTAS_DEVOLVE + QUANTAS_DE_RESERVA
    chaves = _as_chaves("chaves", chaves, documento, 1, todas)
    _confere_a_forma(forma)
    na_tela, pedido = _os_cartoes(cartoes or [], documento), _o_pedido(pedido)
    guardada = deposito.ler_a_segunda(chave_do_pedido(pedido, documento, forma)) if deposito is not None and pedido is not None else None
    achadas = guardada["achadas"] if guardada and guardada["estado"] == "pronta" else []
    serve = quem_serve(ler_regra(), documento, forma, [*_as_chaves("com_a_forma", com_a_forma or [], documento, 0, todas), *(a["chave"] for a in achadas if a.get("forma"))])
    vistas = list(dict.fromkeys([*chaves, *(a["chave"] for a in achadas)]))
    tudo = deposito.vistos(vistas, documento, serve) if deposito is not None else {}
    falharam = deposito.que_falharam([c for c in vistas if c not in tudo], documento) if deposito is not None else set()
    tem = {c: v for c, v in tudo.items() if c in chaves}
    da_tela = {c for c, _ in na_tela}
    return {"tem": tem, "falharam": sorted(falharam.intersection(chaves)), **({"escolha": _a_escolha(na_tela, tem, falharam)} if cartoes is not None else {}),
            **({"segunda": _o_que_a_segunda_achou(guardada, na_tela, [c for c in chaves if c not in da_tela], tudo, falharam)} if pedido is not None else {})}


def relacao_das_de_contagem(objeto: Any, compras: Any, ditas: Any = None, *, relacionar: Callable[[str, list[dict[str, Any]]], dict[str, Any]] | None = None) -> dict[str, Any]:
    """A relação de cada compra de Contagem da tela com o pedido, para a etiqueta do cartão: {"relacao": {chave: igual, parecida ou nenhuma}, "custo_do_modelo_usd", "tempos_ms"}.
    É uma pergunta à parte (juiz.relacoes), feita depois que os cartões saíram. As que a busca de Contagem já disse vêm em `ditas` e valem mais, para o cartão não se contradizer.
    Se o modelo não responde, as outras saem sem relação, com o "motivo"."""
    if not isinstance(objeto, str) or not TAMANHO_DO_OBJETO[0] <= len(objeto.strip()) <= TAMANHO_DO_OBJETO[1]:
        raise EntradaInvalida("objeto tem de ser um texto de {} a {} caracteres".format(*TAMANHO_DO_OBJETO))
    if not isinstance(compras, list) or not 1 <= len(compras) <= QUANTAS_DEVOLVE or not all(isinstance(c, dict) and isinstance(c.get("chave"), str) and isinstance(c.get("objeto"), str)
                                                                                           and len(c["objeto"]) <= 5000 for c in compras):
        raise EntradaInvalida(f"compras sao de 1 a {QUANTAS_DEVOLVE}, cada uma com a chave e o objeto")
    if not isinstance(ditas or {}, dict) or not set((ditas or {}).values()) <= {juiz.IGUAL, juiz.PARECIDA, juiz.NENHUMA}:
        raise EntradaInvalida("ditas tem de ser {chave: igual, parecida ou nenhuma}")
    inicio, relacao, r = time.perf_counter(), dict(ditas or {}), {"custo_do_modelo_usd": 0.0}
    faltam = [c for c in compras if c["chave"] not in relacao]
    if faltam:
        try:
            dito = (relacionar or _relacoes_no_prazo)(texto_sem_cpf(objeto.strip()), faltam)
            relacao.update(dito["relacao"])
            r["custo_do_modelo_usd"] = dito["custo_usd"]
        except juiz.ErroDoJuiz as erro:
            r["motivo"] = para_o_log(erro)[:200]
    return {"relacao": {c["chave"]: relacao[c["chave"]] for c in compras if c["chave"] in relacao}, **r, "tempos_ms": {"total": round((time.perf_counter() - inicio) * 1000, 1)}}


def _relacoes_no_prazo(objeto: str, compras: list[dict[str, Any]]) -> dict[str, Any]:
    return juiz.relacoes(objeto, compras, juiz.chave_do_parametro(os.environ.get(VARIAVEL_PARAMETRO_DO_JUIZ, "")), prazo_s=juiz.TEMPO_DA_CHAMADA_S)


def contratos_da_empresa(pedido: dict[str, Any], *, invocar: Callable[..., Any] | None = None) -> dict[str, Any]:
    """Repassa à função do banco da captação o pedido dos contratos da empresa em outros órgãos (item 4.3, Decisão 205) e devolve a resposta
    dela. A tela não tem permissão de chamar aquela função, que também grava, e por aqui ela só alcança esta leitura."""
    resposta = (invocar or nuvem.invocar)(os.environ.get(VARIAVEL_FUNCAO_DA_BUSCA, ""),
                                          {"op": OP_NA_CAPTACAO, **{c: pedido.get(c) for c in sorted(CAMPOS[OP_CONTRATOS])}},
                                          leitura_s=TEMPO_DOS_CONTRATOS_S)
    if not isinstance(resposta, dict) or resposta.get("ok") is not True:
        raise nuvem.NuvemErro(para_o_log(resposta.get("erro") if isinstance(resposta, dict) else type(resposta).__name__)[:300])
    return resposta["resultado"]


@functools.cache
def _deposito() -> Any:
    balde = os.environ.get(VARIAVEL_BALDE, "")
    return deposito_de_um_dia.Deposito(balde, nuvem.cliente("s3")) if balde else None


def _aprontar_a_copia() -> dict[str, str]:
    """O índice aberto, sem buscar nem gravar."""
    if PROCURA_PADRAO is procura_no_arquivo:
        try:
            _indice_do_arquivo()
        except Exception as erro:  # noqa: BLE001 - o toque nunca vira erro da função: o pedido de verdade diz o motivo
            return {"toque": "sem indice", "erro": type(erro).__name__}
    return {"toque": "ok"}


def handler(evento: object, contexto: object = None) -> dict[str, Any]:
    """A chamada direta pela API da Lambda. A função não tem endereço público: quem chama precisa da permissão do IAM."""
    if toque.e_toque(evento, TOQUE):   # o que segura a cópia vem de contato/copias_do_sentido.py
        return toque.segurar(evento, _aprontar_a_copia) if "segura_ms" in evento else _aprontar_a_copia()
    op = evento.get("op") if isinstance(evento, dict) else None
    if op not in CAMPOS or set(evento) - {"op"} - CAMPOS[op]:
        return {"ok": False, "op": op if isinstance(op, str) else None,
                "erro": f"EntradaInvalida: o pedido e {OP_SUGERIR} (objeto, forma, documento, prova) ou {OP_TEXTO} (chave, documento, objeto)"}
    if op == OP_CONTRATOS:
        inicio = time.perf_counter()
        try:
            resultado = contratos_da_empresa(evento)
        except nuvem.NuvemErro as erro:
            print(para_o_log(json.dumps({"op": op, "erro": para_o_log(erro)[:300]}, ensure_ascii=False)), file=sys.stderr, flush=True)
            return {"ok": False, "op": op, "erro": f"NuvemErro: {para_o_log(erro)[:300]}"}
        print(para_o_log(json.dumps({"op": op, "contratos": len(resultado["contratos"]), "ha_mais": resultado["ha_mais"],
                          "ms": round((time.perf_counter() - inicio) * 1000, 1)})), file=sys.stderr, flush=True)
        return {"ok": True, "op": op, "resultado": resposta_sem_cpf(resultado)}
    try:
        documento = evento.get("documento", EDITAL)
        if op == OP_SUGERIR:
            deposito = _deposito()
            resultado = sugerir(evento.get("objeto"), evento.get("forma"), documento, evento.get("prova", False), evento.get("nomes"), evento.get("comum"),
                                ja_vistos=deposito.vistos if deposito is not None else None)
            chaves = [c["chave"] for c in resultado["compras"]]
        elif op == OP_TEXTO:
            chaves = [evento.get("chave")]
            resultado = texto(chaves[0], documento, evento.get("objeto"), deposito=_deposito())
        elif op == OP_CONFERIDAS:
            # a página pergunta a cada 3 s, e por isso esta operação não deixa linha no registro
            return {"ok": True, "op": op, "resultado": resposta_sem_cpf(conferidas(evento.get("chaves"), documento, evento.get("forma"), evento.get("com_a_forma"), evento.get("cartoes"),
                                                                                   evento.get("pedido"), deposito=_deposito()))}
        elif op == OP_RELACAO:
            chaves = None
            resultado = relacao_das_de_contagem(evento.get("objeto"), evento.get("compras"), evento.get("ditas"))
        else:
            chaves = evento.get("chaves")
            resultado = adiantar(chaves, documento, evento.get("reserva"), evento.get("objetos"), evento.get("forma"), evento.get("com_a_forma"), evento.get("iguais"),
                                 evento.get("pedido"), evento.get("nomes"), evento.get("comum"), deposito=_deposito())
    except EntradaInvalida as erro:
        return {"ok": False, "op": op, "erro": f"EntradaInvalida: {erro}"}
    resultado = resposta_sem_cpf(resultado)   # o texto do depósito fica cru, e o que sai daqui não leva CPF
    sem_resposta = (resultado.get("juiz") or {}).get("falhas")      # parte das 5 perguntas ao modelo pode falhar sem mudar a página, e só o registro mostra
    print(para_o_log(json.dumps({"op": op, "chaves": chaves, **{k: resultado[k] for k in ("situacao", "motivo", "custo_do_modelo_usd", "de_onde", "feitas", "segunda", "tempos_ms") if k in resultado},
                                 **({"falhas_do_modelo": sem_resposta} if sem_resposta else {})},
                     ensure_ascii=False)), file=sys.stderr, flush=True)
    return {"ok": True, "op": op, "resultado": resultado}


if nuvem.na_lambda():   # na partida do contêiner, fora do tempo do pedido
    import pypdfium2  # noqa: F401

    from contato import documentos_da_compra_leitor  # noqa: F401
    _deposito()
