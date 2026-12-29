"""Token-budgeted Windows UI Automation (UIA) tree extractor."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import uiautomation as auto

# Interactive or informative control types worth surfacing to an AI agent
INTERACTIVE_TYPES = {
    "ButtonControl",
    "CheckBoxControl",
    "ComboBoxControl",
    "DataItemControl",
    "EditControl",
    "HyperlinkControl",
    "ListItemControl",
    "MenuItemControl",
    "RadioButtonControl",
    "SliderControl",
    "SpinnerControl",
    "SplitButtonControl",
    "TabItemControl",
    "TreeItemControl",
}

TEXT_TYPES = {"TextControl", "DocumentControl", "StatusBarControl"}


@dataclass
class UiElement:
    id: int
    control_type: str
    name: str
    cx: int
    cy: int
    rect: Tuple[int, int, int, int]
    value: str = ""
    enabled: bool = True

    def to_compact_line(self) -> str:
        short_type = self.control_type.replace("Control", "")
        val_part = f' val="{self.value[:60]}"' if self.value else ""
        dis_part = " [disabled]" if not self.enabled else ""
        safe_name = self.name.replace("\n", " ").replace("\r", " ")[:80]
        return f'[{self.id}] {short_type} "{safe_name}" ({self.cx},{self.cy}){val_part}{dis_part}'

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "type": self.control_type.replace("Control", ""),
            "name": self.name,
            "center": [self.cx, self.cy],
            "rect": list(self.rect),
            "value": self.value,
            "enabled": self.enabled,
        }


def extract_uia_tree(
    hwnd: int,
    max_depth: int = 8,
    max_elements: int = 120,
    include_text: bool = True,
) -> Tuple[List[UiElement], Dict[int, UiElement]]:
    """Walk the UIA tree for a window handle and return a compact numbered list."""
    elements: List[UiElement] = []
    by_id: Dict[int, UiElement] = {}
    seen_keys = set()

    with auto.UIAutomationInitializerInThread(debug=False):
        root = auto.ControlFromHandle(hwnd)
        if not root:
            return elements, by_id

        stack: List[Tuple[auto.Control, int]] = [(root, 0)]
        while stack and len(elements) < max_elements:
            ctrl, depth = stack.pop()
            if depth > max_depth:
                continue

            try:
                ctype = ctrl.ControlTypeName or ""
                rect = ctrl.BoundingRectangle
                if rect and rect.width() > 0 and rect.height() > 0:
                    name = (ctrl.Name or "").strip()
                    is_interactive = ctype in INTERACTIVE_TYPES
                    is_text = include_text and (ctype in TEXT_TYPES) and bool(name)
                    if (is_interactive and (name or ctype == "EditControl")) or is_text:
                        cx = int((rect.left + rect.right) / 2)
                        cy = int((rect.top + rect.bottom) / 2)
                        dedup_key = (ctype, name, cx // 4, cy // 4)
                        if dedup_key not in seen_keys:
                            seen_keys.add(dedup_key)
                            val = ""
                            if ctype in ("EditControl", "ComboBoxControl", "DocumentControl"):
                                try:
                                    vp = ctrl.GetValuePattern()
                                    if vp:
                                        val = (vp.Value or "").strip()[:120]
                                except Exception:
                                    val = ""
                            enabled = True
                            try:
                                enabled = bool(ctrl.IsEnabled)
                            except Exception:
                                pass
                            eid = len(elements) + 1
                            el = UiElement(
                                id=eid,
                                control_type=ctype,
                                name=name,
                                cx=cx,
                                cy=cy,
                                rect=(rect.left, rect.top, rect.right, rect.bottom),
                                value=val,
                                enabled=enabled,
                            )
                            elements.append(el)
                            by_id[eid] = el
            except Exception:
                pass

            if depth < max_depth:
                try:
                    children = ctrl.GetChildren()
                    for ch in reversed(children):
                        stack.append((ch, depth + 1))
                except Exception:
                    pass

    return elements, by_id
