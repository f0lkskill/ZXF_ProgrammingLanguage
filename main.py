from base_libs import *
from keys.keys import key_list
from keys.flags import *
import argparse
import sys

from value.values import value_dict, parse_literal, bool_literals, CLASS_FLAG, LIST_FLAG
from value.base_value import BaseValue


class ZhangSyntaxError(SyntaxError):
    '''张雪峰语言语法错误。'''

    def __init__(self, message, line_no=None, line=None):
        loc = ""
        if line_no is not None:
            loc = f"第 {line_no} 行"
        if line:
            loc = (loc + " " if loc else "") + f"“{line.strip()}”"
        super().__init__(f"[{loc}] {message}" if loc else message)
        self.line_no = line_no
        self.line = line


# ---- 动词/关键字常量
_STATEMENT_VERBS = {
    '是': 'declare',
    '三口一个': 'assign',
    '吃掉': 'assign',
    '为': 'assign',
    '含有': 'func_body',
    '回家种地': 'return',
}

_TYPE_KEYWORDS = set(value_dict.keys())

def _split_statement(line: str) -> list[str]:
    '''按空格拆分语句；不再对 token 做内部切分。'''
    return [t for t in line.strip().split() if t]


class FunctionBody:
    '''函数体对象：保存函数语句行与返回值。'''

    def __init__(self, name: str):
        self.name = name
        self.statements: list[str] = []  # 原始语句文本（预处理后）
        self.return_value: str | None = None  # return 字面量/变量名

    def __repr__(self) -> str:
        return f"Function({self.name}, body_lines={len(self.statements)}, return={self.return_value})"


class ClassObject:
    '''类对象：保存成员变量字典。'''

    def __init__(self, name: str):
        self.name = name
        self.members: dict[str, BaseValue] = {}

    def __repr__(self) -> str:
        return f"Class({self.name}, members={list(self.members.keys())})"


class MainExplainer:
    def __init__(self, file_path: str, verbose: bool = True):
        # 运行时存储
        self.global_values: dict[str, BaseValue] = {}   # 普通全局变量
        self.global_classes: dict[str, ClassObject] = {}  # 类对象
        self.global_functions: dict[str, FunctionBody] = {}  # 函数定义
        self.global_conditions: dict[str, dict] = {}
        self._active_cond_names: list[str] = []
        self.global_loops: dict[str, dict] = {}
        self._active_loop_names: list[str] = []

        self.file_path = file_path
        self.verbose = verbose

        # 构建关键字查找表
        self._keyword_map: dict[str, object] = {
            k.callup_str: k for k in key_list
        }
        self._verb_map = dict(_STATEMENT_VERBS)

        with open(self.file_path, "r", encoding="utf-8") as f:
            self.raw_code = f.readlines()

        # 读取原始代码
        self.explain_total()

    # ============================================================
    # 两阶段执行：预处理 → 实际执行
    # ============================================================

    def explain_total(self):
        '''主入口：执行整个文件。'''
        # 阶段 0：行分割
        lines: list[tuple[int, str]] = []
        for idx, raw in enumerate(self.raw_code, start=1):
            text = raw.strip()
            if text:
                lines.append((idx, text))

        # 阶段 1：预处理 —— 把所有 `X 的 Y` 形式的类成员访问展开为实际值
        # 同时也在此阶段完成函数/类声明的定义收集（两遍处理）
        preprocessed = self._preprocess(lines)

        # 阶段 2：实际执行
        for line_no, text in preprocessed:
            try:
                self._execute_line(text, line_no, inside_function=False)
            except ZhangSyntaxError as e:
                print(f"[red]{e}[/red]")
            except _ReturnSignal as ret:
                # 顶层 return 视为错误
                print(f"[red]第 {line_no} 行：`回家种地` 只能出现在函数体内[/red]")
            except Exception as e:  # noqa: BLE001
                print(f"[red]第 {line_no} 行运行时错误：{e}[/red]")

        # 执行末尾：flush 所有挂起的判断结构
        while self._active_cond_names:
            self._flush_pending_conditions(-1, "(文件末尾)", False, None)

        if self.verbose:
            print("[green]================ 执行完毕 ================[/green]")
            print(f"[green]全局变量：[/green]{self.global_values}")
            print(f"[green]全局类  ：[/green]{self.global_classes}")
            print(f"[green]全局函数：[/green]{self.global_functions}")
            print(f"[green]判断结构：[/green]{self.global_conditions}")
            print(f"[green]循环结构：[/green]{self.global_loops}")

    # ============================================================
    # 预处理阶段
    # ============================================================

    def _preprocess(self, lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
        '''
        预处理阶段：
          1) 收集函数/类声明（确保后续展开能找到成员）
          2) 把所有类成员访问 `<类名> 的 <成员名>` 替换成实际值文本
          3) 注释整行忽略
        '''
        # 第一步：类与函数声明收集 —— 只处理 `张雪峰 起草 X` 与 `张雪峰 构造 X` 以及成员加入
        # 先建立类和函数的骨架，再进行成员赋值，再做字符串替换
        processed: list[tuple[int, str]] = []

        # 先扫描：先识别所有类/函数（两次遍历是简单但有效的方案）
        # 第一遍：建立类与函数对象
        class_names: set[str] = set()
        function_names: set[str] = set()

        # 第一遍：收集类与函数声明名
        first_pass_values: dict[str, BaseValue] = {}  # 预处理阶段也维护普通变量，以便替换
        first_pass_classes: dict[str, ClassObject] = {}

        # 第一遍：类声明、普通变量声明、类成员赋值
        for line_no, text in lines:
            tokens = _split_statement(text)
            if not tokens:
                continue
            # 注释
            if tokens[0] == '没有人逼着你':
                continue
            if tokens[0] == '张雪峰' and len(tokens) >= 3:
                action = tokens[1]
                name = tokens[2]
                if action == '起草':
                    first_pass_classes[name] = ClassObject(name)
                    class_names.add(name)
                elif action in _TYPE_KEYWORDS:
                    # 张雪峰 <类型> <变量名> [是] <值...>
                    rest = tokens[3:]
                    if rest and rest[0] == '是':
                        rest = rest[1:]
                    if not rest:
                        continue
                    py_type = value_dict[action]
                    if py_type is CLASS_FLAG:
                        continue
                    if len(rest) == 1 and rest[0] in first_pass_values:
                        src = first_pass_values[rest[0]]
                        try:
                            coerced = parse_literal(str(src.main_value), py_type)
                        except ValueError:
                            continue
                        first_pass_values[name] = BaseValue(coerced, type_name=action)
                    else:
                        raw_value = " ".join(rest) if py_type is str else rest[0]
                        try:
                            parsed = parse_literal(raw_value, py_type)
                        except ValueError:
                            continue
                        first_pass_values[name] = BaseValue(parsed, type_name=action)

        # 第二遍：类成员赋值（"类名 吃掉 变量名"把变量加入类成员）
        for line_no, text in lines:
            tokens = _split_statement(text)
            if len(tokens) >= 3 and tokens[0] in first_pass_classes and tokens[1] == '吃掉':
                cls = first_pass_classes[tokens[0]]
                member_name = tokens[2]
                if member_name in first_pass_values:
                    cls.members[member_name] = first_pass_values[member_name]
                else:
                    # 当作字面量字符串
                    cls.members[member_name] = BaseValue(member_name, type_name='说过')

        # 第三遍：展开 "X 的 Y" 形式的类成员访问
        result: list[tuple[int, str]] = []
        for line_no, text in lines:
            tokens = _split_statement(text)
            if not tokens:
                continue
            # 注释整行丢弃
            if tokens[0] == '没有人逼着你':
                continue

            # 扫描 token：如果第 i 个是类名且 i+1 是 "的"，把这 3 个 token 替换成成员值文本
            new_tokens: list[str] = []
            i = 0
            while i < len(tokens):
                if (i + 2 < len(tokens)
                        and tokens[i] in first_pass_classes
                        and tokens[i + 1] == '的'):
                    cls = first_pass_classes[tokens[i]]
                    member_name = tokens[i + 2]
                    if member_name in cls.members:
                        new_tokens.append(str(cls.members[member_name].main_value))
                        i += 3
                        continue
                    # 如果类中没有这个成员，保留原样
                new_tokens.append(tokens[i])
                i += 1

            new_text = " ".join(new_tokens)
            result.append((line_no, new_text))

        return result

    # ============================================================
    # 实际执行阶段
    # ============================================================

    def _execute_line(self, text: str, line_no: int, inside_function: bool, func_name: str | None = None):
        '''执行单行（预处理后）文本。'''
        tokens = _split_statement(text)
        if not tokens:
            return

        head = tokens[0]

        # 注释："~" 直接直接跳过
        if head == '~':
            return

        # 如果在函数体内，处理 "回家种地 <值>" 作为 return
        if inside_function and head == '回家种地':
            value_text = " ".join(tokens[1:]) if len(tokens) > 1 else ""
            raise _ReturnSignal(value_text)

        # === 循环结构（跑步机）分支收集 ===
        if self._active_loop_names and len(tokens) >= 2 and tokens[1] == '跑':
            loop_name = tokens[0]
            if loop_name in self._active_loop_names and loop_name in self.global_loops:
                body_text = " ".join(tokens[2:])
                self.global_loops[loop_name]['body'].append(body_text)
                if self.verbose:
                    print(f"[green]循环 {loop_name} 跑 分支收集：{body_text!r}[/green]")
                return

        # === 判断结构（思索）分支收集 ===
        # 如果有活跃的控制结构，且当前行是 `<结构名> 稳了/凉了 ...` → 收集分支
        if self._active_cond_names and len(tokens) >= 2 and tokens[1] in ('稳了', '凉了'):
            cond_name = tokens[0]
            if cond_name in self._active_cond_names and cond_name in self.global_conditions:
                body_text = " ".join(tokens[2:])
                if tokens[1] == '稳了':
                    self.global_conditions[cond_name]['true_branch'].append(body_text)
                else:
                    self.global_conditions[cond_name]['false_branch'].append(body_text)
                if self.verbose:
                    print(f"[green]结构 {cond_name} {'稳了' if tokens[1] == '稳了' else '凉了'} 分支收集：{body_text!r}[/green]")
                return

        # === 当前行不是结构分支 → 先执行挂起的控制结构 ===
        if self._active_loop_names or self._active_cond_names:
            self._flush_all_pending(line_no, text, inside_function, func_name)

        # 以 "张雪峰" 开头的动作语句
        if head == '张雪峰' and len(tokens) >= 2:
            self._parse_zhangxuefeng_action(tokens, line_no, text, inside_function, func_name)
            return

        # 输出语句
        if head in ('输出', '说'):
            self._parse_print(tokens, line_no, text, inside_function, func_name)
            return

        # 填志愿（input）内置函数
        if head == '填志愿':
            rest_tokens = tokens[1:]
            if not rest_tokens:
                raise ZhangSyntaxError("`填志愿` 需要至少一个变量名", line_no, text)
            prompt = ""
            var_name = rest_tokens[-1]
            if len(rest_tokens) >= 2:
                prompt = " ".join(rest_tokens[:-1]) + " "
            try:
                user_input = input(prompt)
            except EOFError:
                user_input = ""
            self.global_values[var_name] = BaseValue(user_input, type_name='说过')
            if self.verbose:
                print(f"[green]填志愿：{var_name}={user_input!r}[/green]")
            return

        # 思索：定义判断结构
        if head == '思索' and len(tokens) >= 5:
            self._define_condition(tokens, line_no, text)
            return

        # 跑步机：定义循环
        # 跑步机 <循环名> <条件...>
        if head == '跑步机' and len(tokens) >= 3:
            self._define_loop(tokens, line_no, text)
            return

        # 猝死：销毁对象
        if head == '猝死' and len(tokens) >= 2:
            self._destroy_object(tokens[1], line_no, text)
            return

        # 动身：手动触发
        if head == '动身' and len(tokens) >= 2:
            self._trigger_condition(tokens[1], line_no, text, inside_function, func_name)
            return

        # 数组操作：<数组名> 第 <索引> → 输出元素值
        #           <数组名> 插入 <位置> <元素值>
        #           <数组名> 填错了 第 <位置> → 删除指定位置
        #           <数组名> 填错了 <值> → 删除所有值为该值的元素
        if len(tokens) >= 3 and tokens[0] in self.global_values:
            maybe_list = self.global_values[tokens[0]].main_value
            if isinstance(maybe_list, list):
                self._handle_array_op(tokens, line_no, text, inside_function, func_name)
                return

        # 函数调用：马拉松 <函数名>
        if head == '马拉松' and len(tokens) >= 2:
            target = tokens[1]
            if inside_function and func_name is not None:
                # 函数内部调用其他函数
                pass
            self._call_function(target, line_no, text)
            return

        # 函数体语句收集：<函数名> 含有 <内容...>（仅在非函数体内生效）
        if len(tokens) >= 3 and tokens[1] == '含有' and tokens[0] in self.global_functions:
            if inside_function:
                # 在函数体内不允许定义/添加函数
                raise ZhangSyntaxError("函数内部不能再添加函数体", line_no, text)
            self._collect_function_body(tokens[0], tokens[2:], line_no, text)
            return

        # 其他：赋值或输出
        verb_idx = self._find_first_verb(tokens)
        if verb_idx is None:
            # 单变量输出
            if len(tokens) == 1 and (tokens[0] in self.global_values or tokens[0] in self.global_classes):
                if tokens[0] in self.global_values:
                    print(str(self.global_values[tokens[0]].main_value))
                else:
                    print(repr(self.global_classes[tokens[0]]))
                return
            raise ZhangSyntaxError("无法识别的语句", line_no, text)

        verb = tokens[verb_idx]
        action = self._verb_map[verb]
        if action == 'declare':
            raise ZhangSyntaxError("变量声明必须以 `张雪峰` 为前缀", line_no, text)
        if action == 'assign':
            self._parse_assign(tokens, verb_idx, line_no, text)
            return
        raise ZhangSyntaxError(f"未知动词：{verb}", line_no, text)

    # ------------------------------------------------------------
    # 动作解析：以 "张雪峰 <动作>" 开头的语句
    # ------------------------------------------------------------

    def _parse_zhangxuefeng_action(
        self, tokens: list[str], line_no: int, text: str,
        inside_function: bool, func_name: str | None,
    ):
        if len(tokens) < 2:
            raise ZhangSyntaxError(
                "`张雪峰` 语句格式错误", line_no, text)
        action = tokens[1]

        # 输出：`张雪峰 说 <内容...>`（"说" 不是类型，内容从 tokens[2] 开始）
        if action == '说':
            content_tokens = tokens[2:]
            if not content_tokens:
                if self.verbose:
                    print(f"[yellow]第 {line_no} 行：`张雪峰 说` 缺少输出内容[/yellow]")
                return
            outs = []
            for t in content_tokens:
                if t in self.global_values:
                    outs.append(str(self.global_values[t].main_value))
                else:
                    outs.append(t)
            print(" ".join(outs))
            return

        # 其余动作（起草/构造/类型声明）需要至少 3 个 token
        if len(tokens) < 3:
            raise ZhangSyntaxError(
                "`张雪峰` 语句格式错误，应为 `张雪峰 <动作/类型> <名称> ...`", line_no, text)
        name = tokens[2]
        rest = tokens[3:]

        # 类声明
        if action == '起草':
            if inside_function:
                raise ZhangSyntaxError("函数内部不能声明类", line_no, text)
            if name in self.global_classes:
                if self.verbose:
                    print(f"[yellow]类 {name} 已存在，重新声明[/yellow]")
            self.global_classes[name] = ClassObject(name)
            if self.verbose:
                print(f"[green]声明类：{name}[/green]")
            return

        # 函数声明
        if action == '构造':
            if inside_function:
                raise ZhangSyntaxError("函数内部不能再定义函数", line_no, text)
            if name in self.global_functions:
                if self.verbose:
                    print(f"[yellow]函数 {name} 已存在，重新声明[/yellow]")
            self.global_functions[name] = FunctionBody(name)
            if self.verbose:
                print(f"[green]声明函数：{name}[/green]")
            return

        # 普通值类型声明
        if action in _TYPE_KEYWORDS:
            py_type = value_dict[action]

            # 处理"是"
            if rest and rest[0] == '是':
                rest = rest[1:]

            if py_type is CLASS_FLAG:
                raise ZhangSyntaxError(
                    f"声明类请使用 `张雪峰 起草 {name}`", line_no, text)

            if py_type is LIST_FLAG:
                result_list = self._parse_list_value(rest, line_no, text)
                self.global_values[name] = BaseValue(result_list, type_name='志愿表')
                if self.verbose:
                    print(f"[green]创建志愿表：{name}={result_list!r}[/green]")
                return

            if not rest:
                raise ZhangSyntaxError(f"声明语句缺少值（{action} 类型需要字面量或变量）", line_no, text)

            # 先通过通用表达式求值（支持填志愿、马拉松、类成员访问、变量引用）
            raw_value = self._eval_expression(rest, line_no, text)

            # 按目标类型做转换（str 直接使用原值，其他类型需要 coerce）
            if py_type is str:
                parsed = str(raw_value)
            else:
                try:
                    parsed = parse_literal(str(raw_value), py_type)
                except ValueError as e:
                    raise ZhangSyntaxError(str(e), line_no, text) from e

            self.global_values[name] = BaseValue(parsed, type_name=action)
            if self.verbose:
                print(f"[green]创建值：{name}={parsed!r}，类型：{py_type}[/green]")
            return

        raise ZhangSyntaxError(f"未知动作/类型：{action}", line_no, text)

    def _parse_list_value(self, tokens: list[str], line_no: int, text: str) -> list:
        '''解析数组元素（支持逗号分隔、空格分隔；每个元素支持填志愿/马拉松/类成员访问/变量引用）。'''
        if not tokens:
            return []
        import re as _re
        combined = " ".join(tokens)
        parts = [p.strip() for p in _re.split(r'[,，、;；\s]+', combined) if p.strip()]
        result = []
        for part in parts:
            sub_tokens = [part]
            value = self._eval_expression(sub_tokens, line_no, text)
            result.append(value)
        return result

    def _eval_expression(self, tokens: list[str], line_no: int, text: str):
        '''通用右值表达式求值。按优先级：
        1) 填志愿 [提示文本]  →  input()
        2) 马拉松 函数名      →  调用函数取 return 值
        3) 类名 的 成员名     →  类成员访问
        4) 变量名             →  变量值
        5) 字面量             →  自动类型推断（int/float/bool/str）
        '''
        if not tokens:
            raise ZhangSyntaxError("表达式为空", line_no, text)

        head = tokens[0]

        # 填志愿 [提示文本] → input()
        if head == '填志愿':
            prompt = " ".join(tokens[1:]) if len(tokens) > 1 else ""
            if prompt:
                prompt += " "
            try:
                user_input = input(prompt)
            except EOFError:
                user_input = ""
            if self.verbose:
                print(f"[green]填志愿（表达式）：{user_input!r}[/green]")
            return user_input

        # 马拉松 函数名 → 调用函数取 return 值
        if head == '马拉松' and len(tokens) >= 2:
            return self._call_function_return_value(tokens[1], line_no, text)

        # 类名 的 成员名
        if len(tokens) >= 3 and tokens[1] == '的' and tokens[0] in self.global_classes:
            cls = self.global_classes[tokens[0]]
            member_name = tokens[2]
            if member_name in cls.members:
                return cls.members[member_name].main_value
            raise ZhangSyntaxError(
                f"类 {tokens[0]!r} 没有成员 {member_name!r}", line_no, text)

        # 变量名
        if len(tokens) == 1 and tokens[0] in self.global_values:
            return self.global_values[tokens[0]].main_value

        # 算术表达式：<左> 加/减/乘/除以 <右>（左递归：支持 `a 加 b 乘 c` 按左到右）
        _ARITH_OPS = {'加': '+', '减': '-', '乘': '*', '除以': '/'}
        if len(tokens) >= 3:
            # 扫描第一个算术运算符位置
            for op_idx in range(1, len(tokens) - 1):
                if tokens[op_idx] in _ARITH_OPS:
                    left_tokens = tokens[:op_idx]
                    right_tokens = tokens[op_idx + 1:]
                    left_val = self._eval_expression(left_tokens, line_no, text)
                    right_val = self._eval_expression(right_tokens, line_no, text)
                    try:
                        a = float(left_val) if not isinstance(left_val, bool) else left_val
                        b = float(right_val) if not isinstance(right_val, bool) else right_val
                    except (ValueError, TypeError):
                        raise ZhangSyntaxError(
                            f"算术运算需要数字，但得到 {left_val!r} 和 {right_val!r}",
                            line_no, text)
                    op = tokens[op_idx]
                    if op == '加':
                        result = a + b
                    elif op == '减':
                        result = a - b
                    elif op == '乘':
                        result = a * b
                    elif op == '除以':
                        if b == 0:
                            raise ZhangSyntaxError("除以零", line_no, text)
                        result = a / b
                    # 如果两侧都是整数，结果也保持整数
                    if isinstance(left_val, (int)) and isinstance(right_val, (int)) \
                            and not isinstance(left_val, bool) and not isinstance(right_val, bool) \
                            and op in ('加', '减', '乘'):
                        return int(result) # type: ignore
                    if result == int(result): # type: ignore
                        return int(result) # type: ignore
                    return result # type: ignore

        # 字面量 → 自动类型推断
        combined = " ".join(tokens) if len(tokens) > 1 else tokens[0]
        # int
        try:
            if '.' not in combined:
                return int(combined)
        except (ValueError, TypeError):
            pass
        # float
        try:
            return float(combined)
        except (ValueError, TypeError):
            pass
        # bool
        if combined in bool_literals:
            return bool_literals[combined]
        # 默认 str
        return combined

    def _call_function_return_value(self, func_name: str, line_no: int, text: str):
        '''调用函数并取 return 值（不打印，只返回结果）。'''
        if func_name not in self.global_functions:
            raise ZhangSyntaxError(f"函数 {func_name!r} 未声明", line_no, text)
        func = self.global_functions[func_name]
        old_verbose = self.verbose
        self.verbose = False
        return_value: str | None = None
        try:
            try:
                for stmt in func.statements:
                    self._execute_line(stmt, line_no, inside_function=True, func_name=func_name)
            except _ReturnSignal as ret:
                return_value = ret.value
            if return_value is None:
                return_value = func.return_value
        finally:
            self.verbose = old_verbose
        if return_value is None:
            return ""
        # 对 return 值做变量展开
        tokens_ret = _split_statement(return_value) if isinstance(return_value, str) else [str(return_value)]
        outs = []
        for t in tokens_ret:
            if t in self.global_values:
                outs.append(str(self.global_values[t].main_value))
            else:
                outs.append(t)
        return " ".join(outs)

    # ------------------------------------------------------------
    # 赋值与类成员赋值
    # ------------------------------------------------------------

    def _parse_assign(
        self, tokens: list[str], verb_idx: int, line_no: int, text: str,
    ):
        '''赋值语句：<变量名或类名> <动词> <值或变量名>。
        - 如果左值是普通变量名 -> 普通赋值
        - 如果左值是类名且动词是 "吃掉" -> 把变量加入该类的成员字典
        '''
        name = " ".join(tokens[:verb_idx]) if verb_idx > 1 else tokens[0]
        verb = tokens[verb_idx]
        rest = tokens[verb_idx + 1:]
        if not rest:
            raise ZhangSyntaxError("赋值语句缺少右值", line_no, text)

        # 类成员赋值：类名 吃掉 变量名（把变量作为类成员存入）
        if verb == '吃掉' and name in self.global_classes:
            cls = self.global_classes[name]
            for member in rest:
                if member in self.global_values:
                    cls.members[member] = self.global_values[member]
                else:
                    # 当作字面量字符串
                    cls.members[member] = BaseValue(member, type_name='说过')
            if self.verbose:
                print(f"[green]类成员：{name}.members += {rest}[/green]")
            return

        # 普通变量赋值
        if name not in self.global_values:
            # 自动创建为 str 类型
            type_name = '说过'
            py_type = str
            if self.verbose:
                print(f"[yellow]变量 {name!r} 未声明，按 str 类型自动创建[/yellow]")
        else:
            old = self.global_values[name]
            type_name = old.type_name
            py_type = value_dict.get(type_name, str)

        if py_type is CLASS_FLAG:
            self.global_values[name] = BaseValue(" ".join(rest), type_name=type_name)
            return

        if py_type is LIST_FLAG:
            new_list = self._parse_list_value(rest, line_no, text)
            self.global_values[name] = BaseValue(new_list, type_name='志愿表')
            if self.verbose:
                print(f"[green]赋值（志愿表）：{name} = {new_list!r}[/green]")
            return

        # 通用右值表达式求值（支持填志愿、马拉松、类成员访问、变量引用）
        raw_value = self._eval_expression(rest, line_no, text)
        if py_type is str:
            parsed = str(raw_value)
        else:
            try:
                parsed = parse_literal(str(raw_value), py_type)
            except ValueError as e:
                raise ZhangSyntaxError(str(e), line_no, text) from e
        self.global_values[name] = BaseValue(parsed, type_name=type_name)
        if self.verbose:
            print(f"[green]赋值：{name} = {parsed!r}[/green]")

    def _parse_print(
        self, tokens: list[str], line_no: int, text: str,
        inside_function: bool, func_name: str | None,
    ):
        '''输出语句：输出/说 <内容...>。变量名自动展开。'''
        parts = tokens[1:]
        if not parts:
            return
        outs = []
        for t in parts:
            if t in self.global_values:
                outs.append(str(self.global_values[t].main_value))
            else:
                outs.append(t)
        print(" ".join(outs))

    # ------------------------------------------------------------
    # 判断结构（思索）
    # ------------------------------------------------------------

    _CMP_OP_MAP = {
        '等于': lambda a, b: a == b,
        '等于说': lambda a, b: a == b,
        '是': lambda a, b: a == b,
        '不等于': lambda a, b: a != b,
        '不是': lambda a, b: a != b,
        '大于': lambda a, b: a > b,
        '小于': lambda a, b: a < b,
        '大于等于': lambda a, b: a >= b,
        '不小于': lambda a, b: a >= b,
        '小于等于': lambda a, b: a <= b,
        '不大于': lambda a, b: a <= b,
    }

    def _define_condition(self, tokens: list[str], line_no: int, text: str):
        '''思索 <结构名> <变量> <比较符> <值...>
        注册一个判断结构，入栈等待分支收集。'''
        if len(tokens) < 5:
            raise ZhangSyntaxError(
                "`思索` 语法：思索 <结构名> <变量> <比较符> <值>", line_no, text)
        cond_name = tokens[1]
        var_name = tokens[2]
        cmp_op = tokens[3]
        value_tokens = tokens[4:]

        if cmp_op not in self._CMP_OP_MAP:
            raise ZhangSyntaxError(f"未知比较符：{cmp_op!r}", line_no, text)

        # 比较值用通用表达式求值
        cmp_value = self._eval_expression(value_tokens, line_no, text)

        self.global_conditions[cond_name] = {
            'var_name': var_name,
            'cmp_op': cmp_op,
            'cmp_value': cmp_value,
            'true_branch': [],
            'false_branch': [],
        }
        # 入栈（支持嵌套）
        self._active_cond_names.append(cond_name)
        if self.verbose:
            print(f"[green]思索：结构 {cond_name!r} 注册（{var_name} {cmp_op} {cmp_value!r}）[/green]")

    def _eval_condition(self, cond_name: str, line_no: int, text: str) -> bool:
        '''计算条件结果。'''
        if cond_name not in self.global_conditions:
            raise ZhangSyntaxError(f"控制结构 {cond_name!r} 未声明", line_no, text)
        cond = self.global_conditions[cond_name]
        var_name = cond['var_name']

        # 取变量值
        if var_name not in self.global_values:
            raise ZhangSyntaxError(f"变量 {var_name!r} 未声明", line_no, text)
        var_value = self.global_values[var_name].main_value
        cmp_value = cond['cmp_value']

        # 尝试数值比较；如果两侧都是字符串，则字面量比较
        try:
            a = float(var_value) if not isinstance(var_value, bool) else var_value
            b = float(cmp_value) if not isinstance(cmp_value, bool) else cmp_value
            result = self._CMP_OP_MAP[cond['cmp_op']](a, b)
        except (TypeError, ValueError):
            # 回退到字符串比较
            result = self._CMP_OP_MAP[cond['cmp_op']](str(var_value), str(cmp_value))

        if self.verbose:
            print(f"[green]思索 {cond_name!r}：{var_name}={var_value!r} {cond['cmp_op']} {cmp_value!r} → {result}[/green]")
        return result

    def _flush_pending_conditions(
        self, line_no: int, text: str, inside_function: bool, func_name: str | None,
    ):
        '''从栈顶依次执行所有挂起的判断结构（按逆序，支持嵌套）。'''
        while self._active_cond_names:
            cond_name = self._active_cond_names.pop()
            self._trigger_condition(cond_name, line_no, text, inside_function, func_name)

    def _trigger_condition(
        self, cond_name: str, line_no: int, text: str, inside_function: bool, func_name: str | None,
    ):
        '''执行一个判断结构：根据条件结果执行对应分支。'''
        if cond_name not in self.global_conditions:
            raise ZhangSyntaxError(f"控制结构 {cond_name!r} 未声明", line_no, text)
        cond = self.global_conditions[cond_name]

        try:
            result = self._eval_condition(cond_name, line_no, text)
        except ZhangSyntaxError as e:
            # 条件求值错误 → 当作 false 继续，但打印警告
            print(f"[red]思索 {cond_name!r} 条件求值失败：{e}[/red]")
            result = False

        branch = cond['true_branch'] if result else cond['false_branch']
        if self.verbose:
            print(f"[green]触发思索 {cond_name!r}（{'稳了' if result else '凉了'}）：共 {len(branch)} 行[/green]")

        # 执行分支中的每一行语句
        for stmt in branch:
            try:
                self._execute_line(stmt, line_no, inside_function=inside_function, func_name=func_name)
            except ZhangSyntaxError as e:
                print(f"[red]思索 {cond_name!r} 分支错误：{e}[/red]")
            except _ReturnSignal:
                raise  # return 信号继续向上传递
            except Exception as e:  # noqa: BLE001
                print(f"[red]思索 {cond_name!r} 分支运行时错误：{e}[/red]")

    def _destroy_object(self, name: str, line_no: int, text: str):
        '''猝死 <名称>：销毁任何对象（变量、类、函数、控制结构）。'''
        destroyed = False
        if name in self.global_values:
            del self.global_values[name]
            destroyed = True
        if name in self.global_classes:
            del self.global_classes[name]
            destroyed = True
        if name in self.global_functions:
            del self.global_functions[name]
            destroyed = True
        if name in self.global_conditions:
            del self.global_conditions[name]
            if name in self._active_cond_names:
                self._active_cond_names.remove(name)
            destroyed = True
        if name in self.global_loops:
            del self.global_loops[name]
            if name in self._active_loop_names:
                self._active_loop_names.remove(name)
            destroyed = True
        if destroyed:
            if self.verbose:
                print(f"[green]猝死：{name!r} 已销毁[/green]")
        else:
            print(f"[yellow]警告：{name!r} 不存在，无法销毁[/yellow]")

    # ------------------------------------------------------------
    # 循环结构（跑步机）
    # ------------------------------------------------------------

    def _define_loop(self, tokens: list[str], line_no: int, text: str):
        '''跑步机 <循环名> <条件...>
        条件支持：真 / 假 / <变量> <比较符> <值> / 马拉松 <函数名>
        '''
        loop_name = tokens[1]
        cond_tokens = tokens[2:]

        if not cond_tokens:
            raise ZhangSyntaxError(
                f"`跑步机 {loop_name}` 缺少条件", line_no, text)

        # 解析条件类型
        cond_first = cond_tokens[0]
        cond_type = 'expr'
        if cond_first in ('真', '假'):
            cond_type = 'literal'
        elif cond_first == '马拉松':
            cond_type = 'func'

        self.global_loops[loop_name] = {
            'cond_tokens': cond_tokens,
            'cond_type': cond_type,
            'body': [],
        }
        self._active_loop_names.append(loop_name)
        if self.verbose:
            print(f"[green]跑步机：循环 {loop_name!r} 注册（条件={' '.join(cond_tokens)}）[/green]")

    def _eval_loop_condition(self, loop_name: str, line_no: int, text: str) -> bool:
        '''计算循环条件。'''
        if loop_name not in self.global_loops:
            raise ZhangSyntaxError(f"循环 {loop_name!r} 未声明", line_no, text)
        loop = self.global_loops[loop_name]
        cond_tokens = loop['cond_tokens']
        cond_type = loop['cond_type']

        if cond_type == 'literal':
            return cond_tokens[0] == '真'

        if cond_type == 'func':
            # 马拉松 <函数名>：调用函数，把返回值当条件（假/0/空 为假）
            func_name = cond_tokens[1] if len(cond_tokens) >= 2 else ''
            if func_name not in self.global_functions:
                raise ZhangSyntaxError(f"函数 {func_name!r} 未声明", line_no, text)
            func = self.global_functions[func_name]
            result_value = None
            try:
                for stmt in func.statements:
                    self._execute_line(stmt, line_no, inside_function=True, func_name=func_name)
            except _ReturnSignal as ret:
                result_value = ret.value
            if result_value is None:
                result_value = func.return_value
            if result_value in ('假', 'false', '0', '', None, 'False'):
                return False
            # 尝试数字
            try:
                if float(str(result_value)) == 0:
                    return False
            except (ValueError, TypeError):
                pass
            return True

        # 通用：<变量> <比较符> <值> 或 表达式求值 → 真假
        # 先尝试作为比较式
        if len(cond_tokens) >= 3 and cond_tokens[1] in self._CMP_OP_MAP:
            var_name = cond_tokens[0]
            cmp_op = cond_tokens[1]
            value_tokens = cond_tokens[2:]
            if var_name not in self.global_values:
                raise ZhangSyntaxError(f"变量 {var_name!r} 未声明", line_no, text)
            var_value = self.global_values[var_name].main_value
            cmp_value = self._eval_expression(value_tokens, line_no, text)
            try:
                a = float(var_value) if not isinstance(var_value, bool) else var_value
                b = float(cmp_value) if not isinstance(cmp_value, bool) else cmp_value
                return self._CMP_OP_MAP[cmp_op](a, b)
            except (TypeError, ValueError):
                return self._CMP_OP_MAP[cmp_op](str(var_value), str(cmp_value))

        # 退化为表达式：变量名/字面量
        result = self._eval_expression(cond_tokens, line_no, text)
        if result in ('假', False, 0, '0', '', None):
            return False
        try:
            return float(str(result)) != 0
        except (ValueError, TypeError):
            return bool(result)

    def _trigger_loop(
        self, loop_name: str, line_no: int, text: str,
        inside_function: bool, func_name: str | None,
    ):
        '''执行循环。'''
        if loop_name not in self.global_loops:
            raise ZhangSyntaxError(f"循环 {loop_name!r} 未声明", line_no, text)
        loop = self.global_loops[loop_name]
        if self.verbose:
            print(f"[green]触发跑步机 {loop_name!r}（共 {len(loop['body'])} 行）[/green]")

        max_iter = 10000  # 防死循环
        it_count = 0
        while it_count < max_iter:
            # 先判断条件
            try:
                cond_ok = self._eval_loop_condition(loop_name, line_no, text)
            except ZhangSyntaxError as e:
                print(f"[red]跑步机 {loop_name!r} 条件错误：{e}[/red]")
                cond_ok = False
            if not cond_ok:
                break
            # 执行循环体
            for stmt in loop['body']:
                try:
                    self._execute_line(stmt, line_no, inside_function, func_name)
                except ZhangSyntaxError as e:
                    print(f"[red]跑步机 {loop_name!r} 语句错误：{e}[/red]")
                except _ReturnSignal:
                    raise
                except Exception as e:  # noqa: BLE001
                    print(f"[red]跑步机 {loop_name!r} 运行时错误：{e}[/red]")
            it_count += 1
        if self.verbose:
            print(f"[green]跑步机 {loop_name!r} 结束，共循环 {it_count} 次[/green]")

    def _flush_all_pending(
        self, line_no: int, text: str, inside_function: bool, func_name: str | None,
    ):
        '''flush 所有挂起的控制结构（先内后外）。'''
        # 先 flush 最内层的（栈顶）
        while self._active_loop_names or self._active_cond_names:
            # 循环在内层优先执行（因为嵌套在判断内或相反）
            if self._active_loop_names:
                loop_name = self._active_loop_names.pop()
                self._trigger_loop(loop_name, line_no, text, inside_function, func_name)
            elif self._active_cond_names:
                cond_name = self._active_cond_names.pop()
                self._trigger_condition(cond_name, line_no, text, inside_function, func_name)

    # ------------------------------------------------------------
    # 数组操作
    # ------------------------------------------------------------

    def _handle_array_op(
        self, tokens: list[str], line_no: int, text: str,
        inside_function: bool, func_name: str | None,
    ):
        '''数组操作：
        <数组名> 第 <索引>        → 输出元素
        <数组名> 插入 <位置> <值>  → 在位置之后插入
        <数组名> 填错了 第 <位置>  → 删除指定位置
        <数组名> 填错了 <值>       → 删除所有值为该值的元素
        '''
        arr_name = tokens[0]
        arr = self.global_values[arr_name].main_value

        if len(tokens) >= 3 and tokens[1] == '第':
            # 访问
            idx_expr = tokens[2]
            idx = self._resolve_int_index(idx_expr, len(arr), line_no, text)
            if idx is None:
                return
            value = arr[idx]
            print(str(value))
            return

        if len(tokens) >= 4 and tokens[1] == '插入':
            # 插入
            pos_expr = tokens[2]
            val_tokens = tokens[3:]
            insert_pos = self._resolve_int_index(pos_expr, len(arr), line_no, text, for_insert=True)
            if insert_pos is None:
                return
            insert_value = self._eval_expression(val_tokens, line_no, text)
            arr.insert(insert_pos, insert_value)
            self.global_values[arr_name] = BaseValue(arr, type_name='志愿表')
            if self.verbose:
                print(f"[green]数组 {arr_name} 插入位置 {insert_pos}: {insert_value!r}[/green]")
            return

        if len(tokens) >= 3 and tokens[1] == '填错了':
            if len(tokens) >= 4 and tokens[2] == '第':
                # 删除指定位置
                pos_expr = tokens[3]
                idx = self._resolve_int_index(pos_expr, len(arr), line_no, text)
                if idx is None:
                    return
                removed = arr.pop(idx)
                self.global_values[arr_name] = BaseValue(arr, type_name='志愿表')
                if self.verbose:
                    print(f"[green]数组 {arr_name} 删除第 {idx + 1} 个: {removed!r}[/green]")
                return
            else:
                # 删除所有值为 ... 的元素
                value_tokens = tokens[2:]
                target = self._eval_expression(value_tokens, line_no, text)
                new_arr = [x for x in arr if x != target]
                self.global_values[arr_name] = BaseValue(new_arr, type_name='志愿表')
                if self.verbose:
                    print(f"[green]数组 {arr_name} 删除所有 {target!r}，剩余 {len(new_arr)} 个[/green]")
                return

        raise ZhangSyntaxError(f"数组 {arr_name!r} 操作语法错误", line_no, text)

    def _resolve_int_index(
        self, expr: str, length: int, line_no: int, text: str, for_insert: bool = False,
    ):
        '''解析索引表达式。无差一："第 1"=index 0。-1=最后一个。'''
        if expr in self.global_values:
            raw = self.global_values[expr].main_value
        else:
            raw = expr
        try:
            idx = int(float(str(raw)))
        except (ValueError, TypeError):
            print(f"[red]索引不是有效数字：{expr!r}[/red]")
            return None

        if for_insert:
            # 插入：1 表示"第1个之后插入"=index 1；-1 表示末尾=length
            if idx == -1:
                return length
            if idx < 0:
                return length + idx + 1  # -2 = length-1 位置（倒数第2之后）
            if idx > length:
                return length
            return idx  # 第N个之后插入 = index N

        # 普通访问/删除：无差一（第1个=index 0）
        if length == 0:
            print(f"[red]数组为空[/red]")
            return None
        if idx == -1:
            return length - 1
        if idx < -1:
            real = length + idx + 1
            if real < 0 or real >= length:
                print(f"[red]索引越界：{idx}[/red]")
                return None
            return real
        real_idx = idx - 1
        if real_idx < 0 or real_idx >= length:
            print(f"[red]索引越界：{idx}（数组长度 {length}）[/red]")
            return None
        return real_idx

    # ------------------------------------------------------------
    # 函数定义与调用
    # ------------------------------------------------------------

    def _collect_function_body(
        self, func_name: str, body_tokens: list[str], line_no: int, text: str,
    ):
        '''收集函数体语句：<函数名> 含有 <语句文本...>。
        支持："函数名 含有 回家种地 <值>" → return
              "函数名 含有 张雪峰 ..."  → 普通声明/输出语句
              "函数名 含有 <变量> 三口一个 <值>" → 赋值语句
        '''
        if func_name not in self.global_functions:
            raise ZhangSyntaxError(f"函数 {func_name!r} 未声明（请先 `张雪峰 构造 {func_name}`）", line_no, text)
        func = self.global_functions[func_name]

        if not body_tokens:
            return

        # 形式 1："回家种地 <值>" —— return 语句
        if body_tokens[0] == '回家种地':
            func.return_value = " ".join(body_tokens[1:]) if len(body_tokens) > 1 else ""
            if self.verbose:
                print(f"[green]函数 {func_name} 设置 return：{func.return_value!r}[/green]")
            return

        # 形式 2：其他普通语句 —— 整行作为一条语句保存
        line_body = " ".join(body_tokens)
        func.statements.append(line_body)
        if self.verbose:
            print(f"[green]函数 {func_name} 添加语句：{line_body!r}[/green]")

    def _call_function(self, func_name: str, line_no: int, text: str):
        '''调用函数：马拉松 <函数名>。'''
        if func_name not in self.global_functions:
            raise ZhangSyntaxError(f"函数 {func_name!r} 未声明", line_no, text)
        func = self.global_functions[func_name]

        if self.verbose:
            print(f"[cyan]---- 调用函数 {func_name} 开始 ----[/cyan]")

        # 逐条执行函数体语句
        return_result: str | None = None
        try:
            for stmt in func.statements:
                self._execute_line(stmt, line_no, inside_function=True, func_name=func_name)
        except _ReturnSignal as ret:
            return_result = ret.value

        # flush 函数体内挂起的控制结构
        while self._active_loop_names or self._active_cond_names:
            self._flush_all_pending(line_no, text, True, func_name)

        # 如果没有显式 return，则用预先保存的 return_value
        if return_result is None:
            return_result = func.return_value

        # 输出 return 值
        if return_result is not None:
            # 尝试把 return 值当作变量展开
            tokens_ret = _split_statement(return_result)
            outs = []
            for t in tokens_ret:
                if t in self.global_values:
                    outs.append(str(self.global_values[t].main_value))
                else:
                    outs.append(t)
            print(" ".join(outs))
        elif self.verbose:
            print(f"[cyan]函数 {func_name} 无返回值[/cyan]")

        if self.verbose:
            print(f"[cyan]---- 调用函数 {func_name} 结束 ----[/cyan]")

    # ------------------------------------------------------------
    # 工具方法
    # ------------------------------------------------------------

    def _find_first_verb(self, tokens: list[str]) -> int | None:
        for i, t in enumerate(tokens):
            if t in self._verb_map:
                return i
        return None

    def _resolve(self, name: str) -> str:
        if name in self.global_values:
            return str(self.global_values[name].main_value)
        return name


class _ReturnSignal(Exception):
    '''函数 return 信号，用于在函数执行中跳出。'''

    def __init__(self, value: str | None):
        self.value = value
        super().__init__(f"return {value!r}")


def _parse_args():
    parser = argparse.ArgumentParser(description='张雪峰语言解释器')
    parser.add_argument('file', nargs='?', default='test.zxf', help='源文件路径（默认 test.zxf）')
    parser.add_argument('--debug', action='store_true', help='显示调试信息')
    parser.add_argument('--hide', action='store_true', help='静默执行，不输出到终端')
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    verbose = args.debug
    if args.hide:
        verbose = False
        sys.stdout = open('nul', 'w', encoding='utf-8')
    try:
        MainExplainer(args.file, verbose=verbose)
    finally:
        if args.hide:
            try:
                sys.stdout.close()
            except Exception:
                pass