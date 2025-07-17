# logtail

Stream logs in your terminal, filter them as they arrive, and see what is actually happening — standard library only.

[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Version](https://img.shields.io/badge/version-1.3.0-informational)](CHANGELOG.md)
[![Tests](https://img.shields.io/badge/tests-214%20passing-brightgreen)](tests/)

`logtail` reads JSON lines, syslog, Apache access logs and plain text in one
pass. It normalises the level spelling, pulls out a timestamp when one exists,
keeps counters per level and per minute, ranks the messages that repeat, and
survives a rotated file without losing lines. Everything is bounded: a million
line tail uses the same memory as a thousand line one.

