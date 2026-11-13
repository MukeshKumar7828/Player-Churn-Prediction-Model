"""Error types that map to command-line exit codes."""


class ConfigError(Exception):
    """Invalid or unknown configuration; the run stops before any file is read."""

    exit_code = 2


class InputError(Exception):
    """Missing, unreadable or malformed input; the run stops with nothing downstream."""

    exit_code = 2
