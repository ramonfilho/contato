"""A Lambda carga-mapa-compras-banco: a única peça da nuvem que abre o banco do piloto de compras de Contagem
(passo 2 do piloto, 18/12/2026). É o mesmo desenho da contato-venda-banco (contato/lambdas/banco.py): dentro da rede
privada, no grupo de segurança que o grupo do RDS já aceita na porta 5432, com uma lista fechada de operações.

Entrada: um evento {"op": ..., ...}, da prova (`aws lambda invoke`), das peças do piloto ou do relógio do piloto.
O que acontece: a operação precisa estar na lista fechada abaixo. A conexão abre pelo db.conectar_restrito, com a URL do
usuário restrito compras_app (a variável cifrada CONTATO_COMPRAS_BANCO_URL, que o Terraform monta), e a dona do banco
é conferida: um banco que não seja da instância compras é recusado. Ela fica aberta entre execuções da mesma função.
Saída: {"ok": true, "op": ..., "resultado": ...}, ou {"ok": false, ...} com o tipo do erro e a mensagem sem senha.

As operações (as peças seguintes do piloto entram por OPERACOES e por executar, uma PR por peça):
1- catalogo: as tabelas e visões do banco, quantas migrações de contato/migracoes_compras/ já estão aplicadas, a versão
   do esquema e o inet_client_addr() (172.31 é a rede privada).
2- ping: SELECT 1.
3- prova.gravar: {"texto": "..."}, uma linha em registro_de_prova_da_ligacao. O resultado é o id e a hora gravada.
4- prova.ler: {"limite": n}, as últimas linhas da mesma tabela, de 1 a 20 (o padrão é 5).
5- as quatro de chamadas_de_ia (passo 3, migração 0002): gravar, gasto_hoje, ler e relatorio. Gravam e leem a tabela
   chamada_de_ia (contato/chamadas_de_ia.py). gravar recebe os campos de registro.validar_gravacao mais passo, documento e
   tipo e devolve o run_id. gasto_hoje não recebe campo. ler recebe run_id. relatorio recebe desde e ate (AAAA-MM-DD, os
   dois opcionais), só lê, e devolve o custo por tipo, por modelo e por passo. Nenhuma aceita SQL.
6- as três de acesso (passo 4, migração 0004): o login e a leitura em nome de um usuário, com a regra de acesso por linha
   (contato/acesso_do_piloto.py). entrar recebe email e chave (a senha digitada) e devolve {"entrou": true, "usuario": {...}}
   ou {"entrou": false, "motivo": "recusada" ou "bloqueada"}. cascata recebe usuario_id e devolve a prefeitura, o setor, os
   sistemas e as secretarias que esse usuário alcança. processos recebe usuario_id e sistema (o slug) e devolve os processos
   do sistema que a regra de acesso por linha deixa esse usuário ver. As leituras trocam para o papel compras_acesso.
7- contratos_do_cliente.gravar: {"contratos": [...], "ligacoes": [...]}, o que a cópia noturna leu da captação
   (contato/compras_contratos.py, passo 8). Quem chama é a função carga-mapa-compras-copia, que fica fora da rede privada
   e é a única que alcança a captação. Grava só o que mudou, numa transação só, sem apagar nada, e devolve as contagens.
8- contratos_do_cliente.contar: sem argumento, só leitura. Devolve quantos contratos a cópia deixou no banco, quantos estão
   absorvidos como cópia de outro, quantos a visão sem duplicado mostra, quantos têm secretaria e quantas cópias há.
9- as três da leitura do portal (terceiro pacote, 18/12/2026), que a função dos leitores (carga-mapa-compras-leitor, fora da
   rede privada e sem banco) chama: plano_anual.gravar recebe {"plano": {...}} e grava um plano lido com o histórico do que mudou
   (contato/banco_do_piloto.py, gravar_plano). compras_do_orgao.estado recebe cnpj, ano e ciclo e devolve onde a leitura parou em
   cada modalidade. compras_do_orgao.gravar_pagina grava as compras de uma página, só as que mudaram, e anota a página seguinte.
9.1- busca.buscar (item 12 do cartão do sistema 1): recebe usuario_id e q, e devolve o que bate com o texto no plano anual, nas compras
   publicadas e nos contratos, só do que a regra de acesso deixa esse usuário ver (contato/busca_do_piloto.py). Só leitura.
10- secretaria_do_plano.gravar (item 8 do cartão do sistema 1, migração 0008): recebe prefeitura (o slug do cadastro), id_pca e linhas
   (as linhas de DFD que contato/plano_pdf.py leu do PDF do plano anual). Casa cada item do plano com a linha do PDF, casa o nome
   com o cadastro de secretarias e grava uma linha por item em secretaria_do_item_do_plano, sem duplicar (contato/secretaria_do_plano.py).
   Devolve as contagens e a lista de nomes que o cadastro não tem.
11- as cinco do pacote 1 e 2 da ligação do plano (migração 0009). documentos_da_compra.pendentes recebe limite (1 a 500), cnpj
   (opcional) e espera_dias (0 a 365, dias até tentar de novo uma lista que falhou) e devolve as compras que ainda precisam de leitura, com os arquivos que já foram lidos. documentos_da_compra.gravar
   recebe chave_compra, atualizada_no_portal_em, arquivos_na_lista, completa, arquivos e lista_falhou (opcional), grava uma compra por chamada e devolve a
   situação dela (contato/documentos_da_compra.py). documentos_da_compra.contar não recebe campo e conta as compras e os arquivos por
   situação. documentos_da_compra.citacoes recebe item, id_pca e limite (até 100) e mostra as citações da linha do plano.
   plano_anual.contar não recebe campo e conta as linhas do plano com e sem o código do grupo. Só pendentes e gravar são do leitor.
12- as três da ligação pela prova (pacote 3 do item 9, migração 0012). ligacao_pela_prova.ligar recebe cnpj (14 dígitos) e liga as linhas
   do plano do órgão às compras que o edital cita e aos contratos que trazem a chave da compra, só com prova escrita
   (contato/ligacao_pela_prova.py). Lê o banco, grava sem DELETE (a ligação que a prova não sustenta mais fica com vigente = falso)
   e devolve as contagens e quantas citações não ligaram nada, por motivo. Repetir muda 0 linhas. Não chama modelo nem rede.
   ligacao_pela_prova.contar recebe cnpj, só lê, e conta as linhas do plano por ano (com contrato, só com compra, só em dúvida e sem
   ligação) e as ligações por tipo, regra e situação. ligacao_pela_prova.provas recebe id_pca e numero_item e mostra cada
   ligação vigente da linha com a prova que a sustenta (o documento e as frases do edital, ou a chave da compra).
14- as seis da ligação certa e a confirmar (migração 0014 neste ramo e 0015 depois da PR 179, contato/ligacao_conferida.py). carregar recebe cnpj e entradas (a carga única, em partes), grava
   como = carga e confere de novo secretaria e valor no banco. aposentar recebe a lista do que a carga inteira manteve e aposenta o resto. ligar é o passo da noite
   por cnpj (só os alvos sem prova escrita nem carga). contar e linha só leem. textos_de_editais.gravar recebe até 20 textos de edital já lidos e grava só as citações.
13- as quatro do pacote 3b e do pacote 5 (migração 0013). ligacao_por_candidato.ligar recebe cnpj e grava, para cada linha do plano sem
   ligação certa, até 5 compras e 5 contratos candidatos por palavras e valor (contato/ligacao_por_candidato.py). Todo candidato é
   `duvida` com `como = comparacao`: nunca vira ligação confirmada, e a prova escrita tem a vez antes. ligacao_por_candidato.candidatos recebe
   id_pca e numero_item, só lê, e mostra os candidatos do melhor para o pior. rodada_da_noite.marcar recebe dia, passo, estado e detalhe (a cópia
   dos contratos e a cadeia noturna usam) e rodada_da_noite.estado recebe dia e devolve os cinco passos do dia, só lê.
13- leitura.pagina (só leitura, 18/12/2026, contato/leitura_do_piloto.py): {"conjunto", "depois_de", "limite", "cnpj"}. Devolve em páginas (até 500 linhas) o que o piloto
   guardou: planos, itens_do_plano, compras, leituras_de_documentos, documentos, citacoes e contratos. Roda numa transação SET TRANSACTION READ ONLY, com
   colunas escritas à mão e sem tabela de usuário, senha ou sessão. Serve para o Mac medir a ligação do plano sem ler o portal nem abrir o banco.
14- trava_do_leitor.pegar (nome, dono, segundos) e trava_do_leitor.soltar (nome, dono): a trava que deixa a função dos leitores rodar uma
   rodada por vez (contato/trava_do_leitor.py, tabela da migração 0011). Pegar devolve {pegou, dono}, e a trava vence sozinha em `segundos`.
12- rotinas: o que um relógio do piloto chamaria dentro da rede privada. Roda cada rotina de ROTINAS, na ordem. Hoje
   ROTINAS está vazia: a cópia dos contratos mudou para a carga-mapa-compras-copia (a rede privada não alcança a captação), e
   o leitor do plano anual e o das compras entram aqui quando suas PRs chegarem.
13- os quatro dos órgãos do cliente (18/12/2026, migração 0010, contato/orgaos_do_cliente.py). orgaos_do_cliente.listar (sem argumento)
   devolve os CNPJs que a leitura das compras, a dos planos e a cópia dos contratos usam. classificar recebe ciclo (AAAA-MM-DD) e, se quiser, cidade, olha
   as compras de órgão fora da lista que a leitura guardou, inclui o municipal e o de Estado ou União que tenha prova de dinheiro da prefeitura, e põe o resto em dúvida. duvidas
   (limite opcional) só lê e devolve cada órgão em dúvida com nome, quantidade de compras e o texto delas. decidir recebe cnpj,
   situacao (incluido ou excecao), motivo e dia (nome e prova opcionais), e é como uma pessoa tira um órgão da dúvida. compras_do_orgao.gravar_pagina aceita
   também de_fora: as compras da página que são de órgão fora da lista.
"""
from __future__ import annotations

import re
import sys
from collections.abc import Callable

import datetime as dt

from contato import (acesso_do_piloto, banco_do_piloto, busca_do_piloto, chamadas_de_ia, compras_contratos, config, cotacao_dolar,
                     db, documentos_da_compra, leitura_do_piloto, ligacao_conferida, ligacao_pela_prova, ligacao_por_candidato, orgaos_do_cliente,
                     rodada_da_noite, secretaria_do_plano, textos_de_editais, trava_do_leitor)
from contato.lambdas import EventoInvalido, falha, instancia_do_ambiente, ok, operacao

INSTANCIA = "compras"
OPERACOES = ("catalogo", "ping", "prova.gravar", "prova.ler", "chamadas_de_ia.gravar", "chamadas_de_ia.gasto_hoje",
             "chamadas_de_ia.ler", "chamadas_de_ia.relatorio", "cotacao_dolar.ler", "cotacao_dolar.gravar", "acesso.entrar", "acesso.cascata", "acesso.processos", "busca.buscar",
             "contratos_do_cliente.gravar", "contratos_do_cliente.contar", "plano_anual.gravar", "plano_anual.conferidos", "compras_do_orgao.estado",
             "compras_do_orgao.gravar_pagina", "secretaria_do_plano.gravar", "documentos_da_compra.pendentes",
             "documentos_da_compra.gravar", "documentos_da_compra.contar", "documentos_da_compra.citacoes", "plano_anual.contar",
             "ligacao_pela_prova.ligar", "ligacao_pela_prova.contar", "ligacao_pela_prova.provas", "ligacao_por_candidato.ligar",
             "ligacao_por_candidato.candidatos", "rodada_da_noite.marcar", "rodada_da_noite.estado",
             "ligacao_conferida.carregar", "ligacao_conferida.aposentar", "ligacao_conferida.ligar", "ligacao_conferida.contar",
             "ligacao_conferida.linha", "textos_de_editais.gravar",
             "orgaos_do_cliente.listar", "orgaos_do_cliente.classificar", "orgaos_do_cliente.duvidas", "orgaos_do_cliente.decidir",
             "leitura.pagina", "trava_do_leitor.pegar", "trava_do_leitor.soltar", "rotinas")
PASTA = db.PASTA_MIGRACOES.parent / "migracoes_compras"
TAMANHO_MAXIMO_DA_PROVA = 200
LIMITE_PADRAO_DA_PROVA = 5
LIMITE_MAXIMO_DA_PROVA = 20

# nome da rotina: função que recebe a conexão e devolve um dicionário. Uma PR por rotina acrescenta a dela aqui.
ROTINAS: dict[str, Callable[[db.Conexao], dict]] = {}

_conexao: db.Conexao | None = None


def catalogo(con: db.Conexao) -> dict:
    migracoes = db.listar_migracoes(PASTA)
    endereco = con.execute("SELECT inet_client_addr() AS cliente").fetchone()["cliente"]
    return {
        "tabelas": db.tabelas(con),
        "visoes": db.visoes(con),
        "migracoes_do_pacote": len(migracoes),
        "versao_esquema": db.versao_atual(con),
        "endereco_cliente": None if endereco is None else str(endereco),
    }


def _sem_argumentos(op: str, argumentos: dict) -> None:
    if argumentos:
        raise EventoInvalido(f"a operacao {op} nao aceita {sorted(argumentos)}")


def prova_gravar(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"texto"}:
        raise EventoInvalido("prova.gravar pede so o campo texto")
    texto = argumentos["texto"]
    if not isinstance(texto, str) or not 1 <= len(texto) <= TAMANHO_MAXIMO_DA_PROVA:
        raise EventoInvalido(f"texto tem de ser um texto de 1 a {TAMANHO_MAXIMO_DA_PROVA} caracteres")
    gravado_em = db.agora_iso()
    with db.escrever(con):
        linha = con.execute(
            "INSERT INTO registro_de_prova_da_ligacao (texto, gravado_em) VALUES (%s, %s) RETURNING id",
            (texto, gravado_em),
        ).fetchone()
    return {"id": int(linha["id"]), "gravado_em": gravado_em}


def prova_ler(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) - {"limite"}:
        raise EventoInvalido("prova.ler aceita so o campo limite")
    limite = argumentos.get("limite", LIMITE_PADRAO_DA_PROVA)
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= LIMITE_MAXIMO_DA_PROVA:
        raise EventoInvalido(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO_DA_PROVA}")
    linhas = con.execute(
        "SELECT id, texto, gravado_em FROM registro_de_prova_da_ligacao ORDER BY id DESC LIMIT %s", (limite,)
    ).fetchall()
    return {"linhas": [{"id": int(l["id"]), "texto": l["texto"], "gravado_em": l["gravado_em"]} for l in linhas]}


def contratos_do_cliente_gravar(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"contratos", "ligacoes"}:
        raise EventoInvalido("contratos_do_cliente.gravar recebe so contratos e ligacoes")
    contratos, ligacoes = argumentos["contratos"], argumentos["ligacoes"]
    if not isinstance(contratos, list) or not isinstance(ligacoes, list):
        raise EventoInvalido("contratos e ligacoes tem de ser listas")
    for contrato in contratos:
        if not isinstance(contrato, dict) or not all(isinstance(contrato.get(c), str) and contrato[c] for c in ("fonte", "chave_origem")):
            raise EventoInvalido("todo contrato tem de trazer fonte e chave_origem")
    for ligacao in ligacoes:
        if not isinstance(ligacao, dict) or not all(isinstance(ligacao.get(c), str) and ligacao[c] for c in compras_contratos.CAMPOS_DA_LIGACAO[:4]):
            raise EventoInvalido("toda ligacao tem de trazer fonte, chave_origem, outra_fonte e chave_origem_na_outra_fonte")
    return compras_contratos.gravar_lidos(con, contratos, ligacoes)


def _texto(argumentos: dict, campo: str) -> str:
    valor = argumentos.get(campo)
    if not isinstance(valor, str) or not valor:
        raise EventoInvalido(f"{campo} tem de ser um texto")
    return valor


def _inteiro(argumentos: dict, campo: str, minimo: int = 0) -> int:
    valor = argumentos.get(campo)
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < minimo:
        raise EventoInvalido(f"{campo} tem de ser um inteiro a partir de {minimo}")
    return valor


def _dia(argumentos: dict, campo: str) -> dt.date:
    try:
        return dt.date.fromisoformat(_texto(argumentos, campo))
    except ValueError:
        raise EventoInvalido(f"{campo} tem de ser uma data AAAA-MM-DD") from None


def plano_anual_gravar(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"plano"}:
        raise EventoInvalido("plano_anual.gravar recebe so o campo plano")
    try:
        plano = banco_do_piloto.plano_de_dicionario(argumentos["plano"])
    except ValueError as erro:
        raise EventoInvalido(str(erro)) from None
    r = banco_do_piloto.gravar_plano(con, plano)
    return {"id_pca": r.id_pca, "ano": r.ano, "itens_lidos": r.itens_lidos, "valor_total": r.valor_total,
            "novos": r.novos, "alterados": r.alterados, "retirados": r.retirados, "completados": r.completados, "sem_mudanca": r.sem_mudanca}


def plano_anual_conferidos(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"ano"}:
        raise EventoInvalido("plano_anual.conferidos recebe so o campo ano")
    return {"conferidos": banco_do_piloto.plano_conferido_por_orgao(con, _inteiro(argumentos, "ano", 2000))}


def compras_do_orgao_estado(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"cnpj", "ano", "ciclo"}:
        raise EventoInvalido("compras_do_orgao.estado recebe so cnpj, ano e ciclo")
    ciclo = _dia(argumentos, "ciclo").isoformat()
    estado = banco_do_piloto.estado_das_compras(con, _texto(argumentos, "cnpj"), _inteiro(argumentos, "ano", 2000), ciclo)
    return {"modalidades": {str(m): e for m, e in estado.items()}}


def compras_do_orgao_gravar_pagina(con: db.Conexao, argumentos: dict) -> dict:
    campos = {"cnpj", "inicio", "fim", "ciclo", "modalidade", "pagina", "total_paginas", "total_na_fonte", "recebidos_ate_aqui", "linhas"}
    # cnpjs e opcional: na leitura do municipio inteiro, cnpj e a chave "ibge:<codigo>" e cnpjs sao os orgaos do cliente.
    # de_fora tambem: as compras da pagina que sao de orgao fora da lista, para a rotina da noite achar o orgao que faltava.
    if not campos <= set(argumentos) <= campos | {"cnpjs", "de_fora"}:
        raise EventoInvalido("compras_do_orgao.gravar_pagina recebe so " + ", ".join(sorted(campos)) + " e, se quiser, cnpjs e de_fora")
    de_fora = argumentos.get("de_fora")
    if de_fora is not None and (not isinstance(de_fora, list) or not all(
            isinstance(c, dict) and set(c) == set(orgaos_do_cliente.CAMPOS_DA_COMPRA_DE_FORA) and isinstance(c["chave_origem"], str)
            and isinstance(c["cnpj_orgao"], str) and re.fullmatch(r"[0-9]{14}", c["cnpj_orgao"]) for c in de_fora)):
        raise EventoInvalido("de_fora tem de ser uma lista de compras com " + ", ".join(orgaos_do_cliente.CAMPOS_DA_COMPRA_DE_FORA))
    cnpjs = argumentos.get("cnpjs")
    if cnpjs is not None and (not isinstance(cnpjs, list) or not cnpjs or not all(isinstance(c, str) and c for c in cnpjs)):
        raise EventoInvalido("cnpjs tem de ser uma lista de textos")
    linhas = argumentos["linhas"]
    if not isinstance(linhas, list) or not all(
            isinstance(l, dict) and set(banco_do_piloto.COLUNAS_COMPRA) <= set(l) and isinstance(l["chave_origem"], str) for l in linhas):
        raise EventoInvalido("linhas tem de ser uma lista de compras com " + ", ".join(banco_do_piloto.COLUNAS_COMPRA))
    if cnpjs is not None and not all(l.get("cnpj_orgao") in cnpjs for l in linhas):
        raise EventoInvalido("toda linha tem de ser de um dos cnpjs da lista")
    return banco_do_piloto.gravar_pagina_de_compras(
        con, cnpjs=cnpjs, cnpj=_texto(argumentos, "cnpj"), inicio=_dia(argumentos, "inicio"), fim=_dia(argumentos, "fim"),
        ciclo=_dia(argumentos, "ciclo").isoformat(), modalidade=_inteiro(argumentos, "modalidade", 1),
        pagina=_inteiro(argumentos, "pagina", 1), total_paginas=_inteiro(argumentos, "total_paginas"),
        total_na_fonte=_inteiro(argumentos, "total_na_fonte"), recebidos_ate_aqui=_inteiro(argumentos, "recebidos_ate_aqui"),
        linhas=linhas, de_fora=de_fora)


def secretaria_do_plano_gravar(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"prefeitura", "id_pca", "linhas"}:
        raise EventoInvalido("secretaria_do_plano.gravar recebe so prefeitura, id_pca e linhas")
    try:
        return secretaria_do_plano.gravar(con, prefeitura=_texto(argumentos, "prefeitura"), id_pca=_texto(argumentos, "id_pca"),
                                          linhas=secretaria_do_plano.linhas_de_dicionarios(argumentos["linhas"]))
    except secretaria_do_plano.EntradaInvalida as erro:
        raise EventoInvalido(str(erro)) from None


def _limite(argumentos: dict, maximo: int, padrao: int) -> int:
    limite = argumentos.get("limite", padrao)
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= maximo:
        raise EventoInvalido(f"limite tem de ser um inteiro de 1 a {maximo}")
    return limite


def documentos_pendentes(con: db.Conexao, argumentos: dict) -> dict:
    if not set(argumentos) <= {"limite", "cnpj", "espera_dias"}:
        raise EventoInvalido("documentos_da_compra.pendentes recebe so limite, cnpj e espera_dias")
    cnpj = argumentos.get("cnpj")
    if cnpj is not None:
        _texto(argumentos, "cnpj")
    espera = argumentos.get("espera_dias", documentos_da_compra.ESPERA_PADRAO_DA_LISTA_DIAS)
    if isinstance(espera, bool) or not isinstance(espera, int) or not 0 <= espera <= 365:
        raise EventoInvalido("espera_dias tem de ser um inteiro de 0 a 365")
    return documentos_da_compra.pendentes(con, _limite(argumentos, documentos_da_compra.LIMITE_DE_PENDENTES, 50), cnpj, espera)


def documentos_gravar(con: db.Conexao, argumentos: dict) -> dict:
    obrigatorios = {"chave_compra", "atualizada_no_portal_em", "arquivos_na_lista", "completa", "arquivos"}
    if not obrigatorios <= set(argumentos) <= obrigatorios | {"lista_falhou"}:
        raise EventoInvalido("documentos_da_compra.gravar recebe so chave_compra, atualizada_no_portal_em, arquivos_na_lista, completa, arquivos e, se a lista falhou, lista_falhou")
    if not isinstance(argumentos["completa"], bool):
        raise EventoInvalido("completa tem de ser verdadeiro ou falso")
    try:
        return documentos_da_compra.gravar(con, chave_compra=argumentos["chave_compra"], atualizada_no_portal_em=argumentos["atualizada_no_portal_em"],
                                           arquivos_na_lista=argumentos["arquivos_na_lista"], completa=argumentos["completa"],
                                           arquivos=argumentos["arquivos"], lista_falhou=argumentos.get("lista_falhou"))
    except documentos_da_compra.EntradaInvalida as erro:
        raise EventoInvalido(str(erro)) from None


def documentos_citacoes(con: db.Conexao, argumentos: dict) -> dict:
    if not set(argumentos) <= {"item", "id_pca", "limite"}:
        raise EventoInvalido("documentos_da_compra.citacoes recebe so item, id_pca e limite")
    item = argumentos.get("item")
    if item is not None:
        _inteiro(argumentos, "item", 1)
    id_pca = argumentos.get("id_pca")
    if id_pca is not None:
        _texto(argumentos, "id_pca")
    return documentos_da_compra.citacoes(con, item=item, id_pca=id_pca, limite=_limite(argumentos, documentos_da_compra.LIMITE_DAS_CITACOES, 20))


def _cnpj(argumentos: dict) -> str:
    cnpj = _texto(argumentos, "cnpj")
    if not (cnpj.isdigit() and len(cnpj) == 14):
        raise EventoInvalido("cnpj tem de ter 14 digitos")
    return cnpj


def ligacao_pela_prova_ligar(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"cnpj"}:
        raise EventoInvalido("ligacao_pela_prova.ligar recebe so o campo cnpj")
    resultado, gravacao = ligacao_pela_prova.ligar_e_gravar(con, _cnpj(argumentos))
    return {"ligacoes": gravacao.gravadas, "mudadas": gravacao.mudadas, "aposentadas": gravacao.aposentadas,
            "por_regra": resultado.contar(), "citacoes_sem_ligacao_por_motivo": gravacao.sem_ligacao}


def ligacao_pela_prova_contar(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"cnpj"}:
        raise EventoInvalido("ligacao_pela_prova.contar recebe so o campo cnpj")
    return ligacao_pela_prova.contar(con, _cnpj(argumentos))


def ligacao_pela_prova_provas(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"id_pca", "numero_item"}:
        raise EventoInvalido("ligacao_pela_prova.provas recebe so id_pca e numero_item")
    return ligacao_pela_prova.provas_da_linha(con, _texto(argumentos, "id_pca"), _inteiro(argumentos, "numero_item", 1))


def ligacao_por_candidato_ligar(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"cnpj"}:
        raise EventoInvalido("ligacao_por_candidato.ligar recebe so o campo cnpj")
    resultado, gravacao = ligacao_por_candidato.candidatar_e_gravar(con, _cnpj(argumentos))
    return {"candidatos": gravacao.gravadas, "mudadas": gravacao.mudadas, "aposentadas": gravacao.aposentadas, "por_grau": resultado.contar()}


def ligacao_por_candidato_candidatos(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"id_pca", "numero_item"}:
        raise EventoInvalido("ligacao_por_candidato.candidatos recebe so id_pca e numero_item")
    return ligacao_por_candidato.candidatos_da_linha(con, _texto(argumentos, "id_pca"), _inteiro(argumentos, "numero_item", 1))


def ligacao_conferida_executar(con: db.Conexao, op: str, argumentos: dict) -> dict:
    try:
        if op == "ligacao_conferida.carregar":
            if set(argumentos) != {"cnpj", "entradas"}:
                raise EventoInvalido("ligacao_conferida.carregar recebe cnpj e entradas")
            return ligacao_conferida.carregar(con, _cnpj(argumentos), argumentos["entradas"])
        if op == "ligacao_conferida.aposentar":
            if set(argumentos) != {"cnpj", "mantidas"} or not isinstance(argumentos["mantidas"], list):
                raise EventoInvalido("ligacao_conferida.aposentar recebe cnpj e mantidas (lista)")
            return {"aposentadas": ligacao_conferida.aposentar_a_carga_que_sumiu(con, _cnpj(argumentos), [tuple(m) for m in argumentos["mantidas"]])}
        if op == "ligacao_conferida.ligar":
            if set(argumentos) != {"cnpj"}:
                raise EventoInvalido("ligacao_conferida.ligar recebe so o campo cnpj")
            return ligacao_conferida.ligar_o_orgao(con, _cnpj(argumentos))
        if op == "ligacao_conferida.contar":
            if set(argumentos) != {"cnpj"}:
                raise EventoInvalido("ligacao_conferida.contar recebe so o campo cnpj")
            return ligacao_conferida.contar(con, _cnpj(argumentos))
        if set(argumentos) != {"id_pca", "numero_item"}:
            raise EventoInvalido("ligacao_conferida.linha recebe so id_pca e numero_item")
        return ligacao_conferida.da_linha(con, _texto(argumentos, "id_pca"), _inteiro(argumentos, "numero_item", 1))
    except ligacao_conferida.CargaInvalida as erro:
        raise EventoInvalido(str(erro)) from None


def textos_de_editais_gravar(con: db.Conexao, argumentos: dict) -> dict:
    textos = argumentos.get("textos")
    if set(argumentos) != {"textos"} or not isinstance(textos, list) or len(textos) > 20 or not all(
            isinstance(t, dict) and set(t) == {"chave_compra", "sequencial_documento", "texto"} and isinstance(t["chave_compra"], str)
            and isinstance(t["texto"], str) and isinstance(t["sequencial_documento"], int) and not isinstance(t["sequencial_documento"], bool)
            for t in textos):
        raise EventoInvalido("textos_de_editais.gravar recebe textos: ate 20 de {chave_compra, sequencial_documento, texto}")
    return textos_de_editais.gravar_textos(con, [(t["chave_compra"], t["sequencial_documento"], t["texto"]) for t in textos])


def rodada_da_noite_marcar(con: db.Conexao, argumentos: dict) -> dict:
    if not {"dia", "passo", "estado"} <= set(argumentos) <= {"dia", "passo", "estado", "detalhe"}:
        raise EventoInvalido("rodada_da_noite.marcar recebe dia, passo, estado e, se quiser, detalhe")
    detalhe = argumentos.get("detalhe", {})
    if not isinstance(detalhe, dict):
        raise EventoInvalido("detalhe tem de ser um objeto")
    try:
        return rodada_da_noite.marcar(con, argumentos["dia"], argumentos["passo"], argumentos["estado"], detalhe)
    except ValueError as erro:
        raise EventoInvalido(str(erro)) from None


def rodada_da_noite_estado(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"dia"}:
        raise EventoInvalido("rodada_da_noite.estado recebe so o campo dia")
    try:
        return rodada_da_noite.estado(con, argumentos["dia"])
    except ValueError as erro:
        raise EventoInvalido(str(erro)) from None


def orgaos_do_cliente_executar(con: db.Conexao, op: str, argumentos: dict) -> dict:
    try:
        if op == "orgaos_do_cliente.listar":
            _sem_argumentos(op, argumentos)
            return orgaos_do_cliente.listar(con)
        if op == "orgaos_do_cliente.classificar":
            if not {"ciclo"} <= set(argumentos) <= {"ciclo", "cidade"}:
                raise EventoInvalido("orgaos_do_cliente.classificar recebe ciclo e, se quiser, cidade")
            cidade = _texto(argumentos, "cidade") if "cidade" in argumentos else None
            return orgaos_do_cliente.classificar(con, _dia(argumentos, "ciclo").isoformat(), cidade=cidade)
        if op == "orgaos_do_cliente.duvidas":
            if not set(argumentos) <= {"limite"}:
                raise EventoInvalido("orgaos_do_cliente.duvidas recebe so o campo limite, opcional")
            limite = _inteiro(argumentos, "limite", 1) if "limite" in argumentos else orgaos_do_cliente.LIMITE_DA_LISTA_DE_DUVIDAS
            return orgaos_do_cliente.duvidas(con, min(limite, orgaos_do_cliente.LIMITE_DA_LISTA_DE_DUVIDAS))
        if set(argumentos) - {"cnpj", "situacao", "motivo", "dia", "nome", "prova"} or not {"cnpj", "situacao", "motivo", "dia"} <= set(argumentos):
            raise EventoInvalido("orgaos_do_cliente.decidir recebe cnpj, situacao, motivo e dia, e nome se quiser")
        return orgaos_do_cliente.decidir(con, _texto(argumentos, "cnpj"), _texto(argumentos, "situacao"), _texto(argumentos, "motivo"),
                                         _dia(argumentos, "dia").isoformat(), argumentos.get("nome"), argumentos.get("prova"))
    except orgaos_do_cliente.OrgaoInvalido as erro:
        raise EventoInvalido(str(erro)) from None


def rotinas(con: db.Conexao) -> dict:
    resultados: dict[str, dict] = {}
    falhas: list[str] = []
    for nome, funcao in ROTINAS.items():
        try:
            resultados[nome] = funcao(con)
        except Exception as erro:  # noqa: BLE001 - uma rotina que falha não para as outras
            falhas.append(nome)
            print(f"[compras-banco] rotina {nome} falhou: {falha(None, erro)['erro']}", file=sys.stderr, flush=True)
    if falhas:
        raise RuntimeError(f"rotinas que falharam: {', '.join(falhas)} (o motivo de cada uma esta no log da funcao)")
    return {"rotinas": resultados}


def executar(con: db.Conexao, op: str, argumentos: dict) -> object:
    if op == "catalogo":
        _sem_argumentos(op, argumentos)
        return catalogo(con)
    if op == "ping":
        _sem_argumentos(op, argumentos)
        return {"ping": int(con.execute("SELECT 1 AS um").fetchone()["um"])}
    if op == "prova.gravar":
        return prova_gravar(con, argumentos)
    if op == "prova.ler":
        return prova_ler(con, argumentos)
    if op == "chamadas_de_ia.gravar":
        return chamadas_de_ia.gravar(con, argumentos)
    if op == "chamadas_de_ia.gasto_hoje":
        _sem_argumentos(op, argumentos)
        return chamadas_de_ia.gasto_hoje(con)
    if op == "chamadas_de_ia.ler":
        if set(argumentos) != {"run_id"}:
            raise EventoInvalido("chamadas_de_ia.ler recebe so o campo run_id")
        return chamadas_de_ia.ler(con, argumentos["run_id"])
    if op == "chamadas_de_ia.relatorio":
        if not set(argumentos) <= {"desde", "ate", "passo", "tipo", "modelo"}:
            raise EventoInvalido("chamadas_de_ia.relatorio recebe so desde, ate, passo, tipo e modelo, todos opcionais")
        return chamadas_de_ia.relatorio(con, argumentos.get("desde"), argumentos.get("ate"), argumentos.get("passo"),
                                        argumentos.get("tipo"), argumentos.get("modelo"))
    if op == "cotacao_dolar.ler":
        _sem_argumentos(op, argumentos)
        return cotacao_dolar.ler_gravadas(con)
    if op == "cotacao_dolar.gravar":
        if set(argumentos) != {"linhas"} or not isinstance(argumentos["linhas"], list) or len(argumentos["linhas"]) > 400:
            raise EventoInvalido("cotacao_dolar.gravar recebe so linhas, uma lista de ate 400")
        try:
            return {"entraram": cotacao_dolar.gravar(con, argumentos["linhas"])}
        except (ValueError, TypeError, KeyError, ArithmeticError) as erro:
            raise EventoInvalido(f"cotacao_dolar.gravar: linha fora do formato ({type(erro).__name__})") from None
    if op == "acesso.entrar":
        if set(argumentos) != {"email", "chave"}:
            raise EventoInvalido("acesso.entrar recebe so email e chave")
        try:
            return {"entrou": True, "usuario": acesso_do_piloto.autenticar(
                con, argumentos["email"], argumentos["chave"]).como_dict()}
        except acesso_do_piloto.ContaBloqueada:
            return {"entrou": False, "motivo": "bloqueada"}
        except acesso_do_piloto.AcessoNegado:
            return {"entrou": False, "motivo": "recusada"}
    if op == "acesso.cascata":
        if set(argumentos) != {"usuario_id"}:
            raise EventoInvalido("acesso.cascata recebe so usuario_id")
        return acesso_do_piloto.cascata(con, argumentos["usuario_id"])
    if op == "acesso.processos":
        if set(argumentos) != {"usuario_id", "sistema"}:
            raise EventoInvalido("acesso.processos recebe so usuario_id e sistema")
        return acesso_do_piloto.processos(con, argumentos["usuario_id"], argumentos["sistema"])
    if op == "busca.buscar":
        if set(argumentos) != {"usuario_id", "q"}:
            raise EventoInvalido("busca.buscar recebe so usuario_id e q")
        try:
            return busca_do_piloto.buscar(con, argumentos["usuario_id"], argumentos["q"])
        except busca_do_piloto.TermoInvalido as erro:
            raise EventoInvalido(str(erro)) from None
    if op == "contratos_do_cliente.gravar":
        return contratos_do_cliente_gravar(con, argumentos)
    if op == "contratos_do_cliente.contar":
        _sem_argumentos(op, argumentos)
        return compras_contratos.contar(con)
    if op == "secretaria_do_plano.gravar":
        return secretaria_do_plano_gravar(con, argumentos)
    if op == "plano_anual.gravar":
        return plano_anual_gravar(con, argumentos)
    if op == "plano_anual.conferidos":
        return plano_anual_conferidos(con, argumentos)
    if op == "compras_do_orgao.estado":
        return compras_do_orgao_estado(con, argumentos)
    if op == "compras_do_orgao.gravar_pagina":
        return compras_do_orgao_gravar_pagina(con, argumentos)
    if op == "documentos_da_compra.pendentes":
        return documentos_pendentes(con, argumentos)
    if op == "documentos_da_compra.gravar":
        return documentos_gravar(con, argumentos)
    if op == "documentos_da_compra.contar":
        _sem_argumentos(op, argumentos)
        return documentos_da_compra.contar(con)
    if op == "documentos_da_compra.citacoes":
        return documentos_citacoes(con, argumentos)
    if op == "plano_anual.contar":
        _sem_argumentos(op, argumentos)
        return banco_do_piloto.contar_plano(con)
    if op == "ligacao_pela_prova.ligar":
        return ligacao_pela_prova_ligar(con, argumentos)
    if op == "ligacao_pela_prova.contar":
        return ligacao_pela_prova_contar(con, argumentos)
    if op == "ligacao_pela_prova.provas":
        return ligacao_pela_prova_provas(con, argumentos)
    if op == "ligacao_por_candidato.ligar":
        return ligacao_por_candidato_ligar(con, argumentos)
    if op == "ligacao_por_candidato.candidatos":
        return ligacao_por_candidato_candidatos(con, argumentos)
    if op == "rodada_da_noite.marcar":
        return rodada_da_noite_marcar(con, argumentos)
    if op == "rodada_da_noite.estado":
        return rodada_da_noite_estado(con, argumentos)
    if op.startswith("ligacao_conferida."):
        return ligacao_conferida_executar(con, op, argumentos)
    if op == "textos_de_editais.gravar":
        return textos_de_editais_gravar(con, argumentos)
    if op.startswith("orgaos_do_cliente."):
        return orgaos_do_cliente_executar(con, op, argumentos)
    if op == "leitura.pagina":
        if not {"conjunto"} <= set(argumentos) <= {"conjunto", "depois_de", "limite", "cnpj"}:
            raise EventoInvalido("leitura.pagina recebe conjunto e, se quiser, depois_de, limite e cnpj")
        try:
            return leitura_do_piloto.pagina(con, argumentos["conjunto"], argumentos.get("depois_de"),
                                            argumentos.get("limite", leitura_do_piloto.LIMITE_PADRAO), argumentos.get("cnpj"))
        except leitura_do_piloto.PedidoInvalido as erro:
            raise EventoInvalido(str(erro)) from None
    if op in ("trava_do_leitor.pegar", "trava_do_leitor.soltar"):
        pegar = op.endswith("pegar")
        if set(argumentos) != ({"nome", "dono", "segundos"} if pegar else {"nome", "dono"}):
            raise EventoInvalido(f"{op} recebe " + ("nome, dono e segundos" if pegar else "nome e dono"))
        try:
            if pegar:
                return trava_do_leitor.pegar(con, argumentos["nome"], argumentos["dono"], argumentos["segundos"])
            return trava_do_leitor.soltar(con, argumentos["nome"], argumentos["dono"])
        except (ValueError, TypeError) as erro:
            raise EventoInvalido(f"{op}: {erro}") from None
    if op == "rotinas":
        _sem_argumentos(op, argumentos)
        return rotinas(con)
    raise EventoInvalido(f"operacao sem executor: {op}")


def _abrir(instancia: str) -> db.Conexao:
    global _conexao
    if _conexao is None or _conexao.closed or _conexao.broken:
        cfg = config.carregar(instancia)
        _conexao = db.conectar_restrito(instancia, db.url_da_config(cfg))
    return _conexao


def _descartar_se_quebrada() -> None:
    global _conexao
    if _conexao is not None and (_conexao.closed or _conexao.broken):
        _conexao = None


def handler(evento: object, contexto: object = None) -> dict:
    op = evento.get("op") if isinstance(evento, dict) else None
    try:
        instancia = instancia_do_ambiente()
        if instancia != INSTANCIA:
            raise EventoInvalido(f"esta funcao e so da instancia {INSTANCIA}, e o ambiente diz {instancia!r}")
        op, argumentos = operacao(evento, OPERACOES)
        return ok(op, executar(_abrir(instancia), op, argumentos))
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem senha
        _descartar_se_quebrada()
        resposta = falha(op, erro)
        print(f"[compras-banco] {resposta['op']}: {resposta['erro']}", file=sys.stderr, flush=True)
        return resposta
