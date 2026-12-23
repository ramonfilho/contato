"""Os rótulos do modelo forte nas decisões dos tribunais já guardadas (item 0.1.8 do sistema de compras, 23/12/2026).

Por que existe: o Sonnet 5.5 tinha rotulado 367 decisões na carga, em boa parte dos casos lendo o texto cortado. O Ramon mandou, em
23/12/2026: "rotule as decisões aqui com o modelo mais forte, com o framework necessário para obter a maior assertividade no Fable 5.2."
Três leituras independentes do texto inteiro deram o rótulo, e uma quarta decidiu as que divergiram. Nenhuma pessoa leu as decisões.
Quem usa: a função da migração do banco do piloto (contato/lambdas/compras_migracao.py), a cada publicação.

Entrada: contato/dados/rotulos_das_decisoes_do_modelo_forte.jsonl, 367 linhas com a chave da decisão, o grupo, a causa, o trecho que a
prova e a origem do rótulo. Ficam de fora as Representações 1153865 e 1179334, que têm a mesma ementa e receberam classes diferentes.
Onze foram relidas depois com o texto inteiro, porque a ementa guardada estava cortada, e a migração 0045 corrige as que já estavam no
banco com o rótulo do texto cortado.
Duas (Denúncias 1160157 e 1164069) a regra escrita tinha deixado aguardando classificação (contato/regra_no_texto_completado.py). Nelas as três
leituras foram feitas em sequência por um agente só do Fable 5.2, e não por três agentes separados, com a mesma origem escrita na linha.
Dezenove linhas têm um defeito confirmado que nenhuma das 21 classes descreve: elas usam o id que o código já tinha para esse caso,
outra_causa_na_ementa (contato/decisoes_tribunais.py, causa_da_decisao), com o trecho no lugar da frase da classe.
O que acontece: troca os campos do rótulo da linha que ainda tem a origem antiga (ORIGENS_TROCADAS). A linha que já tem o rótulo novo, ou
que ganhar outra origem depois, não é tocada, então rodar de novo não muda nada e não desfaz correção futura. Nenhuma linha nasce ou é
apagada, e a lista de exigências não é lida nem mudada.
Saída: quantos rótulos o arquivo traz, quantas linhas mudaram e quantas decisões do arquivo não estão no banco.
"""
from __future__ import annotations

import datetime as dt
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from contato import db
from contato.decisoes_no_banco import GRUPOS, ORIGENS_DO_MODELO_FORTE, TRIBUNAIS

ARQUIVO = Path(__file__).parent / "dados" / "rotulos_das_decisoes_do_modelo_forte.jsonl"
CHAVE = ("tribunal", "numero", "chave")
ROTULO = ("grupo", "resultado", "decisao", "causa", "causa_id", "causas", "documento", "artigo", "trecho", "como_causa")
ORIGENS_TROCADAS = ("", "leitura", "regra (frase confirmada sem classe)")
GRUPOS_COM_CAUSA = ("com_causa", "sanada_pela_administracao")


class RotuloInvalido(ValueError):
    """O arquivo dos rótulos não está no formato esperado."""


def _confere(x: dict[str, Any], linha: int) -> dict[str, Any]:
    if set(x) != {*CHAVE, *ROTULO}:
        raise RotuloInvalido(f"linha {linha}: campos diferentes de {', '.join((*CHAVE, *ROTULO))}")
    if x["tribunal"] not in TRIBUNAIS or x["grupo"] not in GRUPOS or x["como_causa"] not in ORIGENS_DO_MODELO_FORTE:
        raise RotuloInvalido(f"linha {linha}: tribunal, grupo ou origem fora da lista")
    com_causa = x["grupo"] in GRUPOS_COM_CAUSA
    if com_causa != all(bool(x[c]) for c in ("causa", "causa_id", "causas", "trecho")) or (not com_causa and (x["causa"] or x["causa_id"] or x["trecho"])):
        raise RotuloInvalido(f"linha {linha}: causa e trecho só existem, e sempre existem, nos grupos com causa")
    return x


def carregar(caminho: Path = ARQUIVO) -> list[dict[str, Any]]:
    linhas = [_confere(json.loads(t), n) for n, t in enumerate(caminho.read_text(encoding="utf-8").split("\n"), 1) if t.strip()]
    if len({tuple(x[c] for c in CHAVE) for x in linhas}) != len(linhas):
        raise RotuloInvalido("decisão repetida no arquivo")
    return linhas


def gravar(con: db.Conexao, rotulos: Sequence[dict[str, Any]], hoje: dt.date | None = None) -> dict[str, int]:
    """Troca o rótulo antigo pelo novo, tudo numa transação só."""
    dia = hoje.isoformat() if hoje else db.agora_iso()[:10]
    sql = (f"UPDATE decisao_do_tribunal SET {', '.join(f'{c} = %s' for c in ROTULO)}, carregado_em = %s "
           "WHERE tribunal = %s AND numero = %s AND chave = %s AND como_causa = ANY(%s)")
    with db.escrever(con):
        mudadas = sum(con.execute(sql, (*(x[c] for c in ROTULO), dia, *(x[c] for c in CHAVE), list(ORIGENS_TROCADAS))).rowcount
                      for x in rotulos)
        guardadas = {(x["tribunal"], x["numero"], x["chave"])
                     for x in con.execute("SELECT tribunal, numero, chave FROM decisao_do_tribunal").fetchall()}
    return {"rotulos": len(rotulos), "mudadas": mudadas, "fora_do_banco": sum(tuple(x[c] for c in CHAVE) not in guardadas for x in rotulos)}
