// ============================================================
// DASHBOARD CORE: VARIABEL GLOBAL, JAM, TAB, GPS & PWA
// ============================================================

// --- VARIABEL GLOBAL UTAMA ---
let currentLat = "", currentLong = "";
let tipeAbsenSekarang = "";
let streamKamera = null;
let timeOffset = 0;

// --- SYNC JAM SERVER DENGAN DEVICE OFFSET ---
function updateClock() {
    const currentClientTime = new Date();
    const currentServerTime = new Date(currentClientTime.getTime() + timeOffset);
    
    const dateEl = document.getElementById('current-date');
    const serverClockEl = document.getElementById('server-clock');

    const dateOptions = { weekday: 'long', day: 'numeric', month: 'long' };
    if (dateEl) dateEl.innerText = currentServerTime.toLocaleDateString('id-ID', dateOptions);
    
    if (serverClockEl) {
        const hours = String(currentServerTime.getHours()).padStart(2, '0');
        const minutes = String(currentServerTime.getMinutes()).padStart(2, '0');
        const seconds = String(currentServerTime.getSeconds()).padStart(2, '0');
        serverClockEl.innerText = `${hours}:${minutes}:${seconds}`;
    }
}

// --- GPS BACKGROUND TRACKER ---
function lacakGPSLatarBelakang() {
    if (navigator.geolocation) {
        navigator.geolocation.getCurrentPosition(
            (p) => {
                currentLat = p.coords.latitude;
                currentLong = p.coords.longitude;
                console.log("🛰️ [GPS BACKGROUND] Koordinat dikunci:", currentLat, currentLong);
            },
            (err) => {
                console.warn("⚠️ [GPS BACKGROUND] Gagal melacak:", err.message);
            },
            { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 }
        );
    }
}

// --- TAB SWITCHER ---
function switchTab(tabName) {
    ['home', 'approval', 'menu'].forEach(t => {
        const content = document.getElementById('tab-' + t);
        const btn = document.getElementById('nav-' + t);
        
        if (content) content.classList.add('hidden');
        if (btn) btn.classList.replace('text-blue-600', 'text-slate-400');
    });

    const targetContent = document.getElementById('tab-' + tabName);
    const targetBtn = document.getElementById('nav-' + tabName);

    if (targetContent) targetContent.classList.remove('hidden');
    if (targetBtn) targetBtn.classList.replace('text-slate-400', 'text-blue-600');
}

// --- UPLOAD FOTO PROFIL ---
async function uploadFotoProfil(input) {
    if (!input.files || !input.files[0]) return;
    const file = input.files[0];

    const konfirmasi = await Swal.fire({
        title: 'Ganti Foto Profil?',
        text: "Anda yakin ingin menggunakan foto ini?",
        icon: 'question',
        showCancelButton: true,
        confirmButtonText: 'Ya, Upload',
        cancelButtonText: 'Batal',
        confirmButtonColor: '#3b82f6',
        cancelButtonColor: '#64748b',
        reverseButtons: true
    });

    if (!konfirmasi.isConfirmed) {
        input.value = "";
        return;
    }

    const formData = new FormData();
    formData.append('file', file);

    Swal.fire({
        title: 'Mengupload...',
        text: 'Mohon tunggu sebentar',
        allowOutsideClick: false,
        didOpen: () => Swal.showLoading()
    });

    try {
        const res = await fetch('/api/update_profile_pic', {
            method: 'POST',
            body: formData
        });
        const data = await res.json();

        if (data.status === 'success') {
            const img = document.getElementById('displayProfilePic');
            const initial = document.getElementById('displayInitial');
            
            if (img) {
                img.src = "/uploads/" + data.path + "?t=" + new Date().getTime(); 
                img.classList.remove('hidden');
            }
            if (initial) initial.classList.add('hidden');

            Swal.fire({ 
                icon: 'success', 
                title: 'Berhasil', 
                text: 'Foto profil diperbarui!', 
                timer: 1500, 
                showConfirmButton: false 
            }).then(() => location.reload());
        } else {
            throw new Error(data.pesan);
        }
    } catch (err) {
        console.error(err);
        Swal.fire({ icon: 'error', title: 'Gagal', text: err.message || 'Terjadi kesalahan server' });
    }
}

function bacaPengumuman(judul, konten, waktu) {
    const mainContent = document.getElementById('main-content');
    const currentScroll = mainContent ? mainContent.scrollTop : 0;

    Swal.fire({
        title: `<span class="text-base font-extrabold text-slate-800">${judul}</span>`,
        html: `
            <div class="text-left mt-2">
                <div class="inline-flex items-center gap-1.5 text-[10px] font-bold text-blue-600 bg-blue-50 px-2.5 py-1 rounded-full mb-3 border border-blue-100">
                    Disiarkan pada: ${waktu.substring(0, 16)}
                </div>
                <div class="text-xs text-slate-600 font-medium leading-relaxed bg-slate-50 p-3.5 rounded-2xl border border-slate-100 max-h-[40vh] overflow-y-auto no-scrollbar">
                    ${konten.replace(/\n/g, '<br>')}
                </div>
            </div>
        `,
        confirmButtonText: 'Tutup',
        confirmButtonColor: '#2563eb',
        heightAuto: false,
        buttonsStyling: true,
        customClass: {
            confirmButton: 'w-full rounded-xl font-bold px-6 py-2.5 text-xs shadow-lg shadow-blue-500/20'
        },
        willClose: () => {
            if (mainContent) mainContent.scrollTop = currentScroll;
        }
    });
}

function loadPengumumanOtomatis() {
    fetch('/api/pengumuman/active')
    .then(r => r.json())
    .then(res => {
        if (res.status === 'success' && res.data.length > 0) {
            const el = document.getElementById('papanPengumumanKaryawan');
            if (!el) return;
            
            el.innerHTML = res.data.map(p => `
                <div onclick="bacaPengumuman('${p.judul.replace(/'/g, "\\'")}', '${p.konten.replace(/'/g, "\\'")}', '${p.created_at}')" 
                    class="bg-white p-4 rounded-3xl shadow-sm border border-slate-100 relative overflow-hidden flex items-center gap-4 cursor-pointer active:scale-95 transition-all mb-3 group">
                    <div class="absolute -right-6 -top-6 w-24 h-24 bg-blue-50 rounded-full blur-2xl group-hover:bg-blue-100 transition-colors"></div>
                    <div class="h-12 w-12 bg-blue-50 border border-blue-100 text-blue-600 rounded-full flex items-center justify-center text-xl shrink-0 z-10 relative">
                        <span class="animate-bounce mt-1">📢</span>
                        <span class="absolute top-0 right-0 flex h-3 w-3">
                            <span class="animate-ping absolute inline-flex h-full w-full rounded-full bg-rose-400 opacity-75"></span>
                            <span class="relative inline-flex rounded-full h-3 w-3 bg-rose-500 border-2 border-white"></span>
                        </span>
                    </div>
                    <div class="flex-1 min-w-0 z-10">
                        <div class="flex items-center justify-between mb-1">
                            <span class="text-[9px] font-bold bg-sky-100 text-sky-600 px-2 py-0.5 rounded shadow-sm uppercase tracking-wider">Pengumuman</span>
                            <span class="text-[9px] font-bold text-slate-400">${p.created_at.substring(0, 10)}</span>
                        </div>
                        <h4 class="font-bold text-slate-800 text-sm truncate pr-2">${p.judul}</h4>
                        <p class="text-[10px] text-slate-500 font-medium line-clamp-1 mt-0.5">${p.konten}</p>
                    </div>
                    <div class="text-slate-300 z-10 pr-1 group-hover:text-blue-500 transition-colors">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7"></path></svg>
                    </div>
                </div>
            `).join('');
            
            el.classList.remove('hidden');
        }
    });
}

// --- MIGRASI DATA OFFLINE LAMA ---
async function migrasiDataOfflineLama() {
    const dataLama = localStorage.getItem('offline_absen');
    if (dataLama) {
        try {
            const antrianLama = JSON.parse(dataLama);
            if (antrianLama.length > 0) {
                let antrianBaru = await localforage.getItem('offline_absen') || [];
                antrianBaru = antrianBaru.concat(antrianLama);
                await localforage.setItem('offline_absen', antrianBaru);
                console.log("✅ Berhasil migrasi " + antrianLama.length + " data absen.");
            }
            localStorage.removeItem('offline_absen');
        } catch(e) {
            console.error("Gagal migrasi data lama:", e);
        }
    }
}

// --- DOM INITIALIZER ---
document.addEventListener("DOMContentLoaded", () => {
    // Sync Server Time
    const serverTimeStr = document.getElementById('serverTimeTimestamp')?.value;
    if (serverTimeStr) {
        const serverTime = new Date(serverTimeStr.replace(/-/g, '/'));
        const clientTime = new Date();
        timeOffset = serverTime.getTime() - clientTime.getTime();
    }
    
    setInterval(updateClock, 1000);
    updateClock();

    lacakGPSLatarBelakang();
    switchTab('home');
    loadPengumumanOtomatis();
    migrasiDataOfflineLama();

    // Register Service Worker PWA
    if ('serviceWorker' in navigator) {
        window.addEventListener('load', function() {
            navigator.serviceWorker.register('/sw.js', { scope: '/' })
                .then(reg => console.log('✅ PWA ServiceWorker Registered! Scope:', reg.scope))
                .catch(err => console.log('❌ ServiceWorker Failed:', err));
        });
    }
});