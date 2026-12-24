#!/usr/bin/env python3
"""Add a family suffix, set a subfamily name, or do both.

With --suffix alone, the suffix is inserted after the family name in name IDs
1, 3, 4, 6, 16 and 21, or appended if the family name isn't found.

Use --subfamily after instancing to name a style even if it isn't in STAT:
    rename-fonts.py --subfamily "Bold Italic" -o Family-BoldItalic.ttf instance.ttf
    rename-fonts.py -s " Custom" --subfamily SemiBold instance.ttf

This sets the style name and style-linking flags, not the outlines, weight
class or italic angle. For example, SemiBold appears as Regular in a separate
SemiBold family in older applications, and as SemiBold in the original family
in applications that support typographic names.
"""

import os
import argparse
import logging
import re
from fontTools.ttLib import TTFont
from fontTools.misc.cliTools import makeOutputFileName

logger = logging.getLogger()

WINDOWS_ENGLISH_IDS = 3, 1, 0x409
MAC_ROMAN_IDS = 1, 0, 0

FAMILY_RELATED_IDS = dict(
    LEGACY_FAMILY=1,
    TRUETYPE_UNIQUE_ID=3,
    FULL_NAME=4,
    POSTSCRIPT_NAME=6,
    PREFERRED_FAMILY=16,
    WWS_FAMILY=21,
)


def get_current_family_name(table):
    family_name_rec = None
    for plat_id, enc_id, lang_id in (WINDOWS_ENGLISH_IDS, MAC_ROMAN_IDS):
        for name_id in (
            FAMILY_RELATED_IDS["PREFERRED_FAMILY"],
            FAMILY_RELATED_IDS["LEGACY_FAMILY"],
        ):
            family_name_rec = table.getName(
                nameID=name_id,
                platformID=plat_id,
                platEncID=enc_id,
                langID=lang_id,
            )
            if family_name_rec is not None:
                break
        if family_name_rec is not None:
            break
    if not family_name_rec:
        raise ValueError("family name not found; can't add suffix")
    return family_name_rec.toUnicode()


def insert_suffix(string, family_name, suffix):
    # check whether family_name is a substring
    start = string.find(family_name)
    if start != -1:
        # insert suffix after the family_name substring
        end = start + len(family_name)
        new_string = string[:end] + suffix + string[end:]
    else:
        # it's not, we just append the suffix at the end
        new_string = string + suffix
    return new_string


def rename_record(name_record, family_name, suffix):
    string = name_record.toUnicode()
    new_string = insert_suffix(string, family_name, suffix)
    name_record.string = new_string
    return string, new_string


def rename_file(filename, family_name, suffix):
    filename, ext = os.path.splitext(filename)
    ps_name = family_name.replace(" ", "")
    if ps_name in filename:
        ps_suffix = suffix.replace(" ", "")
        return insert_suffix(filename, ps_name, ps_suffix) + ext
    else:
        return insert_suffix(filename, family_name, suffix) + ext


def add_family_suffix(font, suffix):
    table = font["name"]

    family_name = get_current_family_name(table)
    logger.info("  Current family name: '%s'", family_name)

    # postcript name can't contain spaces
    ps_family_name = family_name.replace(" ", "")
    ps_suffix = suffix.replace(" ", "")
    for rec in table.names:
        name_id = rec.nameID
        if name_id not in FAMILY_RELATED_IDS.values():
            continue
        if name_id == FAMILY_RELATED_IDS["POSTSCRIPT_NAME"]:
            old, new = rename_record(rec, ps_family_name, ps_suffix)
        elif name_id == FAMILY_RELATED_IDS["TRUETYPE_UNIQUE_ID"]:
            # The Truetype Unique ID rec may contain either the PostScript
            # Name or the Full Name string, so we try both
            if ps_family_name in rec.toUnicode():
                old, new = rename_record(rec, ps_family_name, ps_suffix)
            else:
                old, new = rename_record(rec, family_name, suffix)
        else:
            old, new = rename_record(rec, family_name, suffix)
        logger.info("    %r: '%s' -> '%s'", rec, old, new)

    return family_name


# Legacy subfamily -> (head.macStyle, OS/2.fsSelection)
STYLE_BITS = {
    "Regular": (0, 1 << 6),
    "Bold": (1, 1 << 5),
    "Italic": (2, 1),
    "Bold Italic": (3, (1 << 5) | 1),
}


def unique_id(font, platform, full_name, ps_name):
    table = font["name"]
    record = table.getName(3, *platform)
    if record:
        identifier = record.toUnicode()
        # Try the PostScript name first: the old full name may just be its prefix.
        for name_id, replacement in ((6, ps_name), (4, full_name)):
            old = table.getName(name_id, *platform)
            if old:
                text = old.toUnicode()
                if text and text in identifier:
                    return identifier.replace(text, replacement)

    vendor = font["OS/2"].achVendID.strip() if "OS/2" in font else ""
    return f"{font['head'].fontRevision:.3f};{vendor};{ps_name}"


def set_subfamily(font, subfamily, suffix=""):
    table = font["name"]
    family_name = get_current_family_name(table)
    logger.info("  Setting subfamily name: '%s'", subfamily)

    # Keep the upright and italic faces of e.g. SemiBold style-linked without
    # mistaking the "Bold" in SemiBold for a legacy Bold face.
    style = subfamily.title()
    if style in STYLE_BITS:
        subfamily = style
        extra = ""
    elif style.endswith(" Italic"):
        style = "Italic"
        extra = subfamily.rsplit(" ", 1)[0]
    else:
        style = "Regular"
        extra = subfamily

    # Use a single PostScript name even if the family name is localized.
    prefix = table.getDebugName(25) or family_name
    invalid_chars = r"[^\x21-\x7e]|[\[\](){}<>/%]"
    ps_family = re.sub(invalid_chars, "", prefix + suffix)
    ps_style = re.sub(invalid_chars, "", subfamily)
    ps_name = f"{ps_family}-{ps_style}"
    if not ps_family or not ps_style or len(ps_name) > 63:
        raise ValueError(f"Invalid PostScript name: {ps_name!r}")

    platforms = {
        (r.platformID, r.platEncID, r.langID)
        for r in table.names
        if r.nameID in (1, 16)
    }
    for platform in platforms:
        base = table.getName(16, *platform) or table.getName(1, *platform)
        family = base.toUnicode() + suffix
        full_name = f"{family} {subfamily}"
        identifier = unique_id(font, platform, full_name, ps_name)
        if extra:
            table.setName(family, 16, *platform)
            table.setName(subfamily, 17, *platform)
            family = f"{family} {extra}"
        table.setName(family, 1, *platform)
        table.setName(style, 2, *platform)
        table.setName(identifier, 3, *platform)
        table.setName(full_name, 4, *platform)
        table.setName(ps_name, 6, *platform)

    # Remove redundant typographic names only after reading every translation.
    if not extra:
        table.removeNames(16)
        table.removeNames(17)
    # The old compatible full name and WWS overrides no longer describe this style.
    for name_id in (18, 21, 22):
        table.removeNames(name_id)
    if "fvar" not in font:
        table.removeNames(25)

    mac_style, selection = STYLE_BITS[style]
    head = font["head"]
    head.macStyle = (head.macStyle & ~3) | mac_style
    if "OS/2" in font:
        os2 = font["OS/2"]
        os2.fsSelection = (os2.fsSelection & ~0b1100001) | selection

    if "CFF " in font:
        cff = font["CFF "].cff
        cff.fontNames[0] = ps_name
        cff[0].FamilyName = family_name + suffix
        cff[0].FullName = f"{family_name}{suffix} {subfamily}"
        if hasattr(cff[0], "Weight"):
            cff[0].Weight = extra or ("Bold" if mac_style & 1 else "Regular")

    return family_name


def main(args=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("-s", "--suffix", help="suffix to add to the family name")
    parser.add_argument("--subfamily", help="new typographic subfamily name")
    parser.add_argument("input_fonts", metavar="FONTFILE", nargs="+")
    output_group = parser.add_mutually_exclusive_group()
    output_group.add_argument("-i", "--inplace", action="store_true")
    output_group.add_argument("-d", "--output-dir")
    output_group.add_argument("-o", "--output-file")
    parser.add_argument(
        "-R", "--rename-files", action="store_true", help="add the suffix to file names"
    )
    parser.add_argument("-v", "--verbose", action="count", default=0)
    options = parser.parse_args(args)

    if not options.verbose:
        level = "WARNING"
    elif options.verbose == 1:
        level = "INFO"
    else:
        level = "DEBUG"
    logging.basicConfig(level=level, format="%(message)s")

    if options.subfamily is not None:
        options.subfamily = " ".join(options.subfamily.split())
        if not options.subfamily:
            parser.error("argument --subfamily can't be empty")
    if options.suffix is None:
        if not options.subfamily:
            parser.error("specify --suffix or --subfamily")
        if options.rename_files:
            parser.error("argument -R requires --suffix")
    if options.output_file and len(options.input_fonts) > 1:
        parser.error("argument -o/--output-file can't be used with multiple inputs")
    if options.rename_files and (options.inplace or options.output_file):
        parser.error("argument -R not allowed with arguments -i or -o")

    for input_name in options.input_fonts:
        logger.info("Renaming font: '%s'", input_name)

        font = TTFont(input_name)
        if options.subfamily:
            family_name = set_subfamily(font, options.subfamily, options.suffix or "")
        else:
            family_name = add_family_suffix(font, options.suffix)

        if options.inplace:
            output_name = input_name
        elif options.output_file:
            output_name = options.output_file
        else:
            if options.rename_files:
                input_name = rename_file(input_name, family_name, options.suffix)
            output_name = makeOutputFileName(input_name, options.output_dir)

        font.save(output_name)
        logger.info("Saved font: '%s'", output_name)

        font.close()
        del font

    logger.info("Done!")


if __name__ == "__main__":
    main()
