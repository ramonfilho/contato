"""A classificação do contrato potencial: o que a leitura do objeto achou (migração 0021, 12/12/2026).

Entrada: uma lista de até 500 classificações, cada uma com fonte, chave_origem, produto, termo, classificacao,
em_duvida, classificada_por, versao_do_criterio, origem e, se houver, motivo. Na nuvem ela chega pela operação
classificacoes.gravar da função do banco (contato/lambdas/banco.py). A versão do critério tem de ser uma das versões
de contato/criterio_da_classificacao.py, e a origem diz de onde a resposta veio (migração 0022, 13/12/2026).
O que acontece:
1- a lista inteira é conferida antes da primeira gravação, e um item fora da regra recusa o pedido sem gravar nada.
2- cada item entra na tabela classificacao_do_contrato_potencial, numa transação só, com teto de 10 segundos por
   comando. O item que já existe (mesma publicação, mesmo produto e mesmo termo) é regravado, e é assim que a
   classificação final troca a anotação de dúvida (decisão 973 do registro do Escritório).
3- o item cuja publicação não está na tabela publicacao fica de fora e é contado em sem_publicacao.
A gravação não apaga linha e não toca em outra tabela. Enquanto em_duvida for 1, o órgão continua na lista alvo.
Saída: {"gravadas": n, "sem_publicacao": n}.

A carga da leitura grande (carregar_passada_grande, 13/12/2026). Entrada: o arquivo
contato/dados/classificacao_da_passada_grande_2026-12-12.jsonl, que vai dentro do pacote publicado, com as 7.609
respostas da leitura grande dos agentes de 12/12/2026 já fechadas: as 932 dúvidas relidas com o texto inteiro, as 430
dúvidas do curso sobre uma tarefa feita com IA resolvidas pela decisão 982 e as 72 que continuam em dúvida. Quem monta
o arquivo é analises/classificacao_passada_grande_2026-12-13/monta_carga.py.
O que acontece:
1- o arquivo inteiro é conferido antes da primeira gravação, pela mesma regra da operação classificacoes.gravar.
2- as linhas entram em lotes de 500, um lote por vez e uma transação por lote (decisão 984), com teto de 10 segundos
   por comando. A linha que já existe na tabela fica como está: a carga nunca regrava, para não desfazer a
   classificação final que uma pessoa ou a leitura diária gravou depois. Por isso rodar de novo não muda nada.
3- a linha cuja publicação não está na tabela publicacao fica de fora, é contada, e entra na rodada seguinte se a
   publicação chegar.
Na nuvem a carga roda pela operação carregar_classificacao da função da migração (contato/lambdas/migracao.py), que o
workflow da publicação chama depois da operação migrar. Ninguém a roda do Mac.
Saída: {"linhas_do_arquivo": n, "gravadas": n, "ja_estavam": n, "sem_publicacao": n, "em_duvida_no_arquivo": n,
"lotes": n, "versao_do_criterio": texto}.

A carga das respostas dos agentes (carregar_respostas_dos_agentes, 13/12/2026) é o que a operação carregar_classificacao
roda desde a leva grande de 13/12/2026. Entrada: o arquivo da leitura grande, que é obrigatório, e o arquivo
contato/dados/classificacao_da_leva_grande_2026-12-13.jsonl, que é opcional e traz os pares que a fila da leitura ainda
devolvia sem resposta, lidos por agentes na assinatura com o mesmo roteiro, o critério 2026-12-13 e as mesmas origens.
O que acontece:
1- todos os arquivos presentes são conferidos pela regra acima antes da primeira gravação. O arquivo opcional que
   ainda não está no pacote é pulado e sai em arquivos_ausentes, e a carga da leitura grande roda igual.
2- os arquivos são gravados na ordem, pela mesma gravação em lotes de 500 que nunca regrava. Por isso a resposta que
   uma pessoa gravou com o modelo forte (origem pessoa_com_modelo_forte) fica como está, e o par que aparece em dois
   arquivos fica com a resposta do primeiro.
Saída: as mesmas contagens da carga da leitura grande, somadas, mais "arquivos" (as contagens de cada arquivo lido,
pelo nome) e "arquivos_ausentes" (os nomes dos opcionais que não estão no pacote).

A leitura diária pelo modelo da nuvem (sem_resposta e gravar_do_modelo, 13/12/2026, decisões 986 e 987). Quem chama é a
função carga-mapa-leitura-do-modelo (carga_mapa/leitura_do_modelo.py), pela função do banco.
1- sem_resposta. Entrada: o cursor da página anterior e o limite (até 500). O que acontece: a consulta lê em
   contrato_potencial os pares de publicação e produto que o termo de busca achou e que ainda não têm linha na tabela
   da classificação com a versão vigente do critério. Entra o contrato e, com LE_A_COMPRA_EM_ANDAMENTO, a compra que
   não foi cancelada e ainda não encerrou. Saída: a página dos pares, cada um com o nome do produto, o termo, o órgão e
   os primeiros 400 caracteres do objeto (o corte que o texto do critério 2026-12-13 diz), o texto e a versão do
   critério, o cursor da página seguinte e, na primeira página, a conta de todos os pares sem resposta.
2- gravar_do_modelo. Entrada: a versão do critério que valia no pedido e até 500 respostas, cada uma com a categoria
   que o modelo disse (uma das seis, ou nula quando ele não decidiu), a dúvida e o motivo. O que acontece: a régua do
   critério traduz a categoria para a classificação da tabela, a resposta sem categoria entra como dúvida, e cada linha
   é gravada com a origem modelo_da_nuvem. O par que já tem resposta com a mesma versão fica como está, seja de quem
   for. Saída: {"gravadas": n, "em_duvida": n, "ja_tinham_resposta": n, "sem_publicacao": n, "versao_do_criterio": v}.
3- com_resposta (13/12/2026), a amostra do ensaio da leitura. Entrada: o limite (até AMOSTRA_MAXIMA). O que acontece: a
   consulta lê os pares que já têm resposta com a versão vigente do critério, na ordem do MD5 da chave, que espalha a
   amostra pelos produtos e é sempre a mesma para o mesmo banco. Só lê. Saída: o texto e a versão do critério, a conta
   de todos os pares com resposta, os pares no formato da fila (com o mesmo corte do objeto), cada um com a resposta
   que está no banco (no_banco), e a régua de cada produto da amostra (regua_por_produto: a classificação da tabela
   para cada uma das seis categorias), para quem chama comparar sem copiar a régua.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from contato import comparacao_entre_fontes, contrato_entre_fontes
from contato import config, criterio_da_classificacao, db
from contato.publicacao import PedidoInvalido

LIMITE_MAXIMO = 500
TETO_POR_COMANDO_MS = 10_000
MOTIVO_MAXIMO = 500
CLASSIFICACOES = ("produto_nosso", "modulo", "servico_de_pessoas", "fora")
OBRIGATORIOS = frozenset({"fonte", "chave_origem", "produto", "termo", "classificacao", "em_duvida",
                          "classificada_por", "versao_do_criterio", "origem"})
CAMPOS = OBRIGATORIOS | {"motivo"}
_FONTE = re.compile(r"^[a-z][a-z0-9_]*$")
_QUEM = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
_ORIGEM = re.compile(r"^[a-z][a-z0-9_]{0,59}$")

# A carga da leitura grande de 12/12/2026. A versão fica escrita aqui, e não em criterio_da_classificacao.VERSAO,
# para a carga continuar dizendo o texto que valia nela quando o critério ganhar versão nova.
ARQUIVO_DA_PASSADA_GRANDE = Path(__file__).resolve().parent / "dados" / "classificacao_da_passada_grande_2026-12-12.jsonl"
FONTE_DA_PASSADA_GRANDE = "pncp"
VERSAO_DA_PASSADA_GRANDE = "2026-12-13"
ORIGEM_DA_PASSADA_GRANDE = "passada_grande"                      # a resposta do agente da leitura grande, como ele deu
ORIGEM_DA_DECISAO_982 = "passada_grande_com_a_decisao_982"       # a dúvida do curso sobre tarefa feita com IA, resolvida pela frase dele
ORIGEM_DA_RELEITURA = "releitura_das_duvidas"                    # a dúvida relida com o texto inteiro do contrato
ORIGENS_DA_PASSADA_GRANDE = (ORIGEM_DA_PASSADA_GRANDE, ORIGEM_DA_DECISAO_982, ORIGEM_DA_RELEITURA)
LOTE_DA_CARGA = 500
# A leva grande de 13/12/2026: os pares que a fila da leitura ainda devolvia sem resposta, lidos por agentes na
# assinatura com o mesmo roteiro da leitura grande. O arquivo é opcional: enquanto ele não está no pacote, a carga
# grava só a leitura grande. Ele usa a fonte, a versão e as origens da leitura grande.
ARQUIVO_DA_LEVA_GRANDE = Path(__file__).resolve().parent / "dados" / "classificacao_da_leva_grande_2026-12-13.jsonl"
ARQUIVOS_OPCIONAIS_DA_CARGA = (ARQUIVO_DA_LEVA_GRANDE,)

_GRAVAR = (
    "INSERT INTO classificacao_do_contrato_potencial (fonte, chave_origem, produto, termo, classificacao, em_duvida, "
    "motivo, classificada_por, classificada_em, versao_do_criterio, origem) "
    "SELECT v.fonte, v.chave_origem, v.produto, v.termo, v.classificacao, v.em_duvida, v.motivo, v.classificada_por, "
    "v.classificada_em, v.versao_do_criterio, v.origem "
    "FROM (VALUES (%(fonte)s::text, %(chave_origem)s::text, %(produto)s::text, %(termo)s::text, "
    "%(classificacao)s::text, %(em_duvida)s::integer, %(motivo)s::text, %(classificada_por)s::text, %(agora)s::text, "
    "%(versao_do_criterio)s::text, %(origem)s::text)) "
    "AS v (fonte, chave_origem, produto, termo, classificacao, em_duvida, motivo, classificada_por, classificada_em, "
    "versao_do_criterio, origem) "
    "WHERE EXISTS (SELECT 1 FROM publicacao p WHERE p.fonte = v.fonte AND p.chave_origem = v.chave_origem) "
    "ON CONFLICT (fonte, chave_origem, produto, termo) DO UPDATE SET classificacao = EXCLUDED.classificacao, "
    "em_duvida = EXCLUDED.em_duvida, motivo = EXCLUDED.motivo, classificada_por = EXCLUDED.classificada_por, "
    "classificada_em = EXCLUDED.classificada_em, versao_do_criterio = EXCLUDED.versao_do_criterio, "
    "origem = EXCLUDED.origem"
)
_TEM_PUBLICACAO = ("EXISTS (SELECT 1 FROM publicacao p WHERE p.fonte = %(fonte)s::text "
                   "AND p.chave_origem = v.chave_origem)")
_CARREGAR = (
    "INSERT INTO classificacao_do_contrato_potencial (fonte, chave_origem, produto, termo, classificacao, em_duvida, "
    "motivo, classificada_por, classificada_em, versao_do_criterio, origem) "
    "SELECT %(fonte)s::text, v.chave_origem, v.produto, v.termo, v.classificacao, v.em_duvida, v.motivo, "
    "v.classificada_por, %(agora)s::text, %(versao)s::text, v.origem "
    "FROM unnest(%(chaves)s::text[], %(produtos)s::text[], %(termos)s::text[], %(classificacoes)s::text[], "
    "%(duvidas)s::integer[], %(motivos)s::text[], %(quem)s::text[], %(origens)s::text[]) "
    "AS v (chave_origem, produto, termo, classificacao, em_duvida, motivo, classificada_por, origem) "
    f"WHERE {_TEM_PUBLICACAO} ON CONFLICT (fonte, chave_origem, produto, termo) DO NOTHING"
)
_SEM_PUBLICACAO = (f"SELECT COUNT(*) FROM unnest(%(chaves)s::text[]) AS v (chave_origem) WHERE NOT {_TEM_PUBLICACAO}")
_JA_ESTAVAM = (
    "SELECT COUNT(*) FROM unnest(%(chaves)s::text[], %(produtos)s::text[], %(termos)s::text[]) "
    "AS v (chave_origem, produto, termo) JOIN classificacao_do_contrato_potencial c ON c.fonte = %(fonte)s::text "
    "AND c.chave_origem = v.chave_origem AND c.produto = v.produto AND c.termo = v.termo"
)


def _texto(item: dict, campo: str) -> str:
    valor = item.get(campo)
    if not isinstance(valor, str) or not valor.strip():
        raise PedidoInvalido(f"{campo} tem de ser um texto nao vazio")
    return valor


def _conferida(item: Any) -> dict:
    """O item no formato da tabela, ou PedidoInvalido com o motivo."""
    if not isinstance(item, dict):
        raise PedidoInvalido("cada classificacao tem de ser um objeto com os campos da tabela")
    faltam, sobram = OBRIGATORIOS - set(item), set(item) - CAMPOS
    if faltam or sobram:
        raise PedidoInvalido(f"campos que faltam: {sorted(faltam)}, campos que sobram: {sorted(sobram)}")
    fonte = _texto(item, "fonte")
    if not _FONTE.match(fonte):
        raise PedidoInvalido("fonte tem de ser como pncp: letras minusculas, numeros e sublinhado")
    produto = _texto(item, "produto")
    if not config.PADRAO_PRODUTO.match(produto):
        raise PedidoInvalido("produto tem de ser o identificador do catalogo, como ouvidoria")
    if item["classificacao"] not in CLASSIFICACOES:
        raise PedidoInvalido(f"classificacao tem de ser uma de {list(CLASSIFICACOES)}")
    if not isinstance(item["em_duvida"], bool):
        raise PedidoInvalido("em_duvida tem de ser true ou false")
    motivo = item.get("motivo")
    if motivo is not None and (not isinstance(motivo, str) or len(motivo) > MOTIVO_MAXIMO):
        raise PedidoInvalido(f"motivo tem de ser um texto de ate {MOTIVO_MAXIMO} caracteres, ou nulo")
    quem = _texto(item, "classificada_por")
    if not _QUEM.match(quem):
        raise PedidoInvalido("classificada_por tem de ser como agente-haiku: letras minusculas, numeros, - e _")
    versao = _texto(item, "versao_do_criterio")
    if versao not in criterio_da_classificacao.TEXTOS:
        raise PedidoInvalido(f"versao_do_criterio tem de ser uma de {sorted(criterio_da_classificacao.TEXTOS)}")
    origem = _texto(item, "origem")
    if not _ORIGEM.match(origem):
        raise PedidoInvalido("origem tem de ser como passada_grande: letras minusculas, numeros e sublinhado")
    return {"fonte": fonte, "chave_origem": _texto(item, "chave_origem"), "produto": produto,
            "termo": _texto(item, "termo"), "classificacao": item["classificacao"], "em_duvida": int(item["em_duvida"]),
            "motivo": motivo or None, "classificada_por": quem, "versao_do_criterio": versao, "origem": origem}


def gravar(con: db.Conexao, classificacoes: Any, *, agora: str | None = None) -> dict:
    """Grava as classificações numa transação, e a segunda classificação do mesmo item troca a primeira."""
    if not isinstance(classificacoes, list) or not 1 <= len(classificacoes) <= LIMITE_MAXIMO:
        raise PedidoInvalido(f"classificacoes tem de ser uma lista de 1 a {LIMITE_MAXIMO} itens")
    conferidas = [_conferida(item) for item in classificacoes]
    agora = agora or db.agora_iso()
    gravadas = 0
    with db.escrever(con):
        con.execute(f"SET LOCAL statement_timeout = {TETO_POR_COMANDO_MS}")
        for item in conferidas:
            gravadas += con.execute(_GRAVAR, {**item, "agora": agora}).rowcount
    return {"gravadas": gravadas, "sem_publicacao": len(conferidas) - gravadas}


def linhas_da_passada_grande(caminho: Path = ARQUIVO_DA_PASSADA_GRANDE) -> list[dict]:
    """As linhas do arquivo da carga, conferidas pela regra da gravação, ou PedidoInvalido na primeira fora da regra."""
    linhas, vistas = [], set()
    for numero, texto in enumerate(caminho.read_text(encoding="utf-8").splitlines(), start=1):
        if not texto.strip():
            continue
        lida = json.loads(texto)
        if lida.get("origem") not in ORIGENS_DA_PASSADA_GRANDE:
            raise PedidoInvalido(f"linha {numero}: origem tem de ser uma de {list(ORIGENS_DA_PASSADA_GRANDE)}")
        if lida.get("classificacao") != criterio_da_classificacao.classificacao_da_categoria(
                lida.get("produto"), lida.get("categoria")):
            raise PedidoInvalido(f"linha {numero}: a classificacao nao bate com a categoria pela regua do criterio")
        try:
            linha = _conferida({"fonte": FONTE_DA_PASSADA_GRANDE, "chave_origem": lida.get("chave_origem"),
                                "produto": lida.get("produto"), "termo": lida.get("termo"),
                                "classificacao": lida.get("classificacao"), "em_duvida": lida.get("em_duvida") == 1,
                                "motivo": lida.get("motivo"), "classificada_por": lida.get("classificada_por"),
                                "versao_do_criterio": VERSAO_DA_PASSADA_GRANDE, "origem": lida.get("origem")})
        except PedidoInvalido as erro:
            raise PedidoInvalido(f"linha {numero}: {erro}") from erro
        if lida.get("em_duvida") not in (0, 1):
            raise PedidoInvalido(f"linha {numero}: em_duvida tem de ser 0 ou 1")
        chave = (linha["chave_origem"], linha["produto"], linha["termo"])
        if chave in vistas:
            raise PedidoInvalido(f"linha {numero}: o mesmo contrato, produto e termo aparece duas vezes")
        vistas.add(chave)
        linhas.append(linha)
    if not linhas:
        raise PedidoInvalido("o arquivo da carga esta vazio")
    return linhas


def carregar_passada_grande(con: db.Conexao, *, caminho: Path = ARQUIVO_DA_PASSADA_GRANDE,
                            agora: str | None = None) -> dict:
    """Grava as respostas da leitura grande que ainda não estão na tabela, um lote por vez, sem regravar linha."""
    return _carregar(con, linhas_da_passada_grande(caminho), agora or db.agora_iso())


def _carregar(con: db.Conexao, linhas: list[dict], agora: str) -> dict:
    """Grava as linhas já conferidas, em lotes de 500 e uma transação por lote, e devolve as contagens."""
    gravadas = ja_estavam = sem_publicacao = lotes = 0
    for inicio in range(0, len(linhas), LOTE_DA_CARGA):
        lote = linhas[inicio:inicio + LOTE_DA_CARGA]
        valores = {"fonte": FONTE_DA_PASSADA_GRANDE, "agora": agora, "versao": VERSAO_DA_PASSADA_GRANDE,
                   "chaves": [linha["chave_origem"] for linha in lote], "produtos": [linha["produto"] for linha in lote],
                   "termos": [linha["termo"] for linha in lote],
                   "classificacoes": [linha["classificacao"] for linha in lote],
                   "duvidas": [linha["em_duvida"] for linha in lote], "motivos": [linha["motivo"] for linha in lote],
                   "quem": [linha["classificada_por"] for linha in lote], "origens": [linha["origem"] for linha in lote]}
        with db.escrever(con):
            con.execute(f"SET LOCAL statement_timeout = {TETO_POR_COMANDO_MS}")
            ja_estavam += int(con.execute(_JA_ESTAVAM, valores).fetchone()[0])
            sem_publicacao += int(con.execute(_SEM_PUBLICACAO, valores).fetchone()[0])
            gravadas += con.execute(_CARREGAR, valores).rowcount
        lotes += 1
    return {"linhas_do_arquivo": len(linhas), "gravadas": gravadas, "ja_estavam": ja_estavam,
            "sem_publicacao": sem_publicacao, "em_duvida_no_arquivo": sum(linha["em_duvida"] for linha in linhas),
            "lotes": lotes, "versao_do_criterio": VERSAO_DA_PASSADA_GRANDE}


def carregar_respostas_dos_agentes(con: db.Conexao, *, caminho: Path = ARQUIVO_DA_PASSADA_GRANDE,
                                   opcionais: tuple[Path, ...] = ARQUIVOS_OPCIONAIS_DA_CARGA,
                                   agora: str | None = None) -> dict:
    """Grava a leitura grande e, quando o arquivo está no pacote, a leva grande, sem regravar linha.

    Todos os arquivos presentes são conferidos antes da primeira gravação, e o opcional ausente é pulado."""
    presentes = [caminho, *(opcional for opcional in opcionais if opcional.exists())]
    conferidos = []
    for arquivo in presentes:
        try:
            conferidos.append((arquivo, linhas_da_passada_grande(arquivo)))
        except PedidoInvalido as erro:
            raise PedidoInvalido(f"{arquivo.name}: {erro}") from erro
    agora = agora or db.agora_iso()
    somadas = ("linhas_do_arquivo", "gravadas", "ja_estavam", "sem_publicacao", "em_duvida_no_arquivo", "lotes")
    saida: dict = {campo: 0 for campo in somadas}
    saida.update({"versao_do_criterio": VERSAO_DA_PASSADA_GRANDE, "arquivos": [],
                  "arquivos_ausentes": [opcional.name for opcional in opcionais if opcional not in presentes]})
    for arquivo, linhas in conferidos:
        resultado = _carregar(con, linhas, agora)
        for campo in somadas:
            saida[campo] += resultado[campo]
        saida["arquivos"].append({"arquivo": arquivo.name, **{campo: resultado[campo] for campo in somadas}})
    return saida


# ---------- a leitura diária pelo modelo da nuvem (13/12/2026) ----------

ORIGEM_DO_MODELO_DA_NUVEM = "modelo_da_nuvem"
# A origem da resposta que uma pessoa gravou com o modelo forte dela, ao resolver uma dúvida (o passo 5 do desenho de
# 13/12/2026). É a única definição: ORIGEM_DA_PESSOA, em contato/duvidas_da_classificacao.py, aponta para esta
# constante. A leitura do modelo da nuvem nunca relê nem regrava o par com essa origem, nem
# quando a versão do critério muda: a resposta da pessoa é a final.
ORIGEM_DA_PESSOA_COM_MODELO_FORTE = "pessoa_com_modelo_forte"
QUEM_E_O_MODELO_DA_NUVEM = "modelo-da-nuvem-haiku-4-5"
# O texto do critério 2026-12-13 diz ao modelo que o objeto vem com "só os primeiros 400 caracteres".
OBJETO_PARA_O_MODELO = 400
PAGINA_MAXIMA = 500
# A resposta que o modelo não decidiu (linha com erro ou fora do formato) entra como dúvida. A coluna classificacao é
# obrigatória e não tem valor para "sem palpite", então a linha leva "fora" e o motivo diz que o modelo não decidiu.
# Com em_duvida = 1 a lista alvo não lê o palpite.
CLASSIFICACAO_SEM_DECISAO = "fora"
MOTIVO_SEM_DECISAO = "o modelo da nuvem não decidiu"
CAMPOS_DA_RESPOSTA = frozenset({"fonte", "chave_origem", "produto", "termo", "categoria", "duvida", "motivo"})

# O que a leitura diária lê: o contrato e, com o parâmetro ligado, a compra em andamento (não cancelada e ainda aberta).
_ETAPA_A_LER = ("(p.etapa = 'contrato' OR (%(com_compra)s::boolean AND p.etapa = 'compra' AND p.cancelada = 0 "
                "AND p.encerra_em > %(agora)s::text "
                f"AND NOT {criterio_da_classificacao.SQL_MODALIDADE_FORA_DA_VENDA}))")
# O par sem resposta: nenhuma linha do mesmo termo com a versão vigente do critério, nem com resposta de pessoa em
# qualquer versão. A regra mora só aqui.
def _sem_resposta_na_versao(m: str) -> str:
    return ("NOT EXISTS (SELECT 1 FROM classificacao_do_contrato_potencial c WHERE "
            f"c.fonte = {m}.fonte AND c.chave_origem = {m}.chave_origem AND c.produto = {m}.produto "
            f"AND c.termo = {m}.termo AND (c.versao_do_criterio = %(versao)s::text "
            f"OR c.origem = '{ORIGEM_DA_PESSOA_COM_MODELO_FORTE}'))")


_SEM_RESPOSTA_NA_VERSAO = _sem_resposta_na_versao("m")
# O contrato repetido não vai ao modelo (15/12/2026). Palavras do Ramon, 15/12/2026, por volta das 11:05: "mas no
# caso, só os contratos que não são repetidos, né? Independente da fonte, se o contrato é repetido, não justifica
# re-classificar ele." Repetido é o contrato que a comparação entre fontes ligou a uma cópia de outra fonte
# (contato/contrato_entre_fontes.py), quando a cópia tem a marca do mesmo produto. Das cópias sem resposta vai ao
# modelo só a de menor chave (fonte e chave_origem), e a que já tem resposta dispensa a leitura das outras. Quem herda
# a classificação é a conferência do vencimento (contato/situacao.py, _HERDADA). Nenhuma fonte aparece pelo nome.
_REPETIDO = (
    f"(p.etapa = 'contrato' AND EXISTS (SELECT 1 FROM ({contrato_entre_fontes.ligadas_a('m')}) k "
    "JOIN publicacao pk ON pk.fonte = k.fonte AND pk.chave_origem = k.chave_origem AND pk.etapa = 'contrato' "
    "JOIN contrato_potencial mk ON mk.fonte = k.fonte AND mk.chave_origem = k.chave_origem AND mk.produto = m.produto "
    f"WHERE (k.fonte, k.chave_origem) < (m.fonte, m.chave_origem) OR NOT {_sem_resposta_na_versao('mk')}))")
# A comparação vem antes da classificação: o contrato de uma fonte que se compara com outra espera o resultado DELE
# antes de ir ao modelo. Quem diz que a fonte se compara é a lista de pares da peça única
# (contato/comparacao_entre_fontes.py, PARES), que entra aqui como dois parâmetros alinhados, e não a tabela da
# comparação. Até 15/12/2026 a regra olhava se existia alguma linha da fonte na tabela, e a fonte nova, antes da
# primeira comparação, mandava todos os suspeitos dela direto ao modelo. O contrato espera enquanto faltar o resultado
# dele em algum par da fonte dele, então a fonte procurada em duas outras só solta o contrato depois das duas buscas.
# A fonte que não está na lista como fonte comparada (hoje o Portal, que é o lado procurado) segue como antes.
_ESPERA_A_COMPARACAO = (
    "(p.etapa = 'contrato' AND EXISTS (SELECT 1 FROM unnest(%(fontes_comparadas)s::text[], "
    "%(fontes_procuradas)s::text[]) AS par(fonte, outra_fonte) WHERE par.fonte = m.fonte "
    f"AND NOT EXISTS (SELECT 1 FROM {contrato_entre_fontes.TABELA} v WHERE v.fonte = m.fonte "
    "AND v.chave_origem = m.chave_origem AND v.outra_fonte = par.outra_fonte)))")
# O contrato que a comparação não consegue julgar. São dois casos, e a escolha de cada um mora só nas duas constantes
# abaixo. True manda ler como contrato que não é repetido, e False segura o contrato fora da fila, sem gasto. Trocar o
# valor não pede migração nem apaga nada.
# 1- O órgão sem CNPJ em contrato que também veio sem a cidade, sem o fornecedor ou sem a data de assinatura, que são os
#    campos da busca sem CNPJ (contato/comparacao_entre_fontes.py, casar_sem_cnpj). Ele não é procurado na outra fonte.
#    Vai ao modelo, por decisão de 15/12/2026 às 11:17 ("3.7- se for esse o custo, pode lançar.", sobre os 280 contratos
#    de órgão sem CNPJ do primeiro tribunal, uns US$ 0,55). O que foi procurado e não achado vai como nao_tem.
# 2- O contrato sem data de assinatura, que a comparação grava como não achado sem ter procurado. Ainda sem decisão e
#    sem contagem, e por isso fica fora da fila.
O_ORGAO_SEM_CNPJ_VAI_AO_MODELO = True
O_CONTRATO_SEM_DATA_DE_ASSINATURA_VAI_AO_MODELO = False
_DO_ORGAO_SEM_CNPJ = (
    f"EXISTS (SELECT 1 FROM {contrato_entre_fontes.TABELA} v WHERE v.fonte = m.fonte "
    f"AND v.chave_origem = m.chave_origem AND v.resultado = '{contrato_entre_fontes.ORGAO_SEM_CNPJ}')")
_SEM_DATA_DE_ASSINATURA = (
    f"((p.assinada_em IS NULL OR p.assinada_em::text = '') AND EXISTS (SELECT 1 FROM {contrato_entre_fontes.TABELA} v "
    f"WHERE v.fonte = m.fonte AND v.chave_origem = m.chave_origem AND v.resultado = '{contrato_entre_fontes.NAO_TEM}'))")
_SEGURO_SEM_JULGAR = (
    f"(p.etapa = 'contrato' AND ((NOT %(orgao_sem_cnpj_vai)s::boolean AND {_DO_ORGAO_SEM_CNPJ}) "
    f"OR (NOT %(sem_data_vai)s::boolean AND {_SEM_DATA_DE_ASSINATURA})))")
_VAI_AO_MODELO = f"(NOT {_REPETIDO} AND NOT {_ESPERA_A_COMPARACAO} AND NOT {_SEGURO_SEM_JULGAR})"
_SEM_RESPOSTA = ("FROM contrato_potencial m JOIN publicacao p ON p.fonte = m.fonte AND p.chave_origem = m.chave_origem "
                 f"WHERE {_ETAPA_A_LER} AND {_SEM_RESPOSTA_NA_VERSAO}")
_DE_ONDE = f"{_SEM_RESPOSTA} AND {_VAI_AO_MODELO}"
_PARES_SEM_RESPOSTA = (
    "SELECT m.fonte, m.chave_origem, m.produto, m.termo, p.etapa, p.orgao, "
    f"LEFT(p.objeto, %(corte)s::integer) AS objeto {_DE_ONDE} "
    "AND (m.fonte, m.chave_origem, m.produto) > (%(fonte)s::text, %(chave)s::text, %(produto)s::text) "
    "ORDER BY m.fonte, m.chave_origem, m.produto LIMIT %(limite)s::integer")
# A conta da primeira página: o que vai ao modelo e o que ficou fora da fila, por motivo, na mesma passada.
_CONTA_SEM_RESPOSTA = (
    f"SELECT COUNT(*) FILTER (WHERE {_VAI_AO_MODELO}) AS pares, "
    f"COUNT(DISTINCT (m.fonte, m.chave_origem)) FILTER (WHERE {_VAI_AO_MODELO}) AS publicacoes, "
    f"COUNT(*) FILTER (WHERE {_REPETIDO}) AS repetidos, "
    f"COUNT(*) FILTER (WHERE NOT {_REPETIDO} AND {_ESPERA_A_COMPARACAO}) AS esperam_a_comparacao, "
    f"COUNT(*) FILTER (WHERE NOT {_REPETIDO} AND NOT {_ESPERA_A_COMPARACAO} AND {_SEGURO_SEM_JULGAR}) "
    f"AS a_comparacao_nao_julga {_SEM_RESPOSTA}")
# A gravação do modelo nunca regrava a linha que já tem a mesma versão do critério, nem a linha com resposta de
# pessoa, em qualquer versão. A segunda trava vale mesmo se a fila mandar o par por engano.
_GRAVAR_DO_MODELO = (_GRAVAR + " WHERE classificacao_do_contrato_potencial.versao_do_criterio "
                     "<> EXCLUDED.versao_do_criterio AND classificacao_do_contrato_potencial.origem "
                     f"IS DISTINCT FROM '{ORIGEM_DA_PESSOA_COM_MODELO_FORTE}'")
_PUBLICACAO_EXISTE = "SELECT 1 FROM publicacao WHERE fonte = %(fonte)s::text AND chave_origem = %(chave_origem)s::text"


def sem_resposta(con: db.Conexao, *, depois_de: Any = None, limite: Any = None, agora: str | None = None,
                 com_compra: bool | None = None, orgao_sem_cnpj_vai: bool | None = None,
                 sem_data_de_assinatura_vai: bool | None = None) -> dict:
    """Uma página dos pares que o termo achou e que ainda não têm resposta com a versão vigente do critério.

    O contrato repetido em outra fonte fica fora (vai só uma das cópias), o contrato de fonte que está na lista de
    pares da comparação espera o resultado dele em todos os pares da fonte, e o que a comparação não julga segue as constantes O_ORGAO_SEM_CNPJ_VAI_AO_MODELO e
    O_CONTRATO_SEM_DATA_DE_ASSINATURA_VAI_AO_MODELO. A primeira página diz em fora_da_fila quantos pares cada regra
    segurou.

    O par que uma pessoa já respondeu com o modelo forte nunca entra, com qualquer versão do critério."""
    limite = PAGINA_MAXIMA if limite is None else limite
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= PAGINA_MAXIMA:
        raise PedidoInvalido(f"limite tem de ser um numero de 1 a {PAGINA_MAXIMA}")
    if depois_de is None:
        cursor = ("", "", "")
    elif isinstance(depois_de, list) and len(depois_de) == 3 and all(isinstance(parte, str) for parte in depois_de):
        cursor = tuple(depois_de)
    else:
        raise PedidoInvalido("depois_de tem de ser a lista proxima da pagina anterior: fonte, chave_origem e produto")
    com_compra = criterio_da_classificacao.LE_A_COMPRA_EM_ANDAMENTO if com_compra is None else com_compra
    fontes_comparadas, fontes_procuradas = comparacao_entre_fontes.colunas_dos_pares()
    valores = {"com_compra": bool(com_compra), "agora": agora or db.agora_iso(),
               "fontes_comparadas": fontes_comparadas, "fontes_procuradas": fontes_procuradas,
               "versao": criterio_da_classificacao.VERSAO, "corte": OBJETO_PARA_O_MODELO, "fonte": cursor[0],
               "chave": cursor[1], "produto": cursor[2], "limite": limite,
               "orgao_sem_cnpj_vai": bool(O_ORGAO_SEM_CNPJ_VAI_AO_MODELO if orgao_sem_cnpj_vai is None
                                          else orgao_sem_cnpj_vai),
               "sem_data_vai": bool(O_CONTRATO_SEM_DATA_DE_ASSINATURA_VAI_AO_MODELO
                                    if sem_data_de_assinatura_vai is None else sem_data_de_assinatura_vai)}
    nomes = {ident: bloco["nome"] for ident, bloco in config.produtos(com_inativos=True).items()}
    with db.escrever(con):
        con.execute(f"SET LOCAL statement_timeout = {TETO_POR_COMANDO_MS}")
        linhas = con.execute(_PARES_SEM_RESPOSTA, valores).fetchall()
        conta = con.execute(_CONTA_SEM_RESPOSTA, valores).fetchone() if depois_de is None else None
    pares = [{"fonte": linha["fonte"], "chave_origem": linha["chave_origem"], "produto": linha["produto"],
              "nome_do_produto": nomes.get(linha["produto"], linha["produto"]), "termo": linha["termo"],
              "etapa": linha["etapa"], "orgao": linha["orgao"] or "", "objeto": linha["objeto"] or ""}
             for linha in linhas]
    saida: dict = {"versao_do_criterio": criterio_da_classificacao.VERSAO, "criterio": criterio_da_classificacao.TEXTO,
                   "le_a_compra_em_andamento": bool(com_compra), "pares": pares,
                   "proxima": ([pares[-1]["fonte"], pares[-1]["chave_origem"], pares[-1]["produto"]]
                               if len(pares) == limite else None)}
    if conta is not None:
        saida["sem_resposta"] = {"pares": int(conta["pares"]), "publicacoes": int(conta["publicacoes"])}
        saida["fora_da_fila"] = {motivo: int(conta[motivo])
                                 for motivo in ("repetidos", "esperam_a_comparacao", "a_comparacao_nao_julga")}
    return saida


AMOSTRA_MAXIMA = 100
_PARES_COM_RESPOSTA = (
    "SELECT c.fonte, c.chave_origem, c.produto, c.termo, c.classificacao, c.em_duvida, c.origem, c.classificada_por, "
    "p.etapa, p.orgao, LEFT(p.objeto, %(corte)s::integer) AS objeto FROM classificacao_do_contrato_potencial c "
    "JOIN publicacao p ON p.fonte = c.fonte AND p.chave_origem = c.chave_origem "
    "WHERE c.versao_do_criterio = %(versao)s::text "
    "ORDER BY md5(c.fonte || '|' || c.chave_origem || '|' || c.produto || '|' || c.termo), c.fonte, c.chave_origem, "
    "c.produto, c.termo LIMIT %(limite)s::integer")
_CONTA_COM_RESPOSTA = ("SELECT COUNT(*) FROM classificacao_do_contrato_potencial "
                       "WHERE versao_do_criterio = %(versao)s::text")


def com_resposta(con: db.Conexao, *, limite: Any = None) -> dict:
    """A amostra do ensaio: até AMOSTRA_MAXIMA pares que já têm resposta com a versão vigente, com a resposta do banco."""
    limite = AMOSTRA_MAXIMA if limite is None else limite
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= AMOSTRA_MAXIMA:
        raise PedidoInvalido(f"limite tem de ser um numero de 1 a {AMOSTRA_MAXIMA}")
    valores = {"versao": criterio_da_classificacao.VERSAO, "corte": OBJETO_PARA_O_MODELO, "limite": limite}
    with db.escrever(con):  # só lê: a transação existe para o teto de tempo valer só aqui
        con.execute(f"SET LOCAL statement_timeout = {TETO_POR_COMANDO_MS}")
        linhas = con.execute(_PARES_COM_RESPOSTA, valores).fetchall()
        total = int(con.execute(_CONTA_COM_RESPOSTA, valores).fetchone()[0])
    pares, regua = _pares_com_a_resposta_do_banco(linhas)
    return {"versao_do_criterio": criterio_da_classificacao.VERSAO, "criterio": criterio_da_classificacao.TEXTO,
            "com_resposta": total, "pares": pares, "regua_por_produto": regua}


def _pares_com_a_resposta_do_banco(linhas: list) -> tuple[list[dict], dict]:
    """Os pares no formato da fila da leitura, cada um com a resposta que está no banco, e a régua de cada produto."""
    nomes = {ident: bloco["nome"] for ident, bloco in config.produtos(com_inativos=True).items()}
    pares = [{"fonte": linha["fonte"], "chave_origem": linha["chave_origem"], "produto": linha["produto"],
              "nome_do_produto": nomes.get(linha["produto"], linha["produto"]), "termo": linha["termo"],
              "etapa": linha["etapa"], "orgao": linha["orgao"] or "", "objeto": linha["objeto"] or "",
              "no_banco": {"classificacao": linha["classificacao"], "em_duvida": bool(linha["em_duvida"]),
                           "origem": linha["origem"], "classificada_por": linha["classificada_por"]}}
             for linha in linhas]
    regua = {produto: {categoria: criterio_da_classificacao.classificacao_da_categoria(produto, categoria)
                       for categoria in criterio_da_classificacao.CATEGORIAS}
             for produto in sorted({par["produto"] for par in pares})}
    return pares, regua


def _resposta_conferida(resposta: Any, versao: str) -> dict:
    """A resposta do modelo no formato da tabela, com a régua do critério, ou PedidoInvalido com o motivo."""
    if not isinstance(resposta, dict) or set(resposta) != CAMPOS_DA_RESPOSTA:
        raise PedidoInvalido(f"cada resposta tem de ter so os campos {sorted(CAMPOS_DA_RESPOSTA)}")
    motivo = resposta["motivo"]
    if motivo is not None and not isinstance(motivo, str):
        raise PedidoInvalido("motivo tem de ser um texto, ou nulo")
    if not isinstance(resposta["duvida"], bool):
        raise PedidoInvalido("duvida tem de ser true ou false")
    categoria, duvida = resposta["categoria"], resposta["duvida"]
    if categoria is None:
        classificacao, duvida = CLASSIFICACAO_SEM_DECISAO, True
        motivo = f"{MOTIVO_SEM_DECISAO}: {motivo}" if motivo else MOTIVO_SEM_DECISAO
    else:
        try:
            classificacao = criterio_da_classificacao.classificacao_da_categoria(resposta["produto"], categoria)
        except (ValueError, TypeError) as erro:
            raise PedidoInvalido(str(erro)) from erro
    return _conferida({"fonte": resposta["fonte"], "chave_origem": resposta["chave_origem"],
                       "produto": resposta["produto"], "termo": resposta["termo"], "classificacao": classificacao,
                       "em_duvida": duvida, "motivo": (motivo or "")[:MOTIVO_MAXIMO] or None,
                       "classificada_por": QUEM_E_O_MODELO_DA_NUVEM, "versao_do_criterio": versao,
                       "origem": ORIGEM_DO_MODELO_DA_NUVEM})


def gravar_do_modelo(con: db.Conexao, versao: Any, respostas: Any, *, agora: str | None = None) -> dict:
    """Grava as respostas do modelo da nuvem numa transação, sem regravar o par que já tem a mesma versão.

    O par com resposta de pessoa também fica como está, em qualquer versão, e entra em ja_tinham_resposta."""
    if not isinstance(versao, str) or versao not in criterio_da_classificacao.TEXTOS:
        raise PedidoInvalido(f"versao_do_criterio tem de ser uma de {sorted(criterio_da_classificacao.TEXTOS)}")
    if not isinstance(respostas, list) or not 1 <= len(respostas) <= LIMITE_MAXIMO:
        raise PedidoInvalido(f"respostas tem de ser uma lista de 1 a {LIMITE_MAXIMO} itens")
    conferidas = [_resposta_conferida(resposta, versao) for resposta in respostas]
    agora = agora or db.agora_iso()
    gravadas = em_duvida = ja_tinham = sem_publicacao = 0
    with db.escrever(con):
        con.execute(f"SET LOCAL statement_timeout = {TETO_POR_COMANDO_MS}")
        for item in conferidas:
            if con.execute(_GRAVAR_DO_MODELO, {**item, "agora": agora}).rowcount:
                gravadas += 1
                em_duvida += item["em_duvida"]
            elif con.execute(_PUBLICACAO_EXISTE, item).fetchone():
                ja_tinham += 1
            else:
                sem_publicacao += 1
    return {"gravadas": gravadas, "em_duvida": em_duvida, "ja_tinham_resposta": ja_tinham,
            "sem_publicacao": sem_publicacao, "versao_do_criterio": versao}


# ---------- a segunda leitura: o modelo forte lê as dúvidas antes de elas chegarem à pessoa (13/12/2026) ----------
# Palavras do Ramon, 13/12/2026: "Hoje, e depois todo dia. Pode ir de fable direto." Entrada: o par que está em dúvida
# na versão vigente do critério e que ainda não passou pelo modelo forte nem por uma pessoa. O que acontece: a função
# da leitura (carga_mapa/leitura_do_modelo.py, segunda_leitura) lê cada par uma vez com o Claude Fable 5.2 e grava a
# resposta aqui, com o modelo no campo classificada_por e a origem ORIGEM_DO_MODELO_FORTE. Saída: o par que o modelo
# forte decide deixa de ser dúvida. O que ele também devolve como dúvida continua com em_duvida = 1, o órgão continua
# sinalizado na lista alvo, e só esse par vai para a pessoa (contato/duvidas_da_classificacao.py). A origem é o que
# impede a segunda passada: o par com ORIGEM_DO_MODELO_FORTE não volta para a fila enquanto a versão não mudar.
QUEM_E_O_MODELO_FORTE = "claude-fable-5-2"
ORIGEM_DO_MODELO_FORTE = "modelo_forte"
_ESPERA_O_MODELO_FORTE = (
    "c.versao_do_criterio = %(versao)s::text AND c.em_duvida = 1 "
    f"AND c.origem IS DISTINCT FROM '{ORIGEM_DA_PESSOA_COM_MODELO_FORTE}' "
    f"AND c.origem IS DISTINCT FROM '{ORIGEM_DO_MODELO_FORTE}'")
# O contrato antigo fica fora do modelo forte (14/12/2026). Palavras do Ramon, 14/12/2026: "a classificação dos contratos
# pelo modelo forte pode ficar de fora e deixa só as condições de modelo fraco, porque os contratos que de fato vão
# vencer são uma fração dos que estão ativos." Contrato antigo é o que o leitor lento traz (carga_mapa/leitor_lento.py):
# a etapa é contrato e a publicação no Portal é anterior a 10/12/2025, o primeiro dia dos 12 meses da leitura diária.
# A dúvida dele continua com em_duvida = 1, sem passar pelo modelo forte, pelo lote nem pelo e-mail das dúvidas (que só
# leva o que o modelo forte leu). A dúvida da leitura diária, a de compra e a de publicação sem data continuam na fila.
PRIMEIRO_DIA_DA_LEITURA_DIARIA = "2025-12-10"
O_MODELO_FORTE_LE = ("(p.etapa IS DISTINCT FROM 'contrato' OR p.publicada_em IS NULL "
                     f"OR p.publicada_em >= '{PRIMEIRO_DIA_DA_LEITURA_DIARIA}')")
_DE_ONDE_O_MODELO_FORTE_LE = ("FROM classificacao_do_contrato_potencial c JOIN publicacao p ON p.fonte = c.fonte "
                              f"AND p.chave_origem = c.chave_origem WHERE {_ESPERA_O_MODELO_FORTE} "
                              f"AND {O_MODELO_FORTE_LE}")
_DUVIDAS_PARA_O_MODELO_FORTE = (
    "SELECT c.fonte, c.chave_origem, c.produto, c.termo, c.classificacao, c.em_duvida, c.origem, c.classificada_por, "
    f"p.etapa, p.orgao, LEFT(p.objeto, %(corte)s::integer) AS objeto {_DE_ONDE_O_MODELO_FORTE_LE} "
    "ORDER BY c.fonte, c.chave_origem, c.produto, c.termo LIMIT %(limite)s::integer")
_CONTA_PARA_O_MODELO_FORTE = f"SELECT COUNT(*) {_DE_ONDE_O_MODELO_FORTE_LE}"
# A gravação só troca a linha que ainda está na fila: mesma versão, em dúvida, sem resposta de pessoa nem do modelo forte.
_GRAVAR_DO_MODELO_FORTE = (
    "UPDATE classificacao_do_contrato_potencial AS c SET classificacao = %(classificacao)s::text, "
    "em_duvida = %(em_duvida)s::integer, motivo = %(motivo)s::text, classificada_por = %(classificada_por)s::text, "
    "classificada_em = %(agora)s::text, origem = %(origem)s::text "
    "WHERE c.fonte = %(fonte)s::text AND c.chave_origem = %(chave_origem)s::text AND c.produto = %(produto)s::text "
    f"AND c.termo = %(termo)s::text AND {_ESPERA_O_MODELO_FORTE}")


def duvidas_para_o_modelo_forte(con: db.Conexao, *, limite: Any = None) -> dict:
    """A fila da segunda leitura: até PAGINA_MAXIMA pares em dúvida que o modelo forte ainda não leu. Só lê."""
    limite = PAGINA_MAXIMA if limite is None else limite
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= PAGINA_MAXIMA:
        raise PedidoInvalido(f"limite tem de ser um numero de 1 a {PAGINA_MAXIMA}")
    valores = {"versao": criterio_da_classificacao.VERSAO, "corte": OBJETO_PARA_O_MODELO, "limite": limite}
    with db.escrever(con):  # só lê: a transação existe para o teto de tempo valer só aqui
        con.execute(f"SET LOCAL statement_timeout = {TETO_POR_COMANDO_MS}")
        linhas = con.execute(_DUVIDAS_PARA_O_MODELO_FORTE, valores).fetchall()
        total = int(con.execute(_CONTA_PARA_O_MODELO_FORTE, valores).fetchone()[0])
    pares, regua = _pares_com_a_resposta_do_banco(linhas)
    return {"versao_do_criterio": criterio_da_classificacao.VERSAO, "criterio": criterio_da_classificacao.TEXTO,
            "duvidas_sem_segunda_leitura": total, "pares": pares, "regua_por_produto": regua}


def gravar_do_modelo_forte(con: db.Conexao, versao: Any, respostas: Any, *, agora: str | None = None) -> dict:
    """Grava as respostas do modelo forte, só nos pares que ainda estão na fila dele. O par que saiu da fila (uma
    pessoa respondeu, o modelo forte já leu, a versão mudou) fica como está e entra em ja_tinham_resposta."""
    if not isinstance(versao, str) or versao != criterio_da_classificacao.VERSAO:
        raise PedidoInvalido(f"versao_do_criterio tem de ser a vigente, {criterio_da_classificacao.VERSAO}")
    if not isinstance(respostas, list) or not 1 <= len(respostas) <= LIMITE_MAXIMO:
        raise PedidoInvalido(f"respostas tem de ser uma lista de 1 a {LIMITE_MAXIMO} itens")
    conferidas = [{**_resposta_conferida(resposta, versao), "classificada_por": QUEM_E_O_MODELO_FORTE,
                   "origem": ORIGEM_DO_MODELO_FORTE} for resposta in respostas]
    agora = agora or db.agora_iso()
    gravadas = em_duvida = ja_tinham = 0
    with db.escrever(con):
        con.execute(f"SET LOCAL statement_timeout = {TETO_POR_COMANDO_MS}")
        for item in conferidas:
            if con.execute(_GRAVAR_DO_MODELO_FORTE, {**item, "agora": agora, "versao": versao}).rowcount:
                gravadas += 1
                em_duvida += int(item["em_duvida"])
            else:
                ja_tinham += 1
    return {"gravadas": gravadas, "em_duvida": em_duvida, "resolvidas": gravadas - em_duvida,
            "ja_tinham_resposta": ja_tinham, "sem_publicacao": 0, "versao_do_criterio": versao}


# ---------- o ensaio em lote: a amostra do que o modelo forte já leu (14/12/2026) ----------
# Palavras do Ramon, 14/12/2026: "Eu precisaria que cada dúvida custasse no máximo 5 centavos" e "1.6, Pode testar. E
# manter a parte fixa da pergunta em cache também é uma ótima opção." Entrada: os pares que o modelo forte já leu na
# versão vigente do critério (origem ORIGEM_DO_MODELO_FORTE), os que ele resolveu e os que ele deixou em dúvida. O que
# acontece: a amostra sai na proporção real entre os dois grupos e, dentro de cada grupo, na ordem do md5 da chave, que
# não muda de um pedido para o outro. Saída: a amostra que o ensaio (carga_mapa/ensaio_em_lote.py) relê com outro
# modelo, com a resposta do banco e a régua de cada produto. Só lê. O par que uma pessoa já respondeu trocou de origem
# e não entra.
_DE_ONDE_O_MODELO_FORTE_LEU = (
    "FROM classificacao_do_contrato_potencial c JOIN publicacao p ON p.fonte = c.fonte "
    "AND p.chave_origem = c.chave_origem WHERE c.versao_do_criterio = %(versao)s::text "
    f"AND c.origem = '{ORIGEM_DO_MODELO_FORTE}'")
_LIDAS_PELO_MODELO_FORTE = (
    "SELECT c.fonte, c.chave_origem, c.produto, c.termo, c.classificacao, c.em_duvida, c.origem, c.classificada_por, "
    f"p.etapa, p.orgao, LEFT(p.objeto, %(corte)s::integer) AS objeto {_DE_ONDE_O_MODELO_FORTE_LEU} "
    "AND c.em_duvida = %(em_duvida)s::integer "
    "ORDER BY md5(c.fonte || '|' || c.chave_origem || '|' || c.produto || '|' || c.termo), c.fonte, c.chave_origem, "
    "c.produto, c.termo LIMIT %(limite)s::integer")
_CONTA_LIDAS_PELO_MODELO_FORTE = (f"SELECT c.em_duvida AS em_duvida, COUNT(*) AS total {_DE_ONDE_O_MODELO_FORTE_LEU} "
                                  "GROUP BY c.em_duvida")


def cotas_da_amostra(resolvidas: int, em_duvida: int, limite: int) -> tuple[int, int]:
    """Quantos pares resolvidos e quantos em dúvida entram numa amostra de até limite pares, na proporção dos dois
    grupos. Com 418 resolvidos e 283 em dúvida, a amostra de 100 leva 60 e 40."""
    total = resolvidas + em_duvida
    if total <= limite:
        return resolvidas, em_duvida
    das_resolvidas = min(resolvidas, (2 * limite * resolvidas + total) // (2 * total))
    das_duvidas = min(em_duvida, limite - das_resolvidas)
    return min(resolvidas, limite - das_duvidas), das_duvidas


def lidas_pelo_modelo_forte(con: db.Conexao, *, limite: Any = None) -> dict:
    """A amostra do ensaio em lote: até AMOSTRA_MAXIMA pares que o modelo forte já leu, na proporção real entre os
    resolvidos e os que continuam em dúvida, sempre os mesmos. Só lê."""
    limite = AMOSTRA_MAXIMA if limite is None else limite
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= AMOSTRA_MAXIMA:
        raise PedidoInvalido(f"limite tem de ser um numero de 1 a {AMOSTRA_MAXIMA}")
    valores = {"versao": criterio_da_classificacao.VERSAO, "corte": OBJETO_PARA_O_MODELO}
    with db.escrever(con):  # só lê: a transação existe para o teto de tempo valer só aqui
        con.execute(f"SET LOCAL statement_timeout = {TETO_POR_COMANDO_MS}")
        conta = {int(linha["em_duvida"]): int(linha["total"])
                 for linha in con.execute(_CONTA_LIDAS_PELO_MODELO_FORTE, valores).fetchall()}
        resolvidas, em_duvida = conta.get(0, 0), conta.get(1, 0)
        das_resolvidas, das_duvidas = cotas_da_amostra(resolvidas, em_duvida, limite)
        linhas = []
        for marca, cota in ((0, das_resolvidas), (1, das_duvidas)):
            if cota:
                linhas.extend(con.execute(_LIDAS_PELO_MODELO_FORTE,
                                          {**valores, "em_duvida": marca, "limite": cota}).fetchall())
    pares, regua = _pares_com_a_resposta_do_banco(linhas)
    return {"versao_do_criterio": criterio_da_classificacao.VERSAO, "criterio": criterio_da_classificacao.TEXTO,
            "lidas_pelo_modelo_forte": resolvidas + em_duvida, "resolvidas": resolvidas, "em_duvida": em_duvida,
            "amostra": {"resolvidas": das_resolvidas, "em_duvida": das_duvidas}, "pares": pares,
            "regua_por_produto": regua}
