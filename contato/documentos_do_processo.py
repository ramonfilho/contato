"""Os documentos que o sistema escreve para uma compra, por versão e por parte (27/12/2026).

Para que serve: o estudo técnico, o termo de referência, a requisição, o edital e a minuta do contrato são escritos parte por parte, e a pessoa vê cada parte aparecer,
corrige numa caixa de texto ou manda escrever de novo.
Entrada: de quem usa a tela, o documento a escrever e as correções. Do programa que escreve (o redator), a lista das partes e o texto de cada uma.
Processamento: cada gravação é uma linha nova em parte_do_documento, e vale a mais nova de cada ordem. A correção da pessoa nunca é trocada pelo redator, a não ser que
ela mande escrever aquela parte de novo. A versão que deixou de ser a última manda o redator parar.
Saída: o documento com as partes de agora. Em `ler`, `depois_de` devolve só as que mudaram, para a página perguntar a cada 2 segundos sem trazer o texto inteiro.

NÃO EXISTE FILA. A tela grava o documento e chama o redator na hora, sem esperar. Se nenhuma parte é gravada por PARADO_DEPOIS_DE_S segundos, `retomar` diz à tela para chamar
de novo, e quem escreve pula o que já está pronto. Cada chamada seguida que não deixa nenhuma parte pronta dobra a espera, até ESPERA_MAXIMA_S. A escrita continua com a página fechada.
Com a escrita nova ligada, o estudo e o termo nascem sozinhos, sem a tela pedir (contato/nascimento_do_documento.py), e `retomar` abre o que não nasceu na hora.

O CONTRATO DO REDATOR, na ordem (operações da função do banco, em nome de quem mandou escrever):
  documento.partes        {usuario_id, documento_id, redator, partes: [{ordem, chave, titulo}]}      a lista das partes, para a tela já mostrar todas na espera
  documento.gravar_parte  {usuario_id, documento_id, ordem, estado, texto, quadros, avisos, exigencias}  estado: escrevendo, conferindo, corrigindo ou pronta
  documento.terminar      {usuario_id, documento_id}                                                   quando todas estão prontas
  documento.pegar_a_vez   {usuario_id, documento_id, quem, segundos}   antes de tudo, e de novo a cada 25 segundos: só uma rodada escreve o documento por vez (migração 0059)
  documento.soltar_a_vez  {usuario_id, documento_id, quem, so_se_acabou}   no fim. Com parte por escrever, so_se_acabou=true não solta e devolve quais faltam
  documento.ler_ficha     {usuario_id, processo_id}   a ficha da compra e o que já mudou nela (contato/ficha_guardada.py). Vazia antes do estudo técnico
  documento.guardar_ficha {usuario_id, documento_id, ficha, vez}   assim que ela é decidida. Volta a ficha que vale, com o que a pessoa já tinha corrigido
A resposta com parar=true quer dizer que ninguém espera mais por esta versão, ou que outra rodada escreve agora.
A ficha é da compra, e não do documento. Quando a pessoa corrige uma frase que diz um dado dela, a ficha muda na mesma gravação, e `corrigir_parte` diz o que mudou.
As tabelas são da migração 0057, e a ficha é da 0059, com a mesma regra de acesso por linha do processo.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from typing import Any

from contato import (
    acesso_do_piloto,
    anexo_do_termo,
    compra_em_andamento,
    db,
    dotacao_da_compra,
    escrita_da_compra,
    estudo_dispensado,
    etapas_da_compra,
    ficha_guardada,
    forma_da_compra,
    nascimento_do_documento,
    obra,
    resposta_no_documento,
    troca_do_dado,
    verba_da_compra,
)
from contato.compra_em_andamento import PARA_QUE_FORMA, CompraInvalida
from contato.porta_do_cpf import para_o_log
from contato.processo_da_compra import FORA_DO_ALCANCE, _mover_em
from contato.troca_do_dado import COLUNAS_DA_PARTE, PARTES_DE_AGORA

ESTADOS = ("fila", "escrevendo", "conferindo", "corrigindo", "pronta")
MAXIMO_DE_PARTES = 200
TAMANHO_DO_TEXTO = 60_000
TAMANHO_DOS_ANEXOS = 200_000            # quadros, avisos e exigências de uma parte, em letras de JSON
PARADO_DEPOIS_DE_S = 120
ESPERA_MAXIMA_S = 960                   # menor que os 20 minutos do alarme (carga_mapa/terraform/compras_redator.tf): a falha que se repete manda um e-mail só
SEGUNDO_CLIQUE_S = 10
# a parte como ela era quando a linha de número X foi gravada
PARTES_ATE = PARTES_DE_AGORA.replace("documento_id = %s", "documento_id = %s AND id <= %s")
NOME_DO_DOCUMENTO = {"estudo_tecnico": "estudo técnico", "termo_de_referencia": "termo de referência", "requisicao": "documento da requisição", "edital": "edital", "minuta_do_contrato": "contrato"}
SO_A_PESSOA_ESCREVE = "o sistema ainda nao escreve este documento. O texto e o do modelo da prefeitura, que a pessoa cola"
TETO_DE_FALHAS = 6                       # por documento e por dia, com todas as versões dele (_falhas_de_hoje). As partes prontas ficam guardadas, e no dia seguinte a escrita continua


def _tipo(tipo: Any) -> str:
    if tipo not in etapas_da_compra.ETAPA_DO_DOCUMENTO:
        raise CompraInvalida(f"o documento tem de ser um destes: {sorted(etapas_da_compra.ETAPA_DO_DOCUMENTO)}")
    return tipo


def _texto(nome: str, valor: Any, maximo: int) -> str:
    if not isinstance(valor, str) or not 1 <= len(valor.strip()) <= maximo:
        raise CompraInvalida(f"{nome} tem de ser um texto de 1 a {maximo} caracteres")
    return valor.strip()


def _ultima_versao(a: db.Conexao, processo_id: int, tipo: str) -> dict[str, Any] | None:
    """A versão que vale agora, a mesma da página: a última da forma da compra (compra_em_andamento._das_compras)."""
    return compra_em_andamento._das_compras(a, [processo_id]).get(processo_id, {}).get("documentos", {}).get(tipo)


def _segundos(de: str, ate: str | None = None) -> int:
    return max(0, int((datetime.fromisoformat(ate or db.agora_iso()) - datetime.fromisoformat(de)).total_seconds()))


def _espera(voltas: int) -> int:
    """Quantos segundos sem sinal até chamar de novo: 2, 4, 8 e daí em diante 16 minutos."""
    return min(PARADO_DEPOIS_DE_S * 2 ** min(voltas, 10), ESPERA_MAXIMA_S)


def _falhas_de_hoje(con: db.Conexao, processo_id: int, tipo: str) -> int:
    """Quantas chamadas ao modelo este documento gastou hoje e voltaram vazias ou com erro, pela linha de custo que cada chamada grava (contato/lambdas/redator.py). Todas as versões do dia
    contam juntas: "Escrever de novo" não zera a conta. A que voltou boa não conta. A queda do serviço também não: ela não gasta nada, e o redator já espera o serviço voltar."""
    return con.execute("SELECT count(*) AS quantas FROM chamada_de_ia WHERE substr(inicio, 1, 10) = %s AND passo = %s AND documento LIKE %s AND estado = 'falhou' AND custo_usd > 0",
                       (db.agora_iso()[:10], tipo, f"% da compra {processo_id}, versão %")).fetchone()["quantas"]


def comecar(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str, de_novo: bool = False, sobre: int | None = None) -> dict[str, Any]:
    """Abre o documento para o redator escrever. O segundo clique, ou o de quem chega com ele já escrito, volta com o mesmo documento e chamar=False. `de_novo` abre a versão
    seguinte, e a de antes continua guardada. `sobre` é a linha mais nova que a pessoa tinha na tela: se alguém corrigiu depois dela, nada começa, e volta mudou=True."""
    _tipo(tipo)
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if usuario is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    cadastro = compra_em_andamento.do_cadastro(con, usuario_id, processo_id)
    no_teto = de_novo and _falhas_de_hoje(con, processo_id, tipo) >= TETO_DE_FALHAS
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)
        antes, quem = compra["documentos"].get(tipo), {"id": usuario.id, "papel": usuario.papel}
        if (de_novo or antes is None) and not obra.o_sistema_escreve(compra, tipo):
            raise CompraInvalida(obra.SO_A_ENGENHARIA)
        no_lugar_da_justificativa = tipo == "estudo_tecnico" and etapas_da_compra.pode_escrever_o_estudo(quem, compra)
        if no_lugar_da_justificativa:          # o estudo que já existia volta como estava, com o motivo de quem devolveu
            compra_em_andamento._gravar_campo(a, usuario_id, processo_id, estudo_dispensado.ETAPA, estudo_dispensado.CAMINHO, estudo_dispensado.ESCREVER, db.agora_iso())
        # quem descarta no meio da escrita abre outra versão. O segundo clique dessa mesma ordem encontra a versão que acabou de nascer
        if antes is not None and antes["estado"] != "nao" and (not de_novo or (antes["estado"] == "escrevendo" and _segundos(antes["comecou_em"]) < SEGUNDO_CLIQUE_S)):
            return {"documento_id": antes["id"], "tipo": tipo, "versao": antes["versao"], "chamar": False}
        if antes is not None and sobre is not None and a.execute("SELECT 1 FROM parte_do_documento WHERE documento_id = %s AND id > %s AND por = 'pessoa' LIMIT 1", (antes["id"], sobre)).fetchone():
            return {"documento_id": antes["id"], "tipo": tipo, "versao": antes["versao"], "chamar": False, "mudou": True}
        if not no_lugar_da_justificativa and not etapas_da_compra.pode_mexer_no_texto(quem, compra, tipo):
            raise CompraInvalida("este documento nao pode ser escrito agora por este usuario")
        if tipo in etapas_da_compra.DOCUMENTOS["edital"] and forma_da_compra.sem_disputa(forma_da_compra.gravada(compra)):
            raise CompraInvalida(SO_A_PESSOA_ESCREVE)
        if antes is not None and no_teto:          # a versão nova nasceria vazia e ficaria vazia até amanhã. As partes prontas são da versão de agora
            return {"documento_id": antes["id"], "tipo": tipo, "versao": antes["versao"], "chamar": False, "teto": True}
        novo = abrir_versao(a, usuario_id, processo_id, tipo)
        if escrita_da_compra.versao() and tipo in escrita_da_compra.NA_ORDEM:
            nascimento_do_documento.anotar(a, usuario_id, compra_em_andamento.completar(a, compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)), tipo, novo["documento_id"])
    return {**novo, "chamar": True}


def abrir_versao(a: db.Conexao, usuario_id: int, processo_id: int, tipo: str) -> dict[str, Any]:
    """A primeira versão do documento, ou a seguinte, ainda sem partes. Quem confere se ela cabe é quem chama."""
    agora, versao = db.agora_iso(), compra_em_andamento.proxima_versao(a, processo_id, tipo)
    novo = a.execute("INSERT INTO documento_do_processo (processo_id, tipo, versao, usuario_id, comecou_em, chamado_em) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                     (processo_id, tipo, versao, usuario_id, agora, agora)).fetchone()
    return {"documento_id": novo["id"], "tipo": tipo, "versao": versao}


def retomar(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str) -> dict[str, Any]:
    """Diz à tela para chamar o redator outra vez quando a escrita parou. Só um pedido em cada espera recebe chamar=True, por mais páginas que perguntem,
    e com ele vai quantas chamadas seguidas já não deram nenhuma parte pronta. No teto de falhas do dia ninguém chama, mesmo com a página aberta.
    Com a escrita nova ligada, o estudo ou o termo que não nasceu na hora nasce aqui, quando quem abre a página faz a parte da secretaria, e volta com chamar=True."""
    _tipo(tipo)
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id) if escrita_da_compra.versao() else None          # antes da transação, que não lê o cadastro
    falhas, cadastro = _falhas_de_hoje(con, processo_id, tipo), compra_em_andamento.do_cadastro(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        if usuario and etapas_da_compra.SECRETARIA in etapas_da_compra.faz_a_parte_de({"id": usuario.id, "papel": usuario.papel}, compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)):
            if novo := nascimento_do_documento.nascer(a, usuario_id, processo_id, cadastro, pela_pagina=True):
                return {**novo, "chamar": True}
        documento = _ultima_versao(a, processo_id, tipo)
        if documento is None and usuario:          # ainda não é a hora dele, ou quem abriu a página não faz esta parte
            return {"documento_id": None, "tipo": tipo, "chamar": False}
        if documento is None:
            raise CompraInvalida(FORA_DO_ALCANCE)
        if not obra.o_sistema_escreve(compra_em_andamento.ler_para_gravar(a, processo_id, cadastro), tipo):          # a compra virou obra no meio da escrita
            return {"documento_id": documento["id"], "tipo": tipo, "chamar": False}
        partes = a.execute(PARTES_DE_AGORA, (documento["id"],)).fetchall()
        escrevendo = documento["terminou_em"] is None or any(p["estado"] != "pronta" for p in partes)
        sinal = max([documento["chamado_em"], *(p["gravada_em"] for p in partes)])
        if not escrevendo or falhas >= TETO_DE_FALHAS or _segundos(sinal) < _espera(documento["voltas_sem_parte"]):
            return {"documento_id": documento["id"], "tipo": tipo, "chamar": False}
        a.execute("UPDATE documento_do_processo SET chamado_em = %s, voltas_sem_parte = voltas_sem_parte + 1 WHERE id = %s", (db.agora_iso(), documento["id"]))
    return {"documento_id": documento["id"], "tipo": tipo, "chamar": True, "voltas": documento["voltas_sem_parte"] + 1}


def parados(con: db.Conexao) -> list[dict[str, Any]]:
    """Todo documento por acabar que ninguém está escrevendo, com quem o pediu: o redator continua todos quando a chave nova entra (contato/lambdas/redator.py, redator.continuar)."""
    with db.escrever(con):
        return [dict(l) for l in con.execute("SELECT * FROM documentos_parados(%s) ORDER BY documento_id", (db.agora_iso(),)).fetchall()]


def _para_o_redator(a: db.Conexao, documento_id: int, trancar: bool = False) -> dict[str, Any]:
    """O documento em que o redator grava, e se ele ainda é a última versão da forma dele: o edital que estava sendo escrito quando a forma mudou acaba, e fica guardado. `trancar` segura a linha até o fim da transação."""
    linha = a.execute("SELECT id, processo_id, tipo, versao, terminou_em, vez_de, vez_ate, voltas_sem_parte, NOT EXISTS (SELECT 1 FROM documento_do_processo n WHERE n.processo_id = d.processo_id AND n.tipo = d.tipo "
                      f"AND n.versao > d.versao AND {PARA_QUE_FORMA.replace('redator', 'n.redator')} = {PARA_QUE_FORMA.replace('redator', 'd.redator')}) AS e_a_ultima FROM documento_do_processo d WHERE id = %s" + (" FOR UPDATE OF d" if trancar else ""), (documento_id,)).fetchone()
    if linha is None:
        raise CompraInvalida(FORA_DO_ALCANCE)
    return dict(linha)


def partes(con: db.Conexao, usuario_id: int, documento_id: int, *, redator: str, partes: Any) -> dict[str, Any]:
    """A lista das partes, na ordem, todas na espera. O redator que volta depois de parar recebe a lista de antes, e ela não é gravada de novo. Na versão que o sistema abriu sozinho porque
    um dado mudou, a parte que uma pessoa tinha corrigido já entra pronta, com o texto dela, e o redator não a troca."""
    redator = _texto("redator", redator, 120)
    if not isinstance(partes, list) or not 1 <= len(partes) <= MAXIMO_DE_PARTES or not all(isinstance(p, dict) and set(p) == {"ordem", "chave", "titulo"} for p in partes):
        raise CompraInvalida(f"partes tem de ser uma lista de 1 a {MAXIMO_DE_PARTES}, cada uma com ordem, chave e titulo")
    if [p["ordem"] for p in partes] != list(range(1, len(partes) + 1)):
        raise CompraInvalida("a ordem das partes tem de ser 1, 2, 3, sem salto")
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        documento = _para_o_redator(a, documento_id)
        if not documento["e_a_ultima"]:
            return {"gravada": False, "parar": True, "partes": []}
        antes = a.execute(PARTES_DE_AGORA, (documento_id,)).fetchall()
        if not antes:
            a.execute("UPDATE documento_do_processo SET redator = %s WHERE id = %s", (redator, documento_id))
            dela = _da_pessoa(a, documento)
            for p in partes:
                chave, titulo = _texto("chave", p["chave"], 80), _texto("titulo", p["titulo"], 300)
                if corrigida := next((x for x in dela if x["chave"] == chave), None):
                    dela.remove(corrigida)
                    troca_do_dado.inserir_parte(a, documento["processo_id"], documento_id, usuario_id, "pessoa", {**corrigida, "ordem": p["ordem"], "titulo": titulo})
                    continue
                a.execute("INSERT INTO parte_do_documento (processo_id, documento_id, ordem, chave, titulo, estado, por, usuario_id, gravada_em) VALUES (%s, %s, %s, %s, %s, 'fila', 'sistema', %s, %s)",
                          (documento["processo_id"], documento_id, p["ordem"], chave, titulo, usuario_id, db.agora_iso()))
        agora = antes or a.execute(PARTES_DE_AGORA, (documento_id,)).fetchall()
    return {"gravada": not antes, "parar": False, "partes": [{"ordem": p["ordem"], "chave": p["chave"], "estado": p["estado"]} for p in agora]}


def _da_pessoa(v: db.Conexao, documento: dict[str, Any], ficha: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """As partes corrigidas por pessoas que a versão nova herda da de antes (contato/nascimento_do_documento.py)."""
    if not escrita_da_compra.versao():
        return []
    ficha = troca_do_dado.ler_ficha(v, documento["processo_id"])[0] if ficha is None else ficha
    return nascimento_do_documento.linhas(v, nascimento_do_documento.da_ficha(ficha, documento["tipo"], documento["id"]).get("da_pessoa") or [])


def pegar_a_vez(con: db.Conexao, usuario_id: int, documento_id: int, *, quem: str, segundos: int = 90) -> dict[str, Any]:
    """Só uma rodada do redator escreve o documento por vez. Quem já tem a vez a renova, e a vez vencida é de quem pedir. Renovar é também o sinal de vida: enquanto a
    rodada está viva, `retomar` não manda a tela chamar outra."""
    quem = _texto("quem", quem, 120)
    if not isinstance(segundos, int) or isinstance(segundos, bool) or not 1 <= segundos <= 300:
        raise CompraInvalida("segundos tem de ser um inteiro de 1 a 300")
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        documento = _para_o_redator(a, documento_id, trancar=True)
        if not documento["e_a_ultima"]:
            return {"minha": False, "ate": None, "parar": True}
        agora = datetime.fromisoformat(db.agora_iso())
        if documento["vez_de"] not in (None, quem) and datetime.fromisoformat(documento["vez_ate"]) > agora:
            return {"minha": False, "ate": documento["vez_ate"], "parar": False}
        ate = (agora + timedelta(seconds=segundos)).isoformat()
        a.execute("UPDATE documento_do_processo SET vez_de = %s, vez_ate = %s, chamado_em = %s WHERE id = %s", (quem, ate, agora.isoformat(), documento_id))
    return {"minha": True, "ate": ate, "parar": False}


def soltar_a_vez(con: db.Conexao, usuario_id: int, documento_id: int, *, quem: str, so_se_acabou: bool = False) -> dict[str, Any]:
    """Devolve a vez. Com `so_se_acabou` e parte por escrever, a vez fica, e volta quais faltam: é a parte que a pessoa mandou escrever de novo no meio da rodada."""
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        documento = _para_o_redator(a, documento_id, trancar=True)
        faltam = [p["ordem"] for p in a.execute(PARTES_DE_AGORA, (documento_id,)).fetchall() if p["estado"] != "pronta"]
        minha = documento["vez_de"] == quem
        solta = minha and not (so_se_acabou and faltam and documento["e_a_ultima"])
        if solta:
            a.execute("UPDATE documento_do_processo SET vez_de = NULL, vez_ate = NULL WHERE id = %s", (documento_id,))
    return {"soltou": solta, "faltam": faltam}


def _anexos(nome: str, valor: Any, campos: set[str]) -> list[dict[str, Any]]:
    if not isinstance(valor, list) or not all(isinstance(x, dict) and set(x) == campos for x in valor) or len(str(valor)) > TAMANHO_DOS_ANEXOS:
        raise CompraInvalida(f"{nome} tem de ser uma lista de {sorted(campos)}")
    return valor


def _quadros(valor: Any) -> list[dict[str, Any]]:
    for q in _anexos("quadros", valor, {"titulo", "cabeca", "linhas"}):
        if not isinstance(q["cabeca"], list) or not isinstance(q["linhas"], list) or not all(isinstance(l, list) and len(l) == len(q["cabeca"]) for l in q["linhas"]):
            raise CompraInvalida("cada linha do quadro tem de ter o mesmo numero de colunas da cabeca")
    return valor


def gravar_parte(con: db.Conexao, usuario_id: int, documento_id: int, *, ordem: int, estado: str, texto: str | None = None, quadros: Any = None, avisos: Any = None,
                 exigencias: Any = None, vez: str | None = None) -> dict[str, Any]:
    """O que o redator grava de uma parte. Campo que ele não manda continua como estava. O texto que a pessoa corrigiu não é trocado, e na escrita nova
    só as tabelas dessa parte acompanham o sistema. Com `vez`, só grava quem tem a vez, e
    essa rodada pode completar a parte pronta que o sistema escreveu (o relatório das exigências sai no fim), menos no documento já enviado ou aprovado. A parte que voltou
    para a espera só recomeça por "escrevendo"."""
    if estado not in ESTADOS[1:]:
        raise CompraInvalida(f"o estado que o redator grava e um destes: {ESTADOS[1:]}")
    if texto is not None and (not isinstance(texto, str) or len(texto) > TAMANHO_DO_TEXTO):
        raise CompraInvalida(f"o texto da parte vai ate {TAMANHO_DO_TEXTO} caracteres")
    quadros = None if quadros is None else _quadros(quadros)
    avisos = None if avisos is None else _anexos("avisos", avisos, {"trecho", "porque"})
    exigencias = None if exigencias is None else _anexos("exigencias", exigencias, {"id", "texto", "fonte"})
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        documento = _para_o_redator(a, documento_id)
        if not documento["e_a_ultima"]:
            return {"gravada": False, "parar": True}
        atual = a.execute(f"SELECT {COLUNAS_DA_PARTE} FROM parte_do_documento WHERE documento_id = %s AND ordem = %s ORDER BY id DESC LIMIT 1", (documento_id, ordem)).fetchone()
        if atual is None:
            raise CompraInvalida("a parte nao esta na lista deste documento")
        if vez is not None and documento["vez_de"] != vez:
            return {"gravada": False, "parar": True}
        # a caixa de corrigir só muda o texto: a tabela da parte corrigida é a que o sistema acabou de escrever, e não a da versão de antes, que pode trazer outro número
        if (atual["por"] == "pessoa" and estado == "pronta" and quadros is not None and quadros != atual["quadros"] and escrita_da_compra.versao() and documento["tipo"] in escrita_da_compra.NA_ORDEM
                and documento["terminou_em"] is None and (vez is None or documento["vez_de"] == vez)):
            troca_do_dado.inserir_parte(a, documento["processo_id"], documento_id, usuario_id, "pessoa", {**atual, "quadros": quadros})
            return {"gravada": True, "parar": False}
        if atual["por"] == "pessoa" or (atual["estado"] == "pronta" and vez is None) or (vez is not None and atual["estado"] == "fila" and estado != "escrevendo"):
            return {"gravada": False, "parar": False}
        # no documento enviado ou aprovado só entra a parte que alguém mandou escrever de novo, e essa não está pronta. Quem aprova não importa aqui, só a etapa em que a compra está
        if atual["estado"] == "pronta" and etapas_da_compra.estado_do_documento(compra_em_andamento.ler_para_gravar(
                a, documento["processo_id"], {"aberta_pelo_central": False, "aberta_por": None, "aprovadores": {}}), documento["tipo"]) in ("enviado", "aprovado"):
            return {"gravada": False, "parar": False}
        if estado == "pronta" and not (texto or atual["texto"] or "").strip() and not (quadros or atual["quadros"]):
            raise CompraInvalida("a parte pronta precisa do texto ou de um quadro")
        nova = {**atual, "estado": estado, "texto": atual["texto"] if texto is None else texto.strip(), "quadros": atual["quadros"] if quadros is None else quadros,
                "avisos": atual["avisos"] if avisos is None else avisos, "exigencias": atual["exigencias"] if exigencias is None else exigencias}
        nova = dotacao_da_compra.para_guardar(a, documento["processo_id"], nova)          # o texto guarda a marca, e não o código que o redator leu no começo
        troca_do_dado.inserir_parte(a, documento["processo_id"], documento_id, usuario_id, "sistema", nova)
        if estado == "pronta" and documento["voltas_sem_parte"]:
            a.execute("UPDATE documento_do_processo SET voltas_sem_parte = 0 WHERE id = %s", (documento_id,))
    return {"gravada": True, "parar": False}


def terminar(con: db.Conexao, usuario_id: int, documento_id: int) -> dict[str, Any]:
    """Fecha a escrita. A hora do fim é a da primeira vez: reescrever uma parte depois não muda o tempo que o documento levou."""
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        documento = _para_o_redator(a, documento_id)
        if not documento["e_a_ultima"]:
            return {"terminou": False, "parar": True}
        faltam = [p["ordem"] for p in a.execute(PARTES_DE_AGORA, (documento_id,)).fetchall() if p["estado"] != "pronta"]
        if faltam:
            raise CompraInvalida(f"ainda ha parte sem terminar: {faltam[:10]}")
        if documento["terminou_em"] is None:
            a.execute("UPDATE documento_do_processo SET terminou_em = %s WHERE id = %s", (db.agora_iso(), documento_id))
        if escrita_da_compra.versao() and documento["tipo"] in escrita_da_compra.NA_ORDEM:
            try:
                with db.escrever(a):          # a falha aqui não desfaz o fim da escrita, e a página mostra o que a pessoa tinha respondido
                    resposta_no_documento.por_as_que_esperam(a, usuario_id, documento["processo_id"], documento_id, documento["tipo"])
                    resposta_no_documento.por_o_gestor(a, usuario_id, documento["processo_id"], documento_id, documento["tipo"])
            except Exception as erro:  # noqa: BLE001
                print(para_o_log(f"[resposta-no-documento] compra {documento['processo_id']}: {type(erro).__name__}"), file=sys.stderr, flush=True)
    return {"terminou": True, "parar": False}


def _para_a_pessoa(con: db.Conexao, usuario_id: int, processo_id: int, tipo: str) -> tuple[acesso_do_piloto.Usuario, dict[str, Any]]:
    _tipo(tipo)
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if usuario is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    return usuario, compra_em_andamento.do_cadastro(con, usuario_id, processo_id)


def _a_parte(a: db.Conexao, usuario: acesso_do_piloto.Usuario, processo_id: int, tipo: str, ordem: int, cadastro: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    compra = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)
    documento = compra["documentos"].get(tipo)
    atual = documento and a.execute(f"SELECT {COLUNAS_DA_PARTE} FROM parte_do_documento WHERE documento_id = %s AND ordem = %s ORDER BY id DESC LIMIT 1", (documento["id"], ordem)).fetchone()
    if not atual:
        raise CompraInvalida("a parte nao esta neste documento")
    if not etapas_da_compra.pode_mexer_no_texto({"id": usuario.id, "papel": usuario.papel}, compra, tipo, atual["chave"]):
        raise CompraInvalida("este documento nao pode ser corrigido agora por este usuario")
    return compra, documento, dict(atual)


def _mudou(a: db.Conexao, documento_id: int, atual: dict[str, Any], sobre: int, so_o_texto: bool = False) -> bool:
    """A parte de agora não é a que a pessoa tinha na tela. O relatório das exigências troca a linha sem trocar o texto, e isso não conta. Com `so_o_texto`, a tabela também não conta: na escrita nova
    ela muda pelos campos dela, e a caixa de corrigir só grava o texto."""
    if atual["id"] == sobre:
        return False
    vista = a.execute("SELECT texto, quadros FROM parte_do_documento WHERE id = %s AND documento_id = %s AND ordem = %s", (sobre, documento_id, atual["ordem"])).fetchone()
    return vista is None or vista["texto"] != atual["texto"] or (not so_o_texto and vista["quadros"] != atual["quadros"])


def _foi_ela_mesma(a: db.Conexao, documento_id: int, usuario_id: int, ordem: int, sobre: int) -> bool:
    """Tudo o que mudou nesta parte, depois da linha que estava na tela, foi a própria pessoa que mudou."""
    depois = a.execute("SELECT DISTINCT usuario_id FROM parte_do_documento WHERE documento_id = %s AND ordem = %s AND id > %s", (documento_id, ordem, sobre)).fetchall()
    return [l["usuario_id"] for l in depois] == [usuario_id] and a.execute("SELECT 1 FROM parte_do_documento WHERE id = %s AND documento_id = %s AND ordem = %s", (sobre, documento_id, ordem)).fetchone() is not None


def corrigir_parte(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str, ordem: int, texto: str, sobre: int) -> dict[str, Any]:
    """A correção da pessoa. `sobre` é a linha que ela tinha na tela: se outra pessoa gravou no meio, nada é trocado, e volta o texto de agora para ela juntar os dois. O dado que ela
    corrigiu não muda mais nada sozinho, e a verba não se escreve no texto: `verba` traz os códigos que ela escreveu nele, para a página levar ao campo (contato/dotacao_da_compra.py). `trocou` diz se a página tem o que perguntar: uma frase ou uma célula que ainda diz o valor de antes (contato/troca_do_dado.py)."""
    texto = _texto("texto", texto, TAMANHO_DO_TEXTO)
    usuario, cadastro = _para_a_pessoa(con, usuario_id, processo_id, tipo)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra, documento, atual = _a_parte(a, usuario, processo_id, tipo, ordem, cadastro)
        um = dotacao_da_compra.de_agora(a, processo_id)
        if verba_da_compra.mostrar(atual["texto"] or "", um) == texto:                 # o segundo clique, ou quem abriu a caixa e não mudou nada
            return {"gravada": True, "id": atual["id"]}
        da_escrita_nova = bool(escrita_da_compra.versao()) and tipo in escrita_da_compra.NA_ORDEM
        if atual["estado"] != "pronta" or _mudou(a, documento["id"], atual, sobre, so_o_texto=da_escrita_nova):
            dela = {"dela": True} if da_escrita_nova and atual["estado"] == "pronta" and _foi_ela_mesma(a, documento["id"], usuario_id, ordem, sobre) else {}
            return {"gravada": False, "id": atual["id"], "texto": verba_da_compra.mostrar(atual["texto"] or "", um), "escrevendo": atual["estado"] != "pronta", **dela}
        try:
            texto, verba = dotacao_da_compra.do_texto(um, atual["texto"] or "", texto)
        except dotacao_da_compra.DotacaoInvalida as erro:
            return {"gravada": False, "recusado": str(erro), "na_verba": True}
        novo = troca_do_dado.inserir_parte(a, processo_id, documento["id"], usuario_id, "pessoa", {**atual, "texto": texto})
        guardada, mudancas = troca_do_dado.ler_ficha(a, processo_id)
        ficha, mudou = ficha_guardada.correcao(guardada, atual, texto, NOME_DO_DOCUMENTO[tipo], ficha_guardada.velhos(mudancas, guardada)) if guardada else ({}, [])
        if mudou:
            troca_do_dado.inserir_ficha(a, processo_id, documento["id"], usuario_id, "pessoa", ficha, mudou)
        mostra = bool(mudou and troca_do_dado.para_escolher(a, compra, troca_do_dado.juntos({"id": usuario.id, "papel": usuario.papel}, compra, tipo), ficha,
                                                            troca_do_dado.ler_ficha(a, processo_id)[1], troca_do_dado.cliques(a, processo_id)))
    return {"gravada": True, "id": novo, "mudou_na_ficha": mudou, "trocou": mostra, "verba": verba}


def trocar_dado(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str, visto: str, escolhidas: list[int]) -> dict[str, Any]:
    """Um clique resolve o aviso: as frases escolhidas passam a dizer o valor de agora, e as outras ficam como certas, com quem clicou. Sem nenhuma escolhida, é o "Está certo assim".
    Ele vale também para as frases do termo aprovado, que seguram o edital: quem pode devolver o termo pode dizer que ele está certo, e o texto aprovado não muda.
    `visto` é a marca do que estava na tela: se uma frase ou o dado mudou depois, nada é trocado. O segundo clique da mesma pessoa vale como o primeiro."""
    usuario, cadastro = _para_a_pessoa(con, usuario_id, processo_id, tipo)
    if not isinstance(escolhidas, list) or not all(isinstance(n, int) and not isinstance(n, bool) for n in escolhidas):
        raise CompraInvalida("as escolhidas sao os numeros das frases da tela")
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra, quem = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro), {"id": usuario.id, "papel": usuario.papel}
        tipos, confere_o_termo = troca_do_dado.juntos(quem, compra, tipo), etapas_da_compra.quem_devolve_o_termo(quem, compra)
        if tipo not in tipos and not confere_o_termo:
            raise CompraInvalida("este documento nao pode ser corrigido agora por este usuario")
        (ficha, mudancas), linhas = troca_do_dado.ler_ficha(a, processo_id), troca_do_dado.cliques(a, processo_id)
        do_termo = troca_do_dado.no_termo_aprovado(a, compra, ficha, mudancas, linhas) if confere_o_termo and not escolhidas else []
        if confere_o_termo and not escolhidas and tipo not in tipos and troca_do_dado.a_verba_do_termo(a, compra):
            raise CompraInvalida("o termo foi aprovado com outra dotação. Devolva o termo à secretaria, que confere e envia de novo")
        itens = do_termo if do_termo and troca_do_dado.visto(do_termo) == visto else troca_do_dado.para_escolher(a, compra, tipos if tipo in tipos else [], ficha, mudancas, linhas)
        if not itens or troca_do_dado.visto(itens) != visto:
            return {"feito": any(t.get("visto") == visto for l in linhas if l["usuario_id"] == usuario_id and not l["desfeito"] for t in l["trocas"])}
        troca_do_dado.no_clique(a, processo_id, usuario_id, ficha, itens, set(escolhidas))
    return {"feito": True}


def desfazer_troca(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str, troca: int) -> dict[str, Any]:
    """Um clique e as partes daquela troca voltam ao texto de antes, com o aviso. A que a pessoa corrigiu depois continua com o que ela escreveu."""
    usuario, cadastro = _para_a_pessoa(con, usuario_id, processo_id, tipo)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra, quem = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro), {"id": usuario.id, "papel": usuario.papel}
        tipos = troca_do_dado.juntos(quem, compra, tipo)
        if etapas_da_compra.quem_devolve_o_termo(quem, compra) and etapas_da_compra.estado_do_documento(compra, troca_do_dado.TERMO) == "aprovado":
            tipos = [*tipos, troca_do_dado.TERMO]          # o "Está certo assim" do termo aprovado também se desfaz. Nele não há parte trocada para voltar
        if not tipos:
            raise CompraInvalida("este documento nao pode ser corrigido agora por este usuario")
        voltaram = troca_do_dado.desfazer(a, processo_id, [compra["documentos"][t]["id"] for t in tipos], usuario_id, troca)
    return {"desfez": voltaram is not None, "voltaram": voltaram or []}


def devolver_o_termo(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any]:
    """O termo aprovado volta à secretaria porque um dado mudou depois da aprovação. O motivo sai pronto, o termo volta como estava, e a página dele pergunta cada lugar que ainda diz o
    valor de antes. Volta feito=False quando não há o que mudar, ou quando a vez já é de outro."""
    usuario, cadastro = _para_a_pessoa(con, usuario_id, processo_id, troca_do_dado.TERMO)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)
        ficha, mudancas = troca_do_dado.ler_ficha(a, processo_id)
        verba = troca_do_dado.a_verba_do_termo(a, compra)
        por, diferente = etapas_da_compra.quem_devolve_o_termo({"id": usuario.id, "papel": usuario.papel}, compra), troca_do_dado.o_termo_diz_outra_coisa(a, compra, ficha, mudancas)
        if not por or not (diferente or verba):
            return {"feito": False}
        motivo = troca_do_dado.motivo_de_devolver(diferente, verba)
        _mover_em(a, usuario_id, processo_id, "devolucao", troca_do_dado.DO_TERMO, motivo)
        volta = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)["ultimo_movimento"]
        a.execute("INSERT INTO andamento_da_compra (processo_id, etapa, acao, por, motivo, depois_do_movimento, usuario_id, feito_em) VALUES (%s, %s, 'devolveu', %s, %s, %s, %s, %s)",
                  (processo_id, troca_do_dado.DO_TERMO, por, motivo, volta, usuario_id, db.agora_iso()))
    return {"feito": True}


def ler_ficha(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any]:
    """Para quem escreve: a ficha de agora e o que já mudou nela."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        ficha, mudancas = troca_do_dado.ler_ficha(v, processo_id)
    return {"ficha": ficha, "mudancas": [{k: m[k] for k in ("chave", "nome", "antes", "agora")} for m in mudancas]}


def guardar_ficha(con: db.Conexao, usuario_id: int, documento_id: int, *, ficha: Any, vez: str | None = None) -> dict[str, Any]:
    """O que o redator decidiu, ou o que o pedido e os preços mudaram. A correção da pessoa continua valendo por cima da decisão nova. Volta a ficha que vale."""
    if not isinstance(ficha, dict) or not isinstance(ficha.get("regras"), dict) or not isinstance(ficha.get("decide"), dict):
        raise CompraInvalida("a ficha traz as regras e o que o estudo decidiu")
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        documento = _para_o_redator(a, documento_id)
        if not documento["e_a_ultima"] or (vez is not None and documento["vez_de"] != vez):
            return {"gravada": False, "parar": True}
        antiga, _ = troca_do_dado.ler_ficha(a, documento["processo_id"])
        nova = ficha_guardada.com_as_correcoes(ficha, antiga)
        if "nascimento" in antiga:          # é do sistema, e quem escreve não a troca, nem com uma ficha lida antes de a compra mudar
            nova["nascimento"] = antiga["nascimento"]
        if nova != antiga:
            troca_do_dado.inserir_ficha(a, documento["processo_id"], documento_id, usuario_id, "sistema", nova, ficha_guardada.comparar(antiga, nova) if antiga else [])
    return {"gravada": True, "parar": False, "ficha": nova}


def escrever_parte_de_novo(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str, ordem: int, sobre: int) -> dict[str, Any]:
    """Põe a parte de volta na espera, para o redator escrever só ela. O texto de antes continua guardado e continua na tela até o novo chegar. `sobre` é a linha que a pessoa
    tinha na tela: se outra pessoa corrigiu a parte depois, nada muda, e volta mudou=True."""
    usuario, cadastro = _para_a_pessoa(con, usuario_id, processo_id, tipo)
    no_teto = _falhas_de_hoje(con, processo_id, tipo) >= TETO_DE_FALHAS
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra, documento, atual = _a_parte(a, usuario, processo_id, tipo, ordem, cadastro)
        if not obra.o_sistema_escreve(compra, tipo):
            raise CompraInvalida(obra.SO_A_ENGENHARIA)
        if forma_da_compra.colado_pela_pessoa(documento["redator"]):
            raise CompraInvalida(SO_A_PESSOA_ESCREVE)
        if atual["estado"] != "pronta":
            return {"documento_id": documento["id"], "tipo": tipo, "chamar": False}
        if _mudou(a, documento["id"], atual, sobre):
            return {"documento_id": documento["id"], "tipo": tipo, "chamar": False, "mudou": True}
        if no_teto:          # a parte presa na espera seguraria o documento inteiro até amanhã
            return {"documento_id": documento["id"], "tipo": tipo, "chamar": False, "teto": True}
        troca_do_dado.inserir_parte(a, processo_id, documento["id"], usuario_id, "sistema", {**atual, "estado": "fila", "avisos": []})
        a.execute("UPDATE documento_do_processo SET chamado_em = %s, voltas_sem_parte = 0 WHERE id = %s", (db.agora_iso(), documento["id"]))
    return {"documento_id": documento["id"], "tipo": tipo, "chamar": True}


def ler(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str, depois_de: int = 0) -> dict[str, Any] | None:
    """A compra e a última versão do documento, com as partes de agora. Com `depois_de`, só as partes gravadas depois daquela linha. None quando a compra não está no alcance."""
    _tipo(tipo)
    compra = compra_em_andamento.ler(con, usuario_id, processo_id)
    if compra is None:
        return None
    documento = compra["documentos"].get(tipo)
    if documento is None or documento["estado"] == "nao":          # o que foi montado para a compra sem disputa fica guardado, e não é o edital da licitação
        return {"compra": compra, "documento": None, "partes": []}
    quem_le = acesso_do_piloto.usuario_por_id(con, usuario_id)          # antes da visão dele, que não lê a tabela de usuários
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        lidas = [dict(p) for p in v.execute(PARTES_DE_AGORA, (documento["id"],)).fetchall()]
        um, verba = dotacao_da_compra.de_agora(v, processo_id), troca_do_dado.a_verba_do_termo(v, compra)
        ficha, mudancas = troca_do_dado.ler_ficha(v, processo_id)
        linhas = troca_do_dado.cliques(v, processo_id) if ficha else []
        da_escrita = resposta_no_documento.para_a_pagina(tipo, ficha, lidas) if documento["estado"] == "pronto" else None          # as perguntas e as sugestões do termo e do estudo
        trocou = troca_do_dado.feitas(compra, tipo, lidas, linhas)
        itens = troca_do_dado.para_escolher(v, compra, troca_do_dado.juntos({"id": quem_le.id, "papel": quem_le.papel}, compra, tipo), ficha, mudancas, linhas) if quem_le and documento["estado"] == "pronto" else []
        no_termo = troca_do_dado.no_termo_aprovado(v, compra, ficha, mudancas, linhas) if tipo != troca_do_dado.TERMO else []
        documento = {**documento, **_como_nasceu(v, documento, lidas, ficha), **resposta_no_documento.das_que_esperam(ficha, tipo, documento["id"], documento["estado"] == "pronto")}
        if tipo == troca_do_dado.TERMO and da_escrita and etapas_da_compra.estado_do_documento(compra, escrita_da_compra.ESTUDO) == "aprovado" and (estudo := compra["documentos"].get(escrita_da_compra.ESTUDO)):
            if diferente := resposta_no_documento.diferente_do_estudo(ficha, troca_do_dado.partes_de_agora(v, estudo["id"])):
                documento["diferente_do_estudo"] = diferente
        if tipo != troca_do_dado.TERMO and compra["documentos"].get(troca_do_dado.TERMO) and etapas_da_compra.estado_do_documento(compra, troca_do_dado.TERMO) == "aprovado":
            trocou += [{**t, "no_termo": True} for t in troca_do_dado.feitas(compra, troca_do_dado.TERMO, [], linhas)]          # o que já foi dito que está certo no termo aprovado
    durante_a_escrita = documento.get("esperam") or documento.get("ficaram_fora") or []
    pessoas = {l["id"]: l["nome"] for l in con.execute("SELECT id, nome FROM usuario WHERE id = ANY(%s)", ([x["usuario_id"] for x in [*lidas, *mudancas, *trocou, *durante_a_escrita, *([verba["linha"]] if verba else [])]],)).fetchall()}

    for x in durante_a_escrita:          # de quem é a resposta dada durante a escrita. A de quem lê a página sai sem nome
        quem_deu = x.pop("usuario_id")
        x["quem"] = None if quem_deu is None else "" if quem_deu == usuario_id else pessoas.get(quem_deu, "Outra pessoa")          # None: a da versão de antes, que a ficha guarda sem o nome

    def com_quem(diferentes: list[dict[str, Any]]) -> list[dict[str, Any]]:          # quem mudou o dado, quando e em que documento
        saem = []
        for d in diferentes:
            m = next(m for m in reversed(mudancas) if m["chave"] == d["chave"])
            saem.append({**d, "quem": pessoas.get(m["usuario_id"], "") if m["por"] == "pessoa" else "", "quando": m["quando"], "onde": m["onde"]})
        return saem
    # o que este documento ainda diz do jeito antigo. O aprovado não muda sozinho: a página mostra. O Anexo I do edital é o termo aprovado, e aparece pelo termo
    prontas = [p for p in lidas if p["estado"] == "pronta" and not anexo_do_termo.e_do_anexo(p["chave"])]
    diferente = com_quem(ficha_guardada.diferencas(prontas, ficha, mudancas, troca_do_dado.certas(linhas, documento["id"])))
    com_a_verba = lambda x: {k: verba_da_compra.mostrar(t, um) if isinstance(t, str) else t for k, t in x.items()}          # as frases mostradas à parte também trocam a marca pelo código
    a_trocar = {"visto": troca_do_dado.visto(itens), "frases": [{**{k: v for k, v in com_a_verba(x).items() if k not in ("frase", "lugar", "documento_id")}, "n": n, "muda": x["lugar"] is not None}
                                                                for n, x in enumerate(com_quem(itens))]} if itens else None
    sinal = max([documento["chamado_em"], *(p["gravada_em"] for p in lidas)])
    restam = max(0, TETO_DE_FALHAS - _falhas_de_hoje(con, processo_id, tipo)) if documento["estado"] == "escrevendo" else TETO_DE_FALHAS
    # o relógio de uma parte escrita de novo começa no clique, e não na primeira escrita do documento
    escrevendo_de_novo = documento["estado"] == "escrevendo" and documento["terminou_em"] is not None
    segundos = _segundos(documento["chamado_em"]) if escrevendo_de_novo else _segundos(documento["comecou_em"], documento["terminou_em"])
    return {"compra": compra, "documento": {**documento, "segundos": segundos,
                                            "falhas_que_restam": restam, "parado": documento["estado"] == "escrevendo" and restam > 0 and _segundos(sinal) >= _espera(documento["voltas_sem_parte"]),
                                            "diferente": diferente, "a_trocar": a_trocar, "escrita": resposta_no_documento.com_a_verba(da_escrita, um, lidas), "o_termo_visto": troca_do_dado.visto(no_termo) if no_termo else "",
                                            "o_termo_diz": [{**d, "frases": [com_a_verba({k: x[k] for k in ("ordem", "tabela", "antes", "valor", "depois")}) for x in no_termo if x["chave"] == d["chave"]]}
                                                            for d in com_quem(ficha_guardada.por_dado(no_termo))],
                                            # a verba que mudou depois da aprovação do termo: o texto dele já diz a nova, e falta aprovar de novo
                                            "a_verba_do_termo": {"antes": verba["antes"], "agora": verba["agora"], "quem": pessoas.get(verba["linha"]["usuario_id"], ""), "quando": verba["linha"]["gravado_em"]} if verba else None,
                                            "trocou": [{**{k: t[k] for k in "troca quando dados".split()}, "no_termo": t.get("no_termo", False), "quem": pessoas.get(t["usuario_id"], "")}      # os três juntos: sozinho entre aspas, o último seria lido como a pasta (scripts/caminho_do_leitor.py)
                                                       for t in trocou]},
            "partes": [{**{k: v for k, v in p.items() if k != "usuario_id"}, "quem": pessoas.get(p["usuario_id"], "")} for p in (verba_da_compra.parte_na_tela(p, um) for p in lidas if p["id"] > depois_de)]}


def _como_nasceu(v: db.Conexao, documento: dict[str, Any], lidas: list[dict[str, Any]], ficha: dict[str, Any]) -> dict[str, Any]:
    """{"reescrito": {porque, fora}} da versão que o sistema abriu porque um dado mudou, para a página avisar. `fora` são as partes corrigidas à mão que a versão nova não tem mais: [{titulo,
    texto}]. A parte herdada volta a dizer quem a corrigiu e quando, e não quem estava na página na hora em que a versão abriu."""
    if escrita_da_compra.versao() and any(p["por"] == "pessoa" for p in lidas):          # a resposta que muda a tabela grava outra linha, e quem corrigiu o texto continua sendo quem o corrigiu
        primeiras = {(l["ordem"], l["texto"]): l for l in v.execute("SELECT DISTINCT ON (ordem, texto) ordem, texto, usuario_id, gravada_em FROM parte_do_documento WHERE documento_id = %s AND por = 'pessoa' "
                                                                  "ORDER BY ordem, texto, id", (documento["id"],)).fetchall()}
        for p in lidas:
            if p["por"] == "pessoa":
                p.update({k: primeiras[p["ordem"], p["texto"]][k] for k in ("usuario_id", "gravada_em")})
    nasceu = nascimento_do_documento.da_ficha(ficha, documento["tipo"], documento["id"]) if escrita_da_compra.versao() else {}
    if not nasceu.get("porque"):
        return {}
    fora = _da_pessoa(v, documento, ficha)
    for p in lidas:
        if p["por"] == "pessoa" and (dela := next((x for x in fora if (x["chave"], x["texto"]) == (p["chave"], p["texto"])), None)):
            p.update(usuario_id=dela["usuario_id"], gravada_em=dela["gravada_em"])
    tem = {p["chave"] for p in lidas}
    return {"reescrito": {"porque": nasceu["porque"], "fora": [{"titulo": x["titulo"], "texto": x["texto"]} for x in fora if lidas and x["chave"] not in tem]}}
