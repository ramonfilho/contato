"""A atualização das fontes dentro da leitura da noite (contato/atualizacao_da_noite.py, itens 0.1.7 e 0.1.11, 22/12/2026).

Entrada: um S3, um banco, um portal da legislação, um diário do TCE-MG e um CSV do TCU, todos de mentira, e uma semente pequena num
diretório temporário. O que acontece: os testes conferem a primeira noite (semente, varredura, gravação das normas e das decisões e o
estado no S3), a segunda noite (nada de novo, nada regravado), o botão, a falha de gravação (o estado volta ao que era) e a chave da
classificação. Nenhum teste abre a internet nem a AWS."""
from __future__ import annotations

import datetime as dt
import io
import json
import tarfile
import urllib.error

import pytest

from contato import atualizacao_da_noite as an
from contato import classificador_das_decisoes as cl
from contato import decisoes_atualizacao as da
from contato import decisoes_no_banco as dnb
from contato import normas_atualizacao as na
from contato import normas_por_artigo
from tests.test_decisoes_atualizacao import AMOSTRA, DiarioFalso
from tests.test_decisoes_tcu import AMOSTRA as CSV_TCU
from tests.test_normas_atualizacao import cliente, paginas_do_portal, portfolio
from tests.test_recusas_no_banco import BancoDasMarcas

HOJE = dt.date(2026, 12, 22)
BALDE = "carga-mapa-111122223333"
AMBIENTE = {an.CHAVE_BALDE: BALDE, an.CHAVE_CLASSIFICACAO: "regra"}


class S3Falso:
    def __init__(self):
        self.objetos: dict[tuple[str, str], bytes] = {}
        self.pedidos: list[tuple[str, str]] = []

    def get_object(self, Bucket, Key):
        self.pedidos.append(("get", Key))
        if (Bucket, Key) not in self.objetos:
            erro = Exception("NoSuchKey")
            erro.response = {"Error": {"Code": "NoSuchKey"}}
            raise erro
        return {"Body": io.BytesIO(self.objetos[(Bucket, Key)])}

    def put_object(self, Bucket, Key, Body):
        self.pedidos.append(("put", Key))
        self.objetos[(Bucket, Key)] = Body

    def nomes(self) -> list[str]:
        with tarfile.open(fileobj=io.BytesIO(self.objetos[(BALDE, an.OBJETO_DO_ESTADO)]), mode="r:gz") as pacote:
            return pacote.getnames()


class Banco:
    """A função do banco do piloto de mentira: confere as linhas como a de verdade e guarda o que recebeu."""

    def __init__(self, falha_em: str | None = None):
        self.decisoes: list[dict] = []
        self.normas: list[list[dict]] = []
        self.releituras: list[dict] = []
        self.pedidos: list[str] = []
        self.falha_em = falha_em
        self.marcas = BancoDasMarcas()

    def __call__(self, op, argumentos):
        if op.startswith("recusas_do_portal."):
            return self.marcas(op, argumentos)
        self.pedidos.append(op)
        if op == self.falha_em:
            raise RuntimeError(f"{op} falhou")
        if op == "decisoes.chaves":
            assert argumentos == {}
            return {"decisoes": [{c: x[c] for c in ("tribunal", "numero", "chave", "data", "decisao", "resultado")} for x in self.decisoes]}
        if op == "decisoes.gravar":
            assert 1 <= len(argumentos["linhas"]) <= 200
            linhas = [dnb.conferir_linha(x, f"linha {i}") for i, x in enumerate(argumentos["linhas"], 1)]
            self.decisoes += linhas
            return {"linhas": len(linhas), "novas": len(linhas), "mudadas": 0, "iguais": 0}
        if op == "normas.gravar":
            assert 1 <= len(argumentos["linhas"]) <= 200
            linhas = [normas_por_artigo.conferir_linha(x, f"linha {i}") for i, x in enumerate(argumentos["linhas"], 1)]
            self.normas.append(linhas)
            return {"linhas": len(linhas), "novas": len(linhas), "mudadas": 0, "iguais": 0}
        if op == "normas.releitura":
            assert set(argumentos) == {"dia", "relidas", "citadas"}
            assert len(argumentos["relidas"]) <= 500 and len(argumentos["citadas"]) <= 500
            self.releituras.append(argumentos)
            return {"relidas": len(argumentos["relidas"]), "conferidas": len(argumentos["relidas"]), "fora_do_catalogo": [],
                    "citadas": len(argumentos["citadas"]), "citadas_novas": 0, "citadas_mudadas": 0}
        raise AssertionError(op)


class CsvFalso:
    def __init__(self):
        self.pedidos = []

    def __call__(self, req, timeout=0):
        self.pedidos.append(req.get_header("If-none-match"))
        if req.get_header("If-none-match") == '"v1"':
            raise urllib.error.HTTPError(req.full_url, 304, "Not Modified", {}, io.BytesIO(b""))
        return _Csv()


class _Csv:
    def __init__(self):
        self.headers = {"ETag": '"v1"', "Last-Modified": "Fri, 18 Dec 2026 18:13:58 GMT"}

    def read(self):
        return ("\ufeff" + CSV_TCU).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def semente(tmp_path, monkeypatch):
    """A semente pequena: o portfólio de teste do item 0.1.7 e as leituras vazias das decisões."""
    decretos = portfolio(tmp_path / "semente_decretos")
    decisoes = tmp_path / "semente_decisoes"
    (decisoes / an.PASTA_DO_DIARIO).mkdir(parents=True)
    (decisoes / an.LEITURAS_DO_TCE_MG).write_text("", encoding="utf-8")
    (decisoes / an.LEITURAS_DO_TCU).write_text("", encoding="utf-8")
    monkeypatch.setattr(an, "SEMENTE_DOS_DECRETOS", decretos)
    monkeypatch.setattr(an, "SEMENTE_DAS_DECISOES", decisoes)

    def textos(cliente_do_diario, edicoes, pasta, limite_s=0, recusas=None):
        (pasta / "txt").mkdir(parents=True, exist_ok=True)
        (pasta / "pdf").mkdir(parents=True, exist_ok=True)
        (pasta / "pdf" / "28010.pdf").write_bytes(b"%PDF")
        (pasta / "txt" / "28010.txt").write_text(AMOSTRA, encoding="utf-8")
        return {"baixadas": 1, "bloqueio": None}

    monkeypatch.setattr(da, "textos_das_edicoes", textos)
    return tmp_path


def diario() -> DiarioFalso:
    return DiarioFalso({"Denúncia": [{"secao": "Coordenadoria de Registro", "edicao": 28010, "data": "21/12/2026"}]})


def noite(banco, s3, hoje=HOJE, ambiente=AMBIENTE, csv=None, **kw) -> dict:
    return an.rodar(banco, ambiente, hoje=hoje, s3=s3, cliente_dos_decretos=cliente(paginas_do_portal()), cliente_do_diario=diario(),
                    abre_csv=csv or CsvFalso(), **kw)


def test_primeira_noite_nasce_da_semente_varre_grava_e_sobe_o_estado(semente):
    banco, s3 = Banco(), S3Falso()
    r = noite(banco, s3)
    assert r["estado"] == "da semente (primeira noite)" and r["situacao"] == "rodou"
    d = r["decretos"]
    assert d["rodou"] and d["motivo"] == "nunca varrida" and d["relidos"] == 1 and [b["norma"] for b in d["baixados"]] == ["decreto 11/2026"]
    # só a norma cujos artigos mudaram vai ao banco: o 10/2026 mudou só nas Observações, e os artigos dele são os mesmos
    assert d["gravacao"]["lotes"] == 1 and {(x["norma"], x["numero"]) for x in banco.normas[0]} == {("decreto", 11)}
    dec = r["decisoes"]
    assert dec["guardadas"] == 0 and dec["tce_mg"]["novas"] >= 1 and dec["tcu"]["novas"] == 2
    assert dec["classificacao"]["modo"] == "regra" and dec["classificacao"]["chamadas"] == 0
    assert dec["gravacao"]["linhas"] == len(banco.decisoes) == dec["tce_mg"]["novas"] + 2
    tcu = [x for x in banco.decisoes if x["tribunal"] == "TCU"]
    assert all(x["grupo"] == "a_ler" and x["resultado"].startswith(cl.AGUARDANDO) for x in tcu)   # sem leitura e sem modelo: aguardando
    nomes = s3.nomes()
    assert "decretos/decretos_contagem/varredura.json" in nomes and "decretos/decretos_contagem/decreto_11_2026.md" in nomes
    assert "decisoes/tcu_estado.json" in nomes and "decisoes/lido_ate.json" in nomes and "decisoes/tce_mg/processos_com_ementa.json" in nomes
    assert not any("/pdf/" in n or "/txt/" in n for n in nomes)   # os PDFs e textos do diário não sobem
    assert r["aviso"] == []


def test_segunda_noite_nao_regrava_nada_e_o_botao_varre_de_novo(semente):
    banco, s3 = Banco(), S3Falso()
    noite(banco, s3)
    gravadas, lotes_de_normas = len(banco.decisoes), len(banco.normas)
    csv = CsvFalso()
    r = noite(banco, s3, hoje=HOJE + dt.timedelta(days=1), csv=csv)
    assert r["estado"] == "do S3" and r["decretos"] == {"rodou": False, "motivo": "1 dias desde a última varredura (2026-12-22)", "aviso": []}
    assert r["decisoes"]["tce_mg"]["novas"] == 0 and r["decisoes"]["tcu"] == {"csv": "sem mudança desde a última cópia"}
    assert csv.pedidos == ['"v1"'] and len(banco.decisoes) == gravadas and r["decisoes"]["gravacao"] is None
    botao = noite(banco, s3, hoje=HOJE + dt.timedelta(days=2), ambiente={**AMBIENTE, an.CHAVE_DECRETOS_AGORA: "1"})
    assert botao["decretos"]["rodou"] and botao["decretos"]["motivo"] == "o botão pediu" and botao["decretos"]["gravacao"] is None
    assert len(banco.normas) == lotes_de_normas
    trinta = noite(banco, s3, hoje=HOJE + dt.timedelta(days=32))
    assert trinta["decretos"]["rodou"] and trinta["decretos"]["motivo"].startswith("30 dias")


def test_falha_na_gravacao_das_decisoes_volta_o_estado_e_avisa(semente):
    banco, s3 = Banco(falha_em="decisoes.gravar"), S3Falso()
    r = noite(banco, s3)
    assert r["decisoes"]["rodou"] is False and any(a.startswith("atualização das decisões falhou") for a in r["aviso"])
    nomes = s3.nomes()
    assert "decisoes/lido_ate.json" not in nomes and "decisoes/tcu_estado.json" not in nomes   # a próxima noite relê tudo
    assert "decretos/decretos_contagem/varredura.json" in nomes   # a parte dos decretos gravou e fica


class DiarioQueRecusa:
    """O diário do TCE-MG que recusa já no primeiro pedido, como recusou a nuvem dos Estados Unidos em 22/12/2026."""

    def busca(self, termo, inicio, fim):
        raise an.doc.Bloqueio("HTTP 403 em https://doc.tce.mg.gov.br/")
        yield  # pragma: no cover - gerador, como o de verdade


def _csv_que_cai(req, timeout=0):
    raise OSError("rede caiu")


def test_recusa_do_diario_so_sai_do_alarme_com_a_chave_e_as_outras_falhas_continuam(semente):
    def com(ambiente, csv=None):
        s3 = S3Falso()
        r = an.rodar(Banco(), ambiente, hoje=HOJE, s3=s3, cliente_dos_decretos=cliente(paginas_do_portal()),
                     cliente_do_diario=DiarioQueRecusa(), abre_csv=csv or CsvFalso())
        return r, s3
    r, _ = com(AMBIENTE)
    assert r["aviso"] == ["diário do TCE-MG parou: HTTP 403 em https://doc.tce.mg.gov.br/"] and r["nota"] == []
    r, s3 = com({**AMBIENTE, an.CHAVE_DIARIO_SEM_ALARME: "1"})
    assert r["aviso"] == []
    assert r["nota"] == [f"diário do TCE-MG recusou: HTTP 403 em https://doc.tce.mg.gov.br/ (sem alarme, pela chave {an.CHAVE_DIARIO_SEM_ALARME})"]
    assert r["decisoes"]["tcu"]["novas"] == 2 and r["decisoes"]["tce_mg"]["bloqueio"].startswith("HTTP 403")
    assert "decisoes/lido_ate.json" not in s3.nomes()   # o dia não anda: a noite seguinte relê a mesma janela
    r, _ = com({**AMBIENTE, an.CHAVE_DIARIO_SEM_ALARME: "1"}, csv=_csv_que_cai)
    assert [a.split(":")[0] for a in r["aviso"]] == ["informativo do TCU falhou"] and len(r["nota"]) == 1



def test_recusa_do_diario_pede_os_outros_enderecos_e_poe_o_codigo_na_nota_sem_aviso(semente):
    chamadas = []

    def sonda():
        chamadas.append(1)
        return [{"nome": "etce", "url": "https://etce.tce.mg.gov.br/", "codigo": 200, "bytes": 3230, "titulo": "e-TCE", "borda_f5": False,
                 "erro": ""},
                {"nome": "www", "url": "https://www.tce.mg.gov.br/", "codigo": 403, "bytes": 0, "titulo": "", "borda_f5": True, "erro": ""},
                {"nome": "tcjuris", "url": "https://tcjuris.tce.mg.gov.br/", "codigo": 0, "bytes": 0, "titulo": "", "borda_f5": False,
                 "erro": "URLError: tempo"}]

    def com(diario_, sonda_):
        return an.rodar(Banco(), {**AMBIENTE, an.CHAVE_DIARIO_SEM_ALARME: "1"}, hoje=HOJE, s3=S3Falso(),
                        cliente_dos_decretos=cliente(paginas_do_portal()), cliente_do_diario=diario_, abre_csv=CsvFalso(),
                        sonda_dos_enderecos=sonda_)
    r = com(DiarioQueRecusa(), sonda)
    assert r["aviso"] == [] and len(chamadas) == 1
    assert r["nota"][1] == ("outros endereços do TCE-MG pela nuvem: etce HTTP 200 (3230 bytes), www HTTP 403 (0 bytes, borda F5), "
                            "tcjuris sem resposta (URLError: tempo)")
    assert [e["codigo"] for e in r["decisoes"]["tce_mg"]["outros_enderecos"]] == [200, 403, 0]
    # o diário que aceita não chama a sonda
    r = com(diario(), sonda)
    assert len(chamadas) == 1 and "outros_enderecos" not in r["decisoes"]["tce_mg"] and r["nota"] == []

    def sonda_que_cai():
        raise RuntimeError("quebrou")
    r = com(DiarioQueRecusa(), sonda_que_cai)   # a sonda que cai vira um item com o erro, e nada vai ao aviso
    assert r["aviso"] == [] and r["nota"][1] == "outros endereços do TCE-MG pela nuvem: sonda sem resposta (RuntimeError: quebrou)"


def test_a_nuvem_passa_a_sonda_de_verdade():
    import inspect
    assert "sonda_dos_enderecos=doc.sonda_enderecos" in inspect.getsource(an.rodar_na_nuvem)

def test_falha_na_gravacao_das_normas_volta_os_decretos(semente):
    banco, s3 = Banco(falha_em="normas.gravar"), S3Falso()
    r = noite(banco, s3)
    assert r["decretos"]["rodou"] is False and any(a.startswith("atualização dos decretos falhou") for a in r["aviso"])
    assert "decretos/decretos_contagem/varredura.json" not in s3.nomes() and r["decisoes"]["gravacao"]["linhas"] > 0


def test_sem_balde_sem_tempo_ou_sem_estado_nada_roda(semente):
    banco = Banco()
    assert an.rodar(banco, {}, hoje=HOJE, s3=S3Falso())["situacao"] == "sem_balde"
    assert an.rodar(banco, AMBIENTE, hoje=HOJE, s3=S3Falso(), tempo_s=10)["situacao"] == "sem_tempo"

    class S3Negado(S3Falso):
        def get_object(self, Bucket, Key):
            erro = Exception("AccessDenied")
            erro.response = {"Error": {"Code": "AccessDenied"}}
            raise erro

    negado = S3Negado()
    r = an.rodar(banco, AMBIENTE, hoje=HOJE, s3=negado)
    assert r["situacao"] == "sem_estado" and r["aviso"] and negado.objetos == {} and banco.pedidos == []


def test_modelo_ligado_le_a_chave_uma_vez_e_classifica_as_novas(semente):
    banco, s3 = Banco(), S3Falso()
    chamadas = []

    class Ssm:
        def get_parameter(self, Name, WithDecryption):
            chamadas.append((Name, WithDecryption))
            return {"Parameter": {"Value": "chave-de-teste"}}

    def abre_modelo(requisicao, timeout=None):
        corpo = {"content": [{"type": "text", "text": json.dumps({"grupo": "sem_causa_escrita", "causa_id": "", "trecho": ""})}],
                 "usage": {"input_tokens": 10, "output_tokens": 5}}
        return _Corpo(json.dumps(corpo).encode())

    r = noite(banco, s3, ambiente={**AMBIENTE, an.CHAVE_CLASSIFICACAO: "regra_e_par"}, ssm=Ssm(), abre_modelo=abre_modelo)
    assert chamadas == [(cl.PARAMETRO_DA_CHAVE, True)] and r["decisoes"]["classificacao"]["chamadas"] >= 4
    assert r["decisoes"]["classificacao"]["chamadas"] == 2 * r["decisoes"]["classificacao"]["lidas_pelo_par"]
    assert all(x["grupo"] == "sem_causa_escrita" for x in banco.decisoes if x["tribunal"] == "TCU")


class _Corpo(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_lotes_por_artigo_nunca_partem_um_artigo():
    registros = [{"norma": "lei", "numero": 1, "ano": 2021, "artigo": str(i // 2)} for i in range(10)]
    lotes = an.lotes_por_artigo(registros, tamanho=3)
    assert [len(x) for x in lotes] == [2, 2, 2, 2, 2] and [r for lote in lotes for r in lote] == registros
    with pytest.raises(ValueError):
        an.lotes_por_artigo([{"norma": "lei", "numero": 1, "ano": 2021, "artigo": "1"}] * 4, tamanho=3)


def test_a_semente_de_verdade_tem_a_base_dos_decretos_e_as_leituras():
    base = an.SEMENTE_DOS_DECRETOS
    assert (base / "modelos_contagem" / "lei" / "l14133.htm").exists()
    decretos = sorted(p.name for p in (base / na.PASTA_DOS_DECRETOS).glob("decreto_*"))
    assert len(decretos) == 58 and all(n.endswith(".md") for n in decretos)   # todos em texto, e por isso todos relidos (Decisão 105)
    assert (base / na.PASTA_DOS_DECRETOS / na.ARQUIVO_DOS_REGISTROS).exists()
    assert not (base / na.PASTA_DOS_DECRETOS / na.ARQUIVO_DA_ULTIMA_VARREDURA).exists()   # a primeira noite varre
    assert len((an.SEMENTE_DAS_DECISOES / an.LEITURAS_DO_TCE_MG).read_text(encoding="utf-8").splitlines()) == 365
    assert json.loads((an.SEMENTE_DAS_DECISOES / an.PASTA_DO_DIARIO / da.ARQUIVO_DOS_PROCESSOS).read_text(encoding="utf-8"))


def test_o_corte_da_semente_bate_com_o_arquivo_guardado():
    from contato import normas_corte
    registros, _ = normas_corte.cortar_a_pasta(an.SEMENTE_DOS_DECRETOS)
    arquivo = an.SEMENTE_DOS_DECRETOS / na.PASTA_DOS_DECRETOS / na.ARQUIVO_DOS_REGISTROS
    antigos = [json.loads(x) for x in arquivo.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert na.diferenca_dos_registros(antigos, registros) == {"novos": 0, "mudados": 0, "saidos": 0, "normas_tocadas": []}
