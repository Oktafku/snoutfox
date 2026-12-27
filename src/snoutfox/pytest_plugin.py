"""pytest plugin: `@pytest.mark.req("REQ-1", "REQ-2")` links a test to requirements.

The IDs are written to the JUnit XML as <property name="req" value="..."/> (run pytest with --junitxml).
"""

import pytest


def pytest_configure(config):
    config.addinivalue_line("markers", "req(*ids): requirement IDs this test verifies")


@pytest.hookimpl(hookwrapper=True)  # a wrapper starts before the hooks that skip a test, and those end the set-up
def pytest_runtest_setup(item):
    for marker in item.iter_markers("req"):
        for rid in marker.args:
            item.user_properties.append(("req", str(rid)))
    yield
