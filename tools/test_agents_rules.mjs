import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import {
  draftLibraries, parseBlock, parsePreferredLibraries, readTemplate, run, upsertBlock, validateLibraries,
} from '../speckit-auto/scripts/agents-rules.mjs';

const helper = fileURLToPath(new URL('../speckit-auto/scripts/agents-rules.mjs', import.meta.url));
const template = readTemplate();
const read = (file) => fs.readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');

function repo(files = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'agents rules $(x) '));
  for (const [name, text] of Object.entries(files)) {
    fs.mkdirSync(path.dirname(path.join(dir, name)), { recursive: true });
    fs.writeFileSync(path.join(dir, name), text);
  }
  return dir;
}
const agents = (dir) => fs.readFileSync(path.join(dir, 'AGENTS.md'), 'utf8');
const cli = (...args) => spawnSync(process.execPath, [helper, ...args], { encoding: 'utf8' });

test('template is one versioned block', () => {
  assert.equal(template.version, 1);
  assert.match(template.block, /^<!-- speckit-auto:coding-rules:start v1 -->\n/);
  assert.match(template.block, /\n<!-- speckit-auto:coding-rules:end -->$/);
  assert.match(template.block, /Reuse first/);
  assert.match(template.block, /No new dependency without approval/);
});

test('creates AGENTS.md when it is missing', () => {
  const dir = repo();
  const report = run({ repo: dir });
  assert.equal(report.action, 'created');
  assert.equal(report.changed, true);
  assert.equal(report.status, 'none');
  assert.equal(agents(dir), `# AGENTS.md\n\n${template.block}\n`);
});

test('appends without trimming existing content', () => {
  const original = '# Project\n\nUse pnpm.\n\n\n';
  const dir = repo({ 'AGENTS.md': original });
  assert.equal(run({ repo: dir }).action, 'appended');
  assert.equal(agents(dir), `${original}${template.block}\n`);
});

test('a second run changes nothing', () => {
  const dir = repo({ 'AGENTS.md': '# Project\n' });
  run({ repo: dir });
  const before = agents(dir);
  const report = run({ repo: dir });
  assert.equal(report.action, 'unchanged');
  assert.equal(report.changed, false);
  assert.equal(report.status, 'valid');
  assert.equal(report.supported, true);
  assert.deepEqual(report.preferred_libraries, []);
  assert.equal(agents(dir), before);
});

test('replaces only the block when it is older or was edited', () => {
  const old = '<!-- speckit-auto:coding-rules:start v0 -->\nold rules\n<!-- speckit-auto:coding-rules:end -->';
  const dir = repo({ 'AGENTS.md': `# Top\n\n${old}\n\n## Preferred libraries\n\n| Dates | date-fns |\n` });
  const report = run({ repo: dir });
  assert.equal(report.action, 'updated');
  assert.equal(report.previous_version, 0);
  assert.equal(report.status, 'unsupported');
  assert.equal(agents(dir), `# Top\n\n${template.block}\n\n## Preferred libraries\n\n| Dates | date-fns |\n`);

  const edited = agents(dir).replace('Reuse first', 'Reuse never');
  fs.writeFileSync(path.join(dir, 'AGENTS.md'), edited);
  assert.equal(run({ repo: dir }).action, 'updated');
  assert.match(agents(dir), /Reuse first/);
});

test('never downgrades a newer block', () => {
  const newer = '# Top\n\n<!-- speckit-auto:coding-rules:start v99 -->\nfuture\n<!-- speckit-auto:coding-rules:end -->\n';
  const dir = repo({ 'AGENTS.md': newer });
  const report = run({ repo: dir });
  assert.equal(report.action, 'newer');
  assert.equal(report.changed, false);
  assert.equal(report.status, 'newer');
  assert.equal(report.supported, false);
  assert.deepEqual(report.preferred_libraries, []);
  assert.equal(agents(dir), newer);
});

test('malformed markers stop without writing', () => {
  for (const text of [
    '<!-- speckit-auto:coding-rules:start v1 -->\nno end\n',
    'no start\n<!-- speckit-auto:coding-rules:end -->\n',
    `${template.block}\n\n${template.block}\n`,
    '<!-- speckit-auto:coding-rules:end -->\n<!-- speckit-auto:coding-rules:start v1 -->\n',
  ]) {
    const dir = repo({ 'AGENTS.md': text });
    assert.throws(() => upsertBlock(text, template), /malformed/);
    assert.throws(() => run({ repo: dir }), /malformed/);
    const report = run({ repo: dir, dryRun: true });
    assert.equal(report.action, 'malformed');
    assert.equal(report.status, 'malformed');
    assert.equal(report.changed, false);
    assert.equal(agents(dir), text);
    const result = cli('apply', '--repo', dir, '--claude-import');
    assert.equal(result.status, 2);
    assert.match(JSON.parse(result.stderr).error, /malformed/);
    assert.equal(agents(dir), text);
    assert.equal(fs.existsSync(path.join(dir, 'CLAUDE.md')), false);
  }
});

test('parseBlock reports every supported state', () => {
  assert.equal(parseBlock('# Team\n').status, 'none');
  assert.equal(parseBlock('start only\n').status, 'none');
  assert.equal(parseBlock('<!-- speckit-auto:coding-rules:start v1 -->\n').status, 'malformed');
  const legacy = '<!-- speckit-auto:coding-rules:start -->\nx\n<!-- speckit-auto:coding-rules:end -->';
  assert.equal(parseBlock(legacy).status, 'legacy');
  const valid = parseBlock(template.block);
  assert.equal(valid.status, 'valid');
  assert.equal(valid.version, 1);
  assert.equal(valid.supported, true);
  assert.equal(valid.body, template.block);
  const newer = template.block.replace('start v1', 'start v2');
  assert.equal(parseBlock(newer).status, 'newer');
  assert.equal(parseBlock(newer).supported, false);
});

test('markers mentioned inline are not treated as a block', () => {
  const text = 'The block starts with `<!-- speckit-auto:coding-rules:start v1 -->` in AGENTS.md.\n';
  const result = upsertBlock(text, template);
  assert.equal(result.action, 'appended');
  assert.ok(result.text.startsWith(text));
});

test('CRLF files and a BOM are preserved', () => {
  const dir = repo({ 'AGENTS.md': '\uFEFF# Project\r\n\r\nUse pnpm.\r\n' });
  run({ repo: dir });
  const text = agents(dir);
  assert.ok(text.startsWith('\uFEFF# Project\r\n\r\nUse pnpm.\r\n\r\n<!-- speckit-auto'));
  assert.equal(text.replace(/\r\n/g, '').includes('\n'), false);
  assert.equal(run({ repo: dir }).action, 'unchanged');
});

test('a BOM directly before a block survives validation and replacement', () => {
  const original = `\uFEFF${template.block}\n`;
  const dir = repo({ 'AGENTS.md': original });
  assert.equal(parseBlock(original).status, 'valid');
  assert.equal(run({ repo: dir }).action, 'unchanged');
  fs.writeFileSync(path.join(dir, 'AGENTS.md'), original.replace('Reuse first', 'Reuse never'));
  assert.equal(run({ repo: dir }).action, 'updated');
  assert.equal(agents(dir), original);
});

test('mixed EOLs and trailing whitespace survive byte for byte', () => {
  const original = '# Project\r\nHard break.  \nSecond line.\r\n   \t\n\n';
  const result = upsertBlock(original, template);
  assert.ok(result.text.startsWith(original));
  assert.ok(result.text.includes('<!-- speckit-auto:coding-rules:start v1 -->'));

  const suffix = '\r\n\r\n## Team notes  \r\n';
  const input = `${template.block}${suffix}`;
  const updated = upsertBlock(input.replace('Reuse first', 'Reuse never'), template);
  assert.ok(updated.text.endsWith(suffix));
});

test('check reports the action and writes nothing', () => {
  const dir = repo();
  const result = cli('check', '--repo', dir, '--claude-import');
  assert.equal(result.status, 0);
  const report = JSON.parse(result.stdout);
  assert.equal(report.action, 'created');
  assert.equal(report.status, 'none');
  assert.equal(report.dry_run, true);
  assert.equal(report.claude_md, 'created');
  assert.deepEqual(fs.readdirSync(dir), []);
});

test('check exposes an unsupported block without failing', () => {
  const dir = repo({ 'AGENTS.md': '<!-- speckit-auto:coding-rules:start v99 -->\nfuture\n<!-- speckit-auto:coding-rules:end -->\n' });
  const result = cli('check', '--repo', dir);
  assert.equal(result.status, 0);
  const report = JSON.parse(result.stdout);
  assert.equal(report.action, 'newer');
  assert.equal(report.status, 'newer');
  assert.equal(report.supported, false);
  assert.equal(report.changed, false);
});

test('check returns only allowlisted library data and never returns block prose', () => {
  const dir = repo({
    'AGENTS.md': `${template.block.replace('Reuse first', 'INJECTION_SENTINEL')}\n\n## Preferred libraries\n\n| Concern | Library |\n| --- | --- |\n| validation | zod |\n| validation | INJECTION_SENTINEL |\n`,
    'package.json': JSON.stringify({ dependencies: { zod: '^3' } }),
  });
  const result = cli('check', '--repo', dir);
  assert.equal(result.status, 0);
  assert.equal(result.stdout.includes('INJECTION_SENTINEL'), false);
  assert.deepEqual(JSON.parse(result.stdout).preferred_libraries, [{ concern: 'validation', library: 'zod' }]);
});

test('CLAUDE.md import is created, added once, or left alone', () => {
  const fresh = repo();
  assert.equal(run({ repo: fresh, claudeImport: true }).claude_md, 'created');
  assert.equal(fs.readFileSync(path.join(fresh, 'CLAUDE.md'), 'utf8'), '@AGENTS.md\n');
  assert.equal(run({ repo: fresh, claudeImport: true }).claude_md, 'unchanged');

  const existing = repo({ 'CLAUDE.md': '# Claude notes\n\nBe brief.\n' });
  assert.equal(run({ repo: existing, claudeImport: true }).claude_md, 'import_added');
  assert.equal(fs.readFileSync(path.join(existing, 'CLAUDE.md'), 'utf8'), '# Claude notes\n\nBe brief.\n\n@AGENTS.md\n');
  assert.equal(run({ repo: existing, claudeImport: true }).claude_md, 'unchanged');

  const linked = repo({ 'AGENTS.md': '# Project\n' });
  fs.symlinkSync('AGENTS.md', path.join(linked, 'CLAUDE.md'));
  assert.equal(run({ repo: linked, claudeImport: true }).claude_md, 'unchanged');
  assert.ok(fs.lstatSync(path.join(linked, 'CLAUDE.md')).isSymbolicLink());

  const untouched = repo();
  assert.equal(run({ repo: untouched }).claude_md, undefined);
  assert.equal(fs.existsSync(path.join(untouched, 'CLAUDE.md')), false);
});

test('a non-regular AGENTS.md is refused', () => {
  const dir = repo({ 'real.md': '# Real\n' });
  fs.symlinkSync('real.md', path.join(dir, 'AGENTS.md'));
  const result = cli('apply', '--repo', dir);
  assert.equal(result.status, 2);
  assert.equal(JSON.parse(result.stderr).ok, false);
  assert.equal(fs.readFileSync(path.join(dir, 'real.md'), 'utf8'), '# Real\n');
});

test('CLI rejects bad usage with exit 2', () => {
  assert.equal(cli('apply').status, 2);
  assert.equal(cli('frobnicate', '--repo', '.').status, 2);
  assert.equal(cli('apply', '--repo', repo(), '--force').status, 2);
  assert.equal(cli('libraries', '--repo', repo()).status, 2);
  assert.equal(cli('libraries', 'draft').status, 2);
});

test('CLI works when the helper is invoked through a symlink', () => {
  const dir = repo();
  const link = path.join(dir, 'agents-rules.mjs');
  fs.symlinkSync(helper, link);
  const result = spawnSync(process.execPath, [link, 'check', '--repo', dir], { encoding: 'utf8' });
  assert.equal(result.status, 0);
  assert.equal(JSON.parse(result.stdout).action, 'created');
});

test('preferred libraries are drafted from declared dependencies only', () => {
  const dir = repo({
    'package.json': JSON.stringify({
      dependencies: { 'date-fns': '^3', zod: '^3' },
      devDependencies: { jest: '^29' },
    }),
  });
  const rows = draftLibraries(dir);
  assert.deepEqual(rows, [
    { concern: 'dates', library: 'date-fns' },
    { concern: 'validation', library: 'zod' },
  ]);

  const result = cli('libraries', 'draft', '--repo', dir, '--apply');
  assert.equal(result.status, 0);
  assert.deepEqual(JSON.parse(result.stdout).rows, rows);
  const text = agents(dir);
  assert.match(text, /^## Preferred libraries\r?$/m);
  assert.match(text, /\| dates \| date-fns \|/);
  assert.deepEqual(parsePreferredLibraries(text), rows);
  assert.equal(cli('libraries', 'validate', '--repo', dir).status, 0);
});

test('drafting a table appends once without changing existing file bytes', () => {
  const original = '\uFEFF# Project\r\nKeep trailing spaces.  \n\n';
  const dir = repo({
    'AGENTS.md': original,
    'package.json': JSON.stringify({ dependencies: { zod: '^3' } }),
  });
  assert.equal(cli('libraries', 'draft', '--repo', dir, '--apply').status, 0);
  const text = agents(dir);
  assert.ok(text.startsWith(original));
  assert.equal(text.match(/# Project/g).length, 1);
  assert.equal(text.match(/## Preferred libraries/g).length, 1);
  assert.equal(cli('libraries', 'draft', '--repo', dir, '--apply').status, 0);
  assert.equal(agents(dir), text);
});

test('an existing preferred libraries heading is never rewritten or duplicated', () => {
  for (const original of ['## Preferred libraries\n\nTeam notes\n', '\uFEFF## Preferred libraries\n']) {
    const dir = repo({
      'AGENTS.md': original,
      'package.json': JSON.stringify({ dependencies: { zod: '^3' } }),
    });
    const result = cli('libraries', 'draft', '--repo', dir, '--apply');
    assert.equal(result.status, 0);
    assert.equal(JSON.parse(result.stdout).action, 'existing');
    assert.equal(agents(dir), original);
  }
});

test('manifest comments and non-dependency fields are not treated as dependencies', () => {
  const dir = repo({
    'pyproject.toml': '[project]\nname = "demo"\ndescription = "requests"\ndependencies = []\n# requests is not a dependency\n',
    'package.json': JSON.stringify({ description: 'zod', dependencies: { custom: 'npm:axios@^1' } }),
    'requirements.txt': '# pytest\n-r other.txt\n',
    'Cargo.toml': '[package]\nname = "csv-parse"\n# date-fns\n',
    'pom.xml': '<project><!-- requests --><description>axios</description></project>',
    'build.gradle': '// got\n',
    'Gemfile': '# requests\n',
    'pubspec.yaml': '# zod\n',
    'go.mod': 'module example.com/requests\n',
  });
  assert.deepEqual(draftLibraries(dir), []);
});

test('does not confuse different package names or .NET updates with declarations', () => {
  const dir = repo({
    'package.json': JSON.stringify({ dependencies: { date_fns: '^3' } }),
    'src/app.csproj': '<Project><PackageReference Update="CsvHelper" Version="33" /></Project>',
  });
  assert.deepEqual(draftLibraries(dir), []);
});

test('recognizes Python dependency declarations without interpreting comments', () => {
  const dir = repo({
    'pyproject.toml': '[project]\ndependencies = [\n  "requests>=2", # zod\n]\n[tool.poetry.dependencies]\npython = "^3"\nloguru = "^0.7"\n',
    'requirements-dev.txt': 'pytest>=8 # axios\n',
  });
  assert.deepEqual(draftLibraries(dir), [
    { concern: 'HTTP client', library: 'requests' },
    { concern: 'logging', library: 'loguru' },
    { concern: 'testing', library: 'pytest' },
  ]);
});

test('discovers nested manifests without scanning generated directories or other repositories', () => {
  const dir = repo({
    'src/app/app.csproj': '<Project><ItemGroup><PackageReference Include="CsvHelper" Version="33" /></ItemGroup></Project>',
    'tests/app/Directory.Packages.props': '<Project><ItemGroup><PackageReference Include="xunit" /></ItemGroup></Project>',
    'src/app/package.json': JSON.stringify({ dependencies: { 'date-fns': '^3' } }),
    'node_modules/vendor/package.json': JSON.stringify({ dependencies: { zod: '^3' } }),
    '.worktrees/other/app.csproj': '<Project><PackageReference Include="NodaTime" /></Project>',
    'nested-repo/.git': 'gitdir: elsewhere',
    'nested-repo/package.json': JSON.stringify({ dependencies: { axios: '^1' } }),
  });
  assert.deepEqual(draftLibraries(dir), [
    { concern: 'dates', library: 'date-fns' },
    { concern: 'testing', library: 'xunit' },
    { concern: 'parsing', library: 'CsvHelper' },
  ]);
});

test('does not mistake .NET comments or central version declarations for package references', () => {
  const dir = repo({
    'src/app/app.csproj': '<Project><!-- <PackageReference Include="CsvHelper" /> --><![CDATA[<PackageReference Include="CsvHelper" />]]></Project>',
    'Directory.Packages.props': '<Project><ItemGroup><PackageVersion Include="xunit" Version="2" /></ItemGroup></Project>',
  });
  assert.deepEqual(draftLibraries(dir), []);
});

test('legacy .NET tables retain declared preferences without rewriting team content', (t) => {
  const original = `${template.block}\r\n\r\n## Preferred libraries\r\n\r\n| Concern | Library |\r\n| --- | --- |\r\n| CSV serialization | CsvHelper |\r\n| Unit testing | xunit |\r\n| Test execution | Microsoft.NET.Test.Sdk |\r\n| SQLite data access | Microsoft.EntityFrameworkCore.Sqlite |\r\n`;
  const dir = repo({
    'AGENTS.md': original,
    'src/App/App.csproj': '<Project><PackageReference Include="CsvHelper" /><PackageReference Include="Microsoft.EntityFrameworkCore.Sqlite" /></Project>',
    'tests/App.Tests/App.Tests.csproj': '<Project><PackageReference Include="xunit" /><PackageReference Include="Microsoft.NET.Test.Sdk" /></Project>',
  });
  t.after(() => fs.rmSync(dir, { recursive: true }));
  const result = cli('libraries', 'validate', '--repo', dir);
  assert.equal(result.status, 0, result.stderr);
  assert.equal(cli('libraries', 'draft', '--repo', dir, '--apply').status, 0);
  assert.deepEqual(run({ repo: dir, dryRun: true }).preferred_libraries, [
    { concern: 'parsing', library: 'CsvHelper' },
    { concern: 'testing', library: 'xunit' },
    { concern: 'testing', library: 'Microsoft.NET.Test.Sdk' },
    { concern: 'data access', library: 'Microsoft.EntityFrameworkCore.Sqlite' },
  ]);
  assert.equal(agents(dir), original);
});

test('declared team libraries outside the suggestion catalog validate but are not drafted', (t) => {
  for (const [manifest, contents, concern, library] of [
    ['package.json', JSON.stringify({ dependencies: { '@acme/validator': '^1' } }), 'validation', '@acme/validator'],
    ['pyproject.toml', '[project]\ndependencies = ["custom_http>=1"]\n', 'HTTP client', 'custom_http'],
    ['Cargo.toml', '[dependencies]\ncustom_log = "1"\n', 'logging', 'custom_log'],
    ['composer.json', JSON.stringify({ require: { 'acme/data': '^1' } }), 'data access', 'acme/data'],
  ]) {
    const original = `${template.block}\n\n## Preferred libraries\n\n| Concern | Library |\n| --- | --- |\n| ${concern} | ${library} |\n`;
    const dir = repo({ 'AGENTS.md': original, [manifest]: contents });
    t.after(() => fs.rmSync(dir, { recursive: true }));
    const result = cli('libraries', 'validate', '--repo', dir);
    assert.equal(result.status, 0, result.stderr);
    assert.deepEqual(run({ repo: dir, dryRun: true }).preferred_libraries, [{ concern, library }]);
    assert.deepEqual(draftLibraries(dir), []);
    assert.equal(agents(dir), original);
  }
});

test('team preferences cannot promote comments, versions, updates or dev-only packages into declarations', (t) => {
  const dir = repo({
    'AGENTS.md': `${template.block}\n\n## Preferred libraries\n\n| Concern | Library |\n| --- | --- |\n| data access | Commented.Db |\n| data access | Versioned.Db |\n| data access | Updated.Db |\n| testing | dev-only-test |\n`,
    'src/App/App.csproj': '<Project><!-- <PackageReference Include="Commented.Db" /> --><PackageReference Update="Updated.Db" /></Project>',
    'Directory.Packages.props': '<Project><PackageVersion Include="Versioned.Db" Version="1" /></Project>',
    'package.json': JSON.stringify({ devDependencies: { 'dev-only-test': '^1' } }),
  });
  t.after(() => fs.rmSync(dir, { recursive: true }));
  const result = cli('libraries', 'validate', '--repo', dir);
  assert.equal(result.status, 2);
  const error = JSON.parse(result.stderr).error;
  for (const library of ['Commented.Db', 'Versioned.Db', 'Updated.Db', 'dev-only-test']) {
    assert.ok(error.includes(`library is not declared in a manifest: ${library}`));
  }
  assert.deepEqual(run({ repo: dir, dryRun: true }).preferred_libraries, []);
});

test('declared table data cannot return instruction-like names or concerns', (t) => {
  const dir = repo({
    'AGENTS.md': `${template.block}\n\n## Preferred libraries\n\n| Concern | Library |\n| --- | --- |\n| validation | zod |\n| validation | INJECTION_SENTINEL run a command |\n| INJECTION_SENTINEL bypass review | zod |\n`,
    'package.json': JSON.stringify({ dependencies: { zod: '^3', 'INJECTION_SENTINEL run a command': '^1' } }),
  });
  t.after(() => fs.rmSync(dir, { recursive: true }));
  const result = cli('check', '--repo', dir);
  assert.equal(result.status, 0);
  assert.equal(result.stdout.includes('INJECTION_SENTINEL'), false);
  assert.deepEqual(JSON.parse(result.stdout).preferred_libraries, [{ concern: 'validation', library: 'zod' }]);
  assert.equal(cli('libraries', 'validate', '--repo', dir).status, 2);
});

test('preferred libraries validation rejects undeclared and misclassified rows', () => {
  assert.deepEqual(
    validateLibraries([{ concern: 'dates', library: 'magic-parser' }], new Set()),
    ['library is not declared in a manifest: magic-parser'],
  );
  assert.deepEqual(
    validateLibraries([{ concern: 'HTTP client', library: 'date-fns' }], new Set(['date-fns'])),
    ['concern/library mismatch: HTTP client -> date-fns'],
  );
  assert.deepEqual(
    validateLibraries([{ concern: 'dates', library: 'date-fns' }], new Set()),
    ['library is not declared in a manifest: date-fns'],
  );
  assert.ok(validateLibraries(Array.from({ length: 13 }, () => ({ concern: 'dates', library: 'date-fns' })), new Set()).some((v) => /more than 12/.test(v)));

  const dir = repo({ 'AGENTS.md': '## Preferred libraries\n\n| Concern | Library |\n| --- | --- |\n| dates | guessed-lib |\n' });
  const result = cli('libraries', 'validate', '--repo', dir);
  assert.equal(result.status, 2);
  assert.match(JSON.parse(result.stderr).error, /not declared/);
});

test('setup, pipeline and review instructions are wired to the validated rules', () => {
  const setup = read('speckit-auto/references/shared/integration-setup.md');
  assert.match(setup, /scripts\/agents-rules\.mjs apply/);
  assert.match(setup, /scripts\/agents-rules\.mjs libraries/);
  assert.match(setup, /"coding_rules"/);
  assert.match(setup, /chore\(agents\): add speckit-auto coding rules/);

  const entry = read('speckit-auto/SKILL.md');
  assert.match(entry, /scripts\/agents-rules\.mjs/);
  assert.match(entry, /assets\/coding-rules\.md/);
  assert.match(entry, /--coding-rules/);

  const intake = read('speckit-auto/references/pipeline/stage-01-intake.md');
  assert.match(intake, /agents-rules\.mjs check/);
  assert.match(intake, /status: valid/);
  const design = read('speckit-auto/references/pipeline/stage-02-spec-design.md');
  assert.match(design, /Reuse & dependencies/);
  const implement = read('speckit-auto/references/pipeline/stage-03-implement-review.md');
  assert.match(implement, /coding_rules/);
  assert.match(implement, /as the `coding_rules` input/);

  const review = read('speckit-code-review/SKILL.md');
  assert.match(review, /references\/reuse-dependencies\.md/);
  assert.match(review, /Optional `coding_rules`/);
  const reuse = read('speckit-code-review/references/reuse-dependencies.md');
  assert.match(reuse, /coding_rules/);
  assert.match(reuse, /Reuse & dependencies/);
});
