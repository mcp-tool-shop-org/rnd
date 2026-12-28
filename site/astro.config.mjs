// @ts-check
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import tailwindcss from '@tailwindcss/vite';

const site = 'https://mcp-tool-shop-org.github.io';
const base = '/rnd';
const ogImage = `${site}${base}/og-card.png`;
const ogImageWidth = '1200';
const ogImageHeight = '630';
const ogImageAlt = 'Research and Development — MCP Tool Shop open research bench';
const rssFeedPath = `${base}/rss.xml`;
const watchRssFeedPath = `${base}/watch/rss.xml`;
const briefsRssFeedPath = `${base}/briefs/rss.xml`;
const jsonFeedPath = `${base}/feed.json`;
const scrollRegionsScriptPath = `${base}/scripts/scroll-regions.js`;

// https://astro.build/config
export default defineConfig({
  site,
  base,
  trailingSlash: 'always',
  integrations: [
    starlight({
      title: 'Research and Development',
      description: "The studio's research bench: entries, experiments, instruments and catalogues.",
      head: [
        { tag: 'meta', attrs: { property: 'og:image', content: ogImage } },
        { tag: 'meta', attrs: { property: 'og:image:width', content: ogImageWidth } },
        { tag: 'meta', attrs: { property: 'og:image:height', content: ogImageHeight } },
        { tag: 'meta', attrs: { property: 'og:image:alt', content: ogImageAlt } },
        { tag: 'meta', attrs: { name: 'twitter:card', content: 'summary_large_image' } },
        { tag: 'meta', attrs: { name: 'twitter:image', content: ogImage } },
        { tag: 'meta', attrs: { name: 'twitter:image:alt', content: ogImageAlt } },
        {
          tag: 'link',
          attrs: {
            rel: 'alternate',
            type: 'application/rss+xml',
            title: 'Research and Development — Weekly Watch (RSS)',
            href: watchRssFeedPath,
          },
        },
        {
          tag: 'link',
          attrs: {
            rel: 'alternate',
            type: 'application/rss+xml',
            title: 'Research and Development — Research Briefs (RSS)',
            href: briefsRssFeedPath,
          },
        },
        {
          tag: 'link',
          attrs: {
            rel: 'alternate',
            type: 'application/rss+xml',
            title: 'Research and Development (RSS)',
            href: rssFeedPath,
          },
        },
        {
          tag: 'link',
          attrs: {
            rel: 'alternate',
            type: 'application/feed+json',
            title: 'Research and Development (JSON Feed)',
            href: jsonFeedPath,
          },
        },
        {
          tag: 'script',
          attrs: {
            src: scrollRegionsScriptPath,
            defer: true,
          },
        },
      ],
      logo: {
        src: './src/assets/logo.png',
        alt: 'Research and Development',
        replacesTitle: false,
      },
      disable404Route: true,
      social: [
        { icon: 'github', label: 'GitHub', href: 'https://github.com/mcp-tool-shop-org/rnd' },
      ],
      sidebar: [
        {
          label: 'Research briefs',
          items: [{ autogenerate: { directory: 'briefs' } }],
        },
        {
          label: 'The watch (weekly)',
          items: [{ autogenerate: { directory: 'watch' } }],
        },
        {
          label: 'Using the bench',
          items: [{ autogenerate: { directory: 'handbook' } }],
        },
      ],
      customCss: ['./src/styles/starlight-custom.css'],
      components: {
        Search: '@mcptoolshop/site-theme/components/starlight/Search.astro',
      },
    }),
  ],
  vite: {
    plugins: [tailwindcss()],
  },
});
