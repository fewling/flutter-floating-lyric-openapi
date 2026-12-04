# Private Ko-fi contract generation (#337 draft)

This is a reversible synthetic-local source contract, not an adopted production
callback. It is separate from `index.yaml`, the public supporter read, existing
Dart/TypeScript generation, and Android. Do not add its operations/models to the
public entry point or hand-author/patch the generated Java wire DTO.

## Source and local boundary

- `contracts/private/kofi-ingress.openapi.yaml` owns the form transport, decoded
  `KofiWebhookPayload` wire names and 200/400/401/409/413/415/503 statuses.
- Draft route: `/internal/local/supporters/kofi`; only the exact
  `local-supporter-store` profile, literal loopback binding, explicit
  `local.supporters-kofi.enabled=true` and a server-held synthetic dummy token.
- Only one form-urlencoded `data` JSON string; no raw-JSON fallback. Raw form and
  decoded JSON are each at most 65,536 bytes. Strict UTF-8/duplicate/scalar guards,
  token admission, subscription classification and state rules remain adapter
  responsibilities; generated annotations are not runtime schema validation.
- Authenticated unsupported classes are ignored. Donation recognition requires
  explicit false subscription flags; missing/malformed/contradictory declarations
  fail closed. `kofi_transaction_id` is identity; `message_id` stays private.
- Preserve exact decoded JSON bytes for the raw digest, not DTO reserialization.
  Resolve matching receipts before date mapping/fallback-clock sampling. Supported
  ISO timestamps normalize to UTC; missing/invalid timestamp text uses the injected
  clock. The first durable mapping freezes the date; no broad JavaScript Date or
  provider chronology compatibility is promised.
- Only privacy-gated trimmed name, transaction id, mapped date and null avatar
  reach recognition. Never log/return the DTO, its generated `toString`, token or
  arbitrary additional provider fields. A 200 is receipt/ignore, not publication.

## Root-owned generation (not automatically executed)

Use the existing OpenAPI Generator **7.23.0** JAR:
`D:/personal_projects/aws-migration-299/toolchains/openapi-generator-cli-7.23.0.jar`
with SHA-256
`cb087e40001e31eb08ef6140dd5de10938dbeb89016a1fe0481eaa25cd569026`.

From this contract worktree, root can run after releasing its source/runtime lease:

```powershell
./scripts/generate-private-kofi-models.ps1 `
  -JavaExecutable 'D:/personal_projects/aws-migration-299/toolchains/jdk25/jdk-25.0.5.1+2/bin/java.exe' `
  -GeneratorJar 'D:/personal_projects/aws-migration-299/toolchains/openapi-generator-cli-7.23.0.jar' `
  -OutputDirectory 'D:/personal_projects/aws-migration-299/worktrees/supporter-kofi-ingress/services/core/src/generated'
```

`private-kofi-generator-config.json` selects Java/native/Jackson3, Jakarta and
JSpecify. `sourceFolder: java` yields
`java/com/floating/lyrics/core/supporters/generated/kofi/KofiWebhookPayload.java`.
Only that model is selected: no API/client/runtime helpers, Swagger, Bean Validation,
OpenAPI Nullable, XML, build descriptor or dependency installation. The current
backend already supplies Jackson 3.1.4, Jackson annotations 2.21, JSpecify 1.0.0
and Jakarta annotations 3.0.0; compilation/deserialization still require proof.

The wrapper validates absolute inputs, JAR bytes/version and the standalone spec.
It accepts a new/empty output root, or its own unedited manifest-bound inventory;
unexpected/non-owned output or reparse points fail. It never recursively deletes.
Generator bookkeeping and `.private-kofi-models.owner.json` are not runtime code.
Failed generation is retained for root review, without automatic cleanup/fallback.

Root owns actual generation, javac/Jackson3 roundtrip proof against current extracted
libraries, Gradle source-set wiring, tests, commits and publication. This document
does not certify that new seam, activate a route, contact a provider, resolve secrets,
add runtime dependencies, pass cloud/Android/owner gates or complete #299/#337.
