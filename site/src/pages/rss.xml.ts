import type { APIRoute } from 'astro';
import { getCollection } from 'astro:content';
import { renderRssXml } from '../lib/feeds';

export const GET: APIRoute = async ({ site }) => {
  const docs = await getCollection('docs');
  const xml = renderRssXml(docs, site);
  return new Response(xml, {
    headers: {
      'Content-Type': 'application/rss+xml; charset=utf-8',
    },
  });
};
