"""A carga das fontes públicas da fase 0 (roadmap 2.4): lê os arquivos já baixados e grava no banco da instância.

    python -m contato.jobs.carga_fontes --instancia venda --fonte todas --uf MG --pasta-dados <pasta>
    python -m contato.jobs.carga_fontes --instancia partido --fonte tse --uf MG --pasta-dados <pasta>
    python -m contato.jobs.carga_fontes --instancia partido --fonte tse --uf BR --pasta-dados <pasta>
    python -m contato.jobs.carga_fontes --instancia venda --fonte dom_amm --desde 2025-01-01 --pasta-dados <pasta>

Entrada: a pasta de dados (fora do repositório) com receita/filtrado/, tse/, sapl/ e dom_amm/, que os comandos
`python -m contato.fontes.<fonte> baixar` ou `coletar` e `... receita filtrar` deixam prontos, e o banco já com as cidades
na tabela municipio e com a prefeitura de cada cidade em orgao. O job não usa a rede. Desde 14/12/2026 nenhum comando
baixa o IBGE nem o Siconfi: a Receita lê o CNPJ de cada prefeitura no cadastro (receita.prefeituras_do_cadastro) e
para com erro quando falta a de algum município.
Processamento, na ordem receita, tse, sapl, dom_amm (a ordem importa: a pessoa precisa do órgão já gravado):
cada fonte vira linhas de municipio, orgao, pessoa e porta, filtradas pelo papel público da instância. O TSE lê as duas
eleições da UF, a municipal de 2024 e a geral de 2022 (16/11/2026). A venda carrega do TSE só os eleitos que ocupam o
cargo, e o partido carrega todo candidato que foi a voto, eleito ou não, prefeito e vice incluídos (tse.papeis_da_instancia).
O partido não carrega órgão da Receita. O envio continua recusando o que a linha legal proíbe em cada instância
(contato/envio.py). A UF BR só vale com --fonte tse: ela traz o presidente e o vice-presidente de 2022, que a venda
e o partido guardam.
Saída: as contagens de cada fonte na tela, a marca <fonte>.ultima_data em identidade_do_banco_e_ponto_de_parada_de_cada_fonte e uma linha em historico_de_execucao_dos_programas_com_custo_e_erro. Rodar de novo atualiza
as linhas sem duplicar.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from contato import config, db
from contato.fontes import comum, dom_amm, receita, sapl, tse
from contato.jobs import base

NOME = "carga_fontes"
FONTES = ("receita", "tse", "sapl", "dom_amm")


def _carregar_receita(cfg, con, uf: str, pasta: Path, mes: str) -> dict:
    if cfg.instancia == "partido":
        return {"pulada": "o partido nao carrega orgao da Receita"}
    prefeituras = receita.prefeituras_do_cadastro(con, uf)
    ibge_por_nome = {comum.sem_acento(l["nome"]): l["ibge"] for l in con.execute("SELECT ibge, nome FROM municipio WHERE uf = %s", (uf,))}
    cidades = receita.ler_municipios_receita(pasta / "receita" / "Municipios.zip")
    orgaos, descartes = receita.montar_orgaos(
        receita.ler_filtrados(pasta, uf), receita.ler_empresas_filtradas(pasta, uf), cidades, ibge_por_nome, prefeituras
    )
    resultado = {"lidos": len(orgaos), "descartes": dict(descartes), **receita.carregar(con, orgaos, mes)}
    with db.escrever(con):
        for chave in ("lido_prefeitura_telefone", "lido_prefeitura_email"):
            comum.gravar_contagem(con, f"receita.{chave}", descartes[chave])
    return resultado


def _carregar_tse(cfg, con, uf: str, pasta: Path, mes: str) -> dict:
    return tse.carregar_uf(con, cfg.instancia, pasta, uf)


def _carregar_sapl(cfg, con, uf: str, pasta: Path, mes: str) -> dict:
    return sapl.carregar(con, cfg.instancia, sapl.ler_csv(pasta / "sapl" / f"vereadores_{uf}.csv"), uf)


def _carregar_dom_amm(cfg, con, uf: str, pasta: Path, mes: str, desde: str | None = None) -> dict:
    return dom_amm.carregar(con, cfg.instancia, dom_amm.ler_materias(pasta, desde), uf)


CARREGADORES = {"receita": _carregar_receita, "tse": _carregar_tse, "sapl": _carregar_sapl,
                "dom_amm": _carregar_dom_amm}


def _linhas(fonte: str, r: dict) -> tuple[int, int]:
    """As linhas lidas e gravadas de uma fonte (colunas da linha da rodada, item 0.1.18), tiradas das contagens do leitor dela. Gravada é
    a linha que foi ao banco, nova ou atualizada: o órgão ou a pessoa, e cada porta."""
    def soma(*comecos: str) -> int:
        return sum(v for k, v in r.items() if isinstance(v, int) and k.split(".")[-1].startswith(comecos))

    if fonte == "receita":  # todo órgão lido é gravado
        return r.get("lidos", 0), r.get("lidos", 0) + soma("porta_")
    if fonte == "tse":  # cada candidato e cada link cai numa contagem só, e ues_sem_cidade conta cidades
        return soma("") - soma("ues_sem_cidade"), soma("pessoa_", "porta_")
    if fonte == "sapl":
        return soma("vereadores_lidos", "slug_sem_cidade", "vereador_fora_da_instancia"), soma("pessoa_nova", "porta_")
    return (soma("materias_lidas"),  # dom_amm: uma gravação por ato, menos os que o leitor deixa de fora
            soma(*(t for t in dom_amm.ORDEM_TIPO if t != "substituicao")) - soma("nome_de_cidade", "ato_sem_municipio"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--fonte", choices=FONTES + ("todas",), default="todas")
    parser.add_argument("--uf", default="MG", choices=sorted(comum.UF_CODIGO) + [tse.UE_NACIONAL],
                        help="a UF, ou BR (so com --fonte tse) para o presidente e o vice-presidente de 2022")
    parser.add_argument("--pasta-dados", default=None)
    parser.add_argument("--mes", default="2026-10", help="o mes do cadastro de CNPJ, vai em orgao.fonte e na marca de identidade_do_banco_e_ponto_de_parada_de_cada_fonte")
    parser.add_argument("--desde", default=None, type=dom_amm.data_iso,
                        help="AAAA-MM-DD, so no dom_amm: a primeira data de circulacao lida")
    proprios, resto = parser.parse_known_args(argv)
    pasta = comum.pasta_dados(proprios.pasta_dados)
    escolhidas = FONTES if proprios.fonte == "todas" else (proprios.fonte,)
    if proprios.desde and "dom_amm" not in escolhidas:
        parser.error("--desde so vale com --fonte dom_amm ou todas")
    if proprios.uf == tse.UE_NACIONAL and escolhidas != ("tse",):
        parser.error("--uf BR so vale com --fonte tse")

    def corpo(cfg: config.Config, con) -> int:
        itens = lidas = gravadas = 0
        for fonte in escolhidas:
            extra = {"desde": proprios.desde} if fonte == "dom_amm" else {}
            resultado = CARREGADORES[fonte](cfg, con, proprios.uf, pasta, proprios.mes, **extra)
            print(f"[{NOME}] {cfg.instancia} {fonte}: {json.dumps(resultado, ensure_ascii=False, sort_keys=True)}")
            itens += sum(v for v in resultado.values() if isinstance(v, int))
            da_fonte = _linhas(fonte, resultado)
            lidas, gravadas = lidas + da_fonte[0], gravadas + da_fonte[1]
        return base.Itens(itens, lidas=lidas, gravadas=gravadas)

    return base.executar(
        NOME, corpo, resto,
        descricao="carga das fontes publicas (--fonte receita|tse|sapl|dom_amm|todas, --uf, --pasta-dados, --mes, "
                  "--desde)",
    )


if __name__ == "__main__":
    raise SystemExit(main())
