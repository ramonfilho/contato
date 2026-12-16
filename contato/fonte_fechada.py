"""As fontes fechadas, as que só abrem pelo navegador: o que vale para qualquer uma delas (16/12/2026).

Entrada: o nome da fonte, que é a linha dela em FONTES, e a pasta de um download (dt=AAAA-MM-DD), que existe em dois
lugares: no Mac, onde o navegador baixou, e no S3, em s3://<balde>/bruto/<fonte>/dt=AAAA-MM-DD/, o mesmo formato de
endereço das fontes abertas (carga_mapa/fontes.py, chave_do_arquivo).
O que acontece: o manifesto.json é a porta. Ele lista cada arquivo com o tamanho e o hash, diz se o download terminou
inteiro e sobe por último. Aqui moram as três regras que os outros programas usam:
1- arquivos_do_manifesto recusa o manifesto incompleto. O envio do Mac (contato/envio_de_fonte_fechada.py) passa por
   ela antes de mandar, e a carga da nuvem (contato/jobs/carga_fonte_fechada.py) passa por ela antes de ler.
2- download_mais_novo acha no S3 o download completo mais novo: o manifesto passa na regra 1 e cada arquivo da lista
   está na pasta com o tamanho certo. A pasta mais nova que não passa fica em recusados, com o motivo.
3- atrasado diz se o arquivo do mês não chegou: o download mais novo é do dia da carga do mês anterior, ou de antes.
Saída: a lista de arquivos, o Download e o sim ou não do atraso. Este arquivo não grava nada e não abre conexão.

Uma fonte fechada nova entra com quatro peças: a linha dela em FONTES, o programa de download dela, que grava a pasta
dt= com o manifesto.json, o leitor dela e o nome dela na lista fontes_fechadas de infra/github/agentes.tf, que é a
permissão do envio. O leitor é o módulo com ja_carregado, carregar, DestinoBanco e contrato_no_arquivo, e o carregar
dele grava em progresso_da_leitura_por_data_e_fonte a data da pasta de cada pedaço lido. O envio, a carga, o aviso e a
prova (contato/prova_de_fonte_fechada.py) já servem.
"""
from __future__ import annotations

import datetime as dt
import importlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import ModuleType
from typing import Any

BALDE = "carga-mapa-205138673153"  # o balde dos dados (carga_mapa/terraform/main.tf), para o Mac, que não tem CARGA_BALDE
MANIFESTO = "manifesto.json"
_PASTA_DO_DOWNLOAD = re.compile(r"dt=(\d{4}-\d{2}-\d{2})/?$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class FonteDesconhecida(ValueError):
    """O nome não está em FONTES."""


class ManifestoIncompleto(ValueError):
    """O download não pode subir nem ser carregado. O texto diz o que falta."""


@dataclass(frozen=True)
class FonteFechada:
    nome: str       # o nome da pasta no balde e da coluna fonte no banco
    descricao: str  # o nome por extenso, que vai no e-mail do atraso e no aviso do chat
    leitor: str     # o módulo que lê os arquivos e grava no banco

    def pasta_no_balde(self, dia: str = "") -> str:
        """bruto/<fonte>/ ou, com o dia, bruto/<fonte>/dt=AAAA-MM-DD/."""
        return f"bruto/{self.nome}/" + (f"dt={dia}/" if dia else "")

    def modulo(self) -> ModuleType:
        return importlib.import_module(self.leitor)


FONTES = {f.nome: f for f in (
    FonteFechada("tce_mg", "Tribunal de Contas de Minas Gerais", "contato.tce_mg"),
)}


def fonte(nome: str) -> FonteFechada:
    if nome not in FONTES:
        raise FonteDesconhecida(f"a fonte fechada {nome!r} não existe, e as que existem são {', '.join(sorted(FONTES))}")
    return FONTES[nome]


def dia_da_pasta(pasta: str) -> str:
    """A data da pasta dt=AAAA-MM-DD, do Mac ou do S3."""
    casou = _PASTA_DO_DOWNLOAD.search(str(pasta))
    if not casou:
        raise ValueError(f"a pasta do download precisa terminar em dt=AAAA-MM-DD: {pasta}")
    return casou.group(1)


# ---------------------------------------------------------------- regra 1: o manifesto completo

def arquivos_do_manifesto(manifesto: Any) -> list[dict]:
    """Os arquivos que o download tem de ter, cada um com nome, bytes e sha256, ou ManifestoIncompleto com o motivo.

    O campo completo entrou em 16/12/2026. O manifesto de 11/12/2026 é de antes e não tem o campo, e passa pelo resto da
    regra. Com o campo, só o valor verdadeiro passa."""
    if not isinstance(manifesto, Mapping):
        raise ManifestoIncompleto("o manifesto.json não tem a forma esperada")
    if manifesto.get("completo", True) is not True:
        falta = manifesto.get("falta") or ["o manifesto não diz o quê"]
        raise ManifestoIncompleto("o download não terminou inteiro, e faltou: " + ", ".join(map(str, falta)))
    arquivos = manifesto.get("arquivos")
    if not isinstance(arquivos, list) or not arquivos:
        raise ManifestoIncompleto("o manifesto.json não lista nenhum arquivo")
    for arquivo in arquivos:
        nome = arquivo.get("nome") if isinstance(arquivo, Mapping) else None
        if not isinstance(nome, str) or not nome or "/" in nome or nome == MANIFESTO:
            raise ManifestoIncompleto(f"o manifesto.json lista um arquivo sem nome válido: {nome!r}")
        if type(arquivo.get("bytes")) is not int or arquivo["bytes"] <= 0:
            raise ManifestoIncompleto(f"o manifesto.json não diz o tamanho de {nome}")
        if not _SHA256.match(str(arquivo.get("sha256", ""))):
            raise ManifestoIncompleto(f"o manifesto.json não diz o hash de {nome}")
    return [dict(a) for a in arquivos]


def faltando(arquivos: Sequence[Mapping], tamanhos: Mapping[str, int]) -> list[str]:
    """O que a pasta ainda não tem: o arquivo ausente e o arquivo com outro tamanho, cada um numa frase curta."""
    saida = []
    for arquivo in arquivos:
        tamanho = tamanhos.get(arquivo["nome"])
        if tamanho is None:
            saida.append(f"{arquivo['nome']} não está na pasta")
        elif tamanho != arquivo["bytes"]:
            saida.append(f"{arquivo['nome']} tem {tamanho} bytes, e o manifesto diz {arquivo['bytes']}")
    return saida


# ---------------------------------------------------------------- regra 2: o download completo mais novo no S3

@dataclass(frozen=True)
class Download:
    """O download completo mais novo de uma fonte no S3. origem e dia são None quando não há nenhum completo."""

    origem: str | None
    dia: str | None
    manifesto: dict = field(default_factory=dict)
    recusados: list[dict] = field(default_factory=list)  # os mais novos que ele, cada um com dia e motivo


def _listar(cliente_s3: Any, pedido: dict) -> list[dict]:
    """Todas as páginas do list_objects_v2 de um pedido."""
    paginas = []
    while True:
        pagina = cliente_s3.list_objects_v2(**pedido)
        paginas.append(pagina)
        if not pagina.get("IsTruncated"):
            return paginas
        pedido = {**pedido, "ContinuationToken": pagina["NextContinuationToken"]}


def manifesto_completo_no_s3(cliente_s3: Any, balde: str, pasta: str) -> dict:
    """O manifesto da pasta bruto/<fonte>/dt=AAAA-MM-DD/, depois de conferir que cada arquivo dele está lá com o
    tamanho certo. Levanta ManifestoIncompleto com o motivo quando a pasta ainda não pode ser carregada."""
    pasta = pasta.rstrip("/") + "/"
    tamanhos = {objeto["Key"][len(pasta):]: objeto["Size"]
                for pagina in _listar(cliente_s3, {"Bucket": balde, "Prefix": pasta})
                for objeto in pagina.get("Contents", [])}
    if MANIFESTO not in tamanhos:
        raise ManifestoIncompleto("o envio não terminou, porque o manifesto.json sobe por último e não está na pasta")
    corpo = cliente_s3.get_object(Bucket=balde, Key=pasta + MANIFESTO)["Body"].read()
    try:
        manifesto = json.loads(corpo)
    except ValueError as erro:
        raise ManifestoIncompleto("o manifesto.json da pasta não é um JSON") from erro
    falta = faltando(arquivos_do_manifesto(manifesto), tamanhos)
    if falta:
        raise ManifestoIncompleto("o envio não está inteiro: " + ", ".join(falta))
    return manifesto


def download_mais_novo(cliente_s3: Any, balde: str, qual: FonteFechada) -> Download:
    """O download completo mais novo da fonte. O que é mais novo e não está completo fica em recusados."""
    prefixo = qual.pasta_no_balde()
    pastas = [p["Prefix"] for pagina in _listar(cliente_s3, {"Bucket": balde, "Prefix": prefixo, "Delimiter": "/"})
              for p in pagina.get("CommonPrefixes", []) if _PASTA_DO_DOWNLOAD.search(p["Prefix"])]
    recusados: list[dict] = []
    for pasta in sorted(pastas, reverse=True):
        dia = dia_da_pasta(pasta)
        try:
            manifesto = manifesto_completo_no_s3(cliente_s3, balde, pasta)
        except ManifestoIncompleto as motivo:
            recusados.append({"dia": dia, "motivo": str(motivo)})
            continue
        return Download(f"s3://{balde}/{pasta.rstrip('/')}", dia, manifesto, recusados)
    return Download(None, None, {}, recusados)


# ---------------------------------------------------------------- regra 3: o arquivo do mês atrasado

def um_mes_antes(dia: dt.date) -> dt.date:
    """O mesmo dia do mês anterior, ou o último dia dele quando o mês anterior é mais curto."""
    fim = dia.replace(day=1) - dt.timedelta(days=1)
    return fim.replace(day=min(dia.day, fim.day))


def atrasado(dia_do_download: str | None, hoje: dt.date) -> bool:
    """True quando o arquivo do mês não chegou: não há download nenhum, ou o mais novo é do dia da carga do mês
    anterior ou de antes. Na carga de 20/01/2027, o download de 11/12/2026 é atraso e o de 21/12/2026 não é."""
    return dia_do_download is None or dt.date.fromisoformat(dia_do_download) <= um_mes_antes(hoje)
