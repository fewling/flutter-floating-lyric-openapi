param(
    [Parameter(Mandatory = $true)][string]$JavaExecutable,
    [Parameter(Mandatory = $true)][string]$GeneratorJar,
    [Parameter(Mandatory = $true)][string]$OutputDirectory
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$expectedVersion = '7.23.0'
$expectedJarSha256 = 'cb087e40001e31eb08ef6140dd5de10938dbeb89016a1fe0481eaa25cd569026'
$sourceRoot = [IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))
$specPath = Join-Path $sourceRoot 'contracts/private/identity-catalogue.openapi.yaml'
$configPath = Join-Path $sourceRoot 'private-identity-catalogue-generator-config.json'
$publicPinPath = Join-Path $sourceRoot 'openapitools.json'
$scriptPath = $PSCommandPath
$ownerId = 'floating-lyric/private-identity-catalogue-models/v1'
$ownerFileName = '.private-identity-catalogue-models.owner.json'
$modelPackage = 'com.floating.lyrics.identity.catalogue.generated'
$modelRelativeRoot = 'java/com/floating/lyrics/identity/catalogue/generated/'
$modelNames = @(
    'CatalogueManifest',
    'CatalogueSource',
    'CatalogueCustody',
    'AliasPolicyReference',
    'WriterCoverage',
    'CatalogueCoverage',
    'ManifestFile',
    'CohortCount',
    'EntityStateCount',
    'EvidenceProvenance',
    'BooleanEvidence',
    'TextEvidence',
    'TimestampEvidence',
    'CountEvidence',
    'IdentityReservationFile',
    'IdentityReservation',
    'ProviderSetEvidence',
    'ProviderIdentity',
    'AliasSetEvidence',
    'AliasClaim',
    'RecoveryChannelSetEvidence',
    'RecoveryChannel',
    'MigrationEvidence',
    'CohortAssessment',
    'AliasOwnershipFile',
    'AliasOwnership',
    'AliasOwner',
    'ProofReferenceFile',
    'ProofReference',
    'ProofConsumptionEvidence',
    'IssuerTarget'
)
$modelRelativePaths = @($modelNames | ForEach-Object { $modelRelativeRoot + $_ + '.java' })
$allowedRelativeFiles = @($modelRelativePaths) + @(
    '.openapi-generator/FILES',
    '.openapi-generator/VERSION',
    '.openapi-generator-ignore'
)
# Exact actual 7.23.0 native/Jackson3 model profile, not a namespace waiver.
$approvedImports = @(
    'java.util.ArrayList', 'java.util.Arrays', 'java.util.HashMap',
    'java.util.LinkedHashSet', 'java.util.List', 'java.util.Map',
    'java.util.Objects', 'java.util.Set',
    'com.fasterxml.jackson.annotation.JsonCreator',
    'com.fasterxml.jackson.annotation.JsonInclude',
    'com.fasterxml.jackson.annotation.JsonProperty',
    'com.fasterxml.jackson.annotation.JsonPropertyOrder',
    'com.fasterxml.jackson.annotation.JsonValue',
    'org.jspecify.annotations.Nullable',
    'tools.jackson.databind.annotation.JsonDeserialize'
) + @($modelNames | ForEach-Object { $modelPackage + '.' + $_ })
$aliasOwnerPath = $modelRelativeRoot + 'AliasOwner.java'
$setDeserializerPattern = '(?m)^\s*@JsonDeserialize\(as\s*=\s*LinkedHashSet\.class\)\s*\r?\n\s*@JsonProperty\(value\s*=\s*JSON_PROPERTY_CLAIM_REFS,\s*required\s*=\s*true\)\s*\r?\n\s*@JsonInclude\(value\s*=\s*JsonInclude\.Include\.ALWAYS\)\s*\r?\n\s*public\s+void\s+setClaimRefs\(Set<String>\s+claimRefs\)'

function Assert-NoReparsePath([string]$Path) {
    $current = $Path
    while ($current) {
        if (Test-Path -LiteralPath $current) {
            $item = Get-Item -LiteralPath $current -Force
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw "Reparse-point target/input ancestor is not admitted: $current"
            }
        }
        $parent = Split-Path -Parent $current
        if ($parent -eq $current) { break }
        $current = $parent
    }
}

function Require-AbsoluteFile([string]$Path, [string]$Label) {
    if ($Path -notmatch '^[A-Za-z]:[\\/]') {
        throw "$Label must be an explicit absolute local-drive file path."
    }
    $resolved = [IO.Path]::GetFullPath($Path)
    Assert-NoReparsePath $resolved
    if (-not (Test-Path -LiteralPath $resolved -PathType Leaf)) {
        throw "$Label does not exist."
    }
    return $resolved
}

function Get-FileBinding([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force
    return [ordered]@{
        bytes = $item.Length
        sha256 = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
    }
}

function Assert-NoRepositoryAncestor([string]$Path) {
    $current = $Path
    while ($current) {
        if (Test-Path -LiteralPath (Join-Path $current '.git')) {
            throw 'Output must be outside every Git checkout/worktree, not just outside this contract repository.'
        }
        $parent = Split-Path -Parent $current
        if ($parent -eq $current) { break }
        $current = $parent
    }
}

function Get-OutputFiles([string]$Root) {
    $pending = [Collections.Generic.Queue[string]]::new()
    $pending.Enqueue($Root)
    while ($pending.Count -gt 0) {
        foreach ($item in Get-ChildItem -LiteralPath ($pending.Dequeue()) -Force) {
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw 'Generated output contains a reparse point; retain it for review.'
            }
            if ($item.PSIsContainer) { $pending.Enqueue($item.FullName) }
            else { $item.FullName }
        }
    }
}

function Assert-InputsStable {
    foreach ($path in $inputPaths) {
        $actual = Get-FileBinding $path
        $expected = $inputBindings[$path]
        if ($actual.bytes -ne $expected.bytes -or $actual.sha256 -cne $expected.sha256) {
            throw "Source/tool input changed; no success claim is allowed: $path"
        }
    }
}

$javaPath = Require-AbsoluteFile $JavaExecutable 'JavaExecutable'
$jarPath = Require-AbsoluteFile $GeneratorJar 'GeneratorJar'
foreach ($path in @($specPath, $configPath, $publicPinPath, $scriptPath)) {
    $null = Require-AbsoluteFile $path 'Source input'
}
if ($OutputDirectory -notmatch '^[A-Za-z]:[\\/]') {
    throw 'OutputDirectory must be an explicit absolute local-drive path.'
}
$targetRoot = [IO.Path]::GetFullPath($OutputDirectory).TrimEnd([char[]]@('\', '/'))
if ($targetRoot -eq [IO.Path]::GetPathRoot($targetRoot).TrimEnd([char[]]@('\', '/')) -or
    $targetRoot.Equals($sourceRoot, [StringComparison]::OrdinalIgnoreCase) -or
    $targetRoot.StartsWith($sourceRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Output must be a fresh dedicated external root, not a drive or source directory.'
}
Assert-NoReparsePath $targetRoot
Assert-NoRepositoryAncestor $targetRoot
if (Test-Path -LiteralPath $targetRoot) {
    throw 'OutputDirectory must not exist, even if empty or previously owned. Choose a new root; nothing is overwritten or cleaned.'
}
$parentRoot = Split-Path -Parent $targetRoot
if (-not (Test-Path -LiteralPath $parentRoot -PathType Container)) {
    throw 'The explicit external parent directory must already exist.'
}

$inputPaths = @($specPath, $configPath, $publicPinPath, $scriptPath, $javaPath, $jarPath)
$inputBindings = @{}
foreach ($path in $inputPaths) { $inputBindings[$path] = Get-FileBinding $path }
if ($inputBindings[$jarPath].sha256 -cne $expectedJarSha256) {
    throw 'Generator JAR differs from the reviewed 7.23.0 binary.'
}
$publicPin = Get-Content -LiteralPath $publicPinPath -Raw | ConvertFrom-Json
if ($publicPin.'generator-cli'.version -cne $expectedVersion) {
    throw 'The repository generator version pin differs; do not silently change private generation.'
}
$configuration = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
$requiredConfiguration = @{
    library = 'native'; serializationLibrary = 'jackson'; useJackson3 = $true
    useJakartaEe = $true; useJspecify = $true; annotationLibrary = 'none'
    documentationProvider = 'none'; openApiNullable = $false
    useBeanValidation = $false; performBeanValidation = $false; supportUrlQuery = $false
    withXml = $false; parcelableModel = $false; serializableModel = $false
    useReflectionEqualsHashCode = $false; generateBuilders = $false
    hideGenerationTimestamp = $true; disallowAdditionalPropertiesIfNotPresent = $true
    failOnUnknownProperties = $true
    modelPackage = $modelPackage; sourceFolder = 'java'
}
foreach ($entry in $requiredConfiguration.GetEnumerator()) {
    $actual = $configuration.PSObject.Properties[$entry.Key]
    if ($null -eq $actual -or $null -eq $actual.Value -or
        $actual.Value.GetType() -ne $entry.Value.GetType() -or $actual.Value -cne $entry.Value) {
        throw "Private identity model configuration differs at $($entry.Key)."
    }
}
if (@($configuration.PSObject.Properties).Count -ne $requiredConfiguration.Count) {
    throw 'Unexpected private identity generator configuration property.'
}
# Source style is deliberately block YAML with local references only.
$sourceText = [IO.File]::ReadAllText($specPath)
foreach ($line in [IO.File]::ReadAllLines($specPath)) {
    if ($line -match '^\s*\$ref\s*:\s*(.+?)\s*$') {
        $reference = $Matches[1].Trim().Trim([char[]]@([char]39, [char]34))
        if (-not $reference.StartsWith('#/components/schemas/', [StringComparison]::Ordinal)) {
            throw 'Only in-document schema references are admitted; never fetch a remote schema.'
        }
    }
}
$declaredModels = @([regex]::Matches($sourceText, '(?m)^    ([A-Za-z][A-Za-z0-9]*):\s*$') |
    ForEach-Object { $_.Groups[1].Value })
if ($declaredModels.Count -ne $modelNames.Count -or
    @(Compare-Object -ReferenceObject $modelNames -DifferenceObject $declaredModels -CaseSensitive).Count -ne 0) {
    throw 'Declared private model set differs from the explicit generation allow-list.'
}
if ($sourceText -match '(?m)^\s+(oneOf|anyOf|allOf):') {
    throw 'This reviewed native profile does not admit composed/generic model generation.'
}

$actualVersion = (& $javaPath -jar $jarPath version | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $actualVersion -cne $expectedVersion) {
    throw 'Actual generator version differs from 7.23.0.'
}
& $javaPath -jar $jarPath validate -i $specPath
if ($LASTEXITCODE -ne 0) { throw 'Private identity OpenAPI validation failed.' }
Assert-InputsStable
Assert-NoReparsePath $targetRoot
Assert-NoRepositoryAncestor $targetRoot
if (Test-Path -LiteralPath $targetRoot) { throw 'Output appeared during validation; refuse it.' }
# No -Force and no recursive cleanup: an existing directory is never adopted.
New-Item -ItemType Directory -Path $targetRoot -ErrorAction Stop | Out-Null
$ownerPath = Join-Path $targetRoot $ownerFileName
$manifest = [ordered]@{
    owner = $ownerId
    outputDirectory = $targetRoot
    status = 'GENERATING'
    generatorVersion = $expectedVersion
    generatorJarSha256 = $expectedJarSha256
    modelPackage = $modelPackage
    modelCount = $modelNames.Count
    modelNames = $modelNames
    sourceInputs = @($inputPaths | ForEach-Object {
        [ordered]@{ path = $_; bytes = $inputBindings[$_].bytes; sha256 = $inputBindings[$_].sha256 }
    })
    files = @()
}
$utf8 = [Text.UTF8Encoding]::new($false)
[IO.File]::WriteAllText($ownerPath, ($manifest | ConvertTo-Json -Depth 8) + [Environment]::NewLine, $utf8)
# Colon-separated model selection is the documented CLI global-property format.
# Selecting models disables API/supporting artifacts; no client/helper/build is requested.
$selection = 'models=' + ($modelNames -join ':') + ',modelTests=false,modelDocs=false,apiTests=false,apiDocs=false'
& $javaPath -jar $jarPath generate -g java --library native -i $specPath -c $configPath -o $targetRoot --global-property $selection
if ($LASTEXITCODE -ne 0) {
    throw 'Generation failed. Retain the GENERATING ownership manifest and output; no cleanup, retry or fallback is performed.'
}
# Source-owned output formatting, before validation and ownership hashing. Never
# hand-edit copied DTOs: regenerate into a fresh root to apply this byte profile.
$strictUtf8 = [Text.UTF8Encoding]::new($false, $true)
foreach ($relative in $modelRelativePaths) {
    $modelPath = Join-Path $targetRoot $relative
    Assert-NoReparsePath $modelPath
    $modelText = [IO.File]::ReadAllText($modelPath, $strictUtf8).Replace("`r`n", "`n")
    if ($modelText.Contains("`r")) { throw 'Generated carrier contains an unsupported bare CR.' }
    # This profile emits ordinary Java strings, not text blocks. Refuse a new
    # text-block profile before changing whitespace that could be its content.
    if ($modelText.Contains('"""')) { throw 'Generated Java text blocks require a separate formatting-profile review.' }
    $modelText = [regex]::Replace($modelText, '[ \t]+(?=\n)', '')
    $modelText = $modelText.TrimEnd([char[]]@([char]10)) + [char]10
    [IO.File]::WriteAllText($modelPath, $modelText, $utf8)
}
$generatedFiles = @(Get-OutputFiles $targetRoot | Where-Object { $_ -cne $ownerPath })
$bindings = @()
foreach ($path in $generatedFiles) {
    $relative = $path.Substring($targetRoot.Length + 1).Replace('\', '/')
    if ($relative -cnotin $allowedRelativeFiles) {
        throw "Unexpected generated file; retain it without automatic deletion: $relative"
    }
    $binding = Get-FileBinding $path
    $bindings += [ordered]@{ path = $relative; bytes = $binding.bytes; sha256 = $binding.sha256 }
}
foreach ($relative in $modelRelativePaths) {
    $modelPath = Join-Path $targetRoot $relative
    if (-not (Test-Path -LiteralPath $modelPath -PathType Leaf)) {
        throw "Expected private identity carrier was not generated: $relative"
    }
    $model = [IO.File]::ReadAllText($modelPath)
    if ($model -notmatch '(?m)^package com\.floating\.lyrics\.identity\.catalogue\.generated;') {
        throw "Generated package differs: $relative"
    }
    foreach ($match in [regex]::Matches($model, '(?m)^import\s+([^;]+);')) {
        if ($match.Groups[1].Value -cnotin $approvedImports) {
            throw "Generated carrier needs an unapproved dependency/helper: $($match.Groups[1].Value)"
        }
    }
    $deserializeAnnotations = @([regex]::Matches($model, '@JsonDeserialize\b'))
    $classLiterals = @([regex]::Matches($model, '\b([A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*)\.class\b'))
    $withoutApprovedJacksonImport = $model -replace '(?m)^import tools\.jackson\.databind\.annotation\.JsonDeserialize;\s*\r?\n', ''
    if ($withoutApprovedJacksonImport -match '\btools\.jackson\.') {
        throw 'Fully-qualified/custom Jackson3 model APIs require a separate profile review.'
    }
    if ($relative -ceq $aliasOwnerPath) {
        if ($deserializeAnnotations.Count -ne 1 -or
            @([regex]::Matches($model, $setDeserializerPattern)).Count -ne 1 -or
            $classLiterals.Count -ne 1 -or $classLiterals[0].Groups[1].Value -cne 'LinkedHashSet') {
            throw 'Only AliasOwner.setClaimRefs(Set<String>) with JsonDeserialize(as = LinkedHashSet.class) is admitted.'
        }
    } elseif ($deserializeAnnotations.Count -ne 0 -or $classLiterals.Count -ne 0 -or
        $model -match '(?m)^import tools\.jackson\.databind\.annotation\.JsonDeserialize;') {
        throw 'Unexpected Jackson3 deserializer/class literal outside the reviewed AliasOwner setter.'
    }
}
Assert-InputsStable
$manifest.status = 'GENERATED'
$manifest.files = $bindings
[IO.File]::WriteAllText($ownerPath, ($manifest | ConvertTo-Json -Depth 8) + [Environment]::NewLine, $utf8)
Write-Output ('Generated exactly ' + $modelNames.Count + ' source-bound private identity carriers in ' + $targetRoot)
Write-Output 'This is not compiler/Jackson3/parser/semantic/authenticity/issuer acceptance. Root must verify those separately.'
