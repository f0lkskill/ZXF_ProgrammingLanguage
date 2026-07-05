from base_libs import *
from keys.keys import *
from value.values import *

class MainExplainer:
    def __init__(self, file_path: str):
        self.global_values = {}
        self.file_path = file_path
        self.current_flags = []
        self.current_value_type = None
        self.current_value_name = ''
        
        with open(self.file_path, "r", encoding="utf-8") as f:
            self.code = f.readlines()
        self.explain_total()
    
    def explain_total(self):
        '''
        解释代码。
        '''
        for line in self.code:
            self.explain(line.strip())
            
    def explain(self, line: str):
        '''
        解释代码（单行）
        
        :param line: 代码行
        '''
        for word in line.split(' '):
            for key in key_list:
                if CREATING_VALUE in self.current_flags:
                    if GET_VALUE_NAME not in self.current_flags:
                        self.current_value_type = value_dict.get(word, None)
                        if self.current_value_type is None:
                            print('未知变量类型：'+word)
                            continue
                        print('当前变量类型：'+str(self.current_value_type))

                        # 已经获取到值名，状态切换为获取值名
                        self.current_flags.append(GET_VALUE_NAME)
                    else:
                        if STARTING_CREATE_VALUE not in self.current_flags:
                            self.current_value_name = word
                            self.current_flags.append(STARTING_CREATE_VALUE)
                            continue
                        # 已经获取到值名，状态切换为创建值
                        self.create_value(word)
                    
                if word == key.callup_str:
                    print('当前状态：'+key.get_flag())
                    self.current_flags.append(key.get_flag())
                    
        self.clean_all_memory()
        print(self.global_values)
                    
    def clean_all_memory(self):
        '''
        清理所有内存。
        '''
        self.current_flags.clear()
        self.current_value_type = None
        self.current_value_name = ''
        print('清理所有内存')
    
    def create_value(self, value):
        '''
        创建值。
        '''
        if self.current_value_type is None:
            print('未知变量类型：'+self.current_value_name)
            return
        self.global_values[self.current_value_name] = value
        print('创建值：'+self.current_value_name+'，类型：'+str(self.current_value_type))
            
if __name__ == "__main__":
    MainExplainer("test.zxf")
