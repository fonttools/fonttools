"""Change the units-per-EM of a font.

AAT and Graphite tables are not supported. CFF/CFF2 fonts
are de-subroutinized. TrueType hinting is removed, as hinting programs
cannot be rescaled."""

from fontTools.ttLib.ttVisitor import TTVisitor
import fontTools.ttLib as ttLib
import fontTools.ttLib.tables.otBase as otBase
import fontTools.ttLib.tables.otTables as otTables
from fontTools.cffLib import VarStoreData
import fontTools.cffLib.specializer as cffSpecializer
from fontTools.varLib import builder  # for VarData.calculateNumShorts
from fontTools.varLib import removeTTHinting
from fontTools.varLib.instancer import cff as instancerCff
from fontTools.misc.fixedTools import otRound
from fontTools.varLib.multiVarStore import OnlineMultiVarStoreBuilder
from fontTools.misc.vector import Vector
from fontTools.misc.iterTools import batched

__all__ = ["scale_upem", "ScalerVisitor"]


class ScalerVisitor(TTVisitor):
    def __init__(self, scaleFactor):
        self.scaleFactor = scaleFactor

    def scale(self, v):
        return otRound(v * self.scaleFactor)


@ScalerVisitor.register_attrs(
    (
        (ttLib.getTableClass("head"), ("unitsPerEm", "xMin", "yMin", "xMax", "yMax")),
        (ttLib.getTableClass("post"), ("underlinePosition", "underlineThickness")),
        (ttLib.getTableClass("VORG"), ("defaultVertOriginY")),
        (
            (ttLib.getTableClass("hhea"), ttLib.getTableClass("HHEA")),
            (
                "ascent",
                "descent",
                "lineGap",
                "advanceWidthMax",
                "minLeftSideBearing",
                "minRightSideBearing",
                "xMaxExtent",
                "caretOffset",
            ),
        ),
        (
            (ttLib.getTableClass("vhea"), ttLib.getTableClass("VHEA")),
            (
                "ascent",
                "descent",
                "lineGap",
                "advanceHeightMax",
                "minTopSideBearing",
                "minBottomSideBearing",
                "yMaxExtent",
                "caretOffset",
            ),
        ),
        (
            ttLib.getTableClass("OS/2"),
            (
                "xAvgCharWidth",
                "ySubscriptXSize",
                "ySubscriptYSize",
                "ySubscriptXOffset",
                "ySubscriptYOffset",
                "ySuperscriptXSize",
                "ySuperscriptYSize",
                "ySuperscriptXOffset",
                "ySuperscriptYOffset",
                "yStrikeoutSize",
                "yStrikeoutPosition",
                "sTypoAscender",
                "sTypoDescender",
                "sTypoLineGap",
                "usWinAscent",
                "usWinDescent",
                "sxHeight",
                "sCapHeight",
            ),
        ),
        (
            otTables.ValueRecord,
            ("XAdvance", "YAdvance", "XPlacement", "YPlacement"),
        ),  # GPOS
        (otTables.Anchor, ("XCoordinate", "YCoordinate")),  # GPOS
        (otTables.CaretValue, ("Coordinate")),  # GDEF
        (otTables.BaseCoord, ("Coordinate")),  # BASE
        (otTables.MathValueRecord, ("Value")),  # MATH
        (
            otTables.MathConstants,
            ("DelimitedSubFormulaMinHeight", "DisplayOperatorMinHeight"),
        ),  # MATH
        (otTables.MathVariants, ("MinConnectorOverlap")),  # MATH
        (otTables.MathGlyphVariantRecord, ("AdvanceMeasurement")),  # MATH
        (
            otTables.GlyphPartRecord,
            ("StartConnectorLength", "EndConnectorLength", "FullAdvance"),
        ),  # MATH
        (otTables.ClipBox, ("xMin", "yMin", "xMax", "yMax")),  # COLR
    )
)
def visit(visitor, obj, attr, value):
    setattr(obj, attr, visitor.scale(value))


@ScalerVisitor.register_attr(
    (
        ttLib.getTableClass("hmtx"),
        ttLib.getTableClass("HMTX"),
        ttLib.getTableClass("vmtx"),
        ttLib.getTableClass("VMTX"),
    ),
    "metrics",
)
def visit(visitor, obj, attr, metrics):
    for g in metrics:
        advance, lsb = metrics[g]
        metrics[g] = visitor.scale(advance), visitor.scale(lsb)


@ScalerVisitor.register_attr(ttLib.getTableClass("VORG"), "VOriginRecords")
def visit(visitor, obj, attr, VOriginRecords):
    for g in VOriginRecords:
        VOriginRecords[g] = visitor.scale(VOriginRecords[g])


@ScalerVisitor.register_attr(
    (ttLib.getTableClass("glyf"), ttLib.getTableClass("GLYF")), "glyphs"
)
def visit(visitor, obj, attr, glyphs):
    for g in glyphs.values():
        for attr in ("xMin", "xMax", "yMin", "yMax"):
            v = getattr(g, attr, None)
            if v is not None:
                setattr(g, attr, visitor.scale(v))

        if g.isComposite():
            for component in g.components:
                component.x = visitor.scale(component.x)
                component.y = visitor.scale(component.y)
            continue

        if hasattr(g, "coordinates"):
            coordinates = g.coordinates
            for i, (x, y) in enumerate(coordinates):
                coordinates[i] = visitor.scale(x), visitor.scale(y)


@ScalerVisitor.register_attr(
    (ttLib.getTableClass("gvar"), ttLib.getTableClass("GVAR")), "variations"
)
def visit(visitor, obj, attr, variations):
    glyfTable = visitor.font[obj.glyphTableTag]

    for glyphName, varlist in variations.items():
        glyph = glyfTable[glyphName]
        for var in varlist:
            coordinates = var.coordinates
            for i, xy in enumerate(coordinates):
                if xy is None:
                    continue
                coordinates[i] = visitor.scale(xy[0]), visitor.scale(xy[1])


@ScalerVisitor.register_attr(ttLib.getTableClass("VARC"), "table")
def visit(visitor, obj, attr, varc):
    fvar = visitor.font.get("fvar")
    axes = fvar.axes if fvar is not None else []
    fvarAxes = [a.axisTag for a in axes]

    store = varc.MultiVarStore
    storeBuilder = OnlineMultiVarStoreBuilder(fvarAxes)

    for g in varc.VarCompositeGlyphs.VarCompositeGlyph:
        for component in g.components:
            t = component.transform
            t.translateX = visitor.scale(t.translateX)
            t.translateY = visitor.scale(t.translateY)
            t.tCenterX = visitor.scale(t.tCenterX)
            t.tCenterY = visitor.scale(t.tCenterY)

            if component.axisValuesVarIndex != otTables.NO_VARIATION_INDEX:
                varIdx = component.axisValuesVarIndex
                # TODO Move this code duplicated below to MultiVarStore.__getitem__,
                # or a getDeltasAndSupports().
                if varIdx != otTables.NO_VARIATION_INDEX:
                    major = varIdx >> 16
                    minor = varIdx & 0xFFFF
                    varData = store.MultiVarData[major]
                    vec = varData.Item[minor]
                    storeBuilder.setSupports(store.get_supports(major, axes))
                    if vec:
                        m = len(vec) // varData.VarRegionCount
                        vec = list(batched(vec, m))
                        vec = [Vector(v) for v in vec]
                        component.axisValuesVarIndex = storeBuilder.storeDeltas(vec)
                    else:
                        component.axisValuesVarIndex = otTables.NO_VARIATION_INDEX

            if component.transformVarIndex != otTables.NO_VARIATION_INDEX:
                varIdx = component.transformVarIndex
                if varIdx != otTables.NO_VARIATION_INDEX:
                    major = varIdx >> 16
                    minor = varIdx & 0xFFFF
                    varData = store.MultiVarData[major]
                    vec = varData.Item[minor]
                    storeBuilder.setSupports(store.get_supports(major, axes))
                    if vec:
                        m = len(vec) // varData.VarRegionCount
                        flags = component.flags
                        vec = list(batched(vec, m))
                        newVec = []
                        for v in vec:
                            v = list(v)
                            i = 0
                            ## Scale translate & tCenter
                            if flags & otTables.VarComponentFlags.HAVE_TRANSLATE_X:
                                v[i] = visitor.scale(v[i])
                                i += 1
                            if flags & otTables.VarComponentFlags.HAVE_TRANSLATE_Y:
                                v[i] = visitor.scale(v[i])
                                i += 1
                            if flags & otTables.VarComponentFlags.HAVE_ROTATION:
                                i += 1
                            if flags & otTables.VarComponentFlags.HAVE_SCALE_X:
                                i += 1
                            if flags & otTables.VarComponentFlags.HAVE_SCALE_Y:
                                i += 1
                            if flags & otTables.VarComponentFlags.HAVE_SKEW_X:
                                i += 1
                            if flags & otTables.VarComponentFlags.HAVE_SKEW_Y:
                                i += 1
                            if flags & otTables.VarComponentFlags.HAVE_TCENTER_X:
                                v[i] = visitor.scale(v[i])
                                i += 1
                            if flags & otTables.VarComponentFlags.HAVE_TCENTER_Y:
                                v[i] = visitor.scale(v[i])
                                i += 1

                            newVec.append(Vector(v))
                        vec = newVec

                        component.transformVarIndex = storeBuilder.storeDeltas(vec)
                    else:
                        component.transformVarIndex = otTables.NO_VARIATION_INDEX

    if store is None:
        return

    # Condition deltas are dimensionless; preserve them without UPEM scaling.
    if varc.ConditionList is not None:
        varIdxes = set()
        for condition in varc.ConditionList.ConditionTable:
            condition.collect_varidxes(varIdxes)
        mapping = {otTables.NO_VARIATION_INDEX: otTables.NO_VARIATION_INDEX}
        for varIdx in sorted(varIdxes - {otTables.NO_VARIATION_INDEX}):
            major, minor = varIdx >> 16, varIdx & 0xFFFF
            varData = store.MultiVarData[major]
            vec = varData.Item[minor]
            storeBuilder.setSupports(store.get_supports(major, axes))
            mapping[varIdx] = storeBuilder.storeDeltas([Vector([v]) for v in vec])
        for condition in varc.ConditionList.ConditionTable:
            condition.remap_varidxes(mapping)

    varc.MultiVarStore = storeBuilder.finish()


@ScalerVisitor.register_attr(ttLib.getTableClass("kern"), "kernTables")
def visit(visitor, obj, attr, kernTables):
    for table in kernTables:
        kernTable = table.kernTable
        for k in kernTable.keys():
            kernTable[k] = visitor.scale(kernTable[k])


def _cff_scale(visitor, args):
    for i, arg in enumerate(args):
        if not isinstance(arg, list):
            if not isinstance(arg, bytes):
                args[i] = visitor.scale(arg)
        else:
            num_blends = arg[-1]
            _cff_scale(visitor, arg)
            arg[-1] = num_blends


@ScalerVisitor.register_attr(
    (ttLib.getTableClass("CFF "), ttLib.getTableClass("CFF2")), "cff"
)
def visit(visitor, obj, attr, cff):
    cff.desubroutinize()
    topDict = cff.topDictIndex[0]
    varStore = getattr(topDict, "VarStore", None)
    getNumRegions = varStore.getNumRegions if varStore is not None else None
    privates = set()
    for fontname in cff.keys():
        font = cff[fontname]
        cs = font.CharStrings
        for g in font.charset:
            c, _ = cs.getItemAndSelector(g)
            privates.add(c.private)

            vsIndex = getattr(c.private, "vsindex", 0)
            commands = cffSpecializer.generalizeCommands(
                cffSpecializer.programToCommands(
                    c.program, getNumRegions=getNumRegions, vsIndex=vsIndex
                ),
                vsIndex=vsIndex,
            )
            # Round positions rather than relative operands, so that rounding
            # errors do not accumulate along the outline.
            absolute = (
                instancerCff.convertToAbsoluteCoordinates(
                    commands, vsIndex, getNumRegions or (lambda vsIndex: 0)
                )
                is None
            )
            for op, args in commands:
                if op == "vsindex":
                    continue
                if op == "flex":
                    # The flex depth is in device pixels, not font units.
                    fd = args.pop()
                    _cff_scale(visitor, args)
                    args.append(fd)
                else:
                    _cff_scale(visitor, args)
            if absolute:
                instancerCff.convertToRelativeCoordinates(commands)
            c.program[:] = cffSpecializer.commandsToProgram(
                cffSpecializer.specializeCommands(
                    commands, generalizeFirst=False, preserveTopology=True
                )
            )

        # Annoying business of scaling numbers that do not matter whatsoever

        for attr in (
            "UnderlinePosition",
            "UnderlineThickness",
            "FontBBox",
            "StrokeWidth",
        ):
            value = getattr(topDict, attr, None)
            if value is None:
                continue
            if isinstance(value, list):
                _cff_scale(visitor, value)
            else:
                setattr(topDict, attr, visitor.scale(value))

        # Assign a new list: a Top DICT without an explicit FontMatrix returns the
        # shared class-level default, which must not be modified in place.
        topDict.FontMatrix = [v / visitor.scaleFactor for v in topDict.FontMatrix]

        for private in privates:
            for attr in (
                "BlueValues",
                "OtherBlues",
                "FamilyBlues",
                "FamilyOtherBlues",
                # "BlueScale",
                # "BlueShift",
                # "BlueFuzz",
                "StdHW",
                "StdVW",
                "StemSnapH",
                "StemSnapV",
                "defaultWidthX",
                "nominalWidthX",
            ):
                value = getattr(private, attr, None)
                if value is None:
                    continue
                if isinstance(value, list):
                    # A blended value is a list of default value and deltas, with
                    # no trailing blend count as charstring arguments have.
                    value[:] = [
                        (
                            [visitor.scale(x) for x in v]
                            if isinstance(v, list)
                            else visitor.scale(v)
                        )
                        for v in value
                    ]
                else:
                    setattr(private, attr, visitor.scale(value))


# ItemVariationStore


@ScalerVisitor.register(otTables.VarData)
def visit(visitor, varData):
    for item in varData.Item:
        for i, v in enumerate(item):
            item[i] = visitor.scale(v)
    varData.calculateNumShorts()


# COLRv1


def _setup_scale_paint(paint, scale):
    # PaintScaleUniform stores the scale as F2Dot14, up to 2 - 1/16384.
    if -2 <= scale <= 2 - 1 / (1 << 14):
        paint.Format = otTables.PaintFormat.PaintScaleUniform
        paint.scale = scale
        return

    transform = otTables.Affine2x3()
    transform.populateDefaults()
    transform.xy = transform.yx = transform.dx = transform.dy = 0
    transform.xx = transform.yy = scale

    paint.Format = otTables.PaintFormat.PaintTransform
    paint.Transform = transform


@ScalerVisitor.register(otTables.BaseGlyphPaintRecord)
def visit(visitor, record):
    oldPaint = record.Paint

    scale = otTables.Paint()
    _setup_scale_paint(scale, visitor.scaleFactor)
    scale.Paint = oldPaint

    record.Paint = scale

    return True


@ScalerVisitor.register(otTables.Paint)
def visit(visitor, paint):
    if paint.Format == otTables.PaintFormat.PaintColrGlyph:
        # The referenced color glyph is scaled by its own BaseGlyphPaintRecord,
        # so undo the outer scale here.
        newPaint = otTables.Paint()
        newPaint.Format = paint.Format
        newPaint.Glyph = paint.Glyph
        del paint.Glyph

        _setup_scale_paint(paint, 1 / visitor.scaleFactor)
        paint.Paint = newPaint

        return False

    if paint.Format not in {
        otTables.PaintFormat.PaintGlyph,
        otTables.PaintFormat.PaintGlyph2,
    }:
        return True

    newPaint = otTables.Paint()
    newPaint.Format = paint.Format
    newPaint.Paint = paint.Paint
    newPaint.Glyph = paint.Glyph
    del paint.Paint
    del paint.Glyph

    _setup_scale_paint(paint, 1 / visitor.scaleFactor)
    paint.Paint = newPaint

    visitor.visit(newPaint.Paint)

    # The fill is still in the old units, so it needs the scale that was just
    # undone for the glyph outline. Solid fills have no coordinates.
    if newPaint.Paint.Format not in {
        otTables.PaintFormat.PaintSolid,
        otTables.PaintFormat.PaintVarSolid,
    }:
        fill = otTables.Paint()
        _setup_scale_paint(fill, visitor.scaleFactor)
        fill.Paint = newPaint.Paint
        newPaint.Paint = fill

    return False


@ScalerVisitor.register_attr(otTables.COLR, "VarStore")
def visit(visitor, colr, attr, varStore):
    from fontTools.varLib.varStore import OnlineVarStoreBuilder

    # Paint deltas stay in the original units under the scale transform.
    # Only ClipBoxes need scaled deltas, and they can share rows with paints.
    if varStore is None or colr.ClipList is None:
        return False
    noVar = otTables.NO_VARIATION_INDEX
    clips = colr.ClipList.clips.values()
    if not any(getattr(clip, "VarIndexBase", noVar) != noVar for clip in clips):
        return False

    # Axis order is unchanged, so we can use axis indices as keys.
    regions = varStore.VarRegionList.Region
    axisCount = len(regions[0].VarRegionAxis) if regions else 0
    storeBuilder = OnlineVarStoreBuilder(range(axisCount))
    supports = [
        {
            i: (axis.StartCoord, axis.PeakCoord, axis.EndCoord)
            for i, axis in enumerate(region.VarRegionAxis)
        }
        for region in regions
    ]
    oldMap = colr.VarIndexMap.mapping if colr.VarIndexMap else None
    newMap = []
    bases = {}
    seen = set()
    lastMajor = None

    def storeDelta(index, scale):
        nonlocal lastMajor
        if oldMap:
            index = oldMap[min(index, len(oldMap) - 1)]
        major, minor = index >> 16, index & 0xFFFF
        if index == noVar or major >= len(varStore.VarData):
            return noVar
        data = varStore.VarData[major]
        if minor >= len(data.Item):
            return noVar
        if major != lastMajor:
            storeBuilder.setSupports(supports[i] for i in data.VarRegionIndex)
            lastMajor = major
        row = data.Item[minor]
        if scale:
            row = [visitor.scale(d) for d in row]
        return storeBuilder.storeDeltas(row)

    def remap(table):
        if id(table) in seen:
            return
        seen.add(id(table))
        base = getattr(table, "VarIndexBase", noVar)
        if base != noVar:
            scale = isinstance(table, otTables.ClipBox)
            count = len(table.getVariableAttrs())
            # Only the map entries need to be consecutive. The rows can
            # have different region supports or be shared with other tables.
            indices = tuple(storeDelta(base + i, scale) for i in range(count))
            if indices not in bases:
                bases[indices] = len(newMap)
                newMap.extend(indices)
            table.VarIndexBase = bases[indices]
        for entry in table.iterSubTables():
            remap(entry.value)

    for root in (colr.BaseGlyphList, colr.LayerList):
        if root is not None:
            root.ensureDecompiled(recurse=True)
            remap(root)
    for clip in clips:
        remap(clip)

    colr.VarStore = storeBuilder.finish()
    colr.VarIndexMap = builder.buildDeltaSetIndexMap(newMap)

    return False


_HINT_TABLES = ("cvar", "cvt ", "fpgm", "prep")


def _hasTTHinting(font):
    if any(tag in font for tag in _HINT_TABLES):
        return True
    for tag in ("maxp", "MAXP"):
        maxp = font.get(tag)
        if maxp is not None and getattr(maxp, "maxSizeOfInstructions", 0):
            return True
    for tag in ("glyf", "GLYF"):
        glyf = font.get(tag)
        if glyf is not None:
            return any(
                getattr(glyph, "program", None) and glyph.program.getBytecode()
                for glyph in glyf.glyphs.values()
            )
    return False


def scale_upem(font, new_upem):
    """Change the units-per-EM of font to the new value."""
    upem = font["head"].unitsPerEm
    if new_upem == upem:
        return
    visitor = ScalerVisitor(new_upem / upem)
    visitor.visit(font)
    # Hinting programs are written in font units and cannot be rescaled, so they
    # are dropped instead of being left to describe the old UPM (see issue #3891).
    if ("glyf" in font or "GLYF" in font) and _hasTTHinting(font):
        removeTTHinting(font)


def main(args=None):
    """Change the units-per-EM of fonts"""

    if args is None:
        import sys

        args = sys.argv[1:]

    from fontTools.ttLib import TTFont
    from fontTools.misc.cliTools import makeOutputFileName
    import argparse

    parser = argparse.ArgumentParser(
        "fonttools ttLib.scaleUpem", description="Change the units-per-EM of fonts"
    )
    parser.add_argument("font", metavar="font", help="Font file.")
    parser.add_argument(
        "new_upem", metavar="new-upem", help="New units-per-EM integer value."
    )
    parser.add_argument(
        "--output-file", metavar="path", default=None, help="Output file."
    )

    options = parser.parse_args(args)

    font = TTFont(options.font)
    new_upem = int(options.new_upem)
    output_file = (
        options.output_file
        if options.output_file is not None
        else makeOutputFileName(options.font, overWrite=True, suffix="-scaled")
    )

    scale_upem(font, new_upem)

    print("Writing %s" % output_file)
    font.save(output_file)


if __name__ == "__main__":
    import sys

    sys.exit(main())
