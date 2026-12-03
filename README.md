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

Generation is pinned to OpenAPI Generator **7.23.0**, the existing client's
generator version. Use a local official CLI JAR and the pinned Dart SDK:

```powershell
./scripts/generate-dart.ps1 -GeneratorJar /path/to/openapi-generator-cli-7.23.0.jar `
  -OutputDirectory /path/to/generated-client -DartExecutable /path/to/dart `
  -PackageVersion '0.0.8+8'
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
