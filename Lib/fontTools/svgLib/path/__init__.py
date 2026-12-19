import logging

from fontTools.pens.transformPen import TransformPen
from fontTools.misc import etree
from fontTools.misc.textTools import tostr
from .parser import parse_path
from .shapes import PathBuilder, _strip_xml_ns

log = logging.getLogger(__name__)

__all__ = [tostr(s) for s in ("SVGPath", "parse_path")]


# Shapes inside these containers only contribute geometry when referenced.
# https://www.w3.org/TR/SVG2/render.html#Rendered-vs-NonRendered
_DEFINITION_TAGS = {"defs", "symbol", "clipPath", "mask", "marker", "pattern"}


class SVGPath(object):
    """Parse SVG ``path`` elements from a file or string, and draw them
    onto a glyph object that supports the FontTools Pen protocol.
    Definition subtrees such as ``<defs>`` are skipped. This parser does
    not expand ``<use>`` references and warns once per draw if it encounters
    any outside these subtrees.

    For example, reading from an SVG file and drawing to a Defcon Glyph:

    .. code-block::

        import defcon
        glyph = defcon.Glyph()
        pen = glyph.getPen()
        svg = SVGPath("path/to/a.svg")
        svg.draw(pen)

    Or reading from a string containing SVG data, using the alternative
    'fromstring' (a class method):

    .. code-block::

        data = '<?xml version="1.0" ...'
        svg = SVGPath.fromstring(data)
        svg.draw(pen)

    Both constructors can optionally take a 'transform' matrix (6-float
    tuple, or a FontTools Transform object) to modify the draw output.
    """

    def __init__(self, filename=None, transform=None):
        if filename is None:
            self.root = etree.ElementTree()
        else:
            tree = etree.parse(filename, parser=etree.XMLParser())
            self.root = tree.getroot()
        self.transform = transform

    @classmethod
    def fromstring(cls, data, transform=None):
        self = cls(transform=transform)
        self.root = etree.fromstring(data, parser=etree.XMLParser())
        return self

    def draw(self, pen):
        if self.transform:
            pen = TransformPen(pen, self.transform)
        pb = PathBuilder()
        root = self.root if etree.iselement(self.root) else self.root.getroot()
        stack = [root] if root is not None else []
        warned_use = False
        while stack:
            el = stack.pop()
            if not isinstance(el.tag, str):
                continue
            tag = _strip_xml_ns(el.tag)
            if tag in _DEFINITION_TAGS:
                continue
            if tag == "use" and not warned_use:
                log.warning("<use> is not supported. Referenced shapes are not drawn.")
                warned_use = True
            pb.add_path_from_element(el)
            stack.extend(reversed(el))
        original_pen = pen
        for path, transform in zip(pb.paths, pb.transforms):
            if transform:
                pen = TransformPen(original_pen, transform)
            else:
                pen = original_pen
            parse_path(path, pen)
