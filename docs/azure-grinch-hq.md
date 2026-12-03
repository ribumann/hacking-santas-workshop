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

The Basic registry, storage, Container Apps environment and job can incur charges.
The environment does not persist application logs; job execution status remains
available, but post-run diagnosis is limited.
No Sentinel, Defender paid plan, trial, or subscription policy is enabled.

## Preflight and foundation

Follow the identity steps in [azure-soc.md](azure-soc.md#prerequisites-and-identity)
to set `SUB`, `TENANT`, and `PRINCIPAL` and verify the selected signed-in user.
You need permissions to create resources and role assignments, build/push the
image, start the job and read the container. If any permission is denied, stop
and request the narrow appropriate permission; do not substitute another
identity or credential. Azure public cloud only.

Use Bash and replace every placeholder. Use a **new** dedicated resource group
and new, unique resource names. Never deploy into existing resources without
the owner's explicit target and permission.

```bash
RG='<new-resource-group>'
LOCATION='<azure-region>'
STORAGE='<new-lowercase-storage-name>'
ACR='<new-registry-name>'
ENVIRONMENT='<new-environment-name>'
JOB='<new-job-name>'
IDENTITY='<new-identity-name>'
if [ "$(az group exists --name "$RG" --subscription "$SUB")" != "false" ]; then
  echo "Group exists or check failed; stop and choose a new name."; exit 1
fi
az group create --name "$RG" --location "$LOCATION" --subscription "$SUB"
az deployment group what-if -g "$RG" --subscription "$SUB" --template-file infra/hq/main.bicep \
  --parameters storageName="$STORAGE" registryName="$ACR" environmentName="$ENVIRONMENT" \
  jobName="$JOB" identityName="$IDENTITY"
# Review the changes, then create the foundation without the job.
az deployment group create -g "$RG" -n hq-foundation --subscription "$SUB" \
  --template-file infra/hq/main.bicep --parameters storageName="$STORAGE" \
  registryName="$ACR" environmentName="$ENVIRONMENT" jobName="$JOB" \
  identityName="$IDENTITY"
```

For the local signed-in user, arrange **Storage Blob Data Reader** scoped to the
specific `plans` container; the deployment operator may grant it if authorized:

```bash
SCOPE=$(az deployment group show -g "$RG" -n hq-foundation --subscription "$SUB" \
  --query properties.outputs.plansContainerId.value -o tsv)
az role assignment create --subscription "$SUB" --assignee-object-id "$PRINCIPAL" \
  --assignee-principal-type User --role 'Storage Blob Data Reader' --scope "$SCOPE"
```

Wait for the identity and role assignments to propagate. Never widen them.
Check the explicitly created registry's ARM-audience setting; managed-identity
pulls require it. If disabled, stop and consult the registry owner about the
documented setting before changing it:

```bash
az acr config authentication-as-arm show --registry "$ACR" --subscription "$SUB"
```

## Build, publish and deploy the job

Azure Container Registry Tasks builds the image from the tightly scoped
`infra/hq/` Docker context (`.dockerignore` excludes everything except the job
code and dependencies). This uploads that context to the explicitly selected
registry; no workshop app source is included. Only proceed if that is approved.
The image uses public Python base/dependencies, so network access is required.
For a local Docker build behind a trusted package mirror, the Dockerfile accepts
`--build-arg PIP_INDEX_URL=<mirror-simple-index-url>`. Build arguments can appear
in image metadata: never put credentials or tokens in that URL. This override
is not required for the Azure Container Registry Tasks command below.

```bash
az acr build --subscription "$SUB" --registry "$ACR" \
  --image grinch-hq:workshop infra/hq/
DIGEST=$(az acr repository show --subscription "$SUB" --name "$ACR" \
  --image grinch-hq:workshop --query digest -o tsv)
# Verify DIGEST is a sha256:<64 hex digits> digest from the registry.
az deployment group what-if -g "$RG" --subscription "$SUB" --template-file infra/hq/main.bicep \
  --parameters storageName="$STORAGE" registryName="$ACR" environmentName="$ENVIRONMENT" \
  jobName="$JOB" identityName="$IDENTITY" \
  imageDigest="$DIGEST" deployJob=true
# Review, then deploy the digest-pinned job.
az deployment group create -g "$RG" -n hq-job --subscription "$SUB" \
  --template-file infra/hq/main.bicep --parameters storageName="$STORAGE" registryName="$ACR" \
  environmentName="$ENVIRONMENT" jobName="$JOB" identityName="$IDENTITY" \
  imageDigest="$DIGEST" deployJob=true
```

If image pull fails due to RBAC propagation, stop and investigate with an
authorized administrator before a later attempt. Do not use registry admin
credentials. Job starts or overrides must remain restricted because they can
exercise the managed identity.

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

```bash
RUN=$(python -c 'import uuid; print(uuid.uuid4())')
az containerapp job update -g "$RG" -n "$JOB" --subscription "$SUB" \
  --set-env-vars "RUN_ID=$RUN"
EXEC=$(az containerapp job start -g "$RG" -n "$JOB" --subscription "$SUB" --query name -o tsv)
echo "Run $RUN; execution $EXEC"
# At most 60 checks, each bounded to 20 seconds, with 5-second intervals.
for i in $(seq 1 60); do
  STATUS=$(timeout 20s az containerapp job execution show -g "$RG" --name "$JOB" \
    --job-execution-name "$EXEC" --subscription "$SUB" --query properties.status -o tsv) || break
  echo "$STATUS"
  if [ "$STATUS" = "Succeeded" ] || [ "$STATUS" = "Failed" ]; then break; fi
  sleep 5
done
# Continue only if STATUS is Succeeded.
if [ "$STATUS" != "Succeeded" ]; then echo "Job did not succeed"; exit 1; fi
uv run --group dev python infra/hq/preview.py --subscription "$SUB" --tenant "$TENANT" \
  --principal "$PRINCIPAL" --storage-account "$STORAGE" --run-id "$RUN" \
  --target http://127.0.0.1:8000
```

Preview downloads directly over authenticated HTTPS, limits bytes, rejects
unknown/duplicate fields, wrong version/run, non-catalog IDs, altered selection
and stale blobs (Last-Modified older than 10 minutes or over 60 seconds in the
future). The bridge prints the validated plan,
loopback target and hash, then requires explicit approval of that exact run.
It rechecks freshness and selected CLI identity, then passes only the validated
in-memory scenario/fixture IDs to the local runner without refetching. It never
passes Azure credentials or session tokens to the job. The producer's
create-only upload prevents accidental collisions, not malicious writers.
Trust Azure RBAC, the job/image and a reasonably accurate local clock; a user
with container write access can replace blobs and refresh Last-Modified.

Plans now use version 2: the `assistant-letter` scenario always selects
`gift-2`, matching the core's fixed Grinch letter. Version 1 plans are rejected.
Rebuild and republish the job image before creating new plans; never reuse an
old run ID. Review and test changes to the local runner before using them;
signature compatibility alone does not establish safety.

## Cleanup

Recheck identity, group and all resources as in
[SOC cleanup](azure-soc.md#cleanup); delete only this dedicated group after
human confirmation. Verify completion and check remaining charges. Any grants
made outside this group must be explicitly reviewed and removed by their owner.

References: [Container Apps jobs](https://learn.microsoft.com/azure/container-apps/jobs),
[Blob Entra authorization](https://learn.microsoft.com/azure/storage/blobs/authorize-access-azure-active-directory).
