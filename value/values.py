from value.base_value import BaseValue


CLASS_FLAG = "LEI"


class ZhangValue(BaseValue):
    '''张雪峰语言的值对象。'''
    pass


LIST_FLAG = "ZHIYUANBIAO"

value_dict = {
    '说过': str,
    '高数': int,
    '金融': float,
    '逻辑': bool,
    '起草': CLASS_FLAG,
    '志愿表': LIST_FLAG,
}

# 把中文关键词映射到布尔常量
bool_literals = {
    '真': True,
    '假': False,
    'True': True,
    'False': False,
}


def parse_literal(raw: str, py_type):
    '''根据类型把文本解析为 Python 对象。解析失败时抛出 ValueError。'''
    if py_type is str:
        return raw
    if py_type is int:
        text = raw.strip()
        # 允许小数形式的整数（例如 3.0）
        try:
            return int(text)
        except ValueError:
            return int(float(text))
    if py_type is float:
        return float(raw.strip())
    if py_type is bool:
        if raw in bool_literals:
            return bool_literals[raw]
        lowered = raw.strip().lower()
        if lowered in ('true', '1', 'yes'):
            return True
        if lowered in ('false', '0', 'no'):
            return False
        raise ValueError(f"无法将 {raw!r} 解析为逻辑值")
    # 自定义类型（类、函数等）保留原始值
    return raw