#!/usr/bin/env python3

"""
Plot layers of kicad_pcb into .svg files
"""

import argparse
import os
import sys
import re
import shutil
import platform
import subprocess
import shlex

import time

if platform.system() == "Darwin":
    sys.path.insert(0, "/Applications/Kicad/kicad.app/Contents/Frameworks/python/site-packages/") # Kicad 5
    sys.path.insert(0, "/Applications/KiCad/kicad.app/Contents/Frameworks/python/site-packages/") # Kicad 6
    sys.path.insert(0, "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/")     # Kicad 6 and 7

if platform.system() == "Linux":
    sys.path.insert(0, "/usr/lib/kicad/lib/python3/dist-packages/") # Kicad 7

import pcbnew as pn

if hasattr(pn, 'GetBuildVersion'):
    pcbnew_version = pn.GetBuildVersion()
    version_major = int(pcbnew_version.strip("()").split(".")[0])
    version_minor = int(pcbnew_version.strip("()").split(".")[1])
    version_patch = int(pcbnew_version.strip("()").split(".")[2].replace("-", "+").split("+")[0])
    extra_version_str = pcbnew_version.replace("{}.{}.{}".format(version_major, version_minor, version_patch), "")
else:
    pcbnew_version = "5.x.x (Unknown)"
    version_major = 5
    version_minor = 0
    version_patch = 0
    extra_version_str = ""


def item_layers(item):
    """Return the layer ids an item belongs to (LayerSet if present)."""

    try:
        layer_set = item.GetLayerSet()
        ids = [layer_id for layer_id in layer_set.Seq()]
        if ids:
            return ids
    except Exception:
        pass

    return [item.GetLayer()]


def board_item_layers(board):
    """Yield (item, layer_ids) for everything that can be plotted on a layer."""

    collections = (
        "GetFootprints",
        "GetTracks",
        "GetDrawings",
    )

    for name in collections:
        getter = getattr(board, name, None)

        if getter is None:
            continue

        for item in getter():
            yield item, item_layers(item)


def content_bounds_nm(board):
    """Union bounding box (in nm) of all drawable items, keyed by layer id.

    Returns a dict mapping layer id to (x, y, width, height). Layers without
    items are absent. This is the geometry that ends up in the SVG, so it is
    what the plot should be cropped to.
    """

    bounds = {}

    for item, layer_ids in board_item_layers(board):
        try:
            bbox = item.GetBoundingBox()
        except Exception:
            continue

        x = bbox.GetX()
        y = bbox.GetY()
        right = bbox.GetRight()
        bottom = bbox.GetBottom()

        for layer_id in layer_ids:
            current = bounds.get(layer_id)

            if current is None:
                bounds[layer_id] = [x, y, right, bottom]
            else:
                current[0] = min(current[0], x)
                current[1] = min(current[1], y)
                current[2] = max(current[2], right)
                current[3] = max(current[3], bottom)

    return bounds


ROOT_SVG_RE = re.compile(r"<svg\b[^>]*>", re.DOTALL)
SVG_ATTR_RE = re.compile(r'\b(width|height|viewBox|data-kidiff-view)="[^"]*"', re.DOTALL)


def set_svg_view_flag(svg_path, flag):
    """Stamp the root <svg> with data-kidiff-view="cropped" or "page".

    The triptych frontend reads this to know whether the plot was cropped to
    the board. It is authoritative, unlike guessing from the page size.
    """

    with open(svg_path, "r", encoding="utf-8") as handle:
        content = handle.read()

    match = ROOT_SVG_RE.search(content)

    if not match:
        return False

    root = SVG_ATTR_RE.sub("", match.group(0))
    new_root = root[:-1].rstrip() + ' data-kidiff-view="{}">'.format(flag)

    content = content[:match.start()] + new_root + content[match.end():]

    with open(svg_path, "w", encoding="utf-8") as handle:
        handle.write(content)

    return True


def crop_svg_to_view_box(svg_path, view_box):
    """Rewrite an SVG's root width/height/viewBox to the given (x, y, w, h) box.

    ``view_box`` is in millimetres, matching KiCad's SVG user units. The
    physical ``width``/``height`` attributes are dropped so the SVG scales to
    its container, and only the first (root) ``<svg>`` tag is touched.
    """

    with open(svg_path, "r", encoding="utf-8") as handle:
        content = handle.read()

    match = ROOT_SVG_RE.search(content)

    if not match:
        return False

    root = match.group(0)

    # Strip the old size attributes from the root tag, then add the new viewBox.
    stripped = SVG_ATTR_RE.sub("", root)
    x, y, width, height = view_box
    new_root = stripped[:-1].rstrip() + ' viewBox="{:.5f} {:.5f} {:.5f} {:.5f}" data-kidiff-view="cropped">'.format(
        x, y, width, height
    )

    content = content[:match.start()] + new_root + content[match.end():]

    with open(svg_path, "w", encoding="utf-8") as handle:
        handle.write(content)

    return True


def union_layer_bounds(layer_bounds, layer_id):
    """Union a layer's own bounds with Edge_Cuts (drawn into every layer SVG)."""

    rects = [layer_bounds[lid] for lid in (layer_id, pn.Edge_Cuts) if lid in layer_bounds]

    if not rects:
        return None

    x = min(rect[0] for rect in rects)
    y = min(rect[1] for rect in rects)
    right = max(rect[2] for rect in rects)
    bottom = max(rect[3] for rect in rects)

    return (x, y, right, bottom)


def content_view_box_mm(layer_bounds_nm, margin, min_margin_mm=10.0):
    """Turn a layer bbox in nm into a (x, y, w, h) view box in mm with margin.

    Each axis gets ``max(margin * size, min_margin_mm)`` of padding so very
    small or very thin layers still have room around them.
    """

    x, y, right, bottom = layer_bounds_nm

    width = pn.ToMM(right - x)
    height = pn.ToMM(bottom - y)

    if width <= 0 or height <= 0:
        return None

    pad_x = max(width * margin, min_margin_mm)
    pad_y = max(height * margin, min_margin_mm)

    return (
        pn.ToMM(x) - pad_x,
        pn.ToMM(y) - pad_y,
        width + 2 * pad_x,
        height + 2 * pad_y,
    )


def processBoard(board_path, plot_dir, quiet=1, verbose=0, plot_frame=0, id_only=0, crop_to_content=1, margin=0.02):
    """Load board and initialize plot controller"""

    if plot_dir != "./":
        shutil.copy(board_path, plot_dir)
        board_path = os.path.join(os.path.basename(board_path))
        print("> Changing path:", board_path)

    try:
        # LoadBoard gives me this
        # ../src/common/stdpbase.cpp(62): assert "traits" failed in Get(): create wxApp before calling this
        board = pn.LoadBoard(board_path)
    except:
        print("Wrong version of the API")
        print("Try sourcing 'env-nightly.sh' instead.")
        exit(1)

    print("")
    print("Kicad (PCBNew API) version {}".format(pcbnew_version))

    board_version = board.GetFileFormatVersionAtLoad()

    if board_version >= 20221018:
        board_made_with = "(created with Kicad 7)"
    elif board_version < 20221018 and board_version >= 20210000:
        board_made_with = "(created with Kicad 6)"
    else:
        board_made_with = "(created with Kicad 5)"

    print("Board version {} {}".format(board_version, board_made_with))

    boardbox = board.ComputeBoundingBox()
    boardxl = boardbox.GetX()
    boardyl = boardbox.GetY()
    boardwidth = boardbox.GetWidth()
    boardheight = boardbox.GetHeight()

    if verbose:
        print()
        print("    boardxl:", boardxl)
        print("    boardyl:", boardyl)
        print(" boardwidth:", boardwidth)
        print("boardheight:", boardheight)
        print()

    pctl = pn.PLOT_CONTROLLER(board)
    pctl.SetColorMode(True)

    # https://gitlab.com/kicad/code/kicad/-/blob/master/pcbnew/pcb_plot_params.h#L305
    popt = pctl.GetPlotOptions()
    popt.SetOutputDirectory(plot_dir)

    popt.SetAutoScale(False)
    popt.SetUseAuxOrigin(False)
    popt.SetMirror(False)
    popt.SetUseGerberAttributes(True)
    # popt.SetExcludeEdgeLayer(False)
    popt.SetSubtractMaskFromSilk(False)
    popt.SetPlotReference(True)
    popt.SetPlotValue(True)
    if hasattr(popt, "SetPlotInvisibleText"):
        popt.SetPlotInvisibleText(False)
    popt.SetPlotFrameRef(plot_frame)
    # popt.SetDrillMarksType(pn.PCB_PLOT_PARAMS.NO_DRILL_SHAPE)

    # Kicad >= 6.0.3
    if ((version_major >= 6) and (version_minor >= 0) and (version_patch >= 3)):
        if (version_major >= 7):
            popt.SetSvgPrecision(aPrecision=5)
        else:
            popt.SetSvgPrecision(aPrecision=5, aUseInch=False)

    # Kicad >= 5.99
    if (version_major >= 6) or ((version_major == 5) and (version_minor == 99)):
        popt.SetWidthAdjust(pn.FromMM(0.15))

    # Kicad < 5.99
    else:
        popt.SetPlotFrameRef(False) # This breaks with Kicad 5.*
        popt.SetLineWidth(pn.FromMM(0.15))
        popt.SetScale(2)

    enabled_layers = board.GetEnabledLayers()
    layer_ids = list(enabled_layers.Seq())

    layer_names = []
    for layer_id in layer_ids:
        layer_names.append(board.GetLayerName(layer_id))
    max_string_len = max(layer_names, key=len)

    if not quiet:
        print("\n{} {} {} {}".format("#".rjust(2), "ID", "Name".ljust(len(max_string_len)), "Filename"))

    board_name = os.path.splitext(os.path.basename(board_path))[0]

    if plot_dir == "./":
        dirname = os.path.dirname(board_path)
    else:
        dirname = plot_dir

    # WORKAROUND: Duplicate last item since it is not being created
    layer_ids = layer_ids + [layer_ids[-1]]

    layer_bounds = {}

    if crop_to_content and not plot_frame:
        layer_bounds = content_bounds_nm(board)

    for i, layer_id in enumerate(layer_ids):

        layer_name = board.GetLayerName(layer_id).replace(".", "_")
        std_layer_name = board.GetStandardLayerName(layer_id).replace(".", "_")

        if not id_only:
            filename_sufix = str(layer_id).zfill(2) + "-" + layer_name
        else:
            filename_sufix = str(layer_id).zfill(2)

        layer_filename = os.path.join(board_name + "-" + filename_sufix + ".svg")

        svg_path = pctl.GetPlotFileName()
        pctl.OpenPlotfile(filename_sufix, pn.PLOT_FORMAT_SVG, layer_name)

        pctl.SetLayer(pn.Edge_Cuts)
        pctl.PlotLayer()

        pctl.SetLayer(layer_id)
        pctl.PlotLayer()

        pctl.ClosePlot()

        plot_file = pctl.GetPlotFileName()
        cropped = False

        if layer_bounds:
            layer_rect = union_layer_bounds(layer_bounds, layer_id)

            if layer_rect is not None:
                view_box = content_view_box_mm(layer_rect, margin)

                if view_box is not None:
                    cropped = crop_svg_to_view_box(plot_file, view_box)

        if not cropped:
            set_svg_view_flag(plot_file, "page")

        # WORKAROUND: Hide duplicated print since it is duplicated
        if (not quiet) and (i < len(layer_ids)-1):
            if layer_name == std_layer_name:
                std_layer_name = ""
            else:
                std_layer_name = "(" + std_layer_name + ")"
            print("{:2d} {:2d} {} {} {}".format(
                i + 1, layer_id,
                layer_name.ljust(len(max_string_len)),
                os.path.join(dirname, layer_filename),
                std_layer_name))

    print("")


def list_layers(board_path):

    board = pn.LoadBoard(board_path)
    pctl = pn.PLOT_CONTROLLER(board)

    print("\n{} {} {}".format("#".rjust(2), "ID", "Name", "Layer"))

    enabled_layers = board.GetEnabledLayers()
    layer_ids = list(enabled_layers.Seq())

    for i, layer_id in enumerate(layer_ids):
        layer_name = board.GetLayerName(layer_id)
        std_layer_name = board.GetStandardLayerName(layer_id)
        if layer_name == std_layer_name:
            std_layer_name = ""
        else:
            std_layer_name = "(" + std_layer_name + ")"
        print("{:2d} {:2d} {} {}".format(i + 1, layer_id, layer_name, std_layer_name))

    print("")

    exit(0)


def parse_cli_args():
    parser = argparse.ArgumentParser(description="Plot PCB Layers")
    parser.add_argument(
        "-o", "--output_folder", type=str, default="./", help="Output folder"
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="Run quietly")
    parser.add_argument(
        "-l", "--list", action="store_true", help="List used layers and exit"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Extra shows information"
    )
    parser.add_argument(
        "-f", "--frame", action="store_true", help="Plot whole page frame, default is just the board"
    )
    parser.add_argument(
        "--no-crop",
        action="store_true",
        dest="no_crop",
        help="Do not crop the SVG viewBox to the drawn content (use the full page)",
    )
    parser.add_argument(
        "-n", "--numbers", action="store_true", help="Remove layer names from files, use the id only."
    )
    parser.add_argument("kicad_pcb", nargs=1, help="Kicad PCB")
    args = parser.parse_args()
    return args


if __name__ == "__main__":

    args = parse_cli_args()
    board_path = args.kicad_pcb[0]

    if not os.path.exists(board_path):
        print("Error: Board {} is missing".format(board_path))
        exit(1)

    if args.list:
        list_layers(board_path)

    if args.output_folder:
        plot_dir = args.output_folder
        if not os.path.exists(plot_dir):
            try:
                os.mkdir(plot_dir)
            except:
                print("Could not create", plot_dir)
                exit(1)

    if args.verbose:
        print()
        print("Kicad version:", pcbnew_version)
        print("Major version:", version_major)
        print("Minor version:", version_minor)
        print("Patch version:", version_patch)
        print("Extra version:", extra_version_str)

    processBoard(board_path, plot_dir, args.quiet, args.verbose, args.frame, args.numbers, crop_to_content=not args.no_crop)
