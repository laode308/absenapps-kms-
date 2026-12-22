// ============================================================
// ADMIN REPORTS: DAFTAR HADIR, EXPORT EXCEL & MONITORING ANALYTICS
// ============================================================

function filterDaftarHadir() {
    const input = document.getElementById('searchHadirInput').value.toLowerCase();
    const items = document.querySelectorAll('.hadir-item');
    let hasResult = false;

    items.forEach(item => {
        const name = item.querySelector('.hadir-name').innerText.toLowerCase();
        if (name.includes(input)) {
            item.style.display = "";
            hasResult = true;
        } else {
            item.style.display = "none";
        }
    });

    const noRes = document.getElementById('noHadirResult');
    if(noRes) noRes.classList.toggle('hidden', hasResult);
}

function downloadExcel(e) {
    e.preventDefault();
    const start = document.getElementById('expStart').value;
    const end = document.getElementById('expEnd').value;
    
    if (!start || !end) {
        Swal.fire('Error', 'Harap pilih rentang tanggal!', 'warning');
        return;
    }

    const checkboxes = document.querySelectorAll('input[name="cols"]:checked');
    if (checkboxes.length === 0) {
        Swal.fire('Error', 'Pilih minimal satu kolom data!', 'warning');
        return;
    }
    const selectedCols = Array.from(checkboxes).map(cb => cb.value).join(',');
    const excludeInactive = document.getElementById('checkExcludeInactive').checked;

    document.getElementById('modalExport').classList.add('hidden');
    Swal.fire({ title: 'Memproses...', text: 'Sedang menyiapkan file Excel.', allowOutsideClick: false, didOpen: () => Swal.showLoading() });

    const url = `/admin/export/absensi?start_date=${start}&end_date=${end}&cols=${selectedCols}&exclude_inactive=${excludeInactive}`;
    fetch(url)
    .then(response => {
        const contentType = response.headers.get("content-type");
        if (contentType && contentType.includes("spreadsheetml")) {
            return response.blob().then(blob => {
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                const contentDisp = response.headers.get('Content-Disposition');
                let fileName = `Laporan_${start}_sd_${end}.xlsx`;
                if (contentDisp && contentDisp.includes('filename=')) {
                     fileName = contentDisp.split('filename=')[1].replace(/['"]/g, '');
                }
                a.download = fileName;
                document.body.appendChild(a);
                a.click();
                a.remove();
                window.URL.revokeObjectURL(url);
                Swal.close();
            });
        } else {
            return response.text().then(text => {
                try {
                    const data = JSON.parse(text);
                    Swal.fire('Gagal', data.pesan || 'Akses ditolak atau data kosong.', 'error');
                } catch(e) {
                    Swal.fire('Error Server', 'Terjadi kesalahan sistem di server.', 'error');
                }
            });
        }
    })
    .catch(() => Swal.fire('Error', 'Gagal menghubungi server.', 'error'));
}

function downloadMasterKaryawan(btn) {
    const includeResign = document.getElementById('checkIncludeResign').checked;
    document.getElementById('modalExportKaryawan').classList.add('hidden');

    Swal.fire({ title: 'Memproses...', text: 'Sedang meracik data Master Karyawan.', allowOutsideClick: false, didOpen: () => Swal.showLoading() });
    window.location.href = `/admin/export/karyawan?include_resign=${includeResign}`;
    setTimeout(() => Swal.close(), 3000);
}

// HELPER FORMATTING DURASI MENIT
function formatDurasiMenit(menit) {
    if (!menit || menit <= 0) return "0m";
    const jam = Math.floor(menit / 60);
    const sisa = menit % 60;
    if (jam > 0) {
        return sisa > 0 ? `${jam}j ${sisa}m` : `${jam} jam`;
    }
    return `${menit}m`;
}

// POP-UP DETAIL LOG JAM MASUK TERLAMBAT
function bukaDetailTerlambat(namaKaryawan, logs) {
    if (!logs || logs.length === 0) {
        Swal.fire({
            title: namaKaryawan,
            text: "Tidak ada data log keterlambatan.",
            icon: "info",
            heightAuto: false
        });
        return;
    }

    const mainContent = document.getElementById('main-content');
    const currentScroll = mainContent ? mainContent.scrollTop : 0;

    let rowsHtml = logs.map(l => `
        <tr class="border-b border-slate-100 text-xs">
            <td class="py-2.5 px-3 font-semibold text-slate-700">${l.tanggal}</td>
            <td class="py-2.5 px-3 font-mono font-bold text-amber-600">${l.jam_masuk}</td>
            <td class="py-2.5 px-3 font-semibold text-rose-600">+${formatDurasiMenit(l.menit_terlambat)}</td>
        </tr>
    `).join('');

    Swal.fire({
        title: `<span class="text-sm font-bold text-slate-800">Riwayat Terlambat: ${namaKaryawan}</span>`,
        html: `
            <div class="mt-2 text-left">
                <div class="max-h-60 overflow-y-auto rounded-xl border border-slate-100 bg-slate-50">
                    <table class="w-full text-left">
                        <thead class="bg-slate-100 text-[10px] uppercase font-bold text-slate-500 border-b border-slate-200">
                            <tr>
                                <th class="py-2.5 px-3">Tanggal</th>
                                <th class="py-2.5 px-3">Jam Masuk</th>
                                <th class="py-2.5 px-3">Durasi</th>
                            </tr>
                        </thead>
                        <tbody class="divide-y divide-slate-100 bg-white">
                            ${rowsHtml}
                        </tbody>
                    </table>
                </div>
            </div>
        `,
        confirmButtonText: 'Tutup',
        confirmButtonColor: '#0284c7',
        heightAuto: false,
        willClose: () => {
            if (mainContent) mainContent.scrollTop = currentScroll;
        }
    });
}

// INISIALISASI DEFAULT TANGGAL MULAI & SELESAI
function initMonitoringDateInputs() {
    const startInput = document.getElementById('filterStartDate');
    const endInput = document.getElementById('filterEndDate');

    if (startInput && !startInput.value) {
        const now = new Date();
        const year = now.getFullYear();
        const month = String(now.getMonth() + 1).padStart(2, '0');
        // Tanggal 1 bulan ini
        startInput.value = `${year}-${month}-01`;
    }

    if (endInput && !endInput.value) {
        const now = new Date();
        const year = now.getFullYear();
        const month = String(now.getMonth() + 1).padStart(2, '0');
        const day = String(now.getDate()).padStart(2, '0');
        // Hari ini
        endInput.value = `${year}-${month}-${day}`;
    }
}


// FUNGSI LOAD DATA MONITORING / ANALYTICS (DENGAN ANIMASI RESPONSIF)
function loadAnalyticsData() {
    initMonitoringDateInputs();
    const startDate = document.getElementById('filterStartDate')?.value;
    const endDate = document.getElementById('filterEndDate')?.value;
    const deptSelect = document.getElementById('filterDeptMonitoring')?.value || 'all';

    if (!startDate || !endDate) {
        Swal.fire("Peringatan", "Silakan pilih rentang tanggal mulai dan selesai.", "warning");
        return;
    }

    // 1. ANIMASI TOMBOL: Tampilkan Spinner & Disable sementara
    const btnFilter = document.querySelector('button[onclick="loadAnalyticsData()"]');
    let originalBtnHtml = '';
    if (btnFilter) {
        originalBtnHtml = btnFilter.innerHTML;
        btnFilter.disabled = true;
        btnFilter.innerHTML = `
            <svg class="animate-spin -ml-1 mr-2 h-4 w-4 text-white inline-block" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
                <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
                <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
            </svg>
            <span>Memuat Data...</span>
        `;
    }

    // 2. ANIMASI KARTU: Beri efek Pulse Skeleton pada 8 Kartu Angka Metrik
    const statIds = [
        'statTotalKaryawan', 'statTotalHadir', 'statTotalTerlambat', 'statTotalSakit',
        'statTotalIzin', 'statTotalCuti', 'statTotalKoreksi', 'statTotalLupaPulang'
    ];
    statIds.forEach(id => {
        const el = document.getElementById(id);
        if (el) {
            el.classList.add('animate-pulse', 'opacity-40');
        }
    });

    // 3. ANIMASI CONTAINER: Placeholder Loading pada List
    const containerTop = document.getElementById('containerTopTerlambat');
    const containerLupa = document.getElementById('containerLupaPulang');
    const containerCuti = document.getElementById('containerListCuti');
    const containerKoreksi = document.getElementById('containerListKoreksi');

    const loadingPlaceholder = `
        <div class="flex items-center justify-center gap-2 py-6 text-slate-400 animate-pulse text-xs font-medium">
            <svg class="w-4 h-4 animate-spin text-blue-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"></path>
            </svg>
            <span>Memperbarui data analytics...</span>
        </div>
    `;

    if (containerTop) containerTop.innerHTML = loadingPlaceholder;
    if (containerLupa) containerLupa.innerHTML = loadingPlaceholder;
    if (containerCuti) containerCuti.innerHTML = loadingPlaceholder;
    if (containerKoreksi) containerKoreksi.innerHTML = loadingPlaceholder;

    // Helper untuk mengembalikan kondisi UI ke semula
    const restoreUI = () => {
        if (btnFilter) {
            btnFilter.disabled = false;
            btnFilter.innerHTML = originalBtnHtml;
        }
        statIds.forEach(id => {
            const el = document.getElementById(id);
            if (el) {
                el.classList.remove('animate-pulse', 'opacity-40');
                el.classList.add('fade-in');
                setTimeout(() => el.classList.remove('fade-in'), 400);
            }
        });
    };

    fetch(`/admin/api/reports/analytics?start_date=${startDate}&end_date=${endDate}&dept=${deptSelect}`)
        .then(res => res.json())
        .then(d => {
            restoreUI();
            if (d.status !== 'success') {
                Swal.fire("Error", d.pesan || "Gagal memuat data", "error");
                return;
            }
            const resData = d.data || d;

            // 1. Update Metrik Kartu
            if (document.getElementById('statTotalKaryawan')) document.getElementById('statTotalKaryawan').innerText = resData.total_karyawan ?? 0;
            if (document.getElementById('statTotalHadir')) document.getElementById('statTotalHadir').innerText = `${resData.total_masuk ?? 0} Masuk / ${resData.total_pulang ?? 0} Pulang`;
            if (document.getElementById('statTotalTerlambat')) document.getElementById('statTotalTerlambat').innerText = (resData.frekuensi_terlambat ?? 0) + "x";
            if (document.getElementById('statTotalSakit')) document.getElementById('statTotalSakit').innerText = (resData.total_sakit ?? 0) + " Hari";
            if (document.getElementById('statTotalIzin')) document.getElementById('statTotalIzin').innerText = (resData.total_izin ?? 0) + " Hari";
            if (document.getElementById('statTotalCuti')) document.getElementById('statTotalCuti').innerText = (resData.total_cuti ?? 0) + " Hari";
            if (document.getElementById('statTotalKoreksi')) document.getElementById('statTotalKoreksi').innerText = resData.total_koreksi ?? 0;
            if (document.getElementById('statTotalLupaPulang')) document.getElementById('statTotalLupaPulang').innerText = resData.total_lupa_pulang ?? 0;

            // 2. Render Top Terlambat
            if (containerTop) {
                containerTop.classList.add('fade-in');
                if (!resData.top_terlambat || resData.top_terlambat.length === 0) {
                    containerTop.innerHTML = '<p class="text-xs text-slate-400 italic text-center py-4">Tidak ada keterlambatan pada rentang tanggal ini.</p>';
                } else {
                    containerTop.innerHTML = resData.top_terlambat.map((item, idx) => {
                        const logsJson = JSON.stringify(item.late_logs).replace(/"/g, '&quot;');
                        return `
                            <div onclick="bukaDetailTerlambat('${item.full_name.replace(/'/g, "\\'")}', ${logsJson})"
                                 class="flex items-center justify-between p-3.5 rounded-2xl bg-white border border-slate-100 hover:border-amber-200 transition-all cursor-pointer group active:scale-[0.98]">
                                <div class="flex items-center gap-3 min-w-0">
                                    <span class="h-7 w-7 rounded-xl ${idx === 0 ? 'bg-amber-500 text-white' : 'bg-slate-100 text-slate-600'} flex items-center justify-center font-bold text-xs shrink-0">
                                        ${idx + 1}
                                    </span>
                                    <div class="min-w-0">
                                        <p class="text-xs font-bold text-slate-800 truncate group-hover:text-amber-600">${item.full_name}</p>
                                        <span class="text-[10px] font-medium text-slate-400 block">${item.department || '-'}</span>
                                    </div>
                                </div>
                                <div class="flex items-center gap-2 shrink-0">
                                    <span class="px-2.5 py-1 bg-amber-50 text-amber-600 border border-amber-100 rounded-xl text-[10px] font-bold">
                                        ${item.frekuensi_terlambat}x (${formatDurasiMenit(item.total_menit_terlambat)})
                                    </span>
                                </div>
                            </div>
                        `;
                    }).join('');
                }
            }

            // 3. Render Belum Absen Pulang
            if (containerLupa) {
                containerLupa.classList.add('fade-in');
                if (!resData.lupa_pulang_list || resData.lupa_pulang_list.length === 0) {
                    containerLupa.innerHTML = '<p class="text-xs text-slate-400 italic text-center py-4">Tidak ada catatan belum/lupa absen pulang.</p>';
                } else {
                    containerLupa.innerHTML = resData.lupa_pulang_list.map(item => `
                        <div class="flex items-center justify-between p-3 rounded-2xl bg-white border border-slate-100 shadow-2xs">
                            <div class="min-w-0">
                                <p class="text-xs font-bold text-slate-800 truncate">${item.full_name}</p>
                                <p class="text-[10px] text-slate-400 truncate">${item.department || '-'} • <span class="font-bold text-amber-600">${item.tanggal}</span></p>
                            </div>
                            <span class="text-[10px] font-mono font-bold bg-amber-50 text-amber-600 px-2.5 py-1 rounded-xl border border-amber-100 shrink-0">
                                Masuk: ${item.jam_masuk}
                            </span>
                        </div>
                    `).join('');
                }
            }

            // 4. Render Daftar Izin / Cuti / Sakit
            if (containerCuti) {
                containerCuti.classList.add('fade-in');
                if (!resData.list_cuti || resData.list_cuti.length === 0) {
                    containerCuti.innerHTML = '<p class="text-xs text-slate-400 italic text-center py-4">Tidak ada data izin, cuti, atau sakit.</p>';
                } else {
                    containerCuti.innerHTML = resData.list_cuti.map(item => {
                        const st = (item.status || '').toLowerCase();
                        const isApproved = st === 'approved' || st === 'terima';
                        const isRejected = st === 'rejected' || st === 'tolak';
                        const statusBadge = isApproved 
                            ? '<span class="bg-emerald-50 text-emerald-600 border border-emerald-100 text-[9px] font-bold px-2 py-0.5 rounded-md uppercase">Disetujui</span>'
                            : isRejected 
                            ? '<span class="bg-rose-50 text-rose-600 border border-rose-100 text-[9px] font-bold px-2 py-0.5 rounded-md uppercase">Ditolak</span>'
                            : '<span class="bg-amber-50 text-amber-600 border border-amber-100 text-[9px] font-bold px-2 py-0.5 rounded-md uppercase">Pending</span>';
                        return `
                            <div class="p-3.5 rounded-2xl bg-white border border-slate-100 shadow-2xs space-y-1.5">
                                <div class="flex justify-between items-start gap-2">
                                    <p class="text-xs font-bold text-slate-800 truncate">${item.full_name}</p>
                                    <div class="flex items-center gap-1.5 shrink-0">
                                        <span class="text-[10px] font-bold px-2 py-0.5 rounded-lg border uppercase tracking-wider
                                            ${(item.tipe_izin || '').toLowerCase().includes('sakit') ? 'bg-rose-50 text-rose-600 border-rose-100' :
                                               (item.tipe_izin || '').toLowerCase().includes('cuti') ? 'bg-orange-50 text-orange-600 border-orange-100' :
                                               'bg-sky-50 text-sky-600 border-sky-100'}">
                                            ${item.tipe_izin || 'Izin'}
                                        </span>
                                        ${statusBadge}
                                    </div>
                                </div>
                                <p class="text-[10px] text-slate-400">${item.department || '-'} • ${item.tanggal_mulai}${item.tanggal_selesai && item.tanggal_selesai !== item.tanggal_mulai ? ' s/d ' + item.tanggal_selesai : ''}</p>
                                ${item.alasan ? `<p class="text-[11px] text-slate-500 italic pt-0.5 leading-relaxed">"${item.alasan}"</p>` : ''}
                            </div>
                        `;
                    }).join('');
                }
            }

            // 5. Render Riwayat Koreksi Absen
            if (containerKoreksi) {
                containerKoreksi.classList.add('fade-in');
                if (!resData.list_koreksi || resData.list_koreksi.length === 0) {
                    containerKoreksi.innerHTML = '<p class="text-xs text-slate-400 italic text-center py-4">Tidak ada riwayat koreksi absen pada rentang tanggal ini.</p>';
                } else {
                    containerKoreksi.innerHTML = resData.list_koreksi.map(item => {
                        const isApproved = item.status === 'Approved' || item.status === 'terima';
                        const isRejected = item.status === 'Rejected' || item.status === 'tolak';
                        const badgeClass = isApproved ? 'bg-emerald-50 text-emerald-600 border-emerald-100' :
                                           isRejected ? 'bg-rose-50 text-rose-600 border-rose-100' :
                                           'bg-amber-50 text-amber-600 border-amber-100';
                        const statusLabel = isApproved ? 'Disetujui' : isRejected ? 'Ditolak' : 'Pending';
                        return `
                            <div class="p-3.5 rounded-2xl bg-white border border-slate-100 shadow-2xs space-y-1.5">
                                <div class="flex justify-between items-start gap-2">
                                    <p class="text-xs font-bold text-slate-800 truncate">${item.full_name}</p>
                                    <span class="text-[10px] font-bold px-2.5 py-0.5 rounded-lg shrink-0 border uppercase tracking-wider ${badgeClass}">
                                        ${statusLabel}
                                    </span>
                                </div>
                                <p class="text-[10px] text-slate-400">${item.department || '-'} • <span class="font-bold text-slate-600">${item.tanggal}</span></p>
                                <div class="flex items-center gap-3 bg-slate-50 p-2 rounded-xl border border-slate-100 text-[10px] font-mono">
                                    <span class="text-slate-500">Masuk: <b class="text-slate-700">${item.jam_masuk_baru || '--:--'}</b></span>
                                    <span class="text-slate-300">|</span>
                                    <span class="text-slate-500">Pulang: <b class="text-slate-700">${item.jam_pulang_baru || '--:--'}</b></span>
                                </div>
                                ${item.alasan ? `<p class="text-[11px] text-slate-500 italic pt-0.5 leading-relaxed">"${item.alasan}"</p>` : ''}
                            </div>
                        `;
                    }).join('');
                }
            }
        })
        .catch(err => {
            console.error("Error loading analytics:", err);
            restoreUI();
            if (containerTop) containerTop.innerHTML = '<p class="text-xs text-rose-500 text-center py-4">Gagal memuat data analytics.</p>';
            if (containerLupa) containerLupa.innerHTML = '<p class="text-xs text-rose-500 text-center py-4">Gagal memuat data.</p>';
            if (containerCuti) containerCuti.innerHTML = '<p class="text-xs text-rose-500 text-center py-4">Gagal memuat data.</p>';
            if (containerKoreksi) containerKoreksi.innerHTML = '<p class="text-xs text-rose-500 text-center py-4">Gagal memuat data.</p>';
        });
}

// Inisialisasi tanggal saat DOM ready
document.addEventListener("DOMContentLoaded", () => {
    initMonitoringDateInputs();
});

document.addEventListener("DOMContentLoaded", () => {
    const now = new Date();
    const year = now.getFullYear();
    const month = String(now.getMonth() + 1).padStart(2, '0');
    const day = String(now.getDate()).padStart(2, '0');

    const today = `${year}-${month}-${day}`;
    const firstDayStr = `${year}-${month}-01`;

    const expStart = document.getElementById('expStart');
    const expEnd = document.getElementById('expEnd');

    if (expStart) expStart.value = firstDayStr;
    if (expEnd) expEnd.value = today;
});


function downloadReportTerlambat() {
    const startDate = document.getElementById('filterStartDate')?.value;
    const endDate = document.getElementById('filterEndDate')?.value;
    const deptSelect = document.getElementById('filterDeptMonitoring')?.value || 'all';

    if (!startDate || !endDate) {
        Swal.fire('Peringatan', 'Silakan pilih rentang tanggal terlebih dahulu.', 'warning');
        return;
    }

    Swal.fire({
        title: 'Memproses...',
        text: 'Sedang menyiapkan laporan keterlambatan (.xlsx).',
        allowOutsideClick: false,
        didOpen: () => Swal.showLoading()
    });

    const url = `/admin/export/keterlambatan?start_date=${startDate}&end_date=${endDate}&dept=${encodeURIComponent(deptSelect)}`;

    fetch(url)
        .then(response => {
            const contentType = response.headers.get("content-type");
            if (contentType && contentType.includes("spreadsheetml")) {
                return response.blob().then(blob => {
                    const downloadUrl = window.URL.createObjectURL(blob);
                    const a = document.createElement('a');
                    a.href = downloadUrl;
                    const contentDisp = response.headers.get('Content-Disposition');
                    let fileName = `Laporan_Keterlambatan_${startDate}_sd_${endDate}.xlsx`;
                    if (contentDisp && contentDisp.includes('filename=')) {
                        fileName = contentDisp.split('filename=')[1].replace(/['"]/g, '');
                    }
                    a.download = fileName;
                    document.body.appendChild(a);
                    a.click();
                    a.remove();
                    window.URL.revokeObjectURL(downloadUrl);
                    Swal.close();
                });
            } else {
                return response.json().then(data => {
                    Swal.fire('Info', data.pesan || 'Tidak ada data keterlambatan.', 'info');
                });
            }
        })
        .catch(() => Swal.fire('Error', 'Gagal menghubungi server.', 'error'));
}