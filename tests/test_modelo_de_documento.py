"""O modelo de documento de Contagem (item 5.3, 19/12/2026): as regras do arquivo, a contagem por tipo de documento, a recusa do
arquivo fora da regra e a carga no Postgres de teste."""
from __future__ import annotations

import copy
import json
import re

import pytest

from contato import db
from contato import modelo_de_documento as modelo
from contato.lambdas import compras_banco
from tests import migracoes_reservadas

ARQUIVO = modelo.carregar()
TERMO = next(m for m in ARQUIVO["modelos"] if m["id"] == "termo_saude")


# ---------- o conteúdo do arquivo ----------

def test_cada_documento_entra_uma_vez_e_a_conta_por_tipo_e_a_da_leitura():
    assert ARQUIVO["orgao"] == "contagem"
    assert ARQUIVO["documentos_por_tipo"] == {"termo_de_referencia": 126, "estudo_tecnico_preliminar": 24, "edital": 92,
                                              "aviso_de_dispensa_eletronica": 25, "termo_de_ratificacao": 52,
                                              "autorizacao_de_contratacao_direta": 13}
    assert {m["tipo"] for m in ARQUIVO["modelos"]} == set(modelo.TIPOS)


def test_so_entram_documentos_publicados_no_cnpj_da_prefeitura():
    """Decisão de 20/12/2026: a TransCon e a FUNEC ficam fora até o setor confirmar, listadas com o CNPJ."""
    fora = ARQUIVO["fora_por_orgao"]
    assert {f["cnpj"] for f in fora} == {"08435854000102", "16694465000120"}
    assert len(fora) == 42
    contados = {f["id"] for m in ARQUIVO["modelos"] for f in m["fontes"]} | {e["id"] for e in ARQUIVO["estrutura_propria"]}
    assert all(i.startswith(("pncp-187-", "mod-")) for i in contados)
    assert not contados & {f["id"] for f in fora}


def test_o_termo_da_saude_traz_as_secoes_na_ordem_com_a_contagem():
    assert TERMO["documentos"] == 50
    secoes = [(s["chave"], s["documentos"]) for s in TERMO["secoes"]]
    assert secoes[0] == ("objeto", 49) and secoes[-1] == ("aprovacao_do_ordenador", 50)
    assert all(1 <= q <= 50 for _, q in secoes)


def test_a_frase_fixa_guarda_o_texto_literal_e_o_campo_que_muda_fica_entre_chaves():
    frases = [f for m in ARQUIVO["modelos"] for s in m["secoes"] for f in s["frases"]]
    assert len(frases) > 1000
    com_campo = [f for f in frases if "campos" in f]
    assert com_campo and all(re.findall(r"\{(\w+)\}", f["texto"]) == [c["tipo"] for c in f["campos"]] for f in com_campo)


def test_o_arquivo_nao_tem_dado_pessoal_escrito():
    texto = modelo.ARQUIVO_PADRAO.read_text(encoding="utf-8")
    assert "@" not in texto and not re.search(r"\d{3}\.\d{3}\.\d{3}-\d{2}", texto)
    assert not re.search(r"(?i)matr[ií]cula\s*:?\s*(n[º°o.]*\s*)?\d", texto)


# ---------- o arquivo fora da regra ----------

def _sem_secao(a):
    a["modelos"][0]["secoes"][1]["ordem"] = 9


def _secao_maior_que_o_modelo(a):
    a["modelos"][0]["secoes"][0]["documentos"] = a["modelos"][0]["documentos"] + 1


def _campo_fora_da_ordem(a):
    frase = next(f for m in a["modelos"] for s in m["secoes"] for f in s["frases"] if f.get("campos"))
    frase["campos"] = frase["campos"] + [{"tipo": "texto"}]


def _chave_desconhecida(a):
    a["modelos"][0]["secoes"][0]["frases"].append({"texto": "Pagamento em {banco}.", "documentos": 1, "campos": [{"tipo": "banco"}]})


def _valor_em_campo_pessoal(a):
    a["modelos"][0]["secoes"][0]["frases"].append({"texto": "Responsável {nome}.", "documentos": 1, "campos": [{"tipo": "nome", "valores_vistos": []}]})


def _documento_em_dois_modelos(a):
    termos = [m for m in a["modelos"] if m["tipo"] == "termo_de_referencia"]
    termos[1]["fontes"][0] = copy.deepcopy(termos[0]["fontes"][0])


def _conta_errada(a):
    a["documentos_por_tipo"]["edital"] += 1


def _modelo_repetido(a):
    a["modelos"][1]["id"] = a["modelos"][0]["id"]


def _tipo_desconhecido(a):
    a["modelos"][0]["tipo"] = "parecer"


def _sem_campo(a):
    del a["estrutura_propria"]


def _fora_contado_num_modelo(a):
    f = a["modelos"][0]["fontes"][0]
    a["fora_por_orgao"].append({"tipo": a["modelos"][0]["tipo"], "id": f["id"], "origem": f["origem"], "cnpj": "08435854000102"})


def _fora_sem_cnpj(a):
    a["fora_por_orgao"][0]["cnpj"] = "TransCon"


def _texto_com(dado):
    def mudar(a):
        a["modelos"][0]["secoes"][0]["titulo"] += f" {dado}"
    return mudar


@pytest.mark.parametrize("mudar", [
    pytest.param(_sem_secao, id="ordem com salto"),
    pytest.param(_secao_maior_que_o_modelo, id="secao em mais documentos que o modelo"),
    pytest.param(_campo_fora_da_ordem, id="campos que nao seguem as chaves"),
    pytest.param(_chave_desconhecida, id="chave fora da lista"),
    pytest.param(_valor_em_campo_pessoal, id="valor em campo pessoal"),
    pytest.param(_documento_em_dois_modelos, id="documento contado duas vezes"),
    pytest.param(_conta_errada, id="conta por tipo errada"),
    pytest.param(_modelo_repetido, id="modelo repetido"),
    pytest.param(_tipo_desconhecido, id="tipo desconhecido"),
    pytest.param(_sem_campo, id="campo do arquivo faltando"),
    pytest.param(_fora_contado_num_modelo, id="documento de orgao que nao entra contado num modelo"),
    pytest.param(_fora_sem_cnpj, id="documento fora sem cnpj"),
    pytest.param(_texto_com(".".join(["123", "456", "789"]) + "-09"), id="cpf"),  # montado aqui para o grep do CI não ver um CPF
    pytest.param(_texto_com("fulano@exemplo.com.br"), id="e-mail"),
    pytest.param(_texto_com("(31) 3352-0000"), id="telefone"),
    pytest.param(_texto_com("Matrícula 12.345-6"), id="matricula"),
])
def test_o_arquivo_fora_da_regra_e_recusado_inteiro(tmp_path, mudar):
    arquivo = copy.deepcopy(ARQUIVO)
    mudar(arquivo)
    caminho = tmp_path / "modelo.json"
    caminho.write_text(json.dumps(arquivo, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(modelo.ModeloInvalido):
        modelo.carregar(caminho)


# ---------- a carga ----------

@pytest.fixture
def con(banco_url):
    conexao = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield conexao
    conexao.close()


def _foto(con) -> dict[str, dict]:
    linhas = con.execute("SELECT * FROM modelo_de_documento").fetchall() \
        + con.execute("SELECT * FROM secao_do_modelo_de_documento").fetchall()
    return {linha["chave"]: dict(linha) for linha in linhas}


def _pequeno(*ids: str) -> dict:
    return {**ARQUIVO, "modelos": [copy.deepcopy(m) for m in ARQUIVO["modelos"] if m["id"] in ids]}


def _contas(modelos: int, secoes: int, novas=(0, 0), mudadas=(0, 0), retiradas=(0, 0)) -> dict:
    return {"modelos": {"total": modelos, "novas": novas[0], "mudadas": mudadas[0], "retiradas": retiradas[0]},
            "secoes": {"total": secoes, "novas": novas[1], "mudadas": mudadas[1], "retiradas": retiradas[1]}}


def test_a_segunda_carga_nao_duplica_nem_muda_linha(con):
    modelos, secoes = len(ARQUIVO["modelos"]), sum(len(m["secoes"]) for m in ARQUIVO["modelos"])
    assert modelo.gravar(con, ARQUIVO) == _contas(modelos, secoes, novas=(modelos, secoes))
    antes = _foto(con)
    assert len(antes) == modelos + secoes
    saude = antes["contagem/termo_saude/objeto"]
    assert saude["modelo"] == "contagem/termo_saude" and saude["ordem"] == 1 and saude["documentos"] == 49
    assert saude["conteudo"]["titulos_vistos"] == TERMO["secoes"][0]["titulos_vistos"]
    assert modelo.gravar(con, ARQUIVO) == _contas(modelos, secoes)
    assert _foto(con) == antes


def test_o_que_muda_e_atualizado_e_o_que_sai_fica_marcado_sem_ser_apagado(con):
    dois = _pequeno("termo_saude", "edital_saude_pregao")
    secoes = sum(len(m["secoes"]) for m in dois["modelos"])
    modelo.gravar(con, dois)
    so_o_termo = _pequeno("termo_saude")
    so_o_termo["modelos"][0]["secoes"][0]["titulo"] = "DO OBJETO"
    termo = len(so_o_termo["modelos"][0]["secoes"])
    assert modelo.gravar(con, so_o_termo) == _contas(1, termo, mudadas=(0, 1), retiradas=(1, secoes - termo))
    linhas = _foto(con)
    assert len(linhas) == 2 + secoes
    assert linhas["contagem/termo_saude/objeto"]["titulo"] == "DO OBJETO"
    assert linhas["contagem/edital_saude_pregao"]["retirada_em"] and linhas["contagem/termo_saude"]["retirada_em"] is None
    assert all(l["retirada_em"] for k, l in linhas.items() if k.startswith("contagem/edital_saude_pregao/"))
    volta = modelo.gravar(con, dois)
    assert volta["modelos"]["mudadas"] == 1 and volta["secoes"]["mudadas"] == secoes - termo + 1
    assert not any(l["retirada_em"] for l in _foto(con).values())


# ---------- a numeração provisória ----------

@pytest.mark.skipif(not migracoes_reservadas.faltam(), reason="os pacotes com os números reservados já entraram")
def test_o_codigo_de_producao_recusa_a_0031_enquanto_faltar_numero_reservado():
    with pytest.raises(db.MigracaoInvalida):
        migracoes_reservadas.listar_de_producao(compras_banco.PASTA)


# ---------- a leitura modelo_de_documento.contar, que o conferente chama no ar ----------

def test_modelo_de_documento_contar_devolve_so_contagens_do_arquivo_inteiro(con):
    assert "modelo_de_documento.contar" in compras_banco.OPERACOES
    vazio = compras_banco.executar(con, "modelo_de_documento.contar", {})
    assert (vazio["modelos"], vazio["secoes"], vazio["frases"], vazio["documentos_de_origem"]) == (0, 0, 0, 0)
    modelo.gravar(con, ARQUIVO)
    r = compras_banco.executar(con, "modelo_de_documento.contar", {})
    assert (r["modelos"], r["secoes"], r["frases"], r["documentos_de_origem"]) == (21, 345, 3174, 316)
    assert r["frases"] == sum(len(s["frases"]) for m in ARQUIVO["modelos"] for s in m["secoes"]) \
        + sum(len(m["abertura"]["frases"]) for m in ARQUIVO["modelos"])
    assert r["documentos_de_origem"] + len(ARQUIVO["estrutura_propria"]) == 332
    assert sum(r["modelos_por_tipo"].values()) == 21
    assert r["modelos_por_tipo"] == {t: sum(1 for m in ARQUIVO["modelos"] if m["tipo"] == t) for t in sorted({m["tipo"] for m in ARQUIVO["modelos"]})}
    assert r["documentos_de_origem_por_cnpj_fora"] == {"08435854000102": 0, "16694465000120": 0}
    texto = json.dumps(r, ensure_ascii=False)
    assert not any(f["id"] in texto for m in ARQUIVO["modelos"] for f in m["fontes"]) and "OBJETO" not in texto


def test_modelo_de_documento_contar_acha_documento_de_origem_dos_cnpjs_de_fora_e_nao_conta_o_retirado(con):
    a = copy.deepcopy(_pequeno("termo_saude"))
    a["modelos"][0]["fontes"][0]["id"] = "pncp-084-1-2026-9"
    a["modelos"][0]["fontes"][1]["id"] = "pncp-166-1-2026-9"
    modelo.gravar(con, a)
    r = compras_banco.executar(con, "modelo_de_documento.contar", {})
    assert r["documentos_de_origem_por_cnpj_fora"] == {"08435854000102": 1, "16694465000120": 1} and r["modelos"] == 1


@pytest.mark.parametrize("argumentos", [{"tipo": "edital"}, {"tipo": "x'; DROP TABLE modelo_de_documento; --"}, {"sql": "SELECT 1"}, {"limite": 1}])
def test_modelo_de_documento_contar_nao_aceita_parametro_que_vire_sql(con, argumentos):
    modelo.gravar(con, _pequeno("termo_saude"))
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "modelo_de_documento.contar", argumentos)
    assert compras_banco.executar(con, "modelo_de_documento.contar", {})["modelos"] == 1
