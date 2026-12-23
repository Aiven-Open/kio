import pathlib

import pydantic


class BaseModel(
    pydantic.BaseModel,
    frozen=True,
): ...


def create_package(path: pathlib.Path) -> None:
    path.mkdir(exist_ok=True)
    (path / "__init__.py").touch(exist_ok=True)
