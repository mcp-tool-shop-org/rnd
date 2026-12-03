import type { SiteConfig } from '@mcptoolshop/site-theme';

export const config: SiteConfig = {
  title: 'Research and Development',
  description:
    "The studio's research bench: tiered-source Markdown entries, source-audited licences, claim links, rig experiments, a rebuildable SQLite index, an instrument registry, and rated external catalogues.",
  logoBadge: 'RD',
  brandName: 'rnd',
  repoUrl: 'https://github.com/mcp-tool-shop-org/rnd',
  footerText:
    'MIT Licensed (code) · CC BY 4.0 (entries) — built by <a href="https://mcp-tool-shop.github.io/" style="color:var(--color-muted);text-decoration:underline">MCP Tool Shop</a>',

  hero: {
    badge: 'Open research · Python 3.10+, stdlib only',
    headline: 'The research bench.',
    headlineAccent: 'Readouts is the shelf.',
    description:
      'Findings from any field land here fast, with every source tagged by tier, every claim carrying its check state and relation links, and every model or dependency licence read at source. Rig experiments, data-pack manifests, and open questions sit beside the entries they test. When a topic holds up, it moves on to <a href="https://github.com/mcp-tool-shop-org/readouts">readouts</a>, the verified knowledge bases.',
    primaryCta: { href: '#use-it', label: 'See the commands' },
    secondaryCta: { href: 'handbook/', label: 'Read the Handbook' },
    previews: [
      { label: 'Search', code: 'python -m rnd search cuda graphs' },
      { label: 'Probe', code: 'python -m rnd probe https://github.com/NVIDIA/NeMo-Relay' },
      { label: 'Digest', code: 'python -m rnd digest --since 2026-12-01' },
    ],
  },

  sections: [
    {
      kind: 'features',
      id: 'features',
      title: 'What it holds',
      subtitle: 'Messy on purpose, and honest about it.',
      features: [
        {
          title: 'Tiered sources & audited licences',
          desc: 'Every source is primary, secondary, aggregator, user or rig. AI search output is never passed off as primary, and licences/registry.json checks quoted terms at source.',
        },
        {
          title: 'Claims, links & bound numbers',
          desc: 'Claims carry deterministic c-<hex> ids, supersedes/contradicts/supports links (rnd similar, rnd reconcile), and experiment numbers bound directly to results.json via rnd sync.',
        },
        {
          title: 'Rig experiments, runs & data packs',
          desc: 'Measurements keep their harness, budgets (rnd runs, rnd ledger), collected tool receipts (rnd collect), and SHA-256 data-pack manifests (rnd datapack) under git.',
        },
        {
          title: 'One search, two stores',
          desc: 'rnd search indexes entries, open questions, and rated catalogues in SQLite FTS5; rnd readouts searches every verified knowledge base read-only from the same seat.',
        },
        {
          title: 'Probe & watch upstream sources',
          desc: 'rnd probe inspects GitHub, Hugging Face, PyPI, and npm metadata directly before a trial, and rnd watch tracks upstream releases and feeds between runs.',
        },
        {
          title: 'Instrument registry & rated catalogues',
          desc: 'Review-gated instruments/*.md list the studio tools research can invoke, beside pinned external catalogues rated for studio fit.',
        },
      ],
    },
    {
      kind: 'data-table',
      id: 'pipeline',
      title: 'From bench to shelf',
      subtitle: 'Knowledge moves one way.',
      columns: ['Stage', 'Where', 'What happens'],
      rows: [
        ['Bench', 'rnd (this repo)', 'A finding lands as an entry; claims start unverified; rig measurements get a harness, bound numbers, and audited licences.'],
        ['Internal shelf', 'readouts, private working repo', 'A topic whose load-bearing claims hold up is built into a knowledge base, or added to one, with its charts.'],
        ['Public shelf', 'readouts, public repo', 'A knowledge base is published when it joins the export allow-list.'],
      ],
    },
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
          title: 'File, link and validate',
          code: 'python -m rnd new "Title" --kind finding --field audio\npython -m rnd claims assign <entry> && python -m rnd similar <entry>\npython -m rnd check   # exit 1 on any error',
        },
        {
          title: 'Track changes and ask the index',
          code: 'python -m rnd digest --since 2026-12-01\npython -m rnd list --relevance act\npython -m rnd stats --json',
        },
        {
          title: 'Fragment bump and verify',
          code: 'python -m rnd change "what changed"\npython -m rnd bump --dry-run\nbash verify.sh   # tests, check, build, smoke',
        },
      ],
    },
  ],
};
