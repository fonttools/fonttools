from fontTools.varLib.cff import merge_PrivateDicts
from fontTools.varLib.models import VariationModel


class _PrivateDict:
    def __init__(self, rawDict):
        self.rawDict = rawDict


class _FontDict:
    def __init__(self, rawDict):
        self.Private = _PrivateDict(rawDict)


class _TopDict:
    def __init__(self, rawDict):
        self.FDArray = [_FontDict(rawDict)]


def test_merge_PrivateDicts_missing_scalar_key():
    # #1874: a scalar blend key present in the default master but missing
    # from another master is skipped, like list values already are.
    model = VariationModel([{}, {"wght": 1.0}], axisOrder=["wght"])
    default = _TopDict({"BlueScale": 0.05, "BlueValues": [-10, 0, 500, 510]})
    region = _TopDict({"BlueValues": [-12, 0, 505, 515]})
    merge_PrivateDicts(
        [default, region], {0: (model, None)}, model, {0: {0: 0}}
    )
    private = default.FDArray[0].Private.rawDict
    assert private["BlueScale"] == 0.05
    assert private["BlueValues"] != [-10, 0, 500, 510]  # still blended
