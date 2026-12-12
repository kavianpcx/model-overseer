# Model Overseer

This project is open-source under the [MIT License](LICENSE).

Give one goal to two models: one builds, the other reviews. Make Claude the supervisor and OpenAI the builder, or swap them. No hosted server is required for the CLI. This is a small-project prototype, not a fully autonomous coding agent.

1. The supervisor turns your goal into up to four reviewable milestones and suggests dependencies.
2. The builder proposes files one milestone at a time. If it has a question, the supervisor can answer it and send it back.
3. The supervisor reviews each exact candidate, requests corrections or stops. The final review includes all approved files. Watch stage events live in the terminal.
4. Only a fully approved project is exported, to a **new** directory. Review and test that code yourself before running or shipping it.

## Quick start

Requires Python 3.10+ and an API key for **each** provider. Use model IDs enabled for your accounts. These are [OpenAI's Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create) and [Claude's Messages API](https://platform.claude.com/docs/en/api/messages/create), not the ChatGPT and Claude chat websites. API billing is separate from chat subscriptions.

```bash
git clone https://github.com/kavianpcx/model-overseer.git
cd model-overseer
```

In Bash, enter your API keys when prompted. This avoids putting them in shell history. Keep keys out of Git and out of the goal.

```bash
read -rsp 'OpenAI API key: ' OPENAI_API_KEY; echo
read -rsp 'Anthropic API key: ' ANTHROPIC_API_KEY; echo
export OPENAI_API_KEY ANTHROPIC_API_KEY
read -rp 'OpenAI model ID: ' OPENAI_MODEL
read -rp 'Claude model ID: ' ANTHROPIC_MODEL
export OPENAI_MODEL ANTHROPIC_MODEL
```

In PowerShell, set the same four environment variables in the current shell using your preferred secure method. Then run the same Python command (replace `python3` with `python` or `py -3` if needed):

```bash
python3 -m model_overseer --goal "Build a responsive HTML/CSS/JS timer that works offline, with Start, Pause and Reset. No external dependencies." --out ./timer
```

Use `--builder claude --out ./timer-claude` to swap roles. Use `--attempts 2` for a tighter per-stage limit. Startup, build, review, revision and approval events stream to stderr; stdout gets a JSON export summary. There is no mid-token interception: the review happens after each proposed change and before any files are written. If a necessary question remains unresolved, refine the goal and run again.

## Use as a Python library

Optionally install in a virtual environment using `python -m pip install .`. The library has no runtime dependencies outside Python's standard library. The source checkout works without installing anything.

```python
import os
from model_overseer import Anthropic, OpenAI, supervise

result = supervise(
    "Build an offline HTML timer with large keyboard-accessible controls.",
    builder=OpenAI(os.environ["OPENAI_MODEL"], os.environ["OPENAI_API_KEY"]),
    supervisor=Anthropic(os.environ["ANTHROPIC_MODEL"], os.environ["ANTHROPIC_API_KEY"]),
    on_event=lambda event: print(event),
)
print(list(result.files))  # read-only mapping; supervise() never writes files
```

## Boundaries

- The goal and staged file contents are sent to both providers as needed. Do not send secrets or private source unless you are authorized to share it with both. OpenAI response storage is disabled in the request, not a promise about provider logging or retention.
- No repo-wide filesystem access, shell tools, browser tools, dependency installation, Git push, or execution of generated code. Dependency and tool suggestions are advisory. A supervisor's approval is not a security guarantee, and does not mean tests ran.
- Four milestones, up to three attempts each by default (maximum five), and at most 25 API calls by default (41 at the maximum setting). Model errors, truncated output, and exhausted reviews stop without exporting. This version does not resume a failed run.
- Designed for small, benign application projects. Generated output is limited to 24 text files and 90 KB of total content.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The tests simulate both model providers at the transport boundary; they do not call paid APIs. They cover the CLI in both directions, revision, questions, multiple milestones, and blocked exports.

## راهنمای سریع فارسی

این پروژه متن‌بازه و کدش با مجوز MIT منتشر شده.

یه هدف مشخص بده. به‌صورت پیش‌فرض OpenAI می‌سازه و Claude هر مرحله رو بازبینی می‌کنه. برای برعکس‌کردن نقش‌ها، `--builder claude` رو بزن. برای استفاده، کلید API و شناسهٔ مدل هر دو سرویس لازمه. برنامه توی ترمینال پیشرفت کار رو نشون می‌ده و فقط بعد از تأیید آخر، فایل‌ها رو توی یک پوشهٔ جدید می‌ذاره. نصب ابزار و اجرای کد تولیدشده خودکار نیست؛ قبل از اجرا خودت خروجی رو مرور و تست کن.

MIT
