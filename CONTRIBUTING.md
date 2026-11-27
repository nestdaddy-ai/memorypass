# Contributing to memorypass

Thanks for helping. Small, focused pull requests are the easiest to review and merge.

## Start here
- New to the project? Pick an issue labelled [good first issue](https://github.com/nestdaddy-ai/memorypass/labels/good%20first%20issue) and comment that you're taking it.
- Questions, ideas or "how do I...": open a [Discussion](https://github.com/nestdaddy-ai/memorypass/discussions).
- Found a bug: open an issue with the command you ran, what you expected and what happened.

## Set up
```console
git clone https://github.com/nestdaddy-ai/memorypass.git
cd memorypass
pip install -e ".[test]"
pytest
```

## Pull requests
- One change per pull request, with a test for it.
- Run `pytest` (and `ruff check src tests` if you have ruff) before pushing; CI runs on Linux, macOS and Windows.
- Never commit real chat exports, tokens or personal data. Use small made-up fixtures.

We aim to reply to every issue and pull request within a few days.
