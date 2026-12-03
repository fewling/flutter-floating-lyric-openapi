param(
    [Parameter(Mandatory = $true)][string]$GeneratorJar,
    [Parameter(Mandatory = $true)][string]$OutputDirectory,
    [string]$JavaExecutable = 'java',
    [string]$DartExecutable = 'dart',
    [string]$PackageVersion
)

$ErrorActionPreference = 'Stop'
$sourceDirectory = Split-Path -Parent $PSScriptRoot
$targetDirectory = [IO.Path]::GetFullPath($OutputDirectory)
$previousVersion = '1.0.0'
$pubspecPath = Join-Path $targetDirectory 'pubspec.yaml'
if (Test-Path -LiteralPath $pubspecPath) {
    $previousVersion = [regex]::Match(
        [IO.File]::ReadAllText($pubspecPath), '(?m)^version:\s*(.+)$'
    ).Groups[1].Value.Trim()
}
if ($PackageVersion) { $previousVersion = $PackageVersion }

$expectedGeneratorVersion = (
    Get-Content -LiteralPath (Join-Path $sourceDirectory 'openapitools.json') -Raw |
        ConvertFrom-Json
).'generator-cli'.version
$actualGeneratorVersion = (& $JavaExecutable -jar $GeneratorJar version | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $actualGeneratorVersion -ne $expectedGeneratorVersion) {
    throw "Expected OpenAPI Generator $expectedGeneratorVersion; got $actualGeneratorVersion."
}
& $JavaExecutable -jar $GeneratorJar validate -i (Join-Path $sourceDirectory 'index.yaml')
if ($LASTEXITCODE -ne 0) { throw 'OpenAPI validation failed.' }
# Existing untracked SDK bookkeeping belongs to the checkout, not the schema.
# Preserve original bytes if generation overwrites these files.
$bookkeeping = @{}
foreach ($relativePath in @('.gitignore', '.openapi-generator-ignore', '.openapi-generator/FILES', '.openapi-generator/VERSION')) {
    $path = Join-Path $targetDirectory $relativePath
    if (Test-Path -LiteralPath $path) { $bookkeeping[$path] = [IO.File]::ReadAllBytes($path) }
}
try {
    & $JavaExecutable -jar $GeneratorJar generate `
        -i (Join-Path $sourceDirectory 'index.yaml') `
        -g dart-dio -c (Join-Path $sourceDirectory 'dart-generator-config.yaml') `
        -t (Join-Path $sourceDirectory 'templates/dart-dio') `
        -o $targetDirectory '--global-property=apiTests=false,modelTests=false'
    if ($LASTEXITCODE -ne 0) { throw 'Dart client generation failed.' }
} finally {
    foreach ($path in $bookkeeping.Keys) { [IO.File]::WriteAllBytes($path, $bookkeeping[$path]) }
}

# The existing CI applies this source-owned SDK constraint and release metadata
# after generation too. Never patch generated models/serialization code.
$pubspec = [IO.File]::ReadAllText($pubspecPath)
$pubspec = [regex]::Replace($pubspec, '(?m)^  sdk:.*$', '  sdk: ">=3.8.0 <4.0.0"')
$pubspec = [regex]::Replace($pubspec, '(?m)^version:.*$', "version: $previousVersion")
[IO.File]::WriteAllText($pubspecPath, $pubspec, [Text.UTF8Encoding]::new($false))
New-Item -ItemType Directory -Path (Join-Path $targetDirectory 'test') -Force | Out-Null
Copy-Item -Path (Join-Path $sourceDirectory 'verification/*.dart') `
    -Destination (Join-Path $targetDirectory 'test') -Force

Push-Location $targetDirectory
try {
    & $DartExecutable pub get
    if ($LASTEXITCODE -ne 0) { throw 'Generated dependency resolution failed.' }
    & $DartExecutable run build_runner build --delete-conflicting-outputs
    if ($LASTEXITCODE -ne 0) { throw 'Generated serialization build failed.' }
    # dart-dio currently imports documented error response models without using
    # them. Source-owned, repeatable analyzer fixes normalize generated output;
    # no generated model/DTO is hand-edited.
    & $DartExecutable fix --apply --code=unused_import
    if ($LASTEXITCODE -ne 0) { throw 'Generated import normalization failed.' }
    $publicReadSources = @(
        (Join-Path $targetDirectory 'lib/src/api/runtime_config_api.dart'),
        (Join-Path $targetDirectory 'lib/src/api/supporters_api.dart')
    ) + @(
        Get-ChildItem -LiteralPath (Join-Path $targetDirectory 'lib/src/model') `
            -Filter '*.dart' | Where-Object { $_.Name -match '^(runtime_config_|supporter|afdian_supporter|kofi_supporter)' } |
            ForEach-Object { $_.FullName }
    )
    & $DartExecutable format @publicReadSources
    if ($LASTEXITCODE -ne 0) { throw 'Generated public-read formatting failed.' }
    & node (Join-Path $sourceDirectory 'scripts/normalize-generated-markdown.mjs') $targetDirectory
    if ($LASTEXITCODE -ne 0) { throw 'Generated documentation normalization failed.' }
    & $DartExecutable test
    if ($LASTEXITCODE -ne 0) { throw 'Generated client tests failed.' }
    & $DartExecutable analyze
    if ($LASTEXITCODE -ne 0) { throw 'Generated client analysis failed.' }
} finally {
    Pop-Location
}
