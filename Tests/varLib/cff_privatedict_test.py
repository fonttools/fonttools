import pytest

from fontTools.varLib.cff import merge_PrivateDicts
from fontTools.varLib.models import VariationModel


class _PrivateDict:
    # Mirrors PrivateDict: a missing key reads back as its CFF default,
    # and keys with no default raise AttributeError.
    defaults = {"BlueScale": 0.039625, "BlueShift": 7, "BlueFuzz": 1}

    def __init__(self, rawDict):
        self.rawDict = rawDict

    def __getattr__(self, name):
        if name in self.rawDict:
            return self.rawDict[name]
        if name in self.defaults:
            return self.defaults[name]
        raise AttributeError(name)


class _FontDict:
    def __init__(self, rawDict):
        self.Private = _PrivateDict(rawDict)


class _TopDict:
    def __init__(self, rawDict):
        self.FDArray = [_FontDict(rawDict)]


def _merge(default, region):
    model = VariationModel([{}, {"wght": 1.0}], axisOrder=["wght"])
    merge_PrivateDicts([default, region], {0: (model, None)}, model, {0: {0: 0}})
    return default.FDArray[0].Private.rawDict


def test_merge_PrivateDicts_missing_scalar_key():
    # #1874: a scalar key missing from another master must not raise
    # KeyError. BlueScale has a CFF default, so a master omitting it
    # blends as if it had set 0.039625 explicitly.
    private = _merge(
        _TopDict({"BlueScale": 0.05, "BlueValues": [-10, 0, 500, 510]}),
        _TopDict({"BlueValues": [-12, 0, 505, 515]}),
    )
    assert private["BlueScale"] == pytest.approx([0.05, -0.010375])
    assert private["BlueValues"] != [-10, 0, 500, 510]  # still blended

    explicit = _merge(
        _TopDict({"BlueScale": 0.05}),
        _TopDict({"BlueScale": 0.039625}),
    )
    assert private["BlueScale"] == explicit["BlueScale"]


def test_merge_PrivateDicts_missing_scalar_key_no_default():
    # StdHW has no default, so a master omitting it is still skipped
    # with a warning and the default font keeps its value.
    private = _merge(_TopDict({"StdHW": 50}), _TopDict({}))
    assert private["StdHW"] == 50


def test_merge_PrivateDicts_scalar_key_only_in_other_master():
    # Only the other master sets BlueScale: the default font fills in
    # its default value, so the key blends instead of being dropped.
    private = _merge(_TopDict({}), _TopDict({"BlueScale": 0.05}))
    assert private["BlueScale"] == pytest.approx([0.039625, 0.010375])
