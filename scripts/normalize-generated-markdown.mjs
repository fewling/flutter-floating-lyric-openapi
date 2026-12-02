import { existsSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const target = resolve(process.argv[2]);
const docs = join(target, 'doc');
const files = [join(target, 'README.md')];
if (existsSync(docs)) {
  files.push(...readdirSync(docs)
    .filter(name => /^RuntimeConfig.*\.md$/.test(name))
    .map(name => join(docs, name)));
}
for (const file of files) {
  const text = readFileSync(file, 'utf8').split(/\r?\n/)
    .map(line => line.trimEnd()).join('\n').trimEnd() + '\n';
  writeFileSync(file, text);
}
