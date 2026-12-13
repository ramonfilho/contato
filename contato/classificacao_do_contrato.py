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
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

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
    linhas = linhas_da_passada_grande(caminho)
    agora = agora or db.agora_iso()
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
