import { existsSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const target = resolve(process.argv[2]);
const docs = join(target, 'doc');
const files = [join(target, 'README.md')];
if (existsSync(docs)) {
  files.push(...readdirSync(docs)
    .filter(name => /^(?:RuntimeConfig|Supporter|AfdianSupporter|KofiSupporter).*\.md$/.test(name))
    .map(name => join(docs, name)));
}
for (const file of files) {
  let text = readFileSync(file, 'utf8');
  const isSupporterDoc = /^(?:Supporter|AfdianSupporter|KofiSupporter).*\.md$/.test(file.split(/[\\/]/).at(-1));
  if (file === join(target, 'README.md') || file === join(docs, 'RuntimeConfigApi.md') || isSupporterDoc) {
    // The dart-dio Markdown template emits optional named parameters as
    // positional calls, and removes the quotes that are part of an entity-tag.
    text = text
      .replaceAll(/(?:import 'package:dio\/dio.dart';\r?\n)?import 'package:floating_lyric_api\/(?:api|floating_lyric_api).dart';/g,
        "import 'package:dio/dio.dart';\nimport 'package:floating_lyric_api/floating_lyric_api.dart';")
      .replace('final String ifNoneMatch = "snapshot-v1";',
        'final String ifNoneMatch = \'"snapshot-v1"\';')
      .replaceAll(/final response = (?:await )?api\.getRuntimeConfig\(ifNoneMatch\);/g,
        'final response = await api.getRuntimeConfig(\n' +
        '      ifNoneMatch: ifNoneMatch,\n' +
        '      validateStatus: (status) => status == 200 || status == 304,\n' +
        '    );')
      .replace('> SupportersResponseDTO getSupporters(limit, cursor, ifNoneMatch)',
        '> Future<Response<SupportersResponseDTO>> getSupporters({limit, cursor, ifNoneMatch, ...})')
      .replace('final String cursor = cursor_example;', 'final String? cursor = null;')
      .replace('final String ifNoneMatch = ifNoneMatch_example;', 'final String? ifNoneMatch = null;')
      .replaceAll(/final response = (?:await )?api\.getSupporters\(limit, cursor, ifNoneMatch\);/g,
        'final response = await api.getSupporters(\n' +
        '      limit: limit,\n' +
        '      cursor: cursor,\n' +
        '      ifNoneMatch: ifNoneMatch,\n' +
        '    );');
  }
  text = text.split(/\r?\n/)
    .map(line => line.trimEnd()).join('\n').trimEnd() + '\n';
  writeFileSync(file, text);
}
