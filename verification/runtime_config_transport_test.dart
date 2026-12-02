import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:floating_lyric_api/floating_lyric_api.dart';
import 'package:test/test.dart';

void main() {
  test(
    'reads revisioned configuration using the generated HTTP client',
    () async {
      final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      addTearDown(() => server.close(force: true));
      server.listen((request) async {
        expect(request.method, 'GET');
        expect(request.uri.path, '/v1/config');
        request.response.headers.contentType = ContentType.json;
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
      server.listen((request) async {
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
        api.getRuntimeConfig(),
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
      expect(recovered.data!.revision, 'local-synthetic-v1');
      expect(recovered.data!.forceUpdateConfig, isNull);
      expect(recovered.data!.featureFlag.isAiTranslatorEnabled, isFalse);
    },
  );
}
