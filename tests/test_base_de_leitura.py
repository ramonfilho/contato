"""A base de leitura do redator (contato/base_de_leitura.py e a migração 0024), num esquema vazio do Postgres de teste: os trechos das
compras parecidas em ordem e com a página certa, a parte duvidosa e a não identificada fora, o sinal de quando Contagem não tem compra
parecida (com o peso das palavras pelos documentos, e pelos objetos quando não há texto), a esfera guardada em cada documento (na gravação e nos documentos que já existiam), o material de outra esfera separado, o
texto repetido juntado com as duas origens, e a recusa do usuário fora do cadastro e da entrada fora do formato.

Os órgãos vêm da lista do cliente que as migrações semeiam: o Município (18715508000131, municipal), a TRANSCON (08435854000102,
municipal), a Polícia Militar (16695025000197, estadual) e o Ministério da Justiça (00394494010441, federal). O CNPJ 12345678000195 não
está na lista."""
from __future__ import annotations

import random
import shutil

import pytest

from contato import acesso_do_piloto as acesso
from contato import base_de_leitura, db, documentos_da_compra, partes_no_banco
from contato.lambdas import EventoInvalido, compras_banco

AGORA = "2026-12-19T10:00:00-03:00"
MUNICIPIO, TRANSCON, PM, MJ, FORA = "18715508000131", "08435854000102", "16695025000197", "00394494010441", "12345678000195"
TR, EDITAL, ETP = base_de_leitura.TERMO_DE_REFERENCIA, base_de_leitura.EDITAL, base_de_leitura.ESTUDO_TECNICO


def _texto(semente: int, palavras: int = 400, com: str = "") -> str:
    """Um texto de palavras sem sentido, fixo para cada semente, com a frase `com` no meio."""
    r = random.Random(semente)
    lista = [f"termo{r.randint(0, 10**6)}" for _ in range(palavras)]
    return " ".join(lista[: palavras // 2] + [com] + lista[palavras // 2:]) if com else " ".join(lista)


def _compra(con, cnpj: str, numero: int, objeto: str, ano: int = 2026) -> str:
    chave = f"{cnpj}-1-{numero:06d}/{ano}"
    con.execute(
        "INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, orgao, unidade, ano_da_compra, numero_da_compra, objeto, situacao, "
        "publicada_em, link_do_portal, lido_em, atualizado_em) VALUES (%s, %s, %s, 'Unidade', %s, %s, %s, 'Divulgada', '2026-12-01', "
        "'https://portal.invalid/x', %s, %s)", (chave, cnpj, f"Orgao {cnpj}", ano, str(numero), objeto, AGORA, AGORA))
    return chave


def _documentos(con, chave: str, quantos: int = 1) -> None:
    documentos_da_compra.gravar(con, chave_compra=chave, atualizada_no_portal_em=None, arquivos_na_lista=quantos, completa=True, arquivos=[
        {"sequencial_documento": n, "tipo_id": 2, "tipo_nome": "Edital", "titulo": f"doc {n}", "situacao": "nao_citou"}
        for n in range(1, quantos + 1)])


def _parte(tipo: str, ini: int, paginas: list[str], separacao: str = "segura", titulo: str | None = None) -> dict:
    return {"tipo": tipo, "pagina_inicial": ini, "pagina_final": ini + len(paginas) - 1, "titulo": titulo or tipo.upper(),
            "separacao": separacao, "motivo": "titulo nao achado" if separacao == "duvidosa" else None, "texto": "\f".join(paginas)}


def _partes(con, chave: str, *partes: dict, sequencial: int = 1) -> None:
    partes_no_banco.gravar(con, chave_compra=chave, documentos=[{"sequencial_documento": sequencial, "versao_da_regra": "1",
                                                                 "partes": list(partes)}])


def _compra_com_partes(con, cnpj: str, numero: int, objeto: str, *partes: dict, com_texto: bool = True) -> str:
    """A compra com um documento cortado nas partes dadas. O texto inteiro do documento (a soma das partes) vai também para
    texto_do_documento_da_compra, como a leitura do portal grava, e é dele que sai o peso das palavras."""
    chave = _compra(con, cnpj, numero, objeto)
    _documentos(con, chave)
    _partes(con, chave, *partes)
    if com_texto:
        # direto na tabela: o texto de palavras sem sentido deste teste não passaria pela guarda de qualidade do gravar_texto (migração 0023)
        texto = "\f".join(p["texto"] for p in partes)
        with db.escrever(con):
            con.execute("INSERT INTO texto_do_documento_da_compra (chave_compra, sequencial_documento, texto, caracteres, gravado_em) "
                        "VALUES (%s, 1, %s, %s, %s)", (chave, texto, len(texto), db.agora_iso()))
    return chave


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    yield conexao
    conexao.close()


@pytest.fixture
def usuario(con):
    return acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central", senha_clara="c" * 20)


@pytest.fixture
def base(con):
    """Três compras do Município: café (edital e termo de três páginas, a segunda fala do café), açúcar (termo) e ambulância (termo)."""
    cafe = _compra_com_partes(con, MUNICIPIO, 10, "Aquisição de café torrado e moído para as secretarias",
                              _parte(EDITAL, 1, [_texto(1), _texto(2)]),
                              _parte(TR, 3, [_texto(3), _texto(4, com="cafe torrado e moido em pacotes"), _texto(5)], titulo="ANEXO I TERMO"))
    acucar = _compra_com_partes(con, MUNICIPIO, 11, "Aquisição de açúcar cristal para as secretarias", _parte(TR, 1, [_texto(6)]))
    ambulancia = _compra_com_partes(con, MUNICIPIO, 12, "Locação de ambulância com motorista", _parte(TR, 1, [_texto(7)]))
    return {"cafe": cafe, "acucar": acucar, "ambulancia": ambulancia}


def test_trechos_da_compra_parecida_em_ordem_com_a_pagina_certa(con, usuario, base):
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído")
    assert r["sinal"]["contagem_tem_compra_parecida"] is True and r["sinal"]["medida"] == base_de_leitura.MEDIDA_PELOS_DOCUMENTOS
    assert r["sinal"]["compra_mais_parecida"]["chave_compra"] == base["cafe"]
    assert r["sinal"]["semelhanca_da_mais_parecida"] == 1.0
    assert [c["chave_compra"] for c in r["compras_parecidas"]] == [base["cafe"]]
    primeiro = r["trechos"][0]
    # a página que fala do café vem primeiro, e o número é o da página no documento (a parte começa na página 3)
    assert (primeiro["chave_compra"], primeiro["sequencial_documento"], primeiro["ordem_da_parte"], primeiro["pagina"]) == (base["cafe"], 1, 2, 4)
    assert primeiro["numero_da_compra"] == "10/2026" and primeiro["orgao"] == f"Orgao {MUNICIPIO}" and primeiro["esfera"] == "municipal"
    assert primeiro["tipo_da_parte"] == TR and primeiro["titulo_da_parte"] == "ANEXO I TERMO" and primeiro["paginas_da_parte"] == [3, 5]
    assert primeiro["titulo_do_documento"] == "doc 1" and primeiro["tipo_no_portal"] == "Edital"
    assert primeiro["semelhanca_da_pagina"] > r["trechos"][1]["semelhanca_da_pagina"]
    assert sorted(t["pagina"] for t in r["trechos"]) == [3, 4, 5]          # só o termo: o edital não entra num pedido de termo
    assert {t["tipo_da_parte"] for t in r["trechos"]} == {TR}
    assert r["outra_esfera"]["compras_parecidas"] == [] and r["outra_esfera"]["trechos"] == []


def test_o_tipo_pedido_escolhe_as_partes_e_o_limite_corta(con, usuario, base):
    r = base_de_leitura.buscar(con, usuario, tipo=EDITAL, objeto="café torrado", limite=1)
    assert len(r["trechos"]) == 1 and r["trechos"][0]["tipo_da_parte"] == EDITAL
    sem = base_de_leitura.buscar(con, usuario, tipo=ETP, objeto="café torrado")
    assert sem["sinal"]["contagem_tem_compra_parecida"] is True
    assert sem["sinal"]["tem_documento_do_tipo"] is False and sem["trechos"] == []
    assert sem["compras_parecidas"][0]["tem_documento_do_tipo"] is False
    assert sem["compras_parecidas"][0]["tipos_seguros"] == [EDITAL, TR]


def test_sinal_quando_contagem_nao_tem_compra_parecida(con, usuario, base):
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="limpeza de piscina")
    assert r["sinal"]["contagem_tem_compra_parecida"] is False
    assert r["sinal"]["semelhanca_da_mais_parecida"] < base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA
    assert r["sinal"]["compra_mais_parecida"] is not None
    assert r["sinal"]["limiar"] == base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA and r["sinal"]["compras_de_contagem_na_base"] == 3
    assert r["compras_parecidas"] == [] and r["trechos"] == []


def test_palavra_comum_nos_documentos_nao_faz_compra_parecida(con, usuario):
    """O caso do desentupimento (PR 197): limpeza, preventiva e rede são raras nos objetos e comuns nos documentos. Pesadas pelos
    objetos, elas fariam o transporte escolar passar do limiar. Pesadas pelos documentos, quase não contam."""
    comum = "limpeza preventiva da rede de atendimento"
    _compra_com_partes(con, MUNICIPIO, 60, "Transporte escolar com limpeza preventiva dos veículos e rede de rotas",
                       _parte(TR, 1, [_texto(70, com=comum)]))
    for numero, objeto in enumerate(("Aquisição de café torrado", "Aquisição de açúcar cristal", "Locação de ambulância",
                                     "Aquisição de papel A4", "Serviço de vigilância"), start=61):
        _compra_com_partes(con, MUNICIPIO, numero, objeto, _parte(TR, 1, [_texto(numero, com=comum)]))
    pedido = "desentupimento e limpeza preventiva da rede de esgoto"
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto=pedido)
    assert r["sinal"]["medida"] == base_de_leitura.MEDIDA_PELOS_DOCUMENTOS
    assert r["sinal"]["contagem_tem_compra_parecida"] is False
    assert r["sinal"]["semelhanca_da_mais_parecida"] < 0.1
    # a mesma conta com o peso pelos objetos, que valia até 19/12/2026, passava do limiar antigo (0,30) e do novo
    (palavras_do_pedido,) = base_de_leitura.palavras(con, [pedido])
    compras = [c for c in base_de_leitura.compras_da_base(con) if c["de_contagem"]]
    pelos_objetos = base_de_leitura.pesos(c["palavras"] for c in compras)
    assert max(base_de_leitura.cobertura(palavras_do_pedido, c["palavras"], pelos_objetos) for c in compras) > max(
        0.30, base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA)


def test_palavra_com_algarismo_fica_fora(con):
    """O número do processo, o CEP e a medida colada no número escapavam da regra do número solto por terem barra, ponto ou letra."""
    (com_numeros,) = base_de_leitura.palavras(con, ["Processo 243/2025, café torrado 500g, CEP 32.115-240, item 12"])
    (sem_numeros,) = base_de_leitura.palavras(con, ["Processo, café torrado, CEP, item"])
    assert com_numeros == sem_numeros and not any(ch.isdigit() for p in com_numeros for ch in p)


def test_endereco_sai_do_pedido_e_o_pedido_so_de_endereco_fica_inteiro(con):
    pedido = "Aquisição de café torrado, entrega na Rua Zarife de Oliveira Dias nº 10, bairro Novo Progresso, CEP 32.115-240."
    assert "Zarife" not in base_de_leitura.sem_endereco(pedido) and "Progresso" not in base_de_leitura.sem_endereco(pedido)
    assert base_de_leitura.palavras_do_pedido(con, pedido) == base_de_leitura.palavras(con, ["Aquisição de café torrado, entrega na"])[0]
    so_endereco = "Avenida Maria da Glória"
    assert base_de_leitura.palavras_do_pedido(con, so_endereco) == base_de_leitura.palavras(con, [so_endereco])[0] != frozenset()


def test_nome_de_rua_do_pedido_nao_faz_compra_parecida(con, usuario, base):
    """A rua é rara nos objetos e pesa muito. Com ela no pedido, a reforma da praça da mesma rua ganharia do açúcar."""
    _compra_com_partes(con, MUNICIPIO, 13, "Reforma da praça da Rua Zarife de Oliveira Dias", _parte(TR, 1, [_texto(8)]))
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="Aquisição de açúcar, entrega na Rua Zarife de Oliveira Dias")
    assert r["sinal"]["compra_mais_parecida"]["chave_compra"] == base["acucar"]
    _peso, medida = base_de_leitura.peso_do_pedido(con, base_de_leitura.palavras(con, ["açúcar"])[0],
                                                   [c for c in base_de_leitura.compras_da_base(con) if c["de_contagem"]])
    assert medida == base_de_leitura.MEDIDA_PELOS_DOCUMENTOS == r["sinal"]["medida"]


def test_radical_sozinho_conta_so_a_fracao_e_a_mesma_forma_conta_inteiro(con):
    """Usina e usinado viram o mesmo radical. Sem nenhuma forma do pedido no outro texto, o radical conta FRACAO_DO_SO_RADICAL do peso.
    A forma no plural (usinas) é a mesma do singular, e aí conta inteiro."""
    (usin,) = base_de_leitura.palavras(con, ["usina"])[0]
    assert base_de_leitura.palavras(con, ["usinado"])[0] == {usin}
    formas = base_de_leitura.formas_do_pedido(con, "Construção de usinas nucleares, na Rua da Usina Velha")
    assert formas[usin] == {"usina"} and set(formas) == base_de_leitura.palavras_do_pedido(con, "Construção de usinas nucleares")
    pedido = base_de_leitura.palavras_do_pedido(con, "usina nuclear")
    peso = lambda _p: 1.0
    for objeto, esperado in (("concreto betuminoso usinado a quente", 0.5 * base_de_leitura.FRACAO_DO_SO_RADICAL),
                             ("manutenção de usinas de asfalto", 0.5)):
        (conjunto,), (formas_do_objeto,) = base_de_leitura.palavras(con, [objeto]), base_de_leitura.formas(con, [objeto])
        assert base_de_leitura.cobertura(pedido, conjunto, peso) == 0.5     # sem as formas, a conta de antes
        assert base_de_leitura.cobertura(pedido, conjunto, peso, formas_do_pedido=base_de_leitura.formas_do_pedido(con, "usina nuclear"),
                                         formas_do_outro=formas_do_objeto) == pytest.approx(esperado)


def test_usina_nuclear_nao_e_parecida_com_asfalto_usinado(con, usuario, monkeypatch):
    """O caso da conferência de 20/12/2026: "construção de usina nuclear" só tem o radical "usin" em comum com a manutenção de vias
    (concreto betuminoso usinado a quente). Com o radical inteiro, a semelhança passava do limiar. Com a fração, fica abaixo. A regra do
    assunto (22/12/2026) fica desligada na primeira parte, com o limiar da cobertura, para a regra do radical ser medida sozinha, e na
    segunda parte ela zera a semelhança, porque "usin" é a única palavra de assunto em comum."""
    vias = _compra_com_partes(con, MUNICIPIO, 90, "Manutenção de vias com concreto betuminoso usinado a quente",
                              _parte(TR, 1, [_texto(90, com="construcao de obras com concreto usinado")]))
    for numero, objeto in enumerate(("Aquisição de café torrado", "Aquisição de açúcar cristal", "Locação de ambulância",
                                     "Aquisição de papel A4", "Serviço de vigilância"), start=91):
        _compra_com_partes(con, MUNICIPIO, numero, objeto, _parte(TR, 1, [_texto(numero, com="construcao de obras")]))
    monkeypatch.setattr(base_de_leitura, "PALAVRAS_DE_ASSUNTO_EM_COMUM", 0)
    monkeypatch.setattr(base_de_leitura, "LIMIAR_DE_COMPRA_PARECIDA", base_de_leitura.LIMIAR_DA_COBERTURA)
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="construção de usina nuclear")
    assert r["sinal"]["compra_mais_parecida"]["chave_compra"] == vias
    assert r["sinal"]["contagem_tem_compra_parecida"] is False and r["compras_parecidas"] == []
    monkeypatch.setattr(base_de_leitura, "FRACAO_DO_SO_RADICAL", 1.0)
    antes = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="construção de usina nuclear")
    assert antes["sinal"]["contagem_tem_compra_parecida"] is True
    assert r["sinal"]["semelhanca_da_mais_parecida"] == pytest.approx(0.5 * antes["sinal"]["semelhanca_da_mais_parecida"], abs=1e-4)
    monkeypatch.undo()
    com_a_regra = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="construção de usina nuclear")
    assert com_a_regra["sinal"]["semelhanca_da_mais_parecida"] == 0.0 and com_a_regra["sinal"]["contagem_tem_compra_parecida"] is False


def _seis_compras_de_fundo(con, inicio: int) -> None:
    """Seis compras de assuntos diferentes, para cada palavra de um objeto só ficar abaixo dos 20% de objetos (palavra de assunto)."""
    for numero, objeto in enumerate(("Aquisição de café torrado", "Aquisição de açúcar cristal", "Locação de ambulância",
                                     "Aquisição de papel A4", "Serviço de vigilância armada", "Aquisição de pneus"), start=inicio):
        _compra_com_partes(con, MUNICIPIO, numero, objeto, _parte(TR, 1, [_texto(numero)]))


def test_uma_palavra_de_assunto_so_em_comum_nao_faz_compra_parecida(con, usuario):
    """Parte a da regra do assunto: o seguro de vida dos estagiários só tem "estagiários" em comum com o agente de integração, e "vida"
    e "seguro" não estão em objeto nenhum. A compra fica com semelhança 0, e a mesma conta sem a regra passava do limiar antigo."""
    agente = _compra_com_partes(con, MUNICIPIO, 300, "Contratação de agente de integração para estagiários", _parte(TR, 1, [_texto(300)]))
    _seis_compras_de_fundo(con, 301)
    pedido = "Seguro de vida para os estagiários"
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto=pedido)
    assert r["sinal"]["contagem_tem_compra_parecida"] is False and r["sinal"]["semelhanca_da_mais_parecida"] == 0.0
    pedido_p = base_de_leitura.palavras_do_pedido(con, pedido)
    de_contagem = [c for c in base_de_leitura.compras_da_base(con) if c["de_contagem"]]
    peso, _ = base_de_leitura.peso_do_pedido(con, pedido_p, de_contagem)
    compra = next(c for c in de_contagem if c["chave_compra"] == agente)
    assert base_de_leitura.cobertura(pedido_p, compra["palavras"], peso) > base_de_leitura.LIMIAR_DA_COBERTURA
    genericas = base_de_leitura.palavras_genericas(de_contagem)
    cabeca = base_de_leitura.cabeca_do_pedido(base_de_leitura.ordem_do_pedido(con, pedido), genericas)
    (segur,) = base_de_leitura.palavras(con, ["seguro"])[0]
    assert cabeca == segur and not base_de_leitura.passa_nas_palavras_em_comum(pedido_p, compra["palavras"], genericas, cabeca)
    # com a cabeça do pedido em comum, uma palavra só basta: "aquisição de pneus" acha a compra dos pneus
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="Aquisição de pneus para a frota da guarda")
    assert r["sinal"]["contagem_tem_compra_parecida"] is True


def test_palavra_depois_do_assunto_do_objeto_nao_pesa(con, usuario):
    """Parte b da regra do assunto: "imóveis ocupados" aparece no objeto da portaria depois de mais de dez palavras de assunto, e o
    pedido de avaliação de imóvel ocupado não acha ali compra parecida. Com o objeto curto, as mesmas duas palavras pesam."""
    longo = ("Contratação de portaria e vigia desarmado, recepção, zeladoria, jardinagem, copeiragem, telefonia, brigada, bombeiro civil, "
             "monitoramento eletrônico e controle de acesso para imóveis ocupados pela administração")
    portaria = _compra_com_partes(con, MUNICIPIO, 310, longo, _parte(TR, 1, [_texto(310)]))
    _seis_compras_de_fundo(con, 311)
    pedido = "Avaliação do valor de um imóvel ocupado pelo órgão"
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto=pedido)
    assert r["sinal"]["contagem_tem_compra_parecida"] is False
    assert r["sinal"]["semelhanca_da_mais_parecida"] < base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA
    (ordem,) = base_de_leitura.palavras_em_ordem(con, [longo])
    genericas = base_de_leitura.palavras_genericas([c for c in base_de_leitura.compras_da_base(con) if c["de_contagem"]])
    janela = base_de_leitura.assunto_do_objeto(ordem, genericas)
    (imovel_ocupado,) = base_de_leitura.palavras(con, ["imóveis ocupados"])
    assert len(janela) == base_de_leitura.JANELA_DO_ASSUNTO_DO_OBJETO and not imovel_ocupado & janela
    con.execute("UPDATE compra_publicada_do_orgao SET objeto = 'Portaria para imóveis ocupados pela administração' WHERE chave_origem = %s",
                (portaria,))
    curto = base_de_leitura.buscar(con, usuario, tipo=TR, objeto=pedido)
    assert curto["sinal"]["compra_mais_parecida"]["chave_compra"] == portaria
    assert curto["sinal"]["semelhanca_da_mais_parecida"] > r["sinal"]["semelhanca_da_mais_parecida"]


def test_palavras_em_ordem_seguem_o_texto_e_a_parafrase_com_assunto_em_comum_continua_achada(con, usuario):
    (ordem,) = base_de_leitura.palavras_em_ordem(con, ["Locação de imóvel para o Conselho Tutelar, imóvel com 5 salas"])
    assert ordem == [p for p in dict.fromkeys(ordem)]          # cada palavra uma vez, na primeira vez que aparece
    assert set(ordem) == base_de_leitura.palavras(con, ["Locação de imóvel para o Conselho Tutelar, imóvel com 5 salas"])[0]
    (imovel,), (salas,) = base_de_leitura.palavras(con, ["imóvel", "salas"])
    assert ordem.index(imovel) < ordem.index(salas)
    chave = _compra_com_partes(con, MUNICIPIO, 320, "Locação de imóvel para funcionamento do Conselho Tutelar", _parte(TR, 1, [_texto(320)]))
    _seis_compras_de_fundo(con, 321)
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="Aluguel de imóvel para o Conselho Tutelar")
    assert r["sinal"]["contagem_tem_compra_parecida"] is True and r["compras_parecidas"][0]["chave_compra"] == chave


def test_sem_texto_dos_documentos_o_peso_volta_aos_objetos(con, usuario):
    chave = _compra_com_partes(con, MUNICIPIO, 70, "Aquisição de café torrado e moído", _parte(TR, 1, [_texto(80)]), com_texto=False)
    _compra_com_partes(con, MUNICIPIO, 71, "Locação de ambulância", _parte(TR, 1, [_texto(81)]), com_texto=False)
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado")
    assert r["sinal"]["medida"] == base_de_leitura.MEDIDA_PELOS_OBJETOS
    assert r["sinal"]["contagem_tem_compra_parecida"] is True and r["compras_parecidas"][0]["chave_compra"] == chave


def test_parte_duvidosa_e_nao_identificada_nao_entram(con, usuario):
    chave = _compra_com_partes(con, MUNICIPIO, 20, "Aquisição de café torrado",
                               _parte(TR, 1, [_texto(10, com="cafe torrado")], separacao="duvidosa"),
                               _parte("nao_identificada", 2, [_texto(11, com="cafe torrado")], separacao="duvidosa"),
                               _parte(EDITAL, 3, [_texto(12)]))
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado")
    assert r["sinal"]["contagem_tem_compra_parecida"] is True
    assert r["trechos"] == [] and r["sinal"]["tem_documento_do_tipo"] is False
    (compra,) = r["compras_parecidas"]
    assert compra["chave_compra"] == chave and compra["partes_duvidosas_do_tipo"] == 1 and compra["partes_fora_por_duvida"] == 2
    assert compra["tipos_seguros"] == [EDITAL]
    assert [t["tipo_da_parte"] for t in base_de_leitura.buscar(con, usuario, tipo=EDITAL, objeto="café torrado")["trechos"]] == [EDITAL]


def test_esfera_gravada_em_cada_documento(con):
    esperado = {MUNICIPIO: "municipal", PM: "estadual", MJ: "federal", FORA: None}
    for numero, cnpj in enumerate(esperado, start=1):
        _documentos(con, _compra(con, cnpj, numero, "Objeto qualquer"))
    linhas = con.execute("SELECT c.cnpj_orgao, d.esfera FROM documento_da_compra d JOIN compra_publicada_do_orgao c "
                         "ON c.chave_origem = d.chave_compra").fetchall()
    assert {linha["cnpj_orgao"]: linha["esfera"] for linha in linhas} == esperado


def test_migracao_0024_preenche_a_esfera_dos_documentos_que_ja_existiam(novo_banco_url, tmp_path):
    antes = tmp_path / "migracoes"
    antes.mkdir()
    for arquivo in sorted(compras_banco.PASTA.glob("*.sql")):
        if int(arquivo.name[:4]) <= 17:
            shutil.copy(arquivo, antes / arquivo.name)
    url = novo_banco_url()
    velha = db.conectar("compras", url, pasta_migracoes=antes)
    for numero, cnpj in enumerate((MUNICIPIO, PM, MJ, FORA), start=1):
        chave = _compra(velha, cnpj, numero, "Objeto qualquer")
        velha.execute("INSERT INTO leitura_de_documentos_da_compra (chave_compra, arquivos_na_lista, lista_lida_em, situacao) "
                      "VALUES (%s, 1, %s, 'nao_citou')", (chave, AGORA))
        velha.execute("INSERT INTO documento_da_compra (chave_compra, sequencial_documento, tipo_id, tipo_nome, titulo, situacao, lido_em) "
                      "VALUES (%s, 1, 2, 'Edital', 'doc 1', 'nao_citou', %s)", (chave, AGORA))
    velha.close()
    nova = db.conectar("compras", url, pasta_migracoes=compras_banco.PASTA)
    linhas = nova.execute("SELECT c.cnpj_orgao, d.esfera FROM documento_da_compra d JOIN compra_publicada_do_orgao c "
                          "ON c.chave_origem = d.chave_compra").fetchall()
    assert {linha["cnpj_orgao"]: linha["esfera"] for linha in linhas} == {MUNICIPIO: "municipal", PM: "estadual", MJ: "federal", FORA: None}
    # os órgãos da lista que estavam sem esfera eram todos municipais e passam a dizer isso
    assert nova.execute("SELECT count(*) AS n FROM orgao_do_cliente WHERE esfera IS NULL").fetchone()["n"] == 0
    nova.close()


def test_material_de_outra_esfera_sai_separado_e_nao_conta_para_o_sinal(con, usuario):
    _compra_com_partes(con, PM, 30, "Aquisição de café torrado e moído para o batalhão", _parte(TR, 1, [_texto(20)]))
    _compra_com_partes(con, FORA, 31, "Aquisição de café torrado e moído", _parte(TR, 1, [_texto(21)]))
    _compra_com_partes(con, MUNICIPIO, 32, "Locação de ambulância", _parte(TR, 1, [_texto(22)]))
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído")
    assert r["sinal"]["contagem_tem_compra_parecida"] is False and r["sinal"]["compras_de_contagem_na_base"] == 1
    assert r["compras_parecidas"] == [] and r["trechos"] == []
    outra = r["outra_esfera"]
    assert "Nao conta como compra de Contagem" in outra["aviso"]
    assert {(c["cnpj_orgao"], c["esfera"]) for c in outra["compras_parecidas"]} == {(PM, "estadual"), (FORA, None)}
    assert {t["esfera"] for t in outra["trechos"]} == {"estadual", None}


def test_compra_de_outra_esfera_sem_parte_segura_do_tipo_fica_fora(con, usuario):
    """O caso do PR 197: o contrato federal e a compra só com edital não têm termo e não entram num pedido de termo."""
    so_edital = _compra_com_partes(con, PM, 33, "Aquisição de café torrado e moído", _parte(EDITAL, 1, [_texto(23)]),
                                   _parte(TR, 2, [_texto(24)], separacao="duvidosa"))
    com_termo = _compra_com_partes(con, MJ, 34, "Aquisição de café torrado e moído", _parte(TR, 1, [_texto(25)]))
    _compra_com_partes(con, MUNICIPIO, 35, "Locação de ambulância", _parte(TR, 1, [_texto(26)]))
    termo = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído")
    assert [c["chave_compra"] for c in termo["outra_esfera"]["compras_parecidas"]] == [com_termo]
    edital = base_de_leitura.buscar(con, usuario, tipo=EDITAL, objeto="café torrado e moído")
    assert [c["chave_compra"] for c in edital["outra_esfera"]["compras_parecidas"]] == [so_edital]


def test_texto_repetido_entre_compras_sai_uma_vez_com_as_duas_origens(con, usuario):
    termo = [_texto(40), _texto(41)]
    quase = [_texto(40), _texto(41).replace("termo", "termx", 1)]       # uma palavra trocada em 800
    a = _compra_com_partes(con, MUNICIPIO, 40, "Credenciamento de agências de viagens", _parte(TR, 1, termo))
    b = _compra_com_partes(con, MUNICIPIO, 4, "Credenciamento de agências de viagens", _parte(TR, 5, quase))
    c = _compra_com_partes(con, MUNICIPIO, 41, "Credenciamento de agências de viagens e turismo", _parte(TR, 1, [_texto(42)]))
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="credenciamento de agências de viagens")
    # as três têm todas as palavras do pedido (semelhança 1): o empate vai pela chave, e a de número 4 vem antes e fica com o texto
    assert [x["chave_compra"] for x in r["compras_parecidas"]] == [b, c]
    assert [m["chave_compra"] for m in r["compras_parecidas"][0]["mesmo_texto_em"]] == [a]
    assert r["repetidos"] == {"partes_juntadas": 1, "compras_juntadas": 1}
    assert sorted(t["pagina"] for t in r["trechos"] if t["chave_compra"] == b) == [5, 6]
    assert not any(t["chave_compra"] == a for t in r["trechos"])
    pagina_5 = next(t for t in r["trechos"] if t["chave_compra"] == b and t["pagina"] == 5)
    assert [(o["chave_compra"], o["sequencial_documento"], o["pagina"], o["paginas"]) for o in pagina_5["repetido_em"]] == [(a, 1, 1, [1, 2])]


def test_texto_repetido_entre_contagem_e_outra_esfera_fica_com_contagem(con, usuario):
    termo = [_texto(50)]
    a = _compra_com_partes(con, MUNICIPIO, 50, "Aquisição de café torrado", _parte(TR, 1, termo))
    pm = _compra_com_partes(con, PM, 51, "Aquisição de café torrado", _parte(TR, 1, termo))
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado")
    assert [t["chave_compra"] for t in r["trechos"]] == [a]
    assert [o["chave_compra"] for o in r["trechos"][0]["repetido_em"]] == [pm]
    (outra,) = r["outra_esfera"]["compras_parecidas"]
    assert outra["chave_compra"] == pm and outra["repete_o_texto_de"]["chave_compra"] == a
    assert r["outra_esfera"]["trechos"] == []


def test_mesmo_texto_compara_tamanho_e_sequencias():
    longo = _texto(60, 600)
    assert base_de_leitura.mesmo_texto(base_de_leitura.impressao_do_texto(longo), base_de_leitura.impressao_do_texto(longo))
    trocado = longo.replace("termo", "termx", 3)
    assert base_de_leitura.mesmo_texto(base_de_leitura.impressao_do_texto(longo), base_de_leitura.impressao_do_texto(trocado))
    assert not base_de_leitura.mesmo_texto(base_de_leitura.impressao_do_texto(longo), base_de_leitura.impressao_do_texto(_texto(61, 600)))
    metade = " ".join(longo.split()[:300])
    assert not base_de_leitura.mesmo_texto(base_de_leitura.impressao_do_texto(longo), base_de_leitura.impressao_do_texto(metade))
    assert base_de_leitura.mesmo_texto(base_de_leitura.impressao_do_texto("Página 1"), base_de_leitura.impressao_do_texto("pagina 1"))
    assert not base_de_leitura.mesmo_texto(base_de_leitura.impressao_do_texto("Página 1"), base_de_leitura.impressao_do_texto("pagina 2"))


def test_usuario_fora_do_cadastro_e_recusado(con, base):
    with pytest.raises(base_de_leitura.EntradaInvalida, match="fora do cadastro"):
        base_de_leitura.buscar(con, 999999, tipo=TR, objeto="café")
    with pytest.raises(EventoInvalido, match="fora do cadastro"):
        compras_banco.executar(con, "base_de_leitura.buscar", {"usuario_id": 999999, "tipo": TR, "objeto": "café"})


def test_operacao_da_funcao_do_banco(con, usuario, base):
    assert "base_de_leitura.buscar" in compras_banco.OPERACOES
    r = compras_banco.executar(con, "base_de_leitura.buscar", {"usuario_id": usuario, "tipo": TR, "objeto": "café torrado", "limite": 2})
    assert r["compras_parecidas"][0]["chave_compra"] == base["cafe"] and len(r["trechos"]) == 2


@pytest.mark.parametrize("argumentos", [
    {"tipo": TR, "objeto": "café"},
    {"usuario_id": 1, "tipo": TR, "objeto": "café", "extra": 1},
    {"usuario_id": "1", "tipo": TR, "objeto": "café"},
    {"usuario_id": 1, "tipo": "minuta_de_contrato", "objeto": "café"},
    {"usuario_id": 1, "tipo": TR, "objeto": "  "},
    {"usuario_id": 1, "tipo": TR, "objeto": "x" * 2001},
    {"usuario_id": 1, "tipo": TR, "objeto": "12 34 de"},
    {"usuario_id": 1, "tipo": TR, "objeto": "café", "limite": 0},
    {"usuario_id": 1, "tipo": TR, "objeto": "café", "limite": 41},
    {"usuario_id": 1, "tipo": TR, "objeto": "café", "limite": True},
])
def test_entrada_fora_do_formato_e_recusada(con, usuario, base, argumentos):
    argumentos = {k: (usuario if k == "usuario_id" and v == 1 else v) for k, v in argumentos.items()}
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "base_de_leitura.buscar", argumentos)


# ----------------------------------------------------------------------- busca em até 2 s (20/12/2026, migração 0034)

OBJETOS_DE_TESTE = ["Aquisição de café torrado e moído para as secretarias", "Construção de usina nuclear", "Serviços de usinagem e asfalto usinado",
                    "Aquisição de 10 (dez) bicicletas elétricas, lote 2ª etapa, R$ 1.500,00", "Locação de imóveis e ônibus: câmaras e ações",
                    "", "Rua das Flores, 100, bairro Centro, CEP 32000-000", "   "]


def test_palavras_e_formas_da_compra_ficam_guardadas_e_iguais_ao_calculo_de_cada_busca(con):
    """Os conjuntos que a busca lê da compra são os mesmos que palavras() e formas() calculam sobre o objeto, também com acento,
    plural, algarismo, palavra curta, objeto vazio e só de espaços."""
    for n, objeto in enumerate(OBJETOS_DE_TESTE, start=1):
        _compra_com_partes(con, MUNICIPIO, n, objeto, _parte(TR, 1, [_texto(n)]))
    lidas = {c["objeto"]: c for c in base_de_leitura.compras_da_base(con)}
    assert set(lidas) == set(OBJETOS_DE_TESTE)
    for objeto, compra in lidas.items():
        assert compra["palavras"] == base_de_leitura.palavras(con, [objeto or ""])[0], objeto
        assert compra["formas"] == base_de_leitura.formas(con, [objeto or ""])[0], objeto
        assert "palavras_do_objeto" not in compra and "formas_do_objeto" not in compra
    assert "usin" in lidas["Construção de usina nuclear"]["palavras"] and "usina" in lidas["Construção de usina nuclear"]["formas"]


def test_palavras_guardadas_acompanham_o_objeto_quando_ele_muda_e_tem_indice(con):
    chave = _compra(con, MUNICIPIO, 1, "Aquisição de café")
    def guardadas():
        return con.execute("SELECT palavras_do_objeto, formas_do_objeto FROM compra_publicada_do_orgao WHERE chave_origem = %s", (chave,)).fetchone()
    antes = guardadas()
    assert "caf" in antes["palavras_do_objeto"] and "cafe" in antes["formas_do_objeto"]
    with db.escrever(con):
        con.execute("UPDATE compra_publicada_do_orgao SET objeto = 'Locação de ambulância' WHERE chave_origem = %s", (chave,))
    depois = guardadas()
    assert depois["palavras_do_objeto"] != antes["palavras_do_objeto"] and any(p.startswith("ambulanc") for p in depois["palavras_do_objeto"])
    assert "ambulancia" in depois["formas_do_objeto"]
    indice = con.execute("SELECT indexdef FROM pg_indexes WHERE indexname = 'compra_publicada_do_orgao_palavras' "
                         "AND schemaname = current_schema()").fetchone()
    assert indice is not None and "gin" in indice["indexdef"].lower() and "palavras_do_objeto" in indice["indexdef"]


def test_a_resposta_traz_o_tempo_de_cada_etapa_em_milissegundos(con, usuario, base):
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído")
    tempos = r["tempos_ms"]
    assert set(tempos) == {"montagem_do_pedido", "consulta_ao_banco", "nota_de_parecenca", "leitura_das_partes", "total"}
    assert all(isinstance(v, float) and v >= 0 for v in tempos.values())
    etapas = sum(v for k, v in tempos.items() if k != "total")
    assert abs(tempos["total"] - etapas) <= 0.5 + 0.01 * tempos["total"]   # as quatro etapas fecham o total (arredondamento de 0,1 ms por etapa)
    assert tempos["total"] > 0


def test_o_tempo_das_etapas_chega_pela_operacao_da_funcao_do_banco(con, usuario, base):
    r = compras_banco.executar(con, "base_de_leitura.buscar", {"usuario_id": usuario, "tipo": TR, "objeto": "café torrado e moído"})
    assert r["tempos_ms"]["total"] > 0


def test_o_limite_de_trechos_devolve_os_mesmos_trechos_do_inicio_da_lista_sem_limite(con, usuario):
    """O corte das páginas que nunca saem (as das compras depois das que já completam o limite) não muda o resultado: com qualquer
    limite, os trechos são os primeiros da lista que sai com o limite máximo (40), que tem mais páginas do que as quatro compras abaixo."""
    objetos = ["Aquisição de café torrado e moído", "Aquisição de café torrado", "Aquisição de café", "Aquisição de café torrado e moído tipo A"]
    for n, objeto in enumerate(objetos):
        paginas = [_texto(100 * n + i, com="cafe torrado e moido" if i % 3 == 0 else "") for i in range(6)]
        _compra_com_partes(con, MUNICIPIO, 20 + n, objeto, _parte(TR, 1, paginas[:3]), _parte(TR, 4, paginas[3:]))
    todos = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído", limite=40)
    chaves = lambda r: [(t["chave_compra"], t["ordem_da_parte"], t["pagina"], t["semelhanca_da_pagina"], t["texto"]) for t in r["trechos"]]  # noqa: E731
    assert len(todos["trechos"]) == 24 and len({t["chave_compra"] for t in todos["trechos"]}) == 4
    for limite in (1, 2, 5, 6, 7, 12, 13, 23, 24):
        r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído", limite=limite)
        assert chaves(r) == chaves(todos)[:limite], limite
        assert r["sinal"] == todos["sinal"] and r["compras_parecidas"] == todos["compras_parecidas"]
