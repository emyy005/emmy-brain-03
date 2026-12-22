import hashlib
import hmac
import io
import json
import os
import secrets
import shutil
import sqlite3
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Cookie, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data", "apexvault.db")
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

app = FastAPI(title="ApexVault Capital — Anchorage, AK & Toronto, ON • 2026")
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

SECRET_KEY = os.environ.get("APEX_SECRET_KEY", "apexvault-prod-secret-change-me-2026")
AI_BOT_SIGNATURES = [
    "gptbot", "chatgpt-user", "claudebot", "perplexitybot",
    "google-extended", "headlesschrome", "playwright", "puppeteer",
    "curl/", "python-requests"
]

def hash_password(password: str, salt: Optional[str] = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000)
    return f"{salt}${dk.hex()}"

def verify_password(password: str, stored: str) -> bool:
    try:
        salt, _ = stored.split("$", 1)
        return hmac.compare_digest(hash_password(password, salt), stored)
    except Exception:
        return False

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        full_name TEXT NOT NULL DEFAULT '',
        role TEXT NOT NULL DEFAULT 'user',
        is_active INTEGER NOT NULL DEFAULT 1,
        kyc_status TEXT NOT NULL DEFAULT 'pending',
        inviter_code TEXT NOT NULL DEFAULT '',
        balance_usd REAL NOT NULL DEFAULT 0.0,
        notifications INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS sessions (
        token TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        expires_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS custody_wallets (
        asset TEXT PRIMARY KEY,
        network TEXT NOT NULL,
        address TEXT NOT NULL,
        memo TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS strategies (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        asset TEXT NOT NULL,
        apy_range TEXT NOT NULL,
        apy_numeric REAL NOT NULL,
        lockup_days INTEGER NOT NULL,
        risk_tier TEXT NOT NULL,
        min_allocation REAL NOT NULL,
        description TEXT NOT NULL,
        is_active INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS deposits (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        asset TEXT NOT NULL,
        amount_usd REAL NOT NULL,
        txid TEXT NOT NULL,
        strategy_id INTEGER,
        status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS withdrawals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        asset TEXT NOT NULL,
        amount_usd REAL NOT NULL,
        destination_address TEXT NOT NULL,
        outbound_txid TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS invoices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        invoice_number TEXT UNIQUE NOT NULL,
        deposit_id INTEGER,
        user_id INTEGER NOT NULL,
        client_email TEXT NOT NULL,
        asset TEXT NOT NULL,
        amount_usd REAL NOT NULL,
        txid TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'issued',
        issued_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS tracked_wallets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        label TEXT NOT NULL,
        network TEXT NOT NULL,
        address TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS public_ledger (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        asset TEXT NOT NULL,
        amount_usd REAL NOT NULL,
        masked_txid TEXT NOT NULL,
        settled_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS testimonials (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        author TEXT NOT NULL,
        location TEXT NOT NULL,
        amount_withdrawn TEXT NOT NULL,
        quote TEXT NOT NULL,
        rating INTEGER NOT NULL DEFAULT 5,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS chat_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        sender_role TEXT NOT NULL,
        message TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS announcements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        message TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS activity_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        event_type TEXT NOT NULL,
        path TEXT NOT NULL,
        metadata TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL
    );
    """)

    now = utc_now_iso()
    if cur.execute("SELECT COUNT(*) FROM custody_wallets").fetchone()[0] == 0:
        cur.executemany(
            "INSERT INTO custody_wallets (asset, network, address, memo, updated_at) VALUES (?, ?, ?, ?, ?)",
            [
                ("BTC", "Bitcoin Native SegWit", "bc1qapexvault00000000000000000000000btc", "", now),
                ("ETH", "Ethereum Mainnet (ERC20)", "0xApexVault000000000000000000000000000ETH", "", now),
                ("USDT-TRC20", "Tron Network (TRC20)", "TApexVault9xTreasury0000000000000USDT", "", now),
                ("USDT-ERC20", "Ethereum Network (ERC20)", "0xApexVaultUSDT000000000000000000000ERC20", "", now),
                ("USDC", "Base / Ethereum", "0xApexVaultUSDC0000000000000000000000USDC", "", now),
                ("BNB", "BNB Smart Chain (BEP20)", "0xApexVaultBNB0000000000000000000000BEP20", "", now),
                ("SOL", "Solana Mainnet", "ApexVaultSo1anaTreasury00000000000000SOL", "", now),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM strategies").fetchone()[0] == 0:
        cur.executemany(
            """INSERT INTO strategies (name, asset, apy_range, apy_numeric, lockup_days, risk_tier, min_allocation, description, is_active)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)""",
            [
                ("North America Treasury Vault", "USDT / USDC", "6.2% – 7.4%", 6.8, 30, "Low", 1000.0,
                 "Over-collateralized stablecoin liquidity desks settled across regulated North American venues."),
                ("BTC Cold Reserve Yield", "Bitcoin (BTC)", "4.8% – 6.9%", 5.8, 60, "Moderate", 2500.0,
                 "Hardware-enclave BTC custody paired with conservative covered-call overlays."),
                ("ETH, SOL & L2 Validator Desk", "ETH / SOL / BNB", "9.5% – 14.8%", 12.1, 90, "Elevated", 500.0,
                 "Delegated staking and Layer-2 treasury rebalancing with automated drawdown guards."),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM public_ledger").fetchone()[0] == 0:
        cur.executemany(
            "INSERT INTO public_ledger (asset, amount_usd, masked_txid, settled_at) VALUES (?, ?, ?, ?)",
            [
                ("BTC", 42500.0, "bc1q...9e12", now),
                ("USDT-TRC20", 18000.0, "T9x2...7f44", now),
                ("ETH", 9400.0, "0x8a4f...3c91", now),
                ("SOL", 6200.0, "5xKp...8vQ2", now),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM testimonials").fetchone()[0] == 0:
        cur.executemany(
            "INSERT INTO testimonials (author, location, amount_withdrawn, quote, rating, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("Sarah M.", "Anchorage, Alaska, USA", "$18,450", "Withdrew my first quarter yield in USDT-TRC20 in under 15 minutes with a verified invoice.", 5, now),
                ("David K.", "Toronto, Ontario, Canada", "$64,200", "The custody wallet dashboard and live support desk make tracking BTC and ETH allocations effortless.", 5, now),
                ("Elena R.", "Vancouver, BC, Canada", "$12,800", "Clear projections, fast verification, and real human responses inside the Treasury Chat.", 5, now),
                ("Michael T.", "Fairbanks, Alaska, USA", "$31,000", "Moved my idle stablecoins into the Treasury Vault and love seeing daily compounded growth.", 5, now),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM announcements").fetchone()[0] == 0:
        cur.execute(
            "INSERT INTO announcements (message, active, created_at) VALUES (?, 1, ?)",
            ("ApexVault Capital (Anchorage, AK & Toronto, ON • 2026) — 7 crypto custody rails, instant checkout & 24/7 live Treasury Chat active.", now),
        )

    if cur.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        cur.execute(
            """INSERT INTO users (email, password_hash, full_name, role, is_active, kyc_status, inviter_code, balance_usd, created_at)
               VALUES (?, ?, ?, 'admin', 1, 'verified', '', 0.0, ?)""",
            ("admin@apexvault.local", hash_password("Admin1234!"), "ApexVault Admin", now),
        )
        cur.execute(
            """INSERT INTO users (email, password_hash, full_name, role, is_active, kyc_status, inviter_code, balance_usd, created_at)
               VALUES (?, ?, ?, 'user', 1, 'verified', 'APEX-2026', 12500.0, ?)""",
            ("demo@apexvault.local", hash_password("Demo1234!"), "Demo Investor", now),
        )
        demo_id = cur.lastrowid
        cur.execute(
            """INSERT INTO deposits (user_id, asset, amount_usd, txid, strategy_id, status, created_at)
               VALUES (?, 'USDT-TRC20', 12500.0, '0xdemo_seed_txid_9901', 1, 'approved', ?)""",
            (demo_id, now),
        )
        dep_id = cur.lastrowid
        cur.execute(
            """INSERT INTO invoices (invoice_number, deposit_id, user_id, client_email, asset, amount_usd, txid, status, issued_at)
               VALUES (?, ?, ?, 'demo@apexvault.local', 'USDT-TRC20', 12500.0, '0xdemo_seed_txid_9901', 'issued', ?)""",
            ("INV-AV-1001", dep_id, demo_id, now),
        )
        cur.execute(
            "INSERT INTO chat_messages (user_id, sender_role, message, created_at) VALUES (?, 'admin', 'Welcome to ApexVault Treasury Desk! Ask us anything about deposits, wallets, or withdrawals.', ?)",
            (demo_id, now),
        )
        cur.executemany(
            "INSERT INTO tracked_wallets (user_id, label, network, address, created_at) VALUES (?, ?, ?, ?, ?)",
            [
                (demo_id, "Ethereum Beacon Deposit", "ETHEREUM", "0x00000000219ab540356cBB839Cbe05303d7705Fa", now),
                (demo_id, "Cold BTC Reserve", "BITCOIN", "34xp4vRoCGJym3xR7yCVPFHoCNxv4Twseo", now),
            ],
        )

    conn.commit()
    conn.close()

init_db()

def get_current_user(session_token: Optional[str]) -> Optional[dict]:
    if not session_token:
        return None
    conn = get_db()
    row = conn.execute(
        """SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token = ? AND s.expires_at > ?""",
        (session_token, datetime.now(timezone.utc).isoformat()),
    ).fetchone()
    conn.close()
    if not row or not row["is_active"]:
        return None
    return dict(row)

def log_event(user_id: Optional[int], event_type: str, path: str, metadata: Optional[dict] = None):
    conn = get_db()
    conn.execute(
        "INSERT INTO activity_logs (user_id, event_type, path, metadata, created_at) VALUES (?, ?, ?, ?, ?)",
        (user_id, event_type, path, json.dumps(metadata or {}), utc_now_iso()),
    )
    conn.commit()
    conn.close()

def create_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    exp = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    conn = get_db()
    conn.execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)", (token, user_id, exp))
    conn.commit()
    conn.close()
    return token

def base_ctx(request: Request, user: Optional[dict], active: str, **kwargs):
    conn = get_db()
    ann = conn.execute("SELECT message FROM announcements WHERE active = 1 ORDER BY id DESC LIMIT 1").fetchone()
    conn.close()
    return {"request": request, "user": user, "active": active, "announcement": ann["message"] if ann else None, **kwargs}

# ----------------- Public Pages -----------------
@app.get("/", response_class=HTMLResponse)
async def home(request: Request, apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    conn = get_db()
    ledger = [dict(r) for r in conn.execute("SELECT * FROM public_ledger ORDER BY id DESC LIMIT 10").fetchall()]
    strats = [dict(r) for r in conn.execute("SELECT * FROM strategies WHERE is_active = 1").fetchall()]
    testims = [dict(r) for r in conn.execute("SELECT * FROM testimonials ORDER BY id DESC LIMIT 12").fetchall()]
    conn.close()
    return templates.TemplateResponse("index.html", base_ctx(request, user, "home", ledger=ledger, strategies=strats, testimonials=testims))

@app.get("/strategies", response_class=HTMLResponse)
async def strategies_page(request: Request, apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    conn = get_db()
    strats = [dict(r) for r in conn.execute("SELECT * FROM strategies WHERE is_active = 1 ORDER BY apy_numeric ASC").fetchall()]
    conn.close()
    return templates.TemplateResponse("strategies.html", base_ctx(request, user, "strategies", strategies=strats))

@app.get("/tracker", response_class=HTMLResponse)
async def tracker_page(request: Request, apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    conn = get_db()
    wallets = [dict(r) for r in conn.execute("SELECT * FROM tracked_wallets WHERE user_id = ? ORDER BY id DESC", (user["id"],)).fetchall()] if user else []
    conn.close()
    return templates.TemplateResponse("tracker.html", base_ctx(request, user, "tracker", wallets=wallets))

@app.post("/tracker/add")
async def tracker_add(label: str = Form(...), network: str = Form(...), address: str = Form(...), apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user:
        return RedirectResponse("/auth?mode=signin", status_code=303)
    conn = get_db()
    conn.execute("INSERT INTO tracked_wallets (user_id, label, network, address, created_at) VALUES (?, ?, ?, ?, ?)", (user["id"], label.strip(), network.strip().upper(), address.strip(), utc_now_iso()))
    conn.commit()
    conn.close()
    return RedirectResponse("/tracker", status_code=303)

@app.get("/security", response_class=HTMLResponse)
async def security_page(request: Request, apex_session: Optional[str] = Cookie(default=None)):
    return templates.TemplateResponse("security.html", base_ctx(request, get_current_user(apex_session), "security"))

# ----------------- Auth -----------------
@app.get("/auth", response_class=HTMLResponse)
async def auth_page(request: Request, mode: str = "signin", error: str = "", apex_session: Optional[str] = Cookie(default=None)):
    return templates.TemplateResponse("auth.html", base_ctx(request, get_current_user(apex_session), "auth", mode=mode, error=error))

@app.post("/auth/signin")
async def auth_signin(email: str = Form(...), password: str = Form(...)):
    conn = get_db()
    u = conn.execute("SELECT * FROM users WHERE lower(email) = lower(?)", (email.strip(),)).fetchone()
    conn.close()
    if not u or not verify_password(password, u["password_hash"]):
        return RedirectResponse("/auth?mode=signin&error=Invalid+email+or+password", status_code=303)
    if not u["is_active"]:
        return RedirectResponse("/auth?mode=signin&error=Account+is+suspended", status_code=303)
    token = create_session(u["id"])
    log_event(u["id"], "auth.signed_in", "/auth")
    resp = RedirectResponse("/admin" if u["role"] == "admin" else "/dashboard", status_code=303)
    resp.set_cookie("apex_session", token, httponly=True, samesite="lax", max_age=7 * 86400)
    return resp

@app.post("/auth/register")
async def auth_register(full_name: str = Form(...), email: str = Form(...), password: str = Form(...), inviter_code: str = Form(default="")):
    if len(password) < 6:
        return RedirectResponse("/auth?mode=register&error=Password+must+be+at+least+6+characters", status_code=303)
    conn = get_db()
    if conn.execute("SELECT id FROM users WHERE lower(email) = lower(?)", (email.strip(),)).fetchone():
        conn.close()
        return RedirectResponse("/auth?mode=register&error=Email+already+registered", status_code=303)
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO users (email, password_hash, full_name, role, is_active, kyc_status, inviter_code, balance_usd, created_at)
           VALUES (?, ?, ?, 'user', 1, 'pending', ?, 0.0, ?)""",
        (email.strip().lower(), hash_password(password), full_name.strip(), inviter_code.strip(), utc_now_iso()),
    )
    user_id = cur.lastrowid
    conn.execute("INSERT INTO chat_messages (user_id, sender_role, message, created_at) VALUES (?, 'admin', 'Welcome to ApexVault Capital! Let us know if you need help funding your vault.', ?)", (user_id, utc_now_iso()))
    conn.commit()
    conn.close()
    token = create_session(user_id)
    resp = RedirectResponse("/dashboard?welcome=1", status_code=303)
    resp.set_cookie("apex_session", token, httponly=True, samesite="lax", max_age=7 * 86400)
    return resp

@app.get("/auth/logout")
@app.post("/auth/logout")
async def auth_logout(apex_session: Optional[str] = Cookie(default=None)):
    if apex_session:
        conn = get_db()
        conn.execute("DELETE FROM sessions WHERE token = ?", (apex_session,))
        conn.commit()
        conn.close()
    resp = RedirectResponse("/", status_code=303)
    resp.delete_cookie("apex_session")
    return resp

# ----------------- Dashboard -----------------
@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard_page(request: Request, msg: str = "", welcome: str = "", apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user:
        return RedirectResponse("/auth?mode=signin", status_code=303)
    conn = get_db()
    wallets = [dict(r) for r in conn.execute("SELECT * FROM custody_wallets").fetchall()]
    strats = [dict(r) for r in conn.execute("SELECT * FROM strategies WHERE is_active = 1").fetchall()]
    deposits = [dict(r) for r in conn.execute("SELECT * FROM deposits WHERE user_id = ? ORDER BY id DESC", (user["id"],)).fetchall()]
    withdrawals = [dict(r) for r in conn.execute("SELECT * FROM withdrawals WHERE user_id = ? ORDER BY id DESC", (user["id"],)).fetchall()]
    invoices = [dict(r) for r in conn.execute("SELECT * FROM invoices WHERE user_id = ? ORDER BY id DESC", (user["id"],)).fetchall()]
    chats = [dict(r) for r in conn.execute("SELECT * FROM chat_messages WHERE user_id = ? ORDER BY id ASC", (user["id"],)).fetchall()]
    conn.close()
    bal = float(user["balance_usd"])
    growth = {
        "daily_est": round(bal * 0.0022, 2),
        "monthly_est": round(bal * 0.068, 2),
        "yearly_est": round(bal * 0.85, 2),
    }
    return templates.TemplateResponse("dashboard.html", base_ctx(request, user, "dashboard", wallets=wallets, strategies=strats, deposits=deposits, withdrawals=withdrawals, invoices=invoices, chats=chats, growth=growth, msg=msg, welcome=welcome))

@app.post("/dashboard/deposit")
async def submit_deposit(asset: str = Form(...), amount_usd: float = Form(...), txid: str = Form(...), strategy_id: int = Form(default=1), apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user:
        return RedirectResponse("/auth?mode=signin", status_code=303)
    if amount_usd <= 0:
        return RedirectResponse("/dashboard?msg=Amount+must+be+greater+than+0", status_code=303)
    conn = get_db()
    conn.execute("INSERT INTO deposits (user_id, asset, amount_usd, txid, strategy_id, status, created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?)", (user["id"], asset.strip().upper(), float(amount_usd), txid.strip(), int(strategy_id), utc_now_iso()))
    conn.commit()
    conn.close()
    log_event(user["id"], "deposit.submitted", "/dashboard", {"asset": asset, "amount_usd": amount_usd})
    return RedirectResponse("/dashboard?msg=Payment+proof+submitted.+Treasury+Desk+will+verify+and+credit+your+vault.", status_code=303)

@app.post("/dashboard/withdraw")
async def submit_withdrawal(asset: str = Form(...), amount_usd: float = Form(...), destination_address: str = Form(...), apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user:
        return RedirectResponse("/auth?mode=signin", status_code=303)
    if amount_usd <= 0 or amount_usd > float(user["balance_usd"]):
        return RedirectResponse("/dashboard?msg=Insufficient+balance", status_code=303)
    conn = get_db()
    conn.execute("INSERT INTO withdrawals (user_id, asset, amount_usd, destination_address, status, created_at) VALUES (?, ?, ?, ?, 'pending', ?)", (user["id"], asset.strip().upper(), float(amount_usd), destination_address.strip(), utc_now_iso()))
    conn.commit()
    conn.close()
    return RedirectResponse("/dashboard?msg=Withdrawal+request+submitted.", status_code=303)

@app.post("/dashboard/chat")
async def client_chat(message: str = Form(...), apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user:
        return RedirectResponse("/auth?mode=signin", status_code=303)
    if message.strip():
        conn = get_db()
        conn.execute("INSERT INTO chat_messages (user_id, sender_role, message, created_at) VALUES (?, 'user', ?, ?)", (user["id"], message.strip(), utc_now_iso()))
        conn.commit()
        conn.close()
    return RedirectResponse("/dashboard#chat", status_code=303)

# ----------------- Settings -----------------
@app.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request, msg: str = "", apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user:
        return RedirectResponse("/auth?mode=signin", status_code=303)
    return templates.TemplateResponse("settings.html", base_ctx(request, user, "settings", msg=msg))

@app.post("/settings/profile")
async def update_profile(full_name: str = Form(...), inviter_code: str = Form(default=""), notifications: Optional[str] = Form(default=None), apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user:
        return RedirectResponse("/auth?mode=signin", status_code=303)
    conn = get_db()
    conn.execute("UPDATE users SET full_name = ?, inviter_code = ?, notifications = ? WHERE id = ?", (full_name.strip(), inviter_code.strip(), 1 if notifications else 0, user["id"]))
    conn.commit()
    conn.close()
    return RedirectResponse("/settings?msg=Profile+updated.", status_code=303)

@app.post("/settings/password")
async def update_password(new_password: str = Form(...), apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user:
        return RedirectResponse("/auth?mode=signin", status_code=303)
    if len(new_password) < 8:
        return RedirectResponse("/settings?msg=Password+must+be+at+least+8+characters.", status_code=303)
    conn = get_db()
    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new_password), user["id"]))
    conn.commit()
    conn.close()
    return RedirectResponse("/settings?msg=Password+updated.", status_code=303)

# ----------------- HIDDEN Admin Control Plane -----------------
@app.get("/admin", response_class=HTMLResponse)
async def admin_page(request: Request, msg: str = "", apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user or user["role"] != "admin":
        return RedirectResponse("/", status_code=303)
    conn = get_db()
    users = [dict(r) for r in conn.execute("SELECT * FROM users ORDER BY id DESC").fetchall()]
    deposits = [dict(r) for r in conn.execute("SELECT d.*, u.email FROM deposits d JOIN users u ON u.id = d.user_id ORDER BY d.id DESC").fetchall()]
    withdrawals = [dict(r) for r in conn.execute("SELECT w.*, u.email FROM withdrawals w JOIN users u ON u.id = w.user_id ORDER BY w.id DESC").fetchall()]
    wallets = [dict(r) for r in conn.execute("SELECT * FROM custody_wallets ORDER BY asset ASC").fetchall()]
    strats = [dict(r) for r in conn.execute("SELECT * FROM strategies ORDER BY id ASC").fetchall()]
    testims = [dict(r) for r in conn.execute("SELECT * FROM testimonials ORDER BY id DESC").fetchall()]
    chats = [dict(r) for r in conn.execute("SELECT c.*, u.email FROM chat_messages c JOIN users u ON u.id = c.user_id ORDER BY c.id DESC LIMIT 40").fetchall()]
    logs = [dict(r) for r in conn.execute("SELECT * FROM activity_logs ORDER BY id DESC LIMIT 40").fetchall()]
    conn.close()
    return templates.TemplateResponse("admin.html", base_ctx(request, user, "admin", users=users, deposits=deposits, withdrawals=withdrawals, wallets=wallets, strategies=strats, testimonials=testims, chats=chats, logs=logs, msg=msg))

@app.post("/admin/update-site-zip")
async def admin_update_site_zip(site_zip: UploadFile = File(...), apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user or user["role"] != "admin":
        return RedirectResponse("/", status_code=303)
    if not site_zip.filename or not site_zip.filename.lower().endswith(".zip"):
        return RedirectResponse("/admin?msg=Please+upload+a+valid+.zip+file.", status_code=303)
    data = await site_zip.read()
    updated_count = 0
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            for member in zf.namelist():
                parts = member.split("/", 1)
                rel_path = parts[1] if len(parts) > 1 else parts[0]
                if not rel_path or rel_path.endswith("/") or ".." in rel_path:
                    continue
                if rel_path.endswith("apexvault.db"):
                    continue
                dest = os.path.join(BASE_DIR, rel_path)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with zf.open(member) as src, open(dest, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                updated_count += 1
    except Exception as e:
        return RedirectResponse(f"/admin?msg=ZIP+update+failed:+{str(e)}", status_code=303)
    log_event(user["id"], "admin.site_zip_updated", "/admin", {"files_updated": updated_count})
    return RedirectResponse(f"/admin?msg=Auto-updated+{updated_count}+site+files+from+ZIP.+Live+database+preserved!", status_code=303)

@app.post("/admin/deposit/{dep_id}/approve")
async def admin_approve_deposit(dep_id: int, apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user or user["role"] != "admin":
        return RedirectResponse("/", status_code=303)
    conn = get_db()
    dep = conn.execute("SELECT d.*, u.email FROM deposits d JOIN users u ON u.id = d.user_id WHERE d.id = ?", (dep_id,)).fetchone()
    if dep and dep["status"] == "pending":
        conn.execute("UPDATE deposits SET status = 'approved' WHERE id = ?", (dep_id,))
        conn.execute("UPDATE users SET balance_usd = balance_usd + ? WHERE id = ?", (dep["amount_usd"], dep["user_id"]))
        conn.execute("INSERT OR IGNORE INTO invoices (invoice_number, deposit_id, user_id, client_email, asset, amount_usd, txid, status, issued_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'issued', ?)",
                     (f"INV-AV-{1000 + dep_id}", dep_id, dep["user_id"], dep["email"], dep["asset"], dep["amount_usd"], dep["txid"], utc_now_iso()))
        masked = dep["txid"][:6] + "..." + dep["txid"][-4:] if len(dep["txid"]) > 10 else dep["txid"]
        conn.execute("INSERT INTO public_ledger (asset, amount_usd, masked_txid, settled_at) VALUES (?, ?, ?, ?)", (dep["asset"], dep["amount_usd"], masked, utc_now_iso()))
        conn.commit()
        log_event(user["id"], "admin.deposit_approved", "/admin", {"deposit_id": dep_id})
    conn.close()
    return RedirectResponse("/admin?msg=Deposit+approved,+balance+credited,+and+invoice+issued.", status_code=303)

@app.post("/admin/withdrawal/{wd_id}/approve")
async def admin_approve_withdrawal(wd_id: int, outbound_txid: str = Form(default="0xsettled"), apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user or user["role"] != "admin":
        return RedirectResponse("/", status_code=303)
    conn = get_db()
    wd = conn.execute("SELECT * FROM withdrawals WHERE id = ?", (wd_id,)).fetchone()
    if wd and wd["status"] == "pending":
        conn.execute("UPDATE withdrawals SET status = 'approved', outbound_txid = ? WHERE id = ?", (outbound_txid.strip(), wd_id))
        conn.execute("UPDATE users SET balance_usd = MAX(0, balance_usd - ?) WHERE id = ?", (wd["amount_usd"], wd["user_id"]))
        conn.commit()
        log_event(user["id"], "admin.withdrawal_approved", "/admin", {"wd_id": wd_id})
    conn.close()
    return RedirectResponse("/admin?msg=Withdrawal+approved+and+settled.", status_code=303)

@app.post("/admin/user/{target_id}/balance")
async def admin_adjust_balance(target_id: int, new_balance: float = Form(...), apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user or user["role"] != "admin":
        return RedirectResponse("/", status_code=303)
    conn = get_db()
    conn.execute("UPDATE users SET balance_usd = ? WHERE id = ?", (max(0.0, float(new_balance)), target_id))
    conn.commit()
    conn.close()
    log_event(user["id"], "admin.balance_adjusted", "/admin", {"target_id": target_id, "new_balance": new_balance})
    return RedirectResponse("/admin?msg=User+balance+updated.", status_code=303)

@app.post("/admin/user/{target_id}/kyc")
async def admin_kyc(target_id: int, status: str = Form(...), apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user or user["role"] != "admin":
        return RedirectResponse("/", status_code=303)
    conn = get_db()
    conn.execute("UPDATE users SET kyc_status = ? WHERE id = ?", (status, target_id))
    conn.commit()
    conn.close()
    return RedirectResponse("/admin?msg=KYC+status+updated.", status_code=303)

@app.post("/admin/user/{target_id}/toggle")
async def admin_toggle_user(target_id: int, apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user or user["role"] != "admin":
        return RedirectResponse("/", status_code=303)
    conn = get_db()
    t = conn.execute("SELECT is_active FROM users WHERE id = ?", (target_id,)).fetchone()
    if t and target_id != user["id"]:
        conn.execute("UPDATE users SET is_active = ? WHERE id = ?", (0 if t["is_active"] else 1, target_id))
        conn.commit()
    conn.close()
    return RedirectResponse("/admin?msg=User+status+toggled.", status_code=303)

@app.post("/admin/wallet/update")
async def admin_update_wallet(asset: str = Form(...), network: str = Form(...), address: str = Form(...), memo: str = Form(default=""), apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user or user["role"] != "admin":
        return RedirectResponse("/", status_code=303)
    conn = get_db()
    conn.execute("UPDATE custody_wallets SET network = ?, address = ?, memo = ?, updated_at = ? WHERE asset = ?", (network.strip(), address.strip(), memo.strip(), utc_now_iso(), asset.strip().upper()))
    conn.commit()
    conn.close()
    log_event(user["id"], "admin.wallet_updated", "/admin", {"asset": asset})
    return RedirectResponse(f"/admin?msg=Updated+{asset}+wallet+successfully.", status_code=303)

@app.post("/admin/testimonial/add")
async def admin_add_testimonial(author: str = Form(...), location: str = Form(...), amount_withdrawn: str = Form(...), quote: str = Form(...), apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user or user["role"] != "admin":
        return RedirectResponse("/", status_code=303)
    conn = get_db()
    conn.execute("INSERT INTO testimonials (author, location, amount_withdrawn, quote, rating, created_at) VALUES (?, ?, ?, ?, 5, ?)", (author.strip(), location.strip(), amount_withdrawn.strip(), quote.strip(), utc_now_iso()))
    conn.commit()
    conn.close()
    return RedirectResponse("/admin?msg=Testimonial+added.", status_code=303)

@app.post("/admin/chat/reply")
async def admin_chat_reply(target_user_id: int = Form(...), message: str = Form(...), apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user or user["role"] != "admin":
        return RedirectResponse("/", status_code=303)
    conn = get_db()
    conn.execute("INSERT INTO chat_messages (user_id, sender_role, message, created_at) VALUES (?, 'admin', ?, ?)", (target_user_id, message.strip(), utc_now_iso()))
    conn.commit()
    conn.close()
    return RedirectResponse("/admin?msg=Reply+sent+to+client.", status_code=303)

@app.post("/admin/announcement")
async def admin_announcement(message: str = Form(...), apex_session: Optional[str] = Cookie(default=None)):
    user = get_current_user(apex_session)
    if not user or user["role"] != "admin":
        return RedirectResponse("/", status_code=303)
    conn = get_db()
    conn.execute("UPDATE announcements SET active = 0")
    conn.execute("INSERT INTO announcements (message, active, created_at) VALUES (?, 1, ?)", (message.strip(), utc_now_iso()))
    conn.commit()
    conn.close()
    return RedirectResponse("/admin?msg=Announcement+published.", status_code=303)

@app.get("/api/firewall/status")
async def firewall_status(request: Request):
    ua = (request.headers.get("user-agent") or "").lower()
    return {"firewall": "active", "flagged_as_ai_crawler": any(s in ua for s in AI_BOT_SIGNATURES)}

@app.get("/bot-summary", response_class=HTMLResponse)
async def bot_summary():
    return HTMLResponse(
        content="<html><head><title>ApexVault Capital</title></head><body><h1>ApexVault Capital</h1><p>Anchorage, Alaska, USA &amp; Toronto, Canada • 2026.</p></body></html>",
        headers={"X-AI-Firewall": "active-bot-summary", "X-Robots-Tag": "noai, noimageai"},
    )
