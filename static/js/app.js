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
  if (res.status === 401 && !path.startsWith('/api/auth/')) {
    // Session expirée : revenir à la connexion en gardant la page visée.
    location.href = '/connexion?suivant=' + encodeURIComponent(location.pathname + location.search);
    throw new Error('Session expirée.');
  }
  if (!res.ok) {
    const err = new Error(body.error || `Erreur ${res.status}`);
    err.code = body.code;
    err.status = res.status;
    throw err;
  }
  return body;
}

/** Session courante, ou redirection vers l'écran de connexion. */
export async function exigerSession() {
  try {
    const { utilisateur } = await api('/api/auth/session');
    return utilisateur;
  } catch {
    location.href = '/connexion?suivant=' + encodeURIComponent(location.pathname + location.search);
    throw new Error('Authentification requise.');
  }
}

export const peut = (utilisateur, permission) =>
  Boolean(utilisateur?.permissions?.includes(permission));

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
  ['/',                 'Tableau de bord'],
  ['/patients',         'Patients'],
  ['/journal',          'Journal'],
  ['/regles',           'Règles CPIC'],
  ['/interoperabilite', 'Interopérabilité'],
];

/** En-tête institutionnel + onglets, injectés dans #nav de chaque page. */
export function mountNav(current, utilisateur) {
  const host = $('#nav');
  if (!host) return;
  const aujourdhui = new Date().toLocaleDateString('fr-FR',
    { day: '2-digit', month: 'long', year: 'numeric' });
  host.innerHTML = `
    <header class="letterhead">
      <div>
        <div class="lh-title">AlertePGx</div>
        <div class="lh-sub">Aide à la décision pharmacogénomique — Service d'anesthésie-réanimation</div>
      </div>
      <div class="lh-right">
        <b>${esc(utilisateur?.nom ?? '—')}</b>
        ${esc(utilisateur?.role_libelle ?? '')}<br>${aujourdhui}
        <button id="bDeconnexion" style="color:var(--sun);text-decoration:underline;
          font-size:12.5px;font-style:italic;padding:0;margin-top:4px">Déconnexion</button>
      </div>
    </header>
    <nav class="tabs" aria-label="Navigation principale">
      ${PAGES.map(([href, label]) => `<a href="${href}"${
        href === current ? ' aria-current="page"' : ''}>${label}</a>`).join('')}
    </nav>`;

  const bouton = $('#bDeconnexion');
  if (bouton) bouton.onclick = async () => {
    await postJSON('/api/auth/deconnexion', {}).catch(() => {});
    location.href = '/connexion';
  };
}

/** Jauge en demi-cercle, graduée — lecture d'instrument plutôt que d'anneau. */
export function gauge(ratio, couleur, largeur = 118) {
  const clamped = Math.max(0, Math.min(1, ratio));
  const h = largeur / 2 + 10, cx = largeur / 2, cy = largeur / 2, r = largeur / 2 - 12;
  const arc = (frac) => {
    const a = Math.PI * (1 - frac);
    return `${cx + r * Math.cos(a)} ${cy - r * Math.sin(a)}`;
  };
  const long = clamped > 0.5 ? 1 : 0;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map(f => {
    const a = Math.PI * (1 - f);
    const x1 = cx + (r - 7) * Math.cos(a), y1 = cy - (r - 7) * Math.sin(a);
    const x2 = cx + (r + 4) * Math.cos(a), y2 = cy - (r + 4) * Math.sin(a);
    return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"
            stroke="var(--rule-2)" stroke-width="1"/>`;
  }).join('');
  return `<svg width="${largeur}" height="${h}" viewBox="0 0 ${largeur} ${h}" aria-hidden="true">
    <path d="M ${arc(0)} A ${r} ${r} 0 0 1 ${arc(1)}"
          fill="none" stroke="var(--hair)" stroke-width="9"/>
    ${clamped > 0 ? `<path d="M ${arc(0)} A ${r} ${r} 0 ${long} 1 ${arc(clamped)}"
          fill="none" stroke="${couleur}" stroke-width="9"/>` : ''}
    ${ticks}
  </svg>`;
}

export function errorBox(host, message) {
  host.innerHTML = `<div class="msg err">${esc(message)}</div>`;
}
