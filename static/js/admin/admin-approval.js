// ============================================================
// ADMIN APPROVAL: APPROVAL IZIN, KOREKSI, DARURAT & EVIDENCE
// ============================================================

// --- PROSES APPROVAL IZIN / CUTI ---
function prosesApproval(id, aksi) {
    const isApprove = (aksi === 'terima');
    Swal.fire({
        title: isApprove ? 'Setujui Pengajuan?' : 'Tolak Pengajuan?',
        text: isApprove ? "Karyawan akan diizinkan dan jatah cuti/gaji akan disesuaikan dengan aturan." : "Pengajuan izin/cuti ini akan ditolak.",
        icon: 'question',
        showCancelButton: true,
        confirmButtonText: isApprove ? 'Ya, Setujui' : 'Ya, Tolak',
        confirmButtonColor: isApprove ? '#10b981' : '#ef4444',
        cancelButtonText: 'Batal',
        reverseButtons: true
    }).then((result) => {
        if (result.isConfirmed) {
            const fd = new FormData();
            fd.append('izin_id', id);
            fd.append('action', aksi);
            Swal.fire({ title: 'Memproses...', allowOutsideClick: false, didOpen: () => Swal.showLoading() });
            fetch('/api/approval', { method: 'POST', body: fd })
            .then(r => r.json())
            .then(d => {
                if (d.status === 'success') {
                    Swal.fire('Berhasil!', d.pesan, 'success').then(() => location.reload());
                } else {
                    Swal.fire('Gagal', d.pesan, 'error');
                }
            })
            .catch(() => Swal.fire('Error', 'Terjadi kesalahan koneksi ke server', 'error'));
        }
    });
}

// --- PROSES APPROVAL KOREKSI ABSEN ---
function prosesKoreksiAdmin(id, action) {
    const isApprove = (action === 'terima');
    Swal.fire({
        title: isApprove ? 'Setujui Koreksi?' : 'Tolak Koreksi?',
        text: isApprove ? "Data absen karyawan pada tanggal tersebut akan diperbarui secara permanen." : "Pengajuan revisi absen ini akan ditolak.",
        icon: 'question',
        showCancelButton: true,
        confirmButtonText: isApprove ? 'Ya, Setujui' : 'Ya, Tolak',
        confirmButtonColor: isApprove ? '#10b981' : '#ef4444',
        cancelButtonText: 'Batal',
        reverseButtons: true
    }).then((result) => {
        if (result.isConfirmed) {
            const fd = new FormData();
            fd.append('id', id);
            fd.append('action', action);
            Swal.fire({ title: 'Memproses...', allowOutsideClick: false, didOpen: () => Swal.showLoading() });
            fetch('/api/approval_koreksi', { method: 'POST', body: fd })
            .then(r => r.json())
            .then(d => {
                if (d.status === 'success') {
                    Swal.fire('Berhasil!', d.pesan, 'success').then(() => location.reload());
                } else {
                    Swal.fire('Gagal', d.pesan, 'error');
                }
            })
            .catch(() => Swal.fire('Error', 'Terjadi kesalahan koneksi ke server', 'error'));
        }
    });
}

// --- PROSES APPROVAL DARURAT ---
function prosesDaruratAdmin(id, action) {
    Swal.fire({
        title: action === 'terima' ? 'Setujui Absen Darurat?' : 'Tolak Absen?',
        text: action === 'terima' ? "Karyawan akan dianggap hadir pada jam ia menekan tombol tersebut." : "Pengajuan absen ditolak.",
        icon: 'question',
        showCancelButton: true,
        confirmButtonText: 'Ya',
        cancelButtonText: 'Batal'
    }).then((result) => {
        if (result.isConfirmed) {
            const fd = new FormData();
            fd.append('id', id);
            fd.append('action', action);
            Swal.fire({ title: 'Memproses...', didOpen: () => Swal.showLoading() });
            fetch('/api/approval_darurat', { method: 'POST', body: fd })
            .then(r => r.json())
            .then(d => {
                if (d.status === 'success') Swal.fire('Berhasil!', d.pesan, 'success').then(() => location.reload());
                else Swal.fire('Gagal', d.pesan, 'error');
            });
        }
    });
}

// --- INPUT ABSEN MANUAL ADMIN ---
function submitKoreksiManual(e) {
    e.preventDefault();
    const form = e.target;
    const fd = new FormData(form);
    if (!fd.get('jam_masuk') && !fd.get('jam_pulang')) {
        Swal.fire('Input Kosong', 'Isi minimal Jam Masuk atau Jam Pulang!', 'warning');
        return;
    }
    Swal.fire({ title: 'Memproses...', allowOutsideClick: false, didOpen: () => Swal.showLoading() });
    fetch('/admin/koreksi_manual', { method: 'POST', body: fd })
    .then(async response => {
        const data = await response.json();
        if (response.ok && data.status === 'success') {
            document.getElementById('modalKoreksiManual').classList.add('hidden');
            form.reset();
            Swal.fire('Berhasil!', data.pesan, 'success').then(() => location.reload());
        } else {
            Swal.fire('Gagal Simpan', data.pesan || 'Terjadi kesalahan server', 'error');
        }
    })
    .catch(err => {
        console.error("Fetch Error:", err);
        Swal.fire('Error Koneksi', 'Tidak bisa terhubung ke server.', 'error');
    });
}

function autoFillJamAbsenAdmin() {
    const userId = document.getElementById('manual_user_id').value;
    const tanggal = document.getElementById('manual_tanggal').value;
    if (!userId || !tanggal) return;

    document.getElementById('loadingMasukAdmin').classList.remove('hidden');
    document.getElementById('loadingPulangAdmin').classList.remove('hidden');
    fetch(`/admin/get_absen_by_user_date?user_id=${userId}&tanggal=${tanggal}`)
    .then(res => res.json())
    .then(data => {
        document.getElementById('loadingMasukAdmin').classList.add('hidden');
        document.getElementById('loadingPulangAdmin').classList.add('hidden');
        if (data.status === 'success') {
            document.getElementById('manual_jam_masuk').value = data.jam_masuk || "";
            document.getElementById('manual_jam_pulang').value = data.jam_pulang || "";
        }
    })
    .catch(err => {
        console.error("Gagal auto-fill:", err);
        document.getElementById('loadingMasukAdmin').classList.add('hidden');
        document.getElementById('loadingPulangAdmin').classList.add('hidden');
    });
}

// --- PREVIEW MEDIA (FOTO & PETA LOKASI) ---
function closeMediaModal() {
    const modal = document.getElementById('modalMedia');
    if (modal) {
        modal.classList.add('hidden');
        document.getElementById('mediaContent').innerHTML = '';
    }
}

function previewMedia(type, data) {
    const modal = document.getElementById('modalMedia');
    const content = document.getElementById('mediaContent');
    const title = document.getElementById('mediaTitle');
    const footer = document.getElementById('mediaFooter');
        
    if (!modal || !content || !title) return;
    footer.classList.add('hidden');
    footer.innerHTML = '';
    modal.classList.remove('hidden');
        
    content.innerHTML = `
        <div class="flex flex-col items-center gap-3 text-slate-400 animate-pulse">
            <div class="flex gap-2">
                <div class="w-3 h-3 bg-blue-500 rounded-full animate-bounce" style="animation-delay: 0.1s"></div>
                <div class="w-3 h-3 bg-blue-500 rounded-full animate-bounce" style="animation-delay: 0.2s"></div>
                <div class="w-3 h-3 bg-blue-500 rounded-full animate-bounce" style="animation-delay: 0.3s"></div>
            </div>
            <span class="text-xs font-medium">Memuat media...</span>
        </div>
    `;

    if (type === 'foto') {
        title.innerHTML = `
            <div class="h-8 w-8 rounded-lg bg-blue-500/20 text-blue-400 flex items-center justify-center">
                <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16l4.586-4.586a2 2 0 012.828 0L16 16m-2-2l1.586-1.586a2 2 0 012.828 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z"></path></svg>
            </div>
            <span>Bukti Foto</span>
        `;
        const img = new Image();
        img.src = data;
        img.className = "w-full h-full object-contain animate-in fade-in duration-300";
        img.onload = () => {
            content.innerHTML = "";
            content.appendChild(img);
        };
        img.onerror = () => {
            content.innerHTML = `
                <div class="flex flex-col items-center text-red-400 p-6 text-center">
                    <svg class="w-12 h-12 mb-3 opacity-50" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"></path></svg>
                    <p class="font-bold">Gagal memuat gambar.</p>
                    <p class="text-xs opacity-70 mt-1">File mungkin rusak atau tidak ditemukan.</p>
                </div>
            `;
        };
    } else if (type === 'map') {
        title.innerHTML = `
            <div class="h-8 w-8 rounded-lg bg-emerald-500/20 text-emerald-400 flex items-center justify-center">
                <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M17.657 16.657L13.414 20.9a1.998 1.998 0 01-2.827 0l-4.244-4.243a8 8 0 1111.314 0z"></path><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 11a3 3 0 11-6 0 3 3 0 016 0z"></path></svg>
            </div>
            <span>Lokasi Absen</span>
        `;
        const iframe = document.createElement('iframe');
        iframe.setAttribute('width', '100%');
        iframe.setAttribute('height', '100%');
        iframe.setAttribute('frameborder', '0');
        iframe.style.border = "0";
        iframe.className = "animate-in fade-in duration-300";
        iframe.src = `https://maps.google.com/maps?q=${data}&z=17&output=embed`;
        
        content.innerHTML = "";
        content.appendChild(iframe);
        footer.classList.remove('hidden');
        footer.innerHTML = `
            <a href="https://www.google.com/maps/search/?api=1&query=${data}" target="_blank"
                class="flex items-center justify-center gap-2 w-full bg-emerald-600 text-white font-bold py-3 rounded-xl text-sm shadow-lg shadow-emerald-500/20 hover:bg-emerald-700 active:scale-[0.98] transition-all">
               <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"></path></svg>
               Buka di Aplikasi Google Maps
            </a>
        `;
    }
}

// --- HELPER TAB SWITCHER UNTUK MODAL EVIDENCE ---
window.switchEvidenceTab = function(tab) {
    const btnFoto = document.getElementById('btnTabFoto');
    const btnMap = document.getElementById('btnTabMap');
    const viewFoto = document.getElementById('viewTabFoto');
    const viewMap = document.getElementById('viewTabMap');

    if (tab === 'foto') {
        if(btnFoto) { btnFoto.className = "flex-1 py-2 text-xs font-bold rounded-xl bg-white text-blue-600 shadow-xs transition-all flex items-center justify-center gap-1.5 border-none outline-none cursor-pointer"; }
        if(btnMap) { btnMap.className = "flex-1 py-2 text-xs font-bold rounded-xl text-slate-500 hover:text-slate-800 transition-all flex items-center justify-center gap-1.5 border-none outline-none bg-transparent cursor-pointer"; }
        if(viewFoto) viewFoto.classList.remove('hidden');
        if(viewMap) viewMap.classList.add('hidden');
    } else {
        if(btnMap) { btnMap.className = "flex-1 py-2 text-xs font-bold rounded-xl bg-white text-emerald-600 shadow-xs transition-all flex items-center justify-center gap-1.5 border-none outline-none cursor-pointer"; }
        if(btnFoto) { btnFoto.className = "flex-1 py-2 text-xs font-bold rounded-xl text-slate-500 hover:text-slate-800 transition-all flex items-center justify-center gap-1.5 border-none outline-none bg-transparent cursor-pointer"; }
        if(viewMap) viewMap.classList.remove('hidden');
        if(viewFoto) viewFoto.classList.add('hidden');
    }
};

// --- SHOW EVIDENCE IN MODAL ---
function showEvidence(fotoPath, lat, long, tipe, nama, status = '') {
    const hasFoto = (fotoPath && fotoPath !== 'None' && fotoPath.trim() !== '');
    const hasLoc = (lat && long && lat !== 'None' && long !== 'None');

    if (!hasFoto && !hasLoc) {
        Swal.fire({
            icon: 'info',
            title: 'Data Kosong',
            text: 'Tidak ada bukti foto maupun data lokasi untuk absen ini.',
            confirmButtonColor: '#3b82f6'
        });
        return;
    }

    // --- BADGE STATUS (Soft Pastel & Pembeda Spesifik) ---
    let statusBadge = '';
    const stLower = (status || '').toLowerCase();
    
    // 1. Cek jika Izin Terlambat (Approved)
    if (stLower.includes('izin') && stLower.includes('terlambat')) {
        statusBadge = `<span class="text-[10px] font-bold uppercase tracking-wider bg-blue-100 text-blue-700 px-2.5 py-0.5 rounded-full border-none">Izin Terlambat</span>`;
    } 
    // 2. Cek jika Izin Pulang Cepat (Approved)
    else if (stLower.includes('izin') && stLower.includes('pulang')) {
        statusBadge = `<span class="text-[10px] font-bold uppercase tracking-wider bg-blue-100 text-blue-700 px-2.5 py-0.5 rounded-full border-none">Izin Pulang Cepat</span>`;
    } 
    // 3. Absen Darurat
    else if (stLower.includes('darurat')) {
        statusBadge = `<span class="text-[10px] font-bold uppercase tracking-wider bg-purple-100 text-purple-700 px-2.5 py-0.5 rounded-full border-none">Darurat</span>`;
    } 
    // 4. Koreksi Absen
    else if (stLower.includes('koreksi')) {
        statusBadge = `<span class="text-[10px] font-bold uppercase tracking-wider bg-sky-100 text-sky-700 px-2.5 py-0.5 rounded-full border-none">Koreksi</span>`;
    } 
    // 5. Terlambat Murni (Tanpa Izin)
    else if (stLower.includes('terlambat')) {
        statusBadge = `<span class="text-[10px] font-bold uppercase tracking-wider bg-rose-100 text-rose-700 px-2.5 py-0.5 rounded-full border-none">Terlambat</span>`;
    } 
    // 6. Pulang Awal Murni
    else if (stLower.includes('awal')) {
        statusBadge = `<span class="text-[10px] font-bold uppercase tracking-wider bg-amber-100 text-amber-700 px-2.5 py-0.5 rounded-full border-none">Pulang Awal</span>`;
    } 
    // 7. Tepat Waktu
    else if (stLower.includes('tepat') || stLower.includes('on time') || stLower.includes('hadir')) {
        statusBadge = `<span class="text-[10px] font-bold uppercase tracking-wider bg-emerald-100 text-emerald-700 px-2.5 py-0.5 rounded-full border-none">Tepat Waktu</span>`;
    } 
    else if (status && status !== 'None' && status !== '-') {
        statusBadge = `<span class="text-[10px] font-bold uppercase tracking-wider bg-slate-100 text-slate-700 px-2.5 py-0.5 rounded-full border-none">${status}</span>`;
    }

    // --- STRUKTUR KONTEN MODAL (BERJARAK LEGA & RAPI) ---
    let contentHtml = `
        <div class="flex flex-col gap-4 text-center pt-2">
            <!-- 1. Header Nama & Badges (Diberi space-y-2.5 dan pb-1 agar tidak mepet) -->
            <div class="space-y-2.5">
                <h3 class="text-lg font-bold text-slate-800 tracking-tight leading-snug m-0 pb-1">${nama}</h3>
                <div class="flex items-center justify-center gap-2">
                    <span class="text-[10px] font-bold text-slate-600 uppercase tracking-wider bg-slate-100 px-2.5 py-0.5 rounded-full border-none">
                        Absen ${tipe}
                    </span>
                    ${statusBadge}
                </div>
            </div>
    `;

    // --- 2. Tab Switcher (Berjarak Rapi) ---
    if (hasFoto && hasLoc) {
        contentHtml += `
            <div class="bg-slate-100/90 p-1 rounded-2xl flex items-center gap-1 border-none shadow-inner">
                <button type="button" id="btnTabFoto" onclick="switchEvidenceTab('foto')" 
                    class="flex-1 py-2 text-xs font-bold rounded-xl bg-white text-blue-600 shadow-xs transition-all flex items-center justify-center gap-1.5 border-none outline-none cursor-pointer">
                    <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16l4.586-4.586a2 2 0 012.828 0L16 16m-2-2l1.586-1.586a2 2 0 012.828 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z"></path></svg>
                    <span>Bukti Foto</span>
                </button>
                <button type="button" id="btnTabMap" onclick="switchEvidenceTab('map')" 
                    class="flex-1 py-2 text-xs font-bold rounded-xl text-slate-500 hover:text-slate-800 transition-all flex items-center justify-center gap-1.5 border-none outline-none bg-transparent cursor-pointer">
                    <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M17.657 16.657L13.414 20.9a1.998 1.998 0 01-2.827 0l-4.244-4.243a8 8 0 1111.314 0z"></path><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 11a3 3 0 11-6 0 3 3 0 016 0z"></path></svg>
                    <span>Lokasi GPS</span>
                </button>
            </div>
        `;
    }

    // --- 3. View Tab Foto ---
    if (hasFoto) {
        contentHtml += `
            <div id="viewTabFoto" class="rounded-2xl overflow-hidden border border-slate-100 bg-slate-950 relative shadow-sm">
                <img src="/uploads/${fotoPath}" class="w-full h-56 object-contain bg-black/40" alt="Bukti Foto">
                <div class="absolute bottom-2.5 right-2.5 bg-black/60 text-white text-[9px] font-bold px-2.5 py-0.5 rounded-md backdrop-blur-md">
                    Foto Absen
                </div>
            </div>
        `;
    }

    // --- 4. View Tab Map GPS ---
    if (hasLoc) {
        const mapEmbed = `https://maps.google.com/maps?q=${lat},${long}&z=17&output=embed`;
        const mapLink = `https://www.google.com/maps/search/?api=1&query=${lat},${long}`;
        const isHidden = (hasFoto && hasLoc) ? 'hidden' : '';

        contentHtml += `
            <div id="viewTabMap" class="${isHidden} space-y-2.5">
                <div class="h-48 w-full rounded-2xl overflow-hidden border border-slate-100 relative shadow-sm">
                    <iframe width="100%" height="100%" frameborder="0" style="border:0" src="${mapEmbed}"></iframe>
                    <a href="${mapLink}" target="_blank" class="absolute inset-0 z-10 bg-transparent"></a>
                </div>
                <a href="${mapLink}" target="_blank" class="text-xs font-bold text-blue-600 hover:text-blue-700 flex items-center justify-center gap-1.5 bg-blue-50/80 hover:bg-blue-100 py-2.5 rounded-xl border-none transition-colors no-underline">
                    <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"></path></svg>
                    Buka di Google Maps App
                </a>
            </div>
        `;
    }

    contentHtml += '</div>';

    Swal.fire({
        html: contentHtml,
        showConfirmButton: false,
        showCloseButton: true,
        width: '350px',
        padding: '1.25rem',
        customClass: { 
            popup: 'rounded-3xl !p-5 relative', 
            htmlContainer: '!p-0 !m-0',
            closeButton: '!top-4 !right-4 focus:outline-none' 
        }
    });
}

function resendNotificationEmail(id, jenis) {
    Swal.fire({
        title: 'Kirim Ulang Email?',
        text: `Sistem akan mengirimkan kembali link persetujuan cepat ${jenis} ini ke email atasan.`,
        icon: 'info',
        showCancelButton: true,
        confirmButtonText: 'Ya, Kirim',
        cancelButtonText: 'Batal',
        confirmButtonColor: '#2563eb',
        cancelButtonColor: '#64748b',
        reverseButtons: true
    }).then((result) => {
        if (result.isConfirmed) {
            Swal.fire({
                title: 'Menghubungkan ke SMTP...',
                text: 'Mohon tunggu sebentar',
                allowOutsideClick: false,
                didOpen: () => { Swal.showLoading(); }
            });
            const fd = new FormData();
            fd.append('id', id);
            fd.append('jenis', jenis);
            fetch('/admin/resend_email', { method: 'POST', body: fd })
            .then(r => r.json())
            .then(data => {
                if (data.status === 'success') {
                    Swal.fire({ icon: 'success', title: 'Berhasil', text: data.pesan, timer: 2000, showConfirmButton: false });
                } else {
                    Swal.fire('Gagal Kirim', data.pesan, 'error');
                }
            })
            .catch(() => Swal.fire('Error Network', 'Gagal terhubung ke server internal.', 'error'));
        }
    });
}