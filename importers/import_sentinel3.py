#!/usr/bin/env python3
"""Import the provider's native Sentinel-3 SLSTR L2 LST CSV and JSON delivery."""
from thermal_import import main

if __name__ == '__main__':
    raise SystemExit(main('sentinel3'))
