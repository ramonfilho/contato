"""As 3 compras parecidas de Contagem para o servidor escolher, e a escolha dele (itens 0.1.4 e 0.1.13 do fluxo da compra, 23/12/2026).

Para que serve: o servidor vê 3 compras parecidas com o pedido, abre cada uma e escolhe com qual seguir. O redator (o programa que escreve o
documento) lê só a compra escolhida. Decisões do Ramon de 23/12/2026: 138 ("138 - Pode ser."), 140 ("sim, pode ser pelo caminho C, após a
avaliação da similaridade entre diferentes tipos de documento."), 141 ("141, sim.") e 143, 144 e 145 ("143, 144 e 145: sim").
O que consome: a busca da base de leitura (contato/base_de_leitura.py), as compras e as partes dos documentos do banco do piloto, o processo
da compra e a tabela escolha_da_compra_parecida (migração 0044).
Quem usa: a página das compras parecidas (contato/tela_compras_parecidas.py) e, no passo 3, o redator, por `modelo`.
Como se prova: tests/test_compras_para_escolher.py.

São sete operações da função do banco:
1- pedido: o texto do pedido do processo (o que a secretaria escreveu em cada item, ou o título), o documento da vez, pela etapa, e o que já
   foi escolhido.
2- candidatas: as 20 candidatas do juiz (Decisão 188), já sem as formas que não servem para a compra nova, com o que o cartão e a compra aberta mostram. Quem escolhe a primeira é o modelo barato, fora da
   rede privada, na tela.
3- escolher: grava a escolha. Uma linha por escolha, sem apagar.
4- modelo: a compra que o redator lê para um documento, ou o motivo de não haver.
5- mostradas: as compras que estavam na tela quando ele escolheu, relidas pela chave, para o Trocar não buscar de novo.
6- preparar e 7- cartoes: a mesma busca de `candidatas` partida em pedaços que correm ao mesmo tempo que outra coisa (24/12/2026). A tela pede `preparar`
   enquanto o vetor do pedido é calculado, depois `candidatas` com o preparo e sem o cartão, e pede `cartoes` enquanto o modelo escolhe. O resultado é o
   mesmo de `candidatas` sozinha.

As três regras da Decisão 141, na conta de `_vigente`:
- A escolha vale para a compra inteira (vale_para = compra). A mais nova vale.
- O sistema só pergunta de novo quando a escolhida não tem o documento da vez. A resposta a essa pergunta vale só para esse documento
  (vale_para = documento), e a compra escolhida continua valendo para os outros.
- Na etapa do edital, a escolhida de uma forma que não serve para a da compra nova conta como sem o documento (Decisão 143).
- A compra sem o documento pode ser escolhida. O aviso é da tela, e `modelo` diz tem_o_documento falso.
"""
from __future__ import annotations

import functools
import json
import re
import sys
import unicodedata
from difflib import SequenceMatcher
from typing import Any

import psycopg

from contato import acesso_do_piloto, base_de_leitura, compra_em_andamento, db, etapas_da_compra, formas_do_documento, juiz_da_base_de_leitura as juiz, nomes_da_coisa, palavra_certa, palavra_pela_metade, parte_que_vale, plano_pdf, respostas_guardadas
from contato.compras_na_memoria import ComprasNaMemoria
from contato.cpf_no_texto import FOLGA, cpf_mal_lido_com_bolinhas, sem_cpf
from contato.partes_do_documento_da_compra import EDITAL, ESTUDO_TECNICO, SEGURA, TERMO_DE_REFERENCIA
from contato.porta_do_cpf import corta_sem_cpf, para_o_log

TIPOS = (ESTUDO_TECNICO, TERMO_DE_REFERENCIA, EDITAL)
CONTAGEM, OUTRO_ORGAO, SEM_MODELO = "contagem", "outro_orgao", "sem_modelo"
PASSO_DO_TERMO, PASSO_DO_EDITAL = 4, 6    # o estudo é o passo 3, o termo o 5 e o edital o 8: a etapa do meio olha para o próximo documento
TAMANHO_DO_COMECO = 1200                  # caracteres do começo do documento na compra aberta
TAMANHO_DO_TEXTO = (3, 2000)
MAXIMO_DE_MOSTRADAS = 6
MOSTRADAS_PELA_METADE, PALAVRAS_PELA_METADE = 3, 5
CANDIDATAS_DA_PAGINA = 20                 # Decisão 188 (23/12/2026: "Decisão 188, sim."). Com 10, a certa de 2 dos 25 pedidos reais nem chegava ao modelo
CANDIDATAS_DAS_DUAS_PROCURAS = 2 * CANDIDATAS_DA_PAGINA      # as mais perto do pedido e as que têm o nome da coisa (base_de_leitura.candidatas_de_contagem)
OBJETO_IGUAL = 0.98                       # a mesma compra republicada muda uma letra ou um espaço do objeto, nunca mais que isso na base de 23/12/2026
SECRETARIA_NAO_INFORMADA = "Secretaria não informada no portal"
# o que o portal traz no lugar da secretaria, já normalizado: o vazio, "Unidade Única" ou o nome da prefeitura inteira. O nome tem de ser só isso
UNIDADE_SEM_SECRETARIA = re.compile(r"(unidade unica|(prefeitura( municipal)?|municipio)( de contagem)?( mg)?)?")


class EntradaInvalida(ValueError):
    """A entrada não segue o formato, ou o processo está fora do alcance do usuário."""


class EscolhaFechada(ValueError):
    """A compra já passou do ponto em que este modelo podia mudar, ou a escolha é de outro setor."""


def _tipo(tipo: Any) -> str:
    if tipo not in TIPOS:
        raise EntradaInvalida(f"tipo tem de ser um de {list(TIPOS)}")
    return tipo


def _texto(nome: str, valor: Any, minimo: int, maximo: int) -> str:
    if not isinstance(valor, str) or not minimo <= len(valor.strip()) <= maximo:
        raise EntradaInvalida(f"{nome} tem de ser um texto de {minimo} a {maximo} caracteres")
    return valor.strip()


def _forma(forma: Any) -> str | None:
    if forma is not None and forma not in formas_do_documento.GRUPOS:
        raise EntradaInvalida(f"forma tem de ser um de {list(formas_do_documento.GRUPOS)}")
    return forma


def _tipo_da_etapa(passo: int) -> str:
    return ESTUDO_TECNICO if passo < PASSO_DO_TERMO else TERMO_DE_REFERENCIA if passo < PASSO_DO_EDITAL else EDITAL


def _documentos(con: db.Conexao, chaves: list[str]) -> dict[str, dict[str, int]]:
    """{chave da compra: {tipo: páginas}} das partes vigentes e separadas com segurança, as únicas que o redator lê."""
    saida: dict[str, dict[str, int]] = {}
    for l in con.execute(
            "SELECT chave_compra, tipo, max(pagina_final - pagina_inicial + 1) AS paginas FROM parte_do_documento_da_compra "
            "WHERE chave_compra = ANY(%s) AND vigente AND separacao = %s AND tipo = ANY(%s) GROUP BY chave_compra, tipo",
            (chaves, SEGURA, list(TIPOS))).fetchall():
        saida.setdefault(l["chave_compra"], {})[l["tipo"]] = l["paginas"]
    return saida


def _vigente(v: db.Conexao, processo_id: int, tipo: str) -> dict[str, Any] | None:
    """A escolha que responde por este documento: a mais nova entre as da compra inteira e as que valem só para ele."""
    linha = v.execute(
        "SELECT id, tipo, vale_para, origem, chave_compra, linhas_da_mesma_compra, objeto, orgao, texto_buscado, escolhida_em FROM escolha_da_compra_parecida "
        "WHERE processo_id = %s AND (vale_para = 'compra' OR tipo = %s) ORDER BY id DESC LIMIT 1", (processo_id, tipo)).fetchone()
    return {**linha, "objeto": sem_cpf(linha["objeto"])} if linha else None


def _estado(con: db.Conexao, vigente: dict[str, Any] | None, tipo: str, forma: str | None = None) -> dict[str, Any]:
    """O que vale para o documento: escolhida, sem_modelo ou perguntar (com o motivo)."""
    if vigente is None:
        return {"situacao": "perguntar", "motivo": "sem_escolha", "escolha": None, "tem_o_documento": False}
    if vigente["origem"] == SEM_MODELO:
        return {"situacao": "sem_modelo", "motivo": None, "escolha": vigente, "tem_o_documento": False}
    a_forma_recusa = False
    if vigente["origem"] == OUTRO_ORGAO:
        tem = True   # edital_de_fora.texto busca qualquer um dos três no portal, e só na hora se sabe se o órgão publicou
    else:
        tem = any(tipo in d for d in _documentos(con, vigente["linhas_da_mesma_compra"]).values())
        compra = con.execute("SELECT objeto, modalidade_nome FROM compra_publicada_do_orgao WHERE chave_origem = %s", (vigente["chave_compra"],)).fetchone()
        if compra is not None:
            # a cópia da escolha tem até 400 caracteres. A tela e o redator leem o objeto inteiro da base
            vigente = {**vigente, "objeto": sem_cpf(compra["objeto"])}
            if tem and forma is not None and vigente["tipo"] != tipo:
                tem = formas_do_documento.serve(tipo, forma, compra["modalidade_nome"])
                a_forma_recusa = not tem
    # quem escolheu com este mesmo documento na tela já viu o aviso de que ele falta: não se pergunta outra vez
    if tem or vigente["tipo"] == tipo:
        return {"situacao": "escolhida", "motivo": None, "escolha": vigente, "tem_o_documento": tem}
    return {"situacao": "perguntar", "motivo": "falta_o_documento", "escolha": vigente, "tem_o_documento": False, "a_forma_recusa": a_forma_recusa}


@functools.lru_cache(maxsize=16384)
def _objeto_corrido(texto: str | None) -> str:
    """As letras e os algarismos do objeto, sem a etiqueta do portal, acento, caixa, espaço nem pontuação."""
    limpo = base_de_leitura._ETIQUETA_DO_OBJETO.sub("", texto or "")
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", limpo) if not unicodedata.combining(c))
    return "".join(re.findall(r"[a-z0-9]", sem_acento.lower()))


@functools.lru_cache(maxsize=16384)
def _mesmo_objeto(x: str, y: str) -> bool:
    """Os dois objetos corridos têm OBJETO_IGUAL das letras iguais e os mesmos algarismos, na mesma ordem."""
    return bool(x) and re.findall(r"\d", x) == re.findall(r"\d", y) and (x == y or SequenceMatcher(None, x, y, autojunk=False).ratio() >= OBJETO_IGUAL)


def _ano_do_processo(processo: str | None) -> str | None:
    achado = re.search(r"/\s*(\d{4})\s*$", processo or "")
    return achado[1] if achado else None


def mesma_compra(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """A mesma compra publicada duas vezes no portal: mesmo órgão, mesmo número de processo e de compra (sem zero à esquerda nem sufixo), mesma
    modalidade, mesmo registro de preços e mesmo objeto. O ano da compra não entra, porque a republicação de janeiro sai com o ano novo, e o
    ano escrito no processo só separa quando os dois o trazem. O objeto é o mesmo com OBJETO_IGUAL das letras iguais e os mesmos algarismos, na mesma
    ordem (o lote 1 e o lote 2 são compras diferentes). Sem processo ou sem número não se junta nada."""
    numero = base_de_leitura._numero_sem_enfeite
    for campo in ("processo", "numero_da_compra"):
        if not numero(a[campo]) or numero(a[campo]) != numero(b[campo]):
            return False
    if any(a[k] != b[k] for k in ("cnpj_orgao", "modalidade_nome", "registro_preco")):
        return False
    anos = {_ano_do_processo(a["processo"]), _ano_do_processo(b["processo"])} - {None}
    return len(anos) < 2 and _mesmo_objeto(_objeto_corrido(a["objeto"]), _objeto_corrido(b["objeto"]))


def _linhas_que_cabem(itens: list[str]) -> int:
    """Quantas linhas do pedido cabem inteiras no texto que a procura lê. A página avisa quando são menos do que o pedido tem. A linha que não cabe fica toda de fora: meia linha
    mudaria a procura sem a pessoa saber, e podia terminar no meio de um CPF."""
    return next((n for n in range(len(itens), 0, -1) if len("; ".join(itens[:n])) <= TAMANHO_DO_TEXTO[1]), 0)


def pedido(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str | None = None, forma: str | None = None) -> dict[str, Any]:
    """O pedido do processo, com a regra de acesso por linha: o processo de outra secretaria responde como o que não existe."""
    if tipo is not None:
        _tipo(tipo)
    _forma(forma)
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        p = v.execute(f"SELECT p.id, p.referencia, p.titulo, s.slug AS secretaria, e.nome AS etapa_nome, e.passo FROM {acesso_do_piloto.TABELAS_DO_PROCESSO} "
                      "WHERE p.id = %s", (processo_id,)).fetchone()
        if p is None:
            return {"achou": False}
        itens = [" ".join(l["texto"].split()) for l in v.execute("SELECT texto FROM item_do_pedido WHERE processo_id = %s ORDER BY id", (processo_id,)).fetchall()]
        da_vez = tipo or _tipo_da_etapa(p["passo"])
        vigente = _vigente(v, processo_id, da_vez)
    lidas = _linhas_que_cabem(itens)
    return {"achou": True, "processo": {k: p[k] for k in ("id", "referencia", "titulo", "etapa_nome", "secretaria")}, "tipo": da_vez,
            "texto": ("; ".join(itens[:lidas]) or p["titulo"])[:TAMANHO_DO_TEXTO[1]], "linhas": len(itens), "linhas_lidas": lidas, "estado": _estado(con, vigente, da_vez, forma)}


def _cadastro_de_secretarias(con: db.Conexao, prefeitura_id: int) -> list[dict[str, Any]]:
    """Todas as secretarias da prefeitura. A regra de acesso por linha não devolve nenhuma sem dizer quem lê, e ao servidor de secretaria só
    devolve a dele. Por isso a leitura se diz da carga (migração 0008), e só dentro desta transação, que não escreve."""
    con.execute("BEGIN READ ONLY")
    try:
        con.execute("SELECT set_config('app.papel', 'carga', true)")
        return [{"slug": l["slug"], "nome": l["nome"], "apelidos": json.loads(l["apelidos"] or "[]")}
                for l in con.execute("SELECT slug, nome, apelidos FROM secretaria WHERE prefeitura_id = %s", (prefeitura_id,)).fetchall()]
    finally:
        con.execute("ROLLBACK")


def _nome_da_secretaria(unidade: str | None, dona: dict[str, Any] | None) -> str:
    """O nome do cadastro, a unidade como o portal a escreveu, ou o aviso de que o portal não diz a secretaria."""
    if dona:
        return dona["nome"]
    return SECRETARIA_NAO_INFORMADA if UNIDADE_SEM_SECRETARIA.fullmatch(plano_pdf.normalizar(unidade)) else unidade


def _quem_pede(con: db.Conexao, usuario_id: int) -> acesso_do_piloto.Usuario:
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if usuario is None:
        raise EntradaInvalida("usuario fora do cadastro")
    return usuario


def _nomes(nomes: Any) -> list[str] | None:
    if nomes is not None and (not isinstance(nomes, list) or len(nomes) > nomes_da_coisa.NOMES_NO_MAXIMO
                              or not all(isinstance(n, str) and 0 < len(n) <= nomes_da_coisa.TAMANHO_DO_NOME for n in nomes)):
        raise EntradaInvalida("nomes tem de ser a lista dos nomes da coisa que o modelo disse")
    return nomes


def preparar(con: db.Conexao, usuario_id: int, *, objeto: str, guardada: ComprasNaMemoria, tipo: str | None = None, forma: str | None = None, nomes: Any = None) -> dict[str, Any]:
    """A parte de `candidatas` que não depende do vetor do pedido. A resposta volta inteira no campo `preparo` de `candidatas`. Com o `tipo` do documento, ela traz também as compras que têm o nome da
    coisa, para a mesma `forma` e os mesmos `nomes` que vão em `candidatas`. Sem `nomes`, são só as do que a pessoa digitou."""
    objeto = _texto("objeto", objeto, *TAMANHO_DO_TEXTO)
    if tipo is not None:
        _tipo(tipo)
    _forma(forma)
    _nomes(nomes)
    _quem_pede(con, usuario_id)
    return base_de_leitura.preparar_candidatas(con, objeto, guardada, nomes=nomes, serve=None if tipo is None else lambda modalidade: formas_do_documento.serve(tipo, forma, modalidade))


def corrigir(con: db.Conexao, usuario_id: int, *, objeto: str) -> dict[str, Any]:
    """O pedido com a palavra errada trocada pela que existe (contato/palavra_certa.py), antes de o vetor, o modelo e a busca lerem o texto."""
    _quem_pede(con, usuario_id)
    return palavra_certa.corrigir(con, _texto("objeto", objeto, *TAMANHO_DO_TEXTO))


def pela_metade(con: db.Conexao, usuario_id: int, *, tipo: str, objeto: str, secretaria: str | None = None) -> dict[str, Any]:
    """As compras de quem digitou a palavra pela metade, pela regra e sem o modelo (contato/palavra_pela_metade.py): primeiro as da palavra que mais perto a completa. Sai vazia
    quando a palavra está inteira. Saída: {"palavras": as que a completam, "candidatas": até MOSTRADAS_PELA_METADE, com o cartão}."""
    _quem_pede(con, usuario_id)
    metade = palavra_pela_metade.ler(con, _texto("objeto", objeto, *TAMANHO_DO_TEXTO))
    palavras, achadas = metade.palavras()[:PALAVRAS_PELA_METADE] if metade else [], {}
    for palavra in palavras:
        if len(achadas) < MOSTRADAS_PELA_METADE:
            for c in candidatas(con, usuario_id, tipo=tipo, objeto=palavra, secretaria=secretaria, so_o_digitado=True)["candidatas"]:
                if c.get("bate_por", nomes_da_coisa.PALAVRA) == nomes_da_coisa.PALAVRA:
                    achadas.setdefault(c["chave_compra"], c)
    return {"palavras": palavras, "candidatas": list(achadas.values())[:MOSTRADAS_PELA_METADE]}


def _quem_tem_o_nome(quem_tem: Any) -> bool:
    return isinstance(quem_tem, dict) and all(isinstance(x, list) and len(x) == 3 and x[0] in nomes_da_coisa.ORDEM and isinstance(x[1], bool) and (x[2] is None or isinstance(x[2], str))
                                              for x in quem_tem.values())


def _preparo(preparo: Any) -> dict[str, Any] | None:
    if preparo is not None and (not isinstance(preparo, dict) or set(preparo) not in ({"versao", "palavras"}, {"versao", "palavras", "nomes", "quem_tem"}) or not isinstance(preparo["versao"], str)
                                or not isinstance(preparo["palavras"], dict)
                                or not all(isinstance(n, (int, float)) and not isinstance(n, bool) and 0 <= n <= 1.000001 for n in preparo["palavras"].values())
                                or not _quem_tem_o_nome(preparo.get("quem_tem", {}))):
        raise EntradaInvalida("preparo tem de ser a resposta de compras_para_escolher.preparar")
    return preparo


def candidatas(con: db.Conexao, usuario_id: int, *, tipo: str, objeto: str, vetor_do_pedido: str | None = None,
               secretaria: str | None = None, forma: str | None = None, preparo: dict[str, Any] | None = None, com_o_cartao: bool = True,
               guardada: ComprasNaMemoria | None = None, pergunta: str | None = None, nomes: Any = None, so_o_digitado: bool = False,
               nenhuma_digitada: bool = False, letras: int | None = None) -> dict[str, Any]:
    """As candidatas do juiz, na ordem da busca, com os dados do cartão e da compra aberta. `forma` é a da compra nova: as que não servem
    para ela saem antes de a lista ser montada. `secretaria` é o slug de quem pede: cada compra
    volta com o nome da secretaria dela pelo cadastro (ou a unidade, como o portal escreveu, ou
    SECRETARIA_NAO_INFORMADA quando ele não a diz) e se é a mesma (Decisões 145 e 183). Sem `com_o_cartao` volta só o que o modelo lê.
    São as mais perto do pedido e, depois delas, as que têm um nome da coisa (contato/nomes_da_coisa.py): o que a pessoa digitou e os `nomes` que o modelo já disse. `so_o_digitado` deixa de fora as dos
    outros nomes, enquanto o modelo não os disse, e `nenhuma_digitada` diz que a procura do que ela digitou já voltou vazia. `letras` é o tamanho que a lista da busca curta pode ter: a página manda o
    que sobra do teto de gasto da busca, e o texto de cada compra encolhe até caber (base_de_leitura._as_que_o_modelo_le).
    Com `pergunta`, o resumo da pergunta que a tela vai fazer, volta também o que o modelo já respondeu sobre esta lista: a que aponta a mais próxima em "chave_da_resposta", "resposta_guardada" (ou None) e
    "com_outra_pessoa", e a que diz todas as iguais em "das_iguais", com "chave", "guardada" e "com_outra_pessoa"."""
    _tipo(tipo)
    _forma(forma)
    objeto = _texto("objeto", objeto, *TAMANHO_DO_TEXTO)
    if not isinstance(com_o_cartao, bool):
        raise EntradaInvalida("com_o_cartao tem de ser verdadeiro ou falso")
    if not isinstance(so_o_digitado, bool) or not isinstance(nenhuma_digitada, bool) or (so_o_digitado and (nomes is not None or nenhuma_digitada)):
        raise EntradaInvalida("so_o_digitado e nenhuma_digitada têm de ser verdadeiro ou falso, e so_o_digitado vem sozinho")
    if letras is not None and (isinstance(letras, bool) or not isinstance(letras, int) or letras < 0):
        raise EntradaInvalida("letras tem de ser um número inteiro, de zero para cima")
    _nomes(nomes)
    usuario = _quem_pede(con, usuario_id)
    lista = base_de_leitura.candidatas_de_contagem(con, objeto, vetor_do_pedido, quantas=CANDIDATAS_DA_PAGINA, guardada=guardada, preparo=_preparo(preparo), nomes=None if so_o_digitado else nomes or [], nenhuma_digitada=nenhuma_digitada,
                                                   serve=lambda modalidade: formas_do_documento.serve(tipo, forma, modalidade), para_o_modelo=pergunta is not None, letras=letras)
    resposta: dict[str, Any] = {}
    if pergunta is not None:
        if not isinstance(pergunta, str) or not respostas_guardadas.CHAVE.fullmatch(pergunta):
            raise EntradaInvalida("pergunta tem de ser o resumo da pergunta que a tela faz ao modelo")
        chaves = {"compra_parecida": respostas_guardadas.chave_da_pergunta("compra_parecida", objeto, [[c["chave_compra"], c["objeto"]] for c in lista], versao=pergunta),
                  "iguais_de_contagem": juiz.chave_das_iguais(objeto, lista)}
        ditas: dict[str, tuple[dict[str, dict], list[str]]] = {}
        try:
            with con.transaction():      # a falha daqui desfaz só isto, e a lista sai: sem a resposta guardada, a tela pergunta ao modelo
                for assunto, chave in chaves.items() if lista else ():            # sem compra não há escolha, e ninguém soltaria a vez de a perguntar
                    ditas[assunto] = respostas_guardadas.ler_ou_pegar_a_vez(con, assunto, [chave], prefeitura=usuario.prefeitura_id)
        except psycopg.Error as erro:
            print(para_o_log(f"[compras-para-escolher] resposta guardada: {type(erro).__name__}: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
            ditas = {}
        guardada, com_outra = ({a: ditas.get(a, ({}, []))[n] for a in chaves} for n in (0, 1))
        resposta = {"chave_da_resposta": chaves["compra_parecida"], "resposta_guardada": guardada["compra_parecida"].get(chaves["compra_parecida"]), "com_outra_pessoa": bool(com_outra["compra_parecida"]),
                    "das_iguais": {"chave": chaves["iguais_de_contagem"], "guardada": guardada["iguais_de_contagem"].get(chaves["iguais_de_contagem"]), "com_outra_pessoa": bool(com_outra["iguais_de_contagem"])}}
    return {"tipo": tipo, "objeto": objeto, "candidatas": _com_o_cartao(con, usuario.prefeitura_id, lista, tipo, secretaria) if com_o_cartao else lista, **resposta}


def cartoes(con: db.Conexao, usuario_id: int, *, tipo: str, candidatas: Any, secretaria: str | None = None) -> dict[str, Any]:
    """O cartão e a compra aberta das candidatas que a operação `candidatas` devolveu sem eles, na mesma ordem."""
    _tipo(tipo)
    usuario = _quem_pede(con, usuario_id)
    if (not isinstance(candidatas, list) or len(candidatas) > CANDIDATAS_DAS_DUAS_PROCURAS
            or not all(isinstance(c, dict) and {"chave_compra", "objeto", "linhas_da_mesma_compra"} <= set(c) and isinstance(c["linhas_da_mesma_compra"], list)
                       and c["chave_compra"] in c["linhas_da_mesma_compra"] for c in candidatas)):
        raise EntradaInvalida("candidatas tem de ser a lista que compras_para_escolher.candidatas devolveu")
    try:
        return {"tipo": tipo, "candidatas": _com_o_cartao(con, usuario.prefeitura_id, candidatas, tipo, secretaria)}
    except KeyError:
        raise EntradaInvalida("uma das candidatas nao esta na base") from None


def _com_o_cartao(con: db.Conexao, prefeitura_id: int, lista: list[dict[str, Any]], tipo: str, secretaria: str | None) -> list[dict[str, Any]]:
    """As compras da lista com o que o cartão e a compra aberta mostram, na mesma ordem. Cada uma traz chave_compra, objeto e linhas_da_mesma_compra."""
    linhas = [k for c in lista for k in c["linhas_da_mesma_compra"]]
    ficha = {l["chave_origem"]: dict(l) for l in con.execute(
        "SELECT chave_origem, cnpj_orgao, objeto, orgao, unidade, numero_da_compra, ano_da_compra, processo, modalidade, modalidade_nome, registro_preco, "
        "amparo_legal, valor_estimado, valor_final, situacao, left(publicada_em, 10) AS publicada_em, link_do_portal "
        "FROM compra_publicada_do_orgao WHERE chave_origem = ANY(%s)", (linhas,)).fetchall()}
    documentos = _documentos(con, linhas)
    cadastro = _cadastro_de_secretarias(con, prefeitura_id)
    comeco = {l["chave_compra"]: cpf_mal_lido_com_bolinhas(l["comeco"])[:TAMANHO_DO_COMECO] for l in con.execute(
        "SELECT DISTINCT ON (chave_compra) chave_compra, left(ltrim(texto, E' \\n\\r\\t\\f'), %s) AS comeco FROM parte_do_documento_da_compra "
        "WHERE chave_compra = ANY(%s) AND vigente AND separacao = %s AND tipo = %s ORDER BY chave_compra, sequencial_documento, ordem",
        (TAMANHO_DO_COMECO + FOLGA, linhas, SEGURA, tipo)).fetchall()}
    saida = []
    for c in lista:      # a busca já juntou as publicações da mesma compra, com mesma_compra
        # o cartão é o da publicação que tem o documento da vez, e o da primeira na busca quando nenhuma tem
        com_documento = [k for k in c["linhas_da_mesma_compra"] if tipo in documentos.get(k, {})]
        if com_documento and c["chave_compra"] not in com_documento:
            c["chave_compra"] = com_documento[0]
        juntos: dict[str, int] = {}
        for k in c["linhas_da_mesma_compra"]:
            for t, paginas in documentos.get(k, {}).items():
                juntos[t] = max(paginas, juntos.get(t, 0))
        f = dict(ficha[c["chave_compra"]])
        f.pop("chave_origem")
        f["publicacoes"] = len(c["linhas_da_mesma_compra"])
        dona = plano_pdf.no_cadastro(f["unidade"], cadastro)
        f.update(secretaria=_nome_da_secretaria(f["unidade"], dona), mesma_secretaria=bool(dona and dona["slug"] == secretaria))
        saida.append({**c, "objeto_para_o_juiz": c["objeto"], **f, "objeto": sem_cpf(f["objeto"]), "documentos": juntos,
                      "comeco": comeco.get(c["chave_compra"])})
    return saida


def mostradas(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str, secretaria: str | None = None, forma: str | None = None) -> dict[str, Any]:
    """As compras de Contagem que estavam na tela quando o servidor fez a escolha que vale para este documento, na mesma ordem e com a sugerida de
    então, para o Trocar não buscar nem perguntar ao modelo de novo. Volta "compras" vazia quando não dá para repetir a mesma lista, e a página
    então busca: a escolha é de outro órgão ou sem modelo, uma compra saiu da base, duas viraram uma só, ou a forma da compra nova não aceita uma delas."""
    _tipo(tipo)
    _forma(forma)
    vazia: dict[str, Any] = {"tipo": tipo, "compras": [], "sugerida": None}
    usuario = _quem_pede(con, usuario_id)
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        vigente = _vigente(v, processo_id, tipo)      # a regra de acesso por linha: a escolha do processo de outra secretaria não aparece
        if vigente is None or vigente["origem"] != CONTAGEM:
            return vazia
        vista = v.execute("SELECT mostradas, sugerida FROM escolha_da_compra_parecida WHERE id = %s", (vigente["id"],)).fetchone()
    # as linhas do mesmo órgão com documento lido, porque a escolha guarda uma chave por compra mostrada, e a republicação é outra linha
    base = {l["chave_origem"]: dict(l) for l in con.execute(
        "SELECT chave_origem, cnpj_orgao, objeto, processo, numero_da_compra, ano_da_compra, modalidade_nome, registro_preco FROM compra_publicada_do_orgao "
        "WHERE cnpj_orgao IN (SELECT cnpj_orgao FROM compra_publicada_do_orgao WHERE chave_origem = ANY(%s)) "
        "AND chave_origem IN (SELECT chave_compra FROM parte_do_documento_da_compra WHERE vigente) ORDER BY chave_origem", (vista["mostradas"],)).fetchall()}
    if not all(k in base and formas_do_documento.serve(tipo, forma, base[k]["modalidade_nome"]) for k in vista["mostradas"]):
        return vazia
    igual = lambda a, b: base_de_leitura._mesma_compra(a) == base_de_leitura._mesma_compra(b) or mesma_compra(a, b)  # noqa: E731
    lista = [{"chave_compra": k, "objeto": sem_cpf(base[k]["objeto"] or ""),
              "linhas_da_mesma_compra": [k, *(o for o, linha in base.items() if o != k and igual(base[k], linha))]} for k in vista["mostradas"]]
    if any(not set(vista["mostradas"]).isdisjoint(c["linhas_da_mesma_compra"][1:]) for c in lista):
        return vazia
    compras = _com_o_cartao(con, usuario.prefeitura_id, lista, tipo, secretaria)
    # o cartão pode ser o de outra publicação da mesma compra, quando o documento da vez mudou
    sugerida = next((c["chave_compra"] for c in compras if vista["sugerida"] in c["linhas_da_mesma_compra"]), None)
    return {"tipo": tipo, "compras": compras, "sugerida": sugerida}


def escolher(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str, origem: str, mostradas: Any, texto_buscado: str,
             chave_compra: str | None = None, linhas: Any = None, objeto: str | None = None, orgao: str | None = None,
             sugerida: str | None = None, so_o_documento: bool = False) -> dict[str, Any]:
    """Grava a escolha em nome do usuário. A compra de Contagem tem de estar na base, e a escolhida tem de ser uma das mostradas."""
    _tipo(tipo)
    texto_buscado = _texto("texto_buscado", texto_buscado, 1, TAMANHO_DO_TEXTO[1])
    if origem not in (CONTAGEM, OUTRO_ORGAO, SEM_MODELO):
        raise EntradaInvalida("origem tem de ser contagem, outro_orgao ou sem_modelo")
    if not isinstance(so_o_documento, bool):
        raise EntradaInvalida("so_o_documento tem de ser verdadeiro ou falso")
    if not isinstance(mostradas, list) or len(mostradas) > MAXIMO_DE_MOSTRADAS or not all(isinstance(m, str) and m for m in mostradas):
        raise EntradaInvalida(f"mostradas tem de ser uma lista de ate {MAXIMO_DE_MOSTRADAS} chaves")
    if (origem == SEM_MODELO) != (chave_compra is None) or (chave_compra is not None and chave_compra not in mostradas):
        raise EntradaInvalida("a compra escolhida tem de ser uma das mostradas, e sem_modelo nao leva compra")
    if sugerida is not None and sugerida not in mostradas:
        raise EntradaInvalida("a sugerida tem de ser uma das mostradas")
    linhas = linhas if linhas is not None else [chave_compra] if chave_compra else []
    if not isinstance(linhas, list) or not all(isinstance(k, str) for k in linhas) or (chave_compra and chave_compra not in linhas):
        raise EntradaInvalida("linhas tem de ser a lista das chaves da compra escolhida")
    if origem == CONTAGEM:
        achadas = {l["chave_origem"]: l for l in con.execute(
            "SELECT chave_origem, objeto, orgao FROM compra_publicada_do_orgao WHERE chave_origem = ANY(%s)", (linhas,)).fetchall()}
        if set(achadas) != set(linhas):
            raise EntradaInvalida("a compra escolhida nao esta na base de Contagem")
        objeto, orgao = achadas[chave_compra]["objeto"], achadas[chave_compra]["orgao"]
    usuario = _quem_pede(con, usuario_id)
    try:
        cadastro = compra_em_andamento.do_cadastro(con, usuario_id, processo_id)
    except compra_em_andamento.CompraInvalida:
        raise EntradaInvalida("processo fora do alcance do usuario") from None
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)
        eu = {"id": usuario.id, "papel": usuario.papel}
        if not etapas_da_compra.pode_escolher_o_modelo(eu, compra, tipo):
            raise EscolhaFechada("o modelo deste documento nao muda mais nesta etapa da compra")
        so_o_documento = so_o_documento or etapas_da_compra.o_estudo_ja_saiu_da_mao(compra) or etapas_da_compra.SECRETARIA not in etapas_da_compra.faz_a_parte_de(eu, compra)      # o modelo em que o estudo foi escrito continua guardado como era
        novo = a.execute(
            "INSERT INTO escolha_da_compra_parecida (processo_id, usuario_id, tipo, vale_para, origem, chave_compra, linhas_da_mesma_compra, "
            "objeto, orgao, mostradas, sugerida, texto_buscado, escolhida_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (processo_id, usuario_id, tipo, "documento" if so_o_documento else "compra", origem, chave_compra, linhas,
             cpf_mal_lido_com_bolinhas(sem_cpf(objeto) or "")[:400] or None, corta_sem_cpf(orgao or "", 200) or None, mostradas, sugerida, texto_buscado, db.agora_iso())).fetchone()
    return {"id": novo["id"], "origem": origem, "chave_compra": chave_compra}


def modelo(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str, com_texto: bool = True, forma: str | None = None) -> dict[str, Any]:
    """O que o redator lê para escrever um documento do processo: só a compra escolhida. Situação: escolhida, sem_modelo ou perguntar (a tela
    pergunta antes de o redator escrever). Na de Contagem vêm as partes seguras do tipo, e `vale` diz qual o redator lê quando o órgão publicou o documento
    mais de uma vez (contato/parte_que_vale.py). Na de outro órgão vem a chave, e o texto sai pela operação edital_de_fora.texto da função
    carga-mapa-compras-edital-de-fora."""
    _tipo(tipo)
    if not isinstance(com_texto, bool):
        raise EntradaInvalida("com_texto tem de ser verdadeiro ou falso")
    _forma(forma)
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        if v.execute("SELECT 1 FROM processo WHERE id = %s", (processo_id,)).fetchone() is None:
            raise EntradaInvalida("processo fora do alcance do usuario")
        vigente = _vigente(v, processo_id, tipo)
    estado = _estado(con, vigente, tipo, forma)
    partes: list[dict[str, Any]] = []
    if estado["situacao"] == "escolhida" and vigente["origem"] == CONTAGEM and estado["tem_o_documento"]:
        # a republicação repete o documento: vale a primeira linha da compra que o tem, na ordem da busca
        todas = [dict(l) for l in con.execute(
            "SELECT chave_compra, sequencial_documento, ordem, titulo, pagina_inicial, pagina_final, CASE WHEN %s THEN texto END AS texto "
            "FROM parte_do_documento_da_compra WHERE chave_compra = ANY(%s) AND tipo = %s AND vigente AND separacao = %s "
            "ORDER BY array_position(%s::text[], chave_compra), sequencial_documento, ordem",
            (com_texto, vigente["linhas_da_mesma_compra"], tipo, SEGURA, vigente["linhas_da_mesma_compra"])).fetchall()]
        valem = parte_que_vale.as_que_valem(con, todas[0]["chave_compra"])
        partes = [{**p, "vale": (p["sequencial_documento"], p["ordem"]) in valem} for p in todas if p["chave_compra"] == todas[0]["chave_compra"]]
    return {"tipo": tipo, **estado, "partes": partes}
