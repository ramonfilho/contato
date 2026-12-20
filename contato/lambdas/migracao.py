"""A Lambda da migração do banco, dentro da rede privada da nuvem (decisão de 08/12/2026: a mudança de estrutura do
banco deixa de rodar do Mac e passa a rodar numa função dentro da VPC, chamada pela publicação do GitHub).

Entrada: o evento {"op": "estado"} ou {"op": "migrar"}, mandado pelo workflow de publicação
(.github/workflows/publica.yml) depois do terraform apply. A URL do usuário dono do banco vem da variável
CONTATO_<INSTANCIA>_BANCO_URL da própria função. Quem grava essa variável é um administrador, uma vez, com
scripts/aws/segredo_migracao.sh. Ela não entra no repositório. O Terraform não a escreve, mas lê a função a cada
plano, então o valor fica também no estado dele, no bucket privado e criptografado.
O que acontece:
  estado  abre o banco só para leitura e devolve a versão do esquema, as migrações que o pacote traz e quantas linhas
          cada tabela tem. Não muda nada.
  migrar  confere o portão (o pacote não pode trazer migração da lista RECUSADAS), abre o banco com o dono, aplica uma
          a uma as migrações acima da versão do banco (contato.db.migrar, cada uma na própria transação) e concede ao
          usuário restrito as permissões da carga (carga_mapa.permissoes.aplicar). Rodar de novo não muda nada.
  recalcular_marcas  refaz a marca de produto das publicações já gravadas, em lotes, com o dono, porque o recálculo
          apaga a marca que deixou de valer (contato.marca.recalcular). Aceita depois_de (a chave em que a rodada
          anterior parou) e maximo (o teto de publicações da rodada), e para de abrir lote a um minuto do limite da
          função. Devolve fim e proxima, e quem chama repete com depois_de = proxima até fim vir true. Rodar de novo
          não duplica nada. O workflow não chama esta operação, que fica para o conserto feito por um
          administrador: a que a publicação chama é a refazer_busca_dos_termos, logo abaixo.
          Com so_copiadas true, a rodada passa só pelas compras copiadas da tabela antiga que nenhum leitor
          regravou (migração 0010), e a marca das outras publicações fica como está.
  refazer_busca_dos_termos  refaz a mesma busca só quando o catálogo de termos do pacote é outro
          (contato.marca.refazer_se_o_catalogo_mudou). A impressão e o retrato do catálogo já buscado e o ponto
          em que a busca parou ficam no banco, e por isso a operação não recebe argumento. Com o catálogo igual
          ela não lê nem grava nada. Com o catálogo novo ela descobre os termos que mudaram e refaz a busca só
          nas publicações cujo objeto traz um deles (o caminho curto, em fatias de 3.000 páginas da tabela). Na
          primeira vez, quando o banco não guarda catálogo buscado nenhum, ela parte do retrato inicial do pacote
          (contato/dados/retrato_inicial_do_catalogo.json), que vale só no banco conferido em 13/12/2026. Sem
          retrato confiável ela passa a base inteira, um lote de 2.000 por vez.
          Nos dois caminhos ela usa uma conexão só, continua de onde parou e para de abrir fatia um minuto
          antes do limite da função. O workflow da publicação a chama depois da
          carregar_classificacao e repete até fim vir true (scripts/aws/refaz_busca_dos_termos.py).
  carregar_classificacao  grava na tabela classificacao_do_contrato_potencial as respostas dos agentes que vão no
          pacote (contato.classificacao_do_contrato.carregar_respostas_dos_agentes): a leitura grande de 12/12/2026
          e, quando o arquivo dela está no pacote, a leva grande de 13/12/2026, um lote de 500 por vez. A linha que
          já existe fica como está, e por isso rodar de novo não muda nada. O workflow chama esta operação depois
          da migração, e ninguém a chama do Mac. Não recebe argumento.
  papel_de_consulta  cria (se faltar) o papel contato_consulta, sem login, só com SELECT e sem a visão destino,
          e põe o usuário restrito dentro dele (carga_mapa.permissoes.aplicar_consulta). É o papel com que
          a consulta.ler da função do banco passa a rodar. O workflow de publicação chama esta operação no
          último passo, desde 11/12/2026 (docs/runbook.md). Rodar de novo refaz as concessões.
Saída: {"ok": true, "op": ..., "resultado": {...}} ou {"ok": false, "op": ..., "erro": "..."}, sempre sem senha e sem o
endereço do banco. Falha nenhuma vira exceção da função: quem chama confere o campo ok.

O que depende de migração nova nasce atrás de chave desligada, porque o terraform apply troca a imagem do leitor
alguns segundos antes de esta função rodar. A chave liga numa PR seguinte, com a migração já aplicada.
"""
from __future__ import annotations

import os
import re
import sys
import time

from psycopg import sql

from contato import classificacao_do_contrato, config, db, marca
from contato.lambdas import EventoInvalido, falha, instancia_do_ambiente, ok, operacao

OPERACOES = ("estado", "migrar", "recalcular_marcas", "papel_de_consulta", "carregar_classificacao",
             "refazer_busca_dos_termos")
MARGEM_DO_RECALCULO_MS = 60_000  # o recálculo para de abrir lote quando falta um minuto para o limite da função
MARGEM_DO_FECHO_MS = 120_000  # o fecho da busca curta é uma consulta só na tabela inteira, e pede dois minutos
# As operações em lote param como se a função ainda tivesse 300 s: o limite dela subiu para 900 s em 20/12/2026 por causa da migração
# longa, e o programa scripts/aws/refaz_busca_dos_termos.py espera 330 s por chamada (9 chamadas cabem na hora da credencial).
LIMITE_DOS_LOTES_MS = 300_000
PASTA = db.PASTA_MIGRACOES


def _restante_dos_lotes(contexto: object):
    """O tempo que falta para a operação em lote, contado do menor entre o que a função ainda tem e LIMITE_DOS_LOTES_MS."""
    restante = getattr(contexto, "get_remaining_time_in_millis", None)
    if restante is None:
        return None
    fim = time.monotonic() + min(restante(), LIMITE_DOS_LOTES_MS) / 1000
    return lambda: (fim - time.monotonic()) * 1000
PAPEL_RESTRITO = "contato_lambda"
SCRIPT_DO_SEGREDO = "scripts/aws/segredo_migracao.sh"

# Migração que nunca entra no banco da nuvem: a proposta de 02/12/2026 do ramo pausado captura/publicacao-contratos,
# que usa o mesmo número da 0006_publicacao da linha principal. O pacote que a trouxer é recusado antes de abrir o banco.
RECUSADAS = ("0006_contrato_publicado",)

_PADRAO_NOME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def migracoes_do_pacote() -> list[str]:
    """Os nomes dos arquivos de migração que este pacote traz, na ordem. Recusa o pacote com migração de RECUSADAS."""
    nomes = [arquivo.stem for _, _, arquivo in db.listar_migracoes(PASTA)]
    recusadas = sorted(set(nomes) & set(RECUSADAS))
    if recusadas:
        raise db.MigracaoInvalida(f"o pacote traz migracao que nunca entra no banco da nuvem: {recusadas}")
    return nomes


def _url_do_dono(instancia: str) -> str:
    variavel = f"CONTATO_{instancia.upper()}_BANCO_URL"
    if not os.environ.get(variavel):
        raise EventoInvalido(
            f"a funcao ainda nao tem a URL do usuario dono ({variavel}): um administrador roda {SCRIPT_DO_SEGREDO}"
        )
    return db.url_da_config(config.carregar(instancia))


def _usuario(con: db.Conexao) -> str:
    return str(con.execute("SELECT current_user").fetchone()[0])


def _linhas(con: db.Conexao) -> dict[str, int]:
    """Quantas linhas cada tabela do esquema tem. Só o número sai daqui, nunca o conteúdo."""
    contagem: dict[str, int] = {}
    for tabela in db.tabelas(con):
        consulta = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(tabela))
        contagem[tabela] = int(con.execute(consulta).fetchone()[0])
    return contagem


def estado(instancia: str) -> dict:
    pacote = migracoes_do_pacote()
    con = db.conectar_leitura(instancia, _url_do_dono(instancia))
    try:
        return {"versao": db.versao_atual(con), "pacote": pacote, "usuario": _usuario(con), "linhas": _linhas(con)}
    finally:
        con.close()


def migrar(instancia: str, papel: str, derivado: str | None) -> dict:
    # O carga_mapa.permissoes entra no zip pelo scripts/aws/montar_pacote_lambda.sh. O import fica aqui dentro para o
    # resto do pacote contato continuar sem depender do carga_mapa.
    from carga_mapa import permissoes

    pacote = migracoes_do_pacote()
    con = db.conectar(instancia, _url_do_dono(instancia), migrar_ao_abrir=False, pasta_migracoes=PASTA)
    try:
        antes = db.versao_atual(con)
        aplicadas = db.migrar(con, PASTA)
        esquema = str(con.execute("SELECT current_schema()").fetchone()[0])
        concedido = permissoes.aplicar(con, papel, esquema, derivado or permissoes.ESQUEMA_DERIVADO)
        return {
            "versao_antes": antes,
            "versao": db.versao_atual(con),
            "aplicadas": aplicadas,
            "pacote": pacote,
            "usuario": _usuario(con),
            "papel": papel,
            "permissoes": concedido,
            "tabelas": db.tabelas(con),
        }
    finally:
        con.close()


def recalcular_marcas(instancia: str, depois_de: list[str] | None, maximo: int | None, tem_tempo,
                      so_copiadas: bool = False) -> dict:
    """Refaz a marca de produto das publicações já gravadas, em lotes, com o usuário dono (contato.marca.recalcular).

    Com so_copiadas, a rodada passa só pelas compras copiadas da tabela antiga que nenhum leitor regravou."""
    con = db.conectar(instancia, _url_do_dono(instancia), migrar_ao_abrir=False, pasta_migracoes=PASTA)
    try:
        resultado = marca.recalcular(con, depois_de=depois_de, maximo=maximo, tem_tempo=tem_tempo,
                                     so_copiadas=so_copiadas)
        return {**resultado, "versao": db.versao_atual(con), "usuario": _usuario(con)}
    finally:
        con.close()


def refazer_busca_dos_termos(instancia: str, tem_tempo, tem_tempo_do_fecho=None) -> dict:
    """Refaz a busca dos termos nas publicações já gravadas quando o catálogo do pacote mudou, com o usuário dono."""
    con = db.conectar(instancia, _url_do_dono(instancia), migrar_ao_abrir=False, pasta_migracoes=PASTA)
    try:
        resultado = marca.refazer_se_o_catalogo_mudou(con, tem_tempo=tem_tempo, tem_tempo_do_fecho=tem_tempo_do_fecho)
        return {**resultado, "versao": db.versao_atual(con), "usuario": _usuario(con)}
    finally:
        con.close()


def carregar_classificacao(instancia: str) -> dict:
    """Grava as respostas dos agentes que ainda não estão na tabela da classificação, sem regravar linha."""
    con = db.conectar(instancia, _url_do_dono(instancia), migrar_ao_abrir=False, pasta_migracoes=PASTA)
    try:
        resultado = classificacao_do_contrato.carregar_respostas_dos_agentes(con)
        return {**resultado, "versao": db.versao_atual(con), "usuario": _usuario(con)}
    finally:
        con.close()


def _chave(argumentos: dict) -> list[str] | None:
    valor = argumentos.get("depois_de")
    if valor is None:
        return None
    if not isinstance(valor, list) or len(valor) != 2 or not all(isinstance(parte, str) for parte in valor):
        raise EventoInvalido("depois_de tem de ser a lista [fonte, chave_origem] que a rodada anterior devolveu em proxima")
    return valor


def _maximo(argumentos: dict) -> int | None:
    valor = argumentos.get("maximo")
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 1:
        raise EventoInvalido("maximo tem de ser um numero inteiro de 1 para cima")
    return valor


def _so_copiadas(argumentos: dict) -> bool:
    valor = argumentos.get("so_copiadas", False)
    if not isinstance(valor, bool):
        raise EventoInvalido("so_copiadas tem de ser true ou false")
    return valor


def _so_estes(op: str, argumentos: dict, permitidos: tuple[str, ...]) -> None:
    a_mais = sorted(set(argumentos) - set(permitidos))
    if a_mais:
        raise EventoInvalido(f"a operacao {op} nao aceita {a_mais}")


def _nome(argumentos: dict, chave: str, padrao: str | None) -> str | None:
    valor = argumentos.get(chave, padrao)
    if valor is None:
        return None
    if not isinstance(valor, str) or not _PADRAO_NOME.match(valor):
        raise EventoInvalido(f"{chave} tem de ser um nome simples do Postgres, em minusculas")
    return valor


def papel_de_consulta(instancia: str, membro: str) -> dict:
    """O papel só de leitura da consulta livre, criado e concedido pelo dono do banco."""
    from carga_mapa import permissoes

    con = db.conectar(instancia, _url_do_dono(instancia), migrar_ao_abrir=False, pasta_migracoes=PASTA)
    try:
        esquema = str(con.execute("SELECT current_schema()").fetchone()[0])
        return {"usuario": _usuario(con), **permissoes.aplicar_consulta(con, membro, esquema=esquema)}
    finally:
        con.close()


def handler(evento: object, contexto: object = None) -> dict:
    op = evento.get("op") if isinstance(evento, dict) else None
    try:
        instancia = instancia_do_ambiente()
        op, argumentos = operacao(evento, OPERACOES)
        if op == "estado":
            _so_estes(op, argumentos, ())
            return ok(op, estado(instancia))
        if op == "papel_de_consulta":
            _so_estes(op, argumentos, ("membro",))
            resultado = papel_de_consulta(instancia, str(_nome(argumentos, "membro", PAPEL_RESTRITO)))
            print(f"[contato-migracao] papel {resultado['papel']}: le {len(resultado['leitura'])} relacoes, "
                  f"fora {resultado['fora']}, membro {resultado['membro']}", flush=True)
            return ok(op, resultado)
        if op == "carregar_classificacao":
            _so_estes(op, argumentos, ())
            resultado = carregar_classificacao(instancia)
            print(f"[contato-migracao] classificacao carregada: {resultado['gravadas']} gravadas, "
                  f"{resultado['ja_estavam']} ja estavam, {resultado['sem_publicacao']} sem publicacao, "
                  f"arquivos lidos {[lido['arquivo'] for lido in resultado['arquivos']]}, "
                  f"ausentes {resultado['arquivos_ausentes']}", flush=True)
            return ok(op, resultado)
        if op == "refazer_busca_dos_termos":
            _so_estes(op, argumentos, ())
            restante = _restante_dos_lotes(contexto)
            resultado = refazer_busca_dos_termos(
                instancia, lambda: restante is None or restante() > MARGEM_DO_RECALCULO_MS,
                lambda: restante is None or restante() > MARGEM_DO_FECHO_MS)
            print(f"[contato-migracao] busca dos termos: catalogo mudou {resultado['mudou']}, caminho "
                  f"{resultado['caminho']}, partida {resultado.get('partida')}, {resultado['publicacoes']} publicacoes, {resultado['marcas']} achados, "
                  f"fim {resultado['fim']}", flush=True)
            return ok(op, resultado)
        if op == "recalcular_marcas":
            _so_estes(op, argumentos, ("depois_de", "maximo", "so_copiadas"))
            restante = _restante_dos_lotes(contexto)
            resultado = recalcular_marcas(instancia, _chave(argumentos), _maximo(argumentos),
                                          lambda: restante is None or restante() > MARGEM_DO_RECALCULO_MS,
                                          _so_copiadas(argumentos))
            print(
                f"[contato-migracao] marcas recalculadas: {resultado['publicacoes']} publicacoes, "
                f"{resultado['marcas']} marcas, fim {resultado['fim']}",
                flush=True,
            )
            return ok(op, resultado)
        _so_estes(op, argumentos, ("papel", "derivado"))
        papel = _nome(argumentos, "papel", PAPEL_RESTRITO)
        resultado = migrar(instancia, str(papel), _nome(argumentos, "derivado", None))
        print(
            f"[contato-migracao] versao {resultado['versao_antes']} -> {resultado['versao']}, "
            f"aplicadas {resultado['aplicadas']}, permissoes para {papel}",
            flush=True,
        )
        return ok(op, resultado)
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem senha
        resposta = falha(op, erro)
        print(f"[contato-migracao] {resposta['op']}: {resposta['erro']}", file=sys.stderr, flush=True)
        return resposta
