"""A entrega do edital de outro órgão ao redator (contato/entrega_do_edital_de_fora.py), sem rede: a busca, o juiz e o portal são falsos."""
from __future__ import annotations

import io
import json
import re
import tempfile
import urllib.error
import zipfile
from pathlib import Path

import pytest

from contato import entrega_do_edital_de_fora as entrega
from contato import juiz_da_base_de_leitura as juiz
from contato import nuvem
from tests.pdf_apoio import pdf_de_teste

TEXTO = "O prazo de entrega da proposta para a compra de material de limpeza é de cinco dias com o aviso da prefeitura. "
OBJETO = "Aquisição de material de limpeza"


def pdf(texto: str) -> bytes:
    with tempfile.TemporaryDirectory() as pasta:
        caminho = Path(pasta) / "a.pdf"
        pdf_de_teste(texto, caminho)
        return caminho.read_bytes()


def compra(n: int, **troca) -> dict:
    return {"chave_compra": f"18457226000181-1-{n:06d}/2026", "cnpj": "18457226000181", "ano": 2026, "sequencial": n, "objeto": f"material {n}",
            "orgao": "Prefeitura", "municipio": "Betim", "uf": "MG", "semelhanca": 0.5, "forma": "pregao_eletronico", **troca}


class Portal:
    """A lista de arquivos e os arquivos de uma compra. Anota os endereços pedidos."""

    def __init__(self, lista, corpo: bytes = b"", codigo: int = 200, codigo_da_lista: int = 200, grande: bool = False):
        self.lista, self.corpo, self.codigo, self.codigo_da_lista, self.grande, self.pedidos = lista, corpo, codigo, codigo_da_lista, grande, []

    def __call__(self, url, maximo):
        self.pedidos.append(url)
        if url.endswith("/arquivos"):
            return self.codigo_da_lista, json.dumps(self.lista).encode(), False
        return self.codigo, self.corpo, self.grande


def arquivo(n: int, tipo: int = 2, titulo: str = "Edital.pdf", ativo: bool = True) -> dict:
    return {"sequencialDocumento": n, "tipoDocumentoId": tipo, "titulo": titulo, "tipoDocumentoNome": "Edital", "statusAtivo": ativo}


def escolhe(numero):
    def julgar(objeto, candidatas):
        julgar.viu = candidatas
        c = candidatas[numero - 1] if numero else None
        return {"numero": numero, "escolha": c and c["chave_compra"], "custo_usd": 0.0004, "resposta": "motivo"}
    return julgar


def pedir(compras=None, numero=1, portal=None, **mais):
    esperas = []
    r = entrega.entregar(OBJETO, buscar=lambda objeto: compras if compras is not None else [compra(1), compra(2)], julgar=mais.pop("julgar", escolhe(numero)),
                         baixar=portal or Portal([arquivo(1)], pdf(TEXTO)), dormir=esperas.append, **{"regra": None, **mais})
    r["esperas"] = esperas
    return r


def test_entrega_o_texto_do_edital_da_compra_escolhida_com_a_pausa_do_robo():
    portal = Portal([arquivo(1)], pdf(TEXTO))
    r = pedir(numero=2, portal=portal)
    assert r["situacao"] == "entregue" and "material de limpeza" in r["texto"]
    assert r["compra"]["sequencial"] == 2 and r["documento"]["sequencial"] == 1 and r["custo_do_modelo_usd"] == 0.0004
    assert [u.split("/compras/")[1] for u in portal.pedidos] == ["2026/2/arquivos", "2026/2/arquivos/1"]
    assert len(r["esperas"]) == 1 and 2.5 < r["esperas"][0] <= 3   # 3 s entre os dois pedidos ao portal
    assert set(r["tempos_ms"]) == {"busca", "juiz", "lista_de_arquivos", "arquivo", "espera_entre_pedidos", "texto", "total"}
    assert "prova" not in r


def test_nenhum_nao_vai_ao_portal_e_nao_traz_texto():
    portal = Portal([arquivo(1)])
    r = pedir(numero=None, portal=portal)
    assert (r["situacao"], r["texto"], r["compra"], portal.pedidos) == ("nenhum", None, None, [])
    vazio = pedir(compras=[], julgar=None)   # sem candidata o juiz nem é chamado
    assert vazio["situacao"] == "nenhum" and vazio["juiz"] is None


def test_o_juiz_le_so_as_10_primeiras_de_fora_da_cidade_e_o_modo_de_prova_as_devolve():
    julgar = escolhe(10)
    compras = [compra(0, municipio="Contagem"), *[compra(n) for n in range(1, 15)]]
    r = pedir(compras=compras, julgar=julgar, prova=True)
    assert [c["numero"] for c in julgar.viu] == list(range(1, 11)) and julgar.viu[0]["objeto"] == "material 1"
    assert [c["sequencial"] for c in r["prova"]["primeiras"]] == list(range(1, 11)) and r["prova"]["achadas_pela_busca"] == 15
    assert r["compra"]["sequencial"] == 10


def test_a_falha_do_juiz_ou_da_busca_nunca_entrega_texto():
    def quebra(*_):
        raise juiz.ErroDoJuiz("HTTP 529")
    r = pedir(julgar=quebra)
    assert (r["situacao"], r["texto"]) == ("juiz_falhou", None)

    def sem_busca(objeto):
        raise entrega.BuscaFalhou("passou de 8000 ms")
    r = entrega.entregar(OBJETO, buscar=sem_busca, regra=None)
    assert (r["situacao"], r["texto"], r["motivo"]) == ("busca_falhou", None, "passou de 8000 ms")


def test_a_regra_da_forma_e_um_parametro_so():
    compras = [compra(1, forma="dispensa"), compra(2, forma=None), compra(3, forma="pregao_eletronico_registro_de_precos"), compra(4)]
    regra = {"pregao_eletronico": ["pregao_eletronico", "pregao_eletronico_registro_de_precos"]}
    r = pedir(compras=compras, forma="pregao_eletronico", regra=regra, prova=True)
    assert [c["sequencial"] for c in r["prova"]["primeiras"]] == [3, 4] and r["regra_da_forma"] == {"decidida": True, "aplicada": True, "tiradas": 2}
    for forma, em_vigor in ((None, regra), ("pregao_eletronico", None)):   # sem a forma do pedido, ou sem a regra decidida, nada sai
        r = pedir(compras=compras, forma=forma, regra=em_vigor, prova=True)
        assert len(r["prova"]["primeiras"]) == 4 and r["regra_da_forma"]["aplicada"] is False
    with pytest.raises(entrega.EntradaInvalida, match="nao diz o que serve"):
        pedir(compras=compras, forma="dispensa", regra=regra)


def test_o_arquivo_da_regra_abre_e_nome_errado_para_na_leitura(tmp_path):
    entrega.ler_regra()   # o arquivo que vai no pacote segue o formato, decidido ou não
    ruim = tmp_path / "r.json"
    ruim.write_text(json.dumps({"serve": {"pregao": ["dispensa"]}}))
    with pytest.raises(ValueError, match="pregao"):
        entrega.ler_regra(ruim)
    assert entrega.forma_da_compra(6, 1) == "pregao_eletronico_registro_de_precos" and entrega.forma_da_compra(8, 0) == "dispensa"
    assert entrega.forma_da_compra(None, 1) is None


@pytest.mark.parametrize("lista, numero", [
    ([arquivo(1), arquivo(3, titulo="Edital retificado"), arquivo(4, tipo=4)], 3),
    ([arquivo(1, titulo="ETP.pdf"), arquivo(2, titulo="Edital"), arquivo(3, titulo="Mapa.pdf")], 2),
    ([arquivo(1, titulo="PE 071/2026"), arquivo(2, ativo=False)], 1),
    ([arquivo(1, tipo=4), arquivo(2, tipo=1)], None)])
def test_o_edital_da_lista(lista, numero):
    achado = entrega.edital_da_lista(lista)
    assert (achado and achado["sequencialDocumento"]) == numero


def _zip(**dentro) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nome, corpo in dentro.items():
            z.writestr(nome + ".pdf", corpo)
    return b.getvalue()


@pytest.mark.parametrize("portal, situacao", [
    (Portal([arquivo(1)], _zip(edital=pdf(TEXTO))), "entregue"),
    (Portal([arquivo(1, tipo=4)]), "sem_edital"), (Portal([], codigo_da_lista=204), "sem_edital"),
    (Portal([arquivo(1)], codigo=429), "portal_recusou"), (Portal([arquivo(1)], codigo_da_lista=503), "portal_recusou"),
    (Portal([arquivo(1)], codigo=404), "portal_falhou"), (Portal([arquivo(1)], codigo_da_lista=404), "portal_falhou"),
    (Portal([arquivo(1)], grande=True), "grande_demais"),
    (Portal([arquivo(1)], b"\xd0\xcf\x11\xe0 doc antigo"), "sem_texto"), (Portal([arquivo(1)], b"%PDF-1.4 quebrado"), "sem_texto"),
    (Portal([arquivo(1)], pdf("")), "sem_texto")])
def test_cada_fim_do_portal_tem_uma_situacao_e_so_a_entrega_traz_texto(portal, situacao):
    r = pedir(portal=portal)
    assert r["situacao"] == situacao and situacao in entrega.SITUACOES and bool(r["texto"]) == (situacao == "entregue")
    assert r["compra"]["sequencial"] == 1


def test_o_portal_fora_do_ar_vira_situacao():
    def sem_rede(url, maximo):
        raise urllib.error.URLError("sem rede")
    assert pedir(portal=sem_rede)["situacao"] == "portal_falhou"


def test_a_busca_de_hoje_segue_a_interface():
    linha = {"objeto": "limpeza", "orgao": "P", "municipio": "Betim", "uf": "MG", "semelhanca": 0.4, "modalidade": 6, "registro_preco": 1,
             "baixar": {"compra": {"chave": "18457226000181-1-000007/2026", "cnpj": "18457226000181", "ano": 2026, "sequencial": 7}, "contrato": None}}
    pedidos = []

    def invocar(funcao, pedido):
        pedidos.append((funcao, pedido))
        return {"ok": True, "resultado": {"compras": [linha, {**linha, "baixar": None}, {**linha, "baixar": {"compra": None, "contrato": {}}}]}}
    achadas = entrega.busca_na_captacao(OBJETO, invocar=invocar, funcao="contato-venda-banco")
    assert pedidos == [("contato-venda-banco", {"op": "compras_parecidas.buscar", "objeto": OBJETO, "limite": 20})]
    assert len(achadas) == 1 and set(achadas[0]) == set(compra(1)) and achadas[0]["forma"] == "pregao_eletronico_registro_de_precos"

    def recusa(funcao, pedido):
        raise nuvem.NuvemErro("HTTP 429")
    for ruim in (recusa, lambda f, p: {"ok": False, "erro": "EventoInvalido: passou de 8000 ms"}):
        with pytest.raises(entrega.BuscaFalhou):
            entrega.busca_na_captacao(OBJETO, invocar=ruim, funcao="x")


@pytest.mark.parametrize("evento", [None, {"op": "outra", "objeto": OBJETO}, {"op": entrega.OP}, {"op": entrega.OP, "objeto": "ab"},
                                    {"op": entrega.OP, "objeto": OBJETO, "forma": "pregao"}, {"op": entrega.OP, "objeto": OBJETO, "prova": 1},
                                    {"op": entrega.OP, "objeto": OBJETO, "headers": {}}])
def test_o_pedido_fora_do_formato_e_recusado(evento):
    r = entrega.handler(evento)
    assert r["ok"] is False and r["erro"].startswith("EntradaInvalida")


def test_a_resposta_da_funcao_cabe_nos_6_mb_e_o_log_nao_leva_o_texto(monkeypatch, capsys):
    monkeypatch.setattr(entrega, "entregar", lambda *a: {"situacao": "entregue", "compra": compra(1), "texto": "ã" * entrega.MAXIMO_DO_TEXTO,
                                                         "custo_do_modelo_usd": 0.0, "tempos_ms": {}})
    r = entrega.handler({"op": entrega.OP, "objeto": OBJETO})
    assert len(json.dumps(r, ensure_ascii=False).encode()) < 6_000_000 and "ã" not in capsys.readouterr().err


def test_a_versao_do_pdfium_e_a_mesma_no_pacote_e_na_ci():
    raiz = Path(entrega.__file__).resolve().parents[1]
    versoes = {re.search(r"^pypdfium2==(\S+)$", (raiz / f).read_text(), re.MULTILINE)[1] for f in ("requirements.txt", "scripts/aws/requisitos_edital.txt")}
    assert len(versoes) == 1


def test_o_modo_de_prova_grava_cada_pedido_e_refaz_so_o_que_a_busca_perdeu(tmp_path):
    import importlib.util
    raiz = Path(entrega.__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("prova_da_entrega", raiz / "scripts" / "prova_da_entrega_do_edital_de_fora.py")
    prova = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prova)
    pedidos, saida = tmp_path / "p.jsonl", tmp_path / "s.jsonl"
    pedidos.write_text('{"id": 1, "objeto": "limpeza"}\n{"id": 2, "objeto": "obra", "forma": "dispensa"}\n')
    vistos, situacoes = [], iter(["entregue", "busca_falhou", "nenhum"])

    def chamada(pedido, perfil):
        vistos.append(pedido)
        return {"ok": True, "resultado": {"situacao": next(situacoes), "texto": "ç", "prova": {"primeiras": []}}}
    argumentos = ["--pedidos", str(pedidos), "--saida", str(saida)]
    for _ in range(2):
        assert prova.main(argumentos, chamada, lambda s: None) == 0
    assert [p["objeto"] for p in vistos] == ["limpeza", "obra", "obra"] and vistos[1]["forma"] == "dispensa" and vistos[0]["prova"] is True
    linhas = [json.loads(x) for x in saida.read_text().splitlines()]
    assert [(x["id"], x["resposta"]["resultado"]["situacao"]) for x in linhas] == [(1, "entregue"), (2, "nenhum")]
