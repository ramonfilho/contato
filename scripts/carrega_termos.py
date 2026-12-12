#!/usr/bin/env python3
"""Carrega no catálogo de produtos os termos de busca medidos e os produtos que faltavam (08/12/2026).

    python3 scripts/carrega_termos.py --notas <notas.json> --produtos <termos.json> [--variantes <olha.py>]
                                      [--catalogo instancias/produtos.toml] [--refazer]

Entrada: três arquivos da medição de 08/12/2026, que moram fora do repositório, e o catálogo.
- notas: o JSON com a chave "sugestao", que traz por programa {termo: [veredito, motivo]}. O veredito é "fica",
  "fica com condição" ou "sai", e é sugestão de agente.
- produtos: o JSON com a lista dos 27 produtos medidos (k, nome, comprador e fonte de cada um).
- variantes: o programa de leitura da medição, de onde sai o dicionário VARIANTES (plural e outras formas de escrever
  o mesmo termo). Sem ele os termos entram só com a forma principal.
O que acontece:
1- o produto medido que não está no catálogo vira um bloco [produtos.<id>] com venda = false, que a venda por mensagem
   não enxerga (config.produtos) e a captação enxerga (config.produtos_da_captacao);
2- cada termo vira um item [[produtos.<id>.termos]] com o veredito, o motivo escrito na medição e conferido = false,
   porque nenhum veredito foi conferido pelo Ramon;
3- a condição dos termos "fica com condição" está escrita em prosa no motivo. A tabela CONDICOES guarda a leitura dela
   em dado (palavra acompanhante, palavra que exclui e tipo de evidência), e o programa só aceita palavra que está
   escrita no motivo do próprio termo, ou no motivo do termo que ele cita como "a mesma condição";
4- os programas de SEM_TERMO ficam sem termo no catálogo, e o programa confere que nenhum termo deles passou.
Saída: o trecho gerado entra no fim do catálogo, entre as duas linhas de marca. Com o trecho já escrito o programa
para, para não apagar veredito editado, e só --refazer troca o trecho inteiro.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import tomllib
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
INICIO = "# ==== INÍCIO DO TRECHO GERADO por scripts/carrega_termos.py: produtos da captação e termos de busca ===="
FIM = "# ==== FIM DO TRECHO GERADO por scripts/carrega_termos.py ===="
VEREDITO = {"fica": "entra", "fica com condição": "entra_com_condicao", "sai": "nao_entra"}
# O programa da medição que tem outro identificador no catálogo. A ata fica no identificador que já existe, porque ele
# não muda depois que existe oportunidade com ele, e a redação legislativa ganha um bloco novo.
IDENTIFICADOR = {"ata": "ata_legislativa", "redacao": "redacao_legislativa"}
SEM_TERMO = ("crm", "repositorio")  # CRM para vereadores e Repositório de propostas
# Só o produto novo passa por aqui, e os 14 novos são de Câmara. O consórcio de cidades recebe todo produto do catálogo
# desde 11/12/2026, então o bloco novo já nasce com ele.
COMPRADOR = {"Câmara": ["camara", "consorcio"]}

# A leitura da condição de cada termo "fica com condição". acompanhantes: uma delas precisa estar no objeto.
# excluem: nenhuma pode estar. evidencia: o tipo que a marca copia. mesma: o termo cujo motivo traz a condição.
CONDICOES: dict[tuple[str, str], dict] = {
    ("atendimento", "assistente virtual"): {"acompanhantes": ["atendimento", "WhatsApp"]},
    ("atendimento", "atendimento digital"): {"acompanhantes": ["chatbot", "WhatsApp"]},
    ("camara", "assistente virtual"): {"acompanhantes": ["atendimento", "WhatsApp"],
                                       "mesma": ("atendimento", "assistente virtual")},
    ("central_voz", "unidade de resposta audível"): {"evidencia": "sem_ia"},
    ("central_voz", "URA"): {"evidencia": "sem_ia", "mesma": ("central_voz", "unidade de resposta audível")},
    ("ouvidoria", "ouvidoria"): {"acompanhantes": ["sistema", "software", "licença"]},
    ("ouvidoria", "serviço de informação ao cidadão"): {"evidencia": "pacote"},
    ("ouvidoria", "e-SIC"): {"evidencia": "pacote"},
    ("ouvidoria", "sistema de ouvidoria"): {"evidencia": "pacote"},
    ("contribuinte", "portal do contribuinte"): {"evidencia": "pacote"},
    ("plataforma_contribuinte", "cobrança administrativa"): {"evidencia": "servico_de_gente"},
    ("saae", "agência virtual"): {"evidencia": "pacote"},
    ("rpps", "portal do segurado"): {"evidencia": "pacote"},
    ("transitolandia", "educação para o trânsito"): {"acompanhantes": ["circuito", "minicidade", "escolinha"]},
    ("protocolo", "processo administrativo eletrônico"): {"acompanhantes": ["sistema", "aplicativo", "licença"]},
    ("protocolo", "tramitação eletrônica"): {"acompanhantes": ["sistema", "plataforma", "licença"]},
    ("assistente_servidor", "assistente jurídico"): {"acompanhantes": ["inteligência artificial"]},
    ("assistente_servidor", "documentos legislativos"): {"acompanhantes": ["inteligência artificial"]},
    ("assistente_servidor", "IA generativa"): {"acompanhantes": ["licença", "assistente"]},
    ("assistente_servidor", "Copilot"): {"evidencia": "pacote"},
    ("processo_legislativo", "sistema legislativo"): {"evidencia": "pacote"},
    ("processo_legislativo", "SAPL"): {"excluem": ["notebook", "tablet", "aquisição de equipamento"]},
    ("processo_legislativo", "sistema de apoio ao processo legislativo"): {
        "excluem": ["notebook", "tablet", "aquisição de equipamento"], "mesma": ("processo_legislativo", "SAPL")},
    ("site", "sítio eletrônico"): {"acompanhantes": ["hospedagem", "manutenção", "desenvolvimento"]},
    ("hospedagem", "hospedagem em nuvem"): {"evidencia": "pacote"},
    ("email", "correio eletrônico"): {"acompanhantes": ["hospedagem", "contas", "serviço de"]},
    ("participacao", "participação cidadã"): {"acompanhantes": ["plataforma", "portal", "sistema"]},
    ("gabinete", "gestão de gabinete"): {"acompanhantes": ["software", "sistema"]},
    ("automacao", "automação de processos"): {"excluem": ["licitatório"]},
}
# O trecho do motivo que sustenta cada tipo de evidência fora do "especifico".
PROVA_DA_EVIDENCIA = {"pacote": ("prioridade menor", "módulo"), "sem_ia": ("sem IA",),
                      "servico_de_gente": ("feito por empresa",)}


class CargaInvalida(ValueError):
    """Arquivo de medição fora do que o programa espera, ou condição que o motivo do termo não sustenta."""


def _plano(texto: str) -> str:
    sem = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in sem if unicodedata.category(c) != "Mn")


def variantes_do_programa(caminho: Path | None) -> dict[str, list[str]]:
    """O dicionário VARIANTES do programa de leitura da medição, lido do texto do programa sem rodar nada dele."""
    if caminho is None:
        return {}
    for no in ast.walk(ast.parse(caminho.read_text(encoding="utf-8"))):
        if isinstance(no, ast.Assign) and any(getattr(alvo, "id", "") == "VARIANTES" for alvo in no.targets):
            return ast.literal_eval(no.value)
    raise CargaInvalida(f"{caminho}: sem o dicionario VARIANTES")


def conferir_condicoes(sugestao: dict) -> None:
    """Todo termo com condição tem leitura em CONDICOES, e toda palavra da leitura está escrita no motivo."""
    com_condicao = {(programa, termo) for programa, termos in sugestao.items()
                    for termo, (veredito, _) in termos.items() if veredito == "fica com condição"}
    if com_condicao != set(CONDICOES):
        raise CargaInvalida(f"CONDICOES e os termos com condicao nao batem: {sorted(com_condicao ^ set(CONDICOES))}")
    for (programa, termo), leitura in CONDICOES.items():
        origem_programa, origem_termo = leitura.get("mesma", (programa, termo))
        motivo = _plano(sugestao[origem_programa][origem_termo][1])
        for palavra in (*leitura.get("acompanhantes", ()), *leitura.get("excluem", ())):
            if _plano(palavra) not in motivo:
                raise CargaInvalida(f"{programa}/{termo}: a palavra {palavra!r} nao esta no motivo do termo")
        provas = PROVA_DA_EVIDENCIA.get(leitura.get("evidencia", ""), ())
        if provas and not any(_plano(prova) in motivo for prova in provas):
            raise CargaInvalida(f"{programa}/{termo}: o motivo nao sustenta a evidencia {leitura['evidencia']!r}")


def _texto(valor) -> str:
    return json.dumps(valor, ensure_ascii=False)


def _lista(valores) -> str:
    return "[" + ", ".join(_texto(valor) for valor in valores) + "]"


def gerar(sugestao: dict, medidos: list[dict], catalogo: dict, variantes: dict[str, list[str]]) -> str:
    """O trecho do catálogo: os blocos dos produtos que faltam e os termos de cada produto, na ordem da medição."""
    conferir_condicoes(sugestao)
    linhas = [INICIO,
              "# Gerado da medição de 08/12/2026. Daqui para baixo o arquivo se edita à mão, e o cabeçalho explica os campos.",
              ""]
    novos = 0
    for produto in medidos:
        ident = IDENTIFICADOR.get(produto["k"], produto["k"])
        if ident in catalogo:
            continue
        if produto["comprador"] not in COMPRADOR:
            raise CargaInvalida(f"{ident}: comprador {produto['comprador']!r} sem leitura para produto novo")
        linhas += [f"[produtos.{ident}]", f"nome = {_texto(produto['nome'])}",
                   f"quem_compra = {_lista(COMPRADOR[produto['comprador']])}", "venda = false",
                   f"origem = {_texto(produto['fonte'])}", ""]
        novos += 1
    total = 0
    for produto in medidos:
        programa = produto["k"]
        ident = IDENTIFICADOR.get(programa, programa)
        termos = sugestao.get(programa, {})
        if programa in SEM_TERMO:
            passou = [termo for termo, (veredito, _) in termos.items() if veredito != "sai"]
            if passou:
                raise CargaInvalida(f"{programa} fica sem termo, mas a medicao sugere {passou}")
            linhas += [f"# {produto['nome']} ({ident}): sem termo. Nenhum dos {len(termos)} termos medidos passou.", ""]
            continue
        linhas.append(f"# {produto['nome']} ({ident})")
        for termo, (veredito, motivo) in termos.items():
            leitura = CONDICOES.get((programa, termo), {})
            linhas += [f"[[produtos.{ident}.termos]]", f"termo = {_texto(termo)}"]
            if variantes.get(termo):
                linhas.append(f"variantes = {_lista(variantes[termo])}")
            linhas.append(f"veredito = {_texto(VEREDITO[veredito])}")
            if veredito != "sai":
                linhas.append(f"evidencia = {_texto(leitura.get('evidencia', 'especifico'))}")
            for campo in ("acompanhantes", "excluem"):
                if leitura.get(campo):
                    linhas.append(f"{campo} = {_lista(leitura[campo])}")
            linhas += ["conferido = false", f"motivo = {_texto(motivo)}", ""]
            total += 1
    linhas.append(FIM)
    print(f"{novos} produtos novos e {total} termos", file=sys.stderr)
    return "\n".join(linhas) + "\n"


def aplicar(catalogo: Path, trecho: str, refazer: bool) -> None:
    texto = catalogo.read_text(encoding="utf-8")
    if INICIO in texto:
        if not refazer:
            raise CargaInvalida(f"{catalogo} ja tem o trecho gerado. Edite o arquivo, ou use --refazer para trocar o trecho")
        texto = re.sub(re.escape(INICIO) + r".*?" + re.escape(FIM) + r"\n?", "", texto, flags=re.DOTALL)
    novo = texto.rstrip("\n") + "\n\n" + trecho
    tomllib.loads(novo)  # o catálogo com o trecho precisa continuar sendo TOML válido
    catalogo.write_text(novo, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    leitor = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    leitor.add_argument("--notas", type=Path, required=True)
    leitor.add_argument("--produtos", type=Path, required=True)
    leitor.add_argument("--variantes", type=Path)
    leitor.add_argument("--catalogo", type=Path, default=RAIZ / "instancias" / "produtos.toml")
    leitor.add_argument("--refazer", action="store_true")
    args = leitor.parse_args(argv)
    try:
        sugestao = json.loads(args.notas.read_text(encoding="utf-8"))["sugestao"]
        medidos = json.loads(args.produtos.read_text(encoding="utf-8"))
        texto = args.catalogo.read_text(encoding="utf-8")
        sem_trecho = re.sub(re.escape(INICIO) + r".*?" + re.escape(FIM), "", texto, flags=re.DOTALL)
        catalogo = tomllib.loads(sem_trecho).get("produtos", {})
        aplicar(args.catalogo, gerar(sugestao, medidos, catalogo, variantes_do_programa(args.variantes)), args.refazer)
    except CargaInvalida as erro:
        print(f"carga recusada: {erro}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
