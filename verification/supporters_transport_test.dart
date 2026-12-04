import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:floating_lyric_api/floating_lyric_api.dart';
import 'package:test/test.dart';

const revision =
    'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
const pageTag =
    '"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"';

Map<String, Object?> syntheticPage() => {
  'schemaVersion': 1,
  'revision': revision,
  'items': [
    {
      'platform': 'afdian',
      'userId': 'synthetic-afdian',
      'tier': '同好の應援',
      'rank': 4,
      'supporterSince': '2026-01-01T00:00:00.123456Z',
      'lastSupportAt': '2026-02-01T00:00:00+00:00',
      'active': false,
      'displayName': null,
      'avatarUrl': null,
    },
    {
      'platform': 'kofi',
      'id': 'synthetic-kofi',
      'supportedAt': '2026-03-01T00:00:00Z',
      'displayName': '',
      'avatarUrl': '',
    },
  ],
  'nextCursor': null,
};

Future<FloatingLyricApi> loopbackClient(
  Future<void> Function(HttpRequest request) respond,
) async {
  final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
  addTearDown(() => server.close(force: true));
  server.listen(respond);
  final client = FloatingLyricApi(
    basePathOverride: 'http://127.0.0.1:${server.port}',
  );
  addTearDown(() => client.dio.close(force: true));
  return client;
}

void main() {
  test(
    'public generated transport decodes both existing supporter variants',
    () async {
      final requests = <HttpRequest>[];
      final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      addTearDown(() => server.close(force: true));
      server.listen((request) async {
        requests.add(request);
        request.response.headers.contentType = ContentType.json;
        request.response.headers.set(HttpHeaders.etagHeader, pageTag);
        request.response.headers.set(
          HttpHeaders.cacheControlHeader,
          'no-cache',
        );
        request.response.headers.set('Supporters-Refresh-After', '120');
        request.response.write(jsonEncode(syntheticPage()));
        await request.response.close();
      });
      final client = FloatingLyricApi(
        basePathOverride: 'http://127.0.0.1:${server.port}',
      );
      addTearDown(() => client.dio.close(force: true));

      final response = await client.getSupportersApi().getSupporters();

      expect(requests.single.method, 'GET');
      expect(requests.single.uri.path, '/v1/supporters');
      expect(requests.single.uri.queryParameters, {'limit': '50'});
      expect(
        requests.single.headers.value(HttpHeaders.authorizationHeader),
        isNull,
      );
      expect(requests.single.headers.value('X-Api-Key'), isNull);
      expect(response.statusCode, HttpStatus.ok);
      expect(response.headers.value(HttpHeaders.etagHeader), pageTag);
      expect(
        response.headers.value(HttpHeaders.cacheControlHeader),
        'no-cache',
      );
      expect(response.headers.value('supporters-refresh-after'), '120');
      expect(response.data!.schemaVersion, 1);
      expect(response.data!.revision, revision);
      expect(response.data!.nextCursor, isNull);
      expect(response.data!.items, hasLength(2));
      expect(response.data!.items[0], isA<AfdianSupporterDTO>());
      expect(response.data!.items[1], isA<KofiSupporterDTO>());
      expect(response.data!.items[0].displayName, isNull);
      final afdian = response.data!.items[0].toJson();
      expect(afdian['platform'], 'afdian');
      expect(afdian['userId'], 'synthetic-afdian');
      expect(afdian.containsKey('id'), isFalse);
      expect(afdian['tier'], '同好の應援');
      expect(afdian['active'], isFalse);
      expect(afdian['supporterSince'], '2026-01-01T00:00:00.123456Z');
      expect(afdian['lastSupportAt'], '2026-02-01T00:00:00+00:00');
      final kofi = response.data!.items[1].toJson();
      expect(kofi['platform'], 'kofi');
      expect(kofi['id'], 'synthetic-kofi');
      expect(kofi.containsKey('userId'), isFalse);
      expect(kofi['displayName'], '');
      expect(kofi['supportedAt'], '2026-03-01T00:00:00Z');
    },
  );

  test(
    'conditional page request preserves opaque cursor and bodyless 304 headers',
    () async {
      final requests = <HttpRequest>[];
      final client = await loopbackClient((request) async {
        requests.add(request);
        request.response.statusCode = HttpStatus.notModified;
        request.response.headers.set(HttpHeaders.etagHeader, pageTag);
        request.response.headers.set(
          HttpHeaders.cacheControlHeader,
          'no-cache',
        );
        request.response.headers.set('Supporters-Refresh-After', '60');
        await request.response.close();
      });

      final response = await client.getSupportersApi().getSupporters(
        limit: 2,
        cursor: 'opaque+/=?',
        ifNoneMatch: 'W/$pageTag',
        validateStatus: (status) => status == 200 || status == 304,
      );

      expect(requests.single.uri.queryParameters, {
        'limit': '2',
        'cursor': 'opaque+/=?',
      });
      expect(
        requests.single.headers.value(HttpHeaders.ifNoneMatchHeader),
        'W/$pageTag',
      );
      expect(response.statusCode, HttpStatus.notModified);
      expect(response.data, isNull);
      expect(response.headers.value(HttpHeaders.etagHeader), pageTag);
      expect(
        response.headers.value(HttpHeaders.cacheControlHeader),
        'no-cache',
      );
      expect(response.headers.value('supporters-refresh-after'), '60');
    },
  );

  test(
    'unexpected 304 is not silently accepted without caller policy',
    () async {
      final client = await loopbackClient((request) async {
        request.response.statusCode = HttpStatus.notModified;
        await request.response.close();
      });

      await expectLater(
        client.getSupportersApi().getSupporters(),
        throwsA(
          isA<DioException>().having(
            (error) => error.response?.statusCode,
            'status',
            HttpStatus.notModified,
          ),
        ),
      );
    },
  );

  test(
    'caller follows opaque continuation through the actual generated query',
    () async {
      final requests = <HttpRequest>[];
      final client = await loopbackClient((request) async {
        requests.add(request);
        final fullPage = syntheticPage();
        final allItems = fullPage['items']! as List;
        fullPage['items'] = [allItems[requests.length - 1]];
        fullPage['nextCursor'] = requests.length == 1
            ? 'synthetic-opaque-token'
            : null;
        request.response.headers.contentType = ContentType.json;
        request.response.write(jsonEncode(fullPage));
        await request.response.close();
      });
      final api = client.getSupportersApi();

      final first = await api.getSupporters(limit: 1);
      final second = await api.getSupporters(
        limit: 1,
        cursor: first.data!.nextCursor,
      );

      expect(requests.map((request) => request.uri.queryParameters), [
        {'limit': '1'},
        {'limit': '1', 'cursor': 'synthetic-opaque-token'},
      ]);
      expect(first.data!.revision, revision);
      expect(second.data!.revision, revision);
      expect(first.data!.items.single, isA<AfdianSupporterDTO>());
      expect(second.data!.items.single, isA<KofiSupporterDTO>());
      expect(second.data!.nextCursor, isNull);
    },
  );

  test('valid empty public catalog is a real empty success', () async {
    final client = await loopbackClient((request) async {
      request.response.headers.contentType = ContentType.json;
      request.response.write(
        jsonEncode({...syntheticPage(), 'items': <Object>[]}),
      );
      await request.response.close();
    });

    final response = await client.getSupportersApi().getSupporters(limit: null);

    expect(response.statusCode, 200);
    expect(response.requestOptions.queryParameters, isEmpty);
    expect(response.data!.items, isEmpty);
    expect(response.data!.nextCursor, isNull);
    expect(response.data!.toJson()['nextCursor'], isNull);
    expect(response.data!.toJson().containsKey('nextCursor'), isTrue);
    final restored = SupportersResponseDTO.fromJson(
      jsonDecode(jsonEncode(response.data!.toJson())) as Map<String, dynamic>,
    );
    expect(restored.nextCursor, isNull);
    expect(restored.items, isEmpty);
  });

  test(
    'invalid cursor and unavailable catalog fail and a later read recovers',
    () async {
      final requests = <HttpRequest>[];
      final client = await loopbackClient((request) async {
        requests.add(request);
        request.response.headers.contentType = ContentType.json;
        if (requests.length == 1) {
          request.response.statusCode = HttpStatus.badRequest;
          request.response.write(
            jsonEncode({
              'code': 'INVALID_SUPPORTERS_REQUEST',
              'message': 'Invalid supporter request.',
            }),
          );
        } else if (requests.length == 2) {
          request.response.statusCode = HttpStatus.serviceUnavailable;
          request.response.write(
            jsonEncode({
              'code': 'SUPPORTERS_UNAVAILABLE',
              'message': 'Public supporters are unavailable.',
            }),
          );
        } else {
          request.response.write(jsonEncode(syntheticPage()));
        }
        await request.response.close();
      });
      final api = client.getSupportersApi();

      await expectLater(
        api.getSupporters(cursor: 'stale-cursor'),
        throwsA(
          isA<DioException>()
              .having((error) => error.response?.statusCode, 'status', 400)
              .having(
                (error) => (error.response?.data as Map?)?['code'],
                'code',
                'INVALID_SUPPORTERS_REQUEST',
              ),
        ),
      );
      await expectLater(
        api.getSupporters(ifNoneMatch: pageTag),
        throwsA(
          isA<DioException>()
              .having((error) => error.response?.statusCode, 'status', 503)
              .having(
                (error) => (error.response?.data as Map?)?['code'],
                'code',
                'SUPPORTERS_UNAVAILABLE',
              ),
        ),
      );
      final recovered = await api.getSupporters();

      expect(requests[0].uri.queryParameters['cursor'], 'stale-cursor');
      expect(requests[1].headers.value(HttpHeaders.ifNoneMatchHeader), pageTag);
      expect(requests[2].headers.value(HttpHeaders.ifNoneMatchHeader), isNull);
      expect(recovered.statusCode, 200);
      expect(recovered.data!.items, hasLength(2));
    },
  );

  test(
    'unknown private mixed or incomplete records fail the entire decoded page',
    () async {
      final invalidPages = <Map<String, Object?>>[];
      for (final change in [
        {'amount': '12.00'},
        {'id': 'mixed-provider-key'},
        {'platform': 'unknown'},
        {'active': 'false'},
      ]) {
        final page = syntheticPage();
        final items = page['items']! as List<Map<String, Object?>>;
        items[0] = <String, Object?>{...items[0], ...change};
        invalidPages.add(page);
      }
      final missing = syntheticPage();
      (missing['items']! as List)[0].remove('active');
      invalidPages.add(missing);
      invalidPages.add({...syntheticPage(), 'privateSource': 'not-public'});
      final missingCursor = syntheticPage()..remove('nextCursor');
      invalidPages.add(missingCursor);
      var attempt = 0;
      final client = await loopbackClient((request) async {
        request.response.headers.contentType = ContentType.json;
        request.response.write(jsonEncode(invalidPages[attempt++]));
        await request.response.close();
      });

      for (var index = 0; index < invalidPages.length; index++) {
        await expectLater(
          client.getSupportersApi().getSupporters(),
          throwsA(
            isA<DioException>()
                .having(
                  (error) => error.response?.statusCode,
                  'HTTP status',
                  200,
                )
                .having((error) => error.error, 'decode error', isNotNull),
          ),
        );
      }
      expect(attempt, invalidPages.length);
    },
  );

  test(
    'exact integral JSON numeric values and UTC wire text survive decode',
    () async {
      final page = syntheticPage();
      page['schemaVersion'] = 1.0;
      ((page['items']! as List)[0] as Map)['rank'] = 4.0;
      final client = await loopbackClient((request) async {
        request.response.headers.contentType = ContentType.json;
        request.response.write(jsonEncode(page));
        await request.response.close();
      });

      final response = await client.getSupportersApi().getSupporters();

      expect(response.data!.schemaVersion, 1);
      final afdian = response.data!.items.first as AfdianSupporterDTO;
      expect(afdian.rank, 4);
      expect(afdian.supporterSince, '2026-01-01T00:00:00.123456Z');
      expect(afdian.lastSupportAt, '2026-02-01T00:00:00+00:00');
    },
  );
}
