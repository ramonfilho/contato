"""Configuração por instância: instancias/<nome>.toml, sem segredo nenhum.

Uso:
    from contato import config
    cfg = config.carregar("venda")
    cfg.banco                            # Path do SQLite da instância
    cfg.dados["envio"]["teto_dia_frios"]
    config.segredo(cfg, "anthropic")     # lê a variável de ambiente, depois o Keychain do Mac

O TOML guarda caminhos, janela de horário, tetos, uf, palavras barradas e, na seção [segredos],
só o NOME da variável que carrega cada segredo. O valor vem de /etc/contato/<instancia>.env no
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
INSTANCIAS = ("venda", "partido")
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
    def banco(self) -> Path:
        return Path(self.dados["caminhos"]["banco"]).expanduser()

    @property
    def pasta(self) -> Path:
        """A pasta da instância é a do banco. É nela que mora o arquivo PAUSADO."""
        return self.banco.parent

    @property
    def pausado(self) -> str | None:
        """O motivo escrito no arquivo PAUSADO, ou None quando a instância está ativa."""
        arquivo = self.pasta / "PAUSADO"
        if not arquivo.exists():
            return None
        return arquivo.read_text(encoding="utf-8").strip() or "sem motivo escrito"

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


def produtos(caminho: Path | None = None) -> dict[str, dict]:
    """O catálogo instancias/produtos.toml: {identificador: {nome, secao_v2, quem_compra, ...}}.

    O identificador é o valor de oportunidade.produto na venda (docs/banco_de_dados.md, oportunidade)."""
    arquivo = Path(caminho or CATALOGO_PRODUTOS)
    with open(arquivo, "rb") as aberto:
        dados = tomllib.load(aberto)
    itens = dados.get("produtos", {})
    for ident, item in itens.items():
        if not PADRAO_PRODUTO.match(ident) or not item.get("nome"):
            raise ConfigError(f"{arquivo}: produto {ident!r} fora do padrao (minusculas, digitos e _) ou sem nome")
    return itens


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
