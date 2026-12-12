"""O levantamento de contatos (roadmap 3.6, desenho A.1 com a atualização de 22/10): põe as portas em ordem.

Palavras dele, 22/10, ponto 2.2: "o job que preenche os contatos é lançado no mesmo momento que a primeira
captura de contato em si. Assim os contatos já ficam disponíveis para o follow-up se não conseguirmos o contato
na primeira tentativa."

Entrada: as portas que as fontes já gravaram em porta (a carga da fase 0, os leitores 3.2 a 3.5, a busca_individual
da 5.6 e a varredura da 6.3), as do órgão (porta de equipe) e as das pessoas dele (porta pessoal).
Processamento: para_orgao ordena pela regra do Permaneo (método, seção 2.8: canal de equipe antes do pessoal,
porque alguém responde no mesmo dia e transfere) e grava forma_de_contato.ordem de 1 em diante. O estado não muda: a porta
nasce por_tentar pelo DEFAULT do banco, e a que já foi tentada continua como está.
Saída: a tabela forma_de_contato em ordem. A escolha de qual porta abre agora (proxima_porta) saiu em 11/12/2026 com as
tabelas mensagem e resposta (migração 0012), e volta quando o envio for desenhado.

Quem chama:
1- Todo job de captura, ao fim da própria rodada: o molde (contato/jobs/base.py) chama ordenar_pendentes depois
   do corpo quando o nome do job está em JOBS_DE_CAPTURA ou quando o job passa captura=True. Assim todo órgão
   que ganhou a primeira linha de porta sai da rodada com a fila pronta.
2- A rodada das 08:00 (python -m contato.jobs.levantamento --instancia venda), que só varre o que ficou para
   trás: a porta com ordem nula, de uma captura que caiu antes do fim ou de um job que não é de captura.

SQL sem função de data (desenho de 29/10 em sistemas_gatilho_nuvem_2026-10-29.md, IMPACTOS): a ordem é feita em Python, e a hora vem de db.agora_iso.
"""
from __future__ import annotations

import datetime as dt
from collections.abc import Iterable

from contato import db
from contato.jobs import base

NOME = "levantamento"

# Os jobs de captura de hoje e os já desenhados no roadmap. Um leitor novo (3.2 a 3.5) que rode como job próprio
# entra aqui ou passa captura=True para base.executar. Os dois leitores que já rodam como job próprio são o das
# assinaturas dos editais do PNCP (a porta de licitação) e o do portal da prefeitura (telefone, e-mail e formulário).
# O leitor do diário da AMM roda dentro da carga_fontes.
JOBS_DE_CAPTURA = (
    "carga_fontes", "busca_individual", "varredura", "carga_pncp_assinatura", "carga_portal_prefeitura",
)

# Os degraus do Permaneo, na ordem do desenho A.1. O que não cabe em nenhum (o prefeito, o vereador, a porta de
# equipe sem setor) vem depois do formulário, e a pessoa que deixou o cargo vem por último.
DEGRAUS = (
    "atendimento_ouvidoria",  # setor atendimento ou ouvidoria (telefone, WhatsApp e e-mail publicados)
    "licitacao",              # setor licitacao (o e-mail do edital no PNCP)
    "gabinete",               # setor gabinete
    "secretario",             # porta pessoal do secretário da pasta
    "chefe_gabinete",         # porta pessoal do chefe de gabinete
    "institucional",          # setor institucional (o e-mail e o telefone do cadastro da Receita)
    "formulario",             # o formulário do site, qualquer que seja o setor
    "resto",
    "fora_do_cargo",
)
# Dentro do mesmo degrau, o canal escrito vem antes da ligação e do perfil, e o id menor (a porta lida antes) desempata.
CANAIS = ("email", "whatsapp", "telefone", "instagram", "facebook", "linkedin", "formulario")

COLUNAS = (
    "t.id, t.cnpj_orgao, t.pessoa_id, t.canal, t.setor, t.ordem, t.estado, t.tentada_em, "
    "p.cnpj_orgao AS orgao_da_pessoa, p.papel_publico, p.cargo_ate"
)


def _data(valor: str | dt.date) -> dt.date:
    return valor if isinstance(valor, dt.date) else dt.date.fromisoformat(str(valor)[:10])


def _hoje(hoje: str | dt.date | None) -> dt.date:
    return _data(db.agora_iso() if hoje is None else hoje)


# 2. A ordem do Permaneo

def _saiu_do_cargo(porta, dia: dt.date) -> bool:
    """A pessoa com cargo_ate até hoje, a conta do dia de hoje em Brasília. O mandato com o fim marcado
    no futuro ainda está no cargo."""
    return porta["pessoa_id"] is not None and porta["cargo_ate"] is not None and str(porta["cargo_ate"]) <= dia.isoformat()


def degrau(porta: db.Linha | dict, hoje: str | dt.date | None = None) -> int:
    """A posição da porta em DEGRAUS (0 é o atendimento). porta traz canal, setor, pessoa_id, papel_publico e cargo_ate.
    hoje (o padrão é o dia de db.agora_iso) decide se a pessoa já deixou o cargo, como em proxima_porta."""
    if _saiu_do_cargo(porta, _hoje(hoje)):
        nome = "fora_do_cargo"
    elif porta["canal"] == "formulario":
        nome = "formulario"
    elif porta["pessoa_id"] is None:
        setor = porta["setor"]
        nome = {"atendimento": "atendimento_ouvidoria", "ouvidoria": "atendimento_ouvidoria",
                "licitacao": "licitacao", "gabinete": "gabinete", "institucional": "institucional"}.get(setor, "resto")
    elif porta["papel_publico"] in ("secretario", "chefe_gabinete"):
        nome = str(porta["papel_publico"])
    else:
        nome = "resto"
    return DEGRAUS.index(nome)


def _chave(porta, dia: dt.date) -> tuple[int, int, int]:
    canal = CANAIS.index(porta["canal"]) if porta["canal"] in CANAIS else len(CANAIS)
    return (degrau(porta, dia), canal, int(porta["id"]))


def _gravar_ordem(con: db.Conexao, portas: Iterable) -> list[int]:
    """Ordena as portas de um dono e grava ordem de 1 em diante, só onde o número mudou. Devolve os ids na ordem."""
    dia = _hoje(None)
    fila = sorted(portas, key=lambda porta: _chave(porta, dia))
    with db.escrever(con):
        for posicao, porta in enumerate(fila, start=1):
            if porta["ordem"] != posicao:
                con.execute("UPDATE forma_de_contato SET ordem = %s WHERE id = %s", (posicao, porta["id"]))
    return [int(porta["id"]) for porta in fila]


def _portas_do_orgao(con: db.Conexao, cnpj: str) -> list[db.Linha]:
    """As portas de equipe do órgão e as portas pessoais de quem trabalha nele. São duas consultas em vez de um OR.
    A primeira acha as portas de equipe pelo idx_porta_orgao_unica (cnpj_orgao na frente). A segunda não tem
    índice próprio, porque pessoa.cnpj_orgao não tem (criar um pede migração nova)."""
    equipe = con.execute(
        f"SELECT {COLUNAS} FROM forma_de_contato t LEFT JOIN pessoa p ON p.id = t.pessoa_id WHERE t.cnpj_orgao = %s", (cnpj,)
    ).fetchall()
    pessoais = con.execute(
        f"SELECT {COLUNAS} FROM pessoa p JOIN forma_de_contato t ON t.pessoa_id = p.id WHERE p.cnpj_orgao = %s", (cnpj,)
    ).fetchall()
    return equipe + pessoais


def para_orgao(con: db.Conexao, cnpj: str) -> list[int]:
    """Junta as portas do órgão e das pessoas dele, ordena pelo Permaneo e grava forma_de_contato.ordem. Devolve os ids na
    ordem (lista vazia quando o órgão ainda não tem porta). Rodar de novo não muda nada."""
    with db.escrever(con):  # a leitura fica dentro da trava, como em ordenar_pendentes
        return _gravar_ordem(con, _portas_do_orgao(con, cnpj))


def para_pessoa(con: db.Conexao, pessoa_id: int) -> list[int]:
    """A fila da pessoa sem órgão (a do TSE no partido, que só tem a cidade). Pessoa com órgão entra na fila dele."""
    linhas = con.execute(
        f"SELECT {COLUNAS} FROM forma_de_contato t JOIN pessoa p ON p.id = t.pessoa_id WHERE t.pessoa_id = %s", (pessoa_id,)
    ).fetchall()
    if linhas and linhas[0]["orgao_da_pessoa"] is not None:
        return para_orgao(con, str(linhas[0]["orgao_da_pessoa"]))
    return _gravar_ordem(con, linhas)


def ordenar_pendentes(con: db.Conexao) -> int:
    """Ordena a fila de todo dono que tem porta com ordem nula, numa transação só. Devolve quantas portas estavam
    sem ordem. É o que o job de captura chama ao fim da rodada e o que a rodada das 08:00 roda.

    Uma leitura só da tabela forma_de_contato, agrupada em Python, em vez de uma consulta por órgão: pessoa.cnpj_orgao não tem
    índice, e a primeira carga grava milhares de órgãos de uma vez."""
    sem_ordem = 0
    with db.escrever(con):  # a leitura fica dentro da trava: uma captura de outro processo não entra no meio
        pendentes = con.execute(
            "SELECT DISTINCT COALESCE(t.cnpj_orgao, p.cnpj_orgao) AS orgao, t.pessoa_id "
            "FROM forma_de_contato t LEFT JOIN pessoa p ON p.id = t.pessoa_id WHERE t.ordem IS NULL"
        ).fetchall()
        orgaos = {str(linha["orgao"]) for linha in pendentes if linha["orgao"] is not None}
        pessoas = {int(linha["pessoa_id"]) for linha in pendentes if linha["orgao"] is None}
        if not orgaos and not pessoas:
            return 0
        grupos: dict[tuple[str, str | int], list[db.Linha]] = {}
        for porta in con.execute(f"SELECT {COLUNAS} FROM forma_de_contato t LEFT JOIN pessoa p ON p.id = t.pessoa_id"):
            orgao = porta["cnpj_orgao"] if porta["cnpj_orgao"] is not None else porta["orgao_da_pessoa"]
            dono = ("orgao", str(orgao)) if orgao is not None else ("pessoa", int(porta["pessoa_id"]))
            if dono[1] in (orgaos if dono[0] == "orgao" else pessoas):
                grupos.setdefault(dono, []).append(porta)
                sem_ordem += porta["ordem"] is None
        for portas in grupos.values():
            _gravar_ordem(con, portas)
    return sem_ordem


# 4. O job das 08:00

def corpo(cfg, con) -> int:
    return ordenar_pendentes(con)


def main(argv: list[str] | None = None) -> int:
    return base.executar(
        NOME, corpo, argv, descricao="o levantamento das 08:00: ordena as portas que a captura deixou sem ordem"
    )


if __name__ == "__main__":
    raise SystemExit(main())
