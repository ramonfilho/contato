"""O fabricante que o pedido da compra indica, lido do texto de cada item (01/01/2027).

Para que serve: a lei só deixa indicar fabricante ou modelo com o motivo escrito (Lei 14.133/2021, art. 41, I), e o documento sem ele não é enviado. Para isso alguém tem de saber que o item indica um.
Entrada: o texto do item, como a pessoa escreveu. Processamento: procura um fabricante ou nome comercial conhecido, o nome que vem depois de "marca" ou "fabricante", e o código de modelo, como
CF258A ou MMT-399A. O que o texto cita só para dizer com o que o produto funciona ("para impressora HP", "compatível com Zebra"), ou como exemplo ("ou similar", "tipo"), não é escolha.
Saída: Achado(nome, escolhe), ou None quando o texto não fala de fabricante nenhum.
Limite: o fabricante que não está na lista, sem a palavra "marca" nem código de modelo, passa sem ser visto. Um nome novo entra em CONHECIDOS.
De onde vem a lista: dos nomes escritos depois de "marca" e "fabricante" em 33.902 textos de compras públicas, lidos um a um, sem os que também são palavra comum, e dos mais usados em informática,
saúde e veículos. Quem usa: contato/entrada_da_escrita.py e contato/escrita_da_compra.py. Como se prova: tests/test_fabricante_no_pedido.py.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from contato.redator_palavras import simples


class Achado(NamedTuple):
    nome: str          # como a pessoa escreveu, com o modelo quando ele vem junto: "HP CF258A"
    escolhe: bool          # falso quando o nome só diz com o que o produto funciona, ou é exemplo


CONHECIDOS = frozenset("""
hp zebra dell lenovo epson brother canon samsung lexmark xerox ricoh kyocera konica minolta pantum okidata elgin bematech datamax honeywell argox acer asus apple ipad iphone macbook motorola xiaomi intelbras hikvision
dahua cisco ubiquiti mikrotik tp-link d-link fortinet furukawa logitech kingston sandisk seagate toshiba nvidia ryzen multilaser philco panasonic sony jbl shure yealink grandstream leucotron hpe latitude optiplex thinkpad
thinkcentre laserjet deskjet officejet ecotank maxprint c3tech pilot bic faber-castell tilibra foroni acrilex compactor chamex ripax tramontina mercur scotch post-it pritt tenaz cascorez acrimet
microsoft windows autodesk autocad adobe photoshop oracle vmware veeam kaspersky bitdefender mcafee sketchup coreldraw corel solidworks totvs zoom revit
accu-chek accuchek accucheck onetouch freestyle roche medtronic abbott abbot siemens philips mindray dixtal draeger drager fanem baumer ibramed instramed lifemed leistung takaoka indrel labtest bioclin wiener kavo gnatus dabi dentemed
dentsply maquira descarpack supermax cremer nexcare bigfral pampers plenitud coloplast convatec hollister molnlycke fresenius novartis astrazeneca allergan sanofi pfizer bayer novalgina tylenol lantus trulicity ozempic humalog
pediasure ensure ketocal peptamen isosource nutren aptamil neocate nestle danone prodiet trophic guardian mucambo samtronic santronic omron gtech g-tech microlife littmann welch fujifilm agfa esaote cristofoli schuster biodinamica
fiat volkswagen volkswagem chevrolet renault peugeot citroen toyota nissan hyundai honda yamaha suzuki kawasaki mitsubishi iveco scania volvo agrale marcopolo volare mercedes mercedes-benz ford jeep randon caterpillar komatsu jcb xcmg
massey valtra yanmar stihl husqvarna bosch makita dewalt vonder gedore tekna branco toyama schulz chiaperini motomil pirelli goodyear michelin bridgestone firestone dunlop maggion lubrax petronas castrol ipiranga texaco mobil cofap nakata
monroe tigre amanco krona fortlev tigre suvinil vedacit weg ebara schneider ksb flygt dancor lorenzetti deca docol duratex eternit brastemp consul electrolux esmaltec midea gree springer daikin fujitsu komeco elgin lg gelopar metalfrio
ibbl libell britania mondial arno walita cadence oster philco singer penalty topper kanxa nike adidas olympikus umbro wilson speedo nescau toddy bombril ype omo ariel minuano veja pinho-sol qboa bauducco marilan sadia perdigao seara
aurora-alimentos piracanjuba itambe italac nescafe maguary coca-cola antarctica fanta sprite pepsi havaianas otis thyssenkrupp schindler playstation xbox nintendo lego xalingo taurus glock
""".split()) - {"branco", "veja", "mobil", "guardian", "zoom", "windows", "welch"}
# o nome comercial que virou o nome da coisa. Quem o escreve não está escolhendo o fabricante
VIROU_NOME = frozenset("band-aid bandaid durex cotonete bombril xerox post-it isopor gillette modess maizena maisena qboa munck insulfilm insulfim velcro pirex lego jet-ski".split())
# depois de "marca" e "fabricante", o que não é nome de ninguém
_NAO_E_NOME = frozenset("""a o as os um uma e ou de do da dos das em no na nos nas com sem para por que se ao conforme texto textos dagua pagina passo ponto tempo propria proprio sugerida sugeridas igual similar similares equivalente superior comercial
registrada reconhecida conhecida conceituada renomada nacional nacionais importada importado original originais generico generica oficial padrao referencia referencial referenciada indicada definida definir escolhida aprovada aprovadas ofertada
oferecida cotada licitada existente livre qualquer diversa diversas diversos varias varios modelo marca fabricante data prazo validade lote numero nome cor cores deve devera deverao devem tipo primeira segunda boa qualidade linha informar
especificar registro registros radiopaca radiopacas agua peso composicao prefeitura secretaria municipio produto item sera ser seja nao ja ate mais menos gravada gravado impressa impresso estampada bordada dor indelevel vazio""".split())
_PALAVRA = re.compile(r"[^\W_]+(?:[-&][^\W_]+)*")
_DITO = re.compile(r"\b(?:marcas?|fabricantes?)\s*(?:/\s*(?:modelo|fabricante)\s*)?[:=–-]?\s*[\"“']?\s*")
# letras e depois pelo menos três algarismos, ou letras, traço e algarismos: CF258A, ZD220, TN-1060, MMT-399A
_CODIGO = re.compile(r"[a-z]{1,3}\d{3,5}[a-z]{0,3}|[a-z]{2,4}-\d{3,5}[a-z]{0,2}\d?")
_PLACA = re.compile(r"[a-z]{3}-?\d(?:\d|[a-j])\d{2}")          # a placa do veículo, e não um modelo
# as letras de norma, de medida e de classe, que também vêm antes de um número
_DE_NORMA = re.compile(r"(?:n?br|abnt|nr|iso|iec|astm|ansi|asme|din|sae|awg|rdc|ca|cas|cp|cpii?|dn|pn|ip|fck|mpa|aro|ral|sch|ddr|usb|pci|rs|rj|rg|cat|cid|cm|mm|ml|mg|kg|km|kv|kva|kw|va|gb|tb|mb|mhz|ghz|hz|dpi|ppm|rpm|psi|lm|btu|"
                       r"un|und|cx|pct|fr|ch|ph|uv|uva|uvb|fps|pff|epi|cnae|catmat|catser|sigma|cod|ref|art|lei|n|no|nº|t|e|h|r|s|q|p|l|v|w|c|x|o|m|g|i|ms|mt|mts|lt|lts|ins|cfm|cr|lr|aisi|inox|tam|ate|com|de|por|lote|ano|item|kit|br|mg|"
                       r"vit|omega|cl|nylon|pa|pe|pp|ps|pet|hdmi|lga|am|sn|cob|smd|hk|ua|aa|mod|tipo|plus|hb|cv|hp|ac|dc|az|eb|pb|mb|ci|npb|nm|kp|dmx|rgb|cbr|abs|to|ieee|hfc|er|cd|crm|cas|a|b|d|f)-?\d")
_SO_FUNCIONA = re.compile(r"\b(?:para|pra|p|compative(?:l|is)|adaptave(?:l|is)|aplicave(?:l|is)|aplicacao|funcion\w+|usad[oa]s?|uso|utilizad[oa]s?|acoplave(?:l|is)|destinad[oa]s?|referencia|tipo|similar(?:es)?|semelhantes?|equivalentes?|ref)\b")
_DA_COISA = re.compile(r"\b(?:do|da|dos|das|no|na|nos|nas)\s+(?!(?:marca|fabricante|linha|modelo|empresa)\b)[a-z][\w-]*(?:\s+[\w-]+)?\s*$")
# a coisa em que o produto é usado. Em "filtro ônibus Iveco" o nome é do ônibus, e em "ônibus Iveco" é do que se compra
_VEICULO = r"(?:veiculos?|carros?|automove(?:l|is)|caminh(?:ao|oes)|caminhonetes?|camionetes?|(?:micro[- ]?)?onibus|vans?|furg(?:ao|oes)|motos?|motocicletas?|trator(?:es)?|retro(?:escavadeiras?)?|carregadeiras?|escavadeiras?|ambulancias?|picapes?|pick-?ups?|utilitarios?|suvs?|hatchs?|sed(?:an|a)s?|patrol|motoniveladoras?|rolo compactador)"
_COISA = re.compile(rf"\b(?:impressoras?|copiadoras?|multifunciona(?:l|is)|glicosimetros?|monitor(?:es)? de glicemia|maquinas?|aparelhos?|equipamentos?|motor(?:es)?|pecas|linha|{_VEICULO})\s+(?:[a-z]+\s+)?$")
_COMECA_NELA = re.compile(rf"(?:\W*(?:\d+|lote|item|novas?|novos?|aquisicao|compra|de|do|da)\b)*\W*(?:impressora|copiadora|multifuncional|glicosimetro|monitor|maquina|aparelho|equipamento|motor|motobomba|bomba|gerador|rocadeira|cortador|ar[- ]condicionado|projetor|compressor|soprador|quadriciclo|lavadora|motosserra|motopoda|radio|{_VEICULO})")
_DE_VEICULO = frozenset("fiat volkswagen volkswagem chevrolet renault peugeot citroen toyota nissan hyundai honda yamaha suzuki kawasaki mitsubishi iveco scania volvo agrale marcopolo volare mercedes mercedes-benz ford jeep randon caterpillar komatsu jcb xcmg massey valtra yanmar".split())
_EXEMPLO = re.compile(r"\b(?:ou|e/ou)\s+(?:de\s+)?(?:qualidade\s+)?(?:similar(?:es)?|equivalentes?|superior(?:es)?|melhor|compative(?:l|is)|outra marca)\b|\b(?:somente|apenas|so)?\s*(?:como|de|por|para) referencia\b|\bequivalentes? ou\b|\bpode ser de outr[ao] (?:marca|fabricante)\b")
_TRES_M = re.compile(r"\b3M\b(?=\s+(?:[A-Z]{0,2}\d{3,}|[Ss]cotch|[Aa]ura|[Ll]ittmann|[Nn]excare|[Vv]etbond))")


def _escolhe(antes: str, tudo: str, nome: str, dito: bool) -> bool:
    """`antes` é o texto do item até o nome. Só conta o pedaço da mesma frase, e as quatro palavras mais perto do nome. `dito` é o nome que veio depois de "marca" ou "fabricante"."""
    perto = " ".join(re.split(r"[,;()]|\. ", antes)[-1].split()[-4:])
    original = re.search(r"\boriginal$", perto) is not None
    de_outra_coisa = not dito and not original and not _COMECA_NELA.match(tudo) and (nome in _DE_VEICULO or _COISA.search(antes) is not None)
    return not (_SO_FUNCIONA.search(perto) or _DA_COISA.search(perto) or _EXEMPLO.search(tudo) or de_outra_coisa)


def _e_codigo(palavra: str) -> bool:
    return _CODIGO.fullmatch(palavra) is not None and not _DE_NORMA.match(palavra) and not _PLACA.fullmatch(palavra)


def _achados(texto: str) -> list[Achado]:
    tudo = simples(texto)
    if len(tudo) != len(texto):          # a letra que muda de tamanho sem o acento. As posições de um não serviriam ao outro
        texto = tudo
    palavras, depois_da_marca, saem, ate = list(_PALAVRA.finditer(texto)), {m.end() for m in _DITO.finditer(tudo)}, [], -1
    de_tres_m = {m.start() for m in _TRES_M.finditer(texto)}
    for n, m in enumerate(palavras):
        p = simples(m[0])
        if m.start() < ate:
            continue
        dito = m.start() in depois_da_marca and p not in _NAO_E_NOME and len(p) > 1 and not p.isdigit()
        de_potencia = p == "hp" and re.search(r"[\d/½¼]\s*$", texto[:m.start()]) is not None          # "motor de 5 HP"
        de_chave = p == "philips" and re.search(r"\b(?:chaves?|parafusos?|fenda|ponta|bits?)\b[^,;]*$", tudo[:m.start()]) is not None
        de_cor = p == "bic" and re.search(r"\bazul\s*$", tudo[:m.start()]) is not None
        conhecido = (p in CONHECIDOS or p in VIROU_NOME) and not (de_potencia or de_chave or de_cor)
        if not (dito or conhecido or m.start() in de_tres_m or _e_codigo(p)):
            continue
        fim = m.end()
        for seguinte in palavras[n + 1:n + 4]:          # o modelo vem logo depois do nome: outro nome conhecido, um código, ou um número sozinho depois de nome com maiúscula
            s = simples(seguinte[0])
            if texto[fim:seguinte.start()].strip() or not (s in CONHECIDOS or _e_codigo(s) or (seguinte[0][:1].isupper() and not seguinte[0].isupper() and s not in _NAO_E_NOME)):
                break
            fim = seguinte.end()
        ate = fim
        saem.append(Achado(" ".join(texto[m.start():fim].split()), p not in VIROU_NOME and _escolhe(_DITO.sub(" ", tudo[:m.start()]) if dito else tudo[:m.start()] + " ", tudo, p, dito)))
    return saem


def achar(texto: str) -> Achado | None:
    """O fabricante, o nome comercial ou o modelo que o texto indica. A escolha vale mais que a citação: em "toner HP CF258A para impressora HP", o item é da HP."""
    achados = _achados(" ".join((texto or "").split()))
    return next((a for a in achados if a.escolhe), achados[0] if achados else None)
