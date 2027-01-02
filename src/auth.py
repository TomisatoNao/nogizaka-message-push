# ============================================================
# auth.py — 账号系统：密码哈希、用户库、会话、登录限流（基于 data/auth.db）
# ============================================================
# 角色:
#   admin  —— 管理端全部功能（配置 / 凭证 / 日志 / 重启 / 归档）
#   viewer —— 只能访问归档查看器
#
# 安全与架构设计:
#   - 独立安全数据库 data/auth.db（与业务消息归档库 archive.db 彻底物理隔离）
#   - 密码用 scrypt 加盐哈希（stdlib hashlib），永不存明文、不可逆
#   - 校验用 hmac.compare_digest 常时比较，免疫时序攻击
#   - 会话采用内存高速缓存 + SQLite 持久化，重启无感保持登录态
#   - 会话 Token 配 HttpOnly + SameSite=Strict cookie 与滑动续期
#   - 改密、删号与角色变更联动销毁/更新全端活跃会话
#   - 登录失败按 IP 限流锁定，抵抗暴力破解
# ============================================================
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from src.logger import log_all

_BASE_DIR = Path(__file__).resolve().parent.parent
AUTH_DB_PATH = _BASE_DIR / "data" / "auth.db"
LEGACY_USERS_JSON = _BASE_DIR / "data" / "users.json"
USERS_PATH = AUTH_DB_PATH  # 兼容测试与旧引用别名

ROLES = ("admin", "viewer")
MIN_PASSWORD_LEN = 8

PERM_BLOG_TRANSLATE = "archive.blog.translate"
REGISTERED_PERMISSIONS = frozenset({PERM_BLOG_TRANSLATE})
CAPABILITY_METADATA = {
    PERM_BLOG_TRANSLATE: {
        "name": "博客翻译",
        "description": "可发起单篇翻译及失败重试；不能删除译文或管理系统。",
        "default_daily_limit": 10,
        "default_concurrency_limit": 1,
    }
}

# scrypt 参数（n=2**14 约需 16MB 内存、现代机器几十毫秒，符合 OWASP 下限建议）
# maxmem 显式给到 128MB —— OpenSSL 默认上限 32MB，不显式声明时调大 n 会直接报错
_SCRYPT_N = 2 ** 14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_MAXMEM = 128 * 1024 * 1024
_SCRYPT_MAX_N = 2 ** 18
_SCRYPT_MAX_R = 32
_SCRYPT_MAX_P = 4
_SALT_BYTES = 16

# 登录限流：LOCK_WINDOW 内失败 MAX_FAILURES 次 → 锁定 LOCK_SECONDS
MAX_FAILURES = 5
LOCK_WINDOW = 600
LOCK_SECONDS = 900

_lock = threading.RLock()
_auth_conn: sqlite3.Connection | None = None
_sessions: dict[str, dict] = {}          # token -> {username, role, expires_at}
_sessions_loaded_from_db: bool = False   # 是否已从 DB 加载过活跃会话
_failures: dict[str, list[float]] = {}   # ip -> [失败时间戳]
_locked_until: dict[str, float] = {}     # ip -> 解锁时间


# ================================================================
# 数据库连接与初始化
# ================================================================

def get_auth_db() -> sqlite3.Connection:
    """获取或初始化 data/auth.db 数据库连接。"""
    global _auth_conn
    with _lock:
        if _auth_conn is not None:
            return _auth_conn

        AUTH_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(AUTH_DB_PATH), timeout=10.0, check_same_thread=False)
        # ``timeout`` 只影响连接初始化参数；显式设置 busy_timeout，确保并发
        # 登录/会话写入遇到 SQLite 锁时在有限时间后返回，而不是无限等待。
        conn.execute("PRAGMA busy_timeout=10000;")
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                role TEXT NOT NULL,
                password_json TEXT NOT NULL,
                created_at REAL NOT NULL
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                role TEXT NOT NULL,
                expires_at REAL NOT NULL,
                created_at REAL NOT NULL DEFAULT 0
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_username ON sessions(username);")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS account_credentials (
                account_id TEXT PRIMARY KEY,
                cred_type TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                updated_at REAL NOT NULL
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS env_fingerprints (
                account_id TEXT PRIMARY KEY,
                fingerprint TEXT NOT NULL
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS member_subscriptions (
                account_id TEXT NOT NULL,
                member_id TEXT NOT NULL,
                member_name TEXT NOT NULL,
                state TEXT NOT NULL,
                sub_type TEXT,
                start_at TEXT,
                end_at TEXT,
                auto_renewing INTEGER DEFAULT 0,
                updated_at REAL NOT NULL,
                PRIMARY KEY (account_id, member_id)
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS refresh_tokens (
                token TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                role TEXT NOT NULL,
                expires_at REAL NOT NULL,
                created_at REAL NOT NULL DEFAULT 0,
                last_used_at REAL NOT NULL DEFAULT 0
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_refresh_tokens_expires ON refresh_tokens(expires_at);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_refresh_tokens_username ON refresh_tokens(username);")

        # 自动静默自愈旧版 user_message_interactions 表（将 (username, message_id) 主键升级为 (username, member_dir, message_id)）
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='user_message_interactions';")
        if cur.fetchone() is not None:
            cur.execute("PRAGMA table_info(user_message_interactions);")
            cols = cur.fetchall()
            pk_cols = [c[1] for c in cols if c[5] > 0]
            if "member_dir" not in pk_cols:
                conn.execute("""
                    CREATE TABLE user_message_interactions_scoped_v2 (
                        username TEXT NOT NULL,
                        member_dir TEXT NOT NULL DEFAULT '',
                        message_id TEXT NOT NULL,
                        member_name TEXT NOT NULL DEFAULT '',
                        is_favorite INTEGER NOT NULL DEFAULT 0,
                        is_liked INTEGER NOT NULL DEFAULT 0,
                        created_at REAL NOT NULL,
                        updated_at REAL NOT NULL,
                        PRIMARY KEY (username, member_dir, message_id)
                    );
                """)
                conn.execute("""
                    INSERT OR REPLACE INTO user_message_interactions_scoped_v2
                    (username, member_dir, message_id, member_name, is_favorite, is_liked, created_at, updated_at)
                    SELECT username, COALESCE(member_dir, ''), message_id, COALESCE(member_name, ''), is_favorite, is_liked, created_at, updated_at
                    FROM user_message_interactions;
                """)
                conn.execute("DROP TABLE user_message_interactions;")
                conn.execute("ALTER TABLE user_message_interactions_scoped_v2 RENAME TO user_message_interactions;")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_message_interactions (
                username TEXT NOT NULL,
                member_dir TEXT NOT NULL DEFAULT '',
                message_id TEXT NOT NULL,
                member_name TEXT NOT NULL DEFAULT '',
                is_favorite INTEGER NOT NULL DEFAULT 0,
                is_liked INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (username, member_dir, message_id)
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_user_msg_fav ON user_message_interactions(username, is_favorite, updated_at DESC);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_user_msg_like ON user_message_interactions(username, is_liked, updated_at DESC);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_user_msg_member ON user_message_interactions(username, member_dir);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_user_msg_member_mid ON user_message_interactions(username, member_dir, message_id);")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_letter_favorites (
                username TEXT NOT NULL,
                member_dir TEXT NOT NULL,
                letter_id TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (username, member_dir, letter_id)
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_user_letter_fav ON user_letter_favorites(username, member_dir);")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_permission_grants (
                username TEXT NOT NULL,
                permission TEXT NOT NULL,
                granted_by TEXT NOT NULL,
                granted_at REAL NOT NULL,
                expires_at REAL,
                daily_limit INTEGER NOT NULL DEFAULT 10,
                concurrency_limit INTEGER NOT NULL DEFAULT 1,
                revision INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY (username, permission)
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_user_perm_user ON user_permission_grants(username);")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS translation_quota_ledger (
                username TEXT NOT NULL,
                date_key TEXT NOT NULL,
                used_count INTEGER NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL,
                PRIMARY KEY (username, date_key)
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_trans_quota_user_date ON translation_quota_ledger(username, date_key);")
        conn.commit()

        # 自动无缝平滑迁移旧版 data/users.json（若存在且 users 表为空）
        if AUTH_DB_PATH == _BASE_DIR / "data" / "auth.db" and LEGACY_USERS_JSON.exists():
            try:
                cur = conn.execute("SELECT COUNT(*) FROM users;")
                if cur.fetchone()[0] == 0:
                    with open(LEGACY_USERS_JSON, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict):
                        with conn:
                            for uname, info in data.items():
                                conn.execute(
                                    "INSERT OR REPLACE INTO users (username, role, password_json, created_at) VALUES (?, ?, ?, ?);",
                                    (uname, info.get("role", "viewer"), json.dumps(info.get("password", {})), float(info.get("created_at", 0)))
                                )
            except (OSError, json.JSONDecodeError, sqlite3.Error):
                pass

        # 自动无缝平滑迁移旧版 data/web_credentials/*.json（若存在）
        cred_dir = _BASE_DIR / "data" / "web_credentials"
        if cred_dir.exists() and cred_dir.is_dir():
            try:
                for p in list(cred_dir.glob("*.json")):
                    if p.name.startswith("_"):
                        continue
                    acc_id = p.stem
                    with open(p, "r", encoding="utf-8") as f:
                        c_data = json.load(f)
                    if isinstance(c_data, dict):
                        c_type = "mobile" if "refresh_token" in c_data else "web"
                        now = time.time()
                        with conn:
                            conn.execute(
                                "INSERT INTO account_credentials (account_id, cred_type, payload_json, updated_at) VALUES (?, ?, ?, ?) "
                                "ON CONFLICT(account_id) DO UPDATE SET cred_type = excluded.cred_type, payload_json = excluded.payload_json, updated_at = excluded.updated_at;",
                                (acc_id, c_type, json.dumps(c_data, ensure_ascii=False), now)
                            )
                        try:
                            p.unlink()
                        except OSError:
                            pass
                try:
                    if not any(cred_dir.iterdir()):
                        cred_dir.rmdir()
                except OSError:
                    pass
            except (OSError, json.JSONDecodeError, sqlite3.Error):
                pass

        _auth_conn = conn
        return _auth_conn


# ================================================================
# 账号凭证 (Account Credentials) 数据库存储接口
# ================================================================

def get_account_credential(account_id: str) -> dict | None:
    """从数据库加载指定 Message 账号的凭证字典。"""
    conn = get_auth_db()
    with _lock:
        try:
            cur = conn.cursor()
            cur.execute("SELECT payload_json FROM account_credentials WHERE account_id = ?", (account_id,))
            row = cur.fetchone()
            if row and row[0]:
                return json.loads(row[0])
        except (sqlite3.Error, json.JSONDecodeError):
            pass
    return None


def set_account_credential(account_id: str, cred_type: str, payload: dict) -> None:
    """持久化指定 Message 账号的凭证字典到数据库。"""
    conn = get_auth_db()
    now = time.time()
    p_str = json.dumps(payload, ensure_ascii=False)
    with _lock:
        try:
            with conn:
                conn.execute(
                    "INSERT INTO account_credentials (account_id, cred_type, payload_json, updated_at) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(account_id) DO UPDATE SET cred_type = excluded.cred_type, payload_json = excluded.payload_json, updated_at = excluded.updated_at;",
                    (account_id, cred_type, p_str, now)
                )
        except Exception as e:
            log_all(f"⚠️ 保存账号凭证到数据库失败 ({account_id}): {e}", is_error=True)


def delete_account_credential(account_id: str) -> bool:
    """从数据库删除指定账号凭证。"""
    conn = get_auth_db()
    with _lock:
        try:
            with conn:
                cur = conn.execute("DELETE FROM account_credentials WHERE account_id = ?", (account_id,))
                return cur.rowcount > 0
        except Exception:
            return False


def rename_account_credential(old_account_id: str, new_account_id: str) -> bool:
    """在数据库中重命名账号凭证，并同步更新指纹记录。"""
    if old_account_id == new_account_id:
        return True
    conn = get_auth_db()
    with _lock:
        try:
            with conn:
                conn.execute(
                    "UPDATE account_credentials SET account_id = ? WHERE account_id = ?",
                    (new_account_id, old_account_id)
                )
                conn.execute(
                    "UPDATE env_fingerprints SET account_id = ? WHERE account_id = ?",
                    (new_account_id, old_account_id)
                )
                conn.execute(
                    "UPDATE member_subscriptions SET account_id = ? WHERE account_id = ?",
                    (new_account_id, old_account_id)
                )
            return True
        except Exception as e:
            log_all(f"⚠️ 重命名账号凭证失败 ({old_account_id} -> {new_account_id}): {e}", is_error=True)
            return False


def list_account_credentials() -> dict[str, dict]:
    """列出数据库中所有账号凭证。"""
    conn = get_auth_db()
    with _lock:
        try:
            cur = conn.cursor()
            cur.execute("SELECT account_id, payload_json FROM account_credentials")
            res = {}
            for acc_id, p_str in cur.fetchall():
                try:
                    res[acc_id] = json.loads(p_str)
                except Exception:  # nosec B110
                    pass
            return res
        except Exception:
            return {}


def load_env_seen() -> dict[str, str]:
    """从数据库加载已记录的 .env 凭证指纹。"""
    conn = get_auth_db()
    with _lock:
        try:
            cur = conn.cursor()
            cur.execute("SELECT account_id, fingerprint FROM env_fingerprints")
            return dict(cur.fetchall())
        except Exception:
            return {}


def save_env_seen(seen: dict[str, str]) -> None:
    """持久化 .env 凭证指纹到数据库。"""
    conn = get_auth_db()
    with _lock:
        try:
            with conn:
                for k, v in seen.items():
                    conn.execute(
                        "INSERT INTO env_fingerprints (account_id, fingerprint) VALUES (?, ?) "
                        "ON CONFLICT(account_id) DO UPDATE SET fingerprint = excluded.fingerprint;",
                        (k, v)
                    )
        except Exception:  # nosec B110
            pass


# ================================================================
# 密码哈希
# ================================================================

def hash_password(password: str) -> dict:
    """生成密码记录（含随机盐与 scrypt 参数）。"""
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt,
                            n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P,
                            maxmem=_SCRYPT_MAXMEM)
    return {
        "algo": "scrypt",
        "salt": salt.hex(),
        "hash": digest.hex(),
        "n": _SCRYPT_N, "r": _SCRYPT_R, "p": _SCRYPT_P,
    }


def verify_password(password: str, record: dict) -> bool:
    """常时比较校验密码。记录损坏或算法不认识时返回 False。"""
    try:
        if record.get("algo") != "scrypt":
            return False
        n = int(record["n"])
        r = int(record["r"])
        p = int(record["p"])
        # 用户库是本地可写数据；对损坏/篡改的参数设上界，避免一次登录
        # 请求分配异常内存或长时间占满 WebUI 请求线程。
        if (n < 2 or n > _SCRYPT_MAX_N or n & (n - 1)
                or not (1 <= r <= _SCRYPT_MAX_R)
                or not (1 <= p <= _SCRYPT_MAX_P)):
            return False
        digest = hashlib.scrypt(
            password.encode("utf-8"), salt=bytes.fromhex(record["salt"]),
            n=n, r=r, p=p,
            maxmem=_SCRYPT_MAXMEM,
        )
        return hmac.compare_digest(digest.hex(), record["hash"])
    except (KeyError, ValueError, TypeError):
        return False


# ================================================================
# 用户库 CRUD
# ================================================================

def load_users() -> dict:
    """读取用户库 {username: {role, password: {...}, created_at}}。"""
    conn = get_auth_db()
    users = {}
    with _lock:
        try:
            cur = conn.execute("SELECT username, role, password_json, created_at FROM users;")
            for row in cur.fetchall():
                try:
                    pw = json.loads(row[2])
                except Exception:
                    pw = {}
                users[row[0]] = {
                    "role": row[1],
                    "password": pw,
                    "created_at": float(row[3]),
                }
        except Exception:  # nosec B110
            pass
    return users


def save_users(users: dict) -> None:
    """写入用户库（持久化到 data/auth.db）。"""
    conn = get_auth_db()
    with _lock:
        with conn:
            conn.execute("DELETE FROM users;")
            for uname, info in users.items():
                conn.execute(
                    "INSERT OR REPLACE INTO users (username, role, password_json, created_at) VALUES (?, ?, ?, ?);",
                    (uname, info.get("role", "viewer"), json.dumps(info.get("password", {})), float(info.get("created_at", 0)))
                )


def has_users() -> bool:
    """检查是否存在任何用户。"""
    conn = get_auth_db()
    with _lock:
        try:
            cur = conn.execute("SELECT COUNT(*) FROM users;")
            row = cur.fetchone()
            if row is not None:
                return row[0] > 0
        except Exception:  # nosec B110
            pass
    users = load_users()
    return bool(users)


def ensure_initial_admin() -> tuple[bool, str, str]:
    """系统启动时确保存在至少一个管理员账号。

    如果用户库为空，自动创建用户名为 admin 的初始账号并生成强随机密码。
    返回 (created, username, password)。
    若已存在用户，返回 (False, "", "")。
    """
    if has_users():
        return False, "", ""

    # 生成 12 位可读性优良的强随机密码（排除易混淆字符 0, O, 1, I, l）
    alphabet = "23456789abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ"
    init_pw = "".join(secrets.choice(alphabet) for _ in range(12))

    ok, _ = add_user("admin", init_pw, "admin")
    if ok:
        return True, "admin", init_pw
    return False, "", ""


_user_mutation_lock = threading.Lock()


def add_user(username: str, password: str, role: str) -> tuple[bool, str]:
    """新增用户。返回 (成功, 说明)。"""
    username = (username or "").strip()
    if not username or not username.replace("_", "").replace("-", "").isalnum():
        return False, "用户名只能包含字母、数字、下划线和连字符"
    if role not in ROLES:
        return False, f"角色必须是 {' / '.join(ROLES)}"
    if len(password or "") < MIN_PASSWORD_LEN:
        return False, f"密码至少 {MIN_PASSWORD_LEN} 位"
    pwd_hash = hash_password(password)
    with _user_mutation_lock:
        users = load_users()
        if username in users:
            return False, f"用户已存在: {username}"
        users[username] = {
            "role": role,
            "password": pwd_hash,
            "created_at": int(time.time()),
        }
        save_users(users)
    return True, f"已创建 {role} 用户: {username}"


def set_password(username: str, password: str) -> tuple[bool, str]:
    """重置/修改密码，并销毁该用户所有活跃会话与刷新令牌（强制全端下线）。"""
    if len(password or "") < MIN_PASSWORD_LEN:
        return False, f"密码至少 {MIN_PASSWORD_LEN} 位"
    pwd_hash = hash_password(password)
    with _user_mutation_lock:
        users = load_users()
        if username not in users:
            return False, f"用户不存在: {username}"
        users[username]["password"] = pwd_hash
        save_users(users)
    destroy_user_sessions(username)
    destroy_user_refresh_tokens(username)
    return True, f"已重置密码: {username}"


def change_password(username: str, old_password: str, new_password: str) -> tuple[bool, str]:
    """用户自主修改密码：校验原密码、强度校验并更新，并销毁历史会话。

    返回 (成功, 说明)。
    """
    if not username:
        return False, "用户名不能为空"
    if len(new_password or "") < MIN_PASSWORD_LEN:
        return False, f"新密码至少 {MIN_PASSWORD_LEN} 位"
    if old_password == new_password:
        return False, "新密码不能与当前原密码相同"
    new_hash = hash_password(new_password)
    with _user_mutation_lock:
        users = load_users()
        record = users.get(username)
        if not record:
            return False, f"用户不存在: {username}"
        if not verify_password(old_password or "", record.get("password") or {}):
            return False, "当前原密码不正确"
        record["password"] = new_hash
        save_users(users)
    destroy_user_sessions(username)
    destroy_user_refresh_tokens(username)
    return True, "密码修改成功"


def delete_user(username: str) -> tuple[bool, str]:
    """删除用户，并销毁其所有活跃会话与刷新令牌。"""
    with _user_mutation_lock:
        users = load_users()
        if username not in users:
            return False, f"用户不存在: {username}"
        if users[username].get("role") == "admin" and \
                sum(1 for u in users.values() if u.get("role") == "admin") <= 1:
            return False, "不能删除最后一个 admin 用户（否则无人能进管理端）"
        del users[username]
        save_users(users)
    destroy_user_sessions(username)
    destroy_user_refresh_tokens(username)
    conn = get_auth_db()
    with _lock:
        try:
            with conn:
                conn.execute("DELETE FROM user_message_interactions WHERE username = ?;", (username,))
                conn.execute("DELETE FROM user_letter_favorites WHERE username = ?;", (username,))
                conn.execute("DELETE FROM user_permission_grants WHERE username = ?;", (username,))
                conn.execute("DELETE FROM translation_quota_ledger WHERE username = ?;", (username,))
        except sqlite3.Error:
            pass
    return True, f"已删除用户: {username}"


def set_role(username: str, role: str) -> tuple[bool, str]:
    """修改用户角色，并同步更新该用户所有活跃会话与刷新令牌的角色权限。"""
    if role not in ROLES:
        return False, f"角色必须是 {' / '.join(ROLES)}"
    with _user_mutation_lock:
        users = load_users()
        if username not in users:
            return False, f"用户不存在: {username}"
        if users[username].get("role") == "admin" and role != "admin" and \
                sum(1 for u in users.values() if u.get("role") == "admin") <= 1:
            return False, "不能降级最后一个 admin 用户"
        users[username]["role"] = role
        save_users(users)
    with _lock:
        _load_sessions_from_db()
        for s in _sessions.values():
            if s.get("username") == username:
                s["role"] = role
        conn = get_auth_db()
        try:
            with conn:
                conn.execute("UPDATE sessions SET role = ? WHERE username = ?;", (role, username))
                conn.execute("UPDATE refresh_tokens SET role = ? WHERE username = ?;", (role, username))
        except Exception:  # nosec B110
            pass
    return True, f"{username} 角色已改为 {role}"


# ================================================================
# 登录限流
# ================================================================

def is_locked_out(ip: str) -> float:
    """返回剩余锁定秒数，0 表示未锁定。"""
    now = time.time()
    try:
        from src.security.store import get_store

        return get_store().is_locked_out(ip, now=now)
    except (sqlite3.Error, OSError):
        with _lock:
            until = _locked_until.get(ip, 0)
        return max(0.0, until - now)


def record_failure(ip: str) -> None:
    now = time.time()
    try:
        from src.security.store import get_store

        get_store().record_failure(
            ip,
            max_failures=MAX_FAILURES,
            lock_window=LOCK_WINDOW,
            lock_seconds=LOCK_SECONDS,
            now=now,
        )
        return
    except (sqlite3.Error, OSError):
        pass
    with _lock:
        hits = [t for t in _failures.get(ip, []) if now - t < LOCK_WINDOW]
        hits.append(now)
        _failures[ip] = hits
        if len(hits) >= MAX_FAILURES:
            _locked_until[ip] = now + LOCK_SECONDS
            _failures[ip] = []


def clear_failures(ip: str) -> None:
    with _lock:
        _failures.pop(ip, None)
        _locked_until.pop(ip, None)
    try:
        from src.security.store import get_store

        get_store().clear_failures(ip)
    except (sqlite3.Error, OSError):
        pass


# ================================================================
# 会话管理（内存高速缓存 + data/auth.db 持久化）
# ================================================================

_SESSION_RENEW_PERSIST_INTERVAL = 60.0


def _load_sessions_from_db() -> None:
    """系统启动或首次使用时从 data/auth.db 加载未过期的活跃会话到内存中。"""
    global _sessions_loaded_from_db
    if _sessions_loaded_from_db:
        return
    conn = get_auth_db()
    now = time.time()
    try:
        with conn:
            # 清理数据库中已过期的失效会话
            conn.execute("DELETE FROM sessions WHERE expires_at <= ?;", (now,))
            cur = conn.execute("SELECT token, username, role, expires_at FROM sessions WHERE expires_at > ?;", (now,))
            for row in cur.fetchall():
                exp = float(row[3])
                _sessions[row[0]] = {
                    "username": row[1],
                    "role": row[2],
                    "expires_at": exp,
                    "last_persisted_exp": exp,
                }
    except sqlite3.Error:
        pass
    _sessions_loaded_from_db = True


def authenticate(username: str, password: str) -> dict | None:
    """校验用户名密码，成功返回 {username, role}。"""
    users = load_users()
    record = users.get(username or "")
    if record is None:
        # 用户不存在也做一次哈希，避免通过响应时间区分用户是否存在
        hash_password(password or "x")
        return None
    if not verify_password(password or "", record.get("password") or {}):
        return None
    return {"username": username, "role": record.get("role", "viewer")}


def create_session(username: str, role: str, ttl_seconds: int) -> str:
    """创建并持久化会话。"""
    token = secrets.token_urlsafe(32)
    now = time.time()
    expires_at = now + ttl_seconds
    with _lock:
        _load_sessions_from_db()
        conn = get_auth_db()
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO sessions (token, username, role, expires_at, created_at) VALUES (?, ?, ?, ?, ?);",
                (token, username, role, expires_at, now),
            )
        _sessions[token] = {
            "username": username,
            "role": role,
            "expires_at": expires_at,
            "last_persisted_exp": expires_at,
        }
    return token


def issue_login_tokens(username: str, role: str, access_ttl_seconds: int,
                       refresh_ttl_days: int) -> tuple[str, str]:
    """Persist the access/refresh pair atomically before returning either token."""
    access = secrets.token_urlsafe(32)
    refresh = secrets.token_urlsafe(48)
    now = time.time()
    access_expiry = now + access_ttl_seconds
    refresh_expiry = now + max(1, int(refresh_ttl_days)) * 86400
    with _lock:
        _load_sessions_from_db()
        conn = get_auth_db()
        with conn:
            conn.execute(
                "INSERT INTO sessions (token, username, role, expires_at, created_at) VALUES (?, ?, ?, ?, ?);",
                (access, username, role, access_expiry, now),
            )
            conn.execute(
                "INSERT INTO refresh_tokens (token, username, role, expires_at, created_at, last_used_at) "
                "VALUES (?, ?, ?, ?, ?, ?);",
                (refresh, username, role, refresh_expiry, now, now),
            )
        _sessions[access] = {"username": username, "role": role,
                             "expires_at": access_expiry,
                             "last_persisted_exp": access_expiry}
    return access, refresh


def get_session(token: str, ttl_seconds: int = 0) -> dict | None:
    """取会话（顺带清理过期项）。ttl_seconds > 0 时滑动续期。"""
    if not token:
        return None
    now = time.time()
    with _lock:
        _load_sessions_from_db()
        for t in [t for t, s in _sessions.items() if s["expires_at"] <= now]:
            _sessions.pop(t, None)
        sess = _sessions.get(token)
        if sess is None:
            # 内存未命中，尝试从 auth.db 读取
            conn = get_auth_db()
            try:
                cur = conn.execute(
                    "SELECT username, role, expires_at FROM sessions WHERE token = ? AND expires_at > ?;",
                    (token, now),
                )
                row = cur.fetchone()
                if row:
                    exp = float(row[2])
                    sess = {
                        "username": row[0],
                        "role": row[1],
                        "expires_at": exp,
                        "last_persisted_exp": exp,
                    }
                    _sessions[token] = sess
            except sqlite3.Error:
                pass
        if sess is None:
            return None
        if ttl_seconds > 0:
            new_exp = now + ttl_seconds
            sess["expires_at"] = new_exp
            last_persisted = float(sess.get("last_persisted_exp", 0.0))
            persist_interval = min(_SESSION_RENEW_PERSIST_INTERVAL, max(1.0, float(ttl_seconds) / 4.0))
            if new_exp - last_persisted >= persist_interval:
                conn = get_auth_db()
                try:
                    with conn:
                        conn.execute("UPDATE sessions SET expires_at = ? WHERE token = ?;", (new_exp, token))
                    sess["last_persisted_exp"] = new_exp
                except sqlite3.Error:
                    pass
        return {
            "username": sess["username"],
            "role": sess["role"],
            "expires_at": sess["expires_at"],
        }


def destroy_session(token: str) -> None:
    """注销并持久化删除单条会话。"""
    if not token:
        return
    with _lock:
        _load_sessions_from_db()
        _sessions.pop(token, None)
        conn = get_auth_db()
        try:
            with conn:
                conn.execute("DELETE FROM sessions WHERE token = ?;", (token,))
        except sqlite3.Error:
            pass


def destroy_user_sessions(username: str) -> None:
    """销毁指定用户的所有活跃会话（改密/删号/强制下线时触发）。"""
    with _lock:
        _load_sessions_from_db()
        for token in [t for t, s in _sessions.items() if s.get("username") == username]:
            _sessions.pop(token, None)
        conn = get_auth_db()
        try:
            with conn:
                conn.execute("DELETE FROM sessions WHERE username = ?;", (username,))
        except sqlite3.Error:
            pass


def session_count() -> int:
    """返回当前活跃会话数量。"""
    with _lock:
        _load_sessions_from_db()
        now = time.time()
        for t in [t for t, s in _sessions.items() if s["expires_at"] <= now]:
            _sessions.pop(t, None)
        return len(_sessions)


# ================================================================
# 长效刷新令牌管理 (Refresh Token & Silent Rotation)
# ================================================================

def create_refresh_token(username: str, role: str, ttl_days: int = 30) -> str:
    """创建并持久化长效刷新令牌 (Refresh Token)。"""
    token = secrets.token_urlsafe(48)
    now = time.time()
    expires_at = now + (max(1, int(ttl_days)) * 86400)
    conn = get_auth_db()
    with _lock:
        with conn:
            # 清理已过期的历史刷新令牌
            conn.execute("DELETE FROM refresh_tokens WHERE expires_at <= ?;", (now,))
            conn.execute(
                "INSERT INTO refresh_tokens (token, username, role, expires_at, created_at, last_used_at) VALUES (?, ?, ?, ?, ?, ?);",
                (token, username, role, expires_at, now, now),
            )
    return token


def refresh_token_ttl_days(token: str, configured_days: int = 30) -> int:
    """Preserve a short-lived login's refresh lifetime during rotation."""
    conn = get_auth_db()
    with _lock:
        row = conn.execute(
            "SELECT created_at, expires_at FROM refresh_tokens WHERE token = ?;",
            (token,),
        ).fetchone()
    if row and float(row[1]) - float(row[0]) <= 86400 + 60:
        return 1
    return max(1, int(configured_days))


def verify_and_rotate_refresh_token(
    old_token: str,
    access_ttl_seconds: int = 7200,
    refresh_ttl_days: int = 30,
) -> tuple[dict | None, str, str]:
    """校验并轮换刷新令牌 (Refresh Token Rotation - RTR)。

    返回 (user_dict, new_access_token, new_refresh_token)。
    若无效或已过期，返回 (None, "", "")。
    """
    if not old_token:
        return None, "", ""
    now = time.time()
    conn = get_auth_db()
    with _lock:
        try:
            cur = conn.execute(
                "SELECT username, role, expires_at, created_at FROM refresh_tokens WHERE token = ? AND expires_at > ?;",
                (old_token, now),
            )
            row = cur.fetchone()
            if not row:
                return None, "", ""
            username, role, _ = row[0], row[1], float(row[2])

            # 确认用户在用户库中仍存在
            users = load_users()
            if username not in users:
                with conn:
                    conn.execute("DELETE FROM refresh_tokens WHERE username = ?;", (username,))
                return None, "", ""

            # 保证角色权限是最新的
            role = users[username].get("role", role)

            # 物理销毁旧 Refresh Token，并原子化插入新的 Refresh Token 和会话。
            new_refresh_token = secrets.token_urlsafe(48)
            new_access_token = secrets.token_urlsafe(32)
            # A login without "remember me" must not silently become a 30-day
            # login on its first refresh. The original token lifetime records
            # that choice without adding a new persistent schema field.
            original_days = 1 if float(row[2]) - float(row[3]) <= 86400 + 60 else max(1, int(refresh_ttl_days))
            new_refresh_expires_at = now + original_days * 86400
            new_access_expires_at = now + access_ttl_seconds
            with conn:
                conn.execute("DELETE FROM refresh_tokens WHERE token = ?;", (old_token,))
                conn.execute(
                    "INSERT INTO refresh_tokens (token, username, role, expires_at, created_at, last_used_at) VALUES (?, ?, ?, ?, ?, ?);",
                    (new_refresh_token, username, role, new_refresh_expires_at, now, now),
                )
                conn.execute(
                    "INSERT INTO sessions (token, username, role, expires_at, created_at) VALUES (?, ?, ?, ?, ?);",
                    (new_access_token, username, role, new_access_expires_at, now),
                )
            _sessions[new_access_token] = {
                "username": username, "role": role,
                "expires_at": new_access_expires_at,
                "last_persisted_exp": new_access_expires_at,
            }
        except sqlite3.Error as e:
            log_all(f"⚠️ 轮换 refresh_token 数据库异常: {type(e).__name__}", is_error=True)
            raise

    return {"username": username, "role": role}, new_access_token, new_refresh_token


def destroy_refresh_token(token: str) -> None:
    """销毁单条长效刷新令牌。"""
    if not token:
        return
    conn = get_auth_db()
    with _lock:
        try:
            with conn:
                conn.execute("DELETE FROM refresh_tokens WHERE token = ?;", (token,))
        except sqlite3.Error:
            pass


def destroy_user_refresh_tokens(username: str) -> None:
    """销毁指定用户的所有长效刷新令牌。"""
    if not username:
        return
    conn = get_auth_db()
    with _lock:
        try:
            with conn:
                conn.execute("DELETE FROM refresh_tokens WHERE username = ?;", (username,))
        except sqlite3.Error:
            pass


def refresh_token_count() -> int:
    """返回当前有效的刷新令牌数量。"""
    conn = get_auth_db()
    now = time.time()
    with _lock:
        try:
            cur = conn.execute("SELECT COUNT(*) FROM refresh_tokens WHERE expires_at > ?;", (now,))
            row = cur.fetchone()
            return int(row[0]) if row else 0
        except Exception:
            return 0


# ================================================================
# 消息互动管理（收藏 Favorite ⭐ / 点赞 Like ❤️）
# ================================================================

def set_user_message_interaction(
    username: str,
    message_id: str,
    member_dir: str = "",
    member_name: str = "",
    action: str = "favorite",
    value: bool = True,
) -> dict:
    """设置或取消当前用户的消息收藏 (favorite) 或点赞 (like)。"""
    if not username or not message_id:
        return {"ok": False, "error": "缺少 username 或 message_id"}
    action = str(action or "").lower().strip()
    if action not in {"favorite", "like"}:
        return {"ok": False, "error": f"无效的交互类型: {action!r}"}

    val_int = 1 if bool(value) else 0
    now = time.time()
    conn = get_auth_db()
    m_dir = member_dir or ""
    m_name = member_name or ""
    with _lock:
        try:
            cur = conn.cursor()
            if m_dir:
                cur.execute(
                    "SELECT is_favorite, is_liked, member_dir, member_name FROM user_message_interactions WHERE username = ? AND member_dir = ? AND message_id = ?;",
                    (username, m_dir, str(message_id)),
                )
            else:
                cur.execute(
                    "SELECT is_favorite, is_liked, member_dir, member_name FROM user_message_interactions WHERE username = ? AND message_id = ?;",
                    (username, str(message_id)),
                )
            row = cur.fetchone()
            if row:
                fav = row[0]
                like = row[1]
                target_mdir = m_dir or row[2] or ""
                target_mname = m_name or row[3] or ""
                if action == "favorite":
                    fav = val_int
                else:
                    like = val_int
                with conn:
                    conn.execute(
                        """
                        UPDATE user_message_interactions
                        SET is_favorite = ?, is_liked = ?, member_dir = ?, member_name = ?, updated_at = ?
                        WHERE username = ? AND member_dir = ? AND message_id = ?;
                        """,
                        (fav, like, target_mdir, target_mname, now, username, row[2] or "", str(message_id)),
                    )
            else:
                fav = val_int if action == "favorite" else 0
                like = val_int if action == "like" else 0
                with conn:
                    conn.execute(
                        """
                        INSERT INTO user_message_interactions
                        (username, member_dir, message_id, member_name, is_favorite, is_liked, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (username, m_dir, str(message_id), m_name, fav, like, now, now),
                    )
            return {
                "ok": True,
                "message_id": str(message_id),
                "is_favorite": bool(fav),
                "is_liked": bool(like),
                "updated_at": now,
            }
        except Exception as e:
            log_all(f"⚠️ 更新消息交互状态失败 ({username}, {message_id}): {e}", is_error=True)
            return {"ok": False, "error": str(e)}


def get_user_message_interactions(
    username: str,
    message_ids: list[str] | set[str] | tuple[str, ...],
    member_dir: str = "",
) -> dict[str, dict]:
    """批量获取用户对指定消息列表的交互状态字典: {message_id: {'is_favorite': bool, 'is_liked': bool}}。"""
    if not username or not message_ids:
        return {}
    clean_ids = [str(mid) for mid in message_ids if mid]
    if not clean_ids:
        return {}

    conn = get_auth_db()
    result: dict[str, dict] = {}
    with _lock:
        try:
            for start in range(0, len(clean_ids), 400):
                chunk = clean_ids[start:start + 400]
                placeholders = ",".join("?" for _ in chunk)
                cur = conn.cursor()
                if member_dir:
                    cur.execute(
                        f"""
                        SELECT message_id, is_favorite, is_liked
                        FROM user_message_interactions
                        WHERE username = ? AND member_dir = ? AND message_id IN ({placeholders});
                        """,
                        [username, member_dir, *chunk],
                    )
                else:
                    cur.execute(
                        f"""
                        SELECT message_id, is_favorite, is_liked
                        FROM user_message_interactions
                        WHERE username = ? AND message_id IN ({placeholders});
                        """,
                        [username, *chunk],
                    )
                for r in cur.fetchall():
                    result[r[0]] = {
                        "is_favorite": bool(r[1]),
                        "is_liked": bool(r[2]),
                    }
        except Exception as e:
            log_all(f"⚠️ 批量获取消息交互状态失败: {e}", is_error=True)
    return result


def list_user_interacted_messages(
    username: str,
    action: str = "favorite",
    member_dir: str = "",
    page: int = 1,
    per_page: int = 50,
    order: str = "desc",
) -> tuple[list[dict], int]:
    """分页查询用户收藏或点赞的消息记录元数据列表及总数。"""
    if not username:
        return [], 0
    action = str(action or "").lower().strip()
    if action not in {"favorite", "like"}:
        action = "favorite"

    col = "is_favorite" if action == "favorite" else "is_liked"
    order_dir = "ASC" if str(order).lower() == "asc" else "DESC"
    page = max(1, int(page))
    per_page = max(1, min(200, int(per_page)))
    offset = (page - 1) * per_page

    conn = get_auth_db()
    records: list[dict] = []
    total = 0
    with _lock:
        try:
            cur = conn.cursor()
            if member_dir:
                cur.execute(
                    f"SELECT COUNT(*) FROM user_message_interactions WHERE username = ? AND {col} = 1 AND member_dir = ?;",
                    (username, member_dir),
                )
                total = cur.fetchone()[0]
                cur.execute(
                    f"""
                    SELECT message_id, member_dir, member_name, is_favorite, is_liked, updated_at
                    FROM user_message_interactions
                    WHERE username = ? AND {col} = 1 AND member_dir = ?
                    ORDER BY updated_at {order_dir}
                    LIMIT ? OFFSET ?;
                    """,
                    (username, member_dir, per_page, offset),
                )
            else:
                cur.execute(
                    f"SELECT COUNT(*) FROM user_message_interactions WHERE username = ? AND {col} = 1;",
                    (username,),
                )
                total = cur.fetchone()[0]
                cur.execute(
                    f"""
                    SELECT message_id, member_dir, member_name, is_favorite, is_liked, updated_at
                    FROM user_message_interactions
                    WHERE username = ? AND {col} = 1
                    ORDER BY updated_at {order_dir}
                    LIMIT ? OFFSET ?;
                    """,
                    (username, per_page, offset),
                )
            for r in cur.fetchall():
                records.append({
                    "message_id": r[0],
                    "member_dir": r[1],
                    "member_name": r[2],
                    "is_favorite": bool(r[3]),
                    "is_liked": bool(r[4]),
                    "interacted_at": float(r[5]),
                })
        except Exception as e:
            log_all(f"⚠️ 列出用户消息交互记录失败: {e}", is_error=True)
    return records, total


def get_user_favorite_message_ids(
    username: str,
    member_dir: str = "",
) -> set[str]:
    """获取指定用户收藏的所有消息 ID 集合。若指定 member_dir 则仅返回该成员下的收藏消息 ID。"""
    if not username:
        return set()
    conn = get_auth_db()
    with _lock:
        try:
            cur = conn.cursor()
            if member_dir:
                cur.execute(
                    "SELECT message_id FROM user_message_interactions WHERE username = ? AND member_dir = ? AND is_favorite = 1;",
                    (username, member_dir),
                )
            else:
                cur.execute(
                    "SELECT message_id FROM user_message_interactions WHERE username = ? AND is_favorite = 1;",
                    (username,),
                )
            return {str(r[0]) for r in cur.fetchall()}
        except Exception as e:
            log_all(f"⚠️ 获取用户收藏消息 ID 集合失败 ({username}): {e}", is_error=True)
            return set()


def set_user_letter_favorite(
    username: str,
    member_dir: str,
    letter_id: str | int,
    value: bool = True,
) -> dict:
    """设置或取消当前用户对指定成员信件的收藏。"""
    clean_id = str(letter_id or "").strip()
    if not username or not member_dir or not clean_id:
        return {"ok": False, "error": "缺少 username、member_dir 或 letter_id"}

    now = time.time()
    conn = get_auth_db()
    with _lock:
        try:
            with conn:
                if value:
                    conn.execute(
                        """
                        INSERT INTO user_letter_favorites
                        (username, member_dir, letter_id, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(username, member_dir, letter_id)
                        DO UPDATE SET updated_at = excluded.updated_at;
                        """,
                        (username, member_dir, clean_id, now, now),
                    )
                else:
                    conn.execute(
                        "DELETE FROM user_letter_favorites WHERE username = ? AND member_dir = ? AND letter_id = ?;",
                        (username, member_dir, clean_id),
                    )
            return {"ok": True, "letter_id": clean_id, "is_favorite": bool(value)}
        except sqlite3.Error as exc:
            log_all(f"⚠️ 更新用户信件收藏失败 ({username}, {member_dir}/{clean_id}): {exc}", is_error=True)
            return {"ok": False, "error": str(exc)}


def get_user_favorite_letter_ids(username: str, member_dir: str) -> set[str]:
    """获取指定用户在指定成员下收藏的信件 ID。"""
    if not username or not member_dir:
        return set()
    conn = get_auth_db()
    with _lock:
        try:
            rows = conn.execute(
                "SELECT letter_id FROM user_letter_favorites WHERE username = ? AND member_dir = ?;",
                (username, member_dir),
            ).fetchall()
            return {str(row[0]) for row in rows}
        except sqlite3.Error as exc:
            log_all(f"⚠️ 读取用户信件收藏失败 ({username}, {member_dir}): {exc}", is_error=True)
            return set()


# ================================================================
# 独立功能权限授权与配额管理 (Capability-Based Access Control)
# ================================================================

def has_permission(user_or_username: str | dict | None, permission: str, resource: str | None = None) -> bool:
    """统一能力判定。匿名返回 False；admin 拥有全部注册能力；普通用户检查 grants 表与有效期。"""
    if not user_or_username or not permission:
        return False
    if permission not in REGISTERED_PERMISSIONS:
        return False

    if isinstance(user_or_username, dict):
        username = user_or_username.get("username", "")
        role = user_or_username.get("role", "")
    else:
        username = str(user_or_username)
        u = load_users().get(username)
        if not u:
            return False
        role = u.get("role", "viewer")

    if role == "admin":
        return True

    now = time.time()
    conn = get_auth_db()
    with _lock:
        row = conn.execute(
            "SELECT expires_at FROM user_permission_grants WHERE username = ? AND permission = ?;",
            (username, permission),
        ).fetchone()
        if not row:
            return False
        expires_at = row[0]
        if expires_at is not None and now > float(expires_at):
            return False
        return True


def get_user_capabilities(user_or_username: str | dict | None) -> list[str]:
    """返回当前用户所有生效的能力列表。"""
    if not user_or_username:
        return []
    if isinstance(user_or_username, dict):
        username = user_or_username.get("username", "")
        role = user_or_username.get("role", "")
    else:
        username = str(user_or_username)
        u = load_users().get(username, {})
        role = u.get("role", "viewer")

    if role == "admin":
        return sorted(list(REGISTERED_PERMISSIONS))

    now = time.time()
    conn = get_auth_db()
    with _lock:
        rows = conn.execute(
            "SELECT permission, expires_at FROM user_permission_grants WHERE username = ?;",
            (username,),
        ).fetchall()
        caps = []
        for perm, exp in rows:
            if perm in REGISTERED_PERMISSIONS:
                if exp is None or now <= float(exp):
                    caps.append(perm)
        return sorted(caps)


def get_user_permission_grants(username: str) -> list[dict]:
    """查询指定用户的所有授权配置详情（供管理员界面展示）。"""
    conn = get_auth_db()
    now = time.time()
    with _lock:
        rows = conn.execute(
            """SELECT permission, granted_by, granted_at, expires_at, daily_limit, concurrency_limit, revision
               FROM user_permission_grants WHERE username = ?;""",
            (username,),
        ).fetchall()
        result = []
        for perm, by, at, exp, d_limit, c_limit, rev in rows:
            is_expired = exp is not None and now > float(exp)
            meta = CAPABILITY_METADATA.get(perm, {})
            result.append({
                "permission": perm,
                "name": meta.get("name", perm),
                "description": meta.get("description", ""),
                "granted_by": by,
                "granted_at": at,
                "expires_at": exp,
                "daily_limit": d_limit,
                "concurrency_limit": c_limit,
                "revision": rev,
                "is_expired": is_expired,
                "is_active": not is_expired and perm in REGISTERED_PERMISSIONS,
            })
        return result


def set_user_permission(
    username: str,
    permission: str,
    granted_by: str,
    *,
    enabled: bool,
    daily_limit: int = 10,
    expires_at: float | None = None,
    expected_revision: int | None = None,
) -> tuple[bool, str]:
    """设置或撤销用户的特定权限（带 revision 乐观锁冲突保护）。"""
    if permission not in REGISTERED_PERMISSIONS:
        return False, f"不支持的权限: {permission}"
    users = load_users()
    if username not in users:
        return False, f"用户不存在: {username}"

    if daily_limit < 1 or daily_limit > 1000:
        return False, "每日配额上限必须在 1 到 1000 之间"

    if expires_at is not None:
        try:
            expires_at = float(expires_at)
            if expires_at <= time.time():
                return False, "到期时间必须大于当前时间"
        except (TypeError, ValueError):
            return False, "到期时间格式无效"

    conn = get_auth_db()
    now = time.time()
    with _lock:
        cur_row = conn.execute(
            "SELECT revision FROM user_permission_grants WHERE username = ? AND permission = ?;",
            (username, permission),
        ).fetchone()
        cur_rev = cur_row[0] if cur_row else 0

        if expected_revision is not None and expected_revision != cur_rev:
            return False, "权限已被他人修改，请刷新后重试"

        with conn:
            if enabled:
                new_rev = cur_rev + 1
                conn.execute(
                    """INSERT INTO user_permission_grants
                       (username, permission, granted_by, granted_at, expires_at, daily_limit, concurrency_limit, revision)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(username, permission) DO UPDATE SET
                           granted_by = excluded.granted_by,
                           granted_at = excluded.granted_at,
                           expires_at = excluded.expires_at,
                           daily_limit = excluded.daily_limit,
                           concurrency_limit = excluded.concurrency_limit,
                           revision = excluded.revision;""",
                    (username, permission, granted_by, now, expires_at, daily_limit, 1, new_rev),
                )
                msg = f"已授予用户 [{username}] 权限: {permission}"
            else:
                conn.execute(
                    "DELETE FROM user_permission_grants WHERE username = ? AND permission = ?;",
                    (username, permission),
                )
                msg = f"已撤销用户 [{username}] 权限: {permission}"

    return True, msg


def get_quota_date_key(tz_offset_hours: int = 9) -> str:
    """返回基于站点基准时区（默认 JST UTC+9）的日期键 YYYY-MM-DD。"""
    utc_epoch = time.time()
    jst_time = time.gmtime(utc_epoch + tz_offset_hours * 3600)
    return time.strftime("%Y-%m-%d", jst_time)


def get_quota_reset_iso(tz_offset_hours: int = 9) -> str:
    """计算下一个站点时区午夜（00:00 JST）的 ISO 格式字符串。"""
    utc_epoch = time.time()
    jst_secs_in_day = int(utc_epoch + tz_offset_hours * 3600) % 86400
    secs_until_midnight = 86400 - jst_secs_in_day
    next_midnight_epoch = utc_epoch + secs_until_midnight
    next_jst = time.gmtime(next_midnight_epoch + tz_offset_hours * 3600)
    return time.strftime("%Y-%m-%dT00:00:00+09:00", next_jst)


def get_translation_quota(user_or_username: str | dict | None) -> dict:
    """获取用户今日翻译配额状态。"""
    if not user_or_username:
        return {"unlimited": False, "limit": 0, "used": 0, "remaining": 0, "reset_at": "", "has_permission": False}

    if isinstance(user_or_username, dict):
        username = user_or_username.get("username", "")
        role = user_or_username.get("role", "")
    else:
        username = str(user_or_username)
        u = load_users().get(username, {})
        role = u.get("role", "viewer")

    date_key = get_quota_date_key()
    reset_at = get_quota_reset_iso()

    if role == "admin":
        return {
            "unlimited": True,
            "daily_limit": None,
            "limit": None,
            "used": 0,
            "remaining": None,
            "reset_at": reset_at,
            "reset_at_display": f"{reset_at} (日本时间 00:00 / 北京时间 23:00)",
            "date_key": date_key,
            "has_permission": True,
        }

    has_perm = has_permission(username, PERM_BLOG_TRANSLATE)
    conn = get_auth_db()
    with _lock:
        grant_row = conn.execute(
            "SELECT daily_limit FROM user_permission_grants WHERE username = ? AND permission = ?;",
            (username, PERM_BLOG_TRANSLATE),
        ).fetchone()
        daily_limit = grant_row[0] if grant_row else 10

        used_row = conn.execute(
            "SELECT used_count FROM translation_quota_ledger WHERE username = ? AND date_key = ?;",
            (username, date_key),
        ).fetchone()
        used = used_row[0] if used_row else 0

    remaining = max(0, daily_limit - used)
    return {
        "unlimited": False,
        "daily_limit": daily_limit,
        "limit": daily_limit,
        "used": used,
        "remaining": remaining,
        "reset_at": reset_at,
        "reset_at_display": f"{reset_at} (日本时间 00:00 / 北京时间 23:00)",
        "date_key": date_key,
        "has_permission": has_perm,
    }


def reserve_translation_quota(user_or_username: str | dict, count: int = 1) -> tuple[bool, str, dict]:
    """原子预留翻译配额。超额或无权返回 False 与提示；成功扣额后返回 True 与最新配额信息。"""
    if isinstance(user_or_username, dict):
        username = user_or_username.get("username", "")
        role = user_or_username.get("role", "")
    else:
        username = str(user_or_username)
        u = load_users().get(username, {})
        role = u.get("role", "viewer")

    if role == "admin":
        return True, "", get_translation_quota(user_or_username)

    if not has_permission(username, PERM_BLOG_TRANSLATE):
        return False, "需要博客翻译权限", get_translation_quota(user_or_username)

    count = max(1, int(count))
    date_key = get_quota_date_key()
    now = time.time()
    conn = get_auth_db()
    with _lock:
        grant_row = conn.execute(
            "SELECT daily_limit FROM user_permission_grants WHERE username = ? AND permission = ?;",
            (username, PERM_BLOG_TRANSLATE),
        ).fetchone()
        daily_limit = grant_row[0] if grant_row else 10

        used_row = conn.execute(
            "SELECT used_count FROM translation_quota_ledger WHERE username = ? AND date_key = ?;",
            (username, date_key),
        ).fetchone()
        used = used_row[0] if used_row else 0

        if used + count > daily_limit:
            quota_info = get_translation_quota(user_or_username)
            return False, f"今日翻译配额已用完（已用 {used}/{daily_limit} 次）。配额将于日本时间 00:00（北京时间 23:00）重置。", quota_info

        with conn:
            conn.execute(
                """INSERT INTO translation_quota_ledger (username, date_key, used_count, updated_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(username, date_key) DO UPDATE SET
                       used_count = used_count + ?,
                       updated_at = excluded.updated_at;""",
                (username, date_key, count, now, count),
            )

    updated_quota = get_translation_quota(user_or_username)
    return True, "", updated_quota

