PYTHON ?= python3

.PHONY: build demo test test-swift test-python

build:
	bash tools/build.sh

demo: build
	open "dist/智了 Preview.app" --args --demo

test: test-swift test-python

test-swift:
	swift test

test-python:
	$(PYTHON) -m unittest discover -s Backend/Tests -p 'test_*.py' -v
