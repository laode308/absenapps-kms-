// ============================================================
// DASHBOARD MODAL: IZIN, KOREKSI ABSEN & APPROVAL ATASAN
// ============================================================

let leaveTypesData = []; 

// MODAL IZIN & ATURAN DINAMIS
function bukaModalIzin() {
    const m = document.getElementById('modalIzin');
    if (m) m.classList.remove('hidden');
}

function tutupModalIzin() {
    const m = document.getElementById('modalIzin');
    if (m) m.classList.add('hidden');
}

// --- SINKRONISASI TANGGAL UNTUK IZIN JAM-JAMAN ---
function syncTanggalIzin() {
    const tglMulai = document.getElementById('tglMulaiIzin')?.value;
    const tglSelesai = document.getElementById('tglSelesaiIzin');
    const select = document.getElementById('tipeIzin');
    const stLower = select ? select.value.toLowerCase() : '';

    if (stLower.includes('terlambat') || stLower.includes('pulang cepat')) {
        if (tglSelesai && tglMulai) {
            tglSelesai.value = tglMulai;
        }
    }
}

// 1. FUNGSI CEK SYARAT IZIN & DOKUMEN DINAMIS
function cekSyaratIzin() {
    const select = document.getElementById('tipeIzin');
    if (!select) return;

    const selectedName = select.value;
    const stLower = selectedName.toLowerCase();
    
    const infoBox = document.getElementById('infoSyarat');
    const labelBukti = document.getElementById('labelBukti');
    const inputBukti = document.getElementById('inputBukti');
    const boxBukti = document.getElementById('boxBukti');
    
    const boxTglSelesai = document.getElementById('boxTglSelesai');
    const tglMulai = document.getElementById('tglMulaiIzin');
    const tglSelesai = document.getElementById('tglSelesaiIzin');
    
    const boxJamEstimasi = document.getElementById('boxJamEstimasi');
    const labelJamEstimasi = document.getElementById('labelJamEstimasi');
    const inputJamEstimasi = document.getElementById('inputJamEstimasi');

    const isTerlambat = stLower.includes('terlambat');
    const isPulangCepat = stLower.includes('pulang cepat');
    const isJamJaman = isTerlambat || isPulangCepat;

    // --- TOGGLE INPUT JAM ESTIMASI VS RENTANG TANGGAL ---
    if (isJamJaman) {
        if (boxJamEstimasi) boxJamEstimasi.classList.remove('hidden');
        if (inputJamEstimasi) inputJamEstimasi.required = true;
        
        if (labelJamEstimasi) {
            labelJamEstimasi.innerText = isTerlambat ? "Estimasi Jam Masuk *" : "Estimasi Jam Pulang *";
        }

        if (boxTglSelesai) boxTglSelesai.classList.add('hidden');
        if (tglSelesai) {
            tglSelesai.required = false;
            if (tglMulai && tglMulai.value) tglSelesai.value = tglMulai.value;
        }
    } else {
        if (boxJamEstimasi) boxJamEstimasi.classList.add('hidden');
        if (inputJamEstimasi) {
            inputJamEstimasi.required = false;
            inputJamEstimasi.value = '';
        }

        if (boxTglSelesai) boxTglSelesai.classList.remove('hidden');
        if (tglSelesai) tglSelesai.required = true;
    }

    // --- ATURAN BUKTI & SYARAT DOKUMEN ---
    const selectedData = leaveTypesData.find(i => i.name === selectedName);
    
    if (selectedData) {
        let pesans = [];

        if (selectedData.requires_file === 1) {
            if(labelBukti) labelBukti.innerHTML = "Lampiran <span class='text-red-500 font-bold'>(WAJIB DIISI)</span>";
            if(inputBukti) {
                inputBukti.dataset.required = "true"; // Penanda penanda custom untuk JS
                inputBukti.removeAttribute('required'); // Hapus required bawaan HTML agar tidak error focus
            }
            if(boxBukti) {
                boxBukti.classList.remove('border-slate-100', 'bg-slate-50');
                boxBukti.classList.add('border-red-300', 'bg-red-50');
            }
        } else {
            if(labelBukti) labelBukti.innerHTML = "Lampiran (Opsional)";
            if(inputBukti) {
                inputBukti.dataset.required = "false";
                inputBukti.removeAttribute('required');
            }
            if(boxBukti) {
                boxBukti.classList.remove('border-red-300', 'bg-red-50');
                boxBukti.classList.add('border-slate-100', 'bg-slate-50');
            }
        }

        if (selectedData.deducts_salary === 1) pesans.push("💰 <b>Potong Gaji:</b> Izin ini bersifat <u>Unpaid Leave</u>.");
        if (selectedData.deducts_quota === 1) pesans.push("📉 <b>Potong Cuti:</b> Saldo cuti tahunan Anda akan berkurang.");

        if (pesans.length > 0 && infoBox) {
            infoBox.innerHTML = pesans.join("<br>");
            infoBox.className = "text-[10px] mt-2 p-2 rounded-lg border transition-all leading-relaxed bg-amber-50 text-amber-700 border-amber-200 animate-pulse";
            infoBox.classList.remove('hidden');
        } else if(infoBox) {
            infoBox.classList.add('hidden');
        }

    } else {
        if(infoBox) infoBox.classList.add('hidden');
        if(labelBukti) labelBukti.innerHTML = "Lampiran (Opsional)";
        if(inputBukti) {
            inputBukti.dataset.required = "false";
            inputBukti.removeAttribute('required');
        }
        if(boxBukti) {
            boxBukti.classList.remove('border-red-300', 'bg-red-50');
            boxBukti.classList.add('border-slate-100', 'bg-slate-50');
        }
    }
}

// 2. FORM IZIN SUBMIT (VALIDASI MANUAL SWEETALERT)
const formIzin = document.getElementById('formIzin');
if (formIzin) {
    formIzin.addEventListener('submit', function(e) {
        e.preventDefault();

        // Validasi Manual Lampiran jika Wajib
        const inputBukti = document.getElementById('inputBukti');
        if (inputBukti && inputBukti.dataset.required === "true") {
            if (!inputBukti.files || inputBukti.files.length === 0) {
                Swal.fire({
                    icon: 'warning',
                    title: 'Lampiran Wajib Diisi',
                    text: 'Harap unggah dokumen / foto bukti untuk jenis izin ini!',
                    confirmButtonColor: '#2563eb'
                });
                return;
            }
        }

        const fd = new FormData(this);
        Swal.fire({ title: 'Mengirim...', didOpen: () => Swal.showLoading() });
        
        fetch('/api/izin', { method: 'POST', body: fd })
            .then(r => r.json())
            .then(d => {
                if (d.status === 'success') {
                    tutupModalIzin();
                    Swal.fire('Terkirim', d.pesan, 'success');
                    this.reset();
                    if (typeof updateFileName === 'function') updateFileName(inputBukti);
                } else {
                    Swal.fire('Gagal', d.pesan, 'error');
                }
            })
            .catch(() => Swal.fire('Error', 'Gagal mengirim data', 'error'));
    });
}


// KOREKSI ABSEN & AUTO FILL
function bukaModalKoreksi(tanggal = '') {
    const modal = document.getElementById('modalKoreksi');
    const form = document.getElementById('formKoreksi');
    if (!modal) return;

    if (form) form.reset();

    const inputTgl = form?.querySelector('input[name="tanggal"]');
    if (inputTgl) {
        inputTgl.value = tanggal || '';
        if (tanggal) {
            autoFillJamAbsen(tanggal);
        } else {
            const jm = document.getElementById('koreksi_jam_masuk');
            const jp = document.getElementById('koreksi_jam_pulang');
            if (jm) jm.value = '';
            if (jp) jp.value = '';
        }
    }

    modal.classList.remove('hidden');
}

function autoFillJamAbsen(tanggal) {
    if (!tanggal) return;

    document.getElementById('loadingMasuk').classList.remove('hidden');
    document.getElementById('loadingPulang').classList.remove('hidden');

    fetch(`/api/get_absen_by_date?tanggal=${tanggal}`)
        .then(res => res.json())
        .then(data => {
            document.getElementById('loadingMasuk').classList.add('hidden');
            document.getElementById('loadingPulang').classList.add('hidden');

            if (data.status === 'success') {
                const inputMasuk = document.getElementById('koreksi_jam_masuk');
                const inputPulang = document.getElementById('koreksi_jam_pulang');
                if (inputMasuk) inputMasuk.value = data.jam_masuk || "";
                if (inputPulang) {
                    inputPulang.value = data.jam_pulang || "";
                    if (data.jam_masuk && !data.jam_pulang) {
                        inputPulang.focus();
                    }
                }
            }
        })
        .catch(err => {
            console.error("Gagal auto-fill:", err);
            document.getElementById('loadingMasuk').classList.add('hidden');
            document.getElementById('loadingPulang').classList.add('hidden');
        });
}

function submitKoreksi(e) {
    e.preventDefault();
    e.stopPropagation();

    const form = document.getElementById('formKoreksi');
    const fd = new FormData(form);

    const fileInput = form.querySelector('input[name="bukti"]');
    if (!fileInput.files || fileInput.files.length === 0) {
        fd.delete('bukti');
    }

    Swal.fire({
        title: 'Mengirim...',
        text: 'Mohon tunggu sebentar',
        allowOutsideClick: false,
        didOpen: () => Swal.showLoading()
    });

    fetch('/api/koreksi', { method: 'POST', body: fd })
    .then(r => r.json())
    .then(d => {
        if(d.status === 'success') {
            document.getElementById('modalKoreksi').classList.add('hidden');
            form.reset();
            Swal.fire('Berhasil!', d.pesan, 'success').then(() => location.reload());
        } else {
            Swal.fire('Gagal', d.pesan, 'error');
        }
    })
    .catch(() => Swal.fire('Error', 'Terjadi kesalahan koneksi', 'error'));
}

// APPROVAL BY ATASAN / SPV
function prosesApproval(id, action) {
    Swal.fire({
        title: action === 'terima' ? 'Terima Izin?' : 'Tolak Izin?',
        icon: 'question',
        showCancelButton: true,
        confirmButtonText: 'Ya',
        cancelButtonText: 'Batal'
    }).then((res) => {
        if (res.isConfirmed) {
            const fd = new FormData();
            fd.append('izin_id', id);
            fd.append('action', action);
            
            Swal.fire({ didOpen: () => Swal.showLoading() });
            fetch('/api/approval', { method: 'POST', body: fd })
                .then(r => r.json())
                .then(d => Swal.fire('Selesai', d.pesan, 'success').then(() => location.reload()));
        }
    });
}

function prosesKoreksi(id, action) {
    const isApprove = (action === 'terima');
    
    Swal.fire({
        title: isApprove ? 'Setujui Revisi?' : 'Tolak Revisi?',
        text: isApprove ? "Data absen lama pada tanggal tersebut akan diganti dengan data baru ini." : "Pengajuan revisi akan ditolak.",
        icon: 'question',
        showCancelButton: true,
        confirmButtonText: isApprove ? 'Ya, Setujui' : 'Ya, Tolak',
        confirmButtonColor: isApprove ? '#10b981' : '#ef4444',
        cancelButtonText: 'Batal'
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
                    Swal.fire('Selesai!', d.pesan, 'success').then(() => location.reload());
                } else {
                    Swal.fire('Gagal', d.pesan, 'error');
                }
            })
            .catch(() => Swal.fire('Error', 'Terjadi kesalahan server', 'error'));
        }
    });
}

// LOAD PUBLIC LEAVE TYPES
document.addEventListener("DOMContentLoaded", () => {
    const selectIzin = document.getElementById('tipeIzin');
    if (selectIzin) {
        fetch('/api/public/leave_types')
            .then(res => res.json())
            .then(res => {
                if (res.status === 'success' && res.data.length > 0) {
                    leaveTypesData = res.data;
                    selectIzin.innerHTML = '<option value="" disabled selected>-- Pilih Jenis Izin --</option>';
                    res.data.forEach(item => {
                        const option = document.createElement('option');
                        option.value = item.name;
                        option.textContent = item.name;
                        selectIzin.appendChild(option);
                    });
                } else {
                    selectIzin.innerHTML = '<option value="" disabled>Gagal memuat data</option>';
                }
            })
            .catch(err => console.error("Error loading leave types:", err));
    }
});