import app


def test_app_package_has_version() -> None:
    """Verify that the app package has the correct version."""
    assert app.__version__ == "0.1.0"
