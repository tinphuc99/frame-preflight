# Contributing

For bugs, include the Python version, operating system, command, expected/actual output, and a minimal synthetic fixture if possible. Remove private paths and production assets before sharing anything.

For changes, include a unit test that exercises the behavior and update README examples when output or arguments change. Run `python -m unittest discover -s tests -v` before opening a pull request. Prefer standard-library changes and preserve read-only behavior.
