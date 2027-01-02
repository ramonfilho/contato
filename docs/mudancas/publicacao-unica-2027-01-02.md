## Sem tag, 02/01/2027 (branch publicacao-unica-2027-01-02)

- Junta num pacote só o que está no site pelo caminho rápido e o que esperava o banco: os PRs 537, 545, 546, 547, 548, 549, 550 e 551, e o ramo `telas`.
- Traz as migrações 0079, 0080 e 0081. Elas sobem antes do código.
- Os testes que esperavam as telas de antes passam a conferir as telas de agora. Nenhum foi apagado.
- O teste dos campos limpos passa também pela divisão em tamanhos, por quem pede e pela compra de outro órgão. Ele anda pelas telas uma vez só, e não três.
- A divisão da suíte em pedaços usa os tempos medidos em 02/01/2027, porque um pedaço passava do limite de 20 minutos. O limite de cada pedaço passou a 30.
