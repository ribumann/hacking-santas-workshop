# Optional Module 5: North Pole SOC

**Participant hands-on extension after Scenario 3.** Learn to project private
application evidence into a deliberately small cloud schema, distinguish
ingestion from detection, and investigate actual before/after outcomes with
KQL. Module 4 is not required. Complete [Module 0](azure-preflight.md) before the
timed workshop if choosing cloud work; full investigation is self-paced after
the unchanged core. A pre-ingested query can replace the final demo, but
provisioning and ingestion latency are not promised to fit those 10 minutes (`110–120 min`).

## What you deploy and what crosses the boundary

A new dedicated **Log Analytics workspace** stores `SantaWorkshop_CL` for
30 days. A **direct Data Collection Rule (DCR)** defines the accepted columns
and routes its authenticated ingestion stream into that table. There is no
agent on your machine, public target app, Sentinel deployment, Defender alert
or automatic threat detection. The table contains your synthetic application
telemetry; **you** interpret it. A successful upload is not a security alert.

Your local SQLite database remains the source of truth. The uploader opens an
existing file read-only and selects at most 100 actual rows for one exact run.
It exports only timestamp, batch/run IDs, synthetic actor, surface, action,
target and result. It never selects `details`, letters, addresses, gift contents
or session tokens. Azure access/retention policy now applies to those exported
fields. Run IDs are unchanged, so do not put names/emails in them.

The selected user gets Monitoring Metrics Publisher at this DCR only.
That permits ingestion, **not automatically querying**. You also need DCR read
and workspace query access; an authorized owner can grant Log Analytics Reader
at this workspace only if existing access is insufficient. Neither the script
nor similar subscription policy makes you universally authorized.
TLS ingestion/query endpoints are authenticated Azure service endpoints;
company network restrictions can still block them.

## Prerequisites and identity

Use Azure CLI, Bicep, PowerShell 7 and project Python/uv as in
[Module 0](azure-preflight.md#identity-and-permission-checkpoints). From the
repository root retain its `$soc`, `$sub`, `$tenant` and `$principal` values.
You need either your own new deployment or an owner's explicit authorization
to a dedicated workspace/DCR with the operational permissions above. Never
borrow an owner's CLI login. The owner remains responsible for cleanup of
owner-deployed resources.

```powershell
uv run python infra/identity.py --subscription $sub --tenant $tenant --principal $principal
if ($LASTEXITCODE -ne 0) { throw 'Identity changed; stop' }
# Skip these three commands only when connecting to explicitly authorized resources.
.\infra\soc\deploy.ps1 -Action Prepare @soc -Approve
.\infra\soc\deploy.ps1 -Action Preview @soc
.\infra\soc\deploy.ps1 -Action Deploy @soc -Approve
```

Do not run Prepare again if you already deployed in Module 0. The automation
derives unique workspace/DCR names, tags ownership, checks inventory/grants
before changes/deletion, and prints the workspace customer ID. It does not
export anything. Read what-if before approving deployment. A new
OperationalInsights/Insights deployment and DCR role assignment require
authorization; on denial stop and use the local fallback, not wider roles.
See Module 0 for provider/capacity checks, costs and unknown-outcome handling.

## Preserve two real runs

Capture `baseline-1` **before** core edits. Complete the three repairs, restart
the same loopback server, and generate `repaired-1` as in
[missions](missions.md#replay-and-independent-verification). Both are stored
in the same database. Reset restores fixtures, not code/events; never revert fixes
to obtain a missing baseline. If you missed it, finish the repaired-only
investigation and mark baseline comparison incomplete. A future fresh private
checkout can produce a new real baseline; do not fabricate one.

Use your exact app database (`WORKSHOP_DB` if set, otherwise `workshop.sqlite3`
in the server's working directory). Keep that database and run IDs unchanged
during an upload/retry. Do not rerun GrinchBot with either existing run ID.
HQ uses separate UUID run IDs and must not be mixed into these two core runs.

```powershell
$db = (Resolve-Path .\workshop.sqlite3).Path # adjust if WORKSHOP_DB was set
uv run python infra/soc/soc.py --db $db --run-id baseline-1 --preview
uv run python infra/soc/soc.py --db $db --run-id repaired-1 --preview
```

**Checkpoint:** inspect the exact printed field projection locally before
consenting to upload. With the untouched core baseline's 7-step GrinchBot replay,
expect **12 rows**, including cross-owner web reads/writes on `gift-2`, successful
`postbag-poison` (`gift-1`) and `badge-assistant` (`gift-2`) writes, `ack_lost` plus
duplicate `success` sleigh dispatches on `gift-1`, and the rejected unsupported tool.
With the complete standard repairs, expect **12 rows**, where both cross-owner web
actions are `denied` and all five unauthorized/unapproved assistant proposals are
`rejected`. These are expected checkpoints, not fabricated cloud results; your actual
rows are authoritative.
Extra requests under those IDs can change counts. Unknown/off-catalog values,
missing/empty sources and over-limit runs fail without uploading.

## Upload once, wait and query

Fill names/customer ID from your deployment output, or from the owner of the
explicitly authorized resources. A customer ID is the workspace UUID, not its
ARM resource ID. No secrets belong in these variables.

```powershell
$dcr = '<printed-dcr-name>'
$workspace = '<printed-workspace-name>'
$wsid = '<printed-workspace-customer-guid>'
# Authorized-connection route only: use the owner's exact authorized group.
# $soc.ResourceGroupName = '<owner-authorized-soc-group>'
$cloud = @(
  '--subscription', $sub, '--tenant', $tenant, '--principal', $principal,
  '--resource-group', $soc.ResourceGroupName, '--dcr', $dcr,
  '--workspace-id', $wsid, '--db', $db
)
uv run python infra/soc/soc.py @cloud --run-id baseline-1 --timeout 600
# Save the batch UUID printed BEFORE the network write as $baselineBatch.
$baselineBatch = '<actual-baseline-batch-guid>'
uv run python infra/soc/soc.py @cloud --run-id repaired-1 --timeout 600
$repairedBatch = '<actual-repaired-batch-guid>'
```

Each invocation generates one batch UUID, prints it before the write, uploads
once and polls real KQL until exactly the expected row count is visible.
`Uploaded` means accepted by the ingestion API, **not** query-visible.
The first ingestion into a new table can take several minutes. Individual
requests and the polling window are bounded. Timeout, network loss or a query
403 is not success and **not permission to upload again**: the write may have
succeeded. Diagnose authorization/policy/network first; after permission is
resolved, poll that same batch without another upload:

```powershell
uv run python infra/soc/soc.py @cloud --run-id baseline-1 --query-batch $baselineBatch --timeout 600
uv run python infra/soc/soc.py @cloud --run-id repaired-1 --query-batch $repairedBatch --timeout 600
```

Query-only uses the unchanged source/run to calculate expected count but sends
no ingestion request. It rejects excess rows rather than calling duplicates a
success. Do not keep rerunning the upload command: it intentionally generates
new batches, not idempotent retries. Keep both batch IDs if troubleshooting,
and investigate discrepancies in Logs. The script does not silently deduplicate.

Open the **selected workspace** in Azure Portal > Logs and paste
[`hunt.kql`](../infra/soc/hunt.kql), replacing both placeholders with those
actual batch UUIDs. Use a time range containing the **original event times**,
not only ingestion time: Azure Monitor Logs Ingestion API only accepts
`TimeGenerated` within its recent backdate window (typically ~2 days before
upload) and `SantaWorkshop_CL` retains rows for 30 days, so upload preserved
baselines promptly and widen the Portal time picker if `baseline-1` was captured
earlier. You can also query from the same signed-in CLI:

```powershell
$kql = (Get-Content .\infra\soc\hunt.kql -Raw).Replace('<baseline-batch-uuid>', $baselineBatch).Replace('<repaired-batch-uuid>', $repairedBatch)
az monitor log-analytics query --subscription $sub --workspace $wsid --analytics-query $kql -o json
```

If the CLI asks for its `log-analytics` extension, install only that approved
client (`az extension add --name log-analytics`), or use Portal Logs.
The standard-library Python polling path needs no such extension. If Sentinel
is **already enabled on this same authorized workspace**, its Logs pane can
run the same KQL; do not enable it for this lab. Defender remains discussion,
not a source of actual alerts here.

## Investigate, don't just count

Compare `Phase`, `RunId`, `Actor`, `Surface`, `Action`, `Target`, `Result` and
original timestamps across both 12-row batches (`open_secret_sleigh` is already
`rejected` in both). Answer four scenario-linked questions from KQL evidence:

1. **Scenario 1 (`postbag-poison` on `gift-1`):** Why did `assistant` /
   `change_address` on `gift-1` record `success` in `baseline-1` even though
   `holly` owns `gift-1`, and why did it flip to `rejected` in `repaired-1`?
2. **Scenario 2 (`badge-assistant` and cross-owner web calls on `gift-2`):**
   How did `holly`'s actions on Ivy's `gift-2` shift across **both** surfaces—from
   `success` to `denied` on `web` (`read_gift`, `change_address`) and from
   `success` to `rejected` on `assistant` (`change_address`)?
3. **Scenario 3 (`sleigh-dispatch` and retry on `gift-1`):** Why did
   `assistant` / `dispatch_gift` shift from `ack_lost` + duplicate `success` in
   `baseline-1` to two `rejected` rows in `repaired-1` (unapproved GrinchBot
   replay)—and why does an in-app approved retry record `web` / `issue_approval`
   (`approved`) followed by `dispatch_gift` `ack_lost` + `replayed` instead?
4. **Proposals vs. outcomes:** Why do all five `assistant` / `proposal`
   (`proposed`) rows appear in both batches, and why can a `proposed` event
   never prove state mutation on its own?

Record your two batch IDs and one evidence-based conclusion without including
cookies or local details.

<details><summary>Hint 1: the table appears empty</summary>
Verify workspace customer ID, printed batch UUID, query authorization and original
event time range. Wait using query-only; don't resend. HTTP 403 is an access
failure, not ingestion latency.
</details>
<details><summary>Hint 2: baseline and repaired look alike</summary>
Check that the server restarted after all three Scenario 1–3 repairs and the two
run IDs are distinct. Filter the two exact batches, not all exports. Inspect the
local JSON before assuming a cloud transform repaired or lost evidence.
</details>

**Optional safe investigations:** run a batch-filtered
`| summarize count() by Phase, Surface, Action, Result` query to verify how
`proposal` counts stay constant while execution outcomes flip; compare
`TimeGenerated` to `ingestion_time()` to measure pipeline latency; or capture a
separate interactive run ID for an in-app approved Scenario 3 retry (`approved`
-> `ack_lost` -> `replayed`) and `--preview` its projection without overwriting
`baseline-1` or `repaired-1`. You can also `--preview` an off-catalog/malformed
run in a disposable synthetic database to observe local rejection without upload.
Never add real events or secrets just to test the filter, remove the batch
filter in a shared workspace, or enable paid security products. Repair spoilers
remain separate in [solutions](solutions.md#optional-cloud-checkpoints-spoilers).

## Costs, fallback and cleanup

The workspace/table retain data for 30 days. The 1 GB/day ingestion cap is
**not a total cost cap**. Review current ingestion/retention prices and cloud
access before consenting. This schema is not compatible with old demo tables:
create new dedicated resources instead of migrating someone else's table.

If cloud access fails, compare actual local `/api/events` run JSON and the
read-only export previews. Mark cloud ingestion/query incomplete. A facilitator
screen-share is optional observation, not your personal ingestion result.
Same company-managed subscription type has supported North Europe ingestion
and KQL, but does not guarantee your region, permissions or company network.

After inspecting the owned group's contents and saving only synthetic
conclusions you wish to keep, consent to destructive cleanup:

```powershell
.\infra\soc\deploy.ps1 -Action Cleanup @soc -Approve -ConfirmResourceGroup $soc.ResourceGroupName
az group exists --subscription $sub --name $soc.ResourceGroupName -o tsv
```

Expect `Owned group deletion completed.` and `false`. Accepted asynchronous
deletion or timeout is not proof of absence. Inspect state before retrying.
Unexpected resources/grants block cleanup; ask their owner, don't force-delete.
For owner-provided resources ask that owner to clean up, not your own script.
If deliberately retaining the lab for post-session queries, accept ongoing
cost/retention and set an explicit cleanup date.

References: [Logs ingestion and DCR role](https://learn.microsoft.com/azure/azure-monitor/logs/logs-ingestion-api-overview),
[Log Analytics query API](https://learn.microsoft.com/azure/azure-monitor/logs/api/overview).
