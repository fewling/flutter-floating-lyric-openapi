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
$specPath = Join-Path $sourceRoot 'contracts/private/kofi-ingress.openapi.yaml'
$configPath = Join-Path $sourceRoot 'private-kofi-generator-config.json'
$modelRelativePath = 'java/com/floating/lyrics/core/supporters/generated/kofi/KofiWebhookPayload.java'
$ownerFileName = '.private-kofi-models.owner.json'
$ownerId = 'floating-lyric/private-kofi-models/v1'
$allowedRelativeFiles = @(
    $modelRelativePath,
    '.openapi-generator/FILES',
    '.openapi-generator/VERSION',
    '.openapi-generator-ignore'
)

function Assert-NoReparsePath([string]$Path) {
    $current = $Path
    while ($current) {
        if (Test-Path -LiteralPath $current) {
            $item = Get-Item -LiteralPath $current -Force
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw "Reparse-point paths are not generation targets/inputs: $current"
            }
        }
        $parent = Split-Path -Parent $current
        if ($parent -eq $current) { break }
        $current = $parent
    }
}

function Require-AbsoluteFile([string]$Path, [string]$Label) {
    if ($Path -notmatch '^[A-Za-z]:[\\/]') { throw "$Label must be an explicit absolute local-drive file path." }
    $resolved = [IO.Path]::GetFullPath($Path)
    Assert-NoReparsePath $resolved
    if (-not (Test-Path -LiteralPath $resolved -PathType Leaf)) { throw "$Label does not exist." }
    return $resolved
}

function Get-FileBinding([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force
    return [ordered]@{
        bytes = $item.Length
        sha256 = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
    }
}

function Get-OutputFiles([string]$Root) {
    $pending = [Collections.Generic.Queue[string]]::new()
    $pending.Enqueue($Root)
    while ($pending.Count -gt 0) {
        foreach ($item in Get-ChildItem -LiteralPath ($pending.Dequeue()) -Force) {
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw 'Generated output must not contain reparse points.'
            }
            if ($item.PSIsContainer) { $pending.Enqueue($item.FullName) }
            else { $item.FullName }
        }
    }
}

function Get-RelativeOutputPath([string]$Path) {
    return $Path.Substring($targetRoot.Length + 1).Replace('\', '/')
}

$javaPath = Require-AbsoluteFile $JavaExecutable 'JavaExecutable'
$jarPath = Require-AbsoluteFile $GeneratorJar 'GeneratorJar'
if ($OutputDirectory -notmatch '^[A-Za-z]:[\\/]') {
    throw 'OutputDirectory must be an explicit absolute owned directory.'
}
$targetRoot = [IO.Path]::GetFullPath($OutputDirectory).TrimEnd([char[]]@('\', '/'))
if ($targetRoot -eq [IO.Path]::GetPathRoot($targetRoot).TrimEnd([char[]]@('\', '/')) -or
    $targetRoot.Equals($sourceRoot, [StringComparison]::OrdinalIgnoreCase) -or
    $targetRoot.StartsWith($sourceRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Output must be a dedicated external generated-source root, not a drive or contract-source directory.'
}
Assert-NoReparsePath $targetRoot
if ((Test-Path -LiteralPath $targetRoot) -and -not (Test-Path -LiteralPath $targetRoot -PathType Container)) {
    throw 'OutputDirectory is not a directory.'
}
$jarBinding = Get-FileBinding $jarPath
if ($jarBinding.sha256 -ne $expectedJarSha256) { throw 'Generator JAR SHA-256 differs from the reviewed 7.23.0 binary.' }
$sourceVersion = (Get-Content -LiteralPath (Join-Path $sourceRoot 'openapitools.json') -Raw | ConvertFrom-Json).'generator-cli'.version
if ($sourceVersion -ne $expectedVersion) { throw 'Public generator version pin differs; review this private seam explicitly.' }
$specBinding = Get-FileBinding $specPath
$configBinding = Get-FileBinding $configPath
$configuration = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
$requiredConfiguration = @{
    library = 'native'; serializationLibrary = 'jackson'; useJackson3 = $true
    useJakartaEe = $true; useJspecify = $true; annotationLibrary = 'none'
    documentationProvider = 'none'; openApiNullable = $false
    useBeanValidation = $false; performBeanValidation = $false; supportUrlQuery = $false
    withXml = $false; parcelableModel = $false; serializableModel = $false
    useReflectionEqualsHashCode = $false; generateBuilders = $false
    hideGenerationTimestamp = $true; disallowAdditionalPropertiesIfNotPresent = $false
    failOnUnknownProperties = $false
    modelPackage = 'com.floating.lyrics.core.supporters.generated.kofi'; sourceFolder = 'java'
}
foreach ($entry in $requiredConfiguration.GetEnumerator()) {
    $actual = $configuration.PSObject.Properties[$entry.Key]
    if ($null -eq $actual -or $actual.Value.GetType() -ne $entry.Value.GetType() -or $actual.Value -ne $entry.Value) {
        throw "Private model configuration differs at $($entry.Key)."
    }
}
if (@($configuration.PSObject.Properties).Count -ne $requiredConfiguration.Count) {
    throw 'Unexpected private generator configuration property.'
}
# This standalone contract permits only in-document references: never fetch a schema.
foreach ($line in [IO.File]::ReadAllLines($specPath)) {
    if ($line -match '^\s*\$ref\s*:\s*(.+?)\s*$') {
        $reference = $Matches[1].Trim().Trim([char[]]@([char]39, [char]34))
        if (-not $reference.StartsWith('#/', [StringComparison]::Ordinal)) {
            throw 'Only local JSON Pointer references are allowed in the private source.'
        }
    }
}

$ownerPath = Join-Path $targetRoot $ownerFileName
$previousFiles = @()
if (Test-Path -LiteralPath $targetRoot) {
    $children = @(Get-ChildItem -LiteralPath $targetRoot -Force)
    if ($children.Count -gt 0) {
        if (-not (Test-Path -LiteralPath $ownerPath -PathType Leaf)) { throw 'Refusing a nonempty output root without its exact ownership manifest.' }
        $owner = Get-Content -LiteralPath $ownerPath -Raw | ConvertFrom-Json
        if ($owner.owner -ne $ownerId -or $owner.outputDirectory -ne $targetRoot -or $owner.status -ne 'GENERATED') {
            throw 'Output ownership/status differs; retain it for explicit review, not automatic repair.'
        }
        $previousFiles = @(Get-OutputFiles $targetRoot | Where-Object { $_ -ne $ownerPath })
        $recorded = @($owner.files)
        if ($previousFiles.Count -ne $recorded.Count) { throw 'Owned output inventory changed.' }
        foreach ($path in $previousFiles) {
            $relative = Get-RelativeOutputPath $path
            $records = @($recorded | Where-Object { $_.path -ceq $relative })
            $binding = Get-FileBinding $path
            if ($relative -cnotin $allowedRelativeFiles -or $records.Count -ne 1 -or
                $records[0].bytes -ne $binding.bytes -or $records[0].sha256 -cne $binding.sha256) {
                throw "Refusing unexpected or edited generated output: $relative"
            }
        }
    }
}

$actualVersion = (& $javaPath -jar $jarPath version | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $actualVersion -ne $expectedVersion) { throw 'Actual generator version does not match 7.23.0.' }
& $javaPath -jar $jarPath validate -i $specPath
if ($LASTEXITCODE -ne 0) { throw 'Private OpenAPI source validation failed.' }
if ((Get-FileBinding $specPath).sha256 -ne $specBinding.sha256 -or
    (Get-FileBinding $configPath).sha256 -ne $configBinding.sha256) { throw 'Private source changed during validation.' }
if (-not (Test-Path -LiteralPath $targetRoot)) { New-Item -ItemType Directory -Path $targetRoot | Out-Null }
$manifest = [ordered]@{
    owner = $ownerId; outputDirectory = $targetRoot; status = 'GENERATING'
    generatorVersion = $expectedVersion; generatorJarSha256 = $expectedJarSha256
    specSha256 = $specBinding.sha256; configSha256 = $configBinding.sha256; files = @()
}
$utf8 = [Text.UTF8Encoding]::new($false)
[IO.File]::WriteAllText($ownerPath, ($manifest | ConvertTo-Json -Depth 8) + [Environment]::NewLine, $utf8)
# Selecting only this model disables API/supporting-file generation. No client,
# build descriptor, runtime helper, tests or model documentation is requested.
& $javaPath -jar $jarPath generate -g java --library native -i $specPath -c $configPath -o $targetRoot `
    --global-property 'models=KofiWebhookPayload,modelTests=false,modelDocs=false,apiTests=false,apiDocs=false'
if ($LASTEXITCODE -ne 0) { throw 'Private model generation failed; retain the owned output for review. No cleanup or fallback is performed.' }
$generatedFiles = @(Get-OutputFiles $targetRoot | Where-Object { $_ -ne $ownerPath })
$bindings = @()
foreach ($path in $generatedFiles) {
    $relative = Get-RelativeOutputPath $path
    if ($relative -cnotin $allowedRelativeFiles) { throw "Unexpected generated file; no automatic deletion: $relative" }
    $binding = Get-FileBinding $path
    $bindings += [ordered]@{ path = $relative; bytes = $binding.bytes; sha256 = $binding.sha256 }
}
$modelPath = Join-Path $targetRoot $modelRelativePath
if (-not (Test-Path -LiteralPath $modelPath -PathType Leaf)) { throw 'The one expected Java model was not generated.' }
$model = [IO.File]::ReadAllText($modelPath)
if ($model -notmatch '(?m)^package com\.floating\.lyrics\.core\.supporters\.generated\.kofi;') { throw 'Generated package differs.' }
foreach ($match in [regex]::Matches($model, '(?m)^import\s+([^;]+);')) {
    if ($match.Groups[1].Value -notmatch '^(java\.|com\.fasterxml\.jackson\.annotation\.|org\.jspecify\.annotations\.|jakarta\.annotation\.)') {
        throw "Generated model needs an unapproved dependency/helper: $($match.Groups[1].Value)"
    }
}
if ((Get-FileBinding $specPath).sha256 -ne $specBinding.sha256 -or
    (Get-FileBinding $configPath).sha256 -ne $configBinding.sha256 -or
    (Get-FileBinding $jarPath).sha256 -ne $expectedJarSha256) { throw 'Generator/source bytes changed during generation.' }
$manifest.status = 'GENERATED'
$manifest.files = $bindings
[IO.File]::WriteAllText($ownerPath, ($manifest | ConvertTo-Json -Depth 8) + [Environment]::NewLine, $utf8)
Write-Output ('Generated exactly KofiWebhookPayload using source-bound Java/native/Jackson3 models only: ' + $modelPath)
Write-Output 'This does not establish javac/Jackson3 compatibility, route enablement, provider authenticity or acceptance; root must verify those separately.'
