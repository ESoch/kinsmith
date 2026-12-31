"""The tests run thousands of commands in one process. Each would build the whole command line again, which takes
longer than most of them do, so here it is built once. Commands run as their own process still build it themselves."""

import functools

from kinsmith import cli

cli.parser = functools.lru_cache(maxsize=None)(cli.parser)
