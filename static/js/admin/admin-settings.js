// ============================================================
// ADMIN SETTINGS: DEPARTEMEN, CABANG, IZIN, JADWAL, EMAIL & SYSTEM
// ============================================================

// --- MANAJEMEN DEPARTEMEN ---
function submitDept(e) {
    e.preventDefault();
    const val = document.getElementById('newDeptName').value;
    const fd = new FormData();
    fd.append('dept_name', val);

    fetch('/admin/add_dept', { method: 'POST', body: fd }).then(r => r.json()).then(d => {
        if (d.status === 'success') Swal.fire('Sukses', d.pesan, 'success').then(() => location.reload());
    });
}

function hapusDepartemen(id, nama) {
    Swal.fire({
        title: 'Hapus Departemen?',
        text: `Anda akan menghapus departemen "${nama}".`,
        icon: 'warning',
        showCancelButton: true,
        confirmButtonColor: '#db2777',
        cancelButtonColor: '#cbd5e1',
        confirmButtonText: 'Ya, Hapus',
        cancelButtonText: 'Batal'
    }).then((result) => {
        if (result.isConfirmed) {
            const fd = new FormData();
            fd.append('id', id);

            fetch('/admin/delete_department', { method: 'POST', body: fd })
                .then(response => response.json())
                .then(data => {
                    if (data.status === 'success') {
                        Swal.fire({ title: 'Terhapus!', text: data.pesan, icon: 'success', timer: 1500, showConfirmButton: false })
                            .then(() => location.reload());
                    } else {
                        Swal.fire('Gagal', data.pesan, 'error');
                    }
                })
                .catch(() => Swal.fire('Error', 'Terjadi kesalahan server.', 'error'));
        }
    });
}

function filterDepartemen() {
    const input = document.getElementById('searchDeptInput').value.toLowerCase();
    const items = document.querySelectorAll('.dept-item');

    items.forEach(item => {
        const name = item.querySelector('.dept-name').innerText.toLowerCase();
        if (name.includes(input)) item.classList.remove('hidden');
        else item.classList.add('hidden');
    });
}

// --- MANAJEMEN LOKASI & CABANG GPS ---
function bukaModalLokasi() {
    document.getElementById('modalLokasi').classList.remove('hidden');
    fetch('/admin/get_location_settings')
        .then(res => res.json())
        .then(data => {
            if (data.status === 'success') {
                document.getElementById('inputLat').value = data.lat || '';
                document.getElementById('inputLong').value = data.long || '';
                document.getElementById('inputRadius').value = data.radius || '50';
            }
        });
}

function ambilLokasiAdmin() {
    const label = document.getElementById('labelAlamatAdmin');
    if (navigator.geolocation) {
        Swal.fire({ title: 'Mencari GPS...', didOpen: () => Swal.showLoading() });
        if (label) {
            label.classList.remove('hidden');
            label.innerHTML = '<span class="animate-pulse">Sedang melacak alamat...</span>';
            label.className = "text-[10px] text-slate-500 mt-2 text-center italic bg-slate-50 p-2 rounded-lg border border-slate-100";
        }

        navigator.geolocation.getCurrentPosition(async (pos) => {
            const lat = pos.coords.latitude;
            const long = pos.coords.longitude;
            document.getElementById('inputLat').value = lat;
            document.getElementById('inputLong').value = long;
            Swal.close();

            try {
                const res = await fetch(`/api/get_address?lat=${lat}&long=${long}`);
                const data = await res.json();
                if (data.status === 'success' && label) {
                    const alamat = data.address.join(', ');
                    label.innerHTML = `📍 <b>Lokasi Terdeteksi:</b><br>${alamat}`;
                    label.className = "text-[10px] text-emerald-700 mt-2 text-center bg-emerald-50 p-2 rounded-lg border border-emerald-100";
                } else if (label) {
                    label.innerText = "Koordinat ditemukan, tapi alamat tidak terdaftar.";
                }
            } catch (e) {
                if (label) label.innerText = "Gagal memuat nama alamat (Cek koneksi internet).";
            }
        }, () => {
            Swal.fire('Error', 'Gagal mengambil lokasi. Pastikan GPS aktif.', 'error');
            if (label) label.classList.add('hidden');
        }, { enableHighAccuracy: true });
    } else {
        Swal.fire('Error', 'Browser tidak support GPS', 'error');
    }
}

function simpanLokasi() {
    const lat = document.getElementById('inputLat').value;
    const long = document.getElementById('inputLong').value;
    const rad = document.getElementById('inputRadius').value;

    if (!lat || !long || !rad) {
        Swal.fire('Gagal', 'Semua kolom wajib diisi!', 'warning');
        return;
    }

    const fd = new FormData();
    fd.append('lat', lat);
    fd.append('long', long);
    fd.append('radius', rad);

    fetch('/admin/save_location_settings', { method: 'POST', body: fd })
        .then(res => res.json())
        .then(data => {
            if (data.status === 'success') {
                Swal.fire('Berhasil', 'Lokasi kantor diperbarui!', 'success');
                document.getElementById('modalLokasi').classList.add('hidden');
            } else {
                Swal.fire('Gagal', data.pesan, 'error');
            }
        });
}

function hapusLokasi() {
    Swal.fire({
        title: 'Matikan Fitur Lokasi?',
        text: "Karyawan akan bisa absen dari mana saja (Bebas Radius).",
        icon: 'warning',
        showCancelButton: true,
        confirmButtonColor: '#ef4444',
        cancelButtonColor: '#cbd5e1',
        confirmButtonText: 'Ya, Matikan!',
        cancelButtonText: 'Batal'
    }).then((result) => {
        if (result.isConfirmed) {
            fetch('/admin/delete_location_settings', { method: 'POST' })
                .then(res => res.json())
                .then(data => {
                    if (data.status === 'success') {
                        document.getElementById('inputLat').value = '';
                        document.getElementById('inputLong').value = '';
                        document.getElementById('inputRadius').value = '50';
                        document.getElementById('modalLokasi').classList.add('hidden');
                        Swal.fire('Fitur Dimatikan', 'Sekarang absen bebas lokasi.', 'success');
                    } else {
                        Swal.fire('Gagal', data.pesan, 'error');
                    }
                });
        }
    });
}

function cekAlamatManual() {
    const lat = document.getElementById('inputLat').value;
    const long = document.getElementById('inputLong').value;
    const label = document.getElementById('labelAlamatAdmin');

    if (lat && long) {
        if (label) {
            label.classList.remove('hidden');
            label.innerHTML = '<span class="animate-pulse text-purple-500">Mencari alamat dari koordinat...</span>';
            label.className = "text-[10px] text-slate-500 mt-2 text-center italic bg-slate-50 p-2 rounded-lg border border-slate-100";
        }

        fetch(`/api/get_address?lat=${lat}&long=${long}`)
            .then(res => res.json())
            .then(data => {
                if (data.status === 'success' && label) {
                    const alamat = data.address.join(', ');
                    label.innerHTML = `📍 <b>Lokasi Terdeteksi:</b><br>${alamat}`;
                    label.className = "text-[10px] text-emerald-700 mt-2 text-center bg-emerald-50 p-2 rounded-lg border border-emerald-100";
                } else if (label) {
                    label.innerHTML = "❌ Koordinat tidak valid / Alamat tidak ditemukan.";
                    label.className = "text-[10px] text-red-500 mt-2 text-center bg-red-50 p-2 rounded-lg border border-red-100";
                }
            })
            .catch(() => { if (label) label.innerText = "Gagal memuat alamat (Offline)."; });
    }
}

function submitBranch(e) {
    e.preventDefault();
    const fd = new FormData();
    fd.append('name', document.getElementById('newBranchName').value);
    fd.append('lat', document.getElementById('newBranchLat').value);
    fd.append('long', document.getElementById('newBranchLong').value);
    fd.append('radius', document.getElementById('newBranchRadius').value);

    fetch('/admin/add_branch', { method: 'POST', body: fd })
        .then(r => r.json())
        .then(d => {
            if (d.status === 'success') Swal.fire('Sukses', d.pesan, 'success').then(() => location.reload());
            else Swal.fire('Gagal', d.pesan, 'error');
        });
}

function hapusBranch(id, name) {
    Swal.fire({
        title: 'Hapus Cabang?', text: `Anda akan menghapus cabang "${name}".`, icon: 'warning', showCancelButton: true, confirmButtonColor: '#e11d48', confirmButtonText: 'Ya, Hapus'
    }).then((result) => {
        if (result.isConfirmed) {
            const fd = new FormData(); fd.append('id', id);
            fetch('/admin/delete_branch', { method: 'POST', body: fd })
                .then(r => r.json())
                .then(d => {
                    if (d.status === 'success') Swal.fire('Terhapus!', d.pesan, 'success').then(() => location.reload());
                    else Swal.fire('Gagal', d.pesan, 'error');
                });
        }
    });
}

function getLocationForBranch(btnElement) {
    if (navigator.geolocation) {
        const originalText = btnElement.innerHTML;
        btnElement.innerHTML = `<span class="animate-pulse">Mencari lokasi & alamat...</span>`;

        navigator.geolocation.getCurrentPosition(
            async (position) => {
                const lat = position.coords.latitude;
                const lon = position.coords.longitude;

                document.getElementById('newBranchLat').value = lat;
                document.getElementById('newBranchLong').value = lon;

                const addressDiv = document.getElementById('addressPreview');
                const addressText = document.getElementById('addressText');
                addressDiv.classList.remove('hidden');
                addressText.innerHTML = `<span class="animate-pulse text-blue-500">Menerjemahkan koordinat ke nama jalan...</span>`;

                try {
                    const response = await fetch(`https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lon}`);
                    const data = await response.json();
                    if (data && data.display_name) {
                        addressText.innerHTML = `<strong>Lokasi Terdeteksi:</strong><br>${data.display_name}`;
                    } else {
                        addressText.innerHTML = "Alamat spesifik tidak ditemukan, namun titik koordinat berhasil diamankan.";
                    }
                } catch (err) {
                    addressText.innerHTML = "Gagal memuat nama jalan karena masalah jaringan, namun titik koordinat berhasil diamankan.";
                }

                btnElement.innerHTML = originalText;
                Swal.fire({ toast: true, position: 'top-end', showConfirmButton: false, timer: 3000, icon: 'success', title: 'Lokasi & Alamat ditemukan!' });
            },
            () => {
                btnElement.innerHTML = originalText;
                Swal.fire('Gagal Membaca GPS', 'Pastikan GPS menyala dan browser Anda diizinkan untuk mengakses lokasi.', 'error');
            },
            { enableHighAccuracy: true }
        );
    } else {
        Swal.fire('Error', 'Browser tidak mendukung fitur Geolocation.', 'error');
    }
}

// --- MASTER TEMPLATE JADWAL KERJA ---
const WS_DAYS = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"];
let workSchedulesCache = [];

function switchWsTab(tab) {
    const panelList = document.getElementById('wsTabPanelList');
    const panelForm = document.getElementById('formWorkSchedule');
    const footerForm = document.getElementById('wsFormFooter');
    const scrollBody = document.getElementById('wsScrollBody');
    const btnList = document.getElementById('wsTabBtnList');
    const btnForm = document.getElementById('wsTabBtnForm');
    if (!panelList || !panelForm) return;

    const activeCls = "py-2 rounded-lg text-xs font-bold transition-all bg-white text-blue-600 shadow-sm";
    const inactiveCls = "py-2 rounded-lg text-xs font-bold transition-all text-slate-500 hover:text-slate-700";

    if (tab === 'form') {
        panelList.classList.add('hidden');
        panelForm.classList.remove('hidden');
        if (footerForm) footerForm.classList.remove('hidden');
        btnForm.className = activeCls;
        btnList.className = inactiveCls;
    } else {
        panelForm.classList.add('hidden');
        if (footerForm) footerForm.classList.add('hidden');
        panelList.classList.remove('hidden');
        btnList.className = activeCls;
        btnForm.className = inactiveCls;
    }

    if (scrollBody) scrollBody.scrollTop = 0;
}

function renderWsDaysGrid(configObj = null) {
    const grid = document.getElementById('ws_days_grid');
    if (!grid) return;
    const isDinamis = document.getElementById('ws_type')?.value === 'dinamis';

    grid.innerHTML = WS_DAYS.map((hari, idx) => {
        const d = configObj && configObj[idx] ? configObj[idx] : {
            active: idx < 5,
            start: "08:00",
            end: "17:00"
        };
        const isActive = Boolean(d.active);
        const showTimes = isActive && !isDinamis;

        return `
        <div id="ws_day_card_${idx}" class="rounded-2xl p-3 border transition-all ${isActive ? 'bg-white border-blue-200 shadow-sm' : 'bg-slate-50 border-slate-200'}">
            <div onclick="klikToggleWsDay(${idx})" class="flex items-center justify-between cursor-pointer">
                <div class="flex items-center gap-2">
                    <span id="ws_day_label_${idx}" class="text-xs font-bold ${isActive ? 'text-slate-800' : 'text-slate-400'}">${hari}</span>
                    <span id="ws_day_badge_${idx}" class="text-[9px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full border ${isActive ? (isDinamis ? 'bg-sky-50 text-sky-600 border-sky-100' : 'bg-blue-50 text-blue-600 border-blue-100') : 'bg-slate-100 text-slate-400 border-slate-200'}">
                        ${isActive ? (isDinamis ? 'Bebas Jam' : 'Aktif') : 'Libur'}
                    </span>
                </div>

                <div class="flex items-center shrink-0">
                    <input type="checkbox" id="ws_day_active_${idx}" ${isActive ? 'checked' : ''} class="hidden">
                    <div id="ws_day_switch_${idx}" class="w-10 h-6 rounded-full p-1 cursor-pointer relative flex items-center transition-all duration-300 shrink-0 ${isActive ? 'bg-blue-600' : 'bg-slate-200'}">
                        <div id="ws_day_dot_${idx}" class="w-4 h-4 bg-white rounded-full shadow-md transition-all duration-300" style="transform: translateX(${isActive ? '16px' : '0px'});"></div>
                    </div>
                </div>
            </div>

            <div id="ws_day_times_${idx}" class="grid grid-cols-2 gap-2 pt-2.5 mt-2.5 border-t border-slate-100 ${showTimes ? '' : 'hidden'}">
                <div>
                    <label class="text-[9px] font-bold text-slate-400 uppercase tracking-wider block mb-1 ml-0.5">Jam Masuk</label>
                    <input type="time" id="ws_day_start_${idx}" value="${d.start || '08:00'}"
                        class="w-full bg-slate-50 border border-slate-200 rounded-xl px-2 py-1.5 text-xs font-bold text-slate-800 text-center focus:bg-white focus:ring-2 focus:ring-blue-500 outline-none">
                </div>
                <div>
                    <label class="text-[9px] font-bold text-slate-400 uppercase tracking-wider block mb-1 ml-0.5">Jam Pulang</label>
                    <input type="time" id="ws_day_end_${idx}" value="${d.end || '17:00'}"
                        class="w-full bg-slate-50 border border-slate-200 rounded-xl px-2 py-1.5 text-xs font-bold text-slate-800 text-center focus:bg-white focus:ring-2 focus:ring-blue-500 outline-none">
                </div>
            </div>
        </div>`;
    }).join('');
}

function klikToggleWsDay(idx) {
    const cb = document.getElementById(`ws_day_active_${idx}`);
    if (!cb) return;
    cb.checked = !cb.checked;
    updateWsDayUI(idx);
    recalcWsMonthlyDays();
}

function updateWsDayUI(idx) {
    const cb = document.getElementById(`ws_day_active_${idx}`);
    if (!cb) return;
    const isActive = cb.checked;
    const isDinamis = document.getElementById('ws_type')?.value === 'dinamis';

    const card = document.getElementById(`ws_day_card_${idx}`);
    const sw = document.getElementById(`ws_day_switch_${idx}`);
    const dot = document.getElementById(`ws_day_dot_${idx}`);
    const lbl = document.getElementById(`ws_day_label_${idx}`);
    const badge = document.getElementById(`ws_day_badge_${idx}`);
    const times = document.getElementById(`ws_day_times_${idx}`);

    if (card) card.className = `rounded-2xl p-3 border transition-all ${isActive ? 'bg-white border-blue-200 shadow-sm' : 'bg-slate-50 border-slate-200'}`;
    if (sw) sw.className = `w-10 h-6 rounded-full p-1 cursor-pointer relative flex items-center transition-all duration-300 shrink-0 ${isActive ? 'bg-blue-600' : 'bg-slate-200'}`;
    if (dot) dot.style.transform = `translateX(${isActive ? '16px' : '0px'})`;
    if (lbl) lbl.className = `text-xs font-bold ${isActive ? 'text-slate-800' : 'text-slate-400'}`;
    if (badge) {
        badge.className = `text-[9px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full border ${isActive ? (isDinamis ? 'bg-sky-50 text-sky-600 border-sky-100' : 'bg-blue-50 text-blue-600 border-blue-100') : 'bg-slate-100 text-slate-400 border-slate-200'}`;
        badge.innerText = isActive ? (isDinamis ? 'Bebas Jam' : 'Aktif') : 'Libur';
    }
    if (times) times.classList.toggle('hidden', !(isActive && !isDinamis));
}

function toggleWsTypeUI() {
    const isDinamis = document.getElementById('ws_type')?.value === 'dinamis';
    const btnCopy = document.getElementById('btnCopySenin');
    if (btnCopy) btnCopy.classList.toggle('hidden', isDinamis);

    for (let i = 0; i < 7; i++) {
        updateWsDayUI(i);
    }
}

function copySeninKeAktif() {
    const sStart = document.getElementById('ws_day_start_0')?.value || "08:00";
    const sEnd = document.getElementById('ws_day_end_0')?.value || "17:00";
    for (let i = 1; i < 7; i++) {
        if (document.getElementById(`ws_day_active_${i}`)?.checked) {
            document.getElementById(`ws_day_start_${i}`).value = sStart;
            document.getElementById(`ws_day_end_${i}`).value = sEnd;
        }
    }
    Swal.fire({ toast: true, position: 'top-end', icon: 'success', title: 'Jam Senin disalin ke hari aktif', timer: 1500, showConfirmButton: false });
}

function recalcWsMonthlyDays() {
    let count = 0;
    for (let i = 0; i < 7; i++) {
        if (document.getElementById(`ws_day_active_${i}`)?.checked) count++;
    }
    const mInput = document.getElementById('ws_monthly_days');
    if (mInput) mInput.value = count >= 7 ? 30 : (count === 6 ? 25 : 22);
}

function refreshScheduleDropdowns(list) {
    ['add_work_days', 'edit_work_days'].forEach(selectId => {
        const sel = document.getElementById(selectId);
        if (!sel) return;
        const currentVal = sel.value;
        const currentSchedId = sel.options[sel.selectedIndex]?.dataset?.scheduleId || "";

        let customGroup = sel.querySelector('optgroup[data-custom-schedules="1"]');
        if (!list || list.length === 0) {
            if (customGroup) customGroup.remove();
            return;
        }

        if (!customGroup) {
            customGroup = document.createElement('optgroup');
            customGroup.label = "Template Jadwal Custom";
            customGroup.dataset.customSchedules = "1";
            sel.appendChild(customGroup);
        }

        customGroup.innerHTML = list.map(ws => {
            const safeName = String(ws.name).replace(/"/g, '"');
            const safeSummary = String(ws.summary || '').replace(/"/g, '"');
            return `<option value="${safeName}" data-schedule-id="${ws.id}" data-schedule-type="${ws.schedule_type}" data-summary="${safeSummary}">★ ${safeName}</option>`;
        }).join('');

        if (currentSchedId) {
            const match = Array.from(sel.options).find(o => o.dataset.scheduleId == currentSchedId);
            if (match) match.selected = true;
        } else {
            sel.value = currentVal;
        }
    });
}

function bukaModalWorkSchedules() {
    document.getElementById('modalWorkSchedules').classList.remove('hidden');
    resetWorkScheduleForm();
    switchWsTab('list');
    loadWorkSchedules();
}

function loadWorkSchedules() {
    const container = document.getElementById('workScheduleListContainer');
    if (!container) return;
    fetch('/admin/get_work_schedules')
        .then(r => r.json())
        .then(res => {
            if (res.status !== 'success') return;
            workSchedulesCache = res.data || [];
            refreshScheduleDropdowns(workSchedulesCache);

            if (workSchedulesCache.length === 0) {
                container.innerHTML = `
                    <div class="text-center py-10 px-4 bg-white rounded-2xl border border-dashed border-slate-200">
                        <div class="h-10 w-10 rounded-full bg-blue-50 text-blue-500 flex items-center justify-center mx-auto mb-2 text-lg">🕒</div>
                        <p class="text-xs font-bold text-slate-700">Belum Ada Template Custom</p>
                        <p class="text-[10px] text-slate-400 mt-1 mb-3">Buat skema jam berbeda per hari, shift malam, atau dinamis.</p>
                        <button type="button" onclick="switchWsTab('form')" class="px-4 py-2 bg-blue-600 text-white rounded-xl text-xs font-bold shadow-sm hover:bg-blue-700 transition-colors">
                            + Buat Template Pertama
                        </button>
                    </div>`;
                return;
            }

            const badgeStyle = {
                fixed: 'bg-blue-50 text-blue-600 border-blue-100',
                overnight: 'bg-purple-50 text-purple-600 border-purple-100',
                dinamis: 'bg-sky-50 text-sky-600 border-sky-100'
            };
            const badgeLabel = { fixed: 'Reguler', overnight: 'Lintas Hari', dinamis: 'Dinamis' };

            container.innerHTML = workSchedulesCache.map(ws => `
                <div class="bg-white p-3.5 rounded-2xl border border-slate-100 shadow-sm space-y-2">
                    <div class="flex items-start justify-between gap-2">
                        <div class="min-w-0">
                            <h5 class="font-bold text-slate-800 text-xs truncate">${ws.name}</h5>
                            <span class="inline-flex items-center mt-1 px-2 py-0.5 rounded-full border text-[9px] font-bold ${badgeStyle[ws.schedule_type] || badgeStyle.fixed}">
                                ${badgeLabel[ws.schedule_type] || 'Reguler'} • ${ws.monthly_work_days || 22} hr/bln
                            </span>
                        </div>
                        <div class="flex items-center gap-1.5 shrink-0">
                            <button type="button" onclick="editWorkSchedule(${ws.id})"
                                class="px-2.5 py-1.5 rounded-xl bg-blue-50 text-blue-600 hover:bg-blue-100 text-[10px] font-bold transition-colors">
                                Edit
                            </button>
                            <button type="button" onclick="hapusWorkSchedule(${ws.id}, '${ws.name.replace(/'/g, "\\'")}')"
                                class="p-1.5 rounded-xl bg-slate-50 text-slate-400 hover:bg-red-50 hover:text-red-500 transition-colors">
                                <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"></path></svg>
                            </button>
                        </div>
                    </div>
                    <p class="text-[10px] text-slate-500 bg-slate-50 px-2.5 py-2 rounded-xl border border-slate-100 leading-relaxed">
                        ${ws.summary}
                    </p>
                </div>
            `).join('');
        });
}

function editWorkSchedule(id) {
    const ws = workSchedulesCache.find(x => x.id === id);
    if (!ws) return;
    document.getElementById('ws_id').value = ws.id;
    document.getElementById('ws_name').value = ws.name;
    document.getElementById('ws_type').value = ws.schedule_type || 'fixed';
    document.getElementById('ws_monthly_days').value = ws.monthly_work_days || 22;
    document.getElementById('wsFormTitle').innerText = `Edit: ${ws.name}`;
    document.getElementById('wsTabBtnForm').innerText = "Edit Template";
    document.getElementById('btnResetWsForm').classList.remove('hidden');
    renderWsDaysGrid(JSON.parse(ws.daily_config || '{}'));
    toggleWsTypeUI();
    switchWsTab('form');
}

function resetWorkScheduleForm() {
    document.getElementById('ws_id').value = '';
    document.getElementById('ws_name').value = '';
    document.getElementById('ws_type').value = 'fixed';
    document.getElementById('ws_monthly_days').value = 22;
    document.getElementById('wsFormTitle').innerText = 'Template Jadwal Baru';
    document.getElementById('wsTabBtnForm').innerText = "+ Buat Template";
    document.getElementById('btnResetWsForm').classList.add('hidden');
    renderWsDaysGrid(null);
    toggleWsTypeUI();
}

function batalEditWorkSchedule() {
    resetWorkScheduleForm();
    switchWsTab('list');
}

function submitWorkSchedule(e) {
    e.preventDefault();
    const cfg = {};
    for (let i = 0; i < 7; i++) {
        cfg[String(i)] = {
            active: document.getElementById(`ws_day_active_${i}`).checked,
            start: document.getElementById(`ws_day_start_${i}`).value || "08:00",
            end: document.getElementById(`ws_day_end_${i}`).value || "17:00"
        };
    }
    const fd = new FormData();
    fd.append('schedule_id', document.getElementById('ws_id').value);
    fd.append('name', document.getElementById('ws_name').value);
    fd.append('schedule_type', document.getElementById('ws_type').value);
    fd.append('monthly_work_days', document.getElementById('ws_monthly_days').value);
    fd.append('daily_config', JSON.stringify(cfg));

    fetch('/admin/save_work_schedule', { method: 'POST', body: fd })
        .then(r => r.json())
        .then(d => {
            if (d.status === 'success') {
                Swal.fire({ toast: true, position: 'top-end', icon: 'success', title: d.pesan, timer: 2000, showConfirmButton: false });
                resetWorkScheduleForm();
                switchWsTab('list');
                loadWorkSchedules();
            } else {
                Swal.fire('Gagal', d.pesan, 'error');
            }
        });
}

function hapusWorkSchedule(id, name) {
    Swal.fire({
        title: 'Hapus Template Jadwal?',
        text: `Template "${name}" akan dihapus permanen.`,
        icon: 'warning',
        showCancelButton: true,
        confirmButtonColor: '#e11d48',
        confirmButtonText: 'Ya, Hapus',
        cancelButtonText: 'Batal'
    }).then(res => {
        if (res.isConfirmed) {
            const fd = new FormData();
            fd.append('id', id);
            fetch('/admin/delete_work_schedule', { method: 'POST', body: fd })
                .then(r => r.json())
                .then(d => {
                    if (d.status === 'success') {
                        loadWorkSchedules();
                        Swal.fire({ toast: true, position: 'top-end', icon: 'success', title: d.pesan, timer: 1500, showConfirmButton: false });
                    } else {
                        Swal.fire('Gagal', d.pesan, 'error');
                    }
                });
        }
    });
}

// --- MANAJEMEN TIPE IZIN (DYNAMIC LEAVE) ---
function bukaModalLeaveTypes() {
    document.getElementById('modalLeaveTypes').classList.remove('hidden');
    loadLeaveTypes();
}

function loadLeaveTypes() {
    const container = document.getElementById('leaveTypeListContainer');
    container.innerHTML = '<div class="text-center py-4"><span class="animate-pulse text-xs text-slate-400">Mengambil data...</span></div>';

    fetch('/admin/get_leave_types')
        .then(r => r.json())
        .then(data => {
            if (data.status === 'success') {
                renderLeaveTypes(data.data);
            } else {
                container.innerHTML = `<p class="text-red-500 text-xs text-center">${data.pesan}</p>`;
            }
        });
}

function renderLeaveTypes(list) {
    const container = document.getElementById('leaveTypeListContainer');

    if (!list || list.length === 0) {
        container.innerHTML = `<div class="text-center py-8 text-slate-400"><p class="text-xs">Belum ada tipe izin.</p></div>`;
        return;
    }

    let html = '';
    list.forEach(item => {
        let badges = '';
        if (item.requires_file) badges += `<span class="px-1.5 py-0.5 rounded bg-slate-200 text-slate-600 text-[9px] font-bold">📷 File</span>`;
        if (item.deducts_quota) badges += `<span class="px-1.5 py-0.5 rounded bg-blue-100 text-blue-600 text-[9px] font-bold">📉 Cuti</span>`;
        if (item.deducts_salary) badges += `<span class="px-1.5 py-0.5 rounded bg-orange-100 text-orange-600 text-[9px] font-bold">💰 Gaji</span>`;

        const colorMap = { 'blue': 'bg-blue-500', 'rose': 'bg-rose-500', 'amber': 'bg-amber-500', 'emerald': 'bg-emerald-500', 'purple': 'bg-purple-500' };
        const bgClass = colorMap[item.color] || 'bg-slate-500';

        html += `
        <div class="bg-white p-3 rounded-xl border border-slate-200 shadow-sm flex items-center justify-between group">
            <div class="flex items-center gap-3">
                <div class="w-2 h-8 rounded-full ${bgClass}"></div>
                <div>
                    <h5 class="font-bold text-slate-800 text-sm">${item.name}</h5>
                    <div class="flex gap-1 mt-1">
                        ${badges || '<span class="text-[9px] text-slate-300 italic">Tidak ada aturan khusus</span>'}
                    </div>
                </div>
            </div>
            <button onclick="hapusLeaveType(${item.id}, '${item.name}')" class="h-8 w-8 rounded-lg bg-slate-50 text-slate-300 hover:bg-red-50 hover:text-red-500 flex items-center justify-center transition-colors">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"></path></svg>
            </button>
        </div>`;
    });
    container.innerHTML = html;
}

function submitLeaveType(e) {
    e.preventDefault();
    const name = document.getElementById('newLeaveName').value;
    if (!name) return;

    const fd = new FormData();
    fd.append('name', name);
    fd.append('requires_file', document.getElementById('checkFile').checked ? 1 : 0);
    fd.append('deducts_quota', document.getElementById('checkQuota').checked ? 1 : 0);
    fd.append('deducts_salary', document.getElementById('checkSalary').checked ? 1 : 0);
    fd.append('color', document.getElementById('selectColor').value);

    const btn = e.target.querySelector('button');
    const oldText = btn.innerText;
    btn.innerText = 'Menyimpan...';
    btn.disabled = true;

    fetch('/admin/add_leave_type', { method: 'POST', body: fd })
        .then(r => r.json())
        .then(d => {
            btn.innerText = oldText;
            btn.disabled = false;

            if (d.status === 'success') {
                document.getElementById('newLeaveName').value = '';
                document.getElementById('checkFile').checked = false;
                document.getElementById('checkQuota').checked = false;
                document.getElementById('checkSalary').checked = false;

                loadLeaveTypes();
                Swal.fire({ toast: true, position: 'top-end', icon: 'success', title: 'Berhasil disimpan', timer: 2000, showConfirmButton: false });
            } else {
                Swal.fire('Gagal', d.pesan, 'error');
            }
        });
}

function hapusLeaveType(id, name) {
    Swal.fire({
        title: 'Hapus Tipe Izin?',
        text: `Anda akan menghapus kategori "${name}".`,
        icon: 'warning',
        showCancelButton: true,
        confirmButtonColor: '#d33',
        cancelButtonColor: '#94a3b8',
        confirmButtonText: 'Ya, Hapus'
    }).then((result) => {
        if (result.isConfirmed) {
            const fd = new FormData();
            fd.append('id', id);

            fetch('/admin/delete_leave_type', { method: 'POST', body: fd })
                .then(r => r.json())
                .then(d => {
                    if (d.status === 'success') {
                        loadLeaveTypes();
                        Swal.fire({ toast: true, position: 'top-end', icon: 'success', title: 'Terhapus', timer: 1500, showConfirmButton: false });
                    } else {
                        Swal.fire('Gagal', d.pesan, 'error');
                    }
                });
        }
    });
}

// --- PENGATURAN KUOTA KOREKSI ---
function bukaModalSettingKoreksi() {
    document.getElementById('modalSettingKoreksi').classList.remove('hidden');
    fetch('/admin/get_quota_settings')
        .then(res => res.json())
        .then(data => {
            if (data.status === 'success') {
                document.getElementById('inputDefaultQuota').value = data.default_quota;
                document.getElementById('checkAutoReset').checked = data.auto_reset === 1;
            }
        });
}

function simpanSettingKoreksi() {
    const defaultQuota = document.getElementById('inputDefaultQuota').value;
    const autoReset = document.getElementById('checkAutoReset').checked ? 1 : 0;

    const fd = new FormData();
    fd.append('default_quota', defaultQuota);
    fd.append('auto_reset', autoReset);

    fetch('/admin/save_quota_settings', { method: 'POST', body: fd })
        .then(res => res.json())
        .then(data => {
            if (data.status === 'success') Swal.fire('Berhasil', data.pesan, 'success').then(() => location.reload());
            else Swal.fire('Gagal', data.pesan, 'error');
        });
}

// --- PENGATURAN EMAIL NOTIFIKASI ---
function bukaModalEmail() {
    document.getElementById('modalEmail').classList.remove('hidden');
    fetch('/admin/get_email_settings')
        .then(res => res.json())
        .then(data => {
            if (data.status === 'success') {
                document.getElementById('inputEmails').value = data.emails || '';
            }
        });
}

function simpanEmail() {
    const emails = document.getElementById('inputEmails').value;
    const fd = new FormData();
    fd.append('emails', emails);

    Swal.fire({ title: 'Menyimpan...', didOpen: () => Swal.showLoading() });

    fetch('/admin/save_email_settings', { method: 'POST', body: fd })
        .then(res => res.json())
        .then(data => {
            if (data.status === 'success') {
                Swal.fire('Berhasil', data.pesan, 'success');
                document.getElementById('modalEmail').classList.add('hidden');
            } else {
                Swal.fire('Gagal', data.pesan, 'error');
            }
        })
        .catch(() => Swal.fire('Error', 'Terjadi kesalahan koneksi', 'error'));
}

// --- AUTO BACKUP DATABASE ---
function bukaModalBackupEmail() {
    document.getElementById('modalBackupEmail').classList.remove('hidden');
    fetch('/admin/get_backup_settings')
        .then(res => res.json())
        .then(data => {
            if (data.status === 'success') {
                document.getElementById('backupEmailTarget').value = data.email || '';
                document.getElementById('backupInterval').value = data.interval || '1';
                document.getElementById('backupTime').value = data.time || '00:00';
                document.getElementById('backupNote').value = data.note || '';
            }
        });
}

function simpanBackupEmail() {
    const email = document.getElementById('backupEmailTarget').value;
    const interval = document.getElementById('backupInterval').value;
    const time = document.getElementById('backupTime').value;
    const note = document.getElementById('backupNote').value;

    const fd = new FormData();
    fd.append('email', email);
    fd.append('interval', interval);
    fd.append('time', time);
    fd.append('note', note);

    Swal.fire({ title: 'Menyimpan...', didOpen: () => Swal.showLoading() });

    fetch('/admin/save_backup_settings', { method: 'POST', body: fd })
        .then(res => res.json())
        .then(data => {
            if (data.status === 'success') {
                Swal.fire('Berhasil', data.pesan, 'success');
                document.getElementById('modalBackupEmail').classList.add('hidden');
            } else {
                Swal.fire('Gagal', data.pesan, 'error');
            }
        });
}

function kirimBackupSekarang() {
    const emailTarget = document.getElementById('backupEmailTarget').value;
    if (!emailTarget) {
        Swal.fire('Email Kosong', 'Silakan isi alamat email dan Simpan Pengaturan terlebih dahulu.', 'warning');
        return;
    }

    Swal.fire({
        title: 'Kirim Backup Manual?',
        text: `File absen.db akan dikirim sekarang juga ke email ${emailTarget}.`,
        icon: 'question',
        showCancelButton: true,
        confirmButtonText: 'Ya, Kirim',
        cancelButtonText: 'Batal',
        confirmButtonColor: '#2563eb',
        reverseButtons: true
    }).then((result) => {
        if (result.isConfirmed) {
            Swal.fire({ title: 'Memproses...', didOpen: () => Swal.showLoading() });
            fetch('/admin/trigger_backup', { method: 'POST' })
                .then(res => res.json())
                .then(data => {
                    if (data.status === 'success') Swal.fire('Berhasil Terkirim!', data.pesan, 'success');
                    else Swal.fire('Gagal', data.pesan, 'error');
                })
                .catch(() => Swal.fire('Error', 'Terjadi kesalahan koneksi.', 'error'));
        }
    });
}

// --- PAPAN PENGUMUMAN & ULTAH OTOMATIS ---
function loadRiwayatPengumuman() {
    const container = document.getElementById('containerRiwayatPengumuman');
    container.innerHTML = '<p class="text-xs text-slate-400 italic text-center py-4">Memuat data...</p>';

    fetch('/admin/api/pengumuman')
        .then(r => r.json())
        .then(res => {
            if (res.status === 'success') {
                if (res.data.length === 0) {
                    container.innerHTML = '<p class="text-xs text-slate-400 italic text-center py-4">Belum ada pengumuman yang disiarkan.</p>';
                    return;
                }
                container.innerHTML = res.data.map(p => `
                    <div class="bg-slate-50 border border-slate-150 p-3 rounded-2xl flex items-start gap-2.5 justify-between">
                        <div class="min-w-0 flex-1">
                            <p class="text-xs font-bold text-slate-800 truncate">${p.judul}</p>
                            <p class="text-[10px] text-slate-500 mt-0.5 font-medium line-clamp-2">${p.konten}</p>
                            <span class="text-[8px] text-slate-400 block mt-1">${p.created_at}</span>
                        </div>
                        <button onclick="hapusPengumuman(${p.id})" class="text-rose-500 hover:bg-rose-50 p-1.5 rounded-lg transition-colors shrink-0 text-xs font-bold">🗑️</button>
                    </div>
                `).join('');
            }
        });
}

function kirimPengumuman() {
    const judul = document.getElementById('pJudul').value.trim();
    const konten = document.getElementById('pKonten').value.trim();
    const expiredAt = document.getElementById('pExpiredAt').value;

    if (!judul || !konten || !expiredAt) {
        Swal.fire('Gagal', 'Judul, Isi, dan Tanggal kedaluwarsa wajib diisi!', 'warning');
        return;
    }

    Swal.fire({ title: 'Menyiarkan...', didOpen: () => Swal.showLoading() });
    const fd = new FormData();
    fd.append('judul', judul);
    fd.append('konten', konten);
    fd.append('expired_at', expiredAt + " 23:59:59");

    fetch('/admin/api/pengumuman', { method: 'POST', body: fd })
        .then(r => r.json())
        .then(d => {
            if (d.status === 'success') {
                Swal.fire('Berhasil!', d.pesan, 'success');
                document.getElementById('pJudul').value = '';
                document.getElementById('pKonten').value = '';
                loadRiwayatPengumuman();
            } else {
                Swal.fire('Gagal', d.pesan, 'error');
            }
        });
}

function hapusPengumuman(id) {
    Swal.fire({
        title: 'Hapus Pengumuman?',
        text: "Pengumuman akan hilang dari dashboard semua karyawan.",
        icon: 'warning',
        showCancelButton: true,
        confirmButtonText: 'Ya, Hapus'
    }).then((result) => {
        if (result.isConfirmed) {
            const fd = new FormData();
            fd.append('id', id);
            fetch('/admin/api/pengumuman/delete', { method: 'POST', body: fd })
                .then(r => r.json())
                .then(d => {
                    if (d.status === 'success') {
                        Swal.fire('Terhapus!', d.pesan, 'success');
                        loadRiwayatPengumuman();
                    }
                });
        }
    });
}

function bukaModalPengumuman() {
    document.getElementById('modalPengumuman').classList.remove('hidden');
    loadRiwayatPengumuman();

    const esok = new Date();
    esok.setDate(esok.getDate() + 1);
    document.getElementById('pExpiredAt').value = esok.toISOString().split('T')[0];

    fetch('/admin/api/get_birthday_status')
        .then(r => r.json())
        .then(data => {
            if (data.status === 'success') {
                const isActive = (data.active === '1');
                document.getElementById('toggleUltah').checked = isActive;
                updateToggleUI(isActive);
            }
        });
}

function updateToggleUI(isActive) {
    const container = document.getElementById('switchUltahContainer');
    const dot = document.getElementById('switchUltahDot');
    if (!container || !dot) return;

    if (isActive) {
        container.style.backgroundColor = '#2563eb';
        dot.style.transform = 'translateX(16px)';
    } else {
        container.style.backgroundColor = '#e2e8f0';
        dot.style.transform = 'translateX(0px)';
    }
}

function klikToggleUltah() {
    const checkbox = document.getElementById('toggleUltah');
    if (!checkbox) return;

    checkbox.checked = !checkbox.checked;
    updateToggleUI(checkbox.checked);

    const status = checkbox.checked ? '1' : '0';
    const fd = new FormData();
    fd.append('status', status);

    fetch('/admin/api/toggle_birthday', { method: 'POST', body: fd })
        .then(r => r.json())
        .then(data => {
            if (data.status === 'success') {
                Swal.fire({ toast: true, position: 'top-end', icon: 'success', title: data.pesan, showConfirmButton: false, timer: 2500 });
            }
        });
}

// --- AUDIT LOG AKTIVITAS SISTEM ---
function bukaModalAuditLog() {
    document.getElementById('modalAuditLog').classList.remove('hidden');
    const container = document.getElementById('containerAuditLogs');
    container.innerHTML = '<p class="text-xs text-slate-400 italic text-center py-6 animate-pulse">Memuat log aktivitas...</p>';

    fetch('/admin/api/audit_logs')
        .then(r => r.json())
        .then(res => {
            if (res.status === 'success') {
                if (res.data.length === 0) {
                    container.innerHTML = '<p class="text-xs text-slate-400 italic text-center py-6">Belum ada catatan aktivitas.</p>';
                    return;
                }

                container.innerHTML = res.data.map(item => {
                    let badgeColor = "bg-slate-100 text-slate-600 border-slate-200";
                    if (item.module === "Absensi") badgeColor = "bg-amber-50 text-amber-600 border-amber-200";
                    else if (item.module === "Karyawan") badgeColor = "bg-blue-50 text-blue-600 border-blue-200";
                    else if (item.module === "Approval") badgeColor = "bg-emerald-50 text-emerald-600 border-emerald-200";

                    return `
                        <div class="bg-white p-3.5 rounded-2xl border border-slate-200/80 shadow-2xs space-y-2">
                            <div class="flex justify-between items-start gap-2">
                                <div>
                                    <span class="font-bold text-xs text-slate-800">${item.username}</span>
                                    <span class="text-[9px] text-slate-400 block">${item.created_at} • IP: ${item.ip_address}</span>
                                </div>
                                <span class="text-[9px] font-bold px-2 py-0.5 rounded-md border ${badgeColor}">
                                    ${item.module}
                                </span>
                            </div>
                            <div class="bg-slate-50 p-2.5 rounded-xl border border-slate-100">
                                <span class="text-[10px] font-extrabold text-slate-500 uppercase tracking-wider block mb-0.5">${item.action}</span>
                                <p class="text-xs text-slate-600 font-medium leading-relaxed">${item.details}</p>
                            </div>
                        </div>
                    `;
                }).join('');
            } else {
                container.innerHTML = `<p class="text-xs text-red-500 text-center py-6">${res.pesan}</p>`;
            }
        })
        .catch(() => {
            container.innerHTML = '<p class="text-xs text-red-500 text-center py-6">Gagal memuat log aktivitas.</p>';
        });
}

document.addEventListener("DOMContentLoaded", () => {
    fetch('/admin/api/get_birthday_status')
        .then(r => r.json())
        .then(data => {
            if (data.status === 'success' && data.active === '1') {
                const toggle = document.getElementById('toggleUltah');
                if (toggle) toggle.checked = true;
            }
        });
});

// --- PEMBERSIHAN HISTORY ABSENSI ---
function bukaModalCleanup() {
    document.getElementById('modalCleanupHistory').classList.remove('hidden');
    switchCleanupTab('manual');
    loadAutoCleanupSettings();
    const startEl = document.getElementById('cleanupStart');
    const endEl = document.getElementById('cleanupEnd');

    if (startEl && !startEl.value) {
        const now = new Date();
        startEl.value = `${now.getFullYear()}-01-01`;
    }
    if (endEl && !endEl.value) {
        const prevMonth = new Date();
        prevMonth.setMonth(prevMonth.getMonth() - 1);
        endEl.value = prevMonth.toISOString().split('T')[0];
    }
    cekPreviewCleanup();
}

function cekPreviewCleanup() {
    const start = document.getElementById('cleanupStart')?.value;
    const end = document.getElementById('cleanupEnd')?.value;
    const box = document.getElementById('cleanupPreviewBox');
    if (!start || !end || !box) return;

    box.innerHTML = '<span class="animate-pulse text-slate-400">Menghitung data...</span>';

    fetch(`/admin/api/cleanup_preview?start_date=${start}&end_date=${end}`)
        .then(r => r.json())
        .then(res => {
            if (res.status !== 'success') {
                box.innerHTML = `<span class="text-rose-600 font-bold">${res.pesan}</span>`;
                return;
            }
            const d = res.data;
            box.innerHTML = `
                <div class="flex items-center justify-between mb-2">
                    <span class="text-[10px] font-bold uppercase text-slate-400">Data Ditemukan</span>
                    <span class="text-[10px] font-mono font-bold text-slate-500">${start} s/d ${end}</span>
                </div>
                <div class="grid grid-cols-2 gap-2 text-[11px]">
                    <div class="bg-rose-50 px-3 py-2 rounded-xl border border-rose-100 flex items-center justify-between">
                        <span class="text-slate-600 font-medium">Log Absen</span>
                        <b class="text-rose-600 font-mono">${d.absensi}</b>
                    </div>
                    <div class="bg-rose-50 px-3 py-2 rounded-xl border border-rose-100 flex items-center justify-between">
                        <span class="text-slate-600 font-medium">Foto Absen</span>
                        <b class="text-rose-600 font-mono">${d.foto_absen}</b>
                    </div>
                    <div class="bg-slate-50 px-3 py-2 rounded-xl border border-slate-100 flex items-center justify-between">
                        <span class="text-slate-500 font-medium">Koreksi/Drt</span>
                        <b class="text-slate-700 font-mono">${d.koreksi + d.darurat}</b>
                    </div>
                    <div class="bg-slate-50 px-3 py-2 rounded-xl border border-slate-100 flex items-center justify-between">
                        <span class="text-slate-500 font-medium">Izin/Cuti</span>
                        <b class="text-slate-700 font-mono">${d.izin}</b>
                    </div>
                </div>
            `;
        })
        .catch(() => {
            box.innerHTML = '<span class="text-rose-500">Gagal mengecek data.</span>';
        });
}

function eksekusiCleanupHistory() {
    const start = document.getElementById('cleanupStart')?.value;
    const end = document.getElementById('cleanupEnd')?.value;

    if (!start || !end) {
        Swal.fire('Peringatan', 'Pilih rentang tanggal terlebih dahulu.', 'warning');
        return;
    }

    Swal.fire({
        title: 'Konfirmasi Hapus Permanen',
        html: `Data absensi dari <b>${start}</b> s/d <b>${end}</b> akan dihapus permanen.<br><br>Ketik <b>HAPUS</b> untuk melanjutkan:`,
        icon: 'warning',
        input: 'text',
        inputPlaceholder: 'Ketik HAPUS',
        showCancelButton: true,
        confirmButtonColor: '#e11d48',
        cancelButtonColor: '#94a3b8',
        confirmButtonText: 'Ya, Bersihkan!',
        cancelButtonText: 'Batal',
        preConfirm: (val) => {
            if (val !== 'HAPUS') {
                Swal.showValidationMessage('Harus mengetik kata HAPUS (huruf besar semua)');
                return false;
            }
            return true;
        }
    }).then((result) => {
        if (!result.isConfirmed) return;

        Swal.fire({ title: 'Membersihkan data...', allowOutsideClick: false, didOpen: () => Swal.showLoading() });

        const fd = new FormData();
        fd.append('start_date', start);
        fd.append('end_date', end);
        fd.append('delete_photos', document.getElementById('cleanupDelPhotos').checked ? 1 : 0);
        fd.append('delete_koreksi_darurat', document.getElementById('cleanupDelKoreksi').checked ? 1 : 0);
        fd.append('delete_izin', document.getElementById('cleanupDelIzin').checked ? 1 : 0);

        fetch('/admin/api/cleanup_history', { method: 'POST', body: fd })
            .then(r => r.json())
            .then(d => {
                if (d.status === 'success') {
                    document.getElementById('modalCleanupHistory').classList.add('hidden');
                    Swal.fire('Berhasil!', d.pesan, 'success').then(() => location.reload());
                } else {
                    Swal.fire('Gagal', d.pesan, 'error');
                }
            })
            .catch(() => Swal.fire('Error', 'Terjadi kesalahan koneksi server.', 'error'));
    });
}

// --- MANAJEMEN CUTI BERSAMA ---
function bukaModalCutiBersama() {
    document.getElementById('modalCutiBersama').classList.remove('hidden');
    loadCutiBersama();
}

function toggleCutiYearGroup(year) {
    const listEl = document.getElementById(`cb-group-${year}`);
    const arrowEl = document.getElementById(`cb-arrow-${year}`);
    if (!listEl) return;

    const isHidden = listEl.classList.toggle('hidden');
    if (arrowEl) {
        arrowEl.style.transform = isHidden ? 'rotate(0deg)' : 'rotate(180deg)';
    }
}

function loadCutiBersama() {
    const container = document.getElementById('cutiBersamaListContainer');
    if (!container) return;
    container.innerHTML = '<p class="text-xs text-slate-400 text-center py-6 animate-pulse">Memuat data...</p>';

    fetch('/admin/api/cuti_bersama')
        .then(r => r.json())
        .then(res => {
            if (res.status !== 'success') {
                container.innerHTML = `<p class="text-xs text-red-500 text-center py-6">${res.pesan}</p>`;
                return;
            }
            const list = res.data || [];
            if (list.length === 0) {
                container.innerHTML = '<p class="text-xs text-slate-400 italic text-center py-8">Belum ada jadwal cuti bersama.</p>';
                return;
            }

            // Grouping berdasarkan tahun (YYYY)
            const grouped = {};
            list.forEach(item => {
                const year = String(item.tanggal || '').slice(0, 4) || 'Lainnya';
                if (!grouped[year]) grouped[year] = [];
                grouped[year].push(item);
            });

            // Urutkan tahun dari terbaru ke terlama
            const years = Object.keys(grouped).sort((a, b) => b.localeCompare(a));
            const currentYear = String(new Date().getFullYear());

            container.innerHTML = years.map((year, idx) => {
                const items = grouped[year];
                // Buka otomatis jika tahun berjalan / tahun depan, atau grup paling atas
                const isOpen = (year >= currentYear) || (idx === 0);

                const itemsHtml = items.map(item => `
                    <div class="bg-white p-3 rounded-2xl border border-slate-100 shadow-sm flex items-center justify-between gap-2.5">
                        <div class="min-w-0 flex-1">
                            <span class="inline-block px-2 py-0.5 rounded-md bg-purple-50 text-purple-600 border border-purple-100 text-[10px] font-mono font-bold mb-1">
                                ${item.tanggal}
                            </span>
                            <p class="text-xs font-bold text-slate-700 leading-snug break-words">${item.keterangan}</p>
                        </div>
                        <button type="button" onclick="hapusCutiBersama(${item.id}, '${item.tanggal}')"
                            class="h-8 w-8 rounded-xl bg-slate-50 text-slate-400 hover:bg-red-50 hover:text-red-500 flex items-center justify-center transition-colors shrink-0">
                            <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"></path>
                            </svg>
                        </button>
                    </div>
                `).join('');

                return `
                    <div class="space-y-2">
                        <button type="button" onclick="toggleCutiYearGroup('${year}')"
                            class="w-full flex items-center justify-between px-3 py-2 rounded-xl bg-slate-100 border border-slate-200 hover:bg-white transition-colors">
                            <div class="flex items-center gap-2">
                                <span class="text-xs font-bold text-slate-700">Tahun ${year}</span>
                                <span class="px-2 py-0.5 rounded-full bg-white border border-slate-200 text-[10px] font-bold text-slate-500">
                                    ${items.length} hari
                                </span>
                            </div>
                            <svg id="cb-arrow-${year}" class="w-4 h-4 text-slate-400 transition-transform"
                                style="transform: rotate(${isOpen ? '180deg' : '0deg'});"
                                fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7"></path>
                            </svg>
                        </button>
                        <div id="cb-group-${year}" class="space-y-2 ${isOpen ? '' : 'hidden'}">
                            ${itemsHtml}
                        </div>
                    </div>
                `;
            }).join('');
        })
        .catch(() => {
            container.innerHTML = '<p class="text-xs text-red-500 text-center py-6">Gagal memuat data.</p>';
        });
}

function submitCutiBersama(e) {
    e.preventDefault();
    const tanggal = document.getElementById('cbTanggal').value;
    const keterangan = document.getElementById('cbKeterangan').value.trim();
    if (!tanggal || !keterangan) return;

    const fd = new FormData();
    fd.append('tanggal', tanggal);
    fd.append('keterangan', keterangan);

    fetch('/admin/api/cuti_bersama/add', { method: 'POST', body: fd })
        .then(r => r.json())
        .then(d => {
            if (d.status === 'success') {
                document.getElementById('cbTanggal').value = '';
                document.getElementById('cbKeterangan').value = '';
                loadCutiBersama();
                Swal.fire({ toast: true, position: 'top-end', icon: 'success', title: d.pesan, timer: 2000, showConfirmButton: false });
            } else {
                Swal.fire('Gagal', d.pesan, 'error');
            }
        })
        .catch(() => Swal.fire('Error', 'Gagal menghubungi server.', 'error'));
}

function hapusCutiBersama(id, tanggal) {
    Swal.fire({
        title: 'Hapus Cuti Bersama?',
        text: `Tanggal ${tanggal} akan dihapus dari daftar cuti bersama.`,
        icon: 'warning',
        showCancelButton: true,
        confirmButtonColor: '#e11d48',
        cancelButtonColor: '#94a3b8',
        confirmButtonText: 'Ya, Hapus',
        cancelButtonText: 'Batal'
    }).then((result) => {
        if (!result.isConfirmed) return;
        const fd = new FormData();
        fd.append('id', id);

        fetch('/admin/api/cuti_bersama/delete', { method: 'POST', body: fd })
            .then(r => r.json())
            .then(d => {
                if (d.status === 'success') {
                    loadCutiBersama();
                    Swal.fire({ toast: true, position: 'top-end', icon: 'success', title: d.pesan, timer: 1500, showConfirmButton: false });
                } else {
                    Swal.fire('Gagal', d.pesan, 'error');
                }
            });
    });
}

function switchCleanupTab(tab) {
    const isManual = tab === 'manual';
    document.getElementById('cleanupPanelManual')?.classList.toggle('hidden', !isManual);
    document.getElementById('cleanupPanelAuto')?.classList.toggle('hidden', isManual);
    document.getElementById('cleanupFooterManual')?.classList.toggle('hidden', !isManual);
    document.getElementById('cleanupFooterAuto')?.classList.toggle('hidden', isManual);

    const btnManual = document.getElementById('cleanupTabBtnManual');
    const btnAuto = document.getElementById('cleanupTabBtnAuto');
    const activeCls = "py-2 rounded-lg text-xs font-bold transition-all bg-white text-blue-600 shadow-sm";
    const idleCls = "py-2 rounded-lg text-xs font-bold transition-all text-slate-500 hover:text-slate-700";

    if (btnManual) btnManual.className = isManual ? activeCls : idleCls;
    if (btnAuto) btnAuto.className = isManual ? idleCls : activeCls;
}

function updateAutoCleanupToggleUI(isActive) {
    const container = document.getElementById('switchAutoCleanupContainer');
    const dot = document.getElementById('switchAutoCleanupDot');
    if (!container || !dot) return;
    container.style.backgroundColor = isActive ? '#2563eb' : '#e2e8f0';
    dot.style.transform = isActive ? 'translateX(16px)' : 'translateX(0px)';
}

function klikToggleAutoCleanup() {
    const cb = document.getElementById('autoCleanupActive');
    if (!cb) return;
    cb.checked = !cb.checked;
    updateAutoCleanupToggleUI(cb.checked);
}

function loadAutoCleanupSettings() {
    fetch('/admin/api/cleanup_auto_settings')
        .then(r => r.json())
        .then(d => {
            if (d.status !== 'success') return;
            const isActive = d.active === '1';
            const cb = document.getElementById('autoCleanupActive');
            if (cb) cb.checked = isActive;
            updateAutoCleanupToggleUI(isActive);

            const mEl = document.getElementById('autoCleanupMonths');
            if (mEl) mEl.value = String(d.months || 3);

            const pEl = document.getElementById('autoCleanupPhotos');
            if (pEl) pEl.checked = d.delete_photos === '1';

            const kEl = document.getElementById('autoCleanupKoreksi');
            if (kEl) kEl.checked = d.delete_koreksi === '1';

            const iEl = document.getElementById('autoCleanupIzin');
            if (iEl) iEl.checked = d.delete_izin === '1';

            const lEl = document.getElementById('autoCleanupLastRun');
            if (lEl) lEl.innerText = d.last_run || '-';
        });
}

function simpanAutoCleanupSettings() {
    const active = document.getElementById('autoCleanupActive')?.checked ? '1' : '0';
    const months = document.getElementById('autoCleanupMonths')?.value || '3';
    const photos = document.getElementById('autoCleanupPhotos')?.checked ? '1' : '0';
    const koreksi = document.getElementById('autoCleanupKoreksi')?.checked ? '1' : '0';
    const izin = document.getElementById('autoCleanupIzin')?.checked ? '1' : '0';

    const fd = new FormData();
    fd.append('active', active);
    fd.append('months', months);
    fd.append('delete_photos', photos);
    fd.append('delete_koreksi', koreksi);
    fd.append('delete_izin', izin);

    Swal.fire({ title: 'Menyimpan...', allowOutsideClick: false, didOpen: () => Swal.showLoading() });

    fetch('/admin/api/cleanup_auto_settings', { method: 'POST', body: fd })
        .then(r => r.json())
        .then(d => {
            if (d.status === 'success') {
                Swal.fire('Berhasil!', d.pesan, 'success');
                document.getElementById('modalCleanupHistory').classList.add('hidden');
            } else {
                Swal.fire('Gagal', d.pesan, 'error');
            }
        })
        .catch(() => Swal.fire('Error', 'Gagal menghubungi server.', 'error'));
}