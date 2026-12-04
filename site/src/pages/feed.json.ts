import type { APIRoute } from 'astro';
import { getCollection } from 'astro:content';
import { renderJsonFeed } from '../lib/feeds';

export const GET: APIRoute = async ({ site }) => {
  const docs = await getCollection('docs');
  const json = renderJsonFeed(docs, site);
  return new Response(json, {
    headers: {
      'Content-Type': 'application/feed+json; charset=utf-8',
    },
  });
};
