import json
import re

from fastapi.testclient import TestClient

from whyitmoved.api.schemas import NOTE


def _strings(client: TestClient) -> list[str]:
    schema = client.get("/openapi.json").json()
    found: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                found.append(str(key))
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, str):
            found.append(node)

    walk(schema)
    return found


def test_response_models_are_in_openapi(client: TestClient) -> None:
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert {"PairOut", "CandlesOut", "MoveListItem", "MoveDetail", "SourceEntryOut"} <= set(schemas)


def test_openapi_wording(client: TestClient) -> None:
    text = json.dumps(_strings(client))
    # "possible_causes" (and its generated title "Possible Causes") is the only allowed use.
    leftovers = re.sub(r"possible[_ ]causes", "", text, flags=re.IGNORECASE)
    assert "cause" not in leftovers.lower()
    assert not re.search(r"\b(buy|sell|hold)\b", text, flags=re.IGNORECASE)


def test_note_wording() -> None:
    assert "possible causes" in NOTE.lower()
    assert not re.search(r"\b(buy|sell|hold)\b", NOTE, flags=re.IGNORECASE)
    leftovers = re.sub(r"[Pp]ossible causes|confirmed causes", "", NOTE)
    assert "cause" not in leftovers.lower()
