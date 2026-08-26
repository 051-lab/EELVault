# Shared pytest configuration for the EELVault toolchain.

import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "device: mark a test as requiring a connected Android device with ADB "
        "(these tests are skipped on CI and when no device is present)",
    )