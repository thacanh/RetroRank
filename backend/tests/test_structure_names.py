import io
import json
from unittest.mock import Mock
from urllib.error import HTTPError, URLError

import pytest

from app import structures
from app.errors import ApiError


@pytest.fixture
def pubchem(monkeypatch):
    opener = Mock()
    monkeypatch.setattr(structures, "build_opener", Mock(return_value=opener))
    return opener.open


def test_resolve_local_alias_without_contacting_pubchem(pubchem):
    result = structures.resolve_name(" Ethyl   Ethanoate ")

    assert len(result) == 1
    assert result[0].name == "Ethyl acetate"
    assert result[0].source == "LOCAL_CATALOG"
    pubchem.assert_not_called()


def test_resolve_iupac_name_through_pubchem(pubchem):
    rows = [{"CID": 263, "SMILES": "CCCCO", "Title": "1-Butanol"}]
    pubchem.return_value = io.BytesIO(json.dumps({"PropertyTable": {"Properties": rows}}).encode())

    result = structures.resolve_name("butan-1-ol")

    assert [item.model_dump() for item in result] == [
        {"cid": 263, "name": "1-Butanol", "smiles": "CCCCO", "source": "PUBCHEM"}
    ]
    assert pubchem.call_args.args[0].full_url.endswith("/name/butan-1-ol/property/SMILES,Title/JSON")
    assert pubchem.call_args.kwargs["timeout"] == 5


def test_resolve_keeps_multiple_pubchem_matches(pubchem):
    rows = [
        {"CID": 263, "SMILES": "CCCCO", "Title": "1-Butanol"},
        {"CID": 6568, "SMILES": "CCC(C)O", "Title": "2-Butanol"},
    ]
    pubchem.return_value = io.BytesIO(json.dumps({"PropertyTable": {"Properties": rows}}).encode())

    result = structures.resolve_name("test butanol isomers")

    assert [(item.cid, item.smiles, item.source) for item in result] == [
        (263, "CCCCO", "PUBCHEM"),
        (6568, "CCC(C)O", "PUBCHEM"),
    ]


def test_resolve_returns_empty_when_pubchem_reports_unknown_name(pubchem):
    pubchem.side_effect = HTTPError("https://pubchem.ncbi.nlm.nih.gov", 404, "Not Found", {}, None)

    assert structures.resolve_name("nonexistent fixture name") == []


@pytest.mark.parametrize("failure", [TimeoutError(), URLError("test connection unavailable")])
def test_resolve_reports_unavailable_when_pubchem_does_not_respond(pubchem, failure):
    pubchem.side_effect = failure

    with pytest.raises(ApiError, match="NAME_LOOKUP_UNAVAILABLE") as error:
        structures.resolve_name("butan-1-ol")

    assert error.value.status == 503
