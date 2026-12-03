# Floating Lyric — OpenAPI contract

OpenAPI contract shared between the Floating Lyric app and its backend.

## Local runtime-configuration tracer

`GET /v1/config` returns `RuntimeConfigResponseDTO` with `schemaVersion`,
`revision`, the existing `FeatureFlag`, and optional existing `ForceUpdateConfig`.
An absent update configuration means none exists; a present one still requires
`minimumVersionAndroid`. `503 POLICY_UNAVAILABLE` is not a successful default.
The `local-synthetic-v1` revision is only a local rehearsal fixture, not evidence
of hosted configuration or authorization for paid work.

### Conditional reads

The operation accepts optional `If-None-Match` and returns `ETag` and
`Cache-Control: no-cache` on both `200` and bodyless `304` responses. The tag
identifies the entire selected representation, not just the release revision.
The server reads current authority before choosing `304`; unavailable authority
still produces `503 POLICY_UNAVAILABLE`.

The generated Dart method accepts `ifNoneMatch`. Its caller must explicitly
accept status `304` with `validateStatus` and associate the validator with a
previously validated online body. The method exposes `null` data on `304` and
does not supply or trust a cached body itself. The app keeps that association
in memory only; persisted configuration remains display-only and a new app
session performs an unconditional read. A conditional response is not paid-work
authorization. The comparison and bodyless response semantics follow
[HTTP Semantics, sections 13.1.2 and 15.4.5](https://www.rfc-editor.org/rfc/rfc9110.html#name-if-none-match).

### Server-directed polling

An optional `Configuration-Refresh-After` success-response header supplies one
decimal integer interval from 30 through 300 seconds. Keep `Cache-Control:
no-cache`: the interval is scheduling metadata, not policy freshness or spending
permission. It does not defer launch/resume or pre-paid-action reads. A trusted
bodyless 304 can update the interval while confirming the same policy bytes.

Missing, invalid, duplicate and out-of-range values on an otherwise accepted
200/trusted 304 use the existing 300-second default. Failed, malformed, untrusted,
superseded or closed responses cannot install a hint. The app keeps hints only
in memory, reschedules only changed effective foreground intervals, and does not
introduce a poller in the overlay isolate. A cached policy cannot restore a hint.
Older clients may ignore the header and older servers imply the default.

The generated SDK exposes raw headers on its existing `Response` wrapper; it
does not validate or schedule them. Source-owned transport tests exercise the
header on both 200 and bodyless 304. App/server tests own validation and timing.
The local backend's `pollAfterSeconds` control field is storage-only and is
removed before public policy serialization/ETag calculation; it is not a DTO
property or a completed immutable-release format.

### Offline immutable-artifact foundation

The source-owned [configuration artifact command](tools/config_artifact/README.md)
builds and independently verifies exact Git-pinned, formally schema-validated
local artifacts. Its [draft stored format](docs/configuration-artifact-v1.md) is
separate from public DTOs and ETags. This does not publish to S3, activate a
DynamoDB pointer or establish a production rollout; #317 remains open.

## Public supporter read (draft #299/#335 increment)

`GET /v1/supporters` is public and has no authentication requirement. Optional
`limit` is 1..100 (default 50); `cursor` is opaque, at most 4096 characters and
bound by the server to the complete catalog revision, limit and next offset.
Invalid/stale/mismatched cursors return 400, not a partial success.

`SupportersResponseDTO` requires `schemaVersion: 1`, lowercase full-catalog
SHA256 `revision`, `items`, and explicitly nullable `nextCursor`. `items` retain
the existing `platform: afdian | kofi` union: Afdian uses `userId`, exact tier,
signed-64-bit rank, UTC `supporterSince`/`lastSupportAt`, explicit `active`, and
optional/null names/avatar; Ko-fi uses `id`, UTC `supportedAt`, and the same
optional/null names/avatar. Empty names and lapsed Afdian records remain valid.
There are no amounts, currencies, private events, emails, application UUIDs,
credentials or source paths; all new public object schemas reject unknown keys.

The complete catalog orders Afdian then Ko-fi, with Afdian rank and
`supporterSince` descending, Ko-fi `supportedAt` descending, and exact provider
keys ascending only to break ties. A page's strong ETag hashes its exact bytes,
including cursor. Both 200 and bodyless 304 use `Cache-Control: no-cache`.
`If-None-Match` uses normal weak GET comparison. Current unavailable/malformed
authority returns 503 even when an old validator matches; a valid empty catalog
is 200. Never promote a disk display cache to a validated online page.

Optional `Supporters-Refresh-After` is one integer 30..300 seconds, default 300.
It only schedules foreground refresh, not freshness, payment or identity.
Invalid/duplicate hints use 300 only on an accepted 200 or request-specific
trusted 304; errors or stale/closed requests cannot install a hint. Validators
and polling authority are session-local, not persisted in a display cache.

The generated API is `getSupportersApi().getSupporters(limit:, cursor:,
ifNoneMatch:, validateStatus:)`. Like the existing configuration API, it exposes
raw response headers and null body on accepted 304; callers explicitly accept
304 and own request-specific validation, complete-pagination bounds and atomic
last-good replacement. The generated models do not replace schema/business
validation. UTC instants remain **String** values until the app validates a real
calendar, `Z` or `+00:00`, and at most six fractional digits before conversion.
Exact integral JSON numbers such as `1.0` are valid; fractional, string, boolean
or out-of-range rank values must not be coerced.

### Source-owned union generation

The pinned `dart-dio`/`json_serializable` generator flattens `oneOf` into a model
requiring both platforms' keys. The scoped template under `templates/dart-dio`
keeps the canonical `oneOf`/`platform` discriminator and emits abstract
`SupporterDTO.fromJson` dispatch to `AfdianSupporterDTO` or `KofiSupporterDTO`.
Both implement `SupporterDTO.toJson`, `displayName`, and `avatarUrl`; no wire
field is renamed. Only vendor-marked supporter models receive the union,
strict unknown-key, and UTC-string handling. Existing configuration DTO
generation and transport behavior are unchanged. The new schemas are direct
components to avoid this generator's external nested-discriminator ref bug.

Source verification uses an actual JSON Schema validator with its optional
RFC3339 checker explicitly enabled (absence is a tooling error):

```powershell
python -m pip install -r verification/requirements-supporters.txt
python -m unittest discover -s verification -p test_supporters_contract.py -v
```

This is a draft local synthetic public-read foundation, not hosted provider,
AWS persistence/inbox/writer, migration, Android or production acceptance.

## Pinned Dart generation

Generation is pinned to OpenAPI Generator **7.23.0**, the existing client's
generator version. Use a local official CLI JAR and the pinned Dart SDK:

```powershell
./scripts/generate-dart.ps1 -GeneratorJar /path/to/openapi-generator-cli-7.23.0.jar `
  -OutputDirectory /path/to/generated-client -DartExecutable /path/to/dart `
  -PackageVersion '0.0.10+10'
```

The script validates the source, generates the client, applies the existing
source-owned SDK/release metadata policy, runs `build_runner`, normalizes unused
generated error imports with `dart fix`, and runs the public HTTP transport tests
and analysis. No generated DTO/serialization file is hand-edited. Tests live in
`verification/` here and are copied into the generated package by local/CI
generation. Java, Dart and Node must be available locally; no global npm install
is required. This command does not push, publish, deploy or contact Firebase/AWS.

## Part of the Floating Lyric system

This repo is one of several that make up Floating Lyric:

- 📱 App — [flutter-floating-lyric](https://github.com/fewling/flutter-floating-lyric)
- 🌐 Landing — [floating-lyric-web](https://github.com/fewling/floating-lyric-web)
- 🔥 Firebase backend — [flutter-floating-lyric-firebase-cloud-function](https://github.com/fewling/flutter-floating-lyric-firebase-cloud-function)
- 🌱 Spring Boot backend — [floating-lyric-spring-boot](https://github.com/fewling/floating-lyric-spring-boot)
- 📄 API contract — [flutter-floating-lyric-openapi](https://github.com/fewling/flutter-floating-lyric-openapi)  ← this repo
- 📦 Generated DTOs — [flutter-floating-lyric-pkg-generated-openapi](https://github.com/fewling/flutter-floating-lyric-pkg-generated-openapi)

📋 Work across all repos is tracked on the [Floating Lyric — Product board](https://github.com/users/fewling/projects/2).
