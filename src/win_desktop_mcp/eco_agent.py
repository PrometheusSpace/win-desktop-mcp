"""Eco Mode: Low-token, self-learning desktop agent powered by Gemini Helium (Interactions API)."""

from __future__ import annotations

import os
from typing import Any, Callable, List, Optional

from google import genai

from .engine import DesktopEngine
from .tool_schemas import INTERACTION_TOOLS, SYSTEM_INSTRUCTION, execute_tool

DEFAULT_ECO_MODEL = "gemini-helium"


def _extract_function_calls(interaction: Any) -> List[Any]:
    calls: List[Any] = []
    outputs = getattr(interaction, "outputs", None) or []
    for item in outputs:
        if getattr(item, "type", None) == "function_call":
            calls.append(item)
    return calls


class EcoDesktopAgent:
    """Runs token-efficient UIA/OCR-first desktop tasks using `gemini-helium` + learned local memory."""

    def __init__(
        self,
        engine: DesktopEngine,
        model: str = DEFAULT_ECO_MODEL,
        api_key: Optional[str] = None,
        on_log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.engine = engine
        self.model = model
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY")
        self.on_log = on_log or (lambda _msg: None)
        self.previous_interaction_id: Optional[str] = None
        self._client: Optional[genai.Client] = None

    def _get_client(self) -> genai.Client:
        if self._client is None:
            key = self.api_key or os.environ.get("GEMINI_API_KEY")
            if not key:
                raise RuntimeError("GEMINI_API_KEY is not set.")
            self._client = genai.Client(api_key=key)
        return self._client

    def run_task(self, user_prompt: str, max_steps: int = 12) -> str:
        # 0-token instant shortcut if user invokes a saved workflow directly (`!workflow_name`)
        stripped = user_prompt.strip()
        if stripped.startswith("!"):
            wf_name = stripped[1:].strip()
            wf = self.engine.memory.get_workflow(wf_name)
            if wf:
                self.on_log(f"[0-Token Macro] Replaying '{wf_name}' ({len(wf['steps'])} steps)...")
                res = self.engine.batch_act(wf["steps"])
                msg = f"Macro '{wf_name}' completed ({res['completed_steps']} steps, ok={res['ok']})."
                self.on_log(msg)
                return msg

        client = self._get_client()
        mem_hint = self.engine.memory.get_context_hint()
        sys_inst = SYSTEM_INSTRUCTION + (f"\n\nLearned local memory:\n{mem_hint}" if mem_hint else "")
        current_input: Any = user_prompt

        for step in range(1, max_steps + 1):
            self.engine.kill_switch.assert_safe()
            self.on_log(f"[Eco #{step}] {self.model} (low thinking)...")
            kwargs: dict = {
                "model": self.model,
                "input": current_input,
                "system_instruction": sys_inst,
                "tools": INTERACTION_TOOLS,
                "generation_config": {"thinking_level": "low"},
            }
            if self.previous_interaction_id:
                kwargs["previous_interaction_id"] = self.previous_interaction_id

            interaction = client.interactions.create(**kwargs)
            self.previous_interaction_id = getattr(interaction, "id", None)

            calls = _extract_function_calls(interaction)
            if not calls:
                reply = getattr(interaction, "output_text", None) or "(Done)"
                self.on_log(f"[Eco] {reply}")
                return reply

            next_parts: List[dict] = []
            for call in calls:
                self.engine.kill_switch.assert_safe()
                call_id = getattr(call, "id", None) or getattr(call, "call_id", "")
                name = getattr(call, "name", "")
                args = getattr(call, "arguments", None) or {}
                self.on_log(f"[Tool] {name}({args})")
                result_text, img_b64 = execute_tool(self.engine, name, args)
                next_parts.append(
                    {
                        "type": "function_result",
                        "call_id": call_id,
                        "name": name,
                        "result": result_text,
                    }
                )
                if img_b64:
                    next_parts.append({"type": "image", "data": img_b64, "mime_type": "image/jpeg"})
            current_input = next_parts

        return "Reached max_steps limit."
