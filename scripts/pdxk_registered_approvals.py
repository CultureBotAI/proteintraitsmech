"""Scientific approval and redistribution decisions for the original PDXK selections."""

_NATIVE_4EN4 = (
    "ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f",
    "40a82fc12efc2d4a321eeee80e064f6ec254e894bc5b383022933e283c1576ac",
)

# Key by (selected candidate ID, resolution digest). Register only decision
# APPROVED, reviewer, reviewed_at and the verified ledger_sha256 and row_sha256.
# Free-text notes and provider-derived reviewer columns stay in the original TSV.
REGISTERED_APPROVALS: dict[tuple[str, str], dict[str, str]] = {
    _NATIVE_4EN4: {
        "decision": "APPROVED",
        "reviewer": "Codex (AI curator)",
        "reviewed_at": "2026-12-08",
        "ledger_sha256": "b495f3b4d11b40dcbacbaae7e46f8debac68da079a43723bc13a4d9e99a54ef3",
        "row_sha256": "0b68c174ba670b1b689053dd3926369b092f470d13752a37d8a8bdb20c89d809",
    }
}

# On 2026-12-08 UTC the owner cleared the project-derived resolver row and its
# installed evidence. The full MetalPDB assignment, source receipt and approval
# TSV stay private. Their provenance is verified using the registered digests.
REGISTERED_REDISTRIBUTIONS = {
    _NATIVE_4EN4: {
        "receipt_sha256": "c98e733953751985b2fbd89f0a083f6a0bf6faea30c85ee500dc8f1603335404",
        "ledger_sha256": "b495f3b4d11b40dcbacbaae7e46f8debac68da079a43723bc13a4d9e99a54ef3",
    }
}
