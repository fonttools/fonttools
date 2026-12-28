import os
import sys

libdir = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), "Lib"
)
sys.path.insert(0, libdir)

from fontTools.cffLib import TopDict, PrivateDict, CharStrings, CFFFontSet
from fontTools.misc.testTools import parseXML, DataFilesHandler
from fontTools.ttLib import TTFont
import copy
import unittest
from io import BytesIO
import pytest


class CffLibTest(DataFilesHandler):
    def test_VARC_short_CharStrings_roundtrip(self):
        for format in (3, 4):
            for retainGids in (False, True):
                with self.subTest(format=format, retainGids=retainGids):
                    self._check_VARC_short_CharStrings_roundtrip(format, retainGids)

    def _check_VARC_short_CharStrings_roundtrip(self, format, retainGids):
        from fontTools.pens.boundsPen import BoundsPen
        from fontTools import subset

        font = TTFont(self.getpath("varc-short-cff2.otf"))
        top = font["CFF2"].cff.topDictIndex[0]
        top.FDSelect.format = format

        def check(font):
            order = font.getGlyphOrder()
            top = font["CFF2"].cff.topDictIndex[0]
            assert len(top.CharStrings) < len(order)
            assert top.charset == order[: len(top.CharStrings)]
            assert len(top.FDSelect) == len(order)
            glyphSet = font.getGlyphSet()
            assert list(glyphSet) == order
            composite = font["VARC"].table.Coverage.glyphs[0]
            assert composite in glyphSet
            pen = BoundsPen(glyphSet)
            glyphSet[composite].draw(pen)
            assert pen.bounds == (600, 0, 800, 200)
            assert glyphSet[composite].width == 500
            assert font["head"].xMax == 800
            assert font["head"].yMax == 200
            assert font["hhea"].xMaxExtent == 200
            assert font["vhea"].yMaxExtent == 200
            assert top.FDSelect.gidArray[-1] == 1

        for _ in range(2):
            check(font)
            data = BytesIO()
            font.save(data)
            font = TTFont(BytesIO(data.getvalue()))
        xml = BytesIO()
        font.saveXML(xml)
        xml.seek(0)
        font = TTFont()
        font.importXML(xml)
        data = BytesIO()
        font.save(data)
        font = TTFont(BytesIO(data.getvalue()))
        check(font)

        options = subset.Options()
        options.retain_gids = retainGids
        # Preserve both FDs: one is used only by the VARC-only glyph.
        options.hinting = True
        sub = subset.Subsetter(options=options)
        sub.populate(glyphs=["composite"])
        sub.subset(font)
        data = BytesIO()
        font.save(data)
        font = TTFont(BytesIO(data.getvalue()))
        check(font)

    def test_CFF2_count_mismatch_without_VARC(self):
        font = TTFont(self.getpath("varc-short-cff2.otf"))
        font["CFF2"].cff.topDictIndex[0].CharStrings
        del font["VARC"]
        with pytest.raises(ValueError, match="CharStrings count"):
            font.save(BytesIO())

    def test_CFF2_CharStrings_must_be_prefix(self):
        font = TTFont(self.getpath("varc-short-cff2.otf"))
        strings = font["CFF2"].cff.topDictIndex[0].CharStrings
        strings.charStrings["composite"] = strings.charStrings.pop("unused")
        with pytest.raises(ValueError, match="glyph-order prefix"):
            font.save(BytesIO())

    def test_FDSelect_VARC_sentinel_bounds(self):
        from fontTools.cffLib import FDSelect, packFDSelect3, packFDSelect4

        for pack in (packFDSelect3, packFDSelect4):
            for sentinel in (2, 3, 4, 5):
                data = BytesIO(pack([0] * sentinel))
                if sentinel in (3, 4):
                    select = FDSelect(data, 3, maxGlyphs=4)
                    assert len(select) == sentinel
                else:
                    with pytest.raises(ValueError, match="sentinel"):
                        FDSelect(data, 3, maxGlyphs=4)

    def test_topDict_recalcFontBBox(self):
        topDict = TopDict()
        topDict.CharStrings = CharStrings(None, None, None, PrivateDict(), None, None)
        topDict.CharStrings.fromXML(
            None,
            None,
            parseXML("""
            <CharString name=".notdef">
              endchar
            </CharString>
            <CharString name="foo"><!-- [100, -100, 300, 100] -->
              100 -100 rmoveto 200 hlineto 200 vlineto -200 hlineto endchar
            </CharString>
            <CharString name="bar"><!-- [0, 0, 200, 200] -->
              0 0 rmoveto 200 hlineto 200 vlineto -200 hlineto endchar
            </CharString>
            <CharString name="baz"><!-- [-55.1, -55.1, 55.1, 55.1] -->
              -55.1 -55.1 rmoveto 110.2 hlineto 110.2 vlineto -110.2 hlineto endchar
            </CharString>
        """),
        )

        topDict.recalcFontBBox()
        self.assertEqual(topDict.FontBBox, [-56, -100, 300, 200])

    def test_topDict_recalcFontBBox_empty(self):
        topDict = TopDict()
        topDict.CharStrings = CharStrings(None, None, None, PrivateDict(), None, None)
        topDict.CharStrings.fromXML(
            None,
            None,
            parseXML("""
            <CharString name=".notdef">
              endchar
            </CharString>
            <CharString name="space">
              123 endchar
            </CharString>
        """),
        )

        topDict.recalcFontBBox()
        self.assertEqual(topDict.FontBBox, [0, 0, 0, 0])

    def test_topDict_set_Encoding(self):
        ttx_path = self.getpath("TestOTF.ttx")
        font = TTFont(recalcBBoxes=False, recalcTimestamp=False)
        font.importXML(ttx_path)

        topDict = font["CFF "].cff[0]
        encoding = [".notdef"] * 256
        encoding[0x20] = "space"
        topDict.Encoding = encoding

        self.temp_dir()
        save_path = os.path.join(self.tempdir, "TestOTF.otf")
        font.save(save_path)

        font2 = TTFont(save_path)
        topDict2 = font2["CFF "].cff.topDictIndex[0]
        self.assertEqual(topDict2.Encoding[32], "space")

    def test_topDict_delattr(self):
        font = TTFont(
            self.getpath("LinLibertine_RBI.otf"),
            recalcBBoxes=False,
            recalcTimestamp=False,
        )
        topDict = font["CFF "].cff.topDictIndex[0]

        # not loaded from rawDict yet
        del topDict.Notice
        self.assertFalse(hasattr(topDict, "Notice"))

        # already loaded from rawDict
        self.assertEqual(topDict.FullName, "Linux Libertine O Bold Italic")
        del topDict.FullName
        self.assertFalse(hasattr(topDict, "FullName"))

        with self.assertRaises(AttributeError):
            del topDict.Notice

        private = topDict.Private
        del topDict.Private
        self.assertFalse(hasattr(topDict, "Private"))
        topDict.Private = private

        data = BytesIO()
        font.save(data)
        data.seek(0)
        topDict2 = TTFont(data)["CFF "].cff.topDictIndex[0]
        self.assertFalse(hasattr(topDict2, "Notice"))
        self.assertFalse(hasattr(topDict2, "FullName"))
        self.assertTrue(hasattr(topDict2, "FamilyName"))
        self.assertIsInstance(topDict2.Private, PrivateDict)

    def test_CFF_deepcopy(self):
        """Test that deepcopying a TTFont with a CFF table does not recurse
        infinitely."""
        ttx_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "varLib",
            "data",
            "master_ttx_interpolatable_otf",
            "TestFamily2-Master0.ttx",
        )
        font = TTFont(recalcBBoxes=False, recalcTimestamp=False)
        font.importXML(ttx_path)
        copy.deepcopy(font)

    def test_CFF2_VarStore_recompiled_after_mutation(self):
        """A VarStore changed after a save must be written out as changed."""
        ttx_path = self.getpath("TestSparseCFF2VF.ttx")
        font = TTFont(recalcBBoxes=False, recalcTimestamp=False)
        font.importXML(ttx_path)
        font.save(BytesIO())

        varStore = font["CFF2"].cff.topDictIndex[0].VarStore.otVarStore
        varStore.VarRegionList.Region[0].VarRegionAxis[0].PeakCoord = 0.5

        buf = BytesIO()
        font.save(buf)
        buf.seek(0)
        font2 = TTFont(buf)

        varStore2 = font2["CFF2"].cff.topDictIndex[0].VarStore.otVarStore
        self.assertEqual(
            varStore2.VarRegionList.Region[0].VarRegionAxis[0].PeakCoord, 0.5
        )

    def test_FDSelect_format_4(self):
        ttx_path = self.getpath("TestFDSelect4.ttx")
        font = TTFont(recalcBBoxes=False, recalcTimestamp=False)
        font.importXML(ttx_path)

        self.temp_dir()
        save_path = os.path.join(self.tempdir, "TestOTF.otf")
        font.save(save_path)

        font2 = TTFont(save_path)
        topDict2 = font2["CFF2"].cff.topDictIndex[0]
        self.assertEqual(topDict2.FDSelect.format, 4)
        self.assertEqual(topDict2.FDSelect.gidArray, [0, 0, 1])

    def test_unique_glyph_names(self):
        font_path = self.getpath("LinLibertine_RBI.otf")
        font = TTFont(font_path, recalcBBoxes=False, recalcTimestamp=False)

        glyphOrder = font.getGlyphOrder()
        self.assertEqual(len(glyphOrder), len(set(glyphOrder)))

        self.temp_dir()
        save_path = os.path.join(self.tempdir, "TestOTF.otf")
        font.save(save_path)

        font2 = TTFont(save_path)
        glyphOrder = font2.getGlyphOrder()
        self.assertEqual(len(glyphOrder), len(set(glyphOrder)))

    def test_reading_supplement_encoding(self):
        cff_path = self.getpath("TestSupplementEncoding.cff")
        topDict = None
        with open(cff_path, "rb") as fontfile:
            cff = CFFFontSet()
            cff.decompile(fontfile, None)
            topDict = cff[0]
            self.assertEqual(topDict.Encoding[9], "space")
            self.assertEqual(topDict.Encoding[32], "space")

    def test_non_ascii_font_name_round_trip(self):
        font = TTFont(self.getpath("LinLibertine_RBI.otf"))
        font["CFF "].cff.fontNames = ["Caf\u00e9Sans"]

        data = BytesIO()
        font.save(data)
        data.seek(0)

        self.assertEqual(TTFont(data)["CFF "].cff.fontNames, ["Caf\u00e9Sans"])

    def test_remove_hints_CFF_subroutine_return(self):
        # The return ending a CFF subroutine is not content, so a subroutine of
        # only hints is empty after dehinting and its call is dropped.
        from fontTools.misc.psCharStrings import T2CharString

        font = TTFont(recalcBBoxes=False, recalcTimestamp=False)
        font.importXML(self.getpath("TestOTF.ttx"))
        cff = font["CFF "].cff
        subrs = cff[0].Private.Subrs
        subrs.append(T2CharString(program=[10, 20, "hstem", "return"]))
        charstring = cff[0].CharStrings["period"]
        program = charstring.program
        # The width, then the call that supplies the stem operands.
        charstring.setProgram(program[:1] + [-106, "callsubr"] + program[1:])
        expected = _drawGlyphs(font)

        cff.remove_hints()

        assert charstring.program == program
        assert len(subrs) == 1
        assert _drawGlyphs(font) == expected

    def test_charset_range_starting_with_notdef_cid(self):
        # Some CID-keyed fonts list CID 0 (.notdef) as the first entry of
        # the first charset range, although .notdef is already at index 0.
        from fontTools.cffLib import parseCharset

        packNLeft = {1: lambda n: bytes([n]), 2: lambda n: n.to_bytes(2, "big")}
        for fmt, pack in packNLeft.items():
            with self.subTest(fmt=fmt):
                # range 0..3 with numGlyphs=4: skip CID 0, keep CIDs 1..3
                data = BytesIO(b"\x00\x00" + pack(3))
                charset = parseCharset(4, data, [], True, fmt)
                self.assertEqual(
                    charset, [".notdef", "cid00001", "cid00002", "cid00003"]
                )
                # range 1..3 with numGlyphs=4: unchanged behavior
                data = BytesIO(b"\x00\x01" + pack(2))
                charset = parseCharset(4, data, [], True, fmt)
                self.assertEqual(
                    charset, [".notdef", "cid00001", "cid00002", "cid00003"]
                )


class CFFToCFF2Test(DataFilesHandler):
    def test_conversion_without_glyph_names_in_post(self):
        # With a format 3 post table, the glyph names are only in the CFF
        # charset. A freshly loaded font has not read its glyph order yet.
        from fontTools.cffLib.CFFToCFF2 import convertCFFToCFF2
        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.t2CharStringPen import T2CharStringPen

        glyphOrder = [".notdef", "A", "A.alt"]
        fb = FontBuilder(1000, isTTF=False)
        fb.setupGlyphOrder(glyphOrder)
        fb.setupCharacterMap({0x41: "A"})
        charStrings = {}
        for i, glyphName in enumerate(glyphOrder):
            pen = T2CharStringPen(500, None)
            pen.moveTo((0, 0))
            pen.lineTo((100 + i * 10, 0))
            pen.lineTo((0, 100))
            pen.closePath()
            charStrings[glyphName] = pen.getCharString()
        fb.setupCFF("TestCFF", {}, charStrings, {})
        fb.setupHorizontalMetrics({glyphName: (500, 0) for glyphName in glyphOrder})
        fb.setupHorizontalHeader()
        fb.setupNameTable({"familyName": "TestCFF", "styleName": "Regular"})
        fb.setupOS2()
        fb.setupPost(keepGlyphNames=False)
        buf = BytesIO()
        fb.save(buf)
        data = buf.getvalue()
        expected = _drawGlyphs(TTFont(BytesIO(data)))
        font = TTFont(BytesIO(data))

        convertCFFToCFF2(font)
        buf = BytesIO()
        font.save(buf)
        buf.seek(0)
        font = TTFont(buf)

        # CFF2 has no glyph names: they come from the post table now.
        self.assertEqual(font.getGlyphOrder(), [".notdef", "A", "glyph00002"])
        self.assertEqual(_drawGlyphs(font), expected)

    def test_roundtrip_with_local_subrs(self):
        from fontTools.cffLib.CFFToCFF2 import convertCFFToCFF2
        from fontTools.cffLib.CFF2ToCFF import convertCFF2ToCFF
        from fontTools.pens.recordingPen import RecordingPen

        def drawGlyphs(font):
            glyphSet = font.getGlyphSet()
            result = []
            for glyphName in font.getGlyphOrder():
                pen = RecordingPen()
                glyphSet[glyphName].draw(pen)
                result.append((glyphSet[glyphName].width, pen.value))
            return result

        font = TTFont(self.getpath("CFFToCFF2-1.otf"))
        expected = drawGlyphs(font)
        convertCFFToCFF2(font)
        buf = BytesIO()
        font.save(buf)
        buf.seek(0)

        # Load the CFF2 font without touching the charstrings, so that the
        # local Subrs are still undecompiled when converting back to CFF.
        font = TTFont(buf, recalcBBoxes=False)
        convertCFF2ToCFF(font)
        buf = BytesIO()
        font.save(buf)
        buf.seek(0)

        font = TTFont(buf)
        self.assertEqual(drawGlyphs(font), expected)

    def test_conversion(self):
        font_path = self.getpath("CFFToCFF2-1.otf")
        font = TTFont(font_path)
        from fontTools.cffLib.CFFToCFF2 import convertCFFToCFF2

        convertCFFToCFF2(font)
        f = BytesIO()
        font.save(f)


def _makeCFF2Font(glyphOrder, fdSelect=None):
    from fontTools.fontBuilder import FontBuilder
    from fontTools.cffLib import FDSelect
    from fontTools.pens.t2CharStringPen import T2CharStringPen

    fb = FontBuilder(1000, isTTF=False)
    fb.setupGlyphOrder(glyphOrder)
    fb.setupCharacterMap({})
    charStrings = {}
    for i, glyphName in enumerate(glyphOrder):
        pen = T2CharStringPen(None, None, CFF2=True)
        pen.moveTo((0, 0))
        pen.lineTo((100 + i * 10, 0))
        pen.lineTo((0, 100))
        pen.closePath()
        charStrings[glyphName] = pen.getCharString()
    fdArrayList = None
    if fdSelect is not None:
        fdArrayList = [{} for _ in range(max(fdSelect) + 1)]
    fb.setupCFF2(charStrings, fdArrayList=fdArrayList)
    if fdSelect is not None:
        topDict = fb.font["CFF2"].cff[0]
        topDict.FDSelect = FDSelect()
        topDict.FDSelect.format = 0
        topDict.FDSelect.gidArray = fdSelect
    fb.setupHorizontalMetrics(
        {glyphName: (500 + i, 0) for i, glyphName in enumerate(glyphOrder)}
    )
    fb.setupHorizontalHeader()
    fb.setupNameTable({"familyName": "TestCFF2", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    buf = BytesIO()
    fb.font.save(buf)
    buf.seek(0)
    return TTFont(buf, recalcBBoxes=False)


def _drawGlyphs(font, location=None):
    from fontTools.pens.recordingPen import RecordingPen

    glyphSet = font.getGlyphSet(location=location)
    result = []
    for glyphName in font.getGlyphOrder():
        pen = RecordingPen()
        glyphSet[glyphName].draw(pen)
        result.append((glyphSet[glyphName].width, pen.value))
    return result


@pytest.mark.parametrize("local", [False, True])
def test_remove_unused_subroutines_sparse_indices(local):
    from fontTools.cffLib import SubrsIndex
    from fontTools.misc.psCharStrings import T2CharString

    font = _makeCFF2Font([".notdef"])
    cff = font["CFF2"].cff
    top = cff[0]
    private = top.FDArray[0].Private
    if local:
        private.Subrs = SubrsIndex()
    subrs = private.Subrs if local else cff.GlobalSubrs
    for i in range(9):
        subrs.append(
            T2CharString(
                program=[i + 1, 0, "rlineto"],
                private=private,
                globalSubrs=cff.GlobalSubrs,
            )
        )
    operator = "callsubr" if local else "callgsubr"
    charstring = top.CharStrings[".notdef"]
    # Visit old indices 8 then 1; retain them in their original order, 1 then 8.
    charstring.setProgram([0, 0, "rmoveto", -99, operator, -106, operator])
    expected = _drawGlyphs(font)

    cff.remove_unused_subroutines()

    assert [subr.program for subr in subrs] == [[2, 0, "rlineto"], [9, 0, "rlineto"]]
    assert charstring.program == [0, 0, "rmoveto", -106, operator, -107, operator]
    assert _drawGlyphs(font) == expected


@pytest.mark.parametrize(
    "subrs, head, tail",
    [
        # The subroutine is the path operator, its operands are in the caller.
        ([["hlineto"]], [10, 20, "hstem", 258, "hmoveto", 84, 585, 217, 71], []),
        # The subroutine ends with an operand of the caller's operator.
        ([[10, 20, "hstem", 258]], [], ["hmoveto", 84, 585, 217, 71, "hlineto"]),
        (
            [[5, 1, -1, 1, "blend", 30]],
            [10, 20, "hstemhm"],
            ["hintmask", b"\xc0", 258, "hmoveto", 84, "hlineto"],
        ),
        (
            [[5, 1, -1, 1, "blend"]],
            [10, 20, "hstemhm"],
            [30, 2, -1, 1, "blend", "hintmask", b"\xc0", 258, "hmoveto", 84, "hlineto"],
        ),
        (
            [[20, "hstem"]],
            [10, 3, -2, 1, "blend"],
            [258, "hmoveto", 84, "hlineto"],
        ),
        (
            [[5, 1, -1, 1, "blend"]],
            [10, 20, "hstemhm"],
            [30, "hintmask", b"\xc0", 258, "hmoveto", 84, 585, 217, 71, "hlineto"],
        ),
        (
            [[10, 3, -2, 1, "blend"], [20, "hstem"]],
            [],
            [-106, "callsubr", 258, "hmoveto", 84, 585, 217, 71, "hlineto"],
        ),
        ([["blend"]], [10, 20, "hstem", 258, "hmoveto", 84, 3, 7, 1], ["hlineto"]),
        (
            [[1, "vsindex"]],
            [10, 20, "hstemhm"],
            [
                5,
                30,
                "hintmask",
                b"\xc0",
                258,
                -30,
                1,
                "blend",
                "hmoveto",
                84,
                "hlineto",
            ],
        ),
        (
            [[10, 20, "hstem"]],
            [1, "vsindex"],
            [258, -30, 1, "blend", "hmoveto", 84, "hlineto"],
        ),
        (
            [[1, "vsindex", 10, 20, "hstem", 258]],
            [],
            [-30, 1, "blend", "hmoveto", 84, "hlineto"],
        ),
        (
            [[1, "vsindex", 5, 30]],
            [10, 20, "hstemhm"],
            ["hintmask", b"\xc0", 258, -30, 1, "blend", "hmoveto", 84, "hlineto"],
        ),
        (
            [[1, "vsindex"]],
            [10, 20, "hstem"],
            [258, -30, 1, "blend", "hmoveto", 84, "hlineto"],
        ),
    ],
    ids=[
        "operator",
        "operand",
        "blend-with-trailing-operand",
        "blend-in-caller-before-mask",
        "blend-in-caller-before-stem-call",
        "blend-before-mask",
        "blend-before-stem-call",
        "blend-after-move",
        "vsindex-before-mask",
        "vsindex-before-stem-call",
        "vsindex-in-trimmed-subroutine",
        "vsindex-with-trailing-operands",
        "vsindex-in-retained-call",
    ],
)
def test_remove_hints_cff2_subroutine_last_token(subrs, head, tail):
    from fontTools.cffLib import SubrsIndex
    from fontTools.cffLib.transforms import desubroutinizeCharString
    from fontTools.misc.psCharStrings import T2CharString

    font = TTFont()
    font.importXML(
        os.path.join(os.path.dirname(__file__), "data", "TestCFF2Widths.ttx")
    )
    top = font["CFF2"].cff[0]
    private = top.FDArray[0].Private
    private.Subrs = SubrsIndex()
    for subr in subrs:
        private.Subrs.append(T2CharString(program=subr))
    top.CharStrings["A"].setProgram(head + [-107, "callsubr"] + tail)

    def reload(font):
        buf = BytesIO()
        font.save(buf)
        buf.seek(0)
        return TTFont(buf)

    font = reload(font)
    expected = [_drawGlyphs(font, {"wght": w}) for w in (200, 900)]

    font["CFF2"].cff.remove_hints()

    result = reload(font)
    assert [_drawGlyphs(result, {"wght": w}) for w in (200, 900)] == expected

    # A duplicate vsindex can leave the outlines unchanged but is invalid CFF2.
    charstring = result["CFF2"].cff[0].CharStrings["A"]
    desubroutinizeCharString(charstring)
    assert charstring.program.count("vsindex") <= 1


def _convertAndReload(font):
    from fontTools.cffLib.CFF2ToCFF import convertCFF2ToCFF

    convertCFF2ToCFF(font)
    buf = BytesIO()
    font.save(buf)
    buf.seek(0)
    return TTFont(buf)


class CFF2ToCFFTest(DataFilesHandler):
    def test_single_fontdict_converts_to_name_keyed(self):
        glyphOrder = [".notdef", "A", "B"]
        font = _makeCFF2Font(glyphOrder)
        expected = _drawGlyphs(font)

        font = _convertAndReload(font)

        topDict = font["CFF "].cff[0]
        self.assertFalse(hasattr(topDict, "ROS"))
        self.assertFalse(hasattr(topDict, "FDArray"))
        self.assertFalse(hasattr(topDict, "FDSelect"))
        self.assertTrue(hasattr(topDict, "Private"))
        self.assertEqual(font.getGlyphOrder(), glyphOrder)
        self.assertEqual(_drawGlyphs(font), expected)

    def test_multiple_fontdicts_converts_to_cid_keyed(self):
        font = _makeCFF2Font([".notdef", "A", "B"], fdSelect=[0, 1, 1])
        expected = _drawGlyphs(font)

        font = _convertAndReload(font)

        topDict = font["CFF "].cff[0]
        self.assertEqual(topDict.ROS, ("Adobe", "Identity", 0))
        self.assertEqual(len(topDict.FDArray), 2)
        self.assertEqual(font.getGlyphOrder(), [".notdef", "cid00001", "cid00002"])
        self.assertEqual(_drawGlyphs(font), expected)

    def test_FDSelect_not_yet_loaded(self):
        # A freshly loaded font reads its FDSelect lazily, which needs the CFF2
        # glyph order that the conversion drops. Load the font as the
        # CFF2ToCFF command does.
        font = _makeCFF2Font([".notdef", "A", "B"], fdSelect=[0, 1, 1])
        expected = _drawGlyphs(font)
        buf = BytesIO()
        font.save(buf)
        buf.seek(0)
        font = TTFont(buf, recalcBBoxes=False)

        font = _convertAndReload(font)

        topDict = font["CFF "].cff[0]
        self.assertEqual(len(topDict.FDArray), 2)
        self.assertEqual(topDict.FDSelect.gidArray, [0, 1, 1])
        self.assertEqual(_drawGlyphs(font), expected)

    def _make_fdselect_font(self, fmt, fdIndex=1):
        font = TTFont(recalcBBoxes=False)
        font.importXML(self.getpath("TestFDSelect4.ttx"))
        topDict = font["CFF2"].cff[0]
        topDict.FDSelect.format = fmt
        # Keep both Private DICTs nonempty when compiled.
        for fd in topDict.FDArray:
            fd.Private.BlueValues = [-10, 0]
        if fdIndex > 1:
            for _ in range(255):
                topDict.FDArray.append(copy.deepcopy(topDict.FDArray[1]))
            topDict.CharStrings["a"].fdSelectIndex = fdIndex

        buf = BytesIO()
        font.save(buf)
        buf.seek(0)
        return TTFont(buf, recalcBBoxes=False)

    def test_FDSelect_formats(self):
        for fmt in (3, 4):
            with self.subTest(fmt=fmt):
                font = self._make_fdselect_font(fmt)
                source = font["CFF2"].cff[0].FDSelect
                self.assertEqual(source.format, fmt)
                self.assertEqual(source.gidArray, [0, 0, 1])

                result = _convertAndReload(font)["CFF "].cff[0].FDSelect
                self.assertEqual(result.gidArray, [0, 0, 1])
                if fmt == 3:
                    self.assertEqual(result.format, 3)
                else:
                    self.assertIn(result.format, (0, 3))

    def test_FDSelect_with_VARC_only_glyph(self):
        font = TTFont(self.getpath("varc-short-cff2.otf"), recalcBBoxes=False)
        font["CFF2"].cff[0].FDSelect.format = 4
        with self.assertRaisesRegex(ValueError, "CharString for every glyph"):
            _convertAndReload(font)
        self.assertEqual(font["CFF2"].cff.major, 2)

    def test_FDSelect_large_FDArray(self):
        font = self._make_fdselect_font(4, 255)
        topDict = _convertAndReload(font)["CFF "].cff[0]
        self.assertEqual(len(topDict.FDArray), 257)
        self.assertEqual(topDict.FDSelect.gidArray, [0, 0, 255])
        self.assertIn(topDict.FDSelect.format, (0, 3))

    def test_FDSelect_index_above_255(self):
        from fontTools.cffLib.CFF2ToCFF import convertCFF2ToCFF

        font = self._make_fdselect_font(4, 256)
        with self.assertRaisesRegex(ValueError, "FDSelect indices greater than 255"):
            convertCFF2ToCFF(font)

        cff = font["CFF2"].cff
        self.assertEqual(cff.major, 2)
        self.assertEqual(cff[0].FDSelect.format, 4)
        self.assertEqual(cff[0].FDSelect.gidArray, [0, 0, 256])


if __name__ == "__main__":
    sys.exit(unittest.main())
