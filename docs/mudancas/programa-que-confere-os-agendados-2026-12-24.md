## Sem tag, 24/12/2026 (branch programa-que-confere-os-agendados-2026-12-24)

- A função nova `carga-mapa-confere-agendados` confere uma vez por dia, às 12:10, se todos os programas agendados rodaram, e manda um e-mail
  só, pelo tópico dos alarmes, com os que não rodaram e os que rodaram e falharam (Decisão 231). Sem nada a avisar, o e-mail não sai.
- `scripts/aws/lista_dos_agendados.py`: a lista dos programas sai dos arquivos do Terraform e dos fluxos do Airflow, na montagem do pacote do
  piloto. O relógio novo entra sozinho, e o que o programa não sabe ler reprova o teste com o nome dele. O batimento da captação, que nasceu fora
  do Terraform, está escrito em `carga_mapa/terraform/confere_agendados.tf`. As horas em que uma função para de propósito vêm da variável de
  ambiente dela que acaba em `HORAS_PARADAS`.
- `contato/agendados.py`: a regra. Vale a rodada certa da última hora devida em diante, inclusive a feita à mão. O programa de 5 minutos a 1
  hora de intervalo tem 2 horas de folga. O toque só está certo com chamada em 20 das 25 janelas de 5 minutos, porque a métrica soma o uso das
  pessoas. A hora em que o leitor dos contratos antigos para de propósito não conta. A carga mensal precisa das duas partes certas, e a rodada que
  ainda está dentro do tempo dela não conta a favor nem contra. O programa novo só é cobrado depois da primeira hora dele.
- `contato/lambdas/confere_agendados.py`: as rodadas vêm do registro de rodada (operação `consulta.ler`, só leitura), da métrica da AWS quando
  o programa não grava rodada, e da lista de execuções quando ele é um fluxo. O código recusa qualquer outra operação da função do banco da
  captação, porque o IAM não separa ler de gravar.
- Cada relógio passa a ter no registro de rodada um nome só dele. `carga_mapa/laco.py`: a chamada da tarde e da noite da releitura diária grava
  como `carga-mapa-reserva-pncp hoje`. `contato/lambdas/compras_leitor.py`: a rotina do plano grava com o modo, `mensal` ou `anual`. O histórico
  de antes fica com o nome antigo.
- `carga_mapa/fontes.py`: a varredura da Receita e a do TSE, que o fluxo mensal sobe sem esperar o fim, gravam uma linha cada uma
  (`varredura_receita` e `varredura_tse`), certa só quando nenhum comando falhou. O contêiner grava pela conexão que já tem
  (`registro_pela_conexao`, em `contato/nova_tentativa.py`). A varredura chamada com `--ufs` ou `--mes` e a do Mac não deixam linha.
- Na nuvem: uma função, o papel dela, o relógio e 2 alarmes, o de erro e o de não ter rodado. Custo de US$ 0,20 por mês. Sem migração e sem
  tabela nova. Na publicação, o alarme de não ter rodado manda 1 e-mail, porque a métrica nasce vazia.
