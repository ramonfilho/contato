"""As fontes fechadas, as que só abrem pelo navegador: o que vale para qualquer uma delas (16/12/2026).

Entrada: o nome da fonte, que é a linha dela em FONTES, e a pasta de um download (dt=AAAA-MM-DD), que existe em dois
lugares: no Mac, onde o navegador baixou, e no S3, em s3://<balde>/bruto/<fonte>/dt=AAAA-MM-DD/, o mesmo formato de
endereço das fontes abertas (carga_mapa/fontes.py, chave_do_arquivo). A pasta leva só o que mudou no site, então ela
pode ter um ano só. Ao lado das pastas fica o visita.json, com a data da última vez que o Mac entrou no site.
O que acontece: o manifesto.json é a porta. Ele lista cada arquivo com o tamanho e o hash, diz se o download terminou
inteiro e sobe por último. Aqui moram as três regras que os outros programas usam:
1- arquivos_do_manifesto recusa o manifesto incompleto. O envio do Mac (contato/envio_de_fonte_fechada.py) passa por
   ela antes de mandar, e a carga da nuvem (contato/jobs/carga_fonte_fechada.py) passa por ela antes de ler.
2- downloads_completos acha no S3 os downloads completos: o manifesto passa na regra 1 e cada arquivo da lista está na
   pasta com o tamanho certo. A pasta que não passa e é mais nova do que todos eles sai à parte, com o motivo.
3- visita_atrasada diz se o Mac está há dias demais sem entrar no site. O pacote velho é o ritmo de quem publica e não
   é atraso, por isso a regra olha a data da visita, e não a data do pacote.
Ao lado das pastas também fica o carga.json (17/12/2026), que a carga da nuvem grava depois de cada rodada, com o
resultado de cada pasta: gravada, com os contratos novos e mudados, ou com a falha. O Mac lê esse arquivo para trocar o
aviso do arquivo novo pelo resultado (contato/aviso_do_arquivo_novo.py). carga_no_s3 lê esse arquivo.
Saída: a lista de arquivos, os downloads, a última visita, o resultado da última carga e o sim ou não do atraso. Este
arquivo não grava nada e não abre conexão.

Uma fonte fechada nova entra com quatro peças: a linha dela em FONTES, o programa de download dela, que grava a pasta
dt= com o manifesto.json e o visita.json, o leitor dela e o nome dela na lista fontes_fechadas de
infra/github/agentes.tf, que é a permissão do envio. O leitor é o módulo com ja_carregado, carregar (que com
so_o_que_mudou grava só o registro novo ou diferente do que já está no banco), DestinoBanco e contrato_no_arquivo. O
carregar dele grava em progresso_da_leitura_por_data_e_fonte a data da pasta de cada pedaço lido e devolve só contagens,
que a carga soma. O visita.json leva ultima_visita (AAAA-MM-DD) e motivo, que fica vazio na visita que terminou bem. O
envio, a carga, o aviso e a prova (contato/prova_de_fonte_fechada.py) já servem.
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
VISITA = "visita.json"
CARGA = "carga.json"  # o resultado da última carga de cada pasta, que a nuvem grava e o Mac lê (17/12/2026)
# Os dois prazos contam os dias desde a última visita ao site. O Ramon decidiu em 17/12/2026 ("aviso: concordo com o
# prazo.", entrada 1056 do registro de decisões), e eles mudam só aqui. Com 2 e 3, o Mac desligado no fim de semana não
# manda e-mail.
DIAS_SEM_VISITA_NO_CHAT = 2
DIAS_SEM_VISITA_NO_EMAIL = 3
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


# ---------------------------------------------------------------- regra 2: os downloads completos no S3

@dataclass(frozen=True)
class Download:
    """Um download completo de uma fonte no S3."""

    origem: str  # s3://<balde>/bruto/<fonte>/dt=AAAA-MM-DD
    dia: str
    manifesto: dict = field(default_factory=dict)
    chegou_em: dt.datetime | None = None  # a hora em que o manifesto.json chegou ao S3, que é a chegada da pasta inteira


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
    return _pasta_completa_no_s3(cliente_s3, balde, pasta)[0]


def _pasta_completa_no_s3(cliente_s3: Any, balde: str, pasta: str) -> tuple[dict, dt.datetime | None]:
    """O manifesto e a hora em que ele chegou ao S3 (LastModified, que o S3 dá na lista)."""
    pasta = pasta.rstrip("/") + "/"
    objetos = {objeto["Key"][len(pasta):]: objeto for pagina in _listar(cliente_s3, {"Bucket": balde, "Prefix": pasta})
               for objeto in pagina.get("Contents", [])}
    tamanhos = {nome: objeto["Size"] for nome, objeto in objetos.items()}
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
    return manifesto, objetos[MANIFESTO].get("LastModified")


def downloads_completos(cliente_s3: Any, balde: str, qual: FonteFechada) -> tuple[list[Download], list[dict]]:
    """Os downloads completos da fonte, do mais novo para o mais antigo, e as pastas recusadas, cada uma com dia e
    motivo. Recusada é a pasta incompleta mais nova do que todos os completos, que é a do envio que parou no meio."""
    prefixo = qual.pasta_no_balde()
    pastas = [p["Prefix"] for pagina in _listar(cliente_s3, {"Bucket": balde, "Prefix": prefixo, "Delimiter": "/"})
              for p in pagina.get("CommonPrefixes", []) if _PASTA_DO_DOWNLOAD.search(p["Prefix"])]
    completos: list[Download] = []
    recusados: list[dict] = []
    for pasta in sorted(pastas, reverse=True):
        dia = dia_da_pasta(pasta)
        try:
            manifesto, chegou_em = _pasta_completa_no_s3(cliente_s3, balde, pasta)
        except ManifestoIncompleto as motivo:
            if not completos:
                recusados.append({"dia": dia, "motivo": str(motivo)})
            continue
        completos.append(Download(f"s3://{balde}/{pasta.rstrip('/')}", dia, manifesto, chegou_em))
    return completos, recusados


# ---------------------------------------------------------------- regra 3: a visita atrasada

def json_no_s3(cliente_s3: Any, balde: str, chave: str) -> dict:
    """O JSON de um objeto do balde. Vazio quando o objeto não existe ou quando ele não é um JSON com campos."""
    if not any(objeto["Key"] == chave for pagina in _listar(cliente_s3, {"Bucket": balde, "Prefix": chave})
               for objeto in pagina.get("Contents", [])):
        return {}
    try:
        dados = json.loads(cliente_s3.get_object(Bucket=balde, Key=chave)["Body"].read())
    except ValueError:
        return {}
    return dados if isinstance(dados, dict) else {}


def visita_no_s3(cliente_s3: Any, balde: str, qual: FonteFechada) -> dict:
    """O que o Mac contou da última visita ao site (bruto/<fonte>/visita.json). Vazio quando nenhuma visita chegou à
    nuvem ou quando o arquivo não é um JSON com campos."""
    return json_no_s3(cliente_s3, balde, qual.pasta_no_balde() + VISITA)


def carga_no_s3(cliente_s3: Any, balde: str, qual: FonteFechada) -> dict:
    """O resultado das cargas da fonte (bruto/<fonte>/carga.json), que a carga da nuvem grava. Vazio antes da primeira."""
    return json_no_s3(cliente_s3, balde, qual.pasta_no_balde() + CARGA)


def visita_atrasada(ultima: Any, hoje: dt.date, prazo: int) -> bool:
    """True quando a última visita completa ao site tem prazo dias ou mais, e quando não há data de visita nenhuma."""
    try:
        return (hoje - dt.date.fromisoformat(ultima)).days >= prazo
    except (TypeError, ValueError):
        return True
