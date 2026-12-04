import type { CollectionEntry } from 'astro:content';
import { config } from '../site-config';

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
  rfc822: string;
  rfc3339: string;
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

function parseEntryDate(dateStr?: string): Date | null {
  if (!dateStr) return null;
  if (/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) {
    const parsed = new Date(`${dateStr}T00:00:00Z`);
    return Number.isNaN(parsed.getTime()) ? null : parsed;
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

export function buildFeedData(docs: DocsEntry[], site?: URL): {
  baseUrl: string;
  homeUrl: string;
  rssUrl: string;
  jsonFeedUrl: string;
  logoUrl: string;
  faviconUrl: string;
  items: FeedEntry[];
} {
  const origin = (site?.toString() ?? DEFAULT_SITE).replace(/\/$/, '');
  const basePath = import.meta.env.BASE_URL.replace(/\/$/, '');
  const baseUrl = `${origin}${basePath}`;
  const homeUrl = `${baseUrl}/`;
  const rssUrl = `${baseUrl}/rss.xml`;
  const jsonFeedUrl = `${baseUrl}/feed.json`;
  const logoUrl = `${baseUrl}/rss-logo.png`;
  const faviconUrl = `${baseUrl}/favicon.svg`;

  const combined = [...getWatchEntries(docs), ...getBriefEntries(docs)];
  const items: FeedEntry[] = combined
    .map((entry) => {
      const kind: FeedKind = entry.id.startsWith('watch/') ? 'watch' : 'brief';
      const dateStr = entry.data.date ?? '';
      const parsedDate = parseEntryDate(entry.data.date);
      return {
        id: entry.id,
        kind,
        title: entry.data.title,
        description: entry.data.description ?? '',
        date: dateStr,
        url: `${baseUrl}/${entry.id}/`,
        tags: uniqueStrings([kind, entry.data.status, entry.data.shelf]),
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

/** Render a valid UTF-8 RSS 2.0 XML document for watch logs and research briefs. */
export function renderRssXml(docs: DocsEntry[], site?: URL): string {
  const { homeUrl, rssUrl, logoUrl, items } = buildFeedData(docs, site);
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
      for (const tag of item.tags) {
        lines.push(`      <category>${escapeXml(tag)}</category>`);
      }
      lines.push('    </item>');
      return lines.join('\n');
    })
    .join('\n');

  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
    '  <channel>',
    `    <title>${escapeXml(config.title)}</title>`,
    `    <link>${escapeXml(homeUrl)}</link>`,
    `    <description>${escapeXml(config.description)}</description>`,
    '    <language>en</language>',
    `    <lastBuildDate>${escapeXml(lastBuildDate)}</lastBuildDate>`,
    `    <atom:link href="${escapeXml(rssUrl)}" rel="self" type="application/rss+xml" />`,
    '    <image>',
    `      <url>${escapeXml(logoUrl)}</url>`,
    `      <title>${escapeXml(config.title)}</title>`,
    `      <link>${escapeXml(homeUrl)}</link>`,
    '    </image>',
    itemXml,
    '  </channel>',
    '</rss>',
    '',
  ].join('\n');
}

/** Render a JSON Feed 1.1 document for watch logs and research briefs. */
export function renderJsonFeed(docs: DocsEntry[], site?: URL): string {
  const { homeUrl, jsonFeedUrl, logoUrl, faviconUrl, items } = buildFeedData(docs, site);

  const feed = {
    version: 'https://jsonfeed.org/version/1.1',
    title: config.title,
    home_page_url: homeUrl,
    feed_url: jsonFeedUrl,
    description: config.description,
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
      content_text: item.description,
      ...(item.rfc3339 ? { date_published: item.rfc3339 } : {}),
      tags: item.tags,
    })),
  };

  return `${JSON.stringify(feed, null, 2)}\n`;
}
