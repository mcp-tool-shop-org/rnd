import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { isSafeHref, parseHighlight } from '../src/lib/highlight.ts';

describe('isSafeHref', () => {
  it('accepts /rnd root and /rnd/ subpaths', () => {
    assert.equal(isSafeHref('/rnd'), true);
    assert.equal(isSafeHref('/rnd/'), true);
    assert.equal(isSafeHref('/rnd/briefs/cuda-probe/'), true);
    assert.equal(isSafeHref('/rnd/briefs/?status=confirmed#top'), true);
  });

  it('accepts valid https:// URLs', () => {
    assert.equal(isSafeHref('https://github.com/mcp-tool-shop-org/rnd'), true);
    assert.equal(isSafeHref('https://example.com/path?a=1&b=2#frag'), true);
  });

  it('rejects non-https schemes, protocol-relative URLs, and paths outside /rnd', () => {
    assert.equal(isSafeHref('http://example.com'), false);
    assert.equal(isSafeHref('javascript:alert(1)'), false);
    assert.equal(isSafeHref('JAVASCRIPT:alert(1)'), false);
    assert.equal(isSafeHref('data:text/html,<script>alert(1)</script>'), false);
    assert.equal(isSafeHref('mailto:test@example.com'), false);
    assert.equal(isSafeHref('//example.com/foo'), false);
    assert.equal(isSafeHref('/rnd2/foo'), false);
    assert.equal(isSafeHref('/other/path'), false);
    assert.equal(isSafeHref('briefs/relative/'), false);
  });

  it('rejects empty strings, whitespace, control characters, and malformed https URLs', () => {
    assert.equal(isSafeHref(''), false);
    assert.equal(isSafeHref(' https://example.com'), false);
    assert.equal(isSafeHref('https://example.com/a b'), false);
    assert.equal(isSafeHref('/rnd/briefs/\tfoo'), false);
    assert.equal(isSafeHref('/rnd/briefs/\nfoo'), false);
    assert.equal(isSafeHref('/rnd/briefs/\u0000foo'), false);
    assert.equal(isSafeHref('/rnd/briefs/\u007ffoo'), false);
    assert.equal(isSafeHref('https://[invalid-host'), false);
  });
});

describe('parseHighlight', () => {
  it('handles empty input and plain text', () => {
    assert.deepEqual(parseHighlight(''), []);
    assert.deepEqual(parseHighlight('Plain text without markup.'), [
      { type: 'text', text: 'Plain text without markup.' },
    ]);
  });

  it('decodes named, decimal, and hex HTML entities while preserving invalid ones', () => {
    assert.deepEqual(
      parseHighlight('A &amp; B &lt; C &gt;= &quot;D&quot; &apos;E&apos;&nbsp;&#65;&#x2014;'),
      [{ type: 'text', text: 'A & B < C >= "D" \'E\'\u00a0A—' }],
    );
    assert.deepEqual(
      parseHighlight('Unknown &foo; and invalid &#0; &#xD800; &#x110000;'),
      [{ type: 'text', text: 'Unknown &foo; and invalid &#0; &#xD800; &#x110000;' }],
    );
  });

  it('parses allowed inline tags with nesting and case insensitivity', () => {
    assert.deepEqual(
      parseHighlight('<strong>Lead:</strong> <em>fast</em> <CODE>v1.2</CODE>'),
      [
        { type: 'strong', children: [{ type: 'text', text: 'Lead:' }] },
        { type: 'text', text: ' ' },
        { type: 'em', children: [{ type: 'text', text: 'fast' }] },
        { type: 'text', text: ' ' },
        { type: 'code', children: [{ type: 'text', text: 'v1.2' }] },
      ],
    );

    assert.deepEqual(
      parseHighlight('<strong>nested <em>and <code>deep</code></em></strong>'),
      [
        {
          type: 'strong',
          children: [
            { type: 'text', text: 'nested ' },
            {
              type: 'em',
              children: [
                { type: 'text', text: 'and ' },
                { type: 'code', children: [{ type: 'text', text: 'deep' }] },
              ],
            },
          ],
        },
      ],
    );
  });

  it('parses safe links with double or single quotes and entity-decoded hrefs', () => {
    assert.deepEqual(
      parseHighlight(
        'See <a href="/rnd/briefs/cuda-probe/">brief</a> and <a href=\'https://example.com/?a=1&amp;b=2\'>source</a>.',
      ),
      [
        { type: 'text', text: 'See ' },
        {
          type: 'a',
          href: '/rnd/briefs/cuda-probe/',
          children: [{ type: 'text', text: 'brief' }],
        },
        { type: 'text', text: ' and ' },
        {
          type: 'a',
          href: 'https://example.com/?a=1&b=2',
          children: [{ type: 'text', text: 'source' }],
        },
        { type: 'text', text: '.' },
      ],
    );
  });

  it('keeps unsafe links, extra link attributes, and nested links as literal plain text', () => {
    assert.deepEqual(
      parseHighlight('<a href="javascript:alert(1)">xss</a>'),
      [{ type: 'text', text: '<a href="javascript:alert(1)">xss</a>' }],
    );
    assert.deepEqual(
      parseHighlight('<a href="http://example.com">insecure</a>'),
      [{ type: 'text', text: '<a href="http://example.com">insecure</a>' }],
    );
    assert.deepEqual(
      parseHighlight('<a href="https://example.com" onclick="alert(1)">bad</a>'),
      [{ type: 'text', text: '<a href="https://example.com" onclick="alert(1)">bad</a>' }],
    );
    assert.deepEqual(
      parseHighlight(
        '<a href="https://example.com/outer">outer <a href="https://example.com/inner">inner</a></a>',
      ),
      [
        {
          type: 'a',
          href: 'https://example.com/outer',
          children: [{ type: 'text', text: 'outer <a href="https://example.com/inner">inner' }],
        },
        { type: 'text', text: '</a>' },
      ],
    );
  });

  it('preserves disallowed HTML tags, stray closers, and unclosed brackets safely as text', () => {
    assert.deepEqual(
      parseHighlight('<script>alert(1)</script><img src="x" onerror="y">'),
      [{ type: 'text', text: '<script>alert(1)</script><img src="x" onerror="y">' }],
    );
    assert.deepEqual(
      parseHighlight('a < b and trailing <strong'),
      [{ type: 'text', text: 'a < b and trailing <strong' }],
    );
    assert.deepEqual(
      parseHighlight('stray </strong> close'),
      [{ type: 'text', text: 'stray </strong> close' }],
    );
    assert.deepEqual(
      parseHighlight('<strong><em>mismatched</strong> after'),
      [
        {
          type: 'strong',
          children: [{ type: 'em', children: [{ type: 'text', text: 'mismatched' }] }],
        },
        { type: 'text', text: ' after' },
      ],
    );
  });
});
