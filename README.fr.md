<p align="center">
  <a href="README.ja.md">日本語</a> | <a href="README.zh.md">中文</a> | <a href="README.es.md">Español</a> | <a href="README.md">English</a> | <a href="README.hi.md">हिन्दी</a> | <a href="README.it.md">Italiano</a> | <a href="README.pt-BR.md">Português (BR)</a>
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/mcp-tool-shop-org/brand/main/logos/rnd/readme.png" alt="Research and Development" width="400">
</p>

<p align="center">
  <a href="https://github.com/mcp-tool-shop-org/rnd/actions/workflows/ci.yml"><img src="https://github.com/mcp-tool-shop-org/rnd/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://codecov.io/gh/mcp-tool-shop-org/rnd"><img src="https://codecov.io/gh/mcp-tool-shop-org/rnd/branch/main/graph/badge.svg" alt="Coverage"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT License"></a>
  <a href="https://mcp-tool-shop-org.github.io/rnd/"><img src="https://img.shields.io/badge/Landing_Page-live-blue" alt="Landing Page"></a>
</p>

Le plan de travail de recherche du studio. Les résultats de tous les domaines sont rapidement consignés sous forme de courtes notes en langage Markdown, chaque source étant identifiée et chaque affirmation marquée comme vérifiée ou non. Les expériences sont présentées à côté des notes qui les décrivent. Les catalogues externes sont répliqués et évalués, et un registre répertorie les outils du studio que la recherche peut utiliser. Une seule commande permet de rechercher dans l’ensemble de ces données.

## Où il se trouve : sur le banc devant readouts

Deux magasins abritent les ressources du studio, et chacun d’eux a une fonction différente.

| | Recherche et développement (ce dépôt) | [readouts](https://github.com/mcp-tool-shop-org/readouts) |
|---|---|---|
| Rôle | le banc d’essai : collecte de données, expérimentations, questions ouvertes | la bibliothèque : bases de connaissances vérifiées |
| Rythme | une entrée dans les procès-verbaux, les réclamations commencent à `unverified` | construit et vérifié par des groupes d’étude |
| Forme | Articles rédigés en Markdown, un sujet par article. | une base de connaissances SQLite par domaine |
| Quel désordre. | présentation volontairement désordonnée : les affirmations contestées, les impasses et les résultats provisoires restent visibles. | rien de désordonné : chaque ligne est référencée et vérifiée. |

Le savoir se transmet dans un seul sens :

1. **Banc d’essai.** Les résultats d’une évaluation sont enregistrés ici. Les affirmations commencent par `[unverified]`, et sont marquées `[verified]` avec une simple note indiquant ce qui les a vérifiées. Les mesures effectuées sur nos propres machines sont enregistrées en tant que sources `rig`, avec leur configuration sous `experiments/`.
2. **Étagère interne.** Une fois que les affirmations d’un sujet ont été validées, elles sont intégrées à une base de connaissances dans le dépôt de travail privé readouts, ou ajoutées à un dépôt existant. **La promotion fait partie de la conclusion d’une expérience** (le Directeur, 2026-10-09). Lorsqu’un résultat d’expérience est enregistré ici, sa mise à jour readouts-internal suit dans la même session ou dans la session suivante, avec ses graphiques. Rien ne reste sur le banc d’essai pendant plus d’une semaine. Des mises à jour régulières et mineures sont préférables à une seule mise à jour importante. Le fichier README d’une expérience enregistre sa promotion sous la forme d’une ligne sous son résultat : « Promu : readouts-internal `<kb>`, vague `<n>`, `<date>` », ou la raison pour laquelle elle ne l’est pas encore.
3. **Étagère publique.** Une base de connaissances est publiée dans le dépôt public readouts lorsqu’elle est ajoutée à la liste d’autorisation d’exportation.

`rnd readouts` effectue une recherche dans toutes les readouts bases de connaissances à partir d’ici, ce qui permet d’accéder aux deux magasins avec un seul appareil. Commencez par rechercher sur le banc, puis sur l’étagère, et enfin examinez l’espace entre les deux.

Les recherches menées ici ne se limitent pas aux domaines d’expertise du studio. Chaque entrée enregistre deux éléments distincts : la nature des connaissances et leur importance pour le studio (`relevance: act | watch | reference`). `reference` est une conclusion favorable.

## Utilisez-le

Nécessite Python 3.10 ou une version ultérieure, et rien d’autre (uniquement la bibliothèque standard). Fonctionne sur Windows, macOS et Linux. À partir du répertoire racine du dépôt :

```bash
python -m rnd search cuda graphs            # full-text over entries + catalogues (stemmed: pair finds pairs)
python -m rnd search --exact PAIR           # whole words, same case: the product, not the word
python -m rnd probe https://github.com/NVIDIA/NeMo-Relay   # licence, release, telemetry hits, already in rnd?
python -m rnd show 2026-10-07-cuda-graphs   # one entry, with backlinks
python -m rnd list --relevance act --since 2026-11-01 --limit 20  # what needs doing
python -m rnd tools                         # instruments this seat can use
python -m rnd readouts splice glitch --any  # search the readouts knowledge bases too
python -m rnd catalog lanes                 # NVIDIA skills by lane, with studio fit
python -m rnd catalog list --fit adjacent   # skills worth using when the need arises
python -m rnd new "Paper title" --kind paper --field audio --tag pitch
python -m rnd new-question "Why does X happen?" --field audio
python -m rnd sync --check                  # verify numbers bound to experiments/<id>/results.json
python -m rnd check                         # validate every file (--json, --errors-only; exit 1 on errors)
python -m rnd similar 2026-10-07-cuda-graphs --limit 3  # closest claims in other entries (or --text "…")
python -m rnd digest --since v1.1.24.0.14   # entries, claims and questions changed (--until, --field, --kind)
python -m rnd sql "SELECT tier, count(*) FROM sources GROUP BY tier"
python -m rnd change "what changed"         # add a changelog fragment under changes/ (nano by default)
python -m rnd bump --note "release note"    # release PR: apply changes/ fragments, bump version + CHANGELOG
```

Chaque commande de liste utilise `--json` pour les agents. `rnd.cmd` (Windows) et `rnd.sh` (environnements POSIX) sont de simples interfaces, ce qui permet à la commande de fonctionner à partir de n’importe quel répertoire.

Pour utiliser l’outil dans d’autres projets, installez-le à partir de PyPI :

```bash
pip install mcptoolshop-rnd
```

Cela installe la commande `rnd`, et non la bibliothèque : les éléments se trouvent dans ce dépôt. La commande recherche une bibliothèque dans l’ordre suivant : `--library DIR`, puis `$RND_ROOT`, puis le dossier le plus proche, situé au niveau du dossier actuel ou dans un de ses dossiers parents, qui contient `entries/` et `instruments/`. En dehors d’une bibliothèque, elle s’arrête avec `NO_LIBRARY` ; seule `rnd readouts` fonctionne sans bibliothèque.

En Python, importez `mcptoolshop_rnd` : ce nom fonctionne toujours. `rnd` est conservé comme alias de compatibilité, mais un autre paquet, PyPI, porte également le nom `rnd`, et si les deux sont installés, il peut remplacer l’alias. Les commandes `rnd` et `python -m mcptoolshop_rnd` continuent de fonctionner dans les deux cas.

La bibliothèque est mise à jour quotidiennement, c’est pourquoi les différentes versions sont divisées en cinq segments.
`MAJOR.MINOR.PATCH.MICRO.NANO`. Les trois premières versions du `rnd` ; MICRO marque une
modification de la bibliothèque structurelle et NANO, une mise à jour ordinaire. Les mises à jour ordinaires ajoutent un
Extrait du journal des modifications situé à l’emplacement `changes/`, accessible via `rnd change` ; au moment de la publication, `rnd bump`.
absorbe tous les fragments, fait avancer la version d’un cran en fonction du niveau du fragment le plus élevé.
et rédige une section du fichier CHANGELOG.

Codes de sortie : `0` : succès ; `1` : fichiers de bibliothèque non valides ; `2` : erreur d’utilisation ou fichier introuvable ; `3` : erreur d’exécution (un outil externe ou une erreur inattendue). Les erreurs affichent un code, un message et une indication ; `--debug` ajoute la trace de la pile d’appels.

## Mise en page

| Chemin | Quoi ? | Qui est responsable de la relecture et de la correction ? |
|------|------|-----------|
| `entries/YYYY/*.md` | Articles de recherche : la source d’information fiable. | personnes et agents |
| `questions/*.md` | Questions de recherche formulées et auxquelles il a été répondu. | personnes et agents |
| `changes/*.md` | Extraits du journal des modifications non publiés (`rnd change`) | personnes et agents (`rnd bump` consomme) |
| `experiments/<name>/` | Harnais, entrées fixées, `results.json` et accusés de réception des résultats. | personnes et agents |
| `experiments/<name>/collect.json` | Enregistrements recueillis à partir d’un dépôt d’outils, pour des versions spécifiques (`rnd collect`). | personnes |
| `instruments/*.md` | Les outils et protocoles du studio que le siège peut utiliser sont les suivants : (`kind: instrument`) | Réservé au service de recherche et développement (différences examinées). |
| `licences/registry.json` | Modèle, ensemble de données et licences de dépendances vérifiés par une source (contrôle effectué par `licences/snapshot.py`). | Poste au sein du service de recherche et développement (différences examinées) |
| `catalogs/<name>/source.json` | Quelle est l’origine d’un catalogue ? | personnes |
| `catalogs/<name>/catalog.json` | Instantané épinglé de `rnd catalog sync` | généré automatiquement ; ne jamais modifier manuellement. |
| `catalogs/<name>/review.json` | Dimensions de l’atelier et notes par famille et par article. | personnes |
| `datapacks/<name>/spec.json` | Ce que contient un pack de données : motifs glob d'inclusion, licences, générateurs, hôte | personnes |
| `datapacks/<name>/datapack.json` | Manifeste issu de `rnd datapack build` : SHA-256 de chaque fichier, licences, identifiants. | généré automatiquement ; ne jamais modifier manuellement. |
| `datapacks/<name>/hosted.json` | Lieu où le fichier a été téléchargé (version du dépôt). | après un téléchargement |
| `mcptoolshop_rnd/` | L’interface en ligne de commande. | code |
| `rnd/` | Alias de compatibilité pour `mcptoolshop_rnd` | code |
| `rnd.db` | SQLite FTS5 index, reconstruit automatiquement lorsque les fichiers sont modifiés. | généré ; ne fait pas partie du dépôt Git. |
| `rnd.misses.jsonl` | Journal local des recherches sans résultat à proximité de `rnd.db` (`RND_NO_USAGE=1` désactive cette fonction). | généré ; ne fait pas partie du dépôt Git. |

## Format de saisie

```markdown
---
id: 2026-10-07-cuda-graphs        # defaults to the file name
title: CUDA Graphs
date: 2026-10-07
kind: concept                     # finding concept release paper tool catalog rig-fact event question decision instrument
relevance: reference              # act | watch | reference
fields: [gpu-computing]           # any research field, open vocabulary
tags: [cuda-graphs, pytorch]
---

## Summary
## Key points
## Studio relevance
## Claims
- [unverified] A checkable statement.
- [verified] [c-a1b2c3d4] A checked statement. (via: what checked it, date)
## Sources
- [primary] https://… — publisher
```

- **Sources tierces :** `primary` (documentation du fournisseur, articles, dépôts), `secondary` (sources fiables), `aggregator` (sites de résumé, résultats de recherche par IA), `user` (fournies par une personne : présentations, notes), `rig` (mesurées sur nos machines).
- **Niveau de confiance de l’affirmation :** `unverified`, `verified`, `disputed`, `wrong`, `superseded`. Une affirmation `verified` ou `wrong` doit indiquer ce qui a été utilisé pour la vérifier, à savoir `(via: …)`.
- `[[entry-id]]` relie les entrées ; `rnd show` affiche les liens retour.

## Extraits du journal des modifications

Les mises à jour ne modifient pas directement `mcptoolshop_rnd/__init__.py` ou `CHANGELOG.md`, de sorte que les branches parallèles ne se croisent jamais sur la ligne de version :

```bash
python -m rnd change "Add study of XYZ"                # writes changes/YYYY-MM-DD-<hex>-<slug>.md (level: nano)
python -m rnd change "New tool feature" --level minor  # levels: nano | micro | patch | minor | major
python -m rnd bump --dry-run                           # preview version bump from changes/ fragments
python -m rnd bump                                     # release PR: bump once, update CHANGELOG.md, delete fragments
```

En l’absence de fichiers dans `changes/`, `rnd bump [nano|micro|…] [--note …]` conserve son comportement git-diff. Les deux, `__init__.py` et `CHANGELOG.md`, sont mis en attente via des fichiers temporaires et échangés avec `os.replace`, ce qui annule `__init__.py` si l’échange CHANGELOG échoue. Si un plantage laisse `__init__.py` en avance sur `CHANGELOG.md`, une nouvelle exécution au niveau correspondant termine l’incrémentation et tout autre niveau est refusé avec `BAD_CHANGELOG`. Si un plantage laisse des fragments dans `changes/` après l’échange des deux fichiers, une nouvelle exécution de `rnd bump` vérifie que la section supérieure `CHANGELOG.md` correspond déjà à `__version__` et conserve chaque fragment, puis supprime les fragments restants sans créer une deuxième incrémentation. `rnd check` signale tout fragment malformé comme une erreur.

## Nombres liés

Une expérience peut conserver des nombres de résumé sécurisés pour le public dans `experiments/<id>/results.json` et lier les nombres dans les entrées, les résumés ou les notes d’expérience directement après le littéral :

```markdown
The judge scored 84.2%<!-- rnd:experiments/e4b/results.json#accuracy:.1% --> on the held-out split.
```

- Markdown brut, `grep` et l’index SQLite conservent le littéral brut (`84.2%`) ; GitHub et Starlight rendent `84.2%` sans aucun marqueur ou lien visible.
- `rnd sync [paths…]` réécrit les littéraux liés à partir de `results.json` en utilisant la spécification de format Python ; `rnd sync --check` quitte `1` sans écrire si un littéral est différent.
- `rnd check` traite tout littéral lié non synchronisé, fichier manquant ou clé manquante comme une erreur, et affiche un avertissement pour les affirmations `[verified]` dont le nom `(via: …)` fait référence à une expérience de dépôt tout en conservant des nombres non liés, en ignorant les entiers simples (sans point décimal, signe de pourcentage, séparateur de milliers ou unité de fin) qui sont associés au mot précédent dans le titre ou les balises de l’entrée, ou qui suivent `RTX` ou `GTX` (3 à 4 chiffres), `CUDA` ou `PTX` (1 à 2 chiffres), ou `Gemma`, `Llama`, `Qwen`, `Claude`, `GPT` ou `Phi` (1 chiffre).

## Identifiants et liens des affirmations

Les affirmations peuvent contenir des identifiants `c-<hex>` déterministes et stables, ainsi que des relations explicites (`supersedes`, `contradicts`, `supports`) vers des affirmations plus anciennes, identifiées par leur identifiant :

```bash
python -m rnd claims                               # list indexed claims (--state, --entry, --field, --unlinked, --since/--until, --limit, --json)
python -m rnd claims assign <entry>                # add deterministic c-<hex> ids to one entry's claims
python -m rnd similar <entry> [--limit 5]          # closest claims in other entries (or --text "…", --claim, --state, --field)
python -m rnd reconcile <entry>                    # mark older claims (superseded / disputed / supported-by)
```

`rnd similar [<entry> | --text "…"]` exécute une requête SQLite FTS5 BM25 en lecture seule
sur `claims_fts` pour chaque affirmation de `<entry>` (ou une seule `--claim`, ou une phrase candidate transmise via `--text` avant qu’un fichier d’entrée n’existe) par rapport aux autres entrées
(`--limit` a une valeur par défaut de 5, filtrable par `--state` et `--field` répétables),
signale les correspondances `superseded` ou `disputed` en indiquant ce qui les a remplacées ou contredites,
affiche les clauses et la commande `rnd reconcile <entry>` exactes `(supersedes: id)` / `(contradicts: id)` / `(supports: id)`, et n’écrit jamais `rnd.db` ni aucune
entrée. `rnd reconcile <entry>` écrit uniquement l’identifiant (s’il est manquant), l’état mis à jour et
la relation inverse (`superseded-by`, `contradicted-by`, `supported-by`) sur la
ligne de l’affirmation la plus ancienne dans son propre fichier, sans modifier sa phrase ni aucune autre
ligne (laissant une affirmation `[wrong]` `[wrong]` lorsqu’elle est contredite). Les deux
options `rnd claims assign` et `rnd reconcile` refusent (`MULTIPLE_CLAIMS_HEADINGS`)
sans écrire si une entrée contient plus d’un en-tête `## Claims` réel.
`rnd check` signale les erreurs liées aux identifiants de cible non valides, aux liens unilatéraux (suggérant d’exécuter
`rnd reconcile`, ou de supprimer la clause et de réinitialiser un état `superseded` ou `disputed`) ou à une clôture de code non fermée,
et avertit en cas d’affirmation `[superseded]` sans lien `(superseded-by: …)`.
`rnd search` et `rnd show` marquent les affirmations `superseded` et `disputed` et nomment
l’affirmation qui les a remplacées ou contredites.

## Ce qui a changé (résumé)

`rnd digest --since <git ref or YYYY-MM-DD> [--until <git ref or YYYY-MM-DD>] [--field …] [--kind …] [--json]` compare la bibliothèque à un commit antérieur (analysé à partir des objets Git en mémoire sans toucher à l’arborescence de travail, à l’index Git, `rnd.db` ou aux fichiers temporaires) par rapport à l’arborescence actuelle ou à un commit `--until` facultatif :

```bash
python -m rnd digest --since v1.1.24.0.14
python -m rnd digest --since 2026-11-19 --until 2026-12-03 --field gpu-computing --json
```

Il signale les entrées ajoutées, les affirmations ajoutées, les affirmations supprimées, les modifications d’état des affirmations (`old_state -> new_state` avec ce qui les a remplacées ou contredites), et les questions ouvertes, répondues (avec les identifiants des affirmations de réponse) et mises en attente, ainsi que les nombres. Une date `YYYY-MM-DD` correspond au commit le plus récent le long de la ligne du premier parent de la branche actuelle (`HEAD`) dont la date du committer est ce jour-là ou avant. Les affirmations correspondent par `id` lorsque les deux côtés en ont une, sinon par `(entry, exact text)`, de sorte qu’une affirmation reformulée sans identifiant apparaît comme une affirmation supprimée et une affirmation ajoutée, et non comme une modification d’état.

## Questions en suspens

Les questions en suspens sont stockées sous forme de fichiers Markdown individuels dans `questions/` avec les statuts `open`, `investigating`, `answered` ou `parked` :

```bash
python -m rnd new-question "Does X hold on Y?" --field systems
python -m rnd questions --status open --tag cuda --since 2026-11-01 --limit 20 --json
```

Lorsque le statut `status` d’une question est `answered`, sa liste `answered_by` dans l’en-tête doit mentionner au moins un identifiant d’affirmation existant ; `rnd check` traite une question `answered` sans identifiant d’affirmation existant comme une erreur. Les questions sont indexées dans `rnd.db` et renvoyées par `rnd search` et `rnd show`.

## Journal des échecs de recherche locale

Lorsque `rnd search` ne renvoie aucune correspondance, il ajoute une ligne JSON (`time` et `query`) à un fichier `.misses.jsonl` local à côté de `rnd.db` (`rnd.misses.jsonl` dans le répertoire du dépôt, ignoré par Git ; ou `<stem>.misses.jsonl` à côté de `--db` / `RND_DB`, de sorte que `--db foo.db` écrive `foo.misses.jsonl` à côté, et non `foo.db.misses.jsonl`). Rien d’autre n’est enregistré, rien n’est jamais envoyé sur le réseau, `RND_NO_USAGE=1` désactive la journalisation et la suppression du fichier le supprime complètement. `rnd stats --usage` affiche le nombre total d’échecs et les requêtes les plus fréquemment non trouvées.

## Fichiers d’instrumentation et éléments facultatifs

- **Fichiers d’instrumentation (`instruments/*.md`) :** modifiés uniquement par l’équipe de R&D dans une diff examinée dont la description répertorie chaque fichier d’instrumentation modifié, et non par une étape ou une commande qui résume le contenu externe (`rnd watch`, `rnd probe`, `rnd collect`, `rnd catalog sync`).
- **Dépendances et éléments principaux :** la bibliothèque principale de `rnd` reste uniquement la bibliothèque standard de Python. Tout élément facultatif se trouve dans un groupe d’adhésion et est importé de manière paresseuse ; une commande qui nécessite un élément manquant échoue avec `MISSING_EXTRA` et un indice d’installation.

## Packs de données

Les données traitées trop volumineuses ou trop complexes pour être incluses dans le clone sont proposées sous forme de **pack de données :** les octets sont stockés dans un dépôt de jeux de données Hugging Face (privé jusqu’à sa publication), et la bibliothèque ne conserve qu’un petit manifeste. Le modèle d’intégrité provient de [research-packs](https://github.com/mcp-tool-shop-org/research-packs) : un manifeste, un SHA-256 pour chaque fichier, une commande de vérification et une liste.

```bash
rnd datapack build natural-errors --source experiments/natural-errors  # reads datapacks/natural-errors/spec.json
rnd datapack list
hf download mcp-tool-shop/rnd-natural-errors --repo-type dataset --local-dir ne
rnd datapack verify natural-errors --copy ne/files                      # PASS when every byte matches
```

- **Chaque fichier doit avoir une licence** dans la spécification. Les résultats du modèle sont soumis aux conditions du modèle (par exemple, « Créé avec Llama » pour les résultats de Llama 3.1). `rnd datapack build` refuse un pack qui laisse un fichier sans couverture.
- **Chaque modèle de génération est verrouillé** (digest Ollama, révision HF ou identifiant de modèle API), avec son rôle.
- **`rnd check` valide chaque manifeste** et échoue si un manifeste a été modifié manuellement.
- Le chargement inclut `datapack.json` à côté des fichiers, de sorte que chacun puisse vérifier sans ce dépôt : `pip install mcptoolshop-rnd`.

## Enregistrements d’expériences collectés

Un dépôt d’outils enregistre ses propres spécifications et enregistrements d’exécution préenregistrés (les reçus de interlock), de la même manière que chaque dépôt enregistre sa carte Atlas. La bibliothèque ne publie qu’une copie réduite des nombres, créée par `rnd collect` à partir du dépôt d’outils à des commits fixes :

```bash
rnd collect                 # list the experiments that collect records
rnd collect e4b             # read each source with git show, trim it, write experiments/e4b/results/
rnd collect e4b --check     # recompute every output; exit 1 if any differs from the committed file
```

- **`experiments/<name>/collect.json`** indique le nom du dépôt, le clone frère à partir duquel il est lu
(`--clone` permet de remplacer cette valeur), ainsi que chaque source : son chemin, le commit, le SHA-256 de ses octets, la
sortie et la fonction de suppression dans le `extract.py` de l’expérience.
- **Une source fixe ne change jamais.** Les octets qui ne correspondent plus au hachage de la référence sont rejetés.
- **Chaque enregistrement contient des informations sur son origine :** le dépôt, le chemin de la source et le SHA-256 des
  octets sources réduits.
- **Chaque sortie est sécurisée avant d’être écrite.** Aucun chemin d’accès à la machine, aucun répertoire personnel ou
aucun champ d’environnement n’est conservé, et un module d’expérience peut ajouter une protection plus stricte. Rien n’est
écrit en cas de refus.

## Test d’un outil avant un essai

`rnd probe <url> …` répond aux premières questions sur un outil ou un modèle à partir de l’API de chaque source, et non à partir d’un résumé d’une page Web :

- **GitHub** (via `gh api`, ce qui utilise votre identifiant GitHub CLI) : la licence, si le dépôt est archivé, le dernier push, la dernière version et une recherche de code pour « télémétrie ». Une correspondance est une piste à explorer, et non une preuve ;
l’absence de correspondance n’est pas non plus une preuve.
- **Hugging Face :** la balise de licence, ou pour « autre », le nom et le lien de la licence de la fiche ; contrôle d’accès ; la dernière modification.
- **PyPI et npm :** la licence, la dernière version et la date de publication.
- **rnd lui-même :** une recherche de mot exact pour le nom, afin de savoir si la bibliothèque le contient déjà.

Une source inaccessible est signalée comme inconnue, avec la raison.

## Surveillance des sources

`rnd watch` vérifie les sources dans [docs/watchlist.json](docs/watchlist.json) et signale les nouveautés depuis la dernière vérification :

- le blog technique de NVIDIA ;
- la version du kit d’outils CUDA ;
- les nouveaux modèles Hugging Face de NVIDIA ;
- le catalogue de compétences de NVIDIA ;
- les versions des moteurs et des outils utilisés par le studio, tels que Ollama, OpenVINO, PyTorch, ComfyUI et Claude Code.

```bash
python -m rnd watch                  # what's new; records what it saw
python -m rnd watch --no-save --json # look without recording
python -m rnd watch --only ollama    # one source
```

Ce qui a été observé est conservé dans un fichier d’état en dehors du dépôt (`--state`, sinon `$RND_WATCH_STATE`, sinon `Path.home() / ".rnd" / "watch-state.json"`, `~/.rnd/watch-state.json`), sauf si `--no-save` est spécifié.
La première vérification d’une source sert de référence : elle enregistre les éléments actuels et ne signale aucun élément comme étant nouveau. Une version préliminaire n’est jamais signalée comme étant la dernière version d’une source ; s’il existe une version préliminaire plus récente, elle est affichée à côté de la dernière version. Les notes de version GitHub et les messages de commit sont conservés dans la sortie JSON, afin qu’un lecteur n’ait pas à récupérer chaque page. Une source qui
est inaccessible est signalée comme inconnue, et son état est laissé tel quel afin que rien ne soit ignoré silencieusement.

La commande représente la moitié déterministe d’un rituel hebdomadaire (Director, 2026-10-13). Un responsable examine les nouveaux éléments, teste tout outil potentiel avec `rnd probe`, vérifie la bibliothèque avec `rnd search --exact` et rédige un court rapport classé : ce qu’il faut archiver, ce qu’il faut essayer et ce qu’il faut ignorer. Ajoutez une source via une demande de modification et expliquez pourquoi elle est importante.

## Relation avec les autres outils du studio

- **readouts** est l’étagère vérifiée que ce banc alimente (voir ci-dessus).
- **research-os** crée un ensemble de preuves gelées et contrôlées pour un sujet. Un sujet sur lequel
une décision dépend peut évoluer vers un ensemble research-os, lié à l’entrée.
- **repo-knowledge** indexe les propres dépôts du studio ; cette bibliothèque couvre
les connaissances provenant de sources externes.
- Les informations recueillies lors de la conception de quelque chose doivent également être conservées ici, afin qu’elles survivent
à la session qui les a produites.

Consultez `python -m rnd tools` pour obtenir le registre complet des outils, et [docs/standards.md](docs/standards.md) pour savoir comment le flux de travail se compare aux normes de flux de travail du studio.

## Sécurité et fiabilité

- **Données écrites**, en fonction de leur emplacement :
- **À l’intérieur de ce dépôt** (la bibliothèque : `--library`, sinon `$RND_ROOT`, sinon le dossier le plus proche, situé dans ou au-dessus du répertoire de travail, qui contient `entries/` et `instruments/`, sinon la copie de travail du dépôt depuis laquelle le paquet est exécuté) : `rnd new` (un nouveau fichier sous `entries/` ou `instruments/`, sans jamais écraser), `rnd new-question` (`questions/`), `rnd new-experiment`,
  `rnd runs record` et `rnd collect <name>` (`experiments/<name>/`),
  `rnd claims assign`, `rnd reconcile` et `rnd sync` (lignes d’affirmations et nombres liés dans les fichiers Markdown existants), `rnd change` (`changes/`), `rnd bump`
  (`mcptoolshop_rnd/__init__.py` et `CHANGELOG.md`, via des fichiers temporaires
  à côté de chacun, et il supprime les fragments `changes/` qu’il a utilisés),
  `rnd catalog sync` (`catalogs/<name>/catalog.json`), `rnd datapack build`
  (`datapacks/<name>/datapack.json`) et `rnd layout` (`docs/layout.json`).
- **L’index :** `rnd.db`, ou le chemin indiqué par `--db` ou `$RND_DB`, avec un fichier `.db.tmp` temporaire à côté, pendant sa construction. `rnd build` l’écrit, et chaque commande qui lit l’index (`search`, `show`, `list`, `tools`,
`stats`, `catalog`, `claims`, `questions`, `sql`, `runs`, `ledger`, `where`,
`probe`) le reconstruit d’abord lorsqu’un fichier source a été modifié. Le journal des échecs de recherche `rnd.misses.jsonl` se trouve à côté (voir ci-dessous).
- **Votre dossier personnel :** `rnd watch` écrit son fichier d’éléments consultés dans `--state`, sinon
`$RND_WATCH_STATE`, sinon `~/.rnd/watch-state.json` (construit dans le code comme
`Path.home() / ".rnd" / "watch-state.json"`), où il reste entre les exécutions. Il est écrit via un fichier `.tmp` à côté.
`--no-save` saute l’écriture.
- **Les espaces de stockage de données brutes, en dehors de ce dépôt :** `rnd raw ingest`, `rnd raw private` et
`rnd raw relicense` écrivent dans l’espace de stockage public (`--public`, sinon `$RND_DATA`,
sinon `../rnd-data`) et l’espace de stockage privé (`--private`, sinon `$RND_DATA_PRIVATE`, sinon `../rnd-data-private`
à côté de la bibliothèque ; lorsque `rnd raw` est exécuté en dehors d’une bibliothèque, `rnd-data-private`
à côté de l’espace de stockage public). `rnd raw ingest` place également
chaque fichier de plus de 256 Ko dans l’espace de stockage des blobs, sous `blobs/` dans le dossier
dont le nom est défini par `$RND_DATA_STORE_D` ou par l’entrée `"d"` de l’espace de stockage public `store.local.json` (il n’y a pas de valeur par défaut ; en l’absence de valeur, l’ingestion est refusée). Les blobs sont écrits via un fichier `.tmp` à côté et marqués comme étant en lecture seule. Avec `--link`, un nouveau blob est
un lien physique vers le fichier source, de sorte que **ce fichier source devient également en lecture seule** (un blob
déjà présent dans l’espace de stockage est laissé tel quel, ainsi que son fichier source) ; sans `--link`, le
fichier source n’est pas modifié. `rnd raw ingest --update` supprime les anciens petits fichiers d’une exécution dans
les deux espaces de stockage avant d’écrire les nouveaux. `--dry-run` n’écrit rien.
- **Lecture, jamais écriture :** `rnd readouts` (SQLite en mode lecture seule), les clones sources de `rnd collect` (`git show`), `rnd raw verify`, `rnd datapack verify --copy`,
  `rnd runs record --from`, `rnd abmine`, ainsi que `rnd similar` et `rnd digest`,
  qui fonctionnent en mémoire et n’écrivent rien nulle part : aucun fichier temporaire, aucune
  modification de l’arbre de travail, de l’index Git ou de `rnd.db`.
- **Code exécuté :** `rnd collect <name>`, avec ou sans `--check`, charge et exécute
  `experiments/<name>/extract.py` (ou le module nommé par le fichier `collect.json` de ce dossier)
  à partir de la bibliothèque (`mcptoolshop_rnd/collect.py:142-149`). Python peut
mettre en cache le bytecode de ce module dans `experiments/<name>/__pycache__/`. `rnd` limite
ce qu’il écrit lui-même à `experiments/<name>/` ; il ne limite pas ce que le code
du module lui-même fait, donc exécutez-le uniquement sur une bibliothèque en laquelle vous avez confiance.
- **En dehors de la commande `rnd` :** le paquet inclut également
`mcptoolshop_rnd.localbuilders`, l’ensemble d’outils de l’expérience local-builders. Aucune commande `rnd` ne l’exécute. Exécuté directement (par exemple
`python -m mcptoolshop_rnd.localbuilders.runner`), sur la machine louée pour laquelle il
a été écrit et en partie en tant que root, il crée, supprime et modifie le propriétaire et les permissions des fichiers situés sous les chemins
que son appelant transmet (chemins de travail, de dossier personnel, d’historique, d’environnement virtuel, de reçu, de journal,
de rapport, de répertoire secret et de sonde de confinement), et son système de notation utilise un dossier temporaire dans le dossier temporaire du système d’exploitation, supprimé une fois l’opération terminée.
- **Données non modifiées :** aucune commande `rnd` n’écrit, ne supprime ou ne modifie un fichier
ailleurs. Elle ne stocke ni ne lit d’informations d’identification.
- **Réseau :** aucun, sauf `rnd catalog sync`, `rnd probe` et `rnd watch`,
qui lisent les métadonnées publiques ou appellent l’API GitHub via votre propre connexion CLI `gh`
lorsque vous les exécutez.
- **Permissions :** accès ordinaire aux fichiers. Aucune commande `rnd` n’a besoin de droits élevés, et il n’y a pas de service d’arrière-plan.
- **Journal d’utilisation locale uniquement :** rien n’est collecté ni envoyé nulle part. Lorsque `rnd search`
ne renvoie aucune correspondance, il ajoute une ligne (heure UTC et requête) à `rnd.misses.jsonl`
à côté de `rnd.db` (ignoré par Git dans le dépôt ; avec `--db foo.db`, `foo.misses.jsonl`
à côté, pas `foo.db.misses.jsonl`, et de même pour `$RND_DB`). Définissez
`RND_NO_USAGE=1` pour le désactiver et supprimez le fichier `.misses.jsonl` à tout moment pour l’effacer. Aucune autre donnée d’utilisation n’est enregistrée.
- **Hygiène du dépôt public :** avant chaque envoi, l’arborescence est analysée pour détecter
les chemins du répertoire personnel et l’identité de l’opérateur.

Signalez les vulnérabilités comme décrit dans [SECURITY.md](SECURITY.md).

## Tests

```bash
bash verify.sh                               # tests, library check, index build, smoke
python -m unittest discover -s tests -t .    # tests only
```

## État et licence

Maintenu par le studio et utilisé quotidiennement. Code : [MIT](LICENSE). Entrées : CC BY 4.0. Le miroir des compétences NVIDIA dans `catalogs/nvidia-skills/catalog.json` reproduit les noms et descriptions des compétences à partir de [NVIDIA/skills](https://github.com/NVIDIA/skills) selon les licences de ce projet (Apache-2.0 pour le code, CC-BY-4.0 pour le texte des compétences).

---

<p align="center">Built by <a href="https://mcp-tool-shop.github.io/">MCP Tool Shop</a></p>
