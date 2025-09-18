(function () {
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  const fNombre = $('#fNombre');
  const fLider  = $('#fLider');
  const fTmoMin = $('#fTmoMin');
  const fTmoMax = $('#fTmoMax');
  const btnOrden = $('#btnOrdenTMO');
  const btnLimpiar = $('#btnLimpiar');
  const table = $('#tablaAgentes');
  if (!table) return;

  function parseTmo(cell) {
    const txt = (cell.textContent || '').trim();
    const n = parseInt(txt, 10);
    return isNaN(n) ? null : n;
  }

  function getColIndexByHeader(name) {
    const ths = $$('#tablaAgentes thead th');
    return ths.findIndex(th => (th.dataset.col || th.textContent).trim() === name);
  }

  const idxNombre = getColIndexByHeader('NOMBRE');
  const idxLider  = getColIndexByHeader('LIDER');
  const idxTmoSeg = getColIndexByHeader('TMO (seg)');

  function applyFilters() {
    const nom = (fNombre?.value || '').trim().toLowerCase();
    const lid = (fLider?.value || '').trim().toLowerCase();
    const min = fTmoMin?.value ? Number(fTmoMin.value) : null;
    const max = fTmoMax?.value ? Number(fTmoMax.value) : null;

    $$('#tablaAgentes tbody tr').forEach(tr => {
      const tdNom = idxNombre >= 0 ? tr.children[idxNombre] : null;
      const tdLid = idxLider  >= 0 ? tr.children[idxLider]  : null;
      const tdTmo = idxTmoSeg >= 0 ? tr.children[idxTmoSeg] : null;

      const okNom = !nom || (tdNom && tdNom.textContent.toLowerCase().includes(nom));
      const okLid = !lid || (tdLid && tdLid.textContent.toLowerCase().includes(lid));

      let okTmo = true;
      if (tdTmo) {
        const val = parseTmo(tdTmo);
        if (min !== null && val !== null) okTmo = okTmo && (val >= min);
        if (max !== null && val !== null) okTmo = okTmo && (val <= max);
      }

      tr.style.display = (okNom && okLid && okTmo) ? '' : 'none';
    });
  }

  function sortByTmoAsc() {
    if (idxTmoSeg < 0) return;
    const tbody = $('#tablaAgentes tbody');
    const rows = $$('#tablaAgentes tbody tr')
      .filter(tr => tr.style.display !== 'none')
      .sort((a, b) => {
        const va = parseTmo(a.children[idxTmoSeg]);
        const vb = parseTmo(b.children[idxTmoSeg]);
        if (va === null && vb === null) return 0;
        if (va === null) return 1;
        if (vb === null) return -1;
        return va - vb;
      });
    rows.forEach(r => tbody.appendChild(r));
  }

  function clearFilters() {
    if (fNombre) fNombre.value = '';
    if (fLider)  fLider.value  = '';
    if (fTmoMin) fTmoMin.value = '';
    if (fTmoMax) fTmoMax.value = '';
    applyFilters();
  }

  [fNombre, fLider, fTmoMin, fTmoMax].forEach(inp => {
    if (inp) inp.addEventListener('input', applyFilters);
  });
  if (btnOrden)   btnOrden.addEventListener('click', sortByTmoAsc);
  if (btnLimpiar) btnLimpiar.addEventListener('click', clearFilters);

  // ✅ uso de rutas inyectadas desde Flask
  const urls = window.appUrls || {};
  console.log("Rutas disponibles:", urls);

})();

// 🎨 Background animado
document.addEventListener("DOMContentLoaded", () => {
  const canvas = document.getElementById("bg");
  const ctx = canvas.getContext("2d");
  let w, h, particles = [];

  function resize() {
    w = canvas.width = window.innerWidth;
    h = canvas.height = window.innerHeight;
  }
  window.addEventListener("resize", resize);
  resize();

  class Particle {
    constructor() {
      this.x = Math.random() * w;
      this.y = Math.random() * h;
      this.vx = (Math.random() - 0.5) * 1.2;
      this.vy = (Math.random() - 0.5) * 1.2;
      this.size = 2 + Math.random() * 6;
    }
    update() {
      this.x += this.vx;
      this.y += this.vy;
      if (this.x < 0 || this.x > w) this.vx *= -1;
      if (this.y < 0 || this.y > h) this.vy *= -1;
    }
    draw() {
      ctx.beginPath();
      ctx.arc(this.x, this.y, this.size, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(120, 200, 255, 0.35)";
      ctx.fill();
    }
  }

  for (let i = 0; i < 100; i++) particles.push(new Particle());

  function animate() {
    ctx.clearRect(0, 0, w, h);

    let gradient = ctx.createLinearGradient(0, 0, w, h);
    gradient.addColorStop(0, "rgb(5, 10, 20)");
    gradient.addColorStop(1, "rgb(15, 40, 60)");
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, w, h);

    let radial = ctx.createRadialGradient(w/2, h/2, 0, w/2, h/2, w/2);
    radial.addColorStop(0, "rgba(0, 180, 255, 0.25)");
    radial.addColorStop(0.4, "rgba(0, 150, 200, 0.1)");
    radial.addColorStop(1, "transparent");
    ctx.fillStyle = radial;
    ctx.fillRect(0, 0, w, h);

    particles.forEach(p => { p.update(); p.draw(); });
    requestAnimationFrame(animate);
  }
  animate();
});
