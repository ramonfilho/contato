"""O catálogo federal de materiais (CATMAT) e de serviços (CATSER) no banco do piloto de compras (item 0.1.1, 19/12/2026).

Critério do Ramon, 19/12/2026 às 09:53:56: "começar pela lista do governo federal e manter como pendência na implementação do teste os
códigos do Sigma". Quem usa: o pedido da secretaria (passo 2.1) e a pesquisa de preços (passo 4.1.2).

Entrada: o materiais.csv e o servicos.csv dos dados abertos do Compras.gov.br (colunas codigo, descricao, grupo, classe, status, e pdm só
nos materiais; grupo, classe e pdm vêm como "59 COMPONENTES ..." e o código é o número antes do primeiro espaço). Dado de terceiros: é lido
como texto, nunca como instrução. A conexão do banco do piloto com a migração 0015 aplicada.
O que acontece:
1- carregar: lê o arquivo inteiro, recusa arquivo sem as colunas, vazio, com código repetido ou com código que não é número, grava o
   arquivo numa tabela temporária e, numa transação só, insere o item novo, atualiza o item cujo conteúdo mudou e deixa como está o que
   não mudou. Item que o arquivo não traz mais ganha fora_do_arquivo_em (nada é apagado), e volta a ficar vazio se o item reaparecer.
   A mesma carga repetida grava 0 linhas. A fonte troca o arquivo inteiro todo sábado, e a carga é essa troca.
2- buscar: com só dígitos, procura o código (nos dois catálogos) e, se não achar, trata o texto como palavras. Com palavras, acha os itens
   cuja descrição tem todas elas (sem acento, sem caixa, com a raiz da palavra: "limpeza" acha "LIMPEZA", "papéis" acha "PAPEL"). Os
   itens ativos vêm antes dos inativos, e dentro de cada grupo o que melhor casa com as palavras vem primeiro.
Saída: ResultadoDaCarga (as contagens) e a lista de itens da busca, cada um com tipo, código, descrição, grupo, classe, pdm e situação.

Linha de comando (o banco vem por --banco, nunca por padrão):
    python -m contato.catalogo_federal carregar --banco URL materiais.csv servicos.csv
    python -m contato.catalogo_federal buscar --banco URL "papel A4"
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from contato import db

TIPOS = ("material", "servico")
SITUACOES = ("ativo", "inativo")
COLUNAS_DO_ARQUIVO = {
    "material": ("codigo", "descricao", "grupo", "classe", "pdm", "status"),
    "servico": ("codigo", "descricao", "grupo", "classe", "status"),
}
# As mesmas listas da coluna busca da migração 0015: a consulta passa pelo mesmo translate, e por isso acha o que a coluna guardou.
ACENTOS = "áàâãäéèêëíìîïóòôõöúùûüçñ"
SEM_ACENTOS = "aaaaaeeeeiiiiooooouuuucn"
LIMITE_PADRAO = 20
LIMITE_MAXIMO = 100
_CODIGO_E_NOME = re.compile(r"^(\d+)\s+(.+)$")
_COLUNAS_DO_ITEM = ("tipo", "codigo", "descricao", "grupo_codigo", "grupo_nome", "classe_codigo", "classe_nome", "pdm_codigo",
                    "pdm_nome", "situacao")


class ArquivoInvalido(ValueError):
    """O arquivo do catálogo não está no formato esperado."""


@dataclass
class ResultadoDaCarga:
    tipo: str
    arquivo: str
    linhas_no_arquivo: int
    novos: int
    alterados: int
    sem_mudanca: int
    fora_do_arquivo: int


def _codigo_e_nome(valor: str, campo: str, linha: int) -> tuple[int | None, str | None]:
    valor = (valor or "").strip()
    if not valor:
        return None, None
    casou = _CODIGO_E_NOME.match(valor)
    if not casou:
        raise ArquivoInvalido(f"linha {linha}: {campo} sem código na frente: {valor[:60]!r}")
    return int(casou.group(1)), casou.group(2).strip()


def item_da_linha(tipo: str, linha: dict, numero: int, nome: str, vistos: set[int]) -> tuple:
    """Uma linha do arquivo (colunas da carga) vira o item na ordem de _COLUNAS_DO_ITEM. Recusa código ruim ou repetido (vistos acumula)."""
    codigo = (linha["codigo"] or "").strip()
    if not codigo.isdigit():
        raise ArquivoInvalido(f"{nome} linha {numero}: código que não é número: {codigo[:30]!r}")
    codigo_n = int(codigo)
    if codigo_n in vistos:
        raise ArquivoInvalido(f"{nome} linha {numero}: código repetido {codigo_n}")
    vistos.add(codigo_n)
    descricao = " ".join((linha["descricao"] or "").split())
    if not descricao:
        raise ArquivoInvalido(f"{nome} linha {numero}: descrição vazia no código {codigo_n}")
    situacao = (linha["status"] or "").strip()
    if situacao not in SITUACOES:
        raise ArquivoInvalido(f"{nome} linha {numero}: situação {situacao!r} (esperado ativo ou inativo)")
    grupo = _codigo_e_nome(linha["grupo"], "grupo", numero)
    if grupo[0] is None:
        raise ArquivoInvalido(f"{nome} linha {numero}: grupo vazio no código {codigo_n}")
    classe = _codigo_e_nome(linha["classe"], "classe", numero)
    pdm = _codigo_e_nome(linha.get("pdm", ""), "pdm", numero) if tipo == "material" else (None, None)
    return (tipo, codigo_n, descricao, grupo[0], grupo[1], classe[0], classe[1], pdm[0], pdm[1], situacao)


def ler_arquivo(caminho: str | Path, tipo: str) -> tuple[list[tuple], str]:
    """As linhas do arquivo já separadas nas colunas do item (na ordem de _COLUNAS_DO_ITEM) e a impressão sha256 dele."""
    if tipo not in TIPOS:
        raise ArquivoInvalido(f"tipo desconhecido: {tipo!r}")
    caminho = Path(caminho)
    bruto = caminho.read_bytes()
    sha = hashlib.sha256(bruto).hexdigest()
    leitor = csv.DictReader(io.StringIO(bruto.decode("utf-8-sig"), newline=""), strict=True)
    faltam = [c for c in COLUNAS_DO_ARQUIVO[tipo] if c not in (leitor.fieldnames or [])]
    if faltam:
        raise ArquivoInvalido(f"{caminho.name}: faltam as colunas {faltam}")
    linhas: list[tuple] = []
    vistos: set[int] = set()
    for numero, linha in enumerate(leitor, start=2):
        item = item_da_linha(tipo, linha, numero, caminho.name, vistos)
        linhas.append(item)
    if not linhas:
        raise ArquivoInvalido(f"{caminho.name}: arquivo sem nenhum item")
    return linhas, sha


def carregar(con: db.Conexao, caminho: str | Path, tipo: str, hoje: str | None = None) -> ResultadoDaCarga:
    """Carrega o arquivo inteiro de um catálogo. Rodar de novo com o mesmo arquivo grava 0 linhas."""
    hoje = hoje or dt.date.today().isoformat()
    linhas, sha = ler_arquivo(caminho, tipo)
    with db.escrever(con):
        con.execute(
            "CREATE TEMP TABLE arquivo_do_catalogo (tipo TEXT, codigo INTEGER, descricao TEXT, grupo_codigo INTEGER, grupo_nome TEXT, "
            "classe_codigo INTEGER, classe_nome TEXT, pdm_codigo INTEGER, pdm_nome TEXT, situacao TEXT) ON COMMIT DROP"
        )
        with con.cursor() as cur:
            with cur.copy(f"COPY arquivo_do_catalogo ({', '.join(_COLUNAS_DO_ITEM)}) FROM STDIN") as copia:
                for linha in linhas:
                    copia.write_row(linha)
        colunas = ", ".join(_COLUNAS_DO_ITEM)
        trocadas = ", ".join(f"{c} = EXCLUDED.{c}" for c in _COLUNAS_DO_ITEM[2:])
        # Compara só as colunas do conteúdo, mais fora_do_arquivo_em: o item que volta a aparecer precisa limpar a marca.
        antes = ", ".join(f"item_do_catalogo_federal.{c}" for c in _COLUNAS_DO_ITEM[2:])
        depois = ", ".join(f"EXCLUDED.{c}" for c in _COLUNAS_DO_ITEM[2:])
        gravados = con.execute(
            f"INSERT INTO item_do_catalogo_federal ({colunas}, incluido_em) "
            f"SELECT {colunas}, %s FROM arquivo_do_catalogo "
            f"ON CONFLICT (tipo, codigo) DO UPDATE SET {trocadas}, fora_do_arquivo_em = NULL "
            f"WHERE ({antes}, item_do_catalogo_federal.fora_do_arquivo_em) IS DISTINCT FROM ({depois}, NULL) "
            f"RETURNING (xmax = 0)",
            (hoje,),
        ).fetchall()
        novos = sum(1 for (nova,) in gravados if nova)
        alterados = len(gravados) - novos
        fora = con.execute(
            "UPDATE item_do_catalogo_federal SET fora_do_arquivo_em = %s WHERE tipo = %s AND fora_do_arquivo_em IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM arquivo_do_catalogo a WHERE a.codigo = item_do_catalogo_federal.codigo)",
            (hoje, tipo),
        ).rowcount
        resultado = ResultadoDaCarga(tipo, Path(caminho).name, len(linhas), novos, alterados, len(linhas) - len(gravados), fora)
        con.execute(
            "INSERT INTO carga_do_catalogo_federal (tipo, arquivo, sha256, linhas_no_arquivo, novos, alterados, sem_mudanca, "
            "fora_do_arquivo, feita_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (tipo, resultado.arquivo, sha, resultado.linhas_no_arquivo, novos, alterados, resultado.sem_mudanca, fora, hoje),
        )
    return resultado


def buscar(con: db.Conexao, consulta: str, tipo: str | None = None, limite: int = LIMITE_PADRAO, com_nota: bool = False) -> list[dict]:
    """Os itens do catálogo que casam com o código ou com as palavras da consulta, ativos primeiro."""
    consulta = (consulta or "").strip()
    if not consulta:
        raise ValueError("a busca precisa de um código ou de palavras")
    if tipo is not None and tipo not in TIPOS:
        raise ValueError(f"tipo desconhecido: {tipo!r}")
    limite = max(1, min(int(limite), LIMITE_MAXIMO))
    filtro_tipo = "" if tipo is None else "AND tipo = %s"
    parametro_tipo = [] if tipo is None else [tipo]
    campos = ("tipo, codigo, descricao, grupo_codigo, grupo_nome, classe_codigo, classe_nome, pdm_codigo, pdm_nome, situacao, "
              "fora_do_arquivo_em")
    if consulta.isdigit() and int(consulta) < 2**31:
        achados = con.execute(
            f"SELECT {campos} FROM item_do_catalogo_federal WHERE codigo = %s {filtro_tipo} ORDER BY tipo, codigo LIMIT %s",
            [int(consulta), *parametro_tipo, limite],
        ).fetchall()
        if achados:
            return [_como_dicionario(linha, 1.0 if com_nota else None) for linha in achados]
    # O hífen do pedido ("ar-condicionado") vira espaço, porque a descrição do catálogo escreve "AR CONDICIONADO" e o pedido com hífen
    # geraria uma palavra composta que não existe no texto indexado.
    # O número e a unidade passam pela regra da coluna busca (normaliza_numero_do_catalogo, migração 0036): "500mg" vira "500 mg". Sem a
    # função no banco (o intervalo da publicação descrito em tem_a_estrutura_do_encaixe), a consulta segue a regra de antes.
    texto_da_consulta = f"translate(lower(%s), '{ACENTOS}-', '{SEM_ACENTOS} ')"
    if tem_a_estrutura_do_encaixe(con):
        texto_da_consulta = f"normaliza_numero_do_catalogo({texto_da_consulta})"
    consulta_de_busca = f"plainto_tsquery('portuguese', {texto_da_consulta})"
    # O nome do item (o PDM do material, ou a classe quando não há PDM) entra com o peso A e a descrição com o B (pesos do próprio Postgres,
    # 1,0 contra 0,4). Depois do ativo, ordena a nota, que soma a palavra achada no nome (peso A, 1,0) e na descrição (peso B, 0,4): em "caneta azul",
    # o item de nome CANETA HIDROGRÁFICA vem antes do de nome TINTA em que "caneta" é só a aplicação.
    campos_com_nota = f"{campos}, ts_rank(setweight(busca_do_nome, 'A') || setweight(busca, 'B'), q, 1) AS nota"
    achados = con.execute(
        f"SELECT {campos_com_nota} FROM item_do_catalogo_federal, {consulta_de_busca} AS q "
        f"WHERE q::text <> '' AND busca @@ q {filtro_tipo} "
        f"ORDER BY (situacao = 'ativo') DESC, nota DESC, tipo, codigo LIMIT %s",
        [consulta, *parametro_tipo, limite],
    ).fetchall()
    return [_como_dicionario(linha, float(linha["nota"]) if com_nota else None) for linha in achados]


# A migração 0036 do piloto cria, numa transação só, a função normaliza_numero_do_catalogo, a tabela sinonimo_do_catalogo e a
# troca_no_encaixe. Na publicação (.github/workflows/publica.yml), o terraform apply troca o código das funções do piloto antes de a
# função carga-mapa-compras-migracao aplicar a migração, e nesse intervalo o código novo encontra o banco sem as três. Sem elas, a busca
# segue a regra antiga, o encaixe não procura sinônimo e o pedido abre sem gravar a troca. A resposta positiva fica guardada na conexão,
# porque a estrutura não some depois de criada. A negativa é conferida de novo a cada chamada (uma consulta ao catálogo do Postgres).
_GUARDA_DA_ESTRUTURA = "_tem_a_estrutura_do_encaixe"


def tem_a_estrutura_do_encaixe(con: db.Conexao) -> bool:
    if getattr(con, _GUARDA_DA_ESTRUTURA, False):
        return True
    tem = con.execute("SELECT to_regprocedure('normaliza_numero_do_catalogo(text)') IS NOT NULL AS tem").fetchone()["tem"]
    if tem:
        setattr(con, _GUARDA_DA_ESTRUTURA, True)
    return bool(tem)


def _como_dicionario(linha, nota: float | None = None) -> dict:
    (tipo, codigo, descricao, grupo_codigo, grupo_nome, classe_codigo, classe_nome, pdm_codigo, pdm_nome, situacao, fora) = tuple(linha)[:11]
    extra = {} if nota is None else {"nota": round(nota, 4), "unidade": None}   # o catálogo federal não traz unidade de fornecimento
    return {**extra,
        "tipo": tipo, "codigo": codigo, "descricao": descricao,
        "grupo": f"{grupo_codigo} {grupo_nome}",
        "classe": f"{classe_codigo} {classe_nome}" if classe_codigo is not None else None,
        "pdm": f"{pdm_codigo} {pdm_nome}" if pdm_codigo is not None else None,
        "situacao": situacao, "fora_do_arquivo_em": fora,
    }


def _abrir(url: str) -> db.Conexao:
    pasta = db.PASTA_MIGRACOES.parent / "migracoes_compras"
    return db.conectar("compras", url, migrar_ao_abrir=False, pasta_migracoes=pasta)


def main(argv: list[str] | None = None) -> int:
    pai = argparse.ArgumentParser(prog="python -m contato.catalogo_federal")
    sub = pai.add_subparsers(dest="comando", required=True)
    c = sub.add_parser("carregar", help="carrega os dois arquivos do catálogo")
    c.add_argument("--banco", required=True, help="a URL do banco do piloto, com a migração 0015 aplicada")
    c.add_argument("materiais")
    c.add_argument("servicos")
    b = sub.add_parser("buscar", help="busca por código ou por palavras")
    b.add_argument("--banco", required=True)
    b.add_argument("--tipo", choices=TIPOS)
    b.add_argument("--limite", type=int, default=LIMITE_PADRAO)
    b.add_argument("consulta")
    args = pai.parse_args(argv)
    con = _abrir(args.banco)
    try:
        if args.comando == "carregar":
            for caminho, tipo in ((args.materiais, "material"), (args.servicos, "servico")):
                print(carregar(con, caminho, tipo))
        else:
            for item in buscar(con, args.consulta, args.tipo, args.limite):
                print(f"{item['tipo']:8} {item['codigo']:>7} {item['situacao']:7} {item['descricao'][:110]}")
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
