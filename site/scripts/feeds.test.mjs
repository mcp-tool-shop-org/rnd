import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import {
  buildFeedData,
  escapeXml,
  getBriefEntries,
  getHandbookEntries,
  getWatchEntries,
  renderJsonFeed,
  renderRssXml,
} from '../src/lib/feeds.ts';

function makeDoc(id, data) {
  return { id, data };
}

describe('escapeXml', () => {
  it('escapes XML special characters and strips invalid XML 1.0 control characters', () => {
    assert.equal(
      escapeXml('A & B < C > "D" \'E\''),
      'A &amp; B &lt; C &gt; &quot;D&quot; &apos;E&apos;',
    );
    assert.equal(escapeXml('ok\u0000\u0008\u000B\u000C\u001F\uFFFE\uFFFF\n\ttext'), 'ok\n\ttext');
  });
});

describe('collection filters and ordering', () => {
  const docs = [
    makeDoc('briefs/index', { title: 'Briefs Index', date: '2026-10-20' }),
    makeDoc('briefs/draft-note', { title: 'Draft', date: '2026-10-25', draft: true }),
    makeDoc('briefs/beta', { title: 'Beta Brief', date: '2026-10-10' }),
    makeDoc('briefs/alpha', { title: 'Alpha Brief', date: '2026-10-10' }),
    makeDoc('briefs/newest', { title: 'Newest Brief', date: '2026-10-15' }),
    makeDoc('watch/index', { title: 'Watch Index', date: '2026-10-20' }),
    makeDoc('watch/undated', { title: 'Undated Watch' }),
    makeDoc('watch/draft-week', { title: 'Draft Watch', date: '2026-10-22', draft: true }),
    makeDoc('watch/2026-10-10', { title: 'Week 41', date: '2026-10-10' }),
    makeDoc('watch/2026-10-17', { title: 'Week 42', date: '2026-10-17' }),
    makeDoc('handbook', { title: 'Handbook Root' }),
    makeDoc('handbook/guide', { title: 'Guide' }),
    makeDoc('handbook/draft', { title: 'Draft Guide', draft: true }),
  ];

  it('filters and sorts briefs newest-first then alphabetically by title', () => {
    assert.deepEqual(
      getBriefEntries(docs).map((d) => d.id),
      ['briefs/newest', 'briefs/alpha', 'briefs/beta'],
    );
  });

  it('filters dated non-draft watch entries newest-first', () => {
    assert.deepEqual(
      getWatchEntries(docs).map((d) => d.id),
      ['watch/2026-10-17', 'watch/2026-10-10'],
    );
  });

  it('returns non-draft handbook pages including the handbook root', () => {
    assert.deepEqual(
      getHandbookEntries(docs).map((d) => d.id),
      ['handbook', 'handbook/guide'],
    );
  });
});

describe('buildFeedData, renderRssXml, and renderJsonFeed', () => {
  const sampleDocs = [
    makeDoc('briefs/cuda-probe', {
      title: 'CUDA & Probe <v1>',
      description: 'Checks ]]> safely & cleanly.',
      date: '2026-10-10',
      status: 'confirmed',
      shelf: 'gpu',
      highlights: [
        '<strong>Fast</strong> <a href="/rnd/briefs/cuda-probe/">note</a> & <code>ok</code>',
        'External <a href="https://example.com/a?x=1&amp;y=2">ref</a> and ]]> marker',
      ],
    }),
    makeDoc('watch/2026-10-10', {
      title: 'Weekly Watch 2026-10-10',
      description: 'Same-day watch comes before brief.',
      date: '2026-10-10',
      status: 'watch',
      shelf: 'watch',
    }),
    makeDoc('briefs/bad-date', {
      title: 'Invalid Calendar Date',
      description: 'Feb 30 should not produce a pubDate.',
      date: '2026-02-30',
    }),
  ];

  it('uses /rnd fallback, sorts watch before brief on equal dates, and deduplicates tags', () => {
    const data = buildFeedData(sampleDocs);
    assert.equal(data.baseUrl, 'https://mcp-tool-shop-org.github.io/rnd');
    assert.equal(data.homeUrl, 'https://mcp-tool-shop-org.github.io/rnd/');
    assert.equal(data.rssUrl, 'https://mcp-tool-shop-org.github.io/rnd/rss.xml');
    assert.deepEqual(
      data.items.map((item) => item.id),
      ['watch/2026-10-10', 'briefs/cuda-probe', 'briefs/bad-date'],
    );
    assert.deepEqual(data.items[0].tags, ['watch']);
    assert.deepEqual(data.items[1].tags, ['brief', 'confirmed', 'gpu']);
    assert.equal(data.items[1].rfc3339, '2026-10-10T00:00:00.000Z');
    assert.equal(data.items[2].rfc822, '');
    assert.equal(data.items[2].rfc3339, '');
    assert.match(
      data.items[1].contentHtml,
      /href="https:\/\/mcp-tool-shop-org\.github\.io\/rnd\/briefs\/cuda-probe\/"/,
    );
  });

  it('supports kind filtering and custom site/selfPath options', () => {
    const watchOnly = buildFeedData(sampleDocs, new URL('https://bench.example.org/'), {
      kind: 'watch',
      selfPath: 'watch/rss.xml',
    });
    assert.equal(watchOnly.rssUrl, 'https://bench.example.org/rnd/watch/rss.xml');
    assert.deepEqual(
      watchOnly.items.map((item) => item.id),
      ['watch/2026-10-10'],
    );
  });

  it('renders valid RSS 2.0 XML with safely escaped entities and CDATA markers', () => {
    const xml = renderRssXml(sampleDocs, new URL('https://mcp-tool-shop-org.github.io'));
    assert.ok(xml.startsWith('<?xml version="1.0" encoding="UTF-8"?>'));
    assert.match(xml, /<title>CUDA &amp; Probe &lt;v1&gt;<\/title>/);
    assert.match(xml, /Checks \]\]&gt; safely &amp; cleanly\./);
    assert.match(xml, /<atom:link href="https:\/\/mcp-tool-shop-org\.github\.io\/rnd\/rss\.xml" rel="self"/);
    assert.match(xml, /<category>confirmed<\/category>/);
  });

  it('renders valid JSON Feed 1.1 matching the built items', () => {
    const raw = renderJsonFeed(sampleDocs);
    const parsed = JSON.parse(raw);
    assert.equal(parsed.version, 'https://jsonfeed.org/version/1.1');
    assert.equal(parsed.home_page_url, 'https://mcp-tool-shop-org.github.io/rnd/');
    assert.equal(parsed.feed_url, 'https://mcp-tool-shop-org.github.io/rnd/feed.json');
    assert.equal(parsed.items.length, 3);
    assert.equal(parsed.items[0].id, 'https://mcp-tool-shop-org.github.io/rnd/watch/2026-10-10/');
    assert.equal(parsed.items[1].date_published, '2026-10-10T00:00:00.000Z');
    assert.equal('date_published' in parsed.items[2], false);
  });
});
