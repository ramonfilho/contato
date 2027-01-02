## Sem tag, 02/01/2027 (branch pagina-do-estudo-2027-01-02)

**A página do estudo técnico confirma a forma e o tipo da compra antes de escrever o estudo (Ramon, 02/01/2027, às 09:01:17). Primeira versão, para ele ver. Os testes vêm depois do ok dele.**

- No alto fica o quadro do que foi pedido, no lugar do título da compra. O histórico fica no fim (`pagina` em `contato/tela_da_compra.py`).
- A forma e o tipo vêm em duas listas, com a sugestão já escolhida quando ela tem base. Um botão só grava as duas coisas e manda escrever o estudo (`_confirmar_e_escrever` e `_confirmar`). Quem abre o estudo antes de confirmar volta para a página da compra.
- O item fora do Catálogo Federal com menos de três preços não define a forma da compra (`sem_base` em `contato/forma_da_compra.py`). A lista vem sem nada escolhido, e a tela diz por quê.
- A compra que serve de modelo tem um bloco só dela, com um título curto.
- Saíram o lembrete do checklist, o da CCOAF e o número do SEI. O lembrete da intenção de registro de preços leva à consulta pública do Compras.gov.br (`contato/passos_de_fora.py`).
- Na dispensa por valor a pessoa também confirma antes, e a justificativa não vai mais sozinha para quem aprova (`que_caminho` em `contato/estudo_dispensado.py`). Sem estudo, o botão diz Confirmar e seguir sem o estudo técnico.
- O número do SEI é pedido na página da requisição, sem obrigar, e entra no texto dela (`numero_do_sei` em `contato/tela_da_compra.py`).
- O aviso da CCOAF aparece quando a requisição é aprovada, sem prazo escrito (`vai_a_ccoaf`).
- A sigla CCOAF saiu do quadro O que completa o pedido. Nos documentos a frase da verba continua inteira (`A_CONFIRMAR` em `contato/verba_da_compra.py`).
- O histórico fica também no fim dos preços, da tabela para o processo, das três liberações, do Pronto para publicar e da página Trocar a verba (`historico_no_fim`).
- Falta ajustar os testes antigos desta página.
- A frase Preencha este campo só aparece no campo vazio de quem tentou seguir, também na página Trocar a verba, e sai quando a verba é escolhida (`compra.css`, `mudouAVerba` em `compra.js` e `pagina_da_verba`). A recusa sem verba não fala mais da opção de registro de preços, que saiu da tela.
- A compra que serve de modelo fica com uma borda só na página da compra (`compra.css`). Seguir sem modelo só vem marcado para quem já escolheu assim, também quando a IA diz que nenhuma das três tem relação com o pedido (`pedaco` em `contato/modelo_em_tres.py`).
- Enquanto o valor da compra não sai, como logo depois de a quantidade mudar, a tela diz só isso, e a dispensa por valor fica apagada até o total sair (`espera_o_valor` em `contato/forma_da_compra.py` e `_o_que_o_sistema_diz` em `contato/tela_da_compra.py`).
- O valor da compra voltou para a página dela, no alto, ao lado de O que foi pedido, dos preços em diante. Ele tinha saído com o painel dos documentos (`_o_que_foi_pedido` em `contato/tela_da_compra.py`).
- O que a pessoa escreve e não grava fica guardado no servidor, e volta ao abrir de novo, também depois de Sair e em outro aparelho: a forma, o tipo e o motivo da página do estudo, a justificativa, o motivo de devolver, a correção de cada parte do documento, o número do SEI, os papéis da engenharia, as respostas dos preços, as três liberações, os números do Pronto para publicar, e o endereço e o motivo depois dos preços. Usa a tabela que já guarda o rascunho do pedido, sem coluna nova (`guarda` e `com_o_guardado` em `contato/tela_da_compra.py`, `data-guarda` em `compra.js`, `guardar_tela` e `_guardar_tela`). O envio aceito e o Cancelar apagam. O arquivo escolhido não é guardado.
- O que falta fica cinza e sem símbolo em toda página da compra: saiu o amarelo de aviso de `compra.css` e `tela.css`. O vermelho do campo vazio continua.
- O nome curto da compra que serve de modelo diz o que foi comprado, sem o portal, a modalidade nem "contratação de empresa para" (`titulo_do_modelo` em `contato/tela_da_compra.py`).
- Enquanto o valor da compra não sai, ninguém aprova a justificativa da dispensa por valor: o botão Aprovar fica apagado, com o motivo em uma frase, e o servidor também recusa. Devolver continua valendo, e as outras formas não mudam (`por_que_nao_aprova` em `contato/forma_da_compra.py`, `andar` em `contato/compra_em_andamento.py`).
- Na dispensa que passou do limite, o pedido e o mapa de preços continuam saindo em PDF, porque nenhum dos dois cita a forma da compra.
- O mapa de preços que ainda não existe, e "todos" sem nenhum documento pronto, não saem nem pelo endereço direto: o servidor recusa com uma frase (`tem_mapa`, `SEM_MAPA` e `SEM_NENHUM` em `contato/baixar_documentos.py`).
- Depois da aprovação nada diz que falta confirmar: no quadro O que completa o pedido, a etiqueta e a frase da verba sugerida só aparecem enquanto o dado ainda se confirma. Trocar a verba e "corrija nos próximos documentos" só são citados quando a pessoa pode fazer isso ali (`_o_que_completa` em `contato/tela_da_compra.py` e `ainda_ha_o_que_corrigir` em `contato/etapas_da_compra.py`).
- Com o edital no parecer, Corrigir fica apagado na capa, com o motivo ao lado (`TEXTO_PARADO` em `contato/tela_do_documento.py`). Preencher os números só aparece para quem preenche.
