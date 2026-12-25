"""As 6 normas federais de compras e a releitura da Lei 14.133 pela página da Câmara dos Deputados (Decisões 106 e 126, 23/12/2026).

Entrada: a semente de verdade (contato/dados/base_dos_decretos), páginas da Câmara escritas no teste e o portal de mentira dos testes da
varredura. Nenhum teste abre a internet nem a AWS."""
from __future__ import annotations

import http.client
import json
import re
import shutil
from collections import Counter

import pytest

from contato import atualizacao_da_noite as an
from contato import normas_atualizacao as na
from contato import normas_corte, normas_da_camara, recusas_no_banco
from contato import normas_por_artigo as npa
from tests.test_normas_atualizacao import Aberto, cliente, paginas_do_portal, portfolio
from tests.test_recusas_no_banco import dias_antes

SEMENTE = an.SEMENTE_DOS_DECRETOS
FEDERAIS = {("lei", 8666, 1993): 128, ("lei", 10520, 2002): 13, ("lei", 12462, 2011): 75, ("lei", 13303, 2016): 98,
            ("lei_complementar", 123, 2006): 140, ("decreto", 10818, 2021): 8}
DEZ = ("lei", 10520, 2002)
QUATORZE = ("lei", 14133, 2021)
DECRETO = ("decreto", 10818, 2021)
NOVA = "Art. 2º Dois, com redação nova. (Artigo com redação dada pela Lei nº 99.999, de 1/12/2026)"
NOVO = "Art. 2º-A Novo. (Artigo acrescido pela Lei nº 99.999, de 1/12/2026)"


def _registros() -> list[dict]:
    arquivo = SEMENTE / na.PASTA_DOS_DECRETOS / na.ARQUIVO_DOS_REGISTROS
    return [json.loads(x) for x in arquivo.read_text(encoding="utf-8").splitlines() if x.strip()]


def _classificadas(norma: tuple) -> dict[str, npa.Decisao]:
    linhas = [npa.conferir_linha(r, "linha") for r in _registros() if (r["norma"], r["numero"], r["ano"]) == norma]
    return {x["artigo"]: x["decisao"] for x in npa.classificar(linhas)}


def pagina(titulo: str, *artigos: str, nota: str = "", ementa: str = "Dispõe sobre compras.") -> str:
    linhas = ["CÂMARA DOS DEPUTADOS", titulo, *([nota] if nota else []), ementa, "O PRESIDENTE DA REPÚBLICA", *artigos,
              "Brasília, 1º de abril de 2021", "FULANO"]
    return "<html><body>" + "".join(f"<p>{x}</p>" for x in linhas) + "</body></html>"


def pagina_dos_dados(situacao: str) -> str:
    return f"<p>DECRETO Nº 10.818, DE 27 DE SETEMBRO DE 2021</p><p>EMENTA: x</p><p>{situacao}</p><p>Indexação</p><p>Rodapé</p>"


def paginas_da_camara(segundo: str = "Art. 2º Dois.", situacao: str = "Situação: Não consta revogação expressa") -> dict[str, str]:
    p = normas_da_camara.PAGINAS
    return {p[DEZ][0]: pagina("LEI Nº 10.520, DE 17 DE JULHO DE 2002", "Art. 1º Pregão.", "Art. 2º (VETADO).", "§ 1º Fica.",
                              nota="(Revogada em 30/12/2023 pela Lei nº 14.133, de 1º/4/2021)"),
            p[QUATORZE][0]: pagina("LEI Nº 14.133, DE 1º DE ABRIL DE 2021", "Art. 1º Um.", segundo),
            p[DECRETO][0]: pagina("DECRETO Nº 10.818, DE 27 DE SETEMBRO DE 2021", "Art. 1º Luxo.",
                                  "Este texto não substitui o original publicado no Diário", "Art. 9º Rodapé."),
            p[DECRETO][1]: pagina_dos_dados(situacao)}


def pasta_com_as_federais(tmp_path):
    """A pasta mínima da varredura mais a Lei 10.520, a página da Lei 14.133 e o Decreto 10.818 em leis_federais/."""
    raiz = portfolio(tmp_path)
    pasta = raiz / normas_corte.PASTA_FEDERAL
    (pasta / "referencia").mkdir(parents=True)
    for norma in (DEZ, QUATORZE, DECRETO):
        texto = normas_da_camara.baixa(cliente(paginas_da_camara()), norma, "2026-12-01")
        (pasta / f"{norma[0]}_{norma[1]}_{norma[2]}.md").write_text(texto, encoding="utf-8")
    shutil.copy2(raiz / normas_corte.LEI_NA_CAMARA, raiz / normas_corte.LEI_NA_CAMARA_REFERENCIA)
    normas_corte.gravar(normas_corte.cortar_a_pasta(raiz)[0], raiz / na.PASTA_DOS_DECRETOS / na.ARQUIVO_DOS_REGISTROS)
    return raiz


def test_as_6_normas_estao_na_semente_com_a_contagem_do_corte_e_a_esfera_federal():
    registros = _registros()
    federais = [r for r in registros if r.get("esfera") == "federal"]
    assert Counter((r["norma"], r["numero"], r["ano"]) for r in federais) == FEDERAIS and len(federais) == 462
    assert registros[1209:] == federais and len(registros) == 1671   # as de antes ficam iguais e na mesma ordem
    assert {p.name for p in normas_corte.arquivos_federais(SEMENTE)} == {f"{t}_{n}_{a}.md" for t, n, a in normas_da_camara.PAGINAS}


def test_a_situacao_de_cada_norma_federal():
    assert {d.situacao for d in _classificadas(("lei", 8666, 1993)).values()} == {"revogada"}
    assert {(d.situacao, d.por_norma) for d in _classificadas(DEZ).values()} == {("revogada", "Lei 14.133/2021, art. 193")}
    rdc = _classificadas(("lei", 12462, 2011))
    assert [a for a, d in rdc.items() if d.situacao == "revogada"] == [*(str(n) for n in range(1, 45)), "44-A", "45", "46", "47", "47-A"]
    assert {rdc[a].por_norma for a in ("1", "44-A", "47-A")} == {"Lei 14.133/2021"} and rdc["48"].situacao == "vigente"
    estatais = _classificadas(("lei", 13303, 2016))
    assert {d.situacao for d in estatais.values()} == {"vigente"}   # o art. 21 tem só o caput vetado
    pequenas = _classificadas(("lei_complementar", 123, 2006))
    assert {a: d.por_norma for a, d in pequenas.items() if d.situacao == "revogada"} == {
        "53": None, "72": "Lei Complementar 155/2016", "78": None, "87-B": "Lei Complementar 227/2026"}
    assert pequenas["44"].situacao == "vigente" and pequenas["49-B"].situacao == "vetada"
    assert {d.situacao for d in _classificadas(DECRETO).values()} == {"vigente"}


def test_a_lei_14133_da_camara_tem_os_mesmos_artigos_da_guardada_e_nao_muda_nada():
    lei = [r for r in _registros() if r["numero"] == 14133]
    assert len(lei) == 199 and {r["arquivo_origem"] for r in lei} == {normas_corte.LEI["arquivo"]}
    linhas, _ = normas_corte.linhas_do_md((SEMENTE / normas_corte.LEI_NA_CAMARA).read_text(encoding="utf-8"))
    assert {r["artigo"] for r in normas_corte.cortar(linhas)[0]} == {r["artigo"] for r in lei}


def test_grupo_de_artigos_revogados_vira_um_registro_por_artigo():
    nota = "Arts. 3º a 5º. (Revogados pela Lei nº 14.133, de 1º/4/2021)"
    cortados, excecoes = normas_corte.cortar(["Art. 1º Um.", "Art. 2º Dois.", nota, "Art. 6º Seis."])
    assert [r["artigo"] for r in cortados] == ["1", "2", "3", "4", "5", "6"] and not excecoes
    assert [normas_corte.situacao(r, None) for r in cortados] == [None, None, "revogado", "revogado", "revogado", None]
    fora, _ = normas_corte.cortar(["Art. 1º Um.", nota])   # grupo que não segue a sequência fica no texto do artigo anterior
    assert [r["artigo"] for r in fora] == ["1"] and nota in fora[0]["linhas"]


def test_as_citadas_fora_da_base_perdem_as_6():
    fora = {(c["tipo"].replace(" ", "_"), c["numero"], c["ano"]) for c in na.citadas_fora_da_base(SEMENTE)}
    assert fora.isdisjoint(FEDERAIS)


def test_a_releitura_le_as_federais_e_sem_mudanca_nao_grava_nada(tmp_path):
    raiz = pasta_com_as_federais(tmp_path)
    rel = na.varrer(raiz, cliente({**paginas_do_portal(), **paginas_da_camara()}), hoje="2026-12-23")
    federais = [x for x in rel["lidas_no_portal"] if x["esfera"] == "federal"]
    assert {(x["tipo"], x["numero"], x["ano"]) for x in federais} == {DEZ, QUATORZE, DECRETO}
    assert not [f for f in rel["falhas"] if "reler" in f["motivo"]] and not rel["bloqueio_da_camara"] and not rel["dados_da_norma_mudaram"]
    assert not [m for m in rel["mudados"] if "14133" in m["arquivo"] or "10520" in m["arquivo"] or "10818" in m["arquivo"]]
    assert not [n for n in rel["registros"]["normas_tocadas"] if "federal" in n or "14133" in n]


@pytest.mark.parametrize("gravar", [True, False])
def test_artigo_da_14133_que_muda_na_camara_troca_o_texto_e_o_novo_entra(tmp_path, gravar):
    raiz = pasta_com_as_federais(tmp_path)
    paginas = {**paginas_do_portal(), **paginas_da_camara(f"{NOVA}</p><p>{NOVO}")}
    rel = na.varrer(raiz, cliente(paginas), hoje="2026-12-23", gravar=gravar)
    assert [m["artigos_mudados"] for m in rel["mudados"] if m["arquivo"] == "lei_14133_2021.md"] == [["2", "2-A"]]
    assert "lei 14133/2021" in rel["registros"]["normas_tocadas"]
    lei = [(r["artigo"], r["texto"], r["arquivo_origem"]) for r in normas_corte.cortar_a_pasta(raiz)[0] if r["numero"] == 14133]
    if gravar:
        assert lei == [("1", "Art. 1 Lei um.", normas_corte.LEI["arquivo"]),
                       ("2", NOVA, normas_corte.LEI_NA_CAMARA),
                       ("2-A", NOVO, normas_corte.LEI_NA_CAMARA)]
        assert (raiz / "leis_federais" / "anteriores" / "lei_14133_2021_ate_2026-12-23.md").exists()
        de_novo = na.varrer(raiz, cliente(paginas), hoje="2026-12-24")
        assert "lei 14133/2021" not in de_novo["registros"]["normas_tocadas"]
    else:
        assert [x[1] for x in lei] == ["Art. 1 Lei um.", "Art. 2 Lei dois."]


@pytest.mark.parametrize(("texto", "avisa"), [("Art. 2º  dois ; (Vide Decreto nº 9, de 2026)", False), ("Art. 2º Três.", True)])
def test_diferenca_de_forma_ou_sem_nota_de_lei_nao_troca_a_14133(tmp_path, texto, avisa):
    raiz = pasta_com_as_federais(tmp_path)
    rel = na.varrer(raiz, cliente({**paginas_do_portal(), **paginas_da_camara(texto)}), hoje="2026-12-23")
    assert "lei 14133/2021" not in rel["registros"]["normas_tocadas"]
    assert any("Lei 14.133 na Câmara, conferir: o art. 2 mudou" in a for a in rel["aviso"]) is avisa


def test_o_conteudo_da_14133_na_camara_esta_todo_no_texto_guardado():
    """Linha a linha, sem as notas. O Planalto escreve "Regulamento" e "Vigência" soltos no fim da linha, e a Câmara repete o "§ 4º" do
    art. 121. Fora isso, tudo o que a Câmara dá como em vigor em 23/12/2026 está no texto guardado."""
    def conteudo(linha: str) -> str:
        linha = re.sub(r"(?:\s*\(?\b(?:Regulamento|Vigência)\b\)?)+$", "", re.sub(r"\(Vide [^()]*\)(?:\s*Vigência)?", "", linha).strip())
        return normas_corte.conteudo_sem_forma(linha.replace("§ 4º § 4º", "§ 4º"))

    guardado: dict[str, set[str]] = {}
    for r in _registros():
        if r["numero"] == 14133:
            guardado.setdefault(r["artigo"], set()).update(conteudo(x) for x in r["texto"].split("\n"))
    linhas, _ = normas_corte.linhas_do_md((SEMENTE / normas_corte.LEI_NA_CAMARA).read_text(encoding="utf-8"))
    fora = [(r["artigo"], x[:40]) for r in normas_corte.cortar(linhas)[0] for x in r["linhas"]
            if conteudo(x) not in guardado[r["artigo"]]]
    assert fora == []


def test_a_recusa_da_camara_avisa_e_nao_desfaz_a_varredura_de_contagem(tmp_path):
    raiz = pasta_com_as_federais(tmp_path)
    paginas = {**paginas_do_portal(), **{u: "<div class='g-recaptcha'></div>" for u in paginas_da_camara()}}
    rel = na.varrer(raiz, cliente(paginas), hoje="2026-12-23")
    assert rel["bloqueio"] is None and rel["ultima_nova"]["varrida_em"] == "2026-12-23"
    assert any("releitura das normas federais parou" in a for a in rel["aviso"])
    assert {x["esfera"] for x in rel["lidas_no_portal"]} == {"municipal"}


def test_a_lei_federal_que_a_camara_recusa_em_tres_varreduras_nao_segura_as_outras(tmp_path):
    raiz = pasta_com_as_federais(tmp_path)
    paginas = {**paginas_do_portal(), **paginas_da_camara()}
    primeira = sorted(p.name for p in normas_corte.arquivos_federais(raiz))[0]
    m = normas_corte.ARQUIVO_DA_NORMA.match(primeira)
    endereco = normas_da_camara.PAGINAS[(m.group(1), int(m.group(2)), int(m.group(3)))][0]

    marcas: dict[str, str] = {}

    def varre(hoje, erro_em=endereco):
        marcas.update({item: dias_antes(marca, 30) for item, marca in marcas.items()})
        rel = na.varrer(raiz, cliente(paginas, erro_em=erro_em, codigo=403), hoje=hoje, recusas_da_camara=recusas_no_banco.Fila(marcas))
        return rel, sum(x["esfera"] == "federal" for x in rel["lidas_no_portal"])

    rel, lidas = varre("2026-12-23")
    assert rel["bloqueio_da_camara"] and lidas == 0 and list(marcas) == [primeira]
    for hoje, vezes in (("2027-01-22", 2), ("2027-02-21", 3)):
        rel, lidas = varre(hoje)
        assert rel["bloqueio_da_camara"] is None and lidas == 2 and rel["entraram_na_lista"][primeira].startswith(f"o portal recusou {vezes} vezes, ")
        assert "páginas de norma na lista dos recusados" in rel["aviso"][0] and primeira in rel["aviso"][0]
    rel, lidas = varre("2027-03-23", erro_em=None)
    assert lidas == 3 and marcas == {}


def test_a_pagina_que_nao_e_da_norma_vira_falha_e_o_texto_guardado_fica(tmp_path):
    raiz = pasta_com_as_federais(tmp_path)
    antes = (raiz / normas_corte.LEI_NA_CAMARA).read_text(encoding="utf-8")
    paginas = {**paginas_do_portal(), **paginas_da_camara(), normas_da_camara.PAGINAS[QUATORZE][0]: "<p>Página em manutenção</p>"}
    rel = na.varrer(raiz, cliente(paginas), hoje="2026-12-23")
    assert ["reler lei_14133_2021.md"] == [f["motivo"] for f in rel["falhas"] if "reler" in f["motivo"]]
    assert (raiz / normas_corte.LEI_NA_CAMARA).read_text(encoding="utf-8") == antes


def test_a_mudanca_nos_dados_do_decreto_federal_avisa(tmp_path):
    raiz = pasta_com_as_federais(tmp_path)
    paginas = {**paginas_do_portal(), **paginas_da_camara(situacao="Situação: Revogado")}
    rel = na.varrer(raiz, cliente(paginas), hoje="2026-12-23")
    assert rel["dados_da_norma_mudaram"] == ["decreto federal 10818/2021"]
    assert any("conferir: decreto federal 10818/2021" in a for a in rel["aviso"])


def test_o_estado_que_ja_existe_recebe_as_federais_e_a_referencia_uma_vez_so(tmp_path):
    estado = tmp_path / "estado"
    an.semeia(estado)
    federal = estado / an.PASTA_DOS_DECRETOS / normas_corte.PASTA_FEDERAL
    shutil.rmtree(federal)
    assert sorted(an.semeia_o_que_falta(estado)) == sorted(f"{t}_{n}_{a}.md" for t, n, a in normas_da_camara.PAGINAS)
    assert (federal / "referencia" / "lei_14133_2021.md").exists()
    assert an.semeia_o_que_falta(estado) == []


def test_o_cliente_so_abre_a_legislacao_da_camara():
    with pytest.raises(ValueError):
        cliente({}).pagina_da_camara("https://exemplo.invalid/legin/fed/lei.html")


class _Corta:
    """O portal de mentira que corta a resposta de um endereço nas primeiras `vezes` leituras."""

    def __init__(self, paginas: dict[str, str], endereco: str, vezes: int):
        self.normal, self.endereco, self.vezes = Aberto(paginas), endereco, vezes

    def __call__(self, req, timeout=0):
        resposta = self.normal(req, timeout)
        if req.full_url == self.endereco and self.vezes > 0:
            self.vezes -= 1

            def corta():
                raise http.client.IncompleteRead(b"")
            resposta.read = corta
        return resposta


@pytest.mark.parametrize(("vezes", "falhas"), [(1, []), (2, ["reler lei_14133_2021.md"])])
@pytest.mark.parametrize("norma", [QUATORZE])
def test_a_resposta_cortada_tenta_de_novo_e_nunca_derruba_a_varredura(tmp_path, norma, vezes, falhas):
    raiz = pasta_com_as_federais(tmp_path)
    abre = _Corta({**paginas_do_portal(), **paginas_da_camara()}, normas_da_camara.PAGINAS[norma][0], vezes)
    rel = na.varrer(raiz, na.Cliente(pausa=0, abre=abre, dorme=lambda s: None), hoje="2026-12-23")
    assert [f["motivo"] for f in rel["falhas"] if "reler" in f["motivo"]] == falhas
    assert ("lei", 14133) in {(x["tipo"], x["numero"]) for x in rel["lidas_no_portal"]} or falhas
    assert {(x["tipo"], x["numero"]) for x in rel["lidas_no_portal"]} >= {("decreto", 10), ("lei", 10520), ("decreto", 10818)}
