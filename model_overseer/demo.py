"""Network-free, deterministic illustration of the real review/export pipeline."""
import json


def _reply(expected, system, prompt, data):
    if expected not in system:
        raise RuntimeError("Unexpected demo stage")
    json.loads(prompt)
    return json.dumps(data)


_GOAL = "Build a compact, keyboard-friendly offline counter with increase and reset controls."
_HTML = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Offline Counter</title>
<style>
  body { margin: 0; min-height: 100vh; display: grid; place-items: center;
         font: 1.1rem system-ui; color: #e8f0ff; background: #192437; }
  main { text-align: center; padding: 2rem; }
  output { display: block; font-size: 4rem; margin-block: 1rem; }
  button { padding: .7rem 1rem; font: inherit; margin: .25rem;
           color: #132945; background: #cce5ff; border: 0; border-radius: .5rem; }
  button:focus-visible { outline: 3px solid #ffdf97; outline-offset: 3px; }
</style>
<main>
  <h1>Offline Counter</h1>
  <output id="count" aria-live="polite">0</output>
  <button id="increase">Increase</button>
  <button id="reset">Reset</button>
</main>
<script>
  let n = 0;
  const count = document.getElementById("count");
  document.getElementById("increase").onclick = () => { count.value = ++n; };
  document.getElementById("reset").onclick = () => { n = 0; count.value = 0; };
</script>
</html>
"""
_DRAFT = _HTML.replace(' aria-live="polite"', '')
_FEEDBACK = "Announce count changes with an aria-live status for assistive technology."


class DemoBuilder:
    def complete(self, system, prompt):
        feedback = json.loads(prompt)["feedback"]
        return _reply("You are the builder", system, prompt,
                      {"files": {"index.html": _HTML if feedback == _FEEDBACK else _DRAFT}})


class DemoSupervisor:
    def complete(self, system, prompt):
        ctx = json.loads(prompt)
        if "You are the supervisor. Propose" in system:
            return _reply("Propose", system, prompt,
                          {"milestones": ["Build the counter page"], "dependencies": []})
        if 'aria-live="polite"' not in ctx["candidate_files"]["index.html"]:
            return _reply("Review", system, prompt, {"verdict": "revise", "feedback": _FEEDBACK})
        return _reply("Review", system, prompt, {"verdict": "approve", "feedback": "Demo accepted."})
