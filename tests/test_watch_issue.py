import pytest

from scripts.apply_watch_issue import apply, parse_body

BODY = """Sledování přidáno z webu.

```json
{"action": "add", "type": "model", "name": "Galaxy S25", "keywords": "galaxy s25 256gb", "max_price": "23000", "evil": 1}
```
"""


def test_add_model_watch():
    watches, msg = apply([], parse_body(BODY))
    assert len(watches) == 1
    w = watches[0]
    assert w["type"] == "model" and w["max_price"] == 23000.0 and "evil" not in w
    assert w["id"].startswith("w-") and "přidáno" in msg


def test_update_and_remove():
    watches, _ = apply([], parse_body(BODY))
    wid = watches[0]["id"]
    watches, msg = apply(watches, {"action": "add", "id": wid, "type": "model", "keywords": "galaxy s25"})
    assert len(watches) == 1 and watches[0]["keywords"] == "galaxy s25" and "upraveno" in msg
    watches, msg = apply(watches, {"action": "remove", "id": wid})
    assert watches == [] and "zrušeno" in msg


def test_invalid_requests():
    with pytest.raises(ValueError):
        parse_body("bez dat")
    with pytest.raises(ValueError):
        apply([], {"action": "add", "type": "category", "url": "javascript:alert(1)"})
    with pytest.raises(ValueError):
        apply([], {"action": "remove", "id": "w-neni"})
