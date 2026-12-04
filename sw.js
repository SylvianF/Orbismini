// Une seule valeur à changer à chaque version (identique au ?v= de index.html).
const VERSION = '20261204-facture-goldtrade';
const CACHE = 'mon-or-' + VERSION;
self.addEventListener('install', e => {
  self.skipWaiting();
  e.waitUntil(
    caches
      .open(CACHE)
      .then(c =>
        c.addAll(
          [
            './',
            './index.html',
            './style.css',
            './estimation.css',
            './print.css',
            './fiscal.js',
            './freshness.js',
            './gold-chart.js',
            './app.js',
            './estimation.js',
            './silver.js',
            './meteo.js',
            './alerte-cours.js',
            './scan.js',
            './cours-plus.js',
            './c3e.js',
            './mobile.js',
            './alignment.js',
            './quick-prices.js',
            './print.js',
            './orbiscan-cadre.js',
            './precommande.js',
            './edit-fields.js',
            './update.js',
            './theme.js',
            './scan-feuille.js',
            './scan-propre.js',
            './ticket.js',
            './chiffres.js',
            './logo-cndo.png',
            './manifest.webmanifest',
            './icon.svg',
            './icon.png',
            './favicon.ico',
          ]
            .flatMap(url => (/\.(js|css)$/.test(url) ? [url, url + '?v=' + VERSION] : [url]))
            .map(url => new Request(url, { cache: 'reload' }))
        )
      )
  );
});
self.addEventListener('activate', e =>
  e.waitUntil(
    Promise.all([
      self.clients.claim(),
      caches
        .keys()
        .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))),
    ])
  )
);
self.addEventListener('fetch', e => {
  if (
    new URL(e.request.url).origin !== self.location.origin ||
    new URL(e.request.url).pathname.includes('/api/') ||
    new URL(e.request.url).pathname.startsWith('/orbiscan')
  )
    return;
  e.respondWith(
    fetch(e.request, { cache: 'no-cache' })
      .then(r => {
        if (r.ok && e.request.method === 'GET') {
          const copy = r.clone();
          caches.open(CACHE).then(c => c.put(e.request, copy));
        }
        return r;
      })
      // Hors ligne (sous-sol, parking…) : la copie gardée. Une page demandée avec « ?vue=ticket »
      // est la même page que « / » : la copie de « / » sert, la vue se choisit dans la page.
      .catch(() =>
        caches
          .match(e.request)
          .then(r => r || (e.request.mode === 'navigate' ? caches.match(e.request, { ignoreSearch: true }) : r))
      )
  );
});
