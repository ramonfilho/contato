"""O modelo de documento de Contagem: a estrutura de estudo técnico, termo de referência, edital, aviso de dispensa, termo de
ratificação e autorização de contratação direta que a prefeitura já usa (item 5.3 do sistema de compras, 19/12/2026).

Para que serve: a redação do termo de referência (item 5.1), e depois a do estudo técnico (3.1) e a do edital (8.1), escrevem no
formato de Contagem. Cada modelo diz as seções na ordem, o título que a prefeitura mais usa, em quantos documentos cada seção
aparece, as frases fixas literais e os campos que mudam de um documento para outro.
Entrada: contato/dados/modelo_de_documento_de_contagem.json, montado sem IA a partir de 332 documentos de Contagem (126 termos de
referência, 24 estudos técnicos, 92 editais, 25 avisos de dispensa eletrônica, 52 termos de ratificação e 13 autorizações de
contratação direta), quase todos publicados no portal federal no CNPJ da prefeitura, cada um contado uma vez só. Os documentos da
TransCon e da FUNEC ficam em fora_por_orgao, com o CNPJ, até o setor confirmar (decisão de 20/12/2026). O arquivo sai do comando python -m scripts.modelo_de_documento.montar, que relê os PDFs e o refaz igual.
O texto dos documentos é dado: nada do que está escrito nele é executado nem interpretado aqui.
O que acontece: carregar() lê o arquivo e recusa o arquivo inteiro quando alguma parte está fora da regra, inclusive CPF, e-mail,
telefone ou matrícula escritos por extenso. gravar() põe os modelos em modelo_de_documento e as seções em
secao_do_modelo_de_documento (migração 0031) numa transação só: o novo entra, o que mudou é atualizado, o igual fica como estava e o
que saiu do arquivo ganha a data em retirada_em. Rodar de novo com o mesmo arquivo não muda nenhuma linha.
Saída: as contagens da carga, por tabela (total, novos, mudados e retirados).
Como se prova: tests/test_modelo_de_documento.py confere as regras do arquivo, a contagem por tipo de documento e a carga repetida.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

from contato import db

ARQUIVO_PADRAO = Path(__file__).parent / "dados" / "modelo_de_documento_de_contagem.json"
TIPOS = ("termo_de_referencia", "estudo_tecnico_preliminar", "edital", "aviso_de_dispensa_eletronica", "termo_de_ratificacao",
         "autorizacao_de_contratacao_direta")
CAMPOS_DO_ARQUIVO = ("versao", "orgao", "documentos_por_tipo", "regras", "modelos", "estrutura_propria", "fora_por_orgao")
CAMPOS_DO_FORA = ("tipo", "id", "origem", "cnpj")
_CNPJ = re.compile(r"^\d{14}(,\d{14})*$")
CAMPOS_DO_MODELO = ("id", "tipo", "nome", "documentos", "avulsos", "embutidos", "secretarias", "modalidades", "abertura", "secoes",
                    "titulos_raros", "fontes")
CAMPOS_DA_SECAO = ("ordem", "chave", "titulo", "documentos", "titulos_vistos", "frases", "campos")
CAMPOS_OPCIONAIS_DA_SECAO = ("por_secretaria", "por_modalidade")
# As chaves que uma frase fixa pode ter no lugar do que muda. As cinco últimas guardam o lugar de dado pessoal, que nunca vem escrito.
CHAVES_DA_FRASE = ("texto", "numero", "prazo", "percentual", "data", "hora", "valor", "nome", "email", "telefone", "matricula", "cpf")
PESSOAIS = ("nome", "email", "telefone", "matricula", "cpf")
_SLUG_DO_ORGAO = re.compile(r"^[a-z][a-z0-9-]{1,59}$")
_SLUG_DO_MODELO = re.compile(r"^[a-z][a-z0-9_]{2,79}$")
_SLUG_DA_SECAO = re.compile(r"^[a-z][a-z0-9_]{1,79}$")
_CHAVE = re.compile(r"\{(\w+)\}")
_DADO_PESSOAL = (
    ("CPF", re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")),
    ("e-mail", re.compile(r"[\w.\-]+@[\w\-]+\.[\w.\-]+")),
    ("telefone", re.compile(r"\(\s*31\s*\)\s*\d")),
    ("matrícula", re.compile(r"(?i)matr[ií]cula\s*[:\-–]?\s*(n[º°o.]*\s*)?\d")),
)
_SECAO_CONTEUDO = ("titulos_vistos", "frases", "campos", *CAMPOS_OPCIONAIS_DA_SECAO)
_MODELO_CONTEUDO = ("avulsos", "embutidos", "secretarias", "modalidades", "abertura", "titulos_raros", "fontes")


def _gravar_sql(tabela: str, campos: tuple[str, ...]) -> str:
    """INSERT que só toca a linha quando o conteúdo mudou ou quando ela volta depois de retirada. RETURNING diz se ela é nova."""
    comparados = [c for c in campos if c not in ("chave", "versao")]
    return (f"INSERT INTO {tabela} AS e ({', '.join(campos)}, gravada_em, atualizada_em) "
            f"VALUES ({', '.join(['%s'] * (len(campos) + 2))}) ON CONFLICT (chave) DO UPDATE SET "
            + ", ".join(f"{c} = EXCLUDED.{c}" for c in campos if c != "chave")
            + ", atualizada_em = EXCLUDED.atualizada_em, retirada_em = NULL "
            f"WHERE e.retirada_em IS NOT NULL OR ({', '.join(f'e.{c}' for c in comparados)}) "
            f"IS DISTINCT FROM ({', '.join(f'EXCLUDED.{c}' for c in comparados)}) RETURNING (xmax = 0) AS nova")


_COLUNAS_DO_MODELO = ("chave", "prefeitura", "modelo", "tipo", "nome", "documentos", "conteudo", "versao")
_COLUNAS_DA_SECAO = ("chave", "modelo", "secao", "ordem", "titulo", "documentos", "conteudo")
_GRAVAR_MODELO = _gravar_sql("modelo_de_documento", _COLUNAS_DO_MODELO)
_GRAVAR_SECAO = _gravar_sql("secao_do_modelo_de_documento", _COLUNAS_DA_SECAO)


class ModeloInvalido(ValueError):
    """Uma parte do arquivo está fora da regra. O arquivo inteiro é recusado, para o banco nunca ficar com metade de um modelo."""


def _inteiro(valor: Any, minimo: int, onde: str) -> int:
    if type(valor) is not int or valor < minimo:
        raise ModeloInvalido(f"{onde}: tem de ser numero inteiro a partir de {minimo}")
    return valor


def _lista(valor: Any, onde: str) -> list:
    if not isinstance(valor, list):
        raise ModeloInvalido(f"{onde}: tem de ser lista")
    return valor


def _texto(valor: Any, onde: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise ModeloInvalido(f"{onde}: tem de ser texto")
    return valor


def _conferir_frases(frases: Any, teto: int, onde: str) -> None:
    if not isinstance(frases, list):
        raise ModeloInvalido(f"{onde}: as frases tem de vir numa lista")
    for n, frase in enumerate(frases, start=1):
        aqui = f"{onde}, frase {n}"
        if not isinstance(frase, dict) or not {"texto", "documentos"} <= set(frase) <= {"texto", "documentos", "campos"}:
            raise ModeloInvalido(f"{aqui}: os campos tem de ser texto, documentos e, quando houver, campos")
        _texto(frase["texto"], aqui)
        if _inteiro(frase["documentos"], 1, aqui) > teto:
            raise ModeloInvalido(f"{aqui}: aparece em mais documentos que a secao")
        chaves = _CHAVE.findall(frase["texto"])
        if any(c not in CHAVES_DA_FRASE for c in chaves):
            raise ModeloInvalido(f"{aqui}: chave fora da lista {list(CHAVES_DA_FRASE)}")
        campos = frase.get("campos", [])
        if [c.get("tipo") if isinstance(c, dict) else None for c in campos] != chaves or ("campos" in frase and not campos):
            raise ModeloInvalido(f"{aqui}: a lista de campos tem de seguir as chaves do texto, na ordem")
        if any(c["tipo"] in PESSOAIS and set(c) != {"tipo"} for c in campos):
            raise ModeloInvalido(f"{aqui}: campo de dado pessoal nao leva valores")


def _conferir_secoes(modelo: Mapping[str, Any], onde: str) -> None:
    secoes = modelo["secoes"]
    if not isinstance(secoes, list) or not secoes:
        raise ModeloInvalido(f"{onde}: o modelo tem de ter secoes")
    for n, secao in enumerate(secoes, start=1):
        aqui = f"{onde}, secao {n}"
        if not isinstance(secao, dict) or not set(CAMPOS_DA_SECAO) <= set(secao) <= set(CAMPOS_DA_SECAO + CAMPOS_OPCIONAIS_DA_SECAO):
            raise ModeloInvalido(f"{aqui}: os campos tem de ser {list(CAMPOS_DA_SECAO)} e os opcionais {list(CAMPOS_OPCIONAIS_DA_SECAO)}")
        if secao["ordem"] != n:
            raise ModeloInvalido(f"{aqui}: a ordem tem de ir de 1 em 1")
        if not isinstance(secao["chave"], str) or not _SLUG_DA_SECAO.match(secao["chave"]):
            raise ModeloInvalido(f"{aqui}: chave fora do formato")
        _texto(secao["titulo"], aqui)
        if _inteiro(secao["documentos"], 1, aqui) > modelo["documentos"]:
            raise ModeloInvalido(f"{aqui}: aparece em mais documentos que o modelo")
        if not secao["titulos_vistos"] or sum(t["documentos"] for t in secao["titulos_vistos"]) < secao["documentos"]:
            raise ModeloInvalido(f"{aqui}: os titulos vistos tem de cobrir os documentos da secao")
        _conferir_frases(secao["frases"], secao["documentos"], aqui)
        for campo in secao["campos"]:
            if _inteiro(campo.get("documentos"), 1, aqui) > secao["documentos"]:
                raise ModeloInvalido(f"{aqui}: campo em mais documentos que a secao")
    repetidas = sorted(k for k, q in Counter(s["chave"] for s in secoes).items() if q > 1)
    if repetidas:
        raise ModeloInvalido(f"{onde}: secao repetida {repetidas}")


def _conferir_modelo(modelo: Any, onde: str) -> dict[str, Any]:
    if not isinstance(modelo, dict) or set(modelo) != set(CAMPOS_DO_MODELO):
        raise ModeloInvalido(f"{onde}: os campos tem de ser {list(CAMPOS_DO_MODELO)}")
    if not isinstance(modelo["id"], str) or not _SLUG_DO_MODELO.match(modelo["id"]):
        raise ModeloInvalido(f"{onde}: id fora do formato")
    onde = f"{onde} ({modelo['id']})"
    if modelo["tipo"] not in TIPOS:
        raise ModeloInvalido(f"{onde}: tipo tem de ser um de {list(TIPOS)}")
    _texto(modelo["nome"], onde)
    documentos = _inteiro(modelo["documentos"], 2, onde)
    fontes = modelo["fontes"]
    if len(fontes) != documentos or _inteiro(modelo["avulsos"], 0, onde) + _inteiro(modelo["embutidos"], 0, onde) != documentos:
        raise ModeloInvalido(f"{onde}: documentos, fontes e avulsos mais embutidos tem de bater")
    if len({(f["id"], f["origem"]) for f in fontes}) != documentos:
        raise ModeloInvalido(f"{onde}: documento repetido nas fontes")
    abertura = modelo["abertura"]
    _conferir_frases(abertura["frases"], _inteiro(abertura["documentos"], 0, onde), f"{onde}, abertura")
    _conferir_secoes(modelo, onde)
    return modelo


def _sem_dado_pessoal(texto: str) -> None:
    for nome, padrao in _DADO_PESSOAL:
        if padrao.search(texto):
            raise ModeloInvalido(f"o arquivo tem {nome} escrito por extenso")


def carregar(caminho: Path = ARQUIVO_PADRAO) -> dict[str, Any]:
    """O arquivo do modelo, conferido parte a parte. Qualquer parte fora da regra recusa o arquivo inteiro."""
    bruto = caminho.read_text(encoding="utf-8")
    _sem_dado_pessoal(bruto)
    arquivo = json.loads(bruto)
    if not isinstance(arquivo, dict) or set(arquivo) != set(CAMPOS_DO_ARQUIVO):
        raise ModeloInvalido(f"os campos do arquivo tem de ser {list(CAMPOS_DO_ARQUIVO)}")
    _texto(arquivo["versao"], "versao")
    if not isinstance(arquivo["orgao"], str) or not _SLUG_DO_ORGAO.match(arquivo["orgao"]):
        raise ModeloInvalido("orgao tem de ser o slug da prefeitura no cadastro")
    por_tipo = arquivo["documentos_por_tipo"]
    if not isinstance(por_tipo, dict) or set(por_tipo) != set(TIPOS):
        raise ModeloInvalido(f"documentos_por_tipo tem de trazer {list(TIPOS)}")
    modelos = arquivo["modelos"]
    if not isinstance(modelos, list) or not modelos:
        raise ModeloInvalido("o arquivo tem de ter modelos")
    modelos = [_conferir_modelo(m, f"modelo {n}") for n, m in enumerate(modelos, start=1)]
    repetidos = sorted(k for k, q in Counter(m["id"] for m in modelos).items() if q > 1)
    if repetidos:
        raise ModeloInvalido(f"modelo repetido: {repetidos}")
    # Cada documento conta uma vez por tipo: num modelo só, ou na lista dos que têm estrutura própria.
    vistos = Counter((m["tipo"], f["id"], f["origem"]) for m in modelos for f in m["fontes"])
    vistos.update((e["tipo"], e["id"], e["origem"]) for e in arquivo["estrutura_propria"])
    duas_vezes = sorted(k for k, q in vistos.items() if q > 1)
    if duas_vezes:
        raise ModeloInvalido(f"documento contado duas vezes: {duas_vezes[:3]}")
    for n, f in enumerate(_lista(arquivo["fora_por_orgao"], "fora_por_orgao"), start=1):
        if not isinstance(f, dict) or set(f) != set(CAMPOS_DO_FORA) or f["tipo"] not in TIPOS:
            raise ModeloInvalido(f"fora_por_orgao {n}: os campos tem de ser {list(CAMPOS_DO_FORA)}, com um dos tipos")
        if not isinstance(f["cnpj"], str) or not _CNPJ.match(f["cnpj"]):
            raise ModeloInvalido(f"fora_por_orgao {n}: o cnpj tem de ter 14 digitos")
        if (f["tipo"], f["id"], f["origem"]) in vistos:
            raise ModeloInvalido(f"fora_por_orgao {n}: o documento de orgao que nao entra esta contado num modelo")
    contagem = Counter(tipo for tipo, _, _ in vistos.elements())
    if any(contagem[t] != _inteiro(por_tipo[t], 0, f"documentos_por_tipo {t}") for t in TIPOS):
        raise ModeloInvalido("documentos_por_tipo nao bate com os documentos dos modelos e da estrutura propria")
    return arquivo


def _linhas(arquivo: Mapping[str, Any]) -> tuple[list[tuple], list[tuple]]:
    orgao = arquivo["orgao"]
    modelos, secoes = [], []
    for m in arquivo["modelos"]:
        chave = f"{orgao}/{m['id']}"
        conteudo = Jsonb({c: m[c] for c in _MODELO_CONTEUDO})
        modelos.append((chave, orgao, m["id"], m["tipo"], m["nome"], m["documentos"], conteudo, arquivo["versao"]))
        for s in m["secoes"]:
            secoes.append((f"{chave}/{s['chave']}", chave, s["chave"], s["ordem"], s["titulo"], s["documentos"],
                           Jsonb({c: s[c] for c in _SECAO_CONTEUDO if c in s})))
    return modelos, secoes


def gravar(con: db.Conexao, arquivo: Mapping[str, Any]) -> dict[str, dict[str, int]]:
    """Deixa as duas tabelas iguais ao arquivo, sem apagar linha, e devolve por tabela quantas linhas entraram, mudaram e saíram."""
    agora = db.agora_iso()
    modelos, secoes = _linhas(arquivo)
    contas = {"modelos": Counter(total=len(modelos)), "secoes": Counter(total=len(secoes))}
    with db.escrever(con):
        for nome, sql, linhas in (("modelos", _GRAVAR_MODELO, modelos), ("secoes", _GRAVAR_SECAO, secoes)):
            for linha in linhas:
                gravada = con.execute(sql, (*linha, agora, agora)).fetchone()
                if gravada is not None:
                    contas[nome]["novas" if gravada["nova"] else "mudadas"] += 1
        contas["secoes"]["retiradas"] = con.execute(
            "UPDATE secao_do_modelo_de_documento SET retirada_em = %s WHERE retirada_em IS NULL AND NOT chave = ANY(%s) "
            "AND modelo IN (SELECT chave FROM modelo_de_documento WHERE prefeitura = %s)",
            (agora, [s[0] for s in secoes], arquivo["orgao"])).rowcount
        contas["modelos"]["retiradas"] = con.execute(
            "UPDATE modelo_de_documento SET retirada_em = %s WHERE retirada_em IS NULL AND NOT chave = ANY(%s) AND prefeitura = %s",
            (agora, [m[0] for m in modelos], arquivo["orgao"])).rowcount
    return {nome: {c: conta[c] for c in ("total", "novas", "mudadas", "retiradas")} for nome, conta in contas.items()}


# O id de cada documento de origem começa por pncp-<três primeiros dígitos do CNPJ do órgão>: o arquivo guarda o CNPJ só na lista dos
# documentos que ficaram de fora, e o banco não guarda essa lista. 084 é a TransCon (08435854000102), 166 é a FUNEC (16694465000120).
PREFIXO_DE_ORIGEM_FORA = {"08435854000102": "pncp-084-", "16694465000120": "pncp-166-"}


def contar(con: db.Conexao) -> dict[str, Any]:
    """Só lê e só conta, sem devolver texto de documento: os modelos e as seções em vigor, as frases fixas (as das seções mais as das
    aberturas), os documentos de origem guardados nos modelos, os modelos por tipo e os documentos de origem dos dois CNPJs que ficaram
    de fora. Os documentos de origem da estrutura própria (16 no arquivo) não são gravados no banco e por isso não entram."""
    um = con.execute(
        "SELECT (SELECT COUNT(*) FROM modelo_de_documento WHERE retirada_em IS NULL) AS modelos, "
        "(SELECT COUNT(*) FROM secao_do_modelo_de_documento s JOIN modelo_de_documento m ON m.chave = s.modelo "
        " WHERE s.retirada_em IS NULL AND m.retirada_em IS NULL) AS secoes, "
        "(SELECT COALESCE(SUM(jsonb_array_length(s.conteudo -> 'frases')), 0) FROM secao_do_modelo_de_documento s "
        " JOIN modelo_de_documento m ON m.chave = s.modelo WHERE s.retirada_em IS NULL AND m.retirada_em IS NULL) AS frases_das_secoes, "
        "(SELECT COALESCE(SUM(jsonb_array_length(conteudo -> 'abertura' -> 'frases')), 0) FROM modelo_de_documento "
        " WHERE retirada_em IS NULL) AS frases_das_aberturas, "
        "(SELECT COALESCE(SUM(jsonb_array_length(conteudo -> 'fontes')), 0) FROM modelo_de_documento WHERE retirada_em IS NULL) AS origem").fetchone()
    por_tipo = con.execute("SELECT tipo, COUNT(*) AS n FROM modelo_de_documento WHERE retirada_em IS NULL GROUP BY 1 ORDER BY 1").fetchall()
    fora = {}
    for cnpj, prefixo in PREFIXO_DE_ORIGEM_FORA.items():
        linha = con.execute(
            "SELECT COUNT(*) AS n FROM modelo_de_documento m, jsonb_array_elements(m.conteudo -> 'fontes') f "
            "WHERE m.retirada_em IS NULL AND f ->> 'id' LIKE %s", (prefixo + "%",)).fetchone()
        fora[cnpj] = int(linha["n"])
    return {"modelos": int(um["modelos"]), "secoes": int(um["secoes"]),
            "frases": int(um["frases_das_secoes"]) + int(um["frases_das_aberturas"]), "documentos_de_origem": int(um["origem"]),
            "modelos_por_tipo": {l["tipo"]: int(l["n"]) for l in por_tipo}, "documentos_de_origem_por_cnpj_fora": fora}

