from base_libs import *


class BaseKey:
    '''
    BaseKey
    基础张雪峰语言的关键词。
    '''
    callup_str = "张雪峰"
    
    def __init__(self):
        pass
    
    @staticmethod
    def get_flag():
        '''
        主运行函数。
        '''
        return UNKNOWN