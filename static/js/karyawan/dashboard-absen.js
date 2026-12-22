// ============================================================
// DASHBOARD ABSEN: KAMERA HUD FUTURISTIK, AI DETEKSI WAJAH & OFFLINE SYNC
// ============================================================

let faceDetectionInterval;
let aiTimeout;
let kameraClockInterval;
let isAiLoaded = false;

// Helper Konversi Base64 Data URL ke Blob (Aman dari Blokir CSP)
function dataURLtoBlob(dataurl) {
    const arr = dataurl.split(',');
    const mime = arr[0].match(/:(.*?);/)[1];
    const bstr = atob(arr[1]);
    let n = bstr.length;
    const u8arr = new Uint8Array(n);
    while (n--) {
        u8arr[n] = bstr.charCodeAt(n);
    }
    return new Blob([u8arr], { type: mime });
}

// Pre-load AI Model
document.addEventListener("DOMContentLoaded", () => {
    if (typeof faceapi !== 'undefined') {
        faceapi.nets.tinyFaceDetector.loadFromUri('/static/models')
            .then(() => {
                isAiLoaded = true;
                console.log("✅ AI Face Detection siap digunakan.");
            })
            .catch(e => console.error("Gagal Pre-load AI:", e));
    }
});

// Helper: Sinkronisasi Jam Real-Time di Header Kamera HUD
function updateKameraClock() {
    const clockEl = document.getElementById('kamera-clock');
    if (!clockEl) return;
    const offset = typeof timeOffset !== 'undefined' ? timeOffset : 0;
    const now = new Date(Date.now() + offset);
    const h = String(now.getHours()).padStart(2, '0');
    const m = String(now.getMinutes()).padStart(2, '0');
    const s = String(now.getSeconds()).padStart(2, '0');
    clockEl.innerText = `${h}:${m}:${s}`;
}

// Helper: Kontrol Visual & Animasi Biometric HUD
function setCameraHudState(state, statusText, hintText = null) {
    const modal = document.getElementById('modalKamera');
    const btnShutter = document.getElementById('btn-capture');
    const dotEl = document.getElementById('ai-status-dot');
    const textEl = document.getElementById('ai-status-text');
    const hintEl = document.getElementById('shutter-hint');

    if (modal) {
        modal.classList.remove('state-scanning', 'state-locked', 'state-manual', 'state-warning');
        modal.classList.add(`state-${state}`);
    }

    if (textEl && statusText) {
        textEl.innerText = statusText;
    }

    if (dotEl) {
        dotEl.style.backgroundColor =
            state === 'locked' ? '#10b981' :
            state === 'manual' ? '#f59e0b' :
            state === 'warning' ? '#f43f5e' : '#38bdf8';
    }

    if (btnShutter) {
        const isReady = (state === 'locked' || state === 'manual');
        btnShutter.disabled = !isReady;
    }

    if (hintEl && hintText) {
        hintEl.innerText = hintText;
    }
}

// BUKA KAMERA & PROSES AI
async function bukaKamera(tipe) {
    tipeAbsenSekarang = tipe;
    const modal = document.getElementById('modalKamera');
    const labelTipe = document.getElementById('kamera-tipe');
    const labelLokasi = document.getElementById('lokasi-nama');
    const video = document.getElementById('video');

    if (modal) modal.classList.remove('hidden');
    if (labelTipe) labelTipe.innerText = "Absen " + tipe;

    setCameraHudState(
        'scanning',
        'Memuat sensor kamera & AI...',
        'Menunggu verifikasi wajah & lokasi GPS'
    );

    if (kameraClockInterval) clearInterval(kameraClockInterval);
    updateKameraClock();
    kameraClockInterval = setInterval(updateKameraClock, 1000);

    // Fallback ke Mode Manual setelah 7 detik jika AI lambat / cahaya minim
    aiTimeout = setTimeout(() => {
        const btnShutter = document.getElementById('btn-capture');
        if (btnShutter && btnShutter.disabled) {
            setCameraHudState(
                'manual',
                'Mode Manual Aktif • Siap Absen',
                'Ketuk tombol kamera di bawah untuk mengambil foto'
            );

            const Toast = Swal.mixin({ toast: true, position: 'top-end', showConfirmButton: false, timer: 2500 });
            Toast.fire({ icon: 'info', title: 'Mode Manual diaktifkan.' });

            if (faceDetectionInterval) clearInterval(faceDetectionInterval);
        }
    }, 7000);

    if (video) {
        video.onplay = () => {
            setCameraHudState(
                'scanning',
                'Posisikan wajah di tengah bingkai...',
                'Memindai biometrik wajah secara otomatis'
            );

            if (faceDetectionInterval) clearInterval(faceDetectionInterval);
            faceDetectionInterval = setInterval(async () => {
                if (!isAiLoaded) return;

                if (modal && modal.classList.contains('state-manual')) {
                    clearInterval(faceDetectionInterval);
                    return;
                }

                try {
                    const detections = await faceapi.detectAllFaces(
                        video,
                        new faceapi.TinyFaceDetectorOptions({ inputSize: 320, scoreThreshold: 0.4 })
                    );

                    if (detections.length === 1) {
                        setCameraHudState(
                            'locked',
                            'Wajah Terverifikasi • Siap Absen',
                            'Ketuk tombol hijau di bawah untuk absen'
                        );
                        clearTimeout(aiTimeout);
                    } else if (detections.length > 1) {
                        setCameraHudState(
                            'warning',
                            'Terdeteksi lebih dari 1 wajah',
                            'Pastikan hanya wajah Anda yang berada di bingkai'
                        );
                    } else {
                        setCameraHudState(
                            'scanning',
                            'Posisikan wajah di tengah bingkai...',
                            'Memindai biometrik wajah secara otomatis'
                        );
                    }
                } catch (e) {
                    console.error("AI Error:", e);
                }
            }, 550);
        };
    }

    try {
        // Gunakan resolusi standar 4:3 (640x480) agar kamera depan Android & iPhone
        // tetap memakai sudut pandang lebar (wide-angle) dan tidak ter-crop/zoom 16:9
        const constraints = {
            video: {
                facingMode: { ideal: "user" },
                width: { ideal: 640 },
                height: { ideal: 480 }
            },
            audio: false
        };
        streamKamera = await navigator.mediaDevices.getUserMedia(constraints);

        // Pastikan tingkat zoom berada di angka minimum (1x) bila didukung perangkat
        const videoTrack = streamKamera.getVideoTracks()[0];
        if (videoTrack && typeof videoTrack.getCapabilities === 'function') {
            const caps = videoTrack.getCapabilities();
            if (caps.zoom && caps.zoom.min !== undefined) {
                await videoTrack.applyConstraints({ advanced: [{ zoom: caps.zoom.min }] }).catch(() => {});
            }
        }

        if (video) {
            video.srcObject = streamKamera;
            await video.play().catch(e => console.warn("Auto-play dicegah browser:", e));
        }
    } catch (err) {
        Swal.fire("Error", "Gagal akses kamera. Periksa izin browser.", "error");
        tutupKamera();
        return;
    }

    async function dapatkanTeksAlamat(lat, long) {
        if (labelLokasi) labelLokasi.innerText = "Melacak nama alamat...";
        try {
            const res = await fetch(`/api/get_address?lat=${lat}&long=${long}`);
            const data = await res.json();
            if (data.status === 'success' && labelLokasi) {
                labelLokasi.innerText = data.address.join(', ');
            } else if (labelLokasi) {
                labelLokasi.innerText = "Titik GPS Terkunci (Siap Absen)";
            }
        } catch (e) {
            if (labelLokasi) labelLokasi.innerText = "Titik GPS Terkunci (Mode Offline)";
        }
    }

    if (currentLat && currentLong) {
        dapatkanTeksAlamat(currentLat, currentLong);
    } else if (labelLokasi) {
        labelLokasi.innerText = "Mencari satelit GPS...";
    }

    if (navigator.geolocation) {
        navigator.geolocation.getCurrentPosition(
            async (p) => {
                currentLat = p.coords.latitude;
                currentLong = p.coords.longitude;
                dapatkanTeksAlamat(currentLat, currentLong);
            },
            (err) => {
                if (!currentLat) {
                    if (labelLokasi) {
                        labelLokasi.innerText = "Gagal Mengunci GPS! Sinyal Lemah.";
                        labelLokasi.classList.add('text-red-400');
                    }
                    Swal.fire("Sinyal GPS Lemah", "Gagal melacak lokasi Anda. Silakan geser ke dekat jendela/area terbuka.", "warning");
                }
            },
            { enableHighAccuracy: true, timeout: 15000, maximumAge: 30000 }
        );
    }
}

function tutupKamera() {
    const modal = document.getElementById('modalKamera');
    const video = document.getElementById('video');
    if (modal) {
        modal.classList.add('hidden');
        modal.classList.remove('state-scanning', 'state-locked', 'state-manual', 'state-warning');
    }
    if (faceDetectionInterval) clearInterval(faceDetectionInterval);
    if (aiTimeout) clearTimeout(aiTimeout);
    if (kameraClockInterval) clearInterval(kameraClockInterval);
    if (streamKamera) {
        streamKamera.getTracks().forEach(track => track.stop());
        streamKamera = null;
    }
    if (video) {
        video.srcObject = null;
    }
}

// CAPTURE FOTO & SUBMIT
function ambilFoto() {
    const isOffline = !navigator.onLine;

    if (!isOffline && (!currentLat || !currentLong)) {
        Swal.fire("GPS Belum Siap", "Tunggu sebentar sampai lokasi terkunci...", "warning");
        return;
    }

    if (isOffline && !currentLat) {
        currentLat = "0";
        currentLong = "0";
    }

    const video = document.getElementById('video');
    const canvas = document.getElementById('canvas');
    if (!video || !canvas) return;

    // Efek flash kamera & getaran haptic singkat
    const flashEl = document.getElementById('camera-flash');
    if (flashEl) {
        flashEl.style.opacity = '0.85';
        setTimeout(() => { flashEl.style.opacity = '0'; }, 140);
    }
    if (navigator.vibrate) {
        navigator.vibrate(35);
    }

    const vWidth = video.videoWidth || 640;
    const vHeight = video.videoHeight || 480;

    const ctx = canvas.getContext('2d');
    const MAX_WIDTH = 800;
    const scale = MAX_WIDTH / vWidth;
    canvas.width = MAX_WIDTH;
    canvas.height = vHeight * scale;

    ctx.translate(canvas.width, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

    const dataURL = canvas.toDataURL('image/jpeg', 0.75);

    setTimeout(() => {
        Swal.fire({
            title: 'Memproses...',
            text: 'Mengirim data kehadiran...',
            allowOutsideClick: false,
            didOpen: () => Swal.showLoading()
        });
        tutupKamera();
        prosesSubmitAbsen(dataURL);
    }, 160);
}

async function prosesSubmitAbsen(fotoBase64) {
    const formData = new FormData();
    formData.append('latitude', currentLat);
    formData.append('longitude', currentLong);
    formData.append('tipe', tipeAbsenSekarang);

    try {
        const blob = dataURLtoBlob(fotoBase64);
        formData.append('foto', blob, 'capture.jpg');

        if (!navigator.onLine) {
            simpanKeOffline(fotoBase64);
            return;
        }

        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 12000);

        const response = await fetch('/api/absen', {
            method: 'POST',
            body: formData,
            signal: controller.signal
        });
        clearTimeout(timeoutId);

        if (!response.ok && response.status !== 400 && response.status !== 401) {
            throw new Error("Server error");
        }

        const data = await response.json();
        if (data.status === 'success') {
            Swal.fire({ title: 'Berhasil!', text: data.pesan, icon: 'success' }).then(() => location.reload());
        } else {
            Swal.fire('Gagal', data.pesan, 'error');
        }

    } catch (error) {
        console.log("Koneksi lambat/terputus, mengalihkan ke mode offline...", error);
        simpanKeOffline(fotoBase64);
    }
}

// STORAGE OFFLINE INDEXEDDB & AUTO SYNC
async function simpanKeOffline(fotoBase64) {
    const timestamp = new Date();
    const strTime = timestamp.getFullYear() + "-" +
                    String(timestamp.getMonth() + 1).padStart(2, '0') + "-" +
                    String(timestamp.getDate()).padStart(2, '0') + " " +
                    String(timestamp.getHours()).padStart(2, '0') + ":" +
                    String(timestamp.getMinutes()).padStart(2, '0') + ":" +
                    String(timestamp.getSeconds()).padStart(2, '0');

    const dataAbsen = {
        id: Date.now(),
        waktu: strTime,
        tipe: tipeAbsenSekarang,
        lat: currentLat,
        long: currentLong,
        foto: fotoBase64
    };

    let antrian = await localforage.getItem('offline_absen') || [];
    antrian.push(dataAbsen);
    await localforage.setItem('offline_absen', antrian);

    if ('serviceWorker' in navigator && 'SyncManager' in window) {
        navigator.serviceWorker.ready.then(function(swRegistration) {
            return swRegistration.sync.register('sync-absen-bg');
        });
    }

    Swal.fire({
        title: 'Sinyal Hilang / Offline',
        text: 'Absen BERHASIL DISIMPAN. Data akan otomatis terkirim saat sinyal kembali.',
        icon: 'warning',
        confirmButtonText: 'Oke, Mengerti'
    }).then(() => location.reload());
}

async function syncDataOffline() {
    const antrian = await localforage.getItem('offline_absen') || [];
    if (antrian.length === 0) return;

    const Toast = Swal.mixin({
        toast: true, position: 'top-end', showConfirmButton: false, timer: 3000, timerProgressBar: true
    });
    Toast.fire({ icon: 'info', title: `Mengupload ${antrian.length} data offline...` });

    let sisaAntrian = [];
    for (let item of antrian) {
        try {
            const formData = new FormData();
            formData.append('latitude', item.lat);
            formData.append('longitude', item.long);
            formData.append('tipe', item.tipe);
            formData.append('is_offline', 'true');
            formData.append('created_at', item.waktu);

            const blob = dataURLtoBlob(item.foto);
            formData.append('foto', blob, `offline_${item.id}.jpg`);

            const res = await fetch('/api/absen', { method: 'POST', body: formData });
            const result = await res.json();

            if (result.status !== 'success' && result.pesan.includes("Gagal")) {
                console.log("Gagal sync item:", result.pesan);
            }
        } catch (err) {
            sisaAntrian.push(item);
        }
    }

    await localforage.setItem('offline_absen', sisaAntrian);
    if (sisaAntrian.length === 0) {
        Toast.fire({ icon: 'success', title: 'Semua data offline berhasil disinkronisasi!' });
        setTimeout(() => location.reload(), 2000);
    }
}

// ABSEN DARURAT
async function absenDarurat(tipe) {
    if (!currentLat || !currentLong) {
        Swal.fire("GPS Belum Siap", "Sistem sedang mencari lokasi Anda. Tunggu sebentar...", "warning");
        return;
    }

    const officeLat = parseFloat(document.getElementById('userOfficeLat')?.value || 0);
    const officeLong = parseFloat(document.getElementById('userOfficeLong')?.value || 0);
    const officeRadius = parseFloat(document.getElementById('userOfficeRadius')?.value || 50);

    let teksJarak = "";
    if (officeLat !== 0 && officeLong !== 0) {
        const R = 6371e3;
        const p1 = currentLat * Math.PI / 180;
        const p2 = officeLat * Math.PI / 180;
        const dp = (officeLat - currentLat) * Math.PI / 180;
        const dl = (officeLong - currentLong) * Math.PI / 180;

        const a = Math.sin(dp / 2) * Math.sin(dp / 2) +
                  Math.cos(p1) * Math.cos(p2) *
                  Math.sin(dl / 2) * Math.sin(dl / 2);
        const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
        const jarakMeter = Math.round(R * c);

        if (jarakMeter <= officeRadius) {
            teksJarak = `<br><span class="text-emerald-600 font-bold text-[10px] mt-1.5 block">✅ Berada di dalam radius kantor (${jarakMeter} meter)</span>`;
        } else {
            teksJarak = `<br><span class="text-red-500 font-bold text-[10px] mt-1.5 block">⚠️ Di luar radius kantor (Berjarak ${jarakMeter} meter)</span>`;
        }
    }

    Swal.fire({
        title: 'Mendapatkan Lokasi...',
        text: 'Mohon tunggu sebentar',
        allowOutsideClick: false,
        didOpen: () => Swal.showLoading()
    });

    let teksLokasi = `Koordinat: ${currentLat}, ${currentLong}`;
    try {
        const res = await fetch(`/api/get_address?lat=${currentLat}&long=${currentLong}`);
        const data = await res.json();
        if (data.status === 'success') teksLokasi = data.address.join(', ');
    } catch (e) {
        console.log("Mode Offline alamat");
    }

    Swal.fire({
        title: `Absen Darurat (${tipe})`,
        html: `
            <div class="text-sm text-slate-600 mb-4 leading-relaxed">
                Gunakan fitur ini HANYA JIKA PC/HP tidak mendukung kamera.
            </div>
            <div class="bg-blue-50 border border-blue-100 p-3 rounded-xl text-left mb-2 shadow-inner">
                <p class="text-[10px] font-bold text-blue-500 uppercase mb-1 flex items-center gap-1">📍 Laporan Posisi GPS Anda</p>
                <p class="text-xs text-blue-800 font-medium leading-relaxed">${teksLokasi}</p>
                ${teksJarak}
            </div>
        `,
        input: 'text',
        inputPlaceholder: 'Ketik alasan... (Misal: PC tidak ada webcam)',
        icon: 'warning',
        showCancelButton: true,
        confirmButtonText: 'Kirim Pengajuan',
        cancelButtonText: 'Batal',
        inputValidator: (val) => { if (!val) return 'Alasan wajib diisi!'; }
    }).then((result) => {
        if (result.isConfirmed) {
            Swal.fire({ title: 'Mengirim...', didOpen: () => Swal.showLoading() });

            const fd = new FormData();
            fd.append('tipe', tipe);
            fd.append('alasan', result.value);
            fd.append('latitude', currentLat);
            fd.append('longitude', currentLong);

            fetch('/api/absen_darurat', { method: 'POST', body: fd })
                .then(r => r.json())
                .then(d => {
                    if (d.status === 'success') {
                        Swal.fire('Terkirim!', d.pesan, 'success').then(() => location.reload());
                    } else {
                        Swal.fire('Gagal', d.pesan, 'error');
                    }
                })
                .catch(() => Swal.fire('Error', 'Terjadi kesalahan koneksi', 'error'));
        }
    });
}

window.addEventListener('online', syncDataOffline);
document.addEventListener('DOMContentLoaded', syncDataOffline);