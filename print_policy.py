"""Pure preflight for a single school ID issue. Not a release authorization."""

REQUIRED = ('contract_valid', 'enrolled', 'identity_checked', 'print_consent',
            'fee_satisfied', 'clear_of_holds', 'no_live_release')


def blockers(snapshot):
    """Return unmet checks from a trusted server snapshot, never a request body."""
    missing = [key for key in REQUIRED if snapshot.get(key) is not True]
    proof = snapshot.get('current_proof')
    if not isinstance(proof, str) or not proof.strip() or snapshot.get('approved_proof') != proof:
        missing.append('exact_proof_approval')
    return tuple(missing)
