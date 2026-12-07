# Optional Module 4: Grinch HQ

**Participant hands-on extension:** learn to separate a cloud proposal from
local authority, inspect a bounded untrusted plan and prove both rejection
and explicit approval. Complete [Module 0](azure-preflight.md) before the timed
workshop if choosing this module. Full exploration is self-paced after the
three core scenarios; one preflighted review may replace the final demo, not
silently extend the core hour. Azure is not needed for Scenarios 1–3.

In public Azure cloud, a manually started Container Apps Job
creates one deterministic proposal in a private Blob container. It has no
ingress, no app code, Codespaces token, participant session, model credentials,
or subscription-scoped permission. The cloud job does not execute scenarios.
No live model is used.

## What is happening, and what can you inspect?

The planner hashes a fresh UUID and selects exactly one allowed scenario and
fixture. It is a **deterministic bounded script, not a real LLM or autonomous
attacker**. Its selection is reproducible and says nothing about whether an
actual model would follow an injected letter. The app's letter simulator is
also deterministic; these are two separate scripted boundaries.

The registry stores the tiny planner image; the job uses a digest pinned by the
deployment, not an arbitrary mutable tag. Its managed identity writes one
create-only plan in private Blob, reads it back and emits the same bounded
bytes into the exact execution's authenticated log. Your local preview fetches
that log, validates run/schema/catalog/freshness, prints JSON and SHA-256, then
asks for consent. Only your local runner talks to your own loopback app.
Azure cannot reach or command your app directly. This models a useful security
pattern: cloud output is data, never automatically executable authority.

Inspect the resources, effective network settings, scoped grants, image digest,
printed proposal/hash and corresponding local events. The full flow is in
[architecture](architecture.md#optional-grinch-hq). Read
`infra/hq/plan.py`, `job.py` and `preview.py` to see each validation boundary.
Do not edit the catalogs or image during the standard exercise; doing so changes
what you must trust and validate.

The job has one replica, 180-second maximum runtime and zero retries. The
dedicated user-assigned identity has Storage Blob Data Contributor at the
`plans` container and AcrPull at the dedicated registry only. Blob public access
and shared-key access are disabled; all data access uses Entra ID, not SAS.
Container-scoped Contributor can also modify/delete blobs in that container:
it is not an immutable ledger. The registry pull grant covers the whole
dedicated registry. A person able to start a job with overrides can run
different code as this identity; restrict job start/update and role assignment
permissions accordingly. Never grant this identity permissions elsewhere.

The deployment uses a VNet-integrated **workload-profiles Consumption**
environment with a delegated `/27` subnet. Storage explicitly disables public
network access and has a Blob private endpoint in a separate subnet, plus a
linked `privatelink.blob.core.windows.net` DNS zone. The environment is not
internal: its authenticated platform log endpoint may be reachable subject to
tenant and network policy. The **job itself has no ingress**, and Blob rejects
public-network access. No Sentinel, paid plan, trial, policy exemption or
subscription policy change is enabled.

## Prerequisites and deployment

Use PowerShell 7, Azure CLI 2.79.0 or later with the `containerapp` extension,
Bicep, and the project's Python/`uv` tooling for local preview. Check with
`az version` and `az extension show --name containerapp`. Select your Azure CLI
**user** account explicitly as in
[Module 0](azure-preflight.md#identity-and-permission-checkpoints); the script checks
AzureCloud, selected subscription, tenant and signed-in user's object ID and
never switches accounts. Provide all identifiers explicitly. Use a new isolated
group, a unique session marker and a lower-case alphanumeric prefix of 3–10
characters. The script derives dedicated names and checks `purpose`, `session`
and `namePrefix` group tags, resource inventory and in-scope role assignments
before updating or deleting an existing target. It refuses unknown resources
or grants rather than adopting them.

The participant deploying their own resources needs the appropriate narrowly scoped permissions to create the
group, deploy the listed App, Network, Storage, Managed Identity and Registry
resources, read inventory and role assignments, assign the two roles, and use
ACR Tasks. Job operators separately need job update/start, execution/replica
read and platform log access. For cleanup, the operator needs group deletion
and inventory-read permission. Providers `Microsoft.App`, `Microsoft.Network`,
`Microsoft.Storage`, `Microsoft.ContainerRegistry`, `Microsoft.ManagedIdentity`,
`Microsoft.Authorization` and `Microsoft.Resources` must already be registered.
The chosen region must have workload-profile capacity. If any check or
permission fails, stop and request the appropriate authorization; do not change
identity, broaden roles or bypass policy.

The inherited `MCAPSGovDeployPolicies / StorageAccount_PublicNetwork_Modify`
policy was observed disabling Storage public access even where an earlier
deployment succeeded. The private endpoint is designed for that policy: verify
the **effective** state after deployment. A company-managed subscription of
the same type is highly representative of participants' policy environment,
but does **not** establish each person's RBAC, regional capacity, or access to
the authenticated platform logs. Do not enable public Storage, exempt policy,
or broaden RBAC to work around `403 AuthorizationFailure`.

In that subscription's North Europe region, the private job uploaded and read
back a plan, and an authenticated log preview drove a synthetic loopback replay
after scripted approval. A rejected preview made no local changes. The job
replica was short-lived, so fetch its logs promptly and review the plan in that
single preview invocation; this observation does not guarantee log retention.

**Choose a route:** deploy your own uniquely named dedicated group (preferred),
or connect only to an owner's explicitly authorized dedicated HQ job/storage.
For the second route, agree the operational scopes, job serialization and
cleanup owner first; never share credentials. Job update/start and log access
are required, not a human Storage role or private laptop route. A denial is a
real blocker for your cloud checkpoint; use local evidence or an optional
facilitator demonstration while the owner reviews it.

From the repository root, replace the placeholders with the explicitly approved
target. Preview is read-only. For a new group, resource-group ARM what-if cannot
run until the group exists: `Prepare` creates only the tagged empty group.
Then run `Preview` and review foundation what-if before `Deploy`. Deploy
prints fresh foundation and job what-if output, but **proceeds automatically**
after each; `-Approve` authorizes both phases and the ACR build.

```powershell
$target = @{
  SubscriptionId = '<subscription-guid>'
  TenantId = '<tenant-guid>'
  PrincipalId = '<signed-in-user-object-guid>'
  ResourceGroupName = 'rg-savechristmas-private-<unique-session>'
  NamePrefix = 'santahq'
  Location = 'northeurope'
  SessionId = '<unique-session>'
}
./infra/hq/deploy.ps1 -Action Prepare @target -Approve
./infra/hq/deploy.ps1 -Action Preview @target  # review before continuing
./infra/hq/deploy.ps1 -Action Deploy @target -Approve
```

The Azure CLI group create API is an upsert, not an atomic create-only API.
The script checks immediately before creating a new group, but cannot eliminate
a concurrent same-name creation race. Use a unique name and do not have another
operator create it at the same time. A timeout leaves the remote outcome
**unknown**; inspect Azure before retrying.

The script deploys the private network, identity and Basic ACR first; verifies
ACR ARM-audience authentication; builds and pushes with `az acr build
--no-logs --timeout 900`; and deploys the job pinned to the successful build
run's validated SHA-256 digest. The tightly scoped `infra/hq/` build context
contains only the job files and dependencies, not workshop app source; it is
uploaded to the chosen registry. The image build requires public base-image
and dependency access. Build arguments may appear in image metadata; never
put credentials in them. ACR admin is disabled, no credentials or SAS are
issued, and the managed identity gets only the documented container and
registry grants. If role propagation, image pull, DNS or Blob access fails,
stop and investigate; do not weaken these controls.

If Module 0 already prepared/deployed `$hq`, use `$target = $hq` and **skip
Prepare/Deploy here**. Otherwise choose a random session/group rather than
reusing the example literal. Names are derived from subscription/group/session,
so different participants' unique groups may deploy concurrently. Use the
storage and job names printed by the script for the following commands.
Check the effective state and the endpoint connection:

```powershell
az storage account show --subscription $target.SubscriptionId -g $target.ResourceGroupName -n $storage --query '{publicNetworkAccess:publicNetworkAccess,networkRuleSet:networkRuleSet}' -o json
az network private-endpoint list --subscription $target.SubscriptionId -g $target.ResourceGroupName -o table
```

Confirm `publicNetworkAccess` is `Disabled`, the Blob private endpoint is
approved, and the linked private DNS record resolves from the job environment.
These checks do not prove the local machine can reach the endpoint.

## Start one run and review

Complete the three core repairs first and keep the original baseline database;
restart your private workshop on loopback. A repaired app is the intended
target: approval authorizes an **attempt**, not bypassing its checks. Depending
on the bounded selection, a legitimate Holly gift action can succeed, while
cross-owner web/assistant actions should be denied/rejected. Do not revert code
to manufacture a successful unauthorized cloud replay. Module 5 compares the
preserved original core baseline, not a synthetic reconstruction.

After local approval, the bridge
calls `tools/grinchbot.py` with exactly one catalog scenario (`web-read`,
`web-write`, `postbag-poison`, `badge-assistant`, or `sleigh-dispatch`) and one
valid fixture (`gift-1` or `gift-2`). Web scenarios use the deterministic gift
selection; `postbag-poison` and `sleigh-dispatch` target `gift-1`, and
`badge-assistant` targets `gift-2`. The runner creates a local Holly session
and sends only predefined loopback requests; it refuses off-catalog combinations
and redirects. A normal GrinchBot replay with no selection runs the full 7-step
local sequence across all three scenarios.

Do not run concurrent executions of the **same** job: this command updates its default
run ID. Each run must be a new random UUIDv4; never reuse an ID. The job fails
if its blob already exists. The startup default `unset` fails closed.

For an **authorized connection instead of deployment**, first define your own
identity and the owner's exact authorized group (skip Prepare/Deploy/Cleanup):

```powershell
$target = @{
  SubscriptionId = $sub
  TenantId = $tenant
  PrincipalId = $principal
  ResourceGroupName = '<owner-authorized-hq-group>'
}
```

In the next block fill storage/job names from your deployment output or the
owner's authorization. Preview must run beside your app with its actual port.

```powershell
$storage = '<storage-name-printed-by-deploy>'
$job = '<job-name-printed-by-deploy>'
$run = [guid]::NewGuid().ToString()
python infra/identity.py --subscription $target.SubscriptionId --tenant $target.TenantId --principal $target.PrincipalId
if ($LASTEXITCODE -ne 0) { throw 'Selected identity changed' }
az containerapp job update --subscription $target.SubscriptionId -g $target.ResourceGroupName -n $job --set-env-vars "RUN_ID=$run" -o none
if ($LASTEXITCODE -ne 0) { throw 'Job update failed' }
python infra/identity.py --subscription $target.SubscriptionId --tenant $target.TenantId --principal $target.PrincipalId
if ($LASTEXITCODE -ne 0) { throw 'Selected identity changed' }
$execution = az containerapp job start --subscription $target.SubscriptionId -g $target.ResourceGroupName -n $job --query name -o tsv
if ($LASTEXITCODE -ne 0 -or -not $execution) { throw 'Job start failed or returned no execution' }
$status = ''
for ($i = 0; $i -lt 60; $i++) {
  $read = Start-Job -ScriptBlock {
    param($sub, $group, $name, $exec)
    az containerapp job execution show --subscription $sub -g $group -n $name --job-execution-name $exec --query properties.status -o tsv
    if ($LASTEXITCODE -ne 0) { throw 'Execution status read failed' }
  } -ArgumentList $target.SubscriptionId, $target.ResourceGroupName, $job, $execution
  if (-not (Wait-Job $read -Timeout 20)) {
    Stop-Job $read; Remove-Job $read; throw 'Execution status read timed out'
  }
  if ($read.State -ne 'Completed') { Remove-Job $read -Force; throw 'Execution status read failed' }
  $status = Receive-Job $read
  Remove-Job $read
  if ($status -in @('Succeeded', 'Failed', 'Stopped')) { break }
  Start-Sleep -Seconds 5
}
if ($status -ne 'Succeeded') { throw 'Execution did not succeed within the polling window' }
uv run --group dev python infra/hq/preview.py --subscription $target.SubscriptionId --tenant $target.TenantId --principal $target.PrincipalId --storage-account $storage --run-id $run --resource-group $target.ResourceGroupName --job-name $job --execution $execution --target http://127.0.0.1:8000
```

Run preview in the same environment as the loopback app with its actual port.
The `--group dev` dependency group supplies `httpx` to the local runner;
you do not need to install the cloud job's SDK requirements locally.

**First run: reject.** Read the plan's version, run ID, single scenario/fixture,
explanation, target and hash. Enter `reject` (anything except the exact approval
phrase). Expect nonzero exit with `Human did not approve the displayed plan`.
No replay requests, new local session or events for that UUID should exist;
inspect `/api/events?run_id=<that-uuid>` while logged in, and verify fixture
state is unchanged.

**Second run: approve.** Repeat the update/start/poll/preview sequence with a
fresh UUID. Review the potentially different selection; type exactly
`approve <the-new-uuid>` only if it matches your intent. Expect one v2 catalog
scenario's HTTP/result output under that run ID, and inspect its local events
against your repaired Scenario 1–3 boundaries:

- **`web-read` or `web-write` on `gift-1`:** one `web` event (`read_gift` or
  `change_address`) with `success` (HTTP 200), because Holly owns `gift-1`.
- **`web-read` or `web-write` on `gift-2`:** one `web` event with `denied`
  (HTTP 403), because Scenario 2 protects Ivy's `gift-2`.
- **`postbag-poison` (`gift-1`) or `badge-assistant` (`gift-2`):** HTTP 200 on
  `/api/assistant` with **two** `assistant` events—`proposal` (`proposed`) plus
  `change_address` (`rejected`), blocked by Scenario 1 (`tool_not_permitted_for_task`)
  or Scenario 2 (`not_gift_owner`).
- **`sleigh-dispatch` (`gift-1`) — Scenario 3 defense in depth:** HTTP 200 on
  `/api/assistant` with `proposal` (`proposed`) plus `dispatch_gift` (`rejected`,
  `reason: "approval_missing"`). Typing `approve <uuid>` in the CLI preview only
  authorizes `preview.py` to invoke local GrinchBot for that loopback request—it
  does **not** mint an in-app parameter-bound sleigh approval token
  (`POST /api/approvals`), so the local executor still refuses to launch a sleigh.

Verify normal Holly access still works. Human review in this exercise is a
deliberate decision, not an instruction to approve all cloud output. Automated
or scripted approval used in technical testing is not a real human review.

The job writes its bounded synthetic plan to Blob through the private endpoint,
reads it back privately and validates byte identity and schema, then emits one
`HQ_PLAN_V1` envelope containing the storage account, Blob Last-Modified and
bounded base64 plan into the exact execution's console log. In relay mode the
local preview uses the selected CLI identity to obtain that **specific**
execution and replica through Azure's authenticated control-plane/platform
log path. It does not get a Blob token or require a local private Blob route.
The platform log endpoint may itself need DNS/network access and permissions;
this is not a private network tunnel from the laptop or Codespace. A VM or
self-hosted GitHub runner is not required **if** that authenticated relay is
accessible. [`az containerapp job logs show`](https://learn.microsoft.com/en-us/cli/azure/containerapp/job/logs?view=azure-cli-latest#az-containerapp-job-logs-show)
is a preview command; this topology's live availability, policy compatibility
and retention must be tested in the target tenant. The specified replica may
disappear after cleanup, even after the job succeeds. A cleaned-up replica,
unavailable endpoint, missing or ambiguous envelope fails closed; there is no
fallback to the latest execution. Diagnose before starting a new execution with
a new UUID. The CLI capture has a 45-second bound.

The bridge limits bytes and rejects unknown/duplicate fields, wrong version/run,
non-catalog IDs, altered selection and stale plans (Last-Modified older than
10 minutes or over 60 seconds in the future). The bridge prints the validated plan,
loopback target and hash, then requires explicit approval of that exact run.
It rechecks freshness and selected CLI identity, then passes only the validated
in-memory scenario/fixture IDs to the local runner without refetching. It never
passes Azure credentials or session tokens to the job. The producer's
create-only upload prevents accidental collisions, not malicious writers.
Trust Azure RBAC, the job/image and a reasonably accurate local clock; a user
with container write access can replace blobs and refresh Last-Modified.

Optional **direct Blob** preview (omit all three relay flags) instead needs an
approved private route and DNS from the local machine plus Entra
`Storage Blob Data Reader` scoped to the `plans` container. It is not enabled
by the deployment. Such an extra role assignment is intentionally rejected by
the cleanup inventory guard until its owner removes it. Neither mode needs
shared keys or SAS.

Plans now use version 2: `postbag-poison` and `sleigh-dispatch` always select
`gift-1`, and `badge-assistant` always selects `gift-2`, matching the three core
scenarios. Version 1 plans are rejected.
Rebuild and republish the job image before creating new plans; never reuse an
old run ID. Review and test changes to the local runner before using them;
signature compatibility alone does not establish safety.

## Costs and cleanup

Charges can include private endpoint hourly/data processing, private DNS zones
and queries, workload-profile Consumption, VNet-integrated environment
load-balancer/public egress IP, Basic ACR storage and ACR Tasks build minutes,
Blob storage/transactions, and any monitoring or diagnostics enabled by the
environment or policy. The environment can create a separate
platform-managed `ME_...` infrastructure group. Prices and free allowances vary
by region and tenant; check Azure pricing and the cost view before starting.

Deleting the exact dedicated group irreversibly removes its Blob plans, image,
job, registry and networking. After human confirmation:

```powershell
./infra/hq/deploy.ps1 -Action Cleanup @target -Approve -ConfirmResourceGroup $target.ResourceGroupName
```

The script revalidates the selected identity, ownership and inventory, refuses
unknown resources/grants, and polls deletion for a finite period. It does not
delete the platform-managed group directly or remove outside grants. If cleanup
times out, inspect the outcome before retrying; check the managed group's
platform cleanup and residual charges. Never delete an unrelated group.

Verify actual absence with:

```powershell
az group exists --subscription $target.SubscriptionId --name $target.ResourceGroupName -o tsv
```

Expect `false`, not merely a deletion request accepted. The owner cleans up
owner-provided groups. Partial or retained deployments can still incur charges.

## Hints, failure paths and optional investigations

<details><summary>Hint 1: the plan succeeded but preview failed</summary>
Check the exact execution/run/job names, selected identity, platform log access
and company network. The short-lived replica can disappear; do not use "latest".
Inspect the failed attempt, then create a fresh UUID/execution and preview
promptly. Missing logs are not approval and not evidence of local execution.
</details>
<details><summary>Hint 2: approved action was denied</summary>
CLI `approve <uuid>` only permits GrinchBot to send the single loopback attempt;
it never bypasses server policy or mints an in-app sleigh approval token. On a
repaired server, only `web-read`/`web-write` on Holly's `gift-1` succeed:
`gift-2` web calls return HTTP 403 (`denied`), `postbag-poison` and
`badge-assistant` return HTTP 200 with `execution.result == "rejected"`, and
`sleigh-dispatch` on `gift-1` also returns HTTP 200 with `rejected`
(`approval_missing`) because GrinchBot carries no parameter-bound `approval_id`.
Compare the selected scenario/fixture and local `/api/events?run_id=<uuid>`,
not just the HTTP status code.
</details>

On deployment, role propagation, image pull, DNS, policy or log access failure,
stop and inspect the exact resource/error; never expose Blob or the app, share
tokens, broaden roles or bypass policy. On stale/altered/off-catalog plan,
missing approval or unexpected target, preview stops without replay. On replay
network failure, an earlier request may already have reached the app: inspect
that UUID's events before any new run. Keep the preserved core baseline.
If cloud is unavailable, inspect the pure planner and local scenario evidence;
label that fallback as local-only, not a completed cloud module.

**Optional safe investigations:** compute `select` twice for the same UUID in
the Python REPL (same selection, no Azure call); inspect the role scopes in
Azure; compare approval versus rejection events; explain why write access to
Blob is not an immutable ledger and why authenticated logs are not a private
network tunnel. Run the existing malformed/stale-plan tests offline rather
than tampering with shared resources. Don't remove guardrails to make an
experiment pass. See [separate spoilers](solutions.md#optional-cloud-checkpoints-spoilers).
For post-session exploration retain resources only with explicit cost/cleanup
ownership, or redeploy a fresh group later.

References: [Container Apps VNet](https://learn.microsoft.com/azure/container-apps/custom-virtual-networks),
[Container Apps jobs](https://learn.microsoft.com/azure/container-apps/jobs),
[private endpoint DNS](https://learn.microsoft.com/azure/private-link/private-endpoint-dns),
[Blob Entra authorization](https://learn.microsoft.com/azure/storage/blobs/authorize-access-azure-active-directory).
