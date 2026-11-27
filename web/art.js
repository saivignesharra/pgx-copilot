// Illustrations: the interactive DNA helix (canvas), pill artwork and icons (SVG).

const TAU = Math.PI * 2;
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

function shade(hex, amount) {
  const n = parseInt(hex.replace("#", ""), 16);
  const mix = (c) => Math.round(amount < 0 ? c * (1 + amount) : c + (255 - c) * amount);
  const r = mix(n >> 16), g = mix((n >> 8) & 255), b = mix(n & 255);
  return `rgb(${r},${g},${b})`;
}

// ---------- DNA helix ----------
// Backbone beads + one glossy "gene bead" pair per tested gene, coloured by clinical effect.

export class Helix {
  constructor(host, { onHover, onSelect } = {}) {
    this.host = host;
    this.canvas = document.createElement("canvas");
    host.appendChild(this.canvas);
    this.ctx = this.canvas.getContext("2d");
    this.onHover = onHover;
    this.onSelect = onSelect;
    this.genes = [];
    this.angle = 0;
    this.velocity = reduceMotion ? 0 : 0.0045;
    this.assembly = 1;
    this.hits = [];
    this.hovered = null;
    this.tilt = -0.32;

    new ResizeObserver(() => this.resize()).observe(host);
    this.bindPointer();
    this.resize();
    this.loop = this.loop.bind(this);
    requestAnimationFrame(this.loop);
  }

  setGenes(genes) {
    this.genes = genes;
    this.assembly = reduceMotion ? 1 : 0;   // replay the build-up for each new patient
    this.start = performance.now();
  }

  resize() {
    const r = this.host.getBoundingClientRect();
    const dpr = Math.min(devicePixelRatio || 1, 2);
    this.w = r.width; this.h = r.height;
    this.canvas.width = r.width * dpr; this.canvas.height = r.height * dpr;
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  bindPointer() {
    let dragging = false, lastX = 0, moved = 0;
    const local = (e) => {
      const r = this.canvas.getBoundingClientRect();
      return [e.clientX - r.left, e.clientY - r.top];
    };
    this.canvas.addEventListener("pointerdown", (e) => {
      dragging = true; moved = 0; lastX = e.clientX;
      this.canvas.setPointerCapture(e.pointerId);
    });
    this.canvas.addEventListener("pointermove", (e) => {
      if (dragging) {
        const dx = e.clientX - lastX;
        lastX = e.clientX; moved += Math.abs(dx);
        this.angle += dx * 0.012;
        this.velocity = dx * 0.0016;
      }
      const [x, y] = local(e);
      const hit = this.hitTest(x, y);
      if (hit !== this.hovered) {
        this.hovered = hit;
        this.canvas.style.cursor = hit ? "pointer" : "";
        this.onHover?.(hit, x, y);
      } else if (hit) this.onHover?.(hit, x, y);
    });
    this.canvas.addEventListener("pointerup", (e) => {
      dragging = false;
      if (moved < 4) {
        const hit = this.hitTest(...local(e));
        if (hit) this.onSelect?.(hit);
      }
    });
    this.canvas.addEventListener("pointerleave", () => { this.hovered = null; this.onHover?.(null); });
  }

  hitTest(x, y) {
    for (const h of this.hits) if ((x - h.x) ** 2 + (y - h.y) ** 2 < (h.r + 4) ** 2) return h.gene;
    return null;
  }

  loop(now) {
    if (this.assembly < 1) this.assembly = Math.min(1, (now - this.start) / 1600);
    if (!reduceMotion) {
      this.angle += this.velocity;
      this.velocity += (0.0045 - this.velocity) * 0.02;   // ease back to the idle spin
    }
    this.draw();
    requestAnimationFrame(this.loop);
  }

  draw() {
    const { ctx, w, h } = this;
    ctx.clearRect(0, 0, w, h);
    if (!w || !h) return;

    const dark = document.documentElement.dataset.theme === "dark";
    // glossy coral strands (light) / deep red strands (dark); neutral genes are pearl
    const backbone = dark ? ["#FF8A80", "#C4141B", "#3D0306"] : ["#FFD9C8", "#F47A4B", "#B8380F"];
    const rungCol = dark ? "rgba(255,90,90,.22)" : "rgba(242,98,46,.22)";
    const tones = { change: css("--change"), adjust: css("--adjust"), fine: css("--fine"), none: "#ECECF0" };

    const cx = w * 0.53, cy = h * 0.47;
    const height = h * 0.84, radius = Math.min(w * 0.23, 118);
    const turns = w < 520 ? 1.4 : 2, steps = w < 520 ? 30 : 40;
    const cos = Math.cos(this.tilt), sin = Math.sin(this.tilt);
    const ease = 1 - Math.pow(1 - this.assembly, 3);

    const geneSlots = new Map();
    this.genes.forEach((g, i) => {
      const slot = Math.round(((i + 0.5) / this.genes.length) * (steps - 6)) + 3;
      geneSlots.set(slot, g);
    });

    const beads = [], rungs = [];
    for (let i = 0; i < steps; i++) {
      const t = i / (steps - 1);
      const appear = Math.min(1, Math.max(0, ease * 1.35 - t * 0.35));
      if (appear <= 0) continue;
      const theta = t * turns * TAU + this.angle;
      const yRaw = (t - 0.5) * height;
      const gene = geneSlots.get(i);
      const ends = [0, Math.PI].map((phase) => {
        const xRaw = Math.sin(theta + phase) * radius * (0.6 + 0.4 * appear);
        const z = Math.cos(theta + phase);
        return { x: cx + xRaw * cos - yRaw * sin, y: cy + xRaw * sin + yRaw * cos, z };
      });
      rungs.push({ a: ends[0], b: ends[1], gene, appear });
      ends.forEach((p) => beads.push({
        ...p, appear,
        r: (gene ? 16 : 10) * (0.7 + 0.3 * (p.z + 1) / 2),
        color: gene ? tones[gene.effect] : null,
        gene: gene || null,
      }));
      // small backbone beads between steps for a continuous strand
      if (i < steps - 1) {
        for (const phase of [0, Math.PI]) {
          const th = theta + (turns * TAU) / (steps - 1) / 2 + phase;
          const yr = yRaw + height / (steps - 1) / 2;
          const xr = Math.sin(th) * radius * (0.6 + 0.4 * appear);
          const z = Math.cos(th);
          beads.push({ x: cx + xr * cos - yr * sin, y: cy + xr * sin + yr * cos, z, appear,
                       r: 7.5 * (0.7 + 0.3 * (z + 1) / 2), color: null });
        }
      }
    }

    // soft ground shadow (an ellipse, so no hard edges)
    ctx.save();
    ctx.translate(cx + height * 0.5 * -sin * 0.9, h * 0.95);
    ctx.scale(1, 0.18);
    const g = ctx.createRadialGradient(0, 0, 0, 0, 0, radius * 1.6);
    g.addColorStop(0, dark ? "rgba(255,43,43,.35)" : "rgba(120,50,20,.22)");
    g.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = g;
    ctx.beginPath(); ctx.arc(0, 0, radius * 1.6, 0, TAU); ctx.fill();
    ctx.restore();

    // rungs behind beads
    for (const { a, b, gene, appear } of rungs) {
      ctx.globalAlpha = appear;
      ctx.strokeStyle = gene ? shade(tones[gene.effect], dark ? -0.1 : 0.35) : rungCol;
      ctx.lineWidth = gene ? 4 : 2.5;
      ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
    }

    this.hits = [];
    beads.sort((p, q) => p.z - q.z);
    for (const p of beads) {
      ctx.globalAlpha = p.appear * (0.55 + 0.45 * (p.z + 1) / 2);
      const base = p.color;
      const [hi, mid, lo] = base ? [shade(base, 0.6), base, shade(base, -0.45)] : backbone;
      const grad = ctx.createRadialGradient(p.x - p.r * 0.35, p.y - p.r * 0.4, p.r * 0.05, p.x, p.y, p.r);
      grad.addColorStop(0, hi);
      grad.addColorStop(0.5, mid);
      grad.addColorStop(1, lo);
      ctx.fillStyle = grad;
      ctx.beginPath(); ctx.arc(p.x, p.y, p.r * p.appear, 0, TAU); ctx.fill();
      // specular highlight gives the glassy, rendered look
      ctx.fillStyle = "rgba(255,255,255,.55)";
      ctx.beginPath(); ctx.ellipse(p.x - p.r * 0.32, p.y - p.r * 0.38, p.r * 0.28, p.r * 0.16, -0.6, 0, TAU); ctx.fill();
      if (p.gene) {
        if (p.gene.effect === "change" && p.z > 0 && !reduceMotion) {
          // slow pulse: the one ambient motion, reserved for genes that change a medicine
          const k = (performance.now() % 1800) / 1800;
          ctx.globalAlpha = (1 - k) * 0.5;
          ctx.strokeStyle = tones.change;
          ctx.lineWidth = 2;
          ctx.beginPath(); ctx.arc(p.x, p.y, p.r + 4 + k * 14, 0, TAU); ctx.stroke();
          ctx.globalAlpha = p.appear;
        }
        ctx.strokeStyle = dark ? "rgba(255,255,255,.85)" : "rgba(255,255,255,.95)";
        ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(p.x, p.y, p.r * p.appear + 1, 0, TAU); ctx.stroke();
        if (this.hovered === p.gene) {
          ctx.globalAlpha = 1;
          ctx.strokeStyle = dark ? "#fff" : "#1C1C21";
          ctx.lineWidth = 2;
          ctx.beginPath(); ctx.arc(p.x, p.y, p.r + 5, 0, TAU); ctx.stroke();
        }
        if (p.z > -0.2) this.hits.unshift({ x: p.x, y: p.y, r: p.r, gene: p.gene });
      }
    }
    ctx.globalAlpha = 1;
  }
}

// ---------- pill artwork ----------

const TONE = { CHANGE_DRUG: "change", ADJUST_DOSE: "adjust", USE_DOSING_ALGORITHM: "adjust",
               STANDARD: "fine", INDETERMINATE: "none", NO_RECOMMENDATION: "none" };
export const toneOf = (action) => TONE[action] || "none";

let pillId = 0;
export function pill(action, size = 56) {
  const id = `p${pillId++}`;
  const tone = toneOf(action);
  const color = `var(--${tone === "none" ? "muted" : tone})`;
  return `
  <svg width="${size}" height="${size}" viewBox="0 0 64 64" aria-hidden="true">
    <defs>
      <linearGradient id="${id}a" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="#fff" stop-opacity=".55"/><stop offset=".5" stop-color="#fff" stop-opacity="0"/>
      </linearGradient>
      <linearGradient id="${id}b" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#DADADF"/>
      </linearGradient>
      <filter id="${id}s" x="-30%" y="-30%" width="160%" height="160%"><feDropShadow dx="0" dy="4" stdDeviation="3" flood-opacity=".18"/></filter>
    </defs>
    <g transform="rotate(-35 32 32)" filter="url(#${id}s)">
      <path d="M32 20 H44 a12 12 0 0 1 0 24 H32 Z" fill="url(#${id}b)"/>
      <path d="M32 20 H20 a12 12 0 0 0 0 24 H32 Z" fill="${color}"/>
      <rect x="8" y="20" width="48" height="24" rx="12" fill="url(#${id}a)"/>
      <rect x="13" y="24" width="16" height="4" rx="2" fill="#fff" opacity=".55"/>
    </g>
  </svg>`;
}

// ---------- icons ----------

const stroke = (d, size = 22) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;

export const icons = {
  overview: stroke('<path d="M4 11.5 12 5l8 6.5V19a1 1 0 0 1-1 1h-4v-5h-6v5H5a1 1 0 0 1-1-1z"/>'),
  medicines: stroke('<path d="M10.5 3.5a5 5 0 0 1 7.07 7.07l-7.07 7.07a5 5 0 0 1-7.07-7.07z"/><path d="m7 7 7 7"/>'),
  genes: stroke('<path d="M7 3c0 6 10 6 10 12s-10 6-10 6"/><path d="M17 3c0 6-10 6-10 12s10 6 10 6"/><path d="M8.5 7h7M8.5 17h7"/>'),
  report: stroke('<path d="M7 3h7l4 4v13a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/><path d="M14 3v4h4M9 12h6M9 16h4"/>'),
  ask: stroke('<path d="M5 18.5V7a3 3 0 0 1 3-3h8a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3H9z"/><path d="M9 9.5h6M9 12.5h3.5"/>'),
  upload: stroke('<path d="M12 15V4M7.5 8.5 12 4l4.5 4.5M5 15v3a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-3"/>'),
  sun: stroke('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>', 20),
  moon: stroke('<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>', 20),
  close: stroke('<path d="M6 6l12 12M18 6 6 18"/>', 20),
  chevron: stroke('<path d="m9 6 6 6-6 6"/>', 18),
  alert: stroke('<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 2.6 17.2A2 2 0 0 0 4.3 20h15.4a2 2 0 0 0 1.7-2.8L13.7 3.9a2 2 0 0 0-3.4 0z"/>', 18),
  check: stroke('<path d="m5 12.5 4.5 4.5L19 7.5"/>', 18),
  send: stroke('<path d="M5 12h13M13 6l6 6-6 6"/>', 20),
  download: stroke('<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19h14"/>', 18),
  swap: stroke('<path d="M5 12h14M14 7l5 5-5 5"/>', 18),
};

export const brandMark = `
  <svg width="40" height="40" viewBox="0 0 40 40" aria-hidden="true">
    <circle cx="20" cy="20" r="20" fill="var(--accent)"/>
    <path d="M14 9c0 8 12 8 12 11s-12 3-12 11M26 9c0 8-12 8-12 11s12 3 12 11" stroke="#fff" stroke-width="2.2" fill="none" stroke-linecap="round"/>
    <path d="M15.5 13.5h9M15.5 26.5h9" stroke="#fff" stroke-width="2" stroke-linecap="round" opacity=".7"/>
  </svg>`;
