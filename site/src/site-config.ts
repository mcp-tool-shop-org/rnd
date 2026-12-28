import type { CodeCardSectionDef, PackageLinkFields } from '@mcptoolshop/site-theme';

export interface RndSiteConfig extends PackageLinkFields {
  title: string;
  description: string;
  logoBadge: string;
  brandName: string;
  repoUrl: string;
  ogImage: string;
  ogImageWidth: number;
  ogImageHeight: number;
  ogImageAlt: string;
  footerText: string;
  sections: [CodeCardSectionDef];
}

export const config: RndSiteConfig = {
  title: 'Research and Development',
  description:
    "The studio's research bench: tiered-source Markdown entries, source-audited licences, claim links, rig experiments, a rebuildable SQLite index, an instrument registry, and rated external catalogues.",
  logoBadge: 'RD',
  brandName: 'rnd',
  repoUrl: 'https://github.com/mcp-tool-shop-org/rnd',
  packageUrl: 'https://pypi.org/project/mcptoolshop-rnd/',
  packageLabel: 'PyPI',
  ogImage: 'https://mcp-tool-shop-org.github.io/rnd/og-card.png',
  ogImageWidth: 1200,
  ogImageHeight: 630,
  ogImageAlt: 'Research and Development — MCP Tool Shop open research bench',
  footerText:
    'MIT Licensed (code) · CC BY 4.0 (entries) — built by <a href="https://mcp-tool-shop.github.io/" class="rounded-sm text-muted underline underline-offset-2 hover:text-heading focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">MCP Tool Shop</a>',

  sections: [
    {
      kind: 'code-cards',
      id: 'use-it',
      title: 'Use it',
      cards: [
        {
          title: 'Search before you research',
          code: 'python -m rnd search cuda graphs\npython -m rnd readouts listener --any\npython -m rnd probe https://github.com/NVIDIA/NeMo-Relay',
        },
        {
          title: 'Launch the local Research Bench',
          code: 'python -m rnd serve --port 8765\npython -m rnd bench export --out bench.json\npython -m rnd claims list --state disputed',
        },
        {
          title: 'File, link and validate',
          code: 'python -m rnd new "Title" --kind finding --field audio\npython -m rnd claims assign <entry> && python -m rnd similar <entry>\npython -m rnd check   # exit 1 on any error',
        },
        {
          title: 'Track changes and verify',
          code: 'python -m rnd digest --since 2026-12-01\npython -m rnd change "what changed" && python -m rnd bump --dry-run\nbash verify.sh   # tests, check, build, smoke',
        },
      ],
    },
  ],
};
