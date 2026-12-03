targetScope = 'resourceGroup'

@description('Globally unique new storage account name.')
param storageName string
@description('Globally unique new Azure Container Registry name.')
param registryName string
@description('New Container Apps environment name.')
param environmentName string
@description('New job name.')
param jobName string
@description('New dedicated user-assigned managed identity name.')
param identityName string
@description('New dedicated virtual network name.')
param vnetName string
@description('New Blob private endpoint name.')
param privateEndpointName string
@description('Ownership marker for the isolated workshop session.')
param sessionTag string
@description('Immutable image digest in the registry, built from infra/hq/.')
param imageDigest string = 'sha256:unset'
@description('Enable only after publishing the image and waiting for RBAC propagation.')
param deployJob bool = false
param location string = resourceGroup().location

var ownershipTags = {
  purpose: 'operation-save-christmas-grinch-hq'
  session: sessionTag
}

resource vnet 'Microsoft.Network/virtualNetworks@2023-09-01' = {
  name: vnetName
  location: location
  tags: ownershipTags
  properties: {
    addressSpace: { addressPrefixes: ['10.72.0.0/24'] }
    subnets: [
      {
        name: 'container-apps'
        properties: {
          addressPrefix: '10.72.0.0/27'
          delegations: [{
            name: 'container-apps'
            properties: { serviceName: 'Microsoft.App/environments' }
          }]
        }
      }
      {
        name: 'private-endpoints'
        properties: {
          addressPrefix: '10.72.0.32/27'
          privateEndpointNetworkPolicies: 'Disabled'
        }
      }
    ]
  }
}
resource appSubnet 'Microsoft.Network/virtualNetworks/subnets@2023-09-01' existing = {
  parent: vnet
  name: 'container-apps'
}
resource endpointSubnet 'Microsoft.Network/virtualNetworks/subnets@2023-09-01' existing = {
  parent: vnet
  name: 'private-endpoints'
}
resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: identityName
  location: location
  tags: ownershipTags
}
resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: storageName
  location: location
  tags: ownershipTags
  sku: { name: 'Standard_LRS' }
  kind: 'StorageV2'
  properties: {
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    publicNetworkAccess: 'Disabled'
  }
}
resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storage
  name: 'default'
}
resource plans 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'plans'
  properties: { publicAccess: 'None' }
}
resource blobZone 'Microsoft.Network/privateDnsZones@2020-06-01' = {
  name: 'privatelink.blob.${az.environment().suffixes.storage}'
  location: 'global'
  tags: ownershipTags
}
resource blobZoneLink 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2020-06-01' = {
  parent: blobZone
  name: 'workshop-vnet'
  location: 'global'
  properties: {
    registrationEnabled: false
    virtualNetwork: { id: vnet.id }
  }
}
resource blobEndpoint 'Microsoft.Network/privateEndpoints@2023-09-01' = {
  name: privateEndpointName
  location: location
  tags: ownershipTags
  properties: {
    subnet: { id: endpointSubnet.id }
    privateLinkServiceConnections: [{
      name: 'blob'
      properties: {
        privateLinkServiceId: storage.id
        groupIds: ['blob']
      }
    }]
  }
}
resource blobZoneGroup 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2023-09-01' = {
  parent: blobEndpoint
  name: 'blob'
  properties: {
    privateDnsZoneConfigs: [{
      name: 'blob'
      properties: { privateDnsZoneId: blobZone.id }
    }]
  }
}
resource storageRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(plans.id, identity.id, 'ba92f5b4-2d11-453d-a403-e96b0029c9fe')
  scope: plans
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'ba92f5b4-2d11-453d-a403-e96b0029c9fe')
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}
resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: registryName
  location: location
  tags: ownershipTags
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false }
}
resource registryRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(registry.id, identity.id, '7f951dda-4ed3-4680-a7ca-43fe172d538d')
  scope: registry
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '7f951dda-4ed3-4680-a7ca-43fe172d538d')
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}
resource environment 'Microsoft.App/managedEnvironments@2023-05-01' = {
  name: environmentName
  location: location
  tags: ownershipTags
  properties: {
    vnetConfiguration: {
      infrastructureSubnetId: appSubnet.id
      internal: false
    }
    workloadProfiles: [{
      name: 'Consumption'
      workloadProfileType: 'Consumption'
    }]
  }
}
resource job 'Microsoft.App/jobs@2023-05-01' = if (deployJob) {
  name: jobName
  location: location
  tags: ownershipTags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identity.id}': {} }
  }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 180
      replicaRetryLimit: 0
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: [{ server: registry.properties.loginServer, identity: identity.id }]
    }
    template: {
      containers: [{
        name: 'planner'
        image: '${registry.properties.loginServer}/grinch-hq@${imageDigest}'
        resources: { cpu: json('0.25'), memory: '0.5Gi' }
        env: [
          { name: 'STORAGE_ACCOUNT', value: storage.name }
          { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }
          { name: 'RUN_ID', value: 'unset' }
        ]
      }]
    }
  }
  dependsOn: [storageRole, registryRole, blobZoneLink, blobZoneGroup]
}

output registryLoginServer string = registry.properties.loginServer
output storageAccount string = storage.name
output jobIdentityId string = identity.id
output jobPrincipalId string = identity.properties.principalId
output plansContainerId string = plans.id
output blobPrivateEndpointId string = blobEndpoint.id
output virtualNetworkId string = vnet.id
