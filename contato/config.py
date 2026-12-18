"""Configuração por instância: instancias/<nome>.toml, sem segredo nenhum.

Uso:
    from contato import config
    cfg = config.carregar("venda")
    cfg.dados["envio"]["teto_dia_frios"]
    config.segredo(cfg, "anthropic")     # lê a variável de ambiente, depois o Keychain do Mac
    config.segredo(cfg, "banco_url")     # a URL do Postgres (db.url_da_config faz o mesmo)

O banco não tem caminho no TOML desde a fase 2 do porte para Postgres (05/11/2026): a URL de conexão é o
segredo banco_url, e a pausa da instância mora na tabela identidade_do_banco_e_ponto_de_parada_de_cada_fonte (db.pausado, db.pausar, db.retomar).
O TOML guarda caminhos (logs, backup, perfil do navegador), janela de horário, tetos, uf, palavras
barradas e, na seção [segredos], só o NOME da variável que carrega cada segredo. O valor vem de /etc/contato/<instancia>.env no
servidor (EnvironmentFile= do systemd) ou do Keychain do Mac, gravado uma vez com
`security add-generic-password -s contato -a <instancia>.<nome> -w`. Um TOML com valor que
parece segredo é recusado na leitura (engenharia, seção 3.11).
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from contato import segredos

RAIZ = Path(__file__).resolve().parent.parent
PASTA_INSTANCIAS = RAIZ / "instancias"
CATALOGO_PRODUTOS = PASTA_INSTANCIAS / "produtos.toml"
PADRAO_PRODUTO = re.compile(r"^[a-z0-9_]{2,}$")
INSTANCIAS = ("venda", "partido", "compras")
# A venda e o partido nunca se tocam (Lei 9.504, art. 57-E). O piloto de compras (compras) é um terceiro banco, só dele.
PAR_ISOLADO = ("venda", "partido")
PADRAO_NOME_VARIAVEL = re.compile(r"^[A-Z][A-Z0-9_]{3,}$")
PADRAO_CHAVE_SUSPEITA = re.compile(r"(^|_)(senha|password|secret|segredo|token|api_key|apikey)(_|$)")
SERVICO_KEYCHAIN = segredos.SERVICO_KEYCHAIN


class ConfigError(ValueError):
    """Configuração ausente, de outra instância, ou com segredo em texto claro."""


@dataclass(frozen=True)
class Config:
    instancia: str
    caminho: Path
    dados: dict

    @property
    def logs(self) -> Path:
        """A pasta dos logs da instância (caminhos.logs)."""
        return Path(self.dados["caminhos"]["logs"]).expanduser()

    @property
    def palavras_barradas(self) -> tuple[str, ...]:
        return tuple(self.dados.get("palavras_barradas", ()))

    @property
    def prefixo_launchd(self) -> str:
        """O prefixo dos rótulos do launchd desta instância (engenharia 3.1): com.bringdata.venda."""
        return str(self.dados.get("prefixo_launchd") or f"com.bringdata.{self.instancia}")

    def rotulo_launchd(self, job: str) -> str:
        """O rótulo de um job no launchd: com.bringdata.venda-batimento."""
        return f"{self.prefixo_launchd}-{job}"


def carregar(instancia: str, pasta: Path | None = None) -> Config:
    """Lê instancias/<instancia>.toml e devolve a Config, ou levanta ConfigError."""
    if instancia not in INSTANCIAS:
        raise ConfigError(f"instancia desconhecida: {instancia!r} (conhecidas: {', '.join(INSTANCIAS)})")
    caminho = Path(pasta or PASTA_INSTANCIAS) / f"{instancia}.toml"
    if not caminho.exists():
        raise ConfigError(f"configuracao nao encontrada: {caminho}")
    with open(caminho, "rb") as arquivo:
        dados = tomllib.load(arquivo)
    declarada = dados.get("instancia")
    if declarada != instancia:
        raise ConfigError(f"{caminho} diz instancia={declarada!r}, mas foi pedida {instancia!r}")
    _recusar_segredo(dados, str(caminho))
    for secao in ("caminhos", "segredos"):
        if secao not in dados:
            raise ConfigError(f"{caminho} sem a secao [{secao}]")
    return Config(instancia=instancia, caminho=caminho, dados=dados)


def produtos(caminho: Path | None = None, *, com_inativos: bool = False) -> dict[str, dict]:
    """O catálogo instancias/produtos.toml: {identificador: {nome, secao_v2, quem_compra, implantacao, ...}}.

    O identificador é o valor de oportunidade.produto na venda (docs/banco_de_dados.md, oportunidade). O campo
    implantacao é a frase que diz o que a implantação do produto já traz (o curso de treinamento de como usar).

    O produto com ativo = false continua escrito no arquivo e sai do catálogo: a venda não cria oportunidade nem
    registra mensagem dele (oportunidade.criar e envio.conferir_produto recusam como produto fora do catálogo). Para
    o produto voltar, a linha ativo = false sai do bloco dele. com_inativos=True devolve o arquivo inteiro, para
    quem confere o que está escrito (produtos_com_trava).

    O produto com venda = false (08/12/2026) é o que a captação já conhece e a venda por mensagem ainda não usa. Ele
    não sai aqui em nenhum dos dois modos, então oportunidade, mensagem e trava continuam com os blocos de antes.
    Quem lê todos os blocos é produtos_da_captacao."""
    itens = {ident: item for ident, item in _blocos(caminho).items() if item.get("venda", True)}
    if com_inativos:
        return itens
    return {ident: item for ident, item in itens.items() if item.get("ativo", True)}


def produtos_da_captacao(caminho: Path | None = None) -> dict[str, dict]:
    """Todos os blocos do catálogo, na ordem do arquivo: os da venda, o que está com ativo = false e os que têm
    venda = false. É a lista que a marca de produto usa (contato/marca.py), porque o contrato de um órgão diz o que
    ele já tem, esteja o produto na venda por mensagem ou não. Os termos de cada produto vêm no campo termos."""
    return _blocos(caminho)


def _blocos(caminho: Path | None) -> dict[str, dict]:
    """Os blocos [produtos.<id>] do arquivo, conferidos: identificador no padrão, nome, e ativo e venda booleanos."""
    arquivo = Path(caminho or CATALOGO_PRODUTOS)
    with open(arquivo, "rb") as aberto:
        dados = tomllib.load(aberto)
    itens = dados.get("produtos", {})
    for ident, item in itens.items():
        if not PADRAO_PRODUTO.match(ident) or not item.get("nome"):
            raise ConfigError(f"{arquivo}: produto {ident!r} fora do padrao (minusculas, digitos e _) ou sem nome")
        for campo in ("ativo", "venda"):
            if not isinstance(item.get(campo, True), bool):
                raise ConfigError(f"{arquivo}: produto {ident!r} com {campo} que nao e true nem false")
    return itens


def produtos_com_trava(caminho: Path | None = None) -> tuple[str, ...]:
    """Os produtos em que a trava da venda recusa os cargos de envio.PAPEIS_FORA_DA_VENDA, na ordem do arquivo.

    É a lista [trava_da_venda] produtos do catálogo instancias/produtos.toml. A lista vazia é aceita e deixa a trava
    só na mensagem sem produto. A lista ausente, o item que não é texto, o produto fora do catálogo e o produto
    repetido levantam ConfigError, para a trava nunca abrir por um erro de digitação. O produto com ativo = false
    pode continuar na lista e não sai no resultado: ele está fora do catálogo, e envio.trava_vale_no_produto já
    mantém a trava no produto que o catálogo não conhece."""
    arquivo = Path(caminho or CATALOGO_PRODUTOS)
    with open(arquivo, "rb") as aberto:
        dados = tomllib.load(aberto)
    secao = dados.get("trava_da_venda")
    lista = secao.get("produtos") if isinstance(secao, dict) else None
    if not isinstance(lista, list) or not all(isinstance(item, str) for item in lista):
        raise ConfigError(f"{arquivo}: falta [trava_da_venda] produtos, uma lista de identificadores do catalogo")
    catalogo = produtos(arquivo, com_inativos=True)
    fora = [item for item in lista if item not in catalogo]
    if fora:
        raise ConfigError(f"{arquivo}: [trava_da_venda] produtos cita {', '.join(fora)}, que nao esta no catalogo")
    if len(set(lista)) != len(lista):
        raise ConfigError(f"{arquivo}: [trava_da_venda] produtos repete um produto")
    return tuple(item for item in lista if catalogo[item].get("ativo", True))


def _recusar_segredo(dados: dict, origem: str) -> None:
    """Na seção [segredos] só entra nome de variável. Fora dela, chave com nome suspeito não tem valor."""
    for chave, valor in dados.get("segredos", {}).items():
        if not isinstance(valor, str) or not PADRAO_NOME_VARIAVEL.match(valor):
            raise ConfigError(
                f"{origem}: [segredos].{chave} tem de ser o NOME de uma variavel de ambiente "
                "(maiusculas e sublinhado), nunca o valor"
            )
    _varrer(dados, origem, ())


def _varrer(no, origem: str, trilha: tuple[str, ...]) -> None:
    if isinstance(no, dict):
        for chave, valor in no.items():
            if trilha == () and chave == "segredos":
                continue
            suspeita = PADRAO_CHAVE_SUSPEITA.search(str(chave).lower())
            if suspeita and isinstance(valor, (str, int, float)) and valor != "":
                raise ConfigError(f"{origem}: a chave {'.'.join(trilha + (str(chave),))} parece segredo e tem valor")
            _varrer(valor, origem, trilha + (str(chave),))
    elif isinstance(no, list):
        for item in no:
            _varrer(item, origem, trilha)


def segredo(cfg: Config, nome: str) -> str:
    """Devolve o valor do segredo `nome` da instância. O valor nunca entra em log nem em erro."""
    try:
        variavel = cfg.dados["segredos"][nome]
    except KeyError as erro:
        raise ConfigError(f"{cfg.caminho} nao declara o segredo {nome!r} em [segredos]") from erro
    try:
        return segredos.ler(cfg.instancia, variavel, nome, leitor_keychain=_keychain)
    except segredos.SegredoAusente as erro:
        raise ConfigError(str(erro)) from erro


def _keychain(instancia: str, nome: str) -> str | None:
    """Lê o item <instancia>.<nome> do serviço `contato` no Keychain (contato/segredos.py)."""
    return segredos.keychain(instancia, nome)
