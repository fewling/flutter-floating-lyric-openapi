import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:floating_lyric_api/floating_lyric_api.dart';
import 'package:test/test.dart';

void main() {
  test('conditional reads expose a bodyless not-modified response', () async {
    final requestedValidators = <String?>[];
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    addTearDown(() => server.close(force: true));
    server.listen((request) async {
      requestedValidators.add(
        request.headers.value(HttpHeaders.ifNoneMatchHeader),
      );
      request.response.statusCode = HttpStatus.notModified;
      request.response.headers.set(HttpHeaders.etagHeader, '"snapshot-v1"');
      request.response.headers.set(HttpHeaders.cacheControlHeader, 'no-cache');
      request.response.headers.set('Configuration-Refresh-After', '120');
      await request.response.close();
    });
    final client = FloatingLyricApi(
      basePathOverride: 'http://127.0.0.1:${server.port}',
    );
    addTearDown(() => client.dio.close(force: true));

    final response = await client.getRuntimeConfigApi().getRuntimeConfig(
      ifNoneMatch: '"snapshot-v1"',
      validateStatus: (status) => status == 200 || status == 304,
    );

    expect(requestedValidators, ['"snapshot-v1"']);
    expect(response.statusCode, HttpStatus.notModified);
    expect(response.data, isNull);
    expect(response.headers.value(HttpHeaders.etagHeader), '"snapshot-v1"');
    expect(response.headers.value(HttpHeaders.cacheControlHeader), 'no-cache');
    expect(response.headers.value('configuration-refresh-after'), '120');
  });

  test(
    'reads revisioned configuration using the generated HTTP client',
    () async {
      final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      addTearDown(() => server.close(force: true));
      server.listen((request) async {
        expect(request.method, 'GET');
        expect(request.uri.path, '/v1/config');
        expect(request.headers.value(HttpHeaders.ifNoneMatchHeader), isNull);
        request.response.headers.contentType = ContentType.json;
        request.response.headers.set(HttpHeaders.etagHeader, '"snapshot-v1"');
        request.response.headers.set(
          HttpHeaders.cacheControlHeader,
          'no-cache',
        );
        request.response.headers.set('Configuration-Refresh-After', '60');
        request.response.write(
          jsonEncode({
            'schemaVersion': 1,
            'revision': 'local-synthetic-v1',
            'featureFlag': {
              'isAiTranslatorEnabled': false,
              'isLyricChoreographyEnabled': false,
              'aiTranslatorProviders': <Object>[],
            },
            'forceUpdateConfig': {
              'minimumVersionAndroid': '6.0.0',
              'forceUpdate': false,
              'changelog': 'Synthetic local configuration; no hosted services.',
            },
          }),
        );
        await request.response.close();
      });
      final client = FloatingLyricApi(
        basePathOverride: 'http://127.0.0.1:${server.port}',
      );
      addTearDown(() => client.dio.close(force: true));

      final response = await client.getRuntimeConfigApi().getRuntimeConfig();

      expect(response.statusCode, 200);
      expect(response.headers.value(HttpHeaders.etagHeader), '"snapshot-v1"');
      expect(
        response.headers.value(HttpHeaders.cacheControlHeader),
        'no-cache',
      );
      expect(response.headers.value('configuration-refresh-after'), '60');
      expect(response.data!.schemaVersion, 1);
      expect(response.data!.revision, 'local-synthetic-v1');
      expect(response.data!.featureFlag.isAiTranslatorEnabled, isFalse);
      expect(response.data!.featureFlag.aiTranslatorProviders, isEmpty);
      final ForceUpdateConfig? update = response.data!.forceUpdateConfig;
      expect(update!.forceUpdate, isFalse);
    },
  );

  test(
    'unavailable configuration fails and a later read can recover',
    () async {
      final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      addTearDown(() => server.close(force: true));
      var unavailable = true;
      final requestedValidators = <String?>[];
      server.listen((request) async {
        requestedValidators.add(
          request.headers.value(HttpHeaders.ifNoneMatchHeader),
        );
        request.response.headers.contentType = ContentType.json;
        if (unavailable) {
          request.response.statusCode = HttpStatus.serviceUnavailable;
          request.response.write(
            jsonEncode({
              'code': 'POLICY_UNAVAILABLE',
              'message': 'Runtime configuration is unavailable.',
            }),
          );
        } else {
          request.response.write(
            jsonEncode({
              'schemaVersion': 1,
              'revision': 'local-synthetic-v1',
              'featureFlag': {
                'isAiTranslatorEnabled': false,
                'aiTranslatorProviders': <Object>[],
              },
            }),
          );
        }
        await request.response.close();
      });
      final client = FloatingLyricApi(
        basePathOverride: 'http://127.0.0.1:${server.port}',
      );
      addTearDown(() => client.dio.close(force: true));
      final api = client.getRuntimeConfigApi();

      await expectLater(
        api.getRuntimeConfig(ifNoneMatch: '"snapshot-v1"'),
        throwsA(
          isA<DioException>().having(
            (error) => error.response?.statusCode,
            'status code',
            HttpStatus.serviceUnavailable,
          ),
        ),
      );
      unavailable = false;
      final recovered = await api.getRuntimeConfig();
      expect(requestedValidators, ['"snapshot-v1"', null]);
      expect(recovered.data!.revision, 'local-synthetic-v1');
      expect(recovered.data!.forceUpdateConfig, isNull);
      expect(recovered.data!.featureFlag.isAiTranslatorEnabled, isFalse);
    },
  );
}
