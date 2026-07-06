from typing import Any
from base_libs import *


class BaseValue:
    '''
    BaseValue
    基础张雪峰语言的值。
    '''
    callup_str = "变量类型"

    def __init__(self, value: Any, type_name: str = ""):
        self.main_value = value
        self.type_name = type_name

    def __call__(self, *args: Any, **kwds: Any) -> Any:
        return self.main_value

    def __repr__(self) -> str:
        return f"BaseValue({self.main_value!r}, type={self.type_name})"

    def __str__(self) -> str:
        return str(self.main_value)