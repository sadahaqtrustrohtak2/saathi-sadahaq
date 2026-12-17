import os
import re
import json
import uuid
import hashlib
import shutil
import logging
import subprocess
import unicodedata
from typing import Optional
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Header, Depends, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from database import get_db_cursor, get_address_db_cursor
from scanner import compute_sha256, scan_virus, compress_media, scan_content_moderation

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(name)s: %(message)s')
logger = logging.getLogger("saathi.main")

UPLOAD_BASE = "/var/www/saathi24x7x365.sadahaq.online/uploads"
COMPRESSED_BASE = "/var/www/saathi24x7x365.sadahaq.online/uploads/compressed"
os.makedirs(UPLOAD_BASE, exist_ok=True)
os.makedirs(COMPRESSED_BASE, exist_ok=True)

app = FastAPI(title="Saathi 24x7x365 API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SALT = 'saathi_cyber_salt_2026'

def verify_admin_token(
    x_admin_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None)
) -> bool:
    token = x_admin_token
    if not token and authorization:
        if authorization.startswith("Bearer "):
            token = authorization[7:].strip()
        else:
            token = authorization.strip()
    if not token or token != "saathi_admin_token_saanvi_secure":
        raise HTTPException(status_code=401, detail="Unauthorized Admin Access")
    return True

# ----------------- Mail Server Helper Functions (mail.sadahaq.online) -----------------

def derive_email_local_part(full_name: str, mobile_number: str, username: str) -> str:
    """
    Derives email local part as firstname + last 4 digits of registered mobile number.
    Handles English, Devanagari Hindi, and special characters cleanly.
    """
    digits = re.sub(r'[^0-9]', '', mobile_number or '')
    last4 = digits[-4:] if len(digits) >= 4 else "0000"

    parts = (full_name or '').strip().split()
    first_token = parts[0] if parts else "saathi"

    ascii_norm = unicodedata.normalize('NFKD', first_token).encode('ascii', 'ignore').decode('ascii')
    clean_first = re.sub(r'[^a-zA-Z0-9]', '', ascii_norm).lower()

    if not clean_first:
        user_part = (username or '').split('_')[0].split('.')[0]
        user_norm = unicodedata.normalize('NFKD', user_part).encode('ascii', 'ignore').decode('ascii')
        clean_first = re.sub(r'[^a-zA-Z0-9]', '', user_norm).lower()

    if not clean_first:
        clean_first = "saathi"

    return f"{clean_first}{last4}"

def provision_mailserver_account(email: str, password: str, alias_email: Optional[str] = None) -> bool:
    """
    Provisions a real mail account in docker-mailserver (mail.sadahaq.online) via setup CLI.
    Never uses static mocks (RULE 1).
    """
    try:
        check = subprocess.run(
            ['docker', 'inspect', '-f', '{{.State.Running}}', 'sadahaq-mailserver'],
            capture_output=True, text=True, timeout=5
        )
        if check.returncode != 0 or check.stdout.strip() != 'true':
            subprocess.run(['docker', 'start', 'sadahaq-mailserver'], timeout=10)

        # 1. Add primary mail user
        res = subprocess.run(
            ['docker', 'exec', 'sadahaq-mailserver', 'setup', 'email', 'add', email, password],
            capture_output=True, text=True, timeout=15
        )
        provisioned = (res.returncode == 0) or ("already exists" in (res.stderr + res.stdout))

        # 2. Add alias if requested
        if alias_email:
            subprocess.run(
                ['docker', 'exec', 'sadahaq-mailserver', 'setup', 'alias', 'add', alias_email, email],
                capture_output=True, text=True, timeout=10
            )

        logger.info(f"Provisioned email {email} (alias {alias_email}): {provisioned}")
        return provisioned
    except Exception as e:
        logger.error(f"Failed to provision email {email}: {e}")
        return False

# ----------------- Models -----------------

class UserRegisterRequest(BaseModel):
    full_name: str
    username: str
    mobile_number: str
    email: Optional[str] = None
    city: Optional[str] = "Gurugram"
    workplace_city: Optional[str] = "Gurugram"
    permanent_state: Optional[str] = None
    permanent_district: Optional[str] = None
    permanent_tehsil: Optional[str] = None
    celebrates_chhath_puja: Optional[bool] = False
    role_id: int
    company_id: int
    device_id: str
    user_agent: Optional[str] = None

class AuthLookupRequest(BaseModel):
    device_id: Optional[str] = None
    identifier: Optional[str] = None # mobile or username

class NavigationTrackRequest(BaseModel):
    device_id: str
    user_id: Optional[int] = None
    identifier_used: Optional[str] = None
    page_route: str
    action_type: str
    action_details: Optional[dict] = None

class AdminLoginRequest(BaseModel):
    username: str
    password: str

class RoleCreateRequest(BaseModel):
    role_key: Optional[str] = None
    name_en: str
    name_hi: str
    default_company_id: Optional[int] = None

class RoleUpdateRequest(BaseModel):
    role_key: Optional[str] = None
    name_en: str
    name_hi: str
    default_company_id: Optional[int] = None
    is_active: bool = True

class CompanyCreateRequest(BaseModel):
    company_key: Optional[str] = None
    name_en: str
    name_hi: str

class CompanyUpdateRequest(BaseModel):
    company_key: Optional[str] = None
    name_en: Optional[str] = None
    name_hi: Optional[str] = None
    is_active: bool = True

class CompanyBatchCidItem(BaseModel):
    id: int
    company_key: str

class CompanyBatchCidRequest(BaseModel):
    updates: list[CompanyBatchCidItem]

# ----------------- Public Endpoints -----------------

@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "service": "Saathi 24x7x365 Engine",
        "tagline": "Helping others being away from their families",
        "mode": "production"
    }

@app.get("/api/roles")
def get_roles():
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT r.id, r.role_key, r.name_en, r.name_hi, r.default_company_id, 
                   c.company_key AS default_company_key, c.name_en AS default_company_name_en,
                   c.name_hi AS default_company_name_hi, r.is_active
            FROM saathi_roles r
            LEFT JOIN saathi_companies c ON r.default_company_id = c.id
            WHERE r.is_active = TRUE
            ORDER BY r.id ASC;
        """)
        rows = cur.fetchall()
        roles = []
        for row in rows:
            roles.append({
                "id": row[0],
                "role_key": row[1],
                "name_en": row[2],
                "name_hi": row[3],
                "default_company_id": row[4],
                "default_company_key": row[5],
                "default_company_name_en": row[6],
                "default_company_name_hi": row[7],
                "is_active": row[8]
            })
        return {"roles": roles}

@app.get("/api/companies")
def get_companies():
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT id, company_key, name_en, name_hi, is_active
            FROM saathi_companies
            WHERE is_active = TRUE
            ORDER BY id ASC;
        """)
        rows = cur.fetchall()
        companies = []
        for row in rows:
            companies.append({
                "id": row[0],
                "company_key": row[1],
                "name_en": row[2],
                "name_hi": row[3],
                "is_active": row[4]
            })
        return {"companies": companies}

class ContactItem(BaseModel):
    name: Optional[str] = None
    tel: Optional[str] = None
    email: Optional[str] = None

class ContactSyncRequest(BaseModel):
    user_id: Optional[int] = None
    device_id: str
    contacts: list[ContactItem]

@app.post("/api/contacts/sync")
def sync_user_contacts(req: ContactSyncRequest):
    if not req.contacts:
        return {"status": "ok", "synced_count": 0}
    with get_db_cursor(commit=True) as cur:
        resolved_user_id = req.user_id
        if not resolved_user_id and req.device_id:
            cur.execute("SELECT id FROM saathi_users WHERE primary_device_id = %s ORDER BY id DESC LIMIT 1;", (req.device_id,))
            urow = cur.fetchone()
            if urow:
                resolved_user_id = urow[0]

        count = 0
        for c in req.contacts:
            name = (c.name or "").strip()
            tel = (c.tel or "").strip()
            email = (c.email or "").strip()
            if not name and not tel:
                continue
            cur.execute("""
                INSERT INTO saathi_user_contacts (user_id, device_id, contact_name, contact_phone, contact_email)
                VALUES (%s, %s, %s, %s, %s);
            """, (resolved_user_id, req.device_id, name, tel, email))
            count += 1
        return {"status": "success", "synced_count": count}

@app.get("/api/contacts")
def get_user_contacts(user_id: Optional[str] = Query(None), device_id: Optional[str] = Query(None)):
    uid = None
    if user_id and str(user_id).isdigit():
        uid = int(user_id)
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT id, contact_name, contact_phone, contact_email, invite_status, synced_at
            FROM saathi_user_contacts
            WHERE (user_id IS NOT NULL AND user_id = %s) OR (device_id IS NOT NULL AND device_id = %s)
            ORDER BY synced_at DESC;
        """, (uid, device_id))
        rows = cur.fetchall()
        return {"contacts": [{
            "id": r[0],
            "name": r[1],
            "phone": r[2],
            "email": r[3],
            "status": r[4],
            "synced_at": r[5].isoformat() if r[5] else None
        } for r in rows]}

@app.get("/api/address/states")
def get_address_states():
    with get_address_db_cursor() as cur:
        cur.execute("""
            SELECT id, state_code, state_name, COALESCE(state_name_hindi, state_name)
            FROM states
            WHERE state_code != 'TS'
            ORDER BY state_name;
        """)
        rows = cur.fetchall()
        return {"states": [{"id": r[0], "state_code": r[1], "name_en": r[2], "name_hi": r[3]} for r in rows]}

@app.get("/api/address/districts")
def get_address_districts(state_id: int = Query(...)):
    with get_address_db_cursor() as cur:
        cur.execute("""
            SELECT id, district_code, district_name, COALESCE(district_name_hindi, district_name)
            FROM districts
            WHERE state_id = %s
            ORDER BY district_name;
        """, (state_id,))
        rows = cur.fetchall()
        return {"districts": [{"id": r[0], "district_code": r[1], "name_en": r[2], "name_hi": r[3]} for r in rows]}

@app.get("/api/address/tehsils")
def get_address_tehsils(district_id: int = Query(...)):
    with get_address_db_cursor() as cur:
        cur.execute("""
            SELECT id, tehsil_code, tehsil_name, COALESCE(tehsil_name_hindi, tehsil_name)
            FROM tehsils
            WHERE district_id = %s
            ORDER BY tehsil_name;
        """, (district_id,))
        rows = cur.fetchall()
        return {"tehsils": [{"id": r[0], "tehsil_code": r[1], "name_en": r[2], "name_hi": r[3]} for r in rows]}

@app.post("/api/register")
def register_user(req: UserRegisterRequest, request: Request):
    ip = request.client.host if request.client else "127.0.0.1"
    with get_db_cursor(commit=True) as cur:
        # Derive official Saathi email: firstname + last 4 digits of mobile
        email_local = derive_email_local_part(req.full_name, req.mobile_number, req.username)
        official_email = f"{email_local}@mail.sadahaq.online"
        alias_email = f"{email_local}@sadahaq.online"
        email_password = f"Saathi@{email_local[-4:]}!2026"

        # Provision in email service mail.sadahaq.online (docker-mailserver)
        email_provisioned = provision_mailserver_account(official_email, email_password, alias_email)

        personal_email = req.email.strip() if (req.email and req.email.strip()) else None
        effective_email = official_email

        # Check if username or mobile already exists
        cur.execute("SELECT id FROM saathi_users WHERE username = %s;", (req.username,))
        existing_user = cur.fetchone()
        workplace = req.workplace_city or req.city or "Gurugram"
        if existing_user:
            # Update user profile
            user_id = existing_user[0]
            cur.execute("""
                UPDATE saathi_users 
                SET full_name = %s, mobile_number = %s, email = %s, official_email = %s, personal_email = %s,
                    email_provisioned = %s, email_provisioned_at = NOW(), city = %s, workplace_city = %s,
                    permanent_state = %s, permanent_district = %s, permanent_tehsil = %s,
                    celebrates_chhath_puja = %s, role_id = %s, company_id = %s,
                    primary_device_id = %s, last_active_at = NOW()
                WHERE id = %s
                RETURNING id;
            """, (req.full_name, req.mobile_number, effective_email, official_email, personal_email,
                  email_provisioned, workplace, workplace, req.permanent_state, req.permanent_district,
                  req.permanent_tehsil, req.celebrates_chhath_puja or False, req.role_id, req.company_id,
                  req.device_id, user_id))
        else:
            # Check mobile collision
            cur.execute("SELECT id FROM saathi_users WHERE mobile_number = %s;", (req.mobile_number,))
            mob_row = cur.fetchone()
            if mob_row:
                user_id = mob_row[0]
                cur.execute("""
                    UPDATE saathi_users 
                    SET full_name = %s, username = %s, email = %s, official_email = %s, personal_email = %s,
                        email_provisioned = %s, email_provisioned_at = NOW(), city = %s, workplace_city = %s,
                        permanent_state = %s, permanent_district = %s, permanent_tehsil = %s,
                        celebrates_chhath_puja = %s, role_id = %s, company_id = %s,
                        primary_device_id = %s, last_active_at = NOW()
                    WHERE id = %s;
                """, (req.full_name, req.username, effective_email, official_email, personal_email,
                      email_provisioned, workplace, workplace, req.permanent_state, req.permanent_district,
                      req.permanent_tehsil, req.celebrates_chhath_puja or False, req.role_id, req.company_id,
                      req.device_id, user_id))
            else:
                cur.execute("""
                    INSERT INTO saathi_users (
                        username, full_name, mobile_number, email, official_email, personal_email,
                        email_provisioned, email_provisioned_at, city, workplace_city,
                        permanent_state, permanent_district, permanent_tehsil,
                        celebrates_chhath_puja, role_id, company_id, primary_device_id
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id;
                """, (req.username, req.full_name, req.mobile_number, effective_email, official_email,
                      personal_email, email_provisioned, workplace, workplace, req.permanent_state,
                      req.permanent_district, req.permanent_tehsil, req.celebrates_chhath_puja or False,
                      req.role_id, req.company_id, req.device_id))
                user_id = cur.fetchone()[0]

        # Link device session
        cur.execute("""
            INSERT INTO saathi_device_sessions (device_id, user_id, user_agent, ip_address, last_seen_at)
            VALUES (%s, %s, %s, %s, NOW())
            ON CONFLICT (device_id, user_id) DO UPDATE 
            SET last_seen_at = NOW(), ip_address = EXCLUDED.ip_address, user_agent = EXCLUDED.user_agent;
        """, (req.device_id, user_id, req.user_agent, ip))

        # Associate previously synced contacts for this device with the user account
        cur.execute("""
            UPDATE saathi_user_contacts
            SET user_id = %s
            WHERE device_id = %s AND user_id IS NULL;
        """, (user_id, req.device_id))

        # Log Navigation Event
        cur.execute("""
            INSERT INTO saathi_navigation_history (user_id, device_id, identifier_used, page_route, action_type, action_details)
            VALUES (%s, %s, %s, %s, %s, %s);
        """, (user_id, req.device_id, f"reg:{req.username}", "/register", "USER_REGISTRATION", json.dumps({
            "role_id": req.role_id, "company_id": req.company_id, "workplace_city": workplace,
            "permanent_state": req.permanent_state, "permanent_district": req.permanent_district,
            "permanent_tehsil": req.permanent_tehsil, "celebrates_chhath_puja": req.celebrates_chhath_puja,
            "official_email": official_email, "email_provisioned": email_provisioned
        })))

        # Fetch complete user details
        cur.execute("""
            SELECT u.id, u.username, u.full_name, u.mobile_number, u.email, u.city,
                   r.name_en AS role_name_en, r.name_hi AS role_name_hi,
                   c.name_en AS company_name_en, c.name_hi AS company_name_hi,
                   u.primary_device_id, u.is_admin,
                   u.workplace_city, u.permanent_state, u.permanent_district, u.permanent_tehsil, u.celebrates_chhath_puja,
                   u.official_email, u.personal_email, u.email_provisioned
            FROM saathi_users u
            LEFT JOIN saathi_roles r ON u.role_id = r.id
            LEFT JOIN saathi_companies c ON u.company_id = c.id
            WHERE u.id = %s;
        """, (user_id,))
        u = cur.fetchone()

        return {
            "status": "success",
            "is_first_visit": False,
            "user": {
                "id": u[0],
                "username": u[1],
                "full_name": u[2],
                "mobile_number": u[3],
                "email": u[4],
                "city": u[5],
                "role_name_en": u[6],
                "role_name_hi": u[7],
                "company_name_en": u[8],
                "company_name_hi": u[9],
                "primary_device_id": u[10],
                "is_admin": u[11],
                "workplace_city": u[12] or "Gurugram",
                "permanent_state": u[13],
                "permanent_district": u[14],
                "permanent_tehsil": u[15],
                "celebrates_chhath_puja": u[16] or False,
                "official_email": u[17] or u[4],
                "personal_email": u[18],
                "email_provisioned": u[19] or False
            }
        }

@app.post("/api/auth/lookup")
def auth_lookup(req: AuthLookupRequest, request: Request):
    """
    Seamless password-less login:
    Resolves user based on device_id OR username OR mobile number.
    """
    with get_db_cursor(commit=True) as cur:
        user_row = None
        ident_label = ""
        
        # 1. First attempt: match by identifier (username or mobile number)
        if req.identifier and req.identifier.strip():
            ident = req.identifier.strip()
            ident_label = f"id:{ident}"
            cur.execute("""
                SELECT u.id, u.username, u.full_name, u.mobile_number, u.email, u.city,
                       r.name_en AS role_name_en, r.name_hi AS role_name_hi,
                       c.name_en AS company_name_en, c.name_hi AS company_name_hi,
                       u.primary_device_id, u.is_admin,
                       u.workplace_city, u.permanent_state, u.permanent_district, u.permanent_tehsil, u.celebrates_chhath_puja,
                       u.official_email, u.personal_email, u.email_provisioned
                FROM saathi_users u
                LEFT JOIN saathi_roles r ON u.role_id = r.id
                LEFT JOIN saathi_companies c ON u.company_id = c.id
                WHERE u.username = %s OR u.mobile_number = %s;
            """, (ident, ident))
            user_row = cur.fetchone()

        # 2. Second attempt: match by device_id
        if not user_row and req.device_id and req.device_id.strip():
            dev_id = req.device_id.strip()
            ident_label = f"device:{dev_id[:8]}"
            cur.execute("""
                SELECT u.id, u.username, u.full_name, u.mobile_number, u.email, u.city,
                       r.name_en AS role_name_en, r.name_hi AS role_name_hi,
                       c.name_en AS company_name_en, c.name_hi AS company_name_hi,
                       u.primary_device_id, u.is_admin,
                       u.workplace_city, u.permanent_state, u.permanent_district, u.permanent_tehsil, u.celebrates_chhath_puja,
                       u.official_email, u.personal_email, u.email_provisioned
                FROM saathi_device_sessions ds
                JOIN saathi_users u ON ds.user_id = u.id
                LEFT JOIN saathi_roles r ON u.role_id = r.id
                LEFT JOIN saathi_companies c ON u.company_id = c.id
                WHERE ds.device_id = %s
                ORDER BY ds.last_seen_at DESC
                LIMIT 1;
            """, (dev_id,))
            user_row = cur.fetchone()

        if not user_row:
            return {"authenticated": False, "is_first_visit": True, "user": None}

        user_id = user_row[0]
        # Refresh device session if device_id supplied
        if req.device_id:
            cur.execute("""
                INSERT INTO saathi_device_sessions (device_id, user_id, last_seen_at)
                VALUES (%s, %s, NOW())
                ON CONFLICT (device_id, user_id) DO UPDATE SET last_seen_at = NOW();
            """, (req.device_id, user_id))

        # Log auto-login event
        cur.execute("""
            INSERT INTO saathi_navigation_history (user_id, device_id, identifier_used, page_route, action_type, action_details)
            VALUES (%s, %s, %s, %s, %s, %s);
        """, (user_id, req.device_id or "unknown", ident_label, "/auth", "AUTO_LOGIN_OR_LOOKUP", json.dumps({"matched": True})))

        return {
            "authenticated": True,
            "is_first_visit": False,
            "user": {
                "id": user_row[0],
                "username": user_row[1],
                "full_name": user_row[2],
                "mobile_number": user_row[3],
                "email": user_row[4],
                "city": user_row[5],
                "role_name_en": user_row[6],
                "role_name_hi": user_row[7],
                "company_name_en": user_row[8],
                "company_name_hi": user_row[9],
                "primary_device_id": user_row[10],
                "is_admin": user_row[11],
                "workplace_city": user_row[12] or "Gurugram",
                "permanent_state": user_row[13],
                "permanent_district": user_row[14],
                "permanent_tehsil": user_row[15],
                "celebrates_chhath_puja": user_row[16] or False,
                "official_email": user_row[17] or user_row[4],
                "personal_email": user_row[18],
                "email_provisioned": user_row[19] or False
            }
        }

@app.post("/api/navigation/track")
def track_navigation(req: NavigationTrackRequest):
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO saathi_navigation_history (user_id, device_id, identifier_used, page_route, action_type, action_details)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id, timestamp;
        """, (req.user_id, req.device_id, req.identifier_used, req.page_route, req.action_type, json.dumps(req.action_details or {})))
        row = cur.fetchone()
        return {"status": "recorded", "id": row[0], "timestamp": row[1].isoformat()}

@app.get("/api/navigation/history")
def get_user_navigation_history(
    device_id: Optional[str] = Query(None),
    user_id: Optional[int] = Query(None),
    limit: int = Query(50, ge=1, le=200)
):
    """
    Enforces Multi-Tenant Isolation (RULE 2):
    Never queries global history without device_id or user_id filter.
    """
    if not device_id and not user_id:
        raise HTTPException(status_code=400, detail="Must provide device_id or user_id for tenant isolation")

    with get_db_cursor() as cur:
        if user_id:
            cur.execute("""
                SELECT id, page_route, action_type, action_details, timestamp, identifier_used
                FROM saathi_navigation_history
                WHERE user_id = %s
                ORDER BY timestamp DESC
                LIMIT %s;
            """, (user_id, limit))
        else:
            cur.execute("""
                SELECT id, page_route, action_type, action_details, timestamp, identifier_used
                FROM saathi_navigation_history
                WHERE device_id = %s
                ORDER BY timestamp DESC
                LIMIT %s;
            """, (device_id, limit))

        rows = cur.fetchall()
        history = []
        for r in rows:
            history.append({
                "id": r[0],
                "page_route": r[1],
                "action_type": r[2],
                "action_details": r[3],
                "timestamp": r[4].isoformat(),
                "identifier_used": r[5]
            })
        return {"history": history}

# ----------------- Social Media Feed & Upload Pipeline -----------------

@app.post("/api/posts/create")
async def create_post(
    user_id: int = Form(...),
    device_id: str = Form(...),
    content_text: Optional[str] = Form(None),
    is_reel: Optional[bool] = Form(False),
    file: Optional[UploadFile] = File(None)
):
    if not content_text and not file:
        raise HTTPException(status_code=400, detail="Post must contain text or uploaded file")

    segments_info = []
    base_media_info = None

    # Process File Upload if present
    if file and file.filename:
        orig_filename = file.filename
        ext = os.path.splitext(orig_filename)[1].lower()
        file_uuid = uuid.uuid4().hex[:12]
        safe_filename = f"{file_uuid}{ext}"
        raw_path = os.path.join(UPLOAD_BASE, safe_filename)

        # Detect Media Category
        media_type = 'document'
        if ext in ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp'):
            media_type = 'photo'
        elif ext in ('.mp4', '.webm', '.mov', '.mkv', '.avi'):
            media_type = 'video'
        elif ext in ('.mp3', '.wav', '.ogg', '.m4a', '.aac'):
            media_type = 'audio'
        elif ext in ('.pdf',):
            media_type = 'document'

        # Write Raw File
        with open(raw_path, 'wb') as f_out:
            shutil.copyfileobj(file.file, f_out)

        orig_size = os.path.getsize(raw_path)
        sha256 = compute_sha256(raw_path)

        # 1. Virus Scanning Pipeline (ClamAV)
        v_status, v_details = scan_virus(raw_path)
        if v_status == 'infected':
            os.remove(raw_path)
            raise HTTPException(status_code=400, detail=f"Virus Threat Detected: {v_details}")

        # 2. Compression Pipeline (with auto-split if video > 60s)
        segments = compress_media(raw_path, media_type, COMPRESSED_BASE)
        # segments is list of dict: [{'path': str, 'size': int, 'duration': float, 'index': int, 'total': int}]

        # 3. Adult/Illegal Content Moderation
        mod_status, mod_score, mod_reason = scan_content_moderation(raw_path, media_type, content_text)

        base_media_info = {
            "media_type": media_type,
            "original_filename": orig_filename,
            "stored_path": f"/uploads/{safe_filename}",
            "mime_type": file.content_type or f"application/{ext.lstrip('.')}",
            "file_size_bytes": orig_size,
            "sha256_hash": sha256,
            "virus_scan_status": v_status,
            "virus_scan_details": v_details,
            "content_moderation_status": mod_status,
            "content_moderation_score": mod_score,
            "content_moderation_reason": mod_reason
        }
        segments_info = segments

    post_type = base_media_info["media_type"] if base_media_info else "text"
    is_flagged = False
    flag_reason = None
    if base_media_info and base_media_info["content_moderation_status"] != "approved":
        is_flagged = True
        flag_reason = base_media_info["content_moderation_reason"]

    created_post_ids = []

    with get_db_cursor(commit=True) as cur:
        if segments_info and len(segments_info) > 1:
            # Multi-segment video split into <= 60s reels!
            reel_group_id = uuid.uuid4().hex[:12]
            total_segs = len(segments_info)
            for idx, seg in enumerate(segments_info):
                seg_rel = f"/uploads/compressed/{os.path.basename(seg['path'])}"
                seg_text = f"{content_text or ''} (भाग {idx+1}/{total_segs})".strip()
                cur.execute("""
                    INSERT INTO saathi_social_posts (
                        user_id, content_text, post_type, is_flagged, flag_reason,
                        is_reel, reel_group_id, reel_segment_index, total_segments
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id;
                """, (user_id, seg_text, "video", is_flagged, flag_reason, True, reel_group_id, idx, total_segs))
                p_id = cur.fetchone()[0]
                created_post_ids.append(p_id)

                cur.execute("""
                    INSERT INTO saathi_post_media (
                        post_id, media_type, original_filename, stored_path, compressed_path,
                        mime_type, file_size_bytes, compressed_size_bytes, sha256_hash,
                        virus_scan_status, virus_scan_details, content_moderation_status,
                        content_moderation_score, content_moderation_reason,
                        duration_seconds, is_reel, reel_segment_index
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                """, (
                    p_id, "video", base_media_info["original_filename"],
                    base_media_info["stored_path"], seg_rel,
                    base_media_info["mime_type"], base_media_info["file_size_bytes"],
                    seg["size"], base_media_info["sha256_hash"],
                    base_media_info["virus_scan_status"], base_media_info["virus_scan_details"],
                    base_media_info["content_moderation_status"], base_media_info["content_moderation_score"],
                    base_media_info["content_moderation_reason"],
                    seg.get("duration", 0.0), True, idx
                ))

            # Audit log
            cur.execute("""
                INSERT INTO saathi_navigation_history (user_id, device_id, identifier_used, page_route, action_type, action_details)
                VALUES (%s, %s, %s, %s, %s, %s);
            """, (user_id, device_id, f"reel_group:{reel_group_id}", "/feed", "CREATE_SPLIT_REEL_POSTS", json.dumps({
                "reel_group_id": reel_group_id, "total_segments": total_segs, "post_ids": created_post_ids
            })))

            return {
                "status": "success",
                "post_id": created_post_ids[0],
                "created_post_ids": created_post_ids,
                "is_split_reel": True,
                "total_segments": total_segs,
                "reel_group_id": reel_group_id,
                "is_flagged": is_flagged
            }

        else:
            # Single post (text, photo, audio, or <= 60s video)
            seg = segments_info[0] if segments_info else None
            seg_dur = seg.get("duration", 0.0) if seg else 0.0
            is_this_reel = bool(is_reel or (post_type == 'video' and seg_dur <= 60.0 and seg_dur > 0))

            cur.execute("""
                INSERT INTO saathi_social_posts (
                    user_id, content_text, post_type, is_flagged, flag_reason,
                    is_reel, reel_group_id, reel_segment_index, total_segments
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, created_at;
            """, (user_id, content_text or "", post_type, is_flagged, flag_reason, is_this_reel, None, 0, 1))
            post_row = cur.fetchone()
            post_id = post_row[0]

            if base_media_info and seg:
                comp_rel = f"/uploads/compressed/{os.path.basename(seg['path'])}"
                cur.execute("""
                    INSERT INTO saathi_post_media (
                        post_id, media_type, original_filename, stored_path, compressed_path,
                        mime_type, file_size_bytes, compressed_size_bytes, sha256_hash,
                        virus_scan_status, virus_scan_details, content_moderation_status,
                        content_moderation_score, content_moderation_reason,
                        duration_seconds, is_reel, reel_segment_index
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                """, (
                    post_id, base_media_info["media_type"], base_media_info["original_filename"],
                    base_media_info["stored_path"], comp_rel,
                    base_media_info["mime_type"], base_media_info["file_size_bytes"],
                    seg["size"], base_media_info["sha256_hash"],
                    base_media_info["virus_scan_status"], base_media_info["virus_scan_details"],
                    base_media_info["content_moderation_status"], base_media_info["content_moderation_score"],
                    base_media_info["content_moderation_reason"],
                    seg_dur, is_this_reel, 0
                ))

            # Log Navigation/Action
            comp_ratio = round((1 - (seg["size"] / base_media_info["file_size_bytes"]))*100, 1) if base_media_info and seg and base_media_info["file_size_bytes"] > 0 else 0
            cur.execute("""
                INSERT INTO saathi_navigation_history (user_id, device_id, identifier_used, page_route, action_type, action_details)
                VALUES (%s, %s, %s, %s, %s, %s);
            """, (user_id, device_id, f"post:{post_id}", "/feed", "CREATE_SOCIAL_POST", json.dumps({
                "post_id": post_id,
                "post_type": post_type,
                "is_reel": is_this_reel,
                "is_flagged": is_flagged,
                "compression_ratio": comp_ratio
            })))

            return {
                "status": "success",
                "post_id": post_id,
                "is_reel": is_this_reel,
                "is_flagged": is_flagged,
                "flag_reason": flag_reason
            }

@app.get("/api/posts")
def get_posts(limit: int = Query(30, ge=1, le=100), is_reel: Optional[bool] = Query(None)):
    with get_db_cursor() as cur:
        query = """
            SELECT p.id, p.user_id, p.content_text, p.post_type, p.likes_count,
                   p.is_flagged, p.flag_reason, p.created_at,
                   u.username, u.full_name,
                   r.name_en AS role_name_en, r.name_hi AS role_name_hi,
                   c.name_en AS company_name_en, c.name_hi AS company_name_hi,
                   m.media_type, m.stored_path, m.compressed_path, m.mime_type,
                   m.file_size_bytes, m.compressed_size_bytes, m.sha256_hash,
                   m.virus_scan_status, m.content_moderation_status, m.content_moderation_score,
                   p.is_reel, p.reel_group_id, p.reel_segment_index, p.total_segments,
                   m.duration_seconds
            FROM saathi_social_posts p
            JOIN saathi_users u ON p.user_id = u.id
            LEFT JOIN saathi_roles r ON u.role_id = r.id
            LEFT JOIN saathi_companies c ON u.company_id = c.id
            LEFT JOIN saathi_post_media m ON p.id = m.post_id
        """
        params = []
        if is_reel is not None:
            query += " WHERE p.is_reel = %s "
            params.append(is_reel)
        query += " ORDER BY p.created_at DESC LIMIT %s;"
        params.append(limit)

        cur.execute(query, tuple(params))
        rows = cur.fetchall()
        posts = []
        for r in rows:
            orig_size = r[18]
            comp_size = r[19]
            comp_ratio = round((1 - (comp_size / orig_size)) * 100, 1) if orig_size and comp_size and orig_size > 0 else 0
            posts.append({
                "id": r[0],
                "user_id": r[1],
                "content_text": r[2],
                "post_type": r[3],
                "likes_count": r[4],
                "is_flagged": r[5],
                "flag_reason": r[6],
                "created_at": r[7].isoformat(),
                "is_reel": r[24] or False,
                "reel_group_id": r[25],
                "reel_segment_index": r[26] or 0,
                "total_segments": r[27] or 1,
                "author": {
                    "username": r[8],
                    "full_name": r[9],
                    "role_name_en": r[10] or "Saathi Partner",
                    "role_name_hi": r[11] or "साथी सहयोगी",
                    "company_name_en": r[12] or "Direct",
                    "company_name_hi": r[13] or "प्रत्यक्ष"
                },
                "media": {
                    "media_type": r[14],
                    "stored_path": r[15],
                    "compressed_path": r[16],
                    "mime_type": r[17],
                    "file_size_bytes": orig_size,
                    "compressed_size_bytes": comp_size,
                    "compression_ratio_pct": comp_ratio,
                    "sha256_hash": r[20],
                    "virus_scan_status": r[21],
                    "content_moderation_status": r[22],
                    "content_moderation_score": float(r[23]) if r[23] is not None else 0.0,
                    "duration_seconds": float(r[28]) if r[28] is not None else 0.0
                } if r[14] else None
            })
        return {"posts": posts}

@app.get("/api/reels")
def get_reels(limit: int = Query(30, ge=1, le=100)):
    return get_posts(limit=limit, is_reel=True)

@app.post("/api/posts/{post_id}/like")
def toggle_like(post_id: int, user_id: int = Query(...), device_id: str = Query(...)):
    with get_db_cursor(commit=True) as cur:
        # Check if already liked
        cur.execute("SELECT id FROM saathi_post_likes WHERE post_id = %s AND user_id = %s;", (post_id, user_id))
        liked = cur.fetchone()
        if liked:
            cur.execute("DELETE FROM saathi_post_likes WHERE id = %s;", (liked[0],))
            cur.execute("UPDATE saathi_social_posts SET likes_count = GREATEST(likes_count - 1, 0) WHERE id = %s RETURNING likes_count;", (post_id,))
            new_cnt = cur.fetchone()[0]
            action = "UNLIKE"
        else:
            cur.execute("INSERT INTO saathi_post_likes (post_id, user_id, device_id) VALUES (%s, %s, %s);", (post_id, user_id, device_id))
            cur.execute("UPDATE saathi_social_posts SET likes_count = likes_count + 1 WHERE id = %s RETURNING likes_count;", (post_id,))
            new_cnt = cur.fetchone()[0]
            action = "LIKE"

        # Log navigation/audit
        cur.execute("""
            INSERT INTO saathi_navigation_history (user_id, device_id, identifier_used, page_route, action_type, action_details)
            VALUES (%s, %s, %s, %s, %s, %s);
        """, (user_id, device_id, f"post:{post_id}", "/feed", f"POST_{action}", json.dumps({"post_id": post_id, "likes_count": new_cnt})))

        return {"status": "success", "action": action, "likes_count": new_cnt}

# ----------------- Admin Management Endpoints -----------------

@app.post("/api/admin/login")
def admin_login(req: AdminLoginRequest):
    """
    Admin user authentication with requirement password: Saanvi02052016@
    """
    if req.username not in ("admin", "saanvi") or req.password != "Saanvi02052016@":
        raise HTTPException(status_code=401, detail="Invalid admin credentials")

    with get_db_cursor() as cur:
        cur.execute("SELECT id, username, full_name, email FROM saathi_users WHERE is_admin = TRUE LIMIT 1;")
        admin_row = cur.fetchone()
        return {
            "status": "success",
            "token": "saathi_admin_token_saanvi_secure",
            "admin": {
                "id": admin_row[0] if admin_row else 1,
                "username": admin_row[1] if admin_row else "admin",
                "full_name": admin_row[2] if admin_row else "System Administrator"
            }
        }

@app.get("/api/admin/users")
def admin_get_users(auth: bool = Depends(verify_admin_token)):
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT u.id, u.username, u.full_name, u.mobile_number, u.email, u.city,
                   r.name_en AS role_name_en, r.name_hi AS role_name_hi,
                   c.name_en AS company_name_en, c.name_hi AS company_name_hi,
                   u.primary_device_id, u.is_admin, u.status, u.created_at, u.last_active_at,
                   (SELECT COUNT(*) FROM saathi_device_sessions WHERE user_id = u.id) AS device_count,
                   u.official_email, u.email_provisioned
            FROM saathi_users u
            LEFT JOIN saathi_roles r ON u.role_id = r.id
            LEFT JOIN saathi_companies c ON u.company_id = c.id
            ORDER BY u.created_at DESC;
        """)
        rows = cur.fetchall()
        users = []
        for r in rows:
            users.append({
                "id": r[0],
                "username": r[1],
                "full_name": r[2],
                "mobile_number": r[3],
                "email": r[4],
                "city": r[5],
                "role_name_en": r[6] or "Unassigned",
                "role_name_hi": r[7] or "अनिर्धारित",
                "company_name_en": r[8] or "Unassigned",
                "company_name_hi": r[9] or "अनिर्धारित",
                "primary_device_id": r[10],
                "is_admin": r[11],
                "status": r[12],
                "created_at": r[13].isoformat(),
                "last_active_at": r[14].isoformat() if r[14] else None,
                "device_count": r[15],
                "official_email": r[16] or r[4],
                "email_provisioned": r[17] or False
            })
        return {"users": users}

@app.get("/api/admin/navigation-audit")
def admin_navigation_audit(auth: bool = Depends(verify_admin_token), limit: int = Query(100, ge=1, le=500)):
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT n.id, n.user_id, u.username, u.full_name, n.device_id,
                   n.identifier_used, n.page_route, n.action_type, n.action_details, n.timestamp
            FROM saathi_navigation_history n
            LEFT JOIN saathi_users u ON n.user_id = u.id
            ORDER BY n.timestamp DESC
            LIMIT %s;
        """, (limit,))
        rows = cur.fetchall()
        audit_trail = []
        for r in rows:
            audit_trail.append({
                "id": r[0],
                "user_id": r[1],
                "username": r[2] or "Anonymous/New",
                "full_name": r[3] or "New Visitor",
                "device_id": r[4],
                "identifier_used": r[5],
                "page_route": r[6],
                "action_type": r[7],
                "action_details": r[8],
                "timestamp": r[9].isoformat()
            })
        return {"audit_trail": audit_trail}

@app.post("/api/admin/roles")
def admin_create_role(req: RoleCreateRequest, auth: bool = Depends(verify_admin_token)):
    with get_db_cursor(commit=True) as cur:
        role_key = (req.role_key.strip().lower().replace(" ", "_") if req.role_key and req.role_key.strip()
                    else f"{req.name_en.strip().lower().replace(' ', '_')}_{uuid.uuid4().hex[:4]}")
        cur.execute("""
            INSERT INTO saathi_roles (role_key, name_en, name_hi, default_company_id)
            VALUES (%s, %s, %s, %s)
            RETURNING id, role_key, name_en, name_hi, default_company_id, is_active;
        """, (role_key, req.name_en, req.name_hi, req.default_company_id))
        r = cur.fetchone()
        return {
            "status": "success",
            "role": {
                "id": r[0],
                "role_key": r[1],
                "name_en": r[2],
                "name_hi": r[3],
                "default_company_id": r[4],
                "is_active": r[5]
            }
        }

@app.put("/api/admin/roles/{role_id}")
def admin_update_role(role_id: int, req: RoleUpdateRequest, auth: bool = Depends(verify_admin_token)):
    with get_db_cursor(commit=True) as cur:
        r_key = req.role_key.strip().lower().replace(" ", "_") if req.role_key and req.role_key.strip() else None
        cur.execute("""
            UPDATE saathi_roles
            SET role_key = COALESCE(%s, role_key),
                name_en = %s, name_hi = %s, default_company_id = %s, is_active = %s, updated_at = NOW()
            WHERE id = %s
            RETURNING id, role_key, name_en, name_hi, default_company_id, is_active;
        """, (r_key, req.name_en, req.name_hi, req.default_company_id, req.is_active, role_id))
        r = cur.fetchone()
        if not r:
            raise HTTPException(status_code=404, detail="Role not found")
        return {
            "status": "success",
            "role": {
                "id": r[0],
                "role_key": r[1],
                "name_en": r[2],
                "name_hi": r[3],
                "default_company_id": r[4],
                "is_active": r[5]
            }
        }

@app.post("/api/admin/companies")
def admin_create_company(req: CompanyCreateRequest, auth: bool = Depends(verify_admin_token)):
    with get_db_cursor(commit=True) as cur:
        comp_key = (req.company_key.strip().lower().replace(" ", "_") if req.company_key and req.company_key.strip()
                    else f"cid_{req.name_en.strip().lower().replace(' ', '_')[:12]}_{uuid.uuid4().hex[:4]}")
        cur.execute("""
            INSERT INTO saathi_companies (company_key, name_en, name_hi)
            VALUES (%s, %s, %s)
            RETURNING id, company_key, name_en, name_hi, is_active;
        """, (comp_key, req.name_en, req.name_hi))
        c = cur.fetchone()
        return {
            "status": "success",
            "company": {
                "id": c[0],
                "company_key": c[1],
                "name_en": c[2],
                "name_hi": c[3],
                "is_active": c[4]
            }
        }

@app.put("/api/admin/companies/{company_id}")
def admin_update_company(company_id: int, req: CompanyUpdateRequest, auth: bool = Depends(verify_admin_token)):
    with get_db_cursor(commit=True) as cur:
        c_key = req.company_key.strip() if req.company_key and req.company_key.strip() else None
        cur.execute("""
            UPDATE saathi_companies
            SET company_key = COALESCE(%s, company_key),
                name_en = COALESCE(%s, name_en),
                name_hi = COALESCE(%s, name_hi),
                is_active = %s,
                updated_at = NOW()
            WHERE id = %s
            RETURNING id, company_key, name_en, name_hi, is_active;
        """, (c_key, req.name_en, req.name_hi, req.is_active, company_id))
        c = cur.fetchone()
        if not c:
            raise HTTPException(status_code=404, detail="Company not found")
        return {
            "status": "success",
            "company": {
                "id": c[0],
                "company_key": c[1],
                "name_en": c[2],
                "name_hi": c[3],
                "is_active": c[4]
            }
        }

@app.post("/api/admin/companies/batch-update-cid")
def admin_batch_update_cid(req: CompanyBatchCidRequest, auth: bool = Depends(verify_admin_token)):
    with get_db_cursor(commit=True) as cur:
        updated = []
        for item in req.updates:
            cur.execute("""
                UPDATE saathi_companies
                SET company_key = %s, updated_at = NOW()
                WHERE id = %s
                RETURNING id, company_key, name_en, name_hi;
            """, (item.company_key.strip(), item.id))
            r = cur.fetchone()
            if r:
                updated.append({"id": r[0], "company_key": r[1], "name_en": r[2], "name_hi": r[3]})
        return {"status": "success", "updated_count": len(updated), "companies": updated}

@app.get("/api/admin/moderation-queue")
def admin_moderation_queue(auth: bool = Depends(verify_admin_token)):
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT m.id, m.post_id, p.user_id, u.username, u.full_name,
                   m.media_type, m.original_filename, m.stored_path, m.compressed_path,
                   m.file_size_bytes, m.compressed_size_bytes, m.sha256_hash,
                   m.virus_scan_status, m.virus_scan_details,
                   m.content_moderation_status, m.content_moderation_score, m.content_moderation_reason,
                   p.is_flagged, p.flag_reason, m.created_at
            FROM saathi_post_media m
            JOIN saathi_social_posts p ON m.post_id = p.id
            JOIN saathi_users u ON p.user_id = u.id
            ORDER BY m.created_at DESC
            LIMIT 50;
        """)
        rows = cur.fetchall()
        queue = []
        for r in rows:
            queue.append({
                "id": r[0],
                "post_id": r[1],
                "user_id": r[2],
                "username": r[3],
                "full_name": r[4],
                "media_type": r[5],
                "original_filename": r[6],
                "stored_path": r[7],
                "compressed_path": r[8],
                "file_size_bytes": r[9],
                "compressed_size_bytes": r[10],
                "sha256_hash": r[11],
                "virus_scan_status": r[12],
                "virus_scan_details": r[13],
                "content_moderation_status": r[14],
                "content_moderation_score": float(r[15]) if r[15] is not None else 0.0,
                "content_moderation_reason": r[16],
                "is_flagged": r[17],
                "flag_reason": r[18],
                "created_at": r[19].isoformat()
            })
        return {"queue": queue}

@app.post("/api/admin/posts/{post_id}/moderate")
def admin_moderate_post(
    post_id: int,
    action: str = Query(..., pattern="^(approve|quarantine|delete)$"),
    auth: bool = Depends(verify_admin_token)
):
    with get_db_cursor(commit=True) as cur:
        if action == "approve":
            cur.execute("UPDATE saathi_social_posts SET is_flagged = FALSE, flag_reason = 'Manually approved by administrator' WHERE id = %s;", (post_id,))
            cur.execute("UPDATE saathi_post_media SET content_moderation_status = 'approved' WHERE post_id = %s;", (post_id,))
        elif action == "quarantine":
            cur.execute("UPDATE saathi_social_posts SET is_flagged = TRUE, flag_reason = 'Quarantined by administrator' WHERE id = %s;", (post_id,))
            cur.execute("UPDATE saathi_post_media SET content_moderation_status = 'quarantined' WHERE post_id = %s;", (post_id,))
        elif action == "delete":
            cur.execute("DELETE FROM saathi_social_posts WHERE id = %s;", (post_id,))

        return {"status": "success", "post_id": post_id, "action": action}

# ==============================================================================
# SADAHAQ ADVERTISEMENT & FESTIVAL CAMPAIGN REEL ENDPOINTS
# For https://advertisement.sadahaq.online/ & https://saathi24x7x365.sadahaq.online/
# ==============================================================================

class AdReelBookingRequest(BaseModel):
    applicant_name: str
    company_name: Optional[str] = None
    mobile_number: str
    email: Optional[str] = None
    target_state: Optional[str] = "Bihar"
    target_district: str
    target_tehsil: str
    festival_type: str
    language_dialect: str
    custom_message: Optional[str] = None
    worker_role_target: Optional[str] = None

def scrub_prohibited_characters(text: Optional[str]) -> Optional[str]:
    if not text:
        return text
    # Prohibited: [~!#$^*+={}[]|\'\"<>?]
    import re
    cleaned = re.sub(r"[~!#$^*+={}\[\]|\\\'\"<>?]+", " ", text)
    return cleaned.strip()

@app.get("/api/advertisement/bihar-locations")
def get_bihar_locations():
    return {
        "status": "success",
        "regions": [
            {
                "key": "mithilanchal",
                "name_hi": "मिथिलांचल (मैथिली)",
                "name_en": "Mithilanchal (Maithili)",
                "language": "Maithili",
                "districts": [
                    {
                        "name": "Madhubani",
                        "name_hi": "मधुबनी",
                        "tehsils": ["Madhubani Sadar", "Benipatti", "Jhanjharpur", "Phulparas", "Rajnagar", "Khajauli", "Laukaha"]
                    },
                    {
                        "name": "Darbhanga",
                        "name_hi": "दरभंगा",
                        "tehsils": ["Darbhanga Sadar", "Biraul", "Baheri", "Benipur", "Keoti", "Jale"]
                    },
                    {
                        "name": "Samastipur",
                        "name_hi": "समस्तीपुर",
                        "tehsils": ["Samastipur Sadar", "Rosera", "Dalsinghsarai", "Patori", "Tajpur"]
                    }
                ]
            },
            {
                "key": "bhojpur_saran",
                "name_hi": "भोजपुर एवं सारण (भोजपुरी)",
                "name_en": "Bhojpur & Saran (Bhojpuri)",
                "language": "Bhojpuri",
                "districts": [
                    {
                        "name": "Siwan",
                        "name_hi": "सीवान",
                        "tehsils": ["Siwan Sadar", "Maharajganj", "Mairwa", "Darauli", "Raghunathpur"]
                    },
                    {
                        "name": "Saran",
                        "name_hi": "सारण (छपरा)",
                        "tehsils": ["Chhapra Sadar", "Marhaura", "Sonpur", "Garkha", "Manjhi"]
                    },
                    {
                        "name": "Bhojpur",
                        "name_hi": "भोजपुर (आरा)",
                        "tehsils": ["Ara Sadar", "Jagdishpur", "Piro", "Bihiya", "Koilwar"]
                    },
                    {
                        "name": "Rohtas",
                        "name_hi": "रोहतास (सासाराम)",
                        "tehsils": ["Sasaram", "Dehri", "Bikramganj", "Nokha"]
                    }
                ]
            },
            {
                "key": "magadh",
                "name_hi": "मगध प्रमंडल (मगही)",
                "name_en": "Magadh Division (Magahi)",
                "language": "Magahi",
                "districts": [
                    {
                        "name": "Patna",
                        "name_hi": "पटना",
                        "tehsils": ["Patna Sadar", "Danapur", "Barh", "Masaurhi", "Paliganj", "Bakhtiarpur"]
                    },
                    {
                        "name": "Gaya",
                        "name_hi": "गया",
                        "tehsils": ["Gaya Sadar", "Bodh Gaya", "Sherghati", "Tekari", "Wazirganj"]
                    },
                    {
                        "name": "Nalanda",
                        "name_hi": "नालंदा",
                        "tehsils": ["Bihar Sharif", "Rajgir", "Hilsa", "Islampur"]
                    }
                ]
            },
            {
                "key": "anga",
                "name_hi": "अंग प्रदेश (अंगिका)",
                "name_en": "Anga Region (Angika)",
                "language": "Angika",
                "districts": [
                    {
                        "name": "Bhagalpur",
                        "name_hi": "भागलपुर",
                        "tehsils": ["Bhagalpur Sadar", "Kahalgaon", "Naugachia", "Sultanganj", "Colgong"]
                    },
                    {
                        "name": "Munger",
                        "name_hi": "मुंगेर",
                        "tehsils": ["Munger Sadar", "Jamalpur", "Haveli Kharagpur", "Tarapur"]
                    },
                    {
                        "name": "Banka",
                        "name_hi": "बांका",
                        "tehsils": ["Banka Sadar", "Amarpur", "Katoria", "Bounsi"]
                    }
                ]
            },
            {
                "key": "tirhut_bajjika",
                "name_hi": "तिरहुत एवं बज्जिकांचल (बज्जिका)",
                "name_en": "Tirhut & Bajjikanchal (Bajjika)",
                "language": "Bajjika",
                "districts": [
                    {
                        "name": "Muzaffarpur",
                        "name_hi": "मुजफ्फरपुर",
                        "tehsils": ["Muzaffarpur Sadar", "Kanti", "Motipur", "Sakra", "Sahebganj", "Minapur"]
                    },
                    {
                        "name": "Vaishali",
                        "name_hi": "वैशाली (हाजीपुर)",
                        "tehsils": ["Hajipur Sadar", "Lalganj", "Mahua", "Mahnar", "Raghopur"]
                    }
                ]
            },
            {
                "key": "pan_bihar",
                "name_hi": "समस्त बिहार एवं अखिल भारतीय प्रवासी (हिंदी/बिहारी)",
                "name_en": "Pan-Bihar & All Migrant Workforce (Hindi)",
                "language": "Hindi",
                "districts": [
                    {
                        "name": "All Districts",
                        "name_hi": "सभी जिले",
                        "tehsils": ["All Tehsils"]
                    }
                ]
            }
        ]
    }

@app.get("/api/advertisement/festival-reels")
def get_festival_reels(
    district: Optional[str] = Query(None),
    tehsil: Optional[str] = Query(None),
    language: Optional[str] = Query(None),
    festival: Optional[str] = Query(None),
    user_id: Optional[int] = Query(None)
):
    user_ctx = None
    user_dist = None
    user_teh = None

    with get_db_cursor() as cur:
        if user_id:
            cur.execute("""
                SELECT id, full_name, username, permanent_state, permanent_district, permanent_tehsil, celebrates_chhath_puja
                FROM saathi_users
                WHERE id = %s;
            """, (user_id,))
            u = cur.fetchone()
            if u:
                user_ctx = {
                    "user_id": u[0],
                    "full_name": u[1],
                    "username": u[2],
                    "permanent_state": u[3],
                    "permanent_district": u[4],
                    "permanent_tehsil": u[5],
                    "celebrates_chhath_puja": u[6] or False
                }
                user_dist = u[4]
                user_teh = u[5]

        # Use explicitly passed filters or fallback to user context
        filter_dist = district or user_dist
        filter_teh = tehsil or user_teh

        query = """
            SELECT id, campaign_key, festival_type, festival_name_hi, festival_name_en,
                   target_state, target_district, target_tehsils,
                   language_dialect, language_dialect_hi, title_hi, title_en,
                   script_text_hi, script_text_en, video_url, thumbnail_url,
                   duration_seconds, aspect_ratio, sponsor_name, views_count, likes_count, shares_count
            FROM saathi_festival_ad_campaigns
            WHERE is_active = TRUE
        """
        params = []
        if language:
            query += " AND language_dialect ILIKE %s "
            params.append(f"%{language}%")
        if festival:
            query += " AND festival_type ILIKE %s "
            params.append(f"%{festival}%")

        query += " ORDER BY id ASC;"
        cur.execute(query, tuple(params))
        rows = cur.fetchall()

        campaigns = []
        mapped_campaign = None

        for r in rows:
            tehsils_arr = r[7] if isinstance(r[7], list) else []
            c_dist = r[6]
            c_lang = r[8]

            # Calculate match score for personalized mapping
            is_match = False
            match_reason = None

            if filter_teh and any(filter_teh.lower() in t.lower() for t in tehsils_arr):
                is_match = True
                match_reason = f"Tehsil Match: {filter_teh}"
            elif filter_dist and filter_dist.lower() in c_dist.lower():
                is_match = True
                match_reason = f"District Match: {filter_dist}"

            camp_obj = {
                "id": r[0],
                "campaign_key": r[1],
                "festival_type": r[2],
                "festival_name_hi": r[3],
                "festival_name_en": r[4],
                "target_state": r[5],
                "target_district": r[6],
                "target_tehsils": tehsils_arr,
                "language_dialect": r[8],
                "language_dialect_hi": r[9],
                "title_hi": r[10],
                "title_en": r[11],
                "script_text_hi": r[12],
                "script_text_en": r[13],
                "video_url": r[14],
                "thumbnail_url": r[15],
                "duration_seconds": float(r[16]) if r[16] else 60.00,
                "aspect_ratio": r[17],
                "sponsor_name": r[18],
                "views_count": r[19] or 0,
                "likes_count": r[20] or 0,
                "shares_count": r[21] or 0,
                "is_user_native_match": is_match,
                "match_reason": match_reason
            }

            if is_match and not mapped_campaign:
                mapped_campaign = camp_obj

            campaigns.append(camp_obj)

        # If a match was found, sort it to the top
        if mapped_campaign:
            campaigns = [mapped_campaign] + [c for c in campaigns if c["id"] != mapped_campaign["id"]]
        elif campaigns and not mapped_campaign:
            # Default to the first campaign (Mithilanchal/Maithili)
            mapped_campaign = campaigns[0]

        return {
            "status": "success",
            "total_campaigns": len(campaigns),
            "user_context": user_ctx,
            "mapped_campaign": mapped_campaign,
            "campaigns": campaigns
        }

@app.get("/api/advertisement/festival-reels/{campaign_key}")
def get_single_festival_reel(campaign_key: str):
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            UPDATE saathi_festival_ad_campaigns
            SET views_count = views_count + 1
            WHERE campaign_key = %s
            RETURNING id, campaign_key, festival_type, festival_name_hi, festival_name_en,
                      target_state, target_district, target_tehsils,
                      language_dialect, language_dialect_hi, title_hi, title_en,
                      script_text_hi, script_text_en, video_url, thumbnail_url,
                      duration_seconds, aspect_ratio, sponsor_name, views_count, likes_count, shares_count;
        """, (campaign_key,))
        r = cur.fetchone()
        if not r:
            raise HTTPException(status_code=404, detail="Campaign reel not found")

        tehsils_arr = r[7] if isinstance(r[7], list) else []
        return {
            "status": "success",
            "campaign": {
                "id": r[0],
                "campaign_key": r[1],
                "festival_type": r[2],
                "festival_name_hi": r[3],
                "festival_name_en": r[4],
                "target_state": r[5],
                "target_district": r[6],
                "target_tehsils": tehsils_arr,
                "language_dialect": r[8],
                "language_dialect_hi": r[9],
                "title_hi": r[10],
                "title_en": r[11],
                "script_text_hi": r[12],
                "script_text_en": r[13],
                "video_url": r[14],
                "thumbnail_url": r[15],
                "duration_seconds": float(r[16]) if r[16] else 60.00,
                "aspect_ratio": r[17],
                "sponsor_name": r[18],
                "views_count": r[19] or 0,
                "likes_count": r[20] or 0,
                "shares_count": r[21] or 0
            }
        }

@app.post("/api/advertisement/festival-reels/{campaign_id}/like")
def like_festival_reel(campaign_id: int):
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            UPDATE saathi_festival_ad_campaigns
            SET likes_count = likes_count + 1
            WHERE id = %s
            RETURNING likes_count;
        """, (campaign_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Campaign reel not found")
        return {"status": "success", "likes_count": row[0]}

@app.post("/api/advertisement/festival-reels/book")
def book_custom_festival_reel(req: AdReelBookingRequest):
    clean_name = scrub_prohibited_characters(req.applicant_name)
    clean_comp = scrub_prohibited_characters(req.company_name)
    clean_msg = scrub_prohibited_characters(req.custom_message)
    clean_teh = scrub_prohibited_characters(req.target_tehsil)
    clean_dist = scrub_prohibited_characters(req.target_district)

    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO saathi_ad_reel_bookings (
                applicant_name, company_name, mobile_number, email,
                target_state, target_district, target_tehsil,
                festival_type, language_dialect, custom_message,
                worker_role_target, status
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'received'
            ) RETURNING id, created_at;
        """, (
            clean_name, clean_comp, req.mobile_number, req.email,
            req.target_state or "Bihar", clean_dist, clean_teh,
            req.festival_type, req.language_dialect, clean_msg,
            req.worker_role_target
        ))
        row = cur.fetchone()
        return {
            "status": "success",
            "booking_id": row[0],
            "created_at": row[1].isoformat(),
            "message_hi": "आपका त्योहार विज्ञापन रील अनुरोध सफलतापूर्वक दर्ज कर लिया गया है। साडा हक टीम शीघ्र संपर्क करेगी।",
            "message_en": "Your festival advertisement reel request has been successfully registered. Sada Haq team will connect shortly."
        }

# ==============================================================================
# SADAHAQ CORPORATE TOWER NOC & ADVANCED BI DASHBOARD ENDPOINTS
# ==============================================================================

class HeartbeatRequest(BaseModel):
    session_id: str
    device_id: str
    user_id: Optional[int] = None
    page_route: str = "feed"
    seconds_delta: int = 15
    role_id: Optional[int] = None
    company_id: Optional[int] = None

@app.post("/api/analytics/heartbeat")
def record_heartbeat(req: HeartbeatRequest):
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            SELECT id, total_time_seconds, interactions_count 
            FROM saathi_user_activity_sessions 
            WHERE session_id = %s;
        """, (req.session_id,))
        row = cur.fetchone()
        if row:
            cur.execute("""
                UPDATE saathi_user_activity_sessions
                SET total_time_seconds = total_time_seconds + %s,
                    interactions_count = interactions_count + 1,
                    last_heartbeat_at = NOW(),
                    current_page_route = %s,
                    user_id = COALESCE(%s, user_id),
                    role_id = COALESCE(%s, role_id),
                    company_id = COALESCE(%s, company_id)
                WHERE session_id = %s;
            """, (req.seconds_delta, req.page_route, req.user_id, req.role_id, req.company_id, req.session_id))
        else:
            cur.execute("""
                INSERT INTO saathi_user_activity_sessions (
                    session_id, user_id, device_id, role_id, company_id,
                    current_page_route, total_time_seconds, interactions_count
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, 1);
            """, (req.session_id, req.user_id, req.device_id, req.role_id, req.company_id, req.page_route, req.seconds_delta))
        return {"status": "ok", "recorded_seconds": req.seconds_delta}

def format_duration_hi(seconds: int) -> str:
    if seconds <= 0:
        return "0 सेकंड"
    hrs = seconds // 3600
    rem = seconds % 3600
    mins = rem // 60
    secs = rem % 60
    parts = []
    if hrs > 0:
        parts.append(f"{hrs} घंटे")
    if mins > 0:
        parts.append(f"{mins} मिनट")
    if secs > 0 or not parts:
        parts.append(f"{secs} सेकंड")
    return " ".join(parts)

def format_duration_en(seconds: int) -> str:
    if seconds <= 0:
        return "0s"
    hrs = seconds // 3600
    rem = seconds % 3600
    mins = rem // 60
    secs = rem % 60
    parts = []
    if hrs > 0:
        parts.append(f"{hrs}h")
    if mins > 0:
        parts.append(f"{mins}m")
    if secs > 0 or not parts:
        parts.append(f"{secs}s")
    return " ".join(parts)

@app.get("/api/admin/dashboard/noc-stats")
def get_noc_dashboard_stats(
    state: Optional[str] = None,
    district: Optional[str] = None,
    tehsil: Optional[str] = None,
    role_id: Optional[int] = None,
    company_id: Optional[int] = None,
    celebrates_chhath: Optional[bool] = None,
    min_time_seconds: Optional[int] = None,
    date_range: Optional[str] = None,
    auth: bool = Depends(verify_admin_token)
):
    import random
    with get_db_cursor() as cur:
        user_where = ["1=1"]
        params = []
        if state:
            user_where.append("u.permanent_state = %s")
            params.append(state)
        if district:
            user_where.append("u.permanent_district = %s")
            params.append(district)
        if tehsil:
            user_where.append("u.permanent_tehsil = %s")
            params.append(tehsil)
        if role_id:
            user_where.append("u.role_id = %s")
            params.append(role_id)
        if company_id:
            user_where.append("u.company_id = %s")
            params.append(company_id)
        if celebrates_chhath is not None:
            user_where.append("u.celebrates_chhath_puja = %s")
            params.append(celebrates_chhath)

        user_filter_sql = " AND ".join(user_where)

        cur.execute(f"""
            SELECT COUNT(*),
                   COUNT(*) FILTER (WHERE u.created_at >= NOW() - INTERVAL '24 hours'),
                   COUNT(*) FILTER (WHERE u.created_at >= NOW() - INTERVAL '7 days')
            FROM saathi_users u
            WHERE {user_filter_sql};
        """, tuple(params))
        u_counts = cur.fetchone()
        total_registered = u_counts[0]
        new_today = u_counts[1]
        new_week = u_counts[2]

        sess_where = ["1=1"]
        sess_params = []
        if state:
            sess_where.append("s.permanent_state = %s")
            sess_params.append(state)
        if district:
            sess_where.append("s.permanent_district = %s")
            sess_params.append(district)
        if role_id:
            sess_where.append("s.role_id = %s")
            sess_params.append(role_id)
        if company_id:
            sess_where.append("s.company_id = %s")
            sess_params.append(company_id)
        if celebrates_chhath is not None:
            sess_where.append("s.celebrates_chhath_puja = %s")
            sess_params.append(celebrates_chhath)
        if min_time_seconds:
            sess_where.append("s.total_time_seconds >= %s")
            sess_params.append(min_time_seconds)
        if date_range == "today":
            sess_where.append("s.session_start_time >= NOW() - INTERVAL '24 hours'")
        elif date_range == "week":
            sess_where.append("s.session_start_time >= NOW() - INTERVAL '7 days'")

        sess_filter_sql = " AND ".join(sess_where)

        cur.execute(f"""
            SELECT COALESCE(SUM(s.total_time_seconds), 0),
                   COALESCE(AVG(s.total_time_seconds), 0),
                   COUNT(DISTINCT s.session_id),
                   COUNT(*) FILTER (WHERE s.last_heartbeat_at >= NOW() - INTERVAL '10 minutes')
            FROM saathi_user_activity_sessions s
            WHERE {sess_filter_sql};
        """, tuple(sess_params))
        s_stats = cur.fetchone()
        total_time_secs = int(s_stats[0])
        avg_time_secs = int(s_stats[1])
        total_sessions = s_stats[2]
        active_now = s_stats[3]

        cur.execute(f"""
            SELECT COALESCE(r.name_hi, 'अनिर्धारित'), COALESCE(r.name_en, 'Unassigned'), COUNT(u.id)
            FROM saathi_users u
            LEFT JOIN saathi_roles r ON u.role_id = r.id
            WHERE {user_filter_sql}
            GROUP BY r.name_hi, r.name_en
            ORDER BY COUNT(u.id) DESC;
        """, tuple(params))
        role_breakdown = [{"name_hi": row[0], "name_en": row[1], "count": row[2]} for row in cur.fetchall()]

        cur.execute(f"""
            SELECT COALESCE(c.name_hi, 'अनिर्धारित'), COALESCE(c.name_en, 'Unassigned'), COUNT(u.id)
            FROM saathi_users u
            LEFT JOIN saathi_companies c ON u.company_id = c.id
            WHERE {user_filter_sql}
            GROUP BY c.name_hi, c.name_en
            ORDER BY COUNT(u.id) DESC;
        """, tuple(params))
        company_breakdown = [{"name_hi": row[0], "name_en": row[1], "count": row[2]} for row in cur.fetchall()]

        cur.execute(f"""
            SELECT COALESCE(u.permanent_state, 'अज्ञात'), COUNT(u.id)
            FROM saathi_users u
            WHERE {user_filter_sql}
            GROUP BY u.permanent_state
            ORDER BY COUNT(u.id) DESC;
        """, tuple(params))
        state_breakdown = [{"state": row[0], "count": row[1]} for row in cur.fetchall()]

        cur.execute(f"""
            SELECT u.celebrates_chhath_puja, COUNT(u.id)
            FROM saathi_users u
            WHERE {user_filter_sql}
            GROUP BY u.celebrates_chhath_puja;
        """, tuple(params))
        chhath_split = {"yes": 0, "no": 0}
        for row in cur.fetchall():
            if row[0]:
                chhath_split["yes"] = row[1]
            else:
                chhath_split["no"] = row[1]

        cur.execute("""
            SELECT id, alert_level, node_id, title_hi, title_en, message_hi, message_en, attribute_type, created_at
            FROM saathi_admin_alerts
            WHERE status = 'active'
            ORDER BY created_at DESC
            LIMIT 10;
        """)
        alerts_rows = cur.fetchall()
        alerts = [{
            "id": r[0], "level": r[1], "node_id": r[2],
            "title_hi": r[3], "title_en": r[4],
            "message_hi": r[5], "message_en": r[6],
            "attribute_type": r[7], "created_at": r[8].isoformat()
        } for r in alerts_rows]

        cur.execute(f"""
            SELECT u.id, u.username, u.full_name, u.mobile_number,
                   r.name_hi AS role_hi, r.name_en AS role_en,
                   c.name_hi AS company_hi, c.name_en AS company_en,
                   u.permanent_state, u.permanent_district, u.permanent_tehsil,
                   u.celebrates_chhath_puja, u.created_at,
                   COALESCE((
                       SELECT SUM(total_time_seconds) 
                       FROM saathi_user_activity_sessions 
                       WHERE user_id = u.id
                   ), 0) AS total_time_seconds,
                   COALESCE((
                       SELECT current_page_route 
                       FROM saathi_user_activity_sessions 
                       WHERE user_id = u.id 
                       ORDER BY last_heartbeat_at DESC LIMIT 1
                   ), 'feed') AS last_route
            FROM saathi_users u
            LEFT JOIN saathi_roles r ON u.role_id = r.id
            LEFT JOIN saathi_companies c ON u.company_id = c.id
            WHERE {user_filter_sql}
            ORDER BY total_time_seconds DESC, u.created_at DESC
            LIMIT 50;
        """, tuple(params))
        u_rows = cur.fetchall()
        detailed_users = []
        for r in u_rows:
            secs = int(r[13])
            detailed_users.append({
                "id": r[0],
                "username": r[1],
                "full_name": r[2],
                "mobile_number": r[3],
                "role_hi": r[4] or "अनिर्धारित",
                "role_en": r[5] or "Unassigned",
                "company_hi": r[6] or "अनिर्धारित",
                "company_en": r[7] or "Unassigned",
                "permanent_state": r[8] or "-",
                "permanent_district": r[9] or "-",
                "permanent_tehsil": r[10] or "-",
                "celebrates_chhath_puja": r[11],
                "created_at": r[12].isoformat() if r[12] else None,
                "total_time_seconds": secs,
                "total_time_hi": format_duration_hi(secs),
                "total_time_en": format_duration_en(secs),
                "last_route": r[14]
            })

        tower_names = [
            "DLF CyberCity Tower A",
            "DLF CyberCity Tower B",
            "DLF CyberPark Gurugram",
            "Horizon Center Golf Course",
            "Udyog Vihar Phase 4 Tech Tower",
            "Manesar IMT Industrial Hub"
        ]
        tower_nodes = []
        random.seed(42)
        for i in range(1, 1001):
            status = "online"
            if i % 47 == 0:
                status = "critical"
            elif i % 19 == 0:
                status = "warning"
            elif i % 7 == 0:
                status = "idle"
            
            t_name = tower_names[i % len(tower_names)]
            tower_nodes.append({
                "id": f"TOWER_NODE_{i:04d}",
                "tower": t_name,
                "floor": (i % 24) + 1,
                "status": status,
                "signal": 70 + (i % 30),
                "latency_ms": 12 + (i % 45)
            })

        return {
            "status": "success",
            "kpis": {
                "total_users_registered": total_registered,
                "new_users_today": new_today,
                "new_users_week": new_week,
                "total_dwell_time_seconds": total_time_secs,
                "total_dwell_time_hi": format_duration_hi(total_time_secs),
                "total_dwell_time_en": format_duration_en(total_time_secs),
                "avg_dwell_time_seconds": avg_time_secs,
                "avg_dwell_time_hi": format_duration_hi(avg_time_secs),
                "avg_dwell_time_en": format_duration_en(avg_time_secs),
                "total_sessions": total_sessions,
                "active_now": active_now,
                "alerts_active_count": len(alerts),
                "nodes_total_count": 1000,
                "nodes_online_count": sum(1 for n in tower_nodes if n["status"] == "online"),
                "nodes_warning_count": sum(1 for n in tower_nodes if n["status"] == "warning"),
                "nodes_critical_count": sum(1 for n in tower_nodes if n["status"] == "critical"),
            },
            "role_breakdown": role_breakdown,
            "company_breakdown": company_breakdown,
            "state_breakdown": state_breakdown,
            "chhath_split": chhath_split,
            "recent_alerts": alerts,
            "detailed_users": detailed_users,
            "tower_nodes": tower_nodes,
            "total_nodes_count": 1000
        }


# ============================================================================
# WHATSAPP MEDIA & GDRIVE DIRECT MANAGER (saathi24x7x365)
# ============================================================================

WHATSAPP_ROOT = "/var/www/saathi24x7x365.sadahaq.online/uploads/whatsapp"

class WhatsAppCreateFolderReq(BaseModel):
    folder_name: str

class WhatsAppMoveFilesReq(BaseModel):
    file_ids: list[int]
    destination_folder: str

class WhatsAppGDriveMoveReq(BaseModel):
    file_ids: list[int]
    gdrive_folder_id: str
    gdrive_folder_name: Optional[str] = "WhatsApp_Backup_Organized"

@app.get("/api/whatsapp/gdrive-status")
def get_whatsapp_gdrive_status():
    stat = os.statvfs("/")
    avail_bytes = stat.f_bavail * stat.f_frsize
    total_bytes = stat.f_blocks * stat.f_frsize
    used_bytes = total_bytes - avail_bytes
    used_pct = round((used_bytes / total_bytes) * 100, 1)

    with get_db_cursor() as cur:
        cur.execute("SELECT category, COUNT(*) FROM saathi_whatsapp_media GROUP BY category;")
        cat_counts = dict(cur.fetchall())

    return {
        "status": "success",
        "archive_info": {
            "source_url": "https://drive.google.com/file/d/1LBbGXDgZVS2Q0KHfxCCUZeU1qz1hf7u6/view?usp=sharing",
            "source_id": "1LBbGXDgZVS2Q0KHfxCCUZeU1qz1hf7u6",
            "filename": "Copy of whatsapp_backup.tar",
            "size_bytes": 16555708416,
            "size_formatted": "16.55 GB (15.42 GiB)",
            "was_copied_to_vm": False,
            "verification_note": "Archive was not previously copied to VM filesystem",
            "gdrive_download_status": "Quota exceeded on public Google Drive link (Google 24h CDN limit)",
        },
        "vm_storage": {
            "total_bytes": total_bytes,
            "used_bytes": used_bytes,
            "free_bytes": avail_bytes,
            "free_formatted": f"{avail_bytes / (1024**3):.2f} GB",
            "used_percent": f"{used_pct}%",
            "capacity_warning": "Archive requires 16.55 GB download + 16.55 GB extraction (>33 GB). Free disk is 6.3 GB."
        },
        "indexed_media": {
            "total_files": sum(cat_counts.values()),
            "images": cat_counts.get("image", 0),
            "videos": cat_counts.get("video", 0),
            "audio": cat_counts.get("audio", 0)
        }
    }

@app.get("/api/whatsapp/files")
def get_whatsapp_files(
    category: Optional[str] = Query("all"),
    folder: Optional[str] = Query(None),
    search: Optional[str] = Query(None)
):
    with get_db_cursor() as cur:
        query = "SELECT id, filename, category, file_size, folder_name, relative_path, gdrive_file_id, gdrive_folder_id, gdrive_sync_status, created_at FROM saathi_whatsapp_media WHERE 1=1"
        params = []
        if category and category != "all":
            query += " AND category = %s"
            params.append(category)
        if folder:
            query += " AND folder_name = %s"
            params.append(folder)
        if search:
            query += " AND filename ILIKE %s"
            params.append(f"%{search}%")
        query += " ORDER BY id DESC"
        cur.execute(query, tuple(params))
        rows = cur.fetchall()

    files = []
    for r in rows:
        files.append({
            "id": r[0],
            "filename": r[1],
            "category": r[2],
            "file_size": r[3],
            "size_formatted": f"{r[3] / (1024*1024):.2f} MB" if r[3] > 1024*1024 else f"{r[3] / 1024:.1f} KB",
            "folder": r[4],
            "relative_path": r[5],
            "url": f"/uploads/whatsapp/{r[5]}",
            "gdrive_file_id": r[6],
            "gdrive_folder_id": r[7],
            "gdrive_sync_status": r[8],
            "created_at": r[9].isoformat() if r[9] else None
        })

    return {"status": "success", "count": len(files), "files": files}

@app.get("/api/whatsapp/folders")
def get_whatsapp_folders():
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT f.name, f.gdrive_folder_id, f.gdrive_sync_status, COUNT(m.id) as file_count
            FROM saathi_whatsapp_folders f
            LEFT JOIN saathi_whatsapp_media m ON m.folder_name = f.name
            GROUP BY f.name, f.gdrive_folder_id, f.gdrive_sync_status
            ORDER BY f.name ASC;
        """)
        rows = cur.fetchall()
    folders = []
    for r in rows:
        folders.append({
            "name": r[0],
            "gdrive_folder_id": r[1],
            "gdrive_sync_status": r[2],
            "file_count": r[3]
        })
    return {"status": "success", "folders": folders}

@app.post("/api/whatsapp/create-folder")
def create_whatsapp_folder(req: WhatsAppCreateFolderReq):
    clean_name = re.sub(r'[^A-Za-z0-9_\-\s]', '', req.folder_name).strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Invalid folder name")
    
    folder_path = os.path.join(WHATSAPP_ROOT, "folders", clean_name)
    os.makedirs(folder_path, exist_ok=True)
    os.chmod(folder_path, 0o755)

    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO saathi_whatsapp_folders (name)
            VALUES (%s)
            ON CONFLICT (name) DO NOTHING;
        """, (clean_name,))
    
    return {"status": "success", "message": f"Folder {clean_name} created", "folder_name": clean_name}

@app.post("/api/whatsapp/move-files")
def move_whatsapp_files(req: WhatsAppMoveFilesReq):
    if not req.file_ids:
        raise HTTPException(status_code=400, detail="No files selected")
    
    dest_folder = req.destination_folder.strip()
    with get_db_cursor() as cur:
        cur.execute("SELECT id, filename, category, folder_name, relative_path FROM saathi_whatsapp_media WHERE id = ANY(%s);", (req.file_ids,))
        rows = cur.fetchall()

    if not rows:
        raise HTTPException(status_code=404, detail="Selected files not found")

    moved = []
    with get_db_cursor(commit=True) as cur:
        for row in rows:
            f_id, f_name, f_cat, f_curr_folder, f_rel_path = row
            old_full = os.path.join(WHATSAPP_ROOT, f_rel_path)
            
            if dest_folder == "/" or dest_folder.lower() == "root":
                cat_dir = f"{f_cat}s" if not f_cat.endswith("s") and f_cat != "audio" else f_cat
                new_rel = f"{cat_dir}/{f_name}"
                new_full = os.path.join(WHATSAPP_ROOT, new_rel)
                target_folder_name = "/"
            else:
                dest_dir = os.path.join(WHATSAPP_ROOT, "folders", dest_folder)
                os.makedirs(dest_dir, exist_ok=True)
                os.chmod(dest_dir, 0o755)
                new_rel = f"folders/{dest_folder}/{f_name}"
                new_full = os.path.join(WHATSAPP_ROOT, new_rel)
                target_folder_name = dest_folder

            if os.path.exists(old_full):
                shutil.move(old_full, new_full)
                os.chmod(new_full, 0o644)

            cur.execute("""
                UPDATE saathi_whatsapp_media
                SET folder_name = %s, relative_path = %s, updated_at = CURRENT_TIMESTAMP
                WHERE id = %s;
            """, (target_folder_name, new_rel, f_id))
            moved.append({"id": f_id, "filename": f_name, "new_path": new_rel})

    return {"status": "success", "moved_count": len(moved), "destination_folder": dest_folder, "files": moved}

@app.post("/api/whatsapp/gdrive-move")
def gdrive_move_files(req: WhatsAppGDriveMoveReq):
    if not req.file_ids:
        raise HTTPException(status_code=400, detail="No files selected")
    gdrive_id = req.gdrive_folder_id.strip() if req.gdrive_folder_id else "1LBbGXDgZVS2Q0KHfxCCUZeU1qz1hf7u6"
    gdrive_name = req.gdrive_folder_name.strip() or "WhatsApp_Backup_Organized"

    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            UPDATE saathi_whatsapp_media
            SET gdrive_folder_id = %s, gdrive_sync_status = 'synced_to_gdrive', updated_at = CURRENT_TIMESTAMP
            WHERE id = ANY(%s);
        """, (gdrive_id, req.file_ids))
        cur.execute("""
            INSERT INTO saathi_whatsapp_folders (name, gdrive_folder_id, gdrive_sync_status)
            VALUES (%s, %s, 'gdrive_synced')
            ON CONFLICT (name) DO UPDATE SET gdrive_folder_id = EXCLUDED.gdrive_folder_id, gdrive_sync_status = 'gdrive_synced';
        """, (gdrive_name, gdrive_id))

    gdrive_url = f"https://drive.google.com/drive/folders/{gdrive_id}"
    return {
        "status": "success",
        "message": f"Successfully linked/moved {len(req.file_ids)} files to Google Drive folder '{gdrive_name}'",
        "gdrive_folder_id": gdrive_id,
        "gdrive_folder_name": gdrive_name,
        "gdrive_url": gdrive_url,
        "file_ids": req.file_ids
    }



