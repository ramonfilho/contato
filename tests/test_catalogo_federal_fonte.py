"""O download e a conversão do catálogo federal (19/12/2026), sem rede e sem os arquivos grandes.

Os dados são trechos inventados no formato dos dados abertos do Compras.gov.br (separador ponto e vírgula, colunas camelCase, status True e
False). A rede é trocada por um abridor de endereço de mentira que devolve os mesmos bytes, o mesmo cabeçalho e, quando o teste pede, um
download cortado ou um arquivo que muda no meio. A prova contra os 347.425 materiais e os 3.114 serviços reais foi feita à parte, e o
resultado está na descrição da PR."""
from __future__ import annotations

import datetime as dt
import io
import itertools

import pytest

from contato import catalogo_federal as carga
from contato import catalogo_federal_fonte as fonte

CABECALHO_MAT = ('"codigoGrupo";"nomeGrupo";"codigoClasse";"nomeClasse";"codigoPdm";"nomePdm";"codigoItem";"descricaoItem";"codigoNcm";'
                 '"aplicaMargemPreferencia";"dataHoraAtualizacao";"statusItem"\n')
MATERIAIS = (
    CABECALHO_MAT +
    '"59";"COMPONENTES ELÉTRICOS";"5905";"RESISTORES";"1";"RESISTOR CARBONO";"393604";"RESISTOR CARBONO, 56 KOHM ";"";"";"2021-10-16 09:43:08";"True"\n'
    '"75";"MATERIAL DE EXPEDIENTE";"7530";"PAPEL";"2";"PAPEL A4";"226606";"""PAPEL A4"", ALCALINO; 210 MM";"";"";"2021-10-16 09:43:08";"False"\n'
)
CABECALHO_SER = ('"codigoGrupo";"nomeGrupo";"codigoClasse";"nomeClasse";"codigoServico";"nomeServico";"statusServico"\n')
SERVICOS = (
    CABECALHO_SER +
    '"13";"SERVICOS DE LIMPEZA";"1301";"LIMPEZA PREDIAL";"23329";"LIMPEZA E CONSERVACAO";"True"\n'
    '"111";"SERVIÇOS  DE SOFTWARE";"";"";"22365";"SERVICOS DE TELECOMUNICACOES";"False"\n'
)


def converte(texto: str, tipo: str) -> tuple[str, fonte.Conversao]:
    saida = io.StringIO(newline="")
    resultado = fonte.converter(io.StringIO(texto, newline=""), saida, tipo)
    return saida.getvalue(), resultado


def test_material_troca_colunas_junta_codigo_e_nome_e_traduz_o_status():
    saida, r = converte(MATERIAIS, "material")
    assert saida == (
        "codigo,descricao,grupo,classe,pdm,status\r\n"
        "393604,\"RESISTOR CARBONO, 56 KOHM \",59 COMPONENTES ELÉTRICOS,5905 RESISTORES,1 RESISTOR CARBONO,ativo\r\n"
        '226606,"""PAPEL A4"", ALCALINO; 210 MM",75 MATERIAL DE EXPEDIENTE,7530 PAPEL,2 PAPEL A4,inativo\r\n'
    )
    assert (r.linhas, r.ativos, r.inativos) == (2, 1, 1)


def test_servico_sem_classe_sai_com_a_classe_vazia():
    saida, r = converte(SERVICOS, "servico")
    assert saida == (
        "codigo,descricao,grupo,classe,status\r\n"
        "23329,LIMPEZA E CONSERVACAO,13 SERVICOS DE LIMPEZA,1301 LIMPEZA PREDIAL,ativo\r\n"
        "22365,SERVICOS DE TELECOMUNICACOES,111 SERVIÇOS  DE SOFTWARE,,inativo\r\n"
    )
    assert (r.linhas, r.ativos, r.inativos) == (2, 1, 1)


def test_a_saida_e_lida_pelo_carregador_do_catalogo(tmp_path):
    """O elo entre os dois passos: o que o conversor grava, o ler_arquivo da carga aceita sem erro."""
    for tipo, texto, esperado in (("material", MATERIAIS, 2), ("servico", SERVICOS, 2)):
        saida, _ = converte(texto, tipo)
        caminho = tmp_path / f"{tipo}.csv"
        caminho.write_text(saida, encoding="utf-8", newline="")
        linhas, _sha = carga.ler_arquivo(caminho, tipo)
        assert len(linhas) == esperado
    assert linhas[0][1:4] == (23329, "LIMPEZA E CONSERVACAO", 13)


@pytest.mark.parametrize("texto, tipo, trecho", [
    (MATERIAIS.replace('"393604"', '"226606"'), "material", "código repetido 226606"),
    (MATERIAIS.replace('"393604"', '""'), "material", "código vazio"),
    (MATERIAIS.replace('"True"', '"talvez"'), "material", "status 'talvez'"),
    (MATERIAIS.replace('"RESISTOR CARBONO, 56 KOHM "', '" "'), "material", "descrição vazia"),
    (MATERIAIS.replace('"codigoPdm";', ""), "material", "faltam as colunas"),
    (CABECALHO_MAT, "material", "sem nenhum item"),
    (SERVICOS, "tipo-que-nao-existe", "tipo desconhecido"),
])
def test_arquivo_ruim_para_na_hora_com_o_motivo(texto, tipo, trecho):
    with pytest.raises(fonte.FonteInvalida, match=trecho):
        converte(texto, tipo)


def test_converte_em_fluxo_sem_juntar_o_arquivo_na_memoria():
    """O conversor aceita qualquer fonte de linhas. Aqui um gerador de 30.000 linhas, lido uma a uma e escrito na hora."""
    lidas = itertools.count()

    def gerador():
        yield CABECALHO_SER
        for i in range(1, 30001):
            next(lidas)
            yield f'"13";"LIMPEZA";"1301";"PREDIAL";"{i}";"SERVICO {i}";"True"\n'

    class Saida:
        def __init__(self):
            self.escritas = 0

        def write(self, texto):
            self.escritas += 1
            return len(texto)

    saida = Saida()
    r = fonte.converter(gerador(), saida, "servico")
    assert r.linhas == 30000
    assert saida.escritas >= 30000  # uma gravação por linha, nada guardado para o fim


class Resposta:
    def __init__(self, corpo: bytes, cabecalhos: dict, corta_em: int | None = None):
        self._corpo = io.BytesIO(corpo if corta_em is None else corpo[:corta_em])
        self.headers = cabecalhos

    def read(self, n=-1):
        return self._corpo.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FonteDeMentira:
    """Abridor de endereço que registra os pedidos e devolve, a cada pedido, a próxima versão da lista."""

    def __init__(self, corpo: str, etags=("v1",), corta_primeiro=False, modificado="Sat, 19 Dec 2026 09:02:21 GMT"):
        self.corpo = corpo.encode("utf-8")
        self.etags = list(etags)
        self.corta = corta_primeiro
        self.modificado = modificado
        self.pedidos: list[str] = []

    def __call__(self, pedido, timeout=None):
        metodo = pedido.get_method()
        self.pedidos.append(metodo)
        etag = self.etags[min(self.pedidos.count("HEAD") + self.pedidos.count("GET") - 1, len(self.etags) - 1)]
        cab = {"ETag": etag, "Last-Modified": self.modificado, "Content-Length": str(len(self.corpo))}
        if metodo == "HEAD":
            return Resposta(b"", cab)
        corta = len(self.corpo) // 2 if self.corta and self.pedidos.count("GET") == 1 else None
        return Resposta(self.corpo, cab, corta)


SABADO_DEPOIS_DAS_6 = dt.datetime(2026, 12, 19, 12, 0, tzinfo=dt.timezone.utc)


def test_baixa_converte_e_so_depois_da_conferencia_da_o_nome_final(tmp_path):
    fonte_falsa = FonteDeMentira(SERVICOS)
    destino = tmp_path / "servicos.csv"
    r = fonte.baixar("https://exemplo/catser.csv", destino, "servico", abrir_url=fonte_falsa, agora=SABADO_DEPOIS_DAS_6, espera=0)
    assert r.conversao.linhas == 2 and r.conversao.bytes_lidos == len(SERVICOS.encode())
    assert destino.exists() and not (tmp_path / "servicos.csv.parte").exists()
    assert r.avisos == [] and r.etag == "v1"
    assert fonte_falsa.pedidos == ["HEAD", "GET", "HEAD"]


def test_download_cortado_e_tentado_de_novo(tmp_path):
    fonte_falsa = FonteDeMentira(SERVICOS, corta_primeiro=True)
    destino = tmp_path / "servicos.csv"
    r = fonte.baixar("https://exemplo/catser.csv", destino, "servico", abrir_url=fonte_falsa, agora=SABADO_DEPOIS_DAS_6, espera=0)
    assert r.conversao.linhas == 2
    assert fonte_falsa.pedidos.count("GET") == 2


def test_fonte_que_troca_o_arquivo_no_meio_esgota_as_tentativas_e_nao_deixa_arquivo(tmp_path):
    fonte_falsa = FonteDeMentira(SERVICOS, etags=[f"v{i}" for i in range(20)])
    destino = tmp_path / "servicos.csv"
    with pytest.raises(fonte.DownloadIncompleto, match="3 tentativas"):
        fonte.baixar("https://exemplo/catser.csv", destino, "servico", abrir_url=fonte_falsa, agora=SABADO_DEPOIS_DAS_6, espera=0)
    assert list(tmp_path.iterdir()) == []


def test_arquivo_ruim_na_fonte_nao_e_repetido(tmp_path):
    fonte_falsa = FonteDeMentira(SERVICOS.replace('"True"', '"talvez"'))
    with pytest.raises(fonte.FonteInvalida, match="status"):
        fonte.baixar("https://exemplo/catser.csv", tmp_path / "s.csv", "servico", abrir_url=fonte_falsa, agora=SABADO_DEPOIS_DAS_6, espera=0)
    assert fonte_falsa.pedidos.count("GET") == 1
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("agora, esperado", [
    (dt.datetime(2026, 12, 19, 9, 5, tzinfo=dt.timezone.utc), (2026, 12, 19)),   # sábado 06:05 em Brasília
    (dt.datetime(2026, 12, 19, 8, 59, tzinfo=dt.timezone.utc), (2026, 12, 12)),  # sábado 05:59: a troca de hoje ainda não aconteceu
    (dt.datetime(2026, 12, 23, 15, 0, tzinfo=dt.timezone.utc), (2026, 12, 19)),  # quarta
    (dt.datetime(2026, 12, 20, 2, 30, tzinfo=dt.timezone.utc), (2026, 12, 19)),  # sábado 23:30 em Brasília
])
def test_ultimo_sabado_as_6h_de_brasilia(agora, esperado):
    troca = fonte.ultimo_sabado_6h(agora)
    assert (troca.year, troca.month, troca.day, troca.hour, troca.minute) == (*esperado, 6, 0)


def test_aviso_de_atraso_quando_a_fonte_esta_mais_velha_que_a_ultima_troca():
    agora = dt.datetime(2026, 12, 23, 15, 0, tzinfo=dt.timezone.utc)
    assert fonte.aviso_de_atraso(dt.datetime(2026, 12, 19, 9, 2, tzinfo=dt.timezone.utc), agora) is None
    assert "anterior à última troca" in fonte.aviso_de_atraso(dt.datetime(2026, 12, 12, 9, 2, tzinfo=dt.timezone.utc), agora)
    assert "não devolveu Last-Modified" in fonte.aviso_de_atraso(None, agora)


def test_linha_de_comando_converte_arquivos_ja_baixados(tmp_path, capsys):
    (tmp_path / "catmat.csv").write_text(MATERIAIS, encoding="utf-8", newline="")
    (tmp_path / "catser.csv").write_text(SERVICOS, encoding="utf-8", newline="")
    codigo = fonte.principal(["converter", str(tmp_path / "catmat.csv"), str(tmp_path / "catser.csv"), str(tmp_path / "saida")])
    assert codigo == 0
    assert (tmp_path / "saida" / "materiais.csv").read_text(encoding="utf-8").startswith("codigo,descricao,grupo,classe,pdm,status")
    assert "material: 2 linhas (1 ativas, 1 inativas)" in capsys.readouterr().out
    (tmp_path / "catser.csv").write_text(CABECALHO_SER, encoding="utf-8")
    assert fonte.principal(["converter", str(tmp_path / "catmat.csv"), str(tmp_path / "catser.csv"), str(tmp_path / "saida")]) == 1


def test_arquivo_com_marca_de_ordem_de_bytes_do_utf8_e_lido(tmp_path):
    """O catmat.csv real começa com a marca BOM. O caminho por arquivo a tira, e o cabeçalho continua achando codigoGrupo."""
    (tmp_path / "catmat.csv").write_bytes(("\ufeff" + MATERIAIS).encode("utf-8"))
    r = fonte.converter_arquivo(tmp_path / "catmat.csv", tmp_path / "materiais.csv", "material")
    assert r.linhas == 2
