import ipaddress
import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import jwt
from fastapi import HTTPException, Request

_TRUTHY = {"1", "true", "yes", "on"}
_CF_HEADERS = ("cf-ray", "cf-connecting-ip", "cf-access-jwt-assertion")

_jwk_lock = threading.Lock()
_jwk_clients: Dict[Tuple[str, int], Tuple[jwt.PyJWKClient, float]] = {}


@dataclass(frozen=True)
class AuthContext:
    enabled: bool
    authenticated: bool
    email: Optional[str]
    role: str  # "admin" | "user"
    auth_source: str  # "cloudflare_jwt" | "lan_bypass" | "disabled"
    logout_url: Optional[str]


def _is_truthy(val: Optional[str]) -> bool:
    return (val or "").strip().lower() in _TRUTHY


def _parse_csv(val: Optional[str], lower: bool = True) -> List[str]:
    if not val:
        return []
    items = []
    for raw in val.split(","):
        cleaned = raw.strip()
        if cleaned:
            items.append(cleaned.lower() if lower else cleaned)
    return items


def is_cf_access_enabled() -> bool:
    return _is_truthy(os.environ.get("CF_ACCESS_ENABLED"))


def get_team_domain() -> str:
    raw = (os.environ.get("CF_ACCESS_TEAM_DOMAIN") or "").strip().lower()
    if raw.startswith("https://"):
        raw = raw[len("https://"):]
    elif raw.startswith("http://"):
        raw = raw[len("http://"):]
    return raw.strip("/")


def get_audiences() -> List[str]:
    return _parse_csv(os.environ.get("CF_ACCESS_AUD"), lower=False)


def get_admin_emails() -> List[str]:
    return _parse_csv(os.environ.get("CF_ACCESS_ADMIN_EMAILS"), lower=True)


def get_allowed_emails() -> List[str]:
    return _parse_csv(os.environ.get("CF_ACCESS_ALLOWED_EMAILS"), lower=True)


def is_lan_bypass_enabled() -> bool:
    return _is_truthy(os.environ.get("CF_ACCESS_BYPASS_LAN"))


def get_bypass_cidrs() -> List[str]:
    return _parse_csv(os.environ.get("CF_ACCESS_BYPASS_CIDRS"), lower=False)


def get_public_hosts() -> List[str]:
    hosts = []
    for h in _parse_csv(os.environ.get("CF_ACCESS_PUBLIC_HOSTS"), lower=True):
        h = h.removeprefix("https://").removeprefix("http://").strip("/")
        if ":" in h and not h.startswith("["):
            h = h.split(":", 1)[0]
        if h:
            hosts.append(h)
    return hosts


def get_jwks_cache_seconds() -> int:
    raw = (os.environ.get("CF_ACCESS_JWKS_CACHE_SECONDS") or "").strip()
    try:
        val = int(raw) if raw else 300
        return max(30, min(86400, val))
    except ValueError:
        return 300


def _clear_jwk_client(team_domain: str) -> None:
    with _jwk_lock:
        keys_to_remove = [k for k in _jwk_clients if k[0] == team_domain]
        for k in keys_to_remove:
            _jwk_clients.pop(k, None)


def _get_jwk_client(team_domain: str) -> jwt.PyJWKClient:
    ttl = get_jwks_cache_seconds()
    cache_key = (team_domain, ttl)
    now = time.monotonic()
    with _jwk_lock:
        entry = _jwk_clients.get(cache_key)
        if entry is not None:
            client, created_at = entry
            if (now - created_at) < ttl:
                return client
        jwks_url = f"https://{team_domain}/cdn-cgi/access/certs"
        client = jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=ttl)
        _jwk_clients[cache_key] = (client, now)
        return client


def verify_cf_access_token(token: str) -> Dict[str, Any]:
    team_domain = get_team_domain()
    aud_list = get_audiences()
    if not team_domain or not aud_list:
        raise HTTPException(
            status_code=500,
            detail="Cloudflare Access is enabled but CF_ACCESS_TEAM_DOMAIN or CF_ACCESS_AUD is not configured.",
        )

    issuer = f"https://{team_domain}"
    try:
        client = _get_jwk_client(team_domain)
        try:
            signing_key = client.get_signing_key_from_jwt(token)
        except jwt.PyJWKClientError:
            # Retry once after clearing cache to support Cloudflare signing key rotation
            _clear_jwk_client(team_domain)
            client = _get_jwk_client(team_domain)
            signing_key = client.get_signing_key_from_jwt(token)

        audience_arg: Any = aud_list[0] if len(aud_list) == 1 else aud_list
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=audience_arg,
            issuer=issuer,
            options={"require": ["exp", "aud", "iss"]},
        )
        return claims
    except HTTPException:
        raise
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=401,
            detail=f"Invalid or expired Cloudflare Access token: {exc}",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=401,
            detail="Unable to verify Cloudflare Access token.",
        ) from exc


def _extract_host_without_port(host_header: str) -> str:
    raw = (host_header or "").strip().lower()
    if not raw:
        return ""
    if raw.startswith("["):
        # IPv6 literal, e.g. [::1]:8088
        end = raw.find("]")
        return raw[: end + 1] if end != -1 else raw
    if ":" in raw:
        return raw.split(":", 1)[0]
    return raw


def is_lan_bypass_allowed(request: Request) -> bool:
    """Fail-closed LAN bypass check.

    A request may only bypass Cloudflare Access JWT verification if:
    1. CF_ACCESS_BYPASS_LAN is explicitly enabled.
    2. CF_ACCESS_BYPASS_CIDRS is non-empty.
    3. No Cloudflare proxy headers are present (Cf-Ray, Cf-Connecting-IP, Cf-Access-Jwt-Assertion).
    4. Host header does not match CF_ACCESS_PUBLIC_HOSTS.
    5. Direct client IP is contained in at least one CIDR in CF_ACCESS_BYPASS_CIDRS.
    """
    if not is_lan_bypass_enabled():
        return False

    cidr_strings = get_bypass_cidrs()
    if not cidr_strings:
        return False

    for header_name in _CF_HEADERS:
        if request.headers.get(header_name):
            return False

    public_hosts = get_public_hosts()
    if public_hosts:
        req_host = _extract_host_without_port(request.headers.get("host", ""))
        if req_host in public_hosts:
            return False

    if not request.client or not request.client.host:
        return False

    try:
        client_ip = ipaddress.ip_address(request.client.host)
    except ValueError:
        return False

    for cidr in cidr_strings:
        try:
            network = ipaddress.ip_network(cidr, strict=False)
        except ValueError:
            continue
        if client_ip in network:
            return True

    return False


def authenticate_request(request: Request) -> AuthContext:
    if not is_cf_access_enabled():
        return AuthContext(
            enabled=False,
            authenticated=True,
            email=None,
            role="admin",
            auth_source="disabled",
            logout_url=None,
        )

    if is_lan_bypass_allowed(request):
        return AuthContext(
            enabled=True,
            authenticated=True,
            email="local-lan",
            role="admin",
            auth_source="lan_bypass",
            logout_url=None,
        )

    token = (
        request.headers.get("cf-access-jwt-assertion")
        or request.cookies.get("CF_Authorization")
        or ""
    ).strip()
    if not token:
        raise HTTPException(
            status_code=401,
            detail="Cloudflare Access authentication required.",
        )

    claims = verify_cf_access_token(token)
    email = str(claims.get("email") or claims.get("common_name") or "").strip().lower()

    allowed = get_allowed_emails()
    if allowed and email not in allowed:
        raise HTTPException(
            status_code=403,
            detail="Access denied for this account.",
        )

    admins = get_admin_emails()
    if admins:
        role = "admin" if email in admins else "user"
    else:
        role = "admin"

    return AuthContext(
        enabled=True,
        authenticated=True,
        email=email or None,
        role=role,
        auth_source="cloudflare_jwt",
        logout_url="/cdn-cgi/access/logout",
    )


def get_auth_context(request: Request) -> AuthContext:
    ctx = getattr(request.state, "auth", None)
    if isinstance(ctx, AuthContext):
        return ctx
    return authenticate_request(request)


def require_admin(request: Request) -> AuthContext:
    ctx = get_auth_context(request)
    if ctx.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Admin privileges required.",
        )
    return ctx
