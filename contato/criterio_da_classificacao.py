"""O critério da classificação do contrato: o texto que diz como ler o objeto, com identificador de versão (13/12/2026).

Entrada: nenhuma. Este arquivo é só o texto e a régua.
O que tem aqui:
1- TEXTO é o critério que quem lê o objeto segue (o agente da leitura grande de 12/12/2026 e o modelo da nuvem na
   leitura diária). Ele saiu do texto já usado na leitura grande (a constante SISTEMA de
   analises/medicao_modelo_termos_2026-12-11/classifica.py e as seções 5 do ROTEIRO.md dos 26 lotes e 3 das instruções
   da releitura das dúvidas) e das frases do Ramon, citadas com a data. Nenhuma regra daqui vem de outro lugar.
2- VERSAO identifica o TEXTO. Cada resposta gravada em classificacao_do_contrato_potencial guarda a versão
   (coluna versao_do_criterio, migração 0022). Quem mudar uma palavra do TEXTO cria uma versão nova e deixa a antiga em
   TEXTOS, e o teste tests/test_criterio_da_classificacao.py reprova o texto mudado com a versão igual.
3- classificacao_da_categoria traduz a categoria da resposta (seis valores) para a classificação da tabela (quatro
   valores), que é o que contato/situacao.py lê. A régua é a da medição de 12/12/2026 (pelo_criterio, no classifica.py):
   licença, e curso no produto que é ele mesmo um curso, é produto_nosso, módulo é modulo, serviço feito por pessoas é
   servico_de_pessoas, e curso fora do treino_ia, outro assunto e coincidência de palavra ficam fora (decisão 980 do
   registro do Escritório).
O que este texto não decide: a frase do Ramon sobre o curso de uma tarefa feita com IA (decisão 982) diz que o contrato
conta e que, pelo teor, ele é curso de IA completo ou sistema. Ela não diz como o teor separa os dois nem em qual
produto o caso "sistema" fica gravado. Até ele dizer, o TEXTO manda só o que a frase garante: o contrato conta, e no
produto treino_ia a categoria é curso.
Saída: VERSAO, TEXTO, TEXTOS, CATEGORIAS e classificacao_da_categoria.
"""
from __future__ import annotations

import re

VERSAO = "2026-12-13"
PADRAO_DA_VERSAO = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}(\.[0-9]+)?$")
CATEGORIAS = ("licenca", "modulo", "servico_pessoas", "curso", "coincidencia", "outro")
# O único produto do catálogo que é, ele mesmo, um curso. Nele a categoria "curso" é o produto.
PRODUTO_QUE_E_CURSO = "treino_ia"
# O modelo da nuvem lê também a compra em andamento que o termo de busca acha, e não só o contrato. Pergunta da sessão
# ao Ramon em 13/12/2026: "Espera a sua decisão sobre o modelo ler também a compra ainda em andamento que a palavra
# larga acha. Recomendo que leia", e a resposta dele: "9- OK". É aqui que se troca: com False, a leitura diária volta a
# ler só o contrato (contato/classificacao_do_contrato.py, sem_resposta) e a compra aberta volta a valer como
# "comprando agora" com qualquer resposta (contato/situacao.py, _ETAPA_COM_LEITURA).
LE_A_COMPRA_EM_ANDAMENTO = True
# As compras por credenciamento (12) e por concurso (3) entram na tabela publicacao desde 20/12/2026 (item 0.1.16 do
# sistema de compras, Decisão 37, para o piloto de Contagem ter essas compras pela lista da captação), mas a venda da
# Bring Data não as trata como oportunidade: elas não viram "comprando agora" (contato/situacao.py), não entram na
# evidência do órgão e não vão ao modelo da nuvem (contato/classificacao_do_contrato.py). Os códigos são os do Portal
# (a tabela de modalidades do manual do PNCP). Para a venda passar a ler uma delas, tira-se o código desta lista, e o
# leitor de hora em hora (carga_mapa/laco.py, MODALIDADES_OUTRAS) já grava as duas.
MODALIDADES_FORA_DA_VENDA = (12, 3)
SQL_MODALIDADE_FORA_DA_VENDA = f"COALESCE(p.modalidade, 0) IN ({', '.join(str(m) for m in MODALIDADES_FORA_DA_VENDA)})"

TEXTO = """Você confere contratos públicos brasileiros. Você recebe o nome de um tipo de produto de software, o termo de busca que achou o contrato, o órgão comprador e o objeto do contrato (só os primeiros 400 caracteres, que podem vir cortados). Diga em qual categoria o contrato cai em relação a esse tipo de produto. O tipo de produto vale para qualquer fornecedor, inclusive o produto de outra empresa. O termo de busca é só a rede que achou o contrato: nenhum termo decide sozinho, e a decisão sai do objeto e do órgão.

Categorias:
- licenca: o contrato compra o próprio sistema ou serviço digital desse tipo, como licença, assinatura, locação, criação, implantação, manutenção, suporte ou hospedagem dele.
- modulo: esse tipo de produto aparece só como um módulo ou uma parte de um sistema maior, ou de um pacote com vários sistemas.
- servico_pessoas: o contrato compra trabalho feito por pessoas (mão de obra, assessoria, consultoria, execução manual), e não um sistema.
- curso: curso, treinamento, capacitação, palestra, congresso ou inscrição em evento.
- coincidencia: as palavras do termo aparecem só como número de processo ou de protocolo, como sigla com outro sentido ou como texto quebrado, sem relação com o que se compra.
- outro: nenhuma das anteriores.

Regra do Papel Zero (Ramon, 12/12/2026: "Digitalização feita por empresa é justamente o papel zero."): quando o tipo de produto é o Papel Zero e o contrato compra o serviço de digitalização de documentos ou de acervo executado por uma empresa, com ou sem sistema junto, a categoria é licenca, e não servico_pessoas. Locação de impressora ou outsourcing de impressão que só cita digitalização continua em outro, e consultoria arquivística sem digitalizar continua em servico_pessoas.

Regra do módulo (Ramon, 09/12/2026: "Quando nosso produto aparece só como módulo de sistema maior, conta como não tem (não tem nosso sistema), mas com prioridade baixa."): modulo é resposta própria, e nunca se soma a licenca.

Regra do sistema inteiro de gestão (confirmada pelo Ramon em 12/12/2026): nos tipos de produto do instituto de previdência dos servidores (rpps) e do serviço de água e esgoto (saae), o contrato que compra o sistema de gestão do instituto ou do serviço como um todo (folha, cadastro, arrecadação, faturamento e o resto), e não só o atendimento, é modulo.

Regra do serviço feito por pessoas (Ramon, 12/12/2026: "serviços feitos por pessoa entram no nosso alvo, só que com prioridade mais baixa"): servico_pessoas é resposta própria, separada de outro.

Regra do curso de IA (Ramon, 12/12/2026: "IA só conta quando for o tema principal." e "Se o curso de A para microempreendedores estiver dentro de algum contrato público, então é dentro.", em que "curso de A" é o curso de IA): quando o tipo de produto é o treinamento de IA, que é ele mesmo um curso, o curso, o treinamento, a palestra ou o evento de IA é curso. Quando a IA é um tema entre outros, ou outro assunto é o tema principal, a categoria é outro. O curso de IA para microempreendedores que está dentro de um contrato público é curso, mesmo sem servidor na turma.

Regra do curso sobre uma tarefa feita com IA (Ramon, 13/12/2026: "Conta. Dependendo do teor, curso de IA completo, dependendo, sistema."): o curso sobre uma tarefa feita com IA, como "pesquisa de preços com uso de IA", conta. Quando o tipo de produto é o treinamento de IA, a categoria é curso.

Regra do que fica fora (Ramon, 13/12/2026: "Para mim é óbvio que curso sem IA, outro assunto e coincidência de palavra fica fora."): curso sem IA, outro assunto e coincidência de palavra ficam fora, nas categorias curso (em todo tipo de produto que não é o treinamento de IA), outro e coincidencia.

Dúvida (Ramon, 13/12/2026: "Mas se é dúvida dúvida mesmo, então entra na tabela como dúvida, uai."): quando o objeto e o órgão não bastam para decidir entre duas categorias, responda a melhor delas e ponha "duvida": true.

Responda só com um JSON de uma linha: {"categoria": "<uma das seis>", "motivo": "<até 15 palavras>", "duvida": <true ou false>}"""

# Todo texto que já foi publicado, pela versão. A versão antiga fica aqui quando o texto mudar.
TEXTOS = {VERSAO: TEXTO}


def classificacao_da_categoria(produto: str, categoria: str) -> str:
    """A categoria da resposta na régua de quatro valores da tabela, ou ValueError na categoria desconhecida."""
    if categoria not in CATEGORIAS:
        raise ValueError(f"categoria tem de ser uma de {list(CATEGORIAS)}")
    if categoria == "licenca" or (categoria == "curso" and produto == PRODUTO_QUE_E_CURSO):
        return "produto_nosso"
    if categoria == "modulo":
        return "modulo"
    if categoria == "servico_pessoas":
        return "servico_de_pessoas"
    return "fora"
