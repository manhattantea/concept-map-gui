from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from imgui_bundle import ImVec2, hello_imgui, imgui, imgui_md

from app.models import AppState

UI_FONT_MIN = 12.0
UI_FONT_MAX = 24.0
SIDEBAR_FONT_MIN = 12.0
SIDEBAR_FONT_MAX = 24.0
LESSON_FONT_MIN = 13.0
LESSON_FONT_MAX = 30.0
TREE_FONT_MIN = 11.0
TREE_FONT_MAX = 22.0
CODE_SCALE_MIN = 0.75
CODE_SCALE_MAX = 1.35

DEFAULT_FONT_FAMILY = "roboto"
DEFAULT_UI_FONT_SIZE = 15.0
DEFAULT_SIDEBAR_FONT_SIZE = 15.0
DEFAULT_LESSON_FONT_SIZE = 16.0
DEFAULT_TREE_FONT_SIZE = 14.0
DEFAULT_CODE_FONT_SCALE = 0.95

_FA4_ASSET_PATH = "fonts/fontawesome-webfont.ttf"
_CODE_FONT_ASSET_PATH = "fonts/Inconsolata-Medium.ttf"


@dataclass(frozen=True)
class FontFamilySpec:
    id: str
    label: str
    regular_path: str
    bold_path: str | None = None
    italic_path: str | None = None
    bold_italic_path: str | None = None
    inside_assets: bool = True
    is_monospace: bool = False


class FontRegistry:
    def __init__(self) -> None:
        self.families: list[FontFamilySpec] = discover_font_families()
        self._families_by_id: dict[str, FontFamilySpec] = {
            spec.id: spec for spec in self.families
        }
        self.ui_fonts: dict[str, imgui.ImFont] = {}
        self.md_fonts: dict[tuple[str, str], imgui.ImFont] = {}
        self.md_contexts: dict[str, imgui_md.Context] = {}
        self.code_font: imgui.ImFont | None = None

    def load_all_fonts(self) -> None:
        hello_imgui.imgui_default_settings.load_default_font_with_font_awesome_icons()

        code_params = hello_imgui.FontLoadingParams()
        code_params.inside_assets = True
        self.code_font = hello_imgui.load_font(
            _CODE_FONT_ASSET_PATH, DEFAULT_LESSON_FONT_SIZE, code_params
        )

        for spec in self.families:
            params = hello_imgui.FontLoadingParams()
            params.inside_assets = spec.inside_assets
            regular_font = hello_imgui.load_font(
                spec.regular_path, DEFAULT_UI_FONT_SIZE, params
            )
            # Merge FA4 into every UI font so the menu-bar gear icon always renders
            fa_params = hello_imgui.FontLoadingParams()
            fa_params.inside_assets = True
            fa_params.merge_to_last_font = True
            hello_imgui.load_font(_FA4_ASSET_PATH, DEFAULT_UI_FONT_SIZE, fa_params)

            self.ui_fonts[spec.id] = regular_font
            self.md_fonts[(spec.id, "regular")] = regular_font

            for variant_key, variant_path in (
                ("bold", spec.bold_path),
                ("italic", spec.italic_path),
                ("bold_italic", spec.bold_italic_path),
            ):
                if variant_path:
                    v_params = hello_imgui.FontLoadingParams()
                    v_params.inside_assets = spec.inside_assets
                    self.md_fonts[(spec.id, variant_key)] = hello_imgui.load_font(
                        variant_path, DEFAULT_LESSON_FONT_SIZE, v_params
                    )
                else:
                    self.md_fonts[(spec.id, variant_key)] = regular_font

    def get_family_spec(self, family_id: str) -> FontFamilySpec:
        spec = self._families_by_id.get(family_id)
        if spec is not None:
            return spec
        default_spec = self._families_by_id.get(DEFAULT_FONT_FAMILY)
        if default_spec is not None:
            return default_spec
        return self.families[0]

    def get_ui_font(self, family_id: str) -> imgui.ImFont | None:
        font = self.ui_fonts.get(family_id)
        if font is not None:
            return font
        return self.ui_fonts.get(DEFAULT_FONT_FAMILY)

    def apply_lesson_markdown_font(
        self,
        state: AppState,
        on_open_link: Callable[[str], None],
    ) -> None:
        spec = self.get_family_spec(state.lesson_font_family)
        family_id = spec.id

        if family_id not in self.md_contexts:
            options = imgui_md.MarkdownOptions()
            options.callbacks.on_open_link = on_open_link
            regular = self.md_fonts.get((family_id, "regular"))
            if regular is not None:
                options.font_options.regular_font = regular
                options.font_options.bold_font = self.md_fonts.get(
                    (family_id, "bold"), regular
                )
                options.font_options.italic_font = self.md_fonts.get(
                    (family_id, "italic"), regular
                )
                options.font_options.bold_italic_font = self.md_fonts.get(
                    (family_id, "bold_italic"), regular
                )
            options.font_options.code_font = self.code_font or regular
            self.md_contexts[family_id] = imgui_md.create_context(options)

        imgui_md.set_current_context(self.md_contexts[family_id])
        font_options = imgui_md.get_font_options()
        font_options.regular_size = clamp_font_float(
            state.lesson_font_size, LESSON_FONT_MIN, LESSON_FONT_MAX
        )
        code_scale = clamp_font_float(
            state.code_font_scale, CODE_SCALE_MIN, CODE_SCALE_MAX
        )
        font_options.code_size_factor = code_scale
        font_options.code_block_size_factor = code_scale

    def destroy_md_contexts(self) -> None:
        if not self.md_contexts:
            return
        # Clear current context before destroying managed contexts so immapp teardown never sees a dangling pointer
        imgui_md.set_current_context(None)
        for ctx in self.md_contexts.values():
            imgui_md.destroy_context(ctx)
        self.md_contexts.clear()


def _existing_path(path_str: str) -> str | None:
    return path_str if Path(path_str).is_file() else None


def discover_font_families() -> list[FontFamilySpec]:
    families: list[FontFamilySpec] = [
        FontFamilySpec(
            id="roboto",
            label="Roboto",
            regular_path="fonts/Roboto/Roboto-Regular.ttf",
            bold_path="fonts/Roboto/Roboto-Bold.ttf",
            italic_path="fonts/Roboto/Roboto-RegularItalic.ttf",
            bold_italic_path="fonts/Roboto/Roboto-BoldItalic.ttf",
            inside_assets=True,
        ),
        FontFamilySpec(
            id="droid_sans",
            label="Droid Sans",
            regular_path="fonts/DroidSans.ttf",
            inside_assets=True,
        ),
        FontFamilySpec(
            id="inconsolata",
            label="Inconsolata (Mono)",
            regular_path="fonts/Inconsolata-Medium.ttf",
            inside_assets=True,
            is_monospace=True,
        ),
    ]

    dejavu_dir = "/usr/share/fonts/truetype/dejavu"
    dejavu_serif = _existing_path(f"{dejavu_dir}/DejaVuSerif.ttf")
    if dejavu_serif is not None:
        families.append(
            FontFamilySpec(
                id="dejavu_serif",
                label="DejaVu Serif",
                regular_path=dejavu_serif,
                bold_path=_existing_path(f"{dejavu_dir}/DejaVuSerif-Bold.ttf"),
                inside_assets=False,
            )
        )

    dejavu_sans = _existing_path(f"{dejavu_dir}/DejaVuSans.ttf")
    if dejavu_sans is not None:
        families.append(
            FontFamilySpec(
                id="dejavu_sans",
                label="DejaVu Sans",
                regular_path=dejavu_sans,
                bold_path=_existing_path(f"{dejavu_dir}/DejaVuSans-Bold.ttf"),
                inside_assets=False,
            )
        )

    ubuntu_dir = "/usr/share/fonts/truetype/ubuntu"
    ubuntu_regular = _existing_path(f"{ubuntu_dir}/Ubuntu-R.ttf") or _existing_path(
        f"{ubuntu_dir}/Ubuntu-M.ttf"
    )
    if ubuntu_regular is not None:
        families.append(
            FontFamilySpec(
                id="ubuntu",
                label="Ubuntu",
                regular_path=ubuntu_regular,
                bold_path=_existing_path(f"{ubuntu_dir}/Ubuntu-B.ttf"),
                italic_path=_existing_path(f"{ubuntu_dir}/Ubuntu-RI.ttf")
                or _existing_path(f"{ubuntu_dir}/Ubuntu-MI.ttf"),
                bold_italic_path=_existing_path(f"{ubuntu_dir}/Ubuntu-BI.ttf"),
                inside_assets=False,
            )
        )

    return families


def clamp_font_float(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def reset_font_prefs(state: AppState) -> None:
    state.ui_font_family = DEFAULT_FONT_FAMILY
    state.lesson_font_family = DEFAULT_FONT_FAMILY
    state.ui_font_size = DEFAULT_UI_FONT_SIZE
    state.sidebar_font_size = DEFAULT_SIDEBAR_FONT_SIZE
    state.lesson_font_size = DEFAULT_LESSON_FONT_SIZE
    state.tree_font_size = DEFAULT_TREE_FONT_SIZE
    state.code_font_scale = DEFAULT_CODE_FONT_SCALE


def render_font_settings_window(
    state: AppState,
    registry: FontRegistry,
) -> None:
    if not state.show_font_settings:
        return

    viewport = imgui.get_main_viewport()
    min_w = 340.0
    init_x = viewport.work_pos.x + max(16.0, viewport.work_size.x - min_w - 24.0)
    init_y = viewport.work_pos.y + 16.0
    imgui.set_next_window_pos(ImVec2(init_x, init_y), imgui.Cond_.first_use_ever)
    imgui.set_next_window_size_constraints(ImVec2(min_w, 0.0), ImVec2(520.0, 900.0))

    flags = (
        imgui.WindowFlags_.no_docking
        | imgui.WindowFlags_.always_auto_resize
        | imgui.WindowFlags_.no_collapse
    )
    expanded, is_open = imgui.begin("Font Settings", state.show_font_settings, flags)
    if expanded:
        imgui.separator_text("Font Type")

        ui_spec = registry.get_family_spec(state.ui_font_family)
        if imgui.begin_combo("UI Font", ui_spec.label):
            for spec in registry.families:
                selected = spec.id == ui_spec.id
                clicked, _ = imgui.selectable(f"{spec.label}##ui_{spec.id}", selected)
                if clicked:
                    state.ui_font_family = spec.id
            imgui.end_combo()

        lesson_spec = registry.get_family_spec(state.lesson_font_family)
        if imgui.begin_combo("Lesson Font", lesson_spec.label):
            for spec in registry.families:
                selected = spec.id == lesson_spec.id
                clicked, _ = imgui.selectable(
                    f"{spec.label}##lesson_{spec.id}", selected
                )
                if clicked:
                    state.lesson_font_family = spec.id
            imgui.end_combo()

        imgui.separator()
        imgui.spacing()

        imgui.separator_text("Font Sizes")
        _, state.ui_font_size = imgui.slider_float(
            "UI / Chrome",
            state.ui_font_size,
            UI_FONT_MIN,
            UI_FONT_MAX,
            "%.0f px",
        )
        _, state.sidebar_font_size = imgui.slider_float(
            "File Browser",
            state.sidebar_font_size,
            SIDEBAR_FONT_MIN,
            SIDEBAR_FONT_MAX,
            "%.0f px",
        )
        _, state.lesson_font_size = imgui.slider_float(
            "Lesson Body",
            state.lesson_font_size,
            LESSON_FONT_MIN,
            LESSON_FONT_MAX,
            "%.0f px",
        )
        _, state.tree_font_size = imgui.slider_float(
            "Tree Canvas",
            state.tree_font_size,
            TREE_FONT_MIN,
            TREE_FONT_MAX,
            "%.0f px",
        )
        _, state.code_font_scale = imgui.slider_float(
            "Code Scale",
            state.code_font_scale,
            CODE_SCALE_MIN,
            CODE_SCALE_MAX,
            "%.2fx",
        )

        imgui.separator()
        imgui.spacing()

        if imgui.button("Reset Defaults"):
            reset_font_prefs(state)

        close_w = (
            imgui.calc_text_size("Close").x + imgui.get_style().frame_padding.x * 2.0
        )
        avail_x = imgui.get_content_region_avail().x
        if avail_x > close_w + 8.0:
            imgui.same_line(
                imgui.get_window_width() - close_w - imgui.get_style().window_padding.x
            )
        else:
            imgui.same_line(0.0, 8.0)
        if imgui.button("Close"):
            is_open = False

    imgui.end()
    state.show_font_settings = bool(is_open)
