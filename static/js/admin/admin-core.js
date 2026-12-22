// ============================================================
// ADMIN CORE: NAVIGASI, PROFIL, PASSWORD & HELPER UTAMA
// ============================================================

// --- DROPDOWN PROFILE ---
function toggleProfileMenu() {
    const menu = document.getElementById('profileMenu');
    if (menu) {
        menu.classList.toggle('hidden');
    }
}

document.addEventListener('click', function(e) {
    const menu = document.getElementById('profileMenu');
    const btn = document.querySelector('button[onclick="toggleProfileMenu()"]');
    if (menu && btn && !menu.contains(e.target) && !btn.contains(e.target) && !menu.classList.contains('hidden')) {
        menu.classList.add('hidden');
    }
});

// --- TOGGLE PASSWORD VISIBILITY ---
function togglePassword(inputId, btn) {
    const input = document.getElementById(inputId);
    const icon = btn.querySelector('svg');
    
    if (input.type === "password") {
        input.type = "text";
        icon.innerHTML = '<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"></path><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"></path>';
        btn.classList.add('text-blue-600');
    } else {
        input.type = "password";
        icon.innerHTML = '<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21"></path>';
        btn.classList.remove('text-blue-600');
    }
}

// --- FORM GANTI PASSWORD ---
const formGantiPass = document.getElementById('formGantiPass');
if (formGantiPass) {
    formGantiPass.addEventListener('submit', function(e) {
        e.preventDefault();
        
        const p1 = document.getElementById('passBaru').value;
        const p2 = document.getElementById('passKonf').value;

        if (p1.length < 6) {
            Swal.fire({
                icon: 'warning',
                title: 'Password Lemah',
                text: 'Password minimal harus 6 karakter.',
                confirmButtonColor: '#f59e0b'
            });
            return;
        }

        if (p1 !== p2) {
            Swal.fire({
                icon: 'error',
                title: 'Password Tidak Sama',
                text: 'Konfirmasi password tidak cocok dengan password baru.',
                confirmButtonColor: '#ef4444'
            });
            return;
        }

        const fd = new FormData(this);
        Swal.fire({
            title: 'Menyimpan...',
            allowOutsideClick: false,
            didOpen: () => Swal.showLoading()
        });

        fetch('/admin/update_profile', { method: 'POST', body: fd })
        .then(r => r.json())
        .then(d => {
            if(d.status === 'success') {
                document.getElementById('modalGantiPass').classList.add('hidden');
                this.reset();
                document.getElementById('passBaru').type = 'password';
                document.getElementById('passKonf').type = 'password';
                
                Swal.fire({
                    icon: 'success',
                    title: 'Berhasil',
                    text: d.pesan,
                    timer: 2000,
                    showConfirmButton: false
                });
            } else {
                Swal.fire('Gagal', d.pesan, 'error');
            }
        })
        .catch(() => {
            Swal.fire('Error', 'Terjadi kesalahan koneksi', 'error');
        });
    });
}

// Buka admin-core.js, cari fungsi switchTab:
function switchTab(tabName) {
    // Tambahkan 'reports' ke dalam array tabs
    const tabs = ['home', 'karyawan', 'approval', 'reports'];
    
    tabs.forEach(t => {
        const content = document.getElementById(`tab-${t}`);
        if (content) content.classList.add('hidden');

        const iconBox = document.getElementById(`icon-${t}`);
        if (iconBox) {
            iconBox.className = "h-8 w-14 rounded-full flex items-center justify-center transition-colors text-slate-400";
        }
        
        const navBtn = document.getElementById(`nav-${t}`);
        if (navBtn) {
            const span = navBtn.querySelector('span');
            if (span) span.className = "text-[10px] font-bold text-slate-400";
        }
    });

    const selectedContent = document.getElementById(`tab-${tabName}`);
    if (selectedContent) {
        selectedContent.classList.remove('hidden');
        selectedContent.classList.add('fade-in');
    }

    const activeIcon = document.getElementById(`icon-${tabName}`);
    if (activeIcon) {
        activeIcon.className = "h-8 w-14 rounded-full flex items-center justify-center transition-colors bg-blue-50 text-blue-600";
    }

    const activeNav = document.getElementById(`nav-${tabName}`);
    if (activeNav) {
        const activeSpan = activeNav.querySelector('span');
        if (activeSpan) activeSpan.className = "text-[10px] font-bold text-blue-600";
    }
    localStorage.setItem('active_tab_admin', tabName);

    // Memicu pencucian data otomatis saat tab laporan dibuka
    if (tabName === 'reports' && typeof loadAnalyticsData === 'function') {
        loadAnalyticsData();
    }
}

// --- HELPER KONTROL MODAL & TEKS ---
function closeModal(modalId) {
    const modal = document.getElementById(modalId);
    if (modal) modal.classList.add('hidden');
}

function openModal(modalId) {
    const modal = document.getElementById(modalId);
    if (modal) modal.classList.remove('hidden');
}

function setText(elementId, text) {
    const el = document.getElementById(elementId);
    if (el) el.innerText = text;
}

// --- LOGOUT ADMIN ---
function logoutAdmin() {
    Swal.fire({
        title: 'Logout Admin?',
        text: "Sesi akan diakhiri.",
        icon: 'warning',
        showCancelButton: true,
        confirmButtonText: 'Ya, Keluar',
        confirmButtonColor: '#ef4444'
    }).then((result) => {
        if (result.isConfirmed) {
            if ('caches' in window) {
                caches.keys().then(names => {
                    names.forEach(name => caches.delete(name));
                });
            }
            if ('serviceWorker' in navigator) {
                navigator.serviceWorker.getRegistrations().then(regs => {
                    regs.forEach(reg => reg.unregister());
                });
            }
            window.location.href = '/auth/logout';
        }
    });
}

// --- INITIALIZER DOM ---
document.addEventListener("DOMContentLoaded", function() {
    const lastTab = localStorage.getItem('active_tab_admin') || 'home';
    switchTab(lastTab);

    // Sync Jam Server Realtime
    const serverTimeStr = document.getElementById('serverTimeTimestamp')?.value;
    let adminTimeOffset = 0;
    if (serverTimeStr) {
        const serverTime = new Date(serverTimeStr.replace(/-/g, '/'));
        const clientTime = new Date();
        adminTimeOffset = serverTime.getTime() - clientTime.getTime();
    }
    
    setInterval(() => {
        const currentClientTime = new Date();
        const currentServerTime = new Date(currentClientTime.getTime() + adminTimeOffset);
        
        const hours = String(currentServerTime.getHours()).padStart(2, '0');
        const minutes = String(currentServerTime.getMinutes()).padStart(2, '0');
        const seconds = String(currentServerTime.getSeconds()).padStart(2, '0');
        
        const clockEl = document.getElementById('admin-server-clock');
        if (clockEl) {
            clockEl.innerText = `${hours}:${minutes}:${seconds}`;
        }
    }, 1000);
});

// === THEME, EFFECT & WAVE MODAL CONTROLLER ===
let _draftTheme = 'blue';
let _draftEffect = 'none';
let _draftWave = '1';
let _savedTheme = 'blue';
let _savedEffect = 'none';
let _savedWave = '1';

function updateWaveToggleUI(waveVal) {
    const container = document.getElementById('switchWaveContainer');
    const dot = document.getElementById('switchWaveDot');
    if (!container || !dot) return;

    if (waveVal === '1') {
        container.classList.remove('bg-slate-200');
        container.classList.add('bg-blue-600');
        dot.style.transform = 'translateX(16px)';
    } else {
        container.classList.remove('bg-blue-600');
        container.classList.add('bg-slate-200');
        dot.style.transform = 'translateX(0px)';
    }
}

function togglePreviewWave() {
    _draftWave = _draftWave === '1' ? '0' : '1';
    if (typeof applyThemeToDOM === 'function') {
        applyThemeToDOM(_draftTheme, _draftEffect, _draftWave);
    }
    updateWaveToggleUI(_draftWave);
}

function bukaModalTema() {
    _savedTheme = localStorage.getItem('app_theme') || 'blue';
    _savedEffect = localStorage.getItem('app_effect') || 'none';
    _savedWave = localStorage.getItem('app_wave') || '1';

    _draftTheme = _savedTheme;
    _draftEffect = _savedEffect;
    _draftWave = _savedWave;

    updateActiveThemeUI(_draftTheme);
    updateActiveEffectUI(_draftEffect);
    updateWaveToggleUI(_draftWave);
    switchThemeTab('color');
    document.getElementById('modalThemeSettings')?.classList.remove('hidden');
}

function batalModalTema() {
    if (typeof applyThemeToDOM === 'function') {
        applyThemeToDOM(_savedTheme, _savedEffect, _savedWave);
    }
    document.getElementById('modalThemeSettings')?.classList.add('hidden');
}

function switchThemeTab(tab) {
    const isColor = tab === 'color';
    document.getElementById('themeTabPanelColor')?.classList.toggle('hidden', !isColor);
    document.getElementById('themeTabPanelEffect')?.classList.toggle('hidden', isColor);

    const btnColor = document.getElementById('themeTabBtnColor');
    const btnEffect = document.getElementById('themeTabBtnEffect');
    const activeCls = "py-2 rounded-lg text-xs font-bold transition-all bg-white text-blue-600 shadow-sm";
    const idleCls = "py-2 rounded-lg text-xs font-bold transition-all text-slate-500 hover:text-slate-700";

    if (btnColor) btnColor.className = isColor ? activeCls : idleCls;
    if (btnEffect) btnEffect.className = isColor ? idleCls : activeCls;
}

function updateActiveThemeUI(activeTheme) {
    document.querySelectorAll('.theme-btn').forEach(btn => {
        const isSelected = btn.getAttribute('data-theme-btn') === activeTheme;
        if (isSelected) {
            btn.classList.remove('border-slate-200', 'bg-slate-50', 'text-slate-700');
            btn.classList.add('border-blue-600', 'bg-blue-50', 'text-blue-600', 'ring-2', 'ring-blue-100');
        } else {
            btn.classList.remove('border-blue-600', 'bg-blue-50', 'text-blue-600', 'ring-2', 'ring-blue-100');
            btn.classList.add('border-slate-200', 'bg-slate-50', 'text-slate-700');
        }
    });
}

function updateActiveEffectUI(activeEffect) {
    document.querySelectorAll('.effect-btn').forEach(btn => {
        const isSelected = btn.getAttribute('data-effect-btn') === activeEffect;
        if (isSelected) {
            btn.classList.remove('border-slate-200', 'bg-slate-50', 'text-slate-700');
            btn.classList.add('border-blue-600', 'bg-blue-50', 'text-blue-600', 'ring-2', 'ring-blue-100');
        } else {
            btn.classList.remove('border-blue-600', 'bg-blue-50', 'text-blue-600', 'ring-2', 'ring-blue-100');
            btn.classList.add('border-slate-200', 'bg-slate-50', 'text-slate-700');
        }
    });
}

function previewTema(themeName) {
    _draftTheme = themeName;
    if (typeof applyThemeToDOM === 'function') {
        applyThemeToDOM(_draftTheme, _draftEffect, _draftWave);
    }
    updateActiveThemeUI(_draftTheme);
}

function previewEfek(effectName) {
    _draftEffect = effectName;
    if (typeof applyThemeToDOM === 'function') {
        applyThemeToDOM(_draftTheme, _draftEffect, _draftWave);
    }
    updateActiveEffectUI(_draftEffect);
}

function simpanPengaturanTema() {
    Swal.fire({
        title: 'Menyimpan...',
        allowOutsideClick: false,
        didOpen: () => Swal.showLoading()
    });

    const fdTheme = new FormData();
    fdTheme.append('theme', _draftTheme);

    const fdEffect = new FormData();
    fdEffect.append('effect', _draftEffect);

    const fdWave = new FormData();
    fdWave.append('wave', _draftWave);

    Promise.all([
        fetch('/admin/save_theme', { method: 'POST', body: fdTheme }).then(r => r.json()),
        fetch('/admin/save_effect', { method: 'POST', body: fdEffect }).then(r => r.json()),
        fetch('/admin/save_wave', { method: 'POST', body: fdWave }).then(r => r.json())
    ])
    .then(([resTheme, resEffect, resWave]) => {
        if (resTheme.status === 'success' && resEffect.status === 'success' && resWave.status === 'success') {
            _savedTheme = _draftTheme;
            _savedEffect = _draftEffect;
            _savedWave = _draftWave;

            localStorage.setItem('app_theme', _savedTheme);
            localStorage.setItem('app_effect', _savedEffect);
            localStorage.setItem('app_wave', _savedWave);
            document.getElementById('modalThemeSettings')?.classList.add('hidden');

            Swal.fire({
                icon: 'success',
                title: 'Berhasil',
                text: 'Pengaturan tampilan berhasil diterapkan.',
                timer: 1500,
                showConfirmButton: false
            });
        } else {
            Swal.fire('Gagal', 'Gagal menyimpan pengaturan tema.', 'error');
        }
    })
    .catch(() => Swal.fire('Error', 'Gagal menghubungi server.', 'error'));
}
