"""O programa que monta o modelo de documento de Contagem (scripts/modelo_de_documento): as regras em texto de exemplo,
e o dado revisado à mão batendo com o arquivo de dados versionado.

A montagem inteira precisa dos PDFs, que moram fora do repositório. A prova dela (o comando refaz o arquivo de dados
linha por linha) está na descrição da PR.
"""

import json
from collections import Counter
from pathlib import Path

import pytest

from scripts.modelo_de_documento import estruturas, final, montar
from scripts.modelo_de_documento.leitura import gira_pgm
from scripts.modelo_de_documento.partes import partes
from scripts.modelo_de_documento.repetidos import unicos
from scripts.modelo_de_documento.segmenta import secoes

RAIZ = Path(__file__).resolve().parents[1]
DADOS = RAIZ / "contato" / "dados" / "modelo_de_documento_de_contagem.json"
TITULOS = ["OBJETO", "JUSTIFICATIVA", "REQUISITOS DA CONTRATAÇÃO", "MODELO DE EXECUÇÃO", "GESTÃO E FISCALIZAÇÃO",
           "CRITÉRIOS DE PAGAMENTO", "SANÇÕES"]
CORPO = "\n".join(
    f"{i}. {t}\n{i}.1 O texto da seção {i} explica a regra da contratação em uma linha comum.\n"
    f"{i}.2 Outra linha do texto da seção {i}, com mais palavras de corpo."
    for i, t in enumerate(TITULOS, 1)
)


def test_a_pagina_gira_como_no_pillow_nas_tres_posicoes():
    # 3 de largura e 2 de altura: linhas [1 2 3] e [4 5 6], girando no sentido anti-horário
    px = bytes([1, 2, 3, 4, 5, 6])
    assert gira_pgm(3, 2, px, 90) == (2, 3, bytes([3, 6, 2, 5, 1, 4]))
    assert gira_pgm(3, 2, px, 180) == (3, 2, bytes([6, 5, 4, 3, 2, 1]))
    assert gira_pgm(3, 2, px, 270) == (2, 3, bytes([4, 1, 5, 2, 6, 3]))


def test_as_secoes_saem_na_ordem_e_o_sumario_nao_conta():
    sumario = "SUMÁRIO\n" + "\n".join(f"{i}. {t}" for i, t in enumerate(TITULOS, 1))
    _, s = secoes("TERMO DE REFERÊNCIA\n" + sumario + "\n\f" + CORPO)
    assert [(x["n"], x["titulo"], x["pagina"]) for x in s] == [(i, t, 2) for i, t in enumerate(TITULOS, 1)]


def test_o_edital_se_divide_em_corpo_termo_embutido_e_minuta_de_contrato():
    corpo_do_edital = "\n".join(
        f"{i}. {t}\n{i}.1 Texto do edital na seção {i}, com regra de participação."
        for i, t in enumerate(["DO OBJETO", "DA PARTICIPAÇÃO", "DA PROPOSTA", "DO JULGAMENTO", "DA HABILITAÇÃO",
                               "DOS RECURSOS", "DAS DISPOSIÇÕES GERAIS"], 1)
    )
    texto = (
        "EDITAL DE PREGÃO ELETRÔNICO Nº 12/2026\n" + corpo_do_edital + "\n\fANEXO I\nTERMO DE REFERÊNCIA\n" + CORPO
        + "\n\fANEXO II\nMINUTA DO CONTRATO\nCLÁUSULA PRIMEIRA\ntexto do contrato"
    )
    _, P = partes(texto)
    assert [(p["tipo"], p["pagina"]) for p in P] == [("corpo", 1), ("termo", 2), ("contrato", 3)]


def test_o_mesmo_documento_nas_duas_fontes_conta_uma_vez_e_fica_a_versao_mais_nova():
    docs = [
        dict(id="pncp-187-10-2026-1", tipo="tr", secretaria="Saúde", extracao="texto"),
        dict(id="pncp-187-10-2026-2", tipo="tr", secretaria="Saúde", extracao="texto"),
        dict(id="mod-termo_pdf", tipo="tr", secretaria="Saúde", extracao="texto"),
        dict(id="pncp-187-11-2026-1", tipo="tr", secretaria="Saúde", extracao="texto"),
    ]
    pares = [(0.75, 0.8, "pncp-187-10-2026-1", "pncp-187-10-2026-2", "tr"),
             (0.98, 0.99, "mod-termo_pdf", "pncp-187-10-2026-1", "tr")]
    unicos(docs, pares)
    assert [d["repetido_de"] for d in docs] == ["pncp-187-10-2026-2", None, "pncp-187-10-2026-2", None]


@pytest.fixture
def nomes(tmp_path):
    arquivo = tmp_path / "nomes.json"
    arquivo.write_text(json.dumps({"nomes": ["Fulana de Tal"], "bloco_de_assinatura": ["CICRANO"]}))
    return final.Nomes(arquivo)


def test_nome_email_telefone_e_matricula_viram_campo_na_ordem_do_texto(nomes):
    t, campos = final.limpo(
        "Responsável: FULANA DE TAL, matrícula 12345, e-mail fulana@exemplo.gov.br, telefone (31) 3352-0000, "
        "prazo de {prazo}.",
        [{"tipo": "prazo", "valores_vistos": [{"valor": "30 dias", "documentos": 3}]}],
        nomes,
    )
    assert t == "Responsável: {nome}, matrícula {matricula}, e-mail {email}, telefone {telefone}, prazo de {prazo}."
    assert [c["tipo"] for c in campos] == ["nome", "matricula", "email", "telefone", "prazo"]
    assert campos[-1]["valores_vistos"] == [{"valor": "30 dias", "documentos": 3}]


def test_frase_de_bloco_de_assinatura_sai_inteira(nomes):
    assert final.limpo("Cicrano Beltrano, Secretário Municipal", [], nomes) is None
    assert final.limpo("Documento assinado de forma digital por alguém", [], nomes) is None


def test_documento_sem_estrutura_revisada_para_a_montagem():
    docs = [dict(tipo="tr", id="pncp-187-999-2026-1", origem="avulso", reserva=False, secoes=[])]
    with pytest.raises(estruturas.EstruturaNaoRevisada, match="sem estrutura revisada"):
        estruturas.estruturas(docs)


def test_o_dado_revisado_bate_com_o_arquivo_de_dados_versionado():
    lista = estruturas._R["estrutura_por_documento"]["documentos"]
    J = json.loads(DADOS.read_text())
    tipo = {"termo_de_referencia": "tr", "estudo_tecnico_preliminar": "etp", "edital": "edital",
            "aviso_de_dispensa_eletronica": "aviso", "termo_de_ratificacao": "ratificacao",
            "autorizacao_de_contratacao_direta": "autorizacao"}
    do_arquivo = [(f"{tipo[m['tipo']]}/{f['id']}/{f['origem']}", m["id"]) for m in J["modelos"] for f in m["fontes"]]
    do_arquivo += [(f"{tipo[d['tipo']]}/{d['id']}/{d['origem']}", None) for d in J["estrutura_propria"]]
    assert sorted(map(tuple, lista), key=str) == sorted(do_arquivo, key=str)
    assert len(lista) == len({k for k, _ in lista}) == sum(J["documentos_por_tipo"].values()) == 374
    assert Counter(e for _, e in lista if e) == {m["id"]: m["documentos"] for m in J["modelos"]}
    assert set(estruturas._R["nome_do_modelo"]["nomes"]) == {m["id"] for m in J["modelos"]}


def test_a_montagem_nao_roda_sem_o_arquivo_de_nomes_de_servidor(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        montar.main(["--textos", "x.jsonl", "--portfolio", str(tmp_path), "--trabalho", str(tmp_path),
                     "--saida", str(tmp_path / "s.json")])
    assert e.value.code == 2
    assert "--nomes" in capsys.readouterr().err
