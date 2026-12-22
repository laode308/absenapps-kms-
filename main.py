import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from starlette.middleware.sessions import SessionMiddleware
from config import SECRET_KEY, IS_PROD
from database import init_db, run_db_migration
from routers import auth, admin, employee, api 
from auto_backup import start_backup_worker
from auto_birthday import start_birthday_worker

# 1. Inisialisasi Aplikasi
app = FastAPI(title="Sistem Absensi", docs_url=None, redoc_url=None, openapi_url=None)

# 2. Middleware Session
app.add_middleware(SessionMiddleware, 
    secret_key=SECRET_KEY, 
    max_age=2592000,
    
    # 1. Wajib True karena Nginx Anda sudah HTTPS
    https_only=True, 
    
    # 2. Wajib "Lax" agar cookie tidak hilang saat Redirect (303 -> GET)
    same_site="Lax"   
)

# 3. Mount Static Files
app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

# 4. Include Routers (Menyatukan file-file tadi)
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(employee.router)
app.include_router(api.router)

# 5. Event saat aplikasi jalan
@app.on_event("startup")
def on_startup():
    init_db()          # Init database
    run_db_migration() # Cek kolom baru
    start_backup_worker()
    start_birthday_worker()
    
    print("🚀 Aplikasi Berjalan dengan Struktur Modular!")

@app.get("/sw.js")
async def get_service_worker():
    return FileResponse("static/sw.js", media_type="application/javascript")

if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)