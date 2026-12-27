/* O que o sistema de compras muda no pacote de interface (interface.js): só as frases. As cores do pacote já são as da identidade, e o que é destas telas fica no
   tela.css e no tela.js. O interface.js e o interface.css são cópia fiel do repositório pacote_interface, versão 1.0.1: conserto deles nasce lá e volta para cá.
   No fim fica a troca animada de página, porque ela precisa estar ligada antes de a página aparecer, e o tela.js só roda depois. */
window.UI_AJUSTES = {
  textos: {
    carregando: 'Estamos abrindo a página.',
    buscando: 'Estamos buscando.',
    gravando: 'Estamos enviando.',
    pular: 'Ir para o conteúdo',
    resumo: 'Há {n} campos para corrigir.',
    rascunho: 'O rascunho foi salvo às {hora}.',
    rascunhoVoltou: 'Recuperamos o rascunho de {quando}.',
    arquivoFalhou: 'O arquivo não veio. Nada mudou no sistema, e o botão voltou a funcionar.',
    caiu: 'O sistema caiu durante o envio, e o que você escreveu está de volta. Antes de enviar, confira na lista se já foi gravado.'
  }
};

/* A troca animada de uma página para a outra (@view-transition, no tela.css). Só a página velha entra na animação: ela some por cima da nova, que já está pronta e atende o clique.
   Quem clica depressa, ou a página que se troca sozinha, corta a animação antes de ela começar, e o navegador avisa disso por esta promessa. Não há nada a refazer. */
(function (pagina) {
  ['pageswap', 'pagereveal'].forEach(function (vez) {
    window.addEventListener(vez, function (e) {
      pagina.classList.toggle('saindo', vez === 'pageswap');
      if (e.viewTransition) e.viewTransition.ready.catch(function () {});
    });
  });
})(document.documentElement);
