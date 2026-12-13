PYTHON ?= python3
export RUNTIME_APP

.PHONY: build mac-test demo test test-swift test-python mobile-build mobile-test-phone mobile-test-pad

build:
	bash tools/build.sh

mac-test:
	bash tools/build.sh --mac-test

demo: build
	open "dist/智了 Preview.app" --args --demo

test: test-swift test-python

test-swift:
	swift test

test-python:
	$(PYTHON) -m unittest discover -s Backend/Tests -p 'test_*.py' -v

mobile-build:
	tools/mobile-build.sh

mobile-test-phone:
	tools/mobile-test.sh phone -test-timeouts-enabled YES -default-test-execution-time-allowance 240 -maximum-test-execution-time-allowance 300

mobile-test-pad:
	tools/mobile-test.sh pad -test-timeouts-enabled YES -default-test-execution-time-allowance 240 -maximum-test-execution-time-allowance 300
