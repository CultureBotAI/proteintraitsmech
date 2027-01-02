# Zein family coverage in two plant reference proteomes

The Pfam 38.2 zein model PF01559.22 recovered **52 additional unreviewed protein–trait pairs** in sorghum and maize relative to all reviewed proteins of those two species in UniProtKB 2026_04. These hits contain 52 distinct amino-acid sequence hashes. In each species every extra hit hash was absent from its reviewed target set. The model already matched reviewed proteins in both species, so **zero additional traits** gained coverage. These are native computational candidates. The pilot added zero canonical examples or production ISA records.

| UniProt reference proteome | Reference members | Reviewed species targets | Unreviewed reference targets | Joint targets | Reviewed hit proteins / intervals | Additional unreviewed hit proteins / intervals |
|---|---:|---:|---:|---:|---:|---:|
| [Sorghum UP000000768](https://www.uniprot.org/proteomes/UP000000768) | 41,412 | 180 | 41,275 | 41,455 | 3 / 3 | 22 / 26 |
| [Maize UP000007305](https://www.uniprot.org/proteomes/UP000007305) | 63,237 | 850 | 62,406 | 63,256 | 24 / 36 | 30 / 49 |

The species-specific baseline includes reviewed primary accessions outside the reference proteome. Each joint search used one ordered FASTA for the union of all reviewed species accessions and the reference proteome. The full sorghum and maize target lists include 624 and 77 flagged fragments respectively. The calculation excludes alternative isoform accessions. Native HMMER 3.4 applied the model's sequence and domain gathering cutoffs. An independent reviewed-only search for each species recovered exactly the reviewed accessions and coordinates from the joint search. E-values belong to their own search space.

The single unreviewed control, sorghum alpha kafirin A0A1B6PTI3, matched residues **23–256** of the 256-residue version 1 sequence at **284.3 domain bits**. The accession belongs to UP000000768 and is recorded as a nonfragment. Its sequence SHA-256 is `b9d507f04cb702512d359aacebcf2972ddba5dc7ab5a9b60227d6e3722c8f278`. The control passed before the sorghum run, which passed before maize. [UniProt control](https://www.uniprot.org/uniprotkb/A0A1B6PTI3/entry)

## Reproduce or replay

The [plant pilot](../scripts/adhoc/plant_zein_pilot.py) uses PTM's existing model binding, native HMMER reader and replay code. The selector is specific to these two plant proteomes and this zein model. The source is the UniProtKB REST TSV returned in release 2026_04. The source receipt retains its URL, release header, response date, checksum, and expected accession count from a separate query. UniProt data are distributed under CC BY 4.0. [UniProt license](https://www.uniprot.org/help/license) · [Pfam family](https://www.ebi.ac.uk/interpro/entry/pfam/PF01559/)

| Cohort | Source TSV SHA-256 | Canonical search FASTA SHA-256 |
|---|---|---|
| Control | `257cdab4af12c2fa246f93ff42db1aa4f622c16f772c675893057a741f8ff06a` | `c94fd71f7ff18d75efe32caf5efb06c51654e6960d934645a105a85e36004a39` |
| Sorghum | `cb43faf64e2369af19680642a3c840e0ddbf7ec7f25d76bfdf6b98b309344da4` | `99546a37021ef2ea80079201f47b792a4c500d86183f27faedf78bc986c4fbca` |
| Maize | `75e6aa5dc323a872204ae771cad729d1af0178322ba2c9368bbfcce980d20bff` | `5920a9b17aea570ce11ac775fe65dacaacf944f86566367139494177f09a3583` |

Use the original HMM record from the Pfam 38.2 archive, SHA-256 `409fce1149d0d26694b01971aa437d15c13c530cef5e06152e8df78bfe53d334`. Run from a checkout containing the PTM mapping revision `d06673b4c7e4416e2351020d99fd540e058a02b5`. From the project Python environment run the commands below for `canary`, then `sorghum` and `maize`. Set `cohort`, `out` and `model` to the chosen cohort name, its output directory and the HMM file.

```bash
python scripts/adhoc/plant_zein_pilot.py plan --cohort "$cohort" --output "$out"
python scripts/adhoc/plant_zein_pilot.py prepare --cohort "$cohort" --output "$out"
python scripts/adhoc/plant_zein_pilot.py scan --cohort "$cohort" --output "$out" --model "$model"
python scripts/adhoc/plant_zein_pilot.py verify --cohort "$cohort" --output "$out" --model "$model"
```

For each species run `baseline` with the same arguments as `verify` to compare the reviewed-only intervals. After UniProt advances, use the retained cohort for offline replay. The native candidate table records one-based, inclusive intervals and the original HMMER row locator, score, envelope, release, accession, sequence identity, review status and fragment flag. The separate reviewed-only production selector retains its original scope.
