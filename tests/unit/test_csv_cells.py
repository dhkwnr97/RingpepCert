import csv

from ringpepcert.report.tables import _write_csv


def test_untrusted_cells_remain_one_row(tmp_path):
    path = tmp_path / "values.csv"
    values = [
        "=1+2",
        " +1",
        "-1+1",
        "@id",
        "\t=1",
        "\r=1",
        "\nX",
        "＝1",
        "P:10:ALA",
        "0.25",
        'a,"b"\r=cmd',
    ]
    _write_csv(path, ["c"] * len(values), [values])
    with path.open(encoding="utf-8", newline="") as f:
        _, row = list(csv.reader(f))
    assert all(v.startswith("'") for v in row[:8])
    assert row[8:] == ["P:10:ALA", "0.25", 'a,"b"\n=cmd']
