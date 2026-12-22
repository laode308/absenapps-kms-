from fastapi import APIRouter, Request, Form, UploadFile, File, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.concurrency import run_in_threadpool
from config import templates, UPLOAD_DIR, WIB
from database import get_db_connection, get_cuti_bersama_map
from security import get_current_user, get_password_hash, pwd_context
from utils import (
    get_wib_now,
    check_and_reset_quota,
    send_notification_email,
    create_email_token,
    resolve_user_schedule,
    HARI_NAMA_FULL,
)

import calendar
import holidays
from datetime import datetime, date, timedelta
import os
import math
import io
import magic
from PIL import Image


router = APIRouter()

# --- Helper Function: Proses Gambar di Background ---
def proses_dan_simpan_gambar(image_bytes, save_path, size=(800, 800), quality=70):
    img = Image.open(io.BytesIO(image_bytes))
    if img.mode in ("RGBA", "P"):
        img = img.convert("RGB")
    img.thumbnail(size)
    img.save(save_path, quality=quality)

def simpan_file_biasa(file_bytes, save_path):
    with open(save_path, "wb") as f:
        f.write(file_bytes)

# --- Helper Function: Hitung Jarak (Haversine Formula) ---
def hitung_jarak(lat1, lon1, lat2, lon2):
    R = 6371000  # Radius bumi dalam meter
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = math.sin(delta_phi / 2.0) ** 2 + \
        math.cos(phi1) * math.cos(phi2) * \
        math.sin(delta_lambda / 2.0) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    meters = R * c
    return meters


@router.get("/dashboard")
async def dashboard_page(request: Request):
    check_and_reset_quota()
    # 1. Cek Sesi & Role
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/auth/login")
    if user['role'] in ['admin', 'super_admin', 'client_admin']:
        return RedirectResponse(url="/admin")

    conn = get_db_connection()
    try:
        # 2. Ambil Data User & Setting Lokasi
        u_det = conn.execute("SELECT * FROM users WHERE id = ?", (user['id'],)).fetchone()
        if not u_det:
            return RedirectResponse(url="/auth/logout")

        b_id = u_det['branch_id'] if u_det['branch_id'] else 1
        branch = conn.execute("SELECT latitude, longitude, radius FROM branches WHERE id=?", (b_id,)).fetchone()

        if branch:
            office_lat = branch['latitude']
            office_long = branch['longitude']
            office_radius = branch['radius']
        else:
            office_lat, office_long, office_radius = 0.0, 0.0, 50

        # 3. Cek Hari Libur & Status Cuti
        wib_now = get_wib_now()
        hari_ini = wib_now.strftime("%Y-%m-%d")
        today_date = wib_now.date()

        libur_nasional = holidays.ID()
        cuti_bersama_map = get_cuti_bersama_map(conn, today_date.year)
        is_holiday = (today_date in libur_nasional) or (hari_ini in cuti_bersama_map)
        if today_date in libur_nasional:
            holiday_name = libur_nasional.get(today_date)
        elif hari_ini in cuti_bersama_map:
            holiday_name = f"Cuti Bersama: {cuti_bersama_map[hari_ini]}"
        else:
            holiday_name = ""

        # Cek Weekend
        if today_date.weekday() >= 5 and not is_holiday:
            is_holiday = True
            holiday_name = "Akhir Pekan"

        # Cek Status Cuti / Izin (Approved)
        status_cuti = None
        status_izin_parsial = None

        cek_cuti = conn.execute("""
            SELECT tipe, keterangan, jam_estimasi FROM izin
            WHERE user_id = ? AND status = 'Approved'
            AND ? BETWEEN tanggal_mulai AND tanggal_selesai
        """, (user['id'], hari_ini)).fetchall()

        for c in cek_cuti:
            tipe_lower = (c['tipe'] or '').lower()
            if 'terlambat' in tipe_lower or 'pulang cepat' in tipe_lower:
                status_izin_parsial = dict(c)
            else:
                status_cuti = dict(c)

        # 4. Resolusi Jadwal Efektif (Template Custom vs Jadwal Standar) & Status Absen
        sched = resolve_user_schedule(u_det, today_date, conn)
        active_shift_start = sched["shift_start"]
        active_shift_end = sched["shift_end"]
        is_dinamis = sched["is_dinamis"]
        is_overnight = sched["is_overnight"]

        status_absen = "belum_absen"
        jam_masuk = "-"
        jam_pulang = "-"
        is_late = False
        late_m = 0
        is_early = False
        early_m = 0

        if is_dinamis or is_overnight:
            # A. LOGIKA SHIFT DINAMIS / NOC / LINTAS HARI (SESSION-BASED)
            absen_terakhir = conn.execute("""
                SELECT tipe, waktu FROM absensi
                WHERE user_id=? ORDER BY waktu DESC, id DESC LIMIT 2
            """, (user['id'],)).fetchall()

            wib_now_naive = wib_now.replace(tzinfo=None)

            if absen_terakhir:
                latest = absen_terakhir[0]

                if latest['tipe'] == 'Masuk':
                    waktu_masuk_dt = datetime.strptime(latest['waktu'], "%Y-%m-%d %H:%M:%S")
                    waktu_berjalan = (wib_now_naive - waktu_masuk_dt).total_seconds()

                    if 0 <= waktu_berjalan <= 57600:  # Sesi aktif maks 16 Jam
                        status_absen = "sudah_masuk"
                        jam_masuk = latest['waktu'].split(" ")[1][:5]
                        if active_shift_start and not is_dinamis:
                            try:
                                sched_masuk = resolve_user_schedule(u_det, waktu_masuk_dt.date(), conn)
                                s_start_ref = sched_masuk["shift_start"]
                                if s_start_ref and jam_masuk > s_start_ref:
                                    is_late = True
                                    late_m = int((datetime.strptime(jam_masuk, "%H:%M") - datetime.strptime(s_start_ref, "%H:%M")).total_seconds() / 60)
                            except Exception:
                                pass
                    else:
                        status_absen = "belum_absen"

                elif latest['tipe'] == 'Pulang':
                    waktu_pulang_dt = datetime.strptime(latest['waktu'], "%Y-%m-%d %H:%M:%S")
                    has_valid_masuk = len(absen_terakhir) > 1 and absen_terakhir[1]['tipe'] == 'Masuk'

                    if has_valid_masuk:
                        waktu_masuk_dt = datetime.strptime(absen_terakhir[1]['waktu'], "%Y-%m-%d %H:%M:%S")
                        if waktu_pulang_dt < waktu_masuk_dt:
                            waktu_pulang_dt += timedelta(days=1)

                        selisih_pulang = (wib_now_naive - waktu_pulang_dt).total_seconds()
                        # Reset otomatis ke 'belum_absen' bila sudah memasuki pagi hari berikutnya (>= 05:00)
                        # atau jeda sudah > 6 jam (21600 detik) sejak absen pulang
                        sudah_hari_baru_pagi = (waktu_pulang_dt.date() < today_date and wib_now_naive.hour >= 5)

                        if not sudah_hari_baru_pagi and 0 <= selisih_pulang <= 21600:
                            status_absen = "sudah_selesai"
                            jam_masuk = absen_terakhir[1]['waktu'].split(" ")[1][:5]
                            jam_pulang = latest['waktu'].split(" ")[1][:5]
        else:
            # B. LOGIKA KARYAWAN REGULER (BERDASARKAN KALENDER HARIAN)
            absen_today = conn.execute(
                "SELECT tipe, waktu FROM absensi WHERE user_id=? AND date(waktu)=?",
                (user['id'], hari_ini)
            ).fetchall()

            for row in absen_today:
                jam = row['waktu'].split(" ")[1][:5]
                if row['tipe'] == "Masuk":
                    status_absen = "sudah_masuk"
                    jam_masuk = jam
                    if active_shift_start:
                        try:
                            if datetime.strptime(jam, "%H:%M") > datetime.strptime(active_shift_start, "%H:%M"):
                                is_late = True
                                late_m = int((datetime.strptime(jam, "%H:%M") - datetime.strptime(active_shift_start, "%H:%M")).total_seconds() / 60)
                        except Exception:
                            pass
                elif row['tipe'] == "Pulang":
                    status_absen = "sudah_selesai"
                    jam_pulang = jam
                    if active_shift_end:
                        try:
                            if datetime.strptime(jam, "%H:%M") < datetime.strptime(active_shift_end, "%H:%M"):
                                is_early = True
                                early_m = int((datetime.strptime(active_shift_end, "%H:%M") - datetime.strptime(jam, "%H:%M")).total_seconds() / 60)
                        except Exception:
                            pass

        # Susun rincian jam per hari jika memakai Template Jadwal Custom
        schedule_daily_list = []
        if sched["daily_config"] and not is_dinamis:
            for i in range(7):
                d_cfg = sched["daily_config"].get(str(i), {})
                if d_cfg.get("active"):
                    schedule_daily_list.append({
                        "hari": HARI_NAMA_FULL[i],
                        "jam": f"{d_cfg.get('start', '08:00')} - {d_cfg.get('end', '17:00')}"
                    })

        # 5. History Logs (10 Terakhir)
        history_absen = conn.execute("SELECT * FROM absensi WHERE user_id=? ORDER BY waktu DESC LIMIT 10", (user['id'],)).fetchall()

        # 6. Riwayat Status (Gabungan Izin & Koreksi)
        query_riwayat = """
            SELECT
                id, tipe, status,
                tanggal_mulai as tanggal,
                tanggal_selesai,
                keterangan,
                'Pengajuan Izin' as label,
                bukti_path,
                NULL as jam_masuk,
                NULL as jam_pulang,
                created_at
            FROM izin WHERE user_id = ?

            UNION ALL

            SELECT
                id, 'Koreksi Absen' as tipe, status,
                tanggal,
                NULL as tanggal_selesai,
                alasan as keterangan,
                'Request Koreksi' as label,
                bukti_path,
                jam_masuk_baru as jam_masuk,
                jam_pulang_baru as jam_pulang,
                created_at
            FROM koreksi_absen WHERE user_id = ?

            ORDER BY created_at DESC LIMIT 20
        """
        riwayat_gabungan = conn.execute(query_riwayat, (user['id'], user['id'])).fetchall()

        # 7. Approval List (Khusus Atasan)
        approval_list = []
        if u_det['role'] in ['supervisor', 'manager', 'director']:
            filter_sql = ""
            params_base = [user['id']]

            if u_det['role'] == 'supervisor':
                filter_sql = "AND (u.supervisor_id = ? OR (u.role = 'employee' AND u.department LIKE ? AND u.supervisor_id IS NULL))"
                params_base.append(f"%{u_det['department']}%")
            elif u_det['role'] == 'manager':
                filter_sql = "AND (u.supervisor_id = ? OR (u.role = 'supervisor' AND u.department LIKE ? AND u.supervisor_id IS NULL))"
                params_base.append(f"%{u_det['department']}%")
            elif u_det['role'] == 'director':
                filter_sql = "AND (u.supervisor_id = ? OR (u.role = 'manager' AND u.supervisor_id IS NULL))"

            query_approval = f"""
                SELECT
                    i.id, 'Izin' as jenis, i.tipe as sub_tipe,
                    i.tanggal_mulai as tanggal, i.keterangan, i.bukti_path,
                    u.full_name as nama, u.profile_pic, u.department,
                    NULL as jam_masuk, NULL as jam_pulang, i.created_at
                FROM izin i
                JOIN users u ON i.user_id = u.id
                WHERE i.status = 'Pending' {filter_sql}

                UNION ALL

                SELECT
                    k.id, 'Koreksi' as jenis, 'Absen' as sub_tipe,
                    k.tanggal, k.alasan as keterangan, k.bukti_path,
                    u.full_name as nama, u.profile_pic, u.department,
                    k.jam_masuk_baru as jam_masuk, k.jam_pulang_baru as jam_pulang, k.created_at
                FROM koreksi_absen k
                JOIN users u ON k.user_id = u.id
                WHERE k.status = 'Pending' {filter_sql}

                UNION ALL

                SELECT
                    d.id, 'Darurat' as jenis, d.tipe as sub_tipe,
                    DATE(d.waktu) as tanggal, d.alasan as keterangan, NULL as bukti_path,
                    u.full_name as nama, u.profile_pic, u.department,
                    CASE WHEN d.tipe='Masuk' THEN STRFTIME('%H:%M', d.waktu) ELSE NULL END as jam_masuk,
                    CASE WHEN d.tipe='Pulang' THEN STRFTIME('%H:%M', d.waktu) ELSE NULL END as jam_pulang, d.created_at
                FROM absen_darurat d
                JOIN users u ON d.user_id = u.id
                WHERE d.status = 'Pending' {filter_sql}

                ORDER BY created_at DESC
            """

            try:
                full_params = params_base + params_base + params_base
                raw_rows = conn.execute(query_approval, full_params).fetchall()

                for row in raw_rows:
                    item = dict(row)
                    path = item.get('bukti_path')
                    if path:
                        if path.startswith('IZIN_') and '/' not in path:
                            item['bukti_path'] = f"izin/{path}"
                        elif path.startswith('KOREKSI_') and '/' not in path:
                            item['bukti_path'] = f"bukti_koreksi/{path}"
                    approval_list.append(item)
            except Exception as e:
                print(f"Approval Error: {e}")

        # 8. Deteksi Lupa Absen Pulang (30 Hari Kebelakang)
        batas_30_hari = (today_date - timedelta(days=30)).strftime("%Y-%m-%d")
        active_shift_date = None
        if (is_dinamis or is_overnight) and status_absen == "sudah_masuk":
            last_in = conn.execute(
                "SELECT date(waktu) as tgl FROM absensi WHERE user_id = ? AND tipe = 'Masuk' ORDER BY waktu DESC, id DESC LIMIT 1",
                (user['id'],)
            ).fetchone()
            if last_in:
                active_shift_date = last_in['tgl']

        rows_lupa = conn.execute("""
            SELECT date(a_in.waktu) as tgl, MIN(STRFTIME('%H:%M', a_in.waktu)) as jam_masuk
            FROM absensi a_in
            WHERE a_in.user_id = ?
              AND a_in.tipe = 'Masuk'
              AND date(a_in.waktu) >= ?
              AND date(a_in.waktu) < ?
              AND NOT EXISTS (
                  SELECT 1 FROM absensi a_out
                  WHERE a_out.user_id = a_in.user_id
                    AND date(a_out.waktu) = date(a_in.waktu)
                    AND a_out.tipe = 'Pulang'
              )
              AND NOT EXISTS (
                  SELECT 1 FROM koreksi_absen k
                  WHERE k.user_id = a_in.user_id
                    AND k.tanggal = date(a_in.waktu)
                    AND k.status IN ('Pending', 'Approved')
              )
            GROUP BY date(a_in.waktu)
            ORDER BY date(a_in.waktu) DESC
        """, (user['id'], batas_30_hari, hari_ini)).fetchall()

        lupa_pulang_list = []
        for r in rows_lupa:
            tgl_cek = r['tgl']
            if active_shift_date and tgl_cek == active_shift_date:
                continue
            try:
                tgl_cantik = datetime.strptime(tgl_cek, "%Y-%m-%d").strftime("%d %b %Y")
            except Exception:
                tgl_cantik = tgl_cek
            lupa_pulang_list.append({
                "tanggal": tgl_cek,
                "tanggal_label": tgl_cantik,
                "jam_masuk": r['jam_masuk'] or "--:--"
            })

        lupa_pulang_kemarin = len(lupa_pulang_list) > 0
        tanggal_lupa_pulang = lupa_pulang_list[0]["tanggal"] if lupa_pulang_kemarin else ""
        tanggal_lupa_pulang_label = lupa_pulang_list[0]["tanggal_label"] if lupa_pulang_kemarin else ""
        jam_masuk_lupa_pulang = lupa_pulang_list[0]["jam_masuk"] if lupa_pulang_kemarin else ""
        pesan_lupa_pulang = (
            f"Kamu lupa absen pulang pada {len(lupa_pulang_list)} hari dalam 30 hari terakhir. Segera ajukan Koreksi Absen!"
            if lupa_pulang_kemarin else ""
        )

        u_dict = dict(u_det)
        return templates.TemplateResponse("dashboard.html", {
            "request": request,
            # Profil
            "user_name": u_det['full_name'], "user_role": u_det['role'], "user_pos": u_det['position'],
            "user_dept": u_det['department'], "user_nik": u_det['employee_id'], "user_status": u_det['status_karyawan'],
            "nik_perusahaan": u_dict.get('nik_perusahaan') or '-',
            "leave_balance": u_det['leave_balance'], "correction_quota": u_det['correction_quota'],
            "join_date": u_det['join_date'], "user_email": u_det['email'],
            "bpjs_kes": u_dict.get('bpjs_kesehatan', ''),
            "bpjs_tk": u_dict.get('bpjs_ketenagakerjaan', ''),
            # Lokasi
            "office_lat": str(office_lat),
            "office_long": str(office_long),
            "office_radius": str(office_radius),
            # Status Absen & Jadwal
            "status_cuti": status_cuti, "status_izin_parsial": status_izin_parsial, "status_absen": status_absen,
            "jam_masuk": jam_masuk, "jam_pulang": jam_pulang,
            "is_late": is_late, "late_minutes": late_m, "is_early": is_early, "early_minutes": early_m,
            "work_days": u_det['work_days'] or sched["schedule_name"],
            "is_dinamis": is_dinamis,
            "schedule_daily_list": schedule_daily_list,
            "shift_start": active_shift_start if active_shift_start else "Bebas",
            "shift_end": active_shift_end if active_shift_end else "Bebas",
            "shift_start_ori": None if is_dinamis else (active_shift_start or u_det['shift_start']),
            "shift_end_ori": None if is_dinamis else (active_shift_end or u_det['shift_end']),
            "shift_start_sabtu": u_dict.get('shift_start_sabtu') or '-',
            "shift_end_sabtu": u_dict.get('shift_end_sabtu') or '-',
            # Data List
            "history_absen": history_absen,
            "riwayat_izin": riwayat_gabungan,
            "approval_list": approval_list,
            # Lainnya
            "lupa_pulang": lupa_pulang_kemarin,
            "lupa_pulang_list": lupa_pulang_list,
            "tanggal_lupa_pulang": tanggal_lupa_pulang,
            "tanggal_lupa_pulang_label": tanggal_lupa_pulang_label,
            "jam_masuk_lupa_pulang": jam_masuk_lupa_pulang,
            "pesan_lupa_pulang": pesan_lupa_pulang,
            "pesan_lupa_pulang": pesan_lupa_pulang,
            "is_holiday": is_holiday, "holiday_name": holiday_name,
            "server_time": wib_now.strftime("%Y-%m-%d %H:%M:%S")
        })
    finally:
        conn.close()


@router.post("/api/absen")
async def submit_absen(
    request: Request,
    latitude: str = Form(...),
    longitude: str = Form(...),
    tipe: str = Form(...),
    foto: UploadFile = File(...),
    created_at: str = Form(None),
    is_offline: str = Form(None)
):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"status": "error", "pesan": "Session expired", "redirect": "/"}, 401)

    # --- 1. VALIDASI FILE IMAGE (SECURITY) ---
    file_header = await foto.read(2048)
    await foto.seek(0)

    mime_type = magic.from_buffer(file_header, mime=True)
    if mime_type not in ["image/jpeg", "image/png"]:
        return JSONResponse({"status": "error", "pesan": "File tidak valid! Harap upload foto asli (JPG/PNG)."})

    conn = get_db_connection()
    try:
        # --- 2. TENTUKAN WAKTU ABSEN (PENTING UNTUK OFFLINE) ---
        if is_offline == 'true' and created_at:
            try:
                datetime.strptime(created_at, "%Y-%m-%d %H:%M:%S")
                waktu_input = created_at
            except ValueError:
                waktu_input = get_wib_now().strftime("%Y-%m-%d %H:%M:%S")
        else:
            waktu_input = get_wib_now().strftime("%Y-%m-%d %H:%M:%S")

        dt_input = datetime.strptime(waktu_input, "%Y-%m-%d %H:%M:%S")
        tanggal_absen = dt_input.strftime("%Y-%m-%d")
        jam_absen = dt_input.time()

        # --- AMBIL INFO USER & RESOLUSI JADWAL ---
        u_dat = conn.execute(
            "SELECT shift_start, shift_end, work_days, shift_start_sabtu, shift_end_sabtu, schedule_id, branch_id, use_radius FROM users WHERE id=?",
            (user['id'],)
        ).fetchone()
        sched = resolve_user_schedule(u_dat, dt_input.date(), conn)
        is_dinamis = sched["is_dinamis"]
        is_overnight = sched["is_overnight"]

        is_radius_active = u_dat['use_radius'] if u_dat['use_radius'] is not None else 1

        # --- 3. CEK RADIUS KANTOR (MULTI-BRANCH) ---
        if is_radius_active == 1:
            try:
                b_id = u_dat['branch_id'] if u_dat['branch_id'] else 1
                branch = conn.execute("SELECT name, latitude, longitude, radius FROM branches WHERE id=?", (b_id,)).fetchone()

                if not branch:
                    return JSONResponse({"status": "error", "pesan": "Error: Data cabang tidak ditemukan di database."})

                office_lat = float(branch['latitude'])
                office_long = float(branch['longitude'])
                office_radius = float(branch['radius'])
                branch_name = branch['name']

                distance = hitung_jarak(float(latitude), float(longitude), office_lat, office_long)

                if distance > office_radius:
                    return JSONResponse({
                        "status": "error",
                        "pesan": f"Anda berada di luar jangkauan {branch_name}! Jarak Anda: {int(distance)}m (Maksimal: {int(office_radius)}m)"
                    })
            except Exception as e:
                return JSONResponse({"status": "error", "pesan": f"Gagal memvalidasi lokasi cabang: {e}"})

        # --- 4. CEK DUPLIKAT & LOGIKA SHIFT PINTAR (LINTAS HARI) ---
        if is_dinamis or is_overnight:
            last_absen = conn.execute(
                "SELECT tipe, waktu FROM absensi WHERE user_id = ? ORDER BY waktu DESC, id DESC LIMIT 1",
                (user['id'],)
            ).fetchone()

            if tipe == "Masuk":
                if last_absen and last_absen['tipe'] == 'Masuk':
                    waktu_masuk_terakhir = datetime.strptime(last_absen['waktu'], "%Y-%m-%d %H:%M:%S")
                    if (dt_input.replace(tzinfo=None) - waktu_masuk_terakhir).total_seconds() <= 57600:
                        return JSONResponse({"status": "error", "pesan": "Anda belum melakukan absen Pulang dari shift sebelumnya!"})

            elif tipe == "Pulang":
                if not last_absen or last_absen['tipe'] != 'Masuk':
                    return JSONResponse({"status": "error", "pesan": "Anda belum melakukan absen Masuk!"})

                waktu_masuk_terakhir = datetime.strptime(last_absen['waktu'], "%Y-%m-%d %H:%M:%S")

                if (dt_input.replace(tzinfo=None) - waktu_masuk_terakhir).total_seconds() <= 86400:
                    tanggal_absen = waktu_masuk_terakhir.strftime("%Y-%m-%d")
                    waktu_input = f"{tanggal_absen} {jam_absen}"
                    sched = resolve_user_schedule(u_dat, waktu_masuk_terakhir.date(), conn)
                else:
                    return JSONResponse({"status": "error", "pesan": "Sesi shift sudah lewat 24 jam. Harap gunakan Koreksi Absen."})
        else:
            cek = conn.execute("SELECT tipe FROM absensi WHERE user_id = ? AND date(waktu) = ?", (user['id'], tanggal_absen)).fetchall()
            tipe_ada = [r['tipe'] for r in cek]

            if tipe == "Masuk" and "Masuk" in tipe_ada:
                if is_offline == 'true':
                    return JSONResponse({"status": "success", "pesan": "Data sudah ada (Sync Skipped)."})
                return JSONResponse({"status": "error", "pesan": "Sudah absen masuk hari tersebut!"})

            if tipe == "Pulang":
                if "Masuk" not in tipe_ada:
                    return JSONResponse({"status": "error", "pesan": "Belum absen masuk hari ini!"})
                if "Pulang" in tipe_ada:
                    if is_offline == 'true':
                        return JSONResponse({"status": "success", "pesan": "Data sudah ada (Sync Skipped)."})
                    return JSONResponse({"status": "error", "pesan": "Sudah absen pulang hari tersebut!"})

        # --- 5. CEK STATUS TERLAMBAT ---
        st = "On Time"
        active_shift_start = sched["shift_start"]
        active_shift_end = sched["shift_end"]

        if tipe == "Masuk" and active_shift_start:
            jam_absen_str = jam_absen.strftime("%H:%M")
            if jam_absen_str > active_shift_start:
                st = "Terlambat"

        elif tipe == "Pulang" and active_shift_end and not sched["is_overnight"]:
            jam_absen_str = jam_absen.strftime("%H:%M")
            if jam_absen_str < active_shift_end:
                st = "Pulang Awal"

        # --- 6. SIMPAN FOTO ---
        fname = f"ABSEN_{user['username']}_{tipe}_{get_wib_now().strftime('%Y%m%d_%H%M%S')}.jpg"

        save_path = os.path.join(UPLOAD_DIR, "absen")
        if not os.path.exists(save_path):
            os.makedirs(save_path)

        full_path = os.path.join(save_path, fname)
        image_bytes = await foto.read()
        await run_in_threadpool(proses_dan_simpan_gambar, image_bytes, full_path, size=(800, 800), quality=70)

        db_filename = f"absen/{fname}"

        # --- 7. INSERT KE DATABASE ---
        conn.execute(
            "INSERT INTO absensi (user_id, waktu, latitude, longitude, foto_path, tipe, status_kehadiran) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user['id'], waktu_input, latitude, longitude, db_filename, tipe, st)
        )
        conn.commit()

        return JSONResponse({
            "status": "success",
            "waktu": waktu_input.split(" ")[1][:5],
            "pesan": f"Absen {tipe} Berhasil!"
        })

    except Exception as e:
        print(f"Error Submit Absen: {e}")
        return JSONResponse({"status": "error", "pesan": f"Terjadi kesalahan sistem: {str(e)}"}, status_code=500)

    finally:
        conn.close()


@router.post("/api/izin")
async def submit_izin(
    request: Request,
    background_tasks: BackgroundTasks,
    tipe: str = Form(...),
    mulai: str = Form(...),
    selesai: str = Form(None),
    keterangan: str = Form(...),
    bukti: UploadFile = File(None),
    jam_estimasi: str = Form(None)
):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"status": "error"}, 401)

    if not selesai or selesai.strip() == "":
        selesai = mulai

    # 1. Proses Upload Bukti (Jika Ada)
    fname = None
    if bukti and bukti.filename:
        file_header = await bukti.read(2048)
        await bukti.seek(0)

        mime_type = magic.from_buffer(file_header, mime=True)
        allowed_mimes = ["image/jpeg", "image/png", "application/pdf"]

        if mime_type not in allowed_mimes:
            return JSONResponse({"status": "error", "pesan": "Format file tidak diizinkan! Gunakan PDF atau Foto."})

        ext = bukti.filename.split('.')[-1]
        if mime_type == "application/pdf" and ext.lower() != "pdf":
            return JSONResponse({"status": "error", "pesan": "Ekstensi file tidak sesuai isinya."})

        fname = f"IZIN_{user['username']}_{get_wib_now().strftime('%Y%m%d_%H%M%S')}.{ext}"

        save_path = os.path.join(UPLOAD_DIR, "izin")
        if not os.path.exists(save_path):
            os.makedirs(save_path)

        with open(os.path.join(save_path, fname), "wb") as f:
            f.write(await bukti.read())

    conn = get_db_connection()

    try:
        s_date_val = datetime.strptime(mulai, "%Y-%m-%d").date()
        e_date_val = datetime.strptime(selesai, "%Y-%m-%d").date()
        if s_date_val > e_date_val:
            return JSONResponse({
                "status": "error",
                "pesan": "Gagal! Tanggal selesai tidak boleh lebih awal dari tanggal mulai."
            })

        # Validasi blokir izin terlambat / pulang cepat jika log absensi sudah ada
        st_lower = tipe.lower()
        if 'terlambat' in st_lower or 'pulang cepat' in st_lower:
            absen_existing = conn.execute(
                "SELECT tipe FROM absensi WHERE user_id = ? AND date(waktu) = ?",
                (user['id'], mulai)
            ).fetchall()

            tipes_ada = [a['tipe'] for a in absen_existing]

            if 'terlambat' in st_lower and 'Masuk' in tipes_ada:
                return JSONResponse({
                    "status": "error",
                    "pesan": "Gagal! Anda sudah melakukan Absen Masuk pada tanggal tersebut. Silakan gunakan fitur Koreksi Absen jika ingin merevisi jam."
                })

            if 'pulang cepat' in st_lower and 'Pulang' in tipes_ada:
                return JSONResponse({
                    "status": "error",
                    "pesan": "Gagal! Anda sudah melakukan Absen Pulang pada tanggal tersebut. Silakan gunakan fitur Koreksi Absen jika ingin merevisi jam."
                })

        # Cek Kuota Cuti Sebelum Menyimpan
        tipe_rule = conn.execute("SELECT deducts_quota FROM leave_types WHERE name = ?", (tipe,)).fetchone()
        if tipe_rule and tipe_rule['deducts_quota'] == 1:
            s_date = datetime.strptime(mulai, "%Y-%m-%d").date()
            e_date = datetime.strptime(selesai, "%Y-%m-%d").date()

            libur_nasional = holidays.ID()
            jumlah_potong = 0
            curr = s_date

            while curr <= e_date:
                if curr.weekday() < 5 and curr not in libur_nasional:
                    jumlah_potong += 1
                curr += timedelta(days=1)

            if jumlah_potong > 0:
                user_data = conn.execute("SELECT leave_balance FROM users WHERE id = ?", (user['id'],)).fetchone()
                if user_data['leave_balance'] < jumlah_potong:
                    return JSONResponse({
                        "status": "error",
                        "pesan": f"Gagal! Saldo cuti Anda tidak mencukupi. Sisa: {user_data['leave_balance']} hari, Pengajuan: {jumlah_potong} hari."
                    })

        # Simpan ke Database
        cursor = conn.execute("""
            INSERT INTO izin (
                user_id,
                tanggal_mulai,
                tanggal_selesai,
                tipe,
                keterangan,
                bukti_path,
                status,
                created_at,
                jam_estimasi
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user['id'],
            mulai,
            selesai,
            tipe,
            keterangan,
            fname,
            'Pending',
            get_wib_now().strftime("%Y-%m-%d %H:%M"),
            jam_estimasi
        ))
        izin_id = cursor.lastrowid
        conn.commit()

        user_name = user.get('full_name', 'Karyawan')
        dept = user.get('department', '-')

        # Cari Email Atasan
        target_email = None
        user_db = conn.execute("SELECT supervisor_id, department, role FROM users WHERE id=?", (user['id'],)).fetchone()

        if user_db:
            if user_db['supervisor_id']:
                spv = conn.execute("SELECT email FROM users WHERE id=?", (user_db['supervisor_id'],)).fetchone()
                if spv and spv['email']:
                    target_email = spv['email']
            else:
                target_role = None
                if user_db['role'] == 'employee':
                    target_role = 'supervisor'
                elif user_db['role'] == 'supervisor':
                    target_role = 'manager'
                elif user_db['role'] == 'manager':
                    target_role = 'director'

                if target_role and user_db['department']:
                    dept_utama = user_db['department'].split(',')[0].strip()
                    atasans = conn.execute(
                        "SELECT email FROM users WHERE role = ? AND department LIKE ? AND is_active = 1",
                        (target_role, f"%{dept_utama}%")
                    ).fetchall()
                    emails = [s['email'] for s in atasans if s['email']]
                    if emails:
                        target_email = ",".join(emails)

        # URL Quick Action
        app_url = str(request.base_url).rstrip('/')
        token_terima = create_email_token({"id": izin_id, "action": "terima", "tipe": "izin"})
        token_tolak = create_email_token({"id": izin_id, "action": "tolak", "tipe": "izin"})

        link_terima = f"{app_url}/api/quick_action?token={token_terima}"
        link_tolak = f"{app_url}/api/quick_action?token={token_tolak}"

        info_jam = f"<br><strong>Estimasi Jam:</strong> {jam_estimasi}" if jam_estimasi else ""

        subject = f"Pengajuan {tipe} Baru - {user_name} ({get_wib_now().strftime('%d %b %H:%M:%S')})"
        color_main = "#2563eb"

        body = f"""
        <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 25px; border: 1px solid #e5e7eb; border-top: 4px solid {color_main}; border-radius: 8px;">
            <h3 style="color: #1f2937; margin-top: 0;">Pemberitahuan Pengajuan Baru</h3>
            <p style="color: #4b5563; font-size: 14px;">Halo Bapak/Ibu,</p>
            <p style="color: #4b5563; font-size: 14px;">Ada pengajuan <strong>{tipe}</strong> baru dari tim Anda yang menunggu untuk diproses. Berikut adalah rinciannya:</p>

            <table style="width: 100%; border-collapse: collapse; margin-top: 20px; margin-bottom: 20px; font-size: 14px;">
                <tr>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; width: 35%; color: #6b7280;"><strong>Nama Lengkap</strong></td>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #111827;">: {user_name}</td>
                </tr>
                <tr>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #6b7280;"><strong>Departemen</strong></td>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #111827;">: {dept}</td>
                </tr>
                <tr>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #6b7280;"><strong>Tanggal Izin</strong></td>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #111827;">: {mulai} {info_jam}</td>
                </tr>
                <tr>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #6b7280;"><strong>Keterangan</strong></td>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #111827;">: {keterangan}</td>
                </tr>
            </table>

            <div style="text-align: center; margin-top: 25px; margin-bottom: 25px;">
                <a href="{link_terima}" style="background-color: #10b981; color: white; padding: 12px 24px; text-decoration: none; border-radius: 6px; font-weight: bold; margin-right: 15px; display: inline-block;">✅ Setujui</a>
                <a href="{link_tolak}" style="background-color: #ef4444; color: white; padding: 12px 24px; text-decoration: none; border-radius: 6px; font-weight: bold; display: inline-block;">❌ Tolak</a>
            </div>

            <p style="color: #6b7280; font-size: 12px; margin-top: 30px; border-top: 1px solid #e5e7eb; padding-top: 15px;">
                Email ini dibuat secara otomatis oleh sistem KMS Absensi Apps. Mohon tidak membalas email ini.<br>
                Silakan klik salah satu tombol di atas untuk memproses secara instan, atau login ke Dashboard Admin.
            </p>
        </div>
        """

        file_path_absolute = os.path.join(UPLOAD_DIR, "izin", fname) if fname else None
        background_tasks.add_task(send_notification_email, subject, body, file_path_absolute, target_email)

        return JSONResponse({"status": "success", "pesan": "Terkirim! Menunggu persetujuan."})

    except Exception as e:
        print(f"Error Submit Izin: {e}")
        return JSONResponse({"status": "error", "pesan": f"Gagal menyimpan: {str(e)}"})

    finally:
        conn.close()


@router.get("/api/my_calendar")
async def get_my_calendar(request: Request, month: int = None, year: int = None):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"status": "error"}, 401)

    today = get_wib_now()
    if not month:
        month = today.month
    if not year:
        year = today.year

    # 1. Definisi Hari Libur & Translasi
    id_holidays = holidays.ID(years=year)

    holiday_translation = {
        "New Year's Day": "Tahun Baru Masehi",
        "Lunar New Year": "Tahun Baru Imlek",
        "Chinese New Year": "Tahun Baru Imlek",
        "Isra Mi'raj": "Isra Mi'raj Nabi Muhammad SAW",
        "Day of Silence": "Hari Raya Nyepi",
        "Good Friday": "Wafat Isa Almasih",
        "Easter Sunday": "Hari Paskah",
        "Labour Day": "Hari Buruh Internasional",
        "Ascension Day": "Kenaikan Isa Almasih",
        "Ascension of Jesus": "Kenaikan Isa Almasih",
        "Waisak Day": "Hari Raya Waisak",
        "Pancasila Day": "Hari Lahir Pancasila",
        "Eid al-Adha": "Hari Raya Idul Adha",
        "Islamic New Year": "Tahun Baru Islam",
        "Independence Day": "Hari Kemerdekaan RI",
        "Prophet's Birthday": "Maulid Nabi Muhammad SAW",
        "Christmas Day": "Hari Raya Natal",
        "Eid al-Fitr": "Hari Raya Idul Fitri"
    }

    conn = get_db_connection()
    try:
        start_date = f"{year}-{month:02d}-01"
        last_day = calendar.monthrange(year, month)[1]
        end_date = f"{year}-{month:02d}-{last_day}"
        cuti_bersama = get_cuti_bersama_map(conn, year)

        rows_absen = conn.execute("""
            SELECT date(waktu) as tgl, status_kehadiran, tipe, waktu
            FROM absensi
            WHERE user_id=? AND date(waktu) BETWEEN ? AND ?
            ORDER BY waktu ASC
        """, (user['id'], start_date, end_date)).fetchall()

        rows_izin = conn.execute("""
            SELECT tanggal_mulai, tanggal_selesai, tipe
            FROM izin
            WHERE user_id=? AND status='Approved'
            AND (tanggal_mulai <= ? AND tanggal_selesai >= ?)
        """, (user['id'], end_date, start_date)).fetchall()

    finally:
        conn.close()

    # 2. Proses Mapping Data
    calendar_data = {}

    for d in range(1, last_day + 1):
        tgl_obj = date(year, month, d)
        tgl_str = tgl_obj.strftime("%Y-%m-%d")

        if tgl_obj in id_holidays:
            raw_name = id_holidays.get(tgl_obj)
            indo_name = holiday_translation.get(raw_name, raw_name)
            calendar_data[tgl_str] = {"status": indo_name, "color": "red", "type": "holiday"}
        elif tgl_str in cuti_bersama:
            calendar_data[tgl_str] = {"status": cuti_bersama[tgl_str], "color": "purple", "type": "cuti_bersama"}
        elif tgl_obj.weekday() == 6:
            calendar_data[tgl_str] = {"status": "Hari Minggu", "color": "red-text", "type": "weekend"}

    for r in rows_izin:
        s = datetime.strptime(r['tanggal_mulai'], "%Y-%m-%d")
        e = datetime.strptime(r['tanggal_selesai'], "%Y-%m-%d")
        curr = s
        while curr <= e:
            if curr.month == month and curr.year == year:
                tgl_str = curr.strftime("%Y-%m-%d")
                if tgl_str not in calendar_data or calendar_data[tgl_str]['type'] not in ['holiday', 'cuti_bersama', 'weekend']:
                    calendar_data[tgl_str] = {"status": r['tipe'], "color": "blue", "type": "permit"}
            curr += timedelta(days=1)

    absen_map = {}
    for r in rows_absen:
        tgl = r['tgl']
        if tgl not in absen_map:
            absen_map[tgl] = {"masuk": None, "pulang": None}

        jam = r['waktu'].split(" ")[1][:5] if " " in str(r['waktu']) else "--:--"
        if r['tipe'] == 'Masuk' and not absen_map[tgl]["masuk"]:
            absen_map[tgl]["masuk"] = {"jam": jam, "status": r['status_kehadiran']}
        elif r['tipe'] == 'Pulang':
            absen_map[tgl]["pulang"] = {"jam": jam, "status": r['status_kehadiran']}

    for tgl, ab in absen_map.items():
        masuk = ab["masuk"]
        pulang = ab["pulang"]

        status_utama = "Hadir"
        color = "emerald"

        if (masuk and 'Terlambat' in masuk['status']) or (pulang and 'Awal' in pulang['status']):
            status_utama = masuk['status'] if (masuk and 'Terlambat' in masuk['status']) else pulang['status']
            color = "amber"

        calendar_data[tgl] = {
            "status": status_utama,
            "color": color,
            "type": "attendance",
            "jam_masuk": masuk['jam'] if masuk else "--:--",
            "status_masuk": masuk['status'] if masuk else "Belum Absen",
            "jam_pulang": pulang['jam'] if pulang else "--:--",
            "status_pulang": pulang['status'] if pulang else "Belum Absen"
        }

    return JSONResponse({"status": "success", "data": calendar_data})


@router.post("/api/update_profile_pic")
async def update_profile_pic(request: Request, file: UploadFile = File(...)):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"status": "error", "pesan": "Sesi habis"}, 401)

    if not file or not file.filename:
        return JSONResponse({"status": "error", "pesan": "File tidak valid"})

    file_header = await file.read(2048)
    await file.seek(0)
    mime_type = magic.from_buffer(file_header, mime=True)
    if mime_type not in ["image/jpeg", "image/png"]:
        return JSONResponse({"status": "error", "pesan": "Format foto harus JPG atau PNG."})

    conn = get_db_connection()
    try:
        ext = file.filename.split('.')[-1]
        fname = f"PROFILE_{user['username']}_{get_wib_now().strftime('%Y%m%d%H%M%S')}.{ext}"

        save_path = os.path.join(UPLOAD_DIR, "profile")
        if not os.path.exists(save_path):
            os.makedirs(save_path)

        full_path = os.path.join(save_path, fname)
        image_bytes = await file.read()
        await run_in_threadpool(proses_dan_simpan_gambar, image_bytes, full_path, size=(400, 400), quality=80)

        db_filename = f"profile/{fname}"

        conn.execute("UPDATE users SET profile_pic = ? WHERE id = ?", (db_filename, user['id']))
        conn.commit()

        return JSONResponse({
            "status": "success",
            "pesan": "Foto profil diperbarui!",
            "path": db_filename
        })
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/api/koreksi")
async def submit_koreksi(
    request: Request,
    background_tasks: BackgroundTasks,
    tanggal: str = Form(...),
    jam_masuk: str = Form(None),
    jam_pulang: str = Form(None),
    alasan: str = Form(...),
    bukti: UploadFile = File(None)
):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"status": "error", "pesan": "Sesi habis"}, 401)

    conn = get_db_connection()
    try:
        if not jam_masuk and not jam_pulang:
            return JSONResponse({"status": "error", "pesan": "Anda harus mengisi minimal satu jam (Masuk atau Pulang) yang ingin dikoreksi."})

        jam_masuk = jam_masuk if jam_masuk else ""
        jam_pulang = jam_pulang if jam_pulang else ""

        # 1. Cek Kuota Koreksi Dulu
        cek_user = conn.execute("SELECT correction_quota FROM users WHERE id=?", (user['id'],)).fetchone()
        if not cek_user or cek_user['correction_quota'] <= 0:
            return JSONResponse({"status": "error", "pesan": "Kuota koreksi absen Anda sudah habis (0)."})

        # 2. Proses Upload Bukti (Jika Ada)
        fname = None
        if bukti and bukti.filename:
            file_header = await bukti.read(2048)
            await bukti.seek(0)
            mime_type = magic.from_buffer(file_header, mime=True)
            if mime_type not in ["image/jpeg", "image/png", "application/pdf"]:
                return JSONResponse({"status": "error", "pesan": "Format lampiran tidak diizinkan! Gunakan JPG, PNG, atau PDF."})

            ext = bukti.filename.split('.')[-1]
            fname = f"KOREKSI_{user['username']}_{get_wib_now().strftime('%Y%m%d%H%M%S')}.{ext}"

            save_path = os.path.join(UPLOAD_DIR, "bukti_koreksi")
            if not os.path.exists(save_path):
                os.makedirs(save_path)

            with open(os.path.join(save_path, fname), "wb") as f:
                f.write(await bukti.read())
            fname = f"bukti_koreksi/{fname}"

        # 3. Simpan ke Database
        cursor = conn.execute("""
            INSERT INTO koreksi_absen (
                user_id, tanggal, jam_masuk_baru, jam_pulang_baru,
                alasan, bukti_path, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'Pending', ?)
        """, (
            user['id'], tanggal, jam_masuk, jam_pulang,
            alasan, fname, get_wib_now().strftime("%Y-%m-%d %H:%M")
        ))

        # 4. Potong Kuota Karyawan
        conn.execute("UPDATE users SET correction_quota = correction_quota - 1 WHERE id=?", (user['id'],))
        koreksi_id = cursor.lastrowid
        conn.commit()

        user_name = user.get('full_name', 'Karyawan')
        dept = user.get('department', '-')

        # 5. Cari Email Atasan (Manual maupun Otomatis by Departemen)
        target_email = None
        user_db = conn.execute("SELECT supervisor_id, department, role FROM users WHERE id=?", (user['id'],)).fetchone()
        if user_db:
            if user_db['supervisor_id']:
                spv = conn.execute("SELECT email FROM users WHERE id=?", (user_db['supervisor_id'],)).fetchone()
                if spv and spv['email']:
                    target_email = spv['email']
            else:
                target_role = None
                if user_db['role'] == 'employee':
                    target_role = 'supervisor'
                elif user_db['role'] == 'supervisor':
                    target_role = 'manager'
                elif user_db['role'] == 'manager':
                    target_role = 'director'

                if target_role and user_db['department']:
                    dept_utama = user_db['department'].split(',')[0].strip()
                    atasans = conn.execute(
                        "SELECT email FROM users WHERE role = ? AND department LIKE ? AND is_active = 1",
                        (target_role, f"%{dept_utama}%")
                    ).fetchall()
                    emails = [s['email'] for s in atasans if s['email']]
                    if emails:
                        target_email = ",".join(emails)

        # 6. Buat URL Tombol Quick Action
        app_url = str(request.base_url).rstrip('/')
        token_terima = create_email_token({"id": koreksi_id, "action": "terima", "tipe": "koreksi"})
        token_tolak = create_email_token({"id": koreksi_id, "action": "tolak", "tipe": "koreksi"})

        link_terima = f"{app_url}/api/quick_action?token={token_terima}"
        link_tolak = f"{app_url}/api/quick_action?token={token_tolak}"

        subject = f"Pengajuan Koreksi Absen - {user_name} ({get_wib_now().strftime('%d %b %H:%M:%S')})"
        color_main = "#0ea5e9"

        body = f"""
        <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 25px; border: 1px solid #e5e7eb; border-top: 4px solid {color_main}; border-radius: 8px;">
            <h3 style="color: #1f2937; margin-top: 0;">Pemberitahuan Permintaan Koreksi Absensi</h3>
            <p style="color: #4b5563; font-size: 14px;">Halo Bapak/Ibu,</p>
            <p style="color: #4b5563; font-size: 14px;">Ada permintaan revisi (koreksi) jam absensi dari tim Anda. Berikut adalah rinciannya:</p>

            <table style="width: 100%; border-collapse: collapse; margin-top: 20px; margin-bottom: 20px; font-size: 14px;">
                <tr>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; width: 35%; color: #6b7280;"><strong>Nama Lengkap</strong></td>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #111827;">: {user_name} ({dept})</td>
                </tr>
                <tr>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #6b7280;"><strong>Tanggal Absen</strong></td>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #111827;">: {tanggal}</td>
                </tr>
                <tr>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #6b7280;"><strong>Jam Usulan Baru</strong></td>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #111827;">: Masuk {jam_masuk} s/d Pulang {jam_pulang}</td>
                </tr>
                <tr>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #6b7280;"><strong>Alasan Koreksi</strong></td>
                    <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #111827;">: {alasan}</td>
                </tr>
            </table>

            <div style="text-align: center; margin-top: 35px; margin-bottom: 30px;">
                <a href="{link_terima}" style="background-color: #10b981; color: #ffffff; padding: 12px 28px; text-decoration: none; border-radius: 6px; font-weight: bold; margin-right: 15px; display: inline-block; font-size: 14px;">✅ Setujui</a>
                <a href="{link_tolak}" style="background-color: #ef4444; color: #ffffff; padding: 12px 28px; text-decoration: none; border-radius: 6px; font-weight: bold; display: inline-block; font-size: 14px;">❌ Tolak</a>
            </div>

            <p style="color: #6b7280; font-size: 12px; margin-top: 30px; border-top: 1px solid #e5e7eb; padding-top: 15px;">
                Email ini dibuat secara otomatis oleh sistem KMS Absensi Apps. Mohon tidak membalas email ini.<br>
                Silakan klik salah satu tombol di atas untuk memproses secara instan.
            </p>
        </div>
        """

        file_path_absolute = os.path.join(UPLOAD_DIR, fname) if fname else None
        background_tasks.add_task(send_notification_email, subject, body, file_path_absolute, target_email)

        return JSONResponse({"status": "success", "pesan": "Pengajuan koreksi terkirim! Sisa kuota berkurang."})

    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.get("/api/get_absen_by_date")
async def get_absen_by_date(request: Request, tanggal: str):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"status": "error"}, 401)

    conn = get_db_connection()
    try:
        absen = conn.execute("SELECT tipe, waktu FROM absensi WHERE user_id=? AND date(waktu)=?", (user['id'], tanggal)).fetchall()

        jam_masuk = ""
        jam_pulang = ""
        for row in absen:
            jam = row['waktu'].split(" ")[1][:5]
            if row['tipe'] == 'Masuk':
                jam_masuk = jam
            elif row['tipe'] == 'Pulang':
                jam_pulang = jam

        return JSONResponse({"status": "success", "jam_masuk": jam_masuk, "jam_pulang": jam_pulang})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/api/absen_darurat")
async def submit_absen_darurat(
    request: Request,
    tipe: str = Form(...),
    alasan: str = Form(...),
    latitude: str = Form(...),
    longitude: str = Form(...)
):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"status": "error", "pesan": "Sesi habis"}, 401)

    conn = get_db_connection()
    try:
        waktu_input = get_wib_now().strftime("%Y-%m-%d %H:%M:%S")

        conn.execute("""
            INSERT INTO absen_darurat (user_id, waktu, tipe, alasan, latitude, longitude, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'Pending', ?)
        """, (user['id'], waktu_input, tipe, alasan, latitude, longitude, waktu_input))

        conn.commit()
        return JSONResponse({"status": "success", "pesan": f"Pengajuan Absen Darurat {tipe} terkirim ke atasan!"})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.get("/api/pengumuman/active")
async def get_active_pengumuman(request: Request):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"status": "error", "pesan": "Sesi habis"}, 401)

    conn = get_db_connection()
    try:
        waktu_sekarang = get_wib_now().strftime("%Y-%m-%d %H:%M:%S")

        query = """
            SELECT * FROM pengumuman
            WHERE expired_at >= ?
            ORDER BY id DESC LIMIT 3
        """
        rows = conn.execute(query, (waktu_sekarang,)).fetchall()

        list_p = [{"judul": r['judul'], "konten": r['konten'], "created_at": r['created_at']} for r in rows]
        return JSONResponse({"status": "success", "data": list_p})
    finally:
        conn.close()

@router.post("/api/change_password")
async def employee_change_password(
    request: Request,
    old_password: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...)
):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"status": "error", "pesan": "Sesi Anda telah habis, silakan login ulang."}, 401)

    if len(new_password.strip()) < 6:
        return JSONResponse({"status": "error", "pesan": "Password baru minimal 6 karakter."})

    if new_password != confirm_password:
        return JSONResponse({"status": "error", "pesan": "Konfirmasi password baru tidak cocok."})

    conn = get_db_connection()
    try:
        row = conn.execute("SELECT password FROM users WHERE id = ?", (user['id'],)).fetchone()
        if not row:
            return JSONResponse({"status": "error", "pesan": "Akun tidak ditemukan."})

        stored_pass = row['password']
        old_valid = False
        try:
            if pwd_context.verify(old_password, stored_pass):
                old_valid = True
        except Exception:
            pass

        if not old_valid and stored_pass == old_password:
            old_valid = True

        if not old_valid:
            return JSONResponse({"status": "error", "pesan": "Password lama yang Anda masukkan salah!"})

        hashed_new = get_password_hash(new_password)
        conn.execute("UPDATE users SET password = ? WHERE id = ?", (hashed_new, user['id']))
        conn.commit()

        return JSONResponse({"status": "success", "pesan": "Password berhasil diubah! Gunakan password baru saat login berikutnya."})
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": f"Gagal mengubah password: {str(e)}"})
    finally:
        conn.close()
