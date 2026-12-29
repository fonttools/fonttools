from fontTools.misc.textTools import deHexStr
from fontTools.misc.lazyTools import LazyList
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables.otBase import OTTableReader, OTTableWriter
from io import BytesIO
import logging
import unittest

import pytest


@pytest.mark.parametrize("tag", ["GSUB", "GPOS"])
def test_compile_feature_variations_version(tag, caplog):
    caplog.set_level(logging.WARNING)
    font = TTFont()
    xml = f"""<ttFont><{tag}>
        <Version value="0x00010001"/>
        <ScriptList/><FeatureList/><LookupList/>
        <FeatureVariations><Version value="0x00010000"/></FeatureVariations>
    </{tag}></ttFont>"""
    font.importXML(BytesIO(xml.encode()))
    font.getTableData(tag)
    assert not caplog.messages

    table = font[tag].table
    table.Version = 0x00010000
    data = font.getTableData(tag)
    assert caplog.record_tuples == [
        (
            "fontTools.ttLib.tables.otBase",
            logging.WARNING,
            f"Ignoring FeatureVariations in {tag} version 0x00010000 "
            "(requires version 1.1 or later)",
        )
    ]

    caplog.clear()
    table.FeatureVariations = None
    assert font.getTableData(tag) == data
    assert not caplog.messages


class BaseTableTest(unittest.TestCase):
    def test_ensureDecompiled_lazy_array(self):
        child = otTables.PairValueRecord()
        child.SecondGlyph = "a"
        parent = otTables.PairSet()
        calls = []

        def read_record(i):
            calls.append(i)
            return child

        parent.PairValueRecord = LazyList([read_record] * 10)
        parent.ensureDecompiled(recurse=False)
        self.assertIsInstance(parent.PairValueRecord, LazyList)
        self.assertEqual(calls, [])

        parent.ensureDecompiled(recurse=True)
        self.assertIsInstance(parent.PairValueRecord, list)
        self.assertEqual(calls, list(range(10)))
        self.assertEqual([r.SecondGlyph for r in parent.PairValueRecord], ["a"] * 10)


class OTTableReaderTest(unittest.TestCase):
    def test_readShort(self):
        reader = OTTableReader(deHexStr("CA FE"))
        self.assertEqual(reader.readShort(), -13570)
        self.assertEqual(reader.pos, 2)

    def test_readLong(self):
        reader = OTTableReader(deHexStr("CA FE BE EF"))
        self.assertEqual(reader.readLong(), -889274641)
        self.assertEqual(reader.pos, 4)

    def test_readUInt8(self):
        reader = OTTableReader(deHexStr("C3"))
        self.assertEqual(reader.readUInt8(), 0xC3)
        self.assertEqual(reader.pos, 1)

    def test_readUShort(self):
        reader = OTTableReader(deHexStr("CA FE"))
        self.assertEqual(reader.readUShort(), 0xCAFE)
        self.assertEqual(reader.pos, 2)

    def test_readUShortArray(self):
        reader = OTTableReader(deHexStr("DE AD BE EF CA FE"))
        self.assertEqual(list(reader.readUShortArray(3)), [0xDEAD, 0xBEEF, 0xCAFE])
        self.assertEqual(reader.pos, 6)

    def test_readInt24(self):
        # Positive
        reader = OTTableReader(deHexStr("3C 13 37"))
        self.assertEqual(reader.readInt24(), 3937079)
        self.assertEqual(reader.pos, 3)
        # Negative
        reader = OTTableReader(deHexStr("C3 13 37"))
        self.assertEqual(reader.readInt24(), -3992777)
        self.assertEqual(reader.pos, 3)

    def test_readUInt24(self):
        reader = OTTableReader(deHexStr("C3 13 37"))
        self.assertEqual(reader.readUInt24(), 0xC31337)
        self.assertEqual(reader.pos, 3)

    def test_readULong(self):
        reader = OTTableReader(deHexStr("CA FE BE EF"))
        self.assertEqual(reader.readULong(), 0xCAFEBEEF)
        self.assertEqual(reader.pos, 4)

    def test_readTag(self):
        reader = OTTableReader(deHexStr("46 6F 6F 64"))
        self.assertEqual(reader.readTag(), "Food")
        self.assertEqual(reader.pos, 4)

    def test_readData(self):
        reader = OTTableReader(deHexStr("48 65 6C 6C 6F"))
        self.assertEqual(reader.readData(5), b"Hello")
        self.assertEqual(reader.pos, 5)

    def test_getSubReader(self):
        reader = OTTableReader(deHexStr("CAFE F00D"))
        sub = reader.getSubReader(2)
        self.assertEqual(sub.readUShort(), 0xF00D)
        self.assertEqual(reader.readUShort(), 0xCAFE)


@pytest.mark.parametrize("tag", ["GDEF", "COLR", "GPOS"])
@pytest.mark.parametrize("size", [2, 3])
def test_offset_overflow_outside_lookup(tag, size):
    from fontTools.ttLib import newTable
    from fontTools.ttLib.tables.otBase import OTLOffsetOverflowError

    writer = OTTableWriter(tableTag=tag)
    child = writer.getSubWriter()
    writer.writeSubTable(child, offsetSize=size)
    writer.pos = 0
    child.pos = (1 << (8 * size)) - 1
    assert writer.getData() == b"\xff" * size
    child.pos += 1
    with pytest.raises(OTLOffsetOverflowError) as exc:
        writer.getData()
    assert exc.value.value.LookupListIndex is None
    if tag != "COLR":  # COLR uses the writer directly.
        assert not newTable(tag).tryResolveOverflow(TTFont(), exc.value, None)


class OTTableWriterTest(unittest.TestCase):
    def test_writeShort(self):
        writer = OTTableWriter()
        writer.writeShort(-12345)
        self.assertEqual(writer.getData(), deHexStr("CF C7"))

    def test_writeLong(self):
        writer = OTTableWriter()
        writer.writeLong(-12345678)
        self.assertEqual(writer.getData(), deHexStr("FF 43 9E B2"))

    def test_writeUInt8(self):
        writer = OTTableWriter()
        writer.writeUInt8(0xBE)
        self.assertEqual(writer.getData(), deHexStr("BE"))

    def test_writeUShort(self):
        writer = OTTableWriter()
        writer.writeUShort(0xBEEF)
        self.assertEqual(writer.getData(), deHexStr("BE EF"))

    def test_writeUInt24(self):
        writer = OTTableWriter()
        writer.writeUInt24(0xBEEF77)
        self.assertEqual(writer.getData(), deHexStr("BE EF 77"))

    def test_writeULong(self):
        writer = OTTableWriter()
        writer.writeULong(0xBEEFCAFE)
        self.assertEqual(writer.getData(), deHexStr("BE EF CA FE"))


if __name__ == "__main__":
    import sys

    sys.exit(unittest.main())
