"""A função roda na nuvem só com os pacotes que o zip dela leva, e estes testes também (25/12/2026).

Caso de origem: a leitura de um PDF com uma página sem texto importa a pdfminer. O Mac e a CI a têm, e o zip da função dos outros órgãos não
(scripts/aws/requisitos_edital.txt). A função caía em 49 de 775 arquivos do portal, e nenhum teste via.

Entrada: a lista de pacotes de cada zip e a lista do carga_mapa que entra nele, lidas de scripts/aws/.
O que acontece: um Python novo recusa o import de todo pacote de fora da lista, como a nuvem recusaria, e roda o caminho de verdade da função.
Saída: o que cada caminho devolveu. O import que falta aparece com o nome dele."""
from __future__ import annotations

import base64
import json
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests.test_entrega_do_edital_de_fora import TEXTO, _zip, pdf
from tests.test_referencia_ao_plano import pdf_de_paginas
from tests.test_texto_do_doc import AVISO

RAIZ = Path(__file__).resolve().parent.parent
AWS = RAIZ / "scripts" / "aws"
SO_OS_DO_ZIP = '''
import importlib.abc, importlib.metadata, re, sys
RAIZ, PACOTES, DO_CARGA_MAPA = {raiz!r}, set({pacotes!r}), set({carga_mapa!r})
sys.path.insert(0, RAIZ)
nome_dele = lambda n: re.sub(r"[-_.]+", "-", n).lower()
donos = {{topo: {{nome_dele(d) for d in de}} for topo, de in importlib.metadata.packages_distributions().items()}}
class SoOsDoZip(importlib.abc.MetaPathFinder):
    def find_spec(self, nome, caminho, alvo=None):
        partes = nome.split(".")
        # o repositório não é pacote de fora, mesmo quando o pip o instala, como na CI. Do carga_mapa só entram os módulos da lista
        falta = partes[1] not in DO_CARGA_MAPA if partes[0] == "carga_mapa" and len(partes) > 1 else partes[0] not in ("contato", "carga_mapa") and \\
            partes[0] not in sys.stdlib_module_names and partes[0] in donos and not donos[partes[0]].intersection(PACOTES)
        if falta:
            raise ModuleNotFoundError(f"No module named {{nome!r}} no zip da funcao", name=nome)
sys.meta_path.insert(0, SoOsDoZip())
'''


def _do_zip(qual: str) -> tuple[set[str], set[str]]:
    """(os pacotes, os módulos do carga_mapa) que o zip leva, com o que cada pacote pede."""
    import importlib.metadata as md
    roteiro = (AWS / "montar_pacote_lambda.sh").read_text(encoding="utf-8")
    requisitos = "requisitos_edital.txt" if qual == "edital" else "requisitos_lambda.txt"
    normal = lambda n: re.sub(r"[-_.]+", "-", n).lower()  # noqa: E731
    fila = [normal(linha.split("==")[0].strip()) for linha in (AWS / requisitos).read_text(encoding="utf-8").splitlines() if re.match(r"^[A-Za-z]", linha)]
    pacotes: set[str] = set()
    while fila:
        um = fila.pop()
        if um not in pacotes:
            pacotes.add(um)
            try:      # o pip traz junto o que o pacote pede. O extra opcional não vem
                fila += [normal(re.match(r"[\w.-]+", r)[0]) for r in md.requires(um) or [] if "extra ==" not in r]
            except md.PackageNotFoundError:
                pass
    leitores = re.findall(r'"(\w+)\.py"', re.search(r"^leitores = \((.*?)\) if instancia in \((.*?)\)", roteiro, re.MULTILINE)[1]) if qual in ("compras", "edital") else []
    return pacotes, {"permissoes", "recusa_do_portal", "rodada", *leitores}


def rodar(qual: str, codigo: str, antes: str = "", **dados: bytes) -> dict:
    pacotes, carga_mapa = _do_zip(qual)
    comeco = SO_OS_DO_ZIP.format(raiz=str(RAIZ), pacotes=sorted(pacotes), carga_mapa=sorted(carga_mapa))
    entrada = json.dumps({k: base64.b64encode(v).decode() for k, v in dados.items()})
    recebe = "import base64, json\nD = {k: base64.b64decode(v) for k, v in json.loads(sys.stdin.read()).items()}\n"
    r = subprocess.run([sys.executable, "-c", comeco + recebe + antes + textwrap.dedent(codigo)], input=entrada, capture_output=True, text=True, timeout=120, cwd=RAIZ)
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout.splitlines()[-1])


BRANCO = pdf_de_paginas("texto", "vazia", "imagem", *["texto"] * 9)      # a folha em branco no meio, como os órgãos publicam, e uma página escaneada


ENTREGA = '''
import os
from contato import entrega_do_edital_de_fora as e, juiz_da_base_de_leitura as juiz
CHAVE = "18457226000181-1-000001/2026"
def le(corpo, documento="edital", tipo=2):
    lista = json.dumps([{"statusAtivo": True, "tipoDocumentoId": tipo, "tipoDocumentoNome": "x", "sequencialDocumento": 1, "titulo": "Arquivo", "url": "x"}]).encode()
    r = e.texto(CHAVE, documento, baixar=lambda url, maximo: (200, lista if url.endswith("/arquivos") else corpo, False), dormir=lambda s: None)
    return [r["situacao"], len(r["texto"] or "") > 50]
'''


def test_a_funcao_dos_outros_orgaos_le_todo_formato_so_com_o_zip_dela():
    r = rodar("edital", '''
    from contato import referencia_ao_plano as regra
    lido = regra.texto_do_arquivo(D["branco"], pdf=e.texto_pelo_pdfium)
    print(json.dumps({"paginas": len(regra.paginas_do_texto(lido.texto)), "sem_texto": len(lido.paginas_sem_texto),
                      **{nome: le(corpo) for nome, corpo in D.items()}, "termo": le(D["branco"], "termo_de_referencia", 4), "de_dentro": le(D["branco"], "estudo_tecnico")[0]}))
    ''', ENTREGA, pdf=pdf(TEXTO), branco=BRANCO, zip=_zip(edital=BRANCO), word=AVISO, vazio=pdf(""), rar=b"Rar!\x1a\x07\x00lixo", quebrado=b"%PDF-1.4 lixo")
    assert (r["paginas"], r["sem_texto"]) == (12, 2)                # sem a pdfminer, as duas páginas sem texto contam como escaneadas
    assert r["pdf"] == r["branco"] == r["zip"] == r["termo"] == ["entregue", True]
    assert [r[k][0] for k in ("vazio", "rar", "quebrado")] == ["sem_texto"] * 3 and r["word"][0] in ("entregue", "sem_documento") and r["de_dentro"] == "sem_documento"


def test_a_funcao_dos_outros_orgaos_prepara_as_tres_e_busca_so_com_o_zip_dela():
    """A fila inteira, com a página em branco na primeira compra: antes ela caía ali, e as outras duas nunca eram preparadas."""
    r = rodar("edital", '''
    import datetime as dt, io
    from contato import deposito_de_um_dia, documentos_da_compra_leitor, indice_de_fora, compra_parecida_na_captacao
    class S3:
        d = {}
        class Falta(Exception): response = {"Error": {"Code": "NoSuchKey"}}
        def put_object(self, Key, Body, **k): self.d[Key] = Body
        def get_object(self, Key, **k):
            if Key not in self.d: raise self.Falta()
            return {"Body": io.BytesIO(self.d[Key]), "LastModified": dt.datetime.now(dt.UTC)}
        head_object = get_object
        def delete_object(self, Key, **k): self.d.pop(Key, None)
    lista = json.dumps([{"statusAtivo": True, "tipoDocumentoId": 2, "sequencialDocumento": 1, "titulo": "Edital"}]).encode()
    chaves = [f"18457226000181-1-{n:06d}/2026" for n in (1, 2, 3)]
    feitas = e.adiantar(chaves, "edital", deposito=deposito_de_um_dia.Deposito("b", S3()), dormir=lambda s: None,
                        baixar=lambda url, maximo: (200, lista if url.endswith("/arquivos") else D["branco"] if "/2026/1/" in url else D["pdf"], False))
    compra = {"chave": chaves[0], "objeto": "material de limpeza", "orgao": "P", "municipio": "Betim", "uf": "MG", "forma": None, "grupo": "minas", "semelhanca": 0.5}
    def chamada(chave, corpo):
        texto = "EDITAL: limpeza" if corpo["system"] == juiz.SISTEMA_DOS_NOMES else "IGUAIS: 1"
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": texto}], "usage": {}}
    s = e.sugerir("material de limpeza", buscar=lambda objeto, registro: [compra], nomear=lambda o: juiz.nomes_por_maioria(o, "x", chamada),
                  julgar=lambda o, n: juiz.julgar_todas_as_iguais(o, n, "x", chamada))
    print(json.dumps({"feitas": list(feitas["feitas"].values()), "situacao": s["situacao"], "radical": indice_de_fora.separador.formas_por_radical("limpeza") != {}}))
    ''', ENTREGA, pdf=pdf(TEXTO), branco=BRANCO)
    assert r == {"feitas": ["entregue"] * 3, "situacao": "encontradas", "radical": True}


def test_a_tela_monta_os_cartoes_de_fora_so_com_o_zip_dela():
    r = rodar("tela", '''
    from contato import juiz_da_base_de_leitura, tela_compras_parecidas as pagina, tela_do_piloto, tela_visual, vetor_de_sentido  # noqa: F401
    compra = {"chave": "18457226000181-1-000001/2026", "objeto": "café", "orgao": "P", "municipio": "Betim", "uf": "MG", "forma": "dispensa", "relacao": "igual"}
    achadas = pagina.buscar_de_fora("café", "f", "edital", "dispensa", lambda f, pedido, leitura_s: {"ok": True, "resultado": {"situacao": "encontradas", "compras": [compra], "reserva": [compra]}})
    print(json.dumps({"cartoes": pagina._cartoes(achadas, "edital", "outro_orgao", None).count("<li ")}))
    ''')
    assert r == {"cartoes": 2}


def test_a_funcao_do_banco_e_o_leitor_continuam_com_a_pdfminer():
    """A leitura comum é a mesma. Onde a pdfminer vai no pacote, é ela que separa a folha em branco da página escaneada."""
    r = rodar("compras", '''
    from contato import referencia_ao_plano as regra
    lido = regra.texto_do_arquivo(D["branco"])
    print(json.dumps({"situacao": lido.situacao, "sem_texto": len(lido.paginas_sem_texto), "tem": len(lido.texto) > 50}))
    ''', branco=BRANCO)
    assert r == {"situacao": None, "sem_texto": 1, "tem": True}


def test_o_pacote_de_fora_da_lista_e_recusado():
    """O próprio teste: o que o zip não leva não abre, e o que ele leva abre."""
    with pytest.raises(AssertionError, match="No module named 'pdfminer'"):
        rodar("edital", "import pdfminer")
    assert rodar("compras", "import pdfminer\nprint('{}')") == {} and rodar("edital", "import pypdfium2, numpy, snowballstemmer\nprint('{}')") == {}


@pytest.mark.parametrize("arquivo", ["contato/assuntos_do_documento.json", "contato/partes_corrigidas_a_mao.json", "contato/compras_que_pararam.toml"])
def test_o_montador_para_quando_falta_um_arquivo_da_separacao_dos_documentos(arquivo):
    """O lote 21 pôs os dois na lista do montador, e a junção dos pacotes das filas os tirou sem nenhum teste reprovar (26/12/2026)."""
    lista = (AWS / "montar_pacote_lambda.sh").read_text(encoding="utf-8").split("obrigatorios = [")[1].split('if instancia == "tela"')[0]
    assert f'"{arquivo}",' in lista and (RAIZ / arquivo).is_file()
