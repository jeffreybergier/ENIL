#!/usr/bin/env python3
"""Build the offline icon-scale harness. No deployment or production data.

Set ARCHS to select architectures (default: every macOS arch the Makefile
declares; the Tiger runner wants ARCHS=ppc). The harness prints one
PASS/FAIL line per check and exits nonzero on failure; run the built binary
on an explicitly authorized test Mac. The scale-2.0 paths are pure
rasterization math and run headless without a HiDPI screen.
"""
import pathlib, re, subprocess
root=pathlib.Path(__file__).resolve().parents[2]
makefile=(root/'source/macOS/Makefile').read_text().replace('\\\n',' ')
sources=re.search(r'^GROUP_ui_SOURCES = (.*)$',makefile,re.M).group(1).split()
sources.remove('main.m')
sources.append(str(root/'source/tests/icon_mac_test.m'))
subprocess.run(['make','-C',str(root/'source/macOS'),'release',
    'BUILD_ROOT='+str(root/'build/tests/icon-native'),
    'GROUP_ui_SOURCES='+' '.join(sources)],check=True)
