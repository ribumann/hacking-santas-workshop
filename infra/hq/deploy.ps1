#requires -Version 7.0
<#
Explicitly targeted, isolated Grinch HQ deployment. See docs/azure-grinch-hq.md.
Preview is read-only. Deploy and Cleanup require -Approve; cleanup additionally
requires the exact resource group in -ConfirmResourceGroup.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Preview', 'Prepare', 'Deploy', 'Cleanup')][string]$Action,
    [Parameter(Mandatory)][guid]$SubscriptionId,
    [Parameter(Mandatory)][guid]$TenantId,
    [Parameter(Mandatory)][guid]$PrincipalId,
    [Parameter(Mandatory)][ValidatePattern('^rg-savechristmas-[a-z0-9-]{3,65}$')][string]$ResourceGroupName,
    [Parameter(Mandatory)][ValidatePattern('^[a-z][a-z0-9]{2,9}$')][string]$NamePrefix,
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9]{2,30}$')][string]$Location,
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9-]{4,40}$')][string]$SessionId,
    [switch]$Approve,
    [string]$ConfirmResourceGroup = ''
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$purpose = 'operation-save-christmas-grinch-hq'
if ($Action -ne 'Preview' -and -not $Approve) {
    throw 'Prepare, Deploy and Cleanup require explicit -Approve.'
}
if ($Action -eq 'Cleanup' -and $ConfirmResourceGroup -cne $ResourceGroupName) {
    throw 'Cleanup requires -ConfirmResourceGroup with the exact group name.'
}

$sub = $SubscriptionId.ToString()
$tenant = $TenantId.ToString()
$principal = $PrincipalId.ToString()
$groupId = "/subscriptions/$sub/resourceGroups/$ResourceGroupName"
$hashInput = "$sub/$($ResourceGroupName.ToLowerInvariant())/$SessionId"
$sha = [System.Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($hashInput))
$suffix = [Convert]::ToHexString($sha).Substring(0, 8).ToLowerInvariant()
$storage = "$NamePrefix$suffix"
$registry = "${NamePrefix}r$suffix"
$environment = "$NamePrefix-env-$suffix"
$jobName = "$NamePrefix-job-$suffix"
$identity = "$NamePrefix-id-$suffix"
$vnet = "$NamePrefix-vnet-$suffix"
$endpoint = "$NamePrefix-blob-$suffix"
$template = Join-Path $PSScriptRoot 'main.bicep'
$params = @(
    "storageName=$storage", "registryName=$registry", "environmentName=$environment",
    "jobName=$jobName", "identityName=$identity", "vnetName=$vnet",
    "privateEndpointName=$endpoint", "sessionTag=$SessionId", "location=$Location"
)

function Invoke-AzJson {
    param([Parameter(Mandatory)][string[]]$Arguments, [int]$TimeoutSeconds = 120)
    # A CLI call is bounded independently of Azure's own operation timeout.
    # A timed-out write has an UNKNOWN outcome: inspect Azure before retrying.
    $worker = Start-Job -ScriptBlock {
        param([string[]]$Arguments)
        $ErrorActionPreference = 'Continue'
        $lines = @(& az @Arguments --only-show-errors --output json 2>&1 | ForEach-Object { "$_" })
        [pscustomobject]@{ Code = $LASTEXITCODE; Text = ($lines -join "`n") }
    } -ArgumentList (,$Arguments)
    try {
        if (-not (Wait-Job $worker -Timeout $TimeoutSeconds)) {
            Stop-Job $worker
            throw "Azure CLI call timed out; its outcome may be unknown. Inspect Azure before retrying."
        }
        $result = Receive-Job $worker
        if ($worker.State -ne 'Completed' -or $null -eq $result -or $result.Code -ne 0) {
            $detail = if ($null -ne $result) { $result.Text } else { 'CLI failed without output' }
            throw "Azure CLI failed ($($Arguments[0..1] -join ' ')): $detail"
        }
        if ([string]::IsNullOrWhiteSpace($result.Text)) { return $null }
        return ($result.Text | ConvertFrom-Json -AsHashtable -ErrorAction Stop)
    }
    finally { Remove-Job $worker -Force -ErrorAction SilentlyContinue }
}

function Assert-Identity {
    $cloud = Invoke-AzJson @('cloud', 'show')
    $account = Invoke-AzJson @('account', 'show')
    $user = Invoke-AzJson @('ad', 'signed-in-user', 'show')
    if ($cloud.name -cne 'AzureCloud' -or $account.id -ine $sub -or
        $account.tenantId -ine $tenant -or $account.user.type -cne 'user' -or
        $user.id -ine $principal) {
        throw 'Selected Azure cloud, subscription, tenant, user, or principal does not match the explicit target. No account switch was made.'
    }
}

function Get-GroupExists {
    return [bool](Invoke-AzJson @('group', 'exists', '--subscription', $sub, '--name', $ResourceGroupName))
}

function Assert-OwnedGroup {
    $group = Invoke-AzJson @('group', 'show', '--subscription', $sub, '--name', $ResourceGroupName)
    if ($group.location -ine $Location -or $null -eq $group.tags -or
        $group.tags.purpose -cne $purpose -or $group.tags.session -cne $SessionId -or
        $group.tags.namePrefix -cne $NamePrefix) {
        throw 'Existing group has the wrong location or purpose/session/namePrefix ownership tags; refusing reuse or deletion.'
    }
}

function Assert-Inventory {
    $resources = @(Invoke-AzJson @('resource', 'list', '--subscription', $sub, '--resource-group', $ResourceGroupName))
    $base = "$groupId/providers"
    $top = @(
        "$base/Microsoft.Storage/storageAccounts/$storage",
        "$base/Microsoft.ContainerRegistry/registries/$registry",
        "$base/Microsoft.ManagedIdentity/userAssignedIdentities/$identity",
        "$base/Microsoft.Network/virtualNetworks/$vnet",
        "$base/Microsoft.Network/privateEndpoints/$endpoint",
        "$base/Microsoft.Network/privateDnsZones/privatelink.blob.core.windows.net",
        "$base/Microsoft.App/managedEnvironments/$environment",
        "$base/Microsoft.App/jobs/$jobName"
    )
    $known = @($top) + @(
        "$base/Microsoft.Storage/storageAccounts/$storage/blobServices/default",
        "$base/Microsoft.Storage/storageAccounts/$storage/blobServices/default/containers/plans",
        "$base/Microsoft.Network/virtualNetworks/$vnet/subnets/container-apps",
        "$base/Microsoft.Network/virtualNetworks/$vnet/subnets/private-endpoints",
        "$base/Microsoft.Network/privateDnsZones/privatelink.blob.core.windows.net/virtualNetworkLinks/workshop-vnet",
        "$base/Microsoft.Network/privateEndpoints/$endpoint/privateDnsZoneGroups/blob"
    )
    $endpointId = "$base/Microsoft.Network/privateEndpoints/$endpoint"
    if (@($resources | Where-Object { $_.id -ieq $endpointId }).Count -gt 0) {
        $privateEndpoint = Invoke-AzJson @('network', 'private-endpoint', 'show', '--subscription', $sub,
            '--resource-group', $ResourceGroupName, '--name', $endpoint)
        foreach ($nic in @($privateEndpoint.networkInterfaces)) {
            if ($null -ne $nic.id -and $nic.id -ilike "$base/Microsoft.Network/networkInterfaces/*") {
                $known += $nic.id
            } else { throw 'Private endpoint NIC is not in the explicitly owned group.' }
        }
    }
    foreach ($resource in $resources) {
        if ($resource.id -notin $known) {
            throw "Unexpected resource in target group; refusing to change or delete it: $($resource.id)"
        }
        if ($resource.id -in $top -and ($null -eq $resource.tags -or
            $resource.tags.purpose -cne $purpose -or $resource.tags.session -cne $SessionId)) {
            throw "Resource lacks expected ownership tags: $($resource.id)"
        }
    }
    # Refuse unexpected role grants within the group too, including a human
    # grant made for optional direct-Blob access. Never remove such grants here.
    # No atScope filter: include assignments at descendant resources as well
    # as at the group. Follow only same-scope ARM pagination links.
    $rolePath = "$groupId/providers/Microsoft.Authorization/roleAssignments"
    $next = "https://management.azure.com${rolePath}?api-version=2022-04-01"
    $roles = @()
    for ($page = 0; $null -ne $next -and $page -lt 100; $page++) {
        $uri = [uri]$next
        if ($uri.Scheme -cne 'https' -or $uri.Host -cne 'management.azure.com' -or
            $uri.AbsolutePath -ine $rolePath) {
            throw 'Unexpected role-assignment pagination URL.'
        }
        $result = Invoke-AzJson @('rest', '--method', 'get', '--url', $next)
        $roles += @($result.value)
        $next = if ($result.ContainsKey('nextLink') -and $result.nextLink) { $result.nextLink } else { $null }
    }
    if ($null -ne $next) { throw 'Role-assignment inventory exceeded its pagination limit.' }
    $ownedPrincipal = $null
    $identityId = "$base/Microsoft.ManagedIdentity/userAssignedIdentities/$identity"
    if (@($resources | Where-Object { $_.id -ieq $identityId }).Count -gt 0) {
        $ownedPrincipal = (Invoke-AzJson @('identity', 'show', '--subscription', $sub,
            '--resource-group', $ResourceGroupName, '--name', $identity)).principalId
    }
    $blobScope = "$base/Microsoft.Storage/storageAccounts/$storage/blobServices/default/containers/plans"
    $registryScope = "$base/Microsoft.ContainerRegistry/registries/$registry"
    $localRoleCount = 0
    foreach ($role in $roles) {
        $properties = $role.properties
        if ($properties.scope -inotlike "$groupId/*" -and $properties.scope -ine $groupId) { continue }
        $localRoleCount++
        $validBlob = $properties.scope -ieq $blobScope -and $properties.roleDefinitionId -ilike '*/ba92f5b4-2d11-453d-a403-e96b0029c9fe'
        $validPull = $properties.scope -ieq $registryScope -and $properties.roleDefinitionId -ilike '*/7f951dda-4ed3-4680-a7ca-43fe172d538d'
        if (-not $ownedPrincipal -or $properties.principalId -ine $ownedPrincipal -or -not ($validBlob -or $validPull)) {
            throw "Unexpected role assignment in target group; review it before proceeding: $($role.id)"
        }
    }
    Write-Host "Inventory verified: $($resources.Count) resources and $localRoleCount in-scope role assignments ($($roles.Count) returned including inherited)."
}

function Assert-WhatIf($Changes) {
    if ($null -eq $Changes -or -not $Changes.ContainsKey('status') -or
        $Changes.status -ne 'Succeeded' -or -not $Changes.ContainsKey('changes')) {
        throw 'ARM what-if did not return a successful complete result.'
    }
    foreach ($change in @($Changes.changes)) {
        if ($change.resourceId -inotlike "$groupId/providers/*" -or
            $change.changeType -notin @('Create', 'Modify', 'NoChange', 'Ignore')) {
            throw "Unsafe or unsupported what-if change; refusing deployment: $($change.resourceId) ($($change.changeType))"
        }
    }
}

function Assert-Target {
    Assert-Identity
    if (-not (Get-GroupExists)) { throw 'Expected target group does not exist.' }
    Assert-OwnedGroup
    Assert-Inventory
}

function Wait-Deployment([string]$Name) {
    for ($i = 0; $i -lt 120; $i++) {
        $deployment = Invoke-AzJson @('deployment', 'group', 'show', '--subscription', $sub,
            '--resource-group', $ResourceGroupName, '--name', $Name)
        $state = $deployment.properties.provisioningState
        if ($state -eq 'Succeeded') { return }
        if ($state -in @('Failed', 'Canceled')) { throw "Deployment $Name ended in $state; inspect Azure before retrying." }
        Start-Sleep -Seconds 10
    }
    throw "Deployment $Name did not finish in the polling window; its outcome is unknown."
}

Assert-Identity
foreach ($provider in @('Microsoft.App', 'Microsoft.Network', 'Microsoft.Storage',
    'Microsoft.ContainerRegistry', 'Microsoft.ManagedIdentity', 'Microsoft.Authorization', 'Microsoft.Resources')) {
    $state = (Invoke-AzJson @('provider', 'show', '--subscription', $sub, '--namespace', $provider)).registrationState
    if ($state -cne 'Registered') { throw "Provider $provider is not Registered; request registration and stop." }
}

$exists = Get-GroupExists
if ($exists) { Assert-OwnedGroup; Assert-Inventory }
Write-Host "Target: $sub / $ResourceGroupName / $Location (session $SessionId)"
Write-Host "Names: storage=$storage registry=$registry environment=$environment job=$jobName identity=$identity"

if ($Action -eq 'Cleanup') {
    if (-not $exists) { throw 'Target group does not exist; nothing was deleted.' }
    Assert-Target
    Write-Host 'Deleting the exact owned group and its data, images, and resources.'
    $null = Invoke-AzJson @('group', 'delete', '--subscription', $sub, '--name', $ResourceGroupName, '--yes', '--no-wait')
    for ($i = 0; $i -lt 120; $i++) {
        if (-not (Get-GroupExists)) { Write-Host 'Owned group deletion completed.'; return }
        Start-Sleep -Seconds 10
    }
    throw 'Deletion has not completed within the polling window; inspect Azure before retrying.'
}

if ($Action -eq 'Preview') {
    if ($exists) {
        $changes = Invoke-AzJson (@('deployment', 'group', 'what-if', '--subscription', $sub,
            '--resource-group', $ResourceGroupName, '--template-file', $template, '--no-pretty-print',
            '--parameters') + $params) 1200
        Assert-WhatIf $changes
        Write-Host ($changes | ConvertTo-Json -Depth 100)
    } else {
        Write-Host 'No group exists. ARM resource-group what-if requires the group first; run Prepare, then Preview.'
    }
    return
}

if ($Action -eq 'Prepare') {
    if ($exists) { throw 'Target group already exists; Prepare never retags an existing group.' }
    # az group create is an upsert; check immediately before it and use a
    # unique, explicitly approved name. Never intentionally reuse another group.
    Assert-Identity
    if (Get-GroupExists) { throw 'Group appeared during preflight; refusing to create or retag it.' }
    $null = Invoke-AzJson @('group', 'create', '--subscription', $sub, '--name', $ResourceGroupName,
        '--location', $Location, '--tags', "purpose=$purpose", "session=$SessionId", "namePrefix=$NamePrefix")
    Assert-Target
    Write-Host 'Tagged empty group prepared. Run Preview and review its what-if before Deploy.'
    return
}
if (-not $exists) { throw 'Target group does not exist. Run Prepare, then Preview and review its what-if.' }
Assert-Target
Write-Host 'Foundation what-if:'
$changes = Invoke-AzJson (@('deployment', 'group', 'what-if', '--subscription', $sub,
    '--resource-group', $ResourceGroupName, '--template-file', $template, '--no-pretty-print',
    '--parameters') + $params) 1200
Assert-WhatIf $changes
Write-Host ($changes | ConvertTo-Json -Depth 100)
Assert-Target
$null = Invoke-AzJson (@('deployment', 'group', 'create', '--subscription', $sub, '--resource-group', $ResourceGroupName,
    '--name', 'hq-foundation', '--template-file', $template, '--no-wait', '--parameters') + $params)
Wait-Deployment 'hq-foundation'

Assert-Target
$armAuth = Invoke-AzJson @('acr', 'config', 'authentication-as-arm', 'show', '--subscription', $sub, '--registry', $registry)
if ($armAuth.status -ine 'enabled') { throw 'Registry ARM-audience authentication is disabled; consult its owner.' }
$registryInfo = Invoke-AzJson @('acr', 'show', '--subscription', $sub, '--resource-group', $ResourceGroupName, '--name', $registry)
$loginServer = $registryInfo.loginServer
if ($loginServer -cnotmatch '^[a-z0-9-]+\.azurecr\.io$') { throw 'Unexpected public Azure registry login server.' }
Write-Host 'Building the explicitly scoped infra/hq image in the dedicated registry; logs are not streamed.'
$build = Invoke-AzJson @('acr', 'build', '--subscription', $sub, '--registry', $registry,
    '--image', 'grinch-hq:workshop', '--no-logs', '--timeout', '900', $PSScriptRoot) 1200
if ($null -eq $build -or $build.status -ine 'Succeeded') { throw 'ACR build did not return a successful completed run.' }
$images = @($build.outputImages | Where-Object {
    $_.registry -ieq $loginServer -and $_.repository -ceq 'grinch-hq' -and $_.tag -ceq 'workshop'
})
if ($images.Count -ne 1 -or $images[0].digest -cnotmatch '^sha256:[0-9a-f]{64}$') {
    throw 'Build did not return exactly one immutable grinch-hq image digest.'
}
$digest = $images[0].digest
Write-Host "ACR build $($build.runId) produced $digest."
$jobParams = $params + @("imageDigest=$digest", 'deployJob=true')
Assert-Target
Write-Host 'Job what-if:'
$changes = Invoke-AzJson (@('deployment', 'group', 'what-if', '--subscription', $sub,
    '--resource-group', $ResourceGroupName, '--template-file', $template, '--no-pretty-print',
    '--parameters') + $jobParams) 1200
Assert-WhatIf $changes
Write-Host ($changes | ConvertTo-Json -Depth 100)
Assert-Target
$null = Invoke-AzJson (@('deployment', 'group', 'create', '--subscription', $sub, '--resource-group', $ResourceGroupName,
    '--name', 'hq-job', '--template-file', $template, '--no-wait', '--parameters') + $jobParams)
Wait-Deployment 'hq-job'
Write-Host 'Deployment complete. Job execution is NOT started automatically.'
Write-Host 'Start only one execution at a time, with a fresh UUID:'
Write-Host '$run = [guid]::NewGuid().ToString()'
Write-Host "python infra/identity.py --subscription $sub --tenant $tenant --principal $principal"
Write-Host "if (`$LASTEXITCODE -ne 0) { throw 'Selected identity changed' }"
Write-Host "az containerapp job update --subscription $sub --resource-group $ResourceGroupName --name $jobName --set-env-vars `"RUN_ID=`$run`" -o none"
Write-Host "if (`$LASTEXITCODE -ne 0) { throw 'Job update failed' }"
Write-Host "python infra/identity.py --subscription $sub --tenant $tenant --principal $principal"
Write-Host "if (`$LASTEXITCODE -ne 0) { throw 'Selected identity changed' }"
Write-Host "`$execution = az containerapp job start --subscription $sub --resource-group $ResourceGroupName --name $jobName --query name -o tsv"
Write-Host "if (`$LASTEXITCODE -ne 0 -or -not `$execution) { throw 'Job start failed or returned no execution' }"
Write-Host 'When that exact execution succeeds, while its replica/logs remain available:'
Write-Host "uv run --group dev python infra/hq/preview.py --subscription $sub --tenant $tenant --principal $principal --storage-account $storage --run-id `$run --resource-group $ResourceGroupName --job-name $jobName --execution `$execution --target http://127.0.0.1:8000"
