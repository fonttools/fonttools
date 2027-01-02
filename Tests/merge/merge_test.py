import io
import itertools
from fontTools import ttLib
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import Glyph
from fontTools.ttLib.beyond64k import upper_tables
from fontTools.ttLib.scaleUpem import scale_upem
from fontTools.fontBuilder import FontBuilder
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.merge import Merger, Options, main as merge_main
from fontTools.otlLib.builder import buildMathTable
import difflib
import os
import re
import shutil
import sys
import tempfile
import unittest
import pathlib
import pytest


class MergeIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.tempdir = None
        self.num_tempfiles = 0

    def tearDown(self):
        if self.tempdir:
            shutil.rmtree(self.tempdir)

    @staticmethod
    def getpath(testfile):
        path, _ = os.path.split(__file__)
        return os.path.join(path, "data", testfile)

    def temp_path(self, suffix):
        if not self.tempdir:
            self.tempdir = tempfile.mkdtemp()
        self.num_tempfiles += 1
        return os.path.join(self.tempdir, "tmp%d%s" % (self.num_tempfiles, suffix))

    IGNORED_LINES_RE = re.compile(
        "^(<ttFont |    <(checkSumAdjustment|created|modified) ).*"
    )

    def read_ttx(self, path):
        lines = []
        with open(path, "r", encoding="utf-8") as ttx:
            for line in ttx.readlines():
                # Elide lines with data that often change.
                if self.IGNORED_LINES_RE.match(line):
                    lines.append("\n")
                else:
                    lines.append(line.rstrip() + "\n")
        return lines

    def expect_ttx(self, font, expected_ttx, tables=None):
        path = self.temp_path(suffix=".ttx")
        font.saveXML(path, tables=tables)
        actual = self.read_ttx(path)
        expected = self.read_ttx(expected_ttx)
        if actual != expected:
            for line in difflib.unified_diff(
                expected, actual, fromfile=expected_ttx, tofile=path
            ):
                sys.stdout.write(line)
            self.fail("TTX output is different from expected")

    def compile_font(self, path, suffix):
        savepath = self.temp_path(suffix=suffix)
        font = ttLib.TTFont(recalcBBoxes=False, recalcTimestamp=False)
        font.importXML(path)
        font.save(savepath, reorderTables=None)
        return font, savepath

    # -----
    # Tests
    # -----

    def test_merge_cff(self):
        _, fontpath1 = self.compile_font(self.getpath("CFFFont1.ttx"), ".otf")
        _, fontpath2 = self.compile_font(self.getpath("CFFFont2.ttx"), ".otf")
        mergedpath = self.temp_path(".otf")
        merge_main([fontpath1, fontpath2, "--output-file=%s" % mergedpath])
        mergedfont = ttLib.TTFont(mergedpath)
        self.expect_ttx(mergedfont, self.getpath("CFFFont_expected.ttx"))

    def test_merge_cff_objects(self):
        fonts = []
        for name in ("CFFFont1.ttx", "CFFFont2.ttx"):
            font = ttLib.TTFont(recalcBBoxes=False, recalcTimestamp=False)
            font.importXML(self.getpath(name))
            fonts.append(font)
        merged = _merge_and_recompile(fonts)
        self.expect_ttx(merged, self.getpath("CFFFont_expected.ttx"))


class gaspMergeUnitTest(unittest.TestCase):
    def setUp(self):
        self.merger = Merger()

        self.table1 = ttLib.newTable("gasp")
        self.table1.version = 1
        self.table1.gaspRange = {
            0x8: 0xA,
            0x10: 0x5,
        }

        self.table2 = ttLib.newTable("gasp")
        self.table2.version = 1
        self.table2.gaspRange = {
            0x6: 0xB,
            0xFF: 0x4,
        }

        self.result = ttLib.newTable("gasp")

    def test_gasp_merge_basic(self):
        result = self.result.merge(self.merger, [self.table1, self.table2])
        self.assertEqual(result, self.table1)

        result = self.result.merge(self.merger, [self.table2, self.table1])
        self.assertEqual(result, self.table2)

    def test_gasp_merge_notImplemented(self):
        result = self.result.merge(self.merger, [NotImplemented, self.table1])
        self.assertEqual(result, NotImplemented)

        result = self.result.merge(self.merger, [self.table1, NotImplemented])
        self.assertEqual(result, self.table1)


class CmapMergeUnitTest(unittest.TestCase):
    def setUp(self):
        self.merger = Merger()
        self.table1 = ttLib.newTable("cmap")
        self.table2 = ttLib.newTable("cmap")
        self.mergedTable = ttLib.newTable("cmap")
        pass

    def tearDown(self):
        pass

    def makeSubtable(self, format, platformID, platEncID, cmap):
        module = ttLib.getTableModule("cmap")
        subtable = module.cmap_classes[format](format)
        subtable.platformID, subtable.platEncID, subtable.language, subtable.cmap = (
            platformID,
            platEncID,
            0,
            cmap,
        )
        return subtable

    def makeUvsSubtable(self, format, platformID, platEncID, uvsDict):
        subtable = self.makeSubtable(format, platformID, platEncID, {})
        subtable.uvsDict = uvsDict
        return subtable

    # 4-3-1 table merged with 12-3-10 table with no dupes with codepoints outside BMP
    def test_cmap_merge_no_dupes(self):
        table1 = self.table1
        table2 = self.table2
        mergedTable = self.mergedTable

        cmap1 = {0x2603: "SNOWMAN"}
        table1.tables = [self.makeSubtable(4, 3, 1, cmap1)]

        cmap2 = {0x26C4: "SNOWMAN WITHOUT SNOW"}
        cmap2Extended = {0x1F93C: "WRESTLERS"}
        cmap2Extended.update(cmap2)
        table2.tables = [
            self.makeSubtable(4, 3, 1, cmap2),
            self.makeSubtable(12, 3, 10, cmap2Extended),
        ]

        self.merger.alternateGlyphsPerFont = [{}, {}]
        mergedTable.merge(self.merger, [table1, table2])

        expectedCmap = cmap2.copy()
        expectedCmap.update(cmap1)
        expectedCmapExtended = cmap2Extended.copy()
        expectedCmapExtended.update(cmap1)
        self.assertEqual(mergedTable.numSubTables, 2)
        self.assertEqual(
            [
                (table.format, table.platformID, table.platEncID, table.language)
                for table in mergedTable.tables
            ],
            [(4, 3, 1, 0), (12, 3, 10, 0)],
        )
        self.assertEqual(mergedTable.tables[0].cmap, expectedCmap)
        self.assertEqual(mergedTable.tables[1].cmap, expectedCmapExtended)

    # Tests Issue #322
    def test_cmap_merge_three_dupes(self):
        table1 = self.table1
        table2 = self.table2
        mergedTable = self.mergedTable

        cmap1 = {0x20: "space#0", 0xA0: "space#0"}
        table1.tables = [self.makeSubtable(4, 3, 1, cmap1)]
        cmap2 = {0x20: "space#1", 0xA0: "uni00A0#1"}
        table2.tables = [self.makeSubtable(4, 3, 1, cmap2)]

        self.merger.duplicateGlyphsPerFont = [{}, {}]
        mergedTable.merge(self.merger, [table1, table2])

        expectedCmap = cmap1.copy()
        self.assertEqual(mergedTable.numSubTables, 1)
        table = mergedTable.tables[0]
        self.assertEqual(
            (table.format, table.platformID, table.platEncID, table.language),
            (4, 3, 1, 0),
        )
        self.assertEqual(table.cmap, expectedCmap)
        self.assertEqual(
            self.merger.duplicateGlyphsPerFont, [{}, {"space#0": "space#1"}]
        )

    def test_cmap_merge_format_14(self):
        table1 = self.table1
        table2 = self.table2
        mergedTable = self.mergedTable

        cmap1 = {0x3404: "uni3404"}
        uvsDict1 = {0xFE00: [(0x0030, "uni0030.FE00")], 0xE0101: [(0x3404, "uni3404")]}
        table1.tables = [
            self.makeUvsSubtable(14, 0, 5, uvsDict1),
            self.makeSubtable(4, 3, 1, cmap1),
        ]
        uvsDict2 = {0xFE00: [(0x20122, "u2F803")], 0xE0102: [(0x34FF, "uni34FF.var2")]}
        table2.tables = [self.makeUvsSubtable(14, 0, 5, uvsDict2)]

        self.merger.duplicateGlyphsPerFont = [{}, {}]
        mergedTable.merge(self.merger, [table1, table2])

        self.assertEqual(mergedTable.numSubTables, 2)
        uvsTable, cmapTable = mergedTable.tables

        self.assertEqual(
            (
                uvsTable.format,
                uvsTable.platformID,
                uvsTable.platEncID,
                uvsTable.language,
            ),
            (14, 0, 5, 0),
        )
        self.assertEqual(
            (
                cmapTable.format,
                cmapTable.platformID,
                cmapTable.platEncID,
                cmapTable.language,
            ),
            (4, 3, 1, 0),
        )

        expectedUvsDict = {
            0xFE00: [(0x0030, "uni0030.FE00"), (0x20122, "u2F803")],
            0xE0101: [(0x3404, None)],
            0xE0102: [(0x34FF, "uni34FF.var2")],
        }
        self.assertEqual(uvsTable.uvsDict, expectedUvsDict)

    def test_cmap_merge_format_14_dupes(self):
        table1 = self.table1
        table2 = self.table2
        mergedTable = self.mergedTable

        cmap1 = {0x2F803: "u2F803#0"}
        uvsDict1 = {0xFE00: [(0x20122, "u2F803#0")], 0xE0101: [(0x3404, "uni3404")]}
        table1.tables = [
            self.makeUvsSubtable(14, 0, 5, uvsDict1),
            self.makeSubtable(12, 3, 10, cmap1),
        ]
        cmap2 = {0x2F803: "u2F803#1"}
        uvsDict2 = {
            0xFE00: [(0x20122, "u2F803#1")],
            0xE0102: [(0x34FF, "uni34FF.var2")],
        }
        table2.tables = [
            self.makeUvsSubtable(14, 0, 5, uvsDict2),
            self.makeSubtable(12, 3, 10, cmap2),
        ]

        self.merger.duplicateGlyphsPerFont = [{}, {}]
        mergedTable.merge(self.merger, [table1, table2])

        self.assertEqual(mergedTable.numSubTables, 3)
        uvsTable, cmap_4_3_1_Table, cmap_12_3_10_Table = mergedTable.tables

        self.assertEqual(
            (
                uvsTable.format,
                uvsTable.platformID,
                uvsTable.platEncID,
                uvsTable.language,
            ),
            (14, 0, 5, 0),
        )
        self.assertEqual(
            (
                cmap_4_3_1_Table.format,
                cmap_4_3_1_Table.platformID,
                cmap_4_3_1_Table.platEncID,
                cmap_4_3_1_Table.language,
            ),
            (4, 3, 1, 0),
        )
        self.assertEqual(
            (
                cmap_12_3_10_Table.format,
                cmap_12_3_10_Table.platformID,
                cmap_12_3_10_Table.platEncID,
                cmap_12_3_10_Table.language,
            ),
            (12, 3, 10, 0),
        )

        expectedUvsDict = {
            0xFE00: [(0x20122, "u2F803#0")],
            0xE0101: [(0x3404, "uni3404")],
            0xE0102: [(0x34FF, "uni34FF.var2")],
        }
        self.assertEqual(uvsTable.uvsDict, expectedUvsDict)
        self.assertEqual(
            self.merger.duplicateGlyphsPerFont, [{}, {"u2F803#0": "u2F803#1"}]
        )


def _compile(ttFont):
    buf = io.BytesIO()
    ttFont.save(buf)
    buf.seek(0)
    return buf


def _make_fontfile_with_OS2(*, version, **kwargs):
    upem = 1000
    glyphOrder = [".notdef", "a"]
    cmap = {0x61: "a"}
    glyphs = {gn: Glyph() for gn in glyphOrder}
    hmtx = {gn: (500, 0) for gn in glyphOrder}
    names = {"familyName": "TestOS2", "styleName": "Regular"}

    fb = FontBuilder(unitsPerEm=upem)
    fb.setupGlyphOrder(glyphOrder)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(hmtx)
    fb.setupHorizontalHeader()
    fb.setupNameTable(names)
    fb.setupOS2(version=version, **kwargs)

    return _compile(fb.font)


def _make_fontfile_with_glyphs(first_gid, glyph_count, *, add_layout=False):
    upem = 1000
    glyphOrder = [".notdef"] + [
        f"glyph{gid:05d}" for gid in range(first_gid, first_gid + glyph_count - 1)
    ]
    cmap = {
        first_gid + codepoint: glyphName
        for codepoint, glyphName in enumerate(glyphOrder[1:])
    }
    glyphs = {gn: Glyph() for gn in glyphOrder}
    hmtx = {gn: (500, 0) for gn in glyphOrder}
    names = {"familyName": "TestMerge", "styleName": "Regular"}

    fb = FontBuilder(unitsPerEm=upem)
    fb.setupGlyphOrder(glyphOrder)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(hmtx)
    fb.setupHorizontalHeader()
    fb.setupNameTable(names)
    fb.setupOS2()
    if add_layout:
        glyph1, glyph2 = glyphOrder[1:3]
        addOpenTypeFeaturesFromString(
            fb.font,
            f"feature salt {{ sub {glyph1} by {glyph2}; }} salt;",
        )

    return _compile(fb.font)


def _upper_fontfile(fontfile):
    font = ttLib.TTFont(fontfile)
    upper_tables(font)
    return _compile(font)


def _merge_and_recompile(fontfiles, options=None):
    merger = Merger(options)
    merged = merger.merge(fontfiles)
    buf = _compile(merged)
    return ttLib.TTFont(buf)


@pytest.mark.parametrize("extended", [False, True])
def test_merge_preserves_first_font_line_metrics(extended):
    fonts = []
    for cp, line, typo, win in [
        (0xE100, (800, -200, 10), (750, -250, 20), (900, 500)),
        (0xE101, (1200, -400, 50), (1100, -450, 60), (1250, 450)),
    ]:
        font = ttLib.TTFont(_make_fontfile_with_glyphs(cp, 2))
        hhea, os2 = font["hhea"], font["OS/2"]
        hhea.ascent, hhea.descent, hhea.lineGap = line
        os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap = typo
        os2.usWinAscent, os2.usWinDescent = win
        if extended:
            upper_tables(font)
        fonts.append(_compile(font))

    merged = _merge_and_recompile(fonts)
    hhea, os2 = merged["HHEA" if extended else "hhea"], merged["OS/2"]
    assert (hhea.ascent, hhea.descent, hhea.lineGap) == (800, -200, 10)
    assert (os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap) == (750, -250, 20)
    assert (os2.usWinAscent, os2.usWinDescent) == (1250, 500)


def _script_font(cp, count, ascent, descent):
    font = ttLib.TTFont(_make_fontfile_with_glyphs(cp, count + 1))
    font["hhea"].ascent, font["hhea"].descent = ascent, descent
    return font


def _base_scripts(merged):
    records = merged["BASE"].table.HorizAxis.BaseScriptList.BaseScriptRecord
    tags = [r.BaseScriptTag for r in records]
    assert tags == sorted(set(tags))
    return {r.BaseScriptTag: r.BaseScript for r in records}


def _extents(script):
    limits = script.DefaultMinMax
    return limits.MaxCoord.Coordinate, limits.MinCoord.Coordinate


@pytest.mark.parametrize("extended", [False, True])
def test_script_metrics(extended):
    latin = _script_font(0x41, 1, 800, -200)
    arabic = _script_font(0x621, 2, 1200, -500)
    deva = _script_font(0x915, 1, 900, -400)
    os2 = arabic["OS/2"]
    os2.version = 4
    os2.fsSelection |= 1 << 7
    os2.sTypoAscender, os2.sTypoDescender = 1100, -450
    if extended:
        upper_tables(latin)
    fonts = [latin, arabic, deva]
    merged = _merge_and_recompile(fonts)
    assert merged["HHEA" if extended else "hhea"].ascent == 800
    assert merged["BASE"].table.HorizAxis.BaseTagList is None
    scripts = _base_scripts(merged)
    assert {k: _extents(s) for k, s in scripts.items()} == {
        "arab": (1100, -450),
        "dev2": (900, -400),
        "deva": (900, -400),
        "latn": (800, -200),
    }
    assert all(s.BaseValues is None for s in scripts.values())
    options = Options()
    options.parse_opts(["--no-script-metrics"])
    assert "BASE" not in _merge_and_recompile(fonts, options)
    assert "BASE" not in _merge_and_recompile(fonts, Options(drop_tables=["BASE"]))


@pytest.mark.parametrize("extended", [False, True])
def test_script_metrics_line_gap(extended):
    latin = _script_font(0x41, 1, 800, -200)
    latin["hhea"].lineGap = 50
    if extended:
        upper_tables(latin)
    arabic = _script_font(0x621, 1, 1200, -500)
    arabic["hhea"].lineGap = 90
    os2 = arabic["OS/2"]
    os2.version = 4
    os2.fsSelection |= 1 << 7
    os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap = 1100, -450, 30
    fonts = [latin, arabic]
    scripts = _base_scripts(_merge_and_recompile(fonts))
    assert _extents(scripts["latn"]) == (800, -200)
    assert _extents(scripts["arab"]) == (1100, -450)

    options = Options()
    options.parse_opts(["--add-line-gap-to-descent"])
    merged = _merge_and_recompile(fonts, options)
    scripts = _base_scripts(merged)
    assert _extents(scripts["latn"]) == (800, -250)
    assert _extents(scripts["arab"]) == (1100, -480)
    hhea = merged["HHEA" if extended else "hhea"]
    assert (hhea.ascent, hhea.descent, hhea.lineGap) == (800, -200, 50)


def test_script_metrics_line_gap_out_of_range():
    latin = _script_font(0x41, 1, 800, -32768)
    latin["hhea"].lineGap = 1
    with pytest.raises(ValueError, match="BASE coordinate range"):
        _merge_and_recompile([latin], Options(add_line_gap_to_descent=True))


def test_script_metrics_uses_surviving_mappings():
    # The third font covers all five letters but only contributes E.
    fonts = [
        _script_font(0x44, 1, 800, -200),
        _script_font(0x41, 3, 900, -300),
        _script_font(0x41, 5, 1000, -500),
        _script_font(0x46, 3, 1100, -600),
        _script_font(0x20, 1, 1200, -700),
    ]
    merged = _merge_and_recompile(fonts)
    scripts = _base_scripts(merged)
    assert list(scripts) == ["latn"]
    assert _extents(scripts["latn"]) == (900, -300)
    assert "BASE" not in _merge_and_recompile(fonts[-1:])


def test_script_metrics_preserve_baselines_and_explicit_extents():
    latin = _script_font(0x41, 1, 800, -200)
    han = _script_font(0x4E00, 1, 1100, -350)
    addOpenTypeFeaturesFromString(
        han,
        """
        table BASE {
            HorizAxis.BaseTagList ideo romn;
            HorizAxis.BaseScriptList DFLT ideo -120 0, hani ideo -120 0;
            HorizAxis.MinMax hani dflt -300, 1000;
            HorizAxis.MinMax hani JAN -320, 1020;
            VertAxis.BaseTagList ideo romn;
            VertAxis.BaseScriptList hani ideo 0 120;
        } BASE;
    """,
    )
    existing = _merge_and_recompile([latin, han], Options(script_metrics=False))
    assert set(_base_scripts(existing)) == {"DFLT", "hani"}
    assert _extents(_base_scripts(existing)["hani"]) == (1000, -300)
    han["hhea"].lineGap = 75
    merged = _merge_and_recompile([latin, han], Options(add_line_gap_to_descent=True))
    assert (
        merged["BASE"].table.VertAxis
        == ttLib.TTFont(_compile(han))["BASE"].table.VertAxis
    )
    scripts = _base_scripts(merged)
    assert scripts["DFLT"].DefaultMinMax is None
    assert scripts["latn"].BaseValues == scripts["DFLT"].BaseValues
    assert _extents(scripts["latn"]) == (800, -200)
    assert _extents(scripts["hani"]) == (1000, -300)
    assert scripts["hani"].BaseLangSysRecord[0].MinMax.MaxCoord.Coordinate == 1020


def test_merge_base_axes():
    fonts = [_script_font(0x41 + i, 1, 800, -200) for i in range(2)]
    for font, lang in zip(fonts, ("SRB", "RUS")):
        addOpenTypeFeaturesFromString(
            font,
            f"""
            table BASE {{
                HorizAxis.BaseTagList romn;
                HorizAxis.BaseScriptList cyrl romn 0;
                HorizAxis.MinMax cyrl {lang} -250, 900;
            }} BASE;
        """,
        )
    merged = _merge_and_recompile(fonts)
    assert merged["BASE"].table.HorizAxis.BaseTagList.BaselineTag == ["romn"]
    script = _base_scripts(merged)["cyrl"]
    assert [r.BaseLangSysTag for r in script.BaseLangSysRecord] == ["RUS ", "SRB "]
    fonts[1]["BASE"].table.HorizAxis.BaseTagList.BaselineTag = ["ideo"]
    with pytest.raises(ValueError, match="different baseline tags"):
        _merge_and_recompile(fonts)


def test_merge_base_variations():
    from fontTools.varLib import builder
    from fontTools.varLib.varStore import VarStoreInstancer

    fonts = [_variable_font(0x41, 10), _variable_font(0x4E00, 30)]
    for font, tag, delta in zip(fonts, ("latn", "hani"), (10, 30)):
        addOpenTypeFeaturesFromString(
            font,
            f"""
            table BASE {{
                HorizAxis.BaseTagList romn;
                HorizAxis.BaseScriptList {tag} romn 0;
            }} BASE;
        """,
        )
        base = font["BASE"].table
        base.Version = 0x00010001
        base.VarStore = builder.buildVarStore(
            builder.buildVarRegionList([{"wght": (0, 1, 1)}], ["wght"]),
            [builder.buildVarData([0], [[delta]])],
        )
        coord = _base_scripts(font)[tag].BaseValues.BaseCoord[0]
        coord.Format = 3
        coord.DeviceTable = builder.buildVarDevTable(0)
    merged = _merge_and_recompile(fonts)
    base = merged["BASE"].table
    instancer = VarStoreInstancer(base.VarStore, merged["fvar"].axes, {"wght": 1.0})
    for tag, delta in [("latn", 10), ("hani", 30)]:
        device = _base_scripts(merged)[tag].BaseValues.BaseCoord[0].DeviceTable
        assert instancer[(device.StartSize << 16) | device.EndSize] == delta


@pytest.mark.parametrize(
    "table, shared, unique, rule",
    [
        ("GSUB", "salt", "ss01", "sub {} by {}"),
        ("GPOS", "kern", "vkrn", "pos {} -20"),
    ],
)
def test_merge_sorts_feature_records(table, shared, unique, rule):
    fonts = []
    for first_gid in (0xE100, 0xE200):
        font = ttLib.TTFont(_make_fontfile_with_glyphs(first_gid, 3))
        statement = rule.format(*font.getGlyphOrder()[1:])
        features = f"feature {shared} {{ script latn; {statement}; }} {shared};"
        if not fonts:
            features += f"feature {unique} {{ script grek; {statement}; }} {unique};"
        addOpenTypeFeaturesFromString(font, features)
        fonts.append(_compile(font))

    layout = _merge_and_recompile(fonts)[table].table
    records = layout.FeatureList.FeatureRecord
    assert [record.FeatureTag for record in records] == [shared, unique]
    features_by_script = {}
    for script in layout.ScriptList.ScriptRecord:
        (index,) = script.Script.DefaultLangSys.FeatureIndex
        record = records[index]
        features_by_script[script.ScriptTag] = (
            record.FeatureTag,
            record.Feature.LookupCount,
        )
    assert features_by_script == {"grek": (unique, 1), "latn": (shared, 2)}


@pytest.mark.parametrize(
    "table, rule", [("GSUB", "sub {} by {}"), ("GPOS", "pos {} -20")]
)
def test_merge_language_falls_back_to_each_inputs_default(table, rule):
    fonts = []
    for first_gid in (0xE100, 0xE200):
        font = ttLib.TTFont(_make_fontfile_with_glyphs(first_gid, 4))
        a, b, c = font.getGlyphOrder()[1:]
        features = f"feature test {{ script arab; {rule.format(a, b)};"
        if fonts:
            features += f" language ARA exclude_dflt; {rule.format(b, c)};"
        addOpenTypeFeaturesFromString(font, features + " } test;")
        fonts.append(_compile(font))

    layout = _merge_and_recompile(fonts)[table].table
    (script,) = layout.ScriptList.ScriptRecord
    (arabic,) = script.Script.LangSysRecord
    assert arabic.LangSysTag == "ARA "

    def lookups(langsys):
        (index,) = langsys.FeatureIndex
        return layout.FeatureList.FeatureRecord[index].Feature.LookupListIndex

    # The second font's ARA replaces only its own default lookup.
    assert lookups(script.Script.DefaultLangSys) == [0, 1]
    assert lookups(arabic.LangSys) == [0, 2]


@pytest.mark.parametrize("extended", [False, True])
def test_merge_synthetic_locl_precedes_source_locl(extended):
    first = _make_fontfile_with_glyphs(0x5B57, 2)
    second = ttLib.TTFont(_make_fontfile_with_glyphs(0x5B57, 3))
    base, localized = second.getGlyphOrder()[1:]
    addOpenTypeFeaturesFromString(
        second,
        f"feature locl {{ script hani; language ZHS; sub {base} by {localized}; }} locl;",
    )
    if extended:
        upper_tables(second)

    merged = _merge_and_recompile([first, second])
    gsub = merged["GSUB"].table
    features = gsub.FeatureList2 if extended else gsub.FeatureList
    lookups = gsub.LookupList2 if extended else gsub.LookupList
    (record,) = features.FeatureRecord
    assert record.FeatureTag == "locl"
    # Shapers apply lookups in LookupList order, regardless of feature order.
    assert record.Feature.LookupListIndex == [0, 1]
    default = merged.getBestCmap()[0x5B57]
    base, localized = merged.getGlyphOrder()[-2:]
    assert lookups.Lookup[0].SubTable[0].mapping == {default: base}
    assert lookups.Lookup[1].SubTable[0].mapping == {base: localized}


@pytest.mark.parametrize("first_in_memory", [False, True])
def test_merge_ttfont_inputs(first_in_memory, tmp_path):
    first = ttLib.TTFont(_make_fontfile_with_glyphs(0xE000, 2))
    second = ttLib.TTFont(_make_fontfile_with_glyphs(0xE000, 2))
    first.ensureDecompiled()
    FontBuilder(font=first).setupPost()
    second.ensureDecompiled()
    FontBuilder(font=second).setupPost()
    glyph_name = second.getBestCmap()[0xE000]
    for subtable in second["cmap"].tables:
        if subtable.isUnicode():
            subtable.cmap = {0xE001: glyph_name}
    second["hmtx"].metrics[glyph_name] = (777, 11)

    if not first_in_memory:
        first_path = tmp_path / "first.ttf"
        first.save(first_path)
        first = first_path
    merged = _merge_and_recompile([first, second])
    cmap = merged.getBestCmap()
    assert set(cmap) == {0xE000, 0xE001}
    assert cmap[0xE000] != cmap[0xE001]
    assert merged["hmtx"].metrics[cmap[0xE000]] == (500, 0)
    assert merged["hmtx"].metrics[cmap[0xE001]] == (777, 11)


@pytest.mark.parametrize("first_count", [2, 0xFFFF])
def test_merge_default_uvs_with_shared_base(first_count):
    # Both inputs map the same character. The first owns the nominal glyph
    # and the shared sequence, but the second owns the other sequence.
    first = ttLib.TTFont(_make_fontfile_with_glyphs(0x10000, first_count))
    second = ttLib.TTFont(_make_fontfile_with_glyphs(0x10000, 2))
    shared = (0x10000, 0xE0100, None)
    FontBuilder(font=first).setupCharacterMap(first.getBestCmap(), uvs=[shared])
    FontBuilder(font=second).setupCharacterMap(
        second.getBestCmap(), uvs=[shared, (0x10000, 0xE0101, None)]
    )

    merged = _merge_and_recompile([first, second])
    assert merged.getGlyphID(merged.getBestCmap()[0x10000]) == 1
    uvs = merged["cmap"].getcmap(0, 5)
    assert uvs.uvsDict == {
        0xE0100: [(0x10000, None)],
        0xE0101: [(0x10000, merged.getGlyphOrder()[-1])],
    }
    assert uvs.format == (15 if first_count == 0xFFFF else 14)


@pytest.mark.parametrize("first_format", [14, 15])
@pytest.mark.parametrize("second_format", [14, 15])
@pytest.mark.parametrize("high_glyph_ids", [False, True])
def test_merge_extended_uvs(first_format, second_format, high_glyph_ids):
    fontfiles = []
    count = 0x8001 if high_glyph_ids else 4
    for index, format in enumerate((first_format, second_format)):
        font = ttLib.TTFont(_make_fontfile_with_glyphs(0x10000 * (index + 1), count))
        glyphOrder = font.getGlyphOrder()
        uvs = ttLib.getTableModule("cmap").CmapSubtable.newSubtable(format)
        uvs.platformID = 0
        uvs.platEncID = 5
        uvs.language = 0
        uvs.cmap = {}
        uvs.uvsDict = {
            0xFE00: [(0x10000 * (index + 1), glyphOrder[-1])],
            0xE0100 + index: [(0x10000 * (index + 1) + 1, None)],
        }
        font["cmap"].tables.append(uvs)
        fontfiles.append(_compile(font))

    merger = Merger()
    merged = merger.merge(fontfiles)
    assert merged["cmap"].tables[0].format == (15 if high_glyph_ids else 14)
    expected = {
        0xFE00: [
            (0x10000, merger.glyphOrder[count - 1]),
            (0x20000, merger.glyphOrder[-1]),
        ],
        0xE0100: [(0x10001, None)],
        0xE0101: [(0x20001, None)],
    }
    assert merged["cmap"].tables[0].uvsDict == expected
    roundtripped = ttLib.TTFont(_compile(merged))
    actual = roundtripped["cmap"].tables[0].uvsDict
    for selector, mappings in expected.items():
        assert [codepoint for codepoint, _ in actual[selector]] == [
            codepoint for codepoint, _ in mappings
        ]
        for (_, actualGlyph), (_, expectedGlyph) in zip(actual[selector], mappings):
            if expectedGlyph is None:
                assert actualGlyph is None
            else:
                assert roundtripped.getGlyphID(actualGlyph) == merged.getGlyphID(
                    expectedGlyph
                )


@pytest.mark.parametrize(
    "non_bmp, extra_range",
    [(False, False), (True, False), (False, True)],
)
def test_merge_cmap_exceeding_format4_capacity(non_bmp, extra_range):
    fontfiles = []
    expected_cmap = {}
    expected_uvs = []
    for first_gid, start in [(0x20, 0x800), (0x40, 0x800 + 20000)]:
        font = ttLib.TTFont(_make_fontfile_with_glyphs(first_gid, 3))
        font.ensureDecompiled()
        glyphs = font.getGlyphOrder()[1:]
        cmap = {start + i: glyphs[i % 2] for i in range(20000)}
        if first_gid == 0x40:
            if non_bmp:
                cmap[0x10000] = glyphs[0]
            if extra_range:
                cmap.update(
                    {0x800 + 40000 + 100 + i: glyphs[i % 2] for i in range(1000)}
                )
        fb = FontBuilder(font=font)
        fb.setupCharacterMap(
            cmap, uvs=[(start, 0xFE0F, None), (start + 1, 0xFE0F, glyphs[0])]
        )
        fb.setupOS2()
        fb.setupPost()
        fontfiles.append(_compile(font))
        expected_cmap.update(cmap)
        expected_uvs.extend([(start, None), (start + 1, glyphs[0])])

    merged = _merge_and_recompile(fontfiles)
    assert merged.getBestCmap() == expected_cmap
    actual_uvs = merged["cmap"].getcmap(0, 5).uvsDict
    assert {selector: dict(mappings) for selector, mappings in actual_uvs.items()} == {
        0xFE0F: dict(expected_uvs)
    }


@pytest.mark.parametrize("reverse_order", [False, True])
def test_merge_prefers_format15_uvs(reverse_order):
    font = ttLib.TTFont(_make_fontfile_with_glyphs(0x10000, 4))
    glyphOrder = font.getGlyphOrder()
    subtables = []
    for format, glyph in ((14, glyphOrder[2]), (15, glyphOrder[3])):
        uvs = ttLib.getTableModule("cmap").CmapSubtable.newSubtable(format)
        uvs.platformID = 0
        uvs.platEncID = 5
        uvs.language = 0
        uvs.cmap = {}
        uvs.uvsDict = {0xFE00: [(0x10000, glyph)]}
        subtables.append(uvs)
    font["cmap"].tables.extend(reversed(subtables) if reverse_order else subtables)

    merger = Merger()
    merger.glyphOrder = glyphOrder
    merger.duplicateGlyphsPerFont = [{}]
    merged = ttLib.newTable("cmap").merge(merger, [font["cmap"]])
    assert merged.tables[0].uvsDict == {0xFE00: [(0x10000, glyphOrder[3])]}


@pytest.mark.parametrize("uvs_format", [14, 15])
@pytest.mark.parametrize("dmap_uvs", ["default", "nondefault", "zero"])
@pytest.mark.parametrize("dmap_only", [False, True])
@pytest.mark.parametrize("high_glyph_ids", [False, True])
def test_merge_dmap(uvs_format, dmap_uvs, dmap_only, high_glyph_ids):
    font = ttLib.TTFont(_make_fontfile_with_glyphs(0x10000, 4))
    glyphOrder = font.getGlyphOrder()
    module = ttLib.getTableModule("cmap")
    nominal = module.CmapSubtable.newSubtable(12)
    nominal.platformID = 3
    nominal.platEncID = 10
    nominal.language = 0
    nominal.cmap = {
        0x10000: glyphOrder[2],
        0x10001: glyphOrder[0],
        0x30000: glyphOrder[3],
    }
    base_uvs = module.CmapSubtable.newSubtable(uvs_format)
    base_uvs.platformID = 0
    base_uvs.platEncID = 5
    base_uvs.language = 0
    base_uvs.cmap = {}
    base_uvs.uvsDict = {
        0xFE00: [(0x10000, glyphOrder[3]), (0x10001, None)],
        0xE0100: [(0x10000, None)],
    }
    font["cmap"].tables.append(base_uvs)
    delta_uvs = module.CmapSubtable.newSubtable(uvs_format)
    delta_uvs.platformID = 0
    delta_uvs.platEncID = 5
    delta_uvs.language = 0
    delta_uvs.cmap = {}
    delta_uvs.uvsDict = {
        0xFE00: [
            (
                0x10000,
                {"default": None, "nondefault": glyphOrder[1], "zero": glyphOrder[0]}[
                    dmap_uvs
                ],
            ),
            (0x30000, glyphOrder[2]),
        ]
    }
    font["DMAP"] = ttLib.newTable("DMAP")
    font["DMAP"].tableVersion = 0
    font["DMAP"].tables = [delta_uvs, nominal]
    if dmap_only:
        del font["cmap"]

    second = _make_fontfile_with_glyphs(0x20000, 0xFFFF if high_glyph_ids else 4)
    first = _compile(font)
    merged = _merge_and_recompile(
        [second, first] if high_glyph_ids else [first, second]
    )
    glyph_offset = 0xFFFF if high_glyph_ids else 0
    assert "DMAP" not in merged
    cmap = merged.getBestCmap()
    assert merged.getGlyphID(cmap[0x10000]) == glyph_offset + 2
    assert merged.getGlyphID(cmap[0x30000]) == glyph_offset + 3
    assert merged.getGlyphID(cmap[0x20000]) == (1 if high_glyph_ids else 5)
    if dmap_only:
        assert 0x10001 not in cmap
    else:
        assert merged.getGlyphID(cmap[0x10001]) == glyph_offset + 2
    assert merged["cmap"].tables[0].format == (15 if high_glyph_ids else 14)
    uvs = {
        selector: dict(entries)
        for selector, entries in merged["cmap"].tables[0].uvsDict.items()
    }
    expected = {"default": None, "nondefault": 1, "zero": None if dmap_only else 3}[
        dmap_uvs
    ]
    if dmap_uvs == "zero" and dmap_only:
        assert 0x10000 not in uvs[0xFE00]
    elif expected is None:
        assert uvs[0xFE00][0x10000] is None
    else:
        assert merged.getGlyphID(uvs[0xFE00][0x10000]) == glyph_offset + expected
    assert merged.getGlyphID(uvs[0xFE00][0x30000]) == glyph_offset + 2
    if not dmap_only:
        assert uvs[0xFE00][0x10001] is None
        assert uvs[0xE0100][0x10000] is None


def test_merge_dmap_respects_drop_tables():
    font = ttLib.TTFont(_make_fontfile_with_glyphs(0x10000, 4))
    dmap = ttLib.newTable("DMAP")
    dmap.tableVersion = 0
    subtable = ttLib.getTableModule("cmap").CmapSubtable.newSubtable(12)
    subtable.platformID, subtable.platEncID, subtable.language = 3, 10, 0
    subtable.cmap = {0x10000: font.getGlyphOrder()[2]}
    dmap.tables = [subtable]
    font["DMAP"] = dmap
    options = Merger().options
    options.drop_tables = ["DMAP"]
    merged = _merge_and_recompile([_compile(font)], options)
    assert "DMAP" not in merged
    assert merged.getGlyphID(merged.getBestCmap()[0x10000]) == 1


@pytest.mark.parametrize("uvs_format", [14, 15])
def test_merge_dmap_uvs_only(uvs_format):
    font = ttLib.TTFont(_make_fontfile_with_glyphs(0x10000, 4))
    dmap = ttLib.newTable("DMAP")
    dmap.tableVersion = 0
    uvs = ttLib.getTableModule("cmap").CmapSubtable.newSubtable(uvs_format)
    uvs.platformID, uvs.platEncID, uvs.language = 0, 5, 0
    uvs.cmap = {}
    uvs.uvsDict = {0xFE00: [(0x10000, font.getGlyphOrder()[2])]}
    dmap.tables = [uvs]
    font["DMAP"] = dmap
    merged = _merge_and_recompile([_compile(font)])
    assert "DMAP" not in merged
    assert merged.getGlyphID(merged.getBestCmap()[0x10000]) == 1
    glyph = merged["cmap"].tables[0].uvsDict[0xFE00][0][1]
    assert merged.getGlyphID(glyph) == 2


@pytest.mark.parametrize("upper_family", [False, True])
@pytest.mark.parametrize("extended_header", [False, True])
@pytest.mark.parametrize("extended_formats", [False, True])
@pytest.mark.parametrize("context_format", [1, 2, 3])
@pytest.mark.parametrize("mark_filtering", [False, True])
@pytest.mark.parametrize("chaining", [False, True])
def test_merge_extended_layout(
    upper_family,
    extended_header,
    extended_formats,
    context_format,
    mark_filtering,
    chaining,
):
    from fontTools.otlLib import builder
    from fontTools.ttLib.beyond64k import _convert_layout_formats
    from fontTools.ttLib.tables import otTables as ot

    font = ttLib.TTFont(_make_fontfile_with_glyphs(0xE100, 4))
    first, second = font.getGlyphOrder()[1:3]
    addOpenTypeFeaturesFromString(
        font,
        f"""
        lookup Substitute {{ sub {first} by {second}; }} Substitute;
        lookup Position {{ pos {first} -20; }} Position;
        feature calt {{ sub {first}' lookup Substitute {second}; }} calt;
        feature kern {{ pos {first}' lookup Position {second}; }} kern;
        table GDEF {{
            GlyphClassDef [{first}], [], [{second}], [];
            LigatureCaretByPos {first} 0;
        }} GDEF;
        """,
    )
    for tag, builder_type in (
        ("GSUB", builder.ChainContextSubstBuilder),
        ("GPOS", builder.ChainContextPosBuilder),
    ):
        lookup_builder = builder_type(font, None)
        referenced_lookup = builder.SingleSubstBuilder(font, None)
        referenced_lookup.lookup_index = 0
        rule = builder.ChainContextualRule(
            [[font.getGlyphOrder()[3]]] if chaining else [],
            [[first], [second]],
            [[font.getGlyphOrder()[3]]] if chaining else [],
            [[referenced_lookup], None],
        )
        ruleset = builder.ChainContextualRuleset()
        ruleset.addRule(rule)
        if context_format == 1:
            subtable = lookup_builder.buildFormat1Subtable(ruleset, chaining)
        elif context_format == 2:
            subtable = lookup_builder.buildFormat2Subtable(
                ruleset, ruleset.format2ClassDefs(), chaining
            )
        else:
            subtable = lookup_builder.buildFormat3Subtable(rule, chaining)
        font[tag].table.LookupList.Lookup[1] = builder.buildLookup(
            [subtable], table=tag
        )
    if mark_filtering:
        font["GDEF"].table.MarkGlyphSetsDef = builder.buildMarkGlyphSetsDef(
            [{second}], font.getReverseGlyphMap()
        )
        font["GDEF"].table.Version = 0x00010002
        for tag in ("GSUB", "GPOS"):
            lookup = font[tag].table.LookupList.Lookup[0]
            lookup.LookupFlag |= 0x0010
            lookup.MarkFilteringSet = 0

    other = _make_fontfile_with_glyphs(0xE000, 4, add_layout=True)
    reference = _merge_and_recompile([other, _compile(font)])
    if upper_family:
        upper_tables(font)
    if extended_header:
        upper_tables(font, tables=["GSUB", "GPOS", "GDEF"])
    for tag in ("GSUB", "GPOS"):
        _convert_layout_formats(font[tag].table, extended_formats)
    merged = _merge_and_recompile([other, _compile(font)])
    if upper_family or extended_header:
        upper_tables(reference)
        assert "MAXP" in merged
        assert "maxp" not in merged
    else:
        assert "maxp" in merged
        assert "MAXP" not in merged
    for tag in ("GSUB", "GPOS", "GDEF"):
        assert merged[tag].compile(merged) == reference[tag].compile(reference)


def _make_fontfiles_with_required_features(tags, required):
    fonts = []
    substitutions = []
    for first_gid, tag, is_required in zip((0xE100, 0xE200), tags, required):
        font = ttLib.TTFont(_make_fontfile_with_glyphs(first_gid, 3))
        glyph1, glyph2 = font.getGlyphOrder()[1:]
        flag = " required" if is_required else ""
        addOpenTypeFeaturesFromString(
            font,
            f"feature {tag} {{ script latn; language dflt{flag};"
            f" sub {glyph1} by {glyph2}; }} {tag};",
        )
        fonts.append(_compile(font))
        substitutions.append({glyph1: glyph2})
    return fonts, substitutions


@pytest.mark.parametrize(
    "tags, required, expected_tag",
    [
        (("ss01", "ss02"), (True, False), "ss01"),
        (("ss01", "ss02"), (False, True), "ss02"),
        (("ss01", "ss01"), (True, True), "ss01"),
    ],
)
def test_merge_required_features(tags, required, expected_tag):
    fonts, substitutions = _make_fontfiles_with_required_features(tags, required)
    gsub = _merge_and_recompile(fonts)["GSUB"].table

    def lookups(index):
        return [
            gsub.LookupList.Lookup[i].SubTable[0].mapping
            for i in gsub.FeatureList.FeatureRecord[index].Feature.LookupListIndex
        ]

    (script,) = [
        s.Script for s in gsub.ScriptList.ScriptRecord if s.ScriptTag == "latn"
    ]
    langSys = script.DefaultLangSys
    required_feature = gsub.FeatureList.FeatureRecord[langSys.ReqFeatureIndex]
    assert required_feature.FeatureTag == expected_tag
    assert lookups(langSys.ReqFeatureIndex) == [
        s for s, r in zip(substitutions, required) if r
    ]
    assert [m for i in langSys.FeatureIndex for m in lookups(i)] == [
        s for s, r in zip(substitutions, required) if not r
    ]


@pytest.mark.parametrize("tags", [("liga", "ss02"), ("ss02", "liga")])
def test_merge_conflicting_required_features(tags):
    # Shapers can apply a required feature at a different time depending on its tag.
    fonts, _ = _make_fontfiles_with_required_features(tags, (True, True))
    with pytest.raises(ValueError, match="different required features .*%s.*%s" % tags):
        Merger().merge(fonts)


def test_merge_head_different_units_per_em():
    heads = []
    for units_per_em in (1000, 2048):
        head = ttLib.newTable("head")
        head.unitsPerEm = units_per_em
        heads.append(head)

    with pytest.raises(
        ValueError,
        match=r"Cannot merge fonts with different unitsPerEm values: \[1000, 2048\]",
    ):
        ttLib.newTable("head").merge(Merger(), heads)


@pytest.mark.parametrize("v1, v2", list(itertools.permutations(range(5 + 1), 2)))
def test_merge_OS2_mixed_versions(v1, v2):
    # https://github.com/fonttools/fonttools/issues/1865
    fontfiles = [
        _make_fontfile_with_OS2(version=v1),
        _make_fontfile_with_OS2(version=v2),
    ]
    merged = _merge_and_recompile(fontfiles)
    assert merged["OS/2"].version == max(v1, v2)


def test_merge_keeps_compact_tables_below_glyph_limit():
    fontfiles = [
        _make_fontfile_with_glyphs(0xE000, 10),
        _make_fontfile_with_glyphs(0xE100, 10),
    ]

    merged = _merge_and_recompile(fontfiles)

    assert "glyf" in merged
    assert "GLYF" not in merged
    assert "maxp" in merged
    assert "MAXP" not in merged


def test_merge_uses_upper_tables_above_glyph_limit():
    fontfiles = [
        _make_fontfile_with_glyphs(0x10000, 0x8001),
        _make_fontfile_with_glyphs(0x20000, 0x8001),
    ]

    merged = _merge_and_recompile(fontfiles)

    assert merged.hasExtendedGlyphIDs()
    assert "GLYF" in merged
    assert "glyf" not in merged
    assert "MAXP" in merged
    assert "maxp" not in merged
    assert "HHEA" in merged
    assert "HMTX" in merged
    assert "LOCA" in merged


def test_merge_uses_upper_layout_above_glyph_limit():
    fontfiles = [
        _make_fontfile_with_glyphs(0x10000, 0x8001, add_layout=True),
        _make_fontfile_with_glyphs(0x20000, 0x8001),
    ]

    merged = _merge_and_recompile(fontfiles)

    table = merged["GSUB"].table
    assert table.Version == 0x00010002
    assert table.ScriptList is None
    assert table.FeatureList is None
    assert table.LookupList is None
    assert table.ScriptList2 is not None
    assert table.FeatureList2 is not None
    assert table.LookupList2 is not None


def test_merge_preserves_upper_input_family_below_glyph_limit():
    fontfiles = [
        _upper_fontfile(_make_fontfile_with_glyphs(0xE000, 10)),
        _make_fontfile_with_glyphs(0xE100, 10),
    ]

    merged = _merge_and_recompile(fontfiles)

    assert "GLYF" in merged
    assert "glyf" not in merged
    assert "MAXP" in merged
    assert "maxp" not in merged


@pytest.mark.parametrize("source", ["file", "decompiled", "new_composite"])
def test_merge_preserves_glyph_positions(source):
    # Some icon font generators write a loose bounding box and side bearings that
    # match it, which renders the same as a tight one.
    font = ttLib.TTFont(_make_fontfile_with_glyphs(0xE000, 3), recalcBBoxes=False)
    composite, simple = font.getGlyphOrder()[1:]
    glyf = font["glyf"]
    pen = TTGlyphPen(None)
    pen.moveTo((100, 200))
    pen.lineTo((100, 600))
    pen.lineTo((400, 600))
    pen.closePath()
    glyf[simple] = pen.glyph()
    pen = TTGlyphPen(glyf)
    pen.addComponent(simple, (1, 0, 0, 1, 50, 0))
    glyf[composite] = pen.glyph()
    for name in (simple, composite):
        glyph = glyf[name]
        glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax = 0, 0, 500, 700
        font["hmtx"][name] = (500, 0)
    other = ttLib.TTFont(_make_fontfile_with_glyphs(0xE100, 2))
    for f in (font, other):
        fb = FontBuilder(font=f)
        fb.setupVerticalMetrics({name: (1000, 80) for name in f.getGlyphOrder()})
        fb.setupVerticalHeader()

    font = _compile(font)
    if source != "file":
        font = ttLib.TTFont(font)
        font.ensureDecompiled()
        font["head"].modified = 0
        if source == "new_composite":
            # A newly drawn composite has no bounds of its own.
            pen = TTGlyphPen(font["glyf"])
            pen.addComponent(simple, (1, 0, 0, 1, 50, 0))
            font["glyf"][composite] = pen.glyph()
            font["hmtx"][composite] = (500, 150)
            font["vmtx"][composite] = (1000, 180)

    merged = _merge_and_recompile([font, _compile(other)])
    if source != "file":
        assert (font["glyf"][simple].xMin, font["glyf"][simple].yMax) == (0, 700)
        assert font["head"].modified == 0
        assert font.recalcBBoxes
    glyf, hmtx, vmtx = merged["glyf"], merged["hmtx"], merged["vmtx"]
    assert (glyf[simple].xMin, glyf[simple].yMax) == (100, 600)
    assert (hmtx[simple], vmtx[simple]) == ((500, 100), (1000, 180))
    assert (glyf[composite].xMin, glyf[composite].yMax) == (150, 600)
    assert (hmtx[composite], vmtx[composite]) == ((500, 150), (1000, 180))


def _make_fontfile_with_MATH(glyphs, **kwargs):
    glyphOrder = [".notdef"] + glyphs
    fb = FontBuilder(unitsPerEm=1000)
    fb.setupGlyphOrder(glyphOrder)
    fb.setupCharacterMap({})
    fb.setupGlyf({gn: Glyph() for gn in glyphOrder})
    fb.setupHorizontalMetrics({gn: (500, 0) for gn in glyphOrder})
    fb.setupHorizontalHeader()
    fb.setupNameTable({"familyName": "TestMATH", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    if kwargs:
        buildMathTable(fb.font, **kwargs)
    return _compile(fb.font)


def test_merge_MATH():
    # https://github.com/fonttools/fonttools/issues/3823
    fontfiles = [
        _make_fontfile_with_MATH(
            ["a", "parenleft", "parenleft.size1"],
            constants={"AxisHeight": 250},
            italicsCorrections={"a": 10},
            mathKerns={"a": {"TopRight": ([100], [10, 20])}},
            minConnectorOverlap=20,
            vertGlyphVariants={
                "parenleft": [("parenleft", 700), ("parenleft.size1", 1000)]
            },
        ),
        _make_fontfile_with_MATH(
            ["b", "integral", "minus"],
            constants={"AxisHeight": 300},
            italicsCorrections={"b": 20},
            topAccentAttachments={"b": 250},
            extendedShapes={"integral"},
            minConnectorOverlap=30,
            horizGlyphVariants={"minus": [("minus", 500)]},
        ),
        _make_fontfile_with_MATH(["c"]),
    ]
    merged = _merge_and_recompile(fontfiles)

    table = merged["MATH"].table
    assert table.MathConstants.AxisHeight.Value == 250

    glyphInfo = table.MathGlyphInfo
    italics = glyphInfo.MathItalicsCorrectionInfo
    assert italics.Coverage.glyphs == ["a", "b"]
    assert [v.Value for v in italics.ItalicsCorrection] == [10, 20]
    topAccent = glyphInfo.MathTopAccentAttachment
    assert topAccent.TopAccentCoverage.glyphs == ["b"]
    assert [v.Value for v in topAccent.TopAccentAttachment] == [250]
    assert glyphInfo.ExtendedShapeCoverage.glyphs == ["integral"]
    assert glyphInfo.MathKernInfo.MathKernCoverage.glyphs == ["a"]
    assert len(glyphInfo.MathKernInfo.MathKernInfoRecords) == 1

    variants = table.MathVariants
    assert variants.MinConnectorOverlap == 20
    assert variants.VertGlyphCoverage.glyphs == ["parenleft"]
    assert [
        r.VariantGlyph for r in variants.VertGlyphConstruction[0].MathGlyphVariantRecord
    ] == ["parenleft", "parenleft.size1"]
    assert variants.HorizGlyphCoverage.glyphs == ["minus"]
    assert [
        r.VariantGlyph
        for r in variants.HorizGlyphConstruction[0].MathGlyphVariantRecord
    ] == ["minus"]


def _mark_base_font(script, *, add_mark=False, alternate=False):
    cmap = {0x72: "r", 0x6C: "l", 0x77: "w"}
    if add_mark:
        cmap[0x325] = "ringbelow"
    names = [".notdef", *cmap.values()]
    glyphs = {name: Glyph() for name in names}
    metrics = {name: (0 if name == "ringbelow" else 400, 0) for name in names}
    for name in ("r", "l", "w"):
        pen = TTGlyphPen(None)
        pen.moveTo((0, 0))
        pen.lineTo((110 if alternate and name == "l" else 100, 0))
        pen.lineTo((0, 200))
        pen.closePath()
        glyphs[name] = pen.glyph()
    if alternate:
        metrics["w"] = (500, 0)

    fb = FontBuilder(unitsPerEm=1000)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader()
    fb.setupNameTable({"familyName": "MarkBase", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    features = f"languagesystem {script} dflt; feature ccmp {{ sub r by r; }} ccmp;"
    if add_mark:
        features += """
            markClass ringbelow <anchor 2 0> @below;
            feature mark {
                pos base r <anchor 126 0> mark @below;
                pos base l <anchor 129 0> mark @below;
                pos base w <anchor 160 0> mark @below;
            } mark;
        """
    addOpenTypeFeaturesFromString(fb.font, features)
    return _compile(fb.font)


@pytest.fixture(params=[False, True])
def mark_base_fonts(request):
    # In issue #3407 Latin locl chooses a different copy of the same base
    # depending on which of the first two fonts provides Latin layout.
    fonts = [_mark_base_font("taml"), _mark_base_font("latn", alternate=True)]
    if request.param:
        fonts.reverse()
    return [*fonts, _mark_base_font("latn", add_mark=True)], request.param


@pytest.fixture
def merged_mark_bases(mark_base_fonts):
    fonts, reverse_order = mark_base_fonts
    return _merge_and_recompile(fonts), reverse_order


def test_merge_mark_anchors_for_duplicate_bases(merged_mark_bases):
    font, reverse_order = merged_mark_bases
    subtable = font["GPOS"].table.LookupList.Lookup[0].SubTable[0]
    assert subtable.MarkCoverage.glyphs == ["ringbelow"]
    anchor = subtable.MarkArray.MarkRecord[0].MarkAnchor
    assert (anchor.XCoordinate, anchor.YCoordinate) == (2, 0)
    anchors = {
        name: (record.BaseAnchor[0].XCoordinate, record.BaseAnchor[0].YCoordinate)
        for name, record in zip(
            subtable.BaseCoverage.glyphs, subtable.BaseArray.BaseRecord
        )
    }
    assert {anchors[name] for name in ("r", "r.1", "r.2")} == {(126, 0)}
    for name, x in (("l", 129), ("w", 160)):
        matching = name + ".1" if reverse_order else name
        different = name if reverse_order else name + ".1"
        assert anchors[matching] == anchors[name + ".2"] == (x, 0)
        assert different not in anchors


def test_merge_mark_anchors_for_duplicate_bases_not_shared(mark_base_fonts):
    # Use the merger's own result: saving and reloading it would give every
    # glyph separate anchor objects even if the merger shared them.
    fonts, _ = mark_base_fonts
    font = Merger().merge(fonts)
    subtable = font["GPOS"].table.LookupList.Lookup[0].SubTable[0]
    anchors = {
        name: record.BaseAnchor[0]
        for name, record in zip(
            subtable.BaseCoverage.glyphs, subtable.BaseArray.BaseRecord
        )
    }
    for name, other in itertools.combinations(anchors, 2):
        assert anchors[name] is not anchors[other]
    scale_upem(font, 2000)
    assert {anchors[name].XCoordinate for name in ("r", "r.1", "r.2")} == {252}


def test_merge_mark_anchors_for_duplicate_bases_shaping(merged_mark_bases):
    hb = pytest.importorskip("uharfbuzz")
    font, _ = merged_mark_bases
    buf = hb.Buffer()
    buf.add_str("r\u0325")
    buf.guess_segment_properties()
    hb.shape(hb.Font(hb.Face(_compile(font).getvalue())), buf)
    assert [(p.x_advance, p.x_offset, p.y_offset) for p in buf.glyph_positions] == [
        (400, 0, 0),
        (0, -276, 0),
    ]


def _make_fontfile_with_mark_filtering_set(
    codepoint,
    glyph_name,
    mark_glyph,
    mark_codepoint,
    *,
    corrupt_idx=None,
    drop_gdef=False,
):
    glyphOrder = [".notdef", glyph_name, mark_glyph]
    fb = FontBuilder(unitsPerEm=1000)
    fb.setupGlyphOrder(glyphOrder)
    fb.setupCharacterMap({codepoint: glyph_name, mark_codepoint: mark_glyph})
    fb.setupGlyf({gn: Glyph() for gn in glyphOrder})
    fb.setupHorizontalMetrics({gn: (500, 0) for gn in glyphOrder})
    fb.setupHorizontalHeader()
    fb.setupNameTable({"familyName": "TestMarkSet", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    addOpenTypeFeaturesFromString(
        fb.font,
        f"""
        feature ccmp {{
            lookup mark_lookup {{
                lookupflag UseMarkFilteringSet [{mark_glyph}];
                sub {glyph_name} by {glyph_name};
            }} mark_lookup;
        }} ccmp;
        """,
    )
    if corrupt_idx is not None:
        fb.font["GSUB"].table.LookupList.Lookup[0].MarkFilteringSet = corrupt_idx
    if drop_gdef:
        del fb.font["GDEF"]
    return _compile(fb.font)


def test_merge_missing_mark_filtering_set():
    # https://github.com/fonttools/fonttools/issues/3863
    fontfiles = [
        _make_fontfile_with_mark_filtering_set(
            0xE000, "a", "mark1", 0xE100, corrupt_idx=4
        ),
        _make_fontfile_with_mark_filtering_set(0xE001, "b", "mark2", 0xE101),
    ]
    merged = _merge_and_recompile(fontfiles)
    lookups = merged["GSUB"].table.LookupList.Lookup
    assert (lookups[0].LookupFlag, getattr(lookups[0], "MarkFilteringSet", None)) == (
        8,
        None,
    )
    assert (lookups[1].LookupFlag, lookups[1].MarkFilteringSet) == (16, 1)


def test_merge_mark_filtering_set_without_gdef():
    fontfiles = [
        _make_fontfile_with_mark_filtering_set(
            0xE000, "a", "mark1", 0xE100, drop_gdef=True
        ),
        _make_fontfile_with_mark_filtering_set(0xE001, "b", "mark2", 0xE101),
    ]
    merged = _merge_and_recompile(fontfiles)
    lookups = merged["GSUB"].table.LookupList.Lookup
    assert (lookups[0].LookupFlag, getattr(lookups[0], "MarkFilteringSet", None)) == (
        8,
        None,
    )
    assert (lookups[1].LookupFlag, lookups[1].MarkFilteringSet) == (16, 0)


def test_merge_mark_filtering_set_drop_gdef():
    fontfiles = [
        _make_fontfile_with_mark_filtering_set(0xE000, "a", "mark1", 0xE100),
        _make_fontfile_with_mark_filtering_set(0xE001, "b", "mark2", 0xE101),
    ]
    merged = _merge_and_recompile(fontfiles, options=Options(drop_tables={"GDEF"}))
    assert "GDEF" not in merged
    lookups = merged["GSUB"].table.LookupList.Lookup
    assert all(
        (l.LookupFlag, getattr(l, "MarkFilteringSet", None)) == (8, None)
        for l in lookups
    )


def _variable_font(cp, delta):
    from fontTools.ttLib.tables.TupleVariation import TupleVariation

    font = ttLib.TTFont(_make_fontfile_with_glyphs(cp, 2))
    fb = FontBuilder(font=font)
    fb.setupFvar([("wght", 400, 400, 700, "Weight")], [])
    glyph = font.getGlyphOrder()[1]
    variation = TupleVariation(
        {"wght": (0, 1, 1)}, [(0, 0), (delta, 0), (0, 0), (0, -delta)]
    )
    fb.setupGvar({glyph: [variation]})
    return font


@pytest.mark.parametrize("upper", [False, True])
def test_merge_variable_layout(upper):
    from fontTools.varLib.varStore import VarStoreInstancer

    fonts = [_variable_font(0xE100, 10), _variable_font(0xE200, 30)]
    for font, delta in zip(fonts, [10, 30]):
        glyph = font.getGlyphOrder()[1]
        addOpenTypeFeaturesFromString(
            font,
            f"feature kern {{ pos {glyph} (wght=400:0 wght=700:{delta}); }} kern;",
        )
    if upper:
        upper_tables(fonts[-1])
    merged = _merge_and_recompile(fonts)
    axes = merged["fvar"].axes
    assert merged["name"].getDebugName(axes[0].axisNameID) == "Weight"
    gvar = merged["GVAR" if upper else "gvar"]
    order = merged.getGlyphOrder()
    assert [gvar.variations[g][0].coordinates[-3][0] for g in order[1::2]] == [10, 30]
    store = merged["GDEF"].table.VarStore
    instancer = VarStoreInstancer(store, axes, {"wght": 1.0})
    gpos = merged["GPOS"].table
    lookups = gpos.LookupList2 if upper else gpos.LookupList
    deltas = []
    for lookup in lookups.Lookup:
        device = lookup.SubTable[0].Value.XAdvDevice
        deltas.append(instancer[(device.StartSize << 16) | device.EndSize])
    assert deltas == [10, 30]


@pytest.mark.parametrize(
    "tag, advance, side",
    [("HVAR", "AdvWidthMap", "LsbMap"), ("VVAR", "AdvHeightMap", "VOrgMap")],
)
def test_merge_variable_metrics(tag, advance, side):
    from fontTools.ttLib.tables import otTables as ot
    from fontTools.varLib import builder
    from fontTools.varLib.varStore import VarStoreInstancer

    a = _variable_font(0xE100, 10)
    b = _variable_font(0xE200, 20)
    c = _variable_font(0xE300, 30)
    static = _make_fontfile_with_glyphs(0xE400, 2)
    for font, rows in [(a, [[0], [10]]), (b, [[20], [4]])]:
        font[tag] = ttLib.newTable(tag)
        table = font[tag].table = getattr(ot, tag)()
        table.Version = 0x10000
        table.VarStore = builder.buildVarStore(
            builder.buildVarRegionList([{"wght": (0, 1, 1)}], ["wght"]),
            [builder.buildVarData([0], rows)],
        )
    table = b[tag].table
    # a uses implicit advance indices. b has explicit advance and side maps.
    # c only has phantom deltas. The static input has no deltas.
    setattr(
        table,
        advance,
        builder.buildVarIdxMap([ot.NO_VARIATION_INDEX, 0], b.getGlyphOrder()),
    )
    setattr(
        table,
        side,
        builder.buildVarIdxMap([ot.NO_VARIATION_INDEX, 1], b.getGlyphOrder()),
    )
    merged = _merge_and_recompile([a, static, b, c])
    result = merged[tag].table
    instancer = VarStoreInstancer(result.VarStore, merged["fvar"].axes, {"wght": 1})
    advances = getattr(result, advance)
    sides = getattr(result, side)
    order = merged.getGlyphOrder()
    assert [instancer[advances[g]] for g in order] == [0, 10, 0, 0, 0, 20, 0, 30]
    assert [instancer[sides[g]] for g in order] == [0, 0, 0, 0, 0, 4, 0, 0]


def test_merge_variable_names_and_avar():
    a = _variable_font(0xE100, 10)
    b = _variable_font(0xE200, 20)
    for font in (a, b):
        font["avar"] = ttLib.newTable("avar")
        font["avar"].segments = {"wght": {-1: -1, 0: 0, 0.5: 0.25, 1: 1}}
    FontBuilder(font=a).setupStat([dict(tag="wght", name="Weight")])
    merged = _merge_and_recompile([a, b])
    assert merged["avar"].segments == a["avar"].segments
    axis = merged["STAT"].table.DesignAxisRecord.Axis[0]
    assert merged["name"].getDebugName(axis.AxisNameID) == "Weight"


def test_merge_incompatible_variations():
    a = _variable_font(0xE100, 10)
    b = _variable_font(0xE200, 20)
    b["fvar"].axes[0].maxValue = 900
    with pytest.raises(ValueError, match="fvar axes"):
        Merger().merge([a, b])
    b["fvar"].axes[0].maxValue = 700
    b["avar"] = ttLib.newTable("avar")
    b["avar"].segments = {"wght": {-1: -1, 0: 0, 0.5: 0.25, 1: 1}}
    with pytest.raises(ValueError, match="avar mappings"):
        Merger().merge([a, b])
    with pytest.raises(ValueError, match="variable font first"):
        Merger().merge([_make_fontfile_with_glyphs(0xE300, 2), a])


if __name__ == "__main__":
    import sys

    sys.exit(unittest.main())
