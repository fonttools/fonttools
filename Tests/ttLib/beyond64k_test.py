from io import BytesIO
from pathlib import Path

import pytest

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.colorLib.builder import buildCOLR
from fontTools.otlLib import builder
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.beyond64k import (
    _convert_contextual_layout_formats,
    _convert_explicit_layout_formats,
    lower_tables,
    main,
    upper_tables,
)
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables._g_l_y_f import (
    Glyph,
    GlyphComponent,
    flagCubic,
    flagOnCurve,
)
from fontTools.ttLib.tables.otBase import CountReference, OTTableWriter
from fontTools.ttLib.tables.otTraverse import dfs_base_table

DATA_DIR = Path(__file__).parent / "data"


@pytest.mark.parametrize("uppercase", [False, True])
@pytest.mark.parametrize("fontfile", ["I.otf", "../../cffLib/data/varc-short-cff2.otf"])
def test_cff2_metric_header_recalculation(fontfile, uppercase):
    from fontTools.fontBuilder import FontBuilder

    font = TTFont(DATA_DIR / fontfile)
    FontBuilder(font=font).setupVerticalMetrics(
        {name: (800, 20) for name in font.getGlyphOrder()}
    )
    FontBuilder(font=font).setupVerticalHeader()
    font["hhea"].recalc(font)
    font["vhea"].recalc(font)
    if uppercase:
        upper_tables(font)
    hhea, hmtx = ("HHEA", "HMTX") if uppercase else ("hhea", "hmtx")
    vhea, vmtx = ("VHEA", "VMTX") if uppercase else ("vhea", "vmtx")
    assert font[hhea].advanceWidthMax < 5000
    assert font[vhea].advanceHeightMax < 6000
    font[hmtx].metrics = {name: (5000, 10) for name in font.getGlyphOrder()}
    font[vmtx].metrics = {name: (6000, 20) for name in font.getGlyphOrder()}

    stream = BytesIO()
    font.save(stream)
    reloaded = TTFont(BytesIO(stream.getvalue()))
    assert reloaded[hhea].advanceWidthMax == 5000
    assert reloaded[vhea].advanceHeightMax == 6000
    assert reloaded[hhea].minLeftSideBearing == 10
    assert reloaded[vhea].minTopSideBearing == 20


def layout_subtables(font, tag, table_type):
    return [
        path[-1].value
        for path in dfs_base_table(font[tag].table)
        if isinstance(path[-1].value, table_type)
    ]


def glyph_paths(font):
    glyph_set = font.getGlyphSet()
    paths = {}
    for name in font.getGlyphOrder():
        pen = SVGPathPen(glyph_set)
        glyph_set[name].draw(pen)
        paths[name] = pen.getCommands()
    return paths


def normalized_uvs_dict(uvs_dict):
    return {
        selector: sorted(entries, key=lambda item: (item[1] is not None, item[0]))
        for selector, entries in uvs_dict.items()
    }


def assert_layout_formats(font, extended):
    coverage_formats = (3, 4) if extended else (1, 2)
    ligature_format = 2 if extended else 1
    for tag in ("GSUB", "GPOS"):
        for coverage in layout_subtables(font, tag, otTables.Coverage):
            coverage.preWrite(font)
            assert coverage.Format in coverage_formats
    for ligature in layout_subtables(font, "GSUB", otTables.LigatureSubst):
        raw_table = ligature.preWrite(font)
        assert ligature.Format == ligature_format
        raw_table["Coverage"].preWrite(font)
        assert raw_table["Coverage"].Format in coverage_formats


@pytest.mark.parametrize(
    "table_type,compact_format,extended_format,compact_nested,extended_nested",
    [
        (otTables.SinglePos, 1, 3, (), ()),
        (otTables.SinglePos, 2, 4, (), ()),
        (
            otTables.PairPos,
            1,
            3,
            (otTables.PairSet, otTables.PairValueRecord),
            (otTables.PairSet2, otTables.PairValue2),
        ),
        (otTables.PairPos, 2, 4, (), ()),
        (
            otTables.CursivePos,
            1,
            2,
            (otTables.EntryExitRecord,),
            (otTables.EntryExit2,),
        ),
        (
            otTables.MarkBasePos,
            1,
            2,
            (
                otTables.MarkArray,
                otTables.MarkRecord,
                otTables.BaseArray,
                otTables.BaseRecord,
            ),
            (
                otTables.MarkArray2,
                otTables.MarkRecord2,
                otTables.BaseArray2,
                otTables.BaseRecord2,
            ),
        ),
        (
            otTables.MarkLigPos,
            1,
            2,
            (
                otTables.MarkArray,
                otTables.MarkRecord,
                otTables.LigatureArray,
                otTables.LigatureAttach,
                otTables.ComponentRecord,
            ),
            (
                otTables.MarkArray2,
                otTables.MarkRecord2,
                otTables.LigatureArray2,
                otTables.LigatureAttach2,
                otTables.ComponentRecord2,
            ),
        ),
        (
            otTables.MarkMarkPos,
            1,
            2,
            (
                otTables.MarkArray,
                otTables.MarkRecord,
                otTables.Mark2Array,
                otTables.Mark2Record,
            ),
            (
                otTables.MarkArray2,
                otTables.MarkRecord2,
                otTables.Mark2Array2,
                otTables.Mark2Record2,
            ),
        ),
        (otTables.ReverseChainSingleSubst, 1, 2, (), ()),
    ],
)
def test_convert_explicit_layout_format(
    table_type,
    compact_format,
    extended_format,
    compact_nested,
    extended_nested,
):
    table = table_type()
    table.Format = compact_format
    populate_explicit_layout_table(table)

    _convert_explicit_layout_formats(table, True)

    assert table.Format == extended_format
    assert nested_types(table, compact_nested + extended_nested) == extended_nested

    _convert_explicit_layout_formats(table, False)

    assert table.Format == compact_format
    assert nested_types(table, compact_nested + extended_nested) == compact_nested


def populate_explicit_layout_table(table):
    if isinstance(table, otTables.PairPos) and table.Format == 1:
        pair_set = otTables.PairSet()
        pair_set.PairValueRecord = [otTables.PairValueRecord()]
        table.PairSet = [pair_set]
    elif isinstance(table, otTables.CursivePos):
        table.EntryExitRecord = [otTables.EntryExitRecord()]
    elif isinstance(table, otTables.MarkBasePos):
        table.MarkArray = otTables.MarkArray()
        table.MarkArray.MarkRecord = [otTables.MarkRecord()]
        table.BaseArray = otTables.BaseArray()
        table.BaseArray.BaseRecord = [otTables.BaseRecord()]
    elif isinstance(table, otTables.MarkLigPos):
        table.MarkArray = otTables.MarkArray()
        table.MarkArray.MarkRecord = [otTables.MarkRecord()]
        table.LigatureArray = otTables.LigatureArray()
        ligature_attach = otTables.LigatureAttach()
        ligature_attach.ComponentRecord = [otTables.ComponentRecord()]
        table.LigatureArray.LigatureAttach = [ligature_attach]
    elif isinstance(table, otTables.MarkMarkPos):
        table.Mark1Array = otTables.MarkArray()
        table.Mark1Array.MarkRecord = [otTables.MarkRecord()]
        table.Mark2Array = otTables.Mark2Array()
        table.Mark2Array.Mark2Record = [otTables.Mark2Record()]


def nested_types(table, types):
    return tuple(
        type(path[-1].value)
        for path in dfs_base_table(table, skip_root=True)
        if isinstance(path[-1].value, types)
    )


@pytest.mark.parametrize(
    "builder_type,lookup_prefix",
    [
        (builder.ChainContextSubstBuilder, "Subst"),
        (builder.ChainContextPosBuilder, "Pos"),
    ],
)
@pytest.mark.parametrize("chaining", [False, True])
def test_convert_contextual_layout_formats(builder_type, lookup_prefix, chaining):
    font = TTFont()
    font.setGlyphOrder([".notdef", "a", "b", "c", "d"])
    lookup_builder = builder_type(font, None)
    lookup = builder.SingleSubstBuilder(font, None)
    lookup.lookup_index = 3
    rule = builder.ChainContextualRule(
        [["a"]] if chaining else [],
        [["b"], ["c"]],
        [["d"]] if chaining else [],
        [[lookup], None],
    )
    ruleset = builder.ChainContextualRuleset()
    ruleset.addRule(rule)

    subtables = [
        lookup_builder.buildFormat1Subtable(ruleset, chaining),
        lookup_builder.buildFormat2Subtable(
            ruleset, ruleset.format2ClassDefs(), chaining
        ),
    ]
    if not chaining:
        subtables.append(lookup_builder.buildFormat3Subtable(rule, chaining))

    for compact_format, subtable in enumerate(subtables, 1):
        _convert_contextual_layout_formats(subtable, True)
        assert subtable.Format == compact_format + 3
        assert_contextual_layout_attributes(
            subtable, lookup_prefix, compact_format, chaining, extended=True
        )
        compile_layout_subtable(subtable, font)

        _convert_contextual_layout_formats(subtable, False)
        assert subtable.Format == compact_format
        assert_contextual_layout_attributes(
            subtable, lookup_prefix, compact_format, chaining, extended=False
        )
        compile_layout_subtable(subtable, font)


def assert_contextual_layout_attributes(
    table, lookup_prefix, format, chaining, extended
):
    compact_prefix = ("Chain" if chaining else "") + lookup_prefix[:3]
    compact_rule = compact_prefix + ("ClassRule" if format == 2 else "Rule")
    compact_rule_set = compact_prefix + ("ClassSet" if format == 2 else "RuleSet")
    extended_rule = ("Chained" if chaining else "") + (
        "ClassSeqRule" if format == 2 else "SeqRule"
    )
    extended_rule_set = extended_rule + "Set"

    if format in (1, 2):
        rule_set_name = extended_rule_set if extended else compact_rule_set
        rule_name = extended_rule if extended else compact_rule
        rule_set = next(value for value in getattr(table, rule_set_name) if value)
        rule = getattr(rule_set, rule_name)[0]
    else:
        rule = table

    lookup_count = "SeqLookupCount" if extended else lookup_prefix + "Count"
    lookup_record = "SeqLookupRecord" if extended else lookup_prefix + "LookupRecord"
    assert getattr(rule, lookup_count) == 1
    assert isinstance(
        getattr(rule, lookup_record)[0],
        (
            otTables.SeqLookup
            if extended
            else getattr(otTables, lookup_prefix + "LookupRecord")
        ),
    )

    if format in (1, 2):
        input_name = "InputSequence"
        if not extended:
            input_name = "Class" if format == 2 and not chaining else "Input"
        assert getattr(rule, input_name)
        if chaining:
            backtrack_name = "BacktrackSequence" if extended else "Backtrack"
            lookahead_name = "LookAheadSequence" if extended else "LookAhead"
            assert getattr(rule, backtrack_name)
            assert getattr(rule, lookahead_name)


def compile_layout_subtable(table, font):
    lookup_type = {"LookupType": None}
    writer = OTTableWriter(
        localState={"LookupType": CountReference(lookup_type, "LookupType")}
    )
    table.compile(writer, font)
    writer.getAllData()


def build_contextual_layout_font():
    font = TTFont()
    font.importXML(DATA_DIR / "TestTTF-Regular.ttx")
    addOpenTypeFeaturesFromString(
        font,
        """
        feature calt { sub period by ellipsis; } calt;
        feature kern { pos period -20; } kern;
        """,
    )
    lookup = builder.SingleSubstBuilder(font, None)
    lookup.lookup_index = 0
    rule = builder.ChainContextualRule(
        [["space"]], [["period"], ["ellipsis"]], [["space"]], [[lookup], None]
    )
    ruleset = builder.ChainContextualRuleset()
    ruleset.addRule(rule)

    for tag, builder_type in (
        ("GSUB", builder.ChainContextSubstBuilder),
        ("GPOS", builder.ChainContextPosBuilder),
    ):
        lookup_builder = builder_type(font, None)
        subtables = []
        for chaining in (False, True):
            subtables.extend(
                [
                    lookup_builder.buildFormat1Subtable(ruleset, chaining),
                    lookup_builder.buildFormat2Subtable(
                        ruleset, ruleset.format2ClassDefs(), chaining
                    ),
                ]
            )
            if not chaining:
                subtables.append(lookup_builder.buildFormat3Subtable(rule, chaining))
        lookups = [builder.buildLookup([subtable], table=tag) for subtable in subtables]
        font[tag].table.LookupList.Lookup = lookups
        font[tag].table.LookupList.LookupCount = len(lookups)
    return font


def assert_contextual_formats(font, extended):
    expected = {
        otTables.ContextSubst: [4, 5, 6] if extended else [1, 2, 3],
        otTables.ChainContextSubst: [4, 5] if extended else [1, 2],
        otTables.ContextPos: [4, 5, 6] if extended else [1, 2, 3],
        otTables.ChainContextPos: [4, 5] if extended else [1, 2],
    }
    for table_type, formats in expected.items():
        tag = "GSUB" if "Subst" in table_type.__name__ else "GPOS"
        subtables = layout_subtables(font, tag, table_type)
        assert [subtable.Format for subtable in subtables] == formats


@pytest.mark.parametrize("lazy", [False, True])
def test_contextual_layout_end_to_end_round_trip(lazy):
    font = build_contextual_layout_font()

    upper_tables(font, tables={"GSUB", "GPOS"})
    data = BytesIO()
    font.save(data)
    data.seek(0)
    font = TTFont(data, lazy=lazy)
    assert_contextual_formats(font, True)

    lower_tables(font, tables={"GSUB", "GPOS"})
    data = BytesIO()
    font.save(data)
    data.seek(0)
    font = TTFont(data)
    assert_contextual_formats(font, False)


@pytest.mark.parametrize("lazy", [False, True])
def test_gdef_end_to_end_round_trip(lazy):
    font = TTFont()
    font.importXML(DATA_DIR / "TestTTF-Regular.ttx")
    addOpenTypeFeaturesFromString(
        font,
        """
        table GDEF {
            GlyphClassDef [period], [ellipsis], , ;
            LigatureCaretByPos ellipsis 300;
        } GDEF;
        """,
    )

    upper_tables(font, tables={"GDEF"})
    table = font["GDEF"].table
    assert table.Version == 0x00010004
    assert table.GlyphClassDef is None
    assert table.GlyphClassDef2 is not None
    assert table.LigCaretList is None
    assert isinstance(table.LigCaretList2, otTables.LigCaretList2)

    data = BytesIO()
    font.save(data)
    data.seek(0)
    font = TTFont(data, lazy=lazy)
    table = font["GDEF"].table
    assert table.Version == 0x00010004
    assert table.GlyphClassDef2 is not None
    assert isinstance(table.LigCaretList2, otTables.LigCaretList2)

    lower_tables(font, tables={"GDEF"})
    table = font["GDEF"].table
    assert table.Version == 0x00010000
    assert table.GlyphClassDef is not None
    assert table.GlyphClassDef2 is None
    assert isinstance(table.LigCaretList, otTables.LigCaretList)
    assert table.LigCaretList2 is None

    data = BytesIO()
    font.save(data)
    data.seek(0)
    font = TTFont(data)
    table = font["GDEF"].table
    assert table.Version == 0x00010000
    assert table.GlyphClassDef is not None
    assert isinstance(table.LigCaretList, otTables.LigCaretList)


@pytest.mark.parametrize("extended_header", [False, True])
@pytest.mark.parametrize("lazy", [False, True])
def test_subset_extended_contextual_layout(extended_header, lazy):
    from fontTools import subset
    from fontTools.misc.testTools import getXML
    from fontTools.ttLib.beyond64k import _convert_layout_formats

    font = build_contextual_layout_font()
    value = otTables.ValueRecord()
    value.XAdvance = -20
    for tag, subtable in (
        ("GSUB", builder.buildSingleSubstSubtable({"period": "ellipsis"})),
        (
            "GPOS",
            builder.buildSinglePos({"period": value}, font.getReverseGlyphMap())[0],
        ),
    ):
        table = font[tag].table
        table.LookupList.Lookup.insert(0, builder.buildLookup([subtable], table=tag))
        table.LookupList.LookupCount = len(table.LookupList.Lookup)
        feature = table.FeatureList.FeatureRecord[0].Feature
        feature.LookupListIndex = list(range(1, table.LookupList.LookupCount))
        feature.LookupCount = len(feature.LookupListIndex)

    def roundtrip(font, lazy=False):
        buf = BytesIO()
        font.save(buf)
        return TTFont(BytesIO(buf.getvalue()), lazy=lazy)

    reference = roundtrip(font)
    if extended_header:
        upper_tables(font, tables=["GSUB", "GPOS"])
    else:
        for tag in ("GSUB", "GPOS"):
            _convert_layout_formats(font[tag].table, True)
    font = roundtrip(font, lazy=lazy)

    for target in (reference, font):
        options = subset.Options()
        options.layout_features = ["*"]
        options.glyph_names = True
        subsetter = subset.Subsetter(options=options)
        subsetter.populate(glyphs=["space", "period", "ellipsis"])
        subsetter.subset(target)
    assert_contextual_formats(font, True)
    font = roundtrip(font)
    lower_tables(font, tables=["GSUB", "GPOS"])
    for tag in ("GSUB", "GPOS"):
        assert getXML(font[tag].table.toXML, font) == getXML(
            reference[tag].table.toXML, reference
        )


@pytest.mark.parametrize("extended_header", [False, True])
def test_max_context_extended_layout(extended_header):
    from fontTools.otlLib.maxContextCalc import maxCtxFont
    from fontTools.ttLib.beyond64k import _convert_layout_formats

    font = build_contextual_layout_font()
    assert maxCtxFont(font) == 3
    if extended_header:
        upper_tables(font, tables=["GSUB", "GPOS"])
    else:
        for tag in ("GSUB", "GPOS"):
            _convert_layout_formats(font[tag].table, True)
    assert maxCtxFont(font) == 3


@pytest.mark.parametrize("extended_header", [False, True])
@pytest.mark.parametrize("extended_formats", [False, True])
@pytest.mark.parametrize("lazy", [False, True])
def test_reorder_extended_layout(extended_header, extended_formats, lazy):
    from fontTools.fontBuilder import FontBuilder
    from fontTools.misc.testTools import getXML
    from fontTools.ttLib.beyond64k import _convert_layout_formats
    from fontTools.ttLib.reorderGlyphs import reorderGlyphs

    fb = FontBuilder(1000)
    order = [".notdef", "a", "b", "c", "d", "a_b", "acute", "grave"]
    fb.setupGlyphOrder(order)
    fb.setupPost()
    addOpenTypeFeaturesFromString(
        fb.font,
        """
        languagesystem DFLT dflt;
        markClass acute <anchor 0 0> @TOP;
        markClass grave <anchor 50 0> @TOP;
        feature liga { sub a b by a_b; } liga;
        feature rclt { rsub c [a b]' d by [b a]; } rclt;
        feature kern {
            pos a -50;
            pos b -60;
            pos a [b c] -30;
            pos b [a d] -40;
            pos [a c] [b d] -15;
        } kern;
        feature curs {
            pos cursive a <anchor 0 0> <anchor 300 0>;
            pos cursive b <anchor 0 10> <anchor 400 10>;
        } curs;
        feature mark {
            pos base a <anchor 100 300> mark @TOP;
            pos base b <anchor 200 400> mark @TOP;
            pos ligature a_b <anchor 100 300> mark @TOP
                ligComponent <anchor 200 300> mark @TOP;
        } mark;
        feature mkmk {
            pos mark acute <anchor 100 300> mark @TOP;
            pos mark grave <anchor 200 400> mark @TOP;
        } mkmk;
        table GDEF {
            LigatureCaretByPos a_b 100;
            LigatureCaretByPos d 200;
        } GDEF;
        """,
    )

    def roundtrip(font, lazy=False):
        stream = BytesIO()
        font.save(stream)
        return TTFont(BytesIO(stream.getvalue()), lazy=lazy)

    reference = roundtrip(fb.font)
    font = roundtrip(fb.font)
    if extended_header:
        upper_tables(font, tables=["GDEF", "GSUB", "GPOS"])
    for tag in ("GSUB", "GPOS"):
        _convert_layout_formats(font[tag].table, extended_formats)
    font = roundtrip(font, lazy=lazy)
    new_order = order[:1] + list(reversed(order[1:]))
    reorderGlyphs(reference, new_order)
    reorderGlyphs(font, new_order)
    font = roundtrip(font)
    lower_tables(font, tables=["GDEF", "GSUB", "GPOS"])
    for tag in ("GDEF", "GSUB", "GPOS"):
        assert getXML(font[tag].toXML, font) == getXML(reference[tag].toXML, reference)


@pytest.mark.parametrize("extended_header", [False, True])
@pytest.mark.parametrize("lazy", [False, True])
def test_reorder_extended_contextual_layout(extended_header, lazy):
    from fontTools.misc.testTools import getXML
    from fontTools.ttLib.beyond64k import _convert_layout_formats
    from fontTools.ttLib.reorderGlyphs import reorderGlyphs

    font = build_contextual_layout_font()
    lookup = builder.SingleSubstBuilder(font, None)
    lookup.lookup_index = 0
    rule = builder.ChainContextualRule(
        [[".null", "CR"]],
        [["period", "ellipsis"], ["space"]],
        [[".null", "CR"]],
        [[lookup], None],
    )
    ruleset = builder.ChainContextualRuleset()
    ruleset.addRule(rule)
    for tag, builder_type in (
        ("GSUB", builder.ChainContextSubstBuilder),
        ("GPOS", builder.ChainContextPosBuilder),
    ):
        lookup_builder = builder_type(font, None)
        subtables = []
        for chaining in (False, True):
            subtables.extend(
                [
                    lookup_builder.buildFormat1Subtable(ruleset, chaining),
                    lookup_builder.buildFormat2Subtable(
                        ruleset, ruleset.format2ClassDefs(), chaining
                    ),
                    lookup_builder.buildFormat3Subtable(rule, chaining),
                ]
            )
        font[tag].table.LookupList.Lookup = [
            builder.buildLookup([st], table=tag) for st in subtables
        ]

    def roundtrip(font, lazy=False):
        stream = BytesIO()
        font.save(stream)
        return TTFont(BytesIO(stream.getvalue()), lazy=lazy)

    reference = roundtrip(font)
    if extended_header:
        upper_tables(font, tables=["GSUB", "GPOS"])
    else:
        for tag in ("GSUB", "GPOS"):
            _convert_layout_formats(font[tag].table, True)
    font = roundtrip(font, lazy=lazy)
    order = font.getGlyphOrder()
    order = order[:1] + list(reversed(order[1:]))
    reorderGlyphs(reference, order)
    reorderGlyphs(font, order)
    font = roundtrip(font)
    lower_tables(font, tables=["GSUB", "GPOS"])
    for tag in ("GSUB", "GPOS"):
        assert getXML(font[tag].toXML, font) == getXML(reference[tag].toXML, reference)


def test_base_end_to_end_round_trip():
    font = TTFont()
    font.importXML(DATA_DIR / "TestTTF-Regular.ttx")
    addOpenTypeFeaturesFromString(
        font,
        """
        table BASE {
            HorizAxis.BaseTagList romn;
            HorizAxis.BaseScriptList latn romn 0;
        } BASE;
        """,
    )
    coord = (
        font["BASE"]
        .table.HorizAxis.BaseScriptList.BaseScriptRecord[0]
        .BaseScript.BaseValues.BaseCoord[0]
    )
    coord.Format = 2
    coord.ReferenceGlyph = "period"
    coord.BaseCoordPoint = 0

    upper_tables(font, tables={"BASE"})
    assert coord.Format == 4
    data = BytesIO()
    font.save(data)
    data.seek(0)
    font = TTFont(data)
    coord = (
        font["BASE"]
        .table.HorizAxis.BaseScriptList.BaseScriptRecord[0]
        .BaseScript.BaseValues.BaseCoord[0]
    )
    assert coord.Format == 4

    lower_tables(font, tables={"BASE"})
    assert coord.Format == 2
    data = BytesIO()
    font.save(data)
    data.seek(0)
    font = TTFont(data)
    coord = (
        font["BASE"]
        .table.HorizAxis.BaseScriptList.BaseScriptRecord[0]
        .BaseScript.BaseValues.BaseCoord[0]
    )
    assert coord.Format == 2


def test_jstf_end_to_end_round_trip():
    font = TTFont()
    font.importXML(DATA_DIR / "TestTTF-Regular.ttx")
    font["JSTF"] = newTable("JSTF")
    table = font["JSTF"].table = otTables.JSTF()
    table.Version = 0x00010000
    table.JstfScriptCount = 1
    record = otTables.JstfScriptRecord()
    record.JstfScriptTag = "latn"
    record.JstfScript = otTables.JstfScript()
    record.JstfScript.ExtenderGlyph = otTables.ExtenderGlyph()
    record.JstfScript.ExtenderGlyph.GlyphCount = 1
    record.JstfScript.ExtenderGlyph.ExtenderGlyph = ["period"]
    record.JstfScript.DefJstfLangSys = None
    record.JstfScript.JstfLangSysCount = 0
    record.JstfScript.JstfLangSysRecord = []
    table.JstfScriptRecord = [record]

    upper_tables(font, tables={"JSTF"})
    table = font["JSTF"].table
    assert table.Version == 0x00010001
    assert getattr(table, "JstfScriptRecord", None) is None
    assert isinstance(table.JstfScriptRecord2[0], otTables.JstfScriptRecord2)
    assert isinstance(table.JstfScriptRecord2[0].JstfScript, otTables.JstfScript2)
    assert isinstance(
        table.JstfScriptRecord2[0].JstfScript.ExtenderGlyph, otTables.ExtenderGlyph2
    )
    data = BytesIO()
    font.save(data)
    data.seek(0)
    font = TTFont(data)
    assert isinstance(
        font["JSTF"].table.JstfScriptRecord2[0].JstfScript.ExtenderGlyph,
        otTables.ExtenderGlyph2,
    )

    lower_tables(font, tables={"JSTF"})
    table = font["JSTF"].table
    assert table.Version == 0x00010000
    assert isinstance(table.JstfScriptRecord[0], otTables.JstfScriptRecord)
    assert isinstance(table.JstfScriptRecord[0].JstfScript, otTables.JstfScript)
    assert isinstance(
        table.JstfScriptRecord[0].JstfScript.ExtenderGlyph, otTables.ExtenderGlyph
    )
    data = BytesIO()
    font.save(data)
    data.seek(0)
    font = TTFont(data)
    assert isinstance(
        font["JSTF"].table.JstfScriptRecord[0].JstfScript.ExtenderGlyph,
        otTables.ExtenderGlyph,
    )


def test_round_trip_companion_tables():
    font = TTFont()
    font.importXML(DATA_DIR / "TestTTF-Regular.ttx")
    data = BytesIO()
    font.save(data)
    data.seek(0)
    font = TTFont(data)
    expected_paths = glyph_paths(font)

    upper_tables(font)

    assert {"GLYF", "LOCA", "MAXP", "HHEA", "HMTX"} <= set(font.keys())
    assert not {"glyf", "loca", "maxp", "hhea", "hmtx"} & set(font.keys())

    data = BytesIO()
    font.save(data)
    data.seek(0)
    font = TTFont(data)
    assert glyph_paths(font) == expected_paths

    lower_tables(font)

    assert {"glyf", "loca", "maxp", "hhea", "hmtx"} <= set(font.keys())
    assert not {"GLYF", "LOCA", "MAXP", "HHEA", "HMTX"} & set(font.keys())

    data = BytesIO()
    font.save(data)
    data.seek(0)
    font = TTFont(data)
    assert font.getGlyphOrder() == list(expected_paths)
    assert glyph_paths(font) == expected_paths


def test_head_written_after_LOCA_with_long_loca():
    # A beyond-64k font with long loca must write 'head' after the uppercase 'LOCA'
    # companion (head.dependencies), otherwise head freezes a stale indexToLocFormat
    # before LOCA is compiled and the saved font is corrupt. Build a font whose glyf
    # exceeds the short-loca limit, uppercase it, and round-trip.
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    def big_glyph():
        # large coordinate deltas -> 2-byte coords, so a few glyphs exceed the
        # short-loca limit (0x1FFFE) without a huge point count
        pen = TTGlyphPen(None)
        pen.moveTo((0, 0))
        for i in range(1, 12000):  # < 65535 points/contour
            # % 20000 wraps coords into a bounded box so the int16 glyph bbox
            # (xMin/xMax/yMin/yMax) doesn't overflow
            pen.lineTo(((i * 977) % 20000, (i * 1013) % 20000))
        pen.closePath()
        return pen.glyph()

    order = [".notdef", "A", "B", "C", "D"]
    glyphs = {g: Glyph() for g in order}
    for g in ("A", "B", "C"):
        glyphs[g] = big_glyph()

    fb = FontBuilder(unitsPerEm=1000)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({0x41: "A"})
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({g: (500, 0) for g in order})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Test", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.setupMaxp()
    font = fb.font

    assert len(font["glyf"].compile(font)) > 0x1FFFE, "test font must need long loca"
    expected_coords = list(font["glyf"]["A"].coordinates)

    upper_tables(font, validate=False)
    assert "LOCA" in font

    data = BytesIO()
    font.save(data)
    data.seek(0)
    font = TTFont(data)

    # Without the head.dependencies fix this is 0 (stale), making the reloaded loca
    # offsets garbage.
    assert font["head"].indexToLocFormat == 1
    # 'A' is the second glyph; names are kept (< 64k glyphs). Its outline must
    # survive the round-trip intact.
    assert list(font["GLYF"]["A"].coordinates) == expected_coords


def short_loca_gvar_font(uppercase):
    """A variable font with four glyphs, whose loca and gvar cover only two."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib.tables.DefaultTable import DefaultTable
    from fontTools.ttLib.tables.TupleVariation import TupleVariation

    order = [".notdef", "A", "B", "C"]
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((0, 700))
    pen.lineTo((500, 700))
    pen.closePath()

    fb = FontBuilder(unitsPerEm=1000)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({0x41: "A", 0x42: "B", 0x43: "C"})
    fb.setupGlyf({name: Glyph() for name in order} | {"A": pen.glyph()})
    fb.setupHorizontalMetrics({name: (600, 0) for name in order})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Test", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.setupFvar([("wght", 400, 400, 900, "Weight")], [])
    deltas = [(0, 0), (0, 0), (100, 0), (0, 0), (100, 0), (0, 0), (0, 0)]
    fb.setupGvar({"A": [TupleVariation({"wght": (0, 1, 1)}, deltas)]})
    fb.setupMaxp()
    font = fb.font
    if uppercase:
        upper_tables(font, validate=False)

    data = BytesIO()
    font.save(data)
    font = TTFont(data)
    loca, gvar = ("LOCA", "GVAR") if uppercase else ("loca", "gvar")
    raw = {tag: bytearray(font.reader[tag]) for tag in (loca, gvar)}
    del raw[loca][len(raw[loca]) // 5 * 3 :]
    countSize = 3 if uppercase else 2
    countOffset = 12
    assert raw[gvar][countOffset:][:countSize] == (4).to_bytes(countSize, "big")
    raw[gvar][countOffset : countOffset + countSize] = (2).to_bytes(countSize, "big")
    for tag, tableData in raw.items():
        font.tables[tag] = DefaultTable(tag)
        font.tables[tag].data = bytes(tableData)

    data = BytesIO()
    font.save(data)
    return data


@pytest.mark.parametrize("lazy", [True, None, False])
@pytest.mark.parametrize("uppercase", [False, True])
def test_loca_and_gvar_end_before_last_glyph(uppercase, lazy, caplog):
    # Both tables have a glyph count of their own. The glyphs after the end of loca
    # are empty, and those after the end of gvar have no variations.
    data = short_loca_gvar_font(uppercase)
    glyf, loca, gvar = (
        ("GLYF", "LOCA", "GVAR") if uppercase else ("glyf", "loca", "gvar")
    )
    font = TTFont(data, lazy=lazy)
    assert len(font[loca]) == 3
    assert ("corrupt 'loca' table" in caplog.text) == (not uppercase)
    assert list(font[glyf].keys()) == font.getGlyphOrder()
    assert font[glyf]["A"].numberOfContours == 1
    assert font[glyf]["C"].numberOfContours == 0
    assert list(font[gvar].variations) == font.getGlyphOrder()
    assert len(font[gvar].variations["A"]) == 1
    assert font[gvar].variations["B"] == font[gvar].variations["C"] == []

    glyphSet = font.getGlyphSet(location={"wght": 900})
    pen = SVGPathPen(glyphSet)
    glyphSet["C"].draw(pen)
    assert pen.getCommands() == ""
    glyphSet["A"].draw(pen)
    assert pen.getCommands() == "M0 0V700H600Z"

    # Compiling writes full tables.
    data = BytesIO()
    font.save(data)
    font = TTFont(data)
    assert len(font[loca]) == 5
    assert font[gvar].compile(font) == font.reader[gvar]
    assert font[gvar].glyphCount == 4


@pytest.mark.parametrize("uppercase", [False, True])
def test_subset_and_instantiate_glyphs_after_end_of_loca(uppercase):
    from fontTools.subset import Options, Subsetter
    from fontTools.varLib.instancer import instantiateVariableFont

    glyf = "GLYF" if uppercase else "glyf"
    font = TTFont(short_loca_gvar_font(uppercase))
    subsetter = Subsetter(Options(glyph_names=True))
    subsetter.populate(unicodes=[0x41, 0x43])
    subsetter.subset(font)
    data = BytesIO()
    font.save(data)
    font = TTFont(data)
    assert font.getGlyphOrder() == [".notdef", "A", "C"]
    assert font[glyf]["C"].numberOfContours == 0

    font = instantiateVariableFont(
        TTFont(short_loca_gvar_font(uppercase)), {"wght": 900}
    )
    assert font[glyf]["A"].xMax == 600
    assert font[glyf]["C"].numberOfContours == 0


def test_upper_tables_replaces_bmp_format4_cmap_with_format12():
    font = TTFont()
    font.setGlyphOrder(
        [".notdef"] + [f"glyph{i}" for i in range(1, 0x10000)] + ["highGlyph"]
    )

    cmap4 = CmapSubtable.newSubtable(4)
    cmap4.platformID = 3
    cmap4.platEncID = 1
    cmap4.language = 0
    cmap4.cmap = {0x41: "highGlyph"}

    font["cmap"] = newTable("cmap")
    font["cmap"].tableVersion = 0
    font["cmap"].tables = [cmap4]

    upper_tables(font)

    assert [subtable.format for subtable in font["cmap"].tables] == [12]
    assert font["cmap"].tables[0].platformID == 3
    assert font["cmap"].tables[0].platEncID == 10
    assert font["cmap"].tables[0].cmap == {0x41: "highGlyph"}
    font["cmap"].compile(font)


@pytest.mark.parametrize("tag", ["cmap", "DMAP"])
@pytest.mark.parametrize("encoding", [0, 2])
@pytest.mark.parametrize("unicode_companion", [False, True])
def test_upper_tables_preserves_nonunicode_format4(tag, encoding, unicode_companion):
    font = TTFont()
    font.setGlyphOrder([".notdef"] + [f"glyph{i}" for i in range(1, 0x10001)])
    legacy = CmapSubtable.newSubtable(4)
    legacy.platformID = 3
    legacy.platEncID = encoding
    legacy.language = 0
    legacy.cmap = {0xF041: "glyph1"}
    font[tag] = newTable(tag)
    font[tag].tableVersion = 0
    font[tag].tables = [legacy]
    if unicode_companion:
        unicode = CmapSubtable.newSubtable(4)
        unicode.platformID = 3
        unicode.platEncID = 1
        unicode.language = 0
        unicode.cmap = {0x42: "glyph65536"}
        font[tag].tables.append(unicode)

    upper_tables(font)

    assert legacy in font[tag].tables
    assert legacy.format == 4 and legacy.cmap == {0xF041: "glyph1"}
    unicode_tables = [sub for sub in font[tag].tables if sub.format == 12]
    if unicode_companion:
        assert len(unicode_tables) == 1
        assert unicode_tables[0].cmap == {0x42: "glyph65536"}
    else:
        assert not unicode_tables
    data = font[tag].compile(font)
    reloaded = newTable(tag)
    reloaded.decompile(data, font)
    assert reloaded.getcmap(3, encoding).cmap == legacy.cmap


def test_upper_tables_converts_high_uvs_format14_to_format15():
    font = TTFont()
    font.setGlyphOrder(
        [".notdef", "lowGlyph"]
        + [f"glyph{i}" for i in range(2, 0x10000)]
        + ["highGlyph"]
    )

    cmap14 = CmapSubtable.newSubtable(14)
    cmap14.platformID = 0
    cmap14.platEncID = 5
    cmap14.language = 0xFF
    cmap14.cmap = {}
    cmap14.uvsDict = {0xFE00: [(0x41, "highGlyph"), (0x42, None)]}

    font["cmap"] = newTable("cmap")
    font["cmap"].tableVersion = 0
    font["cmap"].tables = [cmap14]

    upper_tables(font)

    assert [subtable.format for subtable in font["cmap"].tables] == [15]
    assert font["cmap"].tables[0].uvsDict == {
        0xFE00: [(0x41, "highGlyph"), (0x42, None)]
    }
    data = font["cmap"].tables[0].compile(font)
    cmap15 = CmapSubtable.newSubtable(15)
    cmap15.decompile(data, font)
    assert normalized_uvs_dict(cmap15.uvsDict) == normalized_uvs_dict(
        font["cmap"].tables[0].uvsDict
    )


def test_upper_tables_converts_DMAP_formats():
    font = TTFont()
    font.setGlyphOrder(
        [".notdef"] + [f"glyph{i}" for i in range(1, 0x10000)] + ["highGlyph"]
    )

    dmap4 = CmapSubtable.newSubtable(4)
    dmap4.platformID = 3
    dmap4.platEncID = 1
    dmap4.language = 0
    dmap4.cmap = {0x41: "highGlyph"}
    dmap14 = CmapSubtable.newSubtable(14)
    dmap14.platformID = 0
    dmap14.platEncID = 5
    dmap14.language = 0xFF
    dmap14.cmap = {}
    dmap14.uvsDict = {0xFE00: [(0x42, "highGlyph")]}

    font["DMAP"] = newTable("DMAP")
    font["DMAP"].tableVersion = 0
    font["DMAP"].tables = [dmap4, dmap14]

    upper_tables(font)

    assert {subtable.format for subtable in font["DMAP"].tables} == {12, 15}
    assert next(t for t in font["DMAP"].tables if t.format == 12).cmap == {
        0x41: "highGlyph"
    }
    assert next(t for t in font["DMAP"].tables if t.format == 15).uvsDict == {
        0xFE00: [(0x42, "highGlyph")]
    }
    font["DMAP"].compile(font)


def test_upper_tables_keeps_low_uvs_format14():
    font = TTFont()
    font.setGlyphOrder(
        [".notdef", "lowGlyph"]
        + [f"glyph{i}" for i in range(2, 0x10000)]
        + ["highGlyph"]
    )

    cmap14 = CmapSubtable.newSubtable(14)
    cmap14.platformID = 0
    cmap14.platEncID = 5
    cmap14.language = 0xFF
    cmap14.cmap = {}
    cmap14.uvsDict = {0xFE00: [(0x41, "lowGlyph"), (0x42, None)]}

    font["cmap"] = newTable("cmap")
    font["cmap"].tableVersion = 0
    font["cmap"].tables = [cmap14]

    upper_tables(font)

    assert [subtable.format for subtable in font["cmap"].tables] == [14]
    font["cmap"].tables[0].compile(font)


def test_lower_tables_converts_format15_to_format14_when_safe():
    font = TTFont()
    font.setGlyphOrder([".notdef", "lowGlyph"])

    cmap15 = CmapSubtable.newSubtable(15)
    cmap15.platformID = 0
    cmap15.platEncID = 5
    cmap15.language = 0xFF
    cmap15.cmap = {}
    cmap15.uvsDict = {0xFE00: [(0x41, "lowGlyph"), (0x42, None)]}

    font["cmap"] = newTable("cmap")
    font["cmap"].tableVersion = 0
    font["cmap"].tables = [cmap15]

    lower_tables(font, validate=False)

    assert [subtable.format for subtable in font["cmap"].tables] == [14]
    assert font["cmap"].tables[0].uvsDict == {
        0xFE00: [(0x41, "lowGlyph"), (0x42, None)]
    }
    font["cmap"].tables[0].compile(font)


def test_lower_tables_converts_DMAP_format15_to_format14_when_safe():
    font = TTFont()
    font.setGlyphOrder([".notdef", "lowGlyph"])

    dmap15 = CmapSubtable.newSubtable(15)
    dmap15.platformID = 0
    dmap15.platEncID = 5
    dmap15.language = 0xFF
    dmap15.cmap = {}
    dmap15.uvsDict = {0xFE00: [(0x41, "lowGlyph"), (0x42, None)]}

    font["DMAP"] = newTable("DMAP")
    font["DMAP"].tableVersion = 0
    font["DMAP"].tables = [dmap15]

    lower_tables(font, validate=False)

    assert [subtable.format for subtable in font["DMAP"].tables] == [14]
    assert font["DMAP"].tables[0].uvsDict == {
        0xFE00: [(0x41, "lowGlyph"), (0x42, None)]
    }
    font["DMAP"].compile(font)


def test_lower_tables_rejects_high_format15_uvs():
    font = TTFont()
    font.setGlyphOrder(
        [".notdef"] + [f"glyph{i}" for i in range(1, 0x10000)] + ["highGlyph"]
    )

    cmap15 = CmapSubtable.newSubtable(15)
    cmap15.platformID = 0
    cmap15.platEncID = 5
    cmap15.language = 0xFF
    cmap15.cmap = {}
    cmap15.uvsDict = {0xFE00: [(0x41, "highGlyph")]}

    font["cmap"] = newTable("cmap")
    font["cmap"].tableVersion = 0
    font["cmap"].tables = [cmap15]

    with pytest.raises(ValueError, match="format 15 glyph IDs"):
        lower_tables(font, validate=False)


def test_upper_tables_drops_beyond64k_post_glyph_names():
    font = TTFont()
    font.setGlyphOrder(
        [".notdef"] + [f"glyph{i}" for i in range(1, 0x10000)] + ["highGlyph"]
    )
    post = font["post"] = newTable("post")
    post.formatType = 2.0
    post.italicAngle = 0
    post.underlinePosition = 0
    post.underlineThickness = 0
    post.isFixedPitch = 0
    post.minMemType42 = 0
    post.maxMemType42 = 0
    post.minMemType1 = 0
    post.maxMemType1 = 0
    post.extraNames = ["highGlyph"]
    post.mapping = {"highGlyph": "highGlyph"}

    upper_tables(font)

    assert post.formatType == 3.0
    assert post.extraNames == []
    assert post.mapping == {}
    post.compile(font)


@pytest.mark.parametrize(
    "num_glyphs, dropped",
    [(0xFFFF, False), (0x10000, True), (0x10001, True)],
)
def test_upper_tables_drops_post_glyph_names_at_glyph_count_boundary(
    num_glyphs, dropped
):
    # post 2.0 numberOfGlyphs is uint16, so a font with 0x10000 (65536) glyphs
    # cannot keep version 2.0 even though every glyph id (0..0xFFFF) still fits:
    # the count overflows. The drop must trigger at > 0xFFFF, not > 0x10000.
    font = TTFont()
    font.setGlyphOrder([".notdef"] + [f"glyph{i}" for i in range(1, num_glyphs)])
    assert len(font.getGlyphOrder()) == num_glyphs
    post = font["post"] = newTable("post")
    post.formatType = 2.0
    post.italicAngle = 0
    post.underlinePosition = 0
    post.underlineThickness = 0
    post.isFixedPitch = 0
    post.minMemType42 = 0
    post.maxMemType42 = 0
    post.minMemType1 = 0
    post.maxMemType1 = 0
    post.extraNames = []
    post.mapping = {}

    upper_tables(font)

    assert post.formatType == (3.0 if dropped else 2.0)


@pytest.mark.parametrize("tag", ["glyf", "GLYF"])
def test_accepts_either_table_spelling(tag):
    font = TTFont()
    font["glyf"] = newTable("glyf")

    upper_tables(font, tables={tag}, validate=False)

    assert "GLYF" in font
    assert "glyf" not in font


def test_validate_rejects_mixed_family_before_mutation():
    font = TTFont()
    font["glyf"] = newTable("glyf")
    font["loca"] = newTable("loca")

    with pytest.raises(ValueError, match="mixed beyond-64k table family"):
        upper_tables(font, tables={"glyf"})

    assert "glyf" in font
    assert "loca" in font
    assert "GLYF" not in font


def test_overwrite_replaces_existing_destination():
    font = TTFont()
    font["glyf"] = newTable("glyf")
    font["glyf"].marker = "source"
    font["GLYF"] = newTable("GLYF")
    font["GLYF"].marker = "destination"

    upper_tables(font, tables={"glyf"}, validate=False, overwrite=True)

    assert font["GLYF"].marker == "source"
    assert "glyf" not in font


def test_duplicate_destination_requires_overwrite():
    font = TTFont()
    font["glyf"] = newTable("glyf")
    font["GLYF"] = newTable("GLYF")

    with pytest.raises(ValueError, match="overwrite=True"):
        upper_tables(font, tables={"glyf"}, validate=False)


def test_missing_tables_are_ignored_by_default():
    upper_tables(TTFont(), tables={"glyf"})


def test_missing_tables_can_be_rejected():
    with pytest.raises(KeyError):
        upper_tables(TTFont(), tables={"glyf"}, ignore_missing=False)


def test_cli_help_documents_usage(capsys):
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])

    assert exc_info.value.code == 0
    help_text = capsys.readouterr().out
    assert "fonttools ttLib.beyond64k upper input.ttf -o upper.ttf" in help_text
    assert "fonttools ttLib.beyond64k lower upper.ttf -o lower.ttf" in help_text
    assert "--no-validate" in help_text
    assert "--overwrite" in help_text


def test_lower_rejects_large_glyph_count():
    font = TTFont()
    font["MAXP"] = newTable("MAXP")
    font["MAXP"].numGlyphs = 0x10000

    with pytest.raises(ValueError, match="does not fit"):
        lower_tables(font, tables={"maxp"}, validate=False)


def test_lower_rejects_cubic_glyph():
    font = TTFont()
    font.setGlyphOrder([".notdef"])
    font["GLYF"] = newTable("GLYF")
    glyph = Glyph()
    glyph.numberOfContours = 1
    glyph.flags = [flagCubic]
    font["GLYF"].glyphs = {".notdef": glyph}

    with pytest.raises(ValueError, match="cubic outlines"):
        lower_tables(font, tables={"glyf"}, validate=False)


@pytest.mark.parametrize("recalc_bboxes", [False, True])
def test_lower_allows_cubic_flag_on_oncurve_points(recalc_bboxes):
    font = TTFont(DATA_DIR / "I.ttf", recalcBBoxes=recalc_bboxes)
    upper_tables(font)
    glyph = font["GLYF"]["I"]
    for i, flag in enumerate(glyph.flags):
        if flag & flagOnCurve:
            glyph.flags[i] |= flagCubic
    stream = BytesIO()
    font.save(stream)
    font = TTFont(BytesIO(stream.getvalue()), recalcBBoxes=recalc_bboxes)
    expected = glyph_paths(font)
    assert any(flag & flagCubic for flag in font["GLYF"]["I"].flags)

    lower_tables(font)

    stream = BytesIO()
    font.save(stream)
    font = TTFont(BytesIO(stream.getvalue()))
    assert not any(flag & flagCubic for flag in font["glyf"]["I"].flags)
    assert glyph_paths(font) == expected


def test_lower_rejects_hinted_oncurve_cubic_flags():
    font = TTFont(DATA_DIR / "I.ttf")
    upper_tables(font)
    glyph = font["GLYF"]["I"]
    assert glyph.flags[0] & flagOnCurve and glyph.flags[1] & flagOnCurve
    glyph.flags[0] |= flagCubic
    glyph.flags[1] |= flagCubic
    glyph.program.fromAssembly(
        ["PUSHB[ ]", "2", "SLOOP[ ]", "PUSHB[ ]", "0", "1", "FLIPPT[ ]"]
    )

    with pytest.raises(ValueError, match="hinted CUBIC flags"):
        lower_tables(font)
    assert "GLYF" in font and "glyf" not in font


def test_lower_rejects_large_component_glyph_id():
    font = TTFont()
    font.setGlyphOrder([".notdef"] + [f"glyph{i}" for i in range(0x10000)])
    font["GLYF"] = newTable("GLYF")
    glyph = Glyph()
    glyph.numberOfContours = -1
    component = GlyphComponent()
    component.glyphName = "glyph65535"
    glyph.components = [component]
    font["GLYF"].glyphs = {".notdef": glyph}

    with pytest.raises(ValueError, match="does not fit"):
        lower_tables(font, tables={"glyf"}, validate=False)


def test_vorg_version_conversion():
    font = TTFont()
    font.setGlyphOrder([".notdef", "glyph"])
    font["VORG"] = newTable("VORG")
    font["VORG"].majorVersion = 1
    font["VORG"].minorVersion = 0
    font["VORG"].defaultVertOriginY = 880
    font["VORG"].VOriginRecords = {"glyph": 861}

    upper_tables(font, tables={"VORG"})
    assert (font["VORG"].majorVersion, font["VORG"].minorVersion) == (2, 0)

    lower_tables(font, tables={"VORG"})
    assert (font["VORG"].majorVersion, font["VORG"].minorVersion) == (1, 0)


def test_lower_rejects_large_vorg_glyph_id():
    font = TTFont()
    font["VORG"] = newTable("VORG")
    font["VORG"].majorVersion = 2
    font["VORG"].minorVersion = 0
    font["VORG"].defaultVertOriginY = 880
    font["VORG"].VOriginRecords = {"highGlyph": 861}
    font.getGlyphID = lambda glyph_name: 0x10000

    with pytest.raises(ValueError, match="does not fit"):
        lower_tables(font, tables={"VORG"})


def test_colr_paint_glyph_conversion():
    font = TTFont()
    font.setGlyphOrder([".notdef", "base", "outline"])
    font["COLR"] = buildCOLR(
        {
            "base": (
                otTables.PaintFormat.PaintGlyph,
                (otTables.PaintFormat.PaintSolid, 0),
                "outline",
            )
        },
        version=1,
        glyphMap=font.getReverseGlyphMap(),
    )
    paint = font["COLR"].table.BaseGlyphList.BaseGlyphPaintRecord[0].Paint

    upper_tables(font, tables={"COLR"})
    assert paint.Format == otTables.PaintFormat.PaintGlyph2

    lower_tables(font, tables={"COLR"})
    assert paint.Format == otTables.PaintFormat.PaintGlyph


def test_lower_rejects_large_colr_paint_glyph():
    font = TTFont()
    glyph_map = {"base": 1, "high": 0x10000}
    font["COLR"] = buildCOLR(
        {
            "base": (
                otTables.PaintFormat.PaintGlyph2,
                (otTables.PaintFormat.PaintSolid, 0),
                "high",
            )
        },
        version=1,
        glyphMap=glyph_map,
    )
    font.getGlyphID = glyph_map.__getitem__

    with pytest.raises(ValueError, match="does not fit"):
        lower_tables(font, tables={"COLR"})


@pytest.mark.parametrize("lazy", [False, True])
def test_layout_header_round_trip(lazy):
    font = TTFont()
    font.importXML(DATA_DIR / "TestTTF-Regular.ttx")
    addOpenTypeFeaturesFromString(
        font,
        """
        feature kern { pos period period -20; } kern;
        feature liga { sub period period by ellipsis; } liga;
        """,
    )

    upper_tables(font, tables={"GSUB", "GPOS"})

    for tag in ("GSUB", "GPOS"):
        table = font[tag].table
        assert table.Version == 0x00010002
        assert table.ScriptList is None
        assert table.FeatureList is None
        assert table.LookupList is None
        assert table.ScriptList2 is not None
        assert table.FeatureList2 is not None
        assert table.LookupList2 is not None
    assert_layout_formats(font, False)

    data = BytesIO()
    font.save(data)
    data.seek(0)
    font = TTFont(data, lazy=lazy)

    lower_tables(font, tables={"GSUB", "GPOS"})

    for tag in ("GSUB", "GPOS"):
        table = font[tag].table
        assert table.Version == 0x00010000
        assert table.ScriptList is not None
        assert table.FeatureList is not None
        assert table.LookupList is not None
        assert table.LookupList.LookupCount == 1
        assert table.LookupList.Lookup[0] is not None
        assert table.ScriptList2 is None
        assert table.FeatureList2 is None
        assert table.LookupList2 is None
    assert_layout_formats(font, False)

    data = BytesIO()
    font.save(data)
    data.seek(0)
    TTFont(data)
