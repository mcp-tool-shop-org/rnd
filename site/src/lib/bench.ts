import { readFileSync } from 'node:fs';
import path from 'node:path';

export interface BenchClaim {
  id: string;
  state: string;
  text: string;
  via: string;
  relations: Record<string, string[]>;
}

export interface BenchFlatClaim extends BenchClaim {
  entry_id: string;
  entry_title: string;
  entry_date: string;
  entry_kind: string;
  entry_relevance: string;
  entry_fields: string[];
}

export interface BenchSource {
  tier: string;
  url: string;
  label: string;
}

export interface BenchEntry {
  id: string;
  path: string;
  title: string;
  date: string;
  kind: string;
  relevance: string;
  status: string;
  fields: string[];
  tags: string[];
  summary: string;
  relevance_note: string;
  claims: BenchClaim[];
  sources: BenchSource[];
  links: string[];
  backlinks: string[];
}

export interface BenchInstrument {
  id: string;
  path: string;
  title: string;
  date: string;
  relevance: string;
  fields: string[];
  tags: string[];
  instrument_status: string;
  when: string;
  where: string;
  invoke: string;
  summary: string;
}

export interface BenchExperiment {
  name: string;
  title: string;
  status: string;
  template: string;
  design: string;
  has_readme: boolean;
  summary: string;
  promoted: string;
  runs_count: number;
  charts: string[];
  path: string;
}

export interface BenchChart {
  slug: string;
  title: string;
  svg: string;
  png: string;
  width: number;
  height: number;
  svg_sha256: string;
  png_sha256: string;
  briefs: Array<{ slug: string; title: string }>;
}

export interface BenchCatalogItem {
  catalog: string;
  name: string;
  family: string;
  lanes: string[];
  fit: string;
  license: string;
  description: string;
  note: string;
  url: string;
}

export interface BenchDataset {
  generated_at: string;
  version: string;
  repo_url: string;
  stats: {
    entries_total: number;
    instruments_total: number;
    indexed_total: number;
    questions_total: number;
    claims_total: number;
    claims_by_state: Record<string, number>;
    sources_total: number;
    sources_by_tier: Record<string, number>;
    experiments_total: number;
    experiments_with_readme: number;
    charts_total: number;
    catalog_total: number;
    by_kind: Record<string, number>;
    by_relevance: Record<string, number>;
    top_fields: Array<{ field: string; count: number }>;
  };
  entries: BenchEntry[];
  claims: BenchFlatClaim[];
  instruments: BenchInstrument[];
  experiments: BenchExperiment[];
  charts: BenchChart[];
  catalog: {
    meta: {
      name: string;
      title: string;
      upstream: string;
      ref: string;
      synced_at: string;
      license: string;
      count: number;
      lanes: Array<{ title: string; count?: number }>;
    } | null;
    items: BenchCatalogItem[];
  };
}

let cached: BenchDataset | null = null;
let cachedPath: string | null = null;

export function resetBenchDatasetCache(): void {
  cached = null;
  cachedPath = null;
}

export function loadBenchDataset(dataPath?: string): BenchDataset {
  const resolvedPath = dataPath
    ? path.resolve(dataPath)
    : path.resolve(process.cwd(), 'src', 'generated', 'bench-data.json');
  if (cached && cachedPath === resolvedPath) return cached;
  cached = JSON.parse(readFileSync(resolvedPath, 'utf8')) as BenchDataset;
  cachedPath = resolvedPath;
  return cached;
}
