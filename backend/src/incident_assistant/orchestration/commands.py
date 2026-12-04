"""Detección **heurística** de fragmentos con apariencia de comando o código (R-09; FR-025).

Devuelve los fragmentos de un texto generado que parecen un comando, un bloque de código o un
*cmdlet*. `ValidationService` descarta un paso si alguno de esos fragmentos no aparece literalmente
en una fuente citada y entregada: una referencia histórica citada es válida; un comando propio no.

Limitaciones documentadas: es una heurística de patrones (bloques e `inline code`, líneas con
*prompt* de *shell*, órdenes habituales con argumento, *cmdlets* de PowerShell y opciones con
guiones). **No garantiza** la ausencia universal de comandos o código generados: un comando
redactado en prosa o con una orden no contemplada no se detecta. Se complementa con las
instrucciones de los agentes, el esquema de salida, las pruebas de inyección y la evaluación.
"""

import re

_FENCED = re.compile(r"```(?:[\w+-]*\n)?(.*?)```", re.DOTALL)
_INLINE = re.compile(r"`([^`\n]+)`")
_PROMPT_LINE = re.compile(r"(?m)^[ \t]*(?:\$|PS>|[A-Za-z]:\\[^>\n]*>)[ \t]+(\S.*)$")
_COMMAND_ARGUMENT = (
    r"(?:[-/][\w.\\:=-]+|[\w.-]*[./\\:][\w.\\:=-]*|"
    r"(?:restart|start|stop|status|install|ps|run|use|user|get|set|add|delete|show|enable|"
    r"disable|reload|update|upgrade|remove|build|pull|push|exec|logs|flush|reset|rm|kill)\b)"
)
_KNOWN_COMMAND = re.compile(
    r"\b(?:sudo|rm|chmod|chown|systemctl|kubectl|docker|ipconfig|netsh|nslookup|taskkill|"
    r"powershell|bash|apt-get|apt|yum|pip|npm|curl|wget|ssh|scp|kill|mount|reg|gpupdate|"
    r"net\s+(?:use|stop|start|user))\s+" + _COMMAND_ARGUMENT + r"(?:[ \t]+[-/][\w.\\:=-]+)*",
    re.IGNORECASE,
)
_CMDLET = re.compile(
    r"\b(?:Get|Set|Restart|Start|Stop|Remove|New|Clear|Invoke|Enable|Disable|Add|Test)"
    r"-[A-Z][A-Za-z]+\b(?:[ \t]+-[A-Za-z]+(?:[ \t]+[\w.\\:\"'-]+)?)*"
)
_OPTION_CONTEXT = re.compile(r"[ \t](--[A-Za-z][\w-]+|-[A-Za-z]{1,2})(?=[ \t=]|$)")


def command_like_fragments(text: str) -> list[str]:
    """Fragmentos con apariencia de comando o código, sin repetidos y en orden de aparición."""
    found: list[str] = []
    remainder = text
    for pattern in (_FENCED, _INLINE, _PROMPT_LINE):
        found.extend(match.group(1).strip() for match in pattern.finditer(remainder))
        remainder = pattern.sub(" ", remainder)
    for pattern in (_KNOWN_COMMAND, _CMDLET):
        found.extend(match.group(0).strip() for match in pattern.finditer(remainder))
        remainder = pattern.sub(" ", remainder)
    found.extend(match.group(1) for match in _OPTION_CONTEXT.finditer(remainder))
    return [fragment for fragment in dict.fromkeys(found) if fragment]
