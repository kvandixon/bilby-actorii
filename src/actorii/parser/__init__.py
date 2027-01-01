# -*- coding: utf-8 -*-
"""Parser for the ActorII actor language.

Implements clean-room reverse-engineered parsing of the 1993 Whitewater Actor 4.1
language syntax, preserving backward compatibility for modern Python/ActorII deployment.

The parser transforms source text into an Abstract Syntax Tree (AST) that
can be compiled into bytecode (Opcode, Operand tuples) for execution on
the ActorVM.
"""

from __future__ import annotations

import copy
from collections import OrderedDict
import re
import threading
from typing import Any, Dict, List, Optional, Tuple, Union

__all__ = [
    "parse_actor",
    "compile_to_bytecode",
    "clear_parser_caches",
    "get_parser_cache_stats",
    "ASTNode",
    "ClassDef",
    "ClassDefNode",
    "NowNode",
    "MethodDef",
    "MethodDefNode",
    "PrimDefNode",
    "Expr",
    "Identifier",
    "Integer",
    "RealLiteral",
    "String",
    "CharLiteral",
    "SymbolLiteralNode",
    "ArrayLiteralNode",
    "RangeCollectionNode",
    "NilLiteral",
    "BooleanLiteral",
    "SelfLiteral",
    "BinaryOp",
    "UnaryOp",
    "AttributeAccess",
    "Assignment",
    "AssignNode",
    "IndexGetNode",
    "IndexSetNode",
    "EarlyBoundNode",
    "BlockNode",
    "CallNode",
    "ReturnNode",
    "IfNode",
    "LoopNode",
    "ForInNode",
    "BreakNode",
    "ContinueNode",
    "TryCatchNode",
    "DictLiteralNode",
    "ListLiteralNode",
    "BlockDescriptor",
    "CapturedVar",
    "MethodRef",
    "EarlyBoundDescriptor",
    "is_authentic_1993_actor",
]


# ==============================================================================
# Abstract Syntax Tree (AST) Node Hierarchy
# ==============================================================================


class ASTNode:
    """Base class for all AST nodes."""

    line: int = 0
    col: int = 0

    def __eq__(self, other: Any) -> bool:
        if type(self) is not type(other):
            return False
        d1 = {k: v for k, v in self.__dict__.items() if k not in ("line", "col")}
        d2 = {k: v for k, v in other.__dict__.items() if k not in ("line", "col")}
        return d1 == d2


class Expr(ASTNode):
    """Base class for expression nodes."""

    pass


# ------------------------------------------------------------------------------
# Class & Scoping AST Nodes
# ------------------------------------------------------------------------------


class ClassDef(ASTNode):
    """Represents a class definition in actor source."""

    def __init__(
        self,
        name: str,
        methods: Optional[List[MethodDef]] = None,
        bases: Tuple[str, ...] = (),
        super_name: str = "Object",
        ivars: Optional[List[str]] = None,
        class_type: int = 2,
    ):
        self.name = name
        self.methods: List[MethodDef] = methods or []
        self.bases: Tuple[str, ...] = bases or ((super_name,) if super_name else ())
        self.super_name: str = super_name or (bases[0] if bases else "Object")
        self.ivars: List[str] = ivars or []
        self.class_type: int = class_type

    def __repr__(self) -> str:
        return (
            f"ClassDef(name='{self.name}', super='{self.super_name}', "
            f"ivars={self.ivars}, methods={len(self.methods)})"
        )


class ClassDefNode(ClassDef):
    """Authentic 1993 dynamic class definition node (inherit)."""

    def __init__(
        self,
        name: str,
        super_name: str = "Object",
        ivars: Optional[List[str]] = None,
        class_type: int = 2,
        methods: Optional[List[MethodDef]] = None,
        bases: Optional[Tuple[str, ...]] = None,
    ):
        super().__init__(
            name=name,
            methods=methods or [],
            bases=bases or ((super_name,) if super_name else ()),
            super_name=super_name,
            ivars=ivars or [],
            class_type=class_type,
        )

    def __repr__(self) -> str:
        return (
            f"ClassDefNode(name='{self.name}', super='{self.super_name}', "
            f"ivars={self.ivars}, class_type={self.class_type}, methods={len(self.methods)})"
        )


class NowNode(ASTNode):
    """Represents active compilation scoping directive: now(ClassName)!!"""

    def __init__(self, target_class: str, is_meta: bool = False):
        self.target_class = target_class
        self.name = target_class
        self.is_meta = is_meta
        self.is_metaclass = is_meta

    def __repr__(self) -> str:
        meta_str = "class(" if self.is_meta else ""
        end_str = ")" if self.is_meta else ""
        return f"NowNode({meta_str}{self.target_class}{end_str})"


# ------------------------------------------------------------------------------
# Method, Action & Primitive AST Nodes
# ------------------------------------------------------------------------------


class MethodDef(ASTNode):
    """Represents a method definition in a class."""

    def __init__(
        self,
        name: str,
        params: Optional[List[str]] = None,
        body: Optional[List[ASTNode]] = None,
        class_name: str = "",
        receiver: str = "self",
        locals: Optional[List[str]] = None,
        is_action: bool = False,
        action_selectors: Any = None,
        is_primitive: bool = False,
        return_type: Optional[str] = None,
    ):
        self.name: str = name
        self.method_name: str = name
        self.params: List[str] = params or []
        self.body: List[ASTNode] = body or []
        self.class_name: str = class_name
        self.receiver: str = receiver
        self.locals: List[str] = locals or []
        self.is_action: bool = is_action
        self.action_selectors: Any = action_selectors
        self.is_primitive: bool = is_primitive
        self.return_type: Optional[str] = return_type

    def __repr__(self) -> str:
        cls_prefix = f"{self.class_name}>>" if self.class_name else ""
        kind = "Action" if self.is_action else ("Prim" if self.is_primitive else "Def")
        return (
            f"MethodDef({kind} {cls_prefix}{self.name}({self.receiver}, "
            f"params={self.params} | locals={self.locals}), body_len={len(self.body)})"
        )


class MethodDefNode(MethodDef):
    """Authentic 1993 method definition node."""

    def __init__(
        self,
        class_name: str = "",
        method_name: str = "",
        receiver: str = "self",
        params: Optional[List[str]] = None,
        locals: Optional[List[str]] = None,
        body: Optional[List[ASTNode]] = None,
        is_action: bool = False,
        action_selectors: Any = None,
        is_primitive: bool = False,
        return_type: Optional[str] = None,
    ):
        super().__init__(
            name=method_name,
            params=params or [],
            body=body or [],
            class_name=class_name,
            receiver=receiver,
            locals=locals or [],
            is_action=is_action,
            action_selectors=action_selectors,
            is_primitive=is_primitive,
            return_type=return_type,
        )

    def __repr__(self) -> str:
        cls_prefix = f"{self.class_name}>>" if self.class_name else ""
        kind = "Action" if self.is_action else ("Prim" if self.is_primitive else "Def")
        return (
            f"MethodDefNode({kind} {cls_prefix}{self.name}({self.receiver}, "
            f"params={self.params} | locals={self.locals}), body_len={len(self.body)})"
        )


class PrimDefNode(MethodDefNode):
    """Specialized node for primitive declarations: Prim name(self, ...):Type!!"""

    def __init__(
        self,
        class_name: str = "",
        method_name: str = "",
        receiver: str = "self",
        params: Optional[List[str]] = None,
        return_type: str = "Object",
    ):
        super().__init__(
            class_name=class_name,
            method_name=method_name,
            receiver=receiver,
            params=params or [],
            locals=[],
            body=[],
            is_action=False,
            action_selectors=None,
            is_primitive=True,
            return_type=return_type,
        )

    def __repr__(self) -> str:
        cls_prefix = f"{self.class_name}>>" if self.class_name else ""
        return f"PrimDefNode({cls_prefix}{self.name}({self.receiver}, params={self.params}):{self.return_type})"


# ------------------------------------------------------------------------------
# Statement & Control Flow AST Nodes
# ------------------------------------------------------------------------------


class ReturnNode(ASTNode):
    """Represents a method or block return: ^value."""

    def __init__(self, value: Optional[ASTNode] = None):
        self.value: Optional[ASTNode] = value

    def __repr__(self) -> str:
        return f"ReturnNode(^{self.value})"


class IfNode(ASTNode):
    """Represents a conditional statement: if test then body else orelse endif;"""

    def __init__(
        self,
        test: ASTNode,
        body: Optional[List[ASTNode]] = None,
        orelse: Optional[List[ASTNode]] = None,
    ):
        self.test: ASTNode = test
        self.body: List[ASTNode] = body or []
        self.orelse: List[ASTNode] = orelse or []

    def __repr__(self) -> str:
        return f"IfNode(test={self.test}, body_len={len(self.body)}, orelse_len={len(self.orelse)})"


class LoopNode(ASTNode):
    """Represents a loop construct: loop [pre;] while cond [begin] body; endLoop;"""

    def __init__(
        self,
        pre: Optional[List[ASTNode]] = None,
        cond: Optional[ASTNode] = None,
        body: Optional[List[ASTNode]] = None,
        test_at_end: bool = False,
    ):
        self.pre: List[ASTNode] = pre or []
        self.cond: Optional[ASTNode] = cond
        self.body: List[ASTNode] = body or []
        self.test_at_end: bool = test_at_end

    def __repr__(self) -> str:
        return (
            f"LoopNode(pre_len={len(self.pre)}, cond={self.cond}, "
            f"body_len={len(self.body)}, test_at_end={self.test_at_end})"
        )


class BreakNode(ASTNode):
    """Break out of innermost enclosing `loop` or `for`."""

    def __repr__(self) -> str:
        return "BreakNode()"


class ContinueNode(ASTNode):
    """Continue to next iteration of innermost enclosing `loop` or `for`."""

    def __repr__(self) -> str:
        return "ContinueNode()"


class ForInNode(ASTNode):
    """Structured iteration: `for var_name in iterable begin body endLoop;`."""

    def __init__(self, var_name: str, iterable: ASTNode, body: Optional[List[ASTNode]] = None):
        self.var_name = var_name
        self.iterable = iterable
        self.body: List[ASTNode] = body or []

    def __repr__(self) -> str:
        return f"ForInNode(var='{self.var_name}', iterable={self.iterable}, body_len={len(self.body)})"


class TryCatchNode(ASTNode):
    """Structured exception handling: `try body catch (err[:Type]) catch_body [finally finally_body] endTry;`."""

    def __init__(
        self,
        body: Optional[List[ASTNode]] = None,
        err_var: str = "err",
        err_type: Optional[str] = None,
        catch_body: Optional[List[ASTNode]] = None,
        finally_body: Optional[List[ASTNode]] = None,
    ):
        self.body: List[ASTNode] = body or []
        self.err_var: str = err_var
        self.err_type: Optional[str] = err_type
        self.catch_body: List[ASTNode] = catch_body or []
        self.finally_body: List[ASTNode] = finally_body or []

    def __repr__(self) -> str:
        return (
            f"TryCatchNode(body_len={len(self.body)}, err='{self.err_var}', "
            f"type={self.err_type}, catch_len={len(self.catch_body)}, finally_len={len(self.finally_body)})"
        )


class DictLiteralNode(Expr):
    """First-class dictionary literal: `#{ #k1: v1, "k2" -> v2 }`."""

    def __init__(self, pairs: Optional[List[Tuple[ASTNode, ASTNode]]] = None):
        self.pairs: List[Tuple[ASTNode, ASTNode]] = pairs or []

    def __repr__(self) -> str:
        return f"DictLiteralNode(pairs={self.pairs})"


class ListLiteralNode(Expr):
    """First-class mutable OrderedCollection literal: `[e1, e2, ...]`."""

    def __init__(self, elements: Optional[List[ASTNode]] = None):
        self.elements: List[ASTNode] = elements or []

    def __repr__(self) -> str:
        return f"ListLiteralNode(elements={self.elements})"


# ------------------------------------------------------------------------------
# Expression AST Nodes
# ------------------------------------------------------------------------------


class Identifier(Expr):
    """Represents an identifier (variable or method name)."""

    def __init__(self, name: str):
        self.name = name

    def __repr__(self) -> str:
        return f"Identifier(name='{self.name}')"


class Integer(Expr):
    """Represents an integer literal."""

    def __init__(self, value: int):
        self.value = value

    def __repr__(self) -> str:
        return f"Integer(value={self.value})"


class RealLiteral(Expr):
    """Represents a floating-point real literal."""

    def __init__(self, value: float):
        self.value = value

    def __repr__(self) -> str:
        return f"RealLiteral(value={self.value})"


class String(Expr):
    """Represents a string literal."""

    def __init__(self, value: str):
        self.value = value

    def __repr__(self) -> str:
        return f"String(value={self.value!r})"


class CharLiteral(Expr):
    """Represents a character literal."""

    def __init__(self, value: str):
        self.value = value

    def __repr__(self) -> str:
        return f"CharLiteral(value={self.value!r})"


class SymbolLiteralNode(Expr):
    """Represents an interned symbolic literal (#symbol)."""

    def __init__(self, name: str):
        self.name = name.lstrip("#")

    def __repr__(self) -> str:
        return f"SymbolLiteralNode(name='#{self.name}')"


class ArrayLiteralNode(Expr):
    """Represents a literal array: #(elem1 elem2 ...)."""

    def __init__(self, elements: Optional[List[ASTNode]] = None):
        self.elements: List[ASTNode] = elements or []

    def __repr__(self) -> str:
        return f"ArrayLiteralNode(elements={self.elements})"


class RangeCollectionNode(Expr):
    """Represents an action selector range collection: #[ 102-106 ], #[ #btn->#selected ]."""

    def __init__(self, elements: Optional[List[Any]] = None):
        self.elements: List[Any] = elements or []

    def __repr__(self) -> str:
        return f"RangeCollectionNode(elements={self.elements})"


class NilLiteral(Expr):
    """Represents nil literal."""

    def __repr__(self) -> str:
        return "NilLiteral()"


class BooleanLiteral(Expr):
    """Represents boolean true / false literal."""

    def __init__(self, value: bool):
        self.value = value

    def __repr__(self) -> str:
        return f"BooleanLiteral(value={self.value})"


class SelfLiteral(Expr):
    """Represents self keyword literal."""

    def __repr__(self) -> str:
        return "SelfLiteral()"


class BinaryOp(Expr):
    """Represents a binary operation (a + b, a - b, etc.)."""

    def __init__(self, left: ASTNode, op: str, right: ASTNode):
        self.left = left
        self.op = op
        self.right = right

    def __repr__(self) -> str:
        return f"BinaryOp(left={self.left}, op='{self.op}', right={self.right})"


class UnaryOp(Expr):
    """Represents a unary operation (-x, not x)."""

    def __init__(self, op: str, operand: ASTNode):
        self.op = op
        self.operand = operand

    def __repr__(self) -> str:
        return f"UnaryOp(op='{self.op}', operand={self.operand})"


class AttributeAccess(Expr):
    """Represents an attribute/dot access (obj.field)."""

    def __init__(self, expr: ASTNode, attribute: str):
        self.expr = expr
        self.attribute = attribute

    def __repr__(self) -> str:
        return f"AttributeAccess(expr={self.expr}, attribute='{self.attribute}')"


class Assignment(Expr):
    """Represents an assignment statement (x = value, self.x = value)."""

    def __init__(self, target: Any, value: ASTNode):
        self.target = target
        self.value = value

    def __repr__(self) -> str:
        return f"Assignment(target={self.target}, value={self.value})"


class AssignNode(Assignment):
    """Authentic assignment expression: target := value."""

    def __init__(self, target: Union[str, ASTNode], value: ASTNode):
        target_node = Identifier(target) if isinstance(target, str) else target
        super().__init__(target=target_node, value=value)
        self.target = target
        self.target_node = target_node
        self.value = value

    def __repr__(self) -> str:
        return f"AssignNode(target={self.target}, value={self.value})"


class IndexGetNode(Expr):
    """Represents indexed read: target[index]."""

    def __init__(self, target: ASTNode, index: ASTNode):
        self.target = target
        self.index = index

    def __repr__(self) -> str:
        return f"IndexGetNode(target={self.target}, index={self.index})"


class IndexSetNode(Expr):
    """Represents indexed assignment: target[index] := value."""

    def __init__(self, target: ASTNode, index: ASTNode, value: ASTNode):
        self.target = target
        self.index = index
        self.value = value

    def __repr__(self) -> str:
        return f"IndexSetNode(target={self.target}, index={self.index}, value={self.value})"


class EarlyBoundNode(Expr):
    """Represents compile-time early-bound qualification: target:ClassName."""

    def __init__(self, target: ASTNode, class_name: str):
        self.target = target
        self.class_name = class_name

    def __repr__(self) -> str:
        return f"EarlyBoundNode(target={self.target}, class_name='{self.class_name}')"


class BlockNode(Expr):
    """Represents a block closure: {using(params | locals) body; } or { body; }"""

    def __init__(
        self,
        params: Optional[List[str]] = None,
        locals: Optional[List[str]] = None,
        body: Optional[List[ASTNode]] = None,
    ):
        self.params: List[str] = params or []
        self.locals: List[str] = locals or []
        self.body: List[ASTNode] = body or []

    def __repr__(self) -> str:
        return f"BlockNode(params={self.params}, locals={self.locals}, body_len={len(self.body)})"


class CallNode(Expr):
    """Represents a function or message call: func(arg1, arg2, ...)."""

    def __init__(self, func: Union[str, ASTNode], args: Optional[List[ASTNode]] = None):
        self.func = func
        self.args: List[ASTNode] = args or []

    def __repr__(self) -> str:
        return f"CallNode(func={self.func}, args={self.args})"


# ==============================================================================
# Tokenizer
# ==============================================================================


def _decode_fstring_literal(source: str, start: int) -> Tuple[str, int]:
    """Decode `f"..."` or `f\"\"\"...\"\"\"` keeping `{ ... }` expression quotes intact (Python 3.12+ & `\"` compatible)."""
    is_triple = source[start : start + 3] == '"""'
    i = start + (3 if is_triple else 1)
    n = len(source)
    chars: List[str] = []
    brace_depth = 0
    expr_quote: Optional[str] = None
    expr_escaped: bool = False
    while i < n:
        ch = source[i]
        if brace_depth > 0:
            if expr_quote is not None:
                if expr_escaped and ch == "\\" and i + 1 < n and source[i + 1] == expr_quote:
                    chars.append(expr_quote)
                    expr_quote = None
                    expr_escaped = False
                    i += 2
                    continue
                chars.append(ch)
                if ch == "\\" and i + 1 < n:
                    chars.append(source[i + 1])
                    i += 2
                    continue
                if not expr_escaped and ch == expr_quote:
                    expr_quote = None
                i += 1
                continue
            if ch == "\\" and i + 1 < n and source[i + 1] in ('"', "'"):
                expr_quote = source[i + 1]
                expr_escaped = True
                chars.append(expr_quote)
                i += 2
                continue
            if ch in ('"', "'"):
                expr_quote = ch
                expr_escaped = False
                chars.append(ch)
                i += 1
                continue
            if ch == "{":
                brace_depth += 1
            elif ch == "}":
                brace_depth -= 1
            chars.append(ch)
            i += 1
            continue

        if is_triple and source[i : i + 3] == '"""':
            return "".join(chars), i + 3
        if not is_triple and ch == '"':
            return "".join(chars), i + 1
        if ch == "{":
            if i + 1 < n and source[i + 1] == "{":
                chars.append("{{")
                i += 2
                continue
            brace_depth = 1
            chars.append("{")
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            esc = source[i + 1]
            if esc == "n":
                chars.append("\n")
            elif esc == "t":
                chars.append("\t")
            elif esc == "r":
                chars.append("\r")
            elif esc == '"':
                chars.append('"')
            elif esc == "\\":
                chars.append("\\")
            else:
                chars.append("\\" + esc)
            i += 2
            continue
        chars.append(ch)
        i += 1
    raise SyntaxError(f"Unterminated f-string literal starting at offset {start}")


def _decode_triple_quoted_string(
    source: str, start: int, quote3: str
) -> Tuple[str, int]:
    """Decode multi-line triple-quoted string literals (`\"\"\"...\"\"\"` or `'''...'''`) in O(n) time."""
    i = start + 3
    n = len(source)
    chars: List[str] = []
    # Precompute once before the scan loop (avoids O(n^2) find/slice on every backslash escape)
    first_end_q = source.find(quote3, i)
    has_raw_newline = (
        source.find("\n", i, first_end_q if first_end_q != -1 else n) != -1
    )
    while i < n:
        if source[i] == "\\" and source[i + 1 : i + 4] == quote3:
            chars.append(quote3)
            i += 4
            continue
        if source[i : i + 3] in ("\\\\n", "\\\\t", "\\\\r"):
            chars.append(source[i + 1 : i + 3])
            i += 3
            continue
        if source[i] == "\\" and i + 1 < n and source[i + 1] in ("n", "t", "r"):
            esc_ch = source[i + 1]
            # If the triple-quoted string contains NO actual multi-line newlines, decode \n as newline;
            # if it is already a multi-line triple-quoted Python source block, preserve \n/\t/\r literally unless preceded by \\
            if not has_raw_newline and esc_ch == "n":
                chars.append("\n")
                i += 2
                continue
        if source[i] == "\\" and i + 1 < n and source[i + 1] in ('"', "'"):
            chars.append(source[i + 1])
            i += 2
            continue
        if source[i : i + 3] == quote3:
            k = i + 3
            while k < n and source[k] in " \t\r\n":
                k += 1
            if source.find(quote3, i + 3) == -1 or k >= n or source[k] in "),;+!]":
                return "".join(chars), i + 3
            chars.append(quote3)
            i += 3
            continue
        chars.append(source[i])
        i += 1
    raise SyntaxError(f"Unterminated triple-quoted string literal starting at {start}")


def _decode_string_literal(
    source: str, start: int, quote_char: str, is_c_string: bool = False
) -> Tuple[str, int]:
    """Decode string/char literals with standard C escape sequences in O(n) time."""
    chars: List[str] = []
    i = start + 1
    n = len(source)
    has_inner_escaped_quote = False
    has_newline_or_esc_n = False
    esc_quote = f"\\{quote_char}"
    # Precompute index of the last `\"` or `\'` in source once so check is O(1) per escape
    last_esc_quote_pos = source.rfind(esc_quote)
    while i < n:
        ch = source[i]
        if ch == quote_char:
            return "".join(chars), i + 1
        if ch == "\n":
            has_newline_or_esc_n = True
        if ch == "\\":
            i += 1
            if i >= n:
                raise SyntaxError(f"Unterminated escape sequence at {start}")
            esc = source[i]
            if esc == quote_char:
                k = i + 1
                while k < n and source[k] in " \t":
                    k += 1
                is_dos_trailing_sep = (
                    not is_c_string
                    and not has_inner_escaped_quote
                    and last_esc_quote_pos < k
                    and not has_newline_or_esc_n
                    and (k >= n or source[k] in "+,);]\r\n")
                )
                if is_dos_trailing_sep:
                    # In 1993 DOS paths ("res\" + attr): backslash before closing quote is a literal trailing backslash
                    chars.append("\\")
                else:
                    has_inner_escaped_quote = True
                    chars.append(quote_char)
                    i += 1
            elif esc == "n":
                has_newline_or_esc_n = True
                chars.append("\n")
                i += 1
            elif esc == "r":
                chars.append("\r")
                i += 1
            elif esc == "t":
                chars.append("\t")
                i += 1
            elif esc == "b":
                chars.append("\b")
                i += 1
            elif esc == "f":
                chars.append("\f")
                i += 1
            elif esc == "a":
                chars.append("\a")
                i += 1
            elif esc == "v":
                chars.append("\v")
                i += 1
            elif esc == "\\":
                chars.append("\\")
                i += 1
            elif esc in ("x", "X"):
                i += 1
                hex_digits = []
                while (
                    i < n
                    and len(hex_digits) < 2
                    and source[i] in "0123456789abcdefABCDEF"
                ):
                    hex_digits.append(source[i])
                    i += 1
                if not hex_digits:
                    raise SyntaxError(f"Invalid hex escape \\x at position {i}")
                chars.append(chr(int("".join(hex_digits), 16)))
            elif esc in "01234567":
                oct_digits = [esc]
                i += 1
                while i < n and len(oct_digits) < 3 and source[i] in "01234567":
                    oct_digits.append(source[i])
                    i += 1
                chars.append(chr(int("".join(oct_digits), 8)))
            else:
                if not is_c_string:
                    chars.append("\\")
                chars.append(esc)
                i += 1
        else:
            chars.append(ch)
            i += 1
    raise SyntaxError(f"Unterminated string literal starting at {start}")


_OPERATOR_TWO_CHAR_SYMBOLS = frozenset(("<=", ">=", "<>", "~=", "=="))
_OPERATOR_ONE_CHAR_SYMBOLS = frozenset(("+", "-", "*", "/", "<", ">", "=", "^", "@"))

_TWO_CHAR_TOKENS: Dict[str, Tuple[str, str]] = {
    "!!": ("BANG_BANG", "!!"),
    ":=": ("ASSIGN", ":="),
    "::": ("DOUBLE_COLON", "::"),
    "..": ("DOT_DOT", ".."),
    "->": ("ARROW", "->"),
    "==": ("EQ", "=="),
    "!=": ("NEQ", "!="),
    "<>": ("NEQ", "<>"),
    "~=": ("ID_NEQ", "~="),
    "<=": ("LE", "<="),
    ">=": ("GE", ">="),
}

_ONE_CHAR_TOKENS: Dict[str, Tuple[str, str]] = {
    "=": ("ASSIGN", "="),
    "^": ("CARET", "^"),
    "@": ("AT_SIGN", "@"),
    ";": ("SEMICOLON", ";"),
    "|": ("PIPE", "|"),
    "+": ("PLUS", "+"),
    "-": ("MINUS", "-"),
    "*": ("STAR", "*"),
    "/": ("SLASH", "/"),
    "(": ("LPAREN", "("),
    ")": ("RPAREN", ")"),
    "[": ("LBRACKET", "["),
    "]": ("RBRACKET", "]"),
    "{": ("LBRACE", "{"),
    "}": ("RBRACE", "}"),
    ",": ("COMMA", ","),
    ":": ("COLON", ":"),
    ".": ("DOT", "."),
    "<": ("LT", "<"),
    ">": ("GT", ">"),
}

_EXACT_KEYWORD_TYPES: Dict[str, str] = {
    "class": "CLASS",
    "def": "DEF",
    "Def": "DEF",
    "now": "NOW",
    "inherit": "INHERIT",
    "action": "ACTION",
    "Action": "ACTION",
    "prim": "PRIM",
    "Prim": "PRIM",
    "using": "USING",
    "self": "SELF",
    "nil": "NIL",
    "true": "TRUE",
    "false": "FALSE",
    "cand": "CAND",
    "cor": "COR",
    "and": "AND",
    "or": "OR",
    "not": "NOT",
    "in": "IN",
    "return": "RETURN",
    "Call": "CALL",
    "import": "IMPORT",
    "from": "FROM",
    "pass": "PASS",
}

_LOWER_KEYWORD_TYPES: Dict[str, str] = {
    "if": "IF",
    "then": "THEN",
    "elif": "ELIF",
    "elsif": "ELIF",
    "elseif": "ELIF",
    "else": "ELSE",
    "endif": "ENDIF",
    "loop": "LOOP",
    "while": "WHILE",
    "for": "FOR",
    "endfor": "ENDFOR",
    "begin": "BEGIN",
    "endloop": "ENDLOOP",
    "break": "BREAK",
    "continue": "CONTINUE",
    "try": "TRY",
    "catch": "CATCH",
    "finally": "FINALLY",
    "endtry": "ENDTRY",
    "select": "SELECT",
    "case": "CASE",
    "is": "IS",
    "default": "DEFAULT",
    "endcase": "ENDCASE",
    "endselect": "ENDSELECT",
    "div": "DIV",
}

_HEX_CHARS = frozenset("0123456789abcdefABCDEF")
_OCT_CHARS = frozenset("01234567")
_WHITESPACE_CHARS = frozenset(" \t\r\x1a")
_PYTHON_CLASS_RE = re.compile(
    r"^\s*class\s+[a-zA-Z_][a-zA-Z0-9_]*(\([^)]*\))?\s*:",
    flags=re.MULTILINE,
)


def _match_operator_symbol(source: str, start: int) -> Optional[str]:
    """Match operator symbol following #, such as #+, #-, #*, #/, #<=, etc."""
    if start >= len(source):
        return None
    if start + 1 < len(source):
        two = source[start : start + 2]
        if two in _OPERATOR_TWO_CHAR_SYMBOLS:
            return two
        if two == "--":
            return None
    one = source[start]
    if one in _OPERATOR_ONE_CHAR_SYMBOLS:
        return one
    return None


def _offset_to_line_col(source: str, idx: int) -> Tuple[int, int]:
    """Convert 0-based character offset `idx` in `source` to 1-based (line, col)."""
    bounded = max(0, min(idx, len(source)))
    line = source.count("\n", 0, bounded) + 1
    last_nl = source.rfind("\n", 0, bounded)
    col = (bounded - last_nl) if last_nl != -1 else (bounded + 1)
    return line, col


def _tokenize_with_spans(source: str) -> List[Tuple[str, str, int, int]]:
    """Tokenize actor source into `(token_type, token_value, line, col)` 4-tuples."""
    tokens: List[Tuple[str, str, int, int]] = []
    i = 0
    n = len(source)
    line = 1
    line_start = 0
    two_char_map = _TWO_CHAR_TOKENS
    one_char_map = _ONE_CHAR_TOKENS
    exact_kw_map = _EXACT_KEYWORD_TYPES
    lower_kw_map = _LOWER_KEYWORD_TYPES
    ws_chars = _WHITESPACE_CHARS

    def append_tok(tok: Tuple[str, str], start_idx: int) -> None:
        tokens.append((tok[0], tok[1], line, start_idx - line_start + 1))

    def advance_pos(new_i: int) -> None:
        nonlocal i, line, line_start
        if new_i > i:
            nl_cnt = source.count("\n", i, new_i)
            if nl_cnt:
                line += nl_cnt
                line_start = source.rfind("\n", i, new_i) + 1
        i = new_i

    while i < n:
        char = source[i]

        # Whitespace and DOS EOF (0x1A)
        if char in ws_chars:
            j = i + 1
            while j < n and source[j] in ws_chars:
                j += 1
            i = j
            continue

        if char == "\n":
            append_tok(("NEWLINE", "\n"), i)
            i += 1
            line += 1
            line_start = i
            continue

        # C-style comments: /* ... */ with nested comment support
        if char == "/" and i + 1 < n and source[i + 1] == "*":
            start_ln, start_col = line, i - line_start + 1
            depth = 1
            j = i + 2
            while j < n and depth > 0:
                c2 = source[j : j + 2]
                if c2 == "/*":
                    depth += 1
                    j += 2
                elif c2 == "*/":
                    depth -= 1
                    j += 2
                else:
                    j += 1
            if depth > 0:
                raise SyntaxError(f"Unterminated /* comment starting at line {start_ln}, col {start_col}")
            advance_pos(j)
            continue

        # C++ / JS style line comments: // ...
        if char == "/" and i + 1 < n and source[i + 1] == "/":
            nl_idx = source.find("\n", i + 2)
            i = nl_idx if nl_idx != -1 else n
            continue

        # Hash character (#) disambiguation
        if char == "#":
            if i + 1 < n:
                nxt = source[i + 1]
                # Literal array start: #(
                if nxt == "(":
                    append_tok(("HASH_LPAREN", "#("), i)
                    i += 2
                    continue

                # Literal range collection start: #[
                if nxt == "[":
                    append_tok(("HASH_LBRACKET", "#["), i)
                    i += 2
                    continue

                # Literal dictionary start: #{
                if nxt == "{":
                    append_tok(("HASH_LBRACE", "#{"), i)
                    i += 2
                    continue

                # Quoted symbol literal: #'...'
                if nxt == "'":
                    sym_val, next_i = _decode_string_literal(source, i + 1, "'")
                    append_tok(("SYMBOL", sym_val), i)
                    advance_pos(next_i)
                    continue

                # Identifier symbol: #ident, #Class, #?hasElements, #_ivar
                if nxt.isalpha() or nxt in ("_", "?"):
                    j = i + 2
                    while j < n and (source[j].isalnum() or source[j] in ("_", "?")):
                        j += 1
                    append_tok(("SYMBOL", source[i + 1 : j]), i)
                    i = j
                    continue

                # Operator symbol: #+, #-, #*, #/, #<=, #>=, #<>, #~=, #==, #=, #<, #>, #^, #@
                op_sym = _match_operator_symbol(source, i + 1)
                if op_sym is not None:
                    append_tok(("SYMBOL", op_sym), i)
                    i += 1 + len(op_sym)
                    continue

            # Line comment (# ...) for backward compatibility
            nl_idx = source.find("\n", i)
            i = nl_idx if nl_idx != -1 else n
            continue

        # Leading-dot floating point real (.5) when not member access
        if (
            char == "."
            and i + 1 < n
            and source[i + 1].isdigit()
            and (not tokens or tokens[-1][0] not in ("IDENT", "SELF", "RPAREN", "RBRACKET", "RBRACE", "SYMBOL"))
        ):
            j = i + 1
            while j < n and source[j].isdigit():
                j += 1
            if j < n and source[j] in ("e", "E"):
                j += 1
                if j < n and source[j] in ("+", "-"):
                    j += 1
                while j < n and source[j].isdigit():
                    j += 1
            append_tok(("REAL", "0" + source[i:j]), i)
            i = j
            continue

        # Multi-character operators
        if i + 1 < n:
            two_tok = two_char_map.get(source[i : i + 2])
            if two_tok is not None:
                append_tok(two_tok, i)
                i += 2
                continue

        # Single-character operators and delimiters
        one_tok = one_char_map.get(char)
        if one_tok is not None:
            append_tok(one_tok, i)
            i += 1
            continue

        if char == "%":
            if i + 1 < n and source[i + 1] == '"':
                str_val, next_i = _decode_string_literal(
                    source, i + 1, '"', is_c_string=True
                )
                append_tok(("STRING", str_val), i)
                advance_pos(next_i)
                continue
            if i + 3 < n and source[i : i + 4] == "%'''":
                append_tok(("CHAR", "'"), i)
                i += 4
                continue
            if i + 1 < n and source[i + 1] == "'":
                char_val, next_i = _decode_string_literal(
                    source, i + 1, "'", is_c_string=True
                )
                if len(char_val) == 1:
                    append_tok(("CHAR", char_val), i)
                else:
                    append_tok(("STRING", char_val), i)
                advance_pos(next_i)
                continue
            if i + 1 < n and (source[i + 1].isalpha() or source[i + 1] == "_"):
                j = i + 1
                while j < n and (source[j].isalnum() or source[j] in ("_", "?")):
                    j += 1
                append_tok(("IDENT", source[i:j]), i)
                i = j
                continue
            append_tok(("MOD", "%"), i)
            i += 1
            continue

        # Numbers
        if char.isdigit():
            j = i
            # Hex literal: 0x... (with optional 1993 L/l suffix)
            if char == "0" and j + 1 < n and source[j + 1] in ("x", "X"):
                j += 2
                while j < n and source[j] in _HEX_CHARS:
                    j += 1
                hex_raw = source[i:j]
                if j < n and source[j] in ("L", "l"):
                    j += 1
                append_tok(("INTEGER", hex_raw), i)
                i = j
                continue

            while j < n and source[j].isdigit():
                j += 1

            # Floating point real: . followed by digit
            if j < n and source[j] == "." and j + 1 < n and source[j + 1].isdigit():
                j += 1
                while j < n and source[j].isdigit():
                    j += 1
                # Exponent e/E
                if j < n and source[j] in ("e", "E"):
                    j += 1
                    if j < n and source[j] in ("+", "-"):
                        j += 1
                    while j < n and source[j].isdigit():
                        j += 1
                append_tok(("REAL", source[i:j]), i)
                i = j
                continue

            # Scientific notation without decimal point (e.g. 1e5, 2E-3)
            if j < n and source[j] in ("e", "E"):
                k = j + 1
                if k < n and source[k] in ("+", "-"):
                    k += 1
                if k < n and source[k].isdigit():
                    while k < n and source[k].isdigit():
                        k += 1
                    append_tok(("REAL", source[i:k]), i)
                    i = k
                    continue

            # Long integer suffix L / l
            if j < n and source[j] in ("L", "l"):
                j += 1
                append_tok(("INTEGER", source[i:j]), i)
                i = j
                continue

            append_tok(("INTEGER", source[i:j]), i)
            i = j
            continue

        # String literals (triple-quoted or double-quoted)
        if char == '"':
            if source[i : i + 3] == '"""':
                str_val, next_i = _decode_triple_quoted_string(source, i, '"""')
                append_tok(("STRING", str_val), i)
                advance_pos(next_i)
                continue
            str_val, next_i = _decode_string_literal(source, i, '"', is_c_string=False)
            append_tok(("STRING", str_val), i)
            advance_pos(next_i)
            continue

        # Character / single-quoted string literals
        if char == "'":
            if source[i : i + 3] == "'''":
                str_val, next_i = _decode_triple_quoted_string(source, i, "'''")
                append_tok(("STRING", str_val), i)
                advance_pos(next_i)
                continue
            if source[i : i + 3] == "'\\'":
                append_tok(("CHAR", "\\"), i)
                i += 3
                continue
            char_val, next_i = _decode_string_literal(source, i, "'", is_c_string=False)
            if len(char_val) == 1:
                append_tok(("CHAR", char_val), i)
            else:
                append_tok(("STRING", char_val), i)
            advance_pos(next_i)
            continue

        # Raw delimited strings: r"...", r"""...""", r#"..."#, r##"..."##
        if char in ("r", "R") and i + 1 < n and source[i + 1] in ('"', "#"):
            hashes = 0
            k = i + 1
            while k < n and source[k] == "#":
                hashes += 1
                k += 1
            if k < n and source[k] == '"':
                start_ln, start_col = line, i - line_start + 1
                if hashes == 0 and source[k : k + 3] == '"""':
                    end_q = source.find('"""', k + 3)
                    if end_q == -1:
                        raise SyntaxError(f"Unterminated raw triple-quoted string starting at line {start_ln}, col {start_col}")
                    append_tok(("STRING", source[k + 3 : end_q]), i)
                    advance_pos(end_q + 3)
                    continue
                close_seq = '"' + ("#" * hashes)
                end_q = source.find(close_seq, k + 1)
                if end_q == -1:
                    raise SyntaxError(f"Unterminated raw string literal starting at line {start_ln}, col {start_col}")
                append_tok(("STRING", source[k + 1 : end_q]), i)
                advance_pos(end_q + len(close_seq))
                continue

        # Interpolated format strings: f"Hello {expr}", f"""...""" (supports nested quotes inside {...}!)
        if char in ("f", "F") and i + 1 < n and source[i + 1] == '"':
            f_val, next_i = _decode_fstring_literal(source, i + 1)
            append_tok(("FSTRING", f_val), i)
            advance_pos(next_i)
            continue

        # Identifiers and keywords
        if char.isalpha() or char in ("_", "?", "$"):
            j = i + 1
            while j < n and (source[j].isalnum() or source[j] in ("_", "?", "$")):
                j += 1
            word = source[i:j]
            kw_type = exact_kw_map.get(word)
            if kw_type is not None:
                append_tok((kw_type, word), i)
            else:
                lkw_type = lower_kw_map.get(word.lower())
                if lkw_type is not None:
                    append_tok((lkw_type, word), i)
                else:
                    append_tok(("IDENT", word), i)
            i = j
            continue

        cur_col = i - line_start + 1
        if char == "!":
            raise SyntaxError(
                f"Unexpected '!' at line {line}, col {cur_col} "
                "(Hint: use `not(expr)` or `not expr` for boolean negation in Actor, `!=` / `<>` for inequality, or `!!` for chunk delimiters)"
            )
        # Tolerate stray ASCII control chars (< 0x20) in historical 1993 files; reject printable unknown syntax tokens cleanly
        if ord(char) < 0x20:
            i += 1
            continue
        raise SyntaxError(
            f"Unexpected character {char!r} at line {line}, col {cur_col}"
        )

    return tokens


def _tokenize(source: str) -> List[Tuple[str, str]]:
    """Tokenize actor language source code into `(token_type, token_value)` tuples."""
    return [(tt, tv) for tt, tv, _, _ in _tokenize_with_spans(source)]


# ==============================================================================
# Legacy Pythonic Parser Functions (Backward Compatibility for existing 37 tests)
# ==============================================================================


def _parse_expression(
    tokens: List[Tuple[str, str]], pos: int
) -> Tuple[Optional[Expr], int]:
    """Parse an expression starting at the given position in legacy mode."""
    if pos >= len(tokens):
        return None, pos

    token_type, token_value = tokens[pos]

    # Integer literal
    if token_type == "INTEGER":
        try:
            val = (
                int(token_value, 0)
                if token_value.startswith(("0x", "0X"))
                else int(token_value.rstrip("Ll"))
            )
        except ValueError as exc:
            raise SyntaxError(f"Invalid integer literal: {exc}") from exc
        return Integer(val), pos + 1

    # String literal
    if token_type == "STRING":
        return String(token_value), pos + 1

    # Character literal
    if token_type == "CHAR":
        return CharLiteral(token_value), pos + 1

    # Identifier - could be variable name or start of attribute access
    if token_type == "IDENT":
        left: Expr = Identifier(token_value)
        pos += 1

        # Check for binary operations: a + b, a - b, a * b, a / b, a % b, ==, !=
        while pos < len(tokens) and tokens[pos][0] in (
            "PLUS",
            "MINUS",
            "STAR",
            "SLASH",
            "MOD",
            "EQ",
            "NEQ",
            "LT",
            "GT",
            "LE",
            "GE",
        ):
            op = tokens[pos][1]
            pos += 1

            if pos >= len(tokens):
                break

            right_token_type, right_token_value = tokens[pos]

            if right_token_type == "INTEGER":
                r_val = (
                    int(right_token_value, 0)
                    if right_token_value.startswith(("0x", "0X"))
                    else int(right_token_value.rstrip("Ll"))
                )
                right = Integer(r_val)
                pos += 1
            elif right_token_type == "STRING":
                right = String(right_token_value)
                pos += 1
            elif right_token_type == "IDENT":
                right = Identifier(right_token_value)
                pos += 1
            else:
                right = Identifier(right_token_value)
                pos += 1

            left = BinaryOp(left=left, op=op, right=right)

        return left, pos

    return Identifier(token_value), pos + 1


def _parse_assignment_stmt(
    tokens: List[Tuple[str, str]], pos: int
) -> Tuple[Optional[Assignment], int]:
    """Parse an assignment statement: target ASSIGN value in legacy mode."""
    target, pos = _parse_expression(tokens, pos)

    if pos < len(tokens) and tokens[pos][0] == "ASSIGN":
        pos += 1
        value, pos = _parse_expression(tokens, pos)
        return Assignment(target, value), pos

    return target, pos


def _parse_method_body(
    tokens: List[Tuple[str, str]], pos: int
) -> Tuple[List[ASTNode], int]:
    """Parse the body of a method in legacy mode."""
    body: List[ASTNode] = []

    while pos < len(tokens) and tokens[pos][0] == "NEWLINE":
        pos += 1

    while pos < len(tokens) and tokens[pos][0] not in ("DEF", "CLASS", "EOF"):
        while pos < len(tokens) and tokens[pos][0] == "NEWLINE":
            pos += 1

        if pos >= len(tokens) or tokens[pos][0] in ("DEF", "CLASS", "EOF"):
            break

        if (
            tokens[pos][0] == "IDENT"
            and pos + 1 < len(tokens)
            and tokens[pos + 1][0] == "ASSIGN"
        ):
            assign, pos = _parse_assignment_stmt(tokens, pos)
            if isinstance(assign, Assignment):
                body.append(assign)
                continue

        if tokens[pos][0] == "RETURN":
            pos += 1
            if pos < len(tokens) and tokens[pos][0] != "NEWLINE":
                expr, pos = _parse_expression(tokens, pos)
                if expr is not None:
                    body.append(expr)
        else:
            expr, pos = _parse_expression(tokens, pos)
            if expr is not None:
                body.append(expr)

    return body, pos


def _parse_method(tokens: List[Tuple[str, str]], pos: int) -> Tuple[MethodDef, int]:
    """Parse a legacy method definition."""
    if pos >= len(tokens):
        raise SyntaxError("Expected method name")

    method_name_token_type, method_name_token_value = tokens[pos]
    if method_name_token_type != "IDENT":
        raise SyntaxError(f"Expected method name, got {method_name_token_type}")

    method_name = method_name_token_value
    pos += 1

    params: List[str] = []
    if pos < len(tokens) and tokens[pos][0] == "LPAREN":
        pos += 1
        is_init = method_name == "__init__"

        if pos < len(tokens) and tokens[pos][0] in ("IDENT", "SELF"):
            if is_init:
                pos += 1
                while pos < len(tokens) and tokens[pos][0] != "RPAREN":
                    if tokens[pos][0] == "COMMA":
                        pos += 1
                        if pos < len(tokens) and tokens[pos][0] == "IDENT":
                            params.append(tokens[pos][1])
                            pos += 1
                    else:
                        pos += 1
            else:
                while pos < len(tokens) and tokens[pos][0] != "RPAREN":
                    if tokens[pos][0] == "COMMA":
                        pos += 1
                        continue
                    if tokens[pos][0] in ("IDENT", "SELF"):
                        params.append(tokens[pos][1])
                        pos += 1
                    else:
                        pos += 1

        if pos < len(tokens) and tokens[pos][0] == "RPAREN":
            pos += 1

    if pos < len(tokens) and tokens[pos][0] == "COLON":
        pos += 1

    while pos < len(tokens) and tokens[pos][0] == "NEWLINE":
        pos += 1

    body, pos = _parse_method_body(tokens, pos)
    method = MethodDef(name=method_name, params=params, body=body)
    return method, pos


def _parse_tokens(tokens: List[Tuple[str, str]]) -> List[ClassDef]:
    """Parse a token list into AST ClassDef nodes in legacy mode."""
    classes = []
    pos = 0
    token_count = len(tokens)

    while pos < token_count:
        token_type, token_value = tokens[pos]

        if token_type == "CLASS":
            pos += 1
            if pos >= token_count:
                raise SyntaxError("Expected class name after 'class' keyword")

            name_token_type, name_token_value = tokens[pos]
            if name_token_type != "IDENT":
                raise SyntaxError(f"Expected class name, got {name_token_type}")

            class_name = name_token_value
            pos += 1

            if pos < token_count and tokens[pos][0] == "COLON":
                pos += 1

            while pos < token_count and tokens[pos][0] == "NEWLINE":
                pos += 1

            methods = []
            while pos < token_count and tokens[pos][0] not in ("CLASS", "EOF"):
                if tokens[pos][0] == "DEF":
                    pos += 1
                    method, pos = _parse_method(tokens, pos)
                    methods.append(method)
                else:
                    pos += 1

            class_def = ClassDef(name=class_name, methods=methods, bases=())
            classes.append(class_def)
        else:
            pos += 1

    return classes


# ==============================================================================
# Authentic 1993 Whitewater Actor 4.1 Parser (Pratt / Recursive-Descent)
# ==============================================================================

# Operator Precedence Levels
PREC_NONE = 0
PREC_ASSIGN = 10  # :=
PREC_LOGICAL_OR = 20  # cor, or, bitOr, bitXor
PREC_LOGICAL_AND = 30  # cand, and, bitAnd
PREC_NOT = 35  # unary boolean not (binds looser than == / < / in, tighter than cand / cor)
PREC_COMPARE = 40  # =, ==, <>, !=, ~=, <, <=, >, >=, in, ->
PREC_INTERVAL = 45  # .. (Interval start .. stop)
PREC_ADDITIVE = 50  # +, -
PREC_POINT = 55  # @ (1993 Point constructor x @ y)
PREC_MULTIPLICATIVE = 60  # *, /, div, mod, %
PREC_UNARY = 70  # -, ^
PREC_POSTFIX = 80  # [, :, ., (
PREC_PRIMARY = 90


def _get_lbp(tok: Tuple[str, str]) -> int:
    """Return left-binding power (precedence) for token in Pratt expression parsing."""
    tt, tv = tok
    if tt in ("ASSIGN", "COLON_EQUAL") and tv == ":=":
        return PREC_ASSIGN
    if tt in ("COR", "OR") or tv in ("cor", "or", "bitOr", "bitXor"):
        return PREC_LOGICAL_OR
    if tt in ("CAND", "AND") or tv in ("cand", "and", "bitAnd"):
        return PREC_LOGICAL_AND
    if tt in ("EQ", "NEQ", "ID_NEQ", "LE", "GE", "LT", "GT", "ARROW", "IN") or tv in (
        "=",
        "==",
        "<>",
        "!=",
        "~=",
        "<",
        "<=",
        ">",
        ">=",
        "in",
        "->",
    ):
        return PREC_COMPARE
    if tt == "DOT_DOT" or tv == "..":
        return PREC_INTERVAL
    if tt in ("PLUS", "MINUS") or tv in ("+", "-"):
        return PREC_ADDITIVE
    if tt == "AT_SIGN" or tv == "@":
        return PREC_POINT
    if tt in ("STAR", "SLASH", "MOD", "DIV") or tv in ("*", "/", "%", "mod", "div") or tv.lower() in ("mod", "div"):
        return PREC_MULTIPLICATIVE
    if tt in ("LBRACKET", "COLON", "DOUBLE_COLON", "DOT", "LPAREN"):
        return PREC_POSTFIX
    return PREC_NONE


_CONTEXTUAL_CALL_KEYWORDS = frozenset(
    {
        "NOW", "INHERIT", "ACTION", "PRIM", "USING", "IN", "RETURN",
        "IMPORT", "FROM", "SELECT", "CASE", "IS", "DEFAULT", "DIV", "DEF",
    }
)


class Actor1993Parser:
    """Authentic 1993 Whitewater Actor 4.1 recursive-descent and Pratt expression parser."""

    def __init__(self, source: str):
        self.source = source
        # Strip NEWLINE tokens for whitespace-free parsing while preserving exact (line, col) spans
        raw_spanned = [
            t for t in _tokenize_with_spans(source) if t[0] != "NEWLINE"
        ]
        self.tokens: List[Tuple[str, str]] = [(t[0], t[1]) for t in raw_spanned]
        self.spans: List[Tuple[int, int]] = [(t[2], t[3]) for t in raw_spanned]
        self._line_offsets: List[int] = [0]
        idx_nl = source.find("\n")
        while idx_nl != -1:
            self._line_offsets.append(idx_nl + 1)
            idx_nl = source.find("\n", idx_nl + 1)
        self.pos: int = 0
        self.current_class: str = "Object"
        self.is_meta: bool = False
        self.defined_classes: Dict[str, ClassDefNode] = {}

    def _span_to_offset(self, span: Tuple[int, int]) -> int:
        ln, col = span
        if 1 <= ln <= len(self._line_offsets):
            return min(len(self.source), self._line_offsets[ln - 1] + max(0, col - 1))
        return len(self.source)

    def _slice_source_tokens(self, start_pos: int, end_pos: int) -> str:
        if not self.spans or start_pos >= len(self.spans):
            return ""
        s_off = self._span_to_offset(self.spans[start_pos])
        if end_pos < len(self.spans):
            e_off = self._span_to_offset(self.spans[end_pos])
        else:
            e_off = len(self.source)
        return self.source[s_off:e_off].strip()

    def current_span(self) -> Tuple[int, int]:
        if 0 <= self.pos < len(self.spans):
            return self.spans[self.pos]
        if self.spans:
            return self.spans[-1]
        return (1, 1)

    def _loc_str(self, pos: Optional[int] = None) -> str:
        idx = self.pos if pos is None else pos
        if 0 <= idx < len(self.spans):
            ln, col = self.spans[idx]
            return f"line {ln}, col {col}"
        if self.spans:
            ln, col = self.spans[-1]
            return f"line {ln}, col {col}"
        return f"position {idx}"

    def _stamp(self, node: ASTNode, span: Tuple[int, int]) -> ASTNode:
        node.line, node.col = span
        return node

    def has_tokens(self) -> bool:
        return self.pos < len(self.tokens)

    def current_token(self) -> Tuple[str, str]:
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return ("EOF", "")

    def peek_token(self, offset: int = 1) -> Tuple[str, str]:
        idx = self.pos + offset
        if idx < len(self.tokens):
            return self.tokens[idx]
        return ("EOF", "")

    def advance(self) -> Tuple[str, str]:
        tok = self.current_token()
        self.pos += 1
        return tok

    def match(self, *expected_types: str) -> Optional[Tuple[str, str]]:
        if self.current_token()[0] in expected_types:
            return self.advance()
        return None

    def consume(self, expected_type: str, err_msg: str) -> Tuple[str, str]:
        tok = self.current_token()
        if tok[0] == expected_type:
            return self.advance()
        raise SyntaxError(f"{err_msg} (got {tok} at {self._loc_str()})")

    # --------------------------------------------------------------------------
    # Top-Level Script / Chunk Parser
    # --------------------------------------------------------------------------

    def parse_all(self) -> List[ASTNode]:
        """Parse all top-level statements, definitions, and evaluation chunks."""
        nodes: List[ASTNode] = []

        while self.has_tokens():
            tok_type, tok_val = self.current_token()

            # Skip stray delimiters
            if tok_type in ("BANG_BANG", "SEMICOLON"):
                self.advance()
                continue
            if tok_type == "EOF":
                break

            # Top-level dynamic class inheritance or Actor 5.0 lexical class block
            if tok_type == "INHERIT":
                node = self.parse_inherit()
                nodes.append(node)
            elif tok_type == "CLASS" and self.peek_token(1)[0] in ("IDENT", "SYMBOL"):
                node = self.parse_lexical_class()
                nodes.append(node)
            # Active compilation scoping
            elif tok_type == "NOW":
                node = self.parse_now()
                nodes.append(node)
            # Method definition
            elif tok_type == "DEF":
                node = self.parse_def()
                nodes.append(node)
            # UI Action handler definition
            elif tok_type == "ACTION":
                node = self.parse_action()
                nodes.append(node)
            # Primitive declaration
            elif tok_type == "PRIM":
                node = self.parse_prim()
                nodes.append(node)
            # Control flow
            elif tok_type == "IF":
                node = self.parse_if()
                nodes.append(node)
            elif tok_type == "SELECT" and self.peek_token(1)[0] != "LPAREN":
                node = self.parse_select()
                nodes.append(node)
            elif tok_type == "LOOP":
                node = self.parse_loop()
                nodes.append(node)
            elif tok_type == "FOR":
                node = self.parse_for()
                nodes.append(node)
            elif tok_type == "TRY":
                node = self.parse_try()
                nodes.append(node)
            elif tok_type == "CARET":
                self.advance()
                expr = self.parse_expression(PREC_NONE)
                self.match("SEMICOLON")
                self.match("BANG_BANG")
                nodes.append(ReturnNode(value=expr))
            else:
                # Expression or assignment statement at top level (e.g. Actor[#Sam] := new(Sieve)!!)
                expr = self.parse_expression(PREC_NONE)
                self.match("SEMICOLON")
                self.match("BANG_BANG")
                nodes.append(expr)

            # Consume any trailing delimiters
            while self.match("BANG_BANG", "SEMICOLON"):
                pass

        return nodes

    # --------------------------------------------------------------------------
    # Dynamic Class Inheritance: inherit(...)!!
    # --------------------------------------------------------------------------

    def parse_inherit(self) -> ClassDefNode:
        """Parse: inherit(SuperClass, #ClassName, #(ivars...), classType, nil)!!"""
        self.consume("INHERIT", "Expected 'inherit'")
        self.consume("LPAREN", "Expected '(' after 'inherit'")

        # 1. SuperClass
        super_tok = self.advance()
        if super_tok[0] == "NIL":
            super_name = "nil"
        elif super_tok[0] in ("IDENT", "SYMBOL"):
            super_name = super_tok[1].lstrip("#")
        else:
            raise SyntaxError(
                f"Expected superclass identifier in inherit(), got {super_tok}"
            )

        self.match("COMMA")

        # 2. #ClassName
        name_tok = self.advance()
        if name_tok[0] in ("SYMBOL", "IDENT"):
            class_name = name_tok[1].lstrip("#")
        else:
            raise SyntaxError(f"Expected class name in inherit(), got {name_tok}")

        self.match("COMMA")

        # 3. Instance variables #(x y z) or nil
        ivars: List[str] = []
        ivar_tok = self.current_token()

        if ivar_tok[0] == "NIL":
            self.advance()
        elif ivar_tok[0] == "HASH_LPAREN":
            self.advance()
            while self.has_tokens() and self.current_token()[0] not in (
                "RPAREN",
                "EOF",
            ):
                t = self.advance()
                if t[0] in ("IDENT", "SYMBOL"):
                    ivar = t[1].lstrip("#")
                    if ivar and ivar != ",":
                        ivars.append(ivar)
                self.match("COMMA")
            self.consume("RPAREN", "Expected ')' closing ivars array in inherit()")
        elif ivar_tok[0] == "LPAREN":
            self.advance()
            while self.has_tokens() and self.current_token()[0] not in (
                "RPAREN",
                "EOF",
            ):
                t = self.advance()
                if t[0] in ("IDENT", "SYMBOL"):
                    ivar = t[1].lstrip("#")
                    if ivar and ivar != ",":
                        ivars.append(ivar)
                self.match("COMMA")
            self.consume("RPAREN", "Expected ')' closing ivars list in inherit()")

        self.match("COMMA")

        # 4. classType (integer or nil, default 2)
        class_type = 2
        type_tok = self.current_token()
        if type_tok[0] == "INTEGER":
            class_type = int(self.advance()[1])
        elif type_tok[0] == "NIL":
            self.advance()

        self.match("COMMA")

        # 5. Reserved metadata / nil
        if self.current_token()[0] != "RPAREN":
            self.advance()

        self.consume("RPAREN", "Expected ')' closing inherit()")
        while self.match("BANG_BANG", "SEMICOLON"):
            pass

        node = ClassDefNode(
            name=class_name,
            super_name=super_name,
            ivars=ivars,
            class_type=class_type,
        )
        self.defined_classes[class_name] = node
        self.current_class = class_name
        return node

    def _parse_typed_ident_name(self, type_map: Optional[Dict[str, str]] = None) -> Optional[str]:
        """Parse an identifier/symbol with an optional `:TypeName` gradual type annotation."""
        tok = self.current_token()
        if tok[0] in ("IDENT", "SELF", "SYMBOL", "CLASS") or tok[0] in _CONTEXTUAL_CALL_KEYWORDS:
            nm = self.advance()[1].lstrip("#")
            if self.current_token()[0] == "COLON" and self.peek_token(1)[0] in ("IDENT", "SYMBOL", "CLASS"):
                self.advance()  # consume ':'
                t_nm = self.advance()[1].lstrip("#")
                if self.current_token()[0] == "LBRACKET":
                    # Generic parameter like Array[Int] or Dictionary[Symbol, Int]
                    self.advance()
                    depth_b = 1
                    g_parts = [t_nm, "["]
                    while self.has_tokens() and depth_b > 0:
                        gt = self.advance()
                        if gt[0] == "LBRACKET":
                            depth_b += 1
                        elif gt[0] == "RBRACKET":
                            depth_b -= 1
                        g_parts.append(gt[1])
                    t_nm = "".join(g_parts)
                if type_map is not None:
                    type_map[nm] = t_nm
            return nm
        return None

    def parse_lexical_class(self) -> ClassDefNode:
        """Parse Actor 5.0 lexical class block:
        `class SubName(SuperName) #(#ivar1 #ivar2) { Def m(self) { ... } }`
        or `class SubName [ivar1:Int, ivar2:String] { ... }`.
        """
        span = self.current_span()
        self.consume("CLASS", "Expected 'class'")
        name_tok = self.advance()
        if name_tok[0] not in ("IDENT", "SYMBOL"):
            raise SyntaxError(f"Expected class name after 'class', got {name_tok} at {self._loc_str()}")
        class_name = name_tok[1].lstrip("#")

        super_name = "Object"
        if self.match("LPAREN"):
            if self.current_token()[0] != "RPAREN":
                s_tok = self.advance()
                super_name = "nil" if s_tok[0] == "NIL" else s_tok[1].lstrip("#")
            self.consume("RPAREN", "Expected ')' after superclass name")
        elif self.match("COLON"):
            s_tok = self.advance()
            super_name = s_tok[1].lstrip("#")
        elif self.current_token()[0] == "IDENT" and self.current_token()[1] == "extends":
            self.advance()
            s_tok = self.advance()
            super_name = s_tok[1].lstrip("#")

        ivars: List[str] = []
        ivar_types: Dict[str, str] = {}
        if self.current_token()[0] in ("HASH_LPAREN", "LBRACKET"):
            close_tt = "RPAREN" if self.advance()[0] == "HASH_LPAREN" else "RBRACKET"
            while self.has_tokens() and self.current_token()[0] not in (close_tt, "EOF"):
                if self.match("COMMA"):
                    continue
                iv_nm = self._parse_typed_ident_name(ivar_types)
                if iv_nm:
                    ivars.append(iv_nm)
                else:
                    self.advance()
                self.match("COMMA")
            self.consume(close_tt, f"Expected closing delimiter for ivar list on class '{class_name}'")

        self.consume("LBRACE", f"Expected '{{' starting lexical body of class '{class_name}'")
        node = ClassDefNode(
            name=class_name,
            super_name=super_name,
            ivars=ivars,
            class_type=2,
        )
        node.ivar_types = ivar_types  # type: ignore[attr-defined]
        self._stamp(node, span)

        prev_class = self.current_class
        self.defined_classes[class_name] = node
        self.current_class = class_name
        try:
            while self.has_tokens() and self.current_token()[0] not in ("RBRACE", "EOF"):
                if self.match("SEMICOLON", "BANG_BANG"):
                    continue
                tt = self.current_token()[0]
                if tt == "DEF":
                    self.parse_def()
                elif tt == "ACTION":
                    self.parse_action()
                elif tt == "PRIM":
                    self.parse_prim()
                else:
                    raise SyntaxError(
                        f"Expected 'Def', 'Action', or 'Prim' inside class '{class_name}' (got {self.current_token()} at {self._loc_str()})"
                    )
        finally:
            self.current_class = prev_class

        self.consume("RBRACE", f"Expected '}}' closing lexical class '{class_name}'")
        while self.match("BANG_BANG", "SEMICOLON"):
            pass
        return node

    # --------------------------------------------------------------------------
    # Active Compilation Scoping: now(...)!!
    # --------------------------------------------------------------------------

    def parse_now(self) -> NowNode:
        """Parse: now(ClassName)!! or now(class(ClassName))!!"""
        self.consume("NOW", "Expected 'now'")
        self.consume("LPAREN", "Expected '(' after 'now'")

        # Check for metaclass scoping: now(class(ClassName))
        if self.current_token()[0] == "CLASS" or (
            self.current_token()[0] == "IDENT" and self.current_token()[1] == "class"
        ):
            self.advance()
            self.consume("LPAREN", "Expected '(' after 'class' in now()")
            target_tok = self.advance()
            target_class = target_tok[1].lstrip("#")
            is_meta = True
            self.consume("RPAREN", "Expected ')' closing now(class(...))")
        else:
            target_tok = self.advance()
            target_class = target_tok[1].lstrip("#")
            is_meta = target_class.endswith("Class") and len(target_class) > 5

        self.consume("RPAREN", "Expected ')' closing now()")
        while self.match("BANG_BANG", "SEMICOLON"):
            pass

        self.current_class = target_class
        self.is_meta = is_meta

        if target_class not in self.defined_classes:
            self.defined_classes[target_class] = ClassDefNode(name=target_class)

        return NowNode(target_class=target_class, is_meta=is_meta)

    # --------------------------------------------------------------------------
    # Method Definition: Def name(self, args | locals) { ... }!!
    # --------------------------------------------------------------------------

    def parse_def(self) -> MethodDefNode:
        """Parse method definition supporting 1993 Actor 4.1 AND Actor 5.0 flexible pipes & optional type annotations."""
        def_start_pos = self.pos
        span = self.current_span()
        self.consume("DEF", "Expected 'Def'")

        name_tok = self.advance()
        method_name = name_tok[1].lstrip("#")

        self.consume("LPAREN", "Expected '(' after method name")

        receiver = "self"
        params: List[str] = []
        locals_list: List[str] = []
        param_types: Dict[str, str] = {}
        local_types: Dict[str, str] = {}
        return_type: Optional[str] = None

        if self.current_token()[0] != "RPAREN":
            if self.current_token()[0] == "PIPE":
                # Def m(| loc1, loc2)
                pass
            else:
                r_nm = self._parse_typed_ident_name(param_types)
                if r_nm is not None:
                    receiver = r_nm
                self.match("COMMA")

            # Arguments before '|'
            while self.has_tokens() and self.current_token()[0] not in (
                "PIPE",
                "RPAREN",
            ):
                p_nm = self._parse_typed_ident_name(param_types)
                if p_nm is not None:
                    params.append(p_nm)
                else:
                    self.advance()
                self.match("COMMA")

            # Local variables after '|' inside signature parens
            if self.match("PIPE"):
                while self.has_tokens() and self.current_token()[0] != "RPAREN":
                    l_nm = self._parse_typed_ident_name(local_types)
                    if l_nm is not None:
                        locals_list.append(l_nm)
                    else:
                        self.advance()
                    self.match("COMMA")

        self.consume("RPAREN", "Expected ')' closing method signature")

        # Optional return type annotation: `-> Float` or `:Float`
        if self.match("ARROW") or (self.current_token()[0] == "COLON" and self.peek_token(1)[0] in ("IDENT", "SYMBOL")):
            if self.tokens[self.pos - 1][0] != "ARROW":
                self.advance()
            rt_tok = self.advance()
            return_type = rt_tok[1].lstrip("#")

        self.match("SEMICOLON")

        # Actor 5.0 flexible pipe position #2: `Def m(self, a) | loc1, loc2 | { ... }`
        if self.match("PIPE"):
            while self.has_tokens() and self.current_token()[0] not in ("PIPE", "LBRACE", "EOF"):
                l_nm = self._parse_typed_ident_name(local_types)
                if l_nm is not None:
                    locals_list.append(l_nm)
                else:
                    self.advance()
                self.match("COMMA")
            self.consume(
                "PIPE",
                "Expected closing '|' after local declarations (use `Def m(self, arg | local1, local2) { ... }` or `Def m(self, arg) | local1, local2 | { ... }`)",
            )

        self.consume("LBRACE", "Expected '{' starting method body")

        # Actor 5.0 flexible pipe position #3 (Smalltalk-80 style): `Def m(self, a) { | loc1, loc2 | ... }`
        if self.match("PIPE"):
            while self.has_tokens() and self.current_token()[0] not in ("PIPE", "RBRACE", "EOF"):
                l_nm = self._parse_typed_ident_name(local_types)
                if l_nm is not None:
                    locals_list.append(l_nm)
                else:
                    self.advance()
                self.match("COMMA")
            self.consume("PIPE", "Expected closing '|' after local declarations inside '{ | ... |'")

        body = self.parse_statement_list(stop_tokens=("RBRACE", "EOF"))

        self.consume("RBRACE", "Expected '}' closing method body")
        def_end_pos = self.pos
        raw_method_src = self._slice_source_tokens(def_start_pos, def_end_pos)
        if raw_method_src and not raw_method_src.endswith("!!"):
            raw_method_src = raw_method_src.rstrip("!").rstrip() + "!!"

        # Implicit return of self if no explicit ReturnNode at end
        if not body or not isinstance(body[-1], ReturnNode):
            body.append(ReturnNode(value=Identifier("self")))

        while self.match("BANG_BANG", "SEMICOLON"):
            pass

        method_node = MethodDefNode(
            class_name=self.current_class,
            method_name=method_name,
            receiver=receiver,
            params=params,
            locals=locals_list,
            body=body,
            return_type=return_type,
        )
        method_node.param_types = param_types  # type: ignore[attr-defined]
        method_node.local_types = local_types  # type: ignore[attr-defined]
        if raw_method_src:
            method_node.source = raw_method_src  # type: ignore[attr-defined]
        self._stamp(method_node, span)

        if self.current_class in self.defined_classes:
            self.defined_classes[self.current_class].methods.append(method_node)

        return method_node

    # --------------------------------------------------------------------------
    # UI Event Action Handler: Action name(self, msg) #[selectors] { ... }!!
    # --------------------------------------------------------------------------

    def parse_action(self) -> MethodDefNode:
        """Parse: Action actionName(self, msg) #[selectors] { body }!!"""
        self.consume("ACTION", "Expected 'Action'")

        name_tok = self.advance()
        action_name = name_tok[1].lstrip("#")

        self.consume("LPAREN", "Expected '(' after Action name")

        receiver = "self"
        if self.current_token()[0] in ("IDENT", "SELF", "SYMBOL", "CLASS"):
            receiver = self.advance()[1].lstrip("#")

        self.match("COMMA")

        msg_param = "msg"
        if self.current_token()[0] in ("IDENT", "SYMBOL", "CLASS"):
            msg_param = self.advance()[1].lstrip("#")

        locals_list: List[str] = []
        if self.match("PIPE"):
            while self.has_tokens() and self.current_token()[0] != "RPAREN":
                if self.current_token()[0] in ("IDENT", "SYMBOL", "CLASS"):
                    locals_list.append(self.advance()[1].lstrip("#"))
                else:
                    self.advance()
                self.match("COMMA")

        self.consume("RPAREN", "Expected ')' closing Action signature")

        selectors = self.parse_range_collection()

        self.match("SEMICOLON")
        self.consume("LBRACE", "Expected '{' starting Action body")

        body = self.parse_statement_list(stop_tokens=("RBRACE", "EOF"))

        self.consume("RBRACE", "Expected '}' closing Action body")

        if not body or not isinstance(body[-1], ReturnNode):
            body.append(ReturnNode(value=Identifier("self")))

        while self.match("BANG_BANG", "SEMICOLON"):
            pass

        action_node = MethodDefNode(
            class_name=self.current_class,
            method_name=action_name,
            receiver=receiver,
            params=[msg_param],
            locals=locals_list,
            body=body,
            is_action=True,
            action_selectors=selectors,
        )

        if self.current_class in self.defined_classes:
            self.defined_classes[self.current_class].methods.append(action_node)

        return action_node

    # --------------------------------------------------------------------------
    # Primitive Declaration: Prim name(self, args):ReturnType!!
    # --------------------------------------------------------------------------

    def parse_prim(self) -> PrimDefNode:
        """Parse: Prim name(self, args):ReturnType!!"""
        self.consume("PRIM", "Expected 'Prim'")

        name_tok = self.advance()
        method_name = name_tok[1].lstrip("#")

        self.consume("LPAREN", "Expected '(' after Prim name")

        receiver = "self"
        params: List[str] = []

        if self.current_token()[0] != "RPAREN":
            if self.current_token()[0] in ("IDENT", "SELF", "SYMBOL", "CLASS"):
                receiver = self.advance()[1].lstrip("#")

            self.match("COMMA")

            while self.has_tokens() and self.current_token()[0] != "RPAREN":
                if self.current_token()[0] in ("IDENT", "SYMBOL", "CLASS"):
                    params.append(self.advance()[1].lstrip("#"))
                else:
                    self.advance()
                self.match("COMMA")

        self.consume("RPAREN", "Expected ')' closing Prim signature")
        self.consume("COLON", "Expected ':' before Prim return type")

        type_tok = self.advance()
        return_type = type_tok[1].lstrip("#")

        while self.match("BANG_BANG", "SEMICOLON"):
            pass

        prim_node = PrimDefNode(
            class_name=self.current_class,
            method_name=method_name,
            receiver=receiver,
            params=params,
            return_type=return_type,
        )

        if self.current_class in self.defined_classes:
            self.defined_classes[self.current_class].methods.append(prim_node)

        return prim_node

    # --------------------------------------------------------------------------
    # Literal Arrays and Range Collections
    # --------------------------------------------------------------------------

    def parse_range_collection(self) -> RangeCollectionNode:
        """Parse literal range collection: #[ 102-106 ], #[ #btn->#selected ]."""
        self.consume("HASH_LBRACKET", "Expected '#['")
        elements: List[Any] = []

        while self.has_tokens() and self.current_token()[0] not in ("RBRACKET", "EOF"):
            if self.current_token()[0] == "COMMA":
                self.advance()
                continue

            tok = self.advance()
            val = tok[1]

            # Range: INTEGER - INTEGER
            if (
                tok[0] == "INTEGER"
                and self.current_token()[0] == "MINUS"
                and self.peek_token()[0] == "INTEGER"
            ):
                self.advance()  # consume MINUS
                end_tok = self.advance()
                elements.append(("range", int(val), int(end_tok[1])))
                self.match("COMMA")
                continue

            # Association: atom -> atom
            if self.current_token()[0] == "ARROW":
                self.advance()  # consume ARROW
                val2_tok = self.advance()
                elements.append(("assoc", val.lstrip("#"), val2_tok[1].lstrip("#")))
                self.match("COMMA")
                continue

            # Discrete selector atom
            if tok[0] == "INTEGER":
                elements.append(int(val))
            elif tok[0] in ("SYMBOL", "IDENT"):
                elements.append(val.lstrip("#"))
            else:
                elements.append(val)

            self.match("COMMA")

        self.consume("RBRACKET", "Expected ']' closing '#['")
        return RangeCollectionNode(elements=elements)

    def parse_literal_array(self) -> ArrayLiteralNode:
        """Parse literal array: #( item1 item2 ... )."""
        self.consume("HASH_LPAREN", "Expected '#('")
        elements: List[ASTNode] = []

        while self.has_tokens() and self.current_token()[0] not in ("RPAREN", "EOF"):
            if self.current_token()[0] == "COMMA":
                self.advance()
                continue

            tok = self.current_token()
            if tok[0] == "HASH_LPAREN":
                elements.append(self.parse_literal_array())
            elif tok[0] == "MINUS" and self.peek_token()[0] in ("INTEGER", "REAL"):
                self.advance()  # consume MINUS
                num_tok = self.advance()
                if num_tok[0] == "INTEGER":
                    val = (
                        int(num_tok[1], 0)
                        if num_tok[1].startswith(("0x", "0X"))
                        else int(num_tok[1].rstrip("Ll"))
                    )
                    elements.append(Integer(-val))
                else:
                    elements.append(RealLiteral(-float(num_tok[1])))
            elif tok[0] == "INTEGER":
                val = (
                    int(tok[1], 0)
                    if tok[1].startswith(("0x", "0X"))
                    else int(tok[1].rstrip("Ll"))
                )
                self.advance()
                elements.append(Integer(val))
            elif tok[0] == "REAL":
                elements.append(RealLiteral(float(self.advance()[1])))
            elif tok[0] == "STRING":
                elements.append(String(self.advance()[1]))
            elif tok[0] == "SYMBOL":
                elements.append(SymbolLiteralNode(name=self.advance()[1].lstrip("#")))
            elif tok[0] == "IDENT":
                elements.append(Identifier(self.advance()[1]))
            elif tok[0] == "NIL":
                self.advance()
                elements.append(NilLiteral())
            elif tok[0] == "TRUE":
                self.advance()
                elements.append(BooleanLiteral(True))
            elif tok[0] == "FALSE":
                self.advance()
                elements.append(BooleanLiteral(False))
            else:
                elements.append(Identifier(self.advance()[1]))

            self.match("COMMA")

        self.consume("RPAREN", "Expected ')' closing '#('")
        return ArrayLiteralNode(elements=elements)

    # --------------------------------------------------------------------------
    # Block Closure: {using(params | locals) statements; }
    # --------------------------------------------------------------------------

    def parse_dict_literal(self) -> DictLiteralNode:
        """Parse Actor 5.0 dictionary literal: `#{ #k1: v1, "k2" -> v2 }`."""
        self.consume("HASH_LBRACE", "Expected '#{'")
        pairs: List[Tuple[ASTNode, ASTNode]] = []
        while self.has_tokens() and self.current_token()[0] not in ("RBRACE", "EOF"):
            if self.match("COMMA", "SEMICOLON"):
                continue
            # Allow bare `ident: val` or contextual keyword `error: val` shorthand in `#{ ok: true, select: 5 }`!
            if (
                (self.current_token()[0] in ("IDENT", "CLASS") or self.current_token()[0] in _CONTEXTUAL_CALL_KEYWORDS)
                and self.peek_token(1)[0] == "COLON"
            ):
                k_name = self.advance()[1]
                self.advance()  # consume ':'
                k_expr: ASTNode = SymbolLiteralNode(name=k_name)
                v_expr = self.parse_expression(PREC_NONE)
                pairs.append((k_expr, v_expr))
                self.match("COMMA", "SEMICOLON")
                continue
            # Otherwise parse key expression stopping before top-level `:` or `->`
            prev_stop = getattr(self, "_stop_at_dict_sep", False)
            self._stop_at_dict_sep = True
            try:
                expr = self.parse_expression(PREC_NONE)
            finally:
                self._stop_at_dict_sep = prev_stop
            if self.match("COLON", "ARROW"):
                v_expr = self.parse_expression(PREC_NONE)
                pairs.append((expr, v_expr))
            else:
                raise SyntaxError(
                    f"Expected ':' or '->' separating key and value in '#{{...}}' dictionary literal at {self._loc_str()}"
                )
            self.match("COMMA", "SEMICOLON")
        self.consume("RBRACE", "Expected '}' closing '#{' dictionary literal")
        return DictLiteralNode(pairs=pairs)

    def parse_list_literal(self) -> ListLiteralNode:
        """Parse Actor 5.0 mutable OrderedCollection literal: `[e1, e2, ...]`."""
        self.consume("LBRACKET", "Expected '['")
        elements: List[ASTNode] = []
        while self.has_tokens() and self.current_token()[0] not in ("RBRACKET", "EOF"):
            if self.match("COMMA"):
                continue
            elements.append(self.parse_expression(PREC_NONE))
            self.match("COMMA")
        self.consume("RBRACKET", "Expected ']' closing list literal")
        return ListLiteralNode(elements=elements)

    def _parse_fstring(self, template: str) -> ASTNode:
        """Desugar `f"Hello {name}, total={a + b}"` into expression concatenation AST."""
        parts: List[ASTNode] = []
        buf: List[str] = []
        i = 0
        n = len(template)
        while i < n:
            ch = template[i]
            if ch == "{":
                if i + 1 < n and template[i + 1] == "{":
                    buf.append("{")
                    i += 2
                    continue
                if buf:
                    parts.append(String("".join(buf)))
                    buf = []
                depth = 1
                j = i + 1
                in_q: Optional[str] = None
                while j < n and depth > 0:
                    cj = template[j]
                    if in_q is not None:
                        if cj == "\\" and j + 1 < n:
                            j += 2
                            continue
                        if cj == in_q:
                            in_q = None
                    else:
                        if cj in ('"', "'"):
                            in_q = cj
                        elif cj == "{":
                            depth += 1
                        elif cj == "}":
                            depth -= 1
                            if depth == 0:
                                break
                    j += 1
                if depth != 0:
                    raise SyntaxError(f"Unclosed '{{' in f-string literal at {self._loc_str()}")
                expr_src = template[i + 1 : j].strip()
                if not expr_src:
                    raise SyntaxError(f"Empty '{{}}' interpolation in f-string at {self._loc_str()}")
                sub_expr = Actor1993Parser(expr_src).parse_expression(PREC_NONE)
                parts.append(CallNode(func=Identifier("asString"), args=[sub_expr]))
                i = j + 1
                continue
            if ch == "}" and i + 1 < n and template[i + 1] == "}":
                buf.append("}")
                i += 2
                continue
            buf.append(ch)
            i += 1
        if buf or not parts:
            parts.append(String("".join(buf)))
        acc = parts[0]
        for nxt_p in parts[1:]:
            acc = BinaryOp(left=acc, op="+", right=nxt_p)
        return acc

    def parse_block_closure(self) -> BlockNode:
        """Parse block closure: `{using(args | locals) body}`, `{ :x, :y | body }`, `{ | loc | body }`, or `{ body }`."""
        self.consume("LBRACE", "Expected '{'")
        params: List[str] = []
        locals_list: List[str] = []

        if self.match("USING"):
            self.consume("LPAREN", "Expected '(' after 'using'")

            while self.has_tokens() and self.current_token()[0] not in (
                "PIPE",
                "RPAREN",
            ):
                p_nm = self._parse_typed_ident_name()
                if p_nm is not None:
                    params.append(p_nm)
                else:
                    self.advance()
                self.match("COMMA")

            if self.match("PIPE"):
                while self.has_tokens() and self.current_token()[0] != "RPAREN":
                    l_nm = self._parse_typed_ident_name()
                    if l_nm is not None:
                        locals_list.append(l_nm)
                    else:
                        self.advance()
                    self.match("COMMA")

            self.consume("RPAREN", "Expected ')' closing using(...)")
        elif self.current_token()[0] == "COLON":
            # Smalltalk-80 block parameter sugar: `{ :x :y | body }` or `{ :x, :y | body }`
            while self.match("COLON"):
                if self.current_token()[0] in ("IDENT", "SELF", "SYMBOL", "CLASS") or self.current_token()[0] in _CONTEXTUAL_CALL_KEYWORDS:
                    params.append(self.advance()[1].lstrip("#"))
                self.match("COMMA")
            self.consume("PIPE", "Expected '|' after ':param' declarations in block closure")
        elif self.match("PIPE"):
            # `{ | loc1, loc2 | body }`
            while self.has_tokens() and self.current_token()[0] not in ("PIPE", "RBRACE", "EOF"):
                l_nm = self._parse_typed_ident_name()
                if l_nm is not None:
                    locals_list.append(l_nm)
                else:
                    self.advance()
                self.match("COMMA")
            self.consume("PIPE", "Expected closing '|' in block local header")

        body = self.parse_statement_list(stop_tokens=("RBRACE", "EOF"))
        self.consume("RBRACE", "Expected '}' closing block closure")

        return BlockNode(params=params, locals=locals_list, body=body)

    # --------------------------------------------------------------------------
    # Control Flow Statements
    # --------------------------------------------------------------------------

    def parse_statement_list(self, stop_tokens: Tuple[str, ...]) -> List[ASTNode]:
        """Parse statements separated by semicolons until a stop token is encountered."""
        stmts: List[ASTNode] = []

        while (
            self.has_tokens()
            and self.current_token()[0] not in stop_tokens
            and self.current_token()[0] != "EOF"
        ):
            if self.current_token()[0] == "SEMICOLON":
                self.advance()
                continue

            tt = self.current_token()[0]

            if tt == "IF":
                stmts.append(self.parse_if())
            elif tt == "SELECT" and self.peek_token(1)[0] != "LPAREN":
                stmts.append(self.parse_select())
            elif tt == "LOOP":
                stmts.append(self.parse_loop())
            elif tt == "FOR":
                stmts.append(self.parse_for())
            elif tt == "TRY":
                stmts.append(self.parse_try())
            elif tt == "BREAK":
                span = self.current_span()
                self.advance()
                self.match("SEMICOLON")
                stmts.append(self._stamp(BreakNode(), span))
            elif tt == "CONTINUE":
                span = self.current_span()
                self.advance()
                self.match("SEMICOLON")
                stmts.append(self._stamp(ContinueNode(), span))
            elif tt == "CARET":
                self.advance()
                if (
                    self.current_token()[0] not in stop_tokens
                    and self.current_token()[0] != "SEMICOLON"
                ):
                    expr = self.parse_expression(PREC_NONE)
                    stmts.append(ReturnNode(value=expr))
                else:
                    stmts.append(ReturnNode(value=None))
                self.match("SEMICOLON")
            elif tt == "RETURN":
                self.advance()
                if (
                    self.current_token()[0] not in stop_tokens
                    and self.current_token()[0] != "SEMICOLON"
                ):
                    expr = self.parse_expression(PREC_NONE)
                    stmts.append(ReturnNode(value=expr))
                else:
                    stmts.append(ReturnNode(value=None))
                self.match("SEMICOLON")
            else:
                expr = self.parse_expression(PREC_NONE)
                stmts.append(expr)
                self.match("SEMICOLON")

        return stmts

    def parse_if(self) -> IfNode:
        """Parse: `if cond then stmts [elif cond2 then stmts2 ...] [else stmts] endif;` (also brace-style `if (cond) { ... }`)."""
        span = self.current_span()
        self.consume("IF", "Expected 'if'")
        test = self.parse_expression(PREC_NONE)
        if self.current_token()[0] == "LBRACE":
            self.advance()
            body = self.parse_statement_list(stop_tokens=("RBRACE", "EOF"))
            self.consume("RBRACE", "Expected '}' closing if block")
            orelse: List[ASTNode] = []
            if self.match("ELIF"):
                # Reuse brace/then elif chain by rewinding IF-equivalent parse
                orelse = [self._parse_elif_chain()]
            elif self.match("ELSE"):
                if self.match("IF"):
                    self.pos -= 1
                    orelse = [self.parse_if()]
                else:
                    self.consume("LBRACE", "Expected '{' after 'else'")
                    orelse = self.parse_statement_list(stop_tokens=("RBRACE", "EOF"))
                    self.consume("RBRACE", "Expected '}' closing else block")
            self.match("SEMICOLON")
            return self._stamp(IfNode(test=test, body=body, orelse=orelse), span)

        self.consume("THEN", "Expected 'then' after if condition")
        body = self.parse_statement_list(stop_tokens=("ELIF", "ELSE", "ENDIF", "EOF"))
        orelse = []

        if self.match("ELIF"):
            orelse = [self._parse_elif_chain()]
        elif self.match("ELSE"):
            orelse = self.parse_statement_list(stop_tokens=("ENDIF", "EOF"))
            self.consume("ENDIF", "Expected 'endif' terminating if statement")
        else:
            self.consume("ENDIF", "Expected 'endif' terminating if statement")
        self.match("SEMICOLON")

        return self._stamp(IfNode(test=test, body=body, orelse=orelse), span)

    def _parse_elif_chain(self) -> IfNode:
        span = self.current_span()
        test = self.parse_expression(PREC_NONE)
        if self.current_token()[0] == "LBRACE":
            self.advance()
            body = self.parse_statement_list(stop_tokens=("RBRACE", "EOF"))
            self.consume("RBRACE", "Expected '}' closing elif block")
            orelse: List[ASTNode] = []
            if self.match("ELIF"):
                orelse = [self._parse_elif_chain()]
            elif self.match("ELSE"):
                if self.match("IF"):
                    self.pos -= 1
                    orelse = [self.parse_if()]
                else:
                    self.consume("LBRACE", "Expected '{' after 'else'")
                    orelse = self.parse_statement_list(stop_tokens=("RBRACE", "EOF"))
                    self.consume("RBRACE", "Expected '}' closing else block")
            return self._stamp(IfNode(test=test, body=body, orelse=orelse), span)

        self.consume("THEN", "Expected 'then' after elif condition")
        body = self.parse_statement_list(stop_tokens=("ELIF", "ELSE", "ENDIF", "EOF"))
        orelse = []
        if self.match("ELIF"):
            orelse = [self._parse_elif_chain()]
        elif self.match("ELSE"):
            orelse = self.parse_statement_list(stop_tokens=("ENDIF", "EOF"))
            self.consume("ENDIF", "Expected 'endif' terminating if/elif statement")
        else:
            self.consume("ENDIF", "Expected 'endif' terminating if/elif statement")
        return self._stamp(IfNode(test=test, body=body, orelse=orelse), span)

    def parse_for(self) -> ForInNode:
        """Parse: `for x in expr [begin] stmts endLoop;` (or `endFor;` or `for (x in expr) { stmts }`)."""
        span = self.current_span()
        self.consume("FOR", "Expected 'for'")
        has_paren = bool(self.match("LPAREN"))
        var_nm = self._parse_typed_ident_name()
        if not var_nm:
            raise SyntaxError(f"Expected loop variable name after 'for' at {self._loc_str()}")
        if not (self.match("IN") or (self.current_token()[1] == "in" and self.advance())):
            raise SyntaxError(f"Expected 'in' after loop variable '{var_nm}' in 'for' loop at {self._loc_str()}")
        # Parse iterable without consuming `in` again; stop at `)` / `BEGIN` / `{`
        iterable = self.parse_expression(PREC_NONE)
        if has_paren:
            self.consume("RPAREN", "Expected ')' closing for(...) header")
        if self.match("LBRACE"):
            body = self.parse_statement_list(stop_tokens=("RBRACE", "EOF"))
            self.consume("RBRACE", "Expected '}' closing for loop body")
            self.match("SEMICOLON")
            return self._stamp(ForInNode(var_name=var_nm, iterable=iterable, body=body), span)
        self.match("BEGIN")
        body = self.parse_statement_list(stop_tokens=("ENDLOOP", "ENDFOR", "EOF"))
        if not self.match("ENDLOOP", "ENDFOR"):
            raise SyntaxError(f"Expected 'endLoop' or 'endFor' terminating for loop at {self._loc_str()}")
        self.match("SEMICOLON")
        return self._stamp(ForInNode(var_name=var_nm, iterable=iterable, body=body), span)

    def parse_try(self) -> TryCatchNode:
        """Parse: `try stmts catch [(]err[:Type][)] [begin] handler_stmts [finally fin_stmts] endTry;` (or brace style)."""
        span = self.current_span()
        self.consume("TRY", "Expected 'try'")
        brace_mode = bool(self.match("LBRACE"))
        if brace_mode:
            body = self.parse_statement_list(stop_tokens=("RBRACE", "EOF"))
            self.consume("RBRACE", "Expected '}' closing try block")
        else:
            self.match("BEGIN")
            body = self.parse_statement_list(stop_tokens=("CATCH", "FINALLY", "ENDTRY", "EOF"))

        err_var = "err"
        err_type: Optional[str] = None
        catch_body: List[ASTNode] = []
        finally_body: List[ASTNode] = []

        if self.match("CATCH"):
            has_p = bool(self.match("LPAREN"))
            t_map: Dict[str, str] = {}
            if self.current_token()[0] not in ("LBRACE", "BEGIN", "RPAREN"):
                ev = self._parse_typed_ident_name(t_map)
                if ev:
                    err_var = ev
                    err_type = t_map.get(ev)
            if has_p:
                self.consume("RPAREN", "Expected ')' after catch parameter")
            if self.match("LBRACE"):
                catch_body = self.parse_statement_list(stop_tokens=("RBRACE", "EOF"))
                self.consume("RBRACE", "Expected '}' closing catch block")
            else:
                self.match("BEGIN")
                catch_body = self.parse_statement_list(stop_tokens=("FINALLY", "ENDTRY", "EOF"))

        if self.match("FINALLY"):
            if self.match("LBRACE"):
                finally_body = self.parse_statement_list(stop_tokens=("RBRACE", "EOF"))
                self.consume("RBRACE", "Expected '}' closing finally block")
            else:
                self.match("BEGIN")
                finally_body = self.parse_statement_list(stop_tokens=("ENDTRY", "EOF"))

        if not brace_mode:
            self.consume("ENDTRY", "Expected 'endTry' terminating try statement")
        else:
            self.match("ENDTRY")
        self.match("SEMICOLON")
        return self._stamp(
            TryCatchNode(
                body=body,
                err_var=err_var,
                err_type=err_type,
                catch_body=catch_body,
                finally_body=finally_body,
            ),
            span,
        )

    def parse_select(self) -> ASTNode:
        """Parse authentic 1993 Actor multi-way `select ... case cond is stmts [default stmts] endCase ... endSelect;`."""
        span = self.current_span()
        self.consume("SELECT", "Expected 'select'")
        cases: List[Tuple[ASTNode, List[ASTNode]]] = []
        default_body: List[ASTNode] = []

        while self.has_tokens() and self.current_token()[0] not in ("ENDSELECT", "EOF"):
            if self.current_token()[0] == "SEMICOLON":
                self.advance()
                continue
            if self.match("CASE"):
                if self.match("DEFAULT"):
                    self.match("IS")
                    default_body = self.parse_statement_list(
                        stop_tokens=("ENDCASE", "CASE", "DEFAULT", "ENDSELECT", "EOF")
                    )
                else:
                    cond_parts: List[ASTNode] = [self.parse_expression(PREC_NONE)]
                    while self.match("COMMA"):
                        cond_parts.append(self.parse_expression(PREC_NONE))
                    cond: ASTNode = cond_parts[0]
                    for extra in cond_parts[1:]:
                        cond = BinaryOp(left=cond, op="cor", right=extra)
                    self.consume("IS", "Expected 'is' after 'case' expression in select")
                    c_body = self.parse_statement_list(
                        stop_tokens=("ENDCASE", "CASE", "DEFAULT", "ENDSELECT", "EOF")
                    )
                    cases.append((cond, c_body))
                if self.match("ENDCASE"):
                    self.match("SEMICOLON")
            elif self.match("DEFAULT"):
                self.match("IS")
                default_body = self.parse_statement_list(
                    stop_tokens=("ENDCASE", "ENDSELECT", "EOF")
                )
                if self.match("ENDCASE"):
                    self.match("SEMICOLON")
            else:
                raise SyntaxError(
                    f"Expected 'case' or 'endSelect' in select statement (got {self.current_token()} at {self._loc_str()})"
                )

        self.consume("ENDSELECT", "Expected 'endSelect' terminating select statement")
        self.match("SEMICOLON")

        cur_else: List[ASTNode] = default_body
        for c_cond, c_body in reversed(cases):
            cur_else = [self._stamp(IfNode(test=c_cond, body=c_body, orelse=cur_else), span)]
        if cur_else:
            return cur_else[0]
        return self._stamp(NilLiteral(), span)

    def parse_loop(self) -> LoopNode:
        """Parse: loop [pre;] while cond [begin] body; endLoop;"""
        self.consume("LOOP", "Expected 'loop'")
        pre_statements: List[ASTNode] = []
        body_statements: List[ASTNode] = []
        cond_expr: Optional[ASTNode] = None
        test_at_end = False

        if self.match("WHILE"):
            cond_expr = self.parse_expression(PREC_NONE)
            self.match("BEGIN")
            body_statements = self.parse_statement_list(stop_tokens=("ENDLOOP", "EOF"))
        else:
            stmts = self.parse_statement_list(stop_tokens=("WHILE", "ENDLOOP", "EOF"))
            if self.match("WHILE"):
                cond_expr = self.parse_expression(PREC_NONE)
                if self.match("BEGIN"):
                    pre_statements = stmts
                    body_statements = self.parse_statement_list(
                        stop_tokens=("ENDLOOP", "EOF")
                    )
                elif self.current_token()[0] == "ENDLOOP":
                    test_at_end = True
                    body_statements = stmts
                else:
                    pre_statements = stmts
                    body_statements = self.parse_statement_list(
                        stop_tokens=("ENDLOOP", "EOF")
                    )
            else:
                raise SyntaxError("Expected 'while' in loop construct")

        self.consume("ENDLOOP", "Expected 'endLoop' terminating loop")
        self.match("SEMICOLON")

        return LoopNode(
            pre=pre_statements,
            cond=cond_expr,
            body=body_statements,
            test_at_end=test_at_end,
        )

    # --------------------------------------------------------------------------
    # Pratt Expression Parser
    # --------------------------------------------------------------------------

    def parse_expression(self, rbp: int = PREC_NONE) -> ASTNode:
        """Pratt expression parser climbing precedence with right-binding power rbp."""
        depth = getattr(self, "_expr_depth", 0) + 1
        if depth > 128:
            raise SyntaxError("Maximum expression nesting depth (128) exceeded")
        self._expr_depth = depth
        try:
            span = self.current_span()
            tok = self.advance()
            left = self._stamp(self._nud(tok), span)

            while self.has_tokens() and rbp < _get_lbp(self.current_token()):
                if getattr(self, "_stop_at_dict_sep", False) and self.current_token()[0] in ("COLON", "ARROW"):
                    break
                op_span = self.current_span()
                op_tok = self.advance()
                left = self._stamp(self._led(op_tok, left), op_span)

            return left
        finally:
            self._expr_depth = depth - 1

    def _nud(self, tok: Tuple[str, str]) -> ASTNode:
        """Null denotation: atoms, literals, groups, block closures, unary operators."""
        tt, tv = tok

        if tt in ("IDENT", "CLASS"):
            return Identifier(tv)
        if tt == "INTEGER":
            try:
                val = int(tv, 0) if tv.startswith(("0x", "0X")) else int(tv.rstrip("Ll"))
            except ValueError as exc:
                raise SyntaxError(f"Invalid integer literal: {exc}") from exc
            return Integer(val)
        if tt == "REAL":
            return RealLiteral(float(tv))
        if tt == "STRING":
            return String(tv)
        if tt == "FSTRING":
            return self._parse_fstring(tv)
        if tt == "CHAR":
            return CharLiteral(tv)
        if tt == "SYMBOL":
            return SymbolLiteralNode(name=tv.lstrip("#"))
        if tt == "HASH_LPAREN":
            self.pos -= 1
            return self.parse_literal_array()
        if tt == "HASH_LBRACKET":
            self.pos -= 1
            return self.parse_range_collection()
        if tt == "HASH_LBRACE":
            self.pos -= 1
            return self.parse_dict_literal()
        if tt == "LBRACKET":
            self.pos -= 1
            return self.parse_list_literal()
        if tt == "NIL":
            return NilLiteral()
        if tt == "TRUE":
            return BooleanLiteral(True)
        if tt == "FALSE":
            return BooleanLiteral(False)
        if tt == "SELF":
            return SelfLiteral()
        if tt == "LPAREN":
            expr = self.parse_expression(PREC_NONE)
            self.consume("RPAREN", "Expected ')' closing parenthesized expression")
            return expr
        if tt == "LBRACE":
            self.pos -= 1
            return self.parse_block_closure()
        if tt == "MINUS":
            operand = self.parse_expression(PREC_UNARY)
            if isinstance(operand, Integer):
                return Integer(-operand.value)
            if isinstance(operand, RealLiteral):
                return RealLiteral(-operand.value)
            return UnaryOp(op="-", operand=operand)
        if tt == "CARET":
            if self.pos < len(self.tokens) and self.tokens[self.pos][0] in (
                "SEMICOLON",
                "RBRACE",
                "BANG_BANG",
            ):
                return ReturnNode(value=None)
            val = self.parse_expression(PREC_NONE)
            return ReturnNode(value=val)
        if tt == "NOT" or tv == "not":
            if self.current_token()[0] == "LPAREN":
                return Identifier("not")
            operand = self.parse_expression(PREC_NOT)
            return UnaryOp(op="not", operand=operand)
        if tt == "IF":
            self.pos -= 1
            return self.parse_if()
        if tt == "SELECT":
            if self.current_token()[0] == "LPAREN":
                return Identifier(tv)
            self.pos -= 1
            return self.parse_select()
        if tt == "LOOP":
            self.pos -= 1
            return self.parse_loop()
        if tt == "CALL":
            target = self.parse_expression(PREC_POSTFIX)
            return CallNode(func=Identifier("Call"), args=[target])

        # Allow contextual 1993 keywords (return, action, def, prim, in, from, etc.) as method/var identifiers
        if tt in _CONTEXTUAL_CALL_KEYWORDS:
            if tt == "NOW" and self.current_token()[0] == "LPAREN":
                # Allow 1993 `now(DateTime)` / `now(class)` in expression position while guiding `now(#Cls)` mistakes
                nxt_tt, _ = self.peek_token(1)
                if nxt_tt == "SYMBOL":
                    raise SyntaxError(
                        f"Unexpected token in expression: {tok} at {self._loc_str(self.pos - 1)} "
                        "(Hint: 'now(ClassName)!!' is a top-level class-scope directive, not an object constructor; "
                        "to instantiate an object use 'new(ClassName)')"
                    )
            return Identifier(tv)

        raise SyntaxError(
            f"Unexpected token in expression: {tok} at {self._loc_str(self.pos - 1)}"
        )

    def _led(self, op: Tuple[str, str], left: ASTNode) -> ASTNode:
        """Left denotation: infix binary operators, postfix calls, indexing, dot notation."""
        tt, tv = op

        # Postfix call: left(arg1, arg2, ...) or 1993 space-delimited literal macro %Set(#a #b)
        if tt == "LPAREN":
            args: List[ASTNode] = []
            is_macro_ctor = isinstance(left, Identifier) and left.name.startswith("%")
            if self.current_token()[0] != "RPAREN":
                args.append(self.parse_expression(PREC_NONE))
                while True:
                    if self.match("COMMA"):
                        if self.current_token()[0] == "RPAREN":
                            break
                        args.append(self.parse_expression(PREC_NONE))
                    elif is_macro_ctor and self.current_token()[0] not in ("RPAREN", "EOF"):
                        args.append(self.parse_expression(PREC_NONE))
                    else:
                        break
            self.consume("RPAREN", "Expected ')' closing argument list")
            return CallNode(func=left, args=args)

        # Postfix indexing: left[index]
        if tt == "LBRACKET":
            idx_expr = self.parse_expression(PREC_NONE)
            self.consume("RBRACKET", "Expected ']' closing index expression")
            return IndexGetNode(target=left, index=idx_expr)

        # Postfix module namespace resolution: Module::ExportName
        if tt == "DOUBLE_COLON":
            member_tok = self.advance()
            if member_tok[0] not in ("IDENT", "SYMBOL", "CLASS") and member_tok[0] not in _CONTEXTUAL_CALL_KEYWORDS:
                raise SyntaxError(f"Expected exported member name after '::', got {member_tok} at {self._loc_str()}")
            return CallNode(
                func=Identifier("at"),
                args=[left, SymbolLiteralNode(name=member_tok[1].lstrip("#"))],
            )

        # Postfix early-bound qualification: left:ClassName
        if tt == "COLON":
            class_tok = self.consume(
                "IDENT", "Expected class name after ':' for early-bound qualification"
            )
            return EarlyBoundNode(target=left, class_name=class_tok[1])

        # Postfix dot member access (`left.ivar`) OR Actor 5.0 dot method call sugar (`left.sel(a, b)` -> `sel(left, a, b)`)
        if tt == "DOT":
            if self.current_token()[0] in ("IDENT", "CLASS") or self.current_token()[0] in _CONTEXTUAL_CALL_KEYWORDS:
                attr_tok = self.advance()
            else:
                attr_tok = self.consume("IDENT", "Expected attribute name after '.'")
            if self.current_token()[0] == "LPAREN" and not isinstance(left, EarlyBoundNode):
                self.advance()  # consume '('
                m_args: List[ASTNode] = [left]
                if self.current_token()[0] != "RPAREN":
                    m_args.append(self.parse_expression(PREC_NONE))
                    while self.match("COMMA"):
                        if self.current_token()[0] == "RPAREN":
                            break
                        m_args.append(self.parse_expression(PREC_NONE))
                self.consume("RPAREN", f"Expected ')' closing '.{attr_tok[1]}(...)' call")
                return CallNode(func=Identifier(attr_tok[1]), args=m_args)
            return AttributeAccess(expr=left, attribute=attr_tok[1])

        # Infix assignment: left := right
        if tt in ("ASSIGN", "COLON_EQUAL") and tv == ":=":
            right = self.parse_expression(PREC_ASSIGN - 1)
            if isinstance(left, IndexGetNode):
                return IndexSetNode(target=left.target, index=left.index, value=right)
            elif isinstance(left, AttributeAccess):
                return AssignNode(target=left, value=right)
            elif isinstance(left, Identifier):
                return AssignNode(target=left.name, value=right)
            else:
                return AssignNode(target=left, value=right)

        # Infix binary operations (+, -, *, /, cand, cor, =, ==, <>, ~=, etc.)
        rbp = _get_lbp(op)
        right = self.parse_expression(rbp)
        return BinaryOp(left=left, op=tv, right=right)


def _parse_actor_1993(source: str) -> List[ASTNode]:
    """Parse source string as authentic 1993 Whitewater Actor 4.1."""
    parser = Actor1993Parser(source)
    return parser.parse_all()


# ==============================================================================
# Dual-Mode Discriminator & Public Entry Points
# ==============================================================================


def _strip_comments_and_strings(source: str) -> str:
    """Strip nested block comments, line comments, and string literals.

    Preserves newlines so line-anchored regex patterns (^...) remain accurate.
    Replaces commented and string-literal characters with spaces.
    Handles:
      - Nested C-style block comments: /* ... /* ... */ ... */
      - C++ line comments: // ...
      - Hash line comments: # ...
      - Triple double-quoted strings: \"\"\"...\"\"\" (single & multiline)
      - Triple single-quoted strings: '''...''' (single & multiline)
      - Double-quoted strings: "..." (single & multiline)
      - Single-quoted strings: '...' (single & multiline)
    """
    chars: List[str] = []
    i = 0
    n = len(source)

    while i < n:
        # 1. Nested block comments: /* ... */
        if source[i : i + 2] == "/*":
            depth = 1
            chars.append("  ")
            i += 2
            while i < n and depth > 0:
                if source[i : i + 2] == "/*":
                    depth += 1
                    chars.append("  ")
                    i += 2
                elif source[i : i + 2] == "*/":
                    depth -= 1
                    chars.append("  ")
                    i += 2
                elif source[i] == "\n":
                    chars.append("\n")
                    i += 1
                else:
                    chars.append(" ")
                    i += 1
            continue

        # 2. C++ style single-line comments: // ...
        if source[i : i + 2] == "//":
            chars.append("  ")
            i += 2
            while i < n and source[i] != "\n":
                chars.append(" ")
                i += 1
            continue

        # 3. Hash single-line comments: # ...
        if source[i] == "#":
            chars.append(" ")
            i += 1
            while i < n and source[i] != "\n":
                chars.append(" ")
                i += 1
            continue

        # 4. Triple double-quoted strings: """..."""
        if source[i : i + 3] == '"""':
            chars.append("   ")
            i += 3
            while i < n:
                if source[i : i + 3] == '"""':
                    chars.append("   ")
                    i += 3
                    break
                elif source[i] == "\\" and i + 1 < n:
                    if source[i + 1] == "\n":
                        chars.append(" \n")
                    else:
                        chars.append("  ")
                    i += 2
                elif source[i] == "\n":
                    chars.append("\n")
                    i += 1
                else:
                    chars.append(" ")
                    i += 1
            continue

        # 5. Triple single-quoted strings: '''...'''
        if source[i : i + 3] == "'''":
            chars.append("   ")
            i += 3
            while i < n:
                if source[i : i + 3] == "'''":
                    chars.append("   ")
                    i += 3
                    break
                elif source[i] == "\\" and i + 1 < n:
                    if source[i + 1] == "\n":
                        chars.append(" \n")
                    else:
                        chars.append("  ")
                    i += 2
                elif source[i] == "\n":
                    chars.append("\n")
                    i += 1
                else:
                    chars.append(" ")
                    i += 1
            continue

        # 6. Single or multiline double-quoted string: "..."
        if source[i] == '"':
            chars.append(" ")
            i += 1
            while i < n:
                if source[i] == '"':
                    chars.append(" ")
                    i += 1
                    break
                elif source[i] == "\\" and i + 1 < n:
                    if source[i + 1] == "\n":
                        chars.append(" \n")
                    else:
                        chars.append("  ")
                    i += 2
                elif source[i] == "\n":
                    chars.append("\n")
                    i += 1
                else:
                    chars.append(" ")
                    i += 1
            continue

        # 7. Single or multiline single-quoted string: '...'
        if source[i] == "'":
            chars.append(" ")
            i += 1
            while i < n:
                if source[i] == "'":
                    chars.append(" ")
                    i += 1
                    break
                elif source[i] == "\\" and i + 1 < n:
                    if source[i + 1] == "\n":
                        chars.append(" \n")
                    else:
                        chars.append("  ")
                    i += 2
                elif source[i] == "\n":
                    chars.append("\n")
                    i += 1
                else:
                    chars.append(" ")
                    i += 1
            continue

        # Normal character
        chars.append(source[i])
        i += 1

    return "".join(chars)


_PARSER_CACHE_LOCK = threading.RLock()
_PARSER_CACHE_MAXSIZE = 512
_AST_LRU_CACHE: "OrderedDict[str, List[ASTNode]]" = OrderedDict()
_DISCRIMINATOR_LRU_CACHE: "OrderedDict[str, bool]" = OrderedDict()
_BYTECODE_LRU_CACHE: "OrderedDict[str, Tuple[List[Tuple[int, int]], List[Any], List[str]]]" = OrderedDict()

_PARSER_CACHE_STATS: Dict[str, int] = {
    "ast_hits": 0,
    "ast_misses": 0,
    "bytecode_hits": 0,
    "bytecode_misses": 0,
    "discriminator_hits": 0,
    "discriminator_misses": 0,
}


def clear_parser_caches() -> None:
    """Clear all thread-safe parser and bytecode compilation LRU caches."""
    with _PARSER_CACHE_LOCK:
        _AST_LRU_CACHE.clear()
        _DISCRIMINATOR_LRU_CACHE.clear()
        _BYTECODE_LRU_CACHE.clear()
        for k in _PARSER_CACHE_STATS:
            _PARSER_CACHE_STATS[k] = 0


def get_parser_cache_stats() -> Dict[str, int]:
    """Return a thread-safe snapshot of parser and bytecode cache hit/miss counters."""
    with _PARSER_CACHE_LOCK:
        stats = dict(_PARSER_CACHE_STATS)
        stats["ast_cache_size"] = len(_AST_LRU_CACHE)
        stats["bytecode_cache_size"] = len(_BYTECODE_LRU_CACHE)
        stats["discriminator_cache_size"] = len(_DISCRIMINATOR_LRU_CACHE)
        return stats


def _fast_clone_top_node(node: ASTNode, memo: Optional[Dict[int, ASTNode]] = None) -> ASTNode:
    """Fast shallow clone of a top-level AST node and its container lists, preserving shared MethodDefNode identity."""
    if memo is not None:
        nid = id(node)
        existing = memo.get(nid)
        if existing is not None:
            return existing
    cloned = copy.copy(node)
    if memo is not None:
        memo[id(node)] = cloned
    if isinstance(cloned, (MethodDefNode, MethodDef)):
        cloned.params = list(cloned.params)
        cloned.locals = list(cloned.locals)
        cloned.body = list(cloned.body)
    elif isinstance(cloned, (ClassDefNode, ClassDef)):
        if getattr(cloned, "ivars", None) is not None:
            cloned.ivars = list(cloned.ivars)
        if getattr(cloned, "methods", None) is not None:
            cloned.methods = [_fast_clone_top_node(m, memo) for m in cloned.methods]
    return cloned


def _compute_ast_top_signature(nodes: List[ASTNode]) -> tuple:
    """Compute a lightweight O(top-level) signature to detect in-place AST mutations before compile."""
    return tuple(
        (
            type(n),
            getattr(n, "name", None),
            tuple(getattr(n, "params", ()) or ()) if isinstance(getattr(n, "params", None), list) else None,
            len(getattr(n, "body", ()) or ()) if isinstance(getattr(n, "body", None), list) else None,
        )
        for n in nodes
    )


def _clone_ast_nodes(
    nodes: List[ASTNode],
    source_key: Optional[str] = None,
    source_sig: Optional[tuple] = None,
) -> List[ASTNode]:
    """Return a fresh clone of top-level `nodes` so callers can mutate AST nodes without corrupting the cache."""
    memo: Dict[int, ASTNode] = {}
    cloned = [_fast_clone_top_node(n, memo) for n in nodes]
    if source_key is not None:
        out = _ASTListWithSource(cloned)
        out._source_cache_key = source_key
        out._source_signature = source_sig if source_sig is not None else _compute_ast_top_signature(cloned)
        return out
    return cloned


class _ASTListWithSource(list):
    """List subclass carrying the immutable source key and top-level signature when AST has not been mutated."""

    _source_cache_key: Optional[str] = None
    _source_signature: Optional[tuple] = None


def is_authentic_1993_actor(source: str) -> bool:
    """Determine whether source string should be parsed with the 1993 Actor grammar.

    Returns False ONLY if source defines a Python-style class (class Foo:\n def bar:).
    Otherwise returns True to enable authentic 1993 Whitewater Actor 4.1 syntax.
    """
    if "class" not in source:
        return True
    if len(source) <= 65536:
        with _PARSER_CACHE_LOCK:
            cached = _DISCRIMINATOR_LRU_CACHE.get(source)
            if cached is not None:
                _DISCRIMINATOR_LRU_CACHE.move_to_end(source)
                _PARSER_CACHE_STATS["discriminator_hits"] += 1
                return cached
            _PARSER_CACHE_STATS["discriminator_misses"] += 1

    cleaned = _strip_comments_and_strings(source)
    res = not bool(_PYTHON_CLASS_RE.search(cleaned))

    if len(source) <= 65536:
        with _PARSER_CACHE_LOCK:
            _DISCRIMINATOR_LRU_CACHE[source] = res
            _DISCRIMINATOR_LRU_CACHE.move_to_end(source)
            while len(_DISCRIMINATOR_LRU_CACHE) > _PARSER_CACHE_MAXSIZE:
                _DISCRIMINATOR_LRU_CACHE.popitem(last=False)
    return res


def parse_actor(source: str) -> List[ASTNode]:
    """Parse actor language source code into an AST list.

    Automatically routes to legacy parser for Pythonic syntax (class Foo: def bar:),
    or to the authentic 1993 recursive-descent and Pratt parser for authentic syntax.
    Uses a thread-safe bounded LRU cache returning fresh AST node clones.

    Args:
        source: String containing actor language source code.

    Returns:
        List of AST nodes representing the parsed source.
    """
    if not source or not source.strip():
        return []

    cacheable = isinstance(source, str) and len(source) <= 65536
    if cacheable:
        with _PARSER_CACHE_LOCK:
            cached_entry = _AST_LRU_CACHE.get(source)
            if cached_entry is not None:
                _AST_LRU_CACHE.move_to_end(source)
                _PARSER_CACHE_STATS["ast_hits"] += 1
                cached_nodes, cached_sig = cached_entry
                return _clone_ast_nodes(cached_nodes, source_key=source, source_sig=cached_sig)
            _PARSER_CACHE_STATS["ast_misses"] += 1

    if is_authentic_1993_actor(source):
        parsed = _parse_actor_1993(source)
    else:
        tokens = _tokenize(source)
        parsed = _parse_tokens(tokens)

    if cacheable:
        sig = _compute_ast_top_signature(parsed)
        memo_store: Dict[int, ASTNode] = {}
        stored_template = [_fast_clone_top_node(n, memo_store) for n in parsed]
        with _PARSER_CACHE_LOCK:
            _AST_LRU_CACHE[source] = (stored_template, sig)
            _AST_LRU_CACHE.move_to_end(source)
            while len(_AST_LRU_CACHE) > _PARSER_CACHE_MAXSIZE:
                _AST_LRU_CACHE.popitem(last=False)
        out = _ASTListWithSource(parsed)
        out._source_cache_key = source
        out._source_signature = sig
        return out

    return parsed


class BlockDescriptor:
    """Descriptor for compiled block closure bytecode and lexical metadata."""

    def __init__(
        self,
        name: str,
        params: List[str],
        locals: List[str],
        instructions: List[Tuple[int, int]],
        constants: List[Any],
        string_table: List[str],
        captured_vars: Optional[List[Tuple[str, int, int]]] = None,
        has_nonlocal_return: bool = False,
    ):
        self.name = name
        self.params = params
        self.locals = locals
        self.instructions = instructions
        self.constants = constants
        self.string_table = string_table
        self.captured_vars = captured_vars or []
        self.has_nonlocal_return = has_nonlocal_return

    def __repr__(self) -> str:
        return (
            f"BlockDescriptor({self.name}, params={self.params}, "
            f"locals={self.locals}, instrs={len(self.instructions)})"
        )


class EarlyBoundDescriptor:
    """Descriptor for compile-time early-bound dispatch."""

    def __init__(self, target_class: str, method: str, args: int = 0):
        self.target_class = target_class
        self.method = method
        self.args = args

    def __repr__(self) -> str:
        return f"EarlyBoundDescriptor({self.target_class}>>{self.method}, args={self.args})"


class CapturedVar(tuple):
    """3-tuple representing captured lexical variable (name, depth, outer_slot) with inner_slot attribute."""

    def __new__(
        cls, name: str, depth: int, outer_slot: int, inner_slot: Optional[int] = None
    ):
        obj = super().__new__(cls, (name, depth, outer_slot))
        obj.name = name
        obj.depth = depth
        obj.outer_slot = outer_slot
        obj.inner_slot = inner_slot if inner_slot is not None else outer_slot
        return obj


class MethodRef(str):
    """String subclass representing a method selector with attached call arity."""

    name: str
    arg_count: int

    def __new__(cls, name: str, arg_count: int = 0):
        obj = super().__new__(cls, name)
        obj.name = name
        obj.arg_count = int(arg_count)
        return obj

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, MethodRef):
            return self.name == other.name and self.arg_count == other.arg_count
        if isinstance(other, str):
            return self.name == other
        return False

    def __hash__(self) -> int:
        return hash((self.name, self.arg_count))

    def __repr__(self) -> str:
        return f"MethodRef({str(self)!r}, args={self.arg_count})"


class Scope:
    """Lexical scope tracking local variables, parameters, and closures."""

    def __init__(
        self,
        name: str = "",
        is_method: bool = False,
        is_block: bool = False,
        receiver: str = "self",
        parent: Optional["Scope"] = None,
    ):
        self.name = name
        self.is_method = is_method
        self.is_block = is_block
        self.receiver = receiver
        self.parent = parent
        self.slots: Dict[str, int] = {}
        self.slot_names: List[str] = []
        self.has_explicit_return: bool = False
        self.captured: List[CapturedVar] = []
        # Child scopes maintain isolated slots; ancestor lookups use resolve()

    def define_slot(self, name: str) -> int:
        """Define a local variable or parameter slot."""
        if name in self.slots:
            return self.slots[name]
        slot = len(self.slot_names)
        self.slots[name] = slot
        self.slot_names.append(name)
        return slot

    def lookup_local(self, name: str) -> Optional[int]:
        """Look up variable slot index in immediate local scope."""
        if name in self.slots:
            return self.slots[name]
        if (self.is_method or self.is_block) and (
            name == self.receiver or name == "self"
        ):
            return 0
        return None

    def resolve(self, name: str) -> Tuple[str, int, int]:
        """Resolve identifier across scope chain.
        Returns: (kind, depth, slot)
        kind: 'LOCAL', 'LEXICAL', or 'GLOBAL'
        """
        if name in self.slots:
            return ("LOCAL", 0, self.slots[name])
        if (self.is_method or self.is_block) and (
            name == self.receiver or name == "self"
        ):
            return ("LOCAL", 0, 0)

        if self.parent is not None:
            kind, depth, slot = self.parent.resolve(name)
            if kind in ("LOCAL", "LEXICAL"):
                actual_depth = depth + 1
                if self.is_block:
                    inner_slot = self.define_slot(name)
                    entry = CapturedVar(name, actual_depth, slot, inner_slot)
                    if not any(e[0] == name for e in self.captured):
                        self.captured.append(entry)
                    return ("LEXICAL", actual_depth, inner_slot)
                else:
                    entry = CapturedVar(name, actual_depth, slot, slot)
                    if not any(e[0] == name for e in self.captured):
                        self.captured.append(entry)
                    return ("LEXICAL", actual_depth, slot)

        return ("GLOBAL", 0, -1)


def _collect_assigned_local_candidates(stmts: List[ASTNode], out: List[str], seen: set) -> None:
    """Two-pass AST scan collecting plain identifier `:=` assignment targets inside a method (including nested blocks, excluding block params/locals)."""
    for st in stmts:
        if st is None or isinstance(st, (ClassDef, ClassDefNode, MethodDef, MethodDefNode)):
            continue
        if isinstance(st, BlockNode):
            inner_exclude = set(seen) | set(st.params) | set(st.locals)
            inner_out: List[str] = []
            _collect_assigned_local_candidates(st.body, inner_out, inner_exclude)
            for nm in inner_out:
                if nm not in seen:
                    seen.add(nm)
                    out.append(nm)
            continue
        if isinstance(st, (Assignment, AssignNode)):
            tgt = st.target
            nm = tgt.name if isinstance(tgt, Identifier) else (tgt if isinstance(tgt, str) else "")
            if nm and nm != "Actor" and not nm.startswith("$") and nm not in seen:
                seen.add(nm)
                out.append(nm)
            _collect_assigned_local_candidates([st.value], out, seen)
        elif isinstance(st, IfNode):
            _collect_assigned_local_candidates([st.test], out, seen)
            _collect_assigned_local_candidates(st.body, out, seen)
            _collect_assigned_local_candidates(st.orelse, out, seen)
        elif isinstance(st, LoopNode):
            _collect_assigned_local_candidates(st.pre, out, seen)
            if st.cond is not None:
                _collect_assigned_local_candidates([st.cond], out, seen)
            _collect_assigned_local_candidates(st.body, out, seen)
        elif isinstance(st, ForInNode):
            if st.var_name and st.var_name not in seen:
                seen.add(st.var_name)
                out.append(st.var_name)
            _collect_assigned_local_candidates([st.iterable], out, seen)
            _collect_assigned_local_candidates(st.body, out, seen)
        elif isinstance(st, TryCatchNode):
            _collect_assigned_local_candidates(st.body, out, seen)
            if st.err_var and st.err_var not in seen:
                seen.add(st.err_var)
                out.append(st.err_var)
            _collect_assigned_local_candidates(st.catch_body, out, seen)
            _collect_assigned_local_candidates(st.finally_body, out, seen)
        elif isinstance(st, ReturnNode) and st.value is not None:
            _collect_assigned_local_candidates([st.value], out, seen)
        elif isinstance(st, CallNode):
            _collect_assigned_local_candidates(st.args, out, seen)
        elif isinstance(st, BinaryOp):
            _collect_assigned_local_candidates([st.left, st.right], out, seen)
        elif isinstance(st, UnaryOp):
            _collect_assigned_local_candidates([st.operand], out, seen)
        elif isinstance(st, IndexSetNode):
            _collect_assigned_local_candidates([st.target, st.index, st.value], out, seen)


class BytecodeCompiler:
    """AST to bytecode compiler for authentic 1993 Actor and legacy Pythonic ASTs."""

    def __init__(
        self,
        constants: Optional[List[Any]] = None,
        string_table: Optional[List[str]] = None,
        parent_compiler: Optional["BytecodeCompiler"] = None,
    ):
        self.instructions: List[Tuple[int, int]] = []
        self.line_table: List[Tuple[int, int]] = []
        self._active_line: int = 0
        self.constants: List[Any] = constants if constants is not None else []
        self.string_table: List[str] = string_table if string_table is not None else []
        self.parent_compiler = parent_compiler
        self.current_scope: Optional[Scope] = None
        self.current_class: str = ""
        self.compiled_methods: set = set()
        self._loop_stack: List[Tuple[List[int], List[int]]] = []
        self._for_counter: int = 0

        if parent_compiler is not None:
            self._block_counter_ref = parent_compiler._block_counter_ref
        else:
            self._block_counter_ref = [0]

    @property
    def block_counter(self) -> int:
        return self._block_counter_ref[0]

    @block_counter.setter
    def block_counter(self, val: int) -> None:
        self._block_counter_ref[0] = val

    def _track_node_line(self, node: Any) -> None:
        ln = getattr(node, "line", 0)
        if isinstance(ln, int) and ln > 0:
            self._active_line = ln

    def emit(self, opcode: int, operand: int = 0) -> int:
        idx = len(self.instructions)
        self.instructions.append((opcode, operand))
        if self._active_line > 0:
            if not self.line_table or self.line_table[-1][1] != self._active_line:
                self.line_table.append((idx, self._active_line))
        return idx

    def add_constant(self, val: Any) -> int:
        for idx, c in enumerate(self.constants):
            if type(c) is type(val) and c == val:
                return idx
        self.constants.append(val)
        return len(self.constants) - 1

    def add_string(self, s: str) -> int:
        if s not in self.string_table:
            self.string_table.append(s)
        return self.string_table.index(s)

    def compile_class(self, node: Union[ClassDef, ClassDefNode]):
        self.current_class = node.name
        self.add_constant(node.name)
        if hasattr(node, "super_name") and node.super_name:
            self.add_constant(node.super_name)
        for method in node.methods:
            self.compiled_methods.add(id(method))
            self.compile_method(method, class_name=node.name)

    def compile_method(
        self, method: Union[MethodDef, MethodDefNode], class_name: str = ""
    ):
        from actorii.vm import Opcode

        cls_name = class_name or getattr(method, "class_name", "") or self.current_class
        if cls_name:
            self.add_constant(cls_name)
        self.add_constant(method.name)

        receiver = getattr(method, "receiver", "self") or "self"
        method_scope = Scope(
            name=method.name,
            is_method=True,
            receiver=receiver,
            parent=None,
        )

        # Slot 0: receiver / self
        method_scope.define_slot(receiver)
        method_scope.define_slot("self")

        # Slots 1..N: parameters
        for p in method.params:
            if p not in (receiver, "self"):
                method_scope.define_slot(p)

        # Slots N+1..M: declared locals + two-pass pre-hoisted assignment locals
        declared_locals = list(getattr(method, "locals", []))
        known_names = {receiver, "self", *method.params, *declared_locals}
        hoisted_locals: List[str] = []
        _collect_assigned_local_candidates(method.body, hoisted_locals, set(known_names))
        for loc in declared_locals:
            method_scope.define_slot(loc)
        for h_loc in hoisted_locals:
            method_scope.define_slot(h_loc)
        self.last_effective_locals: List[str] = declared_locals + hoisted_locals

        prev_scope = self.current_scope
        self.current_scope = method_scope

        # Compile body statements
        for stmt in method.body:
            self.compile_stmt(stmt)

        # Implicit return of self if no explicit ^ return
        if not method_scope.has_explicit_return:
            self.emit(Opcode.LOAD_LOCAL, 0)
            self.emit(Opcode.RETURN_VALUE, 0)

        self.current_scope = prev_scope

    def compile_block(self, block: BlockNode):
        from actorii.vm import Opcode

        self.block_counter += 1
        block_name = f"Block_{self.block_counter}"
        receiver = self.current_scope.receiver if self.current_scope else "self"
        block_scope = Scope(
            name=block_name,
            is_block=True,
            receiver=receiver,
            parent=self.current_scope,
        )

        # Slot 0: receiver / closure self
        block_scope.define_slot(receiver)
        if "self" not in block_scope.slots:
            block_scope.slots["self"] = 0

        # Slots 1..N: block parameters
        for p_name in block.params:
            if p_name not in (receiver, "self"):
                block_scope.define_slot(p_name)

        # Slots N+1..M: declared block locals (method-level undeclared assignments are pre-hoisted into enclosing method_scope;
        # top-level chunk variables remain chunk globals so top-level `{using(x) sum := sum + x}` mutates `sum`!)
        for loc in block.locals:
            block_scope.define_slot(loc)
        effective_block_locals = list(block.locals)

        child_compiler = BytecodeCompiler(
            constants=self.constants,
            string_table=self.string_table,
            parent_compiler=self,
        )
        child_compiler.current_scope = block_scope
        child_compiler.current_class = self.current_class

        if not block.body:
            child_compiler.emit(Opcode.PUSH_NULL, 0)
            child_compiler.emit(Opcode.RETURN_BLOCK, 0)
        else:
            for i, stmt in enumerate(block.body):
                is_last = i == len(block.body) - 1
                if isinstance(stmt, ReturnNode):
                    block_scope.has_explicit_return = True
                    if stmt.value is not None:
                        child_compiler.compile_expr(stmt.value)
                    else:
                        child_compiler.emit(Opcode.LOAD_LOCAL, 0)
                    child_compiler.emit(Opcode.RETURN, 0)
                elif is_last and isinstance(
                    stmt,
                    (
                        Expr,
                        BinaryOp,
                        CallNode,
                        IndexGetNode,
                        Identifier,
                        Integer,
                        String,
                        SymbolLiteralNode,
                        BooleanLiteral,
                        NilLiteral,
                    ),
                ):
                    child_compiler.compile_expr(stmt)
                    child_compiler.emit(Opcode.RETURN_BLOCK, 0)
                else:
                    child_compiler.compile_stmt(stmt)

            if not child_compiler.instructions or child_compiler.instructions[-1][
                0
            ] not in (Opcode.RETURN_BLOCK, Opcode.RETURN):
                child_compiler.emit(Opcode.PUSH_NULL, 0)
                child_compiler.emit(Opcode.RETURN_BLOCK, 0)

        desc = BlockDescriptor(
            name=block_name,
            params=block.params,
            locals=effective_block_locals,
            instructions=child_compiler.instructions,
            constants=self.constants,
            string_table=self.string_table,
            captured_vars=block_scope.captured,
            has_nonlocal_return=block_scope.has_explicit_return,
        )

        desc_idx = self.add_constant(desc)
        self.emit(Opcode.MAKE_BLOCK, desc_idx)

    def compile_assign(
        self, node: Union[Assignment, AssignNode], is_expr: bool = False
    ):
        from actorii.vm import Opcode

        target = node.target
        target_name = ""

        if isinstance(target, Identifier):
            target_name = target.name
        elif isinstance(target, str):
            target_name = target
        elif isinstance(target, AttributeAccess):
            self.compile_expr(target.expr)
            self.compile_expr(node.value)
            attr_idx = self.add_constant(target.attribute)
            self.emit(Opcode.SET_FIELD, attr_idx)
            if not is_expr:
                self.emit(Opcode.POP, 0)
            return
        elif isinstance(target, IndexGetNode):
            self.compile_index_set(
                IndexSetNode(target.target, target.index, node.value), is_expr=is_expr
            )
            return
        else:
            target_name = str(target)

        self.compile_expr(node.value)

        if is_expr:
            self.emit(Opcode.DUP, 0)

        if self.current_scope is not None:
            kind, depth, slot = self.current_scope.resolve(target_name)
            if kind in ("LOCAL", "LEXICAL"):
                self.emit(Opcode.STORE_LOCAL, slot)
            elif self.current_scope.is_method:
                new_slot = self.current_scope.define_slot(target_name)
                self.emit(Opcode.STORE_LOCAL, new_slot)
            else:
                const_idx = self.add_constant(target_name)
                self.emit(Opcode.STORE_GLOBAL, const_idx)
        else:
            const_idx = self.add_constant(target_name)
            self.emit(Opcode.STORE_GLOBAL, const_idx)

    def compile_index_get(self, node: IndexGetNode):
        from actorii.vm import Opcode

        if isinstance(node.target, EarlyBoundNode):
            self.compile_expr(node.target.target)
            self.compile_expr(node.index)
            desc = EarlyBoundDescriptor(node.target.class_name, "at", 1)
            desc_idx = self.add_constant(desc)
            self.emit(Opcode.GET_INDEX, desc_idx + 1)
        else:
            self.compile_expr(node.target)
            self.compile_expr(node.index)
            self.emit(Opcode.GET_INDEX, 0)

    def compile_index_set(self, node: IndexSetNode, is_expr: bool = False):
        from actorii.vm import Opcode

        expr_bit = 1 if is_expr else 0
        if isinstance(node.target, EarlyBoundNode):
            self.compile_expr(node.target.target)
            self.compile_expr(node.index)
            self.compile_expr(node.value)
            desc = EarlyBoundDescriptor(node.target.class_name, "put", 2)
            desc_idx = self.add_constant(desc)
            self.emit(Opcode.SET_INDEX, ((desc_idx + 1) << 1) | expr_bit)
        else:
            self.compile_expr(node.target)
            self.compile_expr(node.index)
            self.compile_expr(node.value)
            self.emit(Opcode.SET_INDEX, expr_bit)

    def compile_call(self, node: CallNode):
        from actorii.vm import Opcode

        # 1. Early bound method call: target:ClassName.method(args...)
        if isinstance(node.func, AttributeAccess) and isinstance(
            node.func.expr, EarlyBoundNode
        ):
            early_node = node.func.expr
            method_name = node.func.attribute
            self.compile_expr(early_node.target)
            for arg in node.args:
                self.compile_expr(arg)
            desc = EarlyBoundDescriptor(
                early_node.class_name, method_name, len(node.args)
            )
            desc_idx = self.add_constant(desc)
            self.emit(Opcode.CALL_EARLY, desc_idx)
            return

        # 2. Early bound method call: method(target:ClassName, args...)
        if node.args and isinstance(node.args[0], EarlyBoundNode):
            early_node = node.args[0]
            method_name = (
                node.func.name if isinstance(node.func, Identifier) else str(node.func)
            )
            self.compile_expr(early_node.target)
            for arg in node.args[1:]:
                self.compile_expr(arg)
            desc = EarlyBoundDescriptor(
                early_node.class_name, method_name, len(node.args) - 1
            )
            desc_idx = self.add_constant(desc)
            self.emit(Opcode.CALL_EARLY, desc_idx)
            return

        func_name = (
            node.func.name if isinstance(node.func, Identifier) else str(node.func)
        )

        # 2b. 1993 literal macro constructor: %Set(#a #b), %IdentityDictionary(0->#selected)
        if func_name.startswith("%") and len(func_name) > 1:
            cls_nm = func_name[1:]
            self.compile_expr(Identifier(cls_nm))
            for arg in node.args:
                self.compile_expr(arg)
            self.emit(Opcode.MAKE_ARRAY, len(node.args))
            method_idx = self.add_constant(MethodRef("new", 1))
            self.emit(Opcode.CALL_METHOD, method_idx)
            return

        # 3. Built-in primitives: max, min, sqrt, asInt, dec, inc, fill, abs
        if func_name in ("max", "min", "sqrt", "asInt", "dec", "inc", "fill", "abs"):
            for arg in node.args:
                self.compile_expr(arg)
            prim_desc = {"name": func_name, "args": len(node.args)}
            prim_idx = self.add_constant(prim_desc)
            self.emit(Opcode.INVOKE_PRIM, prim_idx)
            return

        # 4. Authentic Actor message sending: message(receiver, arg1, ...)
        if node.args:
            receiver = node.args[0]
            method_args = node.args[1:]
            self.compile_expr(receiver)
            for arg in method_args:
                self.compile_expr(arg)
            method_ref = MethodRef(func_name, len(method_args))
            method_idx = self.add_constant(method_ref)
            self.emit(Opcode.CALL_METHOD, method_idx)
        else:
            func_idx = self.add_constant(func_name)
            self.emit(Opcode.CALL_GLOBAL, func_idx)

    def _compile_branch_as_expr(self, stmts: List[ASTNode]) -> None:
        from actorii.vm import Opcode

        if not stmts:
            self.emit(Opcode.PUSH_NULL, 0)
            return
        for st in stmts[:-1]:
            self.compile_stmt(st)
        last = stmts[-1]
        if isinstance(last, ReturnNode):
            self.compile_return(last)
        else:
            self.compile_expr(last)

    def compile_if(self, node: IfNode, is_expr: bool = False):
        from actorii.vm import Opcode

        self._track_node_line(node)
        self.compile_expr(node.test)
        jfalse_idx = len(self.instructions)
        self.emit(Opcode.JMP_IF_FALSE, 0)

        if is_expr:
            self._compile_branch_as_expr(node.body)
            jexit_idx = len(self.instructions)
            self.emit(Opcode.JMP, 0)
            self.instructions[jfalse_idx] = (
                Opcode.JMP_IF_FALSE,
                len(self.instructions),
            )
            self._compile_branch_as_expr(node.orelse)
            self.instructions[jexit_idx] = (Opcode.JMP, len(self.instructions))
            return

        for stmt in node.body:
            self.compile_stmt(stmt)

        if node.orelse:
            jexit_idx = len(self.instructions)
            self.emit(Opcode.JMP, 0)
            self.instructions[jfalse_idx] = (
                Opcode.JMP_IF_FALSE,
                len(self.instructions),
            )
            for stmt in node.orelse:
                self.compile_stmt(stmt)
            self.instructions[jexit_idx] = (Opcode.JMP, len(self.instructions))
        else:
            self.instructions[jfalse_idx] = (
                Opcode.JMP_IF_FALSE,
                len(self.instructions),
            )

    def _emit_store_var(self, name: str) -> None:
        from actorii.vm import Opcode

        if self.current_scope is not None:
            kind, _, slot = self.current_scope.resolve(name)
            if kind in ("LOCAL", "LEXICAL"):
                self.emit(Opcode.STORE_LOCAL, slot)
                return
            if self.current_scope.is_method:
                new_slot = self.current_scope.define_slot(name)
                if hasattr(self, "last_effective_locals") and name not in self.last_effective_locals:
                    self.last_effective_locals.append(name)
                self.emit(Opcode.STORE_LOCAL, new_slot)
                return
        self.emit(Opcode.STORE_GLOBAL, self.add_constant(name))

    def _emit_load_var(self, name: str) -> None:
        from actorii.vm import Opcode

        if self.current_scope is not None:
            kind, _, slot = self.current_scope.resolve(name)
            if kind in ("LOCAL", "LEXICAL"):
                self.emit(Opcode.LOAD_LOCAL, slot)
                return
        self.emit(Opcode.LOAD_GLOBAL, self.add_constant(name))

    def compile_loop(self, node: LoopNode):
        from actorii.vm import Opcode

        break_patches: List[int] = []
        continue_patches: List[int] = []
        self._loop_stack.append((break_patches, continue_patches))
        try:
            loop_start = len(self.instructions)
            if node.test_at_end:
                for stmt in node.body:
                    self.compile_stmt(stmt)
                cont_target = len(self.instructions)
                for c_idx in continue_patches:
                    self.instructions[c_idx] = (Opcode.JMP, cont_target)
                if node.cond is not None:
                    self.compile_expr(node.cond)
                    self.emit(Opcode.JMP_IF_TRUE, loop_start)
                else:
                    self.emit(Opcode.JMP, loop_start)
            else:
                for stmt in node.pre:
                    self.compile_stmt(stmt)
                jexit_idx = None
                if node.cond is not None:
                    self.compile_expr(node.cond)
                    jexit_idx = len(self.instructions)
                    self.emit(Opcode.JMP_IF_FALSE, 0)
                for stmt in node.body:
                    self.compile_stmt(stmt)
                for c_idx in continue_patches:
                    self.instructions[c_idx] = (Opcode.JMP, loop_start)
                self.emit(Opcode.JMP, loop_start)
                if jexit_idx is not None:
                    self.instructions[jexit_idx] = (
                        Opcode.JMP_IF_FALSE,
                        len(self.instructions),
                    )
            exit_pc = len(self.instructions)
            for b_idx in break_patches:
                self.instructions[b_idx] = (Opcode.JMP, exit_pc)
        finally:
            self._loop_stack.pop()

    def compile_for_in(self, node: ForInNode) -> None:
        from actorii.vm import Opcode

        self._for_counter += 1
        fid = self._for_counter
        col_var = f"__for_col_{fid}"
        len_var = f"__for_len_{fid}"
        idx_var = f"__for_idx_{fid}"

        # Materialize collection as indexable Array (works uniformly for Array, OrderedCollection, Set, Interval, Dictionary keys, String chars!)
        self.compile_expr(node.iterable)
        as_arr_idx = self.add_constant(MethodRef("asArray", 0))
        self.emit(Opcode.CALL_METHOD, as_arr_idx)
        self._emit_store_var(col_var)

        self._emit_load_var(col_var)
        sz_idx = self.add_constant(MethodRef("size", 0))
        self.emit(Opcode.CALL_METHOD, sz_idx)
        self._emit_store_var(len_var)

        self.emit(Opcode.PUSH_INT, 0)
        self._emit_store_var(idx_var)

        break_patches: List[int] = []
        continue_patches: List[int] = []
        self._loop_stack.append((break_patches, continue_patches))
        try:
            cond_pc = len(self.instructions)
            self._emit_load_var(idx_var)
            self._emit_load_var(len_var)
            self.emit(Opcode.BINARY_LT, 0)
            jexit_idx = len(self.instructions)
            self.emit(Opcode.JMP_IF_FALSE, 0)

            self._emit_load_var(col_var)
            self._emit_load_var(idx_var)
            self.emit(Opcode.GET_INDEX, 0)
            self._emit_store_var(node.var_name)

            for stmt in node.body:
                self.compile_stmt(stmt)

            latch_pc = len(self.instructions)
            for c_idx in continue_patches:
                self.instructions[c_idx] = (Opcode.JMP, latch_pc)

            self._emit_load_var(idx_var)
            self.emit(Opcode.PUSH_INT, 1)
            self.emit(Opcode.BINARY_ADD, 0)
            self._emit_store_var(idx_var)
            self.emit(Opcode.JMP, cond_pc)

            exit_pc = len(self.instructions)
            self.instructions[jexit_idx] = (Opcode.JMP_IF_FALSE, exit_pc)
            for b_idx in break_patches:
                self.instructions[b_idx] = (Opcode.JMP, exit_pc)
        finally:
            self._loop_stack.pop()

    def compile_try_catch(self, node: TryCatchNode) -> None:
        from actorii.vm import Opcode

        setup_idx = len(self.instructions)
        self.emit(Opcode.SETUP_TRY, 0)
        for stmt in node.body:
            self.compile_stmt(stmt)
        self.emit(Opcode.POP_TRY, 0)
        for f_stmt in node.finally_body:
            self.compile_stmt(f_stmt)
        j_done = len(self.instructions)
        self.emit(Opcode.JMP, 0)

        catch_pc = len(self.instructions)
        self.instructions[setup_idx] = (Opcode.SETUP_TRY, catch_pc)
        # Top of stack holds the caught `ActorError` pushed by VM unwind
        if node.catch_body:
            self._emit_store_var(node.err_var)
            if node.err_type and node.err_type not in ("Error", "Exception", "Object", "Any"):
                # Verify kind matches requested error type, otherwise re-raise!
                self._emit_load_var(node.err_var)
                kind_m = self.add_constant(MethodRef("kind", 0))
                self.emit(Opcode.CALL_METHOD, kind_m)
                self.emit(Opcode.LOAD_CONST, self.add_constant(node.err_type))
                self.emit(Opcode.BINARY_NE, 0)
                j_match = len(self.instructions)
                self.emit(Opcode.JMP_IF_FALSE, 0)
                for f_stmt in node.finally_body:
                    self.compile_stmt(f_stmt)
                self._emit_load_var(node.err_var)
                self.emit(Opcode.RAISE_ERR, 0)
                self.instructions[j_match] = (Opcode.JMP_IF_FALSE, len(self.instructions))
            for c_stmt in node.catch_body:
                self.compile_stmt(c_stmt)
            for f_stmt in node.finally_body:
                self.compile_stmt(f_stmt)
        else:
            # try ... finally (no catch): run finally and re-raise!
            err_tmp = f"__finally_err_{len(self.instructions)}"
            self._emit_store_var(err_tmp)
            for f_stmt in node.finally_body:
                self.compile_stmt(f_stmt)
            self._emit_load_var(err_tmp)
            self.emit(Opcode.RAISE_ERR, 0)

        self.instructions[j_done] = (Opcode.JMP, len(self.instructions))

    def compile_return(self, node: ReturnNode):
        from actorii.vm import Opcode

        if self.current_scope is not None:
            self.current_scope.has_explicit_return = True
        if node.value is not None:
            self.compile_expr(node.value)
        else:
            if self.current_scope and self.current_scope.is_method:
                self.emit(Opcode.LOAD_LOCAL, 0)
            else:
                self.emit(Opcode.PUSH_NULL, 0)
        self.emit(Opcode.RETURN_VALUE, 0)

    def compile_stmt(self, stmt: Any):
        from actorii.vm import Opcode

        if stmt is None:
            return
        self._track_node_line(stmt)
        if isinstance(stmt, ReturnNode):
            self.compile_return(stmt)
        elif isinstance(stmt, (Assignment, AssignNode)):
            self.compile_assign(stmt, is_expr=False)
        elif isinstance(stmt, IndexSetNode):
            self.compile_index_set(stmt, is_expr=False)
        elif isinstance(stmt, IfNode):
            self.compile_if(stmt)
        elif isinstance(stmt, LoopNode):
            self.compile_loop(stmt)
        elif isinstance(stmt, ForInNode):
            self.compile_for_in(stmt)
        elif isinstance(stmt, TryCatchNode):
            self.compile_try_catch(stmt)
        elif isinstance(stmt, BreakNode):
            if not self._loop_stack:
                raise SyntaxError("'break' used outside of a loop or for statement")
            b_idx = self.emit(Opcode.JMP, 0)
            self._loop_stack[-1][0].append(b_idx)
        elif isinstance(stmt, ContinueNode):
            if not self._loop_stack:
                raise SyntaxError("'continue' used outside of a loop or for statement")
            c_idx = self.emit(Opcode.JMP, 0)
            self._loop_stack[-1][1].append(c_idx)
        elif isinstance(stmt, CallNode):
            self.compile_call(stmt)
            self.emit(Opcode.POP, 0)
        elif isinstance(stmt, (MethodDef, MethodDefNode)):
            self.compile_method(stmt)
        elif isinstance(stmt, (ClassDef, ClassDefNode)):
            self.compile_class(stmt)
        elif isinstance(stmt, NowNode):
            self.current_class = stmt.target_class
            self.add_constant(stmt.target_class)
        else:
            self.compile_expr(stmt)
            self.emit(Opcode.POP, 0)

    def compile_expr(self, expr: Any):
        from actorii.vm import Opcode

        if expr is None:
            self.emit(Opcode.PUSH_NULL, 0)
        elif isinstance(expr, Identifier):
            name = expr.name
            if name == "self":
                self.emit(Opcode.LOAD_LOCAL, 0)
            elif name == "nil":
                self.emit(Opcode.PUSH_NULL, 0)
            elif name == "true":
                self.emit(Opcode.LOAD_CONST, self.add_constant(True))
            elif name == "false":
                self.emit(Opcode.LOAD_CONST, self.add_constant(False))
            elif self.current_scope is not None:
                kind, depth, slot = self.current_scope.resolve(name)
                if kind in ("LOCAL", "LEXICAL"):
                    self.emit(Opcode.LOAD_LOCAL, slot)
                else:
                    const_idx = self.add_constant(name)
                    self.emit(Opcode.LOAD_GLOBAL, const_idx)
            else:
                const_idx = self.add_constant(name)
                self.emit(Opcode.LOAD_GLOBAL, const_idx)
        elif isinstance(expr, Integer):
            self.add_constant(expr.value)
            self.emit(Opcode.PUSH_INT, expr.value)
        elif isinstance(expr, RealLiteral):
            const_idx = self.add_constant(expr.value)
            self.emit(Opcode.LOAD_CONST, const_idx)
        elif isinstance(expr, String):
            str_idx = self.add_string(expr.value)
            self.emit(Opcode.PUSH_STR, str_idx)
        elif isinstance(expr, CharLiteral):
            str_idx = self.add_string(expr.value)
            self.emit(Opcode.PUSH_STR, str_idx)
        elif isinstance(expr, SymbolLiteralNode):
            from actorii.core import Symbol

            const_idx = self.add_constant(Symbol(expr.name))
            self.emit(Opcode.LOAD_CONST, const_idx)
        elif isinstance(expr, NilLiteral):
            self.emit(Opcode.PUSH_NULL, 0)
        elif isinstance(expr, BooleanLiteral):
            self.emit(Opcode.LOAD_CONST, self.add_constant(bool(expr.value)))
        elif isinstance(expr, SelfLiteral):
            self.emit(Opcode.LOAD_LOCAL, 0)
        elif isinstance(expr, ArrayLiteralNode):
            for elem in expr.elements:
                self.compile_expr(elem)
            self.emit(Opcode.MAKE_ARRAY, len(expr.elements))
        elif isinstance(expr, ListLiteralNode):
            for elem in expr.elements:
                self.compile_expr(elem)
            self.emit(Opcode.MAKE_LIST, len(expr.elements))
        elif isinstance(expr, DictLiteralNode):
            for k_node, v_node in expr.pairs:
                self.compile_expr(k_node)
                self.compile_expr(v_node)
            self.emit(Opcode.MAKE_DICT, len(expr.pairs))
        elif isinstance(expr, RangeCollectionNode):
            const_idx = self.add_constant(tuple(expr.elements))
            self.emit(Opcode.LOAD_CONST, const_idx)
        elif isinstance(expr, EarlyBoundNode):
            self.compile_expr(expr.target)
        elif isinstance(expr, AttributeAccess):
            if isinstance(expr.expr, EarlyBoundNode):
                self.compile_expr(expr.expr.target)
                desc = EarlyBoundDescriptor(expr.expr.class_name, expr.attribute, 0)
                desc_idx = self.add_constant(desc)
                self.emit(Opcode.CALL_EARLY, desc_idx)
            else:
                self.compile_expr(expr.expr)
                attr_idx = self.add_constant(expr.attribute)
                self.emit(Opcode.GET_FIELD, attr_idx)
        elif isinstance(expr, BinaryOp):
            op = expr.op
            if op in ("cand", "CAND", "and", "AND"):
                self.compile_expr(expr.left)
                self.emit(Opcode.DUP, 0)
                j_end = len(self.instructions)
                self.emit(Opcode.POP_JUMP_IF_FALSE, 0)
                self.emit(Opcode.POP, 0)
                self.compile_expr(expr.right)
                self.instructions[j_end] = (
                    Opcode.POP_JUMP_IF_FALSE,
                    len(self.instructions),
                )
                return
            elif op in ("cor", "COR", "or", "OR"):
                self.compile_expr(expr.left)
                self.emit(Opcode.DUP, 0)
                j_end = len(self.instructions)
                self.emit(Opcode.POP_JUMP_IF_TRUE, 0)
                self.emit(Opcode.POP, 0)
                self.compile_expr(expr.right)
                self.instructions[j_end] = (
                    Opcode.POP_JUMP_IF_TRUE,
                    len(self.instructions),
                )
                return
            self.compile_expr(expr.left)
            self.compile_expr(expr.right)
            if op in ("+", "PLUS"):
                self.emit(Opcode.BINARY_ADD, 0)
            elif op in ("-", "MINUS"):
                self.emit(Opcode.BINARY_SUB, 0)
            elif op in ("*", "STAR"):
                self.emit(Opcode.BINARY_MUL, 0)
            elif op in ("/", "SLASH"):
                self.emit(Opcode.BINARY_DIV, 0)
            elif op in ("div", "DIV") or op.lower() == "div":
                self.emit(Opcode.BINARY_IDIV, 0)
            elif op in ("%", "MOD", "mod", "Mod") or op.lower() == "mod":
                self.emit(Opcode.BINARY_MOD, 0)
            elif op in ("bitAnd", "BITAND"):
                self.emit(Opcode.BINARY_BITAND, 0)
            elif op in ("bitOr", "BITOR"):
                self.emit(Opcode.BINARY_BITOR, 0)
            elif op in ("bitXor", "BITXOR"):
                self.emit(Opcode.BINARY_BITXOR, 0)
            elif op in ("in", "IN"):
                self.emit(Opcode.BINARY_IN, 0)
            elif op in ("->", "ARROW"):
                self.emit(Opcode.BINARY_ASSOC, 0)
            elif op in ("..", "DOT_DOT"):
                method_idx = self.add_constant(MethodRef("over", 1))
                self.emit(Opcode.CALL_METHOD, method_idx)
            elif op in ("@", "AT_SIGN"):
                method_idx = self.add_constant(MethodRef("@", 1))
                self.emit(Opcode.CALL_METHOD, method_idx)
            elif op in ("<", "LT"):
                self.emit(Opcode.BINARY_LT, 0)
            elif op in ("<=", "LE"):
                self.emit(Opcode.BINARY_LE, 0)
            elif op in (">", "GT"):
                self.emit(Opcode.BINARY_GT, 0)
            elif op in (">=", "GE"):
                self.emit(Opcode.BINARY_GE, 0)
            elif op in ("==", "EQ", "="):
                self.emit(Opcode.BINARY_EQ, 0)
            elif op in ("!=", "<>", "NEQ", "~=", "ID_NEQ"):
                self.emit(Opcode.BINARY_NE, 0)
            else:
                raise NotImplementedError(f"Unsupported binary operator: {op}")
        elif isinstance(expr, UnaryOp):
            if expr.op in ("-", "MINUS"):
                self.emit(Opcode.PUSH_INT, 0)
                self.compile_expr(expr.operand)
                self.emit(Opcode.BINARY_SUB, 0)
            elif expr.op in ("not", "NOT", "!", "~"):
                self.compile_expr(expr.operand)
                j_false = len(self.instructions)
                self.emit(Opcode.POP_JUMP_IF_FALSE, 0)
                self.emit(Opcode.LOAD_CONST, self.add_constant(False))
                j_end = len(self.instructions)
                self.emit(Opcode.JMP, 0)
                self.instructions[j_false] = (Opcode.POP_JUMP_IF_FALSE, len(self.instructions))
                self.emit(Opcode.LOAD_CONST, self.add_constant(True))
                self.instructions[j_end] = (Opcode.JMP, len(self.instructions))
            else:
                self.compile_expr(expr.operand)
        elif isinstance(expr, IndexGetNode):
            self.compile_index_get(expr)
        elif isinstance(expr, IndexSetNode):
            self.compile_index_set(expr, is_expr=True)
        elif isinstance(expr, BlockNode):
            self.compile_block(expr)
        elif isinstance(expr, CallNode):
            self.compile_call(expr)
        elif isinstance(expr, IfNode):
            self.compile_if(expr, is_expr=True)
        elif isinstance(expr, LoopNode):
            self.compile_loop(expr)
            self.emit(Opcode.PUSH_NULL, 0)
        elif isinstance(expr, (Assignment, AssignNode)):
            self.compile_assign(expr, is_expr=True)
        else:
            self.emit(Opcode.PUSH_INT, 0)


def _clone_bytecode_unit(
    unit: Tuple[List[Tuple[int, int]], List[Any], List[str]],
) -> Tuple[List[Tuple[int, int]], List[Any], List[str]]:
    """Return a fresh copy of (instructions, constants, string_table) so callers can mutate lists safely."""
    insts, consts, strings = unit
    new_insts = list(insts)
    new_strings = list(strings)
    new_consts: List[Any] = []
    for c in consts:
        if isinstance(c, BlockDescriptor):
            new_consts.append(
                BlockDescriptor(
                    name=c.name,
                    params=list(c.params),
                    locals=list(c.locals),
                    instructions=list(c.instructions),
                    constants=new_consts,
                    string_table=new_strings,
                    captured_vars=list(c.captured_vars),
                    has_nonlocal_return=c.has_nonlocal_return,
                )
            )
        elif isinstance(c, list):
            new_consts.append(list(c))
        elif isinstance(c, dict):
            new_consts.append(dict(c))
        else:
            new_consts.append(c)
    return new_insts, new_consts, new_strings


def compile_to_bytecode(
    ast: List[ASTNode],
) -> Tuple[List[Tuple[int, int]], List[Any], List[str]]:
    """Compile an AST into bytecode for the ActorVM.

    Returns (instructions, constants, string_table) tuple.
    Instructions are (opcode_int, operand_int) tuples matching Opcode enum values in vm.py.
    Uses a thread-safe bounded LRU cache when `ast` carries a canonical `_source_cache_key`
    and its top-level signature is unmodified, returning fresh copies of the compiled lists.
    """
    from actorii.vm import Opcode

    cache_key: Optional[str] = getattr(ast, "_source_cache_key", None)
    if cache_key is not None:
        orig_sig = getattr(ast, "_source_signature", None)
        if orig_sig is not None and _compute_ast_top_signature(ast) != orig_sig:
            cache_key = None

    if cache_key is not None and len(cache_key) <= 65536:
        with _PARSER_CACHE_LOCK:
            cached_unit = _BYTECODE_LRU_CACHE.get(cache_key)
            if cached_unit is not None:
                _BYTECODE_LRU_CACHE.move_to_end(cache_key)
                _PARSER_CACHE_STATS["bytecode_hits"] += 1
                return _clone_bytecode_unit(cached_unit)
            _PARSER_CACHE_STATS["bytecode_misses"] += 1

    compiler = BytecodeCompiler()
    for node in ast:
        if isinstance(node, (ClassDef, ClassDefNode)):
            compiler.compile_class(node)
        elif isinstance(node, (MethodDef, MethodDefNode)):
            if id(node) not in compiler.compiled_methods:
                compiler.compile_method(node)
                compiler.compiled_methods.add(id(node))
        elif isinstance(node, NowNode):
            compiler.current_class = node.target_class
            compiler.add_constant(node.target_class)
        else:
            compiler.compile_stmt(node)

    if not compiler.instructions:
        compiler.emit(Opcode.PUSH_INT, 0)
    if compiler.instructions[-1][0] not in (
        Opcode.RETURN,
        Opcode.RETURN_VALUE,
        Opcode.HALT,
    ):
        compiler.emit(Opcode.RETURN, 0)

    unit = (compiler.instructions, compiler.constants, compiler.string_table)
    if cache_key is not None and len(cache_key) <= 65536:
        with _PARSER_CACHE_LOCK:
            _BYTECODE_LRU_CACHE[cache_key] = _clone_bytecode_unit(unit)
            _BYTECODE_LRU_CACHE.move_to_end(cache_key)
            while len(_BYTECODE_LRU_CACHE) > _PARSER_CACHE_MAXSIZE:
                _BYTECODE_LRU_CACHE.popitem(last=False)

    return unit
