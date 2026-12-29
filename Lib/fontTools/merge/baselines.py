"""Merge BASE records and derive per-script horizontal extents."""

from collections import Counter, defaultdict

from fontTools import ttLib, unicodedata
from fontTools.merge.base import add_method
from fontTools.merge.variations import _appendStore
from fontTools.ttLib.tables import otTables as ot


def _newAxis():
    axis = ot.Axis()
    axis.BaseTagList = None
    axis.BaseScriptList = ot.BaseScriptList()
    axis.BaseScriptList.BaseScriptRecord = []
    axis.BaseScriptList.BaseScriptCount = 0
    return axis


def _setScripts(axis, scripts):
    records = []
    for tag, script in sorted(scripts.items()):
        record = ot.BaseScriptRecord()
        record.BaseScriptTag = tag
        record.BaseScript = script
        records.append(record)
    axis.BaseScriptList.BaseScriptRecord = records
    axis.BaseScriptList.BaseScriptCount = len(records)


def _mergeAxis(axes):
    if not axes:
        return None
    axis = _newAxis()
    scripts = {}
    for source in axes:
        # Each BaseValues array is indexed by its axis's baseline tags.
        # Missing coordinates for a different set of tags cannot be inferred.
        if source.BaseTagList:
            if (
                axis.BaseTagList
                and axis.BaseTagList.BaselineTag != source.BaseTagList.BaselineTag
            ):
                raise ValueError("Cannot merge BASE axes with different baseline tags")
            axis.BaseTagList = source.BaseTagList
        for record in source.BaseScriptList.BaseScriptRecord:
            script = record.BaseScript
            first = scripts.setdefault(record.BaseScriptTag, script)
            if first is script:
                continue
            if first.BaseValues is None:
                first.BaseValues = script.BaseValues
            if first.DefaultMinMax is None:
                first.DefaultMinMax = script.DefaultMinMax
            languages = {r.BaseLangSysTag: r for r in first.BaseLangSysRecord}
            for lang in script.BaseLangSysRecord:
                languages.setdefault(lang.BaseLangSysTag, lang)
            first.BaseLangSysRecord = [languages[t] for t in sorted(languages)]
            first.BaseLangSysCount = len(languages)
    _setScripts(axis, scripts)
    return axis


@add_method(ttLib.getTableClass("BASE"))
def merge(self, m, tables):
    bases = [t.table for t in tables if t is not NotImplemented]
    result = self.table = ot.BASE()
    result.Version = max(b.Version for b in bases)
    # BASE has a variation store independent of GDEF.
    store = None
    for base in bases:
        if getattr(base, "VarStore", None) is None:
            continue
        if store is None:
            store = base.VarStore
        else:
            base.remap_device_varidxes(_appendStore(store, base.VarStore))
    if result.Version >= 0x00010001:
        result.VarStore = store
    result.HorizAxis = _mergeAxis([b.HorizAxis for b in bases if b.HorizAxis])
    result.VertAxis = _mergeAxis([b.VertAxis for b in bases if b.VertAxis])
    return self


def _coord(value):
    coord = ot.BaseCoord()
    coord.Format = 1
    coord.Coordinate = value
    return coord


def _minMax(font, addLineGapToDescent):
    os2 = font.get("OS/2")
    if os2 and os2.fsSelection & (1 << 7):  # USE_TYPO_METRICS
        ascent, descent, gap = os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap
    else:
        hhea = font.get("HHEA") or font.get("hhea")
        if not hhea:
            return None
        ascent, descent, gap = hhea.ascent, hhea.descent, hhea.lineGap
    if addLineGapToDescent:
        # MinMax has no separate line gap. Its minimum is a signed coordinate.
        descent -= gap
        if not -32768 <= descent <= 32767:
            raise ValueError(
                "Descender including line gap exceeds BASE coordinate range"
            )
    limits = ot.MinMax()
    limits.MinCoord = _coord(descent)
    limits.MaxCoord = _coord(ascent)
    limits.populateDefaults()
    return limits


def addScriptMetrics(
    font, sources, cmap, fontIndexForGlyph, *, addLineGapToDescent=False
):
    # Count only mappings retained in the merged cmap. Multiple Unicode
    # scripts can share a tag (kana), and one script can have several tags.
    coverage = defaultdict(Counter)
    for cp, glyph in cmap.items():
        for tag in unicodedata.ot_tags_from_script(unicodedata.script(chr(cp))):
            if tag != "DFLT":
                coverage[tag][fontIndexForGlyph[glyph]] += 1
    for i, source in enumerate(sources):
        # Mathematical symbols generally have Unicode Script=Common.
        if "MATH" in source:
            coverage["math"][i] = 1

    if not coverage:
        return
    if "BASE" not in font:
        font["BASE"] = ttLib.newTable("BASE")
        base = font["BASE"].table = ot.BASE()
        base.Version = 0x00010000
        base.HorizAxis = base.VertAxis = None
    base = font["BASE"].table
    if base.HorizAxis is None:
        base.HorizAxis = _newAxis()
    axis = base.HorizAxis
    scripts = {
        r.BaseScriptTag: r.BaseScript for r in axis.BaseScriptList.BaseScriptRecord
    }
    for tag, counts in coverage.items():
        script = scripts.get(tag)
        if script is not None and script.DefaultMinMax is not None:
            continue
        # Break coverage ties in input order, not code point order.
        primary = max(counts, key=lambda i: (counts[i], -i))
        limits = _minMax(sources[primary], addLineGapToDescent)
        if limits is None:
            continue
        if script is None:
            # An explicit script must not hide fallback baseline positions.
            script = ot.BaseScript()
            script.populateDefaults()
            if "DFLT" in scripts:
                script.BaseValues = scripts["DFLT"].BaseValues
            scripts[tag] = script
        script.DefaultMinMax = limits
    _setScripts(axis, scripts)
