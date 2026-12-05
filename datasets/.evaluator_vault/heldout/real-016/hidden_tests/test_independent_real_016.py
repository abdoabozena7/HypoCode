import black


def test_module_level_stacked_decorators_with_comments_stay_contiguous() -> None:
    source = (
        "@alpha\n"
        "# explain beta\n"
        "@beta\n"
        "# line one\n"
        "# line two\n"
        "@gamma(1)\n"
        "def compute(x):\n"
        "    return x + 1\n"
    )
    formatted = black.format_str(source, line_length=88)
    assert formatted == source
    black.assert_equivalent(source, formatted)
    black.assert_stable(source, formatted, line_length=88)


def test_class_method_decorators_with_interleaved_comments_preserve_method_spacing() -> None:
    source = (
        "class Service:\n"
        "\n"
        "    @classmethod\n"
        "    # note on cache\n"
        "    @cached\n"
        "    def first(cls):\n"
        "        return 1\n"
        "\n"
        "    # leading comment for second method\n"
        "    @staticmethod\n"
        "    # inner decorator comment\n"
        "    @traced\n"
        "    def second():\n"
        "        return 2\n"
    )
    formatted = black.format_str(source, line_length=88)
    assert formatted == source
    black.assert_equivalent(source, formatted)
    black.assert_stable(source, formatted, line_length=88)


def test_undecorated_function_after_comment_still_receives_top_level_blank_lines() -> None:
    raw = (
        "CONST = 42\n"
        "# note before statement\n"
        "OTHER = 99\n"
        "# comment right above undecorated def\n"
        "def plain_func():\n"
        "    return CONST\n"
    )
    formatted = black.format_str(raw, line_length=88)
    assert "\n\ndef plain_func():\n" in formatted
    black.assert_equivalent(raw, formatted)
    black.assert_stable(raw, formatted, line_length=88)
