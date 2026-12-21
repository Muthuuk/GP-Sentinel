"""Every requirement in gpsentinel/trace.py must point at a test that exists."""
from gpsentinel.trace import REQUIREMENTS
import tests.test_core as core


def test_every_requirement_has_a_test():
    missing = [rid for rid, _, _, test in REQUIREMENTS if not hasattr(core, test)]
    assert not missing, f"requirements without a test: {missing}"
