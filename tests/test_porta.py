"""O aceite da 3.6 (roadmap): a primeira captura de um órgão cria pelo menos uma porta antes de existir mensagem,
a ordem é a do Permaneo, e a porta seguinte abre depois de falha ou de 4 dias úteis sem resposta.

As portas são gravadas direto no banco de teste, como as fontes da fase 0 gravam (receita.carregar põe setor
institucional e origem receita, e ordem fica nula). Nada aqui usa rede. Nenhum nome de teste cita uma instância,
porque o caminho do tmp_path leva o nome do teste e a guarda leria a palavra."""
import datetime as dt


from contato import db
from contato.jobs import levantamento

CNPJ = "11111111000111"
OUTRO = "22222222000122"
SEGUNDA = "2026-11-30T09:12:00-03:00"  # uma segunda-feira


def _orgao(con, cnpj=CNPJ):
    con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte) VALUES (%s, '3106200', 'prefeitura', 'Prefeitura', 'receita_2026-10')",
                (cnpj,))


def _equipe(con, porta_id, endereco, setor, canal="email", cnpj=CNPJ):
    con.execute("INSERT INTO forma_de_contato (id, cnpj_orgao, canal, endereco, setor, origem) VALUES (%s, %s, %s, %s, %s, 'receita')",
                (porta_id, cnpj, canal, endereco, setor))


def _pessoa(con, pessoa_id, papel, cargo_ate=None, cnpj=CNPJ):
    con.execute("INSERT INTO pessoa (id, cnpj_orgao, nome, papel_publico, fonte, cargo_ate) VALUES (%s, %s, %s, %s, 'dom_amm', %s)",
                (pessoa_id, cnpj, f"Pessoa Exemplo {pessoa_id}", papel, cargo_ate))


def _pessoal(con, porta_id, pessoa_id, endereco, canal="email"):
    con.execute("INSERT INTO forma_de_contato (id, pessoa_id, canal, endereco, origem) VALUES (%s, %s, %s, %s, 'dom_amm')",
                (porta_id, pessoa_id, canal, endereco))


# 1. A primeira captura cria a porta, em ordem, antes de existir mensagem

def _captura(cnpj=CNPJ):
    """O corpo de uma captura como a da fase 0: o órgão, as portas de equipe da Receita e um secretário."""
    def corpo(cfg, con):
        with db.escrever(con):
            _orgao(con, cnpj)
            con.execute(
                "INSERT INTO forma_de_contato (cnpj_orgao, canal, endereco, setor, origem, fonte_url, lido_em) "
                "VALUES (%s, 'email', 'prefeitura@exemplopolis.mg.gov.br', 'institucional', 'receita', %s, %s)",
                (cnpj, "https://dados.gov.br/cnpj", db.agora_iso()),
            )
            con.execute("INSERT INTO forma_de_contato (cnpj_orgao, canal, endereco, setor, origem) VALUES (%s, 'telefone', '3133330000', "
                        "'institucional', 'receita')", (cnpj,))
            _pessoa(con, 7, "secretario", cnpj=cnpj)
            _pessoal(con, 99, 7, "secretaria.saude@exemplopolis.mg.gov.br")
        return 3
    return corpo


def _sem_rodada_das_oito(con):
    """A ordem saiu da rodada do leitor: nenhuma linha de runs do job levantamento."""
    return con.execute("SELECT COUNT(*) FROM historico_de_execucao_dos_programas_com_custo_e_erro WHERE job = 'levantamento'").fetchone()[0] == 0


# 2. A ordem do Permaneo


def test_mandato_com_fim_marcado_fica_no_degrau_do_papel():
    porta = {"id": 1, "pessoa_id": 4, "canal": "email", "setor": None, "papel_publico": "secretario",
             "cargo_ate": "2026-12-31"}
    assert levantamento.DEGRAUS[levantamento.degrau(porta, hoje="2026-12-30")] == "secretario"
    assert levantamento.DEGRAUS[levantamento.degrau(porta, hoje=dt.date(2026, 12, 31))] == "fora_do_cargo"


# 3. A porta seguinte abre depois de falha ou de 4 dias úteis sem resposta


# 3.1 Duas portas da mesma pessoa no mesmo canal: o levantamento e o envio decidem igual


# 4. Os dias úteis

