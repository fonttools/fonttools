from fontTools.misc import etree
from fontTools.misc.textTools import tobytes
from fontTools.pens.recordingPen import RecordingPen
from fontTools.svgLib import SVGPath

import logging
import os
from tempfile import NamedTemporaryFile

import pytest

SVG_DATA = """\
<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 20010904//EN"
 "http://www.w3.org/TR/2001/REC-SVG-20010904/DTD/svg10.dtd">
<svg version="1.0" xmlns="http://www.w3.org/2000/svg"
 width="1000.0" height="1000.0">
<path d="M 100 100 L 300 100 L 200 300 z"/>
<path d="M100,200 C100,100 250,100 250,200 S400,300 400,200"/>
</svg>
""".encode("utf-8")

EXPECTED_PEN_COMMANDS = [
    ("moveTo", ((100.0, 100.0),)),
    ("lineTo", ((300.0, 100.0),)),
    ("lineTo", ((200.0, 300.0),)),
    ("lineTo", ((100.0, 100.0),)),
    ("closePath", ()),
    ("moveTo", ((100.0, 200.0),)),
    ("curveTo", ((100.0, 100.0), (250.0, 100.0), (250.0, 200.0))),
    ("curveTo", ((250.0, 300.0), (400.0, 300.0), (400.0, 200.0))),
    ("endPath", ()),
]


class SVGPathTest(object):
    def test_from_svg_file(self):
        pen = RecordingPen()
        with NamedTemporaryFile(delete=False) as tmp:
            tmp.write(tobytes(SVG_DATA))
        try:
            svg = SVGPath(tmp.name)
            svg.draw(pen)
        finally:
            os.remove(tmp.name)

        assert pen.value == EXPECTED_PEN_COMMANDS

    def test_fromstring(self):
        pen = RecordingPen()
        svg = SVGPath.fromstring(SVG_DATA)
        svg.draw(pen)

        assert pen.value == EXPECTED_PEN_COMMANDS

    def test_xml_comment_ignored(self):
        svg_with_comment = b"""\
<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">
  <!-- a comment -->
  <path d="M100 100"/>
</svg>"""
        pen = RecordingPen()
        svg = SVGPath.fromstring(svg_with_comment)
        svg.draw(pen)

        assert pen.value == [
            ("moveTo", ((100.0, 100.0),)),
            ("endPath", ()),
        ]

    @pytest.mark.parametrize(
        "tag", ["defs", "symbol", "clipPath", "mask", "marker", "pattern"]
    )
    def test_definition_paths_not_drawn(self, tag):
        svg = SVGPath.fromstring(
            f"""<svg xmlns="http://www.w3.org/2000/svg">
              <path d="M1 2 L3 4"/>
              <{tag} id="unused">
                <path d="M100 100 L120 100 L120 120 Z"/>
              </{tag}>
              <g><path d="M5 6 L7 8" transform="matrix(1 0 0 1 10 20)"/></g>
            </svg>"""
        )
        pen = RecordingPen()
        svg.draw(pen)

        assert pen.value == [
            ("moveTo", ((1.0, 2.0),)),
            ("lineTo", ((3.0, 4.0),)),
            ("endPath", ()),
            ("moveTo", ((15.0, 26.0),)),
            ("lineTo", ((17.0, 28.0),)),
            ("endPath", ()),
        ]

    def test_use_warns_once_per_draw(self, caplog):
        svg = SVGPath.fromstring(
            b"""<svg xmlns="http://www.w3.org/2000/svg"
                     xmlns:xlink="http://www.w3.org/1999/xlink">
              <defs><path id="g" d="M0 0L10 0L10 10Z"/></defs>
              <use xlink:href="#g"/>
              <g><use href="#g"/></g>
            </svg>"""
        )
        pen = RecordingPen()
        svg.draw(pen)

        assert pen.value == []
        assert len(caplog.records) == 1
        assert caplog.records[0].levelno == logging.WARNING
        assert "<use> is not supported" in caplog.messages[0]

    def test_use_in_defs_does_not_warn(self, caplog):
        svg = SVGPath.fromstring(
            b"""<svg xmlns="http://www.w3.org/2000/svg">
              <defs><use href="#g"/></defs>
              <path id="g" d="M1 2 L3 4"/>
            </svg>"""
        )
        pen = RecordingPen()
        svg.draw(pen)

        assert not caplog.records
        assert pen.value == [
            ("moveTo", ((1.0, 2.0),)),
            ("lineTo", ((3.0, 4.0),)),
            ("endPath", ()),
        ]

    def test_transform(self):
        pen = RecordingPen()
        svg = SVGPath.fromstring(SVG_DATA, transform=(1.0, 0, 0, -1.0, 0, 1000))
        svg.draw(pen)

        assert pen.value == [
            ("moveTo", ((100.0, 900.0),)),
            ("lineTo", ((300.0, 900.0),)),
            ("lineTo", ((200.0, 700.0),)),
            ("lineTo", ((100.0, 900.0),)),
            ("closePath", ()),
            ("moveTo", ((100.0, 800.0),)),
            ("curveTo", ((100.0, 900.0), (250.0, 900.0), (250.0, 800.0))),
            ("curveTo", ((250.0, 700.0), (400.0, 700.0), (400.0, 800.0))),
            ("endPath", ()),
        ]


def test_no_external_entity_expansion(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("s3cr3t")
    svg = tmp_path / "test.svg"
    svg.write_text(
        '<?xml version="1.0"?>'
        '<!DOCTYPE svg [<!ENTITY xxe SYSTEM "%s">]>'
        '<svg xmlns="http://www.w3.org/2000/svg"><desc>&xxe;</desc>'
        '<path d="M 0 0 L 1 1 z"/></svg>' % secret.as_uri()
    )

    for load in (lambda: SVGPath(svg), lambda: SVGPath.fromstring(svg.read_bytes())):
        try:
            root = load().root
        except etree.ParseError:
            # the undefined entity is rejected outright
            continue
        assert all("s3cr3t" not in (el.text or "") for el in root.iter())
