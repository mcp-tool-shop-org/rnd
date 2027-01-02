# rnd: how it works

Mapped at 2027-01-02 from commit 90a2d59 by Atlas 1.28.0.

## What this is

The studio research bench: Markdown entries with tiered sources and checked claims, rig experiments, an instrument registry and rated catalogues, indexed and searched by the rnd CLI (Python, standard library only). (written by a person)

18 parts, mostly Python (164 files), shell (30), JavaScript (9), TypeScript (9), Astro (7), CSS (2), HTML (2) and PowerShell (1). Work enters through 6 doors; CI and Release each reach 9 parts, and CI is followed because a pull request goes through it. It publishes to PyPI. It deploys a site to GitHub Pages. People run rnd.

## What changed since 2027-01-02 (13085aa)

- CI's pull request trigger now also names `CHANGELOG.md`, `CONTRIBUTING.md`, `LICENSE`, `README.md`, `SECURITY.md`, `briefs/**`, `changes/**`, `datapacks/**`, `docs/**`, `questions/**`, `site/astro.config.mjs`, `site/package-lock.json`, `site/package.json` and `site/src/**`.
- CI's push trigger now also names `CHANGELOG.md`, `CONTRIBUTING.md`, `LICENSE`, `README.md`, `SECURITY.md`, `briefs/**`, `changes/**`, `datapacks/**`, `docs/**`, `questions/**`, `site/astro.config.mjs`, `site/package-lock.json`, `site/package.json` and `site/src/**`.
- 11 files changed content, across 5 parts.

## What comes in

1. **CI.** On a pull request to main touching 37 paths; on a push to main touching 37 paths; or by hand. Runs mcptoolshop_rnd/__main__.py, verify.sh, experiments/ and 39 more; checks mcptoolshop_rnd/, fuzz/, licences/ and 6 more.
2. **Release.** When a tag matching `v*` is pushed; or by hand. Runs mcptoolshop_rnd/__init__.py, verify.sh, experiments/ and 39 more; checks mcptoolshop_rnd/.
3. **Deploy site to GitHub Pages.** On a pull request to main touching 7 paths; on a push to main touching 7 paths; or by hand. Runs mcptoolshop_rnd/__main__.py, site/scripts/export-bench.mjs, site/scripts/verify-site.mjs and 15 more.
4. **Weekly Watch Scout.** On a schedule (`0 6 * * 1`), Monday at 06:00 UTC; or by hand. Runs scripts/weekly_watch_scout.py.
5. **OpenSSF Scorecard.** On a `branch_protection_rule` event; on a schedule (`41 15 * * 5`), Friday at 15:41 UTC; or by hand. Runs no file this map can see.
6. **rnd** (a command people run). Runs mcptoolshop_rnd/cli.py.

## What happens through CI

1. The workflow runs experiments/ in experiments, mcptoolshop_rnd/__main__.py in mcptoolshop_rnd, verify.sh in the repository root and tests/ in tests; it checks fuzz/ in fuzz, licences/ in licences, mcptoolshop_rnd/ in mcptoolshop_rnd, rnd/ in rnd, scripts/ in scripts and site/scripts/render_chart_pngs.py in site.
2. It writes to experiments/charts/, experiments/colab-golden-path/figures.json, experiments/e4b/results/, experiments/kev-judge-finetune/results/summary.json, experiments/natural-errors/data/, experiments/ollama-cuda-backend/, experiments/verifier-gold/crossfamily/ and site/public/charts/.
3. It also writes to experiments/agent-ab-harness/results/, experiments/data-designer/runs/phase0-smoke.json, experiments/ollama-cuda-backend/diag-analysis.json and 1 more place, which are not tracked.
4. It uploads coverage to Codecov.

## Who reads the results

- **experiments/** is read by docs/layout.json (found by text) and verify.sh (found by text), and by 2 tests.
- **site/public/charts/** is read by site/scripts/verify-site.mjs, and by 1 test.

## The other doors

**Release** runs mcptoolshop_rnd/__init__.py, verify.sh, experiments/ and 39 more, checks mcptoolshop_rnd/, reaches fuzz, licences, rnd, scripts and site, writes to experiments/charts/, experiments/colab-golden-path/figures.json, experiments/e4b/results/, experiments/kev-judge-finetune/results/summary.json, experiments/natural-errors/data/, experiments/ollama-cuda-backend/, experiments/verifier-gold/crossfamily/ and site/public/charts/, and to experiments/agent-ab-harness/results/, experiments/data-designer/runs/phase0-smoke.json, experiments/ollama-cuda-backend/diag-analysis.json and 1 more place, which are not tracked, publishes to PyPI, creates a GitHub release, and uploads release-assets/* and files named at run time to the release.

**Deploy site to GitHub Pages** runs mcptoolshop_rnd/__main__.py, site/scripts/export-bench.mjs, site/scripts/verify-site.mjs and 15 more, writes to site/public/data/ and site/src/generated/, which are not tracked, and deploys the site on a push to main or by hand.

**Weekly Watch Scout** runs scripts/weekly_watch_scout.py, reaches mcptoolshop_rnd, and opens an issue.

**OpenSSF Scorecard** runs no file this map can see and uploads a SARIF report to code scanning.

**rnd** (a command people run) runs mcptoolshop_rnd/cli.py.

## What breaks what

- **mcptoolshop_rnd** is imported by 4 parts (experiments, fuzz, rnd, scripts), and by 1 more only from tests, is run as a child process by 1 part (site), and sits on the path of 5 doors.
- **scripts** is imported only from tests, by 1 part (tests), and sits on the path of 3 doors.
- **site** is imported only from tests, by 1 part (tests), and sits on the path of 3 doors.
- **experiments** is imported only from tests, by 1 part (tests), and sits on the path of 2 doors.
- **fuzz** is imported only from tests, by 1 part (tests), and sits on the path of 2 doors.
- **licences** is imported only from tests, by 1 part (tests), and sits on the path of 2 doors.
- **experiments/natural-errors/data/** is written by experiments and read by experiments, and by 1 test; a hand edit reaches every reader.
- **experiments/e4b/results/** is written by experiments and read by experiments, and by 1 test; a hand edit reaches every reader.

the repository root holds only shell files, which this map does not read, so what uses it cannot be seen.

## What tends to change together

- **experiments/atlas-mcp-utility/run.py** and **tests/test_atlas_mcp_utility_run.py** changed together in 15 of 15 commits.
- **mcptoolshop_rnd/localbuilders/contain.py** and **mcptoolshop_rnd/localbuilders/runner.py** changed together in 6 of 9 commits, inside the mcptoolshop_rnd part.
- **mcptoolshop_rnd/numbers.py** and **tests/test_rnd_1_2.py** changed together in 4 of 7 commits, and the tests part imports the mcptoolshop_rnd part.
- **mcptoolshop_rnd/localbuilders/contain.py** and **mcptoolshop_rnd/localbuilders/score.py** changed together in 5 of 9 commits, inside the mcptoolshop_rnd part.
- **mcptoolshop_rnd/localbuilders/contain.py** and **tests/test_localbuilders.py** changed together in 8 of 16 commits, and the tests part imports the mcptoolshop_rnd part.

7 files changed together with their own tests, as expected.

Confidence is low: fewer than 25 source files reach 10 revisions in the window.

Window: 180 days; a pair counts from 3 shared commits, since 13 source files reach 10 revisions; the floor rises to 10 when 25 do.

## What no test touches

Every code part this map reads is imported by at least one test.

the repository root holds only shell files, which this map does not read, so whether a test touches it cannot be seen.

## Written but never read

- **experiments/charts/** holds files written by experiments/charts/make_charts.py and read by nothing else this map can name: experiments/embeddinggemma-2/harness/score.py and mcptoolshop_rnd/store.py read `*.json` under a directory chosen at run time, which may include it.
- **experiments/colab-golden-path/figures.json** is written by experiments/colab-golden-path/figures.py and read by nothing else this map can name: experiments/embeddinggemma-2/harness/score.py and mcptoolshop_rnd/store.py read `*.json` under a directory chosen at run time, which may include it.
- **experiments/natural-errors/data/baselines_p1.json** is written by experiments/natural-errors/baselines_p1.py and read by nothing else this map can name: experiments/embeddinggemma-2/harness/score.py and mcptoolshop_rnd/store.py read `*.json` under a directory chosen at run time, which may include it.
- **experiments/natural-errors/data/corrections.json** is written by experiments/natural-errors/build_corrections.py and read by nothing else this map can name: experiments/embeddinggemma-2/harness/score.py and mcptoolshop_rnd/store.py read `*.json` under a directory chosen at run time, which may include it.
- **experiments/ollama-cuda-backend/** holds files written by experiments/ollama-cuda-backend/diag_test-v4-draft.py and read by nothing else this map can name: experiments/embeddinggemma-2/harness/check_grades.py, experiments/embeddinggemma-2/harness/grading.py, experiments/embeddinggemma-2/harness/score.py and 2 more files read `*.json`, `*.jsonl` and `experiments/**/*.md` under a directory chosen at run time, which may include it.
- **experiments/verifier-gold/crossfamily/** holds files written by experiments/verifier-gold/crossfamily/run_labeller.py and read by nothing else this map can name: experiments/embeddinggemma-2/harness/check_grades.py, experiments/embeddinggemma-2/harness/grading.py, experiments/embeddinggemma-2/harness/score.py and 2 more files read `*.json`, `*.jsonl` and `experiments/**/*.md` under a directory chosen at run time, which may include it.
- **experiments/verifier-gold/crossfamily/blind_key.json** is written by experiments/verifier-gold/crossfamily/make_sample.py and read by nothing else this map can name: experiments/embeddinggemma-2/harness/score.py and mcptoolshop_rnd/store.py read `*.json` under a directory chosen at run time, which may include it.
- **experiments/verifier-gold/crossfamily/sample.jsonl** is written by experiments/verifier-gold/crossfamily/make_sample.py and read by nothing else this map can name: experiments/embeddinggemma-2/harness/check_grades.py and experiments/embeddinggemma-2/harness/grading.py read `*.jsonl` under a directory chosen at run time, which may include it.

## Helpers that look duplicated

These are candidates from names and call order, not a judgement.

- **main** is exported by 3 parts (experiments, mcptoolshop_rnd and scripts); with the same name in this many parts it is most likely a shared contract, not a copy.

## Generated, never hand-edited

- **experiments/charts/** holds files written by experiments/charts/make_charts.py.
- **experiments/colab-golden-path/figures.json** is written by experiments/colab-golden-path/figures.py.
- **experiments/e4b/results/** is written by experiments/e4b/extract.py.
- **experiments/kev-judge-finetune/results/summary.json** is written by experiments/kev-judge-finetune/summarise.py.
- **experiments/natural-errors/data/** is written by experiments/natural-errors/build.py, except experiments/natural-errors/data/answers.json, experiments/natural-errors/data/questions.json, experiments/natural-errors/data/screen.json, experiments/natural-errors/data/screen_ctx_pilot.json, experiments/natural-errors/data/screen_extra.json and experiments/natural-errors/data/selection.json, which it reads and people write.
- **experiments/natural-errors/data/baselines_p1.json** is written by experiments/natural-errors/baselines_p1.py.
- **experiments/natural-errors/data/corrections.json** is written by experiments/natural-errors/build_corrections.py.
- **experiments/natural-errors/data/split.json** is written once by experiments/natural-errors/make_split.py when absent.
- **experiments/ollama-cuda-backend/** holds files written by experiments/ollama-cuda-backend/diag_test-v4-draft.py, except experiments/ollama-cuda-backend/diag_test-v4-draft.py, which it reads and people write.
- **experiments/ollama-cuda-backend/diag/** holds files written by experiments/ollama-cuda-backend/diag/diag_test.py (a test), except experiments/ollama-cuda-backend/diag/diag_test.FROZEN.sha256 and experiments/ollama-cuda-backend/diag/diag_test.py, which it reads and people write.
- **experiments/verifier-gold/crossfamily/** holds files written by experiments/verifier-gold/crossfamily/run_labeller.py.
- **experiments/verifier-gold/crossfamily/blind_in.json** is written by experiments/verifier-gold/crossfamily/make_sample.py.
- **experiments/verifier-gold/crossfamily/blind_key.json** is written by experiments/verifier-gold/crossfamily/make_sample.py.
- **experiments/verifier-gold/crossfamily/sample.jsonl** is written by experiments/verifier-gold/crossfamily/make_sample.py.
- **licences/registry.json** has a block written by licences/snapshot.py.
- **site/public/charts/** is written by experiments/charts/make_charts.py.
- **site/public/charts/png-manifest.json** has a block written by site/scripts/render_chart_pngs.py.

## Hand-authored

People write .claude/, .github/, changes/, docs/, entries/, instruments/ and questions/. The data in catalogs/ and datapacks/ is written by no code this map names; 32 writes with paths built at run time may land here.

## Where to start

.github/workflows/ci.yml → mcptoolshop_rnd/__main__.py → mcptoolshop_rnd/cli.py

Read those in order to follow one pull request end to end.

## What this map cannot see

- 16 imports could not be resolved: `experiments/data-designer/tests/test_lockdown.py` imports `egress`, which is no module on its import path and no declared dependency; `experiments/data-designer/tests/test_lockdown.py` imports `studio_lock`, which is no module on its import path and no declared dependency; `experiments/distill-ladder/make_ladder_v2.py` imports a path built at run time; and 13 more.
- 32 writes and 43 reads use paths built at run time and are not named here.
- 10 writes go to places this repository does not track, so they are not listed as generated.
- 48 writes and 179 reads go to a path their caller passes, not to this repository.
- 23 reads go to the directory the command is run in, not to this repository.
- 3 reads go to the directory the command is run in or a path their caller passes, not to this repository.
- 2 reads go to the home directory (.claude/), not to this repository.
- 1 command is built at run time and not followed.
- Readers marked (found by text) come from scanning unparsed files.
- Statistics confidence is low: fewer than 25 source files reach 10 revisions in the window.

Regenerate with `npx --yes @dogfood-lab/atlas map`.
