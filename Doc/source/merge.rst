####################################
merge: Merge multiple fonts into one
####################################

.. rubric:: Overview:
   :heading-level: 2

:mod:`fontTools.merge` provides both a library and a command line interface
(``fonttools merge``) for merging multiple fonts together.

Run ``fonttools merge --help`` (or ``pyftmerge --help``) to list the command-line
options. ``-h`` is also supported. Help is written to standard output without
opening any font or input-list files.

If the merged BMP mapping exceeds the 16-bit limits of a ``cmap`` format 4
subtable, the merger uses format 12 instead. All nominal mappings and separate
Unicode variation mappings are retained. Such fonts require a reader that
supports format 12. BMP maps that fit in format 4 keep their representation.

Script-specific line metrics
----------------------------

By default, the merger fills missing horizontal ``BASE`` default MinMax records.
Applications can then query the ascender and descender for each script. The
first font still sets the line spacing for applications that use font-wide
metrics. To merge existing ``BASE`` data without generating new extents, use
``--no-script-metrics`` or ``Merger(Options(script_metrics=False))``.

For each OpenType script tag, the input that contributes the most Unicode
characters of that script to the merged cmap supplies its metrics. Ties go
to the earlier input. Common and inherited characters do not vote. The first
font with a ``MATH`` table supplies the ``math`` script. The merger takes the
typographic metrics from ``OS/2`` when ``USE_TYPO_METRICS`` is set, and otherwise
uses ``hhea`` or ``HHEA``.

MinMax has no field for a line gap. By default, the merger copies the
ascender and descender unchanged. To preserve the full distance between
baselines, use ``--add-line-gap-to-descent`` or
``Options(add_line_gap_to_descent=True)``. This subtracts the source line
gap from the signed descender in generated records. For example, a descender
of −200 and a gap of 50 give a minimum of −250. Applications that use these
extents for carets will include the gap in the caret height.

Existing baseline positions and explicit MinMax records take precedence.
When multiple inputs provide baseline positions on the same axis, they must
use the same baseline tags. Earlier inputs win conflicts. Dropping ``BASE``
also disables generation of script metrics.

API
---

.. autoclass:: fontTools.merge.Merger
   :members:
   :undoc-members:
