"""Download as Python for a model fitted by failure mode: the script runs on its own and prints the
numbers its page shows (ANL-J01: the menu offered it, then said it wasn't available)."""

import pytest

from backend.services import samples
from backend.tests.python_scripts import close, run
from backend.tests.test_model_export import _script, client  # noqa: F401 - client is a fixture

CSV = next(d for d in samples.SAMPLE_DATASETS if d["id"] == "sample-ds-pump-modes")["csv"]


def _saved(client, **form) -> dict:  # noqa: F811 - the fixture
    res = client.post("/api/models", data={"name": "Pumps: by mode", "x": "hours", "e": "failure_mode",
                                           "unit": "Hours", **form},
                      files={"file": ("pumps.csv", CSV, "text/csv")})
    assert res.status_code == 200, res.text
    return res.json()


@pytest.mark.parametrize("form", [{"distribution": "competing_risks", "g": "site"},
                                  {"distribution": "competing_risks_cox", "z": ["duty_pct"]},
                                  {"distribution": "competing_risks_fine_gray", "z": ["duty_pct"]}])
def test_the_script_prints_the_pages_numbers(client, tmp_path, form):  # noqa: F811
    model = _saved(client, **form)
    r = model["results"]
    got = run(_script(client, model["id"]), tmp_path)
    for k in r["causes"]:
        row = got[f"{k['name']} (chance)"]
        close(row["value"], k["at"]["cif"])
        close(row["low"], k["at"]["lower"])
        close(row["high"], k["at"]["upper"])
    for e in r["own_lives"]:
        close(got[f"{e['cause']} B10"]["value"], e["b_life"])
        close(got[f"{e['cause']} B10"]["bound"], e["lower"])
        for p in e["params"]:
            printed = got[f"{e['cause']} {p['name']}"]
            close(printed["value"], p["value"])
            close(printed["low"], p["ci"][0])
            close(printed["high"], p["ci"][1])
    close(got["Now B10"]["value"], r["eliminated_now"]["b_life"])
    for e in r["eliminated"]:
        close(got[f"No {e['cause']} B10"]["value"], e["b_life"])
        close(got[f"No {e['cause']} B10"]["bound"], e["lower"])
    if form.get("g"):
        for g in r["gray"]["results"]:
            close(got[f"{g['cause']} Gray p-value"]["value"], g["p_value"])
    if form.get("z"):
        for c in r["regression"]["coefficients"]:
            close(got[f"{c['cause']}, {c['covariate']} coefficient"]["value"], c["coef"], rel=1e-4)
            close(got[f"{c['cause']}, {c['covariate']} ratio"]["value"], c["ratio"], rel=1e-4)


def test_a_status_column_of_words_is_read_the_same_way(client, tmp_path):  # noqa: F811
    csv = "hours,status,mode\n" + "".join(
        f"{h},{s},{m}\n" for h, s, m in [(100, "Failed", "wear"), (150, "Failed", "leak"), (220, "Failed", "wear"),
                                         (260, "Failed", "leak"), (300, "Failed", "wear"), (400, "Running", ""),
                                         (400, "Running", ""), (410, "Failed", "crack")])
    res = client.post("/api/models", data={"name": "Words", "distribution": "competing_risks", "x": "hours", "c": "status",
                                           "e": "mode", "c_map": '{"Failed": 0, "Running": 1}', "unit": "Hours"},
                      files={"file": ("w.csv", csv.encode(), "text/csv")})
    assert res.status_code == 200, res.text
    source = _script(client, res.json()["id"])
    got = run(source, tmp_path)
    assert "crack: one failure, too few to fit a life to" in got["_stdout"]
    close(got["wear B10"]["value"], res.json()["results"]["own_lives"][0]["b_life"])
