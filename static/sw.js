const CACHE_NAME = "kms-absen-offline-v15";

const urlsToCache = [
    "/",
    "/static/manifest.json",
    "/static/css/tailwindv4.css",
    "/static/js/sweetalert2.js",
    "/static/js/karyawan/dashboard-core.js",
    "/static/js/karyawan/dashboard-absen.js",
    "/static/js/karyawan/dashboard-modal.js",
    "/static/img/logo.png",

    // --- ASET OFFLINE ---
    "/static/js/localforage.min.js",
    "/static/js/face-api.min.js",
    "/static/models/tiny_face_detector_model-weights_manifest.json",
    "/static/models/tiny_face_detector_model-shard1"
];

// 1. INSTALL: Cache aset statis dasar
self.addEventListener("install", event => {
    self.skipWaiting();
    event.waitUntil(
        caches.open(CACHE_NAME).then(cache => cache.addAll(urlsToCache))
    );
});

// 2. ACTIVATE: Hapus cache lama
self.addEventListener("activate", event => {
    event.waitUntil(
        caches.keys().then(keys => Promise.all(
            keys.map(key => {
                if (key !== CACHE_NAME) return caches.delete(key);
            })
        ))
    );
    return self.clients.claim();
});

// 3. FETCH: Logika Cerdas
self.addEventListener("fetch", event => {
    const req = event.request;
    const url = new URL(req.url);

    // Jangan pernah cache method POST, PUT, DELETE, dll.
    if (req.method !== 'GET') {
        return;
    }

    // Filter URL khusus yang tidak boleh dicache
    if (url.pathname.startsWith("/api/") ||
        url.pathname.includes("/auth/logout") ||
        url.pathname.startsWith("/admin")) {
        return;
    }

    // B. HALAMAN HTML (Navigasi: Login, Dashboard, dll)
    if (req.mode === 'navigate') {
        event.respondWith(
            fetch(req)
                .then(networkRes => {
                    if (networkRes.status === 200) {
                        const resClone = networkRes.clone();
                        caches.open(CACHE_NAME).then(cache => cache.put(req, resClone));
                    }
                    return networkRes;
                })
                .catch(() => {
                    return caches.match(req).then(cachedRes => {
                        if (cachedRes) return cachedRes;

                        return caches.match('/dashboard')
                            .then(dash => dash || caches.match('/'));
                    });
                })
        );
        return;
    }

    // C. ASET STATIS (Gambar, CSS, JS): Cache First
    event.respondWith(
        caches.match(req).then(res => res || fetch(req))
    );
});

// Import localForage ke dalam Service Worker
importScripts('/static/js/localforage.min.js');

// 4. BACKGROUND SYNC: Kirim data saat sinyal kembali (bahkan saat web ditutup)
self.addEventListener('sync', event => {
    if (event.tag === 'sync-absen-bg') {
        console.log('🔄 [PWA] Background Sync dipicu!');
        event.waitUntil(prosesSyncLatarBelakang());
    }
});

async function prosesSyncLatarBelakang() {
    const antrian = await localforage.getItem('offline_absen') || [];
    if (antrian.length === 0) return;

    let sisaAntrian = [];

    for (let item of antrian) {
        try {
            const formData = new FormData();
            formData.append('latitude', item.lat);
            formData.append('longitude', item.long);
            formData.append('tipe', item.tipe);
            formData.append('is_offline', 'true');
            formData.append('created_at', item.waktu);

            // Convert Base64 Data URL ke Blob secara aman di Service Worker
            const responseBase64 = await fetch(item.foto);
            const blob = await responseBase64.blob();
            formData.append('foto', blob, `offline_${item.id}.jpg`);

            const res = await fetch('/api/absen', { method: 'POST', body: formData });

            if (!res.ok && res.status >= 500) {
                throw new Error("Server Error, coba lagi nanti");
            }
        } catch (err) {
            sisaAntrian.push(item);
        }
    }

    await localforage.setItem('offline_absen', sisaAntrian);
}