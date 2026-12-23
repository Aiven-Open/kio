from typing import TYPE_CHECKING
from typing import Protocol

__all__ = ("DataclassInstance",)


if TYPE_CHECKING:
    from _typeshed import DataclassInstance
else:

    class DataclassInstance(Protocol): ...
