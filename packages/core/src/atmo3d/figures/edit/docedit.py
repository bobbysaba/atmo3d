"""Changes to a figure document.  Each takes the document and changes it in place;
the caller keeps a copy first, for undo.

One name for them all (`from ..edit import docedit as de`); they live by subject in the modules
imported here, which import each other and never this one.  filling.py fills panels."""

from ..spec.doc import ann_panels, drop_annotations  # noqa: F401
from .base import HEIGHT_KEYS, MISSING, OFF_GRID, overrides, panel_by_id, panels_of, places, plain  # noqa: F401
from .layers import (  # noqa: F401
    add_own, add_shared, apply_heights, BAR_KEYS, clear_over, clear_shared_over, copy_in_panel,
    copy_shared, differing, draws, in_panel, move_in_panel, move_shared, new_layer_id,
    other_kinds_with, remove_in_panel, remove_shared, set_height, shared_ids, split_shared,
    write_panel, write_shared)
from .grid import (  # noqa: F401
    bring_back, forget_aside, free_cells, grid_shape, letters_in_order, next_cell, next_panel_id,
    place_panel, place_problem, set_grid, set_shares, settle_grid)
from .panels import (  # noqa: F401
    add_panel, AXES_LOOK, copy_annotations, copy_panel, label_places, merge_panel, MOST_LINES,
    move_entry, new_annotation, plan_panel, remove_panel, seed_kind, set_panel_colorbar, SIDES,
    split_panel)
from .runs import (  # noqa: F401
    from_card, _moved, new_run_id, panels_of_run, remove_run, run_index, set_t0, to_card)
from .sections import (  # noqa: F401
    add_section, new_section_id, panel_per_run, place_section, remove_section, section_panels,
    set_area, split_section, twin_section, write_section, xsec_panel)
from .series import add_series, entry_titles, profile_per_run, series_per_run  # noqa: F401
from .sizes import (  # noqa: F401
    apply, can_follow, figure_height, fit_height, follow_rows, follow_size, kind_size,
    panel_shape, sounding_size)
from .insets import (  # noqa: F401
    add_inset, clear_corner, inset_by_id, INSET_KINDS, INSET_LOOK, INSET_PLACE, new_inset_id,
    _new_inset_ids, own_inset_layers, remove_inset, set_inset_area, SMALLEST_INSET, storm_centre)
from .scenes import (  # noqa: F401
    scene_block, scene_kind_block, scene_kind_write, scene_own, SCENE_START_AXES, scene_take_back,
    write_scene)
