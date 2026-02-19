# Changelog

All notable changes to this project are documented here.

## [1.3.0] - 2026-02-19

- feat(render): add render_top
- feat(render): add render_timeline
- feat(render): add render_report
- feat(render): add render_json
- feat(render): add render_lines_block
- feat(render): add render_level_legend
- feat(render): add level_breakdown
- test: extend render suite

## [1.2.0] - 2026-01-20

- feat(parsing): add extract_message
- feat(parsing): add detect_format
- feat(parsing): add parse_line
- feat(parsing): add parse_lines
- test: extend parsing suite
- test: cover iso
- test: cover DetectFormatTests
- test: cover TimestampTests

## [1.1.0] - 2025-12-17

- feat(levels): add is_known
- feat(levels): add severity
- feat(levels): add canonical
- feat(levels): add at_least
- feat(levels): add at_most
- feat(levels): add parse_threshold
- feat(levels): add parse_level_set
- feat(levels): add parse_threshold_spec

## [1.0.0] - 2025-11-04

- feat(filters): add parse_field_filter
- feat(filters): add FilterSummary
- test: extend filters suite
- test: cover record
- test: cover LevelFilterTests
- test: cover RegexFilterTests
- test: cover TimeWindowTests
- test: cover FieldFilterTests

## [0.9.0] - 2025-10-07

- feat(config): add ConfigError
- feat(config): add Config
- feat(config): add config_path
- feat(config): extend config.py
- feat(config): extend config.py
- feat(config): extend config.py
- feat(config): extend config.py
- feat(config): extend config.py

## [0.8.0] - 2025-09-09

- feat(cli): extend cli.py
- feat(cli): add build_parser
- feat(cli): add resolve_config
- feat(cli): add chain_for
- feat(cli): add palette_for
- feat(cli): add iter_lines
- feat(cli): add iter_records
- feat(cli): add collect

## [0.7.0] - 2025-08-05

- docs: expand how the pieces fit
- docs: expand license
- chore: add MIT license
- chore: add .gitignore
- build: set up pyproject.toml
- feat(init): add __init__.py
- test: extend __init__ suite
- feat(aggregate): add aggregate.py
