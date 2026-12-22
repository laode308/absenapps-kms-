cat << 'EOF' > fix_jam.py
import os
import shutil
import sqlite3
from datetime import datetime, timedelta

def perbaiki_absensi_aman():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    db_path = os.path.join(base_dir, 'absen.db')

    if not os.path.exists(db_path):
        print(f"[ERROR] File database tidak ditemukan di: {db_path}")
        return

    print("=== TOOLS KOREKSI JAM & STATUS ABSENSI ===")
    default_tgl = datetime.now().strftime("%Y-%m-%d")
    tanggal_target = input(f"1. Tanggal bermasalah [Enter untuk {default_tgl}]: ").strip() or default_tgl

    jam_minimal = input("2. Batas jam awal yang meloncat [Enter untuk 12:00]: ").strip() or "12:00"
    if len(jam_minimal) == 5:
        jam_minimal_full = jam_minimal + ":00"
    else:
        jam_minimal_full = jam_minimal

    selisih_input = input("3. Koreksi jam (misal -7 untuk mundur 7 jam) [Enter untuk -7]: ").strip() or "-7"
    try:
        selisih_jam = int(selisih_input)
    except ValueError:
        print("[ERROR] Koreksi jam harus berupa angka bulat (contoh: -7 atau 7).")
        return

    batas_masuk = input("4. Batas maksimal jam 'On Time' untuk absen Masuk [Enter untuk 08:00]: ").strip() or "08:00"
    if len(batas_masuk) == 5:
        batas_masuk_full = batas_masuk + ":00"
    else:
        batas_masuk_full = batas_masuk

    # Simpan UID/GID asli file DB agar tidak rusak jika dijalankan via root
    stat_awal = os.stat(db_path)

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, user_id, waktu, tipe, status_kehadiran
        FROM absensi
        WHERE date(waktu) = ? AND time(waktu) >= ?
        ORDER BY waktu ASC
    """, (tanggal_target, jam_minimal_full))
    rows = cursor.fetchall()

    if not rows:
        print("\n[INFO] Tidak ditemukan data absensi yang memenuhi kriteria di atas.")
        conn.close()
        return

    print(f"\nDitemukan {len(rows)} data yang akan dikoreksi:")
    print("-" * 82)
    print(f"{'ID':<6} | {'User':<5} | {'Tipe':<7} | {'Waktu Lama -> Baru':<35} | {'Status Lama -> Baru'}")
    print("-" * 82)

    rencana_update = []
    for row_id, user_id, waktu_str, tipe, status_lama in rows:
        dt_lama = datetime.strptime(waktu_str, "%Y-%m-%d %H:%M:%S")
        dt_baru = dt_lama + timedelta(hours=selisih_jam)
        waktu_baru_str = dt_baru.strftime("%Y-%m-%d %H:%M:%S")
        jam_baru_str = dt_baru.strftime("%H:%M:%S")

        # Hitung ulang status khusus untuk absen Masuk
        if str(tipe).lower() == 'masuk':
            status_baru = 'On Time' if jam_baru_str <= batas_masuk_full else 'Terlambat'
        else:
            status_baru = status_lama

        rencana_update.append((waktu_baru_str, status_baru, row_id))
        print(f"{row_id:<6} | {user_id:<5} | {str(tipe):<7} | {waktu_str} -> {jam_baru_str} | {status_lama} -> {status_baru}")

    print("-" * 82)
    konfirmasi = input(f"\nProses backup & update {len(rencana_update)} data di atas? (y/n): ").strip().lower()

    if konfirmasi != 'y':
        print("Dibatalkan. Tidak ada perubahan pada database.")
        conn.close()
        return

    # Backup otomatis dengan menjaga permission file
    timestamp_bak = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = f"{db_path}.bak_{timestamp_bak}"
    shutil.copy2(db_path, backup_path)
    os.chown(backup_path, stat_awal.st_uid, stat_awal.st_gid)
    print(f"[BACKUP] Database dicadangkan ke: {backup_path}")

    try:
        cursor.executemany("""
            UPDATE absensi
            SET waktu = ?, status_kehadiran = ?
            WHERE id = ?
        """, rencana_update)
        conn.commit()
        print(f"[SUKSES] {cursor.rowcount} baris berhasil diperbarui!")
    except Exception as e:
        conn.rollback()
        print(f"[ERROR] Gagal melakukan update, perubahan dibatalkan: {e}")
    finally:
        conn.close()
        # Pastikan ownership absen.db tetap milik user aplikasi (bukan berubah jadi root)
        os.chown(db_path, stat_awal.st_uid, stat_awal.st_gid)

if __name__ == "__main__":
    perbaiki_absensi_aman()
EOF