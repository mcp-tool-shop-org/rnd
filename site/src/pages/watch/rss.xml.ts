import type { APIRoute } from 'astro';
import { getCollection } from 'astro:content';
import { renderRssXml } from '../../lib/feeds';

export const GET: APIRoute = async ({ site }) => {
  const docs = await getCollection('docs');
  const xml = renderRssXml(docs, site, {
    kind: 'watch',
    title: 'MCP Tool Shop R&D — Weekly Watch',
    description:
      'Weekly studio watch logs: upstream runtime/model/security changes, what we acted on, and what we measured on our own bench.',
    selfPath: '/watch/rss.xml',
  });
  return new Response(xml, {
    headers: {
      'Content-Type': 'application/rss+xml; charset=utf-8',
    },
  });
};
