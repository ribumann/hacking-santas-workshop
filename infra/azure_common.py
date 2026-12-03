"""Explicit, signed-in Azure CLI identity checks for the optional demos."""
import base64
import json
import re
import shutil
import subprocess
import urllib.request
import uuid


def canonical_uuid(value):
    parsed = uuid.UUID(value)
    if str(parsed) != value.lower():
        raise ValueError("Expected a canonical UUID")
    return str(parsed)


def az(*args):
    executable = shutil.which("az")
    if not executable:
        raise RuntimeError("Azure CLI is not installed")
    result = subprocess.run(
        [executable, *args, "--output", "json", "--only-show-errors"],
        capture_output=True, text=True, timeout=30, check=False,
    )
    if result.returncode:
        command = " ".join(part for part in args[:3] if re.fullmatch(r"[a-z][a-z0-9-]*", part))
        raise RuntimeError(f"Azure CLI {command} failed (exit {result.returncode}); "
                           "check sign-in and target permissions")
    return json.loads(result.stdout)


def preflight(subscription, tenant, principal):
    subscription, tenant, principal = map(canonical_uuid, (subscription, tenant, principal))
    if az("cloud", "show")["name"] != "AzureCloud":
        raise ValueError("Only Azure public cloud is supported")
    account = az("account", "show")
    if (account["id"].lower() != subscription or account["tenantId"].lower() != tenant
            or account["user"]["type"] != "user"):
        raise ValueError("Selected Azure CLI account, tenant, or user does not match")
    if az("ad", "signed-in-user", "show")["id"].lower() != principal:
        raise ValueError("Signed-in user object ID does not match")
    return subscription, tenant, principal


def token(resource, subscription, tenant, principal):
    result = az("account", "get-access-token", "--resource", resource,
                "--subscription", subscription)
    access_token = result["accessToken"]
    # CLI supplies the token; inspect claims to detect an account switch after preflight.
    payload = access_token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    if claims.get("oid", "").lower() != principal or claims.get("tid", "").lower() != tenant:
        raise ValueError("Access token identity changed after preflight")
    return access_token


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_no_redirect(request, timeout=15):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=timeout)
