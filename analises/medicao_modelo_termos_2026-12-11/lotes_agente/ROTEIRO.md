# Roteiro do agente classificador: a passada grande dos contratos que o termo não resolve sozinho

Este roteiro é para os agentes que classificam, um contrato por vez, os contratos públicos que a busca por termo da
captação não resolve sozinha. São 10 agentes Haiku em paralelo, cada um com contexto de 200 mil tokens e três lotes
seguidos. Nenhum agente chama modelo de linguagem na nuvem (nem o Bedrock, o serviço da AWS que serve o modelo, nem a
API da Anthropic), então o gasto em dólar é zero. Cada agente lê um lote, decide cada contrato e grava a resposta num
arquivo que o programa `classifica.py` (na pasta de cima) já sabe ler.

A pasta de trabalho é esta, `lotes_agente/`, dentro de `analises/medicao_modelo_termos_2026-12-11/` do repositório
contato. Na sala de hoje o caminho inteiro é
`/Users/ramonmoreira/contato.worktrees/medicao-agente-termos-2026-12-12/analises/medicao_modelo_termos_2026-12-11/lotes_agente/`,
e os comandos abaixo partem da pasta de cima dela (`cd` para `.../medicao_modelo_termos_2026-12-11` antes de rodar).

## 1. O que está nesta pasta

- `lote_01.jsonl` a `lote_26.jsonl`: 7.609 contratos, 293 por lote (o lote 26 tem 284), um por linha.
- `INDICE.json`: a conta por lote (contratos, caracteres e tokens estimados) e por termo (linhas no banco contra a
  contagem do estudo).
- `ROTEIRO.md`: este arquivo.
- `respostas_agente_lote_NN.jsonl`: a resposta de cada lote, gravada pelo agente ao fim do lote (seção 6). A pasta
  começa sem nenhuma.

De onde vieram os contratos. A oitava rodada da medição (`dados/medicao_modelo_termos_2026-12-11.md`, na pasta de
trabalho do Escritório) aplicou a regra "9 de 10" aos 116 termos do estudo de 11/12/2026: um termo resolve sozinho
quando 9 ou mais das 10 amostras lidas caem do mesmo lado (produto, módulo ou fora). Os 58 termos mistos ou sem amostra
lida somam 8.935 contratos na contagem do estudo, com repetição. O programa `prepara_lotes_agente.py` (pasta de cima)
refaz essa conta e fecha nos mesmos 58 termos e 8.935 contratos. Depois ele leu do banco, só com SELECT, os contratos do
PNCP (o Portal Nacional de Contratações Públicas) publicados de 10/12/2025 a 09/12/2026 que casam com esses termos.

Por que os lotes têm 7.609 linhas e não 8.935. Sete dos 58 termos são a versão com condição de outro termo do mesmo
produto (por exemplo "inteligência artificial, com licença" dentro de "inteligência artificial"). Os contratos deles já
estão no termo largo, e cada contrato aparece uma vez por produto e termo largo. Esses sete somam 1.359 contratos no
estudo, e 8.935 menos 1.359 dá 7.576. Os 33 a mais vieram do banco, que hoje tem alguns contratos a mais do que no dia
do estudo.

## 2. Quem faz quais lotes

| Agente | Lotes |
|---|---|
| 1 | lote_01, lote_02, lote_03 |
| 2 | lote_04, lote_05, lote_06 |
| 3 | lote_07, lote_08, lote_09 |
| 4 | lote_10, lote_11, lote_12 |
| 5 | lote_13, lote_14, lote_15 |
| 6 | lote_16, lote_17, lote_18 |
| 7 | lote_19, lote_20, lote_21 |
| 8 | lote_22, lote_23, lote_24 |
| 9 | lote_25, lote_26 |
| 10 | reserva: roda o `confere` da seção 6 nos 26 lotes e faz até três lotes que ainda estejam sem resposta completa |

## 3. Antes de cada lote, e a ordem de parar

1. Rode `python3 ~/.claude/limite/limite.py status`. Se a situação vier "acima", pare: não comece o lote, não grave
   nada e relate quais lotes já têm resposta. Essa leitura se repete antes de cada lote.
2. Rode `python3 prepara_lotes_agente.py confere lote_NN`. Se ele disser "faltam 0" e "linhas fora do formato 0", o
   lote já está feito: pule para o próximo da sua lista.
3. Nenhuma chamada a modelo na nuvem, nenhum comando em segundo plano (sem `&`, nohup ou disown) e nada escrito fora
   desta pasta. O agente não cria cartão, não mexe no banco nem no quadro e não edita os lotes nem a resposta de outro
   lote.

## 4. Como ler o lote

Cada linha de `lote_NN.jsonl` é um JSON com cinco campos:

| Campo | O que é |
|---|---|
| `id` | o identificador da linha, no formato `produto|termo|posicao`, em que a posição é a chave do contrato no PNCP. Vai copiado tal e qual para a resposta. |
| `produto` | o tipo de produto que o termo procura, pelo identificador da tabela abaixo. |
| `termo` | o termo de busca que trouxe o contrato. |
| `orgao` | o órgão público que comprou. |
| `objeto` | os primeiros 400 caracteres do objeto do contrato. Podem vir cortados no fim. |

No objeto, CPF e e-mail aparecem como `[CPF retirado]` e `[e-mail retirado]`, e umas poucas palavras foram trocadas
por sinônimo de mesmo sentido (fabricante, logotipo, agendamento, reagendamento, circunscrição).

Leia o lote em três partes com a ferramenta Read (`offset` 1, 101 e 201, com `limit` de 100) e não releia nada depois
de decidido. Um lote tem em média 37 mil tokens pela conta de caracteres divididos por 4 (o menor tem 33 mil e o maior
42 mil). Texto em maiúsculas e números longos ocupam mais tokens do que essa conta diz, e três lotes com as três
respostas chegam perto dos 200 mil tokens do contexto. Por isso o agente lê cada lote uma vez só, grava a resposta
assim que termina o lote e não repete contrato nenhum no relato final.

Os tipos de produto, pelo nome do catálogo (`instancias/produtos.toml`):

| `produto` | Nome no catálogo |
|---|---|
| `assistente_servidor` | Assistente do servidor (IA interna) |
| `treino_ia` | Treinamento de IA para vereadores e servidores |
| `protocolo` | Plataforma de atendimento, protocolo e processo digital |
| `papel_zero` | Papel Zero |
| `atendimento` | Atendimento ao cidadão no WhatsApp e no portal |
| `site` | Site da Câmara (no lugar do Portal Modelo do Interlegis) |
| `rpps` | Atendimento do instituto de previdência dos servidores (RPPS, o regime próprio de previdência) |
| `email` | E-mail da Câmara (no lugar do E-mail Legislativo) |
| `central_voz` | Central de voz com IA (telefone). O termo URA é a unidade de resposta audível, o menu falado do telefone. |
| `automacao` | IA para automação de tarefas do gabinete |
| `plataforma_contribuinte` | Plataforma do contribuinte e cobrança (IPTU, ISS e dívida ativa, os impostos e a dívida do município) |
| `participacao` | Participação do cidadão (no lugar do E-Democracia) |
| `ouvidoria` | Ouvidoria, e-SIC (o pedido de informação pela internet) e pesquisa de satisfação |
| `contribuinte` | Módulo do contribuinte (Fazenda) |
| `hospedagem` | Hospedagem dos sistemas da Câmara, com backup e suporte |
| `ata_legislativa` | Ata da sessão |
| `lembrete_consulta` | Lembrete e confirmação de consulta (Saúde) |
| `emendas` | Portal de transparência das emendas |
| `saae` | Atendimento do SAAE (o serviço municipal de água e esgoto) |
| `redes` | Leitura das redes sociais |
| `gabinete` | Gestão de gabinete (no lugar do SAAP, o sistema de gabinete que a Câmara dos Deputados distribui) |

## 5. As cinco respostas

A pergunta é sempre a mesma: em relação ao tipo de produto da linha, o que este contrato compra? O tipo de produto vale
para qualquer fornecedor, inclusive o produto de outra empresa. A decisão sai do objeto e do órgão, e de mais nada. O
mesmo contrato pode aparecer em dois produtos (por exemplo `treino_ia` e `assistente_servidor`), e cada linha responde
ao produto dela.

| Resposta | Quando | O que vai no campo `categoria` |
|---|---|---|
| produto nosso | o contrato compra o próprio sistema ou serviço digital desse tipo: licença, assinatura, locação, criação, implantação, manutenção, suporte ou hospedagem dele | `licenca`. No produto `treino_ia`, que é ele mesmo um curso, o curso ou treinamento em IA vai como `curso`, e o `classifica.py` conta `curso` como produto nosso só nesse produto. |
| módulo de sistema maior | esse tipo de produto aparece só como um módulo ou uma parte de um sistema maior, ou de um pacote com vários sistemas | `modulo` |
| serviço feito por pessoas | o contrato compra trabalho de pessoas (mão de obra, assessoria, consultoria, execução manual), e não um sistema | `servico_pessoas` |
| fora | nenhuma das anteriores | `outro`. Use `coincidencia` quando as palavras do termo aparecem só como número de processo ou de protocolo, sigla com outro sentido ou texto quebrado, e `curso` para curso, treinamento, palestra ou inscrição em evento em qualquer produto que não seja o `treino_ia`. |
| em dúvida | o objeto e o órgão não bastam para decidir entre duas respostas | a melhor das categorias acima, mais o campo `"duvida": true` na mesma linha |

As frases do Ramon que mandam na decisão:

- Papel Zero (12/12/2026): "Digitalização feita por empresa é justamente o papel zero." Quando o produto é o
  `papel_zero` e o contrato compra digitalização de documentos ou de acervo executada por empresa, com ou sem sistema
  junto, a resposta é produto nosso (`licenca`). Locação de impressora ou outsourcing de impressão que só cita
  digitalização fica em fora (`outro`), e consultoria arquivística sem digitalizar fica em serviço feito por pessoas.
  Esses dois limites são leitura da sessão de 12/12, mudável com a palavra dele.
- Módulo (09/12/2026 às 09:02): "Quando nosso produto aparece só como módulo de sistema maior, conta como não tem (não
  tem nosso sistema), mas com prioridade baixa." Por isso módulo é resposta própria, e nunca se soma a produto nosso.
- Serviço feito por pessoas (12/12/2026): "serviços feitos por pessoa entram no nosso alvo, só que com prioridade mais
  baixa". Também é resposta própria, separada de fora.
- Curso de IA (12/12/2026 às 16:41:43): "IA só conta quando for o tema principal." e "Se o curso de A para
  microempreendedores estiver dentro de algum contrato público, então é dentro." O "curso de A" é o transcritor de voz
  escrevendo "curso de IA". No produto `treino_ia`, o curso, o treinamento, a palestra ou o evento em que a IA é um
  tema entre outros, ou em que outro assunto é o tema principal, vai como `outro`. O curso de IA para
  microempreendedores que está dentro de um contrato público vai como `curso`, mesmo sem servidor na turma. Quando o
  título junta a IA a outra tarefa ("pesquisa de preços com uso de IA", "ETP e TR com IA") e não diz qual das duas é o
  tema principal, a linha fica em `curso` com `"duvida": true`, até a palavra dele. As duas frases valem só para curso
  e treinamento até ele dizer se valem também para sistema que traz IA como recurso. Esses limites são leitura do
  agente de 12/12, mudável com a palavra dele.

## 6. O formato da resposta, e como gravar

O arquivo é `respostas_agente_lote_NN.jsonl`, nesta pasta, com o mesmo `NN` do lote. Uma linha JSON por contrato, na
ordem do lote:

```
{"id": "papel_zero|digitalização de documentos|00000000000000-2-000001/2026", "modelo": "agente-haiku", "categoria": "licenca", "motivo": "digitalização do acervo executada por empresa", "entrada": 0, "saida": 0}
{"id": "protocolo|protocolo digital|00000000000000-2-000002/2026", "modelo": "agente-haiku", "categoria": "coincidencia", "motivo": "número de protocolo em compra de material", "entrada": 0, "saida": 0, "duvida": true}
```

- `id` é o `id` da linha do lote, copiado tal e qual. É por ele que o `classifica.py` casa a resposta com o contrato
  (a função `chave` monta `produto|termo|posicao`).
- `modelo` é sempre `"agente-haiku"`.
- `categoria` é uma destas seis palavras: `licenca`, `modulo`, `servico_pessoas`, `curso`, `coincidencia`, `outro`.
- `motivo` tem até 10 palavras.
- `entrada` e `saida` são 0, porque não houve chamada a modelo pago.
- `duvida` só aparece na resposta "em dúvida", com o valor `true`.

Como gravar, para um relançamento continuar de onde parou:

1. Grave o arquivo ao fim de cada lote, com uma escrita só (a ferramenta Write), e nunca espere terminar os três lotes.
   Um agente que cai no meio perde no máximo o lote em andamento.
2. Depois de gravar, rode `python3 prepara_lotes_agente.py confere lote_NN`. Ele diz quantas respostas válidas existem,
   quais `id` faltam e quais linhas saíram fora do formato. Se faltar algo, regrave o arquivo inteiro uma vez, com as
   linhas certas mais as que faltavam, e confira de novo.
3. Se o `confere` do passo 2 da seção 3 achar um arquivo que já existe mas está incompleto, leia esse arquivo, responda
   só aos `id` que faltam e regrave o arquivo inteiro com as linhas antigas e as novas.

## 7. Depois dos lotes

O relato de cada agente é curto: quais lotes gravou, quantas linhas em cada um, quantas dúvidas, a leitura do limite no
começo e no fim, e o que não bateu com este roteiro.

A soma das respostas, por produto e pelas frases dele (produto nosso, não tem com prioridade baixa, alvo de prioridade
baixa por serviço de pessoas, fora, e as dúvidas), sai sem modelo com o comando:

```
python3 prepara_lotes_agente.py conta
```

O `classifica.py compara` continua sendo o da amostra rotulada à mão (os 294 exemplos), porque ele precisa do rótulo à
mão que os lotes não têm.
