"""GBNF grammar generator for llama.cpp / OpenAI-compatible servers without native structured output."""

from __future__ import annotations

TASK_OUTPUT_GBNF = r'''
root   ::= "{" ws "\"action\"" ws ":" ws action "," ws "\"args\"" ws ":" ws args-object "," ws "\"answer\"" ws ":" ws string ws "}" ws
action ::= "\"final\"" | "\"lookup\""
args-object ::= "{" ws ( pair ( "," ws pair )* )? "}"
pair   ::= string ":" ws value
value  ::= object | array | string | number | boolean | null
object ::= "{" ws ( pair ( "," ws pair )* )? "}" ws
array  ::= "[" ws ( value ( "," ws value )* )? "]" ws
string ::= "\"" ( [^"\\\x7F\x00-\x1F] | "\\" ( ["\\/bfnrt] | "u" [0-9a-fA-F]{4} ) )* "\"" ws
number ::= "-"? ( [0] | [1-9][0-9]* ) ( "." [0-9]+ )? ( [eE] [+-]? [0-9]+ )? ws
boolean ::= ( "true" | "false" ) ws
null   ::= "null" ws
ws     ::= [ \t\n\r]*
'''.strip()


def build_task_output_gbnf() -> str:
    """Return a strict GBNF grammar forcing the exact {action, args, answer} JSON shape."""
    return TASK_OUTPUT_GBNF
