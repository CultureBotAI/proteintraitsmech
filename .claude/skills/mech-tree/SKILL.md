---
name: mech-tree
description: Build, refresh, and verify an interactive Mech category tree with record-level typed relationships. Use for ProteinTraitsMech or to adapt the same view to another Mech knowledge base.
---

# Mech tree

Choose the route that matches the data. ProteinTraitsMech has a live, sharded browser index. A smaller Mech, a named subset or an offline handoff can use the portable renderer.

To install this skill outside the repository, copy its directory with symlinks dereferenced (for example, `cp -RL .claude/skills/mech-tree /path/to/skills/`). The standalone renderer then has its own viewer and stylesheet.

## Refresh ProteinTraitsMech

From the project root run `just build-docs`, then run `python3 -m http.server --bind 127.0.0.1 --directory docs` and open `http://localhost:8000/trait-tree.html`. For a network preview use HTTPS, which enables the Web Crypto record lookup. The normal Pages build runs the same index generator. A data-only update flows through the existing facets, record shards and detail buckets. The tree requires no curated copy of the taxonomy. Keep the view linked from both the homepage and record browser.

Use the index from the intended revision. An ignored `docs/data/` left by a previous build can open successfully and still show an old hierarchy. Check the root count, axis and category counts against the fresh `data/facets.json`. Open a real record with a known outgoing relation, follow the target, then navigate back. Confirm that opening the root alone does not download record shards. Compare a changed category or edge with its source YAML when updating a release.

The PTM adapter in `docs/trait-tree-adapter.js` maps axis and category to navigation and consumes the existing indexer's typed edges. The browser uses different predicates for subclass, membership and other relationships. A record can have several targets, including targets in other categories or outside the catalogue.

To preview the current viewer against the **published** PTM catalogue, run `python3 /path/to/mech-tree/scripts/preview_ptm.py --docs docs --output protein-trait-tree.html` from the PTM checkout. Open that HTML directly. It fetches index data from Pages when online, and the navigation and full-record links open the public site.

## Make a tree for another Mech

Start from its schema and existing browser export. Identify a stable record ID, human-readable label, one top-level grouping, category memberships, and directed source relationship fields. Use the source predicate when available. If a source supplies only a target name, preserve the name and scope it appropriately. Only use a local record ID when the source or a verified mapping resolves the target.

For small collections, write a JSON object with a `title` and a `records` array. Each record has `id`, `label`, `group` and a `categories` array. An optional `url` opens the source record. Each optional `relations` entry has a `predicate`, a `target` ID or source key, and an optional `label`. Use absolute HTTP(S) source links. Preserve distinct IDs with the same display label. Multiple categories can contain one record, so category counts can sum to more than the number of records.

```bash
python3 /path/to/mech-tree/scripts/render_tree.py mech-records.json --output mech-tree.html
```

Open the resulting HTML directly. It embeds data and viewer assets. For a full-size collection with its own web index, supply the viewer's `groups`, paged `records`, exact `record` and `browse` methods through a repository-specific adapter, as PTM does. Retrieve the selected record's relationships on demand.

If the tree covers classification and the full record holds other relationships, set the adapter's optional `relationshipsNote` to explain where readers can find them. The viewer displays this plain text when the selected record has no relationships in the tree.

For an external relationship, provide its display `label` and source `url` when available. The portable adapter checks the target against its record index. A custom adapter can set `targetLocal: false` when it knows the target is outside its catalogue. The viewer links the label directly to a usable source URL. Without one, the identifier and any distinct label appear as plain text. Local targets retain their record route and can also provide a source link.

For DisMech, the [single-disease projection](scripts/dismech_record.jq) accepts a Disease object in JSON. Run `jq -f /path/to/mech-tree/scripts/dismech_record.jq disease.json > mech-records.json`, then render it as above. A disease's `category` groups the disease record and `parents` describes its declared parents. The projection also includes the record's pathophysiology and phenotypes. It preserves the direction of mechanism `downstream` and phenotype `sequelae` links and scopes component identifiers to that disease. Expanding to a collection requires resolving inter-disease references against that collection's identifiers. Validate the first record from source to screen before expanding.
