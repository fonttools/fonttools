from fontTools.misc import sstruct


def test_pack_unpack_with_named_pad_byte_cold_cache():
    fmt = """
        >
        ashort: h
        apad: x
        bshort: h
    """
    # Use a fresh format string without calling calcsize/unpack first so
    # pack() populates the cache directly.
    data = sstruct.pack(fmt, {"ashort": 1, "bshort": 2})
    assert data == b"\x00\x01\x00\x00\x02"
    assert sstruct.unpack(fmt, data) == {"ashort": 1, "bshort": 2}


def test_getformat_keep_pad_byte_does_not_poison_cache():
    fmt = """
        >
        first: B
        pad_field: x
        second: B
    """
    fmt_str_with_pad, names_with_pad, _ = sstruct.getformat(fmt, keep_pad_byte=True)
    assert fmt_str_with_pad == ">BxB"
    assert "pad_field" in names_with_pad

    fmt_str_no_pad, names_no_pad, _ = sstruct.getformat(fmt, keep_pad_byte=False)
    assert fmt_str_no_pad == ">BxB"
    assert "pad_field" not in names_no_pad

    data = sstruct.pack(fmt, {"first": 7, "second": 9})
    assert data == b"\x07\x00\x09"
    assert sstruct.unpack(fmt, data) == {"first": 7, "second": 9}


def test_getformat_false_then_true_returns_pad_byte():
    fmt = """
        >
        val: H
        reserved: x
    """
    _, names_no_pad, _ = sstruct.getformat(fmt, keep_pad_byte=False)
    assert "reserved" not in names_no_pad

    _, names_with_pad, _ = sstruct.getformat(fmt, keep_pad_byte=True)
    assert names_with_pad["reserved"] == "x"
