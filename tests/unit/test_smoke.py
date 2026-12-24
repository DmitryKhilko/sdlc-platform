def test_platform_package_is_importable():
    """Проверяет возможность импорта основного пакета платформы."""

    import sdlc_platform

    assert sdlc_platform is not None
