from keys.base_key import *


class Zhang(BaseKey):
    '''
    Zhang
    这是用于生成变量的关键词，用于首位。
    '''
    callup_str = "张雪峰"
    action_flag = CREATING_VALUE

    def __init__(self):
        pass

    @staticmethod
    def get_flag():  # type: ignore
        '''主运行函数。'''
        return CREATING_VALUE