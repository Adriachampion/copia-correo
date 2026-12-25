'use strict';
/* Thebits Mail Viewer: las mismas pantallas, sin nada que copie, borre o restaure.
   Se activa cuando la API es la de viewer.py (tiene «pedir_restauracion»). */
let buscarDeSiempre, reintento;

async function modoViewer() {
  document.body.classList.add('viewer');
  document.title = 'Thebits Mail Viewer';
  buscarDeSiempre = buscar;
  buscar = async id => (await api.inicio()).buzones.length ? buscarDeSiempre(id) : inicioViewer();
  inicio = inicioViewer;
  restaurarDe = pedirRestaurar;
  await inicioViewer();
}

async function inicioViewer(aviso) {
  await carga();
  seccion('inicio');
  vuelta = {vista: 'inicio'};
  lado.querySelector('[data-ir=inicio]').hidden = false;
  const fecha = f => new Date(f).toLocaleDateString('es-ES', {day: 'numeric', month: 'long', year: 'numeric'});
  const estado = b => !b.indice ? 'Sin índice todavía: la búsqueda será lenta'
    : !b.ultima_correcta ? 'Sin ninguna copia completa'
    : `Copiado el ${fecha(b.ultima_correcta)} · ${plural(b.correos, 'correo', 'correos')} · ${tamano(b.bytes)}`
      + (b.estado === 'bien' ? '' : ' · La última copia no salió bien: avisa al administrador');
  const anadir = `<button type="button" class="btn ${datos.buzones.length ? 'claro' : 'naranja'}" id="anadir">Añadir carpeta</button>`;
  pinta(`${titulo('Tus buzones', anadir, 'Lee y busca en las copias. Aquí no se puede borrar ni cambiar nada.')}
    ${datos.sin_red.map(r => `<div class="caja atencion"><h2>No responde una carpeta</h2><p class="ruta">${esc(r)}</p><p>Comprueba que el equipo o el NAS esté encendido y que tengas red o VPN. Se vuelve a intentar solo.</p></div>`).join('')}
    ${datos.buzones.length ? `<div class="caja"><ul class="filas-a">${datos.buzones.map(b => `<li><div><b>${esc(b.correo)}</b><small class="ruta">${esc(estado(b))}</small></div>
      <button type="button" class="btn naranja mini" data-ver="${b.id}">Consultar</button></li>`).join('')}</ul></div>`
    : datos.sin_red.length ? '' : '<div class="caja"><p>Elige la carpeta compartida donde están las copias. Si no la sabes, pídesela a quien administra el sistema.</p></div>'}
    ${datos.mias.length ? `<div class="caja"><h2>Carpetas añadidas</h2><ul class="filas-a">${datos.mias.map((c, i) => `<li><div><small class="ruta">${esc(c)}</small></div>
      <button type="button" class="enlace" data-quitar="${i}">Quitar</button></li>`).join('')}</ul></div>` : ''}
    <div class="caja"><h2>Apariencia</h2><div class="elige" role="group" aria-label="Apariencia">${[['sistema', 'Windows'], ['claro', 'Clara'], ['oscuro', 'Oscura'], ['azul', 'Azul']].map(([v, n]) => `<button type="button" data-tema="${v}" aria-pressed="${preferencias.tema === v}">${n}</button>`).join('')}</div></div>
    <p class="error" id="fallo" role="alert" hidden></p>`);
  if (typeof aviso === 'string') error($('fallo'), aviso);
  clearTimeout(reintento);
  if (datos.sin_red.length) {  // solo si sigue en esta pantalla y no hay nada abierto
    const pantalla = app.firstElementChild;
    reintento = setTimeout(() => { if (app.firstElementChild === pantalla && !document.querySelector('dialog[open]')) inicioViewer(); }, 5000);
  }
  $('anadir').onclick = async () => {
    const r = await api.anadir('');
    if (r.error) inicioViewer(r.error);
    else if (r.ok) inicioViewer();
  };
  for (const x of app.querySelectorAll('[data-ver]')) x.onclick = () => explorar(x.dataset.ver);
  for (const x of app.querySelectorAll('[data-quitar]')) x.onclick = async () => { await api.quitar(datos.mias[x.dataset.quitar]); inicioViewer(); };
  for (const x of app.querySelectorAll('[data-tema]')) x.onclick = async () => { await guardaPreferencias({tema: x.dataset.tema}); inicioViewer(); };
}

// un correo antiguo, de vuelta a Outlook: se prepara una carpeta aparte y la copia no se toca
function prepararOutlook(b, dir) {
  let d = $('dlg-outlook');
  if (!d) {
    d = document.createElement('dialog');
    d.id = 'dlg-outlook';
    d.setAttribute('aria-labelledby', 't-outlook');
    document.body.append(d);
  }
  const carpeta = dir && $('arbol').querySelector('[aria-current] span');
  d.innerHTML = `<h2 id="t-outlook">Preparar para Outlook</h2>
    <p>${carpeta ? `Solo la carpeta «${esc(carpeta.textContent)}»` : 'Todo el correo'} de ${esc(b.correo)}. ¿Qué Outlook usa?</p>
    <div class="fila centro"><button type="button" class="btn naranja" data-tipo="msg">La clásica</button>
      <button type="button" class="btn claro" data-tipo="eml">La nueva</button></div>
    <p class="quieta" id="e-outlook" role="status">Si no sabes cuál es, pregunta a quien administra el sistema.</p>
    <div class="fila centro"><button type="button" class="btn naranja" id="abrir-outlook" hidden>Abrir la carpeta</button>
      <button type="button" class="enlace" id="cerrar-outlook">Cerrar</button></div>`;
  d.showModal();
  let trabajando = false;
  d.oncancel = e => { if (trabajando) e.preventDefault(); };
  $('cerrar-outlook').onclick = () => d.close();
  $('abrir-outlook').onclick = () => api.abrir_preparado();
  const botones = d.querySelectorAll('[data-tipo]');
  for (const x of botones) x.onclick = async () => {
    const estado = $('e-outlook');
    trabajando = true;
    for (const y of [...botones, $('cerrar-outlook')]) y.disabled = true;
    estado.textContent = 'Elige dónde guardarlo…';
    const reloj = setInterval(async () => {
      const [hechos, total] = await api.estado_exportar();
      if (total && trabajando) estado.textContent = `Preparando ${miles(hechos)} de ${miles(total)}…`;
    }, 500);
    const r = await api.preparar_outlook({carpeta: b.carpeta, dir, correo: b.correo, tipo: x.dataset.tipo});
    clearInterval(reloj);
    trabajando = false;
    for (const y of [...botones, $('cerrar-outlook')]) y.disabled = false;
    if (!r.destino) { estado.textContent = r.error || ''; return; }
    for (const y of botones) y.hidden = true;
    $('abrir-outlook').hidden = false;
    estado.textContent = `${plural(r.correos, 'correo listo', 'correos listos')} en ${r.destino}. Dentro tienes cómo pasarlo a Outlook.`
      + (r.fallos ? ` ${miles(r.fallos)} no se han podido leer.` : '')
      + (r.grandes ? ` ${plural(r.grandes, 'pesa', 'pesan')} más de 14 MB y la nueva Outlook no los importará.` : '');
  };
}

// restaurar es cosa del administrador: se explica y se le deja el aviso escrito
async function pedirRestaurar(b, solo, cuantos) {
  let que = plural(cuantos || (solo || []).length, 'correo', 'correos');
  if (solo && solo.length === 1 && solo[0].clave) {
    const m = await api.ver({carpeta: b.carpeta, dir: solo[0].dir, clave: solo[0].clave});
    if (!m.error) que = `el correo «${m.asunto || '(sin asunto)'}», de ${m.de}, del ${m.fecha}`;
  }
  const quien = await api.contacto(b.carpeta);
  const texto = `Hola, necesito que me restaures ${que} del buzón ${b.correo}. Gracias.`;
  let d = $('dlg-admin');
  if (!d) {
    d = document.createElement('dialog');
    d.id = 'dlg-admin';
    d.setAttribute('aria-labelledby', 't-admin');
    document.body.append(d);
  }
  d.innerHTML = `<h2 id="t-admin">Pídeselo a ${esc(quien.nombre || 'quien administra el sistema')}</h2>
    <p>Para devolver correos a tu buzón, avisa al administrador${quien.correo ? ` (${esc(quien.correo)})` : ''}. Mientras tanto puedes leerlos aquí y guardar sus adjuntos.</p>
    <textarea id="aviso-admin" rows="4" readonly aria-label="Aviso para el administrador">${esc(texto)}</textarea>
    <p class="quieta" id="e-admin" role="status"></p>
    <div class="fila centro">${quien.correo ? '<button type="button" class="btn naranja" id="escribir-admin">Escribirle un correo</button>' : ''}
      <button type="button" class="btn ${quien.correo ? 'claro' : 'naranja'}" id="copiar-admin">Copiar el aviso</button>
      <button type="button" class="enlace" id="cerrar-admin">Cerrar</button></div>`;
  d.showModal();
  $('cerrar-admin').onclick = () => d.close();
  $('copiar-admin').onclick = async () => {
    $('aviso-admin').select();
    try { await navigator.clipboard.writeText(texto); } catch { document.execCommand('copy'); }
    $('e-admin').textContent = 'Copiado. Pégalo en un correo o en un mensaje.';
  };
  if ($('escribir-admin')) $('escribir-admin').onclick = async () => {
    const r = await api.pedir_restauracion(b.carpeta, texto);
    $('e-admin').textContent = r.error || 'Se ha abierto tu programa de correo: revisa el mensaje y envíalo.';
  };
}
