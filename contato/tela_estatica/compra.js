/* As páginas de uma compra (contato/tela_da_compra.py, tela_do_documento.py e tela_dos_precos.py). Sem este arquivo tudo continua funcionando pelos endereços: ele abre no
   lugar o que o servidor abriria noutra página, mostra a escrita acontecendo e guarda a altura da página de onde a pessoa veio. */
(function () {
  'use strict';
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var todos = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  // ---- as perguntas que mexem no preço chegam de 12 a 18 segundos depois de o pedido abrir. A página pergunta a cada 3, por até 1 minuto, e depois para. Ninguém espera por elas
  var procura = function (f, acao, cada, chegaram) {
    var ate = Date.now() + 60000, daVez = null, vai = function () {
      if (Date.now() >= ate) { return; }
      var pede = new URLSearchParams(), corta = daVez = new AbortController(); pede.set('acao', acao);
      ['token', 'processo'].forEach(function (n) { pede.set(n, f.elements[n].value); });
      var deNovo = function () { if (Date.now() < ate) { setTimeout(vai, cada); } else { chegaram(''); } };
      setTimeout(function () { corta.abort(); }, 10000);
      fetch(f.action, { method: 'POST', body: pede, credentials: 'same-origin', signal: corta.signal }).then(function (r) {
        if (r.status === 202) { deNovo(); return null; }
        return (r.ok ? r.text() : Promise.resolve('')).then(chegaram);
      }).catch(deNovo);
    };
    // quem envia ou sai da página encerra a procura. Cortada pela troca de página, ela virava erro no Safari
    var para = function () { ate = 0; if (daVez) { daVez.abort(); } };
    document.addEventListener('submit', function (e) { if (!e.defaultPrevented) { para(); } }); window.addEventListener('pagehide', para);
    setTimeout(vai, 1000);
  };
  // o que chega depois não mexe no que a pessoa está usando: a parte onde está o mouse ou o cursor, ou a primeira à vista, fica no mesmo lugar da janela
  var rato = null;
  document.addEventListener('pointermove', function (e) { rato = e.pointerType === 'mouse' ? e.target : null; }, { passive: true });
  var parado = function (f, muda) {
    var parte = function (el) { var p = el && el.closest ? el.closest('[data-assunto],.acoes,section') : null; return p && !p.contains(f) ? p : null; };
    var vista = function (el) { var r = el && el.getBoundingClientRect(); return r && r.bottom > 0 && r.top < innerHeight; };
    var usa = [parte(rato), parte(document.activeElement)].concat(todos('[data-assunto],.acoes', f)).filter(vista)[0];
    if (!usa) { muda(); return; }
    var nome = usa.getAttribute('data-assunto'), onde = function () { return (nome ? $('[data-assunto="' + nome + '"]', f) : usa).getBoundingClientRect().top; }, antes = onde();
    var acerta = function () { window.scrollBy({ top: onde() - antes, behavior: 'instant' }); };
    muda(); acerta(); requestAnimationFrame(acerta);      // o interface.js veste os campos novos logo depois, e eles ainda mudam uns pontos
  };
  // quem escreve o número da outra linha, ou o código da outra dotação, já escolheu a opção "outra". Sem isto, o que ela escreveu se perdia calado, e valia a sugestão
  document.addEventListener('input', function (e) {
    var de = /^(plano|dotacao)_outra$/.exec(e.target.name || '');
    if (de && e.target.value.trim()) { $('input[name="' + de[1] + '"][value="outra"]', e.target.form).checked = true; }
  });
  // mexer é escrever, escolher ou clicar num campo, mesmo na opção que já estava marcada, que não avisa a página. O que a pessoa mexeu, ou o campo em que ela está, nenhuma resposta do sistema troca
  var aoMexer = function (f, faz) {
    ['input', 'change', 'click'].forEach(function (quando) {
      f.addEventListener(quando, function (e) { if (quando !== 'click' || e.target.closest('input,select,textarea,label')) { faz(e.target); } });
    });
  };
  var usando = function (parte) { return parte.contains(document.activeElement); };
  // a linha do plano de quem confirmou antes de ela chegar entra sozinha na página da compra, já marcada, com o aviso. A escolha que a pessoa já fez ali não muda
  var daLinha = $('form[data-linha-da-compra]');
  if (daLinha) {
    var tocou = false;
    aoMexer(daLinha, function () { tocou = true; });
    procura(daLinha, 'linha', 2000, function (html) {
      var caixa = document.createElement('div'), dita = $('[data-estado]', daLinha); caixa.innerHTML = html;
      var nova = $('[data-assunto]', caixa), como = $('[data-estado]', caixa);
      tocou = tocou || usando($('[data-assunto]', daLinha));
      if (tocou || !nova) { dita.textContent = tocou ? 'Confirme a linha que você escolheu.' : 'Escolha você a linha do plano.'; return; }
      parado(daLinha, function () { $('[data-assunto]', daLinha).replaceWith(nova); dita.replaceWith(como); });
      if (como.getAttribute('data-estado') === 'chegou' && window.UI) { UI.aviso('O sistema preencheu a linha do plano anual.', { link: ['Conferir', '#linha-do-plano'] }); }
    });
  }
  // quem confirmou o pedido antes de elas chegarem encontra as perguntas na página da compra, embaixo do que completa o pedido. A frase troca no mesmo lugar, e a página só muda no clique
  var depois = $('form[data-medidas-da-compra]');
  if (depois) {
    procura(depois, 'medidas', 3000, function (html) {
      var frase = $('[data-estado]', depois), abre = document.createElement('button');
      frase.textContent = html ? 'Falta responder o que muda o preço. ' : '';
      if (!html) { return; }
      abre.type = 'button'; abre.className = 'abre'; abre.textContent = 'Ver as perguntas';
      abre.addEventListener('click', function () { frase.insertAdjacentHTML('beforebegin', html); frase.outerHTML = '<div class="acoes"><button class="br-button primary" type="submit" name="acao" value="precos">Guardar as respostas</button></div>'; $('input[type="text"]', depois).focus(); });
      frase.appendChild(abre);
    });
  }

  // o aviso de pedido aberto sai do canto da janela, onde cobria um campo, e fica no lugar dele, no alto da página
  var lugar = $('[data-lugar-do-aviso]');
  if (lugar) { document.addEventListener('DOMContentLoaded', function () { var casa = $('.ui-avisos'); if (casa) { lugar.appendChild(casa); } }); }

  // ---- complete o pedido: a soma dos tamanhos ao vivo, e a linha do plano e a dotação que o modelo escolhe sem travar a página
  var completar = $('form[data-completar]');
  if (completar) {
    var valor = function (t) { return parseFloat(String(t).replace(/\./g, '').replace(',', '.')) || 0; };
    var somar = function () {
      todos('[data-total]', completar).forEach(function (f) {
        var soma = todos('[data-parte]', f).reduce(function (s, i) { return s + valor(i.value); }, 0), total = valor(f.getAttribute('data-total'));
        $('[data-soma]', f).textContent = soma === total ? 'O total fecha com o pedido: ' + f.getAttribute('data-total') + '.'
          : soma === 0 ? 'Sem quantidades, o item segue sem divisão.' : 'A soma deu ' + String(soma).replace('.', ',') + ', e o pedido é de ' + f.getAttribute('data-total') + '.';
      });
    };
    completar.addEventListener('input', somar); somar();
    todos('[data-enderecos]', completar).forEach(function (b) { b.hidden = false; });      // sem JavaScript os botões não fazem nada, e ficam escondidos
    completar.addEventListener('click', function (e) {
      var outro = e.target.closest('[data-endereco]'), campo = completar.elements.endereco;
      if (outro) { var antes = campo.value; campo.value = outro.textContent; outro.textContent = antes; campo.focus(); }      // troca os dois, e o de antes continua à mão
    });
    var estado = $('[data-estado]', completar), frase = document.createElement('span');
    estado.textContent = ''; estado.appendChild(frase);
    var diz = function (texto) { frase.textContent = texto; };
    // as perguntas que mexem no preço entram no fim da página só quando esse fim está fora da janela. Com ele à vista, a frase do pé avisa, e a pessoa abre quando quiser
    if (completar.hasAttribute('data-medidas')) {
      var chegou = '', aviso = document.createElement('span');
      estado.appendChild(aviso);
      var entra = function () { estado.insertAdjacentHTML('beforebegin', chegou); chegou = ''; aviso.textContent = ''; };
      var cabe = function () { if (chegou && estado.getBoundingClientRect().top > innerHeight) { entra(); } };
      ['scroll', 'resize'].forEach(function (quando) { window.addEventListener(quando, cabe, { passive: true }); });
      var avisa = function () {
        var caixa = document.createElement('div'), abre = document.createElement('button'); caixa.innerHTML = chegou;
        var uma = todos('input', caixa).length === 1;
        abre.type = 'button'; abre.className = 'abre'; abre.textContent = uma ? 'Ver a pergunta' : 'Ver as perguntas';
        abre.addEventListener('click', function () { entra(); $('[data-assunto="preco"] input', completar).focus(); });
        aviso.textContent = uma ? ' Uma pergunta muda o preço. ' : ' Algumas perguntas mudam o preço. '; aviso.appendChild(abre);
      };
      procura(completar, 'medidas', 3000, function (html) { chegou = html; cabe(); if (chegou) { avisa(); } });
    }
    if (completar.hasAttribute('data-perguntar')) {
      var mexeu = {}, nomes = { motivo: 'o motivo', plano: 'a linha do plano', dotacao: 'a dotação' };
      // a página recusada volta com o que a pessoa enviou, e isso já é dela
      (completar.getAttribute('data-mexeu') || '').split(' ').forEach(function (nome) { mexeu[nome] = 1; });
      aoMexer(completar, function (el) { var f = el.closest('[data-assunto]'); if (f) { mexeu[f.getAttribute('data-assunto')] = 1; } });
      diz(mexeu.motivo ? 'O sistema ainda está comparando o pedido com o plano anual. Você já pode confirmar.'
        : 'O sistema está escrevendo o motivo e comparando o pedido com o plano anual e com as dotações. Você já pode confirmar.');
      // quem confirma antes da resposta segue na hora. A linha do plano, que ainda não chegou, fica sem confirmar, e entra sozinha na página da compra
      var lendo = /plano/.test(completar.getAttribute('data-perguntar'));
      completar.addEventListener('submit', function () {
        var fica = $('[name="plano_depois"]', completar);
        if (fica) { fica.remove(); }
        if (lendo && !mexeu.plano) { completar.insertAdjacentHTML('beforeend', '<input type="hidden" name="plano_depois" value="1">'); }
      }, true);
      // quem sai da página larga a resposta, e o servidor termina e grava a linha do mesmo jeito. O pedido novo tem 0,3 segundo para sair do navegador antes disso
      var sai = new AbortController(), desde = Date.now(), larga = function () { sai.abort(); };
      completar.addEventListener('submit', function (e) { if (!e.defaultPrevented) { setTimeout(larga, Math.max(0, desde + 300 - Date.now())); } });
      window.addEventListener('pagehide', larga);
      var envio = new URLSearchParams(); envio.set('acao', 'modelo');
      ['token', 'processo'].forEach(function (n) { envio.set(n, completar.elements[n].value); });
      fetch(completar.action, { method: 'POST', body: envio, credentials: 'same-origin', signal: sai.signal })
        .then(function (r) { return r.ok ? r.text() : ''; }).then(function (html) {
        var caixa = document.createElement('div'); caixa.innerHTML = html;
        parado(completar, function () {
          var trocou = [];
          todos('[data-assunto]', caixa).forEach(function (novo) {
            var nome = novo.getAttribute('data-assunto'), velho = $('[data-assunto="' + nome + '"]', completar);
            if (velho && !mexeu[nome] && !usando(velho)) {
              // o campo do dia é o mesmo de antes com o valor novo, porque é nele que a tela.js põe as barras
              todos('input[data-dia]', novo).forEach(function (dia) { var de = document.getElementById(dia.id); de.value = dia.value; dia.replaceWith(de); });
              velho.replaceWith(novo); trocou.push(nomes[nome]); }
          });
          diz(trocou.length === 3 ? 'O motivo, a linha do plano e a dotação estão prontos para você conferir.' : trocou.length ? 'Pronto para você conferir: ' + trocou.join(', ').replace(/, ([^,]*)$/, ' e $1') + '.' : '');
        });
      }).catch(function () { diz(''); }).then(function () { lendo = false; });
    }
  }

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

  // ---- a barra que acompanha a leitura some quando os mesmos botões aparecem no fim do documento
  var barra = $('[data-barra]'), fim = $('#fim');
  if (barra && fim && 'IntersectionObserver' in window) {
    new IntersectionObserver(function (vistos) { barra.classList.toggle('no-fim', vistos[0].isIntersecting); }, { rootMargin: '0px 0px -40px 0px' }).observe(fim);
  }

  // ---- a escrita: o relógio anda sozinho, e a página pergunta o que mudou de 2 em 2 segundos
  var painel = $('[data-escrita]');
  if (!painel) return;
  var segundos = Number(painel.getAttribute('data-segundos')) || 0, desde = Date.now() - segundos * 1000, ultima = Number(painel.getAttribute('data-ultima')) || 0;
  var relogio = $('[data-relogio]', painel), conta = $('[data-conta]', painel), progresso = $('progress', painel), demora = $('[data-demora]', painel), falhas = 0;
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
      if (demora) demora.hidden = !d.demora;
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
