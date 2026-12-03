"""Manual job: create a single immutable-by-creation plan blob."""
import base64
import datetime as dt
import json
import os
import re
import sys

from plan import MAX_BYTES, select, validate


def failure_summary(exc):
    response = getattr(exc, "response", None)
    status = getattr(exc, "status_code", None)
    if not isinstance(status, int):
        status = getattr(response, "status_code", None)
    if not isinstance(status, int):
        status = None
    code = getattr(exc, "error_code", None)
    if not code:
        code = getattr(getattr(exc, "error", None), "code", None)
    if not code and response is not None:
        headers = getattr(response, "headers", None)
        if headers is not None and hasattr(headers, "get"):
            code = headers.get("x-ms-error-code")
    code = getattr(code, "value", code)
    safe_code = code if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_]{1,80}", code) else ""
    return f"{type(exc).__name__} status={status} code={safe_code}"


def main():
    account = os.environ["STORAGE_ACCOUNT"]
    if not re.fullmatch(r"[a-z0-9]{3,24}", account):
        raise ValueError("Invalid storage account")
    run = os.environ["RUN_ID"]
    plan = select(run)
    raw = json.dumps(plan, separators=(",", ":")).encode()
    validate(raw, run)
    # Imported here so the pure catalog can be tested without Azure packages.
    from azure.identity import ManagedIdentityCredential
    from azure.storage.blob import BlobServiceClient

    credential = ManagedIdentityCredential(client_id=os.environ["AZURE_CLIENT_ID"])
    print("Planner stage=identity_token", flush=True)
    credential.get_token("https://storage.azure.com/.default")
    print("Planner stage=blob_upload", flush=True)
    service = BlobServiceClient(f"https://{account}.blob.core.windows.net", credential=credential,
                                retry_total=0, connection_timeout=10, read_timeout=20)
    blob = service.get_blob_client(container="plans", blob=f"{run}.json")
    blob.upload_blob(raw, overwrite=False, timeout=30)
    print("Created plan for run", run)
    print("Planner stage=private_blob_readback", flush=True)
    properties = blob.get_blob_properties(timeout=30)
    if type(properties.size) is not int or not 0 <= properties.size <= MAX_BYTES:
        raise ValueError("Stored plan size is invalid")
    if not isinstance(properties.last_modified, dt.datetime) or properties.last_modified.tzinfo is None:
        raise ValueError("Stored plan is missing its modification time")
    print("Planner stage=private_blob_download", flush=True)
    stored = blob.download_blob(offset=0, length=MAX_BYTES + 1, timeout=30).readall()
    validate(stored, run)
    if stored != raw:
        raise ValueError("Stored plan changed after creation")
    # Only this bounded, synthetic catalog plan may cross the authenticated log relay.
    print("HQ_PLAN_V1", account, properties.last_modified.isoformat(),
          base64.b64encode(stored).decode("ascii"), flush=True)


if __name__ == "__main__":
    from azure.core.exceptions import AzureError

    try:
        main()
    except (AzureError, KeyError, ValueError, RuntimeError, OSError) as exc:
        # Do not log request details, tokens or exception payloads.
        print(f"Plan generation failed: {failure_summary(exc)}", file=sys.stderr)
        sys.exit(1)
