import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { afterEach, describe, it } from 'node:test';
import {
  extractInternalRefsFromHtml,
  isValidRfc822,
  lfNormalizedSha256,
  parseArgs,
  parseXmlStrict,
  resolveDistTarget,
  sha256Buffer,
  verifyChartsManifest,
  verifyFeeds,
  verifyInternalLinks,
} from './verify-site.mjs';

const BASE_URL = 'https://mcp-tool-shop-org.github.io/rnd';

function makeRss(selfUrl, items) {
  const itemsXml = items
    .map(
      (item) => `    <item>
      <title>${item.title}</title>
      <link>${item.link}</link>
      <guid isPermaLink="true">${item.guid ?? item.link}</guid>
      <pubDate>${item.pubDate ?? 'Sat, 10 Oct 2026 00:00:00 GMT'}</pubDate>
      <description>${item.description ?? 'Summary'}</description>
    </item>`,
    )
    .join('\n');

  return `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>R&amp;D</title>
    <link>${BASE_URL}/</link>
    <description>Bench feed</description>
    <language>en</language>
    <lastBuildDate>Sat, 10 Oct 2026 00:00:00 GMT</lastBuildDate>
    <atom:link href="${selfUrl}" rel="self" type="application/rss+xml" />
${itemsXml}
  </channel>
</rss>
`;
}

function writeValidFeeds(distDir) {
  const watchItem = {
    title: 'Watch 1',
    link: `${BASE_URL}/watch/2026-10-10/`,
  };
  const briefItem = {
    title: 'Brief 1',
    link: `${BASE_URL}/briefs/sample/`,
  };
  mkdirSync(path.join(distDir, 'watch'), { recursive: true });
  mkdirSync(path.join(distDir, 'briefs'), { recursive: true });
  writeFileSync(path.join(distDir, 'rss.xml'), makeRss(`${BASE_URL}/rss.xml`, [watchItem, briefItem]), 'utf8');
  writeFileSync(path.join(distDir, 'watch', 'rss.xml'), makeRss(`${BASE_URL}/watch/rss.xml`, [watchItem]), 'utf8');
  writeFileSync(path.join(distDir, 'briefs', 'rss.xml'), makeRss(`${BASE_URL}/briefs/rss.xml`, [briefItem]), 'utf8');
  writeFileSync(
    path.join(distDir, 'feed.json'),
    JSON.stringify(
      {
        version: 'https://jsonfeed.org/version/1.1',
        title: 'R&D',
        home_page_url: `${BASE_URL}/`,
        feed_url: `${BASE_URL}/feed.json`,
        items: [
          {
            id: watchItem.link,
            url: watchItem.link,
            title: watchItem.title,
            content_text: 'Watch summary',
            date_published: '2026-10-10T00:00:00.000Z',
            tags: ['watch'],
          },
          {
            id: briefItem.link,
            url: briefItem.link,
            title: briefItem.title,
            content_html: '<p>Brief summary</p>',
            date_published: '2026-10-10T00:00:00.000Z',
            tags: ['brief'],
          },
        ],
      },
      null,
      2,
    ),
    'utf8',
  );
}

describe('parseArgs, parseXmlStrict, and isValidRfc822', () => {
  it('parses --dist and --charts flags and rejects unknown arguments', () => {
    const parsed = parseArgs(['--dist', '/tmp/a', '--charts=/tmp/b']);
    assert.equal(parsed.distDir, path.resolve('/tmp/a'));
    assert.equal(parsed.chartsDir, path.resolve('/tmp/b'));
    assert.throws(() => parseArgs(['--unknown']), /Unknown CLI argument/);
  });

  it('validates well-formed XML and reports malformed XML errors', () => {
    const good = parseXmlStrict(
      '<?xml version="1.0" encoding="UTF-8"?><root attr="a&amp;b"><![CDATA[<b>hi</b>]]><child>x</child></root>',
      'good.xml',
    );
    assert.deepEqual(good.errors, []);
    assert.equal(good.root.name, 'root');
    assert.equal(good.root.attrs.attr, 'a&b');

    const badEntity = parseXmlStrict('<root>a & b</root>', 'bad-entity.xml');
    assert.ok(badEntity.errors.some((e) => e.includes("invalid or unescaped '&'")));

    const mismatched = parseXmlStrict('<root><a></b></root>', 'mismatch.xml');
    assert.ok(mismatched.errors.some((e) => e.includes('mismatched closing tag')));

    const ctrl = parseXmlStrict('<root>\u0007</root>', 'ctrl.xml');
    assert.ok(ctrl.errors.some((e) => e.includes('illegal XML 1.0 control character')));
  });

  it('validates RFC 822 timestamps', () => {
    assert.equal(isValidRfc822('Sat, 10 Oct 2026 00:00:00 GMT'), true);
    assert.equal(isValidRfc822('2026-10-10T00:00:00Z'), false);
  });
});

describe('verifyFeeds', () => {
  const tempDirs = [];

  afterEach(() => {
    while (tempDirs.length > 0) {
      rmSync(tempDirs.pop(), { recursive: true, force: true });
    }
  });

  it('passes when RSS feeds and JSON Feed 1.1 are valid and in parity', () => {
    const distDir = mkdtempSync(path.join(os.tmpdir(), 'rnd-verify-feeds-ok-'));
    tempDirs.push(distDir);
    writeValidFeeds(distDir);

    const errors = [];
    const stats = verifyFeeds(distDir, errors);
    assert.deepEqual(errors, []);
    assert.deepEqual(stats, { rssAll: 2, rssWatch: 1, rssBriefs: 1, jsonItems: 2 });
  });

  it('reports RSS/JSON parity mismatches and invalid feed fields', () => {
    const distDir = mkdtempSync(path.join(os.tmpdir(), 'rnd-verify-feeds-bad-'));
    tempDirs.push(distDir);
    writeValidFeeds(distDir);
    // Drop brief from feed.json to trigger parity failure
    const feedJson = JSON.parse(
      `{"version":"https://jsonfeed.org/version/1.1","title":"R&D","home_page_url":"${BASE_URL}/","feed_url":"${BASE_URL}/feed.json","items":[{"id":"${BASE_URL}/watch/2026-10-10/","url":"${BASE_URL}/watch/2026-10-10/","title":"Watch 1","content_text":"ok"}]}`,
    );
    writeFileSync(path.join(distDir, 'feed.json'), JSON.stringify(feedJson), 'utf8');

    const errors = [];
    verifyFeeds(distDir, errors);
    assert.ok(errors.some((e) => e.includes('JSON/RSS parity mismatch')));
  });
});

describe('verifyInternalLinks and HTML ref extraction', () => {
  const tempDirs = [];

  afterEach(() => {
    while (tempDirs.length > 0) {
      rmSync(tempDirs.pop(), { recursive: true, force: true });
    }
  });

  it('ignores <script> and <style> bodies and extracts href, src, and og:image refs', () => {
    const html = `
      <html><head>
        <meta property="og:image" content="${BASE_URL}/og-card.png">
        <style>.a { content: "<a href='/rnd/not-real/'>"; }</style>
        <script>const s = '<a href="/rnd/also-not-real/">x</a>';</script>
      </head><body>
        <a href="/rnd/briefs/sample/?q=1#top">Sample</a>
        <img src="/rnd/charts/demo.svg">
      </body></html>
    `;
    assert.deepEqual(extractInternalRefsFromHtml(html), [
      `${BASE_URL}/og-card.png`,
      '/rnd/briefs/sample/?q=1#top',
      '/rnd/charts/demo.svg',
    ]);
  });

  it('rejects path traversal and flags broken internal refs and missing required assets', () => {
    const distDir = mkdtempSync(path.join(os.tmpdir(), 'rnd-verify-links-'));
    tempDirs.push(distDir);
    mkdirSync(path.join(distDir, 'scripts'), { recursive: true });
    writeFileSync(path.join(distDir, 'og-card.png'), 'png', 'utf8');
    writeFileSync(path.join(distDir, 'scripts', 'scroll-regions.js'), 'js', 'utf8');
    writeFileSync(
      path.join(distDir, 'index.html'),
      '<a href="/rnd/">Home</a><a href="/rnd/missing-page/">Broken</a>',
      'utf8',
    );

    assert.equal(resolveDistTarget(distDir, '/rnd/../secret').ok, false);
    assert.equal(resolveDistTarget(distDir, '/rnd/%ZZ').ok, false);

    const errors = [];
    const stats = verifyInternalLinks(distDir, errors);
    assert.equal(stats.htmlCount, 1);
    assert.equal(stats.checkedRefs, 2);
    assert.equal(errors.length, 1);
    assert.match(errors[0], /Broken internal ref in index\.html: "\/rnd\/missing-page\/"/);
  });
});

describe('verifyChartsManifest and lfNormalizedSha256', () => {
  const tempDirs = [];

  afterEach(() => {
    while (tempDirs.length > 0) {
      rmSync(tempDirs.pop(), { recursive: true, force: true });
    }
  });

  it('normalizes CRLF to LF identically to render_chart_pngs.py', () => {
    const lf = Buffer.from('<svg>\n<rect/>\n</svg>\n', 'utf8');
    const crlf = Buffer.from('<svg>\r\n<rect/>\r\n</svg>\r\n', 'utf8');
    assert.equal(lfNormalizedSha256(lf), lfNormalizedSha256(crlf));
  });

  it('passes for matching SVG/PNG pairs and detects stale hashes, missing PNGs, and orphans', () => {
    const chartsDir = mkdtempSync(path.join(os.tmpdir(), 'rnd-verify-charts-'));
    tempDirs.push(chartsDir);
    const svgBytes = Buffer.from('<svg role="img" viewBox="0 0 100 50"><title>Demo chart</title></svg>\r\n', 'utf8');
    const pngBytes = Buffer.from('fake-png-bytes', 'utf8');
    writeFileSync(path.join(chartsDir, 'demo.svg'), svgBytes);
    writeFileSync(path.join(chartsDir, 'demo.png'), pngBytes);
    writeFileSync(
      path.join(chartsDir, 'png-manifest.json'),
      JSON.stringify({
        'demo.svg': {
          png: 'demo.png',
          width: 1200,
          height: 600,
          svg_sha256: lfNormalizedSha256(svgBytes),
          png_sha256: sha256Buffer(pngBytes),
        },
      }),
      'utf8',
    );

    const okErrors = [];
    const okStats = verifyChartsManifest(chartsDir, okErrors);
    assert.deepEqual(okErrors, []);
    assert.equal(okStats.svgCount, 1);

    // Introduce stale svg hash, missing a11y attributes, orphaned manifest entry, and orphaned PNG
    writeFileSync(path.join(chartsDir, 'demo.svg'), '<svg viewBox="0 0 100 50"><g/></svg>\n', 'utf8');
    writeFileSync(path.join(chartsDir, 'orphan.png'), 'orphan', 'utf8');
    writeFileSync(
      path.join(chartsDir, 'png-manifest.json'),
      JSON.stringify({
        'demo.svg': {
          png: 'demo.png',
          width: 1200,
          height: 600,
          svg_sha256: lfNormalizedSha256(svgBytes),
          png_sha256: sha256Buffer(pngBytes),
        },
        'ghost.svg': {
          png: 'ghost.png',
          width: 1200,
          height: 600,
          svg_sha256: '0'.repeat(64),
          png_sha256: '0'.repeat(64),
        },
      }),
      'utf8',
    );

    const badErrors = [];
    verifyChartsManifest(chartsDir, badErrors);
    assert.ok(badErrors.some((e) => e.includes('svg_sha256 mismatch')));
    assert.ok(badErrors.some((e) => e.includes('missing role="img"')));
    assert.ok(badErrors.some((e) => e.includes('missing accessible name')));
    assert.ok(badErrors.some((e) => e.includes('orphaned entry "ghost.svg"')));
    assert.ok(badErrors.some((e) => e.includes('orphaned PNG "orphan.png"')));
  });
});
