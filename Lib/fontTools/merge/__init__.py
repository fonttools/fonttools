# Copyright 2013 Google, Inc. All Rights Reserved.
#
# Google Author(s): Behdad Esfahbod, Roozbeh Pournader

"""Merge multiple fonts into one.

usage: fonttools merge [font1 ... fontN] [--input-file=filelist.txt] [--output-file=merged.ttf] [--import-file=tables.ttx]
                                   [--drop-tables=tags] [--no-script-metrics] [--add-line-gap-to-descent]
                                   [--verbose] [--timing]

 font1 ... fontN              Files to merge.
 --input-file=<filename>      Read files to merge from a text file, each path new line. # Comment lines allowed.
 --output-file=<filename>     Specify output file name (default: merged.ttf).
 --import-file=<filename>     TTX file to import after merging. This can be used to set metadata.
 --drop-tables=<table tags>   Comma separated list of table tags to skip, case sensitive.
 --no-script-metrics          Skip generating per-script horizontal extents in BASE.
 --add-line-gap-to-descent    Include the source line gap in generated BASE descents.
 --verbose                    Output progress information.
 --timing                     Output progress timing.
 -h, --help                   Show this help message and exit.
"""

from fontTools import ttLib
import fontTools.merge.base
from fontTools.merge.baselines import addScriptMetrics
from fontTools.merge.cmap import (
    computeMegaGlyphOrder,
    computeMegaCmap,
    cmapPostMerge,
    renameCFFCharStrings,
    _flattenDmap,
)
from fontTools.merge.layout import layoutPreMerge, layoutPostMerge, shareMarkBaseAnchors
from fontTools.merge.options import Options
from fontTools.merge.variations import checkVariationAxes, mergeLayoutVarStore
from fontTools.ttLib.beyond64k import upper_tables, _compact_layout_tables
import fontTools.merge.tables
from fontTools.misc.loggingTools import Timer
from fontTools.misc.roundTools import otRound
from copy import deepcopy
from functools import reduce
from io import BytesIO
import sys
import logging

log = logging.getLogger("fontTools.merge")
timer = Timer(logger=logging.getLogger(__name__ + ".timer"), level=logging.INFO)


_UPPER_TABLES = {"GLYF", "GVAR", "HHEA", "HMTX", "LOCA", "MAXP", "VHEA", "VMTX"}
_COMPANION_TABLES = {
    "glyf",
    "gvar",
    "hhea",
    "hmtx",
    "loca",
    "maxp",
    "vhea",
    "vmtx",
}


def _fontHasUpperTables(font):
    return bool(_UPPER_TABLES.intersection(font.keys())) or any(
        tag in font and font[tag].table.Version >= version
        for tag, version in (
            ("GDEF", 0x00010004),
            ("GSUB", 0x00010002),
            ("GPOS", 0x00010002),
        )
    )


def _setMissingGlyphBounds(glyf):
    # A new composite needs bounds, but recalcBounds would also change its
    # components' stored bounds.
    for glyph in glyf.glyphs.values():
        if hasattr(glyph, "data") or hasattr(glyph, "xMin"):
            continue
        coords, _, _ = glyph.getCoordinates(glyf, round=otRound)
        glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax = coords.calcIntBounds()


class Merger(object):
    """Font merger.

    This class merges multiple fonts into a single OpenType font, taking into
    account complexities such as OpenType layout (``GSUB``/``GPOS``) tables and
    cross-font metrics.

    The first font sets the line spacing. Its ascender, descender and line gap
    are preserved in ``hhea`` (or ``HHEA``) and the ``OS/2`` typographic metrics.
    For clipping, ``usWinAscent`` and ``usWinDescent`` each take the maximum
    across all inputs. Taller scripts may need extra line spacing.

    If multiple glyphs map to the same Unicode value, and the glyphs are considered
    sufficiently different (that is, they differ in any of paths, widths, or
    height), then subsequent glyphs are renamed and a lookup in the ``locl``
    feature will be created to disambiguate them. For example, if the arguments
    are an Arabic font and a Latin font and both contain a set of parentheses,
    the Latin glyphs will be renamed to ``parenleft.1`` and ``parenright.1``,
    and a lookup will be inserted into the to ``locl`` feature (creating it if
    necessary) under the ``latn`` script to substitute ``parenleft`` with
    ``parenleft.1`` etc.

    Restrictions:

    - All fonts must have the same units per em.
    - When merging variable TrueType fonts, put a variable font first. Its
      axes, named instances and STAT are used for the output. Other inputs
      may be static. Variable inputs must match the axis order, ranges and avar
      mappings. FeatureVariations are unsupported. MVAR is dropped.
    - If duplicate glyph disambiguation takes place as described above then the
      fonts must have a ``GSUB`` table.

    Attributes:
            options: Merge options. Set ``Options(script_metrics=False)`` to skip
                generating per-script horizontal extents in the ``BASE`` table.
    """

    def __init__(self, options=None):
        if not options:
            options = Options()

        self.options = options

    def _openFonts(self, fontfiles):
        fonts = [ttLib.TTFont(fontfile) for fontfile in fontfiles]
        for font, fontfile in zip(fonts, fontfiles):
            font._merger__fontfile = fontfile
            font._merger__name = font["name"].getDebugName(4)
        return fonts

    def merge(self, fontfiles):
        """Merges fonts together.

        Args:
                fontfiles: A list of file names or :class:`fontTools.ttLib.TTFont`
                    objects to be merged. The two input types can be mixed.

        Returns:
                A :class:`fontTools.ttLib.TTFont` object. Call the ``save`` method on
                this to write it out to an OTF file.

        Font objects are serialized in memory, including any unsaved changes.
        No temporary font files are created, and the input objects are not closed.

        DMAP overrides are folded into the merged cmap table.
        """
        fontfiles = list(fontfiles)
        for index, font in enumerate(fontfiles):
            if isinstance(font, ttLib.TTFont):
                stream = BytesIO()
                # Copy the loaded tables without reopening the caller's input stream.
                font = deepcopy(font, {id(font.reader): font.reader})
                # Keep the original bounds for _preserveGlyphPositions.
                for tag in ("glyf", "GLYF"):
                    if font.isLoaded(tag):
                        _setMissingGlyphBounds(font[tag])
                        font.recalcBBoxes = False
                font.save(stream)
                fontfiles[index] = stream

        #
        # Settle on a mega glyph order.
        #
        fonts = self._openFonts(fontfiles)
        glyphOrders = [list(font.getGlyphOrder()) for font in fonts]
        computeMegaGlyphOrder(self, glyphOrders)
        # maxp.numGlyphs is uint16: needs upper tables above 0xFFFF, not 0x10000.
        self.beyond64k = len(self.glyphOrder) > 0xFFFF or any(
            _fontHasUpperTables(font) for font in fonts
        )

        # Take first input file sfntVersion
        sfntVersion = fonts[0].sfntVersion

        # Reload fonts and set new glyph names on them.
        fonts = self._openFonts(fontfiles)
        for font, glyphOrder in zip(fonts, glyphOrders):
            font.setGlyphOrder(glyphOrder)
            if "CFF " in font:
                renameCFFCharStrings(self, glyphOrder, font["CFF "])
            if self.beyond64k:
                upper_tables(font, tables=_COMPANION_TABLES)
            if "DMAP" in font and "DMAP" not in self.options.drop_tables:
                _flattenDmap(font)

        cmaps = [font["cmap"] for font in fonts]
        self.duplicateGlyphsPerFont = [{} for _ in fonts]
        fontIndexForGlyph = computeMegaCmap(self, cmaps)

        mega = ttLib.TTFont(sfntVersion=sfntVersion)
        mega.setGlyphOrder(self.glyphOrder)

        self._layoutVarStore = None
        for font in fonts:
            # Inputs are owned by the merger; normalize without restoring them.
            # The output is upgraded before serialization when needed.
            with _compact_layout_tables(font, restore=False):
                self._preMerge(font)

        self.fonts = fonts

        allTags = reduce(set.union, (list(font.keys()) for font in fonts), set())
        allTags.remove("GlyphOrder")
        if "fvar" in allTags and "fvar" not in self.options.drop_tables:
            checkVariationAxes(fonts, self.options.drop_tables)

        for tag in sorted(allTags):
            if tag in self.options.drop_tables:
                continue

            with timer("merge '%s'" % tag):
                tables = [font.get(tag, NotImplemented) for font in fonts]

                log.info("Merging '%s'.", tag)
                clazz = ttLib.getTableClass(tag)
                table = clazz(tag).merge(self, tables)
                # XXX Clean this up and use:  table = mergeObjects(tables)

                if table is not NotImplemented and table is not False:
                    mega[tag] = table
                    log.info("Merged '%s'.", tag)
                else:
                    log.info("Dropped '%s'.", tag)

        if self._layoutVarStore is not None:
            mega["GDEF"].table.VarStore = self._layoutVarStore
        if self.options.script_metrics and "BASE" not in self.options.drop_tables:
            addScriptMetrics(
                mega,
                fonts,
                self.cmap,
                fontIndexForGlyph,
                addLineGapToDescent=self.options.add_line_gap_to_descent,
            )
        del self._layoutVarStore

        shareMarkBaseAnchors(mega, self.duplicateGlyphsPerFont)

        del self.duplicateGlyphsPerFont
        del self.fonts

        self._postMerge(mega)
        if self.beyond64k:
            upper_tables(mega)

        return mega

    def mergeObjects(self, returnTable, logic, tables):
        # Right now we don't use self at all.  Will use in the future
        # for options and logging.

        allKeys = set.union(
            set(),
            *(vars(table).keys() for table in tables if table is not NotImplemented),
        )
        for key in allKeys:
            log.info(" %s", key)
            try:
                mergeLogic = logic[key]
            except KeyError:
                try:
                    mergeLogic = logic["*"]
                except KeyError:
                    raise Exception(
                        "Don't know how to merge key %s of class %s"
                        % (key, returnTable.__class__.__name__)
                    )
            if mergeLogic is NotImplemented:
                continue
            value = mergeLogic(getattr(table, key, NotImplemented) for table in tables)
            if value is not NotImplemented:
                setattr(returnTable, key, value)

        return returnTable

    def _preMerge(self, font):
        if "GDEF" not in self.options.drop_tables:
            self._layoutVarStore = mergeLayoutVarStore(font, self._layoutVarStore)
        layoutPreMerge(font)
        self._preserveGlyphPositions(font)

    def _preserveGlyphPositions(self, font):
        # Glyphs are positioned by their side bearings relative to the bounding box
        # in the glyph header. Bounding boxes are recalculated when the merged font
        # is saved, so if the original ones were not tight, adjust the side bearings
        # by the same amount. Otherwise the outlines would shift.
        glyf = font.get("GLYF") or font.get("glyf")
        if glyf is None:
            return
        hmtx = font.get("HMTX") or font.get("hmtx")
        vmtx = font.get("VMTX") or font.get("vmtx")
        # Recalculating a composite also recalculates its components, so collect all
        # the original bounds first.
        bounds = {
            glyphName: (glyf[glyphName].xMin, glyf[glyphName].yMax)
            for glyphName in font.getGlyphOrder()
            if glyf[glyphName].numberOfContours != 0
        }
        boundsDone = set()
        for glyphName, (xMin, yMax) in bounds.items():
            glyph = glyf[glyphName]
            glyph.recalcBounds(glyf, boundsDone=boundsDone)
            if hmtx is not None and glyph.xMin != xMin:
                advance, lsb = hmtx[glyphName]
                hmtx[glyphName] = (advance, lsb + glyph.xMin - xMin)
            if vmtx is not None and glyph.yMax != yMax:
                advance, tsb = vmtx[glyphName]
                vmtx[glyphName] = (advance, tsb + yMax - glyph.yMax)

    def _postMerge(self, font):
        layoutPostMerge(font)
        cmapPostMerge(font)
        self._dropPostGlyphNamesIfNeeded(font)

        if "OS/2" in font:
            # https://github.com/fonttools/fonttools/issues/2538
            # TODO: Add an option to disable this?
            font["OS/2"].recalcAvgCharWidth(font)

    def _dropPostGlyphNamesIfNeeded(self, font):
        if "post" not in font or len(font.getGlyphOrder()) <= 0xFFFF:
            return
        post = font["post"]
        if post.formatType == 2.0:
            post.formatType = 3.0
            post.extraNames = []
            post.mapping = {}


__all__ = ["Options", "Merger", "main"]


@timer("make one with everything (TOTAL TIME)")
def main(args=None):
    """Merge multiple fonts into one"""
    from fontTools import configLogger

    if args is None:
        args = sys.argv[1:]

    if "--help" in args or "-h" in args:
        print(__doc__)
        return 0

    options = Options()
    args = options.parse_opts(args)
    fontfiles = []
    if options.input_file:
        with open(options.input_file) as inputfile:
            fontfiles = [
                line.strip()
                for line in inputfile.readlines()
                if not line.lstrip().startswith("#")
            ]
    for g in args:
        fontfiles.append(g)

    if len(fontfiles) < 1:
        print(__doc__, file=sys.stderr)
        return 1

    configLogger(level=logging.INFO if options.verbose else logging.WARNING)
    if options.timing:
        timer.logger.setLevel(logging.DEBUG)
    else:
        timer.logger.disabled = True

    merger = Merger(options=options)
    font = merger.merge(fontfiles)

    if options.import_file:
        font.importXML(options.import_file)

    with timer("compile and save font"):
        font.save(options.output_file)


if __name__ == "__main__":
    sys.exit(main())
