# Changelog

All notable changes to this project are documented here.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Project scaffolding: package layout, config stubs, docs, test skeleton and CI workflows.
- Input validation before the dispatch solve: Pydantic checks on `config.yaml`, Pandera schemas for bid
  profiles, unit register and demand.
- Dispatch solution checks (`dispatch/checks.py`), run after every solve: physical limits, band and
  merit order, and price against part-used, full and unused bands.
