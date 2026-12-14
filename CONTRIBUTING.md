# Contributing to CoopArena

Work in a fresh Python 3.11 or 3.12 virtual environment. Run these checks from the project root before submitting changes.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python -m eval.run_eval --seeds 2
```

Use a fixed seed to reproduce gameplay changes. Test new planner outputs against normalize_plan and check that the offline rule planner still works.

For a bug report, give the Python version, a minimal synthetic example, expected behavior and observed behavior. For a pull request, describe the change and include the test that would have caught the issue. Keep credentials, generated reports, logs and personal records out of submissions.
