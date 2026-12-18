"""O vocabulário de compras públicas que liga o objeto de uma compra ao nome da classe do plano anual (item 9 do sistema 1, 18/12/2026).

Para que serve: em 576 das 580 linhas do plano de Contagem a descrição é só o nome da classe do catálogo federal ("PRESTAÇÃO DE SERVIÇOS DE
PESSOAL"), e o objeto de uma compra fala de outro jeito ("postos de trabalho de auxiliar de serviços gerais"). Cada par de expressões abaixo
diz que um jeito de falar do objeto e um jeito de falar da classe são o mesmo assunto. O vocabulário é de compras públicas do Brasil inteiro e não
conhece cidade. Entrada: o texto do objeto ou o nome da classe. Saída: o conjunto de conceitos que o texto tem. Nada aqui abre banco, usa rede
ou chama modelo. O resultado só vale como "o assunto bate": quem decide se a ligação é certa é contato/ligacao_conferida.py, que exige também
a secretaria e o valor.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache


def normalizar(texto: str | None) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto or "") if not unicodedata.combining(c))


# Vocabulário de compras públicas: o jeito que o objeto fala e o jeito que a classe do catálogo fala da mesma coisa. Serve a qualquer cidade.
CONCEITOS: tuple[tuple[str, str], ...] = (
    (r"loca\w+ d\w+ imove\w+|aluguel d\w+ imove\w+|imovel situado", r"imobiliario"),
    (r"loca\w+ (d\w+ )?(\w+ )?(veiculo|viatura|ambulancia|automove|onibus|van\b|caminh)", r"aluguel veiculo"),
    (r"limpeza|asseio|porteir|portaria|vigia|zelador|recepcion|apoio (tecnico|administrativo|operacional)|auxiliar|mao de obra|dedicacao exclusiva|terceiriz|motorista",
     r"servicos de pessoal|servicos de limpeza|especializado de limpeza|fornecimento de pessoal"),
    (r"vigilancia|seguranca (armada|desarmada|patrimonial)|monitoramento eletronico|brigad", r"servicos de seguranca"),
    (r"gas(es)? medicina|oxigenio|glp|gas liquefeito|nitrogenio", r"gases comprimidos|gas fixos"),
    (r"medicamento|farmac|insulina|farmaco", r"drogas e medicamentos"),
    (r"material medico|materiais medicos|insumos? hospitalar|curativo|seringa|agulha|cirurgic|odontologic|equipamentos? medic|ultrassom|monitor multi|tiras? reagente|cateter|sonda",
     r"medicos e cirurgicos|suprimentos hospitalares"),
    (r"mobiliari\w+ hospitalar|cama hospitalar|maca\b|leito", r"suprimentos hospitalares"),
    (r"formula\w* (infant|aliment|nutri)|dieta|enteral|suplemento", r"dieteticos"),
    (r"exame|laborator|consulta\w* (medica|especial)|procedimento\w* (medic|cirurg)|fisioterap|diagnostico por imagem|servicos medicos|hemodialise|citopatolog|anatomia",
     r"saude humana|medicos e odontologicos|servicos hospitalares"),
    (r"pericia medica|clinica medica|saude ocupacional|medicina do trabalho|atestado", r"saude humana"),
    (r"lavanderia|higienizacao de roupa|rouparia", r"lavanderia"),
    (r"veterinari|castracao|animais|caes e gatos|canil", r"veterinaria|forragens"),
    (r"combustive|gasolina|diesel|etanol|abastecimento de (veiculo|frota)", r"combustive"),
    (r"energia eletrica|eletricidade|cemig|consumo de energia", r"eletricidade"),
    (r"abastecimento de agua|agua tratada|esgoto|copasa|saneamento", r"distribuicao de agua|fornecimento e distribuicao de agua|saneamento"),
    (r"agua mineral|galao|galoes", r"bebidas nao alcoolicas"),
    (r"correio|postal|postagem|malote", r"postal"),
    (r"telefonia movel|smp\b|chip|linha\w* movel|celular", r"servico movel pessoal"),
    (r"telefonia fixa|stfc|pabx|ramal|ramais|voip", r"telefonia fixa|telefonico"),
    (r"internet|link dedicado|banda larga|conectividade|fibra", r"internet|links via radio|fibras oticas|telecomunicac"),
    (r"radiocomunica|radio digital|tetra\b|radios? (portat|comunic)", r"equipamentos diversos para comunicacoes|sem operador"),
    (r"impress(ao|oes) (corporativ|departamental|monocrom|laser)|outsourcing de impress|impressoras|reprograf|copias", r"outsourcing de impressao|servicos de copias|^impressoras"),
    (r"grafic|impressos|banner|folder|cartaz|adesiv|panfleto|faixas", r"reproducao publicacao e impressao|impressos diversos|cartazes"),
    (r"placa|sinalizacao visual|letreiro|totem", r"placas de identificacao"),
    (r"publicidade|propaganda|agencia de publicidade|divulgacao em|midia", r"publicidade"),
    (r"jornal|diario oficial|publicacao (de|em) (atos|editais|jorna)|assinatura de (jornal|revista)|clipping", r"jornais|publicacao comissionado|publicidade"),
    (r"software|sistema (de|web|integrad|informatiz)|licenca|licenciamento|saas|plataforma|subscricao|solucao (web|tecnolog|integrad)|assinatura (anual )?(de|do) (uso|acesso)",
     r"software|saas|paas|processamento de dados|tecnologia da informa|integracao de sistemas"),
    (r"computador|notebook|desktop|tablet|chromebook", r"^computadores"),
    (r"toner|cartucho|suprimento\w* de informatica|teclado|mouse|pen drive", r"suprimentos de informatica|pecas e acessorios para computadores"),
    (r"switch|roteador|access point|rack|cabeamento|firewall|rede logica", r"rede de tic|redes de tic|infraestrutura de tecnologia"),
    (r"servidor(es)? (de rede|tipo|fisico|rack)|storage|armazenamento de dados|backup|datacenter|data center|nuvem", r"armazenamento|infraestrutura de tecnologia|processamento de dados"),
    (r"ar condicionado|climatiza|split|refrigeracao", r"ar condicionado|refrigeracao|ventiladores"),
    (r"ventilador|climatizador|exaustor|circulador", r"ventiladores"),
    (r"elevador|plataforma elevatoria predial", r"elevadores|manutencao e reparo"),
    (r"manutencao (preventiva|corretiva|e reparo)|reparo|conserto|assistencia tecnica|calibra", r"manutencao e reparo|manutencao reparo|instalacao de outros bens"),
    (r"extintor|combate a incendio|hidrante|avcb", r"combate a incendio"),
    (r"mobiliari|cadeira|mesa\b|mesas|armario|estante|poltrona|longarina|gaveteiro", r"mobiliari|armarios"),
    (r"eletrodomestic|geladeira|fogao|micro ondas|liquidificador|freezer|bebedouro|eletroeletron", r"equipamentos e aparelhos de cozinha|cozinhar assar|purificacao de agua|tipo domestico|utensilios domesticos|refrigeracao|video|som"),
    (r"filtro|purificador|bebedouro", r"purificacao de agua|filtros"),
    (r"utensilio|panela|talher|copa e cozinha|descartave|copo", r"utensilios|garrafas|recepientes|vassouras|artigos de papel"),
    (r"material de limpeza|produtos? de limpeza|saneante|detergente|desinfetante|higiene", r"limpeza e polimento|artigos de papel|vassouras|coleta de materiais|sacos"),
    (r"expediente|papelaria|material de escritorio|caneta|clips", r"artigos para escritorio|papeis|itens diversos"),
    (r"papel (a4|sulfite)|resma", r"papeis e papeloes"),
    (r"carimbo|chaveiro|chaves", r"carimbos|itens diversos"),
    (r"uniforme|camiseta|fardamento|confeccao|jaleco|coletes?\b|vestuario|calcado", r"vestuario|tecidos|itens diversos"),
    (r"\bepis?\b|protecao individual", r"equipamentos individuais|fins especiais"),
    (r"kit\w* (de )?(materia\w+ )?escolar|material escolar|mochila", r"kit escolar"),
    (r"livro|didatic|paradidatic|acervo", r"livros|educacao e treinamento"),
    (r"brinquedo|jogos|playground|parquinho", r"jogos brinquedos|desporto"),
    (r"esportiv|bola|academia ao ar livre|atletismo", r"desporto|recreativos"),
    (r"corrida de rua|arbitragem|campeonato|jogos escolares", r"esportes recreativos|recreacao|educacao e treinamento"),
    (r"merenda|generos? alimentici|hortifruti|agricultura familiar|polpa|carne|arroz|feijao|leite", r"frutas verduras|fornecimento de comida|laticinios|alimentos|acucar|refeicao"),
    (r"cafe\b|acucar|cha\b", r"cafe cha|acucar"),
    (r"refeic|lanche|coffee|buffet|alimentacao (hospitalar|preparada|pronta)|marmit|quentinha|coquetel", r"fornecimento de comida|fornecimento de refeicao"),
    (r"curso|capacita|treinamento|formacao|palestra|congresso|seminario|inscricao|inscricoes", r"educacao e treinamento"),
    (r"concurso publico|processo seletivo|banca", r"educacao e treinamento|negocios tecnicos|gerencia gestao|suporte"),
    (r"show|artistic|apresentacao (musical|artistica|teatral)|cantor|banda|oficineiro|cache", r"artes cenicas"),
    (r"evento|palco|sonoriza|tenda|estrutura\w* (para|de) evento|trio eletrico|gradil|banheiro\w* quimic|som e luz", r"aluguel|recreacao|bens n c p|outros bens"),
    (r"transporte escolar|fretamento|transporte (de )?(aluno|estudante|passageir)|transporte adaptado", r"transporte rodoviario|transporte terrestre|pas sageiros"),
    (r"vale transporte|creditos? eletronic|cartoes? de transporte|passe\b|vale social", r"combinadas modalidades|transporte"),
    (r"motociclista|motofrete|motoboy", r"transporte"),
    (r"passagens? aerea|agencia\w* de viage|emissao de passage|bilhete", r"transporte aereo|agencia de viagens"),
    (r"veiculo\w* (novo|zero|adaptado|tipo)|aquisicao de (veiculo|ambulancia|caminh|onibus)|zero quilometro", r"veiculos sobre rodas|reboques"),
    (r"motocicleta", r"motocicletas"),
    (r"seguro", r"seguros"),
    (r"leilao|leiloeir", r"suporte|negocios tecnicos|comissao"),
    (r"residuo|coleta seletiva|aterro|limpeza urbana|varricao|lixo|capina", r"residuos|limpeza"),
    (r"poda|jardinagem|paisagis|arvore|arborizacao", r"agricultura reflorestamento|protecao ambiental"),
    (r"dedetiza|desinsetiza|pragas|desratiza", r"pragas|saneamento"),
    (r"drenagem|paviment|obras? de|construcao de|execucao d\w+ obra|reforma|revitalizac|urbaniza|contencao|recapeamento|implantacao d\w+ (parque|pista|praca|campo)|requalifica",
     r"construcao para obras|servicos de construcao|obras civis|outras obras"),
    (r"pintura|manutencao predial|manutencao de (proprios|predios|pracas|parques)|servicos comuns de engenharia", r"obras civis|especiais de servicos de construcao|acabamento|obras de engenharia"),
    (r"projetos? (executiv|basic|de engenharia|arquiteton)|gerenciamento de obras|engenharia consultiva|supervisao de obras|sondagem|topograf|laudo",
     r"servicos de engenharia|projeto de engenharia|engenharia de assessoramento|projetos relacionados|prospeccao|servicos tecnicos"),
    (r"semafor|sinalizacao (viaria|horizontal|vertical|semaforica|de transito)|mobilidade", r"sinalizacao de trafego|servicos de engenharia"),
    (r"radar|fiscalizacao eletronica|multas|autos? de infracao", r"miscelanea|integracao de sistemas|processamento de dados|intermediacao"),
    (r"banco arrecadador|institui\w+ financeir|arrecadacao|tarifa\w* bancari|pagamento por|cartao de (credito|debito)|maquininha", r"intermediacao financeira"),
    (r"consultoria|assessoria|estudos? (tecnic|economic)|diagnostico|planejamento estrategico", r"consultoria|gerencia gestao|negocios tecnicos|assessoria"),
    (r"juridic|advoca", r"juridic"),
    (r"contabil|auditoria|atuarial", r"contabilidade|auditoria"),
    (r"tribut|issqn|icms|valor adicionado|\bvaf\b", r"tributacao|consultoria"),
    (r"digitaliza|guarda de documentos|arquivo fisico|gestao documental", r"digitalizacao|armazenagem"),
    (r"bandeira", r"bandeiras"),
    (r"trofeu|medalha|insignia|distintivo", r"distintivos|itens diversos"),
    (r"fotograf|filmagem|camera|drone", r"fotogra|camaras|teleguiadas|video"),
    (r"microfone|caixa de som|caixas de som|amplificador|projetor|televis|audiovisual", r"microfones|som|video|projecao|televisores|amplificadores"),
    (r"ilumina|luminaria|lampada|led\b|natal", r"iluminacao eletrica"),
    (r"gerador", r"geracao e distribuicao de energia|manutencao e reparo|aluguel"),
    (r"material de construcao|cimento|areia|tinta|ferrag|pre moldad|tubos", r"materiais diversos para construcao|pre fabricados|ferramentas"),
    (r"funera|sepultamento|urna|acolhimento|abrigo|casa de passagem", r"sociais|miscelanea|comissao"),
    (r"estagi", r"agencias de empregos|profissionais|negocios"),
)
_CONCEITOS = tuple((re.compile(o), re.compile(c)) for o, c in CONCEITOS)

# O assunto de cada secretaria, para ler a secretaria no objeto quando o portal diz só "Unidade Única".
TEMAS: tuple[tuple[str, str, str], ...] = (
    ("saude", r"saude", r"\bsaude\b|\bsus\b|\bsamu\b|\bubs\b|\bupas?\b|hospital|\bfms\b|medicament|pacientes?"),
    ("transito", r"transito|transporte|mobilidade", r"transcon|autarquia municipal de transito|semafor"),
    ("ensino_medio", r"fundacao de ensino", r"\bfunec\b|fundacao de ensino"),
    ("educacao", r"educacao", r"secretaria municipal de educacao|rede (publica )?(municipal )?de (ensino|educacao)|rede publica|\bfme\b|escolas? municipa|alunos|estudantes|merenda|educacao infantil|cemeis?"),
    ("parques", r"parques", r"\bparc\b|parques e pracas"),
    ("assistencia", r"desenvolvimento social|assistencia social", r"\bcras\b|\bcreas\b|assistencia social|desenvolvimento social|\bfmas\b|\bsuas\b|restaurante popular"),
    ("defesa", r"defesa social|seguranca publica", r"guarda (civil|municipal)|defesa social|defesa civil"),
    ("cultura", r"cultura", r"secretaria municipal de cultura|\bcultura\b|cultural"),
    ("esporte", r"esporte", r"esporte|esportiv|lazer"),
    ("obras", r"obras", r"secretaria municipal de obras|concorrencia eletronica|drenagem|paviment"),
    ("servicos_urbanos", r"servicos urbanos", r"servicos urbanos|limpeza urbana|cemiterio"),
    ("ambiente", r"meio ambiente", r"meio ambiente|ambiental|animais"),
    ("fazenda", r"fazenda", r"secretaria municipal de fazenda|issqn|tributar"),
    ("tecnologia", r"tecnologia da informacao", r"secretaria municipal de tecnologia"),
    ("comunicacao", r"comunicacao", r"secretaria municipal de comunicacao|publicidade|jornal"),
    ("procuradoria", r"procuradoria", r"procuradoria"),
    ("habitacao", r"habitacao", r"habitac|regularizacao fundiaria|reassentamento"),
    ("mulher", r"mulher", r"\bmulher(es)?\b|juventude"),
    ("direitos", r"direitos humanos", r"direitos humanos|idoso|conselho tutelar|crianca e (do )?adolescente"),
    ("economia", r"desenvolvimento economico", r"desenvolvimento economico|turismo|empreendedor"),
    ("trabalho", r"trabalho", r"trabalho e geracao de renda|\bsine\b|qualificacao profissional"),
    ("urbano", r"desenvolvimento urbano", r"desenvolvimento urbano|uso do solo"),
    ("controle", r"controladoria|controle interno", r"controladoria"),
    ("planejamento", r"planejamento", r"secretaria municipal de planejamento"),
    ("governo", r"governo", r"secretaria municipal de governo"),
    ("administracao", r"administracao", r"secretaria municipal de administracao|administracao direta|servidores municipais"),
)
_TEMAS = tuple((nome, re.compile(s), re.compile(o)) for nome, s, o in TEMAS)

_VAZIAS = frozenset(["a", "ao", "aos", "as", "com", "da", "das", "de", "do", "dos", "e", "em", "na", "nas", "no", "nos", "o", "os", "ou", "para", "pela", "pelas", "pelo", "pelos", "por", "que", "sob", "um", "uma", "n", "conforme", "contratacao", "empresa", "especializada", "prestacao", "servico", "servicos", "municipio", "contagem", "municipal", "prefeitura", "secretaria", "aquisicao", "eventual", "futura", "registro", "preco", "precos", "objeto", "atender", "atendimento", "demandas", "necessidades", "condicoes", "exigencias", "estabelecidas", "termo", "referencia", "edital", "anexos", "pregao", "eletronico", "processo", "administrativo", "visando", "presente", "contrato", "fornecimento", "outros", "diversos", "mg", "publico", "publica", "torna", "se", "portal", "compras", "publicas", "pessoa", "juridica", "mediante", "modalidade", "meio", "bem", "como", "item", "itens", "lote", "lotes"])


@lru_cache(maxsize=20000)
def texto_plano(texto: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", normalizar(texto).lower()).strip()


@lru_cache(maxsize=20000)
def conceitos_do_objeto(objeto: str | None) -> frozenset[int]:
    t = texto_plano(objeto)
    return frozenset(i for i, (o, _) in enumerate(_CONCEITOS) if o.search(t))


@lru_cache(maxsize=5000)
def conceitos_da_classe(classe: str | None) -> frozenset[int]:
    t = texto_plano(classe)
    return frozenset(i for i, (_, c) in enumerate(_CONCEITOS) if c.search(t))


@lru_cache(maxsize=5000)
def tema_da_secretaria(nome: str | None) -> str | None:
    t = texto_plano(nome)
    return next((tema for tema, s, _ in _TEMAS if s.search(t)), None)


@lru_cache(maxsize=20000)
def temas_do_objeto(objeto: str | None) -> frozenset[str]:
    t = texto_plano(objeto)
    return frozenset(tema for tema, _, o in _TEMAS if o.search(t))


@lru_cache(maxsize=20000)
def palavras(texto: str | None) -> tuple[str, ...]:
    """As palavras que dizem alguma coisa, cortadas em 7 letras para plural e conjugação caírem na mesma."""
    return tuple(p[:7] for p in texto_plano(texto).split() if len(p) > 2 and p not in _VAZIAS and not p.isdigit())
