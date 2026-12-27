"""As 116 exigências de edital e as 21 de contrato que uma passada do modelo tinha marcado como de outra situação, relidas uma a uma contra a Lei 14.133/2021 e os decretos de Contagem.

VALEM liga cada exigência ao fato que a faz valer (o "se") e às palavras do texto padrão que respondem por ela. FORA diz por que ela nunca vale num pregão de material, de serviço ou de
registro de preços. `aplicar` grava as duas em contato/dados/exigencias_no_edital.json. Uso: python -m scripts.edital.exigencias_relidas [--lista ARQUIVO]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from contato import edital_conferencia as confere

L, D846, D855, D902, D973, D1365 = "lei-14133-2021-art-", "decreto-846-2023-art-", "decreto-855-2023-art-", "decreto-902-2023-art-", "decreto-973-2023-art-", "decreto-1365-2024-art-"
AMOSTRA, CONSORCIO = "apresentará a amostra, ou se submeterá ao exame de conformidade ou à prova de conceito", "Será admitida a participação de empresas em consórcio, observadas as seguintes regras"
GRUPO, RISCOS = "o preço unitário de cada item não poderá passar do preço unitário estimado para ele", "A alocação dos riscos entre o contratante e o contratado é a da matriz de riscos do Termo de Referência"
VARIAVEL = "A remuneração varia com o desempenho do contratado, conforme as metas, os padrões de qualidade"

# {exigência: (o fato que a faz valer, [palavras do texto padrão ou padrão procurado nas partes])}
VALEM: dict[str, tuple[str, list]] = {
    # consórcio: a lei admite, salvo vedação justificada no termo (art. 15)
    L + "15-par1-edital": ("consorcio", ["o consórcio comprovará esse valor com acréscimo de 10% (dez por cento)"]),
    L + "15-i-fornecedor-edital": ("consorcio", ["O consórcio apresentará o compromisso público ou particular de constituição, com a assinatura de todas as consorciadas"]),
    L + "15-ii-fornecedor-edital": ("consorcio", ["com a indicação da empresa líder, que o representará perante a Administração"]),
    L + "15-par3-fornecedor-edital": ("consorcio", ["O consórcio vencedor promoverá a sua constituição e o seu registro antes da celebração do contrato"]),
    L + "67-par11-fornecedor-edital": ("tem.qualificacao_tecnica", ["virá com a cópia do instrumento de constituição do consórcio"]),
    # amostra e prova de conceito: só podem ser pedidas quando o edital prevê
    L + "17-par3-edital": ("amostra", [AMOSTRA]), L + "41-ii-edital": ("amostra", [AMOSTRA]), D973 + "30-par1-edital": ("amostra", [AMOSTRA]),
    L + "42-par3-edital": ("amostra", ["que diz quem fará a análise"]),
    # serviço contínuo, reajuste e repactuação
    L + "25-par8-i-edital": ("continuado+!dedicacao", [{"re": r"reajust.{0,300}(?:ipca|indice nacional de precos)", "em": ["termo_de_contrato"]}]),
    L + "25-par8-ii-edital": ("dedicacao", ["os preços serão repactuados, com demonstração analítica da variação dos custos"]),
    L + "107-caput-edital": ("prorrogavel", ["o contrato poderá ser prorrogado sucessivamente, respeitada a vigência máxima de 10 (dez) anos"]),
    # serviço
    L + "47-par2-edital": ("servico+manutencao", [{"re": r"local|endereco|unidade|termo de referencia", "em": ["execucao"]}]),
    L + "48-paru-edital": ("servico", ["é vedado ao contratado contratar cônjuge, companheiro ou parente em linha reta, colateral ou por afinidade, até o terceiro grau"]),
    D846 + "16-xiv-edital": ("rp+servico", [{"re": r"mais de uma empresa para a execucao d[eo] (?:um )?mesmo servico", "em": ["registro_de_precos", "ata_de_registro_de_precos"]}]),
    D973 + "32-caput-fornecedor-edital": ("planilha", ["será enviada pelo sistema com os valores readequados à proposta vencedora"]),
    L + "63-par3-edital": ("vistoria", ["poderá ser substituída por declaração formal, assinada pelo responsável técnico do licitante"]),
    # sempre
    L + "122-par3-edital": ("", ["É vedada a subcontratação de pessoa física ou jurídica que mantenha, ou cujos dirigentes mantenham, vínculo de natureza técnica"]),
    L + "67-par7-fornecedor-edital": ("tem.qualificacao_tecnica", ["quando o Termo de Referência pedir registro em entidade profissional, a solicitação desse registro no Brasil"]),
    # registro de preços por lote ou por grupo
    L + "82-par1-edital": ("rp+!por_item", [GRUPO]), D846 + "10-caput-edital": ("rp+!por_item", [GRUPO]),
    # garantia da contratação
    L + "96-caput-edital": ("garantia_exigida", [{"re": r"garantia", "em": ["garantia_de_execucao"]}]),
    L + "96-par3-edital": ("garantia_exigida", ["terá o prazo de 1 (um) mês, contado da data de homologação da licitação e anterior à assinatura do contrato"]),
    # o que só vale quando o termo pede
    L + "144-caput-edital": ("remuneracao_variavel", [VARIAVEL]), L + "145-par1-edital": ("pagamento_antecipado", ["Haverá pagamento antecipado, nas condições e com as garantias do Termo de Referência"]),
    L + "22-par1-edital": ("matriz", [RISCOS]),
    L + "44-a-par1-edital": ("equipamento_sus", ["A capacidade instalada para a operação do equipamento, ou o plano de atendimento aos requisitos da operação dele, é a seguinte"]),
    # grande vulto: nenhuma cláusula pronta. Se uma compra passar de R$ 200 milhões, a conferência diz que ela falta
    L + "22-par3-edital": ("grande_vulto", []), L + "25-par4-edital": ("grande_vulto", []),
    # contrato
    **{f"{L}{a}-contrato": ("matriz", [RISCOS]) for a in ("6-xxvii-a", "6-xxvii-b", "6-xxvii-c", "22-par2-i", "22-par2-ii", "22-par2-iii", "92-ix")},
    L + "92-xii-contrato": ("garantia_exigida", [{"re": r"garantia", "em": ["garantia"]}]), L + "144-caput-contrato": ("remuneracao_variavel", [VARIAVEL]),
}
# palavras do texto padrão que mudaram depois da ligação, e o fato que a ligação antiga não dizia
MUDARAM: dict[str, tuple[str | None, list[tuple[str, str]]]] = {
    L + "105-caput-edital": (None, [("O prazo de vigência do contrato será de 12 (doze) meses", "contado da data de assinatura de cada instrumento contratual")]),
    D846 + "36-caput-edital": ("rp", [("contados da data de assinatura de cada instrumento contratual", "contado da data de assinatura de cada instrumento contratual")]),
}
SEM_SIGILO, SEM_DESCONTO = "o edital de Contagem publica o valor estimado e a tabela das quantidades", "o sistema só monta pregão de menor preço, e recusa o maior desconto (contato/edital.py, o_que_nao_faz)"
LEILAO, CREDENCIAMENTO = "só vale no leilão, que é para vender bem", "só vale no credenciamento, que o sistema não monta (contato/edital.py, o_que_nao_faz)"
OBRA, DESAPROPRIA = "só vale em obra e serviço de engenharia, que o sistema não monta (contato/edital.py, o_que_nao_faz)", "só vale em contratação integrada com desapropriação, que é de obra"
FORA: dict[str, str] = {
    L + "17-par1-edital": "o pregão de Contagem julga a proposta antes da habilitação", D973 + "9-par1-edital": "o pregão de Contagem julga a proposta antes da habilitação",
    L + "22-par4-edital": "só vale na contratação integrada, que é de obra", **{L + a + "-edital": SEM_SIGILO for a in ("24-caput",)}, "decreto-826-2023-art-9-caput-edital": SEM_SIGILO, D973 + "13-caput-edital": SEM_SIGILO,
    **{k: SEM_DESCONTO for k in (L + "24-paru-edital", L + "34-par2-edital", D973 + "10-par2-edital", D973 + "13-par3-edital")},
    **{f"{L}30-{i}-edital": "só vale no concurso" for i in ("i", "ii", "iii")}, **{f"{L}31-par2-{i}-edital": LEILAO for i in ("i", "ii", "iii", "iv", "v")},
    **{f"{L}32-par1-{i}-edital": "só vale no diálogo competitivo" for i in ("i", "ii", "viii")},
    **{L + a + "-edital": "o sistema só monta pregão de menor preço, e recusa técnica e preço, conteúdo artístico e retorno econômico" for a in (
        "35-caput", "36-caput", "37-ii", "39-par2", "39-par1-i-a-fornecedor", "39-par1-i-b-fornecedor", "39-par1-ii-fornecedor")},
    **{f"{L}46-par4{i}-{d}": DESAPROPRIA for d in ("edital", "contrato") for i in ("", "-i", "-ii", "-iii", "-iv", "-v")},
    L + "52-par4-edital": "o pregão de Contagem é nacional, com o preço em reais", L + "92-xv-contrato": "o pregão de Contagem é nacional, com o preço em reais",
    **{L + a + "-edital": OBRA for a in ("59-par3", "23-par6-fornecedor", "59-par5-fornecedor", "56-par5-fornecedor")}, **{D902 + a + "-edital": OBRA for a in (
        "12-par5", "15-caput", "15-par1", "15-par2", "15-par4", "19-caput", "10-paru-fornecedor")}, L + "92-par5-contrato": OBRA,
    L + "92-par2-contrato": "só vale quando há área a liberar ou pendência a resolver antes de começar, o que é próprio de obra",
    L + "70-ii-edital": "o edital de Contagem pede os documentos, e a lei deixa ao edital aceitar ou não o registro cadastral",
    D973 + "37-par1-edital": "o edital de Contagem pede os documentos, e o decreto deixa ao edital aceitar ou não o SICAF",
    **{L + a + "-edital": CREDENCIAMENTO for a in ("79-par1-iii-condicoes", "79-par1-iii-valor", "79-par1-vi")}, **{L + a + "-edital": "só vale na pré-qualificação" for a in ("80-par3-i", "80-par3-ii")},
    **{D855 + a + "-edital": CREDENCIAMENTO for a in ("10-caput-habilitacao", "10-caput-qualificacao-tecnica", "10-caput-regras", "10-caput-valores", "10-caput-minuta", "10-caput-declaracoes", "24-caput", "25-caput",
                                                    "31-paru", "32-caput", "33-paru", "41-caput-fornecedor-pedido", "41-caput-fornecedor-ficha", "41-caput-fornecedor-menor")},
    L + "81-par1-edital": "só vale quando a licitação usa estudo pago por particular", L + "82-par4-edital": "o pedido do sistema sempre traz a quantidade total de cada item",
    D846 + "9-paru-edital": "o pedido do sistema sempre traz a quantidade total de cada item",
    **{D1365 + a + "-edital": LEILAO for a in ("3-par1-iii", "5-caput", "6-i", "6-ii", "6-iii", "6-iv", "6-v", "6-vi", "6-vii", "6-viii", "6-par2", "22-paru", "8-par1-i-fornecedor", "8-par1-ii-fornecedor",
                                              "8-par1-iii-fornecedor", "24-paru-fornecedor")}, D1365 + "24-caput-contrato": LEILAO,
    "decreto-1998-2026-art-7-par3-edital": "a compra do sistema tem valor estimado", "decreto-1998-2026-art-7-par3-contrato": "a compra do sistema tem valor estimado",
    L + "95-par1-contrato": "o documento que o sistema escreve é o próprio contrato",
}


def aplicar() -> dict[str, int]:
    tabela = json.loads(confere.LIGACOES.read_text(encoding="utf-8"))
    for chave, (se, palavras) in VALEM.items():
        l = tabela[chave]
        l["fora"] = {g: r for g, r in l.get("fora", {}).items() if g != "pregao"}
        l["palavras"] = [q for q in l["palavras"] if q["se"].startswith("obra")] + [{"t": q, "se": "!obra"} if isinstance(q, str) else {**q, "se": "!obra"} for q in palavras]
        l["no_pregao"] = se
        if not l["fora"]:
            del l["fora"]
    for chave, (se, trocas) in MUDARAM.items():
        for q in tabela[chave]["palavras"]:
            q["t"] = dict(trocas).get(q.get("t"), q.get("t"))
        if se is not None:
            tabela[chave]["no_pregao"] = se
    for chave, razao in FORA.items():
        tabela[chave].setdefault("fora", {})["pregao"] = razao
    confere.LIGACOES.write_text(json.dumps(dict(sorted(tabela.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    confere.ligacoes.cache_clear()
    return {"valem": len(VALEM), "fora": len(FORA)}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--lista", type=Path)
    a = p.parse_args()
    print(aplicar())
    if a.lista:
        from contato.redator_conferencia import fonte_da_lei
        linhas = [(e, VALEM.get(e["chave"]), FORA.get(e["chave"])) for d in ("edital", "contrato") for e in confere.exigencias(d) if e["chave"] in VALEM or e["chave"] in FORA]
        a.lista.write_text("\n".join(f"{n}. [{'ENTROU' if v else 'FORA'}] {fonte_da_lei(e)}. {e['exigencia']} "
                                     + (f"Vale: {v[0] or 'sempre'}. Responde: " + ("; ".join(q if isinstance(q, str) else 'o texto das partes ' + ', '.join(q['em']) for q in v[1]) or "nenhuma cláusula pronta, e a conferência avisa") if v else f"Por quê: {f}.")
                                     for n, (e, v, f) in enumerate(linhas, 1)) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
