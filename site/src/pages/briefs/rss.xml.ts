import type { APIRoute } from 'astro';
import { getCollection } from 'astro:content';
import { renderRssXml } from '../../lib/feeds';

export const GET: APIRoute = async ({ site }) => {
  const docs = await getCollection('docs');
  const xml = renderRssXml(docs, site, {
    kind: 'brief',
    title: 'MCP Tool Shop R&D — Research Briefs',
    description:
      'One page per question: what we asked, what we measured on real hardware, the caveats, and the SHA-256-pinned receipts.',
    selfPath: '/briefs/rss.xml',
  });
  return new Response(xml, {
    headers: {
      'Content-Type': 'application/rss+xml; charset=utf-8',
    },
  });
};
