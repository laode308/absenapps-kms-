from fastapi import APIRouter, Request, Form, BackgroundTasks, Depends
from fastapi.responses import JSONResponse, StreamingResponse, RedirectResponse, HTMLResponse
from database import get_db_connection, get_cuti_bersama_map
from security import get_current_user
from utils import (
    get_wib_now,
    get_setting,
    send_notification_email,
    decode_email_token,
    resolve_user_schedule,
)
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from fastapi.concurrency import run_in_threadpool

import pandas as pd
import io
import calendar
import requests
from datetime import date, datetime, timedelta
import holidays

router = APIRouter()


# --- ENDPOINT PUBLIC: GET TIPE IZIN (UNTUK DROPDOWN KARYAWAN) ---
@router.get("/api/public/leave_types")
async def get_public_leave_types(request: Request):
    user = get_current_user(request)
    if not user:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"})

    conn = get_db_connection()
    try:
        rows = conn.execute("SELECT * FROM leave_types ORDER BY name ASC").fetchall()
        data = [dict(row) for row in rows]
        return JSONResponse({"status": "success", "data": data})
    finally:
        conn.close()


@router.get("/admin/export/absensi")
async def export_absensi(
    request: Request,
    start_date: str = None,
    end_date: str = None,
    cols: str = None,
    exclude_inactive: str = "false"
):
    conn = None
    try:
        user = get_current_user(request)
        if not user:
            return JSONResponse({"status": "error", "pesan": "Sesi Anda telah habis, silakan login ulang."})

        conn = get_db_connection()
        host_url = str(request.base_url).rstrip('/')

        # --- 0. CEK AKSES & SCOPE USER UNTUK EXPORT ---
        u_db = conn.execute("SELECT role, department, akses_modul, akses_scope, akses_custom_dept FROM users WHERE id=?", (user['id'],)).fetchone()
        if not u_db:
            return JSONResponse({"status": "error", "pesan": "Data user tidak ditemukan."})

        user_role = u_db['role']
        user_akses = u_db['akses_modul'].split(',') if u_db['akses_modul'] else []
        user_scope = u_db['akses_scope']
        user_dept = u_db['department'].split(',')[0].strip() if u_db['department'] else ""
        user_custom_depts = u_db['akses_custom_dept'].split(',') if u_db['akses_custom_dept'] else []

        if user_role not in ['super_admin', 'admin'] and 'laporan' not in user_akses:
            return JSONResponse({"status": "error", "pesan": "Anda tidak memiliki hak akses untuk menarik laporan."})

        wib_now = get_wib_now()
        if not start_date or not end_date:
            today = wib_now.strftime("%Y-%m-%d")
            start_date = today
            end_date = today

        filter_sql_users = ""
        filter_sql_join = ""
        if exclude_inactive.lower() == "true":
            filter_sql_users = " AND is_active = 1 "
            filter_sql_join = " AND u.is_active = 1 "

        scope_filter_users = ""
        scope_filter_join = ""
        params_scope_users = []
        params_scope_join = []

        if user_role not in ['super_admin', 'admin']:
            if user_scope == 'departemen':
                scope_filter_users = " AND department LIKE ? "
                scope_filter_join = " AND u.department LIKE ? "
                params_scope_users.append(f"%{user_dept}%")
                params_scope_join.append(f"%{user_dept}%")
            elif user_scope == 'custom' and user_custom_depts:
                sub_users = []
                sub_join = []
                for d in user_custom_depts:
                    if d.strip():
                        sub_users.append("department LIKE ?")
                        sub_join.append("u.department LIKE ?")
                        params_scope_users.append(f"%{d.strip()}%")
                        params_scope_join.append(f"%{d.strip()}%")
                if sub_users:
                    scope_filter_users = f" AND ({ ' OR '.join(sub_users) }) "
                    scope_filter_join = f" AND ({ ' OR '.join(sub_join) }) "

        filter_sql_users += scope_filter_users
        filter_sql_join += scope_filter_join

        hari_indo = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
        id_holidays = holidays.ID()

        all_cuti_bersama = get_cuti_bersama_map(conn)

        today_dt = wib_now.date()
        jam_sekarang_wib = wib_now.time()
        jam_batas_wib = datetime.strptime("13:00", "%H:%M").time()
        start_dt = datetime.strptime(start_date, "%Y-%m-%d").date()
        end_dt = datetime.strptime(end_date, "%Y-%m-%d").date()

        leave_types = conn.execute("SELECT name, deducts_salary FROM leave_types").fetchall()
        unpaid_map = {row['name']: row['deducts_salary'] for row in leave_types}
        dynamic_leave_headers = [row['name'] for row in leave_types]

        # Muat Cache Master Template Jadwal Kerja
        schedules_cache = {r['id']: dict(r) for r in conn.execute("SELECT * FROM work_schedules").fetchall()}

        # 1. Query Users
        query_users = f"""
            SELECT employee_id, nik_perusahaan, full_name, department, is_active,
                   work_days, schedule_id, shift_start, shift_end, shift_start_sabtu, shift_end_sabtu,
                   join_date, resign_date
            FROM users WHERE role != 'super_admin' {filter_sql_users}
        """
        df_users = pd.read_sql_query(query_users, conn, params=params_scope_users)

        # 2. Query Absen
        query_absen = f"SELECT u.employee_id, STRFTIME('%Y-%m-%d', a.waktu) as tanggal, a.tipe, STRFTIME('%H:%M:%S', a.waktu) as jam, a.status_kehadiran, a.latitude, a.longitude, a.foto_path FROM absensi a JOIN users u ON a.user_id = u.id WHERE DATE(a.waktu) BETWEEN ? AND ? {filter_sql_join} ORDER BY a.waktu ASC"
        df_absen = pd.read_sql_query(query_absen, conn, params=[start_date, end_date] + params_scope_join)

        # 3. Query Izin
        query_izin = f"SELECT u.employee_id, i.tipe as jenis_izin, i.keterangan, i.bukti_path, i.tanggal_mulai, i.tanggal_selesai FROM izin i JOIN users u ON i.user_id = u.id WHERE i.status = 'Approved' AND (i.tanggal_mulai <= ? AND i.tanggal_selesai >= ?) {filter_sql_join}"
        df_izin = pd.read_sql_query(query_izin, conn, params=[end_date, start_date] + params_scope_join)

        # 4. Query Koreksi
        query_koreksi = f"SELECT u.employee_id, k.tanggal, k.alasan, k.bukti_path FROM koreksi_absen k JOIN users u ON k.user_id = u.id WHERE k.status = 'Approved' AND k.tanggal BETWEEN ? AND ? {filter_sql_join}"
        df_koreksi = pd.read_sql_query(query_koreksi, conn, params=[start_date, end_date] + params_scope_join)

        # 5. Query Darurat
        query_darurat = f"SELECT u.employee_id, DATE(d.waktu) as tanggal, d.alasan FROM absen_darurat d JOIN users u ON d.user_id = u.id WHERE d.status = 'Approved' AND DATE(d.waktu) BETWEEN ? AND ? {filter_sql_join}"
        df_darurat = pd.read_sql_query(query_darurat, conn, params=[start_date, end_date] + params_scope_join)

        conn.close()
        conn = None

        # --- 4. PRE-FILL DATA DETAIL & HITUNG SUMMARY ---
        data_map = {}
        summary_map = {}

        for _, u in df_users.iterrows():
            emp_id = u['employee_id']
            nik_p = u['nik_perusahaan'] if pd.notna(u['nik_perusahaan']) and u['nik_perusahaan'] else "-"
            u_name = u['full_name']
            u_dept = u['department']
            status_akun = "AKTIF" if u['is_active'] == 1 else "NONAKTIF / RESIGN"
            u_dict = u.to_dict()

            base_summary = {
                "System ID (SID)": emp_id,
                "NIK Perusahaan": nik_p,
                "Nama Karyawan": u_name,
                "Departemen": u_dept,
                "Total Hadir": 0
            }

            for leave_name in dynamic_leave_headers:
                base_summary[leave_name] = 0

            base_summary["Koreksi Absen"] = 0
            base_summary["Absen Darurat"] = 0
            base_summary["Cuti Bersama"] = 0
            base_summary["Total Terlambat"] = 0
            base_summary["Total Alpha"] = 0
            summary_map[emp_id] = base_summary

            try:
                join_date = datetime.strptime(u['join_date'], "%Y-%m-%d").date() if u['join_date'] else date(2020, 1, 1)
            except Exception:
                join_date = date(2020, 1, 1)
            try:
                resign_date = datetime.strptime(u['resign_date'], "%Y-%m-%d").date() if u['resign_date'] else None
            except Exception:
                resign_date = None

            curr = start_dt
            while curr <= end_dt:
                tgl_str = curr.strftime("%Y-%m-%d")
                weekday = curr.weekday()
                nama_hari = hari_indo[weekday]

                sched_curr = resolve_user_schedule(u_dict, curr, schedules_cache=schedules_cache)
                is_scheduled = sched_curr["is_scheduled"]

                default_status = "Alpha"
                if curr < join_date:
                    default_status = "Belum Join"
                elif resign_date and curr > resign_date:
                    default_status = "Resign"
                elif curr in id_holidays:
                    default_status = "Libur Nasional"
                elif tgl_str in all_cuti_bersama:
                    default_status = "Cuti Bersama"
                elif not is_scheduled:
                    default_status = "Libur Akhir Pekan"
                elif curr > today_dt:
                    default_status = "-"
                elif curr == today_dt:
                    if jam_sekarang_wib < jam_batas_wib:
                        default_status = "Belum Absen"
                    else:
                        default_status = "Alpha"

                key = (emp_id, tgl_str)
                data_map[key] = {
                    "System ID (SID)": emp_id, "NIK Perusahaan": nik_p, "Nama Karyawan": u_name, "Departemen": u_dept,
                    "Status Akun": status_akun, "Tanggal": tgl_str, "Hari": nama_hari,
                    "Jam Masuk": "-", "Status Masuk": default_status, "Lokasi Masuk": "-", "Foto Masuk": "-",
                    "Jam Pulang": "-", "Status Pulang": default_status, "Lokasi Pulang": "-", "Foto Pulang": "-",
                    "Izin/Cuti": "-", "Keterangan Izin": "-", "Lampiran": "-"
                }

                if default_status == "Alpha":
                    summary_map[emp_id]["Total Alpha"] += 1
                elif default_status == "Cuti Bersama":
                    summary_map[emp_id]["Cuti Bersama"] += 1

                curr += timedelta(days=1)

        user_hadir_dates = {}

        if not df_absen.empty:
            for _, row in df_absen.iterrows():
                emp_id = row['employee_id']
                tgl_absen = row['tanggal']
                key = (emp_id, tgl_absen)

                if key in data_map:
                    prefix = "Masuk" if row['tipe'] == 'Masuk' else "Pulang"

                    if f"Status {prefix}" in data_map[key] and data_map[key][f"Status {prefix}"] in ['Koreksi Approved', 'Darurat Approved']:
                        if row['status_kehadiran'] not in ['Koreksi Approved', 'Darurat Approved']:
                            continue

                    if prefix == "Masuk" and data_map[key]["Jam Masuk"] != "-" and row['status_kehadiran'] not in ['Koreksi Approved', 'Darurat Approved']:
                        continue

                    data_map[key][f"Jam {prefix}"] = row['jam']
                    data_map[key][f"Status {prefix}"] = row['status_kehadiran']

                    if row['status_kehadiran'] == 'Koreksi Approved':
                        data_map[key][f"Lokasi {prefix}"] = "MANUAL (Koreksi)"
                        data_map[key][f"Foto {prefix}"] = "MANUAL (Koreksi)"
                    elif row['status_kehadiran'] == 'Darurat Approved':
                        data_map[key][f"Foto {prefix}"] = "TANPA KAMERA (Darurat)"
                        if row['latitude'] and row['latitude'] != 0:
                            data_map[key][f"Lokasi {prefix}"] = f"https://maps.google.com/maps?q={row['latitude']},{row['longitude']}"
                    else:
                        if row['latitude'] and row['latitude'] != 0:
                            data_map[key][f"Lokasi {prefix}"] = f"https://maps.google.com/maps?q={row['latitude']},{row['longitude']}"
                        if row['foto_path'] and row['foto_path'] != 'None':
                            data_map[key][f"Foto {prefix}"] = f"{host_url}/uploads/{row['foto_path']}"

                    if row['tipe'] == 'Masuk':
                        if emp_id not in user_hadir_dates:
                            user_hadir_dates[emp_id] = set()

                        if tgl_absen not in user_hadir_dates[emp_id]:
                            user_hadir_dates[emp_id].add(tgl_absen)
                            summary_map[emp_id]["Total Hadir"] += 1
                            summary_map[emp_id]["Total Alpha"] = max(0, summary_map[emp_id]["Total Alpha"] - 1)

                            if "Terlambat" in str(row['status_kehadiran']) and "Approved" not in str(row['status_kehadiran']):
                                summary_map[emp_id]["Total Terlambat"] += 1

        if not df_izin.empty:
            for _, row in df_izin.iterrows():
                s = datetime.strptime(max(start_date, row['tanggal_mulai']), "%Y-%m-%d").date()
                e = datetime.strptime(min(end_date, row['tanggal_selesai']), "%Y-%m-%d").date()

                link_lampiran = "-"
                raw_path = row['bukti_path']
                if raw_path and raw_path != 'None' and raw_path.strip() != "":
                    final_path = f"izin/{raw_path}" if (raw_path.startswith('IZIN_') and '/' not in raw_path) else raw_path
                    link_lampiran = f"{host_url}/uploads/{final_path}"

                tipe_label = row['jenis_izin'] + (" (Unpaid)" if unpaid_map.get(row['jenis_izin']) == 1 else "")
                jenis_lower = (row['jenis_izin'] or '').lower()

                curr = s
                while curr <= e:
                    key = (row['employee_id'], curr.strftime("%Y-%m-%d"))
                    if key in data_map:
                        status_saat_ini = data_map[key]["Status Masuk"]
                        if status_saat_ini not in ["Libur Akhir Pekan", "Libur Nasional", "Cuti Bersama"]:
                            data_map[key]["Izin/Cuti"] = tipe_label
                            data_map[key]["Keterangan Izin"] = row['keterangan']
                            if link_lampiran != "-":
                                data_map[key]["Lampiran"] = link_lampiran

                            if 'terlambat' in jenis_lower:
                                if data_map[key]["Status Masuk"] in ["Alpha", "Belum Absen", "-"]:
                                    data_map[key]["Status Masuk"] = tipe_label
                            elif 'pulang cepat' in jenis_lower:
                                if data_map[key]["Status Pulang"] in ["Alpha", "Belum Absen", "Tidak Absen Pulang", "-"]:
                                    data_map[key]["Status Pulang"] = tipe_label
                            else:
                                data_map[key]["Status Masuk"] = tipe_label
                                data_map[key]["Status Pulang"] = tipe_label

                            jenis_izin = row['jenis_izin']
                            if jenis_izin in summary_map[row['employee_id']]:
                                summary_map[row['employee_id']][jenis_izin] += 1

                            summary_map[row['employee_id']]["Total Alpha"] = max(0, summary_map[row['employee_id']]["Total Alpha"] - 1)

                    curr += timedelta(days=1)

        if not df_koreksi.empty:
            for _, row in df_koreksi.iterrows():
                key = (row['employee_id'], row['tanggal'])
                if key in data_map:
                    summary_map[row['employee_id']]["Koreksi Absen"] += 1

                    raw_path = row['bukti_path']
                    if raw_path and raw_path != 'None' and raw_path.strip() != "":
                        final_path = f"bukti_koreksi/{raw_path}" if (raw_path.startswith('KOREKSI_') and '/' not in raw_path) else raw_path
                        data_map[key]["Lampiran"] = f"{host_url}/uploads/{final_path}"

                    alasan_baru = f"[Revisi Absen: {row['alasan']}]"
                    data_map[key]["Keterangan Izin"] = alasan_baru if data_map[key]["Keterangan Izin"] == "-" else f"{data_map[key]['Keterangan Izin']} {alasan_baru}"

        if not df_darurat.empty:
            for _, row in df_darurat.iterrows():
                key = (row['employee_id'], row['tanggal'])
                if key in data_map:
                    summary_map[row['employee_id']]["Absen Darurat"] += 1

                    alasan_darurat = f"[Darurat: {row['alasan']}]"
                    if data_map[key]["Keterangan Izin"] == "-":
                        data_map[key]["Keterangan Izin"] = alasan_darurat
                    else:
                        data_map[key]["Keterangan Izin"] = f"{data_map[key]['Keterangan Izin']} {alasan_darurat}"

        # Fix Lupa Absen Pulang
        for key in data_map:
            st_masuk = data_map[key]["Status Masuk"]
            st_pulang = data_map[key]["Status Pulang"]
            if st_masuk not in ["Alpha", "Libur Nasional", "Cuti Bersama", "Libur Akhir Pekan", "Belum Join", "Resign", "-"]:
                if st_pulang == "Alpha":
                    data_map[key]["Status Pulang"] = "Tidak Absen Pulang"

        # --- 6. FINALISASI & EXPORT EXCEL ---
        final_data = list(data_map.values())
        final_data.sort(key=lambda x: (x['Status Akun'], x['Tanggal'], x['Nama Karyawan']))

        if not final_data:
            return JSONResponse({"status": "error", "pesan": "Tidak ada data pada periode ini."})
        df_final = pd.DataFrame(final_data)
        df_summary = pd.DataFrame(list(summary_map.values()))

        pivot_data = []
        date_list = []
        curr_d = start_dt
        while curr_d <= end_dt:
            date_list.append(curr_d)
            curr_d += timedelta(days=1)

        for _, u in df_users.iterrows():
            emp_id = u['employee_id']
            nik_p = u['nik_perusahaan'] if pd.notna(u['nik_perusahaan']) and u['nik_perusahaan'] else "-"
            emp_name = u['full_name']

            row_dict = {
                "System ID (SID)": emp_id,
                "NIK Perusahaan": nik_p,
                "Nama": emp_name
            }

            for curr_d in date_list:
                d_str = curr_d.strftime("%Y-%m-%d")
                key = (emp_id, d_str)
                if key in data_map:
                    jam_in = data_map[key]["Jam Masuk"]
                    jam_out = data_map[key]["Jam Pulang"]
                    status_masuk = data_map[key]["Status Masuk"]
                    izin_cuti = data_map[key]["Izin/Cuti"]

                    if jam_in == "-":
                        if izin_cuti != "-":
                            jam_in = izin_cuti
                        elif status_masuk in ["Libur Nasional", "Cuti Bersama", "Libur Akhir Pekan"]:
                            jam_in = status_masuk

                    if jam_out == "-":
                        if izin_cuti != "-":
                            jam_out = izin_cuti
                        elif status_masuk in ["Libur Nasional", "Cuti Bersama", "Libur Akhir Pekan"]:
                            jam_out = status_masuk

                    row_dict[f"{d_str}_IN"] = jam_in
                    row_dict[f"{d_str}_OUT"] = jam_out
                else:
                    row_dict[f"{d_str}_IN"] = "-"
                    row_dict[f"{d_str}_OUT"] = "-"

            pivot_data.append(row_dict)

        df_pivot = pd.DataFrame(pivot_data)

        status_masuk_list = df_final["Status Masuk"].tolist()
        hari_list = df_final["Hari"].tolist()

        selected_columns = ["System ID (SID)", "NIK Perusahaan", "Nama Karyawan", "Departemen", "Status Akun", "Tanggal", "Hari"]
        if cols:
            mapping = {
                'jam_masuk': 'Jam Masuk', 'status_masuk': 'Status Masuk', 'lokasi_masuk': 'Lokasi Masuk', 'foto_masuk': 'Foto Masuk',
                'jam_pulang': 'Jam Pulang', 'status_pulang': 'Status Pulang', 'lokasi_pulang': 'Lokasi Pulang', 'foto_pulang': 'Foto Pulang',
                'tipe_izin': 'Izin/Cuti', 'ket_izin': 'Keterangan Izin', 'lampiran': 'Lampiran'
            }
            selected_columns += [mapping[k] for k in cols.split(',') if k in mapping and mapping[k] in df_final.columns]
        else:
            selected_columns = list(df_final.columns)

        df_final = df_final[[c for c in selected_columns if c in df_final.columns]]

        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df_summary.to_excel(writer, index=False, sheet_name='Summary Kehadiran')
            df_final.to_excel(writer, index=False, sheet_name='Detail Harian')
            if not df_pivot.empty:
                df_pivot.to_excel(writer, index=False, sheet_name='Data Crosstab')

            ws_summary = writer.sheets['Summary Kehadiran']
            header_fill = PatternFill(start_color="0070C0", end_color="0070C0", fill_type="solid")
            header_font = Font(bold=True, color="FFFFFF")

            for cell in ws_summary[1]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center")

            for col_idx in range(len(df_summary.columns)):
                col_letter = get_column_letter(col_idx + 1)
                col_name = str(df_summary.columns[col_idx])
                max_len = max(df_summary.iloc[:, col_idx].astype(str).map(len).max() if not df_summary.empty else 0, len(col_name))
                ws_summary.column_dimensions[col_letter].width = min(max_len + 3, 50)

            worksheet = writer.sheets['Detail Harian']

            alpha_fill = PatternFill(start_color="FFCCCC", end_color="FFCCCC", fill_type="solid")
            alpha_font = Font(color="9C0006", bold=True)
            merah_fill = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
            merah_font = Font(color="9C0006", bold=True)
            kuning_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
            kuning_font = Font(color="9C6500", bold=True)
            biru_fill = PatternFill(start_color="DCE6F1", end_color="DCE6F1", fill_type="solid")
            biru_font = Font(color="17365D", bold=True)
            ungu_fill = PatternFill(start_color="E4DFEC", end_color="E4DFEC", fill_type="solid")
            ungu_font = Font(color="3F3151", bold=True)
            abu_fill = PatternFill(start_color="F2F2F2", end_color="F2F2F2", fill_type="solid")
            abu_font = Font(color="7F7F7F", italic=True)

            for cell in worksheet[1]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center")

            for col_idx in range(len(df_final.columns)):
                col_letter = get_column_letter(col_idx + 1)
                col_name = str(df_final.columns[col_idx])
                max_len = max(df_final.iloc[:, col_idx].astype(str).map(len).max() if not df_final.empty else 0, len(col_name))
                worksheet.column_dimensions[col_letter].width = min(max_len + 3, 50)

            for row_idx in range(len(df_final)):
                excel_row = row_idx + 2
                st_masuk = str(status_masuk_list[row_idx])
                hari_val = str(hari_list[row_idx])

                target_fill, target_font = None, None

                if st_masuk == "Alpha":
                    target_fill, target_font = alpha_fill, alpha_font
                elif hari_val == "Minggu" or "Libur Nasional" in st_masuk:
                    target_fill, target_font = merah_fill, merah_font
                elif "Cuti Bersama" in st_masuk:
                    target_fill, target_font = ungu_fill, ungu_font
                elif "Belum Absen" in st_masuk:
                    target_fill, target_font = kuning_fill, kuning_font
                elif any(word in st_masuk for word in ["Izin", "Cuti", "Sakit"]) and "Koreksi" not in st_masuk:
                    target_fill, target_font = biru_fill, biru_font
                elif "Terlambat" in st_masuk:
                    target_fill, target_font = kuning_fill, kuning_font
                elif "Libur" in st_masuk or "Belum Join" in st_masuk or "Resign" in st_masuk:
                    target_fill, target_font = abu_fill, abu_font

                if target_fill and target_font:
                    for col_idx in range(1, len(df_final.columns) + 1):
                        cell = worksheet.cell(row=excel_row, column=col_idx)
                        cell.fill = target_fill
                        cell.font = target_font

            if not df_pivot.empty:
                ws_pivot = writer.sheets['Data Crosstab']
                ws_pivot.insert_rows(1)

                ws_pivot.cell(row=1, column=1, value="Karyawan")
                ws_pivot.cell(row=2, column=1, value="System ID (SID)")

                ws_pivot.cell(row=1, column=2, value="Karyawan")
                ws_pivot.cell(row=2, column=2, value="NIK Perusahaan")

                ws_pivot.cell(row=1, column=3, value="Karyawan")
                ws_pivot.cell(row=2, column=3, value="Nama")

                ws_pivot.merge_cells("A1:C1")

                col_ptr = 4
                nama_hari_indo = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]

                for curr_d in date_list:
                    hari = nama_hari_indo[curr_d.weekday()]
                    d_header = f"{hari}, {curr_d.strftime('%d-%b-%y')}"

                    ws_pivot.cell(row=1, column=col_ptr, value=d_header)
                    ws_pivot.cell(row=2, column=col_ptr, value="IN")

                    ws_pivot.cell(row=1, column=col_ptr + 1, value=d_header)
                    ws_pivot.cell(row=2, column=col_ptr + 1, value="OUT")

                    ws_pivot.merge_cells(start_row=1, start_column=col_ptr, end_row=1, end_column=col_ptr + 1)

                    ws_pivot.column_dimensions[get_column_letter(col_ptr)].width = 13
                    ws_pivot.column_dimensions[get_column_letter(col_ptr + 1)].width = 13

                    col_ptr += 2

                ws_pivot.column_dimensions['A'].width = 15
                ws_pivot.column_dimensions['B'].width = 18
                ws_pivot.column_dimensions['C'].width = 25

                for row in ws_pivot.iter_rows(min_row=1, max_row=ws_pivot.max_row):
                    for cell in row:
                        if cell.row <= 2:
                            cell.fill = header_fill
                            cell.font = header_font
                        cell.alignment = Alignment(horizontal="center", vertical="center")

                for row_idx in range(len(df_users)):
                    excel_row = row_idx + 3
                    emp_id = df_users.iloc[row_idx]['employee_id']

                    col_ptr = 4
                    for curr_d in date_list:
                        d_str = curr_d.strftime("%Y-%m-%d")
                        key = (emp_id, d_str)

                        if key in data_map:
                            status_masuk = data_map[key]["Status Masuk"]
                            if "Terlambat" in status_masuk:
                                cell_in = ws_pivot.cell(row=excel_row, column=col_ptr)
                                cell_in.fill = kuning_fill
                                cell_in.font = kuning_font

                        col_ptr += 2

        output.seek(0)
        filename = f"Laporan_Absensi_{start_date}_sd_{end_date}.xlsx"

        return StreamingResponse(
            output,
            media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )

    except Exception as e:
        print(f"🔥 [CRITICAL ERROR EXPORT]: {e}", flush=True)
        return JSONResponse({"status": "error", "pesan": f"Gagal mengekstrak data: {str(e)}"})
    finally:
        if conn:
            conn.close()


# Helper agar HTTP Request berjalan di background thread terpisah
def fetch_nominatim_address(lat: str, long: str):
    try:
        headers = {'User-Agent': 'AbsensiApp/1.0', 'Accept-Language': 'id'}
        url = f"https://nominatim.openstreetmap.org/reverse?format=json&lat={lat}&lon={long}&zoom=18"
        response = requests.get(url, headers=headers, timeout=3)
        if response.status_code == 200:
            return response.json()
    except Exception:
        pass
    return None


@router.get("/api/get_address")
async def get_address(lat: str, long: str):
    try:
        data = await run_in_threadpool(fetch_nominatim_address, lat, long)
        if data and 'display_name' in data:
            address_parts = data.get('display_name', '').split(',')[0:3]
            return JSONResponse({"status": "success", "address": address_parts})
    except Exception:
        pass
    return JSONResponse({"status": "error"})


@router.post("/api/approval")
async def process_approval(
    request: Request,
    background_tasks: BackgroundTasks,
    izin_id: int = Form(...),
    action: str = Form(...)
):
    user = get_current_user(request)
    if not user or user['role'] not in ['admin', 'super_admin', 'client_admin', 'manager', 'supervisor', 'director']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak."}, 403)

    conn = get_db_connection()
    try:
        izin = conn.execute("SELECT * FROM izin WHERE id = ?", (izin_id,)).fetchone()
        if not izin:
            return JSONResponse({"status": "error", "pesan": "Data tidak ditemukan."})
        if izin['status'] != 'Pending':
            return JSONResponse({"status": "error", "pesan": "Sudah diproses."})

        pesan_response = ""
        if action == 'tolak':
            conn.execute("UPDATE izin SET status = 'Rejected' WHERE id = ?", (izin_id,))
            conn.commit()
            pesan_response = "Ditolak."

        elif action == 'terima':
            tipe_rule = conn.execute("SELECT deducts_quota FROM leave_types WHERE name = ?", (izin['tipe'],)).fetchone()

            if tipe_rule and tipe_rule['deducts_quota'] == 1:
                try:
                    s_date = datetime.strptime(izin['tanggal_mulai'], "%Y-%m-%d").date()
                    e_date = datetime.strptime(izin['tanggal_selesai'], "%Y-%m-%d").date()
                except Exception:
                    s_date = datetime.strptime(izin['tanggal_mulai'], "%Y-%m-%d").date()
                    e_date = s_date

                libur_nasional = holidays.ID()
                jumlah_potong = 0
                curr = s_date

                while curr <= e_date:
                    if curr.weekday() < 5 and curr not in libur_nasional:
                        jumlah_potong += 1
                    curr += timedelta(days=1)

                if jumlah_potong > 0:
                    user_data = conn.execute("SELECT leave_balance FROM users WHERE id = ?", (izin['user_id'],)).fetchone()
                    sisa = user_data['leave_balance']

                    if sisa < jumlah_potong:
                        return JSONResponse({"status": "error", "pesan": f"Saldo tidak cukup! Sisa: {sisa}, Butuh: {jumlah_potong}"})

                    conn.execute("UPDATE users SET leave_balance = leave_balance - ? WHERE id = ?", (jumlah_potong, izin['user_id']))

            conn.execute("UPDATE izin SET status = 'Approved' WHERE id = ?", (izin_id,))
            if 'jam_estimasi' in izin.keys() and izin['jam_estimasi']:
                tipe_lower = (izin['tipe'] or '').lower()
                user_id = izin['user_id']
                tgl = izin['tanggal_mulai']
                jam_est = izin['jam_estimasi']
                waktu_full = f"{tgl} {jam_est}:00"

                if 'terlambat' in tipe_lower:
                    conn.execute("DELETE FROM absensi WHERE user_id=? AND date(waktu)=? AND tipe='Masuk'", (user_id, tgl))
                    conn.execute("""
                        INSERT INTO absensi (user_id, waktu, tipe, status_kehadiran, foto_path, latitude, longitude)
                        VALUES (?, ?, 'Masuk', ?, 'izin_approved.png', 0, 0)
                    """, (user_id, waktu_full, f"{izin['tipe']} (Approved)"))
                elif 'pulang cepat' in tipe_lower:
                    conn.execute("DELETE FROM absensi WHERE user_id=? AND date(waktu)=? AND tipe='Pulang'", (user_id, tgl))
                    conn.execute("""
                        INSERT INTO absensi (user_id, waktu, tipe, status_kehadiran, foto_path, latitude, longitude)
                        VALUES (?, ?, 'Pulang', ?, 'izin_approved.png', 0, 0)
                    """, (user_id, waktu_full, f"{izin['tipe']} (Approved)"))

            conn.commit()
            pesan_response = "Disetujui & Jam Absen diperbarui."

        emp = conn.execute("SELECT full_name, email FROM users WHERE id=?", (izin['user_id'],)).fetchone()
        if emp and emp['email']:
            if action == 'terima':
                status_indo = "DISETUJUI"
                color_main = "#059669"
            else:
                status_indo = "DITOLAK"
                color_main = "#dc2626"

            subject = f"Pemberitahuan Status {izin['tipe']}: {status_indo}"

            body = f"""
            <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 25px; border: 1px solid #e5e7eb; border-top: 4px solid {color_main}; border-radius: 8px;">
                <h3 style="color: #1f2937; margin-top: 0;">Pemberitahuan Status Pengajuan</h3>
                <p style="color: #4b5563; font-size: 14px;">Halo <strong>{emp['full_name']}</strong>,</p>
                <p style="color: #4b5563; font-size: 14px;">Berikut adalah rincian dan update status untuk pengajuan <strong>{izin['tipe']}</strong> Anda:</p>

                <table style="width: 100%; border-collapse: collapse; margin-top: 20px; margin-bottom: 20px; font-size: 14px;">
                    <tr>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; width: 35%; color: #6b7280;"><strong>Tanggal Mulai</strong></td>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #111827;">: {izin['tanggal_mulai']}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #6b7280;"><strong>Tanggal Selesai</strong></td>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #111827;">: {izin['tanggal_selesai']}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #6b7280;"><strong>Keterangan / Alasan</strong></td>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #111827;">: {izin['keterangan']}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #6b7280;"><strong>Status Akhir</strong></td>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6;">: <strong style="color: {color_main};">{status_indo}</strong></td>
                    </tr>
                </table>

                <p style="color: #6b7280; font-size: 12px; margin-top: 30px; border-top: 1px solid #e5e7eb; padding-top: 15px;">
                    Email ini dibuat secara otomatis oleh sistem KMS Absensi Apps. Mohon tidak membalas email ini.<br>
                    Silakan login ke aplikasi untuk melihat riwayat selengkapnya.
                </p>
            </div>
            """
            background_tasks.add_task(send_notification_email, subject, body, None, emp['email'])

        return JSONResponse({"status": "success", "pesan": pesan_response})

    except Exception as e:
        conn.rollback()
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.post("/api/approval_koreksi")
async def process_approval_koreksi(
    request: Request,
    background_tasks: BackgroundTasks,
    id: int = Form(...),
    action: str = Form(...)
):
    user = get_current_user(request)
    if not user or user['role'] not in ['admin', 'super_admin', 'client_admin', 'manager', 'supervisor', 'director']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    conn = get_db_connection()
    try:
        req = conn.execute("SELECT * FROM koreksi_absen WHERE id=?", (id,)).fetchone()
        if not req:
            return JSONResponse({"status": "error", "pesan": "Data tidak ditemukan"})

        if action == 'tolak':
            conn.execute("UPDATE koreksi_absen SET status='Rejected' WHERE id=?", (id,))
            msg = "Pengajuan koreksi ditolak."
            status_indo = "DITOLAK"
            color_code = "#dc2626"

        elif action == 'terima':
            conn.execute("UPDATE koreksi_absen SET status='Approved' WHERE id=?", (id,))

            if req['jam_masuk_baru'] and req['jam_masuk_baru'].strip() != "":
                conn.execute("DELETE FROM absensi WHERE user_id=? AND date(waktu)=? AND tipe='Masuk'", (req['user_id'], req['tanggal']))
                waktu_masuk = f"{req['tanggal']} {req['jam_masuk_baru']}:00"
                conn.execute("""
                    INSERT INTO absensi (user_id, waktu, tipe, status_kehadiran, foto_path, latitude, longitude)
                    VALUES (?, ?, 'Masuk', 'Koreksi Approved', 'manual_update', 0, 0)
                """, (req['user_id'], waktu_masuk))

            if req['jam_pulang_baru'] and req['jam_pulang_baru'].strip() != "":
                conn.execute("DELETE FROM absensi WHERE user_id=? AND date(waktu)=? AND tipe='Pulang'", (req['user_id'], req['tanggal']))
                waktu_pulang = f"{req['tanggal']} {req['jam_pulang_baru']}:00"
                conn.execute("""
                    INSERT INTO absensi (user_id, waktu, tipe, status_kehadiran, foto_path, latitude, longitude)
                    VALUES (?, ?, 'Pulang', 'Koreksi Approved', 'manual_update', 0, 0)
                """, (req['user_id'], waktu_pulang))

            msg = "Koreksi disetujui & data absensi diperbarui."
            status_indo = "DISETUJUI"
            color_code = "#059669"

        conn.commit()

        emp = conn.execute("SELECT full_name, email FROM users WHERE id=?", (req['user_id'],)).fetchone()
        if emp and emp['email']:
            subject = f"Pemberitahuan Status Koreksi Absen: {status_indo}"

            body = f"""
            <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 25px; border: 1px solid #e5e7eb; border-top: 4px solid {color_code}; border-radius: 8px;">
                <h3 style="color: #1f2937; margin-top: 0;">Pemberitahuan Status Koreksi Absen</h3>
                <p style="color: #4b5563; font-size: 14px;">Halo <strong>{emp['full_name']}</strong>,</p>
                <p style="color: #4b5563; font-size: 14px;">Berikut adalah rincian dan update status untuk usulan revisi jam absensi Anda:</p>

                <table style="width: 100%; border-collapse: collapse; margin-top: 20px; margin-bottom: 20px; font-size: 14px;">
                    <tr>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; width: 35%; color: #6b7280;"><strong>Tanggal Absen</strong></td>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #111827;">: {req['tanggal']}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #6b7280;"><strong>Usulan Jam Baru</strong></td>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #111827;">: Masuk {req['jam_masuk_baru']} s/d Pulang {req['jam_pulang_baru']}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #6b7280;"><strong>Alasan Koreksi</strong></td>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #111827;">: {req['alasan']}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6; color: #6b7280;"><strong>Status Akhir</strong></td>
                        <td style="padding: 10px 0; border-bottom: 1px solid #f3f4f6;">: <strong style="color: {color_code};">{status_indo}</strong></td>
                    </tr>
                </table>

                <p style="color: #6b7280; font-size: 12px; margin-top: 30px; border-top: 1px solid #e5e7eb; padding-top: 15px;">
                    Email ini dibuat secara otomatis oleh sistem KMS Absensi Apps. Mohon tidak membalas email ini.<br>
                    Silakan login ke aplikasi untuk melihat riwayat selengkapnya.
                </p>
            </div>
            """
            background_tasks.add_task(send_notification_email, subject, body, None, emp['email'])

        return JSONResponse({"status": "success", "pesan": msg})
    except Exception as e:
        conn.rollback()
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()


@router.get("/api/quick_action")
async def quick_action_handler(request: Request, background_tasks: BackgroundTasks, token: str):
    data = decode_email_token(token)
    if not data:
        return HTMLResponse("<h3>❌ Link kadaluarsa atau tidak valid (Token expired).</h3>", status_code=400)

    target_id = data.get("id")
    action = data.get("action")
    tipe_pengajuan = data.get("tipe")

    conn = get_db_connection()
    try:
        if tipe_pengajuan == 'izin':
            izin = conn.execute("SELECT * FROM izin WHERE id = ?", (target_id,)).fetchone()
            if not izin:
                return HTMLResponse("<h3>❌ Data pengajuan tidak ditemukan.</h3>")
            if izin['status'] != 'Pending':
                return HTMLResponse("<h3>⚠️ Pengajuan ini sudah diproses sebelumnya.</h3>")

            if action == 'tolak':
                conn.execute("UPDATE izin SET status = 'Rejected' WHERE id = ?", (target_id,))
                status_indo, color_main = "DITOLAK", "#dc2626"
            elif action == 'terima':
                tipe_rule = conn.execute("SELECT deducts_quota FROM leave_types WHERE name = ?", (izin['tipe'],)).fetchone()

                if tipe_rule and tipe_rule['deducts_quota'] == 1:
                    try:
                        s_date = datetime.strptime(izin['tanggal_mulai'], "%Y-%m-%d").date()
                        e_date = datetime.strptime(izin['tanggal_selesai'], "%Y-%m-%d").date()
                    except Exception:
                        s_date = datetime.strptime(izin['tanggal_mulai'], "%Y-%m-%d").date()
                        e_date = s_date

                    libur_nasional = holidays.ID()
                    jumlah_potong = 0
                    curr = s_date

                    while curr <= e_date:
                        if curr.weekday() < 5 and curr not in libur_nasional:
                            jumlah_potong += 1
                        curr += timedelta(days=1)

                    if jumlah_potong > 0:
                        user_data = conn.execute("SELECT leave_balance FROM users WHERE id = ?", (izin['user_id'],)).fetchone()
                        if user_data['leave_balance'] < jumlah_potong:
                            return HTMLResponse(f"<h3>❌ Gagal: Saldo cuti tidak cukup. Sisa: {user_data['leave_balance']}, Butuh: {jumlah_potong}</h3>")

                        conn.execute("UPDATE users SET leave_balance = leave_balance - ? WHERE id = ?", (jumlah_potong, izin['user_id']))

                conn.execute("UPDATE izin SET status = 'Approved' WHERE id = ?", (target_id,))
                if 'jam_estimasi' in izin.keys() and izin['jam_estimasi']:
                    tipe_lower = (izin['tipe'] or '').lower()
                    user_id = izin['user_id']
                    tgl = izin['tanggal_mulai']
                    jam_est = izin['jam_estimasi']
                    waktu_full = f"{tgl} {jam_est}:00"

                    if 'terlambat' in tipe_lower:
                        conn.execute("DELETE FROM absensi WHERE user_id=? AND date(waktu)=? AND tipe='Masuk'", (user_id, tgl))
                        conn.execute("""
                            INSERT INTO absensi (user_id, waktu, tipe, status_kehadiran, foto_path, latitude, longitude)
                            VALUES (?, ?, 'Masuk', ?, 'izin_approved.png', 0, 0)
                        """, (user_id, waktu_full, f"{izin['tipe']} (Approved)"))
                    elif 'pulang cepat' in tipe_lower:
                        conn.execute("DELETE FROM absensi WHERE user_id=? AND date(waktu)=? AND tipe='Pulang'", (user_id, tgl))
                        conn.execute("""
                            INSERT INTO absensi (user_id, waktu, tipe, status_kehadiran, foto_path, latitude, longitude)
                            VALUES (?, ?, 'Pulang', ?, 'izin_approved.png', 0, 0)
                        """, (user_id, waktu_full, f"{izin['tipe']} (Approved)"))

                status_indo, color_main = "DISETUJUI", "#059669"

            conn.commit()

            emp = conn.execute("SELECT full_name, email FROM users WHERE id=?", (izin['user_id'],)).fetchone()
            if emp and emp['email']:
                subject = f"Pemberitahuan Status {izin['tipe']}: {status_indo}"
                body = f"""
                <div style="font-family: Arial, sans-serif; max-width: 600px; padding: 25px; border-top: 4px solid {color_main}; border-radius: 8px;">
                    <h3>Status Pengajuan Anda: <strong style="color: {color_main};">{status_indo}</strong></h3>
                    <p>Pengajuan {izin['tipe']} pada tanggal {izin['tanggal_mulai']} s/d {izin['tanggal_selesai']} telah diproses.</p>
                </div>
                """
                background_tasks.add_task(send_notification_email, subject, body, None, emp['email'])

            return HTMLResponse(f"<div style='text-align:center; padding:50px; font-family:sans-serif;'><h2>✅ Pengajuan {izin['tipe']} {status_indo}</h2><p>Sistem telah diperbarui. Tab ini dapat ditutup.</p></div>")

        elif tipe_pengajuan == 'koreksi':
            req = conn.execute("SELECT * FROM koreksi_absen WHERE id=?", (target_id,)).fetchone()
            if not req:
                return HTMLResponse("<h3>❌ Data tidak ditemukan.</h3>")
            if req['status'] != 'Pending':
                return HTMLResponse("<h3>⚠️ Pengajuan ini sudah diproses sebelumnya.</h3>")

            if action == 'tolak':
                conn.execute("UPDATE koreksi_absen SET status='Rejected' WHERE id=?", (target_id,))
                status_indo, color_code = "DITOLAK", "#dc2626"
            elif action == 'terima':
                conn.execute("UPDATE koreksi_absen SET status='Approved' WHERE id=?", (target_id,))

                if req['jam_masuk_baru'] and req['jam_masuk_baru'].strip() != "":
                    conn.execute("DELETE FROM absensi WHERE user_id=? AND date(waktu)=? AND tipe='Masuk'", (req['user_id'], req['tanggal']))
                    conn.execute("INSERT INTO absensi (user_id, waktu, tipe, status_kehadiran, foto_path, latitude, longitude) VALUES (?, ?, 'Masuk', 'Koreksi Approved', 'manual_update', 0, 0)", (req['user_id'], f"{req['tanggal']} {req['jam_masuk_baru']}:00"))

                if req['jam_pulang_baru'] and req['jam_pulang_baru'].strip() != "":
                    conn.execute("DELETE FROM absensi WHERE user_id=? AND date(waktu)=? AND tipe='Pulang'", (req['user_id'], req['tanggal']))
                    conn.execute("INSERT INTO absensi (user_id, waktu, tipe, status_kehadiran, foto_path, latitude, longitude) VALUES (?, ?, 'Pulang', 'Koreksi Approved', 'manual_update', 0, 0)", (req['user_id'], f"{req['tanggal']} {req['jam_pulang_baru']}:00"))

                status_indo, color_code = "DISETUJUI", "#059669"

            conn.commit()

            emp = conn.execute("SELECT full_name, email FROM users WHERE id=?", (req['user_id'],)).fetchone()
            if emp and emp['email']:
                subject = f"Pemberitahuan Status Koreksi: {status_indo}"
                body = f"""
                <div style="font-family: Arial, sans-serif; max-width: 600px; padding: 25px; border-top: 4px solid {color_code}; border-radius: 8px;">
                    <h3>Status Koreksi Absen Anda: <strong style="color: {color_code};">{status_indo}</strong></h3>
                    <p>Usulan untuk tanggal {req['tanggal']} telah diproses.</p>
                </div>
                """
                background_tasks.add_task(send_notification_email, subject, body, None, emp['email'])

            return HTMLResponse(f"<div style='text-align:center; padding:50px; font-family:sans-serif;'><h2>✅ Koreksi Absen {status_indo}</h2><p>Sistem absensi telah diperbarui. Tab ini dapat ditutup.</p></div>")

    except Exception as e:
        conn.rollback()
        print(f"Error Quick Action: {e}")
        return HTMLResponse(f"<h3>❌ Terjadi kesalahan sistem: {str(e)}</h3>", status_code=500)
    finally:
        conn.close()


@router.get("/admin/export/karyawan")
async def export_master_karyawan(request: Request, include_resign: str = "false"):
    user = get_current_user(request)
    if not user:
        return RedirectResponse(url="/")

    db = get_db_connection()
    try:
        cursor = db.cursor()

        # --- CEK AKSES & SCOPE ---
        u_db = cursor.execute("SELECT role, department, akses_modul, akses_scope, akses_custom_dept FROM users WHERE id=?", (user['id'],)).fetchone()
        if not u_db:
            return RedirectResponse(url="/")

        user_role = u_db['role']
        user_akses = u_db['akses_modul'].split(',') if u_db['akses_modul'] else []
        user_scope = u_db['akses_scope']
        user_dept = u_db['department'].split(',')[0].strip() if u_db['department'] else ""
        user_custom_depts = u_db['akses_custom_dept'].split(',') if u_db['akses_custom_dept'] else []

        if user_role not in ['super_admin', 'admin'] and 'karyawan' not in user_akses:
            return RedirectResponse(url="/dashboard")

        # --- FILTER DATA SCOPE (PARAMETERIZED QUERY AMAN SQL INJECTION) ---
        filter_sql = ""
        params = []
        if user_role not in ['super_admin', 'admin']:
            if user_scope == 'departemen':
                filter_sql += " AND department LIKE ? "
                params.append(f"%{user_dept}%")
            elif user_scope == 'custom' and user_custom_depts:
                sub_users = []
                for d in user_custom_depts:
                    if d.strip():
                        sub_users.append("department LIKE ?")
                        params.append(f"%{d.strip()}%")
                if sub_users:
                    filter_sql += f" AND ({ ' OR '.join(sub_users) }) "

        if include_resign.lower() != "true":
            filter_sql += " AND is_active = 1 "

        cursor.execute(f"""
            SELECT
                employee_id, nik_perusahaan, full_name, username, email,
                role, department, position, status_karyawan, tanggal_lahir,
                join_date, resign_date, bpjs_kesehatan, bpjs_ketenagakerjaan, is_active
            FROM users
            WHERE role != 'super_admin' {filter_sql}
            ORDER BY is_active DESC, department ASC, full_name ASC
        """, params)
        users_data = cursor.fetchall()

        if not users_data:
            return JSONResponse({"status": "error", "pesan": "Tidak ada data karyawan."})

        raw_list = []
        for u in users_data:
            status_akun = "AKTIF" if u['is_active'] == 1 else "NONAKTIF / RESIGN"

            raw_list.append({
                "System ID (SID)": u['employee_id'],
                "NIK Perusahaan": u['nik_perusahaan'] if u['nik_perusahaan'] else "-",
                "Nama Lengkap": u['full_name'],
                "Username": u['username'],
                "Email Notifikasi": u['email'] if u['email'] else "-",
                "Hak Akses": str(u['role']).upper(),
                "Departemen": u['department'] if u['department'] else "-",
                "Jabatan": u['position'] if u['position'] else "-",
                "Status Kerja": u['status_karyawan'] if u['status_karyawan'] else "-",
                "Tanggal Lahir": u['tanggal_lahir'] if u['tanggal_lahir'] else "-",
                "Tanggal Join": u['join_date'] if u['join_date'] else "-",
                "Tanggal Resign": u['resign_date'] if u['resign_date'] else "-",
                "BPJS Kesehatan": u['bpjs_kesehatan'] if u['bpjs_kesehatan'] else "-",
                "BPJS Ketenagakerjaan (TK)": u['bpjs_ketenagakerjaan'] if u['bpjs_ketenagakerjaan'] else "-",
                "Status Akun": status_akun
            })

        df = pd.DataFrame(raw_list)

        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Master Data Karyawan')

            ws = writer.sheets['Master Data Karyawan']

            header_fill = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")
            header_font = Font(bold=True, color="FFFFFF", size=11)
            center_align = Alignment(horizontal="center", vertical="center")
            left_align = Alignment(horizontal="left", vertical="center")

            for cell in ws[1]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = center_align

            ws.row_dimensions[1].height = 28

            for col_idx in range(len(df.columns)):
                col_letter = get_column_letter(col_idx + 1)
                col_name = str(df.columns[col_idx])

                max_len = max(
                    df.iloc[:, col_idx].astype(str).map(len).max() if not df.empty else 0,
                    len(col_name)
                )
                ws.column_dimensions[col_letter].width = min(max_len + 4, 40)

            for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
                ws.row_dimensions[row[0].row].height = 20
                for cell in row:
                    if cell.column in [1, 2, 6, 10, 11, 12, 13, 14, 15]:
                        cell.alignment = center_align
                    else:
                        cell.alignment = left_align

        output.seek(0)
        filename = f"Master_Data_Karyawan_{get_wib_now().strftime('%Y%m%d')}.xlsx"

        return StreamingResponse(
            output,
            media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )

    except Exception as e:
        return JSONResponse({"status": "error", "pesan": f"Gagal mengekspor data: {str(e)}"})
    finally:
        db.close()


@router.post("/api/approval_darurat")
async def process_approval_darurat(
    request: Request,
    background_tasks: BackgroundTasks,
    id: int = Form(...),
    action: str = Form(...)
):
    user = get_current_user(request)
    if not user or user['role'] not in ['admin', 'super_admin', 'client_admin', 'manager', 'supervisor', 'director']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak"}, 403)

    conn = get_db_connection()
    try:
        req = conn.execute("SELECT * FROM absen_darurat WHERE id=?", (id,)).fetchone()
        if not req:
            return JSONResponse({"status": "error", "pesan": "Data tidak ditemukan"})

        if action == 'tolak':
            conn.execute("UPDATE absen_darurat SET status='Rejected' WHERE id=?", (id,))
            msg = "Absen darurat ditolak."
            status_indo = "DITOLAK"
            color_code = "#dc2626"
        elif action == 'terima':
            conn.execute("UPDATE absen_darurat SET status='Approved' WHERE id=?", (id,))

            conn.execute("""
                INSERT INTO absensi (user_id, waktu, tipe, status_kehadiran, foto_path, latitude, longitude)
                VALUES (?, ?, ?, 'Darurat Approved', 'darurat.png', ?, ?)
            """, (req['user_id'], req['waktu'], req['tipe'], req['latitude'], req['longitude']))
            msg = "Absen darurat disetujui & tercatat di sistem."
            status_indo = "DISETUJUI"
            color_code = "#059669"

        conn.commit()

        emp = conn.execute("SELECT full_name, email FROM users WHERE id=?", (req['user_id'],)).fetchone()
        if emp and emp['email']:
            subject = f"Pemberitahuan Status Absen Darurat ({req['tipe']}): {status_indo}"
            body = f"""
            <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 25px; border: 1px solid #e5e7eb; border-top: 4px solid {color_code}; border-radius: 8px;">
                <h3 style="color: #1f2937; margin-top: 0;">Status Pengajuan Absen Darurat</h3>
                <p style="color: #4b5563; font-size: 14px;">Halo <strong>{emp['full_name']}</strong>,</p>
                <p style="color: #4b5563; font-size: 14px;">Pengajuan absen darurat <strong>{req['tipe']}</strong> pada <strong>{req['waktu']}</strong> telah <strong style="color: {color_code};">{status_indo}</strong>.</p>
            </div>
            """
            background_tasks.add_task(send_notification_email, subject, body, None, emp['email'])

        return JSONResponse({"status": "success", "pesan": msg})
    except Exception as e:
        conn.rollback()
        return JSONResponse({"status": "error", "pesan": str(e)})
    finally:
        conn.close()

@router.get("/admin/export/keterlambatan")
async def export_keterlambatan(
    request: Request,
    start_date: str = None,
    end_date: str = None,
    dept: str = "all"
):
    user = get_current_user(request)
    if not user or user['role'] not in ['super_admin', 'admin', 'client_admin']:
        return JSONResponse({"status": "error", "pesan": "Akses ditolak."}, status_code=403)

    wib_now = get_wib_now()
    if not start_date or not end_date:
        start_date = wib_now.strftime("%Y-%m-01")
        end_date = wib_now.strftime("%Y-%m-%d")

    conn = get_db_connection()
    try:
        absensi_cols = [c['name'] for c in conn.execute("PRAGMA table_info(absensi)").fetchall()]
        date_col = "a.waktu" if "waktu" in absensi_cols else "a.tanggal"

        if "status_kehadiran" in absensi_cols:
            late_condition = "(a.status_kehadiran LIKE '%Terlambat%' AND a.status_kehadiran NOT LIKE '%Approved%')"
            status_col = "a.status_kehadiran"
        elif "status_masuk" in absensi_cols:
            late_condition = "(a.status_masuk LIKE '%Terlambat%' AND a.status_masuk NOT LIKE '%Approved%')"
            status_col = "a.status_masuk"
        else:
            late_condition = "(a.status LIKE '%Terlambat%' AND a.status NOT LIKE '%Approved%')"
            status_col = "a.status"

        dept_filter = ""
        params = [start_date, end_date]
        if dept and dept != "all":
            dept_filter = " AND u.department LIKE ? "
            params.append(f"%{dept}%")

        schedules_cache = {r['id']: dict(r) for r in conn.execute("SELECT * FROM work_schedules").fetchall()}

        rows = conn.execute(
            f"""
            SELECT
                u.id as user_id, u.employee_id, u.nik_perusahaan, u.full_name, u.department,
                u.shift_start, u.shift_start_sabtu, u.work_days, u.schedule_id,
                DATE({date_col}) as tanggal,
                STRFTIME('%H:%M', {date_col}) as jam_masuk,
                {status_col} as status_kehadiran
            FROM absensi a
            JOIN users u ON a.user_id = u.id
            WHERE DATE({date_col}) >= ? AND DATE({date_col}) <= ?
              AND {late_condition}
              AND u.is_active = 1 {dept_filter}
            ORDER BY DATE({date_col}) DESC, u.full_name ASC
            """,
            params
        ).fetchall()

        if not rows:
            return JSONResponse({"status": "error", "pesan": "Tidak ada data keterlambatan pada rentang tanggal ini."})

        def format_durasi(menit):
            if menit <= 0:
                return "0m"
            jam = menit // 60
            sisa = menit % 60
            return f"{jam}j {sisa}m" if jam > 0 and sisa > 0 else (f"{jam} jam" if jam > 0 else f"{menit}m")

        detail_list = []
        rekap_map = {}

        for r in rows:
            r_dict = dict(r)
            tgl_obj = datetime.strptime(r_dict['tanggal'], "%Y-%m-%d").date()
            sched_log = resolve_user_schedule(r_dict, tgl_obj, schedules_cache=schedules_cache)
            active_start = sched_log["shift_start"] or "08:00"

            menit_telat = 0
            try:
                dt_masuk = datetime.strptime(r_dict['jam_masuk'], "%H:%M")
                dt_start = datetime.strptime(active_start, "%H:%M")
                if dt_masuk > dt_start:
                    menit_telat = int((dt_masuk - dt_start).total_seconds() / 60)
            except Exception:
                pass

            nik_p = r_dict['nik_perusahaan'] or "-"
            dept_val = r_dict['department'] or "-"

            detail_list.append({
                "Tanggal": r_dict['tanggal'],
                "System ID (SID)": r_dict['employee_id'],
                "NIK Perusahaan": nik_p,
                "Nama Karyawan": r_dict['full_name'],
                "Departemen": dept_val,
                "Jadwal Masuk": active_start,
                "Jam Masuk": r_dict['jam_masuk'],
                "Terlambat (Menit)": menit_telat,
                "Durasi": format_durasi(menit_telat),
                "Status": r_dict['status_kehadiran']
            })

            uid = r_dict['user_id']
            if uid not in rekap_map:
                rekap_map[uid] = {
                    "System ID (SID)": r_dict['employee_id'],
                    "NIK Perusahaan": nik_p,
                    "Nama Karyawan": r_dict['full_name'],
                    "Departemen": dept_val,
                    "Frekuensi Terlambat": 0,
                    "Total Terlambat (Menit)": 0
                }
            rekap_map[uid]["Frekuensi Terlambat"] += 1
            rekap_map[uid]["Total Terlambat (Menit)"] += menit_telat

        rekap_list = sorted(
            rekap_map.values(),
            key=lambda x: (x["Frekuensi Terlambat"], x["Total Terlambat (Menit)"]),
            reverse=True
        )
        for item in rekap_list:
            item["Total Durasi"] = format_durasi(item["Total Terlambat (Menit)"])

        df_rekap = pd.DataFrame(rekap_list)
        df_detail = pd.DataFrame(detail_list)

        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df_rekap.to_excel(writer, index=False, sheet_name='Rekap Keterlambatan')
            df_detail.to_excel(writer, index=False, sheet_name='Detail Keterlambatan')

            header_fill = PatternFill(start_color="D97706", end_color="D97706", fill_type="solid")
            header_font = Font(bold=True, color="FFFFFF")

            for sheet_name, df_curr in [('Rekap Keterlambatan', df_rekap), ('Detail Keterlambatan', df_detail)]:
                ws = writer.sheets[sheet_name]
                for cell in ws[1]:
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                ws.row_dimensions[1].height = 24

                for col_idx in range(len(df_curr.columns)):
                    col_letter = get_column_letter(col_idx + 1)
                    col_name = str(df_curr.columns[col_idx])
                    max_len = max(df_curr.iloc[:, col_idx].astype(str).map(len).max(), len(col_name))
                    ws.column_dimensions[col_letter].width = min(max_len + 4, 45)

        output.seek(0)
        dept_label = f"_{dept}" if dept and dept != "all" else ""
        filename = f"Laporan_Keterlambatan{dept_label}_{start_date}_sd_{end_date}.xlsx"

        return StreamingResponse(
            output,
            media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
    except Exception as e:
        return JSONResponse({"status": "error", "pesan": f"Gagal export keterlambatan: {str(e)}"}, status_code=500)
    finally:
        conn.close()