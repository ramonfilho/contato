"""Os assuntos de cada documento da compra e o objeto dela (contato/assuntos_do_documento.py, 25/12/2026).

Cada assunto tem aqui uma frase inventada que o traz. Os documentos inteiros vêm de tests/documentos_de_mentira.py."""
from __future__ import annotations

import pytest

from contato import assuntos_do_documento as assuntos
from tests import documentos_de_mentira as mentira

FRASES = {
    "edital": {
        "sessão pública e lances": "A abertura da sessão será às nove horas.",
        "impugnação e esclarecimento": "Qualquer pessoa pode impugnar os termos da disputa.",
        "quem pode participar": "Poderão participar as empresas do ramo.",
        "recurso": "A intenção de recorrer é registrada na hora.",
        "desclassificação": "Será desclassificada a oferta sem preço.",
        "empate": "Havendo empate, vale o sorteio.",
        "primeiro colocado": "O primeiro colocado manda os papéis.",
        "torna pública a compra": "O município torna público que comprará canecas.",
        "quem conduz": "O pregoeiro abre o certame.",
        "sistema eletrônico": "O acesso é por chave e senha.",
        "adjudicação": "O item é adjudicado ao vencedor.",
        "anexos do edital": "Integram este caderno os papéis abaixo.",
        "fala de si como edital": "Leia as condições deste Edital.",
    },
    "termo_de_referencia": {
        "modelo de execução": "4. Modelo de execução",
        "gestão do contrato": "O modelo de gestão está no quadro.",
        "medição e pagamento": "8. Critérios de medição",
        "seleção do fornecedor": "Forma e critérios de seleção",
        "fundamentação": "2. Fundamentação da contratação",
        "definição do objeto": "1. Definição do objeto",
        "dotação orçamentária": "A despesa corre pela dotação orçamentária da merenda.",
        "requisitos": "3. Requisitos da contratação",
        "fala de si como termo": "O presente Termo de Referência trata de canecas.",
        "obrigações": "6. Obrigações da contratada",
        "recebimento": "O recebimento provisório é na entrega.",
        "valor estimado": "O valor estimado é o da pesquisa.",
    },
    "estudo_tecnico": {
        "nome do estudo": "Estudo Técnico Preliminar",
        "levantamento de mercado": "4. Levantamento de mercado",
        "necessidade": "2. Descrição da necessidade",
        "contratações correlatas": "Não há contratações correlatas.",
        "parcelamento": "O parcelamento do objeto não encarece a compra.",
        "resultados": "10. Resultados pretendidos",
        "providências": "11. Providências a serem adotadas",
        "impacto ambiental": "12. Impactos ambientais",
        "viabilidade": "13. Declaração de viabilidade",
        "quantidades": "6. Estimativa das quantidades",
        "plano anual": "A compra está no PCA.",
        "solução escolhida": "5. Descrição da solução como um todo",
        "fala de si como estudo": "O presente Estudo trata de canecas.",
    },
    "minuta_de_contrato": {
        "primeiras cláusulas": "CLÁUSULA PRIMEIRA",
        "cláusulas do fim": "CLÁUSULA DÉCIMA",
        "celebração": "As partes celebram o que segue.",
        "foro": "Fica eleito o foro da cidade.",
        "testemunhas": "As testemunhas assinam abaixo.",
        "extinção": "A extinção do contrato é por escrito.",
        "fala de si como contrato": "O presente contrato vale por um ano.",
        "casos omissos": "Os casos omissos ficam com a secretaria.",
        "alteração": "Cabem termos aditivos.",
        "vinculação": "A vinculação é com o processo.",
        "representação": "Neste ato representada por seu sócio.",
    },
    "ata_de_registro_de_precos": {
        "fala de si como ata": "A presente ata vale por um ano.",
        "gerenciador": "O órgão gerenciador é a secretaria.",
        "cancelamento do registro": "O cancelamento do registro é por escrito.",
        "adesão": "A adesão à ata depende do gestor.",
        "preços registrados": "Os preços registrados estão no quadro.",
        "cadastro de reserva": "O cadastro de reserva está no fim.",
        "fornecedor registrado": "O fornecedor registrado entrega em dez dias.",
        "validade da ata": "A validade da ata é de um ano.",
    },
    "anexo": {
        "proposta": "Modelo de proposta",
        "razão social": "Razão social:",
        "declaração": "Declara que cumpre a lei.",
        "representante legal": "Nome do representante legal:",
        "validade da proposta": "Validade da proposta: sessenta dias.",
        "conta bancária": "Banco, conta e número:",
        "quem assina": "Assinatura do responsável",
        "papel timbrado": "Imprimir em papel timbrado.",
    },
}


def nomes(achados: int) -> list[tuple[str, str]]:
    return [(tipo, nome) for i, (tipo, nome, *_) in enumerate(assuntos._TODOS) if achados >> i & 1]


def test_cada_assunto_e_achado_na_frase_dele_com_ou_sem_acento_e_em_maiuscula():
    assert {tipo: set(frases) for tipo, frases in FRASES.items()} == {tipo: set(grupo) for tipo, grupo in assuntos.ASSUNTOS.items()}
    for tipo, frases in FRASES.items():
        for nome, frase in frases.items():
            for escrita in (frase, frase.upper()):
                assert (tipo, nome) in nomes(assuntos.assuntos_de(assuntos.dobra(escrita))), (tipo, nome, escrita)


def test_o_texto_sem_assunto_nenhum_nao_acha_nada():
    assert assuntos.assuntos_de("") == 0 and assuntos.assuntos_de(assuntos.dobra("O caderno verde ficou na mesa da escola.")) == 0


def test_a_tabela_tem_o_custo_de_todo_assunto_em_todo_tipo():
    """O assunto novo sem custo derruba a separação. scripts/gabarito_da_separacao.py aprende refaz a tabela."""
    custos = assuntos.custos()
    assert len(custos) == len(assuntos.TIPOS_DO_CORTE) and {len(linha) for linha in custos} == {assuntos.NUMERO_DE_ASSUNTOS}
    assert all(0 <= custo <= 1.41 for linha in custos for custo in linha)
    tabela = assuntos._tabela()["custo_do_assunto"]
    assert {tipo: set(linha) for tipo, linha in tabela.items()} == {tipo: {nome for _, nome, *_ in assuntos._TODOS} for tipo in assuntos.TIPOS_DO_CORTE}


@pytest.mark.parametrize("tipo, paginas", [("edital", mentira.edital()), ("termo_de_referencia", mentira.termo()), ("estudo_tecnico", mentira.estudo()),
                                           ("minuta_de_contrato", mentira.minuta()), ("ata_de_registro_de_precos", mentira.ata())])
def test_o_documento_inteiro_custa_menos_no_tipo_dele(tipo, paginas):
    achados = assuntos.assuntos_de(assuntos.dobra(" ".join(" ".join(paginas).split())))
    proprios = {t: assuntos.quantos_proprios(achados, t) for t in assuntos.COM_ASSUNTOS}
    assert max(proprios, key=proprios.__getitem__) == tipo
    custo = {t: sum(c for i, c in enumerate(assuntos.custos()[assuntos.TIPOS_DO_CORTE.index(t)]) if achados >> i & 1) for t in assuntos.COM_ASSUNTOS}
    assert min(custo, key=custo.__getitem__) == tipo


def test_so_o_edital_fala_de_si_como_edital():
    def fala(texto):
        return assuntos.fala_de_si_como_edital(assuntos.assuntos_de(assuntos.dobra(texto)))
    assert fala("As regras do presente Aviso") and fala("conforme este Edital")
    assert not fala("conforme o Edital do pregão") and not fala("O presente Termo")


# ---------- o objeto da compra

def test_o_arquivo_da_compra_traz_o_objeto_dela_e_o_de_outra_nao():
    texto = mentira.arquivo(mentira.termo())
    juntas, raras = assuntos.objeto_no_arquivo("Aquisição de canecas de louça esmaltada para as cantinas", texto)
    assert raras >= 3 and juntas == raras
    juntas, raras = assuntos.objeto_no_arquivo("Locação de guindaste hidráulico telescópico para terraplenagem", texto)
    assert raras >= 3 and juntas == 0


@pytest.mark.parametrize("objeto", [None, "", "Contratação de empresa para prestação de serviços", "123/2026"])
def test_o_objeto_sem_palavra_que_o_distinga_nao_diz_nada(objeto):
    assert assuntos.objeto_no_arquivo(objeto, mentira.arquivo(mentira.termo())) == (0, 0)


def test_as_palavras_do_objeto_tem_de_estar_perto_umas_das_outras():
    longe = "caneca " + "verde " * 100 + "louça " + "verde " * 100 + "esmaltada"
    assert assuntos.objeto_no_arquivo("caneca de louça esmaltada", longe) == (1, 3)
    assert assuntos.objeto_no_arquivo("caneca de louça esmaltada", "a caneca, que é de louça esmaltada") == (3, 3)


def test_a_palavra_que_a_digitacao_colou_nao_conta():
    texto = "caneca de louça esmaltada para uso da cantina"
    assert assuntos.objeto_no_arquivo("caneca de louçaesmaltada", texto) == (1, 1)
    assert assuntos.objeto_no_arquivo("caneca de porcelana", texto) == (1, 2)


def test_a_dobra_tira_o_acento_e_guarda_a_letra_dos_outros_alfabetos():
    assert assuntos.dobra("Licitação Nº 1 – ÓRGÃO") == "licitacao nº 1 – orgao" and assuntos.dobra("Ω e α") == "ω e α"
