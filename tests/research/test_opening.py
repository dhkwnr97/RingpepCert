import json
from types import SimpleNamespace

import pytest

from ringpepcert.io.hashing import sha256_file
from ringpepcert.research.splits import SplitViolation
from ringpepcert.research.test_lock import consume, require_test

pytestmark = pytest.mark.research


def test_single_open(tmp_path):
    cfg = tmp_path / "configs"
    cfg.mkdir()
    script = tmp_path / "script"
    script.write_text("fixture")
    bundle = tmp_path / "fake.bundle.json"
    bundle.write_text("fixture")

    def attempt():
        return consume(tmp_path, tmp_path, tmp_path / "out", ["mock"], script)

    with pytest.raises(PermissionError):
        attempt()
    digest = sha256_file(bundle)
    hashes = {}
    for n in range(1, 6):
        f = cfg / f"FREEZE_v{n}.sha256"
        f.write_text(f"{digest}  fake.bundle.json\\n{digest}  script\\n".replace("\\n", "\n"))
        hashes[str(n)] = sha256_file(f)
    approval = dict(
        decision="HC-08",
        owner_statement="fixture",
        date="fixture",
        freeze=hashes,
        amendment="script",
        bundle_ids=["fake"],
        script_sha256=digest,
    )
    for name in ["redo", "requery"]:
        file = tmp_path / name
        file.write_text(json.dumps(dict(freeze_v5=hashes["5"], review=0, pairs=176)))
        approval[name] = name
        approval[name + "_sha256"] = sha256_file(file)
    (cfg / "TEST_OPENING.json").write_text(json.dumps(approval))
    bundle.write_text("changed")
    with pytest.raises(ValueError):
        attempt()
    assert not (cfg / "TEST_CONSUMED.json").exists()
    bundle.write_text("fixture")
    token = attempt()
    assert (tmp_path / "out/opening_log.json").read_bytes() == token.log.read_bytes()
    key = ("1AAA", "A")
    with pytest.raises(SplitViolation):
        require_test(key, {key: SimpleNamespace(split="DEV")}, token)
    assert require_test(key, {key: SimpleNamespace(split="TEST")}, token)
    with pytest.raises(PermissionError):
        attempt()
