"""Inspect the login state specified for the map and administrator task in a diagnostic browser."""

from study import ScriptBrowserEnv, tasks, URLS, restrict
from pathlib import Path
import json
import tempfile


if __name__ == "__main__":
    assert tasks[158]["storage_state"] is None
    with tempfile.TemporaryDirectory() as d:
        env = ScriptBrowserEnv(
            observation_type="webrl",
            current_viewport_only=True,
            viewport_size={"width": 1280, "height": 720},
            sleep_after_execution=3.0,
        )
        env.site_route = restrict
        config = Path(d) / "task.json"
        config.write_text(json.dumps(tasks[158]))
        try:
            env.reset(options={"config_file": str(config)})
            assert env.page.url.startswith(URLS["MAP"])
            print(
                "ID 158: starts on map, no storage state, pages", len(env.context.pages)
            )
            alt = env.context.new_page()
            alt.goto(URLS["SHOPPING_ADMIN"])
            alt.get_by_placeholder("user name").wait_for()
            alt.get_by_role("button", name="Sign in").wait_for()
            print("Diagnostic tab in same context: administrator requires sign-in")
        finally:
            if env.reset_finished:
                env.context.close()
                env.browser.close()
            env.close()
