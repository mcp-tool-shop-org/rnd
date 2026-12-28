#!/usr/bin/env node
/**
 * Zero-dependency build-time verification script for the static Astro/Starlight site.
 *
 * Checks:
 *  1. RSS 2.0 well-formedness, required tags, RFC 822 dates, self-links, and parity
 *     across dist/rss.xml, dist/watch/rss.xml, and dist/briefs/rss.xml.
 *  2. JSON Feed 1.1 schema compliance and item/URL parity with dist/rss.xml in dist/feed.json.
 *  3. Internal /rnd/... href/src (and same-origin og:image/twitter:image) resolution across dist/**\/*.html.
 *  4. Chart SVG/PNG parity and LF-normalized SHA-256 verification against site/public/charts/png-manifest.json.
 *
 * Usage:
 *   node scripts/verify-site.mjs [--dist <path>] [--charts <path>]
 *   VERIFY_SITE_DIST=<path> node scripts/verify-site.mjs
 */

import { createHash } from 'node:crypto';
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const SITE_ROOT = path.resolve(SCRIPT_DIR, '..');
const SITE_ORIGIN = 'https://mcp-tool-shop-org.github.io';
const BASE_PATH = '/rnd';

const XML_ENTITY_RE = /^&(amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);/;
const RFC822_RE =
  /^(Mon|Tue|Wed|Thu|Fri|Sat|Sun), \d{2} (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{4} \d{2}:\d{2}:\d{2} (GMT|UTC|[+-]\d{4})$/;
const SHA256_RE = /^[0-9a-f]{64}$/;

function parseArgs(argv) {
  let distDir = process.env.VERIFY_SITE_DIST
    ? path.resolve(process.env.VERIFY_SITE_DIST)
    : path.join(SITE_ROOT, 'dist');
  let chartsDir = process.env.VERIFY_SITE_CHARTS
    ? path.resolve(process.env.VERIFY_SITE_CHARTS)
    : path.join(SITE_ROOT, 'public', 'charts');

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === '--dist' && argv[i + 1]) {
      distDir = path.resolve(argv[i + 1]);
      i += 1;
    } else if (arg.startsWith('--dist=')) {
      distDir = path.resolve(arg.slice('--dist='.length));
    } else if (arg === '--charts' && argv[i + 1]) {
      chartsDir = path.resolve(argv[i + 1]);
      i += 1;
    } else if (arg.startsWith('--charts=')) {
      chartsDir = path.resolve(arg.slice('--charts='.length));
    } else if (arg === '--help' || arg === '-h') {
      console.log(
        'Usage: node scripts/verify-site.mjs [--dist <distDir>] [--charts <chartsDir>]',
      );
      process.exit(0);
    } else {
      throw new Error(`Unknown CLI argument: ${arg}`);
    }
  }
  return { distDir, chartsDir };
}

function decodeXmlEntities(text) {
  return text.replace(/&(amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);/g, (m, ent) => {
    if (ent === 'amp') return '&';
    if (ent === 'lt') return '<';
    if (ent === 'gt') return '>';
    if (ent === 'quot') return '"';
    if (ent === 'apos') return "'";
    if (ent.startsWith('#x') || ent.startsWith('#X')) {
      return String.fromCodePoint(Number.parseInt(ent.slice(2), 16));
    }
    if (ent.startsWith('#')) {
      return String.fromCodePoint(Number.parseInt(ent.slice(1), 10));
    }
    return m;
  });
}

function validateXmlTextEntities(text, context, errors) {
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (ch === '&') {
      if (!XML_ENTITY_RE.test(text.slice(i))) {
        errors.push(`${context}: invalid or unescaped '&' near "${text.slice(i, i + 24)}"`);
        return;
      }
    } else if (ch === ']' && text.startsWith(']]>', i)) {
      errors.push(`${context}: stray ']]>' outside CDATA`);
      return;
    }
  }
}

/**
 * Minimal strict XML 1.0 parser sufficient to validate RSS 2.0 well-formedness
 * (declarations, CDATA, comments, balanced tags, attribute syntax, entities).
 */
function parseXmlStrict(xml, label) {
  const errors = [];
  if (/[\u0000-\u0008\u000B\u000C\u000E-\u001F\uFFFE\uFFFF]/.test(xml)) {
    errors.push(`${label}: contains illegal XML 1.0 control character`);
  }

  let pos = 0;
  const len = xml.length;
  if (xml.startsWith('\uFEFF')) pos = 1;

  let xmlDecl = null;
  if (xml.startsWith('<?xml', pos)) {
    const end = xml.indexOf('?>', pos);
    if (end === -1) {
      errors.push(`${label}: unterminated XML declaration`);
      return { root: null, xmlDecl: null, errors };
    }
    xmlDecl = xml.slice(pos, end + 2);
    pos = end + 2;
  }

  const stack = [];
  let root = null;

  while (pos < len) {
    const lt = xml.indexOf('<', pos);
    if (lt === -1) {
      const trailing = xml.slice(pos);
      if (stack.length > 0) {
        validateXmlTextEntities(trailing, label, errors);
        stack[stack.length - 1].text += decodeXmlEntities(trailing);
      } else if (trailing.trim() !== '') {
        errors.push(`${label}: unexpected trailing content after root element`);
      }
      break;
    }

    if (lt > pos) {
      const chunk = xml.slice(pos, lt);
      if (stack.length > 0) {
        validateXmlTextEntities(chunk, label, errors);
        stack[stack.length - 1].text += decodeXmlEntities(chunk);
      } else if (chunk.trim() !== '') {
        errors.push(`${label}: unexpected character data outside root element`);
      }
    }

    if (xml.startsWith('<!--', lt)) {
      const end = xml.indexOf('-->', lt + 4);
      if (end === -1) {
        errors.push(`${label}: unterminated XML comment`);
        break;
      }
      if (xml.slice(lt + 4, end).includes('--')) {
        errors.push(`${label}: '--' is forbidden inside XML comments`);
      }
      pos = end + 3;
      continue;
    }

    if (xml.startsWith('<![CDATA[', lt)) {
      if (stack.length === 0) {
        errors.push(`${label}: CDATA section outside root element`);
      }
      const end = xml.indexOf(']]>', lt + 9);
      if (end === -1) {
        errors.push(`${label}: unterminated CDATA section`);
        break;
      }
      if (stack.length > 0) {
        stack[stack.length - 1].text += xml.slice(lt + 9, end);
      }
      pos = end + 3;
      continue;
    }

    if (xml.startsWith('<?', lt)) {
      const end = xml.indexOf('?>', lt + 2);
      if (end === -1) {
        errors.push(`${label}: unterminated processing instruction`);
        break;
      }
      pos = end + 2;
      continue;
    }

    if (xml.startsWith('</', lt)) {
      const gt = xml.indexOf('>', lt + 2);
      if (gt === -1) {
        errors.push(`${label}: unterminated closing tag`);
        break;
      }
      const name = xml.slice(lt + 2, gt).trim();
      if (!/^[A-Za-z_][\w:.-]*$/.test(name)) {
        errors.push(`${label}: malformed closing tag </${name}>`);
      } else if (stack.length === 0) {
        errors.push(`${label}: unexpected closing tag </${name}> with empty stack`);
      } else {
        const top = stack.pop();
        if (top.name !== name) {
          errors.push(`${label}: mismatched closing tag </${name}> (expected </${top.name}>)`);
        }
      }
      pos = gt + 1;
      continue;
    }

    // Start or self-closing tag: scan until '>' respecting quoted attributes
    let i = lt + 1;
    let quote = null;
    while (i < len) {
      const ch = xml[i];
      if (quote) {
        if (ch === quote) quote = null;
      } else if (ch === '"' || ch === "'") {
        quote = ch;
      } else if (ch === '>') {
        break;
      } else if (ch === '<') {
        errors.push(`${label}: unescaped '<' inside start tag near offset ${lt}`);
        break;
      }
      i += 1;
    }
    if (i >= len || xml[i] !== '>') {
      errors.push(`${label}: unterminated start tag near offset ${lt}`);
      break;
    }

    let rawTag = xml.slice(lt + 1, i);
    const selfClosing = rawTag.endsWith('/');
    if (selfClosing) {
      rawTag = rawTag.slice(0, -1);
    }

    const nameMatch = /^([A-Za-z_][\w:.-]*)([\s\S]*)$/.exec(rawTag);
    if (!nameMatch) {
      errors.push(`${label}: malformed start tag <${rawTag.slice(0, 32)}>`);
      pos = i + 1;
      continue;
    }

    const tagName = nameMatch[1];
    let attrRest = nameMatch[2];
    const attrs = {};
    while (attrRest.trim().length > 0) {
      const attrMatch = /^\s+([A-Za-z_][\w:.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')/.exec(attrRest);
      if (!attrMatch) {
        errors.push(`${label}: malformed attribute on <${tagName}> near "${attrRest.trim().slice(0, 32)}"`);
        break;
      }
      const attrName = attrMatch[1];
      const attrRawVal = attrMatch[2] ?? attrMatch[3] ?? '';
      if (Object.hasOwn(attrs, attrName)) {
        errors.push(`${label}: duplicate attribute "${attrName}" on <${tagName}>`);
      }
      validateXmlTextEntities(attrRawVal, `${label} <${tagName} ${attrName}>`, errors);
      attrs[attrName] = decodeXmlEntities(attrRawVal);
      attrRest = attrRest.slice(attrMatch[0].length);
    }

    const node = { name: tagName, attrs, children: [], text: '' };
    if (stack.length === 0) {
      if (root !== null) {
        errors.push(`${label}: multiple root elements (<${root.name}> and <${tagName}>)`);
      }
      root = node;
    } else {
      stack[stack.length - 1].children.push(node);
    }

    if (!selfClosing) {
      stack.push(node);
    }
    pos = i + 1;
  }

  if (stack.length > 0) {
    errors.push(
      `${label}: unclosed tag(s): ${stack.map((n) => `<${n.name}>`).join(', ')}`,
    );
  }
  if (!root) {
    errors.push(`${label}: missing root XML element`);
  }

  return { root, xmlDecl, errors };
}

function childOf(node, name) {
  return node.children.find((c) => c.name === name) ?? null;
}

function childrenOf(node, name) {
  return node.children.filter((c) => c.name === name);
}

function isValidRfc822(dateStr) {
  if (!RFC822_RE.test(dateStr)) return false;
  const ms = Date.parse(dateStr);
  return !Number.isNaN(ms);
}

function verifyRssFeed(distDir, relPath, expectedSelfUrl, expectedLinkPrefix, errors) {
  const filePath = path.join(distDir, relPath);
  if (!existsSync(filePath)) {
    errors.push(`RSS missing: ${relPath}`);
    return null;
  }
  const xml = readFileSync(filePath, 'utf8');
  const { root, xmlDecl, errors: xmlErrors } = parseXmlStrict(xml, relPath);
  errors.push(...xmlErrors);
  if (!xmlDecl || !/version="1\.0"/.test(xmlDecl) || !/encoding="UTF-8"/i.test(xmlDecl)) {
    errors.push(`${relPath}: missing or non-UTF-8 XML 1.0 declaration`);
  }
  if (!root) return null;

  if (root.name !== 'rss' || root.attrs.version !== '2.0') {
    errors.push(`${relPath}: root element must be <rss version="2.0">`);
    return null;
  }

  const channel = childOf(root, 'channel');
  if (!channel) {
    errors.push(`${relPath}: missing <channel> element`);
    return null;
  }

  for (const reqTag of ['title', 'link', 'description', 'language', 'lastBuildDate']) {
    const el = childOf(channel, reqTag);
    if (!el || el.text.trim() === '') {
      errors.push(`${relPath}: channel missing non-empty <${reqTag}>`);
    }
  }

  const lastBuildDate = childOf(channel, 'lastBuildDate')?.text.trim() ?? '';
  if (lastBuildDate && !isValidRfc822(lastBuildDate)) {
    errors.push(`${relPath}: invalid RFC 822 <lastBuildDate>: "${lastBuildDate}"`);
  }

  const atomSelf = childrenOf(channel, 'atom:link').find((el) => el.attrs.rel === 'self');
  if (!atomSelf) {
    errors.push(`${relPath}: missing <atom:link rel="self">`);
  } else {
    if (atomSelf.attrs.href !== expectedSelfUrl) {
      errors.push(
        `${relPath}: atom:link self href="${atomSelf.attrs.href}" (expected "${expectedSelfUrl}")`,
      );
    }
    if (atomSelf.attrs.type !== 'application/rss+xml') {
      errors.push(
        `${relPath}: atom:link self type="${atomSelf.attrs.type}" (expected "application/rss+xml")`,
      );
    }
  }

  const rawItems = childrenOf(channel, 'item');
  if (rawItems.length === 0) {
    errors.push(`${relPath}: feed contains 0 <item> entries`);
  }

  const seenGuids = new Set();
  const seenLinks = new Set();
  const items = [];

  for (let idx = 0; idx < rawItems.length; idx += 1) {
    const item = rawItems[idx];
    const prefix = `${relPath} item[${idx}]`;
    const title = childOf(item, 'title')?.text.trim() ?? '';
    const link = childOf(item, 'link')?.text.trim() ?? '';
    const guid = childOf(item, 'guid')?.text.trim() ?? '';
    const description = childOf(item, 'description')?.text.trim() ?? '';
    const pubDateEl = childOf(item, 'pubDate');
    const pubDate = pubDateEl?.text.trim() ?? '';

    if (!title) errors.push(`${prefix}: missing <title>`);
    if (!link) errors.push(`${prefix}: missing <link>`);
    if (!guid) errors.push(`${prefix}: missing <guid>`);
    if (!description) errors.push(`${prefix}: missing <description>`);

    if (link && !link.startsWith(expectedLinkPrefix)) {
      errors.push(`${prefix}: <link> "${link}" does not start with "${expectedLinkPrefix}"`);
    }
    if (guid) {
      if (seenGuids.has(guid)) errors.push(`${prefix}: duplicate <guid> "${guid}"`);
      seenGuids.add(guid);
    }
    if (link) {
      if (seenLinks.has(link)) errors.push(`${prefix}: duplicate <link> "${link}"`);
      seenLinks.add(link);
    }
    if (!pubDateEl || !pubDate) {
      errors.push(`${prefix}: missing <pubDate>`);
    } else if (!isValidRfc822(pubDate)) {
      errors.push(`${prefix}: invalid RFC 822 <pubDate>: "${pubDate}"`);
    }

    items.push({ title, link, guid, pubDate });
  }

  return { relPath, items };
}

function verifyFeeds(distDir, errors) {
  const baseUrl = `${SITE_ORIGIN}${BASE_PATH}`;
  const allFeed = verifyRssFeed(
    distDir,
    'rss.xml',
    `${baseUrl}/rss.xml`,
    `${baseUrl}/`,
    errors,
  );
  const watchFeed = verifyRssFeed(
    distDir,
    'watch/rss.xml',
    `${baseUrl}/watch/rss.xml`,
    `${baseUrl}/watch/`,
    errors,
  );
  const briefsFeed = verifyRssFeed(
    distDir,
    'briefs/rss.xml',
    `${baseUrl}/briefs/rss.xml`,
    `${baseUrl}/briefs/`,
    errors,
  );

  // RSS cross-feed parity
  if (allFeed && watchFeed && briefsFeed) {
    const expectedTotal = watchFeed.items.length + briefsFeed.items.length;
    if (allFeed.items.length !== expectedTotal) {
      errors.push(
        `RSS parity mismatch: rss.xml has ${allFeed.items.length} items, but watch (${watchFeed.items.length}) + briefs (${briefsFeed.items.length}) = ${expectedTotal}`,
      );
    }
    const allLinks = new Set(allFeed.items.map((i) => i.link));
    const splitLinks = new Set([
      ...watchFeed.items.map((i) => i.link),
      ...briefsFeed.items.map((i) => i.link),
    ]);
    for (const link of splitLinks) {
      if (!allLinks.has(link)) {
        errors.push(`RSS parity mismatch: "${link}" present in sub-feed but missing from rss.xml`);
      }
    }
    for (const link of allLinks) {
      if (!splitLinks.has(link)) {
        errors.push(`RSS parity mismatch: "${link}" present in rss.xml but missing from watch/briefs feeds`);
      }
    }
  }

  // JSON Feed 1.1 verification + parity with rss.xml
  const feedJsonPath = path.join(distDir, 'feed.json');
  let jsonItemCount = 0;
  if (!existsSync(feedJsonPath)) {
    errors.push('JSON Feed missing: feed.json');
  } else {
    let feed = null;
    try {
      feed = JSON.parse(readFileSync(feedJsonPath, 'utf8'));
    } catch (err) {
      errors.push(`feed.json: invalid JSON (${err.message})`);
    }
    if (feed && typeof feed === 'object' && !Array.isArray(feed)) {
      if (feed.version !== 'https://jsonfeed.org/version/1.1') {
        errors.push(`feed.json: version="${feed.version}" (expected "https://jsonfeed.org/version/1.1")`);
      }
      if (typeof feed.title !== 'string' || !feed.title.trim()) {
        errors.push('feed.json: missing non-empty title');
      }
      if (feed.home_page_url !== `${baseUrl}/`) {
        errors.push(`feed.json: home_page_url="${feed.home_page_url}" (expected "${baseUrl}/")`);
      }
      if (feed.feed_url !== `${baseUrl}/feed.json`) {
        errors.push(`feed.json: feed_url="${feed.feed_url}" (expected "${baseUrl}/feed.json")`);
      }
      if (!Array.isArray(feed.items) || feed.items.length === 0) {
        errors.push('feed.json: items must be a non-empty array');
      } else {
        jsonItemCount = feed.items.length;
        const seenIds = new Set();
        for (let idx = 0; idx < feed.items.length; idx += 1) {
          const item = feed.items[idx];
          const prefix = `feed.json items[${idx}]`;
          if (!item || typeof item !== 'object') {
            errors.push(`${prefix}: not an object`);
            continue;
          }
          if (typeof item.id !== 'string' || !item.id.trim()) {
            errors.push(`${prefix}: missing string id`);
          } else if (seenIds.has(item.id)) {
            errors.push(`${prefix}: duplicate id "${item.id}"`);
          } else {
            seenIds.add(item.id);
          }
          if (typeof item.url !== 'string' || !item.url.startsWith(`${baseUrl}/`)) {
            errors.push(`${prefix}: invalid url "${item.url}"`);
          }
          if (typeof item.title !== 'string' || !item.title.trim()) {
            errors.push(`${prefix}: missing title`);
          }
          const hasText = typeof item.content_text === 'string' && item.content_text.trim().length > 0;
          const hasHtml = typeof item.content_html === 'string' && item.content_html.trim().length > 0;
          if (!hasText && !hasHtml) {
            errors.push(`${prefix}: must have non-empty content_text or content_html`);
          }
          if (item.date_published !== undefined) {
            if (
              typeof item.date_published !== 'string' ||
              !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(
                item.date_published,
              ) ||
              Number.isNaN(Date.parse(item.date_published))
            ) {
              errors.push(`${prefix}: invalid RFC 3339 date_published "${item.date_published}"`);
            }
          }
          if (
            item.tags !== undefined &&
            (!Array.isArray(item.tags) || item.tags.some((t) => typeof t !== 'string'))
          ) {
            errors.push(`${prefix}: tags must be an array of strings`);
          }
        }

        if (allFeed) {
          if (feed.items.length !== allFeed.items.length) {
            errors.push(
              `JSON/RSS parity mismatch: feed.json has ${feed.items.length} items vs rss.xml ${allFeed.items.length}`,
            );
          } else {
            for (let i = 0; i < feed.items.length; i += 1) {
              if (feed.items[i].url !== allFeed.items[i].link) {
                errors.push(
                  `JSON/RSS parity mismatch at index ${i}: feed.json url="${feed.items[i].url}" vs rss.xml link="${allFeed.items[i].link}"`,
                );
              }
              if (feed.items[i].title !== allFeed.items[i].title) {
                errors.push(
                  `JSON/RSS title mismatch at index ${i}: feed.json="${feed.items[i].title}" vs rss.xml="${allFeed.items[i].title}"`,
                );
              }
            }
          }
        }
      }
    } else if (feed !== null) {
      errors.push('feed.json: top-level value must be a JSON object');
    }
  }

  return {
    rssAll: allFeed?.items.length ?? 0,
    rssWatch: watchFeed?.items.length ?? 0,
    rssBriefs: briefsFeed?.items.length ?? 0,
    jsonItems: jsonItemCount,
  };
}

function collectFiles(dir, predicate, acc = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      collectFiles(full, predicate, acc);
    } else if (entry.isFile() && predicate(full)) {
      acc.push(full);
    }
  }
  return acc;
}

function resolveDistTarget(distDir, rawRef) {
  let target = rawRef.trim();
  if (target.startsWith(`${SITE_ORIGIN}${BASE_PATH}`)) {
    target = target.slice(SITE_ORIGIN.length);
  }
  if (target !== BASE_PATH && !target.startsWith(`${BASE_PATH}/`)) {
    return null;
  }

  // Strip hash and query string
  const hashIdx = target.indexOf('#');
  if (hashIdx !== -1) target = target.slice(0, hashIdx);
  const queryIdx = target.indexOf('?');
  if (queryIdx !== -1) target = target.slice(0, queryIdx);

  let rel = target.slice(BASE_PATH.length);
  try {
    rel = decodeURIComponent(rel);
  } catch {
    return { ok: false, reason: 'invalid URI encoding' };
  }

  if (rel === '' || rel === '/') {
    const idx = path.join(distDir, 'index.html');
    return existsSync(idx) ? { ok: true, resolved: idx } : { ok: false, reason: 'missing index.html' };
  }

  const trimmed = rel.replace(/^\/+/, '');
  const resolvedRoot = path.resolve(distDir);
  const candidate = path.resolve(resolvedRoot, trimmed);
  if (candidate !== resolvedRoot && !candidate.startsWith(`${resolvedRoot}${path.sep}`)) {
    return { ok: false, reason: 'path traversal outside dist' };
  }

  if (trimmed.endsWith('/')) {
    const idx = path.join(candidate, 'index.html');
    return existsSync(idx) && statSync(idx).isFile()
      ? { ok: true, resolved: idx }
      : { ok: false, reason: `missing ${path.relative(resolvedRoot, idx)}` };
  }

  if (existsSync(candidate) && statSync(candidate).isFile()) {
    return { ok: true, resolved: candidate };
  }
  const asDirIndex = path.join(candidate, 'index.html');
  if (existsSync(asDirIndex) && statSync(asDirIndex).isFile()) {
    return { ok: true, resolved: asDirIndex };
  }
  const asHtml = `${candidate}.html`;
  if (existsSync(asHtml) && statSync(asHtml).isFile()) {
    return { ok: true, resolved: asHtml };
  }

  return { ok: false, reason: `missing ${trimmed}` };
}

/**
 * Linear character scanner extracting HTML opening tags (`{ tagName, attrStr }`)
 * while skipping `<!-- ... -->` comments and `<script>` / `<style>` raw-text bodies
 * (including `</script >` whitespace variants) without regex HTML sanitization.
 */
function isAsciiAlpha(code) {
  return (code >= 65 && code <= 90) || (code >= 97 && code <= 122);
}

function isTagNameChar(code) {
  return (
    isAsciiAlpha(code) ||
    (code >= 48 && code <= 57) ||
    code === 45 || // -
    code === 95 || // _
    code === 58 // :
  );
}

function findRawTextCloseEnd(html, fromIdx, lowerTagName) {
  const len = html.length;
  const tLen = lowerTagName.length;
  let idx = fromIdx;
  while (idx < len) {
    const lt = html.indexOf('</', idx);
    if (lt === -1) return len;
    const nameStart = lt + 2;
    if (
      nameStart + tLen <= len &&
      html.slice(nameStart, nameStart + tLen).toLowerCase() === lowerTagName
    ) {
      let cur = nameStart + tLen;
      while (cur < len && /\s/.test(html[cur])) cur += 1;
      if (cur < len && html[cur] === '>') {
        return cur + 1;
      }
    }
    idx = nameStart;
  }
  return len;
}

function scanHtmlOpeningTags(html) {
  const tags = [];
  const len = html.length;
  let i = 0;

  while (i < len) {
    const lt = html.indexOf('<', i);
    if (lt === -1) break;

    if (html.startsWith('<!--', lt)) {
      const endComment = html.indexOf('-->', lt + 4);
      i = endComment === -1 ? len : endComment + 3;
      continue;
    }

    const firstCode = html.charCodeAt(lt + 1);
    if (!isAsciiAlpha(firstCode)) {
      i = lt + 1;
      continue;
    }

    let nameEnd = lt + 2;
    while (nameEnd < len && isTagNameChar(html.charCodeAt(nameEnd))) {
      nameEnd += 1;
    }
    const tagName = html.slice(lt + 1, nameEnd).toLowerCase();

    let cur = nameEnd;
    let quote = '';
    while (cur < len) {
      const ch = html[cur];
      if (quote) {
        if (ch === quote) quote = '';
      } else if (ch === '"' || ch === "'") {
        quote = ch;
      } else if (ch === '>') {
        break;
      }
      cur += 1;
    }
    if (cur >= len) break;

    const rawAttrs = html.slice(nameEnd, cur);
    const selfClosing = rawAttrs.trimEnd().endsWith('/');
    tags.push({ tagName, attrStr: rawAttrs });
    i = cur + 1;

    if (!selfClosing && (tagName === 'script' || tagName === 'style')) {
      i = findRawTextCloseEnd(html, i, tagName);
    }
  }

  return tags;
}

/**
 * Scan HTML tags (skipping <script>/<style> bodies) for internal /rnd/... href, src,
 * and same-origin og:image/twitter:image content URLs.
 */
function extractInternalRefsFromHtml(html) {
  const refs = [];
  const attrRe = /(?:^|\s)(href|src|content|property|name)\s*=\s*(?:"([^"]*)"|'([^']*)')/gi;

  for (const { tagName, attrStr } of scanHtmlOpeningTags(html)) {
    if (!attrStr) continue;

    const attrs = {};
    attrRe.lastIndex = 0;
    let attrMatch;
    while ((attrMatch = attrRe.exec(attrStr)) !== null) {
      const key = attrMatch[1].toLowerCase();
      const val = decodeXmlEntities((attrMatch[2] ?? attrMatch[3] ?? '').trim());
      attrs[key] = val;
    }

    if (attrs.href) refs.push(attrs.href);
    if (attrs.src) refs.push(attrs.src);
    if (
      tagName === 'meta' &&
      attrs.content &&
      (attrs.property === 'og:image' || attrs.name === 'twitter:image')
    ) {
      refs.push(attrs.content);
    }
  }
  return refs;
}

function verifyInternalLinks(distDir, errors) {
  const htmlFiles = collectFiles(distDir, (f) => f.endsWith('.html'));
  if (htmlFiles.length === 0) {
    errors.push(`No HTML files found under ${distDir}`);
    return { htmlCount: 0, checkedRefs: 0 };
  }

  let checkedRefs = 0;
  const broken = new Set();

  for (const htmlFile of htmlFiles) {
    const relHtml = path.relative(distDir, htmlFile).replace(/\\/g, '/');
    const html = readFileSync(htmlFile, 'utf8');
    const refs = extractInternalRefsFromHtml(html);

    for (const ref of refs) {
      const isInternal =
        ref === BASE_PATH ||
        ref.startsWith(`${BASE_PATH}/`) ||
        ref.startsWith(`${SITE_ORIGIN}${BASE_PATH}/`) ||
        ref === `${SITE_ORIGIN}${BASE_PATH}`;
      if (!isInternal) continue;

      checkedRefs += 1;
      const res = resolveDistTarget(distDir, ref);
      if (!res || !res.ok) {
        const key = `${relHtml} -> ${ref}`;
        if (!broken.has(key)) {
          broken.add(key);
          errors.push(`Broken internal ref in ${relHtml}: "${ref}" (${res?.reason ?? 'unresolved'})`);
        }
      }
    }
  }

  // Ensure critical site-wide assets exist in dist even if not referenced on every page
  for (const requiredAsset of ['/rnd/og-card.png', '/rnd/scripts/scroll-regions.js']) {
    const res = resolveDistTarget(distDir, requiredAsset);
    if (!res || !res.ok) {
      errors.push(`Required dist asset missing: "${requiredAsset}" (${res?.reason ?? 'unresolved'})`);
    }
  }

  return { htmlCount: htmlFiles.length, checkedRefs };
}

function sha256Buffer(buf) {
  return createHash('sha256').update(buf).digest('hex');
}

function lfNormalizedSha256(buf) {
  // Byte-exact CRLF (0x0d 0x0a) -> LF (0x0a) normalization matching render_chart_pngs.py
  const out = [];
  for (let i = 0; i < buf.length; i += 1) {
    if (buf[i] === 0x0d && i + 1 < buf.length && buf[i + 1] === 0x0a) {
      continue;
    }
    out.push(buf[i]);
  }
  return sha256Buffer(Buffer.from(out));
}

function verifyChartsManifest(chartsDir, errors) {
  const manifestPath = path.join(chartsDir, 'png-manifest.json');
  if (!existsSync(manifestPath)) {
    errors.push(`Chart manifest missing: ${manifestPath}`);
    return { svgCount: 0 };
  }

  let manifest = null;
  try {
    manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
  } catch (err) {
    errors.push(`png-manifest.json: invalid JSON (${err.message})`);
    return { svgCount: 0 };
  }
  if (!manifest || typeof manifest !== 'object' || Array.isArray(manifest)) {
    errors.push('png-manifest.json: expected a top-level JSON object');
    return { svgCount: 0 };
  }

  const entries = readdirSync(chartsDir);
  const svgs = entries.filter((name) => name.endsWith('.svg')).sort();
  const pngs = new Set(entries.filter((name) => name.endsWith('.png')));
  const svgSet = new Set(svgs);
  const expectedPngs = new Set();

  for (const svgName of svgs) {
    const expectedPng = `${svgName.slice(0, -4)}.png`;
    expectedPngs.add(expectedPng);

    const record = manifest[svgName];
    if (!record || typeof record !== 'object' || Array.isArray(record)) {
      errors.push(`png-manifest.json: missing manifest entry for ${svgName}`);
      continue;
    }

    if (record.png !== expectedPng) {
      errors.push(`png-manifest.json[${svgName}]: png="${record.png}" (expected "${expectedPng}")`);
    }
    if (!Number.isInteger(record.width) || record.width <= 0) {
      errors.push(`png-manifest.json[${svgName}]: invalid width (${record.width})`);
    }
    if (!Number.isInteger(record.height) || record.height <= 0) {
      errors.push(`png-manifest.json[${svgName}]: invalid height (${record.height})`);
    }
    if (typeof record.svg_sha256 !== 'string' || !SHA256_RE.test(record.svg_sha256)) {
      errors.push(`png-manifest.json[${svgName}]: invalid svg_sha256`);
    }
    if (typeof record.png_sha256 !== 'string' || !SHA256_RE.test(record.png_sha256)) {
      errors.push(`png-manifest.json[${svgName}]: invalid png_sha256`);
    }

    const svgPath = path.join(chartsDir, svgName);
    const svgBuf = readFileSync(svgPath);
    const actualSvgHash = lfNormalizedSha256(svgBuf);
    if (record.svg_sha256 !== actualSvgHash) {
      errors.push(
        `png-manifest.json[${svgName}]: svg_sha256 mismatch (manifest ${record.svg_sha256} vs actual ${actualSvgHash})`,
      );
    }

    const svgText = svgBuf.toString('utf8');
    const svgOpenMatch = svgText.match(/<svg\b[^>]*>/i);
    if (!svgOpenMatch) {
      errors.push(`charts[${svgName}]: missing root <svg> element`);
    } else {
      const svgOpenTag = svgOpenMatch[0];
      const hasImgRole = /\brole\s*=\s*(?:"img"|'img')/i.test(svgOpenTag);
      if (!hasImgRole) {
        errors.push(`charts[${svgName}]: root <svg> missing role="img"`);
      }
      const ariaLabelMatch = svgOpenTag.match(/\baria-label\s*=\s*(?:"([^"]*)"|'([^']*)')/i);
      const hasAriaLabel = Boolean((ariaLabelMatch?.[1] ?? ariaLabelMatch?.[2] ?? '').trim());
      const titleMatch = svgText.match(/<title\b[^>]*>([\s\S]*?)<\/title>/i);
      const hasTitle = Boolean(titleMatch?.[1]?.trim());
      if (!hasTitle && !hasAriaLabel) {
        errors.push(`charts[${svgName}]: missing accessible name (<title> or aria-label)`);
      }
    }

    const pngPath = path.join(chartsDir, expectedPng);
    if (!existsSync(pngPath)) {
      errors.push(`charts: missing PNG companion ${expectedPng} for ${svgName}`);
    } else {
      const actualPngHash = sha256Buffer(readFileSync(pngPath));
      if (record.png_sha256 !== actualPngHash) {
        errors.push(
          `png-manifest.json[${svgName}]: png_sha256 mismatch (manifest ${record.png_sha256} vs actual ${actualPngHash})`,
        );
      }
    }
  }

  for (const key of Object.keys(manifest)) {
    if (!svgSet.has(key)) {
      errors.push(`png-manifest.json: orphaned entry "${key}" (SVG does not exist)`);
    }
  }

  for (const pngName of pngs) {
    if (!expectedPngs.has(pngName)) {
      errors.push(`charts: orphaned PNG "${pngName}" with no matching SVG`);
    }
  }

  return { svgCount: svgs.length };
}

function main() {
  const { distDir, chartsDir } = parseArgs(process.argv.slice(2));
  const errors = [];

  if (!existsSync(distDir) || !statSync(distDir).isDirectory()) {
    console.error(`verify-site: dist directory not found: ${distDir}`);
    process.exit(1);
  }

  const feedStats = verifyFeeds(distDir, errors);
  const linkStats = verifyInternalLinks(distDir, errors);
  const chartStats = verifyChartsManifest(chartsDir, errors);

  if (errors.length > 0) {
    console.error(`verify-site: FAILED with ${errors.length} error(s):`);
    for (const err of errors) {
      console.error(`  - ${err}`);
    }
    process.exit(1);
  }

  console.log(
    `verify-site: OK — RSS (${feedStats.rssAll} total = ${feedStats.rssWatch} watch + ${feedStats.rssBriefs} briefs), ` +
      `JSON Feed (${feedStats.jsonItems} items), ` +
      `HTML (${linkStats.htmlCount} pages, ${linkStats.checkedRefs} internal refs), ` +
      `Charts (${chartStats.svgCount} SVG/PNG pairs verified).`,
  );
}

export {
  decodeXmlEntities,
  extractInternalRefsFromHtml,
  isValidRfc822,
  lfNormalizedSha256,
  main,
  parseArgs,
  parseXmlStrict,
  resolveDistTarget,
  sha256Buffer,
  verifyChartsManifest,
  verifyFeeds,
  verifyInternalLinks,
  verifyRssFeed,
};

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main();
}
