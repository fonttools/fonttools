"""Merge variable TrueType fonts in a shared design space."""

from fontTools import ttLib
from fontTools.merge.base import add_method
from fontTools.ttLib.tables import otTables as ot
from fontTools.varLib import builder, hvar
from fontTools.varLib.varStore import NO_VARIATION_INDEX


def checkVariationAxes(fonts, dropTables):
    # The first font supplies the name table, including axis and instance names.
    if "fvar" not in fonts[0]:
        raise ValueError("Put a variable font first when merging variable fonts")
    axes = list(fonts[0]["fvar"].getAxes().items())
    avar = fonts[0].get("avar")
    for font in fonts:
        if "fvar" not in font:
            continue
        if "glyf" not in font and "GLYF" not in font:
            raise NotImplementedError("Only variable TrueType fonts are supported")
        if list(font["fvar"].getAxes().items()) != axes:
            raise ValueError("Cannot merge fonts with different fvar axes")
        if font.get("avar") != avar:
            raise ValueError("Cannot merge fonts with different avar mappings")
        for tag in ("GSUB", "GPOS"):
            if (
                tag in font
                and tag not in dropTables
                and getattr(font[tag].table, "FeatureVariations", None)
            ):
                raise NotImplementedError(f"Cannot merge {tag} FeatureVariations")


@add_method(
    ttLib.getTableClass("fvar"),
    ttLib.getTableClass("avar"),
    ttLib.getTableClass("STAT"),
    ttLib.getTableClass("cvar"),
)
def merge(self, m, tables):
    # The first font also supplies the CVT. Keep static merges unchanged.
    if "fvar" not in m.fonts[0] or "fvar" in m.options.drop_tables:
        return NotImplemented
    return tables[0]


@add_method(ttLib.getTableClass("gvar"))
def merge(self, m, tables):
    # GVAR inherits this method. Glyph names are already disambiguated.
    if "fvar" not in m.fonts[0] or "fvar" in m.options.drop_tables:
        return NotImplemented
    for table in tables:
        if table is not NotImplemented:
            self.variations.update(table.variations)
    self.axisCount = len(m.fonts[0]["fvar"].axes)
    return self


def _appendStore(out, store):
    """Append an owned store, shifting region indices and outer indices."""
    regions = out.VarRegionList
    regionOffset = len(regions.Region)
    if (
        regionOffset + len(store.VarRegionList.Region) > 0xFFFF
        or len(out.VarData) + len(store.VarData) > 0xFFFF
    ):
        raise ValueError("Merged variation store exceeds the 16-bit count limit")
    regions.Region.extend(store.VarRegionList.Region)
    regions.RegionCount = len(regions.Region)
    mapping = {}
    for outer, data in enumerate(store.VarData):
        data.VarRegionIndex = [regionOffset + i for i in data.VarRegionIndex]
        newOuter = len(out.VarData)
        for inner in range(len(data.Item)):
            mapping[(outer << 16) | inner] = (newOuter << 16) | inner
        out.VarData.append(data)
    out.VarDataCount = len(out.VarData)
    return mapping


def mergeLayoutVarStore(font, store):
    if "GDEF" not in font or getattr(font["GDEF"].table, "VarStore", None) is None:
        return store
    gdef = font["GDEF"].table
    if store is None:
        store = gdef.VarStore
    else:
        indices = _appendStore(store, gdef.VarStore)
        # Remap before layoutPreMerge replaces lookup indices with references,
        # which can form cycles. BASE has its own independent store.
        done = set()
        for tag in ("GDEF", "GPOS", "GSUB", "MATH", "JSTF"):
            if tag in font:
                font[tag].table.remap_device_varidxes(indices, done=done)
    gdef.VarStore = None
    return store


@add_method(ttLib.getTableClass("HVAR"), ttLib.getTableClass("VVAR"))
def merge(self, m, tables):
    if "fvar" not in m.fonts[0] or "fvar" in m.options.drop_tables:
        return NotImplemented
    if self.tableTag == "HVAR":
        advance, optional = "AdvWidthMap", ("LsbMap", "RsbMap")
        addMetrics = hvar.add_HVAR
    else:
        advance, optional = "AdvHeightMap", ("TsbMap", "BsbMap", "VOrgMap")
        addMetrics = hvar.add_VVAR

    result = self.table = getattr(ot, self.tableTag)()
    result.Version = 0x00010000
    axes = m.fonts[0]["fvar"].axes
    result.VarStore = builder.buildVarStore(builder.buildVarRegionList([], axes), [])
    maps = {advance: []}
    for attr in optional:
        if any(
            t is not NotImplemented and getattr(t.table, attr, None) for t in tables
        ):
            maps[attr] = []
        else:
            setattr(result, attr, None)

    for font, table in zip(m.fonts, tables):
        glyphs = font.getGlyphOrder()
        if table is NotImplemented and ("gvar" in font or "GVAR" in font):
            # An explicit advance map would hide this input's phantom deltas.
            addMetrics(font)
            table = font[self.tableTag]
        if table is NotImplemented:
            for values in maps.values():
                values.extend([NO_VARIATION_INDEX] * len(glyphs))
            continue

        indices = _appendStore(result.VarStore, table.table.VarStore)
        for attr, values in maps.items():
            mapping = getattr(table.table, attr, None)
            if mapping is not None:
                values.extend(
                    indices.get(mapping[g], NO_VARIATION_INDEX) for g in glyphs
                )
            elif attr == advance:
                # No advance map means outer index zero and inner index GID.
                count = min(len(glyphs), 0x10000)
                values.extend(
                    indices.get(gid, NO_VARIATION_INDEX) for gid in range(count)
                )
                values.extend([NO_VARIATION_INDEX] * (len(glyphs) - count))
            else:
                values.extend([NO_VARIATION_INDEX] * len(glyphs))

    for attr, values in maps.items():
        setattr(result, attr, builder.buildVarIdxMap(values, m.glyphOrder))
    return self
