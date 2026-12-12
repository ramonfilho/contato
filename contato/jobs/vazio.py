"""A rodada vazia (roadmap 1.8): não chama modelo, não envia nada e não lê rede.

Ela prova o caminho inteiro do launchd até o banco: a guarda de instância, o arquivo PAUSADO e a linha
em historico_de_execucao_dos_programas_com_custo_e_erro, que a visão heartbeat lê como batimento. Até 11/11/2026 era o job do rótulo com.bringdata.venda-batimento,
às 06:50 de todo dia, chamado por scripts/rodada.sh. Desde então o job do Mac está desligado, e a mesma linha sai
da operação batimento da Lambda contato-venda-banco, pelo agendamento contato-venda-batimento da AWS.

    python -m contato.jobs.vazio --instancia venda
"""
from __future__ import annotations

from contato.jobs import base

NOME = "vazio"


def corpo(cfg, con) -> int:
    """Nada a tratar: o molde grava a linha de historico_de_execucao_dos_programas_com_custo_e_erro sozinho."""
    return 0


def main(argv: list[str] | None = None) -> int:
    return base.executar(NOME, corpo, argv, descricao="a rodada vazia, que so grava a linha de historico_de_execucao_dos_programas_com_custo_e_erro")


if __name__ == "__main__":
    raise SystemExit(main())
