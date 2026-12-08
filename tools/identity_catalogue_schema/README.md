# Private identity schema bundle exporter

This source-owned tool exports **schema source only**. It reads no user catalogue, performs no import/publisher/SDK operation and grants no authority. It introduces no runtime YAML dependency: use the existing `tools/config_artifact/pyproject.toml` and `uv.lock`/root-admitted tool environment with **PyYAML 6.0.4** and **jsonschema 4.26.0**. No installation or new lock is required.

## Fixed envelope

Output `identity-catalogue.schema-bundle.json` has exactly:

- `format: PRIVATE_IDENTITY_CATALOGUE_SCHEMA_BUNDLE`, `version: "1"`.
- `sourceSha256`: exact input YAML bytes; caller must provide the expected lowercase SHA256.
- `schemaDialect: https://json-schema.org/draft/2020-12/schema`.
- `parserLimits`: exact eight reviewed source limits.
- `documentRoots`: manifest → CatalogueManifest; identityReservations → IdentityReservationFile; aliasOwnership → AliasOwnershipFile; proofReferences → ProofReferenceFile.
- `definitions`: all 31 exact source schemas; source references remain `#/components/schemas/Name`.
- `semanticRules`: the exact normative source rule text.

There is **no default validation root**. This is a strict bundle envelope, not a standalone permissive JSON Schema. JVM callers must select one of the four fixed roots and resolve exact local references **only** in `definitions`. No schema/file/network fetch follows from a pointer.

The source/export subset supports closed object/type/required/properties; bounded arrays/items/`uniqueItems`; strings/enum/bounds/pattern; boolean; bounded integer with exact `format: int64`; and local refs. Only `description` and known `x-semantic-rules` are admitted annotations. Unknown validating keywords/types/formats/dialects/refs, recursive references, duplicate/merged/aliased YAML and malformed Unicode are refused. Timestamp semantic validity, evidence consistency, source authenticity and authorization remain separate backend checks. Enforce `uniqueItems` on the strict tree **before** generated Set conversion.

Canonical export encoding means compact sorted-key `json.dumps`, ASCII escapes, no NaN/float values, UTF-8 and one final LF. It is deterministic project encoding, **not RFC 8785/JCS**.

## Root-owned execution

Use the already admitted pinned Python executable, not a package install:

```text
<PINNED-PYTHON> tools/identity_catalogue_schema/export_schema.py --source <ABSOLUTE-YAML> --expected-source-sha256 <EXACT-SOURCE-SHA256> --output-directory <ABSENT-EXTERNAL-OUTPUT-ROOT>
<PINNED-PYTHON> -m unittest discover -s tools/identity_catalogue_schema/tests -p test_export_schema.py -v
```

The output root must not exist (even empty/previously owned), its explicit parent must exist, and no Git worktree/reparse ancestor is admitted. Ancestor-first no-follow lstat checks reject symlink mode and every Windows FILE_ATTRIBUTE_REPARSE_POINT flag, including tags that are neither symlinks nor junctions. Only the fresh leaf may be absent; a missing ancestor is rejected without descending through it. Failure retains any partial output for review; the tool never cleans/adopts another output root. Tests use the configured `TMPDIR` scratch root.

The export receipt binds actual source/exporter/bundle SHA256, actual written bytes, dependency/Python versions, model count, dialect, roots and limits, with status `EXPORTED_NOT_AUTHORITY`. No timestamp or output path is injected into deterministic receipt bytes; the root controller supplies its actual run/timing provenance separately. Receipt creation follows actual bundle readback and stable source/exporter checks.

Thirteen authored tests compare source/export graphs, actual fixtures, `uniqueItems`, deterministic written bytes/receipts, strict input/output controls and keyword/ref/dialect/limit/hash tampering. The Windows reparse-attribute regression is an explicit OS-metadata unit model, not an actual cloud mount or reparse creation. Their presence is not an execution claim. Root must record the actual test/CLI result and bind the bundle hash into the JVM resource/loader.
