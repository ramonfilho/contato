"""A fonte do dinheiro: qual número pode ser a fonte de uma verba, e quem a escolhe (31/12/2026).

Para que serve: a fonte diz de que receita vem o dinheiro da compra, e sai na coluna Fonte do papel que se assina. Cada pessoa escreve uma coisa diferente ao lado do código da verba, e o ano, em
"1131.10.301.0016.2110.33903000/2027", saía como fonte no PDF. Por isso a fonte vem de uma lista, e nunca do texto.
Entrada: um número, e as fontes que a lei do orçamento traz para o código da verba.
O que acontece:
1- `oficial` diz se o número é uma fonte: o da tabela do Tesouro Nacional, com o 1 (dinheiro do ano), o 2 (de anos anteriores) ou o 9 (condicionado) na frente, sozinho (2600) ou com o grupo e o detalhe
   que Contagem põe em volta (22600000). Toda fonte da lei de 2026 passa. O ano, o telefone, o CEP e a matrícula não passam;
2- `escolher` diz a fonte que já vem marcada: a da lei que é igual à escrita, ou a da lei quando só há uma. O número de oito algarismos que a lei não traz para o código, como 22600000, pode ser fonte e pode
   ser um processo ou um CEP: a página o mostra na lista, e quem o escolhe é a pessoa (01/01/2027);
3- `da_lei` diz as fontes que a lei traz para um código, e `LISTA` é o que a pessoa escolhe quando a lei não basta.
Por que a lista não é só a da lei: a lei não traz o dinheiro que sobrou de anos anteriores nem o crédito aberto depois. Nas 720 compras publicadas de
Contagem lidas em 31/12/2026, 329 dizem a fonte, e a lei recusaria 27 das 51 fontes oficiais que elas usam. Com a tabela do Tesouro, nenhuma delas é recusada.
Saída: a fonte, ou nada. Este arquivo não abre banco. Quem usa: contato/codigo_da_dotacao.py, que lê todo código do sistema, contato/verba_da_compra.py, contato/previsao_de_recursos.py,
contato/complemento_do_pedido.py e contato/tela_do_complemento.py. Como se prova: tests/test_fonte_do_dinheiro.py e tests/test_fonte_no_texto_dos_documentos.py.
Para o ano seguinte: baixar a planilha "Fonte ou Destinação de Recursos" em https://www.gov.br/tesouronacional/pt-br/contabilidade-e-custos/federacao/fonte-ou-destinacao-de-recursos e trocar DO_TESOURO.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

# Portaria STN 710/2021, anexo I, atualizada até a Portaria STN/MF 1.986, de 06/07/2026. As planilhas de 2026 e de 2027, baixadas do Tesouro em 31/12/2026, trazem os mesmos 98 códigos
DO_TESOURO = {
    "500": "Recursos não Vinculados de Impostos",
    "501": "Outros Recursos não Vinculados",
    "502": "Recursos não vinculados da compensação de impostos",
    "503": "Apoio financeiro da União em decorrência de estado de calamidade pública",
    "540": "Transferências do FUNDEB - Impostos e Transferências de Impostos",
    "541": "Transferências do FUNDEB - Complementação da União - VAAF",
    "542": "Transferências do FUNDEB - Complementação da União - VAAT",
    "543": "Transferências do FUNDEB - Complementação da União - VAAR",
    "544": "Recursos de Precatórios do FUNDEF",
    "545": "Recursos de Precatórios do FUNDEB (2007- 2020)",
    "546": "Transferências do FUNDEB - Complementação da União - ETI",
    "550": "Transferência do Salário-Educação",
    "551": "Transferências de Recursos do FNDE referentes ao Programa Dinheiro Direto na Escola (PDDE)",
    "552": "Transferências de Recursos do FNDE referentes ao Programa Nacional de Alimentação Escolar (PNAE)",
    "553": "Transferências de Recursos do FNDE Referentes ao Programa Nacional de Apoio ao Transporte Escolar (PNATE)",
    "569": "Outras Transferências de Recursos do FNDE",
    "570": "Transferências do Governo Federal referentes a Convênios e Instrumentos Congêneres vinculados à Educação",
    "571": "Transferências do Estado referentes a Convênios e Instrumentos Congêneres vinculados à Educação",
    "572": "Transferências de Municípios referentes a Convênios e Instrumentos Congêneres vinculados à Educação",
    "573": "Royalties e Participação Especial de Petróleo e Gás Natural Vinculados à Educação - Lei nº 12.858/2013",
    "574": "Operações de Crédito Vinculadas à Educação",
    "575": "Outras Transferências de Convênios e Instrumentos Congêneres vinculados à Educação",
    "576": "Transferências de Recursos dos Estados para programas de educação",
    "599": "Outros Recursos Vinculados à Educação",
    "600": "Transferências Fundo a Fundo de Recursos do SUS provenientes do Governo Federal - Bloco de Manutenção das Ações e Serviços Públicos de Saúde",
    "601": "Transferências Fundo a Fundo de Recursos do SUS provenientes do Governo Federal - Bloco de Estruturação da Rede de Serviços Públicos de Saúde",
    "602": "Transferências Fundo a Fundo de Recursos do SUS provenientes do Governo Federal - Bloco de Manutenção das Ações e Serviços Públicos de Saúde – Recursos destinados ao enfrentamento da COVID-19 no bojo da ação 21C0",
    "603": "Transferências Fundo a Fundo de Recursos do SUS provenientes do Governo Federal - Bloco de Estruturação da Rede de Serviços Públicos de Saúde – Recursos destinados ao enfrentamento da COVID-19 no bojo da ação 21C0",
    "604": "Transferências provenientes do Governo Federal destinadas ao vencimento dos agentes comunitários de saúde e dos agentes de combate às endemias",
    "605": "Assistência financeira da União destinada à complementação ao pagamento dos pisos salariais para profissionais da enfermagem",
    "621": "Transferências Fundo a Fundo de Recursos do SUS provenientes do Governo Estadual",
    "622": "Transferências Fundo a Fundo de Recursos do SUS provenientes dos Governos Municipais",
    "631": "Transferências do Governo Federal referentes a Convênios e Instrumentos Congêneres vinculados à Saúde",
    "632": "Transferências do Estado referentes a Convênios e Instrumentos Congêneres vinculados à Saúde",
    "633": "Transferências de Municípios referentes a Convênios Instrumentos Congêneres vinculados à Saúde",
    "634": "Operações de Crédito vinculadas à Saúde",
    "635": "Royalties e Participação Especial de Petróleo e Gás Natural vinculados à Saúde - Lei nº 12.858/2013",
    "636": "Outras Transferências de Convênios e Instrumentos Congêneres vinculados à Saúde",
    "659": "Outros Recursos Vinculados à Saúde",
    "660": "Transferência de Recursos do Fundo Nacional de Assistência Social - FNAS",
    "661": "Transferência de Recursos dos Fundos Estaduais de Assistência Social",
    "662": "Transferências de Recursos dos Fundos Municipais de Assistência Social",
    "665": "Transferências de Convênios e Instrumentos Congêneres vinculados à Assistência Social",
    "669": "Outros Recursos Vinculados à Assistência Social",
    "700": "Outras Transferências de Convênios ou Instrumentos Congêneres da União",
    "701": "Outras Transferências de Convênios ou Instrumentos Congêneres dos Estados",
    "702": "Outras Transferências de Convênios ou Instrumentos Congêneres dos Municípios",
    "703": "Outras Transferências de Convênios ou Instrumentos Congêneres de outras Entidades",
    "704": "Transferências da União Referentes a Compensações Financeiras pela Exploração de Recursos Naturais",
    "705": "Transferências dos Estados Referentes a Compensações Financeiras pela Exploração de Recursos Naturais",
    "706": "Transferência Especial da União",
    "707": "Transferências da União – inciso I do art. 5º da Lei Complementar 173/2020",
    "708": "Transferência da União Referente à Compensação Financeira de Recursos Minerais",
    "709": "Transferência da União referente à Compensação Financeira de Recursos Hídricos",
    "710": "Transferência Especial dos Estados",
    "711": "Demais Transferências Obrigatórias não Decorrentes de Repartições de Receitas",
    "712": "Transferências Fundo a Fundo de Recursos do Fundo Penitenciário - FUNPEN",
    "713": "Transferências Fundo a Fundo de Recursos do Fundo de Segurança Pública - FSP",
    "714": "Transferências Fundo a Fundo de Recursos do Fundo de Amparo ao Trabalhador - FAT",
    "715": "Transferências Destinadas ao Setor Cultural - LC nº 195/2022 – Art. 5º - Audiovisual",
    "716": "Transferências Destinadas ao Setor cultural - LC nº 195/2022 – Art. 8º - Demais Setores da Cultura",
    "717": "Assistência Financeira Transporte Coletivo – Art. 5º, Inciso IV, EC nº 123/2022",
    "718": "Auxílio Financeiro – Outorga Crédito Tributário ICMS – Art. 5º, Inciso V, EC nº 123/2022",
    "719": "Transferências da Política Nacional Aldir Blanc de Fomento à Cultura - Lei nº 14.399/2022",
    "720": "Transferências da União Referentes às participações na exploração de Petróleo e Gás Natural destinadas ao FEP - Lei 9.478/1997",
    "721": "Transferências da União Referentes a Cessão Onerosa de Petróleo – Lei nº 13.885/2019",
    "722": "Transferências do Fundo de Equalização Federativa (FEF) - LC nº 212/2025 – Propag",
    "747": "Outras Vinculações de Transferências da União",
    "748": "Outras Vinculações de Transferências dos Estados",
    "749": "Outras vinculações de transferências",
    "750": "Recursos da Contribuição de Intervenção no Domínio Econômico - CIDE",
    "751": "Recursos da Contribuição para o Custeio do Serviço de Iluminação Pública - COSIP",
    "752": "Recursos Vinculados ao Trânsito",
    "753": "Recursos Provenientes de Taxas, Contribuições e Preços Públicos",
    "754": "Recursos de Operações de Crédito",
    "755": "Recursos de Alienação de Bens/Ativos - Administração Direta",
    "756": "Recursos de Alienação de Bens/Ativos - Administração Indireta",
    "757": "Recursos de Depósitos Judiciais – Lides das quais o Ente faz parte",
    "758": "Recursos de Depósitos Judiciais – Lides das quais o Ente não faz parte",
    "759": "Recursos Vinculados a Fundos",
    "760": "Recursos de Emolumentos, Taxas e Custas",
    "761": "Recursos Vinculados ao Fundo de Combate e Erradicação da Pobreza",
    "762": "Recursos de Alienação de Ativos - Cessão de Direitos Creditórios",
    "763": "Recursos Próprios dos Estados Vinculados ao Propag - LC nº 212/2025",
    "799": "Outras Vinculações Legais",
    "800": "Recursos Vinculados ao RPPS - Fundo em Capitalização (Plano Previdenciário)",
    "801": "Recursos Vinculados ao RPPS - Fundo em Repartição (Plano Financeiro)",
    "802": "Recursos Vinculados ao RPPS - Taxa de Administração",
    "803": "Recursos Vinculados ao Sistema de Proteção Social dos Militares (SPSM)",
    "804": "Demais Recursos Previdenciários",
    "860": "Recursos Extraorçamentários Vinculados a Precatórios",
    "861": "Recursos Extraorçamentários Vinculados a Depósitos Judiciais",
    "862": "Recursos de Depósitos de Terceiros",
    "863": "Recursos sob Custódia do Comitê Gestor IBS",
    "869": "Outros Recursos Extraorçamentários",
    "880": "Recursos Próprios dos Consórcios",
    "898": "Recursos a Classificar",
    "899": "Outros Recursos Vinculados",
}
DO_ANO = {"1": "Dinheiro do ano", "2": "Dinheiro que sobrou de anos anteriores", "9": "Dinheiro que ainda depende de uma condição"}
LISTA = {quando: [(f"{n}{codigo}", nome) for codigo, nome in DO_TESOURO.items()] for n, quando in DO_ANO.items()}
ESCOLHIDA = "~"          # na resposta da página, o que vem depois deste sinal é a fonte que a pessoa escolheu na lista
FORA_DA_LISTA = "a fonte do dinheiro não está na lista oficial. Escolha uma da lista"


def _do_tesouro(fonte: str) -> str:
    """Os quatro algarismos da tabela: 1600 em 1600 e em 21600000."""
    return fonte if len(fonte) == 4 else fonte[1:5]


def oficial(numero: object) -> str:
    """O número da fonte, só com algarismos, ou nada quando ele não está na lista oficial."""
    n = re.sub(r"\D", "", str(numero or ""))
    n = f"0{n}" if len(n) == 7 else n          # 1.500.000 é 01500000
    dela = _do_tesouro(n)
    return n if len(n) in (4, 8) and dela[0] in DO_ANO and dela[1:] in DO_TESOURO else ""


def nome(fonte: str) -> str:
    return DO_TESOURO.get(_do_tesouro(fonte)[1:], "")


def da_lei(codigo: str, lei: Iterable[str]) -> list[str]:
    """As fontes que a lei do orçamento traz para este código, na ordem dela. `codigo` é a forma única sem a fonte, e `lei`, os códigos inteiros. 33903025 é da linha de 33903000, que é como a lei escreve."""
    p = codigo.split(".")
    if len(p) < 5 or len(p[-1]) != 8:
        return []
    *antes, natureza = p
    return list(dict.fromkeys(l[-1] for l in (x.split(".") for x in lei) if len(l) == 7 and l[-2][:6] == natureza[:6] and l[-2 - len(antes):-2] == antes))


def escolher(escrita: object, lei: Sequence[str]) -> str:
    """A fonte que já vem marcada. `escrita` é o número que estava ao lado do código, e `lei`, as fontes que a lei traz para ele. Nada quando a pessoa precisa escolher."""
    n = oficial(escrita)
    if n in lei:
        return n
    irmas = [f for f in lei if _do_tesouro(f) == n]
    if len(irmas) == 1:
        return irmas[0]
    return lei[0] if len(lei) == 1 and not fora_da_lei(n, lei) else ""          # com um número que pode ser outra fonte ao lado, a da lei não entra calada no lugar dele


def fora_da_lei(escrita: object, lei: Sequence[str]) -> str:
    """O número inteiro, de oito algarismos, que pode ser fonte e que a lei não traz para o código. Ele aparece na lista, e nunca já escolhido."""
    n = oficial(escrita)
    return n if len(n) == 8 and n not in lei else ""


def separar(resposta: str) -> tuple[str, str | None]:
    """(o código, a fonte escolhida na lista), como a página os manda. A fonte é None quando a página não perguntou."""
    codigo, sinal, fonte = resposta.partition(ESCOLHIDA)
    return codigo.strip(), fonte.strip() if sinal else None
