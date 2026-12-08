# Private identity catalogue source contract (#322)

**Source-only handoff. No generation, compilation, source tests, parser/runtime, export/import or issuer call was executed by this worker.** Root owns those runs. Fixtures are authored `SYNTHETIC_DRY_RUN` data, never provider output or real acceptance evidence.

## Ownership and boundaries

- [identity-catalogue.openapi.yaml](identity-catalogue.openapi.yaml) owns 31 concrete closed object schemas. `paths: {}`; public `index.yaml`, Dart output and Ko-fi contracts/templates are unchanged.
- [private config](../../private-identity-catalogue-generator-config.json) and [generator script](../../scripts/generate-private-identity-catalogue-models.ps1) select Java/native/Jackson3, package `com.floating.lyrics.identity.catalogue.generated`, source folder `java`.
- No `oneOf`/`anyOf`/`allOf`, generics, arbitrary metadata maps, physical PK/SK/GSI/TTL, importer, credential dumps, ordinary app UUID or production alias-normalization choice exists.
- DAT-001 inventory ordering still gates physical schema/import implementation. A synthetic label grants no exception. Real issuer/GATE-COST execution remains NO_GO under #299/#322.
- A model, actor reference, evidence locator, handling label or file hash authenticates nobody. No READY/allow flag exists. `RESTRICTED_AUTHORITATIVE` is a handling declaration, not authority.

## Documents and exact backend input interface

The operator receives one explicit manifest file under an owned input root:

1. Deserialize `CatalogueManifest` only after strict bounded parsing.
2. Verify its declared detached `ManifestFile` entries, then parse `IdentityReservationFile` for role `IDENTITY_RESERVATIONS` and `AliasOwnershipFile` for role `ALIAS_OWNERSHIP`.
3. Match exact schema version, handling label and catalogue revision across all documents. Both directory roles must occur; multiple files per role are permitted within declared limits. Reject duplicate/unsafe paths, unsupported roles, undeclared directory files (apart from the manifest itself), missing files and reparse/symlink traversal.
4. SHA256 and byteLength bind the complete actual detached bytes before parsing. They are not hashes of regenerated or canonicalized JSON. recordCount binds actual array contents; sums reconcile to the manifest.
5. Keep `ProofReferenceFile` separate. It is an audit/reference format, not a directory payload or server grant; it cannot appear in manifest roles. Passing it to any directory root parser must fail.

The directory graph is manifest → source/custody/policy/writer/coverage evidence → identity records → all canonical alias owners/claim references. An identity's `recordRevision` is an opaque logical directory record revision, not an invented Firebase version. Actual source revision/status evidence remains separately bound by source/provenance; absent authoritative source revision stays UNKNOWN.

## Strict parser and semantic validator contract

The source's `x-semantic-rules` are normative. Generated DTOs are only mutable transport carriers. They do not enforce these rules, actual evidence authenticity, allowed production field access or current authority. Strict tree/token checks occur before DTO construction; convert accepted DTOs into immutable domain values and defensive collections before use/caching.

Parser limits (local format safety limits, not inventory measurements or production capacity claims):

- Per file: 8,388,608 actual bytes; detached files combined: 16,777,216 bytes; JSON nesting: 32; each decoded string: at most 16,384 UTF-8 bytes, plus each schema's character limit.
- At most 128 declared directory files. Each identity/alias/proof file has at most 5,000 corresponding records. Inner arrays have their explicit schema bounds.
- Reject malformed UTF-8/Unicode scalars, duplicate JSON keys, trailing data, nulls, unknown fields/versions, scalar coercion, non-integer numeric tokens and over-limit input. Never truncate/drop records. UTC timestamps are String carriers; validate real calendar/time values and ordering, not regex alone.
- All references are local source schema references. Input manifests may not trigger URL/schema/remote-file fetches.

Evidence rules apply to every concrete `BooleanEvidence`, `TextEvidence`, `TimestampEvidence`, `CountEvidence`, collection evidence, `MigrationEvidence` and `ProofConsumptionEvidence`:

- KNOWN: `value` is present, non-null and exactly typed; `reasonCode` is absent. KNOWN false/zero/empty is explicitly present, not a missing field.
- UNKNOWN/UNAVAILABLE/NOT_APPLICABLE: `value` is absent and a bounded `reasonCode` is present.
- NOT_APPLICABLE additionally requires `NOT_APPLICABLE_BY_POLICY` and POLICY_RULE provenance. Other statuses may not use that reason.
- `provenance` is always a nonempty bounded list. It identifies evidence/attempt recording, not proof of operator authentication. Missing source revision, deleted history, providers, recovery contacts, counts or current writer coverage must not become absence.

Relationship checks are equally mandatory:

- Exact legacy UID and identity-local claimRef uniqueness. Preserve UID/provider-subject/raw-alias strings without trimming, case folding, Unicode normalization, UUID parsing or a guessed 28-character requirement.
- KNOWN canonical value requires KNOWN matching policy version. Do not invent production lowercase/Gmail dot/plus behavior. A synthetic exact-spelling candidate is not pool-policy approval.
- Recompute alias groups from every known claim. For each exact (version, canonical value), retain every distinct exact UID and all matching claimRefs/revisions. Reject unresolved, missing/extra or silently dropped relations. collision must be KNOWN and equal whether the distinct UID count exceeds one. One owner still reserves the alias; multiple owners never select a winner.
- Exactly one membership assessment/count for each of the nine cohort kinds; exactly seven migration-state aggregate entries. ALL is the actual identity total. The OTHER SIX are mutually exclusive, exhaustive buckets whose counts sum to ALL; never sum ALL again. Cohort counts may overlap. Non-KNOWN migration evidence belongs to UNKNOWN, not NOT_MIGRATED. Reconcile known counts with exact records/relations, not only matching totals.
- Membership KNOWN false maps to NOT_APPLICABLE; non-KNOWN maps to UNKNOWN_BLOCKED. KNOWN true maps to the source's kind-specific restrictive disposition. Reconcile membership with authoritative provider/status/alias/channel facts; absence of provider data alone is not anonymous proof. Conflicting/missing membership facts block rather than pick a permissive cohort.
- Preserve disabled/deleted/tombstone restrictions and unverified status. Anonymous stays local-only without silent registered ownership/paid access. Federated/linked requires the actual trusted provider-proof path. Stale/reassigned recovery ownership blocks; equal email/verified-flag metadata is not a recovery proof.

A structurally/semantically consistent synthetic dry-run is still not READY, authenticated, current or complete authority. Unknown ownership history/pagination/writers/required evidence cannot prove a fresh alias absent. Invalid/skipped/unreadable records must be reported and cannot produce partial-success publication. A complete known collision is retained and reported as blocked ownership for that alias, not discarded or merged.

## Proof references are not proof grants

`ProofReference` records an audit locator, exact UID, operation/category, intended issuer/pool/client/subject, catalogue/policy/status versions, issue/expiry observations, recorded consumption and idempotency references. It contains no raw password, recovery code, token, grant secret or allow flag. Even plausible timestamps/state and the claimed AUTHORIZED_OPERATOR category confer no authority.

A trusted service must independently authenticate the actor or verify authoritative legacy/retained-channel proof, check current restrictions/revision/context, explicitly check expiry and single-use consumption/replay, and reserve/activate one link intent according to #299. TTL deletion, metadata/reference possession, trigger source and submitted actorRef cannot replace those checks. Directory construction allocates no ordinary migrated UUID/account.

## Generation handoff, not executed here

Use only OpenAPI Generator **7.23.0**, reviewed JAR SHA256 `cb087e40001e31eb08ef6140dd5de10938dbeb89016a1fe0481eaa25cd569026`. Root supplies admitted absolute Java/JAR paths and an absent dedicated external output path. Its parent must exist. The script rejects any existing output (including an empty or previously owned directory), repository/worktree ancestor and reparse point. It never cleans, overwrites or adopts existing generator metadata.

The script validates exact config/source/model allow-lists, invokes the real pinned CLI only when root runs it, selects all 31 models with documented colon-separated selection, and permits only their package paths plus the three standard generator metadata files. It writes a source/tool/file-bound ownership manifest; incomplete output remains for review. It requests no API/client, build, helper, model test or documentation generation.

Expected imports are the exact enumerated Java utility/same-package/Jackson annotations/JSpecify profile, with fully qualified Jakarta Generated metadata. The only admitted Jackson3 model API is `tools.jackson.databind.annotation.JsonDeserialize`, exactly once on `AliasOwner.setClaimRefs(Set<String>)` as `@JsonDeserialize(as = LinkedHashSet.class)`. JsonSerialize, custom deserializers, other Jackson3 APIs/class literals and HTTP/Gson/nullable helpers are not admitted. The script checks usage, not just an import prefix. No generated DTO may be hand-edited. Actual javac/Jackson3 compatibility and unknown-field behavior still require root execution/readback; `failOnUnknownProperties=true` is not a substitute for strict parsing or semantic validation. [OpenAPI selective generation documentation](https://openapi-generator.tech/docs/globals/).

The actual g02 run generated all 31 models, then the earlier producer script rejected that intended Jackson3 annotation. Its m02 output remains GENERATING/unqualified and is preserved, not patched/promoted. This source correction admits only the observed setter profile. Root's fresh g03 generation/compilation remains the qualification path. Exact compilation dependencies are existing cached/locked `tools.jackson.core:jackson-databind:3.1.4`, `tools.jackson.core:jackson-core:3.1.4`, `com.fasterxml.jackson.core:jackson-annotations:2.21`, `org.jspecify:jspecify:1.0.0` and `jakarta.annotation:jakarta.annotation-api:3.0.0`; no runtime YAML dependency is introduced. The generated Set carrier can erase duplicate claimRefs during conversion: strict tree/token uniqueItems checks MUST happen first.

## Authored verification material

- [Source tests](../../verification/test_identity_catalogue_contract.py): six unexecuted methods cover private/closed schema graph, strict native profile, real detached fixture file hashes/lengths/shapes, exact collision UID preservation, proof-format separation and authored shape negatives. They use the repository's existing PyYAML/jsonschema dependencies.
- [Reserved directory](../../verification/identity_catalogue/fixtures/reserved/manifest.json): one retained synthetic password owner.
- [Collision directory](../../verification/identity_catalogue/fixtures/collision/manifest.json): two differently cased exact UIDs claim the same explicit synthetic canonical alias; neither is merged.
- [Proof references](../../verification/identity_catalogue/fixtures/proof-references.json): separate non-authorizing audit example with UNKNOWN issue/expiry/consumption.
- [Negative cases](../../verification/identity_catalogue/fixtures/negative-cases.json): SHAPE, SEMANTIC and AUTHORITY expectations, not fabricated execution results. The Python source suite exercises only SHAPE cases. Backend/root must exercise semantic/authority cases through the actual validator and rebind actual detached hashes for each mutation so an integrity error cannot hide the intended assertion.

Root must run schema/source checks, real generation and build/serialization checks, then the bounded backend parser/validator/operator/handler path. Those results are not preclaimed here. No installed/configured Cognito guard, effective IAM, actual recovery email, five-second timing, live inventory, DynamoDB layout/import or whole-issue completion follows.

## Root-owned verified source checkpoints

The worker-only handoff descriptions above are historical. Root subsequently ran
the actual pinned generator and JDK 25 compiler: **31 Java models, 74 class files,
generator exit 0, javac exit 0, and empty javac stdout/stderr**. Both original Jobs
drained normally, with stable admitted inputs and all original handles closed.
[The derived generation summary](../../verification/identity_catalogue/generation-g03.json)
binds the retained original terminal receipt; it is not fabricated provider output.

The current source/export suite passed **19 tests with zero failures/errors/skips**
and Ruff is clean. [The actual test receipt](../../verification/identity_catalogue/source-checks-e04.json)
binds the exact tested source, exporter, fixtures and generator/config bytes.
The Windows reparse regression first failed at a forbidden source-content read;
the fix checks ancestor-first `lstat` metadata, including any Windows reparse flag,
not only symlinks and junctions. That regression models OS metadata; it does not
claim that a real cloud mount was provisioned.

Root also executed the corrected exporter in a fresh output directory. It produced
the deterministic **45,519-byte** bundle, SHA256
`f68efeeda008b6cbc88f9742d67f838557941e306d5255a965e1c5ce24b78c5c`,
from source SHA256
`ba446a701dbe93e3a39688a892d82bb280a23807a97d8c53238ac1df0a952eec`.
The corrected-tool export receipt SHA256 is
`dc1288f64f9580a71e544625b2e494b9fa6e5e5b673a53deb5c8ed7ca2203410`.
Earlier failed launcher/profile and reparse-regression attempts remain retained;
they were not overwritten or promoted to success. These are source/tool checks,
not authenticated catalogue publication, configured issuer or timing acceptance.

### Current checkout-stable byte profile

Private paths now have explicit checkout attributes: source/tool text uses LF,
while detached fixtures and retained JSON records preserve their exact bytes.
The generation script owns UTF-8/LF/single-final-LF model formatting **before**
ownership hashing; no copied DTO was hand-edited. A fresh g04 generation and
strict compilation again produced **31 models and 74 class files** with both
original exits 0. [The current generation summary](../../verification/identity_catalogue/generation-g04.json)
binds that original receipt. Every model change from g03 was only this final-newline
profile. [The current source suite](../../verification/identity_catalogue/source-checks-p05.json)
again passed **19 tests, zero failures/errors/skips**, against the final source bytes.
Earlier summaries above retain their historical byte bindings.

The subsequent consumer whitespace check found trailing ASCII spaces emitted by
the native templates. The source pipeline now removes trailing horizontal
whitespace before hashing, and refuses an unreviewed Java text-block profile so
formatting cannot silently change multiline string content. Fresh
[g05 generation/compilation](../../verification/identity_catalogue/generation-g05.json)
again passed **31 Java / 74 classes**; every standalone classfile is byte-identical
to g04. No copied DTO was hand-edited and no whitespace check was disabled.
[The final formatter-source suite](../../verification/identity_catalogue/source-checks-p06.json)
passed **19 tests, zero failures/errors/skips**, against the updated source.
