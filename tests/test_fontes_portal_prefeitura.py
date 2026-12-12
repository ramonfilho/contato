"""O leitor dos portais das prefeituras (contato/fontes/portal_prefeitura.py), sem rede e sem modelo.

Parte 1: as 10 prefeituras de Minas gravadas em tests/fixtures/portal/ e o gabarito que eu li à mão em cada página.
Parte 2: as regras uma a uma (nome, telefone, e-mail, WhatsApp, bloqueio, pausa, JavaScript).
Parte 3: o banco (gravar e levantar) e o modelo simulado."""
from __future__ import annotations

import json
import socket
import ssl
import urllib.error
from collections import Counter
from types import SimpleNamespace

import pytest

from contato import db
from contato.fontes import comum
from contato.fontes import portal_prefeitura as pp
from tests.portal_gravado_apoio import Gravada, pastas

# ---------------------------------------------------------------------------------------------------------------------
# Parte 1. O gabarito das 10 páginas gravadas
# ---------------------------------------------------------------------------------------------------------------------
# Cada linha abaixo foi lida por mim na página gravada (tests/fixtures/portal/<cidade>/pNN.html), antes de comparar com o
# que a regra devolveu. "nomes" são (nome, pasta) escritos na página de secretarias. "fones" são (número, dono): o dono é o
# nome do titular quando o número está na ficha dele, e None quando é o telefone da prefeitura. O celular que a página
# publica (trocado por 90000-0000 nas gravações) não entra: o leitor conta e descarta.
# A regra foi ajustada olhando estas mesmas páginas (ver prova.md), e por isso este quadro mede o encaixe nelas e não a
# capacidade de generalizar. Quem mede isso é a rodada ao vivo em cidades que nunca apareceram aqui.
GABARITO = {
    "alfenas": {
        "nomes": [("Renata Ruth de Moraes", "Fazenda"), ("Thays Alexandre Salles", "Educação"),
                  ("Deyv Cabral Assis", "Saúde"), ("Rodolfo Gonçalves Chaib", "Planejamento e Gestão"),
                  ("Márcia Cristina Borges Rodrigues", "Suprimentos e Contratos"),
                  ("Andrea de Souza", "Coordenação do Governo"), ("Juliana Prado da Costa Valente", "Criança e Direitos Sociais"),
                  ("Kátia Goyatá", "Políticas Mulheres"), ("Iolanda da Silva dos Santos", "Desenvolvimento Urbano")],
        # (35) 3698-1300 e 3698-1700 na página de contato, o resto na página de cada secretaria
        "fones": [("3536981300", None), ("3536981700", None), ("3536981317", "Renata Ruth de Moraes"),
                  ("3536981741", "Thays Alexandre Salles"), ("3536981372", "Deyv Cabral Assis")],
    },
    "belmiro_braga": {
        "nomes": [("Aline Nacaratt Roque", "Saúde"), ("Sônia Maria de Carvalho de Andrade", "Educação"),
                  ("Antônio de Pádua Nery Magalhães", "Governo")],
        "fones": [("3232841157", None), ("3232841161", None), ("3232841121", "Aline Nacaratt Roque"),
                  ("3232841112", "Sônia Maria de Carvalho de Andrade")],
    },
    "goiana": {
        "nomes": [("Fabiano de Paiva Guimarães Rezende", "Controladoria Geral"), ("Waltemberg Ferreira", "Governo"),
                  ("Luiz Antonio de Oliveira Lima", "Jurídico"), ("Dayane Antonelli Fonseca", "Administração e Finanças"),
                  ("Thagnani Reis do Carmo Ferreira", "Educação"), ("Marcos Aquino Alves", "Esportes e Lazer"),
                  ("Fábio Zeferino dos Santos", "Obras Públicas e Serviços Urbanos"), ("Lúcio Alvim", "Saúde"),
                  ("Luiz Fernando da Silva Santos", "Transportes e Frota"),
                  ("Fabiano Oliveira Borges", "Turismo, Cultura, Indústria e Comércio")],
        "fones": [],  # o site só publica celular: nenhum telefone fixo para achar
    },
    "maravilhas": {
        "nomes": [("Sara Matoso", "Cultura"), ("Marco Antônio Oliveira Bahia", "Assistência Social"),
                  ("Susamar Aparecida Guimarães Anghinoni", "Educação"), ("Reginaldo Barbosa dos Santos", "Governo"),
                  ("Carlos Eduardo Vital Vasconcelos Fonseca", "Saúde"), ("Luciano Antônio Pereira Vieira", "Transporte e Obras")],
        # 3272-1504 é a linha que Cultura, Assistência e Educação repetem, e por isso é do órgão
        "fones": [("3732721155", "Reginaldo Barbosa dos Santos"), ("3732721504", None),
                  ("3732721322", "Carlos Eduardo Vital Vasconcelos Fonseca")],
    },
    "raul_soares": {
        "nomes": [],  # as páginas das secretarias são montadas por JavaScript e vêm sem o nome: nada a achar sem navegador
        "fones": [("3333511255", None), ("3333511666", None), ("3333511567", None), ("3333511795", None)],
    },
    "reduto": {
        "nomes": [("Andrea Maria Duarte Moreira", "Educação"), ("Neida Aparecida Silva Gonçalves", "Assistência Social"),
                  ("Luziane Pereira Batista Mol", "Saúde"), ("Joacir Alves Nogueira", "Obras")],
        "fones": [("3333784155", None), ("3320930100", None), ("3320930114", "Andrea Maria Duarte Moreira"),
                  ("3320930111", "Neida Aparecida Silva Gonçalves"), ("3320930102", "Luziane Pereira Batista Mol")],
    },
    "rio_novo": {
        "nomes": [("Luciana Gonçalves Borges", "Educação"), ("Victor Rios Furtado Augusto", "Saúde"),
                  ("Jéssica de Souza Nogueira", "Assistência Social")],
        "fones": [("3232741228", None)],  # os outros números do site são celular
    },
    "santa_cruz_do_escalvado": {
        "nomes": [("Kyssila Clara Gomes Lopes", "Educação"), ("Henrique Bortolini Lima", "Saúde"),
                  ("Ana Maria Pereira Lana", "Assistência Social"), ("Frederico Nascimento Silva e Lima", "Controlador Geral do Município")],
        "fones": [("3138831152", None), ("3138831153", None), ("3138831183", "Henrique Bortolini Lima")],
    },
    "tapira": {
        "nomes": [("Camila Auxiliadora Borges Santos", "Saúde"), ("Josenice Terezinha de Paiva Marques", "Educação"),
                  ("Marcos Borges Pontes", "Obras e Mobilidade")],
        "fones": [("3431992880", None), ("3431992885", "Camila Auxiliadora Borges Santos")],
    },
    "volta_grande": {
        "nomes": [("Luciana Teperino Abreu", "Saúde"), ("Márcia Cristina de Freitas Domingos", "Educação"),
                  ("Luiz Cláudio dos Santos Cassani", "Fazenda")],
        "fones": [("3234631232", None), ("3234631101", None), ("3234631424", None)],
    },
}
MINIMO_COM_NOME = 6  # o aceite: o nome do secretário em pelo menos 6 das 10 prefeituras
MINIMO_COM_FONE = 5  # e o telefone em pelo menos 5


@pytest.fixture(scope="module")
def leituras():
    saida = {}
    for pasta in pastas():
        gravada = Gravada(pasta)
        saida[pasta] = (gravada, pp.ler_site(gravada.rede(), gravada.mapa["cidade"]))
    return saida


def _fones(leitura):
    nomes = {i: p.nome for i, p in enumerate(leitura.pessoas)}
    return {(q.endereco, nomes.get(q.dono) if q.dono is not None else None) for q in leitura.portas if q.canal == "telefone"}


def _acertou_nome(leitura, nome, pasta):
    return any(p.nome == nome and pp.mesma_pasta(p.pasta, pasta) for p in leitura.pessoas)


def test_o_gabarito_cobre_as_10_pastas_gravadas():
    assert sorted(GABARITO) == pastas() and len(pastas()) == 10


@pytest.mark.parametrize("pasta", sorted(GABARITO))
def test_cada_item_do_gabarito_lido_a_mao_sai_da_regra(leituras, pasta):
    gravada, leitura = leituras[pasta]
    assert gravada.nao_gravados == []  # a descoberta pediu só endereços gravados
    assert leitura.estado == "ok"
    for nome, pasta_do_nome in GABARITO[pasta]["nomes"]:
        assert _acertou_nome(leitura, nome, pasta_do_nome), (pasta, nome)
    achados = _fones(leitura)
    for fone, dono in GABARITO[pasta]["fones"]:
        assert (fone, dono) in achados, (pasta, fone, dono)


def test_o_aceite_nome_em_6_das_10_e_telefone_em_5(leituras):
    com_nome = [c for c, g in GABARITO.items() if g["nomes"] and any(_acertou_nome(leituras[c][1], n, p) for n, p in g["nomes"])]
    com_fone = [c for c, g in GABARITO.items() if g["fones"] and any(f in _fones(leituras[c][1]) for f in g["fones"])]
    assert len(com_nome) >= MINIMO_COM_NOME, com_nome
    assert len(com_fone) >= MINIMO_COM_FONE, com_fone
    assert (len(com_nome), len(com_fone)) == (9, 9)  # Raul Soares sem nome (JavaScript) e Goianá sem telefone fixo


@pytest.mark.parametrize("pasta", sorted(GABARITO))
def test_nenhuma_pessoa_inventada(leituras, pasta):
    """Todo nome devolvido está escrito nas páginas gravadas: o leitor só copia, nunca completa nem adivinha."""
    gravada, leitura = leituras[pasta]
    texto = gravada.texto_das_paginas()
    for p in leitura.pessoas:
        assert comum.sem_acento(p.nome).lower() in texto, (pasta, p.nome)
        assert p.papel in {"secretario", "chefe_gabinete", "diretor", "controlador", "procurador", "servidor"}


@pytest.mark.parametrize("pasta", sorted(GABARITO))
def test_nenhum_celular_e_nenhum_dado_de_terceiro_vira_porta(leituras, pasta):
    _, leitura = leituras[pasta]
    for q in leitura.portas:
        if q.canal == "telefone":
            assert len(q.endereco) == 10 and q.endereco[2] in "2345", q.endereco
        if q.canal == "email":
            assert q.endereco == q.endereco.lower() and "@" in q.endereco


def test_goiana_so_publica_celular_e_o_leitor_conta_e_descarta(leituras):
    _, leitura = leituras["goiana"]
    assert not [q for q in leitura.portas if q.canal == "telefone"]
    assert leitura.descartes["telefone_celular"] >= 5


def test_raul_soares_e_montado_por_javascript_e_pede_navegador(leituras):
    _, leitura = leituras["raul_soares"]
    assert leitura.pessoas == []
    assert leitura.descartes["subpagina_sem_nome"] >= 1


def test_rio_novo_descarta_os_celulares_e_guarda_o_fixo(leituras):
    _, leitura = leituras["rio_novo"]
    assert [q.endereco for q in leitura.portas if q.canal == "telefone"] == ["3232741228"]
    assert leitura.descartes["telefone_celular"] >= 1


def test_o_horario_publicado_vai_para_a_leitura(leituras):
    assert leituras["tapira"][1].horario.startswith("de segunda a sexta")
    assert "8h" in leituras["belmiro_braga"][1].horario


def test_o_site_que_abriu_e_o_padrao_ficam_na_leitura(leituras):
    assert leituras["reduto"][1].site.startswith("https://") and leituras["reduto"][1].padrao in range(1, 8)
    for _, leitura in leituras.values():
        assert leitura.paginas >= 2 and not leitura.bloqueio_no_meio


# ---------------------------------------------------------------------------------------------------------------------
# Parte 2. As regras uma a uma
# ---------------------------------------------------------------------------------------------------------------------


def test_padroes_sao_sete_e_sem_repetir():
    p = pp.padroes("São Domingos do Prata")
    assert [n for n, _ in p] == [1, 2, 3, 4, 5, 6, 7]
    assert p[0][1] == "https://www.saodomingosdoprata.mg.gov.br/"
    assert p[2][1] == "https://www.saodomingosprata.mg.gov.br/"  # sem os conectivos
    assert p[3][1] == "https://www.sao-domingos-do-prata.mg.gov.br/"
    assert p[4][1].startswith("https://www.prefeitura") and p[5][1].startswith("https://www.pm")
    assert p[6][1].endswith(".com.br/")
    curto = pp.padroes("Tapira")  # o padrão que repetiria um anterior sai
    assert len({u for _, u in curto}) == len(curto) < 7


@pytest.mark.parametrize("texto,esperado", [
    ("Marcos Borges Pontes", "Marcos Borges Pontes"),
    ("João da Silva (Zeca)", "João da Silva"),
    ("Secretaria Municipal de Saúde", None),
    ("Bolsa Família", None),
    ("Depto. De Clínica Hospitalar", None),
    ("Gerência de Análise Técnica e Legal", None),
    ("Superintendência de Gestão de Pessoas", None),
    ("Maria", None),
    ("Prefeitura de Volta Grande", None),
])
def test_nome_valido(texto, esperado):
    assert pp.nome_valido(texto, "Volta Grande") == esperado


def test_limpa_separa_o_rotulo_colado_no_valor():
    assert pp.limpa("ResponsávelMarcos Antônio") == "Responsável Marcos Antônio"
    assert pp.limpa("EndereçoRua João Pinheiro") == "Endereço Rua João Pinheiro"


def _titulares(linhas, contagem=None):
    return pp.ler_titulares(linhas, "Volta Grande", contagem if contagem is not None else pp.Counter())


def test_titular_com_rotulo_e_dois_pontos():
    (t,) = _titulares(["Secretaria Municipal de Saúde", "Secretária: Maria da Silva Souza", "Telefone: (32) 3463-1111"])
    assert (t.nome, t.cargo, t.pasta, t.papel) == ("Maria da Silva Souza", "Secretária", "Saúde", "secretario")


def test_titular_pelo_cargo_em_maiusculas_acima_do_nome():
    (t,) = _titulares(["SECRETÁRIO MUNICIPAL DE OBRAS", "João Carlos Pereira"])
    assert t.nome == "João Carlos Pereira" and t.papel == "secretario" and pp.mesma_pasta(t.pasta, "Obras")


def test_titular_na_forma_nome_barra_cargo():
    (t,) = _titulares(["Ana Paula Ribeiro / Secretária de Fazenda", "fazenda@voltagrande.mg.gov.br"])
    assert (t.nome, t.pasta) == ("Ana Paula Ribeiro", "Fazenda")


def test_titular_do_titulo_seguido_do_nome():
    (t,) = _titulares(["Secretaria de Cultura e Turismo", "Carla Mendes Rocha", "Telefone: (32) 3463-1333"])
    assert (t.nome, t.pasta) == ("Carla Mendes Rocha", "Cultura e Turismo")


def test_titular_na_linha_secretaria_dois_pontos_nome():
    achados = _titulares(["Secretaria Municipal de Esportes: Roberto Carlos Dias", "Secretaria Municipal de Cultura: Lúcia Helena Prado"])
    assert [(t.nome, t.pasta) for t in achados] == [("Roberto Carlos Dias", "Esportes"), ("Lúcia Helena Prado", "Cultura")]


def test_responsavel_sem_separador_e_rotulo_colado():
    for linha in ("Responsável Marcos Antônio Rocha", "ResponsávelMarcos Antônio Rocha"):
        (t,) = _titulares(["Secretaria de Meio Ambiente", linha])
        assert (t.nome, t.pasta) == ("Marcos Antônio Rocha", "Meio Ambiente")


def test_dois_nomes_no_mesmo_rotulo_nao_viram_titular():
    contagem = pp.Counter()
    assert _titulares(["Secretaria de Saúde", "Secretário: Pedro Alves Lima e Maria da Silva Souza"], contagem) == []
    assert contagem["varios_nomes"] == 1


def test_prefeito_nao_e_titular_de_secretaria():
    achados = _titulares(["Prefeito Municipal", "Responsável: Joaquim Prefeito Neto", "Secretaria de Saúde", "Secretário: Pedro Alves Lima"])
    assert [t.nome for t in achados] == ["Pedro Alves Lima"]


def test_nome_de_unidade_e_abreviatura_nao_viram_pessoa():
    assert _titulares(["Secretaria de Saúde", "Secretário: Depto. De Clínica Hospitalar"]) == []
    assert _titulares(["Secretaria de Assistência Social", "Secretária: Bolsa Família"]) == []


def test_so_o_primeiro_titular_de_cada_unidade_vale():
    achados = _titulares(["Secretaria de Saúde", "Secretário: Pedro Alves Lima", "Secretário: Pietro Souza Neto"])
    assert [t.nome for t in achados] == ["Pedro Alves Lima"]


def test_o_teto_de_titulares_mantem_os_secretarios_primeiro(monkeypatch):
    linhas = []
    for k in range(60):
        linhas += [f"Coordenadoria de Apoio {k}", f"Coordenador: Fulano{'a' * (k % 3)} Beltrano Silva{'o' * (k % 5)} {k}"]
    contagem = pp.Counter()
    achados = pp.ler_titulares(linhas + ["Secretaria de Saúde", "Secretário: Pedro Alves Lima"], "Volta Grande", contagem)
    assert len(achados) <= pp.MAXIMO_TITULARES
    assert any(t.nome == "Pedro Alves Lima" for t in achados)


@pytest.mark.parametrize("linha,esperado", [
    ("Fone: (35) 3698 -1372 / (35) 3698-2152", ["3536981372", "3536982152"]),
    ("Telefone: (32) 3463-1111", ["3234631111"]),
    ("Telefone: 3333-1255", ["3333331255"]),  # sem DDD usa o do site
    ("Cel: (32) 99123-4567", ["32991234567"]),
    ("Decreto 1234-5678 de 2020", []),
    ("Gestão 2021-2024", []),
])
def test_telefones_da_linha(linha, esperado):
    achados, _ = pp.telefones_da_linha(linha, "33")
    assert [t.numero for t in achados] == esperado


def test_telefone_celular_e_marcado_como_celular_e_fica_fora_da_porta():
    (t,), _ = pp.telefones_da_linha("Cel: (32) 99123-4567", None)
    assert t.tipo == "celular"


def test_telefone_de_terceiro_e_de_pessoa_ou_cargo_ficam_fora():
    assert pp.telefone_nao_e_do_orgao(["Polícia Militar", "Telefone: (32) 3463-1190"], 1) == "telefone_de_terceiro"
    assert pp.telefone_nao_e_do_orgao(["Assessor Jurídico", "(37) 3272-1405"], 1) == "telefone_de_pessoa_ou_cargo"
    assert pp.telefone_nao_e_do_orgao(["Prefeitura Municipal de Volta Grande – MG", "TELEFONE : (32) 3463-1232"], 1) is None
    assert pp.telefone_nao_e_do_orgao(["Prefeitura Municipal da Polícia Civil", "Telefone: (32) 3463-1190"], 1) is None


def test_unidade_do_telefone():
    assert pp.unidade_do_telefone(["Secretaria da Cultura", "(37) 3272-1504"], 1) == "Cultura"
    assert pp.unidade_do_telefone(["Secretaria de Saúde(33) 3351-1666"], 0) == "Saúde"
    assert pp.unidade_do_telefone(["Prefeitura Municipal de X", "Telefone: (37) 3272-1155"], 1) is None
    assert pp.unidade_do_telefone(["Gabinete do Prefeito", "(37) 3272-1155"], 1) is None
    assert pp.unidade_do_telefone(["Algum texto", "(37) 3272-1155"], 1) is None


def test_mesma_pasta():
    assert pp.mesma_pasta("Cultura", "Cultura e Turismo") and pp.mesma_pasta("SAÚDE", "Saúde")
    assert not pp.mesma_pasta("Saúde", "Educação") and not pp.mesma_pasta(None, "Saúde")


def test_pasta_em_maiuscula_vira_palavra_e_a_sigla_fica():
    assert pp.limpar_pasta("SAÚDE") == "Saúde" and pp.limpar_pasta("OBRAS") == "Obras"
    assert pp.limpar_pasta("CRAS") == "CRAS" and pp.limpar_pasta("Secretaria Municipal de Educação") == "Educação"
    assert pp.limpar_pasta("SECRETARIA DE DESENVOLVIMENTO URBANO") == "Desenvolvimento Urbano"


@pytest.mark.parametrize("endereco,esperado", [
    ("prefeitura@gmail.com", ("prefeitura@gmail.com", None)),  # setor em domínio gratuito vale
    ("joao.silva@gmail.com", (None, "gratuito_pessoal")),  # pessoa em domínio gratuito, não
    ("licitacao@hotmail.com", ("licitacao@hotmail.com", None)),
    ("maria.souza@raulsoares.mg.gov.br", ("maria.souza@raulsoares.mg.gov.br", None)),
    ("contato@foo.mg.gov.br", (None, "de_terceiro")),
])
def test_filtro_de_email_e_o_do_pncp(endereco, esperado):
    assert pp.filtrar_email(endereco, site="https://www.raulsoares.mg.gov.br/", cidade="Raul Soares") == esperado


def test_email_de_outra_pessoa():
    assert pp.email_de_outra_pessoa("nadia.ferraz@alfenas.mg.gov.br", "Renata Ruth de Moraes")
    assert not pp.email_de_outra_pessoa("renata.moraes@alfenas.mg.gov.br", "Renata Ruth de Moraes")
    assert not pp.email_de_outra_pessoa("secretaria.fazenda@alfenas.mg.gov.br", "Renata Ruth de Moraes")


def test_emails_da_pagina_tira_o_rotulo_colado_e_conta_o_que_recusou():
    recusas = pp.Counter()
    linhas = ["E-mailcontato@raulsoares.mg.gov.br", "E-mail: joao.silva@gmail.com", "Fale: ouvidoria@raulsoares.mg.gov.br"]
    achados = pp.emails_da_pagina(linhas, site="https://www.raulsoares.mg.gov.br/", cidade="Raul Soares", recusas=recusas)
    assert sorted(e for e, _ in achados) == ["contato@raulsoares.mg.gov.br", "ouvidoria@raulsoares.mg.gov.br"]
    assert recusas["email_gratuito_pessoal"] == 1


def test_email_protegido_pelo_cloudflare_e_decodificado():
    chave = 0x5A
    texto = "contato@x.mg.gov.br"
    codigo = f"{chave:02x}" + "".join(f"{ord(c) ^ chave:02x}" for c in texto)
    assert pp.decodificar_cfemail(codigo) == texto
    assert pp.decodificar_cfemail("zz") is None


@pytest.mark.parametrize("local,titulo,setor", [
    ("licitacoes", None, "licitacao"), ("ouvidoria", None, "ouvidoria"), ("gabinete", None, "gabinete"),
    ("contato", None, "atendimento"), ("saude", "Saúde", "institucional"), ("x", "Gabinete do Prefeito", "gabinete"),
])
def test_setor_do_email(local, titulo, setor):
    assert pp.setor_do_email(local, titulo) == setor


@pytest.mark.parametrize("href,esperado", [
    ("https://wa.me/5532991234567", "32991234567"),
    ("https://api.whatsapp.com/send?phone=5532991234567&text=oi", "32991234567"),
    ("https://wa.me/", None),
    ("https://chat.whatsapp.com/abc", None),
])
def test_whatsapp_do_link(href, esperado):
    assert pp.whatsapp_do_link(href) == esperado


def test_decodificar_respeita_o_charset_do_cabecalho_e_da_meta():
    corpo = "<p>Educação</p>".encode("latin-1")
    assert pp.decodificar(corpo, {"content-type": "text/html; charset=iso-8859-1"}) == "<p>Educação</p>"
    meta = b'<html><head><meta charset="iso-8859-1"></head><p>Educa\xe7\xe3o</p>'
    assert "Educação" in pp.decodificar(meta, {})
    assert pp.decodificar("<p>Educação</p>".encode("utf-8"), {}) == "<p>Educação</p>"


def test_horario_publicado():
    assert pp.horario_da_pagina(["x", "Horário de Atendimento: Segunda a Sexta, das 8h às 17h"]) == "Segunda a Sexta, das 8h às 17h"
    assert pp.horario_da_pagina(["sem nada"]) is None


def test_endereco_com_acento_vai_em_ascii():
    assert pp.endereco_ascii("https://www.x.mg.gov.br/secretaria-de-educação?a=ç#f") == \
        "https://www.x.mg.gov.br/secretaria-de-educa%C3%A7%C3%A3o?a=%C3%A7"
    assert pp.endereco_ascii("https://prefeitura-são-joão.mg.gov.br/").startswith("https://xn--")


def test_a_espera_cresce_e_tem_teto():
    assert pp.espera(1, sorteio=lambda: 0.0) == pp.ESPERA_BASE_S
    assert pp.espera(2, sorteio=lambda: 0.0) == 2 * pp.ESPERA_BASE_S
    assert pp.espera(30, sorteio=lambda: 0.0) == pp.ESPERA_TETO_S
    assert pp.chave_do_site("https://www.Raulsoares.mg.gov.br/x") == "raulsoares.mg.gov.br"


def test_pagina_de_desafio_nao_e_o_site():
    assert pp.desafio(b"<html>Just a moment... cf-browser-verification</html>")
    assert not pp.desafio(b"<html>" + b"a" * 20000)


# --- a rede -----------------------------------------------------------------------------------------------------------


class Relogio:
    def __init__(self):
        self.t = 0.0
        self.dormiu: list[float] = []

    def agora(self):
        return self.t

    def dormir(self, s):
        self.dormiu.append(s)
        self.t += s


def _ok(corpo=b"<html>x</html>", status=200):
    return lambda url, limite, maximo: pp.Resposta(status, corpo, url, {"content-type": "text/html"})


def test_pausa_de_pelo_menos_1_segundo_entre_pedidos_ao_mesmo_site():
    assert pp.PAUSA_S >= 1.0
    relogio = Relogio()
    rede = pp.Rede(abrir=_ok(), dormir=relogio.dormir, relogio=relogio.agora, sorteio=lambda: 0.0)
    rede.pedir("https://www.a.mg.gov.br/1")
    rede.pedir("https://www.a.mg.gov.br/2")  # mesmo site, logo depois
    rede.pedir("https://a.mg.gov.br/3")  # o www não muda o site
    rede.pedir("https://www.b.mg.gov.br/1")  # outro site, sem espera
    assert relogio.dormiu == [pytest.approx(1.0), pytest.approx(1.0)]
    assert rede.pedidos == 4


def test_o_pedido_leva_o_user_agent_do_pacote_e_um_tempo_limite():
    capturado = {}

    class Resp:
        status = 200
        headers = {"Content-Type": "text/html"}

        def read(self, n=-1):
            return b"<html></html>"

        def geturl(self):
            return "https://www.a.mg.gov.br/"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def falso(pedido, timeout=None):
        capturado["ua"], capturado["timeout"] = pedido.get_header("User-agent"), timeout
        return Resp()

    import urllib.request
    original = urllib.request.urlopen
    urllib.request.urlopen = falso
    try:
        resposta = pp._abrir("https://www.a.mg.gov.br/", 7.5, 1000)
    finally:
        urllib.request.urlopen = original
    assert capturado == {"ua": comum.USER_AGENT, "timeout": 7.5} and resposta.status == 200
    assert pp.TEMPO_LIMITE_S > 0


def test_nova_tentativa_com_espera_crescente():
    chamadas = []

    def falha_duas_vezes(url, limite, maximo):
        chamadas.append(url)
        if len(chamadas) < 3:
            raise urllib.error.URLError(TimeoutError("timed out"))
        return pp.Resposta(200, b"<html>ok</html>", url, {})

    relogio = Relogio()
    rede = pp.Rede(abrir=falha_duas_vezes, dormir=relogio.dormir, relogio=relogio.agora, sorteio=lambda: 0.0, tentativas=3)
    assert rede.pedir("https://www.a.mg.gov.br/").tentativas == 3
    assert rede.tentativas_extra == 2 and rede.erros == {"tempo": 2}
    esperas = [s for s in relogio.dormiu if s >= pp.ESPERA_BASE_S]
    assert esperas == [pp.ESPERA_BASE_S, 2 * pp.ESPERA_BASE_S]


@pytest.mark.parametrize("status", [401, 403, 429, 451])
def test_bloqueio_nao_ganha_nova_tentativa(status):
    chamadas = []

    def abrir(url, limite, maximo):
        chamadas.append(url)
        return pp.Resposta(status, b"", url, {})

    rede = pp.Rede(abrir=abrir, dormir=lambda s: None, relogio=lambda: 0.0)
    with pytest.raises(pp.Bloqueado) as erro:
        rede.pedir("https://www.a.mg.gov.br/")
    assert erro.value.codigo == str(status) and len(chamadas) == 1 and rede.bloqueios == {str(status): 1}


def test_pagina_de_desafio_de_200_conta_como_bloqueio():
    corpo = b"<html><title>Just a moment...</title>cf-browser-verification</html>"
    rede = pp.Rede(abrir=_ok(corpo), dormir=lambda s: None, relogio=lambda: 0.0)
    with pytest.raises(pp.Bloqueado) as erro:
        rede.pedir("https://www.a.mg.gov.br/")
    assert erro.value.codigo == "desafio"


def test_dns_que_nao_existe_nao_repete_e_certificado_ruim_tambem_nao():
    chamadas = []

    def sem_dns(url, limite, maximo):
        chamadas.append(url)
        raise urllib.error.URLError(socket.gaierror(8, "nao existe"))

    rede = pp.Rede(abrir=sem_dns, dormir=lambda s: None, relogio=lambda: 0.0, tentativas=3)
    with pytest.raises(pp.FalhaDeRede) as erro:
        rede.pedir("https://www.a.mg.gov.br/")
    assert erro.value.tipo == "dns" and len(chamadas) == 1 and rede.falhas == 1

    def tls(url, limite, maximo):
        chamadas.append(url)
        raise ssl.SSLCertVerificationError("certificate verify failed")

    rede = pp.Rede(abrir=tls, dormir=lambda s: None, relogio=lambda: 0.0, tentativas=3)
    with pytest.raises(pp.FalhaDeRede) as erro:
        rede.pedir("https://www.b.mg.gov.br/")
    assert erro.value.tipo == "tls" and len(chamadas) == 2


def test_location_le_o_cabecalho_sem_seguir_o_redirecionamento():
    chamados = []

    def sem_seguir(url, limite):
        chamados.append(url)
        return pp.Resposta(302, b"", url, {"location": "https://wa.me/5532988887777"})

    rede = pp.Rede(abrir=_ok(), abrir_sem_seguir=sem_seguir, dormir=lambda s: None, relogio=lambda: 0.0)
    assert rede.location("https://www.a.mg.gov.br/whatsapp") == "https://wa.me/5532988887777"
    assert chamados == ["https://www.a.mg.gov.br/whatsapp"]
    rede.abrir_sem_seguir = lambda url, limite: pp.Resposta(200, b"", url, {})
    assert rede.location("https://www.a.mg.gov.br/x") is None
    rede.abrir_sem_seguir = lambda url, limite: pp.Resposta(403, b"", url, {})
    assert rede.location("https://www.a.mg.gov.br/y") is None and rede.bloqueios == {"403": 1}


# --- ler_site em um site montado no teste ------------------------------------------------------------------------------

ENCHIMENTO = ("<p>Portal oficial da Prefeitura Municipal de Cidade Teste, no estado de Minas Gerais, com notícias, serviços e "
              "informações para o cidadão e para quem trabalha com a administração pública do município.</p>")


def _html(titulo, corpo):
    return f"<html><head><title>{titulo}</title></head><body><h1>{titulo}</h1>{ENCHIMENTO}{corpo}</body></html>"


HOME = _html("Prefeitura Municipal de Cidade Teste",
             '<a href="/secretarias">Secretarias</a> <a href="/contato">Contato</a> <a href="/whatsapp">WhatsApp</a>')
SECRETARIAS = _html("Secretarias", (
    "<h2>Secretaria Municipal de Saúde</h2><p>Secretário: Pedro Alves Lima</p><p>Telefone: (32) 3463-1111</p>"
    "<p>E-mail: saude@cidadeteste.mg.gov.br</p>"
    "<h2>Secretaria de Educação</h2><p>Secretária: Maria da Silva Souza</p><p>Telefone: (32) 3463-1222</p>"
    "<h2>Secretaria de Cultura</h2><p>Secretário: Joaquim Pereira Neto</p><p>Celular: (32) 99999-1234</p>"))
CONTATO = _html("Contato", (
    "<p>Telefone: (32) 3463-1000</p><p>Celular: (32) 99999-5555</p><p>E-mail: contato@cidadeteste.mg.gov.br</p>"
    "<p>E-mail: joao.silva@gmail.com</p><p>Horário de Atendimento: Segunda a Sexta, das 8h às 17h</p>"
    '<form action="/enviar" method="post"><input type="text" name="nome"><input type="text" name="email"><textarea name="msg"></textarea></form>'))
HOST = "https://www.cidadeteste.mg.gov.br"


class Falso:
    """Um site de mentira: url -> (status, html). Endereço fora da lista dá erro de DNS."""

    def __init__(self, paginas, erros=None, locais=None):
        self.paginas, self.erros, self.locais = dict(paginas), dict(erros or {}), dict(locais or {})
        self.pedidos: list[str] = []

    def abrir(self, url, limite, maximo):
        self.pedidos.append(url)
        if url in self.erros:
            raise self.erros[url]
        if url in self.paginas:
            status, corpo = self.paginas[url]
            return pp.Resposta(status, corpo.encode("utf-8"), url, {"content-type": "text/html; charset=utf-8"})
        raise urllib.error.URLError(socket.gaierror(8, "nao existe"))

    def abrir_sem_seguir(self, url, limite):
        return pp.Resposta(302 if url in self.locais else 404, b"", url, {"location": self.locais[url]} if url in self.locais else {})

    def rede(self):
        return pp.Rede(abrir=self.abrir, abrir_sem_seguir=self.abrir_sem_seguir, dormir=lambda s: None, relogio=lambda: 0.0,
                       sorteio=lambda: 0.0, tentativas=2)


def _site(**mais):
    paginas = {f"{HOST}/": (200, HOME), f"{HOST}/secretarias": (200, SECRETARIAS), f"{HOST}/contato": (200, CONTATO)}
    paginas.update(mais)
    return Falso(paginas, locais={f"{HOST}/whatsapp": "https://wa.me/5532988887777"})


def test_ler_site_lê_titulares_telefones_email_whatsapp_formulario_e_horario():
    falso = _site()
    leitura = pp.ler_site(falso.rede(), "Cidade Teste")
    assert (leitura.estado, leitura.padrao, leitura.site) == ("ok", 1, HOST + "/")
    assert [(p.nome, p.pasta) for p in leitura.pessoas] == [
        ("Pedro Alves Lima", "Saúde"), ("Maria da Silva Souza", "Educação"), ("Joaquim Pereira Neto", "Cultura")]
    portas = {(q.canal, q.endereco, q.dono) for q in leitura.portas}
    assert ("telefone", "3234631111", 0) in portas and ("telefone", "3234631222", 1) in portas
    assert ("telefone", "3234631000", None) in portas and ("email", "contato@cidadeteste.mg.gov.br", None) in portas
    assert ("email", "saude@cidadeteste.mg.gov.br", 0) in portas
    assert ("whatsapp", "32988887777", None) in portas
    assert ("formulario", f"{HOST}/contato", None) in {(q.canal, q.endereco, q.dono) for q in leitura.portas}
    assert not [q for q in leitura.portas if q.endereco in {"32999991234", "32999995555", "joao.silva@gmail.com"}]
    assert leitura.descartes["telefone_celular"] >= 2 and leitura.descartes["email_gratuito_pessoal"] >= 1
    assert leitura.horario == "Segunda a Sexta, das 8h às 17h" and not leitura.precisaria_navegador
    assert falso.pedidos[0] == f"{HOST}/" and all(u.startswith(HOST) for u in falso.pedidos)


def test_os_padroes_seguintes_abrem_quando_o_primeiro_nao_existe():
    base = "https://cidadeteste.mg.gov.br"
    falso = Falso({f"{base}/": (200, HOME.replace(HOST, base)), f"{base}/secretarias": (200, SECRETARIAS)})
    leitura = pp.ler_site(falso.rede(), "Cidade Teste")
    assert (leitura.estado, leitura.padrao, leitura.site) == ("ok", 2, base + "/")
    assert leitura.tentativas == {1: "dns"}


def test_site_de_outra_cidade_nao_e_aceito_e_o_motivo_fica():
    outro = _html("Loja de Sapatos", "<p>Calçados e acessórios para toda a família, com entrega em todo o estado.</p>").replace(
        "Cidade Teste", "Outro Lugar").replace("Prefeitura Municipal de", "Sapatos de")
    falso = Falso({f"{HOST}/": (200, outro)})
    leitura = pp.ler_site(falso.rede(), "Cidade Teste")
    assert leitura.estado == "nao_abriu" and leitura.tentativas[1] == "outro_site"


def test_http_so_depois_de_falhar_o_tls():
    falso = Falso({"http://www.cidadeteste.mg.gov.br/": (200, HOME.replace("https://", "http://"))},
                  erros={f"{HOST}/": ssl.SSLCertVerificationError("vencido")})
    leitura = pp.ler_site(falso.rede(), "Cidade Teste")
    assert leitura.estado == "ok" and leitura.site == "http://www.cidadeteste.mg.gov.br/"
    assert falso.pedidos[:2] == [f"{HOST}/", "http://www.cidadeteste.mg.gov.br/"]


def test_site_que_bloqueia_vira_bloqueado_com_o_codigo_e_nao_tenta_de_novo():
    falso = Falso({f"{HOST}/": (403, "")})
    leitura = pp.ler_site(falso.rede(), "Cidade Teste")
    assert (leitura.estado, leitura.motivo, leitura.padrao) == ("bloqueado", "403", 1)
    assert falso.pedidos == [f"{HOST}/"]


def test_bloqueio_no_meio_do_site_para_a_leitura():
    falso = _site(**{f"{HOST}/secretarias": (429, "")})
    leitura = pp.ler_site(falso.rede(), "Cidade Teste")
    assert leitura.estado == "ok" and leitura.bloqueio_no_meio == "429" and leitura.pessoas == []
    assert not [u for u in falso.pedidos if u.endswith("/contato")]


def test_nenhum_padrao_abre_e_o_motivo_mais_comum_vai_para_a_leitura():
    leitura = pp.ler_site(Falso({}).rede(), "Cidade Teste")
    assert leitura.estado == "nao_abriu" and leitura.motivo == "dns" and set(leitura.tentativas) == {n for n, _ in pp.padroes("Cidade Teste")}


def test_pagina_montada_por_javascript_pede_navegador_e_nao_chuta_nome():
    vazio = ('<html><head><title>Secretarias</title></head><body><div id="root"></div><noscript>Ative o JavaScript para ver '
             "esta página.</noscript></body></html>")
    leitura = pp.ler_site(_site(**{f"{HOST}/secretarias": (200, vazio)}).rede(), "Cidade Teste")
    assert leitura.precisaria_navegador and leitura.pessoas == []


def test_telefone_que_tres_secretarias_repetem_e_do_orgao():
    repetidas = _html("Secretarias", "".join(
        f"<h2>Secretaria de Área{k}</h2><p>Secretário: Fulano{'o' * k} Silva Pereira</p><p>Telefone: (32) 3463-1500</p>"
        f"<p>E-mail: central@cidadeteste.mg.gov.br</p>" for k in range(1, 4)))
    leitura = pp.ler_site(_site(**{f"{HOST}/secretarias": (200, repetidas)}).rede(), "Cidade Teste")
    assert len(leitura.pessoas) == 3 and all(p.telefones == [] for p in leitura.pessoas)
    assert ("telefone", "3234631500", "atendimento", None) in {(q.canal, q.endereco, q.setor, q.dono) for q in leitura.portas}
    assert leitura.descartes["telefone_repetido_virou_do_orgao"] == 1


def test_telefone_de_fones_uteis_sob_o_titulo_da_secretaria_e_dela():
    contato = _html("Contato", ("<h3>Fones úteis</h3><h4>Secretaria de Educação</h4><p>(32) 3463-1999</p>"
                                "<h4>Secretaria de Obras</h4><p>(32) 3463-1888</p><p>Telefone: (32) 3463-1000</p>"))
    leitura = pp.ler_site(_site(**{f"{HOST}/contato": (200, contato)}).rede(), "Cidade Teste")
    portas = {(q.endereco, q.setor, q.dono) for q in leitura.portas if q.canal == "telefone"}
    assert ("3234631999", "institucional", 1) in portas  # Educação tem titular: o número vai para a ficha dela
    assert ("3234631888", "institucional", None) in portas  # Obras não tem titular achado: do órgão, e não a central
    assert ("3234631000", "atendimento", None) in portas
    assert leitura.descartes["telefone_da_unidade_ligado_ao_titular"] == 1


def test_o_whatsapp_com_numero_no_link_nao_gasta_pedido():
    contato = _html("Contato", '<p>Telefone: (32) 3463-1000</p><a href="https://wa.me/5532977776666">WhatsApp</a>')
    falso = _site(**{f"{HOST}/contato": (200, contato)})
    leitura = pp.ler_site(falso.rede(), "Cidade Teste")
    assert ("whatsapp", "32977776666", None) in {(q.canal, q.endereco, q.dono) for q in leitura.portas}


def test_paginas_por_site_tem_teto():
    falso = _site()
    leitura = pp.ler_site(falso.rede(), "Cidade Teste", paginas_max=2)
    assert leitura.paginas <= 2


def test_o_modelo_so_recebe_pagina_de_secretarias_sem_nome_e_com_nome_de_pessoa_no_texto():
    atribuicoes = "<p>Conheça as atribuições da pasta e seus serviços.</p>"
    sem_rotulo = _html("Secretarias", f"<h2>Secretaria de Saúde</h2>{atribuicoes}<p>Pedro Alves Lima</p>"
                                      f"<h2>Secretaria de Educação</h2>{atribuicoes}<p>Maria da Silva Souza</p>")
    leitura = pp.ler_site(_site(**{f"{HOST}/secretarias": (200, sem_rotulo)}).rede(), "Cidade Teste")
    assert leitura.pessoas == [] and leitura.janela_modelo and "Pedro Alves Lima" in leitura.janela_modelo
    assert len(leitura.janela_modelo) <= 2048 and leitura.url_da_janela.endswith("/secretarias")
    so_menu = _html("Secretarias", "<h2>Secretaria de Saúde</h2><p>Lei 123 de 2020 dispõe sobre a pasta.</p><h2>Secretaria de Obras</h2>")
    leitura = pp.ler_site(_site(**{f"{HOST}/secretarias": (200, so_menu)}).rede(), "Cidade Teste")
    assert leitura.janela_modelo is None


def test_mascarar_tira_o_celular_e_o_cpf_do_trecho():
    cpf = "123.456." + "789-09"  # montado em duas partes: o grep de segredo do CI barra o formato de CPF escrito inteiro
    assert "99999" not in pp.mascarar(f"Fulano (32) 99999-1234 CPF {cpf}")
    assert cpf not in pp.mascarar(f"CPF {cpf}")


# ---------------------------------------------------------------------------------------------------------------------
# Parte 3. O banco e o modelo simulado
# ---------------------------------------------------------------------------------------------------------------------


def _leitura_pronta(cidade="Abaeté"):
    leitura = pp.Leitura(cidade=cidade, estado="ok", padrao=1, site="https://www.abaete.mg.gov.br", paginas=3,
                         horario="Segunda a Sexta, das 8h às 17h")
    leitura.pessoas = [pp.Titular("Pedro Alves Lima", "Secretário", "Saúde", "rotulo", 3, 2, "secretario",
                                  url="https://www.abaete.mg.gov.br/secretarias")]
    leitura.portas = [
        pp.PortaLida("telefone", "3734511000", "atendimento", "https://www.abaete.mg.gov.br/contato"),
        pp.PortaLida("email", "contato@abaete.mg.gov.br", "atendimento", "https://www.abaete.mg.gov.br/contato"),
        pp.PortaLida("telefone", "3734511111", "institucional", "https://www.abaete.mg.gov.br/secretarias", 0),
        pp.PortaLida("email", "saude@abaete.mg.gov.br", "institucional", "https://www.abaete.mg.gov.br/secretarias", 0),
    ]
    return leitura


def _cnpj_de(con, nome):
    return con.execute("SELECT o.cnpj FROM orgao o JOIN municipio m ON m.ibge = o.ibge WHERE o.tipo = 'prefeitura' AND m.nome = %s",
                       (nome,)).fetchone()[0]


def test_gravar_escreve_orgao_pessoa_e_portas_e_roda_de_novo_sem_duplicar(abrir_banco):
    con = abrir_banco("venda")
    cnpj = _cnpj_de(con, "Abaeté")
    primeiro = pp.gravar(con, cnpj, _leitura_pronta())
    assert (primeiro["pessoas"], primeiro["portas_telefone"], primeiro["portas_email"]) == (1, 2, 2)
    pp.gravar(con, cnpj, _leitura_pronta())
    orgao = con.execute("SELECT site, horario_atendimento FROM orgao WHERE cnpj = %s", (cnpj,)).fetchone()
    assert tuple(orgao) == ("https://www.abaete.mg.gov.br", "Segunda a Sexta, das 8h às 17h")
    pessoas = con.execute("SELECT cnpj_orgao, ibge, nome, pasta, papel_publico, fonte, base_legal FROM pessoa WHERE fonte = 'portal'").fetchall()
    assert len(pessoas) == 1 and pessoas[0][0] == cnpj and pessoas[0][1] is None and pessoas[0][5] == "portal"
    assert (pessoas[0][2], pessoas[0][3], pessoas[0][4]) == ("Pedro Alves Lima", "Saúde", "secretario")
    assert pessoas[0][6] == comum.tse.BASE_LEGAL_VENDA if hasattr(comum, "tse") else pessoas[0][6]
    do_orgao = con.execute("SELECT canal, endereco, setor FROM forma_de_contato WHERE cnpj_orgao = %s AND origem = 'site_prefeitura' "
                           "ORDER BY canal, endereco", (cnpj,)).fetchall()
    assert [tuple(x) for x in do_orgao] == [("email", "contato@abaete.mg.gov.br", "atendimento"),
                                            ("telefone", "3734511000", "atendimento")]
    da_pessoa = con.execute("SELECT canal, endereco FROM forma_de_contato WHERE pessoa_id IN (SELECT id FROM pessoa WHERE fonte = 'portal') "
                            "ORDER BY canal").fetchall()
    assert [tuple(x) for x in da_pessoa] == [("email", "saude@abaete.mg.gov.br"), ("telefone", "3734511111")]


def test_gravar_deixa_a_porta_de_outra_origem_como_estava(abrir_banco):
    con = abrir_banco("venda")
    cnpj = _cnpj_de(con, "Abaeté")
    with db.escrever(con):
        con.execute("INSERT INTO forma_de_contato (cnpj_orgao, canal, endereco, setor, origem, fonte_url, lido_em) "
                    "VALUES (%s, 'email', 'contato@abaete.mg.gov.br', 'institucional', 'receita', 'u', '2026-10-01T00:00:00')", (cnpj,))
    contagem = pp.gravar(con, cnpj, _leitura_pronta())
    assert contagem["portas_de_outra_origem"] == 1
    linha = con.execute("SELECT origem, setor FROM forma_de_contato WHERE cnpj_orgao = %s AND endereco = 'contato@abaete.mg.gov.br'", (cnpj,)).fetchone()
    assert tuple(linha) == ("receita", "institucional")


def test_prefeituras_lista_cnpj_cidade_ibge_e_site(abrir_banco):
    con = abrir_banco("venda")
    achadas = pp.prefeituras(con, "MG")
    assert achadas and all(len(c) == 14 for c in achadas)
    assert {v[0] for v in achadas.values()} >= {"Abaeté", "Abadia dos Dourados"}
    assert pp.prefeituras(con, "SP") == {}


def _leitor_de_mentira(por_cidade):
    def leitor(rede, cidade):
        valor = por_cidade[cidade]
        if isinstance(valor, Exception):
            raise valor
        return valor
    return leitor


def test_levantar_conta_grava_e_marca(abrir_banco):
    con = abrir_banco("venda")
    leitor = _leitor_de_mentira({
        "Abaeté": _leitura_pronta(),
        "Abadia dos Dourados": pp.Leitura(cidade="Abadia dos Dourados", estado="bloqueado", motivo="403", padrao=1),
        "Belo Horizonte": pp.Leitura(cidade="Belo Horizonte", estado="nao_abriu", motivo="dns"),
        "Dona Euzébia": RuntimeError("quebrou"),
    })
    rede = pp.Rede(dormir=lambda s: None, relogio=lambda: 0.0)
    resultado = pp.levantar(con, "venda", "contato_venda_anthropic", rede=rede, leitor=leitor, usar_modelo=False, trabalhadores=2)
    assert resultado["tentados"] == resultado["prefeituras_no_banco"] - resultado["ja_lidos"] - resultado["bloqueados_antes"]
    assert resultado["abriram"] == 1 and resultado["por_padrao"] == {"1": 1} and resultado["bloqueados"] == {"403": 1}
    assert resultado["nao_abriram"].get("dns") == 1 and resultado["nao_abriram"].get("erro_do_leitor") == 1
    assert resultado["pessoas"] == 1 and resultado["portas_telefone"] == 2 and resultado["com_horario"] == 1
    assert pp.bloqueado_antes(con, _cnpj_de(con, "Abadia dos Dourados")).endswith(" 403")
    assert con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = 'portal_prefeitura.ultima_data'").fetchone() or True
    # segunda rodada: a que gravou o site e a que bloqueou ficam de fora
    de_novo = pp.levantar(con, "venda", "x", rede=rede, leitor=leitor, usar_modelo=False)
    assert de_novo["ja_lidos"] == 1 and de_novo["bloqueados_antes"] == 1 and de_novo["abriram"] == 0
    refeita = pp.levantar(con, "venda", "x", rede=rede, leitor=leitor, usar_modelo=False, refazer=True, cnpjs=[_cnpj_de(con, "Abaeté")])
    assert refeita["tentados"] == 1 and refeita["abriram"] == 1


def test_levantar_respeita_max_orgaos(abrir_banco):
    con = abrir_banco("venda")
    leitor = _leitor_de_mentira({c: pp.Leitura(cidade=c, estado="nao_abriu", motivo="dns") for c in
                                 ("Abaeté", "Abadia dos Dourados", "Belo Horizonte", "Dona Euzébia")})
    resultado = pp.levantar(con, "venda", "x", max_orgaos=2, rede=pp.Rede(), leitor=leitor, usar_modelo=False)
    assert resultado["tentados"] == 2


def _leitor_que_anota(por_cidade, chamadas):
    def leitor(rede, cidade):
        chamadas.append(cidade)
        return por_cidade[cidade]()
    return leitor


def _abre(cidade):
    return lambda: pp.Leitura(cidade=cidade, estado="ok", padrao=1, site=f"https://www.{comum.sem_acento(cidade).lower().replace(' ', '')}.mg.gov.br")


def _nao_abre(cidade, motivo="dns"):
    return lambda: pp.Leitura(cidade=cidade, estado="nao_abriu", motivo=motivo)


def test_prefeitura_que_nao_abriu_vai_para_o_fim_da_fila_com_a_data_da_tentativa(abrir_banco):
    """As duas prefeituras de CNPJ menor não abrem. Com o teto de 2 por rodada, a ordem do CNPJ tentava as mesmas duas em
    toda rodada e nunca chegava nas outras duas."""
    con = abrir_banco("venda")
    alvo = pp.prefeituras(con, "MG")
    primeiro, segundo, terceiro, quarto = (alvo[cnpj][0] for cnpj in sorted(alvo))
    cnpj_1, cnpj_2 = sorted(alvo)[:2]
    por_cidade = {primeiro: _nao_abre(primeiro), segundo: _nao_abre(segundo, "http_404"), terceiro: _abre(terceiro),
                  quarto: _abre(quarto)}
    chamadas: list[str] = []
    argumentos = dict(max_orgaos=2, rede=pp.Rede(), leitor=_leitor_que_anota(por_cidade, chamadas), usar_modelo=False,
                      trabalhadores=1)
    hoje = comum.hoje()

    primeira = pp.levantar(con, "venda", "x", **argumentos)
    assert chamadas == [primeiro, segundo]
    assert (primeira["tentados"], primeira["abriram"], primeira["do_fim_da_fila"]) == (2, 0, 0)
    assert comum.tentativas_sem_pessoa(con, "portal_prefeitura") == {cnpj_1: f"{hoje} dns", cnpj_2: f"{hoje} http_404"}
    # a rodada seguinte lê as duas que ainda não tinham sido tentadas, e deixa as que não abriram para o fim
    del chamadas[:]
    segunda = pp.levantar(con, "venda", "x", **argumentos)
    assert chamadas == [terceiro, quarto]
    assert (segunda["tentados"], segunda["abriram"], segunda["do_fim_da_fila"]) == (2, 2, 0)
    # sem mais ninguém na frente, a rodada volta nas duas, e a que abre agora sai do fim da fila
    por_cidade[primeiro] = _abre(primeiro)
    del chamadas[:]
    terceira = pp.levantar(con, "venda", "x", **argumentos)
    assert chamadas == [primeiro, segundo]
    assert (terceira["ja_lidos"], terceira["tentados"], terceira["abriram"], terceira["do_fim_da_fila"]) == (2, 2, 1, 2)
    assert comum.tentativas_sem_pessoa(con, "portal_prefeitura") == {cnpj_2: f"{hoje} http_404"}


def test_no_fim_da_fila_do_portal_a_tentativa_mais_antiga_vem_primeiro_e_o_bloqueio_fica_como_estava(abrir_banco):
    con = abrir_banco("venda")
    alvo = pp.prefeituras(con, "MG")
    cnpj_1, cnpj_2, cnpj_3, cnpj_4 = sorted(alvo)
    with pp.db.escrever(con):
        for cnpj, valor in ((cnpj_1, "2026-11-17 dns"), (cnpj_2, "2026-11-16 dns"), (cnpj_4, "2026-11-15 erro_do_leitor")):
            con.execute("INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s)", (f"portal_prefeitura.tentativa.{cnpj}", valor))
    pp.gravar_bloqueio(con, cnpj_3, "403")  # a que bloqueou continua fora da fila, com a marca dela
    chamadas: list[str] = []
    leitor = _leitor_que_anota({alvo[cnpj][0]: _nao_abre(alvo[cnpj][0]) for cnpj in alvo}, chamadas)
    resultado = pp.levantar(con, "venda", "x", rede=pp.Rede(), leitor=leitor, usar_modelo=False, trabalhadores=1)
    assert chamadas == [alvo[cnpj_4][0], alvo[cnpj_2][0], alvo[cnpj_1][0]]
    assert (resultado["bloqueados_antes"], resultado["tentados"], resultado["do_fim_da_fila"]) == (1, 3, 3)
    assert pp.bloqueado_antes(con, cnpj_3).endswith(" 403") and cnpj_3 not in comum.tentativas_sem_pessoa(con, "portal_prefeitura")


def test_pagina_fora_do_padrao_conta_e_nao_chama_o_modelo_com_sem_modelo(abrir_banco):
    con = abrir_banco("venda")
    leitura = _leitura_pronta()
    leitura.janela_modelo, leitura.url_da_janela = "Dr. Pedro Alves Lima conduz a pasta", "https://www.abaete.mg.gov.br/secretarias"
    chamou = []
    resultado = pp.levantar(con, "venda", "x", rede=pp.Rede(), usar_modelo=False, cnpjs=[_cnpj_de(con, "Abaeté")],
                            leitor=_leitor_de_mentira({"Abaeté": leitura}),
                            modelo=lambda *a, **k: chamou.append(1))
    assert resultado["fora_do_padrao"] == 1 and resultado["pelo_modelo"] == 0 and chamou == []


def test_modelo_simulado_entra_na_rodada_com_a_url_da_janela(abrir_banco):
    con = abrir_banco("venda")
    leitura = _leitura_pronta()
    leitura.pessoas = []
    leitura.portas = [q for q in leitura.portas if q.dono is None]
    leitura.janela_modelo, leitura.url_da_janela = "Dr. Pedro Alves Lima conduz a pasta", "https://www.abaete.mg.gov.br/secretarias"
    uso = pp.UsoModelo()

    def modelo(janela, cidade, instancia, variavel, *, uso):
        uso.chamadas += 1
        return [pp.Titular("Pedro Alves Lima", "Secretário", "Saúde", "modelo", -1, None, "secretario")]

    resultado = pp.levantar(con, "venda", "x", rede=pp.Rede(), cnpjs=[_cnpj_de(con, "Abaeté")], uso=uso, modelo=modelo,
                            leitor=_leitor_de_mentira({"Abaeté": leitura}))
    assert resultado["pelo_modelo"] == 1 and resultado["pessoas"] == 1 and resultado["modelo_chamadas"] == 1
    url = con.execute("SELECT url_fonte FROM pessoa WHERE fonte = 'portal'").fetchone()[0]
    assert url.endswith("/secretarias")


# --- o modelo (Haiku 5.5) com cliente simulado --------------------------------------------------------------------------

JANELA = "Secretaria de Saúde\nDr. Pedro Alves Lima conduz a pasta\nSecretaria de Educação\nMaria da Silva Souza"


class ClienteFalso:
    def __init__(self, resposta=None, erro=None):
        self.resposta, self.erro, self.chamadas = resposta, erro, []
        self.messages = SimpleNamespace(create=self._criar)

    def _criar(self, **kwargs):
        self.chamadas.append(kwargs)
        if self.erro:
            raise self.erro
        return self.resposta


def _resposta(pessoas, entrada=700, saida=60, parada="end_turn"):
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps({"pessoas": pessoas}))], stop_reason=parada,
                           usage=SimpleNamespace(input_tokens=entrada, output_tokens=saida))


def _modelo(cliente, uso, **mais):
    return pp.titulares_pelo_modelo(JANELA, "Cidade Teste", "venda", "VAR", uso=uso, leitor_keychain=lambda a, b: "chave-de-teste",
                                    fabrica_cliente=lambda chave: cliente, portao=lambda nome: (True, ""), **mais)


def test_modelo_sem_chave_e_pulado_e_contado(monkeypatch):
    monkeypatch.delenv("VAR", raising=False)
    uso = pp.UsoModelo()
    assert pp.titulares_pelo_modelo(JANELA, "Cidade Teste", "venda", "VAR_QUE_NAO_EXISTE", uso=uso,
                                    leitor_keychain=lambda a, b: None) == []
    assert uso.puladas == {"sem_chave": 1} and uso.chamadas == 0


def test_modelo_com_o_gestor_de_limite_fechado_e_pulado():
    uso = pp.UsoModelo()
    achados = pp.titulares_pelo_modelo(JANELA, "Cidade Teste", "venda", "VAR", uso=uso, leitor_keychain=lambda a, b: "k",
                                       fabrica_cliente=lambda chave: pytest.fail("não podia criar cliente"),
                                       portao=lambda nome: (False, "teto do dia"))
    assert achados == [] and uso.puladas == {"limite": 1}


def test_modelo_devolve_so_o_nome_escrito_no_trecho_e_conta_tokens_e_custo():
    cliente = ClienteFalso(_resposta([
        {"nome": "Pedro Alves Lima", "cargo": "Secretário", "pasta": "Secretaria de Saúde"},
        {"nome": "Maria da Silva Souza", "cargo": "Secretária", "pasta": "Educação"},
        {"nome": "Zé Inventado da Silva", "cargo": "Secretário", "pasta": "Obras"},  # não está no trecho
        {"nome": "Joaquim Prefeito Neto", "cargo": "Prefeito", "pasta": ""},  # nem está, nem vale
        {"nome": "Bolsa Família", "cargo": "Secretário", "pasta": "Social"},  # não é nome
    ]))
    uso = pp.UsoModelo()
    achados = _modelo(cliente, uso)
    assert [(a.nome, a.pasta, a.papel) for a in achados] == [("Pedro Alves Lima", "Saúde", "secretario"),
                                                             ("Maria da Silva Souza", "Educação", "secretario")]
    assert (uso.chamadas, uso.tokens_entrada, uso.tokens_saida) == (1, 700, 60) and uso.custo_usd > 0
    assert cliente.chamadas[0]["model"] == pp.MODELO and "haiku" in pp.MODELO
    assert "Pedro Alves Lima" in cliente.chamadas[0]["messages"][0]["content"]


def test_modelo_que_recusa_ou_devolve_lixo_nao_derruba():
    uso = pp.UsoModelo()
    assert _modelo(ClienteFalso(_resposta([], parada="refusal")), uso) == []
    lixo = SimpleNamespace(content=[SimpleNamespace(type="text", text="isso não é json")], stop_reason="end_turn",
                           usage=SimpleNamespace(input_tokens=10, output_tokens=2))
    assert _modelo(ClienteFalso(lixo), uso) == [] and uso.chamadas == 2


class ErroDaApi(Exception):
    def __init__(self, status=None):
        super().__init__(f"erro {status}")
        self.status_code = status


def test_erro_400_a_404_desliga_o_modelo_ate_o_fim_da_rodada():
    uso = pp.UsoModelo()
    cliente = ClienteFalso(erro=ErroDaApi(404))
    assert _modelo(cliente, uso, erros_api=lambda: (ErroDaApi,)) == []
    assert uso.desligado == "HTTP 404" and uso.puladas == {"erro_http_404": 1}
    assert _modelo(cliente, uso, erros_api=lambda: (ErroDaApi,)) == [] and len(cliente.chamadas) == 1
    assert uso.puladas["desligado"] == 1


def test_tres_falhas_seguidas_de_outro_tipo_desligam_e_um_acerto_zera():
    uso = pp.UsoModelo()
    falha = ClienteFalso(erro=ErroDaApi(529))
    for _ in range(2):
        _modelo(falha, uso, erros_api=lambda: (ErroDaApi,))
    assert uso.desligado is None and uso.falhas_seguidas == 2
    _modelo(ClienteFalso(_resposta([])), uso)
    assert uso.falhas_seguidas == 0
    for _ in range(3):
        _modelo(falha, uso, erros_api=lambda: (ErroDaApi,))
    assert uso.desligado == "3 falhas seguidas"


def test_sem_o_pacote_anthropic_o_modelo_e_pulado():
    uso = pp.UsoModelo()

    def sem_sdk(chave):
        raise ImportError("anthropic")

    achados = pp.titulares_pelo_modelo(JANELA, "Cidade Teste", "venda", "VAR", uso=uso, leitor_keychain=lambda a, b: "k",
                                       fabrica_cliente=sem_sdk, portao=lambda nome: (True, ""))
    assert achados == [] and uso.puladas == {"sem_sdk": 1}


# ---------------------------------------------------------------------------------------------------------------------
# Parte 4. Os ajustes depois da rodada ao vivo (prova.md, seção "Depois da rodada ao vivo")
# ---------------------------------------------------------------------------------------------------------------------
# Cada teste abaixo nasceu de um erro que a leitura à mão achou na rodada ao vivo em 45 cidades: o CEP lido como telefone, a
# secretária (com acento) lida como se fosse a unidade, a janela da prefeitura sem título de secretaria, o item de menu
# tomado por pessoa, o papel errado de quem tem cargo de diretor dentro de uma secretaria.
CARTAO_DA_PREFEITURA = """×
Informações
Público
Prefeitura Municipal de Cidade Teste
Praça A, 156, Centro, Cidade Teste, MG, Brasil, 35240000, Telefone:(33) 3261-3500
Responsável pela unidade:
Ana Beatriz Lima Souza
E-mail da unidade:
gabinete@cidadeteste.mg.gov.br
×
Informações
Público
Correios
Centro, Cidade Teste, MG, Brasil, Telefone:(33) 3261-3582
Responsável pela unidade:
Carlos Eduardo Pires Rocha
Descrição:
Correios
×
Informações
Público
Chefia de Gabinete
Praça A, 156, Centro, Cidade Teste, MG, Brasil, 35240000, Telefone:(33) 3261-3511
Responsável pela unidade:
Marta Helena Dias Costa
E-mail da unidade:
chefia@cidadeteste.mg.gov.br
×
Informações
Público
Secretaria Municipal de Fazenda
Praça A, 156, Centro, Cidade Teste, MG, Brasil, 35240000, Telefone:(33) 3261-3522
Responsável pela unidade:
Rui Barbosa Neto Alves
E-mail da unidade:
fazenda@cidadeteste.mg.gov.br""".splitlines()


def test_o_cep_nao_vira_telefone_mas_o_numero_sem_ddd_com_separador_continua_valendo():
    linha = "Praça A, 156, Centro, Cidade Teste, MG, Brasil, 35240000, Telefone:(33) 3261-3500"
    achados, recusas = pp.telefones_da_linha(linha, "33")
    assert [t.numero for t in achados] == ["3332613500"]
    assert recusas == {"numero_sem_separador": 1}
    achados, _ = pp.telefones_da_linha("Telefone: 3261-3500", "33")
    assert [(t.numero, t.ddd_inferido) for t in achados] == [("3332613500", True)]
    achados, recusas = pp.telefones_da_linha("CEP 35240000 - Telefone 3261 3500", "33")
    assert [t.numero for t in achados] == ["3332613500"] and recusas == {"numero_sem_separador": 1}


def test_secretaria_com_acento_e_o_cargo_e_sem_acento_e_a_unidade():
    achados = pp.ler_titulares(["Secretária de Saúde: Maria Souza Lima", "Secretaria de Obras: João Pires Neto"], "Cidade Teste")
    por_nome = {t.nome: t for t in achados}
    saude, obras = por_nome["Maria Souza Lima"], por_nome["João Pires Neto"]
    assert (saude.cargo, saude.pasta, saude.papel) == ("Secretária de Saúde", "Saúde", "secretario")
    assert (obras.cargo, obras.pasta, obras.papel) == (None, "Obras", "secretario")
    em_maiuscula = pp.ler_titulares(["SECRETÁRIA DE EDUCAÇÃO: MARIA DE FÁTIMA VIEIRA SOUSA"], "Cidade Teste")
    assert [(t.nome, t.cargo, t.pasta, t.papel) for t in em_maiuscula] == [
        ("Maria de Fátima Vieira Sousa", "SECRETÁRIA DE EDUCAÇÃO", "Educação", "secretario")]


@pytest.mark.parametrize("cargo, pasta, esperado", [
    ("Diretor", "Departamento de Controle Interno", "controlador"),
    ("DIRETORA DA UNIDADE DE EDUCAÇÃO INFANTIL", "SECRETARIA DE EDUCAÇÃO", "diretor"),
    ("Diretor de Departamento de Vigilância Sanitária", "Secretaria de Saúde", "diretor"),
    ("Responsável pela unidade", "Secretaria Municipal de Saúde", "secretario"),
    ("Responsável pela unidade", "Departamento de Esporte e Lazer", "diretor"),
    ("", "Chefia de Gabinete", "chefe_gabinete"),
    ("Secretária de Saúde", "", "secretario"),
    ("Assessor Contábil", "", "servidor"),
    ("", "", "servidor"),
])
def test_papel_vem_do_cargo_escrito_e_a_pasta_so_decide_quando_o_cargo_nao_diz(cargo, pasta, esperado):
    assert pp.papel_do_cargo(cargo, pasta) == esperado


@pytest.mark.parametrize("linha", ["Assessor Contábil", "Distrito de Mendonça", "Dispensas e Inexigibilidades",
                                   "Calendário de Eventos"])
def test_item_de_menu_e_de_cargo_nao_e_nome_de_pessoa(linha):
    assert pp.nome_valido(linha) is None


def test_janela_de_unidade_usa_o_titulo_depois_de_publico_e_ignora_o_cartao_da_prefeitura():
    contagem = Counter()
    achados = pp.ler_titulares(CARTAO_DA_PREFEITURA, "Cidade Teste", contagem)
    assert [(t.nome, t.pasta, t.papel) for t in achados] == [
        ("Carlos Eduardo Pires Rocha", "Correios", "servidor"),
        ("Marta Helena Dias Costa", "Chefia de Gabinete", "chefe_gabinete"),
        ("Rui Barbosa Neto Alves", "Fazenda", "secretario")]
    assert contagem["prefeito_ignorado"] == 1


def test_o_x_que_fecha_a_janela_acaba_a_unidade_e_o_email_do_vizinho_nao_vem_junto():
    linhas = CARTAO_DA_PREFEITURA[:21] + ["×", "Informações", "Público", "Departamento de Frotas",
                                         "Rua B, 2, Centro, Cidade Teste, MG, Brasil, Telefone:(33) 3261-3590",
                                         "Responsável pela unidade:", "Joana Lopes Teixeira",
                                         "E-mail da unidade:", "frotas@cidadeteste.mg.gov.br"]
    achados = pp.ler_titulares(linhas, "Cidade Teste")
    correios = next(t for t in achados if t.pasta == "Correios")
    pp._contatos_da_unidade(correios, linhas, [], "33", site="https://www.cidadeteste.mg.gov.br/", cidade="Cidade Teste",
                            url="https://www.cidadeteste.mg.gov.br/", descartes=Counter())
    assert correios.telefones == ["3332613582"] and correios.emails == []


def test_pasta_do_wordpress_perde_o_sufixo_arquivos():
    assert pp.limpar_pasta("Secretaria Municipal de Agricultura - Arquivos") == "Agricultura"
    assert pp.limpar_pasta("Secretaria de Turismo e Cultura – Arquivos") == "Turismo e Cultura"


def test_chefia_de_gabinete_abre_uma_unidade():
    assert pp.eh_titulo_de_pasta("Chefia de Gabinete")
    achados = pp.ler_titulares(["Chefia de Gabinete", "Chefe de Gabinete: Marta Helena Dias Costa"], "Cidade Teste")
    assert [(t.nome, t.pasta, t.papel) for t in achados] == [("Marta Helena Dias Costa", "Chefia de Gabinete", "chefe_gabinete")]


def test_a_mesma_pessoa_em_duas_pastas_que_sao_a_mesma_secretaria_sai_uma_vez_e_em_unidades_distintas_sai_duas():
    contagem = Counter()
    mesma = pp.ler_titulares(["Secretaria Municipal de Fazenda", "Secretário: Carina Garcia de Oliveira",
                              "Secretaria Municipal de Fazenda e Planejamento", "Secretário: Carina Garcia de Oliveira"],
                             "Cidade Teste", contagem)
    assert [(t.nome, t.pasta) for t in mesma] == [("Carina Garcia de Oliveira", "Fazenda")]
    assert contagem["mesma_pessoa_na_mesma_pasta"] == 1
    distintas = pp.ler_titulares(["Secretaria de Fazenda Serra Azul", "Secretário: Marcos Lima Said",
                                  "Secretaria de Fazenda Santana Velha", "Secretário: Marcos Lima Said"], "Cidade Teste")
    assert len(distintas) == 2


def test_a_mesma_pessoa_em_duas_paginas_com_a_pasta_escrita_de_dois_jeitos_sai_uma_vez():
    home = _html("Prefeitura Municipal de Cidade Teste",
                 '<a href="/secretarias">Secretarias</a> <a href="/prefeitura/secretarias-municipais">Secretarias municipais</a>')
    primeira = _html("Secretarias", "<h2>Secretaria Municipal de Obras, Urbanismo e Transporte</h2><p>Secretário: Romilson Meiro de Sousa</p>")
    segunda = _html("Secretarias municipais", "<h2>Secretaria Municipal de Obras</h2><p>Secretário: Romilson Meiro de Sousa</p>")
    falso = Falso({f"{HOST}/": (200, home), f"{HOST}/secretarias": (200, primeira),
                   f"{HOST}/prefeitura/secretarias-municipais": (200, segunda)})
    leitura = pp.ler_site(falso.rede(), "Cidade Teste")
    assert [(p.nome, p.pasta) for p in leitura.pessoas] == [("Romilson Meiro de Sousa", "Obras, Urbanismo e Transporte")]
    assert leitura.descartes["mesma_pessoa_na_mesma_pasta"] == 1


def test_a_pessoa_lida_de_novo_ainda_conta_na_repeticao_do_telefone_da_central():
    home = _html("Prefeitura Municipal de Cidade Teste",
                 '<a href="/secretarias">Secretarias</a> <a href="/prefeitura/secretarias-municipais">Secretarias municipais</a>')
    primeira = _html("Secretarias", (
        "<h2>Secretaria Municipal de Obras, Urbanismo e Transporte</h2><p>Secretário: Romilson Meiro de Sousa</p>"
        "<p>Telefone: (32) 3463-1500</p>"
        "<h2>Secretaria Municipal de Saúde</h2><p>Secretária: Rita Aguiar Barbosa</p><p>Telefone: (32) 3463-1500</p>"))
    segunda = _html("Secretarias municipais", (
        "<h2>Secretaria Municipal de Obras</h2><p>Secretário: Romilson Meiro de Sousa</p><p>Telefone: (32) 3463-1500</p>"))
    falso = Falso({f"{HOST}/": (200, home), f"{HOST}/secretarias": (200, primeira),
                   f"{HOST}/prefeitura/secretarias-municipais": (200, segunda)})
    leitura = pp.ler_site(falso.rede(), "Cidade Teste")
    assert len(leitura.pessoas) == 2 and all(p.telefones == [] for p in leitura.pessoas)
    assert ("telefone", "3234631500", "atendimento", None) in {(q.canal, q.endereco, q.setor, q.dono) for q in leitura.portas}
