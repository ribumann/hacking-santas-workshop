# Optional North Pole SOC

Facilitator-only, outside the participant hour. This public-cloud example creates
a **new dedicated** Log Analytics workspace, custom table and direct DCR in a
resource group you explicitly select. It does not turn on Sentinel, Defender,
any trial, or a subscription-wide policy. It is not needed for the workshop.
These resources can incur charges; the 1 GB/day workspace cap limits ingestion,
not total cost. Monitor costs and remove the resources promptly.

## Prerequisites and identity

Use Azure CLI, Bicep, Python 3.12 and an explicitly authorized Azure subscription.
The deployment operator needs resource deployment and DCR-scoped role assignment
permissions; querying requires Log Analytics query access to this workspace.
The signed-in **user** must be allowed to read their Entra object ID. Do not use
a service principal, account key, secret, or guessed subscription.

Examples use Bash with GNU coreutils. Replace every placeholder; use new globally unique names.
Confirm the target subscription, tenant and user in your Azure CLI, then select
it explicitly:

```bash
az login
az account list --output table
SUB='<subscription-uuid>'
TENANT='<tenant-uuid>'
PRINCIPAL='<signed-in-user-object-uuid>'
az account set --subscription "$SUB"
az account show --output json
az ad signed-in-user show --query '{id:id,userPrincipalName:userPrincipalName}' -o json
python infra/identity.py --subscription "$SUB" --tenant "$TENANT" --principal "$PRINCIPAL"
```

If preflight, RBAC, provider registration, or any Azure operation fails, stop
and ask the subscription owner; do not work around the denial. The tooling
checks the selected account and token identity, and supports Azure public cloud
only. Re-run preflight before each separate session and before cleanup.

## Deploy and hunt

Choose a **new, empty, dedicated** resource group and location. Do not reuse
an existing group or resource without the owner's explicit authorization. A
resource-group deployment can update resources with matching names.

```bash
RG='<new-resource-group>'
LOCATION='<azure-region>'
WORKSPACE='<new-workspace-name>'
DCR='<new-dcr-name>'
if [ "$(az group exists --name "$RG" --subscription "$SUB")" != "false" ]; then
  echo "Group exists or check failed; stop and choose a new name."; exit 1
fi
az group create --name "$RG" --location "$LOCATION" --subscription "$SUB"
az deployment group what-if --resource-group "$RG" --subscription "$SUB" \
  --template-file infra/soc/main.bicep \
  --parameters workspaceName="$WORKSPACE" dcrName="$DCR" ingestionPrincipalId="$PRINCIPAL"
# Review every change before deployment.
az deployment group create --name santa-soc --resource-group "$RG" --subscription "$SUB" \
  --template-file infra/soc/main.bicep \
  --parameters workspaceName="$WORKSPACE" dcrName="$DCR" ingestionPrincipalId="$PRINCIPAL"
WSID=$(az deployment group show -g "$RG" -n santa-soc --subscription "$SUB" \
  --query properties.outputs.workspaceCustomerId.value -o tsv)
```

The template assigns Microsoft's documented **Monitoring Metrics Publisher**
role to the selected user at the **DCR only**, not the subscription. Role
assignment propagation and table creation can take time. If query access is
missing, ask an authorized administrator to grant the user Log Analytics
Reader at this *workspace*, not at subscription scope. Do not retry around a
403. On a subsequent authorized attempt:

Run GrinchBot against your own local workshop before and after the exercises,
using distinct non-identifying run IDs such as `baseline-1` and `repaired-1`.
Select the actual SQLite database used by that workshop (`WORKSHOP_DB` if set,
otherwise `workshop.sqlite3` in its working directory). Inspect it locally
before consenting to export. The source must exist and is opened read-only.

```bash
DB='<path-to-your-workshop.sqlite3>'
python infra/soc/soc.py --subscription "$SUB" --tenant "$TENANT" \
  --principal "$PRINCIPAL" --resource-group "$RG" --dcr "$DCR" \
  --workspace-id "$WSID" --db "$DB" --run-id baseline-1 --timeout 600
# Save the printed batch UUID as the baseline batch.
python infra/soc/soc.py --subscription "$SUB" --tenant "$TENANT" \
  --principal "$PRINCIPAL" --resource-group "$RG" --dcr "$DCR" \
  --workspace-id "$WSID" --db "$DB" --run-id repaired-1 --timeout 600
# Save the printed batch UUID as the repaired batch.
```

Each export reads at most 100 actual rows for the exact run; zero rows,
over-limit runs or malformed/off-catalog values fail without uploading. It
exports their original timestamp, run ID, synthetic actor, surface, action,
target and result, plus a generated batch ID. It never reads or sends the
`details` column, addresses, letters, gift contents or session tokens. The run
ID is sent unchanged, so **never use a name, email or other identifying value
as a run ID**; use only the workshop's synthetic fixtures and identities.
Review cloud access and retention before exporting. A unique batch ID lets
polling confirm all rows from this upload with real KQL; a timeout is a failure.
First ingestion into a newly created table can take several minutes; if polling
times out, query the existing batch ID later rather than uploading it again.
Individual calls have bounded timeouts. Re-exporting the same run creates a
new batch; choose one baseline and one repaired batch in `infra/soc/hunt.kql`
to avoid double counting and compare actual outcomes. The deliberate rejected
assistant-event gap remains visible in baseline data.

A representative company-managed subscription was validated in North Europe:
the direct DCR ingested five baseline and six repaired synthetic events, and
the repository KQL showed the expected successful versus denied/rejected
outcomes. West Europe was unavailable to that subscription for new resources.
Similar policy coverage is encouraging, but does not guarantee another
participant's region, deployment permissions or query access.

The table and direct DCR schema changed from the earlier synthetic demo. Use a
new dedicated deployment; do not silently update or replace an existing table
or DCR. Ask its owner about migration and retention if it was already deployed.

If Microsoft Sentinel is **already enabled on this same explicitly selected
workspace**, its Logs pane can run the same KQL. Otherwise use Log Analytics;
do not enable Sentinel. Defender is discussion-only; do not enable paid plans
or trials.

## Cleanup

Verify identity and the exact dedicated group again. Deleting a group deletes
**everything in it**; only do this for the new group created above, after
checking its contents and confirming nobody needs them:

```bash
python infra/identity.py --subscription "$SUB" --tenant "$TENANT" --principal "$PRINCIPAL"
az resource list --resource-group "$RG" --subscription "$SUB" -o table
# After explicit human verification of group and contents:
az group delete --name "$RG" --subscription "$SUB" --yes --no-wait
```

Confirm deletion in Azure and check residual charges; asynchronous deletion is
not proof of completion. For a separately authorized shared group, delete only
the specifically created resources and role assignments with owner guidance.

References: [Logs ingestion and DCR role](https://learn.microsoft.com/azure/azure-monitor/logs/logs-ingestion-api-overview),
[Log Analytics query API](https://learn.microsoft.com/azure/azure-monitor/logs/api/overview).
