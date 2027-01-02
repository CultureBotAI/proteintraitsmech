"""Shared wording for direct and inherited CARD/ARO drug assertions."""


def assertion_note(ident: str, source: str, name: str | None) -> str:
    label = name if name and name.strip() else source
    if ident == source:
        return (f"Asserted directly on {source} ({label}) in the "
                "CARD/ARO release in data/raw/aro/aro.obo.")
    return (f"Asserted on {source} ({label}), an is_a ancestor of this "
            f"record's {ident}; inherited by this variant. CARD/ARO release in data/raw/aro/aro.obo.")
