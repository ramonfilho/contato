"""O leitor de assinaturas do PNCP (contato/fontes/pncp_assinatura.py): a regra contra 10 editais reais, o e-mail de
licitação, a rede com nova tentativa e consulta fatiada, a janela do modelo com resposta simulada e a gravação no banco.

Os 10 arquivos de tests/fixtures/pncp/ são só a janela de texto de cada edital (o bloco de assinatura e as linhas com
e-mail), tirada dos editais que o PNCP publicou e que foram baixados em 17/10/2026, de 10 prefeituras de MG com formatos
diferentes. CPF, telefone e número da OAB foram trocados por marcas. A resposta certa de cada um foi lida à mão no PDF.
Estes 10 editais serviram para escrever a regra (os comentários do leitor citam Itapagipe e Nova Serrana), e por isso o
acerto deles é medida dentro da amostra. A medida fora da amostra (44 editais lidos depois do último ajuste) está no
relato da entrega.
"""
import http.client
import io
import json
import logging
import re
import ssl
import urllib.error
import urllib.parse
import zipfile
from datetime import date
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest

from contato.fontes import comum
from contato.fontes import pncp_assinatura as p

FIXTURES = Path(__file__).parent / "fixtures" / "pncp"

# A leitura à mão de cada edital: (nome, cargo, papel) de quem assina, e o e-mail de licitação (None quando o edital não
# publica um). Poços de Caldas: o assessor jurídico assina como "Assessoramento jurídico - Sérgio Carlos Pereira", com o
# cargo duas linhas abaixo, depois da OAB. O único contato de licitação de Poços de Caldas é projetospmpc@gmail.com, que o
# edital dá como contato do pregoeiro, citado pelo nome na mesma frase: é endereço gratuito sem licitação, pregão, compras
# ou contratos no próprio endereço, e por isso não vira porta do órgão com setor licitacao (o gabarito é None desde
# 29/10). Santa Bárbara e Andrelândia não publicam e-mail de licitação no edital, e os gmail de Santa Bárbara são da
# secretaria de proteção social e da defesa civil.
GABARITO = {
    "andrelandia_2026_98": ([("Adeodata Kenea Leite dos Santos", "Secretário(a) Municipal de Saúde", "secretario")], None),
    "brumadinho_2026_110": ([("Cinthya Mara Gonçalves Pedrosa", "Secretária Municipal de Saúde", "secretario")],
                            "licitacao@brumadinho.mg.gov.br"),
    "caratinga_2026_210": ([("Valdenice Gomes de Souza Matias", "Agente de Contratação", "servidor")],
                           "licitacao@caratinga.mg.gov.br"),
    "felisburgo_2026_39": ([("Ideuvan de Souza Avelar", "AUTORIDADE COMPETENTE", "servidor")],
                           "licitacao@felisburgo.mg.gov.br"),
    "itapagipe_2026_19": ([("Nagila Andrade Maluf Garcia", "Secretária Municipal de Desenvolvimento Social", "secretario")],
                          "licitacao@itapagipe.mg.gov.br"),
    "nova_serrana_2026_232": ([("Fabio José de Oliveira", "Prefeito Municipal", "prefeito")], "licitacao@novaserrana.mg.gov.br"),
    "oliveira_fortes_2025_140": ([("Cheila de Carvalho Cantarino", "Secretária de Saúde", "secretario"),
                                  ("Silmar José Dias", "Prefeito municipal", "prefeito")], "licitacao@oliveirafortes.mg.gov.br"),
    "pocos_de_caldas_2026_156": ([("Marciel Moreira Félix", "Pregoeiro / agente de contratação", "servidor"),
                                  ("Sérgio Carlos Pereira", "Procurador Municipal", "procurador")], None),
    "santa_barbara_2026_172": ([("Simone do Rosário Germano", "Secretária Municipal de Administração Pública", "secretario"),
                                ("Larissa S. Barbosa Messias",
                                 "Secretária Municipal de Desenvolvimento, Mobilização e Proteção Social", "secretario")], None),
    "santo_antonio_do_monte_2026_194": ([("Maria Aparecida de Oliveira", "Diretora de Licitações e Contratos", "diretor")],
                                        "licitacao@samonte.mg.gov.br"),
}


def _texto(nome):
    return (FIXTURES / f"{nome}.txt").read_text(encoding="utf-8")


def _chave(nome, cargo, papel):
    return comum.sem_acento(nome), comum.sem_acento(cargo), papel


def _acertou(nome):
    lidas = {_chave(a.nome, a.cargo, a.papel) for a in p.ler_assinaturas(_texto(nome))}
    return lidas == {_chave(*certa) for certa in GABARITO[nome][0]}


# --- aceite 1: 10 editais, pelo menos 7 assinaturas certas -------------------------------------------------------------


def test_aceite_pelo_menos_7_dos_10_editais_com_a_assinatura_certa():
    assert sorted(f.stem for f in FIXTURES.glob("*.txt")) == sorted(GABARITO)
    certos = [nome for nome in GABARITO if _acertou(nome)]
    print(f"assinaturas certas: {len(certos)} de {len(GABARITO)}")
    assert len(certos) >= 7


@pytest.mark.parametrize("nome", sorted(GABARITO))
def test_cada_edital_como_lido_a_mao(nome):
    assert _acertou(nome), [(a.nome, a.cargo, a.papel) for a in p.ler_assinaturas(_texto(nome))]


@pytest.mark.parametrize("nome", sorted(GABARITO))
def test_email_de_licitacao_de_cada_edital(nome):
    texto = _texto(nome)
    cidade = nome.rsplit("_", 2)[0].replace("_", " ")
    como_no_job = p.email_licitacao(texto, nomes=[a.nome for a in p.ler_assinaturas(texto)], cidade=cidade)
    assert como_no_job == p.email_licitacao(texto) == GABARITO[nome][1]


def test_pocos_de_caldas_pula_o_gmail_do_pregoeiro():
    leitura = p.ler_email_licitacao(_texto("pocos_de_caldas_2026_156"))
    assert leitura.endereco is None and leitura.pulados == {"projetospmpc@gmail.com": "gratuito_sem_sinal"}


def test_os_10_cidades_sao_diferentes_e_as_janelas_sao_pequenas_e_sem_dado_pessoal():
    cidades = {nome.rsplit("_", 2)[0] for nome in GABARITO}
    assert len(cidades) == 10
    for arquivo in FIXTURES.glob("*.txt"):
        texto = arquivo.read_text(encoding="utf-8")
        assert len(texto.encode("utf-8")) < 4096, arquivo.name
        assert not re.search(r"\d{3}\.\d{3}\.\d{3}-\d{2}|\d{11}", texto), arquivo.name
        assert not re.search(r"\(?\d{2,3}\)?\s?9?\d{4}[\s-]?\d{4}", texto), arquivo.name


# --- a regra, caso a caso ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("cargo, papel", [
    ("Prefeito Municipal", "prefeito"), ("PREFEITA MUNICIPAL", "prefeito"), ("Vice-Prefeito", "vice"),
    ("Chefe de Gabinete", "chefe_gabinete"), ("Secretário(a) Municipal de Saúde", "secretario"),
    ("SECRETÁRIA DE EDUCAÇÃO", "secretario"), ("Secretario Municipal de Obras", "secretario"),
    ("Controlador Interno", "controlador"), ("Procuradora Geral do Município", "procurador"), ("Procurador Geral", "procurador"),
    ("Diretora de Compras", "diretor"), ("Presidente da Câmara", "vereador"), ("Pregoeira", "servidor"),
    ("Coordenador de Licitações", "servidor"), ("Contador", "servidor"), ("Assessora Jurídica", "servidor"),
    ("SECRETARIA MUNICIPAL DE MEIO AMBIENTE", None), ("Responsável por Editais", "servidor"),
    ("Órgão Requisitante", "servidor"),
    ("Secretaria Municipal de Saúde", None), ("Controladoria Geral", None), ("Assessoramento jurídico", None),
    ("Rua das Flores, 10", None), ("", None),
])
def test_papel_do_cargo(cargo, papel):
    assert p.papel_do_cargo(cargo) == papel


@pytest.mark.parametrize("linha, papel", [
    ("SECRETARIA MUNICIPAL DE MEIO AMBIENTE", "secretario"), ("Secretaria de Desenvolvimento Social", "secretario"),
    ("Divisão de Licitações e Contratos", "servidor"), ("Prefeito Municipal", "prefeito"), ("Secretaria", None),
    ("secretaria municipal de saúde, conforme o termo", None), ("Rua das Flores, 10", None),
])
def test_cargo_logo_abaixo_do_nome_aceita_a_pasta(linha, papel):
    assert p.cargo_depois_do_nome(linha) == papel


@pytest.mark.parametrize("linha, esperado", [
    ("Maria Aparecida de Oliveira", True), ("CINTHYA MARA GONÇALVES PEDROSA", True), ("Larissa S. Barbosa Messias", True),
    ("Prefeito Municipal", False), ("PREFEITURA MUNICIPAL DE FELISBURGO", False), ("Maria", False),
    ("Assessoramento jurídico", False), ("SANTO ANTÔNIO DO MONTE – MG", False), ("Fulano 123 da Silva", False),
    ("Agente de Contratação", False), ("Atenciosamente", False), ("Administração e Finanças", False),
    ("Obras e Serviços", False), ("Fiscal Administrativa", False), ("Advº CARLOS ALBERTO LEMES", True),
    # as pastas que passavam por nome até 29/10 (a de Presidente Olegário gravou uma pessoa que não existe)
    ("Coordenação de Tecnologia", False), ("Assessoria de Comunicação", False), ("Superintendência de Tecnologia", False),
    ("Recursos Humanos", False), ("Vigilância Sanitária", False), ("Atenção Básica", False), ("Defesa Civil", False),
    ("Geraldo Centeno Receitas", True), ("Urbano Ferreira Lima", True), ("Desenvolvimento Urbano", False),
    # o setor e a plataforma perto do e-mail, que passavam por nome até a medição ao vivo de 29/10
    ("Seção de Licitações", False), ("AMM LICITA", False),
])
def test_eh_nome(linha, esperado):
    assert p.eh_nome(linha) is esperado


def test_nome_em_caixa_alta_fica_legivel_e_o_resto_como_veio():
    assert p.nome_legivel("CINTHYA MARA GONÇALVES DE PEDROSA") == "Cinthya Mara Gonçalves de Pedrosa"
    assert p.nome_legivel("Larissa S. Barbosa") == "Larissa S. Barbosa"
    assert p.nome_legivel("Advº CARLOS ALBERTO LEMES") == "Carlos Alberto Lemes"


def test_nome_e_cargo_na_mesma_linha_e_bloco_sem_data():
    texto = "texto do edital\n\n____________________\nJoão Pereira da Costa - Prefeito Municipal\n\nANEXO I\n"
    assert [(a.nome, a.papel) for a in p.ler_assinaturas(texto)] == [("João Pereira da Costa", "prefeito")]


def test_casos_da_rodada_ao_vivo_de_29_10():
    # Varjão de Minas: o cargo vem em cima do nome
    texto = "Varjão de Minas-MG, 08 de setembro de 2026\nPregoeira\nStéfane Rodrigues Souto\nPrefeitura de Varjão de Minas\n"
    assert [(a.nome, a.papel) for a in p.ler_assinaturas(texto)] == [("Stéfane Rodrigues Souto", "servidor")]
    # Rosário da Limeira: espaço de largura zero no fim do nome, e o nome da cidade em cima de uma linha de prosa
    texto = ("Rosário da Limeira-MG, 23 de outubro de 2026\n_____________\u200b\nMaria Eduarda da Silva Freitas\u200b\n"
             "Secretário Municipal de Saúde\n")
    assert [a.nome for a in p.ler_assinaturas(texto)] == ["Maria Eduarda da Silva Freitas"]
    prosa = "texto\n____________\nRosário da Limeira\nrecorrida até que sobrevenha decisão final da autoridade competente.\n"
    assert p.ler_assinaturas(prosa) == []
    cidade = [p.Assinatura("Rosário da Limeira", "Prefeito", "prefeito"), p.Assinatura("Ana Lima Reis", "Prefeito", "prefeito")]
    assert [a.nome for a in p.sem_nome_da_cidade(cidade, "ROSARIO DA LIMEIRA")] == ["Ana Lima Reis"]
    # o nome de outra cidade da UF também sai quando a lista vem (Belo Horizonte e Sete Lagoas têm a forma de nome)
    outras = [p.Assinatura("Belo Horizonte", "Gerente", "servidor"), p.Assinatura("Sete Lagoas", "Gerente", "servidor"),
              p.Assinatura("Ana Lima Reis", "Prefeito", "prefeito")]
    assert p.eh_nome("Belo Horizonte") and p.eh_nome("Sete Lagoas")
    cidades_uf = frozenset(comum.sem_acento(c) for c in ("Belo Horizonte", "Sete Lagoas", "Abaeté"))
    assert [a.nome for a in p.sem_nome_da_cidade(outras, "Abaeté", cidades_uf)] == ["Ana Lima Reis"]
    # Pimenta: o documento é o termo de homologação, sem data, com linha de traço em cima do nome
    texto = "TOTAL GERAL 567.000.0000\n\n------------------------------\nGEOVANIO GUALBERTO MACEDO\nPREFEITO\n"
    assert [(a.nome, a.papel) for a in p.ler_assinaturas(texto)] == [("Geovanio Gualberto Macedo", "prefeito")]


def test_casos_da_rodada_ao_vivo_de_40_prefeituras():
    # Inimutaba: o PDF parte o mês com um espaço
    texto = "Inimutaba/MG, 02 de o utubro de 2026.\n   ARETUZA SILVA CHAVES\n   Pregoeira\n"
    assert [(a.nome, a.papel) for a in p.ler_assinaturas(texto)] == [("Aretuza Silva Chaves", "servidor")]
    # Diamantina: o carimbo da assinatura digital cai na mesma linha da data
    texto = ("Diamantina, 26 de outubro de 2026.      CARLOS AUGUSTO CARLOS AUGUSTO\n"
             "                    MEIRA:[CPF] MEIRA:[CPF]\n   Carlos Augusto Meira\n   Pregoeiro Municipal\n")
    assert [(a.nome, a.cargo) for a in p.ler_assinaturas(texto)] == [("Carlos Augusto Meira", "Pregoeiro Municipal")]
    # Formiga: o cargo em caixa alta sem o acento
    texto = "Formiga, 23 de outubro de 2026.\n____________\nDÊNIO GARCIA SILVA DE OLIVEIRA\nSECRETARIA MUNICIPAL DE MEIO AMBIENTE\n"
    assert [(a.nome, a.papel) for a in p.ler_assinaturas(texto)] == [("Dênio Garcia Silva de Oliveira", "secretario")]
    # Barbacena: quem assina o edital é a responsável por editais, antes do termo de referência
    texto = ("Barbacena, 26 de outubro de 2026\n  Maria Aparecida Eugênia\n  Responsável por Editais\n"
             "  Departamento de Licitações\nANEXO 01 – TERMO DE REFERÊNCIA\n")
    assert [(a.nome, a.papel) for a in p.ler_assinaturas(texto)] == [("Maria Aparecida Eugênia", "servidor")]
    # Minduri: duas colunas com o nome e o cargo partidos em linhas, a regra não inventa pessoa e o caso vai ao modelo
    texto = ("              Minduri, 26 DE OUTUBRO de 2026.\n\n"
             "   Fabiola Alves Santos de\n"
             "           Oliveira                                     Sandra Helena do Carmo\n"
             "   Secretaria Municipal de                              Rodrigues\n"
             "  Administração e Finanças\n"
             "                                                        Secretária Municipal de\n"
             "                                                        Cultura, Meio Ambiente,\n"
             "                          Marcos Ailton Pereira\n"
             "                          Secretaria Municipal de\n"
             "                          Obras e Serviços\n")
    assert p.ler_assinaturas(texto) == []
    # uma frase de prosa que termina em data não é a linha da data do bloco
    assert p.ancoras("contado da data do orçamento estimado, em 03/09/2026.\nFormiga, 23 de outubro de 2026.") == [1]


def test_casos_da_segunda_amostra_ao_vivo():
    # Araçaí: duas assinaturas lado a lado não grudam os nomes
    texto = ("Araçaí, 26 de Outubro de 2026.\n"
             "   Márcio Gonzaga Dias de Oliveira                          Carlos Rodolfo Pereira\n"
             "   Prefeito Municipal                              Sub Procurador do Município\n")
    assert [(a.nome, a.cargo) for a in p.ler_assinaturas(texto)] == [
        ("Márcio Gonzaga Dias de Oliveira", "Prefeito Municipal"), ("Carlos Rodolfo Pereira", "Sub Procurador do Município")]
    # Itambé: a linha em branco entre a fileira dos nomes e a dos cargos
    texto = ("Itambé do Mato Dentro, 23 de outubro de 2026.\n"
             "Cleidileny Aparecida Chaves                               Edilane Morais da Silva\n\n"
             "AUTORIDADE COMPETENTE                                     Chefe de div. compras licit. e Almoxarifado\n")
    assert [a.nome for a in p.ler_assinaturas(texto)] == ["Cleidileny Aparecida Chaves", "Edilane Morais da Silva"]
    # Alfenas: o cargo que termina em "DE" continua na linha de baixo, em cada coluna
    texto = ("Alfenas, 27 de outubro de 2026\n"
             "______________________________          ____________________________\n"
             "THAYS ALEXANDRE SALLES                  ANDREA DE SOUZA\n"
             "SECRETÁRIA MUN. DE                      SECRETÁRIA MUNICIPAL DE\n"
             "EDUCAÇÃO                                SAÚDE\n")
    assert [(a.nome, a.cargo) for a in p.ler_assinaturas(texto)] == [
        ("Thays Alexandre Salles", "SECRETÁRIA MUN. DE EDUCAÇÃO"), ("Andrea de Souza", "SECRETÁRIA MUNICIPAL DE SAÚDE")]
    # Ibertioga: o rótulo com dois-pontos vale para os nomes de baixo
    texto = ("Ibertioga, 21 de outubro de 2026.\nPregoeira:\n_____________\nÉllen Araújo Chaves\nEquipe de Apoio:\n"
             "______________          ______________\nMaira Juçana de Paula Krambeck          Huesley Jonas Filho\n")
    assert [(a.nome, a.cargo) for a in p.ler_assinaturas(texto)] == [
        ("Éllen Araújo Chaves", "Pregoeira"), ("Maira Juçana de Paula Krambeck", "Equipe de Apoio"),
        ("Huesley Jonas Filho", "Equipe de Apoio")]
    # Três Pontas: o carimbo do Foxit não conta como prosa, e a divisão embaixo do nome é o cargo
    carimbo = "GABRIELA\nND: C=BR, O=ICP-Brasil, OU=\nFELIX\nOU=AC Multipla, CN=\nGABRIELA FELIX\nRazão: Eu sou o autor deste\n"
    texto = ("Três Pontas, 26 de outubro de 2026.\n" + carimbo + "documento\nLocalização:\nGabriela Felix Santos\n"
             "Divisão de Licitações e Contratos\n")
    assert [(a.nome, a.papel) for a in p.ler_assinaturas(texto)] == [("Gabriela Felix Santos", "servidor")]
    # Ouro Branco: sem data e sem linha de assinatura, as linhas curtas antes do título ANEXO I
    corpo = "cláusula do edital com texto comprido que ocupa a linha inteira e passa de cem caracteres, como no corpo do texto\n"
    texto = (corpo * 10 + "\n\nHeraldo Belini Soares de Mello\nSecretário Municipal de Saúde\n\n\n20\n"
             "Secretaria Municipal de Administração\n\n\n\nANEXO I – RELAÇÃO DOS ITENS DA LICITAÇÃO\n" + corpo * 10)
    assert [a.nome for a in p.ler_assinaturas(texto)] == ["Heraldo Belini Soares de Mello"]


def test_casos_da_terceira_amostra_ao_vivo():
    # Pará de Minas: a portaria na linha do cargo, e Virginópolis: "do Município de" na linha do cargo
    texto = ("Pará de Minas/MG, 23 de outubro de 2026.\nAnderson José Guimarães Viana\n"
             "Pregoeiro designado pela Portaria nº 24.965/2026\nJosué Arruda dos Santos\n"
             "Prefeito do Município de Virginópolis/MG\n")
    assert [(a.nome, a.cargo, a.papel) for a in p.ler_assinaturas(texto)] == [
        ("Anderson José Guimarães Viana", "Pregoeiro", "servidor"), ("Josué Arruda dos Santos", "Prefeito", "prefeito")]
    # Itaúna: "Pref. Mun. de Itaúna" no cabeçalho não é pessoa
    assert not p.eh_nome("Pref. Mun. de Itaúna")
    # Patos de Minas: agente de qualquer coisa é servidor
    assert p.papel_do_cargo("Agente de Administração I") == "servidor"
    # Juiz de Fora e Barão de Cocais: a data é "data da assinatura eletrônica"
    assert p.ancoras("texto\n    Juiz de Fora-MG, data da assinatura eletrônica,\nBarão de Cocais/MG, data da assinatura.") == [1, 2]
    # Rio Piracicaba: sete secretários em sequência cabem no bloco
    pastas = ["Saúde", "Educação", "Obras", "Cultura", "Esporte", "Turismo", "Fazenda"]
    linhas = "".join(f"_________________\nFulano {nome} da Silva\nSecretário Municipal de {pasta}\n\n"
                     for nome, pasta in zip(["Alves", "Barros", "Campos", "Dias", "Esteves", "Farias", "Gomes"], pastas))
    assert len(p.ler_assinaturas("Rio Piracicaba-MG, 26 de outubro de 2026.\n25\n" + linhas)) == 7
    # Virginópolis: "LICITAÇÃO@virginopolis..." não vira o endereço "o@virginopolis..."
    assert p.email_licitacao("Tel: (33) 3031-0001- E-mail: LICITAÇÃO@virginopolis.mg.gov.br\nlicitação e pregão") is None


def test_sem_bloco_de_assinatura_a_regra_devolve_vazio():
    assert p.ler_assinaturas("Belo Horizonte, 10 de outubro de 2026.\n\nO pregão será conduzido pelo agente.\n" * 3) == []
    assert p.ancoras("Abaeté/MG, 1º de outubro de 2026\nlinha\nAbaeté, 01/10/2026.") == [0, 2]


# --- o e-mail -------------------------------------------------------------------------------------------------------------


def test_email_de_plataforma_e_sem_sinal_nao_entra():
    texto = ("Dúvidas pelo suporte@portaldecompraspublicas.com.br\nE-mail: contato@abaete.mg.gov.br\n"
             "Nota fiscal para compras@abaete.mg.gov.br, com o pagamento")
    assert p.email_licitacao(texto) is None
    assert p.email_licitacao(texto + "\nImpugnações ao pregoeiro: cpl@abaete.mg.gov.br.") == "cpl@abaete.mg.gov.br"


@pytest.mark.parametrize("texto, nomes, pulado", [
    # o nome da pregoeira na mesma linha do endereço
    ("Pregoeira: Maria Souza Lima, e-mail maria.souza@abadia.mg.gov.br", (), ("maria.souza@abadia.mg.gov.br", "pessoal")),
    # o nome de exemplo e o primeiro nome comum, mesmo sem o nome no texto
    ("Dúvidas sobre a licitação com o pregoeiro: fulanodetal@hotmail.com", (), ("fulanodetal@hotmail.com", "pessoal")),
    ("Licitação: joaosilva.pregoeiro@gmail.com", (), ("joaosilva.pregoeiro@gmail.com", "pessoal")),
    # o primeiro nome de quem assina o edital, num gmail (o caso de Capitólio na amostra de 22 e 23/10)
    ("Esclarecimentos sobre a licitação pelo e-mail dirceu.cap@gmail.com", ("Dirceu Amaral Lopes",),
     ("dirceu.cap@gmail.com", "pessoal")),
    # o mesmo nome num endereço da prefeitura
    ("Esclarecimentos sobre a licitação: dirceu@abadia.mg.gov.br", ("Dirceu Amaral Lopes",),
     ("dirceu@abadia.mg.gov.br", "pessoal")),
    # sem o nome, o endereço sem forma de caixa de setor também fica de fora
    ("Esclarecimentos sobre a licitação: dirceu@abadia.mg.gov.br", (), ("dirceu@abadia.mg.gov.br", "sem_forma_de_setor")),
    # gmail de setor sem licitação, pregão, compras ou contratos no endereço
    ("Dúvidas sobre a licitação com o agente de contratação: projetospmabadia@gmail.com", (),
     ("projetospmabadia@gmail.com", "gratuito_sem_sinal")),
    # gmail com o desenho "nome.cargo", com um nome que não está na lista de primeiros nomes
    ("A impugnação sobre a licitação vai pelo e-mail otavio.licitaabadia@gmail.com", (),
     ("otavio.licitaabadia@gmail.com", "pessoal")),
])
def test_email_de_pessoa_ou_gratuito_sem_sinal_nao_vira_porta_do_orgao(texto, nomes, pulado):
    leitura = p.ler_email_licitacao(texto, nomes=nomes, cidade="Abadia dos Dourados")
    assert leitura.endereco is None and leitura.pulados == dict([pulado])


@pytest.mark.parametrize("texto, esperado", [
    ("Pregoeira: Maria Souza Lima. Dúvidas sobre a licitação: licitacao@abadia.mg.gov.br", "licitacao@abadia.mg.gov.br"),
    ("Impugnações ao pregoeiro pelo e-mail licitacoes.pmabadia@gmail.com", "licitacoes.pmabadia@gmail.com"),
    ("Esclarecimentos sobre a licitação: administracao@abadia.mg.gov.br", "administracao@abadia.mg.gov.br"),
    ("Agente de contratação: comprasabadia@gmail.com", "comprasabadia@gmail.com"),
    # o setor e a plataforma na linha do endereço não são nome de pessoa (Andradas e Luisburgo na medição de 29/10)
    ("Informações na Seção de Licitações, e-mail licitacoes@abadia.mg.gov.br", "licitacoes@abadia.mg.gov.br"),
    ("Impugnação pela plataforma AMM LICITA ou pelo e-mail licitacao@abadia.mg.gov.br", "licitacao@abadia.mg.gov.br"),
])
def test_email_de_setor_entra_mesmo_com_nome_em_volta(texto, esperado):
    assert p.email_licitacao(texto, nomes=["Maria Souza Lima"], cidade="Abadia dos Dourados") == esperado


@pytest.mark.parametrize("endereco, nomes, cidade, esperado", [
    ("maria.souza@abadia.mg.gov.br", (), "", True), ("rsouza@abadia.mg.gov.br", ("Rafael Souza Dias",), "", True),
    ("licitacao@mariana.mg.gov.br", (), "Mariana", False), ("pmmariana.compras@gmail.com", (), "Mariana", False),
    ("licitacao@abadia.mg.gov.br", ("Abadia dos Dourados",), "Abadia dos Dourados", False),
    ("setorcomprasfeliz@gmail.com", (), "Felisburgo", False), ("cpl@pm.mg.gov.br", ("Cinthya Mara Pedrosa",), "", False),
    ("licitacoes@abadia.mg.gov.br", ("Seção de Licitações",), "", False),
    # em domínio gratuito, um pedaço com sinal de licitação ao lado de uma palavra sem sinal de setor é "nome.cargo"
    ("otavio.licitacao@gmail.com", (), "", True), ("licitacao.pmsjdr@gmail.com", (), "", False),
    ("licita.pabadia@gmail.com", (), "Abadia dos Dourados", False), ("licitacao.saude@gmail.com", (), "", False),
    # o limite: no domínio da prefeitura, sem o nome no texto e fora da lista de primeiros nomes, o endereço passa
    ("otavio.licitacao@abadia.mg.gov.br", (), "", False),
])
def test_parece_pessoal(endereco, nomes, cidade, esperado):
    assert p.parece_pessoal(endereco, nomes, cidade) is esperado


# --- a rede ---------------------------------------------------------------------------------------------------------------


def test_espera_dobra_a_cada_tentativa_com_teto():
    assert [p.espera(n, sorteio=lambda: 0.0) for n in (1, 2, 3, 4, 5, 6, 7)] == [2, 4, 8, 16, 32, 60, 60]
    assert p.espera(1, sorteio=lambda: 1.0) == 2.5


class Abridor:
    """Responde cada URL com a próxima reação da fila dela (exceção para levantar, ou bytes), e conta os pedidos."""

    def __init__(self, reacoes):
        self.reacoes = {url: list(fila) for url, fila in reacoes.items()}
        self.urls = []

    def __call__(self, url, limite_s, maximo_bytes):
        self.urls.append(url)
        reacao = self.reacoes[url].pop(0) if len(self.reacoes[url]) > 1 else self.reacoes[url][0]
        if isinstance(reacao, BaseException):
            raise reacao
        return 200, reacao


def _rede(abrir, **extra):
    esperas = []
    return p.Rede(abrir=abrir, dormir=esperas.append, sorteio=lambda: 0.0, **extra), esperas


def test_queda_de_conexao_tenta_de_novo_com_espera_crescente():
    url = "https://pncp.gov.br/x"
    abrir = Abridor({url: [ConnectionResetError(54, "Connection reset by peer"),
                           http.client.RemoteDisconnected("Remote end closed connection without response"),
                           http.client.IncompleteRead(b"{"), b'{"ok"', TimeoutError("timed out"),
                           b'{"ok": 1}']})
    rede, esperas = _rede(abrir)
    resposta = rede.json(url)
    assert resposta.dado == {"ok": 1} and resposta.tentativas == 6
    assert esperas == [2, 4, 8, 16, 32]
    assert rede.tentativas_extra == 5 and rede.falhas == 0
    assert rede.erros == {"ConnectionResetError": 1, "RemoteDisconnected": 1, "IncompleteRead": 1, "JSONDecodeError": 1,
                          "TimeoutError": 1}


def test_http_503_tenta_de_novo_e_404_nao():
    erro = lambda codigo: urllib.error.HTTPError("u", codigo, "x", {}, io.BytesIO(b""))  # noqa: E731
    rede, esperas = _rede(Abridor({"a": [erro(503), b"[]"], "b": [erro(404)]}))
    assert rede.json("a").tentativas == 2
    with pytest.raises(urllib.error.HTTPError):
        rede.json("b")
    assert esperas == [2]


def test_tls_que_cai_no_meio_do_corpo_tenta_de_novo_e_certificado_recusado_nao():
    rede, esperas = _rede(Abridor({"u": [ssl.SSLEOFError(8, "EOF occurred in violation of protocol"), b'{"ok": 1}'],
                                   "c": [ssl.SSLCertVerificationError(1, "certificate verify failed")]}))
    assert rede.json("u").tentativas == 2 and rede.erros == {"SSLEOFError": 1}
    with pytest.raises(ssl.SSLCertVerificationError):
        rede.json("c")
    assert esperas == [2]


def test_todas_as_tentativas_caem_e_a_falha_diz_quantas():
    rede, esperas = _rede(Abridor({"u": [ConnectionResetError("reset")]}), tentativas=4)
    with pytest.raises(p.FalhaDeRede) as erro:
        rede.pedir("u")
    assert erro.value.tentativas == 4 and isinstance(erro.value.ultimo, ConnectionResetError)
    assert esperas == [2, 4, 8] and rede.falhas == 1


def test_pausa_de_cortesia_entre_pedidos_e_arquivo_grande():
    rede, esperas = _rede(Abridor({"u": [b"1"], "g": [p.ArquivoGrande("g")]}), pausa_s=0.5)
    rede.pedir("u")
    rede.pedir("u")
    assert esperas == [0.5]
    with pytest.raises(p.ArquivoGrande):
        rede.pedir("g")


# --- a consulta fatiada por datas -----------------------------------------------------------------------------------------


class Consulta:
    """A API de consulta falsa: uma compra por dia e por modalidade, 2 por página. A janela maior que `cai_acima` dias cai
    sempre com connection reset, e o dia em `dias_mortos` cai sempre."""

    def __init__(self, cai_acima=99, dias_mortos=(), arquivos=None, documentos=None):
        self.cai_acima, self.dias_mortos = cai_acima, set(dias_mortos)
        self.arquivos, self.documentos = arquivos or {}, documentos or {}
        self.compras = {}  # dia: [compras]

    def __call__(self, url, limite_s, maximo_bytes):
        if url.startswith(p.URL_CONSULTA):
            q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
            de, ate = date.fromisoformat(_iso(q["dataInicial"])), date.fromisoformat(_iso(q["dataFinal"]))
            if (ate - de).days + 1 > self.cai_acima or any(de <= d <= ate for d in self.dias_mortos):
                raise ConnectionResetError(54, "Connection reset by peer")
            itens = [c for d, lista in sorted(self.compras.items()) if de <= d <= ate for c in lista
                     if c["modalidadeId"] == int(q["codigoModalidadeContratacao"])]
            pagina, tamanho = int(q["pagina"]), 2
            paginas = max(1, -(-len(itens) // tamanho))
            corpo = {"data": itens[(pagina - 1) * tamanho:pagina * tamanho], "totalPaginas": paginas if itens else 0,
                     "totalRegistros": len(itens)}
            return 200, json.dumps(corpo).encode() if itens else b""
        if url.endswith("/arquivos"):
            return 200, json.dumps(self.arquivos.get(url, [])).encode()
        return 200, self.documentos[url]


def _iso(aaaammdd):
    return f"{aaaammdd[:4]}-{aaaammdd[4:6]}-{aaaammdd[6:]}"


def _compra(cnpj, dia, seq, modalidade=6):
    return {"orgaoEntidade": {"cnpj": cnpj}, "anoCompra": dia.year, "sequencialCompra": seq, "modalidadeId": modalidade,
            "dataPublicacaoPncp": f"{dia.isoformat()}T10:00:00", "numeroControlePNCP": f"{cnpj}-1-{seq:06d}/{dia.year}"}


def test_janela_que_cai_e_partida_ao_meio_ate_vir_tudo():
    api = Consulta(cai_acima=2)
    for n in range(1, 15):
        api.compras[date(2026, 10, n)] = [_compra("18000001000101", date(2026, 10, n), n)]
    rede, _ = _rede(api, tentativas=2)
    coleta = p.consultar(rede, date(2026, 10, 1), date(2026, 10, 14), 6, "MG", fatia_dias=7)
    assert len(coleta.compras) == 14 and coleta.perdas == []
    assert coleta.janelas_partidas >= 2 and coleta.janelas_lidas >= 7


def test_dia_que_cai_sempre_vira_perda_registrada():
    api = Consulta(dias_mortos=[date(2026, 10, 3)])
    for n in (1, 2, 3, 4):
        api.compras[date(2026, 10, n)] = [_compra("18000001000101", date(2026, 10, n), n)]
    rede, _ = _rede(api, tentativas=2)
    coleta = p.consultar(rede, date(2026, 10, 1), date(2026, 10, 4), 6, "MG", fatia_dias=4)
    assert coleta.perdas == [("2026-10-03", "2026-10-03", 6)]
    assert len(coleta.compras) == 3


class ConsultaQueAnda(Consulta):
    """O Portal em que a lista muda entre um pedido e outro: mexe roda depois de cada resposta da consulta. A página em `vazias`
    vem vazia uma vez, e `a_mais` é quantas compras o total declara além das que ele entrega."""

    def __init__(self, dias, mexe=lambda api: None, vazias=(), a_mais=0):
        super().__init__()
        self.compras = {date(2026, 10, n): [_compra("18000001000101", date(2026, 10, n), n)] for n in range(1, dias + 1)}
        self.mexe, self.vazias, self.a_mais, self.pedidos = mexe, set(vazias), a_mais, []

    def __call__(self, url, limite_s, maximo_bytes):
        pagina = int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["pagina"][0])
        self.pedidos.append(url)
        if pagina in self.vazias:
            self.vazias.discard(pagina)
            return 200, b""
        status, corpo = super().__call__(url, limite_s, maximo_bytes)
        if self.a_mais and corpo:
            corpo = json.dumps({**json.loads(corpo), "totalRegistros": json.loads(corpo)["totalRegistros"] + self.a_mais}).encode()
        self.mexe(self)
        return status, corpo


def _uma_semana(api, ate=7):
    return p.consultar(_rede(api)[0], date(2026, 10, 1), date(2026, 10, ate), 6, "MG", fatia_dias=7)


def _leitura_calma():
    """Uma leitura da semana sem nada mudar, para contar os pedidos dela."""
    api = ConsultaQueAnda(7)
    _uma_semana(api)
    return api


@pytest.mark.parametrize("no_ultimo_dia", [1, 2])  # com 7 compras a saída de uma tira uma página da lista, e com 8 não
def test_a_compra_que_sai_da_lista_durante_a_leitura_nao_faz_outra_ser_pulada(no_ultimo_dia):
    # A primeira compra sai da lista depois da página 1. A primeira da página 2 passava para a 1, e nenhuma resposta a trazia.
    api = ConsultaQueAnda(7, mexe=lambda api: api.compras.pop(date(2026, 10, 1), None))
    api.compras[date(2026, 10, 7)] += [_compra("18000001000101", date(2026, 10, 7), 8)][:no_ultimo_dia - 1]
    coleta = _uma_semana(api)
    assert {c["sequencialCompra"] for c in coleta.compras.values()} >= {2, 3, 4, 5, 6, 7} | {6 + no_ultimo_dia}
    assert coleta.pendentes == [] and coleta.sem_conta == {}


@pytest.mark.parametrize("vazia", [1, 2, 4])  # a janela inteira vazia, uma página do meio e a última
def test_uma_resposta_vazia_por_engano_nao_encerra_a_janela(vazia):
    coleta = _uma_semana(ConsultaQueAnda(7, vazias=[vazia]))
    assert len(coleta.compras) == 7 and coleta.pendentes == []


def test_a_janela_com_menos_compras_que_o_total_e_relida_e_fica_pendente_com_o_que_veio():
    api = ConsultaQueAnda(7, a_mais=1)  # o Portal declara 8 e entrega 7
    coleta = _uma_semana(api)
    janela = ("2026-10-01", "2026-10-07", 6)
    assert len(coleta.compras) == 7 and coleta.janelas_relidas == 1
    assert coleta.sem_conta == {janela: 1} and coleta.pendentes == [janela] and coleta.perdas == []
    # o total que volta ao normal na segunda leitura fecha a janela, sem deixar nada pendente
    api = ConsultaQueAnda(7, a_mais=1, mexe=lambda api: setattr(api, "a_mais", int(len(api.pedidos) < 5)))
    coleta = _uma_semana(api)
    assert (len(coleta.compras), coleta.janelas_relidas, coleta.pendentes) == (7, 1, [])


def test_a_janela_vazia_e_perguntada_de_outro_jeito_e_a_que_o_portal_nao_prova_nao_vale_como_lida():
    # A segunda semana não tem compra, e a terceira tem: a pergunta que vai até a terceira prova a segunda. Depois dela, nada prova.
    api = ConsultaQueAnda(7)
    api.compras[date(2026, 10, 15)] = [_compra("18000001000101", date(2026, 10, 15), 15)]
    coleta = p.consultar(_rede(api)[0], date(2026, 10, 1), date(2026, 10, 28), 6, "MG", fatia_dias=7)
    assert (len(coleta.compras), coleta.janelas_lidas, coleta.vazias_sem_prova, coleta.pendentes) == (8, 3, 1, [])
    assert "dataInicial=20261008&dataFinal=20261021" in "".join(api.pedidos)


@pytest.mark.parametrize("a_mais, pendente", [(1, True), (0, False)])
def test_a_releitura_vazia_nao_apaga_a_falta_que_a_primeira_leitura_contou(a_mais, pendente):
    # Depois da primeira leitura o Portal só responde vazio, na janela e na outra pergunta. Com a conta certa não há segunda leitura.
    pedidos = len(_leitura_calma().pedidos)
    api = ConsultaQueAnda(7, a_mais=a_mais, mexe=lambda api: api.compras.clear() if len(api.pedidos) == pedidos else None)
    coleta = _uma_semana(api)
    janela = ("2026-10-01", "2026-10-07", 6)
    assert len(coleta.compras) == 7 and coleta.janelas_relidas == int(pendente)
    assert coleta.sem_conta == ({janela: 1} if pendente else {}) and coleta.pendentes == ([janela] if pendente else [])
    assert (coleta.janelas_lidas, coleta.vazias_sem_prova) == (1, 0)


def test_levantar_diz_no_resumo_a_janela_que_nao_bateu_e_a_rodada_seguinte_comeca_por_ela(abrir_banco):
    con = abrir_banco("venda")
    api = _api_de_editais()
    certo = api.__call__

    def a_mais(url, limite_s, maximo_bytes):
        status, corpo = certo(url, limite_s, maximo_bytes)
        if url.startswith(p.URL_CONSULTA) and corpo:
            corpo = json.dumps({**json.loads(corpo), "totalRegistros": json.loads(corpo)["totalRegistros"] + 2}).encode()
        return status, corpo

    resultado = p.levantar(con, "venda", VARIAVEL, inicio=date(2026, 10, 18), fim=date(2026, 10, 20), modalidades=(6,),
                           rede=_rede(a_mais)[0], ler_texto=TEXTOS.get, usar_modelo=False)
    assert {k: resultado[k] for k in ("janelas_relidas", "janelas_sem_conta", "compras_que_faltaram", "janelas_para_a_proxima",
                                      "janelas_perdidas", "compras_lidas", "orgaos_lidos")} == {
        "janelas_relidas": 1, "janelas_sem_conta": 1, "compras_que_faltaram": 2, "janelas_para_a_proxima": 1,
        "janelas_perdidas": 0, "compras_lidas": 4, "orgaos_lidos": 2}  # as prefeituras com compra lida são lidas assim mesmo
    assert _estado_da_consulta(con)["pendentes"] == [["2026-10-18", "2026-10-20", 6]]
    assert resultado["declarados"] == {6: {"2026-10-18 a 2026-10-20": [6, 6]}}  # o menor e o maior total de cada janela


def test_janelas_e_mais_recentes():
    assert p.janelas(date(2026, 10, 1), date(2026, 10, 10), 4) == [
        (date(2026, 10, 1), date(2026, 10, 4)), (date(2026, 10, 5), date(2026, 10, 8)), (date(2026, 10, 9), date(2026, 10, 10))]
    compras = [_compra("18000001000101", date(2026, 10, 2), 5), _compra("18.000.001/0001-01", date(2026, 10, 9), 7),
               _compra("99999999000199", date(2026, 10, 9), 8)]
    por_orgao = p.mais_recentes(compras, {"18000001000101"})
    assert list(por_orgao) == ["18000001000101"] and [c["sequencialCompra"] for c in por_orgao["18000001000101"]] == [7, 5]


# --- a busca fatiada por tamanho de página --------------------------------------------------------------------------------


class Busca:
    """A busca falsa com `total` itens. Página de 50 em `caem_50` cai sempre, e a de 25 em `caem_25` também."""

    def __init__(self, total, caem_50=(), caem_25=()):
        self.total, self.caem_50, self.caem_25 = total, set(caem_50), set(caem_25)

    def __call__(self, url, limite_s, maximo_bytes):
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
        pagina, tamanho = int(q["pagina"]), int(q["tam_pagina"])
        if (tamanho == 50 and pagina in self.caem_50) or (tamanho == 25 and pagina in self.caem_25):
            raise http.client.RemoteDisconnected("Remote end closed connection without response")
        inicio = (pagina - 1) * tamanho
        itens = [{"id": i} for i in range(inicio, min(self.total, inicio + tamanho))]
        return 200, json.dumps({"total": self.total, "items": itens}).encode()


def test_busca_le_todas_as_paginas_e_fatia_a_que_cai():
    rede, _ = _rede(Busca(130, caem_50=[2]), tentativas=2)
    busca = p.buscar(rede, '"educação de trânsito"', "contrato")
    assert busca.total == 130 and [i["id"] for i in busca.itens] == list(range(130))
    assert busca.fatiadas == 1 and busca.perdas == [] and busca.maior_tentativa == 2


def test_busca_desce_ate_paginas_de_5_e_registra_o_que_nao_veio():
    rede, _ = _rede(Busca(60, caem_50=[1], caem_25=[1]), tentativas=1)
    busca = p.buscar(rede, "chatbot", "edital", paginas_max=1)
    assert [i["id"] for i in busca.itens] == list(range(50)) and busca.fatiadas == 2 and busca.perdas == []
    rede, _ = _rede(lambda u, l, m: (_ for _ in ()).throw(ConnectionResetError("reset")), tentativas=1)
    busca = p.buscar(rede, "chatbot", "ata")
    assert busca.total is None and len(busca.perdas) == 10 and busca.itens == []


# --- o arquivo do edital --------------------------------------------------------------------------------------------------


def test_escolhe_o_edital_e_nao_o_anexo():
    arquivos = [
        {"sequencialDocumento": 1, "tipoDocumentoNome": "Edital", "titulo": "Anexo I - Termo de Referencia"},
        {"sequencialDocumento": 2, "tipoDocumentoNome": "Edital", "titulo": "Edital antigo", "statusAtivo": False},
        {"sequencialDocumento": 10, "tipoDocumentoNome": "Edital", "titulo": "Edital_pregao_90_26"},
        {"sequencialDocumento": 3, "tipoDocumentoNome": "Ata de Registro de Preço", "titulo": "Ata edital"},
    ]
    assert p.escolher_edital(arquivos)["sequencialDocumento"] == 10
    assert p.escolher_edital(arquivos[:1])["sequencialDocumento"] == 1
    assert p.escolher_edital(arquivos[3:]) is None
    assert p.url_arquivo("18000001000101", 2026, 7, 10).endswith("/orgaos/18000001000101/compras/2026/7/arquivos/10")


def _zip(arquivos):
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        for nome, conteudo in arquivos.items():
            z.writestr(nome, conteudo)
    return saida.getvalue()


def test_texto_de_pdf_docx_e_zip():
    pdf = lambda corpo: f"pdf de {len(corpo)} bytes"  # noqa: E731
    assert p.texto_do_arquivo(b"%PDF-1.7 abc", pdf=pdf) == "pdf de 12 bytes"
    docx = _zip({"word/document.xml": "<w:p><w:r><w:t>Abaeté, 1 de outubro de 2026</w:t></w:r></w:p><w:p>Ana &amp; Bia</w:p>"})
    assert p.texto_do_arquivo(docx) == "Abaeté, 1 de outubro de 2026\nAna & Bia\n"
    pacote = _zip({"b.pdf": b"%PDF-2", "a.pdf": b"%PDF-1", "leia.txt": b"x"})
    assert p.texto_do_arquivo(pacote, pdf=lambda c: c.decode()) == "%PDF-1\f%PDF-2"
    assert p.texto_do_arquivo(b"PK quebrado") == "" and p.texto_do_arquivo(b"<html>") == ""


def test_pdftotext_falso_e_ausente(tmp_path, caplog):
    programa = tmp_path / "pdftotext"
    programa.write_text("#!/bin/sh\necho 'Abaeté, 1 de outubro de 2026'\n")
    programa.chmod(0o755)
    assert p.texto_pdf(b"%PDF-1", programa=str(programa)).strip() == "Abaeté, 1 de outubro de 2026"
    with caplog.at_level(logging.WARNING, logger=p.LOG.name):
        assert p.texto_pdf(b"%PDF-1", programa=str(tmp_path / "nao_existe")) == ""
    assert "pdftotext nao rodou" in caplog.text


# --- a janela de 2 KB e o modelo --------------------------------------------------------------------------------------------


def test_janela_de_2kb_em_volta_da_data_e_sem_cpf():
    cpf_falso = ".".join(["123", "456", "789"]) + "-09"  # montado em partes para o grep de segredos do CI não pegar
    texto = ("clausula longa do edital " * 200) + "\nOliveira Fortes /MG, 25 de novembro de 2025.\n\n" + \
            f"DIAS:{cpf_falso} tel (00) 91234-5678\nFulano de Tal\nPrefeito Municipal\n" + ("anexo " * 600)
    janela = p.janela_modelo(texto)
    assert len(janela.encode("utf-8")) <= 2048
    assert "25 de novembro de 2025" in janela and "Fulano de Tal" in janela
    assert "[CPF]" in janela and "[TELEFONE]" in janela and "123.456" not in janela
    sem_data = "indice\nANEXO I - TR\n" + "corpo do edital\n" * 400 + "Fulano Assina\nANEXO I\nTERMO\n" + "x\n" * 100
    assert p.janela_modelo(sem_data).endswith("Fulano Assina\n")
    assert p.janela_modelo("y" * 5000) == "y" * 2048


def _resposta(assinaturas, *, stop="end_turn", texto=None):
    corpo = texto if texto is not None else json.dumps({"assinaturas": assinaturas})
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=corpo)], stop_reason=stop,
                           usage=SimpleNamespace(input_tokens=700, output_tokens=40))


class Cliente:
    def __init__(self, resposta):
        self.resposta, self.pedidos = resposta, []
        self.messages = self

    def create(self, **pedido):
        self.pedidos.append(pedido)
        return self.resposta


VARIAVEL = "CONTATO_VENDA_ANTHROPIC"
JANELA = "Abaeté, 1 de outubro de 2026\n\nAna Maria de Souza\nSecretária Municipal de Educação\n"


def _sem_keychain(instancia, nome):
    return None


def test_modelo_sem_chave_pula_com_aviso_e_nao_chama_nada(monkeypatch, caplog):
    monkeypatch.delenv(VARIAVEL, raising=False)
    chamados = []
    uso = p.UsoModelo()
    with caplog.at_level(logging.WARNING, logger=p.LOG.name):
        achadas = p.assinaturas_pelo_modelo(JANELA, "venda", VARIAVEL, uso=uso, leitor_keychain=_sem_keychain,
                                            fabrica_cliente=chamados.append, portao=lambda o: chamados.append(o))
    assert achadas == [] and chamados == [] and uso.puladas == {"sem_chave": 1} and uso.chamadas == 0
    assert "modelo pulado" in caplog.text and VARIAVEL in caplog.text


def test_modelo_com_resposta_simulada(monkeypatch):
    monkeypatch.setenv(VARIAVEL, "chave-falsa-de-teste")
    cliente = Cliente(_resposta([{"nome": "Ana Maria de Souza", "cargo": "Secretária Municipal de Educação"},
                                 {"nome": "Carlos Inventado Lima", "cargo": "Prefeito"},
                                 {"nome": "Ana Maria de Souza", "cargo": "texto que nao e cargo"}]))
    chaves = []
    uso = p.UsoModelo()
    achadas = p.assinaturas_pelo_modelo(JANELA, "venda", VARIAVEL, uso=uso, leitor_keychain=_sem_keychain,
                                        fabrica_cliente=lambda chave: chaves.append(chave) or cliente,
                                        portao=lambda origem: (True, ""))
    assert [(a.nome, a.papel, a.origem) for a in achadas] == [("Ana Maria de Souza", "secretario", "modelo")]
    assert chaves == ["chave-falsa-de-teste"]
    pedido = cliente.pedidos[0]
    assert pedido["model"] == "claude-haiku-5-5" and pedido["output_config"]["format"]["type"] == "json_schema"
    assert JANELA in pedido["messages"][0]["content"]
    assert (uso.chamadas, uso.tokens_entrada, uso.tokens_saida, uso.custo_usd) == (1, 700, 40, 0.00009)


@pytest.mark.parametrize("portao, fabrica, motivo", [
    (lambda o: (False, "limite: acima"), None, "limite"),
    (lambda o: (True, ""), "importerror", "sem_sdk"),
])
def test_modelo_pulado_pelo_limite_ou_sem_sdk(monkeypatch, portao, fabrica, motivo):
    monkeypatch.setenv(VARIAVEL, "chave-falsa-de-teste")

    def sem_sdk(chave):
        raise ImportError("No module named 'anthropic'")

    uso = p.UsoModelo()
    assert p.assinaturas_pelo_modelo(JANELA, "venda", VARIAVEL, uso=uso, portao=portao,
                                     fabrica_cliente=sem_sdk if fabrica else (lambda c: pytest.fail("chamou"))) == []
    assert uso.puladas == {motivo: 1}


@pytest.mark.parametrize("resposta", [_resposta([], stop="refusal"), _resposta([], texto="isto nao e json")])
def test_modelo_recusa_ou_json_quebrado_devolve_vazio(monkeypatch, resposta):
    monkeypatch.setenv(VARIAVEL, "chave-falsa-de-teste")
    uso = p.UsoModelo()
    assert p.assinaturas_pelo_modelo(JANELA, "venda", VARIAVEL, uso=uso, portao=lambda o: (True, ""),
                                     fabrica_cliente=lambda c: Cliente(resposta)) == []
    assert uso.chamadas == 1


class ErroDeStatus(Exception):
    """O papel do anthropic.APIStatusError nos testes: a API respondeu com erro HTTP."""

    def __init__(self, status_code):
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


class ErroDeConexao(Exception):
    """O papel do anthropic.APIConnectionError: a rede caiu antes da resposta."""


class ClienteQueCai(Cliente):
    """A cada chamada tira o próximo item da fila: exceção é levantada, None responde. Fila vazia também responde."""

    def __init__(self, erros, resposta):
        super().__init__(resposta)
        self.erros = list(erros)

    def create(self, **pedido):
        self.pedidos.append(pedido)
        erro = self.erros.pop(0) if self.erros else None
        if erro is not None:
            raise erro
        return self.resposta


def _chamar(cliente, uso):
    return p.assinaturas_pelo_modelo(JANELA, "venda", VARIAVEL, uso=uso, portao=lambda o: (True, ""),
                                     fabrica_cliente=lambda c: cliente, erros_api=lambda: (ErroDeStatus, ErroDeConexao))


def test_erro_da_api_que_se_repetiria_desliga_o_modelo_na_hora(monkeypatch, caplog):
    monkeypatch.setenv(VARIAVEL, "chave-falsa-de-teste")
    cliente = ClienteQueCai([ErroDeStatus(401)], _resposta([{"nome": "Ana Maria de Souza", "cargo": "Prefeito"}]))
    uso = p.UsoModelo()
    with caplog.at_level(logging.WARNING, logger=p.LOG.name):
        assert _chamar(cliente, uso) == [] and _chamar(cliente, uso) == []
    assert len(cliente.pedidos) == 1 and uso.desligado == "HTTP 401" and uso.chamadas == 0
    assert uso.puladas == {"erro_http_401": 1, "desligado": 1}
    assert "HTTP 401" in caplog.text and "chave-falsa-de-teste" not in caplog.text


def test_429_e_queda_de_rede_desligam_so_depois_de_tres_seguidas(monkeypatch):
    monkeypatch.setenv(VARIAVEL, "chave-falsa-de-teste")
    resposta = _resposta([{"nome": "Ana Maria de Souza", "cargo": "Secretária Municipal de Educação"}])
    cliente = ClienteQueCai([ErroDeStatus(429), ErroDeConexao("reset"), None, ErroDeStatus(529), ErroDeStatus(429),
                             ErroDeConexao("reset")], resposta)
    uso = p.UsoModelo()
    assert _chamar(cliente, uso) == [] and _chamar(cliente, uso) == []
    assert uso.falhas_seguidas == 2 and uso.desligado is None
    # a terceira chamada responde, e a contagem de falhas seguidas volta a zero
    assert [a.nome for a in _chamar(cliente, uso)] == ["Ana Maria de Souza"] and uso.falhas_seguidas == 0
    for _ in range(3):
        assert _chamar(cliente, uso) == []
    assert uso.desligado == "3 falhas seguidas" and uso.chamadas == 1
    assert uso.puladas == {"erro_http_429": 2, "erro_conexao": 2, "erro_http_529": 1}


def test_erros_da_api_vem_do_sdk_quando_ele_existe(monkeypatch):
    falso = SimpleNamespace(APIStatusError=ErroDeStatus, APIConnectionError=ErroDeConexao)
    monkeypatch.setitem(__import__("sys").modules, "anthropic", falso)
    assert p._erros_da_api() == (ErroDeStatus, ErroDeConexao)
    monkeypatch.setitem(__import__("sys").modules, "anthropic", None)  # None em sys.modules faz o import falhar
    assert p._erros_da_api() == ()


def test_cliente_anthropic_sem_sdk_levanta_importerror(monkeypatch):
    import builtins

    original = builtins.__import__

    def bloqueia(nome, *args, **kwargs):
        if nome == "anthropic":
            raise ImportError("sem anthropic")
        return original(nome, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", bloqueia)
    with pytest.raises(ImportError):
        p._cliente_anthropic("chave-falsa-de-teste")


# --- o banco ---------------------------------------------------------------------------------------------------------------

ABADIA, ABAETE = "18000001000101", "18000002000102"


def test_grava_pessoa_com_orgao_e_porta_de_licitacao_sem_duplicar(abrir_banco):
    con = abrir_banco("venda")
    assinaturas = [p.Assinatura("Ana Maria de Souza", "Secretária Municipal de Educação", "secretario")]
    url = p.URL_PAGINA.format(cnpj=ABADIA, ano=2026, seq=7)
    da_receita = tuple(con.execute("SELECT setor, origem, fonte_url, lido_em FROM forma_de_contato WHERE cnpj_orgao = %s AND "
                                   "endereco = 'prefeitura@abadia.mg.gov.br'", (ABADIA,)).fetchone())
    assert da_receita[:2] == ("institucional", "receita")
    for _ in range(2):
        assert p.gravar(con, ABADIA, assinaturas, "prefeitura@abadia.mg.gov.br", url) == {
            "pessoas": 1, "portas_email": 0, "portas_de_outra_origem": 1}
    pessoas = con.execute("SELECT cnpj_orgao, ibge, nome, papel_publico, fonte, id_fonte, url_fonte, base_legal FROM pessoa "
                          "WHERE fonte = 'pncp'").fetchall()
    assert [tuple(x) for x in pessoas] == [(ABADIA, None, "Ana Maria de Souza", "secretario", "pncp",
                                            f"{ABADIA}:ANA MARIA DE SOUZA", url, "legitimo_interesse_LIA_v1")]
    # a porta da Receita fica como estava: o setor institucional, a origem, o fonte_url e a data dela
    portas = con.execute("SELECT setor, origem, fonte_url, lido_em FROM forma_de_contato WHERE cnpj_orgao = %s AND "
                         "endereco = 'prefeitura@abadia.mg.gov.br'", (ABADIA,)).fetchall()
    assert [tuple(x) for x in portas] == [da_receita]
    # a porta de outra origem sem setor ganha o setor licitacao, e o resto dela fica
    with p.db.escrever(con):
        con.execute("INSERT INTO forma_de_contato (cnpj_orgao, canal, endereco, origem) VALUES (%s, 'email', 'compras@abadia.mg.gov.br', "
                    "'site_prefeitura')", (ABADIA,))
    assert p.gravar(con, ABADIA, [], "compras@abadia.mg.gov.br", url)["portas_de_outra_origem"] == 1
    assert tuple(con.execute("SELECT setor, origem, fonte_url FROM forma_de_contato WHERE endereco = 'compras@abadia.mg.gov.br'")
                 .fetchone()) == ("licitacao", "site_prefeitura", None)
    for _ in range(2):
        assert p.gravar(con, ABADIA, [], "licitacao@abadia.mg.gov.br", url)["portas_email"] == 1
    assert tuple(con.execute("SELECT setor, origem, fonte_url FROM forma_de_contato WHERE endereco = 'licitacao@abadia.mg.gov.br'")
                 .fetchone()) == ("licitacao", "pncp", url)
    assert p.ja_lido(con, ABADIA, url) and not p.ja_lido(con, ABAETE, url)
    assert set(p.prefeituras(con, "MG")) >= {ABADIA, ABAETE}


def _api_de_editais():
    """Abadia tem duas compras (a mais recente com edital de Caratinga), Abaeté uma sem bloco de assinatura, e um cnpj fora
    do banco tem uma compra que não pode ser baixada."""
    api = Consulta()
    dia = date(2026, 10, 20)
    api.compras[dia] = [_compra(ABADIA, date(2026, 10, 19), 3), _compra(ABADIA, dia, 9), _compra(ABAETE, dia, 4),
                        _compra("99999999000199", dia, 1)]
    for cnpj, seq, titulo in ((ABADIA, 9, "Edital pregao 9"), (ABAETE, 4, "EDITAL")):
        lista = p.URL_COMPRA.format(cnpj=cnpj, ano=2026, seq=seq) + "/arquivos"
        api.arquivos[lista] = [{"sequencialDocumento": 1, "tipoDocumentoNome": "Edital", "titulo": titulo}]
        api.documentos[p.url_arquivo(cnpj, 2026, seq, 1)] = b"%PDF-" + cnpj.encode()
    return api


TEXTOS = {b"%PDF-" + ABADIA.encode(): _texto("caratinga_2026_210"),
          b"%PDF-" + ABAETE.encode(): "Abaeté, 20 de outubro de 2026\n\nsem assinatura legivel\n"}


def test_levantar_de_ponta_a_ponta_com_modelo_simulado(abrir_banco):
    con = abrir_banco("venda")
    janelas = []

    def modelo(janela, instancia, variavel, *, uso):
        janelas.append(janela)
        uso.chamadas += 1
        return [p.Assinatura("Bia Souza Lima", "Pregoeira", "servidor", "modelo")]

    rede, _ = _rede(_api_de_editais(), tentativas=2)
    resultado = p.levantar(con, "venda", VARIAVEL, inicio=date(2026, 10, 18), fim=date(2026, 10, 20), modalidades=(6,),
                           rede=rede, ler_texto=TEXTOS.get, modelo=modelo)
    assert {k: resultado[k] for k in ("prefeituras_com_compra", "orgaos_lidos", "por_regra", "pelo_modelo", "pessoas",
                                      "portas_email", "sem_assinatura", "janelas_perdidas")} == {
        "prefeituras_com_compra": 2, "orgaos_lidos": 2, "por_regra": 1, "pelo_modelo": 1, "pessoas": 2, "portas_email": 1,
        "sem_assinatura": 0, "janelas_perdidas": 0}
    assert len(janelas) == 1 and "20 de outubro de 2026" in janelas[0]
    linhas = con.execute("SELECT cnpj_orgao, nome, url_fonte FROM pessoa WHERE fonte = 'pncp' ORDER BY nome").fetchall()
    assert [tuple(x) for x in linhas] == [
        (ABAETE, "Bia Souza Lima", p.URL_PAGINA.format(cnpj=ABAETE, ano=2026, seq=4)),
        (ABADIA, "Valdenice Gomes de Souza Matias", p.URL_PAGINA.format(cnpj=ABADIA, ano=2026, seq=9))]
    assert con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = 'pncp_assinatura.ultima_data'").fetchone()[0] == "2026-10-20"
    de_novo = p.levantar(con, "venda", VARIAVEL, inicio=date(2026, 10, 18), fim=date(2026, 10, 20), modalidades=(6,),
                         rede=_rede(_api_de_editais())[0], ler_texto=TEXTOS.get, modelo=modelo)
    assert de_novo["ja_lidos"] == 2 and de_novo["orgaos_lidos"] == 0 and len(janelas) == 1


def test_max_orgaos_conta_so_as_prefeituras_novas(abrir_banco):
    con = abrir_banco("venda")
    modelo = lambda janela, instancia, variavel, *, uso: [p.Assinatura("Bia Souza Lima", "Pregoeira", "servidor")]  # noqa: E731
    argumentos = dict(inicio=date(2026, 10, 18), fim=date(2026, 10, 20), modalidades=(6,), max_orgaos=1,
                      ler_texto=TEXTOS.get, modelo=modelo)
    primeira = p.levantar(con, "venda", VARIAVEL, rede=_rede(_api_de_editais())[0], **argumentos)
    assert (primeira["orgaos_lidos"], primeira["ja_lidos"], primeira["pessoas"]) == (1, 0, 1)
    segunda = p.levantar(con, "venda", VARIAVEL, rede=_rede(_api_de_editais())[0], **argumentos)
    assert (segunda["orgaos_lidos"], segunda["ja_lidos"], segunda["pessoas"]) == (1, 1, 1)
    assert {x[0] for x in con.execute("SELECT cnpj_orgao FROM pessoa WHERE fonte = 'pncp'")} == {ABADIA, ABAETE}


def test_levantar_com_a_api_do_modelo_caindo_termina_e_grava_a_marca(abrir_banco, monkeypatch):
    monkeypatch.setenv(VARIAVEL, "chave-falsa-de-teste")
    con = abrir_banco("venda")
    cliente = ClienteQueCai([ErroDeStatus(401)], _resposta([]))
    modelo = partial(p.assinaturas_pelo_modelo, portao=lambda o: (True, ""), fabrica_cliente=lambda c: cliente,
                     erros_api=lambda: (ErroDeStatus, ErroDeConexao))
    resultado = p.levantar(con, "venda", VARIAVEL, inicio=date(2026, 10, 18), fim=date(2026, 10, 20), modalidades=(6,),
                           rede=_rede(_api_de_editais())[0], ler_texto=TEXTOS.get, modelo=modelo)
    assert resultado["modelo_desligado"] == "HTTP 401" and resultado["modelo_puladas"] == {"erro_http_401": 1}
    assert resultado["por_regra"] == 1 and resultado["sem_assinatura"] == 1
    assert con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = 'pncp_assinatura.ultima_data'").fetchone()[0] == "2026-10-20"


def test_levantar_sem_edital_e_com_rede_caida(abrir_banco):
    con = abrir_banco("venda")
    api = _api_de_editais()
    api.arquivos.clear()
    resultado = p.levantar(con, "venda", VARIAVEL, inicio=date(2026, 10, 20), fim=date(2026, 10, 20), modalidades=(6,),
                           rede=_rede(api)[0], usar_modelo=False, ler_texto=TEXTOS.get)
    assert resultado["sem_edital"] == 2 and resultado["pessoas"] == 0
    hoje = comum.hoje()
    assert comum.tentativas_sem_pessoa(con, "pncp_assinatura") == {ABADIA: f"{hoje} sem_edital", ABAETE: f"{hoje} sem_edital"}

    def caido(url, limite_s, maximo_bytes):
        if url.endswith("/arquivos"):
            raise ConnectionResetError("reset")
        return _api_de_editais()(url, limite_s, maximo_bytes)

    resultado = p.levantar(con, "venda", VARIAVEL, inicio=date(2026, 10, 20), fim=date(2026, 10, 20), modalidades=(6,),
                           rede=_rede(caido, tentativas=2)[0], usar_modelo=False, ler_texto=TEXTOS.get)
    assert resultado["falha_rede"] == 2 and resultado["pedidos_perdidos"] == 2
    assert resultado["do_fim_da_fila"] == 2
    assert comum.tentativas_sem_pessoa(con, "pncp_assinatura") == {ABADIA: f"{hoje} falha_rede", ABAETE: f"{hoje} falha_rede"}


SEM_ASSINATURA = "{cidade}, 20 de outubro de 2026\n\nsem assinatura legivel\n"


def test_prefeitura_sem_pessoa_vai_para_o_fim_da_fila_com_a_data_da_tentativa(abrir_banco):
    """Abadia tem o CNPJ menor e o edital dela não dá pessoa. Com o teto de 1 prefeitura por rodada, a ordem do CNPJ lia
    Abadia de novo em toda rodada e nunca chegava em Abaeté."""
    con = abrir_banco("venda")
    textos = {b"%PDF-" + ABADIA.encode(): SEM_ASSINATURA.format(cidade="Abadia dos Dourados"),
              b"%PDF-" + ABAETE.encode(): _texto("caratinga_2026_210")}
    argumentos = dict(inicio=date(2026, 10, 18), fim=date(2026, 10, 20), modalidades=(6,), max_orgaos=1, usar_modelo=False)
    hoje = comum.hoje()

    def lidos():
        return {x[0] for x in con.execute("SELECT cnpj_orgao FROM pessoa WHERE fonte = 'pncp'")}

    primeira = p.levantar(con, "venda", VARIAVEL, rede=_rede(_api_de_editais())[0], ler_texto=textos.get, **argumentos)
    assert (primeira["orgaos_lidos"], primeira["sem_assinatura"], primeira["do_fim_da_fila"]) == (1, 1, 0)
    assert lidos() == set()
    assert comum.tentativas_sem_pessoa(con, "pncp_assinatura") == {ABADIA: f"{hoje} sem_assinatura"}
    # a rodada seguinte lê Abaeté, que ainda não tinha sido tentada, e deixa Abadia para o fim
    segunda = p.levantar(con, "venda", VARIAVEL, rede=_rede(_api_de_editais())[0], ler_texto=textos.get, **argumentos)
    assert (segunda["orgaos_lidos"], segunda["pessoas"], segunda["do_fim_da_fila"]) == (1, 1, 0)
    assert lidos() == {ABAETE}
    # sem mais ninguém na frente, a rodada volta em Abadia, e a data da tentativa continua gravada
    terceira = p.levantar(con, "venda", VARIAVEL, rede=_rede(_api_de_editais())[0], ler_texto=textos.get, **argumentos)
    assert (terceira["ja_lidos"], terceira["orgaos_lidos"], terceira["do_fim_da_fila"]) == (1, 1, 1)
    assert comum.tentativas_sem_pessoa(con, "pncp_assinatura") == {ABADIA: f"{hoje} sem_assinatura"}
    # quando o edital de Abadia passa a dar pessoa, ela sai do fim da fila
    textos[b"%PDF-" + ABADIA.encode()] = _texto("caratinga_2026_210")
    quarta = p.levantar(con, "venda", VARIAVEL, rede=_rede(_api_de_editais())[0], ler_texto=textos.get, **argumentos)
    assert (quarta["orgaos_lidos"], quarta["pessoas"], quarta["do_fim_da_fila"]) == (1, 1, 1)
    assert lidos() == {ABADIA, ABAETE} and comum.tentativas_sem_pessoa(con, "pncp_assinatura") == {}


def test_no_fim_da_fila_a_tentativa_mais_antiga_vem_primeiro(abrir_banco):
    con = abrir_banco("venda")
    with p.db.escrever(con):
        for cnpj, valor in ((ABADIA, "2026-10-19 sem_assinatura"), (ABAETE, "2026-10-18 sem_edital")):
            con.execute("INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s)", (f"pncp_assinatura.tentativa.{cnpj}", valor))
    textos = {b"%PDF-" + cnpj.encode(): _texto("caratinga_2026_210") for cnpj in (ABADIA, ABAETE)}
    resultado = p.levantar(con, "venda", VARIAVEL, inicio=date(2026, 10, 18), fim=date(2026, 10, 20), modalidades=(6,),
                           max_orgaos=1, usar_modelo=False, rede=_rede(_api_de_editais())[0], ler_texto=textos.get)
    assert (resultado["orgaos_lidos"], resultado["do_fim_da_fila"]) == (1, 1)
    assert {x[0] for x in con.execute("SELECT cnpj_orgao FROM pessoa WHERE fonte = 'pncp'")} == {ABAETE}
    assert comum.tentativas_sem_pessoa(con, "pncp_assinatura") == {ABADIA: "2026-10-19 sem_assinatura"}


# ---------- o teto de tempo da rodada e as 3 tentativas da consulta (13/12/2026: a tarefa morta com 1 hora, 2 vezes) ----------

class _Relogio:
    """O relógio falso da rede: cada pedido ao Portal falso gasta `passo` segundos, e nada espera de verdade."""

    def __init__(self, api, passo=100.0):
        self.api, self.passo, self.agora, self.pedidos = api, passo, 0.0, []

    def __call__(self, url, limite_s, maximo_bytes):
        self.pedidos.append(url)
        self.agora += self.passo
        return self.api(url, limite_s, maximo_bytes)

    def ler(self):
        return self.agora


def test_consulta_tenta_3_vezes_por_pedido_com_os_mesmos_60_s_e_os_outros_pedidos_continuam_com_6():
    limites = []

    def cai(url, limite_s, maximo_bytes):
        limites.append(limite_s)
        raise TimeoutError("timed out")

    rede, esperas = _rede(cai)
    coleta = p.consultar(rede, date(2026, 10, 30), date(2026, 10, 30), 6, "MG")
    assert coleta.perdas == [("2026-10-30", "2026-10-30", 6)]
    assert limites == [p.TEMPO_LIMITE_S] * 3 == [60.0] * 3 and esperas == [2, 4]  # 3 tentativas, e não as 6 de antes
    assert p.TENTATIVAS_DA_CONSULTA == 3 and p.TENTATIVAS == 6
    with pytest.raises(p.FalhaDeRede):
        rede.json("https://www.pncp.gov.br/api/pncp/v1/orgaos/x/compras/2026/1/arquivos")
    assert len(limites) == 3 + 6  # o pedido do edital continua com 6
    # a rede de teste com menos tentativas que 3 continua valendo
    curta, _ = _rede(cai, tentativas=2)
    with pytest.raises(p.FalhaDeRede):
        curta.json("https://pncp.gov.br/x", tentativas=p.TENTATIVAS_DA_CONSULTA)
    assert len(limites) == 3 + 6 + 2


def test_prazo_vencido_para_a_consulta_guarda_o_que_leu_e_conta_as_janelas_que_ficaram():
    api = Consulta()
    for n in range(1, 22):
        api.compras[date(2026, 10, n)] = [_compra("18000001000101", date(2026, 10, n), n)]
    relogio = _Relogio(api)  # cada janela de 7 dias tem 7 compras, 4 páginas de 2, ou seja 400 s
    rede, _ = _rede(relogio, relogio=relogio.ler, prazo=500.0)
    coleta = p.consultar(rede, date(2026, 10, 1), date(2026, 10, 21), 6, "MG", fatia_dias=7)
    # a primeira janela fecha em 400 s, a segunda para na segunda página (500 s) e a terceira nem é pedida
    assert coleta.janelas_lidas == 1 and len(coleta.compras) == 7 and coleta.perdas == []
    assert coleta.para_a_proxima == 2 and len(relogio.pedidos) == 5
    # com o prazo já vencido, a modalidade seguinte não faz nenhum pedido e conta as 3 janelas dela
    p.consultar(rede, date(2026, 10, 1), date(2026, 10, 21), 4, "MG", fatia_dias=7, coleta=coleta)
    assert coleta.para_a_proxima == 5 and len(relogio.pedidos) == 5


def test_prazo_vencido_levanta_teto_de_tempo_antes_de_cada_tentativa_e_sem_prazo_nada_muda():
    relogio = _Relogio(lambda u, l, m: (_ for _ in ()).throw(ConnectionResetError("reset")), passo=40.0)
    rede, esperas = _rede(relogio, relogio=relogio.ler, prazo=100.0)
    with pytest.raises(p.TetoDeTempo):
        rede.json("https://pncp.gov.br/x")
    assert len(relogio.pedidos) == 3 and esperas == [2, 4, 8]  # 40, 80 e 120 s: a quarta tentativa não sai
    assert not issubclass(p.TetoDeTempo, p.ERROS_DE_REDE) and not issubclass(p.TetoDeTempo, p.FalhaDeRede)
    assert p.Rede().prazo is None and p.Rede().fora_do_prazo() is False


def test_levantar_para_no_teto_fecha_com_o_que_leu_e_a_rodada_seguinte_continua_sem_repetir(abrir_banco):
    con = abrir_banco("venda")

    def modelo(janela, instancia, variavel, *, uso):
        return [p.Assinatura("Bia Souza Lima", "Pregoeira", "servidor", "modelo")]

    # a consulta gasta 2 pedidos (200 s), e cada prefeitura gasta 2 (a lista de arquivos e o edital)
    relogio = _Relogio(_api_de_editais())
    rede, _ = _rede(relogio, tentativas=2, relogio=relogio.ler)
    argumentos = dict(inicio=date(2026, 10, 18), fim=date(2026, 10, 20), modalidades=(6,), ler_texto=TEXTOS.get,
                      modelo=modelo)
    primeira = p.levantar(con, "venda", VARIAVEL, rede=rede, teto_s=450.0, **argumentos)
    # a primeira prefeitura fecha em 400 s, e a segunda para no edital, com 500 s, sem contar e sem motivo de falha
    assert {k: primeira[k] for k in ("parou_no_teto", "janelas_para_a_proxima", "prefeituras_para_a_proxima",
                                     "orgaos_lidos", "falha_rede", "janelas_perdidas", "pessoas")} == {
        "parou_no_teto": True, "janelas_para_a_proxima": 0, "prefeituras_para_a_proxima": 1, "orgaos_lidos": 1,
        "falha_rede": 0, "janelas_perdidas": 0, "pessoas": 1}
    assert len(relogio.pedidos) == 5
    assert con.execute("SELECT COUNT(*) FROM pessoa WHERE fonte = 'pncp'").fetchone()[0] == 1  # gravada antes do corte
    assert comum.tentativas_sem_pessoa(con, p.CHAVE_META) == {}
    assert con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = 'pncp_assinatura.ultima_data'").fetchone()[0] == "2026-10-20"

    # a rodada seguinte, sem teto: a prefeitura já gravada não é baixada de novo, e só a que faltou é lida
    relogio2 = _Relogio(_api_de_editais())
    segunda = p.levantar(con, "venda", VARIAVEL, rede=_rede(relogio2, tentativas=2, relogio=relogio2.ler)[0], **argumentos)
    assert {k: segunda[k] for k in ("parou_no_teto", "prefeituras_para_a_proxima", "ja_lidos", "orgaos_lidos", "pessoas")} == {
        "parou_no_teto": False, "prefeituras_para_a_proxima": 0, "ja_lidos": 1, "orgaos_lidos": 1, "pessoas": 1}
    assert len([u for u in relogio2.pedidos if not u.startswith(p.URL_CONSULTA)]) == 2
    assert con.execute("SELECT COUNT(*) FROM pessoa WHERE fonte = 'pncp'").fetchone()[0] == 2


def test_levantar_com_a_consulta_lenta_corta_a_consulta_em_70_por_cento_do_teto_e_ainda_le_as_prefeituras(abrir_banco):
    con = abrir_banco("venda")
    relogio = _Relogio(_api_de_editais())
    rede, _ = _rede(relogio, tentativas=2, relogio=relogio.ler)
    # 3 modalidades, 1 janela cada. A 6 gasta 300 s, a 4 gasta 200 s (vazia, com a prova), e a 7 não é pedida: 70% de 620 s são 434 s
    resultado = p.levantar(con, "venda", VARIAVEL, inicio=date(2026, 10, 18), fim=date(2026, 10, 20), modalidades=(6, 4, 7),
                           rede=rede, ler_texto=TEXTOS.get, usar_modelo=False, teto_s=620.0)
    assert resultado["janelas_para_a_proxima"] == 1 and resultado["parou_no_teto"] is True
    # a primeira prefeitura vai de 500 a 700 s, e a segunda não começa, porque o teto de 620 s já passou
    assert resultado["prefeituras_com_compra"] == 2 and resultado["orgaos_lidos"] == 1
    assert resultado["prefeituras_para_a_proxima"] == 1
    assert p.TETO_DA_RODADA_S == 50 * 60 and p.PARTE_DA_CONSULTA == 0.7  # 35 minutos da consulta, 50 da rodada, 60 do serviço


# ---------- a recusa do Portal e a janela que não some (14/12/2026: 32 janelas perdidas com HTTP 429, e o resumo dizia 0) ----------

def _recusando(api, recusa, codigo=429, espera="30"):
    """O Portal falso que recusa o pedido em que `recusa(url)` é verdadeiro. Guarda todos os pedidos que recebeu."""
    from email.message import Message

    pedidos = []

    def abrir(url, limite_s, maximo_bytes):
        pedidos.append(url)
        if recusa(url):
            cabecalho = Message()
            if espera:
                cabecalho["Retry-After"] = espera
            raise urllib.error.HTTPError(url, codigo, "Too Many Requests", cabecalho, None)
        return api(url, limite_s, maximo_bytes)

    return abrir, pedidos


def _da_modalidade(numero):
    return lambda url: url.startswith(p.URL_CONSULTA) and f"codigoModalidadeContratacao={numero}&" in url


def _estado_da_consulta(con):
    linha = con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s",
                        (p.CHAVE_DA_CONSULTA,)).fetchone()
    return json.loads(linha[0])


def test_recusa_429_para_a_consulta_no_primeiro_pedido_sem_nova_tentativa_e_sem_partir_a_janela():
    api = Consulta()
    for n in range(1, 22):
        api.compras[date(2026, 10, n)] = [_compra("18000001000101", date(2026, 10, n), n)]
    abrir, pedidos = _recusando(api, lambda url: "dataInicial=20261008" in url)
    rede, esperas = _rede(abrir)
    coleta = p.consultar(rede, date(2026, 10, 1), date(2026, 10, 21), 6, "MG", fatia_dias=7)
    # a primeira janela vem inteira (4 páginas de 2, com a 1 relida no fim), a segunda é recusada no primeiro pedido e a terceira
    # nem é pedida
    assert len(pedidos) == 6 and esperas == []  # um pedido só na janela recusada, e nenhuma espera de nova tentativa
    assert coleta.recusada is True and coleta.parou_no_teto is False
    assert coleta.janelas_lidas == 1 and len(coleta.compras) == 7 and coleta.janelas_partidas == 0 and coleta.perdas == []
    assert coleta.pendentes == [("2026-10-08", "2026-10-14", 6), ("2026-10-15", "2026-10-21", 6)]
    assert rede.recusas == 1 and rede.falhas == 0 and rede.tentativas_extra == 0 and rede.espera_pedida == "30"
    assert rede.erros == {"recusa HTTP 429": 1}
    # a modalidade seguinte da mesma rodada não faz pedido nenhum, e as 3 janelas dela também ficam pendentes
    p.consultar(rede, date(2026, 10, 1), date(2026, 10, 21), 4, "MG", fatia_dias=7, coleta=coleta)
    assert len(pedidos) == 6 and coleta.para_a_proxima == 5
    assert 429 not in p.HTTP_DE_NOVO and p.HTTP_DE_RECUSA == {403, 429}


def test_recusa_403_e_pagina_no_lugar_do_json_tambem_param_no_primeiro_pedido():
    abrir, pedidos = _recusando(Consulta(), lambda url: True, codigo=403, espera=None)
    rede, esperas = _rede(abrir)
    with pytest.raises(p.Recusa, match="HTTP 403"):
        rede.json("https://pncp.gov.br/x")
    assert len(pedidos) == 1 and esperas == [] and rede.espera_pedida is None

    paginas = []

    def captcha(url, limite_s, maximo_bytes):
        paginas.append(url)
        return 200, b"\n<html><body>captcha</body></html>"

    rede, esperas = _rede(captcha)
    with pytest.raises(p.Recusa, match="HTTP 200"):
        rede.json("https://pncp.gov.br/x")
    assert len(paginas) == 1 and esperas == [] and rede.erros == {"recusa HTTP 200": 1}
    assert rede.pedir("https://pncp.gov.br/edital.html").corpo.startswith(b"\n<html>")  # o arquivo baixado pode ser HTML
    assert not issubclass(p.Recusa, p.ERROS_DE_REDE) and not issubclass(p.Recusa, p.FalhaDeRede)


def test_janela_perdida_por_queda_fica_pendente_e_a_ordem_da_rodada_seguinte_comeca_por_ela():
    api = Consulta(dias_mortos=[date(2026, 10, 3)])
    for n in (1, 2, 3, 4):
        api.compras[date(2026, 10, n)] = [_compra("18000001000101", date(2026, 10, n), n)]
    rede, _ = _rede(api, tentativas=2)
    coleta = p.consultar(rede, date(2026, 10, 1), date(2026, 10, 4), 6, "MG", fatia_dias=4)
    assert coleta.perdas == coleta.pendentes == [("2026-10-03", "2026-10-03", 6)] and coleta.para_a_proxima == 1
    assert coleta.recusada is False and len(coleta.compras) == 3
    # no dia seguinte o período anda 1 dia, e a janela que cobre o dia pendente da modalidade 6 vai na frente das outras
    ordem = p.ordem_da_consulta(date(2026, 10, 2), date(2026, 10, 15), (6, 4), 7, coleta.pendentes)
    assert ordem[0] == (date(2026, 10, 2), date(2026, 10, 8), 6)
    assert ordem[1:] == [(date(2026, 10, 9), date(2026, 10, 15), 6), (date(2026, 10, 2), date(2026, 10, 8), 4),
                         (date(2026, 10, 9), date(2026, 10, 15), 4)]
    assert p.toca((date(2026, 10, 3), date(2026, 10, 3), 4), coleta.pendentes) is False  # outra modalidade não conta


def test_levantar_com_recusa_na_consulta_para_de_pedir_grava_as_pendentes_e_a_rodada_seguinte_comeca_por_elas(abrir_banco):
    con = abrir_banco("venda")
    argumentos = dict(inicio=date(2026, 10, 18), fim=date(2026, 10, 20), modalidades=(6, 4, 7), ler_texto=TEXTOS.get,
                      usar_modelo=False)
    abrir, pedidos = _recusando(_api_de_editais(), _da_modalidade(4))
    rede, esperas = _rede(abrir, tentativas=2)
    primeira = p.levantar(con, "venda", VARIAVEL, rede=rede, **argumentos)
    # a modalidade 6 vem em 2 páginas (a 1 é relida no fim), o primeiro pedido da 4 é recusado, e depois disso nenhum pedido sai:
    # nem a modalidade 7, nem o edital das 2 prefeituras que já tinham compra lida
    assert len(pedidos) == 4 and esperas == [1.0, 1.0, 1.0]  # só a pausa de 1 s entre os pedidos da consulta
    assert {k: primeira[k] for k in ("portal_recusou", "recusas", "portal_pediu_espera", "janelas_para_a_proxima",
                                     "janelas_perdidas", "janelas_partidas", "prefeituras_para_a_proxima", "orgaos_lidos",
                                     "parou_no_teto", "pedidos_perdidos", "tentativas_extra", "pausa_da_consulta_s",
                                     "pausa_da_proxima_consulta_s", "erros_de_rede")} == {
        "portal_recusou": True, "recusas": 1, "portal_pediu_espera": "30", "janelas_para_a_proxima": 2,
        "janelas_perdidas": 0, "janelas_partidas": 0, "prefeituras_para_a_proxima": 2, "orgaos_lidos": 0,
        "parou_no_teto": False, "pedidos_perdidos": 0, "tentativas_extra": 0, "pausa_da_consulta_s": 1.0,
        "pausa_da_proxima_consulta_s": 2.0, "erros_de_rede": {"recusa HTTP 429": 1}}
    estado = _estado_da_consulta(con)
    assert estado["pendentes"] == [["2026-10-18", "2026-10-20", 4], ["2026-10-18", "2026-10-20", 7]]
    assert (estado["pausa_s"], estado["recusada"], estado["dia"]) == (2.0, True, "2026-10-20")
    assert comum.tentativas_sem_pessoa(con, p.CHAVE_META) == {}  # nenhuma prefeitura ganhou motivo de falha

    # a rodada seguinte, com o Portal respondendo: a janela que nem foi pedida (a da 7) vem antes da modalidade 6, a recusada (a da 4)
    # vem por último desde 25/12/2026, com a pausa dobrada, e as 2 prefeituras são lidas
    abrir2, pedidos2 = _recusando(_api_de_editais(), lambda url: False)
    rede2, esperas2 = _rede(abrir2, tentativas=2)
    segunda = p.levantar(con, "venda", VARIAVEL, rede=rede2, **argumentos)
    modalidades = [urllib.parse.parse_qs(urllib.parse.urlsplit(u).query)["codigoModalidadeContratacao"][0]
                   for u in pedidos2 if u.startswith(p.URL_CONSULTA)]
    # a 4 e a 7 vêm vazias, e cada uma é perguntada de novo antes de valer
    assert modalidades == ["7", "7", "6", "6", "6", "4", "4"] and esperas2 == [2.0] * 6
    assert segunda["janelas_vazias_sem_prova"] == 2
    assert {k: segunda[k] for k in ("portal_recusou", "janelas_para_a_proxima", "janelas_pendentes_da_rodada_anterior",
                                    "janelas_pendentes_fora_do_periodo", "prefeituras_para_a_proxima", "orgaos_lidos",
                                    "pausa_da_consulta_s", "pausa_da_proxima_consulta_s")} == {
        "portal_recusou": False, "janelas_para_a_proxima": 0, "janelas_pendentes_da_rodada_anterior": 2,
        "janelas_pendentes_fora_do_periodo": 0, "prefeituras_para_a_proxima": 0, "orgaos_lidos": 2,
        "pausa_da_consulta_s": 2.0, "pausa_da_proxima_consulta_s": 2.0}
    assert _estado_da_consulta(con)["pendentes"] == [] and _estado_da_consulta(con)["pausa_s"] == 2.0
    assert _estado_da_consulta(con)["recusados"] == {}


@pytest.mark.parametrize("codigo", [403, 429])
def test_a_janela_recusada_todo_dia_nao_segura_as_outras_nem_os_editais(abrir_banco, monkeypatch, codigo):
    """Até 25/12/2026 a janela recusada era a primeira da consulta seguinte, porque também era pendente, e todo dia parava nela."""
    con, dias = abrir_banco("venda"), []
    for dia in range(3):
        monkeypatch.setattr(p.db, "agora_iso", lambda dia=dia: f"2026-10-{20 + dia}T06:00:00-03:00")
        abrir, pedidos = _recusando(_api_de_editais(), _da_modalidade(6), codigo=codigo)
        resumo = p.levantar(con, "venda", VARIAVEL, inicio=date(2026, 10, 18), fim=date(2026, 10, 20), modalidades=(6, 4, 7),
                            rede=_rede(abrir, tentativas=2)[0], ler_texto=TEXTOS.get, usar_modelo=False)
        modalidades = [urllib.parse.parse_qs(urllib.parse.urlsplit(u).query)["codigoModalidadeContratacao"][0]
                       for u in pedidos if u.startswith(p.URL_CONSULTA)]
        dias.append((modalidades, resumo["portal_recusou"]))
        assert ["2026-10-18", "2026-10-20", 6] in _estado_da_consulta(con)["pendentes"] and resumo["janelas_para_a_proxima"]  # o job avisa da sobra
    # na segunda recusa, noutro dia, a consulta segue sem a janela e a rodada chega aos editais. O 429 fala do robô, e para sempre.
    assert dias == [(["6"], True), (["4", "4", "7", "7", "6"], codigo == 429), (["4", "4", "7", "7", "6"], codigo == 429)]
    marcas = _estado_da_consulta(con)["recusados"]
    assert set(marcas) == {f"2026-10-{n} 6" for n in (18, 19, 20)} and all(m.startswith("o portal recusou 3 vezes") for m in marcas.values())


def test_a_recusa_fica_guardada_por_dia_porque_as_janelas_de_amanha_sao_outras():
    recusados = {"2026-10-09 6": "o portal recusou 2 vezes, a última em 2026-10-21T06:00:00-03:00: HTTP 403",
                 "2026-10-17 6": "o portal recusou 1 vez, a última em 2026-10-21T06:00:00-03:00: HTTP 403"}
    ordem = p.ordem_da_consulta(date(2026, 10, 2), date(2026, 10, 22), (6, 4), 7, [("2026-10-08", "2026-10-21", 6)], recusados)
    # a pendente que não foi recusada na frente, as outras, e no fim as que cobrem dia recusado, a mais recusada por último
    assert [(de.day, m) for de, _, m in ordem] == [(2, 6), (2, 4), (9, 4), (16, 4), (16, 6), (9, 6)]


def test_a_janela_que_cai_todo_dia_vem_por_ultimo_e_a_leitura_boa_apaga_a_marca(abrir_banco):
    con, api = abrir_banco("venda"), _api_de_editais()
    argumentos = dict(inicio=date(2026, 10, 18), fim=date(2026, 10, 20), modalidades=(6,), ler_texto=TEXTOS.get, usar_modelo=False)
    api.dias_mortos = {date(2026, 10, 19)}
    p.levantar(con, "venda", VARIAVEL, rede=_rede(api, tentativas=2)[0], **argumentos)
    assert set(p.ler_recusados_da_consulta(con, date(2026, 10, 18))) == {"2026-10-19 6"}
    assert p.ler_recusados_da_consulta(con, date(2026, 10, 20)) == {}  # o dia que saiu do período sai junto
    api.dias_mortos = set()
    p.levantar(con, "venda", VARIAVEL, rede=_rede(api, tentativas=2)[0], **argumentos)
    assert p.ler_recusados_da_consulta(con, date(2026, 10, 18)) == {}


def test_levantar_com_janela_perdida_por_queda_diz_no_resumo_e_grava_para_a_rodada_seguinte(abrir_banco):
    con = abrir_banco("venda")
    api = _api_de_editais()
    api.dias_mortos = {date(2026, 10, 19)}
    resultado = p.levantar(con, "venda", VARIAVEL, inicio=date(2026, 10, 18), fim=date(2026, 10, 20), modalidades=(6,),
                           rede=_rede(api, tentativas=2)[0], ler_texto=TEXTOS.get, usar_modelo=False)
    # antes do conserto o resumo dizia janelas_perdidas 1 e janelas_para_a_proxima 0, e a janela não ficava em lugar nenhum
    assert (resultado["janelas_perdidas"], resultado["janelas_para_a_proxima"], resultado["portal_recusou"]) == (1, 1, False)
    assert resultado["parou_no_teto"] is False and resultado["orgaos_lidos"] == 2  # a queda não para a rodada
    assert _estado_da_consulta(con)["pendentes"] == [["2026-10-19", "2026-10-19", 6]]
    assert _estado_da_consulta(con)["pausa_s"] == 1.0  # a queda de rede não muda a pausa, só a recusa


def test_levantar_com_recusa_no_edital_para_a_rodada_e_a_prefeitura_recusada_vai_para_o_fim_da_fila(abrir_banco):
    con = abrir_banco("venda")
    abrir, pedidos = _recusando(_api_de_editais(), lambda url: url.endswith("/arquivos") and ABADIA in url, codigo=403)
    resultado = p.levantar(con, "venda", VARIAVEL, inicio=date(2026, 10, 18), fim=date(2026, 10, 20), modalidades=(6,),
                           rede=_rede(abrir, tentativas=2)[0], ler_texto=TEXTOS.get, usar_modelo=False)
    # Abadia é a primeira da fila e é recusada no primeiro pedido dela, e Abaeté fica para a próxima sem pedido nenhum
    assert len([u for u in pedidos if not u.startswith(p.URL_CONSULTA)]) == 1
    assert {k: resultado[k] for k in ("portal_recusou", "recusas", "prefeituras_para_a_proxima", "orgaos_lidos",
                                      "falha_rede", "janelas_para_a_proxima", "pausa_da_proxima_consulta_s")} == {
        "portal_recusou": True, "recusas": 1, "prefeituras_para_a_proxima": 2, "orgaos_lidos": 0, "falha_rede": 0,
        "janelas_para_a_proxima": 0, "pausa_da_proxima_consulta_s": 1.0}
    assert comum.tentativas_sem_pessoa(con, p.CHAVE_META) == {ABADIA: f"{comum.hoje()} recusa"}
    assert comum.fila([ABADIA, ABAETE], comum.tentativas_sem_pessoa(con, p.CHAVE_META)) == [ABAETE, ABADIA]


def test_pausa_da_consulta_dobra_ate_o_teto_e_a_linha_ilegivel_nao_derruba_a_rodada(abrir_banco):
    con = abrir_banco("venda")
    assert p.ler_estado_da_consulta(con) == ([], p.PAUSA_DA_CONSULTA_S) == ([], 1.0)
    argumentos = dict(inicio=date(2026, 10, 20), fim=date(2026, 10, 20), modalidades=(6,), usar_modelo=False)
    pausas = []
    for _ in range(5):
        abrir, _pedidos = _recusando(_api_de_editais(), lambda url: True)
        pausas.append(p.levantar(con, "venda", VARIAVEL, rede=_rede(abrir)[0], **argumentos)["pausa_da_proxima_consulta_s"])
    assert pausas == [2.0, 4.0, 8.0, 8.0, 8.0] and p.PAUSA_DA_CONSULTA_TETO_S == 8.0
    with comum.db.escrever(con):
        con.execute("UPDATE identidade_do_banco_e_ponto_de_parada_de_cada_fonte SET valor = 'isto nao e json' WHERE chave = %s",
                    (p.CHAVE_DA_CONSULTA,))
    assert p.ler_estado_da_consulta(con) == ([], 1.0)
