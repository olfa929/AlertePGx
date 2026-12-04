/* Planche clinique tridimensionnelle.
 *
 * Silhouette anatomique construite par assemblage de primitives : aucun
 * fichier de modèle à charger, donc rien à télécharger ni à licencier.
 * L'enveloppe est translucide pour laisser voir les organes, dont la
 * couleur traduit l'état clinique mesuré (SpO2, DFG...).
 *
 * Les repères sont des éléments HTML : ils restent lisibles, sélectionnables
 * et accessibles, reliés au point anatomique par une ligne de rappel SVG
 * recalculée à chaque image.
 */

import * as THREE from 'https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js';

const TEINTE = {
  rouge:  0xC2303C,
  orange: 0xD98324,
  jaune:  0xC9A227,
  vert:   0x2E9E90,
  nc:     0x7A818C,
};

const REDUIT = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

/* --- construction du corps ------------------------------------------- */

function enveloppe() {
  const groupe = new THREE.Group();
  const peau = new THREE.MeshPhysicalMaterial({
    color: 0xE9E3D8, roughness: 0.62, metalness: 0.02,
    transparent: true, opacity: 0.3, depthWrite: false,
    side: THREE.DoubleSide, clearcoat: 0.5, clearcoatRoughness: 0.5,
  });

  const ajouter = (geo, x, y, z, rot) => {
    const m = new THREE.Mesh(geo, peau);
    m.position.set(x, y, z);
    if (rot) m.rotation.set(rot[0] || 0, rot[1] || 0, rot[2] || 0);
    groupe.add(m);
    return m;
  };
  const ovale = (r, sx, sy, sz) => {
    const g = new THREE.SphereGeometry(r, 40, 28);
    g.scale(sx, sy, sz);
    return g;
  };
  const membre = (r, l) => new THREE.CapsuleGeometry(r, l, 8, 24);

  // tête et cou
  ajouter(ovale(0.102, 0.95, 1.22, 1.05), 0, 1.658, 0);
  ajouter(ovale(0.075, 1, 0.5, 1), 0, 1.565, 0.012);      // mâchoire
  ajouter(membre(0.043, 0.055), 0, 1.502, 0);

  // tronc
  ajouter(ovale(0.168, 1.06, 1.1, 0.66), 0, 1.318, 0);    // thorax
  ajouter(ovale(0.142, 1.02, 0.92, 0.62), 0, 1.122, 0);   // abdomen
  ajouter(ovale(0.152, 1.04, 0.74, 0.64), 0, 0.962, 0);   // bassin

  // épaules et bras
  for (const c of [-1, 1]) {
    ajouter(ovale(0.071, 1, 0.92, 1), c * 0.186, 1.416, 0);
    ajouter(membre(0.046, 0.235), c * 0.212, 1.255, 0, [0, 0, c * 0.075]);
    ajouter(ovale(0.049, 1, 0.9, 1), c * 0.232, 1.105, 0);   // coude
    ajouter(membre(0.039, 0.225), c * 0.244, 0.975, 0, [0, 0, c * 0.028]);
    ajouter(ovale(0.046, 0.85, 1.25, 0.5), c * 0.252, 0.835, 0);  // main
  }

  // membres inférieurs
  for (const c of [-1, 1]) {
    ajouter(membre(0.073, 0.285), c * 0.083, 0.735, 0, [0, 0, c * 0.016]);
    ajouter(ovale(0.062, 1, 0.9, 1), c * 0.086, 0.545, 0);   // genou
    ajouter(membre(0.054, 0.27), c * 0.088, 0.385, 0);
    ajouter(ovale(0.048, 0.95, 0.72, 1.85), c * 0.09, 0.048, 0.035);  // pied
  }

  return groupe;
}

/* Organes mis en évidence : leur couleur porte l'information clinique. */
function organes() {
  const groupe = new THREE.Group();
  const index = {};

  const tissu = (couleur) => new THREE.MeshStandardMaterial({
    color: couleur, roughness: 0.42, metalness: 0.05,
    emissive: couleur, emissiveIntensity: 0.3,
    transparent: true, opacity: 0.94,
  });
  const ovale = (r, sx, sy, sz) => {
    const g = new THREE.SphereGeometry(r, 32, 22);
    g.scale(sx, sy, sz);
    return g;
  };

  const poser = (cle, geo, x, y, z, rot) => {
    const m = new THREE.Mesh(geo, tissu(TEINTE.nc));
    m.position.set(x, y, z);
    if (rot) m.rotation.set(rot[0] || 0, rot[1] || 0, rot[2] || 0);
    groupe.add(m);
    (index[cle] ||= []).push(m);
  };

  // poumons — état respiratoire (SpO2)
  for (const c of [-1, 1]) {
    poser('spo2', ovale(0.072, 0.78, 1.42, 0.62), c * 0.072, 1.338, 0.004,
          [0, 0, c * -0.06]);
  }
  // cœur — fréquence cardiaque
  poser('fc', ovale(0.052, 0.95, 1.12, 0.88), -0.03, 1.283, 0.055, [0.2, 0, 0.35]);
  // reins — fonction rénale (DFG)
  for (const c of [-1, 1]) {
    poser('dfg', ovale(0.036, 0.72, 1.45, 0.78), c * 0.072, 1.068, -0.052);
  }
  // réseau vasculaire du bras — pression artérielle
  poser('pa', new THREE.CapsuleGeometry(0.011, 0.44, 4, 12), 0.206, 1.112, 0.03,
        [0, 0, 0.055]);
  // tronc cérébral / hypothalamus — température
  poser('temperature', ovale(0.044, 1, 0.82, 1), 0, 1.648, -0.008);

  return { groupe, index };
}

/* --- montage ---------------------------------------------------------- */

/**
 * @param {HTMLElement} hote conteneur (position:relative)
 * @param {Array} reperes [{cle, libelle, valeur, unite, niveau, cote}]
 * @returns {Function} fonction de démontage
 */
export function mountBody3D(hote, reperes) {
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(31, 1, 0.1, 50);
  camera.position.set(0, 1.02, 3.75);
  camera.lookAt(0, 0.93, 0);

  const rendu = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  rendu.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  rendu.outputColorSpace = THREE.SRGBColorSpace;
  rendu.toneMapping = THREE.ACESFilmicToneMapping;
  rendu.toneMappingExposure = 1.12;
  rendu.domElement.style.cssText = 'display:block;width:100%;height:100%;cursor:grab';
  hote.appendChild(rendu.domElement);

  // éclairage : une dominante froide d'imagerie, un contre-jour pour le relief
  scene.add(new THREE.HemisphereLight(0xD6E2F5, 0x161A22, 0.75));
  const cle = new THREE.DirectionalLight(0xFFFFFF, 1.45);
  cle.position.set(2.2, 3.1, 2.6);
  scene.add(cle);
  const contre = new THREE.DirectionalLight(0x8FB6F0, 1.05);
  contre.position.set(-2.4, 1.4, -2.2);
  scene.add(contre);
  const face = new THREE.DirectionalLight(0xFFF3DC, 0.42);
  face.position.set(0, 0.6, 3);
  scene.add(face);

  const pivot = new THREE.Group();
  const corps = enveloppe();
  const { groupe: visceres, index } = organes();
  pivot.add(visceres, corps);   // organes rendus avant l'enveloppe translucide
  scene.add(pivot);

  // couleur des organes selon l'état clinique mesuré
  for (const r of reperes) {
    const meshes = index[r.cle];
    if (!meshes) continue;
    const couleur = new THREE.Color(TEINTE[r.niveau] ?? TEINTE.nc);
    for (const m of meshes) {
      m.material.color.copy(couleur);
      m.material.emissive.copy(couleur);
      m.material.emissiveIntensity = r.niveau === 'rouge' ? 0.62
                                   : r.niveau === 'orange' ? 0.46 : 0.3;
    }
  }

  /* --- repères HTML et lignes de rappel --- */
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'b3d-lines');
  hote.appendChild(svg);

  const etiquettes = reperes.map((r) => {
    const el = document.createElement('div');
    el.className = `b3d-tag b3d-${r.cote}`;
    el.innerHTML =
      `<span class="b3d-k">${r.libelle}</span>` +
      `<span class="b3d-v" style="color:#${(TEINTE[r.niveau] ?? TEINTE.nc)
        .toString(16).padStart(6, '0')}">${r.valeur}` +
      `${r.unite ? `<em>${r.unite}</em>` : ''}</span>`;
    hote.appendChild(el);

    const ligne = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    ligne.setAttribute('class', 'b3d-line');
    svg.appendChild(ligne);

    const point = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    point.setAttribute('r', '3.2');
    point.setAttribute('class', 'b3d-pt');
    svg.appendChild(point);

    return { ...r, el, ligne, point, ancre: index[r.cle]?.[0] };
  });

  const vecteur = new THREE.Vector3();

  function placerReperes(l, h) {
    for (const t of etiquettes) {
      if (!t.ancre) continue;
      t.ancre.getWorldPosition(vecteur);
      const profondeur = vecteur.clone().applyMatrix4(camera.matrixWorldInverse).z;
      vecteur.project(camera);
      const x = (vecteur.x * 0.5 + 0.5) * l;
      const y = (-vecteur.y * 0.5 + 0.5) * h;

      // l'organe passe derrière le corps : on atténue sans masquer
      const cache = profondeur < -3.75;
      t.el.style.opacity = cache ? '.42' : '1';
      t.ligne.style.opacity = cache ? '.3' : '1';

      const boite = t.el.getBoundingClientRect();
      const hoteBoite = hote.getBoundingClientRect();
      const ex = t.cote === 'left'
        ? boite.right - hoteBoite.left
        : boite.left - hoteBoite.left;
      const ey = boite.top - hoteBoite.top + boite.height / 2;
      const coude = t.cote === 'left' ? ex + (x - ex) * 0.42 : ex - (ex - x) * 0.42;

      t.ligne.setAttribute('d', `M ${ex} ${ey} L ${coude} ${ey} L ${x} ${y}`);
      t.point.setAttribute('cx', x);
      t.point.setAttribute('cy', y);
    }
  }

  /* --- rotation : automatique au repos, manuelle à la souris --- */
  let angle = -0.22, vitesse = REDUIT ? 0 : 0.0021;
  let glisse = false, dernierX = 0, inertie = 0;

  const debut = (e) => {
    glisse = true; vitesse = 0; inertie = 0;
    dernierX = (e.touches ? e.touches[0] : e).clientX;
    rendu.domElement.style.cursor = 'grabbing';
  };
  const bouge = (e) => {
    if (!glisse) return;
    const x = (e.touches ? e.touches[0] : e).clientX;
    inertie = (x - dernierX) * 0.0085;
    angle += inertie;
    dernierX = x;
    if (e.cancelable) e.preventDefault();
  };
  const fin = () => {
    if (!glisse) return;
    glisse = false;
    rendu.domElement.style.cursor = 'grab';
  };

  rendu.domElement.addEventListener('pointerdown', debut);
  window.addEventListener('pointermove', bouge, { passive: false });
  window.addEventListener('pointerup', fin);
  rendu.domElement.addEventListener('touchstart', debut, { passive: true });
  window.addEventListener('touchmove', bouge, { passive: false });
  window.addEventListener('touchend', fin);

  let largeur = 0, hauteur = 0;
  function redimensionner() {
    const l = hote.clientWidth, h = hote.clientHeight;
    if (!l || !h || (l === largeur && h === hauteur)) return;
    largeur = l; hauteur = h;
    camera.aspect = l / h;
    camera.updateProjectionMatrix();
    rendu.setSize(l, h, false);
    svg.setAttribute('viewBox', `0 0 ${l} ${h}`);
    svg.setAttribute('width', l);
    svg.setAttribute('height', h);
  }

  const observateur = new ResizeObserver(redimensionner);
  observateur.observe(hote);
  redimensionner();

  let actif = true, horloge = 0;
  (function boucle() {
    if (!actif) return;
    requestAnimationFrame(boucle);
    redimensionner();
    if (!largeur) return;

    if (!glisse) {
      if (Math.abs(inertie) > 0.0004) {
        angle += inertie;
        inertie *= 0.94;
      } else {
        angle += vitesse;
      }
    }
    pivot.rotation.y = angle;

    // battement discret des organes critiques, coupé si l'utilisateur
    // a demandé moins d'animation
    if (!REDUIT) {
      horloge += 0.016;
      const pulsation = 1 + Math.sin(horloge * 2.1) * 0.08;
      for (const t of etiquettes) {
        if (t.niveau !== 'rouge' || !index[t.cle]) continue;
        for (const m of index[t.cle]) {
          m.material.emissiveIntensity = 0.62 * pulsation;
        }
      }
    }

    rendu.render(scene, camera);
    placerReperes(largeur, hauteur);
  })();

  return function demonter() {
    actif = false;
    observateur.disconnect();
    window.removeEventListener('pointermove', bouge);
    window.removeEventListener('pointerup', fin);
    window.removeEventListener('touchmove', bouge);
    window.removeEventListener('touchend', fin);
    scene.traverse((o) => {
      o.geometry?.dispose();
      if (Array.isArray(o.material)) o.material.forEach((m) => m.dispose());
      else o.material?.dispose();
    });
    rendu.dispose();
    hote.innerHTML = '';
  };
}
