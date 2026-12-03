"""Verify an explicitly selected signed-in Azure CLI user without changing Azure."""
import argparse
import sys

from azure_common import preflight


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("subscription", "tenant", "principal"):
        parser.add_argument("--" + arg, required=True)
    args = parser.parse_args()
    preflight(args.subscription, args.tenant, args.principal)
    print("Selected Azure public-cloud subscription, tenant and signed-in user match.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Identity preflight failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
