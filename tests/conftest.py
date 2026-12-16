from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def feed_xml() -> bytes:
    return (FIXTURES / "une.xml").read_bytes()


@pytest.fixture
def atom_xml() -> bytes:
    return (FIXTURES / "atom.xml").read_bytes()
