import os
import pytz
from fastapi.templating import Jinja2Templates
from dotenv import load_dotenv

load_dotenv()

# --- KONFIGURASI DASAR ---
SECRET_KEY = os.getenv("SECRET_KEY")

if not SECRET_KEY:
    # Matikan aplikasi jika tidak ada kunci di .env
    print("⛔ CRITICAL ERROR: SECRET_KEY tidak ditemukan di file .env!")
    print("   Silakan buat file .env dan isi: SECRET_KEY=karakter_acak_panjang")
    sys.exit(1)

IS_PROD = os.getenv("ENV_MODE") == "production"

# --- TIMEZONE ---
WIB = pytz.timezone('Asia/Jakarta')

# --- FOLDER PATHS ---
UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

# --- TEMPLATES ---
templates = Jinja2Templates(directory="templates")

# Tambahkan di bagian bawah file
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD")