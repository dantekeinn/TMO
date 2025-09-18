document.addEventListener('DOMContentLoaded', () => {
  const menu = document.getElementById('menu');
  const indicator = document.getElementById('indicator');
  const urls = window.appUrls || {};

  // Si alguna ruta no está, evitamos /undefined
  const safe = (u) => (typeof u === 'string' && u.trim() ? u : '#');

  const items = [
    { icon: 'fa-solid fa-users',      link: safe(urls.nomina),   label: 'Nómina' },
    { icon: 'fa-solid fa-chart-line', link: safe(urls.metricas), label: 'Métricas' },
    { icon: 'fa-solid fa-briefcase',  link: safe(urls.gestor),   label: 'Gestor de nómina' },
    { icon: 'fa-solid fa-clock',      link: safe(urls.panel),    label: 'TMO' }     // ✅ ahora va a /panel
  ];

  const count = items.length;
  const angleStep = 360 / count;
  document.documentElement.style.setProperty('--items', count);

  items.forEach((item, index) => {
    const link = document.createElement('a');
    link.href = item.link;
    link.className = 'item';
    link.title = item.label;
    link.setAttribute('aria-label', item.label);
    link.style.setProperty('--angle', `${index * -angleStep}deg`);

    const icon = document.createElement('i');
    icon.className = item.icon;
    link.appendChild(icon);

    // indicador
    link.addEventListener('mouseenter', () => {
      indicator.style.display = 'block';
      indicator.style.setProperty('--indicator-angle', `${index * -angleStep + 60}deg`);
    });

    menu.appendChild(link);
  });

  menu.addEventListener('mouseleave', () => (indicator.style.display = 'none'));
  document.getElementById('center').addEventListener('mouseenter', () => (indicator.style.display = 'none'));

  // Fondo animado (igual que en panel)
  const canvas = document.getElementById("bg");
  const ctx = canvas.getContext("2d");
  let w, h, particles = [];

  function resize() { w = canvas.width = window.innerWidth; h = canvas.height = window.innerHeight; }
  window.addEventListener("resize", resize); resize();

  class Particle {
    constructor() {
      this.x = Math.random() * w;
      this.y = Math.random() * h;
      this.vx = (Math.random() - 0.5) * 1.2;
      this.vy = (Math.random() - 0.5) * 1.2;
      this.size = 2 + Math.random() * 6;
    }
    update() {
      this.x += this.vx; this.y += this.vy;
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

