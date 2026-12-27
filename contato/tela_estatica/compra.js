/* As páginas de uma compra (contato/tela_da_compra.py, tela_do_documento.py, tela_dos_precos.py, tela_das_liberacoes.py e tela_do_publicar.py). Sem este arquivo tudo continua funcionando pelos endereços: ele abre no
   lugar o que o servidor abriria noutra página, mostra a escrita acontecendo e guarda a altura da página de onde a pessoa veio. */
(function () {
  'use strict';
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var todos = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  // ---- abrir e fechar no lugar: corrigir uma parte, devolver com o motivo, preencher o responsável e o prazo
  function mostra(id, abre) {
    var forma = document.getElementById(id), parte = forma && forma.closest('.parte');
    if (!forma) return false;
    forma.hidden = !abre;
    if (parte) $('.miolo', parte).hidden = abre;
    todos('[data-abre="' + id + '"]').forEach(function (b) { b.setAttribute('aria-expanded', String(abre)); });
    if (abre) {
      var campo = $('textarea, input:not([type=hidden])', forma);
      forma.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      if (campo) campo.focus({ preventScroll: true });
    }
    return true;
  }
  document.addEventListener('click', function (e) {
    if (e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    var abre = e.target.closest('[data-abre]'), fecha = e.target.closest('[data-fecha]');
    if (abre) {
      var alvo = document.getElementById(abre.getAttribute('data-abre'));
      if (alvo && mostra(alvo.id, alvo.hidden || !!abre.closest('.barra-da-leitura'))) e.preventDefault();
    } else if (fecha) {
      var forma = document.getElementById(fecha.getAttribute('data-fecha'));
      forma.reset();
      mostra(forma.id, false);
      var quem = $('[data-abre="' + forma.id + '"]');
      if (quem) quem.focus();
    } else if (e.target.closest('[data-primeira-falta]')) {
      e.preventDefault();
      var falta = $('.falta-dado');
      if (falta) { falta.scrollIntoView({ block: 'center', behavior: 'smooth' }); falta.tabIndex = -1; falta.focus({ preventScroll: true }); }
    }
  });

  // ---- voltar: a página de onde a pessoa veio abre na mesma altura. O pacote de interface guarda um lugar por endereço, e só vale o da mesma compra e do mesmo documento
  todos('a[data-de-volta]').forEach(function (a) {
    var lugar;
    try { lugar = (JSON.parse(sessionStorage.getItem('ui:lugares')) || {})[a.pathname]; } catch (erro) { return; }
    if (!lugar || !lugar.url) return;
    var pedido = new URL(a.href).searchParams, guardado = new URL(lugar.url).searchParams, serve = true;
    pedido.forEach(function (valor, nome) { if (guardado.get(nome) !== valor) serve = false; });
    if (serve) a.setAttribute('data-ui-voltar', '');
  });

  // ---- Procurar de novo fica apagado enquanto o texto e a forma são os mesmos da última procura
  todos('form.procurar').forEach(function (forma) {
    var botao = $('button[type=submit]', forma), campos = todos('textarea, select', forma), ultima;
    var agora = function () { return campos.map(function (c) { return c.value.trim(); }).join('|'); };
    var olha = function () { botao.disabled = agora() === ultima; };
    if (!botao || !campos.length) return;
    ultima = agora();
    olha();
    forma.addEventListener('input', olha);
    forma.addEventListener('change', olha);
    // o envio lê o botão antes de ele apagar
    forma.addEventListener('submit', function () { setTimeout(function () { ultima = agora(); olha(); }, 0); });
  });

  // ---- a barra que acompanha a leitura some quando os mesmos botões aparecem no fim do documento
  var barra = $('[data-barra]'), fim = $('#fim');
  if (barra && fim && 'IntersectionObserver' in window) {
    new IntersectionObserver(function (vistos) { barra.classList.toggle('no-fim', vistos[0].isIntersecting); }, { rootMargin: '0px 0px -40px 0px' }).observe(fim);
  }

  // ---- copiar um texto que está na página, fora da vista
  document.addEventListener('click', function (e) {
    var copia = e.target.closest('[data-copia]');
    if (!copia) return;
    var texto = document.getElementById(copia.getAttribute('data-copia')), diz = copia.parentNode.querySelector('[role=status]');
    texto.focus({ preventScroll: true });
    texto.select();
    if (!document.execCommand('copy') && navigator.clipboard) navigator.clipboard.writeText(texto.value);
    copia.focus({ preventScroll: true });
    diz.textContent = copia.getAttribute('data-copiado');
  });
  // o arquivo da proposta: o nome aparece, dá para tirar, e o que não serve nem sai da página
  function escolheu(caixa, frase) {
    var campo = $('input[type=file]', caixa), arquivo = campo.files[0], nome = $('[data-nome]', caixa), tira = $('[data-tira-arquivo]', caixa);
    if (arquivo && !frase) {
      if (arquivo.size > 4000000) frase = caixa.getAttribute('data-grande');
      else if (!/\.(pdf|png|jpe?g)$/i.test(arquivo.name)) frase = caixa.getAttribute('data-outro-tipo');
      if (frase) { campo.value = ''; arquivo = null; }
    }
    if (!caixa.vazio) caixa.vazio = nome.textContent;
    nome.textContent = arquivo ? arquivo.name + ' (' + (arquivo.size < 1e6 ? Math.max(1, Math.round(arquivo.size / 1000)) + ' KB' : (arquivo.size / 1e6).toFixed(1).replace('.', ',') + ' MB') + ')' : frase || caixa.vazio;
    caixa.classList.toggle('com-arquivo', !!arquivo);
    caixa.classList.toggle('com-erro', !!frase);
    tira.hidden = !arquivo;
  }
  todos('[data-arquivo]').forEach(function (caixa) {
    var campo = $('input[type=file]', caixa);
    caixa.vazio = $('[data-nome]', caixa).textContent;
    campo.addEventListener('change', function () { escolheu(caixa); });
    $('[data-tira-arquivo]', caixa).addEventListener('click', function () {
      campo.value = '';
      escolheu(caixa);
      campo.focus();
    });
    if (campo.files.length) escolheu(caixa);
  });

  // ---- o registro de uma liberação: o botão diz o que vai ser gravado, e fica apagado, com o motivo ao lado, enquanto falta o que aquela resposta precisa
  todos('form[data-liberar]').forEach(function (forma) {
    var botao = $('button[type=submit]', forma), diz = $('[data-o-que-falta]', forma), caixa = $('[data-caixa-do-texto]', forma);
    var valor = function (nome) { var c = forma.elements[nome]; return c ? (c.type === 'file' ? c.files.length : c.value.trim()) : ''; };
    var de = { numero: 'numero', texto: 'texto_da_liberacao', arquivo: 'arquivo' };
    function olha() {
      var r = $('input[name=resposta]:checked', forma), pede = r.getAttribute('data-pede'), rotulo = r.getAttribute('data-rotulo');
      var falta = (pede && !pede.split('|').some(function (p) { return valor(de[p]); })) || !valor('dia');
      // o texto só é escrito quando muda: trocar o que está dentro do botão enquanto o mouse aperta faz o Safari perder o clique, e esta conta roda também na saída do campo
      if (botao.textContent !== r.getAttribute('data-botao')) botao.textContent = r.getAttribute('data-botao');
      botao.disabled = !!falta;
      diz.textContent = falta ? (valor('dia') ? r.getAttribute('data-dica') : 'Escreva o dia.') : '';
      caixa.hidden = !rotulo;
      if (rotulo) $('label', caixa).textContent = rotulo;
    }
    forma.addEventListener('input', olha);
    forma.addEventListener('change', olha);
    forma.addEventListener('click', function (e) { if (e.target.closest('[data-tira-arquivo]')) setTimeout(olha, 0); });
    olha();
  });
  // ---- os números do fim: o botão acende quando todos estão escritos e alguma coisa mudou
  todos('form[data-acende]').forEach(function (forma) {
    var botao = $('button[type=submit]', forma), diz = $('[data-o-que-falta]', forma), campos = todos('input:not([type=hidden])', forma);
    var agora = function () { return campos.map(function (c) { return c.value.trim(); }).join('|'); }, primeira = agora(), jaGravado = !!$('[data-fecha]', forma);
    function olha() {
      var vazio = campos.filter(function (c) { return !c.value.trim(); })[0], igual = jaGravado && agora() === primeira;
      botao.disabled = !!vazio || igual;
      diz.textContent = vazio ? vazio.getAttribute('data-falta') || 'Escreva o dia da disputa.' : '';
    }
    forma.addEventListener('input', olha);
    forma.addEventListener('change', olha);
    forma.addEventListener('reset', function () { setTimeout(olha, 0); });
    olha();
  });

  // ---- a escrita: o relógio anda sozinho, e a página pergunta o que mudou de 2 em 2 segundos
  var painel = $('[data-escrita]');
  if (!painel) return;
  var segundos = Number(painel.getAttribute('data-segundos')) || 0, desde = Date.now() - segundos * 1000, ultima = Number(painel.getAttribute('data-ultima')) || 0;
  var relogio = $('[data-relogio]', painel), conta = $('[data-conta]', painel), progresso = $('progress', painel), falhas = 0;
  function anda() {
    var s = Math.max(0, Math.floor((Date.now() - desde) / 1000));
    relogio.textContent = Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
  }
  setInterval(anda, 1000);
  function poe(parte) {
    var velha = document.getElementById('parte-' + parte.ordem);
    if (!velha) return false;
    var molde = document.createElement('template');
    molde.innerHTML = parte.html;
    velha.replaceWith(molde.content);
    var item = $('.indice a[href="#parte-' + parte.ordem + '"]');
    if (item) item.parentNode.className = $('#parte-' + parte.ordem).className.replace('parte ', '');
    return true;
  }
  function pergunta() {
    fetch(painel.getAttribute('data-escrita') + '&depois_de=' + ultima, { credentials: 'same-origin', headers: { accept: 'application/json' } }).then(function (r) {
      if (!r.ok || r.redirected) throw new Error(r.status);
      return r.json();
    }).then(function (d) {
      falhas = 0;
      desde = Date.now() - d.segundos * 1000;       // o relógio é o do servidor
      ultima = Math.max(ultima, d.ultima);
      conta.textContent = d.todas ? d.prontas + ' de ' + d.todas + ' partes prontas.' : 'Separando as partes.';
      progresso.max = Math.max(1, d.todas);
      progresso.value = d.prontas;
      // a lista das partes acabou de chegar, ou a escrita terminou: a página abre de novo, inteira, com os botões da hora
      if (d.terminou || !d.partes.every(poe)) return location.reload();
      setTimeout(pergunta, 2000);
    }).catch(function () {
      falhas += 1;                                    // sem internet, ou o sistema voltando: a escrita segue no servidor, e a página só pergunta mais devagar
      setTimeout(pergunta, Math.min(15000, 2000 * falhas));
    });
  }
  setTimeout(pergunta, 1000);
})();
