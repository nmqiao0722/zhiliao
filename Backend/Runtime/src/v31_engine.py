"""V31 generation on the existing R4 private-chat delivery pipeline."""
from dataclasses import replace
from r4_engine import R4Engine
from v31_prompt import V31Prompt


class V31Engine(R4Engine):
    default_context_turn_limit = 16
    temperature = 0.8

    def __init__(self, *args, prompt_store=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._prompt_store = prompt_store
        self._prompt_revision = None
        self._default_prompt = None

    def prepare_prompt(self):
        if self._runtime_prompt is None:
            self._runtime_prompt = V31Prompt(
                self.root,
                use_owner_examples=getattr(self._learning, 'owner_examples_enabled', False) is True,
            )
            self._default_prompt = self._runtime_prompt.default_system_prompt
        if self._prompt_store is not None:
            snapshot = self._prompt_store.snapshot(self._default_prompt)
            if snapshot.revision != self._prompt_revision:
                self._runtime_prompt = V31Prompt(
                    self.root,
                    use_owner_examples=getattr(self._learning, 'owner_examples_enabled', False) is True,
                    system_override=snapshot.prompt if snapshot.is_custom else None,
                )
                self._prompt_revision = snapshot.revision
        return self._runtime_prompt

    def _render_prompt(self, window):
        request = super()._render_prompt(window)
        return replace(request, must_reply=getattr(self, 'reply_to_all_selected', False))

    def post_reply(self, prompt):
        return self.writer._post(prompt.messages(), 450, temperature=self.temperature)

    def _observe_contact(self, window):
        # During this experiment only existing approved samples guide style.
        # Review candidates can still be saved through the normal R4 pipeline.
        return None
