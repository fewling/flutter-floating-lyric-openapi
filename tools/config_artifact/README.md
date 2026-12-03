# Offline configuration artifact command

This is the credential-independent build/verification foundation for #299/#317.
It does not publish to S3, activate a DynamoDB pointer, grant release permissions,
change emergency restrictions, or deploy anything. The [draft stored format](../../docs/configuration-artifact-v1.md)
defines exact bytes, provenance and local runtime-reader limitations. Final owner
review remains pending.

## Prepare the locked build tool

From the contract repository root, use Git, uv and Python 3.14:

```powershell
uv sync --project tools/config_artifact --locked --python 3.14
```

The project pins `jsonschema==4.26.0`, `PyYAML==6.0.4` and their transitive
dependencies in `uv.lock`. Installation may access public PyPI; subsequent
commands below run frozen/offline against the prepared environment. No Python
dependency is added to the generated SDK, Flutter app, JVM runtime or Lambda ZIP.

## Build and independently verify

The following PowerShell example uses the Spring repository's explicitly
synthetic fixture. Set the two repository paths and private output directory to
real local paths. `rev-parse HEAD` supplies a full commit; worktree modifications
are not read as release content.

```powershell
$configRepo = 'D:/path/to/spring'
$schemaRepo = 'D:/path/to/openapi'
$outputDirectory = 'D:/path/to/private/local-artifacts'
$configCommit = git -C $configRepo rev-parse HEAD
$schemaCommit = git -C $schemaRepo rev-parse HEAD

$built = uv run --project tools/config_artifact --frozen --offline `
  python tools/config_artifact/config_artifact.py build `
  --config-repo $configRepo --config-commit $configCommit `
  --config-path services/core/src/main/resources/local/runtime-config.json `
  --schema-repo $schemaRepo --schema-commit $schemaCommit `
  --output-dir $outputDirectory | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Configuration artifact build failed.' }

uv run --project tools/config_artifact --frozen --offline `
  python tools/config_artifact/config_artifact.py verify `
  --artifact $built.artifact --expected-sha256 $built.sha256 `
  --expected-schema-sha256 $built.schemaSha256 `
  --config-repo $configRepo --schema-repo $schemaRepo
if ($LASTEXITCODE -ne 0) { throw 'Configuration artifact verification failed.' }
```

Both successful commands emit one JSON object containing the absolute `artifact`
path, `sha256`, `schemaSha256`, and source/schema provenance. Validation failures
exit 1 with `{"error":"CONFIGURATION_ARTIFACT_REJECTED"}`; raw configuration,
Git diagnostics and instance-validation values are not printed. Ordinary argument
usage errors use argparse's help/exit 2.

For later consumption, obtain expected digests from the reviewed release receipt,
not the envelope's self-reported values. Verification checks the exact artifact,
the source Git blob, regenerated schema and formal instance validity. It is not a
signature, trusted Git-origin check or independently permissioned activation.

## Supported source/schema subset

- Source and schema commits must be literal full lowercase Git object IDs. Only
  regular Git blobs at portable relative paths are allowed; symbolic-link/tree
  entries and Git replacement objects are not substituted for the pinned input.
- The exporter resolves the current runtime DTO's reachable local JSON Pointer
  references. It rejects network references, escaping paths, recursive graphs,
  duplicate YAML keys/merges, anchors/base-URI changes, incompatible dialects and
  OpenAPI `nullable`/`discriminator` constructs. It is not a general OpenAPI-to-
  JSON-Schema converter. Schema floating-point YAML scalars are rejected rather
  than rounded during export; current policy schema bounds are integral.
- Instance validation is JSON Schema 2020-12 with exact Decimal-based integer
  semantics. Separate minimum runtime guards require schema version exactly 1,
  a whole-string revision match, and the existing 30–300-second polling control.
  A future schema must still be reviewed against the actual JVM reader; formal
  validity alone is not a blanket future-runtime compatibility guarantee.
- JSON parsing rejects duplicate keys, non-finite values, trailing data and lone
  surrogates. It bounds container depth to 500 (root container is depth 1), names
  to 50,000 UTF-16 code units, and numeric tokens to a conservative 1,000 lexical
  characters including signs, decimal points and exponent syntax. The numeric
  bound is stricter than Jackson's internal digit-count edge, not an exact mirror.
- Configuration bytes are bounded to 524,288; complete artifact bytes to
  1,048,576. Exact configuration bytes are preserved as canonical padded base64.
  A different existing content-addressed target is never overwritten.

## Verify the CLI seam

```powershell
uv run --project tools/config_artifact --frozen --offline `
  python -m unittest discover -s tools/config_artifact/tests -v
uv run --project tools/config_artifact --frozen --offline `
  python -m py_compile tools/config_artifact/config_artifact.py `
  tools/config_artifact/schema_export.py tools/config_artifact/tests/test_cli.py
```

Tests create isolated synthetic Git repositories and invoke the actual command.
They do not exercise AWS activation, a running Android app or a paid provider.
