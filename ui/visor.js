/* Interfaz de solo lectura para el modo Visor (Usuario). */
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
}[c]));

const peso = bytes => {
  const n = Number(bytes || 0);
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 ** 3) return `${(n / (1024 ** 2)).toFixed(1)} MB`;
  return `${(n / (1024 ** 3)).toFixed(2)} GB`;
};

let api, estado = {carpetas: [], buzones: []};

function pintarCarpetas() {
  const cont = $('carpetas-nav');
  if (!estado.carpetas.length) {
    cont.innerHTML = '<p class="quieta">Sin carpetas observadas.</p>';
    return;
  }
  cont.innerHTML = estado.carpetas.map(c =>
    `<div class="fila" style="justify-content:space-between;align-items:center;margin:4px 0">
      <small title="${esc(c)}" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(c)}</small>
      <button class="btn claro" data-quitar="${esc(c)}" title="Dejar de observar">×</button>
    </div>`
  ).join('');
  cont.querySelectorAll('[data-quitar]').forEach(btn => {
    btn.onclick = async () => {
      estado = await api.quitar_carpeta(btn.dataset.quitar);
      pintarCarpetas();
      pintarBuzones();
    };
  });
}

function pintarBuzones() {
  const cont = $('buzones-lista');
  const sel = $('q-buzon');
  const actual = sel.value;
  sel.innerHTML = '<option value="">Todos los buzones</option>' +
    estado.buzones.map(b => `<option value="${esc(b.carpeta)}">${esc(b.correo)}</option>`).join('');
  if (estado.buzones.some(b => b.carpeta === actual)) sel.value = actual;

  if (!estado.buzones.length) {
    cont.innerHTML = '<p class="quieta">Añade una carpeta compartida del NAS para ver los buzones disponibles.</p>';
    return;
  }
  cont.innerHTML = `<table style="width:100%;border-collapse:collapse">
    <thead><tr><th align="left">Buzón</th><th align="left">Última copia OK</th><th align="right">Correos</th><th align="right">Tamaño</th><th align="left">Estado</th><th></th></tr></thead>
    <tbody>${estado.buzones.map(b => {
      const e = b.estado || {};
      const err = e.ultimo_error ? `<span class="error">${esc(e.ultimo_error)}</span>` : 'OK';
      const n = e.correos ?? (b.indice || {}).correos ?? 0;
      const tam = e.bytes_archivo ?? (b.indice || {}).bytes_archivo ?? 0;
      return `<tr>
        <td><b>${esc(b.correo)}</b></td>
        <td>${esc(e.ultima_copia_ok || '—')}</td>
        <td align="right">${n}</td>
        <td align="right">${peso(tam)}</td>
        <td>${err}</td>
        <td align="right"><button class="btn claro" data-redescargar="${esc(b.carpeta)}">Re-descargar índice</button></td>
      </tr>`;
    }).join('')}</tbody></table>`;
  cont.querySelectorAll('[data-redescargar]').forEach(btn => {
    btn.onclick = async () => {
      btn.disabled = true;
      btn.textContent = 'Descargando...';
      const r = await api.redescargar_indice(btn.dataset.redescargar);
      btn.disabled = false;
      btn.textContent = r.descargado ? 'Actualizado' : 'Re-descargar índice';
    };
  });
}

async function ejecutarBusqueda(ev) {
  if (ev) ev.preventDefault();
  const payload = {
    texto: $('q-texto').value,
    carpeta: $('q-buzon').value,
    anio: Number($('q-anio').value || 0),
    dentro: $('q-dentro').checked,
    adjuntos: $('q-adjuntos').checked,
    borrados: $('q-borrados').checked,
    limite: 100,
  };
  $('q-resumen').textContent = 'Buscando...';
  const r = payload.carpeta ? await api.buscar(payload) : await api.buscar_todo(payload);
  if (r.error) {
    $('q-resumen').textContent = r.error;
    $('resultados').innerHTML = '';
    return;
  }
  const anios = r.anios || [];
  const anioActual = $('q-anio').value;
  $('q-anio').innerHTML = '<option value="0">Cualquier año</option>' +
    anios.map(a => `<option value="${a}">${a}</option>`).join('');
  if (anios.map(String).includes(anioActual)) $('q-anio').value = anioActual;

  $('q-resumen').textContent = `${r.total} resultado(s)` +
    (r.correos.length < r.total ? ` (mostrando ${r.correos.length})` : '');

  $('resultados').innerHTML = r.correos.map((c, i) => `
    <div class="fila" data-idx="${i}" style="padding:6px;border-bottom:1px solid #e5e5e5;cursor:pointer;justify-content:space-between">
      <div><b>${esc(c.asunto || '(sin asunto)')}</b><br><small class="quieta">${esc(c.de || '')}${c.buzon ? ' · ' + esc(c.buzon) : ''} · ${esc(c.carpeta || '')}</small></div>
      <small class="quieta">${esc(c.fecha || '')}${c.borrado ? ' · Borrado' : ''}</small>
    </div>`).join('');

  $('resultados').querySelectorAll('[data-idx]').forEach(el => {
    el.onclick = () => abrirCorreo(r.correos[Number(el.dataset.idx)], payload.carpeta);
  });
}

async function abrirCorreo(item, carpetaFija) {
  const origen = item.origen || carpetaFija;
  const c = await api.ver({carpeta: origen, dir: item.dir, clave: item.clave});
  if (c.error) {
    $('q-resumen').textContent = c.error;
    return;
  }
  $('panel-lectura').hidden = false;
  $('lec-asunto').textContent = c.asunto || '(sin asunto)';
  $('lec-meta').textContent = `De: ${c.de || '—'} · Para: ${c.para || '—'} · Fecha: ${c.fecha || '—'}`;
  $('lec-cuerpo').textContent = c.texto || '';
  const adjs = c.adjuntos || [];
  $('lec-adjuntos').innerHTML = adjs.map((a, i) =>
    `<button class="btn claro" data-adj="${i}">Guardar ${esc(a.nombre)} (${peso(a.bytes)})</button>`
  ).join(' ');
  $('lec-adjuntos').querySelectorAll('[data-adj]').forEach(btn => {
    btn.onclick = () => api.guardar_adjunto({
      carpeta: origen, dir: item.dir, clave: item.clave, n: Number(btn.dataset.adj)
    });
  });
}

async function arrancar() {
  api = window.pywebview.api;
  estado = await api.inicio();
  pintarCarpetas();
  pintarBuzones();
  $('btn-anadir').onclick = async () => {
    const r = await api.anadir_carpeta('');
    if (r.carpetas) {
      estado = r;
      pintarCarpetas();
      pintarBuzones();
    }
  };
  $('btn-refrescar').onclick = async () => {
    const r = await api.estado_buzones();
    estado.buzones = r.buzones || [];
    pintarBuzones();
  };
  $('form-buscar').onsubmit = ejecutarBusqueda;
}

window.addEventListener('pywebviewready', arrancar);
