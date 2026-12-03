# Optional Grinch HQ

Facilitator-only, public Azure cloud. A manually started Container Apps Job
creates one deterministic proposal in a private Blob container. It has no
ingress, no app code, Codespaces token, participant session, model credentials,
or subscription-scoped permission. The cloud job does not execute scenarios.
No live model is used.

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
[azure-soc.md](azure-soc.md#prerequisites-and-identity); the script checks
AzureCloud, selected subscription, tenant and signed-in user's object ID and
never switches accounts. Provide all identifiers explicitly. Use a new isolated
group, a unique session marker and a lower-case alphanumeric prefix of 3–10
characters. The script derives dedicated names and checks `purpose`, `session`
and `namePrefix` group tags, resource inventory and in-scope role assignments
before updating or deleting an existing target. It refuses unknown resources
or grants rather than adopting them.

The operator needs the appropriate narrowly scoped permissions to create the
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

Use the storage and job names printed by the script for the following commands.
Check the effective state and the endpoint connection:

```powershell
az storage account show --subscription $target.SubscriptionId -g $target.ResourceGroupName -n $storage --query '{publicNetworkAccess:publicNetworkAccess,networkRuleSet:networkRuleSet}' -o json
az network private-endpoint list --subscription $target.SubscriptionId -g $target.ResourceGroupName -o table
```

Confirm `publicNetworkAccess` is `Disabled`, the Blob private endpoint is
approved, and the linked private DNS record resolves from the job environment.
These checks do not prove the local machine can reach the endpoint.

## Start one run and review

Start your private workshop on loopback first. After local approval, the bridge
calls `tools/grinchbot.py` with exactly one catalog scenario and one fixture.
Web scenarios use the selected fixed gift; the fixed Grinch letter always uses
`gift-2`. The runner creates a local Holly session and sends only predefined
requests; it refuses off-catalog combinations and redirects. A normal GrinchBot
replay with no selection still runs the original four-scenario sequence.

Do not run concurrent executions of this job: this command updates its default
run ID. Each run must be a new random UUIDv4; never reuse an ID. The job fails
if its blob already exists. The startup default `unset` fails closed.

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

Plans now use version 2: the `assistant-letter` scenario always selects
`gift-2`, matching the core's fixed Grinch letter. Version 1 plans are rejected.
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

References: [Container Apps VNet](https://learn.microsoft.com/azure/container-apps/custom-virtual-networks),
[Container Apps jobs](https://learn.microsoft.com/azure/container-apps/jobs),
[private endpoint DNS](https://learn.microsoft.com/azure/private-link/private-endpoint-dns),
[Blob Entra authorization](https://learn.microsoft.com/azure/storage/blobs/authorize-access-azure-active-directory).
