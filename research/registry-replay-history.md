# Replaying the Arabidopsis sequence links

The selectors compare original records with archived sequence and membership evidence.
A squash merge preserves the final files but leaves intermediate revisions outside
the main branch history. Before reproducing an original selection or installation,
fetch the complete history of [PR 1628](https://github.com/CultureBotAI/proteintraitsmech/pull/1628)
from the canonical repository. Run this check from a checkout with that repository as
`origin`. It verifies the selector checkpoints, pre-link revisions, dated manifest
bases and original protein registry.

```sh
set -eu
if [ "$(git rev-parse --is-shallow-repository)" = true ]; then
  git fetch --no-tags --unshallow origin refs/pull/1628/head
else
  git fetch --no-tags origin refs/pull/1628/head
fi
for revision in \
  c46193af8f07f131c389f169f302a4fe7d724812 \
  6d2b9f2e110840f95ce6f66f1b87a7e92e7271d2 \
  9c9fd3b605c3fc7585cd99f561af71f75102a303 \
  20d0850702189bd188b48d20782badd0f8799ee8 \
  987baf8d79042eeb4003b4665769bf2dbef0c329 \
  c1433034848d8050a188d8d8e2ee2579b53b5ec5 \
  052b53558a0208ebdf4ccb12d3af3b2c64eb6b0b \
  57c8d9ee5c32a25f300495d117ca4277a7a20cd4 \
  d258b44acc4b26a80d39151c0c722a8fd0133b13 \
  064d351ad36043dea736b1d767a3a20c93ffd4a7
do
  git --no-replace-objects cat-file -e "$revision^{commit}"
  git --no-replace-objects merge-base --is-ancestor "$revision" FETCH_HEAD
done
git --no-replace-objects cat-file -e 'b7abfb05fa814047be0535ec759e9c4c3e72046b^{blob}'
```

Use a separate worktree at the pre-link revision in each guide. Keep the archived
profiles, release inputs and raw API responses private. The historical profile
verifiers require the exact 2026_03 registry in those checkouts. Later unrelated
registry additions may change the file digest and move lines.

For the five dated Pfam links, offline checks on an installed checkout verify the
committed receipt and the unique live carrier by its row digest. Native replay
also checks the original registry and needs its Git blob if the live file has
changed. Replaying an installed link does not recover the missing July API response
or change its qualification status.
