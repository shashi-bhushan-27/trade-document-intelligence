"""The GST HSN directory import and item suggestions.

Ranking is tested against the real directory (datasets/hsn/HSN_SAC.xlsx), on
the items from the sample documents: the point is that OCR misreadings of
real commodities find them, not that a toy list sorts nicely.
"""

from __future__ import annotations

import pytest

from backend import crud, hsn, models


def _write_workbook(path, hsn_rows, sac_rows):
    import openpyxl

    workbook = openpyxl.Workbook()
    goods = workbook.active
    goods.title = "HSN_MSTR"
    goods.append(["HSN_CD", "HSN_Description"])
    for row in hsn_rows:
        goods.append(row)
    services = workbook.create_sheet("SAC_MSTR")
    services.append(["SAC_CD", "SAC_Description"])
    for row in sac_rows:
        services.append(row)
    workbook.save(path)
    return path


# --------------------------------------------------------------------------
# Import
# --------------------------------------------------------------------------


def test_import_reads_both_sheets_and_repairs_codes(tmp_path, db_session):
    workbook = _write_workbook(
        tmp_path / "hsn.xlsx",
        [
            ["1005", "MAIZE (CORN)"],
            ["10051000", "SEED"],
            ["30559", "FISH, DRIED"],  # lost its leading zero
            ["2307 00", "WINE LEES; ARGOL"],  # stray space
            ["1005", "MAIZE AGAIN"],  # duplicate code: first one wins
            [None, "no code"],
        ],
        [[9954, "Construction services"]],
    )

    assert hsn.import_directory(db_session, workbook) == 5

    rows = {row.code: (row.description, row.kind) for row in db_session.query(models.HsnCode)}
    assert rows == {
        "1005": ("MAIZE (CORN)", "HSN"),
        "10051000": ("SEED", "HSN"),
        "030559": ("FISH, DRIED", "HSN"),
        "230700": ("WINE LEES; ARGOL", "HSN"),
        "9954": ("Construction services", "SAC"),
    }


def test_import_runs_once_unless_forced(tmp_path, db_session):
    workbook = _write_workbook(tmp_path / "hsn.xlsx", [["1005", "MAIZE (CORN)"]], [])

    assert hsn.import_directory(db_session, workbook) == 1
    assert hsn.import_directory(db_session, workbook) == 0
    assert hsn.import_directory(db_session, workbook, force=True) == 1
    assert db_session.query(models.HsnCode).count() == 1


def test_formula_typed_description_is_read_as_text(tmp_path, db_session):
    # One real cell ("52083110") is stored as an array formula "=--- LUNGI".
    from openpyxl.worksheet.formula import ArrayFormula

    import openpyxl

    path = _write_workbook(tmp_path / "hsn.xlsx", [["52083110", "placeholder"]], [])
    workbook = openpyxl.load_workbook(path)
    workbook["HSN_MSTR"]["B2"] = ArrayFormula("B2", "=--- LUNGI")
    workbook.save(path)

    assert hsn.read_workbook(path) == [("52083110", "LUNGI", "HSN")]


# --------------------------------------------------------------------------
# Names
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("description", "heading", "expected"),
    [
        ("SEED", "MAIZE (CORN)", "SEED"),
        ("OTHER :", "MAIZE (CORN)", ""),
        ("MAIZE (CORN)OTHER", "MAIZE (CORN)", ""),
        ("WHEAT AND MESLIN DURUM WHEAT : OTHER", "WHEAT AND MESLIN", "DURUM WHEAT"),
        ("COFFEE, TEA, MATE AND SPICES~Coffee, not roasted", None, "Coffee"),
        ("BEANS (VIGNA SPP., PHASEOLUS SPP.) : KIDNEY BEANS", None, "BEANS (VIGNA SPP., PHASEOLUS SPP.) - KIDNEY BEANS"),
    ],
)
def test_a_tariff_line_is_named_by_what_it_adds_to_its_heading(description, heading, expected):
    assert hsn._own_name(description, heading, heading) == expected


# --------------------------------------------------------------------------
# Suggestions, on the real directory
# --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def directory(new_database):
    """A database holding the real GST directory (loaded once: ~2 s)."""
    hsn.reset_index()
    session = new_database()()
    hsn.import_directory(session)
    yield session
    session.close()
    hsn.reset_index()


def _top(session, query, printed_hsn=None, count=1):
    return [
        (suggestion["name"], suggestion["hsn_code"])
        for suggestion in hsn.suggest_items(session, query, printed_hsn, limit=count)
    ]


def test_misread_item_name_finds_the_commodity(directory):
    # The user's example: "main" read for "maize".
    assert _top(directory, "main") == [("Maize", "1005")]


def test_item_names_from_the_sample_documents(directory):
    # e-way bill IF26_462: "Soyabeen oil crude", HSN 15071000.
    assert _top(directory, "Soyabeen oil crude") == [("Crude soybean oil", "15071000")]
    # GRN 829.
    assert _top(directory, "Maize") == [("Maize", "1005")]


def test_trade_names_find_the_commodity(directory):
    assert _top(directory, "makka") == [("Maize", "1005")]
    assert _top(directory, "sarson") == [("Mustard seed", "120750")]
    assert _top(directory, "chana") == [("Bengal gram (desi chana)", "07132020")]


def test_pack_sizes_are_ignored(directory):
    assert _top(directory, "Wheat 50 Kg bags") == _top(directory, "Wheat bags")


def test_printed_hsn_puts_its_codes_first(directory):
    # Invoice line "Guar Split-80Kg", HSN 071390: without the code, guar
    # seed is the best guess; with it, the split pulses line under 071390.
    assert _top(directory, "Guar Split-80Kg") == [("Guar seed", "07133910")]
    [(name, code)] = _top(directory, "Guar Split-80Kg", "071390")
    assert code.startswith("071390")


def test_printed_hsn_alone_lists_its_codes(directory):
    codes = [code for _, code in _top(directory, "", "1005", count=5)]

    assert codes and all(code.startswith("1005") for code in codes)


def test_one_suggestion_per_name(directory):
    names = [name for name, _ in _top(directory, "maize", count=8)]

    assert len(names) == len(set(names))


def test_reviewer_confirmed_item_ranks_first(directory):
    crud.upsert_master_value(directory, field_name="item", value="Makka Yellow", entity_name="10059011")
    try:
        [top] = hsn.suggest_items(directory, "maka yelow", limit=1)
        assert (top["name"], top["hsn_code"], top["source"]) == ("Makka Yellow", "10059011", "confirmed")
    finally:
        directory.query(models.MasterValue).delete()
        directory.commit()


def test_every_major_item_code_is_in_the_official_directory(directory):
    official = {code for (code,) in directory.query(models.HsnCode.code)}

    for item in hsn.load_major_items():
        assert item.hsn_code in official, item


def test_suggest_endpoint(client, db_session, tmp_path):
    hsn.import_directory(db_session, _write_workbook(tmp_path / "hsn.xlsx", [["1005", "MAIZE (CORN)"]], []))

    [first, *_] = client.get("/items/suggest", params={"query": "main"}).json()["suggestions"]
    assert (first["name"], first["hsn_code"], first["source"]) == ("Maize", "1005", "major")
    assert client.get("/items/suggest", params={"query": "  "}).json() == {"suggestions": []}
