/* Socle commun : navigation, appels API, formatage. */

export const $  = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];

export const esc = s => String(s ?? '').replace(/[&<>"']/g,
  c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

export const LEVEL_FR = {
  rouge: 'Contre-indiqué', orange: 'Précaution forte', jaune: 'Vigilance',
  vert: "Pas d'alerte", nc: 'Non concluant',
};
export const PHENO_FR = {
  UM: 'Ultra-rapide', NM: 'Normal', IM: 'Intermédiaire', PM: 'Lent',
};
export const PHENO_LEVEL = { UM: 'rouge', PM: 'orange', IM: 'jaune', NM: 'vert' };
export const VIGILANCE_FR = {
  haute: 'Vigilance haute', moyenne: 'À vérifier', basse: 'Standard', nc: 'Non concluant',
};
export const VIGILANCE_LEVEL = {
  haute: 'rouge', moyenne: 'orange', basse: 'vert', nc: 'nc',
};

export async function api(path, opts) {
  const res = await fetch(path, opts);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || `Erreur ${res.status}`);
  return body;
}

export const postJSON = (path, data) =>
  api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(data) });

export const initials = name => String(name || '?').trim().split(/\s+/)
  .slice(0, 2).map(w => w[0]).join('').toUpperCase();

const MOIS = ['janv.','févr.','mars','avr.','mai','juin',
              'juil.','août','sept.','oct.','nov.','déc.'];

export function dateFR(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(+d)) return iso;
  return `${d.getDate()} ${MOIS[d.getMonth()]} ${d.getFullYear()}`;
}

export function heureFR(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(+d)) return iso;
  return d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
}

/** « dans 7 jours », « aujourd'hui », « il y a 2 jours ». */
export function joursRestants(iso) {
  const d = new Date(iso);
  if (Number.isNaN(+d)) return '';
  const jours = Math.round((d - new Date().setHours(0, 0, 0, 0)) / 86400000);
  if (jours === 0) return "aujourd'hui";
  if (jours === 1) return 'demain';
  if (jours > 1) return `dans ${jours} jours`;
  return `il y a ${-jours} jour${jours < -1 ? 's' : ''}`;
}

const PAGES = [
  ['/',          'Tableau de bord'],
  ['/patients',  'Patients'],
  ['/journal',   'Journal'],
  ['/regles',    'Règles CPIC'],
];

/** Barre de navigation commune, injectée dans #nav de chaque page. */
export function mountNav(current) {
  const host = $('#nav');
  if (!host) return;
  host.innerHTML = `
    <div class="wrap topbar">
      <nav class="nav">
        <a class="brand" href="/"><span class="mark">PG</span> AlertePGx</a>
        <div class="nav-links">
          ${PAGES.map(([href, label]) => `<a href="${href}"${
            href === current ? ' aria-current="page"' : ''}>${label}</a>`).join('')}
        </div>
        <div class="nav-user">
          <span class="av">LA</span>
          <div><b>Dr L. Ammar</b><span>Anesthésie-réanimation</span></div>
        </div>
      </nav>
    </div>`;
}

/** Jauge circulaire SVG. `ratio` entre 0 et 1. */
export function gauge(ratio, couleur, taille = 74) {
  const r = (taille - 9) / 2, c = 2 * Math.PI * r, m = taille / 2;
  const clamped = Math.max(0, Math.min(1, ratio));
  return `<svg width="${taille}" height="${taille}" viewBox="0 0 ${taille} ${taille}"
       role="img" aria-hidden="true" style="transform:rotate(-90deg)">
    <circle cx="${m}" cy="${m}" r="${r}" fill="none" stroke="var(--sunken)" stroke-width="7"/>
    <circle cx="${m}" cy="${m}" r="${r}" fill="none" stroke="${couleur}" stroke-width="7"
      stroke-linecap="round" stroke-dasharray="${c}"
      stroke-dashoffset="${c * (1 - clamped)}"/>
  </svg>`;
}

export function errorBox(host, message) {
  host.innerHTML = `<div class="msg err">${esc(message)}</div>`;
}
