# Four Arabidopsis Calvin-cycle reactions in frozen Swiss-Prot

All four selected PTM Rhea master reactions had empty canonical example lists at
`16a6d533cb14575df83f758ab80e5e9608abdad5`. Each had a reviewed Arabidopsis
protein with the exact Rhea cross-reference in a primary catalytic-activity
block in Swiss-Prot 2026_03. The compressed DAT and canonical FASTA digests were
verified and the two sources agreed on the complete sequence and sequence version
of every protein. Two proteins already had matching entries in the pinned PTM
registry. These are whole-protein discovery results. The canonical count gained
by this run is zero.

| PTM reaction | Calvin-cycle protein | UniProt accession | Length / sequence version | Evidence attached to this reaction in the DAT | PTM registry |
| --- | --- | --- | --- | --- | --- |
| RHEA:23124 | RuBisCO large subunit | O03042 | 479 / 1 | ECO:0000255 (HAMAP rule MF_01338) and ECO:0000305 (PMID 29372894) | Exact |
| RHEA:19365 | Phosphoribulokinase | P25697 | 395 / 1 | Reviewed entry, no explicit ECO on reaction | Exact |
| RHEA:17461 | Sedoheptulose-1,7-bisphosphatase | P46283 | 393 / 1 | Reviewed entry, no explicit ECO on reaction | Missing |
| RHEA:11064 | Chloroplastic fructose-1,6-bisphosphatase 1 | P25851 | 417 / 2 | ECO:0000305 | Missing |

For discovery, PTM's existing evidence policy admits the reviewed-entry case for
untagged reactions. Qualification requires the exact-accession verified fetch,
source and review gates of the [whole-protein workflow](uniprot-organism-protein-grounding-plan.md).
The four preselected chloroplast enzymes give a functional check on that discovery
route. The panel is too small and too selective to estimate acceptance across Rhea.

## Reproduce

Use the project's Python environment, Git objects for the pinned PTM commit,
and the DAT and canonical FASTA from the [Swiss-Prot 2026_03 distribution](https://ftp.uniprot.org/pub/databases/uniprot/previous_releases/release-2026_03/knowledgebase/uniprot_sprot-only2026_03.tar.gz).
The program verifies the input digests and reads the original trait YAML and protein registry directly
from the pinned Git commit. The single-protein run expects SHA-256
`50cddd5077849ea3a536e9031d6da19808ca24dcf457811cd06f872e48d6dbb7`.

```sh
python scripts/adhoc/stage_calvin_rhea_examples.py --dat /path/to/uniprot_sprot.dat.gz --fasta /path/to/uniprot_sprot.fasta.gz > canary.json
shasum -a 256 canary.json
```

After verifying the canary, repeat the same command with `--panel`. Its JSON
includes release pins, one hash for each source protein record and trait, full
sequence identities, individual reaction evidence, and registry holds. Its
SHA-256 is `bcfb0938c6b37d25cb17c1952fbb7f205f02d276c13c763299511c61f5dc1e8c`.
Repeating the command should give byte-identical JSON. The script writes the
receipt to standard output. Accessions, reaction annotations and evidence codes
come from UniProtKB/Swiss-Prot. [UniProt attribution](https://www.uniprot.org/help/license)
