import type { CollectionEntry } from 'astro:content';
import { config } from '../site-config.ts';
import { parseHighlight, type HighlightNode } from './highlight.ts';

export type DocsEntry = CollectionEntry<'docs'>;
export type FeedKind = 'watch' | 'brief';

export interface FeedEntry {
  id: string;
  kind: FeedKind;
  title: string;
  description: string;
  date: string;
  url: string;
  tags: string[];
  highlights: string[];
  contentText: string;
  contentHtml: string;
  rfc822: string;
  rfc3339: string;
}

export interface FeedRenderOptions {
  kind?: FeedKind;
  title?: string;
  description?: string;
  selfPath?: string;
}

const DEFAULT_SITE = 'https://mcp-tool-shop-org.github.io';

/** Return published research briefs ordered newest-first by date, then title. */
export function getBriefEntries(docs: DocsEntry[]): DocsEntry[] {
  return docs
    .filter((d) => d.id.startsWith('briefs/') && d.id !== 'briefs/index' && d.data.draft !== true)
    .sort(
      (a, b) =>
        (b.data.date ?? '').localeCompare(a.data.date ?? '') ||
        a.data.title.localeCompare(b.data.title),
    );
}

/** Return dated weekly watch logs ordered newest-first by date. */
export function getWatchEntries(docs: DocsEntry[]): DocsEntry[] {
  return docs
    .filter(
      (d) =>
        d.id.startsWith('watch/') &&
        d.id !== 'watch/index' &&
        d.data.draft !== true &&
        Boolean(d.data.date),
    )
    .sort((a, b) => (b.data.date ?? '').localeCompare(a.data.date ?? ''));
}

/** Return published handbook pages including the handbook root index. */
export function getHandbookEntries(docs: DocsEntry[]): DocsEntry[] {
  return docs.filter(
    (d) => (d.id === 'handbook' || d.id.startsWith('handbook/')) && d.data.draft !== true,
  );
}

/** Escape XML special characters and strip control characters invalid in XML 1.0. */
export function escapeXml(value: string): string {
  return value
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\uFFFE\uFFFF]/g, '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

/** Escape CDATA end markers safely so arbitrary HTML never breaks XML CDATA sections. */
function escapeCdata(value: string): string {
  return value.replace(/]]>/g, ']]]]><![CDATA[>');
}

function serializeHighlightHtml(nodes: HighlightNode[], origin: string): string {
  return nodes
    .map((node) => {
      if (node.type === 'text') return escapeXml(node.text);
      const inner = serializeHighlightHtml(node.children, origin);
      if (node.type === 'strong') return `<strong>${inner}</strong>`;
      if (node.type === 'em') return `<em>${inner}</em>`;
      if (node.type === 'code') return `<code>${inner}</code>`;
      const href = node.href.startsWith('/') ? `${origin}${node.href}` : node.href;
      return `<a href="${escapeXml(href)}">${inner}</a>`;
    })
    .join('');
}

function serializeHighlightText(nodes: HighlightNode[]): string {
  return nodes
    .map((node) => (node.type === 'text' ? node.text : serializeHighlightText(node.children)))
    .join('');
}

function renderHighlightNodes(raw: string, origin: string): { html: string; text: string } {
  const nodes = parseHighlight(raw);
  return {
    html: serializeHighlightHtml(nodes, origin),
    text: serializeHighlightText(nodes),
  };
}

function buildEntryContent(entry: DocsEntry, url: string, origin: string): {
  highlights: string[];
  contentHtml: string;
  contentText: string;
} {
  const description = (entry.data.description ?? '').trim();
  const rawHighlights = Array.isArray(entry.data.highlights) ? entry.data.highlights : [];
  const parsedHighlights = rawHighlights.map((raw) => renderHighlightNodes(raw, origin));

  const htmlParts: string[] = [];
  const textParts: string[] = [];

  if (description) {
    htmlParts.push(`<p>${escapeXml(description)}</p>`);
    textParts.push(description);
  }
  if (entry.data.status || entry.data.shelf) {
    const meta = [
      entry.data.status ? `Status: ${entry.data.status}` : null,
      entry.data.shelf ? `Shelf: ${entry.data.shelf}` : null,
    ].filter((x): x is string => Boolean(x));
    if (meta.length > 0) {
      htmlParts.push(`<p><em>${escapeXml(meta.join(' · '))}</em></p>`);
      textParts.push(meta.join(' · '));
    }
  }
  if (parsedHighlights.length > 0) {
    htmlParts.push(`<ul>${parsedHighlights.map((h) => `<li>${h.html}</li>`).join('')}</ul>`);
    textParts.push(parsedHighlights.map((h) => `- ${h.text}`).join('\n'));
  }
  htmlParts.push(`<p><a href="${escapeXml(url)}">Read the full note on the bench</a></p>`);

  return {
    highlights: parsedHighlights.map((h) => h.text),
    contentHtml: htmlParts.join('\n'),
    contentText: textParts.join('\n\n'),
  };
}

function parseEntryDate(dateStr?: string): Date | null {
  if (!dateStr) return null;
  const isoMatch = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateStr);
  if (isoMatch) {
    const year = Number(isoMatch[1]);
    const month = Number(isoMatch[2]);
    const day = Number(isoMatch[3]);
    const parsed = new Date(`${dateStr}T00:00:00Z`);
    if (
      Number.isNaN(parsed.getTime()) ||
      parsed.getUTCFullYear() !== year ||
      parsed.getUTCMonth() + 1 !== month ||
      parsed.getUTCDate() !== day
    ) {
      return null;
    }
    return parsed;
  }
  const fallback = new Date(dateStr);
  return Number.isNaN(fallback.getTime()) ? null : fallback;
}

function uniqueStrings(values: Array<string | undefined>): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const raw of values) {
    const trimmed = raw?.trim();
    if (!trimmed || seen.has(trimmed)) continue;
    seen.add(trimmed);
    out.push(trimmed);
  }
  return out;
}

export function buildFeedData(
  docs: DocsEntry[],
  site?: URL,
  options?: FeedRenderOptions,
): {
  baseUrl: string;
  homeUrl: string;
  rssUrl: string;
  jsonFeedUrl: string;
  logoUrl: string;
  faviconUrl: string;
  items: FeedEntry[];
} {
  const origin = (site?.toString() ?? DEFAULT_SITE).replace(/\/$/, '');
  const basePath = (import.meta.env?.BASE_URL ?? '/rnd').replace(/\/$/, '');
  const baseUrl = `${origin}${basePath}`;
  const homeUrl = `${baseUrl}/`;
  const selfPath = options?.selfPath ?? '/rss.xml';
  const rssUrl = `${baseUrl}${selfPath.startsWith('/') ? selfPath : `/${selfPath}`}`;
  const jsonFeedUrl = `${baseUrl}/feed.json`;
  const logoUrl = `${baseUrl}/rss-logo.png`;
  const faviconUrl = `${baseUrl}/favicon.svg`;

  const selectedDocs =
    options?.kind === 'watch'
      ? getWatchEntries(docs)
      : options?.kind === 'brief'
        ? getBriefEntries(docs)
        : [...getWatchEntries(docs), ...getBriefEntries(docs)];

  const items: FeedEntry[] = selectedDocs
    .map((entry) => {
      const kind: FeedKind = entry.id.startsWith('watch/') ? 'watch' : 'brief';
      const dateStr = entry.data.date ?? '';
      const parsedDate = parseEntryDate(entry.data.date);
      const url = `${baseUrl}/${entry.id}/`;
      const { highlights, contentHtml, contentText } = buildEntryContent(entry, url, origin);
      return {
        id: entry.id,
        kind,
        title: entry.data.title,
        description: entry.data.description ?? '',
        date: dateStr,
        url,
        tags: uniqueStrings([kind, entry.data.status, entry.data.shelf]),
        highlights,
        contentText,
        contentHtml,
        rfc822: parsedDate ? parsedDate.toUTCString() : '',
        rfc3339: parsedDate ? parsedDate.toISOString() : '',
      };
    })
    .sort(
      (a, b) =>
        b.date.localeCompare(a.date) ||
        (a.kind === b.kind ? 0 : a.kind === 'watch' ? -1 : 1) ||
        a.title.localeCompare(b.title),
    );

  return { baseUrl, homeUrl, rssUrl, jsonFeedUrl, logoUrl, faviconUrl, items };
}

/** Render a valid UTF-8 RSS 2.0 XML document with rich <content:encoded> summaries. */
export function renderRssXml(docs: DocsEntry[], site?: URL, options?: FeedRenderOptions): string {
  const { homeUrl, rssUrl, logoUrl, items } = buildFeedData(docs, site, options);
  const channelTitle = options?.title ?? config.title;
  const channelDesc = options?.description ?? config.description;
  const lastBuildDate = items.find((item) => item.rfc822)?.rfc822 || new Date().toUTCString();

  const itemXml = items
    .map((item) => {
      const lines = [
        '    <item>',
        `      <title>${escapeXml(item.title)}</title>`,
        `      <link>${escapeXml(item.url)}</link>`,
        `      <guid isPermaLink="true">${escapeXml(item.url)}</guid>`,
      ];
      if (item.rfc822) {
        lines.push(`      <pubDate>${escapeXml(item.rfc822)}</pubDate>`);
      }
      lines.push(`      <description>${escapeXml(item.description)}</description>`);
      if (item.contentHtml) {
        lines.push(`      <content:encoded><![CDATA[${escapeCdata(item.contentHtml)}]]></content:encoded>`);
      }
      for (const tag of item.tags) {
        lines.push(`      <category>${escapeXml(tag)}</category>`);
      }
      lines.push('    </item>');
      return lines.join('\n');
    })
    .join('\n');

  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:content="http://purl.org/rss/1.0/modules/content/">',
    '  <channel>',
    `    <title>${escapeXml(channelTitle)}</title>`,
    `    <link>${escapeXml(homeUrl)}</link>`,
    `    <description>${escapeXml(channelDesc)}</description>`,
    '    <language>en</language>',
    `    <lastBuildDate>${escapeXml(lastBuildDate)}</lastBuildDate>`,
    `    <atom:link href="${escapeXml(rssUrl)}" rel="self" type="application/rss+xml" />`,
    '    <image>',
    `      <url>${escapeXml(logoUrl)}</url>`,
    `      <title>${escapeXml(channelTitle)}</title>`,
    `      <link>${escapeXml(homeUrl)}</link>`,
    '    </image>',
    itemXml,
    '  </channel>',
    '</rss>',
    '',
  ].join('\n');
}

/** Render a JSON Feed 1.1 document with both content_text and content_html. */
export function renderJsonFeed(docs: DocsEntry[], site?: URL, options?: FeedRenderOptions): string {
  const { homeUrl, jsonFeedUrl, logoUrl, faviconUrl, items } = buildFeedData(docs, site, options);

  const feed = {
    version: 'https://jsonfeed.org/version/1.1',
    title: options?.title ?? config.title,
    home_page_url: homeUrl,
    feed_url: jsonFeedUrl,
    description: options?.description ?? config.description,
    icon: logoUrl,
    favicon: faviconUrl,
    language: 'en',
    authors: [
      {
        name: 'MCP Tool Shop',
        url: 'https://mcp-tool-shop.github.io/',
      },
    ],
    items: items.map((item) => ({
      id: item.url,
      url: item.url,
      title: item.title,
      summary: item.description,
      content_text: item.contentText || item.description,
      content_html: item.contentHtml,
      ...(item.rfc3339 ? { date_published: item.rfc3339 } : {}),
      tags: item.tags,
    })),
  };

  return `${JSON.stringify(feed, null, 2)}\n`;
}
