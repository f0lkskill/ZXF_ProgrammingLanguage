from typing import Any
from base_libs import *


class BaseValue:
    '''
    BaseValue
    基础张雪峰语言的值。
    '''
    callup_str = "变量类型"
    
    def __init__(self, value):
        self.main_value = value
        
    def __call__(self, *args: Any, **kwds: Any) -> Any:
        return self.main_value