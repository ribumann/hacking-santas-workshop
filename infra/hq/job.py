"""Manual job: create a single immutable-by-creation plan blob."""
import json
import os
import re
import sys

from plan import select, validate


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
    service = BlobServiceClient(f"https://{account}.blob.core.windows.net", credential=credential,
                                retry_total=0, connection_timeout=10, read_timeout=20)
    blob = service.get_blob_client(container="plans", blob=f"{run}.json")
    blob.upload_blob(raw, overwrite=False, timeout=30)
    print("Created plan for run", run)


if __name__ == "__main__":
    from azure.core.exceptions import AzureError

    try:
        main()
    except (AzureError, KeyError, ValueError, RuntimeError, OSError) as exc:
        # Do not log request details, tokens or exception payloads.
        status = getattr(exc, "status_code", None)
        code = str(getattr(exc, "error_code", "") or "")
        safe_code = code if re.fullmatch(r"[A-Za-z0-9_]{1,80}", code) else ""
        print(f"Plan generation failed: {type(exc).__name__} status={status} code={safe_code}", file=sys.stderr)
        sys.exit(1)
