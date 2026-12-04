# Local immutable configuration artifact, format 1

Draft implementation for #299 / #317; final owner review is pending. This is an
offline build/verification format and an explicitly local read adapter, not an
S3 publication, DynamoDB activation pointer, release authorization, emergency
control, or proof of a production rollout.

## Exact bytes and provenance

An artifact is UTF-8 JSON, at most 1,048,576 bytes. Its only root properties are
`formatVersion`, `source`, `schema`, and `configurationBase64`:

```json
{
  "formatVersion": 1,
  "source": {"commit": "<full Git object ID>", "path": "config/example.json", "sha256": "<source blob SHA-256>"},
  "schema": {"commit": "<full Git object ID>", "path": "dtos/runtime_config.yaml", "definition": "RuntimeConfigResponseDTO", "sha256": "<exported schema SHA-256>"},
  "configurationBase64": "<canonical padded base64 of the exact Git configuration blob>"
}
```

Object IDs are 40 or 64 lowercase hexadecimal characters. Digests are 64
lowercase hexadecimal characters. Paths are portable relative Git paths using
ASCII letters, digits, `.`, `_`, `-`, and `/`, with no empty, `.` or `..` segment.
Each nested object contains exactly the shown properties. Duplicate JSON keys,
non-finite numbers, trailing JSON data, unsupported format values, and malformed
base64 are rejected. The decoded configuration is at most 524,288 bytes.

Build inputs are explicit full Git commits and paths. Read blobs from those
objects, not dirty worktree files; provenance must identify the bytes actually
validated. No current timestamp, machine path, or random identifier enters the
artifact. Serialize its metadata with lexically sorted keys, compact separators,
ASCII escaping, and one LF. The configuration bytes themselves are preserved
exactly in base64, avoiding numeric rounding or a reserialization claim.

The artifact digest is SHA-256 of the complete artifact file, supplied externally
to verification. It is not a self-reported field. Build writes
`<artifact-sha256>.json` in the selected output directory using exclusive creation.
An identical existing file is reusable; different existing bytes are never
overwritten. This content-addressed local file is not an atomic activation store.

## Formal source-schema validation

Export the selected `RuntimeConfigResponseDTO` and its reachable local `$ref`
graph from the pinned contract Git commit to a self-contained JSON Schema
2020-12 document. Do not hand-maintain a second policy schema. Refuse remote refs,
escaping paths, cycles unsupported by this small exporter, duplicate YAML keys,
or incompatible schema dialect constructs. Preserve validation siblings of
`$ref` on the same parent that wraps the resolved reference in `allOf`, including
any existing `allOf` constraints. Do not isolate `unevaluatedProperties` or
`unevaluatedItems` in a separate sibling branch: those keywords must retain
access to the reference's evaluated-property/item annotations. See the
[JSON Schema object reference](https://json-schema.org/understanding-json-schema/reference/object#unevaluatedproperties).

The exported bytes use the same deterministic JSON serialization. Their digest
identifies the formal schema, not merely the OpenAPI entry document. Formal
instance validation uses the locked build-tool-only `jsonschema` validator;
PyYAML reads source YAML. Neither dependency enters Flutter or the JVM runtime.
Parse configuration numbers exactly: JSON integer-equivalent `1.0` / `1e0`
remain integers, while near-integer fractions do not round into acceptance.

The offline tool also enforces this reader's explicitly supported schema version
one and whole-string revision constraint. Conservative parser compatibility
limits reject numeric tokens longer than 1,000 literal characters, more than
500 nested containers, property names longer than 50,000 UTF-16 code units, and
unpaired Unicode surrogates. These include unknown additional policy properties.
The pinned Jackson runtime's number limit counts differently for some tokens:
for example, `1.` plus 999 zeros is accepted by its 1,000-number-length limit,
but exceeds the command's conservative 1,000-character limit. This is not a
claim that the offline command duplicates every future JVM compatibility rule.

The raw source may contain the existing local-only `pollAfterSeconds` control.
Absence means 300; a present value must be an exact integer from 30 through 300.
Remove only that root field from a copied public policy before formal validation.
These are the existing local fixture projection semantics, not new public DTOs.

Independent verification accepts the expected artifact digest, expected exported
schema digest, and local configuration/contract Git repositories. It checks the
exact artifact bytes, both pinned Git objects, source blob identity, regenerated
schema identity, and formal instance validity. It never trusts the envelope's
own provenance or schema assertion as sufficient evidence.

## Explicit local HTTP adapter

Within `local-fixture` only, an artifact option may select the file plus required
external expected artifact/schema digests. It must not ambiguously coexist with
the existing raw fixture-file option. Partial options fail closed. Other profiles
remain unavailable even if artifact properties are supplied.

Every read bounds and hashes the file, checks envelope/provenance shape, compares
the external expected digests, decodes and verifies the source bytes, then reuses
the existing runtime compatibility guard and polling projection. Runtime does
not gain a general JSON Schema validator or Git process dependency: full formal
schema/provenance verification belongs to the offline command. These local
properties are not a permissioned production release mechanism.

Git provenance here means the exact objects and blobs exist in the supplied
repositories. It does not establish commit-signature trust, an approved author,
an authorized CI workflow, or a production release allowlist.

The controller and public wire contract are unchanged. Provenance is never
published in policy JSON. ETags still hash exactly the served public policy;
artifact digests cover the separate complete stored artifact. Corrupt, missing,
incompatible, or mismatched artifacts return safe 503 without success headers;
repairing the exact expected artifact permits a later read on the same process.
The expected selection is fixed for this adapter's lifetime: live pointer
switching and independently authorized rollback remain future AWS work.
