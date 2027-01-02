import logging
import math
import shutil
from copy import deepcopy
from pathlib import Path

import pytest
from fontTools.designspaceLib import (
    DesignSpaceDocument,
    DiscreteAxisDescriptor,
    RangeAxisSubsetDescriptor,
    VariableFontDescriptor,
)
from fontTools.designspaceLib.split import (
    _conditionSetFrom,
    convert5to4,
    splitInterpolable,
    splitVariableFonts,
)
from fontTools.designspaceLib.types import ConditionSet, Range

from .fixtures import datadir

UPDATE_REFERENCE_OUT_FILES_INSTEAD_OF_TESTING = False


@pytest.mark.parametrize(
    "test_ds,expected_interpolable_spaces",
    [
        (
            "test_v5_aktiv.designspace",
            [
                (
                    {},
                    {
                        "AktivGroteskVF_Italics_Wght",
                        "AktivGroteskVF_Italics_WghtWdth",
                        "AktivGroteskVF_Wght",
                        "AktivGroteskVF_WghtWdth",
                        "AktivGroteskVF_WghtWdthItal",
                    },
                )
            ],
        ),
        (
            "test_v5_sourceserif.designspace",
            [
                (
                    {"italic": 0},
                    {"SourceSerif4Variable-Roman"},
                ),
                (
                    {"italic": 1},
                    {"SourceSerif4Variable-Italic"},
                ),
            ],
        ),
        (
            "test_v5_MutatorSans_and_Serif.designspace",
            [
                (
                    {"serif": 0},
                    {
                        "MutatorSansVariable_Weight_Width",
                        "MutatorSansVariable_Weight",
                        "MutatorSansVariable_Width",
                    },
                ),
                (
                    {"serif": 1},
                    {
                        "MutatorSerifVariable_Width",
                    },
                ),
            ],
        ),
    ],
)
def test_split(datadir, tmpdir, test_ds, expected_interpolable_spaces):
    data_in = datadir / test_ds
    temp_in = Path(tmpdir) / test_ds
    shutil.copy(data_in, temp_in)
    doc = DesignSpaceDocument.fromfile(temp_in)

    for i, (location, sub_doc) in enumerate(splitInterpolable(doc)):
        expected_location, expected_vf_names = expected_interpolable_spaces[i]
        assert location == expected_location
        vfs = list(splitVariableFonts(sub_doc))
        assert expected_vf_names == set(vf[0] for vf in vfs)

        loc_str = "_".join(
            f"{name}_{value}" for name, value in sorted(location.items())
        )
        data_out = datadir / "split_output" / f"{temp_in.stem}_{loc_str}.designspace"
        temp_out = Path(tmpdir) / "out" / f"{temp_in.stem}_{loc_str}.designspace"
        temp_out.parent.mkdir(exist_ok=True)
        sub_doc.write(temp_out)

        if UPDATE_REFERENCE_OUT_FILES_INSTEAD_OF_TESTING:
            data_out.write_text(temp_out.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            assert data_out.read_text(encoding="utf-8") == temp_out.read_text(
                encoding="utf-8"
            )

        for vf_name, vf_doc in vfs:
            data_out = (datadir / "split_output" / vf_name).with_suffix(".designspace")
            temp_out = (Path(tmpdir) / "out" / vf_name).with_suffix(".designspace")
            temp_out.parent.mkdir(exist_ok=True)
            vf_doc.write(temp_out)

            if UPDATE_REFERENCE_OUT_FILES_INSTEAD_OF_TESTING:
                data_out.write_text(
                    temp_out.read_text(encoding="utf-8"), encoding="utf-8"
                )
            else:
                assert data_out.read_text(encoding="utf-8") == temp_out.read_text(
                    encoding="utf-8"
                )


@pytest.mark.parametrize(
    "test_ds,expected_vfs",
    [
        (
            "test_v5_aktiv.designspace",
            {
                "AktivGroteskVF_Italics_Wght",
                "AktivGroteskVF_Italics_WghtWdth",
                "AktivGroteskVF_Wght",
                "AktivGroteskVF_WghtWdth",
                "AktivGroteskVF_WghtWdthItal",
            },
        ),
        (
            "test_v5_sourceserif.designspace",
            {
                "SourceSerif4Variable-Italic",
                "SourceSerif4Variable-Roman",
            },
        ),
    ],
)
def test_convert5to4(datadir, tmpdir, test_ds, expected_vfs):
    data_in = datadir / test_ds
    temp_in = tmpdir / test_ds
    shutil.copy(data_in, temp_in)
    doc = DesignSpaceDocument.fromfile(temp_in)

    variable_fonts = convert5to4(doc)

    assert variable_fonts.keys() == expected_vfs
    for vf_name, vf in variable_fonts.items():
        data_out = (datadir / "convert5to4_output" / vf_name).with_suffix(
            ".designspace"
        )
        temp_out = (Path(tmpdir) / "out" / vf_name).with_suffix(".designspace")
        temp_out.parent.mkdir(exist_ok=True)
        vf.write(temp_out)

        if UPDATE_REFERENCE_OUT_FILES_INSTEAD_OF_TESTING:
            data_out.write_text(temp_out.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            assert data_out.read_text(encoding="utf-8") == temp_out.read_text(
                encoding="utf-8"
            )


@pytest.mark.parametrize(
    ["unbounded_condition"],
    [
        ({"name": "Weight", "minimum": 500},),
        ({"name": "Weight", "maximum": 500},),
        ({"name": "Weight", "minimum": 500, "maximum": None},),
        ({"name": "Weight", "minimum": None, "maximum": 500},),
    ],
)
def test_optional_min_max(unbounded_condition):
    """Check that split functions can handle conditions that are partially
    unbounded without tripping over None values and missing keys."""
    doc = DesignSpaceDocument()

    doc.addAxisDescriptor(
        name="Weight", tag="wght", minimum=400, maximum=1000, default=400
    )

    doc.addRuleDescriptor(
        name="unbounded",
        conditionSets=[[unbounded_condition]],
    )

    assert len(list(splitInterpolable(doc))) == 1
    assert len(list(splitVariableFonts(doc))) == 1


@pytest.mark.parametrize(
    "root_info,vf_info,expected_info",
    [
        (None, None, None),
        ({"versionMajor": 5}, None, {"versionMajor": 5}),
        (None, {"styleName": "Regular"}, {"styleName": "Regular"}),
        ({"versionMajor": 5}, {}, {"versionMajor": 5}),
        (
            {"versionMajor": 5, "versionMinor": 55, "styleName": "Root"},
            {"versionMinor": 56, "styleName": "Regular"},
            {"versionMajor": 5, "versionMinor": 56, "styleName": "Regular"},
        ),
    ],
)
def test_split_variable_font_font_info(root_info, vf_info, expected_info):
    doc = DesignSpaceDocument()
    doc.addAxisDescriptor(
        name="Weight", tag="wght", minimum=400, default=400, maximum=700
    )
    doc.lib = {"shared": True, "custom": {"root": True}}
    vf = doc.addVariableFontDescriptor(name="TestVF", lib={"custom": {"vf": True}})
    vf.axisSubsets = [RangeAxisSubsetDescriptor(name="Weight")]
    if root_info is not None:
        doc.lib["public.fontInfo"] = root_info
    if vf_info is not None:
        vf.lib["public.fontInfo"] = vf_info
    original_root_lib, original_vf_lib = deepcopy((doc.lib, vf.lib))

    _, vf_doc = next(splitVariableFonts(doc))

    expected_lib = {"shared": True, "custom": {"vf": True}}
    if expected_info is not None:
        expected_lib["public.fontInfo"] = expected_info
    assert vf_doc.lib == expected_lib
    assert doc.lib == original_root_lib
    assert vf.lib == original_vf_lib


@pytest.mark.parametrize("makeNames", [False, True])
def test_split_variable_font_preserves_instance_label_locations(datadir, makeNames):
    doc = DesignSpaceDocument.fromfile(datadir / "test_v5_decovar.designspace")

    _, vf_doc = next(splitVariableFonts(doc, makeNames=makeNames))

    assert [i.getFullDesignLocation(vf_doc) for i in vf_doc.instances] == [
        i.getFullDesignLocation(doc) for i in doc.instances
    ]


def test_split_variable_font_preserves_zero_axis_default():
    doc = DesignSpaceDocument.fromstring("""\
        <designspace format="5.0">
          <axes>
            <axis name="Weight" tag="wght" minimum="-100" default="50" maximum="100"/>
          </axes>
          <variable-fonts>
            <variable-font name="WeightSubset">
              <axis-subsets>
                <axis-subset name="Weight" userminimum="-20" userdefault="0" usermaximum="20"/>
              </axis-subsets>
            </variable-font>
          </variable-fonts>
        </designspace>
        """)

    name, subDoc = next(splitVariableFonts(doc))

    assert name == "WeightSubset"
    axis = subDoc.getAxis("Weight")
    assert axis.minimum == -20
    assert axis.default == 0
    assert axis.maximum == 20


@pytest.mark.parametrize("new_default", [400, 500])
@pytest.mark.parametrize("map_type", ["mapped", "explicit_cut_nodes", "unmapped"])
def test_split_variable_font_preserves_axis_map(new_default, map_type):
    doc = DesignSpaceDocument()
    axis = doc.addAxisDescriptor(
        name="Weight", tag="wght", minimum=100, default=400, maximum=900
    )
    if map_type != "unmapped":
        axis.map = [(100, 100), (330, 302), (400, 400), (567, 659), (900, 900)]
    if map_type == "explicit_cut_nodes":
        axis.map = sorted(
            axis.map + [(user, axis.map_forward(user)) for user in (200, 500, 800)]
        )
    original_map = list(axis.map)
    for user in (100, 200, 400, 500, 800, 900):
        doc.addSourceDescriptor(
            name=f"Master{user}",
            filename=f"Master{user}.ufo",
            location={"Weight": axis.map_forward(user)},
        )
    doc.addVariableFontDescriptor(
        name="Subset",
        axisSubsets=[
            RangeAxisSubsetDescriptor(
                name="Weight",
                userMinimum=200,
                userDefault=new_default,
                userMaximum=800,
            )
        ],
    )

    ((_, subset),) = splitVariableFonts(doc)
    subset_axis = subset.axes[0]

    for user in (200, 300, 330, 400, 500, 567, 700, 800):
        assert subset_axis.map_forward(user) == pytest.approx(axis.map_forward(user))
    assert axis.map == original_map
    assert [source.name for source in subset.sources] == [
        f"Master{user}" for user in (200, 400, 500, 800)
    ]
    if map_type == "unmapped":
        assert subset_axis.map == []
    else:
        assert {200, new_default, 800} <= {user for user, _ in subset_axis.map}
        assert subset_axis.map == sorted(set(subset_axis.map))
        if map_type == "explicit_cut_nodes":
            assert subset_axis.map == [
                (user, design) for user, design in original_map if 200 <= user <= 800
            ]


@pytest.mark.parametrize(
    ["condition", "expected_set"],
    [
        (
            {"name": "axis", "minimum": 0.5},
            {"axis": Range(minimum=0.5, maximum=math.inf)},
        ),
        (
            {"name": "axis", "maximum": 0.5},
            {"axis": Range(minimum=-math.inf, maximum=0.5)},
        ),
        (
            {"name": "axis", "minimum": 0.5, "maximum": None},
            {"axis": Range(minimum=0.5, maximum=math.inf)},
        ),
        (
            {"name": "axis", "minimum": None, "maximum": 0.5},
            {"axis": Range(minimum=-math.inf, maximum=0.5)},
        ),
    ],
)
def test_optional_min_max_internal(condition, expected_set: ConditionSet):
    """Check that split's internal helper functions produce the correct output
    for conditions that are partially unbounded."""
    assert _conditionSetFrom([condition]) == expected_set


def test_avar2(datadir):
    ds = DesignSpaceDocument()
    ds.read(datadir / "test_avar2.designspace")
    _, subDoc = next(splitInterpolable(ds))
    assert len(subDoc.axisMappings) == 2

    subDocs = list(splitVariableFonts(ds))
    assert len(subDocs) == 5
    for i, (_, subDoc) in enumerate(subDocs):
        # Only the first one should have a mapping, according to the document
        if i == 0:
            assert len(subDoc.axisMappings) == 2
        else:
            assert len(subDoc.axisMappings) == 0


def _makeNamesDoc(axes, instances):
    return DesignSpaceDocument.fromstring(f"""<?xml version='1.0' encoding='UTF-8'?>
        <designspace format="5.0">
          <axes>{axes}</axes>
          <sources>
            <source filename="m400.ttf" familyname="Bug">
              <location><dimension name="Weight" xvalue="400"/></location>
            </source>
            <source filename="m700.ttf">
              <location><dimension name="Weight" xvalue="700"/></location>
            </source>
          </sources>
          <instances>{instances}</instances>
        </designspace>
        """)


WGHT_AXIS = '<axis tag="wght" name="Weight" minimum="400" default="400" maximum="700"/>'
WGHT_AXIS_LABELS = """
    <axis tag="wght" name="Weight" minimum="400" default="400" maximum="700">
      <labels>
        <label uservalue="400" name="Regular" elidable="true"/>
        <label uservalue="700" name="Bold">
          <labelname xml:lang="de">Fett</labelname>
        </label>
      </labels>
    </axis>
"""
# an italic-only family: the STAT names compose to "Italic" and "Bold Italic"
ITALIC_FAMILY_AXES_LABELS = """
    <axis tag="wght" name="Weight" minimum="400" default="400" maximum="700">
      <labels>
        <label uservalue="400" name="Regular" elidable="true"/>
        <label uservalue="700" name="Bold"/>
      </labels>
    </axis>
    <axis tag="ital" name="Italic" values="1" default="1">
      <labels>
        <label uservalue="1" name="Italic"/>
      </labels>
    </axis>
"""


def _namedInstances(styleNames):
    return "".join(f"""
    <instance familyname="Bug" stylename="{styleName}">
      <location><dimension name="Weight" xvalue="{xvalue}"/></location>
    </instance>
    """ for styleName, xvalue in zip(styleNames, (400, 700)))


@pytest.mark.parametrize(
    "axes, styleNames",
    [
        # no STAT labels
        (WGHT_AXIS, ["Italic", "Bold Italic"]),
        # italic-only family with weight labels only: STAT would give "" and "Bold"
        (WGHT_AXIS_LABELS, ["Italic", "Bold Italic"]),
        # the elidable "Regular" is dropped from the STAT name, not from the
        # instance's own: STAT would give "Italic" and "Bold Italic"
        (ITALIC_FAMILY_AXES_LABELS, ["Regular Italic", "Bold Italic"]),
    ],
)
def test_makeNames_explicit_instance_names_take_precedence(axes, styleNames):
    # https://github.com/fonttools/fonttools/issues/4206
    doc = _makeNamesDoc(axes, _namedInstances(styleNames))

    (_, subDoc), *_ = splitVariableFonts(doc, makeNames=True)

    assert [i.styleName for i in subDoc.instances] == styleNames
    assert [i.familyName for i in subDoc.instances] == ["Bug", "Bug"]
    # localised STAT names are only kept when they agree with the instance name
    for instance in subDoc.instances:
        assert instance.localisedStyleName.get("en", instance.styleName) == (
            instance.styleName
        )
    # no PostScript names are made up for instances with their own style name
    assert [i.postScriptFontName for i in subDoc.instances] == [None, None]


def test_makeNames_from_stat_labels_when_instance_has_no_names():
    instances = """
    <instance>
      <location><dimension name="Weight" xvalue="700"/></location>
    </instance>
    <instance stylename="Bold">
      <location><dimension name="Weight" xvalue="700"/></location>
    </instance>
    """
    doc = _makeNamesDoc(WGHT_AXIS_LABELS, instances)

    (_, subDoc), *_ = splitVariableFonts(doc, makeNames=True)

    unnamed, named = subDoc.instances
    assert unnamed.familyName == named.familyName == "Bug"
    assert unnamed.styleName == named.styleName == "Bold"
    assert unnamed.postScriptFontName == "Bug-Bold"
    assert named.postScriptFontName is None
    # the localised STAT names apply when they translate the name in use
    assert unnamed.localisedStyleName == {"en": "Bold", "de": "Fett"}
    assert named.localisedStyleName == {"en": "Bold", "de": "Fett"}


def test_split_source_outside_axes_warns(caplog):
    doc = DesignSpaceDocument()
    doc.addAxisDescriptor(
        name="Weight",
        tag="wght",
        minimum=400,
        default=400,
        maximum=700,
        map=[(400, 80), (700, 200)],
    )
    for name, w in (("Light", 30), ("Regular", 80), ("Bold", 200)):
        doc.addSourceDescriptor(
            name=name, filename=f"{name}.ufo", location={"Weight": w}
        )

    with caplog.at_level(logging.WARNING, logger="fontTools.designspaceLib.split"):
        sub_docs = [sub for _, sub in splitInterpolable(doc)]

    assert len(sub_docs) == 1
    assert [s.name for s in sub_docs[0].sources] == ["Regular", "Bold"]
    assert (
        "Source 'Light' has location outside the document's axes, dropping: {'Weight': 350}"
        in caplog.text
    )

    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="fontTools.designspaceLib.split"):
        vf_docs = [vf_doc for _, vf_doc in splitVariableFonts(doc)]
    assert len(vf_docs) == 1
    assert [s.name for s in vf_docs[0].sources] == ["Regular", "Bold"]
    assert (
        "Source 'Light' has location outside the document's axes, dropping: {'Weight': 350}"
        in caplog.text
    )


def test_split_instance_outside_axes_warns(caplog):
    doc = DesignSpaceDocument()
    doc.addAxisDescriptor(
        name="Weight",
        tag="wght",
        minimum=400,
        default=400,
        maximum=700,
        map=[(400, 80), (700, 200)],
    )
    doc.addSourceDescriptor(
        name="Regular",
        filename="Regular.ufo",
        location={"Weight": 80},
        familyName="TestFamily",
    )
    doc.addSourceDescriptor(
        name="Bold",
        filename="Bold.ufo",
        location={"Weight": 200},
        familyName="TestFamily",
    )
    for name, w in (
        ("Thin", 30),
        ("Regular", 80),
        ("Bold", 200),
        ("ExtraBold", 250),
    ):
        doc.addInstanceDescriptor(
            name=name, filename=f"{name}.ttf", location={"Weight": w}
        )

    with caplog.at_level(logging.WARNING, logger="fontTools.designspaceLib.split"):
        sub_docs = [sub for _, sub in splitInterpolable(doc)]

    assert len(sub_docs) == 1
    assert [i.name for i in sub_docs[0].instances] == ["Regular", "Bold"]
    assert (
        "Instance 'Thin' has location outside the document's axes, dropping: {'Weight': 350}"
        in caplog.text
    )
    assert (
        "Instance 'ExtraBold' has location outside the document's axes, dropping: {'Weight': 750}"
        in caplog.text
    )


def test_split_explicit_variable_font_subspace_silent(caplog):
    doc = DesignSpaceDocument()
    doc.addAxisDescriptor(
        name="Weight",
        tag="wght",
        minimum=100,
        default=400,
        maximum=900,
    )
    doc.addSourceDescriptor(
        name="Light", filename="Light.ufo", location={"Weight": 100}
    )
    doc.addSourceDescriptor(
        name="Regular", filename="Regular.ufo", location={"Weight": 400}
    )
    doc.addSourceDescriptor(name="Bold", filename="Bold.ufo", location={"Weight": 900})
    doc.addSourceDescriptor(
        name="OutOfRange", filename="OutOfRange.ufo", location={"Weight": 1000}
    )
    doc.addInstanceDescriptor(
        name="Light", filename="Light.ttf", userLocation={"Weight": 100}
    )
    doc.addInstanceDescriptor(
        name="Regular", filename="Regular.ttf", userLocation={"Weight": 400}
    )
    doc.addInstanceDescriptor(
        name="Bold", filename="Bold.ttf", userLocation={"Weight": 900}
    )
    doc.addInstanceDescriptor(
        name="OutOfRange", filename="OutOfRange.ttf", userLocation={"Weight": 1000}
    )
    vf = VariableFontDescriptor(
        name="VFSub",
        axisSubsets=[
            RangeAxisSubsetDescriptor(name="Weight", userMinimum=100, userMaximum=500)
        ],
    )
    doc.addVariableFont(vf)

    with caplog.at_level(logging.WARNING, logger="fontTools.designspaceLib.split"):
        vfs = list(splitVariableFonts(doc))

    assert len(vfs) == 1
    vf_name, vf_doc = vfs[0]
    assert vf_name == "VFSub"
    assert [s.name for s in vf_doc.sources] == ["Light", "Regular"]
    assert [i.name for i in vf_doc.instances] == ["Light", "Regular"]
    # Bold was dropped because it's outside the explicit variable-font sub-space,
    # but since it's within the document's own axes, no warning should be logged for it.
    assert "Bold" not in caplog.text
    # OutOfRange is outside the document's own axes, so it should warn.
    assert (
        "Source 'OutOfRange' has location outside the document's axes, dropping: {'Weight': 1000}"
        in caplog.text
    )
    assert (
        "Instance 'OutOfRange' has location outside the document's axes, dropping: {'Weight': 1000}"
        in caplog.text
    )


def test_split_variable_fonts_two_vfs_warns_once(caplog):
    doc = DesignSpaceDocument()
    doc.addAxisDescriptor(
        name="Weight",
        tag="wght",
        minimum=100,
        default=400,
        maximum=900,
    )
    doc.addSourceDescriptor(
        name="Light", filename="Light.ufo", location={"Weight": 100}
    )
    doc.addSourceDescriptor(name="Bold", filename="Bold.ufo", location={"Weight": 900})
    doc.addSourceDescriptor(
        name="OutOfRange", filename="OutOfRange.ufo", location={"Weight": 1000}
    )
    doc.addVariableFont(
        VariableFontDescriptor(
            name="VF1",
            axisSubsets=[
                RangeAxisSubsetDescriptor(
                    name="Weight", userMinimum=100, userMaximum=400
                )
            ],
        )
    )
    doc.addVariableFont(
        VariableFontDescriptor(
            name="VF2",
            axisSubsets=[
                RangeAxisSubsetDescriptor(
                    name="Weight", userMinimum=400, userMaximum=900
                )
            ],
        )
    )

    with caplog.at_level(logging.WARNING, logger="fontTools.designspaceLib.split"):
        vfs = list(splitVariableFonts(doc))

    assert len(vfs) == 2
    matching_warnings = [
        r for r in caplog.records if "Source 'OutOfRange'" in r.getMessage()
    ]
    assert len(matching_warnings) == 1


def test_split_discrete_axis_source_outside_values_warns(caplog):
    doc = DesignSpaceDocument()
    doc.addAxisDescriptor(
        name="Weight",
        tag="wght",
        minimum=400,
        default=400,
        maximum=700,
    )
    doc.addAxis(
        DiscreteAxisDescriptor(
            name="Italic",
            tag="ital",
            values=[0, 1],
            default=0,
        )
    )
    doc.addSourceDescriptor(
        name="Roman",
        filename="Roman.ufo",
        location={"Weight": 400, "Italic": 0},
    )
    doc.addSourceDescriptor(
        name="Italic",
        filename="Italic.ufo",
        location={"Weight": 400, "Italic": 1},
    )
    doc.addSourceDescriptor(
        name="BadItalic",
        filename="BadItalic.ufo",
        location={"Weight": 400, "Italic": 2},
    )

    with caplog.at_level(logging.WARNING, logger="fontTools.designspaceLib.split"):
        sub_docs = list(splitInterpolable(doc))

    assert len(sub_docs) == 2
    matching_warnings = [
        r for r in caplog.records if "Source 'BadItalic'" in r.getMessage()
    ]
    assert len(matching_warnings) == 1
    assert (
        "Source 'BadItalic' has location outside the document's axes, dropping"
        in matching_warnings[0].getMessage()
    )
