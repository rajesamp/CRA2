# CRA2 contributor instructions

## Product copy

- State the audience and task for each surface you change. Keep README walkthroughs, test pull requests and operator commands out of sign-in and Welcome feature descriptions. A worked example belongs in clearly labeled help where the reader can use it.
- Describe the supported change, what the reviewer can inspect and any limits. Verify timing settings in `week2/dry_run.py`, source coverage in `week2/pr_citations.py` and output in `week2/pr_chat.py`. Distinguish synthetic evidence from live data and planned work from available features.
- Trace shared copy from `week2/welcome.py` through `week2/landing.py` and `week2/app.py`. Check both public routes and the signed-in Welcome tab. Review the rendered text for clarity and access before publishing.
- Test the claim and the audience boundary. Exercise a valid description and a bad example with a different PR number. Avoid tests that simply require the sentence you wrote. Keep legitimate chat commands working in their own tests.
- Quote the changed text in the review. Record which pages were tested locally and which revisions were verified live. A public deployment does not update the protected workspace.
