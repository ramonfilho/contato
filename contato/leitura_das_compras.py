"""O programa que lê cada compra achada antes da IA, e decide o que o texto já deixa claro (31/12/2026).

Para que serve: a IA pequena recusava compra certa por motivo falso ("o texto não diz o peso", e o texto dizia 5KG). Ramon, 31/12/2026: "se Haiku sem programa tá falhando a pesquisa de preço, adiciona o programa."
Entrada: o item (texto, unidade e quantidade), a compra (descrição e unidade) e os outros nomes do item.
O que acontece, nesta ordem:
1- Sai: o texto fala com quem lê, a compra é de aluguel e o pedido não (ou o contrário), uma medida não combina (o tamanho, a numeração e o número de cores, LEDs, peças, portas e furos só servem iguais), a compra diz "sem" o que o pedido pede, diz a cor, a base ou o tipo que exclui o do pedido, é o
   serviço feito na coisa, não fala nela, ou não há conta segura entre as duas unidades. O motivo sai daqui, com o trecho da compra que o prova.
2- Entra: a compra começa pelo nome do item, a unidade tem conta segura, e entre as primeiras palavras dela, que dizem o que a coisa é, não há nenhuma que o pedido não diga ("agulha GENGIVAL"). A que diz tudo o
   que o pedido diz pode ter mais detalhe depois. O que o pedido diz e ela não diz fica em `falta`, e ela só entra na conta quando faltam três das que dizem tudo.
3- Dúvida: todo o resto, e também a que traz uma palavra que costuma dizer que é outra coisa e que sozinha não prova ("kit", "para", "com"). Ela vem com o trecho em `suspeita`. É só isso que vai à IA, com o que o programa já leu (`o_que_leu`), e ela não contraria o que foi lido aqui.
Saída: {"decide": "entra", "sai" ou "duvida", veredito, cabem, por, porque, falta, a_mais}, no formato das respostas de contato/juiz_dos_precos.py.
Quem usa: contato/juiz_dos_precos.py e contato/pesquisa_de_precos.py. Como se prova: tests/test_leitura_das_compras.py.
"""
from __future__ import annotations

import functools
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any, NamedTuple

from contato import busca_de_precos as busca
from contato import trava_das_unidades as trava

ENTRA, SAI, DUVIDA = "entra", "sai", "duvida"
MESMO, OUTRA_UNIDADE, OUTRO, SEM_CONTA = "mesmo", "outra_unidade", "outro", "duvida"      # a última é o mesmo item sem uma conta segura do preço (bom_senso_dos_precos.DUVIDA)
# a medida que não faz de uma compra outro produto, a que muda só porque a embalagem é outra, e a folga entre duas medidas que valem como a mesma
NAO_DECIDEM, EMBALAM, FOLGA_DA_MEDIDA = frozenset(("tamanho", "volt", "v")), frozenset(("volume", "peso", "folha")), 0.15
FOLGA_DA_FAIXA = 0.02       # o pedido que já diz "250 a 300 litros" disse até onde aceita, e o de 240 litros é outro
FOLGA_DO_APROXIMADO = 0.2
# estas só servem quando o número é igual, e quem as compara é `_outro_numero`
SO_IGUAIS = frozenset(("calibre", "porta", "furo", "tela"))
IGUAL, DA_POLEGADA = 0.005, 0.06        # a meia polegada tem 12,7 mm, e a compra escreve 12 ou 13
DA_MESMA_MEDIDA = 5         # acima de cinco vezes, os dois números são de partes diferentes da coisa: o rodo de 40 cm e o cabo de 2,5 m
NOME_DA_MEDIDA = {"calibre": "número {}", "papel": "papel A{}", "lugar": "{} lugares", "potencia": "{} W", "canai": "{} canais", "por cento": "{}%", "via": "{} vias", "folha": "{} folhas", "boca": "{} bocas", "torneira": "{} torneiras",
                  "porta": "{} portas", "gaveta": "{} gavetas", "btu": "{} BTUs", "tela": "{} polegadas", "furo": "{} furos"}
O_QUE_MEDE = {"por cento": "a porcentagem", "canai": "quantos canais", "potencia": "a potência", "btu": "a potência", "volume": "a capacidade", "peso": "o peso", "tela": "o tamanho da tela", "lugar": "quantos lugares", "folha": "quantas folhas",
              "tamanho": "o tamanho", "calibre": "o número", "papel": "o tamanho do papel", "boca": "quantas bocas", "torneira": "quantas torneiras", "porta": "quantas portas", "gaveta": "quantas gavetas", "via": "quantas vias"}
_ALUGA = re.compile(r"\b(?:locac\w+|locar|alugue[lr]\w*|diaria de)\b")
MESES_DEMAIS = 600          # dez aluguéis de cinco anos. Acima disso a unidade não é o mês
DO_NOME = 4                 # quantas palavras do começo de um texto longo dizem o que a coisa é. As seguintes são o detalhe
NO_COMECO = 5               # quantas palavras do começo da compra dizem o que ela é
TEXTO_CURTO = 8             # até aqui, todas as palavras do pedido contam
TRECHO = 60                 # letras do trecho da compra que o motivo mostra
LIGAM = frozenset(re.findall(r"\w+", "de da do das dos em no na nos nas com sem para por ao aos as os um uma uns umas que ou se e a o pelo pela cada ser sera deve devera nao mais ate entre tipo c p s"))
# o que aparece em qualquer descrição e não faz da compra outra coisa: o rótulo do catálogo, o aspecto, a embalagem e a papelada
COMUNS = frozenset(re.findall(r"[a-z]+", """material materiais comprimento largura altura profundidade diametro espessura cor cores tipo quantidade caracteristica caracteristicas adicional adicionais aspecto fisico composicao
 degradabilidade aplicacao capacidade tamanho tamanhos medida medidas medindo dimensao dimensoes dimensional aproximado aproximada aproximadas aproximadamente minimo minima maximo maxima modelo modelos marca marcas referencia
 validade prazo fabricacao fabricante data registro anvisa inmetro ministerio saude norma normas abnt certificado certificacao selo qualidade boa alta primeira linha produto produtos item itens
 embalagem embalagens embalado embalada acondicionado acondicionada acondicionamento frasco frascos garrafa garrafas pacote pacotes caixa caixas unidade unidades und unid uni pct pcte cx fardo fardos rolo rolos galao galoes bombona balde
 contendo conter uso geral novo nova novos novas conforme especificacao especificacoes descricao termo edital anexo atender demais similar equivalente superior melhor padrao comum tradicional nacional
 resistente resistencia duravel durabilidade otima excelente acabamento formato base estrutura garantia meses ano anos dia dias fornecimento aquisicao compra valor peso liquido bruto volume potencia
 tensao alimentacao voltagem volts volt bivolt frequencia hz watts biodegradavel biodegradaveis atoxico atoxica inodoro odor cheiro sabor tampa bico rotulo etiqueta identificacao procedencia lote
 individual individualmente higienico limpeza domestico domestica ambiente publico administrativo municipal municipio prefeitura escola escolar escolas necessidade necessidades diversos diversas
 outros outras componentes atraves sendo possuir possui possuindo dotado dotada equipado equipada todos todas informacoes legislacao vigente produzido produzida constituido constituida obtido obtida apto
 consumo humano segunda categoria classe grupo integro integra isento isenta livre impurezas materia terrosa parasitas detritos animais vegetais umidade cotas cota reservada exclusiva ampla concorrencia
 desc descart cod codigo ref unico unica seguir superiores inferior artigos pronta entrega
 origem caracteristicasadicionais aco inox inoxidavel carbono metal metalico metalica plastico plastica polipropileno polietileno revestimento revestido revestida confeccionado confeccionada fabricado fabricada
 tela memoria ram armazenamento interno interna externo externa processador resolucao impressao velocidade velocidades conectividade usb rede sistema operacional funcionamento numero opcionais opcional motor
 boca bocas porta portas torneira torneiras gaveta gavetas lugar lugares folha folhas via vias furo furos passageiros litro litros quilo quilos kg grama gramas metro metros gramatura rpm ppm dpi
 dois duas tres quatro cinco seis sete oito nove dez doze quinze vinte cem cento quinhentas quinhentos mil
 azul azuis preta preto pretas pretos vermelha vermelho verde verdes amarela amarelo rosa cinza marrom bege colorido colorida
 eletrica eletrico hidratado hidratada teor inpm gl alcoolico alcoolica apresentacao concentracao contratacao empresa especializada prestacao servico servicos destinado destinada destinados destinadas
 branco branca incolor transparente translucido translucida descartavel descartaveis esteril estereis corpo injetado reforcado reforcada"""))
# palavras que se excluem: a compra que diz uma, sem dizer a do pedido, é de outra coisa
_SE_EXCLUEM = tuple(tuple(frozenset(lado.split()) for lado in grupo.split("|")) for grupo in (
    "azul azuis|preta preto pretas pretos|vermelha vermelho vermelhas vermelhos|verde verdes|amarela amarelo amarelas amarelos|rosa|roxa roxo|laranja|marrom|cinza|branca branco brancas brancos",
    "adulto adultos|infantil infantis pediatrico pediatrica neonatal", "laser|jato|matricial|termica termico termosensivel", "monocromatica monocromatico|colorida colorido policromatica",
    "e27|e14|e40|g13|gu10|g5|g9|gu53", "integral|desnatado|semidesnatado", "cristal|refinado|mascavo|demerara|confeiteiro", "gel|liquido liquida|barra", "simples|dupla duplo duplas|tripla triplo",
    "secretaria|presidente|diretor diretora|longarina", "esferografica|hidrografica hidrocor|marcatexto", "industrial|domestico domestica residencial", "coluna|parede|teto|mesa", "fina fino|media medio|grossa grosso", "pequeno pequena pequenos pequenas|medio media medios medias|grande grandes",
    "embutir|sobrepor", "latex|nitrilica nitrilico nitrile nitrila|vinil vinilica|raspa vaqueta", "roscavel roscaveis|soldavel soldaveis", "masculino masculina|feminino feminina", "aluminio|madeira|ferro"))
# a palavra que, no começo da compra, diz que ela é de outra classe de coisa, quando o pedido não a diz. "Multifuncional" só separa a impressora, porque o papel multifuncional é o comum
_OUTRA_CLASSE = re.compile(r"(?:kit|acupuntura|gengiva\w+|odontologic\w+|veterinari\w+|automotiv\w+|seminov\w+|recondicionad\w+|remanufaturad\w+|outsourcing)$")
_SERVICO_NELA = re.compile(r"^(?:(?:prestacao|contratacao|execucao)\b[^,.;]{0,40}?\b)?(?:servicos? (?:de |tecnicos? )?)*(manutenc\w+|instalac\w+|desinstalac\w+|consert\w+|reparo\w*|reform\w+|recarga\w*|higienizac\w+|assistencia tecnica|montage\w+|calibrac\w+)\b")
# encher de novo o extintor ou o ar-condicionado também é serviço, e o Catálogo Federal o chama só de "carga". O extintor novo diz a carga que leva depois do nome dele ("EXTINTOR, CARGA DE PÓ QUÍMICO 4 KG"), e a
# "carga PARA grampeador" é uma peça
_ENCHE = re.compile(r"^(?:(?:prestacao|contratacao|execucao)\b[^,.;]{0,40}?\b)?(?:servicos? (?:de |tecnicos? )?)*(?:re)?cargas?\b(?!\s*(?:para|p/))")
# o que se compra pela carga: a "carga de gás de cozinha" é o próprio gás
_VEM_POR_CARGA = frozenset(("gas", "oxigenio", "nitrogenio", "acetileno", "argonio", "comprimido", "agua", "fluido", "oleo"))
_FAZ_NELA = re.compile(r"\bservicos? (?:tecnicos? )?(?:de |com )?(?:manutenc\w+|consert\w+|reparos?|recarga\w*)(?: preventiv\w+| corretiv\w+)?")
_DE_LADO_A_LADO = re.compile(r"\b(comprimento|largura|altura)\W{0,3}(\d+(?:[.,]\d+| \d(?=\s*(?:mm|cm|m)\b))?)\s*(mm|cm|m)?\b")
_DOS_DOIS = re.compile(r"\b(?:adulto (?:e|ou|/) infantil|infantil (?:e|ou|/) adulto)\b")
_VERDE = re.compile(r"\bbiodegrad")
_EM_MM = {"mm": 1, "cm": 10, "m": 1000, "mts": 1000, "mt": 1000, "metros": 1000, "metro": 1000}
_DN = re.compile(r"\bdn\W{0,3}(\d{2,3})\b(?:\s*(mm)\b)?")      # o diâmetro nominal do cano e do registro: "DN 25 MM"
_PH = re.compile(r"\bph\W{0,3}(?:entre |de )?(\d{1,2}(?:[.,]\d+)?)(?:\s*(?:a|e|ate|-)\s*(\d{1,2}(?:[.,]\d+)?))?")
PH_NEUTRO = (5.5, 8.5)
# do que a coisa é feita, no rótulo do catálogo ("MATERIAL: PLÁSTICO TRANSPARENTE"). O "material ponta" é de uma parte dela, e não conta
_MATERIAL = re.compile(r"\bmaterial(?: corpo)?\W{1,3}(?:(plastic\w*|acrilic\w*|pvc|polipropileno|poliestireno|polietileno)|(metal\w*|aluminio|aco|latao|ferro)|(madeira|bambu)|(vidro))\b")
# daqui em diante o pedido fala da marca, que a compra não precisa ter, ou do detalhe
_MARCA = re.compile(r"\b(?:marcas?|referencia|fazer|possuir|possui|constituid[oa]|confeccionad[oa]|fabricad[oa]|compost[oa]|acondicionad[oa]|contendo|obtid[oa]|produto|caracteristicas?|especificac\w+|descricao|que|dever\w+|deve|"
                    r"aplicacao|equivalencia)\b")
_POR_EXTENSO = frozenset(re.findall(r"\w+", "dois duas tres quatro cinco seis sete oito nove dez doze quinze vinte cem cento mil"))
_FRACAO = r"(?:\d{1,2} )?\d{1,2}/\d{1,2}"       # "2 1/2 X 12"
_UM_LADO = rf"(?:{_FRACAO}|\d{{1,4}}(?:[.,]\d{{1,2}}(?!\d)| \d(?=\s*mm\b))?)"
_LADOS = re.compile(rf"(?<![\d,./])({_UM_LADO})\s*(mm|cm|mts?|metros?|m)?((?:\s*x\s*{_UM_LADO}\s*(?:mm|cm|mts?|metros?|m)?(?!(?!x\s*\d)[a-z\d]))+)")
# o Tribunal tira a vírgula e a barra: "4 80 X 50" pode ser 4,80 x 50, e "25 MM X 1 2" pode ser 25 mm x 1/2. As duas leituras contam
_SEM_A_VIRGULA = re.compile(r"(?<![\d.,/])(\d{1,2}) (\d{1,2})(?=\s*(?:x|mm|cm|mts?|metros?|m)\b)")
_SEM_A_BARRA = re.compile(r"(?<![\d.,/])([13579]|1[135]) (2|4|8|16|32)(?![\d.,/])")
_PEDE_AO_MENOS = re.compile(r"\b(?:minim[oa]s?|pelo menos|ao menos|superior(?:es)?|acima|a partir|maior(?:es)? que)\b[^\d,;.]{0,20}$")
_PEDE_ATE = re.compile(r"\b(?:maxim[oa]s?|inferior(?:es)?|menor(?:es)? que|ate)\b[^\d,;.]{0,20}$")
_PEDE_PERTO = re.compile(r"(?:\b(?:aprox\w*|cerca|em media|em torno)\b[^\d,;]{0,20}|(?:\+/?-|±)\s*)$")
_SIGLA_DO_TAMANHO = r"(?:mm|cm|mts?|metros?|m|pol(?:egadas?)?|\")(?![a-z\d²³/])(?!\s?[23²³]\b)"
_UM_NUMERO = rf"(?:{_FRACAO}|\d+(?:[.,]\d+)?)"
_TAMANHO = re.compile(rf"(?<![\d.,/x])(?:({_UM_NUMERO})\s*(?:mm|cm|m|pol|\")?\s*(?:a|ate|-)\s*)?({_UM_NUMERO})\s*({_SIGLA_DO_TAMANHO})")
# de que parte da coisa é o tamanho: o cabo de 80 cm não diz o tamanho do rodo
_PARTE = (r"(comprimento|largura|altura|diametro|espessura|profundidade|cabo|haste|lamina|ponta|borda|aba|parafuso|tampa|base|alca|rosca|raio|furo|cordao|fio|mangueira|distancia|parede|pe|encosto|assento|"
          r"roda|rodizio|bico|embalagem|caixa|gaveta|bolso|faixa|fita)s?")
_DA_PARTE = re.compile(rf"(?:\b|(?<=tamanho))(?:{_PARTE}|intern)")      # o diâmetro interno não é o externo, e o "comprimento do cabo" não é o da pá
_PARTE_ANTES, _PARTE_DEPOIS = re.compile(rf"(?:\b|(?<=tamanho)){_PARTE}\b[^\d,;|]{{0,25}}$"), re.compile(rf"\s*(?:de|na|no|da|do)\s+{_PARTE}\b")
_DO_TODO = frozenset(("", "comprimento", "largura", "diametro", "altura"))
# o que se conta na coisa: (como o motivo chama, como os textos escrevem)
_SE_CONTAM = (("cores", r"cores"), ("LEDs", r"(?:(?:micro|mini|super)\s?)?(?:lampadas?\s(?:de\s)?)?leds?"), ("peças", r"pecas|pcs"), ("portas", r"portas?(?!\spara\b)"), ("furos", r"furos?"))
_NUMERACAO = re.compile(rf"\b(?:n(?:[ºo°]|umero|r)?|tamanho|tam)\.?\s*[:ºo°]?\s*(\d{{1,2}}(?:[.,]\d)?)(?:\s*(?:a|ao|ate|-)\s*(?:n[ºo°r]?\s*)?(\d{{1,2}}))?\b(?![.,]\d|/[1-9]|\s\d{{3}}\b)(?!\s*(?:{busca.SIGLA_DA_MEDIDA}|x|cores|anos|meses)\b)")
# o rótulo do catálogo com o número sem a unidade ("potência motor: 200"): a compra diz a medida, e o programa não sabe em quê
_ROTULOS = {"potencia": r"potencia|\bhp\b|\bcv\b", "volume": r"capacidade|volume", "peso": r"peso|gramatura", "tamanho": r"comprimento|largura|altura|diametro|tamanho|dimens", "porta": r"portas", "boca": r"bocas", "lugar": r"lugares",
            "folha": r"folhas", "torneira": r"torneiras", "gaveta": r"gavetas"}


_PERIODOS = {"diária": r"\bdiarias?\b|\bpor dia\b", "mês": r"\bmensa(?:l|is)\b|\bpor mes\b|\bmensalmente\b", "hora": r"\bpor hora\b", "quilômetro": r"\bpor (?:km|quilometro)\b|\bkm rodado\b"}


@functools.lru_cache(maxsize=4096)
def _palavras(texto: str) -> tuple[tuple[str, int, int], ...]:
    """As palavras que dizem algo, em ordem, com o lugar delas no texto direito. Número e medida não são palavras, e a base da lâmpada ("E27") é."""
    sem_medida = busca.apaga_as_medidas(busca.sem_acento(texto))
    return tuple((m[0], m.start(), m.end()) for m in re.finditer(r"\b[a-z]{1,2}\d{1,2}\b|[a-z]+", sem_medida) if m[0] not in LIGAM and (len(m[0]) > 2 or m[0] in ("po", "aa") or m[0][-1].isdigit()))


@functools.lru_cache(maxsize=16384)
def _raiz(palavra: str) -> str:
    if palavra[-1].isdigit() or len(palavra) <= 3:
        return palavra
    for fim, no_lugar in (("oes", "ao"), ("aes", "ao"), ("ais", "al"), ("eis", "el"), ("ns", "m")):
        if palavra.endswith(fim):
            return palavra[:-len(fim)] + no_lugar
    sem_s = palavra[:-2] if palavra.endswith("es") and palavra[-3] in "rzl" else palavra.rstrip("s")
    return sem_s[:-1] if len(sem_s) > 4 and sem_s[-1] in "aoe" else sem_s


@functools.lru_cache(maxsize=65536)
def _mesma(a: str, b: str) -> bool:
    """A mesma palavra, com gênero, número ou abreviação diferente: "descartáveis" e "desc" valem "descartável"."""
    x, y = _raiz(a), _raiz(b)
    return x == y or (min(len(x), len(y)) >= 4 and (x.startswith(y) or y.startswith(x)))


def _e_o_nome(palavra: str, nome: str) -> bool:
    """A palavra da compra é o nome do item, inteiro ou abreviado. A palavra que nasce dele é outra coisa: o fio "agulhado" não é agulha, e o doce em "tabletes" não é tablet."""
    x, y = _raiz(palavra), _raiz(nome)
    return x == y or (len(x) >= 4 and y.startswith(x))


def _trecho(texto: str, comeco: int, fim: int) -> str:
    return texto[comeco:fim].strip(" -,.;:/|")


def comeco_da_compra(compra: Mapping[str, Any]) -> str:
    """As primeiras palavras da compra, para o motivo dizer o que ela é."""
    texto = busca.direito(compra["descricao"])
    return (texto if len(texto) <= TRECHO else texto[:TRECHO].rsplit(" ", 1)[0]).strip(" -,.;:/|")


@functools.lru_cache(maxsize=512)
def _do_pedido(texto: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(as palavras que dizem o que a coisa é, todas as palavras)."""
    certo = busca.direito(texto)
    detalhe = _MARCA.search(busca.sem_acento(certo), 3)
    todas, dizem = (tuple(dict.fromkeys(p for p, _, _ in _palavras(t) if p not in _POR_EXTENSO)) for t in (certo, certo[:detalhe.start()] if detalhe else certo))
    # a cor e a base que o pedido diz contam no nome dele, e nas compras elas são detalhe
    uteis = tuple(p for p in dizem[:TEXTO_CURTO] if p not in COMUNS or any(p in lado for grupo in _SE_EXCLUEM for lado in grupo)) or todas[:1]
    return (uteis if len(todas) <= TEXTO_CURTO else uteis[:DO_NOME]), todas


def _ate_o_detalhe(texto: str) -> str:
    limpo = busca.sem_acento(busca.direito(texto))
    detalhe = _MARCA.search(limpo, 3)
    return limpo[:detalhe.start()] if detalhe else limpo


@functools.lru_cache(maxsize=512)
def _soltos(texto: str) -> frozenset[str]:
    """Os números do pedido que não têm uma medida que o programa conheça, no pedaço que diz o que a coisa é: o 70 do "álcool 70" e o 0,50 do "0,50 MMPB"."""
    certo = busca.direito(texto)
    palavras = list(dict.fromkeys(p for p, _, _ in _palavras(certo)))
    fim = next((c for p, _, c in _palavras(certo) if len(palavras) > TEXTO_CURTO and p == palavras[TEXTO_CURTO - 1]), len(certo))
    exige = re.search(r"\b(?:dever\w+|marcas?|que)\b", busca.sem_acento(certo[:fim]))
    limpo = busca.em_algarismos(busca.sem_acento(busca.sem_numero_do_edital(certo[:exige.start()] if exige else certo[:fim])))
    return _digitos(_LADOS.sub(" ", busca.apaga_as_medidas(re.sub(r"\d+\s*(?:meses|dias|anos|hz)\b|\b100\s+(?=(?:biodeg|algod|celul|poli|natur|virge)[a-z]+)", " ", limpo))))


def _digitos(texto: str) -> frozenset[str]:
    return frozenset(n.lstrip("0") or "0" for n in re.findall(r"(?<![a-z\d])\d+", texto)) - {"0"}


def _nome_do(item: Mapping[str, Any]) -> tuple[str, ...]:
    """As palavras que dizem o que a coisa é: as que a pessoa escreveu e, sem elas, as do Catálogo Federal, que diz mais do que as compras dizem ("detergente saneante")."""
    return _do_pedido(item.get("escrito") or item["texto"])[0] or _do_pedido(item["texto"])[0]


def _como_o_pedido(item: Mapping[str, Any], palavra: str) -> str:
    """A palavra do jeito que o pedido a escreve, com o acento, porque a pessoa lê o motivo."""
    certo = busca.direito(item["texto"])
    return next((certo[c:f].lower() if len(palavra) > 3 or palavra.isalpha() else certo[c:f] for p, c, f in _palavras(certo) if p == palavra), palavra)


def _primeira(texto: str) -> str:
    return next((p for p, _, _ in _palavras(busca.direito(texto)) if p not in COMUNS), "")


def _dita(grupo: str, medida: tuple[float, float]) -> str:
    if grupo in trava.POR_EXTENSO:
        return trava.da_medida(medida[0], grupo, medida[1])
    numeros = " a ".join(f"{n:g}".replace(".", ",") for n in dict.fromkeys(medida))
    dita = NOME_DA_MEDIDA.get(grupo, "{} " + grupo).format(numeros)
    return dita.rstrip("s") if numeros == "1" else dita


def so_o_nome(item: Mapping[str, Any]) -> bool:
    """O pedido de uma palavra só, sem medida nenhuma: "tablet"."""
    escrito = item.get("escrito") or item["texto"]
    return len(_do_pedido(escrito)[1]) == 1 and not re.search(r"\d", escrito)


def onde_diz(compra: Mapping[str, Any], trecho: str) -> int:
    """Em que palavra da compra o trecho começa, contando só as que dizem algo. O começo diz o que a coisa é, e o resto é detalhe."""
    dela, dele = [p for p, _, _ in _palavras(busca.direito(compra["descricao"]))], [p for p, _, _ in _palavras(trecho)]
    return next((k for k in range(len(dela)) if dele and dela[k:k + len(dele)] == dele), 0)


def aluga(registro: Mapping[str, Any]) -> bool:
    return bool(_ALUGA.search(busca.sem_acento(f"{registro.get('descricao') or registro.get('texto') or ''} {registro.get('unidade') or ''}")))


def periodo(registro: Mapping[str, Any]) -> str:
    """Por quanto tempo é o preço de um aluguel: "diária", "mês", "hora" ou "quilômetro", pela unidade ou, sem ela, pelo texto. Vazio quando não diz, ou quando diz mais de um."""
    unidade = trava.nome(registro.get("unidade"))
    if unidade in _PERIODOS:
        return str(unidade)
    if unidade not in trava.SEM_MEDIDA:
        return ""
    ditos = [nome for nome, como in _PERIODOS.items() if re.search(como, busca.sem_acento(registro.get("descricao") or registro.get("texto") or ""))]
    if ditos == ["mês"] and (registro.get("quantidade") or 0) > MESES_DEMAIS:       # 105.600 "unidades" de um transporte mensal são quilômetros
        return ""
    return ditos[0] if len(ditos) == 1 else ""


def _do_aluguel(item: Mapping[str, Any], compra: Mapping[str, Any]) -> dict[str, Any] | None:
    """A conta de um aluguel que se paga por tempo ou por distância. O pedido que não diz qual dos dois não ganha preço sozinho: cada compra vem com a medida dela, e a pessoa escolhe. A diária da van
    custa R$ 1.100 e o mês, R$ 6.000, e as duas estão escritas como "unidade"."""
    if not (aluga(item) and aluga(compra)) or trava.nome(item["unidade"]) not in trava.SEM_MEDIDA:
        return None
    meu, dela = periodo(item), periodo(compra)
    if not dela:
        return trava.sem_conta("o texto da compra não diz se o preço é por dia, por mês ou pelo contrato inteiro")
    if not meu:
        return trava.sem_conta("", por=dela)
    return {"cabem": None, "por": None, "nao": False, "porque": ""} if meu == dela else trava.sem_conta(f"a compra é por {dela}, e o pedido é por {meu}")


def _folga(minhas: frozenset[tuple[float, float]]) -> float:
    return FOLGA_DA_FAIXA if minhas and all(de < ate for de, ate in minhas) else FOLGA_DA_MEDIDA


def _cabe(minhas: frozenset[tuple[float, float]], dela: frozenset[tuple[float, float]]) -> bool:
    folga = _folga(minhas)
    return busca.combinam(minhas, dela, folga) and (folga != FOLGA_DA_FAIXA or any(de == ate for de, ate in dela) or busca.se_cruzam(minhas, dela))


def _outro_dn(pedido: str, descricao: str) -> str:
    """O registro de DN 50, num pedido do de DN 25: o diâmetro nominal do cano, que muitas vezes vem sem a unidade."""
    meu, dela = (_DN.search(busca.sem_acento(t)) for t in (pedido, descricao))
    if not meu or not dela or float(meu[1]) == float(dela[1]):
        return ""
    return _dois_numeros(_trecho(pedido, meu.start(), meu.end()), _trecho(descricao, dela.start(), dela.end()))


def _outro_ph(pedido: str, descricao: str) -> str:
    """O detergente alcalino, num pedido do neutro: o texto da compra diz o pH."""
    dela = _PH.search(busca.sem_acento(descricao))
    if not dela or not re.search(r"\bneutr[oa]s?\b", busca.sem_acento(pedido)):
        return ""
    menor, maior = (float((n or dela[1]).replace(",", ".")) for n in dela.groups())
    return f'a compra diz "{_trecho(descricao, dela.start(), dela.end())}", e o pedido diz "neutro"' if menor > PH_NEUTRO[1] or maior < PH_NEUTRO[0] else ""


def _outro_material(pedido: str, descricao: str) -> str:
    """A caneta de metal, num pedido da de plástico: os dois textos trazem o rótulo do material, e ele é outro."""
    meu, dela = (_MATERIAL.search(busca.sem_acento(t)) for t in (busca.direito(pedido), descricao))
    return f'a compra diz "{_trecho(descricao, dela.start(), dela.end())}", e o pedido diz "{meu[meu.lastindex]}"' if meu and dela and meu.lastindex != dela.lastindex else ""


def contradiz(item: Mapping[str, Any], compra: Mapping[str, Any], outro_tamanho: bool) -> str:
    """A medida que os dois textos dizem e não combina, o aluguel no lugar da compra e a compra no lugar do aluguel. Com `outro_tamanho`, o peso e o volume são da embalagem, e quem faz a conta é a trava."""
    minhas, dela = busca.faixas(item["texto"]), busca.faixas(compra["descricao"])
    for grupo in minhas:
        if grupo in dela and grupo not in NAO_DECIDEM | SO_IGUAIS and not (outro_tamanho and grupo in EMBALAM) and not _cabe(minhas[grupo], dela[grupo]):
            escrito = next((t for t in busca.medidas_escritas(compra["descricao"]) if grupo in busca.faixas(t)), "") or " e ".join(_dita(grupo, m) for m in sorted(dela[grupo])[:2])
            return f'a compra diz "{escrito}", e o pedido é de {" e ".join(_dita(grupo, m) for m in sorted(minhas[grupo])[:2])}'
    for grupo in ("volume", "peso"):       # o frasco de 500 ml e o galão de 5 litros são compras diferentes. Quando uma das unidades já é o litro ou o quilo, quem faz a conta é a trava, e a diária do aluguel não é uma delas
        meus, seus = trava.tamanhos(item, grupo), trava.tamanhos(compra, grupo)
        # a geladeira de 262 litros com uma gaveta de 2,5 litros: contada por unidade, basta uma das medidas dela caber no pedido
        if all(trava.nome(r["unidade"]) in trava.SEM_MEDIDA for r in (item, compra)) and _cabe(minhas.get(grupo, frozenset()), dela.get(grupo, frozenset())):
            continue
        if outro_tamanho and meus and seus and (aluga(item) or not any(trava.medida_de(r["unidade"])[0] for r in (item, compra))) and not _cabe(frozenset(meus), frozenset(seus)):
            escrito = next((t for t in busca.medidas_escritas(trava.escrito(compra)) if seus[0] in busca.faixas(t).get(grupo, ())), "") or _dita(grupo, seus[0])
            return f'a compra diz "{escrito}", e o pedido é de {_dita(grupo, meus[0])}'
    if aluga(compra) == aluga(item):
        return ""
    return "é aluguel, e não compra" if aluga(compra) else "é compra, e não aluguel"


def nao_diz(item: Mapping[str, Any], compra: Mapping[str, Any]) -> str:
    """A medida que o item diz e a compra não."""
    minhas, dela = busca.medidas(item["texto"]), busca.medidas(trava.escrito(compra))
    grupos = [g for g in minhas if g not in NAO_DECIDEM and g not in EMBALAM] or [g for g in minhas if g == "tamanho" or g in EMBALAM]
    faltam = [g for g in grupos if g not in dela]
    if faltam and re.search(rf"(?:{_ROTULOS.get(faltam[0], '$^')})[^\d.;]{{0,25}}\d|\d\s*(?:{_ROTULOS.get(faltam[0], '$^')})", busca.sem_acento(compra["descricao"])):
        return ""
    return f"não diz {O_QUE_MEDE.get(faltam[0], 'a medida')}" if faltam and len(faltam) == len(grupos) else ""


def _dois_numeros(meu: str, dela: str) -> str:
    """O motivo de quem diz outro número, sempre com os dois: "pede 70 cm, e esta é de 80 cm"."""
    return f"pede {meu.strip().lower()}, e esta é de {dela.strip()}".replace(": ", " ")


class Lados(NamedTuple):
    """Os lados que um texto escreve juntos ("10 CM X 30 METROS"): o pedaço dele, os algarismos de cada um, o número de cada um, o tamanho em milímetros, quando há unidade, e o que o pedido aceita."""
    escrito: str
    algarismos: tuple[frozenset[str], ...]
    numeros: tuple[float, ...]
    milimetros: tuple[float, ...]
    aceita: str


def _um_lado(numero: str) -> frozenset[str]:
    """Só os algarismos, porque o Tribunal tira a vírgula: "1 2" é 12, e "1,20" é 12 ou 120. A fração fica como está."""
    return frozenset((numero,) if "/" in numero else (re.sub(r"[., ]", "", n) for n in (numero, re.sub(r"[.,]0+$|(?<=[.,]\d)0$", "", numero))))


def _valor(numero: str) -> float:
    """O número escrito: "1 2" é 1,2, "2 1/2" é 2,5, e "1.250" é mil duzentos e cinquenta."""
    if re.fullmatch(r"[1-9]\d{0,2}\.\d{3}", numero):
        return float(numero.replace(".", ""))
    if "/" not in numero:
        return float(re.sub(r"[, ]", ".", numero))
    inteiro, _, fracao = numero.rpartition(" ")
    cima, baixo = fracao.split("/")
    return float(inteiro or 0) + (float(cima) / float(baixo) if float(baixo) else 0)


def _o_que_aceita(antes: str) -> str:
    """O que as palavras antes do número pedem: "ao menos" ele, "ate" ele, "perto" dele, ou ele mesmo ("")."""
    return "ao menos" if _PEDE_AO_MENOS.search(antes) else "ate" if _PEDE_ATE.search(antes) else "perto" if _PEDE_PERTO.search(antes) else ""


def _igual(meu: float, dela: float, aceita: str = "", folga: float = IGUAL) -> bool:
    return abs(meu - dela) <= (FOLGA_DO_APROXIMADO if aceita == "perto" else folga) * max(meu, dela) or (aceita == "ao menos" and dela > meu) or (aceita == "ate" and dela < meu)


@functools.lru_cache(maxsize=4096)
def _lados(texto: str) -> tuple[Lados, ...]:
    limpo, saida = busca.sem_acento(texto), []

    def junta(escrito: str, pares: Sequence[tuple[str, str]], antes: str = "") -> Lados:
        fim, numeros = next((u for _, u in reversed(pares) if u), ""), tuple(_valor(n) for n, _ in pares)
        return Lados(escrito, tuple(_um_lado(n) for n, _ in pares), numeros, tuple(v * _EM_MM[u or fim] for v, (_, u) in zip(numeros, pares, strict=True)) if fim else (), _o_que_aceita(antes))
    for lido in dict.fromkeys((limpo, _SEM_A_VIRGULA.sub(r"\1,\2", limpo), _SEM_A_BARRA.sub(r"\1/\2", limpo))):
        for m in _LADOS.finditer(lido):
            pares = [(m[1], m[2] or ""), *re.findall(rf"x\s*({_UM_LADO})\s*(mm|cm|mts?|metros?|m)?", m[3])]
            saida.append(junta(texto[m.start():m.end()].strip(), pares, lido[:m.start()]))
    # o rótulo do catálogo: "comprimento: 300, largura: 10"
    rotulos = {m[1]: m for m in _DE_LADO_A_LADO.finditer(limpo) if m[1] != "altura"}
    if not saida and len(rotulos) == 2:
        saida.append(junta(", ".join(texto[m.start():m.end()].strip() for m in rotulos.values()), [(m[2], m[3] or "") for m in rotulos.values()]))
    return tuple(dict.fromkeys(saida))


def _com_a_espessura(texto: str) -> tuple[Lados, ...]:
    """Os lados, e com eles o terceiro que o texto diz à parte: "188 X 78 CM, ESPESSURA DE 15 CM" é 188 x 78 x 15."""
    lados, tambem = _lados(texto), [t for t in _tamanhos(texto) if t.parte in ("espessura", "altura", "profundidade") and t.de == t.ate and t.certo and not t.aceita]
    if len(tambem) != 1 or not all(len(l.milimetros) == 2 for l in lados):
        return lados
    (um,) = tambem
    return tuple(l._replace(escrito=f"{l.escrito}, {um.parte} {um.escrito}", algarismos=(*l.algarismos, frozenset((f"{um.de:g} mm",))), numeros=(*l.numeros, um.de), milimetros=(*l.milimetros, um.de)) for l in lados)


def _todos_tem_par(meus: Sequence[Any], dela: Sequence[Any], iguais: Callable[[Any, Any], bool]) -> bool:
    """Cada lado de um texto tem o seu no outro, e nenhum serve duas vezes: 2 1/2 x 12 não é 12 x 12. Quando a compra diz menos lados, basta que os que ela diz estejam no pedido."""
    cabe_nela = len(meus) <= len(dela)
    sobram, buscam = (list(dela), meus) if cabe_nela else (list(meus), dela)
    for lado in buscam:
        par = next((n for n, outro in enumerate(sobram) if (iguais(lado, outro) if cabe_nela else iguais(outro, lado))), None)
        if par is None:
            return False
        sobram.pop(par)
    return True


def _cabe_no_lado(meu: Lados, dela: Lados) -> bool:
    """Os lados são os mesmos, nos algarismos ou na medida. O texto que não diz a unidade ("70 X 210") vale na que fizer dele a mesma medida."""
    def mede(a: float, b: float) -> bool:
        return _igual(a, b, meu.aceita)
    if _todos_tem_par(meu.algarismos, dela.algarismos, lambda a, b: not a.isdisjoint(b)):
        return True
    if meu.milimetros and dela.milimetros:
        return _todos_tem_par(meu.milimetros, dela.milimetros, mede)
    return any(_todos_tem_par([a * x for a in meu.milimetros or meu.numeros], [b * y for b in dela.milimetros or dela.numeros], mede)
               for x in ((1,) if meu.milimetros else (1, 10, 1000)) for y in ((1,) if dela.milimetros else (1, 10, 1000)))


def _outro_lado(pedido: str, descricao: str) -> str:
    """O rolo de 300 metros, num pedido do rolo de 30: os dois textos dizem os lados, e eles não são iguais."""
    meus, seus = _com_a_espessura(busca.direito(pedido)), _com_a_espessura(descricao)
    if not meus or not seus or any(_cabe_no_lado(a, b) for a in meus for b in seus):
        return ""
    return _dois_numeros(*(max((l.escrito for l in ls if l.escrito.endswith(ls[0].escrito)), key=len) for ls in (meus, seus)))       # "4 80 X 50", e não só "80 X 50"


class Tamanho(NamedTuple):
    """Um tamanho escrito sozinho ("40 CM"): o pedaço do texto, a parte da coisa, o menor e o maior em milímetros, se é em polegada, o que o pedido aceita, e se o número é mesmo esse ("1 20 M" pode ser 1,20)."""
    escrito: str
    parte: str
    de: float
    ate: float
    polegada: bool
    aceita: str
    certo: bool


@functools.lru_cache(maxsize=4096)
def _tamanhos(texto: str) -> tuple[Tamanho, ...]:
    limpo = _LADOS.sub(lambda m: " " * len(m[0]), busca.sem_acento(texto))
    saida = []
    for m in _TAMANHO.finditer(limpo):
        sigla, polegada = m[3], m[3][0] in 'p"'
        vezes, antes, depois = 25.4 if polegada else _EM_MM[sigla], limpo[:m.start()], _PARTE_DEPOIS.match(limpo, m.end())
        de, ate = (_valor(n) * vezes for n in (m[1] or m[2], m[2]))
        if not 0 < de <= ate or m[0] == "3m":      # a 3M é a marca
            continue
        parte = depois or _PARTE_ANTES.search(antes)
        qual = " ".join(sorted({p[0] for p in _DA_PARTE.finditer(parte[0])})) if parte else ""
        saida.append(Tamanho(texto[m.start():m.end()].strip(), qual, de, ate, polegada, _o_que_aceita(antes), not re.search(r"\d\s$", antes)))
    return tuple(saida)


def _outro_tamanho(pedido: str, descricao: str) -> str:
    """O rodo de 60 cm, num pedido do de 40: a compra diz outro número para a mesma medida da mesma parte, e em lugar nenhum diz o do pedido."""
    meus, seus = [t for t in _tamanhos(busca.direito(pedido)) if t.certo], _tamanhos(descricao)
    if not meus or not seus:
        return ""
    dos_lados, soltos = [mm for l in _lados(descricao) for mm in (l.milimetros or l.numeros)], _digitos(busca.sem_acento(descricao))

    def serve(meu: Tamanho, dela: Tamanho) -> bool:
        folga = DA_POLEGADA if meu.polegada != dela.polegada else IGUAL
        return (meu.de <= dela.ate and dela.de <= meu.ate) or _igual(meu.de, dela.de, meu.aceita, folga) or _igual(meu.ate, dela.ate, meu.aceita, folga)
    for meu in meus:
        numero = re.match(r"\d+", meu.escrito)
        if any(serve(meu, d) for d in seus) or any(_igual(meu.de, mm) for mm in dos_lados) or (numero and numero[0].lstrip("0") in soltos):
            continue
        um_so = len(meus) == len(seus) == 1
        da_parte = [d for d in seus if d.certo and (d.parte == meu.parte or (um_so and {d.parte, meu.parte} <= _DO_TODO)) and not any(serve(outro, d) for outro in meus if outro is not meu)
                    and max(d.de, meu.de) <= DA_MESMA_MEDIDA * min(d.de, meu.de)]
        if da_parte:
            return _dois_numeros(meu.escrito, da_parte[0].escrito)
    return ""


@functools.lru_cache(maxsize=8192)
def _quantos(texto: str, como: str) -> tuple[tuple[float, float, str], ...]:
    """Quantas cores, LEDs, peças, portas ou furos o texto diz: (de, até, o que aceita). O texto vem sem acento e com os números em algarismos."""
    achados = [(float(m[1] or m[2]), float(m[2]), _o_que_aceita(texto[:m.start()])) for m in re.finditer(rf"(?<![\d.,/])(?<!\bn )(?:(\d{{1,4}})\s*(?:a|ate|-)\s*)?(\d{{1,4}})\s*(?:{como})\b", texto)]
    achados += [(float(m[1]), float(m[1]), "") for m in re.finditer(rf"\b(?:quantidade|numero|qtde?)\.?\s*(?:de\s)?(?:{como})\W{{1,3}}(\d{{1,4}})\b(?![.,]\d)", texto)]
    return tuple(a for a in achados if 0 < a[0] <= a[1])


def _outra_contagem(pedido: str, descricao: str) -> str:
    """A guache de 6 cores, num pedido da de 12. Os dois textos dizem quantas, e nenhuma das contas é a mesma."""
    meu, dela = (busca.em_algarismos(busca.sem_acento(busca.sem_numero_do_edital(t))) for t in (pedido, descricao))
    for chama, como in _SE_CONTAM:
        meus, seus = _quantos(meu, como), _quantos(dela, como)
        if chama == "peças":        # "1 peça" é a unidade da compra
            meus, seus = (tuple(c for c in cs if c[1] > 1) for cs in (meus, seus))
        if meus and seus and not any((a <= d and c <= b) or _igual(a, c, aceita, 0) for a, b, aceita in meus for c, d, _ in seus):
            minha, outra = (f"{' a '.join(dict.fromkeys(f'{n:g}' for n in par[:2]))} {chama if par[1] > 1 else chama[:-1]}" for par in (meus[0], seus[0]))
            return f"pede {minha}, e esta é de {outra}"
    return ""


def _outra_numeracao(pedido: str, descricao: str) -> str:
    """O pincel número 14, num pedido do número 20. A compra que repete a referência do pedido e traz outro número logo depois ("815 14", num pedido de "815 N 20"), ou que só diz o nome do item e um número, também diz qual é."""
    meu, dela = (busca.sem_acento(busca.sem_numero_do_edital(t)) for t in (pedido, descricao))
    meus, ditos = ([(_valor(m[1]), _valor(m[2] or m[1])) for m in _NUMERACAO.finditer(t)] for t in (meu, dela))
    soltos = [_valor(n) for n in re.findall(r"(?<![\d.,])\d{1,2}(?:[.,]\d)?(?!\d)", dela)]
    if not meus or any(de <= n <= ate for de, ate in meus for n in soltos):
        return ""
    if not ditos:
        fim = rf"(\d{{1,2}})\b(?!\s*(?:{busca.SIGLA_DA_MEDIDA}|x|un\w*|cores)\b)(?![.,/]\d)"
        depois = [re.search(rf"\b{r}\W{{1,3}}{fim}", dela) for r in re.findall(r"\b\d{3,}\b", meu)]
        do_nome = re.match(rf"([a-z ]+?)\s{fim}\s*(?:$|[-,.;])", dela)
        if do_nome and all(any(_mesma(p, q) for q, _, _ in _palavras(pedido)) for p, _, _ in _palavras(do_nome[1])):
            depois.append(re.search(fim, do_nome[0]))
        ditos = [(_valor(m[1]), _valor(m[1])) for m in depois if m]
    if not ditos or any(a <= ate and de <= b for a, b in ditos for de, ate in meus):
        return ""
    return _dois_numeros(*(f"número {' a '.join(dict.fromkeys(f'{n:g}' for n in par))}" for par in (meus[0], ditos[0])))


def _outro_numero(pedido: str, descricao: str) -> str:
    """Os dois números, quando a compra diz outro para a mesma medida do pedido: o tamanho, as cores, os LEDs, as peças, as portas, os furos e a numeração só servem iguais. Sem o número na compra, não há recusa aqui.
    Em 01/01/2027 a porta de 80 cm entrou no preço da de 70, e o prego 2 1/2 x 12 no do 12 x 12, pela folga de 15%."""
    certo = busca.direito(pedido)
    return _outro_lado(pedido, descricao) or _outro_dn(certo, descricao) or _outro_tamanho(pedido, descricao) or _outra_contagem(certo, descricao) or _outra_numeracao(certo, descricao)


def _exclui(minhas: Sequence[str], dela: Sequence[tuple[str, int, int]]) -> tuple[str, int, int] | None:
    """(o que o pedido diz, e onde a compra diz a palavra que o exclui), quando ela não diz a do pedido em lugar nenhum."""
    ditas = {p for p, _, _ in dela}
    for grupo in _SE_EXCLUEM:
        do_pedido = [(lado, p) for lado in grupo for p in minhas if p in lado]
        if len({min(lado) for lado, _ in do_pedido}) != 1 or not do_pedido[0][0].isdisjoint(ditas):
            continue
        for p, comeco, fim in dela:
            if any(p in lado for lado in grupo):
                return do_pedido[0][1], comeco, fim
    return None


def _sem_o_que_pede(pedido: str, nome: Sequence[str], descricao: str) -> str:
    """O trecho em que a compra diz "sem motorista", num pedido com motorista."""
    meu, limpo = busca.sem_acento(pedido), busca.sem_acento(descricao)
    for m in re.finditer(r"\bsem\s+([a-z]{3,})", limpo):
        palavra = next((p for p in nome if _mesma(p, m[1])), None)
        if palavra and not re.search(rf"\bsem\s+{palavra}", meu) and not re.search(rf"\bcom\s+{m[1]}", limpo):
            return _trecho(descricao, m.start(), m.end())
    return ""


def _so_pela_palavra(item: Mapping[str, Any], compra: Mapping[str, Any], nomes: Sequence[str]) -> str:
    """O trecho com a palavra que costuma dizer que a compra é outra coisa, e que sozinha não prova: "kit", "adulto e infantil", a coisa "para" o item, ou o "com" de um pedido "sem". A IA lê a compra inteira e decide.
    Recusar só por ela deu motivo falso: "com ponta arredondada" é a tesoura sem ponta, "guache 12 cores - kit 1" é a caixa de guache, e "linha lisa para pedreiro" é a linha de pedreiro."""
    descricao, nome, pedido = busca.direito(compra["descricao"]), _nome_do(item), busca.sem_acento(item["texto"])
    dela, limpo = _palavras(descricao), busca.sem_acento(descricao)
    for m in re.finditer(r"\bsem\s+([a-z]{3,})", pedido):
        com = re.search(rf"\bcom\s+{m[1]}\b", limpo)
        if com and not re.search(rf"\bsem\s+{m[1]}", limpo):
            return _trecho(descricao, com.start(), com.end())
    if (dos_dois := _DOS_DOIS.search(limpo)) and re.search(r"\b(?:adulto|infantil)", pedido) and not _DOS_DOIS.search(pedido):
        return _trecho(descricao, dos_dois.start(), dos_dois.end())
    uteis = [d for d in dela if d[0] not in COMUNS]
    for n, (p, comeco, fim) in enumerate(uteis):
        if ((n < NO_COMECO and _OUTRA_CLASSE.match(p)) or (p == "multifuncional" and nome[0].startswith("impressora"))) and p[:6] not in pedido:
            return _trecho(descricao, comeco, fim)
    chamam = [n for n in (*nome[:1], *map(_primeira, nomes)) if n]
    achada = next((c for p, c, _ in dela if any(_e_o_nome(p, n) for n in chamam)), None)
    if achada and uteis and uteis[0][1] < achada and re.search(r"\b(?:para|p/)\s*(?:o |a |os |as |uso em )?$", limpo[:achada]):
        return comeco_da_compra(compra)
    return ""


def _resposta(decide: str, compra: Mapping[str, Any], porque: str = "", veredito: str = OUTRO, cabem: float | None = None, por: str | None = None, falta: str = "", a_mais: str = "") -> dict[str, Any]:
    return {"id": compra["id"], "decide": decide, "veredito": veredito, "cabem": cabem, "por": por, "porque": porque, "falta": falta, "a_mais": a_mais}


def frase(porque: str) -> str:
    """O motivo como frase inteira, porque ele vai para o processo."""
    return f"{porque[:1].upper()}{porque[1:].rstrip('.')}." if porque else ""


def _do_rotulo(item: Mapping[str, Any], limpo: str, descricao: str) -> str:
    """O número do catálogo sem a unidade ("capacidade: 480"), quando nenhuma unidade faz dele a medida do pedido, e o "duplex", que tem duas portas."""
    minhas = busca.faixas(item["texto"])
    for grupo, rotulo in (("volume", r"capacidade(?: total| liquida| minima| aproximada)?"), ("potencia", r"potencia(?: motor| nominal| minima)?")):
        m = re.search(rf"\b{rotulo}\W{{1,3}}(\d+(?:[.,]\d+)?)(?:\s*a\s*(\d+(?:[.,]\d+)?))?(?!\s*(?:{busca.SIGLA_DA_MEDIDA})\b)(?![\d.,]*\d)(?!\s*/)", limpo)
        if grupo in minhas and m and grupo not in busca.faixas(descricao):
            de, ate = (float((n or m[1]).replace(",", ".")) for n in m.groups())
            if not any(busca.combinam(minhas[grupo], frozenset(((de * vezes, ate * vezes),)), FOLGA_DA_MEDIDA) for vezes in (1, 1000)):
                return f'a compra diz "{_trecho(descricao, m.start(), m.end())}", e o pedido é de {_dita(grupo, min(minhas[grupo]))}'
    if (1, 1) in minhas.get("porta", ()) and (duas := re.search(r"\bduplex\b", limpo)):
        return f"pede 1 porta, e esta é de 2 portas ({_trecho(descricao, duas.start(), duas.end()).lower()})"
    return ""


def _pede_a_carga(item: Mapping[str, Any]) -> bool:
    """O pedido é da carga, e não da coisa: ele começa por "carga" ou "recarga", diz "recarga" em algum lugar, ou é o item "Carga extintor" do Catálogo Federal. O extintor "com carga de 4 kg" é o extintor."""
    todo, escrito = busca.sem_acento(item["texto"]).strip(), busca.sem_acento(item.get("escrito") or "").strip()
    return "recarga" in todo or any(_ENCHE.match(t) for t in (todo, todo.removeprefix(escrito).strip()))


def _outra_coisa(item: Mapping[str, Any], compra: Mapping[str, Any], nomes: Sequence[str]) -> str:
    """Por que o texto já diz que a compra é de outra coisa, com o trecho dela, ou ""."""
    descricao, nome = busca.direito(compra["descricao"]), _nome_do(item)
    dela, limpo = _palavras(descricao), busca.sem_acento(descricao)
    chamam = [n for n in (*nome[:1], *map(_primeira, nomes)) if n]
    achada = next((c for p, c, _ in dela if any(_e_o_nome(p, n) for n in chamam)), None)
    if nomes and chamam and achada is None:
        return f'a compra é de outra coisa: "{comeco_da_compra(compra)}"'
    if porque := contradiz(item, compra, True):
        return porque
    servico, todo = _SERVICO_NELA.match(limpo), busca.sem_acento(item["texto"])
    if _ENCHE.match(limpo):
        if not _pede_a_carga(item) and nome[0] not in _VEM_POR_CARGA:
            return f'a compra é do serviço: "{comeco_da_compra(compra)}"'
    elif servico and not re.search(rf"\b{servico[1][:7]}", todo):
        return f'a compra é do serviço: "{comeco_da_compra(compra)}"'
    if (feito := _FAZ_NELA.search(limpo)) and not re.search(r"\b(?:manutenc|consert|reparo|recarga)", busca.sem_acento(item["texto"])):
        return f'a compra é do serviço: "{_trecho(descricao, feito.start(), feito.end())}"'
    if sem := _sem_o_que_pede(item["texto"], nome, descricao):
        return f'a compra diz "{sem}"'
    no_comeco_dele = tuple(p for p, _, _ in _palavras(_ate_o_detalhe(item.get("escrito") or item["texto"])))[:TEXTO_CURTO]
    if outro := _exclui(tuple(dict.fromkeys((*nome, *no_comeco_dele))), dela):
        return f'a compra diz "{_trecho(descricao, outro[1], outro[2])}", e o pedido diz "{outro[0]}"'
    return (_outro_numero(item["texto"], descricao) or _outro_ph(" ".join(nome), descricao) or _outro_material(item["texto"], descricao)
            or _do_rotulo(item, limpo, descricao))


def ler(item: Mapping[str, Any], compra: Mapping[str, Any], nomes: Sequence[str] = ()) -> dict[str, Any]:
    """O que o texto da compra já deixa claro sobre ela. `nomes` são os outros nomes do item, que a IA deu."""
    if porque := _outra_coisa(item, compra, nomes):
        return _resposta(SAI, compra, porque)
    conta, descricao = _do_aluguel(item, compra) or trava.encaixar(item, compra, pelos_textos=True), busca.direito(compra["descricao"])
    if conta["nao"]:
        # a embalagem que o programa não soube ler, com uma quantidade escrita no texto, é a IA quem lê
        sobra = "não diz quant" in conta["porque"] and trava.contagens(busca.sem_acento(busca.sem_numero_do_edital(descricao)))
        return _resposta(DUVIDA if sobra else SAI, compra, frase(conta["porque"]), SEM_CONTA)
    nome, todas, dela = _nome_do(item), _do_pedido(item["texto"])[1], _palavras(descricao)
    conhecidas, chamam = (*todas, *(p for x in nomes for p, _, _ in _palavras(busca.direito(x)))), [n for n in (*nome[:1], *map(_primeira, nomes)) if n]
    uteis = [p for p, _, _ in dela if p not in COMUNS]
    estranhas = list(dict.fromkeys(p for p in uteis if not any(_mesma(p, c) for c in conhecidas)))
    faltam = [p for p in nome[1:] if not any(_mesma(p, d) for d, _, _ in dela)]
    meus_lados, seus_lados = _lados(busca.direito(item["texto"])), _lados(descricao)
    if meus_lados and seus_lados:
        falta = "não diz todas as medidas" if max(len(l.numeros) for l in seus_lados) < min(len(l.numeros) for l in meus_lados) else ""
    else:
        falta = nao_diz(item, compra) or ("não diz o tamanho" if meus_lados else "")
    if falta == "não diz o tamanho" and (um_so := _DE_LADO_A_LADO.search(busca.sem_acento(descricao))):
        falta = "não diz a largura" if um_so[1] == "comprimento" else "não diz o comprimento"
    if trava.quantas_vem(item) - {1} and not trava.quantas_vem(compra):
        falta = falta or FALTA_QUANTAS_VEM
    falta = falta or (f'não diz "{_como_o_pedido(item, faltam[0])}"' if faltam else "")
    if _VERDE.search(_ate_o_detalhe(item.get("escrito") or item["texto"])) and not _VERDE.search(busca.sem_acento(descricao)):
        falta = falta or 'não diz "biodegradável"'
    no_comeco = [p for p in estranhas if p in uteis[:NO_COMECO]]
    soltos = _soltos(item["texto"]) - _digitos(busca.sem_acento(f"{descricao} {compra['unidade'] or ''}"))
    if soltos:
        falta = falta or f"não diz {min(soltos, key=len)}"
    comeca = bool(uteis) and any(_e_o_nome(uteis[0], n) for n in chamam)
    suspeita = _so_pela_palavra(item, compra, nomes)
    claro = not soltos and comeca and not suspeita and not (no_comeco if not falta else estranhas)
    return {"comeca": any(_e_o_nome(p, n) for p in uteis[:DO_NOME] for n in chamam), "suspeita": suspeita} | _resposta(ENTRA if claro else DUVIDA, compra, conta["porque"], OUTRA_UNIDADE if conta["cabem"] else MESMO, conta["cabem"], conta["por"], falta, ", ".join(estranhas[:4]))


FALTA_QUANTAS_VEM = "não diz quantas unidades vêm na embalagem"


def pode_servir(item: Mapping[str, Any], compra: Mapping[str, Any]) -> bool:
    """Para o preço que aparece antes da IA, sem os outros nomes do item: a compra que o programa não tira, sem uma palavra que pode fazer dela outra coisa, que diz o nome do item nas duas primeiras palavras e que não esconde quantas vêm nela.
    O doce em "tablete" é achado pela mesma palavra do tablet, e o preço dele não diz nada."""
    lida = ler(item, compra)
    comeco = [p for p, _, _ in _palavras(busca.direito(compra["descricao"])) if p not in COMUNS][:2]
    return lida["decide"] != SAI and not lida.get("suspeita") and lida["falta"] != FALTA_QUANTAS_VEM and any(_e_o_nome(p, _nome_do(item)[0]) for p in comeco)


def o_que_leu(compra: Mapping[str, Any]) -> str:
    """As medidas que o programa leu na compra, para a IA não ter de achar nem poder contrariar: "100 unidades, 5 quilos"."""
    lidas = [_dita(g, m) for g, v in busca.faixas(trava.escrito(compra)).items() if g not in ("volt", "v") for m in sorted(v)[:2]]
    return ", ".join(list(dict.fromkeys([*(f"{trava.numero(n)} unidades" for n in sorted(trava.quantas_vem(compra))[:2]), *lidas]))[:5])
