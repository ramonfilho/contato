"""A compra do PNCP na tabela única publicacao, e o registro de leitura, pela Lambda banco do contato (08/12/2026).

Entrada: os itens novos que o laço leu do PNCP, como vieram da API, e o total de registros que o PNCP disse ter no dia.
O que acontece:
1- cada item vira uma linha da tabela publicacao (migração 0006 do contato), com a fonte pncp, a etapa compra e o número
   de controle como chave dentro da fonte. Além dos campos da tabela compra, a linha leva a esfera e o poder do órgão,
   a unidade, o processo, a base legal, o registro de preços, o valor homologado, a situação, a marca de cancelada e o
   sistema que publicou. As horas ganham o -03:00 e a hora inválida fica nula, como em compra.py. O fornecedor, a
   vigência, a adesão e o endereço do documento ficam nulos, porque a lista de compras do PNCP não traz esses campos.
2- as linhas vão em lotes de 100 para a operação publicacoes.gravar da Lambda contato-venda-banco.
3- a leitura de um dia vira uma linha do registro (a operação leituras.gravar): o laço manda quantas compras o PNCP
   disse ter naquele dia, e o banco conta quantas ele tem gravadas. A operação leituras.ler devolve as linhas dos
   últimos dias, e é com elas que o laço acha o dia incompleto (laco.reler_incompletos).
Saída: quantas publicações a Lambda banco gravou, e as linhas do registro como ficaram. Resposta com erro vira
PublicacaoNaoGravada, que o laço trata como a CompraNaoGravada: a rodada termina com erro e o cursor não anda.
"""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta

from carga_mapa import compra

FONTE = "pncp"
ETAPA = "compra"
LOTE = 100
COLUNAS_DA_MIGRACAO_0030 = ("numero_da_compra", "atualizada_no_portal_em")  # as duas que a migração 0030 da captação cria
SITUACOES_CANCELADAS = (2, 3)  # situacaoCompraId do PNCP: 2 é revogada e 3 é anulada


class PublicacaoNaoGravada(compra.CompraNaoGravada):
    """A Lambda banco não gravou a publicação ou a linha do registro. O laço para sem mexer no cursor."""


def lista_de(modalidade: int) -> str:
    """O nome da lista no registro de leitura: a etapa e a modalidade, como compra/8."""
    return f"{ETAPA}/{modalidade}"


def _texto(valor: object) -> str | None:
    if valor is None or isinstance(valor, (dict, list)):
        return None
    texto = str(valor).strip()
    return texto or None


def _valor(valor: object) -> float | int | None:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor < 0:
        return None
    return valor


def _marca(valor: object) -> int | None:
    return int(valor) if isinstance(valor, bool) else None


def linha(item: dict, campo_hora: str) -> dict:
    """A linha da tabela publicacao para uma compra do PNCP. O campo_hora fica na assinatura para casar com compra.linha."""
    orgao = item.get("orgaoEntidade") or {}
    unidade = item.get("unidadeOrgao") or {}
    amparo = item.get("amparoLegal") or {}
    modalidade = item.get("modalidadeId")
    return {
        "fonte": FONTE,
        "chave_origem": str(item.get("numeroControlePNCP")),
        "etapa": ETAPA,
        "cnpj_orgao": _texto(orgao.get("cnpj")),
        "orgao": _texto(orgao.get("razaoSocial")),
        "esfera": _texto(orgao.get("esferaId")),
        "poder": _texto(orgao.get("poderId")),
        "unidade_codigo": _texto(unidade.get("codigoUnidade")),
        "unidade": _texto(unidade.get("nomeUnidade")),
        "uf": _texto(unidade.get("ufSigla")),
        "ibge": _texto(unidade.get("codigoIbge")),
        "municipio": _texto(unidade.get("municipioNome")),
        "processo": _texto(item.get("processo")),
        "modalidade": modalidade if isinstance(modalidade, int) and not isinstance(modalidade, bool) else None,
        "modalidade_nome": _texto(item.get("modalidadeNome")),
        "modo_disputa": _texto(item.get("modoDisputaNome")),
        "amparo_legal": _texto(amparo.get("nome")),
        "registro_preco": _marca(item.get("srp")),
        "permite_adesao": None,
        "objeto": _texto(item.get("objetoCompra")),
        "valor_estimado": _valor(item.get("valorTotalEstimado")),
        "valor_final": _valor(item.get("valorTotalHomologado")),
        "fornecedor_cnpj": None,
        "fornecedor": None,
        "assinada_em": None,
        "vigencia_inicio": None,
        "vigencia_fim": None,
        "situacao": _texto(item.get("situacaoCompraNome")),
        "cancelada": 1 if item.get("situacaoCompraId") in SITUACOES_CANCELADAS else 0,
        "publicada_em": compra._hora(item.get("dataPublicacaoPncp")),
        "abre_em": compra._hora(item.get("dataAberturaProposta")),
        "encerra_em": compra._hora(item.get("dataEncerramentoProposta")),
        "plataforma": _texto(item.get("usuarioNome")),
        "link_origem": _texto(item.get("linkSistemaOrigem")),
        "documento_url": None,
        # os dois campos da migração 0030: o piloto de compras busca a compra pelo número e relê os documentos quando a hora muda
        "numero_da_compra": _texto(item.get("numeroCompra")),
        "atualizada_no_portal_em": compra._hora(item.get("dataAtualizacaoGlobal")),
    }


def linhas(itens: list[dict], campo_hora: str) -> list[dict]:
    """Uma linha por item com número de controle. A última leitura de um número repetido na mesma lista vale."""
    por_chave: dict[str, dict] = {}
    for item in itens:
        if item.get("numeroControlePNCP"):
            nova = linha(item, campo_hora)
            por_chave[nova["chave_origem"]] = nova
    return list(por_chave.values())


ETAPA_CONTRATO = "contrato"
LISTA_CONTRATOS = "contrato"  # a lista de contratos não separa por modalidade, e o nome dela no registro é a etapa
PAGINA_CONTRATO = "https://pncp.gov.br/app/contratos/{cnpj}/{ano}/{sequencial}"


def _dia(texto: object) -> str | None:
    """A data AAAA-MM-DD de um campo que o PNCP manda como data ou como data e hora, e nulo quando não é data."""
    if not isinstance(texto, str) or len(texto) < 10:
        return None
    try:
        return date.fromisoformat(texto[:10]).isoformat()
    except ValueError:
        return None


def _numero(valor: object) -> int | None:
    return valor if isinstance(valor, int) and not isinstance(valor, bool) else None


def linha_contrato(item: dict, campo_hora: str) -> dict:
    """A linha da tabela publicacao para um contrato (ou empenho) da lista de contratos do PNCP.

    O órgão, a unidade e a cidade saem dos mesmos campos da compra. O fornecedor só entra quando é pessoa jurídica,
    para o nome de pessoa física nunca sair do leitor. O valor inicial vai para valor_estimado e o valor global para
    valor_final. A chave_compra é o número de controle da compra de origem, e o link_fonte é a página do contrato no
    Portal. A lista não traz modalidade, base legal, situação nem endereço de documento, e essas colunas ficam nulas."""
    orgao = item.get("orgaoEntidade") or {}
    unidade = item.get("unidadeOrgao") or {}
    cnpj = _texto(orgao.get("cnpj"))
    ano, sequencial = _numero(item.get("anoContrato")), _numero(item.get("sequencialContrato"))
    empresa = item.get("tipoPessoa") == "PJ"
    return {
        "fonte": FONTE,
        "chave_origem": str(item.get("numeroControlePNCP")),
        "etapa": ETAPA_CONTRATO,
        "cnpj_orgao": cnpj,
        "orgao": _texto(orgao.get("razaoSocial")),
        "esfera": _texto(orgao.get("esferaId")),
        "poder": _texto(orgao.get("poderId")),
        "unidade_codigo": _texto(unidade.get("codigoUnidade")),
        "unidade": _texto(unidade.get("nomeUnidade")),
        "uf": _texto(unidade.get("ufSigla")),
        "ibge": _texto(unidade.get("codigoIbge")),
        "municipio": _texto(unidade.get("municipioNome")),
        "processo": _texto(item.get("processo")),
        "modalidade": None,
        "modalidade_nome": None,
        "modo_disputa": None,
        "amparo_legal": None,
        "registro_preco": None,
        "permite_adesao": None,
        "objeto": _texto(item.get("objetoContrato")),
        "valor_estimado": _valor(item.get("valorInicial")),
        "valor_final": _valor(item.get("valorGlobal")),
        "fornecedor_cnpj": _texto(item.get("niFornecedor")) if empresa else None,
        "fornecedor": _texto(item.get("nomeRazaoSocialFornecedor")) if empresa else None,
        "assinada_em": _dia(item.get("dataAssinatura")),
        "vigencia_inicio": _dia(item.get("dataVigenciaInicio")),
        "vigencia_fim": _dia(item.get("dataVigenciaFim")),
        "situacao": None,
        "cancelada": 0,
        "publicada_em": compra._hora(item.get("dataPublicacaoPncp")),
        "abre_em": None,
        "encerra_em": None,
        "plataforma": _texto(item.get("usuarioNome")),
        "link_origem": None,
        "documento_url": None,
        "chave_compra": _texto(item.get("numeroControlePncpCompra")),
        "link_fonte": (PAGINA_CONTRATO.format(cnpj=cnpj, ano=ano, sequencial=sequencial)
                       if cnpj and ano is not None and sequencial is not None else None),
        "tipo": _texto((item.get("tipoContrato") or {}).get("nome")),
        "numero_da_compra": None,  # só a compra tem o número que o órgão deu e a hora de atualização no portal (migração 0030)
        "atualizada_no_portal_em": None,
    }


def linhas_contratos(itens: list[dict], campo_hora: str, uf: str | None = None) -> list[dict]:
    """Uma linha por contrato com número de controle, e a última leitura de um número repetido vale.

    A regra do órgão é a da leitura de compras: o Brasil inteiro, ou só a UF da configuração. Na compra a UF vai na
    consulta. A lista de contratos não tem esse filtro, e por isso o corte por UF acontece aqui."""
    por_chave: dict[str, dict] = {}
    for item in itens:
        if not item.get("numeroControlePNCP"):
            continue
        nova = linha_contrato(item, campo_hora)
        if uf and nova["uf"] != uf:
            continue
        por_chave[nova["chave_origem"]] = nova
    return list(por_chave.values())


def leitura_contratos(dia: str, total_fonte: int | None) -> dict:
    """A linha do registro de leitura de um dia da lista de contratos, que não separa por modalidade."""
    iso = dia_iso(dia)
    return {"fonte": FONTE, "lista": LISTA_CONTRATOS, "pedaco": iso, "etapa": ETAPA_CONTRATO, "modalidade": None,
            "dia": iso, "total_fonte": total_fonte}


def dia_iso(dia: str) -> str:
    """O dia AAAAMMDD do PNCP como AAAA-MM-DD, a forma do registro de leitura."""
    return f"{dia[:4]}-{dia[4:6]}-{dia[6:8]}"


def leitura(dia: str, modalidade: int, total_fonte: int | None) -> dict:
    """A linha do registro de leitura de um dia da lista de compras: o que o PNCP disse ter naquele dia."""
    iso = dia_iso(dia)
    return {"fonte": FONTE, "lista": lista_de(modalidade), "pedaco": iso, "etapa": ETAPA, "modalidade": modalidade,
            "dia": iso, "total_fonte": total_fonte}


class BancoLambda:
    """Chama as operações publicacoes.gravar, leituras.gravar e leituras.ler da Lambda banco."""

    def __init__(self, cliente_lambda, funcao: str, marcar: bool = True, dormir=None) -> None:
        self.cliente = cliente_lambda
        self.funcao = funcao
        self.dormir = dormir  # a pausa antes de repetir a chamada que estourou o tempo, trocada pelo teste
        self.marcar = marcar  # a chave CARGA_GRAVA_MARCA do laço: desligada, a Lambda banco grava sem marca de produto
        self.marca = {"gravadas": 0, "lotes_com_falha": 0, "publicacoes_sem_marca": 0, "erro": None}
        self.banco_sem_as_colunas_novas = False  # a função do banco ainda é a de antes da migração 0030 (ver gravar_publicacoes)

    def _pedir(self, pedido: dict) -> dict:
        # A função que estoura o limite de tempo dela ganha nova chamada (compra.pedir), e as outras recusas não.
        gravou, resultado = compra.pedir(self.cliente, self.funcao, pedido, self.dormir)
        if not gravou:
            raise PublicacaoNaoGravada(f"a Lambda {self.funcao} recusou {pedido['op']}: {resultado}")
        return resultado

    def _pedir_sem_as_colunas_novas_se_o_banco_for_o_antigo(self, pedido: dict) -> dict:
        """Na publicação (.github/workflows/publica.yml), o terraform apply troca a imagem do laço e da reserva (passo
        "terraform apply") antes da migração 0030 e antes do pacote novo da função do banco ("pacote novo na função do
        banco"). Nessa janela a função antiga recusa as duas colunas novas ("campos desconhecidos"). Quando a recusa é
        exatamente essa, o lote vai de novo sem numero_da_compra e atualizada_no_portal_em, e o resto da rodada já manda
        sem elas. Nenhuma outra recusa é repetida, e depois do pacote novo a rodada seguinte volta a mandar as duas."""
        novas = COLUNAS_DA_MIGRACAO_0030
        if self.banco_sem_as_colunas_novas:
            pedido = {**pedido, "publicacoes": [{k: v for k, v in item.items() if k not in novas} for item in pedido["publicacoes"]]}
        try:
            return self._pedir(pedido)
        except PublicacaoNaoGravada as erro:
            if self.banco_sem_as_colunas_novas or "campos desconhecidos" not in str(erro) or not any(c in str(erro) for c in novas):
                raise
            self.banco_sem_as_colunas_novas = True
            print(json.dumps({"banco": "sem_as_colunas_da_0030", "funcao": self.funcao}), file=sys.stderr, flush=True)
            sem = {**pedido, "publicacoes": [{k: v for k, v in item.items() if k not in novas} for item in pedido["publicacoes"]]}
            return self._pedir(sem)

    def gravar_publicacoes(self, lista: list[dict]) -> int:
        """Grava em lotes e devolve quantas publicações entraram. A marca de produto que falha num lote não impede a
        gravação dele: a Lambda banco grava as publicações e devolve o erro, que entra na conta de resumo_da_marca."""
        gravadas = 0
        for inicio in range(0, len(lista), LOTE):
            pedido = {"op": "publicacoes.gravar", "publicacoes": lista[inicio:inicio + LOTE]}
            if not self.marcar:
                pedido["marcar"] = False  # o campo só vai com a chave desligada, e ligado o pedido é o de sempre
            resultado = self._pedir_sem_as_colunas_novas_se_o_banco_for_o_antigo(pedido)
            gravadas += int(resultado["gravadas"])
            self.marca["gravadas"] += int(resultado.get("marcas") or 0)
            if resultado.get("erro_marca"):
                self.marca["lotes_com_falha"] += 1
                self.marca["publicacoes_sem_marca"] += int(resultado["gravadas"])
                self.marca["erro"] = str(resultado["erro_marca"])
        return gravadas

    def resumo_da_marca(self) -> dict:
        """A conta da marca de produto na rodada: se a chave está ligada, quantas marcas saíram, quantos lotes ficaram
        sem marca por falha, quantas publicações eles tinham e o último erro."""
        return {"ligada": self.marcar, **self.marca}

    def gravar_leituras(self, lista: list[dict]) -> list[dict]:
        return list(self._pedir({"op": "leituras.gravar", "leituras": lista})["leituras"]) if lista else []

    def ler_leituras(self, fonte: str, lista: str, desde: str) -> list[dict]:
        return list(self._pedir({"op": "leituras.ler", "fonte": fonte, "lista": lista, "desde": desde})["leituras"])

    def consultar(self, sql: str) -> dict:
        """Uma consulta só de leitura pela operação consulta.ler da Lambda banco. Devolve colunas e linhas."""
        return self._pedir({"op": "consulta.ler", "sql": sql})


class BancoMemoria:
    """O banco do teste e da rodada local: guarda as publicações e o registro em dicionários, com a mesma contagem."""

    def __init__(self, agora: str = "2026-12-08T10:00:00-03:00") -> None:
        self.publicacoes: dict[tuple[str, str], dict] = {}
        self.leituras: dict[tuple[str, str, str], dict] = {}
        self.agora = agora  # a hora que o banco escreveria, trocada pelo teste

    def gravar_publicacoes(self, lista: list[dict]) -> int:
        for item in lista:
            self.publicacoes[(item["fonte"], item["chave_origem"])] = item
        return len(lista)

    def _contar(self, item: dict) -> int:
        seguinte = (date.fromisoformat(item["dia"]) + timedelta(days=1)).isoformat()
        return sum(
            1 for p in self.publicacoes.values()
            if p["fonte"] == item["fonte"] and p["etapa"] == item["etapa"]
            and (item["modalidade"] is None or p["modalidade"] == item["modalidade"])
            and p["publicada_em"] is not None and item["dia"] <= p["publicada_em"] < seguinte
        )

    def gravar_leituras(self, lista: list[dict]) -> list[dict]:
        gravadas = []
        for item in lista:
            chave = (item["fonte"], item["lista"], item["pedaco"])
            anterior = self.leituras.get(chave)
            nova = {**item, "total_gravado": self._contar(item),
                    "primeira_leitura_em": anterior["primeira_leitura_em"] if anterior else self.agora,
                    "lido_em": self.agora}
            self.leituras[chave] = nova
            gravadas.append(dict(nova))
        return gravadas

    def ler_leituras(self, fonte: str, lista: str, desde: str) -> list[dict]:
        achadas = [dict(l) for l in self.leituras.values()
                   if l["fonte"] == fonte and l["lista"] == lista and l["dia"] >= desde]
        return sorted(achadas, key=lambda l: l["dia"])
