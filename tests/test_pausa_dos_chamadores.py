"""A pausa de 21/12/2026 para instalar o índice da busca de fora: os chamadores periódicos ficam em false.

Entrada: carga_mapa/terraform/variables.tf. O que acontece: o teste lê o padrão de cada chave e confere que o estado do
relógio de cada chamador vem dessa chave (e não de um valor fixo), para o git revert da pausa religar tudo. Saída: falha
quando uma das chaves volta a true sem o revert, ou quando um relógio perde a chave.
"""
import re
from pathlib import Path

TERRAFORM = Path(__file__).resolve().parents[1] / "carga_mapa" / "terraform"
VARIAVEIS = (TERRAFORM / "variables.tf").read_text(encoding="utf-8")

# chave -> arquivo onde o estado do relógio é lido dela
PAUSADAS = {
    "laco_ligado": "laco.tf",
    "leitor_pregao_concorrencia_inexigibilidade_ligado": "outras_modalidades.tf",
    "leitor_lento_contratos_ligado": "leitor_lento.tf",
    "comparacao_tce_mg_ligada": "tce_mg.tf",
    "conferencia_prorrogacao_ligada": "prorrogacao.tf",
    "leitura_do_modelo_ligada": "leitura_do_modelo.tf",
    "toque_compras_ligado": "compras_toque.tf",
}


def _padrao(chave):
    bloco = re.search(r'variable "%s" \{(.*?)\n\}' % chave, VARIAVEIS, re.DOTALL)
    assert bloco, chave
    return re.search(r"default\s*=\s*(true|false)", bloco.group(1)).group(1)


def test_as_sete_chaves_dos_chamadores_periodicos_nascem_em_false_e_a_do_historico_continua_false():
    for chave in (*PAUSADAS, "historico_contratos_ligado"):
        assert _padrao(chave) == "false", chave


def test_o_estado_de_cada_relogio_pausado_vem_da_chave_dele_sem_apagar_nada():
    for chave, arquivo in PAUSADAS.items():
        texto = (TERRAFORM / arquivo).read_text(encoding="utf-8")
        assert chave in texto, (chave, arquivo)
        assert re.search(r'state\s*=\s*[^\n]*\? "ENABLED" : "DISABLED"', texto), arquivo
