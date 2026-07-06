from base_libs import *


class BaseKey:
    '''
    BaseKey
    基础张雪峰语言的关键词。
    '''
    callup_str = "张雪峰"
    # 该关键字触发的动作（flags 中的常量），解析器会据此进入相应分支
    action_flag = UNKNOWN

    def __init__(self):
        pass

    @staticmethod
    def get_flag():
        '''主运行函数。'''
        return UNKNOWN