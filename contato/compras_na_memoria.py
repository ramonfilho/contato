"""As compras da base de leitura guardadas na memória da cópia da função do banco, entre um pedido e outro (24/12/2026).

Para que serve: a busca lia do banco, a cada pedido, as compras, as palavras e os vetores da base inteira. Com 246 compras de Contagem isso levava 233 ms na
função do banco, e com 704 passou a levar 786 ms (medianas no ar de 23 e de 24/12/2026). A base cresce toda noite, e o tempo crescia junto.
O que consome: compra_publicada_do_orgao, documento_da_compra, parte_do_documento_da_compra, orgao_do_cliente, vetor_de_sentido_da_compra e a lista
contato/compras_que_pararam.toml.
Quem usa: contato/base_de_leitura.py. A função do banco (contato/lambdas/compras_banco.py) guarda uma ComprasNaMemoria só, enquanto a cópia dela vive.
Como se prova: tests/test_compras_na_memoria.py.

Entrada: a conexão.
O que acontece: `atualizar` pergunta ao banco a versão de cada linha (xmin e ctid, que o Postgres troca em toda gravação) e lê de novo só a linha que mudou.
Por isso o que está guardado é sempre o que está no banco, sem prazo de validade: a compra nova, o objeto corrigido, a parte que deixou de valer, o órgão que
saiu da lista e o vetor novo aparecem no pedido seguinte. A compra revogada, anulada ou suspensa não entra (contato/compras_que_pararam.py).
Saída: `compras()`, uma cópia de cada linha para quem chama poder escrever a nota nela, e `versao`, o resumo de tudo o que está guardado. Quem recebe a
versão de volta no mesmo pedido sabe, sem perguntar ao banco, que a memória é a mesma.
"""
from __future__ import annotations

import functools
import hashlib
import time
from typing import Any

from contato import compras_que_pararam, db, vetor_de_sentido

TAMANHO_MINIMO_DA_PALAVRA = 3
ESFERA_DE_CONTAGEM = "municipal"

_COLUNAS = ("numero_da_compra", "ano_da_compra", "processo", "orgao", "cnpj_orgao", "unidade", "objeto", "origem", "municipio", "uf", "modalidade_nome",
            "registro_preco", "palavras_do_objeto", "formas_do_objeto")
_LINHA = "c.xmin::text || c.ctid::text AS versao, " + ", ".join(f"c.{coluna}" for coluna in _COLUNAS)
_SITUACAO = ("c.chave_origem AS chave_compra, c.xmin::text || c.ctid::text AS versao, v.xmin::text || v.ctid::text AS versao_do_vetor, "
             "CASE WHEN e.uma_so THEN e.esfera END AS esfera, coalesce(o.situacao = 'incluido', FALSE) AS na_lista")
# A compra da base é a que tem ao menos uma parte vigente e não parou. A esfera é a dos documentos com parte, e só vale quando é a mesma em todos.
_BASE = ("FROM compra_publicada_do_orgao c "
         "JOIN (SELECT d.chave_compra, min(d.esfera) AS esfera, min(coalesce(d.esfera, '-')) = max(coalesce(d.esfera, '-')) AS uma_so "
         "      FROM documento_da_compra d WHERE EXISTS (SELECT 1 FROM parte_do_documento_da_compra p WHERE p.chave_compra = d.chave_compra "
         "                                               AND p.sequencial_documento = d.sequencial_documento AND p.vigente) "
         "      GROUP BY d.chave_compra) e ON e.chave_compra = c.chave_origem "
         "LEFT JOIN orgao_do_cliente o ON o.cnpj = c.cnpj_orgao "
         "LEFT JOIN vetor_de_sentido_da_compra v ON v.chave_compra = c.chave_origem")


def _da_base() -> str:
    return f"{_BASE} WHERE NOT {compras_que_pararam.nao_vale('c')}"


@functools.lru_cache(maxsize=65536)
def palavra_que_conta(p: str) -> bool:
    return len(p) >= TAMANHO_MINIMO_DA_PALAVRA and not any(ch.isdigit() for ch in p)


class ComprasNaMemoria:
    def __init__(self) -> None:
        self.versao: str | None = None
        self.ms_dos_vetores = 0.0                # quanto a última atualização gastou lendo vetores
        self._linhas: dict[str, tuple[str, dict[str, Any]]] = {}                                    # chave: (versão da compra, a linha)
        self._vetores: dict[str, tuple[tuple[str, str], vetor_de_sentido.Pronto | None]] = {}   # chave: (versão da compra e do vetor, o vetor)
        self._compras: list[dict[str, Any]] = []

    def _guardar(self, linhas: list[Any]) -> None:
        for linha in linhas:
            compra = {coluna: linha[coluna] for coluna in _COLUNAS}
            # as palavras e as formas vêm prontas do banco (migração 0034), e aqui sai a palavra curta e a que tem algarismo
            compra["palavras"] = frozenset(p for p in compra.pop("palavras_do_objeto") if palavra_que_conta(p))
            compra["formas"] = frozenset(p for p in compra.pop("formas_do_objeto") if palavra_que_conta(p))
            self._linhas[linha["chave_compra"]] = (linha["versao"], compra)

    def atualizar(self, con: db.Conexao, *, com_vetores: bool) -> ComprasNaMemoria:
        """Deixa a memória igual ao banco. Sem `com_vetores`, os vetores não são lidos (a busca só pelas palavras), e a versão diz que eles faltam."""
        self.ms_dos_vetores = 0.0
        if self._linhas:
            situacao = con.execute(f"SELECT {_SITUACAO} {_da_base()}").fetchall()
            mudaram = [s["chave_compra"] for s in situacao if self._linhas.get(s["chave_compra"], ("",))[0] != s["versao"]]
            if mudaram:
                self._guardar(con.execute(f"SELECT c.chave_origem AS chave_compra, {_LINHA} FROM compra_publicada_do_orgao c "
                                          "WHERE c.chave_origem = ANY(%s)", (mudaram,)).fetchall())
        else:                                    # a cópia nova da função lê tudo de uma vez
            situacao = con.execute(f"SELECT {_SITUACAO}, {', '.join(f'c.{coluna}' for coluna in _COLUNAS)} {_da_base()}").fetchall()
            self._guardar(situacao)
        situacao = sorted((s for s in situacao if s["chave_compra"] in self._linhas), key=lambda s: s["chave_compra"])
        do_vetor = {s["chave_compra"]: (s["versao"], s["versao_do_vetor"]) for s in situacao if s["versao_do_vetor"] is not None}
        if com_vetores:
            inicio = time.perf_counter()
            faltam = [chave for chave, versao in do_vetor.items() if self._vetores.get(chave, (None,))[0] != versao]
            lidos = vetor_de_sentido.ler_vetores(con, faltam) if faltam else {}
            # a compra cujo vetor é do objeto antigo, ou de outro modelo, fica guardada como sem vetor, e só é lida de novo quando mudar
            self._vetores.update({chave: (do_vetor[chave], lidos.get(chave)) for chave in faltam})
            self.ms_dos_vetores = round((time.perf_counter() - inicio) * 1000, 1)
        atuais = {s["chave_compra"] for s in situacao}
        self._linhas = {chave: linha for chave, linha in self._linhas.items() if chave in atuais}
        self._vetores = {chave: v for chave, v in self._vetores.items() if do_vetor.get(chave) == v[0]}
        self._compras = [{"chave_compra": s["chave_compra"], **self._linhas[s["chave_compra"]][1], "esfera": s["esfera"],
                          "de_contagem": s["na_lista"] and s["esfera"] == ESFERA_DE_CONTAGEM,
                          "vetor": self._vetores.get(s["chave_compra"], (None, None))[1]} for s in situacao]
        resumo = hashlib.md5(usedforsecurity=False)
        for s in situacao:
            resumo.update("|".join(map(str, s[:5])).encode())
        self.versao = f"{'com' if com_vetores else 'sem'}_vetores-{resumo.hexdigest()}"
        return self

    def compras(self) -> list[dict[str, Any]]:
        return [dict(compra) for compra in self._compras]
