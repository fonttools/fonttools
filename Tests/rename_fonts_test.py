from pathlib import Path
from runpy import run_path

import pytest

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

TESTS = Path(__file__).parent
rename_fonts = run_path(str(TESTS.parent / "Snippets" / "rename-fonts.py"))["main"]


@pytest.mark.parametrize(
    "subfamily, weight, italic, legacy_family, legacy_style, mac_style, selection",
    [
        ("Regular", 400, 0, "New Font", "Regular", 0, 64),
        ("Bold", 700, 0, "New Font", "Bold", 1, 32),
        ("Italic", 400, 1, "New Font", "Italic", 2, 1),
        ("Bold Italic", 700, 1, "New Font", "Bold Italic", 3, 33),
        ("SemiBold", 600, 0, "New Font SemiBold", "Regular", 0, 64),
        ("SemiBold Italic", 625, 1, "New Font SemiBold", "Italic", 2, 1),
    ],
)
def test_rename_instance(
    tmp_path,
    subfamily,
    weight,
    italic,
    legacy_family,
    legacy_style,
    mac_style,
    selection,
):
    source = tmp_path / "instance.ttf"
    output = tmp_path / "renamed.ttf"
    font = TTFont()
    font.importXML(TESTS / "varLib/instancer/data/STATInstancerTest.ttx")
    instantiateVariableFont(
        font, {"wght": weight, "wdth": 100, "ital": italic}, inplace=True
    )
    font.save(source)

    rename_fonts(["--subfamily", subfamily, "-o", str(output), str(source)])

    with TTFont(output) as result:
        get_name = result["name"].getDebugName
        ps_name = "NewFont-" + subfamily.replace(" ", "")
        assert get_name(1) == legacy_family
        assert get_name(2) == legacy_style
        assert get_name(3) == f"0.000;NONE;{ps_name}"
        assert get_name(4) == f"New Font {subfamily}"
        assert get_name(6) == ps_name
        assert get_name(16) == ("New Font" if legacy_family != "New Font" else None)
        assert get_name(17) == (subfamily if legacy_style != subfamily else None)
        assert result["head"].macStyle == mac_style
        assert result["OS/2"].fsSelection == selection
        assert result["OS/2"].usWeightClass == weight


def test_reset_style_with_localized_typographic_names(tmp_path):
    path = tmp_path / "font.ttf"
    families = {(3, 1, 0x409): "New Font", (1, 0, 0): "Mac Family"}
    with TTFont(TESTS / "ttLib/data/Test-Regular.ttf") as font:
        table = font["name"]
        for platform, family in families.items():
            table.setName(f"{family} Display", 1, *platform)
            table.setName("Bold Italic", 2, *platform)
            table.setName(f"Vendor: {family} Display Bold Italic: 2020", 3, *platform)
            table.setName(f"{family} Display Bold Italic", 4, *platform)
            table.setName(family, 16, *platform)
            table.setName("Display Bold Italic", 17, *platform)
            table.setName(f"{family} Display", 21, *platform)
            table.setName("Bold Italic", 22, *platform)
        font["head"].macStyle = 0x23
        font["OS/2"].fsSelection = 0xA1
        font.save(path)

    rename_fonts(["-i", "-s", " Test", "--subfamily", "Regular", str(path)])

    with TTFont(path) as result:
        table = result["name"]
        for platform, family in families.items():
            assert table.getName(1, *platform).toUnicode() == f"{family} Test"
            assert table.getName(2, *platform).toUnicode() == "Regular"
            assert table.getName(3, *platform).toUnicode() == (
                f"Vendor: {family} Test Regular: 2020"
            )
            assert table.getName(6, *platform).toUnicode() == "NewFontTest-Regular"
        assert not any(r.nameID in (16, 17, 21, 22) for r in table.names)
        assert result["head"].macStyle == 0x20
        assert result["OS/2"].fsSelection == 0xC0


def test_rename_cff(tmp_path):
    path = TESTS / "ttLib/data/TestVGID-Regular.otf"
    output = tmp_path / "renamed.otf"
    rename_fonts(["--subfamily", "SemiBold Italic", "-o", str(output), str(path)])
    with TTFont(output) as font:
        cff = font["CFF "].cff
        assert cff.fontNames == ["Qahiri-SemiBoldItalic"]
        assert cff[0].FamilyName == "Qahiri"
        assert cff[0].FullName == "Qahiri SemiBold Italic"
        assert cff[0].Weight == "SemiBold"


def test_postscript_name_and_identifier(tmp_path):
    path = tmp_path / "font.ttf"
    with TTFont(TESTS / "ttLib/data/Test-Regular.ttf") as font:
        for name_id, name in {
            1: "Example",
            3: "1.000;UKWN;Example-Regular",
            4: "Example",
            6: "Example-Regular",
            16: "Example",
            25: "Example",
        }.items():
            font["name"].setName(name, name_id, 3, 1, 0x409)
        font.save(path)

    rename_fonts(["-i", "--subfamily", "Book (Text)", str(path)])

    with TTFont(path) as font:
        get_name = font["name"].getDebugName
        assert get_name(3) == "1.000;UKWN;Example-BookText"
        assert get_name(4) == "Example Book (Text)"
        assert get_name(6) == "Example-BookText"
        assert get_name(25) is None


def test_family_suffix_only(tmp_path):
    path = TESTS / "ttLib/data/Test-Regular.ttf"
    rename_fonts(["-R", "-s", " Custom", "-d", str(tmp_path), str(path)])
    with TTFont(tmp_path / "Test-Regular Custom.ttf") as font:
        assert font["name"].getDebugName(1) == "New Font Custom"
        assert font["name"].getDebugName(6) == "NewFontCustom-Regular"
        assert font["name"].getDebugName(17) == "Regular"
