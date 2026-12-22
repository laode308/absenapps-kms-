from fastapi import APIRouter, Request, Form
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from security import pwd_context, get_current_user 
from database import get_db_connection

router = APIRouter()
templates = Jinja2Templates(directory="templates")

@router.get("/")
async def login_page(request: Request):
    # Jika user sudah login, arahkan langsung ke dashboard
    if get_current_user(request): 
        return RedirectResponse(url="/dashboard", status_code=303)
    
    # Render halaman login dengan Header Anti-Cache
    response = templates.TemplateResponse("login.html", {"request": request})
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response

@router.post("/auth/login")
async def login_process(request: Request, username: str = Form(...), password: str = Form(...)):
    conn = get_db_connection()
    user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    
    if user:
        stored_pass = user['password']
        is_valid = False
        migrated = False

        # Coba verifikasi hash normal
        try:
            if pwd_context.verify(password, stored_pass):
                is_valid = True
        except:
            pass # Lanjut ke pengecekan plain text
        
        # Cek apakah password masih berupa plain text (User Lama)
        if not is_valid and stored_pass == password:
            is_valid = True
            migrated = True
        
        if is_valid:
            # Cek status keaktifan akun
            if user['is_active'] != 1: 
                conn.close()
                res = templates.TemplateResponse(
                    "login.html", 
                    {"request": request, "error": "Akun Anda telah dinonaktifkan!"},
                    status_code=400
                )
                res.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
                return res
            
            # --- AUTO MIGRATION (Amankan password user lama ke bcrypt) ---
            if migrated:
                new_hash = pwd_context.hash(password)
                conn.execute("UPDATE users SET password = ? WHERE id = ?", (new_hash, user['id']))
                conn.commit()

            u_dict = dict(user)
            punya_akses_modul = bool(u_dict.get("akses_modul") and u_dict["akses_modul"].strip() != "")

            # Proteksi Session Fixation: Bersihkan sesi lama sebelum membuat yang baru
            request.session.clear()

            # Simpan data user ke sesi (Dapat dibaca oleh security.get_current_user)
            request.session["user"] = {
                "id": u_dict["id"], 
                "username": u_dict["username"], 
                "full_name": u_dict["full_name"],
                "role": u_dict["role"], 
                "department": u_dict["department"],
                "company_code": u_dict.get("company_code", "INTERNAL"),
                "profile_pic": u_dict.get("profile_pic"),
                "punya_akses_modul": punya_akses_modul
            }
            conn.close()
            
            # Redirect berdasarkan Role
            target_url = "/admin" if u_dict["role"] in ["super_admin", "client_admin", "admin"] else "/dashboard"
            return RedirectResponse(url=target_url, status_code=303)

    conn.close()
    
    # Respon Gagal Login
    res = templates.TemplateResponse(
        "login.html", 
        {"request": request, "error": "Username atau Password Salah!"},
        status_code=400
    )
    res.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    res.headers["Pragma"] = "no-cache"
    return res

@router.get("/auth/login")
async def login_get_handler():
    return RedirectResponse(url="/", status_code=303)

@router.get("/auth/logout")
async def logout(request: Request):
    request.session.clear()
    
    response = RedirectResponse(url="/", status_code=303)
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response