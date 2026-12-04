/* Planche clinique : mannequin anatomique et points de mesure.
 *
 * Chaque point est posé à l'endroit du corps d'où la valeur est réellement
 * issue — le capteur, pas l'organe théorique : la SpO2 au doigt (oxymètre
 * de pouls), la pression au bras (brassard), la température au front.
 * Seuls la fréquence cardiaque et le DFG renvoient à l'organe lui-même.
 *
 * Bleu = valeur dans les bornes attendues, ambre = à surveiller,
 * rouge = hors bornes. Le point du cœur bat au rythme réellement mesuré.
 */

const COULEUR = {
  vert:   '#4DA3FF',   // dans les bornes
  nc:     '#8E99AC',
  jaune:  '#F0B429',
  orange: '#F0803C',
  rouge:  '#FF4D5E',   // hors bornes
};

/* Repères anatomiques, en pourcentage de l'image du mannequin.
 * L'image est figée : ces coordonnées sont stables. */
const ANCRES = {
  temperature: { x: 50.1, y: 5.6,  site: 'Front — thermomètre frontal' },
  fc:          { x: 54.8, y: 26.3, site: 'Cœur — tracé ECG' },
  pa:          { x: 22.5, y: 27.2, site: 'Bras — brassard' },
  dfg:         { x: 57.5, y: 34.6, site: 'Rein — estimation biologique' },
  spo2:        { x: 93.0, y: 50.4, site: 'Doigt — oxymètre de pouls' },
};

const REDUIT = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

/**
 * @param {HTMLElement} hote conteneur
 * @param {Array} reperes [{cle, libelle, valeur, unite, niveau, cote}]
 * @param {number|null} fc fréquence cardiaque, pour cadencer le battement
 * @returns {Function} fonction de démontage
 */
export function mountBodyMap(hote, reperes, fc) {
  const utiles = reperes.filter((r) => ANCRES[r.cle]);

  hote.innerHTML = `
    <div class="bm-stage">
      <img class="bm-img" src="/static/img/patient-body.png" alt=""
           draggable="false" decoding="async">
      ${utiles.map((r) => {
        const a = ANCRES[r.cle];
        const c = COULEUR[r.niveau] ?? COULEUR.nc;
        const bat = r.cle === 'fc' && !REDUIT;
        return `<span class="bm-dot${bat ? ' bm-beat' : ''}"
          data-cle="${r.cle}"
          style="left:${a.x}%;top:${a.y}%;--c:${c}"
          title="${a.site}"><i></i></span>`;
      }).join('')}
    </div>
    <svg class="bm-lines" aria-hidden="true"></svg>
    ${utiles.map((r) => {
      const c = COULEUR[r.niveau] ?? COULEUR.nc;
      return `<div class="bm-tag bm-${r.cote}" data-cle="${r.cle}">
        <span class="bm-k">${r.libelle}</span>
        <span class="bm-v" style="color:${c}">${r.valeur}${
          r.unite ? `<em>${r.unite}</em>` : ''}</span>
        <span class="bm-s">${ANCRES[r.cle].site}</span>
      </div>`;
    }).join('')}`;

  // Battement au rythme mesuré : 72 /min → une pulsation toutes 0,83 s.
  const coeur = hote.querySelector('.bm-beat');
  if (coeur && fc > 0) {
    coeur.style.setProperty('--periode', `${(60 / fc).toFixed(2)}s`);
  }

  const svg = hote.querySelector('.bm-lines');

  function tracer() {
    const cadre = hote.getBoundingClientRect();
    if (!cadre.width) return;
    svg.setAttribute('viewBox', `0 0 ${cadre.width} ${cadre.height}`);

    const traits = [];
    for (const r of utiles) {
      const dot = hote.querySelector(`.bm-dot[data-cle="${r.cle}"]`);
      const tag = hote.querySelector(`.bm-tag[data-cle="${r.cle}"]`);
      if (!dot || !tag) continue;

      const d = dot.getBoundingClientRect();
      const t = tag.getBoundingClientRect();
      const dx = d.left - cadre.left + d.width / 2;
      const dy = d.top - cadre.top + d.height / 2;
      const tx = (r.cote === 'left' ? t.right : t.left) - cadre.left;
      const ty = t.top - cadre.top + t.height / 2;
      // Coude : segment horizontal depuis l'étiquette, puis oblique
      const coude = r.cote === 'left' ? tx + (dx - tx) * 0.45
                                      : tx - (tx - dx) * 0.45;
      traits.push(
        `<path class="bm-line" d="M ${tx} ${ty} L ${coude} ${ty} L ${dx} ${dy}"/>`
      );
    }
    svg.innerHTML = traits.join('');
  }

  const img = hote.querySelector('.bm-img');
  if (img.complete) tracer(); else img.addEventListener('load', tracer, { once: true });

  const observateur = new ResizeObserver(tracer);
  observateur.observe(hote);

  return function demonter() {
    observateur.disconnect();
    hote.innerHTML = '';
  };
}
